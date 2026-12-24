"""recheck（2026-12-23，-77 打包前再檢查）：逐字稿與 GPU「不卡住」的回歸測試。每一項拿修改前的程式跑都會紅。
python -I -X utf8 tests/test_asr_recheck.py   （不需要語音模型：辨識用假模組，真的跑 core/talk_transcribe_mix.py；要 numpy、ffmpeg、node；不出聲）
① 顯示卡辨識到一半出錯 → 改 CPU 從斷掉的地方接著跑（以前整步失敗）　② 續跑紀錄不再每段整份重寫　③ 一條分軌讀不到不讓逐字稿失敗、檔案回來自動重新分字
④ 逐字稿檔壞掉（半份）自己重聽、暫存聲音用完就刪、抽不出聲音說清楚　⑤ 換了電腦（Mac 的 Qwen ↔ Windows 的 Whisper）不自動重聽
⑥ 模型載不起來不怪顯示卡、壞掉的模型檔重新下載、清單外的模型下載失敗說清楚、系統 CUDA Toolkit 看預設安裝位置　⑦ 連不到下載站不再一個檔一個檔等、磁碟不足講 GB
⑧ 語音辨識探測失敗不再每 2 秒重問一次（desktop/main.js）
⑨ 時間平移（--retime）換檔換到一半被關掉／檔案被鎖：下次接著換完，不會移兩次；原點平移量不會不見（cuts 區回報）"""
import ast, contextlib, ctypes, hashlib, io, json, os, re, shutil, subprocess, sys, tempfile, textwrap, time, types, unittest, wave, warnings
from unittest import mock
warnings.simplefilter('ignore', ResourceWarning)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE = os.path.join(ROOT, 'core')
sys.path.insert(0, CORE); sys.path.insert(0, os.path.join(ROOT, 'tests'))
import asr, model_dl  # noqa: E402
import test_asr_sig as S  # noqa: E402
import test_asr_status as ST  # noqa: E402
import test_asr_fast as FQ  # noqa: E402

# 假辨識：音訊每個取樣值＝時間（百分之一秒），假模型知道自己從第幾秒開始聽；每 5 秒一句四個字。
# FAKE_GPU_FAIL_AT／FAKE_GPU_FAIL_OPEN＝在顯示卡上吐到第幾句時丟錯（主逐字稿／開頭段）；FAKE_CPU_FAIL_AT／FAKE_CPU_FAIL_OPEN＝CPU 上丟錯；FAKE_CRASH_AT＝行程直接死掉
WRAP = textwrap.dedent('''
    import os, runpy, sys, types, wave, struct
    from types import SimpleNamespace as NS
    core = sys.argv[1]; sys.path.insert(0, core); E = os.environ

    class Model:
        def __init__(self, dev): self.dev = dev
        def transcribe(self, wav, vad_filter=True, **k):
            w = wave.open(wav); n = w.getnframes(); off = struct.unpack('<h', w.readframes(1))[0] / 100.0; dur = n / 16000.0; w.close()
            print('FAKE_FROM %.2f %s %d' % (off, self.dev, int(vad_filter)), flush=True)
            dev = self.dev; detect = 'language' in k and k['language'] is None        # 自動偵測語言的那幾次（不指定語言）
            def gen():
                if detect and dev == 'cuda' and E.get('FAKE_GPU_FAIL_DETECT'): raise RuntimeError('CUDA failed with error out of memory')
                out = []
                for i in range(int((off + dur) // 5) + 1):
                    ws = [(i * 5 + 0.5 + j * 0.9, i * 5 + 1.3 + j * 0.9, '字%d_%d ' % (i, j)) for j in range(4)]
                    ws = [x for x in ws if x[0] >= off - 0.01 and x[1] <= off + dur]
                    if ws: out.append(ws)
                for c, ws in enumerate(out):
                    if vad_filter and c == int(E.get('FAKE_CRASH_AT', '-1')): os._exit(3)
                    if dev == 'cuda' and c == int(E.get('FAKE_GPU_FAIL_AT' if vad_filter else 'FAKE_GPU_FAIL_OPEN', '-1')): raise RuntimeError('CUDA failed with error out of memory')
                    if dev == 'cpu' and c == int(E.get('FAKE_CPU_FAIL_AT' if vad_filter else 'FAKE_CPU_FAIL_OPEN', '-1')): raise RuntimeError('cpu boom')
                    yield NS(start=ws[0][0] - off, end=ws[-1][1] - off, text=''.join(x[2] for x in ws), words=[NS(start=a - off, end=b - off, word=t) for a, b, t in ws])
            return gen(), NS(duration=dur, language=E.get('FAKE_LANG', 'zh'))

    A = types.SimpleNamespace(NO_CUDA=False, CUDA_ERROR='', FORCE_CPU='', LOAD_INFO={})
    def load(tools, model=None, repo=None):
        dev = 'cpu' if A.FORCE_CPU else E.get('FAKE_DEV', 'cuda')
        A.LOAD_INFO = {'device': dev, 'gpu': 'RTX TEST' if dev == 'cuda' else '', 'reason': 'load_failed' if A.FORCE_CPU else '', 'error': A.FORCE_CPU}
        print('FAKE_LOAD ' + dev, flush=True); return Model(dev), dev
    def gpu_failed(err, tools=None): A.FORCE_CPU = err; print('FAKE_GPU_FAILED ' + err, flush=True)
    A.load, A.gpu_failed, A.gpu_ok = load, gpu_failed, lambda: print('FAKE_GPU_OK', flush=True)
    sys.modules['asr'] = A
    def load_audio(ff, path, a=0.0, b=None, gain_db=0.0):                              # 只給「自動偵測語言」取樣用：長度對就好
        w = wave.open(path); n = w.getnframes() / float(w.getframerate()); w.close()
        return [0.0] * int(16000 * max(0.0, min(b if b else n, n) - a))
    sys.modules['asr_qwen'] = types.SimpleNamespace(available=lambda: (False, '測試'), fast_available=lambda: (False, '測試'), load_audio=load_audio, SR=16000)
    sys.argv = ['talk_transcribe_mix.py'] + sys.argv[2:]
    runpy.run_path(os.path.join(core, 'talk_transcribe_mix.py'), run_name='__main__')
    ''')


def rd(p):
    with open(p, encoding='utf-8') as f: return f.read()


def wr(p, text):
    with open(p, 'w', encoding='utf-8') as f: f.write(text)


def wb(p, data):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'wb') as f: f.write(data)
    return p


def ramp(p, sec=120):
    with wave.open(p, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes(b''.join((i // 160).to_bytes(2, 'little', signed=True) for i in range(16000 * sec)))


class Run(unittest.TestCase):
    """真的跑 talk_transcribe_mix.py（假辨識）"""
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='asrchk_'); self.tmp = os.path.join(self.d, 'tmp'); os.makedirs(self.tmp)
        self.wrap = os.path.join(self.d, 'wrap.py'); wr(self.wrap, WRAP)

    def tearDown(self): shutil.rmtree(self.d, ignore_errors=True)

    def proj(self, name, speakers=(), opening=0.0, **tx):
        d = os.path.join(self.d, name); os.makedirs(d); ramp(os.path.join(d, 'mix.wav'))
        spec = {'language': 'zh', 'podcast': {'main_audio': {'file': os.path.join(d, 'mix.wav')}, 'speakers': list(speakers), 'start_s': 0.0},
                'talk': {'transcript': dict({'engine': 'whisper', 'align_words': False, 'zh_variant': '不轉換', 'opening_window_s': opening}, **tx)}}
        wr(os.path.join(d, 'project.json'), json.dumps(spec, ensure_ascii=False))
        return d

    def run_tx(self, d, *args, rc=0, **env):
        e = dict(os.environ, EDITDESK_MODELS_DIR=os.path.join(self.d, 'models'), TMPDIR=self.tmp, TEMP=self.tmp, TMP=self.tmp, **env)
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', self.wrap, CORE, '--project', d] + list(args), capture_output=True, text=True, encoding='utf-8', env=e)
        self.assertEqual(r.returncode, rc, r.stdout[-2500:] + r.stderr[-2500:])
        return r.stdout + r.stderr

    def j(self, *p): return json.loads(rd(os.path.join(*p)))
    def mix(self, d): return self.j(d, 'talk', 'transcript_mix.json')
    def words(self, d): return [w for g in self.mix(d) for w in g['w']]
    def rec(self, d): return os.path.join(d, 'talk', 'asr_resume_whisper.json')
    def froms(self, out, vad=1): return [(float(x[1]), x[2]) for x in (l.split() for l in out.splitlines() if l.startswith('FAKE_FROM')) if int(x[3]) == vad]
    def speed_runs(self): p = os.path.join(self.d, 'models', 'asr_speed.json'); return (json.loads(rd(p)) if os.path.exists(p) else {}).get('runs') or []


class GpuMid(Run):
    def test_gpu_error_mid_run_continues_on_cpu(self):
        ref = self.proj('ref'); self.run_tx(ref); want = self.words(ref); self.assertEqual(len(self.mix(ref)), 24); self.assertEqual(len(self.speed_runs()), 1)
        d = self.proj('gpu'); out = self.run_tx(d, FAKE_GPU_FAIL_AT='10')                       # 以前：RuntimeError，整步失敗
        self.assertEqual([l for l in out.splitlines() if l.startswith('FAKE_LOAD')], ['FAKE_LOAD cuda', 'FAKE_LOAD cpu'])
        self.assertIn('FAKE_GPU_FAILED RuntimeError: CUDA failed with error out of memory', out)
        self.assertTrue([l for l in out.splitlines() if l.startswith('⚠') and 'out of memory' in l], out)   # 步驟備註看得到原因
        f = self.froms(out); self.assertEqual(f[0], (0.0, 'cuda')); self.assertEqual(f[1][1], 'cpu')
        self.assertAlmostEqual(f[1][0], self.mix(ref)[9]['e'] - 1.0, places=2)                  # 從顯示卡做完的最後一句往回 1 秒接著聽，不是從頭
        self.assertEqual(self.words(d), want)                                                    # 不重複不漏
        self.assertNotIn('FAKE_GPU_OK', out); self.assertFalse(os.path.exists(self.rec(d)))
        self.assertEqual(len(self.speed_runs()), 1, '中途換 CPU 的那次不記速度')
        self.assertTrue([l for l in out.splitlines() if 'load_failed' in l and 'cpu' in l and '1:12' in l], out)   # 總結行：裝置 cpu（原因）、聲音只算 CPU 接著聽的那段（顯示卡那段不重複算）

    def test_gpu_error_in_opening_and_ok_mark(self):
        d = self.proj('open', opening=10.0); out = self.run_tx(d, FAKE_GPU_FAIL_OPEN='0')
        self.assertIn('FAKE_LOAD cpu', out); self.assertEqual(len(self.mix(d)), 24); self.assertTrue(self.j(d, 'talk', 'opening_mix.json'))
        d2 = self.proj('fine', opening=10.0); self.assertIn('FAKE_GPU_OK', self.run_tx(d2))     # 整趟用顯示卡跑完才清掉「上次途中出錯」

    def test_gpu_error_while_detecting_language_retries_on_cpu(self):
        d = self.proj('lang'); p = os.path.join(d, 'project.json'); spec = self.j(p); spec['language'] = 'auto'; wr(p, json.dumps(spec, ensure_ascii=False))
        out = self.run_tx(d, FAKE_GPU_FAIL_DETECT='1', FAKE_LANG='en')
        self.assertIn('自動偵測語言：en', out); self.assertNotIn('偵測不出語言', out)            # 以前：偵測時顯示卡一出錯就當中文（英文片被當中文辨識）
        self.assertIn('FAKE_GPU_FAILED', out); self.assertTrue(self.mix(d))

    def test_cpu_error_still_fails_once(self):
        d = self.proj('cpu'); out = self.run_tx(d, rc=1, FAKE_GPU_FAIL_AT='10', FAKE_CPU_FAIL_AT='3')
        self.assertEqual(out.count('FAKE_LOAD'), 2); self.assertIn('cpu boom', out)             # 只救一次，不會一直重來
        out = self.run_tx(self.proj('cpu2'), rc=1, FAKE_DEV='cpu', FAKE_CPU_FAIL_AT='3'); self.assertEqual(out.count('FAKE_LOAD'), 1)


class Resume(Run):
    def test_resume_record_is_throttled_and_still_correct(self):
        ref = self.proj('ref'); self.run_tx(ref); want = self.words(ref)
        d = self.proj('thr'); self.run_tx(d, rc=3, FAKE_CRASH_AT='20')                           # 預設：最少隔 5 秒存一次（假辨識瞬間吐完 20 句）
        n = len(self.j(self.rec(d))['segs']); self.assertGreaterEqual(n, 1); self.assertLess(n, 20, '以前每一句都整份重寫')
        out = self.run_tx(d); self.assertIn('FAKE_FROM %.2f' % (self.mix(ref)[n - 1]['e'] - 1.0), out); self.assertEqual(self.words(d), want)
        self.assertEqual(len(self.speed_runs()), 1, '接著上次跑的那次不記速度（聲音只算剩下的）')

    def test_finished_run_saves_everything_before_post(self):
        d = self.proj('post', opening=10.0); self.run_tx(d, rc=1, FAKE_DEV='cpu', FAKE_CPU_FAIL_OPEN='0', EDITDESK_ASR_SAVE_EVERY='3600')   # 主逐字稿（24 句）做完，開頭段出錯
        self.assertEqual(len(self.j(self.rec(d))['segs']), 24)                                   # 做完那一刻整份記下：下次不用重聽尾巴


class Tracks(Run):
    def spk(self, d, name, ok=True):
        f = os.path.join(d, name + '.wav')
        if ok: S.wav(f, 330, 120)
        return {'name': name, 'camera': '', 'audio': {'file': f}}

    def unassigned(self, d):
        src = rd(os.path.join(CORE, 'run_pipeline.py'))
        fns = [n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name in ('tx_half_written', 'speakers_unassigned')]
        import common
        g = {'os': os, 'common': common, 'PROJ': d}; exec(compile(ast.Module(fns, []), 'x', 'exec'), g); return g['speakers_unassigned']()

    def test_unreadable_track_does_not_fail_and_heals(self):
        d = os.path.join(self.d, 'trk'); os.makedirs(d)
        a, b = self.spk(d, '甲'), self.spk(d, '乙', ok=False); shutil.rmtree(d)
        d = self.proj('trk', speakers=[a, b]); S.wav(a['audio']['file'], 330, 120)
        wb(b['audio']['file'], b'not audio')                                       # 壞檔（沒複製完）
        out = self.run_tx(d)                                                                     # 以前：RuntimeError 讀不到聲軌，整步失敗
        warn = [l for l in out.splitlines() if l.startswith('⚠') and '乙' in l]; self.assertTrue(warn, out); self.assertIn('乙.wav', warn[0])
        self.assertEqual(len(self.j(d, 'talk', 'transcript_甲.json')), 24); self.assertEqual(self.j(d, 'talk', 'transcript_乙.json'), [])
        bad = os.path.join(d, 'talk', 'lv_乙.json.bad'); self.assertTrue(os.path.exists(bad)); self.assertFalse(self.unassigned(d), '檔案沒變：不用一直重試')
        S.wav(b['audio']['file'], 660, 120); os.utime(b['audio']['file'], (1, 1))                # 檔案換成好的
        self.assertTrue(self.unassigned(d), '檔案換過了：流程要自動重新分字')
        out = self.run_tx(d, '--reassign'); self.assertNotIn('FAKE_LOAD', out); self.assertFalse(os.path.exists(bad)); self.assertFalse(self.unassigned(d))
        self.assertEqual(len(self.j(d, 'talk', 'transcript_甲.json')) + len(self.j(d, 'talk', 'transcript_乙.json')), 24)

    def test_missing_and_all_bad(self):
        d0 = os.path.join(self.d, 'all'); a, b = self.spk(d0, '甲', ok=False), self.spk(d0, '乙', ok=False)
        d = self.proj('all', speakers=[a, b]); out = self.run_tx(d)                              # 兩條都不存在
        self.assertEqual(len([l for l in out.splitlines() if l.startswith('⚠')]), 3, out)       # 各一行＋「分不出誰講的」
        self.assertEqual(len(self.j(d, 'talk', 'transcript_甲.json')), 24); self.assertEqual(self.j(d, 'talk', 'transcript_乙.json'), [])
        self.assertFalse(self.unassigned(d)); S.wav(a['audio']['file'], 330, 120); self.assertTrue(self.unassigned(d))


class Files(Run):
    def test_broken_transcript_file_is_relistened(self):
        d = self.proj('brk'); self.run_tx(d); p = os.path.join(d, 'talk', 'transcript_mix.json')
        os.remove(os.path.join(d, 'talk', 'asr_sig.json')); wr(p, '[{"s": 1.0, "e"')     # 以前寫到一半磁碟滿留下的樣子
        out = self.run_tx(d)                                                                     # 以前：當成舊專案沿用 → json 讀不出來 → 每次都失敗
        self.assertIn('FAKE_LOAD', out); self.assertEqual(len(self.mix(d)), 24); self.assertTrue([n for n in os.listdir(os.path.dirname(p)) if n.startswith('transcript_mix.json.b')], '壞的那份要留著（沒有備份：heal_json 改名 .broken_<時間>；它移不開才輪到 .bad）')
        self.assertTrue([l for l in out.splitlines() if l.startswith('⚠')])
        self.assertNotIn('FAKE_LOAD', self.run_tx(d))                                            # 修好之後照常沿用

    def test_temp_audio_removed_and_no_half_files(self):
        d = self.proj('tmpw', opening=10.0); self.run_tx(d)
        self.assertEqual(os.listdir(self.tmp), [], '以前每次留一份 16 kHz 暫存聲音')
        self.assertEqual([n for n in os.listdir(os.path.join(d, 'talk')) if n.endswith('.tmp') or n.startswith('atro_asr_')], [])

    def test_old_temp_swept(self):
        old, new = os.path.join(self.tmp, 'atro_asr_old'), os.path.join(self.tmp, 'atro_asr_new'); other = os.path.join(self.tmp, 'other_old')
        for x in (old, new, other): os.makedirs(x)
        for x in (old, other): os.utime(x, (1, 1))
        self.run_tx(self.proj('swp')); self.assertEqual(sorted(os.listdir(self.tmp)), ['atro_asr_new', 'other_old'])

    def test_nothing_to_hear_warns_instead_of_silently_done(self):
        d = self.proj('late'); spec = self.j(d, 'project.json'); spec['podcast']['start_s'] = 500.0; wr(os.path.join(d, 'project.json'), json.dumps(spec, ensure_ascii=False))
        out = self.run_tx(d)                                                                     # 開始時間比總混音（120 秒）還長：以前把空的聲音送進引擎
        self.assertNotIn('FAKE_FROM', out); self.assertEqual(self.mix(d), []); self.assertTrue([l for l in out.splitlines() if l.startswith('⚠')], out)

    def test_unreadable_main_audio_says_which_file(self):
        d = self.proj('bad'); wb(os.path.join(d, 'mix.wav'), b'x' * 4096)
        out = self.run_tx(d, rc=1); last = out.strip().splitlines()[-1]                          # run_pipeline 拿最後一行當失敗說明
        self.assertIn('mix.wav', last); self.assertNotIn('returned non-zero exit status', last); self.assertEqual(os.listdir(self.tmp), [])


class OtherMachine(S.Base):
    """Mac 用 Qwen3-ASR 做的逐字稿拿到 Windows（只有 Whisper）：沿用，不自動整支重聽、蓋掉改過的字。"""
    def setUp(self):
        super().setUp()
        wr(self.stub, ST.WIN + S.STUB)
        self.spec['talk']['transcript'].pop('engine'); self.save(); self.run_tr()
        p = os.path.join(self.T, 'asr_sig.json'); S.jw(p, dict(S.jr(p), want=['qwen', 'mlx-community/Qwen3-ASR-1.7B-bf16'], used=['qwen', 'mlx-community/Qwen3-ASR-1.7B-bf16']))

    def test_default_engine_differs_is_reused(self):
        out = self.run_tr(); self.assertIn('沿用逐字稿', out); self.assertEqual(self.loads(), 0); self.assertEqual(self.texts(), ['改過句子', '後面句子'])

    def test_explicit_engine_relistens(self):
        self.spec['talk']['transcript']['engine'] = 'whisper'; self.save()
        out = self.run_tr(); self.assertIn('辨識模型改了', out); self.assertIn('relisten_ask=1 hold=0', out); self.assertEqual(self.loads(), 0, '77fix5：改過字先問'); self.run_tr('--force'); self.assertGreater(self.loads(), 0)

    def test_force_still_relistens(self):
        self.run_tr('--force'); self.assertGreater(self.loads(), 0); self.assertEqual(S.jr(self.T, 'asr_sig.json')['used'], ['whisper', 'large-v3-turbo'])


class StartMoved(Run):
    """A18（-77 g3）：專案開始時間改了（重跑對齊會把舊專案的正值改成 0）→ 不重聽，只補聽前面沒聽過的那段，改過的字留著"""
    def setUp(self):
        super().setUp()
        self.p = self.proj('p', opening=10.0); wav = os.path.join(self.p, 'mix.wav')
        self.set(start_s=41.5, speakers=[{'name': '甲', 'audio': {'file': wav}, 'camera': ''}]); self.run_tx(self.p)          # 舊專案：從 40.0 秒開始聽
        self.n0 = len(self.mix(self.p)); self.assertEqual(self.mix(self.p)[0]['s'], 40.5)
        f = os.path.join(self.p, 'talk', 'transcript_甲.json'); x = self.j(f); x[1]['t'] = '改過的句子'; x[1]['w'][0][2] = '改過'; wr(f, json.dumps(x, ensure_ascii=False)); self.edit = x[1]

    def set(self, **k):
        f = os.path.join(self.p, 'project.json'); s = self.j(f); s['podcast'].update(k); wr(f, json.dumps(s, ensure_ascii=False))

    def spk(self): return self.j(self.p, 'talk', 'transcript_甲.json')
    def sig(self): return self.j(self.p, 'talk', 'asr_sig.json')
    def ext(self): return os.path.join(self.p, 'talk', 'transcript_extend.json')

    def check_full(self):
        want = [i * 5 + 0.5 for i in range(24)]
        self.assertEqual([g['s'] for g in self.mix(self.p)], want); self.assertEqual([g['s'] for g in self.spk()], want)          # 不重複不漏、照時間排
        self.assertEqual([g for g in self.spk() if g['s'] == self.edit['s']], [self.edit], '改過的字要留著')

    def test_earlier_start_only_hears_the_head(self):
        self.set(start_s=0.0); out = self.run_tx(self.p)
        self.assertNotIn('要重聽', out); self.assertEqual([x[0] for x in self.froms(out)], [0.0]); self.check_full()
        self.assertIn('retimed=1 cuts_unmoved=0', out)                                                                         # 字幕要重做
        self.assertEqual([g['s'] for g in self.j(self.p, 'talk', 'opening_mix.json')], [0.5, 5.5, 10.5])                         # 開頭段換成新的開頭
        out = self.run_tx(self.p); self.assertEqual(self.froms(out), []); self.assertNotIn('retimed=1', out); self.check_full()

    def test_later_start_reuses(self):
        self.set(start_s=60.0); before = self.spk(); out = self.run_tx(self.p)
        self.assertNotIn('要重聽', out); self.assertEqual(self.froms(out), []); self.assertEqual(self.spk(), before)
        self.set(start_s=41.5); self.assertEqual(self.froms(self.run_tx(self.p)), [], '移回原本聽過的範圍：也不用聽')

    def test_sync_moves_sound_and_start(self):
        self.set(start_s=0.0, main_audio={'file': os.path.join(self.p, 'mix.wav'), 'offset_s': -2.0}); out = self.run_tx(self.p, '--retime')
        self.assertIn('retimed=1', out); self.assertEqual(self.mix(self.p)[0]['s'], 42.5); self.assertEqual(self.sig()['cfg']['from_s'], 42.0)
        self.assertEqual(self.j(self.ext()), {'front': True})                                                                  # 逐字稿步驟下次要跑（不能因為「已完成」被略過）
        self.run_tx(self.p, '--reassign'); self.assertTrue(os.path.exists(self.ext()), '只重新分字不聽寫，記號留著')
        out = self.run_tx(self.p); self.assertEqual(len(self.froms(out)), 1); self.assertFalse(os.path.exists(self.ext()))
        s = [g['s'] for g in self.mix(self.p)]; self.assertEqual(s, sorted(set(s))); self.assertLess(s[0], 42.0); self.assertEqual(sum(1 for x in s if x >= 42.0), self.n0)
        self.assertIn('改過的句子', [g['t'] for g in self.spk()])

    def test_together_with_new_part(self):
        for n in ('transcript_mix.json', 'transcript_甲.json'):                                                                   # 當作原本只有 80 秒、後面接了新段落
            f = os.path.join(self.p, 'talk', n); wr(f, json.dumps([g for g in self.j(f) if g['s'] < 80], ensure_ascii=False))
        wr(self.ext(), json.dumps({'from_s': 80.0})); self.set(start_s=0.0); out = self.run_tx(self.p)
        self.assertEqual([x[0] for x in self.froms(out)], [0.0, 80.0]); self.check_full(); self.assertFalse(os.path.exists(self.ext()))
        self.assertEqual(self.froms(self.run_tx(self.p)), [])

    def test_older_backup_hears_the_head_again(self):
        t = os.path.join(self.p, 'talk'); b = os.path.join(self.p, '.autosave', time.strftime('%Y%m%d_%H%M%S', time.localtime(time.time() + 1)), 'talk')
        time.sleep(1.1); shutil.copytree(t, b); time.sleep(1.1)
        self.set(start_s=0.0); self.run_tx(self.p); self.check_full()
        for n in ('transcript_mix.json', 'transcript_甲.json'): wr(os.path.join(t, n), '[{"s": 4')
        out = self.run_tx(self.p); self.assertEqual([x[0] for x in self.froms(out)], [0.0]); self.check_full()


class OldSound(S.Base):
    """cuts A（-77 g3）：總混音換成另一個檔 → 舊的手動選字剪保留，但講清楚有幾筆；看畫面剪的不算"""
    def swap(self): S.wav(os.path.join(self.m, 'mix2.wav'), 550); self.spec['podcast']['main_audio']['file'] = os.path.join(self.m, 'mix2.wav'); self.save()
    def cuts(self): return S.jr(self.T, 'manual_cuts.json')

    def test_kept_and_warned(self):
        out = self.run_tr(); self.assertNotIn('cuts_oldsound', out); before = self.cuts(); self.swap()
        out = self.run_tr('--retime'); self.assertIn('cuts_oldsound=3', out)                                                      # 對齊那一步就講（5 筆裡 2 筆是看畫面剪的）
        out = self.run_tr(); self.assertIn('收音內容變了', out); self.assertIn('relisten_ask=1 hold=1', out); self.assertIn('cuts_oldsound=3', out)      # 77fix5：改過字先問，問的時候也講剪口
        out = self.run_tr('--force'); self.assertIn('cuts_oldsound=3', out); self.assertEqual(self.cuts(), before, '一筆都不刪、不動')
        self.assertTrue([l for l in out.splitlines() if l.startswith('⚠') and '3' in l and '舊聲音' in l], out)
        S.jw(os.path.join(self.T, 'manual_cuts.json'), before[1:2] + before[3:] + [{'src_a': 1.0, 'src_b': 1.2, 'action': 'remove', 'source': 'manual', 'from': 'transcript', 'at': '2099-01-01T00:00:00.000Z'}])
        self.assertIn('cuts_oldsound=1', self.run_tr(), '刪掉舊的、換檔後新剪的都不算')

    def test_interrupted_relisten_still_warns(self):
        self.run_tr(); self.swap(); self.run_tr('--force', ok=False, STUB_DIE='1'); self.assertTrue(S.jr(self.T, 'asr_sig.json')['redo']); self.assertIn('cuts_oldsound=3', self.run_tr())

    def test_legacy_project_without_signature(self):
        os.replace(os.path.join(self.T, 'transcript_mix.json'), os.path.join(self.T, 'transcript_mix.json.old')); self.swap()     # 換音檔時舊逐字稿改名 .old（cam_override）
        self.assertIn('cuts_oldsound=3', self.run_tr())

    def test_same_file_other_channel_or_relisten_is_quiet(self):
        self.run_tr(); self.spec['podcast']['main_audio']['channel'] = 0; self.save(); out = self.run_tr(); self.assertIn('收音內容變了', out); self.assertNotIn('cuts_oldsound', out)
        self.assertNotIn('cuts_oldsound', self.run_tr('--force'))


class CutsBackup(S.Base):
    """int77c 限制（-77 g3）：手動剪口檔壞掉，App 換回時間平移之前的自動存檔 → 要跟一路移過來的那份一模一樣"""
    def test_healed_backup_equals_moved_file(self):
        import common
        self.run_tr('--retime'); p = os.path.join(self.T, 'manual_cuts.json'); b = os.path.join(self.d, '.autosave', '20261205_090000', 'talk'); os.makedirs(b); shutil.copy(p, b); old = S.jr(p)
        self.spec['podcast']['main_audio']['offset_s'] = -1.5; self.save(); self.run_tr('--retime')                               # 只有聲音移（選字剪跟著走）
        common.move_origin(self.d, self.spec, 4.0); S.jw(os.path.join(self.T, 'time_map.json'), {'segs': [], 'origin': 4.0})        # 原點移（全部跟著走），逐字稿再補差額
        self.spec['podcast']['main_audio']['offset_s'] = -6.0; self.save(); self.run_tr('--retime')
        want = S.jr(p); self.assertAlmostEqual(want[0]['src_a'], old[0]['src_a'] + 6.0, places=3); self.assertAlmostEqual(want[1]['src_a'], old[1]['src_a'] + 4.0, places=3)
        wr(p, '[{"src_a": 1'); r = subprocess.run(['node', '-e', 'const R=require(process.argv[1]).heal(process.argv[2]);console.log(R.restored.map(x=>x.rel).join())', os.path.join(ROOT, 'desktop', 'autosave.js'), self.d], capture_output=True, text=True, encoding='utf-8')
        self.assertIn('talk/manual_cuts.json', r.stdout, r.stderr); self.assertEqual(S.jr(p), want)


class BusyEvery(unittest.TestCase):
    def test_looks_once_a_minute(self):
        import inspect, perf
        self.assertEqual(inspect.signature(perf.BusyWatch.__init__).parameters['every'].default, 60.0)                             # Windows 每看一次要開一個 PowerShell


# 時間平移的中斷點：只數「換到正式檔名」的那一下（新舊做法都有這一下）。RT_CRASH_AFTER＝換過幾個之後行程直接死掉；RT_LOCK＝這個檔一直被別的程式開著；
# RT_STAGE_FAIL＝寫第幾個暫存檔時磁碟滿
HOOK = r'''
import os
_n, _k, _real = [0], [0], os.replace
def _rep(a, b, *k, **kw):
    nb = os.path.basename(str(b)); E = os.environ
    if nb.endswith('.retime'):
        _k[0] += 1
        if E.get('RT_STAGE_FAIL') == str(_k[0]): raise OSError(28, 'No space left on device', str(b))
    elif not nb.endswith('.tmp') and nb != 'retime_pending.json':
        if E.get('RT_LOCK') == nb: raise PermissionError(13, 'locked', str(b))
        if E.get('RT_CRASH_AFTER'):
            if _n[0] >= int(E['RT_CRASH_AFTER']): os._exit(9)
            _n[0] += 1
    return _real(a, b, *k, **kw)
os.replace = _rep
'''


class Retime(S.Base):
    """對齊把總混音移了 1.5 秒 → --retime 要把十幾個檔的時間一起移；中途斷掉的各種情形，最後都要跟「一次做完」一模一樣"""
    def setUp(self):
        super().setUp(); wr(self.stub, HOOK + S.STUB); self.more = []
        self.run_tr('--retime')                                                  # 記下目前的位置（簽章）
        self.spec['podcast']['main_audio']['offset_s'] = -1.5; self.save()

    def tearDown(self):
        super().tearDown()
        for d in self.more: shutil.rmtree(d, ignore_errors=True)

    def copy(self):
        d = tempfile.mkdtemp(prefix='asr_rt_'); shutil.rmtree(d); shutil.copytree(self.d, d); self.more.append(d); return d

    def go(self, d, *a, **env):
        r = subprocess.run([S.PY, '-I', '-X', 'utf8', self.stub, os.path.join(CORE, 'talk_transcribe_mix.py'), '--project', d] + list(a), capture_output=True, text=True, encoding='utf-8',
                           env=dict(os.environ, STUB_LOG=self.log, EDITDESK_MODELS_DIR=os.path.join(self.d, 'models'), **env))
        return r.returncode, r.stdout + r.stderr

    def snap(self, d):
        out = {}
        for base, _ds, fs in os.walk(d):
            for n in fs:
                rel = os.path.relpath(os.path.join(base, n), d)
                if rel.split(os.sep)[0] in ('talk', 'captions', 'speaker_switch'):
                    with open(os.path.join(base, n), 'rb') as f: out[rel] = re.sub(rb'"t": [0-9.]+', b'"t": 0', f.read()) if n in ('asr_sig.json', 'cuts_shift.json') else f.read()      # hist 記的是平移的時刻
        return out

    def ref(self, *more):
        d = self.copy(); rc, out = self.go(d, '--retime'); self.assertEqual(rc, 0, out)
        for a in more: rc, out = self.go(d, *a); self.assertEqual(rc, 0, out)
        want = self.snap(d); self.assertFalse([k for k in want if k.endswith('.retime') or 'retime_pending' in k], sorted(want)); return want

    def test_interrupted_swap_finishes_once(self):
        want = self.ref(); self.assertAlmostEqual(json.loads(want[os.path.join('talk', 'transcript_mix.json')])[0]['s'], 4.5, places=2)
        for n in (0, 1, 3, 6, 11):
            d = self.copy(); rc, out = self.go(d, '--retime', RT_CRASH_AFTER=str(n)); self.assertEqual(rc, 9, out)      # 換到第 n 個檔時行程死掉
            rc, out = self.go(d, '--retime'); self.assertEqual(rc, 0, out)
            self.assertEqual(self.snap(d), want, '斷在第 %d 個檔：要跟一次做完的一樣（以前已經移過的會再移一次）' % n)
            self.assertIn('retimed=1 cuts_unmoved=1', out, '斷在第 %d 個檔：通知重做字幕的那行不能少' % n)
            rc, out = self.go(d, '--retime'); self.assertNotIn('retimed=1', out); self.assertEqual(self.snap(d), want, '再跑一次不能再移')

    def test_transcript_step_finishes_it_too(self):
        want = self.ref(())                                                      # 一次做完之後再跑逐字稿步驟
        d = self.copy(); rc, out = self.go(d, '--retime', RT_CRASH_AFTER='5'); self.assertEqual(rc, 9, out)
        rc, out = self.go(d); self.assertEqual(rc, 0, out); self.assertIn('retimed=1', out); self.assertEqual(self.snap(d), want); self.assertEqual(self.loads(), 0)

    def test_locked_file_says_so_and_finishes_later(self):
        want = self.ref(); d = self.copy(); rc, out = self.go(d, '--retime', RT_LOCK='transcript_甲.json'); self.assertNotEqual(rc, 0)
        self.assertTrue([l for l in out.splitlines() if l.startswith('⚠') and 'transcript_甲.json' in l], out)        # 對齊那一步的備註看得到是哪個檔
        rc, out = self.go(d, '--retime'); self.assertEqual(rc, 0, out); self.assertEqual(self.snap(d), want)

    def test_edit_in_the_gap_is_kept_aside(self):
        d = self.copy(); rc, out = self.go(d, '--retime', RT_CRASH_AFTER='1'); self.assertEqual(rc, 9, out)
        p = os.path.join(d, 'talk', 'transcript_甲.json'); x = S.jr(p); x[0]['t'] = '空檔裡又改一次'; S.jw(p, x)      # 換檔斷掉之後、下次跑流程之前，在 App 裡又改了字
        rc, out = self.go(d, '--retime'); self.assertEqual(rc, 0, out)
        self.assertTrue([l for l in out.splitlines() if l.startswith('⚠') and 'transcript_甲.json' in l], out)
        self.assertEqual(S.jr(p + '.before_retime')[0]['t'], '空檔裡又改一次'); self.assertAlmostEqual(S.jr(p)[0]['s'], 4.5, places=2)

    def test_origin_not_lost_when_interrupted(self):
        tm = os.path.join(self.T, 'time_map.json'); S.jw(tm, {'segs': [{'t0': 0, 'shift': 1.5}], 'origin': 1.5}); os.utime(tm, (1700000000, 1700000000))
        want = self.ref(); t = json.loads(want[os.path.join('talk', 'time_map.json')]); self.assertNotIn('origin', t); self.assertEqual(t['segs'][0]['shift'], 1.5)
        self.assertEqual([m['src_a'] for m in json.loads(want[os.path.join('talk', 'manual_cuts.json')])], [8.6, 9.1, 9.3, 9.5, 9.7])   # 手動剪口對齊那邊已經移過，這裡不再動
        for n in (1, 2, 6):
            d = self.copy(); rc, out = self.go(d, '--retime', RT_CRASH_AFTER=str(n)); self.assertEqual(rc, 9, out)
            rc, out = self.go(d, '--retime'); self.assertEqual(rc, 0, out); self.assertEqual(self.snap(d), want, '斷在第 %d 個檔（以前原點平移量一讀就清掉，斷了就不見）' % n)
            self.assertEqual(int(os.path.getmtime(os.path.join(d, 'talk', 'time_map.json'))), 1700000000, 'time_map.json 的時間要維持')

    def autosave(self, d, t, *names):
        """照 autosave.js 的樣子：.autosave/<時間>/talk/… 放現在的內容"""
        b = os.path.join(d, '.autosave', time.strftime('%Y%m%d_%H%M%S', time.localtime(t)), 'talk'); os.makedirs(b)
        for n in names: shutil.copy2(os.path.join(d, 'talk', n), os.path.join(b, n))

    def half(self, d, *names):
        for n in names:
            with open(os.path.join(d, 'talk', n), 'w', encoding='utf-8') as f: f.write('[{"s": 4.')

    def test_backup_from_before_the_shift_is_moved_too(self):
        """int77c：逐字稿壞了、換回的自動存檔是影音對齊移時間之前的 → 要換算到現在的位置，不能跟字幕／剪口錯開"""
        N = ('transcript_mix.json', 'transcript_甲.json', 'opening_mix.json'); d = self.copy(); self.autosave(d, time.time() - 100, *N)
        rc, out = self.go(d, '--retime'); self.assertEqual(rc, 0, out); want = {n: S.jr(d, 'talk', n) for n in N}; self.assertEqual([g['s'] for g in want[N[0]]], [4.5, 9.5])
        self.half(d, *N); rc, out = self.go(d); self.assertEqual(rc, 0, out)
        for n in N: self.assertEqual([(g['s'], g['e'], g['t'], g['w']) for g in S.jr(d, 'talk', n)], [(g['s'], g['e'], g['t'], g['w']) for g in want[n]], n)
        self.assertEqual(S.jr(d, 'talk', N[1])[0]['t'], '改過句子'); self.assertEqual(self.loads(), 0, '不用重聽'); self.assertNotIn('retimed=1', out)
        j = S.jr(d, 'project.json'); j['podcast']['main_audio']['offset_s'] = -2.0; S.jw(os.path.join(d, 'project.json'), j)          # 又移一次：還是那份最早的備份，要補兩次的量
        rc, out = self.go(d, '--retime'); self.assertEqual(rc, 0, out); self.half(d, N[0]); rc, out = self.go(d); self.assertEqual(rc, 0, out)
        self.assertEqual([g['s'] for g in S.jr(d, 'talk', N[0])], [5.0, 10.0])

    def test_backup_from_after_the_shift_is_used_as_is(self):
        d = self.copy(); rc, out = self.go(d, '--retime'); self.assertEqual(rc, 0, out)
        self.autosave(d, time.time() + 5, 'transcript_mix.json'); self.half(d, 'transcript_mix.json')
        rc, out = self.go(d); self.assertEqual(rc, 0, out); self.assertEqual([g['s'] for g in S.jr(d, 'talk', 'transcript_mix.json')], [4.5, 9.5]); self.assertEqual(self.loads(), 0)

    def test_backup_from_before_a_relisten_is_not_used(self):
        d = self.copy(); self.autosave(d, time.time() - 100, 'transcript_mix.json'); rc, out = self.go(d, '--force'); self.assertEqual(rc, 0, out); n = self.loads()
        self.half(d, 'transcript_mix.json'); rc, out = self.go(d); self.assertEqual(rc, 0, out)
        self.assertEqual(S.jr(d, 'talk', 'transcript_mix.json')[0]['t'], '重聽出來的句子'); self.assertGreater(self.loads(), n, '重聽前的備份內容不對，要重新聽寫')

    def test_disk_full_while_staging_changes_nothing(self):
        want = self.ref(); d = self.copy(); before = self.snap(d)
        rc, out = self.go(d, '--retime', RT_STAGE_FAIL='4'); self.assertNotEqual(rc, 0); self.assertEqual(self.snap(d), before, '還沒決定要換之前失敗：一個檔都不能動、不留暫存檔')
        self.assertTrue([l for l in out.splitlines() if l.startswith('⚠')], out)
        rc, out = self.go(d, '--retime'); self.assertEqual(rc, 0, out); self.assertEqual(self.snap(d), want)


class Load(unittest.TestCase):
    """core/asr.load：假裝成 Windows、假的 faster_whisper"""
    def setUp(self):
        self.t = tempfile.mkdtemp(); self.made = []
        self.env = mock.patch.dict(os.environ, {'EDITDESK_MODELS_DIR': os.path.join(self.t, 'models'), 'EDITDESK_FAKE_NV_DRIVER': '596.21', 'EDITDESK_FAKE_NV_NAME': 'RTX 5070 Ti', 'PATH': '/nope'})
        self.env.start()
        for k in [k for k in os.environ if k.upper().startswith('CUDA_PATH')]: del os.environ[k]
        nt = types.SimpleNamespace(**{k: getattr(os, k) for k in dir(os) if not k.startswith('__')}); nt.name = 'nt'; nt.add_dll_directory = lambda d: None
        self.ps = [mock.patch.object(asr, 'os', nt), mock.patch.object(asr, '_pip_dirs', lambda: []), mock.patch.object(asr, 'FORCE_CPU', '')]
        for p in self.ps: p.start()
        self.fail = set()                                                    # 哪些裝置載入會丟錯

    def tearDown(self):
        for p in self.ps: p.stop()
        self.env.stop(); shutil.rmtree(self.t, ignore_errors=True)

    def load(self, model='medium', utils=None, plat=None):
        def wm(path, device, compute_type, **k):
            self.made.append((device, path))
            if device in self.fail: raise RuntimeError('boom on ' + device)
            return device
        fw = types.ModuleType('faster_whisper'); fw.WhisperModel = wm; mods = {'faster_whisper': fw}
        if utils: mods['faster_whisper.utils'] = utils
        with contextlib.ExitStack() as st:
            st.enter_context(mock.patch.dict(sys.modules, mods)); st.enter_context(mock.patch.object(ctypes, 'WinDLL', lambda *a, **k: None, create=True))
            if plat: st.enter_context(mock.patch.object(asr.sys, 'platform', plat))
            buf = st.enter_context(contextlib.redirect_stdout(io.StringIO()))
            try: return asr.load({'whisper': {'model': model}})[1], buf.getvalue()
            except Exception as e: return e, buf.getvalue()

    def diag(self):
        with mock.patch.object(ctypes, 'WinDLL', lambda *a, **k: None, create=True): return asr.diagnose({'whisper': {}})

    def test_mid_run_failure_forces_cpu_and_is_remembered_until_clean_run(self):
        self.assertEqual(self.load()[0], 'cuda'); self.made.clear()
        asr.gpu_failed('RuntimeError: CUDA failed with error out of memory', {'whisper': {}})
        self.assertEqual(self.load()[0], 'cpu'); self.assertEqual([d for d, _p in self.made], ['cpu'], '出過錯之後這個行程不再試顯示卡')
        self.assertEqual(asr.LOAD_INFO['reason'], 'load_failed'); self.assertIn('out of memory', asr.LOAD_INFO['error']); self.assertIn('out of memory', asr.CUDA_ERROR)
        r = self.diag(); self.assertEqual((r['device'], r['reason']), ('cpu', 'load_failed')); self.assertIn('out of memory', r['error'])   # 預估改看 CPU
        asr.FORCE_CPU = ''                                                   # 下一次跑（新的行程）：照樣先試顯示卡
        self.assertEqual(self.load()[0], 'cuda'); self.assertEqual(self.diag()['device'], 'cpu', '模型載得起來不代表跑得完：先不清')
        asr.gpu_ok(); self.assertEqual(self.diag()['device'], 'cuda')

    def test_model_that_cannot_load_is_not_blamed_on_gpu(self):
        self.fail = {'cuda', 'cpu'}; e, _out = self.load()
        self.assertIsInstance(e, RuntimeError); self.assertIn('medium', str(e)); self.assertIn('boom on cpu', str(e))
        self.assertFalse(os.path.exists(os.path.join(self.t, 'models', 'cuda_last_error.json')), '以前會留下「顯示卡載入失敗」30 天')
        self.assertEqual(self.diag()['device'], 'cuda')
        self.fail = {'cuda'}; self.assertEqual(self.load()[0], 'cpu'); self.assertEqual(self.diag()['reason'], 'load_failed')    # 真的是顯示卡的問題：照舊記下

    def test_unlisted_model_download_failure_is_plain(self):
        calls = []
        def dl(name, local_files_only=False, **k):
            calls.append(local_files_only)
            if local_files_only: raise OSError('not cached')
            raise ConnectionError('getaddrinfo failed')
        u = types.ModuleType('faster_whisper.utils'); u.download_model = dl
        e, out = self.load('small', utils=u, plat='win32')
        self.assertIsInstance(e, RuntimeError); self.assertIn('small', str(e)); self.assertIn('getaddrinfo', str(e)); self.assertEqual(calls, [True, False])
        self.assertEqual(self.made, [], '下載不到就不用去試顯示卡'); self.assertFalse(os.path.exists(os.path.join(self.t, 'models', 'cuda_last_error.json')))
        u.download_model = lambda name, local_files_only=False, **k: '/cache/' + name
        self.assertEqual(self.load('small', utils=u, plat='win32')[0], 'cuda'); self.assertEqual(self.made[-1], ('cuda', '/cache/small'))

    def test_toolkit_found_at_default_install_dir(self):
        base = os.path.join(self.t, 'pf', 'NVIDIA GPU Computing Toolkit', 'CUDA'); want = []
        for v, dll in (('v12.4', 'cublas64_12.dll'), ('v12.10', 'cublas64_12.dll'), ('v13.0', 'cublas64_13.dll'), ('v12.1', None)):
            os.makedirs(os.path.join(base, v, 'bin'))
            if dll: wb(os.path.join(base, v, 'bin', dll), b'')
        env = {'ProgramFiles': os.path.join(self.t, 'pf')}
        self.assertEqual(asr.toolkit_dirs(env), [os.path.join(base, 'v12.10', 'bin'), os.path.join(base, 'v12.4', 'bin')])       # App 開著時才裝的 Toolkit：環境變數還沒有
        wb(os.path.join(self.t, 'e', 'bin', 'cublas64_12.dll'), b'')
        self.assertEqual(asr.toolkit_dirs(dict(env, CUDA_PATH=os.path.join(self.t, 'e')))[0], os.path.join(self.t, 'e', 'bin'))    # 環境變數指定的優先


    def test_rtx50_prefers_new_toolkit_over_downloaded_pack(self):
        """5070 Ti：系統有 CUDA 12.8 以上的 Toolkit＝用它（NVIDIA：50 系 12.8 起才原生支援），不被〔下載 CUDA 加速〕的 12.4 蓋過去；其他顯示卡順序照舊"""
        pack = os.path.join(self.t, 'pack'); wb(os.path.join(pack, 'cublas64_12.dll'), b'')
        base = os.path.join(self.t, 'pf', 'NVIDIA GPU Computing Toolkit', 'CUDA'); new = os.path.join(base, 'v12.9', 'bin')
        wb(os.path.join(new, 'cublas64_12.dll'), b''); wb(os.path.join(base, 'v12.4', 'bin', 'cublas64_12.dll'), b'')
        def dirs(w=None):
            got = []
            with mock.patch.object(asr, '_add_dir', got.append): asr._cuda_dll_dirs(w or {})
            return got
        with mock.patch.object(asr, '_download_dir', lambda: pack), mock.patch.dict(os.environ, {'ProgramFiles': os.path.join(self.t, 'pf')}):
            self.assertEqual(asr._cublas_where({}), (os.path.join(new, 'cublas64_12.dll'), 'toolkit')); self.assertEqual(dirs(), [pack, new])   # 最後加的排在搜尋路徑最前面
            self.assertEqual(asr._cublas_where({'dll_dir': pack})[1], 'dll_dir'); self.assertEqual(dirs({'dll_dir': pack}), [pack])           # tools.json 明確指定的不動
            with mock.patch.dict(os.environ, {'EDITDESK_FAKE_NV_NAME': 'NVIDIA GeForce RTX 4060 Ti'}):
                self.assertEqual(asr._cublas_where({})[1], 'download'); self.assertEqual(dirs(), [pack])
            shutil.rmtree(os.path.join(base, 'v12.9'))                           # 只有 12.4 的 Toolkit：不夠新，照舊用下載包
            self.assertEqual(asr._cublas_where({})[1], 'download'); self.assertEqual(dirs(), [pack])
        other = os.path.join(self.t, 'cuda', 'bin'); wb(os.path.join(other, 'cublas64_12.dll'), b''); wr(os.path.join(self.t, 'cuda', 'version.json'), '{"cuda": {"version": "12.8.1"}}')
        self.assertEqual(asr._toolkit_minor(other), 8); self.assertEqual(asr._toolkit_minor(os.path.join(self.t, 'nope', 'bin')), -1)   # 裝在別的資料夾：看 version.json
        with mock.patch.dict(os.environ, {'CUDA_PATH': os.path.join(self.t, 'cuda')}): self.assertEqual(asr._toolkit_first(), other)


class QwenEmpty(unittest.TestCase):
    """Mac 的 Qwen 路線（test_asr_fast 的假 mlx 模型）：開始時間比聲音還長＝沒有聲音可聽，不把空的聲音送進模型，並提醒逐字稿是空的"""
    setUpClass = classmethod(lambda cls: FQ.T.setUpClass.__func__(cls)); tearDownClass = classmethod(lambda cls: FQ.T.tearDownClass.__func__(cls))
    proj, run_tx = FQ.T.proj, FQ.T.run_tx

    def late(self, name, tracks):
        d = self.proj(name); p = os.path.join(d, 'project.json'); spec = json.loads(rd(p)); spec['podcast']['start_s'] = 500.0     # 聲音只有 215 秒
        if not tracks: spec['podcast']['speakers'] = []
        wr(p, json.dumps(spec, ensure_ascii=False)); out, ev = self.run_tx(d)
        self.assertFalse([e for e in ev if e[0] in ('one', 'batch', 'align')], ev)
        self.assertEqual(json.loads(rd(os.path.join(d, 'talk', 'transcript_mix.json'))), []); self.assertTrue([l for l in out.splitlines() if l.startswith('⚠')], out)

    def test_start_past_the_end_with_tracks(self): self.late('late_t', True)

    def test_start_past_the_end_without_tracks(self): self.late('late_n', False)      # 沒有分軌＝開頭增益段照跑：那幾個視窗也是空的


class Models(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(); self.root = os.path.join(self.t, 'models'); self.hf = os.path.join(self.t, 'hf')
        sha = lambda b: hashlib.sha256(b).hexdigest()
        self.mf = {'w': {'kind': 'whisper-ct2', 'repo': 'x/w', 'hf_cache': 'x/w', 'license': 'MIT', 'min_mem_gb': 4,
                         'files': [{'name': 'model.bin', 'size': 6, 'sha256': sha(b'weight'), 'urls': ['http://a/1', 'http://b/1']}, {'name': 'config.json', 'size': 2, 'sha256': sha(b'{}'), 'urls': ['http://a/2', 'http://b/2']}]}}
        self.env = mock.patch.dict(os.environ, {'HF_HUB_CACHE': self.hf, 'EDITDESK_MODELS_DIR': self.root}); self.env.start()

    def tearDown(self): self.env.stop(); shutil.rmtree(self.t, ignore_errors=True)

    def put(self, d, name, data): return wb(os.path.join(d, name), data)

    def test_repair_removes_corrupt_files_only(self):
        d = os.path.join(self.root, 'w'); bad = self.put(d, 'model.bin', b'weighX'); ok = self.put(d, 'config.json', b'{}')         # 大小對、內容壞
        self.assertEqual(model_dl.repair('x/w', printer=lambda m: None, manifest=self.mf, root=self.root), ['model.bin'])
        self.assertFalse(os.path.exists(bad)); self.assertTrue(os.path.exists(ok))
        self.assertIsNone(model_dl.single_dir('w', self.mf, self.root, verify=True))            # 之後 ensure_dir_for_repo 會重新下載
        self.put(d, 'model.bin', b'weight'); self.assertEqual(model_dl.repair('x/w', printer=lambda m: None, manifest=self.mf, root=self.root), [])
        self.assertEqual(model_dl.repair('no/such', manifest=self.mf, root=self.root), [])

    def test_repair_drops_corrupt_legacy_registration(self):
        snap = os.path.join(self.hf, 'models--x--w', 'snapshots', 'r1'); p = self.put(snap, 'model.bin', b'weight'); self.put(snap, 'config.json', b'{}')
        self.assertEqual(model_dl.single_dir('w', self.mf, self.root, verify=True), snap)       # 雜湊對過、登記
        st = os.stat(p); wb(p, b'weighX'); os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))     # 之後壞掉（大小、時間都沒變）
        self.assertEqual(model_dl.single_dir('w', self.mf, self.root, verify=True), snap, '登記還在：照舊當成好的')
        self.assertEqual(model_dl.repair('x/w', printer=lambda m: None, manifest=self.mf, root=self.root), ['model.bin'])
        self.assertTrue(os.path.exists(p), '不是我們的檔，不刪'); self.assertIsNone(model_dl.single_dir('w', self.mf, self.root, verify=True))

    def test_load_redownloads_corrupt_model(self):
        """asr.load：CPU 也載不起來 → 驗模型檔 → 壞的重新下載再載一次；而且不記成顯示卡失敗"""
        d = os.path.join(self.root, 'w'); self.put(d, 'model.bin', b'weighX'); self.put(d, 'config.json', b'{}'); made = []
        def wm(path, device, compute_type, **k):
            made.append(device)
            with open(os.path.join(path, 'model.bin'), 'rb') as f: data = f.read()
            if data != b'weight': raise RuntimeError('Unsupported model binary version')
            return device
        def ensure(repo, **k):
            if not os.path.exists(os.path.join(d, 'model.bin')): self.put(d, 'model.bin', b'weight'); made.append('download')
            return d
        fw = types.ModuleType('faster_whisper'); fw.WhisperModel = wm
        nt = types.SimpleNamespace(**{k: getattr(os, k) for k in dir(os) if not k.startswith('__')}); nt.name = 'nt'; nt.add_dll_directory = lambda x: None
        with contextlib.ExitStack() as st:
            for p in (mock.patch.dict(sys.modules, {'faster_whisper': fw}), mock.patch.object(ctypes, 'WinDLL', lambda *a, **k: None, create=True), mock.patch.object(asr, 'os', nt),
                      mock.patch.object(asr.sys, 'platform', 'win32'), mock.patch.object(asr, '_pip_dirs', lambda: []), mock.patch.object(asr, 'FORCE_CPU', ''), mock.patch.object(asr, 'FW_REPO', {'tiny-test': 'x/w'}),
                      mock.patch.object(model_dl, 'load_manifest', lambda path=None: self.mf), mock.patch.object(model_dl, 'ensure_dir_for_repo', ensure),
                      mock.patch.dict(os.environ, {'EDITDESK_FAKE_NV_DRIVER': '596.21', 'EDITDESK_FAKE_NV_NAME': 'RTX 4060 Ti'}), contextlib.redirect_stdout(io.StringIO())): st.enter_context(p)
            self.assertEqual(asr.load({'whisper': {}}, 'tiny-test')[1], 'cpu')
        self.assertEqual(made, ['cuda', 'cpu', 'download', 'cpu']); self.assertFalse(os.path.exists(os.path.join(self.root, 'cuda_last_error.json')))

    def fetches(self, result):
        n = []
        def fetch(curl, url, part, total, ev, cancel, tick=0.25): n.append(url); return result(url, part)
        return n, [mock.patch.object(model_dl, '_fetch', fetch), mock.patch.object(model_dl, '_curl', lambda: 'curl')]

    def test_offline_stops_after_first_file(self):
        n, ps = self.fetches(lambda url, part: ('retry', 'curl: (28) Connection timed out'))
        with ps[0], ps[1]: r = model_dl.ensure_files('w', self.mf['w']['files'], os.path.join(self.root, 'w'), attempts=2, retry_delay=0)
        self.assertFalse(r['ok']); self.assertEqual(len(r['errors']), 1, '以前每個檔都各等一輪'); self.assertEqual(len(n), 4); self.assertTrue(r['errors'][0]['offline'])

    def test_refused_file_does_not_stop_the_rest(self):
        def res(url, part):
            if url.endswith('/1'): return ('next', 'HTTP 404')
            wb(part, b'{}'); return ('ok', '')
        n, ps = self.fetches(res)
        with ps[0], ps[1]: r = model_dl.ensure_files('w', self.mf['w']['files'], os.path.join(self.root, 'w'), attempts=2, retry_delay=0)
        self.assertEqual([e['file'] for e in r['errors']], ['model.bin']); self.assertFalse(r['errors'][0]['offline']); self.assertIn('config.json', r['files'])   # 單一檔 404：其他檔照下

    def test_disk_filling_up_mid_download_is_not_called_a_network_problem(self):
        """下載到一半磁碟滿了（curl 結束碼 23）：以前重試 5 次、換來源、每個檔各來一輪，最後說「連不到下載站」"""
        curl = os.path.join(self.t, 'curl.cmd' if os.name == 'nt' else 'curl')
        wr(curl, '@echo off\r\necho curl: ^(23^) Failure writing output to destination 1>&2\r\n<nul set /p=000\r\nexit 23\r\n' if os.name == 'nt' else '#!/bin/sh\necho "curl: (23) Failure writing output to destination" >&2\nprintf 000\nexit 23\n'); os.chmod(curl, 0o755)
        d = os.path.join(self.root, 'w'); os.makedirs(d); n = []
        self.assertEqual(model_dl._fetch(curl, 'http://a/1', os.path.join(d, 'model.bin.part'), 6, lambda *a: None, None, tick=0.01)[0], 'disk')
        real = model_dl._fetch
        def fetch(c, url, *a, **k): n.append(url); return real(curl, url, *a, **k)
        with mock.patch.object(model_dl, '_fetch', fetch), mock.patch.object(model_dl, '_curl', lambda: curl):
            r = model_dl.ensure_files('w', self.mf['w']['files'], d, attempts=3, retry_delay=0, tick=0.01)
        e = r['errors']; self.assertEqual(len(n), 1, n); self.assertEqual([x['code'] for x in e], ['disk_write']); self.assertNotIn('連不到', e[0]['detail']); self.assertIn(d, e[0]['detail'])

    def test_disk_full_says_gb_and_where(self):
        with mock.patch.object(model_dl, 'disk_free', lambda p: 1 << 20):
            r = model_dl.ensure_files('w', self.mf['w']['files'], os.path.join(self.root, 'w'))
        self.assertIn('GB', r['errors'][0]['detail']); self.assertIn(os.path.join(self.root, 'w'), r['errors'][0]['detail']); self.assertNotIn('bytes', r['errors'][0]['detail'])


class Probe(unittest.TestCase):
    """desktop/main.js asrProbe：探測失敗後先等一下再重問（任務列每 2 秒會經過這裡；以前每次都再開一個 Python）"""
    def run_js(self, script):
        src = rd(os.path.join(ROOT, 'desktop', 'main.js'))
        fn = re.search(r'/\* asr-probe：.*?/\* asr-probe end \*/', src, re.S).group(0)
        pre = ("let spawns=0,reply=null,NOW=1000;const TOOLS={whisper:{python:'py'}},WINP=true,MAC=false,TEST_MODE=false,ZONE='/z',SETUP={CUDA_MIN_DRIVER:'551.61'},home=x=>x,path=require('path'),log=()=>{};"
               "const process={env:{}};const Date_now=()=>NOW;const require_cp={execFile:(a,b,c,cb)=>{spawns++;const r=reply;setImmediate(()=>cb(r.err,r.out));}};")
        code = '(function(){' + pre + fn.replace("require('child_process')", 'require_cp').replace('Date.now()', 'Date_now()') + script + '})()'
        return json.loads(subprocess.run(['node', '-e', code], capture_output=True, text=True, encoding='utf-8', check=True).stdout)

    def test_failed_probe_backs_off(self):
        r = self.run_js("(async()=>{reply={err:new Error('timeout'),out:''};const out=[];"
                        "for(let i=0;i<5;i++){await asrProbe();NOW+=2000;}out.push(spawns);"                      # 2 秒一次、連問 5 次：只開一次
                        "NOW+=60000;await asrProbe();out.push(spawns);"                                           # 過了等待時間：再問一次
                        "reply={err:null,out:JSON.stringify({device:'cuda',nvidia:true})};NOW+=60000;await asrProbe();await asrProbe();out.push(spawns,ASRP.diag.device,ASRP.noCuda);"
                        "console.log(JSON.stringify(out))})()")
        self.assertEqual(r, [1, 2, 3, 'cuda', False])

    def test_explicit_reprobe_is_not_delayed(self):
        r = self.run_js("(async()=>{reply={err:new Error('boom'),out:''};await asrProbe();NOW+=2000;"
                        "reply={err:null,out:JSON.stringify({device:'cpu',nvidia:true})};ASRP.p=null;await asrProbe();"        # 下載完 CUDA、逐字稿跑完：馬上重問
                        "console.log(JSON.stringify([spawns,ASRP.diag.device,ASRP.noCuda]))})()")
        self.assertEqual(r, [2, 'cpu', True])

    def test_guess_sees_toolkit_at_default_dir(self):
        src = rd(os.path.join(ROOT, 'desktop', 'main.js'))
        fn = re.search(r'/\* asr-guess：.*?/\* asr-guess end \*/', src, re.S).group(0)
        def guess(files, env='{}'):
            code = fn + ("const F=new Set(%s);console.log(JSON.stringify(asrGuess({mac:false,win:true,path:require('path').win32,env:%s,exists:f=>F.has(f),python:'C:\\\\a\\\\venv\\\\Scripts\\\\python.exe',dirs:['']})))" % (json.dumps(files), env))
            return json.loads(subprocess.run(['node', '-e', code], capture_output=True, text=True, encoding='utf-8', check=True).stdout)
        nv, py = 'C:\\Windows\\System32\\nvcuda.dll', 'C:\\a\\venv\\Scripts\\python.exe'
        self.assertEqual(guess([nv, py]), 'cpu')
        self.assertEqual(guess([nv, py, 'C:\\Program Files\\NVIDIA GPU Computing Toolkit\\CUDA\\v12.9\\bin\\cublas64_12.dll']), 'cuda')
        self.assertEqual(guess([nv, py, 'D:\\PF\\NVIDIA GPU Computing Toolkit\\CUDA\\v12.4\\bin\\cublas64_12.dll'], '{"ProgramFiles":"D:\\\\PF"}'), 'cuda')
        self.assertEqual(guess([nv, py, 'C:\\Program Files\\NVIDIA GPU Computing Toolkit\\CUDA\\v13.0\\bin\\cublas64_13.dll']), 'cpu')


if __name__ == '__main__':
    unittest.main(verbosity=1)
