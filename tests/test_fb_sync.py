# -*- coding: utf-8 -*-
"""-77 打包前再檢查（對時與續錄，2026-12-23；狀態表見 knowledge/檢查_sync_2026-12-23.md）的回歸測試。每一項拿修改前的程式跑都會失敗。
python3 -X utf8 -m unittest tests.test_fb_sync   或   python -I -X utf8 tests/test_fb_sync.py [類別]   （要 numpy、ffmpeg；素材全合成，約 4 分鐘）
① 整場排位：後群接在「前群最晚停的那台」後面，不疊到它的尾巴（那台自己沒有續錄也一樣）
② 接好的相機聲音被別的程式開著換不掉（Windows；這裡讓 os.replace 丟 PermissionError）：改寫到備用檔名，不默默只用第一段
   （講話者／主混音的對齊檔換不掉＝客戶回報⑧，同一套 common.put_file，見 test_busy_swap）
③ 續錄鏈裡有一支讀不了：跳過那支、其餘照接（以前整串不接）
④ 主混音讀不了／不見了：一行白話，不丟一長串錯誤
⑤ 接進整串的續錄段自己在總混音裡對不上、接縫又沒有聲音依據：標紅列待確認（以前當可靠）；正常的全停續錄不受影響
⑥ 兩個人共用一台（雙人鏡）對不上：待確認只列一次，使用者的決定兩個人都照用
⑦ ffprobe 卡住超過時限（網路碟、雲端「僅線上」的檔）：當成沒有時間資訊，不讓整步失敗"""
import json, os, shutil, subprocess, sys, tempfile, unittest
from unittest import mock
import numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core')); sys.path.insert(0, os.path.join(ROOT, 'tests'))
import common as C  # noqa: E402
import test_sync_bigoffset as B  # noqa: E402
from test_cam_join import video, FIELD  # noqa: E402

FF = C.load_tools().get('ffmpeg', 'ffmpeg'); R3 = B.R3
SHIM = r'''
import os, runpy, subprocess, sys
core, proj, bad = sys.argv[1:4]
sys.path.insert(0, core); import common
real = common._cam_probe
def probe(path, *a, **k):
    if os.path.basename(path) == bad: raise subprocess.TimeoutExpired('ffprobe', 120)
    return real(path, *a, **k)
common._cam_probe = probe
sys.argv = [os.path.join(core, 'av_sync.py'), '--project', proj, '--write']
runpy.run_path(sys.argv[0], run_name='__main__')
'''


class locked:
    """這段期間 os.replace 對指定檔名丟 PermissionError（Windows：目標正被別的程式開著）"""
    def __init__(self, *names): self.names = names; self.hits = 0

    def __enter__(self):
        real, real_rm = os.replace, os.remove

        def rep(a, b, *k, **kw):
            if os.path.basename(str(b)) in self.names: self.hits += 1; raise PermissionError(13, 'WinError 5', str(b))
            return real(a, b, *k, **kw)

        def rm(a, *k, **kw):                                                             # 開著的檔也刪不掉
            if os.path.basename(str(a)) in self.names: raise PermissionError(13, 'WinError 32', str(a))
            return real_rm(a, *k, **kw)
        self.p = [mock.patch.object(os, 'replace', rep), mock.patch.object(os, 'remove', rm)]
        for x in self.p: x.start()
        return self

    def __exit__(self, *a):
        for x in self.p: x.stop()


class Layout(unittest.TestCase):
    def test_later_group_goes_after_the_last_stop(self):
        """全景 W 一支拍到 300 秒就沒再開；A、B 在 200／210 秒停、400／410 秒重開。後群（A2、B2）要接在 W 的結尾，不是 B1 的結尾"""
        rng = np.random.default_rng(5); n = 700 * 50; world = np.repeat(rng.uniform(-60, -20, n // 10 + 1), 10)[:n]
        span = {'W1': (10, 300), 'A1': (40, 200), 'A2': (400, 560), 'B1': (60, 210), 'B2': (410, 570)}
        envs = {k: list(world[a * 50:b * 50] + rng.normal(0, 1.0, (b - a) * 50)) for k, (a, b) in span.items()}
        pos, grp = C.cam_layout(envs, {k: float(b - a) for k, (a, b) in span.items()}, [['A1', 'A2'], ['B1', 'B2']])
        self.assertEqual(grp['W1'], grp['A1']); self.assertEqual(grp['A2'], grp['B2']); self.assertNotEqual(grp['A1'], grp['A2'])
        rel = {k: round(v - pos['W1'], 1) for k, v in pos.items()}
        self.assertAlmostEqual(rel['A1'], 30.0, delta=0.1); self.assertAlmostEqual(rel['B1'], 50.0, delta=0.1)
        self.assertAlmostEqual(rel['A2'], 290.0, delta=0.1, msg='最早重開的 A2 要接在最晚停的 W1 後面：%s' % rel)      # 修改前＝200（疊在 W1 還在錄的最後 90 秒上）
        self.assertAlmostEqual(rel['B2'] - rel['A2'], 10.0, delta=0.1)


class Locks(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='fbsync_'); self.p = os.path.join(self.d, 'proj'); self.md = os.path.join(self.d, 'media'); os.makedirs(self.p); os.makedirs(self.md)

    def tearDown(self): shutil.rmtree(self.d, ignore_errors=True)

    def chain(self, n=2):
        for i in range(n): video(os.path.join(self.md, 'C%d.mp4' % (i + 1)), [FIELD[:len(FIELD) // 2]], 10 * i, 10 * i + 8, 10 * i)
        return {'media': {'dir': self.md}, 'mode': '訪談', 'podcast': {'speakers': [], 'wide': {'camera': 'C1.mp4', 'offset_s': 0.0}, 'main_audio': {'file': os.path.join(self.md, 'C1.mp4')},
                'cameras': [{'file': 'C%d.mp4' % (i + 1), 'role': 'more', 'of': 'C1.mp4', 'offset_s': None} for i in range(1, n)]}}

    def test_joined_camera_audio_locked(self):
        """接好的相機聲音正被播放器開著、素材又變了要重接：修改前＝丟例外被接住、「先只用第一段」，後面幾段的聲音默默沒用到"""
        spec = self.chain(); log = []
        self.assertTrue(C.cam_join(spec, self.p, log.append)); j = spec['podcast']['cam_joins'][0]; self.assertEqual(os.path.basename(j['file']), 'C1.cam.wav')
        video(os.path.join(self.md, 'C2.mp4'), [FIELD[:len(FIELD) // 2]], 10, 16, 10)      # 素材換了（第二段變成 6 秒）→ 要重接
        with locked('C1.cam.wav'):
            C.cam_join(spec, self.p, log.append)
        j = (spec['podcast'].get('cam_joins') or [{}])[0]
        self.assertEqual(j.get('parts'), ['C1.mp4', 'C2.mp4'], '兩段都要接進去：%s' % log[-3:])
        self.assertEqual(os.path.basename(j['file']), 'C1.cam.alt1.wav'); self.assertEqual(spec['podcast']['main_audio']['file'], j['file'])
        self.assertAlmostEqual(C.wav_meta(j['file'])['nsamp'] / C.wav_meta(j['file'])['sr'], 14.0, delta=0.3)
        au = os.path.join(self.p, 'audio'); self.assertFalse([f for f in os.listdir(au) if f.endswith('.tmp.wav')], '不留做到一半的檔')
        video(os.path.join(self.md, 'C2.mp4'), [FIELD[:len(FIELD) // 2]], 10, 17, 10)      # 沒人開著了、素材又變：寫回正式檔名，備用的那支收掉
        C.cam_join(spec, self.p, log.append); j = spec['podcast']['cam_joins'][0]
        self.assertEqual(os.path.basename(j['file']), 'C1.cam.wav', log[-3:]); self.assertEqual([f for f in os.listdir(au) if '.alt' in f], [])

    def test_dead_part_is_skipped_not_the_whole_chain(self):
        """三段裡中間那支 0 位元組（沒複製完）：修改前整串不接、第三段的聲音沒用到，也沒有任何訊息"""
        spec = self.chain(3); open(os.path.join(self.md, 'C2.mp4'), 'wb').close(); log = []
        C.cam_join(spec, self.p, log.append); j = (spec['podcast'].get('cam_joins') or [{}])[0]
        self.assertEqual(j.get('parts'), ['C1.mp4', 'C3.mp4'], log); self.assertTrue(any('C2.mp4' in m for m in log), log)
        spec = self.chain(2); open(os.path.join(self.md, 'C1.mp4'), 'wb').close(); log = []     # 第一段壞掉：接不了，但要說一聲
        C.cam_join(spec, self.p, log.append); self.assertFalse(spec['podcast'].get('cam_joins')); self.assertTrue(any('C1.mp4' in m for m in log), log)


class Sync(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='fbsync_'); cls.L = B.Lab(cls.tmp, 560.0, 4)
        cls.L.sc.src['other_room'] = B.Scene(560.0, 991).src['room']

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, True)

    def pc(self, p): return C.load_json(os.path.join(p, 'project.json'))['podcast']

    def test_broken_main_mix_says_so(self):
        p, _, _ = self.L.go('mainbad', rec=(5, 550), cams=[('cam.mp4', 'wide', R3, 15, 540, 0)]); main = self.pc(p)['main_audio']['file']
        open(main, 'wb').write(b'RIFF'); r, _, _ = B.sync(p); last = (r.stderr.strip().splitlines() or [''])[-1]
        self.assertEqual(r.returncode, 1); self.assertNotIn('Traceback', r.stderr); self.assertEqual(last, C.msg('syncq.mainBad') % 'main.wav')
        os.remove(main); r, _, _ = B.sync(p); last = (r.stderr.strip().splitlines() or [''])[-1]
        self.assertEqual(r.returncode, 1); self.assertNotIn('Traceback', r.stderr); self.assertEqual(last, C.msg('cm.076') % 'main.wav')

    def cts(self, name, w2=R3, mics=('lavA', 'lavB')):
        """客戶配置：三台各兩支、沒有錄音機；總混音＝全景機的聲音，講話者分軌＝各自相機的一個聲道。260～278 秒三台都停過"""
        cams = [('w/W1.mp4', 'wide', R3, 10, 260, 0), ('w/W2.mp4', 'more:w/W1.mp4', w2, 278, 530, 0), ('a/A1.mp4', 'A', [mics[0], 'quiet'], 143, 255, 0), ('a/A2.mp4', 'more:a/A1.mp4', [mics[0], 'quiet'], 296, 525, 0),
                ('b/B1.mp4', 'B', ['quiet', mics[1]], 81, 258, 0), ('b/B2.mp4', 'more:b/B1.mp4', ['quiet', mics[1]], 285, 510, 0)]
        p, _, world = self.L.go(name, rec=(0, 0), norec=True, mainf='w/W1.mp4', cams=cams, src={'A': ('a/A1.mp4', 0), 'B': ('b/B1.mp4', 1)})
        r, _, _ = B.sync(p); self.assertEqual(r.returncode, 0, r.stderr[-800:]); return p, world

    def test_unanchored_part_is_flagged(self):
        """全景續錄的機頂麥沒開：來賓機續錄在總混音裡沒得對、接縫也沒有聲音依據 → 位置是猜的。以前當可靠（差 9 秒照用、清單是空的）。
        77-g2 起那段改用分軌的聲音：來賓機的畫面跟自己的聲音是準的、兩台互相也對得上（差 11 秒＝真值）→ 標黃照用；沒聲音的那支全景才是沒有依據 → 標紅"""
        p, _ = self.cts('ctsmute', ['quiet', 'quiet']); pc = self.pc(p); un = pc.get('sync_unsure') or {}
        for k, f in (('續錄 A2.mp4', 'a/A2.mp4'), ('續錄 B2.mp4', 'b/B2.mp4')):
            self.assertIn(k, un, un); self.assertEqual((un[k]['level'], un[k]['why'], un[k]['file'], un[k].get('joined')), ('mid', 'main_gap', f, True))
            self.assertFalse(C.cam_unsure(pc, f), '那段只有它們有聲音，不能整段黑畫面')
        self.assertAlmostEqual(un['續錄 B2.mp4']['offset_s'] - un['續錄 A2.mp4']['offset_s'], 296 - 285, delta=0.1)
        self.assertEqual((un['續錄 W2.mp4']['level'], un['續錄 W2.mp4']['why']), ('low', 'silent')); self.assertTrue(C.cam_unsure(pc, 'w/W2.mp4'), '自動切機位不用它')
        self.assertEqual(set(un), {'續錄 A2.mp4', '續錄 B2.mp4', '續錄 W2.mp4'}, '主檔自己對得上，不該列')
        P = C.load_json(os.path.join(p, 'project.json')); P['podcast']['sync_fix'] = {k: {'mode': 'accept', 'offset_s': un[k]['offset_s']} for k in ('續錄 A2.mp4', '續錄 W2.mp4')}
        P['podcast']['sync_fix']['續錄 B2.mp4'] = {'mode': 'ignore'}; C.save_json(os.path.join(p, 'project.json'), P, ensure_ascii=False, indent=1)
        r, _, _ = B.sync(p); self.assertEqual(r.returncode, 0, r.stderr[-800:]); pc = self.pc(p)
        self.assertFalse(pc.get('sync_unsure'), '看過、決定過就不再問'); self.assertFalse(C.cam_unsure(pc, 'a/A2.mp4')); self.assertTrue(C.cam_unsure(pc, 'b/B2.mp4'))

    def test_unanchored_and_unrelated_says_guess(self):
        """同上，但兩支領夾完全收不到對方：先後真的是猜的 → 待確認要照實說（main_gap_guess）"""
        p, _ = self.cts('ctsguess', ['quiet', 'quiet'], ('clean_A', 'clean_B')); un = self.pc(p).get('sync_unsure') or {}
        self.assertEqual({un[k]['why'] for k in ('續錄 A2.mp4', '續錄 B2.mp4')}, {'main_gap_guess'}, un)

    def test_healthy_all_stop_is_not_flagged(self):
        p, world = self.cts('ctsok'); self.assertFalse(self.pc(p).get('sync_unsure'))
        self.assertLess(max(abs(e) for e in B.world_err(p, world).values() if e is not None), 0.1)

    def test_red_is_not_downgraded_by_clock_note(self):
        """位置沒有聲音依據（紅）的續錄段，同時又「跟拍攝時間不一樣」：要留著「總混音沒聲音」那個理由，不能被拍攝時間那一筆蓋掉"""
        cams = [('w/W1.mp4', 'wide', R3, 10, 260, 0), ('a/A1.mp4', 'A', ['lavA', 'quiet'], 143, 255, 0), ('a/A2.mp4', 'more:a/A1.mp4', ['lavA', 'quiet'], 296, 400, 0), ('a/A3.mp4', 'more:a/A1.mp4', ['lavA', 'quiet'], 410, 525, 900),
                ('b/B1.mp4', 'B', ['quiet', 'lavB'], 81, 258, 0), ('b/B2.mp4', 'more:b/B1.mp4', ['quiet', 'lavB'], 285, 510, 0)]      # 全景只有前半；A3 的相機時鐘快了 15 分鐘，A2→A3 的接縫有 B2 的聲音可以對
        p, _, _ = self.L.go('redkeep', rec=(0, 0), norec=True, mainf='w/W1.mp4', cams=cams, src={'A': ('a/A1.mp4', 0), 'B': ('b/B1.mp4', 1)})
        r, _, _ = B.sync(p); self.assertEqual(r.returncode, 0, r.stderr[-800:]); un = self.pc(p).get('sync_unsure') or {}
        for k in ('續錄 A2.mp4', '續錄 A3.mp4', '續錄 B2.mp4'):
            self.assertIn(k, un, un); self.assertEqual((un[k]['level'], un[k]['why']), ('mid', 'main_gap'), un[k])      # 77-g2：後半段的聲音改用他們自己的分軌＝畫面照用、標黃；理由要留著，不能換成只講拍攝時間

    def test_probe_timeout_does_not_kill_the_step(self):
        """ffprobe 卡住超過時限：修改前 TimeoutExpired 直接冒出去、整步失敗；現在當成沒有長度與拍攝時間，照後備順序排、列待確認"""
        p, _, _ = self.L.go('probe', rec=(5, 550), cams=[('cam.mp4', 'wide', R3, 15, 540, 0), ('sil.mp4', 'B', ['quiet', 'quiet'], 20, 300, 0)])
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', '-c', SHIM, B.CORE, p, 'sil.mp4'], capture_output=True, text=True, encoding='utf-8', errors='replace')
        self.assertEqual(r.returncode, 0, r.stderr[-600:]); un = self.pc(p).get('sync_unsure') or {}
        self.assertEqual((un['B']['level'], un['B']['by'], un['B']['why']), ('none', 'head', 'silent'), un)

    def test_shared_camera_is_asked_once(self):
        """雙人鏡（兩位講話者同一台）對不上：修改前同一支檔列兩筆，只回答一筆時另一筆永遠留在清單上"""
        p, _, _ = self.L.go('twoshot', rec=(5, 550), cams=[('cam.mp4', 'wide', R3, 15, 540, 0), ('two.mp4', 'A', ['other_room', 'other_room'], 20, 300, 0)])
        P = C.load_json(os.path.join(p, 'project.json'))
        for s in P['podcast']['speakers']: s['camera'] = 'two.mp4'
        C.save_json(os.path.join(p, 'project.json'), P, ensure_ascii=False, indent=1)
        r, _, _ = B.sync(p); self.assertEqual(r.returncode, 0, r.stderr[-800:]); un = self.pc(p).get('sync_unsure') or {}
        self.assertEqual(list(un), ['A'], un)
        P = C.load_json(os.path.join(p, 'project.json')); P['podcast'].setdefault('sync_fix', {})['A'] = {'mode': 'offset', 'offset_s': -15.0}; C.save_json(os.path.join(p, 'project.json'), P, ensure_ascii=False, indent=1)
        r, _, _ = B.sync(p); pc = self.pc(p); self.assertFalse(pc.get('sync_unsure'))
        self.assertEqual([s.get('camera_offset_s') for s in pc['speakers']], [-15.0, -15.0], '同一支檔只有一個位置')
        # 舊專案：決定只記在第二位名下（以前兩筆都列）→ 一樣兩個人都照用
        P = C.load_json(os.path.join(p, 'project.json')); P['podcast']['sync_fix'] = {'B': {'mode': 'offset', 'offset_s': -12.0}}; C.save_json(os.path.join(p, 'project.json'), P, ensure_ascii=False, indent=1)
        r, _, _ = B.sync(p); pc = self.pc(p); self.assertFalse(pc.get('sync_unsure'), pc.get('sync_unsure'))
        self.assertEqual([s.get('camera_offset_s') for s in pc['speakers']], [-12.0, -12.0])


if __name__ == '__main__':
    unittest.main(verbosity=2)
