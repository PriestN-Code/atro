"""wintest77（2026-12-23）：Windows 內附 ffmpeg 9.1 才會壞的輸出情況。需要 ffmpeg＋numpy（App 的 venv）。
python -I -X utf8 tests/test_win77.py
另見 tests/test_alpha2.py test_6_kf_motion（疊加同時縮放＋旋轉）、tests/test_reel_conf.js Y2 16 段（監視器的對時檔）。"""
import os, re, shutil, subprocess, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_alpha2 as A
from test_alpha2 import FF, FP, HAS, ROOT, clip, make_project, out, render


@unittest.skipUnless(HAS, '需要 ffmpeg、numpy、Pillow')
class Win77(unittest.TestCase):
    def setUp(self): self.tmp = tempfile.mkdtemp(prefix='win77_'); self.md = os.path.join(self.tmp, 'm'); os.makedirs(self.md)
    def tearDown(self): shutil.rmtree(self.tmp, ignore_errors=True)

    def test_curve_when_sound_ends_early(self):
        """變速曲線的片段，來源聲音比畫面早結束（兩段以上沒有聲音）→ 照樣輸出、長度＝畫面、後段是靜音。改前：ffmpeg 9.1 concat 報錯，整支輸出失敗"""
        subprocess.run([FF, '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=blue:s=270x480:r=30:d=6', '-f', 'lavfi', '-i', 'sine=f=440:r=48000:d=2',
                        '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'pcm_s16le', os.path.join(self.md, 'short.mov')], check=True)
        d = os.path.join(self.tmp, 'p'); c = clip(1, 'short.mov', 0, 6.0, mute=False, curve={'pts': [[0, 1.0], [0.5, 2.0], [1, 1.0]]})
        make_project(d, self.md, [c]); render(d); f = out(d)
        du = [float(x) for x in subprocess.run([FP, '-v', 'error', '-show_entries', 'stream=duration', '-of', 'csv=p=0', f], capture_output=True, text=True).stdout.split()]
        self.assertEqual(len(du), 2); self.assertLess(abs(du[0] - du[1]), 0.06, du)
        lv = lambda a, b: float(re.search(r'max_volume: (-?[\d.]+|-inf) dB', subprocess.run([FF, '-nostdin', '-ss', str(a), '-t', str(b - a), '-i', f, '-map', '0:a:0', '-af', 'volumedetect', '-f', 'null', '-'], capture_output=True, text=True, encoding='utf-8', errors='replace').stderr).group(1))
        self.assertGreater(lv(0.3, 1.0), -40); self.assertLess(lv(du[0] - 1.0, du[0] - 0.2), -60)

    def test_render_preview_16k_mono_ends(self):
        """命令列預覽帶 16 kHz 單聲道聲音：ffmpeg 9.1 用預設位元率編 AAC 會空轉不結束 → 一定要指定位元率"""
        s = open(os.path.join(ROOT, 'core', 'render_preview.py'), encoding='utf-8').read(); self.assertIn("'-c:a', 'aac', '-b:a', '160k'", s)
        w = os.path.join(self.tmp, 'a.wav'); subprocess.run([FF, '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'anoisesrc=r=16000:a=0.2:d=20', '-ac', '1', w], check=True)
        subprocess.run([FF, '-nostdin', '-v', 'error', '-y', '-i', w, '-c:a', 'aac', '-b:a', '160k', os.path.join(self.tmp, 'a.mp4')], check=True, timeout=60)


if __name__ == '__main__': unittest.main(verbosity=2)
