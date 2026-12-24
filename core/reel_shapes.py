"""短片疊加片段（V2～V5）的形狀：內建形狀公式、邊框、陰影、自訂遮罩（PNG alpha／SVG）。
item.shape（選填；沒寫＝矩形、沒有邊框陰影＝舊專案一字不變）：
  {k:'rect'|'round'|'circle'|'pill'|'hex'|'star'|'heart'|'bubble'|'custom',
   r:圓角（占框短邊的比例 0～0.5，只有 round 用）,
   bd:{w:邊框寬（占框寬比例 0～0.15）, c:'#rrggbb'},           邊框＝形狀邊緣往內的一圈
   sh:{blur:模糊（占框寬 0～0.3）, dx, dy:位移（占框寬 −0.3～0.3）, op:不透明度 0～1, c:'#rrggbb'},
   mask:'名.png'（custom 用；檔在 <專案>/專案檔/遮罩/）}
所有尺寸都是「占片段框的比例」＝跟著縮放／關鍵影格一起變，監視器（overlay_gl.js shapeSd…）與輸出（reel_render.ov_chain）同一組公式。
公式＝有號距離場 sd（框中心為原點、右／下為正、單位＝輸出像素；負＝形狀裡面）：
  覆蓋率 cov＝clamp(0.5−sd,0,1)；邊框環 ring＝cov×clamp(sd+bpx+0.5,0,1)；陰影 a＝op×(1−smoothstep(−t,t,sd(p−位移)))，t＝max(blur×框寬,0.5)。
  圓／六角／星／愛心 放在「框短邊」的置中正方形裡；矩形／圓角／膠囊／對話框 用整個框。
自訂：遮罩圖（L，長邊 ≤512）拉伸到框；sdf 圖（256×256，8 位元）給邊框與陰影：值＝0.5＋sd_norm／0.5（sd_norm＝占貼圖邊長的有號距離，正＝外面，範圍 ±0.25）。
  框 px 距離＝sd_norm×√(框寬×框高)；框外的點＝夾到框邊取樣＋到框邊的距離。
tests/test_shapes.py 對拍（Python ↔ JS ↔ 輸出像素）。"""
import hashlib, json, math, os, re
import numpy as np

SHAPES = ('rect', 'round', 'circle', 'pill', 'hex', 'star', 'heart', 'bubble', 'custom')
MASK_DIR = '遮罩'
SDF_N, SDF_RNG, MASK_MAX = 256, 0.25, 512
_LOC = None


def T(key, **kw):
    import common   # i18n2：依 App 介面語言取字（缺字回退繁中、再沒有回鍵）
    s = common.msg(key)
    for k, v in kw.items(): s = s.replace('{%s}' % k, str(v))
    return s


def _num(v, d, lo=None, hi=None):
    try: x = float(v)
    except (TypeError, ValueError): return d
    if x != x or x in (float('inf'), float('-inf')): return d
    if lo is not None: x = max(lo, x)
    if hi is not None: x = min(hi, x)
    return x


def _col(c, d):
    return c.lower() if isinstance(c, str) and re.fullmatch(r'#[0-9a-fA-F]{6}', c) else d


def clean_shape(s):
    """任何輸入 → 乾淨的 shape；沒有形狀也沒有邊框陰影＝None（舊專案／預設＝不寫）。"""
    if not isinstance(s, dict): return None
    k = s.get('k') if s.get('k') in SHAPES else 'rect'
    mask = os.path.basename(str(s.get('mask') or '')) if k == 'custom' else ''
    if k == 'custom' and not mask: k = 'rect'
    out = {'k': k}
    if k == 'round': out['r'] = round(_num(s.get('r'), 0.2, 0, 0.5), 3)
    if mask: out['mask'] = mask
    bd = s.get('bd') if isinstance(s.get('bd'), dict) else {}
    w = round(_num(bd.get('w'), 0, 0, 0.15), 4)
    if w > 0: out['bd'] = {'w': w, 'c': _col(bd.get('c'), '#ffffff')}
    sh = s.get('sh') if isinstance(s.get('sh'), dict) else {}
    op = round(_num(sh.get('op'), 0, 0, 1), 3)
    if op > 0: out['sh'] = {'blur': round(_num(sh.get('blur'), 0.04, 0, 0.3), 4), 'dx': round(_num(sh.get('dx'), 0, -0.3, 0.3), 4), 'dy': round(_num(sh.get('dy'), 0.03, -0.3, 0.3), 4), 'op': op, 'c': _col(sh.get('c'), '#000000')}
    if k == 'rect' and 'bd' not in out and 'sh' not in out: return None
    return out


def has_shape(s): return bool(s) and (s.get('k', 'rect') != 'rect' or 'bd' in s or 'sh' in s)


def pad_for(s, bw):
    """陰影要外擴的像素（偶數；沒有陰影＝0）。bw＝框寬（輸出像素）。"""
    sh = (s or {}).get('sh')
    if not sh: return 0
    ext = (sh['blur'] + max(abs(sh['dx']), abs(sh['dy']))) * bw
    return int(math.ceil(ext / 2.0 + 1)) * 2


# ---------- 內建形狀 sd（numpy；overlay_gl.js 的 JS 與 GLSL 是同一組式子） ----------
def _box(x, y, hx, hy):
    qx, qy = np.abs(x) - hx, np.abs(y) - hy
    return np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0)


def _round_box(x, y, hx, hy, rr):
    qx, qy = np.abs(x) - (hx - rr), np.abs(y) - (hy - rr)
    return np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - rr


def _tri(px, py, a, b, c):
    e0, e1, e2 = (b[0] - a[0], b[1] - a[1]), (c[0] - b[0], c[1] - b[1]), (a[0] - c[0], a[1] - c[1])
    sg = np.sign(e0[0] * e2[1] - e0[1] * e2[0]); best_d, best_s = None, None
    for p0, e in ((a, e0), (b, e1), (c, e2)):
        vx, vy = px - p0[0], py - p0[1]; t = np.clip((vx * e[0] + vy * e[1]) / (e[0] * e[0] + e[1] * e[1]), 0, 1)
        qx, qy = vx - e[0] * t, vy - e[1] * t; d = qx * qx + qy * qy; s = sg * (vx * e[1] - vy * e[0])
        if best_d is None: best_d, best_s = d, s
        else: best_s = np.minimum(best_s, s); best_d = np.minimum(best_d, d)           # iq sdTriangle：符號取三個邊的最小值（裡面三個都 ≥0）
    return -np.sqrt(best_d) * np.sign(best_s)


def _star(x, y, r, rf):                                             # y 向上；iq sdStar5
    k1x, k1y = 0.809016994375, -0.587785252292; k2x, k2y = -k1x, k1y
    x = np.abs(x); d = np.maximum(k1x * x + k1y * y, 0) * 2; x, y = x - d * k1x, y - d * k1y
    d = np.maximum(k2x * x + k2y * y, 0) * 2; x, y = x - d * k2x, y - d * k2y
    x = np.abs(x); y = y - r
    bax, bay = rf * (-k1y), rf * k1x - 1
    h = np.clip((x * bax + y * bay) / (bax * bax + bay * bay), 0, r)
    return np.hypot(x - bax * h, y - bay * h) * np.sign(y * bax - x * bay)


def _hex(x, y, r):                                                  # iq sdHexagon（上下平邊）
    kx, ky, kz = -0.866025404, 0.5, 0.577350269
    x, y = np.abs(x), np.abs(y); d = np.minimum(kx * x + ky * y, 0) * 2; x, y = x - d * kx, y - d * ky
    x = x - np.clip(x, -kz * r, kz * r); y = y - r
    return np.hypot(x, y) * np.sign(y)


def _heart(x, y):                                                   # iq sdHeart（y 向上，尖在 (0,0)）
    x = np.abs(x); a = np.sqrt((x - 0.25) ** 2 + (y - 0.75) ** 2) - math.sqrt(2) / 4
    t = 0.5 * np.maximum(x + y, 0); d1 = x * x + (y - 1) ** 2; d2 = (x - t) ** 2 + (y - t) ** 2
    b = np.sqrt(np.minimum(d1, d2)) * np.sign(x - y)
    return np.where(y + x > 1, a, b)


def sd_builtin(s, w, h, x, y):
    """內建形狀的 sd；x、y＝相對框中心的像素座標（numpy 陣列）。w、h＝框寬高（像素）。"""
    k = s.get('k', 'rect'); m = min(w, h)
    if k == 'rect': return _box(x, y, w / 2.0, h / 2.0)
    if k == 'round': return _round_box(x, y, w / 2.0, h / 2.0, min(s.get('r', 0.2) * m, m / 2.0))
    if k == 'pill': return _round_box(x, y, w / 2.0, h / 2.0, m / 2.0)
    if k == 'circle': return np.hypot(x, y) - m / 2.0
    if k == 'hex': return _hex(x, -y, 0.433 * m)
    if k == 'star': r = 0.525 * m; return _star(x, -y + 0.0955 * r, r, 0.5)
    if k == 'heart': sc = m / 1.22; return _heart(x / sc, 0.5517 - y / sc) * sc
    if k == 'bubble':
        hb = 0.8 * h; body = _round_box(x, y + 0.1 * h, w / 2.0, hb / 2.0, 0.18 * min(w, hb))
        yb = -h / 2.0 + hb - 0.02 * h
        return np.minimum(body, _tri(x, y, (-0.30 * w, yb), (-0.12 * w, yb), (-0.34 * w, h / 2.0)))
    return _box(x, y, w / 2.0, h / 2.0)


# ---------- 自訂遮罩（取樣：雙線性、取樣點＝(x+0.5)/w×貼圖寬−0.5，邊夾住＝跟 GL LINEAR＋CLAMP 同） ----------
def sample_bilinear(tex, u, v):
    """tex：H×W float；u、v：0～1 的貼圖座標（陣列）→ 雙線性取樣（夾邊）。"""
    th, tw = tex.shape; fx, fy = u * tw - 0.5, v * th - 0.5
    x0, y0 = np.floor(fx), np.floor(fy); ax, ay = fx - x0, fy - y0
    x0i, y0i = np.clip(x0.astype(int), 0, tw - 1), np.clip(y0.astype(int), 0, th - 1); x1i, y1i = np.clip(x0i + 1, 0, tw - 1), np.clip(y0i + 1, 0, th - 1)
    return (tex[y0i, x0i] * (1 - ax) + tex[y0i, x1i] * ax) * (1 - ay) + (tex[y1i, x0i] * (1 - ax) + tex[y1i, x1i] * ax) * ay


def mask_dir(proj): return os.path.join(proj, '專案檔', MASK_DIR)


def load_custom(proj, name):
    """遮罩檔 → (mask float 0..1 H×W, sdf float 0..1 H×W)；缺檔＝None。"""
    from PIL import Image
    p = os.path.join(mask_dir(proj), os.path.basename(name)); q = p[:-4] + '.sdf.png'
    if not os.path.exists(p): return None
    m = np.asarray(Image.open(p).convert('L'), dtype=np.float32) / 255.0
    sd = np.asarray(Image.open(q).convert('L'), dtype=np.float32) / 255.0 if os.path.exists(q) else make_sdf(m)
    return m, sd


def custom_sd(sdf, w, h, x, y):
    """自訂遮罩的 sd（框 px）：x、y＝相對框中心。框外＝夾到框邊取樣＋到框邊的距離。"""
    cx, cy = np.clip(x, -w / 2.0, w / 2.0), np.clip(y, -h / 2.0, h / 2.0)
    n = sample_bilinear(sdf, (cx + w / 2.0) / w, (cy + h / 2.0) / h)
    return (n - 0.5) * 2.0 * SDF_RNG * math.sqrt(w * h) + np.hypot(x - cx, y - cy)


def make_sdf(mask):
    """遮罩（0..1）→ 256×256 距離圖（0..1 編碼）。精確 EDT（分離式）；外面為正、裡面為負；單位＝占貼圖邊長。"""
    from PIL import Image
    m = np.asarray(Image.fromarray((mask * 255 + 0.5).astype(np.uint8)).resize((SDF_N, SDF_N), Image.BILINEAR), dtype=np.float32) / 255.0 >= 0.5
    d_out, d_in = _edt(~m), _edt(m)                                   # 外面像素到最近「裡面」的距離；裡面像素到最近「外面」的距離
    sd = np.where(m, -(d_in - 0.5), d_out - 0.5) / float(SDF_N)       # 像素中心距離，邊界半格修正
    return np.clip(0.5 + sd / (2 * SDF_RNG), 0, 1).astype(np.float32)


def _edt(src):
    """src：bool（要算「到最近 False 的距離」的格＝True）。回 float32 距離（False 格＝0）。全是 True＝大值。"""
    H, W = src.shape; big = 1e9; g = np.where(src, big, 0.0).astype(np.float64)
    for y in range(1, H): g[y] = np.minimum(g[y], g[y - 1] + 1)
    for y in range(H - 2, -1, -1): g[y] = np.minimum(g[y], g[y + 1] + 1)
    g = np.minimum(g, big) ** 2; xs = np.arange(W, dtype=np.float64); out = np.empty_like(g)
    for y0 in range(0, H, 32):
        blk = g[y0:y0 + 32]; out[y0:y0 + 32] = (blk[:, None, :] + (xs[None, :, None] - xs[None, None, :]) ** 2).min(axis=2)
    return np.sqrt(np.minimum(out, big)).astype(np.float32)


# ---------- 一個框的三張圖：遮罩（框大小）／邊框環（框大小）／陰影（外擴 pad） ----------
def _hex2rgb(c): return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))


def field(s, w, h, proj=None, cache=None):
    """回 dict：pad、cov（h×w）、ring（h×w，沒邊框＝None）、shadow（(h+2pad)×(w+2pad)，沒陰影＝None）。座標＝像素中心。"""
    pad = pad_for(s, w); custom = None
    if s.get('k') == 'custom':
        custom = (cache or {}).get(s.get('mask')) or (load_custom(proj, s.get('mask')) if proj else None)
        if custom is None: custom = (np.ones((2, 2), np.float32), np.zeros((2, 2), np.float32))   # 缺檔＝整個框（輸出／交棒另有警告）
    def sd_at(x, y):
        return custom_sd(custom[1], w, h, x, y) if custom else sd_builtin(s, w, h, x, y)
    xs = np.arange(w, dtype=np.float64) + 0.5 - w / 2.0; ys = np.arange(h, dtype=np.float64) + 0.5 - h / 2.0; X, Y = np.meshgrid(xs, ys)
    if custom: cov = np.clip(sample_bilinear(custom[0], (X + w / 2.0) / w, (Y + h / 2.0) / h), 0, 1)
    else: cov = np.clip(0.5 - sd_builtin(s, w, h, X, Y), 0, 1)
    out = {'pad': pad, 'cov': cov.astype(np.float32), 'ring': None, 'shadow': None}
    bd = s.get('bd')
    if bd: out['ring'] = (cov * np.clip(sd_at(X, Y) + bd['w'] * w + 0.5, 0, 1)).astype(np.float32)
    sh = s.get('sh')
    if sh:
        xs2 = np.arange(w + 2 * pad, dtype=np.float64) + 0.5 - (w + 2 * pad) / 2.0; ys2 = np.arange(h + 2 * pad, dtype=np.float64) + 0.5 - (h + 2 * pad) / 2.0; X2, Y2 = np.meshgrid(xs2, ys2)
        t = max(sh['blur'] * w, 0.5); e = np.clip((sd_at(X2 - sh['dx'] * w, Y2 - sh['dy'] * w) + t) / (2 * t), 0, 1)
        out['shadow'] = (sh['op'] * (1 - e * e * (3 - 2 * e))).astype(np.float32)
    return out


def render_pngs(s, w, h, outdir, proj=None):
    """寫 PNG 給 ffmpeg 用（檔名含內容雜湊，同參數沿用）→ {pad, mask, ring, shadow}（路徑；沒有的＝None）。"""
    from PIL import Image
    custom_sig = ''
    if s.get('k') == 'custom' and proj:
        p = os.path.join(mask_dir(proj), os.path.basename(s.get('mask') or ''))
        try: custom_sig = '%s|%s' % (os.path.getmtime(p), os.path.getsize(p))
        except OSError: custom_sig = 'missing'
    key = hashlib.sha1(json.dumps([s, w, h, custom_sig, 'shp2'], sort_keys=True).encode()).hexdigest()[:12]
    os.makedirs(outdir, exist_ok=True)
    pm, pr, ps = (os.path.join(outdir, 'shp_%s_%s.png' % (key, t)) for t in ('m', 'r', 's'))
    pad = pad_for(s, w); need = [pm] + ([pr] if s.get('bd') else []) + ([ps] if s.get('sh') else [])
    if not all(os.path.exists(f) for f in need):
        f = field(s, w, h, proj)
        cv = np.floor(f['cov'] * 255 + 0.5).astype(np.uint8); Image.fromarray(np.dstack([np.full(cv.shape + (3,), 255, np.uint8), cv]), 'RGBA').save(pm)   # 遮罩＝白色＋alpha（ffmpeg blend 取 alpha 平面）
        for arr, col, path in ((f['ring'], (s.get('bd') or {}).get('c'), pr), (f['shadow'], (s.get('sh') or {}).get('c'), ps)):
            if arr is None: continue
            a = np.floor(arr * 255 + 0.5).astype(np.uint8); rgb = np.empty(arr.shape + (3,), np.uint8); rgb[:] = _hex2rgb(col)
            Image.fromarray(np.dstack([rgb, a]), 'RGBA').save(path)
    return {'pad': pad, 'mask': pm, 'ring': pr if s.get('bd') else None, 'shadow': ps if s.get('sh') else None}


# ---------- 匯入遮罩：PNG（alpha 當遮罩）／SVG（光柵化成遮罩） → <專案>/專案檔/遮罩/ ----------
def import_mask(proj, src):
    """回 {ok, mask（檔名）, w, h, warn}；失敗 {ok:False, err}。PNG：用 alpha；沒有透明度就用亮度（白＝留）並回 warn。"""
    from PIL import Image
    ext = os.path.splitext(src)[1].lower()
    try: raw = open(src, 'rb').read() if False else __import__('pathlib').Path(src).read_bytes()
    except OSError as e: return {'ok': False, 'err': T('reel.shape.errRead', err=e)}
    warn = ''
    try:
        if ext == '.svg': m = svg_to_mask(raw.decode('utf-8', 'replace'))
        elif ext in ('.png', '.webp', '.gif', '.jpg', '.jpeg'):
            im = Image.open(src); im.load(); rgba = im.convert('RGBA'); a = np.asarray(rgba)[:, :, 3]
            if a.min() >= 250: a = np.asarray(im.convert('L')); warn = T('reel.shape.warnNoAlpha')
            m = Image.fromarray(a.astype(np.uint8), 'L')
        else: return {'ok': False, 'err': T('reel.shape.errType')}
    except Exception as e: return {'ok': False, 'err': T('reel.shape.errParse', err=e)}
    if max(m.size) > MASK_MAX: s = MASK_MAX / float(max(m.size)); m = m.resize((max(1, int(round(m.size[0] * s))), max(1, int(round(m.size[1] * s)))), Image.LANCZOS)
    arr = np.asarray(m, dtype=np.float32) / 255.0
    if arr.max() <= 0: return {'ok': False, 'err': T('reel.shape.errEmpty')}
    stem = re.sub(r'[^\w\-]+', '_', os.path.splitext(os.path.basename(src))[0])[:40] or 'mask'
    name = '%s_%s.png' % (stem, hashlib.sha1(raw).hexdigest()[:6]); d = mask_dir(proj); os.makedirs(d, exist_ok=True)
    m.save(os.path.join(d, name)); sdf = make_sdf(arr); Image.fromarray(np.floor(sdf * 255 + 0.5).astype(np.uint8), 'L').save(os.path.join(d, name[:-4] + '.sdf.png'))
    r = {'ok': True, 'mask': name, 'w': m.size[0], 'h': m.size[1]}
    if warn: r['warn'] = warn
    return r


# ---------- SVG → 遮罩（內建簡易光柵化：path／rect／circle／ellipse／polygon／polyline；填色一律當「留」，奇偶填充；不支援 clip／mask／use／CSS） ----------
_NUM = re.compile(r'[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?')


def _arc(x1, y1, rx, ry, phi, fa, fs, x2, y2):
    if rx == 0 or ry == 0 or (x1 == x2 and y1 == y2): return [(x2, y2)]
    rx, ry = abs(rx), abs(ry); c, s = math.cos(math.radians(phi)), math.sin(math.radians(phi))
    dx, dy = (x1 - x2) / 2.0, (y1 - y2) / 2.0; x1p, y1p = c * dx + s * dy, -s * dx + c * dy
    lam = (x1p / rx) ** 2 + (y1p / ry) ** 2
    if lam > 1: rx, ry = rx * math.sqrt(lam), ry * math.sqrt(lam)
    num = rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p; den = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    co = math.sqrt(max(0, num / den)) * (-1 if fa == fs else 1); cxp, cyp = co * rx * y1p / ry, -co * ry * x1p / rx
    cx, cy = c * cxp - s * cyp + (x1 + x2) / 2.0, s * cxp + c * cyp + (y1 + y2) / 2.0
    def ang(ux, uy, vx, vy): return math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
    t1 = ang(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry); dt = ang((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not fs and dt > 0: dt -= 2 * math.pi
    elif fs and dt < 0: dt += 2 * math.pi
    n = max(8, int(abs(dt) / (math.pi / 32)) + 1)
    return [(c * rx * math.cos(t1 + dt * i / n) - s * ry * math.sin(t1 + dt * i / n) + cx, s * rx * math.cos(t1 + dt * i / n) + c * ry * math.sin(t1 + dt * i / n) + cy) for i in range(1, n + 1)]


def path_polys(d):
    """path d → [[(x,y)…]…]（每個子路徑一個多邊形；曲線攤平）。"""
    toks = re.findall(r'[MmLlHhVvCcSsQqTtAaZz]|' + _NUM.pattern, d); i, polys, cur = 0, [], []
    x = y = sx = sy = 0.0; cmd = ''; lc = None; lq = None
    def nums(n):
        nonlocal i
        v = [float(t) for t in toks[i:i + n]]
        if len(v) < n or any(re.fullmatch(r'[A-Za-z]', t) for t in toks[i:i + n]): raise ValueError('path')
        i += n; return v
    def bez(p0, p1, p2, p3, n=24): return [((1 - t) ** 3 * p0[0] + 3 * (1 - t) ** 2 * t * p1[0] + 3 * (1 - t) * t * t * p2[0] + t ** 3 * p3[0], (1 - t) ** 3 * p0[1] + 3 * (1 - t) ** 2 * t * p1[1] + 3 * (1 - t) * t * t * p2[1] + t ** 3 * p3[1]) for t in [k / float(n) for k in range(1, n + 1)]]
    while i < len(toks):
        if re.fullmatch(r'[A-Za-z]', toks[i]): cmd = toks[i]; i += 1
        elif cmd in ('M', 'm'): cmd = 'L' if cmd == 'M' else 'l'
        C = cmd.upper(); rel = cmd.islower()
        if C == 'Z':
            if cur: polys.append(cur); cur = []
            x, y = sx, sy; lc = lq = None; continue
        if C == 'M':
            a, b = nums(2); x, y = (x + a, y + b) if rel else (a, b); sx, sy = x, y
            if cur: polys.append(cur)
            cur = [(x, y)]; lc = lq = None
        elif C == 'L': a, b = nums(2); x, y = (x + a, y + b) if rel else (a, b); cur.append((x, y)); lc = lq = None
        elif C == 'H': a, = nums(1); x = x + a if rel else a; cur.append((x, y)); lc = lq = None
        elif C == 'V': a, = nums(1); y = y + a if rel else a; cur.append((x, y)); lc = lq = None
        elif C == 'C':
            a = nums(6); p = [(x + a[k], y + a[k + 1]) if rel else (a[k], a[k + 1]) for k in (0, 2, 4)]; cur += bez((x, y), p[0], p[1], p[2]); x, y = p[2]; lc = p[1]; lq = None
        elif C == 'S':
            a = nums(4); p = [(x + a[k], y + a[k + 1]) if rel else (a[k], a[k + 1]) for k in (0, 2)]; c1 = (2 * x - lc[0], 2 * y - lc[1]) if lc else (x, y)
            cur += bez((x, y), c1, p[0], p[1]); x, y = p[1]; lc = p[0]; lq = None
        elif C in ('Q', 'T'):
            if C == 'Q': a = nums(4); q = (x + a[0], y + a[1]) if rel else (a[0], a[1]); e = (x + a[2], y + a[3]) if rel else (a[2], a[3])
            else: a = nums(2); q = (2 * x - lq[0], 2 * y - lq[1]) if lq else (x, y); e = (x + a[0], y + a[1]) if rel else (a[0], a[1])
            c1 = (x + 2 / 3.0 * (q[0] - x), y + 2 / 3.0 * (q[1] - y)); c2 = (e[0] + 2 / 3.0 * (q[0] - e[0]), e[1] + 2 / 3.0 * (q[1] - e[1]))
            cur += bez((x, y), c1, c2, e); x, y = e; lq = q; lc = None
        elif C == 'A':
            a = nums(7); ex, ey = (x + a[5], y + a[6]) if rel else (a[5], a[6]); cur += _arc(x, y, a[0], a[1], a[2], int(a[3]), int(a[4]), ex, ey); x, y = ex, ey; lc = lq = None
        else: raise ValueError('path')
    if cur: polys.append(cur)
    return polys


def _xform(t):
    """transform 屬性 → 2×3 矩陣 (a,b,c,d,e,f)。"""
    M = (1, 0, 0, 1, 0, 0)
    def mul(m, n): return (m[0] * n[0] + m[2] * n[1], m[1] * n[0] + m[3] * n[1], m[0] * n[2] + m[2] * n[3], m[1] * n[2] + m[3] * n[3], m[0] * n[4] + m[2] * n[5] + m[4], m[1] * n[4] + m[3] * n[5] + m[5])
    for nm, args in re.findall(r'(\w+)\s*\(([^)]*)\)', t or ''):
        v = [float(z) for z in _NUM.findall(args)]
        if nm == 'translate': n = (1, 0, 0, 1, v[0], v[1] if len(v) > 1 else 0)
        elif nm == 'scale': n = (v[0], 0, 0, v[1] if len(v) > 1 else v[0], 0, 0)
        elif nm == 'rotate':
            c, s = math.cos(math.radians(v[0])), math.sin(math.radians(v[0])); n = (c, s, -s, c, 0, 0)
            if len(v) == 3: n = mul(mul((1, 0, 0, 1, v[1], v[2]), n), (1, 0, 0, 1, -v[1], -v[2]))
        elif nm == 'matrix' and len(v) == 6: n = tuple(v)
        else: continue
        M = mul(M, n)
    return M


def svg_to_mask(text):
    """SVG 文字 → PIL 'L' 遮罩（長邊 MASK_MAX，保持 viewBox 比例；AA＝4×4 超取樣）。沒有可畫的形狀＝丟 ValueError。"""
    import xml.etree.ElementTree as ET
    from PIL import Image, ImageChops, ImageDraw
    root = ET.fromstring(text); strip = lambda t: t.rsplit('}', 1)[-1]
    vb = [float(z) for z in _NUM.findall(root.get('viewBox') or '')]
    if len(vb) != 4 or vb[2] <= 0 or vb[3] <= 0:
        def dim(a): m = _NUM.match(root.get(a) or ''); return float(m.group(0)) if m else 0
        vb = [0, 0, dim('width') or 100, dim('height') or 100]
    s = MASK_MAX / max(vb[2], vb[3]); W, H = max(1, int(round(vb[2] * s))), max(1, int(round(vb[3] * s))); SS = 4
    acc = Image.new('1', (W * SS, H * SS), 0); drawn = [0]
    def fill_of(e, inh):
        st = dict(re.findall(r'([\w-]+)\s*:\s*([^;]+)', e.get('style') or '')); f = st.get('fill', e.get('fill', inh)); return f.strip() if isinstance(f, str) else inh
    def mul(m, n): return (m[0] * n[0] + m[2] * n[1], m[1] * n[0] + m[3] * n[1], m[0] * n[2] + m[2] * n[3], m[1] * n[2] + m[3] * n[3], m[0] * n[4] + m[2] * n[5] + m[4], m[1] * n[4] + m[3] * n[5] + m[5])
    def walk(e, M, inh):
        nonlocal acc
        tag = strip(e.tag)
        if tag in ('defs', 'clipPath', 'mask', 'symbol', 'style', 'title', 'desc', 'metadata'): return
        M = mul(M, _xform(e.get('transform'))); fill = fill_of(e, inh); polys = []
        f = lambda k, d=0.0: float(_NUM.match(e.get(k) or '').group(0)) if _NUM.match(e.get(k) or '') else d
        if tag == 'path': polys = path_polys(e.get('d') or '')
        elif tag == 'rect':
            x0, y0, w0, h0 = f('x'), f('y'), f('width'), f('height'); rx, ry = f('rx'), f('ry'); rx = rx or ry; ry = ry or rx; rx, ry = min(rx, w0 / 2), min(ry, h0 / 2)
            if rx > 0: polys = path_polys('M%f %f H%f A%f %f 0 0 1 %f %f V%f A%f %f 0 0 1 %f %f H%f A%f %f 0 0 1 %f %f V%f A%f %f 0 0 1 %f %fZ' % (x0 + rx, y0, x0 + w0 - rx, rx, ry, x0 + w0, y0 + ry, y0 + h0 - ry, rx, ry, x0 + w0 - rx, y0 + h0, x0 + rx, rx, ry, x0, y0 + h0 - ry, y0 + ry, rx, ry, x0 + rx, y0))
            else: polys = [[(x0, y0), (x0 + w0, y0), (x0 + w0, y0 + h0), (x0, y0 + h0)]]
        elif tag in ('circle', 'ellipse'):
            cx_, cy_ = f('cx'), f('cy'); rx, ry = (f('r'), f('r')) if tag == 'circle' else (f('rx'), f('ry'))
            polys = [[(cx_ + rx * math.cos(2 * math.pi * k / 128), cy_ + ry * math.sin(2 * math.pi * k / 128)) for k in range(128)]]
        elif tag in ('polygon', 'polyline'):
            v = [float(z) for z in _NUM.findall(e.get('points') or '')]; polys = [list(zip(v[0::2], v[1::2]))]
        if fill != 'none' and polys:
            lay = Image.new('1', acc.size, 0)
            for pg in polys:
                if len(pg) < 3 or abs(sum(pg[i][0] * pg[(i + 1) % len(pg)][1] - pg[(i + 1) % len(pg)][0] * pg[i][1] for i in range(len(pg)))) < 1e-9: continue   # 沒有面積（寬或高 0）不畫
                one = Image.new('1', acc.size, 0)
                ImageDraw.Draw(one).polygon([((M[0] * px + M[2] * py + M[4] - vb[0]) * s * SS, (M[1] * px + M[3] * py + M[5] - vb[1]) * s * SS) for px, py in pg], fill=1)
                lay = ImageChops.logical_xor(lay, one)
            if lay.getbbox(): acc = ImageChops.logical_or(acc, lay); drawn[0] += 1
        for ch in e: walk(ch, M, fill)
    walk(root, (1, 0, 0, 1, 0, 0), 'black')
    if not drawn[0]: raise ValueError('SVG 沒有可填色的形狀')
    return acc.convert('L').point(lambda v: 255 if v else 0).resize((W, H), Image.BOX)
