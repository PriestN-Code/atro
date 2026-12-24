"""asrst：預設模型 turbo、舊逐字稿不重聽、續跑換模型、預估（有紀錄／沒紀錄／動態更新）、階段與總結行。
python -I -X utf8 tests/test_asr_status.py   （不需要語音模型：假模組；要 numpy、ffmpeg；不出聲）"""
import json, os, shutil, sys, tempfile, unittest
from unittest import mock
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core')); sys.path.insert(0, os.path.join(ROOT, 'tests'))
import asr, perf  # noqa: E402
import test_asr_sig as S  # noqa: E402
import test_asr_resume as R  # noqa: E402


class Busy(unittest.TestCase):
    def test_classify(self):
        procs = [(1, 0, 'Atro'), (10, 1, 'python run_pipeline.py --project /p/A'), (11, 10, 'python talk_transcribe_mix.py --project /p/A'), (12, 11, 'ffmpeg -i mix.wav a.wav'),
                 (20, 1, 'C:/x/llama-server.exe -m a.gguf -ngl 99 --port 8089'), (30, 1, 'ffmpeg -i cam.mp4 /p/A/proxies/cam.mp4'),
                 (40, 1, 'python run_pipeline.py --project /p/B'), (41, 40, 'python speaker_switch.py --project /p/B'), (50, 1, 'chrome --type=renderer')]
        self.assertEqual(perf.busy_jobs('/p/A', procs=procs, me=11), ['vlm_gpu', 'proxy', 'cam', 'flow', 'other'])
        self.assertEqual(perf.busy_jobs('/p/A', procs=procs[:4], me=11), [])
        self.assertEqual(perf.busy_jobs('', procs=[(2, 1, 'llama-server -ngl 0')], me=11), ['vlm'])

    def test_real_process_list(self): self.assertIsInstance(perf.busy_jobs(''), list)


class Est(unittest.TestCase):
    def run_(self, model='large-v3-turbo', work=120.0, audio=3600.0, device='cuda', gpu='RTX 4060 Ti'):
        return {'device': device, 'gpu': gpu, 'model': model, 'audio_s': audio, 'work_s': work}

    def test_table_without_history(self):
        lo, hi, src = asr.speed_ratio('cpu', 'large-v3-turbo', runs=[])
        self.assertEqual(src, 'table'); self.assertLess(lo, hi)
        self.assertEqual(asr.minutes_text((lo, hi)), '21～42')
        fast = asr.speed_ratio('cuda', 'large-v3-turbo', 'NVIDIA GeForce RTX 5070 Ti', runs=[])
        mid = asr.speed_ratio('cuda', 'large-v3-turbo', 'NVIDIA GeForce RTX 4060 Ti', runs=[])
        slow = asr.speed_ratio('cuda', 'large-v3-turbo', 'NVIDIA GeForce GTX 1650', runs=[])
        self.assertLess(fast[1], mid[1]); self.assertLess(mid[1], slow[1])
        self.assertIsNone(asr.speed_ratio('cuda', '沒聽過的模型', runs=[]))

    def test_history_median(self):
        runs = [self.run_(work=w) for w in (9999, 360, 360, 72, 720, 360)] + [self.run_(model='large-v3', work=3600), self.run_(audio=30, work=300)]
        lo, hi, src = asr.speed_ratio('cuda', 'large-v3-turbo', 'RTX 4060 Ti', runs=runs)
        self.assertEqual(src, 'history'); self.assertAlmostEqual(lo, 0.085, places=3); self.assertAlmostEqual(hi, 0.12, places=3)   # 最近 5 次中位數 0.1；太短的、別的模型不算
        self.assertEqual(asr.speed_ratio('cuda', 'large-v3-turbo', 'RTX 5090', runs=runs)[2], 'table')

    def test_history_file(self):
        d = tempfile.mkdtemp()
        with mock.patch.dict(os.environ, {'EDITDESK_MODELS_DIR': d}):
            perf.speed_add(self.run_(device='cpu', gpu='', work=1800), last='總結一行')
            self.assertEqual(asr.speed_ranges('cpu')['large-v3-turbo'][2], 'history')
            self.assertEqual(perf.speed_load()['last'], '總結一行')
            r = asr.diagnose({'whisper': {'engine': 'mlx'}})
            self.assertEqual(r['last'], '總結一行'); self.assertIn('Qwen3-ASR-1.7B', r['speed'])
        shutil.rmtree(d, ignore_errors=True)

    def test_eta_dynamic(self):
        e = asr.Eta(3600, prior=0.1)
        self.assertEqual(e.update(5, 25), (355, False))                   # 前 10 秒：照事前預估扣掉已過時間
        left, live = e.update(60, 300); self.assertTrue(live); self.assertAlmostEqual(left, 3300 * 0.2, places=3)   # 之後照實際速度
        left2, _ = e.update(70, 700)                                       # 突然變快：平滑，不整個跳過去
        self.assertGreater(left2, 2900 * 0.1); self.assertLess(left2, 2900 * 0.2)
        self.assertEqual(asr.Eta(100).update(5, 10), (None, False))

    def test_phys_cores(self): self.assertGreaterEqual(asr.phys_cores(), 1)


# 子行程裡假裝成 Windows 的 whisper 設定（沒有 mlx_model）：model_now 才會照專案／預設模型
WIN = ("import sys; sys.path.insert(0, %r); import common\n_o = common.load_tools\n"
       "common.load_tools = lambda: dict(_o(), whisper={'model': 'large-v3-turbo'})\n") % os.path.join(ROOT, 'core')


class OldDefault(S.Base):
    """舊預設 large-v3 做的逐字稿：專案沒指定模型＝沿用；指定了別的＝照舊重聽。"""
    def setUp(self):
        super().setUp()
        with open(self.stub, 'w', encoding='utf-8') as f: f.write(WIN + S.STUB)
        self.spec['talk']['transcript'].pop('model', None); self.save()
        self.run_tr()
        p = os.path.join(self.T, 'asr_sig.json'); S.jw(p, dict(S.jr(p), want=['whisper', 'large-v3'], used=['whisper', 'large-v3']))

    def test_default_changed_is_reused(self):
        out = self.run_tr()
        self.assertIn('沿用逐字稿', out); self.assertEqual(self.loads(), 0); self.assertEqual(self.texts(), ['改過句子', '後面句子'])

    def test_explicit_model_relistens(self):
        self.spec['talk']['transcript']['model'] = 'large-v3-turbo'; self.save()
        out = self.run_tr(); self.assertIn('辨識模型改了', out); self.assertIn('relisten_ask=1 hold=0', out); self.assertEqual(self.loads(), 0, '77fix5：改過字先問'); self.run_tr('--force'); self.assertGreater(self.loads(), 0)

    def test_force_uses_new_default(self):
        self.run_tr('--force'); self.assertEqual(S.jr(self.T, 'asr_sig.json')['used'], ['whisper', 'large-v3-turbo'])


class Flow(R.T):
    """續跑換模型＝丟掉舊進度從頭；跑完有總結行、速度紀錄、階段。"""
    test_resume = test_settings_changed_restarts = None

    def test_model_changed_restarts(self):
        d = self.proj('mdl', model='large-v3', model_migrated=True); self.run_tx(d, rc=3, FAKE_CRASH_AT='10')
        p = os.path.join(d, 'project.json'); s = json.load(open(p, encoding='utf-8')); s['talk']['transcript']['model'] = 'large-v3-turbo'
        json.dump(s, open(p, 'w', encoding='utf-8'))
        out = self.run_tx(d); self.assertNotIn('接著上次中斷的地方', out); self.assertEqual(self.froms(out), [0.0])

    def test_summary_speed_stage(self):
        d = self.proj('sum'); json.dump({'steps': {'transcript': {'state': 'running'}}}, open(os.path.join(d, 'run_state.json'), 'w'))
        out = self.run_tx(d)
        self.assertIn('[階段] 抽聲音／前處理', out); self.assertIn('[階段] 辨識', out)
        self.assertIn('聲音 2:00', out); self.assertIn('辨識期間同時在跑：', out)
        j = json.load(open(os.path.join(self.d, 'models', 'asr_speed.json'), encoding='utf-8'))
        self.assertEqual(j['runs'][0]['audio_s'], 120.0); self.assertEqual(j['runs'][0]['device'], 'cuda'); self.assertIn('模型 large-v3', j['last'])
        st = json.load(open(os.path.join(d, 'run_state.json'), encoding='utf-8'))['steps']['transcript']
        self.assertEqual(st['stage']['k'], 'post')


if __name__ == '__main__': unittest.main()
