# -*- coding: utf-8 -*-
"""語音辨識 GPU 自我檢測（core/asr.diagnose）與系統 CUDA Toolkit 12.x 偵測：假裝成 Windows 跑。
執行：python -I tests/test_cuda_check.py"""
import contextlib, ctypes, io, os, shutil, sys, tempfile, types, unittest
from unittest import mock
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import asr, model_dl  # noqa: E402


class Cuda(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(); self.added = []
        self.env = mock.patch.dict(os.environ, {'EDITDESK_MODELS_DIR': os.path.join(self.t, 'models'), 'EDITDESK_FAKE_NV_DRIVER': '596.21', 'EDITDESK_FAKE_NV_NAME': 'RTX 4060 Ti', 'PATH': '/nope', 'PROGRAMFILES': os.path.join(self.t, 'pf')})   # 不看這台真的裝了什麼 Toolkit
        self.env.start()
        for k in [k for k in os.environ if k.upper().startswith('CUDA_PATH')]: del os.environ[k]
        nt = types.SimpleNamespace(**{k: getattr(os, k) for k in dir(os) if not k.startswith('__')}); nt.name = 'nt'; nt.add_dll_directory = self.added.append
        self.ps = [mock.patch.object(asr, 'os', nt), mock.patch.object(asr, '_pip_dirs', lambda: []), mock.patch.object(model_dl, 'cuda_exe', lambda *a, **k: os.path.join(self.t, 'dl', 'x.exe'))]
        for p in self.ps: p.start()

    def tearDown(self):
        for p in self.ps: p.stop()
        self.env.stop(); shutil.rmtree(self.t, ignore_errors=True)

    def toolkit(self, var, ver, dll='cublas64_12.dll'):
        root = os.path.join(self.t, ver); os.makedirs(os.path.join(root, 'bin'), exist_ok=True)
        if dll: open(os.path.join(root, 'bin', dll), 'wb').close()
        os.environ[var] = root
        return os.path.join(root, 'bin')

    def diag(self, loads=True, err='no dll'):
        def windll(name, **k):
            if not loads: raise OSError(err)
        with mock.patch.object(ctypes, 'WinDLL', windll, create=True): return asr.diagnose({'whisper': {}})

    def test_toolkit_order_and_versions(self):
        self.toolkit('CUDA_PATH', 'v13.0', 'cublas64_13.dll'); self.toolkit('CUDA_PATH_V11_8', 'v11.8', 'cublas64_11.dll'); self.toolkit('CUDA_PATH_V13_0', 'v13.0', 'cublas64_13.dll')
        a = self.toolkit('CUDA_PATH_V12_4', 'v12.4'); b = self.toolkit('CUDA_PATH_V12_10', 'v12.10'); self.toolkit('CUDA_PATH_V12_1', 'v12.1', None)
        self.assertEqual(asr.toolkit_dirs(), [b, a])
        c = self.toolkit('CUDA_PATH', 'v12.9'); self.assertEqual(asr.toolkit_dirs()[0], c)

    def test_toolkit_added_only_when_nothing_else(self):
        d = self.toolkit('CUDA_PATH', 'v12.9'); r = self.diag()
        self.assertEqual((r['device'], r['source'], self.added), ('cuda', 'toolkit', [d]))
        self.added.clear(); dl = os.path.join(self.t, 'dl'); os.makedirs(dl); open(os.path.join(dl, 'cublas64_12.dll'), 'wb').close()
        r = self.diag(); self.assertEqual((r['source'], self.added), ('download', [dl]))

    def test_reasons(self):
        r = self.diag(False); self.assertEqual((r['device'], r['reason'], r['gpu'], r['cublas']), ('cpu', 'no_cublas', 'RTX 4060 Ti', ''))
        self.toolkit('CUDA_PATH', 'v12.9'); r = self.diag(False, 'bad image'); self.assertEqual((r['reason'], r['error']), ('load_failed', 'bad image'))
        os.environ['EDITDESK_FAKE_NV_DRIVER'] = '536.00'; self.assertEqual(self.diag(False)['reason'], 'driver_old'); self.assertEqual(self.diag(True)['device'], 'cuda')
        os.environ['EDITDESK_FAKE_NV_DRIVER'] = ''; r = self.diag(); self.assertEqual((r['device'], r['reason'], r['nvidia']), ('cpu', 'no_nvidia', False))

    def test_gpu_load_error_is_remembered_then_cleared(self):
        self.toolkit('CUDA_PATH', 'v12.9'); ok = [False]
        def model(path, device, compute_type, **k):
            if device == 'cuda' and not ok[0]: raise RuntimeError('CUDA driver version is insufficient')
            return device
        fw = types.ModuleType('faster_whisper'); fw.WhisperModel = model
        def load():
            with mock.patch.dict(sys.modules, {'faster_whisper': fw}), mock.patch.object(ctypes, 'WinDLL', lambda *a, **k: None, create=True), contextlib.redirect_stdout(io.StringIO()):
                return asr.load({'whisper': {'model': 'medium'}})[1]
        self.assertEqual(load(), 'cpu'); self.assertIn('insufficient', asr.CUDA_ERROR)
        r = self.diag(); self.assertEqual((r['device'], r['reason']), ('cpu', 'load_failed')); self.assertIn('insufficient', r['error'])
        os.environ['EDITDESK_FAKE_NV_DRIVER'] = '600.00'; self.assertEqual(self.diag()['device'], 'cuda')          # 換了驅動＝舊錯誤不算
        os.environ['EDITDESK_FAKE_NV_DRIVER'] = '596.21'; ok[0] = True
        self.assertEqual(load(), 'cuda'); self.assertEqual(self.diag()['device'], 'cuda')

    def test_driver_below_cuda12_floor(self):
        """wininst：驅動比 CUDA 12 的下限（527.41）還舊＝一定起不來，元件載得起來也直接判 driver_old（以前要等辨識失敗一次才改口）。"""
        self.toolkit('CUDA_PATH', 'v12.9')
        os.environ['EDITDESK_FAKE_NV_DRIVER'] = '472.12'; r = self.diag(); self.assertEqual((r['device'], r['reason'], r['nvidia']), ('cpu', 'driver_old', True))
        os.environ['EDITDESK_FAKE_NV_DRIVER'] = '527.41'; self.assertEqual(self.diag()['device'], 'cuda')          # 下限以上：不預判，照舊看有沒有失敗過

    def test_one_off_gpu_failure_expires(self):
        """wininst：一時的失敗（顯存被佔、辨識到一半顯示卡掉了）只記 1 小時；連續兩次、或不是一時的錯誤，照舊記 30 天。"""
        import json
        cub = os.path.join(self.toolkit('CUDA_PATH', 'v12.9'), 'cublas64_12.dll'); f = asr._fail_file()
        def age(sec):
            with open(f, encoding='utf-8') as h: j = json.load(h)
            j['t'] -= sec
            with open(f, 'w', encoding='utf-8') as h: json.dump(j, h)
            return j
        asr._note_cuda('CUDA failed with error out of memory', '596.21', cub)
        r = self.diag(); self.assertEqual((r['device'], r['reason']), ('cpu', 'load_failed'))                     # 剛發生：照實說
        age(2 * 3600); self.assertEqual(self.diag()['device'], 'cuda')                                         # 過 1 小時：不再當成不能用顯示卡
        asr._note_cuda('CUDA failed with error out of memory', '596.21', cub)                                  # 沒成功過又失敗＝連續第 2 次
        self.assertEqual(age(2 * 3600)['n'], 2); self.assertEqual(self.diag()['reason'], 'load_failed')         # 固定的問題：照舊記著
        age(31 * 86400); self.assertEqual(self.diag()['device'], 'cuda')
        asr._note_cuda(); self.assertFalse(os.path.exists(f))                                                  # 成功一次＝清掉
        asr._note_cuda('CUDA driver version is insufficient for CUDA runtime version', '596.21', cub)
        self.assertEqual(age(2 * 3600)['n'], 1); self.assertEqual(self.diag()['reason'], 'load_failed')         # 不是一時的錯誤：第一次就記 30 天
        asr._note_cuda(); asr._note_cuda('cuBLAS failed with status CUBLAS_STATUS_NOT_SUPPORTED', '596.21', cub, run=True)
        self.assertEqual(self.diag()['reason'], 'load_failed'); age(2 * 3600); self.assertEqual(self.diag()['device'], 'cuda')   # 辨識到一半出的錯：第一次只記 1 小時

    def test_mlx(self): self.assertEqual(asr.diagnose({'whisper': {'engine': 'mlx'}})['device'], 'mlx')

    def test_download_size_from_manifest(self): self.assertEqual(asr.cuda_dl_gb(), '0.7')


if __name__ == '__main__': unittest.main()
