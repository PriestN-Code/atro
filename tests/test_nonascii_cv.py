# -*- coding: utf-8 -*-
"""wininst（2026-12-23）：路徑含中文時畫面讀得到。
Windows 的 OpenCV 讀寫不了非 ASCII 路徑（cv2.imread 回 None、cv2.imwrite 回 False，不丟錯）；使用者名稱是中文時 %TEMP% 就含中文，
切機位的畫面分析（mp_face.analyze_cam）每一格都讀不到、全部被當成「沒有臉」，步驟照樣完成。
執行：python -I -X utf8 tests/test_nonascii_cv.py"""
import glob, os, re, shutil, subprocess, sys, tempfile, unittest
from unittest import mock
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE = os.path.join(ROOT, 'core')
sys.path.insert(0, CORE)
try:
    import cv2, numpy as np
except Exception:                                                    # 沒裝 OpenCV 的環境只跑靜態檢查
    cv2 = np = None
NAMES = ['使用者 王小明', '张伟', '김민준', 'José']


class Static(unittest.TestCase):
    def test_no_raw_imread_imwrite(self):
        """core／modules 不准直接用 cv2.imread／cv2.imwrite（改用 face_detect._imread、alg_prepare.save_jpg）。"""
        bad = []
        for f in glob.glob(os.path.join(ROOT, 'core', '*.py')) + glob.glob(os.path.join(ROOT, 'modules', '**', '*.py'), recursive=True):
            with open(f, encoding='utf-8') as fh:
                for n, ln in enumerate(fh, 1):
                    if re.search(r'cv2\.(imread|imwrite)\(', ln.split('#')[0]): bad.append('%s:%d' % (os.path.relpath(f, ROOT), n))
        self.assertEqual(bad, [])

    def test_seen_any(self):
        import mp_face
        self.assertFalse(mp_face._seen_any([{'t': 0.0, 'f': 0}, {'t': 0.5, 'f': 0}]))      # 舊版讀不到畫面時存下的空結果＝不能沿用
        self.assertFalse(mp_face._seen_any([]))
        self.assertTrue(mp_face._seen_any([{'t': 0.0, 'f': 0}, {'t': 0.5, 'f': 0, 'p': [[0.5, 0.5, 0.9]]}]))
        self.assertTrue(mp_face._seen_any([{'t': 0.0, 'f': 2, 'box': [0, 0, 1, 1]}]))


@unittest.skipUnless(cv2 is not None, '沒有 OpenCV')
class ReadWrite(unittest.TestCase):
    def setUp(self): self.t = tempfile.mkdtemp(prefix='nacv_')
    def tearDown(self): shutil.rmtree(self.t, ignore_errors=True)

    def test_roundtrip(self):
        import alg_prepare, face_detect
        img = (np.arange(48 * 64 * 3) % 255).astype('uint8').reshape(48, 64, 3)
        for n in NAMES:
            d = os.path.join(self.t, n); os.makedirs(d)
            p = os.path.join(d, '畫面_1.5.jpg')
            self.assertTrue(alg_prepare.save_jpg(p, img), n)
            self.assertTrue(os.path.getsize(p) > 100, n)
            rgb = alg_prepare.load_rgb(p)
            self.assertIsNotNone(rgb, n); self.assertEqual(rgb.shape, (48, 64, 3))
            self.assertIsNotNone(face_detect._imread(cv2, np, p), n)
        self.assertIsNone(alg_prepare.load_rgb(os.path.join(self.t, '不存在.jpg')))
        self.assertFalse(alg_prepare.save_jpg(os.path.join(self.t, '沒有這個資料夾', 'x.jpg'), img))


def _models():
    for d in (os.environ.get('EDITDESK_MODELS'), os.path.join(ROOT, 'runtime', 'models')):
        if d and os.path.isfile(os.path.join(d, 'mediapipe', 'face_landmarker.task')) and os.path.isfile(os.path.join(d, 'face_detection_yunet.onnx')): return d
    return ''


def _ffmpeg():
    try:
        import common
        ff = common.load_tools().get('ffmpeg') or 'ffmpeg'
    except Exception: ff = 'ffmpeg'
    return ff if shutil.which(ff) or os.path.isfile(ff) else ''


def _mediapipe():
    try: import mediapipe; return True  # noqa
    except Exception: return False


@unittest.skipUnless(cv2 is not None and _models() and _ffmpeg() and _mediapipe(), '需要 OpenCV、MediaPipe、臉部模型與 ffmpeg')
class AnalyzeCam(unittest.TestCase):
    """暫存資料夾含中文（＝中文使用者名稱）時，每一格畫面都真的被讀進來。"""
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix='nacam_'); self.tmp = os.path.join(self.t, '使用者 王小明', 'Temp'); os.makedirs(self.tmp)
        self.ff = _ffmpeg(); self.v = os.path.join(self.t, 'cam.mp4')
        subprocess.run([self.ff, '-v', 'error', '-f', 'lavfi', '-i', 'testsrc=s=320x180:r=10:d=3', '-pix_fmt', 'yuv420p', '-y', self.v], check=True)

    def tearDown(self): shutil.rmtree(self.t, ignore_errors=True)

    def test_frames_are_read(self):
        import mp_face, face_detect
        got = []
        real = face_detect._imread
        def spy(c, n, p):
            r = real(c, n, p); got.append((p, r is not None)); return r
        notes = []
        with mock.patch.dict(os.environ, {'EDITDESK_MODELS': _models(), 'TEMP': self.tmp, 'TMP': self.tmp, 'TMPDIR': self.tmp}), mock.patch.object(tempfile, 'tempdir', None), mock.patch.object(face_detect, '_imread', spy):
            pts, eng, route = mp_face.analyze_cam(self.v, 0.0, 3.0, lambda x: x, {'ffmpeg': self.ff}, progress=notes.append)
        self.assertTrue(len(pts) >= 4)
        self.assertEqual(len(got), len(pts))                                     # 每一格都走 _imread（改之前用 cv2.imread：這裡是 0）
        self.assertTrue(all('王小明' in p for p, _ok in got))                      # 確實寫在含中文的暫存資料夾
        self.assertTrue(all(ok for _p, ok in got), [p for p, ok in got if not ok][:3])
        self.assertFalse([s for s in notes if '讀不出來' in s])

    def test_unreadable_raises(self):
        """整台一格都讀不出來＝丟錯（由 load_motion 接住、講清楚），不回一份「全部沒有臉」的結果。"""
        import mp_face, face_detect
        with mock.patch.dict(os.environ, {'EDITDESK_MODELS': _models()}), mock.patch.object(face_detect, '_imread', lambda c, n, p: None):
            with self.assertRaises(RuntimeError): mp_face.analyze_cam(self.v, 0.0, 3.0, lambda x: x, {'ffmpeg': self.ff})


if __name__ == '__main__':
    unittest.main()
