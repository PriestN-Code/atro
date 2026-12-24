"""asr77（2026-12-22）：Whisper 路線中斷續跑——辨識到一半被砍掉，再跑從最後一句結尾往回 1 秒接著聽，不重複不漏。
python -I -X utf8 tests/test_asr_resume.py   （不需要語音模型：asr／asr_qwen 用假模組，真的跑 core/talk_transcribe_mix.py；要 ffmpeg）"""
import json, os, shutil, subprocess, sys, tempfile, textwrap, unittest, wave, warnings
warnings.simplefilter("ignore", ResourceWarning)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE = os.path.join(ROOT, 'core')

# 假辨識：音訊每個取樣值＝時間（百分之一秒），所以假模型知道自己從第幾秒開始聽。固定每 5 秒一句（k*5+0.5～k*5+4.0，四個字）。
WRAP = textwrap.dedent('''
    import os, runpy, sys, types, wave, struct
    from types import SimpleNamespace as NS
    core = sys.argv[1]; sys.path.insert(0, core)

    class Model:
        def transcribe(self, wav, vad_filter=True, **k):
            w = wave.open(wav); n = w.getnframes(); off = struct.unpack('<h', w.readframes(1))[0] / 100.0; dur = n / 16000.0
            if vad_filter: print('FAKE_FROM %.2f' % off, flush=True)
            def gen():
                out = []
                for i in range(int((off + dur) // 5) + 1):
                    ws = [(i * 5 + 0.5 + j * 0.9, i * 5 + 1.3 + j * 0.9, '字%d_%d ' % (i, j)) for j in range(4)]
                    ws = [x for x in ws if x[0] >= off - 0.01 and x[1] <= off + dur]
                    if ws: out.append(ws)
                if vad_filter and off > 0 and os.environ.get('FAKE_MERGE') and len(out) > 1: out[:2] = [out[0] + out[1]]   # 接續後第一段把上一句的尾巴跟下一句併成一段
                for c, ws in enumerate(out):
                    if vad_filter and c == int(os.environ.get('FAKE_CRASH_AT', '-1')): os._exit(3)
                    yield NS(start=ws[0][0] - off, end=ws[-1][1] - off, text=''.join(x[2] for x in ws), words=[NS(start=a - off, end=b - off, word=t) for a, b, t in ws])
            return gen(), NS(duration=dur, language='zh')

    sys.modules['asr'] = types.SimpleNamespace(NO_CUDA=False, load=lambda tools, model=None, repo=None: (Model(), 'cuda'))
    sys.modules['asr_qwen'] = types.SimpleNamespace(available=lambda: (False, '測試'), fast_available=lambda: (False, '測試'))
    sys.argv = ['talk_transcribe_mix.py'] + sys.argv[2:]
    runpy.run_path(os.path.join(core, 'talk_transcribe_mix.py'), run_name='__main__')
    ''')


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='asrres_')
        self.wrap = os.path.join(self.d, 'wrap.py'); open(self.wrap, 'w', encoding='utf-8').write(WRAP)

    def tearDown(self): shutil.rmtree(self.d, ignore_errors=True)

    def proj(self, name, **tx):
        d = os.path.join(self.d, name); os.makedirs(d)
        with wave.open(os.path.join(d, 'mix.wav'), 'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
            w.writeframes(b''.join((i // 160).to_bytes(2, 'little', signed=True) for i in range(16000 * 120)))
        spec = {'language': 'zh', 'podcast': {'main_audio': {'file': os.path.join(d, 'mix.wav')}, 'speakers': [], 'start_s': 0.0},
                'talk': {'transcript': dict({'engine': 'whisper', 'align_words': False, 'zh_variant': '不轉換', 'opening_window_s': 10.0}, **tx)}}
        json.dump(spec, open(os.path.join(d, 'project.json'), 'w', encoding='utf-8'))
        return d

    def run_tx(self, d, rc=0, **env):
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', self.wrap, CORE, '--project', d], capture_output=True, text=True, encoding='utf-8', env=dict(os.environ, EDITDESK_MODELS_DIR=os.path.join(self.d, 'models'), **dict({'EDITDESK_ASR_SAVE_EVERY': '0'}, **env)))   # 0＝每段都存（斷在第幾段就記到第幾段；節流另外測，test_asr_recheck）
        self.assertEqual(r.returncode, rc, r.stdout + r.stderr)
        return r.stdout

    def mix(self, d): return json.load(open(os.path.join(d, 'talk', 'transcript_mix.json'), encoding='utf-8'))
    def rec(self, d): return os.path.join(d, 'talk', 'asr_resume_whisper.json')
    def froms(self, out): return [float(l.split()[1]) for l in out.splitlines() if l.startswith('FAKE_FROM')]

    def test_resume(self):
        ref = self.proj('ref'); self.run_tx(ref); want = self.mix(ref); self.assertEqual(len(want), 24)
        for name, env in (('plain', {}), ('merge', {'FAKE_MERGE': '1'})):
            d = self.proj(name); self.run_tx(d, rc=3, FAKE_CRASH_AT='10')
            self.assertEqual(len(json.load(open(self.rec(d), encoding='utf-8'))['segs']), 10)
            out = self.run_tx(d, rc=3, FAKE_CRASH_AT='5', **env)          # 中斷兩次也接得上
            self.assertIn('接著上次中斷的地方', out); self.assertAlmostEqual(self.froms(out)[0], want[9]['e'] - 1.0, places=2)
            self.run_tx(d, **env)
            got = self.mix(d)
            self.assertEqual([w for g in got for w in g['w']], [w for g in want for w in g['w']])   # 字與時間：不重複不漏
            if not env: self.assertEqual(got, want)
            self.assertFalse(os.path.exists(self.rec(d)))

    def test_settings_changed_restarts(self):
        d = self.proj('chg'); self.run_tx(d, rc=3, FAKE_CRASH_AT='10')
        p = os.path.join(d, 'project.json'); s = json.load(open(p, encoding='utf-8')); s['talk']['transcript']['beam_size'] = 3
        json.dump(s, open(p, 'w', encoding='utf-8'))
        out = self.run_tx(d); self.assertNotIn('接著上次中斷的地方', out); self.assertEqual(self.froms(out), [0.0])

    def test_broken_record(self):
        d = self.proj('bad'); os.makedirs(os.path.join(d, 'talk')); open(self.rec(d), 'w').write('{壞掉')
        out = self.run_tx(d); self.assertEqual(self.froms(out), [0.0]); self.assertEqual(len(self.mix(d)), 24)


if __name__ == '__main__':
    unittest.main(verbosity=1)
