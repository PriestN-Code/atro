# -*- coding: utf-8 -*-
"""黑畫面檔被別的程式開著（Windows WinError 5，2026-12-22 使用者回報：預覽連續失敗、每次留下約 35 MB 暫存檔）。
Windows 的檔案鎖在 Mac 重現不了：這裡讓 os.replace 對指定的目標丟 PermissionError，跑真的 core/edl_build.py。
執行：python -I tests/test_black_lock.py（要 ffmpeg）"""
import json, os, re, shutil, subprocess, sys, tempfile, time, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import common as C  # noqa: E402

FF = C.load_tools().get('ffmpeg', 'ffmpeg')
SHIM = r'''
import os, runpy, sys
script, locked, proj = sys.argv[1:4]
real = os.replace
def rep(a, b, *k, **kw):
    if locked and os.path.basename(str(b)) in locked.split(','): raise PermissionError(13, 'WinError 5', str(b))
    return real(a, b, *k, **kw)
os.replace = rep
sys.path.insert(0, os.path.dirname(script)); sys.argv = [script, '--project', proj]
runpy.run_path(script, run_name='__main__')
'''


def ff(*a): subprocess.run([FF, '-v', 'error', '-y', '-nostdin'] + list(a), check=True)


class BlackLock(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='blk_'); m = os.path.join(self.d, 'media'); os.makedirs(m)
        self.p = os.path.join(self.d, 'proj'); os.makedirs(self.p); self.pv = os.path.join(self.p, 'preview')
        ff('-f', 'lavfi', '-i', 'color=c=blue:s=160x90:r=10:d=6', '-pix_fmt', 'yuv420p', os.path.join(m, 'A.mp4'))
        ff('-f', 'lavfi', '-i', 'sine=d=20', os.path.join(m, 'mix.wav')); self.m = m; self.mic(16)

    def tearDown(self): shutil.rmtree(self.d, ignore_errors=True)

    def mic(self, sec):                                                 # 收音越短，後面要補的靜音越長＝黑畫面檔要越長
        ff('-f', 'lavfi', '-i', 'sine=d=%d' % sec, os.path.join(self.m, 'mic.wav'))
        C.save_json(os.path.join(self.p, 'project.json'), {'media': {'dir': self.m}, 'output': {'width': 160, 'height': 90, 'fps_num': 10, 'fps_den': 1}, 'podcast': {
            'main_audio': {'file': os.path.join(self.m, 'mix.wav')}, 'wide': {'camera': 'A.mp4', 'offset_s': 0.0},
            'speakers': [{'name': 'S', 'camera': '', 'audio': {'file': os.path.join(self.m, 'mic.wav')}}]}}, ensure_ascii=False)

    def build(self, locked=''):
        return subprocess.run([sys.executable, '-X', 'utf8', '-c', SHIM, os.path.join(ROOT, 'core', 'edl_build.py'), locked, self.p], capture_output=True, text=True, encoding='utf-8')

    def shrink(self):                                                   # 舊的黑畫面檔只有 1 秒（以前需要的長度比較短）
        f = os.path.join(self.pv, 'black.mp4')
        ff('-f', 'lavfi', '-i', 'color=c=black:s=160x90:r=10:d=1', '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo', '-t', '1', '-pix_fmt', 'yuv420p', f)

    def refs(self):
        out = set()
        for f in os.listdir(self.pv):
            if f.endswith('.edl'): out |= set(re.findall(r'%\d+%([^,]*black[^,]*),', open(os.path.join(self.pv, f), encoding='utf-8').read()))
        return out

    def files(self, pat): return sorted(f for f in os.listdir(self.pv) if re.search(pat, f))

    def test_locked_uses_new_name_and_reuses_it(self):
        r = self.build(); self.assertEqual(r.returncode, 0, r.stderr[-800:]); self.assertEqual({os.path.basename(x) for x in self.refs()}, {'black.mp4'})
        self.shrink(); old = open(os.path.join(self.pv, 'black.mp4'), 'rb').read()
        r = self.build('black.mp4'); self.assertEqual(r.returncode, 0, r.stderr[-800:])
        alt = self.files(r'^black_\d+_\d+\.mp4$'); self.assertEqual(len(alt), 1)
        self.assertEqual(open(os.path.join(self.pv, 'black.mp4'), 'rb').read(), old)          # 被開著的檔沒被動到
        self.assertIn(alt[0], {os.path.basename(x) for x in self.refs()}); self.assertTrue(all(os.path.exists(x) for x in self.refs()))
        self.assertEqual(self.files(r'\.tmp\.mp4$'), [])                                      # 不留暫存
        for _ in range(3): self.assertEqual(self.build('black.mp4').returncode, 0)            # 一直鎖著：沿用備用檔，不越積越多
        self.assertEqual(self.files(r'^black_\d+_\d+\.mp4$'), alt)

    def test_not_rewritten_when_good(self):
        self.build(); f = os.path.join(self.pv, 'black.mp4'); t = os.stat(f).st_mtime_ns
        r = self.build('black.mp4'); self.assertEqual(r.returncode, 0); self.assertEqual(os.stat(f).st_mtime_ns, t); self.assertEqual(self.files(r'^black_'), [])

    def test_sweeps_old_leftovers_only(self):
        self.build(); old = time.time() - 7200
        for n in ('black.111.tmp.mp4', 'black_9_111.mp4', 'black_9_111.mp4.src', 'black.222.tmp.mp4'): open(os.path.join(self.pv, n), 'w').write('x')
        for n in ('black.111.tmp.mp4', 'black_9_111.mp4'): os.utime(os.path.join(self.pv, n), (old, old))
        self.assertEqual(self.build().returncode, 0)
        self.assertEqual(self.files(r'^black[._]\d'), ['black.222.tmp.mp4'])                  # 剛寫的（別的行程可能還在寫）留著
        self.assertTrue(os.path.exists(os.path.join(self.pv, 'black.mp4')))


if __name__ == '__main__': unittest.main()
