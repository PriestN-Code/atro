"""混合機型（77-2／77-3）：直式、17:9、帶旋轉資訊的機位放進 16:9 時間軸。
python3 -I -X utf8 tests/test_mixfmt.py
T4：整支 MP4 每段等比＋黑邊、像素比例 1:1；代理檔同尺寸、方形像素。T5：帶旋轉資訊的檔轉正。T10：第一格直式時 2×2 格子檔像素比例 1:1、每格等比。
T6（77-5）：抽格型與抖動型可變幀率都偵測得到；交棒檢查的三個素材提醒。T8（77-6）：同一台中途換設定（有拍攝時間）建議成續錄。
素材用 ffmpeg 現做：整片藍色、左上角紅色塊（看得出方向）。"""
import json, os, shutil, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import common

T = common.load_tools(); FF, FP = T['ffmpeg'], T.get('ffprobe', 'ffprobe')
W, H, N = 320, 180, 30                                       # 時間軸 16:9、30 fps、每段 30 格
CAMS = ['tall.mp4', 'dci.mp4', 'rot.mp4', 'wide.mp4']        # 第一台（格子檔第一格）直式


def ff(*a): subprocess.run([FF, '-v', 'error', '-y'] + list(a), check=True)


def stream(p):
    j = json.loads(subprocess.run([FP, '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height,sample_aspect_ratio', '-of', 'json', p], capture_output=True, text=True, check=True).stdout)['streams'][0]
    return j['width'], j['height'], j.get('sample_aspect_ratio')


def frame(p, t, vf=None):
    """t 秒那一格的 RGB（轉正後）：回 (寬, 高, at(x, y)→'black'／'red'／'blue')。"""
    raw = subprocess.run([FF, '-v', 'error', '-ss', '%.3f' % t, '-i', p, '-frames:v', '1'] + (['-vf', vf] if vf else []) + ['-f', 'image2pipe', '-c:v', 'ppm', '-'], capture_output=True, check=True).stdout
    _, size, _, data = raw.split(b'\n', 3); w, h = [int(x) for x in size.split()]
    def at(x, y):
        r, g, b = data[(int(y) * w + int(x)) * 3:][:3]
        if r < 60 and g < 60 and b < 60: return 'black'
        return 'red' if r > b else 'blue'
    return w, h, at


class Mixed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.D = tempfile.mkdtemp(prefix='mixfmt_'); cls.P = os.path.join(cls.D, 'p'); os.makedirs(os.path.join(cls.P, 'speaker_switch'))
        def cam(name, w, h): ff('-f', 'lavfi', '-i', 'color=c=blue:s=%dx%d:r=30:d=3' % (w, h), '-vf', 'drawbox=x=0:y=0:w=iw/4:h=ih/4:color=red:t=fill', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', os.path.join(cls.D, name))
        cam('wide.mp4', 320, 180); cam('tall.mp4', 180, 320); cam('dci.mp4', 408, 216); cam('land.mp4', 320, 180)
        ff('-display_rotation', '90', '-i', os.path.join(cls.D, 'land.mp4'), '-c', 'copy', os.path.join(cls.D, 'rot.mp4'))     # 手機直拍：像素是橫的＋旋轉資訊
        spec = {'name': 'p', 'output': {'width': W, 'height': H, 'fps_num': 30, 'fps_den': 1}, 'media': {'dir': cls.D},
                'podcast': {'speakers': [{'name': 'S%d' % i, 'camera': c, 'camera_offset_s': 0} for i, c in enumerate(CAMS)]}}
        with open(os.path.join(cls.P, 'project.json'), 'w', encoding='utf-8') as fh: json.dump(spec, fh)
        cut = {'start_s': 0, 'markers': [], 'clips': [{'id': i + 1, 'source': c, 'src_s': float(i) / 2, 'in_s': float(i) / 2, 'frames': N} for i, c in enumerate(CAMS)], 'audio_pieces': [{'src_s': 0.0, 'frames': N * len(CAMS)}]}
        with open(os.path.join(cls.P, 'speaker_switch', 'cutlist_final.json'), 'w', encoding='utf-8') as fh: json.dump(cut, fh)
        def run(script, *a):
            r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', script), '--project', cls.P] + list(a), capture_output=True, encoding='utf-8', errors='replace')
            assert r.returncode == 0, script + '：' + r.stdout[-2000:] + r.stderr[-2000:]
        cls.mp4 = os.path.join(cls.D, 'out.mp4'); run('export_mp4.py', '--out', cls.mp4); run('make_proxies.py', '--height', str(H))
        with open(os.path.join(cls.P, 'proxy', 'proxies.json'), encoding='utf-8') as fh: cls.info = json.load(fh)

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.D, ignore_errors=True)

    def check(self, got, name, what):
        """got＝(寬, 高, at)：畫面應是「原素材（轉正後）等比縮到 寬×高、置中、其餘黑」。"""
        w, h, at = got
        sw, sh, _ = frame(os.path.join(self.D, name), 0.2)
        s = min(w / sw, h / sh); cw, ch = sw * s, sh * s; x0, y0 = (w - cw) / 2, (h - ch) / 2
        msg = '%s %s（內容 %dx%d）' % (what, name, cw, ch)
        ref = frame(os.path.join(self.D, name), 0.2)[2]
        for fx, fy in ((.12, .12), (.88, .12), (.12, .88), (.88, .88), (.5, .5)):     # 內容四角＋中心：顏色＝原素材同一相對位置（拉伸、橫躺、轉反都抓得到）
            self.assertEqual(at(x0 + cw * fx, y0 + ch * fy), ref(sw * fx, sh * fy), msg + ' 位置 %.2f,%.2f' % (fx, fy))
        if x0 >= 3: self.assertEqual((at(1, h / 2), at(w - 2, h / 2)), ('black', 'black'), msg + ' 左右黑邊')
        if y0 >= 3: self.assertEqual((at(w / 2, 1), at(w / 2, h - 2)), ('black', 'black'), msg + ' 上下黑邊')

    def test_mp4(self):                                       # T4、T5
        self.assertEqual(stream(self.mp4), (W, H, '1:1'))
        for i, name in enumerate(CAMS): self.check(frame(self.mp4, i + 0.5), name, 'MP4')

    def test_proxies(self):                                   # T4、T5
        for c in self.info['cams']:
            p = os.path.join(self.P, c['proxy'])
            self.assertEqual(stream(p), (W, H, '1:1'), c['source'])
            self.assertEqual(p.endswith('fit.mp4'), c['source'] != 'wide.mp4', c['proxy'])      # 同比例的照舊檔名
            self.check(frame(p, 0.5), c['source'], '代理')

    def test_grid(self):                                      # T10
        g = os.path.join(self.P, self.info['grid']['proxy'])
        self.assertEqual(stream(g), (W, H, '1:1'))
        for k, c in enumerate(self.info['grid']['cells']):
            name = self.info['cams'][k]['source']
            self.check(frame(g, 0.5, 'crop=%d:%d:%d:%d' % (W // 2, H // 2, (k % 2) * W // 2, (k // 2) * H // 2)), name, '格子')


def info(name, w, h, fps, start='', dur=60.0):
    return {'rel': name, 'name': name, 'w': w, 'h': h, 'fps': fps, 'dur': dur, 'size': 0, 'start': start, 'device': ''}


class Midchange(unittest.TestCase):                           # T8
    T0, T1 = '2026-12-01T10:00:00', '2026-12-01T10:01:30'

    def test_judge(self):
        a, b = info('M_0001.mp4', 1920, 1080, 29.97, self.T0), info('M_0002.mp4', 3840, 2160, 59.94, self.T1)
        j = common.cont_judge(a, b, 'video')
        self.assertEqual((j['rel'], j['skip']), ('gap', None)); self.assertIn(common.msg('cm.090'), j['why'])
        self.assertEqual(common.cont_judge(dict(a, start=''), dict(b, start=''), 'video')['skip'], 'format')     # 沒有拍攝時間＝當兩台
        far = common.cont_judge(a, dict(b, start='2026-12-01T15:00:00'), 'video')
        self.assertEqual((far['rel'], far['skip']), (None, 'format'))                                            # 時鐘說不通也不接
        same = common.cont_judge(a, info('M_0002.mp4', 1920, 1080, 29.97, self.T1), 'video')
        self.assertIn(common.msg('cm.043'), same['why'])                                                         # 同設定照舊

    def test_changed(self):
        with tempfile.TemporaryDirectory() as d:
            def mk(n, size, fps, *a): p = os.path.join(d, n); ff('-f', 'lavfi', '-i', 'color=s=%s:r=%s:d=1' % (size, fps), '-c:v', 'libx264', *a, p); return p
            a = mk('a.mp4', '320x180', '30'); b = mk('b.mp4', '640x360', '30'); c = mk('c.mp4', '320x180', '60'); e = mk('e.mp4', '320x180', '30')
            self.assertEqual([common.cam_format_changed(a, x, FP) for x in (b, c, e)], [True, True, False])


class Vfr(unittest.TestCase):                                 # T6、77-5
    @classmethod
    def setUpClass(cls):
        cls.D = tempfile.mkdtemp(prefix='mixvfr_')
        def mk(n, vf, size='320x180'): ff('-f', 'lavfi', '-i', 'color=s=%s:r=30:d=4' % size, '-vf', vf, '-fps_mode', 'vfr', '-enc_time_base', '1:30000', '-c:v', 'libx264', '-bf', '0', '-video_track_timescale', '30000', os.path.join(cls.D, n))
        mk('cfr.mp4', 'null'); mk('drop.mp4', "select='gt(mod(n*7,30),2)'"); mk('jitter.mp4', "settb=1/30000,setpts='PTS+(mod(N*7,11)-5)*0.001/TB'"); mk('tall.mp4', 'null', '180x320')
        ff('-display_rotation', '90', '-i', os.path.join(cls.D, 'cfr.mp4'), '-c', 'copy', os.path.join(cls.D, 'rot.mp4'))

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.D, ignore_errors=True)

    def test_vfr(self):
        got = {n: common.video_vfr(os.path.join(self.D, n + '.mp4'), FP)[0] for n in ('cfr', 'drop', 'jitter')}
        self.assertEqual(got, {'cfr': False, 'drop': True, 'jitter': True})

    def test_vfr_thresholds(self):                            # 平均＝標稱時只看封包長度
        def judge(durs):
            old = common._probe_rows
            common._probe_rows = lambda ff_, p, sel: [['30/1', '30/1']] if 'stream=r_frame_rate,avg_frame_rate' in sel else [[str(x)] for x in durs]
            try: return common.video_vfr('x')[0]
            finally: common._probe_rows = old
        self.assertTrue(judge([1210, 880, 880] * 20))             # 抖動 ±15%（長短比 1.375，舊門檻 1.5 抓不到）
        self.assertFalse(judge([33, 33, 34] * 20))                # 毫秒時間基的進位
        self.assertFalse(judge([16, 17, 17] * 20))
        self.assertTrue(judge([1001] * 30 + [2002] + [1001] * 30))             # 掉一格＝抽格型（照舊）

    def test_notes(self):
        import handoff_check
        spec = {'output': {'width': 320, 'height': 180}, 'media': {'dir': self.D}, 'podcast': {'wide': {'camera': 'cfr.mp4'}, 'speakers': [{'camera': 'jitter.mp4'}, {'camera': 'tall.mp4'}],
                'cameras': [{'file': 'rot.mp4', 'role': 'more', 'of': 'cfr.mp4'}, {'file': 'drop.mp4', 'role': 'broll'}]}}
        got = {k: ns for k, ns, _ in handoff_check.format_notes(spec, self.D, FP)}
        self.assertEqual(got, {'sizeDiff': ['tall.mp4', 'rot.mp4'], 'vfr': ['jitter.mp4'], 'rot': ['rot.mp4']})
        spec['podcast'] = {'wide': {'camera': 'cfr.mp4'}}
        self.assertEqual(handoff_check.format_notes(spec, self.D, FP), [])


if __name__ == '__main__':
    unittest.main()
