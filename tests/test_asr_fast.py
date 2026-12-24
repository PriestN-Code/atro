"""快速辨識（asrfast，2026-12-07；實驗功能 exp_asr_fast，預設關）單元測試：
開關語意（Python／JS 同一套）、關著時逐字稿輸出跟 HEAD 版逐位元相同、開著時走小顆模型＋60 秒一段＋一批一批辨識、
批次結果有重複迴圈／寫到上限＝那段單獨重跑、批次出錯＝退回一段一段、跟台語句子提示同時開的順序、續跑紀錄不混用。
python -I -X utf8 tests/test_asr_fast.py      （不需要語音模型：mlx／mlx-audio 用假模組，真的跑 core/talk_transcribe_mix.py；要 ffmpeg）"""
import json, os, shutil, subprocess, sys, tempfile, textwrap, unittest, warnings
warnings.simplefilter('ignore', ResourceWarning)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE = os.path.join(ROOT, 'core')
sys.path.insert(0, CORE)
import common

# ---- 假的 mlx／mlx-audio：文字由音訊內容決定（同一段音訊，一段一段跑與一批一批跑寫出一樣的字），事件記到 FAKE_LOG ----
FAKE = {
    'mlx/__init__.py': '',
    'mlx/core.py': 'def set_cache_limit(n): pass\ndef clear_cache(): pass\n',
    'mlx_audio/__init__.py': '', 'mlx_audio/lm/__init__.py': '',
    'mlx_audio/lm/sample_utils.py': 'def make_sampler(*a, **k): return None\n',
    'mlx_audio/stt/models/__init__.py': '', 'mlx_audio/stt/models/qwen3_asr/__init__.py': '',
    'mlx_audio/stt/models/qwen3_asr/qwen3_asr.py': textwrap.dedent('''
        def split_audio_into_chunks(audio, sr, chunk_duration=1200.0, min_chunk_duration=1.0):
            n = int(chunk_duration * sr); return [(audio[i:i + n], i / sr) for i in range(0, len(audio), n) if len(audio[i:i + n]) > sr * 0.5]
        '''),
    'mlx_audio/stt/models/qwen3_asr/qwen3_forced_aligner.py': textwrap.dedent('''
        class ForceAlignProcessor:
            def clean_token(self, t): return ''.join(c for c in t if c.isalnum())
            def is_cjk_char(self, c): return '\\u4e00' <= c <= '\\u9fff'
            def is_kept_char(self, c): return c.isalnum()
        '''),
    'mlx_audio/stt/__init__.py': textwrap.dedent('''
        import json, os
        from types import SimpleNamespace as NS
        POOL = '我們今天來聊這個節目其實很好玩你覺得呢對啊大家好歡迎收聽'
        def ev(*a):
            with open(os.environ['FAKE_LOG'], 'a', encoding='utf-8') as f: f.write(json.dumps(a, ensure_ascii=False) + '\\n')
        def text_of(audio):
            n = max(1, int(len(audio) / 16000 * 2)); s = int(abs(float(audio[::997].sum())) * 1000)
            out = ''
            for i in range(n): out += POOL[(s + i * 7) % len(POOL)] + ('，' if i % 9 == 8 else '')
            return out + '。'
        class ASR:
            def __init__(self, path): self.path = path
            def generate(self, audio, language=None, max_tokens=8192, repetition_penalty=None, **k):
                ev('one', self.path, round(len(audio) / 16000, 1), repetition_penalty); return NS(text=text_of(audio))
            def extract_language(self, t): return 'Chinese', t
            def _generate_chunks_batched(self, chunks, max_tokens, sampler, logits_processors, language, system_prompt, batch_size, verbose):
                ev('batch', self.path, [round(len(a) / 16000, 1) for a, _o in chunks], batch_size, max_tokens)
                if os.environ.get('FAKE_BATCH_FAIL'): raise RuntimeError('假的批次失敗')
                texts = [text_of(a) for a, _o in chunks]; gen = [len(t) for t in texts]
                loop = int(os.environ.get('FAKE_LOOP', '0'))
                if loop and 0 < loop <= len(texts): texts[loop - 1] = '對' * 300
                cap = int(os.environ.get('FAKE_CAP', '0'))
                if cap and 0 < cap <= len(texts): gen[cap - 1] = 10 ** 6
                return texts, gen, [0] * len(chunks), [True] * len(chunks)
        class Aligner:
            def __init__(self, path): self.path = path
            def generate(self, audio, text='', language=None):
                if os.environ.get('FAKE_CRASH'): os._exit(3)          # 模擬辨識完、對齊時被關掉（續跑紀錄留著）
                ev('align', self.path, round(len(audio) / 16000, 1)); toks = text.split(' '); d = len(audio) / 16000 / max(1, len(toks))
                return [NS(start_time=round(i * d, 3), end_time=round(i * d + d * 0.8, 3)) for i in range(len(toks))]
        def load(path):
            ev('load', path); return Aligner(path) if 'Aligner' in path else ASR(path)
        '''),
}

WRAP = textwrap.dedent('''
    import json, os, runpy, sys
    core, fake = sys.argv[1], sys.argv[2]
    sys.path.insert(0, fake); sys.path.insert(0, core)
    import asr_qwen
    asr_qwen.ensure = lambda repo: repo                      # 不下載：路徑＝repo 名
    asr_qwen.available = lambda: (True, '')
    if hasattr(asr_qwen, 'fast_available') and not os.environ.get('FAKE_WIN'): asr_qwen.fast_available = lambda: (True, '')
    if os.environ.get('FAKE_WIN') and hasattr(asr_qwen, 'fast_available'): asr_qwen.sys = type('S', (), {'platform': 'win32'})
    if os.environ.get('FAKE_BS') and hasattr(asr_qwen, 'FAST_BATCH'): asr_qwen.FAST_BATCH = int(os.environ['FAKE_BS'])
    try:
        import tw_hint
        def _tw(proj, ff, mix, a0, end, own, printer=print):
            with open(os.environ['FAKE_LOG'], 'a', encoding='utf-8') as f: f.write(json.dumps(['tw', sum(len(v) for v in own.values())]) + '\\n')
        tw_hint.run_after_transcript = _tw
    except ImportError: pass
    sys.argv = [os.path.join(core, 'talk_transcribe_mix.py')] + sys.argv[3:]
    runpy.run_path(sys.argv[0], run_name='__main__')
    ''')


def tone(path, spans, total, ff):
    """spans＝[(起, 止, 頻率)]：那段有聲（正弦＋一點雜音），其他靜音。"""
    expr = '+'.join("between(t,%g,%g)*0.3*sin(2*PI*%g*t)" % (a, b, f) for a, b, f in spans)
    subprocess.run([ff, '-v', 'error', '-y', '-f', 'lavfi', '-i', "aevalsrc='%s':s=48000:d=%g" % (expr, total), '-ac', '1', path], check=True)


class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ff = common.load_tools().get('ffmpeg', 'ffmpeg')
        if not shutil.which(cls.ff) and not os.path.exists(cls.ff): raise unittest.SkipTest('沒有 ffmpeg')
        cls.tmp = tempfile.mkdtemp(prefix='asrfast_'); cls.fake = os.path.join(cls.tmp, 'fake'); cls.src = os.path.join(cls.tmp, 'src')
        for k, v in FAKE.items():
            p = os.path.join(cls.fake, k); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, 'w', encoding='utf-8').write(v)
        open(os.path.join(cls.tmp, 'wrap.py'), 'w', encoding='utf-8').write(WRAP)
        os.makedirs(cls.src)
        tone(os.path.join(cls.src, 'a.wav'), [(1, 75, 220), (150, 200, 230)], 215, cls.ff)
        tone(os.path.join(cls.src, 'b.wav'), [(80, 145, 330), (205, 212, 340)], 215, cls.ff)
        subprocess.run([cls.ff, '-v', 'error', '-y', '-i', os.path.join(cls.src, 'a.wav'), '-i', os.path.join(cls.src, 'b.wav'), '-filter_complex', 'amix=inputs=2:normalize=0', os.path.join(cls.src, 'mix.wav')], check=True)
        cls.head = os.path.join(cls.tmp, 'head')                  # HEAD 版（改之前）的 core＋tools.json
        arc = subprocess.run(['git', '-C', ROOT, 'archive', os.environ.get('ASRFAST_BASE', 'HEAD'), 'core', 'locales', 'runtime/pylib', 'tools.json'], capture_output=True)
        if arc.returncode: cls.head = None
        else: os.makedirs(cls.head); subprocess.run(['tar', '-x', '-C', cls.head], input=arc.stdout, check=True)

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, ignore_errors=True)

    def proj(self, name):
        d = os.path.join(self.tmp, name); shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
        S = self.src
        json.dump({'name': name, 'language': 'zh', 'talk': {'transcript': {'engine': 'qwen'}}, 'podcast': {'start_s': 0.0, 'main_audio': {'file': os.path.join(S, 'mix.wav')},
                   'speakers': [{'name': '甲', 'audio': {'file': os.path.join(S, 'a.wav')}}, {'name': '乙', 'audio': {'file': os.path.join(S, 'b.wav')}}]}},
                  open(os.path.join(d, 'project.json'), 'w', encoding='utf-8'), ensure_ascii=False)
        json.dump({'params': {}, 'modules': {}, 'stages': {}, 'features': {}}, open(os.path.join(d, 'logic.json'), 'w', encoding='utf-8'))
        return d

    def run_tx(self, d, core=CORE, fast='0', tw='0', extra=(), rc=0, **env):
        log = os.path.join(d, 'fake.log')
        if os.path.exists(log): os.remove(log)
        e = dict(os.environ, EDITDESK_MODELS_DIR=os.path.join(self.tmp, 'models'), EDITDESK_ASR_FAST=fast, EDITDESK_TW_HINT=tw, FAKE_LOG=log, PYTHONIOENCODING='utf-8'); e.update(env)
        for k in ('FAKE_LOOP', 'FAKE_CAP', 'FAKE_BATCH_FAIL', 'FAKE_BS', 'FAKE_WIN', 'FAKE_CRASH'):
            if k not in env: e.pop(k, None)
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(self.tmp, 'wrap.py'), core, self.fake, '--project', d] + list(extra), capture_output=True, text=True, encoding='utf-8', env=e)
        self.assertEqual(r.returncode, rc, r.stdout[-2000:] + r.stderr[-3000:])
        ev = [json.loads(x) for x in open(log, encoding='utf-8')] if os.path.exists(log) else []
        return r.stdout, ev

    def outputs(self, d):
        T_ = os.path.join(d, 'talk')
        return {f: open(os.path.join(T_, f), 'rb').read() for f in sorted(os.listdir(T_)) if f.startswith(('transcript_', 'opening_')) and f.endswith('.json')}

    # ---- 開關語意 ----
    def test_flag_semantics(self):
        env = os.environ.pop('EDITDESK_ASR_FAST', None); saved = common.app_settings
        try:
            common.app_settings = lambda: {}; self.assertFalse(common.exp_asr_fast())
            common.app_settings = lambda: {'exp_asr_fast': 'true'}; self.assertFalse(common.exp_asr_fast())   # 只有 True 才算開
            common.app_settings = lambda: {'exp_asr_fast': True}; self.assertTrue(common.exp_asr_fast())
            os.environ['EDITDESK_ASR_FAST'] = '0'; self.assertFalse(common.exp_asr_fast())                  # 環境變數蓋過設定檔
            common.app_settings = lambda: {}; os.environ['EDITDESK_ASR_FAST'] = '1'; self.assertTrue(common.exp_asr_fast())
        finally:
            common.app_settings = saved; os.environ.pop('EDITDESK_ASR_FAST', None)
            if env is not None: os.environ['EDITDESK_ASR_FAST'] = env
        js = textwrap.dedent('''
            const X = require(process.argv[1]); const a = (c, m) => { if (!c) { console.error(m); process.exit(1); } };
            a(X.KEYS.fast === 'exp_asr_fast', 'key'); a(!X.asrFast({}, {}).on, 'default off'); a(!X.asrFast({}, { exp_asr_fast: 'true' }).on, 'only true');
            a(X.asrFast({}, { exp_asr_fast: true }).on, 'setting on'); a(!X.asrFast({ EDITDESK_ASR_FAST: '0' }, { exp_asr_fast: true }).on, 'env wins');
            const S = {}; X.setFlag(S, 'fast', true); a(S.exp_asr_fast === true, 'set'); X.setFlag(S, 'fast', false); a(!('exp_asr_fast' in S), 'unset');
            const st = X.state({ EDITDESK_ASR_FAST: '1' }, {}, true); a(st.fast && st.fast.env && st.fast.active && !st.fast.on, 'state');
            ''')
        node = shutil.which('node')
        if node:
            r = subprocess.run([node, '-e', js, os.path.join(ROOT, 'desktop', 'expflags.js')], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_strings_three_languages(self):
        for lc in ('zh-TW', 'en', 'ja'):
            L = json.load(open(os.path.join(ROOT, 'locales', lc + '.json'), encoding='utf-8'))
            for k in ('title', 'note', 'help', 'connOn', 'connOff', 'winLater'): self.assertTrue(L.get('settings.exp.fast.' + k), (lc, k))
            self.assertTrue(L.get('model.qwen3_asr_fast'), lc)
            self.assertNotIn('@', L['settings.exp.fast.help'], lc)                                       # 量測數字已經填上
        M = json.load(open(os.path.join(CORE, 'models.json'), encoding='utf-8'))['models']['qwen3-asr-0.6b']
        import asr_qwen
        self.assertEqual(M['repo'], asr_qwen.FAST_REPO); self.assertTrue(all(len(f['sha256']) == 64 for f in M['files']))

    # ---- 關著：輸出跟 HEAD 版逐位元相同 ----
    def test_off_identical_to_head(self):
        if not self.head: self.skipTest('沒有 git HEAD')
        outs, evs = [], []
        for core in (os.path.join(self.head, 'core'), CORE):
            d = self.proj('same'); out, ev = self.run_tx(d, core=core, fast='0'); outs.append(self.outputs(d)); evs.append(ev)
        self.assertTrue(outs[0] and 'transcript_mix.json' in outs[0], outs[0].keys())
        self.assertEqual(outs[0], outs[1])
        self.assertEqual(evs[0], evs[1])                                                                 # 載入的模型、送辨識的段（一段一段）完全一樣
        self.assertFalse(any(e[0] == 'batch' for e in evs[1])); self.assertNotIn('ASR-0.6B', json.dumps(evs[1]))
        d = self.proj('same_ranges'); json.dump([[10.0, 70.0], [150.0, 190.0]], open(os.path.join(d, 'r.json'), 'w'))
        o2 = []
        for core in (os.path.join(self.head, 'core'), CORE):                                             # 只聽寫部分範圍那條路（字幕版面、接新段落）
            self.run_tx(d, core=core, fast='0', extra=['--ranges', os.path.join(d, 'r.json'), '--out', os.path.join(d, 'r_out.json')]); o2.append(open(os.path.join(d, 'r_out.json'), 'rb').read())
        self.assertEqual(o2[0], o2[1])

    # ---- 開著：小顆模型、60 秒一段、一批一批 ----
    def test_fast_path(self):
        d = self.proj('fast'); out, ev = self.run_tx(d, fast='1', FAKE_BS='2')
        loads = [e[1] for e in ev if e[0] == 'load']
        self.assertEqual(loads[0], 'mlx-community/Qwen3-ASR-0.6B-bf16'); self.assertNotIn('mlx-community/Qwen3-ASR-1.7B-bf16', loads)
        bt = [e for e in ev if e[0] == 'batch']
        self.assertTrue(bt); self.assertTrue(all(len(e[2]) <= 2 and max(e[2]) <= 60.5 for e in bt), bt)   # 每段 ≤60 秒、每批 ≤ FAST_BATCH
        self.assertFalse(any(e[0] == 'one' for e in ev))                                                  # 沒有問題的段不單獨重跑
        self.assertIn('快速（0.6B）', out)
        mix = json.load(open(os.path.join(d, 'talk', 'transcript_mix.json'), encoding='utf-8'))
        self.assertTrue(mix and all(g['w'] for g in mix))
        self.assertTrue(all(mix[i]['s'] <= mix[i + 1]['s'] for i in range(len(mix) - 1)))
        self.assertFalse(os.path.exists(os.path.join(d, 'talk', 'asr_resume.json')))
        n = len([l for l in out.splitlines() if l.startswith('辨識 ') and '段（到' in l]); self.assertEqual(n, len(bt))   # 每批一行進度（main.js 照樣解析）
        # 同一份音訊、一段一段跑（批次失敗的退路）寫出一樣的字
        d2 = self.proj('fast_fail'); out2, ev2 = self.run_tx(d2, fast='1', FAKE_BS='2', FAKE_BATCH_FAIL='1')
        self.assertIn('一起辨識失敗', out2); self.assertTrue(any(e[0] == 'one' for e in ev2))
        self.assertEqual(self.outputs(d), self.outputs(d2))

    def test_fast_rerun_loop_and_cap(self):
        d = self.proj('loop'); out, ev = self.run_tx(d, fast='1', FAKE_LOOP='2')
        self.assertIn('第 2 段單獨重新辨識（重複迴圈）', out); self.assertIn('有重複迴圈', out)
        one = [e for e in ev if e[0] == 'one']; self.assertEqual(len(one), 1)                             # 只有那段單獨重跑（假模型單獨跑沒有迴圈＝不用加懲罰）
        txt = ''.join(g['t'] for g in json.load(open(os.path.join(d, 'talk', 'transcript_mix.json'), encoding='utf-8')))
        self.assertNotIn('對對對對', txt)
        d2 = self.proj('fast_ok'); self.run_tx(d2, fast='1'); self.assertEqual(self.outputs(d), self.outputs(d2))
        d3 = self.proj('cap'); out3, ev3 = self.run_tx(d3, fast='1', FAKE_CAP='1')
        self.assertIn('第 1 段單獨重新辨識（寫到字數上限）', out3); self.assertEqual(len([e for e in ev3 if e[0] == 'one']), 1)
        self.assertEqual(self.outputs(d3), self.outputs(d2))

    # ---- 只聽寫部分範圍（字幕版面）也走快速 ----
    def test_fast_ranges(self):
        d = self.proj('franges'); json.dump([[10.0, 140.0], [150.0, 190.0]], open(os.path.join(d, 'r.json'), 'w'))
        out, ev = self.run_tx(d, fast='1', FAKE_BS='2', extra=['--ranges', os.path.join(d, 'r.json'), '--out', os.path.join(d, 'r_out.json')])
        self.assertTrue(any(e[0] == 'batch' for e in ev)); self.assertEqual([l for l in out.splitlines() if l.startswith('@asr')], ['@asr 1 2', '@asr 2 2'])
        res = json.load(open(os.path.join(d, 'r_out.json'), encoding='utf-8'))
        self.assertTrue(res and all(10.0 <= g['s'] and g['e'] <= 190.5 for g in res))

    # ---- 跟台語句子提示同時開：先出快速逐字稿（模型都釋放）→ 台語提示接著跑 ----
    def test_with_tw_hint(self):
        d = self.proj('tw'); out, ev = self.run_tx(d, fast='1', tw='1')
        kinds = [e[0] for e in ev]
        self.assertIn('tw', kinds); self.assertEqual(kinds[-1], 'tw')
        self.assertLess(max(i for i, k in enumerate(kinds) if k in ('batch', 'align')), kinds.index('tw'))
        mix = json.load(open(os.path.join(d, 'talk', 'transcript_mix.json'), encoding='utf-8'))
        self.assertEqual(ev[-1][1], len(mix))                                                              # 台語提示拿到的就是快速逐字稿的句子
        d2 = self.proj('tw_off'); _o, ev2 = self.run_tx(d2, fast='0', tw='1')
        self.assertEqual([e[0] for e in ev2][-1], 'tw'); self.assertFalse(any(e[0] == 'batch' for e in ev2))

    # ---- Windows：回晚一版，照原本方式 ----
    def test_windows_later(self):
        d = self.proj('win'); out, ev = self.run_tx(d, fast='1', FAKE_WIN='1')
        self.assertIn('Windows 版的快速辨識晚一版提供', out); self.assertFalse(any(e[0] == 'batch' for e in ev))
        d2 = self.proj('win_ref'); self.run_tx(d2, fast='0'); self.assertEqual(self.outputs(d), self.outputs(d2))

    # ---- 續跑紀錄：快速的文字不給預設沿用 ----
    def test_resume_key_separate(self):
        R = lambda d: os.path.join(d, 'talk', 'asr_resume.json')
        d = self.proj('resume'); self.run_tx(d, fast='1', rc=3, FAKE_CRASH='1'); self.assertTrue(os.path.exists(R(d)))
        _o, ev = self.run_tx(d, fast='0')                                                                   # 預設：不沿用快速的文字，全部用原本的模型重辨識
        self.assertEqual({e[1] for e in ev if e[0] in ('one', 'batch')}, {'mlx-community/Qwen3-ASR-1.7B-bf16'}); self.assertFalse(any(e[0] == 'batch' for e in ev))
        d2 = self.proj('resume_ref'); self.run_tx(d2, fast='0'); self.assertEqual(self.outputs(d), self.outputs(d2))
        d3 = self.proj('resume_fast'); self.run_tx(d3, fast='1', rc=3, FAKE_CRASH='1')
        out, ev = self.run_tx(d3, fast='1')                                                                 # 快速：接著上次，不再辨識
        self.assertIn('接著上次中斷的地方', out); self.assertFalse(any(e[0] in ('batch', 'one') for e in ev)); self.assertFalse(os.path.exists(R(d3)))
        d4 = self.proj('resume_fast_ref'); self.run_tx(d4, fast='1'); self.assertEqual(self.outputs(d3), self.outputs(d4))


if __name__ == '__main__':
    unittest.main(verbosity=1)
