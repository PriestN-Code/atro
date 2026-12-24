"""素材庫自動分類（W7，list #9）：每支素材分出 人物／場景／地點，存 <專案>/reel/bin_tags.json。
python -I core/bin_tags.py --project <專案> [--force] [--rename <json>]
  --rename '{"kind":"place|person|scene|date","id":"<群組 id>","name":"新名稱"}'：只改名（空字串＝回預設名），不重算 GPS。
           '{"kind":"custom","dim":"<維度 id>","id":"<分類 id，空＝改維度名>","name":"…"}'：改 AI 分類的名稱。
  --brief [--new]：給 AI 讀的文字摘要（本機分群＋每支素材一行＋寫回格式；不含影像與絕對路徑）。--new＝只列 AI 分類後才加入的。
  --custom -|<檔>|<JSON>：AI 寫回自訂分類（bin 任務，2026-11-18）：驗證（維度 ≤6、每維度 ≤30 類、名稱 ≤12 字、素材 id／檔名要存在、
           同一維度一支素材只放一類）後存進 bin_tags.json 的 custom（上一版存 custom_prev）；格式錯不寫檔、exit 1、中文錯誤。
最後一行輸出 JSON：{ok, media:{<素材id>:{place, people:[…], faces, scene:[…], date}}, groups:{place, person, scene, date}, custom:{active, dims:[{id,label,groups:[{id,label,n,media}]}], new:[…]}|null, engine, stats}。

- 地點：影片 ffprobe 的 com.apple.quicktime.location.ISO6709／location（手機、空拍）；Sony 的 NRT 中繼（檔頭檔尾內嵌或同名 M01.XML 旁車檔）
  的 ExifGPS；照片讀 JPEG EXIF GPS（純 Python）；Mac 再問 Spotlight（mdls，HEIC 等）。距離 ≤ PLACE_M 公尺的連成同一群（single-link）。
  不連網、沒有離線地名資料：預設名＝「地點 N」，副標＝座標；改名存成錨點 {lat, lon, name}，之後重算時群中心離錨點 ≤ PLACE_M 就沿用該名（分群變了名字也不掉）。
- 人物：讀 reel/faces.json（face_detect.py 寫的）。有 people（Windows／YuNet＋SFace 向量分群）＝每個人物一群；
  每支素材也一律分「無人／單人／雙人／多人」（Mac Vision 沒有向量時只有這一層）。沒偵測過的素材歸「未分析」。
- 場景：VLM 描述（windows.json＋pipeline_out/table.csv 的 reason、state.json 的 note）抓關鍵字；沒描述＝「未分類」。不呼叫任何 AI。
快取：files.<素材id>.key＝大小:修改時間（同 reel_data._key），沒變就不重讀 GPS；人物與場景每次都從現成檔案重算（毫秒級）。"""
import csv, json, math, os, re, struct, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common
import reel_data
import xmp_sidecar as xs

VER = 1
GPS_VER = 'bin_tags.gps/%d' % VER     # .xmp 的 gps 項版本（讀 GPS 的方法變了才改）
TAGS_VER = 'bin_tags.tags/%d' % VER   # .xmp 的 tags 項（人物群組 id／名字、地點、場景、拍攝日期組、一句描述）
PLACE_M = 300.0            # 同一地點的距離門檻（公尺）
SCAN_BYTES = 4 << 20       # Sony 內嵌 NRT 中繼：檔頭、檔尾各掃這麼多
FACE_MIN_FRAC = 0.1        # 取樣裡至少這個比例有臉才算「有人」

# 場景關鍵字（中文 VLM 描述為主，英文備用）。一支素材可同時屬於多個場景；沒命中任何一個但有描述＝「其他」。
SCENES = [
    ('indoor', '室內', ['室內', '房間', '客廳', '辦公', '錄音室', '播客', '工作室', '屋內', '教室', '會議', '牆面', '攝影棚', '書房', '臥室', '廚房', 'indoor', 'room', 'studio', 'office']),
    ('outdoor', '戶外', ['戶外', '室外', '天空', '陽光', '露天', '公園', '廣場', 'outdoor', 'outside', 'sky']),
    ('street', '街景', ['街', '馬路', '道路', '巷', '城市', '建築', '車流', '行人', '騎樓', '路口', '店面', '招牌', 'street', 'city', 'road', 'building']),
    ('nature', '自然', ['山', '樹', '森林', '草', '花', '田', '自然', '風景', '雲', '日落', '日出', 'mountain', 'forest', 'tree', 'nature', 'sunset']),
    ('water', '水邊', ['海', '沙灘', '湖', '河', '溪', '瀑布', '港', '水面', 'beach', 'sea', 'ocean', 'lake', 'river']),
    ('night', '夜景', ['夜', '晚上', '燈光', '霓虹', 'night', 'neon']),
    ('food', '美食', ['食物', '料理', '餐', '咖啡', '飲料', '甜點', '吃', '菜', 'food', 'coffee', 'dish']),
    ('vehicle', '交通', ['車內', '開車', '駕駛', '自行車', '單車', '機車', '火車', '捷運', '飛機', '船', 'car', 'bike', 'train', 'vehicle']),
]
SCENE_OTHER, SCENE_NONE = ('other', '其他'), ('none', '未分類')
FACE_BUCKETS = [('none', '無人'), ('one', '單人'), ('two', '雙人'), ('many', '多人'), ('unk', '未分析')]


# ---------- 地點 ----------
_ISO = re.compile(r'([+-]\d+(?:\.\d+)?)([+-]\d+(?:\.\d+)?)')


def parse_iso6709(s):
    """'+25.0330+121.5654+012.3/' → (25.033, 121.5654)。只認十進位度（手機／空拍都是這種）。"""
    m = _ISO.search(str(s or ''))
    if not m: return None
    lat, lon = float(m.group(1)), float(m.group(2))
    return (lat, lon) if valid(lat, lon) else None


def valid(lat, lon):
    return -90 <= lat <= 90 and -180 <= lon <= 180 and not (abs(lat) < 1e-6 and abs(lon) < 1e-6)


def _dms(v):
    """Sony NRT 的 '25:1:58.123'／'25:1.9687'／'25.0330' → 度。"""
    p = [float(x) for x in str(v).strip().split(':') if x != '']
    return sum(x / (60 ** i) for i, x in enumerate(p)) if p else None


def parse_nrt(text):
    """Sony NonRealTimeMeta XML（或其中一段）裡的 ExifGPS → (lat, lon)。"""
    it = dict(re.findall(r'<Item\s+name="(\w+)"\s+value="([^"]*)"', text))
    if 'Latitude' not in it or 'Longitude' not in it: return None
    try: lat, lon = _dms(it['Latitude']), _dms(it['Longitude'])
    except ValueError: return None
    if lat is None or lon is None: return None
    if it.get('LatitudeRef', 'N').upper().startswith('S'): lat = -lat
    if it.get('LongitudeRef', 'E').upper().startswith('W'): lon = -lon
    return (lat, lon) if valid(lat, lon) else None


def sony_gps(ab):
    """內嵌 NRT（XAVC S MP4 的檔頭／檔尾）或旁車 <檔名>M01.XML。"""
    stem, _ = os.path.splitext(ab)
    for side in (stem + 'M01.XML', stem + 'M01.xml'):
        if os.path.exists(side):
            try: g = parse_nrt(open(side, encoding='utf-8', errors='replace').read())
            except OSError: g = None
            if g: return g
    try:
        sz = os.path.getsize(ab)
        with open(ab, 'rb') as fh:
            parts = [fh.read(SCAN_BYTES)]
            if sz > SCAN_BYTES: fh.seek(max(SCAN_BYTES, sz - SCAN_BYTES)); parts.append(fh.read(SCAN_BYTES))
    except OSError: return None
    for b in parts:
        i = b.find(b'ExifGPS')
        if i < 0: continue
        g = parse_nrt(b[i:i + 4000].decode('utf-8', 'replace'))
        if g: return g
    return None


def ffprobe_gps(ab, FP):
    try:
        r = subprocess.run([FP, '-v', 'error', '-show_entries', 'format_tags:stream_tags', '-of', 'json', ab], capture_output=True, timeout=30)
        j = json.loads(r.stdout.decode('utf-8', 'replace') or '{}')
    except Exception: return None
    tags = dict((j.get('format') or {}).get('tags') or {})
    for s in j.get('streams') or []: tags.update(s.get('tags') or {})
    for k, v in tags.items():
        kl = k.lower()
        if kl in ('com.apple.quicktime.location.iso6709', 'location', 'location-eng') or kl.endswith('location.iso6709'):
            g = parse_iso6709(v)
            if g: return g
    return None


def exif_gps(ab):
    """JPEG 的 EXIF GPS（APP1 → TIFF → GPS IFD），純 Python。其他格式回 None。"""
    try:
        with open(ab, 'rb') as fh: data = fh.read(256 << 10)
    except OSError: return None
    if data[:2] != b'\xff\xd8': return None
    i = 2
    while i + 4 <= len(data) and data[i] == 0xFF:
        mk, ln = data[i + 1], struct.unpack('>H', data[i + 2:i + 4])[0]
        if mk == 0xE1 and data[i + 4:i + 10] == b'Exif\x00\x00': return _tiff_gps(data[i + 10:i + 2 + ln])
        if mk == 0xDA: break
        i += 2 + ln
    return None


def _tiff_gps(t):
    try:
        e = '<' if t[:2] == b'II' else '>'
        u16 = lambda o: struct.unpack(e + 'H', t[o:o + 2])[0]
        u32 = lambda o: struct.unpack(e + 'I', t[o:o + 4])[0]
        def ifd(o):
            out = {}
            for k in range(u16(o)):
                p = o + 2 + 12 * k; out[u16(p)] = (u16(p + 2), u32(p + 4), p + 8)
            return out
        gp = ifd(u32(4)).get(0x8825)
        if not gp: return None
        g = ifd(u32(gp[2]))
        def rat3(tag):
            typ, n, vp = g[tag]; o = u32(vp)
            return [u32(o + 8 * k) / (u32(o + 8 * k + 4) or 1) for k in range(n)]
        def ref(tag):
            typ, n, vp = g[tag]; return chr(t[vp]) if n <= 4 else 'N'
        if 2 not in g or 4 not in g: return None
        la, lo = rat3(2), rat3(4)
        lat = la[0] + la[1] / 60 + la[2] / 3600; lon = lo[0] + lo[1] / 60 + lo[2] / 3600
        if 1 in g and ref(1) == 'S': lat = -lat
        if 3 in g and ref(3) == 'W': lon = -lon
        return (lat, lon) if valid(lat, lon) else None
    except Exception: return None


def mdls_gps(ab):
    if sys.platform != 'darwin': return None
    try: o = subprocess.run(['mdls', '-name', 'kMDItemLatitude', '-name', 'kMDItemLongitude', ab], capture_output=True, text=True, timeout=10).stdout
    except Exception: return None
    kv = dict(re.findall(r'(kMDItem\w+)\s*=\s*([-\d.]+)', o))
    try: lat, lon = float(kv['kMDItemLatitude']), float(kv['kMDItemLongitude'])
    except (KeyError, ValueError): return None
    return (lat, lon) if valid(lat, lon) else None


def read_gps(m, FP):
    ab = m['abs']
    if m['kind'] == 'video':
        g = ffprobe_gps(ab, FP) or sony_gps(ab)
    else:
        g = exif_gps(ab) or ffprobe_gps(ab, FP)
    return g or mdls_gps(ab)


def dist_m(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371000 * math.asin(min(1.0, math.sqrt(h)))


def cluster_places(pts, thr=PLACE_M):
    """pts：[(素材id, (lat, lon))…]（已排序）→ [[索引…]…]（single-link，依第一個成員排序）。"""
    par = list(range(len(pts)))
    def f(x):
        while par[x] != x: par[x] = par[par[x]]; x = par[x]
        return x
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            if dist_m(pts[i][1], pts[j][1]) <= thr: par[f(j)] = f(i)
    gs = {}
    for i in range(len(pts)): gs.setdefault(f(i), []).append(i)
    return sorted(gs.values(), key=lambda g: g[0])


def fmt_ll(lat, lon):
    return '%.4f, %.4f' % (lat, lon)


# ---------- 人物 ----------
def face_bucket(ent):
    """faces.json 的一支素材 → 'none'|'one'|'two'|'many'。每個取樣時間算臉數；有臉的取樣佔比 < FACE_MIN_FRAC＝無人；有人＝有臉取樣臉數的眾數（同數取大）。"""
    n = max(1, int(ent.get('n') or 0))
    per = {}
    for f in ent.get('faces') or []: per[f.get('t')] = per.get(f.get('t'), 0) + 1
    if not per or (len(per) / n < FACE_MIN_FRAC and not ent.get('still')): return 'none'
    cnt = {}
    for c in per.values(): cnt[c] = cnt.get(c, 0) + 1
    k = max(cnt, key=lambda c: (cnt[c], c))
    return 'one' if k == 1 else 'two' if k == 2 else 'many'


def load_faces(proj, media):
    try: j = common.load_json(common.rpath(proj, 'faces.json'))
    except Exception: j = {}
    if not isinstance(j, dict): j = {}
    out, engine = {}, ''
    for m in media:
        e = j.get(m['id'])
        if not isinstance(e, dict): continue
        try: k0 = reel_data._key(m['abs'])
        except OSError: continue
        if e.get('key') and not (str(e['key']) == k0 or str(e['key']).startswith(k0 + ':')): continue
        out[m['id']] = e
        if not engine and e.get('key'): engine = str(e['key']).split(':')[-1]
    people = j.get('people') if isinstance(j.get('people'), list) else []
    return out, people, engine


# ---------- 場景 ----------
def _csv(p):
    try:
        with open(p, encoding='utf-8-sig', newline='') as fh: return list(csv.DictReader(fh))
    except Exception: return []


def load_notes(proj, media):
    """跟 reel_data.merge_pipeline 同一來源，只拿描述文字（不 probe 代理檔）。"""
    by_rel = {m['rel']: m for m in media}; by_base = {}
    for m in media: by_base.setdefault(os.path.basename(m['rel']), m)
    def find(src):
        src = (src or '').replace('\\', '/'); return by_rel.get(src) or by_base.get(os.path.basename(src))
    po = os.path.join(proj, 'pipeline_out')
    table = {r.get('id'): r for r in _csv(os.path.join(po, 'table.csv'))}
    try: state = common.load_json(os.path.join(po, 'state.json'))
    except Exception: state = {}
    try: wins = common.load_json(os.path.join(proj, 'windows.json'))
    except Exception: wins = []
    notes = {}
    for w in wins if isinstance(wins, list) else []:
        m = find(w.get('source'))
        if not m: continue
        wid = str(w.get('id')); t = table.get(wid, {}); st = state.get(wid) or {} if isinstance(state, dict) else {}
        if t.get('decision') == 'pending': continue                  # 尚未分析（O3 low 窗口）：沒有畫面描述，不拿來分場景
        txt = t.get('reason') or (st.get('p2v') or {}).get('note') or (st.get('p1') or {}).get('note') or ''
        if txt: notes.setdefault(m['id'], []).append(txt)
    # 表裡有但 windows.json 沒列（舊專案）：用 source 欄對
    if not notes:
        for r in table.values():
            m = find(r.get('source'))
            if m and r.get('reason'): notes.setdefault(m['id'], []).append(r['reason'])
    return {k: '　'.join(v) for k, v in notes.items()}


def scene_of(text):
    if not (text or '').strip(): return [SCENE_NONE[0]]
    tl = text.lower()
    hit = [sid for sid, _, kws in SCENES if any(k in tl for k in kws)]
    if 'indoor' in hit and 'outdoor' in hit:                      # 兩個都有：看誰多
        ci = sum(tl.count(k) for k in SCENES[0][2]); co = sum(tl.count(k) for k in SCENES[1][2])
        hit.remove('outdoor' if ci >= co else 'indoor')
    return hit or [SCENE_OTHER[0]]


# ---------- 拍攝日期（bin 任務，本機維度） ----------
# 跨多天＝一天一類；全部同一天＝依時段分。created 是 ffprobe 的 creation_time（UTC 'Z'）或 Apple creationdate（帶時區），轉成本機時間。
SLOTS = [(4, 'dawn', '清晨'), (8, 'am', '上午'), (11, 'noon', '中午'), (14, 'pm', '下午'), (17, 'dusk', '傍晚'), (19, 'eve', '晚上'), (23, 'late', '深夜')]
WEEK = '一二三四五六日'


def local_dt(s):
    """'2026-08-21T08:21:00.000000Z'／'2026-08-21T16:21:00+0800'／'2026-08-21T16:21:00' → 本機時間 aware datetime（naive 視為本機）；讀不懂回 None。"""
    from datetime import datetime
    s = str(s or '').strip()
    if not s: return None
    s = s.replace('Z', '+00:00')
    s = re.sub(r'([+-]\d\d)(\d\d)$', r'\1:\2', s)                 # +0800 → +08:00
    s = re.sub(r'\.\d+', '', s)                                    # 去掉小數秒（3.10 的 fromisoformat 只認 3／6 位）
    try: d = datetime.fromisoformat(s)
    except ValueError: return None
    return d.astimezone()                                          # 一律回 aware：沒時區的視為本機時間（astimezone 對 naive 預設當本機），混 iPhone（帶時區）和 FX3（不帶）才能比較


def slot_of(d):
    h = d.hour; sid, lab = SLOTS[-1][1], SLOTS[-1][2]
    for start, i, l in SLOTS:
        if h >= start: sid, lab = i, l
    if h < 4: sid, lab = SLOTS[-1][1], SLOTS[-1][2]
    return sid, lab


def date_groups(media, names):
    """回 ({素材id: 群組id}, [群組…])。群組 id：'d20260821'（跨天）或 't_pm'（同一天的時段）；沒時間＝'nodate'。"""
    dts = {m['id']: local_dt(m.get('created')) for m in media}
    days = sorted({d.date() for d in dts.values() if d})
    out, groups = {}, []
    if len(days) > 1:
        for mid, d in dts.items(): out[mid] = 'd' + d.strftime('%Y%m%d') if d else 'nodate'
        for day in days:
            gid = 'd' + day.strftime('%Y%m%d'); n = sum(1 for v in out.values() if v == gid)
            groups.append({'id': gid, 'label': names.get(gid) or '%d/%d（%s）' % (day.month, day.day, WEEK[day.weekday()]), 'n': n, 'sub': day.isoformat()})
    else:
        for mid, d in dts.items(): out[mid] = 't_' + slot_of(d)[0] if d else 'nodate'
        for _, sid, lab in SLOTS:
            gid = 't_' + sid; n = sum(1 for v in out.values() if v == gid)
            if n: groups.append({'id': gid, 'label': names.get(gid) or lab, 'n': n, 'sub': days[0].isoformat() if days else ''})
    for g in groups:                                               # 副標：這組的時間範圍 HH:MM–HH:MM
        ts = sorted(d for mid, d in dts.items() if d and out[mid] == g['id'])
        if ts: g['range'] = ts[0].strftime('%H:%M') + ('–' + ts[-1].strftime('%H:%M') if ts[-1] != ts[0] else '')
    n = sum(1 for v in out.values() if v == 'nodate')
    if n: groups.append({'id': 'nodate', 'label': '沒有時間', 'n': n, 'fixed': True})
    return out, groups


# ---------- AI 自訂分類（bin 任務）：AI 在對話裡跟使用者談好分類，用 --custom 寫回 bin_tags.json 的 custom ----------
CUSTOM_MAX_DIMS, CUSTOM_MAX_GROUPS, CUSTOM_MAX_LABEL = 6, 30, 12
_CID = re.compile(r'^[a-z0-9_]{1,24}$')


def _media_resolver(media):
    """AI 給的素材代號：id（m03）、檔名（IMG_0415.MOV）或相對路徑都認；檔名重複時只認 id／路徑。"""
    by = {}
    for m in media: by[m['id']] = m['id']; by[str(m.get('rel') or '').replace('\\', '/')] = m['id']
    names = {}
    for m in media: names.setdefault(os.path.basename(str(m.get('rel') or '')).lower(), []).append(m['id'])
    def f(x):
        x = str(x or '').strip().replace('\\', '/')
        if x in by: return by[x]
        ids = names.get(os.path.basename(x).lower()) or []
        return ids[0] if len(ids) == 1 else None
    return f


def validate_custom(obj, media, old=None):
    """AI 寫回的分類 → (正規化的 custom, 報告)。格式錯誤丟 ValueError（中文訊息，AI 看得懂、可以自己修）。
    接受：{dims:[…], active?, replace?, remove?}／單一維度 {id?, label, groups}／維度陣列。
    維度 {id?, label, groups:[{id?, label, media:[id 或檔名…]}]}。同 id 的維度取代舊的，其他舊維度保留（replace:true＝全部換掉；remove:[id…]＝刪掉）。"""
    if isinstance(obj, list): obj = {'dims': obj}
    if not isinstance(obj, dict): raise ValueError('要一個 JSON 物件：{"dims":[{"label":"地點","groups":[{"label":"台北 101","media":["m01"]}]}]}')
    if 'groups' in obj and 'dims' not in obj: obj = {'dims': [obj]}
    dims_in = obj.get('dims')
    if dims_in is None and not obj.get('remove'): raise ValueError('缺 dims（維度陣列）')
    if dims_in is not None and not isinstance(dims_in, list): raise ValueError('dims 要是陣列')
    resolve = _media_resolver(media)
    rep = {'dropped': [], 'dup': [], 'unassigned': {}}
    keep = [] if obj.get('replace') or not old else [d for d in (old.get('dims') or []) if isinstance(d, dict)]
    rm = {str(x) for x in (obj.get('remove') or [])}
    keep = [d for d in keep if d.get('id') not in rm]
    new = []
    for k, d in enumerate(dims_in or []):
        if not isinstance(d, dict): raise ValueError('第 %d 個維度要是物件' % (k + 1))
        lab = str(d.get('label') or '').strip()
        if not lab: raise ValueError('第 %d 個維度缺 label（名稱，例如「地點」）' % (k + 1))
        if len(lab) > CUSTOM_MAX_LABEL: raise ValueError('維度名稱「%s」超過 %d 字' % (lab, CUSTOM_MAX_LABEL))
        did = str(d.get('id') or '').strip().lower()
        if did and not _CID.match(did): raise ValueError('維度 id「%s」只能用小寫英數與底線' % did)
        gs = d.get('groups')
        if not isinstance(gs, list) or not gs: raise ValueError('維度「%s」缺 groups（分類陣列）' % lab)
        if len(gs) > CUSTOM_MAX_GROUPS: raise ValueError('維度「%s」有 %d 類，上限 %d' % (lab, len(gs), CUSTOM_MAX_GROUPS))
        seen, groups, gids = set(), [], set()
        for j, g in enumerate(gs):
            if not isinstance(g, dict): raise ValueError('維度「%s」第 %d 類要是物件' % (lab, j + 1))
            gl = str(g.get('label') or '').strip()
            if not gl: raise ValueError('維度「%s」第 %d 類缺 label' % (lab, j + 1))
            if len(gl) > CUSTOM_MAX_LABEL: raise ValueError('分類名稱「%s」超過 %d 字' % (gl, CUSTOM_MAX_LABEL))
            gid = str(g.get('id') or '').strip().lower()
            if gid and not _CID.match(gid): raise ValueError('分類 id「%s」只能用小寫英數與底線' % gid)
            if not gid or gid in gids: gid = 'c%d' % (j + 1)
            while gid in gids: gid += '_'
            gids.add(gid)
            ms = g.get('media') or []
            if not isinstance(ms, list): raise ValueError('分類「%s」的 media 要是陣列' % gl)
            ids = []
            for x in ms:
                mid = resolve(x)
                if not mid: rep['dropped'].append(str(x)); continue
                if mid in seen: rep['dup'].append(mid); continue   # 同一維度一支素材只放一類：留第一次出現的
                seen.add(mid); ids.append(mid)
            if ids: groups.append({'id': gid, 'label': gl, 'media': ids})
        if not groups: raise ValueError('維度「%s」沒有任何素材（素材代號要用摘要裡的 id 或檔名）' % lab)
        new.append({'id': did, 'label': lab, 'groups': groups})
        rep['unassigned'][lab] = sum(1 for m in media if m['id'] not in seen)
    out, used = [], set()
    for d in keep: used.add(d['id'])
    for d in new:                                                  # 同 id 取代；沒給 id 時同名維度取代、否則給新 id
        if not d['id']:
            hit = next((o for o in keep if o.get('label') == d['label']), None)
            d['id'] = hit['id'] if hit else ''
        if not d['id']:
            i = 1
            while 'd%d' % i in used: i += 1
            d['id'] = 'd%d' % i
        used.add(d['id'])
        keep = [o for o in keep if o.get('id') != d['id']]
        out.append(d)
    dims = keep + out
    if len(dims) > CUSTOM_MAX_DIMS: raise ValueError('最多 %d 個維度（現在 %d）：用 remove 刪掉舊的，或 replace:true 全部換掉' % (CUSTOM_MAX_DIMS, len(dims)))
    if not dims: raise ValueError('刪完沒有任何維度了；要清掉 AI 分類請用 {"dims":[],"replace":true,"clear":true}')
    active = str(obj.get('active') or '').strip()
    ids = [d['id'] for d in dims]
    if active not in ids: active = out[0]['id'] if out else ((old or {}).get('active') if (old or {}).get('active') in ids else ids[0])
    return {'_ver': 1, 'at': time.strftime('%Y-%m-%d %H:%M:%S'), 'by': str(obj.get('by') or 'ai')[:20], 'active': active, 'dims': dims,
            'seen': sorted(m['id'] for m in media)}, rep


def custom_view(custom, media_ids):
    """給前端：custom 加上每類支數、每維度的「未分類」（新加入、或 AI 沒分到的）；素材已刪掉的不算。"""
    if not isinstance(custom, dict) or not custom.get('dims'): return None
    ids = set(media_ids); seen = set(custom.get('seen') or [])
    dims = []
    for d in custom['dims']:
        gs, inn = [], set()
        for g in d.get('groups') or []:
            ms = [x for x in g.get('media') or [] if x in ids]; inn.update(ms)
            if ms: gs.append({'id': g['id'], 'label': g['label'], 'n': len(ms), 'media': ms})
        rest = [x for x in ids if x not in inn]
        if rest: gs.insert(0, {'id': '_new', 'label': '未分類', 'n': len(rest), 'media': sorted(rest), 'fixed': True})
        dims.append({'id': d['id'], 'label': d['label'], 'groups': gs})
    return {'active': custom.get('active'), 'dims': dims, 'at': custom.get('at'), 'new': sorted(x for x in ids if x not in seen)}


# ---------- 主流程 ----------
def build(proj, force=False, rename=None):
    t0 = time.time()
    spec = common.load_spec(proj)
    _, FP = reel_data.tools()
    media, _w = reel_data.load_media(proj, spec, thumbs=False, strips=False)
    media = [m for m in media if not m.get('error') and m.get('kind') in ('video', 'image')]
    path = common.rpath(proj, 'bin_tags.json'); os.makedirs(os.path.dirname(path), exist_ok=True)
    try: doc = common.load_json(path)
    except Exception: doc = {}
    if not isinstance(doc, dict) or doc.get('_ver') != VER: doc = {}
    files = doc.get('files') if isinstance(doc.get('files'), dict) else {}

    # 地點（有快取）
    stats = {'gps_read': 0, 'gps_cached': 0, 'gps_xmp': 0, 'xmp_write': 0}
    todo = []
    for m in media:
        try: key = reel_data._key(m['abs'])
        except OSError: continue
        c = files.get(m['id'])
        if not force and isinstance(c, dict) and c.get('key') == key: stats['gps_cached'] += 1
        else: todo.append((m, key))
    recs = {}                                                      # 素材旁邊的 .xmp（0.5.87）：先讀，有就不重讀 GPS（搬檔／新專案也對得上）
    def rec_of(m):
        if m['id'] not in recs:
            try: recs[m['id']] = xs.load(m['abs'], proj)
            except Exception: recs[m['id']] = None
        return recs[m['id']]
    for i, (m, key) in enumerate(todo):
        if len(todo) > 3 and not QUIET: emit(stage='tags', progress=round(i / len(todo), 3), i=i, n=len(todo))
        x = None if force else xs.get(m['abs'], proj, 'gps', GPS_VER, rec_of(m))
        if isinstance(x, dict) and 'll' in x:
            files[m['id']] = {'key': key, 'gps': x['ll']}; stats['gps_xmp'] += 1; continue
        g = read_gps(m, FP)
        files[m['id']] = {'key': key, 'gps': [round(g[0], 6), round(g[1], 6)] if g else None}
        stats['gps_read'] += 1
    ids = {m['id'] for m in media}
    files = {k: v for k, v in files.items() if k in ids}

    names = load_names(path)                                       # GPS 讀完才讀名稱：背景重算時剛好有人改名，不會被蓋回舊名
    if not names['place']:                                         # 新專案（或搬檔後）還沒有地名：沿用 .xmp 記的地名（使用者改過名的才算）
        for m in media:
            pl = ((xs.get(m['abs'], proj, 'tags', TAGS_VER, rec_of(m)) or {}).get('place') or {})
            if pl.get('named') and pl.get('name') and isinstance(pl.get('lat'), (int, float)) and isinstance(pl.get('lon'), (int, float)) \
                    and not any(dist_m((a['lat'], a['lon']), (pl['lat'], pl['lon'])) <= PLACE_M for a in names['place']):
                names['place'].append({'lat': pl['lat'], 'lon': pl['lon'], 'name': str(pl['name'])[:40]})
    faces, people, engine = load_faces(proj, media)
    notes = load_notes(proj, media)
    out = {m['id']: {'place': '', 'people': [], 'faces': 'unk', 'scene': [], 'date': ''} for m in media}

    # 人物
    pnames = {}
    for p in people:
        pid = p.get('id')
        if not pid: continue
        pnames[pid] = p
        for mid in (p.get('media') or {}):
            if mid in out: out[mid]['people'].append(pid)
    for mid, e in faces.items(): out[mid]['faces'] = face_bucket(e)

    # 場景
    for m in media: out[m['id']]['scene'] = scene_of(notes.get(m['id'], ''))

    # 地點分群（依拍攝時間排序，群號才穩定）
    order = sorted(media, key=lambda m: (m.get('created') or '', m['rel']))
    pts = [(m['id'], tuple(files[m['id']]['gps'])) for m in order if (files.get(m['id']) or {}).get('gps')]
    if rename and rename.get('kind') == 'place':                  # 改名：先把錨點寫好（id＝群中心座標）
        names['place'] = apply_place_rename(names['place'], rename)
    place_groups = []
    for k, g in enumerate(cluster_places(pts)):
        lat = sum(pts[i][1][0] for i in g) / len(g); lon = sum(pts[i][1][1] for i in g) / len(g)
        gid = 'g%.4f_%.4f' % (lat, lon)
        nm = ''
        for a in names['place']:
            if dist_m((a['lat'], a['lon']), (lat, lon)) <= PLACE_M or any(dist_m((a['lat'], a['lon']), pts[i][1]) <= PLACE_M / 3 for i in g): nm = a['name']; break
        for i in g: out[pts[i][0]]['place'] = gid
        place_groups.append({'id': gid, 'label': nm or '地點 %d' % (k + 1), 'sub': fmt_ll(lat, lon), 'n': len(g), 'lat': round(lat, 6), 'lon': round(lon, 6), 'named': bool(nm)})
    nogps = [mid for mid, v in out.items() if not v['place']]
    for mid in nogps: out[mid]['place'] = 'nogps'
    if nogps: place_groups.append({'id': 'nogps', 'label': '沒有座標', 'n': len(nogps), 'fixed': True})

    if rename and rename.get('kind') in ('person', 'scene'):
        tgt = names[rename['kind']]; nm = str(rename.get('name') or '').strip()[:40]
        if nm: tgt[str(rename.get('id'))] = nm
        else: tgt.pop(str(rename.get('id')), None)
    person_groups = []
    for pid, p in pnames.items():
        n = sum(1 for v in out.values() if pid in v['people'])
        if n: person_groups.append({'id': pid, 'label': names['person'].get(pid) or '人物 %s' % pid.lstrip('p'), 'n': n, 'thumb': os.path.join(proj, p['thumb']).replace('\\', '/') if p.get('thumb') and os.path.exists(os.path.join(proj, p['thumb'])) else '', 'person': True})
    for bid, lab in FACE_BUCKETS:
        n = sum(1 for v in out.values() if v['faces'] == bid)
        if n: person_groups.append({'id': 'f_' + bid, 'label': names['person'].get('f_' + bid) or lab, 'n': n})
    scene_groups = []
    for sid, lab in [(s[0], s[1]) for s in SCENES] + [SCENE_OTHER, SCENE_NONE]:
        n = sum(1 for v in out.values() if sid in v['scene'])
        if n: scene_groups.append({'id': sid, 'label': names['scene'].get(sid) or lab, 'n': n})

    # 拍攝日期（跨天＝每天一類；同一天＝時段）
    if rename and rename.get('kind') == 'date':
        nm = str(rename.get('name') or '').strip()[:40]
        if nm: names['date'][str(rename.get('id'))] = nm
        else: names['date'].pop(str(rename.get('id')), None)
    dmap, date_groups_ = date_groups(media, names['date'])
    for mid, g in dmap.items(): out[mid]['date'] = g

    custom = load_custom(path)                                     # AI 自訂分類：跟 names 一樣最後才讀，背景重算不會蓋掉剛寫回的
    if rename and rename.get('kind') == 'custom' and custom:
        nm = str(rename.get('name') or '').strip()[:CUSTOM_MAX_LABEL]
        for d in custom.get('dims') or []:
            if d.get('id') != rename.get('dim'): continue
            if not rename.get('id'): d['label'] = nm or d['label']
            for g in d.get('groups') or []:
                if g.get('id') == rename.get('id') and nm: g['label'] = nm
    doc = {'_ver': VER, 'at': time.strftime('%Y-%m-%d %H:%M:%S'), 'engine': engine, 'files': files, 'names': names,
           'media': out, 'groups': {'person': person_groups, 'scene': scene_groups, 'place': place_groups, 'date': date_groups_}}
    if custom: doc['custom'] = custom
    prev = load_custom(path, 'custom_prev')
    if prev: doc['custom_prev'] = prev
    save(path, doc)
    write_xmp(proj, spec, media, out, doc['groups'], files, notes, rec_of, stats)
    stats['media'] = len(media); stats['faces'] = len(faces); stats['notes'] = len(notes); stats['gps'] = len(pts)
    return {'ok': True, 'media': out, 'groups': doc['groups'], 'custom': custom_view(custom, [m['id'] for m in media]), 'engine': engine, 'people_vec': bool(people), 'stats': stats, 'elapsed_s': round(time.time() - t0, 2)}


def _first_sentence(t, n=60):
    t = re.sub(r'\s+', ' ', str(t or '')).strip()
    m = re.match(r'^(.+?[。！？!?.])(\s|$)', t)
    return (m.group(1) if m else t)[:n]


def write_xmp(proj, spec, media, out, groups, files, notes, rec_of, stats):
    """每支素材的 .xmp（0.5.87）：probe（reel/cache.json 現成的 ffprobe 結果）、gps、tags（人物群組 id／名字、地點、場景、日期組、一句描述）。
    資料沒變就不寫（xmp_sidecar.put 自己比）。專案設定 media.xmp_embed 開著＝簡短標籤也寫進檔案內部。"""
    try: pc = common.load_json(common.rpath(proj, 'cache.json'))
    except Exception: pc = {}
    lab = {k: {g['id']: g for g in groups.get(k) or []} for k in groups}
    embed = bool(((spec.get('media') or {}).get('xmp_embed')))
    for m in media:
        t = out.get(m['id']) or {}
        pg = lab['place'].get(t.get('place')) or {}
        tags = {'people': [{'id': p, 'name': (lab['person'].get(p) or {}).get('label', '')} for p in t.get('people') or []],
                'faces': t.get('faces'),
                'place': ({'id': pg['id'], 'name': pg['label'], 'lat': pg.get('lat'), 'lon': pg.get('lon'), 'named': bool(pg.get('named'))} if pg and not pg.get('fixed') else None),
                'scene': [{'id': x, 'label': (lab['scene'].get(x) or {}).get('label', x)} for x in t.get('scene') or [] if x != SCENE_NONE[0]],
                'date': t.get('date'), 'desc': _first_sentence(notes.get(m['id'], ''))}
        up = {'gps': (GPS_VER, {'ll': (files.get(m['id']) or {}).get('gps')}), 'tags': (TAGS_VER, tags)}
        c = pc.get(m['rel']) if isinstance(pc, dict) else None
        if isinstance(c, dict) and c.get('key') and not c.get('error'):
            up['probe'] = (reel_data.PROBE_VER, reel_data.probe_public(c))
        try:
            before = xs.STATS['write'] + xs.STATS['write_cache']
            xs.put(m['abs'], proj, up, rec=rec_of(m))
            stats['xmp_write'] += xs.STATS['write'] + xs.STATS['write_cache'] - before
            if embed:
                r = xs.embed(m['abs'], proj, ffprobe=reel_data.tools()[1])
                if not r.get('skip'): stats['embed'] = stats.get('embed', 0) + 1
                elif r.get('why') and r.get('why') != xs.LOG_TX['embedSame']: stats.setdefault('embed_skip', {})[m['id']] = r['why']
        except Exception as e:
            stats.setdefault('xmp_err', []).append('%s：%s' % (m['rel'], str(e)[:120]))


def apply_place_rename(anchors, rename):
    """id＝'g<lat>_<lon>'（群中心）。同位置舊錨點先拿掉；名稱空＝回預設。"""
    m = re.match(r'g(-?[\d.]+)_(-?[\d.]+)$', str(rename.get('id') or ''))
    if not m: return anchors
    lat, lon = float(m.group(1)), float(m.group(2))
    anchors = [a for a in anchors if dist_m((a['lat'], a['lon']), (lat, lon)) > PLACE_M]
    nm = str(rename.get('name') or '').strip()[:40]
    if nm: anchors.append({'lat': lat, 'lon': lon, 'name': nm})
    return anchors


def load_names(path):
    try: n = common.load_json(path).get('names')
    except Exception: n = None
    n = n if isinstance(n, dict) else {}
    return {'place': list(n.get('place') or []), 'person': dict(n.get('person') or {}), 'scene': dict(n.get('scene') or {}), 'date': dict(n.get('date') or {})}


def load_custom(path, key='custom'):
    try: c = common.load_json(path).get(key)
    except Exception: c = None
    return c if isinstance(c, dict) and isinstance(c.get('dims'), list) and c['dims'] else None


def save(path, doc):
    with open(path + '.part', 'w', encoding='utf-8') as fh: json.dump(doc, fh, ensure_ascii=False)
    os.replace(path + '.part', path)


def emit(**k):
    sys.stdout.write(json.dumps(k, ensure_ascii=False) + '\n'); sys.stdout.flush()


QUIET = False


def _media(proj):
    spec = common.load_spec(proj)
    media, _w = reel_data.load_media(proj, spec, thumbs=False, strips=False)
    return [m for m in media if not m.get('error') and m.get('kind') in ('video', 'image')]


def write_custom(proj, obj):
    """AI 寫回：驗證 → bin_tags.json 的 custom（舊的一版存 custom_prev）。{"clear":true}＝清掉 AI 分類。回報告。"""
    path = common.rpath(proj, 'bin_tags.json')
    if not os.path.exists(path):
        global QUIET; QUIET = True; build(proj)
    doc = common.load_json(path)
    media = _media(proj)
    old = doc.get('custom') if isinstance(doc.get('custom'), dict) else None
    if isinstance(obj, dict) and obj.get('clear'):
        if old: doc['custom_prev'] = old
        doc.pop('custom', None); save(path, doc)
        return {'ok': True, 'cleared': True}
    custom, rep = validate_custom(obj, media, old)
    doc = common.load_json(path)                                   # 驗證期間背景重算可能寫過：重讀再合併
    if old: doc['custom_prev'] = old
    doc['custom'] = custom
    save(path, doc)
    summ = [{'id': d['id'], 'label': d['label'], 'groups': ['%s %d' % (g['label'], len(g['media'])) for g in d['groups']]} for d in custom['dims']]
    return {'ok': True, 'active': custom['active'], 'dims': summ, 'dropped': rep['dropped'], 'dup': rep['dup'], 'unassigned': rep['unassigned']}


def _orient(m):
    w, h = m.get('disp_w') or m.get('w') or 0, m.get('disp_h') or m.get('h') or 0
    if m.get('orient'): return {'v': '直', 'h': '橫', 'sq': '方'}.get(m['orient'], '')
    if not (w and h): return ''
    return '方' if abs(w / h - 1) < 0.08 else ('橫' if w > h else '直')


def _dur(s):
    s = int(round(float(s or 0)))
    return '%d:%02d' % (s // 60, s % 60)


def brief(proj, only_new=False):
    """給 AI 讀的文字摘要（不含影像、不含絕對路徑）：本機分群表＋每支素材一行＋寫回格式。"""
    global QUIET; QUIET = True
    r = build(proj)
    media = _media(proj)
    notes = load_notes(proj, media)
    T, G = r['media'], r['groups']
    lab = {k: {g['id']: g['label'] + (('(' + g['sub'] + ')') if k == 'place' and g.get('sub') else '') for g in G.get(k) or []} for k in G}
    cv = r.get('custom'); new = set(cv['new']) if cv else set()
    L = ['# 素材摘要（' + common.app_name() + ' 素材庫；只有文字，沒有影像）', '專案：%s　素材 %d 支' % (os.path.basename(proj), len(media)), '', '## 本機自動分群']
    for k, nm in (('place', '地點'), ('person', '人物'), ('scene', '場景'), ('date', '拍攝日期')):
        gs = G.get(k) or []
        if gs: L.append('- %s：%s' % (nm, '、'.join('%s %d' % (lab[k][g['id']], g['n']) for g in gs)))
    if cv:
        L += ['', '## 目前的 AI 分類（使用者看得到的）']
        for d in cv['dims']: L.append('- %s [id=%s]%s：%s' % (d['label'], d['id'], '（使用中）' if d['id'] == cv['active'] else '', '、'.join('%s [id=%s] %d' % (g['label'], g['id'], g['n']) for g in d['groups'])))
    L += ['', '## 素材（id｜檔名｜拍攝時間｜長度｜方向｜地點｜人物｜場景｜畫面描述）' + ('；＊＝AI 分類之後才加入的新素材' if cv else '')]
    for m in sorted(media, key=lambda x: (x.get('created') or '', x.get('rel') or '')):
        if only_new and cv and m['id'] not in new: continue
        t = T.get(m['id']) or {}
        d = local_dt(m.get('created'))
        ppl = [lab['person'].get(p, p) for p in t.get('people') or []] + ([lab['person'].get('f_' + t['faces'], '')] if t.get('faces') else [])
        desc = re.sub(r'\s+', ' ', notes.get(m['id'], ''))[:80]
        sp = re.sub(r'\s+', ' ', str(m.get('speech') or ''))[:30]
        L.append('｜'.join([('＊' if m['id'] in new else '') + m['id'], os.path.basename(str(m.get('rel') or '')), d.strftime('%Y-%m-%d %H:%M') if d else '', _dur(m.get('dur')) if m.get('kind') == 'video' else '照片', _orient(m),
                           lab['place'].get(t.get('place'), ''), '・'.join(x for x in ppl if x), '・'.join(lab['scene'].get(x, x) for x in t.get('scene') or []), desc + (('　語音：' + sp) if sp else '')]))
    L += ['', '## 寫回（使用者同意方案後）',
          '把 JSON 從標準輸入給：python -I core/bin_tags.py --project <專案資料夾> --custom -',
          '格式：{"dims":[{"id":"loc","label":"地點","groups":[{"label":"台北 101","media":["m01","IMG_0415.MOV"]}]}],"active":"loc"}',
          '規則：維度最多 %d 個、每個維度最多 %d 類、名稱最多 %d 字；media 用上面的 id 或檔名；同一維度一支素材只放一類；沒分到的素材會顯示在「未分類」。' % (CUSTOM_MAX_DIMS, CUSTOM_MAX_GROUPS, CUSTOM_MAX_LABEL),
          '同 id 的維度會被取代、其他維度保留；{"remove":["loc"]} 刪一個維度；"replace":true 全部換掉；{"clear":true} 清掉 AI 分類。上一版自動存在 custom_prev（要復原就把它讀出來再寫回）。',
          '寫回後素材庫會立刻更新；回覆使用者時列出每類支數。']
    return '\n'.join(L)


def main():
    proj, args = common.parse_project()
    rename = None
    if '--brief' in args:
        sys.stdout.write(brief(proj, only_new='--new' in args) + '\n'); return
    if '--custom' in args:
        i = args.index('--custom'); src = args[i + 1] if i + 1 < len(args) else '-'
        try:
            raw = sys.stdin.buffer.read().decode('utf-8-sig') if src == '-' else (open(src, encoding='utf-8').read() if os.path.exists(src) else src)
            obj = json.loads(raw)
        except Exception as e: emit(ok=False, error='--custom 讀不到 JSON：%s' % e); sys.exit(1)
        try: r = write_custom(proj, obj)
        except ValueError as e: emit(ok=False, error=str(e)); sys.exit(1)
        emit(**r); return
    if '--rename' in args:
        i = args.index('--rename')
        try: rename = json.loads(args[i + 1])
        except Exception: emit(ok=False, error='--rename 要 JSON'); sys.exit(1)
        if not isinstance(rename, dict) or rename.get('kind') not in ('place', 'person', 'scene', 'date', 'custom') or not (rename.get('id') or rename.get('kind') == 'custom'):
            emit(ok=False, error='--rename 要 {kind, id, name}'); sys.exit(1)
    r = build(proj, force='--force' in args, rename=rename)
    xs.count_log('bin_tags', run=r['stats']['gps_read'], xmp=r['stats']['gps_xmp'], probed=reel_data.XSTAT['probed'], probe_xmp=reel_data.XSTAT['probe_xmp'])
    r['xmp_notice'] = xs.notice(proj)                              # 素材資料夾唯讀的提示（一次）；--brief／--custom 不消耗
    emit(**r)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    try: main()
    except SystemExit: raise
    except Exception as e:
        emit(ok=False, error='bin_tags 失敗：%s' % e)
        sys.exit(1)
