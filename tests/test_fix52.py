"""fix52：rev52 審查的 Y6（gate 包絡 WAV 在目標被佔用時換檔）。python -I -X utf8 tests/test_fix52.py"""
import os, struct, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import reel_audio  # noqa: E402


class GateWav(unittest.TestCase):
    def mk(self, n=8):
        d = tempfile.mkdtemp(); f = os.path.join(d, 'gate_0.f32')
        open(f, 'wb').write(struct.pack('<%df' % n, *range(n))); return d, f

    def test_normal(self):
        d, f = self.mk(); w = reel_audio._f32wav(f)
        self.assertEqual(w, os.path.join(d, 'gate_0.wav')); self.assertEqual(open(w, 'rb').read()[:4], b'RIFF')
        self.assertEqual(reel_audio._f32wav(f), w, '沒變就沿用')

    def test_busy_target_falls_back(self):
        """Windows：舊 WAV 被監視器開著、os.replace 到同名檔失敗 → 換新檔名，不丟例外；再呼叫沿用同一個新檔。"""
        d, f = self.mk(); w0 = reel_audio._f32wav(f)
        os.utime(f, (os.path.getmtime(w0) + 5, os.path.getmtime(w0) + 5))          # 來源比 WAV 新＝要重做
        real = os.replace

        def busy(a, b):
            if os.path.abspath(b) == os.path.abspath(w0): raise PermissionError(13, 'in use')
            return real(a, b)
        os.replace = busy
        try:
            w1 = reel_audio._f32wav(f); self.assertNotEqual(w1, w0); self.assertTrue(os.path.exists(w1)); self.assertEqual(reel_audio._f32wav(f), w1)
            self.assertTrue(os.path.exists(w0), '被佔用的舊檔沒動')
            self.assertEqual(open(w1, 'rb').read()[44:], open(f, 'rb').read(), '樣本一模一樣')
            self.assertFalse(os.path.exists(w0 + '.tmp'))
            os.utime(f, (os.path.getmtime(f) + 5, os.path.getmtime(f) + 5)); w2 = reel_audio._f32wav(f)      # 又換一次來源：換新檔、舊的盡力刪
            self.assertNotIn(w2, (w0, w1)); self.assertFalse(os.path.exists(w1))
        finally: os.replace = real


if __name__ == '__main__': unittest.main()
