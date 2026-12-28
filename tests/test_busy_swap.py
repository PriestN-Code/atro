"""wininst2（2026-12-23，客戶 12/22）：講者音檔／主混音正被監視器（mpv）開著時重產 → 以前 WinError 5、機位判斷整步失敗。
python -I -X utf8 tests/test_busy_swap.py（要 ffmpeg）。模擬鎖定的在各平台都跑；真的鎖檔（跟 mpv 同一種開檔方式）只在 Windows 跑。"""
import os, re, shutil, sys, tempfile, unittest, wave
from unittest import mock
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, os.path.join(R, 'core'))
import common
sys.path.insert(1, os.path.join(R, 'tests')); import pubtree  # noqa: E402
FF = shutil.which('ffmpeg') or common.load_tools().get('ffmpeg', 'ffmpeg')


def tone(p, s=1.0, v=1000):
    with wave.open(p, 'wb') as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(48000); w.writeframes(int(v).to_bytes(2, 'little', signed=True) * int(48000 * s))


class Held:
    """模擬 Windows：held 裡的檔不能被蓋掉；rename_ok＝開檔的人准許改名（mpv）。free_after＝第幾次嘗試之後放開。"""
    def __init__(self, held, rename_ok=True, free_after=None): self.h = {os.path.abspath(p) for p in held}; self.ok = rename_ok; self.n = 0; self.free = free_after
    def __enter__(self):
        rep, ren = os.replace, os.rename
        def locked(p): return os.path.abspath(p) in self.h and not (self.free is not None and self.n > self.free)
        def replace(a, b, **k):
            self.n += 1
            if locked(b) and os.path.exists(b): raise PermissionError(13, '存取被拒', b)
            return rep(a, b, **k)
        def rename(a, b, **k):
            if locked(a):
                if not self.ok: raise PermissionError(13, '正由另一個程序使用', a)
                self.h.discard(os.path.abspath(a))
            return ren(a, b, **k)
        self.ps = [mock.patch('os.replace', replace), mock.patch('os.rename', rename), mock.patch('time.sleep', lambda s: None)]
        for p in self.ps: p.start()
        return self
    def __exit__(self, *a):
        for p in self.ps: p.stop()


class Busy(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='busy_'); self.addCleanup(shutil.rmtree, self.d, True)
        self.src = os.path.join(self.d, 'A.wav'); tone(self.src)
    def sp(self, off): return {'name': '來賓 1', 'audio': {'file': self.src, 'offset_s': off}}
    def spec(self, off): return {'podcast': {'speakers': [self.sp(off)], 'main_audio': {'file': self.src, 'offset_s': off}}}
    def spk(self, off): return common.spk_audio(self.spec(off), self.d, self.sp(off), FF)['file']
    def left(self, d): return sorted(f for f in os.listdir(d) if re.search(r'\.old$|\.tmp\.wav$|\.alt\d', f))

    def test_monitor_holds_speaker(self):                              # mpv 開著：同一個路徑換上新檔
        a = self.spk(-0.5); n0 = os.path.getsize(a)
        with Held([a]): b = self.spk(-0.9)
        self.assertEqual(a, b); self.assertGreater(os.path.getsize(b), n0); self.assertEqual(self.left(os.path.dirname(a)), [])
        self.assertIn('off=-0.90000', open(b + '.src', encoding='utf-8').read())
    def test_monitor_holds_main_and_stem(self):
        a = common.main_audio(self.spec(-0.5), self.d, FF); s = common.spk_stems(self.spec(-0.5), self.d, FF)[0]['file']
        with Held([a, s]): b = common.main_audio(self.spec(-0.9), self.d, FF); t = common.spk_stems(self.spec(-0.9), self.d, FF)[0]['file']
        self.assertEqual((a, s), (b, t)); self.assertIn('off=-0.9', open(b + '.src', encoding='utf-8').read())
    def test_short_lock_waits(self):                                   # 防毒掃一下就放開：等到、不用備用檔名
        a = self.spk(-0.5)
        with Held([a], rename_ok=False, free_after=3): self.assertEqual(self.spk(-0.9), a)
        self.assertEqual(self.left(os.path.dirname(a)), [])
    def test_never_released_uses_alt(self):                            # 一直不放：換備用檔名、步驟不失敗；下次直接沿用；放開後回到正式檔名並收掉備用檔
        a = self.spk(-0.5); old = open(a, 'rb').read()
        with Held([a], rename_ok=False):
            b = self.spk(-0.9); self.assertNotEqual(a, b); self.assertTrue(common._valid(b, open(b + '.src', encoding='utf-8').read()))
            self.assertEqual(open(a, 'rb').read(), old)                # 舊檔原封不動
            with mock.patch('subprocess.run', side_effect=AssertionError('不該重產')): self.assertEqual(self.spk(-0.9), b)
        self.assertEqual(self.spk(-0.7), a); self.assertEqual(self.left(os.path.dirname(a)), [])
    def test_swap_failure_keeps_old(self):
        a = self.spk(-0.5); t = a + '.x'; tone(t); old = open(a, 'rb').read()
        with Held([a], rename_ok=False): self.assertRaises(PermissionError, common.swap_in, t, a, 3)
        self.assertEqual(open(a, 'rb').read(), old)
    def test_no_bare_replace(self):                                    # 監視器會開著的聲音檔都走 swap_in（Rust 版自動混音自己的 rename 實測換得掉）
        for f, pat in (('common.py', r'os\.replace\(tmp, (out|dst)\); open'), ('automix.py', r'os\.replace\('), ('reel_audio.py', r'os\.replace\(tmp, out\); open')):
            if pubtree.missing('core/' + f): continue
            self.assertIsNone(re.search(pat, open(os.path.join(R, 'core', f), encoding='utf-8').read()), f)

    @unittest.skipUnless(os.name == 'nt', '真的鎖檔只在 Windows')
    def test_real_handle(self):
        import ctypes
        from ctypes import wintypes as W
        k = ctypes.WinDLL('kernel32', use_last_error=True); k.CreateFileW.restype = W.HANDLE; k.CreateFileW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, W.LPVOID, W.DWORD, W.DWORD, W.HANDLE]; k.CloseHandle.argtypes = [W.HANDLE]
        a = self.spk(-0.5); h = k.CreateFileW(a, 0x80000000, 1 | 2 | 4, None, 3, 0, None)      # 讀、共用讀寫＋刪除（mpv 的開法）
        try: b = self.spk(-0.9)
        finally: k.CloseHandle(h)
        self.assertEqual(a, b); self.assertIn('off=-0.90000', open(b + '.src', encoding='utf-8').read())
        c = self.spk(-0.5)                                                                     # 放開後再產一次：讓開的舊檔有收掉
        self.assertEqual(self.left(os.path.dirname(c)), [])


if __name__ == '__main__': unittest.main(verbosity=1)