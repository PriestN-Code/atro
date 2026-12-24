"""Reels 剪輯頁的資料：掃素材（遞迴、影片＋照片）、ffprobe 中繼資料（旋轉、VFR）、縮圖／縮圖條快取、合併 REEL 流程結果、故事。
python -I core/reel_data.py --project <專案資料夾> [--no-thumbs] [--strips-only] [--strips-bg]
最後一行輸出 reel_data JSON（欄位見 REEL_BRIEF 資料合約）。快取：<專案>/reel/cache.json（ffprobe）、<專案>/reel/thumbs/（縮圖、縮圖條）。
故事：<專案>/reel/story.json；沒有就由 cutlist.json（沒有就 cutlist_draft.json）轉出初版。
音樂（R5）：music＝<專案>/reel/music.json（使用者欄位）＋ffprobe 長度＋節拍快取（reel/beats/*.json 的 file 欄位、reel/beats_index.json）；
beat_grid 同在 music.json；media[].faces＝<專案>/reel/faces.json（face_detect.py 寫的，檔案大小／修改時間對得上才用）。"""
import csv, hashlib, json, math, os, re, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common
import reel_audio
import xmp_sidecar as xs


def _replace_retry(src, dst):
    """os.replace；Windows 目標正被別的程序讀取（PermissionError）時重試 3 次（w43：loud 測試 cache.json WinError 5）。"""
    for i in range(3):
        try: return os.replace(src, dst)
        except PermissionError:
            if i == 2: raise
            time.sleep(0.15 * (i + 1))

VIDEO_EXT = set(common.SCAN_RULES['reel']['video'])   # flow92：副檔名跟 core/scan_rules.json 同一份（原本多一個 .ts：會撞 TypeScript 檔，拿掉）
IMAGE_EXT = set(common.SCAN_RULES['reel']['image'])
IMAGE_DUR = 10.0            # 照片沒有長度：給 10 秒可用範圍（in/out 在 0～10 之間任選）
THUMB_H = 320               # 縮圖長邊
STRIP_H = 96                # 縮圖條每格高度
STRIP_N = 10                # 縮圖條最少格數
STRIP_N_MAX = 120           # 最多格數（約每秒一格）
STRIP_MAX_W = 60000         # 縮圖條總寬上限（JPEG 上限 65500）
SHORT_S = 1.0
STRIP_INLINE = 4            # 縮圖條缺幾支以內就地做（4K 一支約 8 秒）；更多就丟背景
CACHE_VER = 4
PROBE_VER = 'reel_data.probe/%d' % CACHE_VER   # 素材旁邊 .xmp 的 probe 項（0.5.87）：ffprobe 結果，版本同才沿用
PROBE_KEYS = ('w', 'h', 'rot', 'fps', 'r_fps', 'vfr', 'dur', 'codec', 'has_audio', 'created', 'make', 'model', 'error')   # make／model（grp88）：拍攝裝置；舊快取沒有這兩欄＝還沒讀過（''＝讀過但讀不到）
XSTAT = {'probed': 0, 'probe_xmp': 0}
MAX_FF = 2                  # 全域同時最多幾個 ffmpeg（記憶體規則：4K 解碼很吃記憶體）
FF_THREADS = 2              # 每個 ffmpeg 的解碼執行緒（執行緒越多、幀緩衝越多）
HWDEC = False               # 縮圖／縮圖條用不用 VideoToolbox 解碼（見 _hw；多個 VT 解碼同時開會吃掉數 GB）


def tools():
    t = common.load_tools()
    return t.get('ffmpeg', 'ffmpeg'), t.get('ffprobe', 'ffprobe')


def media_id(rel):
    return 'm' + hashlib.sha1(rel.replace('\\', '/').encode('utf-8')).hexdigest()[:8]


def probe_public(c):
    """cache.json 的一筆 → 寫進 .xmp 的 probe 資料（不含快取鍵與縮圖狀態）。"""
    return {k: c.get(k) for k in PROBE_KEYS if k in c}


def scan(root):
    """列出素材（相對路徑）。flow92：規則（副檔名、層數、略過資料夾、卡片結構白名單、代理檔）跟訪談／確認視窗同一份＝core/scan_rules.json（common.scan_media）；
    只收影片與照片（音檔、不支援格式不是短片素材庫的東西）。層數也統一為最多三層（原本不限層數；卡片結構 DCIM、PRIVATE/M4ROOT/CLIP、AVCHD/BDMV/STREAM、.TAKE 不受限）。"""
    out = []
    for x in common.scan_media(root, 'reel'):
        if x['kind'] in ('video', 'image') and not xs.is_sidecar(x['rel'].rsplit('/', 1)[-1]):
            out.append((x['rel'], os.path.join(root, x['rel']), x['kind']))
    return out


def _rate(s):
    try:
        n, d = (s or '0/0').split('/') if '/' in (s or '') else (s, 1)
        n, d = float(n), float(d)
        return n / d if d else 0.0
    except Exception: return 0.0


def _rotation(st):
    """回傳「顯示時要順時針轉幾度」：displaymatrix 的 rotation（-90＝要順轉 90）與舊式 tags.rotate（90＝順轉 90）。"""
    for sd in st.get('side_data_list') or []:
        if 'rotation' in sd:
            try: return int(round(-float(sd['rotation']))) % 360
            except Exception: pass
    r = (st.get('tags') or {}).get('rotate')
    if r not in (None, ''):
        try: return int(round(float(r))) % 360
        except Exception: pass
    return 0


EXIF_ROT = {3: 180, 6: 90, 8: 270, 5: 90, 7: 270}


def _image_rot(ab):
    try:
        from PIL import Image
        with Image.open(ab) as im:
            return EXIF_ROT.get(im.getexif().get(274, 1), 0), im.size
    except Exception:
        return None, None


def _tag(tags, *names):
    """tags 字典裡依序找第一個有值的鍵（不分大小寫）。"""
    low = {str(k).lower(): v for k, v in (tags or {}).items()}
    for n in names:
        v = low.get(n.lower())
        if v and str(v).strip(): return str(v).strip()
    return ''


def read_device(ab, tags, streams):
    """拍攝裝置 (make, model)：QuickTime（iPhone）／Android／一般 make-model 標籤 → Sony NRT 旁檔（CxxxxM01.XML）→ GoPro 編碼器名；都沒有＝('', '')。"""
    mk = _tag(tags, 'com.apple.quicktime.make', 'make', 'com.android.manufacturer', 'manufacturer')
    md = _tag(tags, 'com.apple.quicktime.model', 'model', 'com.android.model', 'model_name', 'modelname')
    if not (mk or md):
        stem = os.path.splitext(ab)[0]
        for side in (stem + 'M01.XML', stem + 'M01.xml'):                       # Sony XAVC：CLIP/C0001.MP4 旁邊的 C0001M01.XML <Device manufacturer=… modelName=…/>
            try:
                if os.path.isfile(side):
                    x = open(side, 'rb').read(65536).decode('utf-8', 'replace')
                    a = re.search(r'<Device\b[^>]*?manufacturer="([^"]*)"', x); b = re.search(r'<Device\b[^>]*?modelName="([^"]*)"', x)
                    if a or b: mk, md = (a.group(1) if a else ''), (b.group(1) if b else ''); break
            except Exception: pass
    if not (mk or md):
        hints = ' '.join([_tag(tags, 'encoder')] + [str((s.get('tags') or {}).get('handler_name', '')) + ' ' + str((s.get('tags') or {}).get('encoder', '')) for s in (streams or [])])
        if re.search(r'gopro', hints, re.I): mk = 'GoPro'
    return mk, md


def device_name(mk, md):
    """顯示名稱簡化：去公司尾綴、全大寫的廠牌轉首字大寫、型號已含廠牌就不重複。例：Apple iPhone 15 Pro、Sony ILME-FX3、GoPro。"""
    mk = re.sub(r'[,\s]*\b(corporation|corp\.?|co\.?,?\s*ltd\.?|inc\.?|ltd\.?|company)\b\.?', '', (mk or '').strip(), flags=re.I).strip(' ,.')
    md = re.sub(r'\s+', ' ', (md or '').strip())
    if mk.isupper() and len(mk) > 4: mk = mk.title()
    if mk and md.lower().startswith(mk.lower()): return md
    return ' '.join(x for x in (mk, md) if x)


def probe(ab, kind, FP):
    """ffprobe 一個檔：w/h（原始編碼尺寸）、rot、fps、vfr、codec、has_audio、dur、created。失敗回 {'error':…}。"""
    info = {'w': 0, 'h': 0, 'rot': 0, 'fps': 0.0, 'r_fps': 0.0, 'vfr': False, 'dur': 0.0, 'codec': '', 'has_audio': False, 'created': '', 'make': '', 'model': '', 'error': ''}
    try:
        r = subprocess.run([FP, '-v', 'error', '-show_streams', '-show_format', '-of', 'json', ab], capture_output=True, timeout=60)
        j = json.loads(r.stdout.decode('utf-8', 'replace') or '{}')
    except Exception as e:
        j = {}; info['error'] = 'ffprobe 失敗：%s' % e
    streams = j.get('streams') or []; fmt = j.get('format') or {}
    vs = [s for s in streams if s.get('codec_type') == 'video' and not (s.get('disposition') or {}).get('attached_pic')]
    if kind == 'image' and not vs: vs = [s for s in streams if s.get('codec_type') == 'video']
    if vs:
        v = max(vs, key=lambda s: (s.get('width') or 0) * (s.get('height') or 0)) if kind == 'image' else vs[0]
        info['w'], info['h'] = int(v.get('width') or 0), int(v.get('height') or 0)
        info['codec'] = v.get('codec_name', '')
        if (v.get('codec_name') == 'prores') and v.get('profile'): info['codec'] = 'prores ' + str(v['profile']).lower()
        info['rot'] = _rotation(v)
        if kind == 'video':
            rf, af = _rate(v.get('r_frame_rate')), _rate(v.get('avg_frame_rate'))
            info['r_fps'] = round(rf, 3)
            info['fps'] = round(af if 1 <= af <= 1000 else rf, 3)
            info['vfr'] = bool(rf and af and abs(rf - af) / max(rf, af) > 0.01)
            try: info['dur'] = round(float(v.get('duration') or fmt.get('duration') or 0), 3)
            except Exception: info['dur'] = 0.0
    elif not info['error']:
        info['error'] = '讀不到影像軌'
    info['has_audio'] = any(s.get('codec_type') == 'audio' for s in streams)
    if kind == 'image':
        info['has_audio'] = False; info['dur'] = IMAGE_DUR
        rot, size = _image_rot(ab)
        if rot is not None:
            info['rot'] = rot
            if not info['w'] and size: info['w'], info['h'] = size; info['error'] = ''
        heic = os.path.splitext(ab)[1].lower() in ('.heic', '.heif')     # HEIC：ffprobe 只看到 512×512 的拼貼格，尺寸要問 sips
        if heic: info['w'] = info['h'] = 0
        if not info['w'] and sys.platform == 'darwin':                       # HEIC 等 ffprobe 讀不到：用 sips
            try:
                o = subprocess.run(['sips', '-g', 'pixelWidth', '-g', 'pixelHeight', ab], capture_output=True, text=True, timeout=20).stdout
                kv = dict(l.strip().split(': ', 1) for l in o.splitlines() if ': ' in l)
                info['w'], info['h'] = int(kv.get('pixelWidth', 0)), int(kv.get('pixelHeight', 0))
                if info['w']: info['error'] = ''; info['codec'] = info['codec'] or os.path.splitext(ab)[1][1:].lower()
            except Exception: pass
    tags = dict(fmt.get('tags') or {})
    for s in vs[:1]: tags.update({k: x for k, x in (s.get('tags') or {}).items() if k not in tags})
    ct = tags.get('com.apple.quicktime.creationdate') or tags.get('creation_time') or ''
    info['created'] = ct or datetime.fromtimestamp(os.path.getmtime(ab)).isoformat(timespec='seconds')
    info['make'], info['model'] = read_device(ab, tags, streams)
    return info


ALPHA_PF = ('yuva', 'rgba', 'argb', 'bgra', 'abgr', 'ya', 'gbrap', 'pal8')   # 有 alpha 的 pix_fmt 前綴（make_proxies.ov_probe 同一份）
ANIM_CODECS = ('gif', 'apng', 'webp_anim', 'webp')
VPX_DEC = {'vp9': 'libvpx-vp9', 'vp8': 'libvpx'}                           # ffmpeg 內建 VP8／VP9 解碼器不解 alpha（gotchas n2）


_DECS = {}


def has_dec(name, FF=None):
    """這支 ffmpeg 有沒有這個解碼器（Windows 版不一定有 libvpx）。make_proxies／reel_render／reel_xml／縮圖共用這一份（alphafix Y5）。"""
    if FF is None: FF = tools()[0]
    if (FF, name) not in _DECS:
        try: _DECS[(FF, name)] = (' %s ' % name) in subprocess.run([FF, '-hide_banner', '-decoders'], capture_output=True, text=True, timeout=30).stdout
        except Exception: _DECS[(FF, name)] = False
    return _DECS[(FF, name)]


def vpx_dec(codec, alpha, FF=None):
    """透明 WebM 要指定 libvpx 才解得出 alpha → ['-c:v', libvpx…]；不透明、不是 VP8／VP9、或這支 ffmpeg 沒有 libvpx＝[]（退內建解碼器＝沒有 alpha，跟以前一樣，不會 Unknown decoder）。"""
    c = str(codec or '').split(' ')[0].lower()
    return ['-c:v', VPX_DEC[c]] if alpha and c in VPX_DEC and has_dec(VPX_DEC[c], FF) else []


def _alpha_min(FF, ab, dec=(), ts=(None,), allf=False):
    """回 alpha 最小值（縮小時用 area 平均：一塊透明區一定拉低）；解不出回 None。
    ts＝要看的時間點（None＝第 1 格；alphafix G5：影片看頭／中／尾三格，第 1 格不透明、後面才透明的也抓得到）；allf＝動圖每格都看。"""
    vals = []
    for t in ts:
        raw = _ff([FF, '-v', 'error'] + (['-ss', '%.3f' % t] if t else []) + list(dec) + ['-i', ab, '-map', '0:v:0', '-frames:v', '600' if allf else '1', '-vf', "alphaextract,scale='min(256,iw)':-2:flags=area", '-f', 'rawvideo', '-pix_fmt', 'gray', '-'], out=True)
        if raw: vals.append(min(raw))
    return min(vals) if vals else None


def premul_guess(FF, ab, dec=(), ts=(None,), allf=False):
    """alpha2（計畫 §三-5）：透明素材的顏色是不是「預乘」（AE「預乘（黑色）」輸出；當 straight 疊會有黑邊）。
    取幾格縮小（最近鄰，不混像素）看半透明像素（8≤A≤247）：有 max(R,G,B) > A+2 的＝一定是 straight；全部 ≤A+2 且「亮的」（max≥A/2、A≥32）夠多（≥20）＝premul；
    其他（全是暗色、半透明太少）＝看不出來 → False（當 straight＝舊行為）。"""
    over = semi = bright = 0
    for t in ts:
        raw = _ff([FF, '-v', 'error'] + (['-ss', '%.3f' % t] if t else []) + list(dec) + ['-i', ab, '-map', '0:v:0', '-frames:v', '60' if allf else '1', '-vf', "scale='min(256,iw)':-2:flags=neighbor,format=rgba", '-f', 'rawvideo', '-pix_fmt', 'rgba', '-'], True)
        for i in range(0, len(raw) - 3, 4):
            a = raw[i + 3]
            if a < 8 or a > 247: continue
            m = max(raw[i], raw[i + 1], raw[i + 2]); semi += 1
            if m > a + 2: over += 1
            elif a >= 32 and m * 2 >= a: bright += 1
    return semi > 0 and over * 500 <= semi and bright >= 20                   # 容許 0.2% 雜訊（YUV 來源轉回 RGB 會差 1～2 階）


def alpha_info(ab, kind, FP=None, FF=None):
    """alpha1（計畫_透明素材疊加 §三）：素材有沒有透明、是不是動圖 → {'alpha', 'anim', 'anim_dur', 'anim_n'}。
    規則一份（make_proxies、reel_render、reel_xml 都呼叫這裡，JS 只讀 media 欄位）：
    ①pix_fmt 前綴 ALPHA_PF → 解 1 格看 alpha 是不是全 255（全 255＝當不透明：ProRes 4444 沒帶 alpha、PNG 截圖）；
    ②WebM：stream tag alpha_mode=1（pix_fmt 永遠 yuv420p）；③HEVC：容器看不出來，解 1 格看 frame pix_fmt（yuva420p＝有；不能加 -hwaccel videotoolbox，會失敗）；
    ④動圖：GIF／APNG／動態 WebP 封包 >1 格 → anim（長度＝一輪＝最後一格 pts＋長度）。"""
    if FP is None or FF is None: FF, FP = tools()
    out = {'alpha': False, 'anim': False, 'anim_dur': 0.0, 'anim_n': 0}
    try:
        j = json.loads(subprocess.run([FP, '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=codec_name,pix_fmt:stream_tags=alpha_mode:format=duration', '-of', 'json', ab], capture_output=True, timeout=60).stdout or b'{}')
        v = (j.get('streams') or [{}])[0]
    except Exception: return out
    codec, pf = (v.get('codec_name') or '').lower(), (v.get('pix_fmt') or '').lower()
    if codec in ANIM_CODECS:
        try:
            pk = subprocess.run([FP, '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'packet=pts_time,duration_time', '-of', 'csv=p=0', ab], capture_output=True, text=True, timeout=60).stdout.split()
            ts = [[float(x) for x in l.split(',')[:2]] for l in pk if l.count(',') >= 1 and 'N/A' not in l]
        except Exception: ts = []
        if len(ts) > 1:
            out['anim'] = True; out['anim_n'] = len(ts); out['anim_dur'] = round(max(t + d for t, d in ts) - min(t for t, _d in ts), 3)
    if str((v.get('tags') or {}).get('alpha_mode') or '') == '1' and codec in VPX_DEC: out['alpha'] = True
    elif codec == 'hevc':
        try: fpf = subprocess.run([FP, '-v', 'error', '-select_streams', 'v:0', '-read_intervals', '%+#1', '-show_entries', 'frame=pix_fmt', '-of', 'csv=p=0', ab], capture_output=True, text=True, timeout=60).stdout
        except Exception: fpf = ''
        out['alpha'] = 'yuva' in fpf
    elif pf.startswith(ALPHA_PF):
        try: du = float((j.get('format') or {}).get('duration') or 0)
        except (TypeError, ValueError): du = 0.0
        ts = (None,) if out['anim'] or kind != 'video' or du <= 0.5 else (None, du * 0.5, max(0.1, du - 0.25))
        mn = _alpha_min(FF, ab, (), ts, out['anim'])
        out['alpha'] = mn is None or mn <= 250                              # 解不出來＝照 pix_fmt 當透明（保守：補黑對不透明的畫面沒影響）
    out['premul'] = premul_of(ab, kind, out, FP, FF, codec) if out['alpha'] else False   # alpha2
    return out


def premul_of(ab, kind, ai, FP=None, FF=None, codec=None):
    """alpha2：透明素材的預乘判斷（premul_guess；影片看頭／中／尾、動圖看前 60 格）。舊快取只缺這欄時 load_media 單獨補這一項。"""
    if FP is None or FF is None: FF, FP = tools()
    if codec is None:
        try: codec = (json.loads(subprocess.run([FP, '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=codec_name', '-of', 'json', ab], capture_output=True, timeout=60).stdout or b'{}').get('streams') or [{}])[0].get('codec_name') or ''
        except Exception: codec = ''
    try: du = float(subprocess.run([FP, '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', ab], capture_output=True, text=True, timeout=60).stdout.strip() or 0) if kind == 'video' and not ai.get('anim') else 0.0
    except (ValueError, Exception): du = 0.0
    ts = (None, du * 0.5, max(0.1, du - 0.25)) if du > 0.5 else (None,)
    try: return premul_guess(FF, ab, vpx_dec(codec, True, FF), ts, bool(ai.get('anim')))
    except Exception: return False


_ACX = {}


def alpha_cached(proj, spec, ab, kind, FP=None, FF=None):
    """alpha_info，但先查 cache.json（load_media 寫的 alpha 欄位；檔案 key＝大小:修改秒 對得上才算），沒有才現場判斷。
    reel_render.alpha_of、make_proxies --reel 共用（alphafix R2／Y1：代理要知道哪些素材透明，不再跟硬解結果綁在一起）。"""
    cp = common.rpath(proj, 'cache.json')
    try: mt = os.path.getmtime(cp)
    except OSError: mt = None
    if _ACX.get('p') != (cp, mt):
        idx = {}
        try:
            root = common.media_dir(spec)
            for rel, c in common.load_json(cp).items():
                if isinstance(c, dict) and 'alpha' in c: idx[os.path.normcase(os.path.abspath(rel if os.path.isabs(rel) else os.path.join(root, rel)))] = c
        except Exception: pass
        _ACX.clear(); _ACX.update(p=(cp, mt), idx=idx)
    c = _ACX['idx'].get(os.path.normcase(os.path.abspath(ab)))
    try:
        if c is not None and c.get('key') == _key(ab): return dict({x: c.get(x) for x in ('alpha', 'anim', 'anim_dur', 'anim_n')}, premul=bool(c.get('premul')))   # alpha2：舊快取沒有 premul＝False（load_media 下次補）
    except OSError: pass
    return alpha_info(ab, kind, FP, FF)


def backfill_devices(proj, spec):
    """舊專案補掃拍攝裝置：只補 cache.json 裡缺 make 欄位的素材（ffprobe 只取標籤，不動縮圖／其他分析）。回 {'ok', 'n', 'devices': {id: {make, model, device}}}。"""
    FF, FP = tools(); cpath = common.rpath(proj, 'cache.json'); os.makedirs(os.path.dirname(cpath), exist_ok=True)   # proj89 #7：新專案存 暫存/，舊專案照舊在 reel/
    try: cache = common.load_json(cpath)
    except Exception: cache = {}
    files, _ = list_files(spec); todo = []
    for rel, ab, kind in files:
        c = cache.get(rel)
        if isinstance(c, dict) and c.get('make') is None: todo.append((rel, ab, kind))
    def one(x):
        try:
            r = subprocess.run([FP, '-v', 'error', '-show_streams', '-show_format', '-of', 'json', x[1]], capture_output=True, timeout=60)
            j = json.loads(r.stdout.decode('utf-8', 'replace') or '{}'); fmt = j.get('format') or {}; sts = j.get('streams') or []
            tags = dict(fmt.get('tags') or {})
            for s in sts[:1]: tags.update({k: v for k, v in (s.get('tags') or {}).items() if k not in tags})
            return read_device(x[1], tags, sts)
        except Exception: return ('', '')
    with ThreadPoolExecutor(min(4, (os.cpu_count() or 4))) as ex: got = list(ex.map(one, todo))
    if todo:
        try: disk = common.load_json(cpath)                                      # 只補欄位：重讀磁碟版本（別蓋掉同時寫入的縮圖狀態）
        except Exception: disk = cache
        if disk.get('_ver') != CACHE_VER: disk = cache
        for (rel, ab, kind), (mk, md) in zip(todo, got):
            if isinstance(disk.get(rel), dict): disk[rel]['make'], disk[rel]['model'] = mk, md
            c = cache.get(rel)
            try:
                c2 = disk.get(rel) or c
                if isinstance(c2, dict) and not c2.get('error'): xs.put(ab, proj, {'probe': (PROBE_VER, probe_public(c2))})
            except Exception: pass
        tmp = cpath + '.%d.part' % os.getpid()
        json.dump(disk, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False); _replace_retry(tmp, cpath); cache = disk
    out = {}
    for rel, ab, kind in files:
        c = cache.get(rel)
        if isinstance(c, dict) and c.get('make') is not None: out[media_id(rel)] = {'make': c['make'], 'model': c.get('model', ''), 'device': device_name(c['make'], c.get('model', ''))}
    return {'ok': True, 'n': len(todo), 'devices': out}


def _hw():
    return ['-hwaccel', 'videotoolbox'] if (HWDEC and sys.platform == 'darwin') else []


def _ff(cmd, out=False):
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=120)
        return (r.stdout if out else True) if r.returncode == 0 else (b'' if out else False)
    except Exception: return b'' if out else False


def _grab(FF, ab, t, vf, key_only=True, hw=None, dec=()):
    """抓一格：單一輸入、單一解碼（記憶體規則：同一個 ffmpeg 不開多個 4K 解碼輸入）；-ss 快速定位，key_only＝只解關鍵幀（最省）。回 ffmpeg 參數。dec＝指定解碼器（透明 WebM 要 libvpx）。"""
    c = [FF, '-v', 'error', '-y', '-threads', str(FF_THREADS)] + (_hw() if hw is None else hw)
    if key_only: c += ['-skip_frame', 'nokey']
    if ab.lower().endswith('.webp'): return c + list(dec) + ['-i', ab, '-map', '0:v:0', '-an', '-sn', '-dn', '-frames:v', '1', '-vf', ('trim=start=%.3f,' % t if t > 0 else '') + vf]   # 動態 WebP（webp_anim）加 -ss（連 0）就輸出 0 格
    return c + ['-ss', '%.3f' % max(0.0, t)] + list(dec) + ['-i', ab, '-map', '0:v:0', '-an', '-sn', '-dn', '-frames:v', '1', '-vf', vf]


def _vpx_dec(m):
    """透明 WebM：縮圖要指定 libvpx 才解得出 alpha（沒有 libvpx＝內建解碼器）。"""
    return vpx_dec(m.get('codec'), m.get('alpha'))


def _checker(w, h, k=8):
    """縮圖墊的棋盤格（有透明的素材：一眼看出哪裡透明；Pillow 產生，不是圖檔）。"""
    from PIL import Image, ImageDraw
    im = Image.new('RGB', (w, h), (204, 204, 204)); d = ImageDraw.Draw(im)
    for y in range(0, h, k):
        for x in range((y // k) % 2 * k, w, 2 * k): d.rectangle((x, y, x + k - 1, y + k - 1), fill=(150, 150, 150))
    return im


def _on_checker(im):
    """RGBA → 疊在棋盤格上的 RGB。"""
    bg = _checker(*im.size); bg.paste(im, (0, 0), im); return bg


def _alpha_thumb(FF, m, out, vf, t):
    """有透明的素材縮圖：ffmpeg 抓 RGBA PNG → 墊棋盤格存 JPEG。"""
    tmp = out + '.part.png'
    if not any(_ff(_grab(FF, m['abs'], tt, vf + ',format=rgba', False, [], _vpx_dec(m)) + ['-update', '1', tmp]) and _ok_file(tmp) for tt in ((t, 0) if t else (0,))): return False
    try:
        from PIL import Image
        _on_checker(Image.open(tmp).convert('RGBA')).save(out + '.part.jpg', 'JPEG', quality=85); os.remove(tmp)
    except Exception: return False
    return _ok_file(out + '.part.jpg')


def make_thumb(FF, m, out):
    """一張縮圖（JPEG，長邊 320，已依旋轉轉正：ffmpeg 預設 autorotate）。"""
    tmp = out + '.part.jpg'
    vf = "scale='if(gt(iw,ih),%d,-2)':'if(gt(iw,ih),-2,%d)'" % (THUMB_H, THUMB_H)
    if m.get('alpha') and _alpha_thumb(FF, m, out, vf, min(max(0.0, (m['dur'] or 0) * 0.3), max(0.0, (m['dur'] or 0) - 0.1)) if m['kind'] == 'video' else 0): ok = True
    elif m['kind'] == 'image':
        cmd = [FF, '-v', 'error', '-y', '-threads', str(FF_THREADS), '-i', m['abs'], '-frames:v', '1', '-vf', vf, '-q:v', '4', tmp]
        heic = os.path.splitext(m['abs'])[1].lower() in ('.heic', '.heif')
        ok = (not heic or sys.platform != 'darwin') and _ff(cmd)                 # HEIC 用 ffmpeg 只會拿到一格拼貼：Mac 直接用 sips
        if not ok and sys.platform == 'darwin':
            ok = _ff(['sips', '-s', 'format', 'jpeg', '-Z', str(THUMB_H), m['abs'], '--out', tmp])
    else:
        t = min(max(0.0, m['dur'] * 0.3), max(0.0, m['dur'] - 0.1)) if m['dur'] else 0
        ok = False
        for ko, tt in ((True, t), (False, t), (False, 0)):                     # 先只解關鍵幀；抓不到（片尾沒有關鍵幀）再完整解；最後從頭
            if _ff(_grab(FF, m['abs'], tt, vf, ko) + ['-q:v', '4', tmp]) and _ok_file(tmp): ok = True; break
    if ok and _ok_file(tmp): os.replace(tmp, out); return True
    return False


def _ok_file(p):
    try: return os.path.getsize(p) > 100
    except OSError: return False


def strip_n(dur):
    """縮圖條格數：約每秒一格，夾在 10～120。"""
    try: return max(STRIP_N, min(STRIP_N_MAX, int(math.ceil(float(dur) / 1.0))))
    except (TypeError, ValueError): return STRIP_N


def make_strip(FF, m, out):
    """橫向縮圖條：依長度 10～120 格（約每秒一格；每格高 96，寬依畫面比例），在長度內平均取點。
    每格一個短 ffmpeg（單一輸入、-ss 快速定位、只解關鍵幀、輸出前先縮成 96 高 raw RGB），依序執行，再用 Pillow 拼起來。"""
    if m['kind'] != 'video' or not m['dur']: return False
    from PIL import Image
    d = m['dur']; n = strip_n(d)
    ts = [d * (i + 0.5) / n for i in range(n)]
    ow, oh = (m['disp_w'] or 16), (m['disp_h'] or 9)
    cw = max(2, int(round(STRIP_H * ow / oh / 2)) * 2)
    cw = max(2, min(cw, (STRIP_MAX_W // n) // 2 * 2))                           # 總寬過大就縮單格寬（前端依實際圖寬/格數切，不受影響）
    al = bool(m.get('alpha')); vf = 'scale=%d:%d,setsar=1,format=%s' % (cw, STRIP_H, 'rgba' if al else 'rgb24')
    sz = cw * STRIP_H * (4 if al else 3)
    strip = Image.new('RGB', (cw * n, STRIP_H)); got = 0; last = None
    for i, t in enumerate(ts):
        raw = b''
        for ko in (True, False):
            raw = _ff(_grab(FF, m['abs'], t, vf, ko, None, _vpx_dec(m)) + ['-f', 'rawvideo', '-'], out=True)
            if len(raw) >= sz: break
        if len(raw) >= sz:
            last = _on_checker(Image.frombytes('RGBA', (cw, STRIP_H), raw[:sz])) if al else Image.frombytes('RGB', (cw, STRIP_H), raw[:sz]); got += 1
        if last is not None: strip.paste(last, (i * cw, 0))                    # 抓不到的格子沿用前一格
    if got < max(1, n // 2): return False
    tmp = out + '.part.jpg'
    strip.save(tmp, 'JPEG', quality=80)
    if _ok_file(tmp): os.replace(tmp, out); return True
    return False


def _key(ab):
    st = os.stat(ab)
    return '%d:%d' % (st.st_size, int(st.st_mtime))


def list_files(spec):
    """素材資料夾（遞迴）＋media.extra（「開啟單一檔案」加的、在素材資料夾外的檔：rel＝完整路徑，正斜線）。回 ([(rel, abs, kind)], extra_abs)。
    make_proxies.py --reel 也用這份（代理檔名＝media_id(rel)）。"""
    files = scan(common.media_dir(spec)); extra_abs = set()
    md = spec.get('media') or {}
    only = md.get('only')                                                  # stop91：拖「檔案」建的專案——只認那幾個檔，不看資料夾裡的其他檔
    if isinstance(only, list): oset = {common.rel_key(x) for x in only}; files = [t for t in files if common.rel_key(t[0]) in oset]
    mm = spec.get('media_map') or {}                                       # stop91（L9）：確認視窗標「不使用」的檔，素材庫不列（沒在對應裡的新檔照舊列）
    if mm.get('confirmed') and mm.get('items'):
        off = {common.rel_key(i.get('rel', '')) for i in mm['items'] if i.get('role') == 'unused' and i.get('rel')}
        if off: files = [t for t in files if common.rel_key(t[0]) not in off]
    have = {os.path.normcase(os.path.abspath(ab)) for _r, ab, _k in files}
    for f in (spec.get('media') or {}).get('extra') or []:
        try:
            ext = os.path.splitext(f)[1].lower(); kind = 'video' if ext in VIDEO_EXT else 'image' if ext in IMAGE_EXT else None
            k = os.path.normcase(os.path.abspath(f))
            if kind and os.path.isfile(f) and k not in have: have.add(k); files.append((str(f).replace(chr(92), '/'), f, kind)); extra_abs.add(f)
        except Exception: pass
    return files, extra_abs


def load_media(proj, spec, thumbs=True, strips='auto', workers=None, ff_workers=None):
    """掃描＋probe（快取）＋縮圖。回 (media 清單, warnings)。strips：'auto'＝少量就地做、大量丟背景；'bg'＝一律丟背景（cam2：錄影存完重讀素材庫，不讓縮圖條擋住上時間軸）；True＝就地全做；False＝不做。"""
    FF, FP = tools()
    root = common.media_dir(spec)
    td = common.rpath(proj, 'thumbs'); os.makedirs(td, exist_ok=True)
    cpath = common.rpath(proj, 'cache.json'); os.makedirs(os.path.dirname(cpath), exist_ok=True)
    try: cache = common.load_json(cpath)
    except Exception: cache = {}
    if cache.get('_ver') != CACHE_VER: cache = {'_ver': CACHE_VER}
    files, extra_abs = list_files(spec); warnings = []
    if root and not os.path.isdir(root) and not files: warnings.append('素材資料夾不存在：%s' % root)
    elif not files: warnings.append('素材資料夾裡沒有影片或照片：%s' % root)
    workers = workers or min(4, (os.cpu_count() or 4))                      # ffprobe 並行（輕量）
    lock = common.rpath(proj, 'strips.lock'); os.makedirs(os.path.dirname(lock), exist_ok=True)
    busy = os.path.exists(lock) and time.time() - os.path.getmtime(lock) < 600
    ffw = ff_workers or (1 if busy else MAX_FF)                              # ffmpeg 並行：背景縮圖條在跑時前景只用 1 個（合計 ≤ MAX_FF）
    todo = []
    keys = {}
    for rel, ab, kind in files:
        try: keys[rel] = _key(ab)
        except OSError: keys[rel] = ''
        c = cache.get(rel)
        if not c or c.get('key') != keys[rel]: todo.append((rel, ab, kind))
    if todo:                                                                   # 0.5.87：先看素材旁邊的 .xmp（搬檔／新專案），有同版本 probe 就不跑 ffprobe
        def xget(x):
            try: return xs.get(x[1], proj, 'probe', PROBE_VER)
            except Exception: return None
        with ThreadPoolExecutor(workers) as ex: got = list(ex.map(xget, todo))
        rest = []
        for x, g in zip(todo, got):
            if isinstance(g, dict) and 'w' in g and not g.get('error'):
                info = {'w': 0, 'h': 0, 'rot': 0, 'fps': 0.0, 'r_fps': 0.0, 'vfr': False, 'dur': 0.0, 'codec': '', 'has_audio': False, 'created': '', 'error': ''}
                info.update(g); info['key'] = keys[x[0]]; info['thumb_key'] = ''; info['strip_key'] = ''
                cache[x[0]] = info; XSTAT['probe_xmp'] += 1
            else: rest.append(x)
        with ThreadPoolExecutor(workers) as ex:
            for (rel, ab, kind), info in zip(rest, ex.map(lambda x: probe(x[1], x[2], FP), rest)):
                info['key'] = keys[rel]; info['thumb_key'] = ''; info['strip_key'] = ''
                cache[rel] = info; XSTAT['probed'] += 1
                if not info.get('error'):
                    try: xs.put(ab, proj, {'probe': (PROBE_VER, probe_public(info))})
                    except Exception: pass
    atodo = [(rel, ab, kind) for rel, ab, kind in files if 'alpha' not in cache[rel] and not cache[rel].get('error')]   # alpha1：透明／動圖（舊快取沒有這欄＝補做，不重跑 ffprobe）
    if atodo:
        with ThreadPoolExecutor(workers) as ex:
            for (rel, ab, kind), ai in zip(atodo, ex.map(lambda x: alpha_info(x[1], x[2], FP, FF), atodo)):
                cache[rel].update(ai)
                if ai['alpha'] or ai['anim']: cache[rel]['thumb_key'] = ''; cache[rel]['strip_key'] = ''   # 縮圖改墊棋盤格、動圖要縮圖條
    ptodo = [(rel, ab, kind) for rel, ab, kind in files if cache[rel].get('alpha') and 'premul' not in cache[rel] and not cache[rel].get('error')]   # alpha2：alpha1 時代的快取只缺預乘判斷＝只補這一項（不動縮圖）
    if ptodo:
        with ThreadPoolExecutor(workers) as ex:
            for (rel, ab, kind), pm in zip(ptodo, ex.map(lambda x: premul_of(x[1], x[2], cache[x[0]], FP, FF, cache[x[0]].get('codec')), ptodo)): cache[rel]['premul'] = bool(pm)
    media = []
    for rel, ab, kind in files:
        c = cache[rel]; mid = media_id(rel)
        if kind == 'image' and c.get('anim'): kind = 'video'                 # 動圖當影片（D5：片段預設一輪，拉長＝循環）
        w, h, rot = c['w'], c['h'], c['rot']
        dw, dh = (h, w) if rot in (90, 270) else (w, h)
        orient = 'sq' if dw and dh and abs(dw - dh) / max(dw, dh) < 0.05 else ('v' if dh > dw else 'h')
        top = '（單獨加入）' if ab in extra_abs else (rel.split('/')[0] if '/' in rel else '')
        try: size_mb = round(os.path.getsize(ab) / 1048576, 1)
        except OSError: size_mb = 0
        m = {'id': mid, 'rel': rel, 'abs': ab, 'kind': kind, 'w': w, 'h': h, 'rot': rot, 'disp_w': dw, 'disp_h': dh,
             'orient': orient, 'fps': c['fps'], 'r_fps': c.get('r_fps', 0), 'vfr': c['vfr'], 'dur': c['dur'], 'codec': c['codec'],
             'has_audio': c['has_audio'], 'size_mb': size_mb, 'group': top or (c['created'] or '')[:10] or '（根目錄）',
             'created': c['created'], 'make': c.get('make'), 'model': c.get('model', ''), 'device': device_name(c.get('make'), c.get('model', '')) if c.get('make') is not None else None, 'thumb': None, 'strip': None, 'proxy': None, 'windows': [], 'speech': '', 'used': False,
             'still': kind == 'image', 'error': c.get('error', ''), 'warn': []}
        m['alpha'] = bool(c.get('alpha')); m['anim'] = bool(c.get('anim'))
        if c.get('premul'): m['premul'] = True                                # alpha2：預乘（邊緣「自動」用）；不是＝不寫
        if m['anim']:
            ad = float(c.get('anim_dur') or 0) or 1.0; m['dur'] = ad; m['still'] = False
            m['fps'] = m['r_fps'] = round(c.get('anim_n', 0) / ad, 3) if c.get('anim_n') else 0; m['vfr'] = False
        if c.get('error'): m['warn'].append(c['error'])
        if c['vfr']: m['warn'].append('可變幀率（VFR，r=%s／平均=%s）：整支影片會轉成定幀率' % (c.get('r_fps'), c['fps']))
        if rot: m['warn'].append('帶旋轉中繼資料 %d°（已依旋轉校正顯示）' % rot)
        if kind == 'video' and 0 < c['dur'] < SHORT_S: m['warn'].append('太短（%.2f 秒）' % c['dur'])
        if kind == 'video' and not c['dur'] and not c.get('error'): m['warn'].append('讀不到長度')
        m['_tp'] = os.path.join(td, mid + '.jpg'); m['_sp'] = os.path.join(td, mid + '_strip.jpg')
        media.append(m)
    # 縮圖（有變才重做）
    if thumbs:
        need = [m for m in media if not m['error'] and (cache[m['rel']].get('thumb_key') != keys[m['rel']] or not os.path.exists(m['_tp']))]
        if need:
            with ThreadPoolExecutor(ffw) as ex:
                for m, ok in zip(need, ex.map(lambda m: make_thumb(FF, m, m['_tp']), need)):
                    cache[m['rel']]['thumb_key'] = keys[m['rel']] if ok else ''
                    if not ok: m['warn'].append('縮圖失敗（可能是不支援的格式）')
        sneed = [m for m in media if m['kind'] == 'video' and not m['error'] and m['dur']
                 and (cache[m['rel']].get('strip_key') != keys[m['rel']] or not os.path.exists(m['_sp']) or (cache[m['rel']].get('strip_n') or STRIP_N) != strip_n(m['dur']))]
        upg = any(cache[m['rel']].get('strip_key') == keys[m['rel']] and os.path.exists(m['_sp']) for m in sneed)   # 已有舊縮圖條（只是格數不同）：先用舊的，一律背景重做，不擋讀取（2026-11-07：3 支 75 分鐘素材就地重做卡住開專案）
        if sneed and (strips is True or (strips == 'auto' and len(sneed) <= STRIP_INLINE and not upg and sum(m['dur'] for m in sneed) <= 300)):
            def one(m):
                ok = make_strip(FF, m, m['_sp'])
                if ff_workers:                                                 # 背景模式：每做完一支就更新鎖的時間（不會被當成過期鎖）
                    try: os.utime(lock)
                    except OSError: pass
                return ok
            with ThreadPoolExecutor(ffw) as ex:
                for m, ok in zip(sneed, ex.map(one, sneed)):
                    cache[m['rel']]['strip_key'] = keys[m['rel']] if ok else ''
                    if ok: cache[m['rel']]['strip_n'] = strip_n(m['dur'])
        elif sneed and strips in ('auto', 'bg'):
            if not busy:
                open(lock, 'w').write(str(os.getpid()))
                bg = {'creationflags': subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW} if os.name == 'nt' else {'start_new_session': True}   # Windows：不閃黑窗（它跑的 ffmpeg 沿用隱藏的主控台）
                subprocess.Popen([sys.executable, '-I', os.path.abspath(__file__), '--project', proj, '--strips-only'],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, **bg)
            warnings.append('縮圖條背景產生中（%d 支），稍後重新整理即可看到' % len(sneed))
    for m in media:
        c = cache[m['rel']]
        if os.path.exists(m['_tp']) and c.get('thumb_key') == keys[m['rel']]: m['thumb'] = m['_tp']
        if os.path.exists(m['_sp']) and c.get('strip_key') == keys[m['rel']]: m['strip'] = m['_sp']; m['strip_n'] = c.get('strip_n') or STRIP_N   # 舊快取沒有 strip_n＝舊的 10 格（背景會重做）
    live = {rel for rel, _, _ in files}
    cache = {k: v for k, v in cache.items() if k == '_ver' or k in live}
    try:                                                                       # 背景縮圖條可能同時寫了快取：別把它做好的蓋掉
        disk = common.load_json(cpath)
        if disk.get('_ver') == CACHE_VER:
            for k, v in cache.items():
                d = disk.get(k)
                if k != '_ver' and isinstance(d, dict) and d.get('key') == v.get('key'):
                    for f in ('thumb_key', 'strip_key'):
                        if not v.get(f) and d.get(f) == v.get('key') and not ((v.get('alpha') or v.get('anim')) and 'alpha' not in d): v[f] = d[f]   # alphafix G1：磁碟上是 alpha1 前的快取（沒有 alpha 欄）＝那張縮圖沒墊棋盤格，不補回
                    if d.get('strip_key') == v.get('key') and d.get('strip_n') and v.get('strip_n') != d.get('strip_n'):   # 背景重做好的格數
                        if (v.get('strip_n') or STRIP_N) != strip_n(v.get('dur')): v['strip_n'] = d['strip_n']
    except Exception: pass
    tmp = cpath + '.%d.part' % os.getpid()
    json.dump(cache, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False)
    _replace_retry(tmp, cpath)
    return media, warnings


def _read_csv(p):
    try:
        with open(p, encoding='utf-8-sig', newline='') as f: return list(csv.DictReader(f))
    except Exception: return []


def _num(x, d=None):
    try: return float(x)
    except Exception: return d


def merge_pipeline(proj, media):
    """windows.json＋pipeline_out/table.csv（VLM 分數／描述／決定）＋speech.csv＋state.json（bbox）＋proxy。"""
    by_rel = {m['rel']: m for m in media}
    by_base = {}
    for m in media: by_base.setdefault(os.path.basename(m['rel']), m)
    def find(src):
        src = (src or '').replace('\\', '/')
        return by_rel.get(src) or by_base.get(os.path.basename(src))
    po = os.path.join(proj, 'pipeline_out')
    table = {r.get('id'): r for r in _read_csv(os.path.join(po, 'table.csv'))}
    speech = {r.get('name'): r for r in _read_csv(os.path.join(po, 'speech.csv'))}
    try: state = common.load_json(os.path.join(po, 'state.json'))
    except Exception: state = {}
    try: wins = common.load_json(os.path.join(proj, 'windows.json'))
    except Exception: wins = []
    for w in wins if isinstance(wins, list) else []:
        m = find(w.get('source'))
        if not m: continue
        wid = str(w.get('id')); t = table.get(wid, {}); sp = speech.get(wid, {}); st = state.get(wid) or {}
        p2 = st.get('p2v') or {}
        bbox = p2.get('bbox') or p2.get('bbox_2d') or st.get('bbox')
        flags = t.get('flags', '') or ''
        m['windows'].append({'id': w.get('id'), 't': _num(w.get('t_s'), 0), 'dur': _num(w.get('dur_s'), 0),
                             'score': _num(t.get('total')), 'decision': t.get('decision', '') or '',
                             'flags': flags, 'note': (t.get('reason') or p2.get('note') or (st.get('p1') or {}).get('note') or ''),
                             'bbox': bbox if isinstance(bbox, list) and len(bbox) == 4 else None,
                             'speech': (sp.get('text') or '') if str(sp.get('has_speech')) == 'True' else '',
                             'subject_h': p2.get('subject_h')})
    for m in media:
        m['windows'].sort(key=lambda w: w['t'])
        m['speech'] = ' '.join(w['speech'] for w in m['windows'] if w['speech'])
    # proxy：<專案>/proxy/proxies.json（cams[].source → proxy）或 <專案>/reel/proxy/<id>.mp4
    try:
        pxr = common.parent_root(proj)                                          # 子專案：訪談代理檔在母專案
        for c in common.load_json(os.path.join(pxr, 'proxy', 'proxies.json')).get('cams', []):
            m = find(c.get('source')); p = os.path.join(pxr, c.get('proxy', ''))
            if m and c.get('proxy') and os.path.exists(p): m['proxy'] = p
    except Exception: pass
    try: pwhy = common.load_json(common.rpath(proj, 'proxy', 'proxywhy.json'))      # proxy2：bg＝Mac 背景做的旁路代理（只給溶接第二路／拖動），主路照播原檔
    except Exception: pwhy = {}
    try: psegs = common.load_json(common.rpath(proj, 'proxy', 'segs.json'))         # proxy2：片段代理 {id: [{f, a（第一格原檔秒）, b}]}
    except Exception: psegs = {}
    for m in media:
        p = common.rpath(proj, 'proxy', m['id'] + '.mp4')
        m['sproxy'] = None; m['pseg'] = None
        if not m['proxy'] and os.path.exists(p):
            if sys.platform == 'darwin' and pwhy.get(m['id']) == 'bg': m['sproxy'] = p
            else: m['proxy'] = p
        sg = [dict(x, f=common.rpath(proj, 'proxy', 'seg', x.get('f', ''))) for x in (psegs.get(m['id']) or []) if isinstance(x, dict) and x.get('f')]
        sg = [x for x in sg if os.path.exists(x['f'])]
        if sg and not (m['proxy'] or m['sproxy']): m['pseg'] = sorted(sg, key=lambda x: x.get('a', 0))
        m['ovproxy'] = None                                                   # N2：疊加代理（make_proxies --reel 的 ov_todo；監視器 WebGL 合成器用）；alpha1：Mac＝.ov.mov（HEVC alpha）、其他＝.ov.webm
        for e in (('.ov.mov', '.ov.webm') if sys.platform == 'darwin' else ('.ov.webm',)):   # alphafix Y4：.ov.mov（HEVC alpha）只有 Mac Chromium 解得了；別的平台只認 .ov.webm
            q = common.rpath(proj, 'proxy', m['id'] + e)
            if os.path.exists(q) and os.path.getsize(q) > 0: m['ovproxy'] = q; break
    # 代理檔有沒有聲音（2026-11-05 作者：AI 排的短片沒聲音）：訪談流程的 proxy 只有畫面（訪談另用主混音），監視器要另外掛原始檔的聲音
    FPX = common.load_tools().get('ffprobe', 'ffprobe')
    def pa(p):
        try: return bool(subprocess.run([FPX, '-v', 'error', '-select_streams', 'a', '-show_entries', 'stream=index', '-of', 'csv=p=0', p], capture_output=True, timeout=30).stdout.strip())
        except Exception: return None
    for m in media:
        if m.get('proxy') and m.get('has_audio'):
            v = common.probe_cache(common.rpath(proj, 'probe_cache.json'), 'proxy_audio', m['proxy'], pa)   # winperf：代理檔大小＋修改時間沒變就不再 ffprobe
            m['proxy_audio'] = True if v is None else v


def default_crop():
    return {'cx': 0.5, 'cy': 0.5, 'zoom': 1.0}


def story_from_cutlist(cl, media, fps, dp=3):
    """剪輯清單 → 短片故事。dp＝入出點小數位數（H2 交棒用 6：3 位時一小時累積差到幾毫秒，聲音接點對不上；舊路徑維持 3）。"""
    by_rel = {m['rel']: m for m in media}; by_base = {}
    for m in media: by_base.setdefault(os.path.basename(m['rel']), m)
    out = []
    for i, c in enumerate(cl.get('clips', []), 1):
        src = (c.get('source') or '').replace('\\', '/')
        m = by_rel.get(src) or by_base.get(os.path.basename(src))
        if not m: continue
        sp = float(c.get('speed') or 1)
        ins = float(c.get('in_s') or 0)
        outs = float(c['out_s']) if c.get('out_s') is not None else ins + float(c.get('frames') or 0) / fps * sp
        cr = c.get('crop') if isinstance(c.get('crop'), dict) else default_crop()
        out.append({'id': 's%d' % i, 'media': m['id'], 'in_s': round(ins, dp), 'out_s': round(outs, dp), 'speed': sp,
                    'mute': bool(c.get('mute', False)), 'crop': {**default_crop(), **cr},
                    'caption': c.get('caption', ''), 'note': c.get('note', ''), 'flags': c.get('flags', ''),
                    'score': c.get('score'), 'src_id': c.get('src_id')})
    return out


def story_sig(proj):
    """story.json 內容簽章（sha1）；檔案不存在＝''。讀入時回給前端、reel_edit save 帶 base_sig 比對（saveguard：外部改過就不覆蓋）。"""
    import hashlib
    try:
        with open(common.rpath(proj, 'story.json'), 'rb') as f: return hashlib.sha1(f.read()).hexdigest()
    except OSError: return ''


def load_story(proj, media, fps):
    """回 (story, 來源說明)。"""
    p = common.rpath(proj, 'story.json')
    if os.path.exists(p):
        try:
            j = common.load_json(p)
            st = j.get('story', []) if isinstance(j, dict) else j
            ids = {m['id'] for m in media}; by_rel = {m['rel']: m['id'] for m in media}
            for s in st:                                   # 素材 id 對不上時用 source（相對路徑）找回
                if s.get('media') not in ids and s.get('source') in by_rel: s['media'] = by_rel[s['source']]
                s['crop'] = {**default_crop(), **(s.get('crop') or {})}
            return st, 'story.json'
        except Exception as e:
            pass
    for name in ('cutlist.json', 'cutlist_draft.json'):
        q = os.path.join(proj, name)
        if os.path.exists(q):
            try: return story_from_cutlist(common.load_json(q), media, fps), name
            except Exception: pass
    return [], ''


# ---------- 音樂音軌（<專案>/reel/music.json）＋節拍快取（<專案>/reel/beats/）＋臉部（<專案>/reel/faces.json） ----------
AUDIO_EXT = {'.mp3', '.wav', '.m4a', '.aac', '.flac', '.aif', '.aiff', '.ogg', '.opus', '.caf', '.wma', '.alac'}
MUSIC_KEYS = ('id', 'file', 'start_s', 'in_s', 'gain_db', 'mute', 'fade_in', 'fade_out', 'fade_in_curve', 'fade_out_curve')
GRID_DEFAULT = {'music': None, 'every': 2, 'offset': 0}


def probe_audio(ab, FP=None):
    """ffprobe 一個音樂檔（或有音軌的影片）：回 {dur, has_audio, codec, sr, error}。"""
    FP = FP or tools()[1]
    try:
        r = subprocess.run([FP, '-v', 'error', '-show_streams', '-show_format', '-of', 'json', ab], capture_output=True, timeout=60)
        j = json.loads(r.stdout.decode('utf-8', 'replace') or '{}')
    except Exception as e:
        return {'dur': 0.0, 'has_audio': False, 'codec': '', 'sr': 0, 'error': 'ffprobe 失敗：%s' % e}
    a = next((x for x in j.get('streams') or [] if x.get('codec_type') == 'audio'), None)
    if not a: return {'dur': 0.0, 'has_audio': False, 'codec': '', 'sr': 0, 'error': '沒有音軌'}
    try: d = float(a.get('duration') or (j.get('format') or {}).get('duration') or 0)
    except Exception: d = 0.0
    return {'dur': round(d, 3), 'has_audio': True, 'codec': a.get('codec_name', ''), 'sr': int(a.get('sample_rate') or 0), 'error': ''}


def music_path(proj):
    return common.rpath(proj, 'music.json')


def read_music_doc(proj):
    try: j = common.load_json(music_path(proj))
    except Exception: j = {}
    if isinstance(j, list): j = {'music': j}
    mus = [m for m in (j.get('music') or []) if isinstance(m, dict) and m.get('id') and m.get('file')]
    g = dict(GRID_DEFAULT); g.update({k: v for k, v in (j.get('beat_grid') or {}).items() if k in GRID_DEFAULT})
    return mus, g


# ---------- 專案設定（R7）：<專案>/reel/settings.json ----------
import caption_style, reel_text
PRESETS = tuple(caption_style.table()['order']); POSS = ('under', 'bottom', 'center', 'top', 'custom'); SIZE_RANGE = (0.6, 1.6)   # 樣式表 core/caption_styles.json（跟訪談共用）；under＝安全框下方（預設）、custom＝監視器拖曳的 x／y（1080×1920 基準）
SOURCES = ('manual', 'auto', 'both'); EXPORT_PRESETS = tuple(reel_text.PLATFORMS)   # exp0：平台表只在 reel_text.PLATFORMS
SETTINGS_DEFAULT = {'captions': {'enabled': True, 'source': 'manual', 'style': {'preset': 'clean', 'pos': 'under', 'size': 1.0}},
                    'audio': dict(reel_audio.AUDIO_DEFAULTS), 'export': {'preset': 'ig', 'cover_t': None, 'aspects': ['9:16']},
                    'tracks': reel_audio.clean_tracks(None)}
ASPECTS = ('9:16', '1:1', '4:5')


def settings_path(proj):
    return common.rpath(proj, 'settings.json')


def clean_style(st, warns=None, tag='caption_style'):
    """caption_style／captions.style → 只留合法欄位（preset、pos、x、y、size、font、color、bw、bc）；非法值丟掉並記 warns。"""
    out = {}
    if not isinstance(st, dict): return out
    if 'preset' in st:
        if st['preset'] in PRESETS: out['preset'] = st['preset']
        elif warns is not None: warns.append('%s.preset「%s」不合法（%s），略過' % (tag, st['preset'], '／'.join(PRESETS)))
    if 'pos' in st:
        if st['pos'] in POSS: out['pos'] = st['pos']
        elif warns is not None: warns.append('%s.pos「%s」不合法（%s），略過' % (tag, st['pos'], '／'.join(POSS)))
    for k, hi in (('x', float(reel_text.BASE_W)), ('y', float(reel_text.BASE_H))):   # pos custom 的字塊中心（監視器拖曳；畫布依輸出規格，H1）
        if k in st:
            v = _num(st[k])
            if v is not None: out[k] = round(min(hi, max(0.0, v)), 1)
    if 'font' in st:                                                  # 內建字體 id（core/fonts.json；'-'／''＝系統預設）。只驗格式、不驗這台有沒有字體檔（別台電腦沒放就當沒選）
        if isinstance(st['font'], str) and re.fullmatch(r'[a-z0-9-]{0,40}', st['font']): out['font'] = st['font']
        elif warns is not None: warns.append('%s.font 不是字體 id，略過' % tag)
    if 'color' in st:                                                 # 字色覆蓋（W3，#RRGGBB；''＝照樣式 preset 的顏色）
        if isinstance(st['color'], str) and re.fullmatch(r'(#[0-9A-Fa-f]{6})?', st['color']): out['color'] = st['color'].upper()
        elif warns is not None: warns.append('%s.color 不是 #RRGGBB，略過' % tag)
    if st.get('bw') is not None:                                      # fx2 #18 字幕邊框寬度（1080 基準 px，0～20；None＝照樣式）
        v = _num(st['bw'])
        if v is not None: out['bw'] = round(min(20.0, max(0.0, v)), 1)
        elif warns is not None: warns.append('%s.bw 不是數字，略過' % tag)
    if st.get('bc'):                                                  # fx2 #18 字幕邊框顏色（#RRGGBB；None／''＝照樣式）
        if isinstance(st['bc'], str) and re.fullmatch(r'#[0-9A-Fa-f]{6}', st['bc']): out['bc'] = st['bc'].upper()
        elif warns is not None: warns.append('%s.bc 不是 #RRGGBB，略過' % tag)
    if 'size' in st:
        v = _num(st['size'])
        if v is None:
            if warns is not None: warns.append('%s.size 不是數字，略過' % tag)
        else:
            c = min(SIZE_RANGE[1], max(SIZE_RANGE[0], v))
            if c != v and warns is not None: warns.append('%s.size=%g 超出 %g～%g，改成 %g' % (tag, v, SIZE_RANGE[0], SIZE_RANGE[1], c))
            out['size'] = round(c, 3)
    return out


FRAME_BG = ('blur', 'dark')
FRAME_DEF = {'x': 0.0, 'y': 0.0, 'w': 1.0, 'h': 1.0, 'bg': 'blur', 'width': 0.88, 'cy': 0.45, 'radius': 36}


def clean_frame(fr, warns=None, tag='frame'):
    """片段 frame（畫面框：來源長方形裁出來 → 圓角卡片壓在背景上）→ 乾淨 dict；非法值丟掉並記 warns；整個不是 dict 回 None。
    x／y／w／h＝來源畫面上的長方形（0～1）；v＝2 新介面的卡片（compose 0.5.87，沒有＝舊值不生效）；bg blur｜dark（舊；新版背景看片段 rot_bg）；width＝卡片寬佔畫面寬 0.5～1；cy＝卡片中心 y 0～1；radius＝圓角 px（1080 基準 0～200）。"""
    if not isinstance(fr, dict): return None
    out = {'on': bool(fr.get('on'))}
    for k, lo, hi, nd in (('x', 0.0, 0.98, 4), ('y', 0.0, 0.98, 4), ('w', 0.02, 1.0, 4), ('h', 0.02, 1.0, 4), ('width', 0.5, 1.0, 3), ('cy', 0.0, 1.0, 3), ('radius', 0.0, 200.0, 1)):
        if k not in fr: continue
        v = _num(fr[k])
        if v is None:
            if warns is not None: warns.append('%s.%s 不是數字，略過' % (tag, k))
            continue
        c = min(hi, max(lo, v))
        if c != v and warns is not None: warns.append('%s.%s=%g 超出範圍 %g～%g，改成 %g' % (tag, k, v, lo, hi, c))
        out[k] = round(c, nd)
    if 'v' in fr:                                                  # compose（0.5.87）：v≥2＝新介面開的卡片（沒有 v＝0.5.85 隱藏期間的舊值，維持關）
        v = _num(fr['v'])
        if v is not None and v >= 1: out['v'] = int(min(9, v))
    if 'bg' in fr:
        if fr['bg'] in FRAME_BG: out['bg'] = fr['bg']
        elif warns is not None: warns.append('%s.bg「%s」不合法（%s），略過' % (tag, fr['bg'], '／'.join(FRAME_BG)))
    if out.get('x', 0) + out.get('w', 1) > 1.0: out['w'] = round(1.0 - out.get('x', 0), 4)      # 長方形不超出來源
    if out.get('y', 0) + out.get('h', 1) > 1.0: out['h'] = round(1.0 - out.get('y', 0), 4)
    return out


def clean_settings(raw, warns=None):
    """任意 dict → 完整合法 settings（缺的補預設、非法值退回預設並記 warns）。"""
    raw = raw if isinstance(raw, dict) else {}
    cap = raw.get('captions') if isinstance(raw.get('captions'), dict) else {}
    d = SETTINGS_DEFAULT['captions']
    src = cap.get('source', d['source'])
    if src not in SOURCES:
        if warns is not None: warns.append('captions.source「%s」不合法，用 %s' % (src, d['source']))
        src = d['source']
    style = dict(d['style']); style.update(clean_style(cap.get('style'), warns, 'captions.style'))
    ex = raw.get('export') if isinstance(raw.get('export'), dict) else {}
    pr = ex.get('preset', SETTINGS_DEFAULT['export']['preset'])
    if pr not in EXPORT_PRESETS:
        if warns is not None: warns.append('export.preset「%s」不合法（%s），用 ig' % (pr, '／'.join(EXPORT_PRESETS)))
        pr = 'ig'
    pls = None
    if 'platforms' in ex:                                              # exp12：平台複選（輸出視窗選）；preset＝第一個（舊讀者照用）
        raw_pl = ex.get('platforms') if isinstance(ex.get('platforms'), list) else []
        pls = [k for k in EXPORT_PRESETS if k in raw_pl]
        if not pls:
            if warns is not None: warns.append('export.platforms 沒有合法值（%s），用 %s' % ('／'.join(EXPORT_PRESETS), pr))
            pls = [pr]
        pr = pls[0]
    ct = ex.get('cover_t'); ct = _num(ct) if ct is not None else None
    if ct is not None and ct < 0:
        if warns is not None: warns.append('export.cover_t 不能是負的，改成 0')
        ct = 0.0
    asp = ex.get('aspects', ['9:16'])
    asp = [a for a in dict.fromkeys(asp if isinstance(asp, list) else []) if a in ASPECTS]
    if not asp:
        if warns is not None and 'aspects' in ex: warns.append('export.aspects 沒有合法值（%s），用 9:16' % '／'.join(ASPECTS))
        asp = ['9:16']
    out = {'captions': {'enabled': bool(cap.get('enabled', d['enabled'])), 'source': src, 'style': style},
            'audio': reel_audio.clean_audio(raw.get('audio'), warns), 'export': dict({'preset': pr, 'cover_t': None if ct is None else round(ct, 3), 'aspects': asp}, **({'platforms': pls} if pls else {})),
            'tracks': reel_audio.clean_tracks(raw.get('tracks')),
            'vo_script': str(raw.get('vo_script') or '')[:20000]}
    if isinstance(ex.get('range_on'), bool): out['export']['range_on'] = ex['range_on']   # 輸出視窗「輸出範圍」：True 只輸出範圍／False 使用者選了全部／沒欄位＝預設（有範圍就只輸出範圍）
    rg = raw.get('range')                                             # 時間軸輸出範圍（I／O 入出點，時間軸秒；任一邊 None＝那一邊不限；兩邊都沒有＝不帶）
    if isinstance(rg, dict):
        def _rs(v):
            try: v = float(v)
            except (TypeError, ValueError): return None
            return round(min(36000.0, max(0.0, v)), 4) if v == v else None
        r_in, r_out = _rs(rg.get('in_s')), _rs(rg.get('out_s'))
        if r_in is not None and r_out is not None and r_out < r_in: r_in, r_out = r_out, r_in
        if r_in is not None or r_out is not None: out['range'] = {'in_s': r_in, 'out_s': r_out}
    if cap.get('tr') is True: out['captions']['tr'] = True   # B3：翻譯英文內容開關（同訪談 style.json tr；只有 True 才帶、關＝沒有欄位）
    if raw.get('compose_ask'): out['compose_ask'] = 1   # compose（0.5.87）：開專案時「這個專案有 N 段設過卡片」已經問過（只問一次）
    ml = raw.get('media_log')                                          # col1（W14）：Log 還原存在素材上＝{素材 id: {lut: 專案 luts/ 裡的檔名, on}}；沒有＝不帶（舊專案位元組不變）
    if isinstance(ml, dict):
        ml2 = {str(k): {'lut': os.path.basename(str(v.get('lut'))), 'on': v.get('on') is not False} for k, v in ml.items() if isinstance(v, dict) and isinstance(v.get('lut'), str) and v['lut'].strip()}
        if ml2: out['media_log'] = ml2
    return out   # W6（list #4）：旁白讀稿機的口播稿（空＝用片段字幕）   # v0.5.21 多軌：各聲音軌的 M／S（成片、預覽、交棒都照這個）


def drop_lead(proj):
    """reelgap：settings.json 拿掉舊欄位 lead_s（開頭留空已經存在第一段的 gap_s）。"""
    try: j = common.load_json(settings_path(proj))
    except Exception: return
    if isinstance(j, dict) and 'lead_s' in j:
        j.pop('lead_s'); common.save_json(settings_path(proj), j, ensure_ascii=False, indent=1)


def migrate_lead(proj):
    """reelgap 一次性遷移：settings.lead_s>0 → story.json 第一段 gap_s，settings.json 拿掉 lead_s。
    第一段已經有 gap_s＝搬過了（只拿掉 lead_s，不重複加）。沒有 story.json＝先不動（load_story 的結果在記憶體裡補，第一次存檔時拿掉）。"""
    try: st = common.load_json(settings_path(proj))
    except Exception: return
    if not reel_text.legacy_lead(st if isinstance(st, dict) else None): return
    p = common.rpath(proj, 'story.json')
    try: j = common.load_json(p)
    except Exception: return
    items = j.get('story') if isinstance(j, dict) else j
    if not isinstance(items, list) or not items or not isinstance(items[0], dict): return
    if 'gap_s' not in items[0]:
        items[0]['gap_s'] = round(reel_text.legacy_lead(st), 4)
        common.save_json(p, j, ensure_ascii=False, indent=1)
    drop_lead(proj)


def read_settings(proj):
    try: j = common.load_json(settings_path(proj))
    except Exception: j = {}
    return clean_settings(j)


def deep_merge(a, b):
    out = dict(a)
    for k, v in (b or {}).items():
        out[k] = deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def _beat_cache_index(proj):
    """節拍快取：<專案>/reel/beats/*.json（beat_detect.py 寫的，內含 file 欄位就用它對應），
    加上 <專案>/reel/beats_index.json（外殼 reel_beats 做完記下的 {絕對路徑: 結果}）。回 {正規化路徑: 結果}。"""
    idx = {}
    norm = lambda p: os.path.normcase(os.path.abspath(p)) if p else ''
    bd = common.rpath(proj, 'beats')
    if os.path.isdir(bd):
        for f in sorted(os.listdir(bd)):
            if not f.endswith('.json'): continue
            try: j = common.load_json(os.path.join(bd, f))
            except Exception: continue
            if not isinstance(j, dict): continue
            for k in ('file', 'path', 'src', 'abs', 'source'):
                if isinstance(j.get(k), str): idx[norm(j[k])] = j; break
            idx['#' + f[:-5]] = j
    try:
        bi = common.load_json(common.rpath(proj, 'beats_index.json'))
        for k, v in (bi or {}).items():
            if isinstance(v, dict): idx.setdefault(norm(k), v)
    except Exception: pass
    return idx


def _beat_lookup(idx, ab):
    n = os.path.normcase(os.path.abspath(ab))
    if n in idx: return idx[n]
    cands = set()
    for s in (ab, os.path.abspath(ab), os.path.basename(ab)):               # 檔名雜湊：猜幾種常見寫法
        for h in (hashlib.sha1, hashlib.md5):
            d = h(s.encode('utf-8')).hexdigest(); cands.update(d[:n2] for n2 in (8, 10, 12, 16, 40) if n2 <= len(d))
    for c in cands:
        if '#' + c in idx: return idx['#' + c]
    return None


PEAKS_N = 600


def music_peaks(proj, ab):
    """整首的峰值包絡（0～1，PEAKS_N 點）給時間軸畫波形：ffmpeg 解成 8kHz 單聲道；快取 <專案>/reel/peaks/<sha1(絕對路徑)前16碼>.json（大小／修改時間有變才重算）。失敗回 None。"""
    try:
        k0 = _key(ab)
        pd = common.rpath(proj, 'peaks'); os.makedirs(pd, exist_ok=True)
        cf = os.path.join(pd, hashlib.sha1(os.path.abspath(ab).replace('\\', '/').encode('utf-8')).hexdigest()[:16] + '.json')
        try:
            c = common.load_json(cf)
            if c.get('key') == k0 and c.get('n') == PEAKS_N: return c['peaks']
        except Exception: pass
        import numpy as np
        r = subprocess.run([tools()[0], '-v', 'error', '-i', ab, '-vn', '-ac', '1', '-ar', '8000', '-f', 's16le', '-'], capture_output=True, timeout=120)
        x = np.abs(np.frombuffer(r.stdout, dtype=np.int16).astype(np.float32)) / 32768.0
        if not len(x): return None
        n = min(PEAKS_N, len(x)); edges = np.linspace(0, len(x), n + 1).astype(int)
        pk = np.maximum.reduceat(x, edges[:-1])
        mx = float(pk.max()) or 1.0
        peaks = [round(float(v) / mx, 3) for v in pk]
        tmp = cf + '.%d.part' % os.getpid()
        json.dump({'key': k0, 'n': PEAKS_N, 'file': ab, 'peaks': peaks}, open(tmp, 'w', encoding='utf-8')); os.replace(tmp, cf)
        return peaks
    except Exception:
        return None


SPEC_FPS = 25                      # aud2 頻譜預算檔（計畫 §4.4 A）：每秒 25 張
SPEC_BANDS = 60                    # 1/6 八度、20 Hz 起（20·2^(k/6)，k＝0…59，到約 18 kHz）
SPEC_WIN = 4096


def audio_spectrum(proj, ab):
    """整支檔的短時頻譜（給 EQ 抽屜畫背景頻譜）：48 kHz 單聲道、4096 點漢寧窗、每 1/25 秒一張、60 格 1/6 八度；
    值＝這一格的功率和 dBFS（正弦滿刻度＝0；漢寧窗 ENBW 已扣），存成 uint8：v＝round((dB+100)·2.55) 夾 0～255（0.39 dB 一階）。分段串流，不整檔讀進記憶體。
    快取 <專案>/暫存/spec/<sha1(路徑)前16碼>.u8＋.json（大小／修改時間有變才重算）。回 (meta, bytes)；失敗＝(None, 錯誤字串)。"""
    import numpy as np, time as _t
    t0 = _t.time()
    try:
        k0 = _key(ab); sd = common.rpath(proj, 'spec'); os.makedirs(sd, exist_ok=True)
        h = hashlib.sha1(os.path.abspath(ab).replace('\\', '/').encode('utf-8')).hexdigest()[:16]; cj, cb = os.path.join(sd, h + '.json'), os.path.join(sd, h + '.u8')
        try:
            c = common.load_json(cj)
            if c.get('key') == k0 and c.get('bands') == SPEC_BANDS and c.get('fps') == SPEC_FPS and os.path.getsize(cb) == c['n'] * SPEC_BANDS:
                return dict(c, cached=True), open(cb, 'rb').read()
        except Exception: pass
        sr, hop, W = 48000, 48000 // SPEC_FPS, SPEC_WIN
        win = np.hanning(W).astype(np.float32); scale = 2.0 / float(win.sum()); enbw = W * float((win.astype(np.float64) ** 2).sum()) / float(win.sum()) ** 2   # 漢寧窗等效雜訊頻寬 1.5 格：一格內的功率和 ÷ enbw＝正弦振幅²
        fr = np.fft.rfftfreq(W, 1.0 / sr); cen = [20.0 * 2 ** (k / 6.0) for k in range(SPEC_BANDS)]
        idx = []                                                                   # 每格涵蓋的 FFT bin（太窄＝取最近一格）
        for f in cen:
            lo, hi = f / 2 ** (1 / 12.0), f * 2 ** (1 / 12.0); a = int(np.searchsorted(fr, lo)); b = int(np.searchsorted(fr, hi))
            if b <= a: a = int(np.argmin(np.abs(fr - f))); b = a + 1
            idx.append((a, b))
        p = subprocess.Popen([tools()[0], '-v', 'error', '-i', ab, '-vn', '-ac', '1', '-ar', str(sr), '-f', 'f32le', '-'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        out = bytearray(); acc = np.zeros(SPEC_BANDS, np.float64); n = 0
        buf = np.zeros(W // 2, np.float32)                                         # 前面墊半個窗：第 i 張的中心＝i/25 秒
        CH = hop * 250; L = 0
        while True:
            raw = p.stdout.read(CH * 4)
            last = len(raw) < CH * 4
            x = np.frombuffer(raw[:len(raw) // 4 * 4], np.float32); L += len(x)
            buf = np.concatenate([buf, x]) if len(x) else buf
            if last: buf = np.concatenate([buf, np.zeros(W, np.float32)])
            m = (len(buf) - W) // hop + 1 if len(buf) >= W else 0
            if last: m = max(0, min(m, -(-L // hop) - n))                       # 總張數＝ceil(樣本數/hop)
            if m > 0:
                fr_ = np.lib.stride_tricks.as_strided(buf, shape=(m, W), strides=(buf.strides[0] * hop, buf.strides[0]))
                P = (np.abs(np.fft.rfft(fr_ * win, axis=1)) * scale) ** 2
                B = np.stack([P[:, a:b].sum(axis=1) for a, b in idx], axis=1) / enbw
                acc += B.sum(axis=0); n += m
                dB = 10 * np.log10(np.maximum(B, 1e-12))
                out += np.clip(np.round((dB + 100.0) * 2.55), 0, 255).astype(np.uint8).tobytes()
                buf = buf[m * hop:]
            if last: break
        p.wait(timeout=30)
        if n == 0: return None, '解不出聲音'
        avg = [round(float(10 * np.log10(max(v / n, 1e-12))), 2) for v in acc]
        meta = {'key': k0, 'file': ab, 'fps': SPEC_FPS, 'bands': SPEC_BANDS, 'f0': 20.0, 'per_oct': 6, 'n': n, 'avg': avg, 'db0': -100.0, 'k': 2.55}
        open(cb + '.part', 'wb').write(bytes(out)); os.replace(cb + '.part', cb)
        tmp = cj + '.%d.part' % os.getpid(); json.dump(meta, open(tmp, 'w', encoding='utf-8')); os.replace(tmp, cj)
        try:
            import perf; perf.record(proj, 'spectrum', os.path.basename(ab), _t.time() - t0, frames=n, dur_s=round(n / float(SPEC_FPS), 2))
        except Exception: pass
        return dict(meta, cached=False, took_ms=int((_t.time() - t0) * 1000)), bytes(out)
    except Exception as e:
        return None, str(e)


def music_entry(proj, m, FP=None, bidx=None):
    """music.json 一條（使用者欄位）→ reel_data 的完整一條（加 rel、name、dur、beats…）。"""
    ab = m['file']
    if not os.path.isabs(ab): ab = os.path.normpath(os.path.join(proj, ab))
    pa = probe_audio(ab, FP) if os.path.exists(ab) else {'dur': 0.0, 'has_audio': False, 'error': '檔案不存在'}
    try: rel = os.path.relpath(ab, proj).replace('\\', '/')
    except ValueError: rel = os.path.basename(ab)
    if rel.startswith('..'): rel = os.path.basename(ab)
    e = {'id': str(m['id']), 'file': ab, 'rel': rel, 'name': os.path.splitext(os.path.basename(ab))[0], 'dur': pa['dur'],
         'start_s': round(max(0.0, _num(m.get('start_s'), 0.0)), 3), 'in_s': round(max(0.0, _num(m.get('in_s'), 0.0)), 3),
         'gain_db': round(min(24.0, max(-60.0, _num(m.get('gain_db'), 0.0))), 2), 'mute': bool(m.get('mute', False)),
         'beats': [], 'downbeats': [], 'bpm': None, 'beat_state': 'none'}
    for k in ('fade_in', 'fade_out'):                                   # W10：時間軸上拖的淡入淡出（沒設＝不放，前端／輸出用舊預設）
        if m.get(k) is not None: e[k] = round(min(10.0, max(0.0, _num(m.get(k), 0.0))), 2)
        if m.get(k + '_curve') in ('log', 'exp', 'hsin', 'qsin'): e[k + '_curve'] = m[k + '_curve']   # fx3 #24 淡入淡出曲線（同 reel_audio.FADE_CURVES；tri＝預設不存）
    if m.get('kind') == 'sfx': e['kind'] = 'sfx'                       # ui87：音效（聲音庫）
    if isinstance(m.get('lic'), dict): e['lic'] = m['lic']              # F7：授權資訊（歌名、作者、授權碼、網址；reel_edit.clean_lic 清過）
    if pa.get('error'): e['error'] = pa['error']
    if not pa.get('error'):
        pk = music_peaks(proj, ab)
        if pk: e['peaks'] = pk
    b = _beat_lookup(bidx if bidx is not None else _beat_cache_index(proj), ab)
    if b:
        if b.get('ok') is False or b.get('error'): e['beat_state'] = 'failed'; e['beat_error'] = str(b.get('error') or '')[:300]
        elif not b.get('beats'): e['beat_state'] = 'failed'; e['beat_error'] = '沒偵測到節拍（音訊太短或整段無聲）'
        else:
            e['beats'] = [round(float(x), 4) for x in b.get('beats') or []]
            e['downbeats'] = [round(float(x), 4) for x in b.get('downbeats') or []]
            e['bpm'] = round(float(b['bpm']), 2) if b.get('bpm') else None
            e['beat_state'] = 'done'; e['beat_src'] = 'auto'
    bu = m.get('beats_user')
    if isinstance(bu, dict) and isinstance(bu.get('beats'), list) and bu['beats']:   # 使用者 ×2／÷2 修正蓋掉自動結果
        e['beats'] = [round(float(x), 4) for x in bu['beats']]
        e['downbeats'] = [round(float(x), 4) for x in bu.get('downbeats') or []]
        e['bpm'] = round(float(bu['bpm']), 2) if bu.get('bpm') else e['bpm']
        e['beats_user'] = bu; e['beat_state'] = 'done'; e['beat_src'] = 'user'; e.pop('beat_error', None)
    return e


# ---------- 旁白軌（v0.5.21）：<專案>/reel/voice.json {version, voice:[{id, file, start_s, in_s, out_s, gain_db, mute}]} ----------
def voice_path(proj):
    return common.rpath(proj, 'voice.json')


def read_voice_doc(proj):
    try: j = common.load_json(voice_path(proj))
    except Exception: j = {}
    if isinstance(j, list): j = {'voice': j}
    return [v for v in (j.get('voice') or []) if isinstance(v, dict) and v.get('id') and v.get('file')]


def _layers(proj, story):
    """A5 疊加影像軌：layers.json → anchor 依目前故事算好 start_s 的文件（沒有＝空文件）。"""
    try:
        import reel_layers
        return reel_layers.abs_times(story, reel_layers.load_layers(proj))
    except Exception: return {'version': 1, 'tracks': [], 'items': []}


def load_cards(proj):
    """字卡（kacha-44）：<專案>/reel/cards.json → 乾淨清單（reel_text.clean_card；沒有檔案＝[]）。"""
    import reel_text
    return reel_text.load_cards(proj)


def voice_entry(proj, v, FP=None):
    """voice.json 一條 → 完整一條（加 rel、name、dur、peaks）。out_s 沒給或超過＝檔尾。"""
    ab = v['file'] if os.path.isabs(v['file']) else os.path.normpath(os.path.join(proj, v['file']))
    pa = probe_audio(ab, FP) if os.path.exists(ab) else {'dur': 0.0, 'has_audio': False, 'error': '檔案不存在'}
    dur = pa['dur'] or 0.0
    a0 = round(max(0.0, _num(v.get('in_s'), 0.0)), 3); a1 = _num(v.get('out_s'), None)
    if a1 is None or a1 <= a0 or (dur and a1 > dur): a1 = dur or (a0 + 1.0)
    e = {'id': str(v['id']), 'file': ab, 'rel': os.path.basename(ab), 'name': os.path.splitext(os.path.basename(ab))[0], 'dur': dur,
         'start_s': round(max(0.0, _num(v.get('start_s'), 0.0)), 3), 'in_s': a0, 'out_s': round(a1, 3),
         'gain_db': round(min(24.0, max(-60.0, _num(v.get('gain_db'), 0.0))), 2), 'mute': bool(v.get('mute', False))}
    tk = int(min(7, max(0, _num(v.get('track'), 0.0) or 0)))
    if tk: e['track'] = tk   # W6：第幾條旁白軌
    try:
        import reel_audio; fx = reel_audio.fx_store(v.get('audio_fx'))   # aud1：旁白的人聲優化
        if fx: e['audio_fx'] = fx
    except Exception: pass
    if pa.get('error'): e['error'] = pa['error']
    else:
        pk = music_peaks(proj, ab)
        if pk: e['peaks'] = pk
    return e


def load_voice(proj):
    FP = tools()[1]; out, warns = [], []
    for v in read_voice_doc(proj):
        e = voice_entry(proj, v, FP); out.append(e)
        if e.get('error'): warns.append('旁白 %s：%s' % (e['name'], e['error']))
    return out, warns


def main_audio_info(proj, spec, media):
    """多機訪談主混音（v0.5.21）：有 → {file, name, dur, peaks}，並在對得上的攝影機素材加 media[].cam_offset（錄音機時間＝素材秒 − cam_offset）。沒有回 None。"""
    mm = reel_audio.main_mix(spec, proj)
    if not mm: return None
    for m in media:
        off = reel_audio.main_offset(mm, m.get('abs') or m.get('rel'))
        if off is not None and m.get('kind') == 'video': m['cam_offset'] = off
    pa = probe_audio(mm['file'])
    e = {'file': mm['file'], 'name': os.path.splitext(os.path.basename(mm['file']))[0], 'dur': pa.get('dur') or 0.0}
    try:                                                                 # H2c 講話者分軌：[{id, name, file（還沒產＝None）, dur, shift}]；分軌秒＝主混音秒＋shift（shift＝−主混音自己的偏移）
        sk = []
        for x in common.spk_stems(spec, proj, make=False):
            d = probe_audio(x['file']).get('dur') or 0.0 if x['file'] else 0.0
            c = reel_audio.cal_clean(x.get('cal'))
            sk.append(dict({'id': x['id'], 'name': x['name'], 'file': x['file'], 'dur': d, 'shift': -(mm.get('main_offset_s') or 0.0)}, **({'cal': c} if c else {})))
        if sk: e['spk'] = sk
    except Exception as ex: e['spk_error'] = str(ex)[-200:]
    if pa.get('error'): e['error'] = pa['error']                   # 主混音通常整場（一小時起跳）：不算波形（600 點對幾秒的片段沒意義，第一次解碼又慢）
    return e


def rec_offsets(spec, media):
    """家族共用的錄音機時間：攝影機素材加 media[].rec_off（素材秒 ＝ 錄音機秒 ×(1＋rec_ppm×1e-6) ＋ rec_off；偏移同訪談剪輯清單的 in_s－src_s，
    不看主混音檔在不在、也不扣主混音自己的偏移）。講話者機位 ＞ 全景 ＞ podcast.cameras[]（含續錄段）。切子專案停在同一時間點用（desktop/tlshared.js FAMT）。"""
    pc = (spec or {}).get('podcast') if isinstance(spec, dict) else None
    if not isinstance(pc, dict): return
    try: md = common.media_dir(spec)
    except Exception: md = ''
    rows = [(s.get('camera'), s.get('camera_offset_s'), s.get('camera_drift_ppm')) for s in pc.get('speakers') or [] if isinstance(s, dict)]
    w = pc.get('wide')
    if isinstance(w, dict): rows.append((w.get('camera'), w.get('offset_s'), w.get('drift_ppm')))
    rows += [(c.get('file'), c.get('offset_s'), c.get('drift_ppm')) for c in pc.get('cameras') or [] if isinstance(c, dict) and c.get('offset_s') is not None]
    offs = {}
    for f, o, d in rows:
        if f: offs.setdefault(reel_audio._pkey(os.path.join(md, str(f))), (reel_audio._f(o, 0.0), reel_audio._f(d, 0.0)))
    for m in media:
        hit = offs.get(reel_audio._pkey(os.path.join(md, str(m.get('abs') or m.get('rel') or '')))) if m.get('kind') == 'video' else None
        if hit:
            m['rec_off'] = hit[0]
            if hit[1]: m['rec_ppm'] = hit[1]


CAM_EDGE_S = 0.02   # 換機位：另一台的畫面要蓋住整段（素材頭尾各容許這麼多，約半格）


def cam_tracks(proj, spec, media):
    """vmulti：正片影像多軌的攝影機清單（先跑過 rec_offsets）。只有訪談交棒出來的正片（parent.handoff）且對得上錄音機時間的攝影機 ≥2 台才有，其他專案＝[]（畫面、輸出都跟以前一樣）。
    順序＝訪談數字鍵順序（common.cam_order）＝影像軌 V1、V2…。[{key（全景＝wide，其他＝第一位講話者名）, name（全景＝''，介面自己翻）, role, files:[素材 id：主檔、續錄段依時間]}]"""
    par = (spec or {}).get('parent') if isinstance(spec, dict) else None
    pc = (spec or {}).get('podcast') if isinstance(spec, dict) else None
    if not (isinstance(par, dict) and par.get('handoff') and isinstance(pc, dict)): return []
    try: md = common.media_dir(spec)
    except Exception: md = ''
    by = {}
    for m in media:
        if m.get('kind') == 'video' and m.get('rec_off') is not None: by[reel_audio._pkey(os.path.join(md, str(m.get('abs') or m.get('rel') or '')))] = m
    w = pc.get('wide') if isinstance(pc.get('wide'), dict) else {}
    wide = [{'key': 'wide', 'label': '', 'source': w['camera'], 'role': 'wide'}] if w.get('camera') else []
    groups = [dict(g, role='close') for g in common.cam_groups(pc)]
    try: has_px = bool(common.load_json(common.shared_path(proj, 'proxy', 'proxies.json')).get('cams'))
    except Exception: has_px = False
    more = common.cam_more(pc); out = []
    for c in common.cam_order(wide, groups, has_px):
        files = []
        for f in [c['source']] + [x['file'] for x in more.get(c['source'], [])]:
            m = by.get(reel_audio._pkey(os.path.join(md, str(f))))
            if m and m['id'] not in files: files.append(m['id'])
        if files: out.append({'key': c['key'], 'name': c.get('label') or '', 'role': c['role'], 'files': files})
    return out if len(out) >= 2 else []


def cam_of(cams, mid):
    """素材 id → 它是哪一台（cams 的索引）；不是攝影機素材＝None。"""
    return next((i for i, c in enumerate(cams or []) if mid in c['files']), None)


def cam_switch(clip, cams, by_id, to):
    """vmulti 換機位：這一段換成第 to 台（cams 的索引）在同一刻的畫面。回 (新片段, '')；換不了回 (None, 原因)：
    same＝本來就是這台、nocam＝這段不是攝影機素材、curve＝變速曲線、none＝那台在這一刻沒有畫面、bad＝沒有這台。
    錄音機秒＝(素材秒−rec_off)÷(1＋rec_ppm×1e-6)；入點、出點、這段字幕的時間（素材秒）一起換＝主混音位置不變（H2 聲音連續照舊）。
    構圖回置中（另一台取景不同）；其他（調色、音量、淡入淡出、轉場、字幕文字、關鍵影格）不動。desktop/tlshared.js CAMS.switch 同公式（tests/test_vmulti 對拍）。"""
    if not isinstance(to, int) or not 0 <= to < len(cams or []): return None, 'bad'
    m = by_id.get(clip.get('media')); cur = cam_of(cams, clip.get('media'))
    if cur is None or not m or m.get('rec_off') is None: return None, 'nocam'
    if cur == to: return None, 'same'
    if isinstance(clip.get('curve'), dict) and clip['curve'].get('pts'): return None, 'curve'
    k0 = 1 + float(m.get('rec_ppm') or 0) * 1e-6; o0 = float(m['rec_off'])
    for fid in cams[to]['files']:
        n = by_id.get(fid)
        if not n or n.get('rec_off') is None: continue
        k1 = 1 + float(n.get('rec_ppm') or 0) * 1e-6; o1 = float(n['rec_off'])
        f = lambda s: round((float(s) - o0) / k0 * k1 + o1, 6)
        a, b = f(clip['in_s']), f(clip['out_s'])
        if a < -CAM_EDGE_S or (n.get('dur') and b > float(n['dur']) + CAM_EDGE_S): continue
        c = json.loads(json.dumps(clip)); sh = max(0.0, -a)                      # 頭差不到半格：夾到 0（出點照挪，長度不變）
        c.update(media=fid, in_s=round(a + sh, 6), out_s=round(b + sh, 6), crop=default_crop())
        if n.get('rel'): c['source'] = n['rel']
        for q in c.get('captions_auto') or []:
            if not isinstance(q, dict): continue
            for kk in ('t0', 't1'):
                if q.get(kk) is not None: q[kk] = round(f(q[kk]) + sh, 3)
            if isinstance(q.get('o'), list): q['o'] = [round(f(x) + sh, 3) for x in q['o']]
        return c, ''
    return None, 'none'


def load_music(proj):
    """回 (music 完整清單, beat_grid, warnings)。"""
    mus, g = read_music_doc(proj)
    FP = tools()[1]; bidx = _beat_cache_index(proj); out, warns = [], []
    for m in mus:
        e = music_entry(proj, m, FP, bidx); out.append(e)
        if e.get('error'): warns.append('音樂 %s：%s' % (e['name'], e['error']))
    if g.get('music') not in {e['id'] for e in out}: g['music'] = None
    return out, g, warns


def merge_faces(proj, media):
    """<專案>/reel/faces.json → media[].faces（沒做過的素材不加欄位）。接受 {faces:{id:[…]}}、{id:[…]}、{id:{faces:[…]}}。"""
    try: j = common.load_json(common.rpath(proj, 'faces.json'))
    except Exception: return
    if not isinstance(j, dict): return
    src = j.get('faces') if isinstance(j.get('faces'), dict) else (j.get('media') if isinstance(j.get('media'), dict) else j)
    by_id = {m['id']: m for m in media}
    for k, v in src.items():
        m = by_id.get(k)
        if not m: continue
        if isinstance(v, dict):
            try: k0 = _key(m['abs'])
            except OSError: k0 = ''
            if v.get('key') and not (str(v['key']) == k0 or str(v['key']).startswith(k0 + ':')): continue   # 鍵＝大小:修改時間[:引擎]；檔案改過：舊結果不用
            v = v.get('faces')
        if isinstance(v, list): m['faces'] = [f for f in v if isinstance(f, dict) and isinstance(f.get('box'), list) and len(f['box']) == 4]


def build(proj, thumbs=True, strips='auto'):
    t0 = time.time()
    reel_text.use_project(proj)   # H1：版面座標畫布依輸出規格（直式 1080×1920／橫式 1920×1080）
    spec = common.load_spec(proj)
    o = spec.get('output', {})
    fps = (o.get('fps_num', 30) / (o.get('fps_den', 1) or 1))
    target = {'w': o.get('width', 1080), 'h': o.get('height', 1920), 'fps': round(fps, 3),
              'seconds': o.get('target_seconds', 20), 'tolerance': o.get('duration_tolerance_s', 0.1)}
    if spec.get('parent') and not o.get('target_enabled', True): target['seconds'] = 0      # 子專案長度跟著來源：沒自己設過目標＝0（短片頁不畫目標）
    media, warnings = load_media(proj, spec, thumbs=thumbs, strips=strips)
    merge_pipeline(proj, media)
    merge_faces(proj, media)
    music, beat_grid, mwarn = load_music(proj); warnings += mwarn
    voice, vwarn = load_voice(proj); warnings += vwarn
    cards = load_cards(proj)
    main_audio = main_audio_info(proj, spec, media)
    rec_offsets(spec, media)
    cams = cam_tracks(proj, spec, media)                                        # vmulti：正片影像多軌（其他專案＝[]）
    migrate_lead(proj)   # reelgap：舊的 settings.lead_s 搬到第一段 gap_s（要在取簽章之前）
    sig0 = story_sig(proj)   # 先取簽章再讀檔：中間被外部改了，簽章比資料舊 → 下次存檔判衝突（不會漏）
    story, story_src = load_story(proj, media, fps)
    try: story = reel_text.fill_lead(story, common.load_json(settings_path(proj)))   # 還沒有 story.json 的舊專案
    except Exception: pass
    used = {s.get('media') for s in story}
    mids = {m['id']: m for m in media}
    for m in media:
        m['used'] = m['id'] in used
        for w in m.pop('warn'): warnings.append('%s：%s' % (m['rel'], w))
        m.pop('_tp', None); m.pop('_sp', None)
    for s in story:                                                            # 每段同時帶 media（代號）與 source（相對路徑）
        if s.get('media') in mids: s['source'] = mids[s['media']]['rel']
    miss = [s for s in story if s.get('media') not in mids]
    if miss: warnings.append('故事裡有 %d 段找不到素材（檔案被移走或改名）' % len(miss))
    tot = sum((float(s['out_s']) - float(s['in_s'])) / float(s.get('speed') or 1) for s in story) + sum(reel_text.gap_of(s) for s in story[1:])   # reelgap：成片長（中間空白算、開頭不算）
    if story and target['seconds'] and abs(tot - target['seconds']) > target['tolerance']:
        warnings.append('故事總長 %.2f 秒，目標 %s 秒（差 %+.2f 秒）' % (tot, target['seconds'], tot - target['seconds']))
    pj = lambda *a: os.path.exists(os.path.join(proj, *a))
    return {'name': spec.get('name') or os.path.basename(proj), 'proj': proj, 'mode': 'reel', 'target': target,
            'media_dir': common.media_dir(spec), 'media': media, 'music': music, 'beat_grid': beat_grid, 'voice': voice, 'cards': cards, 'layers': _layers(proj, story), 'main_audio': main_audio, 'cams': cams, 'settings': read_settings(proj), 'platforms': reel_text.PLATFORMS, 'presets': reel_text.EXPORT_PRESETS, 'story': story, 'story_sig': sig0, 'story_src': story_src, 'total_s': round(tot, 3),
            'warnings': warnings, 'xmp': dict(XSTAT, notice=xs.notice(proj)),
            'pipeline': {'windows': pj('windows.json'), 'select': pj('pipeline_out', 'table.csv'),
                         'speech': pj('pipeline_out', 'speech.csv'), 'draft': pj('cutlist_draft.json')},
            'elapsed_s': round(time.time() - t0, 2)}


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    PROJ, args = common.parse_project()
    if '--strips-only' in args:                    # 背景：產全部縮圖條
        try:                                       # 背景工作降一級優先權（ffmpeg 子行程繼承），不跟監視器 mpv／介面搶 CPU（2026-11-04）
            if os.name == 'nt': import ctypes; ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
            else: os.nice(10)
        except Exception: pass
        try: load_media(PROJ, common.load_spec(PROJ), thumbs=True, strips=True, ff_workers=1)   # 背景只用 1 個 ffmpeg
        finally:
            try: os.remove(common.rpath(PROJ, 'strips.lock'))
            except OSError: pass
        sys.exit(0)
    if '--devices-only' in args:                   # 補掃拍攝裝置（舊專案缺 make／model）：只補缺的欄位
        print(json.dumps(backfill_devices(PROJ, common.load_spec(PROJ)), ensure_ascii=False)); sys.exit(0)
    d = build(PROJ, thumbs='--no-thumbs' not in args, strips=True if '--strips' in args else 'bg' if '--strips-bg' in args else 'auto')
    xs.count_log('reel_data', run=XSTAT['probed'], xmp=XSTAT['probe_xmp'])
    print(json.dumps(d, ensure_ascii=False))
