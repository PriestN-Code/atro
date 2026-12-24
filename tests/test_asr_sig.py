"""-77（2026-12-22）：逐字稿簽章沿用＋時間平移。python -I -X utf8 tests/test_asr_sig.py（要 numpy、ffmpeg；不載真模型、不出聲）
辨識模組換成假的，每載一次模型記一筆 → 驗「簽章相同不載模型」「換模型／語言／收音內容會重聽」「舊專案沿用並補簽章」
「主混音偏移／續錄接縫變了：文字不變、時間平移」「--force 強制重聽」「重聽中途停掉下次接著重聽」。"""
import json, math, os, shutil, struct, subprocess, sys, tempfile, unittest, wave
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VPY = os.path.expanduser('~/venvs/editdesk/bin/python')
PY = VPY if os.path.exists(VPY) else sys.executable

STUB = r'''
import os, runpy, sys, types
class W:
    def __init__(s, a, b, w): s.start, s.end, s.word = a, b, w
class S:
    def __init__(s, a, b, t): s.start, s.end, s.text, s.words = a, b, t, [W(a, b, t)]
class M:
    def transcribe(s, wav, **kw):
        if os.environ.get('STUB_DIE'): raise SystemExit(9)
        if os.environ.get('STUB_FAIL'): raise RuntimeError('測試：模型壞了')
        return [S(1.0, 2.0, '重聽出來的句子')], None
def load(*a, **k):
    open(os.environ['STUB_LOG'], 'a').write('load\n'); return M(), 'cpu'
asr = types.ModuleType('asr'); asr.NO_CUDA = False; asr.load = load; sys.modules['asr'] = asr
q = types.ModuleType('asr_qwen'); q.available = lambda: (False, '測試'); sys.modules['asr_qwen'] = q
script = sys.argv[1]; sys.argv = [script] + sys.argv[2:]; runpy.run_path(script, run_name='__main__')
'''


def wav(p, hz, sec=12):
    with wave.open(p, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes(b''.join(struct.pack('<h', int(6000 * math.sin(i * 2 * math.pi * hz / 16000))) for i in range(16000 * sec)))


def jw(p, o):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8') as f: json.dump(o, f, ensure_ascii=False)


def jr(*p):
    with open(os.path.join(*p), encoding='utf-8') as f: return json.load(f)


def seg(s, t): return {'s': s, 'e': s + 1.0, 't': t, 'w': [[s, s + 0.5, t[:1]], [s + 0.5, s + 1.0, t[1:]]]}


class Base(unittest.TestCase):
    def setUp(self):
        self.d = d = tempfile.mkdtemp(prefix='asr_sig_'); self.m = m = os.path.join(d, 'media'); os.makedirs(m)
        self.T = os.path.join(d, 'talk'); self.log = os.path.join(d, 'loads.txt'); self.stub = os.path.join(d, 'stub.py')
        with open(self.stub, 'w', encoding='utf-8') as f: f.write(STUB)
        wav(os.path.join(m, 'mix.wav'), 220); wav(os.path.join(m, 'a.wav'), 330)
        self.spec = {'name': 'sig', 'media': {'dir': m}, 'talk': {'transcript': {'engine': 'whisper', 'align_words': False}},
                     'podcast': {'start_s': 0.0, 'main_audio': {'file': os.path.join(m, 'mix.wav')}, 'speakers': [{'name': '甲', 'audio': {'file': os.path.join(m, 'a.wav')}, 'camera': ''}]}}
        self.save()
        jw(os.path.join(self.T, 'transcript_mix.json'), [seg(3.0, '原本句子'), seg(8.0, '後面句子')])
        jw(os.path.join(self.T, 'transcript_甲.json'), [seg(3.0, '改過句子'), seg(8.0, '後面句子')])     # 第一句被改過字
        jw(os.path.join(self.T, 'transcript_甲.orig.json'), [seg(3.0, '原本句子'), seg(8.0, '後面句子')])
        jw(os.path.join(self.T, 'opening_mix.json'), [seg(3.0, '原本句子')])
        jw(os.path.join(self.T, 'transcript_edits.json'), [{'speaker': '甲', 's': 3.0, 'old_w': seg(3.0, '原本句子')['w'], 'old_t': '原本句子',
                                                           'segs': [{'i': 0, 's': 3.0, 'old_w': seg(3.0, '原本句子')['w'], 'old_t': '原本句子'}]}])
        jw(os.path.join(d, 'captions', 'breaks.json'), [{'r': 8.5, 'who': '甲', 'action': 'split'}])
        jw(os.path.join(d, 'captions', 'timing.json'), [{'who': '甲', 'ws': 8.0, 'r0': 7.9, 'r1': 9.2}])
        jw(os.path.join(self.T, 'cleanup_plan.json'), {'removals': [{'src_a': 3.2, 'src_b': 3.4}]})
        jw(os.path.join(self.T, 'cut_plan.json'), [{'src_a': 8.2, 'src_b': 8.4, 'tl_a': 10.2, 'tl_b': 10.4, 'nominal': [8.2, 8.4]}])
        jw(os.path.join(self.T, 'manual_cuts.json'), [{'src_a': 8.6, 'src_b': 8.8, 'action': 'remove', 'source': 'manual'},                       # 舊紀錄、沒 exact＝選字剪
            {'src_a': 9.1, 'src_b': 9.2, 'action': 'remove', 'source': 'manual', 'exact': True},                        # 舊紀錄、時間軸剪
            {'src_a': 9.3, 'src_b': 9.4, 'action': 'keep', 'source': 'manual'},                                        # 舊紀錄、分不出來
            {'src_a': 9.5, 'src_b': 9.6, 'action': 'keep', 'source': 'manual', 'from': 'transcript'},
            {'src_a': 9.7, 'src_b': 9.8, 'action': 'remove', 'source': 'manual', 'from': 'timeline'}])
        jw(os.path.join(d, 'speaker_switch', 'timeline_edits.json'), [{'op': 'roll', 'src': 8.4, 'delta': 3}, {'op': 'roll', 'src': 7.0, 'delta': 2}, {'op': 'split', 'src': 8.4}])
        self.spec['talk']['apply'] = {'overrides': [{'src_a': 8.0, 'src_b': 9.0, 'cam': 'wide'}]}; self.save()

    def tearDown(self): shutil.rmtree(self.d, ignore_errors=True)

    def save(self): jw(os.path.join(self.d, 'project.json'), self.spec)

    def loads(self):
        if not os.path.exists(self.log): return 0
        with open(self.log) as f: return f.read().count('load')

    def run_tr(self, *a, ok=True, **env):
        r = subprocess.run([PY, '-I', '-X', 'utf8', self.stub, os.path.join(ROOT, 'core', 'talk_transcribe_mix.py'), '--project', self.d] + list(a),
                           capture_output=True, text=True, encoding='utf-8', env=dict(os.environ, STUB_LOG=self.log, EDITDESK_MODELS_DIR=os.path.join(self.d, 'models'), **env))
        if ok: self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1500:])
        return r.stdout

    def mix(self): return jr(self.T, 'transcript_mix.json')

    def texts(self): return [g['t'] for g in jr(self.T, 'transcript_甲.json')]

    def times(self): return [g['s'] for g in self.mix()]


class Reuse(Base):
    def test_legacy_then_same_sig_no_model(self):
        out = self.run_tr()
        self.assertIn('沒有簽章', out); self.assertEqual(self.loads(), 0); self.assertTrue(os.path.exists(os.path.join(self.T, 'asr_sig.json')))
        out = self.run_tr()
        self.assertIn('沿用逐字稿，不重聽', out); self.assertEqual(self.loads(), 0)
        self.assertEqual(self.texts(), ['改過句子', '後面句子']); self.assertEqual(self.times(), [3.0, 8.0])

    def test_same_content_other_path(self):
        self.run_tr()
        p = os.path.join(self.m, 'sub'); os.makedirs(p); shutil.copyfile(os.path.join(self.m, 'mix.wav'), os.path.join(p, 'renamed.wav'))
        self.spec['podcast']['main_audio']['file'] = os.path.join(p, 'renamed.wav'); self.save()
        self.run_tr(); self.assertEqual(self.loads(), 0)

    def relisten(self, change, why):
        self.run_tr(); change(); self.save()
        out = self.run_tr()
        self.assertIn(why, out); self.assertIn('relisten_ask=1', out); self.assertEqual((self.loads(), self.texts()[0]), (0, '改過句子'), '有改過的字：先問，不直接蓋掉')
        self.run_tr('--force'); self.assertGreater(self.loads(), 0); self.assertEqual(self.mix()[0]['t'], '重聽出來的句子')
        n = self.loads(); self.run_tr(); self.assertEqual(self.loads(), n, '重聽完的簽章要對得上')

    def test_model(self):                                                       # 實際跑哪顆看 tools.json（Mac 有 mlx_model 會蓋過專案設定）→ 直接讓簽章記的是另一顆
        def change():
            p = os.path.join(self.T, 'asr_sig.json'); jw(p, dict(jr(p), want=['whisper', 'other'], used=['whisper', 'other']))
        self.relisten(change, '辨識模型改了')

    def test_lang(self): self.relisten(lambda: self.spec.update(language='en'), '語言改了')

    def test_audio(self): self.relisten(lambda: wav(os.path.join(self.m, 'mix.wav'), 440), '收音內容變了')

    def test_setting(self): self.relisten(lambda: self.spec['talk']['transcript'].update(beam_size=1), '辨識設定改了')

    def test_channel(self): self.relisten(lambda: self.spec['podcast']['main_audio'].update(channel=0), '收音內容變了')

    def test_force(self):
        self.run_tr(); out = self.run_tr('--force')
        self.assertGreater(self.loads(), 0); self.assertEqual(self.mix()[0]['t'], '重聽出來的句子'); self.assertNotIn('沿用', out)

    def test_interrupted_relisten_not_reused(self):
        self.run_tr(); self.run_tr('--force', ok=False, STUB_DIE='1')
        self.assertTrue(jr(self.T, 'asr_sig.json').get('redo'))      # 77fix5：原本的簽章收著，只記「還沒重聽完」
        n = self.loads(); out = self.run_tr(); self.assertIn('上次沒有做完', out); self.assertIn('relisten_ask=1', out); self.assertEqual(self.loads(), n)
        self.run_tr('--force'); self.assertGreater(self.loads(), n)


class Move(Base):
    def check_shift(self, d):
        self.assertEqual(self.loads(), 0, '平移不載模型')
        self.assertEqual([g['t'] for g in self.mix()], ['原本句子', '後面句子']); self.assertEqual(self.texts(), ['改過句子', '後面句子'])
        for got, want in zip(self.times(), [3.0 + d[0], 8.0 + d[1]]): self.assertAlmostEqual(got, want, places=2)
        per = jr(self.T, 'transcript_甲.json'); self.assertAlmostEqual(per[0]['s'], 3.0 + d[0], places=2); self.assertAlmostEqual(per[1]['w'][1][0], 8.5 + d[1], places=2)
        self.assertAlmostEqual(jr(self.T, 'transcript_甲.orig.json')[1]['s'], 8.0 + d[1], places=2)
        self.assertAlmostEqual(jr(self.T, 'opening_mix.json')[0]['s'], 3.0 + d[0], places=2)
        h = jr(self.T, 'transcript_edits.json')[0]; self.assertAlmostEqual(h['s'], 3.0 + d[0], places=2); self.assertAlmostEqual(h['segs'][0]['old_w'][1][0], 3.5 + d[0], places=2)
        self.assertAlmostEqual(jr(self.d, 'captions', 'breaks.json')[0]['r'], 8.5 + d[1], places=2)
        t = jr(self.d, 'captions', 'timing.json')[0]; self.assertAlmostEqual(t['ws'], 8.0 + d[1], places=2); self.assertAlmostEqual(t['r0'], 7.9 + d[1], places=2)

        self.assertAlmostEqual(jr(self.T, 'cleanup_plan.json')['removals'][0]['src_a'], 3.2 + d[0], places=2)
        c = jr(self.T, 'cut_plan.json')[0]
        for got, want in ((c['src_b'], 8.4), (c['tl_a'], 10.2), (c['nominal'][0], 8.2)): self.assertAlmostEqual(got, want + d[1], places=2)
        for got, want in zip((m['src_a'] for m in jr(self.T, 'manual_cuts.json')), (8.6 + d[1], 9.1, 9.3, 9.5 + d[1], 9.7)): self.assertAlmostEqual(got, want, places=2)
        for got, want in zip((h['src'] for h in jr(self.d, 'speaker_switch', 'timeline_edits.json')), (8.4 + d[1], 7.0, 8.4)): self.assertAlmostEqual(got, want, places=2)   # 只有接在逐字稿剪口上的拖接點跟著走
        self.assertEqual(jr(self.d, 'project.json')['talk']['apply']['overrides'][0]['src_b'], 9.0, '看畫面換的機位不動')

    def undo(self, d):
        jw(os.path.join(self.d, 'req.json'), {'op': 'undo'})
        r = subprocess.run([PY, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'transcript_edit.py'), '--project', self.d, '--file', os.path.join(self.d, 'req.json')], capture_output=True, text=True, encoding='utf-8')
        self.assertTrue(json.loads(r.stdout.strip().splitlines()[-1]).get('ok'), r.stdout)
        self.assertEqual(self.texts()[0], '原本句子')

    def test_offset_retime(self):
        self.run_tr('--retime')                                                 # 對齊前：舊專案記下位置
        self.spec['podcast']['main_audio']['offset_s'] = -1.5; self.save()
        out = self.run_tr('--retime')                                           # 對齊後
        self.assertIn('時間跟著平移', out); self.assertIn('retimed=1 cuts_unmoved=1', out); self.assertIn('有 1 個剪口沒有跟著移', out); self.check_shift((1.5, 1.5))
        self.run_tr('--retime'); self.assertEqual(self.times(), [4.5, 9.5], '再跑一次不能重複平移')
        self.run_tr(); self.check_shift((1.5, 1.5)); self.undo((1.5, 1.5))

    def test_offset_seen_at_transcript_step(self):
        self.run_tr(); self.spec['podcast']['main_audio']['offset_s'] = 0.75; self.save()
        self.run_tr(); self.check_shift((-0.75, -0.75))

    def join(self, starts, gaps):
        pc = self.spec['podcast']; j = os.path.join(self.m, 'join.wav')
        wav(j, 500 + int(starts[1] * 10), 14)                                   # 接合檔內容跟著接縫變
        pc['main_audio'] = {'file': j}; pc['cam_joins'] = [{'file': j, 'cam': 'p1.wav', 'parts': ['p1.wav', 'p2.wav'], 'starts': starts, 'gaps': gaps}]; self.save()

    def test_join_seam(self):
        wav(os.path.join(self.m, 'p1.wav'), 600, 6); wav(os.path.join(self.m, 'p2.wav'), 700, 6)
        self.join([0.0, 6.0], [0.0]); self.run_tr()
        self.join([0.0, 8.0], [2.0]); jw(os.path.join(self.T, 'transcript_extend.json'), {'full': True})     # 別人標「整支重聽」：同一批聲音只是換位置 → 平移
        self.run_tr('--retime'); self.assertFalse(os.path.exists(os.path.join(self.T, 'transcript_extend.json')))
        self.check_shift((0.0, 2.0)); self.run_tr(); self.check_shift((0.0, 2.0))

    def test_recorder_part_appended(self):
        self.run_tr()
        p2 = os.path.join(self.m, 'p2.wav'); wav(p2, 700, 6); j = os.path.join(self.m, 'join.wav'); wav(j, 250, 18)
        pc = self.spec['podcast']; pc['audio_joins'] = [{'file': j, 'parts': [os.path.join(self.m, 'mix.wav'), p2]}]
        pc['main_audio'] = {'file': j, 'offset_s': -1.0}; self.save()                  # 接了新段落，同時對齊改了偏移
        jw(os.path.join(self.T, 'transcript_extend.json'), {'from_s': 12.0})
        self.run_tr()
        self.assertEqual([g['t'] for g in self.mix()], ['原本句子', '後面句子', '重聽出來的句子'])
        self.assertEqual(self.times()[:2], [4.0, 9.0]); self.assertAlmostEqual(self.times()[2], 14.0, places=1)     # 只聽新增的：from_s 也跟著移到 13
        self.assertEqual(self.texts()[0], '改過句子')
        n = self.loads(); out = self.run_tr(); self.assertIn('沿用逐字稿，不重聽', out); self.assertEqual(self.loads(), n)

    def two_mics(self, a, b):
        pc = self.spec['podcast']; pc['main_audio'] = {'file': '', 'auto': True}
        pc['speakers'] = [{'name': '甲', 'audio': {'file': os.path.join(self.m, 'a.wav'), 'offset_s': a}, 'camera': ''}, {'name': '乙', 'audio': {'file': os.path.join(self.m, 'mix.wav'), 'offset_s': b}, 'camera': ''}]; self.save()

    def map(self, o):
        import time
        since = time.time(); jw(os.path.join(self.T, 'time_map.json'), o); return self.run_tr('--retime', '--since', str(since))

    def test_time_map_cross_check(self):
        self.run_tr('--retime'); self.spec['podcast']['main_audio']['offset_s'] = -1.5; self.save()
        out = self.map({'segs': [{'t0': 0, 'shift': 9.0}]})
        self.assertIn('不一致', out); self.assertEqual(self.times(), [4.5, 9.5], '照簽章算的')
        self.spec['podcast']['main_audio']['offset_s'] = -2.0; self.save()
        self.assertNotIn('不一致', self.map({'segs': [{'t0': 0, 'shift': 0.5}]})); self.assertEqual(self.times(), [5.0, 10.0])

    def test_automix_uniform_shift_moves(self):
        self.two_mics(1.0, 2.0); self.run_tr('--retime'); self.two_mics(0.0, 1.0)
        self.assertNotIn('不一致', self.map({'segs': [{'t0': 0, 'shift': 1.0}]})); self.assertEqual(self.times(), [4.0, 9.0]); self.assertEqual(self.loads(), 0)

    def test_unmappable_marks_relisten(self):
        self.two_mics(1.0, 2.0); self.run_tr('--retime'); self.two_mics(1.0, 5.0)
        out = self.map({'segs': [], 'reason': '各支麥移動的量不一樣'})
        self.assertIn('要重聽', out); self.assertEqual(jr(self.T, 'transcript_extend.json'), {'full': True}); self.assertEqual(self.times(), [3.0, 8.0])

    def test_join_part_replaced_relistens(self):
        wav(os.path.join(self.m, 'p1.wav'), 600, 6); wav(os.path.join(self.m, 'p2.wav'), 700, 6)
        self.join([0.0, 6.0], [0.0]); self.run_tr()
        wav(os.path.join(self.m, 'p2.wav'), 800, 6); out = self.run_tr()
        self.assertIn('收音內容變了', out); self.assertIn('relisten_ask=1', out); self.assertEqual(self.loads(), 0); self.run_tr('--force'); self.assertGreater(self.loads(), 0)


class Fill(Base):
    """77fix5：總混音＝全景機（中間停錄）、-76 或更早做的逐字稿（簽章沒有 fill）。-77 重跑對齊：時間 0 改成總混音開頭（往後移 8 秒、前 8 秒以前被裁掉沒聽過），停錄那段用講者分軌補上。
    全景機檔：0～20 秒有聲、20～32 秒停錄（純靜音）、32～50 秒有聲；甲的麥晚 8 秒開、一直有聲。舊時間＝檔案時間 − 8。"""
    ON = [(0, 20, 220), (20, 32, 0), (32, 50, 220)]

    def setUp(self):
        super().setUp(); self.tone('mix.wav', self.ON); self.tone('a.wav', [(0, 42, 330)])
        pc = self.spec['podcast']; pc['wide'] = {'camera': 'mix.wav'}; pc['main_audio']['offset_s'] = 8.0; pc['start_s'] = -8.0; self.save()
        self.put([seg(3.0, '原本句子'), seg(8.0, '後面句子'), seg(26.0, '復錄之後')], {0: '改過句子', 2: '改了之後'})
        self.run_tr('--retime'); s = jr(self.T, 'asr_sig.json'); self.assertFalse(s.get('fill')); s.pop('fill', None); s.pop('fill_at', None); jw(os.path.join(self.T, 'asr_sig.json'), s)      # -76 的簽章

    def tone(self, n, parts):
        with wave.open(os.path.join(self.m, n), 'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
            for a, b, hz in parts: w.writeframes(b''.join(struct.pack('<h', int(6000 * math.sin(i * 2 * math.pi * hz / 16000))) for i in range(int(16000 * (b - a)))))

    def put(self, segs, edits):
        jw(os.path.join(self.T, 'transcript_mix.json'), segs); jw(os.path.join(self.T, 'transcript_甲.orig.json'), segs)
        jw(os.path.join(self.T, 'transcript_甲.json'), [dict(seg(g['s'], edits[i]), e=g['e']) if i in edits else g for i, g in enumerate(segs)]); jw(os.path.join(self.T, 'transcript_edits.json'), [])

    def fill(self):
        """影音對齊做的事：產生補好的總混音"""
        r = subprocess.run([PY, '-I', '-X', 'utf8', '-c', 'import sys; sys.path.insert(0, sys.argv[1]); import common as C; print(C.main_audio(C.load_spec(sys.argv[2]), sys.argv[2]))', os.path.join(ROOT, 'core'), self.d], capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(r.returncode, 0, r.stderr[-800:]); return r.stdout

    def align(self, **a):
        """重跑對齊（-77 的新位置）→ --retime"""
        import time
        t = time.time(); pc = self.spec['podcast']; o = float(pc['main_audio'].get('offset_s') or 0); pc['main_audio']['offset_s'] = 0.0; pc['start_s'] = 0.0; pc['speakers'][0]['audio']['offset_s'] = -8.0; pc.update(a); self.save()
        jw(os.path.join(self.T, 'time_map.json'), dict({'segs': [{'t0': 0, 'shift': o}]}, **({'origin': o} if o else {}))); self.assertIn('main_filled', self.fill()); return self.run_tr('--retime', '--since', str(t))

    def heard(self): return [(round(g['s']), g['t']) for g in jr(self.T, 'transcript_甲.json')]
    ext = property(lambda s: os.path.exists(os.path.join(s.T, 'transcript_extend.json')))

    def test_old_signature_moves_then_hears_only_new_sound(self):
        out = self.align(); self.assertEqual(self.times(), [11.0, 16.0, 34.0], '先平移\n' + out); self.assertEqual(self.loads(), 0); self.assertTrue(self.ext); self.assertIn('retimed=1', out); self.assertIn('0:20', out)
        out = self.run_tr(); self.assertNotIn('要重聽', out); h = self.heard()
        for x in ((11, '改過句子'), (16, '後面句子'), (34, '改了之後')): self.assertIn(x, h)
        new = [s for s, t in h if t == '重聽出來的句子']; self.assertEqual(len(new), 2, h); self.assertLess(new[0], 8); self.assertTrue(20 <= new[1] < 32, h); self.assertEqual(h, sorted(h)); self.assertEqual(self.times(), sorted(self.times()))
        self.assertIn('retimed=1', out); self.assertFalse(self.ext); n = self.loads(); out = self.run_tr(); self.assertEqual((self.loads(), self.heard()), (n, h)); self.assertIn('沿用', out)

    def test_seen_at_transcript_step(self):
        """沒有經過 --retime（對齊那一步的平移沒跑成）：逐字稿步驟自己平移＋補聽"""
        pc = self.spec['podcast']; pc['main_audio']['offset_s'] = 0.0; pc['start_s'] = 0.0; pc['speakers'][0]['audio']['offset_s'] = -8.0; self.save(); self.run_tr()
        h = self.heard(); self.assertIn((34, '改了之後'), h); self.assertEqual(len(h), 5, h)

    def test_filled_range_grows(self):
        """補的範圍變了：以前只補到一半，現在多補後半 → 只聽多出來的，那一段裡改過的字留著"""
        self.tone('a.wav', [(0, 16, 330), (16, 42, 0)]); self.align(); self.run_tr(); a = self.heard(); n = self.loads(); self.assertEqual(len(a), 5, a)
        p = os.path.join(self.T, 'transcript_甲.json'); j = jr(p); k = next(i for i, g in enumerate(j) if 20 <= g['s'] < 24); j[k]['t'] = '補段改過'; j[k]['w'][0][2] = '補段改過'; jw(p, j)
        self.tone('a.wav', [(0, 42, 330)]); self.align(); self.run_tr(); h = self.heard(); self.assertGreater(self.loads(), n)
        self.assertIn((a[k][0], '補段改過'), h); self.assertEqual(len(h), 6, h); self.assertTrue([s for s, t in h if t == '重聽出來的句子' and 24 <= s < 32], h); self.assertIn((34, '改了之後'), h)

    def test_fill_gone(self):
        """補段消失（那支麥這次沒把握、不拿來補）：不重聽、字都留著、講清楚；之後又補回來也不用再聽"""
        self.align(); self.run_tr(); h = self.heard(); n = self.loads(); u = {'src:甲': {'level': 'low'}}
        self.spec['podcast']['sync_unsure'] = u; self.save(); self.assertNotIn('main_filled', self.fill()); out = self.run_tr(); self.assertEqual((self.loads(), self.heard()), (n, h)); self.assertRegex(out, '⚠ .*0:20')
        self.spec['podcast'].pop('sync_unsure'); self.save(); self.fill(); self.run_tr(); self.assertEqual((self.loads(), self.heard()), (n, h))

    def test_old_length_only_signature(self):
        """-77 前幾版的簽章只有長度（fill: [12.0]）＝那一段聽過了"""
        self.align(); self.run_tr(); h = self.heard(); n = self.loads(); p = os.path.join(self.T, 'asr_sig.json'); s = jr(p); self.assertEqual([round(x) for x in s['fill']], [12]); s.pop('fill_at'); jw(p, s)
        self.run_tr(); self.assertEqual((self.loads(), self.heard()), (n, h))

    def nudge(self, d):
        """只有總混音的偏移改 d 秒（分軌、原點都不動）→ 總混音的聲音移 −d 秒，用分軌補的那段還在原位"""
        import time
        t = time.time(); self.spec['podcast']['main_audio']['offset_s'] = d; self.save(); jw(os.path.join(self.T, 'time_map.json'), {'segs': [{'t0': 0, 'shift': -d}]}); self.assertIn('main_filled', self.fill()); return self.run_tr('--retime', '--since', str(t))

    def test_only_main_moves(self):
        """總混音往後 2 秒：補段（20～32 秒）裡的字與選字剪口留在原位，其他跟著移；總混音蓋過來的 20～22 秒不留兩份，新露出的 32～34 秒補聽"""
        self.align(); self.run_tr(); p = os.path.join(self.T, 'transcript_mix.json'); S = [seg(3.0, '前段'), seg(11.0, '原本句子'), seg(16.0, '後面句子'), seg(20.5, '補段開頭'), seg(26.0, '補段句子'), seg(34.0, '復錄之後')]; self.put(S, {1: '改過句子', 4: '補段改過'})
        cut = lambda a, x: {'src_a': a, 'src_b': a + 0.4, 'action': 'remove', 'source': 'manual', 'from': 'transcript', 'text': x}; q = os.path.join(self.T, 'manual_cuts.json'); jw(q, [cut(11.0, '原'), cut(26.0, '補'), cut(34.0, '復')])
        out = self.nudge(-2.0); self.assertNotIn('不一致', out); self.assertEqual([round(c['src_a'], 1) for c in jr(q)], [13.0, 26.0, 36.0]); n = self.loads(); out = self.run_tr(); h = self.heard()
        for x in ((13, '改過句子'), (18, '後面句子'), (26, '補段改過'), (36, '復錄之後')): self.assertIn(x, h)
        self.assertNotIn('補段開頭', [t for _, t in h]); self.assertGreater(self.loads(), n); self.assertTrue([1 for s, t in h if t == '重聽出來的句子' and 31 <= s < 34], h); self.assertEqual(h, sorted(h)); n = self.loads(); self.run_tr(); self.assertEqual((self.loads(), self.heard()), (n, h))

    def test_only_main_moves_old_backup(self):
        """移之前存的自動存檔換回來：補段裡的字一樣留在原位"""
        import time
        self.align(); self.run_tr(); self.put([seg(11.0, '原本句子'), seg(26.0, '補段句子')], {1: '補段改過'}); b = os.path.join(self.d, '.autosave', time.strftime('%Y%m%d_%H%M%S', time.localtime(time.time() - 5)), 'talk'); os.makedirs(b); n = 'transcript_甲.json'; shutil.copy2(os.path.join(self.T, n), os.path.join(b, n))
        p = os.path.join(self.T, 'asr_sig.json'); s = jr(p); s['at'] = s['head']['t'] = 1.0; s['hist'] = []; jw(p, s); self.nudge(-2.0); want = self.heard(); self.assertEqual(want, [(13, '原本句子'), (26, '補段改過')])
        with open(os.path.join(self.T, n), 'w', encoding='utf-8') as f: f.write('[{"s": 4.')
        self.run_tr('--retime'); self.assertEqual(self.heard(), want)

    def test_only_main_moves_same_start(self):
        """移完後總混音那句跟補段那句同一毫秒開始：只拿掉一句；有一句改過字＝留改過的（不管是哪一邊）"""
        self.align(); self.run_tr(); sig = open(os.path.join(self.T, 'asr_sig.json'), 'rb').read()
        for edits, want in (({}, '總混音那句'), ({2: '補段改過'}, '補段改過'), ({1: '總混音改過'}, '總混音改過')):
            with open(os.path.join(self.T, 'asr_sig.json'), 'wb') as f: f.write(sig)
            self.put([seg(11.0, '原本句子'), seg(18.5, '總混音那句'), seg(20.5, '補段那句'), seg(26.0, '補段句子')], edits)
            for n in ('mix', '甲'): p = os.path.join(self.T, 'transcript_%s.json' % n); j = jr(p); j[2]['e'] = j[2]['w'][-1][1] = round(j[2]['e'] + 0.3, 3); jw(p, j)      # 開頭同一毫秒，迄點不同
            self.nudge(-2.0); self.run_tr()
            self.assertEqual([t for s, t in ((round(g['s'], 1), g['t']) for g in jr(self.T, 'transcript_甲.json')) if s == 20.5], [want], edits); self.nudge(0.0)

    def test_only_main_moves_tail_fill(self):
        """總混音提早停錄、後半全靠分軌：總混音往前移時，後半的字不動、一句都不少"""
        self.tone('mix.wav', [(0, 20, 220)]); os.remove(os.path.join(self.T, 'asr_sig.json')); self.align(); self.run_tr(); self.put([seg(11.0, '原本句子'), seg(26.0, '尾段句子'), seg(45.0, '最後一句')], {1: '尾段改過'})
        self.nudge(2.0); self.run_tr(); h = self.heard(); [self.assertIn(x, h) for x in ((9, '原本句子'), (26, '尾段改過'), (45, '最後一句'))]

    def test_with_moved_seam(self):
        """同時有續錄接縫平移：停錄從 12 秒改成 10 秒（後一段提早 2 秒）"""
        self.tone('p1.wav', [(0, 20, 600)]); self.tone('p2.wav', [(0, 18, 700)]); pc = self.spec['podcast']; self.join(12.0); pc['main_audio'] = {'file': pc['main_audio']['file'], 'offset_s': 8.0}; self.save()
        os.remove(os.path.join(self.T, 'asr_sig.json')); self.run_tr('--retime'); self.join(10.0); self.align(); self.assertEqual(self.times(), [11.0, 16.0, 32.0]); self.run_tr(); h = self.heard()
        for x in ((11, '改過句子'), (32, '改了之後')): self.assertIn(x, h)
        self.assertEqual(len(h), 5, h); n = self.loads()
        self.join(4.0); self.align(); self.run_tr(); h = self.heard(); self.assertEqual(self.loads(), n, '縮短：不用補聽'); self.assertEqual(h, sorted(h)); self.assertIn((26, '改了之後'), h)
        self.join(10.0); self.align(); self.run_tr(); h2 = self.heard(); self.assertGreater(self.loads(), n, '又變長：多出來的要聽'); self.assertIn((32, '改了之後'), h2); self.assertEqual(h2, sorted(h2))

    def join(self, gap):
        p = os.path.join(self.m, 'join.wav'); self.tone('join.wav', [(0, 20, 220), (20, 20 + gap, 0), (20 + gap, 38 + gap, 220)]); pc = self.spec['podcast']
        pc['wide'] = {'camera': 'p1.wav'}; pc['main_audio']['file'] = p; pc['cam_joins'] = [{'file': p, 'cam': 'p1.wav', 'parts': ['p1.wav', 'p2.wav'], 'starts': [0.0, 20.0 + gap], 'gaps': [gap]}]; self.save()

    def test_cannot_hear_says_so(self):
        self.align(); a = self.heard(); out = self.run_tr(STUB_FAIL='1'); self.assertEqual(self.heard(), a); self.assertRegex(out, '⚠ .*0:19'); self.assertTrue(self.ext, '下次再補')
        os.remove(os.path.join(self.T, 'transcript_extend.json')); self.run_tr(STUB_FAIL='1'); self.assertTrue(self.ext, '沒有記號時也要補記')
        self.run_tr(); self.assertEqual(len(self.heard()), 5)

    def test_backup_from_before_hearing(self):
        """補聽之前存的備份換回來：那幾段再補一次"""
        self.align(); old = open(os.path.join(self.T, 'transcript_mix.json'), 'rb').read(); s0 = jr(self.T, 'asr_sig.json'); self.run_tr(); s = jr(self.T, 'asr_sig.json')
        self.assertGreater(s['head']['t'], 0); self.assertEqual(s['head']['fill_at'], s0.get('fill_at', []))


class Ask(Base):
    """77fix5：會整支重聽、又有改過的字 → 先問，不默默蓋掉"""
    def test_not_overwritten_without_asking(self):
        self.run_tr(); wav(os.path.join(self.m, 'mix.wav'), 440); out = self.run_tr()
        self.assertIn('收音內容變了', out); self.assertIn('relisten_ask=1', out); self.assertEqual(self.loads(), 0); self.assertEqual(self.texts(), ['改過句子', '後面句子'])
        self.run_tr('--force'); self.assertEqual(self.mix()[0]['t'], '重聽出來的句子'); self.assertNotIn('relisten_ask', self.run_tr())

    def test_no_edits_relistens(self):
        shutil.copyfile(os.path.join(self.T, 'transcript_mix.json'), os.path.join(self.T, 'transcript_甲.json')); self.run_tr(); wav(os.path.join(self.m, 'mix.wav'), 440); out = self.run_tr()
        self.assertNotIn('relisten_ask', out); self.assertEqual(self.mix()[0]['t'], '重聽出來的句子')

    def test_full_mark_without_signature(self):
        """沒有簽章的舊專案改了設定（run_pipeline 留的記號）：聲音沒變＝hold=0，舊的字照用；還沒決定之前重跑對齊，字照樣跟著移、也還記得要重聽"""
        jw(os.path.join(self.T, 'transcript_extend.json'), {'full': True}); out = self.run_tr(); self.assertIn('relisten_ask=1 hold=0', out); self.assertEqual(self.loads(), 0)
        t = self.mix()[0]['s']; self.spec['podcast']['main_audio']['offset_s'] = -2.0; self.save(); self.run_tr('--retime'); self.assertAlmostEqual(self.mix()[0]['s'], t + 2.0, delta=0.01); self.assertEqual(self.texts()[0], '改過句子')
        self.assertIn('relisten_ask=1 hold=0', self.run_tr()); self.assertEqual(self.loads(), 0)
        self.run_tr('--force'); self.assertGreater(self.loads(), 0); n = self.loads(); self.assertNotIn('relisten_ask', self.run_tr()); self.assertEqual(self.loads(), n)

    def test_full_mark_after_sync_signed(self):
        """「全部執行」：影音對齊先補了簽章（用新的設定），逐字稿那步才留記號 → 記號還是算數"""
        self.run_tr('--retime'); jw(os.path.join(self.T, 'transcript_extend.json'), {'full': True}); self.assertIn('relisten_ask=1 hold=0', self.run_tr()); self.assertEqual(self.loads(), 0)

    def test_inserted_part_before_signature_holds(self):
        """沒有簽章、又在中間插了新段落（mark_appended 的記號，對齊之前就在）：聲音真的變了＝hold=1"""
        jw(os.path.join(self.T, 'transcript_extend.json'), {'full': True}); self.run_tr('--retime'); self.assertIn('relisten_ask=1 hold=1', self.run_tr()); self.assertEqual(self.loads(), 0)

    def test_interrupted_after_yes_asks_again(self):
        """按了重聽、沒做完（使用者取消或當機都一樣）→ 改過的字都還在，下次照樣先問；聲音沒變＝hold=0，字幕、剪輯照舊的字做"""
        self.run_tr(); a = self.texts(); self.run_tr('--force', ok=False, STUB_DIE='1'); self.assertEqual(self.texts(), a); n = self.loads()
        for _ in range(2): self.assertIn('relisten_ask=1 hold=0', self.run_tr()); self.assertEqual((self.texts(), self.loads()), (a, n))
        self.run_tr('--force'); self.assertEqual(self.mix()[0]['t'], '重聽出來的句子'); self.assertNotIn('relisten_ask', self.run_tr())

    def test_interrupted_then_sync_moves_the_old_words(self):
        """取消重聽之後重跑對齊：舊的字、選字剪口照樣跟著平移，也還記得要問"""
        self.run_tr(); self.run_tr('--force', ok=False, STUB_DIE='1'); t = self.mix()[0]['s']; q = os.path.join(self.T, 'manual_cuts.json'); jw(q, [{'src_a': 8.0, 'src_b': 8.4, 'action': 'remove', 'source': 'manual', 'text': '後面句子'}])
        self.spec['podcast']['main_audio']['offset_s'] = -2.0; self.save(); self.run_tr('--retime')
        self.assertAlmostEqual(self.mix()[0]['s'], t + 2.0, delta=0.01); self.assertAlmostEqual(jr(q)[0]['src_a'], 10.0, delta=0.01); self.assertEqual(self.texts()[0], '改過句子'); self.assertIn('relisten_ask=1 hold=0', self.run_tr())

    def test_interrupted_after_sound_change(self):
        """聲音換了才重聽、沒做完：下次問的時候還是 hold=1（舊的字對不上現在的聲音）"""
        self.run_tr(); wav(os.path.join(self.m, 'mix.wav'), 440); self.run_tr('--force', ok=False, STUB_DIE='1'); self.assertIn('relisten_ask=1 hold=1', self.run_tr())

    def test_interrupted_without_edits_goes_on(self):
        """沒改過字：沒做完就自己接著重聽，不用問"""
        shutil.copyfile(os.path.join(self.T, 'transcript_mix.json'), os.path.join(self.T, 'transcript_甲.json')); self.run_tr(); self.run_tr('--force', ok=False, STUB_DIE='1'); out = self.run_tr()
        self.assertNotIn('relisten_ask', out); self.assertEqual(self.mix()[0]['t'], '重聽出來的句子')

    def test_old_pending_mark_asks(self):
        self.run_tr(); p = os.path.join(self.T, 'asr_sig.json'); jw(p, {'pending': True, 'content': jr(p)['content']}); out = self.run_tr(); self.assertIn('relisten_ask=1', out); self.assertEqual(self.loads(), 0)


if __name__ == '__main__': unittest.main(verbosity=2)
