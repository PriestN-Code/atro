"""ivp4（2026-12-04，研究_訪談多段素材 §五 P4）：專案建好後補進來的檔「接在這一場後面」。
python -I -X utf8 tests/test_ivp4.py   （需要 numpy、ffmpeg）
夾具全合成：第一次錄音 40 秒、第二次 30 秒；相機一路切兩檔。
① 錄音機（混音＋兩支麥）＋相機：記憶卡（素材資料夾外）的第二段一次接上 → 各接各的軌、講話者與偏移原樣、前段聲音位置不動、
   標記從影音對齊重跑、逐字稿只補新增段；影音對齊通過；重新掃描與確認視窗照舊接著
② 只有一台相機（聲音在相機裡）：第二段接上＝相機聲音重接、原始時間軸變長
③ 漏拷中間那段（檔頭有時間碼）＝插在中間、整支重聽寫；比第一段還早、格式不同＝不接並回代碼
④ 確認視窗：還沒指定的檔附「接在這一場後面」建議；在視窗裡設成續錄（--rescan --assign）也一樣標記重跑
⑤ 逐字稿只聽寫新增段，前面改過的字保留"""
import json, os, shutil, subprocess, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core')); sys.path.insert(0, os.path.join(ROOT, 'tests'))
import common as C
from test_rec_join import wav, talk, noise, run_np, SR
from test_cam_join import video, core, load, samples, PY
import numpy as np

A, B = 40.0, 30.0
V1 = [talk(A, 1), talk(A, 2)]; V2 = [talk(B, 3), talk(B, 4)]
FIELD = np.concatenate([V1[0] + V1[1], V2[0] + V2[1]])


def session(d, stem, v, tref=None):
    os.makedirs(d, exist_ok=True)
    kw = {} if tref is None else {'tref': tref}
    wav(os.path.join(d, stem + '_MIX.wav'), [(v[0] + v[1]) * 0.8], **kw)
    for k in (0, 1): wav(os.path.join(d, '%s_Tr%d.wav' % (stem, k + 1)), [v[k] + noise(len(v[k]) / SR, seed=20 + k)], **kw)


def out_json(s): return json.loads(s.strip().splitlines()[-1])


def plan(p, files): return out_json(core('cam_override.py', '--project', p, '--append-plan', json.dumps(files)))['rows']


def append(p, pairs): return out_json(core('cam_override.py', '--project', p, '--append', json.dumps(pairs)))


def jload(*a): return json.load(open(os.path.join(*a), encoding='utf-8'))


def fake_done(p):
    """假裝分析跑過：逐字稿（其中一句被改過字）"""
    T = os.path.join(p, 'talk'); os.makedirs(T, exist_ok=True)
    seg = lambda s, t: {'s': s, 'e': s + 1.0, 't': t, 'w': [[s, s + 1.0, t]]}
    json.dump([seg(2.0, '原句'), seg(20.0, '第二句')], open(os.path.join(T, 'transcript_mix.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    for sp in load(p)['podcast']['speakers']:
        json.dump([seg(2.0, '改過的字')] if sp is not None else [], open(os.path.join(T, 'transcript_%s.json' % sp['name']), 'w', encoding='utf-8'), ensure_ascii=False)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.d = tempfile.mkdtemp(prefix='ivp4_')

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.d, ignore_errors=True)

    @classmethod
    def make(cls, name, media):
        res, _ = run_np('--media', media, '--mode', 'talk', '--dir', os.path.join(cls.d, 'pj_' + name))
        return res['project']


class Recorder(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass(); cls.media = os.path.join(cls.d, 'm'); cls.card = os.path.join(cls.d, 'card')
        session(cls.media, 'REC001', V1); video(os.path.join(cls.media, 'WIDE0001.mp4'), [FIELD], 0, A, 0)
        session(cls.card, 'REC002', V2); video(os.path.join(cls.card, 'WIDE0002.mp4'), [FIELD], A, A + B, A)
        cls.p = cls.make('rec', cls.media)
        spec = load(cls.p); spec['podcast']['speakers'][0]['name'] = '小安'; spec['podcast']['wide']['offset_s'] = 0.0; spec['deliver']['project']['track_order'] = ['wide', '小安', spec['podcast']['speakers'][1]['name']]
        C.save_json(os.path.join(cls.p, 'project.json'), spec, ensure_ascii=False, indent=1)
        cls.before = load(cls.p); fake_done(cls.p); json.dump([0], open(os.path.join(cls.p, 'talk', 'lv_main.json'), 'w'))
        cls.files = [os.path.join(cls.card, f).replace('\\', '/') for f in ('REC002_MIX.wav', 'REC002_Tr1.wav', 'REC002_Tr2.wav', 'WIDE0002.mp4')]

    def test_1_plan_picks_each_track(self):
        R = plan(self.p, self.files)
        self.assertEqual([os.path.basename(r['best']) for r in R], ['REC001_MIX.wav', 'REC001_Tr1.wav', 'REC001_Tr2.wav', 'WIDE0001.mp4'])
        self.assertFalse(any(c['shifts'] for r in R for c in r['candidates']))

    def test_2_append(self):
        R = plan(self.p, self.files); r = append(self.p, [{'file': x['file'], 'of': x['best']} for x in R])
        self.assertTrue(r['ok'], r); self.assertTrue(r['grew']); self.assertFalse(r['shifts'])
        pc = load(self.p)['podcast']; old = self.before['podcast']
        self.assertEqual([s['name'] for s in pc['speakers']], [s['name'] for s in old['speakers']])
        self.assertEqual(pc['wide'], old['wide'])
        self.assertFalse(os.path.exists(os.path.join(self.p, 'talk', 'lv_main.json')), '舊波形包絡讓開，缺檔重算')
        self.assertEqual(len(pc['audio_joins']), 3)
        for j in pc['audio_joins']:
            self.assertEqual(len(j['parts']), 2); self.assertAlmostEqual(C.wav_meta(j['file'])['nsamp'] / SR, A + B, delta=0.05)
        m = pc['main_audio']['file']; self.assertIn(m, [j['file'] for j in pc['audio_joins']])
        np.testing.assert_allclose(samples(m, 5.0), samples(os.path.join(self.media, 'REC001_MIX.wav'), 5.0), atol=1e-4)      # 前段位置不動
        np.testing.assert_allclose(samples(m, A + 5.0), samples(os.path.join(self.card, 'REC002_MIX.wav'), 5.0), atol=1e-4)
        more = [c for c in pc['cameras'] if c.get('role') == 'more']
        self.assertEqual([(os.path.basename(c['file']), c['of'], c['offset_s']) for c in more], [('WIDE0002.mp4', 'WIDE0001.mp4', None)])
        self.assertEqual(jload(self.p, 'logic.json')['stale_from'], 'sync')
        self.assertAlmostEqual(jload(self.p, 'talk', 'transcript_extend.json')['from_s'], A, delta=0.05)
        self.assertTrue(set(self.files) <= set(load(self.p)['media']['extra']))
        self.assertEqual(plan(self.p, self.files[:1])[0]['reason'], 'used')

    def test_3_sync_places_new_camera(self):
        out = core('av_sync.py', '--project', self.p, '--write'); self.assertNotIn('對時失敗', out)
        c = next(c for c in load(self.p)['podcast']['cameras'] if c.get('role') == 'more')
        self.assertAlmostEqual(c['offset_s'], -A, delta=0.1)
        core('edl_build.py', '--project', self.p, '--sync')
        self.assertAlmostEqual(jload(self.p, 'preview', 'timeline.json')['total_s'], A + B, delta=0.2)

    def test_4_rescan_and_confirm_window_keep_it(self):
        res, _ = run_np('--media', self.media, '--suggest', '--project', self.p)
        R = [r for r in res['rows'] if r['role'] == 'more']
        self.assertEqual(sorted(os.path.basename(r['rel']) for r in R), ['REC002_MIX.wav', 'REC002_Tr1.wav', 'REC002_Tr2.wav', 'WIDE0002.mp4'])
        run_np('--rescan', '--project', self.p)                          # 沒經確認視窗的專案
        pc = load(self.p)['podcast']
        self.assertEqual(sorted(len(j['parts']) for j in pc['audio_joins']), [2, 2, 2])
        self.assertEqual([os.path.basename(c['file']) for c in pc['cameras'] if c.get('role') == 'more'], ['WIDE0002.mp4'])
        items = [{k: r.get(k) for k in ('rel', 'channel', 'stream', 'role', 'speaker', 'of')} for r in run_np('--media', self.media, '--suggest', '--project', self.p)[0]['rows']]   # 視窗原樣按確認
        f = os.path.join(self.d, 'assign.json'); json.dump({'items': items}, open(f, 'w', encoding='utf-8'))
        os.remove(os.path.join(self.p, 'logic.json')); open(os.path.join(self.p, 'logic.json'), 'w').write('{}')
        res, _ = run_np('--rescan', '--project', self.p, '--assign', f)
        self.assertIsNone(res['appended'], '沒有新段落不標記重跑')
        pc2 = load(self.p)['podcast']
        self.assertEqual([j['parts'] for j in pc2['audio_joins']], [j['parts'] for j in pc['audio_joins']])


class OneCamera(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass(); cls.media = os.path.join(cls.d, 'm'); cls.card = os.path.join(cls.d, 'card')
        video(os.path.join(cls.media, 'A0001.mp4'), [FIELD], 0, A, 0); video(os.path.join(cls.card, 'A0002.mp4'), [FIELD], A, A + B, 600)
        cls.p = cls.make('cam', cls.media); fake_done(cls.p)

    def test_append_camera_sound(self):
        f = os.path.join(self.card, 'A0002.mp4').replace('\\', '/'); R = plan(self.p, [f]); self.assertTrue(R[0]['best'])
        r = append(self.p, [{'file': f, 'of': R[0]['best']}]); self.assertTrue(r['ok'] and r['grew'], r)
        pc = load(self.p)['podcast']; j = pc['cam_joins'][0]
        self.assertEqual(j['parts'], ['A0001.mp4', f]); self.assertEqual(pc['main_audio']['file'], j['file'])
        self.assertAlmostEqual(pc['cameras'][0]['offset_s'], -A, delta=0.1)
        self.assertAlmostEqual(jload(self.p, 'talk', 'transcript_extend.json')['from_s'], A, delta=0.1)
        core('edl_build.py', '--project', self.p, '--sync')
        self.assertAlmostEqual(jload(self.p, 'preview', 'timeline.json')['total_s'], A + B, delta=0.2)


class MissedMiddle(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass(); cls.media = os.path.join(cls.d, 'm'); cls.card = os.path.join(cls.d, 'card'); T0 = 10 * 3600 * SR
        os.makedirs(cls.media); os.makedirs(cls.card)
        wav(os.path.join(cls.media, 'R_0001.wav'), [talk(30, 1)], tref=T0)
        wav(os.path.join(cls.media, 'R_0002.wav'), [talk(20, 2)], tref=T0 + 60 * SR)
        wav(os.path.join(cls.card, 'R_0009.wav'), [talk(30, 3)], tref=T0 + 30 * SR)
        wav(os.path.join(cls.card, 'R_0000.wav'), [talk(10, 4)], tref=T0 - 100 * SR)
        wav(os.path.join(cls.card, 'other.wav'), [talk(10, 5), talk(10, 6)])
        cls.p = cls.make('mid', cls.media); fake_done(cls.p)
        assert len(load(cls.p)['podcast']['audio_joins'][0]['parts']) == 2
        cls.f = lambda self, n: os.path.join(cls.card, n).replace('\\', '/')

    def test_1_refuses(self):
        R = plan(self.p, [self.f('R_0000.wav'), self.f('other.wav'), self.f('nope.wav')])
        self.assertEqual([r['reason'] for r in R], ['before', 'format', 'missing'])
        r = append(self.p, [{'file': self.f('other.wav'), 'of': os.path.join(self.media, 'R_0001.wav')}])
        self.assertEqual((r['ok'], r['reason']), (False, 'format')); self.assertNotIn('extra', load(self.p)['media'])

    def test_2_insert(self):
        R = plan(self.p, [self.f('R_0009.wav')]); c = R[0]['candidates'][0]; self.assertEqual((c['at'], c['shifts']), (1, True))
        r = append(self.p, [{'file': R[0]['file'], 'of': R[0]['best']}]); self.assertTrue(r['shifts'])
        j = load(self.p)['podcast']['audio_joins'][0]
        self.assertEqual([os.path.basename(x) for x in j['parts']], ['R_0001.wav', 'R_0009.wav', 'R_0002.wav'])
        self.assertEqual(jload(self.p, 'talk', 'transcript_extend.json'), {'full': True})


class ConfirmWindow(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass(); cls.media = os.path.join(cls.d, 'm'); session(cls.media, 'REC001', V1)
        cls.p = cls.make('win', cls.media)
        items = [{k: r.get(k) for k in ('rel', 'channel', 'stream', 'role', 'speaker', 'of')} for r in run_np('--media', cls.media, '--suggest', '--project', cls.p)[0]['rows']]
        cls.assign = os.path.join(cls.d, 'a.json'); json.dump({'items': items}, open(cls.assign, 'w', encoding='utf-8'))
        run_np('--rescan', '--project', cls.p, '--assign', cls.assign); fake_done(cls.p)
        session(cls.media, 'REC002', V2)                                   # 之後才拷進素材資料夾

    def test_hint_then_confirm(self):
        rows = run_np('--media', self.media, '--suggest', '--project', self.p)[0]['rows']
        H = {r['rel']: r.get('after') for r in rows if r['rel'].startswith('REC002')}
        self.assertEqual({k: v['of'] for k, v in H.items()}, {'REC002_MIX.wav': 'REC001_MIX.wav', 'REC002_Tr1.wav': 'REC001_Tr1.wav', 'REC002_Tr2.wav': 'REC001_Tr2.wav'})
        for r in rows:
            if r.get('after'): r.update(role='more', of=r['after']['of'], channel=None)
        json.dump({'items': [{k: r.get(k) for k in ('rel', 'channel', 'stream', 'role', 'speaker', 'of')} for r in rows]}, open(self.assign, 'w', encoding='utf-8'))
        res = run_np('--rescan', '--project', self.p, '--assign', self.assign)[0]
        self.assertEqual((res['appended']['added'], res['appended']['grew'], res['appended']['shifts']), (3, True, False))
        self.assertEqual(jload(self.p, 'logic.json')['stale_from'], 'sync')
        self.assertAlmostEqual(jload(self.p, 'talk', 'transcript_extend.json')['from_s'], A, delta=0.05)


class SameRecorder(Base):
    """同一台錄音機的各軌接縫要一樣長：不能拿自己的分軌當「別台還在錄」（實機截圖時抓到 Tr1 多留 7.6 秒空檔）"""
    def test_tracks_stay_aligned(self):
        media = os.path.join(self.d, 'm'); session(media, 'REC001', V1); video(os.path.join(media, 'WIDE0001.mp4'), [FIELD], 0, A, 0)
        p = self.make('same', media); session(media, 'REC002', V2); video(os.path.join(media, 'WIDE0002.mp4'), [FIELD], A, A + B, A)
        rows = run_np('--media', media, '--suggest', '--project', p)[0]['rows']
        for r in rows:
            if r.get('after'): r.update(role='more', of=r['after']['of'], channel=None, seq=1000)
        f = os.path.join(self.d, 'a.json'); json.dump({'items': [{k: r.get(k) for k in ('rel', 'channel', 'stream', 'role', 'speaker', 'of', 'seq')} for r in rows]}, open(f, 'w', encoding='utf-8'))
        run_np('--rescan', '--project', p, '--assign', f)
        J = load(p)['podcast']['audio_joins']; self.assertEqual(len(J), 3)
        for j in J: self.assertAlmostEqual(C.wav_meta(j['file'])['nsamp'] / SR, A + B, delta=0.05, msg=j['file'])


STUB = r'''
import runpy, sys, types
class W:
    def __init__(s, a, b, w): s.start, s.end, s.word = a, b, w
class S:
    def __init__(s, a, b, t): s.start, s.end, s.text, s.words = a, b, t, [W(a, b, t)]
class M:
    def transcribe(s, wav, **kw): return [S(1.0, 2.0, '新增的一句話')], None
asr = types.ModuleType('asr'); asr.NO_CUDA = False; asr.load = lambda *a, **k: (M(), 'cpu'); sys.modules['asr'] = asr
q = types.ModuleType('asr_qwen'); q.available = lambda: (False, '測試'); sys.modules['asr_qwen'] = q
script = sys.argv[1]; sys.argv = [script] + sys.argv[2:]; runpy.run_path(script, run_name='__main__')
'''


class Transcript(Base):
    def test_only_new_range(self):
        media = os.path.join(self.d, 'm'); session(media, 'REC001', V1); session(os.path.join(self.d, 'card'), 'REC002', V2)
        p = self.make('tx', media); fake_done(p)
        files = [os.path.join(self.d, 'card', 'REC002_%s.wav' % n).replace('\\', '/') for n in ('MIX', 'Tr1', 'Tr2')]
        append(p, [{'file': r['file'], 'of': r['best']} for r in plan(p, files)])
        stub = os.path.join(self.d, 'stub.py'); open(stub, 'w', encoding='utf-8').write(STUB)
        r = subprocess.run([PY, '-I', '-X', 'utf8', stub, os.path.join(ROOT, 'core', 'talk_transcribe_mix.py'), '--project', p], capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1500:])
        mix = jload(p, 'talk', 'transcript_mix.json')
        self.assertEqual([g['t'] for g in mix], ['原句', '第二句', '新增的一句話']); self.assertAlmostEqual(mix[-1]['s'], A + 1.0, delta=0.1)
        per = [g for sp in load(p)['podcast']['speakers'] for g in jload(p, 'talk', 'transcript_%s.json' % sp['name'])]
        self.assertEqual(sum(g['t'] == '改過的字' for g in per), 2, '改過的字保留'); self.assertEqual(sum(g['t'] == '新增的一句話' for g in per), 1)
        self.assertFalse(os.path.exists(os.path.join(p, 'talk', 'transcript_extend.json')))


if __name__ == '__main__': unittest.main(verbosity=2)
