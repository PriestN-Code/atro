# -*- coding: utf-8 -*-
"""-77 第四輪 g1：對時與素材不丟。每一組拿修改前的程式跑都會失敗。
python -X utf8 -m unittest tests.test_g1_media.<類別>（要 numpy、ffmpeg；各類別互不相干，可以同時跑）
Free／FreeSync ① 沒有指定講話者的相機（第 4 台）：量偏移、上時間軸、當替補；對不上的列待確認
Motion ② 看內容切機位：續錄檔也分析；比時間軸晚開錄的那台，動作時間要對
Stall／StallSync ③ 讀素材太久沒有進度：停掉、白話、列待確認，不卡流程
Jump／JumpSync ④ 錄音中間漏掉一段：提醒在哪裡、差幾秒；正常素材與時鐘漂移不誤報"""
import json, os, shutil, subprocess, sys, tempfile, time, unittest, wave
from unittest import mock
import numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE = os.environ.get('SYNC_CORE') or os.path.join(ROOT, 'core')
sys.path.insert(0, os.path.join(ROOT, 'tests')); sys.path.insert(0, CORE)
import common as C  # noqa: E402
import test_sync_bigoffset as B  # noqa: E402
import test_timeline_cover as TC  # noqa: E402
SLEEP = [sys.executable, '-c', 'import time; time.sleep(600)']


def pod(P): return C.load_json(os.path.join(P, 'project.json'))['podcast']


class Free(unittest.TestCase):
    """第 4 台上時間軸、當替補、進交棒檔"""
    @classmethod
    def setUpClass(cls): TC.Cover.setUpClass(); cls.t = TC.Cover('test_restart_no_black')

    @classmethod
    def tearDownClass(cls): TC.Cover.tearDownClass()

    def proj(self, name, **cam):
        t = self.t; more = [dict({'file': 'W60.mp4', 'offset_s': 0.0}, **cam)]                        # 甲、乙的相機 20／12.5 秒就停，只有沒指定給人的這台錄滿 60 秒
        return t.project(name, t.pod(a='B1.mp4', ao=0.0, b='C2.mp4', bo=0.0, wide='', more=more))

    def test_fills_and_is_handed_off(self):
        t = self.t; p = self.proj('free'); cl = t.cut(p)
        self.assertLess(t.black(cl), 0.1, '第 4 台一直在錄，不該有黑畫面')
        self.assertEqual(t.at(cl, 40)['source'], 'W60.mp4'); self.assertEqual(t.at(cl, 40)['camera'], 'cam:W60.mp4'); t.in_file(cl); t.handoff(p)
        ex = os.path.join(p, 'exports')
        for f in os.listdir(ex):
            if f.endswith(('.xml', '.fcpxml')): self.assertIn('W60.mp4', open(os.path.join(ex, f), encoding='utf-8').read(), f)

    def test_offset_is_used(self):
        """偏移 −5：錄音機 40 秒＝它的 35 秒"""
        t = self.t; p = self.proj('freeoff', offset_s=-5.0); cl = t.cut(p)
        a, b, c = next(x for x in t.spans(cl) if x[0] <= 40 < x[1]); self.assertEqual(c['source'], 'W60.mp4'); self.assertAlmostEqual(c['in_s'] - c['src_s'], -5.0, delta=0.05)

    def test_unsure_is_not_used(self):
        t = self.t; p = self.proj('freered', sync_src='guess'); cl = t.cut(p)
        self.assertFalse([c for c in cl if c.get('source') == 'W60.mp4'], '位置沒把握的不能自動用')

    def test_groups(self):
        pc = {'speakers': [{'name': '甲', 'camera': 'a.mp4'}], 'wide': {'camera': 'w.mp4'}, 'cameras': [{'file': 'a.mp4', 'offset_s': 0}, {'file': 'x/d.mp4', 'offset_s': 3.0, 'drift_ppm': 40.0}, {'file': 'e.mp4', 'offset_s': None}, {'file': 'u.mp4', 'offset_s': 1, 'role': 'unused'}]}
        self.assertEqual([(g['key'], g['source'], g['offset_s'], g['speakers']) for g in C.cam_groups(pc)], [('甲', 'a.mp4', 0.0, ['甲']), ('cam:d.mp4', 'x/d.mp4', 3.0, [])])
        self.assertFalse(C.cam_unsure(pc, 'x/d.mp4')); pc['sync_fix'] = {'cam:d.mp4': {'mode': 'ignore'}}; self.assertTrue(C.cam_unsure(pc, 'x/d.mp4'))


class Lab(unittest.TestCase):
    def setUp(self): self.d = tempfile.mkdtemp(prefix='g1_'); self.sc = B.Scene(260, 5)
    def tearDown(self): shutil.rmtree(self.d, True)

    def make(self, cams, mix=None, free=()):
        """cams＝[(檔, 聲道, 起, 迄)]：前兩支＝A、B 的相機；free＝沒有指定給人的"""
        md = os.path.join(self.d, 'm'); os.makedirs(md)
        for n, ch, a, b in list(cams) + list(free): self.sc.write(os.path.join(md, n), ch, a, b)
        self.sc.write(os.path.join(md, 'mix.wav'), ['mix'], 20, 260)
        if mix: mix(os.path.join(md, 'mix.wav'))
        sp = [{'name': n, 'camera': c[0], 'camera_offset_s': 0.0} for n, c in zip('AB', cams)]
        return B.project(self.d, md, 'p', sp, main=os.path.join(md, 'mix.wav'), cameras=[{'file': c[0], 'offset_s': None} for c in list(cams) + list(free)])


class FreeSync(Lab):
    def test_measured_written_and_told(self):
        p = self.make([('A.mp4', ['room'], 15, 255), ('B.mp4', ['room'], 12, 250)], free=[('D.mp4', ['room'], 30, 255), ('E.mp4', ['quiet'], 25, 255)])
        r, res, _ = B.sync(p); self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1500:]); P = pod(p); by = {c['file']: c for c in P['cameras']}
        self.assertAlmostEqual(by['D.mp4']['offset_s'], -10.0, delta=0.05); self.assertNotIn('sync_src', by['D.mp4']); self.assertIn('D.mp4', r.stdout)
        self.assertIn('D.mp4', [g['source'] for g in C.cam_groups(P)])
        u = (P.get('sync_unsure') or {}).get('cam:E.mp4'); self.assertTrue(u, '對不上的第 4 台要列待確認：%s' % P.get('sync_unsure')); self.assertEqual(u['file'], 'E.mp4'); self.assertTrue(C.cam_unsure(P, 'E.mp4'))


class Motion(unittest.TestCase):
    def setUp(self): self.d = tempfile.mkdtemp(prefix='g1m_')
    def tearDown(self): shutil.rmtree(self.d, True)

    def run_motion(self, more, off, total, start=0.0, fail=()):
        import mp_face as M
        md = os.path.join(self.d, 'm'); p = os.path.join(self.d, 'p'); os.makedirs(md, exist_ok=True); os.makedirs(os.path.join(p, 'proxy'), exist_ok=True); L = {'a1.mp4': 20.0, 'a2.mp4': 30.0}
        for f in L: open(os.path.join(md, f), 'wb').write(b'x' + f.encode())
        open(os.path.join(p, 'proxy', 'a2px.mp4'), 'wb').write(b'px'); C.save_json(os.path.join(p, 'proxy', 'proxies.json'), {'cams': [], 'more': [{'source': 'a2.mp4', 'proxy': 'proxy/a2px.mp4'}]})
        spec = {'media': {'dir': md}, 'podcast': {'speakers': [{'name': '甲', 'camera': 'a1.mp4', 'camera_offset_s': off}], 'cameras': more}}; calls = []

        def fake(video, t0, t1, src_of, tools, progress=None, workers=1):                             # 每一點記下「檔、檔裡第幾秒」；同 analyze_cam：第一張＝檔案 max(0, src_of(t0))
            n = os.path.basename(video); calls.append(n); f0 = max(0.0, src_of(t0)); ln = 30.0 if n.startswith('a2') else 20.0
            if n in fail: raise RuntimeError('讀不出來')
            return [{'t': round(t0 + i * M.STEP, 3), 'f': 1, 'at': (n, round(f0 + i * M.STEP, 3))} for i in range(int(np.ceil((t1 - t0) / M.STEP))) if f0 + i * M.STEP < ln], 'yunet', 'sw'
        mods = {k: mock.MagicMock(__version__='x') for k in ('cv2', 'mediapipe')}; paths = {}
        with mock.patch.dict(sys.modules, mods), mock.patch.object(M, 'ensure_models', lambda *a, **k: {'errors': {}}), mock.patch.object(M, 'analyze_cam', fake), mock.patch.object(C, 'media_dur', lambda f, *a: L.get(os.path.basename(f)), create=True):
            out = M.load_motion(p, spec, {}, [(0, '甲', 'a1.mp4', off, 0.0)], total, start, paths=paths)
            again = len(calls); M.load_motion(p, spec, {}, [(0, '甲', 'a1.mp4', off, 0.0)], total, start)
        return {x['t']: x.get('at') for x in out.get(0, [])}, calls[:again], len(calls) - again, paths

    MORE = [{'file': 'a2.mp4', 'offset_s': -26.0, 'role': 'more', 'of': 'a1.mp4'}]

    def test_continuation_is_analyzed(self):
        at, calls, again, paths = self.run_motion(self.MORE, 0.0, 60.0)
        self.assertEqual(calls, ['a1.mp4', 'a2px.mp4'], '續錄檔用它的代理檔分析'); self.assertEqual(at[10.0], ('a1.mp4', 10.0)); self.assertEqual(at[40.0], ('a2px.mp4', 14.0))
        self.assertIsNone(at[23.0]); ts = sorted(at); self.assertTrue(all(abs(b - a - 0.5) < 1e-6 for a, b in zip(ts, ts[1:])), '每 0.5 秒一點、不跳號'); self.assertEqual(again, 0, '第二次用快取'); self.assertIn(0, paths)

    def test_late_camera_times_are_right(self):
        """這台比時間軸晚 7 秒開錄：時間軸 10 秒＝它的第 3 秒（以前標成第 10 秒）"""
        at, _, _, _ = self.run_motion([], -7.0, 30.0); self.assertEqual(at[10.0], ('a1.mp4', 3.0)); self.assertIsNone(at[2.0])

    def test_one_part_unreadable_keeps_the_rest(self):
        at, _, again, paths = self.run_motion(self.MORE, 0.0, 60.0, fail=('a2px.mp4',)); self.assertEqual(at[10.0], ('a1.mp4', 10.0)); self.assertGreater(again, 0, '不完整的不存快取'); self.assertNotIn(0, paths)


class Stall(unittest.TestCase):
    def setUp(self): self.f = os.path.join(tempfile.mkdtemp(prefix='g1s_'), 'x.wav'); C.save_json(self.f, [0] * 200)
    def tearDown(self): shutil.rmtree(os.path.dirname(self.f), True)

    def test_levels_stop_waiting(self):
        real = subprocess.Popen; t = time.monotonic(); n = []
        with mock.patch.object(C, 'READ_STALL_S', 1.5, create=True), mock.patch.object(C, 'STALLED', set(), create=True), mock.patch.object(subprocess, 'Popen', lambda cmd, *a, **k: n.append(1) or real([sys.executable, '-c', 'import time; time.sleep(8)'], *a, **k)):
            with self.assertRaises(RuntimeError) as e: C.track_levels(self.f)
            self.assertLess(time.monotonic() - t, 6); self.assertIn('x.wav', str(e.exception)); self.assertIsInstance(e.exception, C.MediaStall)
            with self.assertRaises(C.MediaStall): C.track_levels(self.f)
            self.assertEqual(len(n), 1, '同一支不再等第二次')

    def test_slow_but_moving_is_fine(self):
        """每 0.4 秒來一點、總共 3 秒，時限 1.5 秒：一直有進度就不停"""
        code = "import sys,time\nfor i in range(8): sys.stdout.write('lavfi.astats.x=-%d\\n'%(20+i)); sys.stdout.flush(); time.sleep(0.4)"; real = subprocess.Popen
        with mock.patch.object(C, 'READ_STALL_S', 1.5), mock.patch.object(C, 'STALLED', set()), mock.patch.object(subprocess, 'Popen', lambda cmd, *a, **k: real([sys.executable, '-c', code], *a, **k)):
            self.assertEqual(C.track_levels(self.f), [-20.0 - i for i in range(8)])

    def test_write_stops_waiting(self):
        with mock.patch.object(C, 'READ_STALL_S', 1.5), mock.patch.object(C, 'STALLED', set()):
            with self.assertRaises(C.MediaStall): C.media_write(SLEEP, self.f, self.f + '.out')
            self.assertTrue(C.stalled(self.f))
        with self.assertRaises(subprocess.CalledProcessError): C.media_write([sys.executable, '-c', 'raise SystemExit(3)'], self.f, self.f + '.out')

    def test_frames_stop_waiting(self):
        import mp_face as M
        tmp = os.path.dirname(self.f); pr = subprocess.Popen(SLEEP)
        try:
            with mock.patch.object(C, 'READ_STALL_S', 1.5), mock.patch.object(C, 'STALLED', set()), self.assertRaises(C.MediaStall): list(M._frames(pr, tmp, 0, 5, self.f))
        finally: pr.kill(); pr.wait()


SHIM = r'''
import os, runpy, subprocess, sys
core, proj, bad = sys.argv[1:4]; sys.path.insert(0, core); real = subprocess.Popen
class P(real):
    def __init__(self, cmd, *a, **k):
        if isinstance(cmd, list) and any(os.path.basename(str(x)) == bad for x in cmd): cmd = [sys.executable, '-c', 'import time; time.sleep(45)']
        super().__init__(cmd, *a, **k)
subprocess.Popen = P
sys.argv = [os.path.join(core, 'av_sync.py'), '--project', proj, '--write']; runpy.run_path(sys.argv[0], run_name='__main__')
'''


class StallSync(Lab):
    def go(self, bad):
        p = self.make([('A.mp4', ['room'], 15, 255), ('B.mp4', ['room'], 12, 250)]); s = os.path.join(self.d, 'shim.py'); open(s, 'w', encoding='utf-8').write(SHIM); t = time.monotonic()
        try: r = subprocess.run([sys.executable, '-X', 'utf8', s, CORE, p, bad], capture_output=True, text=True, encoding='utf-8', errors='replace', env=dict(os.environ, ATRO_READ_STALL_S='3'), timeout=60)
        except subprocess.TimeoutExpired: self.fail('對時卡住了')
        return p, r, time.monotonic() - t

    def test_camera_goes_to_review(self):
        p, r, sec = self.go('B.mp4'); self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1500:]); P = pod(p)
        self.assertEqual(P['sync_unsure']['B']['why'], 'stalled'); self.assertNotIn('A', P['sync_unsure']); self.assertAlmostEqual(P['speakers'][0]['camera_offset_s'], 5.0, delta=0.05); self.assertLess(sec, 40)

    def test_main_mix_says_so(self):
        p, r, sec = self.go('mix.wav'); self.assertNotEqual(r.returncode, 0); last = (r.stdout + r.stderr).strip().splitlines()[-1]
        self.assertEqual(last, C.msg('syncq.mainStalled') % 'mix.wav'); self.assertLess(sec, 40)


class Jump(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with np.load(os.path.join(ROOT, 'tests', 'fixtures', 'sync_real_env.npz')) as z: cls.E = {k: z[k] / 10.0 for k in z.files}

    def find(self, ref, lv): r = C.env_locate(ref, lv); self.assertTrue(r['reliable']); return C.lv_jump(ref, lv, r['offset_s'])

    def test_real_material_is_quiet(self):
        for k in ('a7s', 'fx3a', 'fx3b'): self.assertIsNone(self.find(self.E['mix'], self.E[k]), k)

    def test_recorder_lost_samples(self):
        m = self.E['mix']
        for at, n in ((300, 50), (150, 50), (420, 15)):
            for k in ('a7s', 'fx3a', 'fx3b'):
                j = self.find(np.r_[m[:at * 50], m[at * 50 + n:]], self.E[k]); self.assertTrue(j, (k, at)); self.assertAlmostEqual(j['jump_s'], n / 50, delta=0.05); self.assertAlmostEqual(j['rec_s'], at, delta=25)

    def test_camera_lost_samples(self):
        c = self.E['fx3a']; j = self.find(self.E['mix'], np.r_[c[:15000], c[15050:]]); self.assertAlmostEqual(j['jump_s'], -1.0, delta=0.05)

    def test_drift_is_not_a_jump(self):
        c = self.E['fx3a']
        for ppm in (60, 400, 1000, -1000): x = np.interp(np.arange(int(len(c) * (1 + ppm * 1e-6))) / (1 + ppm * 1e-6), np.arange(len(c)), c); self.assertIsNone(C.lv_jump(self.E['mix'], x, C.env_locate(self.E['mix'], x)['offset_s']), ppm)


class JumpSync(Lab):
    def test_warned_once_and_nothing_moved(self):
        def cut(f):                                                                                  # 錄音機在 140 秒處漏錄 1 秒
            with wave.open(f) as w: pr = w.getparams(); d = w.readframes(w.getnframes())
            k = 140 * B.SR * 2; d = d[:k] + d[k + 2 * B.SR:]
            with wave.open(f, 'wb') as w: w.setparams(pr); w.writeframes(d)
        p = self.make([('A.mp4', ['room'], 15, 255), ('B.mp4', ['room'], 12, 250)], mix=cut); r, res, _ = B.sync(p); self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1500:])
        w = [l for l in r.stdout.splitlines() if l.startswith('⚠') and '漏錄' in l]; self.assertTrue(w, r.stdout[-2500:]); self.assertTrue(all('1.0 秒' in l and '主混音' in l for l in w), w)
        self.assertEqual({res[k]['jump']['lost'] for k in 'AB'}, {'main'})
        for k, o in (('A', 5.0), ('B', 8.0)): self.assertTrue(min(abs(res[k]['offset_s'] - o), abs(res[k]['offset_s'] - o - 1)) < 0.06, res[k]['offset_s'])


del Lab
if __name__ == '__main__': unittest.main()
