# -*- coding: utf-8 -*-
"""預覽代理要不要做（2026-11-18 作者 #6／#7，common.proxy_need／hw_decode_check、make_proxies.py --reel／--auto）。
判斷：Mac 短片預設不做、硬解沒吃到才做、系統設定「短片也做代理」全做；訪談多機要做、Mac 單機不做；Windows 全做；照片不做。
整合（要 ffmpeg）：產 3 支小檔（H.264 能硬解、FFV1 不能硬解、直式帶聲音）跑 make_proxies --reel --auto（Mac 只做 FFV1）、再 --all（全做）、續跑跳過。
執行：python -I tests/test_proxy_need.py"""
import json, os, shutil, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import common  # noqa: E402
import reel_data  # noqa: E402

MAC = sys.platform == 'darwin'


def wjson(path, d):
    with open(path, 'w', encoding='utf-8') as f: json.dump(d, f)


def rjson(path):
    with open(path, encoding='utf-8') as f: return json.load(f)


class Need(unittest.TestCase):
    def test_mac_reel_default_no_proxy(self):
        self.assertEqual(common.proxy_need('darwin', 'reel', hw_ok=True), (False, 'hw_ok'))
        self.assertEqual(common.proxy_need('darwin', 'reel', hw_ok=None), (False, 'hw_ok'))     # 還沒檢查：先播原檔，監視器發現沒硬解再補

    def test_mac_reel_hw_fail(self):
        self.assertEqual(common.proxy_need('darwin', 'reel', hw_ok=False), (True, 'no_hw'))

    def test_mac_reel_setting_on(self):
        self.assertEqual(common.proxy_need('darwin', 'reel', hw_ok=True, force=True), (True, 'setting'))

    def test_mac_talk(self):
        self.assertEqual(common.proxy_need('darwin', 'talk', n_cams=3), (True, 'multicam'))
        self.assertEqual(common.proxy_need('darwin', 'talk', n_cams=2), (True, 'multicam'))
        self.assertEqual(common.proxy_need('darwin', 'talk', n_cams=1), (False, 'single_cam'))
        self.assertEqual(common.proxy_need('darwin', 'talk', n_cams=1, force=True), (False, 'single_cam'))   # 設定只管短片

    def test_windows_always(self):
        for lay, n, hw, f in (('reel', 1, True, False), ('reel', 1, None, False), ('talk', 1, None, False), ('talk', 3, None, False)):
            self.assertEqual(common.proxy_need('win32', lay, n_cams=n, hw_ok=hw, force=f), (True, 'windows'))

    def test_image_never(self):
        self.assertEqual(common.proxy_need('win32', 'reel', kind='image'), (False, 'image'))
        self.assertEqual(common.proxy_need('darwin', 'reel', kind='image', force=True), (False, 'image'))


FF = common.load_tools().get('ffmpeg', 'ffmpeg')
HAVE_FF = shutil.which(FF) is not None or os.path.isfile(FF)


@unittest.skipUnless(HAVE_FF, '沒有 ffmpeg')
class ReelProxies(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='dbg_proxy_t_'); m = os.path.join(cls.tmp, 'media'); os.makedirs(m)
        cls.proj = os.path.join(cls.tmp, 'proj'); os.makedirs(cls.proj)
        ff = lambda *a: subprocess.run([FF, '-v', 'error', '-y', *a], check=True)
        ff('-f', 'lavfi', '-i', 'testsrc2=s=640x360:r=30', '-t', '1', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', os.path.join(m, 'hw.mp4'))
        ff('-f', 'lavfi', '-i', 'testsrc2=s=640x360:r=30', '-t', '1', '-c:v', 'ffv1', os.path.join(m, 'soft.mkv'))           # VideoToolbox 不能解 FFV1
        ff('-f', 'lavfi', '-i', 'testsrc2=s=1080x1920:r=30', '-f', 'lavfi', '-i', 'sine=d=1', '-t', '1', '-c:v', 'libx264', '-c:a', 'aac', '-shortest', os.path.join(m, 'vert.mp4'))
        ff('-f', 'lavfi', '-i', 'color=c=gray:s=64x64', '-frames:v', '1', os.path.join(m, 'pic.jpg'))
        wjson(os.path.join(cls.proj, 'project.json'), {'name': 'dbg_proxy_t', 'output': {'width': 1080, 'height': 1920, 'fps_num': 30, 'fps_den': 1}, 'media': {'dir': m}})
        cls.ids = {rel: reel_data.media_id(rel) for rel in ('hw.mp4', 'soft.mkv', 'vert.mp4', 'pic.jpg')}

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_mp(self, *a):
        r = subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'core', 'make_proxies.py'), '--project', self.proj, '--reel', *a], capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr); return r.stdout

    def have(self): return sorted(f[:-4] for f in os.listdir(common.rpath(self.proj, 'proxy')) if f.endswith('.mp4'))

    def test_1_auto(self):
        out = self.run_mp('--auto')
        want = sorted([self.ids['soft.mkv']] if MAC else [self.ids['hw.mp4'], self.ids['soft.mkv'], self.ids['vert.mp4']])
        self.assertEqual(self.have(), want, out)
        self.assertNotIn(self.ids['pic.jpg'], out)
        if MAC:
            hw = rjson(common.rpath(self.proj, 'proxy', 'hwdec.json'))
            self.assertIs(hw['hw.mp4']['ok'], True); self.assertIs(hw['soft.mkv']['ok'], False)

    def test_2_all_and_resume(self):
        self.run_mp('--auto', '--all')
        self.assertEqual(self.have(), sorted([self.ids['hw.mp4'], self.ids['soft.mkv'], self.ids['vert.mp4']]))
        p = common.rpath(self.proj, 'proxy', self.ids['vert.mp4'] + '.mp4')
        r = subprocess.run([common.load_tools().get('ffprobe', 'ffprobe'), '-v', 'error', '-show_entries', 'stream=codec_type,width,height', '-of', 'csv=p=0', p], capture_output=True, text=True)
        self.assertIn('video,540,960', r.stdout); self.assertIn('audio', r.stdout)                  # 直式長邊 960、帶聲音
        self.assertIn('需要 0 支', self.run_mp('--auto', '--all'))                                 # 已有就跳過

    def test_3_ids(self):
        out = self.run_mp('--auto', '--all', '--ids', self.ids['pic.jpg'])
        self.assertIn('需要 0 支', out)

    @unittest.skipUnless(MAC, '只有 Mac 檢查硬解')
    def test_hw_check(self):
        m = os.path.join(self.tmp, 'media')
        self.assertEqual(common.hw_decode_check(os.path.join(m, 'hw.mp4'))[0], True)
        self.assertEqual(common.hw_decode_check(os.path.join(m, 'soft.mkv'))[0], False)
        t = dict(common.load_tools()); t['mpv'] = ''                                               # 沒有 mpv：退回 ffmpeg 檢查
        self.assertEqual(common.hw_decode_check(os.path.join(m, 'hw.mp4'), t)[0], True)
        self.assertEqual(common.hw_decode_check(os.path.join(m, 'soft.mkv'), t)[0], False)


@unittest.skipUnless(HAVE_FF, '沒有 ffmpeg')
class TalkAuto(unittest.TestCase):
    def test_single_cam_mac_skips(self):
        tmp = tempfile.mkdtemp(prefix='dbg_proxy_t_')
        try:
            wjson(os.path.join(tmp, 'project.json'), {'name': 't', 'output': {'width': 1920, 'height': 1080, 'fps_num': 30, 'fps_den': 1}, 'media': {'dir': tmp},
                                                      'podcast': {'speakers': [], 'wide': {'camera': 'w.mp4', 'offset_s': 0}}})
            subprocess.run([FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=s=320x180:r=30', '-t', '1', '-c:v', 'libx264', os.path.join(tmp, 'w.mp4')], check=True)
            r = subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'core', 'make_proxies.py'), '--project', tmp, '--auto', '--no-grid'], capture_output=True, text=True, encoding='utf-8')
            self.assertEqual(r.returncode, 0, r.stderr)
            if MAC: self.assertIn('不需要代理', r.stdout); self.assertFalse(os.path.exists(os.path.join(tmp, 'proxy', 'proxies.json')))
            else: self.assertTrue(os.path.exists(os.path.join(tmp, 'proxy', 'proxies.json')))
        finally: shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    unittest.main(verbosity=2)
