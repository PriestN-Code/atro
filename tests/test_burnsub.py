# -*- coding: utf-8 -*-
"""burnsub（2026-12-02）：訪談輸出 MP4 燒字幕不靠 libass——caption_style.burn_plan（Pillow 畫 PNG）＋ffmpeg overlay。
Homebrew ffmpeg 9.0.2／全包版內附的 ffmpeg 都沒有 ass／subtitles／drawtext 濾鏡，這裡用的就是那種 ffmpeg（有 libass 的也一樣走 PNG）。
python -I tests/test_burnsub.py（要 Pillow；有 mpv 才跑「跟監視器 libass 逐像素比對」那項）"""
import json, os, shutil, subprocess, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import caption_style as CS  # noqa: E402
import common  # noqa: E402
try:
    import numpy as np
    from PIL import Image
    HAS = True
except Exception:
    HAS = False
FF = common.load_tools().get('ffmpeg', 'ffmpeg'); FP = common.load_tools().get('ffprobe', 'ffprobe')
W, H, FPS = 640, 360, 24
BG = (90, 110, 130)


def sh(c, **kw): return subprocess.run(c, capture_output=True, check=True, **kw)


def frame(path, t, w=W, h=H):
    raw = sh([FF, '-v', 'error', '-ss', '%.3f' % t, '-i', path, '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-']).stdout
    return np.frombuffer(raw, np.uint8).reshape(h, w, 3).astype(int)


def ink(a, bg=BG, thr=60):
    m = np.abs(a - np.array(bg)).max(2) > thr; ys, xs = np.nonzero(m)
    return (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1, int(m.sum())) if len(xs) else None


@unittest.skipUnless(HAS, '要 Pillow＋numpy')
class Export(unittest.TestCase):
    """訪談專案（兩段、6 秒）＋三條字幕：export_mp4 出來的 MP4 字幕時間到的那幾格畫面有字、沒字幕的時間沒字；中英日、兩行、全形符號。"""
    CUES = [{'i': 1, 's': 0.5, 'e': 1.8, 'r0': 0.5, 'r1': 1.8, 'lines': ['今天我們來聊 AI 剪輯']},
            {'i': 2, 's': 2.5, 'e': 3.6, 'r0': 2.5, 'r1': 3.6, 'lines': ['これは日本語「全形」！？', 'Second line, OK']},
            {'i': 3, 's': 4.2, 'e': 5.5, 'r0': 4.2, 'r1': 5.5, 'lines': ['[作者] 講者名']}]

    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp(prefix='burnsub_'); M = os.path.join(cls.d, 'media'); cls.P = os.path.join(cls.d, 'p'); os.makedirs(M)
        sh([FF, '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=0x%02x%02x%02x:s=%dx%d:r=%d:d=6' % (BG + (W, H, FPS)), '-f', 'lavfi', '-i', 'sine=f=300:d=6',
            '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-qp', '0', '-c:a', 'aac', '-shortest', os.path.join(M, 'A.MP4')])
        os.makedirs(os.path.join(cls.P, 'speaker_switch')); os.makedirs(os.path.join(cls.P, 'captions'))
        spec = {'mode': 'PODCAST', 'output': {'width': W, 'height': H, 'fps_num': FPS, 'fps_den': 1}, 'media': {'dir': M}, 'podcast': {'cameras': [{'file': 'A.MP4'}], 'main_audio': {'file': os.path.join(M, 'A.MP4')}}}
        json.dump(spec, open(os.path.join(cls.P, 'project.json'), 'w', encoding='utf-8'), ensure_ascii=False)
        json.dump({'clips': [{'id': 1, 'source': 'A.MP4', 'in_s': 0.0, 'frames': 72}, {'id': 2, 'source': 'A.MP4', 'in_s': 3.0, 'frames': 72}]}, open(os.path.join(cls.P, 'speaker_switch', 'cutlist_final.json'), 'w', encoding='utf-8'))
        json.dump(cls.CUES, open(os.path.join(cls.P, 'captions', 'captions_cues.json'), 'w', encoding='utf-8'), ensure_ascii=False)
        CS.save_style(cls.P, {'preset': 'clean', 'pos': {'x': 0.5, 'y': 0.85}, 'show': True, 'scale': 1.0, 'base': None})
        r = CS.write_ass(cls.P); assert r['ok'], r
        cls.out = os.path.join(cls.d, 'out.mp4')
        cls.r = subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'core', 'export_mp4.py'), '--project', cls.P, '--out', cls.out], capture_output=True, text=True, encoding='utf-8', errors='replace',
                               timeout=600, env=dict(os.environ, EDITDESK_REEL_ENC='cpu'))

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.d, ignore_errors=True)

    def test_burned(self):
        self.assertEqual(self.r.returncode, 0, self.r.stdout[-1500:] + self.r.stderr[-1500:])
        self.assertIn('字幕燒進畫面：3 條', self.r.stdout)
        self.assertNotIn('libass', self.r.stdout)
        for t in (1.0, 2.96, 3.04, 4.8):                                               # 第 2 條（2.5～3.6）跨過兩段的接點（3.0 秒）
            b = ink(frame(self.out, t)); self.assertIsNotNone(b, '%.1f 秒應該有字' % t)
            self.assertGreater(b[4], 300, t); self.assertGreater(b[1], H * 0.55, '字在畫面下方')
        for t in (0.2, 2.1, 3.9, 5.8): self.assertIsNone(ink(frame(self.out, t)), '%.1f 秒沒有字幕' % t)

    def test_same_as_png(self):
        """成片那一格＝caption_style.burn_png 同一條字幕疊在底色上（容許 H.264 誤差）。"""
        self.assertEqual(self.r.returncode, 0)
        st = CS.load_style(self.P)
        for c, t in ((self.CUES[0], 1.0), (self.CUES[1], 3.0)):
            a, b, x, y, lines = CS.events([c], W, H, st)[0]
            ov = CS.burn_png(lines, st, W, H, x, y); im = Image.new('RGBA', (W, H), BG + (255,)); im.alpha_composite(ov)
            e = ink(np.asarray(im.convert('RGB')).astype(int)); g = ink(frame(self.out, t))
            for k in range(4): self.assertLessEqual(abs(e[k] - g[k]), 2, (t, e, g))

    def test_ffmpeg_has_no_libass_ok(self):
        """這台的 ffmpeg 沒有 ass 濾鏡也照樣燒（有的話也一樣走 PNG，不分路）；逐段疊（沒有串完再整支重編那一趟）。"""
        s = open(os.path.join(ROOT, 'core', 'export_mp4.py'), encoding='utf-8').read()
        self.assertNotIn("ass_filter(", s); self.assertNotIn("b' ass '", s); self.assertIn('caption_style.burn_plan(', s); self.assertNotIn('video_sub.', s)
        segs = os.listdir(os.path.join(self.P, 'exports', '_mp4_segs')) if os.path.isdir(os.path.join(self.P, 'exports', '_mp4_segs')) else []
        self.assertEqual(segs, [], '完整輸出完中繼資料夾清掉')

    def test_seg_reuse(self):
        """--limit 留中繼段：再跑一次全部沿用；改一條字幕＝只重做那一段。"""
        env = dict(os.environ, EDITDESK_REEL_ENC='cpu'); o = os.path.join(self.d, 'lim.mp4')
        run = lambda: subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'core', 'export_mp4.py'), '--project', self.P, '--limit', '2', '--out', o], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=600, env=env).stdout
        run(); self.assertIn('沿用 2 段', run())
        c = json.load(open(os.path.join(self.P, 'captions', 'captions_cues.json'), encoding='utf-8')); c[2]['lines'] = ['改過的第三條']
        json.dump(c, open(os.path.join(self.P, 'captions', 'captions_cues.json'), 'w', encoding='utf-8'), ensure_ascii=False)
        os.remove(os.path.join(self.P, 'captions', 'captions.srt'))
        try:
            out = run(); self.assertIn('沿用 1 段', out); self.assertIn('新畫 1 張', out)
        finally:
            json.dump(self.CUES, open(os.path.join(self.P, 'captions', 'captions_cues.json'), 'w', encoding='utf-8'), ensure_ascii=False); os.remove(os.path.join(self.P, 'captions', 'captions.srt'))
            shutil.rmtree(os.path.join(self.P, 'exports'), ignore_errors=True)


@unittest.skipUnless(HAS, '要 Pillow＋numpy')
class Plan(unittest.TestCase):
    def setUp(self): self.d = tempfile.mkdtemp(prefix='burnplan_')

    def tearDown(self): shutil.rmtree(self.d, ignore_errors=True)

    def test_reuse_and_blank(self):
        """同內容同一張 PNG、空檔一張透明、重跑沿用（不重畫）；ffconcat 時間總長＝最後一條結束＋1。"""
        st = {'preset': 'bold', 'pos': {'x': 0.5, 'y': 0.9}, 'show': True, 'scale': 1.0, 'base': None}
        cues = [{'s': i * 2.0, 'e': i * 2.0 + 1.5, 'lines': ['同一句' if i % 2 else '另一句 %d' % (i // 2)]} for i in range(10)]
        p = CS.burn_plan(CS.events(cues, 1920, 1080, st), 1920, 1080, st, self.d, offset=1.0)
        self.assertEqual(p['n'], 10); self.assertEqual(p['png'], 1 + 1 + 5); self.assertEqual(p['made'], 7)
        self.assertEqual(p['x'] % 2 + p['y'] % 2 + p['w'] % 2 + p['h'] % 2, 0)
        L = open(p['list'], encoding='utf-8').read().split('\n')
        self.assertAlmostEqual(sum(float(l.split()[1]) for l in L if l.startswith('duration')), 1.0 + 9 * 2.0 + 1.5 + 1.0, places=4)
        im = Image.open(os.path.join(self.d, [l for l in L if 'blank_' in l][0].split("'")[1].split('/')[-1])); self.assertIsNone(im.getbbox())
        self.assertEqual(CS.burn_plan(CS.events(cues, 1920, 1080, st), 1920, 1080, st, self.d, offset=1.0)['made'], 0)

    def test_whole_file(self):
        """整支一次疊（gen_captions --burn 的用法：burn_args 不給 vf／lst）：有字幕的時間有字、其他時間沒有，聲音照帶。"""
        v = os.path.join(self.d, 'v.mp4'); o = os.path.join(self.d, 'o.mp4')
        sh([FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=0x%02x%02x%02x:s=%dx%d:r=%d:d=4' % (BG + (W, H, FPS)), '-f', 'lavfi', '-i', 'sine=d=4', '-c:v', 'libx264', '-qp', '0', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', v])
        st = CS.load_style(self.d); st['pos'] = {'x': 0.5, 'y': 0.1}
        p = CS.burn_plan(CS.events([{'s': 1.0, 'e': 2.0, 'lines': ['上方字幕']}], W, H, st), W, H, st, os.path.join(self.d, 'b'))
        bi, fc, lab = CS.burn_args(p, fmt='yuv420p')
        sh([FF, '-nostdin', '-v', 'error', '-y', '-i', v] + bi + ['-filter_complex', fc, '-map', lab, '-map', '0:a?', '-c:v', 'libx264', '-crf', '17', '-c:a', 'copy', o])
        b = ink(frame(o, 1.5)); self.assertIsNotNone(b); self.assertLess(b[3], H * 0.3)
        self.assertIsNone(ink(frame(o, 0.5))); self.assertIsNone(ink(frame(o, 3.0)))
        self.assertIn('audio', sh([FP, '-v', 'error', '-show_entries', 'stream=codec_type', '-of', 'csv=p=0', o], text=True).stdout)

    def test_overlap(self):
        """兩條重疊的字幕：重疊那段同時畫兩條（同 libass）。"""
        st = {'preset': 'clean', 'pos': {'x': 0.5, 'y': 0.9}, 'show': True, 'scale': 1.0, 'base': None}
        evs = [(0.0, 2.0, 960, 900, ['上面']), (1.0, 3.0, 960, 1000, ['下面'])]
        p = CS.burn_plan(evs, 1920, 1080, st, self.d)
        self.assertEqual(p['png'], 4)                                                     # 上、上＋下、下、透明
        D = [float(l.split()[1]) for l in open(p['list'], encoding='utf-8').read().split('\n') if l.startswith('duration')]
        self.assertEqual([round(x, 3) for x in D], [1.0, 1.0, 1.0, 1.0])


@unittest.skipUnless(HAS and shutil.which('mpv') and sys.platform == 'darwin', '要 mpv（監視器同一個 libass）')
class Monitor(unittest.TestCase):
    """監視器（mpv／libass 畫 ass_text 那份 ASS）與燒字幕 PNG：字塊外框差 ≤3 px、字形重疊 IoU ≥0.9。"""
    CASES = [('clean', 1.0, None, ['今天我們來聊 AI 剪輯']), ('bold', 1.0, None, ['大粗白字 Bold']), ('box', 1.0, None, ['底框兩行第一行比較長', '第二行']),
             ('youtube_cc', 1.0, None, ['YouTube CC']), ('clean', 1.5, None, ['これは日本語「全形」！？']), ('clean', 1.0, 'anton', ['Anton 英文加中文'])]

    def test_vs_mpv(self):
        d = tempfile.mkdtemp(prefix='burnmpv_')
        try:
            bg = os.path.join(d, 'bg.mp4'); Wm, Hm = 1920, 1080
            sh([FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=0x%02x%02x%02x:s=%dx%d:r=24:d=1' % (BG + (Wm, Hm)), '-c:v', 'libx264rgb', '-qp', '0', bg])
            for i, (pre, sc, fid, lines) in enumerate(self.CASES):
                if fid and not CS.font_entry(fid): continue
                st = {'preset': pre, 'pos': {'x': 0.5, 'y': 0.88}, 'show': True, 'scale': sc, 'base': None}
                if fid: st['font'] = fid
                cues = [{'s': 0.0, 'e': 5.0, 'lines': lines}]; ap = os.path.join(d, '%d.ass' % i); open(ap, 'w', encoding='utf-8').write(CS.ass_text(cues, Wm, Hm, st)[0])
                od = os.path.join(d, 'o%d' % i); fd = CS.fonts_active([fid]) if fid else ''
                subprocess.run(['mpv', '--no-config', '--really-quiet', '--vo=image', '--vo-image-format=png', '--vo-image-outdir=' + od, '--frames=1', '--sub-file=' + ap, '--start=0.2'] + (['--sub-fonts-dir=' + fd] if fd else []) + [bg], capture_output=True, timeout=60)
                a = np.asarray(Image.open(os.path.join(od, '00000001.png')).convert('RGB')).astype(int)
                _, _, x, y, L = CS.events(cues, Wm, Hm, st)[0]; im = Image.new('RGBA', (Wm, Hm), BG + (255,)); im.alpha_composite(CS.burn_png(L, st, Wm, Hm, x, y))
                b = np.asarray(im.convert('RGB')).astype(int)
                m1 = np.abs(a - np.array(BG)).max(2) > 30; m2 = np.abs(b - np.array(BG)).max(2) > 30
                e, g = ink(a, thr=30), ink(b, thr=30)
                for k in range(4): self.assertLessEqual(abs(e[k] - g[k]), 3, (pre, sc, fid, e, g))
                self.assertGreaterEqual((m1 & m2).sum() / (m1 | m2).sum(), 0.9, (pre, sc, fid))
        finally: shutil.rmtree(d, ignore_errors=True)


if __name__ == '__main__': unittest.main()
