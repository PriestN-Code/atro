# -*- coding: utf-8 -*-
"""關鍵幀緩動（P2b）：預覽（desktop/tlshared.js KF.eval）、輸出 Python（core/reel_text.py kf_eval）、輸出 ffmpeg 表達式（kf_expr 實際丟給 ffmpeg 算）三者同值。
四種緩動 linear／in／out／inout，加上舊檔沒寫 ease（＝inout）。執行：python -I tests/test_kf_ease.py（要 node 與 ffmpeg；沒有就略過該項）。"""
import json, os, shutil, struct, subprocess, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import reel_text  # noqa: E402

L = [{'t': 0, 'v': 0, 'ease': 'in'}, {'t': 2, 'v': 10, 'ease': 'out'}, {'t': 4, 'v': 0, 'ease': 'linear'}, {'t': 6, 'v': 10, 'ease': 'inout'}, {'t': 8, 'v': 0}, {'t': 9, 'v': 6}]
TS = [0.0, 0.25, 0.5, 1.0, 1.5, 2.5, 3.0, 3.5, 4.5, 5.0, 6.5, 7.0, 7.5, 8.25, 8.5, 9.5]
EXPECT = {0.5: 0.625, 1.0: 2.5, 3.0: 2.5, 5.0: 5.0, 7.0: 5.0, 8.5: 3.0}   # in：10·0.25²｜in 中點 2.5｜out 中點 10−7.5｜linear｜inout 中點｜沒寫 ease＝inout 中點


def js_eval():
    node = shutil.which('node')
    if not node: return None
    js = ("global.navigator={platform:'MacIntel'};global.matchMedia=()=>({matches:false,addEventListener(){}});global.window=global;"
          "global.localStorage={getItem(){return null},setItem(){}};global.document={addEventListener(){},createElement(){return {style:{}}},documentElement:{dataset:{}},querySelectorAll(){return []}};"
          "require(%s);const K=window.TLSHARED.KF;process.stdout.write(JSON.stringify(%s.map(t=>K.eval(%s,t,0))),()=>process.exit(0));") % (
        json.dumps(os.path.join(ROOT, 'desktop', 'tlshared.js')), json.dumps(TS), json.dumps(L))
    return json.loads(subprocess.run([node, '-e', js], capture_output=True, text=True, check=True).stdout)


def ff_eval():
    ff = shutil.which('ffmpeg')
    if not ff: return None
    sr = 8000; ex = reel_text.kf_expr(L, 't', 0.0)
    out = subprocess.run([ff, '-v', 'error', '-f', 'lavfi', '-i', "aevalsrc='%s':s=%d:d=10" % (ex, sr), '-f', 'f64le', '-acodec', 'pcm_f64le', '-'], capture_output=True, check=True).stdout
    vals = struct.unpack('<%dd' % (len(out) // 8), out)
    return [vals[int(round(t * sr))] for t in TS]


class KfEase(unittest.TestCase):
    def test_python_expected(self):
        for t, v in EXPECT.items(): self.assertAlmostEqual(reel_text.kf_eval(L, t, 0.0), v, places=9, msg='t=%s' % t)

    def test_clean_keeps_eases(self):
        k = reel_text.clean_kf({'cx': [{'t': 0, 'v': .2, 'ease': 'in'}, {'t': 1, 'v': .3, 'ease': 'out'}, {'t': 2, 'v': .4, 'ease': 'linear'}, {'t': 3, 'v': .5, 'ease': '???'}, {'t': 4, 'v': .6}]}, reel_text.KF_STORY)
        self.assertEqual([p['ease'] for p in k['cx']], ['in', 'out', 'linear', 'inout', 'inout'])

    def test_preview_equals_python(self):
        js = js_eval()
        if js is None: self.skipTest('沒有 node')
        for t, a in zip(TS, js): self.assertAlmostEqual(a, reel_text.kf_eval(L, t, 0.0), places=9, msg='t=%s' % t)

    def test_ffmpeg_equals_python(self):
        ff = ff_eval()
        if ff is None: self.skipTest('沒有 ffmpeg')
        for t, a in zip(TS, ff): self.assertAlmostEqual(a, reel_text.kf_eval(L, t, 0.0), places=6, msg='t=%s' % t)


if __name__ == '__main__':
    unittest.main(verbosity=2)
