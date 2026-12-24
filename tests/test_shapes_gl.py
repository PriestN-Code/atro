# -*- coding: utf-8 -*-
"""pipshape 監視器＝輸出：overlay_gl.js 的 WebGL shader（形狀／邊框／陰影／自訂遮罩）讀回的像素，對 Python 公式（reel_shapes.field＋ov_geom，輸出 ov_chain 用的同一組）。
Electron 不開視窗（tests/shapes_gl_main.js，show:false；Chromium 預設的 WebGL2）。canvas 1:1（監視器縮放 sc＝1）；誤差門檻：
  每個通道最大差 ≤ 6／255（shader float 與 numpy float64 的差＋8 位元量化），平均差 < 0.6，差 > 3 的像素 < 0.2%（≈ 邊緣一圈）。
沒有 Electron 就略過。執行：~/venvs/editdesk/bin/python -I tests/test_shapes_gl.py（Electron 測試要先 eslot get／測完 eslot put）"""
import base64, json, os, shutil, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
import reel_layers as RL  # noqa: E402
import reel_shapes as RS  # noqa: E402

CAND = [os.path.join(ROOT, 'desktop', 'node_modules', 'electron', 'dist', 'electron.exe'),
        os.path.join(ROOT, 'desktop', 'node_modules', 'electron', 'dist', 'Electron.app', 'Contents', 'MacOS', 'Electron'),
        os.path.expanduser('~/Developer/wuling_select/desktop/node_modules/electron/dist/Electron.app/Contents/MacOS/Electron')]
ELECTRON = next((p for p in CAND if os.path.exists(p)), None)
W, H, SW, SH = 480, 640, 300, 200
RED = (220, 40, 40)


def expected(item, W, H, proj):
    """Python 公式的 premultiplied RGBA（H×W×4 float，0..1）：形狀 shadow → 內容 → 邊框。"""
    g = RL.ov_geom(item, W, H, SW, SH, 30); s = item['shape']; bw, bh, pad = g['bw'], g['bh'], g['pad']; f = RS.field(s, bw, bh, proj)
    acc = np.zeros((bh + 2 * pad, bw + 2 * pad, 4), np.float64)
    def over(top_rgb, top_a):
        nonlocal acc
        a = top_a[..., None]; acc = np.concatenate([top_rgb * a + acc[..., :3] * (1 - a), a + acc[..., 3:] * (1 - a)], axis=2)
    if f['shadow'] is not None: over(np.array(RS._hex2rgb(s['sh']['c']), float) / 255.0 + np.zeros(f['shadow'].shape + (3,)), f['shadow'].astype(np.float64))
    cov = np.zeros(acc.shape[:2]); cov[pad:pad + bh, pad:pad + bw] = f['cov']; over(np.array(RED, float) / 255.0 + np.zeros(cov.shape + (3,)), cov)
    if f['ring'] is not None:
        rg = np.zeros(acc.shape[:2]); rg[pad:pad + bh, pad:pad + bw] = f['ring']; over(np.array(RS._hex2rgb(s['bd']['c']), float) / 255.0 + np.zeros(rg.shape + (3,)), rg)
    out = np.zeros((H, W, 4)); y0, x0 = g['y'], g['x']; out[y0:y0 + acc.shape[0], x0:x0 + acc.shape[1]] = acc; return out


@unittest.skipUnless(ELECTRON, '沒有 Electron')
class GL(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='shpgl_'); proj = cls.proj = os.path.join(cls.tmp, 'proj')
        Image.fromarray(np.dstack([np.full((SH, SW, 3), RED, np.uint8), np.full((SH, SW), 255, np.uint8)]), 'RGBA').save(os.path.join(cls.tmp, 'red.png'))
        a = np.zeros((256, 256, 4), np.uint8); a[:, :, :3] = 255; yy, xx = np.mgrid[0:256, 0:256]; a[:, :, 3] = ((np.abs(xx - 128) + np.abs(yy - 128)) < 110) * 255
        Image.fromarray(a, 'RGBA').save(os.path.join(cls.tmp, 'dia.png')); r = RS.import_mask(proj, os.path.join(cls.tmp, 'dia.png')); assert r['ok'], r
        specs = [('none', None), ('rect-bd', {'k': 'rect', 'bd': {'w': 0.03, 'c': '#ffffff'}})] + [(k, {'k': k, 'r': 0.25}) for k in ('round', 'circle', 'pill', 'hex', 'star', 'heart', 'bubble')] + [
            ('round-bd', {'k': 'round', 'r': 0.2, 'bd': {'w': 0.04, 'c': '#ffee00'}}), ('circle-sh', {'k': 'circle', 'sh': {'op': 0.6, 'blur': 0.06, 'dx': 0.02, 'dy': 0.05, 'c': '#000000'}}),
            ('heart-both', {'k': 'heart', 'bd': {'w': 0.03, 'c': '#00ccff'}, 'sh': {'op': 0.8, 'blur': 0.04, 'dx': -0.03, 'dy': 0.03}}), ('custom', {'k': 'custom', 'mask': r['mask'], 'bd': {'w': 0.03, 'c': '#ffffff'}, 'sh': {'op': 0.5, 'blur': 0.04, 'dx': 0, 'dy': 0.04}})]
        cls.items = {}; cases = []
        for name, shape in specs:
            o = {'id': 'o1', 'media': 'm', 'dur': 2, 'start_s': 0, 'tf': {'anchor': 'c', 'x': 0.5, 'y': 0.5, 'w': 0.5, 'rot': 0, 'opacity': 1}, 'crop': {'cx': .5, 'cy': .5, 'zoom': 1, 'aspect': '1:1'}}
            if shape: o['shape'] = shape
            it = RL.clean_item(o); cls.items[name] = it; m = None
            if it.get('shape', {}).get('k') == 'custom':
                d = RS.mask_dir(proj); u = lambda f: 'file://' + os.path.join(d, f); m = {'url': u(it['shape']['mask']), 'sdf': u(it['shape']['mask'][:-4] + '.sdf.png')}
            cases.append({'name': name, 'item': it, 'mask': m})
        spec = {'W': W, 'H': H, 'src': {'url': 'file://' + os.path.join(cls.tmp, 'red.png'), 'sw': SW, 'sh': SH}, 'cases': cases}
        sf, of = os.path.join(cls.tmp, 'spec.json'), os.path.join(cls.tmp, 'out.json'); json.dump(spec, open(sf, 'w'))
        r = subprocess.run([ELECTRON, os.path.join(ROOT, 'tests', 'shapes_gl_main.js'), sf, of], capture_output=True, text=True, timeout=240)
        cls.err = r.stderr[-800:]; cls.out = json.load(open(of))['cases'] if os.path.exists(of) else None

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, ignore_errors=True)

    def _cmp(self, name, mae=0.6, mx=6, frac=0.002):
        self.assertTrue(self.out, 'Electron 沒有輸出：' + self.err)
        c = next(x for x in self.out if x['name'] == name); self.assertNotIn('err', c, c); self.assertFalse(c.get('pending')); self.assertEqual((c['w'], c['h']), (W, H))
        got = np.frombuffer(base64.b64decode(c['b64']), np.uint8).reshape(H, W, 4).astype(float)
        it = self.items[name]; it = dict(it, shape=it.get('shape') or {'k': 'rect'}); want = expected(it, W, H, self.proj) * 255.0
        d = np.abs(got - want); self.assertLess(float(d.max()), mx + 1e-9, '%s：最大差 %.1f 在 %s' % (name, d.max(), np.unravel_index(d.argmax(), d.shape)))
        self.assertLess(float(d.mean()), mae, name); self.assertLess(float((d.max(axis=2) > 3).mean()), frac, '%s：差>3 的像素比例' % name)
        return got

    def test_1_none_and_rect_border(self): self._cmp('none'); self._cmp('rect-bd')
    def test_2_builtin(self):
        for k in ('round', 'circle', 'pill', 'hex', 'star', 'heart', 'bubble'): self._cmp(k)
    def test_3_border_shadow(self):
        for n in ('round-bd', 'circle-sh', 'heart-both'): self._cmp(n)
    def test_4_custom(self): self._cmp('custom', mae=0.8, mx=10, frac=0.004)


if __name__ == '__main__':
    unittest.main(verbosity=2)
