"""Reels 音樂音軌的節拍分析：BPM、拍點、每小節第一拍（downbeat）。只用 numpy／scipy（scipy 沒裝時用 numpy 等價實作；numpy 沒裝回 {ok:false, error}），解碼交給 ffmpeg（22050Hz 單聲道 float）。
python -I core/beat_detect.py --project <專案資料夾> --file <音樂檔絕對路徑> [--force]
最後一行輸出 { ok, bpm, beats:[秒], downbeats:[秒], dur, cached }（秒＝音樂原檔時間）；失敗時 { ok:false, error }。
快取：<專案>/reel/beats/<檔名雜湊>.json（雜湊＝絕對路徑；裡面記檔案大小／修改時間與演算法版本，有變才重做；--force 強制重做）。
做法：STFT（2048／512）→ 對數頻譜通量 onset envelope（去 DC、正規化）→ 自相關＋對數高斯偏好（中心 120 BPM）估週期（60～180 BPM）
→ 動態規劃追拍（Ellis 2007：onset 分數＋週期 tightness 懲罰）→ 拍點微調到附近 onset 峰值（次幀拋物線內插）
→ BPM 用拍點時間做直線回歸 → downbeat：4 拍一小節，4 種相位取拍點（低頻為主）能量總和最大的。
長檔案用串流解碼、分塊算 STFT，記憶體不隨長度暴增（M5 實測：3 分鐘約 0.6 秒、約 145 MB；16 分鐘約 1 秒、約 150 MB）。"""
import hashlib, json, os, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common
try:
    import numpy as np
except ImportError as _e:                                   # Windows 常見：流程腳本的 Python 沒裝 numpy → 最後一行仍是 JSON（屬性面板會顯示），不噴 traceback
    if __name__ != '__main__': raise
    sys.stdout.reconfigure(encoding='utf-8')
    print(json.dumps({'ok': False, 'error': '缺 numpy（%s）。請執行：%s -m pip install numpy' % (_e, sys.executable)}, ensure_ascii=False)); sys.exit(0)
try:                                                        # scipy 有就用；沒有（Windows 只裝 numpy 也能跑）用下面等價的 numpy 實作
    from scipy import fft as sfft
    from scipy.ndimage import uniform_filter1d, gaussian_filter1d
    from scipy.signal import argrelmax
    SCIPY = True
except ImportError:
    SCIPY = False
    sfft = np.fft
    def uniform_filter1d(x, size, mode='nearest'):          # 同 scipy（origin 0）：窗 [i−size//2, i+size−1−size//2]，邊界延伸端點值
        x = np.asarray(x, dtype=float); size = max(1, int(size)); lo = size // 2; hi = size - 1 - lo
        if len(x) == 0: return x
        xp = np.concatenate([np.full(lo, x[0]), x, np.full(hi, x[-1])])
        c = np.concatenate([[0.0], np.cumsum(xp)])
        return (c[size:] - c[:-size]) / size
    def gaussian_filter1d(x, sigma, truncate=4.0):           # 同 scipy：半徑 int(truncate·σ+0.5)、mode 'reflect'（＝numpy 的 symmetric）
        x = np.asarray(x, dtype=float); r = int(truncate * float(sigma) + 0.5)
        if r < 1 or len(x) == 0: return x.copy()
        k = np.exp(-0.5 * (np.arange(-r, r + 1) / float(sigma)) ** 2); k /= k.sum()
        xp = np.pad(x, r, mode='symmetric') if len(x) > 1 else np.full(2 * r + 1, x[0])
        return np.convolve(xp, k, mode='valid')
    def argrelmax(x, order=1):                               # 同 scipy（order 1、mode clip）：嚴格大於左右鄰居；端點不算
        x = np.asarray(x)
        if len(x) < 3: return (np.zeros(0, dtype=int),)
        return (np.nonzero((x[1:-1] > x[:-2]) & (x[1:-1] > x[2:]))[0] + 1,)

SR = 22050
N_FFT = 2048
HOP = 512
FPS = SR / HOP                  # onset envelope 每秒幾格（≈43.07）
BPM_MIN, BPM_MAX = 60.0, 180.0
BPM_CENTER, BPM_STD = 120.0, 1.0   # 對數高斯偏好：中心 120 BPM、標準差 1 個八度（90～140 權重最高）
TIGHTNESS = 100.0               # 動態規劃：偏離估計週期的懲罰強度（Ellis 2007）
LOW_HZ = 250.0                  # downbeat 用的低頻帶上限（大鼓／貝斯）
CHUNK_FRAMES = 1024             # 串流解碼：每塊幾格 STFT
VER = 3                         # 3：穩定拍速用直線格線擬合（2026-11-28）


def ffmpeg_bin():
    return common.load_tools().get('ffmpeg', 'ffmpeg')


# ---------- 解碼＋onset envelope ----------
def onset_envelope(path):
    """串流解碼並逐塊做 STFT，回 (全頻帶通量, 低頻帶通量, 音訊長度秒)。框置中（前面補 N_FFT/2 個 0），第 t 格對應 t*HOP/SR 秒。"""
    cmd = [ffmpeg_bin(), '-v', 'error', '-nostdin', '-i', path, '-vn', '-ac', '1', '-ar', str(SR), '-f', 'f32le', '-']
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    win = np.hanning(N_FFT + 1)[:-1].astype(np.float32)
    freqs = np.fft.rfftfreq(N_FFT, 1.0 / SR)
    # 頻率壓成約 96 個對數間距頻帶（速度快、對泛音不敏感）
    edges = np.unique(np.round(np.geomspace(2, len(freqs) - 1, 97)).astype(int))
    low_bands = int(np.searchsorted(freqs[edges[:-1]], LOW_HZ))
    buf = np.zeros(N_FFT // 2, np.float32)       # 置中補零
    need = CHUNK_FRAMES * HOP
    prev = None
    flux_all, flux_low = [], []
    n_samples = 0
    eof = False
    while not eof:
        raw = p.stdout.read(need * 4)
        if not raw:
            eof = True
            raw = b''
        x = np.frombuffer(raw[:len(raw) // 4 * 4], np.float32)
        n_samples += len(x)
        if eof: x = np.concatenate([x, np.zeros(N_FFT // 2, np.float32)])   # 尾端補零
        buf = np.concatenate([buf, x])
        nf = (len(buf) - N_FFT) // HOP + 1
        if nf <= 0:
            continue
        frames = np.lib.stride_tricks.as_strided(buf, shape=(nf, N_FFT), strides=(HOP * 4, 4))
        mag = np.abs(sfft.rfft(frames * win, axis=1))      # float32 → complex64，省記憶體
        band = np.add.reduceat(mag, edges[:-1], axis=1) / np.diff(edges)[None, :]
        lg = np.log1p(1000.0 * band)
        if prev is None:                      # 第 0 格：跟後面約 0.25 秒的底噪（各頻帶最小值）比，t=0 的起音算得到，檔頭一開始就有的底噪不算起音
            prev = lg[1:12].min(axis=0) if len(lg) > 2 else lg[0]
        lg2 = np.vstack([prev[None, :], lg])
        d = np.maximum(0.0, np.diff(lg2, axis=0))
        flux_all.append(d.mean(axis=1))
        flux_low.append(d[:, :max(1, low_bands)].mean(axis=1))
        prev = lg[-1]
        buf = buf[nf * HOP:]
    err = p.stderr.read().decode('utf-8', 'replace').strip()
    p.wait()
    if n_samples == 0:
        raise RuntimeError('ffmpeg 解不出音訊' + ('：' + err[-300:] if err else ''))
    fa = np.concatenate(flux_all) if flux_all else np.zeros(0)
    fl = np.concatenate(flux_low) if flux_low else np.zeros(0)
    return fa, fl, n_samples / SR


def normalize(env):
    """去 DC（減掉約 0.5 秒的移動平均、負值歸零）並除以標準差。"""
    if len(env) == 0: return env
    e = env - uniform_filter1d(env, size=max(3, int(FPS * 0.5)), mode='nearest')
    e = np.maximum(e, 0.0)
    s = e.std()
    return e / s if s > 1e-9 else e


# ---------- 估週期 ----------
def estimate_period(env):
    """自相關＋對數高斯偏好，回 onset 格數的週期（浮點，拋物線內插）。"""
    n = len(env)
    lag_min = int(np.floor(60.0 * FPS / BPM_MAX))
    lag_max = int(np.ceil(60.0 * FPS / BPM_MIN))
    if n < lag_max * 4: return 60.0 * FPS / BPM_CENTER
    e = gaussian_filter1d(env, 1.5)                      # 稍微抹平：非整數週期的峰不會被拆到相鄰兩個 lag 而輸給兩倍週期
    e = e - e.mean()
    m = 1 << int(np.ceil(np.log2(2 * n)))
    f = np.fft.rfft(e, m)
    ac = np.fft.irfft(f * np.conj(f), m)[:lag_max + 2]
    ac = ac / (n - np.arange(len(ac)))                  # 無偏估計
    lags = np.arange(len(ac), dtype=float)
    bpm = np.where(lags > 0, 60.0 * FPS / np.maximum(lags, 1e-9), 0)
    w = np.exp(-0.5 * (np.log2(np.maximum(bpm, 1e-9) / BPM_CENTER) / BPM_STD) ** 2)
    score = ac * w
    score[:lag_min] = -np.inf
    score[lag_max + 1:] = -np.inf
    k = int(np.argmax(score))
    if 1 <= k < len(score) - 1 and np.isfinite(score[k - 1]) and np.isfinite(score[k + 1]):
        a, b, c = score[k - 1], score[k], score[k + 1]
        den = a - 2 * b + c
        if den < 0: k = k + 0.5 * (a - c) / den
    return float(k)


# ---------- 動態規劃追拍 ----------
def track(env, period):
    """Ellis 2007：cum[t] = env[t] + max_{p∈[t-2P, t-P/2]} (cum[p] - TIGHTNESS·log²((t-p)/P))，回拍點格數（整數陣列）。"""
    n = len(env)
    local = gaussian_filter1d(env, sigma=max(1.0, period / 32.0))
    lo, hi = int(round(period / 2)), int(round(2 * period))
    offs = np.arange(lo, hi + 1)
    pen = -TIGHTNESS * np.log(offs / period) ** 2
    cum = np.zeros(n)
    back = -np.ones(n, dtype=np.int64)
    for t in range(n):
        s = t - offs
        ok = s >= 0
        cum[t] = local[t]
        if ok.any():
            cand = cum[s[ok]] + pen[ok]
            j = int(np.argmax(cand))
            if cand[j] > 0:                   # 接前一拍划算才接；不然從這裡重新起頭（靜音前奏後的第一拍不會被懲罰推早）
                cum[t] += cand[j]
                back[t] = s[ok][j]
    # 最後一拍：取最後一個週期內 cum 的局部峰值中、夠強的那個
    if n < 3: return np.array([], dtype=int)
    pk = argrelmax(cum, order=1)[0]
    if len(pk) == 0: return np.array([], dtype=int)
    med = np.median(cum[pk])
    good = pk[cum[pk] >= 0.5 * med]
    t = int(good[-1]) if len(good) else int(pk[-1])
    beats = []
    while t >= 0:
        beats.append(t)
        t = int(back[t])
    beats = np.array(beats[::-1], dtype=int)
    # 修頭尾：拍點附近 onset 太弱（< 拍點中位數的 1/4）的去掉（靜音前奏／收尾的底噪）
    sm = gaussian_filter1d(env, sigma=max(1.0, period / 16.0))
    v = np.array([sm[max(0, b - 2):b + 3].max() for b in beats])
    strong = v >= 0.3 * np.median(v)
    # 頭：第一個「自己強、下一拍也強」的拍才算開始（檔頭底噪的單一假起音後面跟著靜音拍，會被去掉；t=0 的真拍保留）
    pair = strong[:-1] & strong[1:]
    if pair.any():
        i0 = int(np.argmax(pair)); i1 = len(pair) - int(np.argmax(pair[::-1])) + 1
        beats = beats[i0:i1]
    elif strong.any():
        i0 = int(np.argmax(strong)); i1 = len(strong) - int(np.argmax(strong[::-1]))
        beats = beats[i0:i1]
    return beats


def refine(env, beats, period):
    """把每個拍點移到 ±約 40ms（且 ≤ 週期 1/8）內的 onset 峰值，並用拋物線內插到次幀；回秒。"""
    r = int(max(1, min(round(0.04 * FPS), period / 8)))
    n = len(env)
    out = []
    for b in beats:
        a, z = max(0, b - r), min(n, b + r + 1)
        k = a + int(np.argmax(env[a:z]))
        if env[k] <= 0: k = b
        frac = 0.0
        if 0 < k < n - 1:
            y0, y1, y2 = env[k - 1], env[k], env[k + 1]
            den = y0 - 2 * y1 + y2
            if den < 0: frac = float(np.clip(0.5 * (y0 - y2) / den, -0.5, 0.5))
        out.append((k + frac) * HOP / SR)
    return np.array(out)


def grid_fit(beats_t):
    """拍速穩定的歌：用一條直線格線擬合所有拍點，抵銷 onset 格（約 23ms）的粗糙誤差（參考 Editroom）。
    殘差 RMS ≥ GRID_MAX_RES（現場演奏、拍速會飄）就保留逐拍結果。"""
    if len(beats_t) < 8: return beats_t
    i = np.arange(len(beats_t))
    slope, icpt = np.polyfit(i, beats_t, 1)
    fit = icpt + slope * i
    if np.sqrt(np.mean((beats_t - fit) ** 2)) >= GRID_MAX_RES: return beats_t
    return np.maximum(fit, 0.0)


def downbeats(beats_t, low_env, full_env):
    """4 拍一小節：4 種相位中，拍點上（低頻為主＋全頻帶）能量總和最大的相位。"""
    if len(beats_t) < 4: return beats_t[:1].tolist()
    lo = normalize(low_env); fu = normalize(full_env)
    e = 2.0 * lo + fu
    idx = np.clip(np.round(beats_t * FPS).astype(int), 0, len(e) - 1)
    # 拍點附近 ±1 格取最大，避免次幀誤差
    v = np.maximum.reduce([e[np.clip(idx + d, 0, len(e) - 1)] for d in (-1, 0, 1)])
    sums = [v[ph::4].mean() for ph in range(4)]
    ph = int(np.argmax(sums))
    return beats_t[ph::4].tolist()


def analyze(path):
    fa, fl, dur = onset_envelope(path)
    env = normalize(fa)
    if len(env) < FPS * 2 or env.max() <= 0:
        return {'bpm': None, 'beats': [], 'downbeats': [], 'dur': round(dur, 3)}
    period = estimate_period(env)
    bt = track(env, period)
    if len(bt) < 2:
        return {'bpm': None, 'beats': [], 'downbeats': [], 'dur': round(dur, 3)}
    beats_t = refine(env, bt, period)
    # 抵銷系統偏差：置中的 2048 窗在起音前就開始看到能量，通量峰值比實際起音早（合成 click／大鼓三種實測校正）
    beats_t = grid_fit(beats_t + LAG_S)
    if len(beats_t) >= 4:
        slope = np.polyfit(np.arange(len(beats_t)), beats_t, 1)[0]
        bpm = 60.0 / slope
    else:
        bpm = 60.0 * FPS / period
    db = downbeats(beats_t, fl, fa)
    r3 = lambda a: [round(float(x), 3) for x in a]
    return {'bpm': round(float(bpm), 2), 'beats': r3(beats_t), 'downbeats': r3(db), 'dur': round(dur, 3)}


LAG_S = 0.028                   # 2026-11-28 格線擬合後重校（原 0.019 被檔頭第一拍拉偏）
GRID_MAX_RES = 0.03             # 格線擬合的殘差上限（秒），超過＝拍速會飄，不擬合


# ---------- 快取 ----------
def cache_file(proj, path):
    h = hashlib.sha1(os.path.abspath(path).replace('\\', '/').encode('utf-8')).hexdigest()[:16]
    return common.rpath(proj, 'beats', h + '.json')


def run(proj, path, force=False):
    path = os.path.abspath(path)
    if not os.path.isfile(path): return {'ok': False, 'error': '找不到音樂檔：' + path}
    st = os.stat(path)
    sig = {'file': path, 'size': st.st_size, 'mtime': round(st.st_mtime, 3), 'ver': VER}
    cf = cache_file(proj, path)
    if not force and os.path.isfile(cf):
        try:
            c = common.load_json(cf)
            if all(c.get(k) == v for k, v in sig.items()):
                return {'ok': True, 'bpm': c['bpm'], 'beats': c['beats'], 'downbeats': c['downbeats'], 'dur': c['dur'], 'cached': True}
        except Exception:
            pass
    t0 = time.time()
    r = analyze(path)
    os.makedirs(os.path.dirname(cf), exist_ok=True)
    tmp = cf + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(dict(sig, **r, elapsed=round(time.time() - t0, 2)), f, ensure_ascii=False)
    os.replace(tmp, cf)
    return dict(ok=True, cached=False, engine='scipy' if SCIPY else 'numpy', **r)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    PROJ, args = common.parse_project()
    if '--file' not in args: sys.exit('用法：--project <專案> --file <音樂檔絕對路徑> [--force]')
    try:
        res = run(PROJ, args[args.index('--file') + 1], '--force' in args)
    except Exception as e:
        res = {'ok': False, 'error': '%s: %s' % (type(e).__name__, e)}
    print(json.dumps(res, ensure_ascii=False))
