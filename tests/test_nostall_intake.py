# -*- coding: utf-8 -*-
"""-77 戊：建專案不因時間丟掉續錄。Windows 實測情境（收檔時間／時鐘歸零／早 3 小時／隔天 00:05／大空檔）。
純函式＋一次 new_project 實跑（lavfi 假素材，需要 ffmpeg）。用法：python -X utf8 -m unittest tests.test_nostall_intake"""
import datetime as dt, json, os, shutil, subprocess, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, os.path.join(ROOT, 'core'))
import common as C

T0 = dt.datetime(2026, 12, 17, 6, 27, 32)


def v(name, dur, start, w=1920, h=1080, fps=24.0):
    return {'name': name, 'rel': name, 'dur': float(dur), 'start': start.isoformat() if start else '', 'w': w, 'h': h, 'fps': fps, 'device': ''}


def judge(second_start, a='20261217_A7S_0101.mp4', b='20261217_A7S_0102.mp4', da=200, db=340, first=T0):
    return C.cont_judge(v(a, da, first), v(b, db, second_start), 'video')


class Judge(unittest.TestCase):
    def cont(self, j): self.assertIn(j['rel'], ('seamless', 'gap'), j)
    def test_normal_gap(self):
        j = judge(T0 + dt.timedelta(seconds=260)); self.cont(j); self.assertAlmostEqual(j['gap_s'], 60)
    def test_end_time(self):                                  # 寫的是收檔時間：開始時間算出負的空檔
        j = judge(T0 + dt.timedelta(seconds=400), da=340, db=140); self.cont(j)
    def test_clock_reset(self):
        j = judge(dt.datetime(2000, 1, 1, 0, 0, 30)); self.cont(j); self.assertTrue(j.get('blind'))
    def test_three_hours_early(self):
        j = judge(T0 - dt.timedelta(hours=3)); self.cont(j); self.assertTrue(j.get('blind'))
    def test_next_day(self):
        j = judge(dt.datetime(2026, 12, 18, 0, 5)); self.cont(j); self.assertTrue(j.get('blind'))
    def test_big_gap(self):
        for g in (240, 300, 2400):
            self.cont(judge(T0 + dt.timedelta(seconds=200 + g)))
    def test_overlap_is_two_cameras(self):
        self.assertIsNone(judge(T0 + dt.timedelta(seconds=30), da=500, db=480)['rel'])
    def test_no_time(self):
        self.cont(judge(None, first=None))
    def test_no_time_same_length_or_human_names(self):
        self.assertIsNone(judge(None, first=None, da=300, db=300)['rel'])
        self.assertIsNone(judge(None, first=None, a='cam_1.mp4', b='cam_2.mp4')['rel'])
        self.assertIsNone(judge(T0 - dt.timedelta(hours=3), a='cam_1.mp4', b='cam_2.mp4')['rel'])


FF = shutil.which('ffmpeg')


@unittest.skipUnless(FF, '沒有 ffmpeg')
class Suggest(unittest.TestCase):
    """建專案整段：v3（時鐘亂掉）＋一支別場的不連號檔"""
    FILES = {'A_0101.mp4': (198, '2026-12-17T06:27:32'), 'A_0102.mp4': (338, '2000-01-01T00:00:30'),
             'B_0201.mp4': (195, '2026-12-17T06:30:03'), 'B_0202.mp4': (100, '2026-12-17T03:30:03'),
             'C_0301.mp4': (361, '2026-12-17T06:28:28'), 'C_0302.mp4': (141, '2026-12-18T00:05:00'),
             'other.mp4': (250, '2026-12-10T10:00:00')}

    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp(prefix='nostall_'); cls.m = os.path.join(cls.d, 'media'); os.makedirs(cls.m)
        for k, (f, (dur, ct)) in enumerate(cls.FILES.items()):
            subprocess.run([FF, '-v', 'error', '-nostdin', '-f', 'lavfi', '-i', 'color=c=black:s=64x36:r=12:d=%d' % dur, '-f', 'lavfi', '-i', 'anoisesrc=r=8000:a=0.2:seed=%d:d=%d' % (k + 1, dur),
                            '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-metadata', 'creation_time=%sZ' % ct, os.path.join(cls.m, f)], check=True)

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.d, ignore_errors=True)

    def run_np(self, *a):
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'new_project.py'), '--media', self.m, '--mode', 'talk', *a], capture_output=True, text=True, encoding='utf-8', errors='replace')
        self.assertEqual(r.returncode, 0, r.stderr[-800:]); return json.loads(r.stdout.strip().splitlines()[-1])

    def test_nothing_dropped_and_other_session_is_pending(self):
        rows = {x['rel']: x for x in self.run_np('--suggest')['rows'] if x['kind'] == 'video'}
        for f in self.FILES:
            if f != 'other.mp4': self.assertNotEqual(rows[f]['role'], 'unused', '%s：%s' % (f, rows[f]['reason']))
        for f in ('A_0102.mp4', 'B_0202.mp4', 'C_0302.mp4'):
            self.assertEqual(rows[f]['role'], 'more', rows[f]['reason']); self.assertLess(rows[f]['conf'], 0.6)
        out = self.run_np('--dir', os.path.join(self.d, 'proj'))
        with open(os.path.join(out['project'], 'project.json'), encoding='utf-8') as h: pj = json.load(h)
        pend = [x['rel'] for x in pj['import_pending']['items'] if x['role'] == 'unused']
        self.assertIn('other.mp4', pend)


if __name__ == '__main__':
    unittest.main()
