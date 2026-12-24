# -*- coding: utf-8 -*-
"""mp1：MediaPipe 偵到 0 臉、YuNet 偵到 1 臉 的回歸（2026-11-27）。
結論（內部開發報告）：不是參數或前處理錯。整張 16:9 丟 FaceLandmarker（內部 BlazeFace 縮成 128px）對全景小臉／側臉本來就偵不到；
G8 的做法（YuNet 找臉框 → 2.4 倍裁圖給 landmarker 算特徵點，失敗沿用 YuNet 5 點）是對的。這裡鎖住兩件事：
 1) 臉框一律來自 YuNet：run_yunet 開 MediaPipe 與不開（EDITDESK_FACE_ENGINE=legacy 同義）臉數、臉框完全相同，landmarker 失敗也不丟臉、lm 一定有 10 個值。
 2) 整張丟 landmarker 在全景機位偵不到（記錄現象；若哪天升級 mediapipe 變好，這項會提醒可以重評，不是產品需求）。
夾具：小安 A7S 全景機位（proxy 960×540 只讀）；沒夾具／沒 mediapipe／沒模型就 skip。執行：App 的 venv python：python -I -X utf8 tests/test_face_mp1.py"""
import os, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import face_detect as fd  # noqa: E402
import mp_face  # noqa: E402
import common  # noqa: E402
sys.path.insert(0, os.path.join(ROOT, 'tests')); import kacha  # noqa: E402

VIDEO = os.environ.get('EDITDESK_MP1_VIDEO') or kacha.proxy('20260821_A7S7590')
TIMES = [30, 90, 150, 210, 270, 330, 390, 450]   # clip8：夾具改 8 分鐘片段（舊 16 分鐘時 60～900 每 120 秒）；一樣 8 格、平均散在整支
try:
    import cv2, numpy as np, mediapipe  # noqa: F401
    HAS = True
except Exception:
    HAS = False
HAS_MODELS = all(os.path.exists(mp_face.model_path(n)) for n in ('face_landmarker',)) and bool(fd.models_dir()) and os.path.exists(os.path.join(fd.models_dir(), 'face_detection_yunet.onnx'))


@unittest.skipUnless(HAS and HAS_MODELS and os.path.exists(VIDEO), '沒 mediapipe／模型檔／夾具')
class Pano(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ff = common.load_tools().get('ffmpeg', 'ffmpeg'); cls.dir = tempfile.mkdtemp(prefix='mp1_'); cls.paths = []
        for i, t in enumerate(TIMES):
            p = os.path.join(cls.dir, 'f%02d.jpg' % i)
            subprocess.run([ff, '-v', 'error', '-y', '-ss', str(t), '-i', VIDEO, '-frames:v', '1', '-vf', 'scale=%d:-2' % fd.WIDTH, '-q:v', '3', p], capture_output=True, timeout=120)
            if os.path.exists(p): cls.paths.append(p)
        cls.yn = fd.yunet_engine()

    def test_yunet_box_survives_landmarker_failure(self):
        if not self.yn or len(self.paths) < 4: self.skipTest('YuNet／夾具抽格失敗')
        crop = tempfile.mkdtemp(prefix='mp1c_')
        base = fd.run_yunet(dict(self.yn, mp=None), self.paths, crop)           # 不用 MediaPipe（YuNet 5 點）
        mpe = fd.mp_lm_engine()
        if not mpe: self.skipTest('MediaPipe 引擎載不起來')
        withmp = fd.run_yunet(dict(self.yn, mp=mpe), self.paths, crop)
        nfaces = 0
        for p in self.paths:
            a, b = base[p]['faces'], withmp[p]['faces']
            self.assertEqual([f['box'] for f in a], [f['box'] for f in b], '開 MediaPipe 不可改臉框／臉數')
            for f in b:
                self.assertEqual(len(f['lm']), 10); self.assertTrue(all(0.0 <= v <= 1.0 for v in f['lm']))
                self.assertLess(f['lm'][0], f['lm'][2]); self.assertGreater(f['lm'][7], f['lm'][1])       # 左眼在右眼左邊、嘴在眼睛下方
            nfaces += len(b)
        self.assertGreaterEqual(nfaces, len(self.paths) // 2, '全景機位 YuNet 幾乎沒臉？夾具或模型有問題')

    def test_whole_frame_landmarker_is_not_the_detector(self):
        """記錄現象：16:9 整張丟 FaceLandmarker 在全景機位幾乎偵不到，所以臉框不能靠它（G8 結論）。"""
        eng = mp_face.load_engine('landmark', 4); hit = 0
        for p in self.paths:
            img = cv2.imread(p); hit += bool(mp_face.analyze_rgb(eng, cv2.cvtColor(img, cv2.COLOR_BGR2RGB), tile=False))
        self.assertLessEqual(hit, len(self.paths) // 2, '整張 landmarker 在全景機位變得能偵到了：可重評 G8「臉框不用 MediaPipe」')


if __name__ == '__main__':
    unittest.main()
