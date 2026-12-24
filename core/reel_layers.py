"""短片 V2 以上的疊加影像軌（A5 ②，D6：新檔；設計 knowledge/設計_短片面板Edits_A5.md §三）。
<專案>/專案檔/layers.json（舊專案 reel/layers.json；路徑一律 common.rpath）：
  {version:1, tracks:[{id:'v2', hidden, locked}, …（由下往上，最多 V2～V5）], items:[…]}
  item（kind 'media'，第一版只有這種；調整層 adjust、子母畫面外框 pip 是下一批）：
    id, track, kind, anchor:{clip:<V1 片段 id>, off:秒（相對該片段在成片的起點，可為負）}（D2：接在 V1 片段上，V1 改了跟著走）,
    start_s（存檔當下的絕對秒；給沒有 store 的讀者參考，讀取以 anchor 為準）, dur,
    media（素材 id）, source（相對路徑）, in_s, speed, mute（D4 預設 true）, gain_db,
    tf:{anchor:九宮格 tl t tr l c r bl b br, x, y（錨點位置 0～1，9:16 基準）, w（框寬占畫面寬）, rot（度）, opacity}（D5：錨點＋邊距）,
    crop:{cx, cy, zoom, aspect:'src'|'1:1'|'9:16'|'16:9'|'4:5'}, fade:{in, out}
    alpha2（第二期，沒動過不寫）：blend 'screen'|'multiply'|'lighten'（沒寫＝正常）、edge 'auto'|'straight'|'premul'（沒寫＝straight）、
    kf:{x, y, w, rot, opacity: [{t, v, ease}]}（t＝片段內輸出秒；格式與補間同 reel_text.clean_kf／kf_eval）
時間（abs_times）：跟前端 store.layoutOf 同一個算法（每段長＝(out−in)/speed；dissolve 重疊 min(dur 或 0.3, 前段與本段較短者×0.5)），
  前端 desktop/reel/shell.js 的 layerTimes 是同一份公式（tests/test_reel_layers.py 對拍）。
幾何（box）：基準 1080×1920；其他比例（1:1／4:5）與預覽（540 寬）依 D5 換算——大小以畫面寬為基準（×W/1080），
  位置＝錨點那一邊的邊距（左／上邊距、右／下邊距、或相對中心的偏移）×W/1080，貼角的換比例仍貼角。"""
import json, math, os

BASE_W, BASE_H = 1080.0, 1920.0   # 直式基準；實際用 base()（橫式畫布依 reel_text.set_canvas，H1）
TRACK_IDS = ('v2', 'v3', 'v4', 'v5')
ANCHORS = ('tl', 't', 'tr', 'l', 'c', 'r', 'bl', 'b', 'br')
CROP_AR = {'1:1': 1.0, '9:16': 9 / 16.0, '16:9': 16 / 9.0, '4:5': 0.8}
MAX_ITEMS = 200
BLENDS = ('screen', 'multiply', 'lighten')                                # alpha2 D7：正常（不寫）／濾色／色彩增值／變亮
EDGES = ('auto', 'straight', 'premul')
KF_Q = {'x': 1e4, 'y': 1e4, 'w': 1e4, 'rot': 100.0, 'opacity': 1000.0}   # 補間值量化位數＝clean_tf 的位數
KF_OV = {'x': (-1.0, 2.0), 'y': (-1.0, 2.0), 'w': (0.02, 4.0), 'rot': (-720.0, 720.0), 'opacity': (0.0, 1.0)}   # = overlay_gl.js KF_OV
_LOC = None


def T(key, **kw):
    """介面字串（locales/zh-TW.json；Python 端的警告也走字串表）。"""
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


def base():
    """目前版面座標畫布（直式／方形 1080×1920，橫式短邊 1080）。"""
    import reel_text
    return float(reel_text.BASE_W), float(reel_text.BASE_H)


def clean_tf(tf):
    tf = tf if isinstance(tf, dict) else {}
    a = tf.get('anchor') if tf.get('anchor') in ANCHORS else 'c'
    return {'anchor': a, 'x': round(_num(tf.get('x'), 0.5, -1, 2), 4), 'y': round(_num(tf.get('y'), 0.5, -1, 2), 4),
            'w': round(_num(tf.get('w'), 1.0, 0.02, 4), 4), 'rot': round(((_num(tf.get('rot'), 0, -3600, 3600) + 180) % 360) - 180, 2),
            'opacity': round(_num(tf.get('opacity'), 1.0, 0, 1), 3)}


def clean_crop(c):
    c = c if isinstance(c, dict) else {}
    asp = c.get('aspect') if c.get('aspect') in CROP_AR or c.get('aspect') == 'src' else 'src'
    return {'cx': round(_num(c.get('cx'), 0.5, 0, 1), 4), 'cy': round(_num(c.get('cy'), 0.5, 0, 1), 4), 'zoom': round(_num(c.get('zoom'), 1.0, 1, 8), 4), 'aspect': asp}


def clean_item(x, warns=None, tag=''):
    if not isinstance(x, dict): return None
    kind = x.get('kind') or 'media'
    if kind != 'media':
        if warns is not None: warns.append(T('reel.ov.warnKind', what=tag or x.get('id'), kind=kind))
        return None
    if not x.get('media') and not x.get('source'):
        if warns is not None: warns.append(T('reel.ov.warnNoMedia', what=tag or x.get('id')))
        return None
    an = x.get('anchor') if isinstance(x.get('anchor'), dict) else {}
    fd = x.get('fade') if isinstance(x.get('fade'), dict) else {}
    dur = round(_num(x.get('dur'), 3.0, 0.04, 3600), 4)
    out = {'id': str(x.get('id') or ''), 'track': x.get('track') if x.get('track') in TRACK_IDS else 'v2', 'kind': 'media',
           'anchor': {'clip': str(an.get('clip') or ''), 'off': round(_num(an.get('off'), 0.0, -3600, 3600), 4)},
           'start_s': round(_num(x.get('start_s'), 0.0, 0, 36000), 4), 'dur': dur,
           'media': str(x.get('media') or ''), 'source': str(x.get('source') or ''),
           'in_s': round(_num(x.get('in_s'), 0.0, 0, 360000), 4), 'speed': round(_num(x.get('speed'), 1.0, 0.25, 4), 4),
           'mute': x.get('mute') is not False, 'gain_db': round(_num(x.get('gain_db'), 0.0, -60, 24), 2),   # D4：沒寫＝靜音
           'tf': clean_tf(x.get('tf')), 'crop': clean_crop(x.get('crop')),
           'fade': {'in': round(_num(fd.get('in'), 0.0, 0, dur / 2), 3), 'out': round(_num(fd.get('out'), 0.0, 0, dur / 2), 3)}}
    if x.get('name'): out['name'] = str(x['name'])[:200]
    if x.get('blend') in BLENDS: out['blend'] = x['blend']                # alpha2 D7：混合模式（沒寫＝正常；舊專案不寫）
    if x.get('edge') in EDGES: out['edge'] = x['edge']                     # alpha2：邊緣（沒寫＝一般 straight＝舊行為；新片段寫 auto）
    import reel_shapes
    shp = reel_shapes.clean_shape(x.get('shape'))
    if shp: out['shape'] = shp                                             # pipshape：形狀（矩形以外／邊框／陰影；沒寫＝矩形，舊專案不變）
    kf = clean_kf(x.get('kf'))
    if kf: out['kf'] = kf                                                  # alpha2：疊加關鍵影格（位置／大小／旋轉／不透明度）
    an = clean_anim(x.get('anim'), dur)
    if an: out['anim'] = an                                                # alphaio：入場／出場預設的選擇記錄（點本身已烤進 kf；沒動過不寫）
    return out


def clean_kf(kf):
    """疊加關鍵影格＝reel_text.clean_kf（同一份格式／補間：{屬性: [{t, v, ease}]}，t＝片段內輸出秒），屬性範圍 KF_OV。"""
    if not isinstance(kf, dict): return None
    import reel_text
    return reel_text.clean_kf(kf, KF_OV)


# ---------- alphaio：入場／出場預設（產生的就是 kf 點，格式與補間同 alpha2；anim＝選擇記錄 {in|out: {k, d}}，讓換預設時知道要換掉哪幾個點） ----------
ANIM_KINDS = ('fade', 'slide_l', 'slide_r', 'slide_t', 'slide_b', 'pop', 'zoom', 'spin')
ANIM_PROPS = {'fade': ('opacity',), 'slide_l': ('x',), 'slide_r': ('x',), 'slide_t': ('y',), 'slide_b': ('y',), 'pop': ('w', 'opacity'), 'zoom': ('w', 'opacity'), 'spin': ('rot', 'w', 'opacity')}
ANIM_D = (0.1, 2.0); ANIM_D0 = 0.5
_SWAP = {'in': 'out', 'out': 'in'}                                         # 出場＝入場時間反轉：緩入↔緩出


def _anim_cap(dur):
    """d 的上限＝dur/2 往下取到 0.001（JS 同式；不用四捨五入＝避開 .5 兩邊捨法不同）。"""
    return max(ANIM_D[0], min(ANIM_D[1], math.floor(dur * 500.0) / 1000.0))


def clean_anim(a, dur):
    """anim 記錄清理：k 要在 ANIM_KINDS、d 夾到 0.1～min(2, dur/2)；沒有合法的回 None。"""
    if not isinstance(a, dict): return None
    out = {}
    for w in ('in', 'out'):
        e = a.get(w)
        if isinstance(e, dict) and e.get('k') in ANIM_KINDS: out[w] = {'k': e['k'], 'd': round(_num(e.get('d'), ANIM_D0, ANIM_D[0], _anim_cap(dur)), 3)}
    return out or None


def _anim_entry(rest, ar, kind, d):
    """入場的點（t 從 0 到 d 到休息值）：rest＝{x,y,w,rot,opacity,anchor}；回 {屬性: [(t, v, ease)]}。滑入的起點＝整個框剛好在畫面外一點（依錨點換算：x／y＝該錨點那一邊（左／右緣、上／下緣、中心）的位置，方向都跟畫面同向）。"""
    a = rest['anchor']; w0 = rest['w']; P = {}
    if kind == 'fade': P['opacity'] = [(0.0, 0.0, 'out'), (d, rest['opacity'], 'inout')]
    elif kind in ('slide_l', 'slide_r'):
        L = rest['x'] if 'l' in a else (rest['x'] - w0) if 'r' in a else rest['x'] - w0 / 2     # 框左緣（畫面寬的比例）
        sh = -(L + w0 + 0.02) if kind == 'slide_l' else (1 - L + 0.02)                                     # 螢幕上要移多少
        P['x'] = [(0.0, rest['x'] + sh, 'out'), (d, rest['x'], 'inout')]
    elif kind in ('slide_t', 'slide_b'):
        BW, BH = base(); h = w0 * BW / max(1e-6, ar) / BH
        T = rest['y'] if 't' in a else (rest['y'] - h) if 'b' in a else rest['y'] - h / 2
        sh = -(T + h + 0.02) if kind == 'slide_t' else (1 - T + 0.02)
        P['y'] = [(0.0, rest['y'] + sh, 'out'), (d, rest['y'], 'inout')]
    elif kind == 'pop':
        P['w'] = [(0.0, w0 * 0.2, 'out'), (d * 0.6, w0 * 1.1, 'inout'), (d, w0, 'inout')]
        P['opacity'] = [(0.0, 0.0, 'linear'), (d * 0.4, rest['opacity'], 'inout')]
    elif kind == 'zoom':
        P['w'] = [(0.0, w0 * 0.5, 'out'), (d, w0, 'inout')]; P['opacity'] = [(0.0, 0.0, 'linear'), (d, rest['opacity'], 'inout')]
    elif kind == 'spin':
        P['rot'] = [(0.0, rest['rot'] - 90, 'out'), (d, rest['rot'], 'inout')]
        P['w'] = [(0.0, w0 * 0.5, 'out'), (d, w0, 'inout')]; P['opacity'] = [(0.0, 0.0, 'linear'), (d, rest['opacity'], 'inout')]
    return P


def _anim_mirror(L, dur):
    """入場點 → 出場點：時間反轉（t → dur−t），每一段的緩動緩入↔緩出對調。"""
    n = len(L); out = []
    for i in range(n):
        t, v, _ = L[n - 1 - i]; e = L[n - 2 - i][2] if i < n - 1 else 'inout'
        out.append((dur - t, v, _SWAP.get(e, e)))
    return out


def anim_apply(o, which, kind, d=None, ar=1.0):
    """把入場（which＝'in'）或出場（'out'）預設烤進 o['kf']（kind 空＝清掉這一邊）；回新的 item（不改原物件）。
    只動這個預設自己的點（舊記錄的視窗＋新視窗內、那幾個屬性的點）；視窗以外使用者自己打的點保留，休息值＝視窗外剩下的點補間到視窗邊界（沒有＝tf 存檔值）。
    前端 overlay_gl.js animApply 同一份（tests/test_alphaio.py 對拍）。"""
    import copy, reel_text
    o = copy.deepcopy(o); dur = float(o.get('dur') or 0); tf = clean_tf(o.get('tf')); kf = {p: [dict(q) for q in L] for p, L in (o.get('kf') or {}).items() if L}
    an = {w: dict(e) for w, e in (o.get('anim') or {}).items() if isinstance(e, dict)}
    eps = 1e-6
    def win(w, dd): return (-1.0, dd + eps) if w == 'in' else (dur - dd - eps, dur + 1.0)
    def strip(w, e):
        lo, hi = win(w, e['d'])
        for p in ANIM_PROPS.get(e['k'], ()):
            if p in kf: kf[p] = [q for q in kf[p] if not (lo <= q['t'] <= hi)]
    if which in an: strip(which, an.pop(which))
    if kind in ANIM_KINDS:
        d = round(_num(d, ANIM_D0, ANIM_D[0], _anim_cap(dur)), 3)
        lo, hi = win(which, d)
        for p in ANIM_PROPS[kind]:
            if p in kf: kf[p] = [q for q in kf[p] if not (lo <= q['t'] <= hi)]
        tE = d if which == 'in' else dur - d
        rest = dict(tf)
        for p in KF_OV:
            if kf.get(p): rest[p] = reel_text.kf_eval(sorted(kf[p], key=lambda q: q['t']), tE, tf[p])
        P = _anim_entry(rest, ar, kind, d)
        for p, L in P.items():
            L = L if which == 'in' else _anim_mirror(L, dur)
            kf.setdefault(p, []).extend({'t': t, 'v': v, 'ease': e} for t, v, e in L)
        an[which] = {'k': kind, 'd': d}
    kf = {p: L for p, L in kf.items() if L}
    for p in kf: kf[p].sort(key=lambda q: q['t'])
    ck = clean_kf(kf) if kf else None
    if ck: o['kf'] = ck
    else: o.pop('kf', None)
    ca = clean_anim(an, dur)
    if ca: o['anim'] = ca
    else: o.pop('anim', None)
    return o


def anim_retime(o, new_dur, ar=1.0):
    """片段長度改了（拖邊緣）：出場預設的點要跟著新的片段尾端走（fix52 Y4）。先用舊 dur 把出場的點清掉，換 dur，再用新 dur 重烤；沒有出場預設＝只換 dur。回新的 item。前端 overlay_gl.js animRetime 同一份。"""
    import copy
    out = (o.get('anim') or {}).get('out')
    if not (isinstance(out, dict) and out.get('k') in ANIM_KINDS):
        y = copy.deepcopy(o); y['dur'] = new_dur; return y
    y = anim_apply(o, 'out', '', None, ar); y['dur'] = new_dur
    return anim_apply(y, 'out', out['k'], out.get('d'), ar)


def tf_at(o, k, fps):
    """第 k 格（片段自己的格）的 tf：有關鍵影格的屬性＝補間值（夾範圍後再過 clean_tf＝跟存檔值同樣的位數；overlay_gl.js tfAt 同一串運算），其他＝存檔值。"""
    tf = clean_tf(o.get('tf')); kf = o.get('kf') or {}
    if not kf: return tf
    import reel_text
    u = k / float(fps)
    for p, (lo, hi) in KF_OV.items():
        if kf.get(p): m = KF_Q[p]; tf[p] = math.floor(min(hi, max(lo, reel_text.kf_eval(kf[p], u, tf[p]))) * m + 0.5) / m   # 先量化（JS 同式：floor(v×m+0.5)/m），clean_tf 再四捨五入才不會遇到 .5 兩邊捨法不同
    return clean_tf(tf)


def edge_premul(o, media_premul):
    """這個片段要不要當「預乘 alpha」處理：edge＝premul，或 auto 且素材偵測是預乘（reel_data premul）。沒寫 edge＝straight（舊行為）。"""
    e = o.get('edge')
    return e == 'premul' or (e == 'auto' and bool(media_premul))


def clean_layers(raw, warns=None):
    """任何輸入 → 乾淨的 layers 文件；id 空的或重複補 o 數字；沒有東西也回空文件（刪光要能存）。"""
    raw = raw if isinstance(raw, dict) else {'items': raw} if isinstance(raw, list) else {}
    tr, seen_t = [], set()
    for t in raw.get('tracks') or []:
        if isinstance(t, dict) and t.get('id') in TRACK_IDS and t['id'] not in seen_t:
            seen_t.add(t['id']); tr.append({'id': t['id'], 'hidden': bool(t.get('hidden')), 'locked': bool(t.get('locked'))})
    items, ids = [], set()
    for i, x in enumerate((raw.get('items') or [])[:MAX_ITEMS], 1):
        y = clean_item(x, warns, T('reel.ov.nth', n=i))
        if not y: continue
        if not y['id'] or y['id'] in ids:
            n = 1
            while 'o%d' % n in ids or any(isinstance(z, dict) and str(z.get('id')) == 'o%d' % n for z in raw.get('items') or []): n += 1
            y['id'] = 'o%d' % n
        ids.add(y['id']); items.append(y)
        if y['track'] not in seen_t: seen_t.add(y['track']); tr.append({'id': y['track'], 'hidden': False, 'locked': False})
    tr.sort(key=lambda t: TRACK_IDS.index(t['id']))
    return {'version': 1, 'tracks': tr, 'items': items}


def load_layers(proj):
    import common, reel_text
    reel_text.use_project(proj)
    f = common.rpath(proj, 'layers.json')
    if not os.path.exists(f): return clean_layers({})
    try: return clean_layers(common.load_json(f))
    except Exception: return clean_layers({})


# ---------- 時間：anchor → 絕對秒（跟 store.layoutOf 同一個算法） ----------
def clip_dur(c):
    try: return max(0.0, (float(c['out_s']) - float(c['in_s'])) / (float(c.get('speed') or 1) or 1))
    except (KeyError, TypeError, ValueError): return 0.0


def layout(story):
    """[(id, t, d)]：每段在成片的起點／長度（dissolve 重疊；第一段忽略轉場）。"""
    import reel_text
    out, pt, pd = [], 0.0, 0.0
    for i, c in enumerate(story or []):
        d = clip_dur(c); tr = c.get('trans_in') if isinstance(c.get('trans_in'), dict) else {}
        g = reel_text.gap_of(c)                                       # reelgap：這段前面的空白（第一段＝開頭留空）；有空白＝不溶接重疊
        ov = 0.0
        if i and not g and tr.get('type') == 'dissolve':
            td = _num(tr.get('dur'), 0.3); td = td if td > 0 else 0.3
            ov = max(0.0, min(td, min(pd, d) * 0.5))
        t = pt + pd - ov + g if i else g
        out.append((str(c.get('id')), t, d)); pt, pd = t, d
    return out


def anchor_at(L, t):
    """絕對秒 t 落在哪段（溶接重疊區＝後段，跟輸出一致）→ (clip id, off)；在全部之後＝最後一段；沒有片段＝('', t)。"""
    if not L: return '', round(t, 4)
    k = 0
    for j, (_, t0, _) in enumerate(L):
        if t + 1e-9 >= t0: k = j
    cid, t0, _ = L[k]
    return cid, round(t - t0, 4)


def abs_times(story, doc, warns=None):
    """layers 文件 → 新文件（items 的 start_s 依 anchor 重算；anchor 的片段不在了＝用舊 start_s 改接到那個時間的那段，warns 記一筆）。"""
    L = layout(story); pos = {cid: t for cid, t, _ in L}
    items = []
    for x in (doc or {}).get('items') or []:
        y = dict(x); a = dict(y.get('anchor') or {})
        if a.get('clip') in pos: y['start_s'] = round(max(0.0, pos[a['clip']] + float(a.get('off') or 0)), 4)
        else:
            cid, off = anchor_at(L, float(y.get('start_s') or 0))
            if a.get('clip') and warns is not None: warns.append(T('reel.ov.reanchor'))
            a = {'clip': cid, 'off': off}
        y['anchor'] = a; items.append(y)
    return dict(doc or {}, items=items)


def active(doc):
    """要進輸出／交棒的疊加片段（隱藏的軌不算），依軌由下往上、同軌依開始時間。"""
    hid = {t['id'] for t in (doc or {}).get('tracks') or [] if t.get('hidden')}
    its = [x for x in (doc or {}).get('items') or [] if x.get('track') not in hid and x.get('dur', 0) > 0]
    return sorted(its, key=lambda x: (TRACK_IDS.index(x['track']), x['start_s'], x['id']))


# ---------- 幾何（D5 錨點＋邊距） ----------
def src_crop(crop, sw, sh):
    """框內畫面：來源（轉正後 sw×sh）裡要取的那塊 (x, y, w, h)，像素；aspect 'src'＝來源比例。zoom>1 放大（取比較小的一塊）。"""
    c = clean_crop(crop); ar = sw / float(sh) if c['aspect'] == 'src' else CROP_AR[c['aspect']]
    if sw / float(sh) > ar: h = float(sh); w = h * ar
    else: w = float(sw); h = w / ar
    w /= c['zoom']; h /= c['zoom']
    x = min(max(0.0, c['cx'] * sw - w / 2), sw - w); y = min(max(0.0, c['cy'] * sh - h / 2), sh - h)
    return x, y, w, h


def box(tf, W, H, ar):
    """畫框在輸出畫面（W×H）的左上角與寬高（浮點像素，未旋轉）；ar＝框內畫面寬高比。"""
    BW, BH = base(); tf = clean_tf(tf); s = W / BW; bw = tf['w'] * BW * s; bh = bw / max(1e-6, ar)
    ax, ay, a = tf['x'] * BW, tf['y'] * BH, tf['anchor']
    if 'l' in a: x = ax * s
    elif 'r' in a: x = W - (BW - ax) * s - bw
    else: x = W / 2.0 + (ax - BW / 2) * s - bw / 2
    if 't' in a: y = ay * s
    elif 'b' in a: y = H - (BH - ay) * s - bh
    else: y = H / 2.0 + (ay - BH / 2) * s - bh / 2
    return x, y, bw, bh


def tf_from_box(anchor, x, y, bw, bh, W=None, H=None):
    """反算：要讓畫框落在 (x, y, bw, bh)（W×H 畫面）時的 tf（錨點不變）。給前端／AI 用；也是 box 的反函數（測試對拍）。"""
    BW, BH = base(); W = W or BW; H = H or BH; s = W / BW; a = anchor if anchor in ANCHORS else 'c'
    if 'l' in a: ax = x / s
    elif 'r' in a: ax = BW - (W - x - bw) / s
    else: ax = (x + bw / 2 - W / 2.0) / s + BW / 2
    if 't' in a: ay = y / s
    elif 'b' in a: ay = BH - (H - y - bh) / s
    else: ay = (y + bh / 2 - H / 2.0) / s + BH / 2
    return {'anchor': a, 'x': round(ax / BW, 4), 'y': round(ay / BH, 4), 'w': round(bw / s / BW, 4)}


def rot_bbox(w, h, deg):
    r = math.radians(deg); c, s = abs(math.cos(r)), abs(math.sin(r))
    return w * c + h * s, w * s + h * c


# ---------- 一格的合成參數（N2：輸出 ov_chain 與監視器 overlay_gl.js frameGeom 同一份整數化規則，tests/test_reel_layers.py 對拍） ----------
FADE_ONE = 65536


def total_frames(story, fps):
    """時間軸總格數（含開頭與中間空白；跟 reel_render 逐段格數＋溶接重疊格同一公式；片段長 <1 格的跳過）。＝overlay_gl.js totalFrames。"""
    import reel_text
    segs = []; cum = 0.0
    for it in story or []:
        try: sp = min(4.0, max(0.25, float(it.get('speed') or 1))); a, b = float(it['in_s']), float(it['out_s'])
        except (KeyError, TypeError, ValueError): continue
        if b <= a: continue
        g = reel_text.gap_of(it)                                      # 空白＝一段黑、後面那段的溶接當硬切
        if g:
            gf = int(round((cum + g) * fps)) - int(round(cum * fps)); cum += g
            if gf >= 1: segs.append({'nfr': gf, 'sec': g, 'tt': 'cut', 'tdur': 0})
        nfr = int(round((cum + (b - a) / sp) * fps)) - int(round(cum * fps)); cum += (b - a) / sp
        if nfr < 1: continue
        tr = it.get('trans_in') if isinstance(it.get('trans_in'), dict) else {}
        segs.append({'nfr': nfr, 'sec': (b - a) / sp, 'tt': 'cut' if g else tr.get('type'), 'tdur': min(3.0, max(0.0, _num(tr.get('dur'), 0.3)))})
    tot = 0
    for j, s in enumerate(segs):
        xf = 0
        if j and s['tt'] == 'dissolve':
            p = segs[j - 1]; x = int(round(min(s['tdur'], round(min(s['sec'], p['sec']) * 0.5, 3)) * fps)); x = min(x, s['nfr'] - 1, p['nfr'] - 1)
            if x >= 1: xf = x
        tot += s['nfr'] - xf
    return tot


def ov_frames(o, fps, total):
    """疊加片段 → (f0, nf)：起點格與格數（輸出 OVS 同一個算法；超出成片＝nf≤0）。"""
    f0 = int(round(float(o['start_s']) * fps)); nf = int(round((float(o['start_s']) + float(o['dur'])) * fps)) - f0
    return f0, min(nf, total - f0)


def ov_geom_at(o, k, W, H, sw, sh, fps):
    """alpha2：第 k 格的 ov_geom（關鍵影格補間後的 tf；沒有關鍵影格＝ov_geom）。"""
    if not o.get('kf'): return ov_geom(o, W, H, sw, sh, fps)
    return ov_geom(dict(o, tf=tf_at(o, k, fps)), W, H, sw, sh, fps)


def ov_geom(o, W, H, sw, sh, fps):
    """疊加片段在 W×H 輸出的整數化幾何（reel_render.ov_chain 用的就是這組數）：
    crop＝來源（轉正後 sw×sh）取的整數矩形；bw／bh＝縮放後的偶數寬高；rw／rh＝旋轉後的外框（偶數）；x／y＝外框左上角（整數）；
    畫框中心＝(x+rw/2, y+rh/2)；rot＝度（順時針）；op＝不透明度（≥0.999 當 1）；fi／fo＝淡入淡出格數。"""
    cx, cy, cw, ch = src_crop(o.get('crop'), sw, sh)
    cw, ch = max(2, int(round(cw))), max(2, int(round(ch))); cx, cy = min(max(0, int(round(cx))), sw - cw), min(max(0, int(round(cy))), sh - ch)
    bx, by, bw, bh = box(o.get('tf'), W, H, cw / float(ch)); bwp, bhp = max(2, int(round(bw / 2)) * 2), max(2, int(round(bh / 2)) * 2)
    tf = o.get('tf') or {}; fd = o.get('fade') or {}; op = float(tf.get('opacity', 1) if tf.get('opacity') is not None else 1); rot = float(tf.get('rot') or 0)
    import reel_shapes
    pad = reel_shapes.pad_for(o.get('shape'), bwp)                     # pipshape：陰影外擴（沒陰影＝0＝舊行為）
    rw, rh = bwp + 2 * pad, bhp + 2 * pad
    if abs(rot) >= 0.01:
        a, b = rot_bbox(rw, rh, rot); rw, rh = int(math.ceil(a / 2)) * 2, int(math.ceil(b / 2)) * 2
    else: rot = 0.0
    return {'crop': (cx, cy, cw, ch), 'bw': bwp, 'bh': bhp, 'pad': pad, 'rw': rw, 'rh': rh, 'x': int(round(bx + bw / 2 - rw / 2.0)), 'y': int(round(by + bh / 2 - rh / 2.0)),
            'rot': rot, 'op': op if op < 0.999 else 1.0, 'fi': int(round(float(fd.get('in') or 0) * fps)), 'fo': int(round(float(fd.get('out') or 0) * fps))}


def ov_audio(o, fps, total, has_audio=True):
    """打開聲音的疊加片段 → reel_audio.build(ov=…) 的一筆（D4：預設靜音＝None）。輸出（reel_render.ov_audio）與監視器（overlay_gl.js ovAudio → EDL 聲音軌）同一份規則：
    起點／長度＝整格（ov_frames）；in_s、speed、gain_db、淡入淡出照存檔。tests/test_reel_ov_audio.py 對拍。"""
    if o.get('mute', True) or not has_audio: return None
    f0, nf = ov_frames(o, fps, total)
    if f0 >= total or nf < 1: return None
    fd = o.get('fade') or {}
    return {'id': o.get('id'), 'start_s': f0 / float(fps), 'dur': nf / float(fps), 'in_s': float(o.get('in_s') or 0), 'speed': float(o.get('speed') or 1), 'gain_db': float(o.get('gain_db') or 0),
            'fade_in': float(fd.get('in') or 0), 'fade_out': float(fd.get('out') or 0)}


def ov_alpha(g, k, nf):
    """第 k 格（片段自己的格，0 起）的整體 alpha 係數＝不透明度×ffmpeg fade（alpha=1）的係數（fade_per_frame＝65536//n 整數，跟 libavfilter vf_fade 一樣）。"""
    a = g['op']
    if g['fi'] > 0 and k < g['fi']: a *= min(FADE_ONE - 1, k * (FADE_ONE // g['fi'])) / float(FADE_ONE)
    s = max(0, nf - g['fo'])
    if g['fo'] > 0 and k >= s: a *= (FADE_ONE - 1 - min(FADE_ONE - 1, (k - s) * (FADE_ONE // g['fo']))) / float(FADE_ONE)
    return a
