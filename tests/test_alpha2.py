# -*- coding: utf-8 -*-
"""alpha2 透明素材疊加第二期（內部計畫文件 §八第二期）：
  1. reel_layers：blend／edge／kf 三個新欄位清理（沒動過不寫）；舊專案 clean 結果位元組不變
  2. 關鍵影格逐格幾何：reel_layers.ov_geom_at／tf_at ＝ overlay_gl.js frameGeomAt／tfAt（整數全等，隨機 300 例）
  3. reel_data 預乘偵測（straight／premul 夾具）
  4. reel_render：普通模式成片不變；混合模式逐像素對公式；預乘＝去黑邊；關鍵影格逐格位置
  5. reel_xml：alphatype／compositemode／adjust-blend／關鍵影格
夾具在測試裡現做（tempfile）。執行：~/venvs/editdesk/bin/python -I tests/test_alpha2.py（要 ffmpeg、Pillow、numpy、node）"""
import json, os, random, shutil, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
sys.path.insert(0, os.path.join(ROOT, 'tests'))
import reel_layers as RL  # noqa: E402

NODE = shutil.which('node')
JS = os.path.join(ROOT, 'desktop', 'reel', 'overlay_gl.js')
try:
    import common, numpy as np
    from PIL import Image
    import reel_data
    FF = common.load_tools()['ffmpeg']; FP = common.load_tools().get('ffprobe', 'ffprobe'); HAS = bool(shutil.which(FF) or os.path.exists(FF))
except Exception:
    HAS = False


def node(js):
    r = subprocess.run([NODE, '-'], input=js, capture_output=True, text=True, encoding='utf-8')
    if r.returncode: raise RuntimeError(r.stderr)
    return json.loads(r.stdout)


def rnd_kf(rng, p, lo, hi, dur):
    n = rng.randint(1, 4); pts = []
    for _ in range(n): pts.append({'t': round(rng.uniform(-0.2, dur + 0.2), 3), 'v': rng.uniform(lo, hi), 'ease': rng.choice(['linear', 'in', 'out', 'inout', 'zz'])})
    return pts


class Data(unittest.TestCase):
    def test_1_clean_fields(self):
        base = {'id': 'o1', 'media': 'm', 'dur': 2}
        y = RL.clean_item(base)
        for k in ('blend', 'edge', 'kf'): self.assertNotIn(k, y, '沒動過不寫 %s' % k)
        y = RL.clean_item(dict(base, blend='normal', edge='bogus', kf={'zz': [{'t': 0, 'v': 1}]}))
        for k in ('blend', 'edge', 'kf'): self.assertNotIn(k, y)
        y = RL.clean_item(dict(base, blend='screen', edge='premul', kf={'w': [{'t': 1, 'v': 9}, {'t': 0, 'v': 0.3, 'ease': 'linear'}], 'opacity': [{'t': 'x', 'v': 1}]}))
        self.assertEqual((y['blend'], y['edge']), ('screen', 'premul'))
        self.assertEqual(y['kf'], {'w': [{'t': 0.0, 'v': 0.3, 'ease': 'linear'}, {'t': 1.0, 'v': 4.0, 'ease': 'inout'}]}, '依 t 排序、夾範圍、沒合法點的屬性丟掉')
        self.assertEqual(RL.edge_premul({}, True), False, '沒寫 edge＝straight（舊行為）')
        self.assertEqual(RL.edge_premul({'edge': 'auto'}, True), True); self.assertEqual(RL.edge_premul({'edge': 'auto'}, False), False)
        self.assertEqual(RL.edge_premul({'edge': 'straight'}, True), False); self.assertEqual(RL.edge_premul({'edge': 'premul'}, False), True)

    @unittest.skipUnless(NODE, '沒有 node')
    def test_2_kf_parity(self):
        """關鍵影格逐格：Python ov_geom_at ＝ JS frameGeomAt（整數全等）、ov_alpha 同。"""
        rng = random.Random(7); cases = []
        for _ in range(300):
            dur = round(rng.uniform(0.3, 6), 3); kf = {}
            for p, (lo, hi) in RL.KF_OV.items():
                if rng.random() < 0.5: kf[p] = rnd_kf(rng, p, lo * 0.5 if p == 'rot' else lo, hi * 0.5 if p == 'rot' else hi, dur)
            o = RL.clean_item({'id': 'o', 'media': 'm', 'dur': dur, 'start_s': round(rng.uniform(0, 10), 3), 'kf': kf,
                               'tf': {'anchor': rng.choice(RL.ANCHORS), 'x': rng.uniform(-0.2, 1.2), 'y': rng.uniform(-0.2, 1.2), 'w': rng.uniform(0.05, 1.5), 'rot': rng.choice([0, 30]), 'opacity': rng.choice([1, 0.5])},
                               'crop': {'cx': rng.uniform(0, 1), 'cy': rng.uniform(0, 1), 'zoom': rng.choice([1, 2.5]), 'aspect': rng.choice(['src', '1:1'])},
                               'fade': {'in': rng.choice([0, 0.3]), 'out': rng.choice([0, 0.4])}})
            sw, sh = rng.choice([(1920, 1080), (1080, 1080), (640, 480)]); W, H = rng.choice([(1080, 1920), (1080, 1350), (540, 960)]); fps = rng.choice([30, 30000 / 1001., 25])
            nf = int(round(dur * fps)); ks = sorted(set([0, nf - 1] + [rng.randrange(max(1, nf)) for _ in range(12)]))
            cases.append({'o': o, 'W': W, 'H': H, 'sw': sw, 'sh': sh, 'fps': fps, 'ks': ks, 'nf': nf})
        py = []
        for c in cases:
            row = []
            for k in c['ks']:
                g = RL.ov_geom_at(c['o'], k, c['W'], c['H'], c['sw'], c['sh'], c['fps'])
                row.append([list(g['crop']), g['bw'], g['bh'], g['rw'], g['rh'], g['x'], g['y'], round(g['rot'], 6), round(g['op'], 6), round(RL.ov_alpha(g, k, c['nf']), 6)])
            py.append(row)
        js = node("""const O=require(%r);const C=%s;console.log(JSON.stringify(C.map(c=>c.ks.map(k=>{const g=O.frameGeomAt(c.o,k,c.W,c.H,c.sw,c.sh,c.fps);const r6=v=>Math.round(v*1e6)/1e6;
          return [g.crop,g.bw,g.bh,g.rw,g.rh,g.x,g.y,r6(g.rot),r6(g.op),r6(O.frameAlpha(g,k,c.nf))];}))))""" % (JS, json.dumps(cases)))
        eq = lambda a, b: a[0] == b[0] and all(abs(float(x) - float(y)) < 1e-9 for x, y in zip(a[1:], b[1:]))
        bad = [(i, j, a, b) for i, (p, q) in enumerate(zip(py, js)) for j, (a, b) in enumerate(zip(p, q)) if not eq(a, b)]
        self.assertEqual(bad[:3], [], '%d 格不一致' % len(bad))
        moved = sum(1 for c, p in zip(cases, py) if len({json.dumps(r[5:7]) for r in p}) > 1)
        self.assertGreater(moved, 50, '關鍵影格真的有在動')


def sh(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode != 0: raise RuntimeError(' '.join(map(str, cmd[:10])) + '\n' + r.stderr[-800:])
    return r


def wj(obj, *p):
    with open(os.path.join(*p), 'w', encoding='utf-8') as f: json.dump(obj, f)


def make_project(d, media_dir, story, layers=None):
    if os.path.exists(d): shutil.rmtree(d)
    os.makedirs(os.path.join(d, 'reel'))
    wj({'name': 'a2', 'media': {'dir': media_dir}, 'output': {'width': 1080, 'height': 1920, 'fps_num': 30, 'fps_den': 1}}, d, 'project.json')
    wj({'version': 1, 'fps': 30, 'story': story}, d, 'reel', 'story.json')
    wj({'captions': {'enabled': False}, 'audio': {'loudnorm': False, 'duck': False}}, d, 'reel', 'settings.json')
    if layers is not None: wj(layers, d, 'reel', 'layers.json')


def render(d, *extra):
    r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'reel_render.py'), '--project', d] + list(extra), capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=900)
    j = json.loads([l for l in r.stdout.splitlines() if l.startswith('{')][-1])
    if not j.get('ok'): raise RuntimeError(r.stdout[-1500:] + r.stderr[-800:])
    return j, r.stdout


def frames(mp4, idx, w=1080, h=1920):
    sel = '+'.join('eq(n\\,%d)' % i for i in idx)
    raw = subprocess.run([FF, '-v', 'error', '-i', mp4, '-vf', "select='%s',scale=out_color_matrix=bt709:in_color_matrix=bt709" % sel, '-fps_mode', 'passthrough', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True).stdout
    n = len(raw) // (w * h * 3); return [np.frombuffer(raw[i * w * h * 3:(i + 1) * w * h * 3], np.uint8).reshape(h, w, 3) for i in range(n)]


def out(d): return os.path.join(d, 'exports', os.path.basename(d).split('_', 1)[-1] + '_reel.mp4')


def clip(i, rel, a=0.0, b=1.0, **kw): return dict({'id': 's%d' % i, 'source': rel, 'in_s': a, 'out_s': b, 'speed': 1.0, 'mute': True, 'crop': {'cx': .5, 'cy': .5, 'zoom': 1.0}, 'caption': '', 'kb': {'mode': 'none'}}, **kw)


def ov(rel, dur=2.0, off=0.0, **kw):
    return dict({'id': 'o1', 'track': 'v2', 'kind': 'media', 'media': reel_data.media_id(rel), 'source': rel, 'anchor': {'clip': 's1', 'off': off}, 'dur': dur, 'in_s': 0, 'speed': 1,
                 'tf': {'anchor': 'c', 'x': 0.5, 'y': 0.5, 'w': 0.5, 'rot': 0, 'opacity': 1}, 'crop': {'cx': .5, 'cy': .5, 'zoom': 1, 'aspect': 'src'}, 'fade': {'in': 0, 'out': 0}}, **kw)


BG = (32, 64, 160)          # V1 底色（RGB）
OVC = (200, 120, 40)        # 疊加顏色


@unittest.skipUnless(HAS, '需要 ffmpeg、numpy、Pillow')
class Render(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='alpha2_'); cls.md = os.path.join(cls.tmp, 'media'); os.makedirs(cls.md); md = cls.md
        sh([FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=0x%02x%02x%02x:s=1920x1080:r=30:d=4' % BG, '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '12', os.path.join(md, 'bg.mp4')])
        a = np.zeros((200, 200, 4), np.uint8); a[:, :, :3] = OVC; a[:, :100, 3] = 255; a[:, 100:, 3] = 128            # 左半不透明、右半 50%
        Image.fromarray(a, 'RGBA').save(os.path.join(md, 'half.png'))
        b = np.zeros((200, 200, 4), np.uint8); b[:, :, :3] = 255; b[:, :, 3] = 128; Image.fromarray(b, 'RGBA').save(os.path.join(md, 'straight.png'))   # straight：白、50%
        c = np.zeros((200, 200, 4), np.uint8); c[:, :, :3] = 128; c[:, :, 3] = 128; c[:40, :40] = (255, 255, 255, 255); Image.fromarray(c, 'RGBA').save(os.path.join(md, 'premul.png'))   # 預乘：白×50%＝128
        p = os.path.join(md, 'premul4444.mov')
        sh([FF, '-v', 'error', '-y', '-loop', '1', '-framerate', '30', '-t', '1', '-i', os.path.join(md, 'premul.png'), '-c:v', 'prores_ks', '-profile:v', '4444', '-pix_fmt', 'yuva444p10le', p])
        d = np.zeros((100, 100, 4), np.uint8); d[:, :, 0] = 255; d[:, :, 3] = 255; Image.fromarray(d, 'RGBA').save(os.path.join(md, 'red.png'))

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_3_premul_detect(self):
        P = lambda n: reel_data.alpha_info(os.path.join(self.md, n), 'image' if n.endswith('.png') else 'video', FP, FF)
        self.assertEqual((P('straight.png')['alpha'], P('straight.png')['premul']), (True, False))
        self.assertEqual((P('premul.png')['alpha'], P('premul.png')['premul']), (True, True))
        self.assertTrue(P('premul4444.mov')['premul'], 'ProRes 4444 預乘（YUV 轉回 RGB 有 1～2 階雜訊）')
        self.assertEqual(P('half.png')['premul'], False, '顏色比 alpha 亮＝一定是 straight')
        self.assertEqual(P('red.png')['premul'], False, '不透明＝不判')

    def _mid(self, f, x0, x1, y0=900, y1=1020): return np.median(f[y0:y1, x0:x1].reshape(-1, 3), axis=0)

    def test_4_blend_modes(self):
        """濾色／色彩增值／變亮：成片＝底×(1−a)＋M(底, 疊)×a（gamma 編碼值上算），左半 a＝1、右半 a≈0.5；正常＝照舊。"""
        oc = np.array(OVC, float)
        M = {None: lambda b, o: o, 'screen': lambda b, o: 255 - (255 - b) * (255 - o) / 255, 'multiply': lambda b, o: b * o / 255, 'lighten': np.maximum}
        for mode, fn in M.items():
            d = os.path.join(self.tmp, 'pb_%s' % mode); kw = {'blend': mode} if mode else {}
            make_project(d, self.md, [clip(1, 'bg.mp4', 0, 3.0)], {'items': [ov('half.png', 2.0, 0.5, **kw)]}); render(d)
            f = frames(out(d), [40])[0]; full, half = self._mid(f, 300, 520), self._mid(f, 560, 780); bg = self._mid(f, 20, 120)   # 底色以成片量到的為準（x264＋601→709 會差幾階）
            r = fn(bg, oc)
            for got, a in ((full, 1.0), (half, 128 / 255.)):
                want = bg * (1 - a) + r * a
                self.assertLess(float(np.abs(got - want).max()), 7, '%s a=%.2f：要 %s 實得 %s' % (mode, a, want.round(), got))
            self.assertLess(float(np.abs(bg - np.array(BG, float)).max()), 9, '%s：疊加外面＝原畫面' % mode)

    def test_5_premul_edge(self):
        """預乘素材：edge 沒寫＝舊行為（當 straight，半透明處偏暗）；premul／auto（偵測到）＝還原成白。"""
        for edge, want_white in ((None, False), ('straight', False), ('premul', True), ('auto', True)):
            for rel in ('premul.png', 'premul4444.mov'):
                d = os.path.join(self.tmp, 'pe_%s_%s' % (edge, rel[-3:])); kw = {'edge': edge} if edge else {}
                make_project(d, self.md, [clip(1, 'bg.mp4', 0, 3.0)], {'items': [ov(rel, 1.0, 0.5, **kw)]}); render(d)
                f = frames(out(d), [20])[0]; got = self._mid(f, 600, 780, 1000, 1180); bg = self._mid(f, 20, 120)
                want = bg * 0.5 + (255 if want_white else 128) * 0.5
                self.assertLess(float(np.abs(got - want).max()), 8, '%s %s：要 %s 實得 %s' % (rel, edge, want.round(), got))

    def test_6_kf_motion(self):
        """關鍵影格：位置 x 0.2→0.8（線性）、大小 w 0.1→0.3、不透明度 1→0.5、旋轉 0→90；逐格中心／大小對 Python 表（±2 px），alpha 對表（±0.04）。"""
        kf = {'x': [{'t': 0, 'v': 0.2, 'ease': 'linear'}, {'t': 1.5, 'v': 0.8}], 'w': [{'t': 0.5, 'v': 0.1, 'ease': 'in'}, {'t': 1.5, 'v': 0.3}],
              'opacity': [{'t': 0, 'v': 1, 'ease': 'linear'}, {'t': 2, 'v': 0.5}], 'rot': [{'t': 1, 'v': 0, 'ease': 'linear'}, {'t': 2, 'v': 90}]}
        o = ov('red.png', 2.0, 0.5, kf=kf); d = os.path.join(self.tmp, 'pk'); make_project(d, self.md, [clip(1, 'bg.mp4', 0, 3.0)], {'items': [o]}); render(d)
        co = RL.clean_item(o); ks = [0, 7, 15, 23, 30, 37, 45, 52, 59]; fr = frames(out(d), [15 + k for k in ks])
        for k, f in zip(ks, fr):
            bg = np.median(f[20:120, 20:120].reshape(-1, 3), axis=0)
            g = RL.ov_geom_at(co, k, 1080, 1920, 100, 100, 30.0); a = RL.ov_alpha(g, k, 60)
            red = (f[:, :, 0].astype(int) - f[:, :, 2].astype(int)) > 40; ys, xs = np.nonzero(red)
            cx, cy = g['x'] + g['rw'] / 2.0, g['y'] + g['rh'] / 2.0
            self.assertLess(abs(xs.mean() - cx), 2.5, 'k=%d 中心 x 要 %.1f 實得 %.1f' % (k, cx, xs.mean()))
            self.assertLess(abs(ys.mean() - cy), 2.5, 'k=%d 中心 y' % k)
            area = g['bw'] * g['bh']; self.assertLess(abs(len(xs) - area) / area, 0.08, 'k=%d 面積要 %d 實得 %d' % (k, area, len(xs)))
            pr = f[int(cy) - 3:int(cy) + 3, int(cx) - 3:int(cx) + 3].reshape(-1, 3).mean(0); ga = (pr[0] - bg[0]) / (255 - bg[0])
            self.assertLess(abs(ga - a), 0.04, 'k=%d alpha 要 %.3f 實得 %.3f' % (k, a, ga))

    def test_7_kf_long_filter(self):
        """很長的關鍵影格（20 秒、每格都動）＝濾鏡圖走檔案（不爆命令列），照樣成功。"""
        kf = {'x': [{'t': i * 0.5, 'v': 0.2 + 0.6 * (i % 2), 'ease': 'inout'} for i in range(41)], 'y': [{'t': i * 0.5, 'v': 0.3 + 0.4 * (i % 2), 'ease': 'linear'} for i in range(41)]}
        sh([FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=0x%02x%02x%02x:s=640x360:r=30:d=21' % BG, '-c:v', 'libx264', '-pix_fmt', 'yuv420p', os.path.join(self.md, 'bg21.mp4')])
        d = os.path.join(self.tmp, 'pkl'); make_project(d, self.md, [clip(1, 'bg21.mp4', 0, 20.5)], {'items': [ov('red.png', 20.0, 0.0, kf=kf)]})
        j, so = render(d); self.assertTrue(j['ok'])

    def test_8_handoff(self):
        """交棒：Premiere compositemode／alphatype black／Basic Motion＋Opacity 關鍵影格；FCPXML adjust-blend mode、keyframeAnimation；沒設的片段不寫（舊專案 XML 不變）。"""
        import xml.etree.ElementTree as ET
        kf = {'x': [{'t': 0, 'v': 0.2, 'ease': 'linear'}, {'t': 1.0, 'v': 0.8}], 'opacity': [{'t': 0, 'v': 1}, {'t': 1.0, 'v': 0.4}]}
        its = [ov('half.png', 1.5, 0.2, blend='screen'), dict(ov('premul.png', 1.0, 0.5, edge='auto', kf=kf), id='o2', track='v3'), dict(ov('red.png', 1.0, 0.3), id='o3', track='v4')]
        d = os.path.join(self.tmp, 'px'); make_project(d, self.md, [clip(1, 'bg.mp4', 0, 3.0)], {'items': its})
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'reel_xml.py'), '--project', d, '--format', 'both'], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=600)
        self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-800:])
        xp = os.path.join(d, 'exports', 'px_reel_premiere.xml'); fp = os.path.join(d, 'exports', 'px_reel.fcpxml'); ET.parse(xp); ET.parse(fp)
        root = ET.parse(xp).getroot(); ci = {c.get('id'): c for c in root.iter('clipitem')}
        self.assertEqual(ci['ov-1'].findtext('compositemode'), 'screen'); self.assertIsNone(ci['ov-1'].find('alphatype'))
        self.assertEqual(ci['ov-2'].findtext('alphatype'), 'black', '預乘（自動＋偵測到）＝black')
        self.assertIsNone(ci['ov-3'].find('compositemode')); self.assertIsNone(ci['ov-3'].find('alphatype'))
        c2 = ET.tostring(ci['ov-2'], encoding='unicode'); self.assertGreaterEqual(c2.count('<keyframe>'), 4, '位置＋不透明度關鍵影格')
        fx = open(fp, encoding='utf-8').read()
        self.assertIn('mode="10"', fx); self.assertIn('<param name="position"><keyframeAnimation>', fx); self.assertEqual(fx.count('mode="'), 1)


if __name__ == '__main__':
    unittest.main(verbosity=2)
