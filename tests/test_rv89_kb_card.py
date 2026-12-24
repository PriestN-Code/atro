# -*- coding: utf-8 -*-
"""rv89 第 10 點 (a)：卡片段（frame.v=2）的動態只推卡片裡的畫面。
合成一支「靜止畫面」的素材（格線圖＋影片），做一段 kb=in 的卡片段，抽段頭／段尾兩格：
  卡片框外（背景）與卡片邊緣位置不變；卡片內容有放大（中心附近畫面變了）。
另外：沒有卡片的一般段，動態照舊推整個畫面（兩格都不同）。
執行：python3 -I -X utf8 tests/test_rv89_kb_card.py（要 ffmpeg／Pillow／numpy 不到就跳過）"""
import json, os, shutil, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
try:
    import common
    FF = common.load_tools()['ffmpeg']
    from PIL import Image
    HAS = True
except Exception:
    HAS = False


def sh(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode != 0: raise RuntimeError(' '.join(cmd[:8]) + '\n' + r.stderr[-600:])
    return r


def make_project(d, frame):
    from PIL import Image, ImageDraw
    os.makedirs(os.path.join(d, 'reel'), exist_ok=True)
    im = Image.new('RGB', (1280, 720), (215, 215, 205)); dr = ImageDraw.Draw(im)
    for x in range(0, 1280, 40): dr.line([(x, 0), (x, 720)], fill=(20, 20, 30) if x % 160 == 0 else (150, 170, 200), width=3)
    for y in range(0, 720, 40): dr.line([(0, y), (1280, y)], fill=(20, 20, 30) if y % 160 == 0 else (150, 170, 200), width=3)
    dr.ellipse([540, 260, 740, 460], outline=(230, 60, 0), width=10)
    png = os.path.join(d, 'grid.png'); im.save(png)
    mp4 = os.path.join(d, 'grid.mp4')
    sh([FF, '-y', '-loglevel', 'error', '-loop', '1', '-framerate', '30', '-i', png, '-t', '4', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', mp4])
    with open(os.path.join(d, 'project.json'), 'w') as f: json.dump({'name': 'rv89kb', 'output': {'width': 1080, 'height': 1920, 'fps_num': 30, 'fps_den': 1}}, f)
    seg = {'id': 's1', 'media': 'm1', 'in_s': 0.0, 'out_s': 3.0, 'speed': 1.0, 'mute': True, 'crop': {'cx': .5, 'cy': .5, 'zoom': 1.0}, 'caption': '', 'kb': {'mode': 'in', 'amount': 0.4}}
    if frame: seg['frame'] = {'on': True, 'v': 2, 'x': 0, 'y': 0, 'w': 1, 'h': 1, 'width': 0.7, 'cy': 0.5, 'radius': 36}
    with open(os.path.join(d, 'reel', 'story.json'), 'w') as f: json.dump({'version': 1, 'fps': 30, 'story': [seg], 'media': [{'id': 'm1', 'rel': 'grid.mp4', 'abs': mp4, 'kind': 'video'}]}, f)


def render_frames(d):
    r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'reel_render.py'), '--project', d, '--preview'], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=600)
    if r.returncode != 0: raise RuntimeError(r.stdout[-800:] + r.stderr[-800:])
    out = os.path.join(d, 'preview', 'reel_preview.mp4'); fr = []
    for i, t in enumerate(('0.0', '2.9')):
        p = os.path.join(d, 'f%d.png' % i); sh([FF, '-y', '-loglevel', 'error', '-ss', t, '-i', out, '-frames:v', '1', p]); fr.append(Image.open(p).convert('RGB'))
    return fr


def diff(a, b, box):
    ca, cb = a.crop(box), b.crop(box); n = 0; s = 0
    for pa, pb in zip(list(ca.getdata()), list(cb.getdata())): s += sum(abs(x - y) for x, y in zip(pa, pb)); n += 3
    return s / max(1, n)


@unittest.skipUnless(HAS, '需要 ffmpeg 與 Pillow')
class KbCard(unittest.TestCase):
    def test_card_segment_pushes_only_inside(self):
        d = tempfile.mkdtemp(prefix='rv89kb_')
        try:
            make_project(d, True); a, b = render_frames(d); W, H = a.size
            # 卡片：寬 0.7W、置中在 cy=.5（來源 16:9）。背景＝模糊壓暗（亮度 ≤ 0.4×），卡片＝亮的來源 → 用亮度找卡片左／上邊緣，前後兩格要在同一個位置
            def edge_x(im, y): return next((x for x in range(0, W // 2) if sum(im.getpixel((x, y))) / 3 > 130), None)
            def edge_y(im, x): return next((y for y in range(0, H // 2) if sum(im.getpixel((x, y))) / 3 > 130), None)
            cw = int(W * 0.7); ch = int(cw * 9 / 16); cy0 = int(H * 0.5 - ch / 2)
            ex_a, ex_b = edge_x(a, H // 2 + 7), edge_x(b, H // 2 + 7); ey_a, ey_b = edge_y(a, W // 2 + 7), edge_y(b, W // 2 + 7)
            self.assertTrue(None not in (ex_a, ex_b, ey_a, ey_b), '找不到卡片邊緣 %s' % [ex_a, ex_b, ey_a, ey_b])
            self.assertLessEqual(abs(ex_a - ex_b), 2, '卡片左邊緣位置不該動'); self.assertLessEqual(abs(ey_a - ey_b), 2, '卡片上邊緣位置不該動')
            self.assertLessEqual(abs(ex_a - (W - cw) // 2), 4, '卡片位置照規格'); self.assertLessEqual(abs(ey_a - cy0), 4)
            self.assertLess(diff(a, b, (0, 0, W, int(cy0 * 0.5))), 1.5, '卡片外的背景不該動')
            self.assertGreater(diff(a, b, (W // 2 - cw // 4, cy0 + ch // 4, W // 2 + cw // 4, cy0 + 3 * ch // 4)), 8, '卡片裡的畫面要放大')
        finally: shutil.rmtree(d, ignore_errors=True)

    def test_plain_segment_pushes_whole(self):
        d = tempfile.mkdtemp(prefix='rv89kb_')
        try:
            make_project(d, False); a, b = render_frames(d); W, H = a.size
            self.assertGreater(diff(a, b, (0, int(H * .3), W, int(H * .7))), 8, '一般段整個畫面都在推')
        finally: shutil.rmtree(d, ignore_errors=True)


if __name__ == '__main__': unittest.main()
