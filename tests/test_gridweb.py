"""R3（2026-11-27）：Mac 2×2 網頁四格的資料與時間換算。
python -I -X utf8 tests/test_gridweb.py
- edl_build：沒有格子檔＝grid.live，grid.web 每格 {path 絕對路徑, off, ppm, rec0, rec1}；攝影機晚開（偏移為負）rec0＝|偏移|
- preview.html gwCellT（用 node 抽出真的函式）：攝影機秒＝錄音機秒＋off＋ppm×1e-6×錄音機秒；開機前／結束後＝null（黑格）"""
import json, os, shutil, subprocess, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import common as C
FF = C.load_tools().get('ffmpeg', 'ffmpeg')
DUR = 6


def sh(cmd):
    return subprocess.run(cmd, check=True, capture_output=True)


class GridWeb(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='gridweb_'); cls.m = os.path.join(cls.tmp, 'media'); os.makedirs(cls.m)
        cls.rec = os.path.join(cls.m, 'rec.wav')
        sh([FF, '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'sine=f=440:d=%d:r=48000' % DUR, '-c:a', 'pcm_s16le', cls.rec])
        for name, bf in (('cam_b.mp4', 2), ('cam_nb.mp4', 0)):
            sh([FF, '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc=s=160x90:r=24000/1001:d=%d' % DUR, '-c:v', 'libx264', '-bf', str(bf), '-pix_fmt', 'yuv420p', os.path.join(cls.m, name)])

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, True)

    def test_grid_web(self):
        demo = json.load(open(os.path.join(ROOT, 'tests', 'fixtures', 'demo_podcast', 'project.json'), encoding='utf-8'))
        s = json.loads(json.dumps(demo)); s['media'] = {'dir': self.m, 'glob': '*.mp4'}
        s['podcast'] = {'speakers': [{'name': 'A', 'audio': {'file': self.rec}, 'camera': 'cam_nb.mp4', 'camera_offset_s': -0.5}],
                        'wide': {'camera': 'cam_b.mp4', 'offset_s': 0.25}, 'main_audio': {'file': ''}}
        p = os.path.join(self.tmp, 'proj'); os.makedirs(os.path.join(p, 'talk'), exist_ok=True)
        C.save_json(os.path.join(p, 'project.json'), s, ensure_ascii=False, indent=1)
        sh([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'edl_build.py'), '--project', p])
        g = json.load(open(os.path.join(p, 'preview', 'timeline.json'), encoding='utf-8'))['grid']
        self.assertTrue(g['live']); self.assertEqual(len(g['web']), len(g['cells']))
        W = {os.path.basename(w['path']): w for w in g['web']}
        self.assertEqual(set(W), {'cam_b.mp4', 'cam_nb.mp4'})
        for w in g['web']: self.assertTrue(os.path.isabs(w['path']) and os.path.exists(w['path']))
        self.assertAlmostEqual(W['cam_b.mp4']['off'], 0.25); self.assertEqual(W['cam_b.mp4']['rec0'], 0.0)
        self.assertAlmostEqual(W['cam_nb.mp4']['off'], -0.5); self.assertAlmostEqual(W['cam_nb.mp4']['rec0'], 0.5)   # 晚開 0.5 秒：前 0.5 秒黑格
        # preview.html 真的 gwCellT
        src = open(os.path.join(ROOT, 'desktop', 'preview.html'), encoding='utf-8').read()
        i = src.index('function gwCellT('); j = src.index('\n', i)
        js = 'const D={grid:{web:%s}};%s;process.stdout.write(JSON.stringify([gwCellT(0,1),gwCellT(1,0.2),gwCellT(1,1),gwCellT(0,99)]));' % (json.dumps(g['web']), src[i:j])
        out = json.loads(sh(['node', '-e', js]).stdout.decode())
        w0, w1 = g['web']
        self.assertAlmostEqual(out[0], 1 + w0['off'], places=6)
        self.assertIsNone(out[1] if w1['rec0'] > 0.2 else None)
        self.assertAlmostEqual(out[2], 1 + w1['off'], places=6)
        self.assertIsNone(out[3])                                                   # 超過結束＝黑格
        # 漂移：ppm 也算進去
        js2 = 'const D={grid:{web:[{off:0.1,ppm:100,rec0:0,rec1:5000}]}};%s;process.stdout.write(String(gwCellT(0,1000)));' % src[i:j]
        self.assertAlmostEqual(float(sh(['node', '-e', js2]).stdout.decode()), 1000 + 0.1 + 0.1, places=6)


if __name__ == '__main__':
    unittest.main()
