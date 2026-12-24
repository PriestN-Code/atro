"""ivp3（2026-12-03，研究_訪談多段素材 §五 P3＋S3／S6）。
python -I -X utf8 tests/test_ivp3.py   （需要 numpy、ffmpeg：~/venvs/editdesk/bin/python）
夾具全合成、幾十秒長：
① 沒有時間資料的連號錄音檔：聲道 ≥3 或兩檔長度不同＝建議續錄（標黃）；長度相同＝分軌；只差軌號的不接
② 錄音停了再錄：別的設備那段仍在錄＝留空（長度照它量），全部都停了＝直接相接
③④ 只有相機：講話者候選（標黃、不自動定案）；2 stream×2ch、1 stream×4ch（含混音軌／無聲軌／同一支麥）、相機只有 1 軌；
   確認視窗送回的指派寫進專案、重開認得；左右指派可以只用一邊"""
import json, os, shutil, sys, tempfile, unittest
import numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core')); sys.path.insert(0, os.path.join(ROOT, 'tests'))
import common as C
from test_rec_join import wav, talk, noise, video, run_np, sh, FF, SR

DUR = 40.0
A, B = talk(DUR, 1), talk(DUR, 2)
ROOM = (A + B) * 0.25 + noise(DUR, -55, 3)


def camera(path, streams, dur=DUR):
    """streams＝[[聲道…]…]：每個清單是一條音訊 stream"""
    os.makedirs(os.path.dirname(path), exist_ok=True); ins, maps = [], []
    for i, ch in enumerate(streams):
        w = path + '.%d.wav' % i; wav(w, ch); ins += ['-i', w]; maps += ['-map', '%d:a' % (i + 1)]
    sh([FF, '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=gray:s=160x90:r=24:d=%g' % dur] + ins + ['-map', '0:v'] + maps + ['-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'pcm_s16le', '-shortest', path])
    for i in range(len(streams)): os.remove(path + '.%d.wav' % i)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.d = tempfile.mkdtemp(prefix='ivp3_')

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.d, ignore_errors=True)

    def sug(self, media, *extra):
        return run_np('--suggest', '--media', media, '--mode', 'talk', *extra)[0]

    def build(self, media, name, items=None):
        extra = []
        if items is not None:
            f = os.path.join(self.d, name + '.json'); json.dump({'items': items}, open(f, 'w', encoding='utf-8')); extra = ['--assign', f]
        res, _ = run_np('--media', media, '--mode', 'talk', '--dir', os.path.join(self.d, 'pj_' + name), *extra)
        return res, C.load_json(os.path.join(res['project'], 'project.json'))


def cam_rows(j): return {r['trk']: r for r in j['rows'] if r.get('trk')}


class Judge(unittest.TestCase):
    def a(self, name, ch, secs): return {'name': name, 'sr': SR, 'channels': ch, 'bits': 24, 'nsamp': int(secs * SR), 'dur': secs, 'size': 10 ** 6}

    def test_no_time_data(self):
        J = C.cont_judge
        for a, b in ((self.a('P_1.WAV', 4, 20), self.a('P_2.WAV', 4, 9)), (self.a('P_1.WAV', 14, 20), self.a('P_2.WAV', 14, 20)), (self.a('r_1.WAV', 1, 20), self.a('r_2.WAV', 1, 9))):
            j = J(a, b); self.assertEqual((j['rel'], j['conf'], j.get('blind')), ('seamless', 0.55, True), (a['name'], a['channels']))
        self.assertEqual(J(self.a('r_1.WAV', 2, 20), self.a('r_2.WAV', 2, 20))['rel'], 'track')
        self.assertNotIn(J(self.a('S_Tr1.WAV', 1, 20), self.a('S_Tr2.WAV', 1, 9))['rel'], ('seamless', 'gap'))     # 只差軌號
        self.assertNotIn(J(self.a('mic1.WAV', 1, 20), self.a('mic2.WAV', 1, 9))['rel'], ('seamless', 'gap'))
        self.assertEqual(J(self.a('S_Tr1_0001.WAV', 1, 20), self.a('S_Tr1_0002.WAV', 1, 9))['rel'], 'seamless')    # 同一軌被切段照接


class RecGap(Base):
    """4 聲道錄音機、沒有時間資料、停了再錄（研究 S3）"""
    L1, GAP, L2 = 30.0, 12.0, 24.0

    def make(self, name, cam_continuous):
        total = self.L1 + self.GAP + self.L2; X, Y = talk(total, 21), talk(total, 22); field = X + Y
        d = os.path.join(self.d, name); os.makedirs(d); cut = lambda c, a, b: c[int(a * SR):int(b * SR)]
        P = [X, Y, talk(total, 23), talk(total, 24)]; s2 = self.L1 + self.GAP
        wav(os.path.join(d, 'REC_1.WAV'), [cut(c, 0, self.L1) for c in P]); wav(os.path.join(d, 'REC_2.WAV'), [cut(c, s2, total) for c in P])
        spans = [('Wide.MP4', 0, total)] if cam_continuous else [('C0001.MP4', 0, self.L1), ('C0002.MP4', s2, total)]
        for n, a, b in spans:
            camera(os.path.join(d, n), [[cut(field + talk(total, 23) + talk(total, 24), a, b)]], b - a)
        return d

    def check(self, d, name, want):
        j = self.sug(d); aud = [r for r in j['rows'] if r['kind'] == 'audio' and r.get('stream') is None]
        more = [r for r in aud if r['role'] == 'more']
        self.assertEqual([(r['name'], r['of']) for r in more], [('REC_2.WAV', 'REC_1.WAV')]); self.assertLess(more[0]['conf'], j['low_conf'])
        self.assertEqual(len([r for r in aud if r['role'] in ('speaker', 'main') and r['name'] == 'REC_2.WAV']), 0)
        res, spec = self.build(d, name); f = spec['podcast']['audio_joins'][0]['file']
        self.assertAlmostEqual(C.wav_meta(f)['nsamp'] / SR, want, delta=0.1, msg=res['notes'])
        m = os.path.getmtime(f); run_np('--project', res['project'], '--rescan'); self.assertEqual(os.path.getmtime(f), m, '素材沒變不重做')

    def test_other_device_recording_keeps_gap(self): self.check(self.make('keep', True), 'keep', self.L1 + self.GAP + self.L2)

    def test_all_stopped_joins(self): self.check(self.make('stop', False), 'stop', self.L1 + self.L2)


class CameraOnly(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.s22 = os.path.join(cls.d, 's22'); camera(os.path.join(cls.s22, 'C0001.mov'), [[ROOM, ROOM * 0.9], [A, B]])
        cls.c4 = os.path.join(cls.d, 'c4'); camera(os.path.join(cls.c4, 'C0001.mov'), [[(A + B) * 0.7, A, B, noise(DUR)]])
        cls.mx = os.path.join(cls.d, 'mx'); camera(os.path.join(cls.mx, 'C0001.mov'), [[(A + B) * 0.6, (A + B) * 0.55 + noise(DUR, -60, 5), A, B]])
        cls.dup = os.path.join(cls.d, 'dup'); camera(os.path.join(cls.dup, 'C0001.mov'), [[A, A * 0.1, B, np.zeros(int(DUR * SR))]])
        cls.c1 = os.path.join(cls.d, 'c1'); camera(os.path.join(cls.c1, 'C0001.mov'), [[A + B]])

    def roles(self, j): return {k: (r['stream'], r['channel'], r['role']) for k, r in cam_rows(j).items()}

    def test_two_streams_two_channels(self):
        j = self.sug(self.s22)
        self.assertEqual(self.roles(j), {1: (0, 0, 'unused'), 2: (0, 1, 'unused'), 3: (1, 0, 'speaker'), 4: (1, 1, 'speaker')})
        R = cam_rows(j); self.assertIn('機頂麥', R[1]['reason']); self.assertIn('同一支麥', R[2]['reason'])
        for r in R.values(): self.assertLess(r['conf'], j['excl_conf'] if r['role'] == 'unused' else j['low_conf'])          # 候選一律標黃
        res, spec = self.build(self.s22, 's22'); pc = spec['podcast']
        self.assertEqual([(s['audio']['stream'], s['audio']['channel']) for s in pc['speakers']], [(1, 0), (1, 1)]); self.assertTrue(pc['main_audio'].get('auto'))
        self.assertTrue(spec['import_pending']['n'])                                                                         # 沒經視窗＝待確認
        a = C.spk_audio(spec, res['project'], pc['speakers'][1]); self.assertEqual((a['stream'], a['channel']), (None, None))   # 第 2 條音軌取出來（預覽只認第一條）

    def test_four_channels(self):
        j = self.sug(self.c4)
        self.assertEqual(self.roles(j), {1: (0, 0, 'unused'), 2: (0, 1, 'speaker'), 3: (0, 2, 'speaker'), 4: (0, 3, 'unused')})
        R = cam_rows(j); self.assertIn('像混音', R[1]['reason']); self.assertTrue(R[4]['silent'])

    def test_four_channels_stereo_mix(self):
        j = self.sug(self.mx)
        self.assertEqual([r['role'] for _, r in sorted(cam_rows(j).items())], ['main', 'main', 'speaker', 'speaker'])
        _, spec = self.build(self.mx, 'mx'); ma = spec['podcast']['main_audio']
        self.assertEqual((ma['channels'], ma['stream'], ma.get('auto')), ([0, 1], 0, None))

    def test_same_mic_twice(self):
        R = cam_rows(self.sug(self.dup)); self.assertEqual([R[k]['role'] for k in (1, 2, 3, 4)], ['speaker', 'unused', 'speaker', 'unused'])
        self.assertIn('同一支麥', R[2]['reason']); self.assertTrue(R[4]['silent'])

    def test_one_track(self):
        j = self.sug(self.c1); R = cam_rows(j)
        self.assertEqual(self.roles(j), {1: (0, None, 'speaker')}); self.assertLess(R[1]['conf'], j['low_conf'])
        res, spec = self.build(self.c1, 'c1'); self.assertEqual(len(spec['podcast']['speakers']), 1)
        self.assertTrue(C.main_audio(spec, res['project']))

    def test_user_assignment_roundtrip(self):
        items = [{'rel': 'C0001.mov', 'channel': None, 'role': 'wide', 'speaker': ''}] + [{'rel': 'C0001.mov', 'stream': 0, 'channel': c, 'role': r, 'speaker': n} for c, r, n in ((0, 'unused', ''), (1, 'unused', ''), (2, 'speaker', '來賓'), (3, 'unused', ''))]
        res, spec = self.build(self.c4, 'pick', items); pc = spec['podcast']
        self.assertEqual([(s['name'], s['audio']['channel']) for s in pc['speakers']], [('來賓', 2)])
        self.assertEqual((pc['main_audio']['channel'], pc['main_audio']['stream']), (2, 0))                 # 唯一收音＝某一聲道：主混音寫明
        self.assertTrue(C.main_audio(spec, res['project']).endswith('main_aligned.wav'))
        j, _ = run_np('--suggest', '--project', res['project'])
        self.assertEqual([r['role'] for _, r in sorted(cam_rows(j).items())], ['unused', 'unused', 'speaker', 'unused'])

    def test_one_side_of_stereo_split(self):
        items = [{'rel': 'C0001.mov', 'channel': None, 'role': 'wide', 'speaker': '', 'vs': {'on': True, 'L': '', 'R': '來賓'}}]
        _, spec = self.build(self.s22, 'side', items); self.assertEqual([(s['name'], s['audio']['channel']) for s in spec['podcast']['speakers']], [('來賓', 1)])

    def test_with_recorder_no_preselect(self):
        d = os.path.join(self.d, 'rec'); shutil.copytree(self.c4, d); wav(os.path.join(d, 'lav.WAV'), [A])
        j = self.sug(d); self.assertEqual({r['role'] for r in cam_rows(j).values()}, {'unused'})


if __name__ == '__main__':
    unittest.main(verbosity=2)
