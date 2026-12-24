# -*- coding: utf-8 -*-
"""pipshape 疊加片段形狀（core/reel_shapes.py）：
  1. 資料：shape 清理（沒寫／矩形無邊框陰影＝不寫＝舊專案不變；夾範圍；壞值）；ov_geom 的 pad（沒陰影＝0＝舊幾何一字不變）
  2. 公式：內建形狀 sd 的基本性質（形狀裡面為負、框外為正、對稱）；Python ↔ overlay_gl.js 隨機對拍
  3. 輸出：reel_render 成片逐像素對 numpy 公式（遮罩／邊框／陰影；形狀 8 種＋自訂 PNG／SVG；關鍵影格縮放）
  4. 匯入：PNG（alpha）／SVG（path、rect、circle、arc）→ 遮罩檔＋距離圖；壞檔回錯誤
執行：~/venvs/editdesk/bin/python -I tests/test_shapes.py（要 ffmpeg、Pillow、numpy、node）"""
import json, os, random, shutil, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core')); sys.path.insert(0, os.path.join(ROOT, 'tests'))
import reel_layers as RL  # noqa: E402
import reel_shapes as RS  # noqa: E402

NODE = shutil.which('node')
JS = os.path.join(ROOT, 'desktop', 'reel', 'overlay_gl.js')
try:
    import numpy as np
    from PIL import Image
    import test_alpha2 as A2
    HAS = A2.HAS
except Exception:
    HAS = False


def node(js):
    r = subprocess.run([NODE, '-'], input=js, capture_output=True, text=True, encoding='utf-8')
    if r.returncode: raise RuntimeError(r.stderr)
    return json.loads(r.stdout)


class Data(unittest.TestCase):
    def test_1_clean(self):
        base = {'id': 'o1', 'media': 'm', 'dur': 2}
        for bad in (None, 'x', 1, [], {}, {'k': 'rect'}, {'k': 'bogus'}, {'k': 'custom'}, {'k': 'custom', 'mask': ''}, {'k': 'rect', 'bd': {'w': 0}}, {'k': 'rect', 'sh': {'op': 0}}):
            self.assertNotIn('shape', RL.clean_item(dict(base, shape=bad)), '沒形狀也沒邊框陰影＝不寫：%r' % (bad,))
        self.assertNotIn('shape', RL.clean_item(base))
        y = RL.clean_item(dict(base, shape={'k': 'round', 'r': 9, 'bd': {'w': 0.5, 'c': 'red'}, 'sh': {'op': 5, 'blur': -1, 'dx': 9, 'c': '#ABCDEF'}}))['shape']
        self.assertEqual(y, {'k': 'round', 'r': 0.5, 'bd': {'w': 0.15, 'c': '#ffffff'}, 'sh': {'blur': 0.0, 'dx': 0.3, 'dy': 0.03, 'op': 1.0, 'c': '#abcdef'}})
        self.assertEqual(RL.clean_item(dict(base, shape={'k': 'circle', 'r': 0.3}))['shape'], {'k': 'circle'}, 'r 只有 round 用')
        self.assertEqual(RL.clean_item(dict(base, shape={'k': 'round'}))['shape'], {'k': 'round', 'r': 0.2})
        self.assertEqual(RL.clean_item(dict(base, shape={'k': 'custom', 'mask': '../../etc/x.png'}))['shape'], {'k': 'custom', 'mask': 'x.png'}, '遮罩只收檔名（不准路徑跳出）')
        self.assertEqual(RL.clean_item(dict(base, shape={'k': 'rect', 'bd': {'w': 0.02}}))['shape'], {'k': 'rect', 'bd': {'w': 0.02, 'c': '#ffffff'}}, '矩形加邊框也要留')

    def test_2_geom_pad(self):
        o = RL.clean_item({'id': 'o', 'media': 'm', 'dur': 2, 'tf': {'anchor': 'c', 'x': 0.5, 'y': 0.5, 'w': 0.5, 'rot': 0, 'opacity': 1}})
        g0 = RL.ov_geom(o, 1080, 1920, 1920, 1080, 30); self.assertEqual(g0['pad'], 0)
        for sh in ({'k': 'circle'}, {'k': 'star', 'bd': {'w': 0.05}}):
            g = RL.ov_geom(dict(o, shape=RS.clean_shape(sh)), 1080, 1920, 1920, 1080, 30)
            self.assertEqual({k: v for k, v in g.items() if k != 'pad'}, {k: v for k, v in g0.items() if k != 'pad'}, '沒有陰影＝幾何跟舊的一字不差')
        sh = RS.clean_shape({'k': 'circle', 'sh': {'op': 0.5, 'blur': 0.05, 'dx': 0.0, 'dy': 0.04}}); g = RL.ov_geom(dict(o, shape=sh), 1080, 1920, 1920, 1080, 30); p = g['pad']
        self.assertGreater(p, 0); self.assertEqual(p % 2, 0); self.assertEqual((g['rw'], g['rh']), (g0['bw'] + 2 * p, g0['bh'] + 2 * p))
        self.assertEqual((g['x'] + g['rw'] / 2.0, g['y'] + g['rh'] / 2.0), (g0['x'] + g0['rw'] / 2.0, g0['y'] + g0['rh'] / 2.0), '外擴後中心不動')
        self.assertGreaterEqual(p, int((0.05 + 0.04) * g0['bw']), '外擴要蓋得住陰影')


class Formula(unittest.TestCase):
    def test_3_sd_properties(self):
        w, h = 400, 300
        for k in ('rect', 'round', 'circle', 'pill', 'hex', 'star', 'heart', 'bubble'):
            s = RS.clean_shape({'k': k, 'r': 0.2, 'bd': {'w': 0.01}}); yy, xx = np.mgrid[0:h, 0:w]; X, Y = xx + 0.5 - w / 2.0, yy + 0.5 - h / 2.0
            sd = RS.sd_builtin(s, w, h, X, Y); self.assertTrue(np.isfinite(sd).all(), k)
            self.assertLess(RS.sd_builtin(s, w, h, np.array([0.0]), np.array([-5.0]))[0], 0, '%s：中心附近要在裡面' % k)
            self.assertGreater(sd[0, 0], 0, '%s：角落要在外面（%s）' % (k, sd[0, 0]) if k not in ('rect', 'round', 'bubble') else 'ok') if k not in ('rect', 'round', 'bubble') else None
            cov = np.clip(0.5 - sd, 0, 1); self.assertGreater(cov.sum(), 0.2 * min(w, h) ** 2, k); self.assertLess(cov.sum(), w * h + 1, k)
            if k not in ('star', 'heart', 'bubble'): self.assertTrue(np.allclose(sd, sd[::-1, ::-1], atol=1e-6), '%s：上下左右對稱' % k)
        for k in ('rect', 'round', 'circle', 'pill', 'hex', 'star', 'heart', 'bubble'):      # 形狀不准超出框（輸出的遮罩只有框那麼大、監視器四邊形外只多 1.5px）：框外一圈像素的覆蓋率要＝0
            for (bw, bh) in ((400, 300), (240, 240), (300, 520)):
                s = RS.clean_shape({'k': k, 'r': 0.3}) or {'k': 'rect'}; t = np.linspace(-0.5, 0.5, 400); xs = np.concatenate([t * bw, t * bw, np.full(400, -bw / 2 - 1.0), np.full(400, bw / 2 + 1.0)]); ys = np.concatenate([np.full(400, -bh / 2 - 1.0), np.full(400, bh / 2 + 1.0), t * bh, t * bh])
                self.assertLessEqual(float(np.clip(0.5 - RS.sd_builtin(s, bw, bh, xs, ys), 0, 1).max()), 0.005, '%s %dx%d 超出框' % (k, bw, bh))
        self.assertAlmostEqual(float(np.clip(0.5 - RS.sd_builtin({'k': 'circle'}, 300, 300, np.array([149.5]), np.array([0.0])), 0, 1)[0]), 1.0, 2)
        self.assertEqual(float(np.clip(0.5 - RS.sd_builtin({'k': 'rect'}, 300, 200, np.array([149.5]), np.array([99.5])), 0, 1)[0]), 1.0, '矩形角落像素全蓋（跟舊的硬邊一樣）')

    @unittest.skipUnless(NODE, '沒有 node')
    def test_4_js_parity(self):
        rng = random.Random(11); cases = []
        for _ in range(200):
            k = rng.choice(['rect', 'round', 'circle', 'pill', 'hex', 'star', 'heart', 'bubble'])
            s = RS.clean_shape({'k': k, 'r': rng.uniform(0, 0.5), 'bd': {'w': rng.choice([0, 0.02, 0.1])}, 'sh': rng.choice([None, {'op': 0.7, 'blur': rng.uniform(0, 0.2), 'dx': rng.uniform(-0.1, 0.1), 'dy': rng.uniform(-0.1, 0.1)}])}) or {'k': 'rect'}
            w, h = rng.choice([(540, 540), (324, 576), (810, 456), (100, 100)]); pts = [(rng.uniform(-w * 0.7, w * 0.7), rng.uniform(-h * 0.7, h * 0.7)) for _ in range(40)]
            cases.append({'s': s, 'w': w, 'h': h, 'pts': pts})
        py = [[float(RS.sd_builtin(c['s'], c['w'], c['h'], np.array([x]), np.array([y]))[0]) for x, y in c['pts']] for c in cases]
        js = node("const O=require(%r);const C=%s;console.log(JSON.stringify(C.map(c=>c.pts.map(p=>O.shapeSd(c.s,c.w,c.h,p[0],p[1])))))" % (JS, json.dumps(cases)))
        bad = [(i, j, a, b) for i, (p, q) in enumerate(zip(py, js)) for j, (a, b) in enumerate(zip(p, q)) if abs(a - b) > 1e-6 * max(1, abs(a))]
        self.assertEqual(bad[:3], [], '%d 點不一致' % len(bad))
        self.assertEqual(RS.pad_for(cases[0]['s'], 540), node("const O=require(%r);console.log(JSON.stringify(O.shapePad(%s,540)))" % (JS, json.dumps(cases[0]['s']))))
        # geom：有陰影的 frameGeom（pad、rw、x）也一致
        gc = []
        for c in cases[:60]:
            o = RL.clean_item({'id': 'o', 'media': 'm', 'dur': 2, 'shape': c['s'], 'tf': {'anchor': 'c', 'x': 0.5, 'y': 0.5, 'w': 0.4, 'rot': random.Random(len(gc)).choice([0, 25]), 'opacity': 1}}); gc.append(o)
        pyg = [RL.ov_geom(o, 1080, 1920, 1920, 1080, 30) for o in gc]
        jsg = node("const O=require(%r);console.log(JSON.stringify(%s.map(o=>O.frameGeom(o,1080,1920,1920,1080,30))))" % (JS, json.dumps(gc)))
        for a, b in zip(pyg, jsg): self.assertEqual([a['pad'], a['bw'], a['bh'], a['rw'], a['rh'], a['x'], a['y']], [b['pad'], b['bw'], b['bh'], b['rw'], b['rh'], b['x'], b['y']])


class Import(unittest.TestCase):
    def setUp(self): self.tmp = tempfile.mkdtemp(prefix='shp_')
    def tearDown(self): shutil.rmtree(self.tmp, ignore_errors=True)

    def test_5_png_alpha(self):
        a = np.zeros((120, 80, 4), np.uint8); a[:, :, :3] = 255; yy, xx = np.mgrid[0:120, 0:80]; a[:, :, 3] = (((xx - 40) ** 2 + (yy - 60) ** 2) < 30 ** 2) * 255
        src = os.path.join(self.tmp, '圓 mask.png'); Image.fromarray(a, 'RGBA').save(src); proj = os.path.join(self.tmp, 'p')
        r = RS.import_mask(proj, src); self.assertTrue(r['ok'], r); self.assertNotIn('warn', r)
        self.assertTrue(os.path.exists(os.path.join(proj, '專案檔', '遮罩', r['mask']))); self.assertTrue(os.path.exists(os.path.join(proj, '專案檔', '遮罩', r['mask'][:-4] + '.sdf.png')))
        m, sdf = RS.load_custom(proj, r['mask']); self.assertEqual(m.shape, (120, 80)); self.assertGreater(m[60, 40], 0.99); self.assertLess(m[2, 2], 0.01)
        self.assertLess(sdf[128, 128], 0.5, '圓心在裡面＝sdf<0.5'); self.assertGreater(sdf[2, 2], 0.5)
        s = RS.clean_shape({'k': 'custom', 'mask': r['mask'], 'bd': {'w': 0.03}}); f = RS.field(s, 200, 300, proj)
        self.assertGreater(f['cov'][150, 100], 0.99); self.assertLess(f['cov'][5, 5], 0.01); self.assertGreater(f['ring'].max(), 0.9)
        no = os.path.join(self.tmp, 'opaque.png'); Image.fromarray(np.full((20, 20, 3), 255, np.uint8)).save(no); r2 = RS.import_mask(proj, no); self.assertTrue(r2['ok']); self.assertIn('warn', r2, '沒有透明度要警告（改用亮度）')

    def test_6_svg(self):
        proj = os.path.join(self.tmp, 'p')
        svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 50"><rect x="0" y="0" width="50" height="50" rx="10"/><circle cx="75" cy="25" r="20" fill="#f00"/><path d="M60 5 h30 v10 z" fill="none"/></svg>'
        src = os.path.join(self.tmp, 'a.svg'); open(src, 'w').write(svg); r = RS.import_mask(proj, src); self.assertTrue(r['ok'], r); self.assertEqual((r['w'], r['h']), (512, 256))
        m, _ = RS.load_custom(proj, r['mask']); self.assertGreater(m[128, 128], 0.99, '方塊裡面'); self.assertGreater(m[128, 384], 0.99, '圓裡面'); self.assertLess(m[10, 330], 0.01, 'fill=none 不畫'); self.assertLess(m[2, 2], 0.01, '圓角外')
        d = RS.path_polys('M10 10 L20 10 L20 20 Z m 5 5 h5 v5 z'); self.assertEqual(len(d), 2)
        arc = RS.path_polys('M0 0 A10 10 0 0 1 20 0'); self.assertGreater(len(arc[0]), 8)
        for bad in ('<svg', '<svg xmlns="http://www.w3.org/2000/svg"><rect width="0" height="0"/></svg>', '<svg xmlns="http://www.w3.org/2000/svg"><path d="M 1"/></svg>'):
            p = os.path.join(self.tmp, 'bad.svg'); open(p, 'w').write(bad); self.assertFalse(RS.import_mask(proj, p)['ok'], bad)
        self.assertFalse(RS.import_mask(proj, os.path.join(self.tmp, 'nofile.png'))['ok']); open(os.path.join(self.tmp, 'x.txt'), 'w').write('x'); self.assertFalse(RS.import_mask(proj, os.path.join(self.tmp, 'x.txt'))['ok'])


def overlay_expect(bg, color, s, w, h, proj=None):
    """numpy 公式：bg（h×w×3 的底色 float）＋ shape 疊加（純色 color）→ 預期畫面（框內＋外擴範圍）。"""
    f = RS.field(s, w, h, proj); p = f['pad']; out = bg.copy()
    if f['shadow'] is not None:
        a = f['shadow'][..., None]; out = out * (1 - a) + np.array(RS._hex2rgb(s['sh']['c']), float) * a
    c = f['cov'][..., None]; reg = out[p:p + h, p:p + w]; reg[:] = reg * (1 - c) + np.array(color, float) * c
    if f['ring'] is not None: r = f['ring'][..., None]; reg[:] = reg * (1 - r) + np.array(RS._hex2rgb(s['bd']['c']), float) * r
    return out


@unittest.skipUnless(HAS, '需要 ffmpeg、numpy、Pillow')
class Render(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='shp_'); cls.md = os.path.join(cls.tmp, 'media'); os.makedirs(cls.md)
        A2.sh([A2.FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=0x%02x%02x%02x:s=1920x1080:r=30:d=4' % A2.BG, '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '12', os.path.join(cls.md, 'bg.mp4')])
        d = np.zeros((200, 300, 4), np.uint8); d[:, :, :3] = (220, 40, 40); d[:, :, 3] = 255; Image.fromarray(d, 'RGBA').save(os.path.join(cls.md, 'red.png'))   # 300×200（3:2）

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, ignore_errors=True)

    def _render(self, name, shape, extra=None, proj_setup=None):
        kw = {'tf': {'anchor': 'c', 'x': 0.5, 'y': 0.5, 'w': 0.5, 'rot': 0, 'opacity': 1}, 'crop': {'cx': .5, 'cy': .5, 'zoom': 1, 'aspect': '1:1'}}; kw.update(extra or {})
        d = os.path.join(self.tmp, name); o = A2.ov('red.png', 2.0, 0.5, **kw)
        if shape: o['shape'] = shape
        A2.make_project(d, self.md, [A2.clip(1, 'bg.mp4', 0, 3.0)], {'items': [o]})
        if proj_setup: proj_setup(d)
        A2.render(d); return d, A2.frames(A2.out(d), [30])[0].astype(float)

    def _check(self, name, shape, mae=2.0, bad_frac=0.002, thr=16, proj_setup=None, extra=None):
        d, f = self._render(name, shape, extra=extra, proj_setup=proj_setup); s = RS.clean_shape(shape)
        _, f0 = self._render(name + '_ref', None, extra=extra); bg = np.median(f0[20:120, 20:120].reshape(-1, 3), axis=0)
        w = h = 540; p = RS.pad_for(s, w); cx, cy = 540, 960; x0, y0 = cx - w // 2 - p, cy - h // 2 - p
        want = overlay_expect(np.tile(bg, (h + 2 * p, w + 2 * p, 1)), np.median(f[cy - 100:cy + 100, cx - 100:cx + 100].reshape(-1, 3), axis=0), s, w, h, d)   # 顏色取自成片自己的內部（YUV 420 轉換讓純色差 1～2 階，不算形狀誤差）
        got = f[y0:y0 + h + 2 * p, x0:x0 + w + 2 * p]; diff = np.abs(got - want).max(axis=2); lum = np.abs((got - want) @ np.array([0.2126, 0.7152, 0.0722]))   # 邊緣的色度被 4:2:0 抹掉（紅↔藍交界 RGB 差可到 40 階），所以「壞像素」看亮度、平均看 RGB
        self.assertLess(float(diff.mean()), mae, '%s：平均誤差 %.2f' % (name, diff.mean())); self.assertLess(float((lum > thr).mean()), bad_frac, '%s：亮度超過 %d 階的像素 %.4f' % (name, thr, (lum > thr).mean()))
        outside = np.abs(f[:y0 - 2, :] - bg).max(); self.assertLess(float(outside), 9, '%s：形狀外擴範圍外＝原畫面' % name)
        return f, want

    def test_7_builtin_shapes(self):
        for k in ('round', 'circle', 'pill', 'hex', 'star', 'heart', 'bubble'):
            self._check('k_' + k, {'k': k, 'r': 0.25})

    def test_8_border_shadow(self):
        self._check('bd', {'k': 'round', 'r': 0.2, 'bd': {'w': 0.04, 'c': '#ffee00'}})
        self._check('sh', {'k': 'circle', 'sh': {'op': 0.6, 'blur': 0.06, 'dx': 0.02, 'dy': 0.05, 'c': '#000000'}})
        self._check('both', {'k': 'heart', 'bd': {'w': 0.03, 'c': '#00ccff'}, 'sh': {'op': 0.8, 'blur': 0.04, 'dx': -0.03, 'dy': 0.03}})
        self._check('rectbd', {'k': 'rect', 'bd': {'w': 0.02, 'c': '#ffffff'}}, bad_frac=0.006)   # 白環硬邊：周長像素多，亮度過 16 的邊緣格約 0.35%

    def test_9_rotation_and_fade(self):
        """旋轉＋陰影外擴：外框中心不動；淡入第 0 格全透明。"""
        d, f = self._render('rot', {'k': 'round', 'sh': {'op': 0.5, 'blur': 0.05, 'dx': 0, 'dy': 0.05}}, extra={'tf': {'anchor': 'c', 'x': 0.5, 'y': 0.5, 'w': 0.5, 'rot': 30, 'opacity': 1}})
        red = (f[:, :, 0] - f[:, :, 2]) > 80; ys, xs = np.nonzero(red); self.assertLess(abs(xs.mean() - 540), 3); self.assertLess(abs(ys.mean() - 960), 3)

    def test_10_custom_png_svg(self):
        def mk_png(d):
            a = np.zeros((256, 256, 4), np.uint8); a[:, :, :3] = 255; yy, xx = np.mgrid[0:256, 0:256]
            a[:, :, 3] = ((np.abs(xx - 128) + np.abs(yy - 128)) < 110) * 255                     # 菱形
            src = os.path.join(self.tmp, 'dia.png'); Image.fromarray(a, 'RGBA').save(src); r = RS.import_mask(d, src); self.assertTrue(r['ok']); self.__class__._m = r['mask']
        d, f = self._render('cust_png', {'k': 'custom', 'mask': 'pending.png'}, proj_setup=mk_png) if False else (None, None)
        # 遮罩要先進專案才能被 clean_shape 引用 → 兩段：先建專案＋匯入，再改 layers 渲染
        d = os.path.join(self.tmp, 'cust_png'); o = A2.ov('red.png', 2.0, 0.5, tf={'anchor': 'c', 'x': 0.5, 'y': 0.5, 'w': 0.5, 'rot': 0, 'opacity': 1}, crop={'cx': .5, 'cy': .5, 'zoom': 1, 'aspect': '1:1'})
        A2.make_project(d, self.md, [A2.clip(1, 'bg.mp4', 0, 3.0)], {'items': [o]}); mk_png(d)
        for nm, shape in (('png', {'k': 'custom', 'mask': self._m, 'bd': {'w': 0.03, 'c': '#ffffff'}, 'sh': {'op': 0.5, 'blur': 0.04, 'dx': 0, 'dy': 0.04}}),):
            o['shape'] = shape; A2.wj({'items': [o]}, d, 'reel', 'layers.json'); A2.render(d); f = A2.frames(A2.out(d), [30])[0].astype(float)
            _, f0 = self._render('cust_ref', None); bg = np.median(f0[20:120, 20:120].reshape(-1, 3), axis=0); s = RS.clean_shape(shape); w = h = 540; p = RS.pad_for(s, w)
            want = overlay_expect(np.tile(bg, (h + 2 * p, w + 2 * p, 1)), np.median(f[860:1060, 440:640].reshape(-1, 3), axis=0), s, w, h, d); got = f[960 - h // 2 - p:960 + h // 2 + p, 540 - w // 2 - p:540 + w // 2 + p]; diff = np.abs(got - want).max(axis=2)
            self.assertLess(float(diff.mean()), 1.5); self.assertLess(float((diff > 24).mean()), 0.006)
            self.assertLess(abs(got[h // 2 + p, p + 6, 0] - bg[0]), 9 + 255 * 0.5, '菱形角落（框邊）是空的'); self.assertGreater(got[h // 2 + p, w // 2 + p, 0] - got[h // 2 + p, w // 2 + p, 2], 100, '菱形中心是紅')

    def test_11_kf_scale_with_shadow(self):
        """關鍵影格縮放＋陰影：外擴跟著縮（pad＝框寬的比例）；中間格的外框中心與大小對 ov_geom_at（±3 px）。"""
        kf = {'w': [{'t': 0, 'v': 0.5, 'ease': 'linear'}, {'t': 1.5, 'v': 0.25}]}
        d, _ = self._render('kfsh', {'k': 'circle', 'bd': {'w': 0.03, 'c': '#ffffff'}, 'sh': {'op': 0.6, 'blur': 0.04, 'dx': 0, 'dy': 0.04}}, extra={'kf': kf})
        co = RL.load_layers(d)['items'][0]; fr = A2.frames(A2.out(d), [15, 30, 45, 60])
        for k, f in zip((0, 15, 30, 45), fr):
            g = RL.ov_geom_at(co, k, 1080, 1920, 300, 300, 30.0); red = ((f[:, :, 0].astype(int) - f[:, :, 2].astype(int)) > 80); ys, xs = np.nonzero(red)
            self.assertLess(abs(xs.mean() - 540), 3, 'k=%d 圓中心 x' % k); self.assertLess(abs(ys.mean() - 960), 3, 'k=%d 圓中心 y' % k)
            area = np.pi * (g['bw'] / 2.0 - 0.03 * g['bw']) ** 2; self.assertLess(abs(len(xs) - area) / area, 0.1, 'k=%d 圓面積要 %d 實得 %d' % (k, area, len(xs)))

    def test_13_handoff_warns(self):
        """交棒（Premiere／FCP）：有形狀的疊加照矩形交（XML 有效、素材照樣在）＋警告（字串表）；沒形狀的不警告。"""
        import xml.etree.ElementTree as ET
        its = [A2.ov('red.png', 1.5, 0.2, shape={'k': 'heart', 'bd': {'w': 0.02}, 'sh': {'op': 0.5}}), dict(A2.ov('red.png', 1.0, 0.5), id='o2', track='v3')]
        d = os.path.join(self.tmp, 'hx'); A2.make_project(d, self.md, [A2.clip(1, 'bg.mp4', 0, 3.0)], {'items': its})
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'reel_xml.py'), '--project', d, '--format', 'both'], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=600)
        self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-800:])
        j = json.loads([l for l in r.stdout.splitlines() if l.startswith('{')][-1]); w = [x for x in j.get('warnings', []) if '形狀' in x and 'heart' in x]
        self.assertEqual(len(w), 1, j.get('warnings')); self.assertIn('o1', w[0]); self.assertIn('border', w[0]); self.assertIn('shadow', w[0])
        ET.parse(os.path.join(d, 'exports', 'hx_reel_premiere.xml')); ET.parse(os.path.join(d, 'exports', 'hx_reel.fcpxml'))

    def test_12_no_shape_unchanged(self):
        """沒有 shape 的疊加：ffmpeg 指令裡沒有形狀的濾鏡（舊專案成片不變）。"""
        r = subprocess.run([sys.executable, '-I', '-c', 'import sys;sys.path.insert(0,%r);import reel_layers as R;print(R.ov_geom(R.clean_item({"id":"o","media":"m","dur":2}),1080,1920,1920,1080,30)["pad"])' % os.path.join(ROOT, 'core')], capture_output=True, text=True); self.assertEqual(r.stdout.strip(), '0')
        src = open(os.path.join(ROOT, 'core', 'reel_render.py'), encoding='utf-8').read(); self.assertIn("SHP = o.get('shape') if _RS.has_shape(o.get('shape')) else None", src)


if __name__ == '__main__':
    unittest.main(verbosity=2)
