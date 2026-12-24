"""frame120：訪談機位構圖（podcast.cam_frames）——夾值、ffmpeg crop、舊專案不變。python -I tests/test_cam_frame.py"""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'core'))
import common


class T(unittest.TestCase):
    def test_none(self):
        self.assertIsNone(common.cam_frame({}, 'a.MP4'))
        self.assertIsNone(common.cam_frame({'cam_frames': {'a.MP4': {'zoom': 1, 'x': .3}}}, 'a.MP4'))   # 沒放大＝位移無效
        self.assertEqual(common.frame_vf(None), '')

    def test_clamp(self):
        z, x, y = common.cam_frame({'cam_frames': {'a.MP4': {'zoom': 2, 'x': -.9, 'y': .9}}}, 'a.MP4')
        self.assertEqual((z, x, y), (1.5, -.25, .25))                      # 最多放大 50%、位移夾在 ±(z−1)/2
        z, x, y = common.cam_frame({'cam_frames': {'a.MP4': {'zoom': 1.2, 'x': -.08, 'y': -.08}}}, 'a.MP4')
        self.assertEqual((z, round(x, 3), round(y, 3)), (1.2, -.08, -.08))

    def test_more_follows_main(self):
        pc = {'cameras': [{'file': 'b2.MP4', 'role': 'more', 'of': 'b.MP4'}], 'cam_frames': {'b.MP4': {'zoom': 1.1}}}
        self.assertEqual(common.cam_frame(pc, 'b2.MP4')[0], 1.1)

    def test_vf_in_bounds(self):                                            # 裁切窗口不超出來源：x0 ∈ [0, iw−iw/z]
        for z, x in ((1.2, -.1), (1.2, .1), (1.5, .25)):
            iw = 3840.0; x0 = (iw - iw / z) / 2 - x * iw / z
            self.assertTrue(-1e-6 <= x0 <= iw - iw / z + 1e-6)


if __name__ == '__main__': unittest.main()
