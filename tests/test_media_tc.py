"""驗證相機原生時間碼讀取 common.media_tc（W8／盤點 3.5）與 Premiere XML 的 <file><timecode>。
python -I -X utf8 tests/test_media_tc.py
  1. tc_parse：非丟幀／丟幀（29.97 每分鐘扣 2 格、逢 10 分不扣）、格式不對回 None
  2. Sony NonRealTimeMeta LtcChange value（FF SS MM HH，BCD）解碼；真實樣本 16091622＝22:16:09:16
  3. media_tc 三種來源：QuickTime tmcd（.mov）、旁邊的 <檔名>M01.XML、檔內嵌 NonRealTimeMeta（nrtm）；沒有 TC 回 None
  4. tc_seconds：23.976 用 24 計數 → ×1001/1000
  5. export_pr_stack：每台機位 <file> 帶 <timecode>（字串、frame、NDF），FCPXML 不受影響（asset start 仍只認 tmcd，見 handoff_check）
  6. 真實 Sony 素材（有的話才跑，只讀；預設 ~/Developer/test_media/小安預錄_10min）：原檔＝rtmd 標籤、檔內 nrtm 兩種讀法一致；-c copy 片段＝tmcd 等於 _cut_info 的新時間碼"""
import glob, json, os, re, shutil, subprocess, sys, tempfile, unittest
from fractions import Fraction
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import common as C

FF = C.load_tools().get('ffmpeg', 'ffmpeg')
NRTM = '''<?xml version="1.0" encoding="UTF-8"?>
<NonRealTimeMeta xmlns="urn:schemas-professionalDisc:nonRealTimeMeta:ver.2.20" lastUpdate="2026-08-21T16:42:40+08:00">
\t<Duration value="23520"/>
\t<LtcChangeTable tcFps="24" halfStep="false">
\t\t<LtcChange frameCount="0" value="%s" status="increment"/>
\t\t<LtcChange frameCount="23519" value="15293222" status="end"/>
\t</LtcChangeTable>
\t<VideoFormat><VideoFrame videoCodec="HEVC_3840_2160_M42210P@L5HT" captureFps="23.98p" formatFps="23.98p"/></VideoFormat>
\t<Device manufacturer="Sony" modelName="ILME-FX3" serialNo="0"/>
</NonRealTimeMeta>'''


def mk(path, extra=()):
    subprocess.run([FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=gray:s=64x36:r=24000/1001:d=1', '-c:v', 'libx264', '-pix_fmt', 'yuv420p'] + list(extra) + [path], check=True)


class TC(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.d = tempfile.mkdtemp(prefix='w8_tc_')
    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.d, ignore_errors=True)

    def test_parse(self):
        self.assertEqual(C.tc_parse('01:00:00:00', 24), 86400)
        self.assertEqual(C.tc_parse('22:16:09:16', 24), ((22 * 60 + 16) * 60 + 9) * 24 + 16)
        self.assertEqual(C.tc_parse('00:01:00;02', 30), 1800)          # 丟幀：00:01:00;00、;01 不存在，;02＝第 1800 格
        self.assertEqual(C.tc_parse('00:10:00;00', 30), 17982)         # 10 分鐘＝17982 格
        self.assertIsNone(C.tc_parse('00:00:00:30', 30))
        self.assertIsNone(C.tc_parse('abc', 24))

    def test_ltc_value(self):
        self.assertEqual(C._ltc_value('16091622'), ('22:16:09:16', False))
        self.assertEqual(C._ltc_value('12180223'), ('23:02:18:12', False))
        self.assertEqual(C._ltc_value('42000000'), ('00:00:00:02', True))   # frames 位元組 0x40＝丟幀旗標
        self.assertEqual(C._ltc_value('zz'), (None, False))
        self.assertEqual(C._nrtm_tc(NRTM % '16091622'), ('22:16:09:16', 24))

    def test_tmcd(self):
        p = os.path.join(self.d, 'tm.mov'); mk(p, ['-timecode', '01:02:03:04'])
        t = C.media_tc(p)
        self.assertEqual((t['tc'], t['src'], t['tmcd'], t['tb']), ('01:02:03:04', 'tmcd', True, 24))
        self.assertEqual(C.tc_seconds(t), Fraction(((1 * 60 + 2) * 60 + 3) * 24 + 4, 24) * Fraction(1001, 1000))

    def test_sidecar_m01(self):
        p = os.path.join(self.d, 'C0001.MP4'); mk(p)
        self.assertIsNone(C.media_tc(p))
        open(os.path.join(self.d, 'C0001M01.XML'), 'w', encoding='utf-8').write(NRTM % '16565722')
        t = C.media_tc(p)
        self.assertEqual((t['tc'], t['src'], t['tmcd'], t['tb']), ('22:57:56:16', 'm01', False, 24))

    def test_embedded_nrtm(self):
        p = os.path.join(self.d, 'emb.mp4'); mk(p)
        with open(p, 'ab') as h: h.write((NRTM % '12180223').encode('utf-8'))     # 模擬 XAVC 檔尾的 nrtm（mp4 解析不受檔尾多出的位元組影響）
        t = C.media_tc(p)
        self.assertEqual((t['tc'], t['src']), ('23:02:18:12', 'nrtm'))
        self.assertIsNone(C.media_tc(os.path.join(self.d, 'nope.mp4')))

    def test_premiere_xml(self):
        d = os.path.join(self.d, 'proj'); m = os.path.join(d, 'media'); os.makedirs(m); os.makedirs(os.path.join(d, 'speaker_switch'))
        mk(os.path.join(m, 'a.mov'), ['-timecode', '10:00:00:00', '-t', '1'])
        mk(os.path.join(m, 'w.mp4'))
        json.dump({'name': 't', 'output': {'width': 64, 'height': 36, 'fps_num': 24000, 'fps_den': 1001}, 'media': {'dir': m, 'glob': '*'},
                   'podcast': {'speakers': [{'name': 'A', 'camera': 'a.mov', 'camera_offset_s': 0.0}], 'wide': {'camera': 'w.mp4', 'offset_s': 0.0}}},
                  open(os.path.join(d, 'project.json'), 'w', encoding='utf-8'))
        json.dump({'start_s': 0.0, 'clips': [{'id': 1, 'source': 'a.mov', 'in_s': 0.0, 'frames': 12, 'camera': 'A'}, {'id': 2, 'source': 'w.mp4', 'in_s': 0.5, 'frames': 10, 'camera': 'wide'}]},
                  open(os.path.join(d, 'speaker_switch', 'cutlist.json'), 'w', encoding='utf-8'))
        out = os.path.join(d, 'pr.xml')
        r = subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'core', 'export_pr_stack.py'), '--project', d, '--out', out], capture_output=True, text=True, encoding='utf-8', errors='replace')
        self.assertEqual(r.returncode, 0, r.stderr[-600:])
        x = open(out, encoding='utf-8').read()
        f_a = re.search(r'<file id="file-A">.*?</file>', x).group(0)
        self.assertIn('<timecode><rate><timebase>24</timebase><ntsc>TRUE</ntsc></rate><string>10:00:00:00</string><frame>864000</frame><displayformat>NDF</displayformat>', f_a)
        self.assertNotIn('<timecode>', re.search(r'<file id="file-wide">.*?</file>', x).group(0))       # 沒有 TC 的素材不寫
        self.assertIn('<in>0</in><out>12</out>', x)                                                      # in／out 仍從檔頭算
        import handoff_check
        rep = handoff_check.check_premiere(out)
        self.assertTrue(rep.ok, rep.issues)

    def test_jam(self):
        tcs = {'A': Fraction(36000), 'B': Fraction(36000) + Fraction(1, 2), 'W': Fraction(36000) - Fraction(1, 4)}   # B 晚 0.5 秒開機、W 早 0.25 秒
        jam, err, fill = C.tc_jam({'A': 0.0, 'B': -0.5, 'W': None}, tcs)          # B：偏移 −0.5（檔頭＝錄音機 0.5 秒）；W 聲音對不上
        self.assertTrue(jam); self.assertLess(err, 1e-9); self.assertEqual(fill, {'W': 0.25})
        jam, err, fill = C.tc_jam({'A': 0.0, 'B': 0.3, 'W': None}, tcs)           # 聲音說 B 跟 TC 差 0.8 秒 → TC 沒同步，不補
        self.assertFalse(jam); self.assertEqual(fill, {})
        self.assertEqual(C.tc_jam({'A': 0.0, 'B': None}, tcs), (None, None, {}))  # 可靠的不到 2 台
        jam, _, _ = C.tc_jam({'A': 0.0, 'B': -0.5}, {'A': Fraction(86399, 1) + Fraction(3, 4), 'B': Fraction(1, 4)})   # 跨午夜
        self.assertTrue(jam)

    SONY = os.path.expanduser('~/Developer/test_media/小安預錄_10min')   # clip8：原檔（~/Downloads/小安預錄）12/02 已刪，改用 8 分鐘片段

    @unittest.skipUnless(glob.glob(os.path.join(SONY, '*.MP4')), '沒有真實 Sony 素材')
    def test_real_sony(self):
        """原檔＝rtmd 標籤＋檔內 nrtm 兩種讀法一致；-c copy 切出的片段沒有 rtmd／nrtm（切的時候用 -timecode 寫了 tmcd）→ 讀 tmcd，要等於 _cut_info.json 記的新時間碼"""
        ci = os.path.join(self.SONY, '_cut_info.json'); cut = json.load(open(ci, encoding='utf-8'))['cams'] if os.path.exists(ci) else {}
        for f in sorted(glob.glob(os.path.join(self.SONY, '*.MP4'))):
            t = C.media_tc(f)
            if t['src'] != 'rtmd':
                want = (cut.get(os.path.splitext(os.path.basename(f))[0]) or {}).get('tc_new')
                self.assertTrue(want, '不是 Sony 原檔、也沒有 _cut_info 記錄：' + f)
                self.assertEqual((t['src'], t['tmcd'], t['tb'], t['tc']), ('tmcd', True, 24, want), f); continue
            self.assertEqual((t['src'], t['tmcd'], t['tb']), ('rtmd', False, 24), f)
            sz = os.path.getsize(f)
            with open(f, 'rb') as h:
                h.seek(max(0, sz - 16 * 1024 * 1024)); b = h.read()
            i = b.find(b'<NonRealTimeMeta')
            self.assertGreaterEqual(i, 0, f)
            self.assertEqual(C._nrtm_tc(b[i:b.find(b'</NonRealTimeMeta>', i) + 20].decode('utf-8', 'replace'))[0], t['tc'], f)

if __name__ == '__main__':
    unittest.main()
