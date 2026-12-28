"""核心腳本共用：讀專案檔、工具設定與「專案設定」的參數覆蓋。所有核心腳本以 --project <專案資料夾> 指定專案。
跨平台：tools.json 用 profiles.windows／profiles.mac 分平台設定；project.json 的 media.dir 可寫成 {"windows": "...", "mac": "..."}。"""
import itertools, json, math, os, re, subprocess, sys, time

ZONE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

FRAME_S = 0.02          # 每個分析幀 20 毫秒（共用：量音量的通用單位，開源端也用）
SR = 16000              # 量音量用的取樣率


LV_ASTATS = 'astats=metadata=1:reset=1'                       # 全項統計（每格都算峰值、直流、雜訊底…）
LV_ASTATS_RMS = LV_ASTATS + ':measure_overall=RMS_level:measure_perchannel=none'   # 只算整體 RMS：印出來的數值逐位元相同，長素材快約 2.8 倍


def track_levels_cmd(path, channel=None, stream=None, ffmpeg='ffmpeg', start=0.0, end=None, astats=LV_ASTATS_RMS):
    """track_levels 的 ffmpeg 指令（測試也用）。"""
    cmd = [ffmpeg, '-v', 'error', '-nostdin']
    if start:
        cmd += ['-ss', str(start)]
    if end:
        cmd += ['-t', str(end - start)]
    cmd += wav_in(path)
    if stream is not None:
        cmd += ['-map', '0:a:%d' % stream]
    f = []
    if channel is not None:
        f.append('pan=mono|c0=c%d' % channel)
    f += ['aresample=%d' % SR, 'asetnsamples=n=%d:p=0' % int(SR * FRAME_S), astats,
          'ametadata=print:key=lavfi.astats.Overall.RMS_level:file=-']
    return cmd + ['-vn', '-af', ','.join(f), '-f', 'null', '-']


# ---- 讀素材的時限（-77 g1）：網路磁碟斷線、雲端「僅線上」的檔會讓 ffmpeg／ffprobe 一直等 ----
# 算「多久完全沒有進度」，不算總時間：慢但一直有在讀的不會被停掉。逾時的檔記在 STALLED，同一個程序裡不再等第二次。
try: READ_STALL_S = float(os.environ.get('ATRO_READ_STALL_S') or 120)
except ValueError: READ_STALL_S = 120.0
STALLED = set()


class MediaStall(RuntimeError):
    """素材讀太久沒有反應（訊息＝白話，語言檔 syncq.stalled）"""


def _stall_key(path): return os.path.normcase(os.path.abspath(str(path)))


def stalled(path): return bool(path) and _stall_key(path) in STALLED


def stall_mark(path):
    """記下這支檔讀不動，回要丟的 MediaStall"""
    STALLED.add(_stall_key(path)); return MediaStall(msg('syncq.stalled') % os.path.basename(str(path)))


def stall_check(path):
    if stalled(path): raise stall_mark(path)


class StallClock:
    """沒有進度累計幾秒。一次最多算 2 秒：電腦睡眠、整個流程被暫停的時間不算。"""
    def __init__(self): self.reset()
    def reset(self): self.t = time.monotonic(); self.n = 0.0
    def over(self):
        t = time.monotonic(); self.n += min(2.0, t - self.t); self.t = t; return self.n >= READ_STALL_S


def _stop_proc(p):
    """停掉子程序，不無限等它結束（卡在讀網路磁碟時可能停不掉）"""
    try: p.kill(); p.wait(timeout=5)
    except Exception: pass


def media_read(cmd, path, box, stderr=subprocess.DEVNULL):
    """跑 cmd（讀素材 path），標準輸出一塊一塊交出來；太久沒有新資料＝停掉、丟 MediaStall。結束碼放 box['rc']。"""
    import queue, threading
    stall_check(path)
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=stderr, stdin=subprocess.DEVNULL, bufsize=0); q = queue.Queue(64); off = threading.Event()
    def pump():
        try:
            while not off.is_set():
                d = p.stdout.read(1 << 16)
                while not off.is_set():
                    try: q.put(d, timeout=0.5); break
                    except queue.Full: pass
                if not d: return
        except (OSError, ValueError): pass
    threading.Thread(target=pump, daemon=True).start(); clk = StallClock(); done = False
    try:
        while True:
            try: d = q.get(timeout=min(0.5, READ_STALL_S / 4))
            except queue.Empty:
                if clk.over(): raise stall_mark(path)
                continue
            if not d: break
            yield d
            clk.reset()
        box['rc'] = p.wait(timeout=60); done = True
    finally:
        off.set()
        if not done: _stop_proc(p)
        else: p.stdout.close()


def media_write(cmd, path, out):
    """跑 cmd（讀素材 path、寫出 out）；out 太久沒有變大＝停掉、丟 MediaStall。失敗丟 CalledProcessError（同 subprocess.run check=True）。"""
    stall_check(path); p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL); clk = StallClock(); size = -1
    try:
        while True:
            try: rc = p.wait(timeout=min(0.5, READ_STALL_S / 4)); break
            except subprocess.TimeoutExpired: pass
            try: n = os.path.getsize(out)
            except OSError: n = -1
            if n != size: size = n; clk.reset()
            elif clk.over(): raise stall_mark(path)
    except BaseException: _stop_proc(p); raise
    if rc: raise subprocess.CalledProcessError(rc, cmd)


def media_ahead(paths):
    """先同時摸一下每支素材的頭尾（各 64 KB）：讀不動的一次全部找出來，不用一支一支各等一次時限。回讀不動的檔。"""
    import threading
    fs = [f for f in dict.fromkeys(paths) if f and not stalled(f)]; ok = set()
    def touch(f):
        try:
            if os.path.isfile(f):
                with open(f, 'rb') as h:
                    h.read(65536); n = os.fstat(h.fileno()).st_size
                    if n > 131072: h.seek(n - 65536); h.read(65536)
        except OSError: pass                                              # 壞檔、不見了：照原本的路處理
        ok.add(f)
    ths = [threading.Thread(target=touch, args=(f,), daemon=True) for f in fs]; clk = StallClock()
    for t in ths: t.start()
    while any(t.is_alive() for t in ths) and not clk.over(): time.sleep(0.02)
    bad = [f for f in fs if f not in ok]
    for f in bad: stall_mark(f)
    return bad


def probe_run(path, cmd, timeout, **kw):
    """跑 ffprobe／ffmpeg 看一小段素材；已知讀不動的直接丟 MediaStall，這次超過時限就記下來"""
    stall_check(path)
    try: return subprocess.run(cmd, stdin=subprocess.DEVNULL, timeout=min(timeout, READ_STALL_S), **kw)
    except subprocess.TimeoutExpired: raise stall_mark(path)


def media_dur(path, ffprobe=None):
    """檔長（秒）；讀不到、太久沒有反應＝None"""
    if stalled(path): return None
    try: return float(subprocess.run([ffprobe or load_tools().get('ffprobe', 'ffprobe'), '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', path], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=min(60, READ_STALL_S)).stdout.strip())
    except subprocess.TimeoutExpired: stall_mark(path); return None
    except (ValueError, OSError): return None


def _text_lines(chunks):
    buf = b''
    for d in chunks:
        *ls, buf = (buf + d).split(b'\n')
        for x in ls: yield x.decode('utf-8', 'replace')
    if buf: yield buf.decode('utf-8', 'replace')


def track_levels(path, channel=None, stream=None, ffmpeg='ffmpeg', start=0.0, end=None):
    """回傳每 20ms 的 RMS（dBFS）清單。只用 ffmpeg，是開源／保密兩邊都要的通用音量量測工具。
    perf77：astats 只量整體 RMS（LV_ASTATS_RMS），1 小時的聲軌約 13 秒 → 5 秒，數值不變；
    很舊的 ffmpeg 不認得那兩個選項（一格都沒印就結束）→ 退回全項統計再跑一次。"""
    stall_check(path)
    for astats in (LV_ASTATS_RMS, LV_ASTATS):
        box = {}; out = []; pt = None; gaps = []
        for line in _text_lines(media_read(track_levels_cmd(path, channel, stream, ffmpeg, start, end, astats), path, box, subprocess.STDOUT)):
            if line.startswith('lavfi.astats'):
                v = line.split('=', 1)[1].strip()
                out.append(-120.0 if v in ('-inf', 'inf', 'nan') else max(-120.0, float(v)))
            elif line.startswith('frame:') and 'pts_time:' in line:            # 聲音的時間戳中間跳掉一段（錄影時掉聲音封包、無線斷訊重連）：解出來的樣本是接在一起的，
                try: t = float(line.rsplit('pts_time:', 1)[1])                  # 照樣本數算時間的話缺口之後整段會提早 → 缺的那段補成靜音，包絡才跟畫面走同一把尺
                except ValueError: continue
                if pt is not None and LV_GAP_S[0] + FRAME_S <= t - pt <= LV_GAP_S[1]:
                    n = int(round((t - pt) / FRAME_S)) - 1; gaps.append((len(out) * FRAME_S, n * FRAME_S)); out += [-120.0] * n
                pt = t
        if box['rc'] == 0 and out: break
        if out: raise RuntimeError('讀不到聲軌：%s（channel=%s stream=%s）' % (path, channel, stream))      # 讀到一半才壞（截斷檔）：不是選項的問題，不重讀
    else: raise RuntimeError('讀不到聲軌：%s（channel=%s stream=%s）' % (path, channel, stream))
    LV_GAPS.pop(os.path.abspath(path), None)
    if gaps: LV_GAPS[os.path.abspath(path)] = gaps                          # 這裡不印（建專案等程序的標準輸出是 JSON）：cached_levels 記在快取旁邊，對時步驟統一提示
    return out


LV_GAP_S = (0.1, 3600.0)          # 時間戳跳了多少秒才算缺口（同 ffmpeg aresample 的 min_hard_comp）；超過上限＝時間戳本身壞了，不補
LV_GAPS = {}                      # 這個程序裡 track_levels 量到的缺口 {絕對路徑: [(包絡上的位置秒, 補了幾秒)…]}


def _lat(ch):
    return bool(ch) and ord(ch) < 0x2E80 and ch.isalnum()


def word_space(prev, cur):
    """相鄰兩個 token 都是拉丁字母／數字（前一個結尾、後一個開頭）→ True＝中間要補一個空格；中文與英文、標點前都不加。
    前一個是「字母＋'」結尾（dogs'）也算。"""
    p = prev.rstrip() if prev else ''
    if p[-1:] in ("'", '\u2019') and _lat(p[-2:-1]): p = p[:-1]
    return bool(p) and bool(cur) and _lat(p[-1:]) and _lat(cur[:1])


# ---------- 專案語言（asrlang，2026-12-02）：訪談、短片、字幕都吃同一個 project.json 的 language ----------
# 值＝zh｜en｜ja｜auto（auto＝辨識時用模型偵測，結果記在 language_detected）。其他代碼照原樣交給辨識引擎。
LANG_LEGACY = ('talk.transcript.language', 'captions.language')      # 舊的分開設定（以前預設 zh）：只有改成非 zh 的才認
ASR_PROMPT_ZH = '以下是繁體中文的逐字稿，使用台灣用語。'
ASR_PROMPT_ZH_OPENING = '繁體中文'
HALLUCINATIONS = {   # 靜音處辨識引擎常自己生出來的句子（含這些字、而且整句很短就丟掉）；英文比對不分大小寫
    'zh': ['台灣用語', '繁體中文的逐字稿', '字幕', '謝謝觀看', '感謝觀看', '感謝收看', '訂閱', '請不吝', 'Amara', '字幕由', '點贊', '點點頻道'],
    'en': ['thanks for watching', 'thank you for watching', 'please subscribe', 'like and subscribe', 'subtitles by', 'amara.org', 'transcription by'],
    'ja': ['ご視聴ありがとうございま', 'ご清聴ありがとうございま', 'チャンネル登録', '高評価', 'Amara', '字幕は自動', '字幕作成'],
}


def norm_lang(v):
    s = str(v or '').strip().lower()
    if not s: return ''
    if s in ('auto', '自動', '自動偵測'): return 'auto'
    for k, pre in (('zh', ('zh', 'chinese', 'cmn')), ('en', ('en',)), ('ja', ('ja', 'jp'))):
        if s.startswith(pre): return k
    return s


def project_lang(spec):
    """專案語言設定（'zh'｜'en'｜'ja'｜'auto'）。沒設＝zh（舊專案行為不變）。"""
    top = norm_lang(spec.get('language'))
    if top in ('', 'zh'):
        for k in LANG_LEGACY:
            v = norm_lang(get_path(spec, k))
            if v not in ('', 'zh'): return v
    return top or 'zh'


def content_lang(spec):
    """內容實際語言：設定是 auto 時回偵測結果；還沒偵測過回 None。"""
    v = project_lang(spec)
    if v != 'auto': return v
    d = norm_lang(spec.get('language_detected'))
    return d if d not in ('', 'auto') else None


# 使用者手動改過的字（nx-78-keepedit，2026-12-24）：重產字幕時原樣保留，不簡轉繁、不套用語對照（caption_build）。
# 記在逐字稿句段的 kept＝[[第幾個詞, 那個詞現在的字]]；整句改字時同一個詞裡只有一部分是使用者打的，多一欄 [[起, 迄], …]（詞裡第幾個字）。
# 放在句段、不放進詞裡：舊版 App 不認得就略過，時間平移／重新分字整句搬也跟著走。字對不上（舊版又改過、復原）＝那筆不算。
def kept_words(seg):
    """→ {第幾個詞: True（整個詞）｜[[起, 迄], …]}"""
    w = seg.get('w') or []; out = {}
    for x in seg.get('kept') or []:
        if isinstance(x, (list, tuple)) and len(x) >= 2 and isinstance(x[0], int) and 0 <= x[0] < len(w) and str(w[x[0]][2]) == x[1]: out[x[0]] = x[2] if len(x) > 2 else True
    return out


def set_kept(seg, marks):
    """marks＝同 kept_words 的回傳；用現在的字寫回句段。空的＝拿掉欄位（檔案跟沒改過時一樣）"""
    L = [[k, seg['w'][k][2]] + ([] if m is True else [m]) for k, m in sorted(marks.items()) if k < len(seg['w']) and seg['w'][k][2]]
    if L: seg['kept'] = L
    else: seg.pop('kept', None)


def script_lang(text):
    """看文字猜語言（假名→ja；漢字比拉丁詞多→zh；拉丁字→en）；看不出來回 None。"""
    s = str(text or '')
    kana = sum(1 for c in s if '\u3040' <= c <= '\u30ff')
    han = sum(1 for c in s if '\u3400' <= c <= '\u9fff')
    lat = len(re.findall(r'[A-Za-z\u00c0-\u024f]+', s))
    if kana >= 3 and kana >= 0.1 * (kana + han): return 'ja'
    if han and han >= lat: return 'zh'
    if lat: return 'en'
    return None


def ui_default_lang():
    """新專案的預設語言＝App 介面語言（<App 資料夾>/settings.json 的 lang）：沒設／zh→zh、en→en、ja→ja、其他（AI 翻的介面語言）→自動偵測。"""
    try: v = load_json(os.path.join(app_dir(), 'settings.json')).get('lang')
    except Exception: v = None
    v = norm_lang(v)
    return v if v in ('zh', 'en', 'ja', 'auto') else ('auto' if v else 'zh')


_MSG = {}
def _msg_lang():
    l = ui_default_lang()
    return l if l in ('zh', 'en', 'ja') else 'en'


def msg(key, lang=None):
    """Python 端的介面訊息（i18n2）：鍵在語言檔（np.＝素材判斷、ex.＝輸出／流程訊息…），依 App 介面語言（settings.json lang）取字；缺字回退繁中，再沒有回鍵本身。
    值保留 %s／%d 格式，呼叫處自己 `msg(鍵) % (…)`。程式裡拿來「比對」的字不要走這裡。"""
    l = norm_lang(lang) if lang else _msg_lang()
    if l not in ('zh', 'en', 'ja'): l = 'en'
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for c in ((l, 'zh') if l != 'zh' else ('zh',)):
        d = _MSG.get(c)
        if d is None:
            try: d = load_json(os.path.join(base, 'locales', {'zh': 'zh-TW'}.get(c, c) + '.json'))
            except Exception: d = {}
            _MSG[c] = d
        v = d.get(key)
        if isinstance(v, str) and v: return v
    return key


def speaker_default(n, lang=None):
    """講話者預設名稱（i18n2）：zh「講話者N」、en「Speaker N」、ja「話者N」；字串取語言檔 prev.c.nextSpeakerName.01（頁面補位的空軌同一條）。AI 翻的其他介面語言用英文。"""
    return msg('prev.c.nextSpeakerName.01', lang).replace('{k}', str(n))


def save_detected_lang(proj, code):
    """自動偵測的結果記進 project.json（language_detected）。"""
    p = os.path.join(proj, 'project.json'); d = load_json(p)
    if d.get('language_detected') != code: d['language_detected'] = code; save_json(p, d, ensure_ascii=False, indent=1)


def hallucinations(lang, user=None):
    """這個語言的誤聽字詞清單。user＝使用者設定的清單：跟中文預設不同（改過）就照使用者的，另外併上該語言清單。"""
    base = HALLUCINATIONS.get(lang, [])
    zh_default = ['台灣用語', '繁體中文的逐字稿', '字幕', '謝謝觀看', '訂閱']
    if not user or sorted(user) == sorted(zh_default): return list(zh_default if lang == 'zh' and user else base)
    return list(user) + ([] if lang == 'zh' else [x for x in base if x not in user])


def is_hallucination(text, lang, phrases):
    t = str(text or '')
    if lang == 'zh': return any(b in t for b in phrases)
    low = t.lower()
    return any(str(b).lower() in low for b in phrases)


def asr_prompt(lang, value, zh_default=ASR_PROMPT_ZH):
    """提示詞：中文照設定；其他語言不給中文的預設提示句（使用者自己改過的照給）。"""
    if lang == 'zh': return value
    return '' if value in (ASR_PROMPT_ZH, ASR_PROMPT_ZH_OPENING, zh_default) else value


def platform_key():
    return {'win32': 'windows', 'darwin': 'mac'}.get(sys.platform, 'linux')


def parse_project(argv=None):
    """從 argv 取出 --project <dir>，回傳 (專案資料夾, 剩下的參數)。"""
    a = list(sys.argv[1:] if argv is None else argv)
    if '--project' not in a:
        sys.exit('用法：加上 --project <專案資料夾>（例如 projects\\wuling_test）')
    i = a.index('--project')
    d = os.path.abspath(a[i + 1])
    del a[i:i + 2]
    return d, a


def app_name():
    """軟體名稱＝brand.json 的 name（brand118 唯一來源）；讀不到用 Atro。"""
    try:
        b = load_json(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'brand.json'))
        return str(b.get('name') or b.get('name_zh') or '').strip() or 'Atro'
    except Exception:
        return 'Atro'


class _Tracked(dict):
    '''load_json 讀到的 project.json：多記「讀的是哪個檔、當時的內容」，save_json 存回同一個檔時用來合併（見 _pj_merge）。其他行為跟 dict 一樣。'''
    _path = _base = None


class BadJsonError(ValueError):
    '''load_json 讀到的檔不是完整的 JSON（寫到一半、被改壞、編碼認不得）。訊息帶檔名與白話原因；它是 ValueError，原本接 ValueError／Exception 的地方照舊。'''


def _json_text(raw):
    """檔案位元組 → 文字。記事本／PowerShell 存出來的常帶 BOM 或整份是 UTF-16：照 BOM 解碼，不讓專案因此開不了。換行照文字模式的讀法收成 \\n（跟以前 open(…, encoding='utf-8').read() 一樣）。"""
    if raw[:3] == b'\xef\xbb\xbf': t = raw[3:].decode('utf-8')
    elif raw[:2] in (b'\xff\xfe', b'\xfe\xff'): t = raw.decode('utf-16')
    else: t = raw.decode('utf-8')
    return t.replace('\r\n', '\n').replace('\r', '\n')


READ_WAITS = (0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.15, 0.2)             # 讀檔被擋時每次等多久（秒）：先密集短試（撞到的多半是別人換檔的那一瞬間）、再拉長；全部約 0.5 秒


def _read_bytes(path):
    """讀整個檔。Windows 上剛好有人在換這個檔（寫暫存檔→改名蓋過去的那一瞬間），或被防毒／同步程式獨占開著，open 會 PermissionError：
    等一下再讀，試完還不行才丟出去。實機量過（2026-12-23，Windows 10）：一邊連續換檔、一邊連續讀，4 萬次讀有 12～115 次撞到；
    以前撞到＝讀專案檔的那個步驟直接失敗（一串 PermissionError 追蹤），重跑又好了，查不出原因。"""
    for w in READ_WAITS + (None,):
        try:
            with open(path, 'rb') as f: return f.read()
        except PermissionError:
            if w is None: raise
            time.sleep(w)


def _read_text(path):
    return _json_text(_read_bytes(path))


_BAD_BUSY = []
def _bad_json_msg(path, raw, e):
    """壞檔的白話訊息（cm.091 空檔／cm.092 內容不對）。路徑放在句尾：問題回報的遮罩會把路徑整段收掉，放中間會連後面的字一起吃掉。
    取字會讀 settings.json 與語言檔：那兩個檔自己壞掉時不再繞回來。"""
    if _BAD_BUSY: return '%s: %s' % (e, path)
    _BAD_BUSY.append(1)
    try: return msg('cm.091') % (path,) if not raw.strip(b'\x00 \t\r\n') else msg('cm.092') % (e, path)
    except Exception: return '%s: %s' % (e, path)
    finally: _BAD_BUSY.pop()


_OBJ_FILES = ('project.json', 'logic.json', 'run_state.json')             # 最外層一定是物件的專案檔：讀到 null、清單、字串＝被改壞了，跟格式錯一樣處理


def load_json(path):
    raw = _read_bytes(path)
    try:
        txt = _json_text(raw); j = json.loads(txt)
        if not isinstance(j, dict) and os.path.basename(os.fspath(path)) in _OBJ_FILES: raise ValueError('top level is %s, expected an object' % type(j).__name__)
    except ValueError as e: raise BadJsonError(_bad_json_msg(os.fspath(path), raw, e)) from None   # UnicodeDecodeError、JSONDecodeError 都是 ValueError
    if isinstance(j, dict) and os.path.basename(os.fspath(path)) == 'project.json':
        j = _Tracked(j); j._path = os.path.abspath(path); j._base = txt
    return j


def _merge_id(x):
    '''清單裡一筆的身分（講話者 name、攝影機 file…）；認不出來＝None'''
    if isinstance(x, str): return x
    if isinstance(x, dict): return next((k + ':' + x[k] for k in ('name', 'file', 'rel') if isinstance(x.get(k), str) and x[k]), None)
    return None


def merge3(base, mine, cur):
    '''三方合併：以磁碟現在的 cur 為底，只套上 mine 相對 base 改過的地方（兩邊改同一個值＝mine 為準；mine 刪掉的才刪）。
    清單：每筆都認得身分且不重複才逐筆合併，否則整個清單以有改的那邊為準（兩邊都改＝mine）。'''
    if mine == base: return cur
    if cur == base or cur == mine: return mine
    if isinstance(base, dict) and isinstance(mine, dict) and isinstance(cur, dict):
        out = {}
        for k in list(cur) + [k for k in mine if k not in cur]:
            if k in mine and k in cur: out[k] = merge3(base.get(k), mine[k], cur[k])
            elif k in cur:
                if k not in base: out[k] = cur[k]                      # 別人新加的（我這份沒看過）＝留著；base 有、我刪了＝刪
            elif k not in base or mine[k] != base[k]: out[k] = mine[k]  # 我新加或改過的；別人刪了而我沒動＝維持刪掉
        return out
    if isinstance(base, list) and isinstance(mine, list) and isinstance(cur, list):
        ids = [[_merge_id(x) for x in L] for L in (base, mine, cur)]
        if all(None not in i and len(set(i)) == len(i) for i in ids):
            B, M, C_ = (dict(zip(i, L)) for i, L in zip(ids, (base, mine, cur))); out = []
            for k in ids[1] + [k for k in ids[2] if k not in M]:       # 順序照 mine，別人新加的接在後面
                if k in M and k in C_: out.append(merge3(B[k], M[k], C_[k]) if k in B else M[k])
                elif k in M:
                    if k not in B or M[k] != B[k]: out.append(M[k])
                elif k not in B: out.append(C_[k])
            return out
    return mine


def _pj_merge(path, obj):
    '''存回 project.json 前重讀磁碟：讀進來之後別人（App、AI、其他步驟）寫過＝只套上自己改的欄位，不整份蓋回去。回 (要寫的物件, 重讀到的原文)'''
    try:
        cur = _read_text(path)
        return (obj if cur == obj._base else merge3(json.loads(obj._base), json.loads(json.dumps(obj)), json.loads(cur))), cur
    except (OSError, ValueError): return obj, None                       # 檔不在／讀不懂：照舊整份寫


_PCACHE = {}
def probe_cache(cpath, kind, path, fn):
    """winperf：ffprobe 類小結果的跨行程快取（開專案每次都重跑 ffprobe）。鍵＝kind＋檔案完整路徑，值只在檔案大小＋修改時間（ns）都沒變時沿用。
    fn(path) 回 None＝這次失敗、不記；讀寫快取失敗一律當沒快取（照舊呼叫 fn）。cpath＝快取檔（<專案>/暫存/probe_cache.json 等可重建的位置）。"""
    try: st = os.stat(path); key = '%d:%d' % (st.st_size, st.st_mtime_ns)
    except OSError: return fn(path)
    d = _PCACHE.get(cpath)
    if d is None:
        try: d = load_json(cpath)
        except Exception: d = {}
        if not isinstance(d, dict): d = {}
        _PCACHE[cpath] = d
    k = kind + '|' + os.path.normcase(os.path.abspath(path))
    e = d.get(k)
    if isinstance(e, list) and len(e) == 2 and e[0] == key: return e[1]
    v = fn(path)
    if v is None: return v
    d.pop(k, None); d[k] = [key, v]
    while len(d) > 500: d.pop(next(iter(d)))                          # 舊的先丟（搬走／刪掉的檔不會一直累積）
    try:
        os.makedirs(os.path.dirname(os.path.abspath(cpath)), exist_ok=True); tmp = '%s.%d.part' % (cpath, os.getpid())
        with open(tmp, 'w', encoding='utf-8') as f: json.dump(d, f, ensure_ascii=False)
        os.replace(tmp, cpath)
    except Exception: pass
    return v


def set_path(d, dotted, value):
    """d['a']['b'] = value（路徑用點分隔，中間不存在就建立）。"""
    keys = dotted.split('.')
    for i, k in enumerate(keys[:-1]):
        if isinstance(d, list):                                    # 清單索引：podcast.speakers.0.audio.file
            k = int(k)
            while len(d) <= k: d.append({})
            d = d[k]
        else:
            d = d.setdefault(k, [] if keys[i + 1].isdigit() else {})
    k = keys[-1]
    if isinstance(d, list):
        k = int(k)
        while len(d) <= k: d.append({})
    d[k] = value


def get_path(d, dotted, default=None):
    for k in dotted.split('.'):
        if isinstance(d, list) and k.isdigit() and int(k) < len(d):
            d = d[int(k)]; continue
        if not isinstance(d, dict) or k not in d:
            return default
        d = d[k]
    return d


def load_logic(proj):
    """專案設定（logic.json）。檔壞了不讓流程當掉：heal_json 換回備份，沒有備份就當成沒設定過（印 ⚠ 說明）。形狀不對的欄位（params 不是物件…）當成沒有。"""
    p = os.path.join(proj, 'logic.json')
    if not os.path.exists(p): return {'params': {}, 'modules': {}}
    try: j = load_json(p)
    except BadJsonError:
        j, note = heal_json(proj, p)
        if note: print(note + ('' if j is not None else msg('cm.096')), file=sys.stderr, flush=True)   # stderr：有些腳本的 stdout 整段是給 App 解析的 JSON
    if not isinstance(j, dict): j = {}
    for k in ('params', 'modules'):
        if k in j and not isinstance(j[k], dict): j[k] = {}
    return j if j else {'params': {}, 'modules': {}}


_OS_WHY = (('cm.100', (28,), (39, 112)),                                  # 磁碟滿了
           ('cm.101', (1, 13, 16, 26, 30), (5, 19, 32, 33)),              # 被鎖住／不能寫入
           ('cm.102', (36, 63), (206,)),                                 # 路徑太長
           ('cm.103', (2, 5, 6, 19, 20, 57, 60, 64, 65, 110, 113), (2, 3, 15, 21, 53, 55, 59, 64, 67, 1167)))   # 找不到（外接碟、網路磁碟斷線）
def os_why(e):
    """系統錯誤（OSError，或一行含 [Errno N]／[WinError N] 的錯誤訊息）→ 一句白話原因；認不得的回原文。
    Windows 的 errno 是另一套編號，所以有 WinError 就只看它。"""
    en = wn = None
    if isinstance(e, OSError): en, wn = e.errno, getattr(e, 'winerror', None)
    else:
        m = re.search(r'\[WinError (\d+)\]', str(e)); wn = int(m.group(1)) if m else None
        m = re.search(r'\[Errno (\d+)\]', str(e)); en = int(m.group(1)) if m else None
    for key, errnos, winerrs in _OS_WHY:
        if (wn in winerrs) if wn is not None else (en in errnos): return msg(key)
    return str(e)


_BOOT = []
def boot_time():
    """這台電腦這次開機的時間（epoch 秒）；量不到回 None。"""
    if _BOOT: return _BOOT[0]
    t = None
    try:
        if os.name == 'nt':
            import ctypes
            f = ctypes.windll.kernel32.GetTickCount64; f.restype = ctypes.c_ulonglong
            t = time.time() - f() / 1000.0
        elif sys.platform == 'darwin':
            m = re.search(r'sec = (\d+)', subprocess.run(['sysctl', '-n', 'kern.boottime'], capture_output=True, text=True, timeout=5).stdout)
            t = float(m.group(1)) if m else None
        else:
            with open('/proc/uptime') as f: t = time.time() - float(f.read().split()[0])
    except Exception: t = None
    _BOOT.append(t); return t


def _rec_time(when):
    """epoch 秒，或 'YYYY-MM-DD HH:MM:SS'（本機時間）→ epoch 秒；看不懂回 None。"""
    if when in (None, ''): return None
    try: return float(when) if isinstance(when, (int, float)) else time.mktime(time.strptime(str(when)[:19], '%Y-%m-%d %H:%M:%S'))
    except (ValueError, OverflowError): return None


def before_boot(when):
    """when（epoch 秒，或 'YYYY-MM-DD HH:MM:SS' 本機時間）確定比這次開機早＝那時候記下的行程編號一定不在了（當機、斷電、強制重開機後，同一個編號可能已經是別的程式）。
    判斷不了（量不到開機時間、時間格式不對）一律回 False，照舊只看行程還在不在。"""
    b = boot_time(); t = _rec_time(when)
    return b is not None and t is not None and t < b - 10


def proc_started(pid):
    """行程 pid 現在這一個是什麼時候啟動的（epoch 秒）；不在了、問不到回 None。"""
    try:
        if os.name == 'nt':
            import ctypes
            from ctypes import wintypes
            k = ctypes.windll.kernel32
            k.OpenProcess.restype = wintypes.HANDLE; k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            k.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4; k.CloseHandle.argtypes = [wintypes.HANDLE]
            h = k.OpenProcess(0x1000, False, int(pid))                        # PROCESS_QUERY_LIMITED_INFORMATION
            if not h: return None
            try:
                code = wintypes.DWORD(); k.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
                if k.GetExitCodeProcess(h, ctypes.byref(code)) and code.value != 259: return None   # 259＝STILL_ACTIVE；已經結束、只是還有人握著控制代碼的行程照樣開得到＝當作不在了
                c, e, kt, ut = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
                if not k.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(kt), ctypes.byref(ut)): return None
                return ((c.dwHighDateTime << 32) | c.dwLowDateTime) / 1e7 - 11644473600.0
            finally: k.CloseHandle(h)
        r = subprocess.run(['ps', '-o', 'lstart=', '-p', str(int(pid))], capture_output=True, text=True, timeout=5, env=dict(os.environ, LC_ALL='C', LANG='C'))
        t = ' '.join(r.stdout.split())
        return time.mktime(time.strptime(t, '%a %b %d %H:%M:%S %Y')) if r.returncode == 0 and t else None
    except Exception: return None


PID_SLACK_S = 60                                                        # 行程比「記下它的時間」晚這麼多才啟動＝不是當時那一個（時鐘校正、紀錄只到秒，留寬）
def pid_reused(pid, when):
    """when 記下的行程編號 pid，現在這個編號是「之後才啟動的別的程式」＝True（被系統拿去重用了）。
    分析被強制結束（App 當掉、工作管理員結束、登出）後紀錄留著，Windows 很快就會把編號給別的程式：只看「編號還在」會一直以為分析在跑，按停止還會結束到那個不相干的程式。
    判斷不了（沒有記時間、問不到啟動時間）回 False，照舊只看行程還在不在。"""
    t = _rec_time(when)
    if t is None: return False
    st = proc_started(pid)
    return st is not None and st > t + PID_SLACK_S


SAVE_WAITS = (0.002, 0.005, 0.01, 0.02, 0.04, 0.08, 0.15, 0.25, 0.4, 0.5, 0.6, 0.7)   # 換檔被擋時每次等多久（秒），全部約 2.8 秒。先密集短試、再拉長：
# Windows 實機量過（2026-12-23）——有人正好在讀／在換同一個檔時 os.replace 約 5% 會被擋（WinError 5），那種一瞬間就過了，多試幾次比等久有用；
# 防毒掃描、雲端同步上傳會握比較久，靠後面幾次長的等。


def _tmp_name(path):
    import threading as _th
    return '%s.%d.%d.json.tmp' % (path, os.getpid(), _th.get_ident() % 1000000)


def _swap_in(tmp, path, expect=None):
    """把寫好的暫存檔換進去。expect 對不上＝別人寫過：刪暫存檔、回 None。Windows 上目標被別的程式開著會 PermissionError：等一下再試，試完還不行才丟出去。"""
    for w in SAVE_WAITS + (None,):
        try:
            if expect is not None and _read_text(path) != expect: os.remove(tmp); return None
            os.replace(tmp, path); return path
        except PermissionError:
            if w is None: raise
            time.sleep(w)


def _bak_copies(proj, path):
    """壞檔可以換回的複本，新到舊：[(時間, 給人看的時間, 路徑)]。來源＝專案 .autosave/<yyyymmdd_HHMMSS>[_m]/ 裡同一個相對路徑（desktop/autosave.js 存的）；
    project.json 另加同資料夾的 project.json.bak*（重新連結素材、修輸出規格前留的）。"""
    out = []; rel = os.path.relpath(path, proj); root = os.path.join(proj, '.autosave')
    try: names = os.listdir(root)
    except OSError: names = []
    for n in names:
        if not re.match(r'^\d{8}_\d{6}(_m)?$', n): continue
        try: t = time.mktime(time.strptime(n[:15], '%Y%m%d_%H%M%S'))
        except (ValueError, OverflowError): continue
        out.append((t, '%s-%s-%s %s:%s' % (n[:4], n[4:6], n[6:8], n[9:11], n[11:13]), os.path.join(root, n, rel)))
    if os.path.basename(path) == 'project.json':
        d = os.path.dirname(os.path.abspath(path))
        try: sib = [x for x in os.listdir(d) if x.startswith('project.json.bak')]
        except OSError: sib = []
        for x in sib:
            try: t = os.path.getmtime(os.path.join(d, x))
            except OSError: continue
            out.append((t, time.strftime('%Y-%m-%d %H:%M', time.localtime(t)), os.path.join(d, x)))
    return sorted(out, key=lambda r: -r[0])


def heal_json(proj, path, must=False, pick=None):
    """專案裡的狀態檔讀不出來（不是完整的 JSON）時自救：不讓流程卡住，也不默默拿錯的內容繼續。回 (內容或 None, 給使用者看的說明或 '')。
    1. 等 0.3 秒再讀一次：別的程式正寫到一半的話，這次就好了。
    2. 有備份（_bak_copies）＝換回最新一份讀得懂的，壞檔另存 <檔>.broken_<時間>（空檔沒東西可留，不存）。
    3. 沒有備份＝把壞檔改名移開、當成沒有這個檔（project.json 例外：留在原位、丟 BadJsonError——沒有它流程走不下去）。
    4. project.json／logic.json 換過或沒了＝run_state.json 一起移開：已完成的步驟是照壞掉前的內容算的，全部重新跑，不拿舊結果當新的。
    5. 專案資料夾寫不進去（唯讀、磁碟滿、檔被別的程式鎖住）＝什麼都不刪、不留半套：有備份就這次先照備份的內容進行，說明裡講清楚是寫不進去。
       project.json，或呼叫端之後還會自己去讀這個檔（must）＝丟 BadJsonError（白話原因）。
    pick(備份的時間, 內容)＝這份備份能不能直接用：True＝照原樣、None＝不能用（看更舊的）、其他＝改用這個內容（逐字稿：換算成現在的時間）。"""
    time.sleep(0.3)
    try: return load_json(path), ''
    except BadJsonError as e: err = e
    except OSError: return None, ''                                         # 這 0.3 秒裡被移走了
    name = os.path.basename(path); stamp = time.strftime('%Y%m%d_%H%M%S'); kept = ''; good = when = obj = None
    for _t, label, src in _bak_copies(proj, path):                          # 最新一份讀得懂的備份
        try:
            with open(src, 'rb') as f: g = f.read()
            j = json.loads(_json_text(g))
            if name in _OBJ_FILES and not isinstance(j, dict): continue
            x = pick(_t, j) if pick else True
            if x is None: continue
            if x is not True: j = x; g = json.dumps(j, ensure_ascii=False, indent=1).encode('utf-8')
            good, when, obj = g, label, j; break
        except (OSError, ValueError): continue
    if good is None and name == 'project.json': raise BadJsonError(msg('cm.099') + str(err))   # 原檔留在原位，不另存（每跑一支腳本都會走到這裡）
    try:
        with open(path, 'rb') as f: raw = f.read()
    except OSError: raw = b''
    has = bool(raw.strip(b'\x00 \t\r\n')); keep = '%s.broken_%s' % (path, stamp); tmp = _tmp_name(path)
    try:
        if good is not None:                                                # 先把備份寫成暫存檔（寫不進去＝什麼都還沒動），再留壞檔、換檔
            with open(tmp, 'wb') as f: f.write(good); f.flush(); os.fsync(f.fileno())
            if has:
                try:
                    with open(keep, 'wb') as f: f.write(raw)
                    kept = keep
                except OSError: pass
            _swap_in(tmp, path)
        elif has: os.replace(path, keep); kept = keep                       # 沒有備份：改名移開（不多佔空間，也不會留半份）
        else: os.remove(path)
    except OSError as e:                                                    # 寫不進去：這次做的暫存檔、壞檔複本收掉（不然每跑一支腳本多一份），壞檔留在原位
        for x in (tmp, kept):
            try:
                if x: os.remove(x)
            except OSError: pass
        why = os_why(e)
        if good is not None and (must or name == 'project.json'): raise BadJsonError(msg('cm.105') % why + str(err))
        if good is not None: return obj, msg('cm.106') % (name, when, why)
        if must: raise BadJsonError(msg('cm.094') % name + msg('cm.107') % why)
        return None, msg('cm.094') % name + msg('cm.107') % why
    if good is not None:
        try: obj = load_json(path)                                          # 讀回來（project.json 要是可以合併存回的那種）
        except (OSError, ValueError): pass
    tail = (msg('cm.095') % os.path.basename(kept)) if kept else ''
    if name in ('project.json', 'logic.json'):
        rs = os.path.join(proj, 'run_state.json')
        try:
            if os.path.exists(rs): os.replace(rs, '%s.broken_%s' % (rs, stamp)); tail += msg('cm.097')
        except OSError: pass
    return obj, (msg('cm.093') % (name, when) if good is not None else msg('cm.094') % name) + tail


def habits_home():
    """個人剪輯習慣檔所在（2026-11-12）：App 傳 EDITDESK_HABITS_DIR（＝HOME）；終端機直接跑用 EDITDESK_HOME 或預設使用者資料夾。"""
    h = os.environ.get('EDITDESK_HABITS_DIR') or os.environ.get('EDITDESK_HOME')
    if h: return h
    return app_dir()


def habits_mode(spec):
    return 'reel' if 'REEL' in str((spec or {}).get('mode', '')).upper() else 'talk'


def load_habits(mode):
    """<HOME>/habits_<talk|reel>.json 的 values（{點路徑: 值}）；沒有／壞掉＝{}。"""
    try:
        j = load_json(os.path.join(habits_home(), 'habits_%s.json' % mode))
        v = j.get('values') if isinstance(j, dict) else None
        return v if isinstance(v, dict) else {}
    except Exception:
        return {}


def has_transcript_work(proj):
    """這個專案（子專案含母專案）有沒有做過或做到一半的逐字稿：完成的逐字稿檔，或 Whisper／Qwen 續跑紀錄。"""
    for d in {os.path.join(proj, 'talk'), os.path.join(parent_root(proj), 'talk')}:
        for x in (d, os.path.join(d, '_stale')):
            for n in os.listdir(x) if os.path.isdir(x) else []:
                if n in ('opening_mix.json', 'asr_resume.json', 'asr_resume_whisper.json') or (
                        n.startswith('transcript_') and n.endswith('.json') and n not in ('transcript_edits.json', 'transcript_extend.json')): return True
    return False


def migrate_asr_model(proj, tools=None):
    """asrst（12-23 作者：改預設即可，不叫使用者自己改）：舊專案樣板寫死的 large-v3 → large-v3-turbo，寫回 project.json。
    只在 Whisper 不是 mlx 的電腦（Windows）；做過或做到一半逐字稿的不動（不重聽、續跑不換模型）；專案設定頁自己選過的（logic.json params）不動。
    talk.transcript.model_migrated 有記＝遷移過（新專案樣板也寫），之後改回 large-v3 不再改。回是否有改。"""
    try:
        w = (tools or load_tools()).get('whisper') or {}
        if str(w.get('engine', '')).lower().startswith('mlx'): return False
        spec = load_json(os.path.join(proj, 'project.json'))
        tx = get_path(spec, 'talk.transcript')
        if not isinstance(tx, dict) or tx.get('model') != 'large-v3' or tx.get('model_migrated'): return False
        if 'talk.transcript.model' in load_logic(proj).get('params', {}) or has_transcript_work(proj): return False
        tx.update(model='large-v3-turbo', model_migrated=True)
        save_json(os.path.join(proj, 'project.json'), spec, ensure_ascii=False, indent=1)
        return True
    except Exception as e:                                                  # 改不成不能擋開專案／逐字稿
        print('（辨識模型沒有改成 large-v3-turbo：%s）' % e, flush=True); return False


def load_spec(proj):
    """讀 project.json，再套用 logic.json 的參數覆蓋（專案設定上改的、已套用的參數）。
    剪輯習慣（2026-11-12 作者）：作者核准過的個人預設（<HOME>/habits_talk.json／habits_reel.json）夾在兩者中間——蓋過 project.json 的預設，
    但專案 logic.json 自己設的值優先。"""
    pj = os.path.join(proj, 'project.json')
    try: spec = load_json(pj)
    except BadJsonError:
        spec, note = heal_json(proj, pj)                                    # 沒有備份可換＝丟 BadJsonError（訊息帶檔名與原因）
        if note: print(note, file=sys.stderr, flush=True)
        if spec is None: raise
    for path, value in load_habits(habits_mode(spec)).items():
        set_path(spec, path, value)
    params = load_logic(proj).get('params', {})
    for path, value in params.items():
        set_path(spec, path, value)
    if 'language' not in params:                       # asrlang：舊的分開語言設定改成非 zh 的 → 併進專案語言
        v = project_lang(spec)
        if v != norm_lang(spec.get('language')) and v != 'zh': spec['language'] = v
    return spec


def export_presets():
    """輸出平台規格單一參數表（exp12，core/export_presets.json）。"""
    return load_json(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'export_presets.json'))


TALK_EXPORT_KEYS = ('codec', 'bitrate', 'quality', 'audio')


def talk_platform(spec):
    """訪談「發佈影片」平台：export.platform 有存＝照它（youtube｜custom）；沒存過（-51 以前的舊專案）＝custom，輸出與 -51 一模一樣（燒字幕、原碼率規則）。
    YouTube 預設只給新建專案（樣板寫 platform:youtube）或使用者在輸出視窗明確選了才套（fix52：舊專案打開與輸出結果不變）。"""
    ex = spec.get('export') if isinstance(spec.get('export'), dict) else {}
    v = ex.get('platform')
    return v if v in ('youtube', 'custom') else 'custom'


def talk_youtube(w, h, fps):
    """YouTube 預設 → export 覆蓋值（H.264、碼率照參數表 mbps_by_h 依高度／影格率查、聲音）。高度取最接近且不小於的那檔（720 以下用 1080 的）。"""
    t = export_presets()['targets']['youtube']; tb = t['video']['mbps_by_h']; hs = sorted(int(k) for k in tb)
    short = min(int(w or 0), int(h or 0)) or 1080
    key = next((k for k in hs if short <= k), hs[-1])
    mb = tb[str(key)]['60' if float(fps or 30) > 30.5 else '30']
    return {'codec': 'H.264（MP4）', 'bitrate': '%d Mbps' % mb, 'quality': '高品質', 'audio': t['audio']['label']}


def projects_dir(zone=None):
    """專案根目錄（W8／盤點 3.1：專案不再跟程式放同一個 git 倉庫）：環境變數 EDITDESK_PROJECTS → 設定檔固定位置（proj89）→ tools.local.json／tools.json 的 projects_dir
    → <工作區>/projects（預設，相容舊版）。桌面版 main.js projectsDir() 同一套。"""
    z = zone or ZONE
    v = os.environ.get('EDITDESK_PROJECTS', '')
    if not v and os.path.abspath(z) == os.path.abspath(ZONE):   # proj89：系統設定「專案存放位置＝固定位置」存在 App 設定檔 settings.json（proj_loc／proj_dir），桌面版 main.js projectsDir() 同一套
        try:
            with open(os.path.join(app_dir(), 'settings.json'), encoding='utf-8') as f: st = json.load(f)
            if st.get('proj_loc') == 'fixed' and st.get('proj_dir'): v = str(st['proj_dir'])
        except Exception: v = ''
    if not v:
        try: v = load_tools().get('projects_dir') or '' if os.path.abspath(z) == os.path.abspath(ZONE) else ''
        except Exception: v = ''
    return os.path.abspath(os.path.expanduser(v)) if v else os.path.join(z, 'projects')


def app_settings():
    """App 自己的設定檔 settings.json（不是專案的）；讀不到＝空 dict。桌面版 main.js 寫、這裡唯讀。"""
    try:
        with open(os.path.join(app_dir(), 'settings.json'), encoding='utf-8') as f: st = json.load(f)
        return st if isinstance(st, dict) else {}
    except Exception: return {}


def exp_switch_engine(explicit=None):
    """機位切換引擎（N6 系統設定「實驗功能」）。優先序：命令列／呼叫端明給（explicit）> 環境變數 EDITDESK_SWITCH_ENGINE
    > 專案 logic.json 明寫的 podcast.switch.engine（呼叫端以 explicit 傳入）> App 設定檔 exp_switch_content（明確關＝rules）> content（2026-12-22 起的預設）。
    只回 'content'／'rules'。desktop/expflags.js switchEngine 同一套。"""
    for v in (explicit, os.environ.get('EDITDESK_SWITCH_ENGINE')):
        v = str(v or '').lower()
        if v in ('content', 'rules'): return v
    return 'rules' if app_settings().get('exp_switch_content') is False else 'content'


# content 引擎自己的預設（2026-12-22 作者拍板「丙」組）。規則引擎沿用 speaker_switch DEFAULTS，不受影響
CONTENT_SWITCH = {'min_shot_s': 3.0, 'bridge_via_wide': False, 'ref_s': 7.0, 'flex_s': 3.0}
_RULES_SWITCH = {'min_shot_s': 4.0, 'bridge_via_wide': True, 'ref_s': 4.5, 'flex_s': 1.5}


def content_switch_over(proj, spec, mine=None):
    """content 引擎要蓋上去的 podcast.switch 值。使用者自己設過的不蓋：logic.json params、剪輯習慣檔有這個鍵，
    或 project.json 寫的值不等於規則引擎預設（新專案樣板會把規則預設寫進 project.json，那不算使用者的選擇）。
    mine＝視為使用者設過的鍵；None＝logic.json＋習慣檔（logic_apply 只給習慣檔：算的是「沒有覆蓋時的原值」）。"""
    if mine is None: mine = set(load_logic(proj).get('params', {})) | set(load_habits(habits_mode(spec)))
    out = {}
    for k, v in CONTENT_SWITCH.items():
        path = 'podcast.switch.' + k
        if path not in mine and get_path(spec, path) in (None, _RULES_SWITCH[k]): out[k] = v
    return out


def exp_tw_hint():
    """實驗功能「台語句子提示」（twimpl，2026-12-07；core/tw_hint.py）：環境變數 EDITDESK_TW_HINT（1／0）有設就照它，否則 App 設定檔 exp_tw_hint 為 True 才算開。desktop/expflags.js twHint 同一套。"""
    e = str(os.environ.get('EDITDESK_TW_HINT') or '')
    if e in ('1', '0'): return e == '1'
    return app_settings().get('exp_tw_hint') is True


def exp_asr_fast():
    """實驗功能「快速辨識」（asrfast，2026-12-07；core/asr_qwen.py FAST_REPO）：環境變數 EDITDESK_ASR_FAST（1／0）有設就照它，否則 App 設定檔 exp_asr_fast 為 True 才算開。desktop/expflags.js asrFast 同一套。"""
    e = str(os.environ.get('EDITDESK_ASR_FAST') or '')
    if e in ('1', '0'): return e == '1'
    return app_settings().get('exp_asr_fast') is True


# ---------- proj89 #7：短片（reel）專案資料夾分類 ----------
# 舊結構：<專案>/reel/<檔>；新結構（新專案）：專案檔／錄音／生成／暫存 四個資料夾（名稱＝字串表，main.js REEL_DIRS 同一份）。
REEL_DIRS = {'cfg': '專案檔', 'rec': '錄音', 'gen': '生成', 'gen_cards': '字卡', 'tmp': '暫存'}
REEL_CFG_FILES = ('story.json', 'settings.json', 'cards.json', 'music.json', 'voice.json', 'layers.json')   # 設定類（layers.json：A5 疊加影像軌）（使用者的剪輯內容）
REEL_CARDS_DIR = '_cards'                                                                    # 舊 reel/_cards（字卡 v2 PNG）


def reel_new(proj, *rel):
    """<專案>/reel/<rel…> 在新結構的位置：設定檔→專案檔/、voice/→錄音/、_cards/→生成/字卡/、其餘（快取、縮圖、代理、波形、人臉…可重建的）→暫存/。"""
    parts = [x for r in rel for x in str(r).replace('\\', '/').split('/') if x]
    if not parts: return os.path.join(proj, REEL_DIRS['tmp'])
    h, rest = parts[0], parts[1:]
    if h in REEL_CFG_FILES: return os.path.join(proj, REEL_DIRS['cfg'], h, *rest)
    if h == 'voice': return os.path.join(proj, REEL_DIRS['rec'], *rest)
    if h == REEL_CARDS_DIR: return os.path.join(proj, REEL_DIRS['gen'], REEL_DIRS['gen_cards'], *rest)
    return os.path.join(proj, REEL_DIRS['tmp'], h, *rest)


def rpath(proj, *rel):
    """讀寫短片專案檔的路徑（新舊兩套都認）：新位置有＝新；否則舊位置 <專案>/reel/… 有＝舊（舊專案照舊讀寫、不自動搬）；都沒有＝新位置（新檔一律寫新結構）。
    目錄也一樣（整個 暫存/peaks 或舊 reel/peaks）。"""
    new = reel_new(proj, *rel)
    if os.path.exists(new): return new
    old = os.path.join(proj, 'reel', *[x for r in rel for x in str(r).replace('\\', '/').split('/') if x])
    return old if os.path.exists(old) else new


def rglob_json(proj):
    """設定類 *.json（舊 reel/*.json ＋ 新 專案檔/*.json）的清單，新的在前。"""
    import glob as _g
    return sorted(_g.glob(os.path.join(proj, REEL_DIRS['cfg'], '*.json'))) + sorted(_g.glob(os.path.join(proj, 'reel', '*.json')))


# ---------- 專案＋子專案（F1，2026-12-04 作者；knowledge/設計_專案與子專案_2026-12-04.md）----------
# 子專案＝<母專案>/子專案/<名>/，本身是一個完整的影片剪輯專案；project.json 多一段 parent，母專案第一次建子專案時多一段 family。
# 共用、留在母專案：原始素材（本來就是路徑）、逐字稿與講話者分軌／主混音對齊檔（talk/）、代理檔（proxy/）→ 用 shared_path() 找；
# 素材對應、講話者、機位、對時偏移、專有名詞表在 project.json → 建立時抄進子專案，開啟時比對 shared_sig、母專案改過就重抄（family_sync）。
# 沒有 parent 的專案：parent_root() 回自己，行為跟以前一樣。內部名稱用 family／parent（sub 是字幕專案）。desktop/main.js familyRoot() 同一套。
FAMILY_DIR = '子專案'
FAMILY_SHARED = ('media', 'media_map', 'podcast', 'language', 'captions.glossary')   # 以母專案為準、子專案唯讀
FAMILY_OWN_LISTS = ('extra', 'exclude')                                            # media 底下子專案自己加的項目：重抄時保留
FAMILY_TX = {'locked': '這是子專案：素材對應、講話者、機位、對時跟著母專案，請到母專案修改。', 'main_cut': '正片', 'reel': 'Reel'}


class FamilyError(Exception): pass


def _pj(proj):
    try:
        j = load_json(os.path.join(proj, 'project.json'))
        return j if isinstance(j, dict) else {}
    except Exception: return {}


def is_member(proj):
    """project.json 有沒有 parent 段（找不找得到母專案是另一回事）。"""
    return isinstance(_pj(proj).get('parent'), dict)


def parent_root(proj):
    """子專案 → 母專案資料夾；其他（含找不到母專案、子資料夾被單獨複製到別處）→ 原樣回傳。"""
    if not proj: return proj
    par = _pj(proj).get('parent')
    if not isinstance(par, dict) or not isinstance(par.get('root'), str): return proj
    me = os.path.abspath(proj); r = os.path.normpath(os.path.join(me, par['root']))
    if os.path.basename(os.path.dirname(me)) != FAMILY_DIR or os.path.dirname(os.path.dirname(me)) != r: return proj   # 只認 <母>/子專案/<名>/：搬到別人底下不會認錯母專案
    return r if os.path.isfile(os.path.join(r, 'project.json')) else proj


def shared_path(proj, *rel):
    """全家共用的檔（talk/…、proxy/…）：子專案到母專案找。"""
    return os.path.join(parent_root(proj), *rel)


def family_locked(proj):
    """共用段唯讀：找得到母專案的子專案回提示字串，其他回 ''。"""
    return msg('cm.086') if proj and parent_root(proj) != proj else ''


def export_base(proj):
    """輸出檔名的主幹：資料夾名第一個底線後那段；子專案＝母專案那段＋_＋子專案資料夾名（不然看不出是哪一集）。"""
    short = lambda d: os.path.basename(os.path.normpath(d)).split('_', 1)[-1] or 'output'
    r = parent_root(proj)
    return short(proj) if r == proj else '%s_%s' % (short(r), os.path.basename(os.path.normpath(proj)))


def family_shared(root):
    """母專案的共用段（project.json，加上 logic.json 對這幾項的覆蓋）→ {點路徑: 值}，母專案沒有的不列。"""
    pj = _pj(root)
    try: params = load_logic(root).get('params', {})
    except Exception: params = {}
    for k, v in params.items():
        if any(k == s or k.startswith(s + '.') for s in FAMILY_SHARED): set_path(pj, k, v)
    return {k: get_path(pj, k) for k in FAMILY_SHARED if get_path(pj, k) is not None}


def _obj_sig(obj):
    import hashlib
    return hashlib.sha1(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()


def _file_sha(path):
    import hashlib
    try:
        with open(path, 'rb') as f: return hashlib.sha1(f.read()).hexdigest()
    except OSError: return ''


def _apply_shared(child, shared):
    """把共用段寫進子專案的 project.json dict（就地）。media.extra／exclude 保留子專案自己加的。"""
    import copy
    par = child['parent']; cm = child.get('media') or {}
    for key in FAMILY_SHARED:
        v = copy.deepcopy(shared.get(key))
        if key == 'media':
            v = v or {}
            if not v.get('dir') and cm.get('dir') and not par.get('dir_shared'): v['dir'] = cm['dir']   # 母專案沒有素材資料夾、子專案自己加的
            par['dir_shared'] = bool((shared.get('media') or {}).get('dir'))
            for k in FAMILY_OWN_LISTS:
                own = [x for x in cm.get(k) or [] if x not in (par.get(k + '_shared') or [])]
                par[k + '_shared'] = list(v.get(k) or [])
                merged = par[k + '_shared'] + [x for x in own if x not in par[k + '_shared']]
                if merged: v[k] = merged
        if v is not None: set_path(child, key, v)
        elif '.' not in key: child.pop(key, None)
        else:
            head, tail = key.split('.', 1)
            if isinstance(child.get(head), dict): child[head].pop(tail, None)


def family_sync(proj):
    """開子專案時：母專案的共用段改過 → 備份後重抄。回 {member, found, changed}；不是子專案什麼都不寫。"""
    if not is_member(proj): return {'member': False, 'found': False, 'changed': False}
    root = parent_root(proj)
    if root == proj: return {'member': True, 'found': False, 'changed': False}
    shared = family_shared(root); sig = _obj_sig(shared); child = _pj(proj)
    if child['parent'].get('shared_sig') == sig: return {'member': True, 'found': True, 'changed': False}
    import shutil
    pf = os.path.join(proj, 'project.json'); shutil.copy2(pf, os.path.join(proj, 'project.before_family_sync.json'))
    _apply_shared(child, shared); child['parent']['shared_sig'] = sig
    save_json(pf, child, ensure_ascii=False, indent=1)
    return {'member': True, 'found': True, 'changed': True}


def _members(root):
    d = os.path.join(root, FAMILY_DIR)
    try: names = sorted(os.listdir(d))
    except OSError: return []
    return [(n, os.path.join(d, n)) for n in names if os.path.isfile(os.path.join(d, n, 'project.json')) and parent_root(os.path.join(d, n)) == root]


def _source_timeline(root, source):
    """子專案的來源時間軸檔：'talk'＝母專案訪談剪輯清單；其他＝同一家族另一個子專案的 story.json。"""
    if source == 'talk': return edit_paths(root)['final']
    return rpath(os.path.join(root, FAMILY_DIR, source), 'story.json')


def family_list(proj):
    """任一成員 → {root, name, last, members:[…]}。成員清單不存檔，每次掃 子專案/*/project.json。changed＝來源在建立後又改過（讀不到來源＝None）。"""
    import datetime as _dt
    root = parent_root(os.path.abspath(proj)); out = []
    for folder, p in _members(root):
        pj = _pj(p); par = pj.get('parent') or {}; src = str(par.get('from') or 'talk'); now = _file_sha(_source_timeline(root, src))
        try: o = load_spec(p).get('output') or {}
        except Exception: o = pj.get('output') or {}
        mt = max([os.path.getmtime(f) for f in (os.path.join(p, 'project.json'), os.path.join(p, 'logic.json'), rpath(p, 'story.json')) if os.path.exists(f)] or [0])
        out.append({'folder': folder, 'path': p, 'name': str(pj.get('name') or folder), 'from': src, 'made': par.get('made') or '',
                    'width': o.get('width'), 'height': o.get('height'), 'fps_num': o.get('fps_num'), 'fps_den': o.get('fps_den', 1),
                    'updated': _dt.datetime.fromtimestamp(mt).isoformat(timespec='seconds'), 'changed': (now != par.get('src_sig')) if now else None,
                    'main': src == 'talk' and not par.get('range') and (o.get('width') or 0) > (o.get('height') or 0)})
    return {'root': root, 'name': str(_pj(root).get('name') or os.path.basename(root)), 'last': (_pj(root).get('family') or {}).get('last') or '', 'members': out}


# ---------- F3 金句 Reel：訪談逐字稿挑句子 → 直式子專案（全部在錄音機時間上算）----------
PICK_PAD = (0.12, 0.2)      # 挑的字前後多留的秒數（不吃進沒挑的字）
PICK_GAP = 1.0              # 挑的字之間空這麼多秒以內、中間沒有沒挑的字＝同一段
PICK_SLIVER = 0.4           # 段落邊緣比這短的鏡頭併進相鄰鏡頭（不閃一下）


def _talk_words(root, spec):
    """母專案逐字稿的詞 [(起, 迄, 字, 講者)]（錄音機秒）：各講者分軌；一個都沒有才用 transcript_mix。"""
    def read(who):
        try: segs = load_json(os.path.join(root, 'talk', 'transcript_%s.json' % who))
        except Exception: return []
        return [(float(w[0]), float(w[1]), str(w[2]), who) for s in segs or [] for w in s.get('w') or []]
    out = [w for s in get_path(spec, 'podcast.speakers') or [] if s.get('name') for w in read(s['name'])]
    return sorted(out or read('mix'))


def _cue_rows(root):
    """母專案字幕（captions_cues.json，改過的字以它為準）→ [(講者, [(起, 迄, 顯示字)])]；沒有字幕＝[]。"""
    try: cues = load_json(os.path.join(root, 'captions', 'captions_cues.json'))
    except Exception: return []
    rows = []
    for c in cues or []:
        wk = c.get('wk') if isinstance(c, dict) else None
        if not wk: continue
        text = ''.join(c.get('lines') or [])
        if text and ''.join(str(t[2]) for t in wk) != text: wk = [[wk[0][0], wk[-1][1], text]]   # SRT 被外部改過、對不回詞：整條當一個詞
        rows.append((str((c.get('who') or ['mix'])[0]), [(float(a), float(b), str(t)) for a, b, t in wk]))
    return rows


def _covered(picks, who, a, b):
    m = (a + b) / 2
    return any(w == who and x - 0.002 <= m <= y + 0.002 for x, y, w in picks)


def pick_spans(picks, words):
    """挑的字 [[起, 迄, 講者]] → 要剪出來的範圍 [{lo, hi}]（錄音機秒，照時間順序、不重疊）。"""
    P = sorted((float(a), float(b), str(w or 'mix')) for a, b, w in picks if float(b) > float(a))
    rest = [w for w in words if not _covered(P, w[3], w[0], w[1])]
    runs = []
    for a, b, who in P:
        r = runs[-1] if runs else None
        if r and a - r['b'] <= PICK_GAP and not any(w[3] in r['who'] | {who} and r['b'] < (w[0] + w[1]) / 2 < a for w in rest):
            r['b'] = max(r['b'], b); r['who'].add(who)
        else: runs.append({'a': a, 'b': b, 'who': {who}})
    out = []
    for r in runs:
        lo, hi = r['a'] - PICK_PAD[0], r['b'] + PICK_PAD[1]
        for w0, w1, _, who in rest:
            if who not in r['who']: continue
            if (w0 + w1) / 2 < r['a']: lo = max(lo, min(w1, r['a']))
            elif (w0 + w1) / 2 > r['b']: hi = min(hi, max(w0, r['b']))
        if out and lo <= out[-1]['hi']: out[-1]['hi'] = max(out[-1]['hi'], hi)
        else: out.append({'lo': max(0.0, lo), 'hi': hi})
    return out


def pick_pieces(spans, segs, fps):
    """segs＝來源時間軸 [{r0, r1, in0, item}]（錄音機秒 r0～r1 ↔ 素材秒 in0 起）→ 每個範圍裡的片段 [{x, y, seg, span}]。
    切點收在子專案的影格格線上（從每段連續聲音的開頭算）：每段長度是整數格，聲音接起來跟訪談一樣連續。"""
    out = []
    for n, sp in enumerate(spans):
        L = []
        for k, s in enumerate(segs):
            x, y = max(sp['lo'], s['r0']), min(sp['hi'], s['r1'])
            if y - x > 0.02: L.append((x, k, y, s))
        P, end = [], -1e18
        for x, _, y, s in sorted(L, key=lambda t: t[:2]):                       # 同一段錄音在來源裡出現兩次（片頭預告）只取一次
            x = max(x, end)
            if y - x > 0.02: P.append({'x': x, 'y': y, 'seg': s, 'span': n}); end = y
        i = 0
        while i < len(P) and len(P) > 1:
            p = P[i]
            if p['y'] - p['x'] >= PICK_SLIVER: i += 1; continue
            if i + 1 < len(P) and abs(P[i + 1]['x'] - p['y']) < 0.002 and P[i + 1]['seg']['in0'] + p['x'] - P[i + 1]['seg']['r0'] >= 0:
                P[i + 1]['x'] = p['x']; del P[i]
            elif i and abs(P[i - 1]['y'] - p['x']) < 0.002: P[i - 1]['y'] = p['y']; del P[i]
            else: i += 1
        out += P
    q, run0, raw_end, end = [], 0.0, None, 0.0
    for p in out:
        if float(p['seg']['item'].get('speed') or 1) != 1: raw_end = None; q.append(p); continue
        if raw_end is not None and abs(p['x'] - raw_end) < 0.002: x = end
        else: run0 = x = p['x']
        raw_end = p['y']; end = run0 + round((p['y'] - run0) * fps) / fps
        if end - x < 0.5 / fps: end = x; continue
        q.append(dict(p, x=x, y=end))
    return q


def _pick_captions(pieces, story, picks, rows, words, lang):
    """每個片段的短片字幕（captions_auto，素材秒；格式與斷句＝core/reel_asr.split_captions）。
    字：母專案字幕（沒有字幕或那段沒字幕才用逐字稿），只放挑到的字；來源子專案片段本來就有 captions_auto＝照抄（正片修過的字）。"""
    import reel_asr
    lines = [[t for t in toks if _covered(picks, who, t[0], t[1])] for who, toks in rows]
    lines = [(t, True) for t in lines if t]                                      # (字, 母字幕＝詞本身接起來就是整行，不再補空格)
    have = [t for who, toks in rows for t in toks if _covered(picks, who, t[0], t[1])]
    by_who = {}
    for a, b, t, who in words:                                                  # 字幕沒涵蓋到的挑選字：照逐字稿補
        if _covered(picks, who, a, b) and not any(x - 0.002 <= (a + b) / 2 <= y + 0.002 for x, y, _ in have): by_who.setdefault(who, []).append((a, b, t))
    if not rows: lines = [(t, False) for t in by_who.values()]
    else:
        done = {p['span'] for p in pieces if any(p['x'] <= (a + b) / 2 <= p['y'] for L, _ in lines for a, b, _w in L)}
        for L in by_who.values():
            extra = [t for t in L if any(p['span'] not in done and p['x'] <= (t[0] + t[1]) / 2 <= p['y'] for p in pieces)]
            if extra: lines.append((extra, False))
    groups = [[] for _ in pieces]                                               # 每個片段裡的各行字
    for L, glued in lines:
        parts = {}
        for t in L:
            m = (t[0] + t[1]) / 2
            i = next((i for i, p in enumerate(pieces) if p['x'] - 1e-6 <= m <= p['y'] + 1e-6), None)
            if i is not None: parts.setdefault(i, []).append(t)
        for i in sorted(parts):                                                 # 鏡頭切點只切出一個字＝併到同一行的隔壁鏡頭
            if len(''.join(t[2] for t in parts[i]).strip()) >= 2: continue
            for j in (i - 1, i + 1):
                if j in parts and pieces[j]['span'] == pieces[i]['span']:
                    parts[j] = sorted(parts[j] + parts.pop(i)); break
        for i, t in parts.items(): groups[i].append((t, glued))
    for p, s, G in zip(pieces, story, groups):
        a, b = s['in_s'], s['out_s']
        old = p['seg']['item'].get('captions_auto')
        if old:
            caps = []
            for c in old:
                t0, t1 = float(c['t0']), float(c['t1'])
                if c.get('card') or min(t1, b) - max(t0, a) < 0.5 * (t1 - t0): continue
                caps.append(dict({'t0': round(max(a, t0), 3), 't1': round(min(b, t1), 3), 'text': c['text']}, **({'hide': True} if c.get('hide') else {})))
        else:
            caps = []
            for L, glued in G:
                toks = []
                for r0, r1, w in sorted(L):
                    if toks and not glued and not w[:1].isspace() and word_space(toks[-1][2], w): w = ' ' + w
                    t0 = a + (r0 - p['x']); toks.append((max(a, t0), min(b, t0 + (r1 - r0)), w))
                caps += reel_asr.split_captions(toks, a, b, lang)
            caps.sort(key=lambda c: c['t0'])
            for c, nxt in zip(caps, caps[1:]):                                  # 兩個人同時講：一次一句
                if c['t1'] > nxt['t0']: c['t1'] = nxt['t0']
            caps = [c for c in caps if c['t1'] - c['t0'] >= 0.1]
        if caps: s['captions_auto'] = caps


def _rec_segs(root, spec, source, story, doc, media, tfps):
    """來源時間軸（訪談剪輯清單轉出來的故事，或子專案故事）每一段對到的錄音機時間 → [{k＝第幾段, r0, r1（錄音機秒）, in0（素材秒）, item}]。
    片頭、廣告、旁白畫面等對不到主混音的段沒有錄音機時間，不在裡面。"""
    import reel_audio
    mm = reel_audio.main_mix(spec, root); by_id = {m['id']: m for m in media}
    segs = []
    for k, c in enumerate(story):
        raw = None
        if source == 'talk':                                                    # 剪輯清單自己有錄音機秒（src_s）與沒捨入的素材秒
            r = doc['clips'][int(c['id'][1:]) - 1]
            if r.get('src_s') is not None: raw = (float(r['src_s']), float(r['in_s']), float(r['out_s']) - float(r['in_s']) if r.get('out_s') is not None else float(r.get('frames') or 0) / tfps * c['speed'])
        if raw is None:
            m = by_id.get(c.get('media')); off = reel_audio.main_offset(mm, m['abs'], c['in_s']) if mm and m and m['kind'] == 'video' else None
            if off is None: continue                                            # 片頭、廣告等沒有錄音機時間
            raw = (c['in_s'] - off - (mm.get('main_offset_s') or 0.0), c['in_s'], c['out_s'] - c['in_s'])   # H2：in_s − off 是主混音秒；錄音機秒還要扣主混音自己的偏移（main_offset_s≠0 時以前差那麼多秒）
        segs.append({'k': k, 'r0': raw[0], 'r1': raw[0] + raw[2], 'in0': raw[1], 'item': c})
    return segs


REEL_TARGET_S = 45.0
REEL_NAME_CARD_S = 2.0                                                          # 作者的短影音習慣（2026-12-04）：新人物第一次出場加名字字卡，停 2 秒


def pick_habits(pieces, out, picks, nfps):
    """挑句 Reel 套作者的習慣（只算、不寫檔）→ {cards, hook_end_s}。
    cards＝每位講話者第一次出場的名字字卡（用講話者名；'mix'＝不知道是誰，不加；字卡樣式＝一般 v1 字卡預設，只縮小字級、淡入淡出）。
    hook_end_s＝鉤子（第一個挑句範圍）結束的時間軸秒，之後加配樂時預設從這裡進（reel_edit.op_music_add）。不加大標題。"""
    t, starts = 0.0, []
    for s in out:
        starts.append(t); t += (float(s['out_s']) - float(s['in_s'])) / float(s.get('speed') or 1)
    snap = lambda v: round(round(v * nfps) / nfps, 3)
    seen, cards = set(), []
    for p, t0 in zip(pieces, starts):
        who = {}
        for a, b, w in picks:
            m = (float(a) + float(b)) / 2
            if p['x'] - 1e-6 <= m <= p['y'] + 1e-6: who[w] = who.get(w, 0.0) + float(b) - float(a)
        w = max(who, key=who.get) if who else 'mix'
        if w == 'mix' or w in seen: continue
        seen.add(w)
        cards.append({'id': 'k%d' % (len(cards) + 1), 'start_s': snap(t0), 'dur': REEL_NAME_CARD_S, 'text': str(w), 'style': {'size': 72}, 'fx': {'in': 'fade', 'out': 'fade'}})
    first = pieces[0]['span'] if pieces else None
    hook = sum(((float(s['out_s']) - float(s['in_s'])) / float(s.get('speed') or 1) for s, p in zip(out, pieces) if p['span'] == first), 0.0)
    return {'cards': cards, 'hook_end_s': snap(hook)}


def pick_story(root, spec, source, story, doc, media, picks, tfps, nfps, habits=None):
    """來源時間軸（訪談剪輯清單或子專案故事）＋挑的字 → (子專案故事, 範圍, 沒剪到任何畫面的範圍數)。habits＝給 dict 就把 pick_habits 的結果放進去。"""
    import copy, reel_data
    picks = [(float(a), float(b), str(w or 'mix')) for a, b, w in picks]
    words = _talk_words(root, _pj(root))
    spans = pick_spans(picks, words)
    if not spans: raise FamilyError(msg('cm.001'))
    segs = _rec_segs(root, spec, source, story, doc, media, tfps)
    if not segs: raise FamilyError(msg('cm.002'))
    pieces = pick_pieces(spans, segs, nfps)
    if not pieces: raise FamilyError(msg('cm.003'))
    out = []
    for i, p in enumerate(pieces, 1):
        s = copy.deepcopy(p['seg']['item'])
        for k in ('curve', 'kf', 'trans_in', 'fade_in', 'fade_out', 'fade_in_curve', 'fade_out_curve', 'captions_auto', 'src_id'): s.pop(k, None)
        a = p['seg']['in0'] + (p['x'] - p['seg']['r0'])
        s.update(id='s%d' % i, in_s=round(a, 4), out_s=round(a + (p['y'] - p['x']), 4), caption='', crop=reel_data.default_crop())
        out.append(s)
    _pick_captions(pieces, out, picks, _cue_rows(root), words, str(spec.get('language') or 'zh')[:2])
    if habits is not None: habits.update(pick_habits(pieces, out, picks, nfps))
    return out, [[round(s['lo'], 3), round(s['hi'], 3)] for s in spans], len(spans) - len({p['span'] for p in pieces})


# ---------- H3：訪談字幕 → 影片剪輯（正片）字幕 ----------
# 訪談字幕＝captions/captions_cues.json（一條一句，錄音機秒，wk＝每個詞的時間與顯示字；字以 captions.srt 為準）。
# 影片剪輯字幕＝每個片段自己的 captions_auto（素材秒）。一句跨過接點（換機位、剪掉贅字的跳接）＝接點兩邊的片段各放一份整句、時間各自收在片段內，
#   畫面上是同一句連續顯示、不重複（跟時間軸「切段」把一句分到兩邊的做法相同：desktop/reel/timeline.js split）。
# 被剪掉的字（詞中點不在任何片段裡，同 caption_build.mask）不放；一句剩下的字不在相鄰片段＝各自成句。
CAP_SLIVER = 0.2                                        # 句頭／句尾伸進隔壁片段不到這麼久＝不留那一小塊（列表裡不出現 2 格長的碎句）
CAP_FWD = 0.005                                         # 相鄰片段的錄音機時間允許倒退這麼多仍算往前接


def _talk_cues(root):
    """母專案字幕輸出條 → [{r0, r1, who, text, wk:[(起, 迄, 字)], tm}]（錄音機秒，照起點排）；沒有字幕＝[]。
    字以 captions.srt 為準（條數、編號對得上才用，同 caption_style.sync_srt；這裡只讀不寫）；字對不回詞＝整條當一個詞。"""
    import caption_style
    try: cues = load_json(os.path.join(root, 'captions', 'captions_cues.json'))
    except Exception: return []
    cues = [c for c in cues or [] if isinstance(c, dict)]
    S = caption_style.read_srt(os.path.join(root, 'captions', 'captions.srt'))
    if not (S is not None and len(S) == len(cues) and all(x['i'] == c.get('i') for x, c in zip(S, cues))): S = None
    out = []
    for n, c in enumerate(cues):
        try: wk = [(float(a), float(b), str(t)) for a, b, t in c.get('wk') or []]
        except Exception: wk = []
        if not wk: continue
        lines = [str(l).strip() for l in ((S[n]['lines'] if S else None) or c.get('lines') or []) if str(l).strip()]
        if not lines: continue
        text = lines[0]
        for l in lines[1:]: text += (' ' if word_space(text, l) else '') + l
        if ''.join(t for _, _, t in wk).strip() != ''.join(lines): wk = [(wk[0][0], wk[-1][1], text)]
        try: r0, r1 = float(c.get('r0', wk[0][0])), float(c.get('r1', wk[-1][1]))
        except Exception: r0, r1 = wk[0][0], wk[-1][1]
        out.append({'r0': r0, 'r1': max(r1, r0 + 0.02), 'who': str((c.get('who') or ['mix'])[0]), 'text': text, 'wk': wk, 'tm': bool(c.get('tm'))})
    return sorted(out, key=lambda c: (c['r0'], c['r1']))


def talk_captions(story, segs, cues, mu=None):
    """訪談字幕 → 影片剪輯每個片段的字幕。story＝影片剪輯故事；segs＝_rec_segs（哪幾段有錄音機時間）；cues＝_talk_cues；
    mu＝一行放得下的字寬（給了：跨片段的句子太長就先照時間切成連續幾句，免得兩邊的片段各自再切一次）。
    回 ({片段 id: [{t0, t1, text}]（素材秒）}, {cues, carried, cut＝整句剪掉, part＝剪掉一部分, cont＝跨片段的句數, lines, clips})。"""
    import caption_style
    sp = [min(4.0, max(0.25, float(c.get('speed') or 1))) for c in story]
    P = [0.0]
    for c, v in zip(story, sp): P.append(P[-1] + max(0.0, float(c['out_s']) - float(c['in_s'])) / v)
    by_k = {s['k']: s for s in segs}
    tau = lambda k, r: P[k] + (min(max(r, by_k[k]['r0']), by_k[k]['r1']) - by_k[k]['r0']) / sp[k]       # 錄音機秒 → 成片秒（夾在片段 k 內）
    stat = {'cues': len(cues), 'carried': 0, 'cut': 0, 'part': 0, 'cont': 0, 'lines': 0, 'clips': 0}
    ents = []
    for c in cues:
        wk = c['wk']; i0, i1 = min(c['r0'], wk[0][0]), max(c['r1'], wk[-1][1])
        ks = sorted(s['k'] for s in segs if s['r0'] < i1 and s['r1'] > i0)
        chains = []
        for k in ks:                                                            # 成片上相鄰、錄音往前走的片段＝同一串（換機位、跳接都算）
            if chains and k == chains[-1][-1] + 1 and by_k[k]['r0'] >= by_k[k - 1]['r1'] - CAP_FWD: chains[-1].append(k)
            else: chains.append([k])
        kept = 0; made = 0
        for ch in chains:
            hit = lambda t: any(by_k[k]['r0'] - 1e-6 <= (t[0] + t[1]) / 2 < by_k[k]['r1'] + 1e-6 for k in ch)
            toks = [t for t in wk if hit(t)]
            if not toks: continue
            kept = max(kept, len(toks))
            text = c['text'] if len(toks) == len(wk) else ''.join(t[2] for t in toks).strip()
            if not text: continue
            d0 = c['r0'] if toks[0] is wk[0] else toks[0][0]                    # 句頭的字被剪掉＝從剩下的第一個字開始；句尾同理
            d1 = c['r1'] if toks[-1] is wk[-1] else toks[-1][1]
            on = [k for k in ch if by_k[k]['r1'] > d0 and by_k[k]['r0'] < d1] or [k for k in ch if by_k[k]['r0'] - 1e-6 <= (toks[0][0] + toks[0][1]) / 2 < by_k[k]['r1'] + 1e-6][:1]
            s, e = tau(on[0], d0), tau(on[-1], d1)
            if e - s < 0.2: e = min(P[on[-1] + 1], s + 0.2)
            if e - s < 0.02: continue
            end = on[-1]
            while end + 1 in by_k and by_k[end + 1]['r0'] >= by_k[end]['r1'] - CAP_FWD: end += 1   # 最短顯示往後延：只在錄音往前接的訪談片段裡（不伸進片頭、廣告、搬到前面來的片段）
            ents.append({'s': s, 'e': e, 'text': text, 'k0': on[0], 'k1': end, 'tm': c['tm']}); made += 1
        stat['carried' if made else 'cut'] += 1
        if made and kept < len(wk): stat['part'] += 1
    ents.sort(key=lambda x: (x['s'], x['e']))
    for a, b in zip(ents, ents[1:]):                                            # 同一刻只顯示一句（同 caption_build.no_overlap）
        if a['e'] > b['s']:
            a['e'] = max(a['s'] + 0.2, b['s'] - 0.02)
            if a['e'] > b['s']: b['s'] = a['e'] + 0.02; b['e'] = max(b['e'], b['s'] + 0.2)
    for i, a in enumerate(ents):                                                # 最短顯示（同 caption_style.hold_min；手動調過時間的不動）
        if a['tm']: continue
        lim = min(a['s'] + caption_style.MIN_SHOW, P[a['k1'] + 1])
        if i + 1 < len(ents): lim = min(lim, ents[i + 1]['s'] - 0.02)
        if lim > a['e'] + 0.001: a['e'] = lim
    out = {}

    def parts(a, b, k0, k1, head=True, tail=True):
        """成片秒 a～b 落在哪幾個片段 → [(片段, 起, 迄)]；整句的頭／尾伸進隔壁片段不到 CAP_SLIVER＝不留那一小塊。"""
        pp = [(k, max(a, P[k]), min(b, P[k + 1])) for k in range(k0, k1 + 1) if min(b, P[k + 1]) - max(a, P[k]) > 1e-6]
        while head and len(pp) > 1 and pp[0][2] - pp[0][1] < CAP_SLIVER and (len(pp) > 2 or pp[0][2] - pp[0][1] <= pp[-1][2] - pp[-1][1]): pp.pop(0)
        while tail and len(pp) > 1 and pp[-1][2] - pp[-1][1] < CAP_SLIVER: pp.pop()
        return pp

    for a in ents:
        pp = parts(a['s'], a['e'], a['k0'], a['k1']); pieces = [(a['text'], pp)]
        if len(pp) > 1:
            stat['cont'] += 1
            if mu and caption_style.units(a['text']) > mu:
                sub = caption_style.split_timed(a['text'], a['s'], a['e'], mu); B = [a['s']] + [u1 for _, _, u1 in sub]
                for i in range(1, len(B) - 1):                                  # 切點離接點很近＝切在接點上（不然接點旁多一小塊、或中間閃一下沒字）
                    j = min((P[k] for k in range(a['k0'] + 1, a['k1'] + 1)), key=lambda x: abs(x - B[i]))
                    if abs(j - B[i]) < CAP_SLIVER and j - B[i - 1] >= CAP_SLIVER and B[i + 1] - j >= CAP_SLIVER: B[i] = j
                pieces = [(t, parts(B[i], B[i + 1], a['k0'], a['k1'], i == 0, i == len(sub) - 1)) for i, (t, _, _) in enumerate(sub)]
        for text, pp in pieces:
            for k, u0, u1 in pp:
                c = story[k]; a0 = float(c['in_s'])
                t0, t1 = round(a0 + (u0 - P[k]) * sp[k], 3), round(a0 + (u1 - P[k]) * sp[k], 3)
                if text and t1 - t0 >= 0.02: out.setdefault(c['id'], []).append({'t0': t0, 't1': t1, 'text': text})
    for L in out.values(): L.sort(key=lambda q: q['t0'])
    stat['lines'] = sum(len(L) for L in out.values()); stat['clips'] = len(out)
    return out, stat


def talk_caption_settings(root, W, H):
    """訪談字幕樣式（captions/style.json）→ 影片剪輯 settings.captions：樣式、字體照帶；字級與位置依輸出規格換算。回 (settings.captions, 提醒代碼 ['cc'＝YouTube CC 改底框, 'size'＝字級收在範圍內])。
    字級：訪談＝樣式字級×talk.scale×倍率×短邊/1080；影片剪輯＝樣式字級×size×（畫面寬/畫布寬），畫布短邊也是 1080 → size＝talk.scale×倍率（超出 0.6～1.6 收在邊界）。
    位置：訪談＝字塊中心佔畫面的比例、整塊夾在 90% 安全框內 → 影片剪輯的自訂位置（畫布 px）；先照一行字的高度套安全框再換算，預設位置兩邊才落在同一處。"""
    import caption_style, reel_data, reel_text
    st = caption_style.load_style(root); T = caption_style.table(); notes = []
    pre, k = st['preset'], T['talk']['scale'] * st['scale']
    if pre not in reel_data.PRESETS:                                            # YouTube CC：影片剪輯沒有這個樣式 → 底框，字級照原本大小
        k *= caption_style.preset(pre)['fs'] / float(caption_style.preset('box')['fs']); pre = 'box'
        notes.append('cc')                                                      # 提醒用代碼，文字在語言檔（reel.cap.ftNoteCc／ftNoteSize）
    size = min(reel_data.SIZE_RANGE[1], max(reel_data.SIZE_RANGE[0], k))
    if abs(size - k) > 0.005: notes.append('size')
    M = caption_style.talk_metrics(st['preset'], W, H, st['scale'])
    w, h = caption_style.cue_box(['國'], M)
    _, y = caption_style.safe_pos(st['pos']['x'] * W, st['pos']['y'] * H, w, h, W, H)
    cw = reel_text.canvas_for(float(W), float(H))[0]; hb = cw * float(H) / W   # 畫布：橫式短邊 1080；直式／方形寬 1080
    style = {'preset': pre, 'pos': 'custom', 'x': round(st['pos']['x'] * cw, 1), 'y': round(y / H * hb, 1), 'size': round(size, 3)}
    if st.get('font'): style['font'] = st['font']
    cap = {'enabled': st['show'] is not False, 'source': 'auto', 'style': reel_data.clean_style(style) or style}
    if st.get('tr') is True: cap['tr'] = True
    return cap, notes


def _cap_units(cap, W, H):
    """這個字幕樣式在 W×H 一行放得下幾個字寬（影片剪輯輸出時實際用的那個數字）；算不出來（沒有字型套件）＝None。"""
    try:
        import reel_text
        keep = (reel_text.BASE_W, reel_text.BASE_H, reel_text.CARD_Y0, dict(reel_text.KF_CARD))
        try:
            reel_text.set_canvas(W, H)
            return reel_text.max_units(reel_text.norm_style(cap.get('style')), reel_text.zone_for({'captions': cap}, W, H))
        finally:
            reel_text.BASE_W, reel_text.BASE_H, reel_text.CARD_Y0 = keep[:3]; reel_text.KF_CARD.update(keep[3])
    except Exception: return None


def family_captions(root, spec, source, story, doc, media, tfps, W, H, cur=None):
    """訪談字幕帶進影片剪輯（H3）→ {captions:{片段 id:[…]}, ids＝有錄音機時間的片段, settings＝settings.captions, stat, notes}；母專案沒有字幕＝None。
    cur＝子專案目前的 settings.captions（從訪談補帶入時給）：使用者已經改過樣式＝樣式不動（style_kept），只把來源切成語音字幕、打開顯示。"""
    import reel_data
    cues = _talk_cues(root)
    if not cues: return None
    cap, notes = talk_caption_settings(root, W, H)
    d = reel_data.SETTINGS_DEFAULT['captions']; keep = False
    if cur is not None:
        cs = reel_data.clean_style(cur.get('style')); keep = bool(cs) and dict(d['style'], **cs) != d['style']
        if keep: cap = dict(cap, style=dict(d['style'], **cs)); notes = []
        cap['enabled'] = True                                                   # 自己按「帶入」＝要看到（同產生語音字幕：做完自動打開）
        if any(str(c.get('caption') or '').strip() for c in story): cap['source'] = 'both'   # 有自己打的字幕：兩種都顯示，不把它藏起來
    segs = _rec_segs(root, spec, source, story, doc, media, tfps)
    caps, stat = talk_captions(story, segs, cues, _cap_units(cap, W, H))
    return {'captions': caps, 'ids': [s['item']['id'] for s in segs], 'settings': cap, 'style_kept': keep, 'stat': stat, 'notes': notes}


def face_center_x(faces):
    """一支素材的臉部取樣 → 主要那個人的中心 x（0～1）；沒有臉＝None。分群與權重同監視器的人臉置中（desktop/reel/monitor.js faceFromList）。"""
    def rank(f):
        x0, y0, x1, y1 = f['box']; d = ((x0 + x1) / 2 - 0.5, (y0 + y1) / 2 - 0.5)
        return (x1 - x0) * (y1 - y0) * (1 - min(0.9, (d[0] ** 2 + d[1] ** 2) ** 0.5)) * (0.5 + 0.5 * float(f.get('score', 1)))
    groups = []
    for f in sorted((f for f in faces or [] if len(f.get('box') or []) == 4), key=rank, reverse=True):
        c = ((f['box'][0] + f['box'][2]) / 2, (f['box'][1] + f['box'][3]) / 2)
        g = next((g for g in groups if (g['pid'] == f.get('pid') if g['pid'] and f.get('pid') else ((g['c'][0] - c[0]) ** 2 + (g['c'][1] - c[1]) ** 2) ** 0.5 < 0.12)), None)
        if not g: g = {'c': c, 'pid': f.get('pid') or '', 'sum': 0.0, 'xs': []}; groups.append(g)
        g['sum'] += rank(f); g['xs'].append((c[0], rank(f)))
    if not groups: return None
    g = max(groups, key=lambda g: g['sum']); w = sum(r for _, r in g['xs']) or 1.0
    return sum(x * r for x, r in g['xs']) / w


def family_face_center(proj, timeout=600):
    """新建的直式子專案：跑一次臉部偵測，把各片段的構圖移到臉上（偵測不了就維持置中）。回置中的片段數。"""
    import subprocess
    sf = rpath(proj, 'story.json'); doc = load_json(sf)
    ids = sorted({c['media'] for c in doc['story']})
    try: subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'face_detect.py'), '--project', proj, '--media', ','.join(ids)], capture_output=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError): return 0
    try: faces = load_json(rpath(proj, 'faces.json'))
    except Exception: return 0
    xs = {i: face_center_x((faces.get(i) or {}).get('faces')) for i in ids}; n = 0
    for c in doc['story']:
        if xs.get(c['media']) is not None: c['crop'] = dict(c['crop'], cx=round(min(1.0, max(0.0, xs[c['media']])), 4)); n += 1
    if n:
        save_json(sf, doc, ensure_ascii=False, indent=1)
        cf = os.path.join(proj, 'cutlist.json'); cut = load_json(cf); by = {c['id']: c['crop'] for c in doc['story']}
        for c in cut['clips']: c['crop'] = by.get(c.get('story_id'), c['crop'])
        save_json(cf, cut, ensure_ascii=False, indent=1)
    return n


def family_main_cut(proj):
    """金句 Reel 預設的來源：最近改過的正片（從訪談整條交出去的橫式子專案）資料夾名；沒有＝'talk'。"""
    L = [m for m in family_list(proj)['members'] if m['main']]
    return max(L, key=lambda m: m['updated'])['folder'] if L else 'talk'


def family_create(proj, name=None, source=None, size=None, fps=None, picks=None, into=None, handoff=False):
    """在 proj 所屬家族建一個子專案。source：'talk'（訪談剪輯結果）或子專案資料夾名；沒給＝proj 是子專案就取自己、否則 'talk'。
    size=(寬, 高)、fps=(num, den) 沒給＝照來源（訪談取 output_talk，沒有就取母專案目前的輸出規格）。回 {project, folder, name, from, clips, skipped, notes}。
    picks=[[起, 迄, 講者]]（F3 金句 Reel，錄音機秒）：只剪這些字、帶短片字幕；格式沒給＝1080×1920、30 fps；來源沒給＝正片（沒有＝訪談）。
    into＝既有子專案資料夾（H2 重交）：時間軸重新從訪談轉，專案檔/ 整個換掉（先由 family_backup 完整備份）；名稱、輸出規格、自己加的素材保留。"""
    import copy, datetime as _dt, shutil
    import reel_data, reel_edit
    proj = os.path.abspath(proj)
    if not os.path.isfile(os.path.join(proj, 'project.json')): raise FamilyError(msg('cm.004') % proj)
    root = parent_root(proj)
    if root == proj and is_member(proj): raise FamilyError(msg('cm.005'))
    rpj = _pj(root)
    if isinstance(rpj.get('sub'), dict): raise FamilyError(msg('cm.006'))
    if '訪談' not in str(rpj.get('mode', '')): raise FamilyError('目前只有訪談專案能建子專案。')
    members = dict(_members(root))
    if picks is not None:
        source = source or family_main_cut(root); size = size or (1080, 1920); fps = fps or (30, 1)
    source = source or (os.path.basename(proj) if root != proj else 'talk')
    if source != 'talk' and source not in members: raise FamilyError(msg('cm.007') % source)
    src_file = _source_timeline(root, source)
    if not os.path.isfile(src_file): raise FamilyError(msg('cm.008') if source == 'talk' else msg('cm.009') % source)
    sspec = load_spec(root if source == 'talk' else members[source])
    sout = dict(sspec.get('output') or {})
    if source == 'talk': sout.update(rpj.get('output_talk') or {})             # 母專案可能正切在短片版面（output 被改成直式）：訪談規格以 output_talk 為準
    if into:
        into = os.path.abspath(into)
        if parent_root(into) != root or into == root: raise FamilyError(msg('cm.010') % into)
        name = name or _pj(into).get('name') or os.path.basename(into)
    label = str(name or '').strip() or FAMILY_TX['main_cut' if source == 'talk' else 'reel']
    base = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', '_', label).strip(' .')[:80] or FAMILY_TX['reel']
    if base.lower() == 'talk': base += '_1'                                    # 'talk'＝來源代號，不能當資料夾名
    folder, k = base, 2
    while os.path.exists(os.path.join(root, FAMILY_DIR, folder)): folder = '%s %d' % (base, k); k += 1
    if folder != base: label = '%s %d' % (label, k - 1)
    out = os.path.join(root, FAMILY_DIR, folder)
    if into: out, folder, label = into, os.path.basename(into), str(name)

    tpl = load_json(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'project_template_reel.json')); tpl.pop('_template', None)
    spec = copy.deepcopy(tpl); spec['name'] = label; spec['updated'] = _dt.date.today().isoformat()
    o = spec['output']
    for key in ('width', 'height', 'fps_num', 'fps_den'):
        if sout.get(key): o[key] = int(sout[key])
    if size: o['width'], o['height'] = int(size[0]), int(size[1])
    if fps: o['fps_num'], o['fps_den'] = int(fps[0]), int(fps[1])
    if min(o['width'], o['height']) < 16 or o['fps_num'] <= 0 or o.get('fps_den', 1) <= 0: raise FamilyError(msg('cm.011') % (o['width'], o['height'], o['fps_num'], o.get('fps_den', 1)))
    o['target_enabled'] = False                                                # 子專案的長度跟著來源，不套短片 20 秒目標
    shared = family_shared(root)
    spec['media'] = {}
    spec['parent'] = {'v': 1, 'root': '../..', 'from': source, 'made': _dt.datetime.now().isoformat(timespec='seconds'),
                      'src_sig': _file_sha(src_file), 'shared_sig': _obj_sig(shared)}
    if handoff: spec['parent']['handoff'] = 1                                  # H2：訪談〔交給影片剪輯〕交出去的（重交、提醒只認這些；手動新增的橫式子專案不算）
    if into:                                                                   # 重交：沿用這個子專案自己的設定（輸出規格、名稱、自己加的素材），只換來源簽章與時間軸
        old = _pj(into); par = dict(old.get('parent') or {}); par.pop('range', None)
        par.update(v=1, root='../..', made=spec['parent']['made'], src_sig=spec['parent']['src_sig'], shared_sig=spec['parent']['shared_sig'])
        par['from'] = source; spec = copy.deepcopy(old); spec['parent'] = par; o = spec.setdefault('output', {})
    _apply_shared(spec, shared)

    def add_extra(f):
        if f not in (spec['media'].get('extra') or []): spec['media'].setdefault('extra', []).append(f)

    def media_rows():
        return [{'id': reel_data.media_id(rel), 'rel': rel, 'abs': ab, 'kind': kind} for rel, ab, kind in reel_data.list_files(spec)[0]]

    cfg = {}
    if source != 'talk':                                                       # 從子專案建：外加素材、聲音調整抄一份
        for f in (sspec.get('media') or {}).get('extra') or []: add_extra(f)
        try: sset = load_json(rpath(members[source], 'settings.json'))
        except Exception: sset = {}
        cfg = {k: sset[k] for k in ('audio', 'tracks') if k in sset}
    doc = load_json(src_file)
    if source == 'talk':
        clips = doc.get('clips') or []; media = media_rows()
        known = {m['rel'] for m in media} | {os.path.basename(m['rel']) for m in media}
        for c in clips:                                                        # 剪輯清單用到、素材庫沒列的檔（資料夾外的絕對路徑等）→ 記到子專案自己的 media.extra
            s = str(c.get('source') or '').replace('\\', '/')
            if not s or s in known or os.path.basename(s) in known: continue
            f = os.path.join(media_dir(spec), s).replace('\\', '/'); known.add(s)
            if os.path.isfile(f): add_extra(f)
        media = media_rows(); total = len(clips)
        story = reel_data.story_from_cutlist(doc, media, (sout.get('fps_num') or 30) / (sout.get('fps_den') or 1), dp=6)
    else:
        raw = doc.get('story', []) if isinstance(doc, dict) else doc
        media = media_rows(); ids = {m['id'] for m in media}; by_rel = {m['rel']: m['id'] for m in media}
        total = len(raw); story = []
        for c in copy.deepcopy(raw):
            if c.get('media') not in ids: c['media'] = by_rel.get(c.get('source'))
            if c['media']: story.append(c)
        so = sspec.get('output') or {}; w0, h0 = so.get('width') or 1, so.get('height') or 1
        if abs(w0 * o['height'] - o['width'] * h0) > 0.01 * o['width'] * h0:   # 畫面比例變了：構圖重設置中
            for c in story: c['crop'] = reel_data.default_crop()
    by_id = {m['id']: m for m in media}
    for c in story: c['source'] = by_id[c['media']]['rel']
    if not story: raise FamilyError(msg('cm.012'))
    skipped = total - len(story)
    notes = [msg('cm.013') % skipped] if skipped else []
    nfps = o['fps_num'] / o.get('fps_den', 1)
    if picks is not None:
        habits = {}
        story, spec['parent']['range'], skipped = pick_story(root, spec, source, story, doc, media, picks, (sout.get('fps_num') or 30) / (sout.get('fps_den') or 1), nfps, habits)
        spec['parent']['hook_end_s'] = habits['hook_end_s']
        o['target_seconds'], o['target_enabled'] = REEL_TARGET_S, True                 # 目標 45 秒（作者發出去的版本都在 45 秒左右；時間軸會顯示）
        notes = [msg('cm.014') % skipped] if skipped else []
        cfg['captions'] = {'enabled': True, 'source': 'auto', 'style': dict(reel_data.SETTINGS_DEFAULT['captions']['style'])}
    caps = None
    if handoff and source == 'talk' and picks is None:                         # H3：訪談字幕一起帶（樣式照訪談、依輸出規格換算）；重交時跟著時間軸一起重轉
        caps = family_captions(root, spec, source, story, doc, media, (sout.get('fps_num') or 30) / (sout.get('fps_den') or 1), o['width'], o['height'])
        if caps:
            for c in story:
                if caps['captions'].get(c['id']): c['captions_auto'] = caps['captions'][c['id']]
            cfg['captions'] = caps['settings']; caps['stat']['notes'] = caps['notes']
    redo_keep = {}
    if into:                                                                   # N2 重交：設定類保留（分軌開關與音量、聲音設定、輸出範圍、開頭留空），內容類（字卡、音樂、旁白、疊加、換過的機位、中間間隙）照舊清掉
        try: ost = load_json(rpath(into, 'settings.json')) or {}
        except Exception: ost = {}
        redo_keep = {k: ost[k] for k in REDO_KEEP_KEYS if k in ost}
        if 'captions' in ost and 'captions' not in cfg: redo_keep['captions'] = ost['captions']
        try:
            oj = load_json(rpath(into, 'story.json')) or {}; oit = oj.get('story') if isinstance(oj, dict) else oj
            lead = float((oit[0] or {}).get('gap_s') or 0) if oit else 0.0
        except Exception: lead = 0.0
        if lead > 1e-6 and story: story[0]['gap_s'] = round(lead, 4)
    cfg = dict(redo_keep, **cfg)                                               # 帶過去的字幕設定（cfg.captions）優先於舊的
    cut = reel_edit.to_cutlist(story, media, nfps); used = {c['media'] for c in story}

    backup = None
    if into:                                                                   # 重交：先完整備份（含整個 專案檔/），再把 專案檔/ 清掉重寫
        backup = family_backup(into)
        cfgd = os.path.join(into, REEL_DIRS['cfg'])
        for f in os.listdir(cfgd) if os.path.isdir(cfgd) else []:
            fp = os.path.join(cfgd, f)
            if os.path.isfile(fp): os.remove(fp)
        save_json(os.path.join(out, 'project.json'), spec, ensure_ascii=False, indent=1)
        save_json(reel_new(out, 'story.json'), {'version': 1, 'saved_at': spec['parent']['made'], 'fps': round(nfps, 3),
                  'total_s': round(sum(c['frames'] for c in cut['clips']) / nfps, 3), 'story': story,
                  'media': [m for m in media if m['id'] in used]}, ensure_ascii=False, indent=1)
        save_json(os.path.join(out, 'cutlist.json'), cut, ensure_ascii=False, indent=1)
        if cfg: save_json(reel_new(out, 'settings.json'), cfg, ensure_ascii=False, indent=1)
        _cap_tr_copy(root, out, caps)
        rpj = _pj(root); rpj['family'] = dict(rpj.get('family') or {}, v=1, last=folder)
        save_json(os.path.join(root, 'project.json'), rpj, ensure_ascii=False, indent=1)
        return dict({'project': out.replace('\\', '/'), 'folder': folder, 'name': label, 'from': source, 'clips': len(story), 'skipped': skipped, 'notes': notes, 'backup': backup, 'replaced': True}, **({'captions': caps['stat']} if caps else {}))
    os.makedirs(out)
    try:
        save_json(os.path.join(out, 'project.json'), spec, ensure_ascii=False, indent=1)
        save_json(os.path.join(out, 'logic.json'), {'params': {}, 'modules': {}, 'stages': {}, 'features': {}}, ensure_ascii=False, indent=1)
        save_json(reel_new(out, 'story.json'), {'version': 1, 'saved_at': spec['parent']['made'], 'fps': round(nfps, 3),
                  'total_s': round(sum(c['frames'] for c in cut['clips']) / nfps, 3), 'story': story,
                  'media': [m for m in media if m['id'] in used]}, ensure_ascii=False, indent=1)
        save_json(os.path.join(out, 'cutlist.json'), cut, ensure_ascii=False, indent=1)
        if cfg: save_json(reel_new(out, 'settings.json'), cfg, ensure_ascii=False, indent=1)
        if picks is not None and habits.get('cards'): save_json(reel_new(out, 'cards.json'), {'version': 1, 'saved_at': spec['parent']['made'], 'cards': habits['cards']}, ensure_ascii=False, indent=1)
        _cap_tr_copy(root, out, caps)
        pf = os.path.join(root, 'project.json'); rpj = _pj(root)
        if 'family' not in rpj: shutil.copy2(pf, os.path.join(root, 'project.before_family.json'))   # 母專案第一次寫入前留備份
        rpj['family'] = dict(rpj.get('family') or {}, v=1, last=folder)
        save_json(pf, rpj, ensure_ascii=False, indent=1)
    except BaseException:
        shutil.rmtree(out, ignore_errors=True); raise                          # 只收這次自己建的資料夾
    return dict({'project': out.replace('\\', '/'), 'folder': folder, 'name': label, 'from': source, 'clips': len(story), 'skipped': skipped, 'notes': notes}, **({'captions': caps['stat']} if caps else {}))


def _cap_tr_copy(root, proj, caps):
    """訪談開著「翻譯英文內容」＝譯文快取（captions/captions_tr.json，鍵＝原文雜湊）抄一份到子專案，帶過去的字幕直接有譯文。"""
    import shutil
    src = os.path.join(root, 'captions', 'captions_tr.json')
    if not caps or caps['settings'].get('tr') is not True or not os.path.isfile(src): return
    os.makedirs(os.path.join(proj, 'captions'), exist_ok=True); shutil.copy2(src, os.path.join(proj, 'captions', 'captions_tr.json'))


def family_talk_captions(proj, story=None):
    """已經交出去的正片補帶訪談字幕（H3「從訪談帶入字幕」）：照子專案目前的時間軸算（story＝前端記憶體裡的故事；沒給＝讀 story.json），
    不寫 story.json／settings.json——前端把 captions 放進各片段的 captions_auto、settings.captions 換成回傳的那份（一步可復原）。
    回 {ok, captions:{片段 id:[{t0,t1,text}]}, ids＝訪談片段（不在 captions 裡的＝清掉原本的語音字幕）, settings, stat, notes}。"""
    import reel_data
    proj = os.path.abspath(proj); root = parent_root(proj)
    if root == proj or not is_member(proj): raise FamilyError(msg('cm.015'))
    spec = load_spec(proj)
    if story is None:
        try: doc = load_json(rpath(proj, 'story.json'))
        except Exception: raise FamilyError(msg('cm.016'))
        story = doc.get('story', []) if isinstance(doc, dict) else doc
    story = [c for c in story or [] if isinstance(c, dict) and c.get('id') is not None]
    media = [{'id': reel_data.media_id(rel), 'rel': rel, 'abs': ab, 'kind': kind} for rel, ab, kind in reel_data.list_files(spec)[0]]
    o = spec.get('output') or {}; W, H = int(o.get('width') or 1920), int(o.get('height') or 1080)
    try: cur = (load_json(rpath(proj, 'settings.json')) or {}).get('captions') or {}
    except Exception: cur = {}
    res = family_captions(root, spec, os.path.basename(proj), story, None, media, (o.get('fps_num') or 30) / (o.get('fps_den') or 1), W, H, cur=cur)
    if res is None: raise FamilyError(msg('cm.017'))
    if not res['ids']: raise FamilyError(msg('cm.018'))
    _cap_tr_copy(root, proj, res)
    return dict(res, ok=True)


def family_backup(proj):
    """子專案的完整手動備份：project.json、logic.json、cutlist.json、整個 專案檔/ → <子專案>/.autosave/<時間>_m/（＝desktop/autosave.js 的手動版，「還原自動存檔…」找得到）。
    自動存檔只備份 story.json，字卡、音樂、旁白、疊圖、設定都不在裡面；重交前一定要用這個。回資料夾名。"""
    import datetime as _dt, shutil
    root = os.path.join(proj, '.autosave'); os.makedirs(root, exist_ok=True)
    t = _dt.datetime.now(); stamp = t.strftime('%Y%m%d_%H%M%S') + '_m'
    last = sorted(n for n in os.listdir(root) if re.fullmatch(r'\d{8}_\d{6}_m', n))
    while os.path.exists(os.path.join(root, stamp)) or (last and last[-1] >= stamp):   # 要比現有手動版都新（autosave.js 輪替刪最舊的）
        t += _dt.timedelta(seconds=1); stamp = t.strftime('%Y%m%d_%H%M%S') + '_m'
    tmp = os.path.join(root, stamp + '.wip')
    try:
        for rel in ('project.json', 'logic.json', 'cutlist.json'):
            if os.path.isfile(os.path.join(proj, rel)): os.makedirs(tmp, exist_ok=True); shutil.copy2(os.path.join(proj, rel), os.path.join(tmp, rel))
        cfgd = os.path.join(proj, REEL_DIRS['cfg'])
        if os.path.isdir(cfgd): shutil.copytree(cfgd, os.path.join(tmp, REEL_DIRS['cfg']), dirs_exist_ok=True)
        if not os.path.isdir(tmp): raise FamilyError(msg('cm.019') % proj)
        os.replace(tmp, os.path.join(root, stamp))
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True); raise
    return stamp


REDO_KEEP_KEYS = ('tracks', 'audio', 'export', 'range', 'media_log', 'compose_ask')   # N2：重交保留的設定類（分軌開關與音量、聲音設定、輸出範圍、Log 還原、已問過旗標）；captions 另算（帶過去的字幕設定優先）


def _redo_count(proj, name, key):
    try: j = load_json(rpath(proj, name))
    except Exception: return 0
    if isinstance(j, list): return len(j)
    return len([x for x in (j.get(key) or []) if isinstance(x, dict)]) if isinstance(j, dict) else 0


def family_redo_diff(root, target):
    """N2：〔備份後重交〕前盤點：哪些設定會保留、哪些內容會被清掉（確認框逐項列；family_create 重交也用同一份判斷）。
    keep＝{tracks, audio, range, lead_s}（有東西才列）；wipe＝{cards, music, voice, layers, gaps, cams, script}（數量，0 不列）。
    換過機位＝正片片段的素材跟訪談同一剪點（src_id）的素材不同（檔名比）；中間的間隙跟剪點綁在一起，重建後對不上，所以清掉；開頭留空保留。"""
    root = parent_root(os.path.abspath(root)); target = os.path.abspath(target)
    try: st = load_json(rpath(target, 'settings.json')) or {}
    except Exception: st = {}
    try: sj = load_json(rpath(target, 'story.json')) or {}
    except Exception: sj = {}
    items = sj.get('story') if isinstance(sj, dict) else sj
    items = [c for c in (items or []) if isinstance(c, dict)]
    rel = {m.get('id'): os.path.basename(str(m.get('rel') or '')) for m in (sj.get('media') or [])} if isinstance(sj, dict) else {}
    tk = {}
    try:
        for c in (load_json(edit_paths(root)['final']).get('clips') or []):
            if c.get('src_id') is not None and c.get('source'): tk[c['src_id']] = os.path.basename(str(c['source']).replace('\\', '/'))
    except Exception: pass
    def gap(c):
        try: g = float(c.get('gap_s') or 0)
        except (TypeError, ValueError): return 0.0
        return g if g == g and g > 1e-6 else 0.0
    cams = sum(1 for c in items if c.get('src_id') is not None and c['src_id'] in tk and rel.get(c.get('media')) and rel[c['media']] != tk[c['src_id']])
    keep = {}
    tr = st.get('tracks') if isinstance(st.get('tracks'), dict) else {}
    if tr: keep['tracks'] = len(tr)
    if isinstance(st.get('audio'), dict) and st['audio']: keep['audio'] = 1
    if isinstance(st.get('range'), dict) and (st['range'].get('in_s') is not None or st['range'].get('out_s') is not None): keep['range'] = 1
    if items and gap(items[0]): keep['lead_s'] = round(gap(items[0]), 2)
    wipe = {'cards': _redo_count(target, 'cards.json', 'cards'), 'music': _redo_count(target, 'music.json', 'music'), 'voice': _redo_count(target, 'voice.json', 'voice'),
            'layers': _redo_count(target, 'layers.json', 'items'), 'gaps': sum(1 for c in items[1:] if gap(c)), 'cams': cams, 'script': 1 if str(st.get('vo_script') or '').strip() else 0}
    return {'keep': keep, 'wipe': {k: v for k, v in wipe.items() if v}}


def family_handoff_targets(root):
    """訪談〔交給影片剪輯〕交出去的子專案（parent.handoff）：[family_list 的成員]，最近改過的在前。重交、提醒都看這些。"""
    L = [m for m in family_list(root)['members'] if (_pj(m['path']).get('parent') or {}).get('handoff')]
    return sorted(L, key=lambda m: m['updated'], reverse=True)


def family_handoff_info(root):
    """交給影片剪輯之前的確認框要的資料（H2d）：帶得過去／帶不過去、已經交出去的子專案、交出去之後訪談有沒有新修改。"""
    root = parent_root(os.path.abspath(root)); spec = load_spec(root)
    f = edit_paths(root)['final']
    try: doc = load_json(f)
    except Exception: doc = None
    o = dict(spec.get('output') or {}); o.update(_pj(root).get('output_talk') or {})
    fps = (o.get('fps_num') or 30) / (o.get('fps_den') or 1)
    clips = (doc or {}).get('clips') or []
    blank = [c for c in clips if not c.get('source')]
    pc = spec.get('podcast') or {}
    spk = [s.get('name') for s in pc.get('speakers') or [] if isinstance(s, dict) and (s.get('audio') or {}).get('file')]
    try: caps = len(load_json(os.path.join(root, 'captions', 'captions_cues.json')) or [])
    except Exception: caps = 0
    marks = len((doc or {}).get('markers') or [])
    tg = family_handoff_targets(root)
    return {'ready': bool(clips), 'clips': len(clips) - len(blank), 'seconds': round(sum(c.get('frames') or 0 for c in clips) / fps, 2),
            'blank': len(blank), 'blank_s': round(sum(c.get('frames') or 0 for c in blank) / fps, 2), 'width': o.get('width'), 'height': o.get('height'),
            'fps_num': o.get('fps_num'), 'fps_den': o.get('fps_den', 1), 'main_audio': bool(pc.get('main_audio')), 'speakers': spk,
            'captions': caps, 'markers': marks, 'targets': [dict({k: m[k] for k in ('folder', 'path', 'name', 'made', 'updated', 'changed')}, redo=family_redo_diff(root, m['path'])) for m in tg],
            'changed': any(m['changed'] for m in tg)}


def family_handoff(proj, mode='auto', to=None):
    """訪談〔交給影片剪輯〕（H2）：mode＝auto（沒有交出去過＝建「正片」，有＝報錯要使用者選）、new（另開一個，舊的不動）、replace（備份後重交到 to 或最近的那個）。
    建立／重交都照訪談的輸出規格（16:9 或原本的格式），主混音、機位、續錄段跟著母專案。回 family_create 的結果。"""
    root = parent_root(os.path.abspath(proj))
    if root != os.path.abspath(proj): raise FamilyError(msg('cm.020'))
    tg = family_handoff_targets(root)
    if mode == 'replace':
        t = next((m for m in tg if m['folder'] == to), None) if to else (tg[0] if tg else None)
        if not t: raise FamilyError(msg('cm.021') % (to or FAMILY_TX['main_cut']))
        res = family_create(root, source='talk', into=t['path'], handoff=True)
    else:
        if mode == 'auto' and tg: raise FamilyError(msg('cm.022') % tg[0]['name'])
        res = family_create(root, source='talk', handoff=True)
    try: res['stems'] = [x['id'] for x in spk_stems(load_spec(root), root) if x['file']]     # H2c：各講話者對齊分軌（母專案 talk/，全家共用；簽章相同不重產）
    except Exception as e: res.setdefault('notes', []).append(msg('cm.023') % str(e)[-200:])
    return res


def system_trash(path):
    """移到系統的垃圾桶（Mac／Windows 資源回收筒／Linux gio）；做不到就丟例外，絕不改成直接刪。"""
    if sys.platform == 'darwin':
        js = ("function run(a){ObjC.import('Foundation');if(!$.NSFileManager.defaultManager.trashItemAtURLResultingItemURLError("
              "$.NSURL.fileURLWithPath(a[0]),null,null))throw new Error('trash failed')}")
        cmd = ['/usr/bin/osascript', '-l', 'JavaScript', '-e', js, path]
    elif os.name == 'nt':
        cmd = ['powershell', '-NoProfile', '-NonInteractive', '-Command', "Add-Type -AssemblyName Microsoft.VisualBasic;"
               "[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteDirectory($env:ATRO_TRASH,'OnlyErrorDialogs','SendToRecycleBin')"]
    else: cmd = ['gio', 'trash', '--', path]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120, env=dict(os.environ, ATRO_TRASH=path))
    if r.returncode or os.path.exists(path): raise FamilyError(msg('cm.024') % ((r.stderr or r.stdout or '').strip()[-200:] or path))


def family_delete(proj, trash=None):
    """刪一個子專案＝整個資料夾移到垃圾桶。只收 <母>/子專案/<名>/；裡面有被指到的原始素材就拒絕。回 {deleted, root}。"""
    me = os.path.abspath(proj); root = parent_root(me)
    if root == me: raise FamilyError(msg('cm.025') % me)
    if os.path.islink(me) or os.path.islink(os.path.dirname(me)): raise FamilyError(msg('cm.026') % me)
    real = os.path.normcase(os.path.realpath(me))
    for p in (root, me):
        s = _pj(p); m = s.get('media') or {}; pc = s.get('podcast') or {}
        refs = [media_dir(s)] + list(m.get('extra') or []) + [(x.get('audio') or {}).get('file') for x in pc.get('speakers') or []]
        if isinstance(pc.get('main_audio'), dict): refs.append(pc['main_audio'].get('file'))
        for f in refs:
            if not f: continue
            q = os.path.normcase(os.path.realpath(os.path.join(p, str(f))))
            if q == real or q.startswith(real + os.sep): raise FamilyError('子專案資料夾裡有正在用的素材（%s），先搬出來再刪。' % f)
    folder = os.path.basename(me)
    (trash or system_trash)(me)
    rpj = _pj(root)
    if (rpj.get('family') or {}).get('last') == folder:
        rpj['family']['last'] = ''; save_json(os.path.join(root, 'project.json'), rpj, ensure_ascii=False, indent=1)
    return {'deleted': me.replace('\\', '/'), 'root': root.replace('\\', '/')}


APP_DIR_NAME = 'Atro'            # App 專屬資料夾名（rename14：2026-12-01 起；桌面版 main.js 首次啟動自動把舊名搬過來）
OLD_APP_DIR_NAME = '剪輯指令台'   # 舊名：新的不存在、舊的存在時沿用（與 desktop/home_migrate.js defaultDir 同規則）


def app_dir():
    """App 專屬資料夾（W9 2026-11-17）：桌面版設 EDITDESK_APPDIR＝它的 HOME；單獨跑腳本時照平台預設
    （Mac ~/Library/Application Support/剪輯指令台、Windows %APPDATA%\\剪輯指令台）。與 desktop/setup_env.js appDir() 同規則。"""
    d = os.environ.get('EDITDESK_APPDIR') or os.environ.get('EDITDESK_HOME')
    if d: return d
    if sys.platform == 'darwin': base = os.path.join(os.path.expanduser('~'), 'Library', 'Application Support')
    elif os.name == 'nt': base = os.environ.get('APPDATA') or os.path.join(os.path.expanduser('~'), 'AppData', 'Roaming')
    else: base = os.environ.get('XDG_CONFIG_HOME') or os.path.join(os.path.expanduser('~'), '.config')
    n, l = os.path.join(base, APP_DIR_NAME), os.path.join(base, OLD_APP_DIR_NAME)
    return l if (not os.path.lexists(n) and os.path.lexists(l)) else n   # rename14：只有舊名存在時沿用舊的


# ---------- 重新連結素材（N4，2026-12-05）：素材搬家／外接碟換位置 → 在新資料夾找回、聲音指紋確認、改寫全家族指向舊路徑的地方。
# 字幕專案 C6（sub_reuse.relink_rewrite）也用同一套改寫引擎 relink_rewrite()。不重跑任何分析：快取簽章換成新檔、路徑雜湊命名的衍生檔改名。----------
RELINK_SKIP = ('run_logs', 'logs', 'exports', 'render', '__pycache__')
RELINK_AV = ('.mp4', '.mov', '.mxf', '.mkv', '.m4v', '.avi', '.mts', '.wav', '.mp3', '.m4a', '.aac', '.flac', '.aif', '.aiff', '.caf', '.bwf')
RELINK_FP_S = 90.0                      # 指紋：新檔前 90 秒的 20ms 包絡 vs 專案存的包絡
RELINK_FP_OK = 0.9


def rl_norm(p):
    """路徑比對用：NFC、正規化、Windows 不分大小寫、正斜線。"""
    import unicodedata
    return os.path.normcase(os.path.normpath(unicodedata.normalize('NFC', str(p or '')))).replace('\\', '/')


def _rl_sig_re(old):
    """快取簽章裡『舊路徑|大小|修改時間』那一段（file_sig 寫的是 normcase(abspath)）。"""
    alts = {os.path.normcase(os.path.abspath(old)), os.path.abspath(old), old}
    alts |= {a.replace('\\', '/') for a in list(alts)} | {a.replace('/', '\\') for a in list(alts)}
    return re.compile('(?:%s)\\|\\d+\\|-?\\d+' % '|'.join(re.escape(a) for a in sorted(alts, key=len, reverse=True)))


def _rl_swap(o, M, keys=False):
    """遞迴把『完全等於』M 裡某個鍵的字串換成對應值（整串比對，不做子字串取代）。keys＝dict 的鍵也換（含『前綴|路徑』形式的快取鍵）。"""
    if isinstance(o, str):
        if o in M: return M[o]
        n = rl_norm(o) if ('/' in o or '\\' in o) else None
        return M[n] if n and n in M else o
    if isinstance(o, list): return [_rl_swap(x, M, keys) for x in o]
    if isinstance(o, dict):
        out = {}
        for k, v in o.items():
            if keys and isinstance(k, str):
                k2 = _rl_swap(k, M)
                if k2 == k and '|' in k:
                    a, b = k.split('|', 1); b2 = _rl_swap(b, M); k2 = a + '|' + b2 if b2 != b else k
                k = k2
            out[k] = _rl_swap(v, M, keys)
        return out
    return o


def _rl_edl(data, M):
    """mpv EDL 的 %位元組長度%路徑：換路徑、重算長度。"""
    out, i = bytearray(), 0
    for m in re.finditer(rb'%(\d+)%', data):
        if m.start() < i: continue
        n = int(m.group(1)); s = data[m.end():m.end() + n]
        try: t = s.decode('utf-8')
        except UnicodeDecodeError: continue
        t2 = _rl_swap(t, M)
        if t2 == t: continue
        b = str(t2).encode('utf-8'); out += data[i:m.start()] + b'%' + str(len(b)).encode() + b'%' + b; i = m.end() + n
    return bytes(out + data[i:]) if i else data


def relink_rewrite(proj, M, pairs, same=True, keys=False, skip=()):
    """改寫 proj 底下（含子專案、復原快照）所有 *.json／*.src／*.edl：M＝{舊字串: 新字串}（整串比對）；pairs＝[(舊完整路徑, 新完整路徑[, same])] 給快取簽章用。
    same（pairs 沒帶時的預設）＝同一支（快取簽章換成新檔、快取照用）；不是同一支＝含舊簽章的 .src 刪掉讓它重算。skip＝不進去的資料夾（素材資料夾在專案裡時）。回改了哪些檔（相對 proj）。"""
    sres = [(_rl_sig_re(p[0]), p[1], p[2] if len(p) > 2 else same) for p in pairs]; skip = [rl_norm(s) for s in skip if s]; changed = []
    rel = lambda fp: os.path.relpath(fp, proj).replace('\\', '/')
    for dp, dn, fn in os.walk(proj):
        dn[:] = [d for d in dn if d not in RELINK_SKIP and not any(rl_norm(os.path.join(dp, d)) == s or rl_norm(os.path.join(dp, d)).startswith(s + '/') for s in skip)]
        for f in fn:
            fp = os.path.join(dp, f)
            try:
                if f.endswith('.json') and f != 'run_state.json' and os.path.getsize(fp) < 40 * 1024 * 1024:
                    o = load_json(fp)
                    n = _rl_swap(o, M, keys)
                    if n != o: save_json(fp, n, ensure_ascii=False, indent=1); changed.append(rel(fp))
                elif f.endswith('.src'):
                    t = open(fp, encoding='utf-8').read(); t0 = t.strip()
                    if t0.startswith('[') or t0.startswith('{'):              # 格子檔簽章（JSON：[[來源, 偏移, 漂移]…]）
                        try:
                            o = json.loads(t0); n = _rl_swap(o, M)
                            if n != o: open(fp, 'w', encoding='utf-8').write(json.dumps(n, ensure_ascii=False)); changed.append(rel(fp))
                            continue
                        except ValueError: pass
                    hit, keep = False, True
                    for rx, nw, sm in sres:
                        if rx.search(t):
                            hit = True
                            if sm: t = rx.sub(lambda _m, nw=nw: file_sig(nw), t)
                            else: keep = False
                    if hit:
                        if keep: open(fp, 'w', encoding='utf-8').write(t)
                        else: os.remove(fp)
                        changed.append(rel(fp))
                elif f.endswith('.edl'):
                    b = open(fp, 'rb').read(); b2 = _rl_edl(b, M)
                    if b2 != b: open(fp, 'wb').write(b2); changed.append(rel(fp))
            except (OSError, ValueError, TypeError): continue
    return changed


def _rl_srcs(proj):
    """專案 talk／proxy 底下的快取簽章 → {rl_norm(來源): [(包絡 json, 大小, 聲道, stream)]}（指紋與大小的參考）。"""
    out = {}
    for sub in ('talk', 'proxy'):
        d = os.path.join(proj, sub)
        try: names = os.listdir(d)
        except OSError: continue
        for f in names:
            if not f.endswith('.json.src'): continue
            try: t = open(os.path.join(d, f), encoding='utf-8').read().strip()
            except OSError: continue
            m = re.match(r'^(.*?)\|(\d+)\|-?\d+(.*)$', t)
            if not m or t.startswith('dn|'): continue
            ch = re.search(r'ch=(\d*)', m.group(3)); st = re.search(r'st=(\d*)', m.group(3))
            out.setdefault(rl_norm(m.group(1)), []).append((os.path.join(d, f[:-4]), int(m.group(2)), int(ch.group(1)) if ch and ch.group(1) else None, int(st.group(1)) if st and st.group(1) else None))
    return out


def relink_items(root):
    """家族所有素材（母專案 project.json＋子專案自己加的 media.extra）→ [{path, role, label, ref, exists, size}]。role：cam／track／main／extra。"""
    spec = _pj(root); md = media_dir(spec); pc = spec.get('podcast') or {}; items, seen = [], {}
    def add(role, label, ref):
        if not ref or not isinstance(ref, str): return
        p = ref if os.path.isabs(ref) else (os.path.join(md, ref) if md else '')
        if not p: return
        k = rl_norm(p)
        if k in seen:
            if label and label not in seen[k]['label'].split('＋'): seen[k]['label'] = '＋'.join(x for x in (seen[k]['label'], str(label)) if x)
            return
        seen[k] = it = {'path': os.path.abspath(p), 'role': role, 'label': str(label or ''), 'ref': ref, 'exists': os.path.exists(p)}; items.append(it)
    for sp in pc.get('speakers') or []: add('cam', sp.get('name'), sp.get('camera'))
    add('cam', 'wide', (pc.get('wide') or {}).get('camera'))
    for c in pc.get('cameras') or []: add('cam', '', c.get('file') if isinstance(c, dict) else c)
    for sp in pc.get('speakers') or []: add('track', sp.get('name'), (sp.get('audio') or {}).get('file'))
    add('main', 'mix', (pc.get('main_audio') or {}).get('file'))
    for f in (spec.get('media') or {}).get('extra') or []: add('extra', '', f)
    for _n, p in _members(root):
        for f in (_pj(p).get('media') or {}).get('extra') or []: add('extra', '', f)
    srcs = _rl_srcs(root)
    for it in items:
        r = srcs.get(rl_norm(it['path'])) or []
        it['size'] = r[0][1] if r else (os.path.getsize(it['path']) if it['exists'] else None)
    return items


def _rl_fp_ref(root, spec, it, srcs=None):
    """這支素材的指紋參考 → (包絡清單, 聲道, stream) 或 None。"""
    for jp, _sz, ch, st in (srcs if srcs is not None else _rl_srcs(root)).get(rl_norm(it['path'])) or []:
        if os.path.basename(jp).startswith('lv_') and os.path.exists(jp):
            try: return load_json(jp), ch, st
            except Exception: pass
    if it['role'] == 'cam':                                              # 攝影機機內聲快取（lv_cam_<檔名>_<路徑雜湊>.json，沒有 .src）
        import hashlib
        hk = hashlib.sha1(os.path.normcase(os.path.abspath(it['path'])).replace('\\', '/').encode('utf-8')).hexdigest()[:8]
        jp = os.path.join(root, 'talk', 'lv_cam_%s_%s.json' % (os.path.splitext(os.path.basename(it['path']))[0], hk))
        if os.path.exists(jp):
            try: return load_json(jp), None, 0
            except Exception: pass
    return None


def _rl_score(ref, new):
    env, ch, st = ref
    try: e2 = track_levels(new, ch, st, load_tools().get('ffmpeg', 'ffmpeg'), 0.0, RELINK_FP_S)
    except Exception:
        try: e2 = track_levels(new, None, None, load_tools().get('ffmpeg', 'ffmpeg'), 0.0, RELINK_FP_S)
        except Exception: return 0.0
    import numpy as np
    a = np.maximum(np.asarray(env[:len(e2)], np.float64), -90.0); b = np.maximum(np.asarray(e2[:len(a)], np.float64), -90.0)
    if len(a) < 50 or a.std() < 1e-6 or b.std() < 1e-6: return 1.0 if len(a) >= 50 and np.allclose(a, b, atol=0.5) else 0.0
    return float(np.corrcoef(a, b)[0, 1])


def relink_check_one(root, old, new, items=None, srcs=None):
    """一支素材對一個新檔 → {old, new, role, label, name, how, score, fp, state}。state：ok＝聲音吻合（沒指紋＝大小一樣）、diff＝對不上、none＝沒檔。"""
    root = parent_root(os.path.abspath(root)); spec = _pj(root); items = items or relink_items(root)
    it = next((x for x in items if rl_norm(x['path']) == rl_norm(old)), None) or {'path': os.path.abspath(old), 'role': 'extra', 'label': '', 'size': None}
    row = {'old': it['path'], 'role': it['role'], 'label': it['label'], 'name': os.path.basename(it['path']), 'new': '', 'how': '', 'score': None, 'fp': '', 'state': 'none'}
    if not new or not os.path.isfile(new): return row
    new = os.path.abspath(new); row['new'] = new
    sz = os.path.getsize(new); ref = _rl_fp_ref(root, spec, it, srcs) if os.path.splitext(new)[1].lower() in RELINK_AV else None
    if ref:
        sc = _rl_score(ref, new); row.update(fp='env', score=round(sc, 3), state='ok' if sc >= RELINK_FP_OK else 'diff')
    elif it.get('size'): row.update(fp='size', state='ok' if sz == it['size'] else 'diff')
    else: row.update(fp='none', state='ok' if os.path.splitext(new)[1].lower() == os.path.splitext(it['path'])[1].lower() else 'diff')
    return row


def relink_scan(root, folder, depth=4):
    """離線素材在 folder（遞迴）裡找：①相對素材資料夾的同一路徑 ②同檔名 ③同大小同副檔名 ④同副檔名用聲音指紋挑。回 {ok, folder, rows, online}。"""
    import unicodedata
    root = parent_root(os.path.abspath(root)); spec = _pj(root); md = media_dir(spec); folder = os.path.abspath(folder)
    items = relink_items(root); srcs = _rl_srcs(root); miss = [it for it in items if not it['exists']]
    files = []
    def walk(d, n):
        try: es = sorted(os.scandir(d), key=lambda e: e.name)
        except OSError: return
        for e in es:
            if e.name.startswith('.'): continue
            try:
                if e.is_file() and os.path.splitext(e.name)[1].lower() in RELINK_AV + ('.jpg', '.jpeg', '.png', '.heic', '.tif', '.tiff'):
                    files.append((e.path, unicodedata.normalize('NFC', e.name), e.stat().st_size))
                elif e.is_dir() and n > 0 and e.name not in (FAMILY_DIR, 'proxy', 'talk', 'preview', '暫存', 'run_logs'): walk(e.path, n - 1)
            except OSError: continue
    walk(folder, depth); used, rows = set(), []
    nfc = lambda s: unicodedata.normalize('NFC', s)
    for it in miss:
        old, how, pick = it['path'], '', None; ext = os.path.splitext(old)[1].lower(); free = [f for f in files if f[0] not in used]
        r = os.path.relpath(old, md) if md and rl_norm(old).startswith(rl_norm(md) + '/') else os.path.basename(old)
        tail = rl_norm(r)
        c = [f for f in free if rl_norm(f[0]).endswith('/' + tail)]
        if c: pick, how = min(c, key=lambda f: len(f[0])), 'path'
        if not pick:
            c = [f for f in free if f[1] == nfc(os.path.basename(old))]
            if c: pick, how = c[0], 'name'
        if not pick and it.get('size'):
            c = [f for f in free if f[2] == it['size'] and os.path.splitext(f[0])[1].lower() == ext]
            if len(c) == 1: pick, how = c[0], 'size'
        if not pick:
            ref = _rl_fp_ref(root, spec, it, srcs)
            c = [f for f in free if os.path.splitext(f[0])[1].lower() == ext][:12] if ref else []
            best = max(((_rl_score(ref, f[0]), f) for f in c), key=lambda x: x[0], default=(0.0, None))
            if best[1] and best[0] >= RELINK_FP_OK: pick, how = best[1], 'fp'
        row = relink_check_one(root, old, pick[0] if pick else '', items, srcs); row['how'] = how
        if pick: used.add(pick[0])
        rows.append(row)
    return {'ok': True, 'folder': folder, 'rows': rows, 'online': len(items) - len(miss), 'total': len(items)}


def _rl_newdir(md, pairs):
    """新的素材資料夾：多數素材（相對舊素材資料夾的路徑）落在的那個資料夾。"""
    from collections import Counter
    votes = Counter()
    for o, n in pairs:
        if not md or not rl_norm(o).startswith(rl_norm(md) + '/'): continue
        r = os.path.relpath(o, md); d = os.path.dirname(n)
        for _ in range(len(r.replace('\\', '/').split('/')) - 1): d = os.path.dirname(d)
        votes[d] += 1
    return votes.most_common(1)[0][0] if votes else md


def relink_apply(root, rows):
    """rows＝[{old, new, same}]：改寫整個家族（母專案＋子專案/*，各自先備份 project.json.bak）。回 {ok, media_dir, changed, renamed, backups}。"""
    import hashlib, shutil, datetime as _dt
    root = parent_root(os.path.abspath(root)); spec = _pj(root); md = media_dir(spec)
    rows = [r for r in rows if r.get('old') and r.get('new') and os.path.isfile(r['new'])]
    if not rows: return {'ok': False, 'error': 'nothing'}
    pairs = [(r['old'], os.path.abspath(r['new'])) for r in rows]; same = {rl_norm(r['old']): r.get('same', True) is not False for r in rows}
    old_ids = {rl_norm(it['path']): it for it in relink_items(root)}
    nd = md if (md and os.path.isdir(md) and not any(rl_norm(o).startswith(rl_norm(md) + '/') for o, _ in pairs)) else _rl_newdir(md, pairs)
    under = lambda p, d: bool(d) and rl_norm(p).startswith(rl_norm(d) + '/')
    rel_of = lambda p, d: os.path.relpath(p, d).replace('\\', '/') if under(p, d) else os.path.abspath(p).replace('\\', '/')
    hk = lambda p: hashlib.sha1(os.path.normcase(os.path.abspath(p)).replace('\\', '/').encode('utf-8')).hexdigest()[:8]
    mid = lambda r: 'm' + hashlib.sha1(r.replace('\\', '/').encode('utf-8')).hexdigest()[:8]
    M = {}
    if md and nd and rl_norm(md) != rl_norm(nd): M[md] = nd; M[rl_norm(md)] = nd
    members = [root] + [p for _n, p in _members(root)]; renames = []
    for o, n in pairs:
        M[o] = n; M[rl_norm(o)] = n
        ro, rn = rel_of(o, md), rel_of(n, nd)
        if under(o, md):
            if ro != rn: M[ro] = rn
            if mid(ro) != mid(rn): M[mid(ro)] = mid(rn)
        if mid(o.replace('\\', '/')) != mid(n.replace('\\', '/')): M[mid(o.replace('\\', '/'))] = mid(n.replace('\\', '/'))
        it = old_ids.get(rl_norm(o))
        if it and it['role'] == 'cam':                                   # 代理檔、機內聲包絡：檔名含完整路徑雜湊 → 改名，不重做
            so, sn = os.path.splitext(os.path.basename(o))[0], os.path.splitext(os.path.basename(n))[0]
            for p in members:
                pd = os.path.join(p, 'proxy'); px = load_json(os.path.join(pd, 'proxies.json')) if os.path.isfile(os.path.join(pd, 'proxies.json')) else {}
                olds = {os.path.basename(c.get('proxy') or '') for c in (px or {}).get('cams') or [] if isinstance(c, dict) and (c.get('source') == ro or rl_norm(os.path.join(md or '', c.get('source') or '')) == rl_norm(o))}
                try: names = os.listdir(pd)
                except OSError: names = []
                for f in names:
                    m_ = re.match(r'^(.*)_p(\d+(?:fit)?)((?:\.cell)?\.mp4)$', f)
                    if not m_ or not (f.startswith('%s_%s_p' % (so, hk(o))) or any(x and f.startswith(x[:-4]) for x in olds)): continue
                    nf = '%s_%s_p%s%s' % (sn, hk(n), m_.group(2), m_.group(3))
                    if nf == f: continue
                    renames.append((os.path.join(pd, f), os.path.join(pd, nf)))
                    M['proxy/' + f] = 'proxy/' + nf; M[os.path.join(pd, f)] = os.path.join(pd, nf); M[rl_norm(os.path.join(pd, f))] = os.path.join(pd, nf)
            td = os.path.join(root, 'talk')
            try: lvs = [f for f in os.listdir(td) if f.startswith('lv_cam_%s_' % so) and re.match(r'^[0-9a-f]{8}\.json$', f[len('lv_cam_%s_' % so):])]
            except OSError: lvs = []
            if len(lvs) == 1:
                for ext in ('', '.src'):
                    a_ = os.path.join(td, lvs[0] + ext)
                    if os.path.exists(a_): renames.append((a_, os.path.join(td, 'lv_cam_%s_%s.json%s' % (sn, hk(n), ext))))
    idmap = {k: v for k, v in M.items() if re.match(r'^m[0-9a-f]{8}$', k)}
    if idmap:                                                             # 子專案以素材 id 命名的衍生檔（代理、縮圖、波形）
        for p in members:
            for dp, dn, fn in os.walk(p):
                dn[:] = [d for d in dn if d not in RELINK_SKIP and d != FAMILY_DIR]
                for f in fn:
                    k = f[:9]
                    if k in idmap and (len(f) == 9 or f[9] in '_.'): renames.append((os.path.join(dp, f), os.path.join(dp, idmap[k] + f[9:])))
    backups = []
    for p in members:
        pj = os.path.join(p, 'project.json'); bak = pj + '.bak'; k = 1
        while os.path.exists(bak): bak = '%s.%d.bak' % (pj, k); k += 1
        shutil.copyfile(pj, bak); backups.append(bak)
    try:
        done = []
        for a, b in renames:
            if os.path.exists(a) and not os.path.exists(b): os.replace(a, b); done.append((a, b))
        keepd = {rl_norm(p) for p in members}; d = root
        while os.path.dirname(d) != d: d = os.path.dirname(d); keepd.add(rl_norm(d))
        skip = [s for s in [md, nd] + [os.path.dirname(n) for _o, n in pairs] if s and rl_norm(s) not in keepd]   # 素材資料夾在專案裡（夾具 media/）：不進去改 .json／.xmp
        changed = relink_rewrite(root, M, [(o, n, same[rl_norm(o)]) for o, n in pairs], keys=True, skip=skip)
        sp = _pj(root); sp.setdefault('relinked', []).append({'at': _dt.datetime.now().isoformat(timespec='seconds'), 'n': len(pairs), 'from': md, 'to': nd})
        sp['relinked'] = sp['relinked'][-10:]; save_json(os.path.join(root, 'project.json'), sp, ensure_ascii=False, indent=1)
    except BaseException:
        for a, b in reversed(done):
            try: os.replace(b, a)
            except OSError: pass
        for p, bak in zip(members, backups): shutil.copyfile(bak, os.path.join(p, 'project.json'))
        raise
    return {'ok': True, 'media_dir': nd, 'changed': sorted(set(changed)), 'renamed': [os.path.basename(b) for _a, b in done], 'backups': backups, 'n': len(pairs)}


def resolve_app_path(v, legacy=(), appdir=None, zone=None):
    """tools.json 的「@app/…」＝相對 App 專屬資料夾（W9）。存在就用；路徑在 @app/venv/ 底下而那裡沒有 venv 時，
    依序找 legacy（舊 venv 資料夾，可 ~/ 或相對工作區，例如 ~/venvs/editdesk）同一個相對位置，有就用（舊設定相容）；
    都沒有回 ''（＝沒設定：呼叫端照舊退回 PATH 的 python／目前 python）。不是 @app/ 開頭的值原樣回傳。與 setup_env.js resolveAppPath 同規則。"""
    if not (isinstance(v, str) and v.startswith('@app/')): return v
    rest = v[5:].strip('/')
    p = os.path.join(appdir or app_dir(), *rest.split('/'))
    if os.path.exists(p): return p
    if rest == 'venv' or rest.startswith('venv/'):
        tail = rest[5:].split('/') if rest != 'venv' else []
        for L in legacy or ():
            if not isinstance(L, str) or not L: continue
            b = os.path.expanduser(L) if L.startswith('~') else L if os.path.isabs(L) else os.path.join(zone or ZONE, L)
            q = os.path.normpath(os.path.join(b, *[x for x in tail if x]))   # legacy 寫 runtime/venv 這種正斜線，Windows 上要正規化成同一種分隔（與 Node path.join 一致）
            if os.path.exists(q): return q
    return ''


_TOKEN_RE = None


def expand_tokens(v, bundle_dir=None, zone=None, models_root=None, exists=os.path.exists, vlm_pick=None, vlm_machine=None):
    """tools.json 字串裡的「@bundle/…」「@models/<id>/<檔名>」展開（C4-2；desktop/setup_env.js expandTokens 同一套規則）。
    @bundle/llama/llama-server 在 Windows＝bundle/llama/<vulkan｜cpu>/llama-server.exe（C4-8）。
    @bundle/<相對路徑>＝App 內附資料夾（Resources/bundle；bundle_dir 缺省看環境變數 EDITDESK_BUNDLE_DIR、再看 EDITDESK_BUNDLE）底下的檔；沒有那個檔時，
      llama-server 退回開發模式的 Homebrew（/opt/homebrew/bin、/usr/local/bin），再沒有就留 llama-server（交給 PATH；環境檢查會說找不到）；其他檔留原字串。
    @models/<id>/<檔名>＝模型清單（core/models.json）的檔：App 模型資料夾有就用、再找舊位置（清單的 legacy_dirs，如 ~/LocalVLM/models；只看大小），都沒有＝App 模型資料夾裡將來下載的位置。
    @vlm/model、@vlm/mmproj、@vlm/alias＝依電腦等級（model_dl.vlm_choice：Mac arm64 ≥16 GB＝千問 8B、8～16 GB＝4B；系統設定 settings.json 的 vlm_pick 可指定清單 id）挑的看圖模型檔與別名（8B 的別名維持 qwen3-vl，舊亮點快取不變）。
    有空白的路徑加雙引號（start_cmd 是整串命令）。其他字串原樣。"""
    global _TOKEN_RE
    if not (isinstance(v, str) and ('@bundle/' in v or '@models/' in v or '@vlm/' in v)): return v
    import re
    if _TOKEN_RE is None: _TOKEN_RE = re.compile(r'@(bundle|models|vlm)/[^\s"\']+')
    bd = bundle_dir or os.environ.get('EDITDESK_BUNDLE_DIR') or os.environ.get('EDITDESK_BUNDLE') or ''
    q = lambda p: '"%s"' % p if re.search(r'\s', p) else p
    def one(m):
        kind, rel = m.group(1), m.group(0).split('/', 1)[1]
        if kind == 'bundle':
            p = os.path.join(bd, *rel.split('/')) if bd else ''
            if p and exists(p): return q(p)
            if bd and os.name == 'nt' and rel.startswith('llama/llama-server'):   # C4-8：Windows 隨附 Vulkan＋CPU 兩份（bundle/llama/<後端>/llama-server.exe）；後端由 model_dl.probe_llama 決定（顯示卡偵測／Vulkan 起不來記過就用 CPU），挑到的沒有再試另一個
                import model_dl
                try: pb = (model_dl.probe_llama(bd) or {}).get('backend') or 'cpu'
                except Exception: pb = 'cpu'
                for b in {'cuda': ('cuda', 'vulkan', 'cpu'), 'vulkan': ('vulkan', 'cpu'), 'cpu': ('cpu', 'vulkan')}.get(pb, ('cpu', 'vulkan')):
                    c = model_dl.cuda_exe(models_root) if b == 'cuda' else os.path.join(bd, 'llama', b, 'llama-server.exe')
                    if exists(c): return q(c)
            if os.path.basename(rel).startswith('llama-server'):
                for c in ('/opt/homebrew/bin/llama-server', '/usr/local/bin/llama-server'):
                    if exists(c): return c
                return 'llama-server'
            return m.group(0)
        mid, _, name = rel.partition('/')
        try:
            import model_dl
            man = model_dl.load_manifest(None if os.environ.get('EDITDESK_MODELS_MANIFEST') else os.path.join(zone or ZONE, 'core', 'models.json'))
            if kind == 'vlm':                                        # @vlm/model｜mmproj｜alias：依這台電腦的等級（或系統設定指定的）挑 8B／4B
                vm = dict(vlm_machine or {})
                if os.name == 'nt' and 'vram_gb' not in vm and 'platform' not in vm:   # C4-8：Windows 的顯存（獨顯才有；內顯／沒有＝None）與「沒有可用顯示卡」
                    pb = model_dl.probe_llama(bd) or {}; vm['vram_gb'] = pb.get('vram_gb'); vm['no_gpu'] = pb.get('backend') == 'cpu' and not pb.get('forced') and pb.get('vram_gb') is None
                ch = model_dl.vlm_choice(manifest=man, pick=vlm_pick if vlm_pick is not None else app_settings().get('vlm_pick'), **vm)
                if rel == 'alias': return ch['alias']
                mid, name = ch['model_id'], model_dl.vlm_file(rel, ch, man)
                if not name: return m.group(0)
            mm = man[mid]
        except Exception: return m.group(0)
        root = models_root or os.environ.get('EDITDESK_MODELS_DIR') or os.path.join(app_dir(), 'models')
        f = next((x for x in mm['files'] if x['name'] == name), None); cands = [os.path.join(root, mm.get('dir') or mid, name)] + [os.path.normpath(os.path.join(os.path.expanduser(d), name)) for d in mm.get('legacy_dirs') or []]
        for c in cands:
            if exists(c) and (not f or f.get('size') is None or os.path.getsize(c) == f['size']): return q(c)
        return q(cands[0])
    return _TOKEN_RE.sub(one, v)


def load_tools():
    """讀 tools.json；有 profiles 時依目前平台挑一套（windows／mac／linux），頂層其餘鍵共用。"""
    t = load_json(os.path.join(ZONE, 'tools.json'))
    prof = t.pop('profiles', None)
    if prof:
        t.update(prof.get(platform_key(), {}))
    loc = os.path.join(ZONE, 'tools.local.json')                     # 本機個人路徑（不進 git、不打包）蓋過 tools.json
    if os.path.exists(loc):
        def merge(a, b):
            for k, v in b.items(): a[k] = merge(dict(a[k]), v) if isinstance(v, dict) and isinstance(a.get(k), dict) else v
            return a
        lt = load_json(loc); lp = lt.pop('profiles', None); merge(t, lt)
        if lp: merge(t, lp.get(platform_key(), {}))
    def home(v):                                                   # 路徑可寫 ~/…（Mac profile 不寫死使用者名稱）
        if isinstance(v, dict): return {k: home(x) for k, x in v.items()}
        return os.path.expanduser(v) if isinstance(v, str) and v.startswith('~') else v
    t = home(t)
    leg = t.get('venv_legacy') or []                                  # W9：@app/… 展開（App 專屬資料夾；舊 ~/venvs/editdesk 偵測到就繼續用）
    def appp(v):
        if isinstance(v, dict): return {k: appp(x) for k, x in v.items()}
        return resolve_app_path(v, leg)
    t = appp(t)
    def tokp(v):                                                     # C4-2：@bundle/、@models/ 展開
        if isinstance(v, dict): return {k: tokp(x) for k, x in v.items()}
        return expand_tokens(v)
    t = tokp(t)
    bd = os.environ.get('EDITDESK_BUNDLE', '')                       # 全包版（2026-11-12）：桌面版設的 App 內附工具資料夾，優先於 tools.json
    if bd and os.name == 'nt' and os.path.isfile(os.path.join(bd, 'python', 'python.exe')):   # winfull：Windows 全包版（whisper.python 不動：faster-whisper 不內附）
        t.update(ffmpeg=os.path.join(bd, 'bin', 'ffmpeg.exe'), ffprobe=os.path.join(bd, 'bin', 'ffprobe.exe'), python=os.path.join(bd, 'python', 'python.exe'))
        wp = (t.get('whisper') or {}).get('python') or ''; d = os.path.dirname(wp)   # winnv：沒有 venv、或 venv 裡沒裝 faster-whisper＝用內附（desktop/setup_env.js bundleWhisperPy 同一套）
        if not wp or (os.path.basename(d).lower() == 'scripts' and not os.path.isdir(os.path.join(os.path.dirname(d), 'Lib', 'site-packages', 'faster_whisper'))): t['whisper'] = dict(t.get('whisper') or {}, python=t['python'])
    elif bd and os.path.isfile(os.path.join(bd, 'python', 'bin', 'python3')):
        py = os.path.join(bd, 'python', 'bin', 'python3')
        t.update(ffmpeg=os.path.join(bd, 'bin', 'ffmpeg'), ffprobe=os.path.join(bd, 'bin', 'ffprobe'), libmpv=os.path.join(bd, 'lib', 'libmpv.2.dylib'), python=py)
        t['whisper'] = dict(t.get('whisper') or {}, python=py)
    return t


def fps(spec):
    o = spec['output']
    return o['fps_num'] / o['fps_den']


# ---------- 精確時間（2026-11-06，參考 FilmCraft 整數時基） ----------
# 規則：JSON 檔照舊存人看得懂的秒（float，src_s／in_s 4 位、t_s 3 位），格式不變；
#       但所有加減乘除與比較，先把秒轉成 Fraction（sec_q）或整數幀（sec_to_frames），算完只在寫檔／顯示時轉回 float。
#       幀率一律用分數（fps_q：24000/1001、30000/1001、60000/1001…），不要用 23.976 這種 float 去乘。
#       秒→幀一律 sec_to_frames（Fraction 精確乘、round half-even），同一個時間點在任何腳本算出來的幀數都一樣。
#       兩個秒數相加（例如 src_s＋攝影機偏移）要先各自 sec_q 再相加，最後才 sec_to_frames，不要 float 相加後再 round。
#       FCPXML 的 "N/Ds" 用 frac_str(frames_to_sec(...)) 直接由分數產生。
from fractions import Fraction

TICKS_PER_SEC = 254016000000      # 可被 24／25／30／48／50／60 及 ×1000/1001 整除的整數時基（同 FilmCraft／Premiere ticks）


def FPS_FRAC(num, den=1):
    """幀率分數：FPS_FRAC(24000, 1001)＝23.976…、FPS_FRAC(30)＝30。"""
    return Fraction(int(num), int(den))


def fps_q(x):
    """把各種幀率寫法轉成 Fraction：Fraction 原樣；(num, den)；spec（取 output.fps_num／fps_den）；
    int；float 以 limit_denominator(1001) 還原（29.97002997→30000/1001，23.976→2997/125，建議直接給分數）。"""
    if isinstance(x, Fraction): return x
    if isinstance(x, dict): o = x.get('output', x); return FPS_FRAC(o.get('fps_num', 30), o.get('fps_den', 1))
    if isinstance(x, (tuple, list)): return FPS_FRAC(*x)
    if isinstance(x, int): return Fraction(x)
    return Fraction(float(x)).limit_denominator(1001)


def sec_q(sec):
    """秒 → Fraction（精確）。float 走 Fraction(repr)：0.1 → 1/10 而不是 3602879701896397/36028797018963968；
    字串照十進位或 'N/D' 解析（可帶結尾 s，例如 FCPXML 的 '1001/30000s'）；int／Fraction 原樣。None→0。"""
    if sec is None: return Fraction(0)
    if isinstance(sec, Fraction): return sec
    if isinstance(sec, int): return Fraction(sec)
    if isinstance(sec, str): s = sec.strip(); return Fraction(s[:-1] if s.endswith('s') else s)
    return Fraction(repr(float(sec)))


def sec_to_frames(sec, fps):
    """秒 → 幀（整數）：Fraction 精確相乘後 round half-even（剛好半幀時取偶數幀；各腳本一致）。"""
    return round(sec_q(sec) * fps_q(fps))


def snap_in(a, fps):
    """時間軸時間 → 來源格線上的入點（唯一實作；入點先對齊來源格，fps≤0／未知＝不對齊）。
    reel_render（-ss／EDL）、reel_xml、監視器 overlay_gl.js snapIn（對拍測試 tests/test_snap_in.py）全呼叫它（cm1 §5 H：入點不在格線上時 mpv 取前一格、ffmpeg -ss 取後一格，差 1 格）。"""
    return round(a * fps) / fps if fps and fps > 0 else a


def snap_ss(a, fps):
    """給 ffmpeg -ss／mpv EDL start 的起點＝對齊後的入點 −1/4 來源格（避開浮點邊界：兩邊都取第 N 格）。fps 未知＝原值。"""
    return snap_in(a, fps) - 0.25 / fps if fps and fps > 0 else a


def sec_to_frames_floor(sec, fps):
    """秒 → 幀，無條件捨去（素材長度換幀數：不超出素材用）。"""
    q = sec_q(sec) * fps_q(fps)
    return q.numerator // q.denominator


def frames_to_sec(frames, fps):
    """幀 → 秒（Fraction，精確）。"""
    return Fraction(int(frames)) / fps_q(fps)


# 逐段輸出再串接用的 ffmpeg 輸出選項：段檔只留影像一條軌。素材帶時間碼或章節時，mp4／mov 會多一條從 0 開始的軌，段檔的起點就變成 0；
# 影像第一格其實在 1 格左右（-ss 往前半格讀），串接時不再歸零＝那段整條晚 1 格。沒有時間碼、章節的素材：段檔跟不加時逐位元組相同。
SEG_V_ONLY = ['-write_tmcd', '0', '-map_chapters', '-1', '-sn', '-dn']


def concat_list(segs, frames, fps):
    """逐段檔 → concat demuxer 清單（exportsync 2026-12-17）：每段寫 duration＝累計格數換算的微秒（先累計再取整＝不累積捨入誤差）。
    concat demuxer 沒寫 duration 時用各段容器自己的長度排下一段起點；容器長度會被空白 edit（段第一格 pts≠0）、最後一格長度、B 格 edit list、
    時基捨入影響，某段多算一格＝之後整條往後推一格（小美 4K 訪談 575 段：194 個接點各多一格，片尾影像比聲音慢 8.1 秒）。
    寫死 duration 後第 k 段起點＝前面總格數÷fps，跟容器怎麼記無關（訪談 export_mp4、短片 reel_render 共用）。"""
    q = fps_q(fps); L = []; cum = 0; prev = 0
    for s, n in zip(segs, frames):
        cum += int(n); us = round(Fraction(cum) / q * 1000000)
        L += ["file '%s'" % str(s).replace('\\', '/').replace("'", "'\\''"), 'duration %d.%06d' % divmod(us - prev, 1000000)]; prev = us
    return '\n'.join(L) + '\n'


def _probe_rows(ffprobe, path, sel):
    r = subprocess.run([ffprobe, '-v', 'error'] + sel + ['-of', 'csv=p=0', path], capture_output=True, text=True, encoding='utf-8', errors='replace',
                       **({'creationflags': 0x08000000} if os.name == 'nt' else {}))
    return [l.split(',') for l in r.stdout.splitlines() if l.strip()]


def ts_check(path, fps, ffprobe='ffprobe', expect=None):
    """成片影像時間標記校對（exportsync）：只讀封包（不解碼，4K 一小時約讀一次檔的時間），第 k 格（顯示順序）應在 起點＋k÷fps。
    回 {ok, frames, expect, bad（偏離 >0.1 格的格數）, jumps:[[第幾格, 秒, 偏多少格]]（前 20 個）, njumps, drift（最後一格偏幾格，含 start）, v_s, a_s, av_s（影像−聲音秒）, tb, error}。
    start＝影像第一格比聲音起點晚幾格（沒有聲音＝比 0 秒晚；AAC 開頭約 21 毫秒的預留不算）。
    ok＝格數對（有給 expect）、每格都在格線上（±0.1 格內＝時基捨入）、影像與聲音長度差 ≤ 0.1 秒、起點差不到半格。"""
    out = {'ok': False, 'frames': 0, 'expect': expect, 'bad': 0, 'jumps': [], 'njumps': 0, 'drift': 0.0, 'start': 0.0, 'v_s': None, 'a_s': None, 'av_s': None, 'tb': None, 'error': None}
    try:
        q = fps_q(fps)
        st = _probe_rows(ffprobe, path, ['-show_entries', 'stream=codec_type,time_base,start_time,duration'])
        tbs = [r[1] for r in st if r and r[0] == 'video']
        if not tbs: out['error'] = 'no video'; return out
        tn, td = (int(x) for x in tbs[0].split('/')); out['tb'] = tbs[0]
        a = [r for r in st if r and r[0] == 'audio']
        pk = sorted(int(r[0]) for r in _probe_rows(ffprobe, path, ['-select_streams', 'v:0', '-show_entries', 'packet=pts']) if r and r[0].lstrip('-').isdigit())
        out['frames'] = n = len(pk)
        if not n: out['error'] = 'no packets'; return out
        fd = Fraction(td, tn) / q                                          # 一格幾個 tick（可能不是整數，例 1/90000 配 24000/1001）
        p0 = pk[0]; prev = 0.0; worst = 0.0
        for k, p in enumerate(pk):
            dv = float((p - p0) / fd) - k                                  # 這格偏離格線幾格
            if abs(dv) > 0.1: out['bad'] += 1
            if abs(dv - prev) > 0.5:
                out['njumps'] += 1
                if len(out['jumps']) < 20: out['jumps'].append([k, round(float(k / q), 3), round(dv - prev, 2)])
            prev = dv; worst = max(worst, abs(dv))
        out['v_s'] = round(float((pk[-1] - p0) * Fraction(tn, td)) + float(1 / q), 4)
        try: a0 = float(a[0][2]) if a else 0.0
        except Exception: a0 = 0.0
        out['start'] = round((float(p0 * Fraction(tn, td)) - (0.0 if -0.05 < a0 < 0 else a0)) * float(q), 3)      # 以前只看格與格的間距，整條一起晚看不出來
        out['drift'] = round(prev + out['start'], 3)
        if a:
            try: out['a_s'] = round(float(a[0][3]), 4); out['av_s'] = round(out['v_s'] - out['a_s'], 4)
            except Exception: pass
        out['ok'] = out['bad'] == 0 and (expect is None or n == int(expect)) and (out['av_s'] is None or abs(out['av_s']) <= 0.1) and abs(out['start']) < 0.5
    except Exception as e: out['error'] = str(e)[:200]
    return out


def media_check(spec, proj, sources, ffprobe='ffprobe'):
    """輸出前素材檢查（exportsync）：用到的每台機位幀率 vs 輸出幀率、機位之間不一致、可變幀率（手機）、主聲音取樣率。只讀檔頭＋前 300 個封包，不解碼。
    回 [{k, ...}]：k＝fpsDiff（cam, src, out）｜camMix（fps 清單）｜vfr（cam）｜sr（rate）｜fpsOk（out）；locked＝已剪過（fps 不能改，fps_edit_files）。
    這些都不會讓聲畫不同步（逐段 fps 濾鏡轉固定幀率＋concat_list 精確接）；fpsDiff＝動作略頓，所以只提醒＋建議。"""
    o = spec.get('output') or {}; oq = Fraction(int(o.get('fps_num', 30) or 30), int(o.get('fps_den', 1) or 1))
    out, seen = [], {}
    for src in sources:
        f = os.path.join(media_dir(spec), src) if not os.path.isabs(src) else src
        if f in seen or not os.path.exists(f): continue
        v = video_vfr(f, ffprobe)
        if v is None: continue
        vfr, fq = v; seen[f] = fq
        name = os.path.basename(src)
        if vfr: out.append({'k': 'vfr', 'cam': name, 'src': round(float(fq), 3)})
        if abs(float(fq / oq) - 1) > 0.001: out.append({'k': 'fpsDiff', 'cam': name, 'src': round(float(fq), 3), 'out': round(float(oq), 3)})
    rates = sorted(set(round(float(q), 3) for q in seen.values()))
    if len(rates) > 1: out.append({'k': 'camMix', 'fps': rates, 'out': round(float(oq), 3)})
    try:
        ma = main_audio_src(spec)                                           # 原始檔（main_audio 會產生對齊檔，檢查不該寫檔）
        if ma and os.path.exists(ma):
            a = _probe_rows(ffprobe, ma, ['-select_streams', 'a:0', '-show_entries', 'stream=sample_rate'])
            if a and a[0][0].isdigit() and int(a[0][0]) != 48000: out.append({'k': 'sr', 'rate': int(a[0][0])})
    except Exception: pass
    if seen and not any(x['k'] == 'fpsDiff' for x in out): out.append({'k': 'fpsOk', 'out': round(float(oq), 3)})
    return out


def media_check_text(items, locked=False):
    """media_check 結果 → 輸出記錄用的白話句子（語言檔 ex.234～ex.237）。"""
    L = []
    for x in items:
        if x['k'] == 'fpsDiff': L.append(msg('ex.234') % (x['cam'], x['src'], x['out']) + (msg('ex.243') if locked else msg('ex.244') % x['src']))
        elif x['k'] == 'camMix': L.append(msg('ex.235') % (' / '.join('%g' % v for v in x['fps']), x['out']))
        elif x['k'] == 'vfr': L.append(msg('ex.236') % x['cam'])
        elif x['k'] == 'sr': L.append(msg('ex.237') % x['rate'])
    return L


def ts_fix(path, fps, ffmpeg='ffmpeg', ffprobe='ffprobe', expect=None):
    """無損重標影像時間（exportsync）：只改時間標記、不重新編碼（setts）。第 N 個封包（解碼順序）dts＝原起點＋N 格；
    pts＝新 dts＋原本 pts−dts（B 格重排距離，取整到格）。先寫 <檔>.tsfix.<副檔名>，校對（ts_check）通過才原子替換原檔；沒通過＝刪暫存、原檔不動。
    影像整條比聲音晚（或早）＝先平移回聲音的起點。回 ts_check 結果＋fixed（True＝已替換）。聲音、字幕軌、metadata 原樣複製。"""
    q = fps_q(fps)
    st = _probe_rows(ffprobe, path, ['-select_streams', 'v:0', '-show_entries', 'stream=time_base'])
    tn, td = (int(x) for x in st[0][0].split('/'))
    fd = Fraction(td, tn) / q; F = '%.9f' % float(fd)
    s0 = ts_check(path, fps, ffprobe, expect)['start']; s0 = '%+d' % -round(s0 * float(fd)) if abs(s0) >= 0.5 else ''
    bsf = 'setts=dts=STARTDTS%s+round(N*%s):pts=STARTDTS%s+round((N+round((PTS-DTS)/%s))*%s)' % (s0, F, s0, F, F)
    root, ext = os.path.splitext(path); tmp = root + '.tsfix' + ext
    r = subprocess.run([ffmpeg, '-v', 'error', '-y', '-i', path, '-map', '0', '-map_metadata', '0', '-c', 'copy', '-bsf:v', bsf, '-movflags', '+faststart', tmp],
                       capture_output=True, text=True, encoding='utf-8', errors='replace', **({'creationflags': 0x08000000} if os.name == 'nt' else {}))
    if r.returncode != 0 or not os.path.exists(tmp):
        try: os.remove(tmp)
        except OSError: pass
        return dict(ts_check(path, fps, ffprobe, expect), fixed=False, error=(r.stderr or '')[-300:])
    c = ts_check(tmp, fps, ffprobe, expect)
    if c['ok']:
        os.replace(tmp, path); return dict(c, fixed=True)
    try: os.remove(tmp)
    except OSError: pass
    return dict(c, fixed=False)


def json_s(sec, nd=4):
    """精確秒 → 寫 JSON 的 float：在分數上做 nd 位 round half-even（88.83875 → 88.8388），不受 float 雜訊影響、各腳本一致。"""
    return float(round(sec_q(sec), nd))


def audio_head(src_s, frames, fps):
    """主音訊段的 src_s 可能 <0（時間軸 0＝最早啟動的設備、攝影機比錄音機早開，2026-11-07）：開頭要留空幾幀、之後從錄音機第幾秒起。
    回 (留空幀數, 之後的錄音機秒 Fraction)；src_s ≥ 0 回 (0, src_s)。留空取整往上，所以之後的秒 ≥ 0、聲畫仍精確同步。"""
    import math
    q, fq = sec_q(src_s), fps_q(fps)
    if q >= 0: return 0, q
    k = min(int(frames), math.ceil(-q * fq))
    return k, q + frames_to_sec(k, fq)


def frames_to_float(frames, fps, nd=None):
    """幀 → 秒（float，只在寫 JSON／顯示時用）；nd＝小數位數（同 json_s 的精確 round）。"""
    q = frames_to_sec(frames, fps)
    return json_s(q, nd) if nd is not None else float(q)


def rescale_frames(frames, from_fps, to_fps):
    """不同幀率之間換幀數（例如素材 59.94 → 序列 29.97）：先成精確秒再 round half-even。"""
    return round(Fraction(int(frames)) / fps_q(from_fps) * fps_q(to_fps))


def sec_to_tick(sec):
    """秒 → 整數 tick（每秒 TICKS_PER_SEC）；對齊幀的時間一定是整數，否則四捨五入到最近 tick。"""
    return round(sec_q(sec) * TICKS_PER_SEC)


def tick_to_sec(tick):
    return Fraction(int(tick), TICKS_PER_SEC)


def frac_str(q, unit='s'):
    """Fraction 秒 → FCPXML 時間字串：'1001/30000s'、整數秒 '5s'、0 → '0s'。"""
    q = sec_q(q)
    return ('%d%s' % (q.numerator, unit)) if q.denominator == 1 else ('%d/%d%s' % (q.numerator, q.denominator, unit))


def fmt_tc(frames, fps, sep=':'):
    """幀 → 非丟幀時間碼 HH:MM:SS:FF（每秒幀數＝round(fps)，29.97→30、23.976→24；負數前面加 -）。"""
    n = int(frames); tb = round(fps_q(fps)); neg = n < 0; n = abs(n)
    ff = n % tb; s = n // tb
    return '%s%02d%s%02d%s%02d%s%02d' % ('-' if neg else '', s // 3600, sep, s // 60 % 60, sep, s % 60, sep, ff)


# ---- 相機原生時間碼（W8／盤點 3.5）----
# Sony XAVC MP4 沒有 QuickTime tmcd 軌：TC 在 rtmd（Timed Metadata）軌的 timecode 標籤、檔內 NonRealTimeMeta XML（nrtm）、或旁邊的 <檔名>M01.XML。
# 用途：多機位對位的參考／備援（av_sync）、Premiere XML 的 <file><timecode>。FCPXML asset start 仍只認 tmcd（2026-11-12 fcprelink：FCP 讀不到 Sony MP4 的 TC）。
def tc_parse(tc, tb):
    """'HH:MM:SS:FF'（丟幀用 ';'）→ 幀數（每秒 tb 幀計數；丟幀照 SMPTE 扣幀）；格式不對回 None。"""
    m = re.match(r'^(\d{1,2})[:;.](\d{2})[:;.](\d{2})([:;.])(\d{2})$', str(tc or '').strip())
    if not m or not tb: return None
    hh, mm, ss, ff = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(5))
    if ff >= tb or ss > 59 or mm > 59: return None
    n = ((hh * 60 + mm) * 60 + ss) * tb + ff
    if m.group(4) == ';' and tb in (30, 60):                         # 丟幀：每分鐘扣 2（60p 扣 4）格，逢 10 分不扣
        d = tb // 15; tm = hh * 60 + mm; n -= d * (tm - tm // 10)
    return n


def _ltc_value(v):
    """NonRealTimeMeta LtcChange value（8 位十六進位，順序 FF SS MM HH，BCD，高位元是旗標）→ 'HH:MM:SS:FF'、是否丟幀。"""
    v = str(v or '')
    if not re.match(r'^[0-9A-Fa-f]{8}$', v): return None, False
    b = [int(v[i:i + 2], 16) for i in (0, 2, 4, 6)]
    bcd = lambda x: (x >> 4) * 10 + (x & 0x0F)
    ff, ss, mm, hh = bcd(b[0] & 0x3F), bcd(b[1] & 0x7F), bcd(b[2] & 0x7F), bcd(b[3] & 0x3F)
    return '%02d:%02d:%02d:%02d' % (hh, mm, ss, ff), bool(b[0] & 0x40)


def _nrtm_tc(xml):
    m = re.search(r'<LtcChangeTable\b([^>]*)>(.*?)</LtcChangeTable>', xml, re.S)
    if not m: return None
    fps_ = re.search(r'tcFps="(\d+)"', m.group(1))
    ch = re.search(r'<LtcChange\b[^>]*frameCount="0"[^>]*value="([0-9A-Fa-f]{8})"', m.group(2)) or re.search(r'<LtcChange\b[^>]*value="([0-9A-Fa-f]{8})"', m.group(2))
    if not (fps_ and ch): return None
    tc, df = _ltc_value(ch.group(1))
    return (tc[:8] + ';' + tc[9:] if df else tc), int(fps_.group(1))


def media_tc(path, ffprobe=None, scan_mb=16):
    """素材的起始時間碼 → {tc, frames（tb 計數）, tb（時間碼每秒幀數）, fps（影像幀率 Fraction 或 None）, src, tmcd} 或 None（讀不到不報錯）。
    來源順序：ffprobe 標籤（tmcd 軌／rtmd 軌／format）→ 旁邊的 <檔名>M01.XML → 檔內 NonRealTimeMeta（頭尾各 scan_mb MB）。只讀不寫。"""
    if not path or not os.path.isfile(path): return None
    fp = ffprobe or load_tools().get('ffprobe', 'ffprobe')
    st, fmt = [], {}
    try:
        r = subprocess.run([fp, '-v', 'error', '-show_entries', 'stream=codec_type,codec_tag_string,r_frame_rate:stream_tags=timecode:format_tags=timecode', '-of', 'json', path],
                           capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=60)
        j = json.loads(r.stdout or '{}'); st, fmt = j.get('streams') or [], j.get('format') or {}
    except Exception:
        pass
    vfps = None
    for s_ in st:
        if s_.get('codec_type') == 'video' and '/' in str(s_.get('r_frame_rate') or ''):
            n_, d_ = [int(x) for x in s_['r_frame_rate'].split('/')]
            if n_ and d_: vfps = Fraction(n_, d_); break
    tmcd = any(s_.get('codec_tag_string') == 'tmcd' for s_ in st)
    tc, src, tb = None, '', None
    for s_ in sorted(st, key=lambda s_: s_.get('codec_tag_string') != 'tmcd'):          # tmcd 優先，其次 rtmd／其他軌
        t_ = (s_.get('tags') or {}).get('timecode')
        if t_: tc, src = t_, ('tmcd' if s_.get('codec_tag_string') == 'tmcd' else (s_.get('codec_tag_string') or 'stream')); break
    if not tc and (fmt.get('tags') or {}).get('timecode'): tc, src = fmt['tags']['timecode'], 'format'
    if not tc:
        base = os.path.splitext(path)[0]
        for side in (base + 'M01.XML', base + 'M01.xml'):
            if os.path.isfile(side):
                try:
                    with open(side, encoding='utf-8', errors='replace') as h: x = _nrtm_tc(h.read())
                except OSError: x = None
                if x: tc, tb, src = x[0], x[1], 'm01'; break
    if not tc:
        try:
            sz = os.path.getsize(path); n = scan_mb * 1024 * 1024
            with open(path, 'rb') as h:
                for off in sorted({0, max(0, sz - n)}):
                    h.seek(off); b = h.read(n); i = b.find(b'<NonRealTimeMeta')
                    if i >= 0:
                        x = _nrtm_tc(b[i:b.find(b'</NonRealTimeMeta>', i) + 20].decode('utf-8', 'replace'))
                        if x: tc, tb, src = x[0], x[1], 'nrtm'; break
        except OSError:
            pass
    if not tc: return None
    tb = tb or (round(vfps) if vfps else None)
    fr_ = tc_parse(tc, tb)
    if fr_ is None: return None
    return {'tc': tc, 'frames': fr_, 'tb': tb, 'fps': vfps, 'src': src, 'tmcd': tmcd}


def tc_seconds(t):
    """media_tc 結果 → 起始時間碼代表的「實際經過秒數」（Fraction）：非丟幀 NTSC（23.976／29.97 用 24／30 計數）乘 1001/1000；丟幀已扣幀，也乘 1001/1000。"""
    if not t: return None
    f, tb = t.get('fps'), t['tb']
    ntsc = f is not None and f.denominator == 1001 and round(f) == tb
    return Fraction(t['frames'], tb) * (Fraction(1001, 1000) if ntsc else 1)


def tc_jam(offs, tcs, tol=0.1):
    """多機 TC 是否同步（jam）＋用 TC 補聲音對不上的機位。offs＝{機位: 聲音量到的偏移秒，不可靠＝None}；tcs＝{機位: tc_seconds}。
    檔頭的錄音機時間＝−偏移 → TC 有同步時「TC 起點差」＝「偏移差的相反」。回傳 (jammed True/False/None（可靠的不到 2 台）, 最大誤差秒, {不可靠機位: TC 推得偏移})。"""
    day = 86400
    def d(a, b):
        x = float(tcs[a] - tcs[b]) % day
        return x - day if x > day / 2 else x
    good = [n for n in offs if n in tcs and offs[n] is not None]
    if len(good) < 2: return None, None, {}
    b0 = good[0]
    err = max(abs(d(n, b0) - (offs[b0] - offs[n])) for n in good[1:])
    if err > tol: return False, err, {}
    return True, err, {n: round(offs[b0] - d(n, b0), 3) for n in offs if n in tcs and offs[n] is None}


def media_dir(spec):
    d = (spec.get('media') or {}).get('dir') or ''                   # 只用「開啟單一檔案」加素材的專案：media.dir 空、檔案都在 media.extra（完整路徑，os.path.join 會直接用它）
    return (d.get(platform_key()) or '') if isinstance(d, dict) else d


def source_path(spec, item):
    """item 為窗口或剪輯清單的一段，用 source（相對於 media.dir）；舊資料用 chapter＋media.file_pattern。"""
    src = item.get('source')
    if not src:
        src = spec['media']['file_pattern'].format(chapter=item['chapter'])
    return os.path.join(media_dir(spec), src)


def thumb_size(spec, long_side=960):
    w, h = spec['output']['width'], spec['output']['height']
    if w >= h:
        tw, th = long_side, round(long_side * h / w)
    else:
        th, tw = long_side, round(long_side * w / h)
    return tw - tw % 2, th - th % 2


def crop_filter(spec):
    """把任意尺寸的來源，置中裁成輸出的長寬比（例如 4K 橫向 → 9:16）。"""
    r = spec['output']['width'] / spec['output']['height']
    return "crop='if(gte(iw/ih,%.6f),ih*%.6f,iw)':'if(gte(iw/ih,%.6f),ih,iw/%.6f)'" % (r, r, r, r)


def thumb_vf(spec):
    tw, th = thumb_size(spec)
    return '%s,scale=%d:%d' % (crop_filter(spec), tw, th)


def mode(spec):
    """剪輯目標：'reel'（REEL 短片）或 'talk'（訪談長片）；專案設定「剪輯目標」選項，寫在專案檔的 mode。"""
    return 'talk' if '訪談' in str(spec.get('mode', '')) else 'reel'


# ---------- 標記顏色（預覽頁、FCPXML、Premiere XML 共用一套；2026-11-03 作者：標記顏色要跟剪輯軟體連動） ----------
# 只用 FCP 能表達的四色：紅＝待處理（to-do）、藍＝一般提醒、綠＝已確認（completed）、橘＝章節（chapter-marker）
MARKER_COLORS = {
    'red':    {'hex': '#d9534f', 'name': '紅', 'ppro': 4281740498},   # Premiere XML <pproColor>：ABGR 整數（紅色值見 OpenTimelineIO 文件；其他三色依同規則換算，待 Premiere 實測）
    'blue':   {'hex': '#4a90d9', 'name': '藍', 'ppro': 0xFFD9904A},
    'green':  {'hex': '#3fa65a', 'name': '綠', 'ppro': 0xFF5AA63F},
    'orange': {'hex': '#e8912d', 'name': '橘', 'ppro': 0xFF2D91E8},
}
MARKER_KIND_NAME = {'cut_not_at_pause': '換鏡頭不在停頓', 'overlap': '同時說話', 'long_close_up': '特寫太久', 'long_silence': '長時間沒人說話', 'long_wide': '全景太久', 'jump_cut': '跳接', 'chapter': '章節', 'sync_unsure': '對齊未確認'}   # 標記種類白話名（2026-11-05 作者；preview.html MARK_KIND 同一份）
MARKER_KIND_COLOR = {'jump_cut': 'red', 'overlap': 'red', 'cut_not_at_pause': 'blue', 'long_close_up': 'blue', 'long_wide': 'blue', 'long_silence': 'blue', 'chapter': 'orange', 'sync_unsure': 'red'}


def marker_color(m):
    """標記的顏色鍵：使用者在預覽頁標「已確認」＝green；有自己的 color 就用；否則依種類。"""
    if m.get('done'): return 'green'
    c = m.get('color')
    return c if c in MARKER_COLORS else MARKER_KIND_COLOR.get(m.get('kind', ''), 'blue')


def marker_key(m):
    """標記在 marker_state.json 裡的鍵（種類＋時間軸秒取到 0.1 秒）"""
    return '%s@%.1f' % (m.get('kind', ''), float(m.get('t_s', 0)))


def apply_marker_state(proj, markers):
    """把預覽頁存的「已確認」狀態（speaker_switch/marker_state.json）套到標記上，回傳新清單。"""
    p = os.path.join(proj, 'speaker_switch', 'marker_state.json')
    st = load_json(p) if os.path.exists(p) else {}
    out = []
    for m in markers or []:
        mm = dict(m)
        if st.get(marker_key(m), {}).get('done'): mm['done'] = True
        mm['color'] = marker_color(mm)
        out.append(mm)
    return out


def cam_groups(pc):
    """特寫機位分組（2026-11-04）：同一個攝影機檔可以拍多位講話者（例如 A 機畫面裡同時有講話者2＋講話者3）。
    資料格式不變：每位講話者的 podcast.speakers[].camera 指到同一個檔＝共用，偏移 camera_offset_s 同一台共用（取第一位的）。
    回傳 [{key, label, source, offset_s, speakers}]（依講話者順序、每個檔一筆，全景不在內）；key＝第一位講話者名（剪輯清單的 camera 欄、
    proxies.json 的 key、軌道 key 都用它，舊專案一人一台時跟以前完全一樣），label＝「講話者2＋講話者3」（介面、軌道名稱用）。
    沒有指定講話者、但已經對好時的相機排在最後，speakers 是空的（free_cams）。"""
    out, by = [], {}
    for sp in (pc or {}).get('speakers') or []:
        cam = sp.get('camera')
        if not cam: continue
        if cam in by:
            by[cam]['speakers'].append(sp['name']); by[cam]['label'] = '＋'.join(by[cam]['speakers']); continue
        g = {'key': sp['name'], 'label': sp['name'], 'source': cam, 'offset_s': float(sp.get('camera_offset_s') or 0), 'drift_ppm': float(sp.get('camera_drift_ppm') or 0), 'speakers': [sp['name']]}
        by[cam] = g; out.append(g)
    for c in free_cams(pc):
        if c.get('offset_s') is None: continue                                # 還沒對時（位置不明）的先不上時間軸
        g = {'key': c['key'], 'label': os.path.basename(c['file']), 'source': c['file'], 'offset_s': float(c['offset_s']), 'drift_ppm': float(c.get('drift_ppm') or 0), 'speakers': []}
        by[c['file']] = g; out.append(g)
    return out


def free_cams(pc):
    """沒有指定講話者的相機（例如第 4 台）：podcast.cameras[] 沒有 role、又不是全景或誰的特寫 → [{file, offset_s, drift_ppm, key}]。
    -77 g1：對完時就跟其他機位一樣上時間軸，也當替補（以前默默不見）。key＝'cam:<檔名>'（同 cam_thumbs／代理檔清單）；兩支同名＝用相對路徑。"""
    pc = pc or {}; used = {s.get('camera') for s in pc.get('speakers') or []} | {(pc.get('wide') or {}).get('camera')}; out = []
    for c in pc.get('cameras') or []:
        if isinstance(c, dict) and c.get('file') and not c.get('role') and c['file'] not in used: used.add(c['file']); out.append(dict(c))
    names = [os.path.basename(c['file']) for c in out]
    for c, n in zip(out, names): c['key'] = 'cam:' + (n if names.count(n) == 1 else c['file'])
    return out


# ---- 對齊沒把握的機位（-77 不卡住：研究_混亂素材 §2.3／§2.7）----
# podcast.sync_unsure {鍵: {file, level:'mid'|'low'|'none', by, offset_s, why, candidates, confirmed}}；sync_src=='guess'＝後備排的；
# podcast.sync_fix {鍵: {mode:'ignore'}}＝使用者選忽略。紅（low／none）與忽略的機位：自動化（切機位、機位判斷）不用它；黃（mid）照用。手動選用不擋。
SYNC_RED = ('low', 'none')        # podcast.sync_unsure[].level：這兩級＝位置只是先排的，自動切機位／機位判斷不用；mid（黃）照用
def _cam_path(f): return str(f or '').replace('\\', '/')


def unsure_cams(pc):
    """自動化不該用的攝影機檔（路徑一律正斜線）"""
    pc = pc or {}
    w = pc.get('wide') or {}
    sps = pc.get('speakers') or []
    more = [c for c in pc.get('cameras') or [] if isinstance(c, dict) and c.get('role') == 'more' and c.get('file')]
    out = {_cam_path(u.get('file')) for k, u in (pc.get('sync_unsure') or {}).items()
           if k != 'main_audio' and not k.startswith('src:') and isinstance(u, dict) and u.get('file') and u.get('level') in SYNC_RED and not u.get('confirmed')}
    out |= {_cam_path(x.get('camera')) for x in sps + [w] if x.get('camera') and x.get('sync_src') == 'guess'}
    out |= {_cam_path(c.get('file')) for c in pc.get('cameras') or [] if isinstance(c, dict) and c.get('file') and c.get('sync_src') == 'guess'}
    for k, v in (pc.get('sync_fix') or {}).items():
        if not (isinstance(v, dict) and v.get('mode') == 'ignore'): continue
        if k == 'wide': out.add(_cam_path(w.get('camera')))
        elif k.startswith('續錄 '):                                  # 鍵＝「續錄 <檔名>」，同名時＝「續錄 <相對路徑>」（av_sync）
            n = _cam_path(k[3:]); hit = [c for c in more if _cam_path(c['file']) == n] or [c for c in more if _cam_path(c['file']).rsplit('/', 1)[-1] == n][:1]
            out |= {_cam_path(c['file']) for c in hit}
        elif k.startswith('cam:'): out |= {_cam_path(c['file']) for c in free_cams(pc) if c['key'] == k}      # 沒指定給人的相機
        else: out |= {_cam_path(x.get('camera')) for x in sps if x.get('name') == k}
    out.discard('')
    return out


def cam_unsure(pc, f):
    """攝影機檔 f 是不是「自動化不該用」"""
    return bool(f) and _cam_path(f) in unsure_cams(pc)


def auto_avoid(pc):
    """切機位要避開的檔。每一台主機位都沒把握＝沒有別的可換 → 回空（照用，不把整支變黑畫面）；標記照樣有。"""
    bad = unsure_cams(pc)
    mains = [x.get('camera') for x in ((pc or {}).get('speakers') or []) + [(pc or {}).get('wide') or {}] if x.get('camera')]
    return bad if any(_cam_path(m) not in bad for m in mains) else set()


# ---- 攝影機時鐘漂移（2026-11-11 作者：98 分鐘漂 0.2 秒，後半段口型差 5 格）----
# 攝影機時間 = 錄音機時間 + off_at(offset_s, drift_ppm, 錄音機時間)；offset_s＝錄音機 0 秒時的偏移（擬合截距），drift_ppm＝每百萬秒多走幾秒。
# 欄位：podcast.speakers[].camera_drift_ppm、podcast.wide.drift_ppm、podcast.cameras[].drift_ppm（av_sync 量；沒量到／不可靠＝0＝跟以前完全一樣）。
# 用法：每個片段取「片段中點」的偏移當常數（一段 7 秒在 37ppm 只差 0.1 毫秒）；超過 drift_chunk_s 的長片段由 apply_cuts 切開。
def cam_sync(pc, source):
    '''攝影機檔 → (offset_s, drift_ppm)：先找講話者（同一台取第一位），再全景，再 cameras[]；都沒有＝(0, 0)'''
    pc = pc or {}
    for sp in pc.get('speakers') or []:
        if source and sp.get('camera') == source: return float(sp.get('camera_offset_s') or 0), float(sp.get('camera_drift_ppm') or 0)
    w = pc.get('wide') or {}
    if source and w.get('camera') == source: return float(w.get('offset_s') or 0), float(w.get('drift_ppm') or 0)
    for c in pc.get('cameras') or []:
        if isinstance(c, dict) and source and c.get('file') == source: return float(c.get('offset_s') or 0), float(c.get('drift_ppm') or 0)
    return 0.0, 0.0


CLOCK_CROSS_MAX_S = 1800.0        # 用「別台」的時鐘推位置時，離已知素材超過這麼多＝時鐘沒對過（最小的時區差就是 30 分鐘），不採用


def guess_pos(f, chain, got, ct, dur, span):
    """聲音對不上的檔 f 先排在哪：回 (offset_s, by)。攝影機時間＝錄音機時間＋offset → 開錄時刻＝−offset。
    chain＝同一台的檔（檔名順序，含 f）；got＝{檔: 已知偏移}；ct＝{檔: 拍攝時間或 None}；dur＝{檔: 秒}；span＝(錄音機起, 迄)。
    順序：同一台的拍攝時間差（clock_same）→ 別台的拍攝時間（clock_cross）→ 檔名順序接續（name）→ 開頭（head）。
    同一台的檔不能重疊、順序要跟檔名一致，不過就往下一級。離其他素材有空白的靠上去（所有設備都沒在錄的空檔不留）。"""
    D = lambda x: float(dur.get(x) or 0); i = chain.index(f); st = {x: -float(o) for x, o in got.items()}
    lo = min([span[0]] + list(st.values())); hi = max([span[1]] + [t + D(x) for x, t in st.items()])
    fits = lambda t: all(st[x] + D(x) <= t + 0.5 for x in chain[:i] if x in st) and all(t + D(f) <= st[x] + 0.5 for x in chain[i + 1:] if x in st)
    snug = lambda t: hi if t > hi else lo - D(f) if t + D(f) < lo else t
    sec = lambda a, b: (ct[a] - ct[b]).total_seconds()
    mine = [x for x in chain if x in st and ct.get(x)]
    if ct.get(f) and mine:
        x = min(mine, key=lambda x: abs(chain.index(x) - i)); t = snug(st[x] + sec(f, x))
        if fits(t): return round(-t, 3), 'clock_same'
    est = sorted(st[x] + sec(f, x) for x in st if ct.get(x) and x not in chain) if ct.get(f) else []
    if est:
        t = est[len(est) // 2] if len(est) % 2 else (est[len(est) // 2 - 1] + est[len(est) // 2]) / 2
        if lo - CLOCK_CROSS_MAX_S <= t + D(f) and t <= hi + CLOCK_CROSS_MAX_S and fits(snug(t)): return round(-snug(t), 3), 'clock_cross'
    pre = [x for x in chain[:i] if x in st]; nxt = [x for x in chain[i + 1:] if x in st]
    if pre or nxt:
        t = st[pre[-1]] + D(pre[-1]) if pre else st[nxt[0]] - D(f)
        if fits(t): return round(-t, 3), 'name'
    return 0.0, 'head'


def cam_order(wide, groups, has_proxy):
    """機位順序＝訪談數字鍵／四格的順序（按 1＝第一台）：有代理檔＝特寫在前、全景最後；沒有＝全景在前。
    訪談頁 D.cams（edl_build）與正片影像軌 V1…（reel_data.cam_tracks，vmulti）共用這一份——兩邊同一個數字＝同一台。"""
    return list(groups) + list(wide) if has_proxy else list(wide) + list(groups)


def cam_more(pc):
    """who104 #8：同一台攝影機中途停錄又續錄＝多個檔。續錄段記在 podcast.cameras[]：{file, offset_s, drift_ppm, role:'more', of:<主檔>}
    （主檔＝這台攝影機的第一個檔，也是 speakers[].camera／wide.camera 寫的那個；機位 key、軌道都跟著主檔）。回 {主檔: [續錄段…]}（依開始時間排）。"""
    out = {}
    for c in (pc or {}).get('cameras') or []:
        if isinstance(c, dict) and c.get('role') == 'more' and c.get('of') and c.get('file'): out.setdefault(c['of'], []).append(c)
    for v in out.values(): v.sort(key=lambda c: (c.get('offset_s') is None, -float(c.get('offset_s') or 0)))   # ivp4：還沒量到偏移（剛接上）的段排最後、照清單順序
    return out


def lane_parts(pc, main, src_s, n, fq, dur_of):
    """who104 #8（作者：續錄放在同一條軌／同一個角度，中間 gap）：交棒檔某台攝影機的軌上、這一段（錄音機秒 src_s 起 n 格）要放哪些檔。
    回 [(段內起格, 格數, 檔)]；沒有續錄＝[(0, n, main)]。停錄空檔仍回主檔（交棒檔照「超出素材」留空＝gap），其他軌不受影響。"""
    if not cam_more(pc).get(main): return [(0, n, main)]
    ra = float(src_s); rb = ra + float(frames_to_sec(n, fq)); out = []; done = 0
    ps = seg_pieces(pc, main, ra, rb, dur_of)
    for k, (x, y, f) in enumerate(ps):
        m = n - done if k == len(ps) - 1 else join_frame(y, ra, fq) - done
        if m > 0: out.append((done, m, f)); done += m
    return out


# ---- 相機自動分檔的接點（77-g2，2026-12-23）----
# 相機錄久了自動切成下一個檔（中間沒有停）：第一個檔的結尾、第二個檔的開頭通常不在時間軸的格線上，兩個檔的長度也常差一小段聲音（AAC 一包 21 毫秒）。
# 「一格要完整落在檔案裡才算有畫面」會讓接點那 1～2 格兩邊都不算有 → 閃 1 格黑或別台畫面。規則（剪輯清單、三種交棒、整支 MP4、預覽共用）：
#   ① 接點落在哪一格＝四捨五入（join_frame）：每一格用離它最近的那格畫面，跟其他片段的取整一樣，誤差不超過半格；對時結果（偏移）完全不動。
#   ② 兩個檔之間真的有縫（不到 SPLIT_GAP_S）時，縫裡那幾格重複第一個檔的最後幾格畫面（lane_media 的 a），不移動前後任何一段。
SPLIT_GAP_S = 0.05               # 同一台前後兩個檔差這麼短＝自動分檔（按停再重開至少零點幾秒）；60 格時間軸上最多 3 格，整支 MP4 的補格（tpad）剛好夠
SPLIT_HOLD = 4                   # 一個接點最多補幾格；更多＝資料不對，照舊留空讓檢查擋


def join_frame(t, t0, fps):
    """錄音機秒 t 的接點，在「第 0 格＝錄音機秒 t0」的格線上是第幾格：第一個離後面那個檔開頭不到半格的格子（剛好半格＝給後面那個檔）。"""
    return math.ceil((float(t) - float(t0)) * float(fps_q(fps)) - 0.5 - 1e-6)


def cam_span(off, ppm, dur):
    """攝影機檔在錄音機時間上的 (開頭, 結尾)；時鐘有漂移就照漂移換算（以前直接用 −offset：相機晚一小時的檔、40ppm＝差 0.14 秒＝3 格）。沒漂移＝跟以前一樣。"""
    return rec_of_cam(off, ppm, 0.0), rec_of_cam(off, ppm, dur)


def split_joins(pc, main, dur_of):
    """一台攝影機各檔的分檔接點：{檔: (開頭接點, 結尾接點)}（錄音機秒；不是接點＝None）。沒有續錄檔＝{}。"""
    if not cam_more(pc).get(main): return {}
    cv = cam_cover(pc, main, cam_sync(pc, main)[0], dur_of); out = {}
    for x, y in zip(cv, cv[1:]):
        if x[1] != y[0] or x[2] == y[2]: continue
        out[x[2]] = (out.get(x[2], (None, None))[0], y[0]); out[y[2]] = (y[0], out.get(y[2], (None, None))[1])
    return out


def video_frames(path, fps, ffprobe='ffprobe'):
    """影像軌自己有幾格（以 fps 計，捨去）；讀不到影像軌長度＝用整個檔的。檔長（format）常是聲音比較長，拿來當畫面長度會多 1 格沒有畫面。"""
    d = None
    for sel in (['-select_streams', 'v:0', '-show_entries', 'stream=duration'], ['-show_entries', 'format=duration']):
        try: d = float(_probe_rows(ffprobe, path, sel)[0][0]); break
        except (IndexError, ValueError): pass
    return int(d * float(fps_q(fps)) + 0.02) if d else 0


def intro_frames(path, fps, ffprobe='ffprobe'):
    """片頭佔幾格（輸出 MP4、三種交棒檔、交棒檢查共用，不能各算各的）：看畫面那條軌，不看整支檔——聲音比畫面長時檔長會多算，輸出就少那幾格。
    沒寫軌道長度的檔（MKV、WebM）讀封包量；聲音沒有比較長＝檔長，跟以前同一個數字。"""
    def ask(*sel):
        try: return _probe_rows(ffprobe, path, list(sel))
        except Exception: return []
    def num(rows, k=0):
        try: return float(rows[0][k])
        except (IndexError, ValueError): return 0.0
    whole = num(ask('-show_entries', 'format=duration')); d = num(ask('-select_streams', 'v:0', '-show_entries', 'stream=duration'))
    if d <= 0:
        pk = []
        for r in ask('-select_streams', 'v:0', '-show_entries', 'packet=pts_time,duration_time,flags'):
            try: t = float(r[0])
            except ValueError: continue
            try: n = float(r[1])
            except (IndexError, ValueError): n = 0.0
            if 'D' not in r[-1]: pk.append((t, t + n))                    # D＝剪掉不顯示的格
        if pk:
            ts = sorted(t for t, _ in pk); gap = (ts[-1] - ts[0]) / (len(ts) - 1) if len(ts) > 1 else 0.0      # 封包沒寫長度＝用平均間隔當最後一格的長度
            d = max(max(e for _, e in pk), ts[-1] + gap if all(e == t for t, e in pk) else 0.0) - ts[0]
    return sec_to_frames(d if 0 < d < whole - 0.002 or whole <= 0 else whole, fps)


def lane_media(pc, main, src_s, n, fq, dur_of, vid_of, want=None):
    """lane_parts ＋ 分檔接點的處理，三種交棒共用：[(段內起格, 格數, 檔, a)]。a＝None：照原本的算法取入點；
    a＝整數：接點那一段，入點就是素材第 a 格（保證在畫面範圍內）。vid_of(檔)＝(影像格數, 素材幀率)，只有碰到接點才會問。
    want＝這一段剪輯清單選的檔：src_s 存 4 位小數，接點剛好卡在半格時可能跟清單差 1 格，以清單為準（不然那 1 格被當成沒選中＝黑）。"""
    ps = lane_parts(pc, main, src_s, n, fq, dur_of); J = split_joins(pc, main, dur_of)
    if not J: return [(po, pn, f, None) for po, pn, f in ps]
    if want and len(ps) > 1:
        if ps[0][1] == 1 and ps[0][2] != want and ps[1][2] == want: ps = [(ps[0][0], 1 + ps[1][1], want)] + ps[2:]
        elif ps[-1][1] == 1 and ps[-1][2] != want and ps[-2][2] == want: ps = ps[:-2] + [(ps[-2][0], ps[-2][1] + 1, want)]
    elif want and n == 1 and want in J and ps[0][2] in J: ps = [(0, 1, want)]
    out = []
    for po, pn, f in ps:
        head, tail = J.get(f, (None, None)); plain = (po, pn, f, None)
        if head is None and tail is None: out.append(plain); continue
        N, sf = vid_of(f); q = fps_q(sf) / fps_q(fq); off, ppm = cam_sync(pc, f); s = sec_q(src_s) + frames_to_sec(po, fq)
        p = s + sec_q(clip_off(off, ppm, s, pn, fq)); a = a0 = sec_to_frames(p, sf)
        if head is not None and a < 0 and p * fps_q(fq) > -1: a = 0
        if a < 0: out.append(plain); continue
        have = max(0, int((N - a) / q)); short = pn - have                # 這個檔的畫面還夠幾格
        if tail is None or short <= 0: out.append(plain if a == a0 else (po, pn, f, a)); continue
        if short > SPLIT_HOLD: out.append(plain); continue
        if have: out.append((po, have, f, a))
        out.append((po + have, short, f, max(0, N - math.ceil(short * q))))
    return out


def more_main(pc, f):
    """續錄段檔 → 主檔；不是續錄段回 f 自己"""
    for c in (pc or {}).get('cameras') or []:
        if isinstance(c, dict) and c.get('role') == 'more' and c.get('file') == f and c.get('of'): return c['of']
    return f


def seg_pieces(pc, src, a, b, dur_of):
    """who104 #8：錄音機秒 [a, b) 這段要用主檔 src 的畫面 → 依續錄段切開：[(起, 止, 檔)]。
    檔 f 涵蓋錄音機時間 [−offset_f, −offset_f＋長度_f)；續錄段涵蓋的部分用續錄段（後開始的優先），其他照舊用主檔
    （主檔停錄之後、續錄之前的空檔仍給主檔，交給「機位檔尾」換別台／黑畫面）。dur_of(檔)＝檔長秒（None＝不知道，當無限長）。
    偏移還沒量到（offset_s 空值：沒對時／對時失敗／使用者忽略）的續錄段位置不明，不蓋任何畫面（ivp1；以前當 0＝蓋掉主檔開頭）。"""
    more = cam_more(pc).get(src) if src else None
    if not more or b <= a: return [(a, b, src)]
    cov = []
    for c in more:
        if c.get('offset_s') is None: continue
        L = dur_of(c['file']); st, en = cam_span(float(c['offset_s']), float(c.get('drift_ppm') or 0), L or 0.0); cov.append((st, en if L else float('inf'), c['file']))
    pts = sorted({a, b} | {x for st, en, _ in cov for x in (st, en) if a < x < b})
    out = []
    for x, y in zip(pts, pts[1:]):
        m = (x + y) / 2; f = next((fl for st, en, fl in sorted(cov, key=lambda t: -t[0]) if st <= m < en), src)
        if out and out[-1][2] == f and out[-1][1] == x: out[-1] = (out[-1][0], y, f)
        else: out.append((x, y, f))
    return out


def cam_cover(pc, src, off, dur_of):
    """ivp1：一台攝影機（主檔 src、偏移 off）在錄音機時間上實際有畫面的範圍：[(起, 止, 檔, 該檔偏移)]，依時間排、互不重疊，停錄空檔不列。
    續錄段只算偏移已量到、讀得到長度的；重疊處用續錄段（同 seg_pieces）。dur_of(檔)＝檔長秒（0／None＝讀不到）。
    前後兩個檔差不到 SPLIT_GAP_S＝自動分檔：前一段的「止」接到後一段的「起」（兩個數字相等＝接點），不留縫。"""
    iv = []
    for f, o in [(src, float(off or 0))] + [(c['file'], c.get('offset_s')) for c in cam_more(pc).get(src) or []]:
        L = dur_of(f) if o is not None else None
        if L: iv.append(cam_span(float(o), cam_sync(pc, f)[1], L) + (f, float(o)))
    pts = sorted({x for st, en, _, _ in iv for x in (st, en)}); out = []
    for x, y in zip(pts, pts[1:]):
        m = (x + y) / 2; hit = [v for v in iv if v[0] <= m < v[1]]
        if not hit: continue
        v = next((v for v in sorted(hit, key=lambda t: -t[0]) if v[2] != src), hit[0])
        if out and out[-1][2] == v[2] and out[-1][1] == x: out[-1] = (out[-1][0], y, v[2], v[3])
        else:
            if out and out[-1][2] != v[2] and 0 < x - out[-1][1] <= SPLIT_GAP_S: out[-1] = (out[-1][0], x) + out[-1][2:]
            out.append((x, y, v[2], v[3]))
    return out


def cover_frames(cv, t0, fps):
    """cam_cover 的每一段在「第 0 格＝錄音機秒 t0」的格線上是第幾格到第幾格（不含）：真的開機／停錄＝整格都在檔內才算；分檔接點＝join_frame，前後相接不留空格。"""
    q = float(fps_q(fps)); out = []
    for i, (x, y, f, o) in enumerate(cv):
        a = join_frame(x, t0, fps) if i and cv[i - 1][1] == x else math.ceil((x - t0) * q - 1e-6)
        b = join_frame(y, t0, fps) if i + 1 < len(cv) and cv[i + 1][0] == y else math.floor((y - t0) * q + 1e-6)
        out.append((a, b, f, o))
    return out


# ---- f6join（2026-12-01）：續錄檔／分軌判斷（廠牌中立；規則＝knowledge/多軌錄音辨識規則.md §1～§6＋2026-12-01 作者「斷掉重開依時間碼銜接、中間留空」）----
# 相機（who104 #8 more_detect）與錄音機共用 seq_next＋cont_judge。只看檔案裡寫了什麼、數字對不對得上、名字長怎樣；不寫任何廠牌判斷。
_SEQ_TOK = re.compile(r'(\d+)')
CONT_GAP_MAX_S = 1800.0          # 停錄多久以內還算「同一台中途斷掉重開」（相機 who104 #8 同值）；超過＝另一次錄音
CONT_SEAM_S = 0.1                # 時間碼算術差 < 0.1 秒＝無縫（規則 §6）
CAP_BYTES = (2 ** 31, 2 ** 32)   # FAT32／RIFF 的 2 GB／4 GB 上限
TRACK_SUFFIX = re.compile(r'^(.*?)[ _\-]?(?:tr|trk|track|ch|mic|input)[ _\-]?\d+(?:_\d+)?$', re.I)


def nat_key(rel):
    """檔名的自然順序：數字照大小比（全景-2 在 全景-10 前），不分大小寫；一層一層資料夾比，副檔名最後才比"""
    d, f = os.path.split(str(rel).replace('\\', '/')); s, e = os.path.splitext(f)
    return [[int(t) if k % 2 else t for k, t in enumerate(_SEQ_TOK.split(x.lower()))] for x in [y for y in d.split('/') if y] + [s]], e.lower(), str(rel)


def name_order(rels):
    """照檔名排（nat_key）。相機流水號用完換卷（C9998、C9999、C0001）＝0001 那批接在 9999 後面：同一種檔名裡同時有全 9 與 0000／0001、中間又斷開才算。"""
    out = sorted(rels, key=nat_key); by = {}
    for r in out:
        t = _SEQ_TOK.split(os.path.splitext(r)[0].lower())
        if len(t) > 1 and len(t[-2]) >= 4: by.setdefault((tuple(t[:-2]), len(t[-2]), t[-1]), []).append((int(t[-2]), r))
    for (_p, w, _e), L in by.items():
        ns = [n for n, _r in L]
        if ns[0] > 1 or ns[-1] != 10 ** w - 1: continue
        d, k = max((ns[i] - ns[i - 1], i) for i in range(1, len(ns)))
        if d < 2: continue
        at = [out.index(r) for _n, r in L]
        for i, (_n, r) in zip(at, L[k:] + L[:k]): out[i] = r
    return out


def seq_wrap(a, b):
    """流水號換卷：C9999 → C0001（或 C0000），其他字都一樣"""
    ta, tb = _SEQ_TOK.split(a), _SEQ_TOK.split(b); d = [k for k, (x, y) in enumerate(zip(ta, tb)) if x != y]
    if len(ta) != len(tb) or len(d) != 1 or d[0] % 2 == 0: return False
    x, y = ta[d[0]], tb[d[0]]; return len(x) == len(y) >= 4 and int(x) == 10 ** len(x) - 1 and int(y) <= 1


def seq_next(a, b, bare_first=False):
    """檔名主幹（不含副檔名）b 是不是 a 的下一段：兩者只差一組數字、且 +1（C0001→C0002、261130_001_0001→_0002、X_0001S12→X_0002S12）；
    或只差最後一個字母且下一個字母（_A→_B）。bare_first＝第一段不帶序號：b＝a＋「_0001／-0001／_1／_2」也算。只看檔名。"""
    ta, tb = _SEQ_TOK.split(a), _SEQ_TOK.split(b)
    if len(ta) == len(tb):
        diff = [k for k, (x, y) in enumerate(zip(ta, tb)) if x != y]
        if len(diff) == 1 and diff[0] % 2 == 1 and int(tb[diff[0]]) == int(ta[diff[0]]) + 1: return True
    if seq_wrap(a, b): return True                                    # 換卷：C9999→C0001
    if len(a) == len(b) and len(a) >= 2 and a[:-1] == b[:-1] and a[-1].isalpha() and b[-1].isalpha() and ord(b[-1].upper()) == ord(a[-1].upper()) + 1 and not a[-2].isalpha(): return True
    return bool(bare_first and re.fullmatch(re.escape(a) + r'[_\- ]0*[12]', b))


def near_cap(size):
    """檔案大小在 2 GB／4 GB 上限的 98% 以上（被格式上限切開的旁證）"""
    return any(c * 0.98 <= int(size or 0) <= c for c in CAP_BYTES)


WAV_WRAP = 2 ** 32                  # RIFF 大小欄位是 32 位元：data 超過這個值只剩餘數（測試會改小）
WAV_TAIL_MAX = 16 * 1024 * 1024     # 溢位回推後 data 後面最多還有這麼多（iXML 等尾端 chunk）；更多＝直接用到檔尾
WAV_TAIL_IDS = (b'LIST', b'iXML', b'bext', b'JUNK', b'cue ', b'smpl', b'id3 ', b'_PMX', b'axml', b'PAD ', b'fact')
WAV_MAX_CHUNKS = 2000


def _wav_data_size(f, size, n, ds64):
    """data chunk 實際長度（f 停在 data 內容開頭）：檔頭寫的值跟實際檔案大小對不上時用檔案大小回推。
    回 (bytes, 修正種類)；種類：None＝照檔頭｜'ffff'（填 0xFFFFFFFF、沒有 ds64）｜'zero'（填 0）｜'wrap'（32 位元溢位，只剩餘數）｜'short'（檔案比檔頭寫的短）。"""
    off = f.tell(); avail = max(0, size - off)
    if n == 0xFFFFFFFF:
        if ds64 and ds64 <= avail: return ds64, None
        return avail, 'ffff'
    if n == 0:
        nx = f.read(8); f.seek(off)
        if avail < 8 or (nx[:4] in WAV_TAIL_IDS and int.from_bytes(nx[4:8], 'little') <= avail - 8): return 0, None     # 真的是空的 data，後面接著別的 chunk
        return avail, 'zero'
    if n > avail: return avail, 'short'
    if avail - n >= WAV_WRAP:
        d = n + (avail - n) // WAV_WRAP * WAV_WRAP
        return (d if avail - d <= WAV_TAIL_MAX else avail), 'wrap'
    return n, None


def wav_wrapped(path):
    """data 大小欄位 32 位元溢位的 WAV：ffmpeg／ffprobe 只讀得到前面餘數那一段，要加 -ignore_length。"""
    return str(path).lower().endswith('.wav') and wav_meta(path).get('size_fix') == 'wrap'


def wav_in(path):
    """ffmpeg／ffprobe 的輸入參數：['-i', path]；溢位檔頭的 WAV 前面加 -ignore_length 1（讀到檔尾）。-f wav＝不讓它猜格式（資料欄位對不上時偶爾猜成別的）。"""
    return (['-f', 'wav', '-ignore_length', '1'] if wav_wrapped(path) else []) + ['-i', path]


def wav_unwrap(src, out):
    """溢位檔頭的 WAV 無損重寫成 RF64（聲音與 bext／iXML 逐位元組照搬；預覽、交棒到剪輯軟體讀的都是這支）。原始檔不動；out 旁的 .src 記簽章，沒變不重做。回 out。"""
    import struct
    sig = file_sig(src) + '|unwrap'; got = made_file(out, sig)
    if got: return got
    os.makedirs(os.path.dirname(out) or '.', exist_ok=True); size = os.path.getsize(src); tmp = out + '.tmp.wav'; pre = []
    with open(src, 'rb') as f:
        f.seek(12)
        while True:
            ch = f.read(8)
            if len(ch) < 8: raise RuntimeError('找不到聲音資料：%s' % src)
            cid, n = ch[:4], struct.unpack('<I', ch[4:])[0]
            if cid == b'data': break
            b = f.read(n + (n & 1))
            if cid not in (b'ds64', b'JUNK'): pre.append(ch + b)
        nd, _ = _wav_data_size(f, size, n, None); off = f.tell(); m = wav_meta(src)
        f.seek(off + nd + (nd & 1)); tail = f.read(WAV_TAIL_MAX) if f.tell() < size else b''
        pre = b''.join(pre); riff = 4 + 36 + len(pre) + 8 + nd + (nd & 1) + len(tail)
        with open(tmp, 'wb') as w:
            w.write(b'RF64\xff\xff\xff\xffWAVEds64' + struct.pack('<IQQQI', 28, riff, nd, nd // (m.get('block') or 1), 0) + pre + b'data\xff\xff\xff\xff')
            f.seek(off); left = nd
            while left:
                b = f.read(min(left, 8 << 20))
                if not b: raise RuntimeError('聲音資料讀到一半就沒了：%s' % src)
                w.write(b); left -= len(b)
            w.write(b'\0' * (nd & 1) + tail)
    return put_file(tmp, out, sig)


def bwf_start(path):
    """WAV／BWF／RF64 的錄音起點（bext time_reference，沒有＝iXML 備援）→ Fraction 秒；沒有或不是 WAV＝0。
    Final Cut 匯入 WAV 會照這個時間戳當素材起點（2026-12-10 fcpmc：REAPER 輸出的 Master.wav tref＝228681 樣本＝5.19 秒，
    FCPXML 寫 start 0 → FCP 把整條聲音錯開 5 秒）。FCPXML 的 asset start 與片段 start 都要加上它。"""
    if not path or os.path.splitext(path)[1].lower() not in ('.wav', '.bwf', '.rf64', '.w64'): return Fraction(0)
    m = wav_meta(path)
    return Fraction(int(m['tref']), int(m['sr'])) if m.get('tref') and m.get('sr') else Fraction(0)


def wav_meta(path):
    """WAV／BWF／RF64 的 chunk 資訊（只讀表頭，data 用 seek 跳過）：sr／channels／bits／nsamp／tref（bext time_reference，沒有＝iXML SPEED 備援）／
    originator（顯示用的設備字串）／start（bext 起錄日期＋時間 'YYYY-MM-DDTHH:MM:SS'）／family、findex、ftotal（iXML FILE_SET）／tracks（iXML 軌名）／size／
    size_fix（data 大小欄位跟檔案實際大小對不上時的修正種類，見 _wav_data_size；nsamp 已照實際大小算）。讀不到回 {}。"""
    import struct
    try:
        size = os.path.getsize(path); o = {'size': size}
        with open(path, 'rb') as f:
            h = f.read(12)
            if len(h) < 12 or h[8:12] != b'WAVE' or h[:4] not in (b'RIFF', b'RF64', b'BW64'): return {}
            ds64 = None; data_sz = None
            for _ in range(WAV_MAX_CHUNKS):
                ch = f.read(8)
                if len(ch) < 8: break
                cid, n = ch[:4], struct.unpack('<I', ch[4:])[0]
                if any(c < 0x20 or c > 0x7e for c in cid): break                  # 不是 chunk（大片零值、聲音資料）：停，不要 8 個位元組一步掃到檔尾
                if cid == b'data':
                    data_sz, fix = _wav_data_size(f, size, n, ds64)
                    if fix: o['size_fix'] = fix
                    f.seek(data_sz + (data_sz & 1), 1); continue
                if n > 8 * 1024 * 1024: f.seek(n + (n & 1), 1); continue
                b = f.read(n)
                if n & 1: f.read(1)
                if cid == b'ds64' and len(b) >= 16: ds64 = struct.unpack('<Q', b[8:16])[0]
                elif cid == b'fmt ' and len(b) >= 16:
                    tag, o['channels'], o['sr'], _, o['block'], o['bits'] = struct.unpack('<HHIIHH', b[:16])
                    if tag == 0xFFFE and len(b) >= 26: tag = struct.unpack('<H', b[24:26])[0]
                    o['float'] = tag == 3
                elif cid == b'bext' and len(b) >= 346:
                    dec = lambda x: x.split(b'\0')[0].decode('latin-1', 'replace').strip()
                    o['originator'] = dec(b[256:288]); d, t = dec(b[320:330]), dec(b[330:338])
                    lo, hi = struct.unpack('<II', b[338:346]); o['tref'] = lo + (hi << 32)
                    if re.fullmatch(r'\d{4}[-:/.]\d\d[-:/.]\d\d', d) and re.fullmatch(r'\d\d[-:/.]\d\d[-:/.]\d\d', t):
                        o['start'] = re.sub(r'\D', '-', d) + 'T' + re.sub(r'\D', ':', t)
                elif cid == b'iXML':
                    x = b.decode('utf-8', 'replace'); g = lambda k: (re.search(r'<%s>\s*([^<]*?)\s*</%s>' % (k, k), x) or [None, None])[1]
                    o['family'] = g('FAMILY_UID') or None
                    try: o['findex'] = int(g('FILE_SET_INDEX')) if g('FILE_SET_INDEX') else None; o['ftotal'] = int(g('TOTAL_FILES')) if g('TOTAL_FILES') else None
                    except ValueError: pass
                    o['tracks'] = re.findall(r'<NAME>\s*([^<]*?)\s*</NAME>', x)
                    hi_, lo_ = g('TIMESTAMP_SAMPLES_SINCE_MIDNIGHT_HI'), g('TIMESTAMP_SAMPLES_SINCE_MIDNIGHT_LO')
                    if lo_ and lo_.isdigit(): o['ixml_tref'] = int(lo_) + (int(hi_) << 32 if hi_ and hi_.isdigit() else 0)
        if 'tref' not in o and 'ixml_tref' in o: o['tref'] = o['ixml_tref']
        if o.get('block') and data_sz is not None: o['nsamp'] = data_sz // o['block']
        return o if o.get('sr') else {}
    except Exception: return {}


def _dt(s):
    import datetime as _d
    try:
        t = _d.datetime.fromisoformat(str(s).replace('Z', '+00:00'))
        return t.replace(tzinfo=None) if t.tzinfo is None else t.astimezone().replace(tzinfo=None)
    except Exception: return None


_TRACK_NO = re.compile(r'^(.*?)(?:tr|trk|track|ch|mic|input)[ _\-]?(\d+)(.*)$', re.I)


def track_names(a, b):
    """兩個檔名只差「軌號」（X_Tr1／X_Tr2、mic1／mic2）＝同一次錄音的不同軌或不同支麥，不是續錄"""
    x, y = _TRACK_NO.match(a), _TRACK_NO.match(b)
    return bool(x and y and x.group(1).lower() == y.group(1).lower() and x.group(3).lower() == y.group(3).lower() and x.group(2) != y.group(2))


def cont_judge(a, b, kind='audio'):
    """同資料夾、依檔名排在前後的兩個檔 a、b 是什麼關係（規則 §2／§6）。a、b＝dict：name, dur, size, start（起錄時間字串）, device,
    音檔另有 sr, channels, bits, nsamp, tref, family, findex；影片另有 w, h, fps。
    回 {'rel': 'seamless'（無縫續錄）|'gap'（中斷後重開，gap_s＝空檔秒數）|'track'（同一次錄音的不同軌）|'unsure'（判斷不了）|None（無關／不接）,
         'gap_s', 'conf', 'why': [依據…], 'skip': 不接的原因（檔名像續錄卻不接時）, 'blind': True＝沒有任何時間資料、中間停多久不知道}"""
    why = []; r = lambda rel, conf, gap=0.0, skip=None: {'rel': rel, 'conf': conf, 'gap_s': round(float(gap), 3), 'why': why, 'skip': skip}
    sa, sb = os.path.splitext(a['name'])[0], os.path.splitext(b['name'])[0]
    seq = seq_next(sa, sb, bare_first=(kind == 'audio'))
    da, db_ = str(a.get('device') or '').strip(), str(b.get('device') or '').strip()
    if da and db_ and da != db_: return r(None, 0, skip='device' if seq else None)
    if kind == 'audio':
        sr = a.get('sr') or 0
        if a.get('family') and b.get('family'):                          # G1：iXML FILE_SET 最強
            if a['family'] != b['family']: return r(None, 0, skip='family' if seq else None)
            if a.get('findex') is not None and b.get('findex') == a['findex'] + 1: why.append(msg('cm.027') % (a['findex'], b['findex'])); seq = True
        same_t = a.get('tref') is not None and b.get('tref') is not None and sr and abs(int(b['tref']) - int(a['tref'])) <= sr * 0.02
        same_n = a.get('nsamp') and b.get('nsamp') and sr and abs(int(a['nsamp']) - int(b['nsamp'])) <= sr * 0.02
        if sr and sr == b.get('sr') and same_n and not (a.get('family') and b.get('family') and seq):
            ta, tb = _dt(a.get('start')), _dt(b.get('start'))
            if same_t: why.append(msg('cm.028')); return r('track', 0.9)
            if a.get('tref') is None and ta and tb and abs((tb - ta).total_seconds()) <= 2: why.append(msg('cm.029')); return r('track', 0.7)
        if not seq: return r(None, 0)
        if (a.get('sr'), a.get('channels'), a.get('bits') or a.get('acodec')) != (b.get('sr'), b.get('channels'), b.get('bits') or b.get('acodec')):
            return r(None, 0, skip='format')
        if not why: why.append(msg('cm.030'))
        if near_cap(a.get('size')): why.append(msg('cm.031') % (int(a['size']) / 2 ** 30))
        if a.get('tref') is not None and b.get('tref') is not None and a.get('nsamp'):
            gap = (int(b['tref']) - int(a['tref']) - int(a['nsamp'])) / float(sr)
            if abs(gap) < CONT_SEAM_S: why.append(msg('cm.032') % (gap * 1000)); return r('seamless', 0.95)
            if same_t and near_cap(a.get('size')): why.append(msg('cm.033')); return r('seamless', 0.75)
            if 0 < gap <= CONT_GAP_MAX_S: why.append(msg('cm.034') % gap); return r('gap', 0.85, gap)
            return r(None, 0, skip='gap:%.3f' % gap)
        ta, tb = _dt(a.get('start')), _dt(b.get('start'))
        if ta and tb and a.get('dur'):
            gap = (tb - ta).total_seconds() - float(a['dur'])
            if abs(gap) <= 2: why.append(msg('cm.035') % gap); return r('seamless', 0.8 if near_cap(a.get('size')) else 0.7)
            if 2 < gap <= CONT_GAP_MAX_S: why.append(msg('cm.036') % gap); return r('gap', 0.6, gap)
            return r(None, 0, skip='gap:%.3f' % gap)
        if why and why[0].startswith('iXML'): why.append('沒有時間碼，依 iXML 當無縫續錄'); return r('seamless', 0.7)
        if near_cap(a.get('size')): why.append(msg('cm.037')); return r('seamless', 0.55)
        many = int(a.get('channels') or 0) >= 3                           # ivp3（P3）：多聲道檔不會是「另一個人的麥」→ 建議續錄（標黃）
        if same_n and not many: why[:] = [msg('cm.038')]; return r('track', 0.6)
        letters = sa[:-1] == sb[:-1] and sa[-1:].isalpha() and sb[-1:].isalpha()       # 只差字母尾碼（X_A／X_B）常是兩支麥，不算「連號」
        if (many or (a.get('nsamp') and b.get('nsamp') and not letters)) and not track_names(sa, sb):
            why.append(msg('cm.039') % (msg('cm.040') % a['channels'] if many else msg('cm.041')))
            return dict(r('seamless', 0.55), blind=True)
        why.append(msg('cm.042')); return r('unsure', 0.4)
    # 影片（who104 #8 沿用：解析度、fps 相同；拍攝時間在前一支結束後 −5 秒～30 分鐘內）
    if not seq: return r(None, 0)
    # -77-6：解析度／幀率不同（同一台中途換設定）不再直接排除，但只認拍攝時間接得上的（沒有時間佐證＝照舊當兩台）
    changed = (a.get('w'), a.get('h')) != (b.get('w'), b.get('h')) or abs((a.get('fps') or 0) - (b.get('fps') or 0)) > 0.01
    why.append(msg('cm.090' if changed else 'cm.043'))
    ta, tb = _dt(a.get('start')), _dt(b.get('start')); da_, db2 = float(a.get('dur') or 0), float(b.get('dur') or 0)
    if changed and not (ta and tb): return r(None, 0, skip='format')
    cam_seq = any(x != y and len(x) >= 3 for x, y in zip(_SEQ_TOK.findall(sa), _SEQ_TOK.findall(sb)))   # -77 戊：相機自己編的流水號（3 位數以上）才敢在沒有時間佐證時當續錄
    if ta and tb:
        d = (tb - ta).total_seconds()
        for gap, end in ((d - da_, False), (d - db2, True)):              # 拍攝時間＝開始；對不上再試「寫的是結束（收檔）時間」
            if -5 <= gap <= CONT_GAP_MAX_S:
                why.append(msg('cm.044') if gap <= 2 else msg('cm.045') % round(gap))
                if end: why.append(msg('cm.087'))
                conf = 0.5 if end else 0.55
                return r('seamless', conf) if gap <= 2 else r('gap', conf, gap)
        if -db2 + 5 < d < da_ - 5: return r(None, 0, skip='overlap:%.3f' % d)   # 兩支同時在錄＝不可能是同一台
        if changed: return r(None, 0, skip='format')
        if not cam_seq or seq_wrap(sa, sb): return r(None, 0, skip='gap:%.3f' % (d - da_))      # 換卷只靠檔名太弱，時間對不上就不接
        why.append(msg('cm.088')); return dict(r('gap', 0.45), blind=True)   # 時鐘說不通（歸零、跨日、早好幾小時）：照檔名當續錄、空檔未知
    if not cam_seq or (da_ and abs(da_ - db2) <= max(0.002 * da_, 0.05)): return r(None, 0)   # 人取的名字（cam_1／cam_2）或兩支一樣長（同開同停）＝比較像兩台
    why.append(msg('cm.089')); return dict(r('gap', 0.45), blind=True)


def rec_analyze(infos, kind='audio'):
    """一個資料夾集合的檔（infos＝cont_judge 用的 dict，加 rel）→ 續錄鏈與分軌組。
    回 {'chains': [{'parts': [rel…], 'gaps': [秒…], 'conf', 'why': [每個接縫的依據字串]}], 'tracks': [[rel…]]（同一次錄音的不同軌）,
         'unsure': {rel: 原因}（判斷不了，當獨立檔、請使用者確認）, 'skipped': [(前 rel, 後 rel, 原因)]}"""
    by = {}
    for x in infos:
        if x.get('rel'): by.setdefault((os.path.dirname(x['rel']), os.path.splitext(x['rel'])[1].lower()), []).append(dict(x, name=os.path.basename(x['rel'])))
    chains, tracks, unsure, skipped = [], [], {}, []
    for xs in by.values():
        od = {r: k for k, r in enumerate(name_order([x['rel'] for x in xs]))}; xs.sort(key=lambda x: od[x['rel']]); nxt = {}; tg = {}
        for i, a in enumerate(xs):
            for b in xs[i + 1:]:
                j = cont_judge(a, b, kind)
                if j['rel'] in ('seamless', 'gap') and a['rel'] not in nxt and b['rel'] not in {v[0] for v in nxt.values()}: nxt[a['rel']] = (b['rel'], j)
                elif j['rel'] == 'track':
                    ga, gb = tg.get(a['rel']), tg.get(b['rel'])
                    g = ga or gb or set(); g |= {a['rel'], b['rel']}; tg[a['rel']] = tg[b['rel']] = g
                elif j['rel'] == 'unsure': unsure.setdefault(b['rel'], msg('cm.046') % (b['name'], a['name'], msg('cm.047').join(j['why'])))
                elif j.get('skip'): skipped.append((a['rel'], b['rel'], j['skip']))
        heads = [x['rel'] for x in xs if x['rel'] in nxt and x['rel'] not in {v[0] for v in nxt.values()}]
        for h in heads:
            ps, gs, ws, c = [h], [], [], 1.0
            while ps[-1] in nxt and nxt[ps[-1]][0] not in ps:
                b, j = nxt[ps[-1]]; ps.append(b); gs.append(j['gap_s']); ws.append(msg('cm.085').join(j['why'])); c = min(c, j['conf'])
            chains.append({'parts': ps, 'gaps': gs, 'conf': c, 'why': ws})
        seen = []
        for g in tg.values():
            if g not in seen: seen.append(g)
        tracks += [sorted(g, key=str.lower) for g in seen]
    joined = {p for c in chains for p in c['parts']}
    return {'chains': chains, 'tracks': tracks, 'unsure': {k: v for k, v in unsure.items() if k not in joined}, 'skipped': [s for s in skipped if s[1] not in joined]}


def rec_info(path, rel=None):
    """cont_judge 要的音檔資訊（wav_meta；壓縮格式只有 ffprobe 的基本欄位就好，不會是續錄／poly）"""
    m = wav_meta(path)
    o = {'rel': rel or os.path.basename(path), 'name': os.path.basename(rel or path), 'sr': m.get('sr'), 'channels': m.get('channels'), 'bits': ('%sf' % m['bits']) if m.get('float') else m.get('bits'), 'nsamp': m.get('nsamp'), 'tref': m.get('tref'),
         'family': m.get('family'), 'findex': m.get('findex'), 'device': m.get('originator') or '', 'start': m.get('start') or '', 'size': m.get('size') or 0}
    if m.get('nsamp') and m.get('sr'): o['dur'] = m['nsamp'] / float(m['sr'])
    return o


def rec_fmt(path):
    """音檔的 (取樣率, 聲道數, 位元數, 是否浮點)；不是一般 PCM WAV（mp3、m4a、flac…）＝位元數 0（要轉檔才接得起來）；讀不到＝None"""
    m = wav_meta(path)
    if m.get('sr') and m.get('channels') and m.get('bits'): return int(m['sr']), int(m['channels']), int(m['bits']), bool(m.get('float'))
    try:
        r = probe_run(path, [load_tools().get('ffprobe', 'ffprobe'), '-v', 'error', '-select_streams', 'a:0', '-show_entries', 'stream=sample_rate,channels', '-of', 'json', path], 60, capture_output=True, text=True, encoding='utf-8', errors='replace')
        s = json.loads(r.stdout or '{}')['streams'][0]; return int(s['sample_rate']), int(s['channels']), 0, False
    except (KeyError, IndexError, ValueError): return None


def join_fmt(parts):
    """要接成一支的各段格式不同（或不是 PCM）→ 共同格式 (取樣率, 聲道數, 位元數, 浮點)；本來就一樣＝None。
    取樣率、聲道照第一段（時間碼、指定的聲道都是照第一段算的）；位元數取最大的，不丟精度。"""
    fs = [rec_fmt(p) for p in parts]
    if len(parts) < 2 or not all(fs) or len(set(fs)) == 1 and fs[0][2]: return None
    flt = any(f[3] for f in fs); return fs[0][0], fs[0][1], 32 if flt else max(16, *(f[2] or 24 for f in fs)), flt


def _to_fmt(src, dst, fmt, ff):
    """把一段轉成 join_fmt 的格式，長度照取樣數換算（不多不少）。單聲道→多聲道＝每個聲道都放；多→單＝混合；其他＝第幾聲道放第幾聲道。"""
    sr, ch, bits, flt = fmt; f = rec_fmt(src); n = wav_meta(src).get('nsamp') if f[2] else None; af = []
    if f[1] != ch: af.append('aformat=channel_layouts=mono' if ch == 1 else 'pan=%dc|' % ch + '|'.join('c%d=%s' % (k, 'c0' if f[1] == 1 else 'c%d' % k if k < f[1] else '0*c0') for k in range(ch)))
    af.append('aresample=%d' % sr)
    if n: m = int(round(n * sr / float(f[0]))); af.append('apad=whole_len=%d,atrim=end_sample=%d' % (m, m))
    media_write([ff, '-nostdin', '-v', 'error', '-y', '-i', src, '-vn', '-map', '0:a:0', '-af', ','.join(af), '-c:a', ('pcm_f%dle' if flt else 'pcm_s%dle') % bits, '-rf64', 'auto', '-f', 'wav', dst], src, dst)


def join_kept(out, parts):
    """串好的那支還在、各段都是當初那幾支（大小、修改時間沒變），只是現在讀不到（外接碟斷一下、被別的程式占用）→ 回它的路徑，照用；換過檔或沒串過＝空字串"""
    def bad(p):
        try: return rec_fmt(p) is None
        except Exception: return True
    if len(parts) < 2 or not all(os.path.isfile(p) for p in parts) or not any(bad(p) for p in parts): return ''
    want = '|'.join(file_sig(p) for p in parts) + '|gaps='
    for p in alt_names(out):
        try:
            with open(p + '.src', encoding='utf-8') as f:
                if os.path.isfile(p) and f.read().startswith(want): return p
        except OSError: pass
    return ''


def rec_join(parts, out, gaps=None, ffmpeg=None, log=None):
    """把續錄檔依序無損串成一支（-c copy；格式不同的段先轉成同一種，見 join_fmt；超過 4 GB 自動 RF64、BWF 時間碼沿用第一段）；gaps＝各接縫的空檔秒數（中斷後重開，補同格式的靜音＝時間軸照時間碼銜接）。
    原始素材不動；out 旁的 .src 記各段簽章＋空檔，素材沒變就不重做。
    回實際的路徑（out 正被開著換不掉時是備用檔名，見 put_file）：呼叫端一律用回傳值。"""
    gaps = [max(0.0, float(g or 0)) for g in (gaps or [])] + [0.0] * len(parts)
    sig = '|'.join(file_sig(p) for p in parts) + '|gaps=' + ','.join('%.3f' % g for g in gaps[:len(parts) - 1]); fmt = join_fmt(parts)
    if fmt: sig += '|fmt=%d,%d,%d,%d' % fmt                            # -77 g1：各段格式不同，先轉成同一種（以前照原樣硬接：後半段速度、長度都錯）；舊的那支要重做
    got = made_file(out, sig)
    if got: return got
    os.makedirs(os.path.dirname(out), exist_ok=True); ff = ffmpeg or load_tools().get('ffmpeg', 'ffmpeg')
    if len(parts) == 1 and wav_wrapped(parts[0]): return wav_unwrap(parts[0], out)
    lst, tmp = out + '.parts.txt', out + '.tmp.wav'; sil = []; fixed = []; meta_src = parts[0]
    m0 = wav_meta(parts[0]) if not fmt else dict(zip(('sr', 'channels', 'bits', 'float'), fmt)); ac = ('pcm_f%dle' if m0.get('float') else 'pcm_s%dle') % (m0.get('bits') or 24) if m0.get('bits') != 8 else 'pcm_u8'
    with open(lst, 'w', encoding='utf-8') as f:
        for k, p in enumerate(parts):
            if wav_wrapped(p):                                           # 溢位檔頭的段先重寫（concat 清單裡讀不到後半段）
                q = '%s.fix%d.wav' % (out, k); fixed += [q, q + '.src']; p = wav_unwrap(p, q); fixed += [p, p + '.src'] if p != q else []
                if k == 0: meta_src = p
            if fmt and rec_fmt(p) != fmt:
                q = '%s.fmt%d.wav' % (out, k); fixed.append(q); _to_fmt(p, q, fmt, ff); p = q
            f.write("file '%s'\n" % os.path.abspath(p).replace("'", "'\\''"))
            if k < len(parts) - 1 and gaps[k] > 0:
                s = '%s.gap%d.wav' % (out, k); sil.append(s); n = int(round(gaps[k] * m0['sr']))
                subprocess.run([ff, '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'aevalsrc=%s:s=%d' % ('|'.join(['0'] * int(m0['channels'])), m0['sr']), '-af', 'atrim=end_sample=%d' % n, '-c:a', ac, s], check=True)
                f.write("file '%s'\n" % os.path.abspath(s).replace("'", "'\\''"))
    print(msg('cm.048') % (os.path.basename(parts[0]), len(parts), msg('cm.049') + msg('cm.085').join(msg('cm.050') % g for g in gaps[:len(parts) - 1] if g > 0) if any(gaps[:len(parts) - 1]) else '', out), flush=True)
    try:
        subprocess.run([ff, '-nostdin', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', lst, '-i', meta_src,
                        '-map', '0:a', '-map_metadata', '1', '-c', 'copy', '-rf64', 'auto', '-write_bext', '1', '-f', 'wav', tmp], check=True)
    finally:
        for s in sil + fixed + [lst]:
            try: os.remove(s)
            except OSError: pass
    return put_file(tmp, out, sig, log)


# ---- ivp2（2026-12-03，研究_訪談多段素材 §五 P2）：聲音在相機裡、相機自動切檔 → 各段聲音接成一支（沿用 rec_join 無損串接）----
# 哪裡會用到相機的聲音（主混音沒指定時的退路、主混音／講話者／備援收音指到影片）而那支影片後面有續錄段，就把整串抽出來接成 <專案>/audio/<主檔>.cam.wav，
# 欄位改指它；podcast.cam_joins 記來源：{file, cam: 主檔, src: 原本寫的路徑, stream, parts: [各段], starts: [各段開頭在整串裡的秒], gaps: [接縫秒], implicit, master}。
# 整串是唯一的收音（master）＝錄音機時間就是整串時間 → 主檔偏移 0、續錄段偏移 −starts，建專案當下就寫好（不用等對時）。
# 接縫（作者 2026-12-03 ⑤）：別的設備一直在錄才留空，長度用它的聲音量（無縫續錄掉的幾格也這樣校正）；全部設備都停了＝直接相接。
CAM_SEAM = {'wins_s': (60.0, 20.0, 8.0), 'min_corr': 0.5, 'apply_s': 0.06, 'overlap_s': 2.5, 'clock_tol_s': 6.0, 'sure_s': 20.0}


def seam_ok(hit, clock):
    """聲音量到的接縫 hit（cam_seam）能不能用。空檔長短沒有上限，跟拍攝時間說的不一樣也聽聲音的；
    只是超過 30 分鐘、或跟拍攝時間差很多時，要比對得夠長（兩邊都 ≥ sure_s 秒）才算——8 秒的短窗在長片裡會碰巧像。"""
    if not hit or hit[0] < -CAM_SEAM['overlap_s']: return False
    return hit[0] <= CONT_GAP_MAX_S and (clock is None or abs(hit[0] - clock) <= CAM_SEAM['clock_tol_s']) or hit[2] >= CAM_SEAM['sure_s']


def _audio_refs(pc):
    """podcast 裡每個指著收音檔的 dict：(dict, 'main'｜'spk'｜'bk')"""
    ma = pc.get('main_audio')
    if isinstance(ma, dict) and ma.get('file'): yield ma, 'main'
    for sp in pc.get('speakers') or []:
        for key, kind in (('audio', 'spk'), ('audio_backup', 'bk')):
            if (sp.get(key) or {}).get('file'): yield sp[key], kind


def cam_unjoin(spec):
    """把指著接好聲音的欄位改回原本的影片（重新掃描、重開確認視窗、重接之前用）。回拿掉的紀錄。"""
    pc = spec.get('podcast') or {}; recs = pc.pop('cam_joins', None) or []
    for r in recs:
        for d, kind in list(_audio_refs(pc)):
            if d['file'] != r['file']: continue
            if kind == 'main' and r.get('implicit'): d['file'] = ''; d.pop('offset_s', None); continue
            d['file'] = r['src']
            if r.get('stream') is not None: d['stream'] = r['stream']
    return recs


def _cam_probe(path, stream, ffprobe):
    """{dur: 影像長度秒（接縫以畫面為準）, sr, ch（第 stream 條音軌；沒有聲音＝0）, ctime}"""
    stall_check(path)
    try: r = subprocess.run([ffprobe, '-v', 'error', '-show_entries', 'stream=codec_type,duration,sample_rate,channels:format=duration:format_tags=creation_time', '-of', 'json', path], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=min(120, READ_STALL_S))
    except subprocess.TimeoutExpired: raise stall_mark(path)
    j = json.loads(r.stdout or '{}'); ss = j.get('streams') or []; fm = j.get('format') or {}
    au = [s for s in ss if s.get('codec_type') == 'audio']; k = int(stream or 0); a = au[k] if k < len(au) else {}
    def num(x):
        try: return float(x)
        except (TypeError, ValueError): return 0.0
    dur = next((num(s.get('duration')) for s in ss if s.get('codec_type') == 'video' and num(s.get('duration')) > 0), 0.0) or num(fm.get('duration'))
    return {'dur': dur, 'sr': int(num(a.get('sample_rate'))), 'ch': int(num(a.get('channels'))), 'ctime': _dt((fm.get('tags') or {}).get('creation_time') or '')}


def _cam_part(path, out, stream, sr, ch, dur, skip, ff):
    """一段影片的聲音 → 剛好跟畫面一樣長的 24-bit WAV（聲音晚開始的補靜音、短的補、長的裁）；skip＝開頭要丟掉的秒數；ch 聲道、沒聲音的段落給靜音"""
    info = _cam_probe(path, stream, load_tools().get('ffprobe', 'ffprobe')); n0 = int(round(max(0.0, skip) * sr)); n1 = int(round(dur * sr))
    if info['ch']:
        src = ['-i', path, '-vn', '-map', '0:a:%d' % int(stream or 0)]
        af = 'aresample=%d:async=1:first_pts=0,apad,atrim=start_sample=%d:end_sample=%d,asetpts=PTS-STARTPTS' % (sr, n0, n1)
    else:
        src = ['-f', 'lavfi', '-i', 'aevalsrc=%s:s=%d' % ('|'.join(['0'] * ch), sr)]; af = 'atrim=end_sample=%d' % (n1 - n0)
    media_write([ff, '-nostdin', '-v', 'error', '-y'] + src + ['-af', af, '-ar', str(sr), '-ac', str(ch), '-c:a', 'pcm_s24le', '-rf64', 'auto', out], path, out)


def _cam_locate(ref, win):
    """20 ms 音量包絡 win 整段落在 ref 的哪裡：回 (起點秒, 相關)；ref 裝不下＝(0, -1)"""
    import numpy as np
    r, w = am_hp(ref, FRAME_S), am_hp(win, FRAME_S); n = len(w); m = len(r) - n + 1
    if m < 1 or n < 200: return 0.0, -1.0
    w = w - w.mean(); size = 1 << int(len(r) + n).bit_length()
    num = np.fft.irfft(np.conj(np.fft.rfft(w, size)) * np.fft.rfft(r, size), size)[:m]
    s1, s2 = np.r_[0.0, np.cumsum(r)], np.r_[0.0, np.cumsum(r * r)]
    var = np.maximum(s2[n:] - s2[:-n] - (s1[n:] - s1[:-n]) ** 2 / n, 0.0); den = np.sqrt((w * w).sum() * var)
    c = np.where(den > 1e-9, num / np.maximum(den, 1e-9), -1.0); k = int(np.argmax(c)); x = float(k)
    if 0 < k < m - 1:
        a, b = c[k - 1], c[k + 1]; d = a - 2 * c[k] + b
        if d < 0: x = k + max(-0.5, min(0.5, float(0.5 * (a - b) / d)))
    return x * FRAME_S, float(c[k])


def cam_seam(prev, nxt, others):
    """前一段尾巴與下一段開頭在「同一支一直在錄的別台聲音」裡隔多久 → (接縫秒：正＝中間沒錄到、負＝重疊, 相關, 比對長度秒（兩邊取短的）, 第幾支)；沒有一支同時對得上兩邊＝None。
    兩邊各從長的比對長度往短的試（別台可能在下一段開始後不久就停了）。"""
    def side(o, env, tail):
        for s in CAM_SEAM['wins_s']:
            n = min(int(round(s / FRAME_S)), len(env)); p, c = _cam_locate(o, env[len(env) - n:] if tail else env[:n])
            if c >= CAM_SEAM['min_corr']: return p, c, n
        return None
    best = None
    for i, o in enumerate(others):
        x = side(o, prev, True); y = x and side(o, nxt, False)
        if y and (best is None or min(x[1], y[1]) > best[1]): best = (y[0] - x[0] - x[2] * FRAME_S, min(x[1], y[1]), min(x[2], y[2]) * FRAME_S, i)
    return best


def unsure_text(u):
    """待確認項目（podcast.sync_unsure 的一筆）的原因＋現在怎麼排的，給人看（語言檔 syncq.why.*／syncq.by.*）；步驟警告與時間軸標記共用"""
    def t(k):
        v = msg(k); return '' if v == k else v
    k = 'clock_reset' if u.get('why') == 'clock_conflict' and clock_off(u.get('diff_s')) else u.get('why')
    w = t('syncq.why.%s' % k).replace('{d}', dur_text(u.get('diff_s') or 0))
    return w + (t('syncq.by.%s' % u['by']) if u.get('by') else '')


def clock_off(diff_s=0, *cts):
    """相機時鐘不可信（可能被歸零）：跟聲音差超過 2 天，或拍攝日期早於 2010 年。這時說「差幾天」沒有意義。"""
    return abs(float(diff_s or 0)) > 172800 or any(c and c.year < 2010 for c in cts)


def seam_clock_text(d):
    """接縫紀錄後面那句：跟拍攝時間差多少（時鐘不可信就不寫天數）"""
    return msg('syncq.seamReset') if clock_off(d) else msg('syncq.seamClock').replace('{d}', dur_text(d))


def dur_text(s):
    """秒數給人看：不到兩分鐘用秒，再來分鐘、小時、天（語言檔 syncq.d.*）"""
    s = abs(float(s)); u, v = ('s', s) if s < 120 else ('m', s / 60) if s < 7200 else ('h', s / 3600) if s < 172800 else ('d', s / 86400)
    return msg('syncq.d.' + u).replace('{n}', ('%.0f' if u in 'sd' else '%.1f') % v)


def seam_openable(p):
    """量空檔用的檔現在打不打得開（讀頭尾，太久沒反應＝打不開）。打得開、只是解不出聲音＝檔本身的問題，等也沒用，不必一直重量"""
    if stalled(p) or media_ahead([p]): return False
    try:
        with open(p, 'rb') as f: f.read(1)
        return True
    except OSError: return False


def _seam_rec(path, head, n, cam=False):
    """讀一份接縫紀錄（錄音機＝<串好的>.seam.json、相機聲音＝<接好的>.json）；段變了（sig 開頭不是 head）、接縫數不對、欄位型別不對（改壞、寫到一半）＝None，當成沒有紀錄。
    多給：others＝量的時候別台那幾支的簽章、by＝聽過哪些檔（簽章）、unread＝那次讀不到的、solid＝各接縫有沒有聲音依據（舊版沒有 heard：有空檔才算有）、
    votes＝各接縫 {檔的簽章: 單獨拿它量到幾秒}（舊版沒有＝None）、kept＝各接縫是不是在沿用、又沒有證據在場（None＝不是；清單＝是，裡面是換過、還沒重新確認的那幾段的簽章）、
    held＝各接縫 [原本幾秒, [支持它的檔的簽章]]：支持的那台只是不見，先改用別台比較短的秒數；放回來就改回去（None＝沒有）。"""
    try:
        m = load_json(path); num = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)
        some = lambda v, ok, k=None: isinstance(v, list) and (k is None or len(v) == k) and all(ok(x) for x in v); text = lambda x: isinstance(x, str)
        if not isinstance(m, dict) or not text(m.get('sig')) or not m['sig'].startswith(head) or not some(m.get('gaps'), lambda x: num(x) and (cam or x >= 0), n): return None
        o = m['sig'][len(head):]; t = o.split('|'); hd = m.get('heard', [x != 0 for x in m['gaps']]); by = m.get('by', ['|'.join(t[k:k + 3]) for k in range(0, len(t) - 2, 3)]); un = m.get('unread', [])
        if not some(hd, lambda x: isinstance(x, bool), n) or not some(by, text) or not some(un, text) or not some(m.get('len', []), num): return None
        vs = m.get('votes')
        if vs is not None and not some(vs, lambda d: isinstance(d, dict) and all(num(x) for x in d.values()), n): return None
        kp = m.get('kept', [None] * n)
        if not some(kp, lambda x: x is None or some(x, text), n): return None
        hl = m.get('held', [None] * n)
        if not some(hl, lambda x: x is None or isinstance(x, list) and len(x) == 2 and num(x[0]) and some(x[1], text), n): return None
        if cam and not (some(m.get('parts'), text, n + 1) and some(m.get('starts'), num, n + 1) and some(m.get('clock_diff_s', [None] * n), lambda x: x is None or num(x), n)): return None
        return dict(m, others=o, heard=hd, by=by, unread=un, votes=vs, kept=kp, held=hl, clock_diff_s=m.get('clock_diff_s', [None] * n), solid=[bool(h or x) for h, x in zip(hd, m['gaps'])])
    except Exception: return None


def _seam_was(out, psig, n):
    """上次這幾段（內容、支數、順序都一樣）量到的空檔（見 _seam_rec）；沒有 .seam.json（以前跟另一支分軌共用接縫的那支）看串好的那支旁邊的 .src，那就不知道聽過哪些檔（by＝None）。"""
    r = _seam_rec(out + '.seam.json', '2|%s|' % psig, n)
    if r: return r
    for p in alt_names(out):
        try:
            with open(p + '.src', encoding='utf-8') as f: s = f.read()
            g = [float(x) for x in s[len(psig) + 6:].split('|')[0].split(',')] if s.startswith(psig + '|gaps=') else []
            if len(g) == n and all(math.isfinite(x) for x in g): return {'gaps': g, 'heard': [x > 0 for x in g], 'solid': [x > 0 for x in g], 'by': None, 'unread': [], 'votes': None, 'kept': [None] * n, 'held': [None] * n, 'others': None, 'clock_diff_s': [None] * n}
        except (OSError, ValueError): pass


def _seam_before(path, pre, psig, n, cam=False):
    """各段只是重新複製過（大小一樣，路徑或修改時間有一項一樣）時的上次紀錄：不能沿用空檔，只拿來知道原本幾秒、靠哪一台量的"""
    try:
        tri = lambda t: [t[k:k + 3] for k in range(0, 3 * (n + 1), 3)]; q = load_json(path)['sig'][len(pre):].split('|'); a, b = tri(q), tri(psig.split('|'))
        return _seam_rec(path, pre + '|'.join(q[:3 * (n + 1)]) + '|', n, cam) if all(x[1] == y[1] and (x[0] == y[0] or x[2] == y[2]) for x, y in zip(a, b)) else None
    except Exception: return None


def _seam_merge(recs, own=None):
    """同一組（錄音機的各分軌、同一台相機的各音軌）的舊紀錄併成一份：每個接縫取有聲音依據的那支。先看哪支不看檔名；own＝差不到 0.1 秒就用自己的（檔案不必重做）。"""
    recs = sorted([r for r in recs if r], key=lambda r: (sum(r['solid']), len(r['by'] or []), r['gaps']), reverse=True)
    if not recs: return None
    o = dict(recs[0], **{k: list(recs[0][k]) for k in ('gaps', 'heard', 'solid', 'clock_diff_s')}); by = [r['by'] for r in recs if r['by'] is not None]
    for k in range(len(o['gaps'])):
        r = next((r for r in recs if r['solid'][k]), recs[0])
        if own and own['solid'][k] and abs(own['gaps'][k] - r['gaps'][k]) <= 0.1: r = own
        for f in ('gaps', 'heard', 'solid', 'clock_diff_s'): o[f][k] = r[f][k]
    vs = [r['votes'] for r in recs if r['votes'] is not None]
    kp = [[r['kept'][k] for r in recs if r['kept'][k] is not None] for k in range(len(o['gaps']))]
    hl = [max((r['held'][k] for r in recs if r['held'][k]), key=lambda h: h[0], default=None) for k in range(len(o['gaps']))]
    return dict(o, held=hl, kept=[sorted({x for l in ls for x in l}) if ls else None for ls in kp], votes=[{x: g for v in vs[::-1] for x, g in v[k].items()} for k in range(len(o['gaps']))] if vs else None, by=sorted({x for b in by for x in b}) if by else None, unread=sorted({x for r in recs for x in r['unread']}))


def seam_by_clock(gaps, clock, slack):
    """幾台量到的空檔不一樣時，時間碼說的 clock 靠近哪一個 → 那個秒數；沒有時間碼、離每個都超過 2 秒（時鐘不可信）、或分不出來（遠近差不到 slack）＝None"""
    if clock is None or not gaps: return None
    g = sorted(gaps, key=lambda x: abs(x - clock)); d = [abs(x - clock) for x in g if abs(x - g[0]) > SEAM_SAME_S]
    return g[0] if abs(g[0] - clock) <= 2.0 and (not d or min(d) - abs(g[0] - clock) > slack) else None


SEAM_SAME_S = 0.5            # 兩台量到的空檔差這麼多秒以內＝說的一樣


class SeamEar:
    """接縫空檔用新量的還是沿用上次的（錄音機續錄、相機自己的聲音共用）。每一台單獨量、記在 votes。各段都沒變時：
    ① 上次有聲音依據的接縫：只聽「上次沒聽過」的檔。新檔證明不了、或跟上次說的一樣＝沿用上次的。
       說的不一樣：先看時間碼靠近哪個；沒時間碼可比，支持上次的那台還在＝照上次的，並講是哪兩支不一樣（clash）；不在了＝用新的。
       不一樣的那台是以前就聽過的、支持的那台後來才不見：取長的（自己漏錄的相機只會把空檔量短，不會量長）。
       支持上次的那台被使用者停用（off＝檔還好好的在，只是這次沒列進來）：它說過的不算數，改用還在的那台，長短都可以。檔不見、讀不到的不算停用。
       支持上次的那台只是不見、讀不到，改用了比較短的秒數＝原本的秒數記在 held；那台放回來、再聽一次還是說一樣的＝改回去（被停用就不改回去）。
    ② 上次沒有依據的（again＝同組有一支沒有自己的紀錄、或兩份紀錄不一樣，force＝舊規則接的，也一樣）：現在有的檔全部聽一次；不一樣時先看時間碼，再看哪台最像，像的程度分不出來取長的。
    聽過＝大小一樣，而且路徑或修改時間有一項一樣（改名、搬資料夾、重新複製不算新的）。now＝{簽章: 路徑}、load(路徑)＝取音量包絡。"""
    def __init__(self, was, now, load, log, n, force=False, again=False, before=None):
        self.base = was or before; self.n = n; self.was, self.now, self.load, self.log = was, now, load, log; self.all = force or again; self.env = {}; self.bad = []; self.kept = False; self.sure = False
        cut = lambda x: x.rsplit('|', 2); by = [(o, cut(o)) for o in (was or {}).get('by') or [] if o.count('|') >= 2]; self.known = {}
        same = lambda q, p: q[1] == p[1] and (q[0] == p[0] or q[2] == p[2]); here = [cut(x) for x in now]; self.cut, self.same = cut, same
        for x in sorted(now):
            p = cut(x); o = x if any(o == x for o, _q in by) else next((o for o, q in by if same(q, p)), None)
            if o: self.known[x] = o
        old = (was or {}).get('votes'); self.votes = [dict(v) for v in old] if old else [{} for _ in range(n)]
        for v in self.votes: v.update({x: v[o] for x, o in self.known.items() if o in v})
        off = [q for _o, q in by if not any(same(q, p) for p in here) and file_sig(q[0]).rsplit('|', 1)[0] == '|'.join(q[:2]) and seam_openable(q[0])]; self.off = {o for o, q in by if any(same(q, p) for p in off)}      # 改過名的，以前的名字也算

    def at(self, sig):
        """支持原本秒數的那台現在怎麼了 → 它在 now 裡的簽章（打得開）、'off'＝停用（檔還好好的在，沒列進來）、''＝不見或讀不到"""
        if sig.count('|') < 2: return ''
        q = self.cut(sig); s = next((x for x in sorted(self.now) if x == sig), None) or next((x for x in sorted(self.now) if self.same(q, self.cut(x))), None)
        if s: return s if seam_openable(self.now[s]) else ''
        return 'off' if file_sig(q[0]).rsplit('|', 1)[0] == '|'.join(q[:2]) and seam_openable(q[0]) else ''

    def hold(self, k, gap):
        """這個接縫現在用 gap 秒：原本比較長的那個秒數要不要（繼續）記著"""
        if not self.base: return None
        h = self.base['held'][k]
        if not h and self.base['solid'][k]:
            v = self.base['votes']; g = self.base['gaps'][k]; h = [g, sorted(s for s, x in v[k].items() if abs(x - g) <= SEAM_SAME_S) if v is not None else [s for s in self.base['by'] or [] if not self.at(s)]]
        if not h or h[0] - gap <= SEAM_SAME_S or not h[1]: return None
        L = {s: self.at(s) for s in h[1]}
        if any(x not in ('', 'off') for x in L.values()): return None                  # 放回來了：改回去了，或再聽一次說的已經不一樣
        L = [s for s in h[1] if not L[s]]; return [h[0], L] if L else None

    def held_text(self, k, gap, h):
        """改用別台秒數時要講的：原本靠哪一支、它現在不在、只剩哪一支"""
        name = lambda L: msg('cm.058').join(dict.fromkeys(os.path.basename(s.rsplit('|', 2)[0]) for s in L)); L = sorted(s for s, g in self.votes[k].items() if s in self.now and abs(g - gap) <= SEAM_SAME_S)
        return msg('cm.113') % (name(h[1]), h[0], name(L), gap) if h and L else ''

    def solid(self, k): return bool(self.was) and self.was['solid'][k]

    def odds(self, k): return [s for s, g in self.votes[k].items() if s in self.now and abs(g - self.was['gaps'][k]) > SEAM_SAME_S]

    def benched(self, k):
        """支持上次空檔的只剩停用的那台"""
        v = {s for s, g in self.votes[k].items() if abs(g - self.was['gaps'][k]) <= SEAM_SAME_S}
        return bool(self.off) if self.was['votes'] is None else bool(v) and v <= self.off

    def listen(self, L):
        def go(s):
            try: return self.load(self.now[s])
            except Exception as e: return e
        todo = [s for s in L if s not in self.env]; self.env.update(zip(todo, lv_ahead([lambda s=s: go(s) for s in todo])))
        for s in todo:
            if isinstance(self.env[s], Exception): self.bad.append(s); self.log(msg('cm.051') % (os.path.basename(self.now[s]), str(self.env[s])[-80:])); self.env[s] = None

    def pick(self, k, hear, clock, slack):
        """hear(一台的包絡) → 接縫 (秒, 相關, …)，不能證明＝None。回 (hit, 是不是沿用)；兩個都沒有＝沒有依據"""
        every = self.all or not self.solid(k); hits = {}; far = lambda g: abs(g - prev) > SEAM_SAME_S
        def ask(L):
            self.listen(L)
            for s in L:
                h = hear(self.env[s]) if self.env[s] is not None and len(self.env[s]) else None
                if h: hits[s] = h; self.votes[k][s] = h[0]
        last = dict(self.votes[k]); h = self.base['held'][k] if self.base else None; back = [s for s in map(self.at, h[1] if h else ()) if s not in ('', 'off')]; self.back = ''
        if every: self.votes[k] = {s: g for s, g in last.items() if self.solid(k) and s not in self.now}      # 不在場的留著上次說的
        ask([s for s in sorted(self.now) if every or s not in self.known])
        def top(L):                                            # 最像的；分數分不出來（差不到 0.02）又說得不一樣＝取長的
            m = max(hits[s][1] for s in L); g = max(hits[s][0] for s in L if hits[s][1] >= m - 0.02); return max((hits[s] for s in L if abs(hits[s][0] - g) <= SEAM_SAME_S), key=lambda h: (h[1], h[0]))
        def near(L, g): return max((hits[s] for s in L if abs(hits[s][0] - g) <= SEAM_SAME_S), key=lambda h: (h[1], h[0]))
        ask([s for s in dict.fromkeys(back) if s not in hits]); back = [s for s in back if s in hits and abs(hits[s][0] - h[0]) <= SEAM_SAME_S]
        def again(): self.back = msg('cm.114') % (os.path.basename(self.now[back[0]]), hits[back[0]][0]); return hits[back[0]], False
        if not self.solid(k):
            if not hits: return None, False
            g = [h[0] for h in hits.values()]; c = seam_by_clock(g, clock, slack) if max(g) - min(g) > SEAM_SAME_S else None
            if back and c is None: return again()
            return (top(hits) if c is None else near(hits, c)), False
        prev = self.was['gaps'][k]
        if not every and self.was['votes'] is None and (self.off or self.odds(k)): ask(sorted(self.known))      # 舊紀錄沒記每台各說幾秒：有人說得不一樣、有一台被停用才補聽
        dis = self.odds(k); use = None; self.sure = any(not far(h[0]) for h in hits.values())
        if dis:
            v = self.votes[k]; c = seam_by_clock([prev] + [v[s] for s in dis], clock, slack); new = [s for s in dis if s in hits and not (s in last and abs(last[s] - v[s]) <= SEAM_SAME_S)]      # 再聽一次還是說一樣的＝不是新證據
            if c is not None: use = c if far(c) else None
            elif back: return again()
            elif any(s in self.now and not far(g) for s, g in v.items()): pass
            elif new: use = top(new)[0]
            else: use = max(v[s] for s in dis); use = use if use > prev or self.benched(k) else None
            if use is not None:
                L = [s for s in dis if abs(v[s] - use) <= SEAM_SAME_S]; ask([s for s in L if s not in hits]); L = [s for s in L if s in hits]
                if L: return near(L, use) if any(abs(hits[s][0] - use) <= SEAM_SAME_S for s in L) else top(L), False
        self.kept = True; return None, True

    def clash(self, k, gap, clock, slack):
        """現在在場的檔裡，有的支持這個空檔、有的說不一樣，又沒有時間碼可以判斷 → 講是哪兩支"""
        v = {s: g for s, g in self.votes[k].items() if s in self.now}; yes = sorted(s for s, g in v.items() if abs(g - gap) <= SEAM_SAME_S); no = sorted((s for s in v if s not in yes), key=lambda s: (-abs(v[s] - gap), s))
        if yes and no and seam_by_clock(list(v.values()), clock, slack) is None: self.log(msg('cm.111') % (os.path.basename(self.now[yes[0]]), v[yes[0]], os.path.basename(self.now[no[0]]), v[no[0]], gap))

    def lost(self, k):
        """支持這個空檔的檔現在一支都讀不到、或都沒用到：沿用要講"""
        near = [s for s, g in self.votes[k].items() if abs(g - self.was['gaps'][k]) <= SEAM_SAME_S]
        if any(s in self.now and seam_openable(self.now[s]) for s in near): return False
        if self.was['kept'][k] is not None or self.was['votes'] is not None and self.votes[k]: return True
        return self.was['by'] is None or any(o not in self.known.values() for o in self.was['by']) or not all(seam_openable(self.now[s]) for s in self.known)

    def stay(self, k, new=()):
        """沿用上次的空檔：(要講的話, 紀錄的 kept)。new＝這個接縫兩邊換過、這次沒辦法重新確認的段（簽章）"""
        if new: return msg('cm.112') % (msg('cm.058').join(os.path.basename(x.rsplit('|', 2)[0]) for x in new), self.was['gaps'][k]), list(new)
        return (msg('cm.108') % self.was['gaps'][k], []) if self.lost(k) else ('', None)

    def notes(self):
        """存進紀錄的 by、votes、unread（打不開的；打得開卻解不出聲音的算聽過）"""
        un = [s for s in self.bad if not seam_openable(self.now[s])]; return {'by': sorted(set((self.was or {}).get('by') or []) | set(self.known) | {s for s in self.env if s not in un}), 'votes': [dict(sorted(v.items())) for v in self.votes], 'unread': sorted(un)}


def seam_back(was, now): return bool(was) and any(s in now and seam_openable(now[s]) for s in was['unread'])      # 上次量的時候讀不到、現在打得開了＝要重量


def seam_unsure(unread, log):
    """有檔讀不到、空檔還不能當定案：講一次是哪幾支"""
    if unread: log(msg('cm.109') % msg('cm.058').join(os.path.basename(s.rsplit('|', 2)[0]) for s in unread))


def rec_seams(parts, infos, others, out, ffmpeg=None, log=print, memo=None, peers=()):
    """ivp3：錄音機續錄的接縫要不要留空（作者改 12/01 決定）：只有別的設備那段時間仍在錄（同一支檔的聲音同時對得上前段尾與後段頭）才留空，
    全部都停了就直接相接。parts＝各段路徑、infos＝rec_info（判斷用）、others＝同場其他影音檔。回每個接縫的空檔秒。時間碼／起錄時間說無縫的不量。
    結果記在 <out>.seam.json（素材沒變不重量）；沿用或重量的規則見 SeamEar。peers＝同場其他續錄 [(各段路徑, 串好的檔)]：各段長度一樣的＝同一台的分軌，
    舊紀錄共用、每支都拿來比對，結果跟誰先算無關。"""
    ff = ffmpeg or load_tools().get('ffmpeg', 'ffmpeg'); n = len(parts) - 1; sigs = lambda ps: '|'.join(file_sig(p) for p in ps); lens = lambda inf: tuple(round(float(i.get('dur') or 0), 1) for i in inf)
    key = lens(infos); team = [(parts, infos, out)]
    for ps, to in peers if all(key) else ():
        if len(ps) != len(parts) or to == out: continue
        inf = [rec_info(p, p) for p in ps]
        if lens(inf) == key: team.append((ps, inf, to))
        elif not all(lens(inf)) and (_seam_was(to, sigs(ps), n) or {}).get('len') == list(key): team.append((ps, None, to))      # 有一段現在讀不到：長度看紀錄
    recs = [_seam_was(o, sigs(ps), n) for ps, _i, o in team]
    def fresh(ps, o, r):
        """這支分軌裡還沒有用聲音確認過的段（簽章）：沒有自己的紀錄＝跟舊紀錄對不上的那幾段（新加的＝全部）；有＝上次沒辦法確認、還記著的"""
        L = [file_sig(p) for p in ps]
        if r: return {x for l in r['kept'] for x in l or () if x in L}
        try: old = str(load_json(o + '.seam.json')['sig']).split('|'); old = {'|'.join(old[k:k + 3]) for k in range(1, len(old) - 2, 3)}
        except Exception: old = set()
        return set(L) - old
    new = [fresh(ps, o, r) if t_ else set() for (ps, t_, o), r in zip(team, recs)]; ask = [t for t, r, x in zip(team, recs, new) if t[1] and (x or not r)] or [t for t in team if t[1]]      # 有一支沒有自己的紀錄（換過、新加的）、或還沒確認過：拿它來量，不然別支的舊聲音會蓋過它
    rank = lambda j: (j['rel'] == 'seamless' and not j.get('blind'), j['rel'] == 'gap', j.get('gap_s') or 0)
    judged = [max(js, key=rank) for js in zip(*[[cont_judge(x, y) for x, y in zip(inf, inf[1:])] for _p, inf, _o in ask])]
    if all(rank(j)[0] for j in judged): return [0.0] * len(judged)
    def _mine(p):                                      # ivp4：長度跟某一段一模一樣的 WAV＝同一台錄音機的分軌，會跟著一起停，不能當「別台還在錄」
        if not p.lower().endswith('.wav'): return False
        try: m_ = wav_meta(p); d_ = m_['nsamp'] / float(m_['sr'])
        except Exception: return False
        return any(abs(d_ - float(i.get('dur') or 0)) < 0.05 for i in infos)
    now = {file_sig(p): p for p in others if not _mine(p)}; now.pop('', None); ostr = '|'.join(sorted(now))
    if memo is not None and key in memo: m = memo[key]         # 同一台的各軌（各段長度相同）接縫要一樣長，不然分軌對不齊
    else: m = _rec_seams(ask, recs, set().union(*new), judged, now, ostr, ff, log, None if any(recs) else _seam_merge([_seam_before(o + '.seam.json', '2|', sigs(ps), n) for ps, _i, o in team]))
    if memo is not None: memo[key] = m
    rec = dict(m, sig='2|%s|%s' % (sigs(parts), ostr), len=list(key))
    try: same = load_json(out + '.seam.json') == rec
    except Exception: same = False
    if not same: os.makedirs(os.path.dirname(out) or '.', exist_ok=True); save_json(out + '.seam.json', rec, ensure_ascii=False, indent=1)      # 共用接縫的那支也要留紀錄，之後才有得沿用
    return m['gaps']


def _rec_seams(ask, recs, new, judged, now, ostr, ff, log, before=None):
    n = len(judged); was = _seam_merge(recs); need = [k for k, j in enumerate(judged) if j['rel'] != 'seamless' or j.get('blind')]
    slack = 0.25 if all(i.get('tref') is not None for _p, inf, _o in ask for i in inf) else 1.0; clock = [j['gap_s'] if j['rel'] == 'gap' else None for j in judged]      # 起錄時間只到秒
    ear = SeamEar(was, now, lambda p: track_levels(p, None, None, ff, 0.0, None), log, n, again=bool(new) or not all(recs) or any(abs(x - y) > 0.1 for r in recs for x, y in zip(r['gaps'], was['gaps'])), before=before); gaps = []; heard = []; held = [None] * n; win = CAM_SEAM['wins_s'][0]
    kept = [None] * n; ps0 = ask[0][0]; swap = lambda k: sorted({x for ps, _i, _o in ask for x in map(file_sig, ps[k:k + 2]) if x in new})      # 這個接縫兩邊換過、還沒確認的段
    tell = lambda k, why: log(msg('cm.056') % (os.path.basename(ps0[k]), os.path.basename(ps0[k + 1]), why)) if why else None
    if was: was['kept'] = [x and (swap(k) or None) if x else x for k, x in enumerate(was['kept'])]      # 換過的那支後來整組拿掉了＝不用再確認
    if was and not seam_back(was, now) and all(r and r['others'] == ostr and r['gaps'] == was['gaps'] for r in recs) and not any(ear.benched(k) and ear.odds(k) for k in need):
        if not all(was['solid'][k] for k in need): seam_unsure(was['unread'], log)
        for k in need:
            if was['kept'][k] is not None: why, kept[k] = ear.stay(k, was['kept'][k]); tell(k, why)
            held[k] = ear.hold(k, was['gaps'][k]); tell(k, ear.held_text(k, was['gaps'][k], held[k]))
            ear.clash(k, was['gaps'][k], clock[k], slack)
        return dict({k: was[k] for k in ('gaps', 'heard', 'by', 'unread')}, kept=kept, held=held, **({'votes': was['votes']} if was['votes'] is not None else {}))
    for k in range(n):
        if k not in need: gaps.append(0.0); heard.append(False); continue
        ends = []
        def hear(e):                                           # 每支分軌都比一次，取最像的那支
            if not ends: ends.extend((track_levels(ps[k], None, None, ff, max(0.0, float(inf[k].get('dur') or 0) - win), None), track_levels(ps[k + 1], None, None, ff, 0.0, win)) for ps, inf, _o in ask)
            hits = [h for h in (cam_seam(t, h_, [e]) for t, h_ in ends) if seam_ok(h, clock[k])]; return max(hits, key=lambda h: (h[1], h[0])) if hits else None
        hit, keep = ear.pick(k, hear, clock[k], slack); gap = 0.0; why = msg('cm.055')
        if keep: gap = was['gaps'][k]; why, kept[k] = ear.stay(k, () if ear.sure else swap(k))
        elif hit:
            if hit[0] >= CAM_SEAM['apply_s']: gap = round(clock[k] if clock[k] is not None and abs(hit[0] - clock[k]) <= 0.5 else hit[0], 3)
            why = (msg('cm.052') % gap if gap else msg('cm.053')) + msg('cm.054') % hit[1]
            if clock[k] is not None and abs(hit[0] - clock[k]) > CAM_SEAM['clock_tol_s']: why += seam_clock_text(hit[0] - clock[k])
        gaps.append(gap); heard.append(bool(keep or hit)); tell(k, why); held[k] = ear.hold(k, gap); tell(k, ear.back); tell(k, ear.held_text(k, gap, held[k]))
        if keep or hit: ear.clash(k, gap, clock[k], slack)
    x = ear.notes()
    if not was or not all(heard[k] for k in need): seam_unsure(x['unread'], log)
    return dict(x, gaps=gaps, heard=heard, kept=kept, held=held)


def _cam_out(proj, head, stream): return os.path.join(proj, 'audio', re.sub(r'[\\/:*?"<>|]+', '_', os.path.splitext(head)[0].lstrip('/')) + ('.a%d' % stream if stream else '') + '.cam.wav').replace('\\', '/')


def _cam_kept(proj, head, parts, stream):
    """同 join_kept，相機聲音那一種：各段沒換過、只是現在讀不到 → 沿用上次接好的"""
    for out in alt_names(_cam_out(proj, head, stream)):
        try:
            at = dict(parts); m = _seam_rec(out + '.json', '1|%s|%s|' % (stream, '|'.join(file_sig(at[r]) for r in load_json(out + '.json')['parts'])), len(parts) - 1, True)
            if m and os.path.exists(out) and set(m['parts']) == set(at): return {'file': out, 'parts': m['parts'], 'starts': m['starts'], 'gaps': m['gaps']}
        except Exception: pass


def _cam_was(out0, stream, psig, n):
    """同 _seam_was，相機聲音那一種：(紀錄, 那支檔)；段本身變了、沒接過＝(None, '')"""
    for out in alt_names(out0):                                           # 備用檔名＝上次正式檔被播放器開著換不掉時寫的那支（Windows，見 put_file）
        m = _seam_rec(out + '.json', '1|%s|%s|' % (stream, psig), n, True) if os.path.exists(out) else None
        if m: return m, out
    return None, ''


def _cam_build(spec, proj, head, parts, stream, others, ff, ffprobe, log, recheck=False, look=None, streams=()):
    """parts＝[(rel, 路徑)]（主檔在前）→ <專案>/audio/….cam.wav。回 {file, parts, starts, gaps}；素材沒變直接用上次的，空檔沿用或重量的規則見 SeamEar。
    streams＝這台相機有用到的各條音軌：舊紀錄共用（每條的空檔要一樣長）。
    syncfix：recheck＝舊規則接的、又有「直接相接」的接縫 → 重量一次（影音對齊才會這樣做）；look＝(取包絡的函式, 整場排位的函式, [已接好的基準整串])。"""
    import shutil
    info = [_cam_probe(p, stream, ffprobe) for _, p in parts]
    if not info[0]['ch'] or not all(i['dur'] > 0 for i in info): return None
    od = {r: k for k, r in enumerate(name_order([r for r, _p in parts[1:]]))}      # 沒有拍攝時間＝照檔名（數字照大小、換卷接在後面）
    tail = sorted(zip(parts[1:], info[1:]), key=lambda t: (t[1]['ctime'], od[t[0][0]]) if all(i['ctime'] for i in info[1:]) else od[t[0][0]])
    parts = [parts[0]] + [t[0] for t in tail]; info = [info[0]] + [t[1] for t in tail]; n = len(parts) - 1
    out0 = _cam_out(proj, head, stream); psig = '|'.join(file_sig(p) for _, p in parts); now = {file_sig(p): p for p in others}; now.pop('', None); ostr = '|'.join(sorted(now))
    own, wout = _cam_was(out0, stream, psig, n); was = _seam_merge([own] + [_cam_was(_cam_out(proj, head, x), x, psig, n)[0] for x in streams if x != stream], own)
    cur = bool(own) and own['others'] == ostr and own['gaps'] == was['gaps'] and not seam_back(was, now); force = cur and bool(recheck and look and others) and own.get('v') != 3 and min(own['gaps']) <= 0
    clocks = [(b['ctime'] - a['ctime']).total_seconds() - a['dur'] if a['ctime'] and b['ctime'] else None for a, b in zip(info, info[1:])]
    ear = SeamEar(was, now, look[0] if look else lambda p: track_levels(p, None, None, ff, 0.0, None), log, n, force, bool(was) and not own, None if was else _seam_merge([_seam_before(o + '.json', '1|%s|' % x, psig, n, True) for x in dict.fromkeys([stream] + list(streams)) for o in alt_names(_cam_out(proj, head, x)) if os.path.exists(o)])); gaps, diff, heard = [], [], []      # diff＝聲音量到的空檔比拍攝時間多幾秒（沒得比＝None）；heard＝這個接縫有沒有聲音依據
    kept, held = [None] * n, [None] * n; names = [os.path.basename(r) for r, _ in parts]
    def tell(k, why):
        if why: log(msg('cm.056') % (names[k], names[k + 1], why))
    if cur and not force and not any(ear.benched(k) and ear.odds(k) for k in range(n)):
        if not all(own['solid']): seam_unsure(own['unread'], log)
        for k, g in enumerate(own['gaps']):
            if own['kept'][k] is not None:
                why, kept[k] = ear.stay(k); tell(k, why)
            held[k] = ear.hold(k, g); tell(k, ear.held_text(k, g, held[k])); ear.clash(k, g, clocks[k], 1.0)
        if (kept, held) != (own['kept'], own['held']): save_json(wout + '.json', dict(load_json(wout + '.json'), kept=kept, held=held), ensure_ascii=False, indent=1)
        return {'file': wout, 'parts': own['parts'], 'starts': own['starts'], 'gaps': own['gaps']}
    sr, ch = info[0]['sr'], info[0]['ch']; tmp = os.path.join(proj, 'audio', '.cam_parts'); env = []
    wavs = [os.path.join(tmp, '%s.%d.wav' % (os.path.splitext(x)[0], k)) for k, x in enumerate(names)]
    def split():                                                          # 各段的聲音解成暫存檔（要量、要重接時才做一次）
        if not os.path.isdir(tmp):
            os.makedirs(tmp)
            for k, (_, p) in enumerate(parts): _cam_part(p, wavs[k], stream, sr, ch, info[k]['dur'], 0.0, ff)
    try:
        shutil.rmtree(tmp, ignore_errors=True)
        for k in range(n):
            a = info[k]; clock = clocks[k]; base = list(look[2]) if look and now and (force or not ear.solid(k)) else []
            def ends():
                if not env:
                    split(); env.extend(lv_ahead([lambda w=w: track_levels(w, None, None, ff, 0.0, None) for w in wavs]))      # 暫存檔不進快取
                    if any(e is None for e in env): raise RuntimeError('讀不到接續錄用的聲音')
                return env[k], env[k + 1]
            def hear(e): h = cam_seam(*ends(), [e]); return h if seam_ok(h, clock) else None
            def whole(hit):
                """第一次量（沒有上次的可沿用）：再加上已接好的基準、整場排位。回 (空檔, 有沒有聲音依據, 說明)，沒有＝None"""
                hb = cam_seam(*ends(), base) if base else None; mine = bool(hit) and not (hb and hb[1] > hit[1]); hit = hit if mine else hb; g = None
                near = bool(hit) and -CAM_SEAM['overlap_s'] <= hit[0] <= CONT_GAP_MAX_S and (clock is None or abs(hit[0] - clock) <= CAM_SEAM['clock_tol_s'])
                if not near and look and now:                                    # syncfix：沒有一台單獨撐過這個接縫，或量到的很長／跟拍攝時間說的不一樣 → 看整場所有檔排起來的位置
                    pos, grp = look[1](); x, y = parts[k][1], parts[k + 1][1]; same = x in pos and y in pos and grp[x] == grp[y]
                    if x in pos and y in pos and (same or not seam_ok(hit, clock) or not mine): g = pos[y] - pos[x] - a['dur']
                if near or g is None and seam_ok(hit, clock):
                    gap = round(hit[0], 3) if abs(hit[0]) >= CAM_SEAM['apply_s'] else 0.0
                    return gap, mine, ('別台一直在錄：留空 %.2f 秒' % gap if gap > 0 else '照別台的聲音，兩段重疊 %.2f 秒，裁掉' % -gap if gap < 0 else '照別台的聲音是無縫的') + '（相關 %.2f）' % hit[1]
                if g is None: return None
                gap = round(g, 3) if g >= CAM_SEAM['apply_s'] else 0.0; return gap, same, '照整場各台的聲音排起來：留空 %.2f 秒' % gap if gap else '沒有別的設備在這段時間一直錄，直接相接'
            hit, keep = ear.pick(k, hear, clock, 1.0); why = ''
            if keep:
                gap, ok, d = was['gaps'][k], was['heard'][k], was['clock_diff_s'][k]; why, kept[k] = ear.stay(k)
            else:
                gap, ok, why = whole(hit) or (0.0, False, '沒有別的設備在這段時間一直錄，直接相接'); d = round(gap - clock, 1) if ok and clock is not None and abs(gap - clock) > CAM_SEAM['clock_tol_s'] else None
                if d is not None: why += seam_clock_text(d)
            gaps.append(gap); heard.append(ok); diff.append(d)
            if why: log(msg('cm.056') % (names[k], names[k + 1], why) if keep else '相機聲音接縫 %s → %s：%s' % (names[k], names[k + 1], why))
            held[k] = ear.hold(k, gap); tell(k, ear.back); tell(k, ear.held_text(k, gap, held[k]))
            if ok or gap: ear.clash(k, gap, clock, 1.0)
        if own and own['gaps'] == gaps: out, rels, starts = wout, own['parts'], own['starts']      # 空檔一樣＝聲音一模一樣，那支檔不重做
        else:
            split(); starts = [0.0]; rels = [r for r, _ in parts]
            for k, g in enumerate(gaps):
                if g < 0: _cam_part(parts[k + 1][1], wavs[k + 1], stream, sr, ch, info[k + 1]['dur'], -g, ff)
                starts.append(round(starts[-1] + info[k]['dur'] + g, 4))
            out = rec_join(wavs, out0, [max(0.0, g) for g in gaps], ff, log)      # 正式檔換不掉（被開著）會寫到備用檔名，用它回傳的那支：以前換不掉＝整串不接、只用第一段，後面幾段的聲音默默沒用到
    finally: shutil.rmtree(tmp, ignore_errors=True)
    x = ear.notes(); v = was.get('v') if ear.kept and not force else 3
    if not was or not all(h or g for h, g in zip(heard, gaps)): seam_unsure(x['unread'], log)
    save_json(out + '.json', dict({'sig': '1|%s|%s|%s' % (stream, psig, ostr), 'parts': rels, 'starts': starts, 'gaps': gaps, 'clock_diff_s': diff, 'heard': heard, 'kept': kept, 'held': held}, **x, **({'v': v} if v else {})), ensure_ascii=False, indent=1)
    return {'file': out, 'parts': rels, 'starts': starts, 'gaps': gaps}


def cam_join(spec, proj, log=print, recheck=False):
    """照目前的指定接相機聲音（可重複呼叫：先改回原狀再接；素材沒變不重做）。改 spec；回 True＝podcast 有變。接不起來只記一行、照舊用第一段。"""
    pc = spec.get('podcast')
    if not isinstance(pc, dict) or not (pc.get('cam_joins') or cam_more(pc)): return False
    before = json.dumps(pc, sort_keys=True, ensure_ascii=False); was = cam_unjoin(spec)
    if not was:                                                             # 加續錄、重新掃描在這之前就先拆過了：舊排法從還沒蓋掉的 project.json 找（77fix7）
        try: was = (load_json(os.path.join(proj, 'project.json')).get('podcast') or {}).get('cam_joins') or []
        except Exception: was = []
    was = {(r.get('cam'), r.get('stream')): r for r in was}; mores = cam_more(pc)
    full = lambda f: source_path(spec, {'source': f})
    norm = lambda f: os.path.normcase(os.path.normpath(full(f)))
    heads = {norm(h): h for h in mores}; uses = {}
    for d, kind in _audio_refs(pc):
        h = heads.get(norm(d['file']))
        if h: uses.setdefault((h, d.get('stream')), []).append((d, kind))
    if not automix_on(spec) and not get_path(spec, 'podcast.main_audio.file', '') and not any((s.get('audio') or {}).get('file') for s in pc.get('speakers') or []):
        w = (pc.get('wide') or {}).get('camera') or ''                     # 跟 main_audio_src 的退路同一台
        cams = [w] if w else list(dict.fromkeys(s['camera'] for s in pc.get('speakers') or [] if s.get('camera')))
        if len(cams) == 1 and cams[0] in mores: uses[(cams[0], None)] = [(None, 'implicit')]
    T = load_tools(); ff, fp = T.get('ffmpeg', 'ffmpeg'), T.get('ffprobe', 'ffprobe'); built, recs = [], []
    memo, lay, base = {}, [], []                                            # syncfix：包絡只解一次；整場排位；已接好的基準（總混音那串）
    def lv_(p):
        if p not in memo: memo[p] = lv_shared(spec, proj, p, None, None, ff)
        return memo[p]
    def layout():
        if not lay:
            pcs = [[full(h)] + [full(c['file']) for c in l] for h, l in mores.items()]
            fs = list(dict.fromkeys([f for c in pcs for f in c] + [full(f) for f in [(pc.get('wide') or {}).get('camera')] + [s.get('camera') for s in pc.get('speakers') or []] + [d['file'] for d, _ in _audio_refs(pc)] if f]))
            en = {}; lv_ahead([lambda f=f: lv_(f) for f in fs])
            for f in fs:
                try: en[f] = lag_pad(lv_(f), cam_lag(f, None, fp))                # 排的是畫面的開錄時間：聲音晚開始的補回來
                except Exception: pass                                           # 沒有聲音的檔不參加
            lay.append(cam_layout(en, {f: _cam_probe(f, 0, fp)['dur'] or len(e) * FRAME_S for f, e in en.items()}, [[f for f in c if f in en] for c in pcs]))
        return lay[0]
    for (head, stream), refs in sorted(uses.items(), key=lambda u: not any(k in ('main', 'implicit') for _, k in u[1])):      # 總混音那串先接：其他串的接縫照它量，整場才對得起來
        chain = [head] + [c['file'] for c in mores[head]]
        parts = [(r, full(r)) for r in chain if os.path.isfile(full(r))]
        def alive(p_):                                                   # 讀得到長度＝這一段能接（0 位元組、沒複製完、壞檔＝不能）
            try: return _cam_probe(p_, stream, fp)['dur'] > 0
            except Exception: return False
        dead = [r for r, p_ in parts if not alive(p_)]; kept = _cam_kept(proj, head, parts, stream) if dead and len(parts) > 1 else None
        if kept: built.append([head, stream, refs, kept, None]); continue
        dead = [r for r in dead if r != head]
        if dead:                                                         # 以前鏈裡有一段讀不了就整串不接，後面好的幾段聲音也跟著沒用到，而且沒有任何訊息
            log(msg('syncq.deadPart') % (os.path.basename(head), '、'.join(os.path.basename(r) for r in dead)))
            parts = [x for x in parts if x[0] not in dead]
        if len(parts) < 2 or parts[0][0] != head: continue
        cand = [(pc.get('wide') or {}).get('camera')] + [s.get('camera') for s in pc.get('speakers') or []] + [c.get('file') for c in pc.get('cameras') or [] if isinstance(c, dict) and c.get('role') not in ('broll', 'unused')] + [d['file'] for d, _ in _audio_refs(pc)]
        mine = {norm(r) for r in chain}; others = list({norm(f): full(f) for f in cand if f and norm(f) not in mine and os.path.isfile(full(f))}.values())
        go = lambda a=(head, parts, stream, others), b_=list(base): _cam_build(spec, proj, *a, ff, fp, log, recheck, (lv_, layout, b_), [x for h, x in uses if h == a[0]])
        try: j = go()
        except Exception as e: log('「%s」的相機聲音接不起來（%s），先只用第一段' % (os.path.basename(head), str(e)[-160:])); continue
        if j: built.append([head, stream, refs, j, go])
        else: log(msg('syncq.joinFail') % os.path.basename(head))
        if j and any(k in ('main', 'implicit') for _, k in refs):
            try: base.append(lv_(j['file']))
            except Exception: pass
    for x in built:                                                          # 同一台相機不只一條音軌：後面那條量得出來的，前面那條也用（結果跟先接哪條無關；沒有要改的馬上就回）
        if x[4] and sum(y[0] == x[0] for y in built) > 1:
            try: x[3] = x[4]() or x[3]
            except Exception as e: log('「%s」的相機聲音接不起來（%s），先只用第一段' % (os.path.basename(x[0]), str(e)[-160:]))
    for head, stream, refs, j, _go in built:                                # 全部接完才改指向：量接縫時看到的永遠是原本的素材
        implicit = refs[0][1] == 'implicit'; src = full(head) if implicit else refs[0][0]['file']
        if implicit: pc['main_audio'] = dict(pc.get('main_audio') or {}, file=j['file'], offset_s=0.0)
        else:
            for d, _ in refs: d['file'] = j['file']; d.pop('stream', None)
        rec = dict(j, cam=head, src=src, implicit=implicit)
        if stream is not None: rec['stream'] = stream
        o = was.get((head, stream)); o = o and (o.get('was') or {k: o[k] for k in ('parts', 'starts', 'gaps')})      # 77fix7：接縫換了位置，逐字稿與剪口還在舊位置（換機位、加素材時就會重接）→ 留著舊排法給下次影音對齊用，移完就拿掉
        if o and any(p in rec['parts'] and abs(rec['starts'][rec['parts'].index(p)] - x) > 0.02 for p, x in zip(o['parts'], o['starts'])): rec['was'] = o
        recs.append(rec)
    if recs:
        pc['cam_joins'] = recs
        for r in recs:
            mine = {x['file'] for x in recs if x['cam'] == r['cam']}         # ivp3：同一台的不同音軌各接一支，時間基準相同
            r['master'] = all(d['file'] in mine for d, _ in _audio_refs(pc))
            if not r['master']: continue                                    # 還有別的錄音：偏移由影音對齊量
            at = dict(zip(r['parts'], r['starts']))
            if (pc.get('wide') or {}).get('camera') == r['cam']: pc['wide']['offset_s'] = 0.0; pc['wide'].pop('drift_ppm', None)
            for s in pc.get('speakers') or []:
                if s.get('camera') == r['cam']: s['camera_offset_s'] = 0.0; s.pop('camera_drift_ppm', None)
            for c in pc.get('cameras') or []:
                if isinstance(c, dict) and c.get('file') in at:
                    if c.get('role') == 'more': c['offset_s'] = round(-at[c['file']], 4); c.pop('drift_ppm', None)
                    elif c['file'] == r['cam'] and c.get('offset_s') is not None: c['offset_s'] = 0.0
    return json.dumps(pc, sort_keys=True, ensure_ascii=False) != before


def seam_say(log, say):
    """接聲音用的記錄函式：照樣記；使用者要知道的（沿用上次的空檔、有檔讀不到還不能定案）另外放進 say，之後交給 seam_note"""
    ks = [msg(k).split('%')[0] for k in ('cm.108', 'cm.109', 'cm.111', 'cm.113', 'cm.114')] + [msg('cm.112').split('%.2f')[0].split('%s')[1]]; return lambda m: (log(m), say.append(m) if any(k in m for k in ks) else None)


def seam_state(spec):
    """每一串接好的聲音現在的空檔 {哪一串: (各段, 各接縫空檔秒)}：重新掃描前後各看一次，比得出空檔有沒有變"""
    pc = spec.get('podcast') or {}; o = {}
    for j in pc.get('audio_joins') or []:
        try:
            with open(j['file'] + '.src', encoding='utf-8') as f: o['a', os.path.basename(j['parts'][0]), tuple(map(_anorm, j['parts']))] = [float(x) for x in f.read().split('|gaps=')[1].split('|')[0].split(',') if x]
        except (OSError, IndexError, ValueError, KeyError, TypeError): pass
    for j in pc.get('cam_joins') or []: o['c', os.path.basename(j['cam']), (j.get('stream'),) + tuple(j['parts'])] = j['gaps']
    return o


def seam_note(spec, say=(), before=None, proj=None):
    """podcast.seam_note＝{say: [句子], redo: 句子}：App 的任務區顯示（desktop/main.js seamPoll）。before＝重新掃描前的 seam_state：各段一樣、空檔卻變了，而且已經對齊過
    → redo＝要重跑影音對齊。只標記，不動偏移也不寫 stale_from（那個會讓 App 馬上自己重算）；使用者按了才重算，影音對齊跑完拿掉（seam_note_done）。"""
    pc = spec.setdefault('podcast', {}); old = pc.pop('seam_note', None); old = old if isinstance(old, dict) else {}; now = seam_state(spec) if before else {}
    moved = [k[1] for k, g in now.items() if k in before and any(abs(x - y) > 0.02 for x, y in zip(g, before[k]))] if before and os.path.exists(os.path.join(proj, 'talk', 'av_sync.json')) else []
    n = {k: v for k, v in (('say', list(dict.fromkeys(say))[:6]), ('redo', msg('cm.110') % msg('cm.058').join(dict.fromkeys(moved)) if moved else old.get('redo'))) if v}
    if n: pc['seam_note'] = dict(n, hidden=True) if old.get('hidden') and n == {k: v for k, v in old.items() if k != 'hidden'} else n
    return n


def seam_note_done(spec):
    """影音對齊重跑完：空檔變過的提示拿掉"""
    n = (spec.get('podcast') or {}).get('seam_note')
    if isinstance(n, dict): n.pop('redo', None)
    if not (isinstance(n, dict) and n.get('say')) and 'seam_note' in (spec.get('podcast') or {}): spec['podcast'].pop('seam_note')


def cam_join_note(rec):
    g = [x for x in rec.get('gaps') or [] if x > 0]
    return msg('cm.057') % (msg('cm.058').join(os.path.basename(p) for p in rec['parts']), len(rec['parts']), msg('cm.059') + msg('cm.085').join(msg('cm.050') % x for x in g) if g else '', rec['file'])


# ---- ivp4（2026-12-04，研究_訪談多段素材 §五 P4）：專案建好後補進來的檔「接在這一場後面」 ----
# 資料模型不變：影片＝podcast.cameras[] {role:'more', of:第一段}；錄音機＝podcast.audio_joins（rec_join 無損接成一支、各欄位改指它）。
# 接上的當下只改這兩處與素材清單，其他指定（講話者、偏移、media_map）原樣；之後標記從「影音對齊」重跑（mark_appended）。
APPEND_SCORE_SURE = 1                                      # 第一名比第二名高多少才算「建議」


def _anorm(p): return os.path.normcase(os.path.normpath(str(p or ''))).replace('\\', '/')


def append_full(spec, f): return source_path(spec, {'source': f}).replace('\\', '/') if f else ''


def append_rel(spec, full):
    '''素材資料夾裡的檔回相對路徑，之外的回完整路徑（跟 media.extra 一樣）'''
    md = str(media_dir(spec) or '').replace('\\', '/').rstrip('/'); f = str(full).replace('\\', '/')
    return f[len(md) + 1:] if md and f.lower().startswith(md.lower() + '/') else f


def _media_kind(path):
    r = SCAN_RULES.get('talk', {}); e = os.path.splitext(path)[1].lower()
    return 'video' if e in (r.get('video') or []) else 'audio' if e in (r.get('audio') or ['.wav']) else ''


def append_info(path, kind, ffprobe=None):
    '''cont_judge 要的一個檔的資訊'''
    if kind == 'audio': return rec_info(path, path.replace('\\', '/'))
    o = {'rel': path, 'name': os.path.basename(path), 'size': 0, 'dur': 0.0, 'w': 0, 'h': 0, 'fps': 0.0, 'start': '', 'device': ''}
    try:
        import subprocess
        r = subprocess.run([ffprobe or load_tools().get('ffprobe', 'ffprobe'), '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'format=duration:format_tags=creation_time:stream=width,height,r_frame_rate', '-of', 'json', path],
                           capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=60)
        j = json.loads(r.stdout or '{}'); st = (j.get('streams') or [{}])[0]; fm = j.get('format') or {}
        a, b = (st.get('r_frame_rate') or '0/1').split('/')
        o.update(w=st.get('width') or 0, h=st.get('height') or 0, fps=float(a) / float(b) if float(b) else 0.0, dur=float(fm.get('duration') or 0), start=(fm.get('tags') or {}).get('creation_time', ''), size=os.path.getsize(path))
    except Exception: pass
    return o


def append_heads(spec):
    '''目前這一場有哪些「可以接在後面」的鏈：{normpath(第一段): {kind, head, parts:[完整路徑…], file:（音檔）各欄位目前指的檔, uses:[('wide'|'main'|'spk'|'cam', 名字)], sound:這支影片的聲音有沒有被用}}'''
    s = json.loads(json.dumps(spec)); cam_unjoin(s); pc = s.get('podcast') or {}; out = {}
    jn = {_anorm(j['file']): j for j in pc.get('audio_joins') or [] if isinstance(j, dict) and j.get('file') and j.get('parts')}
    def add(kind, full, use, file=None, parts=None):
        h = out.setdefault(_anorm(full), {'kind': kind, 'head': full, 'parts': parts or [full], 'file': file or full, 'uses': [], 'sound': False})
        if use not in h['uses']: h['uses'].append(use)
        return h
    refs = [(pc.get('main_audio') or {}, ('main', ''))] + [(sp.get(k) or {}, ('spk', sp.get('name', ''))) for sp in pc.get('speakers') or [] for k in ('audio', 'audio_backup')]
    vsound = set()
    for d, use in refs:
        if not d.get('file'): continue
        full = append_full(s, d['file']); j = jn.get(_anorm(full))
        if _media_kind(full) == 'video': vsound.add(_anorm(full)); continue
        ps = [p.replace('\\', '/') for p in j['parts']] if j else None
        add('audio', ps[0] if ps else full, use, full, ps)
    mores = cam_more(pc)
    cams = [((pc.get('wide') or {}).get('camera'), ('wide', ''))] + [(sp.get('camera'), ('cam', sp.get('name', ''))) for sp in pc.get('speakers') or []]
    cams += [(c.get('file'), ('wide' if c.get('role') == 'wide' else 'cam', '')) for c in pc.get('cameras') or [] if isinstance(c, dict) and c.get('role') not in ('more', 'unused', 'broll')]
    for f, use in cams:
        if not f: continue
        full = append_full(s, f); h = add('video', full, use, parts=[full] + [append_full(s, c['file']) for c in mores.get(f, [])])
    if not any(d.get('file') for d, _ in refs):
        m = main_audio_src(s)
        if m: vsound.add(_anorm(m))
    for k, h in out.items():
        if h['kind'] == 'video': h['sound'] = k in vsound
    return out


def _when(i):
    '''檔案自己寫的開錄時間（可比較的 tuple）；沒有＝None'''
    t = _dt(i.get('start'))
    if i.get('tref') is not None and i.get('sr'): return ('tref', t.date().isoformat() if t else '', int(i['tref']) / float(i['sr']))
    return ('start', '', t.timestamp()) if t else None


def append_candidates(spec, files, ffprobe=None):
    '''每個要接的檔 → {file, name, kind, reason:（不能接的代碼）missing｜type｜used｜nowav｜nohead｜format｜before, best, candidates:[{of, name, uses, at:插在第幾段（len＝尾端）, shifts, score}]}'''
    heads = append_heads(spec); used = {_anorm(p) for h in heads.values() for p in h['parts'] + [h['file']]}; cache = {}
    def info(p, k):
        if p not in cache: cache[p] = append_info(p, k, ffprobe)
        return cache[p]
    rows = []
    for f in files:
        full = append_full(spec, f); kind = _media_kind(full); r = {'file': full, 'name': os.path.basename(full), 'kind': kind, 'reason': '', 'best': '', 'candidates': []}; rows.append(r)
        if not os.path.isfile(full): r['reason'] = 'missing'; continue
        if not kind: r['reason'] = 'type'; continue
        if _anorm(full) in used: r['reason'] = 'used'; continue
        if kind == 'audio' and not full.lower().endswith('.wav'): r['reason'] = 'nowav'; continue
        hs = [h for h in heads.values() if h['kind'] == kind and all(os.path.isfile(p) for p in h['parts'])]
        if not hs: r['reason'] = 'nohead'; continue
        b = info(full, kind); why = 'format'
        for h in hs:
            a0 = info(h['head'], kind)
            if kind == 'audio':
                if not a0.get('sr') or (a0.get('sr'), a0.get('channels'), a0.get('bits')) != (b.get('sr'), b.get('channels'), b.get('bits')): continue
            elif not a0.get('w'): continue
            ps = [info(p, kind) for p in h['parts']]; ws = [_when(x) for x in ps]; wb = _when(b); at = len(ps)
            if wb and all(w and w[:1] == wb[:1] for w in ws):
                at = sum(1 for w in ws if w[1:] <= wb[1:])
                if at == 0: why = 'before'; continue
            last = ps[at - 1]; j = cont_judge(dict(last, name=os.path.basename(h['parts'][at - 1])), dict(b, name=r['name']), kind)
            if j['rel'] == 'track' or j.get('skip') == 'format': why = 'format'; continue   # -77-6：換過設定又沒有拍攝時間佐證＝不接
            sa, sb = os.path.splitext(os.path.basename(h['parts'][at - 1]))[0], os.path.splitext(r['name'])[0]
            x, y = _TRACK_NO.match(sa), _TRACK_NO.match(sb)
            score = {'seamless': 4, 'gap': 4, 'unsure': 1}.get(j['rel'], 0) + (3 if re.sub(r'\d+', '#', sa) == re.sub(r'\d+', '#', sb) else 0) + (2 if seq_next(sa, sb, bare_first=(kind == 'audio')) else 0)
            if x and y: score += 3 if x.group(2) == y.group(2) else -3
            if last.get('device') and last.get('device') == b.get('device'): score += 1
            r['candidates'].append({'of': h['head'], 'name': os.path.basename(h['head']), 'uses': h['uses'], 'at': at, 'shifts': at < len(ps) and (kind == 'audio' or h['sound']), 'score': score})
        c = r['candidates']; c.sort(key=lambda x: (-x['score'], x['of'].lower()))
        if not c: r['reason'] = why
        elif len(c) == 1 or c[0]['score'] - c[1]['score'] >= APPEND_SCORE_SURE: r['best'] = c[0]['of']
    return rows


def main_time_len(spec, ffprobe=None):
    '''主時鐘那條聲音的長度（錄音機秒）：不產生任何對齊檔，只量來源'''
    pc = spec.get('podcast') or {}
    srcs = [] if automix_on(spec) else [main_audio_src(spec)]
    if not any(s and os.path.isfile(append_full(spec, s)) for s in srcs): srcs = [(sp.get('audio') or {}).get('file') for sp in pc.get('speakers') or []]
    off = 0.0 if automix_on(spec) else float((pc.get('main_audio') or {}).get('offset_s') or 0)
    best = 0.0
    for s in srcs:
        p = append_full(spec, s) if s else ''
        if not p or not os.path.isfile(p): continue
        m = wav_meta(p) if p.lower().endswith('.wav') else {}
        if m.get('nsamp'): d = m['nsamp'] / float(m['sr'])
        else:
            try:
                import subprocess
                d = float(subprocess.run([ffprobe or load_tools().get('ffprobe', 'ffprobe'), '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', p], capture_output=True, text=True, timeout=60).stdout.strip() or 0)
            except Exception: d = 0.0
        best = max(best, d - off)
    return best


def more_state(spec):
    '''接續狀態的快照（改素材前後各取一次給 mark_appended 比）'''
    pc = spec.get('podcast') or {}; chains = {}
    for j in pc.get('audio_joins') or []:
        ps = [_anorm(p) for p in (j or {}).get('parts') or []]
        if ps: chains['a:' + ps[0]] = ps
    for j in pc.get('cam_joins') or []:
        ps = [_anorm(append_full(spec, p)) for p in (j or {}).get('parts') or []]
        if ps and j.get('master'): chains['a:' + ps[0]] = ps
    for h, l in cam_more(pc).items():
        ps = [_anorm(append_full(spec, h))] + [_anorm(append_full(spec, c['file'])) for c in l]; chains['v:' + ps[0]] = ps
    return {'chains': chains, 'len': main_time_len(spec) if pc else 0.0}


def mark_appended(proj, before, spec):
    '''多了續錄段 → logic.json stale_from＝影音對齊（已跑過的步驟自動重算）；聲音接在尾端變長 → talk/transcript_extend.json 讓逐字稿只聽寫新增的範圍；
    插在已有段落中間（之後的時間會移）→ 整支重聽寫。沒多段落＝什麼都不做，回 None。'''
    after = more_state(spec)
    old = {p for ps in before['chains'].values() for p in ps[1:]}; new = {p for ps in after['chains'].values() for p in ps[1:]} - old
    if not new: return None
    shifts = any(k.startswith('a:') and k in after['chains'] and after['chains'][k][:len(ps)] != ps for k, ps in before['chains'].items())
    grew = after['len'] > before['len'] + 0.5
    T = os.path.join(proj, 'talk'); mk = os.path.join(T, 'transcript_extend.json')
    if grew or any(k.startswith('a:') and ps != before['chains'].get(k) for k, ps in after['chains'].items()):      # 聲音換了：舊的波形包絡讓開（改名 .old，缺檔會背景重算）
        for n in ['lv_main.json'] + ['lv_%s.json' % s.get('name') for s in (spec.get('podcast') or {}).get('speakers') or []]:
            q = os.path.join(T, n)
            if os.path.exists(q): os.replace(q, q + '.old')
    if os.path.exists(os.path.join(T, 'transcript_mix.json')) and (shifts or grew):
        try: prev = load_json(mk)
        except Exception: prev = {}
        full = shifts or bool(prev.get('full')) or before['len'] <= 0
        save_json(mk, {'full': True} if full else {'from_s': round(min(before['len'], prev.get('from_s', before['len'])), 3)})
    lp = os.path.join(proj, 'logic.json')
    try: lg = load_json(lp)
    except Exception: lg = {}
    if lg.get('stale_from') not in ('rescan', 'setup'): lg['stale_from'] = 'sync'
    save_json(lp, lg, ensure_ascii=False, indent=1)
    return {'added': len(new), 'grew': grew, 'shifts': shifts}


TRACK_SILENT_P95 = -60.0


def track_frames(path, dur, channels, stream=None, ffmpeg=None):
    """整段平均抽 8 段各 15 秒，每聲道 20 ms 一格的音量（dBFS）→ N×聲道 的陣列；量不到回 None。（track_activity、mix_pair 共用，只解碼一次）"""
    try:
        import numpy as np
        ff = ffmpeg or load_tools().get('ffmpeg', 'ffmpeg'); W = 15.0; n = 8 if dur >= 8 * W else max(1, int(dur // W)); ch = max(1, int(channels or 1))
        starts = [0.0] if dur <= W else [max(0.0, (dur - W) * (i + 0.5) / n) for i in range(n)]
        FR = 320; xs = []
        for st in starts:
            r = subprocess.run([ff, '-nostdin', '-v', 'error', '-ss', '%.2f' % st, '-t', '%g' % W] + wav_in(path) + ['-vn'] + (['-map', '0:a:%d' % int(stream)] if stream is not None else []) + ['-af', 'aresample=16000', '-f', 'f32le', '-'], capture_output=True, timeout=120)
            if r.returncode == 0 and len(r.stdout) >= FR * 4 * ch:
                x = np.frombuffer(r.stdout[:len(r.stdout) // (4 * ch) * 4 * ch], np.float32).reshape(-1, ch).astype('float64'); m = len(x) // FR * FR; xs.append(x[:m])
        if not xs: return None
        X = np.concatenate(xs); N = len(X) // FR
        return 10 * np.log10((X[:N * FR].reshape(N, FR, ch) ** 2).mean(1) + 1e-12)
    except Exception: return None


# 規則 §5「L／R 加總檢查」：某兩個聲道 ≈ 其餘有聲聲道加總＝主混音。比音量包絡（錄音機的混音經過推桿與處理，逐樣本不會相等）。
MIXCHK = {'corr': 0.9,       # 兩軌合起來 vs 其餘加總的包絡相關
          'side': 0.75,      # 兩軌各自 vs 其餘加總（只跟其中一支麥像＝那是麥，不是混音）
          'margin': 0.03,    # 「像加總」要明顯多過「像其中某一軌」（同一個聲源被每支麥收到時不算）
          'below_db': 6.0}   # 兩軌的音量各自不能比最大聲的單軌小超過這麼多（立體聲 pan 約 −3 dB）


def mix_pair(frames, live):
    """frames＝track_frames 的結果；live＝有聲聲道序號。回 {'pair': [a, b], 'corr', 'side'}（0 起算）或 None。有聲軌要 ≥4（兩軌混音＋至少兩軌被加總）。"""
    try:
        import numpy as np
        if frames is None or len(live) < 4 or len(frames) < 100: return None
        P = 10 ** (frames / 10.0); env = lambda p: np.clip(10 * np.log10(p + 1e-12), -70, -10)
        E = np.clip(frames, -70, -10); p95 = np.percentile(frames, 95, axis=0)
        cor = lambda x, y: float(np.corrcoef(x, y)[0, 1]) if x.std() > 0 and y.std() > 0 else 0.0
        best = None
        for i, a in enumerate(live):
            for b in live[i + 1:]:
                rest = [c for c in live if c != a and c != b]
                if min(p95[a], p95[b]) < max(p95[c] for c in rest) - MIXCHK['below_db']: continue
                er = env(P[:, rest].sum(1)); ep = env(P[:, a] + P[:, b]); v = cor(ep, er)
                if v <= MIXCHK['corr']: continue
                side = min(cor(E[:, a], er), cor(E[:, b], er))
                if side < MIXCHK['side'] or v - max(cor(ep, E[:, c]) for c in rest) < MIXCHK['margin']: continue
                if best is None or v + side > best[0]: best = (v + side, {'pair': [a, b], 'corr': round(v, 3), 'side': round(side, 3)})
        return best[1] if best else None
    except Exception: return None


def track_activity(path, dur, channels, stream=None, ffmpeg=None, frames=None):
    """無聲軌檢查（f6join）：整段平均抽 8 段各 15 秒，每聲道 20 ms 一格的音量 → 第 95 百分位（講話時有多大聲）與第 10 百分位（底噪）。
    silent＝第 95 百分位 < TRACK_SILENT_P95（−60 dBFS，近乎無聲；32-bit float 領夾錄音機不調增益、講話常在 −40～−50，原本 −46 會誤判），或起伏 < 10 dB 且 < −35 dBFS（只有底噪）。回 [{p95, p10, silent, why}]（每聲道一筆）；量不到回 []。"""
    try:
        import numpy as np
        D = frames if frames is not None else track_frames(path, dur, channels, stream, ffmpeg)
        if D is None: return []
        ch = D.shape[1]
        out = []
        for c in range(ch):
            p95, p10 = float(np.percentile(D[:, c], 95)), float(np.percentile(D[:, c], 10))
            if p95 < TRACK_SILENT_P95: why = '整段近乎無聲（最大音量約 %.0f dB）' % p95
            elif p95 - p10 < 10 and p95 < -35: why = '只有底噪（音量 %.0f～%.0f dB，沒有講話的起伏）' % (p10, p95)
            else: why = ''
            out.append({'p95': round(p95, 1), 'p10': round(p10, 1), 'silent': bool(why), 'why': why})
        return out
    except Exception: return []


def mix_one(frames, live):
    """單一聲道 ≈ 其餘有聲聲道（≥2）加總＝像混音（也可能是收得到所有人的現場麥）。回 {'ch', 'corr'} 或 None。門檻同 mix_pair。"""
    try:
        import numpy as np
        if frames is None or len(live) < 3 or len(frames) < 100: return None
        P = 10 ** (frames / 10.0); env = lambda p: np.clip(10 * np.log10(p + 1e-12), -70, -10)
        E = np.clip(frames, -70, -10); p95 = np.percentile(frames, 95, axis=0)
        cor = lambda x, y: float(np.corrcoef(x, y)[0, 1]) if x.std() > 0 and y.std() > 0 else 0.0
        best = None
        for c in live:
            rest = [x for x in live if x != c]
            if p95[c] < max(p95[x] for x in rest) - MIXCHK['below_db']: continue
            v = cor(E[:, c], env(P[:, rest].sum(1)))
            if v <= MIXCHK['corr'] or v - max(cor(E[:, c], E[:, x]) for x in rest) < MIXCHK['margin']: continue
            if best is None or v > best['corr']: best = {'ch': c, 'corr': round(v, 3)}
        return best
    except Exception: return None


# 同一支麥的重複（左右複製、安全軌低幾 dB）：有聲的格子裡兩軌音量差幾乎是常數
DUPCHK = {'corr': 0.97, 'band_db': 1.5, 'frac': 0.95, 'range_db': 25.0, 'min_frames': 50}


def same_mic(frames, a, b):
    """回 (是否同一支麥, 相關, 音量差 dB＝b−a)"""
    import numpy as np
    x, y = frames[:, a], frames[:, b]
    act = (x > np.percentile(x, 95) - DUPCHK['range_db']) | (y > np.percentile(y, 95) - DUPCHK['range_db'])
    if act.sum() < DUPCHK['min_frames']: return False, 0.0, 0.0
    x, y = x[act], y[act]; d = y - x; med = float(np.median(d))
    c = float(np.corrcoef(x, y)[0, 1]) if x.std() > 0 and y.std() > 0 else 0.0
    return bool(c >= DUPCHK['corr'] and (np.abs(d - med) <= DUPCHK['band_db']).mean() >= DUPCHK['frac']), round(c, 3), round(med, 1)


def cam_tracks(path, dur, astreams, ffmpeg=None):
    """ivp3：一支相機檔裡每一軌聲音（多條 audio stream、或一條 stream 多聲道，攤平成一軌一筆）。
    回 [{trk（0 起算的總序號）, stream, channel（單聲道的 stream＝None）, channels（所在 stream 的聲道數）, p95, p10, silent, why,
         dup（跟哪一軌是同一支麥＝那一軌的 trk）, dup_db, mix（'pair'｜'one'｜None）, mix_corr}]；量不到回 []。"""
    try:
        import numpy as np
        cols, out = [], []
        for s in astreams or []:
            n = max(1, int(s.get('channels') or 1)); D = track_frames(path, dur, n, s['index'], ffmpeg)
            if D is None: return []
            act = track_activity(path, dur, n, s['index'], ffmpeg, D)
            for c in range(n):
                cols.append(D[:, c]); a = act[c]
                out.append({'trk': len(out), 'stream': s['index'], 'channel': c if n > 1 else None, 'channels': n, 'p95': a['p95'], 'p10': a['p10'], 'silent': a['silent'], 'why': a['why'], 'dup': None, 'dup_db': 0.0, 'mix': None, 'mix_corr': 0.0})
        if not cols: return []
        m = min(len(c) for c in cols); F = np.stack([c[:m] for c in cols], 1)
        reps = []
        for t in sorted((t for t in out if not t['silent']), key=lambda t: (-round(t['p95']), t['trk'])):     # 最大聲的當代表
            for r in reps:
                same, _, db = same_mic(F, r, t['trk'])
                if same: t.update(dup=r, dup_db=db); break
            else: reps.append(t['trk'])
        reps.sort()
        mp = mix_pair(F, reps)
        hit = {c: ('pair', mp['corr']) for c in mp['pair']} if mp else {}
        if not mp:
            m1 = mix_one(F, reps)
            if m1: hit = {m1['ch']: ('one', m1['corr'])}
        for t in out:
            k = t['dup'] if t['dup'] is not None else t['trk']
            if k in hit: t['mix'], t['mix_corr'] = hit[k]
        return out
    except Exception: return []


# ---- 對時體檢（syncchk，2026-12-02 多軌混音第 0 期）：只量測、只回報，不改任何聲音 ----
# 同一台錄音機的主混音與分軌：①樣本數 ②主混音對各分軌的樣本級延遲與極性（正常＝固定小延遲）③滑動視窗互相關找「階梯」（某一刻起偏移突然變了＝掉樣本）。
# 結果寫 <專案>/talk/sync_check.json（av_sync.py 影音對齊時平行跑；桌面版聲音整理摘要讀它）。規則：knowledge/多軌錄音辨識規則.md §7。
SC_SR = 48000
SC = {'win_s': 4.0, 'range_s': 1.0, 'range_max_s': 5.0, 'frame': 960, 'loud_db': -55.0, 'own_db': 6.0, 'own_frames': 25, 'block': 240,
      'len_tol': 960, 'delay_warn': 96, 'take_tol_s': 5.0, 'sib_tol_s': 1.0,
      # 比對模式：mix＝有同一台的主混音（分軌的聲音就在裡面，樣本級穩定）；tracks＝沒有主混音，只能靠麥克風串音（距離會讓延遲差幾毫秒）
      'mix': {'corr': 0.35, 'ratio': 1.3, 'tol': 72, 'min_step': 96, 'need': 2},
      'tracks': {'corr': 0.08, 'ratio': 1.6, 'tol': 384, 'min_step': 960, 'need': 3}}


def _sc_cmd(it, ff, start=None, dur=None):
    ch = it.get('channels_pick') or []
    af = (['pan=mono|c0=' + ('+'.join('%g*c%d' % (1.0 / len(ch), c) for c in ch) if len(ch) > 1 else 'c%d' % ch[0])] if ch else []) + ['aresample=%d' % SC_SR]
    return [ff, '-nostdin', '-v', 'error'] + (['-ss', '%.6f' % start] if start else []) + ['-i', it['file']] + (['-t', '%.6f' % dur] if dur else []) + ['-vn'] + (
        ['-map', '0:a:%d' % int(it['stream'])] if it.get('stream') is not None else []) + ['-af', ','.join(af)] + ([] if ch else ['-ac', '1']) + ['-f', 'f32le', '-']


class _ScStream:
    """依序解碼一條聲音（48k mono float32），get(a, b) 的 a 只能往後走（保留 back 秒回頭量）；超出檔案的部分補 0。"""
    def __init__(self, it, ff, back_s=12.0):
        import numpy as np
        self.p = subprocess.Popen(_sc_cmd(it, ff), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=1 << 20)
        self.buf, self.base, self.eof, self.back = np.zeros(0, np.float32), 0, False, int(back_s * SC_SR)

    def get(self, a, b):
        import numpy as np
        have = self.base + len(self.buf)
        if b > have and not self.eof:
            raw = self.p.stdout.read((b - have + SC_SR) * 4)
            if len(raw) < (b - have + SC_SR) * 4: self.eof = True
            self.buf = np.concatenate([self.buf, np.frombuffer(raw[:len(raw) // 4 * 4], np.float32)])
        cut = min(len(self.buf), max(0, a - self.back - self.base))
        if cut > 4 * SC_SR: self.buf, self.base = self.buf[cut:].copy(), self.base + cut
        out = np.zeros(b - a, np.float32); i, j = max(a, self.base), min(b, self.base + len(self.buf))
        if j > i: out[i - a:j - a] = self.buf[i - self.base:j - self.base]
        return out

    def end(self): return self.base + len(self.buf)

    def close(self):
        try: self.p.kill(); self.p.stdout.close(); self.p.wait(timeout=10)
        except Exception: pass


def _sc_span(it, ff, a, b):
    """一段 [a, b)（48k 樣本）的聲音；a<0 或超出檔尾補 0"""
    import numpy as np
    s = max(0, a); out = np.zeros(b - a, np.float32)
    if b > s:
        r = subprocess.run(_sc_cmd(it, ff, s / SC_SR, (b - s) / SC_SR + 0.01), capture_output=True)
        x = np.frombuffer(r.stdout[:len(r.stdout) // 4 * 4], np.float32)[:b - s]; out[s - a:s - a + len(x)] = x
    return out


def _sc_nfft(n):
    """≥ n 的最小 2^a·3^b·5^c（FFT 快；用 2 的次方最多白算一倍）"""
    best = 1 << int(n - 1).bit_length(); p5 = 1
    while p5 < best:
        p3 = p5
        while p3 < best:
            v = p3 << max(0, int((n + p3 - 1) // p3 - 1).bit_length())
            if n <= v < best: best = v
            p3 *= 3
        p5 *= 5
    return best


def _sc_lag(x, mask, ref, center, M, cache=None):
    """x（分軌一個視窗，預強調後）在 ref（同一時間往 center 偏、前後多 M 樣本，預強調後）裡的位置：回 (lag, 帶正負號的相關, 峰值比)"""
    import numpy as np
    xm = x * mask; ex = float(np.dot(xm, xm))
    if ex <= 1e-12: return None
    n = _sc_nfft(len(ref)); R = None if cache is None else cache.get((center, M))         # 同一視窗多軌共用參考的頻譜
    if R is None:
        R = np.fft.rfft(ref.astype(np.float32), n)
        if cache is not None: cache[(center, M)] = R
    c = np.fft.irfft(R * np.conj(np.fft.rfft(xm.astype(np.float32), n)), n)[:2 * M + 1]
    a = np.abs(c); k = int(np.argmax(a)); top = a[k]
    a[max(0, k - 96):k + 97] = 0; ratio = float(top / (a.max() + 1e-20))
    y = ref[k:k + len(x)] * mask; ey = float(np.dot(y, y))
    if ey <= 1e-12: return None
    return center - M + k, float(np.dot(xm, y) / (ex * ey) ** 0.5), ratio


def _sc_segments(pts, tol, need, min_step):
    """pts＝[(視窗起點樣本, lag, 相關)] → 偏移固定的區段 [{level, pts}]。要連續 need 個一致的點才算換了一段（單一離群值丟掉）。"""
    med = lambda ps: sorted(p[1] for p in ps)[len(ps) // 2]
    segs, pend = [], []
    for p in sorted(pts):
        if segs and abs(p[1] - segs[-1]['level']) <= tol: segs[-1]['pts'].append(p); segs[-1]['level'] = med(segs[-1]['pts']); pend = []; continue
        pend = [q for q in pend if abs(q[1] - p[1]) <= tol] + [p]
        if len(pend) >= need: segs.append({'level': med(pend), 'pts': pend}); pend = []
    i = 1
    while i < len(segs):
        a, b = segs[i - 1], segs[i]
        if abs(b['level'] - a['level']) < min_step: a['pts'] += b['pts']; del segs[i]; continue
        if i + 1 < len(segs) and len(b['pts']) < 3 and abs(segs[i + 1]['level'] - a['level']) < min_step: a['pts'] += segs[i + 1]['pts']; del segs[i:i + 2]; continue      # 掉的樣本不會自己回來
        i += 1
    return segs


def _sc_locate(it, ref, ff, lo, hi, L1, L2, others=()):
    """在分軌樣本 [lo, hi) 附近找偏移從 L1 換成 L2 的那一點（5 ms 一塊，看哪一種偏移比較對得上）。回 (參考那一軌的樣本位置, 不確定範圍毫秒)。
    others＝[(軌, 偏移)]：同在主混音裡的其他分軌，一起放進每一塊的最小平方（別人講話時，主混音要先扣掉他們才看得到這一軌）；沒有主混音時不給，只比兩條的相關。"""
    import numpy as np
    B = SC['block']; a = lo + min(L1, L2); nb = (hi - lo + abs(L2 - L1)) // B; pad = 2
    if nb < 2: return lo + L1, 0.0
    def shifted(i, L): return np.diff(_sc_span(i, ff, a - L - pad - 1, a - L + nb * B + pad).astype('float64'))          # 參考時間 m 對到分軌的 m−L
    cut = lambda v, d=0: v[pad - d:pad - d + nb * B].reshape(nb, B)
    y = np.diff(_sc_span(ref, ff, a - 1, a + nb * B).astype('float64')).reshape(nb, B); yy = (y * y).sum(1)
    base = [cut(shifted(j, L)) for j, L in others]; floor = 1e-9
    G0 = np.stack(base, 2) if base else None
    def resid(A):
        G = np.einsum('nbi,nbj->nij', A, A) + np.eye(A.shape[2]) * floor; h = np.einsum('nbi,nb->ni', A, y)
        return np.maximum(yy - (h * np.linalg.solve(G, h[..., None])[..., 0]).sum(1), 0.0)
    r0 = resid(G0) if base else yy
    def score(L):
        v = shifted(it, L); best = np.zeros(nb)
        for d in (-1, 0, 1):
            x = cut(v, d)
            if base: s = 0.5 * B * np.log((r0 + floor) / (resid(np.concatenate([G0, x[..., None]], 2)) + floor)); s = np.clip(s, 0.0, 300.0)
            else:
                den = np.sqrt(yy * (x * x).sum(1)); s = np.where(den > 1e-10, (x * y).sum(1) / np.maximum(den, 1e-10), 0.0)
            best = np.maximum(best, s)
        return best
    s1, s2 = score(L1), score(L2); g = min(nb - 1, int(round(max(0, L2 - L1) / B)))      # 分軌少了一段：參考裡那一段兩種偏移都對不上
    p1 = np.r_[0.0, np.cumsum(s1)]; p2 = np.r_[0.0, np.cumsum(s2)]
    tot = p1[:nb - g + 1] + (p2[nb] - p2[g:nb + 1]); k = int(np.argmax(tot)); near = np.flatnonzero(tot >= tot[k] - (3.0 if base else 0.5))
    return a + k * B, float((near[-1] - near[0]) * B / SC_SR * 1000)


def sync_check_items(spec, proj, ff=None, ffprobe=None):
    """要比的聲音：主混音（有指定檔）＋講話者收音＋同資料夾同一次錄音的其他分軌。回 [{name, file, stream, channels_pick, main, speaker, sr, samples, dur, tref, device}]"""
    ff = ff or load_tools().get('ffmpeg', 'ffmpeg'); out, seen = [], set()
    def add(file, name, stream=None, picks=None, main=False, speaker=False):
        k = (os.path.normcase(os.path.abspath(file)), stream, tuple(picks or []))
        if k in seen or not os.path.isfile(file): return None
        m = wav_meta(file); sr = m.get('sr'); dur = m['nsamp'] / float(sr) if sr and m.get('nsamp') else 0.0; ns = m.get('nsamp') if dur else None
        if not dur:
            try:
                r = subprocess.run([ffprobe or load_tools().get('ffprobe', 'ffprobe'), '-v', 'error', '-select_streams', 'a:%d' % int(stream or 0), '-show_entries', 'stream=sample_rate:format=duration', '-of', 'json', file], capture_output=True, text=True, timeout=60)
                j = json.loads(r.stdout or '{}'); dur = float(j['format']['duration']); sr = int(j['streams'][0]['sample_rate'])
            except Exception: return None
        seen.add(k); it = {'name': name, 'file': file, 'stream': stream, 'channels_pick': list(picks or []), 'main': main, 'speaker': speaker, 'sr': sr, 'samples': ns, 'dur': dur,
                           'channels': m.get('channels'), 'tref': m.get('tref'), 'device': m.get('originator') or ''}
        out.append(it); return it
    mf = get_path(spec, 'podcast.main_audio.file', '') or ''
    if mf: add(mf, '', get_path(spec, 'podcast.main_audio.stream', None), main_channels(spec), main=True)
    for sp in get_path(spec, 'podcast.speakers', []) or []:
        a = sp.get('audio') or {}
        if a.get('file'): add(a['file'], sp.get('name') or os.path.basename(a['file']), a.get('stream'), [int(a['channel'])] if a.get('channel') is not None else None, speaker=True)
    inproj = os.path.normcase(os.path.abspath(proj)) + os.sep                       # 專案裡的是產出物（對齊過的主混音、接好的續錄），不是分軌
    used = {os.path.normcase(os.path.abspath(i['file'])) for i in out}
    for d in sorted({os.path.dirname(os.path.abspath(i['file'])) for i in out if i['speaker'] and i['file'].lower().endswith('.wav')}):
        if (os.path.normcase(d) + os.sep).startswith(inproj): continue
        for f in sorted(os.listdir(d)):
            p = os.path.join(d, f)
            if f.lower().endswith('.wav') and not f.startswith('.') and os.path.normcase(p) not in used: add(p, os.path.splitext(f)[0])
    return out


def _sc_log(rep, log):
    nm = lambda r: msg('cm.060') if r['main'] else r['name']
    for st in rep['steps']:
        log(msg('cm.061') % (int(st['t'] // 60), st['t'] % 60, nm(st), msg('cm.062') if st['lost_ms'] >= 0 else msg('cm.063'), abs(st['lost_ms']), {'high': msg('cm.064'), 'mid': msg('cm.065'), 'low': msg('cm.066')}[st['conf']]))
    for r in rep['tracks']:
        if 'length' in r['flags'] and 'step' not in r['flags']: log(msg('cm.067') % (nm(r), -r['diff_ms']))
        if 'polarity' in r['flags']: log(msg('cm.068') % nm(r))
        if 'delay' in r['flags']: log(msg('cm.069') % (nm(r), r['lag_ms']))


def sync_check_sig(items):
    return '1|' + '|'.join('%s#%s#%s#%d%d#%s' % (file_sig(i['file']), i['stream'], i['channels_pick'], i['main'], i['speaker'], i['name']) for i in items)


def sync_check(spec, proj, ff=None, ffprobe=None, log=print, items=None):
    """對時體檢。回 {v, mode: mix｜tracks｜none, ref, ref_main, main_other, dur_s, tracks: [...], steps: [...], took_s}；只讀聲音檔。"""
    import numpy as np, time
    T0 = time.time(); ff = ff or load_tools().get('ffmpeg', 'ffmpeg')
    items = sync_check_items(spec, proj, ff, ffprobe) if items is None else items
    rep = {'v': 1, 'mode': 'none', 'ref': '', 'ref_main': False, 'main_other': False, 'dur_s': 0.0, 'tracks': [], 'steps': [], 'took_s': 0.0}
    sps = [i for i in items if i['speaker']]
    if not sps: return rep
    anchor = max(sps, key=lambda i: i['dur']); adir = os.path.dirname(os.path.abspath(anchor['file']))
    def same_take(i):
        if i is anchor: return True
        if i['sr'] != anchor['sr'] or (i['device'] and anchor['device'] and i['device'] != anchor['device']): return False
        if i['tref'] is not None and anchor['tref'] is not None and abs(i['tref'] - anchor['tref']) > i['sr']: return False
        near = os.path.dirname(os.path.abspath(i['file'])) == adir
        if i['main']: return abs(i['dur'] - anchor['dur']) <= (SC['take_tol_s'] if near else 0.02)
        return near and abs(i['dur'] - anchor['dur']) <= (SC['take_tol_s'] if i['speaker'] else SC['sib_tol_s'])
    group = [i for i in items if same_take(i)]; others = [i for i in items if (i['speaker'] or i['main']) and i not in group]
    rep['main_other'] = any(i['main'] for i in others)
    if len(group) < 2: return rep
    longest = max((i['samples'] or 0 for i in group), default=0)
    row = {}
    for i in group + others:
        r = row[id(i)] = {'name': i['name'], 'main': i['main'], 'speaker': i['speaker'], 'file': os.path.basename(i['file']), 'samples': i['samples'], 'diff_samples': None, 'diff_ms': None,
                          'lag_samples': None, 'lag_ms': None, 'polarity': 0, 'corr': None, 'points': 0, 'status': 'ok' if i in group else 'other', 'flags': []}
        if i in group and i['samples'] and longest:
            r['diff_samples'] = i['samples'] - longest; r['diff_ms'] = round(r['diff_samples'] * 1000.0 / i['sr'], 2)
            if -r['diff_samples'] > SC['len_tol']: r['flags'].append('length')
        rep['tracks'].append(r)
    act = []
    for i in group:                                                     # 無聲軌只比樣本數，不解碼
        a = track_activity(i['file'], i['dur'], 1 if i['stream'] is not None else (i['channels'] or 1), i['stream'], ff)
        pick = [a[c] for c in i['channels_pick'] if c < len(a)] or a
        if pick and all(c['silent'] for c in pick): row[id(i)]['status'] = 'silent'
        else: act.append(i)
    main = next((i for i in act if i['main']), None)
    ref = main or max((i for i in act if i['speaker']), key=lambda i: (i['samples'] or 0, i['dur']), default=None)
    if ref is None or len(act) < 2: rep['took_s'] = round(time.time() - T0, 1); return rep
    mode = 'mix' if ref['main'] else 'tracks'; P = SC[mode]; rep.update(mode=mode, ref=ref['name'], ref_main=ref['main'], dur_s=round(anchor['dur'], 2))
    trks = [i for i in act if i is not ref and (mode == 'mix' or i['speaker'])]            # 沒有主混音時只能靠麥克風串音比：非麥克風軌只比樣本數
    act = [ref] + trks
    W, FR = int(SC['win_s'] * SC_SR), SC['frame']; N = int(max(i['dur'] for i in act) * SC_SR)
    M = {}
    for i in trks:
        gap = abs((i['samples'] or 0) - (ref['samples'] or 0)) / float(i['sr']) if i['samples'] and ref['samples'] else 0.0
        M[id(i)] = int(min(SC['range_max_s'], max(SC['range_s'], gap + 0.5)) * SC_SR)
    series = {id(i): {'own': [], 'ref': []} for i in trks}; state = {id(i): {'own': (0, []), 'ref': (0, [])} for i in trks}
    streams = {id(i): _ScStream(i, ff) for i in act}; due = {}                              # due：偏移穩定時隔一個視窗才量（省一半時間；一有不一致就回到每個都量）
    pre = lambda x: np.diff(x.astype('float64'))
    try:
        for s in range(0, N, W):
            n = min(W, N - s)
            if n < SC_SR: break
            X = {id(i): streams[id(i)].get(s - 1 if s else 0, s + n) for i in act}
            if not s: X = {k: np.r_[np.float32(0), v] for k, v in X.items()}
            nf = n // FR
            E = {k: 10 * np.log10((v[1:nf * FR + 1].astype('float64').reshape(nf, FR) ** 2).mean(1) + 1e-12) for k, v in X.items()}
            mics = [i for i in act if i['speaker']]
            def own(i):
                m = E[id(i)] > SC['loud_db']
                if i['speaker']:
                    for j in mics:
                        if j is not i: m &= E[id(i)] >= E[id(j)] + SC['own_db']
                return m
            rm = own(ref) if mode == 'tracks' else None; cache = {}
            for i in trks:
                k = id(i)
                for key, fm in (('own', own(i)),) + ((('ref', rm),) if mode == 'tracks' else ()):
                    if fm.sum() < SC['own_frames'] or (s < due.get((k, key), 0) and s < N - 30 * W): continue
                    mask = np.zeros(n); mask[:nf * FR] = np.repeat(fm, FR)
                    C, pend = state[k][key]; m = M[k]
                    seg = streams[id(ref)].get(s + C - m - 1, s + C + n + m)
                    got = _sc_lag(pre(X[k]), mask, pre(seg), C, m, cache)
                    if not got or abs(got[1]) < P['corr'] or got[2] < P['ratio']: continue
                    L, c, _ = got; series[k][key].append((s, L, c))
                    stable = abs(L - C) <= P['tol'] and len(series[k][key]) > 3
                    due[(k, key)] = s + 2 * W if stable else 0
                    if abs(L - C) <= P['tol']: pend = []
                    else:
                        pend = [q for q in pend if abs(q - L) <= P['tol']] + [L]
                        if len(pend) >= P['need'] or len(series[k][key]) == 1: C, pend = L, []      # 搜尋中心跟著目前的偏移走
                    state[k][key] = (C, pend)
    finally:
        for st in streams.values(): st.close()
    cand = []; levels = {}
    for i in trks:
        k = id(i); r = row[k]; mine = []; segs0 = None; npt = 0; cs = []
        for key in ('own', 'ref'):
            segs = _sc_segments(series[k][key], P['tol'], P['need'], P['min_step'])
            if not segs: continue
            if segs0 is None: segs0 = segs
            for sg in segs: npt += len(sg['pts']); cs += [p[2] for p in sg['pts']]
            steps = [(a, b) for a, b in zip(segs, segs[1:])]
            d = [b['level'] - a['level'] for a, b in steps]
            if len(d) >= 3 and all(abs(v) < 480 for v in d) and (all(v > 0 for v in d) or all(v < 0 for v in d)): r['flags'].append('drift'); continue      # 一小階一小階同方向＝時鐘不同（漂移），不是掉樣本
            for a, b in steps:
                c = {'it': i, 'lo': a['pts'][-1][0], 'hi': b['pts'][0][0] + W, 'L1': a['level'], 'L2': b['level'], 'na': len(a['pts']), 'nb': len(b['pts']),
                     'corr': min(float(np.median([abs(p[2]) for p in a['pts']])), float(np.median([abs(p[2]) for p in b['pts']])))}
                twin = next((o for o in mine if o['lo'] < c['hi'] and c['lo'] < o['hi'] and abs((o['L2'] - o['L1']) - (c['L2'] - c['L1'])) <= SC['tracks']['min_step']), None)
                if twin: twin.update(lo=max(twin['lo'], c['lo']), hi=min(twin['hi'], c['hi']), na=twin['na'] + c['na'], nb=twin['nb'] + c['nb'], corr=max(twin['corr'], c['corr']))
                else: mine.append(c)
        if segs0 is None: r['status'] = 'nomatch'; continue
        levels[id(i)] = (i, segs0)
        pos = sum(1 for v in cs if v > 0); r.update(points=npt, corr=round(float(np.median(np.abs(cs))), 3))
        if mode == 'mix':
            L = segs0[0]['level']; r.update(lag_samples=int(L), lag_ms=round(L * 1000.0 / SC_SR, 3), polarity=1 if pos * 2 >= len(cs) else -1)
            if i['speaker']:
                if r['polarity'] < 0: r['flags'].append('polarity')
                if abs(L) > SC['delay_warn']: r['flags'].append('delay')
        cand += mine
    for c in cand:
        others = []
        if mode == 'mix':                                                 # 其他分軌在這段時間用過的偏移（它自己這段也跳過＝兩種都放進去）
            for k, (j, segs) in levels.items():
                if j is c['it']: continue
                near = [sg['level'] for n_, sg in enumerate(segs) if (n_ == 0 or segs[n_]['pts'][0][0] <= c['hi'] + W) and (n_ == len(segs) - 1 or segs[n_]['pts'][-1][0] + W >= c['lo'] - W)]
                others += [(j, L) for L in dict.fromkeys(near or [segs[0]['level']])]
        p, unc = _sc_locate(c['it'], ref, ff, c['lo'], c['hi'], c['L1'], c['L2'], others)
        c.update(t=p / float(SC_SR), unc=unc, d=c['L2'] - c['L1'])
    cand.sort(key=lambda c: c['t']); steps = []
    measured = [i for i in trks if i['speaker'] and row[id(i)]['points']]
    while cand:
        c = cand.pop(0)
        same = [o for o in cand if abs(o['d'] - c['d']) <= max(P['tol'], 96) and (abs(o['t'] - c['t']) <= 1.0 + (o['unc'] + c['unc']) / 1000
                or (c['d'] < 0 and o['lo'] / SC_SR <= c['t'] <= o['hi'] / SC_SR))]
        diff = lambda i: (i['samples'] - ref['samples']) if i['samples'] and ref['samples'] else None
        # 兩軌以上在同一刻「多出」同樣長度（分軌不會自己多樣本）、或唯一量得到的那軌比參考長＝少樣本的是參考那一軌
        on_ref = c['d'] < 0 and (len({id(o['it']) for o in [c] + same}) >= 2 or (len(measured) == 1 and (diff(c['it']) or 0) > SC['len_tol']))
        if on_ref:
            for o in same: cand.remove(o)
            best = min([c] + same, key=lambda o: o['unc']); steps.append(dict(best, it=ref, d=best['d'], ref_lost=True))
        else: steps.append(c)
    for c in steps:
        i = c['it']; lost = -c['d'] if c.get('ref_lost') else c['d']
        if c.get('ref_lost'): explained = any(diff_ is not None and abs(diff_ - lost) <= 96 * 2 for diff_ in [(o['samples'] - ref['samples']) if o['samples'] and ref['samples'] else None for o in measured])
        else:
            tot = sum(o['d'] for o in steps if o['it'] is i)
            explained = bool(i['samples'] and ref['samples'] and abs((ref['samples'] - i['samples']) - tot) <= 96)
        if mode == 'mix': conf = 'high' if (explained or (c['na'] >= 3 and c['nb'] >= 3)) and c['corr'] >= 0.5 and c['unc'] <= 100 else 'mid'
        else: conf = 'mid' if explained else 'low'
        if c['unc'] > 1000: conf = 'low'
        rep['steps'].append({'t': round(c['t'], 3), 'name': i['name'], 'main': i['main'], 'lost_ms': round(lost * 1000.0 / SC_SR, 1), 'lost_samples': int(lost),
                             'conf': conf, 'unc_ms': round(c['unc']), 'corr': round(c['corr'], 3), 'matches_length': explained})
        if 'step' not in row[id(i)]['flags']: row[id(i)]['flags'].append('step')
    rep['took_s'] = round(time.time() - T0, 1)
    _sc_log(rep, log)
    log(msg('cm.070') % (len(group), len(rep['steps']), rep['took_s']))
    return rep


def sync_check_run(spec, proj, ff=None, ffprobe=None):
    """影音對齊時跑的那一次：寫 talk/sync_check.json；聲音檔沒換就沿用上次的結果（警告照樣印一次）。"""
    out = os.path.join(proj, 'talk', 'sync_check.json'); items = sync_check_items(spec, proj, ff, ffprobe); sig = sync_check_sig(items)
    try:
        old = load_json(out)
        if old.get('sig') == sig: _sc_log(old, print); print(msg('cm.071'), flush=True); return old
    except Exception: pass
    try: os.remove(out)
    except OSError: pass
    rep = sync_check(spec, proj, ff, ffprobe, items=items); rep['sig'] = sig
    save_json(out, rep, ensure_ascii=False, indent=1)
    return rep


def off_at(off, ppm, rec_s):
    '''錄音機秒 rec_s 那一刻的攝影機偏移（秒）；ppm 0 時原樣傳回 off（舊專案逐位元相同）'''
    return off if not ppm else off + ppm * 1e-6 * float(rec_s)


def clip_off(off, ppm, src_s, frames, fq):
    '''一個片段（錄音機秒 src_s 起 frames 格）用的常數偏移：取片段中點'''
    return off if not ppm else off_at(off, ppm, float(src_s) + float(frames_to_sec(int(frames), fq)) / 2)


def rec_of_cam(off, ppm, cam_s):
    '''反向：攝影機檔秒 → 錄音機秒（cam = rec·(1+r) + off）'''
    return float(cam_s) - off if not ppm else (float(cam_s) - off) / (1 + ppm * 1e-6)


def drift_chunk_s(ppm, fps):
    '''片段最長幾秒，漂移在片段內不超過半格（取中點偏移＝誤差 ±¼ 格）；ppm 0＝不限'''
    return float('inf') if not ppm else 0.5 / float(fps) / (abs(ppm) * 1e-6)


def final_cutlist(proj):
    """輸出／交棒用的剪輯清單：正式的 speaker_switch/cutlist_final.json；沒有（沒跑過自動切機位，例如公開版沒有 atro-alg）就用手動剪輯那組（edit_paths 的 raw 版 talk/cutlist_manual.json），都沒有回正式路徑（呼叫端照舊報缺檔）。"""
    f = os.path.join(proj, 'speaker_switch', 'cutlist_final.json')
    if os.path.exists(f): return f
    m = edit_paths(proj)['final']
    return m if os.path.exists(m) else f


def cutlist_arg(proj, path):
    """輸出腳本收到的 --cutlist：流程步驟固定傳正式路徑；它不存在時改用 final_cutlist 的退路，其他路徑（使用者自己指的）原樣。"""
    f = os.path.join(proj, 'speaker_switch', 'cutlist_final.json')
    return final_cutlist(proj) if os.path.normpath(os.path.abspath(path)) == os.path.normpath(os.path.abspath(f)) and not os.path.exists(f) else path


def no_cutlist_msg(proj, cl):
    '''輸出／交棒找不到剪輯清單：指到真正缺的那一步（fixa：〔AI分析〕不含切機位；沒有逐字稿＝兩步都還沒做）。'''
    done = os.path.exists(os.path.join(proj, 'talk', 'transcript_mix.json'))
    return msg('cm.072') % (cl, msg('cm.073') if done else msg('cm.074'))


def cut_own(clips):
    """流程自己寫出的鏡頭表（剪輯清單的 own 欄，2026-12-04）：[[格數, 機位, 來源檔], …]。apply_cuts／timeline_edit 每次存檔都更新；
    之後檔案裡的 clips 跟 own 對不上＝有人在流程之外直接改了剪輯清單（右欄 AI／CLI），apply_cuts 重算前先把差異帶進去（以檔案為準）。"""
    return [[int(c['frames']), c.get('camera'), c.get('source')] for c in clips]


def fps_edit_files(proj):
    """訪談已剪過的證據（格數記的剪輯資料）：自動切機位／手動剪輯的清單、時間軸編輯歷史（兩組都看）。回存在的檔（相對路徑）。短片 story.json 用秒、自帶 fps，不算。"""
    S, T = os.path.join(proj, 'speaker_switch'), os.path.join(proj, 'talk')
    fs = [os.path.join(S, n) for n in ('cutlist.json', 'cutlist_final.json', 'timeline_edits.json')] + [os.path.join(T, n) for n in ('cutlist_manual.json', 'timeline_edits_manual.json', 'manual_cuts.json', 'manual_cuts_raw.json')]
    return [os.path.relpath(f, proj) for f in fs if os.path.exists(f)]


def fps_guard(proj, spec=None, new=None, record=True):
    """改輸出 fps 防呆（exportsync 追加，2026-12-17 小美：已剪好的訪談 23.976→29.97，剪輯清單的格數被當成 29.97 讀，72 分變 55 分、手動接點大半對不上）。
    訪談的剪輯結果用「輸出格數」記；換 fps 不會自動換算，所以已剪過＝不准換。已有剪輯資料時第一次看到就把當時的 fps 記進 logic.json 的 edit_fps（record＝False 只讀不記）；
    之後目前（或 new＝準備改成的 (num, den)）fps 跟它不同＝回白話原因（呼叫端停下、不改不做），可以＝回 None。"""
    try:
        spec = spec or load_spec(proj); o = spec.get('output') or {}
        cur = (int(o.get('fps_num', 30) or 30), int(o.get('fps_den', 1) or 1))
        ed = fps_edit_files(proj)
        if not ed: return None
        lg = load_logic(proj); st = lg.get('edit_fps')
        if not (isinstance(st, list) and len(st) == 2):
            if new is not None or not record: st = list(cur)                      # 還沒記：以目前 fps 為準（logic_apply 改值前＝改之前的值）
            else: lg['edit_fps'] = list(cur); save_json(os.path.join(proj, 'logic.json'), lg, ensure_ascii=False, indent=1); st = list(cur)
        want = tuple(int(x) for x in (new or cur))
        if Fraction(*want) == Fraction(*st): return None
        return msg('ex.240') % (float(Fraction(*st)), float(Fraction(*want)), '、'.join(ed[:3]), float(Fraction(*st)))
    except Exception: return None


def mv_cuts(x, f):
    """剪口平移：任何一層裡的 src_a／src_b（tl_a／tl_b 跟著同樣的量走）、nominal（[起,迄]）、src（拖接點／剪刀紀錄）。錄音機秒。"""
    if isinstance(x, list):
        for y in x: mv_cuts(y, f)
    if not isinstance(x, dict): return
    for k, tl in (('src_a', 'tl_a'), ('src_b', 'tl_b'), ('src', None)):
        if isinstance(x.get(k), (int, float)):
            new = f(x[k])
            if tl and isinstance(x.get(tl), (int, float)): x[tl] = round(x[tl] + new - x[k], 3)
            x[k] = new
    if isinstance(x.get('nominal'), list): x['nominal'] = [f(v) for v in x['nominal']]
    for y in x.values(): mv_cuts(y, f)


def cuts_log(proj, row):
    """手動剪口的時間平移紀錄 talk/cuts_shift.json（舊到新）：{t: 時刻, origin: 秒}＝原點平移，全部一起移；{t, d: [各段平移], cut: [各段起點], pre: 之前已經跟著原點移過的秒數}＝逐字稿平移，只移選逐字稿剪的；
    {t, seam: seam_op 的內容, now: 移完的接縫}＝續錄接縫換位置，只移不是選逐字稿剪的（move_seam）。
    手動剪口檔壞掉、換回較早的自動存檔時，desktop/autosave.js 照這份把備份換算到現在的位置。回 (路徑, 加上這一筆的內容)，由呼叫端存。"""
    p = os.path.join(proj, 'talk', 'cuts_shift.json')
    try: old = load_json(p)
    except Exception: old = []
    return p, (old if isinstance(old, list) else [])[-199:] + [dict({'t': round(time.time(), 3)}, **row)]


def repl_rows(o):
    """換過兩次機位：被取代的那幾筆。存的是 [[第幾筆, 紀錄]…]，也認直接放紀錄的 [紀錄…]"""
    return [q[1] if isinstance(q, list) and len(q) == 2 else q for q in o.get('repl') or []]


MOVE_LOG, MOVE_EXT, MOVE_OLD = 'talk/move_pending.json', '.move', '.move_old'      # 77fix7


def _sha(q):
    import hashlib
    with open(q, 'rb') as f: return hashlib.sha1(f.read()).hexdigest()


def move_commit(proj, box, after=None):
    """box＝{路徑: (內容, json.dump 的參數)}：全部先寫成暫存檔，再一起換上去（寫不成＝收掉暫存檔、原樣丟錯，什麼都沒動）。
    after＝移完之後 project.json 裡各素材的位置：換之前每個檔留一份原本的；project.json 存好之前中斷的話，下次對齊前 move_undo 還原、從頭再移一次（不然會移兩次）。呼叫端存好 project.json 之後叫 move_done。"""
    import shutil
    if not box: return
    rows = []; qs = list(box) + ([os.path.join(proj, 'talk', 'time_map.json')] if after is not None else [])      # time_map.json（給逐字稿的位移量）也在存 project.json 之前寫，一起還原
    try:
        for q, (x, kw) in box.items(): save_json(q + MOVE_EXT, x, **kw)
        if after is not None:
            for q in qs:
                had = os.path.exists(q); rows.append({'to': os.path.relpath(q, proj).replace('\\', '/'), 'had': had, 'new': _sha(q + MOVE_EXT) if q in box else None})
                if had: shutil.copy2(q, q + MOVE_OLD)
            save_json(os.path.join(proj, *MOVE_LOG.split('/')), {'after': after, 'files': rows}, ensure_ascii=False)
    except BaseException:
        for q in qs:
            for e in (MOVE_EXT, MOVE_OLD):
                if os.path.exists(q + e): os.remove(q + e)
        raise
    for q in box:
        for i in range(6):                                  # 被別的程式開著（防毒掃描、預覽…多半一下子）：前後等 3 秒
            try: os.replace(q + MOVE_EXT, q); break
            except PermissionError:
                if i == 5: raise
                time.sleep(0.2 * (i + 1))


def move_done(proj):
    """project.json 存好了：收掉紀錄與留著的原檔（紀錄先刪：刪到一半斷掉也不會再還原）"""
    q = os.path.join(proj, *MOVE_LOG.split('/'))
    if not os.path.exists(q): return
    j = load_json(q); os.remove(q)
    for r in j['files']:
        for e in (MOVE_EXT, MOVE_OLD):
            t = os.path.join(proj, *r['to'].split('/')) + e
            if os.path.exists(t): os.remove(t)


def move_undo(proj, now):
    """上次移手動的東西時中斷了：project.json 已經是移完的樣子（now＝after）＝那次其實移完了，只收掉紀錄；不是＝沒存到，把換過的檔還原，這次從頭移（中斷之後又換過機位、搬過素材也一樣）。"""
    import shutil
    try: j = load_json(os.path.join(proj, *MOVE_LOG.split('/')))
    except Exception: return
    if j.get('after') != now: print('上次影音對齊移到一半中斷：剪口與剪輯清單先還原成移之前的，這次重新移', flush=True)
    for r in j['files'] if j.get('after') != now else []:
        q = os.path.join(proj, *r['to'].split('/')); old = q + MOVE_OLD
        if os.path.exists(q + MOVE_EXT): continue           # 這個還沒換上去
        if not r['had']:
            if os.path.exists(q): os.remove(q)
            continue
        if not os.path.exists(old) or not os.path.exists(q): continue      # 還原過了；或中斷之後被刪掉的（不救回來）
        if r['new'] and _sha(q) != r['new']:                # 中斷之後又改過：改過的那份留著，不默默蓋掉
            shutil.copy2(q, q + '.before_retime'); print('⚠ ' + msg('retime.undone') % (os.path.basename(q), os.path.basename(q) + '.before_retime'), flush=True)
        os.replace(old, q)
    move_done(proj)


def move_manual(proj, P, od, tl, old, new, after=None):
    """影音對齊之後，把手動做的東西移到新位置：先整條跟著原點（od 秒），再照續錄接縫逐段移（old／new＝移之前、之後的總混音，sound_at；自動混音＝None）。
    回 (換算不過來留在原位的有幾個, 接縫的換算 seam_op；接縫沒變＝None)。project.json 單獨換回舊的、檔案早就在新位置＝只移 project.json 裡的換機位，回的第三項＝True。"""
    op = seam_op(old, new, od) if old and new else None; box = {}; there = False
    if op:
        now = None                                          # 檔案現在在哪：最後一次接縫平移之後的位置＋之後的原點平移
        for x in cuts_log(proj, {})[1][:-1]:
            if isinstance(x, dict) and 'seam' in x: now = x.get('now')
            elif isinstance(x, dict) and now and isinstance(x.get('origin'), (int, float)): now = [[p, a + x['origin']] for p, a in now]
        far = lambda q: max((abs(a - b) for p, a in now for r, b in zip(q['parts'], q['at']) if r == p), default=9.0)
        there = bool(now) and [p for p, _a in now] == list(new['parts']) and far(new) <= SEAM_TOL and far(new) < far(old)      # 離新位置近、不是離移之前的近（每次只差一點點的不能一直跳過）
    if od: move_origin(proj, P, od, tl, box, not there)
    n = move_seam(proj, P, op, box, [[p, round(a, 4)] for p, a in zip(new['parts'], new['at'])], not there) if op else 0
    move_commit(proj, box, after); return n, op, there


def move_origin(proj, P, d, tl=0.0, box=None, files=True):
    """錄音機時間的原點往前移了 d 秒（所有素材一起往後 d 秒，彼此的位置沒變）→ 手動剪口、剪刀、拖接點、手選機位與已經產生的剪輯清單全部跟著移，畫面與聲音的對位不變。
    P＝還沒存檔的 project.json 內容（就地改 talk.apply 的換機位，存檔由呼叫端做）；tl＝時間軸秒（0＝start_s）移多少，舊格式的換機位紀錄用。逐字稿與跟著它的檔由 talk_transcribe_mix 平移。
    box＝先放著、由呼叫端一起換（move_commit）；files＝False：只移 P。"""
    g = lambda t: round(float(t) + d, 4); own = box is None; box = {} if own else box
    def ov(rows):
        for o in rows or []:
            if isinstance(o, list): o[0], o[1] = round(float(o[0]) + tl, 3), round(float(o[1]) + tl, 3)
            elif isinstance(o, dict): o.update({k: g(o[k]) for k in ('src_a', 'src_b') if isinstance(o.get(k), (int, float))}); ov(repl_rows(o))      # repl＝[[第幾筆, 被取代的紀錄]…]
    ap = get_path(P, 'talk.apply', {}) or {}
    for k in ('overrides', 'overrides_raw'): ov(ap.get(k))
    if not files: return
    for n in ('talk/manual_cuts.json', 'talk/manual_cuts_raw.json', 'talk/timeline_edits_manual.json', 'speaker_switch/timeline_edits.json',
              'speaker_switch/cutlist.json', 'speaker_switch/cutlist_final.json', 'speaker_switch/cutlist_final.before_edit.json', 'talk/cutlist_manual.json'):
        q = os.path.join(proj, *n.split('/'))
        try: x = load_json(q)
        except Exception: continue
        if isinstance(x, list): mv_cuts(x, g)
        elif isinstance(x, dict):
            if isinstance(x.get('start_s'), (int, float)): x['start_s'] = g(x['start_s'])
            for r in (x.get('audio_pieces') or []) + (x.get('clips') or []):
                if isinstance(r.get('src_s'), (int, float)): r['src_s'] = g(r['src_s'])
            for k in ('cuts_applied', 'keeps_applied'):
                if x.get(k): x[k] = [[g(a), g(b)] for a, b in x[k]]
            ov(x.get('own_ov'))
        box[q] = (x, dict(ensure_ascii=False, indent=1))
    if os.path.isdir(os.path.join(proj, 'talk')): p, log = cuts_log(proj, {'origin': round(float(d), 4)}); box[p] = (log, dict(ensure_ascii=False))
    if own: move_commit(proj, box)


# ---- 77fix7：總混音是續錄相機的聲音，重跑對齊後接縫的位置變了（直接相接 → 留空幾秒）----
# 第 2 支以後的字由 talk_transcribe_mix 逐段平移；看畫面剪的、手選機位、剪刀、拖接點沒有人移（move_origin 只管整條一起移的量）→ 會剪到別的內容。
# 這裡照同一份接縫、每支檔各移各的。選逐字稿剪的不在這裡移（跟著逐字稿）。錄音機單一長檔、自動混音、接縫沒變＝不會走到。
SEAM_TOL = 0.05                                          # 差不到 1 格＝就在接縫上：起點算後一支、終點算前一支


def seam_op(old, new, od=0.0):
    """接縫換位置的換算 {cut: [各支開頭], end: [各支結尾；最後一支 None], d: [各支還要再移幾秒；那支檔不在了＝None]}，時間都是「已經跟著原點移過 od 秒」的錄音機秒。
    old／new＝av_sync.sound_at 的總混音（parts、at、cut、end）。只有一支、各支移一樣多（相差 ≤ 0.02 秒：整條的事，看原點）、換成別的聲音＝None。
    各支要移的＝這支自己移的 − 原點移的（不是跟第一支比：第一支本來就放錯的話，後面幾支沒動、不能移）。"""
    at = dict(zip(new['parts'], new['at']))
    d = [round(at[p] - a - od, 4) if p in at else None for p, a in zip(old['parts'], old['at'])]; k = [x for x in d if x is not None]
    if len(d) < 2 or not k or len(k) == len(d) and max(k) - min(k) <= 0.02: return None
    return {'cut': [round(a + c + od, 4) for a, c in zip(old['at'], old['cut'])], 'end': [None if e is None else round(e + od, 4) for e in old['end']], 'd': d}


def seam_at(op, t, end=False):
    """一個時間點照它所在的那支檔移（end＝這是一段的終點：剛好在接縫上算前一支；接縫前面是停錄的空檔＝空檔也剪掉了，算後一支）。落在停錄的空檔裡（兩邊移得不一樣多）、那支檔不在了＝換算不過來，回 None。"""
    k = max((i for i, c in enumerate(op['cut']) if t > c + SEAM_TOL or t >= c - SEAM_TOL and (not end or i and c - op['end'][i - 1] > SEAM_TOL)), default=0); d, e = op['d'][k], op['end'][k]
    if d is None or e is not None and t > e + SEAM_TOL and (op['d'][k + 1] is None or abs(op['d'][k + 1] - d) > 0.02): return None
    return round(float(t) + d, 4)


def seam_span(x, op):
    """一段（src_a～src_b；tl_a／tl_b、nominal 跟著同樣的量）的起點、終點各自移。回 False＝換算不過來，沒有動。"""
    a, b = x.get('src_a'), x.get('src_b')
    if not isinstance(a, (int, float)) or not isinstance(b, (int, float)): return True
    na, nb = seam_at(op, a), seam_at(op, b, True)
    if na is None or nb is None or nb <= na: return False
    for k, v, n in (('tl_a', a, na), ('tl_b', b, nb)):
        if isinstance(x.get(k), (int, float)): x[k] = round(x[k] + n - v, 3)
    if isinstance(x.get('nominal'), list) and len(x['nominal']) == 2: x['nominal'] = [round(x['nominal'][0] + na - a, 4), round(x['nominal'][1] + nb - b, 4)]
    x['src_a'], x['src_b'] = na, nb; return True


def cut_origin(e):
    """manual_cuts 的一筆是怎麼剪的：'tx'＝選逐字稿剪的（跟著逐字稿移）、'tl'＝看畫面在時間軸剪的（不動）、''＝分不出來（不動、要提醒）。
    新紀錄有 from；舊紀錄：時間軸的剪法都帶 exact、選字剪的刪除沒有；沒 exact 的 keep 可能是選字加回、也可能是整段「手動保留」。
    2026-11-06 以前的時間軸剪口連 exact 都沒有，看說明文字認（同 apply_cuts.py）。"""
    if e.get('from') in ('transcript', 'timeline'): return 'tx' if e['from'] == 'transcript' else 'tl'
    if e.get('exact') or str(e.get('text', '')).startswith(('時間軸片段', '入出點範圍')): return 'tl'
    return 'tx' if e.get('source') == 'manual' and e.get('action') == 'remove' else ''


def move_seam(proj, P, op, box, now, files=True):
    """手動做的東西照 op（seam_op）逐段移：看畫面剪的剪口、手選機位（就地改 P，存檔由呼叫端做）、剪刀、拖接點、給人看的剪輯清單。在 move_origin 之後叫（同一個 box，由 move_manual 一起換）。回換算不過來、留在原位的有幾個。
    now＝移完之後各支檔的位置。記在 cuts_shift.json：project.json 單獨換回舊的那份時，已經在新位置的檔不會再移一次（files＝False；換機位在 project.json 裡，跟著它一起移）。"""
    n = 0; fq = fps_q(P); get = lambda q: box[q][0] if q in box else load_json(q)
    def ov(rows):
        k = 0
        for o in rows or []:
            if isinstance(o, dict): k += not seam_span(o, op); ov(repl_rows(o))
            else: k += 1                                    # 舊格式只有剪完的時間軸秒，不知道是哪支檔
        return k
    ap = get_path(P, 'talk.apply', {}) or {}
    for k in ('overrides', 'overrides_raw'): n += ov(ap.get(k))
    if not files: return n
    def pieces(rows):                                       # 跨過接縫的聲音切開，後一支從新位置開始
        out = []
        for r in rows:
            r = dict(r)
            for c in op['cut'][1:]:
                k = sec_to_frames(sec_q(c) - sec_q(r['src_s']), fq)
                if 0 < k < int(r['frames']): out.append(dict(r, frames=k)); r.update(src_s=c, frames=int(r['frames']) - k)
            out.append(r)
        for r in out: r['src_s'] = seam_at(op, r['src_s']) if seam_at(op, r['src_s']) is not None else r['src_s']
        return out
    for f in ('talk/manual_cuts.json', 'talk/manual_cuts_raw.json', 'talk/timeline_edits_manual.json', 'speaker_switch/timeline_edits.json',
              'speaker_switch/cutlist.json', 'speaker_switch/cutlist_final.json', 'speaker_switch/cutlist_final.before_edit.json', 'talk/cutlist_manual.json'):
        q = os.path.join(proj, *f.split('/'))
        try: x = get(q)
        except Exception: continue
        if isinstance(x, list) and 'manual_cuts' in f: n += sum(not seam_span(e, op) for e in x if isinstance(e, dict) and cut_origin(e) != 'tx')
        elif isinstance(x, list):
            for h in x:
                if not isinstance(h, dict) or not isinstance(h.get('src'), (int, float)): continue
                v = seam_at(op, h['src'])
                if v is not None: h['src'] = v
                elif not h.get('dormant'): n += 1
        elif isinstance(x, dict):
            ov(x.get('own_ov'))
            if not f.endswith('/cutlist.json'):             # 切機位的底稿是一整條連續的聲音，不能切開：由後面的步驟重做
                if x.get('audio_pieces'): x['audio_pieces'] = pieces(x['audio_pieces'])
                for r in x.get('clips') or []:
                    if isinstance(r.get('src_s'), (int, float)) and seam_at(op, r['src_s']) is not None: r['src_s'] = seam_at(op, r['src_s'])
                for k in ('cuts_applied', 'keeps_applied'):
                    for r in x.get(k) or []:
                        a, b = seam_at(op, r[0]), seam_at(op, r[1], True)
                        if a is not None and b is not None and b > a: r[0], r[1] = a, b
        box[q] = (x, dict(ensure_ascii=False, indent=1))
    p = os.path.join(proj, 'talk', 'cuts_shift.json')
    if os.path.isdir(os.path.dirname(p)): _p, new = cuts_log(proj, {'seam': op, 'now': now}); box[p] = ((box[p][0] if p in box else new[:-1]) + new[-1:], dict(ensure_ascii=False))
    return n


def edit_paths(proj):
    """原始剪輯清單（2026-11-04 作者：拖進軌道就能剪）：還沒跑流程（沒有 speaker_switch/cutlist.json）、但已有 talk/cutlist_raw.json 時，
    時間軸剪輯（手動剪／加回、剪刀、拖接點、換機位）改用 talk/ 下的一組檔，不碰流程產物；跑完流程有了 cutlist.json 就回到正式那組（優先）。
    base＝套用刪除前的清單、final＝預覽／剪輯用的清單、hist＝timeline_edit 歷史、manual＝手動剪／加回、ov_key＝talk.apply 裡的換機位清單欄位。"""
    S, T = os.path.join(proj, 'speaker_switch'), os.path.join(proj, 'talk')
    if os.path.exists(os.path.join(S, 'cutlist.json')) or not os.path.exists(os.path.join(T, 'cutlist_raw.json')):
        return {'raw': False, 'base': os.path.join(S, 'cutlist.json'), 'final': os.path.join(S, 'cutlist_final.json'), 'hist': os.path.join(S, 'timeline_edits.json'),
                'backup': os.path.join(S, 'cutlist_final.before_edit.json'), 'manual': os.path.join(T, 'manual_cuts.json'), 'ov_key': 'overrides'}
    return {'raw': True, 'base': os.path.join(T, 'cutlist_raw.json'), 'final': os.path.join(T, 'cutlist_manual.json'), 'hist': os.path.join(T, 'timeline_edits_manual.json'),
            'backup': os.path.join(T, 'cutlist_manual.before_edit.json'), 'manual': os.path.join(T, 'manual_cuts_raw.json'), 'ov_key': 'overrides_raw'}


# ---- 主混音偏移與快取（2026-11-04：作者用修過、裁過頭的主混音，聲音比畫面早 4.157 秒）----
def file_sig(path):
    """來源檔簽章：完整路徑＋大小＋修改時間。快取要跟它對得上才沿用。"""
    try:
        st = os.stat(path)
        return '%s|%d|%d' % (os.path.normcase(os.path.abspath(path)), st.st_size, int(st.st_mtime))
    except OSError:
        return ''


def lv_extra(channel=None, stream=None):
    """cached_levels 的 extra：聲道／stream 進簽章（2026-11-20 mtp0 P0）。兩個都沒指定回空字串＝簽章跟以前相同，舊快取照用。"""
    if channel is None and stream is None: return ''
    return 'ch=%s|st=%s' % ('' if channel is None else int(channel), '' if stream is None else int(stream))


def cached_levels(json_path, src, make, extra=''):
    """音量包絡快取：旁邊放 <json>.src 記來源簽章；換了檔（路徑／大小／時間不同）或 extra（聲道／stream，見 lv_extra）不同就重算。"""
    sig, sp = file_sig(src), json_path + '.src'
    if sig and extra: sig += '|' + extra
    if sig and os.path.exists(json_path) and os.path.exists(sp):
        try:
            if open(sp, encoding='utf-8').read().strip() == sig:
                return json.load(open(json_path))
        except Exception:
            pass
    lv = make()
    _save_json(json_path, lv, None)                                      # -77 再檢查：原子寫（以前直接寫，寫到一半被取消／當機＝留下半份，之後字幕與每一次手動剪都讀不了）
    open(sp, 'w', encoding='utf-8').write(sig)
    g = LV_GAPS.get(os.path.abspath(src)) if src else None                  # 聲音時間戳的缺口（track_levels 補成靜音的地方）記在旁邊，lv_gaps 讀
    try:
        if g: json.dump(g, open(json_path + '.gaps', 'w'))
        elif os.path.exists(json_path + '.gaps'): os.remove(json_path + '.gaps')
    except OSError: pass
    return lv


def lv_shared(spec, proj, path, channel=None, stream=None, ffmpeg='ffmpeg'):
    """syncfix：一支檔的音量包絡全專案共用一份（接續錄聲音、對時、機位判斷都讀它；數值＝track_levels 原樣）。整支混合、第一條音軌＝機位判斷本來就在用的 lv_cam_<檔名>_<雜湊>.json。"""
    if stream is None and audio_streams(path, load_tools().get('ffprobe')) <= 1: stream = 0      # 只有一條音軌：不指定＝第一條
    p = lv_shared_path(spec, proj, path, channel, stream)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    return cached_levels(p, path, lambda: track_levels(path, channel, stream, ffmpeg, 0.0, None), lv_extra(channel, stream))


def lv_shared_path(spec, proj, path, channel, stream):
    """lv_shared 的快取檔在哪（stream 已經定好：只有一條音軌時是 0）"""
    p = lv_cam_path(spec, proj, os.path.abspath(path))
    if channel is not None or stream != 0: p = '%s_c%s_s%s.json' % (os.path.join(os.path.dirname(p), 'lv_sync_' + os.path.basename(p)[7:-5]), 'x' if channel is None else int(channel), 'x' if stream is None else int(stream))
    return p


def lv_gaps(spec, proj, path, channel=None, stream=None):
    """這支檔的聲音時間戳有沒有缺口（lv_shared 量音量時順便記的）→ [(位置秒, 長度秒)…]；沒有、還沒量過＝[]"""
    try:
        if stream is None and audio_streams(path, load_tools().get('ffprobe')) <= 1: stream = 0
        return [tuple(x) for x in load_json(lv_shared_path(spec, proj, path, channel, stream) + '.gaps')]
    except Exception: return []


def lv_ahead(jobs, n=4):
    """幾支檔同時讀（各自一個 ffmpeg；數值跟一支一支讀完全相同）。jobs＝不帶參數的函式；讀不到的略過，之後真的要用時照常報錯。回結果（失敗＝None）。"""
    from concurrent.futures import ThreadPoolExecutor
    def go(f):
        try: return f()
        except Exception: return None
    if not jobs: return []
    with ThreadPoolExecutor(min(n, len(jobs))) as ex: return list(ex.map(go, jobs))


# ---- 音量包絡清單＋缺檔補算（2026-11-11 #24）：rescan／cam_assign 的 retire() 會把 lv_*.json 改名成 .old，只有 cleanup 會重產 → 波形／貼齊靜音全失效。
# 讀包絡的地方改成「缺檔就現場算」：主混音＝main_audio()（已對齊錄音機時間）＋podcast.main_audio.channel；講話者＝audio.file／channel／stream；
# 攝影機機內聲＝lv_cam_<檔名>_<路徑雜湊8碼>.json（攝影機時間，stream 0，跟 cam_assign 同一份快取）----
def lv_cam_path(spec, proj, src):
    import hashlib
    p = source_path(spec, {'source': src})
    hk = hashlib.sha1(os.path.normcase(os.path.abspath(p)).replace('\\', '/').encode('utf-8')).hexdigest()[:8]
    return os.path.join(proj, 'talk', 'lv_cam_%s_%s.json' % (os.path.splitext(os.path.basename(src))[0], hk))


def level_targets(spec, proj, cams=True):
    """[{key, json, src, channel, stream}]：key＝預覽音軌 key（mix／講話者名）或 'cam:<軌 key>'（全景 wide、特寫＝cam_groups 的 key）。"""
    T = os.path.join(proj, 'talk'); pc = spec.get('podcast') or {}; out = []
    ma = main_audio(spec, proj)
    if ma and os.path.exists(ma): out.append({'key': 'mix', 'json': os.path.join(T, 'lv_main.json'), 'src': ma, 'channel': main_channel(spec, ma), 'stream': None})
    for sp in pc.get('speakers') or []:
        af = (sp.get('audio') or {}).get('file') or ''
        if af and os.path.exists(af):
            a = spk_audio(spec, proj, sp)                                        # mix90：有對齊（offset_s／drift_ppm）＝讀對齊檔
            out.append({'key': sp['name'], 'json': os.path.join(T, 'lv_%s.json' % sp['name']), 'src': a['file'], 'channel': a['channel'], 'stream': a['stream']})
    if cams:
        cl = ([{'key': 'wide', 'source': pc['wide']['camera']}] if (pc.get('wide') or {}).get('camera') else []) + cam_groups(pc)
        for c in cl:
            p = source_path(spec, {'source': c['source']})
            if os.path.exists(p):
                raw = lv_cam_path(spec, proj, c['source']); out.append({'key': 'cam:' + c['key'], 'json': cam_lv_file(p, raw, proj), 'src': p, 'channel': None, 'stream': 0, 'raw': raw})
    return out


def target_levels(t, ffmpeg=None):
    """算（或讀快取）一個 level_targets 項目。"""
    ff = ffmpeg or load_tools().get('ffmpeg', 'ffmpeg'); js = t.get('raw') or t['json']
    lv = cached_levels(js, t['src'], lambda: track_levels(t['src'], t['channel'], t['stream'], ff, 0.0, None), lv_extra(t['channel'], t['stream']))
    return lv if js == t['json'] else load_json(cam_lv_file(t['src'], js))


def main_levels(spec, proj):
    """主混音包絡（lv_main.json）；缺檔就算（給 apply_cuts／cam_thumbs 等「只讀 lv_main」的地方用）。沒有主混音＝None。"""
    t = next((x for x in level_targets(spec, proj, cams=False) if x['key'] == 'mix'), None)
    if not t: return None
    if os.path.exists(t['json']):
        try: return json.load(open(t['json']))
        except Exception: pass
    return target_levels(t)


def ensure_levels(proj, keys=None):
    """把缺檔的包絡補齊（只補不存在的檔；已存在的不重算）。keys＝只補這些 key。回傳補了哪些 key。"""
    spec = load_spec(proj); done = []
    os.makedirs(os.path.join(proj, 'talk'), exist_ok=True)
    for t in level_targets(spec, proj):
        if keys and t['key'] not in keys: continue
        if os.path.exists(t['json']): continue
        try: target_levels(t); done.append(t['key'])
        except Exception as e: print('包絡補算失敗', t['key'], e, flush=True)
    return done


def has_sound(path, ffprobe=None):
    """影片／音檔有沒有任何一條音軌。只有 ffprobe 成功、而且一條都沒有才回 False；讀不到（壞檔、找不到 ffprobe）回 True，讓原本的錯誤照常冒出來。"""
    if stalled(path): return True
    try:
        r = subprocess.run([ffprobe or load_tools().get('ffprobe', 'ffprobe'), '-v', 'error', '-select_streams', 'a', '-show_entries', 'stream=index', '-of', 'csv=p=0', path], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=min(60, READ_STALL_S))
        return bool(r.returncode or (r.stdout or '').strip())
    except subprocess.TimeoutExpired: stall_mark(path); return True
    except Exception: return True


def audio_channels(path, ffprobe=None):
    """音檔第一條音軌的聲道數（ffprobe；失敗回 0）。結果依路徑＋大小＋時間記在記憶體，同一程序不重問。"""
    key = file_sig(path)
    if key in _CH_CACHE: return _CH_CACHE[key]
    n = 0
    try:
        fp = ffprobe or load_tools().get('ffprobe') or ((load_tools().get('ffmpeg') or 'ffmpeg').replace('ffmpeg', 'ffprobe'))
        r = probe_run(path, [fp, '-v', 'error', '-select_streams', 'a:0', '-show_entries', 'stream=channels', '-of', 'csv=p=0', path], capture_output=True, text=True, timeout=30)
        n = int((r.stdout.strip().splitlines() or ['0'])[0] or 0)
    except Exception:
        n = 0
    if key: _CH_CACHE[key] = n
    return n


_CH_CACHE = {}


def audio_streams(path, ffprobe=None):
    """檔案裡有幾條音訊 stream（ffprobe；失敗回 0），依路徑＋大小＋時間記在記憶體"""
    key = ('n', file_sig(path))
    if key in _CH_CACHE: return _CH_CACHE[key]
    try:
        fp = ffprobe or load_tools().get('ffprobe') or ((load_tools().get('ffmpeg') or 'ffmpeg').replace('ffmpeg', 'ffprobe'))
        r = probe_run(path, [fp, '-v', 'error', '-select_streams', 'a', '-show_entries', 'stream=index', '-of', 'csv=p=0', path], capture_output=True, text=True, timeout=30)
        n = len([x for x in r.stdout.splitlines() if x.strip()])
    except Exception:
        n = 0
    _CH_CACHE[key] = n
    return n


def cam_lag(path, proj=None, ffprobe=None):
    """這支檔的聲音比檔案開頭（第一個畫面）晚幾秒開始；沒有晚、沒有聲音、讀不到＝0.0。
    音量包絡（track_levels）從第一個聲音樣本算起、不含這段空白 → 包絡時間＋cam_lag＝檔案時間（畫面、播放、交棒用的那把尺）。
    看第一個解得出來的聲音影格，不看 start_time 欄（AAC 前導會讓兩者差幾十毫秒）。proj＝有給就記在專案的 probe_cache。"""
    if stalled(path): return 0.0
    def fn(p):
        try:
            r = subprocess.run([ffprobe or load_tools().get('ffprobe', 'ffprobe'), '-v', 'error', '-select_streams', 'a:0', '-read_intervals', '%+#5', '-show_entries', 'frame=pts_time,best_effort_timestamp_time:format=start_time', '-of', 'json', p],
                               capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=min(60, READ_STALL_S))
            if r.returncode: return None
            j = json.loads(r.stdout or '{}'); fr = j.get('frames') or []
            if not fr: return 0.0
            t = float(fr[0].get('pts_time') or fr[0].get('best_effort_timestamp_time')) - float((j.get('format') or {}).get('start_time') or 0)
            return round(t, 4) if t >= CAM_LAG_MIN_S else 0.0
        except subprocess.TimeoutExpired: stall_mark(p); return None
        except Exception: return None
    key = ('lag', file_sig(path))
    if key not in _CH_CACHE:
        v = probe_cache(os.path.join(proj, 'preview', 'probe_cache.json'), 'cam_lag', path, fn) if proj else fn(path)
        if v is None: return 0.0
        _CH_CACHE[key] = v
    return _CH_CACHE[key]


CAM_LAG_MIN_S = 0.005            # 不到 5 毫秒不算（同主混音偏移的門檻）


def lag_pad(lv, lag):
    """音量包絡前面補上聲音還沒開始的那幾格 → 從檔案開頭算起；不到半格＝原樣。"""
    n = int(round(float(lag or 0) / FRAME_S)); return [-120.0] * n + list(lv) if n > 0 else lv


def cam_lv_file(path, lv_json, proj=None):
    """攝影機包絡 lv_cam_*.json（從第一個聲音樣本算起）→ 從檔案開頭算起的那一份，給拿偏移去對的地方讀（波形、機位判斷）。
    聲音沒有晚開始＝就是原本那個檔；有＝旁邊另存 <原名>_pic.json。原本那份還沒算出來時只回檔名。"""
    lag = cam_lag(path, proj)
    if int(round(lag / FRAME_S)) < 1: return lv_json
    out = lv_json[:-5] + '_pic.json'
    if os.path.exists(lv_json):
        st = os.stat(lv_json); cached_levels(out, path, lambda: lag_pad(load_json(lv_json), lag), 'lag=%.4f|%d|%d' % (lag, st.st_size, st.st_mtime_ns))
    return out


def audio_float(path, stream=None, proj=None, ffprobe=None):
    """這條音軌是不是浮點 PCM（32-bit float 錄音機：峰值可以超過 0 dBFS，轉成整數會被削掉）。讀不到＝False。proj 有給就記在專案的 probe_cache。"""
    if stalled(path): return False
    def fn(p):
        try:
            r = probe_run(p, [ffprobe or load_tools().get('ffprobe', 'ffprobe'), '-v', 'error', '-select_streams', 'a:%d' % int(stream or 0), '-show_entries', 'stream=codec_name', '-of', 'csv=p=0'] + wav_in(p),
                               capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=60)
            return None if r.returncode else ((r.stdout or '').strip().splitlines() or [''])[0].strip().startswith('pcm_f')
        except Exception: return None
    return bool(probe_cache(os.path.join(proj, 'preview', 'probe_cache.json'), 'afloat%s' % ('' if stream is None else stream), path, fn) if proj else fn(path))


LR_INV = {'corr': -0.8, 'db': 6.0, 'seg_s': 10.0, 'segs': 6, 'active_db': -50.0, 'min_frames': 25}


def lr_inverted(path, stream=None, proj=None, ffmpeg=None, ffprobe=None):
    """2 聲道的左右是不是「同一個聲音、極性相反」（平衡線接進立體聲孔的接線問題）：兩邊一相加就互相抵銷，逐字稿與各種單聲道分析會讀到靜音。
    抽最多 6 段各 10 秒、16 kHz：有聲音的格子裡取樣相關 ≤ −0.8、兩邊音量差 < 6 dB 才算。不是 2 聲道、讀不到、整段沒聲音＝False。proj 有給就記在專案的 probe_cache。"""
    if stalled(path): return False
    def fn(p):
        try:
            import numpy as np
            fp = ffprobe or load_tools().get('ffprobe', 'ffprobe'); ff = ffmpeg or load_tools().get('ffmpeg', 'ffmpeg'); st = int(stream or 0)
            r = probe_run(p, [fp, '-v', 'error', '-select_streams', 'a:%d' % st, '-show_entries', 'stream=channels:format=duration', '-of', 'json'] + wav_in(p), capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=60)
            if r.returncode: return None
            j = json.loads(r.stdout or '{}')
            if int(((j.get('streams') or [{}])[0]).get('channels') or 0) != 2: return False
            dur = float((j.get('format') or {}).get('duration') or 0); W = LR_INV['seg_s']; n = LR_INV['segs'] if dur >= LR_INV['segs'] * W else max(1, int(dur // W)); xs = []
            for t0 in ([0.0] if dur <= W else [max(0.0, (dur - W) * (i + 0.5) / n) for i in range(n)]):
                q = probe_run(p, [ff, '-nostdin', '-v', 'error', '-ss', '%.2f' % t0, '-t', '%g' % W] + wav_in(p) + ['-vn', '-map', '0:a:%d' % st, '-af', 'aresample=16000', '-f', 'f32le', '-'], capture_output=True, timeout=120)
                if q.returncode == 0 and len(q.stdout) >= 8 * 320: xs.append(np.frombuffer(q.stdout[:len(q.stdout) // 8 * 8], np.float32).reshape(-1, 2).astype('float64'))
            if not xs: return None
            X = np.concatenate(xs); N = len(X) // 320; F = X[:N * 320].reshape(N, 320, 2); D = 10 * np.log10((F ** 2).mean(1) + 1e-12); act = D.max(1) > LR_INV['active_db']
            if act.sum() < LR_INV['min_frames']: return False
            A = F[act]; l, r_ = A[:, :, 0].ravel(), A[:, :, 1].ravel()
            if l.std() <= 0 or r_.std() <= 0: return False
            return bool(float(np.corrcoef(l, r_)[0, 1]) <= LR_INV['corr'] and abs(10 * np.log10((l ** 2).mean() + 1e-12) - 10 * np.log10((r_ ** 2).mean() + 1e-12)) < LR_INV['db'])
        except Exception: return None
    key = ('lrinv', file_sig(path), stream)
    if key in _CH_CACHE: return _CH_CACHE[key]
    if not path or not os.path.exists(path): return False
    v = probe_cache(os.path.join(proj, 'preview', 'probe_cache.json'), 'lrinv%s' % ('' if stream is None else stream), path, fn) if proj else fn(path)
    if v is None: return False
    _CH_CACHE[key] = bool(v); return bool(v)


def _audio_key(a):
    """收音來源的去重鍵：（檔, 聲道, stream）——同一個多聲道檔的不同聲道是不同的來源（2026-11-20 mtp0 P0）。"""
    f = (a or {}).get('file') or ''
    return (os.path.normcase(os.path.normpath(f)), (a or {}).get('channel'), (a or {}).get('stream')) if f else None


def main_channels(spec):
    """podcast.main_audio 指定的聲道清單（0 起算）：channels（清單）優先，其次 channel（單一）；都沒有＝[]（用整檔）。"""
    ma = get_path(spec, 'podcast.main_audio', {}) or {}
    chs = ma.get('channels')
    if isinstance(chs, (list, tuple)) and chs: return [int(c) for c in chs]
    c = ma.get('channel')
    return [int(c)] if c is not None else []


def main_channel(spec, src):
    """量主混音音量時要不要再取聲道：src 是原檔（沒實體化）才回聲道（單一聲道；清單＝多聲道相加不取單軌，回 None），
    src 是 main_audio() 實體化的檔（talk/main_aligned.wav，聲道已取好）一律 None——各步驟對 main_audio.channel 的解讀一致（B9）。"""
    chs = main_channels(spec)
    if len(chs) != 1 or not src: return None
    orig = get_path(spec, 'podcast.main_audio.file', '') or ''
    if orig and os.path.normcase(os.path.normpath(src)) == os.path.normcase(os.path.normpath(orig)): return chs[0]
    return None


def main_audio_src(spec):
    """主混音來源檔（未對齊）。有指定 podcast.main_audio.file 就用它（跟以前完全一樣）；
    沒指定時的退路（2026-11-15 #25：初次使用者只有相機＋一支麥克風，檔名不會有 mix）：
    只有一個收音來源 → 用它；完全沒有收音檔 → 用全景攝影機的聲音（沒全景時只有一台特寫才用它）；
    好幾個收音來源 → 不猜，回空字串（no_main_audio_msg 會請使用者指定）。
    收音來源＝（檔, 聲道, stream）去重（2026-11-20 mtp0 P0）：兩位講話者指到同一個多聲道檔的不同聲道＝兩個來源；
    唯一的來源若是多聲道檔的某一聲道、或整檔聲道 >2（多軌錄音），都不是主混音，回空字串。"""
    src = get_path(spec, 'podcast.main_audio.file', '') or ''
    if src: return src
    if automix_on(spec): return ''                                       # mix90：自動混音沒有「來源檔」（main_audio() 直接產生）
    pc = spec.get('podcast') or {}; sps = pc.get('speakers') or []; auds = []; keys = []
    for s in sps:
        a = s.get('audio') or {}; k = _audio_key(a)
        if k and k not in keys: keys.append(k); auds.append(a)
    if auds:
        if len(auds) > 1: return ''
        a = auds[0]
        if a.get('channel') is not None: return ''
        if os.path.exists(a['file']) and audio_channels(a['file']) > 2: return ''
        return a['file']
    w = (pc.get('wide') or {}).get('camera') or ''
    cams = [w] if w else list(dict.fromkeys(s['camera'] for s in sps if s.get('camera')))
    return source_path(spec, {'source': cams[0]}) if len(cams) == 1 else ''


def no_main_audio_msg(spec):
    """找不到主音訊時給初學者看的一行話（流程步驟失敗備註只顯示最後一行）。"""
    n = len({_audio_key(s.get('audio')) for s in (get_path(spec, 'podcast.speakers', []) or []) if _audio_key(s.get('audio'))})
    if automix_on(spec): return AM_TX['nosrc'] + '：在編輯器把講話者的收音檔拖到時間軸的講話者音軌，再重跑一次。'
    if n > 1: return msg('cm.075') % n
    src = get_path(spec, 'podcast.main_audio.file', '') or ''
    if src: return msg('cm.076') % os.path.basename(src)
    return msg('cm.077')


def main_audio(spec, proj, ffmpeg=None):
    """全流程聽的主混音（已對齊錄音機時間）：main_base 那支；總混音是相機的聲音、中間缺一段時，缺的地方用講者分軌補上（main_filled，77-g2）。沒有缺＝就是 main_base 的路徑，跟以前一樣。"""
    root = parent_root(proj)
    if root != proj: spec, proj = load_spec(root), root
    base = main_base(spec, proj, ffmpeg)
    return main_filled(spec, proj, base, ffmpeg) if base else base


def main_base(spec, proj, ffmpeg=None):
    """回傳『已對齊錄音機時間』的主混音路徑，缺段不補（沒指定時用 main_audio_src 的退路）。
    podcast.main_audio.offset_s（同步步驟自動量）：主混音時間 = 錄音機時間 + offset_s。
    偏移 ≥ 5ms 時產生 <專案>/talk/main_aligned.wav（48k、24-bit；來源是 32-bit float 就維持浮點；前面補靜音或裁掉），之後全流程都讀它；
    那支檔正被別的程式開著換不掉時改用備用檔名（main_aligned.alt<N>.wav，見 put_file）——一律用這裡回傳的路徑，不要自己拼檔名。
    偏移為 0 就直接用原檔。原檔不動。子專案：照母專案的設定、檔放母專案（全家共用一份）。"""
    root = parent_root(proj)
    if root != proj: spec, proj = load_spec(root), root
    if automix_on(spec): return am_call_automix(spec, proj, ffmpeg)  # mix90：沒有總混音 → 自動混音（已在錄音機時間上）
    src = main_audio_src(spec)
    explicit = bool(get_path(spec, 'podcast.main_audio.file', ''))
    off = float(get_path(spec, 'podcast.main_audio.offset_s', 0) or 0) if explicit else 0.0
    mst = get_path(spec, 'podcast.main_audio.stream', None) if explicit else None      # ses93 L13：主混音是影片的第 N 條音軌（0 起算）
    chs = main_channels(spec) if explicit else []                    # 指定了聲道（B7／B9）：實體化成取好聲道的檔，之後各步驟（逐字稿、音量、切點、匯出）都讀它
    inv = bool(src and not chs and os.path.exists(src) and lr_inverted(src, mst, proj, ffmpeg) and (mst is not None or audio_streams(src) <= 1))      # 量過的記在專案快取：平常不多開程序
    if inv: chs = [0]                                                # 左右反相（接線問題）：混成單聲道會互相抵銷、逐字稿整段空白 → 只取左聲道（兩邊相同），之後各步驟都讀這支
    if not src or not os.path.exists(src) or (abs(off) < 0.005 and not chs and mst is None):
        return src
    import subprocess
    out = os.path.join(proj, 'talk', 'main_aligned.wav')
    flt = audio_float(src, mst, proj)                                # 32-bit float 的來源：對齊檔也用浮點，超過 0 dBFS 的峰值才不會被削掉（以前一律 24-bit）
    sig = '%s|off=%.4f' % (file_sig(src), off)
    if chs: sig += '|ch=' + ','.join(str(c) for c in chs)           # 沒指定聲道時簽章跟以前相同
    if mst is not None: sig += '|st=%d' % int(mst)
    if flt: sig += '|f32'
    got = made_file(out, sig)
    if got: return got
    os.makedirs(os.path.dirname(out), exist_ok=True)
    ff = ffmpeg or load_tools().get('ffmpeg', 'ffmpeg')
    n = int(round(abs(off) * 48000)); fl = []
    if len(chs) == 1: fl.append('pan=stereo|c0=c%d|c1=c%d' % (chs[0], chs[0]))        # 單一聲道也輸出雙聲道（兩邊相同）：匯出宣告 2 聲道（B8）、預覽／逐字稿都照舊
    elif len(chs) == 2: fl.append('pan=stereo|c0=c%d|c1=c%d' % (chs[0], chs[1]))
    elif chs: fl.append('pan=mono|c0=%s' % '+'.join('c%d' % c for c in chs))
    fl.append('aresample=48000')
    if abs(off) >= 0.005: fl.append(('adelay=delays=%dS:all=1' % n) if off < 0 else ('atrim=start_sample=%d,asetpts=PTS-STARTPTS' % n))
    af = ','.join(fl)
    tmp = '%s.%d.tmp.wav' % (out, os.getpid())
    print('主混音%s%s → %s' % ('對齊錄音機時間（偏移 %+.3f 秒）' % off if abs(off) >= 0.005 else '', ('取聲道 %s' % chs) if chs else '', out), flush=True)
    if inv: print('⚠ ' + msg('audioq.mainInv'), flush=True)
    try: media_write([ff, '-nostdin', '-v', 'error', '-y', '-i', src, '-vn'] + (['-map', '0:a:%d' % int(mst)] if mst is not None else []) + ['-af', af, '-c:a', 'pcm_f32le' if flt else 'pcm_s24le', '-rf64', 'auto', tmp], src, tmp)   # -rf64 auto：多聲道長錄音超過 4 GB 時檔頭才不會壞
    except BaseException:
        try: os.remove(tmp)
        except OSError: pass
        raise
    return put_file(tmp, out, sig)


# ---- mix90：沒有總混音時自動生成（2026-11-20 作者同意 ★1–★9；規格 內部開發報告）----
# 拆法 C（2026-12-05）：這裡只留對齊／量測工具與開關（開源）；混音判斷（am_analyze、am_events、am_fine*、am_wave、am_render、automix…）
# 在保密模組 core/automix.py（Python 版）／atro-alg automix（Rust 版），一律經 am_mod()／am_call_* 叫，找不到就當沒有自動混音。
# podcast.main_audio = {"file": "", "auto": true, "automix": {"strength": "標準"}, "clock": {...av_sync 寫}}；
# speakers[].audio.offset_s／drift_ppm（av_sync 寫；來源時間＝錄音機秒×(1+ppm·1e-6)＋offset_s，同攝影機的符號）。
# 主混音照舊實體化成 talk/main_aligned.wav（雙聲道兩邊相同、48k、24-bit），可追溯的參數與量測寫 talk/automix.json。
AM_STRENGTH = {'輕': 1.0, '標準': 2.0, '強': 3.0}          # 強度（使用者只選這三檔）
AM = {'version': 1, 'lufs': -24.0, 'frame': 960, 'hpf_hz': 80, 'block_frames': 3000, 'dom_min': 0.3,   # 開源用到的（版本＝簽章、目標響度預設、20 ms 格、高通、分塊、每人一支麥的門檻）；其餘判斷門檻在 automix.AM
      'dup_frac': 0.8, 'dup_band_db': 6.0, 'dup_min_s': 1.5}                           # am_same（同一人兩份）
AM_TX = {'mixing': '自動混音 %d%%', 'done': '自動混音完成：%d 人、響度 %.1f LUFS', 'gap': '%s %s～%s 沒有收音', 'pause': '停頓時底噪 %.0f dBFS（高於 %.0f）：切點可能找不到靜音，建議強度改「強」或檢查麥克風',
         'clamp': '%s 的音量差太多（需要補 %+.0f dB，只補到 %+.0f）：可能收錯音或麥克風掉了', 'dom': '看起來不是每人一支麥（主導比例 %.2f）', 'wide': '改用全景機的聲音當主混音',
         'few': '%s 幾乎沒有自己講話的段落，音量用估的', 'nosrc': '沒有可用的收音來源，無法自動混音',
         'bk': '（備援）', 'pair': '%s：內錄與接收器是同一個人，%s 當主、%s 當備援（延遲差 %+.1f ms）',
         'drop': '無線斷訊 %d 處（已用備援補 %d 處）', 'rustle': '疑似衣服摩擦 %d 處（只回報、沒處理）'}


# ---- 總混音缺段用講者分軌補（77-g2，2026-12-23，客戶）----
# 沒有獨立錄音機、總混音＝全景機的機頂麥時：全景機停錄、後半段的檔壞掉、機頂麥那段沒開 → 總混音那段沒有聲音（或提早結束），其他相機明明還在收音。
# 做法：量總混音（main_base）與各人分軌的音量，找出「總混音沒聲音、分軌有聲音」的段落，用分軌混音補進 talk/main_filled.wav；main_audio() 回這支，
# 所以逐字稿、時間軸長度、預覽、整支 MP4、交棒都一起有那一段。沒有缺＝什麼都不做（路徑、檔案跟以前一樣）。
# 只在總混音來自相機時做：獨立錄音機的總混音照 12/23 [len2] 的決定（時間軸到總混音為止）。位置沒把握的麥（待確認清單的 src:）不拿來補，免得補錯位置。
FILL = {'v': 1, 'quiet_db': -70.0, 'min_s': 5.0, 'dig_db': -100.0, 'dig_min_s': 0.3, 'speech_db': -55.0, 'tail_s': 10.0, 'fade_s': 0.02}
_FILL_BAD = set()                                                         # 這個程序裡補失敗過的簽章：不重試、只講一次


def _fill_cam(spec):
    """總混音是哪台相機的聲音 → (主檔, 接好的紀錄或 None)；不是相機的聲音＝(None, None)。"""
    pc = spec.get('podcast') or {}; src = main_audio_src(spec); nk = lambda f: os.path.normcase(os.path.normpath(source_path(spec, {'source': f})))
    if not src or automix_on(spec): return None, None
    j = next((r for r in pc.get('cam_joins') or [] if nk(r['file']) == nk(src)), None)
    if j: return j['cam'], j
    cams = [(pc.get('wide') or {}).get('camera')] + [x.get('camera') for x in pc.get('speakers') or []] + [c.get('file') for c in pc.get('cameras') or [] if isinstance(c, dict)]
    return next((c for c in cams if c and nk(c) == nk(src)), None), None


def _fill_skip(pc):
    """位置沒把握、不能拿來補的講話者名字；主混音自己沒對上＝None（整個不補）。"""
    un = {k: u for k, u in (pc.get('sync_unsure') or {}).items() if isinstance(u, dict) and u.get('level') != 'mid'}
    if 'main_audio' in un: return None
    ks = [k for k in un if k.startswith('src:')] + [k for k, f in (pc.get('sync_fix') or {}).items() if k.startswith('src:') and isinstance(f, dict) and f.get('mode') == 'ignore']
    return {n for k in ks for n in k[4:].split('、')}


def _runs(mask, join=0):
    """連續為真的段落 [[起格, 迄格]…]；相距 join 格以內的併起來"""
    import numpy as np
    d = np.diff(np.concatenate([[0], np.asarray(mask).astype(int), [0]])); r = []
    for a, b in zip(np.where(d == 1)[0], np.where(d == -1)[0]):
        if r and a - r[-1][1] <= join: r[-1][1] = int(b)
        else: r.append([int(a), int(b)])
    return r


def fill_left(m, tracks, holes):
    """總混音沒有聲音、分軌那時候也沒在錄＝補不到、仍然靜音的段落 [(起格, 迄格)]（≥1 秒；77fix5，只拿來說明，不影響補哪裡）。"""
    import numpy as np
    n = max([len(m)] + [b for _, b, _w in holes]); one = int(round(1.0 / FRAME_S)); pad = lambda x: np.array(list(x[:n]) + [-120.0] * (n - len(x[:n]))); M = pad(m); T = np.full(n, -120.0)
    for t in tracks: T = np.maximum(T, pad(t))
    return [(a + p, a + q) for a, b in _runs(M <= FILL['quiet_db'], 10) for p, q in _runs((M[a:b] <= FILL['quiet_db']) & (T[a:b] <= -95.0))
            if q - p >= one and ((b - a) * FRAME_S >= FILL['min_s'] or (M[a + p:a + q] <= FILL['dig_db']).mean() > 0.9)]


def fill_holes(m, tracks, dead=False):
    """總混音包絡 m、各分軌包絡（都在錄音機時間、20 ms 一格）→ [(起格, 迄格, 原因)]。原因：stop＝沒在錄（純靜音）、silent＝有錄但沒聲音、end＝總混音提早結束。
    dead＝總混音那台相機後面還有壞掉的檔（確定缺後半段）：差 1 秒就補；否則差 FILL['tail_s'] 以上才補（別台晚幾秒停機是常態，照舊到總混音為止）。"""
    import numpy as np
    f = lambda s: int(round(s / FRAME_S)); n0 = len(m); n = max([n0] + [len(t) for t in tracks]); m = np.array(list(m) + [-120.0] * (n - n0)); T = np.full(n, -120.0)
    for t in tracks: T[:len(t)] = np.maximum(T[:len(t)], t)
    if (m[:n0] > FILL['quiet_db']).sum() < max(50, 0.02 * n0): return []             # 整支都沒聲音＝選錯檔或聲道（對時那邊會說），不是缺段
    runs = _runs; out = []; dig = m[:n0] <= FILL['dig_db']
    for a, b in runs(m[:n0] <= FILL['quiet_db'], 10):
        whole = b - a >= f(FILL['min_s']) and (T[a:b] > FILL['speech_db']).sum() >= 50
        for x, y in [(a, b)] if whole else [(a + p, a + q) for p, q in runs(dig[a:b], 0) if q - p >= f(FILL['dig_min_s'])]:
            on = np.where(T[x:y] > -95.0)[0]
            if len(on) >= f(FILL['dig_min_s']): out.append((x + int(on[0]), x + int(on[-1]) + 1, 'stop' if dig[x:y].mean() > 0.9 else 'silent'))
    if n - n0 >= f(1.0 if dead else FILL['tail_s']) and (T[n0:] > FILL['speech_db']).sum() >= 50:
        if out and out[-1][1] >= n0 - 1: out[-1] = (out[-1][0], n, out[-1][2])
        else: out.append((n0, n, 'end'))
    return out


def _fill_plan(spec, proj, base, ff, compute=True):
    """總混音缺哪幾段、用哪些分軌補：{'holes': [[起秒, 迄秒, 原因]…], 'left': [[起秒, 迄秒, '']…]＝補不到、仍然靜音的, 'sps': [講話者…], 'key'}；不適用或沒有缺＝None。結果記在 talk/main_fill.json（素材與偏移沒變不重量）。"""
    head, j = _fill_cam(spec); pc = spec.get('podcast') or {}; skip = _fill_skip(pc) if head else None
    if not head or skip is None or not base or not os.path.exists(base): return None
    sps, seen = [], {(os.path.normcase(os.path.abspath(main_audio_src(spec))), None, None)}
    for sp in pc.get('speakers') or []:
        a = sp.get('audio') or {}; k = (os.path.normcase(os.path.abspath(a.get('file') or '')), a.get('channel'), a.get('stream'))
        if not a.get('file') or sp.get('name') in skip or k in seen or not os.path.exists(a['file']): continue
        seen.add(k); sps.append(sp)
    if not sps: return None
    parts = set(j['parts'] if j else [head]); left = [c['file'] for c in cam_more(pc).get(head) or [] if c['file'] not in parts]
    key = json.dumps([FILL, file_sig(base), [[file_sig(sp['audio']['file']), sp['audio'].get('channel'), sp['audio'].get('stream'), round(float(sp['audio'].get('offset_s') or 0), 5), round(float(sp['audio'].get('drift_ppm') or 0), 3)] for sp in sps], sorted(left)], ensure_ascii=False)
    jp = os.path.join(proj, 'talk', 'main_fill.json')
    try: d = load_json(jp)
    except Exception: d = {}
    if d.get('key') != key or (compute and 'left' not in d):                        # left：77fix5 才有，舊的紀錄補量一次
        if not compute: return None
        def bad(f):
            try: return _cam_probe(source_path(spec, {'source': f}), None, load_tools().get('ffprobe', 'ffprobe'))['dur'] <= 0
            except Exception: return True
        al = [spk_audio(spec, proj, sp, ff) for sp in sps]; lv = [lv_shared(spec, proj, a['file'], a.get('channel'), a.get('stream'), ff) for a in al]
        ml = lv_shared(spec, proj, base, None, None, ff); hs = fill_holes(ml, lv, any(bad(f) for f in left)); sec = lambda x: round(x * FRAME_S, 2)
        d = {'key': key, 'holes': [[sec(a), sec(b), w] for a, b, w in hs], 'left': [[sec(a), sec(b), ''] for a, b in fill_left(ml, lv, hs)] if hs else []}
        os.makedirs(os.path.dirname(jp), exist_ok=True); save_json(jp, d, ensure_ascii=False, indent=1)
    return {'holes': d['holes'], 'left': d.get('left') or [], 'sps': sps, 'key': key} if d.get('holes') else None


def _fill_mix(spec, tracks, s, e, out, ff):
    """錄音機時間 s～e 秒的分軌混音 → out（48k 雙聲道，兩邊相同）。兩支以上先用自動混音（誰在講就開誰的，兩台相機都收到同一個人才不會有回音），做不出來就直接相加。"""
    import subprocess
    it = [(n, dict(a, ss=s, t=e - s), None) for n, a in tracks]
    if len(it) > 1 and e - s >= FILL['min_s']:
        try:
            if am_call_render(it, out, AM_STRENGTH['標準'], ff) and os.path.exists(out): return
        except Exception as ex: print('（補總混音缺段：自動混音做不出來，改成分軌直接相加：%s）' % str(ex)[-160:], flush=True)
    args, fl = [], []
    for i, (_, a, _p) in enumerate(it):
        x, pre = _am_in(a); m = x.index('-map'); args += x[:m]; fl.append('[%d:%s]%s,aresample=48000[t%d]' % (i, x[m + 1][2:], ','.join(pre), i))
    g = ';'.join(fl) + ';' + ''.join('[t%d]' % i for i in range(len(it))) + 'amix=inputs=%d:normalize=0:duration=longest,alimiter=limit=0.89:level=false:latency=1,pan=stereo|c0=c0|c1=c0[o]' % len(it)
    subprocess.run([ff, '-nostdin', '-v', 'error', '-y'] + args + ['-filter_complex', g, '-map', '[o]', '-c:a', 'pcm_s24le', out], check=True)


def main_filled(spec, proj, base, ffmpeg=None):
    """缺段補好的總混音（talk/main_filled.wav）；沒有缺、或補不了＝base。補不了會印 ⚠，不讓任何一步因此停住。"""
    import shutil, subprocess, tempfile
    ff = ffmpeg or load_tools().get('ffmpeg', 'ffmpeg'); tmpd = None; key = base
    try:
        pl = _fill_plan(spec, proj, base, ff)
        if not pl: return base
        key = pl['key']; out = os.path.join(proj, 'talk', 'main_filled.wav'); sig = 'fill|%s|%s' % (pl['key'], json.dumps(pl['holes']))
        got = made_file(out, sig)
        if got: return got
        if key in _FILL_BAD: return base
        import numpy as np
        tr = [(sp.get('name') or '', spk_audio(spec, proj, sp, ff)) for sp in pl['sps']]; lvs = [lv_shared(spec, proj, a['file'], a.get('channel'), a.get('stream'), ff) for _, a in tr]
        m = np.array(lv_shared(spec, proj, base, None, None, ff)); loud = lambda x: float(np.percentile(x[x > FILL['speech_db']], 90)) if (x > FILL['speech_db']).sum() >= 50 else None
        ref = loud(m); vid = os.path.splitext(base)[1].lower() != '.wav'; lag = cam_lag(base, proj) if vid else 0.0      # 原樣的影片：聲音比畫面晚一點開始，輸出照檔案時間（跟播放一樣），包絡從第一個聲音樣本算起
        tmpd = tempfile.mkdtemp(prefix='fill_', dir=os.path.join(proj, 'talk')); ch = audio_channels(base) or 2; ly = {1: 'mono', 2: 'stereo'}.get(ch, '%dc' % ch); args, fl = [], []
        for i, (s, e, _w) in enumerate(pl['holes'], 1):
            a, b = int(round(s / FRAME_S)), int(round(e / FRAME_S)); use = [t for t, v in zip(tr, lvs) if (np.array(v[a:b] or [-120.0]) > -95.0).sum() >= 15]; w = os.path.join(tmpd, '%d.wav' % i)
            _fill_mix(spec, use, s, e, w, ff); v = loud(np.array(track_levels(w, 0, None, ff, 0.0, None))); g = max(-20.0, min(20.0, ref - v)) if ref is not None and v is not None else 0.0      # 補的段落跟前後的總混音一樣大聲
            args += ['-i', w]; F = FILL['fade_s']
            fl.append('[%d:a]volume=%.2fdB,alimiter=limit=0.89:level=false:latency=1,atrim=duration=%.4f,afade=t=in:d=%g,afade=t=out:st=%.4f:d=%g,pan=%s|%s,adelay=delays=%dS:all=1[f%d]' % (
                i, g, e - s, F, max(0.0, e - s - F), F, ly, '|'.join('c%d=c0' % c for c in range(ch)), int(round((s + lag) * 48000)), i))
        end = max(e for _, e, _w in pl['holes']); n = len(m) * FRAME_S; tail = ',apad=whole_len=%d' % int(round((end + lag) * 48000)) if end > n else ''
        g_ = '[0:a:0]aresample=48000%s%s[b];' % (':async=1:first_pts=0' if vid else '', tail) + ';'.join(fl) + ';[b]' + ''.join('[f%d]' % i for i in range(1, len(fl) + 1)) + 'amix=inputs=%d:normalize=0:duration=first:dropout_transition=0[o]' % (len(fl) + 1)
        tmp = '%s.%d.tmp.wav' % (out, os.getpid())
        print(msg('mainfill.make') % (len(fl), sum(e - s for s, e, _w in pl['holes'])), flush=True)
        subprocess.run([ff, '-nostdin', '-v', 'error', '-y', '-i', base] + args + ['-filter_complex', g_, '-map', '[o]', '-c:a', 'pcm_f32le' if audio_float(base, None, proj) else 'pcm_s24le', '-rf64', 'auto', tmp], check=True)
        return put_file(tmp, out, sig)
    except Exception as e:
        if key not in _FILL_BAD: print('⚠ ' + msg('mainfill.fail') % str(e)[-200:], flush=True)
        _FILL_BAD.add(key); return base
    finally:
        if tmpd: shutil.rmtree(tmpd, ignore_errors=True)


def main_fills(spec, proj, compute=True):
    """總混音缺、已用分軌補上的段落 [[起秒, 迄秒, 原因]…]（錄音機時間）；沒有＝[]。compute=False＝只看現成的紀錄，不量。"""
    root = parent_root(proj)
    if root != proj: spec, proj = load_spec(root), root
    try:
        if not _fill_cam(spec)[0]: return []
        pl = _fill_plan(spec, proj, main_base(spec, proj), load_tools().get('ffmpeg', 'ffmpeg'), compute)
        return pl['holes'] if pl and made_file(os.path.join(proj, 'talk', 'main_filled.wav'), 'fill|%s|%s' % (pl['key'], json.dumps(pl['holes']))) else []
    except Exception: return []


def fills_left(spec, proj):
    """有補、但沒補滿：分軌也沒在錄、仍然靜音的段落 [[起秒, 迄秒, '']…]；沒有補過＝[]"""
    root = parent_root(proj)
    if root != proj: spec, proj = load_spec(root), root
    if not main_fills(spec, proj): return []
    try: return _fill_plan(spec, proj, main_base(spec, proj), load_tools().get('ffmpeg', 'ffmpeg'))['left']
    except Exception: return []


def fills_note(iv, left=()):
    """補段的說明（影音對齊、輸出 MP4 印的那一行）；left＝補不到的"""
    a = lambda v: (len(v), sum(x[1] - x[0] for x in v), fills_text(v))
    return msg('mainfill.note') % a(iv) + (msg('mainfill.left') % a(left) if left else '')


def fills_text(iv):
    """[(起秒, 迄秒)…] → 「12:03–13:05、…」（最多列 3 段）"""
    return msg('ex.017').join('%s–%s' % (_mmss(x[0]), _mmss(x[1])) for x in iv[:3]) + ('…' if len(iv) > 3 else '')


def fills_on(holes, cl, head_s=0.0, fps_=None):
    """補的段落落在剪輯清單 cl 的時間軸哪裡：[(起秒, 迄秒)…]，被剪掉的不算；head_s＝片頭長度。"""
    out = []; pos = float(head_s); n = sum(int(c['frames']) for c in cl.get('clips') or [])
    for p in cl.get('audio_pieces') or [{'src_s': cl.get('start_s') or 0.0, 'frames': n}]:
        a = float(p['src_s']); d = float(frames_to_sec(int(p['frames']), fps_))
        for s, e, _w in holes:
            x, y = max(a, s), min(a + d, e)
            if y - x < 0.05: continue
            x, y = pos + x - a, pos + y - a
            if out and x - out[-1][1] < 0.05: out[-1] = (out[-1][0], y)
            else: out.append((x, y))
        pos += d
    return out


def am_hp(lv, frame_s=0.02, win_s=1.0):
    """20 ms 音量包絡（dB）→ 夾在 −70～−10、減掉 1 秒移動平均：只留音節級起伏。
    兩支領夾麥輪流講時，原始包絡的「誰在講」大節奏會讓錯的位移也很像（實測相關 0.39 > 正確位移 0.18）；去掉慢變化後只剩漏音帶來的共同音節。"""
    import numpy as np
    e = np.clip(np.asarray(lv, float), -70, -10); k = max(1, int(win_s / frame_s))
    return e - np.convolve(e, np.ones(k) / k, 'same')


def am_align(ref_lv, lv, range_s=60.0, frame_s=0.02, min_corr=0.3, points=10, win_s=60.0, search_s=0.3, tol_s=0.04, at=None):
    """收音來源 lv 對參考 ref_lv 的偏移（lv 時間＝ref 時間＋offset_s）與漂移（mix90）。都是 20 ms 音量包絡。at＝已經知道的偏移秒（env_locate 找到的）：不搜尋，只量那裡的相關與漂移。
    回 {offset_s, corr, reliable, drift:{apply, ppm, offset_s, points, ...}}；drift.apply＝擬合可靠且全片漂移 ≥ tol/2（同 av_sync.drift_fit 的規則）。"""
    import numpy as np, math
    r, c = am_hp(ref_lv, frame_s), am_hp(lv, frame_s); n = max(len(r), len(c)); R = int(range_s / frame_s)
    m = 1 << int(math.ceil(math.log2(len(r) + len(c) + 1)))
    cc = np.fft.irfft(np.conj(np.fft.rfft(r, m)) * np.fft.rfft(c, m), m)            # cc[L]＝Σ r[t]·c[t+L]
    lags = np.r_[np.arange(0, min(R, m // 2) + 1), np.arange(-min(R, m // 2 - 1), 0)]; vals = np.r_[cc[:min(R, m // 2) + 1], cc[m - min(R, m // 2 - 1):]]
    def corr_at(L, a=0, b=None):
        b = len(r) if b is None else b; t0, t1 = max(a, -L, 0), min(b, len(c) - L, len(r))
        if t1 - t0 < 50: return -1.0
        x, y = r[t0:t1], c[t0 + L:t1 + L]; return float(np.corrcoef(x, y)[0, 1]) if x.std() > 0 and y.std() > 0 else -1.0
    L = int(lags[int(np.argmax(vals))]) if at is None else int(round(at / frame_s)); v = corr_at(L)
    out = {'offset_s': round(L * frame_s, 4), 'corr': round(v, 3), 'reliable': v >= min_corr}
    if not out['reliable'] and at is None: return out                           # 已知位置（at）：整段只用一個位移算的相關會被漂移本身拉低（1 小時 60 ppm 就掉到門檻下），照樣逐點量；可不可靠由下面的點數與殘差把關
    W, S = int(win_s / frame_s), int(search_s / frame_s); lo, hi = max(0, -L), min(len(r), len(c) - L) - W; pts = []
    if hi > lo:
        fit = (float(L), 0.0); good = []
        for q in range(max(2, points)):
            t0 = lo + int((hi - lo) * q / max(1, points - 1)); ctr = int(round(fit[0] + fit[1] * t0)) if len(good) >= 2 else L
            vs = {k: corr_at(k, t0, t0 + W) for k in range(ctr - S, ctr + S + 1)}; k = max(vs, key=vs.get); x = float(k)
            if k - 1 in vs and k + 1 in vs:
                a_, b_ = vs[k - 1], vs[k + 1]; d = a_ - 2 * vs[k] + b_
                if d < 0: x = k + max(-0.5, min(0.5, 0.5 * (a_ - b_) / d))
            pts.append({'rec_s': round((t0 + W / 2) * frame_s, 1), 'offset_s': round(x * frame_s, 5), 'corr': round(vs[k], 3)})
            if vs[k] >= min_corr:
                good.append((t0, x))
                if len(good) >= 2:
                    xs, ys = [g[0] for g in good], [g[1] for g in good]; mx, my = sum(xs) / len(xs), sum(ys) / len(ys); sxx = sum((u - mx) ** 2 for u in xs)
                    b = sum((u - mx) * (w - my) for u, w in zip(xs, ys)) / sxx if sxx else 0.0; fit = (my - b * mx, b)
    dr = {'points': pts, 'apply': False, 'ppm': 0.0}; use = [p for p in pts if p['corr'] >= min_corr]
    while len(use) >= 3:
        xs, ys = [p['rec_s'] for p in use], [p['offset_s'] for p in use]; mx, my = sum(xs) / len(xs), sum(ys) / len(ys); sxx = sum((u - mx) ** 2 for u in xs)
        b = sum((u - mx) * (w - my) for u, w in zip(xs, ys)) / sxx if sxx else 0.0; a = my - b * mx; res = [abs(w - (a + b * u)) for u, w in zip(xs, ys)]
        k = max(range(len(use)), key=lambda i: res[i])
        if res[k] > tol_s / 2 and len(use) > 3: use = use[:k] + use[k + 1:]; continue
        full = n * frame_s; span = max(xs) - min(xs)
        dr.update(ppm_fit=round(b * 1e6, 2), offset_fit_s=round(a, 5), used=len(use), resid_max_s=round(max(res), 4), total_drift_s=round(b * full, 4))
        if max(res) > tol_s / 2: dr['why'] = msg('cm.078') % max(res)
        elif span < full / 3: dr['why'] = msg('cm.079') % span
        elif abs(b * full) < tol_s / 2: dr['why'] = msg('cm.080') % (b * full)
        else: dr.update(apply=True, ppm=round(b * 1e6, 3), offset_s=round(a, 5))
        break
    out['drift'] = dr; return out


# ---- syncfix（2026-12-22）：整條找位置（開機時間差多少都行）----
# 以前只在 ±60（重試 ±180）秒內、只比開頭一段：差幾分鐘、開頭沒人講話、續錄檔拍攝時間不準都找不到。
# 做法：短的那條切成很多小窗，每窗各自在長的那條整條找最像的位置（FFT、逐點正規化），再看「多少窗指到同一個偏移」。
# 單一窗可能碰巧像，好幾窗碰巧指到同一個偏移幾乎不可能 → 用票數判可靠，不靠把相關門檻放寬。
LOC = {'win_s': 40.0, 'every_s': 45.0, 'min_n': 16, 'max_n': 64, 'edge_win_s': 15.0, 'edge_s': 180.0, 'peak': 0.25, 'mean': 0.3, 'ratio': 1.6, 'tol_s': 0.06, 'ppm': 150.0, 'min_std': 1.5}


def _loc_hits(r, c, W, starts):
    """c 在 starts 的每一窗（W 格）在 r 整條裡最像的前三個位置：[(窗起格, r 的起格, 相關)]"""
    import numpy as np
    m = len(r) - W + 1; hits = []
    if m < 1: return hits
    size = 1 << int(len(r) + W).bit_length(); R = np.fft.rfft(r, size); s1, s2 = np.r_[0.0, np.cumsum(r)], np.r_[0.0, np.cumsum(r * r)]
    var = s2[W:] - s2[:-W] - (s1[W:] - s1[:-W]) ** 2 / W; ok = var > W * LOC['min_std'] ** 2; den = np.sqrt(np.maximum(var, 1e-9)); gap = int(0.5 / FRAME_S)
    for t0 in starts:
        w = c[t0:t0 + W]; w = w - w.mean(); e = float((w * w).sum())
        if e < W * LOC['min_std'] ** 2: continue                                    # 這一窗沒聲音
        v = np.where(ok, np.fft.irfft(np.conj(np.fft.rfft(w, size)) * R, size)[:m] / (den * e ** 0.5), -1.0)
        for _ in range(3):
            k = int(np.argmax(v))
            if v[k] < LOC['peak']: break
            hits.append((t0, k, float(v[k]))); v[max(0, k - gap):k + gap + 1] = -1.0
    return hits


def env_locate(ref_lv, lv):
    """lv 對 ref_lv 的偏移（lv 時間＝ref 時間＋offset_s，同 am_align），整條找、不限範圍。都是 20 ms 音量包絡。
    回 {offset_s（最前面那幾票的，之後的漂移另外量）, corr（票的平均相關）, votes, windows, reliable, candidates（前三名，給對不上時當建議）}；找不到＝reliable False。"""
    import numpy as np
    r, c = am_hp(ref_lv), am_hp(lv); swap = len(c) > len(r); a, b = (c, r) if swap else (r, c); n = len(b); best = {'offset_s': 0.0, 'corr': -1.0, 'votes': 0, 'windows': 0, 'reliable': False, 'candidates': []}
    def vote(W, starts):
        hits = _loc_hits(a, b, W, starts); wins = len(starts)
        P = [((k - t0) if swap else (t0 - k), v, t0) for t0, k, v in hits]              # 偏移（格）
        if not P: return dict(best, windows=wins)
        O, V, X = (np.array(z, float) for z in zip(*P))
        def group(i):                                                                   # 跟第 i 個候選同一個偏移的窗（一窗一票；離得遠的窗容許時鐘漂移）
            g = {}
            for j in np.nonzero(np.abs(O - O[i]) <= LOC['tol_s'] / FRAME_S + np.abs(X - X[i]) * LOC['ppm'] * 1e-6)[0]:
                if X[j] not in g or V[j] > V[g[X[j]]]: g[X[j]] = int(j)
            return list(g.values())
        G = [group(i) for i in range(len(P))]; S = [float(V[g].sum()) for g in G]; i = int(np.argmax(S)); g = sorted(G[i], key=lambda j: X[j])
        far = [S[j] for j in range(len(P)) if abs(O[j] - O[i]) > 1.0 / FRAME_S + n * LOC['ppm'] * 1e-6]; mean = float(V[g].mean()); k = len(g)
        # 只有一票＝沒有第二個證據，只當候選
        good = (k >= 3 and mean >= LOC['mean'] or k == 2 and mean >= 0.45) and S[i] >= LOC['ratio'] * max(far or [0.0])
        cands = []
        for j in sorted(range(len(P)), key=lambda j: -S[j]):
            if all(abs(O[j] - x[0]) > 1.0 / FRAME_S for x in cands): cands.append((O[j], len(G[j]), float(V[G[j]].mean())))
            if len(cands) == 3: break
        return {'candidates': [{'offset_s': round(float(o) * FRAME_S, 2), 'votes': v, 'windows': wins, 'corr': round(m, 3)} for o, v, m in cands],
                'offset_s': round(float(np.median(O[g[:3]])) * FRAME_S, 4), 'corr': round(mean, 3), 'votes': k, 'windows': wins, 'reliable': bool(good)}
    W = min(int(LOC['win_s'] / FRAME_S), n)
    if W * FRAME_S < 4: return best
    if n - W < W // 2: st = [0] if n == W else [0, n - W]
    else: k = min(LOC['max_n'], max(LOC['min_n'], int(n * FRAME_S / LOC['every_s']))); st = sorted({int(x) for x in np.linspace(0, n - W, min(k, max(2, 2 * (n - W) // W)))})
    out = vote(W, st)
    if out['reliable']: return out
    W2 = int(LOC['edge_win_s'] / FRAME_S)                                                # 只有頭尾重疊一小段，或整支很短：頭尾用短窗密一點再找一次
    if n < W2 * 2: return out
    E = int(LOC['edge_s'] / FRAME_S); st = sorted({x for x in range(0, n - W2 + 1, W2 // 2) if x < E or x > n - W2 - E}); o2 = vote(W2, st)
    return o2 if o2['reliable'] or o2['votes'] > out['votes'] else out


JUMP = {'win_s': 20.0, 'search_s': 10.0, 'peak': 0.35, 'ratio': 1.25, 'side': 4, 'near': 10, 'tol_s': 0.06, 'min_s': 0.2}


def lv_jump(ref_lv, lv, off):
    """-77 g1（A4）：同一支錄音中間漏掉一段樣本 → 那一點前後，lv 對 ref 的偏移差了一截。off＝這支已經量到的偏移（lv 時間＝ref 時間＋off）。
    每 20 秒一窗在 off 附近（±10 秒）各自找位置，看有沒有「前後各自穩定、中間跳一下」的地方；慢慢變的（時鐘漂移）不算。
    回 {rec_s（ref 秒）, span（最後一個前窗～第一個後窗，ref 秒）, jump_s（之後減之前）, before, after（各自的偏移）}；沒有＝None。只用來提醒，不改任何位置。"""
    import numpy as np
    r, c = am_hp(ref_lv), am_hp(lv); W, S = int(JUMP['win_s'] / FRAME_S), int(JUMP['search_s'] / FRAME_S); o = int(round(off / FRAME_S)); pts = []
    for t0 in range(0, len(c) - W + 1, W):
        a, b = max(0, t0 - o - S), min(len(r), t0 - o + W + S)
        if b - a < W: continue
        h = _loc_hits(r[a:b], c[t0:t0 + W], W, [0])
        if h and h[0][2] >= JUMP['peak'] and (len(h) < 2 or h[0][2] >= JUMP['ratio'] * h[1][2]): pts.append((a + h[0][1], (t0 - a - h[0][1]) * FRAME_S))      # (ref 格, 偏移秒)
    if len(pts) < 2 * JUMP['side']: return None
    T, O = np.array([p[0] for p in pts], float) * FRAME_S, np.array([p[1] for p in pts]); slope = float(np.median(np.diff(O) / np.maximum(np.diff(T), 1.0)))
    if abs(slope) > 0.002: return None
    O = O - slope * (T - T[0]); best = None
    for k in range(JUMP['side'], len(O) - JUMP['side'] + 1):
        x, y = O[max(0, k - JUMP['near']):k], O[k:k + JUMP['near']]; mx, my = float(np.median(x)), float(np.median(y)); d = my - mx
        fit = min(float((np.abs(x - mx) <= JUMP['tol_s']).mean()), float((np.abs(y - my) <= JUMP['tol_s']).mean()))
        if abs(d) >= JUMP['min_s'] and fit >= 0.75 and (best is None or (fit, abs(d)) > best[0]): best = ((fit, abs(d)), k, d, mx, my)
    if not best: return None
    _, k, d, mx, my = best; s0, s1 = float(T[k - 1]), float(T[k] + JUMP['win_s'])
    return {'rec_s': round((s0 + JUMP['win_s'] + float(T[k])) / 2, 1), 'span': [round(s0, 1), round(s1, 1)], 'jump_s': round(d, 2), 'before': round(mx, 2), 'after': round(my, 2)}


def ch_levels(path, stream=None, ffmpeg='ffmpeg', n=2):
    """每個聲道各自的 20 ms 音量包絡（一次解完；左右各一支麥、其中一邊是雜訊時用）。回 [聲道][格]。"""
    import numpy as np
    stall_check(path); ns = int(SR * FRAME_S); box = {}; out = []; size = ns * n * 4 * 3000; buf = bytearray(); src = media_read([ffmpeg, '-v', 'error', '-nostdin'] + wav_in(path) + ['-map', '0:a:%d' % int(stream or 0), '-vn', '-af', 'aresample=%d' % SR, '-f', 'f32le', '-'], path, box)
    while True:
        d = next(src, b''); buf += d
        if d and len(buf) < size: continue
        k = len(buf) // (ns * n * 4)
        if not k: break
        x = np.frombuffer(bytes(buf[:k * ns * n * 4]), np.float32).reshape(k, ns, n).astype(float); buf = buf[k * ns * n * 4:]
        out.append(np.maximum(-120.0, 10 * np.log10((x * x).mean(1) + 1e-12)))
    if box.get('rc') != 0 or not out: raise RuntimeError('讀不到聲軌：%s' % path)
    return [[round(float(v), 3) for v in col] for col in np.concatenate(out).T]


def cam_layout(envs, durs, chains):
    """同一場的影音檔各在什麼時間開錄（秒，相對的）：兩兩用聲音找位置，連得起來的排在一起。envs＝{檔: 包絡}、durs＝{檔: 秒}、chains＝同一台的續錄鏈 [[檔…]]。
    中間全部設備都停過＝前後兩群聲音連不起來：後群整群往前接，最早重開的那台接在最晚停的那台後面（沒有任何素材的那段拿掉；各檔彼此的位置不變、不同時刻的不會疊在一起）。
    回 ({檔: 開錄秒}, {檔: 群})；群＝聲音連得起來的（最後接在一起的前後兩群仍算不同群）。"""
    ks = list(envs); ch = {f: i for i, c in enumerate(chains) for f in c}; E = []
    for i, x in enumerate(ks):
        for y in ks[i + 1:]:
            if x in ch and ch[x] == ch.get(y): continue
            r = env_locate(envs[x], envs[y])
            if r['reliable']: E.append((r['votes'] * r['corr'], x, y, r['offset_s']))
    pos = {k: 0.0 for k in ks}; grp = {k: k for k in ks}
    def shift(g, into, d):
        for k in ks:
            if grp[k] == g: pos[k] += d; grp[k] = into
    for _, x, y, o in sorted(E, key=lambda e: -e[0]):                                    # y 時間＝x 時間＋o → y 開錄＝x 開錄−o
        if grp[x] != grp[y]: shift(grp[y], grp[x], pos[x] - o - pos[y])
    heard = dict(grp)
    for c in chains:
        for a, b in zip(c, c[1:]):
            if a not in grp or b not in grp or grp[a] == grp[b]: continue
            ga, gb = grp[a], grp[b]
            # 聲音連得起來的那一群裡「最晚停的」與「最早重開的」相接：以前只看前後兩群都有檔的那幾台，前群裡沒有續錄（或續錄壞掉）又最晚停的那台會被後群疊到尾巴
            shift(gb, ga, max(pos[k] + durs[k] for k in ks if heard[k] == heard[a]) - min(pos[k] for k in ks if heard[k] == heard[b]))
    return pos, heard


def automix_on(spec):
    """沒有指定主混音檔、而且 podcast.main_audio.auto 開著＝自動混音。"""
    ma = get_path(spec, 'podcast.main_audio', {}) or {}
    return bool(ma.get('auto')) and not ma.get('file')


def am_prepare(spec, proj, ff):
    """自動混音的前處理（開源；Python 版與 Rust 版共用）：收音來源、強度、目標響度、簽章、備援粗對齊（20 ms 包絡＋am_align）。
    回 None＝沒有來源；{'cached': True, 'out'}＝簽章沒變、沿用既有檔；否則 items（[(名, 收音, 前置濾鏡)]）／hints（[(主, 備援)]）／coarse 等。"""
    srcs = am_sources(spec, proj, ff)
    if not srcs: return None
    strength, k = am_strength(spec); lufs = float(get_path(spec, 'audio.target_lufs', AM['lufs']) or AM['lufs'])
    clk = get_path(spec, 'podcast.main_audio.clock', {}) or {}
    out = os.path.join(proj, 'talk', 'main_aligned.wav'); jp = os.path.join(proj, 'talk', 'automix.json')
    bkf = {(sp.get('name') or ''): sp['audio_backup'] for sp in (get_path(spec, 'podcast.speakers', []) or []) if (sp.get('audio_backup') or {}).get('file') and os.path.exists(sp['audio_backup']['file'])}   # mix93：講話者的備援收音（同一人的另一份）
    sig = 'automix|v%d|k=%g|lufs=%g|%s|%s' % (AM['version'], k, lufs, '|'.join('%s#%s#%s' % (file_sig(a['file']), a.get('channel'), a.get('stream')) for _, a in srcs), json.dumps(clk, sort_keys=True, ensure_ascii=False))
    if bkf: sig += '|bk=' + '|'.join('%s:%s#%s#%s' % (n, file_sig(b['file']), b.get('channel'), b.get('stream')) for n, b in sorted(bkf.items()))     # 沒備援＝簽章跟 mix90 一樣（舊專案沿用）
    got = made_file(out, sig)
    if got and os.path.exists(jp): return {'cached': True, 'out': got}
    os.makedirs(os.path.dirname(out), exist_ok=True)
    print(msg('cm.083') % (len(srcs), strength), flush=True)
    items = [(n, a, None) for n, a in srcs]; hints = []; coarse = {}
    for n, b in bkf.items():                                                        # mix93：備援先粗對齊到主那份的時間（來源開錄時間不同；20 ms 包絡），殘餘延遲在 am_render 用波形量
        mi = next((i for i, (nn, _) in enumerate(srcs) if nn == n), None)
        if mi is None: continue
        ab = {'file': b['file'], 'channel': b.get('channel'), 'stream': b.get('stream')}; cfg_ = dict(AM)
        Pm, Pb = _am_levels(ff, srcs[mi][1], None, cfg_), _am_levels(ff, ab, None, cfg_)
        db_ = lambda P_: 10 * __import__('numpy').log10(P_ + 1e-12)
        r = am_align(db_(Pm), db_(Pb), 300.0, 0.02, 0.3)
        if not r.get('reliable'): print(msg('cm.084') % (n, r.get('corr', 0)), flush=True); continue
        dr = r.get('drift') or {}; off, ppm = (dr['offset_s'], dr['ppm']) if dr.get('apply') else (r['offset_s'], 0.0); coarse[n] = (off, ppm)
        items.append((n + AM_TX['bk'], ab, _am_in(ab)[1] + align_af(off, ppm))); hints.append((mi, len(items) - 1))
    return {'cached': False, 'srcs': srcs, 'strength': strength, 'k': k, 'lufs': lufs, 'clk': clk, 'out': out, 'work': out[:-4] + '.work.wav', 'jp': jp, 'sig': sig,
            'items': items, 'hints': hints, 'coarse': coarse}


def am_put(pp, rep):
    """自動混音做好的工作檔換上去＋寫 automix.json（Python／Rust 引擎共用）。回實際的路徑；用了備用檔名時記在 automix.json 的 file（am_file 讀它）。"""
    try: os.remove(pp['jp'])                                                       # 先拿掉舊紀錄：中途被停下次會重做，不會拿舊紀錄配新聲音
    except OSError: pass
    got = put_file(pp['work'], pp['out'], pp['sig'])
    if got != pp['out']: rep['file'] = os.path.basename(got)
    save_json(pp['jp'], rep, ensure_ascii=False, indent=1)
    return got


def am_file(proj):
    """現成的自動混音檔（子專案＝母專案那支）；還沒產生＝空字串。不重算、不看簽章（監視器、輸出用）。"""
    if not proj: return ''
    jp = shared_path(proj, 'talk', 'automix.json')
    try: n = os.path.basename(str((load_json(jp) or {}).get('file') or 'main_aligned.wav'))
    except Exception: return ''
    f = os.path.join(os.path.dirname(jp), n)
    return f if os.path.isfile(f) else ''


_AM_MOD = []


def am_mod():
    """保密的自動混音模組（core/automix.py）；公開版沒有＝None。"""
    if not _AM_MOD:
        try: import automix as m
        except ImportError: m = None
        _AM_MOD.append(m)
    return _AM_MOD[0]


def am_available():
    """有沒有自動混音可用（Python 保密模組或 atro-alg 執行檔任一個）。"""
    return _am_engine()[0] is not None


def _am_engine(proj=None):
    """自動混音用哪一版（拆法 C＋Rust 化）：回 (引擎, Python 模組, 執行檔)。引擎＝py／rust／both，兩個都沒有＝None。
    設定同其他模組（ATRO_ALG＞專案 alg.engine.automix＞py）；選的那版不在就換另一版（公開版沒有 Python 模組＝一律 rust）。"""
    m = am_mod(); exe = alg_bin()
    e = alg_engine(proj or '', 'automix')
    if e == 'both' and not (m and exe): e = 'py'
    if e == 'py' and not m: e = 'rust'
    if e == 'rust' and not exe:
        e = 'py' if m else None
        if e: alg_fallback_log(proj, 'automix', 'no_binary')
    return e, m, exe


class _AmOld(Exception):
    """atro-alg 沒有 automix 指令或協定不合（舊執行檔）。"""


def _am_rust(exe, proj, extra, paths=None, relay=None, suffix=''):
    """跑 atro-alg automix：寫輸入清單 → 逐行轉送 stdout（relay）→ 讀 <專案>/.alg/automix.out[.rust].json。失敗丟 RuntimeError（訊息＝stderr 最後一行）。"""
    import tempfile
    alg_manifest(proj, 'automix', [], paths=paths, extra=extra)
    env = dict(os.environ, **({'ATRO_ALG_OUT_SUFFIX': suffix} if suffix else {}))
    kw = {'creationflags': 0x08000000} if os.name == 'nt' else {}
    with tempfile.TemporaryFile() as ef:
        p = subprocess.Popen([exe, 'automix', '--project', proj], stdout=subprocess.PIPE, stderr=ef, stdin=subprocess.DEVNULL, env=env, **kw)
        for raw in p.stdout:
            line = raw.decode('utf-8', 'replace').rstrip('\r\n')
            if relay: relay(line)
        rc = p.wait(); ef.seek(0); err = ef.read().decode('utf-8', 'replace').strip().splitlines()
    if rc in (ALG_EXIT_UNKNOWN, ALG_EXIT_PROTO): raise _AmOld(rc)
    if rc:
        e = (err[-1] if err else 'atro-alg automix 結束碼 %d' % rc)
        for pre in ('atro-alg：', 'RuntimeError: '): e = e[len(pre):] if e.startswith(pre) else e
        raise RuntimeError(e)
    return load_json(os.path.join(proj, '.alg', 'automix.out%s.json' % suffix))


def _am_log(proj, mode, same, note=None):
    """both 模式：記一行到 <專案>/logs/alg_diff.jsonl（同 alg_dispatch）。"""
    if not proj: return
    try:
        lp = os.path.join(proj, 'logs', 'alg_diff.jsonl'); os.makedirs(os.path.dirname(lp), exist_ok=True)
        with open(lp, 'a', encoding='utf-8', newline='\n') as f:
            f.write(json.dumps({'at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'module': 'automix', 'mode': mode, 'same': same, 'note': note}, ensure_ascii=False) + '\n')
    except Exception: pass


def _am_same_rep(a, b):
    drop = ('took_s', 'made')
    return json.dumps({k: v for k, v in (a or {}).items() if k not in drop}, sort_keys=True) == json.dumps({k: v for k, v in (b or {}).items() if k not in drop}, sort_keys=True)


def _am_bytes(p):
    try:
        with open(p, 'rb') as f: return f.read()
    except OSError: return None


def _am_mix_rust(spec, proj, ff, exe, suffix=''):
    pp = am_prepare(spec, proj, ff)
    if pp is None: return ''
    if pp['cached']: return pp['out']
    clk = pp['clk']; out = pp['out'] if suffix else pp['work']                      # 正式的那支先寫到工作檔，最後由 am_put 換上去
    wide = {'file': source_path(spec, {'source': clk['camera']}), 'pre': ['aformat=channel_layouts=mono'] + align_af(clk.get('offset_s', 0), clk.get('drift_ppm', 0))} if clk.get('camera') else None
    extra = {'mode': 'mix', 'ffmpeg': ff, 'out': out, 'items': [[n, a, pre] for n, a, pre in pp['items']], 'hints': [list(h) for h in pp['hints']],
             'k': pp['k'], 'lufs': pp['lufs'], 'strength': pp['strength'], 'clock': clk, 'coarse': {n: list(v) for n, v in pp['coarse'].items()},
             'n_srcs': len(pp['srcs']), 'wide': wide, 'version': AM['version'], 'tx': AM_TX}
    mp = '▸ ' + AM_TX['mixing'].split('%')[0]
    def relay(line):
        print(line, flush=True)
        if line.startswith(mp): step_detail(proj, 'sync', line[2:])
    rep = _am_rust(exe, proj, extra, relay=relay, suffix=suffix)
    import datetime as _dt
    rep['made'] = _dt.datetime.now().isoformat(timespec='seconds')
    if suffix:
        save_json(os.path.join(proj, 'talk', 'automix%s.json' % suffix), rep, ensure_ascii=False, indent=1); return out[:-4] + suffix + '.wav'
    return am_put(pp, rep)


def am_call_automix(spec, proj, ffmpeg=None):
    """main_audio() 的自動混音入口：產生 talk/main_aligned.wav＋automix.json，回路徑；都沒有（公開版又沒有 atro-alg）回空字串（呼叫端照 no_main_audio_msg 提示）。"""
    e, m, exe = _am_engine(proj)
    if e is None: return ''
    if e == 'py': return m.automix(spec, proj, ffmpeg)
    ff = ffmpeg or load_tools().get('ffmpeg', 'ffmpeg')
    if e == 'both':                                                                 # Rust 先跑（輸出加 .rust、不印），Python 是標準答案
        import contextlib, io
        r, note = None, None
        try:
            with contextlib.redirect_stdout(io.StringIO()): r = _am_mix_rust(spec, proj, ff, exe, suffix='.rust')
        except Exception as ex: note = 'rust_error: %s' % ex
        out = m.automix(spec, proj, ffmpeg)
        if note is None and r and out and r != out:
            same = _am_bytes(r) == _am_bytes(out) and _am_same_rep(load_json(os.path.join(proj, 'talk', 'automix.rust.json')), load_json(os.path.join(proj, 'talk', 'automix.json')))
            _am_log(proj, 'mix', same)
        else: _am_log(proj, 'mix', None, note or 'cached')
        return out
    try: return _am_mix_rust(spec, proj, ff, exe)
    except _AmOld:
        print('[alg] atro-alg 沒有 automix 或版本不合，改用 Python 版', file=sys.stderr)
        alg_fallback_log(proj, 'automix', 'old_binary')
        return m.automix(spec, proj, ffmpeg) if m else ''


def _am_analyze_rust(exe, proj, P, k, cfg, suffix=''):
    import numpy as np
    d = os.path.join(proj, '.alg'); os.makedirs(d, exist_ok=True); pf = os.path.join(d, 'automix_P.npy'); np.save(pf, np.ascontiguousarray(P, dtype='<f8'))
    r = _am_rust(exe, proj, {'mode': 'analyze', 'k': k, 'cfg': dict(cfg or {})}, paths={'P': pf}, suffix=suffix)
    ld = lambda n: np.load(os.path.join(d, 'automix_%s%s.npy' % (n, suffix)))
    return {'gain_db': np.array(r['gain_db'], float), 'G': ld('G'), 'own': ld('own').astype(bool), 'act': ld('act').astype(bool), 'have': ld('have').astype(bool),
            'dominance': r['dominance'], 'noise_db': np.array(r['noise_db'], float), 'clamp': r['clamp']}


def am_call_analyze(P, k, cfg=None, proj=None):
    """跨軌主導分析（reel_audio.talk_gate 用；Rust 版用 <專案>/.alg 交換檔）；都沒有回 None。"""
    e, m, exe = _am_engine(proj)
    if e is None or (e != 'py' and not proj): e = 'py' if m else None
    if e is None: return None
    if e == 'py': return m.am_analyze(P, k, cfg)
    if e == 'both':
        import numpy as np
        try:
            rr = _am_analyze_rust(exe, proj, P, k, cfg, suffix='.rust'); note = None
        except Exception as ex: rr, note = None, 'rust_error: %s' % ex
        r = m.am_analyze(P, k, cfg)
        if rr is not None:
            same = all(np.array_equal(np.asarray(r[x]).view(np.uint8), np.asarray(rr[x]).view(np.uint8)) for x in ('G', 'own', 'act', 'have', 'gain_db', 'noise_db')) and r['dominance'] == rr['dominance'] and [None if c is None else float(c) for c in r['clamp']] == rr['clamp']
            _am_log(proj, 'analyze', same)
        else: _am_log(proj, 'analyze', None, note)
        return r
    try: return _am_analyze_rust(exe, proj, P, k, cfg)
    except _AmOld:
        alg_fallback_log(proj, 'automix', 'old_binary'); return m.am_analyze(P, k, cfg) if m else None


def am_call_render(srcs, out, k, ffmpeg=None, lufs=-24.0, plain=None):
    """試聽混音（new_project --mix-preview 用；沒有專案，Rust 版的交換檔放暫存資料夾）；都沒有回 None。"""
    e, m, exe = _am_engine()
    if e is None: return None
    if e == 'py': return m.am_render(srcs, out, k, ffmpeg, lufs, plain=plain)
    import shutil, tempfile
    ff = ffmpeg or load_tools().get('ffmpeg', 'ffmpeg')
    tmp = tempfile.mkdtemp(prefix='atro_amx_')
    try:
        def go(suffix=''):
            return _am_rust(exe, tmp, {'mode': 'render', 'ffmpeg': ff, 'out': out, 'plain': plain, 'items': [[n, a, pre] for n, a, pre in srcs], 'k': k, 'lufs': lufs, 'tx': AM_TX}, suffix=suffix)
        if e == 'both':
            try: rr = go('.rust')
            except Exception: rr = None
            for f in (out, plain):
                if rr is not None and f: rr = rr if os.path.exists(f[:-4] + '.rust.wav') else None
            r = m.am_render(srcs, out, k, ffmpeg, lufs, plain=plain)
            for f in (out, plain):
                if f and os.path.exists(f[:-4] + '.rust.wav'):
                    if _am_bytes(f) != _am_bytes(f[:-4] + '.rust.wav'): rr = None
                    os.remove(f[:-4] + '.rust.wav')
            if rr is None or not _am_same_rep(r, rr): print('[alg] automix 試聽 Rust 與 Python 不同', file=sys.stderr)
            return r
        try: return go()
        except _AmOld: return m.am_render(srcs, out, k, ffmpeg, lufs, plain=plain) if m else None
    finally: shutil.rmtree(tmp, True)


def am_strength(spec):
    s = get_path(spec, 'podcast.main_audio.automix.strength', '標準') or '標準'
    return (s, AM_STRENGTH[s]) if s in AM_STRENGTH else ('標準', AM_STRENGTH['標準'])


def align_af(off, ppm, sr=48000):
    """來源時間＝錄音機秒×(1+ppm·1e-6)＋off → 輸出在錄音機時間上的濾鏡清單。
    漂移：asetrate 只收整數，先標成 1 MHz 再重取樣到 round(1e6/(1+r))、再標回 48k（解析度 1 ppm；實測 40 ppm、10 分鐘後偏差 0 樣本）。"""
    f = ['aresample=%d' % sr]; r = float(ppm or 0) * 1e-6
    if abs(ppm or 0) >= 0.05:
        A = 1000000; f += ['asetrate=%d' % A, 'aresample=%d' % int(round(A / (1 + r))), 'asetrate=%d' % sr]
    o = float(off or 0) / (1 + r); n = int(round(abs(o) * sr))
    if n: f.append(('adelay=delays=%dS:all=1' % n) if o < 0 else ('atrim=start_sample=%d,asetpts=PTS-STARTPTS' % n))
    return f


def _am_in(a):
    """{'file','channel','stream'} → (ffmpeg 輸入參數, 前置濾鏡)。沒指定聲道、左右又是同一個聲音極性相反（lr_inverted）＝只取左聲道：照平常相加會互相抵銷成靜音。"""
    ss_ = (['-ss', '%.3f' % a['ss']] if a.get('ss') else []) + (['-t', '%.3f' % a['t']] if a.get('t') else [])   # 試聽只讀一段
    args = ss_ + ['-i', a['file'], '-map', '0:a:%d' % int(a['stream'] if a.get('stream') is not None else 0), '-vn']
    ch = 0 if a.get('channel') is None and lr_inverted(a['file'], a.get('stream')) else a.get('channel')
    pre = ['pan=mono|c0=c%d' % int(ch)] if ch is not None else ['aformat=channel_layouts=mono']
    return args, pre


def _valid(out, sig):
    try: return os.path.exists(out) and open(out + '.src', encoding='utf-8').read().strip() == sig
    except Exception: return False


# ---- wininst2（2026-12-23，客戶 12/22）：換掉「可能正被開著」的聲音檔 ----
# 根因（實測）：Atro 自己的監視器（mpv）載著時間軸就一直開著講者音檔與主混音；對齊改了偏移要重產同一個檔時，Windows 不准蓋掉被開著的檔（WinError 5）→ 機位判斷整步失敗、預覽也重建不了。
# 但 mpv 開檔時允許別人改名：把舊檔改名讓開、新檔放進原來的路徑就行（監視器手上那份照播，下次載入讀到新的）。Mac 換檔本來就這樣運作。
def swap_in(tmp, out, tries=12):
    """tmp 換成 out（路徑不變）。被開著＝舊檔改名讓開；連改名都不行（ffmpeg 正在讀、防毒掃描中）＝間隔遞增重試（預設約 6 秒），還是不行丟 PermissionError、舊檔原封不動。回 out。"""
    import glob
    for i in range(tries):
        try: os.replace(tmp, out); break
        except PermissionError:
            old = '%s.%d_%d.old' % (out, os.getpid(), i)
            try: os.rename(out, old)
            except OSError: pass
            else:
                try: os.replace(tmp, out); break
                except OSError:                                        # 新檔放不進去（新檔自己被掃描中）：舊檔放回去，不留空洞
                    try: os.rename(old, out)
                    except OSError: pass
            if i + 1 == tries: raise
            time.sleep(min(1.0, 0.1 * (i + 1)))
    for f in glob.glob(glob.escape(out) + '.*.old'):                    # 讓開的舊檔：刪得掉就刪，還被開著刪不掉的下次再收
        try: os.remove(f)
        except OSError: pass
    return out


ALT_N = 8                          # 正式檔一直被佔用時最多用到第幾個備用檔名


def alt_names(out):
    """out 與它的備用檔名（X.wav → X.alt1.wav…）。備用檔名只有這一種寫法；要找現成的那支用 made_file、要放新檔用 put_file，不要自己組檔名。"""
    a, b = os.path.splitext(out); return [out] + ['%s.alt%d%s' % (a, k, b) for k in range(1, ALT_N + 1)]


def made_file(out, sig):
    """out 或它的備用檔名裡簽章相符的那支；都沒有＝空字串。"""
    return next((p for p in alt_names(out) if _valid(p, sig)), '')


def put_file(tmp, out, sig, log=None):
    """做好的 tmp 放到 out、記簽章，回實際放的路徑（呼叫端一律用回傳值，不要自己組檔名）。
    順序：直接換 → 舊檔改名讓開 → 等（swap_in，約 6 秒）→ 還是換不掉（別的程式一直開著）才改放備用檔名並記一行，不讓整步失敗。
    備用檔名全部被佔用＝丟 OSError（白話）。收備用檔的時機只有一個：下一次重產成功時，用不到的備用檔（連同旁邊的 .src／.json、讓開的 .old）刪得掉就刪；還被開著的連簽章一起留著，下次再收。tmp 一定不留。"""
    import glob
    say = log or (lambda m: print(m, flush=True)); ps = alt_names(out)
    try:
        for p in ps:
            try: swap_in(tmp, p, 12 if p == out else 2)
            except PermissionError: continue
            with open(p + '.src', 'w', encoding='utf-8') as f: f.write(sig)
            if p != out: say(msg('cm.busyAlt') % (os.path.basename(out), os.path.basename(p)))
            for q in ps[1:]:
                if q == p: continue
                try:
                    if os.path.exists(q): os.remove(q)
                except OSError: continue
                for x in [q + '.src', q + '.json'] + glob.glob(glob.escape(q) + '.*.old'):
                    try: os.remove(x)
                    except OSError: pass
            return p
        raise OSError(msg('audioq.altBusy') % out)
    finally:
        try: os.remove(tmp)                                              # 放好了＝已經不在；失敗＝不留暫存
        except OSError: pass


def spk_audio(spec, proj, sp, ffmpeg=None):
    """講話者收音（量音量、分字、預覽獨奏都用這個）：沒有 offset_s／drift_ppm＝原檔原樣（舊專案逐位元不變）；
    有＝實體化成對齊錄音機時間的單聲道檔 <專案>/暫存/spk_<名>.wav（48k、24-bit，來源是 32-bit float 就維持浮點；★4），簽章不同才重產；
    那支檔正被別的程式開著換不掉時改用備用檔名（spk_<名>.alt<N>.wav，見 put_file）。回 {'file','channel','stream'}。"""
    root = parent_root(proj)
    if root != proj:                                                   # 子專案：對齊檔全家共用、照母專案的設定做
        proj = root; sp = next((x for x in get_path(load_spec(root), 'podcast.speakers', []) or [] if x.get('name') == sp.get('name')), sp)
    a = sp.get('audio') or {}; f = a.get('file') or ''
    off, ppm = float(a.get('offset_s') or 0), float(a.get('drift_ppm') or 0)
    orig = {'file': f, 'channel': a.get('channel'), 'stream': a.get('stream')}
    st = a.get('stream')
    inv = bool(orig['channel'] is None and f and os.path.exists(f) and lr_inverted(f, st, proj))
    if inv: orig['channel'] = 0                                         # 左右反相（接線問題）：照平常左右相加會抵銷成靜音 → 只取左聲道；回傳的也帶聲道，各步驟讀到的才一致
    many = st is not None and f and os.path.exists(f) and (int(st) > 0 or audio_streams(f) > 1)      # ivp3：影片有好幾條音軌＝取指定那條另存
    if not f or not os.path.exists(f) or (abs(off) < 0.0005 and abs(ppm) < 0.05 and not many): return orig
    out = os.path.join(proj, REEL_DIRS['tmp'], 'spk_%s.wav' % re.sub(r'[\\/:*?"<>|\s]+', '_', sp.get('name') or 'spk'))
    flt = audio_float(f, st, proj)                                     # 32-bit float 的來源：對齊檔也用浮點（超過 0 dBFS 的峰值不削）
    sig = '%s|ch=%s|st=%s|off=%.5f|ppm=%.3f' % (file_sig(f), orig['channel'], a.get('stream'), off, ppm) + ('|f32' if flt else '')
    got = made_file(out, sig)
    if not got:
        os.makedirs(os.path.dirname(out), exist_ok=True); args, pre = _am_in(orig); tmp = '%s.%d.tmp.wav' % (out, os.getpid())
        print(msg('cm.081') % (sp.get('name'), off, ppm), flush=True)
        if inv: print('⚠ ' + msg('audioq.spkInv') % sp.get('name'), flush=True)
        try: media_write([ffmpeg or load_tools().get('ffmpeg', 'ffmpeg'), '-nostdin', '-v', 'error', '-y'] + args + ['-af', ','.join(pre + align_af(off, ppm)), '-c:a', 'pcm_f32le' if flt else 'pcm_s24le', tmp], f, tmp)
        except BaseException:
            try: os.remove(tmp)
            except OSError: pass
            raise
        got = put_file(tmp, out, sig)                                  # 舊的那支被監視器開著換不掉（Windows）→ 備用檔名，不讓機位判斷與預覽失敗
    return {'file': got, 'channel': None, 'stream': None}


def spk_id(sp):
    """H2c 講話者固定代號：有 id 用 id；沒有＝由收音來源（檔名、聲道、音軌）推出（spk_ 加 8 碼）。改名（rename_speaker）、重做素材對應都不變，
    子專案的分軌設定（settings.tracks 的 spk:<代號>）才不會對不上。同一個收音來源＝同一軌。"""
    if isinstance(sp, dict) and sp.get('id'): return str(sp['id'])
    import hashlib
    a = (sp or {}).get('audio') or {}
    k = '%s|%s|%s' % (os.path.basename(str(a.get('file') or '')).lower(), a.get('channel'), a.get('stream'))
    return 'spk_' + hashlib.sha1(k.encode('utf-8')).hexdigest()[:8]


def spk_list(spec):
    """有收音檔的講話者 → [{id, name, audio}]（同一個收音來源只列一次）。"""
    out, seen = [], set()
    for sp in get_path(spec, 'podcast.speakers', []) or []:
        if not isinstance(sp, dict) or not (sp.get('audio') or {}).get('file'): continue
        i = spk_id(sp)
        if i in seen: continue
        seen.add(i); out.append(dict({'id': i, 'name': str(sp.get('name') or i), 'audio': sp['audio']}, **({'cal': sp['audio_cal']} if sp.get('audio_cal') else {})))
    return out


def spk_stems(spec, proj, ffmpeg=None, make=True, only=None):
    """H2c 跟著片段走的分軌：每位講話者一支「對齊錄音機時間」的單聲道 16-bit wav，放母專案 talk/<代號>.wav（全家共用一份，簽章不同才重產）。
    回 [{id, name, file（make=False 且還沒產＝None）}]。only＝只產這些代號。"""
    root = parent_root(proj)
    if root != proj: spec = load_spec(root)
    out = []
    for sp in spk_list(spec):
        a = sp['audio']; f = a.get('file') or ''
        if not os.path.exists(f): continue
        dst = os.path.join(root, 'talk', sp['id'] + '.wav')
        off, ppm = float(a.get('offset_s') or 0), float(a.get('drift_ppm') or 0)
        sig = '%s|ch=%s|st=%s|off=%.5f|ppm=%.3f|s16' % (file_sig(f), a.get('channel'), a.get('stream'), off, ppm)
        have = made_file(dst, sig); ok = bool(have); dst = have or dst
        if not ok and make and (only is None or sp['id'] in only):
            os.makedirs(os.path.dirname(dst), exist_ok=True); args, pre = _am_in({'file': f, 'channel': a.get('channel'), 'stream': a.get('stream')}); tmp = dst + '.%d.tmp.wav' % os.getpid()
            print(msg('cm.082') % (sp['name'], off, ppm), flush=True)
            subprocess.run([ffmpeg or load_tools().get('ffmpeg', 'ffmpeg'), '-nostdin', '-v', 'error', '-y'] + args + ['-af', ','.join(pre + align_af(off, ppm)), '-ac', '1', '-c:a', 'pcm_s16le', tmp], check=True)
            dst = put_file(tmp, dst, sig); ok = True
        fo_ = dst if ok else None
        if ok:                                                                 # dfn2：降噪開著且處理檔現成＝這位的分軌換成處理後的（沒開不碰）
            raw_ = next((x for x in get_path(spec, 'podcast.speakers', []) or [] if isinstance(x, dict) and spk_id(x) == sp['id']), None)
            if raw_ is not None and dn_mode(raw_): fo_ = dn_src(spec, root, raw_, {'file': dst, 'channel': None, 'stream': None}, ffmpeg)['file']
        out.append(dict({'id': sp['id'], 'name': sp['name'], 'file': fo_}, **({'cal': sp['cal']} if sp.get('cal') else {})))
    return out


# ---------- dn AI 降噪（DeepFilterNet 的 deep-filter 執行檔；2026-12-05 dfn2；knowledge/試做_降噪單檔版_2026-12-05.md）----------
# 每人一軌選配：podcast.speakers[].audio_fx.dn＝1 一般（限 12 dB，-a 12）／2 強力（不限，全強度）；沒有＝完全不碰（所有輸出一字不差）。
# 背景處理成「母專案 talk/dn/<講者代號>_m<檔位>.wav」（簽章同才沿用），做完 am_sources(dn=True)／edl_build／spk_stems 自動改拿處理後的檔；
# 還沒做完或沒有執行檔＝照舊拿原音。降噪在人聲優化鏈「之前」（拿處理後的檔再進鏈）。自動混音（main_aligned）與逐字稿、分字一律用原音。
DN_VER = 1
DN_SR = 48000
DN_SEG_S = 480.0                     # 切段長度（秒）：整檔載入約 23 MB／分鐘，8 分鐘一段約 190 MB；總長不足 1.5 段就不切
DN_XFADE_S = 1.0                     # 段間交叉淡入 1 秒（以接點為中心前後各半秒；每段前後各多取 1 秒，所以兩邊都有資料）
DN_ARGS = {1: ['-a', '12'], 2: []}   # 一般＝限 12 dB；強力＝全強度（deep-filter 預設 -a 100）。一律加 -D（補償 STFT 延遲，輸出才跟輸入對齊）


def dn_mode(sp):
    fx = (sp or {}).get('audio_fx'); v = fx.get('dn') if isinstance(fx, dict) else None
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v in (1, 2) else 0


def dn_bin():
    """deep-filter 執行檔路徑；找不到＝''。順序：環境變數 EDITDESK_DEEPFILTER → tools.json／tools.local.json 的 deep_filter → <分區>/runtime/bin/（Mac 打包後在 Resources/workspace/runtime/bin，Windows 由 electron-builder 把 runtime/bin_win 放到同一處）。"""
    cands = [os.environ.get('EDITDESK_DEEPFILTER') or '']
    try: cands.append(load_tools().get('deep_filter') or '')
    except Exception: pass
    cands.append(os.path.join(ZONE, 'runtime', 'bin', 'deep-filter.exe' if os.name == 'nt' else 'deep-filter'))
    for c in cands:
        if c:
            c = os.path.expanduser(c)
            if not os.path.isabs(c): c = os.path.join(ZONE, c)
            if os.path.isfile(c): return c
    return ''


def _dn_flags():
    return {'creationflags': 0x08000000} if os.name == 'nt' else {}


def dn_file(proj, sp, mode=None):
    mode = dn_mode(sp) if mode is None else mode
    return os.path.join(parent_root(proj), 'talk', 'dn', '%s_m%d.wav' % (spk_id(sp), mode))


def dn_sig(a, mode):
    return 'dn|v%d|m%d|%s|ch=%s|st=%s' % (DN_VER, mode, file_sig(a['file']), a.get('channel'), a.get('stream'))


def dn_state_sp(spec, proj, sp, ffmpeg=None):
    """這位講話者的降噪狀態 → (檔位, 處理檔路徑, 來源收音, 處理檔是否現成)；沒開＝(0, '', None, False)，不碰任何檔。"""
    m = dn_mode(sp)
    if not m or not (sp.get('audio') or {}).get('file'): return 0, '', None, False
    a = spk_audio(spec, proj, sp, ffmpeg); dst = dn_file(proj, sp, m); got = made_file(dst, dn_sig(a, m)) if os.path.exists(a.get('file') or '') else ''
    return m, got or dst, a, bool(got)


def dn_src(spec, proj, sp, a, ffmpeg=None):
    """a＝spk_audio 的結果。這位講話者降噪開著、處理檔現成＝換成處理後的檔；其餘原樣回 a（沒開不讀任何檔）。"""
    m = dn_mode(sp)
    if not m: return a
    mm, dst, _, ready = dn_state_sp(spec, proj, sp, ffmpeg)
    return {'file': dst, 'channel': None, 'stream': None} if ready else a


def dn_plan(n, sr=DN_SR, seg_s=None):
    """總樣本數 → [(接點起 b0, 接點終 b1)]：平均切成 round(總長／seg_s) 段（至少 1），最後一段到 n。"""
    seg = int((seg_s or DN_SEG_S) * sr); k = max(1, int(n / float(seg) + 0.5)); b = [int(round(i * n / float(k))) for i in range(k)] + [n]
    return list(zip(b[:-1], b[1:]))


def dn_join(parts, n, k, sr=DN_SR, xf_s=None):
    """parts＝依序吐出 k 筆 (起點樣本 s, float32 陣列 x, 接點起 b0, 接點終 b1)（x 涵蓋 [b0-ov, b1+ov)，ov＝淡入長度的一半以上），生成 float32 區塊拼成長度 n。
    接點 b 前後各 H＝xf／2：(1-w)·前段＋w·後段，w 線性 0→1（兩段是同一訊號的兩次降噪，線性即可）。回 generator（依序吐出區塊）。"""
    import numpy as np
    H = int((xf_s or DN_XFADE_S) * sr / 2); pos = 0; tail = None
    for i, (s, x, b0, b1) in enumerate(parts):
        last = i == k - 1
        if i > 0:                                                   # 上一個接點 b0：前段的 tail 與這段的頭
            w = np.linspace(0.0, 1.0, 2 * H, endpoint=False, dtype=np.float32) + np.float32(0.5 / (2 * H))
            head = x[b0 - H - s: b0 + H - s]
            yield (1 - w) * tail + w * head; pos = b0 + H
        end = n if last else b1 - H
        a0 = pos if i > 0 else 0
        if end > a0: yield x[a0 - s: end - s]; pos = end
        if not last: tail = x[b1 - H - s: b1 + H - s].copy()


def _dn_wav_f32(f, n_samples, sr=DN_SR):
    """寫 float32 單聲道 WAV 檔頭（data 長度先填好）。"""
    import struct
    nb = n_samples * 4
    f.write(b'RIFF' + struct.pack('<I', 36 + nb) + b'WAVE' + b'fmt ' + struct.pack('<IHHIIHH', 16, 3, 1, sr, sr * 4, 4, 32) + b'data' + struct.pack('<I', nb))


def dn_make(spec, proj, sp, ffmpeg=None, progress=None, cancel=None, seg_s=None, workers=None, procs=None):
    """把這位講話者的收音降噪成 talk/dn/<代號>_m<檔位>.wav（48 kHz 單聲道 float32，跟 spk_audio 同時間軸、同長度）。已現成＝直接回。
    切段（DN_SEG_S）→ 每段 ffmpeg 取出（前後各多 1 秒）＋尾端補 0.1 秒（-D 會短 30 ms）→ deep-filter -D [-a 12] → 交叉淡入拼回。段與段彼此獨立，用幾顆核心平行（workers）。
    progress(完成段數, 總段數)；cancel()＝True 就收掉子行程、丟 RuntimeError('cancel')。回 {'ok', 'file', 'cached', 'segs', 'took_s'}。"""
    import numpy as np, shutil, tempfile, time, wave
    from concurrent.futures import ThreadPoolExecutor
    t0 = time.time(); m, dst, a, ready = dn_state_sp(spec, proj, sp, ffmpeg)
    if not m: return {'ok': False, 'error': 'off'}
    if ready: return {'ok': True, 'file': dst, 'cached': True, 'segs': 0, 'took_s': 0.0}
    exe = dn_bin()
    if not exe: return {'ok': False, 'error': 'nobin'}
    tools = load_tools(); ff = ffmpeg or tools.get('ffmpeg', 'ffmpeg'); fp = tools.get('ffprobe', 'ffprobe')
    r = subprocess.run([fp, '-v', 'error', '-select_streams', 'a:%d' % int(a['stream'] if a.get('stream') is not None else 0), '-show_entries', 'format=duration', '-of', 'default=nw=1:nk=1', a['file']], capture_output=True, text=True, **_dn_flags())
    try: dur = float(r.stdout.strip().splitlines()[0])
    except Exception: return {'ok': False, 'error': 'probe'}
    n = int(round(dur * DN_SR))
    if n < DN_SR: return {'ok': False, 'error': 'short'}
    plan = dn_plan(n, DN_SR, seg_s); H = int(DN_XFADE_S * DN_SR / 2); OV = DN_SR      # 每段前後多取 1 秒（暖機＋交叉淡入）
    os.makedirs(os.path.dirname(dst), exist_ok=True); td = tempfile.mkdtemp(prefix='.dn_', dir=os.path.dirname(dst)); procs = procs if procs is not None else []
    cut = lambda: bool(cancel and cancel())

    def run(cmd, **kw):
        if cut(): raise RuntimeError('cancel')
        p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, **_dn_flags(), **kw); procs.append(p)
        try: err = p.communicate()[1]
        finally:
            if p in procs: procs.remove(p)
        if cut(): raise RuntimeError('cancel')
        if p.returncode: raise RuntimeError('%s 失敗：%s' % (os.path.basename(cmd[0]), (err or b'').decode('utf-8', 'replace')[-200:]))

    def seg(i):
        b0, b1 = plan[i]; s = max(0, b0 - OV) if i > 0 else 0; e = min(n, b1 + OV) if i < len(plan) - 1 else n
        fin, fout = os.path.join(td, 's%d.wav' % i), os.path.join(td, 'o%d' % i)
        args, pre = _am_in(dict(a)); s0 = s // DN_SR                                  # 粗切到整秒（-ss 只吃毫秒，帶小數會差到 ±24 樣本，實測過），精確起點交給 atrim 數樣本
        k0 = s - s0 * DN_SR
        run([ff, '-nostdin', '-v', 'error', '-y', '-ss', str(s0), '-t', '%.3f' % ((k0 + e - s) / float(DN_SR) + 1.0)] + args + ['-af', ','.join(pre + ['aresample=%d' % DN_SR, 'atrim=start_sample=%d:end_sample=%d' % (k0, k0 + e - s), 'asetpts=PTS-STARTPTS', 'apad=pad_len=%d' % (DN_SR // 10)]), '-ac', '1', '-c:a', 'pcm_f32le', '-f', 'wav', fin])
        run([exe, '-D'] + DN_ARGS[m] + ['-o', fout, fin])
        with wave.open(os.path.join(fout, 's%d.wav' % i), 'rb') as w:
            raw = w.readframes(w.getnframes()); ch = w.getnchannels()
        x = np.frombuffer(raw, dtype='<i2').astype(np.float32) / 32768.0
        if ch > 1: x = x[::ch]
        need = e - s
        if len(x) < need: x = np.concatenate([x, np.zeros(need - len(x), np.float32)])
        for f_ in (fin, os.path.join(fout, 's%d.wav' % i)):
            try: os.remove(f_)
            except OSError: pass
        return s, x[:need], b0, b1

    nw = workers or max(1, min(4, (os.cpu_count() or 2) // 2, len(plan))); tmp = dst + '.tmp.wav'; written = 0
    try:
        with ThreadPoolExecutor(nw) as ex:
            futs = [ex.submit(seg, i) for i in range(len(plan))]; got = []
            def parts():
                for i, f in enumerate(futs):
                    p_ = f.result(); got.append(i)
                    if progress: progress(len(got), len(plan))
                    yield p_
            with open(tmp, 'wb') as fo:
                _dn_wav_f32(fo, n)
                for blk in dn_join(parts(), n, len(plan), DN_SR):
                    fo.write(np.ascontiguousarray(blk, dtype='<f4').tobytes()); written += len(blk)
        if written != n: raise RuntimeError('長度不符 %d／%d' % (written, n))
        dst = put_file(tmp, dst, dn_sig(a, m))
    except BaseException:
        for p in list(procs):
            try: p.kill()
            except Exception: pass
        raise
    finally:
        shutil.rmtree(td, ignore_errors=True)
        if os.path.exists(tmp): os.remove(tmp)
    return {'ok': True, 'file': dst, 'cached': False, 'segs': len(plan), 'took_s': round(time.time() - t0, 1)}


def am_sources(spec, proj, ffmpeg=None, dn=False):
    """自動混音的來源：[(講話者名, {'file','channel','stream'})]，同一個（檔, 聲道, stream）只取一次；clock.skip 的（對不上時間）不混。
    dn＝True：降噪開著、處理檔現成的軌換成處理後的檔（聲音校正用；自動混音本身不用，維持原音）。"""
    skip = set(get_path(spec, 'podcast.main_audio.clock.skip', []) or []); out, keys = [], []
    for sp in get_path(spec, 'podcast.speakers', []) or []:
        a = sp.get('audio') or {}; k = _audio_key(a)
        if not k or k in keys or sp.get('name') in skip or not os.path.exists(a.get('file') or ''): continue
        keys.append(k); a_ = spk_audio(spec, proj, sp, ffmpeg); out.append((sp.get('name') or '', dn_src(spec, proj, sp, a_, ffmpeg) if dn else a_))
    return out


def am_frame_pow(x, fr):
    n = len(x) // fr
    return (x[:n * fr].reshape(n, fr).astype('float64') ** 2).mean(1)


def _mmss(s): s = int(round(s)); return '%d:%02d:%02d' % (s // 3600, s % 3600 // 60, s % 60) if s >= 3600 else '%d:%02d' % (s // 60, s % 60)


def _am_open(ff, a, pre, c, window=None):
    args, p0 = _am_in(a); ss_ = ['-ss', '%.3f' % window[0], '-t', '%.3f' % window[1]] if window else []
    af = ','.join((pre or p0) + ['highpass=f=%d' % c['hpf_hz']])
    return subprocess.Popen([ff, '-nostdin', '-v', 'error'] + ss_ + args + ['-af', af, '-ac', '1', '-ar', '48000', '-f', 'f32le', '-'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)


def am_same(P, have, c):
    """兩個來源是不是同一個人：兩路都有訊號的格子裡，音量差（dB）幾乎是常數（同一個人只是麥克風增益不同）。
    等價於「兩份的主導時段交集」：同一人的兩份永遠同時主導同一批時段；兩個人的麥克風會隨輪流講話差 ±十幾 dB。
    回 (是否同一人, 落在中位數 ±dup_band_db 的比例, 有效秒數)。"""
    import numpy as np
    Ps = np.array([np.convolve(p, np.ones(3) / 3, 'same') for p in P]); E = 10 * np.log10(Ps + 1e-12); fs = c['frame'] / 48000.0; out = {}     # 60 ms 平滑：兩份差幾十 ms 的延遲（無線傳輸）不會讓每個音節邊緣的那一格差很多 dB
    for i in range(len(P)):
        for j in range(i + 1, len(P)):
            both = have[i] & have[j]
            if both.sum() < 50: continue
            ni, nj = np.percentile(E[i][have[i]], 10), np.percentile(E[j][have[j]], 10)
            act = both & ((E[i] > ni + 15) | (E[j] > nj + 15)) & (E[i] > -90) & (E[j] > -90)    # 數位靜音（斷訊）的格子不算
            if act.sum() * fs < c['dup_min_s']: continue
            d = E[i][act] - E[j][act]; frac = float((np.abs(d - np.median(d)) <= c['dup_band_db']).mean())
            out[(i, j)] = (frac >= c['dup_frac'], round(frac, 3), round(float(act.sum() * fs), 1))
    return out


def _am_levels(ff, a, pre, c):
    """來源每格（20 ms）功率，不輸出別的；備援粗對齊用。"""
    import numpy as np
    p = _am_open(ff, a, pre, c); ps = []; rest = np.zeros(0, np.float32); fr = c['frame']
    while True:
        b = p.stdout.read(fr * c['block_frames'] * 4)
        if not b: break
        x = np.concatenate([rest, np.frombuffer(b, np.float32)]); n = len(x) // fr * fr; ps.append(am_frame_pow(x[:n], fr)); rest = x[n:]
    p.wait(); return np.concatenate(ps) if ps else np.zeros(0)


def step_detail(proj, step, text):
    """流程步驟的子步驟文字（run_state.json steps[step].detail；只在該步執行中才寫，跑完 run_pipeline 存檔時自然清掉）。給 ux90 任務列讀，失敗不影響流程。"""
    p = os.path.join(proj, 'run_state.json')
    try:
        st = json.load(open(p, encoding='utf-8')); r = (st.get('steps') or {}).get(step)
        if not r or r.get('state') != 'running': return
        r['detail'] = text; save_json(p, st, ensure_ascii=False, indent=1)
    except Exception: pass


def step_stage(proj, step, stage):
    """asrst：這一步「現在在做什麼」（steps[step].stage＝dict；任務列讀）。寫法同 step_detail。"""
    p = os.path.join(proj, 'run_state.json')
    try:
        st = json.load(open(p, encoding='utf-8')); r = (st.get('steps') or {}).get(step)
        if not r or r.get('state') != 'running': return
        r['stage'] = stage; save_json(p, st, ensure_ascii=False, indent=1)
    except Exception: pass


def work_lock(proj, name, wait_s=60.0):
    """同一個專案、同一種工作（套用剪輯／產生字幕）一次只做一個：後開始的等前一個做完才開始讀檔，所以最後寫進去的一定是讀到最新內容的那一個。
    （-77 再檢查：兩個同時跑各寫各的；先開始、讀到舊內容的那個如果比較晚寫完，剪輯清單／字幕就停在舊的，沒有任何提示。）
    用作業系統的檔案鎖：程序結束（含當掉、被停止）自動放開，不會留下解不開的鎖。等超過 wait_s、或這台不支援＝不等了照做（跟以前一樣），不會卡住。
    回一個要一直留著的檔案物件（呼叫端放在全域變數直到結束）；開不了回 None。鎖檔放系統暫存資料夾，不放進專案。"""
    try:
        import errno, hashlib, tempfile
        key = hashlib.sha1(os.path.normcase(os.path.realpath(proj)).encode('utf-8', 'replace')).hexdigest()[:16]
        f = open(os.path.join(tempfile.gettempdir(), 'atro_%s_%s.lock' % (name, key)), 'a+')
    except Exception: return None
    t0 = time.time()
    while True:
        try:
            if os.name == 'nt':
                import msvcrt
                f.seek(0); msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return f
        except OSError as e:                                             # 別人拿著：等一下再試；其他錯誤（這個檔案系統不支援鎖…）＝不等了
            if e.errno not in (errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK, getattr(errno, 'EDEADLK', -1)) or time.time() - t0 >= wait_s: return f
            time.sleep(0.05)
        except Exception: return f


EXPORT_CAP_SRC = ('captions.srt', 'style.json')                         # 訪談輸出（交棒檔附的字幕、MP4 燒的字幕）用到的字幕檔：比輸出新＝輸出過期（export_info／run_pipeline 共用；captions.srt 內容有變才重寫）


# ---- 原子寫檔（2026-11-06）：寫同目錄 .tmp → flush＋fsync → os.replace；Windows 目標被佔用時重試 3 次 ----
def save_json(path, obj, **kw):
    """project.json 若是 load_json 讀來的那份（_Tracked）存回原檔：寫之前重讀合併，讀到寫之間別人改的欄位不會被蓋掉（2026-12-22 sync_fix 被移除）。"""
    path = os.fspath(path)
    if not (isinstance(obj, _Tracked) and obj._path == os.path.abspath(path)): return _save_json(path, obj, None, **kw)
    for i in range(5):
        out, cur = _pj_merge(path, obj)
        if _save_json(path, out, cur if i < 4 else None, **kw):
            obj._base = json.dumps(obj, ensure_ascii=False); return path


def _save_json(path, obj, expect, tmp=None, **kw):
    """expect＝換檔前檔案應該還是這份原文；不是＝又被別人寫過，不寫、回 None 讓呼叫端重新合併。
    暫存檔名每個行程、每條執行緒各一個：兩個行程同時存同一個檔（run_pipeline 存步驟狀態、步驟自己寫進度）以前共用 <檔>.tmp，後換檔的那個 FileNotFoundError 整個當掉。
    換不進去（Windows：目標正被防毒／雲端同步／別的程式開著）重試約 3 秒（以前 0.45 秒）；還是不行或寫到一半出錯（磁碟滿）＝丟例外，原檔不動、暫存檔收掉。"""
    tmp = tmp or _tmp_name(path)
    d = os.path.dirname(os.path.abspath(path)); os.makedirs(d, exist_ok=True)
    try:
        with open(tmp, 'w', encoding='utf-8', newline='') as f:
            json.dump(obj, f, **kw); f.flush(); os.fsync(f.fileno())
        return _swap_in(tmp, path, expect)
    except BaseException as e:
        try: os.remove(tmp)
        except OSError: pass
        if isinstance(e, OSError) and e.filename == tmp: e.filename = path   # 給人看的訊息會帶檔名：講真正的檔，不講暫存檔
        raise


# ---------- 預覽代理：要不要做（2026-11-18 作者裁示 #6／#7） ----------
# Mac（Apple 晶片 VideoToolbox 能硬解 4K HEVC 4:2:2 10-bit）短片預設直接播原檔；訪談多機（2×2 同時多路）與 Windows 照舊做代理。
# 使用端：make_proxies.py --auto（背景佇列）、desktop/main.js 背景代理佇列；單元測試 tests/test_proxy_need.py。
HW_USED_RE = re.compile(r'Using hardware decoding \(videotoolbox')      # mpv：硬解有吃到（libmpv 監視器是 videotoolbox，CLI 檢查用 videotoolbox-copy）
HW_SOFT_RE = re.compile(r'Using software decoding|Falling back to software decoding|Could not create device')


def proxy_need(plat, layout, n_cams=1, hw_ok=None, force=False, kind='video'):
    """回 (要不要做代理, 原因)。plat＝sys.platform；layout＝'talk'（訪談）／'reel'（短片）；
    hw_ok＝這支素材硬解有沒有吃到（True／False／None＝沒檢查或檢查不了）；force＝系統設定「短片也做代理」（只管 Mac 短片）。
    原因：image／windows／multicam／single_cam／setting／no_hw／hw_ok"""
    if kind != 'video': return False, 'image'
    if plat != 'darwin': return True, 'windows'
    if layout == 'talk': return (True, 'multicam') if (n_cams or 0) >= 2 else (False, 'single_cam')
    if force: return True, 'setting'
    if hw_ok is False: return True, 'no_hw'
    return False, 'hw_ok'                                                # 沒檢查（None）也先不做：監視器載入後看 hwdec-current，沒吃到再補做


def hw_decode_check(path, tools=None, timeout=20):
    """Mac：這支素材 VideoToolbox 硬解有沒有吃到。回 (True／False／None, 依據)。
    先用 mpv CLI 解 3 格看 log「Using hardware decoding (videotoolbox…)」（vo=null 時只能用 -copy 版，同一顆硬體解碼器）；
    沒有 mpv 退回 ffmpeg -hwaccel videotoolbox（解不了會印 Failed setup／退回軟解）；兩個都沒有＝None。"""
    if sys.platform != 'darwin': return None, 'not_mac'
    t = tools or load_tools(); mpv = t.get('mpv') or ''
    try:
        if mpv and os.path.isfile(mpv):
            base = [mpv, '--no-config', '--vo=null', '--ao=null', '--hwdec=videotoolbox-copy', '--frames=3',
                    '--msg-level=all=no,vd=v,cplayer=info']
            # dock91：prohibited＝不進 Dock（否則每支素材都在 Dock 閃一個 mpv 圖示）；太舊的 mpv 不認這個選項（Error parsing option）→ 不帶它重跑
            r = subprocess.run(base + ['--macos-app-activation-policy=prohibited', '--', path], capture_output=True, timeout=timeout)
            out = (r.stdout + r.stderr).decode('utf-8', 'replace')
            if re.search(r'Error parsing option|Option .*not found|Unknown option', out) and 'activation-policy' in out:
                r = subprocess.run(base + ['--', path], capture_output=True, timeout=timeout)
                out = (r.stdout + r.stderr).decode('utf-8', 'replace')
            last = None
            for ln in out.splitlines():
                if HW_USED_RE.search(ln): last = True
                elif HW_SOFT_RE.search(ln): last = False
            return (last if last is not None else False), 'mpv'
        ff = t.get('ffmpeg') or 'ffmpeg'
        r = subprocess.run([ff, '-v', 'verbose', '-nostdin', '-hwaccel', 'videotoolbox', '-hwaccel_output_format', 'videotoolbox_vld', '-t', '0.2', '-i', path,
                            '-an', '-f', 'null', '-'], capture_output=True, timeout=timeout)
        err = r.stderr.decode('utf-8', 'replace')                        # 硬解出來的格子是 videotoolbox_vld；退回軟解就是一般像素格式
        return (r.returncode == 0 and 'pixfmt:videotoolbox_vld' in err and not re.search(r'Failed setup|hwaccel initialisation returned error', err)), 'ffmpeg'
    except Exception as e:
        return None, 'error: %s' % e


# ---------- 檔名規則（stop91）：素材對應「建議」用的檔名關鍵字；每條規則在 tests/test_name_rules.py 各有 10 個該中／不該中的檔名 ----------
# 英文字樣一律「前後不是英文字母」才算（底線、數字、減號、空白、句點都是邊界）：night／cam_right 裡的 gh、Microphone／Headphone 裡的 phone、iPad 的 pad、SoundDevices 的 sound、finalist 的 final 都不會中。
# 中文字樣直接比對。機型字樣（A7S、GH5…）不寫進規則：撞字太多，全景改由「長度最長＋畫面最廣」等證據判斷。
_NL, _NR = r'(?<![A-Za-z])', r'(?![A-Za-z])'
_tok = lambda *w: _NL + '(?:' + '|'.join(w) + ')' + _NR
NAME_RULES = {
    'wide': re.compile(_tok('wide', 'wideshot') + '|全景|廣角', re.I),                                           # 全景機位
    'aux': re.compile(_tok('usb', 'bluetooth', 'bt', 'sound', 'music', 'sfx', 'aux', 'phone', 'pad'), re.I),      # 非麥克風的軌（Rodecaster 的 USB／藍牙／音效板…）
    'mic': re.compile(_tok('mic', 'microphone', 'lav', 'lavalier', 'lapel', 'mics') + '|麥克風|領夾', re.I),        # 白名單：名稱裡有這些字＝是麥克風，不當 aux（USB Mic 1.wav）
    'export': re.compile(_tok('output', 'export', 'exported', 'final', 'render', 'rendered', 'preview', 'proxy') + '|成片|預覽|剪輯|' + _NL + r'v\d{1,2}' + _NR, re.I),   # 輸出檔（強證據）
    'res': re.compile(r'(?<![A-Za-z0-9])(?:1080p|2160p|720p|4k)' + _NR, re.I),                                     # 解析度字樣（弱證據：攝影機也會這樣命名，單靠它不排除）
    'camorig': re.compile(r'^(?:[A-Za-z]\d{3,4}(?:[_\-]|\b)|C\d{4}|MVI_\d+|DSC\w?\d+|IMG_\d+|GOPR\d+|GX\d+|GH\d+|DJI_\d+|MAH\d+|P\d{7}|PXL_\d+|VID_\d+)', re.I),   # 攝影機原始檔命名（A001_4K_C002、C0001、MVI_1234…）：不當輸出檔
    'intro': re.compile(_tok('intro', 'opening', 'bumper', 'logo') + '|片頭', re.I),
    'mix': re.compile(r'(?<![A-Za-z])(?:mix|stereo|master)|混音|主音', re.I),                                      # 主混音（Premix／Remix 的 mix 不算；StereoMix 算）
    'lr': re.compile(_NL + r'l_?r' + _NR, re.I),                                                                 # 錄音機的左右聲道檔（ZOOM0007_LR.WAV）：弱證據，旁邊有別的收音軌才當主混音（new_project）
    'test': re.compile(r'(^|[^a-z])(test|tmp|temp|sample|試拍|測試|test\d*)([^a-z]|$)', re.I),
    'reelmix': re.compile(r'(?<![A-Za-z])(?:mix|stereo|master|record(?:ing|er|ed)?|rec)(?![A-Za-z])|混音|主音|錄音|預錄', re.I),   # 短片模式像主混音／錄音檔的音檔
}


def name_hit(rule, name):
    """檔名（含副檔名也可）命中某條規則？rule＝NAME_RULES 的鍵。test 規則比對的是不含副檔名的名稱。"""
    n = os.path.basename(str(name).replace('\\', '/'))
    if rule == 'test': n = os.path.splitext(n)[0]
    elif rule == 'aux': return bool(NAME_RULES['aux'].search(n)) and not NAME_RULES['mic'].search(n)
    return bool(NAME_RULES[rule].search(n))


def export_kind(name):
    """輸出檔判斷：'strong'（output／final／成片…，攝影機原始檔命名除外）｜'weak'（只有 1080p／4k 這類解析度字樣，沒有攝影機原始檔命名）｜None。
    weak 單靠檔名不排除：呼叫端要再看長度是不是在主場群組之外。"""
    n = os.path.basename(str(name).replace('\\', '/'))
    if NAME_RULES['camorig'].search(n): return None
    if NAME_RULES['export'].search(n): return 'strong'
    if NAME_RULES['res'].search(n): return 'weak'
    return None


# ---------- flow92：素材掃描規則（唯一一份＝core/scan_rules.json；JS 端 desktop/scan_rules.js 讀同一個檔） ----------
import unicodedata as _ud
SCAN_RULES = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'scan_rules.json'), encoding='utf-8'))


def rel_key(rel):
    """L24：media_map／only／exclude 比對用的 key：一律 NFC、正斜線；Windows 另外不分大小寫（Mac 的 NFD 檔名、exFAT／NAS 複製來的檔名才對得上）。"""
    s = _ud.normalize('NFC', str(rel or '').replace('\\', '/'))
    return s.lower() if sys.platform == 'win32' else s


def scan_ext(mode='talk'):
    """(影片副檔名, 音檔副檔名, 照片副檔名) 元組；mode＝'talk'｜'reel'。"""
    m = SCAN_RULES['reel' if mode == 'reel' else 'talk']
    return tuple(m['video']), tuple(m['audio']), tuple(m['image'])


def unsup_info(ext, mode='talk'):
    """副檔名 → (是什麼, 建議)；不是「看得到但不能用」的格式回 None。"""
    u = SCAN_RULES['unsupported']; w = u['common'].get(ext) or (u['talk_only'].get(ext) if mode != 'reel' else None)
    return tuple(w) if w else None


def _card_ok(parts):
    """parts（相對素材根、小寫）這一層是不是卡片結構白名單內，或正在通往它的路上（不受層數限制）。"""
    for i in range(len(parts)):
        sub = parts[i:]
        if any(sub[0].endswith(s) for s in SCAN_RULES['card_dir_suffix']): return True
        for c in SCAN_RULES['card_paths']:
            n = min(len(sub), len(c))
            if sub[:n] == c[:n]: return True
    return False


def scan_dir_ok(parts, has_project=False):
    """走訪時某個資料夾（parts＝相對素材根的各層名稱）要不要進去。parts 不含素材根本身。"""
    low = [p.lower() for p in parts]; name = low[-1]
    if name.startswith('.') or name in SCAN_RULES['skip_dirs']: return False
    if has_project and name in SCAN_RULES['project_skip_dirs']: return False
    if any(name.endswith(s) for s in SCAN_RULES['skip_ext']): return False
    if len(low) >= 2 and name in SCAN_RULES['proxy_under'].get(low[-2], ()): return False
    return len(low) <= SCAN_RULES['max_depth'] or _card_ok(low)


def scan_media(root, mode='talk', only=None):
    """走訪素材資料夾，回 [{'rel', 'kind': video|audio|image|unsup, 'ext', 'what', 'hint'}]（rel 相對 root、正斜線；資料夾與檔名皆排序）。
    only（相對路徑集合）給了＝只看那幾個檔，不走訪。隱藏檔、.LRV 等代理檔、略過資料夾都不列。"""
    out = []
    if not root or not os.path.isdir(root): return out
    V, A, I = scan_ext(mode)
    def add(rel):
        f = rel.rsplit('/', 1)[-1]; ext = os.path.splitext(f.lower())[1]
        if f.startswith('.') or ext in SCAN_RULES['skip_ext']: return
        if ext in V: out.append({'rel': rel, 'kind': 'video', 'ext': ext})
        elif ext in A: out.append({'rel': rel, 'kind': 'audio', 'ext': ext})
        elif ext in I: out.append({'rel': rel, 'kind': 'image', 'ext': ext})
        else:
            w = unsup_info(ext, mode)
            if w: out.append({'rel': rel, 'kind': 'unsup', 'ext': ext, 'what': w[0], 'hint': w[1]})
    if only is not None:
        for rel in name_order(only):
            rel = str(rel).replace('\\', '/')
            if os.path.isfile(os.path.join(root, rel)): add(rel)
        return out
    root = root.rstrip('/\\') or root
    def walk(d, parts):
        try: ents = name_order(os.listdir(d))
        except OSError: return
        has_proj = 'project.json' in ents; subs = []
        for n in ents:
            p = os.path.join(d, n)
            if os.path.isdir(p): subs.append(n)
            elif os.path.isfile(p): add('/'.join(parts + [n]))
        for n in subs:
            if scan_dir_ok(parts + [n], has_proj): walk(os.path.join(d, n), parts + [n])
    walk(root, [])
    return out

# ---- 訪談機位構圖（frame120，2026-11-22 作者）：拍攝時多拍的邊切掉。以「機位」為單位，整條都套用 ----
# 存在 podcast.cam_frames[<機位主檔名>] = {zoom, x, y}：zoom 1.0～1.5（最多放大 50%）；x／y＝畫面往右／往下移動的量（占輸出畫面寬／高的比例，
# 負＝往左／上），夾在 ±(zoom−1)/2 內（不露黑邊）。沒有＝100% 不變。續錄段檔（role:more）跟主檔。
FRAME_MAX = 1.5


def frame_clamp(fr):
    """{zoom,x,y} → (z, x, y)，z 夾 1～1.5、x／y 夾 ±(z−1)/2；不合法／沒放大＝None"""
    try: z = float((fr or {}).get('zoom', 1) or 1); x = float((fr or {}).get('x', 0) or 0); y = float((fr or {}).get('y', 0) or 0)
    except (TypeError, ValueError): return None
    z = max(1.0, min(FRAME_MAX, z)); m = (z - 1) / 2; x = max(-m, min(m, x)); y = max(-m, min(m, y))
    return None if z <= 1.0001 else (z, x, y)


def cam_frame(pc, f):
    """機位檔 f（主檔或續錄檔）→ (zoom, x, y) 或 None（100%＝不變）"""
    if not f: return None
    return frame_clamp(((pc or {}).get('cam_frames') or {}).get(more_main(pc, f)))


# ---- 訪談機位調色（intcol，2026-11-30 作者批准計畫_訪談調色 §7）：以「機位」為單位，整條都套用（同機位構圖） ----
# 存在 podcast.cam_colors[<機位主檔名>] = {preset, brightness, …（＝短片 story[].color，同一個清理規則 reel_text.color_clean）, log: {lut, on}}；
# log＝Log 還原 LUT（短片存在 settings.media_log[素材]，訪談沒有那個檔，跟著機位存）。全部預設且沒有 log＝整筆刪掉。續錄段檔（role:more）跟主檔。
def cam_color(pc, f):
    """機位檔 f（主檔或續錄檔）→ (color 或 None, log LUT 檔名或 None)。color 是存檔原樣（含 on:false）；log 只在開著時回檔名。"""
    if not f: return None, None
    e = ((pc or {}).get('cam_colors') or {}).get(more_main(pc, f))
    if not isinstance(e, dict): return None, None
    c = {k: v for k, v in e.items() if k != 'log'} or None
    lg = e.get('log') if isinstance(e.get('log'), dict) else None
    return c, (str(lg['lut']) if lg and lg.get('lut') and lg.get('on') is not False else None)


def frame_vf(fr):
    """(z,x,y) → ffmpeg 濾鏡（crop 再接 scale 由呼叫端；這裡只回 crop 部分，None＝不裁）。視窗＝來源 1/z，往畫面移動的反方向取。"""
    if not fr: return ''
    z, x, y = fr
    return 'crop=w=iw/%.6f:h=ih/%.6f:x=(iw-iw/%.6f)/2-(%.6f)*iw/%.6f:y=(ih-ih/%.6f)/2-(%.6f)*ih/%.6f,' % (z, z, z, x, z, z, y, z)


def video_shape(path, ffprobe='ffprobe'):
    """第一條影像軌的 (寬, 高, 像素比例, 旋轉度數 0～359)；寬高是轉正前的編碼尺寸。讀不到回 None。"""
    try:
        r = subprocess.run([ffprobe, '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height,sample_aspect_ratio:stream_tags=rotate:stream_side_data=rotation', '-of', 'json', path],
                           capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=60)
        v = json.loads(r.stdout)['streams'][0]
        w, h = int(v['width']), int(v['height']); rot = int(float((v.get('tags') or {}).get('rotate') or 0))
        for sd in v.get('side_data_list') or []:
            if 'rotation' in sd: rot = int(float(sd['rotation']))
        a, _, b = str(v.get('sample_aspect_ratio') or '').partition(':'); sar = int(a) / int(b) if a.isdigit() and b.isdigit() and int(a) and int(b) else 1.0
        return (w, h, sar, rot % 360) if w > 0 and h > 0 else None
    except Exception: return None


def cam_format_changed(a, b, ffprobe='ffprobe'):
    """兩支影片的畫面尺寸（轉正後）或標稱幀率不同（-77-6：同一台中途換設定）；讀不到＝False"""
    def one(p):
        s = video_shape(p, ffprobe); r = _probe_rows(ffprobe, p, ['-select_streams', 'v:0', '-show_entries', 'stream=r_frame_rate'])
        try: return ((s[1], s[0]) if s[3] % 180 else (s[0], s[1])), float(Fraction(r[0][0]))
        except (TypeError, IndexError, ValueError, ZeroDivisionError): return None
    x, y = one(a), one(b)
    return bool(x and y) and (x[0] != y[0] or abs(x[1] - y[1]) > 0.01)


def video_vfr(path, ffprobe='ffprobe'):
    """(是不是可變幀率, 幀率 Fraction)；只讀檔頭＋前 300 個封包。讀不到＝None。
    三種型態：平均幀率跟標稱不同；有封包長達最短的 1.5 倍（掉格／抽格）；一成以上的封包偏離中位數超過 8%（時間戳抖動，-77-5；±1 個時間基的進位不算）。"""
    r = _probe_rows(ffprobe, path, ['-select_streams', 'v:0', '-show_entries', 'stream=r_frame_rate,avg_frame_rate'])
    if not r or len(r[0]) < 2: return None
    try: rq, aq = Fraction(r[0][0]), Fraction(r[0][1]) if r[0][1] not in ('0/0', '') else Fraction(r[0][0])
    except (ValueError, ZeroDivisionError): return None
    d = [int(x[0]) for x in _probe_rows(ffprobe, path, ['-select_streams', 'v:0', '-read_intervals', '%+#300', '-show_entries', 'packet=duration']) if x and x[0].isdigit()][:-1]
    vfr = bool(rq and abs(float(aq / rq) - 1) > 0.01)
    if len(d) > 10 and min(d) > 0:
        med = sorted(d)[len(d) // 2]
        vfr = vfr or max(d) > min(d) * 1.5 or sum(abs(x - med) > max(1, 0.08 * med) for x in d) > 0.1 * len(d)
    return vfr, (aq if vfr else rq).limit_denominator(1001)


def fit_scale_vf(w, h):
    """等比縮放到放得進 w×h（偶數尺寸；dar 含像素比例，非方形像素的素材也算得對）。後面接 fit_pad_vf 補黑邊（77-2／77-3）。
    同比例素材算出來就是 w×h，和直接 scale=w:h 一樣。"""
    return "scale=w='trunc(min(%d,%d*dar)/2+0.5)*2':h='trunc(min(%d,%d/dar)/2+0.5)*2'" % (w, h, h, w)


def fit_pad_vf(w, h):
    """置中補黑邊到 w×h；尺寸已經相同＝原樣通過。"""
    return 'pad=%d:%d:(ow-iw)/2:(oh-ih)/2:black' % (w, h)


def canon_media_path(p):
    """交棒檔（FCPXML／Premiere XML／OTIO）素材路徑的標準化（F5，2026-11-25，朋友「素材全部離線」）。
    只在 macOS 動檔案系統：①相對路徑補成絕對、~ 展開 ②符號連結／「/Volumes/Macintosh HD」這類別名解成真實路徑
    ③每一層名稱換成磁碟上實際的寫法（Unicode NFC／NFD、大小寫）：exFAT／SMB／NAS 的名稱對正規化敏感，
    專案裡存 NFC、磁碟是 NFD（或反過來）時 Python 找得到、Final Cut／Premiere 照字串比對就找不到。
    檔案不存在、非 macOS：原樣回傳（不猜）。"""
    if not p or sys.platform != 'darwin': return p
    import unicodedata
    q = os.path.abspath(os.path.expanduser(p))
    if not os.path.lexists(q): return p
    try: q = os.path.realpath(q)
    except OSError: return p
    cur, parts = '/', [x for x in q.split('/') if x]
    for i, name in enumerate(parts):
        nxt = os.path.join(cur, name)
        try: names = os.listdir(cur)
        except OSError: names = None
        if names is not None and name not in names:       # 磁碟上名稱的寫法和字串不同（正規化／大小寫）：換成磁碟上的
            nf = unicodedata.normalize('NFC', name).casefold()
            hit = next((n for n in names if unicodedata.normalize('NFC', n).casefold() == nf), None)
            if hit: nxt = os.path.join(cur, hit)
        cur = nxt
    return cur


# ---------- 剪輯習慣：記錄手動修正（2026-12-05 拆法 D：原在閉源的 habits_learn.py；App 每次手動剪／加回／換機位／拖接點背景呼叫，reel_edit 也記 reel_trim；只追加 habits/events.jsonl，行為不變） ----------
HAB_TOL = 0.05; HAB_NEAR = 1.0
def hab_now(): return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
def hab_dir(proj): return os.path.join(proj, 'habits')
def hab_ev_path(proj): return os.path.join(hab_dir(proj), 'events.jsonl')


def hab_append_event(proj, ev):
    ev = dict(v=1, t=hab_now(), **ev); os.makedirs(hab_dir(proj), exist_ok=True)
    with open(hab_ev_path(proj), 'a', encoding='utf-8', newline='\n') as f: f.write(json.dumps(ev, ensure_ascii=False) + '\n')
    return ev


# ---------- 自動結果與上下文 ----------
class HabCtx:
    def __init__(s, proj):
        s.proj, s.spec = proj, load_spec(proj); s.EP = edit_paths(proj); s._lv = s._words = None
        s.quiet = float(get_path(s.spec, 'talk.joins.cut_quiet_db', -45.0))

    def lv(s):
        if s._lv is None:
            p = next((x for x in (os.path.join(s.proj, 'talk', 'lv_cut.json'), os.path.join(s.proj, 'talk', 'lv_main.json')) if os.path.exists(x)), None)
            try: s._lv = load_json(p) if p else []
            except Exception: s._lv = []
        return s._lv

    def lvl(s, t):
        L = s.lv(); return L[min(len(L) - 1, max(0, int(round(t / 0.02))))] if L else None

    def words(s):
        if s._words is None:
            s._words = []
            tn = [os.path.join(s.proj, 'talk', 'transcript_%s.json' % sp['name']) for sp in get_path(s.spec, 'podcast.speakers', []) or []]
            for p in [p for p in tn if os.path.exists(p)] or [os.path.join(s.proj, 'talk', 'transcript_mix.json')]:
                try: s._words += [(float(w[0]), float(w[1]), str(w[2]) if len(w) > 2 else '') for x in (load_json(p) or []) for w in (x.get('w') or [])]
                except Exception: pass
            s._words.sort()
        return s._words

    def ctx(s, t):
        L = s.lv(); lv = [round(s.lvl(t + k * 0.04)) for k in range(-7, 8)] if L else []
        return {'lv': lv, 'words': [[round(a, 3), round(b, 3), x] for a, b, x in s.words() if b >= t - 0.5 and a <= t + 0.5][:6]}

    def snaps(s):
        try: return [tuple(x) for x in (load_json(s.EP['final']).get('snaps') or [])]
        except Exception: return []

    def autos(s):   # 自動刪除範圍 [(ref, A0, A1)]
        out = [('snap:%.3f' % na, sa, sb) for na, nb, sa, sb in s.snaps()]
        if not s.EP.get('raw'):
            try: out += [('plan:%d' % i, float(c['src_a']), float(c['src_b'])) for i, c in enumerate(load_json(os.path.join(s.proj, 'talk', 'cut_plan.json')) or []) if c.get('action', 'remove') == 'remove']
            except Exception: pass
        return out

    def switches(s):   # 自動切換點 [(src 秒, 前機位, 後機位, 前段長, 後段長)]
        try: c = load_json(s.EP['base'])
        except Exception: return [], []
        fr = fps(s.spec); t = float(c.get('start_s', 0.0)); sh = []
        for x in c.get('clips', []): d = int(x['frames']) / fr; sh.append((t, t + d, x.get('camera'))); t += d
        return [(sh[i][0], sh[i - 1][2], sh[i][2], sh[i - 1][1] - sh[i - 1][0], sh[i][1] - sh[i][0]) for i in range(1, len(sh)) if sh[i][2] != sh[i - 1][2]], sh


def hab_cut_fix(C, kind, a, b, own=None):
    """手動剪／加回 [a,b] 對自動刪除範圍的修正：回 fix 或 None。own＝這筆選字剪自己的貼齊範圍（不跟自己比）。"""
    best = None
    for ref, A0, A1 in C.autos():
        if own and abs(A0 - own[0]) < 1e-3 and abs(A1 - own[1]) < 1e-3: continue
        f = None
        if kind == 'cut':
            if A0 - HAB_TOL <= a <= A1 + HAB_TOL and b > A1 + 0.01 and b - A1 <= HAB_NEAR: f = ('in', A1, b - A1)            # 訖點延後（多剪）
            elif A0 - HAB_TOL <= b <= A1 + HAB_TOL and a < A0 - 0.01 and A0 - a <= HAB_NEAR: f = ('out', A0, a - A0)        # 起點提前
        else:
            if a <= A0 + HAB_TOL and b >= A1 - HAB_TOL: f = ('restore', A1, 0.0)                                          # 整段加回
            elif A0 + 0.01 < a < A1 and b >= A1 - HAB_TOL and A1 - a <= HAB_NEAR: f = ('in', A1, a - A1)                 # 訖點提前（加回尾巴）
            elif A0 < b < A1 - 0.01 and a <= A0 + HAB_TOL and b - A0 <= HAB_NEAR: f = ('out', A0, b - A0)               # 起點延後（加回開頭）
        if f and (best is None or abs(f[2]) < abs(best['delta'])):
            lv = C.lvl(f[1]); best = {'ref': ref, 'side': f[0], 'auto': round(f[1], 3), 'delta': round(f[2], 3), 'q': bool(lv is not None and lv < C.quiet)}
    return best


def hab_cam_fix(C, a, b, cam):
    sw, sh = C.switches(); out = []
    for t, c0, c1, l0, l1 in sw:
        for e in (a, b):
            if abs(e - t) <= HAB_NEAR and abs(e - t) > 0.01 and cam in (c0, c1): out.append({'ref': 'switch:%.3f' % t, 'side': 'switch', 'auto': round(t, 3), 'delta': round(e - t, 3), 'to': c1})
    for i, (s0, s1, c) in enumerate(sh):   # 整段被蓋掉、改成鄰居機位的短鏡頭
        nb = {sh[j][2] for j in (i - 1, i + 1) if 0 <= j < len(sh)}
        if a <= s0 + HAB_TOL and b >= s1 - HAB_TOL and c != cam and cam in nb and s1 - s0 < 8.0: out.append({'ref': 'shot:%.3f' % s0, 'side': 'drop', 'auto': round(s0, 3), 'delta': round(s1 - s0, 3)})
    return out


def hab_record(proj, ev):
    C = HabCtx(proj); mode = habits_mode(C.spec); k = ev.get('kind'); e = {'mode': mode, 'kind': k}
    if k in ('cut', 'keep'):
        a, b = round(float(ev['a']), 3), round(float(ev['b']), 3); e.update(a=a, b=b, text=str(ev.get('text', ''))[:40])
        own = None
        if ev.get('exact'): e['exact'] = True
        elif k == 'cut':
            own = next(((sa, sb) for na, nb, sa, sb in C.snaps() if abs(na - a) < 2e-3 and abs(nb - b) < 2e-3), None)
            if own: e['auto'] = [round(own[0], 3), round(own[1], 3)]
        f = hab_cut_fix(C, k, a, b, own)
        if f: e['fix'] = f; e['ctx'] = C.ctx(f['auto'])
    elif k == 'cam':
        a, b = round(float(ev['a']), 3), round(float(ev['b']), 3); e.update(a=a, b=b, cam=str(ev.get('cam', '')))
        fx = hab_cam_fix(C, a, b, e['cam'])
        if fx: e['fix'] = fx
    elif k == 'roll':   # 時間軸拖接點：最後一筆 roll 歷史（接點錄音機秒、幀數、兩側機位）
        try: h = [x for x in load_json(C.EP['hist']) if x.get('op') == 'roll'][-1]
        except Exception: return None
        d = int(h['delta']) / fps(C.spec); t = float(h['src'])
        e.update(a=round(t, 3), b=round(t + d, 3), cams=h.get('cams'), text='→'.join(map(str, h.get('cams') or []))); e['fix'] = [{'ref': 'switch:%.3f' % t, 'side': 'switch', 'auto': round(t, 3), 'delta': round(d, 3), 'to': (h.get('cams') or [None, None])[-1]}]
    elif k == 'undo': e['of'] = str(ev.get('of', 'cut'))
    else: return None
    return hab_append_event(proj, e)


# ---------- 逐幀「誰在講話」標籤（2026-12-05 拆法 B1：原在閉源的 speaker_switch.py；talk_transcribe_mix（開源）與 speaker_switch 都用，行為不變） ----------
VAD_DEFAULTS = {'floor_db': -62.0, 'snr_db': 12.0, 'dominance_db': 8.0, 'smooth_ms': 100, 'hangover_ms': 400,
            'min_speech_ms': 250, 'noise_percentile': 10, 'overlap_window_ms': 1000, 'overlap_density': 0.5, 'co_rel_db': -12.0}


def vad_smooth(xs, n):
    if n <= 1:
        return xs[:]
    out, acc, q = [], 0.0, []
    for x in xs:
        q.append(x); acc += x
        if len(q) > n:
            acc -= q.pop(0)
        out.append(acc / len(q))
    return out


def quiet_tail(x, n, v, seen=None):
    """分軌比較早停：音量包絡補到 n 格，補的部分＝這個人沒講話。補「這條軌自己的底噪」（label_frames 用的百分位值）而不是 -120：
    補 -120 會把底噪拉低、門檻跟著降，前面的底噪就變成在講話。seen＝引擎實際看到的整條（前面補過靜音／裁過的）；沒給＝x 本身。"""
    if len(x) >= n or not x: return x
    s = sorted(seen if seen else x)
    return x + [s[min(len(s) - 1, int(len(s) * v['noise_percentile'] / 100))]] * (n - len(x))


NO_REC_S, NO_REC_MIN_S = 5.0, 10.0


def no_rec_floor(x, v):
    """逐字稿分字用（77fix6）：連續 ≥ NO_REC_S 的純靜音（−120＝聲音全是 0：晚開錄、中間停錄、時間軸起點前移補的頭）換成這條軌自己有在錄時的底噪，門檻就跟沒有那段時一樣。
    不換的話，沒錄的時間超過一成，底噪就變成 −120、門檻掉到最低，環境聲被當成在講話。
    短的純靜音留著（降噪閘門、剪過的分軌在句子之間就是 0，底噪本來就那麼低）；有在錄的不到 NO_REC_MIN_S（含整條靜音）＝算不出底噪，不換。沒有這種靜音＝原樣回傳。
    切機位（speaker_switch 的 Python／Rust 兩版）不走這裡，結果不變；要不要一起改留到 -78（分支 nx-78-floor）。"""
    if not x or min(x) > -120.0: return x
    w = int(round(NO_REC_S / FRAME_S)); runs = [(z, list(g)) for z, g in itertools.groupby(x, lambda y: y <= -120.0)]
    s = sorted(y for z, g in runs if not z or len(g) < w for y in g)
    if len(s) == len(x) or len(s) < int(round(NO_REC_MIN_S / FRAME_S)): return x
    nf = s[min(len(s) - 1, int(len(s) * v['noise_percentile'] / 100))]
    return [y for z, g in runs for y in (g if not z or len(g) < w else [nf] * len(g))]


def label_frames(levels, v, grp=None):
    """每幀標籤：講話者索引、'O'（重疊）或 None（靜音）。
    grp：每位講話者所屬的機位組（同一台攝影機拍到的人同一組，2026-11-04）；同組的人一起講不算重疊（畫面本來就同一台），標成比較大聲的那位。"""
    grp = grp or list(range(len(levels)))
    n = min(len(x) for x in levels)
    sm = [vad_smooth(x[:n], max(1, int(v['smooth_ms'] / 1000 / FRAME_S))) for x in levels]
    th = []
    for x in levels:
        s = sorted(x[:n])
        nf = s[min(len(s) - 1, int(len(s) * v['noise_percentile'] / 100))]
        th.append(max(v['floor_db'], nf + v['snr_db']))
    # 各軌的「平常說話音量」（高於門檻的幀的第 75 百分位）：每個人麥克風增益不同，比較誰大聲前要先扣掉
    ref = []
    for i, x in enumerate(sm):
        talk = sorted(y for y in x if y >= th[i])
        ref.append(talk[int(len(talk) * 0.75)] if talk else th[i] + 10)
    labels = []
    for t in range(n):
        act = [i for i in range(len(sm)) if sm[i][t] >= th[i]]
        if not act:
            labels.append(None)
        elif len(act) == 1:
            labels.append(act[0])
        else:
            rel = {i: sm[i][t] - ref[i] for i in act}
            top = max(act, key=lambda i: rel[i])
            others = [rel[i] for i in act if grp[i] != grp[top]]
            labels.append(top if not others or rel[top] - max(others) >= v['dominance_db'] else 'O')
    # 真重疊時兩人音量逐幀你高我低，單幀的「音量差」會被切碎。改看「同時開口」：
    # 兩軌都高於門檻、且都接近自己平常的說話音量（串音通常比本人低 15 dB 以上，不會算進來），並看一段時間內的持續密度
    w = max(1, int(v.get('overlap_window_ms', 1000) / 1000 / FRAME_S))
    co = [1 if len({grp[i] for i in range(len(sm)) if sm[i][t] >= th[i] and sm[i][t] - ref[i] >= v.get('co_rel_db', -12.0)}) >= 2 else 0
          for t in range(n)]
    cum = [0]
    for x in co:
        cum.append(cum[-1] + x)
    for t in range(n):
        lo, hi = max(0, t - w // 2), min(n, t + w // 2 + 1)
        if (cum[hi] - cum[lo]) / (hi - lo) >= v.get('overlap_density', 0.5):
            labels[t] = 'O'
    return labels, th


# ---------- 機位對應共用小函式（2026-12-05 拆法：原在閉源的 cam_assign.py；自動判斷與手動入口 cam_override.py 都用，行為不變） ----------
def tx_edited(proj, spec):
    """使用者改過幾句（講者逐字稿跟原始辨識比；跟 desktop/autosave.js txEdited 同一套算法）。講者檔剛因為換收音退到 talk/_stale（還沒重新分字）＝看那一份。"""
    T = os.path.join(proj, 'talk')
    def rd(n):
        for d in (T, os.path.join(T, '_stale')):
            p = os.path.join(d, 'transcript_%s.json' % n)
            if n in who and not os.path.exists(p): continue
            try: x = load_json(p)
            except Exception: return None
            return [g for g in x if isinstance(g, dict)] if isinstance(x, list) else None
    who = [str(sp['name']) for sp in get_path(spec, 'podcast.speakers', []) or [] if get_path(sp, 'audio.file')]
    key = lambda g: (int(round(float(g.get('s') or 0) * 1000)), ''.join(str(w[2]) for w in g.get('w') or [])); base = rd('mix' if who else 'mix.orig')
    if base is None: return 0
    base = {key(g) for g in base}; return sum(bool(key(g) not in base or g.get('kept')) for n in who or ['mix'] for g in rd(n) or [])


def tx_retire_speaker(proj, name):
    """這位講話者的收音換了 → 他的逐字稿退到 talk/_stale（不刪），流程會重新分字。放這裡：重新分字從這裡接回改過的字、對齊平移時間也會一起移（以前改名 .old，兩邊都看不到＝改過的字不見；A7）。"""
    n = 'transcript_%s.json' % name; p = os.path.join(proj, 'talk', n)
    if os.path.exists(p): os.makedirs(os.path.join(proj, 'talk', '_stale'), exist_ok=True); os.replace(p, os.path.join(proj, 'talk', '_stale', n))


def tx_retire_mix(proj, spec):
    """總混音換成另一段聲音（spec＝換之前或之後都可以）。改過字＝逐字稿留在原位，只留「整支重聽」記號，逐字稿那步照 77fix5 先問（A7：以前一律改名 .old，那一步以為是新專案就直接重聽、蓋掉改過的字）；沒改過字＝照舊退成 .old、直接重聽。"""
    p = os.path.join(proj, 'talk', 'transcript_mix.json')
    if not os.path.exists(p): return
    if tx_edited(proj, spec): save_json(os.path.join(proj, 'talk', 'transcript_extend.json'), {'full': True, 'sound': True, 'swap': True})
    else: os.replace(p, p + '.old')


def cam_mark_stale(proj, step):                                           # 讓 run_pipeline 知道要從哪步重跑（logic.json 的 stale_from）
    lp = os.path.join(proj, 'logic.json')
    try: lg = json.load(open(lp, encoding='utf-8'))
    except Exception: lg = {}
    order = ['rescan', 'setup', 'sync', 'cam_check', 'transcript', 'cleanup', 'cuts', 'switch', 'apply_cuts', 'project', 'verify']
    old = lg.get('stale_from')
    if old not in order or order.index(step) < order.index(old): lg['stale_from'] = step
    save_json(lp, lg, ensure_ascii=False, indent=1)


def cam_remap_proxies(proj, pc, offsets):
    """代理檔清單跟著新配法改 key／label（共用一台的 key＝第一位、label＝「講話者2＋講話者3」；沒人用的特寫機 key＝cam:<檔名>）"""
    pxj = os.path.join(proj, 'proxy', 'proxies.json')
    if not os.path.exists(pxj): return
    try:
        px = load_json(pxj); old_key_src = {c['key']: c['source'] for c in px.get('cams', [])}
        by_src = {g['source']: g for g in cam_groups(pc)}; key_of = {}
        for c in px.get('cams', []):
            if c['source'] == (pc.get('wide') or {}).get('camera'): c['key'], c['label'] = 'wide', '全景'; key_of[c['source']] = 'wide'; continue   # who104：全景可換台
            g = by_src.get(c['source'])
            c['key'], c['label'] = (g['key'], g['label']) if g else ('cam:' + os.path.basename(c['source']), os.path.basename(c['source']))
            c['offset_s'] = offsets.get(c['source'], c.get('offset_s')); key_of[c['source']] = c['key']
        if px.get('grid') and px['grid'].get('cells'): px['grid']['cells'] = [key_of.get(old_key_src.get(k, ''), k) for k in px['grid']['cells']]
        save_json(pxj, px, ensure_ascii=False, indent=1)
    except Exception as e: print(msg('ex.154'), e, flush=True)

def cam_role(c): return (c.get('role') or '') if isinstance(c, dict) else ''   # who104：podcast.cameras[].role＝'wide'（備用全景）／'unused'（不使用）／'broll'（B-roll 素材）／空＝特寫機

def sync_media_map(P, m):
    """who104：確認過的 media_map（重新掃描會照它走）跟著「人物對應」改：影片的角色 wide／close／unused；主全景排在其他全景前面。
    同一台拍多人：speaker＝第一位、also＝其他人（who104 #2，確認視窗也能多選）。"""
    mm = P.get('media_map') or {}; its = mm.get('items')
    if not mm.get('confirmed') or not isinstance(its, list): return
    K = rel_key; rel = lambda f: append_rel(P, f)
    by = {K(rel(f)): v for f, v in m.items()}
    for it in its:
        v = by.get(K(it.get('rel')))
        if v is None or it.get('role') not in ('wide', 'close', 'unused', 'intro', 'broll', 'more') or it.get('stream') is not None: continue
        if v == 'wide': it['role'] = 'wide'; it['speaker'] = ''; it.pop('also', None)
        elif v in ('unused', 'broll'): it['role'] = v; it['speaker'] = ''; it.pop('also', None)
        elif isinstance(v, dict): it['role'] = 'more'; it['speaker'] = ''; it['of'] = rel(v.get('more_of')); it.pop('also', None)
        else:
            it['role'] = 'close'; it['speaker'] = v[0] if v else ''; it.pop('of', None)
            if len(v) > 1: it['also'] = list(v[1:])
            else: it.pop('also', None)
    w = K(rel((P.get('podcast') or {}).get('wide', {}).get('camera') or ''))
    iw = next((k for k, it in enumerate(its) if K(it.get('rel')) == w and it.get('role') == 'wide'), None)
    i0 = next((k for k, it in enumerate(its) if it.get('role') == 'wide'), None)
    if iw is not None and i0 is not None and iw > i0: its.insert(i0, its.pop(iw))


def cam_roles(P):
    """專案現在每支影片的角色 {檔: 'wide'｜[講話者…]｜'unused'｜'broll'｜{'more_of': 主檔}}；主檔已經沒在用的續錄段＝unused"""
    pc = P.get('podcast') or {}; out = {}; w = (pc.get('wide') or {}).get('camera')
    if w: out[w] = 'wide'
    for s in pc.get('speakers') or []:
        if s.get('camera') and out.get(s['camera']) != 'wide': out.setdefault(s['camera'], []).append(s.get('name') or '')
    cs = [c for c in pc.get('cameras') or [] if isinstance(c, dict) and c.get('file')]
    for c in cs:
        if cam_role(c) != 'more' and c['file'] not in out: out[c['file']] = cam_role(c) or []
    for c in cs:
        if cam_role(c) == 'more': out[c['file']] = {'more_of': c.get('of')} if out.get(c.get('of')) == 'wide' or isinstance(out.get(c.get('of')), list) else 'unused'
    return out


def map_gone(P):
    """上次重新掃描時不在、到現在專案裡也還沒有的檔（rel_key；new_project.py 掃描當下記在 media_map.gone）"""
    Q = json.loads(json.dumps(P)); cam_unjoin(Q); pc = Q.get('podcast') or {}; g = {rel_key(x) for x in (P.get('media_map') or {}).get('gone') or []}
    return g - {rel_key(append_rel(Q, f)) for f in [(pc.get('wide') or {}).get('camera'), *(s.get('camera') for s in pc.get('speakers') or []), *(c.get('file') for c in pc.get('cameras') or [] if isinstance(c, dict)), *(d['file'] for d, _ in _audio_refs(pc)), *(x for j in pc.get('audio_joins') or [] for x in j.get('parts') or [])] if f} if g else g


def gone_taken(P, role, name=''):
    """檔不在的時候，使用者自己把那個角色（mix／audio／cam）換成別支：原本那支放回來不再搶位子（它還有別的用途、後面還接著續錄段的照舊等它回來）"""
    mm = P.get('media_map') or {}; its = mm.get('items') or []
    mine = lambda i: i.get('role') == 'main' if role == 'mix' else i.get('role') == ('close' if role == 'cam' else 'speaker') and not i.get('backup') and [n for n in (i.get('speaker'), *(i.get('also') or [])) if n] == [name]
    drop = {rel_key(i.get('rel')) for i in its if mine(i)} - {rel_key(x) for i in its if i.get('role') != 'unused' and not mine(i) for x in (i.get('rel'), i.get('of')) if x}
    if mm.get('gone'): mm['gone'] = [x for x in mm['gone'] if rel_key(x) not in drop]


def sync_cam_map(P, was):
    """自動人物對應、時間軸拖放／刪除軌道改了機位 → 確認過的對應照套用後的全部機位寫（was＝改之前的 cam_roles，拿掉的那幾支才認得出來）。
    整支拿掉的＝不使用；它的聲音還有人在用（左右各一人、相機收音）＝留成沒指定人的特寫，不然下次在確認視窗改別的，那位的聲音會一起不見。
    片頭那支也在這次要寫的裡面（被拖去當機位，或剛換下來；一列只能寫一個角色）＝整份不寫，照 -79 原本的路，回 True。"""
    mm = P.get('media_map') or {}; its = mm.get('items')
    if not mm.get('confirmed') or not isinstance(its, list) or not P.get('podcast'): return      # 影片剪輯專案沒有 podcast
    Q = json.loads(json.dumps(P)); cam_unjoin(Q); snd = {rel_key(append_rel(P, d['file'])) for d, _ in _audio_refs(Q['podcast'])}; keep = lambda f: [] if rel_key(append_rel(P, f)) in snd else 'unused'
    for f in was:
        if keep(f) == [] and f not in cam_roles(Q): Q['podcast'].setdefault('cameras', []).append({'file': f})
    now = cam_roles(Q); m = dict(now, **{f: 'unused' for f in was if f not in now}); io = {rel_key(i.get('rel')) for i in its if i.get('role') == 'intro'}
    if any(rel_key(append_rel(P, f)) in io for f in m): return True
    ns = {s.get('name') for s in P['podcast'].get('speakers') or []} | {i.get('speaker') for i in its if i.get('role') == 'speaker' and rel_key(i.get('rel')) in snd}      # 後半：那條收音還有人在用＝只是改了名
    gone = map_gone(P); away = {i.get('speaker') for i in its if i.get('role') == 'speaker' and rel_key(i.get('rel')) in gone}
    for i in its:                                                    # 整位不在專案裡的人（錄音檔暫時不在、收音設成不使用）：這次沒動到他的相機，對應表就照樣記著他，收音回來時特寫才接得回去；錄音檔不在的（away），那支這次換給別人也一起記著
        ps = [n for n in (i.get('speaker'), *(i.get('also') or [])) if n]; f = next((x for x, v in m.items() if isinstance(v, list) and rel_key(append_rel(P, x)) == rel_key(i.get('rel'))), None) if i.get('role') == 'close' and set(ps) - ns else None
        if f: same = was.get(f, m[f]) == m[f]; m[f] = [n for n in ps if n in m[f] or n not in ns and (same or n in away)] + [n for n in m[f] if n not in ps]
    hold = {rel_key(i.get('rel')) for i in its if i.get('role') == 'more' and rel_key(i.get('of')) in gone}; m = {f: v for f, v in m.items() if rel_key(append_rel(P, f)) not in hold or v != 'unused' or was.get(f, v) != v}      # 接的那支暫時不在：續錄照樣記著
    w1 = lambda d: next((f for f, v in d.items() if v == 'wide'), None); top = next((rel_key(i.get('rel')) for i in its if i.get('role') == 'wide'), None) in gone and w1(was or now) == w1(now)      # 主全景暫時不在、這次也沒換：不拿頂替的那支排到前面
    have = {rel_key(i.get('rel')) for i in its if i.get('stream') is None}
    its += [{'rel': append_rel(P, f), 'channel': None, 'role': 'unused', 'speaker': ''} for f in m if rel_key(append_rel(P, f)) not in have]
    sync_media_map(dict(P, podcast={}) if top else P, m)


def closeup_cams(pc):
    """特寫機清單：podcast.cameras（「人物對應」記下的，沒人用的那台也留著；role＝wide／unused 的不算）＋講話者目前的 camera；回傳 {檔名: 偏移或 None}"""
    out = {}
    for c in pc.get('cameras') or []:
        f = c.get('file') if isinstance(c, dict) else c
        if f and not cam_role(c): out[f] = c.get('offset_s') if isinstance(c, dict) else None
    for g in cam_groups(pc): out[g['source']] = g['offset_s']
    out.pop((pc.get('wide') or {}).get('camera'), None)
    return out

def apply_cam_map(pc, want, offsets):
    """want：{講話者: 攝影機檔或 ''}；同一台的偏移統一成那台的；也更新 podcast.cameras。回傳有沒有改。
    時鐘漂移率（2026-11-11）跟著攝影機走：camera_drift_ppm 照該檔原本的值（av_sync 量的），沒有就不寫（＝0，跟以前一樣）。"""
    dr = {}
    for c in pc.get('cameras') or []:
        if isinstance(c, dict) and c.get('file') and c.get('drift_ppm'): dr[c['file']] = float(c['drift_ppm'])
    for s in pc.get('speakers') or []:
        if s.get('camera') and 'camera_drift_ppm' in s: dr[s['camera']] = float(s.get('camera_drift_ppm') or 0)
    changed = False
    for sp in pc['speakers']:
        if sp['name'] not in want: continue
        cam = want[sp['name']] or ''
        if cam != (sp.get('camera') or ''): sp['camera'] = cam; changed = True
        if cam and offsets.get(cam) is not None and sp.get('camera_offset_s') != offsets[cam]: sp['camera_offset_s'] = offsets[cam]; changed = True
        d_ = dr.get(cam, 0.0) if cam else 0.0
        if (d_ or 'camera_drift_ppm' in sp) and sp.get('camera_drift_ppm') != d_: sp['camera_drift_ppm'] = d_; changed = True
    known = closeup_cams(pc)
    for f in known:
        if offsets.get(f) is not None: known[f] = offsets[f]
    keep = [c for c in pc.get('cameras') or [] if cam_role(c) and c.get('file') not in known]   # who104：備用全景／不使用的那幾台原樣留著
    gs = {c.get('file') for c in pc.get('cameras') or [] if isinstance(c, dict) and c.get('sync_src') == 'guess'}      # 位置是先排的：這個記號要跟著留（沒指定給人的相機只記在這裡）
    pc['cameras'] = [dict({'file': f, 'offset_s': o}, **({'drift_ppm': dr[f]} if dr.get(f) else {}), **({'sync_src': 'guess'} if f in gs else {})) for f, o in known.items()] + keep
    return changed


# ---------- Rust 化（P4′，2026-12-02 rust0b）：閉源演算法 Python／Rust 切換（開源薄殼用） ----------
# 計畫：內部計畫文件 §2.2／§2.3／§5.3；範本：rust/shim/TEMPLATE.py。
# 每支 core/<模組>.py 轉成薄殼後，入口只剩 sys.exit(common.alg_dispatch(MODULE, py_main, prepare=…, finish=…))。
# 開關：環境變數 ATRO_ALG（py｜rust｜both，測試用，優先）＞專案設定 alg.engine.<模組>＞預設 rust（2026-12-06 作者定案；atro-alg 不在或版本不合才退回 py，並記到 <專案>/logs/alg_fallback.jsonl）。
#   py：跑 Python 版（過渡期的標準答案）。
#   rust：前處理（寫輸入清單）→ atro-alg <模組> …（stdout／stderr／結束碼原樣傳回）→ 後處理。執行檔不在、太舊（結束碼 5）
#         → 退回 Python 版；缺輸入（結束碼 3）→ 重做前處理（force）再跑一次。Rust 不回頭叫 Python。
#   both：先跑 Rust（輸出寫成 *.rust.json，不蓋標準答案）、再跑 Python（照常輸出、結果以它為準）→ atro-alg diff 逐欄位比，
#         一行記到 <專案>/logs/alg_diff.jsonl。Rust 那一半出任何錯都不影響 Python 的結果。
ALG_PROTO = 1                                    # 輸入清單協定版本（與 rust/crates/proj/src/manifest.rs PROTO 相同）
ALG_EXIT_MISSING, ALG_EXIT_PROTO, ALG_EXIT_UNKNOWN = 3, 4, 5
ALG_ENGINES = ('py', 'rust', 'both')
ALG_DEFAULT = 'rust'                             # 預設引擎（2026-12-06）；設 py 才是純 Python


def alg_engine(proj, module):
    """這支模組用哪一版（py／rust／both）。"""
    e = (os.environ.get('ATRO_ALG') or '').strip().lower()
    if e in ALG_ENGINES: return e
    try: e = str(get_path(load_spec(proj), 'alg.engine.' + module) or ALG_DEFAULT).strip().lower()
    except Exception: e = ALG_DEFAULT
    return e if e in ALG_ENGINES else ALG_DEFAULT


def alg_fallback_log(proj, module, reason):
    """rust 預設退回 Python 時留紀錄：<專案>/logs/alg_fallback.jsonl 一行（時間、模組、原因）＋stderr 一行。
    App 的 alg_direct 退回時寫同一份檔（desktop/alg_direct.js），試用時看這份就知道有沒有偷偷退回。"""
    try:
        if proj:
            lp = os.path.join(proj, 'logs', 'alg_fallback.jsonl'); os.makedirs(os.path.dirname(lp), exist_ok=True)
            with open(lp, 'a', encoding='utf-8', newline='\n') as f:
                f.write(json.dumps({'at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'module': module, 'reason': reason, 'via': 'py_shim'}, ensure_ascii=False) + '\n')
    except Exception: pass


def alg_bin():
    """atro-alg 執行檔：EDITDESK_ALG_BIN＞tools.json 的 alg＞開發樹 rust/target/release/atro-alg。找不到回 ''。"""
    exe = 'atro-alg.exe' if os.name == 'nt' else 'atro-alg'
    c = [os.environ.get('EDITDESK_ALG_BIN') or '']
    try: c.append(load_tools().get('alg') or '')
    except Exception: pass
    c.append(os.path.join(ZONE, 'rust', 'target', 'release', exe))
    return next((x for x in c if x and os.path.isfile(x)), '')


def alg_manifest(proj, module, args, paths=None, levels=None, extra=None, deps=None):
    """寫輸入清單 <專案>/.alg/<模組>.in.json（Rust 只讀這份：實際檔案路徑、音量包絡、預先算好的值）。
    deps＝清單內容所依據的檔案（設定檔、計畫檔…）：記下當下的 [大小, 修改時間 ns]（不在＝null）。App 直接叫 atro-alg（不經 Python 薄殼）時，
    Rust 比對這份戳記，任一個變了＝清單過期（結束碼 3），呼叫端退回 Python 薄殼重做前處理。薄殼自己跑時剛寫完，永遠對得上。"""
    p = os.path.join(proj, '.alg', module + '.in.json')
    d = {'proto': ALG_PROTO, 'module': module, 'args': list(args), 'paths': paths or {}, 'levels': levels or {}, 'extra': extra or {}}
    if deps is not None:
        st = {}
        for f in deps:
            try: x = os.stat(f); st[f] = [x.st_size, x.st_mtime_ns]
            except OSError: st[f] = None
        d['deps'] = st
    save_json(p, d, ensure_ascii=False, indent=1)
    return p


def _alg_call(exe, module, argv, env=None, out=None):
    """跑 atro-alg；out＝None 時 stdout 直接給呼叫端（照原樣輸出），否則寫進該檔。回結束碼。"""
    sys.stdout.flush(); sys.stderr.flush()
    kw = {'env': dict(os.environ, **(env or {}))}
    if os.name == 'nt':
        kw['creationflags'] = 0x08000000                              # CREATE_NO_WINDOW
        kw['stderr'] = 2                                              # Windows：配 CREATE_NO_WINDOW 時一定要指定 handle，否則子行程繼承不到、stdout／stderr 整個消失
        if out is None: kw['stdout'] = 1
    if out is None: return subprocess.run([exe, module] + list(argv), **kw).returncode
    with open(out, 'wb') as f: return subprocess.run([exe, module] + list(argv), stdout=f, **kw).returncode


class _AlgTee:
    """both 模式：Python 版的 print 照常輸出，同時存一份給比對。"""
    def __init__(self, a, b): self.a, self.b = a, b
    def write(self, s): self.a.write(s); self.b.write(s); return len(s)
    def flush(self): self.a.flush(); self.b.flush()
    def __getattr__(self, k): return getattr(self.a, k)


def _alg_py(py_main, argv, capture=None):
    """在同一行程跑 Python 版，回結束碼（sys.exit 的值照 Python 規則換算）。capture＝檔案路徑時同時存一份 stdout。"""
    import contextlib, io
    buf = io.StringIO() if capture else None
    try:
        if buf is None: r = py_main(list(argv))
        else:
            with contextlib.redirect_stdout(_AlgTee(sys.stdout, buf)): r = py_main(list(argv))
        code = int(r or 0) if isinstance(r, (int, type(None))) else 1
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else (0 if e.code is None else (print(e.code, file=sys.stderr) or 1))
    if buf is not None:
        with open(capture, 'w', encoding='utf-8', newline='') as f: f.write(buf.getvalue())
    return code


def alg_dispatch(module, py_main, argv=None, prepare=None, finish=None, call=None):
    """薄殼入口。py_main(argv)＝Python 版；prepare(proj, args, force)＝前處理（寫輸入清單）；finish(proj, args)＝Rust 跑完的後處理。
    call(exe, module, argv, env, out)＝取代「叫一次 atro-alg」（funnel：Rust → 開源 Python 臉部 → Rust 分段跑），預設 _alg_call。
    回結束碼（呼叫端 sys.exit 它）。"""
    call = call or _alg_call
    argv = list(sys.argv[1:] if argv is None else argv)
    proj, rest = parse_project(argv)
    eng = alg_engine(proj, module)
    if eng == 'py': return _alg_py(py_main, argv)
    exe = alg_bin()
    if eng == 'rust':
        if not exe:
            print('[alg] 找不到 atro-alg 執行檔（可能被防毒隔離或沒有安裝），%s 改用 Python 版' % module, file=sys.stderr)
            alg_fallback_log(proj, module, 'no_binary')
            return _alg_py(py_main, argv)
        if prepare: prepare(proj, rest, False)
        rc = call(exe, module, argv)
        if rc == ALG_EXIT_MISSING and prepare:
            prepare(proj, rest, True); rc = call(exe, module, argv)
        if rc in (ALG_EXIT_UNKNOWN, ALG_EXIT_PROTO):
            print('[alg] atro-alg 沒有 %s 或版本不合（結束碼 %d），改用 Python 版' % (module, rc), file=sys.stderr)
            alg_fallback_log(proj, module, 'exit_%d' % rc)
            return _alg_py(py_main, argv)
        if rc == 0 and finish: finish(proj, rest)
        return rc
    # both：Rust（輸出加 .rust）→ Python（標準答案）→ 比對
    d = os.path.join(proj, '.alg'); os.makedirs(d, exist_ok=True)
    rs_out, py_out = os.path.join(d, module + '.stdout.rust.txt'), os.path.join(d, module + '.stdout.py.txt')
    note = None
    try:
        if not exe: note = 'no_binary'
        else:
            if prepare: prepare(proj, rest, False)
            rc = call(exe, module, argv, env={'ATRO_ALG_OUT_SUFFIX': '.rust'}, out=rs_out)
            if rc == ALG_EXIT_MISSING and prepare:
                prepare(proj, rest, True); rc = call(exe, module, argv, env={'ATRO_ALG_OUT_SUFFIX': '.rust'}, out=rs_out)
            if rc: note = 'rust_exit_%d' % rc
    except Exception as e:
        note = 'rust_error: %s' % e
    code = _alg_py(py_main, argv, capture=py_out)
    try:
        if note is None:
            r = subprocess.run([exe, 'diff', '--module', module, '--project', proj], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               **({'creationflags': 0x08000000} if os.name == 'nt' else {}))
            if r.returncode: note = 'diff_exit_%d' % r.returncode
        if note is not None:
            import time as _t
            lp = os.path.join(proj, 'logs', 'alg_diff.jsonl'); os.makedirs(os.path.dirname(lp), exist_ok=True)
            with open(lp, 'a', encoding='utf-8', newline='\n') as f:
                f.write(json.dumps({'at': _t.strftime('%Y-%m-%dT%H:%M:%SZ', _t.gmtime()), 'module': module, 'same': None, 'note': note,
                                    'py_exit': code}, ensure_ascii=False) + '\n')
    except Exception: pass
    return code
