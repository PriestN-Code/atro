# -*- coding: utf-8 -*-
"""A5 V2 疊加影像軌（N1 V2 步）：reel_render 兩階段輸出的逐格比對（設計 §9-2）。
夾具全部在測試裡用 ffmpeg 現做（不碰原始素材）：V1 兩段單色片（沒有紅色）；疊加＝ProRes 4444 紅色圓形（圓外透明），
每格綠色＝格號×8（讀回來就知道是疊加的第幾格），帶 440Hz 聲音。
  1. 位置：右上預設（邊距 40、框寬 0.3）→ 圓心座標與預期差 ≤1px（1080 基準）
  2. 時間：疊加第 k 格出現在成片 f0+k 格（逐格、0 誤差），f0−1 與 f0+nf 沒有疊加
  3. 推移轉場（pushl）：疊加跨接點 → 接點前後位置不變
  4. 溶接：疊加跨溶接 → 紅色不變（沒被交叉淡化）
  5. 沒有疊加（沒有 layers.json／軌道隱藏）＝跳過第 2 階段、輸出逐位元相同（EDITDESK_REEL_ENC=cpu）
  6. 多比例 1:1：右上仍貼右上、邊距一樣
  7. 聲音：D4 預設靜音＝那段沒聲音；打開＝有 440Hz
  8. 封面（--cover）落在疊加範圍內＝有疊加
執行：~/venvs/editdesk/bin/python -I tests/test_reel_v2_render.py（要 ffmpeg、Pillow、numpy）"""
import hashlib, json, os, shutil, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
try:
    import common, numpy as np
    from PIL import Image
    import reel_layers as RL
    FF = common.load_tools()['ffmpeg']; HAS = bool(shutil.which(FF) or os.path.exists(FF))
except Exception:
    HAS = False

FPS = 30


def sh(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode != 0: raise RuntimeError(' '.join(map(str, cmd[:10])) + '\n' + r.stderr[-800:])
    return r


def make_media(d):
    a, b, ov = os.path.join(d, 'a.mp4'), os.path.join(d, 'b.mp4'), os.path.join(d, 'ov.mov')
    for f, col in ((a, '0x2040a0'), (b, '0x208040')):
        sh([FF, '-y', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=%s:s=1920x1080:r=30:d=4' % col, '-c:v', 'libx264', '-pix_fmt', 'yuv420p', f])
    sh([FF, '-y', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=red:s=200x200:r=30:d=3', '-f', 'lavfi', '-i', 'sine=f=440:d=3:sample_rate=48000',
        '-vf', "format=rgba,geq=r='255':g='mod(N*8,256)':b='0':a='if(lt(hypot(X-100,Y-100),90),255,0)'",
        '-c:v', 'prores_ks', '-profile:v', '4444', '-pix_fmt', 'yuva444p10le', '-c:a', 'pcm_s16le', '-shortest', ov])
    return a, b, ov


def wj(obj, *p):
    with open(os.path.join(*p), 'w', encoding='utf-8') as f: json.dump(obj, f)


def make_project(d, media, story, layers, settings=None):
    if os.path.exists(d): shutil.rmtree(d)
    os.makedirs(os.path.join(d, 'reel'))
    wj({'name': 'v2t', 'output': {'width': 1080, 'height': 1920, 'fps_num': 30, 'fps_den': 1}}, d, 'project.json')
    a, b, ov = media
    med = [{'id': 'ma', 'rel': 'a.mp4', 'abs': a, 'kind': 'video'}, {'id': 'mb', 'rel': 'b.mp4', 'abs': b, 'kind': 'video'}, {'id': 'mo', 'rel': 'ov.mov', 'abs': ov, 'kind': 'video'}]
    wj({'version': 1, 'fps': 30, 'story': story, 'media': med}, d, 'reel', 'story.json')
    st = {'captions': {'enabled': False}, 'audio': {'loudnorm': False, 'duck': False}}; st.update(settings or {})
    wj(st, d, 'reel', 'settings.json')
    if layers is not None: wj(layers, d, 'reel', 'layers.json')


def render(d, *extra, env=None):
    r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'reel_render.py'), '--project', d] + list(extra), capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=900, env=dict(os.environ, **(env or {})))
    j = json.loads([l for l in r.stdout.splitlines() if l.startswith('{')][-1])
    if not j.get('ok'): raise RuntimeError(r.stdout[-1500:] + r.stderr[-800:])
    return j, r.stdout


def frames(mp4, idx, w=1080, h=1920):
    """讀出指定格（RGB numpy）。"""
    sel = '+'.join('eq(n\\,%d)' % i for i in idx)
    raw = subprocess.run([FF, '-v', 'error', '-i', mp4, '-vf', "select='%s',scale=out_color_matrix=bt709:in_color_matrix=bt709" % sel, '-fps_mode', 'passthrough', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True).stdout
    n = len(raw) // (w * h * 3); return [np.frombuffer(raw[i * w * h * 3:(i + 1) * w * h * 3], np.uint8).reshape(h, w, 3) for i in range(n)]


def md5(p):
    with open(p, 'rb') as f: return hashlib.md5(f.read()).hexdigest()


def red_mask(f): return (f[:, :, 0] > 180) & (f[:, :, 2] < 90)


def centroid(f):
    m = red_mask(f)
    if m.sum() < 50: return None
    ys, xs = np.nonzero(m); return xs.mean(), ys.mean(), m.sum()


def ovk(f):
    """疊加的第幾格（綠＝格號×8）：取圓心附近的綠色中位數。"""
    c = centroid(f)
    if not c: return None
    x, y = int(round(c[0])), int(round(c[1])); g = np.median(f[y - 20:y + 20, x - 20:x + 20, 1]); return int(round(g / 8.0))


def clip(i, m, a=0.0, b=3.0, **kw): return dict({'id': 's%d' % i, 'media': m, 'in_s': a, 'out_s': b, 'speed': 1.0, 'mute': True, 'crop': {'cx': .5, 'cy': .5, 'zoom': 1.0}, 'caption': '', 'kb': {'mode': 'none'}}, **kw)


TF = RL.tf_from_box('tr', 1080 - 40 - 324, 40, 324, 324)          # 右上、邊距 40、框寬 324（0.3）
EXP_C = (1080 - 40 - 162, 40 + 162)


def ovitem(clip_id='s1', off=2.0, dur=1.0, **kw):
    return dict({'id': 'o1', 'track': 'v2', 'kind': 'media', 'media': 'mo', 'source': 'ov.mov', 'anchor': {'clip': clip_id, 'off': off}, 'dur': dur, 'in_s': 0, 'speed': 1, 'tf': TF,
                 'crop': {'cx': .5, 'cy': .5, 'zoom': 1, 'aspect': 'src'}, 'fade': {'in': 0, 'out': 0}}, **kw)


@unittest.skipUnless(HAS, '需要 ffmpeg、numpy、Pillow')
class V2Render(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='v2r_'); cls.media = make_media(cls.tmp)

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, ignore_errors=True)

    def out(self, d, tag=''): return os.path.join(d, 'exports', '%s_reel%s.mp4' % (os.path.basename(d).split('_', 1)[-1], tag))

    def test_1_2_position_and_frames(self):
        d = os.path.join(self.tmp, 'p1')
        make_project(d, self.media, [clip(1, 'ma'), clip(2, 'mb')], {'items': [ovitem('s2', 0.5, 1.0)]})   # 成片 3.5 秒起 1 秒＝格 105～134
        j, log = render(d); self.assertIn('第 2 階段', log)
        f0, nf = 105, 30
        idx = [f0 - 1, f0, f0 + 1, f0 + 15, f0 + nf - 1, f0 + nf]; fr = frames(self.out(d), idx)
        self.assertIsNone(centroid(fr[0]), 'f0−1 不該有疊加'); self.assertIsNone(centroid(fr[-1]), 'f0+nf 不該有疊加')
        for f, i in zip(fr[1:-1], idx[1:-1]):
            c = centroid(f); self.assertIsNotNone(c, i)
            self.assertLessEqual(abs(c[0] - EXP_C[0]), 1.0, (i, c)); self.assertLessEqual(abs(c[1] - EXP_C[1]), 1.0, (i, c))
            self.assertEqual(ovk(f), i - f0, '格 %d 應是疊加第 %d 格' % (i, i - f0))
        self.assertEqual(j['frames'], 180)

    def test_3_4_transitions_dont_move_overlay(self):
        for ty in ('pushl', 'dissolve'):
            d = os.path.join(self.tmp, 'p3' + ty)
            make_project(d, self.media, [clip(1, 'ma'), clip(2, 'mb', trans_in={'type': ty, 'dur': 0.6})], {'items': [ovitem('s1', 2.0, 2.0)]})
            j, log = render(d)
            cut = 90 if ty == 'pushl' else int(round((3 - 0.6) * FPS))
            idx = list(range(cut - 9, cut + 10, 3)); fr = frames(self.out(d), idx)
            cs = [centroid(f) for f in fr]
            self.assertTrue(all(cs), (ty, cs))
            xs, ys = [c[0] for c in cs], [c[1] for c in cs]
            self.assertLessEqual(max(xs) - min(xs), 1.0, (ty, xs)); self.assertLessEqual(max(ys) - min(ys), 1.0, (ty, ys))
            reds = [int(np.median(f[int(c[1]) - 10:int(c[1]) + 10, int(c[0]) - 10:int(c[0]) + 10, 0])) for f, c in zip(fr, cs)]
            self.assertGreaterEqual(min(reds), 235, (ty, '疊加被轉場影響', reds))

    def test_5_no_overlay_identical(self):
        env = {'EDITDESK_REEL_ENC': 'cpu'}; st = [clip(1, 'ma', b=1.0), clip(2, 'mb', b=1.0)]
        d = os.path.join(self.tmp, 'p5'); make_project(d, self.media, st, None); _, l0 = render(d, env=env); h0 = md5(self.out(d))
        make_project(d, self.media, st, {'tracks': [{'id': 'v2', 'hidden': True}], 'items': [ovitem('s1', 0.2, 0.5)]}); _, l1 = render(d, env=env); h1 = md5(self.out(d))
        self.assertNotIn('第 2 階段', l0 + l1); self.assertEqual(h0, h1, '軌道隱藏＝跟沒有疊加逐位元相同')

    def test_6_square_keeps_corner(self):
        d = os.path.join(self.tmp, 'p6'); make_project(d, self.media, [clip(1, 'ma', b=2.0)], {'items': [ovitem('s1', 0.5, 1.0)]})
        render(d, '--aspect', '1:1'); f = frames(self.out(d, '_1x1'), [30], 1080, 1080)[0]; c = centroid(f)
        self.assertIsNotNone(c); self.assertLessEqual(abs(c[0] - EXP_C[0]), 1.0, c); self.assertLessEqual(abs(c[1] - EXP_C[1]), 1.0, c)

    def test_7_audio_default_mute(self):
        def rms(d, a, b):
            r = subprocess.run([FF, '-hide_banner', '-ss', str(a), '-t', str(b - a), '-i', self.out(d), '-af', 'astats=metadata=1:reset=0,ametadata=print:key=lavfi.astats.Overall.RMS_level', '-f', 'null', '-'], capture_output=True, text=True)
            v = [float(l.split('=')[1]) for l in (r.stdout + r.stderr).splitlines() if 'RMS_level=' in l and '-inf' not in l]
            return v[-1] if v else -200.0
        for mute in (True, False):
            d = os.path.join(self.tmp, 'p7%d' % mute); it = ovitem('s1', 0.5, 1.0)
            if not mute: it['mute'] = False
            else: it.pop('mute', None)                                     # 沒寫＝D4 預設靜音
            make_project(d, self.media, [clip(1, 'ma', b=2.5)], {'items': [it]}); render(d)
            lv = rms(d, 0.6, 1.4)
            if mute: self.assertLess(lv, -60, lv)
            else: self.assertGreater(lv, -30, lv)

    def test_8_cover(self):
        d = os.path.join(self.tmp, 'p8'); make_project(d, self.media, [clip(1, 'ma'), clip(2, 'mb')], {'items': [ovitem('s2', 0.5, 1.0)]})
        j, _ = render(d, '--cover', '--t', '3.8'); im = np.asarray(Image.open(j['file']).convert('RGB'))
        c = centroid(im); self.assertIsNotNone(c, '封面要有疊加'); self.assertLessEqual(abs(c[0] - EXP_C[0]), 2.0, c)


    def test_9_webm_alpha(self):
        """N2：VP9 alpha WebM（疊加代理同格式）當疊加 → 圓外透明（ffmpeg 內建 VP9 解碼器不解 alpha，要 libvpx-vp9）。"""
        if ' libvpx-vp9 ' not in subprocess.run([FF, '-hide_banner', '-decoders'], capture_output=True, text=True).stdout: self.skipTest('這支 ffmpeg 沒有 libvpx-vp9')
        wm = os.path.join(self.tmp, 'ov.webm')
        if not os.path.exists(wm): sh([FF, '-y', '-v', 'error', '-i', self.media[2], '-an', '-vf', 'format=yuva420p', '-c:v', 'libvpx-vp9', '-deadline', 'realtime', '-cpu-used', '8', '-crf', '20', '-b:v', '0', '-auto-alt-ref', '0', wm])
        d = os.path.join(self.tmp, 'p9'); make_project(d, (self.media[0], self.media[1], wm), [clip(1, 'ma'), clip(2, 'mb')], {'items': [ovitem('s2', 0.5, 1.0, source='ov.mov')]})
        j, _ = render(d); f = frames(self.out(d), [120])[0]; c = centroid(f); self.assertIsNotNone(c)
        x0, y0 = EXP_C[0] - 150, EXP_C[1] - 150                              # 框角（圓外）：要看得到底下的綠片，不是黑／紅
        self.assertLess(int(f[y0 + 5, x0 + 5, 0]), 90, f[y0 + 5, x0 + 5]); self.assertGreater(int(f[y0 + 5, x0 + 5, 1]), 90, f[y0 + 5, x0 + 5])

if __name__ == '__main__':
    unittest.main(verbosity=2)
