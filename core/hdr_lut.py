"""HDR（HLG／PQ，BT.2020）→ SDR BT.709 的 3D LUT（成片一律 SDR；2026-11-04 起，U4 2026-11-28 改成「自然」曲線）。
用法（程式內）：import hdr_lut; vf = hdr_lut.lut_filter(color_transfer, color_primaries)  → 濾鏡字串或 None（不是 HDR）。
  濾鏡＝ scale(YUV→R'G'B'，依 BT.2020 矩陣)→ format=gbrpf32le → lut3d（tetrahedral）→ scale(R'G'B'→YUV，BT.709 limited) → format=yuv420p。
  放在縮放之後（W×H 已縮好）；輸出就是 BT.709 limited 的 yuv420p，呼叫端照樣寫 709 標籤（ffmpeg 9 要 setparams）。
  短片 reel_render、訪談 export_mp4 都走這裡（Windows 也是；zscale 只剩沒有 LUT 時的退路）。
正向 LUT（U4，decisions D4「成片＝轉 SDR、偏自然」）：core/luts/hdr_{hlg,pq}_natural.cube（33³，跟著程式出貨）。
  內容＝監視器同一套算法：libplacebo（mpv gpu-next）spline 色調映射、固定峰值（不做動態峰值偵測）、perceptual 色域映射、BT.1886 目標、
  不吃 Dolby Vision／HDR10+ 動態中繼資料（iPhone HLG 帶 DV 8.4）；PQ 當 1000 nits 母帶。監視器選項見 desktop/main.js MON_TM_OPTS。
  由 tests/test_hdr_natural.py --bake 從 mpv 烘出（換 mpv／libplacebo 版本或改選項才要重烘；同一支測試做監視器 vs 輸出對拍）。
  HLG 是設計成「訊號直接當 SDR 看也自然」的曲線，這條映射中間調貼著它（50% 訊號≈SDR 46%），高光柔和收進白、膚色色相不偏。
命令列（測試／產檔）：python -I core/hdr_lut.py [--kind hlg|pq] [--inverse] [--out 檔.cube] [--size 65]
  沒帶 --inverse／--out：印出正向 LUT 的路徑（出貨的那個檔）。
  --inverse：SDR 709 → HDR（HLG／PQ，BT.2020）的反向 LUT，只拿來做合成 HDR 測試片（驗證用；用的是下面 v1 的數學模型，不是正向 LUT 的精確反函數）。
v1 數學模型（hdr_to_sdr／sdr_to_hdr；正向 LUT 檔不見時的退路，也給 --inverse 用）：
  1. 反 OETF／EOTF：HLG 反 OETF（ARIB STD-B67）→ 場景光 0~1；PQ EOTF（SMPTE ST 2084）→ 顯示光 nits（超過 PQ_PEAK 夾住）。
  2. HLG OOTF：Fd = Lw·Ys^(γ−1)·E，Lw=1000 nits、γ=1.2（HLG 75% 訊號＝參考白 203 nits）。
  3. BT.2020 → BT.709 色域（線性光矩陣）；超出 709 的顏色用 ACES 式「距離壓縮」軟性拉回。
  4. 色調映射：BT.2390 EETF（PQ 域 Hermite 膝），作用在 max(R,G,B) 上、三通道同比例縮放；目標峰值 203 nits＝SDR 100%。
  5. BT.709 OETF。（hdr §4.2：暗部壓很重、紅偏洋紅，跟監視器三套曲線各不相同 → U4 換掉）
快取：v1 產的檔在 <工作區>/runtime/luts/<種類>_v<版本>_<格數>_<參數雜湊>.cube；版本或參數改了才重產。"""
import hashlib, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common

VER = 2                                                               # 2＝U4 自然曲線（出貨的 core/luts/*.cube）；reel_render 段落簽章含它，改了舊段重做
SIZE = 65
P = {'hlg_lw': 1000.0, 'hlg_gamma': 1.2, 'ref_white': 203.0, 'pq_peak': 1000.0, 'gc_thr': 0.85, 'gc_pow': 1.2}
LUT_DIR = os.path.join(common.ZONE, 'runtime', 'luts')
SHIP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'luts')   # U4：正向 LUT（跟監視器同一套，從 mpv 烘的）

M2020_709 = [[1.6604910, -0.5876411, -0.0728499], [-0.1245505, 1.1328999, -0.0083494], [-0.0181508, -0.1005789, 1.1187297]]
M709_2020 = [[0.6274040, 0.3292820, 0.0433136], [0.0690970, 0.9195400, 0.0113612], [0.0163916, 0.0880132, 0.8955950]]
Y2020 = (0.2627, 0.6780, 0.0593)
HLG_A, HLG_B, HLG_C = 0.17883277, 0.28466892, 0.55991073
PQ_M1, PQ_M2, PQ_C1, PQ_C2, PQ_C3 = 2610 / 16384, 2523 / 4096 * 128, 3424 / 4096, 2413 / 4096 * 32, 2392 / 4096 * 32


# ---------- 轉換函式（numpy，向量化） ----------
def _np():
    import numpy as np
    return np


def hlg_inv_oetf(v):
    np = _np(); v = np.clip(v, 0, 1)
    return np.where(v <= 0.5, v * v / 3.0, (np.exp((v - HLG_C) / HLG_A) + HLG_B) / 12.0)


def hlg_oetf(e):
    np = _np(); e = np.clip(e, 0, 1)
    return np.where(e <= 1 / 12, np.sqrt(3 * e), HLG_A * np.log(np.maximum(12 * e - HLG_B, 1e-12)) + HLG_C)


def pq_eotf(v):                                                       # 0~1 → nits
    np = _np(); p = np.power(np.clip(v, 0, 1), 1 / PQ_M2)
    return 10000.0 * np.power(np.maximum(p - PQ_C1, 0) / (PQ_C2 - PQ_C3 * p), 1 / PQ_M1)


def pq_inv(L):                                                        # nits → 0~1
    np = _np(); y = np.power(np.clip(L / 10000.0, 0, 1), PQ_M1)
    return np.power((PQ_C1 + PQ_C2 * y) / (1 + PQ_C3 * y), PQ_M2)


def bt709_oetf(L):
    np = _np(); L = np.clip(L, 0, 1)
    return np.where(L < 0.018, 4.5 * L, 1.099 * np.power(L, 0.45) - 0.099)


def bt709_inv_oetf(V):
    np = _np(); V = np.clip(V, 0, 1)
    return np.where(V < 0.081, V / 4.5, np.power((V + 0.099) / 1.099, 1 / 0.45))


def mat(rgb, m):
    np = _np(); return rgb @ np.array(m).T


def hlg_ootf(E):                                                      # 場景光 → 顯示光 nits
    np = _np(); Ys = np.maximum(E @ np.array(Y2020), 0)[..., None]
    return P['hlg_lw'] * np.power(np.maximum(Ys, 1e-12), P['hlg_gamma'] - 1) * E


def hlg_inv_ootf(F):
    np = _np(); Yd = np.maximum(F @ np.array(Y2020), 0)[..., None]
    Ys = np.power(Yd / P['hlg_lw'], 1 / P['hlg_gamma'])
    return F / (P['hlg_lw'] * np.power(np.maximum(Ys, 1e-12), P['hlg_gamma'] - 1))


# ---------- 色域軟壓縮（ACES Reference Gamut Compression 的距離壓縮） ----------
def _gc_lim():
    """2020 色域邊界轉到 709 後，離中性軸最遠的距離（ACES 定義：d=(max−c)/max）。壓縮曲線讓這個距離剛好落在 1（709 邊上）。"""
    np = _np(); g = np.linspace(0, 1, 33)
    c = np.stack(np.meshgrid(g, g, g, indexing='ij'), -1).reshape(-1, 3)
    c = c[(c.max(1) == 1) & (c.max(1) > 0)]
    r = mat(c, M2020_709); a = r.max(1, keepdims=True)
    return float(((a - r) / np.abs(a)).max()) * 1.001


def _gc_curve(d, thr, lim, pw):
    np = _np()
    s = (lim - thr) / np.power(np.power((1 - thr) / (lim - thr), -pw) - 1, 1 / pw)
    x = np.maximum(d - thr, 0) / s
    return np.where(d < thr, d, thr + s * x / np.power(1 + np.power(x, pw), 1 / pw))


def gamut_compress(rgb, inverse=False):
    np = _np(); thr, pw = P['gc_thr'], P['gc_pow']; lim = _gc_lim()
    a = rgb.max(-1, keepdims=True); safe = np.where(np.abs(a) > 1e-12, np.abs(a), 1.0)
    d = np.where(np.abs(a) > 1e-12, (a - rgb) / safe, 0.0)
    if not inverse: dc = _gc_curve(d, thr, lim, pw)
    else:                                                             # 單調：查表反求
        t = np.linspace(0, lim, 20001); f = _gc_curve(t, thr, lim, pw)
        dc = np.interp(np.clip(d, 0, f[-1]), f, t)
    return a - dc * safe


# ---------- 色調映射：BT.2390 EETF ----------
def eetf(L, src_peak, tgt_peak, inverse=False):
    np = _np()
    sp = float(pq_inv(np.array(src_peak))); mx = float(pq_inv(np.array(tgt_peak))) / sp; ks = 1.5 * mx - 0.5
    def fwd(e1):
        t = (e1 - ks) / (1 - ks)
        h = (2 * t ** 3 - 3 * t ** 2 + 1) * ks + (t ** 3 - 2 * t ** 2 + t) * (1 - ks) + (-2 * t ** 3 + 3 * t ** 2) * mx
        return np.where(e1 < ks, e1, h)
    if not inverse:
        return pq_eotf(fwd(np.clip(pq_inv(L) / sp, 0, 1)) * sp)
    t = np.linspace(0, 1, 40001); f = fwd(t)
    return pq_eotf(np.interp(np.clip(pq_inv(L) / sp, 0, f[-1]), f, t) * sp)


def _src_peak():
    """色域轉換＋壓縮後 max(R,G,B) 的最大值（nits）：1000 nits 的 2020 純色轉到 709 會超過 1000。"""
    np = _np(); g = np.linspace(0, 1, 17)
    c = np.stack(np.meshgrid(g, g, g, indexing='ij'), -1).reshape(-1, 3)
    peak = max(P['hlg_lw'], P['pq_peak'])
    return float(gamut_compress(mat(c * peak, M2020_709)).max())


# ---------- 整條鏈 ----------
def hdr_to_sdr(rgb, kind):
    """rgb：HDR 訊號 R'G'B'（0~1，BT.2020）→ SDR BT.709 R'G'B'（0~1）。"""
    np = _np()
    if kind == 'hlg': F = hlg_ootf(hlg_inv_oetf(rgb))
    else: F = np.minimum(pq_eotf(rgb), P['pq_peak'])
    F = gamut_compress(mat(F, M2020_709))
    F = np.maximum(F, 0); m = F.max(-1, keepdims=True)
    mt = eetf(m, _src_peak(), P['ref_white'])
    F = F * np.where(m > 1e-9, mt / np.maximum(m, 1e-9), 1.0)
    return bt709_oetf(F / P['ref_white'])


def sdr_to_hdr(rgb, kind):
    """反向（只給驗證用）：SDR 709 R'G'B' → HDR R'G'B'（BT.2020），是 hdr_to_sdr 的反函數。"""
    np = _np()
    F = bt709_inv_oetf(rgb) * P['ref_white']
    m = F.max(-1, keepdims=True); mi = eetf(m, _src_peak(), P['ref_white'], inverse=True)
    F = F * np.where(m > 1e-9, mi / np.maximum(m, 1e-9), 1.0)
    F = np.maximum(mat(gamut_compress(F, inverse=True), M709_2020), 0)
    if kind == 'hlg': return hlg_oetf(hlg_inv_ootf(F))
    return pq_inv(np.minimum(F, P['pq_peak']))


# ---------- .cube ----------
def write_cube(path, kind, inverse=False, size=SIZE):
    np = _np(); g = np.linspace(0, 1, size)
    b, gg, r = np.meshgrid(g, g, g, indexing='ij')                    # .cube：R 變最快
    rgb = np.stack([r, gg, b], -1).reshape(-1, 3)
    out = np.clip((sdr_to_hdr if inverse else hdr_to_sdr)(rgb, kind), 0, 1)
    tmp = '%s.%d.tmp' % (path, os.getpid())                           # 同時有兩支程式在產同一個 LUT 也不會互相寫壞
    with open(tmp, 'w', encoding='ascii', newline='\n') as f:
        f.write('TITLE "%s %s v%d"\nLUT_3D_SIZE %d\nDOMAIN_MIN 0 0 0\nDOMAIN_MAX 1 1 1\n' % (kind, 'SDR709->HDR2020' if inverse else 'HDR2020->SDR709', 1, size))
        np.savetxt(f, out, fmt='%.6f')
    os.replace(tmp, path)
    return path


def ship_path(kind):
    return os.path.join(SHIP_DIR, 'hdr_%s_natural.cube' % kind)


def cube_path(kind, inverse=False, size=SIZE):
    if not inverse and os.path.isfile(ship_path(kind)): return ship_path(kind)
    h = hashlib.sha1(json.dumps([1, size, kind, inverse, P], sort_keys=True).encode()).hexdigest()[:8]   # v1 數學模型的檔名（版本固定 1：VER 只管正向 LUT）
    return os.path.join(LUT_DIR, '%s%s_v%d_%d_%s.cube' % (kind, '_inv' if inverse else '', 1, size, h))


def ensure_cube(kind, inverse=False, size=SIZE):
    p = cube_path(kind, inverse, size)
    if not (os.path.exists(p) and os.path.getsize(p) > 0):
        os.makedirs(LUT_DIR, exist_ok=True); write_cube(p, kind, inverse, size)
    return p


def kind_of(transfer):
    return {'arib-std-b67': 'hlg', 'smpte2084': 'pq'}.get(transfer or '')


def ff_path(p):
    """濾鏡參數裡的路徑：反斜線改 /、冒號跳脫（Windows 的 C:），整段加單引號；路徑裡的 ' 用 '\\\\\\'' 收尾再開（濾鏡圖＋選項兩層跳脫，實測可用）。"""
    return "'%s'" % p.replace('\\', '/').replace(':', '\\:').replace("'", "'\\\\\\''")


def lut_filter(transfer, primaries=None, matrix='bt2020', rng='tv'):
    """HDR 來源 → 回 lut3d 濾鏡鏈字串（放在縮放之後；輸出 BT.709 limited yuv420p）；不是 HLG／PQ 回 None；LUT 產不出來也回 None。
    matrix／rng＝來源 YUV 的矩陣與範圍（bt2020＝bt2020nc；pc＝full range）。primaries 目前只接受 BT.2020（或沒標）。"""
    k = kind_of(transfer)
    if not k or (primaries and primaries not in ('bt2020',)): return None
    try: p = ensure_cube(k)
    except Exception as e:
        print('HDR LUT 產生失敗：%s' % e, flush=True); return None
    return ('scale=in_color_matrix=%s:in_range=%s,format=gbrpf32le,lut3d=file=%s:interp=tetrahedral,'
            'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p' % (matrix or 'bt2020', rng or 'tv', ff_path(p)))


# ---------- 使用者 LUT（col1：Log 還原／風格 LUT；格式見 core/color_params.json lut） ----------
def grid(size):
    """.cube 順序（R 變最快）的格點 (size³, 3)。"""
    np = _np(); g = np.linspace(0, 1, size)
    b, gg, r = np.meshgrid(g, g, g, indexing='ij')
    return np.stack([r, gg, b], -1).reshape(-1, 3)


def save_cube(path, rgb, size, title='atro'):
    np = _np(); tmp = '%s.%d.tmp' % (path, os.getpid())
    with open(tmp, 'w', encoding='ascii', newline='\n') as f:
        f.write('TITLE "%s"\nLUT_3D_SIZE %d\nDOMAIN_MIN 0 0 0\nDOMAIN_MAX 1 1 1\n' % (title.replace('"', ''), size))
        np.savetxt(f, np.clip(rgb, 0, 1), fmt='%.6f')
    os.replace(tmp, path)
    return path


class LutError(Exception): pass


def read_lut(path):
    """讀 .cube（3D 或 1D）／.3dl → {'n': 格數, 't': (n,n,n,3) 陣列 [b][g][r]（3D；1D 轉成 3D）, 'lo','hi': 輸入範圍, 'kind': '3d'|'1d', 'title'}。壞檔丟 LutError（訊息給使用者看）。"""
    np = _np()
    try: raw = open(path, 'rb').read()
    except OSError as e: raise LutError('讀不到檔案：%s' % e)
    if len(raw) > 64 * 1024 * 1024: raise LutError('檔案太大（%.0f MB），不像 LUT' % (len(raw) / 1048576))
    txt = raw.decode('utf-8-sig', 'replace').replace('\r', '\n')   # utf-8-sig：記事本等存的 BOM 去掉（colorfix 🟡6；.3dl 同一段）
    ext = os.path.splitext(path)[1].lower()
    if ext == '.3dl': return _read_3dl(txt)
    n3 = n1 = 0; lo, hi = [0.0] * 3, [1.0] * 3; rows = []; title = ''; lo1 = hi1 = None
    for ln in txt.split('\n'):
        t = ln.strip()
        if not t or t.startswith('#'): continue
        k = t.split()[0].upper()
        if k == 'TITLE': title = t[5:].strip().strip('"'); continue
        try:
            if k == 'LUT_3D_SIZE': n3 = int(t.split()[1]); continue
            if k == 'LUT_1D_SIZE': n1 = int(t.split()[1]); continue
            if k in ('DOMAIN_MIN', 'DOMAIN_MAX'): v = [float(x) for x in t.split()[1:4]]; (lo if k == 'DOMAIN_MIN' else hi)[:] = v; continue
            if k in ('LUT_3D_INPUT_RANGE', 'LUT_1D_INPUT_RANGE'): a_, b_ = [float(x) for x in t.split()[1:3]]; lo[:] = [a_] * 3; hi[:] = [b_] * 3; continue
        except (ValueError, IndexError): raise LutError('檔頭這一行看不懂：%s' % t[:60])
        if k[0].isalpha(): continue                                          # 其他關鍵字（LUT_IN_VIDEO_RANGE 等）略過
        try: rows.append([float(x) for x in t.split()[:3]])
        except ValueError: raise LutError('資料這一行不是三個數字：%s' % t[:60])
    if n3 and n1: raise LutError('同時有 1D 與 3D 區段（shaper LUT）不支援')
    if not n3 and not n1: raise LutError('不是 .cube LUT（沒有 LUT_3D_SIZE／LUT_1D_SIZE）')
    if any(h <= l for l, h in zip(lo, hi)): raise LutError('輸入範圍不對（DOMAIN_MIN %s ≥ DOMAIN_MAX %s）' % (lo, hi))
    if n3:
        if not 2 <= n3 <= 129: raise LutError('3D 格數 %d 不支援（2～129）' % n3)
        if len(rows) != n3 ** 3: raise LutError('3D 格數 %d 應有 %d 列資料，實際 %d 列' % (n3, n3 ** 3, len(rows)))
        t3 = np.array(rows, dtype=np.float64).reshape(n3, n3, n3, 3)
        out = {'n': n3, 't': t3, 'kind': '3d'}
    else:
        if not 2 <= n1 <= 65536: raise LutError('1D 格數 %d 不支援（2～65536）' % n1)
        if len(rows) != n1: raise LutError('1D 格數 %d 應有 %d 列資料，實際 %d 列' % (n1, n1, len(rows)))
        c1 = np.array(rows, dtype=np.float64); m = 33; x = np.linspace(0, 1, n1); g = np.linspace(0, 1, m)
        cu = [np.interp(g, x, c1[:, i]) for i in range(3)]                  # 1D → 33³（每個通道各自查表）
        B, G, R = np.meshgrid(cu[2], cu[1], cu[0], indexing='ij')
        out = {'n': m, 't': np.stack([R, G, B], -1), 'kind': '1d'}
    a = out['t']
    if not np.isfinite(a).all(): raise LutError('資料裡有 NaN／無限大')
    out.update(lo=lo, hi=hi, title=title, oor=float(max(0.0, -a.min(), a.max() - 1.0)))
    return out


def _read_3dl(txt):
    np = _np(); ls = [l.strip() for l in txt.split('\n') if l.strip() and not l.strip().startswith('#')]
    ints = []
    for l in ls:
        try: ints.append([float(x) for x in l.split()])
        except ValueError:
            if l.split()[0].lower() in ('mesh', '3dmesh', 'gamma', 'lut8', 'lut16'): continue
            raise LutError('.3dl 這一行看不懂：%s' % l[:60])
    if not ints: raise LutError('.3dl 沒有資料')
    rows = [r for r in ints if len(r) >= 3]
    cube = lambda k: round(k ** (1 / 3)) ** 3 == k
    data = rows[1:] if (len(ints[0]) != 3 or (not cube(len(rows)) and cube(len(rows) - 1))) else rows   # 第一列＝輸入刻度（shaper），常見 17／33 個數；剛好 3 個時看列數判斷
    n = round(len(data) ** (1 / 3))
    if n < 2 or n ** 3 != len(data): raise LutError('.3dl 資料 %d 列不是格數的三次方' % len(data))
    a = np.array([r[:3] for r in data], dtype=np.float64)
    mx = float(a.max()); depth = next((d for d in (1.0, 1023.0, 4095.0, 16383.0, 65535.0) if mx <= d * 1.0001), mx)   # 輸出位元深度：取最小的標準值（10／12／14／16 位元）
    a = a / depth                                                            # .3dl：B 變最快 → 轉成 [b][g][r]
    t = a.reshape(n, n, n, 3).transpose(2, 1, 0, 3)
    return {'n': n, 't': t, 'kind': '3d', 'lo': [0.0] * 3, 'hi': [1.0] * 3, 'title': '', 'oor': float(max(0.0, -t.min(), t.max() - 1.0))}


def lut_sample(L, p):
    """三線性內插（＝監視器 GPU 貼圖 LINEAR；輸出整條合成後的 cube 再用 tetrahedral）。p：(N,3) R'G'B'，先照 DOMAIN 換算。"""
    np = _np(); n = L['n']; t = L['t']
    q = (np.asarray(p, dtype=np.float64) - np.array(L['lo'])) / (np.array(L['hi']) - np.array(L['lo']))
    q = np.clip(q, 0, 1) * (n - 1); i0 = np.minimum(np.floor(q).astype(int), n - 2); f = q - i0
    r0, g0, b0 = i0[:, 0], i0[:, 1], i0[:, 2]; fr, fg, fb = f[:, 0:1], f[:, 1:2], f[:, 2:3]
    c = lambda db, dg, dr: t[b0 + db, g0 + dg, r0 + dr]
    c00 = c(0, 0, 0) * (1 - fr) + c(0, 0, 1) * fr; c01 = c(0, 1, 0) * (1 - fr) + c(0, 1, 1) * fr
    c10 = c(1, 0, 0) * (1 - fr) + c(1, 0, 1) * fr; c11 = c(1, 1, 0) * (1 - fr) + c(1, 1, 1) * fr
    return np.clip((c00 * (1 - fg) + c01 * fg) * (1 - fb) + (c10 * (1 - fg) + c11 * fg) * fb, 0, 1)


def resample(L, n):
    """→ (n,n,n,3) [b][g][r]（DOMAIN 已換算進去＝輸入一律 0～1）。"""
    return lut_sample(L, grid(n)).reshape(n, n, n, 3)


LOG_HINTS = (('s-log3', 'S-Log3'), ('slog3', 'S-Log3'), ('s-log2', 'S-Log2'), ('slog2', 'S-Log2'), ('c-log3', 'C-Log3'), ('clog3', 'C-Log3'), ('c-log2', 'C-Log2'), ('clog2', 'C-Log2'),
             ('c-log', 'C-Log'), ('clog', 'C-Log'), ('v-log', 'V-Log'), ('vlog', 'V-Log'), ('n-log', 'N-Log'), ('nlog', 'N-Log'), ('f-log2', 'F-Log2'), ('f-log', 'F-Log'), ('flog', 'F-Log'),
             ('apple log', 'Apple Log'), ('applelog', 'Apple Log'), ('log3g10', 'RED Log3G10'), ('logc4', 'ARRI LogC4'), ('logc', 'ARRI LogC'), ('d-log', 'D-Log'), ('dlog', 'D-Log'), ('hlg', ''))


FREE_TEXT_TAGS = frozenset(('title', 'comment', 'description', 'synopsis', 'artist', 'album_artist', 'album', 'author', 'composer', 'performer', 'genre', 'copyright', 'show', 'episode_id', 'lyrics', 'keywords', 'location', 'filename'))


def lut_guess(name):
    """檔名猜分類：'log'（Log 還原，名稱含 log／709／slog…）或 'look'（風格）。"""
    n = os.path.basename(name).lower()
    return 'log' if any(k in n for k in ('log', '709', 'rec709', 'to709', 'cine')) else 'look'


def detect_log(path, ffprobe=None, scan_mb=8):
    """這支素材像不像 Log 片：Sony NRT（旁檔 <檔名>M01.XML 或檔內 NonRealTimeMeta 的 CaptureGammaEquation）→ ffprobe 標籤／handler 名 → ''。
    回 'S-Log3' 這類顯示名或 ''（不是／看不出來）。HLG／PQ 不算（已有 HDR 自然 LUT）。"""
    import re as _re
    def hit(s):
        s = (s or '').lower()
        for k, nm in LOG_HINTS:
            if k in s: return nm
        return ''
    stem = os.path.splitext(path)[0]
    for side in (stem + 'M01.XML', stem + 'M01.xml'):
        try:
            if os.path.isfile(side):
                x = open(side, 'rb').read(262144).decode('utf-8', 'replace')
                m = _re.search(r'CaptureGammaEquation"\s+value="([^"]+)"', x) or _re.search(r'name="CaptureGammaEquation"[^>]*value="([^"]+)"', x)
                if m: return hit(m.group(1))
        except Exception: pass
    try:
        sz = os.path.getsize(path); n = scan_mb * 1048576
        with open(path, 'rb') as h:
            for off in ((0, sz - n) if sz > n else (0,)):
                h.seek(max(0, off)); b = h.read(n); i = b.find(b'CaptureGammaEquation')
                if i >= 0:
                    m = _re.search(rb'value="([^"]+)"', b[i:i + 200])
                    if m: return hit(m.group(1).decode('ascii', 'replace'))
    except Exception: pass
    if ffprobe:
        try:
            import subprocess
            r = subprocess.run([ffprobe, '-v', 'error', '-show_entries', 'format_tags:stream_tags:stream=color_transfer', '-of', 'json', path], capture_output=True, timeout=30)
            j = json.loads(r.stdout.decode('utf-8', 'replace') or '{}')
            tr = ' '.join(str(s.get('color_transfer', '')) for s in j.get('streams') or [])
            if 'arib-std-b67' in tr or 'smpte2084' in tr: return ''
            if 'log100' in tr or 'log316' in tr: return 'Log'
            _tg = lambda d: [str(v) for k, v in (d or {}).items() if str(k).lower() not in FREE_TEXT_TAGS]   # colorfix 🟡5：標題／備註這類自由文字不比對（「週末 vlog」不是 Log 片）
            tags = _tg((j.get('format') or {}).get('tags')) + [x for s in j.get('streams') or [] for x in _tg(s.get('tags'))]
            for t in tags:
                h_ = hit(t)
                if h_: return h_
        except Exception: pass
    return ''


# ---------- clog：使用者自己的 Log 曲線庫（<HOME>/luts/curves.json，跨專案；內建 Sony 偵測照舊，不內建任何 LUT） ----------
CURVE_FIELDS = ('make', 'model', 'gamma', 'name')   # 比對條件：相機品牌／型號／Gamma 或色彩標籤（子字串）／檔名樣式（* ? 萬用字元）；有填的全部要符合（AND），至少填一項


def curves_path(lib): return os.path.join(lib, 'curves.json')


class CurveError(LutError):
    """曲線庫錯誤：code 給頁面翻成三語（cv.err.*），str() 仍是中文訊息（CLI／測試用）；arg＝要塞進訊息的名稱或原因。"""
    def __init__(self, code, msg, arg=''): super().__init__(msg); self.code = code; self.arg = arg


def _cid(c, i):
    """沒有（或不合法）id 的手寫曲線：用「名稱＋LUT＋序號」算一個固定 id，讀幾次都一樣；存檔時會寫回。"""
    import hashlib
    raw = re.sub(r'[^0-9A-Za-z_-]', '', str(c.get('id') or ''))[:24]
    return raw or 'h' + hashlib.sha1(('%s|%s|%d' % (c.get('name'), c.get('lut'), i)).encode('utf-8')).hexdigest()[:9]


def _curves_read(lib):
    """嚴格讀 curves.json → (整份 dict, 曲線原始清單)。沒有檔＝({}, [])；存在但解析不了／格式不對＝丟 CurveError('store_bad')。utf-8-sig：記事本存的 BOM 也讀得進來。"""
    p = curves_path(lib)
    if not os.path.exists(p): return {}, []
    try:
        with open(p, encoding='utf-8-sig') as f: j = json.load(f)
        if not isinstance(j, dict) or not isinstance(j.get('curves', []), list): raise ValueError('shape')
    except Exception: raise CurveError('store_bad', '曲線庫檔案讀不進來')
    raw = list(j.get('curves') or [])
    for i, c in enumerate(raw):
        if isinstance(c, dict) and not re.sub(r'[^0-9A-Za-z_-]', '', str(c.get('id') or '')): c['id'] = _cid(c, i)   # 沒 id 補固定 id（G1）
    return j, raw


def curves_load(lib):
    """曲線庫 → [乾淨的曲線…]；沒有／壞檔＝[]（偵測用，寬鬆：壞檔不丟錯，不能擋住開檔；存／刪走嚴格讀，不會拿這個空清單蓋掉檔案）。"""
    try: _, raw = _curves_read(lib)
    except CurveError: return []
    out = []
    for c in raw:
        try: out.append(curve_clean(c))
        except LutError: continue
    return out


def curve_clean(c, lib=None):
    """驗證＋整理一條曲線 {id, name, lut, match:{make,model,gamma,name}}；不合格丟 CurveError（code：no_data／no_name／no_lut／no_cond／not_in_lib／lut_bad；訊息中文）。lib 有給＝檢查 LUT 檔在庫裡且讀得動。"""
    if not isinstance(c, dict): raise CurveError('no_data', '曲線資料不對')
    name = str(c.get('name') or '').strip()[:60]
    if not name: raise CurveError('no_name', '請填曲線名稱')
    lut = os.path.basename(str(c.get('lut') or ''))
    if not re.search(r'\.(cube|3dl)$', lut, re.I): raise CurveError('no_lut', '請選一個 LUT 檔（.cube／.3dl）')
    m = c.get('match') if isinstance(c.get('match'), dict) else {}
    mt = {k: str(m.get(k) or '').strip()[:80] for k in CURVE_FIELDS}
    mt = {k: v for k, v in mt.items() if v}
    if not mt: raise CurveError('no_cond', '至少填一項比對條件（品牌、型號、Gamma 或檔名）')
    if lib is not None:
        f = os.path.join(lib, lut)
        if not os.path.isfile(f): raise CurveError('not_in_lib', 'LUT 檔不在庫裡：%s' % lut, lut)
        ck = lut_check(f)
        if not ck['ok']: raise CurveError('lut_bad', ck['error'], ck['error'])
    cid = re.sub(r'[^0-9A-Za-z_-]', '', str(c.get('id') or ''))[:24]
    return {'id': cid, 'name': name, 'lut': lut, 'match': mt}


def _curves_quarantine(lib):
    """壞掉的 curves.json 改名成 .bad（保留原檔給使用者救；已有就加時間戳），回新檔名。"""
    p = curves_path(lib); dst = p + '.bad'
    if os.path.exists(dst):
        import time; dst = '%s.%s.bad' % (p, time.strftime('%Y%m%d-%H%M%S'))
    os.replace(p, dst); return os.path.basename(dst)


def curves_save(lib, c):
    """新增（沒有 id）或更新一條曲線，寫回 curves.json（先寫 .tmp 再改名）；回整理後的曲線。
    嚴格讀：原檔存在但壞＝先改名 .bad 保留，再寫新庫（回傳的曲線多一個 'bad'＝備份檔名，頁面提示）；其他曲線與未知欄位原樣保留，只換同 id 那條的四個欄位。"""
    c = curve_clean(c, lib); bad = ''
    try: j, raw = _curves_read(lib)
    except CurveError: bad = _curves_quarantine(lib); j, raw = {}, []
    if not c['id']:
        import uuid; c['id'] = uuid.uuid4().hex[:10]
    for i, x in enumerate(raw):
        if isinstance(x, dict) and x.get('id') == c['id']: raw[i] = dict(x, **c); break
    else: raw.append(c)
    _curves_write(lib, j, raw)
    return dict(c, bad=bad) if bad else c


def curves_del(lib, cid):
    """刪一條；回刪了幾條。檔案壞＝沒東西可刪，回 0 且不動檔案。"""
    try: j, raw = _curves_read(lib)
    except CurveError: return 0
    n = [x for x in raw if not (isinstance(x, dict) and x.get('id') == cid)]
    if len(n) != len(raw): _curves_write(lib, j, n)
    return len(raw) - len(n)


def _curves_write(lib, j, cs):
    os.makedirs(lib, exist_ok=True); p = curves_path(lib); tmp = '%s.%d.tmp' % (p, os.getpid())
    out = dict(j); out['v'] = out.get('v', 1); out['curves'] = cs
    with open(tmp, 'w', encoding='utf-8', newline='\n') as f: json.dump(out, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def curves_match(meta, cs):
    """meta＝{make, model, gamma:[字串…], name:檔名}；回符合的曲線（條件多的排前面＝比較具體）。"""
    import fnmatch
    low = lambda s: str(s or '').lower()
    gam = [low(g) for g in (meta.get('gamma') or [])]; hits = []
    for c in cs:
        m = c.get('match') or {}; ok = bool(m)
        for k, v in m.items():
            v = low(v)
            if k == 'make': ok = ok and v in low(meta.get('make'))
            elif k == 'model': ok = ok and v in low(meta.get('model'))
            elif k == 'gamma': ok = ok and any(v in g for g in gam)
            elif k == 'name': v = v.replace('[', '[[]'); ok = ok and fnmatch.fnmatch(low(meta.get('name')), v if any(ch in v for ch in '*?') else '*' + v + '*')   # 只有 * ? 是萬用字元；[ 當一般字元（Clip[1]）
        if ok: hits.append(c)
    return sorted(hits, key=lambda c: -len(c.get('match') or {}))


_GAMMA_KEYS = ('transfer', 'gamma', 'colorspace', 'color_space', 'colourspace', 'picture', 'profile', 'logformat', 'capturegamma', 'colormode', 'colorprimaries')


def media_meta(path, ffprobe=None, exiftool=None):
    """素材比對用的 metadata：{make, model, gamma:[…], name}。ffprobe（color_transfer／色彩標籤／各標籤值）＋exiftool（有的話：Make／Model／TransferCharacteristics 等）＋Sony NRT 的 Gamma；讀不到的欄位＝空。"""
    import subprocess
    meta = {'make': '', 'model': '', 'gamma': [], 'name': os.path.basename(path)}
    def add(v):
        v = str(v or '').strip()
        if v and v.lower() not in ('unknown', 'unspecified', 'und', 'bt709', 'bt470bg', '0') and v not in meta['gamma']: meta['gamma'].append(v)
    if ffprobe:
        try:
            r = subprocess.run([ffprobe, '-v', 'error', '-show_entries', 'format_tags:stream_tags:stream=color_transfer,color_primaries,color_space', '-of', 'json', path], capture_output=True, timeout=30)
            j = json.loads(r.stdout.decode('utf-8', 'replace') or '{}')
            tags = dict((j.get('format') or {}).get('tags') or {})
            for s in j.get('streams') or []:
                for k in ('color_transfer', 'color_primaries', 'color_space'): add(s.get(k))
                tags.update(s.get('tags') or {})
            low = {str(k).lower(): str(v) for k, v in tags.items()}
            for k in ('com.apple.quicktime.make', 'make', 'com.android.manufacturer'):
                if low.get(k): meta['make'] = low[k]; break
            for k in ('com.apple.quicktime.model', 'model', 'com.android.model'):
                if low.get(k): meta['model'] = low[k]; break
            for k, v in low.items():
                if any(g in k for g in _GAMMA_KEYS) or k == 'handler_name' and re.search(r'log|hlg', v, re.I): add(v)
        except Exception: pass
    if exiftool:
        try:
            r = subprocess.run([exiftool, '-j', '-a', '-s', '-api', 'largefilesupport=1', path], capture_output=True, timeout=30)
            j = (json.loads(r.stdout.decode('utf-8', 'replace') or '[]') or [{}])[0]
            for k, v in j.items():
                kl = k.lower()
                if kl == 'make' and not meta['make']: meta['make'] = str(v)
                elif kl == 'model' and not meta['model']: meta['model'] = str(v)
                elif any(g in kl for g in _GAMMA_KEYS) and isinstance(v, (str, int, float)): add(v)
        except Exception: pass
    if not meta['make'] and not meta['model']:                              # Sony XAVC 旁檔（同 reel_data.read_device）
        stem = os.path.splitext(path)[0]
        for side in (stem + 'M01.XML', stem + 'M01.xml'):
            try:
                if os.path.isfile(side):
                    x = open(side, 'rb').read(65536).decode('utf-8', 'replace')
                    a = re.search(r'<Device\b[^>]*?manufacturer="([^"]*)"', x); b = re.search(r'<Device\b[^>]*?modelName="([^"]*)"', x)
                    meta['make'], meta['model'] = (a.group(1) if a else ''), (b.group(1) if b else ''); break
            except Exception: pass
    sony = detect_log(path, None)                                          # Sony NRT／檔內 Gamma（不跑 ffprobe，上面已經讀過）
    if sony: add(sony)
    return meta


def lut_check(path):
    """載入前檢查：{ok, n, kind, oor, title, guess, warn} 或 {ok:false, error}。"""
    try: L = read_lut(path)
    except LutError as e: return {'ok': False, 'error': str(e)}
    except Exception as e: return {'ok': False, 'error': '讀不懂這個 LUT：%s' % e}
    w = []
    if L['oor'] > 0.05: w.append('輸出超出 0～1（最多 %.2f），會被夾住' % L['oor'])
    if L['lo'] != [0.0] * 3 or L['hi'] != [1.0] * 3: w.append('輸入範圍 %s～%s（已照範圍換算）' % (L['lo'], L['hi']))
    return {'ok': True, 'n': L['n'], 'kind': L['kind'], 'oor': round(L['oor'], 4), 'title': L['title'], 'guess': lut_guess(path), 'warn': '；'.join(w)}


def color_glsl(base_glsl, luts, out, size=None):
    """監視器用的調色 shader（＝kgrot.glsl 的 kacha color 段（//!PARAM kc_on 到 // <<< kcolor）＋LUT 貼圖）：luts＝{'log': [檔…], 'look': [檔…]}（順序＝索引）。
    每顆重取樣成 size³ 疊在 z 方向（一種一張貼圖：kl_log／kl_look，rgba16 unorm）；kgrot.glsl 裡 //@KL 開頭的行打開。"""
    np = _np(); size = size or 33
    txt = open(base_glsl, encoding='utf-8').read()
    a = txt.index('//!PARAM kc_on'); b = txt.index('// <<< kcolor')
    body = txt[a:b].replace('//@KL ', '').replace('//!DESC kacha color', '//!BIND kl_log\n//!BIND kl_look\n//!DESC kacha color', 1)
    tex = []
    for k in ('log', 'look'):
        fs = luts.get(k) or []
        arr = [resample(read_lut(f), size) for f in fs] or [grid(2).reshape(2, 2, 2, 3)]
        n = size if fs else 2
        data = np.concatenate([np.concatenate([x, np.ones(x.shape[:3] + (1,))], -1) for x in arr], 0)   # [z=b+i*n][g][r][rgba]
        hx = np.round(np.clip(data, 0, 1) * 65535).astype('<u2').tobytes().hex()   # rgba16（unorm）：rgba16f 在 MoltenVK 被模擬成 32 位元（每格要 16 bytes）、各家 GPU 不一定一樣；16 位元整數每家都能線性取樣
        tex.append('//!TEXTURE kl_%s\n//!SIZE %d %d %d\n//!FORMAT rgba16\n//!FILTER LINEAR\n//!BORDER CLAMP\n%s\n' % (k, n, n, n * len(arr), hx))
    head = '// 產生檔（hdr_lut.color_glsl）：kgrot.glsl 調色段＋使用者 LUT 貼圖（log %d、look %d 顆，%d³）。不要手改。\n' % (len(luts.get('log') or []), len(luts.get('look') or []), size)
    tmp = out + '.%d.tmp' % os.getpid()
    with open(tmp, 'w', encoding='utf-8', newline='\n') as f: f.write(head + ''.join(tex) + body)
    os.replace(tmp, out)
    return out


if __name__ == '__main__':
    a = sys.argv[1:]
    def opt(n, d=None): return a[a.index(n) + 1] if n in a else d
    if '--curve-op' in a:                                              # clog：曲線庫（main.js color_lut curves／detect）：--curve-op list|save|del|match --lib <luts 資料夾> [--json …|--id …|--file … --ffprobe … --exiftool …]
        op, lib = opt('--curve-op'), opt('--lib')
        try:
            if op == 'list': r = {'ok': True, 'curves': curves_load(lib)}
            elif op == 'save': r = {'ok': True, 'curve': curves_save(lib, json.loads(opt('--json', '{}')))}
            elif op == 'del': r = {'ok': True, 'n': curves_del(lib, opt('--id', ''))}
            elif op == 'meta': r = {'ok': True, 'meta': media_meta(opt('--file'), opt('--ffprobe'), opt('--exiftool'))}
            elif op == 'match':
                mt = media_meta(opt('--file'), opt('--ffprobe'), opt('--exiftool')); r = {'ok': True, 'meta': mt, 'curves': curves_match(mt, curves_load(lib))}
            else: r = {'ok': False, 'error': 'op'}
        except CurveError as e: r = {'ok': False, 'error': str(e), 'code': e.code, 'arg': e.arg}
        except LutError as e: r = {'ok': False, 'error': str(e)}
        except Exception as e: r = {'ok': False, 'error': '曲線庫出錯：%s' % e, 'code': 'other', 'arg': str(e)}
        print(json.dumps(r, ensure_ascii=False)); sys.exit(0)
    if '--lut-check' in a: print(json.dumps(lut_check(opt('--lut-check')), ensure_ascii=False)); sys.exit(0)
    if '--detect-log' in a: print(json.dumps({'ok': True, 'log': detect_log(opt('--detect-log'), opt('--ffprobe'))}, ensure_ascii=False)); sys.exit(0)
    if '--color-glsl' in a:                                           # 監視器調色 shader（main.js reelColorGlsl）：--color-glsl <kgrot.glsl> --out <檔> --luts <JSON {log:[…], look:[…]}> [--size 33]
        try: print(json.dumps({'ok': True, 'file': color_glsl(opt('--color-glsl'), json.loads(opt('--luts', '{}')), opt('--out'), int(opt('--size', 33)))}, ensure_ascii=False))
        except Exception as e: print(json.dumps({'ok': False, 'error': str(e)}, ensure_ascii=False))
        sys.exit(0)
    kind = opt('--kind', 'hlg'); inv = '--inverse' in a; size = int(opt('--size', SIZE))
    out = opt('--out')
    p = write_cube(out, kind, inv, size) if out else ensure_cube(kind, inv, size)
    print(json.dumps({'ok': True, 'file': p, 'kind': kind, 'inverse': inv, 'size': size}, ensure_ascii=False))
