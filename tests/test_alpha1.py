# -*- coding: utf-8 -*-
"""alpha1 透明素材疊加第一期（內部計畫文件）：
  1. reel_data.alpha_info：每種格式判斷對（ProRes 4444 有／沒 alpha、VP8／VP9 alpha、HEVC alpha〔Mac〕、PNG 透明／不透明、GIF／APNG／動態 WebP＝動圖）
  2. reel_data.load_media：動圖 kind＝video、dur＝一輪；alpha／anim 欄位
  3. reel_render：透明素材放 V1＝透明處補黑（不露檔案裡藏的紅色）——照片、ProRes 4444、VP9 alpha
  4. reel_render：動圖疊加比一輪長＝循環，成片第 f0+j 格＝動圖第 (j×10/30) mod 10 格
  5. reel_xml（D6 丙）：WebM／動圖疊加轉 ProRes 側檔（有透明 4444、沒透明 422），XML 指向側檔
  6. make_proxies --reel：動圖疊加做疊加代理（Mac .ov.mov HEVC alpha／其他 .ov.webm），透明保留
夾具全部在測試裡現做（tempfile），不碰原始素材。
執行：~/venvs/editdesk/bin/python -I tests/test_alpha1.py（要 ffmpeg、Pillow、numpy）"""
import json, os, shutil, subprocess, sys, tempfile, unittest, re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
try:
    import common, numpy as np
    from PIL import Image, ImageDraw
    import reel_data
    FF = common.load_tools()['ffmpeg']; FP = common.load_tools().get('ffprobe', 'ffprobe'); HAS = bool(shutil.which(FF) or os.path.exists(FF))
except Exception:
    HAS = False


def sh(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode != 0: raise RuntimeError(' '.join(map(str, cmd[:10])) + '\n' + r.stderr[-800:])
    return r


def encoders():
    return subprocess.run([FF, '-hide_banner', '-encoders'], capture_output=True, text=True).stdout


# 圖樣：圓內不透明紅、圓外 alpha 0 但顏色是「藏的」紅（放 V1 沒補黑就會露出紅色）
SRC = "color=c=red:s=320x240:r=30:d=2,format=rgba,geq=r='255':g='0':b='0':a='if(lt(hypot(X-160,Y-120),60),255,0)'"


def make_assets(d):
    A = {}
    def q(name, *args):
        p = os.path.join(d, name); sh([FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', SRC] + list(args) + [p]); A[name] = p
    q('p4444.mov', '-c:v', 'prores_ks', '-profile:v', '4444', '-pix_fmt', 'yuva444p10le')
    q('vp9a.webm', '-c:v', 'libvpx-vp9', '-pix_fmt', 'yuva420p', '-b:v', '1M', '-auto-alt-ref', '0')
    q('vp8a.webm', '-c:v', 'libvpx', '-pix_fmt', 'yuva420p', '-b:v', '1M', '-auto-alt-ref', '0')
    q('still.png', '-frames:v', '1')
    q('anim.apng', '-plays', '0', '-f', 'apng')
    if 'hevc_videotoolbox' in encoders(): q('hevca.mov', '-c:v', 'hevc_videotoolbox', '-alpha_quality', '0.75', '-pix_fmt', 'bgra', '-tag:v', 'hvc1', '-b:v', '2M')
    p = os.path.join(d, 'opaque4444.mov'); sh([FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc=s=320x240:r=30:d=1', '-c:v', 'prores_ks', '-profile:v', '4444', '-pix_fmt', 'yuva444p10le', p]); A['opaque4444.mov'] = p
    p = os.path.join(d, 'opaque.png'); sh([FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc=s=320x240:d=1', '-frames:v', '1', '-pix_fmt', 'rgba', p]); A['opaque.png'] = p
    p = os.path.join(d, 'opaque.webm'); sh([FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc=s=320x240:r=30:d=2', '-c:v', 'libvpx-vp9', '-b:v', '1M', p]); A['opaque.webm'] = p
    p = os.path.join(d, 'plain.mp4'); sh([FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc=s=320x240:r=30:d=1', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', p]); A['plain.mp4'] = p
    # 動圖：10 格 10 fps，每格綠色＝格號×20（讀回就知道是第幾格），圓外透明
    fr = []
    for i in range(10):
        im = Image.new('RGBA', (200, 200), (0, 0, 0, 0)); ImageDraw.Draw(im).ellipse((20, 20, 180, 180), fill=(255, i * 20 + 10, 0, 255)); fr.append(im)
    fd = os.path.join(d, '_f'); os.makedirs(fd, exist_ok=True)
    for i, im in enumerate(fr): im.save(os.path.join(fd, 'f%02d.png' % i))
    p = os.path.join(d, 'move.gif'); sh([FF, '-v', 'error', '-y', '-framerate', '10', '-i', os.path.join(fd, 'f%02d.png'), '-vf', 'split[a][b];[a]palettegen=reserve_transparent=1[p];[b][p]paletteuse=alpha_threshold=128', '-loop', '0', p]); A['move.gif'] = p
    shutil.rmtree(fd)
    p = os.path.join(d, 'move.webp'); fr[0].save(p, save_all=True, append_images=fr[1:], duration=100, loop=0, lossless=True); A['move.webp'] = p
    if subprocess.run([FF, '-v', 'error', '-i', p, '-f', 'null', '-'], capture_output=True).returncode: del A['move.webp']   # ffmpeg 解不開動態 WebP（Windows gyan 2025-07 版：image data not found）＝這台沒這項能力，略過該格式
    return A


def wj(obj, *p):
    with open(os.path.join(*p), 'w', encoding='utf-8') as f: json.dump(obj, f)


def make_project(d, media_dir, story, layers=None):
    if os.path.exists(d): shutil.rmtree(d)
    os.makedirs(os.path.join(d, 'reel'))
    wj({'name': 'a1', 'media': {'dir': media_dir}, 'output': {'width': 1080, 'height': 1920, 'fps_num': 30, 'fps_den': 1}}, d, 'project.json')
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


@unittest.skipUnless(HAS, '需要 ffmpeg、numpy、Pillow')
class Alpha1(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='alpha1_'); cls.md = os.path.join(cls.tmp, 'media'); os.makedirs(cls.md); cls.A = make_assets(cls.md)
        sh([FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=0x2040a0:s=1920x1080:r=30:d=4', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', os.path.join(cls.md, 'bg.mp4')])

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_1_detect(self):
        want = {'p4444.mov': (True, False), 'vp9a.webm': (True, False), 'vp8a.webm': (True, False), 'still.png': (True, False), 'anim.apng': (True, True),
                'opaque4444.mov': (False, False), 'opaque.png': (False, False), 'opaque.webm': (False, False), 'plain.mp4': (False, False),
                'move.gif': (True, True), 'move.webp': (True, True), 'hevca.mov': (True, False)}
        for n, p in self.A.items():
            ai = reel_data.alpha_info(p, 'image' if n.endswith(('.png', '.gif', '.webp', '.apng')) else 'video', FP, FF)
            self.assertEqual((ai['alpha'], ai['anim']), want[n], n)
        g = reel_data.alpha_info(self.A['move.gif'], 'image', FP, FF); self.assertEqual(g['anim_n'], 10); self.assertAlmostEqual(g['anim_dur'], 1.0, places=2)

    def test_2_load_media(self):
        d = os.path.join(self.tmp, 'pm'); make_project(d, self.md, [clip(1, 'bg.mp4')])
        media = {m['rel']: m for m in reel_data.load_media(d, common.load_spec(d), thumbs=True, strips=False)[0]}
        g = media['move.gif']; self.assertEqual((g['kind'], g['anim'], g['alpha']), ('video', True, True)); self.assertAlmostEqual(g['dur'], 1.0, places=2); self.assertAlmostEqual(g['fps'], 10.0, places=1)
        if 'move.webp' in self.A: self.assertEqual(media['move.webp']['kind'], 'video'); self.assertTrue(media['move.webp']['thumb'], '動態 WebP 縮圖（不能 -ss）')
        self.assertEqual((media['still.png']['kind'], media['still.png']['alpha']), ('image', True)); self.assertFalse(media['opaque.png']['alpha'])
        im = np.asarray(Image.open(media['still.png']['thumb']).convert('RGB')).astype(int); self.assertLess(abs(im[2, 2, 0] - im[2, 2, 1]), 30, '縮圖透明處墊棋盤格（灰），不是藏的紅')

    def test_3_v1_black(self):
        for rel in ('still.png', 'p4444.mov', 'vp9a.webm') + (('hevca.mov',) if 'hevca.mov' in self.A else ()):
            d = os.path.join(self.tmp, 'pv1_' + rel.replace('.', '_')); make_project(d, self.md, [clip(1, rel, 0, 1.0, kb={'mode': 'none'})])
            render(d); f = frames(out(d), [10])[0]
            self.assertLess(int(f[40, 40].max()), 24, '%s：透明處要補黑，實得 %s' % (rel, f[40, 40]))
            self.assertGreater(int(f[960, 540, 0]), 180, '%s：圓心還是紅' % rel)

    def test_4_anim_loop(self):
        tf = {'anchor': 'c', 'x': 0.5, 'y': 0.5, 'w': 0.5, 'rot': 0, 'opacity': 1}
        for rel in [r for r in ('move.gif', 'move.webp') if r in self.A]:
            d = os.path.join(self.tmp, 'pan_' + rel.replace('.', '_'))
            make_project(d, self.md, [clip(1, 'bg.mp4', 0, 4.0)], {'items': [{'id': 'o1', 'track': 'v2', 'kind': 'media', 'media': reel_data.media_id(rel), 'source': rel, 'anchor': {'clip': 's1', 'off': 0.5}, 'dur': 3.0, 'in_s': 0, 'speed': 1, 'tf': tf, 'crop': {'cx': .5, 'cy': .5, 'zoom': 1, 'aspect': 'src'}, 'fade': {'in': 0, 'out': 0}}]})
            render(d); f0 = 15; js = [0, 3, 9, 30, 33, 62, 89]; fr = frames(out(d), [f0 + j for j in js])
            for j, f in zip(js, fr):
                k = (j * 10 // 30) % 10; g = int(np.median(f[940:980, 520:560, 1])); self.assertLessEqual(abs(g - (k * 20 + 10)), 6, '%s 疊加第 %d 格應是動圖第 %d 格（綠 %d），實得 %d' % (rel, j, k, k * 20 + 10, g))
            g = frames(out(d), [f0 + 95])[0]; self.assertLess(int(g[960, 540, 0]), 120, '片段結束後沒有疊加')

    def test_5_handoff_prores(self):
        tf = {'anchor': 'c', 'x': 0.5, 'y': 0.5, 'w': 0.5, 'rot': 0, 'opacity': 1}
        its = [{'id': 'o%d' % i, 'track': 'v2', 'kind': 'media', 'media': reel_data.media_id(rel), 'source': rel, 'anchor': {'clip': 's1', 'off': 0.2 + i * 0.1}, 'dur': 0.8, 'in_s': 0.5 if rel.endswith('webm') else 0, 'speed': 1, 'tf': tf, 'crop': {'cx': .5, 'cy': .5, 'zoom': 1, 'aspect': 'src'}, 'fade': {'in': 0, 'out': 0}}
               for i, rel in enumerate(('vp9a.webm', 'opaque.webm', 'move.gif', 'p4444.mov'))]
        d = os.path.join(self.tmp, 'px'); make_project(d, self.md, [clip(1, 'bg.mp4', 0, 3.0)], {'items': its})
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'reel_xml.py'), '--project', d, '--format', 'both'], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=600)
        self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-800:]); self.assertIn('ProRes', r.stdout)
        od = os.path.join(d, 'exports', 'px_reel_overlays'); fs = sorted(os.listdir(od)); self.assertEqual(len(fs), 3, fs)
        pf = {f.split('_')[0]: subprocess.run([FP, '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=pix_fmt', '-of', 'csv=p=0', os.path.join(od, f)], capture_output=True, text=True).stdout.strip() for f in fs}
        self.assertTrue(pf['vp9a'].startswith('yuva444p'), pf); self.assertTrue(pf['opaque'].startswith('yuv422p'), pf); self.assertTrue(pf['move'].startswith('yuva444p'), pf)
        raw = subprocess.run([FF, '-v', 'error', '-i', os.path.join(od, [f for f in fs if f.startswith('vp9a')][0]), '-frames:v', '1', '-vf', 'format=rgba', '-f', 'rawvideo', '-'], capture_output=True).stdout
        self.assertLess(raw[(5 * 320 + 5) * 4 + 3], 10, '側檔透明保留')
        xml = open(os.path.join(d, 'exports', 'px_reel_premiere.xml'), encoding='utf-8').read()
        self.assertIn('px_reel_overlays', xml); self.assertNotIn('vp9a.webm', xml); self.assertNotIn('move.gif', xml); self.assertIn('p4444.mov', xml)
        fx = open(os.path.join(d, 'exports', 'px_reel.fcpxml'), encoding='utf-8').read(); self.assertNotIn('.webm', fx)
        m = re.search(r'<clipitem id="ov-1">.*?<in>(\d+)</in>', xml); self.assertEqual(int(m.group(1)), 15, 'WebM 側檔從入點前 1 秒開始＝入點在第 30 格？（0.5 秒入點 → 側檔起點 0 → 入點 15 格）')

    def test_6_anim_proxy(self):
        d = os.path.join(self.tmp, 'ppx'); rel = 'move.gif'; mid = reel_data.media_id(rel)
        make_project(d, self.md, [clip(1, 'bg.mp4', 0, 3.0)], {'items': [{'id': 'o1', 'media': mid, 'source': rel, 'dur': 1}]})
        r = subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'core', 'make_proxies.py'), '--project', d, '--reel', '--auto', '--ids', mid], capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr); self.assertIn('代理 %s.ov 完成' % mid, r.stdout)
        px = [f for f in os.listdir(common.rpath(d, 'proxy')) if f.startswith(mid + '.ov.')]; self.assertEqual(len(px), 1, px)
        p = common.rpath(d, 'proxy', px[0]); dec = ['-c:v', 'libvpx-vp9'] if p.endswith('.webm') else []
        raw = subprocess.run([FF, '-v', 'error'] + dec + ['-i', p, '-frames:v', '1', '-vf', 'format=rgba', '-f', 'rawvideo', '-'], capture_output=True).stdout
        self.assertLess(raw[(2 * 200 + 2) * 4 + 3], 15, '角落透明'); self.assertGreater(raw[(100 * 200 + 100) * 4 + 3], 240, '圓心不透明')
        n = int(subprocess.run([FP, '-v', 'error', '-count_frames', '-select_streams', 'v:0', '-show_entries', 'stream=nb_read_frames', '-of', 'csv=p=0', p], capture_output=True, text=True).stdout.strip() or 0)   # 數格不必指定解碼器（Windows gyan ffprobe 沒有 -c:v 選項）
        self.assertEqual(n, 10, '動圖代理＝每格都在（會動）')
        media = {m['id']: m for m in reel_data.load_media(d, common.load_spec(d), thumbs=False, strips=False)[0]}; reel_data.merge_pipeline(d, list(media.values()))
        self.assertEqual(media[mid]['ovproxy'], p)
        # 透明 WebM 放 V1：一般代理（mpv 用）一律做、透明處疊黑底（mpv 內建 VP9 解碼器不解 alpha）
        wid = reel_data.media_id('vp9a.webm')
        r = subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'core', 'make_proxies.py'), '--project', d, '--reel', '--auto', '--ids', wid], capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr); v = common.rpath(d, 'proxy', wid + '.mp4'); self.assertTrue(os.path.exists(v), r.stdout)
        raw = subprocess.run([FF, '-v', 'error', '-i', v, '-frames:v', '1', '-vf', 'format=rgb24', '-f', 'rawvideo', '-'], capture_output=True).stdout
        self.assertLess(max(raw[(5 * 320 + 5) * 3:(5 * 320 + 5) * 3 + 3]), 24, '角落黑（不是藏的紅）'); self.assertGreater(raw[(120 * 320 + 160) * 3], 180, '圓心紅')

    # ---------- alphafix（rev_alpha1 審查）----------
    @staticmethod
    def want_k(ins, j, sp=1.0, n=10, L=1.0):
        """監視器（overlay_gl.js srcTime＋loopT）與「第一輪 -ss」兩種算法都同意的格號；不同意（格邊界）＝None（不比）。"""
        sf = n / L; p0 = round(ins * sf) / sf
        a = int(((p0 + j * sp / 30 + 0.5 / sf - 1e-4) % L) * sf); b = int(((p0 + j * sp / 30 + 1e-6) % L) * sf)
        return a if a == b else None

    def test_7_anim_loop_in(self):
        """R1：動圖疊加入點 in_s>0、比一輪長＝第二輪起也對格（原本輸入端 -ss＋-stream_loop 繞回錯格）。"""
        tf = {'anchor': 'c', 'x': 0.5, 'y': 0.5, 'w': 0.5, 'rot': 0, 'opacity': 1}
        for rel in [r for r in ('move.gif', 'move.webp') if r in self.A]:   # winred：這台 ffmpeg 解不開動態 WebP＝略過那支（同 test_4）
            for ins in (0.3, 1.5, 2.7):
                d = os.path.join(self.tmp, 'pin_%s_%d' % (rel.replace('.', '_'), int(ins * 10)))
                make_project(d, self.md, [clip(1, 'bg.mp4', 0, 4.0)], {'items': [{'id': 'o1', 'track': 'v2', 'kind': 'media', 'media': reel_data.media_id(rel), 'source': rel, 'anchor': {'clip': 's1', 'off': 0.5}, 'dur': 2.9, 'in_s': ins, 'speed': 1, 'tf': tf, 'crop': {'cx': .5, 'cy': .5, 'zoom': 1, 'aspect': 'src'}, 'fade': {'in': 0, 'out': 0}}]})
                render(d); js = [j for j in range(1, 86, 3) if self.want_k(ins, j) is not None]; self.assertGreater(len(js), 15)
                for j, f in zip(js, frames(out(d), [15 + j for j in js])):
                    k = self.want_k(ins, j); g = int(np.median(f[940:980, 520:560, 1]))
                    self.assertLessEqual(abs(g - (k * 20 + 10)), 6, '%s in_s=%s 疊加第 %d 格應是動圖第 %d 格，實得綠 %d' % (rel, ins, j, k, g))

    def test_8_v1_anim_loop(self):
        """Y2：動圖放 V1、片段比一輪長＝循環（原本 1 秒後凍在最後一格）；in_s>0 也對格。"""
        for ins in (0.0, 0.4):
            d = os.path.join(self.tmp, 'pv1loop_%d' % int(ins * 10)); make_project(d, self.md, [clip(1, 'move.gif', ins, ins + 3.0), clip(2, 'bg.mp4', 0, 1.0)])
            render(d); js = [j for j in range(2, 88, 4) if self.want_k(ins, j) is not None]
            for j, f in zip(js, frames(out(d), js)):
                k = self.want_k(ins, j); g = int(np.median(f[940:980, 520:560, 1]))
                self.assertLessEqual(abs(g - (k * 20 + 10)), 6, 'V1 move.gif in=%s 第 %d 格應是動圖第 %d 格，實得綠 %d' % (ins, j, k, g))
                self.assertLess(int(f[40, 40].max()), 24, '透明處補黑')

    def test_9_monitor_v1_loop(self):
        """Y2 監視器：V1 動圖片段比一輪長＝EDL 一輪一段接起來（入點 mod 一輪；總長不變）；一般影片一段（字串跟以前一樣）。"""
        js = r"""
const fs = require('fs'), src = fs.readFileSync(process.argv[1], 'utf8'), i = src.indexOf('  const edlVSeg = '), j = src.indexOf('\n  function edlSegsA', i);
const window = { ReelOverlay: require(process.argv[2]) }, edlEsc = f => '%' + Buffer.byteLength(f) + '%' + f;
const gridFps = m => m && m.kind === 'video' && !m.vfr ? (+m.r_fps || +m.fps || 0) : 0, gridPad = (s, m) => window.ReelOverlay.snapPad(gridFps(m));
const edlVSeg = new Function('window', 'edlEsc', 'gridFps', 'gridPad', src.slice(i, j) + '\nreturn edlVSeg;')(window, edlEsc, gridFps, gridPad);
const g = { kind: 'video', anim: true, dur: 1.0, fps: 10, r_fps: 10 }, v = { kind: 'video', fps: 30, r_fps: 30, dur: 9 };
console.log(JSON.stringify([edlVSeg({ m: g, s: {}, file: 'a.mp4', in_s: 0.4, len: 2.3 }), edlVSeg({ m: g, s: {}, file: 'a.mp4', in_s: 0.2, len: 0.5 }), edlVSeg({ m: v, s: {}, file: 'b.mp4', in_s: 1.0, len: 2.0 })]));
"""
        r = subprocess.run(['node', '-e', js, os.path.join(ROOT, 'desktop', 'reel', 'monitor.js'), os.path.join(ROOT, 'desktop', 'reel', 'overlay_gl.js')], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr); a, b, c = json.loads(r.stdout.strip().splitlines()[-1])
        ent = [(float(re.search(r'start=([\d.]+)', e).group(1)), float(re.search(r'length=([\d.]+)', e).group(1))) for e in a.split(';')]
        self.assertEqual([round(x, 4) for x, _ in ent], [0.375, 0.0, 0.0]); self.assertAlmostEqual(sum(n for _, n in ent), 2.3, places=3); self.assertAlmostEqual(ent[0][1], 0.6, places=4)
        self.assertEqual(b.count('start='), 1, '沒超過一輪＝一段'); self.assertEqual(c, '%5%b.mp4,start=0.9917,length=2.0000')

    def _px(self, d, mid, *extra):
        r = subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'core', 'make_proxies.py'), '--project', d, '--reel', '--auto', '--ids', mid] + list(extra), capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr); return r.stdout

    def _corner(self, v, x=5, y=5, w=320):
        raw = subprocess.run([FF, '-v', 'error', '-i', v, '-frames:v', '1', '-vf', 'format=rgb24', '-f', 'rawvideo', '-'], capture_output=True).stdout
        return list(raw[(y * w + x) * 3:(y * w + x) * 3 + 3])

    def test_10_proxy_redo_black(self):
        """R2：V1 透明代理「舊規格重做」也補黑；alpha1 前（規格沒有 :a）做的代理自動重做。"""
        wid = reel_data.media_id('vp9a.webm'); d = os.path.join(self.tmp, 'predo'); make_project(d, self.md, [clip(1, 'vp9a.webm', 0, 1.0)])
        self._px(d, wid); v = common.rpath(d, 'proxy', wid + '.mp4'); self.assertLess(max(self._corner(v)), 24)
        sp = common.rpath(d, 'proxy', 'proxyspec.json'); j = common.load_json(sp); self.assertTrue(j[wid].endswith(':a'), j)
        j[wid] = j[wid][:-2]; json.dump(j, open(sp, 'w'))                   # 模擬 alpha1 前做的代理（規格沒有 :a）
        Image.new('RGB', (320, 240), (255, 0, 0)).save(v + '.png'); sh([FF, '-v', 'error', '-y', '-i', v + '.png', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', v]); os.remove(v + '.png')
        o = self._px(d, wid); self.assertIn('重做代理 1 支', o); self.assertLess(max(self._corner(v)), 24, '重做後角落要黑：%s' % self._corner(v))
        self.assertGreater(self._corner(v, 160, 120)[0], 180, '圓心紅'); self.assertIn('需要 0 支', self._px(d, wid), '規格對了就不再重做')

    def test_11_proxy_alpha_not_hw(self):
        """Y1：硬解 OK 的透明 ProRes 4444，系統設定「短片也做代理」（--all）→ 代理一樣補黑（alpha 判斷不跟硬解綁）。"""
        mid = reel_data.media_id('p4444.mov'); d = os.path.join(self.tmp, 'pall'); make_project(d, self.md, [clip(1, 'p4444.mov', 0, 1.0)])
        self._px(d, mid); self._px(d, mid, '--all'); v = common.rpath(d, 'proxy', mid + '.mp4'); self.assertTrue(os.path.exists(v))
        self.assertLess(max(self._corner(v)), 24, '角落黑：%s' % self._corner(v)); self.assertGreater(self._corner(v, 160, 120)[0], 180)

    def test_12_handoff_v1(self):
        """Y3：V1 的動態 WebP／GIF／透明 WebM 也轉 ProRes 側檔（XML 不指向原檔、動圖當影片、比一輪長的側檔夠長）。"""
        if 'move.webp' not in self.A: self.skipTest('這台 ffmpeg 解不開動態 WebP（環境限制，見 make_assets）')
        d = os.path.join(self.tmp, 'pxv1'); make_project(d, self.md, [clip(1, 'move.webp', 0, 1.0), clip(2, 'vp9a.webm', 0.5, 1.5), clip(3, 'move.gif', 0.2, 2.7), clip(4, 'bg.mp4', 0, 1.0)])
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'reel_xml.py'), '--project', d, '--format', 'both'], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=600)
        self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-800:])
        od = os.path.join(d, 'exports', 'pxv1_reel_overlays'); fs = sorted(os.listdir(od)); self.assertEqual(len(fs), 3, fs)
        xml = open(os.path.join(d, 'exports', 'pxv1_reel_premiere.xml'), encoding='utf-8').read(); fx = open(os.path.join(d, 'exports', 'pxv1_reel.fcpxml'), encoding='utf-8').read()
        for x in ('move.webp', 'move.gif', 'vp9a.webm'): self.assertNotIn(x, xml); self.assertNotIn(x, fx)
        self.assertIn('pxv1_reel_overlays', xml); self.assertIn('bg.mp4', xml)
        g = [f for f in fs if f.startswith('move_')]; self.assertEqual(len(g), 2, fs)
        for f in g:
            du = float(subprocess.run([FP, '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', os.path.join(od, f)], capture_output=True, text=True).stdout.strip())
            self.assertGreater(du, 1.5, '%s：動圖側檔要循環到用到的長度（%.2f 秒）' % (f, du))
        self.assertNotIn('超出素材', r.stdout, '動圖 V1 片段不會被當成超出素材')

    def test_13_ovproxy_platform(self):
        """Y4：Windows（非 darwin）只認 .ov.webm，不挑 Mac 做的 .ov.mov。"""
        d = os.path.join(self.tmp, 'pplat'); make_project(d, self.md, [clip(1, 'bg.mp4', 0, 1.0)]); mid = reel_data.media_id('move.gif')
        os.makedirs(common.rpath(d, 'proxy'), exist_ok=True); q = common.rpath(d, 'proxy', mid + '.ov.mov'); open(q, 'wb').write(b'x' * 10)
        m = [x for x in reel_data.load_media(d, common.load_spec(d), thumbs=False, strips=False)[0] if x['id'] == mid]; plat = sys.platform
        try:
            sys.platform = 'win32'; reel_data.merge_pipeline(d, m); self.assertIsNone(m[0]['ovproxy'])
            sys.platform = 'darwin'; reel_data.merge_pipeline(d, m); self.assertEqual(m[0]['ovproxy'], q)
        finally: sys.platform = plat
        src = open(os.path.join(ROOT, 'core', 'make_proxies.py'), encoding='utf-8').read()
        self.assertNotIn("for e in ('.ov.mov', '.ov.webm'))", src, 'ov_todo 存在檢查只看 ov_ext()')

    def test_14_no_libvpx(self):
        """Y5：這支 ffmpeg 沒有 libvpx＝退內建解碼器（不會 Unknown decoder）；有＝指定 libvpx。has_dec 一份在 reel_data。"""
        k = (FF, 'libvpx-vp9'); old = reel_data._DECS.get(k)
        try:
            reel_data._DECS[k] = False; self.assertEqual(reel_data.vpx_dec('vp9', True, FF), []); self.assertEqual(reel_data._vpx_dec({'codec': 'vp9', 'alpha': True, 'abs': ''}), [])
            reel_data._DECS[k] = True; self.assertEqual(reel_data.vpx_dec('vp9', True, FF), ['-c:v', 'libvpx-vp9']); self.assertEqual(reel_data.vpx_dec('vp9', False, FF), []); self.assertEqual(reel_data.vpx_dec('h264', True, FF), [])
        finally:
            if old is None: reel_data._DECS.pop(k, None)
            else: reel_data._DECS[k] = old
        for f in ('make_proxies.py', 'reel_xml.py', 'reel_render.py'):
            src = open(os.path.join(ROOT, 'core', f), encoding='utf-8').read(); self.assertNotIn('reel_data.VPX_DEC[', src, f); self.assertNotIn("subprocess.run([FF, '-hide_banner', '-decoders']", src, f)

    def test_15_old_cache_thumb(self):
        """G1：alpha1 前的快取＋舊縮圖（沒墊棋盤格），先跑 thumbs=False 的呼叫者 → 之後 thumbs=True 一樣重做縮圖（不從磁碟補回舊鍵）。"""
        d = os.path.join(self.tmp, 'pcache'); make_project(d, self.md, [clip(1, 'bg.mp4')]); spec = common.load_spec(d)
        tp = {m['rel']: m for m in reel_data.load_media(d, spec, thumbs=True, strips=False)[0]}['still.png']['thumb']
        cp = common.rpath(d, 'cache.json'); c = common.load_json(cp)
        for v in c.values():
            if isinstance(v, dict): [v.pop(x, None) for x in ('alpha', 'anim', 'anim_dur', 'anim_n')]
        json.dump(c, open(cp, 'w')); Image.new('RGB', (320, 240), (255, 0, 0)).save(tp)
        reel_data.load_media(d, spec, thumbs=False, strips=False)
        self.assertFalse(common.load_json(cp)['still.png'].get('thumb_key'), '舊縮圖的鍵不補回')
        t = {m['rel']: m for m in reel_data.load_media(d, spec, thumbs=True, strips=False)[0]}['still.png']['thumb']
        px = Image.open(t).convert('RGB').getpixel((2, 2)); self.assertLess(abs(px[0] - px[1]), 30, '縮圖重做＝棋盤格：%s' % (px,))

    def test_16_anim_mov_cleanup(self):
        """G2：動圖中繼檔 anim_*.mov 素材改過（mtime）＝舊的清掉，不會越積越多。"""
        d = os.path.join(self.tmp, 'pclean'); g = os.path.join(self.md, 'clean.gif'); shutil.copyfile(self.A['move.gif'], g)
        try:
            make_project(d, self.md, [clip(1, 'clean.gif', 0, 1.0)]); render(d, '--preview')   # 正式輸出做完整個中繼資料夾會刪；--preview 的中繼資料夾留著（沿用段）
            sd = common.rpath(d, '_render_preview'); self.assertEqual(len([f for f in os.listdir(sd) if f.startswith('anim_')]), 1)
            st = os.stat(g); os.utime(g, (st.st_atime, st.st_mtime + 5)); render(d, '--preview')
            n = [f for f in os.listdir(sd) if f.startswith('anim_')]; self.assertEqual(len(n), 1, n)
        finally: os.remove(g)

    def test_17_alpha_later_frames(self):
        """G5：第 1 格不透明、後面才透明（轉場 wipe-out）也判成透明；整支不透明照舊判不透明。"""
        p = os.path.join(self.tmp, 'wipe4444.mov')
        sh([FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', "color=c=red:s=320x240:r=30:d=2,format=rgba,geq=r='255':g='0':b='0':a='if(lt(T,0.6),255,if(lt(X,160),255,0))'", '-c:v', 'prores_ks', '-profile:v', '4444', '-pix_fmt', 'yuva444p10le', p])
        self.assertTrue(reel_data.alpha_info(p, 'video', FP, FF)['alpha']); self.assertFalse(reel_data.alpha_info(self.A['opaque4444.mov'], 'video', FP, FF)['alpha'])

    def test_18_handoff_big_anim(self):
        """G3：大動圖（格數×寬×高×4 ≥ 1.5 GB，loop 濾鏡放不進記憶體）的交棒側檔也循環到用到的長度（先轉一輪，再 -stream_loop）。"""
        g = os.path.join(self.md, 'big.gif')
        sh([FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', "color=c=black@0:s=2000x2000:r=10:d=10,format=rgba[bg];color=c=red:s=200x200:r=10:d=10,format=rgba[bx];[bg][bx]overlay=x='t*150':y=100:format=rgb", '-vf', 'split[a][b];[a]palettegen=reserve_transparent=1[p];[b][p]paletteuse=alpha_threshold=128', '-loop', '0', g])
        try:
            tf = {'anchor': 'c', 'x': 0.5, 'y': 0.5, 'w': 0.5, 'rot': 0, 'opacity': 1}
            d = os.path.join(self.tmp, 'pbig'); make_project(d, self.md, [clip(1, 'bg.mp4', 0, 4.0), clip(2, 'bg.mp4', 0, 4.0), clip(3, 'bg.mp4', 0, 4.0), clip(4, 'bg.mp4', 0, 4.0)],
                                                  {'items': [{'id': 'o1', 'track': 'v2', 'kind': 'media', 'media': reel_data.media_id('big.gif'), 'source': 'big.gif', 'anchor': {'clip': 's1', 'off': 0.5}, 'dur': 12.0, 'in_s': 0, 'speed': 1, 'tf': tf, 'crop': {'cx': .5, 'cy': .5, 'zoom': 1, 'aspect': 'src'}, 'fade': {'in': 0, 'out': 0}}]})
            r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'reel_xml.py'), '--project', d, '--format', 'premiere'], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=900)
            self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-800:])
            od = os.path.join(d, 'exports', 'pbig_reel_overlays'); fs = os.listdir(od); self.assertEqual(len(fs), 1, fs)
            du = float(subprocess.run([FP, '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', os.path.join(od, fs[0])], capture_output=True, text=True).stdout.strip())
            self.assertGreater(du, 12.5, '側檔要循環到 13 秒（實得 %.2f）' % du)
        finally: os.remove(g)


if __name__ == '__main__':
    unittest.main(verbosity=2)
