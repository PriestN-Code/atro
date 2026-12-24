# -*- coding: utf-8 -*-
"""cam2 (a)：reel_data.load_media 的 strips='bg'（--strips-bg）＝縮圖條一律丟背景（不就地做、回「縮圖條背景產生中」警告、
起 --strips-only 子行程）；'auto' 少量照舊就地做。錄影存完重讀素材庫用 'bg'，片段先上時間軸，縮圖條由頁面 stripWatch 稍後補上。
執行：~/venvs/editdesk/bin/python -I tests/test_reel_strips_bg.py"""
import json, os, shutil, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
_APP = tempfile.mkdtemp(prefix='stripbg_app_')
os.environ['EDITDESK_APPDIR'] = _APP
os.environ['EDITDESK_HABITS_DIR'] = _APP
import common, reel_data  # noqa: E402

FF = common.load_tools().get('ffmpeg', 'ffmpeg')


class StripsBg(unittest.TestCase):
    def mk(self):
        d = tempfile.mkdtemp(prefix='stripbg_'); md = os.path.join(d, 'media'); os.makedirs(md)
        subprocess.run([FF, '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=320x240:r=30:d=3', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', os.path.join(md, 'cam.mp4')], check=True)
        json.dump({'name': 'x', 'mode': 'reel', 'media': {'dir': md}, 'output': {'width': 1080, 'height': 1920, 'fps_num': 30, 'fps_den': 1}}, open(os.path.join(d, 'project.json'), 'w'))
        return d

    def run_mode(self, strips):
        d = self.mk(); calls = []; real = reel_data.subprocess.Popen
        reel_data.subprocess.Popen = lambda a, **k: calls.append(a) if '--strips-only' in a else real(a, **k)   # 背景行程不真的起（ffprobe／ffmpeg 照常）
        try:
            media, warn = reel_data.load_media(d, common.load_spec(d), thumbs=True, strips=strips)
            m = media[0]; return m, warn, calls, os.path.exists(m['_sp'] if '_sp' in m else common.rpath(d, 'thumbs', m['id'] + '_strip.jpg'))
        finally:
            reel_data.subprocess.Popen = real; shutil.rmtree(d, ignore_errors=True)

    def test_bg(self):
        m, warn, calls, made = self.run_mode('bg')
        self.assertFalse(made, '縮圖條沒有就地做')
        self.assertTrue(any('縮圖條背景產生中' in w for w in warn), warn)
        self.assertTrue(calls and '--strips-only' in calls[0], calls)
        self.assertTrue(m.get('thumb'), '單張縮圖照樣就地做（素材庫要用）')

    def test_auto_inline(self):
        m, warn, calls, made = self.run_mode('auto')
        self.assertTrue(made and not calls, '少量素材照舊就地做')
        self.assertFalse(any('縮圖條背景' in w for w in warn), warn)


if __name__ == '__main__':
    unittest.main()
