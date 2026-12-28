"""台語句子提示（實驗功能，2026-12-07 作者核准「都照建議」；依據 內部開發報告 §1.3、§1.4、§8）。
開關＝App 設定檔 settings.json 的 exp_tw_hint（系統設定 → 實驗功能「台語句子提示（實驗）」，預設關；環境變數 EDITDESK_TW_HINT＝1／0 蓋過）。
關著時：逐字稿、字幕、畫面都不走這支（talk_transcribe_mix／caption_build 只在 common.exp_tw_hint() 為真才 import）。
  B1 第二意見：逐字稿照舊用 Qwen3-ASR 跑完、釋放模型後，再用 Breeze-ASR-26（MLX 版，第一次用才下載，走 model_dl）聽同一份音訊；
     逐句比相似度 < TH（0.6）＝很可能是台語 → 標「台語・待確認」，Breeze 的華語字存成建議。一次只載一個模型。
  B2 只提示、不自動換字：使用者在「台語句子提示」檢視（沿用外包校對的逐條比對畫面＋caption_proof.apply 寫回）一條一條採用或自己改。
  B3 字幕出華語（建議字就是 Breeze 的華語）。B4 Mac 先上：Windows 的 Breeze-ASR-26 是 faster-whisper 版（BACKENDS 留好位置），這版 available() 回 False。
  詞表：BUILTIN（台語詞常見的音近字 → 台灣慣用寫法）＋專案用語對照 captions.term_map；跨 token 比對（Qwen 一個字一個 token）。
命令列（App 呼叫，最後一行印 JSON）：
  python -I core/tw_hint.py --project <專案> --review          產生檢視資料（captions/proof/tw/review.json，格式同 caption_proof analyze）
  python -I core/tw_hint.py --project <專案> --remember <請求.json>   請求＝{pairs:[[舊字, 新字], …]} → 寫進專案 logic.json 的 captions.term_map＋captions.term_cross
  python -I core/tw_hint.py --project <專案> --status          {on, available, n（待確認句數）}"""
import difflib, json, os, platform, re, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common

REPO = 'doggy8088/Breeze-ASR-26-MLX'
MODEL_ID = 'breeze-asr-26-mlx'
BACKENDS = {'mlx': REPO}                  # Windows（晚一版／預覽）：faster-whisper 版 Breeze-ASR-26（int8 約 1.5 GB），接上後在這裡加 'ct2': '<repo>'，available() 放行
TH = 0.6                                  # 相似度門檻（評估 §5：0.6＝純台語 80 句抓 56、純華語 80 句誤抓 1；0.7＝67／4）
MIN_CHARS = 4                             # 正規化後少於 4 字的句子（嗯、對啊、好）不比：太短，相似度沒意義
JOIN_GAP_S = 0.6                          # 同一位講者、前一段以逗號／頓號收尾、間隔 < 0.6 秒＝同一句（Qwen 在逗號就斷段）
UNIT_MAX_S = 15.0                         # 一句最長 15 秒（Whisper 類模型一次聽 30 秒，留餘裕）
PAD_S = 0.15                              # 切音訊前後各多留一點，字頭字尾才不會被切掉
FILE = 'tw_hint.json'
SHA = 'ffff'                              # 檢視的「檔案指紋」固定值：審到一半的勾選存 captions/proof/tw/state_ffff.json（caption_proof.save_state 只收十六進位）
SR = 16000
BUILTIN = {                               # 內建小詞表 v1（評估 §1.3-3：沒用真實素材驗過，先放把握高、華語裡不會是別的意思的）。鍵＝模型常寫的音近字（已轉繁體），值＝台灣慣用寫法
    '拍謝': '歹勢', '帶誌': '代誌', '凍算': '凍蒜', '古椎': '古錐', '阿罵': '阿嬤', '腰壽': '夭壽', '了落去': '撩落去', '母湯': '毋通',
}


def enabled():
    """開關：環境變數 EDITDESK_TW_HINT（1／0）有設就照它，否則看 App 設定檔 exp_tw_hint（只有 True 才算開）。desktop/expflags.js twHint 同一套。"""
    return common.exp_tw_hint()


def available():
    """回 (能不能跑, 原因)。這版只接 Mac 的 MLX 版。"""
    if sys.platform != 'darwin' or platform.machine() != 'arm64':
        return False, 'Windows 版的台語句子提示晚一版提供（這版只有 Apple 晶片的 Mac）'
    try:
        import mlx_whisper  # noqa: F401
    except Exception as e:
        return False, '缺 mlx-whisper 套件（%s）' % str(e)[:80]
    return True, ''


# ---------- 相似度 ----------
_PUN = re.compile(r'[\W_]+', re.U)


def norm(s):
    """比對用：轉繁體（台灣用語）、去標點空白、英文小寫。只為了比，不改任何存檔。"""
    import zh_tw
    return _PUN.sub('', zh_tw.conv_compare(str(s or ''))).lower()


def similarity(a, b):
    """兩份辨識結果的相似度 0～1（difflib ratio＝2×相同字數÷兩邊總字數）。兩邊都空＝1。"""
    a, b = norm(a), norm(b)
    if not a and not b: return 1.0
    if not a or not b: return 0.0
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


def judge(q, b, th=TH, min_chars=MIN_CHARS):
    """一句要不要標「台語・待確認」：回 (flag, sim)。主引擎太短（< min_chars）不比（sim=None）；第二意見空白＝不標（Breeze 漏聽不是台語的證據）。"""
    nq, nb = norm(q), norm(b)
    if len(nq) < min_chars: return False, None
    sim = similarity(q, b)
    if not nb: return False, sim
    return sim < th, sim


# ---------- 切句 ----------
def units(by_who, gap=JOIN_GAP_S, max_s=UNIT_MAX_S):
    """{講者: [逐字稿段 {s,e,t,w}]} → 比對單位 [{who, s, e, q, ws:[詞起點毫秒…]}]（時間序）。
    同一位講者相鄰的段：前一段以逗號／頓號（或沒有標點）收尾、間隔 < gap、合起來不超過 max_s＝併成一句。"""
    out = []
    for who, segs in by_who.items():
        cur = None
        for g in sorted((g for g in segs if g.get('w')), key=lambda g: g['s']):
            t = str(g.get('t') or ''.join(w[2] for w in g['w'])).strip()
            ws = [int(round(float(w[0]) * 1000)) for w in g['w']]
            s, e = float(g['w'][0][0]), float(g['w'][-1][1])
            if cur and s - cur['e'] < gap and e - cur['s'] <= max_s and (not cur['q'] or cur['q'][-1] in '，,、' or not _PUN.match(cur['q'][-1])):
                cur['e'] = max(cur['e'], e); cur['q'] += t; cur['ws'] += ws
            else:
                cur = {'who': who, 's': s, 'e': e, 'q': t, 'ws': ws}; out.append(cur)
    out.sort(key=lambda u: (u['s'], u['who']))
    return out


def ukey(u): return '%s|%d|%s' % (u['who'], u['ws'][0] if u['ws'] else int(u['s'] * 1000), norm(u['q']))


# ---------- 第二意見 ----------
WIN_S = 28.0                              # 打包：幾句短音訊（中間隔 SPACER_S 秒靜音）塞進同一個 30 秒視窗一次辨識（Whisper 類每次都算滿 30 秒，一句一次很浪費）
SPACER_S = 1.0
AMBIG_S = 0.3                             # 一段辨識結果跨到兩句、各重疊超過 0.3 秒＝分不清楚 → 那幾句改成一句一句重聽


def _decode(m, x, words=False):
    """一段音訊 → [(起, 迄, 字)]（相對這段，秒）。真模型（asr.Mlx）直接叫 mlx-whisper：溫度 0、只有壓縮比太高（重複字）才用 0.4 重試一次；
    低信心不重試、不判靜音（台語句本來就低信心，預設會連試 6 個溫度、或整段當靜音丟掉）；token 上限每秒 8 個（擋重複迴圈）。
    words＝回每個字詞的時間（打包視窗用：Whisper 的段落常跨過句間靜音，只看段落時間幾乎每句都分不清、全部重聽）。"""
    if hasattr(m, 'mw'):
        r = m.mw.transcribe(x, path_or_hf_repo=m.repo, language='zh', temperature=(0.0, 0.4), compression_ratio_threshold=2.4, logprob_threshold=None, no_speech_threshold=None,
                            condition_on_previous_text=False, word_timestamps=words, verbose=None, sample_len=min(224, int(len(x) / SR * 8) + 24))
        G = [g for g in r.get('segments', []) if g['text'].strip() and g.get('compression_ratio', 0.0) <= 2.4]
        if words: return [(float(w['start']), float(w['end']), w['word']) for g in G for w in (g.get('words') or [{'start': g['start'], 'end': g['end'], 'word': g['text']}]) if str(w['word']).strip()]
        return [(float(g['start']), float(g['end']), g['text']) for g in G]
    segs, _ = m.transcribe(x, language='zh', condition_on_previous_text=False, word_timestamps=words, initial_prompt=None)
    if words: return [(float(w.start), float(w.end), w.word) for g in segs for w in (getattr(g, 'words', None) or []) if str(w.word).strip()] or [(float(g.start), float(g.end), g.text) for g in segs]
    return [(float(getattr(g, 'start', 0.0)), float(getattr(g, 'end', 0.0)), g.text) for g in segs]


def _clip(audio, u, a_off):
    return audio[max(0, int((u['s'] - PAD_S - a_off) * SR)): min(len(audio), int((u['e'] + PAD_S - a_off) * SR))]


def windows(us, win=WIN_S, spacer=SPACER_S):
    """依序把句子裝進 ≤ win 秒的視窗（句間 spacer 秒靜音）：[[單位…]]。單句就超過 win 的自己一個視窗。"""
    out, cur, ln = [], None, 0.0
    for u in us:
        d = u['e'] - u['s'] + 2 * PAD_S
        if cur is not None and ln + spacer + d <= win: cur.append(u); ln += spacer + d
        else: cur = [u]; ln = d; out.append(cur)
    return out


def assign(segs, spans, ambig=AMBIG_S):
    """打包視窗的辨識結果分回各句：segs＝[(起, 迄, 字)]、spans＝各句在視窗裡的 [起, 迄]。回 (每句的字 [str], 要重聽的句子索引 set)。
    一段跨兩句以上（各重疊 > ambig 秒）＝分不清 → 那些句子重聽；視窗有字但某句一個字都沒分到＝也重聽（可能被併到別句）。"""
    txt = [''] * len(spans); redo = set()
    for s, e, t in segs:
        ov = [max(0.0, min(e, q) - max(s, p)) for p, q in spans]
        big = [i for i, o in enumerate(ov) if o > ambig]
        if len(big) > 1: redo.update(big); continue
        if max(ov) > 0: i = max(range(len(spans)), key=lambda k: ov[k])
        else:
            mid = (s + e) / 2; i = min(range(len(spans)), key=lambda k: min(abs(mid - spans[k][0]), abs(mid - spans[k][1])))
        txt[i] += t.strip()
    if len(spans) > 1 and any(t.strip() for t in txt): redo.update(i for i, t in enumerate(txt) if not t.strip())
    return txt, redo


def second_opinion(proj, audio, a_off, us, printer=print, th=TH, model=None, pack=True):
    """audio＝16k 單聲道 float32（錄音機秒 a_off 起；可以是 list）；us＝units()。用 Breeze-ASR-26 再聽一次每一句 → [{…單位, b, sim, flag}]。
    pack＝幾句打包成一個 30 秒視窗辨識（分不清的句子再一句一句聽）。進度行「台語提示 k／N 句」（main.js flowProg 認得，任務列百分比與剩餘時間接著算）。
    可續跑：聽過的句子記在 talk/tw_hint.partial.json（每個視窗存一次），跑完刪掉。"""
    try: import numpy as np
    except ImportError: np = None                                  # 單元測試（系統 Python 沒有 numpy）：只走 pack=False＋假模型
    arr = (lambda x: np.asarray(x, dtype=np.float32)) if np else (lambda x: x)
    T = os.path.join(proj, 'talk'); part = os.path.join(T, 'tw_hint.partial.json')
    try: done = common.load_json(part) if os.path.exists(part) else {}
    except Exception: done = {}
    todo = [u for u in us if len(norm(u['q'])) >= MIN_CHARS]
    left = [u for u in todo if ukey(u) not in done]
    m = model
    if m is None and left:
        import asr, model_dl
        d = model_dl.ensure_dir_for_repo(REPO, printer=printer) or REPO
        m = asr.Mlx(d)
    own = model is None
    t0 = time.time(); n = len(todo); k = n - len(left); stat = {'win': 0, 'redo': 0}
    printer('台語句子提示：用 Breeze-ASR-26 再聽 %d 句（一次只放一個模型）' % n)
    printer('台語提示 %d／%d 句' % (k, n))
    try:
        for W in (windows(left) if pack else [[u] for u in left]):
            if len(W) == 1: res, redo = [''.join(t for _s, _e, t in _decode(m, arr(_clip(audio, W[0], a_off)))).strip()], set()
            else:
                parts, spans, pos = [], [], 0.0
                for u in W:
                    x = arr(_clip(audio, u, a_off))
                    if parts: parts.append(np.zeros(int(SPACER_S * SR), np.float32)); pos += SPACER_S
                    spans.append([pos, pos + len(x) / SR]); parts.append(x); pos += len(x) / SR
                res, redo = assign(_decode(m, np.concatenate(parts), words=True), spans)
                stat['win'] += 1
            for i, u in enumerate(W):
                if i in redo:
                    res[i] = ''.join(t for _s, _e, t in _decode(m, arr(_clip(audio, u, a_off)))).strip(); stat['redo'] += 1
                done[ukey(u)] = res[i]
            k += len(W)
            common.save_json(part, done, ensure_ascii=False)
            printer('台語提示 %d／%d 句' % (k, n))
    finally:
        if own and m is not None and hasattr(m, 'close'): m.close()
    import zh_tw
    out = []
    for u in us:
        b = done.get(ukey(u))
        if b is None: continue
        flag, sim = judge(u['q'], b, th)
        out.append(dict(u, b=zh_tw.conv(b), sim=None if sim is None else round(sim, 3), flag=bool(flag)))
    try: os.remove(part)
    except OSError: pass
    printer('台語句子提示：%d 句裡標了 %d 句「台語・待確認」（%.0f 秒；打包 %d 個視窗、重聽 %d 句）' % (len(out), sum(1 for x in out if x['flag']), time.time() - t0, stat['win'], stat['redo']))
    return out


def write(proj, items, secs=0.0, th=TH):
    """標記寫入 talk/tw_hint.json（全部比過的句子都留，給調門檻用；flag＝標了「台語・待確認」）。"""
    p = os.path.join(proj, 'talk', FILE)
    common.save_json(p, {'v': 1, 'model': REPO, 'th': th, 'at': time.strftime('%Y-%m-%d %H:%M:%S'), 'secs': round(secs, 1),
                         'n': len(items), 'n_flag': sum(1 for x in items if x.get('flag')), 'items': items}, ensure_ascii=False)
    return p


def run_after_transcript(proj, ff, mix, a0, end, by_who, printer=print):
    """talk_transcribe_mix 在逐字稿寫完後呼叫（只有開關開、Mac、中文）。任何失敗都只印原因、不讓逐字稿這步失敗。"""
    ok, why = available()
    if not ok: printer('台語句子提示略過：%s' % why); return None
    t = time.time()
    try:
        import asr_qwen
        audio = asr_qwen.load_audio(ff, mix, a0, end)
        items = second_opinion(proj, audio, a0, units(by_who), printer)
        return write(proj, items, time.time() - t)
    except Exception as e:
        printer('台語句子提示略過（%s: %s）；逐字稿照常可用' % (type(e).__name__, str(e)[:160]))
        return None


# ---------- 詞表（跨 token） ----------
def term_map(spec, tw_on):
    """跨 token 換字的對照表：開關開＝內建詞表＋專案 captions.term_map；開關關但專案記過用語（captions.term_cross）＝只有專案的。都沒有＝{}（不走跨 token）。"""
    cap = spec.get('captions') or {}
    proj_map = cap.get('term_map') if isinstance(cap.get('term_map'), dict) else {}
    if not tw_on and not cap.get('term_cross'): return {}
    m = dict(BUILTIN) if tw_on else {}
    m.update({str(k): str(v) for k, v in proj_map.items() if k})
    return {k: v for k, v in m.items() if k and k not in v}   # 新字含舊字（A→AB）會一直套下去，不收


def _realign(old_toks, new):
    """同 caption_proof.realign 的分法：相同的字留在原本的 token、換掉的字依位置分給原本那幾個 token、插入的字跟前一個 token。"""
    old = ''.join(old_toks); owner = [i for i, w in enumerate(old_toks) for _ in w]; res = [''] * len(old_toks)
    if not owner: res[0] = new; return res
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if tag == 'equal':
            for k in range(i2 - i1): res[owner[i1 + k]] += new[j1 + k]
        elif tag == 'replace':
            n_old = i2 - i1
            for k in range(j2 - j1): res[owner[i1 + min(n_old - 1, k * n_old // (j2 - j1))]] += new[j1 + k]
        elif tag == 'insert':
            res[owner[i1 - 1] if i1 > 0 else owner[0]] += new[j1:j2]
    return res


def cross_apply(toks, mapping):
    """toks＝一位講者依序的顯示字 [str]；把 mapping 的鍵（可跨 token，長的優先）換掉，換掉的字分回原本那幾個 token。回新的 [str]（長度不變，可能有空字串＝那個字被吃掉）。"""
    if not mapping or not toks: return list(toks)
    S = ''.join(toks)
    pat = re.compile('|'.join(re.escape(k) for k in sorted(mapping, key=len, reverse=True)))
    owner = [i for i, t in enumerate(toks) for _ in t]; start = [0]
    for t in toks: start.append(start[-1] + len(t))
    groups = []
    for m in pat.finditer(S):
        i0, i1 = owner[m.start()], owner[m.end() - 1]
        if groups and i0 <= groups[-1][1]: groups[-1][1] = max(groups[-1][1], i1); groups[-1][2].append(m)
        else: groups.append([i0, i1, [m]])
    out = list(toks)
    for i0, i1, ms_ in groups:
        ta, tb = start[i0], start[i1 + 1]; local, p = '', ta
        for m in ms_: local += S[p:m.start()] + mapping[m.group(0)]; p = m.end()
        local += S[p:tb]
        out[i0:i1 + 1] = _realign(toks[i0:i1 + 1], local)
    return out


# ---------- 檢視（沿用外包校對畫面） ----------
def review(proj):
    """把 tw_hint.json 標記的句子對到目前的字幕詞（講者＋詞起點毫秒），產生 caption_proof analyze 同格式的 review.json（批次 tw）。
    目前的字已經等於建議（套過了）＝不列；使用者按過「保留」的照舊列（勾選狀態存在 state_ffff.json）。"""
    import caption_proof as P
    p = os.path.join(proj, 'talk', FILE)
    if not os.path.exists(p): return {'ok': False, 'error': 'notw', 'msg': '這個專案還沒有台語句子提示（開實驗功能後重跑逐字稿）'}
    try: cur, vis = P.load_cur(proj)
    except P.ProofError as e: return P.err(e.code)
    C = P.Cur(cur, vis); data = common.load_json(p); items = []
    order = {}
    for n, c in enumerate(common.load_json(os.path.join(proj, 'captions', 'captions_cues.json')), 1):
        for w in c.get('wk') or []: order.setdefault(((c.get('who') or [''])[0], P.ms(w[0])), n)
    for x in data.get('items') or []:
        if not x.get('flag'): continue
        locs = [C.find(x['who'], m) for m in x['ws']]; locs = [l for l in locs if l]
        k = 'tw%d' % (x['ws'][0] if x['ws'] else int(x['s'] * 1000))
        E = P.norm(x.get('b') or '')
        if not locs or not E:
            continue
        locs = sorted(set(locs), key=lambda z: z[1])
        Ctext = ''.join(C.at[l] for l in locs)
        if Ctext == E: continue
        st = C.stream.get(x['who']) or {'S': '', 'own': [], 'keys': []}
        try: i0 = st['keys'].index(locs[0]); i1 = st['keys'].index(locs[-1])
        except ValueError: i0 = i1 = -1
        pre = ''.join(C.at[q] for q in st['keys'][max(0, i0 - 8):i0])[-P.CTX:] if i0 >= 0 else ''
        post = ''.join(C.at[q] for q in st['keys'][i1 + 1:i1 + 9])[:P.CTX] if i1 >= 0 else ''
        items.append({'k': k, 'who': x['who'], 'i': order.get(locs[0], 0), 'r': locs[0][1] / 1000.0, 'kind': 'tw', 'flags': [], 'old': Ctext, 'new': E,
                      'O': Ctext, 'C': Ctext, 'E': E, 'p': [0, len(Ctext)], 'ctx': [pre, post], 'toks': [list(l) for l in locs], 'fb': False, 'st': 'ok', 'chk': False,
                      'cut': not all(l in vis for l in locs), 'sim': x.get('sim'), 'q': x.get('q', ''), 'b': x.get('b', '')})
    items.sort(key=lambda it: it['r'])
    S = {'n': len(items), 'st': {'ok': len(items)}, 'review': len(items), 'cut': sum(1 for it in items if it['cut']), 'tc': 0, 'enc': False, 'encoding': '', 'outside': 0, 'checked': 0}
    out = {'ok': True, 'tw': True, 'batch': 'tw', 'at': data.get('at', ''), 'mode': 'cut', 'sim': 1.0, 'file': '', 'sha': SHA, 'sum': S, 'items': items, 'batches': []}
    common.save_json(P.pdir(proj, 'tw', 'review.json'), out, ensure_ascii=False)
    try: out['state'] = common.load_json(P.pdir(proj, 'tw', 'state_%s.json' % SHA)).get('state') or {}
    except Exception: out['state'] = {}
    return out


def count(proj):
    """標了「台語・待確認」的句數（選單上顯示；便宜：只讀 tw_hint.json，不重產字幕）。"""
    try: return int(common.load_json(os.path.join(proj, 'talk', FILE)).get('n_flag') or 0)
    except Exception: return 0


# ---------- 記住用語 ----------
def remember(proj, pairs):
    """[[舊字, 新字], …] → 專案 logic.json params 的 captions.term_map（併入，同鍵以新的為準）＋captions.term_cross＝True（跨 token 套用；關掉實驗功能也照樣換）。"""
    good = [(str(a).strip(), str(b).strip()) for a, b in (pairs or []) if str(a).strip() and str(b).strip() and str(a).strip() != str(b).strip() and len(str(a).strip()) <= 12]
    if not good: return {'ok': False, 'error': 'nopair', 'msg': '沒有可以記住的用語'}
    p = os.path.join(proj, 'logic.json'); L = common.load_logic(proj); prm = L.setdefault('params', {})
    m = dict(prm.get('captions.term_map') or (common.load_spec(proj).get('captions') or {}).get('term_map') or {})
    for a, b in good: m[a] = b
    prm['captions.term_map'] = m; prm['captions.term_cross'] = True
    common.save_json(p, L, ensure_ascii=False, indent=1)
    return {'ok': True, 'n': len(good), 'map': m}


def _main():
    proj, args = common.parse_project(); sys.stdout.reconfigure(encoding='utf-8')
    if '--review' in args: r = review(proj)
    elif '--remember' in args: r = remember(proj, common.load_json(args[args.index('--remember') + 1]).get('pairs'))
    elif '--status' in args: r = {'ok': True, 'on': enabled(), 'available': available()[0], 'n': count(proj) if enabled() else 0}
    else: r = {'ok': False, 'error': 'usage'}
    print(json.dumps(r, ensure_ascii=False))


if __name__ == '__main__':
    _main()
