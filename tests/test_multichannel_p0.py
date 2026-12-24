"""多聲道收音 P0（2026-11-20 mtp0，依 內部開發報告 §7 P0）。
python -I -X utf8 tests/test_multichannel_p0.py
用 ffmpeg 造 4 聲道 WAV（ch0～3 各一個不同頻率的正弦，ch2 大聲、ch3 小聲），專案裡兩位講話者指到同一檔不同聲道：
- common.main_audio_src：去重含聲道；多聲道檔不當主混音（兩位講話者／單位講話者都是）
- edl_build：音軌去重鍵（檔, 聲道, stream），timeline.json 的 audio[] 帶 channel（兩條講話者音軌）
- preview.html audioGraphA（用 node 抽出真的函式）：Solo 一位講話者，丟給 ffmpeg 量頻率＝只聽到自己的聲道
- cached_levels 簽章含聲道：改聲道後音量曲線重算、沒改就沿用
- main_audio.channel：main_audio() 實體化成取好聲道的檔，各步驟解讀一致（量音量不再重複取聲道）
- 沒有廠牌判斷：本檔與 P0 程式碼都不依賴任何錄音機型號"""
import array, json, os, shutil, subprocess, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import common as C
FF = C.load_tools().get('ffmpeg', 'ffmpeg')
FREQ = [300, 500, 700, 900]; AMP = [0.2, 0.2, 0.5, 0.05]
DUR = 4


def sh(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, **kw)
    if r.returncode: raise RuntimeError('%s\n%s' % (' '.join(map(str, cmd)), r.stderr[-600:]))
    return r


def zc_freq(path_or_cmd_in, af=None, fc=None):
    """解成單聲道 f32 用過零點數頻率（純正弦很準）；回 (頻率, 峰值)。"""
    raw = sh(path_or_cmd_in).stdout
    x = array.array('f'); x.frombytes(raw[:len(raw) // 4 * 4])
    n = len(x); zc = sum(1 for i in range(1, n) if (x[i - 1] < 0) != (x[i] < 0))
    return zc / 2 / (n / 48000.0), max((abs(v) for v in x), default=0.0)


class P0(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='mtp0_'); cls.m = os.path.join(cls.tmp, 'media'); os.makedirs(cls.m)
        cls.rec = os.path.join(cls.m, 'rec4.wav'); cls.cam = os.path.join(cls.m, 'cam.mp4')
        ins = sum([['-f', 'lavfi', '-i', 'sine=f=%d:d=%d:r=48000,volume=%s' % (f, DUR, a)] for f, a in zip(FREQ, AMP)], [])
        sh([FF, '-nostdin', '-v', 'error', '-y'] + ins + ['-filter_complex', '[0][1][2][3]amerge=inputs=4[o]', '-map', '[o]', '-c:a', 'pcm_s16le', cls.rec])
        sh([FF, '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc=s=160x90:r=10:d=%d' % DUR, '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo:d=%d' % DUR,
            '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', cls.cam])
        demo = json.load(open(os.path.join(ROOT, 'tests', 'fixtures', 'demo_podcast', 'project.json'), encoding='utf-8'))
        cls.base = demo

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, True)

    def spec(self, speakers, main=None):
        s = json.loads(json.dumps(self.base)); s['media'] = {'dir': self.m, 'glob': '*.mp4'}
        s['podcast'] = {'speakers': speakers, 'wide': {'camera': 'cam.mp4', 'offset_s': 0.0}, 'main_audio': main if main is not None else {'file': ''}}
        return s

    def proj(self, name, spec):
        p = os.path.join(self.tmp, name); os.makedirs(os.path.join(p, 'talk'), exist_ok=True)
        C.save_json(os.path.join(p, 'project.json'), spec, ensure_ascii=False, indent=1); return p

    def sp2(self): return [{'name': 'A', 'audio': {'file': self.rec, 'channel': 2}, 'camera': '', 'camera_offset_s': 0.0},
                           {'name': 'B', 'audio': {'file': self.rec, 'channel': 3}, 'camera': '', 'camera_offset_s': 0.0}]

    # ---- main_audio_src ----
    def test_src_two_channels_not_main(self):
        self.assertEqual(C.main_audio_src(self.spec(self.sp2())), '')
        self.assertIn('2 個收音檔', C.no_main_audio_msg(self.spec(self.sp2())))

    def test_src_single_multichannel_not_main(self):
        s = self.spec([{'name': 'A', 'audio': {'file': self.rec}, 'camera': ''}]); self.assertEqual(C.audio_channels(self.rec), 4)
        self.assertEqual(C.main_audio_src(s), '')                                           # 4 聲道單檔＝多軌錄音，不是主混音
        s = self.spec([{'name': 'A', 'audio': {'file': self.rec, 'channel': 2}, 'camera': ''}]); self.assertEqual(C.main_audio_src(s), '')   # 只取某一聲道也不是

    def test_src_stereo_single_is_main(self):
        st = os.path.join(self.m, 'st.wav'); sh([FF, '-nostdin', '-v', 'error', '-y', '-i', self.rec, '-af', 'pan=stereo|c0=c0|c1=c1', st])
        self.assertEqual(C.main_audio_src(self.spec([{'name': 'A', 'audio': {'file': st}, 'camera': ''}])), st)

    def test_src_explicit_unchanged(self):
        self.assertEqual(C.main_audio_src(self.spec(self.sp2(), {'file': '/x/mix.wav'})), '/x/mix.wav')

    # ---- edl_build + 預覽音軌圖 ----
    def test_edl_two_speaker_tracks_and_graph(self):
        p = self.proj('edl', self.spec(self.sp2()))
        sh([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'edl_build.py'), '--project', p])
        tl = json.load(open(os.path.join(p, 'preview', 'timeline.json'), encoding='utf-8'))
        au = [a for a in tl['audio'] if a['key'] != 'mix']
        self.assertEqual([(a['key'], a.get('channel')) for a in au], [('A', 2), ('B', 3)])      # 兩條講話者音軌、各帶聲道
        self.assertEqual(open(os.path.join(p, 'preview', 'timeline.edl'), encoding='utf-8').read().count('!new_stream'), 2)
        # 沒指定聲道的專案：audio[] 不多 channel 欄位（行為跟以前一樣）
        p2 = self.proj('edl2', self.spec([{'name': 'A', 'audio': {'file': self.rec}, 'camera': ''}]))
        sh([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'edl_build.py'), '--project', p2])
        a2 = json.load(open(os.path.join(p2, 'preview', 'timeline.json'), encoding='utf-8'))['audio']
        self.assertEqual(len(a2), 1); self.assertNotIn('channel', a2[0])
        # 用 node 取出 preview.html 真的 audioGraphA，Solo A／Solo B 各產一張圖，丟給 ffmpeg 量頻率
        src = open(os.path.join(ROOT, 'desktop', 'preview.html'), encoding='utf-8').read()
        i = src.index('function audioGraphA()'); j = src.index('function toggleSolo')
        js = ('const AU={solo:new Set(),mute:new Set()};let audioTracks=[1,2];const D={audio:%s};%s;AU.solo.add(process.argv[1]);process.stdout.write(audioGraphA());' % (json.dumps(tl['audio'] if False else au), src[i:j]))
        for key, want in (('A', FREQ[2]), ('B', FREQ[3])):
            g = sh(['node', '-e', js, key]).stdout.decode()
            self.assertIn('pan=stereo|c0=c%d|c1=c%d' % (2 if key == 'A' else 3, 2 if key == 'A' else 3), g)
            gg = '[0:a]asplit=2[aid1][aid2];' + g
            f, pk = zc_freq([FF, '-nostdin', '-v', 'error', '-i', self.rec, '-filter_complex', gg, '-map', '[ao]', '-ac', '1', '-f', 'f32le', '-'])
            self.assertAlmostEqual(f, want, delta=want * 0.02, msg='Solo %s 該聽到 %dHz，量到 %.1f' % (key, want, f))
        # 兩條都開：amix 同時有兩個頻率，總峰值高於單軌（確認不是只剩一條）
        js2 = js.replace('AU.solo.add(process.argv[1]);', '')
        g = sh(['node', '-e', js2]).stdout.decode()
        _, pk_all = zc_freq([FF, '-nostdin', '-v', 'error', '-i', self.rec, '-filter_complex', '[0:a]asplit=2[aid1][aid2];' + g, '-map', '[ao]', '-ac', '1', '-f', 'f32le', '-'])
        self.assertGreater(pk_all, 0.05)                                                  # 兩條都開：sine 振幅 0.125×0.5＝0.0625 的那條也在

    # ---- 快取簽章含聲道 ----
    def test_levels_recompute_on_channel_change(self):
        s = self.spec(self.sp2()); p = self.proj('lv', s)
        def lv_a(sp):
            t = next(x for x in C.level_targets(sp, p, cams=False) if x['key'] == 'A'); return t, C.target_levels(t)
        t, a2 = lv_a(s); js = t['json']; m0 = os.stat(js).st_mtime_ns
        t, again = lv_a(s); self.assertEqual(os.stat(js).st_mtime_ns, m0)                       # 沒改＝沿用快取
        s['podcast']['speakers'][0]['audio']['channel'] = 3                                       # 改聲道（ch3 振幅 0.05，比 ch2 0.5 小約 20 dB）
        t, a3 = lv_a(s)
        self.assertNotEqual(os.stat(js).st_mtime_ns, m0)
        mean = lambda v: sum(v) / len(v)
        self.assertLess(mean(a3), mean(a2) - 15)
        self.assertEqual(C.lv_extra(None, None), '')                                              # 沒指定聲道／stream：簽章跟以前完全相同（舊快取照用）
        self.assertNotEqual(C.lv_extra(2, None), C.lv_extra(3, None)); self.assertNotEqual(C.lv_extra(None, 0), C.lv_extra(None, 1))

    def test_cached_levels_extra(self):
        j = os.path.join(self.tmp, 'x.json'); n = []
        mk = lambda: (n.append(1), [1.0])[1]
        C.cached_levels(j, self.rec, mk, 'ch=1'); C.cached_levels(j, self.rec, mk, 'ch=1'); self.assertEqual(len(n), 1)
        C.cached_levels(j, self.rec, mk, 'ch=2'); self.assertEqual(len(n), 2)

    # ---- main_audio.channel 各步驟一致 ----
    def test_main_channel_materialised(self):
        s = self.spec(self.sp2(), {'file': self.rec, 'channel': 2}); p = self.proj('mc', s)
        out = C.main_audio(s, p)
        self.assertEqual(os.path.basename(out), 'main_aligned.wav'); self.assertEqual(C.audio_channels(out), 2)      # 單一聲道實體化成雙聲道（兩邊相同）：匯出宣告 2 聲道
        f, _ = zc_freq([FF, '-nostdin', '-v', 'error', '-i', out, '-ac', '1', '-ar', '48000', '-f', 'f32le', '-']); self.assertAlmostEqual(f, FREQ[2], delta=15)
        self.assertIsNone(C.main_channel(s, out)); self.assertEqual(C.main_channel(s, self.rec), 2)   # 實體化後不再取聲道；量原檔才取
        t = next(x for x in C.level_targets(s, p, cams=False) if x['key'] == 'mix'); self.assertIsNone(t['channel']); self.assertEqual(t['src'], out)
        mt = os.stat(out).st_mtime_ns; C.main_audio(s, p); self.assertEqual(os.stat(out).st_mtime_ns, mt)       # 簽章沒變＝沿用
        s['podcast']['main_audio']['channel'] = 3; out2 = C.main_audio(s, p)                                      # 改聲道＝重產
        f, _ = zc_freq([FF, '-nostdin', '-v', 'error', '-i', out2, '-ac', '1', '-ar', '48000', '-f', 'f32le', '-']); self.assertAlmostEqual(f, FREQ[3], delta=15)
        s['podcast']['main_audio'] = {'file': self.rec, 'channels': [0, 1]}; out3 = C.main_audio(s, p); self.assertEqual(C.audio_channels(out3), 2)
        s['podcast']['main_audio'] = {'file': self.rec, 'channel': 2, 'offset_s': -0.5}; out4 = C.main_audio(s, p)                # 偏移＋聲道一起
        self.assertGreater(float(sh(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', out4]).stdout), DUR + 0.4)

    def test_no_channel_main_unchanged(self):
        s = self.spec(self.sp2(), {'file': self.rec}); p = self.proj('mn', s)
        self.assertEqual(C.main_audio(s, p), self.rec)                                              # 沒指定聲道、沒偏移＝原檔（跟以前一樣）
        self.assertIsNone(C.main_channel(s, self.rec))


if __name__ == '__main__':
    unittest.main(verbosity=2)
