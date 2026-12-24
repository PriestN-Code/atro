# -*- coding: utf-8 -*-
"""A5 V2 疊加影像軌（N1 V0）：core/reel_layers.py 的資料清理、anchor→絕對時間、D5 錨點＋邊距幾何；
跟前端 desktop/reel/overlay_gl.js（node require）對拍：隨機 200 組故事（含溶接）abs_times 一致、box／tfFromBox 一致；
reel_edit save 帶 layers 的來回（暫存專案），刪 anchor 片段後改接到同一時間的片段。
執行：~/venvs/editdesk/bin/python -I tests/test_reel_layers.py"""
import json, os, random, shutil, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import reel_layers as RL  # noqa: E402

NODE = shutil.which('node')
JS = os.path.join(ROOT, 'desktop', 'reel', 'overlay_gl.js')


def rnd_story(rng, n):
    st = []
    for i in range(n):
        a = round(rng.uniform(0, 50), 3); d = round(rng.uniform(0.2, 6), 3); sp = rng.choice([1, 1, 0.5, 2, 1.5])
        c = {'id': 's%d' % (i + 1), 'in_s': a, 'out_s': round(a + d, 3), 'speed': sp}
        r = rng.random()
        if r < 0.35: c['trans_in'] = {'type': 'dissolve', 'dur': rng.choice([0.3, 0.5, 1.0, 2.5, 0])}
        elif r < 0.5: c['trans_in'] = {'type': 'pushl', 'dur': 0.4}
        st.append(c)
    return st


def node(js):
    r = subprocess.run([NODE, '-'], input=js, capture_output=True, text=True, encoding='utf-8')   # 經 stdin 傳：Windows 命令列上限 32K，-e 會 WinError 206
    if r.returncode: raise RuntimeError(r.stderr)
    return json.loads(r.stdout)


class T(unittest.TestCase):
    def test_clean_defaults(self):
        w = []
        d = RL.clean_layers({'items': [{'media': 'm1', 'dur': 2}, {'id': 'o1', 'media': 'm2', 'track': 'v3'}, {'kind': 'adjust', 'id': 'j'}, 'x', {'id': 'o1', 'source': 'a.png', 'tf': {'anchor': 'zz', 'w': 9}}]}, w)
        ids = [x['id'] for x in d['items']]
        self.assertEqual(len(ids), 3); self.assertEqual(len(set(ids)), 3)
        self.assertTrue(all(x['mute'] for x in d['items']), 'D4：沒寫 mute＝靜音')
        self.assertEqual([t['id'] for t in d['tracks']], ['v2', 'v3'])
        self.assertEqual(d['items'][2]['tf']['anchor'], 'c'); self.assertEqual(d['items'][2]['tf']['w'], 4)
        self.assertTrue(any('adjust' in x for x in w), w)
        self.assertFalse(RL.clean_item({'media': 'm', 'mute': False})['mute'], '明確打開聲音要保留')

    def test_abs_times_follow_and_reanchor(self):
        st = [{'id': 's1', 'in_s': 0, 'out_s': 4}, {'id': 's2', 'in_s': 0, 'out_s': 4}, {'id': 's3', 'in_s': 0, 'out_s': 4}]
        doc = RL.clean_layers({'items': [{'id': 'o1', 'media': 'm', 'anchor': {'clip': 's2', 'off': 1}, 'start_s': 5, 'dur': 2}]})
        self.assertEqual(RL.abs_times(st, doc)['items'][0]['start_s'], 5)
        st2 = [dict(st[0], out_s=3)] + st[1:]                                # 修短前段 → 疊加跟著往前 1 秒（D2）
        self.assertEqual(RL.abs_times(st2, doc)['items'][0]['start_s'], 4)
        w = []; d3 = RL.abs_times([st[0], st[2]], doc, w)                   # 刪掉 anchor 的片段 → 用舊 start_s（5）改接到 s3（起點 4，off 1）
        self.assertEqual(d3['items'][0]['anchor'], {'clip': 's3', 'off': 1.0}); self.assertEqual(len(w), 1)
        st4 = [st[0], dict(st[1], trans_in={'type': 'dissolve', 'dur': 1})] + st[2:]   # 溶接：後段起點提前 1 秒
        self.assertEqual(RL.abs_times(st4, doc)['items'][0]['start_s'], 4)
        self.assertEqual(RL.anchor_at(RL.layout(st4), 3.5)[0], 's2', '溶接重疊區＝後段')

    def test_box_anchor_margin(self):
        # 右上角、邊距 40（1080 基準），框寬 0.3 → 9:16、1:1、4:5、預覽 540 都貼右上、邊距等比例
        tf = RL.tf_from_box('tr', 1080 - 40 - 324, 40, 324, 324)
        for W, H in ((1080, 1920), (1080, 1080), (1080, 1350), (540, 960)):
            x, y, bw, bh = RL.box(tf, W, H, 1.0); s = W / 1080.0
            self.assertAlmostEqual(W - (x + bw), 40 * s, delta=0.11); self.assertAlmostEqual(y, 40 * s, delta=0.11); self.assertAlmostEqual(bw, 324 * s, delta=0.11)   # tf 存 4 位小數＝最多 0.108px
        tfb = RL.tf_from_box('bl', 60, 1920 - 60 - 200, 400, 200)            # 左下：換 1:1 仍貼左下
        x, y, bw, bh = RL.box(tfb, 1080, 1080, 2.0); self.assertAlmostEqual(x, 60, delta=0.11); self.assertAlmostEqual(1080 - (y + bh), 60, delta=0.11)
        x, y, bw, bh = RL.box({'anchor': 'c', 'x': 0.5, 'y': 0.5, 'w': 0.5}, 1080, 1080, 1.0)   # 置中：換比例還是置中
        self.assertAlmostEqual(x + bw / 2, 540, 6); self.assertAlmostEqual(y + bh / 2, 540, 6)
        for a in RL.ANCHORS:                                                  # tf_from_box 是 box 的反函數
            tf2 = RL.tf_from_box(a, 123, 456, 300, 170, 1080, 1350); x, y, bw, bh = RL.box(tf2, 1080, 1350, 300 / 170.0)
            self.assertLess(max(abs(x - 123), abs(y - 456), abs(bw - 300)), 0.3, a)

    def test_src_crop(self):
        self.assertEqual(RL.src_crop({'aspect': 'src'}, 1920, 1080), (0, 0, 1920, 1080))
        x, y, w, h = RL.src_crop({'aspect': '1:1', 'cx': 1, 'zoom': 2}, 1920, 1080)
        self.assertEqual((w, h), (540, 540)); self.assertEqual(x, 1920 - 540)

    @unittest.skipUnless(NODE, '沒有 node')
    def test_js_parity(self):
        rng = random.Random(7); cases = []
        for k in range(200):
            st = rnd_story(rng, rng.randint(1, 9)); items = []
            for j in range(rng.randint(1, 4)):
                c = rng.choice(st + [{'id': 'gone'}]); items.append({'id': 'o%d' % j, 'media': 'm', 'dur': 1, 'anchor': {'clip': c['id'], 'off': round(rng.uniform(-1, 5), 3)}, 'start_s': round(rng.uniform(0, 40), 3)})
            cases.append({'story': st, 'doc': RL.clean_layers({'items': items})})
        py = [[(x['start_s'], x['anchor']) for x in RL.abs_times(c['story'], c['doc'])['items']] for c in cases]
        js = node("const O=require(%r);const C=%s;console.log(JSON.stringify(C.map(c=>O.absTimes(c.story,c.doc).doc.items.map(x=>[x.start_s,x.anchor]))))" % (JS, json.dumps(cases)))
        for i, (p, q) in enumerate(zip(py, js)):
            for (ps, pa), (qs, qa) in zip(p, q):
                self.assertAlmostEqual(ps, qs, 3, 'case %d' % i); self.assertEqual(pa['clip'], qa['clip'], 'case %d' % i); self.assertAlmostEqual(pa['off'], qa['off'], 3)
        geo = [({'anchor': a, 'x': round(rng.uniform(0, 1), 4), 'y': round(rng.uniform(0, 1), 4), 'w': round(rng.uniform(.1, 1.2), 4)}, W, H, rng.uniform(.3, 3)) for a in RL.ANCHORS for W, H in ((1080, 1920), (1080, 1080), (540, 960))]
        js = node("const O=require(%r);console.log(JSON.stringify(%s.map(g=>{const b=O.box(g[0],g[1],g[2],g[3]);return [b.x,b.y,b.w,b.h]})))" % (JS, json.dumps(geo)))
        for g, q in zip(geo, js):
            for a, b in zip(RL.box(*g), q): self.assertAlmostEqual(a, b, 6)

    @unittest.skipUnless(NODE, '沒有 node')
    def test_frame_parity(self):
        """N2：監視器合成器的每格參數（overlay_gl.js frameGeom／frameAlpha／totalFrames／ovFrames）＝輸出 ov_chain 用的 ov_geom／ov_alpha／total_frames（整數全等）。"""
        rng = random.Random(11); cases = []
        for k in range(400):
            sw, sh = rng.choice([(1920, 1080), (1080, 1920), (3840, 2160), (1000, 1000), (1333, 777), (640, 480)])
            o = RL.clean_item({'id': 'o', 'media': 'm', 'dur': round(rng.uniform(0.1, 8), 3), 'start_s': round(rng.uniform(0, 30), 4),
                               'tf': {'anchor': rng.choice(RL.ANCHORS), 'x': rng.uniform(-0.2, 1.2), 'y': rng.uniform(-0.2, 1.2), 'w': rng.uniform(0.05, 1.5),
                                      'rot': rng.choice([0, 0, 0.004, rng.uniform(-200, 200), 90, 45]), 'opacity': rng.choice([1, 1, 0.9995, rng.uniform(0, 1)])},
                               'crop': {'cx': rng.uniform(0, 1), 'cy': rng.uniform(0, 1), 'zoom': rng.choice([1, rng.uniform(1, 4)]), 'aspect': rng.choice(['src', '1:1', '9:16', '16:9', '4:5'])},
                               'fade': {'in': rng.choice([0, 0.3, rng.uniform(0, 2)]), 'out': rng.choice([0, 0.5, rng.uniform(0, 2)])}})
            W, H = rng.choice([(1080, 1920), (1080, 1080), (1080, 1350), (540, 960)]); fps = rng.choice([30, 24000 / 1001., 25, 60])
            cases.append({'o': o, 'W': W, 'H': H, 'sw': sw, 'sh': sh, 'fps': fps, 'story': rnd_story(rng, rng.randint(1, 8))})
        py = []
        for c in cases:
            g = RL.ov_geom(c['o'], c['W'], c['H'], c['sw'], c['sh'], c['fps']); tot = RL.total_frames(c['story'], c['fps']); f0, nf = RL.ov_frames(c['o'], c['fps'], max(tot, 2000))
            py.append({'g': [list(g['crop']), g['bw'], g['bh'], g['rw'], g['rh'], g['x'], g['y'], g['rot'], g['op'], g['fi'], g['fo']], 'tot': tot, 'fr': [f0, nf], 'al': [round(RL.ov_alpha(g, k, nf), 6) for k in range(0, max(1, nf), max(1, nf // 13))]})
        js = node("""const O=require(%r);const C=%s;console.log(JSON.stringify(C.map(c=>{const g=O.frameGeom(c.o,c.W,c.H,c.sw,c.sh,c.fps),tot=O.totalFrames(c.story,c.fps),fr=O.ovFrames(c.o,c.fps,Math.max(tot,2000)),al=[];
          for(let k=0;k<Math.max(1,fr.nf);k+=Math.max(1,Math.floor(fr.nf/13)))al.push(Math.round(O.frameAlpha(g,k,fr.nf)*1e6)/1e6);
          return {g:[g.crop,g.bw,g.bh,g.rw,g.rh,g.x,g.y,g.rot,g.op,g.fi,g.fo],tot,fr:[fr.f0,fr.nf],al};})))""" % (JS, json.dumps(cases)))
        bad = [(i, p, q) for i, (p, q) in enumerate(zip(py, js)) if json.dumps(p['g']) != json.dumps(q['g']) and not all(abs(a - b) < 1e-9 if isinstance(a, float) else a == b for a, b in zip(p['g'][1:], q['g'][1:])) or p['g'][0] != q['g'][0] or p['tot'] != q['tot'] or p['fr'] != q['fr'] or any(abs(a - b) > 1e-6 for a, b in zip(p['al'], q['al']))]
        self.assertEqual(bad[:3], [], '%d 例不一致' % len(bad))

    @unittest.skipUnless(shutil.which('ffmpeg') or os.path.exists('/opt/homebrew/bin/ffmpeg'), '沒有 ffmpeg')
    def test_ov_proxy_alpha(self):
        """N2（V4）：疊加軌用到的 ProRes 4444（帶 alpha）→ make_proxies --reel 做 <id>.ov.webm（VP9、alpha 保留）；H.264 不做；reel_data 帶 ovproxy。"""
        import common, reel_data
        d = tempfile.mkdtemp(prefix='ovpx_'); md = os.path.join(d, 'media'); os.makedirs(md)
        try:
            FF = common.load_tools()['ffmpeg']
            subprocess.run([FF, '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=320x240:r=30:d=1', '-f', 'lavfi', '-i', 'color=c=white:s=320x240:r=30:d=1',
                            '-filter_complex', "[1:v]format=gray,geq=lum='if(lt(hypot(X-160,Y-120),80),255,0)'[m];[0:v][m]alphamerge,format=yuva444p10le",
                            '-c:v', 'prores_ks', '-profile:v', '4444', os.path.join(md, 'a.mov')], check=True)
            subprocess.run([FF, '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=320x240:r=30:d=1', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', os.path.join(md, 'b.mp4')], check=True)
            json.dump({'name': 'x', 'mode': 'reel', 'media': {'dir': md}, 'output': {'width': 1080, 'height': 1920, 'fps_num': 30, 'fps_den': 1}}, open(os.path.join(d, 'project.json'), 'w'))
            ia, ib = reel_data.media_id('a.mov'), reel_data.media_id('b.mp4')
            lf = common.rpath(d, 'layers.json'); os.makedirs(os.path.dirname(lf), exist_ok=True)
            json.dump({'items': [{'id': 'o1', 'media': ia, 'dur': 1}, {'id': 'o2', 'media': ib, 'dur': 1}]}, open(lf, 'w'))
            r = subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'core', 'make_proxies.py'), '--project', d, '--reel', '--auto', '--ids', ia + ',' + ib], capture_output=True, text=True, timeout=300)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr); self.assertIn('代理 %s.ov 完成' % ia, r.stdout)
            ext = '.ov.mov' if sys.platform == 'darwin' and 'hevc_videotoolbox' in subprocess.run([FF, '-hide_banner', '-encoders'], capture_output=True, text=True).stdout else '.ov.webm'   # alpha1 D2：Mac＝HEVC alpha
            wa, wb = common.rpath(d, 'proxy', ia + ext), common.rpath(d, 'proxy', ib + ext)
            self.assertTrue(os.path.exists(wa)); self.assertFalse(os.path.exists(wb), 'H.264 網頁解得了，不做')
            raw = subprocess.run([FF, '-v', 'error'] + (['-c:v', 'libvpx-vp9'] if ext == '.ov.webm' else []) + ['-i', wa, '-frames:v', '1', '-vf', 'format=rgba', '-f', 'rawvideo', '-'], capture_output=True, check=True).stdout
            w = 320; A = lambda x, y: raw[(y * w + x) * 4 + 3]
            self.assertGreater(A(160, 120), 240, '圓心不透明'); self.assertLess(A(5, 5), 15, '角落透明（alpha 保留）')
            spec = common.load_spec(d); media = reel_data.load_media(d, spec, thumbs=False, strips=False)[0]; reel_data.merge_pipeline(d, media)
            m = {x['id']: x for x in media}; self.assertEqual(m[ia]['ovproxy'], wa); self.assertIsNone(m[ib]['ovproxy'])
        finally: shutil.rmtree(d, ignore_errors=True)

    def test_reel_edit_roundtrip(self):
        import reel_edit, common
        d = tempfile.mkdtemp(prefix='rl_')
        try:
            json.dump({'name': 'x', 'output': {'width': 1080, 'height': 1920, 'fps_num': 30, 'fps_den': 1}}, open(os.path.join(d, 'project.json'), 'w'))
            sf = common.rpath(d, 'story.json'); os.makedirs(os.path.dirname(sf), exist_ok=True)
            json.dump({'story': [{'id': 's1', 'in_s': 0, 'out_s': 2}, {'id': 's2', 'in_s': 0, 'out_s': 3}]}, open(sf, 'w'))
            r = reel_edit.run(d, {'op': 'save', 'layers': {'tracks': [{'id': 'v2', 'hidden': True}], 'items': [{'id': 'o1', 'media': 'm', 'dur': 1, 'anchor': {'clip': 's2', 'off': 0.5}}]}})
            self.assertTrue(r['ok'], r); f = common.rpath(d, 'layers.json')
            self.assertTrue(f.endswith(os.path.join('專案檔', 'layers.json')), f)
            got = RL.load_layers(d); self.assertEqual(got['items'][0]['anchor']['clip'], 's2'); self.assertTrue(got['tracks'][0]['hidden'])
            self.assertEqual(json.load(open(f))['items'][0]['start_s'], 2.5)
            self.assertEqual(RL.active(got), [], '隱藏的軌不進輸出')
        finally: shutil.rmtree(d, ignore_errors=True)


if __name__ == '__main__':
    unittest.main(verbosity=1)
