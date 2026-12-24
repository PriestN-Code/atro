"""Reels 人臉偵測（人臉置中用）。
python -I core/face_detect.py --project <專案> [--media <id>[,<id>…]] [--force]
最後一行 JSON：{ok, faces:{media_id:[{t, box:[x1,y1,x2,y2], score}]}, engine:'mediapipe'|'yunet'|'vision'|'opencv'|'none', elapsed_s, stats}
  box 是 0～1、旋轉校正後（顯示方向）的座標；t 是素材時間（秒，照片＝0）。
進度：stdout 中途印 {"stage":"faces","progress":0～1,"i":…,"n":…,"name":…}（外殼可轉成 reel:progress）。
做法：每支影片依旋轉校正（ffmpeg 預設 autorotate）抽樣成 640 寬 JPEG（每 0.5 秒、最多 40 張，長片拉大間隔、只解關鍵幀）到暫存。
  G8（2026-11-27）起 Mac／Windows 同一套：OpenCV FaceDetectorYN（YuNet；模型 <EDITDESK_MODELS｜runtime/models>/face_detection_yunet.onnx）找臉框，
  再用 MediaPipe FaceLandmarker 在每張臉的 2.4 倍裁圖上算 5 特徵點（右眼、左眼、鼻、右嘴角、左嘴角，畫面左的在前；engine 'mediapipe'），SFace 算人物特徵。
  為什麼臉框不用 MediaPipe：D1／G8 實測 BlazeFace／landmarker 單獨偵測全景機位小臉（32～43px）12 張只中 1 張，YuNet 與 Vision 都找得到；MediaPipe 只負責特徵點。
  沒裝 mediapipe 或缺模型下載不到＝特徵點沿用 YuNet 的（engine 'yunet'）；EDITDESK_FACE_ENGINE=legacy 不用 MediaPipe（對照）。
  沒 cv2／YuNet 模型時：Mac 退回 core/face_vision.swift（Apple Vision，只有臉框、沒有特徵點與人物；第一次 swiftc 編到 <工作區>/runtime/bin/face_vision，編不了就 swift 直譯；照片直接給 Vision）；
  只有舊版 opencv 又沒有 YuNet 模型才退回 Haar（engine 'opencv'）。
  都沒有 engine 'none'、ok true、faces 空、note 寫原因與解法（monitor.js 以 toast 顯示）——流程不會壞，只是「人臉置中」沒作用。
人物分析層（engine 'mediapipe'／'yunet' 且有 face_recognition_sface.onnx；兩平台一樣）：每張臉再算 SFace 128 維特徵 → 每支素材內先分小群 → 跨素材合併成「人物」。
  faces.json 另有 people：[{id:'p1', n, media:{<素材id>:[取樣時間…]}, thumb:'reel/faces/p1.jpg'}]；每個取樣點的臉多 lm（5 特徵點：右眼、左眼、鼻、右嘴角、左嘴角，0～1）與 pid（人物 id）。
  給美顏「指定人物」與瘦臉用；沒有 SFace 模型只少 pid，臉框照舊。只有退回 Vision 時不做人物分析。
快取：<專案>/reel/faces.json，以檔案大小＋修改時間＋引擎為鍵，沒變就不重做（--force 重做）。人物分群每次都用快取重算（毫秒級）。
0.5.87：專案快取沒有時先讀素材旁邊的 .xmp（faces 項：取樣數、臉框時間軸、特徵點、素材內小群的成員；版本＝VER＋引擎鍵）——搬檔／新專案不重偵測。
  臉部特徵向量（SFace 128 維）與代表臉縮圖不進 .xmp：存 App 本機 xmp_sidecar.face_dir()，以檔案指紋為鍵；本機沒有向量（換電腦）＝要人物分析的引擎就重做那支。"""
import json, math, os, platform, re, shutil, subprocess, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common
import reel_data
import xmp_sidecar as xs

VER = 2
VER_MP = 1            # G8：MediaPipe 引擎鍵版本（臉框校準／特徵點定義改了就升；mp_face.ENGINE_VER 也會讓 mp_face 自己的快取重算）
STEP_S = 0.5            # 取樣間隔（秒）
MAX_N = 40              # 每支最多幾張
WIDTH = 640
MIN_SCORE = 0.3
SAME_SIM = 0.363          # SFace 餘弦相似度 ≥ 此值視為同一人（OpenCV Zoo 建議值）
EMB_MIN_SCORE = 0.7       # 算特徵的臉：偵測分數至少這麼高
EMB_MIN_W = 36            # …且在 640 寬取樣圖上至少這麼寬（px）
THUMB = 160               # 代表縮圖邊長
HERE = os.path.dirname(os.path.abspath(__file__))
SWIFT_SRC = os.path.join(HERE, 'face_vision.swift')
BIN = os.path.join(common.ZONE, 'runtime', 'bin', 'face_vision')


def emit(**k):
    print(json.dumps(k, ensure_ascii=False), flush=True)


# ---------- 引擎 ----------
def vision_cmd():
    """回傳呼叫 face_vision 的指令前綴；Mac 以外或都不行回 None。"""
    if sys.platform != 'darwin': return None
    try:
        if os.path.exists(BIN) and os.path.getmtime(BIN) >= os.path.getmtime(SWIFT_SRC): return [BIN]
    except OSError: pass
    try: has_clt = subprocess.run(['xcode-select', '-p'], capture_output=True, timeout=10).returncode == 0   # 沒裝命令列工具時 /usr/bin/swiftc 只是會跳安裝視窗的殼
    except Exception: has_clt = False
    sc = (shutil.which('swiftc') or ('/usr/bin/swiftc' if os.path.exists('/usr/bin/swiftc') else None)) if has_clt else None
    if sc:
        try:
            os.makedirs(os.path.dirname(BIN), exist_ok=True)
            tmp = BIN + '.part'
            r = subprocess.run([sc, '-O', '-target', '%s-apple-macos12.0' % platform.machine(), SWIFT_SRC, '-o', tmp], capture_output=True, timeout=180)   # 最低 macOS 12（預設會跟編譯機的系統版本）
            if r.returncode == 0 and os.path.exists(tmp): os.replace(tmp, BIN); return [BIN]
            sys.stderr.write('swiftc 失敗：%s\n' % r.stderr.decode('utf-8', 'replace')[-400:])
        except Exception as e: sys.stderr.write('swiftc 失敗：%s\n' % e)
    if os.path.exists(BIN): return [BIN]                     # 原始碼比較新但編不了：先用舊的
    sw = (shutil.which('swift') or ('/usr/bin/swift' if os.path.exists('/usr/bin/swift') else None)) if has_clt else None
    return [sw, SWIFT_SRC] if sw else None


def run_vision(cmd, paths):
    if not paths: return {}
    r = subprocess.run(cmd + ['-'], input='\n'.join(paths).encode('utf-8'), capture_output=True, timeout=600)
    line = (r.stdout.decode('utf-8', 'replace').strip().splitlines() or [''])[-1]
    d = json.loads(line)
    return {x['path']: x for x in d.get('images', [])}


def models_dir():
    for d in (os.environ.get('EDITDESK_MODELS'), os.path.join(common.ZONE, 'runtime', 'models')):   # 安裝版：main.js 設 EDITDESK_MODELS＝Resources/models；開發／分區＝repo 的 runtime/models
        if d and os.path.isdir(d): return d
    return ''


def _imread(cv2, np, p):
    try: return cv2.imdecode(np.fromfile(p, dtype=np.uint8), cv2.IMREAD_COLOR)   # 不用 cv2.imread：Windows 上非 ASCII 路徑會讀不到
    except Exception: return None


SFACE_ID = 'opencv-sface'   # core/models.json 的清單 id（pubfix1：公開版不內附，第一次做人物分析才下載到 <App 資料夾>/models/face/）


def sface_path(d, download=True):
    """SFace 模型檔路徑：內附（runtime/models 或安裝版 Resources/models）→ App 資料夾下載版 → download＝True 時第一次用到才下載（core/model_dl.py：續傳、SHA-256 校驗）。
    回 (路徑｜'', 白話說明｜'')；拿不到＝只找臉框、不分人物（說明會放進輸出的 note，不靜默）。"""
    p = os.path.join(d, 'face_recognition_sface.onnx') if d else ''
    if p and os.path.exists(p): return p, ''
    try:
        import model_dl
        mf = model_dl.load_manifest(); f = mf[SFACE_ID]['files'][0]
        q, _src = model_dl.locate(SFACE_ID, f, mf, verify_legacy=False)
        if q: return q, ''
        if not download: return '', ''
        sys.stderr.write('第一次做人物分析：下載人臉特徵模型 SFace（約 %d MB）…\n' % round(f['size'] / 1048576))
        r = model_dl.ensure(SFACE_ID, mf)
        q = r['ok'] and model_dl.locate(SFACE_ID, f, mf, verify_legacy=False)[0]
        if q: return q, ''
        e = (r.get('errors') or [{}])[0]
        why = {'sha_mismatch': '下載的檔案校驗不符（檔案不完整或來源已更新）', 'disk_full': '磁碟空間不足', 'http': '連不到下載站', 'no_curl': '找不到 curl'}.get(e.get('code'), e.get('detail') or e.get('code') or '原因不明')
    except Exception as ex:
        why = str(ex)
    note = '人臉特徵模型（SFace）沒有下載成功：%s。這次只找臉框、不分人物；可到〔環境檢查〕→「模型」重新下載，再重做人臉分析。' % why
    sys.stderr.write(note + '\n')
    return '', note


def yunet_engine(sface=True):
    """FaceDetectorYN（＋有 SFace 模型就一起；sface＝False 不找也不下載 SFace）。回 dict 或 None（沒 cv2／沒模型／opencv 太舊都是 None，不報錯）。"""
    try:
        import cv2, numpy as np
        d = models_dir(); mp = os.path.join(d, 'face_detection_yunet.onnx') if d else ''
        if not mp or not os.path.exists(mp) or not hasattr(cv2, 'FaceDetectorYN'): return None
        # opencv 在 Windows 讀不了含中文的路徑（分區資料夾「Claude工作區」、使用者名稱都可能有）：YuNet 改用記憶體載入；SFace 沒有記憶體版 → 暫時切到模型資料夾用相對檔名建立
        det = cv2.FaceDetectorYN.create('onnx', np.fromfile(mp, dtype=np.uint8), np.empty(0, np.uint8), (320, 320), 0.5, 0.3, 200)
        rec = None; sp, note = sface_path(d) if sface and hasattr(cv2, 'FaceRecognizerSF') else ('', '')
        if sp:
            cwd = os.getcwd()
            try: os.chdir(os.path.dirname(sp)); rec = cv2.FaceRecognizerSF.create(os.path.basename(sp), '')
            except Exception as e: sys.stderr.write('SFace 載入失敗：%s\n' % e); note = '人臉特徵模型（SFace）載入失敗，這次只找臉框、不分人物：%s' % e
            finally: os.chdir(cwd)
        return {'cv2': cv2, 'np': np, 'det': det, 'rec': rec, 'note': note}
    except Exception as e:
        sys.stderr.write('YuNet 載入失敗：%s\n' % e)
        return None


def cv2_engine():
    """舊版 opencv（有 CascadeClassifier）的備援；opencv 5 沒有。"""
    try:
        import cv2  # noqa
        if not hasattr(cv2, 'CascadeClassifier'): return None
        casc = os.path.join(cv2.data.haarcascades, 'haarcascade_frontalface_default.xml')
        det = cv2.CascadeClassifier(casc)
        if det.empty(): return None
        return cv2, det
    except Exception:
        return None


def run_cv2(eng, paths):
    cv2, det = eng; out = {}
    for p in paths:
        img = _imread(cv2, __import__('numpy'), p)
        if img is None: out[p] = {'faces': []}; continue
        hh, ww = img.shape[:2]
        g = cv2.equalizeHist(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))
        rs = det.detectMultiScale(g, scaleFactor=1.1, minNeighbors=5, minSize=(max(20, ww // 40), max(20, ww // 40)))
        out[p] = {'w': ww, 'h': hh, 'faces': [{'box': [round(x / ww, 4), round(y / hh, 4), round((x + w) / ww, 4), round((y + h) / hh, 4)], 'score': 0.8} for (x, y, w, h) in rs]}
    return out


def _unit(np, v):
    v = np.asarray(v, dtype=np.float32).reshape(-1); n = float(np.linalg.norm(v))
    return v / n if n > 0 else v


def run_yunet(eng, paths, crop_dir):
    """每張圖回 {w,h,faces:[{box,score,lm,emb?,_crop?}]}；emb＝單位化 128 維（只內部用、不進 faces.json）；_crop＝這張臉的縮圖暫存檔（給代表縮圖挑）。"""
    cv2, np, det, rec = eng['cv2'], eng['np'], eng['det'], eng['rec']; out = {}
    for p in paths:
        img = _imread(cv2, np, p)
        if img is None: out[p] = {'faces': []}; continue
        hh, ww = img.shape[:2]
        det.setInputSize((ww, hh))
        _, rows = det.detect(img)
        fl = []
        for k, r in enumerate([] if rows is None else rows):
            x, y, w, h = [float(v) for v in r[:4]]
            f = {'box': [round(max(0.0, x / ww), 4), round(max(0.0, y / hh), 4), round(min(1.0, (x + w) / ww), 4), round(min(1.0, (y + h) / hh), 4)],
                 'score': round(float(r[14]), 3), 'lm': [round(float(r[4 + i]) / (ww if i % 2 == 0 else hh), 4) for i in range(10)]}
            if eng.get('mp') and f['score'] >= MIN_SCORE:                                  # G8：特徵點換成 MediaPipe 的（失敗就留 YuNet 的）；SFace 對齊仍用 YuNet 那列，人物分群結果不變
                try:
                    ml = mp_lm(eng, img, f['box'])
                    if ml: f['lm'] = ml
                except Exception as e: sys.stderr.write('MediaPipe 特徵點失敗 %s：%s\n' % (os.path.basename(p), e))
            if rec is not None and f['score'] >= EMB_MIN_SCORE and w >= EMB_MIN_W:
                try: f['emb'] = _unit(np, rec.feature(rec.alignCrop(img, r)))
                except Exception as e: sys.stderr.write('SFace 特徵失敗 %s：%s\n' % (os.path.basename(p), e))
            if 'emb' in f:
                cx, cy, s = x + w / 2, y + h / 2, max(w, h) * 1.4
                x0, y0 = int(max(0, cx - s / 2)), int(max(0, cy - s / 2)); x1, y1 = int(min(ww, cx + s / 2)), int(min(hh, cy + s / 2))
                if x1 - x0 > 4 and y1 - y0 > 4:
                    cr = cv2.resize(img[y0:y1, x0:x1], (THUMB, THUMB), interpolation=cv2.INTER_AREA)
                    ok, buf = cv2.imencode('.jpg', cr, [cv2.IMWRITE_JPEG_QUALITY, 85])
                    if ok:
                        cp = os.path.join(crop_dir, '%s_%d.jpg' % (os.path.splitext(os.path.basename(p))[0], k))
                        with open(cp, 'wb') as fh: fh.write(buf.tobytes())
                        f['_crop'] = cp
            fl.append(f)
        out[p] = {'w': ww, 'h': hh, 'faces': fl}
    return out


def mp_lm_engine():
    """G8：MediaPipe FaceLandmarker（478 點）——兩平台共用的特徵點引擎。沒裝 mediapipe／缺模型又下載不到＝None（特徵點照 YuNet 的，不報錯）。
    臉框仍由 YuNet 找（D1／G8 實測：BlazeFace／landmarker 單獨偵測全景機位小臉 12 張只中 1 張，Vision 與 YuNet 都找得到）；MediaPipe 只在每張臉的裁圖上算特徵點。
    EDITDESK_FACE_ENGINE=legacy＝不用 MediaPipe（對照用）。"""
    if os.environ.get('EDITDESK_FACE_ENGINE') == 'legacy': return None
    try:
        import mp_face
        r = mp_face.ensure_models(('face_landmarker',))
        if r.get('errors') or not r.get('face_landmarker'):
            sys.stderr.write('MediaPipe 模型不可用：%s\n' % r.get('errors')); return None
        return {'mp_face': mp_face, 'eng': mp_face.load_engine('landmark', 3), 'key': 'mp%d' % VER_MP}
    except Exception as e:
        sys.stderr.write('MediaPipe 載入失敗：%s\n' % e); return None


MP_CROP = 2.4            # 以 YuNet 臉框（長邊）為準放大幾倍裁圖給 landmarker（D1：2.4 倍命中 93～98%）
MP_SIZE = 256            # 裁圖縮放到這個邊長再丟（小臉要放大，FaceLandmarker 內部偵測看不到 <~40px 的臉）


def mp_lm(eng, img, box):
    """img＝BGR；box＝0～1 的 YuNet 臉框。回 10 個 0～1 的值（畫面左眼、右眼、鼻、左嘴角、右嘴角；整張圖座標）或 None（landmarker 沒找到臉）。"""
    cv2, np, mpf = eng['cv2'], eng['np'], eng['mp']['mp_face']; hh, ww = img.shape[:2]
    cx, cy = (box[0] + box[2]) / 2 * ww, (box[1] + box[3]) / 2 * hh; s = max((box[2] - box[0]) * ww, (box[3] - box[1]) * hh) * MP_CROP
    x0, y0 = int(round(cx - s / 2)), int(round(cy - s / 2)); s = int(round(s))
    if s < 8: return None
    pad = cv2.copyMakeBorder(img, max(0, -y0), max(0, y0 + s - hh), max(0, -x0), max(0, x0 + s - ww), cv2.BORDER_CONSTANT, value=(0, 0, 0))   # 臉靠邊時補黑，座標才對得回去
    px, py = x0 + max(0, -x0), y0 + max(0, -y0)
    cr = cv2.resize(pad[py:py + s, px:px + s], (MP_SIZE, MP_SIZE), interpolation=cv2.INTER_CUBIC if s < MP_SIZE else cv2.INTER_AREA)
    fs = mpf._analyze_one(eng['mp']['eng'], cv2.cvtColor(cr, cv2.COLOR_BGR2RGB))
    if not fs: return None
    f = min(fs, key=lambda f: math.hypot((f['box'][0] + f['box'][2]) / 2 - 0.5, (f['box'][1] + f['box'][3]) / 2 - 0.5))
    if math.hypot((f['box'][0] + f['box'][2]) / 2 - 0.5, (f['box'][1] + f['box'][3]) / 2 - 0.5) > 0.25: return None    # 找到的是旁邊的人
    return [round(max(0.0, min(1.0, (v * s + (x0 if i % 2 == 0 else y0)) / (ww if i % 2 == 0 else hh))), 4) for i, v in enumerate(f['lm'])]


def _q(f):
    b = f['box']; return (b[2] - b[0]) * (b[3] - b[1]) * f.get('score', 1)


def cluster_local(np, obs):
    """一支素材內的臉（有 emb 的）→ 小群。obs＝[(臉序, face)]；回 [{emb（平均後單位化）, n, q, members:[臉序…], best_crop}]。"""
    cl = []
    for i, f in sorted(obs, key=lambda x: -_q(x[1])):
        e = f['emb']; best, bs = None, SAME_SIM
        for c in cl:
            sc = float(np.dot(_unit(np, c['sum']), e))
            if sc >= bs: best, bs = c, sc
        if best is None: best = {'sum': np.zeros_like(e), 'n': 0, 'members': [], 'q': 0.0, 'best_crop': None}; cl.append(best)
        best['sum'] = best['sum'] + e; best['n'] += 1; best['members'].append(i)
        if _q(f) > best['q'] and f.get('_crop'): best['q'] = _q(f); best['best_crop'] = f['_crop']
    return [{'emb': _unit(np, c['sum']), 'n': c['n'], 'q': round(c['q'], 5), 'members': sorted(c['members']), 'best_crop': c['best_crop']} for c in cl]


WEAK_SIM = 0.25          # 弱小群（模糊／低頭／大角度）只能併進既有人物，相似度至少這麼高；不夠就不列成人物（IG-20261209-01）
WEAK_SCORE = 0.85        # 小群裡偵測分數的中位數低於此＝弱（0.8 時示範短片低頭模糊群剛好 0.803 過關；0.85 兩組素材的分數落點離邊界都 ≥0.03）
POSE_YAW = 0.5           # 轉頭容許（鼻子偏離眼距中點／眼距）；0.35 會把 3/4 側臉對談（yaw 0.35～0.45）全判弱
POSE_MIN_EYE = 0.02      # 眼距（相對畫面寬）小於此不判姿勢
ORPHAN_N = 2             # 取樣數 ≤ 此且只出現在 1 支素材的人物＝雜物誤判（例：凳子），不列


def _pose_ok(lm):
    """5 點特徵點（左眼、右眼、鼻、左嘴角、右嘴角）粗判是否近正面；缺資料當正面（不誤殺）。低頭／仰頭看鼻子在眼嘴之間的位置，轉頭看鼻子偏離眼距中點。"""
    try:
        ex, ey = (lm[0] + lm[2]) / 2, (lm[1] + lm[3]) / 2; my = (lm[7] + lm[9]) / 2; d = abs(lm[2] - lm[0])
        if d < POSE_MIN_EYE or my - ey < 1e-4: return True                     # 眼距 < 畫面寬 2%（廣角小臉）：特徵點亂跳不可信，不因姿勢判弱
        r = (lm[5] - ey) / (my - ey); yaw = abs(lm[4] - ex) / d
        return 0.3 <= r <= 0.9 and yaw <= POSE_YAW
    except Exception: return True


def _weak_lc(cache, mid, lc):
    fs = cache[mid].get('faces') or []; mem = [fs[i] for i in lc.get('members') or [] if i < len(fs)]
    if not mem or cache[mid].get('still'): return False
    sc = sorted(f.get('score', 1) for f in mem)[len(mem) // 2]
    if sc < WEAK_SCORE: return True
    return sum(1 for f in mem if _pose_ok(f.get('lm') or [])) * 2 < len(mem)


def build_people(np, proj, cache, order):
    """所有素材的小群 → 跨素材合併成人物。回 (people, {(素材id, 小群序): pid})。
    單支素材裡只出現 1 個取樣的小群當雜訊丟掉（照片只有一張，例外）。代表縮圖＝品質（臉面積×分數）最高的那張，存 reel/faces/<pid>.jpg。"""
    items = []
    for mid in order:
        c = cache.get(mid) or {}
        for k, lc in enumerate(c.get('lcs') or []):
            if lc.get('n', 0) >= 2 or c.get('still'): items.append((mid, k, lc))
    people = []
    weak = {(mid, k): _weak_lc(cache, mid, lc) for mid, k, lc in items}
    has_strong = not all(weak.values())                                          # 全是弱群（多人側臉／小臉素材）：弱群照樣開人物，絕不讓有臉的素材變 0 人
    items.sort(key=lambda x: (weak[(x[0], x[1])], -x[2]['n']))                   # 強的先建人物，弱的最後只能併進去
    for mid, k, lc in items:
        e = _unit(np, lc['emb']); w = weak[(mid, k)] and has_strong; best, bs = None, (WEAK_SIM if w else SAME_SIM)
        for pe in people:
            sc = float(np.dot(_unit(np, pe['sum']), e))
            if sc >= bs: best, bs = pe, sc
        if best is None and w: continue                                        # 弱小群不開新人物
        if best is None: best = {'sum': np.zeros_like(e), 'n': 0, 'lcs': [], 'q': -1.0, 'crop': None}; people.append(best)
        best['sum'] = best['sum'] + e * lc['n']; best['n'] += lc['n']; best['lcs'].append((mid, k))
        cp = os.path.join(proj, lc['crop']) if lc.get('crop') else ''
        if cp and lc.get('q', 0) > best['q'] and os.path.exists(cp): best['q'] = lc['q']; best['crop'] = cp
    all_people = list(people)
    people = [pe for pe in people if not (pe['n'] <= ORPHAN_N and len({m for m, _ in pe['lcs']}) == 1 and not cache[pe['lcs'][0][0]].get('still'))]   # 極小群（照片除外）不列
    if all_people and not people: people = [max(all_people, key=lambda pe: pe['n'])]   # 雜物過濾不可把人物濾光：留最大的一個
    people.sort(key=lambda pe: -pe['n'])
    pid_of, out = {}, []
    fd = common.rpath(proj, 'faces'); os.makedirs(fd, exist_ok=True)
    for old in os.listdir(fd):
        if re.match(r'^p\d+\.jpg$', old):
            try: os.remove(os.path.join(fd, old))
            except OSError: pass
    for n, pe in enumerate(people, 1):
        pid = 'p%d' % n; seen = {}
        for mid, k in pe['lcs']:
            pid_of[(mid, k)] = pid
            c = cache[mid]; seen.setdefault(mid, []).extend(c['faces'][i]['t'] for i in c['lcs'][k]['members'] if i < len(c['faces']))
        thumb = ''
        if pe['crop']:
            try: shutil.copyfile(pe['crop'], os.path.join(fd, pid + '.jpg')); thumb = os.path.relpath(os.path.join(fd, pid + '.jpg'), proj).replace('\\', '/')
            except OSError: pass
        out.append({'id': pid, 'n': pe['n'], 'media': {m: sorted(set(ts)) for m, ts in seen.items()}, 'thumb': thumb})
    return out, pid_of


# ---------- 素材旁邊的 .xmp（0.5.87） ----------
def xmp_save(proj, m, ent, fver, ekey):
    """faces 項寫進 .xmp（不含特徵向量、不含跨素材的人物 id）；向量＋代表臉縮圖存 App 本機（以指紋為鍵）。成功就在 ent 記 xmp＝key。"""
    try:
        lcs = ent.get('lcs')
        data = {'n': ent.get('n', 0), 'still': bool(ent.get('still', m.get('kind') != 'video')),
                'faces': [{k: v for k, v in f.items() if k != 'pid'} for f in ent.get('faces') or []]}
        if isinstance(lcs, list): data['lcs'] = [{'n': l.get('n'), 'q': l.get('q'), 'members': l.get('members')} for l in lcs]
        if not xs.put(m['abs'], proj, {'faces': (fver, data)}): return False
        if isinstance(lcs, list) and lcs:
            xs.face_store(xs.fp_cached(m['abs'], proj), ekey, lcs, [os.path.join(proj, l['crop']) if l.get('crop') else '' for l in lcs])
        ent['xmp'] = ent.get('key'); return True
    except Exception as e:
        sys.stderr.write('.xmp 寫入失敗 %s：%s\n' % (m.get('rel'), e)); return False


def xmp_restore(proj, m, key, fver, ekey, need_emb):
    """.xmp 有同版本 faces 項 → 還原成 faces.json 的一筆（要人物分析的引擎還要本機有向量，沒有就回 None＝重做）。"""
    try:
        x = xs.get(m['abs'], proj, 'faces', fver)
        if not isinstance(x, dict) or not isinstance(x.get('faces'), list): return None
        ent = {'key': key, 'rel': m['rel'], 'n': int(x.get('n') or 0), 'faces': x['faces'], 'at': time.strftime('%Y-%m-%d %H:%M:%S'), 'xmp': key, 'from': 'xmp'}
        if need_emb:
            lcs0 = x.get('lcs')
            if not isinstance(lcs0, list): return None
            fl = xs.face_load(xs.fp_cached(m['abs'], proj), ekey) if lcs0 else {'emb': [], 'crops': []}
            if fl is None or len(fl['emb']) != len(lcs0): return None
            cd = common.rpath(proj, 'faces', 'crops'); os.makedirs(cd, exist_ok=True)
            lcs = []
            for k, l in enumerate(lcs0):
                crop = ''
                src = fl['crops'][k] if k < len(fl['crops']) else ''
                if src and os.path.exists(src):
                    try: shutil.copyfile(src, os.path.join(cd, '%s_%d.jpg' % (m['id'], k))); crop = os.path.relpath(os.path.join(cd, '%s_%d.jpg' % (m['id'], k)), proj).replace('\\', '/')
                    except OSError: crop = ''
                lcs.append({'emb': fl['emb'][k], 'n': l.get('n'), 'q': l.get('q'), 'members': l.get('members') or [], 'crop': crop})
            ent['lcs'] = lcs; ent['still'] = bool(x.get('still'))
        return ent
    except Exception as e:
        sys.stderr.write('.xmp 讀取失敗 %s：%s\n' % (m.get('rel'), e)); return None


# ---------- 抽樣 ----------
def _grab_samples(FF, m, d, step, key):
    vf = 'fps=1/%.4f:round=near,scale=%d:-2' % (step, WIDTH)
    for f in os.listdir(d): os.remove(os.path.join(d, f))
    cmd = [FF, '-v', 'error', '-y', '-threads', '2'] + (['-skip_frame', 'nokey'] if key else []) + \
          ['-i', m['abs'], '-map', '0:v:0', '-an', '-sn', '-vf', vf, '-frames:v', str(MAX_N), '-q:v', '5', os.path.join(d, 'f%03d.jpg')]
    subprocess.run(cmd, capture_output=True, timeout=600)
    out, seen = [], set()
    for i, f in enumerate(sorted(x for x in os.listdir(d) if x.startswith('f') and x.endswith('.jpg'))):
        p = os.path.join(d, f)
        with open(p, 'rb') as fh: hsh = hash(fh.read())
        if hsh in seen: os.remove(p); continue            # 只解關鍵幀時 fps 濾鏡會重複同一格：去掉
        seen.add(hsh); out.append((round(i * step, 3), p))
    return out


SEEK_MIN_S = 120.0                                    # 長片改逐點跳轉抽樣（2026-11-04 Mac 實測 16 分 4K HEVC 4:2:2：只解關鍵幀 ~99 秒／支 → 逐點跳轉 ~20 秒／支）


def _seek_samples(FF, m, d, step, want):
    """長片：每個取樣點各跑一次 ffmpeg -ss（只解那一點附近），不必把整支檔讀過一遍（只解關鍵幀仍要讀完全部封包、16 分 4K 約 6.7 GB）。"""
    for f in os.listdir(d): os.remove(os.path.join(d, f))
    out = []
    for i in range(want):
        t = round(i * step, 3); p = os.path.join(d, 'f%03d.jpg' % (i + 1))
        try: subprocess.run([FF, '-v', 'error', '-y', '-ss', '%.3f' % t, '-i', m['abs'], '-map', '0:v:0', '-an', '-sn', '-frames:v', '1', '-vf', 'scale=%d:-2' % WIDTH, '-q:v', '5', p], capture_output=True, timeout=60)
        except subprocess.TimeoutExpired: continue
        if os.path.exists(p) and os.path.getsize(p) > 0: out.append((t, p))
    return out


def sample_video(FF, m, d):
    """抽樣到資料夾 d，回 [(t, 路徑)]。ffmpeg 預設 autorotate → 畫面已是顯示方向。
    先只解關鍵幀（4K 20 秒：全解 ~12 秒 → ~2 秒）；關鍵幀太稀（張數不到應有的 1/4）再完整解碼。
    長片（≥ SEEK_MIN_S）先逐點跳轉抽樣，抓不夠再走上面的做法。"""
    dur = float(m.get('dur') or 0)
    if dur <= 0: dur = 1.0
    step = max(STEP_S, dur / MAX_N)
    want = min(MAX_N, int(dur / step) + 1)
    smp = _seek_samples(FF, m, d, step, min(want, int((dur - 0.05) / step) + 1)) if dur >= SEEK_MIN_S else []
    if len(smp) >= max(2, want // 4): return smp
    smp = _grab_samples(FF, m, d, step, True) if dur > 3 else []
    if len(smp) < max(2, want // 4): smp = _grab_samples(FF, m, d, step, False)
    if not smp:   # 都抓不到 → 從中間抓一張
        p = os.path.join(d, 'f001.jpg')
        subprocess.run([FF, '-v', 'error', '-y', '-ss', '%.3f' % (dur / 2), '-i', m['abs'], '-frames:v', '1', '-vf', 'scale=%d:-2' % WIDTH, '-q:v', '5', p], capture_output=True, timeout=120)
        smp = [(round(dur / 2, 3), p)] if os.path.exists(p) else []
    return smp


def sample_image(FF, m, d, need_jpeg):
    if not need_jpeg: return [(0.0, m['abs'])]                       # Vision 自己讀（ImageIO 依 EXIF 轉正、HEIC 可）
    out = os.path.join(d, 'f001.jpg')
    try:
        from PIL import Image, ImageOps
        with Image.open(m['abs']) as im:
            im = ImageOps.exif_transpose(im).convert('RGB'); im.thumbnail((WIDTH, WIDTH * 4)); im.save(out, quality=85)
        return [(0.0, out)]
    except Exception:
        subprocess.run([FF, '-v', 'error', '-y', '-i', m['abs'], '-frames:v', '1', '-vf', 'scale=%d:-2' % WIDTH, out], capture_output=True, timeout=120)
        return [(0.0, out)] if os.path.exists(out) else []


# ---------- 主程式 ----------
QUICK_FRAC = (0.25, 0.5, 0.75)                        # onb2b：空白訪談專案「開始」找全景——每支只抓 3 格（便宜、幾秒內）
QUICK_MIN_SCORE = 0.6
WIDE_NAME = re.compile(r'全景|遠景|廣角|广角|(?<![a-z])(wide|master|ws|ls|long)(?![a-z])|wideshot|establish', re.I)


def quick_main(args):
    """--quick '<路徑 JSON 陣列>'：每支抓 3 格數人臉，回 {ok, files:[{path, n, h, name_hit}], wide:<路徑|null>, why}。
    全景＝畫面裡偵測到的人數最多（至少 2 人、比第二名多）；人數相同（≥2）時臉高需小於其他者的 0.7 倍；
    判不出（只有一人、分數接近）→ 再看檔名（全景／遠景／wide／WS／master…，只有一支符合才算）；都不行 wide＝null。不用 VLM。"""
    paths = json.loads(args[args.index('--quick') + 1]); t0 = time.time()
    FF, FP = reel_data.tools(); import mp_face
    yn = yunet_engine(sface=False); vc = None if yn else vision_cmd(); cv = None if (yn or vc) else cv2_engine()
    if yn: yn['mp'] = None; yn['rec'] = None
    files = []
    with tempfile.TemporaryDirectory() as td:
        for pi, p in enumerate(paths):
            ent = {'path': p, 'n': 0, 'h': 0.0, 'name_hit': bool(WIDE_NAME.search(os.path.splitext(os.path.basename(p))[0]))}
            dur = mp_face.duration(FP, p); fr = []
            for k, fx in enumerate(QUICK_FRAC):
                fp = os.path.join(td, 'q%d_%d.jpg' % (pi, k))
                try: subprocess.run([FF, '-v', 'error', '-y', '-ss', '%.3f' % (dur * fx if dur > 1 else 0), '-i', p, '-map', '0:v:0', '-an', '-sn', '-frames:v', '1', '-vf', 'scale=640:-2', '-q:v', '5', fp], capture_output=True, timeout=60)
                except Exception: continue
                if os.path.exists(fp): fr.append(fp)
            if fr:
                try: r = run_yunet(yn, fr, td) if yn else run_vision(vc, fr) if vc else run_cv2(cv, fr) if cv else {}
                except Exception as e: sys.stderr.write('quick 偵測失敗：%s\n' % e); r = {}
                best = []
                for fp in fr:
                    fl = [f for f in (r.get(fp) or {}).get('faces') or [] if f.get('score', 0.8) >= QUICK_MIN_SCORE]
                    if len(fl) > len(best): best = fl
                ent['n'] = len(best)
                if best: ent['h'] = round(sum(f['box'][3] - f['box'][1] for f in best) / len(best), 4)
            files.append(ent)
    wide, why = None, 'none'
    if len(files) >= 2:
        srt = sorted(files, key=lambda e: (-e['n'], e['h'] or 9)); a, b = srt[0], srt[1]
        if a['n'] >= 2 and a['n'] > b['n']: wide, why = a['path'], 'faces'
        elif a['n'] >= 2 and a['n'] == b['n'] and all(e['h'] > 0 and a['h'] < 0.7 * e['h'] for e in files if e is not a and e['n'] == a['n']) and all(e['n'] < a['n'] or e['h'] > 0 for e in files): wide, why = a['path'], 'face_size'
    if wide is None:
        hits = [e for e in files if e['name_hit']]
        if len(hits) == 1 and len(files) >= 2: wide, why = hits[0]['path'], 'name'
    emit(ok=True, files=files, wide=wide, why=why, engine='yunet' if yn else 'vision' if vc else 'opencv' if cv else 'none', elapsed_s=round(time.time() - t0, 2))


def main():
    if '--quick' in sys.argv: return quick_main(sys.argv)
    t0 = time.time()
    proj, args = common.parse_project()
    force = '--force' in args
    only = None
    if '--media' in args:
        i = args.index('--media'); only = set(x for x in (args[i + 1] if i + 1 < len(args) else '').split(',') if x)
    spec = common.load_spec(proj)
    FF, _ = reel_data.tools()
    media, _w = reel_data.load_media(proj, spec, thumbs=False, strips=False)
    media = [m for m in media if not m.get('error')]
    all_ids = [m['id'] for m in media]
    media = [m for m in media if only is None or m['id'] in only]

    yn = yunet_engine(); vc = None if yn else vision_cmd(); cv = None if (yn or vc) else cv2_engine()       # G8：YuNet（兩平台同一套）優先；Mac 只有在沒 cv2／YuNet 時才退回 Vision
    if yn:
        yn['mp'] = mp_lm_engine()                                              # 特徵點用 MediaPipe（沒有就沿用 YuNet 的 5 點）
    pe = yn
    engine = ('mediapipe' if yn['mp'] else 'yunet') if yn else 'vision' if vc else 'opencv' if cv else 'none'
    if engine == 'none':
        try: import cv2 as _c; has_cv = True; has_yn = hasattr(_c, 'FaceDetectorYN')
        except Exception: has_cv = has_yn = False
        note = ('找不到人臉模型（runtime/models/face_detection_yunet.onnx），構圖維持手動／置中。' if has_yn else
                '這台電腦的 opencv 沒有 FaceDetectorYN（要 opencv 4.5.4 以上），構圖維持手動／置中。要啟用請更新：%s -m pip install -U opencv-python-headless（裝完不用重開）' % sys.executable if has_cv else
                '這台電腦沒有可用的人臉偵測，構圖維持手動／置中。要啟用請安裝 opencv-python-headless：%s -m pip install opencv-python-headless（裝完不用重開）' % sys.executable)
        emit(ok=True, faces={}, engine='none', note=note, python=sys.executable, elapsed_s=round(time.time() - t0, 2))
        return
    ekey = ('mediapipe%d' % VER_MP if engine == 'mediapipe' else engine) + ('-sf' if pe and pe['rec'] is not None else '')           # 快取鍵：有沒有 SFace（人物分析）也算，之後補上模型會重做

    cpath = common.rpath(proj, 'faces.json'); os.makedirs(os.path.dirname(cpath), exist_ok=True)
    try: cache = common.load_json(cpath)
    except Exception: cache = {}
    if cache.get('_ver') != VER: cache = {'_ver': VER}

    faces, stats = {}, {'done': 0, 'cached': 0, 'xmp': 0, 'frames': 0, 'per_media_s': {}}
    todo = []
    fver = 'face_detect/%d/%s' % (VER, ekey)                                  # .xmp 的 faces 項版本：演算法版本＋引擎鍵
    need_emb = bool(pe and pe['rec'] is not None)
    for m in media:
        try: key = '%s:%s' % (reel_data._key(m['abs']), ekey)
        except OSError: continue
        c = cache.get(m['id'])
        if c and c.get('key') == key and not force: faces[m['id']] = c['faces']; stats['cached'] += 1; continue
        ent = None if force else xmp_restore(proj, m, key, fver, ekey, need_emb)
        if ent: cache[m['id']] = ent; faces[m['id']] = ent['faces']; stats['xmp'] += 1; cache['_dirty'] = True
        else: todo.append((m, key))
    tmp = tempfile.mkdtemp(prefix='editdesk_faces_')
    try:
        for i, (m, key) in enumerate(todo):
            t1 = time.time()
            emit(stage='faces', progress=round(i / max(1, len(todo)), 3), i=i, n=len(todo), name=m['rel'])
            d = os.path.join(tmp, m['id']); os.makedirs(d, exist_ok=True)
            smp = sample_video(FF, m, d) if m['kind'] == 'video' else sample_image(FF, m, d, need_jpeg=not vc)
            try: res = run_vision(vc, [p for _, p in smp]) if vc else run_yunet(yn, [p for _, p in smp], d) if yn else run_cv2(cv, [p for _, p in smp])
            except Exception as e:
                sys.stderr.write('偵測失敗 %s：%s\n' % (m['rel'], e)); res = {}
            errs = [p for _, p in smp if (res.get(p) or {}).get('error') or p not in res]
            if smp and len(errs) == len(smp):                                  # 整支都偵測失敗：不寫快取（下次再試）
                stats.setdefault('failed', []).append(m['rel']); shutil.rmtree(d, ignore_errors=True)
                err1 = (res.get(errs[0]) or {}).get('error') or '沒有結果'
                sys.stderr.write('偵測失敗 %s：%s\n' % (m['rel'], err1[:300])); stats['error'] = err1[:300]; continue
            fl, raw = [], []
            for t, p in smp:
                for f in (res.get(p) or {}).get('faces', []):
                    if f.get('score', 1) >= MIN_SCORE:
                        fl.append({'t': t, 'box': f['box'], 'score': f.get('score', 1)})
                        if 'lm' in f: fl[-1]['lm'] = f['lm']
                        raw.append(f)
            ent = {'key': key, 'rel': m['rel'], 'n': len(smp), 'faces': fl, 'at': time.strftime('%Y-%m-%d %H:%M:%S')}
            if pe and pe['rec'] is not None:                                   # 人物分析：素材內分小群，每群存平均特徵＋最佳縮圖
                lcs = cluster_local(pe['np'], [(i, f) for i, f in enumerate(raw) if 'emb' in f])
                cd = common.rpath(proj, 'faces', 'crops'); os.makedirs(cd, exist_ok=True)
                for old in os.listdir(cd):
                    if old.startswith(m['id'] + '_'):
                        try: os.remove(os.path.join(cd, old))
                        except OSError: pass
                for k, lc in enumerate(lcs):
                    bc = lc.pop('best_crop'); lc['crop'] = ''
                    if bc and os.path.exists(bc):
                        shutil.copyfile(bc, os.path.join(cd, '%s_%d.jpg' % (m['id'], k))); lc['crop'] = os.path.relpath(os.path.join(cd, '%s_%d.jpg' % (m['id'], k)), proj).replace('\\', '/')
                    lc['emb'] = [round(float(v), 4) for v in lc['emb']]
                ent['lcs'] = lcs; ent['still'] = m['kind'] != 'video'
            faces[m['id']] = fl
            cache[m['id']] = ent
            xmp_save(proj, m, ent, fver, ekey)
            stats['done'] += 1; stats['frames'] += len(smp); stats['per_media_s'][m['rel']] = round(time.time() - t1, 2)
            shutil.rmtree(d, ignore_errors=True)
            with open(cpath + '.part', 'w', encoding='utf-8') as fh: json.dump(cache, fh, ensure_ascii=False)
            os.replace(cpath + '.part', cpath)                                # 每支做完就存（中途取消也保留）
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    people = []
    if pe and pe['rec'] is not None:                                           # 人物：用所有素材的快取重算一次（改一支素材也會更新跨素材合併）
        try:
            np_ = pe['np']; order = [i for i in all_ids if i in cache and isinstance(cache[i], dict) and cache[i].get('lcs') is not None]
            people, pid_of = build_people(np_, proj, cache, order)
            for mid in order:
                for fi, f in enumerate(cache[mid]['faces']): f.pop('pid', None)
                for k, lc in enumerate(cache[mid]['lcs']):
                    pid = pid_of.get((mid, k))
                    if pid:
                        for fi in lc['members']:
                            if fi < len(cache[mid]['faces']): cache[mid]['faces'][fi]['pid'] = pid
                if mid in faces: faces[mid] = cache[mid]['faces']
            stats['people'] = len(people)
        except Exception as e:
            sys.stderr.write('人物分群失敗：%s\n' % e); people = []
    cache['people'] = people
    for m in media:                                                            # 舊專案（.xmp 之前做的）：快取有、.xmp 還沒有 → 補寫一次
        c = cache.get(m['id'])
        if isinstance(c, dict) and c.get('key') and c.get('xmp') != c['key'] and c.get('key', '').endswith(':' + ekey):
            if xmp_save(proj, m, c, fver, ekey): cache['_dirty'] = True
    dirty = cache.pop('_dirty', None)
    if todo or people or dirty:
        with open(cpath + '.part', 'w', encoding='utf-8') as fh: json.dump(cache, fh, ensure_ascii=False)
        os.replace(cpath + '.part', cpath)
    if todo: emit(stage='faces', progress=1.0, i=len(todo), n=len(todo))
    ok = not (todo and len(stats.get('failed', [])) == len(todo))
    xs.count_log('face_detect', run=stats['done'] + len(stats.get('failed', [])), xmp=stats['xmp'], engine=engine, probed=reel_data.XSTAT['probed'], probe_xmp=reel_data.XSTAT['probe_xmp'])
    emit(ok=ok, faces=faces, people=people, engine=engine, **({} if ok else {'error': '人臉偵測失敗：' + stats.get('error', '')}), **({'note': yn['note']} if yn and yn.get('note') else {}), elapsed_s=round(time.time() - t0, 2), stats=stats)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    try: main()
    except SystemExit: raise
    except Exception as e:
        emit(ok=False, error='face_detect 失敗：%s' % e)
        sys.exit(1)
