"""字幕（訪談長片）：分軌逐字稿 → 簡轉繁／專有名詞 → 套用刪除位移 → 以音量包絡修正起訖 → 斷句 → 草稿供校正 → 套用校正 → SRT。
用 tools.json 的 whisper.python 執行（需 opencc）：
  python core\\caption_build.py --project <專案資料夾> [--cuts 刪除清單.json] [--fix captions\\<名稱>_fix.json] [--name 名稱] [--srt] [--timeline]
  --srt：不經校正直接輸出 SRT；--timeline：照目前剪輯（cutlist_final）對時間（預覽頁「產生字幕」用這兩個）
輸入：talk\\transcript_<講者>.json（詞級時間，錄音機時間）、talk\\lv_main.json（主音訊 20ms 音量包絡）、刪除清單（[{src_a,src_b}]，預設 talk\\cut_plan.json）
參數：captions.*（專案設定「字幕」模組）
流程：
  1 讀各講者逐字稿，簡轉繁（台灣用語）、套用專有名詞／用語對照
  2 丟掉落在刪除範圍內的字，其餘字依刪除位移成序列時間（含片頭 intro_s）
  3 （英文／日文：收完整句再一起排行，caption_style.lang_hard／split_lang；以下是中文規則）各講者各自斷句：停頓≥break_pause_s 一定斷；不跨講者；中文詞界用 ICU（Intl.Segmenter，word_glue）判斷，ASR token 多半是單字不是詞（#14）；再用 caption_style.split_idx（2026-11-08 作者）：，。、；：,.;:？！ 之後一定斷（＜2 字的碎片併到前一段）、
    依畫面寬與字級（max_u，且 ≤max_chars）切成一行、詞界（同一個 ASR 詞不拆）、偏好停頓≥0.25 秒／連接詞前、不斷在量詞／的了著過們前／動補／疊字中間；字幕文字不含 ，。、；：,.;:（？！保留）
  4 字幕起訖用音量修正（不信詞時間戳）：起＝第一個詞起點已有聲音就往回走到「安靜（連續 quiet_s）→ 有聲」的轉折（最多 start_search_s；連續講話沒有安靜＝用詞時間），起點是安靜就往後找第一個有聲處，再往前 lead_s；止＝聲音降到門檻以下連續 quiet_s 才收（最多延 end_max_extend_s，下一條開頭會收短）
  5 短於 drop_backchannel_s 且字數≤backchannel_max_chars 的附和（嗯、對、哇…）不放
  2b 手動斷點 captions/breaks.json（逐字稿改字模式 Enter／Backspace，2026-11-08）：[{r: 下一條第一個詞的錄音機秒, who: 講者, action: 'split'|'join', local?}]
     split＝這個詞前面一定斷（自動斷句不會併回）；join＝這個詞跟前一個詞一定同一條（停頓、字數、標點不切開；合併過的那條不再一行化，太寬由版面換兩行）
     local: true（2026-12-03 subfixb B2，新的 Enter／Backspace 一律帶）＝自動斷句做完才套、只拆／併被操作的那一條，前後的條不重排；沒有 local 的舊紀錄（含沿用舊分析的整份固定邊界）照舊參與自動斷句，舊專案輸出不變
  6 時間重疊（不同講者）：一次只顯示一行——兩邊都夠長就前一條收在後一條開頭（各至少 min_cue_s），否則留較長的那條（2026-11-08：不再疊成上下兩行，螢幕上字太多）
  過濾總開關 captions.filter（預設 false＝不過濾，2026-11-11 作者「過濾不準確」）：false 時不丟串音詞／單字碎片／cue 級串音／附和詞，不同講者重疊一律收短、兩條都留；true＝原行為（以上全部照舊）
  6b 每條最長 max_cue_s：斷句時詞跨度超過 max_cue_s−1 就切；起訖修正後仍超過就把尾巴（聲音拖長的部分）收掉，不切到最後一個詞
  6c 最短顯示 0.7 秒（caption_style.MIN_SHOW，2026-12-03）：輸出條短於它且後面有空檔 → 迄點往後延；沒空檔維持原樣；captions/timing.json 手動調過的條不動
  7 輸出 captions\\<名稱>_draft.txt（「編號|文字」，給人或 Claude 校正）；帶 --fix（{編號: 新文字，'?'結尾＝不確定}）時輸出 SRT
母版（2026-11-11 作者「字幕的第一版應該要是原始音檔逐字稿生成的全部內容，後續的剪接要可以修復」）：步驟 2～6b 不看剪輯（剪掉的字也斷句，時間全用錄音機秒）＝母版，
  斷句與條的身分（id＝講者|第一個詞毫秒）不因剪輯改變；最後才照目前剪輯遮罩成輸出條：整條剪掉＝不輸出；部分剪掉＝只留沒剪的詞（被剪的那頭重新用音量修正起訖），起訖夾在所在片段內；
  剩下的詞在時間軸上不相鄰（片段搬過位置）＝拆成幾條（id 加 #2…）。恢復剪輯＝原樣回來（含改字、手動斷點、手動時間）。母版另存 captions\\<名稱>_master.json（[{id, who, ws, we, r0, r1, lines, wk（全部詞含被剪的）, out＝輸出條編號, cut＝''／'part'／'full'}]，逐字稿面板用）
輸出：captions\\<名稱>.srt、captions\\<名稱>_draft.txt、captions\\<名稱>_cues.json（每條 s/e＝節目秒含片頭、r0/r1＝錄音機秒、ws／we＝第一個／最後一個詞的起點錄音機秒（手動斷點對 ws；逐字稿依 ws～we 把同講者的詞分成一條一行））；名稱是 captions 時另寫 captions.ass／captions_src.ass（樣式 captions/style.json，監視器疊字幕與 MP4 燒字幕同一份）
#20（2026-11-11 作者）SRT 單一來源：每次都寫 <名稱>.srt（節目時間＝剪後時間軸含片頭；舊的留 <名稱>.prev.srt）；cues 每條多 wk＝[[詞起, 詞迄（錄音機秒）, 顯示字]]，''.join(顯示字)＝SRT 文字。
  逐字稿面板一行＝SRT 一條（文字讀 SRT，wk 對回詞時間）；ASS／MP4 燒字幕的文字由 caption_style.sync_srt 從 SRT 讀；交棒複製 SRT。改字＝transcript_edit.py op:cue 改進詞再重產。
  缺 talk/lv_main.json／lv_<講者>.json（換素材被 retire 成 .old）→ 照來源音檔現場算（common.cached_levels）。s2twp 會把「支持」轉成「支援」→ 保護不轉（S2T_KEEP）"""
import json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common, caption_style

sys.stdout.reconfigure(encoding='utf-8')
PROJ, args = common.parse_project()
def _plain_oserror(t, e, tb):                          # -77 再檢查：檔案被別的程式開著（Windows 常見：防毒掃描、剪輯軟體、檔案總管預覽）／沒有寫入權限／磁碟滿＝一句白話，不丟程式錯誤（結束碼照舊非零）；其他錯誤照舊
    import errno
    f = os.path.basename(str(getattr(e, 'filename2', None) or getattr(e, 'filename', None) or '')); f = f[:f.rindex('.json') + 5] if f.endswith('.tmp') and '.json' in f else f
    if issubclass(t, PermissionError): sys.stdout.flush(); print(common.msg('cutq.locked').replace('{f}', f or '?'), file=sys.stderr, flush=True)
    elif issubclass(t, OSError) and getattr(e, 'errno', None) == errno.ENOSPC: sys.stdout.flush(); print(common.msg('cutq.diskFull'), file=sys.stderr, flush=True)
    else: sys.__excepthook__(t, e, tb)
sys.excepthook = _plain_oserror
_LOCK = common.work_lock(PROJ, 'captions_' + (args[args.index('--name') + 1] if '--name' in args[:-1] else 'captions'))   # -77 再檢查：同一份字幕一次只產生一個（連改兩次斷句、流程與手動同時）；要在讀任何檔之前拿，留到結束
spec = common.load_spec(PROJ)
D = {'max_chars': 14, 'break_pause_s': 0.35, 'min_cue_s': 1.0, 'max_cue_s': 6.0, 'drop_backchannel_s': 1.0, 'backchannel_max_chars': 3, 'min_cue_chars': 2, 'overlap_min_s': 0.3, 'overlap_min_chars': 4,
     'lead_s': 0.05, 'quiet_s': 0.10, 'quiet_db': -45.0, 'end_max_extend_s': 0.6, 'start_search_s': 0.4, 's2t': True, 'glossary': {}, 'term_map': {},
     'fillers': ['嗯', '對', '哇', '喔', '哦', '啊', '欸', '是', '好', '對啊', '對對', '嗯嗯', '哈'], 'language': 'zh', 'filter': False}
cfg = dict(D); cfg.update(spec.get('captions', {}) or {})
opt = lambda n, d=None: args[args.index(n) + 1] if n in args else d
START = float(common.get_path(spec, 'podcast.start_s', 0.0)); INTRO = float(common.get_path(spec, 'deliver.project.intro_s', 0.0) or 0.0)
T = os.path.join(PROJ, 'talk'); OUT = os.path.join(PROJ, 'captions'); os.makedirs(OUT, exist_ok=True)
name = opt('--name', 'captions')
_cp = opt('--cuts', os.path.join(T, 'cut_plan.json'))
def _stop(key, p):                                                     # -77 再檢查：要用的檔讀不到（寫到一半、0 位元組）＝一句白話＋怎麼救（結束碼 2），不丟程式錯誤
    sys.stdout.flush(); print(common.msg(key).replace('{f}', os.path.relpath(p, PROJ).replace('\\', '/')), file=sys.stderr, flush=True); sys.exit(2)   # 印到 stderr：App 重產字幕顯示的是 stderr（印在 stdout 只會看到「Command failed…」）；流程頁取紀錄檔最後一行，兩邊都看得到


try: cuts = common.load_json(_cp) if os.path.exists(_cp) else []          # 還沒剪除（2026-11-21 剪除改按鈕，自動流程不產 cut_plan.json）＝沒有刪除
except Exception: cuts = None                                             # 讀不到：照剪輯清單對時間（--timeline）用不到它，不擋；真的要用時才報（下面 SEGS）
if cuts is not None: cuts = sorted([(c['src_a'], c['src_b']) for c in (cuts if isinstance(cuts, list) else []) if isinstance(c, dict) and isinstance(c.get('src_a'), (int, float)) and isinstance(c.get('src_b'), (int, float))])
ST = 0.02


def levels(fn, srcf, ch=None, st=None, need=True):                                 # #18-A（2026-11-11）：音量包絡；換素材時 cam_assign.retire() 把 lv_*.json 改名 .old → 缺檔就照來源現場算（同 cam_assign.py 的 common.cached_levels）；srcf＝取來源路徑的函式，有快取就不碰來源（main_audio 會產生對齊檔）
    p = os.path.join(T, fn)
    if os.path.exists(p):
        try:
            x = json.load(open(p))
            if isinstance(x, list): return x
        except Exception: pass                                           # 寫到一半／0 位元組（以前直接丟 JSON 錯誤，字幕從此產不出來）→ 當成沒有，照來源重算
    src = srcf()
    if not src or not os.path.exists(src):
        if not need: return None                                         # 講話者的包絡只給「過濾」用：量不到就不比那一位，不擋字幕
        raise SystemExit('字幕產生失敗：缺 talk/%s，且找不到來源音檔重算（%s）' % (fn, src or '未設定'))
    print('talk/%s 不在（素材換過）→ 從 %s 重算音量包絡' % (fn, os.path.basename(src)), flush=True)
    ff = common.load_tools().get('ffmpeg', 'ffmpeg')
    if fn == 'lv_main.json': ch = common.main_channel(spec, src)          # 聲道照實際讀的那支檔決定：主混音的對齊檔已經取好聲道，照原檔的聲道再取一次會讀到不存在的聲道＝整段靜音
    return common.cached_levels(p, src, lambda: common.track_levels(src, ch, st, ff, 0.0, None), common.lv_extra(ch, st))


lv = levels('lv_main.json', lambda: common.main_audio(spec, PROJ), common.main_channel(spec, common.main_audio_src(spec)))
L = lambda t: lv[min(len(lv) - 1, max(0, int(round(t / ST))))] if lv else -90.0   # 空的包絡（主混音讀不出聲音）＝當成全程安靜
# -77 再檢查：沒有收音、也沒有逐字稿的講話者（時間軸「＋」新增的空軌、只有攝影機的人）不會有字 → 字幕不管他。
# 以前只要有這種講者，字幕就永遠產生失敗（先說缺他的音量檔，補了又說找不到他的逐字稿，而逐字稿只產給有收音的人），完整流程停在字幕這一步。
SPK = [sp for sp in common.get_path(spec, 'podcast.speakers', []) if (sp.get('audio') or {}).get('file') or os.path.exists(os.path.join(T, 'transcript_%s.json' % sp['name']))]
names = [sp['name'] for sp in SPK]
_SA = {sp['name']: (common.spk_audio(spec, PROJ, sp) if (sp.get('audio') or {}).get('file') else {}) for sp in SPK}   # mix90：對齊檔
LV = {sp['name']: levels('lv_%s.json' % sp['name'], lambda sp=sp: _SA[sp['name']].get('file'), _SA[sp['name']].get('channel'), _SA[sp['name']].get('stream'), need=False) for sp in SPK}
margin = float((common.get_path(spec, 'talk.transcript', {}) or {}).get('crosstalk_margin_db', 3.0))


def mean_db(n, a, b):
    x = LV.get(n)
    if not x: return None                              # 沒有這位的包絡
    i = int(a / ST); j = max(i + 1, int(b / ST)); seg = x[i:j] or [-90]
    return sum(seg) / len(seg)


def leak(who, a, b):                                   # 另一支麥克風比自己的大聲超過 margin＝串音；少了誰的包絡就不跟誰比
    me = mean_db(who, a, b)
    return me is not None and any(o is not None and me < o - margin for o in (mean_db(x, a, b) for x in names if x != who))


def _content_lang():                                   # asrlang：專案語言（auto 看偵測結果，再不行看逐字稿文字）
    v = common.content_lang(spec)
    if v: return v
    txt = ''
    for sp in common.get_path(spec, 'podcast.speakers', []):
        try: txt += ''.join(sg.get('t', '') for sg in common.load_json(os.path.join(T, 'transcript_%s.json' % sp['name']))[:200])
        except Exception: pass
    return common.script_lang(txt) or 'zh'


LANG = _content_lang()
SENTENCE = LANG in ('en', 'ja')                         # 英文／日文：收完整句再一起排行（caption_style.lang_hard／split_lang；2026-12-03 subdecb B5）。中文照舊
S2T = None
if cfg['s2t'] and LANG == 'zh':                        # 簡轉繁只在中文（日文漢字會被改）
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'runtime', 'pylib'))   # 工作區自帶的純 Python opencc（同 zh_tw.py），不用另外裝
        import opencc; S2T = opencc.OpenCC('s2twp')
    except Exception as e:
        print('警告：沒有 opencc，略過簡轉繁', e)


S2T_KEEP = ('支持',)                                  # 2026-11-11 作者：s2twp 會把「支持」轉成「支援」→ 轉完還原（原文有這個詞就保護起來，不是參數）


def clean(w):
    if S2T: w = S2T.convert(w) if not any(k in w for k in S2T_KEEP) else _keep_conv(w)
    for k, v in {**(cfg['glossary'] if isinstance(cfg['glossary'], dict) else {}), **cfg['term_map']}.items(): w = w.replace(k, v)
    return w


def clean_word(w, kept):                               # kept＝使用者手動改過的詞（common.kept_words）：改過的字原樣，同一個詞裡沒改的字照舊轉
    if not kept: return clean(w.strip())
    if kept is True: return w.strip()
    out = ''; p = 0
    for a, b in kept: out += clean(w[p:a]) + w[a:b]; p = b
    return (out + clean(w[p:])).strip()


def _keep_conv(w):
    for k in S2T_KEEP:
        if k in w: return k.join(_keep_conv(x) for x in w.split(k))
    return S2T.convert(w)


def shown_toks(g):                                     # SRT 單一來源（#20）：一條字幕的每個 token 顯示成什麼字（整條一起去標點，數字中間的點才判得對）→ ''.join＝字幕文字；逐字稿面板照這個對回詞時間
    s = ''.join(x[2] for x in g); own = [k for k, x in enumerate(g) for _ in x[2]]; keep = [True] * len(s)
    for m in caption_style.DROP.finditer(s):
        for i in range(m.start(), m.end()): keep[i] = False
    t = [''] * len(g)
    for i, ch in enumerate(s):
        if keep[i]: t[own[i]] += ch
    for rng in (range(len(t)), range(len(t) - 1, -1, -1)):   # 頭尾空白去掉（同 .strip()）
        for k in rng:
            v = t[k].lstrip() if rng.step == 1 else t[k].rstrip(); t[k] = v
            if v: break
    return t


SEGS = []                                              # 母版只在輸出時遮罩：SEGS＝目前剪輯留下來的連續來源範圍 [src_a, src_b, tl_a]（時間軸順序）
if '--timeline' in args:                              # 預覽頁「產生字幕」：照目前的剪輯（cutlist_final，含選字即剪、時間軸剪刀與接點調整）對時間，不只看聲音切點計畫
    import cutmap
    try: CM = cutmap.CutMap(PROJ, spec)
    except ValueError: _stop('cutq.badFinal', os.path.join(PROJ, 'speaker_switch', 'cutlist_final.json'))   # JSON 讀不到（寫到一半）
    if CM.cut:
        for d in CM.clips_tl():                        # 來源接續、時間軸也接續的片段（換機位切開的）併成一段
            if SEGS and abs(d['src_a'] - SEGS[-1][1]) < 1e-3 and abs(d['tl_a'] - (SEGS[-1][2] + SEGS[-1][1] - SEGS[-1][0])) < 1e-3: SEGS[-1][1] = d['src_b']
            else: SEGS.append([d['src_a'], d['src_b'], d['tl_a']])
        if not SEGS: SEGS = [[0.0, 0.0, 0.0]]          # 全部剪掉
if not SEGS:                                           # 刪除清單（cut_plan 或 --cuts）
    if cuts is None: _stop('cutq.badPlan', _cp)
    a0, tl0 = START, 0.0
    for a, b in cuts:
        if b <= a0: continue
        if a > a0: SEGS.append([a0, a, tl0]); tl0 += a - a0
        a0 = b
    SEGS.append([a0, float('inf'), tl0])


def seg_of(t): return next((k for k, x in enumerate(SEGS) if x[0] <= t < x[1]), None)   # 錄音機秒在第幾段（同 CutMap.tl_of 取第一個）；被剪掉＝None


def tl(t, k): return SEGS[k][2] + t - SEGS[k][0] + INTRO   # 錄音機秒（在第 k 段內）→ 節目秒（含片頭）


def _edit_lost(fn):                                    # -77 再檢查：手動改的字幕（斷行／時間）檔在、但讀不到＝這次套不上去。以前只印一行就照做（流程頁看不到）；現在是警告，並另存一份（下一次在 App 改字幕會整份重寫）
    p = os.path.join(OUT, fn)
    if not os.path.exists(p): return
    try:
        import shutil; shutil.copyfile(p, p + '.bad')
    except OSError: pass
    print('⚠ ' + common.msg('cutq.badCapEdit').replace('{f}', 'captions/' + fn), flush=True)


BK = {}                                                # 手動斷點（舊格式，參與自動斷句）：{講者: {錄音機毫秒: action}}
LBK = {}                                               # 局部手動斷點（local: true，subfixb B2）：自動斷句完才套，只動被操作的那一條 → {講者: [(毫秒, action)]}
try:
    for x in common.load_json(os.path.join(OUT, 'breaks.json')) or []:
        if x.get('action') in ('split', 'join') and x.get('who') is not None:
            k = int(round(float(x['r']) * 1000))
            if x.get('local'): LBK.setdefault(str(x['who']), []).append((k, x['action']))
            else: BK.setdefault(str(x['who']), {})[k] = x['action']
except Exception as e: print('警告：captions/breaks.json 讀不到，略過手動斷點', e); _edit_lost('breaks.json')


def word_glue(texts):                                  # #14（2026-11-11）：ASR「詞」其實是 Whisper token（中文 7 成是單字）→ 用 ICU 中文詞典切詞界（Electron／Node 的 Intl.Segmenter，跟前端同一套 ICU）
    import shutil, subprocess                          # 回每段的詞界字元位置集合；拿不到（沒有 node）回 None＝退回逐 token 斷（舊行為）
    exe = os.environ.get('EDITDESK_NODE') or shutil.which('node')
    if not exe or not texts or LANG == 'en': return None   # 英文的「詞」本來就是單字
    js = ("let d='';process.stdin.setEncoding('utf8');process.stdin.on('data',c=>d+=c).on('end',()=>{const g=new Intl.Segmenter('%s',{granularity:'word'});"
          "process.stdout.write(JSON.stringify(JSON.parse(d).map(t=>{const b=[];let n=0;for(const x of g.segment(t)){n+=[...x.segment].length;b.push(n);}return b;})));});") % ('ja' if LANG == 'ja' else 'zh')
    try:
        r = subprocess.run([exe, '-e', js], input=json.dumps(texts, ensure_ascii=False), capture_output=True, text=True, encoding='utf-8', timeout=120,
                           env=dict(os.environ, ELECTRON_RUN_AS_NODE='1'), creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        out = json.loads(r.stdout)
        if len(out) == len(texts): return [set(x) for x in out]
    except Exception as e: print('警告：中文詞界切分失敗，退回逐字斷句', e); return None
    print('警告：中文詞界切分結果不符，退回逐字斷句'); return None


def local_breaks(who, first):                          # 在自動斷好的條上套局部手動拆／併（先拆後併）：前後其他條的邊界完全不動
    for k, act in sorted(LBK.get(who, []), key=lambda x: (x[1] != 'split', x[0])):
        hit = min(((abs(int(round(t[0] * 1000)) - k), i, j) for i in range(first, len(cues)) for j, t in enumerate(cues[i]['g'])), default=None)
        if not hit or hit[0] > 5: continue             # 差 5 ms 內算同一個詞（同 mark）
        _, i, j = hit; c = cues[i]
        if act == 'split':
            if not j: c['man'] = True; continue
            two = [mkcue(who, c['g'][:j], True), mkcue(who, c['g'][j:], True)]
            if all(two): cues[i:i + 1] = two
        elif not j and i > first:                      # join：這個詞原本是一條的開頭 → 併到同講者前一條
            m = mkcue(who, cues[i - 1]['g'] + c['g'], cues[i - 1]['man'] or c['man'])
            if m: cues[i - 1:i + 1] = [m]


def mkcue(who, g, man):
    tk = shown_toks(g) if g else []; txt = ''.join(tk)
    return {'who': who, 'rs': g[0][0], 're': g[-1][1], 'ws': g[0][0], 'we': g[-1][0], 'text': txt, 'man': man, 'wk': [[x[0], x[1], t] for x, t in zip(g, tk)], 'g': g} if g and txt else None


def mark(who, a):                                      # 詞起點 a（錄音機秒）的手動斷點；差 5 ms 內算同一個詞
    m = BK.get(who)
    if not m: return None
    k = int(round(a * 1000))
    for d in (0, -1, 1, -2, 2, -3, 3, -4, 4, -5, 5):
        if k + d in m: return m[k + d]
    return None


_cs = caption_style.load_style(PROJ); MAXU = caption_style.talk_metrics(_cs['preset'], *caption_style.spec_res(spec), _cs['scale'])['max_u']   # 一行最多幾個字寬（依輸出寬與字級×大小倍率 #15）
CAPU = min(MAXU, int(cfg['max_chars'])) if cfg.get('max_chars') and not (LANG == 'en' and int(cfg['max_chars']) == D['max_chars']) else MAXU   # 英文：預設的「每行 14 個中文字」不套（照畫面寬）   # captions.max_chars 也是上限（不再硬切，交給一行斷句挑好切點）
_miss = [sp['name'] for sp in SPK if not os.path.exists(os.path.join(T, 'transcript_%s.json' % sp['name']))]
if _miss: sys.stdout.flush(); print('請先跑逐字稿（找不到：%s）' % '、'.join(_miss), file=sys.stderr, flush=True); sys.exit(2)      # st105：沒有逐字稿不噴 traceback，一句白話＋非零結束碼（流程頁顯示這句）
if not SPK and os.path.exists(os.path.join(T, 'transcript_mix.json')):   # subui1 卡點 3：沒有講話者＝字幕 0 條；以前流程全綠、沒有任何訊息 → 明講並非零結束（流程頁顯示這句）
    sys.stdout.flush()
    print('字幕 0 條：這個專案沒有指定講話者的聲音，逐字稿全部歸在「mix」，沒辦法斷句成字幕。'
          '到「確認素材對應」把有人講話的聲音設成講話者；只有一支剪好的影片的話，改用「字幕」版面開它。', file=sys.stderr, flush=True); sys.exit(2)
XMAP = {}                                              # twimpl：跨 token 的用語對照（實驗功能「台語句子提示」開著＝內建台語詞表＋專案 term_map；或專案記過用語 captions.term_cross）。都沒有＝不 import、不走
if LANG == 'zh' and (cfg.get('term_cross') or common.exp_tw_hint()):
    import tw_hint
    XMAP = tw_hint.term_map(spec, common.exp_tw_hint())
cues = []
for who in names:
    raw = []; kept = []                                # kept＝跟 raw 對齊：這個詞使用者手動改過
    try:
        _segs = common.load_json(os.path.join(T, 'transcript_%s.json' % who))
        if not isinstance(_segs, list): raise ValueError
    except Exception: _stop('cutq.badTx', os.path.join(T, 'transcript_%s.json' % who))
    for si, sg in enumerate(_segs):
        _kw = common.kept_words(sg) if isinstance(sg, dict) and sg.get('kept') else {}
        sg = dict(sg, w=[list(x[:3]) + [_kw.get(k)] for k, x in enumerate(sg.get('w') or []) if isinstance(x, (list, tuple)) and len(x) >= 3]) if isinstance(sg, dict) else {'w': []}   # 沒有詞時間的句段＝沒有字可排（以前 KeyError）
        wsty = any(str(x[2])[:1].isspace() for x in sg['w'])   # Whisper 式斷詞：這個句段有詞自帶前置空白＝新單字才帶空白，沒帶的是同一個單字的子詞（P｜rem｜iere）→ 不補空白；Qwen 的 token 一律沒前置空白，維持原規則（Final｜Cut 要補）
        for a, b, w, kp in sg['w']:
            if a < START: continue
            sp0 = w[:1].isspace(); w = clean_word(w, kp)
            if w:
                sub = wsty and not sp0 and bool(raw) and raw[-1][4] == si and common.word_space(raw[-1][2], w)   # 同句段的子詞接續片段
                far = bool(raw) and (sp0 or si != raw[-1][4])   # 辨識結果自帶空白，或換了辨識句段（句段第一個詞沒帶空白，改字加了標點就黏成「show!Today」）
                if raw and ((common.word_space(raw[-1][2], w) and not sub) or (LANG == 'en' and (sp0 or (far and w[:1].isalnum()))) or (far and raw[-1][2][-1:] in '.?!,;:' and w[:1].isascii() and w[:1].isalpha())): w = ' ' + w     # 英文詞之間補空格（共用 common.word_space；英文另認辨識結果自帶的空白，逗號後面才不會黏住）
                kept.append(bool(kp)); raw.append([a, b, w, mark(who, a), si, (LANG == 'en' and not sp0 and w[:1] != ' ' and bool(raw) and raw[-1][4] == si) or sub])   # 英文：沒有前置空白的接續片段（-known、'll）跟前一個詞黏住   # [起, 迄, 字, 手動斷點, ASR 段序, 跟前一個 token 同一個中文詞]
    if XMAP:                                           # Qwen 一個字一個 token：多字的對照要整位講者接起來找，換掉的字分回原本的 token（被吃掉的 token 丟掉）
        k = 0
        while k < len(raw):                            # 手動改過的詞不換，也不拿來湊鍵（在那裡斷開，前後各自找）
            j = k
            while j < len(raw) and not kept[j]: j += 1
            for x, t in zip(raw[k:j], tw_hint.cross_apply([x[2] for x in raw[k:j]], XMAP)): x[2] = t
            k = j + 1
        raw = [x for x in raw if x[2].strip()]
    GL = word_glue([''.join(x[2] for x in raw)])       # 整位講者一起切詞（跨 ASR 段也看詞界：段界常落在詞中間，小｜孩）
    if GL:
        n = 0
        for k, x in enumerate(raw):                    # 接縫不是詞界、兩邊都是中文字、且不是真的停頓（跨段時停頓 < break_pause_s）→ 同一個詞（罰｜單、塞爾｜維亞 不切）
            if k and n not in GL[0] and caption_style._cjk(raw[k - 1][2][-1]) and caption_style._cjk(x[2][0]) and (x[4] == raw[k - 1][4] or x[0] - raw[k - 1][1] < cfg['break_pause_s']): x[5] = True
            n += len(x[2])
    words = []; k = 0
    while k < len(raw):                                # 串音以「詞」為單位判斷（逐 token 判會留「小」丟「孩」，詞被切半，#14 補）
        j = k + 1
        while j < len(raw) and raw[j][5]: j += 1
        a0, b1 = raw[k][0], raw[j - 1][1]
        if not cfg['filter'] or not leak(who, a0, b1):      # 扣掉另一支麥克風漏進來的串音
            words += raw[k:j]                          # 母版：剪掉的字也斷句（輸出時才遮罩）
        k = j
    cur = []; first = len(cues)
    def wsplit():                                      # 一行斷句以「詞」為單位（同一個中文詞的 token 先併起來；手動 split 例外），回 token 索引 [起, 迄)
        us = []
        for j, x in enumerate(cur):
            if us and x[5] and x[3] != 'split': us[-1][1] = j + 1
            else: us.append([j, j + 1])
        gaps = [None] + [cur[us[i][0]][0] - cur[us[i][0] - 1][1] for i in range(1, len(us))]
        texts = [''.join(x[2] for x in cur[a:b]) for a, b in us]
        if SENTENCE: lines = caption_style.split_lang(LANG, texts, [cur[a][0] for a, b in us], [cur[b - 1][1] for a, b in us], CAPU, cfg['max_cue_s'] - 1.0, [not a or cur[a][4] != cur[a - 1][4] for a, b in us])
        else: lines = caption_style.split_idx(texts, CAPU, gaps)
        return [(us[a][0], us[b - 1][1]) for a, b in lines]
    def flush(man=False):                              # man＝下一個詞是手動斷點（這條的結尾是使用者斷的）
        global cur
        if cur:
            gs = [list(g) for g in wsplit()]           # 標點後強制斷＋一行化（中文詞界、詞間靜音≥0.25 秒＝好切點；caption_style.py）
            for j in range(len(gs) - 1, 0, -1):        # 手動合併（join）跨在自動切點上 → 併回一條（使用者要的一整條，不再一行化，太寬由版面換行）
                if cur[gs[j][0]][3] == 'join': gs[j - 1][1] = gs[j][1]; del gs[j]
            for a, b in gs:
                g = cur[a:b]; c = mkcue(who, g, bool(g) and (g[0][3] == 'split' or (man and b == len(cur))))
                if c: cues.append(c)
        cur = []
    def cut_head():                                    # 詞跨度超過 max_cue_s−1：先送出前面幾句，最後一句留著繼續接（切點照一行斷句；只有一句就切在最長的停頓）
        global cur
        gs = wsplit()
        if len(gs) > 1: j = gs[-1][0]
        else:
            ok = [i for i in range(1, len(cur)) if cur[i][3] != 'join' and not cur[i][5] and not caption_style._bad(''.join(x[2] for x in cur[:i]), ''.join(x[2] for x in cur[i:i + 3]))] or list(range(1, len(cur)))
            j = max(ok, key=lambda i: cur[i][0] - cur[i - 1][1])
        rest = cur[j:]; cur = cur[:j]; flush(); cur = rest
    span = cfg['max_cue_s'] - 1.0                      # 留 1 秒給起訖修正（前找聲音 0.4＋尾巴 0.6），修正後才不會超過 max_cue_s
    for k, (a, b, w, f, si, gl) in enumerate(words):
        gap = a - cur[-1][1] if cur else 0.0           # 停頓≥break_pause_s 斷開；但停頓在詞中間（一個｜人、這個｜這個、看｜到、罰｜單）且不到 1 秒不斷
        if SENTENCE:
            n = k + 1
            while n < len(words) and words[n][5]: n += 1   # 下一個完整的詞（日文辨識字是一字一個，判斷句界要看整個詞）
            if cur and (f == 'split' or (f != 'join' and not gl and caption_style.lang_hard(LANG, ''.join(x[2] for x in cur), ''.join(x[2] for x in words[k:n]), gap, si != cur[-1][4]))): flush(f == 'split')
        elif cur and (f == 'split' or (f != 'join' and (gap >= cfg['break_pause_s'] and (gap >= 1.0 or not (gl or caption_style._bad(''.join(x[2] for x in cur), ''.join(x[2] for x in words[k:k + 3]))))))): flush(f == 'split')
        cur.append([a, b, w, f, si, gl])
        while not SENTENCE and len(cur) > 1 and f != 'join' and cur[-1][1] - cur[0][0] > span: cut_head()
    flush()
    local_breaks(who, first)


def quiet_before(x, n):                                # x 前面 n 格都低於門檻（真的安靜過，不是子音閉塞那種一兩格的小凹陷）
    return x - n * ST > -1e-9 and all(L(x - (k + 1) * ST) < cfg['quiet_db'] for k in range(n))


def refine(c):                                         # 起訖用音量修正（錄音機時間）
    t0 = c['rs']; s = None; need = max(1, int(round(cfg['quiet_s'] / ST)))
    if L(t0) >= cfg['quiet_db']:                       # 起點已經有聲音：往回走到「安靜 → 有聲」的轉折；走到 start_search_s 都沒遇到安靜（連續講話）＝用對齊器的時間，不往前挪（subfixb B1：以前固定落在 −start_search_s，字幕早 0.45 秒）
        for k in range(int(round(cfg['start_search_s'] / ST)) + 1):
            x = t0 - k * ST
            if L(x) >= cfg['quiet_db'] and quiet_before(x, need): s = x; break
    else:                                              # 起點是安靜（對齊器偏早）：往後找第一個有聲的位置
        x = t0
        while x < t0 + cfg['start_search_s']:
            if L(x) >= cfg['quiet_db']: s = x; break
            x += ST
    s = t0 if s is None else s
    e = c['re']; x = e; lim = e + cfg['end_max_extend_s']
    while x < lim:
        run = 0
        while run * ST < cfg['quiet_s'] and L(x + run * ST) < cfg['quiet_db']: run += 1
        if run * ST >= cfg['quiet_s']: break
        x += ST
    return max(0.0, s - cfg['lead_s']), min(x, lim)


out = []
for c in cues:
    if cfg['filter'] and len(c['text']) < cfg['min_cue_chars'] and not c['man']: continue                                   # 單字碎片（多半是另一支麥克風漏進來的）
    if cfg['filter'] and leak(c['who'], c['rs'], c['re']): continue
    s, e = refine(c)
    dur = e - s
    if cfg['filter'] and not c['man'] and dur < cfg['drop_backchannel_s'] and len(c['text']) <= cfg['backchannel_max_chars'] and (c['text'] in cfg['fillers'] or len(c['text']) <= 2): continue
    if e - s > cfg['max_cue_s']: e = min(e, max(s + cfg['max_cue_s'], c['re'] + 0.1))      # 太久：收掉聲音拖長的尾巴（不切到最後一個詞）
    out.append({'who': c['who'], 's': round(s, 3), 'e': round(e, 3), 'r0': round(s, 3), 'r1': round(e, 3), 'ws': round(c['ws'], 3), 'we': round(c['we'], 3), 'text': c['text'], 'man': c['man'], 'wk': c['wk']})
out.sort(key=lambda c: (c['s'], c['e']))
for i in range(len(out) - 1):                          # 前一條不要蓋到下一條開頭（同講者）
    a, b = out[i], out[i + 1]
    if a['who'] == b['who'] and a['e'] > b['s']: a['e'] = max(a['s'] + 0.2, b['s'] - 0.02)
for c in out:
    if c['e'] - c['s'] < cfg['min_cue_s']: c['e'] = c['s'] + cfg['min_cue_s']
merged = []                                            # 時間重疊（不同講者）：一次只顯示一行。兩邊都夠長 → 前一條收在後一條開頭（各至少 min_cue_s）；否則留較長的那條
mk = lambda c: {'s': c['s'], 'e': c['e'], 'r0': c['r0'], 'r1': c['r1'], 'ws': c['ws'], 'we': c['we'], 'lines': [c['text']], 'who': [c['who']], 'man': c['man'], 'wk': c['wk']}
for c in out:
    m = merged[-1] if merged else None
    ov = (min(m['e'], c['e']) - max(m['s'], c['s'])) if m else -1
    if m and ov > 0 and c['who'] not in m['who']:
        man = c['man'] or m.get('man') or not cfg['filter']                 # 手動斷開的那條（captions/breaks.json）不丟，只收短（#14 補：斷出來的短句撞到另一位講者會被「留較長的」吃掉）
        if man or (ov >= cfg['overlap_min_s'] and len(c['text']) >= cfg['overlap_min_chars'] and len(''.join(m['lines'])) >= cfg['overlap_min_chars']):
            cut = max(c['s'], min(m['e'], m['s'] + cfg['min_cue_s']))
            if man: cut = max(c['s'], min(cut, c['e'] - 0.2))
            if man or c['e'] - cut >= cfg['min_cue_s'] * 0.6:
                d = cut - c['s']; c = dict(c, s=round(cut, 3), r0=round(c['r0'] + d, 3)); e1 = max(m['s'] + 0.2, cut - 0.02); m['r1'] = round(m['r1'] - (m['e'] - e1), 3); m['e'] = round(e1, 3); merged.append(mk(c)); continue
        if len(c['text']) > len(''.join(m['lines'])): merged[-1] = mk(c)
        continue
    merged.append(mk(c))
TM = {}                                                # 手動調整（時間軸字幕軌拖邊緣／移動／不顯示，2026-11-11 作者）：captions/timing.json＝[{who, ws＝那條第一個詞的錄音機秒, r0?, r1?（錄音機秒，之後再剪片跟著走）, hide?}]
try:
    _tp = os.path.join(OUT, 'timing.json')
    for x in (common.load_json(_tp) if os.path.exists(_tp) else []) or []:
        if x.get('who') is not None and x.get('ws') is not None: TM[(str(x['who']), int(round(float(x['ws']) * 1000)))] = x
except Exception as e: print('警告：captions/timing.json 讀不到，略過手動字幕時間', e); _edit_lost('timing.json')
if TM:
    def _tm(m):
        k = int(round(m['ws'] * 1000))
        for d in (0, -1, 1, -2, 2, -3, 3, -4, 4, -5, 5):
            x = TM.get((str(m['who'][0]), k + d))
            if x: return x
        for w in m['wk'][1:]:                          # 舊鍵（母版以前 ws＝剪後第一個詞）：對到這條裡面的詞也算
            k = int(round(w[0] * 1000))
            for d in (0, -1, 1, -2, 2, -3, 3, -4, 4, -5, 5):
                x = TM.get((str(m['who'][0]), k + d))
                if x: return x
        return None
    kept = []
    for m in merged:
        x = _tm(m)
        if x:
            if x.get('hide'): continue
            if x.get('r0') is not None: m['r0'] = round(float(x['r0']), 3); m['s'] = m['r0']
            if x.get('r1') is not None: m['r1'] = round(float(x['r1']), 3); m['e'] = m['r1']; m['_m1'] = True
            if m['e'] - m['s'] < 0.2: m['e'] = round(m['s'] + 0.2, 3)
            m['tm'] = True
        kept.append(m)
    merged = sorted(kept, key=lambda m: (m['s'], m['e']))
def no_overlap(L):                                     # 一行化切出來的連續句、合併後：前一條不蓋到下一條（同一位置只顯示一條）
    for i in range(len(L) - 1):
        if L[i]['e'] > L[i + 1]['s'] and not L[i].get('_m1'):   # 手動迄點（字幕軌拖過）不收：母版下一條的頭可能是剪掉的字，收了就拖不動；真的在時間軸上重疊由輸出條的 no_overlap 處理（w59）
            L[i]['e'] = round(max(L[i]['s'] + 0.2, L[i + 1]['s'] - 0.02), 3)
            if not cfg['filter'] and L[i]['e'] > L[i + 1]['s']:   # 不過濾時短句變多：前一條已是最短 0.2 秒還蓋到下一條 → 下一條起點往後推到前一條結尾之後（不重疊、每條≥0.2 秒）
                n = L[i + 1]; d = round(L[i]['e'] + 0.02 - n['s'], 3); n['s'] = round(n['s'] + d, 3); n['r0'] = round(n['r0'] + d, 3)
                if n['e'] - n['s'] < 0.2: n['e'] = round(n['s'] + 0.2, 3)


for m in merged: m.pop('man', None); m['id'] = '%s|%d' % (m['who'][0], int(round(m['ws'] * 1000)))
no_overlap(merged)                                     # 母版到這裡完成（錄音機秒，跟剪輯無關）


def mask(m):                                           # 母版一條 → 輸出條：整條剪掉＝[]；部分剪掉＝只留沒剪的詞、被剪的那頭重新修正起訖；剩下的詞在時間軸上不相鄰＝拆成幾條
    wk = m['wk']; runs = []
    for x in wk:
        k = seg_of((x[0] + x[1]) / 2)                  # 詞中點在剪掉範圍＝剪掉（同前端 cutMid）
        if k is None: continue
        if runs and k in (runs[-1][-1][1], runs[-1][-1][1] + 1): runs[-1].append((x, k))
        else: runs.append([(x, k)])
    kept = sum(len(r) for r in runs); m['cut'] = '' if kept == len(wk) else 'part' if kept else 'full'
    whole = len(runs) == 1 and kept == len(wk); res = []
    for ri, run in enumerate(runs):
        (fw, k0), (lw, k1) = run[0], run[-1]
        rf = None if (fw is wk[0] and lw is wk[-1]) else refine({'rs': fw[0], 're': lw[1]})
        S0, R0 = (m['s'], m['r0']) if fw is wk[0] else (rf[0], rf[0])
        E1, R1 = (m['e'], m['r1']) if lw is wk[-1] else (rf[1], rf[1])
        lo, hi = SEGS[k0][0], SEGS[k1][1]              # 起訖夾在所在片段內（不露出剪掉的聲音）
        S0, R0, E1, R1 = max(S0, lo), max(R0, lo), min(E1, hi), min(R1, hi)
        s, e = tl(S0, k0), tl(E1, k1)
        if whole: lines, toks = m['lines'], wk
        else:
            toks = [[x[0], x[1], x[2]] for x, _ in run]
            for rng in (range(len(toks)), range(len(toks) - 1, -1, -1)):   # 頭尾空白去掉（同 shown_toks）
                for j in rng:
                    v = toks[j][2].lstrip() if rng.step == 1 else toks[j][2].rstrip(); toks[j][2] = v
                    if v: break
            lines = [''.join(t[2] for t in toks)]
            if not lines[0]: continue
            if e - s < cfg['min_cue_s']: e = s + cfg['min_cue_s']
        if e - s < 0.2: e = s + 0.2
        c = {'s': round(s, 3), 'e': round(e, 3), 'r0': round(R0, 3), 'r1': round(R1, 3), 'ws': m['ws'], 'we': m['we'], 'lines': list(lines), 'who': m['who'], 'wk': toks}
        if m.get('tm'): c['tm'] = True
        c['id'] = m['id'] + ('#%d' % (ri + 1) if ri else ''); res.append(c)
    return res


outc = []
for m in merged: m['_oc'] = mask(m); outc += m['_oc']
outc.sort(key=lambda c: (c['s'], c['e']))
for i, c in enumerate(outc, 1): c['i'] = i
no_overlap(outc)
caption_style.hold_min(outc, lambda c: c.get('tm'), tl(SEGS[-1][1] if SEGS[-1][1] != float('inf') else len(lv) * ST, -1))   # 8 最短顯示（放在遮罩之後：空檔多半是剪掉鄰條留下的；母版不改）
master = []
for m in merged:
    x = {'id': m['id'], 'who': m['who'], 'ws': m['ws'], 'we': m['we'], 'r0': m['r0'], 'r1': m['r1'], 'lines': m['lines'], 'wk': m['wk'], 'out': [c['i'] for c in m.pop('_oc')], 'cut': m['cut']}
    if m.get('tm'): x['tm'] = True
    master.append(x)
common.save_json(os.path.join(OUT, name + '_master.json'), master, ensure_ascii=False, indent=1)   # 母版（逐字稿面板：被剪掉的字幕也看得到、可改字）
print('母版 %d 條（整條剪掉 %d、部分剪掉 %d）' % (len(master), sum(1 for x in master if x['cut'] == 'full'), sum(1 for x in master if x['cut'] == 'part')))
merged = outc
fx = opt('--fix'); fix = common.load_json(fx) if fx else {}; unsure = []
for m in merged:                                       # 校正稿（{編號: 新文字}）直接改進字幕文字：SRT 是唯一文字來源（#20），ASS／面板都讀它
    txt = fix.get(str(m['i']))
    if txt:
        m['lines'] = [l.strip() for l in txt.split(' / ')]
        if txt.endswith('?'): unsure.append(m['i'])
common.save_json(os.path.join(OUT, name + '_cues.json'), merged, ensure_ascii=False, indent=1)   # 原子寫入（2026-11-10 稽核 #13）；wk＝每條的詞（錄音機秒＋顯示字），逐字稿面板對回詞時間用
caption_style.write_text(os.path.join(OUT, name + '_draft.txt'), '\n'.join('%d|%s' % (m['i'], ' / '.join(m['lines'])) for m in merged))
print('草稿 %d 條 → %s' % (len(merged), os.path.join(OUT, name + '_draft.txt')))
if True:                                               # #20（2026-11-11 作者）：每次產生都寫 SRT（節目時間）＝逐字稿面板／監視器 ASS／MP4 燒字幕／交棒的唯一文字來源；上一版留成 <名稱>.prev.srt
    caption_style.write_srt(os.path.join(OUT, name + '.srt'), merged)
    if name == 'captions':
        r = caption_style.write_ass(PROJ, spec); print('ASS %d 條（樣式 %s、一行最多 %d 字）→ %s' % (r.get('n', 0), _cs['preset'], MAXU, r.get('ass')))
    print('SRT %d 條；不確定 %d 條 %s → %s' % (len(merged), len(unsure), unsure[:30], os.path.join(OUT, name + '.srt')))
