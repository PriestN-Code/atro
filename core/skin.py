"""磨皮 BETA（0.5.87；原型 ~/Developer/kacha_skinlab 第二版，decisions 2026-11-18 作者裁示四點）。

python -I core/skin.py --project <專案> [--clip <片段id>[,…]] [--force]
  分析有開磨皮（或 --clip 指定）的片段臉部軌跡、產生監視器 shader，最後一行 JSON：
  {ok, glsl:<專案>/reel/skin/skin_<簽章>.glsl 或 '', rows:{片段id: 列}, clips:{片段id: {faces, engine, moving, note}}, engine}
  進度：中途印 {"stage":"skin","progress":0～1,"i":…,"n":…}

一份 shader（core/skin.tmpl.glsl）兩條路：
  監視器＝mpv gpu-next 直接載（main.js skin_prep）；
  輸出＝reel_render 呼叫 seg_roi()：同一套公式的 numpy 版（本檔 process_roi，逐 pass 對照 GLSL），只處理臉部範圍，
        結果存成帶 alpha 的 ffv1（reel/skin/roi_<鍵>.mov），在 HDR→709／構圖之前疊回原畫面（overlay）。
        Mac 的 Homebrew ffmpeg 沒有 libplacebo（跑不了同一份 GLSL）→ 兩個平台都走這條，監視器≈輸出靠同一份公式。

臉資料（mpv gpu-next 的 hook 沒有 PTS，不能逐格查表 → 一個片段一組）：
  依片段的來源範圍每 1/8 秒抽一張（1280 寬、顯示方向），G8 起兩平台＝YuNet 臉框＋MediaPipe 5 點特徵點（face_detect.yunet_engine＋mp_lm_engine；沒有 mediapipe＝YuNet 的 5 點）；
  Mac 沒 cv2／YuNet 才退回 Apple Vision 76 點（core/face_vision.swift，FACE_VISION_LM=1）。（五官橢圓照原型報告 §7.2 近似）。
  逐格 → 依臉框重疊串成軌跡 → One-Euro 平滑 → 每條軌跡取聯集臉橢圓；臉在片段裡移動小（眼睛中心擺動 < 0.35×眼距）才排除五官（聯集），
  移動大＝不排除五官，靠門檻／邊緣保護／膚色遮罩保住眼眉唇。
快取：reel/skin/track_<鍵>.json（素材路徑＋大小＋修改時間＋入出點＋引擎）。"""
import hashlib, json, math, os, shutil, subprocess, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common

VER = 2                     # 軌跡快取版本（2：聯集橢圓等比放大、臉方向以嘴為準）
STEP_S = 0.125              # 抽樣間隔
MAX_N = 160                 # 每段最多張數（長片段拉大間隔）
WIDTH = 1280
HERE = os.path.dirname(os.path.abspath(__file__))
TMPL = os.path.join(HERE, 'skin.tmpl.glsl')
SIGMA_COEF, BLEM_COEF = 0.0045, 0.006
MOVE_EXCL = 0.35            # 眼睛中心擺動（眼距的倍數）小於這個才排除五官
MAX_FACES = 4
NW = max(1, min(3, (os.cpu_count() or 2) - 1))   # 輸出時同時處理幾格（numpy 大陣列運算放開 GIL；實測 M5 3 個以上就被記憶體頻寬卡住）

# ---------- 預設組（原型 skinlab_core.js PRESETS；名稱鍵＝story skin.preset） ----------
E0 = {'enh_sharp': 0.0, 'enh_soft': 0.0}
PRESETS = {
    'light':  dict(E0, amount=0.45, d_fine=0.55, d_med=0.35, d_large=0.15, d_thr=0.06, tone=0.30, tone_luma=0.20, edge_protect=0.7, blemish=0.0, enh_sharp=0.15),
    'medium': dict(E0, amount=0.65, d_fine=0.70, d_med=0.50, d_large=0.25, d_thr=0.06, tone=0.45, tone_luma=0.25, edge_protect=0.6, blemish=0.4, enh_sharp=0.20),
    'strong': dict(E0, amount=0.85, d_fine=0.80, d_med=0.65, d_large=0.40, d_thr=0.08, tone=0.60, tone_luma=0.30, edge_protect=0.5, blemish=0.7, enh_sharp=0.25, enh_soft=0.10),
    'blem':   dict(E0, amount=1.00, d_fine=0.00, d_med=0.00, d_large=0.00, d_thr=0.06, tone=0.00, tone_luma=0.25, edge_protect=0.6, blemish=0.9),
}
BLEM_ON = 1.0               # 預設組本身沒有瑕疵量（輕）卻打開「修瑕疵」時用的量
# 全域 PARAM（不分片段；原型 §V6 建議值）
GLOBALS = dict(lowres=2, band_med=3.0, band_large=9.0, edge_thr=0.06, tone_scale=5.0, blemish=0.0, blem_thr=0.015, use_face=1, face_feather=0.25,
               excl_feather=0.45, skin_feather=0.8, luma_lo=0.12, luma_hi=0.97, enh_scope=0, enh_warm=0.0, enh_tint=0.0, enh_bright=0.0, enh_contrast=0.0, view=0, high_gain=1.0)
# 逐片段參數在 SKL_FACES 的位置（＝skin.tmpl.glsl 的 #define）：(欄, 列偏移, 分量)
ROWP = {'amount': (8, 0, 0), 'd_fine': (8, 0, 1), 'd_med': (8, 0, 2), 'd_large': (8, 0, 3),
        'd_thr': (9, 0, 0), 'tone': (9, 0, 1), 'tone_luma': (9, 0, 2), 'edge_protect': (9, 0, 3),
        'blemish': (10, 0, 0), 'enh_sharp': (10, 0, 1), 'enh_soft': (10, 0, 2), 'excl_on': (10, 0, 3),
        'sigma': (11, 0, 0), 'blem_sigma': (11, 0, 1), 'skin_lat': (11, 0, 2), 'on': (11, 0, 3),
        'skin_cb': (8, 1, 0), 'skin_cr': (8, 1, 1), 'skin_rcb': (8, 1, 2), 'skin_rcr': (8, 1, 3),
        'skin_mode': (9, 1, 0), 'skin_hue': (9, 1, 1), 'skin_hue_r': (9, 1, 2), 'skin_sat': (9, 1, 3),
        'skin_sat_r': (10, 1, 0), 'skin_lum': (10, 1, 1), 'skin_lum_r': (10, 1, 2)}
TEX_W = 12


def emit(**k): print(json.dumps(k, ensure_ascii=False), flush=True)


def clip01(v, lo=0.0, hi=1.0):
    try: v = float(v)
    except (TypeError, ValueError): return lo
    return lo if v != v else max(lo, min(hi, v))


def skin_on(it):
    sk = it.get('skin') if isinstance(it, dict) else None
    return bool(isinstance(sk, dict) and sk.get('on'))


def clip_params(sk):
    """story 片段的 skin 設定 → shader 逐片段參數（不含臉／膚色取樣／σ）。舊專案沒有 skin＝None（關）。
    skin：{on, preset:'light'|'medium'|'strong'|'blem', amount:0～100, blemish:bool, sharp:0～100,
           adv:{fine,med,large,thr:0～100, lat:-50～200, pick:{hue,hue_r,sat,sat_r,lum,lum_r}|null}}"""
    if not isinstance(sk, dict) or not sk.get('on'): return None
    pre = sk.get('preset') if sk.get('preset') in PRESETS else 'medium'
    P = dict(PRESETS[pre])
    if sk.get('amount') is not None: P['amount'] = clip01(float(sk['amount']) / 100.0)
    bl = sk.get('blemish')
    if bl is None: bl = pre == 'blem'
    P['blemish'] = (PRESETS[pre]['blemish'] or BLEM_ON) if bl else 0.0
    if sk.get('sharp') is not None: P['enh_sharp'] = clip01(float(sk['sharp']) / 100.0)
    adv = sk.get('adv') if isinstance(sk.get('adv'), dict) else {}
    for k, pk in (('fine', 'd_fine'), ('med', 'd_med'), ('large', 'd_large')):
        if adv.get(k) is not None: P[pk] = clip01(float(adv[k]) / 100.0)
    if adv.get('thr') is not None: P['d_thr'] = max(0.005, clip01(float(adv['thr']) / 100.0))   # 0～100 → 0～1（100＝不設門檻）
    P['skin_lat'] = clip01(float(adv.get('lat') or 0) / 100.0, -0.5, 2.0)
    pk = adv.get('pick') if isinstance(adv.get('pick'), dict) else None
    if pk:
        P['skin_mode'] = 1
        for k in ('hue', 'hue_r', 'sat', 'sat_r', 'lum', 'lum_r'): P['skin_' + k] = float(pk.get(k) or 0)
    return P


# ---------- 臉幾何（原型 tools/make_frames_json.py；座標＝顯示方向像素） ----------
def _rot(p, c, a):
    s, co = math.sin(a), math.cos(a); x, y = p[0] - c[0], p[1] - c[1]
    return [c[0] + x * co - y * s, c[1] + x * s + y * co]


def _ell(pts, ang, sx, sy, pad):
    c0 = [sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)]
    q = [_rot(p, c0, -ang) for p in pts]
    x0, x1 = min(p[0] for p in q), max(p[0] for p in q); y0, y1 = min(p[1] for p in q), max(p[1] for p in q)
    c = _rot([(x0 + x1) / 2, (y0 + y1) / 2], c0, ang)
    return [c[0], c[1], (x1 - x0) / 2 * sx + pad, (y1 - y0) / 2 * sy + pad, ang]


def geom_vision(f, W, H):
    """Vision 76 點（0～1）→ {fw, iod, eye:[x,y], face:[cx,cy,rx,ry,ang], excl:[…]}（像素）。缺眼睛／輪廓＝None。"""
    lm = f.get('lm') or {}
    P = {k: [[x * W, y * H] for x, y in (lm.get(k) or [])] for k in ('contour', 'leftEye', 'rightEye', 'leftEyebrow', 'rightEyebrow', 'nose', 'outerLips')}
    if not P['leftEye'] or not P['rightEye'] or not P['contour']: return None
    ctr = lambda pts: [sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)]
    le, re = ctr(P['leftEye']), ctr(P['rightEye'])
    ang = math.atan2(re[1] - le[1], re[0] - le[0])
    mo = ctr(P['outerLips'] or P['nose'] or P['contour'])                  # 方向以「嘴在眼睛連線下方」為準（直拍／躺著的臉，眼睛左右用 x 排會翻 180°）
    c_ = [(le[0] + re[0]) / 2, (le[1] + re[1]) / 2]
    if -math.sin(ang) * (mo[0] - c_[0]) + math.cos(ang) * (mo[1] - c_[1]) < 0: le, re = re, le; ang = math.atan2(re[1] - le[1], re[0] - le[0])
    b = f['box']; fw = max((b[2] - b[0]) * W, (b[3] - b[1]) * H) * 0.9
    c0 = [(le[0] + re[0]) / 2, (le[1] + re[1]) / 2]
    cont = [_rot(p, c0, -ang) for p in P['contour']]
    brows = [_rot(p, c0, -ang) for p in P['leftEyebrow'] + P['rightEyebrow']] or [c0]
    x0, x1 = min(p[0] for p in cont), max(p[0] for p in cont)
    chin = max(p[1] for p in cont); browy = min(p[1] for p in brows)
    top = browy - 0.55 * (chin - browy)
    cc = _rot([(x0 + x1) / 2, (top + chin) / 2], c0, ang)
    face = [cc[0], cc[1], (x1 - x0) / 2 * 1.04, (chin - top) / 2 * 1.02, ang]
    iod = math.dist(le, re); excl = []
    for k, sx, sy, pad in (('leftEye', 1.35, 2.2, 0.06), ('rightEye', 1.35, 2.2, 0.06), ('leftEyebrow', 1.15, 1.6, 0.05),
                           ('rightEyebrow', 1.15, 1.6, 0.05), ('outerLips', 1.12, 1.25, 0.05)):
        if P[k]: excl.append(_ell(P[k], ang, sx, sy, pad * iod))
    if P['nose']:
        ny = sorted(p[1] for p in P['nose']); low = [p for p in P['nose'] if p[1] >= ny[len(ny) // 2]]
        e = _ell(low, ang, 1.0, 1.0, 0.04 * iod); e[3] *= 0.8; excl.append(e)
    return {'fw': fw, 'iod': iod, 'eye': c0, 'face': face, 'excl': excl}


def geom_box(f, W, H):
    """只有臉框（舊版 face_vision 沒有特徵點、或 Haar）→ 臉橢圓由框推（不排除五官，靠門檻／邊緣保護）"""
    b = f.get('box')
    if not b: return None
    x0, y0, x1, y1 = b[0] * W, b[1] * H, b[2] * W, b[3] * H; bw, bh = x1 - x0, y1 - y0
    if bw <= 0 or bh <= 0: return None
    cx, cy = (x0 + x1) / 2, y0 + bh * 0.45
    return {'fw': max(bw, bh) * 0.9, 'iod': bw * 0.4, 'eye': [cx, y0 + bh * 0.4], 'face': [cx, cy, bw * 0.62, bh * 0.75, 0.0], 'excl': [], 'boxonly': True}


def geom_yunet(f, W, H):
    """YuNet 5 點（右眼、左眼、鼻、右嘴角、左嘴角，0～1）→ 同 geom_vision（原型報告 §7.2 近似）：
    眼＝瞳孔為中心、半徑 0.25×眼距；眉＝眼上方 0.35×眼距；唇＝兩嘴角連線外擴；臉橢圓由眼、嘴、臉框推。"""
    lm = f.get('lm')
    if not lm or len(lm) < 10: return None
    p = [[lm[2 * i] * W, lm[2 * i + 1] * H] for i in range(5)]
    e1, e2, nose, m1, m2 = p
    le, re = e1, e2
    ang = math.atan2(re[1] - le[1], re[0] - le[0])
    mo = [(m1[0] + m2[0]) / 2, (m1[1] + m2[1]) / 2]; c_ = [(le[0] + re[0]) / 2, (le[1] + re[1]) / 2]
    if -math.sin(ang) * (mo[0] - c_[0]) + math.cos(ang) * (mo[1] - c_[1]) < 0: le, re = re, le; ang = math.atan2(re[1] - le[1], re[0] - le[0])   # 嘴在眼睛連線下方
    iod = max(1.0, math.dist(le, re))
    b = f['box']; bw, bh = (b[2] - b[0]) * W, (b[3] - b[1]) * H; fw = max(bw, bh) * 0.9
    c0 = [(le[0] + re[0]) / 2, (le[1] + re[1]) / 2]
    mc = [(m1[0] + m2[0]) / 2, (m1[1] + m2[1]) / 2]
    up = [math.sin(ang), -math.cos(ang)]                                 # 臉的「上」（螢幕 y 向下）
    em = math.dist(c0, mc)                                               # 眼到嘴
    # 係數用同一批影格對 Vision 76 點的臉橢圓擬合（小安 154 格中位數）：上緣＝眼睛往上 1.66×眼嘴距、下緣＝嘴往下 0.68×、半寬＝1.53×眼距（或 0.51×臉框寬）
    chin = [mc[0] - up[0] * 0.68 * em, mc[1] - up[1] * 0.68 * em]
    top = [c0[0] + up[0] * 1.66 * em, c0[1] + up[1] * 1.66 * em]
    cc = [(chin[0] + top[0]) / 2, (chin[1] + top[1]) / 2]
    face = [cc[0], cc[1], max(bw * 0.51, iod * 1.53), math.dist(chin, top) / 2, ang]
    r = 0.25 * iod
    excl = [[le[0], le[1], r * 1.35, r * 0.95, ang], [re[0], re[1], r * 1.35, r * 0.95, ang]]
    for e in (le, re):
        excl.append([e[0] + up[0] * 0.35 * iod, e[1] + up[1] * 0.35 * iod, r * 1.5, r * 0.55, ang])
    mw = math.dist(m1, m2)
    excl.append([mc[0], mc[1], mw / 2 * 1.12 + 0.05 * iod, max(0.18 * iod, mw * 0.32), ang])
    excl.append([nose[0] + up[0] * -0.08 * iod, nose[1] + up[1] * -0.08 * iod, 0.32 * iod, 0.16 * iod, ang])
    return {'fw': fw, 'iod': iod, 'eye': c0, 'face': face, 'excl': excl}


# ---------- One-Euro 平滑（Casiez 2012） ----------
def one_euro(ts, xs, mincut=1.0, beta=0.02, dcut=1.0):
    if not xs: return []
    out = [xs[0]]; dx = 0.0; xp = xs[0]
    for i in range(1, len(xs)):
        dt = max(1e-3, ts[i] - ts[i - 1])
        ad = 1.0 / (1.0 + 1.0 / (2 * math.pi * dcut * dt))
        dx = ad * ((xs[i] - xp) / dt) + (1 - ad) * dx
        cut = mincut + beta * abs(dx)
        a = 1.0 / (1.0 + 1.0 / (2 * math.pi * cut * dt))
        xp = a * xs[i] + (1 - a) * out[-1]; out.append(xp)
    return out


def _iou(a, b):
    x0, y0, x1, y1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    i = max(0.0, x1 - x0) * max(0.0, y1 - y0); u = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i
    return i / u if u > 0 else 0.0


def tracks_from_samples(samples, min_frac=0.25):
    """samples：[(t, [{box(0～1), g(geom)}…])] → 依臉框重疊串軌跡；只留出現 ≥ min_frac 的（最多 4 條，臉大的優先）。"""
    tr = []
    for t, fl in samples:
        used = set()
        for f in sorted(fl, key=lambda f: -(f['box'][2] - f['box'][0])):
            best, bi = 0.15, -1
            for k, T in enumerate(tr):
                if k in used or t - T['t'][-1] > 1.0: continue
                v = _iou(T['box'][-1], f['box'])
                if v > best: best, bi = v, k
            if bi < 0: tr.append({'t': [t], 'box': [f['box']], 'g': [f['g']]}); used.add(len(tr) - 1)
            else: T = tr[bi]; T['t'].append(t); T['box'].append(f['box']); T['g'].append(f['g']); used.add(bi)
    n = max(1, len(samples))
    tr = [T for T in tr if len(T['t']) >= max(1, min_frac * n)]
    tr.sort(key=lambda T: -sum(g['fw'] for g in T['g']) / len(T['g']))
    return tr[:MAX_FACES]


def _ell_box(e, k=1.0):
    """旋轉橢圓的外接框 [x0,y0,x1,y1]"""
    cx, cy, rx, ry, a = e; rx *= k; ry *= k
    hx = math.sqrt((rx * math.cos(a)) ** 2 + (ry * math.sin(a)) ** 2); hy = math.sqrt((rx * math.sin(a)) ** 2 + (ry * math.cos(a)) ** 2)
    return [cx - hx, cy - hy, cx + hx, cy + hy]


def union_ell(es, ang):
    """一組橢圓（同一臉部位、不同時間）→ 沿 ang 方向蓋住全部的橢圓（每個取 16 點，外接框的內切橢圓等比放大到蓋住最遠的點，再留 2%）"""
    if not es: return None
    pts = []
    for cx, cy, rx, ry, a in es:
        for k in range(16):
            th = k * math.pi / 8; x, y = rx * math.cos(th), ry * math.sin(th)
            pts.append([cx + x * math.cos(a) - y * math.sin(a), cy + x * math.sin(a) + y * math.cos(a)])
    c0 = [sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)]
    q = [_rot(p, c0, -ang) for p in pts]
    x0, x1 = min(p[0] for p in q), max(p[0] for p in q); y0, y1 = min(p[1] for p in q), max(p[1] for p in q)
    c = _rot([(x0 + x1) / 2, (y0 + y1) / 2], c0, ang)
    hx, hy = max((x1 - x0) / 2, 1.0), max((y1 - y0) / 2, 1.0)
    cq = [(x0 + x1) / 2, (y0 + y1) / 2]
    k = max(math.hypot((p[0] - cq[0]) / hx, (p[1] - cq[1]) / hy) for p in q)   # 外接框的內切橢圓 → 等比放大到蓋住最遠的點（只有一個時 k＝1）
    k = max(1.0, k) * 1.02
    return [c[0], c[1], hx * k, hy * k, ang]


def track_geom(T):
    """一條軌跡 → 平滑後的聯集：{fw, face, excl(或 []), moving, n}"""
    ts = T['t']; G = T['g']
    keys = []
    sm = {}
    for nm, get in (('cx', lambda g: g['face'][0]), ('cy', lambda g: g['face'][1]), ('rx', lambda g: g['face'][2]), ('ry', lambda g: g['face'][3]),
                    ('ex', lambda g: g['eye'][0]), ('ey', lambda g: g['eye'][1])):
        sm[nm] = one_euro(ts, [get(g) for g in G])
    angs = sorted(g['face'][4] for g in G); ang = angs[len(angs) // 2]
    faces = [[sm['cx'][i], sm['cy'][i], sm['rx'][i], sm['ry'][i], G[i]['face'][4]] for i in range(len(G))]
    face = union_ell(faces, ang)
    iod = sorted(g['iod'] for g in G)[len(G) // 2]
    fw = sorted(g['fw'] for g in G)[len(G) // 2]
    swing = max(max(sm['ex']) - min(sm['ex']), max(sm['ey']) - min(sm['ey'])) / max(1.0, iod)
    moving = swing >= MOVE_EXCL or any(g.get('boxonly') for g in G)
    excl = []
    if not moving:
        nx = min(len(g['excl']) for g in G)
        for j in range(min(6, nx)):
            excl.append(union_ell([g['excl'][j] for g in G], ang))
    return {'fw': fw, 'iod': iod, 'face': face, 'excl': excl, 'moving': moving, 'swing': round(swing, 3), 'n': len(G)}


def to_tex(e, rot, dw, dh):
    """顯示方向的橢圓 → 貼圖（未旋轉、mpv MAIN 階段）座標。rot＝來源的順時針旋轉中繼資料（90／180／270）。"""
    cx, cy, rx, ry, a = e
    r = int(rot or 0) % 360
    if r == 90: return [cy, dw - cx, rx, ry, a - math.pi / 2]       # 貼圖 (x,y) 顯示時順轉 90：xd = th − y、yd = x
    if r == 270: return [dh - cy, cx, rx, ry, a + math.pi / 2]
    if r == 180: return [dw - cx, dh - cy, rx, ry, a]
    return [cx, cy, rx, ry, a]


# ---------- 抽樣與偵測 ----------
def tools():
    T = common.load_tools()
    FF = T.get('ffmpeg') or 'ffmpeg'; FP = T.get('ffprobe') or 'ffprobe'
    return FF, FP


def probe(FP, path):
    r = subprocess.run([FP, '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height,pix_fmt,color_space,color_range,color_transfer,r_frame_rate:stream_side_data=rotation:stream_tags=rotate',
                        '-of', 'json', path], capture_output=True, timeout=60)
    s = (json.loads(r.stdout.decode('utf-8', 'replace') or '{}').get('streams') or [{}])[0]
    rot = 0
    for sd in s.get('side_data_list') or []:
        if 'rotation' in sd: rot = -int(round(float(sd['rotation'])))
    if not rot and (s.get('tags') or {}).get('rotate'): rot = int((s['tags'] or {})['rotate'])
    rot = rot % 360
    return {'w': int(s.get('width') or 0), 'h': int(s.get('height') or 0), 'rot': rot, 'pix_fmt': s.get('pix_fmt') or '',
            'color_space': s.get('color_space') or '', 'color_range': s.get('color_range') or '', 'color_transfer': s.get('color_transfer') or ''}


def engine():
    """('mediapipe', eng) ／ ('yunet', eng) ／ ('vision', 指令) ／ ('none', None)
    G8：兩平台同一套＝YuNet 臉框＋MediaPipe 特徵點（沒有 mediapipe＝YuNet 自己的 5 點）；Mac 只有在沒 cv2／YuNet 時才退回 Vision。"""
    import face_detect as fd
    yn = fd.yunet_engine(sface=False)                                    # 磨皮不需要 SFace（pubfix1：也不觸發下載）
    if yn:
        yn['mp'] = fd.mp_lm_engine()
        return ('mediapipe' if yn['mp'] else 'yunet'), yn
    vc = fd.vision_cmd()
    if vc: return 'vision', vc
    return 'none', None


def detect(eng, paths):
    """→ {路徑: {w,h,faces:[{box, lm…}]}}"""
    kind, h = eng
    if kind == 'vision':
        env = dict(os.environ, FACE_VISION_LM='1', FACE_VISION_CPU='1')   # gotchas：這台 M5 走 ANE 會先失敗 30 秒才退 CPU；CPU 21ms／張
        r = subprocess.run(h + ['-'], input='\n'.join(paths).encode('utf-8'), capture_output=True, timeout=900, env=env)
        line = (r.stdout.decode('utf-8', 'replace').strip().splitlines() or [''])[-1]
        d = json.loads(line or '{}')
        return {x['path']: x for x in d.get('images', [])}
    if kind in ('yunet', 'mediapipe'):
        import face_detect as fd
        h = dict(h, rec=None)                                            # 磨皮不需要 SFace 特徵
        return fd.run_yunet(h, paths, tempfile.gettempdir())
    return {}


def track_key(path, a, b, kind):
    st = os.stat(path)
    return hashlib.sha1(json.dumps([VER, os.path.abspath(path), st.st_size, int(st.st_mtime), round(a, 3), round(b, 3), kind]).encode()).hexdigest()[:16]


def track_clip(proj, path, a, b, eng=None, FF=None, FP=None, force=False):
    """片段來源範圍 [a,b] 的臉軌跡（快取）。回 {ok, faces:[track_geom…（貼圖座標）], w, h, rot, engine, n, key, skin:{cb…}}"""
    if FF is None: FF, FP = tools()
    eng = eng or engine()
    if eng[0] == 'none': return {'ok': True, 'faces': [], 'engine': 'none', 'note': 'no_engine'}
    d = common.rpath(proj, 'skin'); os.makedirs(d, exist_ok=True)
    key = track_key(path, a, b, eng[0]); cp = os.path.join(d, 'track_%s.json' % key)
    if not force and os.path.exists(cp):
        try: return common.load_json(cp)
        except Exception: pass
    inf = probe(FP, path)
    dur = max(0.05, b - a); step = max(STEP_S, dur / MAX_N)
    tmp = tempfile.mkdtemp(prefix='kskin_')
    try:
        subprocess.run([FF, '-v', 'error', '-y', '-ss', '%.4f' % a, '-i', path, '-t', '%.4f' % dur, '-map', '0:v:0', '-an', '-sn',
                        '-vf', 'fps=1/%.5f:round=near,scale=%d:-2' % (step, WIDTH), '-q:v', '3', os.path.join(tmp, 'f%04d.jpg')], capture_output=True, timeout=900)
        fs = sorted(x for x in os.listdir(tmp) if x.endswith('.jpg'))
        paths = [os.path.join(tmp, x) for x in fs]
        det = detect(eng, paths) if paths else {}
        dw, dh = (inf['h'], inf['w']) if inf['rot'] in (90, 270) else (inf['w'], inf['h'])   # 顯示方向的來源尺寸
        samples = []
        for i, p in enumerate(paths):
            fl = []
            for f in (det.get(p) or {}).get('faces') or []:
                if f.get('score', 1) < 0.5: continue
                g = (geom_vision(f, dw, dh) if eng[0] == 'vision' else geom_yunet(f, dw, dh)) or geom_box(f, dw, dh)   # 沒有特徵點（舊版 face_vision）＝只用臉框
                if g and g['fw'] >= 24: fl.append({'box': f['box'], 'g': g})
            samples.append((round(i * step, 3), fl))
        T = tracks_from_samples(samples)
        faces = []
        for t in T:
            g = track_geom(t)
            g['face'] = to_tex(g['face'], inf['rot'], dw, dh); g['excl'] = [to_tex(e, inf['rot'], dw, dh) for e in g['excl']]
            faces.append(g)
        sk = skin_sample(paths, samples, T, dw, dh) if faces else None
        out = {'ok': True, 'faces': faces, 'w': inf['w'], 'h': inf['h'], 'rot': inf['rot'], 'engine': eng[0], 'n': len(paths), 'key': key, 'skin': sk,
               'a': round(a, 3), 'b': round(b, 3), 'step': step}
        common.save_json(cp, out)
        return out
    finally: shutil.rmtree(tmp, ignore_errors=True)


def _ycc(r, g, b):
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    return y, (b - y) / 1.8556, (r - y) / 1.5748


def skin_sample(paths, samples, T, dw, dh):
    """原型 sampleSkin：臉內（0.7 倍橢圓、扣掉 1.4 倍五官）像素的 Cb／Cr 中位數 ± 2.5·MAD；整段取幾張（同一人用同一組，不逐格變）。"""
    try:
        import numpy as np
        from PIL import Image
    except Exception: return None
    idx = [i for i, (t, fl) in enumerate(samples) if fl]
    if not idx: return None
    pick = [idx[int(k * (len(idx) - 1) / 5)] for k in range(6)] if len(idx) > 6 else idx
    cb, cr, Y = [], [], []
    for i in sorted(set(pick)):
        try:
            im = np.asarray(Image.open(paths[i]).convert('RGB'), dtype=np.float32) / 255.0
        except Exception: continue
        hh, ww = im.shape[:2]; sx, sy = ww / dw, hh / dh
        for f in samples[i][1][:MAX_FACES]:
            g = f['g']; cx, cy, rx, ry, a = g['face']
            cx, cy, rx, ry = cx * sx, cy * sy, rx * sx * 0.7, ry * sy * 0.7
            x0, x1 = int(max(0, cx - rx - ry)), int(min(ww, cx + rx + ry)); y0, y1 = int(max(0, cy - rx - ry)), int(min(hh, cy + rx + ry))
            if x1 - x0 < 4 or y1 - y0 < 4: continue
            yy, xx = np.mgrid[y0:y1:2, x0:x1:2].astype(np.float32)
            def ed(e, k=1.0):
                c, s = math.cos(e[4]), math.sin(e[4]); dx, dy = xx - e[0] * sx, yy - e[1] * sy
                return np.hypot((c * dx + s * dy) / max(1e-3, e[2] * sx * k), (-s * dx + c * dy) / max(1e-3, e[3] * sy * k))
            m = ed([g['face'][0], g['face'][1], g['face'][2] * 0.7, g['face'][3] * 0.7, a]) <= 1
            for e in g['excl']: m &= ed(e, 1.4) >= 1
            px = im[y0:y1:2, x0:x1:2][m]
            if not len(px): continue
            y, b_, r_ = _ycc(px[:, 0], px[:, 1], px[:, 2])
            ok = (y > 0.08) & (y < 0.97)
            Y.append(y[ok]); cb.append(b_[ok]); cr.append(r_[ok])
    if not cb: return None
    cb, cr = np.concatenate(cb), np.concatenate(cr)
    if len(cb) < 30: return None
    mcb, mcr = float(np.median(cb)), float(np.median(cr))
    madb, madr = float(np.median(np.abs(cb - mcb))) * 1.4826, float(np.median(np.abs(cr - mcr))) * 1.4826
    return {'cb': round(mcb, 4), 'cr': round(mcr, 4), 'rcb': round(max(0.02, 2.5 * madb), 4), 'rcr': round(max(0.02, 2.5 * madr), 4), 'px': int(len(cb))}


# ---------- 片段 → 列 ----------
def row_values(P, tr):
    """clip_params＋軌跡 → ROWP 的值（dict）＋臉列表。沒臉＝None。"""
    if not P or not tr or not tr.get('faces'): return None
    fw = max(f['fw'] for f in tr['faces'])
    v = dict(P)
    v['sigma'] = min(16.0, max(0.6, SIGMA_COEF * fw)); v['blem_sigma'] = min(12.0, max(0.6, BLEM_COEF * fw))
    sk = tr.get('skin') or {'cb': -0.06, 'cr': 0.08, 'rcb': 0.07, 'rcr': 0.07}
    v.update(skin_cb=sk['cb'], skin_cr=sk['cr'], skin_rcb=sk['rcb'], skin_rcr=sk['rcr'])
    v.setdefault('skin_mode', 0)
    for k, d in (('skin_hue', 22.0), ('skin_hue_r', 18.0), ('skin_sat', 0.4), ('skin_sat_r', 0.22), ('skin_lum', 0.55), ('skin_lum_r', 0.35), ('skin_lat', 0.0)): v.setdefault(k, d)
    v['excl_on'] = 1 if any(f['excl'] for f in tr['faces']) else 0
    v['on'] = 1
    return v


def faces_hex(rows):
    """rows：[(值 dict, 軌跡)…]（None＝這列不處理）→ SKL_FACES 十六進位（rgba32f，TEX_W × 4·列數）"""
    import struct
    n = max(1, len(rows)); buf = [0.0] * (TEX_W * 4 * 4 * n)
    def put(col, row, vec):
        o = (row * TEX_W + col) * 4
        for i, x in enumerate(vec): buf[o + i] = float(x)
    for r, rv in enumerate(rows):
        if not rv: continue
        v, tr = rv
        for fi, f in enumerate(tr['faces'][:MAX_FACES]):
            row = r * 4 + fi
            put(0, row, f['face'][:4]); put(1, row, [f['face'][4], tr['w'], tr['h'], 1.0])
            for j, e in enumerate((f['excl'] or [])[:6]): put(2 + j, row, e[:4])
        for k, (col, ro, comp) in ROWP.items():
            o = ((r * 4 + ro) * TEX_W + col) * 4 + comp
            buf[o] = float(v.get(k, 0.0))
    return struct.pack('<%df' % len(buf), *buf).hex(), n


def build_glsl(rows, glob=None):
    """rows → 可載入 mpv 的 shader 文字（原型 tools/build_shader.mjs 的 Python 版）"""
    t = open(TMPL, encoding='utf-8').read()
    a, b = t.index('//@COMMON_BEGIN'), t.index('//@COMMON_END')
    common_s = t[t.index('\n', a) + 1:b].rstrip()
    t = t[:a] + t[t.index('\n', b) + 1:]
    s0, s1 = t.index('//@COMPOSITE_BEGIN\n'), t.index('//@COMPOSITE_END\n') + len('//@COMPOSITE_END\n')
    body = t[s0:s1].replace('//@COMPOSITE_BEGIN\n', '').replace('//@COMPOSITE_END\n', '')
    v0 = body.replace('//@BLEM_HDR', '//!WHEN blemish 0 = sk_row 1 + * HOOKED.w 15 > * HOOKED.h 15 > *').replace('//@BLEM_DEF', '#define HAS_BLEM 0')
    v1 = body.replace('//@BLEM_HDR', '//!BIND SKL_BLM\n//!WHEN blemish 0 > sk_row 1 + * HOOKED.w 15 > * HOOKED.h 15 > *').replace('//@BLEM_DEF', '#define HAS_BLEM 1').replace('skinlab 合成：', 'skinlab 合成（含瑕疵修補）：')
    t = t[:s0] + v0 + '\n' + v1 + t[s1:]
    hx, n = faces_hex(rows)
    t = t.replace('//@FACES', '\n'.join(['//!TEXTURE SKL_FACES', '//!SIZE %d %d' % (TEX_W, 4 * n), '//!FORMAT rgba32f', '//!FILTER NEAREST', hx]))
    t = t.replace('//@COMMON', common_s)
    g = dict(GLOBALS); g.update(glob or {})
    g['blemish'] = 1.0 if any(rv for rv in rows) else 0.0   # sk100：有任何磨皮片段就建瑕疵 pass（開關修瑕疵走即時 sk_lb，不必重產 shader）
    import re
    def rep(m):
        head, name = m.group(1), m.group(2)
        if name not in g: return m.group(0)
        isint = re.search(r'//!TYPE (DYNAMIC )?int', head)
        v = g[name]
        return head + (str(int(round(v))) if isint else ('%.6g' % float(v) if '.' in ('%.6g' % float(v)) or 'e' in ('%.6g' % float(v)) else '%.1f' % float(v)))
    t = re.sub(r'(//!PARAM (\w+)\n(?://!.*\n)*)([^\n]*)', rep, t)
    return t


# ---------- numpy 參考實作（輸出用；逐 pass 對照 skin.tmpl.glsl） ----------
def _np():
    import numpy as np
    return np


def _interp(a, axis, u):
    """沿 axis 在連續座標 u（像素中心＝j+0.5）做線性內插，邊界夾住（＝GPU 雙線性取樣 clamp-to-edge）。一般情況（少用）"""
    np = _np()
    n = a.shape[axis]; f = np.asarray(u, dtype=np.float32) - 0.5
    i0 = np.floor(f); t = (f - i0).astype(np.float32); i0 = i0.astype(np.int64)
    a0 = np.take(a, np.clip(i0, 0, n - 1), axis=axis); a1 = np.take(a, np.clip(i0 + 1, 0, n - 1), axis=axis)
    sh = [1] * a.ndim; sh[axis] = -1; t = t.reshape(sh)
    return a0 * (1 - t) + a1 * t


def _pad(a, axis, m):
    np = _np(); pw = [(0, 0)] * a.ndim; pw[axis] = (m, m)
    return np.pad(a, pw, mode='edge')


def _sl(a, axis, start, n, step):
    ix = [slice(None)] * a.ndim; ix[axis] = slice(start, start + (n - 1) * step + 1, step); return a[tuple(ix)]


def _lerp_aff(ap, m, axis, out_n, step, c):
    """ap＝已在 axis 兩端各補 m 格（edge）的陣列；取 u_k = k·step + c（step 為整數）的線性內插（切片，不用 fancy index）"""
    f = c - 0.5; fl = math.floor(f); t = f - fl
    a0 = _sl(ap, axis, fl + m, out_n, step)
    if t < 1e-7: return a0
    a1 = _sl(ap, axis, fl + 1 + m, out_n, step)
    return a0 * (1.0 - t) + a1 * t


def _taps_conv(a, axis, out_n, scale, xs, ws):
    """Σ_i ws_i · lerp(a, u_k + xs_i)，u_k=(k+0.5)·scale（scale 整數）。把每個 tap 的線性內插合併成整數位移的等效核，
    scipy.ndimage.correlate1d（C）一次算完再抽樣；沒有 scipy 就逐 tap 切片。"""
    np = _np(); sc = int(round(scale)); K = {}
    for x, w in zip(xs, ws):
        o = 0.5 * sc - 0.5 + x; fl = math.floor(o); t = o - fl
        K[fl] = K.get(fl, 0.0) + w * (1.0 - t)
        if t > 1e-7: K[fl + 1] = K.get(fl + 1, 0.0) + w * t
    try:
        from scipy.ndimage import correlate1d
    except Exception: correlate1d = None
    if correlate1d is not None:
        D = max(abs(min(K)), abs(max(K))); W = np.zeros(2 * D + 1, np.float32)
        for d, w in K.items(): W[D + d] = w
        c = correlate1d(a, W, axis=axis, mode='nearest')
        return _sl(c, axis, 0, out_n, sc) if sc != 1 else c
    m = max(abs(min(K)), abs(max(K))) + 2; ap = _pad(a, axis, m); acc = None
    for d, w in K.items():
        v = _sl(ap, axis, m + d, out_n, sc) * w; acc = v if acc is None else acc + v
    return acc


def _gconv(a, axis, out_n, scale, s, st_div, xs_unit=1.0):
    """GLSL 的可分離高斯 pass：輸出第 k 格中心在輸入座標 u=(k+0.5)·scale，取樣 u + x·xs_unit（x＝i·st，|x|≤R），權重 exp(-x²/2s²) 正規化。scale 為整數。"""
    R = math.ceil(3.0 * s); st = max(1.0, R / st_div); n = int(math.ceil(R / st))
    xs = [i * st * xs_unit for i in range(-n, n + 1)]; ws = [math.exp(-0.5 * (i * st) ** 2 / (s * s)) for i in range(-n, n + 1)]
    tot = sum(ws); ws = [w / tot for w in ws]
    return _taps_conv(a, axis, out_n, scale, xs, ws)


def _shift(a, dx, dy):
    """HOOKED_texOff 類：整張陣列在 (dx,dy) 像素位移處的雙線性取樣"""
    m = int(math.ceil(max(abs(dx), abs(dy)))) + 2
    a = _lerp_aff(_pad(a, 1, m), m, 1, a.shape[1], 1, 0.5 + dx)
    return _lerp_aff(_pad(a, 0, m), m, 0, a.shape[0], 1, 0.5 + dy)


def _up(a, k, out_h, out_w):
    """低解析度 → 全解析度雙線性（輸出第 i 格取 u=(i+0.5)/k；k 為整數，用相位切片）"""
    np = _np()
    def ax(a, axis, out_n):
        ap = _pad(a, axis, 2); sh = list(a.shape); sh[axis] = out_n; out = np.empty(sh, a.dtype)
        for p in range(k):
            nj = len(range(p, out_n, k))
            if nj <= 0: continue
            v = _lerp_aff(ap, 2, axis, nj, 1, (p + 0.5) / k)
            ix = [slice(None)] * a.ndim; ix[axis] = slice(p, out_n, k); out[tuple(ix)] = v
        return out
    return ax(ax(a, 0, out_h), 1, out_w)


def _up_sub(a, k, sub):
    """_up 的框內版：sub＝(x0,y0,w,h)（全解析度、8 的倍數）"""
    x0, y0, w, h = sub; ly0, lx0 = y0 // k, x0 // k
    ly1, lx1 = (y0 + h) // k, (x0 + w) // k
    py0, px0 = max(0, ly0 - 1), max(0, lx0 - 1)
    a2 = a[py0:min(a.shape[0], ly1 + 1), px0:min(a.shape[1], lx1 + 1)]
    # a2 的第 0 格在全解析度的 py0*k；切出來的邊界若不是原本的邊界，_up 的夾邊只影響最外 1 格（多切了 1 格，裁掉）
    full = _up(a2, k, a2.shape[0] * k, a2.shape[1] * k)
    return full[(y0 - py0 * k):(y0 - py0 * k) + h, (x0 - px0 * k):(x0 - px0 * k) + w]


def _sample_pts(a, px, py):
    """a（H×W×C）在點 (px,py)（像素座標，中心 j+0.5）的雙線性取樣，點數少時用"""
    np = _np(); H_, W_ = a.shape[:2]
    fx, fy = px - 0.5, py - 0.5; x0, y0 = np.floor(fx).astype(np.int64), np.floor(fy).astype(np.int64)
    tx, ty = (fx - x0)[:, None], (fy - y0)[:, None]
    X0, X1 = np.clip(x0, 0, W_ - 1), np.clip(x0 + 1, 0, W_ - 1); Y0, Y1 = np.clip(y0, 0, H_ - 1), np.clip(y0 + 1, 0, H_ - 1)
    return (a[Y0, X0] * (1 - tx) + a[Y0, X1] * tx) * (1 - ty) + (a[Y1, X0] * (1 - tx) + a[Y1, X1] * tx) * ty


def _box2(a):
    """2×2 平均（GPU 在 1/2 解析度格心取全解析度＝雙線性取到四格平均）"""
    h, w = a.shape[0] // 2 * 2, a.shape[1] // 2 * 2; a = a[:h, :w]
    return 0.25 * (a[0::2, 0::2] + a[1::2, 0::2] + a[0::2, 1::2] + a[1::2, 1::2])


def _smooth(e0, e1, x):
    np = _np(); t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0); return t * t * (3 - 2 * t)


def _luma(c): return 0.2126 * c[..., 0] + 0.7152 * c[..., 1] + 0.0722 * c[..., 2]


def _ellD(px, py, e, ang):
    np = _np(); c, s = math.cos(ang), math.sin(ang); dx, dy = px - e[0], py - e[1]
    return np.hypot((c * dx + s * dy) / max(e[2], 1e-3), (-s * dx + c * dy) / max(e[3], 1e-3))


def roi_rect(tr, v, W, H):
    """這組臉在貼圖上要處理的範圍（8 的倍數）：會變的只有臉橢圓（聯集）裡面 → 外接框＋各層濾波半徑（G3、勻化、瑕疵鄰居）"""
    x0, y0, x1, y1 = W, H, 0, 0
    for f in tr['faces']:
        b = _ell_box(f['face'])
        x0, y0, x1, y1 = min(x0, b[0]), min(y0, b[1]), max(x1, b[2]), max(y1, b[3])
    m = 3.0 * v['sigma'] * GLOBALS['band_large'] + 3.0 * v['sigma'] * GLOBALS['tone_scale'] + 2.5 * v['blem_sigma'] + 24
    x0 = max(0, int(math.floor((x0 - m) / 8)) * 8); y0 = max(0, int(math.floor((y0 - m) / 8)) * 8)
    x1 = min(W // 8 * 8, int(math.ceil((x1 + m) / 8)) * 8); y1 = min(H // 8 * 8, int(math.ceil((y1 + m) / 8)) * 8)
    if x1 - x0 < 16 or y1 - y0 < 16: return None
    return [x0, y0, x1 - x0, y1 - y0]


def _geo(x0, y0, Ww, Hh, v, tr, G):
    """幾何遮罩（同一段每格一樣，只算一次）：低解析度 region×roi、全解析度 roi、臉橢圓（銳利用）"""
    np = _np(); faces = tr['faces'][:MAX_FACES]; sig, bsig = v['sigma'], v['blem_sigma']
    pad = 6.0 * max(sig, bsig) + 8.0
    def region(px, py):
        m = np.zeros(np.broadcast(px, py).shape, np.float32)
        for f in faces:
            a = f['face'][4]
            w = 1.0 - _smooth(1.0 - G['face_feather'], 1.0, _ellD(px, py, f['face'], a))
            if v.get('excl_on') and f['excl']:
                for e in f['excl']: w = w * _smooth(1.0, 1.0 + G['excl_feather'], _ellD(px, py, e, a))
            m = np.maximum(m, w)
        return m
    def roi(px, py):
        r = np.zeros(np.broadcast(px, py).shape, bool)
        for f in faces:
            e = list(f['face']); e[2] = e[2] * 1.3 + pad; e[3] = e[3] * 1.3 + pad
            r |= _ellD(px, py, e, f['face'][4]) < 1.0
        return r
    lx = x0 + np.arange(Ww // 2, dtype=np.float32) * 2 + 1.0; ly = y0 + np.arange(Hh // 2, dtype=np.float32) * 2 + 1.0
    LX, LY = np.meshgrid(lx, ly)
    fx = x0 + np.arange(Ww, dtype=np.float32) + 0.5; fy = y0 + np.arange(Hh, dtype=np.float32) + 0.5
    FX, FY = np.meshgrid(fx, fy)
    fr = np.zeros((Hh, Ww), np.float32)
    for f in faces: fr = np.maximum(fr, 1.0 - _smooth(1.0 - G['face_feather'], 1.0, _ellD(FX, FY, f['face'], f['face'][4])))
    inr = roi(FX, FY)
    ys, xs = np.nonzero((fr > 0) & inr)                                   # 會變的只有臉橢圓（聯集）裡面：全解析度合成只算這個框
    if len(xs):
        sx0, sy0 = max(0, (int(xs.min()) - 4) // 8 * 8), max(0, (int(ys.min()) - 4) // 8 * 8)
        sx1, sy1 = min(Ww, (int(xs.max()) + 12) // 8 * 8), min(Hh, (int(ys.max()) + 12) // 8 * 8)
    else: sx0 = sy0 = 0; sx1, sy1 = 8, 8
    sub = (sx0, sy0, sx1 - sx0, sy1 - sy0)
    sl = (slice(sy0, sy1), slice(sx0, sx1))
    return {'lowgeo': (region(LX, LY) * roi(LX, LY)).astype(np.float32), 'inr': inr[sl], 'fr': fr[sl], 'sub': sub}


def _gk(a, axis, s, n):
    """整數格距的高斯（瑕疵 DoG 用；核半徑 n 由較大的 σ 決定，兩個 σ 共用同一個 n＝GLSL）"""
    ws = [math.exp(-0.5 * i * i / (s * s)) for i in range(-n, n + 1)]; tot = sum(ws)
    return _taps_conv(a, axis, a.shape[axis], 1.0, [float(i) for i in range(-n, n + 1)], [w / tot for w in ws])


def process_roi(I, x0, y0, v, tr, g=None, cache=None, full=False):
    """I：ROI 的 RGB（float32 0～1，H×W×3），左上在貼圖 (x0,y0)（8 的倍數）。回 (out, roi 遮罩)。
    逐 pass 照 skin.tmpl.glsl（lowres=2、algo A）。cache：同一段共用的幾何遮罩（dict，第一次呼叫填）。
    回 (框內結果, sub＝(x,y,w,h) ROI 內座標)；full＝True 回 (整個 ROI 結果, roi 遮罩)（測試用）。"""
    np = _np(); G = dict(GLOBALS); G.update(g or {})
    Hh, Ww = I.shape[:2]
    amount, sig, bsig = v['amount'], v['sigma'], v['blem_sigma']
    if cache is None: cache = {}
    if 'geo' not in cache: cache['geo'] = _geo(x0, y0, Ww, Hh, v, tr, G)
    geo = cache['geo']

    def skin_mask(c):
        lat = max(1.0 + v.get('skin_lat', 0.0), 0.05)
        y = _luma(c); cb = (c[..., 2] - y) / 1.8556; cr = (c[..., 0] - y) / 1.5748
        if v.get('skin_mode') == 1:
            mx, mn = c.max(-1), c.min(-1); d = mx - mn
            r_, g_, b_ = c[..., 0], c[..., 1], c[..., 2]
            dd = np.maximum(d, 1e-5)
            h = np.where(mx == r_, np.mod((g_ - b_) / dd, 6.0), np.where(mx == g_, (b_ - r_) / dd + 2.0, (r_ - g_) / dd + 4.0))
            h = np.where(d > 1e-5, h, 0.0) * 60.0; sat = np.where(mx > 1e-5, d / np.maximum(mx, 1e-5), 0.0)
            sb = lambda dv, r: 1.0 - _smooth(r, r * (1.0 + max(G['skin_feather'], 1e-3)), dv)
            dh = np.abs(np.mod(h - v['skin_hue'] + 540.0, 360.0) - 180.0)
            return sb(dh, v['skin_hue_r'] * lat) * sb(np.abs(sat - v['skin_sat']), v['skin_sat_r'] * lat) * sb(np.abs(y - v['skin_lum']), v['skin_lum_r'] * lat)
        dc = np.hypot((cb - v['skin_cb']) / (v['skin_rcb'] * lat), (cr - v['skin_cr']) / (v['skin_rcr'] * lat))
        wc = 1.0 - _smooth(1.0, 1.0 + G['skin_feather'], dc)
        wl = _smooth(G['luma_lo'] - 0.08, G['luma_lo'], y) * (1.0 - _smooth(G['luma_hi'], G['luma_hi'] + 0.03, y))
        return wc * wl

    # ---- A 高斯 低頻（1/2 解析度；在低解析度格心取全解析度＝2×2 平均） ----
    B = _box2(I)
    s = max(sig / 2.0, 0.4)
    L = _gconv(_gconv(B, 1, B.shape[1], 1.0, s, 24.0), 0, B.shape[0], 1.0, s, 24.0)
    La = (skin_mask(L) * geo['lowgeo']).astype(np.float32)
    LOW = np.concatenate([L, La[..., None]], -1)                      # rgba
    # ---- 膚色勻化（1/4，遮罩加權正規化卷積；步長以全解析度像素計） ----
    s_t = max(sig, 0.3) * G['tone_scale']; st = 3.0 * s_t / 12.0
    xs = [i * st for i in range(-12, 13)]; ws = [math.exp(-0.5 * x * x / (s_t * s_t)) for x in xs]; tot = sum(ws); ws = [w / tot for w in ws]
    mq = LOW[..., 3:4] + 1e-4; Q = np.concatenate([LOW[..., :3] * mq, mq], -1)   # 預乘遮罩（GLSL 在取樣後才乘；只差在遮罩邊緣的二階小量）
    Qy = _lerp_aff(_pad(Q, 0, 2), 2, 0, LOW.shape[0] // 2, 2, 1.0)
    TH = _taps_conv(Qy, 1, LOW.shape[1] // 2, 2.0, [x / 2.0 for x in xs], ws)
    TONE = _taps_conv(TH, 0, TH.shape[0], 1.0, [x / 4.0 for x in xs], ws)
    # ---- 分頻 G2（1/4）、G3（1/8） ----
    s2 = max(max(sig, 0.3) * math.sqrt(G['band_med'] ** 2 - 1.0) / 2.0, 0.3)
    G2 = _gconv(_gconv(L, 1, L.shape[1] // 2, 2.0, s2, 12.0), 0, L.shape[0] // 2, 2.0, s2, 12.0)
    s3 = max(max(sig, 0.3) * math.sqrt(max(G['band_large'] ** 2 - G['band_med'] ** 2, 1.0)) / 4.0, 0.3)
    G3 = _gconv(_gconv(G2, 1, G2.shape[1] // 2, 2.0, s3, 12.0), 0, G2.shape[0] // 2, 2.0, s3, 12.0)
    # ---- 合成（全解析度；只算臉橢圓聯集的框 sub，框外＝原圖） ----
    sx0, sy0, sw, sh = geo['sub']; sl = (slice(sy0, sy0 + sh), slice(sx0, sx0 + sw)); sub = geo['sub']; inr = geo['inr']
    ex0, ey0 = max(0, sx0 - 8), max(0, sy0 - 8); ex1, ey1 = min(Ww, sx0 + sw + 8), min(Hh, sy0 + sh + 8)   # 外擴 8 格（位移取樣要鄰居）
    esub = (ex0, ey0, ex1 - ex0, ey1 - ey0); cut = (slice(sy0 - ey0, sy0 - ey0 + sh), slice(sx0 - ex0, sx0 - ex0 + sw))
    L4 = _up_sub(LOW, 2, sub); Lu = L4[..., :3]; m = L4[..., 3]
    I0 = I[sl]; Ic = I0
    if v.get('blemish', 0) > 0 and G['blemish'] > 0:
        s1 = max(bsig / 2.0, 0.4); s2b = 3.0 * s1; n = int(math.ceil(3.0 * s2b))
        Yl = _luma(B); D = np.stack([Yl, (B[..., 0] - Yl) / 1.5748], -1)
        d1 = _gk(_gk(D, 1, s1, n), 0, s1, n); d2 = _gk(_gk(D, 1, s2b, n), 0, s2b, n)
        Dd = _up_sub(np.concatenate([d1, d2], -1), 2, sub)               # (Y1, Cr1, Y2, Cr2)
        resp = (Dd[..., 2] - Dd[..., 0]) + 0.6 * (Dd[..., 1] - Dd[..., 3])
        mb = _smooth(G['blem_thr'], 2.0 * G['blem_thr'], resp) * m * v['blemish'] * min(1.0, amount * 4.0)
        mb = np.where(inr, mb, 0.0)
        py, px = np.nonzero(mb > 0)
        if len(px):
            rr = 2.5 * bsig + 1.0; fx = (px + sx0).astype(np.float32) + 0.5; fy = (py + sy0).astype(np.float32) + 0.5
            ring = [_sample_pts(I, fx + rr * math.cos(k * 0.785398), fy + rr * math.sin(k * 0.785398)) for k in range(8)]
            ly_ = [_luma(r) for r in ring]; ym = sum(ly_) / 8.0; d0 = Dd[py, px, 0]
            cnt = sum((y_ >= d0 + 0.5 * G['blem_thr']).astype(np.float32) for y_ in ly_)
            mbp = mb[py, px] * _smooth(6.5, 7.8, cnt)
            wv = [(y_ >= ym - 0.004).astype(np.float32) for y_ in ly_]; wsum = sum(wv)
            med = sum(r * w_[:, None] for r, w_ in zip(ring, wv)) / np.maximum(wsum, 1.0)[:, None]
            Ic = I0.copy(); Lu = Lu.copy()
            Ic[py, px] += (med - Ic[py, px]) * mbp[:, None]
            Lu[py, px] += (med - Lu[py, px]) * mbp[:, None]
    G2u = _up_sub(G2, 4, sub); G3u = _up_sub(G3, 8, sub); T4 = _up_sub(TONE, 4, sub)
    T = np.where(T4[..., 3:4] > 1e-3, T4[..., :3] / np.maximum(T4[..., 3:4], 1e-6), Lu)
    Df, Dm, Dl = Ic - Lu, Lu - G2u, G2u - G3u
    se = max(sig, 0.5); Lf = _up_sub(_luma(LOW[..., :3]), 2, esub)
    gx = (_shift(Lf, se, 0) - _shift(Lf, -se, 0))[cut]; gy = (_shift(Lf, 0, se) - _shift(Lf, 0, -se))[cut]
    e = _smooth(0.5 * G['edge_thr'], 1.5 * G['edge_thr'], np.hypot(gx, gy)) * v['edge_protect']
    ae = amount * (1.0 - e)
    gate = lambda Dx: 1.0 - _smooth(v['d_thr'], 2.0 * v['d_thr'], np.abs(_luma(Dx)))
    wf = (1.0 - ae * v['d_fine'] * gate(Df))[..., None]; wm = (1.0 - ae * v['d_med'] * gate(Dm))[..., None]; wl = (1.0 - ae * v['d_large'] * gate(Dl))[..., None]
    low = G3u + wl * Dl + wm * Dm
    yl = np.stack(_ycc(low[..., 0], low[..., 1], low[..., 2]), -1); yt = np.stack(_ycc(T[..., 0], T[..., 1], T[..., 2]), -1)
    tt = v['tone'] * amount
    ym_ = yl[..., 0] + (yt[..., 0] - yl[..., 0]) * tt * v['tone_luma']; cbm = yl[..., 1] + (yt[..., 1] - yl[..., 1]) * tt; crm = yl[..., 2] + (yt[..., 2] - yl[..., 2]) * tt
    r_ = ym_ + 1.5748 * crm; b_ = ym_ + 1.8556 * cbm; g_ = (ym_ - 0.2126 * r_ - 0.0722 * b_) / 0.7152
    sm = np.stack([r_, g_, b_], -1) + wf * Df
    o = np.clip(Ic + (sm - Ic) * m[..., None], 0.0, 1.0)
    if v.get('enh_sharp', 0) > 0 or v.get('enh_soft', 0) > 0:
        if v.get('enh_sharp', 0) > 0:
            Ie = I[ey0:ey1, ex0:ex1]
            tx = 0.5 * (_shift(Ie, -0.5, 0) + _shift(Ie, 0.5, 0)); bl = (0.5 * (_shift(tx, 0, -0.5) + _shift(tx, 0, 0.5)))[cut]   # 4 個 ±0.5 雙線性取樣＝3×3 帳篷
            o = o + v['enh_sharp'] * 2.0 * (geo['fr'] * (1.0 - m))[..., None] * (Ic - bl)
        if v.get('enh_soft', 0) > 0:
            sf = v['enh_soft']; scr = 1.0 - (1.0 - o) * (1.0 - G2u)
            o2 = (o + (scr - o) * 0.6) * (1.0 - 0.15 * sf) + 0.15 * sf * G2u
            o = o + (o2 - o) * (sf * m)[..., None]
        o = np.clip(o, 0.0, 1.0)
    o = np.where(inr[..., None], o, I0).astype(np.float32)
    if full:
        out = I.copy(); out[sl] = o; rr_ = np.zeros((Hh, Ww), bool); rr_[sl] = inr
        return out, rr_
    return o, sub


# ---------- 輸出：片段的臉部範圍先做好（reel_render 用） ----------
def ov_format(pix_fmt):
    """overlay 的 format（跟來源同一族，臉部以外逐位元不變）"""
    p = pix_fmt or ''
    hb = any(x in p for x in ('10', '12', '16'))
    if '444' in p: return 'yuv444p10' if hb else 'yuv444'
    if '422' in p or p in ('p210', 'p216'): return 'yuv422p10' if hb else 'yuv422'
    if '420' in p or p in ('nv12', 'p010', 'p016'): return 'yuv420p10' if hb else 'yuv420'
    return 'auto'


def src_matrix(inf):
    cs = inf.get('color_space') or ''
    m = 'bt709' if cs == 'bt709' else 'bt601' if cs in ('bt470bg', 'smpte170m', 'bt601') else 'bt2020' if cs.startswith('bt2020') else ('bt709' if (inf.get('h', 0) >= 720 or inf.get('w', 0) >= 1280) else 'bt601')
    rg = 'pc' if inf.get('color_range') == 'pc' or (inf.get('pix_fmt') or '').startswith('yuvj') else 'tv'
    return m, rg


class SegJob:
    """一個片段的磨皮輸出工作（reel_render 用）：ffmpeg 解來源臉部範圍 → process_roi → 把框內結果（gbrap16le，alpha＝有變的像素）
    從管線餵給該段 ffmpeg 的第二個輸入，overlay 在 HDR→709／構圖之前（＝監視器 MAIN 階段）。不寫中間檔。"""
    PIX = 'gbrap16le'

    def __init__(self, FF, path, a, dur, inf, rc, v, tr, fr):
        self.FF, self.path, self.a, self.dur, self.inf, self.rc, self.v, self.tr, self.fr = FF, path, a, dur, inf, rc, v, tr, fr
        np = _np(); x, y, w, h = rc
        G = dict(GLOBALS); self.cache = {'geo': _geo(x, y, w, h, v, tr, G)}
        sx, sy, sw, sh = self.cache['geo']['sub']
        self.x, self.y, self.w, self.h = x + sx, y + sy, sw, sh                # 疊回原畫面的位置與大小（來源像素）
        self.fmt = ov_format(inf['pix_fmt']); self.mat = src_matrix(inf); self.frames = 0; self.secs = 0.0; self.err = ''

    def args(self):
        """該段 ffmpeg 的輸入參數（接在既有輸入後面）"""
        return ['-f', 'rawvideo', '-pix_fmt', self.PIX, '-s', '%dx%d' % (self.w, self.h), '-framerate', self.fr, '-i', 'pipe:0']

    def filt(self, src, idx, out):
        """把第 idx 個輸入（這個工作）疊到 src 上 → out（filter_complex 片段）。
        src 是 ffmpeg 自動轉正後的畫面（顯示方向）；臉部框是貼圖方向（-noautorotate）→ 有旋轉中繼資料時把框轉到顯示方向再疊。"""
        m, rg = self.mat; W, H = self.inf['w'], self.inf['h']; r = int(self.inf.get('rot') or 0) % 360
        x, y, w, h = self.x, self.y, self.w, self.h; tf = ''
        fmt = self.fmt if (r in (0, 180) or '420' in self.fmt) else ('yuv444p10' if '10' in self.fmt else 'yuv444')   # 4:2:2 轉 90／270 後色度方向變了（不再是 4:2:2）：用 4:4:4 疊；4:2:0 轉向後還是 4:2:0，照原格式（臉外逐位元不變）
        if r == 90: x, y, tf = H - (self.y + h), self.x, 'transpose=clock,'          # 貼圖順轉 90 顯示：xd = H − y、yd = x
        elif r == 270: x, y, tf = self.y, W - (self.x + w), 'transpose=cclock,'
        elif r == 180: x, y, tf = W - (self.x + w), H - (self.y + h), 'hflip,vflip,'
        return ('[%s]setpts=PTS-STARTPTS[skm];[%d:v:0]setpts=PTS-STARTPTS,%sscale=out_color_matrix=%s:out_range=%s,format=yuva444p10le[sko];'
                '[skm][sko]overlay=x=%d:y=%d:format=%s:eof_action=pass[%s]') % (src, idx, tf, m, rg, x, y, fmt, out)

    def feed(self, wr):
        """解碼＋處理＋寫進 wr（ffmpeg 的 stdin）；寫完關掉。在執行緒裡跑。"""
        np = _np(); import concurrent.futures as cf
        x, y, w, h = self.rc; m, rg = self.mat; t0 = time.time()
        dec = subprocess.Popen([self.FF, '-v', 'error', '-noautorotate', '-ss', '%.6f' % self.a, '-t', '%.6f' % self.dur, '-i', self.path, '-map', '0:v:0', '-an', '-sn',
                                '-vf', 'crop=%d:%d:%d:%d,scale=in_color_matrix=%s:in_range=%s,format=gbrpf32le' % (w, h, x, y, m, rg), '-f', 'rawvideo', 'pipe:1'],
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        fsz = w * h * 3 * 4; cache = self.cache; v, tr = self.v, self.tr
        def work(buf):
            pl = np.frombuffer(buf, np.float32).reshape(3, h, w)
            I = np.ascontiguousarray(np.stack([pl[2], pl[0], pl[1]], -1))
            o, sub = process_roi(I, x, y, v, tr, cache=cache)
            sx, sy, sw, sh = sub; I0 = I[sy:sy + sh, sx:sx + sw]
            ch = np.abs(o - I0).max(-1) > (0.25 / 1023.0)               # alpha：有變的像素才蓋回去（其餘原畫面逐位元不動）
            q = np.empty((4, sh, sw), np.uint16)
            q[0], q[1], q[2] = [np.clip(o[..., c] * 65535.0 + 0.5, 0, 65535) for c in (1, 2, 0)]
            q[3] = np.where(ch, 65535, 0)
            return q.tobytes()
        try:
            with cf.ThreadPoolExecutor(NW) as ex:
                q = []
                while True:
                    buf = dec.stdout.read(fsz); eof = not buf or len(buf) < fsz
                    if not eof: q.append(ex.submit(work, buf))
                    while q and (len(q) >= NW + 1 or eof):
                        wr.write(q.pop(0).result()); self.frames += 1
                    if eof: break
        except BrokenPipeError: pass                                        # ffmpeg 依格數先收尾（來源多給了 0.5 秒）＝正常
        except OSError as e: self.err = str(e)
        except Exception as e: self.err = repr(e)
        finally:
            try: wr.close()
            except Exception: pass
            try: dec.kill()
            except Exception: pass
            self.secs = time.time() - t0


def seg_job(proj, it, path, a, dur, FF=None, FP=None):
    """reel_render 每段呼叫：這個片段有開磨皮且找得到臉 → SegJob；沒開／沒臉＝None。a、dur＝該段來源輸入的 -ss／-t（要一樣才對得上格）。"""
    P = clip_params(it.get('skin'))
    if not P: return None
    if FF is None: FF, FP = tools()
    tr = track_clip(proj, path, float(it.get('in_s') or 0), float(it.get('out_s') or 0), FF=FF, FP=FP)
    v = row_values(P, tr)
    if not v: return None
    inf = probe(FP, path)
    if not inf['w'] or not inf['h']: return None
    rc = roi_rect(tr, v, inf['w'], inf['h'])
    if not rc: return None
    r = subprocess.run([FP, '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=r_frame_rate', '-of', 'csv=p=0', path], capture_output=True, timeout=60)
    import re
    mt = re.search(r'(\d+)/(\d+)', r.stdout.decode()); fr = '%s/%s' % mt.groups() if mt and int(mt.group(2)) else '30/1'   # 有旋轉資料時 csv 尾端多一個逗號
    return SegJob(FF, path, a, dur, inf, rc, v, tr, fr)


def job_sig(proj, it, path):
    """段快取鍵用：磨皮設定＋軌跡鍵（沒開＝None）"""
    P = clip_params(it.get('skin'))
    if not P: return None
    return [VER, {k: round(float(P[k]), 5) if isinstance(P[k], (int, float)) else P[k] for k in sorted(P)}, round(float(it.get('in_s') or 0), 3), round(float(it.get('out_s') or 0), 3)]


# ---------- 監視器：整個故事一份 shader ----------
def prepare(proj, only=None, force=False, progress=True):
    """有開磨皮（或 only 指定）的片段算軌跡；產 shader。回 dict（見檔頭）"""
    t0 = time.time()
    story = (common.load_json(common.rpath(proj, 'story.json')) if os.path.exists(common.rpath(proj, 'story.json')) else {}).get('story') or []
    spec = common.load_spec(proj)
    import reel_data
    media, _w = reel_data.load_media(proj, spec, thumbs=False, strips=False)
    mp = {m['id']: m for m in media if not m.get('error')}
    FF, FP = tools()
    eng = None
    todo = [s for s in story if skin_on(s) or (only and s.get('id') in only)]
    rows, rowmap, clips = [], {}, {}
    for i, s in enumerate(todo):
        m = mp.get(s.get('media'))
        if not m or m.get('kind') == 'image':
            clips[s['id']] = {'faces': 0, 'note': 'image' if m else 'missing'}; continue
        if eng is None: eng = engine()
        if progress: emit(stage='skin', progress=round(i / max(1, len(todo)), 3), i=i + 1, n=len(todo), name=os.path.basename(m['abs']))
        try: tr = track_clip(proj, m['abs'], float(s.get('in_s') or 0), float(s.get('out_s') or 0), eng=eng, FF=FF, FP=FP, force=force)
        except Exception as e:
            clips[s['id']] = {'faces': 0, 'note': 'error', 'error': str(e)[-300:]}; continue
        nf = len(tr.get('faces') or [])
        clips[s['id']] = {'faces': nf, 'engine': tr.get('engine'), 'moving': any(f.get('moving') for f in tr.get('faces') or []), 'note': tr.get('note') or ('' if nf else 'no_face')}
        if not skin_on(s) or not nf: continue
        v = row_values(clip_params(s.get('skin')), tr)
        if not v: continue
        rowmap[s['id']] = len(rows); rows.append((v, tr))
    glsl = ''
    if rows:
        txt = build_glsl(rows)
        sig = hashlib.sha1(txt.encode('utf-8')).hexdigest()[:12]
        d = common.rpath(proj, 'skin'); os.makedirs(d, exist_ok=True)
        glsl = os.path.join(d, 'skin_%s.glsl' % sig)
        if not os.path.exists(glsl):
            with open(glsl, 'w', encoding='utf-8', newline='\n') as fh: fh.write(txt)
        for f in os.listdir(d):                                            # 舊的 shader 檔留最近 3 份（mpv 可能還開著上一份）
            pass
        olds = sorted((os.path.join(d, f) for f in os.listdir(d) if f.startswith('skin_') and f.endswith('.glsl') and os.path.join(d, f) != glsl), key=os.path.getmtime)
        for f in olds[:-3]:
            try: os.remove(f)
            except OSError: pass
    return {'ok': True, 'glsl': glsl, 'rows': rowmap, 'clips': clips, 'engine': eng[0] if eng else '', 'elapsed_s': round(time.time() - t0, 2)}


# ---------- 吸管（進階；作者裁示 ③：一般只給自動＋寬容度） ----------
def _hsy(px):
    np = _np(); r, g, b = px[:, 0], px[:, 1], px[:, 2]
    mx, mn = px.max(1), px.min(1); d = mx - mn; dd = np.maximum(d, 1e-5)
    h = np.where(mx == r, np.mod((g - b) / dd, 6.0), np.where(mx == g, (b - r) / dd + 2.0, (r - g) / dd + 4.0))
    h = np.where(d > 1e-5, h, 0.0) * 60.0; sat = np.where(mx > 1e-5, d / np.maximum(mx, 1e-5), 0.0)
    return h, sat, 0.2126 * r + 0.7152 * g + 0.0722 * b


def hsl_stats(px, k=3.0, minr=(12.0, 0.14, 0.3)):
    """原型 tuner.js hslStats：中位數 ± k·MAD（色相繞 0°／360°），最小範圍 minr"""
    np = _np(); H, S, Y = _hsy(px)
    ref = float(np.median(np.mod(H + 180.0, 360.0))) - 180.0
    hd = lambda a, c: np.mod(a - c + 540.0, 360.0) - 180.0
    hc = (ref + float(np.median(hd(H, ref))) + 360.0) % 360.0
    mad = lambda a: float(np.median(np.abs(a))) * 1.4826
    sc, yc = float(np.median(S)), float(np.median(Y))
    return {'hue': round(hc, 2), 'hue_r': round(max(minr[0], k * mad(hd(H, hc))), 2), 'sat': round(sc, 4), 'sat_r': round(max(minr[1], k * mad(S - sc)), 4),
            'lum': round(yc, 4), 'lum_r': round(max(minr[2], k * mad(Y - yc)), 4)}


def pick_frame(proj, path, t, out, tr=None):
    """片段來源 t 秒那一格（顯示方向）裁臉部一塊 → JPEG（最長邊 480）。回 {file, w, h, crop:[x0,y0,x1,y1]（0～1）}"""
    FF, FP = tools()
    from PIL import Image
    tmp = out + '.full.png'
    subprocess.run([FF, '-v', 'error', '-y', '-ss', '%.4f' % max(0.0, t), '-i', path, '-frames:v', '1', tmp], capture_output=True, timeout=120)
    im = Image.open(tmp).convert('RGB'); W, H = im.size
    x0, y0, x1, y1 = 0.0, 0.0, 1.0, 1.0
    if tr and tr.get('faces'):
        inf = probe(FP, path); r = inf['rot']; tw, th = inf['w'], inf['h']
        bs = []
        for f in tr['faces']:
            b = _ell_box(f['face'], 1.25)
            pts = [(b[0], b[1]), (b[2], b[3])]
            if r == 90: pts = [(th - y, x) for x, y in pts]
            elif r == 270: pts = [(y, tw - x) for x, y in pts]
            elif r == 180: pts = [(tw - x, th - y) for x, y in pts]
            bs.append([min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)])
        x0 = max(0.0, min(b[0] for b in bs) / W); y0 = max(0.0, min(b[1] for b in bs) / H); x1 = min(1.0, max(b[2] for b in bs) / W); y1 = min(1.0, max(b[3] for b in bs) / H)
    c = im.crop((int(x0 * W), int(y0 * H), int(x1 * W), int(y1 * H))); c.thumbnail((480, 480)); c.save(out, quality=88)
    os.replace(tmp, out[:-4] + '_full.png')
    return {'file': out, 'w': c.size[0], 'h': c.size[1], 'crop': [round(x0, 5), round(y0, 5), round(x1, 5), round(y1, 5)]}


def pick_at(full_png, u, v, fw):
    """整格（顯示方向）的 (u,v)（0～1）取 0.06×臉寬 的方塊 → hsl_stats"""
    np = _np(); from PIL import Image
    im = np.asarray(Image.open(full_png).convert('RGB'), dtype=np.float32) / 255.0; H, W = im.shape[:2]
    r = max(4, int(round(0.03 * fw)))                                   # 原型 pickSkin：0.06×臉寬的方塊（整格＝來源解析度，臉寬也是來源像素）
    x, y = int(u * W), int(v * H)
    blk = im[max(0, y - r):y + r + 1, max(0, x - r):x + r + 1].reshape(-1, 3)
    return hsl_stats(blk) if len(blk) else None


def pick_main(proj, args):
    """--pick-frame <片段id> --t <來源秒>  或  --pick-at <片段id> --u <0～1> --v <0～1>（u,v＝小圖上的位置）"""
    story = common.load_json(common.rpath(proj, 'story.json')).get('story') or []
    def arg(k, d=None):
        return args[args.index(k) + 1] if k in args and args.index(k) + 1 < len(args) else d
    sid = arg('--pick-frame') or arg('--pick-at'); s = next((c for c in story if c.get('id') == sid), None)
    if not s: return {'ok': False, 'error': 'no_clip'}
    import reel_data
    media, _w = reel_data.load_media(proj, common.load_spec(proj), thumbs=False, strips=False)
    m = next((x for x in media if x['id'] == s.get('media')), None)
    if not m or m.get('kind') == 'image': return {'ok': False, 'error': 'no_video'}
    d = common.rpath(proj, 'skin'); os.makedirs(d, exist_ok=True); out = os.path.join(d, 'pick_%s.jpg' % sid)
    tr = track_clip(proj, m['abs'], float(s.get('in_s') or 0), float(s.get('out_s') or 0))
    if '--pick-frame' in args:
        r = pick_frame(proj, m['abs'], float(arg('--t', s.get('in_s') or 0)), out, tr); r['ok'] = True; return r
    meta = os.path.join(d, 'pick_%s.json' % sid)
    info = common.load_json(meta) if os.path.exists(meta) else None
    if not info: return {'ok': False, 'error': 'no_frame'}
    c = info['crop']; u = c[0] + float(arg('--u', 0.5)) * (c[2] - c[0]); v = c[1] + float(arg('--v', 0.5)) * (c[3] - c[1])
    fw = max(f['fw'] for f in tr['faces']) if tr.get('faces') else 300.0
    st = pick_at(out[:-4] + '_full.png', u, v, fw)
    return {'ok': bool(st), 'pick': st}


def main():
    proj, args = common.parse_project()
    if '--pick-frame' in args or '--pick-at' in args:
        r = pick_main(proj, args)
        if '--pick-frame' in args and r.get('ok'):
            sid = args[args.index('--pick-frame') + 1]; common.save_json(common.rpath(proj, 'skin', 'pick_%s.json' % sid), r)
        emit(**r); return
    only = None
    if '--clip' in args:
        i = args.index('--clip'); only = set(x for x in (args[i + 1] if i + 1 < len(args) else '').split(',') if x)
    emit(**prepare(proj, only=only, force='--force' in args))


if __name__ == '__main__':
    main()
