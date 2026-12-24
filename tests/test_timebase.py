"""驗證 core/common.py 的精確時間工具（2026-11-06 整數時基）。
python -I -X utf8 tests/test_timebase.py
檢查：23.976／29.97／59.94／30／25 下 秒↔幀 往返、FCPXML 分數字串、半幀邊界 round half-even、tick 整除、時間碼。"""
import os, sys, unittest
from fractions import Fraction
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'core'))
import common as C

RATES = {'23.976': (24000, 1001), '29.97': (30000, 1001), '59.94': (60000, 1001), '30': (30, 1), '25': (25, 1)}


class TimeBase(unittest.TestCase):
    def test_roundtrip_frames(self):
        for name, (n, d) in RATES.items():
            f = C.FPS_FRAC(n, d)
            for fr in list(range(0, 400)) + [86399, 107892, 215784, 1_000_003]:
                s = C.frames_to_sec(fr, f)
                self.assertEqual(C.sec_to_frames(s, f), fr, name)
                self.assertEqual(C.sec_to_frames(float(s), f), fr, name)              # float 往返（JSON 存的秒）
                self.assertEqual(C.sec_to_frames(round(float(s), 4), f), fr, name)    # JSON 4 位小數也回得來
                self.assertEqual(C.sec_to_tick(s) % 1, 0)
                self.assertEqual(C.tick_to_sec(C.sec_to_tick(s)), s, name)            # 對齊幀的時間 tick 是整數、可完全還原

    def test_frac_str(self):
        self.assertEqual(C.frac_str(C.frames_to_sec(1, (30000, 1001))), '1001/30000s')
        self.assertEqual(C.frac_str(C.frames_to_sec(1, (24000, 1001))), '1001/24000s')
        self.assertEqual(C.frac_str(C.frames_to_sec(5, (60000, 1001))), '1001/12000s')
        self.assertEqual(C.frac_str(C.frames_to_sec(60, (30, 1))), '2s')
        self.assertEqual(C.frac_str(C.frames_to_sec(1, (25, 1))), '1/25s')
        self.assertEqual(C.frac_str(0), '0s')
        self.assertEqual(C.sec_q('1001/30000s'), Fraction(1001, 30000))

    def test_half_frame_even(self):
        for name, (n, d) in RATES.items():
            f = C.FPS_FRAC(n, d)
            for k in (0, 1, 2, 3, 100, 101):
                half = (Fraction(k) + Fraction(1, 2)) / f                              # 剛好 k＋0.5 幀
                self.assertEqual(C.sec_to_frames(half, f), k if k % 2 == 0 else k + 1, name)
                self.assertEqual(C.sec_to_frames(half + Fraction(1, 10 ** 9), f), k + 1, name)
                self.assertEqual(C.sec_to_frames(half - Fraction(1, 10 ** 9), f), k, name)

    def test_float_noise(self):
        f30 = C.FPS_FRAC(30)
        self.assertEqual(C.sec_to_frames(0.1 + 0.2, f30), 9)                          # 0.30000000000000004 秒
        self.assertEqual(C.sec_q(0.1), Fraction(1, 10))
        self.assertEqual(C.sec_to_frames(C.sec_q(12.35) + C.sec_q(0.15), 25), 312)    # 12.5 秒×25＝312.5 → 偶數 312，不受 float 加法誤差影響
        self.assertEqual(C.fps_q(30000 / 1001), Fraction(30000, 1001))
        self.assertEqual(C.fps_q({'output': {'fps_num': 60000, 'fps_den': 1001}}), Fraction(60000, 1001))
        self.assertEqual(C.sec_to_frames_floor(1.999, 30), 59)
        self.assertEqual(C.rescale_frames(2, (60000, 1001), (30000, 1001)), 1)

    def test_tc(self):
        self.assertEqual(C.fmt_tc(0, (30000, 1001)), '00:00:00:00')
        self.assertEqual(C.fmt_tc(30 * 3600 + 29, (30000, 1001)), '01:00:00:29')
        self.assertEqual(C.fmt_tc(24 * 61 + 3, (24000, 1001)), '00:01:01:03')
        self.assertEqual(C.fmt_tc(-25, 25), '-00:00:01:00')


if __name__ == '__main__':
    unittest.main(verbosity=1)
