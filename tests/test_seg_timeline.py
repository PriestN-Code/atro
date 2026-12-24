"""ivp1（2026-12-03，研究_訪談多段素材 §五 P1）：多段素材的三個小錯。
python -I -X utf8 tests/test_seg_timeline.py   （需要 numpy、ffmpeg）
夾具全合成、幾十秒長（情境縮短自研究的 S1／S3）。
① 還沒跑分析前的原始時間軸：長度涵蓋主混音與每一台的續錄段（不是全景第一檔）；第一台沒畫面的段落換別台／黑畫面；
   機位原始 EDL、即時四格、--sync 模式同樣接上續錄段；比時間軸短的收音補靜音。
② 偏移還沒量到的續錄段（offset_s 空值）不蓋任何畫面。
③ 建專案建議：全景挑選與「同場長度」看整串續錄的長度，不看單檔。"""
import json, os, re, shutil, subprocess, sys, tempfile, unittest
import numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core')); sys.path.insert(0, os.path.join(ROOT, 'tests'))
import common as C
from test_rec_join import wav, video, talk, run_np, SR

PY = sys.executable


def core(script, proj, *a):
    r = subprocess.run([PY, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', script), '--project', proj] + list(a), capture_output=True, text=True, encoding='utf-8', cwd=ROOT)
    if r.returncode: raise AssertionError(r.stdout[-800:] + r.stderr[-1500:])
    return r.stdout


def entries(path):
    """EDL → 每個 stream 的 [(檔名, 起, 長)]"""
    out = [[]]
    for ln in open(path, encoding='utf-8').read().splitlines()[1:]:
        if ln == '!new_stream': out.append([]); continue
        m = re.match(r'%\d+%(.*),([\d.]+),([\d.]+)$', ln); out[-1].append((os.path.basename(m[1]), float(m[2]), float(m[3])))
    return out


class SegPieces(unittest.TestCase):
    PC = {'cameras': [{'file': 'A2', 'role': 'more', 'of': 'A1', 'offset_s': None}]}
    DUR = staticmethod(lambda f: {'A1': 20.0, 'A2': 20.0}[f])

    def test_unknown_offset_covers_nothing(self):
        self.assertEqual(C.seg_pieces(self.PC, 'A1', 0.0, 30.0, self.DUR), [(0.0, 30.0, 'A1')])
        self.assertEqual(C.lane_parts(self.PC, 'A1', 0, 300, 10, self.DUR), [(0, 300, 'A1')])
        self.assertEqual(C.cam_cover(self.PC, 'A1', 0.0, self.DUR), [(0.0, 20.0, 'A1', 0.0)])

    def test_zero_offset_is_a_real_offset(self):
        pc = {'cameras': [dict(self.PC['cameras'][0], offset_s=0.0)]}
        self.assertEqual(C.seg_pieces(pc, 'A1', 0.0, 10.0, self.DUR), [(0.0, 10.0, 'A2')])

    def test_cover_with_gap(self):
        pc = {'cameras': [dict(self.PC['cameras'][0], offset_s=-30.0)]}
        self.assertEqual(C.cam_cover(pc, 'A1', 2.0, self.DUR), [(-2.0, 18.0, 'A1', 2.0), (30.0, 50.0, 'A2', -30.0)])


class RawTimeline(unittest.TestCase):
    """錄音機 50 秒（兩段接好的主混音）；全景 A：A1＝0～28 秒、續錄 A2＝30～48 秒；特寫 B：B1＝0～20 秒、續錄 B2＝25～46 秒"""
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp(prefix='ivp1_'); m = os.path.join(cls.d, 'media'); os.makedirs(m)
        wav(os.path.join(m, 'mix.wav'), [talk(50, 1)])
        wav(os.path.join(m, 'mic.wav'), [talk(30, 2)])
        for n, L in (('A1', 28), ('A2', 18), ('B1', 20), ('B2', 21)): video(os.path.join(m, n + '.mp4'), L)
        cls.media = m

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.d, ignore_errors=True)

    def project(self, name, a2=-30.0, b2=-25.0):
        p = os.path.join(self.d, name); os.makedirs(p)
        spec = {'media': {'dir': self.media}, 'output': {'width': 160, 'height': 90, 'fps_num': 10, 'fps_den': 1}, 'podcast': {
            'main_audio': {'file': os.path.join(self.media, 'mix.wav')}, 'wide': {'camera': 'A1.mp4', 'offset_s': 0.0},
            'speakers': [{'name': 'S', 'camera': 'B1.mp4', 'camera_offset_s': 0.0, 'audio': {'file': os.path.join(self.media, 'mic.wav')}}],
            'cameras': [{'file': 'A2.mp4', 'role': 'more', 'of': 'A1.mp4', 'offset_s': a2}, {'file': 'B2.mp4', 'role': 'more', 'of': 'B1.mp4', 'offset_s': b2}]}}
        json.dump(spec, open(os.path.join(p, 'project.json'), 'w', encoding='utf-8'), ensure_ascii=False)
        return p

    def timeline(self, p): return json.load(open(os.path.join(p, 'preview', 'timeline.json'), encoding='utf-8'))

    def at(self, T, t):
        c = next(c for c in T['clips'] if c['tl_s'] - 1e-6 <= t < c['tl_s'] + c['dur_s'] - 1e-6)
        return os.path.basename(c['source'] or 'blank'), round(c['in_s'] + (t - c['tl_s']), 1) if c['source'] else None

    def test_raw_covers_all_segments(self):
        p = self.project('p1'); core('edl_build.py', p); T = self.timeline(p)
        self.assertTrue(T['raw']); self.assertAlmostEqual(T['total_s'], 50.0, delta=0.15)
        self.assertEqual(self.at(T, 10), ('A1.mp4', 10.0))
        self.assertEqual(self.at(T, 29), ('B2.mp4', 4.0))                # 全景停錄的空檔：特寫的續錄段有畫面
        self.assertEqual(self.at(T, 40), ('A2.mp4', 10.0))
        self.assertEqual(self.at(T, 49)[0], 'blank')                     # 兩台都停了、錄音機還在錄
        v, mix, mic = entries(os.path.join(p, 'preview', 'timeline.edl'))[:3]
        self.assertAlmostEqual(sum(e[2] for e in v), 50.0, delta=0.2)
        self.assertAlmostEqual(sum(e[2] for e in mix), 50.0, delta=0.2)
        self.assertEqual([e[0] for e in mic], ['mic.wav', 'black.mp4'])   # 30 秒的收音後面補靜音
        a, b = (next(c for c in T['cams'] if c['key'] == k) for k in ('wide', 'S'))
        self.assertEqual([e[0] for e in entries(os.path.join(p, a['edl']))[0]], ['A1.mp4', 'black.mp4', 'A2.mp4'])
        self.assertAlmostEqual(a['duration_s'], 48.0, delta=0.15)
        self.assertEqual([e[0] for e in entries(os.path.join(p, b['edl']))[0]], ['B1.mp4', 'black.mp4', 'B2.mp4'])
        g = entries(os.path.join(p, T['grid']['edl']))
        self.assertEqual([e[0] for e in g[0]], ['A1.mp4', 'black.mp4', 'A2.mp4'])
        self.assertEqual(T['grid']['web'], [])
        self.assertAlmostEqual(T['grid']['duration_s'], 50.0, delta=0.15)
        before = open(os.path.join(p, 'talk', 'cutlist_manual.json'), encoding='utf-8').read(); os.utime(os.path.join(p, 'talk', 'cutlist_manual.json'), (1, 1))
        core('edl_build.py', p)                                          # 沒變不重產
        self.assertEqual(os.path.getmtime(os.path.join(p, 'talk', 'cutlist_manual.json')), 1)
        self.assertEqual(before, open(os.path.join(p, 'talk', 'cutlist_manual.json'), encoding='utf-8').read())

    def test_no_black_frame_at_segment_start(self):
        p = self.project('p5', a2=-30.04); core('edl_build.py', p)       # 續錄段起點不在整格上
        cl = json.load(open(os.path.join(p, 'talk', 'cutlist_manual.json'), encoding='utf-8'))['clips']
        i = next(i for i, c in enumerate(cl) if c['source'] == 'A2.mp4'); self.assertNotEqual(cl[i - 1]['source'], None, cl)

    def test_unaligned_segments_cover_nothing(self):
        p = self.project('p2', a2=None, b2=None); core('edl_build.py', p); T = self.timeline(p)
        self.assertAlmostEqual(T['total_s'], 50.0, delta=0.15)           # 主混音長度照樣算
        self.assertEqual(self.at(T, 5), ('A1.mp4', 5.0))
        self.assertEqual({os.path.basename(c['source'] or 'blank') for c in T['clips']}, {'A1.mp4', 'blank'})
        p2 = self.project('p2b', a2=None); core('edl_build.py', p2); T2 = self.timeline(p2)
        self.assertEqual(self.at(T2, 5), ('A1.mp4', 5.0))

    def test_realign_regenerates(self):
        p = self.project('p3', a2=None, b2=None); core('edl_build.py', p)
        spec = json.load(open(os.path.join(p, 'project.json'), encoding='utf-8'))
        spec['podcast']['cameras'][0]['offset_s'] = -30.0
        json.dump(spec, open(os.path.join(p, 'project.json'), 'w', encoding='utf-8'), ensure_ascii=False)
        core('edl_build.py', p); self.assertEqual(self.at(self.timeline(p), 40), ('A2.mp4', 10.0))

    def test_sync_mode(self):
        p = self.project('p4'); core('edl_build.py', p, '--sync'); T = self.timeline(p)
        self.assertTrue(T['sync_mode']); self.assertAlmostEqual(T['total_s'], 50.0, delta=0.15)
        self.assertEqual({(os.path.basename(c['source']), round(c['tl_s'])) for c in T['clips']}, {('A1.mp4', 0), ('A2.mp4', 30), ('B1.mp4', 0), ('B2.mp4', 25)})
        self.assertAlmostEqual(sum(e[2] for e in entries(os.path.join(p, 'preview', 'timeline.edl'))[0]), 50.0, delta=0.2)


class Suggest(unittest.TestCase):
    def test_wide_and_length_use_whole_chain(self):
        """A 機切 3 檔（每檔 24 秒、共 72），B 機一支 66 秒，錄音機 70 秒：全景＝A（以前挑單檔最長的 B），麥克風不報長度差很多"""
        d = tempfile.mkdtemp(prefix='ivp1s_')
        try:
            for i in range(3): video(os.path.join(d, 'A%04d.mp4' % (i + 1)), 24, '2026-11-20T10:%02d:%02dZ' % divmod(i * 24, 60))
            video(os.path.join(d, 'B0001.mp4'), 66, '2026-11-20T10:00:05Z')
            wav(os.path.join(d, 'mix.wav'), [talk(70, 1)]); wav(os.path.join(d, 'mic1.wav'), [talk(70, 2)])
            res, _ = run_np('--media', d, '--suggest', '--mode', 'talk')
            R = {r['rel']: r for r in res['rows']}
            self.assertEqual(R['A0001.mp4']['role'], 'wide', R['A0001.mp4'])
            self.assertEqual([R['A%04d.mp4' % i]['role'] for i in (2, 3)], ['more', 'more'])
            self.assertEqual(R['B0001.mp4']['role'], 'close')
            for n in ('A0001.mp4', 'B0001.mp4', 'mic1.wav'): self.assertNotIn('長度', R[n]['reason'], n)
        finally: shutil.rmtree(d, ignore_errors=True)


if __name__ == '__main__': unittest.main()
