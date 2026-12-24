# -*- coding: utf-8 -*-
"""缺 CUDA dll 要有提醒（2026-12-22 使用者回報 20261222_112842_6P6X）：假裝成 Windows 跑 core/asr.load。
執行：python -I tests/test_no_cuda_notice.py"""
import contextlib, ctypes, io, json, os, sys, tempfile, types, unittest
from unittest import mock
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import asr, common, model_dl  # noqa: E402


class NoCuda(unittest.TestCase):
    def load(self, driver, dll):
        def windll(name, **k):
            if not dll: raise OSError(name)
        fw = types.ModuleType('faster_whisper'); fw.WhisperModel = lambda path, device, compute_type, **k: device
        nt = types.SimpleNamespace(**{k: getattr(os, k) for k in dir(os) if not k.startswith('__')}); nt.name = 'nt'
        nt.add_dll_directory = lambda d: None
        with mock.patch.dict(sys.modules, {'faster_whisper': fw}), mock.patch.object(asr, 'os', nt), mock.patch.object(ctypes, 'WinDLL', windll, create=True), \
                mock.patch.object(model_dl, 'cuda_exe', lambda *a, **k: '/nope/x.exe'), mock.patch.dict(os.environ, {'EDITDESK_FAKE_NV_DRIVER': driver}), contextlib.redirect_stdout(io.StringIO()) as o:
            _m, dev = asr.load({'whisper': {'model': 'medium'}})
        return dev, asr.NO_CUDA, o.getvalue()

    def test_nvidia_without_dll(self):
        dev, flag, out = self.load('596.21', False); self.assertEqual((dev, flag), ('cpu', True)); self.assertIn('CUDA', out)

    def test_no_nvidia(self): self.assertEqual(self.load('', False)[:2], ('cpu', False))

    def test_dll_present(self): self.assertEqual(self.load('596.21', True)[:2], ('cuda', False))

    def test_detail_reaches_run_state(self):
        with tempfile.TemporaryDirectory() as d:
            common.save_json(os.path.join(d, 'run_state.json'), {'steps': {'transcript': {'state': 'running'}}})
            common.step_detail(d, 'transcript', common.msg('asr.task.noCuda'))
            with open(os.path.join(d, 'run_state.json'), encoding='utf-8') as f: self.assertIn('CUDA', json.load(f)['steps']['transcript']['detail'])

    def test_three_languages(self):
        for l in ('zh-TW', 'en', 'ja'):
            with open(os.path.join(ROOT, 'locales', l + '.json'), encoding='utf-8') as f: self.assertIn('CUDA', json.load(f)['asr.task.noCuda'])


if __name__ == '__main__': unittest.main()
