"""交棒檢查 core/handoff_check.py（2026-11-13）：好樣本要過、壞樣本要擋下且訊息對。
python -I -X utf8 tests/test_handoff_check.py
素材用 ffmpeg 現做（暫存資料夾名有中文＋空白）：mp4（無 tmcd，30fps、2 聲道）、mov（有 tmcd 01:00:00:00）、wav。
壞樣本：路徑不存在、start 用相機 TC 的舊版寫法（0.5.64 前）、中文空白沒編碼、編碼兩次、外接碟沒掛上、片段超出素材、幀率／聲道不符、XML 壞掉。
送進 Final Cut：攔截 subprocess.run 的 open 呼叫驗證參數（不會真的開 FCP）。
FCP 沒開（2026-12-04 同事回報交棒後 FCP 一打開就閃退）：先開 App、等主視窗穩定才送檔；用假時鐘＋假的程序／視窗狀態驗順序與等待（ColdStart）。"""
import os, shutil, subprocess, sys, tempfile, unittest
from fractions import Fraction
import xml.etree.ElementTree as ET
from urllib.parse import quote, unquote
MACONLY = unittest.skipUnless(sys.platform == 'darwin', '只在 macOS 有意義（APFS／NFC 寫法、符號連結解開、視窗伺服器；canon_media_path 在 Windows 原樣回傳）')   # 其餘在 Windows 也跑：客戶是在 Windows 交棒
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'core'))
import common
import handoff_check as H

FF = common.load_tools().get('ffmpeg', 'ffmpeg')
D = None


def fwd(p):
    p = p.replace(chr(92), '/')                  # Windows 反斜線 → /，開頭補 /（Mac 路徑本來就有）
    return p if p.startswith('/') else '/' + p


def url(p):
    p = p.replace(chr(92), '/')                    # Windows 反斜線 → /（正式輸出也這樣轉）
    return 'file://' + quote(p, safe='/:') if p.startswith('/') else 'file:///' + quote(p, safe='/:')


def wr(p, x):
    with open(p, 'w', encoding='utf-8') as fh: fh.write(x)
    return p


def rd(p):
    with open(p, encoding='utf-8') as fh: return fh.read()


def mk(name, *a):
    p = os.path.join(D, name)
    subprocess.run([FF, '-v', 'error', '-y'] + list(a) + [p], check=True)
    return p


def setUpModule():
    global D, MP4, MOV, WAV
    D = os.path.join(tempfile.mkdtemp(prefix='hc_'), '素材 資料夾')
    os.makedirs(D)
    MP4 = mk('相機 A.mp4', '-f', 'lavfi', '-i', 'testsrc=size=320x180:rate=30:duration=4', '-f', 'lavfi', '-i', 'sine=frequency=440:duration=4:sample_rate=48000', '-ac', '2', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest')
    MOV = mk('相機 B.mov', '-f', 'lavfi', '-i', 'testsrc=size=320x180:rate=30:duration=4', '-f', 'lavfi', '-i', 'sine=frequency=440:duration=4:sample_rate=48000', '-ac', '2', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', '-timecode', '01:00:00:00')
    WAV = mk('主 混音.wav', '-f', 'lavfi', '-i', 'sine=frequency=440:duration=4:sample_rate=48000', '-ac', '2')


def tearDownModule(): shutil.rmtree(os.path.dirname(D), ignore_errors=True)


def fcpxml(name, assets, spine, multicam=''):
    """assets: [(id, src, start, dur, hasVideo, channels)]"""
    res = '<format id="r1" name="FFVideoFormat320x180p30" frameDuration="1/30s" width="320" height="180"/>'
    for i, src, st, du, hv, ch in assets:
        res += '<asset id="%s" name="a" start="%s" duration="%s" %s hasAudio="1" audioSources="1" audioChannels="%d" audioRate="48000"><media-rep kind="original-media" src="%s"/></asset>' % (
            i, st, du, 'hasVideo="1" format="r1" videoSources="1"' if hv else 'hasVideo="0"', ch, src)
    x = ('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n<fcpxml version="1.10"><resources>%s%s</resources><library><event name="e"><project name="p">'
         '<sequence format="r1" duration="3s" tcStart="0s" tcFormat="NDF" audioLayout="stereo" audioRate="48k"><spine>%s</spine></sequence></project></event></library></fcpxml>') % (res, multicam, spine)
    return wr(os.path.join(D, name), x)


def stack(name, src=None, start='0s', clip_start='0s', clip_dur='3s', ch=2, fd=None):
    p = fcpxml(name, [('r2', src or url(MP4), start, '4s', True, ch), ('r3', url(WAV), '0s', '4s', False, 2)],
               '<gap name="Gap" offset="0s" start="0s" duration="3s"><asset-clip ref="r2" lane="1" offset="0s" name="a" start="%s" duration="%s" srcEnable="video"/>'
               '<asset-clip ref="r3" lane="-1" offset="0s" name="m" start="0s" duration="3s"/></gap>' % (clip_start, clip_dur))
    if fd: wr(p, rd(p).replace('frameDuration="1/30s"', 'frameDuration="%s"' % fd))
    return p


def multicam(name, mc_dur='3s', angle='angle-1'):
    mc = ('<media id="r9" name="mc"><multicam format="r1" tcStart="0s" tcFormat="NDF"><mc-angle name="A" angleID="angle-1"><asset-clip ref="r2" offset="0s" name="a" start="0s" duration="4s"/></mc-angle>'
          '<mc-angle name="M" angleID="angle-2"><asset-clip ref="r3" offset="0s" name="m" start="0s" duration="4s"/></mc-angle></multicam></media>')
    return fcpxml(name, [('r2', url(MP4), '0s', '4s', True, 2), ('r3', url(WAV), '0s', '4s', False, 2)],
                  '<mc-clip ref="r9" offset="0s" name="A" start="0s" duration="%s"><mc-source angleID="%s" srcEnable="video"/><mc-source angleID="angle-2" srcEnable="audio"/></mc-clip>' % (mc_dur, angle), mc)


def premiere(name, path=None, tb=30, ntsc='FALSE', out=90, fdur=120):
    pu = 'file://localhost' + quote(fwd(path or MP4), safe='/:')
    x = ('<?xml version="1.0" encoding="UTF-8"?><!DOCTYPE xmeml><xmeml version="4"><sequence id="seq-1"><name>s</name><duration>90</duration><rate><timebase>30</timebase><ntsc>FALSE</ntsc></rate>'
         '<media><video><track><clipitem id="c1"><name>a</name><duration>%d</duration><rate><timebase>30</timebase><ntsc>FALSE</ntsc></rate><start>0</start><end>90</end><in>%d</in><out>%d</out>'
         '<file id="f1"><name>a</name><pathurl>%s</pathurl><rate><timebase>%d</timebase><ntsc>%s</ntsc></rate><duration>%d</duration></file></clipitem></track></video></media></sequence></xmeml>') % (
        fdur, out - 90, out, pu, tb, ntsc, fdur)
    return wr(os.path.join(D, name), x)


def codes(rep): return [i['code'] for i in rep.issues if i['level'] == 'error']


class FcpXml(unittest.TestCase):
    def test_good_chinese_space_path(self):
        r = H.check_fcpxml(stack('good.fcpxml'))
        self.assertTrue(r.ok, r.issues); self.assertEqual(r.kind, 'fcpxml')
        self.assertIn('%20', rd(r.f))          # 樣本真的有空白／中文編碼

    def test_missing_file(self):
        r = H.check_fcpxml(stack('miss.fcpxml', src=url(os.path.join(D, '不見了 的檔.mp4'))))
        self.assertEqual(codes(r), ['missing'])
        i = r.issues[0]; self.assertIn('不見了 的檔.mp4', i['msg']); self.assertIn('素材設定', i['fix'])

    def test_missing_dir(self):
        r = H.check_fcpxml(stack('missd.fcpxml', src=url(os.path.join(D, '搬走了', 'x.mp4'))))
        self.assertEqual(codes(r), ['missing_dir'])

    def test_old_camera_tc_start(self):            # 0.5.64 前：沒有 tmcd 的 Sony MP4 也把相機 TC 寫進 start
        r = H.check_fcpxml(stack('tc.fcpxml', start='3600s', clip_start='3600s'))
        self.assertIn('start_tc', codes(r))
        i = next(i for i in r.issues if i['code'] == 'start_tc')
        self.assertIn('no shared media range', i['msg']); self.assertIn('重新輸出', i['fix']); self.assertIn('資料庫', i['fix'])

    def test_tmcd_mov(self):                       # 有 tmcd 軌：start＝TC 才對，start 0 反而錯
        ok = H.check_fcpxml(stack('mov_ok.fcpxml', src=url(MOV), start='3600s', clip_start='3600s'))
        self.assertTrue(ok.ok, ok.issues)
        bad = H.check_fcpxml(stack('mov_bad.fcpxml', src=url(MOV), start='0s', clip_start='0s'))
        self.assertIn('start_tc', codes(bad))

    def test_raw_unencoded_url(self):
        r = H.check_fcpxml(stack('raw.fcpxml', src='file://' + fwd(MP4)))
        self.assertEqual(codes(r), ['raw_url'])
        self.assertIn('相機 A.mp4', r.issues[0]['msg'])

    def test_double_encoded(self):
        r = H.check_fcpxml(stack('dbl.fcpxml', src='file://' + quote(quote(fwd(MP4), safe='/:'), safe='/:')))
        self.assertEqual(codes(r), ['double_url'])

    def test_unmounted_volume(self):
        r = H.check_fcpxml(stack('vol.fcpxml', src=url('/Volumes/沒接上的碟 X/訪談/a.mp4')))
        self.assertEqual(codes(r), ['unmounted'])
        self.assertIn('沒接上的碟 X', r.issues[0]['msg']); self.assertIn('掛載', r.issues[0]['fix'])

    def test_clip_out_of_range(self):
        r = H.check_fcpxml(stack('range.fcpxml', clip_start='2s', clip_dur='3s'))
        self.assertEqual(codes(r), ['clip_range'])

    def test_format_and_audio_mismatch(self):
        self.assertIn('format', codes(H.check_fcpxml(stack('fps.fcpxml', fd='1001/24000s'))))
        self.assertIn('audio', codes(H.check_fcpxml(stack('ch.fcpxml', ch=6))))

    def test_broken_xml(self):
        p = wr(os.path.join(D, 'broken.fcpxml'), '<fcpxml><resources>')
        self.assertEqual(codes(H.check_fcpxml(p)), ['xml'])

    def test_multicam(self):
        g = H.check_fcpxml(multicam('mc_good_multicam.fcpxml')); self.assertTrue(g.ok, g.issues); self.assertEqual(g.kind, 'fcpxml_mc')
        self.assertIn('mc_range', codes(H.check_fcpxml(multicam('mc_long_multicam.fcpxml', mc_dur='5s'))))
        self.assertIn('mc_angle', codes(H.check_fcpxml(multicam('mc_ang_multicam.fcpxml', angle='angle-7'))))


class DropFrameTC(unittest.TestCase):
    """T7（77-1）：MOV 時間碼軌 29.97／59.94 丟幀、23.976 非丟幀，起點 00:10:00 與 01:00:00 → FCPXML 素材起點＝正確格數×每格秒；舊算法（當非丟幀）寫的檔要擋。"""
    CASES = [(30000, 1001, ';', '00:10:00', 17982), (30000, 1001, ';', '01:00:00', 107892), (60000, 1001, ';', '00:10:00', 35964),
             (60000, 1001, ';', '01:00:00', 215784), (24000, 1001, ':', '00:10:00', 14400), (24000, 1001, ':', '01:00:00', 86400)]

    @classmethod
    def setUpClass(cls):
        import json
        from fractions import Fraction
        cls.F = Fraction; cls.proj = os.path.join(D, '丟幀 專案'); os.makedirs(os.path.join(cls.proj, 'speaker_switch'))
        cls.names = []
        for i, (n, d, sep, t, _) in enumerate(cls.CASES):
            name = 'tc%d.mov' % i; cls.names.append(name)
            mk(name, '-f', 'lavfi', '-i', 'testsrc=size=160x90:rate=%d/%d:duration=2' % (n, d), '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-timecode', '%s%s00' % (t, sep))
        spec = {'name': 'df', 'output': {'width': 160, 'height': 90, 'fps_num': 30000, 'fps_den': 1001}, 'media': {'dir': D},
                'podcast': {'speakers': [{'name': 'S%d' % i, 'camera': x, 'camera_offset_s': 0} for i, x in enumerate(cls.names)]},
                'deliver': {'project': {'targets': ['fcp'], 'sequence_name': 'df', 'markers': False}}}
        wr(os.path.join(cls.proj, 'project.json'), json.dumps(spec, ensure_ascii=False))
        wr(os.path.join(cls.proj, 'speaker_switch', 'cutlist_final.json'), json.dumps({'start_s': 0, 'markers': [], 'clips': [{'id': 1, 'source': cls.names[1], 'src_s': 0.0, 'frames': 30}], 'audio_pieces': [{'src_s': 0.0, 'frames': 30}]}))
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'core', 'export_fcpxml.py'), '--project', cls.proj], capture_output=True, encoding='utf-8', errors='replace')
        assert r.returncode == 0, r.stdout[-1500:] + r.stderr[-1500:]
        cls.fcpx = os.path.join(cls.proj, 'exports', 'df.fcpxml')

    def starts(self):
        root = ET.parse(self.fcpx).getroot()
        return {os.path.basename(unquote(a.find('media-rep').get('src'))): H.tsec(a.get('start')) for a in root.iter('asset')}

    def test_asset_start(self):
        st = self.starts()
        for name, (n, d, sep, t, frames) in zip(self.names, self.CASES):
            self.assertEqual(st[name], self.F(frames * d, n), '%s %d/%d %s' % (name, n, d, t))

    def test_otio_start(self):
        """達文西用的 OTIO：影片 start_time（素材幀率）＝丟幀算法的格數（以前當非丟幀，每小時差 3.6 秒）"""
        import json
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(os.path.dirname(common.__file__), 'export_otio.py'), '--project', self.proj, '--out', os.path.join(self.proj, 'exports', 'df.otio')], capture_output=True, encoding='utf-8', errors='replace')
        self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1500:])
        with open(os.path.join(self.proj, 'exports', 'df.otio'), encoding='utf-8') as fh: tl = json.load(fh)
        got = {os.path.basename(unquote(c['media_references']['DEFAULT_MEDIA']['target_url'])): c['source_range']['start_time']['value'] for t in tl['tracks']['children'] for c in t['children'] if c['OTIO_SCHEMA'] == 'Clip.2'}
        self.assertEqual(got, {n: c[4] for n, c in zip(self.names, self.CASES)})

    def test_reel_xml_start(self):
        """短片 XML 的素材起點（reel_xml.info）同一套算法"""
        import json, re
        with open(os.path.join(os.path.dirname(common.__file__), 'reel_xml.py'), encoding='utf-8') as fh: src = fh.read()
        g = {'os': os, 'json': json, 're': re, 'subprocess': subprocess, 'common': common, 'Fraction': Fraction, 'NUM': 30000, 'DEN': 1001, '_pc': {}, 'IMG_EXT': ('.png',), 'FP': common.load_tools().get('ffprobe', 'ffprobe')}
        exec(re.search(r'^def info\(path\):\n(?:[ \t].*\n|\n)+', src, re.M).group(0), g)
        for n, c in zip(self.names, self.CASES): self.assertEqual((g['info'](os.path.join(D, n))['tc0'], g['info'](os.path.join(D, n))['tcf']), (c[4], c[4]), n)

    def test_checker(self):
        r = H.check_fcpxml(self.fcpx); self.assertNotIn('start_tc', codes(r), r.issues)
        good = self.starts()['tc1.mov']; old = self.F(108000 * 1001, 30000)                    # 舊算法：01:00:00;00 當非丟幀
        f = lambda x: '%d/%ds' % (x.numerator, x.denominator)
        x = rd(self.fcpx); self.assertIn('start="%s"' % f(good), x)
        bad = wr(os.path.join(D, 'df_old.fcpxml'), x.replace('start="%s"' % f(good), 'start="%s"' % f(old)))
        self.assertIn('start_tc', codes(H.check_fcpxml(bad)))


class PremiereScale(unittest.TestCase):
    """T9（77-4）：Premiere XML 尺寸不同的機位寫 Scale（等比放進序列）＋<file> 宣告實際寬高；和序列同尺寸的機位不加。"""
    CASES = [('same', 640, 360, None), ('half', 320, 180, 200.0), ('big', 1280, 720, 50.0), ('tall', 360, 640, 56.25)]

    def test_scale_and_size(self):
        import json
        proj = os.path.join(D, '尺寸 專案'); os.makedirs(proj)
        for name, w, h, _ in self.CASES:
            mk('sz_%s.mp4' % name, '-f', 'lavfi', '-i', 'testsrc=size=%dx%d:rate=30:duration=2' % (w, h), '-c:v', 'libx264', '-pix_fmt', 'yuv420p')
        spec = {'name': 'sz', 'output': {'width': 640, 'height': 360, 'fps_num': 30, 'fps_den': 1}, 'media': {'dir': D},
                'podcast': {'speakers': [{'name': n, 'camera': 'sz_%s.mp4' % n, 'camera_offset_s': 0} for n, *_ in self.CASES]}}
        wr(os.path.join(proj, 'project.json'), json.dumps(spec, ensure_ascii=False))
        cl = wr(os.path.join(proj, 'cut.json'), json.dumps({'start_s': 0, 'markers': [], 'clips': [{'id': 1, 'source': 'sz_same.mp4', 'src_s': 0.0, 'frames': 30}], 'audio_pieces': []}))
        out = os.path.join(proj, 'pr.xml')
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'core', 'export_pr_stack.py'), '--project', proj, '--cutlist', cl, '--out', out],
                           capture_output=True, encoding='utf-8', errors='replace')
        self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1500:])
        got = {}
        for ci in ET.parse(out).getroot().iter('clipitem'):
            fe = ci.find('file'); sc = [p.findtext('value') for p in ci.iter('parameter') if p.findtext('parameterid') == 'scale']
            sm = fe.find('media/video/samplecharacteristics')
            got[ci.findtext('name')] = (int(sm.findtext('width')), int(sm.findtext('height')), float(sc[0]) if sc else None)
        for name, w, h, sc in self.CASES: self.assertEqual(got['sz_' + name], (w, h, sc), name)
        self.assertTrue(H.check_premiere(out).ok)


class Premiere(unittest.TestCase):
    def test_good(self): r = H.check_premiere(premiere('pr_good.xml')); self.assertTrue(r.ok, r.issues)
    def test_missing(self): self.assertEqual(codes(H.check_premiere(premiere('pr_miss.xml', path=os.path.join(D, '沒有 這個.mp4')))), ['missing'])
    def test_fps(self):                            # 幀率不同只提醒、不擋
        r = H.check_premiere(premiere('pr_fps.xml', tb=24, ntsc='TRUE', fdur=95))
        self.assertTrue(r.ok); self.assertEqual([i['code'] for i in r.issues if i['level'] == 'warn'], ['fps'])
    def test_range(self): self.assertIn('clip_range', codes(H.check_premiere(premiere('pr_range.xml', out=200, fdur=240))))


class RunAndOpen(unittest.TestCase):
    def intercept(self, fcp_app):
        calls, real = [], subprocess.run
        def fake(cmd, *a, **k):
            if cmd and cmd[0] == 'open':
                calls.append(list(cmd)); return subprocess.CompletedProcess(cmd, 0, '', '')
            return real(cmd, *a, **k)
        self._s = (H.subprocess.run, H.find_fcp, H.fcp_pid); H.subprocess.run = fake; H.find_fcp = lambda: fcp_app; H.fcp_pid = lambda app: 4321   # FCP 開著＝直接送檔
        return calls

    def tearDown(self):
        if hasattr(self, '_s'): H.subprocess.run, H.find_fcp, H.fcp_pid = self._s

    def test_all_pass_opens_multicam(self):
        calls = self.intercept('/Applications/Final Cut Pro.app')
        mc, st, pr = multicam('ok_multicam.fcpxml'), stack('ok.fcpxml'), premiere('ok.xml')
        res = H.run([st, mc, pr], open_fcp=True)
        self.assertTrue(res['ok']); self.assertEqual(calls, [['open', '-a', '/Applications/Final Cut Pro.app', mc]])
        self.assertTrue(res['open']['done']); self.assertIs(res['open']['cold'], False); self.assertNotIn('wait', res['open'])

    def test_multicam_bad_stack_ok_falls_back(self):
        calls = self.intercept('/Applications/Final Cut Pro.app')
        mc, st = multicam('bad_multicam.fcpxml', mc_dur='9s'), stack('ok2.fcpxml')
        res = H.run([st, mc], open_fcp=True)
        self.assertTrue(res['ok'])                                    # 疊軌版能用＝不擋
        self.assertTrue(any('疊軌版' in n and 'ok2.fcpxml' in n for n in res['notes']))
        self.assertEqual(calls, [['open', '-a', '/Applications/Final Cut Pro.app', st]])

    def test_block_no_open(self):
        calls = self.intercept('/Applications/Final Cut Pro.app')
        bad = stack('bad_tc.fcpxml', start='3600s', clip_start='3600s')
        res = H.run([bad, premiere('ok3.xml')], open_fcp=True)
        self.assertFalse(res['ok']); self.assertEqual(calls, []); self.assertIsNone(res['open'])
        self.assertIn('沒過', res['summary'])

    def test_no_fcp_only_location(self):
        calls = self.intercept(None)
        st = stack('ok4.fcpxml')
        res = H.run([st], open_fcp=True)
        self.assertEqual(calls, []); self.assertEqual(res['open'], {'app': None, 'file': st, 'done': False, 'error': ''})

    def test_no_open_without_flag(self):
        calls = self.intercept('/Applications/Final Cut Pro.app')
        H.run([stack('ok5.fcpxml')]); self.assertEqual(calls, [])


class ColdStart(unittest.TestCase):
    """FCP 沒開時的送檔順序：open -a <FCP>（不帶檔）→ 等主視窗出現並穩定 → open -a <FCP> <檔>。時鐘、程序、視窗都是假的，不會真的開 App。"""
    APP = '/Applications/Final Cut Pro.app'

    def fake(self, pids, wins):
        """pids(t)／wins(t)：開 App 之後第 t 秒的程序 pid（None＝沒有）與視窗清單（None＝讀不到）。回 (open 呼叫紀錄 [(秒, 參數)], 說了什麼)。"""
        calls, said, real = [], [], subprocess.run
        self.clock = 0.0; self.t_open = None
        def run(cmd, *a, **k):
            if cmd and cmd[0] == 'open':
                calls.append((round(self.clock, 1), list(cmd)))
                if self.t_open is None: self.t_open = self.clock
                return subprocess.CompletedProcess(cmd, 0, '', '')
            return real(cmd, *a, **k)
        def sleep(s): self.clock += s
        rel = lambda: self.clock - self.t_open
        self._s = (H.subprocess.run, H.find_fcp, H.fcp_pid, H.fcp_windows, H._sleep, H._now)
        H.subprocess.run = run; H.find_fcp = lambda: self.APP; H._sleep = sleep; H._now = lambda: self.clock
        H.fcp_pid = lambda app: None if self.t_open is None else pids(rel())
        H.fcp_windows = lambda pid: wins(rel())
        return calls, said

    def tearDown(self):
        if hasattr(self, '_s'): H.subprocess.run, H.find_fcp, H.fcp_pid, H.fcp_windows, H._sleep, H._now = self._s

    def test_waits_for_main_window(self):
        # 1 秒後程序出現、4 秒前只有啟動畫面（小視窗）、4 秒起主視窗 → 主視窗撐過 FCP_SETTLE_S 才送檔
        calls, said = self.fake(lambda t: 77 if t >= 1 else None, lambda t: [(1440, 900)] if t >= 4 else [(640, 400)] if t >= 2 else [])
        mc = multicam('cold_multicam.fcpxml')
        res = H.run([mc], open_fcp=True, say=said.append)
        self.assertEqual([c for _t, c in calls], [['open', '-a', self.APP], ['open', '-a', self.APP, mc]])      # 先開 App（不帶檔），再送檔
        self.assertGreaterEqual(calls[1][0], 4 + H.FCP_SETTLE_S); self.assertLess(calls[1][0], 4 + H.FCP_SETTLE_S + 2)
        o = res['open']; self.assertTrue(o['done']); self.assertIs(o['cold'], True); self.assertEqual(o['wait'], 'ready'); self.assertEqual(o['wait_s'], calls[1][0])
        self.assertEqual(len(said), 1); self.assertIn('Final Cut Pro 沒開', said[0])

    def test_main_window_flicker_restarts_settle(self):
        # 大視窗只閃一下（3～4 秒）又消失，8 秒才真的出來 → 從 8 秒重新算
        calls, _ = self.fake(lambda t: 77, lambda t: [(1440, 900)] if (3 <= t < 4 or t >= 8) else [(640, 400)])
        res = H.run([stack('cold_flick.fcpxml')], open_fcp=True)
        self.assertGreaterEqual(calls[1][0], 8 + H.FCP_SETTLE_S); self.assertEqual(res['open']['wait'], 'ready')

    def test_quit_during_launch_does_not_send(self):
        # FCP 開了 3 秒就不見（自己當掉）→ 不送檔（送了只會再開一次、重演），檢查結果仍是通過
        calls, _ = self.fake(lambda t: 77 if t < 3 else None, lambda t: [(640, 400)])
        st = stack('cold_quit.fcpxml')
        res = H.run([st], open_fcp=True)
        self.assertEqual([c for _t, c in calls], [['open', '-a', self.APP]])
        o = res['open']; self.assertFalse(o['done']); self.assertEqual((o['ek'], o['wait'], o['app'], o['file']), ('openQuit', 'quit', self.APP, st)); self.assertTrue(o['error'])
        self.assertTrue(res['ok'])
        import contextlib, io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf): H.show(res)
        self.assertIn('開啟後自己結束了', buf.getvalue()); self.assertIn('DiagnosticReports', buf.getvalue())

    def test_one_missed_ps_is_not_quit(self):
        # ps 漏看一次（2 秒那一下）不算結束
        calls, _ = self.fake(lambda t: None if 2 <= t < 2.5 else 77, lambda t: [(1440, 900)] if t >= 1 else [])
        res = H.run([stack('cold_miss.fcpxml')], open_fcp=True)
        self.assertEqual(res['open']['wait'], 'ready'); self.assertEqual(len(calls), 2)

    def test_never_appears_times_out_then_sends(self):
        # 程序一直沒出現：等到上限照舊送檔（不比以前差）
        calls, _ = self.fake(lambda t: None, lambda t: [])
        st = stack('cold_to.fcpxml')
        res = H.run([st], open_fcp=True)
        self.assertEqual([c for _t, c in calls], [['open', '-a', self.APP], ['open', '-a', self.APP, st]])
        self.assertGreaterEqual(calls[1][0], H.FCP_WAIT_S); self.assertLess(calls[1][0], H.FCP_WAIT_S + 2); self.assertEqual(res['open']['wait'], 'timeout'); self.assertTrue(res['open']['done'])

    def test_only_splash_times_out_then_sends(self):
        calls, _ = self.fake(lambda t: 77, lambda t: [(640, 400)])
        res = H.run([stack('cold_splash.fcpxml')], open_fcp=True)
        self.assertEqual(res['open']['wait'], 'timeout'); self.assertEqual(len(calls), 2)

    def test_blind_waits_fixed_time(self):
        # 讀不到視窗（osascript 不能用）：程序出現後固定等 FCP_BLIND_S
        calls, _ = self.fake(lambda t: 77 if t >= 2 else None, lambda t: None)
        res = H.run([stack('cold_blind.fcpxml')], open_fcp=True)
        self.assertEqual(res['open']['wait'], 'blind'); self.assertGreaterEqual(calls[1][0], 2 + H.FCP_BLIND_S); self.assertLess(calls[1][0], 2 + H.FCP_BLIND_S + 2)

    def test_launch_command_fails(self):
        calls, real = [], subprocess.run
        def run(cmd, *a, **k):
            if cmd and cmd[0] == 'open': calls.append(list(cmd)); return subprocess.CompletedProcess(cmd, 1, '', 'LSOpenURLsWithRole() failed')
            return real(cmd, *a, **k)
        self._s = (H.subprocess.run, H.find_fcp, H.fcp_pid, H.fcp_windows, H._sleep, H._now)
        H.subprocess.run = run; H.find_fcp = lambda: self.APP; H.fcp_pid = lambda app: None
        res = H.run([stack('cold_fail.fcpxml')], open_fcp=True)
        self.assertEqual(calls, [['open', '-a', self.APP]]); self.assertFalse(res['open']['done']); self.assertIn('LSOpenURLs', res['open']['error']); self.assertNotIn('ek', res['open'])

    def test_fcp_pid_reads_ps(self):
        # ps 的 comm＝執行檔完整路徑（App 名有空白）；別的 App、同名開頭的別的資料夾都不算
        self.tearDown(); real = subprocess.run
        out = '  501 /Applications/Final Cut Pro Trial.app/Contents/MacOS/Final Cut Pro Trial\n 4321 /Applications/Final Cut Pro.app/Contents/MacOS/Final Cut Pro\n   77 /System/Library/CoreServices/Finder.app/Contents/MacOS/Finder\n'
        def run(cmd, *a, **k): return subprocess.CompletedProcess(cmd, 0, out, '') if cmd[0] == 'ps' else real(cmd, *a, **k)
        s0 = H.subprocess.run; H.subprocess.run = run
        try:
            self.assertEqual(H.fcp_pid('/Applications/Final Cut Pro.app'), 4321); self.assertEqual(H.fcp_pid('/Applications/Final Cut Pro.app/'), 4321)
            self.assertEqual(H.fcp_pid('/Applications/Final Cut Pro Trial.app'), 501); self.assertIsNone(H.fcp_pid('/Applications/Final Cut.app'))
        finally: H.subprocess.run = s0

    @MACONLY
    def test_fcp_windows_real_call(self):
        # 真的問視窗伺服器一次（不存在的 pid）：回空清單而不是 None＝這台 Mac 的 osascript／CGWindowList 路徑可用，也沒有送 Apple Event 給任何 App
        self.tearDown()
        self.assertEqual(H.fcp_windows(2 ** 22 + 12345), [])


class F5Paths(unittest.TestCase):
    """F5（2026-11-25）：FCP「素材全部離線」——路徑寫法和磁碟上不同（NFC／NFD）、Windows 路徑、符號連結、相對路徑。"""
    def nfd_copy(self):
        import unicodedata
        d = os.path.join(D, unicodedata.normalize('NFD', 'Café ガギ 外接'))
        os.makedirs(d, exist_ok=True)
        dst = os.path.join(d, 'x 相機.mp4')
        if not os.path.exists(dst): shutil.copyfile(MP4, dst)
        return d, dst                                              # 磁碟上是 NFD

    @MACONLY
    def test_canon_nfc_to_disk_form(self):
        import unicodedata
        d, dst = self.nfd_copy()
        nfc = os.path.join(os.path.dirname(d), unicodedata.normalize('NFC', os.path.basename(d)), 'x 相機.mp4')
        self.assertTrue(os.path.isfile(nfc))                       # APFS 找得到（所以舊的檢查會過）
        c = common.canon_media_path(nfc)
        self.assertEqual(c, os.path.realpath(dst)); self.assertIsNone(H.name_form_issue(c))
        self.assertEqual(H.name_form_issue(nfc), unicodedata.normalize('NFC', os.path.basename(d)))

    @MACONLY
    def test_name_form_blocked_by_check(self):
        import unicodedata
        d, dst = self.nfd_copy()
        nfc = os.path.join(os.path.dirname(d), unicodedata.normalize('NFC', os.path.basename(d)), 'x 相機.mp4')
        r = H.check_fcpxml(stack('nfc_form.fcpxml', src=url(nfc)))
        self.assertEqual(codes(r), ['name_form']); self.assertIn('重新輸出', r.issues[0]['fix'])
        self.assertTrue(H.check_fcpxml(stack('nfd_form.fcpxml', src=url(dst))).ok)

    @MACONLY
    def test_symlink_and_relative_resolved(self):
        ln = os.path.join(D, '連結 資料夾'); 
        if not os.path.islink(ln): os.symlink(os.path.dirname(MP4), ln)
        self.assertEqual(common.canon_media_path(os.path.join(ln, '相機 A.mp4')), os.path.realpath(MP4))
        old = os.getcwd(); os.chdir(D)
        try: self.assertEqual(common.canon_media_path('相機 A.mp4'), os.path.realpath(MP4))
        finally: os.chdir(old)
        self.assertEqual(common.canon_media_path(os.path.join(D, '不存在.mp4')), os.path.join(D, '不存在.mp4'))   # 不存在＝原樣

    @MACONLY
    def test_windows_path_blocked(self):
        r = H.check_fcpxml(stack('win.fcpxml', src='file:///C:/Users/a/%E7%B4%A0%E6%9D%90/a.mp4'))
        self.assertEqual(codes(r), ['win_path']); self.assertIn('Mac', r.issues[0]['fix'])

    def test_exporters_use_canon(self):                            # 四個交棒檔的 url() 都過 canon_media_path
        for f in ('export_fcpxml.py', 'export_otio.py', 'export_pr_stack.py', 'reel_xml.py'):
            self.assertIn('canon_media_path', rd(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'core', f)), f)

    def test_encoding_matrix(self):                               # URL 編碼：空白／中文／全形／# ? % & + ' ~ 逐一還原得回原路徑且符合 RFC 3986
        from urllib.parse import unquote
        for nm in ('a b', '小安預錄', '（Ａ）＃１！？％＆', "a#b?c%d&e+f'g~h", 'Café'):
            p = os.path.join(D, nm, 'x.mp4'); u = url(p)
            self.assertTrue(H.URL_OK.match(u[7:]), u); self.assertEqual(unquote(u[7:]), fwd(p))


class FallbackSingle(unittest.TestCase):
    """多機位版失敗／檢查沒過 → 同時產疊軌版當退路（export_handoff）。用假的 export_fcpxml 控制成敗。"""
    def run_handoff(self, mc_mode):
        import json
        root = os.path.join(D, 'fb_' + mc_mode); core = os.path.join(root, 'core'); proj = os.path.join(root, 'p')
        shutil.rmtree(root, ignore_errors=True); shutil.copytree(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'core'), core, ignore=shutil.ignore_patterns('__pycache__')); shutil.copytree(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'locales'), os.path.join(root, 'locales'))
        os.makedirs(os.path.join(proj, 'speaker_switch')); os.makedirs(os.path.join(proj, 'exports'))
        wr(os.path.join(proj, 'speaker_switch', 'cutlist_final.json'), '{}')
        wr(os.path.join(proj, 'project.json'), json.dumps({'name': 'p', 'deliver': {'project': {'targets': ['fcp_mc']}}}))
        good, badmc = stack('fb_stack_src.fcpxml'), multicam('fb_mc_src.fcpxml', mc_dur='9s')
        wr(os.path.join(core, 'export_fcpxml.py'), (
            "import shutil, sys\nproj = sys.argv[sys.argv.index('--project') + 1]\n"
            "if '--multicam' in sys.argv:\n    MODE = %r\n    if MODE == 'fail': sys.exit('多機位版：假的失敗原因')\n    shutil.copyfile(%r, proj + '/exports/p_multicam.fcpxml')\n"
            "else: shutil.copyfile(%r, proj + '/exports/p.fcpxml')\n") % (mc_mode, badmc, good))
        env = dict(os.environ); env.pop('PYTHONPATH', None)
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(core, 'export_handoff.py'), '--project', proj], capture_output=True, encoding='utf-8', errors='replace', cwd=root, env=env)
        return r, proj

    def test_mc_generation_fails(self):
        r, proj = self.run_handoff('fail')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(os.path.isfile(os.path.join(proj, 'exports', 'p.fcpxml')))
        self.assertIn('疊軌版', r.stdout); self.assertIn('假的失敗原因', r.stdout + r.stderr)

    def test_mc_check_fails(self):
        r, proj = self.run_handoff('bad')                          # 多機位版做得出來但超出素材範圍（檢查擋下）
        self.assertTrue(os.path.isfile(os.path.join(proj, 'exports', 'p.fcpxml')), r.stdout + r.stderr)
        self.assertIn('疊軌版', r.stdout); self.assertEqual(r.returncode, 0, r.stdout)


class MixTail(unittest.TestCase):
    """疊軌版主音訊片段不可伸到素材外（2026-12-04）：剪輯清單比主音訊長時收在素材尾（同攝影機片段），沒超出＝不變。真的跑 export_fcpxml。"""
    def export(self, tag, wav, frames=90):
        import json, re
        proj = os.path.join(D, 'mix_' + tag); shutil.rmtree(proj, ignore_errors=True); os.makedirs(os.path.join(proj, 'speaker_switch'))
        wr(os.path.join(proj, 'project.json'), json.dumps({'name': 'p', 'output': {'width': 320, 'height': 180, 'fps_num': 30, 'fps_den': 1}, 'media': {'dir': D},
            'podcast': {'speakers': [{'name': '甲', 'camera': os.path.basename(MP4), 'camera_offset_s': 0.0}], 'main_audio': {'file': wav, 'offset_s': 0.0}},
            'deliver': {'project': {'targets': ['fcp'], 'track_order': ['甲'], 'sequence_name': 'p', 'markers': False}}}, ensure_ascii=False))
        wr(os.path.join(proj, 'speaker_switch', 'cutlist_final.json'), json.dumps({'start_s': 0.0, 'clips': [{'id': 1, 'source': os.path.basename(MP4), 'src_s': 0.0, 'frames': frames}], 'audio_pieces': [{'src_s': 0.0, 'frames': frames}], 'markers': []}))
        env = dict(os.environ); env.pop('PYTHONPATH', None); root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(root, 'core', 'export_fcpxml.py'), '--project', proj], capture_output=True, encoding='utf-8', errors='replace', cwd=root, env=env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        out = os.path.join(proj, 'exports', 'p.fcpxml')
        return r.stdout, re.findall(r'<asset-clip [^>]*lane="-1"[^>]*>', rd(out)), out

    def test_mix_shorter_than_cutlist_is_clamped(self):
        short = mk('短 混音.wav', '-f', 'lavfi', '-i', 'sine=frequency=440:duration=2:sample_rate=48000', '-ac', '2')
        said, clips, out = self.export('short', short)
        self.assertEqual(len(clips), 1); self.assertIn('start="0s" duration="2s"', clips[0])      # 3 秒的清單、2 秒的主音訊 → 片段 2 秒
        self.assertIn('主音訊結尾 30 幀超出素材', said)
        self.assertTrue(H.check_fcpxml(out).ok, H.check_fcpxml(out).issues)

    def test_mix_long_enough_unchanged(self):
        said, clips, out = self.export('ok', WAV)
        self.assertEqual(len(clips), 1); self.assertIn('start="0s" duration="3s"', clips[0]); self.assertNotIn('主音訊結尾', said)
        self.assertTrue(H.check_fcpxml(out).ok)


class BwfSync(unittest.TestCase):
    """示範專案（2026-12-10 fcpmc）：REAPER 輸出的主混音 WAV 帶 BWF 時間戳（bext time_reference），Final Cut 照它當素材起點；
    以前 asset start 一律寫 0 → FCP 裡聲音跟畫面錯開 5 秒（一般版、多機位版都是）。真的跑 export_fcpxml（兩版），逐項解回時間：
    每台攝影機 asset duration＝自己的實際長度；多機位每個角度的開頭＝對時結果；每段畫面／聲音回推的錄音機秒＝剪輯清單；主音訊 start 含時間戳；交棒檢查過、舊寫法擋下。"""
    CAMS = [('甲', 'bw_A.mp4', 6, 1.0), ('乙', 'bw_B.mp4', 5, 0.5), ('丙', 'bw_C.mp4', 4, -0.4)]   # (講話者, 檔, 秒數, 偏移：攝影機秒＝錄音機秒＋偏移)
    CUT = [('bw_A.mp4', 0.5), ('bw_B.mp4', 1.5), ('bw_C.mp4', 2.5)]                                    # 每段 1 秒（30 格）
    TREF, SR = 228681, 44100

    @classmethod
    def setUpClass(cls):
        import json
        for _, f, sec, _ in cls.CAMS:
            mk(f, '-f', 'lavfi', '-i', 'testsrc=size=320x180:rate=30:duration=%d' % sec, '-f', 'lavfi', '-i', 'sine=frequency=300:duration=%d:sample_rate=48000' % sec, '-ac', '2',
               '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest')
        cls.wav = mk('BWF 混音.wav', '-f', 'lavfi', '-i', 'sine=frequency=500:duration=6:sample_rate=%d' % cls.SR, '-ac', '2', '-c:a', 'pcm_s24le', '-write_bext', '1', '-metadata', 'time_reference=%d' % cls.TREF)
        assert common.bwf_start(cls.wav) == Fraction(cls.TREF, cls.SR), common.wav_meta(cls.wav)
        cls.proj = os.path.join(D, 'bwf_proj'); shutil.rmtree(cls.proj, ignore_errors=True); os.makedirs(os.path.join(cls.proj, 'speaker_switch'))
        wr(os.path.join(cls.proj, 'project.json'), json.dumps({'name': 'p', 'output': {'width': 320, 'height': 180, 'fps_num': 30, 'fps_den': 1}, 'media': {'dir': D},
            'podcast': {'speakers': [{'name': n, 'camera': f, 'camera_offset_s': o} for n, f, _, o in cls.CAMS], 'main_audio': {'file': cls.wav, 'offset_s': 0.0}},
            'deliver': {'project': {'targets': ['fcp'], 'track_order': [n for n, *_ in cls.CAMS], 'sequence_name': 'p', 'markers': False}}}, ensure_ascii=False))
        wr(os.path.join(cls.proj, 'speaker_switch', 'cutlist_final.json'), json.dumps({'start_s': 0.5, 'markers': [], 'audio_pieces': [{'src_s': 0.5, 'frames': 90}],
            'clips': [{'id': i, 'source': f, 'src_s': t, 'frames': 30} for i, (f, t) in enumerate(cls.CUT, 1)]}))
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); env = dict(os.environ); env.pop('PYTHONPATH', None); cls.out = {}
        for tag, extra in (('stack', []), ('mc', ['--multicam'])):
            r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(root, 'core', 'export_fcpxml.py'), '--project', cls.proj] + extra, capture_output=True, encoding='utf-8', errors='replace', cwd=root, env=env)
            assert r.returncode == 0, r.stdout + r.stderr
            cls.out[tag] = os.path.join(cls.proj, 'exports', 'p_multicam.fcpxml' if extra else 'p.fcpxml')

    def parse(self, tag):
        import xml.etree.ElementTree as ET
        root = ET.parse(self.out[tag]).getroot(); q = H.tsec
        A = {a.get('id'): {'name': a.get('name'), 'start': q(a.get('start')), 'dur': q(a.get('duration'))} for a in root.iter('asset')}
        return root, A, q

    def test_assets_own_length_and_bwf_start(self):
        for tag in ('stack', 'mc'):
            _, A, _ = self.parse(tag); by = {a['name']: a for a in A.values()}
            for _, f, sec, _ in self.CAMS:
                self.assertEqual((by[f[:-4]]['start'], by[f[:-4]]['dur']), (0, sec), '%s：%s 的長度要是自己的 %d 秒' % (tag, f, sec))
            self.assertEqual(by['BWF 混音']['start'], Fraction(self.TREF, self.SR), tag)

    def rec_of(self, A, ref, src_t, cam_off):
        """素材秒 → 錄音機秒（攝影機：減偏移；主音訊：減 BWF 起點）"""
        return src_t - A[ref]['start'] - common.sec_q(cam_off)

    def test_stack_clips_map_to_cutlist(self):
        root, A, q = self.parse('stack'); off = {f[:-4]: o for _, f, _, o in self.CAMS}; got = []
        for c in root.iter('asset-clip'):
            if c.get('lane') is None: continue
            nm = A[c.get('ref')]['name']; seq = q(c.get('offset'))
            rec = self.rec_of(A, c.get('ref'), q(c.get('start')), off.get(nm, 0))
            self.assertLessEqual(abs(rec - (seq + Fraction(1, 2))), Fraction(1, 60), '%s lane %s：序列 %s 秒應＝錄音機 %s 秒' % (nm, c.get('lane'), seq, seq + Fraction(1, 2)))
            if c.get('enabled', '1') == '1' and c.get('lane') != '-1': got.append(nm)
        self.assertEqual(got, [f[:-4] for f, _ in self.CUT])

    def test_multicam_angles_and_clips_map_to_cutlist(self):
        root, A, q = self.parse('mc'); off = {f[:-4]: o for _, f, _, o in self.CAMS}
        ang = {}
        for g in root.iter('mc-angle'):
            c = g.find('asset-clip'); nm = A[c.get('ref')]['name']
            ang[g.get('angleID')] = (c.get('ref'), q(c.get('offset')), q(c.get('start')), nm)
        heads = {nm: -common.sec_q(off.get(nm, 0)) for *_, nm in ang.values()}; O = min(0, *heads.values())
        for ref, mo, st, nm in ang.values():                            # 角度開頭（多機位時間）＝那台開機的錄音機秒－最早開機的
            self.assertEqual(mo, common.frames_to_sec(common.sec_to_frames(heads[nm] - O, (30, 1)), (30, 1)), nm)
            self.assertEqual(st, A[ref]['start'], nm)
        mcs = list(root.iter('mc-clip')); self.assertEqual(len(mcs), len(self.CUT))
        for m, (f, t) in zip(mcs, self.CUT):
            for s in m.findall('mc-source'):
                ref, mo, st, nm = ang[s.get('angleID')]
                rec = self.rec_of(A, ref, q(m.get('start')) - mo + st, off.get(nm, 0))
                self.assertLessEqual(abs(rec - common.sec_q(t)), Fraction(1, 60), '%s 的 %s：錄音機 %s 秒應＝%s' % (f, nm, float(rec), t))
                if s.get('srcEnable') == 'video': self.assertEqual(nm, f[:-4])

    def test_handoff_check_passes_new_and_blocks_old(self):
        for tag in ('stack', 'mc'):
            r = H.check_fcpxml(self.out[tag]); self.assertTrue(r.ok, r.issues)
            old = wr(self.out[tag] + '.old.fcpxml', rd(self.out[tag]).replace('start="%s"' % common.frac_str(Fraction(self.TREF, self.SR)), 'start="0s"'))
            r = H.check_fcpxml(old); self.assertFalse(r.ok); self.assertIn('start_bwf', [i.get('k') for i in r.issues])


class Trans(unittest.TestCase):
    def test_issue_keys_translatable(self):
        """輸出視窗照 k＋a 翻成介面語言：k 是字串、三語都有 export.hc.<k>.m／.f、繁中套參數後＝原文。"""
        import json
        zh = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'locales', 'zh-TW.json'), encoding='utf-8'))
        rep = H.Report('/x/a.xml', 'premiere')
        code, msg, fix, a = H.path_issue('/Volumes/沒接的碟_kx/a.mp4', None)
        rep.add('error', code, msg, fix, 'a.mp4', a=a)
        i = rep.issues[0]; self.assertEqual(i['k'], 'unmounted')
        fill = lambda t: __import__('re').sub(r'\{(\w+)\}', lambda m: str(i['a'].get(m.group(1), m.group(0))), t)
        self.assertEqual((fill(zh['export.hc.unmounted.m']), fill(zh['export.hc.unmounted.f'])), (msg, fix))

    def test_open_fail_codes_translatable(self):
        """送不進 Final Cut 的代碼（open.ek）三語都有字串、都帶檔名 {f}；輸出視窗照代碼顯示。"""
        import json
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for lang in ('zh-TW', 'en', 'ja'):
            with open(os.path.join(root, 'locales', lang + '.json'), encoding='utf-8') as fh: self.assertIn('{f}', json.load(fh)['export.hc.openQuit'], lang)
        self.assertIn("hcHas(o.ek) ? hcx(o.ek, { f })", rd(os.path.join(root, 'desktop', 'export.html')))


if __name__ == '__main__':
    unittest.main(verbosity=1)
