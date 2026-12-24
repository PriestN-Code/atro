# -*- coding: utf-8 -*-
"""時間取整單一函式（難題 4-1）：common.snap_in／snap_ss（Python）跟 overlay_gl.js snapIn／snapPad（JS）對拍。
隨機入點×常見幀率（含 24000/1001、30000/1001、VFR＝0），含剛好半格（銀行家捨入）；入點對齊後再對齊不變（冪等）；
監視器 EDL 起點（gridIn−gridPad）＝ffmpeg -ss 起點（snap_ss）。
執行：~/venvs/editdesk/bin/python -I tests/test_snap_in.py"""
import json, os, random, shutil, subprocess, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import common  # noqa: E402

NODE = shutil.which('node')
JS = os.path.join(ROOT, 'desktop', 'reel', 'overlay_gl.js')
FPS = [0, 24, 25, 30, 50, 60, 24000 / 1001, 30000 / 1001, 60000 / 1001, 29.97, 23.976]


class T(unittest.TestCase):
    def test_py_basic(self):
        self.assertEqual(common.snap_in(1.01, 30), 1.0)
        self.assertEqual(common.snap_in(1.02, 30), 31 / 30)
        self.assertEqual(common.snap_in(1.234, 0), 1.234)
        self.assertAlmostEqual(common.snap_ss(1.0, 30), 1.0 - 0.25 / 30)
        self.assertEqual(common.snap_ss(1.234, 0), 1.234)
        rng = random.Random(7)
        for _ in range(500):
            a, f = rng.uniform(0, 600), rng.choice(FPS[1:]); s = common.snap_in(a, f)
            self.assertEqual(common.snap_in(s, f), s)                      # 冪等

    @unittest.skipUnless(NODE, 'no node')
    def test_js_parity(self):
        rng = random.Random(11); cases = []
        for _ in range(3000):
            f = rng.choice(FPS); a = round(rng.uniform(0, 900), rng.choice([3, 4, 6]))
            cases.append([a, f])
        for f in (24, 25, 30, 60):                                         # 剛好半格：Python round 取偶數
            for k in range(0, 40): cases.append([(k + 0.5) / f, f])
        js = "const O=require(%s);const c=JSON.parse(require('fs').readFileSync(0,'utf8'));process.stdout.write(JSON.stringify(c.map(([a,f])=>[O.snapIn(a,f),O.snapPad(f)])))" % json.dumps(JS)
        out = json.loads(subprocess.run([NODE, '-e', js], input=json.dumps(cases), capture_output=True, text=True, check=True).stdout)
        bad = 0
        for (a, f), (si, sp) in zip(cases, out):
            if si != common.snap_in(a, f) or abs((si - sp) - common.snap_ss(a, f)) > 1e-12: bad += 1
        self.assertEqual(bad, 0, '%d／%d 組 JS 與 Python 不一致' % (bad, len(cases)))


if __name__ == '__main__': unittest.main()
