r"""逐字稿（簡化版，2026-11-01 作者拍板）：只對錄音機的 MIX 總音軌跑一次語音辨識（詞級時間），
（2026-11-06 起預設引擎 Qwen3-ASR＋Qwen3-ForcedAligner，Whisper／Breeze-ASR-25 留作後台選項：talk.transcript.engine、align_words；見 asr_qwen.py）
再用各分軌的 20ms 音量把每個字分給講話者；另外把 MIX 開頭一段加增益、不過 VAD 單獨辨識（抓『好了嗎／重來』）。
分軌不再各跑一次 Whisper（三軌各跑太耗時，而且同一句話會得到三份時間不一致的文字）；分軌只用音量，
同一份音量也給 speaker_switch 當切換鏡頭的依據。
用 tools.json 的 whisper.python 執行：
  <whisper.python> core\talk_transcribe_mix.py --project <專案資料夾> [--end 秒] [--reassign 只重新分字，不重跑辨識] [--force 強制重聽] [--retime 只平移時間]
簽章（talk\asr_sig.json，-77）：收音內容指紋＋模型＋語言＋影響文字的設定。對得上＝沿用、只重新分字；主混音偏移／續錄接縫變了＝時間平移，不重聽。
輸入：podcast.main_audio.file（MIX，錄音機時間）、podcast.speakers[].audio（分軌，只量音量）、podcast.start_s、talk.transcript.*
輸出：talk\transcript_mix.json（[{s,e,t,w:[[start,end,word]]}]）
      talk\transcript_<講話者>.json（同格式，字依各軌音量分配；talk_cleanup／cut_refine 沿用）
      talk\opening_mix.json（開頭一段，給 talk_cleanup 抓開頭確認）
      talk\lv_<講話者>.json（各軌 20ms 音量快取；speaker_switch 也用同一份）
時間一律是錄音機時間（秒）。"""
import errno, json, os, re, shutil, subprocess, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common
import zh_tw

sys.stdout.reconfigure(encoding='utf-8')
PROJ, args = common.parse_project()
common.migrate_asr_model(PROJ)                     # asrst：沒開過專案直接跑逐字稿（指令列／AI）也一樣
spec, tools = common.load_spec(PROJ), common.load_tools()
D = {'model': 'large-v3-turbo', 'language': 'zh', 'initial_prompt': '以下是繁體中文的逐字稿，使用台灣用語。', 'zh_variant': '繁體（台灣用語）', 'beam_size': 5,
     'vad_filter': True, 'condition_on_previous_text': False, 'hallucination_phrases': ['台灣用語', '繁體中文的逐字稿', '字幕', '謝謝觀看', '訂閱'],
     'engine': None, 'align_words': True, 'split_gap_s': 0.6, 'pre_roll_s': 1.5, 'opening_window_s': 40.0, 'opening_gain_db': 12.0, 'opening_chunk_s': 12.0, 'opening_prompt': '繁體中文',
     'speech_only': True, 'speech_pad_s': 0.5, 'speech_merge_s': 2.0, 'speech_min_save': 0.03,   # speech_only：只辨識 VAD 有人講話的段落（2026-11-25 P3）
     'opening_gain_auto': True, 'opening_gain_min_s': 4.0}   # opening_gain_auto：開頭增益段只在需要時跑（主逐字稿沒蓋到的有聲處 ≥ opening_gain_min_s 秒）；設 false＝每次都跑（舊行為）（2026-11-25 P5）


def lst(v):
    return [x for x in re.split(r'[,，、;；\s]+', v) if x] if isinstance(v, str) else list(v)


cfg = dict(D); cfg.update(common.get_path(spec, 'talk.transcript', {}) or {})
cfg['hallucination_phrases'] = lst(cfg['hallucination_phrases'])
LSET = common.project_lang(spec)                   # asrlang：語言只看專案語言（zh／en／ja／auto）
start = float(common.get_path(spec, 'podcast.start_s', 0.0))
end = float(args[args.index('--end') + 1]) if '--end' in args else None
T = os.path.join(PROJ, 'talk'); os.makedirs(T, exist_ok=True)
ff = tools.get('ffmpeg', 'ffmpeg')
# ---- 2) 語音辨識（只跑 MIX 一次）----
# 引擎（2026-11-06 作者）：talk.transcript.engine＝qwen（預設，Qwen3-ASR＋對齊器，Mac）／whisper（tools.json whisper.engine：Windows faster-whisper、Mac mlx）／
# breeze（Breeze-ASR-25 轉 mlx，tools.json whisper.breeze_model；不給提示詞——一給就空句、重複、掉內容）。
# talk.transcript.align_words（預設開）：Whisper／Breeze 的字時間也送 Qwen3-ForcedAligner 重對（只換時間、保留句界）。
# 不能用（Windows 沒 MLX、模型下載失敗…）一律印原因、自動退回 Whisper，不讓整步失敗。
import asr                                                         # Whisper 轉接層（Windows faster-whisper／Mac mlx）
import asr_qwen
LABEL = {'qwen': 'Qwen3-ASR', 'whisper': 'Whisper ' + str(cfg['model']), 'breeze': 'Breeze-ASR-25'}
W = tools.get('whisper') or {}
engine = str(cfg.get('engine') or W.get('default_engine') or 'qwen').strip().lower()
engine = {'qwen3': 'qwen', 'qwen3-asr': 'qwen', 'breeze-asr-25': 'breeze'}.get(engine, engine)
if engine not in LABEL: print('不認得的辨識引擎「%s」→ 改用 Whisper' % engine); engine = 'whisper'
ENGINE_ASKED = engine if str(cfg.get('engine') or '').strip() else ''   # 專案（或專案設定頁）指定的引擎；沒指定＝''。下面退回 Whisper 之後 engine 會跟它不同
align_on = str(cfg.get('align_words', True)).lower() not in ('false', '0', 'no', '關', 'off')
Q_OK, Q_WHY = asr_qwen.available()
if engine == 'qwen' and not Q_OK: print('Qwen3-ASR 不能用：%s → 這次改用 Whisper。' % Q_WHY, flush=True); engine = 'whisper'
BREEZE = os.path.expanduser(str(W.get('breeze_model') or '~/LocalASR/models/breeze-asr-25-mlx'))
if engine == 'breeze' and not (str(W.get('engine', '')).lower().startswith('mlx') and os.path.exists(os.path.join(BREEZE, 'weights.safetensors'))):
    print('Breeze-ASR-25 不能用：找不到轉好的模型（%s；Windows 目前沒接）→ 這次改用 Whisper。' % BREEZE, flush=True); engine = 'whisper'
if align_on and engine != 'qwen' and not Q_OK:
    if sys.platform == 'darwin': print('字的時間用對齊器校正：這台不能用（%s），維持 Whisper 自己的字時間。' % Q_WHY, flush=True)   # 對齊器只有 Mac 有：Windows 不用每次印一行（實機回報看了以為出錯）
    align_on = False
# asrfast：實驗功能「快速辨識」（exp_asr_fast，預設關；2026-12-07 作者同意 asrpick 報告方案 ③）：只在引擎是 Qwen3-ASR 時生效——
# 小顆 Qwen3-ASR-0.6B、60 秒一段、8 段一起辨識（快約三倍、錯字多一些）。關著＝FAST 一直是 False，下面所有 FAST 分支都不走，預設路徑跟改之前一樣。
FAST = False
if common.exp_asr_fast():
    F_OK, F_WHY = asr_qwen.fast_available()
    if not F_OK: print('快速辨識不能用：%s → 這次照原本的方式辨識。' % F_WHY, flush=True)
    elif engine != 'qwen': print('快速辨識只用在 Qwen3-ASR 引擎；這個專案指定了 %s → 照專案設定辨識。' % LABEL[engine], flush=True)
    else: FAST = True; LABEL['qwen'] = 'Qwen3-ASR 快速（0.6B）'


# ---- 簽章（-77）：同一段聲音、同樣的辨識設定＝不重聽；只是聲音在時間軸上的位置變了＝時間平移 ----
MIXP = os.path.join(T, 'transcript_mix.json'); OPP = os.path.join(T, 'opening_mix.json')
EXTP = os.path.join(T, 'transcript_extend.json'); SIGP = os.path.join(T, 'asr_sig.json')   # 名字不能用 transcript_ 開頭（會被當成講者逐字稿掃到）
MOVE_S, AM_TOL_S = 0.02, 0.05                       # 位置差超過這個才平移；自動混音某一軌偏移差超過 AM_TOL_S＝合成出來的聲音不一樣
CFG_KEYS = ['zh_variant', 'split_gap_s', 'align_words', 'hallucination_phrases', 'initial_prompt', 'opening_prompt', 'beam_size', 'condition_on_previous_text', 'vad_filter',
            'speech_only', 'speech_pad_s', 'speech_merge_s', 'speech_min_save', 'pre_roll_s', 'opening_window_s', 'opening_gain_db', 'opening_chunk_s', 'opening_gain_auto', 'opening_gain_min_s']


def load_json_or(p, d=None):
    try:
        with open(p, encoding='utf-8') as f: return json.load(f)
    except Exception: return d


def _plain_exit(tp, e, tb):
    """沒接到的錯誤：完整堆疊照印，常見的幾種在最後補一行白話（run_pipeline 拿紀錄最後一行當任務列的失敗說明）。
    --retime 是影音對齊順便叫的、失敗不會讓對齊失敗：補一行 ⚠（對齊那一步的備註才看得到），不然等於沒人知道逐字稿的時間沒跟上。"""
    sys.__excepthook__(tp, e, tb)
    try:
        if '--retime' in sys.argv: print('⚠ ' + common.msg('retime.failed') % ('%s: %s' % (tp.__name__, str(e)[:160])), file=sys.stderr, flush=True)
        elif isinstance(e, OSError) and e.errno == errno.ENOSPC: print(common.msg('asr.err.diskFull') % (e.filename or PROJ), file=sys.stderr, flush=True)
        elif isinstance(e, MemoryError) or 'bad_alloc' in str(e) or 'bad allocation' in str(e): print(common.msg('asr.err.memory'), file=sys.stderr, flush=True)
    except Exception: pass


sys.excepthook = _plain_exit


def model_now():
    if engine == 'qwen': return ['qwen', asr_qwen.FAST_REPO if FAST else asr_qwen.ASR_REPO]
    if engine == 'breeze': return ['breeze', 'Breeze-ASR-25']
    return ['whisper', str((W.get('mlx_model') if str(W.get('engine', '')).lower().startswith('mlx') else None) or cfg['model'])]


def settings_now():
    c = {k: cfg.get(k) for k in CFG_KEYS}
    c['from_s'] = round(max(0.0, start - cfg['pre_roll_s']), 1); c['end'] = end
    return c


def sound_now(old=False):
    """辨識聽的是哪一段聲音、它在時間軸的哪裡：{content:[指紋], pick, off, starts, gaps} 或自動混音 {content, mix:{指紋:偏移}, strength}；讀不到回 None。
    指紋看內容（大小＋頭尾雜湊），不看路徑與修改時間；續錄接起來的聲音（相機或錄音機）＝各段原始檔的指紋。
    old＝舊專案第一次補記簽章：接縫在換機位、加素材時已經換過、還沒對齊的，用換之前的排法（逐字稿還在那裡；common.cam_join 的 was）。"""
    import xmp_sidecar
    root = common.parent_root(PROJ); sp_ = common.load_spec(root) if root != PROJ else spec
    pc = sp_.get('podcast') or {}
    fp = lambda f: (xmp_sidecar.fingerprint(f) or {}).get('id')
    if common.automix_on(sp_):
        skip = set(common.get_path(sp_, 'podcast.main_audio.clock.skip', []) or []); offs = {}
        for x in pc.get('speakers') or []:
            a = x.get('audio') or {}
            if not a.get('file') or x.get('name') in skip: continue
            i = fp(common.source_path(sp_, {'source': a['file']}))
            if not i: return None
            offs['%s#%s#%s' % (i, a.get('channel'), a.get('stream'))] = float(a.get('offset_s') or 0)
        return {'content': sorted(offs), 'mix': offs, 'strength': str(common.am_strength(sp_)[0])} if offs else None
    src = common.main_audio_src(sp_)
    if not src: return None
    explicit = bool(common.get_path(sp_, 'podcast.main_audio.file', ''))
    ma = pc.get('main_audio') or {}
    norm = lambda f: os.path.normcase(os.path.normpath(common.source_path(sp_, {'source': f})))
    j = next((r for r in pc.get('cam_joins') or [] if norm(r['file']) == norm(src)), None)
    if old and j: j = dict(j, **(j.get('was') or {}))
    a = None if j else next((r for r in pc.get('audio_joins') or [] if r.get('file') and r.get('parts') and norm(r['file']) == norm(src)), None)   # 錄音機續錄接起來的
    files = [common.source_path(sp_, {'source': f}) for f in (j or a)['parts']] if j or a else [common.source_path(sp_, {'source': src})]
    starts, gaps = ([float(x) for x in j['starts']], [float(x) for x in j['gaps']]) if j else ([0.0], [])
    if a:                                                   # 接縫空檔記在接合檔旁的 .src（rec_join）
        try:
            with open(common.source_path(sp_, {'source': a['file']}) + '.src', encoding='utf-8') as f: gaps = [float(x) for x in f.read().strip().split('|gaps=')[1].split(',') if x]
        except Exception: gaps = []
        gaps = (gaps + [0.0] * len(files))[:len(files) - 1]
        for f, g in zip(files, gaps):
            m = common.wav_meta(f)
            if not m.get('nsamp'): return None
            starts.append(starts[-1] + m['nsamp'] / float(m['sr']) + g)
    ids = [fp(f) for f in files]
    if not all(ids): return None
    pick = 'ch=%s|st=%s|join=%s' % (common.main_channels(sp_) if explicit else [], ma.get('stream') if explicit else None, j.get('stream') if j else None)
    fa = [[a_, b] for a_, b, _w in common.main_fills(sp_, root)]                 # 77-g2：總混音缺段用分軌補過的位置（錄音機時間）；沒有缺＝不寫這兩欄。fill＝長度（-77 前幾版只記這個），fill_at＝簽章裡代表「聽過的」（77fix5）
    return dict({'content': ids, 'pick': pick, 'off': float(ma.get('offset_s') or 0) if explicit else 0.0,
                 'starts': starts, 'gaps': gaps}, **({'fill': [round(b - a_, 1) for a_, b in fa], 'fill_at': fa} if fa else {}))


def same_sound(old, new, grown=False):
    """old（簽章）跟 new（現在）是不是同一段聲音。grown＝後面接了新段落：舊的各段仍在最前面就算。
    總混音缺段用分軌補的範圍不一樣（fill_at）也算同一段（77fix5）：原本的字照樣對，只補聽多出來的那幾段（fill_gaps）。以前算「換了聲音」＝不平移、整支重聽、蓋掉改過的字。"""
    if not new or ('mix' in old) != ('mix' in new): return False
    if 'mix' in new:
        if old['content'] != new['content'] or old.get('strength') != new.get('strength'): return False
        d = [old['mix'][k] - new['mix'][k] for k in new['mix']]; return max(d) - min(d) <= AM_TOL_S   # 各支麥移一樣多＝合成出來的聲音一樣、只是位置變了
    n = len(old['content'])
    if not (new['content'][:n] == old['content'] and (grown or n == len(new['content']))): return False
    a, b = old.get('pick', ''), new.get('pick', '')
    return a == b or (grown and a.split('|join=')[0] == b.split('|join=')[0])


def time_map(old, new, origin=0.0):
    """舊時間 → 新時間。origin＝時間軸原點移了多少：用分軌補的那幾段（fill_at）聲音來自分軌，只跟著原點移，不跟總混音走。主混音偏移變＝整體平移；續錄接縫變＝各段各自平移（這段的開頭在舊時間軸的哪裡就屬於哪段）。沒動回 None。"""
    if not new: return None
    if 'mix' in new:
        x = [old['mix'][k] - new['mix'][k] for k in new['mix']]; n, d, cut = 1, [sum(x) / len(x)], [0.0]
    else:
        n = len(old['content'])
        d = [(new['starts'][k] - new['off']) - (old['starts'][k] - old['off']) for k in range(n)]
        cut = [old['starts'][k] + (max(0.0, -old['gaps'][k - 1]) if k else 0.0) - old['off'] for k in range(n)]   # 重疊裁掉的接縫：這段聲音從裁完的地方開始
    fl = old.get('fill_at') or []
    if any(abs(x - origin) > MOVE_S for x in d) and fl:      # 補段當成多出來的幾段，各段照自己的量移（剪口備份的換算紀錄 cuts_log 也是這個格式）
        at = sorted({min(0.0, cut[0]), *cut, *(t for x in fl for t in x)}); d = [origin if any(a <= t < b for a, b in fl) else d[max(k for k in range(n) if k == 0 or t >= cut[k] - 1e-6)] for t in at]; cut, n = at, len(at)
    if all(abs(x) <= MOVE_S for x in d): return None
    def part(t):
        k = 0
        while k + 1 < n and t >= cut[k + 1] - 1e-6: k += 1
        return k
    def f(t, ref=None): return round(max(0.0, float(t) + d[part(float(t) if ref is None else float(ref))]), 3)
    f.shifts, f.cuts = d, cut
    return f


GAP_S = 0.3                                          # 補的段落差不到這麼多秒＝同一段（對齊每次差幾十毫秒），不為它補聽


def iv_sub(xs, ys):
    """時間範圍 xs 扣掉 ys，剩下 ≥ GAP_S 的"""
    out = [list(x[:2]) for x in xs]
    for c, d in (y[:2] for y in ys): out = [q for a, b in out for q in ([a, min(b, c)], [max(a, d), b]) if q[1] > q[0]]
    return sorted(q for q in out if q[1] - q[0] >= GAP_S)


def fill_heard(sig, now, segs):
    """逐字稿聽過的補段（現在的時間）。簽章沒有 fill＝那時候還沒有補（-76 或更早），一段都沒聽過；只有長度的（-77 前幾版）＝長度對得上、裡面有字的才算聽過。"""
    if 'fill_at' in sig: return sig['fill_at']
    old, new = sig.get('fill') or [], (now or {}).get('fill_at') or []
    return [[a, b] for a, b in new if any(abs(b - a - n) <= 1.0 for n in old) and any(a <= (w[0] + w[1]) / 2 < b for g in segs for w in g.get('w') or [])]


def fill_gaps(sig, now, segs, lo):
    """總混音補上聲音、逐字稿還沒聽過的段落 [[起, 迄]…]；lo＝逐字稿從哪裡開始聽（更前面的等開始時間往前移再說）"""
    return iv_sub([[max(a, lo), b] for a, b in (now or {}).get('fill_at') or [] if b > lo], fill_heard(sig, now, segs))


def map_differs(tm, f):
    """av_sync 的 talk/time_map.json（只代表這一次對齊）跟我們照簽章算的是否不一致（差超過 0.03 秒）。"""
    segs = sorted(tm.get('segs') or [], key=lambda x: x['t0'])
    if tm.get('reason') and not segs: return bool(f)
    def theirs(t):
        v = 0.0
        for k, x in enumerate(segs):
            if k == 0 or t >= x['t0'] - 1e-6: v = x['shift']
        return v
    pts = [x['t0'] + 0.01 for x in segs] + ([c + 0.01 for c in f.cuts] if f else []) + [1e5]
    return any(abs((f(t) if f else t) - t - theirs(t)) > 0.03 for t in (max(30.0, p) if p < 30 else p for p in pts))


def _mv_words(ws, f):
    return [[f(w[0]), f(w[1], w[0])] + list(w[2:]) for w in ws or []]


def _mv_segs(segs, f):
    for g in segs:
        if not isinstance(g, dict): continue
        s0 = g.get('s')
        for k in ('w', 'old_w'):
            if g.get(k): g[k] = _mv_words(g[k], f)
        if s0 is not None:
            g['s'] = f(s0)
            if g.get('e') is not None: g['e'] = f(g['e'], s0)


def _mv_aux(rows, f):
    """captions/breaks.json（r）與 timing.json（ws、r0、r1）"""
    for x in rows:
        ref = x.get('ws')
        for k in ('r', 'ws'):
            if x.get(k) is not None: x[k] = f(x[k])
        for k in ('r0', 'r1'):
            if x.get(k) is not None: x[k] = f(x[k], ref)


_mv_cuts = common.mv_cuts


cut_origin = common.cut_origin


# ---- 時間平移的換檔（recheck，cuts 區回報）：要改十來個檔，以前一個一個存、全部存完才更新簽章——存到一半被關掉／當機／Windows 檔案被別的程式開著，
# 已經移過的檔下次會再被移一次（逐字稿跟剪口錯位，沒有任何提示）。現在：新內容先全部寫成各檔旁邊的暫存檔（原檔都還沒動）→ 寫下清單（寫成＝決定要換）
# → 一個一個換上去 → 刪清單。清單還在＝換檔沒換完：下次一開始先換完（不重算，換過的不再動），所以不會移兩次。 ----
TMAP, RT_LOG, RT_EXT = os.path.join(T, 'time_map.json'), os.path.join(T, 'retime_pending.json'), '.retime'


def _rel(p):
    """清單裡的路徑：專案裡的記相對路徑（專案資料夾之後搬了位置也接得起來）"""
    a, root = os.path.abspath(p), os.path.abspath(PROJ)
    return os.path.relpath(a, root).replace('\\', '/') if os.path.normcase(a).startswith(os.path.normcase(root) + os.sep) else a


def _abs(p): return p if os.path.isabs(p) else os.path.join(PROJ, *p.split('/'))


def _stat(p):
    try: st = os.stat(p); return [st.st_size, st.st_mtime_ns]
    except OSError: return None


def retime_finish(resumed=False):
    """清單還在＝換檔還沒換完（這次剛寫好清單；或上次換到一半）：把還沒換上去的換完，印出 run_pipeline 要讀的那幾行，刪清單。回是否有做。
    換過的檔（暫存檔已經不在）不再動 → 重來幾次結果都一樣。檔案一直被別的程式開著＝講清楚、結束（清單留著，下次接著換）。"""
    j = load_json_or(RT_LOG)
    if not isinstance(j, dict) or not isinstance(j.get('files'), list): return False
    if resumed: print('上次的時間平移換檔沒有換完 → 接著換完（不重算、換過的不再動）', flush=True)
    for r in j['files']:
        tmp, p = _abs(r['tmp']), _abs(r['to'])
        if not os.path.exists(tmp): continue                        # 這個換過了
        cur = _stat(p)
        if cur != r.get('was'):                                     # 換到一半的空檔裡這個檔被改過（多半是在 App 裡改字）或刪掉了
            if cur is None:                                         # 刪掉的不救回來
                try: os.remove(tmp)
                except OSError: pass
                continue
            try: shutil.copy2(p, p + '.before_retime')              # 改過的那份留著，不默默蓋掉
            except OSError: sys.exit('⚠ ' + common.msg('retime.busy') % os.path.basename(p))
            print('⚠ ' + common.msg('retime.conflict') % (os.path.basename(p), os.path.basename(p) + '.before_retime'), flush=True)
        for i in range(6):                                          # 被別的程式開著（防毒掃描、預覽…多半一下子）：前後等 3 秒
            try: os.replace(tmp, p); break
            except FileNotFoundError: break                         # 另一個行程剛換過
            except PermissionError:
                if i == 5: sys.exit('⚠ ' + common.msg('retime.busy') % os.path.basename(p))
                time.sleep(0.2 * (i + 1))
    for p, t in (j.get('utime') or {}).items():
        try: os.utime(_abs(p), ns=(int(t[0]), int(t[1])))
        except (OSError, ValueError, TypeError, IndexError): pass
    n = int(j.get('unmoved') or 0)
    print('聲音在時間軸上的位置變了（%s 秒）→ 逐字稿時間跟著平移，不重聽；字幕會重新產生' % '、'.join('%+.3f' % float(x) for x in j.get('shifts') or []), flush=True)
    print('retimed=1 cuts_unmoved=%d' % n, flush=True)                # run_pipeline 讀這行：重跑字幕、任務列提醒
    if n: print('⚠ ' + common.msg('retime.cutsUnmoved').replace('{n}', str(n)), flush=True)
    try: os.remove(RT_LOG)                                            # 最後才刪：前面任何一步斷掉，下次都會再來一遍（多印一次沒關係，少印字幕就不會重做）
    except OSError: pass
    return True


def retime_commit(writes, shifts, unmoved):
    """writes＝[(路徑, 內容, json.dump 的參數)]。全部先寫成暫存檔，任何一個寫不成（磁碟滿…）＝收掉暫存檔、原樣丟錯，什麼都沒動。"""
    global ORIGIN_REST
    keep = {}
    if ORIGIN_REST is not None:                                       # 原點平移量跟著這次換檔一起清掉（time_map.json 的修改時間要維持：--since 靠它認「這一次對齊寫的」）
        st = os.stat(TMAP); writes = writes + [(TMAP, ORIGIN_REST, dict(ensure_ascii=False, indent=1))]; keep[_rel(TMAP)] = [st.st_atime_ns, st.st_mtime_ns]
    rows = []
    try:
        for p, x, kw in writes:
            was = _stat(p); common.save_json(p + RT_EXT, x, **kw); rows.append({'tmp': _rel(p + RT_EXT), 'to': _rel(p), 'was': was})
        common.save_json(RT_LOG, {'v': 1, 'files': rows, 'utime': keep, 'shifts': [float(x) for x in shifts], 'unmoved': int(unmoved)}, ensure_ascii=False)
    except BaseException:
        import glob
        for q in [x for _p, _x, _kw in writes for x in glob.glob(glob.escape(_p + RT_EXT) + '*')]:   # 暫存檔（含寫到一半的）都收掉
            try: os.remove(q)
            except OSError: pass
        raise
    ORIGIN_REST = None
    retime_finish()


def read_origin():
    """av_sync 記在 talk/time_map.json 的原點平移量（origin 秒）：手動的剪口已經由它跟著移過這麼多。回 (秒, 拿掉 origin 之後要存回去的內容；沒有＝None)。
    recheck：以前一讀就清掉——之後平移沒做完（被關掉、存檔失敗）這個量就永遠不見、剪口差這麼多。現在跟平移的換檔一起清（retime_commit），或確定這次用不到才清（drop_origin）。"""
    m = load_json_or(TMAP)
    if not isinstance(m, dict) or not (m.get('origin') or m.get('seam')): return 0.0, None
    SEAM[:] = m.pop('seam', None) or []; return float(m.pop('origin', None) or 0), m


SEAM = []                                            # 77fix7：續錄接縫換位置，看畫面剪的／接點微調已經由 av_sync 逐段移過（common.move_seam）


def tl_now(t, end=False):
    """看畫面剪的東西原本在 t（逐字稿的舊時間），av_sync 已經把它移到哪裡；換算不過來＝None"""
    x, org = float(t), 0.0
    for q in SEAM:
        x = common.seam_at(q, x + q['org'] - org, end); org = q['org']
        if x is None: return None
    return x + ORIGIN - org


def tx_left():
    """接縫換了位置、逐字稿卻要重聽（沒有平移）：選逐字稿剪的剪口留在原位，要講有幾個"""
    if not SEAM: return
    far = lambda v, end: isinstance(v, (int, float)) and (lambda x: x is None or abs(x - v) > MOVE_S)(tl_now(v - ORIGIN, end))
    n = sum(1 for f in ('manual_cuts.json', 'manual_cuts_raw.json') for x in [load_json_or(os.path.join(T, f))] if isinstance(x, list) for e in x if isinstance(e, dict) and cut_origin(e) == 'tx' and (far(e.get('src_a'), False) or far(e.get('src_b'), True)))
    if n: print('retimed=1 cuts_unmoved=%d' % n, flush=True); print('⚠ ' + common.msg('retime.cutsUnmoved').replace('{n}', str(n)), flush=True)


def drop_origin():
    """這次不用平移（沒有簽章、要重聽…）：原點平移量照舊清掉，下次不會再算一次。"""
    global ORIGIN_REST
    if ORIGIN_REST is None: return
    st = os.stat(TMAP); common.save_json(TMAP, ORIGIN_REST, ensure_ascii=False, indent=1); os.utime(TMAP, ns=(st.st_atime_ns, st.st_mtime_ns)); ORIGIN_REST = None


if '--ranges' not in args: retime_finish(resumed=True)             # 只聽寫指定段落（字幕）不讀這些檔，留給下一次流程接


def bak_time(t, segs):
    """自動存檔裡的逐字稿（t＝存的時間）能不能換回來（int77c）。存了之後影音對齊又移過時間 → 把備份換算到現在的位置再用，
    不然簽章說「已經在新位置」、檔案卻是舊位置，字幕與剪口整片錯開。存了之後整支重聽過、或接了新段落＝內容不是現在這段聲音，不能用（回 None）。"""
    sig = load_json_or(SIGP)
    if not isinstance(sig, dict) or sig.get('pending') or not isinstance(segs, list): return True
    if t < float(sig.get('at') or 0): return None
    hd = sig.get('head') or {}
    if t < float(hd.get('t') or 0):                                        # 補聽前面那段／補段之前存的備份：照用（改過的字在裡面），那幾段再補一次
        sig['cfg'] = dict(sig.get('cfg') or {}, from_s=hd['from_s']); sig.update({k: hd[k] for k in ('fill_at',) if k in hd}); sig.pop('head'); common.save_json(SIGP, sig, ensure_ascii=False, indent=1)
        if not os.path.exists(EXTP): common.save_json(EXTP, {'front': True})
    hs = [h for h in sig.get('hist') or [] if t < h['t']]; f = time_map(dict(sig, **hs[0]['pos'], fill_at=hs[0].get('fill_at')), sig, sum(float(h.get('origin') or 0) for h in hs)) if hs else None
    if not f: return True
    _mv_segs(segs, f); return segs


if '--ranges' not in args:
    for _bp in [MIXP, OPP] + [os.path.join(T, _f) for _f in (sorted(os.listdir(T)) if os.path.isdir(T) else []) if _f.startswith('transcript_') and _f.endswith('.json') and _f not in ('transcript_mix.json', 'transcript_extend.json', 'transcript_edits.json')]:
        try:                                                            # 逐字稿檔壞了（上次寫到一半斷電、被改壞）：以前每次跑到這步都當掉。換回自動存檔裡的備份；沒有備份＝當成沒有這個檔，這次重新聽寫／重新分字
            if os.path.exists(_bp): common.load_json(_bp)
        except common.BadJsonError:
            try: _bj, _bn = common.heal_json(PROJ, _bp, must=True, pick=bak_time)
            except common.BadJsonError as _e: sys.exit(str(_e))        # 專案資料夾寫不進去（唯讀、磁碟滿、被鎖住）：壞檔換不掉，白話說明後停在這一步
            if _bn: print(_bn + ('' if _bj is not None else common.msg('cm.104')), flush=True)
        except OSError: pass

ORIGIN, ORIGIN_REST = read_origin() if os.path.exists(MIXP) and '--ranges' not in args else (0.0, None)


def translate(f):
    """靠時間定位的檔一起平移：逐字稿（含原始備份、開頭段、_stale 裡的舊講者檔）、改字復原紀錄與它的備份、手動斷點、手動字幕時間、從逐字稿產生的剪口。
    看畫面手動剪的（時間軸剪口、剪刀、換機位）不動。文字一個都不動。這裡只算不寫：回（分不出來源、沒有跟著移的剪口數，要寫的檔）。
    原點平移（ORIGIN）：所有手動的已經由 av_sync 一起移過，這裡只補「逐字稿跟原點移得不一樣多」的差（一樣多＝什麼都不用補）。"""
    m = (lambda t: f(t - ORIGIN)) if ORIGIN else f; still = ORIGIN and all(abs(x - ORIGIN) <= MOVE_S for x in f.shifts)
    todo = {}                                                  # 路徑 → 改法
    for d in (T, os.path.join(T, '_stale')):
        for n in sorted(os.listdir(d)) if os.path.isdir(d) else []:
            if n == 'opening_mix.json' or (n.startswith('transcript_') and n.endswith('.json') and n not in ('transcript_edits.json', 'transcript_extend.json')):
                todo[os.path.join(d, n)] = _mv_segs
    for n in ('breaks.json', 'timing.json'): todo[os.path.join(PROJ, 'captions', n)] = _mv_aux
    HP = os.path.join(T, 'transcript_edits.json'); hist = load_json_or(HP)
    for h in hist or []:
        for x in [h] + list(h.get('segs') or []) + [y for g in h.get('batch') or [] for y in g.get('segs') or []]:
            s0 = x.get('s')
            if x.get('old_w'): x['old_w'] = _mv_words(x['old_w'], f)
            if s0 is not None: x['s'] = f(s0)
        for p in (h.get('bak') or {}).values(): todo[p] = _mv_segs
        for k, p in (h.get('aux') or {}).items():
            if p: todo[p] = _mv_aux
    done, unmoved, marks = [], 0, []                            # marks＝有跟著移的剪口原本的邊界
    def bounds(x):
        for y in x if isinstance(x, list) else x.values() if isinstance(x, dict) else []: bounds(y)
        if isinstance(x, dict): marks.extend(x[k] for k in ('src_a', 'src_b') if isinstance(x.get(k), (int, float)))
    for n in ('cleanup_plan.json', 'cut_plan.json', 'cut_skipped.json'):
        p = os.path.join(T, n); x = load_json_or(p)
        if isinstance(x, (list, dict)): bounds(x); _mv_cuts(x, f); done.append((p, x))
    marks[:] = [t + ORIGIN for t in marks]                      # 下面兩類檔已經跟著原點移過
    with_tx = bool(SEAM) and all(x is not None and abs(x - f(t)) <= MOVE_S for q in SEAM[:1] for c in q['cut'] for t in [c + 0.1 - q['org']] for x in [tl_now(t)])      # 看畫面的跟逐字稿移得一樣多＝分不出來源的也已經在對的位置
    for n in ('manual_cuts.json', 'manual_cuts_raw.json'):
        p = os.path.join(T, n); x = load_json_or(p)
        if not isinstance(x, list): continue
        rows = [e for e in x if isinstance(e, dict)]; mv = [e for e in rows if cut_origin(e) == 'tx']
        unmoved += sum(1 for e in rows if not cut_origin(e))
        if mv and not still: bounds(mv); _mv_cuts(mv, m); done.append((p, x))
    if not still: done.append(common.cuts_log(PROJ, {'d': [float(x) for x in f.shifts], 'cut': [float(x) for x in f.cuts], 'pre': ORIGIN}))   # 之後手動剪口檔壞掉、換回更早的備份時照這筆換算
    for n in ('talk/timeline_edits_manual.json', 'speaker_switch/timeline_edits.json'):   # 拖接點是手動的；但接點若正是逐字稿剪口，紀錄的位置要跟著走，重套時才找得到
        p = os.path.join(PROJ, *n.split('/')); x = load_json_or(p)
        if not isinstance(x, list): continue
        hit = [h for h in x if isinstance(h, dict) and h.get('op') == 'roll' and isinstance(h.get('src'), (int, float)) and any(abs(h['src'] - m) <= 0.05 for m in marks)] if not SEAM else []
        for h in hit: h['src'] = m(h['src'])
        for h in x if SEAM and not with_tx else []:            # 接縫換過：接點已經移到 tl_now，只補跟逐字稿差的
            if not isinstance(h, dict) or h.get('op') != 'roll' or not isinstance(h.get('src'), (int, float)): continue
            t = next((t - ORIGIN for t in marks if tl_now(t - ORIGIN) is not None and abs(h['src'] - tl_now(t - ORIGIN)) <= 0.05), None)
            if t is not None: h['src'] = round(h['src'] - tl_now(t) + f(t), 4); hit.append(h)
        if hit: done.append((p, x))
    for p, fn in todo.items():
        x = load_json_or(p)
        if not isinstance(x, list): continue
        fn(x, f); done.append((p, x))
    if hist is not None: done.append((HP, hist))
    p = os.path.join(T, 'chapters.json'); x = load_json_or(p)      # 章節切點與挑好的句子也是逐字稿的時間
    if isinstance(x, dict) and x.get('chapters'):
        for c in x['chapters']:
            if isinstance(c.get('rec_s'), (int, float)): c['rec_s'] = f(c['rec_s'])
        done.append((p, x))
    p = os.path.join(T, 'reel_picks.json'); x = load_json_or(p)
    if isinstance(x, dict) and x.get('picks'): x['picks'] = [[f(w[0]), f(w[1], w[0])] + list(w[2:]) for w in x['picks']]; done.append((p, x))
    return (0 if still or with_tx else unmoved), [(p, x, dict(ensure_ascii=False, indent=None if p == HP else 1)) for p, x in done]   # 全部讀完算完才交出去寫（retime_commit）


def move_to(sig, new):
    """同一段聲音換了位置：平移並更新簽章的位置。回是否有平移。"""
    f = time_map(sig, new, ORIGIN)
    if not f and ORIGIN:                                      # 原點移了、聲音在時間軸上卻沒動：跟著逐字稿剪的那些要留在原位
        f = lambda t, ref=None: round(float(t), 3)
        f.shifts, f.cuts = [0.0], [0.0]
    if not f: return False
    unmoved, writes = translate(f)
    e = load_json_or(EXTP)
    if e and e.get('from_s'): writes.append((EXTP, dict(e, from_s=f(e['from_s'])), {}))
    sig['hist'] = (sig.get('hist') or [])[-19:] + [{'t': round(time.time(), 3), 'pos': {k: sig[k] for k in ('mix', 'off', 'starts', 'gaps') if k in sig}, **({'fill_at': sig['fill_at'], 'origin': ORIGIN} if sig.get('fill_at') else {})}]   # 什麼時候、從哪個位置移走的（bak_time：換回更早的備份時要跟著移）
    fs = float((sig.get('cfg') or {}).get('from_s') or 0)
    if fs or (float(sig.get('off') or 0) > GAP_S and f(0.0) > GAP_S): sig['cfg'] = dict(sig.get('cfg') or {}, from_s=f(fs))   # 逐字稿從哪裡開始聽的，也跟著聲音移。總混音比分軌早開錄、開頭以前被裁掉的（off>0）：現在留下來了，那一段沒聽過
    if sig.get('fill_at'):                                   # 聽過的補段（裡面的字也是）只跟著原點移；總混音蓋過來的地方不算補段了，那幾句記在 overrun（cut_overrun 拿掉重複的句子）
        was, nf, gone = sig['fill_at'], new.get('fill_at') or [], []
        for a, b in was:
            if not any(x < b + ORIGIN and y > a + ORIGIN for x, y in nf): continue      # 這一段整段沒有補了：字都留著
            if a > GAP_S: gone.append([a + ORIGIN, f(a - 0.01) + 0.01])
            gone.append([f(b + 0.01) - 0.01, b + ORIGIN])
        gone = iv_sub([x for x in gone if x[1] > x[0]], nf); sig['fill_at'] = iv_sub([[round(a + ORIGIN, 3), round(b + ORIGIN, 3)] for a, b in was], gone)
        at, had = lambda t, xs: any(a <= t < b for a, b in xs), {tuple(x) for x in sig.pop('overrun', [])}
        ov = [[int(round(f(g['s']) * 1000)), int(round(f(g['e'], g['s']) * 1000))] for g in load_json_or(MIXP) or [] for m in [(g['s'] + g['e']) / 2] if (int(round(g['s'] * 1000)), int(round(g['e'] * 1000))) in had or (at(m, was) and at(m + ORIGIN, gone))]
        if ov: sig['overrun'] = ov
    if sig.get('open_s'): sig['open_s'] = f(sig['open_s'])
    if sig.get('head'):
        h = sig['head']; sig['head'] = dict(h, from_s=f(h['from_s']) if h.get('from_s') else 0.0, **({'fill_at': [[f(a), f(b, a)] for a, b in h['fill_at']]} if 'fill_at' in h else {}))
    if 'mix' in sig: sig['mix'] = dict(new['mix'])
    else: sig.update(off=new['off'], starts=list(new['starts'][:len(sig['content'])]), gaps=list(new['gaps'][:len(sig['content']) - 1]))
    writes.append((SIGP, sig, dict(ensure_ascii=False, indent=1)))    # 簽章排最後
    retime_commit(writes, f.shifts, unmoved)                          # 換檔、印「retimed=1 …」
    return True


WANT = model_now()                                  # 開跑時打算用的模型（辨識失敗退回 Whisper 時，used 會跟它不同）


def new_sig(sound, lang):
    return dict(sound or {}, v=1, lang_set=LSET, lang=lang, want=WANT, used=model_now(), cfg=settings_now())


def first_sig(now):
    """舊專案第一次補寫的簽章：那份逐字稿是還不會補缺段的版本做的 → 補的段落一段都沒聽過"""
    s = new_sig(now, common.content_lang(spec) or 'zh'); s.pop('fill', None); s.pop('fill_at', None); return s


def old_default(sig):
    """asrst：預設模型 large-v3 → turbo。專案沒指定模型、逐字稿是舊預設做的＝沿用（不因為預設改了就重聽）。"""
    return (not common.get_path(spec, 'talk.transcript.model') and model_now() == ['whisper', 'large-v3-turbo']
            and ['whisper', 'large-v3'] in (sig.get('want'), sig.get('used')))


def other_machine(sig):
    """recheck：逐字稿是另一種電腦的引擎做的（Mac 預設 Qwen3-ASR、Windows 只有 Whisper）＝沿用，不因為換了電腦就整支重聽、蓋掉改過的字。
    算「換了電腦」：簽章記的引擎跟這台現在會用的不同，而且這台用的不是使用者指定的（專案沒指定引擎；或指定的這台跑不了、退回 Whisper）。
    指定了、這台也跑得了＝使用者要換引擎，照舊重聽。想用這台的引擎重做＝單獨按逐字稿。"""
    now = model_now(); olds = [x for x in (sig.get('want'), sig.get('used')) if isinstance(x, list) and len(x) == 2]
    return bool(olds) and all(o[0] != now[0] for o in olds) and ENGINE_ASKED != engine


def why_relisten(sig, now):
    """簽章對不上的原因；None＝可以沿用"""
    if sig.get('pending'): return '上次重聽沒有做完'
    if sig.get('v') != 1: return '簽章版本不同'
    if sig.get('redo'): return '改過設定或上次沒有做完，還沒重聽'
    if not same_sound(sig, now): return '收音內容變了'
    if (sig.get('lang_set') != 'auto') if LSET == 'auto' else (sig.get('lang') != LSET): return '語言改了'
    if model_now() not in (sig.get('want'), sig.get('used')) and not old_default(sig) and not other_machine(sig): return '辨識模型改了'
    a, b = sig.get('cfg') or {}, settings_now()
    ch = sorted(k for k in set(a) | set(b) if k != 'from_s' and a.get(k) != b.get(k))   # from_s（開始時間）改了不重聽：往前移的只補聽前面那段（front_gap），往後移的本來就聽過
    return '辨識設定改了（%s）' % '、'.join(ch) if ch else None


def front_gap(sig):
    """開始時間（podcast.start_s）比逐字稿當初開始聽的位置早＝前面有一段沒聽過 → 回當初開始聽的位置（秒）；都聽過了回 None。"""
    b = float((sig.get('cfg') or {}).get('from_s') or 0)
    return b if b > max(0.0, start) + 0.3 else None


def ext_front(e):
    """transcript_extend.json 只是「前面有一段要補聽」的記號（不是接了新段落、也不是要整支重聽）"""
    return bool(e) and bool(e.get('front')) and not e.get('full') and not e.get('from_s')


def edited_n(): return common.tx_edited(PROJ, spec)                  # 使用者改過幾句


def fill_say(code, iv, *a):
    """補段的提醒（run_pipeline 收進任務區）：第一個 % 之前的字用來認這一行"""
    print('⚠ ' + common.msg(code) % ((len(iv), sum(b - x for x, b in iv), common.fills_text(iv)) + a), flush=True)


def other_sound(old, new):
    """收音換成另一個檔了（原始檔一支都不一樣）。只換聲道、混音強度、接了新段落＝還有同一支檔，剪口的時間照樣對。"""
    ids = lambda s: {str(x).split('#')[0] for x in (s or {}).get('content') or []}
    a, b = ids(old), ids(new)
    return bool(a and b) and not a & b


def warn_old_cuts(since):
    """換成另一個檔之前（since）剪的手動剪口：保留、照原本秒數剪，但要講清楚有幾筆。看畫面剪的不算（畫面沒換）。印給 run_pipeline 讀（read_retime）。"""
    import datetime
    def when(e):
        try: return datetime.datetime.fromisoformat(str(e['at']).replace('Z', '+00:00')).timestamp()
        except Exception: return 0.0
    n = sum(1 for f in ('manual_cuts.json', 'manual_cuts_raw.json') for x in [load_json_or(os.path.join(T, f))] if isinstance(x, list)
            for e in x if isinstance(e, dict) and cut_origin(e) != 'tl' and when(e) < since)
    if not n: return
    print('cuts_oldsound=%d' % n, flush=True)
    print('⚠ ' + common.msg('retime.cutsOldSound').replace('{n}', str(n)), flush=True)


if '--retime' in args:                              # 影音對齊前後由 run_pipeline 叫：舊專案先記下現在的位置，對齊改了位置就平移；不載模型
    if os.path.exists(MIXP):
        sig, now, ext = load_json_or(SIGP), sound_now(), load_json_or(EXTP)
        if sig is None:
            drop_origin()                                               # 沒有簽章＝以現在的位置為準，之前的原點平移量不算（先清再記簽章：清不掉就整個重來，不會留下「有簽章、原點量還在」）
            if (ext or {}).get('full'): common.save_json(EXTP, dict(ext, sound=True))       # 對齊之前就有的記號＝插了新段落（common.mark_appended），聲音真的變了；逐字稿那步才留的＝舊專案改了設定，聲音沒變（問的時候 hold=0）
            elif now: common.save_json(SIGP, first_sig(sound_now(True)), ensure_ascii=False, indent=1)
        elif not sig.get('pending'):
            # --since：這次影音對齊開始的時間；比它新的 time_map.json 才是這一次寫的
            TMP = os.path.join(T, 'time_map.json'); since = float(args[args.index('--since') + 1]) if '--since' in args else None
            tm = load_json_or(TMP) if since is not None and os.path.exists(TMP) and os.path.getmtime(TMP) >= since - 1 else None
            if same_sound(sig, now, grown=bool(ext) and not ext.get('full') and not ext_front(ext)):
                if tm is not None and map_differs(tm, time_map(dict(sig, fill_at=None), now)):
                    print('⚠ talk/time_map.json 跟照簽章算的平移量不一致 → 照簽章算的做（%s）' % json.dumps(tm, ensure_ascii=False), flush=True)
                move_to(sig, now)
                if ((ext or {}).get('full') or ext_front(ext)) and os.path.exists(EXTP): os.remove(EXTP)   # 同一批聲音只是位置變了：不用整支重聽
                gaps = fill_gaps(sig, now, load_json_or(MIXP) or [], max(0.0, start - cfg['pre_roll_s']))
                if (front_gap(sig) or gaps) and not os.path.exists(EXTP): common.save_json(EXTP, {'front': True})   # 開始時間往前移、總混音補上了新的段落：逐字稿步驟下次要補聽（不能因為「已完成」被略過）
                if gaps and since is not None: fill_say('asr.fill.todo', gaps)
            else:
                if other_sound(sig, now): warn_old_cuts(time.time())
                else: tx_left()
                if tm and tm.get('reason') and not tm.get('segs'):                      # 對齊說換算不出來、我們也算不出來 → 逐字稿步驟要重聽
                    common.save_json(EXTP, {'full': True})
                    print('⚠ 聲音變了、舊時間換算不出來（%s）→ 逐字稿標成要重聽' % tm['reason'], flush=True)
                elif now and since is not None and not (ext or {}).get('from_s'):           # 77fix5：換了聲音以前什麼都不說、也沒有記號
                    common.save_json(EXTP, {'full': True}); print('⚠ ' + common.msg('retime.soundChanged'), flush=True)
        else: tx_left()
    drop_origin()
    sys.exit(0)

mix = common.main_audio(spec, PROJ)
if not mix or not os.path.exists(mix): sys.exit(common.no_main_audio_msg(spec))
speakers = [sp for sp in common.get_path(spec, 'podcast.speakers', []) if common.get_path(sp, 'audio.file')]
names = [sp['name'] for sp in speakers]

# ---- 1) 各分軌音量（20ms RMS；有快取就不重算）----
LV, LV_BAD = {}, []                                                   # LV_BAD＝這次讀不到的分軌（講者名）
for sp in speakers:
    p = os.path.join(T, 'lv_%s.json' % sp['name'])
    try:
        _sa = common.spk_audio(spec, PROJ, sp, ff); _af, _ch, _st = _sa['file'], _sa['channel'], _sa['stream']   # mix90：對齊檔
        LV[sp['name']] = common.cached_levels(p, _af, lambda: (print('量分軌音量：', sp['name'], flush=True), common.track_levels(_af, _ch, _st, ff, 0.0, None))[1], common.lv_extra(_ch, _st))   # 簽章含聲道／stream（2026-11-20 mtp0 P0）
        if os.path.exists(p + '.bad'): os.remove(p + '.bad')
    except Exception as _e:
        # recheck（不卡住）：一條分軌讀不到（檔案不見、壞掉、沒複製完）不讓整份逐字稿失敗——這個人先當作沒講話、句子分給其他人，並講清楚。
        # 記號檔記下當時的檔案簽章：檔案換過／回來了，run_pipeline（speakers_unassigned）會自動重新分字，不用重聽
        LV_BAD.append(sp['name']); _f = str(common.get_path(sp, 'audio.file') or '')
        try:
            with open(p + '.bad', 'w', encoding='utf-8') as _h: _h.write(common.file_sig(_f))
        except OSError: pass
        print('⚠ ' + common.msg('asr.track.unreadable') % (sp['name'], os.path.basename(_f), str(_e)[:120]), flush=True)
LV_END = max((len(x) for x in LV.values()), default=0)               # -77：比較早停的分軌，之後當作這個人沒講話（以前標籤只到最早停的那條，後面跳過不辨識、分字歸錯人）
if LV: LV = {n_: common.quiet_tail(x_, LV_END, dict(common.VAD_DEFAULTS, **(common.get_path(spec, 'podcast.vad', {}) or {}))) for n_, x_ in LV.items()}
for _n in LV_BAD if LV else []: LV[_n] = [-120.0] * LV_END           # 讀不到的那條＝整條靜音（不會被判成在講話）；全部讀不到＝等於沒有分軌音量（LV 空）
ST = common.FRAME_S


def split_chunks(x):
    """asrfast：快速辨識開著＝60 秒一段，否則照舊呼叫（≤180 秒）。"""
    return asr_qwen.split_chunks(x, asr_qwen.FAST_CHUNK_S) if FAST else asr_qwen.split_chunks(x)


def qwen_model():
    """asrfast：快速辨識開著＝小顆 0.6B，否則照舊（1.7B）。"""
    return asr_qwen.Qwen(asr_qwen.FAST_REPO) if FAST else asr_qwen.Qwen()


# ---- asrst：現在在做什麼（任務列讀 run_state 的 stage、步驟紀錄印各階段耗時、結束一行總結） ----
T_RUN = time.time()
TIMES, CUR = {}, [None, 0.0]                 # 階段代碼 → 累計秒；目前階段
AUDIO = {'s': 0.0}                           # 這次實際辨識的聲音秒數
BUSY = [None]                                # 辨識期間同時在跑的重活（perf.BusyWatch）
STAGE_NAME = {'download': '下載模型', 'load': '載入模型', 'prep': '抽聲音／前處理', 'asr': '辨識', 'post': '開頭段／對字／分句'}


def dev_info():
    if engine == 'qwen': return {'device': 'mlx'}
    i = dict(getattr(asr, 'LOAD_INFO', {}) or {})
    return i or {'device': 'mlx' if str(DEV or '').startswith('mlx') else (DEV or '')}


def speed_model():
    """速度紀錄用的模型名（large-v3-turbo、Qwen3-ASR-1.7B…）。"""
    n = str(model_now()[1]).split('/')[-1]
    if engine == 'qwen': return n.replace('-8bit', '').replace('-4bit', '') if 'Qwen' in n else n
    return re.sub(r'^whisper-|-mlx$', '', n)


def stage(code, **kv):
    now = time.time()
    if code != CUR[0]:
        if CUR[0]:
            d = now - CUR[1]; TIMES[CUR[0]] = TIMES.get(CUR[0], 0.0) + d
            print('[階段] %s %.1f 秒' % (STAGE_NAME.get(CUR[0], CUR[0]), d), flush=True)
        CUR[:] = [code, now]
    f = getattr(common, 'step_stage', None)
    if BUSY[0] and BUSY[0].now: kv['busy'] = list(BUSY[0].now)
    if code and f: f(PROJ, 'transcript', dict(dev_info(), k=code, t=round(now, 1), **kv))


_last_dl = [0.0]


def on_asr_stage(kind, kv):
    if kind == 'download':
        if time.time() - _last_dl[0] < 1.5 and CUR[0] == 'download': return
        _last_dl[0] = time.time()
    stage(kind, **kv)


asr.ON_STAGE = on_asr_stage


def busy_text(codes):
    return '、'.join(common.msg('asr.busy.' + c) for c in codes)


def watch_busy():
    if BUSY[0]: return
    try:
        import perf
        BUSY[0] = perf.BusyWatch(PROJ, on_change=lambda n: n and print('[同時在跑] ' + busy_text(n), flush=True))
    except Exception: pass


class Progress:
    """辨識中的進度：每 2 秒寫一次狀態、每 30 秒印一行。done／total＝聲音秒數。"""
    def __init__(self, total, before=0.0):
        d = dev_info(); r = None
        try: r = asr.speed_ratio(d.get('device'), speed_model(), d.get('gpu', ''))
        except Exception: pass
        self.total, self.before, self.t0, self.ui, self.log = float(total), before, time.time(), 0.0, time.time()
        self.est = None if not r else list(asr.minutes_pair(r)) if hasattr(asr, 'minutes_pair') else None
        E = getattr(asr, 'Eta', None); self.eta = E(total, (r[0] + r[1]) / 2 if r else None) if E else None
        watch_busy()
        stage('asr', done_s=round(before), total_s=round(before + total), est=self.est)

    def __call__(self, done):
        now = time.time()
        if now - self.ui < 2 or done <= 0: return
        self.ui = now; el = now - self.t0
        left, live = self.eta.update(el, done) if self.eta else (None, False)
        kv = dict(done_s=round(self.before + done), total_s=round(self.before + self.total), est=self.est, el_s=round(el))
        if left is not None: kv['eta_s'] = round(left)
        if el >= 3: kv['per_hour'] = max(1, round(el / done * 60))          # 速度＝實際處理到的聲音÷經過時間（一開始就顯示，被拖慢看得出來）
        stage('asr', **kv)
        if now - self.log >= 30:
            self.log = now; a, b = self.before + done, self.before + self.total
            print(common.msg('asr.cpu.eta') % (int(a * 100 / max(b, 1)), round(a / 60), round(b / 60), max(1, round((left or 0) / 60))), flush=True)
            print('[速度] 處理到 %s／經過 %s（每小時素材約 %d 分）%s' % (mmss(a), mmss(el), max(1, round(el / done * 60)), '；同時：' + busy_text(BUSY[0].now) if BUSY[0] and BUSY[0].now else ''), flush=True)


def mmss(s):
    return '%d:%02d' % (int(s) // 60, int(s) % 60)


def summary():
    """結束時一行總結＋速度紀錄（下次預估用）。"""
    seen = []
    if BUSY[0]: seen = BUSY[0].stop(); BUSY[0] = None
    stage(None)
    a, total = AUDIO['s'], time.time() - T_RUN
    if a <= 0: return
    d = dev_info(); work = max(0.0, total - TIMES.get('download', 0.0) - TIMES.get('load', 0.0))
    dev = d.get('device', '') + ('（%s）' % d['gpu'] if d.get('gpu') else '') + ('（%s）' % d['reason'] if d.get('reason') else '')
    stages = '、'.join('%s %.0f 秒' % (STAGE_NAME[k], TIMES[k]) for k in STAGE_NAME if k in TIMES)
    line = common.msg('asr.summary') % (dev, speed_model(), mmss(a), stages, total, work / a * 60)
    line += common.msg('asr.summary.busy') % (busy_text(seen) if seen else common.msg('asr.busy.none'))
    print(line, flush=True)
    try:
        import perf
        run = {'device': d.get('device', ''), 'gpu': d.get('gpu', ''), 'model': speed_model(), 'audio_s': round(a, 1), 'work_s': round(work, 1), 'busy': seen}
        perf.speed_add(run if a >= 60 and run['device'] and not MIXED[0] and not RESUMED[0] else None, last=line)   # recheck：中途換 CPU、接著上次跑的那次不記（聲音只算剩下的、後段卻是整支，比值偏大）
        perf.record(PROJ, 'asr_summary', '', total, line=line, **{k + '_s': round(v, 1) for k, v in TIMES.items()})
    except Exception as e: print('（速度紀錄寫不進去：%s）' % e, flush=True)


model = None
DEV = None                                                     # winasr71：asr.load 回的裝置說明；'cpu'＝Windows 沒有 NVIDIA（run 才印預估剩餘時間）
LANG = None if LSET == 'auto' else LSET            # auto＝辨識前先偵測（detect_lang），之後 LANG 一定是具體語言
OPEN_END = None                                                    # 開頭那段的範圍（a0 起算），下面設定


TMP_PREFIX = 'atro_asr_'


class WavError(RuntimeError):
    """抽不出聲音（跟顯示卡無關，on_gpu 不接）"""


def tmp_sweep():
    """recheck：以前每次抽出來的暫存聲音都沒刪（1 小時約 115 MB）。現在用完就刪；被強制結束留下的，超過兩天的開跑時順手清。"""
    for base in (tempfile.gettempdir(), T):
        try:
            for n in os.listdir(base):
                d = os.path.join(base, n)
                if n.startswith(TMP_PREFIX) and os.path.isdir(d) and time.time() - os.path.getmtime(d) > 2 * 86400: shutil.rmtree(d, ignore_errors=True)
        except OSError: pass


def drop_wav(p):
    if p and os.path.basename(os.path.dirname(p)).startswith(TMP_PREFIX): shutil.rmtree(os.path.dirname(p), ignore_errors=True)


def wav16(path, a, b, gain_db=0.0):
    """抽成 16 kHz 單聲道的暫存檔（辨識引擎讀進去就刪，drop_wav）。系統暫存區抽不出來（多半是磁碟滿）＝改放專案的 talk 資料夾再試；還是不行＝說清楚哪支檔。"""
    cmd = [ff, '-nostdin', '-v', 'error', '-y', '-ss', '%.3f' % a] + (['-t', '%.3f' % (b - a)] if b else []) + ['-i', path, '-vn', '-ac', '1', '-ar', '16000']
    if gain_db: cmd += ['-af', 'volume=%ddB' % gain_db]
    err = ''
    for base in (None, T):
        try: d = tempfile.mkdtemp(prefix=TMP_PREFIX, dir=base)
        except OSError as e: err = str(e); continue
        p = os.path.join(d, 'a.wav')
        try: r = subprocess.run(cmd + [p], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        except OSError as e: shutil.rmtree(d, ignore_errors=True); raise WavError(common.msg('asr.wav.failed') % (os.path.basename(path), str(e)[:200]))
        err = (r.stderr or b'').decode('utf-8', 'replace').strip()[-2000:]
        if err: print(err, file=sys.stderr, flush=True)            # ffmpeg 自己印的訊息照舊留在步驟紀錄
        if r.returncode == 0 and os.path.exists(p): return p
        err = err[-300:] or 'ffmpeg %s' % r.returncode
        shutil.rmtree(d, ignore_errors=True)
        if base is None: print('抽聲音到系統暫存區失敗（%s）→ 改放專案的 talk 資料夾再試' % err.splitlines()[-1][:120], flush=True)
    raise WavError(common.msg('asr.wav.failed') % (os.path.basename(path), err.splitlines()[-1][:200] if err else '?'))


def run(wav, offset, vad, prompt=None, progress=False, prior=None, save=None):
    kw = {} if vad else {'hallucination_silence_threshold': 2.0}       # 不過 VAD（開頭段）：可疑字前後的長靜音跳過重解（Mac mlx 沒有 VAD，實測開頭 20～32 秒整段變亂碼）
    pr = None if engine == 'breeze' else (common.asr_prompt(LANG, cfg['initial_prompt'] if prompt is None else prompt) or None)   # Breeze 一給提示詞就壞（實測），一律不給；非中文不給中文預設提示
    if progress: stage('prep')
    try: _empty = os.path.getsize(wav) <= 1024                      # 只有檔頭（不到 0.03 秒）：這段範圍在聲音結尾之後（開始時間設得比總混音還長…）
    except OSError: _empty = False
    if _empty: drop_wav(wav); return list(prior or [])              # 沒有聲音可聽：不送進引擎（各家引擎遇到空聲音的反應不一樣），下面會提醒逐字稿是空的
    try:
        segs, _inf = model.transcribe(wav, language=LANG, beam_size=cfg['beam_size'], vad_filter=vad,
                                      condition_on_previous_text=cfg['condition_on_previous_text'], word_timestamps=True, initial_prompt=pr, **kw)
    finally: drop_wav(wav)                                          # transcribe() 回來時聲音已經整個讀進記憶體（faster-whisper／mlx 都是），暫存檔可以刪了
    res = list(prior or [])
    meter = None
    if progress:                                                   # asrst：transcribe() 回來時聲音分析（VAD／特徵）已做完＝之後才是辨識
        dur = float(getattr(_inf, 'duration', 0) or 0)
        AUDIO['s'] += dur
        meter = Progress(dur, max(0.0, offset - a0) if prior else 0.0) if dur > 0 else None
    after = res[-1]['e'] if res else None                          # asr77：續跑——after＝已記到的結尾
    def _safe(it):   # win07：faster-whisper 1.2 字時間對齊在退化片段（短視窗＋CUDA）丟 IndexError（find_alignment）→ 這個視窗收在已辨識的段，不讓整份逐字稿失敗
        try:
            yield from it
        except IndexError as e:
            print('Whisper 字時間對齊失敗，這個視窗（%.1f 秒起）只留前面已辨識的段：%s' % (offset, str(e)[:60]), flush=True)
    try:
        for s in _safe(segs):
            if common.is_hallucination(s.text, LANG, HALLU) and len(s.text) < (20 if LANG in ('zh', 'ja') else 45): continue   # 靜音處 Whisper 會把提示詞念出來，丟掉
            if s.end - s.start > 6 and len(s.text.strip()) < s.end - s.start: continue                  # 長段每秒不到 1 字＝靜音幻覺（「developa's」12 秒）
            g = {'s': round(s.start + offset, 2), 'e': round(s.end + offset, 2), 't': s.text.strip(), 'w': [[round(w.start + offset, 2), round(w.end + offset, 2), w.word] for w in (s.words or [])]}
            if after is not None: g = trim_before(g, after)
            if g is None: continue
            res.append(g)
            if save: save(res)
            if progress and len(res) % 100 == 0: print(len(res), '段', round(s.end + offset), '秒', flush=True)
            if meter: meter(s.end)
    finally:
        if save and len(res) > len(prior or []): save(res, True)   # 做完、出錯（顯示卡途中失敗）、被 Ctrl+C：辨識好的都先記下，接著跑不用重聽
    return res                                                     # 繁體轉換在最後（對齊之後）統一做


def trim_before(g, t):
    """asr77：續跑時往回多聽了 1 秒——中點落在已記到的結尾 t 之前的字丟掉（整句都在前面＝整句丟），不重複不漏。"""
    w = [x for x in g['w'] if (x[0] + x[1]) / 2 > t]
    if not g['w']: return g if (g['s'] + g['e']) / 2 > t else None
    if len(w) == len(g['w']): return g
    return dict(g, s=w[0][0], t=''.join(x[2] for x in w).strip(), w=w) if w else None


def opening_windows():
    """開頭一段切成重疊 2 秒的短視窗：[(t0, t1)]（錄音機秒）。"""
    ch, step, t0, ws = float(cfg['opening_chunk_s']), float(cfg['opening_chunk_s']) - 2.0, a0, []
    while t0 < a0 + cfg['opening_window_s'] + cfg['pre_roll_s']:
        ws.append((t0, t0 + ch)); t0 += step
    return ws


def merge_opening(per_window):
    """各視窗的句子合起來：重疊處同一句前後兩窗各認一次（「那超好吃的欸／耶」），留先認到的。"""
    res, ws = [], opening_windows(); step = float(cfg['opening_chunk_s']) - 2.0; last = a0 + cfg['opening_window_s'] + cfg['pre_roll_s']
    for (t0, _t1), segs in zip(ws, per_window):
        for sg in segs:
            if res and sg['s'] < res[-1]['e'] - 0.3: continue
            if sg['s'] < t0 + step or t0 + step >= last: res.append(sg)
    return res


def speech_regions(total_s):
    """有人講話的區段 [(起, 止)]（相對 a0 的秒）：用各分軌音量的同一套逐幀標籤（common.label_frames），
    前後各留 speech_pad_s、相距不到 speech_merge_s 的合併；短於 0.3 秒的雜訊點丟掉。沒有分軌音量回 None（＝整段辨識）。"""
    if not LV: return None
    V = dict(common.VAD_DEFAULTS); V.update(common.get_path(spec, 'podcast.vad', {}) or {})
    labels, _th = common.label_frames([common.no_rec_floor(LV[n], V) for n in names], V)
    raw, i, n = [], 0, len(labels)
    while i < n:
        if labels[i] is None: i += 1; continue
        j = i
        while j < n and labels[j] is not None: j += 1
        if (j - i) * ST >= 0.3: raw.append([i * ST - a0, j * ST - a0])
        i = j
    if total_s + a0 - n * ST > 0.5: raw.append([n * ST - a0, total_s])       # 分軌全停了、總混音還有：無從判斷有沒有人講話，照樣辨識
    pad, gap, m = float(cfg['speech_pad_s']), float(cfg['speech_merge_s']), []
    for a, b in raw:
        a, b = a - pad, b + pad
        if m and a - m[-1][1] < gap: m[-1][1] = b
        else: m.append([a, b])
    m = [(max(0.0, a), min(total_s, b)) for a, b in m if b > 0 and a < total_s]
    return m or None


def speech_chunks(audio):
    """要送辨識／對齊的段 [(起, 長)]（相對 a0）。speech_only 開、而且跳過的靜音夠多（≥ speech_min_save）才只切有人講話的區段
    （每個區段再依 ≤180 秒在低能量處切）；否則維持原本整段切法（結果跟舊版逐字相同）。"""
    total = len(audio) / asr_qwen.SR
    reg = speech_regions(total) if str(cfg.get('speech_only', True)).lower() not in ('false', '0', 'no', '關', 'off') and not LV_BAD else None   # 有分軌讀不到：那個人講話的地方會被當成靜音跳過 → 整段辨識
    if reg:
        keep = sum(b - a for a, b in reg)
        if (total - keep) / max(total, 1.0) >= float(cfg['speech_min_save']):
            out = []
            for a, b in reg:
                for off, dur in split_chunks(audio[int(a * asr_qwen.SR): int(b * asr_qwen.SR)]): out.append((a + off, dur))
            print('只辨識有人講話的 %d 區段：%.0f／%.0f 秒（跳過 %.0f 秒靜音，%d%%）' % (len(reg), keep, total, total - keep, round(100 * (total - keep) / total)), flush=True)
            return out
        print('靜音只佔 %.1f%%（< %d%%）→ 整段辨識' % (100 * (total - keep) / total, round(100 * float(cfg['speech_min_save']))), flush=True)
    return split_chunks(audio)


def opening_uncovered(out):
    """開頭範圍內『分軌有聲、但主逐字稿沒字蓋到』的秒數（P5）。有聲＝各軌音量高於自己的噪音底＋snr/2（比 VAD 門檻低一半，連小聲都算）；
    連續 ≥0.4 秒（間隙 <0.3 秒併起來）的一段，字蓋到的幀不到 5 成就算沒蓋到。沒有分軌音量回 None（判斷不了）。"""
    if not LV: return None
    V = dict(common.VAD_DEFAULTS); V.update(common.get_path(spec, 'podcast.vad', {}) or {})
    i0, i1 = int(a0 / ST), int((a0 + cfg['opening_window_s'] + cfg['pre_roll_s']) / ST)
    n = i1 - i0; act = [False] * n; cov = [False] * n
    for x in LV.values():
        s_ = sorted(common.no_rec_floor(x, V)); nf = s_[min(len(s_) - 1, int(len(s_) * V['noise_percentile'] / 100))]; th = max(V['floor_db'], nf + V['snr_db'] / 2)
        for k in range(i0, min(i1, len(x))):
            if x[k] >= th: act[k - i0] = True
    for sg in out:
        for ws, we, _w in sg['w']:
            for k in range(max(i0, int((ws - 0.1) / ST)), min(i1, int((we + 0.1) / ST) + 1)): cov[k - i0] = True
    gap, unc, i = int(0.3 / ST), 0.0, 0
    while i < n:
        if not act[i]: i += 1; continue
        j = i + 1
        while j < n:
            k = j
            while k < n and not act[k] and k - j < gap: k += 1
            if k < n and act[k]: j = k + 1
            else: break
        if (j - i) * ST >= 0.4 and sum(cov[i:j]) / (j - i) < 0.5: unc += (j - i) * ST
        i = j
    return unc


def opening_from_main(out):
    """主逐字稿裡落在開頭範圍的句子，拷貝一份當 opening_mix（格式同增益段的結果）。"""
    hi = a0 + cfg['opening_window_s'] + cfg['pre_roll_s']
    return json.loads(json.dumps([sg for sg in out if sg['s'] < hi], ensure_ascii=False))


RESUME = os.path.join(T, 'asr_resume.json')         # subui1：長片聽寫可續跑——每辨識完一段就記下文字；中斷（取消／關 App）後再跑同一支、同一範圍＝已辨識的段直接沿用，成功跑完就刪


def _resume_key():
    try: st_ = os.stat(mix); k = [os.path.abspath(mix), st_.st_size, int(st_.st_mtime), a0, end, LANG]
    except OSError: return None
    return k + ['fast'] if FAST else k                              # asrfast：快速辨識的文字不給預設那條路沿用（反之亦然）


def resume_load(chunks):
    try:
        r = json.load(open(RESUME, encoding='utf-8'))
        if r.get('key') == _resume_key() and r.get('chunks') == [[round(o, 3), round(d, 3)] for o, d in chunks]: return list(r.get('texts') or [])[:len(chunks)]
    except Exception: pass
    return []


def resume_save(chunks, texts):
    try: common.save_json(RESUME, {'key': _resume_key(), 'chunks': [[round(o, 3), round(d, 3)] for o, d in chunks], 'texts': texts}, ensure_ascii=False)
    except Exception as e: print('（續跑紀錄寫不進去：%s）' % e, flush=True)


def _derep(tx, k=0):
    """subui1：Qwen 偶爾陷入重複迴圈（62 分長片實測：一句變成 6266 個「對」）→ 同一段 1～4 字連續重複 10 次以上壓回 3 次；正常說話不會連講 10 次一樣的字。"""
    import re
    out = re.sub(r'(.{1,4}?)\1{9,}', lambda m: m.group(1) * 3, tx or '')
    if out != (tx or ''): print('第 %d 段辨識結果有重複迴圈（%d 字 → %d 字），已壓縮' % (k, len(tx), len(out)), flush=True)
    return out


def fast_texts(q, items, done=None):
    """asrfast：items＝[(段號, 音訊, 字數上限)] → 文字清單（順序同 items）。FAST_BATCH 段一起辨識（asr_qwen.Qwen.transcribe_batch），
    跑完逐段檢查：有重複迴圈（_derep 壓過）或寫到自己的上限（可能陷入迴圈、或被同批拖到整批預算用完）→ 那段單獨重跑，做法同一段一段跑
    （先照常、還有迴圈再加重複懲罰）。整批出錯（例如套件版本沒有批次方法）→ 這批退回一段一段跑。done(目前的文字清單) 每批跑完呼叫一次（續跑紀錄、進度）。"""
    def single(k, seg, cap):
        tx = q.transcribe(seg, LANG, max_tokens=cap); d = _derep(tx, k)
        if d != tx:
            print('第 %d 段重新辨識（重複懲罰）' % k, flush=True); d = _derep(q.transcribe(seg, LANG, max_tokens=cap, repetition_penalty=1.15), k)
        return d
    res, B = [], asr_qwen.FAST_BATCH
    for b0 in range(0, len(items), B):
        grp = items[b0:b0 + B]
        try: got = q.transcribe_batch([x for _k, x, _c in grp], LANG, [c for _k, _x, c in grp])
        except Exception as e:
            print('這批（第 %d～%d 段）一起辨識失敗（%s: %s）→ 改成一段一段跑' % (grp[0][0], grp[-1][0], type(e).__name__, str(e)[:100]), flush=True); got = [None] * len(grp)
        for (k, x, cap), g in zip(grp, got):
            if g is None: res.append(single(k, x, cap)); continue
            tx, n = g; d = _derep(tx, k)
            if d != tx or n >= cap:
                print('第 %d 段單獨重新辨識（%s）' % (k, '重複迴圈' if d != tx else '寫到字數上限'), flush=True); d = single(k, x, cap)
            res.append(d)
        if done: done(res)
    return res


def by_qwen(do_opening):
    """Qwen3-ASR 出文字 → 釋放 → 對齊器對字時間 → 釋放（一次只放一個模型在記憶體）。分段計時印在最後（[計時]）。
    開頭增益段（P5）：主逐字稿跑完後先看開頭範圍有沒有『有聲但沒被字蓋到』的地方（opening_uncovered），沒有就直接用主逐字稿的開頭句子，
    省掉 12 秒視窗×4 的辨識＋對齊（約 14 秒）；有才重載模型跑增益段（罕見路徑，多載入兩次模型約 3 秒）。"""
    T0 = {}
    stage('prep')
    t = time.time(); audio = asr_qwen.load_audio(ff, mix, a0, end)
    heard = lambda x: len(x) >= asr_qwen.SR // 20                  # recheck：不到 0.05 秒＝沒有聲音可聽（開始時間超過聲音長度…）；空的聲音不送進模型（以前照樣切成「1 秒」一段送去辨識）
    chunks = speech_chunks(audio) if heard(audio) else []
    sr = asr_qwen.SR; T0['音訊與切段'] = time.time() - t
    stage('load', model=speed_model())
    t = time.time(); q = qwen_model(); T0['載入辨識模型'] = time.time() - t
    if FAST: print('Qwen3-ASR 快速（0.6B）載入完成，開始辨識（%d 段，每段最多 1 分鐘，%d 段一起）' % (len(chunks), asr_qwen.FAST_BATCH), flush=True)
    else: print('Qwen3-ASR 載入完成，開始辨識（%d 段，每段最多 3 分鐘）' % len(chunks), flush=True)
    t = time.time(); texts = resume_load(chunks)
    if texts: RESUMED[0] = True; print('接著上次中斷的地方：前 %d 段已辨識過，從第 %d 段開始' % (len(texts), len(texts) + 1), flush=True)
    sec = lambda k: sum(d for _o, d in chunks[:k])                  # asrst：前 k 段的聲音秒數
    k_res = len(texts); meter = Progress(sec(len(chunks)) - sec(k_res), sec(k_res)); AUDIO['s'] += sec(len(chunks)) - sec(k_res)
    if FAST:                                                       # asrfast：一批一批送；每批跑完記續跑紀錄、印進度（格式同一段一段跑，main.js 照樣解析）
        k0, done0 = len(texts), list(texts)
        def _done(r):
            texts[:] = done0 + r; resume_save(chunks, texts); o_, d_ = chunks[len(texts) - 1]; meter(sec(len(texts)) - sec(k_res))
            print('辨識 %d／%d 段（到 %d 秒）' % (len(texts), len(chunks), round(a0 + o_ + d_)), flush=True)   # M4：進度行不印逐字稿文字（問題回報會帶紀錄；PRIVACY.md 說逐字稿不上傳）
        fast_texts(q, [(k, audio[int(off * sr): int((off + dur) * sr)], int(dur * 12) + 256) for k, (off, dur) in enumerate(chunks[k0:], k0 + 1)], _done)
    for k, (off, dur) in enumerate([] if FAST else chunks, 1):
        if k <= len(texts): continue
        seg = audio[int(off * sr): int((off + dur) * sr)]; cap = int(dur * 12) + 256   # 上限＝每秒 12 字（正常說話遠低於此）；預設 8192 會讓重複迴圈一路跑到底（62 分實測單段多花 5 倍時間）
        tx = q.transcribe(seg, LANG, max_tokens=cap); d = _derep(tx, k)
        if d != tx:   # 陷入重複迴圈 → 加重複懲罰重辨識一次（迴圈不是每次都發生；重跑拿回被吃掉的內容）
            print('第 %d 段重新辨識（重複懲罰）' % k, flush=True); d = _derep(q.transcribe(seg, LANG, max_tokens=cap, repetition_penalty=1.15), k)
        texts.append(d)
        resume_save(chunks, texts); meter(sec(k) - sec(k_res))
        print('辨識 %d／%d 段（到 %d 秒）' % (k, len(chunks), round(a0 + off + dur)), flush=True)   # M4：同上
    T0['辨識（本體）'] = time.time() - t
    q.close()
    stage('post')
    t = time.time(); al = asr_qwen.Aligner(); T0['載入對齊器'] = time.time() - t
    print('對齊器載入完成，開始對每個字的時間', flush=True)
    t = time.time(); out = []
    for (off, dur), tx in zip(chunks, texts):
        tk = [x[0] for x in asr_qwen.tokens(tx, LANG)]
        if not tk: continue
        tm = al.align(audio[int(off * sr): int((off + dur) * sr)], tk, LANG)
        out += asr_qwen.build_qwen_segments(tx, tm, a0 + off, float(cfg['split_gap_s']), LANG)
    al.close(); T0['對齊'] = time.time() - t
    out.sort(key=lambda x: x['s'])
    op = None
    if do_opening:
        t = time.time(); auto = str(cfg.get('opening_gain_auto', True)).lower() not in ('false', '0', 'no', '關', 'off')
        unc = opening_uncovered(out) if auto and not LV_BAD else None      # 有分軌讀不到＝判斷不了，照跑增益段
        if unc is not None and unc < float(cfg['opening_gain_min_s']):
            op = opening_from_main(out); T0['開頭增益段（略過）'] = time.time() - t
            print('開頭增益段略過：開頭有聲但主逐字稿沒蓋到的只有 %.1f 秒（< %.1f）→ 直接用主逐字稿的開頭' % (unc, float(cfg['opening_gain_min_s'])), flush=True)
        else:
            print('開頭增益段要跑：%s' % ('主逐字稿沒蓋到 %.1f 秒有聲處' % unc if unc is not None else '判斷不了／設定每次都跑'), flush=True)
            wins = [(t0, asr_qwen.load_audio(ff, mix, t0, t1, cfg['opening_gain_db'])) for t0, t1 in opening_windows()]
            q = qwen_model(); wtexts = [q.transcribe(x, LANG) if heard(x) else '' for _t0, x in wins]; q.close()
            al = asr_qwen.Aligner(); per = []
            for (t0, x), tx in zip(wins, wtexts):
                tk = [x[0] for x in asr_qwen.tokens(tx, LANG)]
                per.append(asr_qwen.build_qwen_segments(tx, al.align(x, tk, LANG), t0, float(cfg['split_gap_s']), LANG) if tk else [])
            al.close(); op = merge_opening(per); T0['開頭增益段'] = time.time() - t
    print('[計時] ' + '、'.join('%s %.1f 秒' % kv for kv in T0.items()) + '（送辨識音訊 %.0f 秒）' % sum(d for _o, d in chunks), flush=True)
    return out, op


RESUME_W = os.path.join(T, 'asr_resume_whisper.json')   # asr77：Whisper 路線的續跑紀錄（每辨識完一段記一次；跟 Qwen 的分開放，退回 Whisper 時不蓋掉它）


try: SAVE_EVERY = float(os.environ.get('EDITDESK_ASR_SAVE_EVERY') or 5.0)   # 續跑紀錄最少隔幾秒存一次（測試設 0＝每段都存）
except ValueError: SAVE_EVERY = 5.0
MIXED, RESUMED = [False], [False]                    # 這趟中途從顯示卡換成 CPU／是接著上次中斷的地方跑的：速度不記（不代表這台平常的速度）


def on_gpu(fn):
    """recheck：在顯示卡上辨識到一半出錯（顯存被別的程式占滿、驅動重置、這張卡跑不動…）以前是整步失敗、重跑照樣再失敗一次。
    現在：記下原因、改用 CPU 重載模型，再做一次 fn（主逐字稿有續跑紀錄＝從斷掉的地方接著聽）。只救一次；CPU 也錯就照實失敗。"""
    global model, DEV
    a = AUDIO['s']
    try: return fn()
    except WavError: raise
    except Exception as e:
        if DEV != 'cuda': raise
        err = '%s: %s' % (type(e).__name__, str(e)[:260])
        import traceback; traceback.print_exc(limit=6)             # 原始錯誤留在步驟紀錄（回報問題時看得到是哪一種）
    # 到這裡＝在顯示卡上出錯。例外已經放掉（舊模型跟它占的顯存一起釋放），才載 CPU 版
    print('⚠ ' + common.msg('asr.gpu.midFail') % err, flush=True)
    if hasattr(asr, 'gpu_failed'): asr.gpu_failed(err, tools)
    AUDIO['s'] = a; MIXED[0] = True; model = None
    stage('load', model=speed_model())
    model, DEV = asr.load(tools, cfg['model'], repo=BREEZE if engine == 'breeze' else None)
    if DEV == 'cuda': raise RuntimeError(err)                      # 換不成 CPU（不該發生）：照原本的錯誤內容失敗
    common.step_detail(PROJ, 'transcript', common.msg('asr.task.cudaFailed'))
    try: return fn()
    except Exception as e2:
        if '%s: %s' % (type(e2).__name__, str(e2)[:260]) == err and hasattr(asr, 'gpu_cleared'): asr.gpu_cleared()   # CPU 也錯得一模一樣＝不是顯示卡的問題，剛才記的不算數
        raise


def whisper_main():
    """主逐字稿：中斷（取消／關 App）後再跑同一支、同一範圍、同一組設定＝從最後一段結尾往回 1 秒接著聽。"""
    k = _resume_key(); key = k and k + [LABEL[engine], cfg['vad_filter'], cfg['beam_size'], cfg['initial_prompt'], cfg['hallucination_phrases']]
    prior = []
    try:
        r = json.load(open(RESUME_W, encoding='utf-8'))
        if key and r.get('key') == key: prior = list(r.get('segs') or [])
    except Exception: pass
    last = [0.0, 0.0]                                              # 上次存的時間、那次花了幾秒

    def save(segs, force=False):
        # recheck：以前每辨識完一段就整份重寫（越寫越大）——Windows 實測 1 小時素材多花幾十秒到兩分鐘、3 小時以上多花 5～20 分鐘。
        # 現在最少隔 SAVE_EVERY 秒、而且存檔時間最多佔 5%；中斷時頂多重聽這幾秒內辨識的
        now = time.monotonic()                                     # 不用系統時鐘：辨識中時鐘被往回調（自動對時、手動改時間）也照常存
        if not force and SAVE_EVERY > 0 and last[0] and now - last[0] < max(SAVE_EVERY, 20 * last[1]): return
        try: common.save_json(RESUME_W, {'key': key, 'segs': segs}, ensure_ascii=False)
        except Exception as e: print('（續跑紀錄寫不進去：%s）' % e, flush=True)
        last[:] = [time.monotonic(), time.monotonic() - now]

    t_from = max(a0, prior[-1]['e'] - 1.0) if prior else a0
    if prior: RESUMED[0] = True; print('接著上次中斷的地方：前 %d 句已辨識過，從第 %d 秒接著聽' % (len(prior), round(t_from)), flush=True)
    if prior and end and end - t_from < 0.3: return prior
    stage('prep')
    return run(wav16(mix, t_from, end), t_from, cfg['vad_filter'], progress=True, prior=prior, save=save if key else None)


def by_whisper(do_opening):
    global model, DEV
    repo = BREEZE if engine == 'breeze' else None
    stage('load', model=speed_model())
    model, dev = asr.load(tools, cfg['model'], repo=repo); DEV = dev; print(LABEL[engine], dev, flush=True)
    if asr.NO_CUDA: common.step_detail(PROJ, 'transcript', common.msg('asr.task.noCuda'))       # 有 N 卡卻缺 CUDA：一開始就在任務列提醒（main.js taskFlowPoll 讀 detail）
    elif getattr(asr, 'CUDA_ERROR', ''): common.step_detail(PROJ, 'transcript', common.msg('asr.task.cudaFailed'))   # 元件在、GPU 載入失敗：同一列提醒
    out = on_gpu(whisper_main)
    stage('post')
    op = merge_opening([on_gpu(lambda: run(wav16(mix, t0, t1, cfg['opening_gain_db']), t0, False, cfg['opening_prompt'])) for t0, t1 in opening_windows()]) if do_opening else None
    if DEV == 'cuda' and hasattr(asr, 'gpu_ok'): asr.gpu_ok()       # 整趟都用顯示卡跑完：上次「辨識到一半出錯」的紀錄清掉
    if align_on:
        if hasattr(model, 'close'): model.close()
        model = None
        try:
            al = asr_qwen.Aligner(); print('對齊器載入完成，重新對每個字的時間（文字不變）', flush=True)
            out, bad = asr_qwen.realign(al, asr_qwen.load_audio(ff, mix, a0, end), out, a0, LANG)
            if op:
                ws = opening_windows()
                op, bad2 = asr_qwen.realign(al, asr_qwen.load_audio(ff, mix, a0, ws[-1][1], cfg['opening_gain_db']), op, a0, LANG); bad += bad2
            al.close()
            print('對齊完成' + ('（%d 段對不上，保留原本時間）' % bad if bad else ''), flush=True)
        except Exception as e:
            print('對齊器不能用（%s: %s）→ 維持 %s 自己的字時間。' % (type(e).__name__, str(e)[:120], LABEL[engine]), flush=True)
    return out, op


def detect_samples():
    """自動偵測語言用的樣本：有人講話的地方取最多三段、各 30 秒（相對 a0）。"""
    import numpy as np
    total_end = end if end else a0 + 3600 * 6
    reg = speech_regions(total_end - a0) or [(0.0, 90.0)]
    tot = sum(b - a for a, b in reg); picks = []
    for frac in (0.0, 0.4, 0.75):                      # 照「講話時間」的位置取樣（整片常併成一個長區段，只看區段開頭會只聽到片頭）
        want = tot * frac
        for a, b in reg:
            if want < b - a: picks.append(a + want if b - a - want >= 15 or want == 0 else max(a, b - 30)); break
            want -= b - a
    res, seen = [], []
    for s0 in picks:
        if any(abs(s0 - x) < 30 for x in seen): continue
        seen.append(s0); x = asr_qwen.load_audio(ff, mix, a0 + s0, a0 + s0 + 30)
        if len(x) > asr_qwen.SR: res.append((a0 + s0, x))
    return res


def detect_lang():
    """模型的語言偵測：Qwen＝不指定語言出字再看文字（假名／漢字／拉丁字）；Whisper＝它回報的 language。偵測不出來＝zh。"""
    global engine, model, DEV
    got = []
    try:
        smp = detect_samples()
        if engine == 'qwen':
            q = qwen_model()
            try: got = [common.script_lang(q.transcribe(x, None)) for _t, x in smp]
            finally: q.close()
        else:
            model, DEV = asr.load(tools, cfg['model'], repo=BREEZE if engine == 'breeze' else None)
            def probe():
                res = []
                for t0, _x in smp:
                    w_ = wav16(mix, t0, t0 + 30)
                    try: segs, info = model.transcribe(w_, language=None, beam_size=1); list(segs)
                    finally: drop_wav(w_)
                    res.append(common.norm_lang(getattr(info, 'language', '')) or None)
                return res
            try: got = on_gpu(probe)                               # 顯示卡出錯＝改 CPU 再偵測一次（以前直接當中文）
            finally:
                if hasattr(model, 'close'): model.close()
                model = None
    except Exception as e:
        print('自動偵測語言失敗（%s: %s）' % (type(e).__name__, str(e)[:120]), flush=True)
    got = [g for g in got if g]
    if not got: print('偵測不出語言 → 當中文處理（可在專案語言手動指定）', flush=True); return 'zh'
    best = max(dict.fromkeys(got), key=got.count)
    common.save_detected_lang(PROJ, best)
    print('自動偵測語言：%s（%d／%d 段樣本）' % (best, got.count(best), len(got)), flush=True)
    return best


def by_ranges(rfile, ofile):
    """subui2（字幕版面沿用舊分析）：只聽寫指定段落（--ranges [[起,迄]…] --out 檔），輸出同 transcript_mix 格式；不分字、不動專案其他檔。"""
    global LANG, HALLU, engine, a0, model, DEV
    R = [(float(a), float(b)) for a, b in json.load(open(rfile, encoding='utf-8'))]
    if LANG is None:
        a0 = 0.0; LANG = common.content_lang(spec) or detect_lang()
    HALLU = common.hallucinations(LANG, cfg['hallucination_phrases'])
    res = None
    if engine == 'qwen':
        try:
            audio = [asr_qwen.load_audio(ff, mix, a, b) for a, b in R]
            q = qwen_model(); texts = []
            if FAST:                                               # asrfast：各範圍切 60 秒、全部一批一批一起辨識；進度＝已辨識完的範圍數
                flat = [(k, off, dur, x[int(off * asr_qwen.SR): int((off + dur) * asr_qwen.SR)]) for k, x in enumerate(audio, 1) for off, dur in split_chunks(x)]
                last = [0]
                def _prog(r):
                    kk = flat[len(r) - 1][0] - (len(r) < len(flat) and flat[len(r)][0] == flat[len(r) - 1][0])
                    while last[0] < kk: last[0] += 1; print('@asr %d %d' % (last[0], len(R)), flush=True)
                tx_ = fast_texts(q, [(k, seg, int(dur * 12) + 256) for k, _o, dur, seg in flat], _prog)
                while last[0] < len(R): last[0] += 1; print('@asr %d %d' % (last[0], len(R)), flush=True)
                texts = [[(off, dur, seg, t_) for (k2, off, dur, seg), t_ in zip(flat, tx_) if k2 == k] for k in range(1, len(R) + 1)]
            for k, ((a, b), x) in enumerate([] if FAST else zip(R, audio), 1):
                tx = ''
                parts = []
                for off, dur in asr_qwen.split_chunks(x):
                    seg = x[int(off * asr_qwen.SR): int((off + dur) * asr_qwen.SR)]
                    parts.append((off, dur, seg, _derep(q.transcribe(seg, LANG, max_tokens=int(dur * 12) + 256), k)))
                texts.append(parts)
                print('@asr %d %d' % (k, len(R)), flush=True)
            q.close(); al = asr_qwen.Aligner(); res = []
            for (a, b), parts in zip(R, texts):
                for off, dur, seg, tx in parts:
                    tk = [t[0] for t in asr_qwen.tokens(tx, LANG)]
                    if tk: res += asr_qwen.build_qwen_segments(tx, al.align(seg, tk, LANG), a + off, float(cfg['split_gap_s']), LANG)
            al.close()
        except Exception as e:
            print('Qwen3-ASR 失敗（%s: %s）→ 這次改用 Whisper。' % (type(e).__name__, str(e)[:160]), flush=True); engine = 'whisper'; res = None
    if res is None:
        model, DEV = asr.load(tools, cfg['model'], repo=BREEZE if engine == 'breeze' else None); res = []
        for k, (a, b) in enumerate(R, 1):
            res += on_gpu(lambda: run(wav16(mix, a, b), a, cfg['vad_filter'])); print('@asr %d %d' % (k, len(R)), flush=True)
    zh_tw.set_variant(cfg.get('zh_variant'))
    if LANG == 'zh' and str(cfg.get('zh_variant', '繁體（台灣用語）')) != '不轉換': zh_tw.convert_keep_time(res)
    res = sorted((g for g in res if g.get('w')), key=lambda g: g['s'])
    common.save_json(ofile, res, ensure_ascii=False)
    print('新段落聽寫完成：%d 句' % len(res), flush=True)


if '--ranges' in args:
    by_ranges(args[args.index('--ranges') + 1], args[args.index('--out') + 1]); sys.exit(0)


a0 = max(0.0, start - cfg['pre_roll_s'])
tmp_sweep()
FORCE = '--force' in args and '--reassign' not in args              # run_pipeline --only transcript：使用者明確要重聽
RE = '--reassign' in args
HAVE_MIX = os.path.exists(MIXP)
if HAVE_MIX:
    with open(MIXP, 'rb') as _h: _raw = _h.read()                   # 讀不到（暫時被別的程式鎖住…）＝照舊丟錯、下次再試：不能把讀不到當成壞掉，重聽會蓋掉好的逐字稿
    try: _good = isinstance(json.loads(_raw.decode('utf-8')), list)
    except ValueError: _good = False
    if not _good:
        # recheck：讀得到、但不是完整的逐字稿（以前寫到一半磁碟滿／被強制結束留下的半份檔或空檔）→ 以前每次跑都卡在讀檔錯誤，只有單獨按逐字稿救得回。
        # 現在當作沒有：壞的那份改名留著，重新辨識（有續跑紀錄就接著跑）
        print('⚠ ' + common.msg('asr.mix.broken'), flush=True); HAVE_MIX = False
        try: os.replace(MIXP, MIXP + '.bad')
        except OSError: pass
    del _raw
SIG_OLD, NOW = load_json_or(SIGP), sound_now()
EXT = load_json_or(EXTP)
if ext_front(EXT): EXT = None                                       # 只是記號：要不要補聽、補哪一段看簽章（front_gap）
PENDING = bool((SIG_OLD or {}).get('pending'))                       # 上次重聽中途停掉
if FORCE or PENDING: EXT = None
GROWN = bool(EXT) and not EXT.get('full') and bool(EXT.get('from_s')) and end is None
SAME_SOUND = False                                                  # 簽章對得上 → 沿用
SND_AT = (SIG_OLD or {}).get('snd_at')                               # 什麼時候換成另一個檔的（之前的手動選字剪是照舊聲音的時間）
if NOW and (other_sound(SIG_OLD, NOW) or (SIG_OLD is None and (not HAVE_MIX and os.path.exists(MIXP + '.old') or (load_json_or(EXTP) or {}).get('swap')))): SND_AT = round(time.time(), 3)   # .old＝換音檔時退下來的舊逐字稿（還沒有簽章的舊專案靠它認）
FRONT = None                                                        # 前面沒聽過的一段補聽到哪裡
SAME = False                                                        # 舊逐字稿跟現在是同一段聲音（位置已經平移好）→ 可以只補聽 GAPS
if HAVE_MIX and not FORCE and end is None:
    if GROWN or RE:
        if SIG_OLD and not PENDING and same_sound(SIG_OLD, NOW, grown=GROWN):
            if move_to(SIG_OLD, NOW) and GROWN: EXT = load_json_or(EXTP)
            if GROWN: FRONT = front_gap(SIG_OLD); SAME = True
    elif SIG_OLD is None:
        SAME_SOUND = not (EXT or {}).get('full')
        if SAME_SOUND:
            print('舊專案的逐字稿沒有簽章 → 記下目前的收音與設定，沿用不重聽', flush=True)
            if NOW: SIG_OLD = first_sig(NOW); common.save_json(SIGP, SIG_OLD, ensure_ascii=False, indent=1); SAME = True
    else:
        _why = why_relisten(SIG_OLD, NOW) or ('留了整支重聽的記號' if (EXT or {}).get('full') else None)      # 記號：舊專案改過設定，但對齊那步已經用新設定補了簽章，比不出來
        if _why: print('逐字稿要重聽：%s' % _why, flush=True)
        else:
            SAME_SOUND = SAME = True; move_to(SIG_OLD, NOW); FRONT = front_gap(SIG_OLD)
            print('收音、模型、語言、設定都沒變 → 沿用逐字稿，不重聽', flush=True)
drop_origin()                                                      # 這次沒有平移（要重聽、沒有簽章…）：原點平移量照舊清掉
if SAME_SOUND:
    if (spec.get('sub') or {}).get('match'):                        # 沿用舊分析分好的講話者：不能照音量重分
        if os.path.exists(EXTP): os.remove(EXTP)
        sys.exit(0)
    RE, EXT = True, None
    if LANG is None: LANG = (SIG_OLD or {}).get('lang') or common.content_lang(spec) or 'zh'
reuse = RE and HAVE_MIX and not FORCE
if reuse:                                                          # 只重新分字（改了分配規則時用，不重跑辨識）
    out = json.load(open(MIXP, encoding='utf-8')); print('沿用 transcript_mix.json，只重新分字')
do_open = not (RE and os.path.exists(OPP)) and not SAME_SOUND


def hear(R):
    """只聽寫這幾段 [[起, 迄]…]，回句子（時間順序）"""
    rf, of = os.path.join(T, 'extend_ranges.json'), os.path.join(T, 'extend_out.json')
    common.save_json(rf, R); by_ranges(rf, of)
    with open(of, encoding='utf-8') as h: r = json.load(h)
    for p in (rf, of): os.remove(p)
    return r


def words_of(segs): return [w for g in segs for w in g.get('w') or []]


def front_range(old):
    """開始時間往前移要補聽的 [起, 迄]；不用補回 None。多聽 1 秒讓卡在交界的字完整，但不超過舊逐字稿的第一句（不會重複）。"""
    if not FRONT: return None
    b = min([FRONT + 1.0] + [float(g['s']) for g in old if g.get('w')][:1])
    return [round(a0, 3), round(b, 3)] if b - a0 > 0.3 else None


def to_hear(old, gaps):
    """要補聽的範圍（時間順序，重疊的併起來）：前面沒聽過的一段＋補上聲音的段落。前後各多聽 1 秒讓卡在交界的字完整，但不超過旁邊原有的字。"""
    fr = front_range(old); R = [fr] if fr else []; ws = words_of(old); mid = lambda w: (w[0] + w[1]) / 2
    for a, b in gaps:
        R.append([round(max([a0, a - 1.0] + [min(w[1], a) for w in ws if mid(w) < a]), 3), round(min([b + 1.0] + [max(w[0], b) for w in ws if mid(w) >= b]), 3)])
    out = []
    for x in sorted(R):
        if out and x[0] <= out[-1][1]: out[-1][1] = max(out[-1][1], x[1])
        else: out.append(x)
    return out


def only_new(got, old, R):
    """補聽到的句子拿掉跟原有的字重疊的（原句、改過的字一律留原本的）"""
    occ = sorted((w[0], min(w[1], w[0] + 1.0)) for w in words_of(old)); out = []           # 一個字最多算 1 秒：對齊器偶爾把一個字拉長蓋過整段空白
    for g in got:
        ws = [w for w in g.get('w') or [] if any(a <= (w[0] + w[1]) / 2 < b for a, b in R) and not any(a <= (w[0] + w[1]) / 2 < b for a, b in occ)]
        if ws: out.append(g if len(ws) == len(g['w']) else {'s': ws[0][0], 'e': ws[-1][1], 't': ''.join(w[2] for w in ws).strip(), 'w': ws})
    return out


def in_order(segs): return sorted(segs, key=lambda g: g['s'])


def edited_at():
    """改過字的句子的開始時間（毫秒）"""
    k = lambda g: (g['s'], ''.join(w[2] for w in g.get('w') or [])); base = {k(g) for g in load_json_or(MIXP) or []}
    return {ms(g) for n in names for g in load_json_or(os.path.join(T, 'transcript_%s.json' % n)) or [] if k(g) not in base or g.get('kept')}      # kept＝字跟原始辨識一樣、但使用者手動指定要這樣寫


def ms(g): return int(round(g['s'] * 1000))


def cut_overrun(segs, over):
    """總混音跟補段的相對位置變了、總混音蓋過來的地方：補段聽到的那幾句會跟總混音的重疊（同一段話聽了兩次）→ 拿掉補段那邊的；改過字的留著。over＝那幾句的 [起, 迄]（毫秒，move_to 記的）。
    跟總混音那句同一毫秒開始：只拿掉一句，改過字的優先留。"""
    key = lambda g: (ms(g), ''.join(w[2] for w in g.get('w') or [])); same = {key(g) for n in names for g in load_json_or(os.path.join(T, 'transcript_%s.json' % n)) or []}; drop = set()
    for a, b in over:
        R = [g for g in segs if ms(g) == a and id(g) not in drop]; free = [g for g in R if a not in EDITED or (len(R) > 1 and key(g) in same)]      # 講者檔裡一模一樣＝沒改過
        if free: drop.add(id(min(free, key=lambda g: abs(int(round(g['e'] * 1000)) - b))))
    return in_order([g for g in segs if id(g) not in drop])


HEARD, GAPS, EDITED, OVER, FILL_BAD = [], [], set(), [], False      # 聽過的補段、還沒聽過的補段、改過字的句子、跟後一段重疊的補段、這次補聽沒成功
if SAME and NOW and 'mix' not in NOW:
    _o = load_json_or(MIXP) or []; EDITED = edited_at(); OVER = SIG_OLD.pop('overrun', [])
    HEARD = [list(x) for x in fill_heard(SIG_OLD, NOW, _o)]; GAPS = fill_gaps(dict(SIG_OLD, fill_at=HEARD), NOW, _o, a0)
    if GROWN: GAPS = [[a, min(b, float(EXT['from_s']))] for a, b in GAPS if a < float(EXT['from_s']) - GAP_S]
    _g = [x for x in iv_sub(HEARD, NOW.get('fill_at') or []) if any(x[0] <= g['s'] < x[1] for g in _o)]
    if _g: fill_say('asr.fill.gone', _g)                            # 補段消失：字留著，但那裡現在沒有聲音


def heard_now():
    """補聽完之後，聽過的補段（以前聽過的也留著：那支麥下次又能用時不用再聽）"""
    return in_iv(HEARD + [[max(a, a0), b] for a, b in (NOW or {}).get('fill_at') or [] if b > a0])


def in_iv(xs):
    out = []
    for a, b in sorted(xs):
        if out and a <= out[-1][1]: out[-1][1] = max(out[-1][1], b)
        else: out.append([a, b])
    return out


NEW = []                                                            # 補聽到的句子（前段、補上聲音的段落）
# ivp4：後面接了新段落（common.mark_appended 寫的 transcript_extend.json）→ 只聽寫新增的範圍，舊句子（含改過的字）原樣保留
KEPT = None
if EXT and not reuse and not EXT.get('full') and EXT.get('from_s') and HAVE_MIX and end is None:
    _m = common.wav_meta(mix) if mix.lower().endswith('.wav') else {}
    _total = _m['nsamp'] / float(_m['sr']) if _m.get('nsamp') else common.main_time_len(spec, tools.get('ffprobe'))
    _from = float(EXT['from_s']); EDITED = EDITED or edited_at()
    KEPT = [g for g in cut_overrun(json.load(open(MIXP, encoding='utf-8')), OVER) if g['s'] < _from - 0.05 or ms(g) in EDITED]      # 後面那段本來是用分軌補的、已經改過字：那幾句也留著
    out = []; _R = to_hear(KEPT, GAPS); _tail = [[_from, _total]] if _total - _from > 0.3 else []
    if _R or _tail:
        if _tail: print('接了新段落：只聽寫 %.1f～%.1f 秒，前面的逐字稿保留' % (_from, _total), flush=True)
        if _R: print('補聽 %s 秒，其他逐字稿保留' % '、'.join('%.1f～%.1f' % tuple(x) for x in _R), flush=True)
        LANG = LANG or common.content_lang(spec)
        out = only_new([g for g in hear(_R + _tail)], KEPT, _R + [[_from - 0.05, 1e9]]); NEW = [g for g in out if g['s'] < _from - 0.05]
    if FRONT: common.save_json(OPP, opening_from_main(in_order(NEW + KEPT)), ensure_ascii=False)
    reuse, do_open = True, False
elif SAME_SOUND and to_hear(out, GAPS):
    if OVER: out = cut_overrun(out, OVER)
    _R = to_hear(out, GAPS); print('補聽 %s 秒（開始時間往前移、總混音補上聲音的段落），其他逐字稿保留' % '、'.join('%.1f～%.1f' % tuple(x) for x in _R), flush=True)
    try: NEW = only_new(hear(_R), out, _R)
    except Exception as e:                                             # 補聽做不到（模型載不起來…）：原本的逐字稿照用，講清楚哪幾段沒有字、記號留著下次再補
        import traceback; traceback.print_exc(); FILL_BAD = True; fill_say('asr.fill.failed', _R, common.os_why(str(e))[:160])
        if not os.path.exists(EXTP): common.save_json(EXTP, {'front': True})
    if NEW or OVER: out = in_order(out + NEW); common.save_json(MIXP, out, ensure_ascii=False, indent=1)
elif SAME_SOUND and OVER: out = cut_overrun(out, OVER); common.save_json(MIXP, out, ensure_ascii=False, indent=1)
if SAME_SOUND and SIG_OLD and not FILL_BAD:
    _c = SIG_OLD.get('cfg') or {}; _o = float(SIG_OLD.get('open_s', _c.get('from_s')) or 0); _w = SIG_OLD.get('fill_at'); _h = heard_now()
    if FRONT or OVER or abs(_o - a0) > 0.3 or (_h if _w is None else _h != _w):   # 開始時間改了：開頭段（抓「好了嗎／重來」）改取新的開頭；補段聽過了也要記
        if FRONT or abs(_o - a0) > 0.3: common.save_json(OPP, opening_from_main(out), ensure_ascii=False)
        elif [g for g in opening_from_main(NEW)]: common.save_json(OPP, in_order((load_json_or(OPP) or []) + opening_from_main(NEW)), ensure_ascii=False)
        if FRONT or GAPS:                                              # head：什麼時候補聽的、之前從哪裡開始、聽過哪些補段（換回更早的備份時那幾段要再補，bak_time）
            _p = SIG_OLD.get('head') or {}; SIG_OLD['head'] = {'t': round(time.time(), 3), 'from_s': _p.get('from_s', FRONT or _c.get('from_s') or 0.0), 'fill_at': _p.get('fill_at', HEARD)}
        if FRONT: SIG_OLD['cfg'] = dict(_c, from_s=round(a0, 1))
        if NOW and 'mix' not in NOW: SIG_OLD['fill_at'] = _h; SIG_OLD.update({'fill': NOW['fill']} if NOW.get('fill') else {})
        SIG_OLD['open_s'] = round(a0, 1); common.save_json(SIGP, SIG_OLD, ensure_ascii=False, indent=1)
if NEW: print('retimed=1 cuts_unmoved=0', flush=True)                  # run_pipeline 讀這行：多了字，字幕要重做
if LANG is None and (reuse and not do_open):
    LANG = common.content_lang(spec) or 'zh'
if LANG is None: LANG = detect_lang()
HALLU = common.hallucinations(LANG, cfg['hallucination_phrases'])
if SAME_SOUND and not os.path.exists(OPP):                          # 開頭段的檔不見了：從主逐字稿取，不為它載模型
    common.save_json(OPP, opening_from_main(out), ensure_ascii=False)
if not reuse and HAVE_MIX and not FORCE and end is None:            # 77fix5：會整支重聽、又有改過的字 → 不管從哪裡跑來的（AI分析、全自動、重試、背景重算）都先問：什麼都不動，run_pipeline 讀 relisten_ask 轉給 App（hold=1＝聲音不一樣，舊的字不能拿去剪；只是設定改了＝舊的照用）；單獨按逐字稿（--force）是使用者看過提醒才按的
    _n = edited_n()
    if _n:
        if SND_AT: warn_old_cuts(SND_AT)
        for n in names:                                                # 收音跟總混音一起換：這位的逐字稿剛退到 _stale、還不能重新分字 → 先放回來，等決定的時候畫面上字還在
            _p, _q = (os.path.join(T, *x, 'transcript_%s.json' % n) for x in ((), ('_stale',)))
            if not os.path.exists(_p) and os.path.exists(_q): common.save_json(_p, load_json_or(_q) or [], ensure_ascii=False, indent=1)
        _ext = EXT or {}; _same = same_sound(SIG_OLD, NOW) if SIG_OLD else bool(_ext.get('full')) and not _ext.get('sound')
        if _same and NOW and _ext.get('full'): common.save_json(SIGP, dict(SIG_OLD or first_sig(NOW), redo=True), ensure_ascii=False, indent=1)      # 還沒決定：記下現在的位置（之後重跑對齊，舊的字才跟得上）和「還沒重聽」
        print('relisten_ask=%d hold=%d' % (_n, not _same), flush=True); print('⚠ ' + common.msg('asr.ask.relisten').replace('{n}', str(_n)), flush=True); sys.exit(0)
# 開始重聽：原本的簽章收著、加上 redo（還沒重聽完）。中途停掉（使用者取消、當機都一樣）＝舊的字還在、位置照樣跟著對齊移，下次有改過字的照樣先問（77fix5；以前只留 pending，舊位置就丟了，下次也不問）。
# pending＝正在換成新的逐字稿（下面一口氣寫完），或原本就沒有簽章可以收：不能當成對得上
HALF = dict({'pending': True, 'content': (NOW or SIG_OLD or {}).get('content') or []}, **({'snd_at': SND_AT} if SND_AT else {}))      # content／snd_at：中途停掉也記得換過聲音（warn_old_cuts）
if not reuse and HAVE_MIX:
    _o = SIG_OLD if SIG_OLD and not PENDING else first_sig(NOW) if SIG_OLD is None and NOW and not (load_json_or(EXTP) or {}).get('sound') else None
    common.save_json(SIGP, dict(_o, redo=True, **({'snd_at': SND_AT} if SND_AT else {})) if _o else HALF, ensure_ascii=False, indent=1)
if not reuse or do_open:
    t_start = time.time()
    print('MIX 逐字稿開始（%s%s，語言 %s，從 %.1f 秒）' % (LABEL[engine], '＋對齊器' if engine == 'qwen' or align_on else '', LANG, a0), flush=True)
    res = None
    if engine == 'qwen':
        try: res = by_qwen(do_open)
        except Exception as e:
            if FAST:                                               # asrfast：快速辨識失敗（例如小顆模型下載失敗）→ 先退回原本的 Qwen3-ASR，再不行才 Whisper
                print('快速辨識失敗（%s: %s）→ 這次改用原本的 Qwen3-ASR。' % (type(e).__name__, str(e)[:160]), flush=True)
                FAST = False; LABEL['qwen'] = 'Qwen3-ASR'
                try: res = by_qwen(do_open)
                except Exception as e2: e = e2
            if res is None:
                print('Qwen3-ASR 失敗（%s: %s）→ 這次改用 Whisper。' % (type(e).__name__, str(e)[:160]), flush=True)
                engine = 'whisper'
    if res is None: res = by_whisper(do_open)
    o2, op = res
    if not reuse: out = o2
    tw = LANG == 'zh' and str(cfg.get('zh_variant', '繁體（台灣用語）')) != '不轉換'   # 轉繁體只在中文（日文漢字會被改）
    zh_tw.set_variant(cfg.get('zh_variant'))
    for segs in (([] if reuse else [out]) + ([op] if op is not None else [])):
        if tw: zh_tw.convert_keep_time(segs)                       # 整句轉繁體＋「哦→喔」，每個字的時間不變
        segs[:] = [sg for sg in segs if sg.get('w')]
    if op is not None: print('主音訊開頭', len(op), '段')
    print('辨識完成：%s，%.0f 秒' % (LABEL[engine] + ('＋對齊器' if engine == 'qwen' or align_on else ''), time.time() - t_start), flush=True)
words = [w for sg in out for w in sg['w']]
print('MIX 逐字稿', len(out), '段', len(words), '字', flush=True)
if not words and not KEPT: print('⚠ ' + common.msg('asr.empty'), flush=True)        # recheck：整段一句話都沒有（靜音、選錯聲道、開始時間超過聲音長度）以前照樣算完成、沒有任何提示

# ---- 4) 每個「句」分給講話者：用 speaker_switch 同一套逐幀標籤（各軌噪音底＋SNR 門檻，再比「相對自己平常說話音量」的優勢），整句多數決 ----
# 之前（a）用各軌 p90 正規化會把安靜軌放大、（b）逐字分配會讓同一句的字在講話者之間跳來跳去，而且重組句子時丟掉 Whisper 的句界，
# talk_cleanup 靠句界（first）抓重講 → 1101 的「下一個／下一個誰」「大家不用／大家不用說」都漏掉。改成整句分配、保留原句界。
def lead_track(a, b):
    """模稜兩可的句（2026-11-03 作者同意）：比各講話者分軌的『到達時間』——聲音先到誰的麥＝誰在講（離自己的麥最近）。
    回傳領先其他所有軌超過 1ms 的那軌索引；判斷不了回 None。"""
    import numpy as np
    from concurrent.futures import ThreadPoolExecutor
    ok = [k for k, sp in enumerate(speakers) if sp['name'] not in LV_BAD]                # 讀不到的分軌不比（不然每句都判斷不了）
    if len(ok) < 2: return None
    src = [common.spk_audio(spec, PROJ, speakers[k], ff) for k in ok]                   # mix90：錄音機時間的對齊檔

    def grab(_sa):
        f = _sa['file']; ch = _sa['channel']
        cmd = [ff, '-nostdin', '-v', 'error', '-ss', '%.3f' % a, '-t', '%.3f' % max(0.05, b - a), '-i', f] + (['-af', 'pan=mono|c0=c%d' % int(ch)] if ch is not None else ['-ac', '1']) + ['-ar', '48000', '-f', 'f32le', '-']
        x = np.frombuffer(subprocess.run(cmd, capture_output=True).stdout, np.float32).astype(float)
        return np.diff(x) if len(x) > 1 else x                                       # 一階差分＝去掉低頻（桌面震動、冷氣）
    with ThreadPoolExecutor(max(1, len(src))) as ex: sig = list(ex.map(grab, src))     # perf77：各軌同時取（一小時節目要取上千次，逐軌開 ffmpeg 是這一段最慢的地方之一）
    n0 = min(len(x) for x in sig)
    if n0 < 4800: return None                                                         # 短於 0.1 秒不判
    sig = [x[:n0] for x in sig]; L, lead = 480, [0] * len(sig)                         # 只找 ±10ms 內的延遲
    n = 1 << (2 * n0 - 1).bit_length()                                                # perf77：長度補到 2 的次方（補零不影響 ±10ms 內的互相關；原本 2×n0 常含大質因數，FFT 慢約十倍）
    F = [np.fft.rfft(x, n) for x in sig]                                              # 每軌只轉一次（原本每一對各轉一次）
    for k in range(len(sig)):
        for m in range(k + 1, len(sig)):
            r = np.fft.irfft(F[k] * np.conj(F[m]), n)
            r = np.concatenate([r[-L:], r[:L + 1]]); lag = int(np.argmax(np.abs(r))) - L   # lag>0：k 比 m 晚到（m 先到）
            if lag > 48: lead[m] += 1
            elif lag < -48: lead[k] += 1
    best = max(range(len(sig)), key=lambda k: lead[k])
    return ok[best] if lead[best] == len(sig) - 1 else None


if not names:
    print('沒有分軌 → 全部句歸「mix」'); names = ['mix']; LV = {}
own = {n: [] for n in names}; _kp = {ms(g) for g in KEPT or []}
if LV:
    V = dict(common.VAD_DEFAULTS); V.update(common.get_path(spec, 'podcast.vad', {}) or {})
    levels = [LV[n] for n in names]; heard = [common.no_rec_floor(x, V) for x in levels]; labels, _th = common.label_frames(heard, V)      # heard 只拿來算門檻與標籤；下面比誰大聲照實際音量（沒在錄的人不會贏）
    nmin = min(len(x) for x in levels)
    th, ref = [], []
    for x in heard:
        srt = sorted(x[:nmin]); nf = srt[min(len(srt) - 1, int(len(srt) * V['noise_percentile'] / 100))]; th.append(max(V['floor_db'], nf + V['snr_db']))
        talk = sorted(y for y in x[:nmin] if y >= th[-1]); ref.append(talk[int(len(talk) * 0.75)] if talk else th[-1] + 10)
    stat = {'single': 0, 'fallback': 0, 'arrival': 0}
    for sg in out:
        if not sg['w']: continue
        i = int(sg['w'][0][0] / ST); j = max(i + 1, int(sg['w'][-1][1] / ST)); seg = [l for l in labels[i:j] if isinstance(l, int)]
        if seg: who = names[max(set(seg), key=seg.count)]; stat['single'] += 1                       # 這句期間誰被判定在講（多數決）
        else:                                                                                           # 全是靜音／重疊：比相對自己平常音量的差
            rel = [(sum(levels[k][i:j]) / max(1, len(levels[k][i:j])) - ref[k]) for k in range(len(names))]
            who = names[max(range(len(names)), key=lambda k: rel[k])]; stat['fallback'] += 1
        if len(names) > 1 and (not seg or seg.count(names.index(who)) < 0.3 * (j - i)):             # 模稜兩可（贏家不到整句 3 成）：用到達時間決勝，判斷不了就維持原判
            k = lead_track(sg['w'][0][0], sg['w'][-1][1])
            if k is not None and names[k] != who: who = names[k]; stat['arrival'] += 1
        own[who].append(sg)
    print('分句：單人判定 %d、備援 %d、到達時間改判 %d' % (stat['single'], stat['fallback'], stat['arrival']))
else:
    own[names[0]] = [sg for sg in out if sg['w']]
    if LV_BAD: print('⚠ ' + common.msg('asr.track.allBad') % names[0], flush=True)

# dual（2026-12-07）：--reassign 重新分字時，使用者手改過的字在講者檔（transcript_<名>.json，transcript_edit／外包校對寫的），transcript_mix.json 是原始辨識。
# 先把目前各講者檔（再退而用 talk/_stale 裡的舊講者檔）的句子依「起點＋每個詞的時間」記下，重分後同一句換回講者檔那份（改過的字保留）；
# 復原紀錄 transcript_edits.json 的講者跟著句子的新歸屬改（拿掉段落索引 i，復原時靠起點＋詞數找段）。
def _seg_key(g):
    try: return (int(round(float(g['s']) * 1000)), tuple((int(round(float(w[0]) * 1000)), int(round(float(w[1]) * 1000))) for w in g.get('w') or []))
    except Exception: return None


def _old_speaker_segs():
    got = {}
    for d in (T, os.path.join(T, '_stale')):
        try: fl = sorted(os.listdir(d), key=lambda f: (d != T and os.path.exists(os.path.join(T, f)), f))      # _stale：剛退下來的（talk 裡沒有同名檔）先看，早就換掉的排後面
        except OSError: continue
        for f in fl:
            if not (f.startswith('transcript_') and f.endswith('.json')) or f.endswith('.orig.json') or f in ('transcript_mix.json', 'transcript_edits.json', 'transcript_extend.json'): continue
            try: segs = json.load(open(os.path.join(d, f), encoding='utf-8'))
            except Exception: continue
            if not isinstance(segs, list): continue
            for g in segs:
                k = _seg_key(g) if isinstance(g, dict) else None
                if k is not None and k not in got: got[k] = g
    return got


KEEP_N = 0
if RE and not FORCE and KEPT is None:
    _old = _old_speaker_segs()
    if _old:
        for n in names:
            r2 = []
            for g in own[n]:
                o = _old.get(_seg_key(g))
                if o is not None and (o.get('w') != g.get('w') or o.get('t') != g.get('t') or o.get('kept')): r2.append(json.loads(json.dumps(o))); KEEP_N += 1
                else: r2.append(g)
            own[n] = r2
    if KEEP_N: print('重新分字：保留改過的字 %d 句' % KEEP_N)
if not reuse:                                                        # 77fix5：分完字才一口氣換（以前總檔先寫、分字要好幾十秒，這中間取消＝總檔是新的、講者檔是舊的）
    if HAVE_MIX: common.save_json(SIGP, HALF, ensure_ascii=False)
    common.save_json(MIXP, out, ensure_ascii=False, indent=1)         # 先寫暫存檔再換進去：寫到一半當機／斷電，原本的逐字稿還在，不會留下半個檔
if (not reuse or do_open) and op is not None: common.save_json(OPP, op, ensure_ascii=False)
for n in names:
    r = own[n]; _p = os.path.join(T, 'transcript_%s.json' % n)
    if KEPT is not None:                                                # ivp4：舊的講者檔（改過的字在裡面）照舊，新句子照時間插進去（改字的復原紀錄先看時間、再看索引）
        try: r = in_order(r + [g for g in json.load(open(_p, encoding='utf-8')) if ms(g) in EDITED or ms(g) in _kp])
        except FileNotFoundError: pass
    common.save_json(_p, r, ensure_ascii=False, indent=1)
    print(n, sum(len(x['w']) for x in r), '字', len(r), '句')
if KEPT is not None: common.save_json(MIXP, in_order(KEPT + out), ensure_ascii=False, indent=1)
_HP = os.path.join(T, 'transcript_edits.json')
if RE and not FORCE and KEPT is None and os.path.exists(_HP):     # dual：復原紀錄的講者跟著句子的新歸屬
    try:
        _hist = json.load(open(_HP, encoding='utf-8')); _at = {}
        for n in names:
            for g in own[n]: _at.setdefault(int(round(float(g['s']) * 1000)), n)
        _who = lambda x: _at.get(int(round(float(x.get('s', -1)) * 1000)))
        _ch = 0
        for h in _hist:
            if h.get('batch'):
                grp = {}
                for g in h['batch']:
                    for x in g.get('segs') or []:
                        nw = _who(x) or g.get('speaker'); x.pop('i', None); grp.setdefault(nw, []).append(x)
                nb = [{'speaker': k, 'segs': v} for k, v in grp.items()]       # bak（套用前備份）不用動：復原時內容完全相同才整檔換回
                if [(g.get('speaker'), len(g.get('segs') or [])) for g in h['batch']] != [(g['speaker'], len(g['segs'])) for g in nb]: _ch += 1
                h['batch'] = nb
                continue
            L_ = h.get('segs') or [h]; ws = {_who(x) for x in L_}
            if len(ws) == 1 and None not in ws:
                nw = ws.pop()
                if nw != h.get('speaker'): h['speaker'] = nw; _ch += 1
                h.pop('i', None)
                for x in h.get('segs') or []: x.pop('i', None)
        common.save_json(_HP, _hist, ensure_ascii=False)
        if _ch: print('復原紀錄改到新的講者：%d 筆' % _ch)
    except Exception as e: print('復原紀錄沒有跟著改（%s）' % e)
# twimpl：實驗功能「台語句子提示」（預設關；關著時這段不 import、不跑）——逐字稿寫完、主引擎已釋放，再用 Breeze-ASR-26 逐句聽一次（core/tw_hint.py）
if not reuse and LANG == 'zh' and common.exp_tw_hint():
    import tw_hint
    tw_hint.run_after_transcript(PROJ, ff, mix, a0, end, own, printer=lambda m: print(m, flush=True))
if '--reassign' not in args and end is None and not FILL_BAD and os.path.exists(EXTP): os.remove(EXTP)
_sg = load_json_or(SIGP)
if not reuse or KEPT is not None or _sg is None or _sg.get('pending'):   # 寫簽章：重聽過、接了新段落、或舊專案第一次補寫
    if NOW and not (reuse and KEPT is None and (_sg or {}).get('pending')):
        _n = new_sig(NOW, LANG or 'zh')
        if KEPT is not None and _sg and not _sg.get('pending'): _n.update({k: _sg[k] for k in ('want', 'used', 'cfg', 'lang_set', 'lang') if k in _sg})   # 舊句子是舊設定聽的
        if KEPT is not None and FRONT: _n['cfg'] = dict(_n['cfg'], from_s=round(a0, 1))
        if 'fill_at' in _n: _n['fill_at'] = heard_now()
        if SND_AT: _n['snd_at'] = SND_AT
        if not reuse or KEPT is not None: _n['at'] = round(time.time(), 3)     # 這時候才聽寫出來的：更早的自動存檔不是這份內容（bak_time）
        common.save_json(SIGP, _n, ensure_ascii=False, indent=1)
    elif not NOW and not reuse and os.path.exists(SIGP): os.remove(SIGP)     # 指紋讀不到：不留「沒做完」的記號
if SND_AT: warn_old_cuts(SND_AT)
summary()
for _r in (RESUME, RESUME_W):                              # subui1：跑完了，續跑紀錄不用留
    if os.path.exists(_r):
        try: os.remove(_r)
        except OSError: pass
