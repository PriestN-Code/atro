"""Qwen3-ASR 逐字稿引擎＋Qwen3-ForcedAligner 對字時間（Mac Apple 晶片，mlx-audio）。2026-11-06 作者：「換成 Qwen 但其他兩個都保留 作為後台選項」。
實測（小安預錄_2，16 分鐘，scratchpad asrbench）：Qwen3-ASR-1.7B 錯字率 10.5%（Whisper large-v3 18.6%、Breeze-ASR-25 21.4%）；
對齊器字邊界誤差中位 58／39ms（Whisper 自己的字時間 145／110ms），16 分鐘約 10 秒。
  - Qwen3-ASR 只出文字（簡體、帶標點），沒有字時間 → 一定要接對齊器。
  - 對齊器一次最多 5 分鐘：先在低能量處把音訊切成 ≤180 秒的段（mlx-audio split_audio_into_chunks），ASR 與對齊共用同一份切點。
  - 對齊器的 token：中文一字一個、英文／數字一詞一個、標點丟掉 → 用同一套規則切，自己對回原文與斷句標點。
  - 對齊器 80ms 一格，約 6～9% 的字長度是 0 → fix_zero_len 補成看得到的長度（不跨到下一個字）。
  - 一次只載一個模型，用完就釋放（16GB Mac）；mlx 快取上限 2GB（不設的話 Whisper 系統用量會衝到 12GB 以上）。
Windows 沒有 MLX：available() 回 False，呼叫端退回 Whisper（Windows 要用 Qwen 得另外裝 qwen-asr 套件＋CUDA）。"""
import gc, os, platform, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # model_dl（C4-7）

os.environ.setdefault('HF_HUB_DISABLE_XET', '1')                  # HF 的 xet 下載在這台會卡住（實測），走一般 HTTP
os.environ.setdefault('HF_HUB_DISABLE_PROGRESS_BARS', '1')        # 進度條會把步驟紀錄塞滿 \r，改成自己每 15 秒印一行

ASR_REPO = 'mlx-community/Qwen3-ASR-1.7B-bf16'
ALIGN_REPO = 'mlx-community/Qwen3-ForcedAligner-0.6B-bf16'
FAST_REPO = 'mlx-community/Qwen3-ASR-0.6B-bf16'                # asrfast：實驗功能「快速辨識」（exp_asr_fast，預設關）用的小顆模型
FAST_CHUNK_S, FAST_BATCH = 60.0, 8                                # 快速：60 秒一段、8 段一起送（asrpick 報告 §3：快 2.5～5.3 倍；切 30 秒會切斷句子、漏字變多）
SIZES = {ASR_REPO: '約 4.1 GB', ALIGN_REPO: '約 1.8 GB', FAST_REPO: '約 1.6 GB'}
NAMES = {ASR_REPO: 'Qwen3-ASR 語音辨識模型', ALIGN_REPO: 'Qwen3 對齊器（字的時間）', FAST_REPO: 'Qwen3-ASR 快速辨識模型（0.6B）'}
LANG = {'zh': 'Chinese', 'en': 'English', 'ja': 'Japanese', 'ko': 'Korean'}
SR = 16000
CHUNK_S = 180.0                                                   # 對齊器上限 5 分鐘，留餘裕
SENT = set('，。？！?!,.;；：:、…')                                 # 這些標點後面斷句（Qwen 靠標點斷句）
SENT_EN = set('.?!;:…')                                           # 英文只在句尾標點斷（逗號太密，交給字幕斷行）
CACHE_LIMIT = 2 << 30


def available():
    """回 (可用, 原因)。只看環境（Apple 晶片＋mlx-audio），不看模型下載了沒（沒下載會自動下載）。"""
    if sys.platform != 'darwin' or platform.machine() != 'arm64':
        return False, '這台不是 Apple 晶片的 Mac（Qwen3-ASR 目前只接 Mac 的 MLX 版）'
    try:
        import mlx.core  # noqa: F401
        import mlx_audio.stt  # noqa: F401
    except Exception as e:
        return False, '缺 mlx-audio 套件（%s）' % str(e)[:80]
    return True, ''


def fast_available():
    """asrfast：快速辨識能不能用。Windows（沒有 MLX）晚一版；其他原因同 available()。"""
    if sys.platform != 'darwin': return False, 'Windows 版的快速辨識晚一版提供（這版只有 Apple 晶片的 Mac）'
    return available()


def cached(repo):
    """模型已在本機就回資料夾，否則 None。先看 model_dl 清單（App 模型資料夾、Hugging Face 快取，大小對就算），清單沒有這個 repo 才用舊的 snapshot_download(local_files_only)。"""
    try:
        import model_dl
        mid = model_dl.model_id_for_repo(repo)
        if mid: return model_dl.single_dir(mid, verify=False)
    except Exception: pass
    try:
        from huggingface_hub import snapshot_download
        p = snapshot_download(repo, local_files_only=True)
        return p if any(f.endswith('.safetensors') for f in os.listdir(p)) else None
    except Exception:
        return None


def ensure(repo):
    """第一次用：取得模型資料夾（回路徑，mlx 直接載這個資料夾）。C4-7：改走 core/model_dl.py——固定 revision、續傳、sha256、真進度（每 2 秒一行百分比／速度／剩餘；專案設定執行中會顯示最後兩行）；
    本機已有的（Hugging Face 快取）雜湊對就直接用、不重抓。清單沒有這個 repo 才退回舊的 snapshot_download（每 15 秒一行）。"""
    try:
        import model_dl
        d = model_dl.ensure_dir_for_repo(repo, printer=lambda m: print(m, flush=True))
        if d: return d
    except RuntimeError: raise
    except Exception as e: print('（模型清單讀不到：%s，改用 Hugging Face 預設下載）' % e, flush=True)
    d = cached(repo)
    if d: return d
    print('第一次使用，正在下載%s（%s，只需下載一次）…' % (NAMES.get(repo, repo), SIZES.get(repo, '數 GB')), flush=True)
    done, t0 = threading.Event(), time.time()

    def beat():
        while not done.wait(15):
            s = int(time.time() - t0); print('　正在下載%s… 已經 %d 分 %02d 秒' % (NAMES.get(repo, repo), s // 60, s % 60), flush=True)
    threading.Thread(target=beat, daemon=True).start()
    try:
        from huggingface_hub import snapshot_download
        p = snapshot_download(repo)
    finally:
        done.set()
    print('下載完成：%s' % NAMES.get(repo, repo), flush=True)
    return p


def _mx():
    import mlx.core as mx
    try: mx.set_cache_limit(CACHE_LIMIT)
    except Exception: pass
    return mx


def release(*objs):
    """釋放模型與 mlx 快取（換下一個模型前呼叫）。"""
    for o in objs: del o
    gc.collect()
    try:
        mx = _mx(); mx.clear_cache()
    except Exception: pass


def load_audio(ff, path, a=0.0, b=None, gain_db=0.0):
    """ffmpeg → 16kHz 單聲道 float32 numpy（不寫暫存檔）。"""
    import subprocess
    import numpy as np
    cmd = [ff, '-nostdin', '-v', 'error', '-ss', '%.3f' % a] + (['-t', '%.3f' % (b - a)] if b else []) + ['-i', path, '-vn', '-ac', '1', '-ar', str(SR)]
    if gain_db: cmd += ['-af', 'volume=%ddB' % gain_db]
    out = subprocess.run(cmd + ['-f', 'f32le', '-'], capture_output=True, check=True).stdout
    return np.frombuffer(out, np.float32).copy()


def split_chunks(audio, chunk_s=CHUNK_S):
    """在低能量處切成 ≤chunk_s（預設 180）秒的段：回 [(起點秒, 長度秒)]（相對這段音訊）。快速辨識傳 FAST_CHUNK_S。"""
    from mlx_audio.stt.models.qwen3_asr.qwen3_asr import split_audio_into_chunks
    return [(float(off), len(ch) / SR) for ch, off in split_audio_into_chunks(audio, SR, chunk_duration=chunk_s)]


# ---------------- 斷 token（跟對齊器同一套規則）----------------
_P = None


def _proc():
    global _P
    if _P is None:
        from mlx_audio.stt.models.qwen3_asr.qwen3_forced_aligner import ForceAlignProcessor
        _P = ForceAlignProcessor()
    return _P


def _kana(ch): return '\u3040' <= ch <= '\u30ff' or '\uff66' <= ch <= '\uff9f'


def tokens(text, language='zh'):
    """文字 → [[token, 前面有沒有斷句標點]]：中文一字一個、英文／數字連續的算一個（含 '），其他字元丟掉。
    日文：假名也一字一個（對齊器的日文斷詞要另裝 nagisa → 改用同一套逐字對齊）。
    英文（asrlang）：照空白分詞，每個詞回 [對齊用的字, 斷句, 原詞（含標點、3.5、well-known）]。"""
    P = _proc(); res, cur, brk, cbrk = [], [], False, False
    if language == 'en':
        for w in text.split():
            t = P.clean_token(w)
            if not t:
                if res: res[-1][2] += ' ' + w
                continue
            res.append([t, brk, w]); brk = w.rstrip('"\'\u201d\u2019)')[-1:] in SENT_EN
        return res

    def flush():
        nonlocal cur
        if cur:
            t = P.clean_token(''.join(cur))
            if t: res.append([t, cbrk])
            cur = []
    for ch in text:
        if P.is_cjk_char(ch) or (language == 'ja' and _kana(ch) and P.is_kept_char(ch)):
            flush(); res.append([ch, brk]); brk = False
        elif P.is_kept_char(ch):
            if not cur: cbrk = brk; brk = False
            cur.append(ch)
        else:
            flush()
            if ch in SENT: brk = True
    flush()
    return res


# ---------------- 模型 ----------------
class Qwen:
    """Qwen3-ASR：transcribe(audio) → 文字（簡體、帶標點）。"""
    def __init__(self, repo=ASR_REPO):                             # asrfast：快速辨識傳 FAST_REPO；預設照舊
        _mx(); path = ensure(repo)
        from mlx_audio.stt import load
        self.m = load(path)

    def transcribe(self, audio, language='zh', **kw):   # language=None＝模型自己偵測（asrlang）；kw：max_tokens／repetition_penalty（subui1：防重複迴圈；不給＝照舊）
        r = self.m.generate(audio, language=LANG.get(language, language), **kw)
        return (r.text or '').strip()

    def transcribe_batch(self, audios, language='zh', caps=None):
        """asrfast：好幾段一起辨識（mlx-audio 的 _generate_chunks_batched：整批一起往下寫，讀一次權重給整批用）。回 [(文字, 寫了幾個 token)]，順序同 audios。
        整批共用一個字數預算＝各段上限（caps）加總；某段 token 數 ≥ 自己的上限＝可能陷入重複或被整批預算截斷，呼叫端要單獨重跑那段。
        套件沒有這個方法（版本不同）就丟 AttributeError，呼叫端退回一段一段跑。"""
        from mlx_audio.lm.sample_utils import make_sampler
        caps = list(caps or [8192] * len(audios))
        texts, gen, _pt, _done = self.m._generate_chunks_batched(
            [(a, 0.0) for a in audios], max_tokens=int(sum(caps)), sampler=make_sampler(0.0, 1.0, 0.0, min_tokens_to_keep=1, top_k=0),
            logits_processors=None, language=LANG.get(language, language), system_prompt=None, batch_size=len(audios), verbose=False)
        out = []
        for t, n in zip(texts, gen):
            if language is None: _l, t = self.m.extract_language(t)
            out.append(((t or '').strip(), int(n)))
        return out

    def close(self):
        m, self.m = self.m, None; release(m)


class Aligner:
    """Qwen3-ForcedAligner：align(audio, token 清單) → [(起, 止)]（相對這段音訊，秒），數量跟 token 一樣。"""
    def __init__(self):
        _mx(); path = ensure(ALIGN_REPO)
        from mlx_audio.stt import load
        self.m = load(path)

    def align(self, audio, toks, language='zh'):
        if not toks: return []
        if language == 'ja': language = 'zh'                          # 日文用「中文式」逐字切（tokens() 已經一字一個假名；Japanese 模式要 nagisa）
        items = list(self.m.generate(audio, text=' '.join(toks), language=LANG.get(language, language)))
        if len(items) != len(toks): raise RuntimeError('對齊器回傳 %d 個字、送進去 %d 個字，對不上' % (len(items), len(toks)))
        return [(float(it.start_time), float(it.end_time)) for it in items]

    def close(self):
        m, self.m = self.m, None; release(m)


# ---------------- 後處理 ----------------
def _join(ws):
    """把 token 接回一句：英文詞之間補空白（跟 Whisper 的 ' ok' 一樣放在後一個詞前面）。"""
    out = []
    for i, w in enumerate(ws):
        t = w[2]
        if i and t[:1].isascii() and t[:1].isalnum() and ws[i - 1][2][-1:].isascii() and ws[i - 1][2][-1:].isalnum(): t = ' ' + t
        out.append(t)
    return out


def fix_zero_len(ws, min_s=0.04):
    """對齊器約 6～9% 的字長度 0（80ms 一格）：連續幾個長度 0 的字一起處理——先用前後的空隙（每字最多 min_s），
    沒有空隙就從前一個或後一個字（比較長的那個，最多切一半）借時間，平均分給這幾個字。時間順序不變。"""
    k = 0
    while k < len(ws):
        if ws[k][1] - ws[k][0] >= 0.02: k += 1; continue
        j = k
        while j + 1 < len(ws) and ws[j + 1][1] - ws[j + 1][0] < 0.02 and ws[j + 1][0] - ws[k][0] < 0.02: j += 1
        n, a = j - k + 1, ws[k][0]
        left = ws[k - 1][1] if k else a - n * min_s
        right = ws[j + 1][0] if j + 1 < len(ws) else a + n * min_s
        lo = max(left, min(a, right - n * min_s)); hi = min(right, lo + n * min_s)
        if hi - lo < 0.02 * n:                                      # 前後沒空隙：跟鄰字借
            need = n * min_s - (hi - lo)
            pl = ws[k - 1][1] - ws[k - 1][0] if k else 0; nl = ws[j + 1][1] - ws[j + 1][0] if j + 1 < len(ws) else 0
            if nl >= pl and nl > 0.02:
                hi = round(hi + min(need, nl / 2), 3); ws[j + 1][0] = hi
            elif pl > 0.02:
                lo = round(lo - min(need, pl / 2), 3); ws[k - 1][1] = lo
        if hi - lo >= 0.01 * n:
            d = (hi - lo) / n
            for i in range(n): ws[k + i][0] = round(lo + i * d, 3); ws[k + i][1] = round(lo + (i + 1) * d, 3)
        k = j + 1
    return ws


def build_qwen_segments(text, times, offset, split_gap_s, language='zh'):
    """Qwen 文字＋對齊時間 → [{s,e,t,w}]：遇斷句標點就斷；同一句裡字跟字之間停頓 ≥ split_gap_s 也斷（Qwen 的句子比 Whisper 長）。"""
    tk = tokens(text, language); segs, cur = [], None
    for x, (a, b) in zip(tk, times):
        t, brk = x[0], x[1]
        w = [round(a + offset, 3), round(b + offset, 3), ' ' + x[2] if language == 'en' else t]
        if cur is None or brk or (split_gap_s and w[0] - cur['w'][-1][1] >= split_gap_s):
            cur = {'w': []}; segs.append(cur)
        cur['w'].append(w)
    return [finish(sg) for sg in segs]


def finish(sg):
    """補零長度、英文空白、s／e／t。"""
    ws = fix_zero_len(sg['w'])
    if not (ws and ws[0][2].startswith(' ')):                       # 英文原詞已經自帶前置空白（同 Whisper）
        for w, t in zip(ws, _join(ws)): w[2] = t
    sg['w'] = ws; sg['s'], sg['e'] = ws[0][0], ws[-1][1]; sg['t'] = ''.join(w[2] for w in ws).strip()
    return {'s': sg['s'], 'e': sg['e'], 't': sg['t'], 'w': sg['w']}


def realign(aligner, audio, segs, base, language='zh'):
    """Whisper／Breeze 的文字送對齊器重對時間（保留原本的句界，字改成一字一個時間）。
    audio＝從 base 秒開始的音訊；segs 時間是錄音機秒。切段跟 Qwen 一樣（≤180 秒、低能量處），句子依中點歸段。
    某段對不上就保留那段原本的時間，回 (新 segs, 失敗段數)。"""
    out, bad = [], 0
    chunks = split_chunks(audio)
    group = [[] for _ in chunks]
    for sg in segs:
        mid = (sg['s'] + sg['e']) / 2 - base
        k = next((i for i, (off, dur) in enumerate(chunks) if mid < off + dur), len(chunks) - 1)
        group[k].append(sg)
    for (off, dur), mine in zip(chunks, group):
        alltk, owner, surf = [], [], []
        for i, sg in enumerate(mine):
            for x in tokens(''.join(w[2] for w in sg['w']) or sg['t'], language):
                alltk.append(x[0]); owner.append(i); surf.append(' ' + x[2] if language == 'en' else x[0])
        if not alltk:
            out += mine; continue
        try:
            tm = aligner.align(audio[int(off * SR): int((off + dur) * SR)], alltk, language)
        except Exception as e:
            print('　對齊失敗，這段（%.0f～%.0f 秒）保留原本的字時間：%s' % (base + off, base + off + dur, str(e)[:100]), flush=True)
            out += mine; bad += 1; continue
        cur = {i: {'w': []} for i in range(len(mine))}
        for t, o, (a, b) in zip(surf, owner, tm):
            cur[o]['w'].append([round(a + off + base, 3), round(b + off + base, 3), t])
        out += [finish(cur[i]) for i in range(len(mine)) if cur[i]['w']]
    out.sort(key=lambda x: x['s'])
    return out, bad
