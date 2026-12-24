# -*- coding: utf-8 -*-
"""G8 臉部統一（face_detect＝YuNet 臉框＋MediaPipe 特徵點＋SFace 人物，兩平台同一套）測試。
純函式：mp_face 的 lm 欄位／重映射、face_detect.mp_lm 的座標換算（餵假 landmarker）、引擎優先順序；
有 mediapipe＋模型＋夾具影片時再跑真的：一格臉 → lm 10 個值、左眼在右眼左邊、嘴在眼睛下方。執行：App 的 venv python：python -I -X utf8 tests/test_face_unify.py"""
import os, subprocess, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import face_detect as fd  # noqa: E402
sys.path.insert(0, os.path.join(ROOT, 'tests')); import kacha  # noqa: E402
import mp_face  # noqa: E402

VIDEO = os.environ.get('EDITDESK_D1_VIDEO') or kacha.proxy('20260821_FX3_B7733')
try:
    import cv2, numpy as np, mediapipe  # noqa: F401
    HAS = True
except Exception:
    HAS = False
HAS_MODELS = all(os.path.exists(mp_face.model_path(n)) for n in ('face_landmarker',))


class Fake:
    """假 landmarker：一律回一張在裁圖正中央的臉（box 0.4～0.6、lm 眼 0.45／0.55 …）。"""
    LM = [0.45, 0.45, 0.55, 0.45, 0.5, 0.5, 0.46, 0.56, 0.54, 0.56]


class Pure(unittest.TestCase):
    def test_engine_ver_and_keys(self):
        self.assertGreaterEqual(mp_face.ENGINE_VER, 3)
        self.assertEqual((mp_face.EYE_A, mp_face.EYE_B, mp_face.NOSE, mp_face.MOUTH_A, mp_face.MOUTH_B), (468, 473, 1, 61, 291))
        self.assertTrue(fd.VER_MP >= 1)

    @unittest.skipUnless(HAS, '沒有 cv2／numpy／mediapipe')
    def test_mp_lm_maps_back_to_full_frame(self):
        class MF:
            @staticmethod
            def _analyze_one(eng, rgb): return [{'box': [0.4, 0.4, 0.6, 0.6], 'lm': list(Fake.LM)}]
        eng = {'cv2': cv2, 'np': np, 'mp': {'mp_face': MF, 'eng': None}}
        img = np.zeros((360, 640, 3), np.uint8)
        box = [0.45, 0.4, 0.55, 0.6]                                   # 臉框 64×72 px，中心 (320, 180)
        lm = fd.mp_lm(eng, img, box)
        self.assertEqual(len(lm), 10)
        s = max(0.1 * 640, 0.2 * 360) * fd.MP_CROP                     # 裁圖邊長
        want_x = (320 - s / 2 + Fake.LM[0] * s) / 640; want_y = (180 - s / 2 + Fake.LM[1] * s) / 360
        self.assertAlmostEqual(lm[0], want_x, places=2); self.assertAlmostEqual(lm[1], want_y, places=2)
        self.assertTrue(all(0.0 <= v <= 1.0 for v in lm))
        edge = fd.mp_lm(eng, img, [0.0, 0.0, 0.1, 0.2])                # 臉貼左上角：補黑邊後座標仍在 0～1
        self.assertEqual(len(edge), 10); self.assertTrue(all(0.0 <= v <= 1.0 for v in edge))

    @unittest.skipUnless(HAS, '沒有 cv2／numpy／mediapipe')
    def test_mp_lm_rejects_neighbour_face(self):
        class MF:
            @staticmethod
            def _analyze_one(eng, rgb): return [{'box': [0.8, 0.4, 0.95, 0.6], 'lm': list(Fake.LM)}]    # 找到的是裁圖邊緣的別人
        eng = {'cv2': cv2, 'np': np, 'mp': {'mp_face': MF, 'eng': None}}
        self.assertIsNone(fd.mp_lm(eng, np.zeros((360, 640, 3), np.uint8), [0.45, 0.4, 0.55, 0.6]))

    def test_legacy_switch(self):
        os.environ['EDITDESK_FACE_ENGINE'] = 'legacy'
        try: self.assertIsNone(fd.mp_lm_engine())
        finally: os.environ.pop('EDITDESK_FACE_ENGINE')


@unittest.skipUnless(HAS and HAS_MODELS and os.path.exists(VIDEO), '沒有 mediapipe／模型／夾具影片')
class Real(unittest.TestCase):
    def test_landmarks_on_real_face(self):
        yn = fd.yunet_engine(); self.assertIsNotNone(yn)
        yn['mp'] = fd.mp_lm_engine(); self.assertIsNotNone(yn['mp'])
        n = ok = 0
        for t in (1, 5, 10, 20):
            r = subprocess.run(['ffmpeg', '-v', 'error', '-ss', str(t), '-i', VIDEO, '-frames:v', '1', '-f', 'image2pipe', '-c:v', 'bmp', '-'], capture_output=True)
            if not r.stdout: continue
            img = cv2.imdecode(np.frombuffer(r.stdout, np.uint8), 1); hh, ww = img.shape[:2]
            yn['det'].setInputSize((ww, hh)); _, rows = yn['det'].detect(img)
            for x in ([] if rows is None else rows):
                box = [x[0] / ww, x[1] / hh, (x[0] + x[2]) / ww, (x[1] + x[3]) / hh]; lm = fd.mp_lm(yn, img, box)
                if lm is None: continue
                n += 1; ok += int(lm[0] < lm[4] < lm[2] and lm[6] < lm[8] and lm[7] > lm[1] and lm[9] > lm[3] and lm[5] > lm[1])   # 左眼<鼻<右眼、左嘴角<右嘴角、嘴與鼻在眼下
                self.assertEqual(len(lm), 10)
                self.assertTrue(box[0] - 0.02 <= lm[4] <= box[2] + 0.02 and box[1] - 0.02 <= lm[5] <= box[3] + 0.02)   # 鼻尖在臉框內
        self.assertGreater(n, 0); self.assertEqual(ok, n)


if __name__ == '__main__':
    unittest.main()
