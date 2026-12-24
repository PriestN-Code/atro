"""-77 再檢查（音訊）：講話者分軌跟總混音不是同一台機器錄的時候，時鐘漂移也要修。需要 ffmpeg＋numpy（App 的 venv）。
python -I -X utf8 tests/test_audio_drift.py            （SYNC_CORE=<別版的 core> 可拿舊版的 av_sync 來比）
客戶的配置：沒有獨立錄音機，總混音＝全景機的聲音，兩位講話者的收音＝另一台相機的左右聲道。以前只修攝影機畫面的漂移，分軌那一台寫死 0
→ 1 小時 60 ppm 片尾差 0.2 秒（自動切機位、講話者判斷、短片分軌、預覽獨奏都照錯的時間）。
假素材用 test_sync_bigoffset 的 Scene（兩人輪流講話的一整場），為了跑得快只做 25 分鐘、漂移放大到 ±150 ppm（全片約 0.2 秒，跟 1 小時 60 ppm 一樣多）。"""
import datetime, os, shutil, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core')); sys.path.insert(0, os.path.join(ROOT, 'tests'))
try: import numpy as np
except ImportError: raise unittest.SkipTest('需要 numpy（App 的 venv）')
import test_sync_bigoffset as T
from test_sync_bigoffset import C

DUR, END = 1500.0, 1400.0                                  # 全景機錄 25 分鐘；END＝拿來看片尾誤差的時間（總混音秒）


def pos(off, ppm, t): return float(off or 0) + float(ppm or 0) * 1e-6 * t          # 總混音 t 秒那一刻，這支檔自己的時間 − t


class Drift(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='adrift_'); cls.sc = T.Scene(DUR + 70, 5)

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, ignore_errors=True)

    def media(self, name, files):
        """files＝[(檔名, 聲道, 起, 迄, ppm)]（世界秒）→ 素材資料夾"""
        md = os.path.join(self.tmp, name + '_m'); os.makedirs(md)
        for f, ch, a, b, ppm in files: self.sc.write(os.path.join(md, f), ch, a, b, ppm, T.T0 + datetime.timedelta(seconds=a))
        return md

    def run_sync(self, p):
        r, res, _ = T.sync(p); self.assertEqual(r.returncode, 0, (r.stderr or '')[-800:]); pc = C.load_json(os.path.join(p, 'project.json'))['podcast']
        return r, res, {s['name']: s for s in pc['speakers']}, pc

    def test_stems_on_one_camera_follow_its_drift(self):
        """客戶配置：總混音＝全景機；兩位的收音＝B 機的左右聲道（B 機快 150 ppm、晚 133 秒開錄）"""
        md = self.media('cts', [('W.mp4', ['room', 'room'], 60, 60 + DUR, 0.0), ('B.mp4', ['lavA', 'lavB'], 193, 55 + DUR, 150.0), ('C.mp4', ['room', 'room'], 131, 51 + DUR, -80.0)])
        fb = os.path.join(md, 'B.mp4')
        p = T.project(self.tmp, md, 'cts', [{'name': 'A', 'camera': 'B.mp4', 'audio': {'file': fb, 'channel': 0}}, {'name': 'B', 'camera': 'C.mp4', 'audio': {'file': fb, 'channel': 1}}], 'W.mp4', (), os.path.join(md, 'W.mp4'))
        r, res, sp, pc = self.run_sync(p)
        cam = (sp['A'].get('camera_offset_s'), sp['A'].get('camera_drift_ppm'))                   # B 機的畫面（以前就有修）
        self.assertAlmostEqual(cam[1], 150.0, delta=15); self.assertAlmostEqual(pos(*cam, END), -133.0 * (1 + 150e-6) + 150e-6 * END, delta=0.08)
        for n in 'AB':                                                                             # 兩位的收音都在 B 機 → 跟 B 機的畫面同一個時鐘
            a = sp[n]['audio']; self.assertAlmostEqual(float(a.get('drift_ppm') or 0), 150.0, delta=15, msg='收音 %s 沒有修漂移：%s' % (n, a))
            for t in (0.0, END): self.assertAlmostEqual(pos(a.get('offset_s'), a.get('drift_ppm'), t), pos(*cam, t), delta=0.03, msg='收音 %s 在 %g 秒跟自己那台的畫面差太多' % (n, t))
        self.assertEqual(sorted((pc.get('sync_unsure') or {}).keys()), [])

    def test_stems_on_two_cameras_each_follow_their_own(self):
        """兩位的收音各在一台相機（各自只有一支領夾）：兩台的畫面與收音都要照各自的漂移修（以前：最長那台的收音寫死 0；相機聲音只有一個人時連畫面的漂移都量不到）"""
        md = self.media('cts2', [('W.mp4', ['room', 'room'], 60, 60 + DUR, 0.0), ('B.mp4', ['lavA', 'quiet'], 193, 55 + DUR, 150.0), ('C.mp4', ['lavB', 'quiet'], 131, 51 + DUR, -90.0)])
        p = T.project(self.tmp, md, 'cts2', [{'name': 'A', 'camera': 'B.mp4', 'audio': {'file': os.path.join(md, 'B.mp4'), 'channel': 0}}, {'name': 'B', 'camera': 'C.mp4', 'audio': {'file': os.path.join(md, 'C.mp4'), 'channel': 0}}], 'W.mp4', (), os.path.join(md, 'W.mp4'))
        r, res, sp, pc = self.run_sync(p)
        for n, o0, ppm in (('A', -133.0, 150.0), ('B', -71.0, -90.0)):
            cam = (sp[n].get('camera_offset_s'), sp[n].get('camera_drift_ppm')); a = sp[n]['audio']
            self.assertAlmostEqual(float(cam[1] or 0), ppm, delta=15, msg='%s 的畫面沒有修漂移' % n); self.assertAlmostEqual(float(a.get('drift_ppm') or 0), ppm, delta=15, msg='%s 的收音沒有修漂移：%s' % (n, a))
            for t in (0.0, END):
                want = o0 * (1 + ppm * 1e-6) + ppm * 1e-6 * t
                self.assertAlmostEqual(pos(*cam, t), want, delta=0.08, msg='%s 的畫面在 %g 秒' % (n, t)); self.assertAlmostEqual(pos(a.get('offset_s'), a.get('drift_ppm'), t), want, delta=0.08, msg='%s 的收音在 %g 秒' % (n, t))

    def test_same_recorder_is_left_alone(self):
        """有錄音機（總混音與分軌同一台、同一個時鐘）：分軌不量漂移、不寫偏移（舊專案逐位元不變的那條路）；攝影機照常修"""
        md = self.media('rec', [('main.wav', ['mix'], 5, 5 + DUR, 0.0), ('micA.wav', ['micA'], 5, 5 + DUR, 0.0), ('micB.wav', ['micB'], 5, 5 + DUR, 0.0), ('W.mp4', ['room', 'room'], 20, DUR, 150.0)])
        p = T.project(self.tmp, md, 'rec', [{'name': 'A', 'camera': '', 'audio': {'file': os.path.join(md, 'micA.wav')}}, {'name': 'B', 'camera': '', 'audio': {'file': os.path.join(md, 'micB.wav')}}], 'W.mp4', (), os.path.join(md, 'main.wav'))
        r, res, sp, pc = self.run_sync(p)
        for n in 'AB': self.assertFalse(sp[n]['audio'].get('drift_ppm')); self.assertFalse(sp[n]['audio'].get('offset_s'))
        self.assertAlmostEqual(float(pc['wide'].get('drift_ppm') or 0), 150.0, delta=15); self.assertNotIn('時鐘漂移', r.stdout)


class KnownPlace(unittest.TestCase):
    """common.am_align(at=…)：位置已經知道、只量漂移。整段只用一個位移算的相關會被漂移本身拉低——以前低於門檻就直接放棄、連逐點量都不做
    （相機聲音只有一位講話者的領夾時，1 小時 60 ppm 就會這樣：畫面漂移沒修、還標成可靠）"""
    def test_drift_is_measured_even_when_whole_file_correlation_is_low(self):
        with np.load(os.path.join(ROOT, 'tests', 'fixtures', 'sync_real_env.npz')) as z: E = {k: z[k] / 10.0 for k in z.files}      # 真實素材的 20 ms 音量包絡（總混音＋相機機上收音）
        r = 1000e-6; c0 = E['a7s']; k = np.arange(int(len(c0) * (1 + r))) / (1 + r); c = np.interp(k, np.arange(len(c0)), c0)             # 相機的時鐘快 1000 ppm：10 分鐘差 0.6 秒
        at = 9.6 * (1 + r)                                                                                                                 # 開頭的偏移（整條找到的位置）
        whole = C.am_align(list(E['mix']), list(c), 0, 0.02, 0.3, 10, 60.0, 0.3, 0.04, at=at)
        self.assertLess(whole['corr'], 0.3, '夾具要讓整段相關低於門檻才測得到這條路')
        d = whole.get('drift') or {}
        self.assertTrue(d.get('apply'), '整段相關低就放棄了，沒有逐點量漂移：%s' % {x: whole.get(x) for x in ('corr', 'reliable')})
        self.assertAlmostEqual(d['ppm'], 1000.0, delta=60); self.assertAlmostEqual(d['offset_s'], at, delta=0.03)

    def test_search_mode_still_gives_up_on_low_correlation(self):
        """沒給位置（要自己搜尋）時照舊：整段相關不夠＝不可靠、不量漂移（不相干的兩段聲音不能硬湊出漂移）"""
        rng = np.random.default_rng(1); a, b = (list(-40 + 12 * rng.standard_normal(6000)) for _ in range(2))
        out = C.am_align(a, b, 5.0); self.assertFalse(out['reliable']); self.assertNotIn('drift', out)


if __name__ == '__main__':
    unittest.main(verbosity=1)
