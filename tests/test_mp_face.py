# -*- coding: utf-8 -*-
"""core/mp_face.py（D1：MediaPipe 臉部分析）測試：切方塊、轉向角、取樣點、快取鍵（不需模型）；以及用小安夾具一小段跑 detect／landmark＋快取（沒模型檔／沒 mediapipe／沒夾具就 skip）。
執行：App 的 venv python：python -I tests/test_mp_face.py　　夾具：環境變數 EDITDESK_D1_VIDEO 或 小安夾具（tests/kacha.py）FX3_B7733 的代理檔（只讀，用 ffmpeg -ss 抓幾格）。"""
import os, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import mp_face  # noqa: E402
sys.path.insert(0, os.path.join(ROOT, 'tests')); import kacha  # noqa: E402

VIDEO = os.environ.get('EDITDESK_D1_VIDEO') or kacha.proxy('20260821_FX3_B7733')
try:
    import mediapipe  # noqa: F401
    HAS_MP = True
except Exception:
    HAS_MP = False
HAS_MODELS = all(os.path.exists(mp_face.model_path(n)) for n in ('face_detector', 'face_landmarker'))


class Pure(unittest.TestCase):
    def test_tiles(self):
        self.assertEqual(mp_face._tiles(360, 360), [(0, 0, 360)])
        t = mp_face._tiles(640, 360)
        self.assertEqual((t[0], t[-1][0] + t[-1][2]), ((0, 0, 360), 640))          # 第一塊貼左、最後一塊貼右
        self.assertTrue(all(s == 360 and y == 0 for _, y, s in t) and len(t) == 3)
        self.assertTrue(all(b[0] - a[0] <= 360 for a, b in zip(t, t[1:])))        # 相鄰塊有重疊、沒縫
        v = mp_face._tiles(360, 640)
        self.assertTrue(all(x == 0 and s == 360 for x, _, s in v) and v[-1][1] + 360 == 640)   # 直拍沿 y 切

    def test_sample_times(self):
        self.assertEqual(mp_face.sample_times(0, 3, 1), [0.0, 1.0, 2.0])
        self.assertEqual(mp_face.sample_times(5, 5.2, 1), [5.0])                   # 範圍比間隔短至少一點
        self.assertEqual(mp_face.sample_times(0, 99, 1, times=[1, 2.5]), [1.0, 2.5])

    def test_euler_identity(self):
        import numpy as np
        self.assertEqual(mp_face._euler(np, np.eye(4)), (0.0, 0.0, 0.0))
        c, s = np.cos(np.radians(30)), np.sin(np.radians(30)); M = np.eye(4) * 2.0; M[3, 3] = 1; M[:3, :3] = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]]) * 2.0   # 繞 Y 轉 30°（帶縮放）
        yaw, pitch, roll = mp_face._euler(np, M)
        self.assertAlmostEqual(abs(yaw), 30.0, places=1); self.assertAlmostEqual(pitch, 0.0, places=1); self.assertAlmostEqual(roll, 0.0, places=1)

    def test_models_table(self):
        for n, (fn, sha, url) in mp_face.MODELS.items():
            self.assertEqual(len(sha), 64); self.assertTrue(url.startswith('https://storage.googleapis.com/mediapipe-models/') and url.endswith(fn))

    def test_ensure_models_existing_no_download(self):
        if not HAS_MODELS: self.skipTest('沒模型檔')
        r = mp_face.ensure_models(('face_detector',)); self.assertEqual(r['errors'], {}); self.assertTrue(os.path.exists(r['face_detector']))


@unittest.skipUnless(HAS_MP and HAS_MODELS and os.path.exists(VIDEO), '沒 mediapipe／模型檔／夾具')
class Real(unittest.TestCase):
    TIMES = [300.0, 320.0, 340.0]

    def test_detect_and_cache(self):
        with tempfile.TemporaryDirectory() as cd:
            d = mp_face.analyze_video(VIDEO, self.TIMES, 'detect', cache_dir=cd)
            self.assertEqual([p['t'] for p in d['points']], self.TIMES)
            self.assertGreaterEqual(sum(1 for p in d['points'] if p['n'] >= 1), 2)        # FX3_B 是特寫機：三點至少兩點有臉
            for p in d['points']:
                for f in p['faces']:
                    b = f['box']; self.assertTrue(0 <= b[0] < b[2] <= 1 and 0 <= b[1] < b[3] <= 1)
            self.assertFalse(d['stats']['cached'])
            d2 = mp_face.analyze_video(VIDEO, self.TIMES, 'detect', cache_dir=cd)
            self.assertTrue(d2['stats']['cached']); self.assertEqual(d2['points'], d['points'])
            d3 = mp_face.analyze_video(VIDEO, self.TIMES[:2], 'detect', cache_dir=cd)      # 取樣點不同＝不同快取
            self.assertFalse(d3['stats']['cached'])

    def test_landmark_fields(self):
        d = mp_face.analyze_video(VIDEO, self.TIMES, 'landmark')
        fs = [f for p in d['points'] for f in p['faces']]
        self.assertTrue(fs, '特寫機三點都沒抓到臉')
        for f in fs:
            self.assertTrue({'box', 'mouth_open', 'jaw_open', 'expr', 'yaw', 'pitch', 'roll'} <= set(f))
            self.assertLessEqual(len(f['expr']), 3); self.assertNotIn('_neutral', [k for k, _ in f['expr']])
            self.assertTrue(0 <= f['mouth_open'] < 1 and -90 <= f['yaw'] <= 90)

    def test_engine_key_changes_with_mode(self):
        self.assertNotEqual(mp_face.engine_key('detect'), mp_face.engine_key('landmark'))


if __name__ == '__main__':
    unittest.main()
