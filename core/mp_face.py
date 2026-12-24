"""MediaPipe 臉部分析（D1，2026-11-25）：影片＋時間範圍／每 N 秒取樣 → 每點臉框、臉數、嘴巴開合、頭部轉向、表情前幾名。
python -I -X utf8 core/mp_face.py --video <影片> [--start 秒] [--end 秒] [--step 秒 | --times t1,t2,…] [--mode landmark|detect]
        [--width 640] [--max-faces 4] [--cache-dir <資料夾>] [--out <json 路徑>] [--force] [--ensure-models]
  --mode landmark（預設）：FaceLandmarker（478 點＋blendshapes＋轉換矩陣）；每臉＝box／score(無)／mouth_open／jaw_open／yaw／pitch／roll／expr（blendshape 前 3 名，不含 _neutral）。
  --mode detect：只跑 face_detector（BlazeFace short-range）；每臉＝box／score。快（約 landmark 的 1/3～1/2），沒有嘴型與表情。
  --times：逗號分隔的秒，優先於 --start／--end／--step。--step 預設 1.0；--start 預設 0；--end 預設影片長度。
  --ensure-models：只檢查／下載缺的模型檔（runtime/models/mediapipe/，核 sha256）後離開，不分析。
  最後一行 JSON：{ok, engine, mode, video, points:[{t, n, faces:[…]}], stats:{n_points, n_faces, ms_per_frame, elapsed_s, cached, rss_mb}, [error, note]}。
  box＝[x1,y1,x2,y2]，0～1，顯示方向（ffmpeg 預設 autorotate）；t＝素材時間（秒）。只存摘要、不存 478 點。
快取鍵（設計 §3）＝檔案指紋（xmp_sidecar.fingerprint：大小＋前後 1 MB 雜湊）＋引擎版本（mediapipe 版本＋模型檔 sha＋ENGINE_VER）＋參數（mode／取樣點／寬度／max-faces）。
  快取檔 <cache-dir>/<指紋id>_<參數雜湊>.json；cache-dir 預設 <EDITDESK_CACHE｜工作區>/_build/mp_face_cache。
D1 只新增模組與比對，**不接正式偵測流程**（face_detect.py 仍 Vision／YuNet）。切換時 faces.json／.xmp 的引擎鍵要升版（見 內部開發報告）。
函式（給之後的 core 呼叫）：ensure_models(names, progress)、load_engine(mode, max_faces)、analyze_rgb(eng, rgb)、analyze_video(video, …)。"""
import hashlib, json, math, os, shutil, subprocess, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common

ENGINE_VER = 3                      # 2＝O3 S3：landmark 每臉多 smile（mouthSmileLeft／Right 平均）；3＝G8：每臉多 lm（5 特徵點，YuNet 順序）
MODEL_DIR_REL = os.path.join('runtime', 'models', 'mediapipe')
_G = 'https://storage.googleapis.com/mediapipe-models/'
# 名稱 → (檔名, sha256, 來源網址)；來源與說明見 runtime/models/mediapipe/SOURCES.md
MODELS = {
    'face_detector': ('blaze_face_short_range.tflite', 'b4578f35940bf5a1a655214a1cce5cab13eba73c1297cd78e1a04c2380b0152f',
                      _G + 'face_detector/blaze_face_short_range/float16/latest/blaze_face_short_range.tflite'),
    'face_landmarker': ('face_landmarker.task', '64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff',
                        _G + 'face_landmarker/face_landmarker/float16/latest/face_landmarker.task'),
    'pose_landmarker': ('pose_landmarker_lite.task', '59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a',
                        _G + 'pose_landmarker/pose_landmarker_lite/float16/latest/pose_landmarker_lite.task'),
}
# 嘴巴開合用的 landmark 編號：13／14＝內唇上／下，10／152＝額頭上／下巴（量臉高）
LIP_UP, LIP_DN, FACE_TOP, FACE_BOT = 13, 14, 10, 152
# G8：5 特徵點（YuNet 順序＝畫面左眼、畫面右眼、鼻尖、畫面左嘴角、畫面右嘴角）；虹膜中心 468／473（478 點模型才有）、鼻尖 1、嘴角 61／291
EYE_A, EYE_B, NOSE, MOUTH_A, MOUTH_B = 468, 473, 1, 61, 291


def emit(**k):
    print(json.dumps(k, ensure_ascii=False), flush=True)


# ---------- 模型檔 ----------
def models_dir():
    """安裝版：main.js 設 EDITDESK_MODELS＝Resources/models → 用其下 mediapipe/；開發／分區＝<工作區>/runtime/models/mediapipe。"""
    env = os.environ.get('EDITDESK_MODELS')
    if env and os.path.isdir(os.path.join(env, 'mediapipe')): return os.path.join(env, 'mediapipe')
    return os.path.join(common.ZONE, MODEL_DIR_REL)


def _sha256(p):
    h = hashlib.sha256()
    with open(p, 'rb') as fh:
        for b in iter(lambda: fh.read(1 << 20), b''): h.update(b)
    return h.hexdigest()


def model_path(name):
    return os.path.join(models_dir(), MODELS[name][0])


def ensure_models(names=('face_detector', 'face_landmarker'), progress=None, verify=True):
    """缺檔就下載（第一次用才下載；沒接 UI）。回 {name: 路徑｜None, errors:{name: 原因}}。
    C4-1 起改走 core/model_dl.py 通用下載器（續傳、sha256、進度）；progress(name, 狀態文字)。"""
    import model_dl
    d = models_dir(); os.makedirs(d, exist_ok=True); out, errors = {}, {}
    for n in names:
        fn, sha, url = MODELS[n]; p = os.path.join(d, fn); out[n] = None
        try:
            if os.path.exists(p) and (not verify or _sha256(p) == sha): out[n] = p; continue
            if os.path.exists(p): os.remove(p)                           # sha 不符＝壞檔或上游更新：重抓
            f = {'name': fn, 'sha256': sha, 'urls': [url]}
            for mf in model_dl.load_manifest().values():                 # 清單有這個檔就用清單的大小（磁碟檢查、百分比用）
                for x in mf['files']:
                    if x['name'] == fn and x['sha256'] == sha: f['size'] = x['size']; f['urls'] = x['urls']
            def ev(**k):
                if progress and k.get('state') in ('downloading', 'done') and k.get('file') == fn: progress(n, '下載中 %s' % fn if k['state'] == 'downloading' else '完成 %s' % fn)
            r = model_dl.ensure_files(n, [f], d, emit=ev)
            if r['ok']: out[n] = p
            else: errors[n] = '下載失敗 %s：%s' % (fn, r['errors'][0].get('detail') or r['errors'][0]['code'])
        except Exception as e:
            errors[n] = '%s：%s' % (fn, e)
    out['errors'] = errors
    return out


# ---------- 引擎 ----------
def engine_key(mode):
    import mediapipe as mp
    names = ['face_detector'] if mode == 'detect' else ['face_landmarker']
    sh = '+'.join(MODELS[n][1][:8] for n in names)
    return 'mp%s-%s-%s-v%d' % (mp.__version__, mode, sh, ENGINE_VER)


def load_engine(mode='landmark', max_faces=4):
    """回 {mode, mp, det}；缺模型／沒裝 mediapipe 丟 RuntimeError（呼叫端決定要不要 ensure_models）。"""
    try:
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision
    except Exception as e:
        raise RuntimeError('沒裝 mediapipe（%s）；pip install mediapipe' % e)
    name = 'face_detector' if mode == 'detect' else 'face_landmarker'
    p = model_path(name)
    if not os.path.exists(p): raise RuntimeError('缺模型檔 %s（先 ensure_models）' % p)
    # 模型用記憶體載入：Windows 上含中文的路徑 mediapipe 讀不到（同 face_detect 的 YuNet 做法）
    with open(p, 'rb') as fh: buf = fh.read()
    base = BaseOptions(model_asset_buffer=buf)
    if mode == 'detect':
        det = vision.FaceDetector.create_from_options(vision.FaceDetectorOptions(base_options=base, running_mode=vision.RunningMode.IMAGE, min_detection_confidence=0.5))
    else:
        det = vision.FaceLandmarker.create_from_options(vision.FaceLandmarkerOptions(
            base_options=base, running_mode=vision.RunningMode.IMAGE, num_faces=max_faces, min_face_detection_confidence=0.5,
            output_face_blendshapes=True, output_facial_transformation_matrixes=True))
    return {'mode': mode, 'mp': mp, 'det': det}


def _euler(np, M):
    R = np.array(M, dtype=np.float64).reshape(4, 4)[:3, :3]
    R = R / np.maximum(np.linalg.norm(R, axis=0), 1e-9)                  # 去掉縮放
    sy = math.hypot(R[0, 0], R[1, 0])
    pitch = math.degrees(math.atan2(R[2, 1], R[2, 2])); yaw = math.degrees(math.atan2(-R[2, 0], sy)); roll = math.degrees(math.atan2(R[1, 0], R[0, 0]))
    if abs(pitch) > 90: pitch = pitch - math.copysign(180.0, pitch)      # 臉朝向相機時 MediaPipe 的 Z 軸朝後 → 折回 ±90 內
    return round(yaw, 1), round(pitch, 1), round(roll, 1)


def _tiles(w, h):
    """非正方形畫面切成邊長＝短邊、約 50% 重疊的正方形（(x, y, 邊長)）。BlazeFace short-range 內部縮成 128×128 且只適合大臉：
    16:9 整張丟進去，佔畫面 12% 寬的臉會縮到 ~15 px 而漏掉（D1 實測 FX3 機位整批漏、還會報假臉）；切成正方形後臉在模型輸入裡大 1.8 倍。"""
    s = min(w, h); L = max(w, h)
    if w == h: return [(0, 0, s)]
    n = int(math.ceil((L - s) / (s * 0.5))) + 1
    pos = [int(round(i * (L - s) / (n - 1))) for i in range(n)]
    return [(x, 0, s) for x in pos] if w > h else [(0, y, s) for y in pos]


def analyze_rgb(eng, rgb, tile=True):
    """rgb＝H×W×3 uint8（numpy）。回 [face…]（見檔頭欄位）。非正方形預設切方塊各跑一次再合併（tile=False＝整張一次，只給比對用）。"""
    h, w = rgb.shape[:2]
    if not tile or w == h: return _analyze_one(eng, rgb)
    cand = []
    for (ox, oy, s) in _tiles(w, h):
        for f in _analyze_one(eng, rgb[oy:oy + s, ox:ox + s]):
            if 'lm' in f: f['lm'] = [round((v * s + (ox if i % 2 == 0 else oy)) / (w if i % 2 == 0 else h), 4) for i, v in enumerate(f['lm'])]
            b = f['box']; f['box'] = [round(max(0.0, (b[0] * s + ox) / w), 4), round(max(0.0, (b[1] * s + oy) / h), 4), round(min(1.0, (b[2] * s + ox) / w), 4), round(min(1.0, (b[3] * s + oy) / h), 4)]
            f['_cd'] = math.hypot((b[0] + b[2]) / 2 - 0.5, (b[1] + b[3]) / 2 - 0.5)       # 離自己那塊中心越近越完整
            cand.append(f)
    keep = []
    for f in sorted(cand, key=lambda f: f['_cd']):                                          # 重疊區同一張臉會出現兩次：留離塊中心近的
        a = f['box']; ar = (a[2] - a[0]) * (a[3] - a[1])
        dup = False
        for g in keep:
            bq = g['box']; i = max(0, min(a[2], bq[2]) - max(a[0], bq[0])) * max(0, min(a[3], bq[3]) - max(a[1], bq[1]))
            if i > 0.5 * min(ar, (bq[2] - bq[0]) * (bq[3] - bq[1])): dup = True; break
        if not dup: keep.append(f)
    for f in keep: f.pop('_cd', None)
    return sorted(keep, key=lambda f: f['box'][0])


def _analyze_one(eng, rgb):
    import numpy as np
    mp = eng['mp']; h, w = rgb.shape[:2]
    res = eng['det'].detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb)))
    faces = []
    if eng['mode'] == 'detect':
        for d in res.detections:
            b = d.bounding_box
            faces.append({'box': [round(max(0.0, b.origin_x / w), 4), round(max(0.0, b.origin_y / h), 4), round(min(1.0, (b.origin_x + b.width) / w), 4), round(min(1.0, (b.origin_y + b.height) / h), 4)],
                          'score': round(float(d.categories[0].score), 3)})
        return faces
    for i, lm in enumerate(res.face_landmarks):
        xs = [p.x for p in lm]; ys = [p.y for p in lm]
        f = {'box': [round(max(0.0, min(xs)), 4), round(max(0.0, min(ys)), 4), round(min(1.0, max(xs)), 4), round(min(1.0, max(ys)), 4)]}
        fh = math.hypot((lm[FACE_TOP].x - lm[FACE_BOT].x) * w, (lm[FACE_TOP].y - lm[FACE_BOT].y) * h)
        gap = math.hypot((lm[LIP_UP].x - lm[LIP_DN].x) * w, (lm[LIP_UP].y - lm[LIP_DN].y) * h)
        f['mouth_open'] = round(gap / fh, 4) if fh > 0 else 0.0
        pts = [lm[i] for i in (EYE_A, EYE_B, NOSE, MOUTH_A, MOUTH_B)]
        if pts[0].x > pts[1].x: pts[0], pts[1] = pts[1], pts[0]               # 眼睛／嘴角一律畫面左的在前（臉躺著時用 x 排會翻，方向另由 skin／構圖處理）
        if pts[3].x > pts[4].x: pts[3], pts[4] = pts[4], pts[3]
        f['lm'] = [round(v, 4) for p_ in pts for v in (p_.x, p_.y)]
        if i < len(res.face_blendshapes):
            bs = {c.category_name: c.score for c in res.face_blendshapes[i]}
            f['jaw_open'] = round(float(bs.get('jawOpen', 0.0)), 3)
            f['smile'] = round(float((bs.get('mouthSmileLeft', 0.0) + bs.get('mouthSmileRight', 0.0)) / 2), 3)
            f['expr'] = [[k, round(float(v), 3)] for k, v in sorted(((k, v) for k, v in bs.items() if k != '_neutral'), key=lambda kv: -kv[1])[:3]]
        if i < len(res.facial_transformation_matrixes):
            f['yaw'], f['pitch'], f['roll'] = _euler(np, res.facial_transformation_matrixes[i])
        faces.append(f)
    return faces


# ---------- 取樣 ----------
def sample_times(start, end, step, times=None):
    if times: return [round(float(t), 3) for t in times]
    out, t = [], float(start)
    while t < end - 1e-6: out.append(round(t, 3)); t += step
    return out or [round(float(start), 3)]


def duration(ffprobe, video):
    r = subprocess.run([ffprobe, '-v', 'error', '-show_entries', 'format=duration', '-of', 'default=nw=1:nk=1', video], capture_output=True, timeout=60)
    try: return float(r.stdout.decode().strip())
    except ValueError: return 0.0


def grab_frame(ffmpeg, video, t, width):
    """單點抓一張（-ss 在 -i 前＝快速定位）；回 RGB numpy 或 None。ffmpeg 預設 autorotate。"""
    import cv2, numpy as np
    r = subprocess.run([ffmpeg, '-v', 'error', '-ss', '%.3f' % t, '-i', video, '-map', '0:v:0', '-an', '-sn', '-frames:v', '1', '-vf', 'scale=%d:-2' % width,
                        '-f', 'image2pipe', '-c:v', 'bmp', '-'], capture_output=True, timeout=120)
    if not r.stdout: return None
    img = cv2.imdecode(np.frombuffer(r.stdout, dtype=np.uint8), cv2.IMREAD_COLOR)
    return None if img is None else cv2.cvtColor(img, cv2.COLOR_BGR2RGB)


def _rss_mb():
    try:
        import resource
        v = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return round(v / (1024 * 1024 if sys.platform == 'darwin' else 1024), 1)    # macOS 單位 bytes、Linux KB
    except Exception: return None


def _cache_path(cache_dir, fp, mode, times, width, max_faces):
    ph = hashlib.sha1(json.dumps([engine_key(mode), mode, times, width, max_faces], sort_keys=True).encode()).hexdigest()[:12]
    return os.path.join(cache_dir, '%s_%s.json' % (fp['id'], ph))


def analyze_video(video, times, mode='landmark', width=640, max_faces=4, cache_dir=None, force=False, tools=None, progress=None):
    """回 {points:[{t,n,faces}], stats}。抓不到的點 n＝-1（失敗，與「沒臉 n＝0」分開）。"""
    import xmp_sidecar as xs
    tools = tools or common.load_tools(); ff = tools.get('ffmpeg', 'ffmpeg')
    fp = xs.fingerprint(video)
    if fp is None: raise RuntimeError('讀不到影片 %s' % video)
    cp = _cache_path(cache_dir, fp, mode, times, width, max_faces) if cache_dir else ''
    if cp and not force and os.path.exists(cp):
        try:
            d = common.load_json(cp); d['stats']['cached'] = True; return d
        except Exception: pass
    t0 = time.time(); eng = load_engine(mode, max_faces); pts, ms, nf = [], [], 0
    for i, t in enumerate(times):
        rgb = grab_frame(ff, video, t, width)
        if rgb is None: pts.append({'t': t, 'n': -1, 'faces': []}); continue
        a = time.perf_counter(); faces = analyze_rgb(eng, rgb); ms.append((time.perf_counter() - a) * 1000)
        pts.append({'t': t, 'n': len(faces), 'faces': faces}); nf += len(faces)
        if progress: progress(i + 1, len(times))
    st = {'n_points': len(times), 'n_faces': nf, 'ms_per_frame': round(sum(ms) / len(ms), 1) if ms else None, 'elapsed_s': round(time.time() - t0, 2), 'cached': False, 'rss_mb': _rss_mb()}
    d = {'engine': engine_key(mode), 'mode': mode, 'points': pts, 'stats': st}
    if cp:
        os.makedirs(cache_dir, exist_ok=True); common.save_json(cp, d, ensure_ascii=False)
    return d


# ---------- 機位切換（switch_content）的畫面分析（2026-12-05 rust_sw：從閉源 switch_content.py 原樣搬來，計畫決定 4a） ----------
# 特寫機每 STEP 秒一點：YuNet 臉框（每 DET_EVERY 點找一次）→ 放大 CROP 倍裁切 → FaceLandmarker 嘴型／表情（blendshapes）／頭向＋PoseLandmarker 姿勢。
# 結果（每點 {t, f, mo, bs, yaw, pitch, box, p}）寫成 <專案>/speaker_switch/motion_<機位雜湊>.json；怎麼「用」這些特徵切機位在閉源判斷段（atro-alg）。
import glob, re, threading

VER = 2                    # vis1（2026-12-01）：臉框改 YuNet＋每 2 秒找一次 → 舊快取（VER 1＝Mac Vision 每格找）不沿用
STEP = 0.5                 # 畫面取樣間隔（秒）
DET_EVERY = 4              # vis1：臉框每幾點重找一次（×STEP＝2 秒）；中間沿用上次的框，特徵點失敗／沒框才當場重找
WIDTH = 640
CROP = 2.4                 # 臉框放大倍數（D1：特寫機命中 93～98%）


def log(*a):
    print(*a, flush=True)


def _proxy_for(proj, src_name, src_path, loose=True):
    """這支素材的代理檔，沒有＝原檔。loose＝清單沒寫時照檔名猜（續錄檔不猜：別台可能有同名的檔）"""
    pj = os.path.join(proj, 'proxy', 'proxies.json')
    if os.path.exists(pj):
        try:
            px = common.load_json(pj)
            for c in px.get('cams', []) + (px.get('more') or []):                 # more＝續錄檔的代理（make_proxies --more）
                if c.get('source') == src_name and c.get('proxy') and os.path.exists(os.path.join(proj, c['proxy'])): return os.path.join(proj, c['proxy'])
        except Exception: pass
    stem = os.path.splitext(os.path.basename(src_name))[0]
    for p in sorted(glob.glob(os.path.join(proj, 'proxy', stem + '*.mp4'))) if loose else []:
        return p
    return src_path if src_path and os.path.exists(src_path) else None


def _fingerprint(p):
    try:
        import xmp_sidecar as xs
        fp = xs.fingerprint(p)
        if fp: return fp['id']
    except Exception: pass
    st = os.stat(p); return '%d_%d' % (st.st_size, int(st.st_mtime))


def _face_boxes(paths):
    """（YuNet 不能用時的退路）每張圖的臉框 [[x1,y1,x2,y2]…]（0～1）。Mac＝Vision（face_detect.vision_cmd）；都沒有＝MediaPipe detect（切方塊）。
    vis1（2026-12-01）起主路＝analyze_cam 裡逐格 YuNet（兩平台同一套；Vision 每格 20 ms、YuNet 3.4 ms，全景找臉 95.1→98.2%，見 內部計畫文件）。"""
    import face_detect as fd
    cmd = fd.vision_cmd()
    if cmd:
        try:
            r = {}
            for i in range(0, len(paths), 400):                         # 分批：單次呼叫 timeout 600 秒
                r.update(fd.run_vision(cmd, paths[i:i + 400]))
            return [[f['box'] for f in (r.get(p) or {}).get('faces', [])] for p in paths], 'vision'
        except Exception as e:
            log('Vision 失敗，改用 MediaPipe detect：%s' % e)
    import mp_face, cv2, numpy as np
    e = mp_face.load_engine('detect')
    return [[f['box'] for f in mp_face.analyze_rgb(e, cv2.cvtColor(fd._imread(cv2, np, p), cv2.COLOR_BGR2RGB))] for p in paths], 'mpdetect'   # wininst：不用 cv2.imread（Windows 非 ASCII 路徑讀不到）


def _yunet_boxes(eng, img):
    h, w = img.shape[:2]; eng['det'].setInputSize((w, h)); _, fs = eng['det'].detect(img)
    return [[float(f[0]) / w, float(f[1]) / h, float(f[0] + f[2]) / w, float(f[1] + f[3]) / h] for f in (fs if fs is not None else [])]


def _vt_route(video, tools):
    """vis1：Mac 沒代理、直接分析大原檔（寬或高 >1920）→ VideoToolbox 硬解＋scale_vt GPU 縮圖（4K HEVC 軟解 5.3 倍速、八核全滿 → 7.4 倍速、CPU 降約 100 倍）。
    回 (縮後高, 下載像素格式) 或 None（不是 Mac／小檔（代理軟解反而快）／有旋轉（scale_vt 轉不正，gotchas proxy2）／HDR／透明／探不到）。"""
    if sys.platform != 'darwin': return None
    try:
        fp = tools.get('ffprobe') or 'ffprobe'
        j = json.loads(subprocess.run([fp, '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height,pix_fmt,color_transfer:stream_tags=rotate:stream_side_data=rotation',
                                       '-of', 'json', video], capture_output=True, timeout=60).stdout or b'{}')
        st = (j.get('streams') or [{}])[0]
        w, h, pf = int(st.get('width') or 0), int(st.get('height') or 0), st.get('pix_fmt') or ''
        rot = (st.get('tags') or {}).get('rotate') or any(int(float(sd.get('rotation') or 0)) % 360 for sd in (st.get('side_data_list') or []) if 'rotation' in sd)
        if max(w, h) <= 1920 or rot or (st.get('color_transfer') or '') in ('smpte2084', 'arib-std-b67') or re.search(r'yuva|rgba|argb|bgra|abgr|gbrap|ya', pf): return None
        dl = {'yuv420p': 'nv12', 'yuvj420p': 'nv12', 'nv12': 'nv12', 'yuv420p10le': 'p010le', 'p010le': 'p010le', 'yuv422p10le': 'p210le', 'yuv422p': 'nv16'}.get(pf)
        if not dl: return None
        return int(round(WIDTH * h / w / 2)) * 2, dl
    except Exception:
        return None


def _decode_cmd(ff, video, a, n, out_pat, vt=None):
    """一次解碼（fps 濾鏡＝每 STEP 秒一張、640 寬），寫成 JPEG。vt＝_vt_route 的結果（GPU 縮圖）；None＝軟解＋CPU 縮圖（現行）。"""
    if vt:
        return [ff, '-v', 'error', '-nostdin', '-hwaccel', 'videotoolbox', '-hwaccel_output_format', 'videotoolbox_vld', '-ss', '%.3f' % a, '-i', video, '-map', '0:v:0', '-an', '-sn',
                '-vf', 'fps=%g,scale_vt=%d:%d,hwdownload,format=%s' % (1 / STEP, WIDTH, vt[0], vt[1]), '-frames:v', str(n), '-q:v', '3', out_pat]
    return [ff, '-v', 'error', '-nostdin', '-ss', '%.3f' % a, '-i', video, '-map', '0:v:0', '-an', '-sn', '-vf', 'fps=%g,scale=%d:-2' % (1 / STEP, WIDTH),
            '-frames:v', str(n), '-q:v', '3', out_pat]


BS = ('mouthSmileLeft', 'mouthSmileRight', 'jawOpen', 'browInnerUp', 'browDownLeft', 'browDownRight', 'eyeSquintLeft', 'eyeSquintRight', 'eyeWideLeft', 'eyeWideRight', 'mouthFunnel', 'cheekPuff')
POSE = (0, 11, 12, 13, 14, 15, 16)           # 鼻、左右肩、左右肘、左右腕


_QLOCK = threading.Lock()


class _quiet:
    """暫時把 fd 2（stderr）導到 devnull：C++ 端的 log 不經過 Python 的 sys.stderr。vis1：兩台機平行時 fd 2 是整個行程共用 → 一次只准一條執行緒導。"""
    def __enter__(self):
        _QLOCK.acquire()
        try:
            sys.stderr.flush(); self.fd = os.dup(2); nul = os.open(os.devnull, os.O_WRONLY); os.dup2(nul, 2); os.close(nul)
        except Exception: self.fd = None
    def __exit__(self, *a):
        try:
            if self.fd is not None: os.dup2(self.fd, 2); os.close(self.fd)
        finally: _QLOCK.release()


def _frames(proc, tmp, lo, hi, src=''):
    """邊解邊吃（vis1）：ffmpeg 一邊寫 f%06d.jpg，這裡一邊交出第 lo～hi-1 張寫完的檔（下一張出現或 ffmpeg 結束＝這張寫完）。回 (序號, 路徑)。
    ffmpeg 太久沒有寫出新的圖（素材在斷線的網路磁碟、只存在雲端）＝停掉、丟 MediaStall（-77 g1；以前一直等）。"""
    i = lo; clk = common.StallClock(); seen = None
    while i < hi:
        p, q = os.path.join(tmp, 'f%06d.jpg' % (i + 1)), os.path.join(tmp, 'f%06d.jpg' % (i + 2))
        if os.path.exists(q) or (proc.poll() is not None and os.path.exists(p)):
            yield i, p; i += 1; clk.reset()
        elif proc.poll() is not None: return
        else:
            m = os.stat(tmp).st_mtime_ns                              # 前後分段平行時，後段在等前段的圖：資料夾有動靜就不算卡住
            if m != seen: seen = m; clk.reset()
            elif clk.over(): proc.kill(); raise common.stall_mark(src or tmp)
            time.sleep(0.01)


def _engines(fd, mp_face, vision, BaseOptions, np, mp):
    with _quiet():                                                   # MediaPipe／LiteRT 載模型時往 stderr 灌幾十行 INFO／WARNING
        yn = fd.yunet_engine(sface=False)                            # pubfix1：只用臉框，不載也不下載 SFace
        lm = mp_face.load_engine('landmark', 1)
        with open(mp_face.model_path('pose_landmarker'), 'rb') as fh: pbuf = fh.read()
        pose = vision.PoseLandmarker.create_from_options(vision.PoseLandmarkerOptions(base_options=BaseOptions(model_asset_buffer=pbuf), running_mode=vision.RunningMode.IMAGE, num_poses=1))
        _warm = np.zeros((64, 64, 3), np.uint8); lm['det'].detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=_warm)); pose.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=_warm))
    return yn, lm, pose


def analyze_cam(video, t0, t1, src_of, tools, progress=None, workers=1):
    """特寫機在時間軸 [t0, t1) 每 STEP 秒一點 → ([{t, f(有臉), sm, jaw, bs{…}, yaw, pitch, mo, p[[x,y,v]…]}], 臉框引擎, 解碼路)。src_of(t)＝時間軸秒→該機位檔秒。
    vis1（2026-12-01）：臉框＝YuNet（兩平台同一套），每 DET_EVERY 點（2 秒）才找一次、中間沿用；沿用的框特徵點失敗、或手上沒框，就當場重找。
    解碼一次、邊解邊分析；workers＞1＝把時間切成前後幾段，各段一條執行緒、各自一套引擎（只差在每段第一點一定重找臉）。
    Mac 大原檔走 VideoToolbox＋scale_vt（_vt_route）。姿勢照舊每點整張跑。"""
    import cv2, numpy as np, mp_face, face_detect as fd
    from mediapipe.tasks.python import BaseOptions, vision
    mp = __import__('mediapipe')
    ff = tools.get('ffmpeg', 'ffmpeg')
    a = max(0.0, src_of(t0)); n = int(math.ceil((t1 - t0) / STEP))
    tmp = tempfile.mkdtemp(prefix='n1cam_'); pat = os.path.join(tmp, 'f%06d.jpg')
    proc = None
    try:
        yn0 = fd.yunet_engine(sface=False)
        vt = _vt_route(video, tools); route = 'vt' if vt else 'sw'
        proc = subprocess.Popen(_decode_cmd(ff, video, a, n, pat, vt), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        if vt:                                                       # 硬解起不來（格式不支援等）→ 退回軟解；第一張出來前就會知道
            clk = common.StallClock()
            while proc.poll() is None and not os.path.exists(os.path.join(tmp, 'f000001.jpg')) and not clk.over(): time.sleep(0.01)
            if proc.poll() not in (None, 0) and not glob.glob(os.path.join(tmp, 'f*.jpg')):
                log('  VideoToolbox 解不了（%s），改軟解' % proc.stderr.read().decode('utf-8', 'replace').strip()[-200:]); route = 'sw'; proc.stderr.close()
                proc = subprocess.Popen(_decode_cmd(ff, video, a, n, pat), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        boxes = None; eng_name = 'yunet'
        if not yn0:                                                  # 沒有 YuNet（缺模型／opencv 太舊）：等解完、整批 Vision／MediaPipe detect，每點都找
            proc.communicate(timeout=3600); paths = sorted(glob.glob(os.path.join(tmp, 'f*.jpg')))
            boxes, eng_name = _face_boxes(paths); n = len(paths); workers = 1
        if progress: progress('臉框 %s、解碼 %s' % (eng_name, route))
        n_det = [0]; done = [0]; bad = [0]

        def work(lo, hi):
            yn, lm, pose = _engines(fd, mp_face, vision, BaseOptions, np, mp)
            if not yn0: yn = None
            out = []; last = None
            for i, p in _frames(proc, tmp, lo, hi, video):
                img = fd._imread(cv2, np, p)                         # wininst：cv2.imread 在 Windows 讀不了非 ASCII 路徑（%TEMP% 在使用者資料夾底下，使用者名稱是中文就整台讀不到、全部被當成沒有臉）
                t = round(t0 + i * STEP, 3); d = {'t': t, 'f': 0}
                if i != lo:                                          # 用完就刪：暫存只留還沒分析的（每段第一張留著：前一段靠它確認自己最後一張寫完）
                    try: os.remove(p)
                    except OSError: pass
                if img is None: bad[0] += 1; out.append(d); continue
                rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB); h, w = rgb.shape[:2]

                def detect():
                    bs = _yunet_boxes(yn, img) if yn else (boxes[i] if i < len(boxes) else [])
                    return max(bs, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]), default=None)

                def landmarks(bx):
                    cx, cy = (bx[0] + bx[2]) / 2 * w, (bx[1] + bx[3]) / 2 * h; s = max((bx[2] - bx[0]) * w, (bx[3] - bx[1]) * h) * CROP
                    x0, y0 = int(max(0, cx - s / 2)), int(max(0, cy - s / 2)); x1, y1 = int(min(w, cx + s / 2)), int(min(h, cy + s / 2))
                    crop = np.ascontiguousarray(rgb[y0:y1, x0:x1])
                    return (lm['det'].detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=crop)), crop) if crop.size else (None, crop)

                fresh = (not yn) or last is None or i % DET_EVERY == 0
                bx = detect() if fresh else last
                n_det[0] += fresh and bool(yn)
                res, crop = landmarks(bx) if bx else (None, None)
                if bx and not fresh and not (res and res.face_landmarks):  # 沿用的框沒抓到特徵點（人動了／離座）→ 當場重找
                    bx = detect(); n_det[0] += 1
                    res, crop = landmarks(bx) if bx else (None, None)
                last = bx
                if bx:
                    if res and res.face_landmarks:
                        L = res.face_landmarks[0]; ch, cw = crop.shape[:2]
                        fh_ = math.hypot((L[10].x - L[152].x) * cw, (L[10].y - L[152].y) * ch); gap = math.hypot((L[13].x - L[14].x) * cw, (L[13].y - L[14].y) * ch)
                        d['f'] = 1; d['mo'] = round(gap / fh_, 4) if fh_ > 0 else 0.0
                        if res.face_blendshapes:
                            b = {c.category_name: c.score for c in res.face_blendshapes[0]}
                            d['bs'] = [round(float(b.get(k, 0.0)), 3) for k in BS]
                        if res.facial_transformation_matrixes:
                            d['yaw'], d['pitch'], _r = mp_face._euler(np, res.facial_transformation_matrixes[0])
                    else:
                        d['f'] = 2                                # 有臉框、landmarker 沒抓到（多半側臉）：只有臉框
                    d['box'] = [round(x, 3) for x in bx]
                pr = pose.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb)))
                if pr.pose_landmarks:
                    P = pr.pose_landmarks[0]
                    d['p'] = [[round(P[k].x, 3), round(P[k].y, 3), round(float(getattr(P[k], 'visibility', 1.0) or 0), 2)] for k in POSE]
                out.append(d); done[0] += 1
                if progress and done[0] % 200 == 0: progress('分析 %d/%d' % (done[0], n))
            return out

        k = max(1, min(workers, n // 200 or 1)); cut = [n * j // k for j in range(k + 1)]
        if k == 1: pts = work(0, n)
        else:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(k) as ex: parts = list(ex.map(lambda j: work(cut[j], cut[j + 1]), range(k)))
            pts = [d for part in parts for d in part]
        if proc.poll() is None: proc.wait(timeout=60)
        if pts and bad[0] >= len(pts): raise RuntimeError('畫面一格都讀不出來（%d 格；暫存資料夾 %s）' % (bad[0], tmp))   # wininst：整台讀不到＝不是「沒有臉」，不能當成分析結果存起來
        if progress and bad[0]: progress('⚠ %d／%d 格畫面讀不出來，當成沒有臉' % (bad[0], len(pts)))
        if progress and yn0: progress('臉框實際找 %d 次／%d 點' % (n_det[0], len(pts)))
        return pts, eng_name, route
    finally:
        if proc:
            if proc.poll() is None: proc.kill(); proc.wait(timeout=30)
            proc.stderr.close()
        shutil.rmtree(tmp, ignore_errors=True)


def _cached_pts(cp, ck):
    try: return common.load_json(cp).get('key') == ck
    except Exception: return False


def _seen_any(pts):
    """這份畫面分析有沒有看到任何東西（臉或姿勢）。一點都沒有＝畫面根本沒讀到（-76 以前中文使用者名稱的 Windows）＝快取不能沿用。"""
    return any(p.get('f') or p.get('p') for p in pts or [])


def cam_spans(spec, src, off, ppm, total_s, start, tools):
    """一台特寫機在時間軸 [0, total_s) 要分析哪幾段：[(起, 止, 檔, 時間軸秒→檔秒)]，起點落在 STEP 格上。
    -77 g1：①同一台的續錄檔也算（以前只有第一支，重開之後的段落沒有畫面訊號）②這台比時間軸晚開錄＝從它開錄那一刻起
    （以前從 0 起貼，整台的動作時間提早了它晚開的秒數）。位置沒把握的續錄檔不用。"""
    pc = spec.get('podcast') or {}; more = common.cam_more(pc).get(src); md = common.media_dir(spec); up = lambda t: math.ceil(t / STEP - 1e-6) * STEP
    to = lambda o, p: lambda t: t + start + common.off_at(o, p, t + start)
    if not more: cv = [(-off - start, total_s, src)]
    else:
        bad = common.unsure_cams(pc); fp = tools.get('ffprobe')
        dur = lambda f: common.media_dur(f if os.path.isabs(f) else os.path.join(md, f), fp) if f == src or common._cam_path(f) not in bad else None
        cv = [(a - start, b - start, f) for a, b, f, _ in common.cam_cover(pc, src, off, dur)] or [(-off - start, total_s, src)]
    out = []
    for a, b, f in cv:
        a, b = max(0.0, up(a)), min(total_s, b)
        if b - a > STEP: out.append((round(a, 3), b, f, to(off, ppm) if f == src else to(*common.cam_sync(pc, f))))
    return out


def load_motion(proj, spec, tools, cams, total_s, start, use_cache=True, paths=None):
    """cams＝[(key, 顯示名, 檔名, offset, ppm)]（只有特寫機）→ {key: 每點特徵}；缺套件／模型回 {}（呼叫端照樣跑，只是沒畫面訊號）。
    paths＝dict 時另外記下 {key: 快取檔}（speaker_switch 薄殼交給 atro-alg 讀；回傳值不變）。
    vis1：要重算的機位平行跑、每台再切前後段（各自一套引擎；兩條 1.7 倍、四條 2.6 倍實測），全部上限 min(4, 核心數÷2) 條。"""
    try:
        import cv2, numpy, mediapipe, mp_face  # noqa
        r = mp_face.ensure_models(('face_landmarker', 'pose_landmarker'))
        if r['errors']: log('⚠ MediaPipe 模型缺：%s → 這次只用逐字稿＋聲音找斷口、不做第二輪' % '；'.join(r['errors'].values())); return {}
    except Exception as e:
        log('⚠ 沒有 MediaPipe／OpenCV（%s）→ 這次只用逐字稿＋聲音找斷口、不做第二輪' % e); return {}
    out, todo = {}, []
    for key, name, src, off, ppm in cams:
        sp = src if os.path.isabs(src) else os.path.join(common.media_dir(spec), src)
        vid = _proxy_for(proj, src, sp)
        if not vid: log('⚠ %s 找不到影片（%s），略過畫面分析' % (name, src)); continue
        spans = []
        for a, b, f, so in cam_spans(spec, src, off, ppm, total_s, start, tools):
            v = vid if f == src else _proxy_for(proj, f, f if os.path.isabs(f) else os.path.join(common.media_dir(spec), f), False)
            if v: spans.append((a, b, v, so))
        if not spans: continue                                       # 這台在這段時間軸上沒有畫面
        whole = len(spans) == 1 and spans[0][:3] == (0.0, total_s, vid); src_of = spans[0][3]
        # 快取鍵：VER 2＝YuNet＋每 DET_EVERY 點找臉；解碼路（軟解／GPU 縮圖）由影片本身決定，同一支檔永遠同一路，不必進鍵
        ck = hashlib.sha1(json.dumps([VER, STEP, WIDTH, CROP, DET_EVERY, _fingerprint(vid), round(src_of(0.0), 4), round(total_s, 2), mediapipe.__version__] + ([] if whole else [[a, round(b, 2), _fingerprint(v), round(so(a), 4)] for a, b, v, so in spans])).encode()).hexdigest()[:12]
        cp = os.path.join(proj, 'speaker_switch', 'motion_%s.json' % hashlib.sha1(os.path.basename(src).encode('utf-8')).hexdigest()[:8])
        if use_cache and os.path.exists(cp):
            try:
                c = common.load_json(cp)
                if c.get('key') == ck and _seen_any(c['pts']):          # wininst：整份沒有任何臉與姿勢＝舊版讀不到畫面時存下的空結果（中文使用者名稱），重算
                    out[key] = c['pts']
                    if paths is not None: paths[key] = cp
                    continue
            except Exception: pass
        todo.append((key, name, spans, ck, cp))

    def one(job):
        key, name, spans, ck, cp = job; got = {}; full = True; en = route = ''; t_ = time.time()
        for a, b, vid, src_of in spans:
            log('畫面分析 %s（%s，每 %.1f 秒一點）…' % (name, os.path.basename(vid), STEP))
            try: ps, en, route = analyze_cam(vid, a, b, src_of, tools, progress=lambda s, nm=name: log('  %s %s' % (nm, s)), workers=per)
            except RuntimeError as e:                                # wininst：這台的畫面讀不出來 → 講清楚、這台（這一段）不做畫面分析（不存空結果、不讓整步失敗）
                log('⚠ %s 的畫面分析做不了（%s）：%s → 這段只用逐字稿＋聲音' % (name, os.path.basename(vid), e)); full = False; continue
            got.update((p['t'], p) for p in ps)
        if not got: return key, None
        pts = []                                                     # 每 STEP 秒一點、不跳號：還沒開錄、停錄空檔＝沒有臉
        for i in range(int(round(max(got) / STEP)) + 1): t = round(i * STEP, 3); pts.append(got.get(t) or {'t': t, 'f': 0})
        if not full: return key, pts                                 # 有一段沒做成：這次先用，不存快取，下次再試
        vid = spans[0][2]; os.makedirs(os.path.dirname(cp), exist_ok=True)
        common.save_json(cp, {'key': ck, 'video': os.path.basename(vid), 'engine': en, 'decode': route, 'step': STEP, 'det_every': DET_EVERY, 'pts': pts}, ensure_ascii=False)
        log('  %s：%d 點、有臉 %d、%.0f 秒（臉框 %s、解碼 %s）' % (name, len(pts), sum(1 for p in pts if p.get('f')), time.time() - t_, en, route))
        return key, pts

    nt = max(1, min(4, (os.cpu_count() or 2) // 2))                  # 全部執行緒上限（4 條 2.6 倍實測；再多記憶體與核心不划算）
    nw = max(1, min(len(todo), nt)); per = max(1, nt // nw)           # 機位平行；名額有剩就每台再切前後段
    if nw > 1:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(nw) as ex:
            for key, pts in ex.map(one, todo):
                if pts is not None: out[key] = pts
    else:
        for j in todo:
            key, pts = one(j)
            if pts is not None: out[key] = pts
    if paths is not None:
        for key, name, spans, ck, cp in todo:
            if key in out and _cached_pts(cp, ck): paths[key] = cp
    return out


def main():
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    a = sys.argv[1:]
    def opt(n, dv=None): return a[a.index(n) + 1] if n in a else dv
    t0 = time.time(); mode = opt('--mode', 'landmark')
    if mode not in ('landmark', 'detect'): emit(ok=False, error='--mode 只能 landmark／detect'); return 2
    try:
        r = ensure_models(('face_detector',) if mode == 'detect' else ('face_landmarker',), progress=lambda n, s: sys.stderr.write('%s：%s\n' % (n, s)))
        if '--ensure-models' in a:
            r = ensure_models(tuple(MODELS), progress=lambda n, s: sys.stderr.write('%s：%s\n' % (n, s)))
            emit(ok=not r['errors'], models={k: v for k, v in r.items() if k != 'errors'}, errors=r['errors']); return 0 if not r['errors'] else 1
        if r['errors']: emit(ok=False, error='；'.join(r['errors'].values())); return 1
        v = opt('--video')
        if not v or not os.path.exists(v): emit(ok=False, error='--video 找不到：%s' % v); return 2
        tools = common.load_tools()
        times = [float(x) for x in opt('--times').split(',') if x] if opt('--times') else None
        if times is None:
            start = float(opt('--start', 0)); end = float(opt('--end') or duration(tools.get('ffprobe', 'ffprobe'), v) or start + 1)
            times = sample_times(start, end, float(opt('--step', 1.0)))
        cd = opt('--cache-dir') or os.path.join(os.environ.get('EDITDESK_CACHE') or common.ZONE, '_build', 'mp_face_cache')
        d = analyze_video(v, times, mode, int(opt('--width', 640)), int(opt('--max-faces', 4)), cd, '--force' in a, tools)
        if opt('--out'): common.save_json(opt('--out'), d, ensure_ascii=False)
        emit(ok=True, video=v, **d); return 0
    except Exception as e:
        emit(ok=False, error=str(e), elapsed_s=round(time.time() - t0, 2)); return 1


if __name__ == '__main__':
    sys.exit(main())
