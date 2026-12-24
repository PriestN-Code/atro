"""-77 再檢查（音訊）：收音來源的格式與對齊檔。需要 ffmpeg＋numpy（App 的 venv）。
python -I -X utf8 tests/test_audio_src.py            （SYNC_CORE=<別版的 core> 可拿舊版的 av_sync 來比）
1. 對齊檔（暫存/spk_<名>.wav、talk/main_aligned.wav）正被別的程式開著換不掉（Windows：監視器播著舊的那支）→ 改用備用檔名，不讓機位判斷與預覽失敗
2. 32-bit float 的來源：對齊檔保留浮點，超過 0 dBFS 的峰值不被削掉；對齊檔帶 -rf64 auto
3. 左右聲道是同一個聲音、極性相反（平衡線接進立體聲孔）：相加會抵銷成靜音 → 只取左聲道（主混音、講話者收音、建專案的判斷）
4. 聲音的時間戳中間有缺口：音量包絡把缺的那段補成靜音（以前缺口之後整段提早，攝影機偏移錯 3 秒還標成可靠）
5. 總混音整段幾乎沒聲音：原因照實寫（以前寫成「不像同一場」／「找不到一樣的聲音」）"""
import contextlib, datetime, io, json, os, re, shutil, subprocess, sys, tempfile, types, unittest
from unittest import mock
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core')); sys.path.insert(0, os.path.join(ROOT, 'tests'))
try: import numpy as np
except ImportError: raise unittest.SkipTest('需要 numpy（App 的 venv）')
import test_sync_bigoffset as T
from test_sync_bigoffset import C, FF
FP = C.load_tools().get('ffprobe', 'ffprobe'); SR = T.SR


def wav(path, chans, codec='pcm_s16le', sr=SR):
    """chans＝各聲道的 float 陣列 → wav（codec＝pcm_s16le／pcm_s24le／pcm_f32le）"""
    x = np.stack([np.asarray(c, np.float32) for c in chans], 1)
    subprocess.run([FF, '-nostdin', '-v', 'error', '-y', '-f', 'f32le', '-ar', str(sr), '-ac', str(x.shape[1]), '-i', '-', '-c:a', codec, path], input=x.tobytes(), check=True)
    return path


def pcm(path, extra=()):
    """解成 float（預設照檔案的聲道數；extra＝額外的 ffmpeg 參數）→ (N, 聲道) 陣列"""
    ch = int(subprocess.run([FP, '-v', 'error', '-select_streams', 'a:0', '-show_entries', 'stream=channels', '-of', 'csv=p=0', path], capture_output=True, text=True).stdout.strip() or 1)
    if '-ac' in extra: ch = int(extra[list(extra).index('-ac') + 1])
    r = subprocess.run([FF, '-nostdin', '-v', 'error', '-i', path, '-vn'] + list(extra) + ['-f', 'f32le', '-'], capture_output=True, check=True)
    return np.frombuffer(r.stdout[:len(r.stdout) // (4 * ch) * 4 * ch], np.float32).reshape(-1, ch)


def db(x): return float(10 * np.log10(float((np.asarray(x, np.float64) ** 2).mean()) + 1e-12))
def codec(path): return subprocess.run([FP, '-v', 'error', '-select_streams', 'a:0', '-show_entries', 'stream=codec_name', '-of', 'csv=p=0', path], capture_output=True, text=True).stdout.strip()
def dur(path): return float(subprocess.run([FP, '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', path], capture_output=True, text=True).stdout.strip())


def proj(tmp, name, main=None, speakers=()):
    """最小的專案（只有收音設定）→ (資料夾, spec)"""
    p = os.path.join(tmp, name); os.makedirs(os.path.join(p, 'talk'), exist_ok=True)
    s = {'mode': '訪談', 'podcast': {'speakers': list(speakers), 'main_audio': main or {'file': ''}}}
    C.save_json(os.path.join(p, 'project.json'), s, ensure_ascii=False, indent=1); return p, s


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='asrc_'); A, B = T.talk(60, 3); cls.A, cls.B = A, B
        cls.mono = wav(os.path.join(cls.tmp, 'mono.wav'), [A]); cls.two = wav(os.path.join(cls.tmp, 'two.wav'), [A, B])
        cls.same = wav(os.path.join(cls.tmp, 'same.wav'), [A, A]); cls.inv = wav(os.path.join(cls.tmp, 'inv.wav'), [A, -A])
        cls.hot = wav(os.path.join(cls.tmp, 'hot.wav'), [np.clip(A * 12, -3, 3), np.clip(B * 12, -3, 3)], 'pcm_f32le', 48000)      # 32-bit float、峰值遠超過 0 dBFS

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self): C._CH_CACHE.clear()


class Locked(Base):
    """客戶 2026-12-22：換了講話者的收音之後，舊的 spk_<名>.wav 被 App 的監視器開著，os.replace 丟 PermissionError → 機位判斷與預覽連續失敗"""
    def busy(self, names):
        real = os.replace
        def fake(src, dst, *a, **k):
            if os.path.basename(dst) in names: raise PermissionError(13, '存取被拒（測試：檔案被別的程式開著）', dst)
            return real(src, dst, *a, **k)
        return mock.patch.object(os, 'replace', side_effect=fake)

    def test_stem_in_use_goes_to_a_spare_name(self):
        sp = {'name': 'A', 'audio': {'file': self.mono, 'offset_s': 1.0}}; p, s = proj(self.tmp, 'lock_spk', speakers=[sp])
        r1 = C.spk_audio(s, p, sp); self.assertEqual(os.path.basename(r1['file']), 'spk_A.wav'); d1 = dur(r1['file'])
        sp['audio']['offset_s'] = 3.0                                                               # 重新對時／換收音 → 要重產，但舊的那支被開著
        with self.busy({'spk_A.wav'}), mock.patch('time.sleep'), contextlib.redirect_stdout(io.StringIO()) as out:
            r2 = C.spk_audio(s, p, sp)
            self.assertEqual(os.path.basename(r2['file']), 'spk_A.alt1.wav'); self.assertAlmostEqual(dur(r2['file']), d1 - 2.0, delta=0.01)      # 內容是新的（多裁 2 秒）
            self.assertIn(C.msg('cm.busyAlt') % ('spk_A.wav', 'spk_A.alt1.wav'), out.getvalue())
            with mock.patch.object(subprocess, 'run', side_effect=AssertionError('不該重產')): self.assertEqual(C.spk_audio(s, p, sp)['file'], r2['file'])      # 簽章相符＝沿用備用檔
        self.assertEqual([f for f in os.listdir(os.path.dirname(r2['file'])) if '.tmp.' in f], [])
        sp['audio']['offset_s'] = 5.0                                                               # 放開之後下一次重產：回到原本的檔名，備用檔收掉
        r3 = C.spk_audio(s, p, sp); self.assertEqual(os.path.basename(r3['file']), 'spk_A.wav'); self.assertFalse(os.path.exists(r2['file'])); self.assertFalse(os.path.exists(r2['file'] + '.src'))

    def test_main_mix_in_use_goes_to_a_spare_name(self):
        p, s = proj(self.tmp, 'lock_main', main={'file': self.two, 'offset_s': 1.0})
        m1 = C.main_audio(s, p); self.assertEqual(os.path.basename(m1), 'main_aligned.wav'); d1 = dur(m1)
        s['podcast']['main_audio']['offset_s'] = 2.5
        with self.busy({'main_aligned.wav'}), mock.patch('time.sleep'), contextlib.redirect_stdout(io.StringIO()):
            m2 = C.main_audio(s, p); self.assertEqual(os.path.basename(m2), 'main_aligned.alt1.wav'); self.assertAlmostEqual(dur(m2), d1 - 1.5, delta=0.01)
            self.assertEqual(C.main_audio(s, p), m2)

    def test_everything_in_use_fails_with_a_clear_message_and_no_leftovers(self):
        sp = {'name': 'A', 'audio': {'file': self.mono, 'offset_s': 1.0}}; p, s = proj(self.tmp, 'lock_all', speakers=[sp])
        names = {os.path.basename(f) for f in C.alt_names(os.path.join(p, C.REEL_DIRS['tmp'], 'spk_A.wav'))}
        with self.busy(names), mock.patch('time.sleep'), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(OSError) as e: C.spk_audio(s, p, sp)
        self.assertIn('spk_A.wav', str(e.exception)); self.assertNotIsInstance(e.exception, PermissionError)
        self.assertEqual(os.listdir(os.path.join(p, C.REEL_DIRS['tmp'])), [])


class Float32(Base):
    def test_main_mix_keeps_peaks_over_full_scale(self):
        p, s = proj(self.tmp, 'f32_main', main={'file': self.hot, 'offset_s': -2.0})
        with contextlib.redirect_stdout(io.StringIO()): m = C.main_audio(s, p)
        self.assertEqual(codec(m), 'pcm_f32le'); self.assertGreater(float(np.abs(pcm(m)).max()), 2.0, '超過 0 dBFS 的峰值被削掉了')
        self.assertAlmostEqual(dur(m), dur(self.hot) + 2.0, delta=0.01)

    def test_stem_keeps_peaks_over_full_scale(self):
        sp = {'name': 'A', 'audio': {'file': self.hot, 'channel': 0, 'offset_s': 1.0}}; p, s = proj(self.tmp, 'f32_spk', speakers=[sp])
        with contextlib.redirect_stdout(io.StringIO()): r = C.spk_audio(s, p, sp)
        self.assertEqual(codec(r['file']), 'pcm_f32le'); self.assertGreater(float(np.abs(pcm(r['file'])).max()), 2.0)

    def test_integer_sources_stay_24_bit(self):
        sp = {'name': 'A', 'audio': {'file': self.mono, 'offset_s': 1.0}}; p, s = proj(self.tmp, 'int', main={'file': self.two, 'offset_s': 1.0}, speakers=[sp])
        with contextlib.redirect_stdout(io.StringIO()): self.assertEqual((codec(C.main_audio(s, p)), codec(C.spk_audio(s, p, sp)['file'])), ('pcm_s24le', 'pcm_s24le'))

    def test_main_mix_is_written_with_rf64_auto(self):
        """多聲道長錄音對齊後超過 4 GB：沒有 -rf64 auto 的話 WAV 檔頭的大小欄位會溢位（跟來源的溢位檔頭同一個毛病）"""
        p, s = proj(self.tmp, 'rf64', main={'file': self.two, 'offset_s': 1.0}); real = subprocess.Popen; seen = []      # -77 g1：轉檔改走 common.media_write（看得到有沒有進度），run 底下也是 Popen
        with mock.patch.object(subprocess, 'Popen', side_effect=lambda c, *a, **k: (seen.append(list(c)), real(c, *a, **k))[1]), contextlib.redirect_stdout(io.StringIO()): C.main_audio(s, p)
        cmd = next(c for c in seen if '-af' in c and str(c[-1]).endswith('.wav')); self.assertEqual(cmd[cmd.index('-rf64') + 1], 'auto')


class Inverted(Base):
    """左右聲道＝同一個聲音、極性相反：照平常混成單聲道（逐字稿的 -ac 1、分軌的 aformat=mono）會互相抵銷，整段變靜音而且沒有任何提示"""
    def test_detects_only_the_inverted_pair(self):
        self.assertTrue(C.lr_inverted(self.inv)); self.assertEqual([C.lr_inverted(f) for f in (self.same, self.two, self.mono, self.hot, os.path.join(self.tmp, 'nope.wav'))], [False] * 5)
        C._CH_CACHE.clear(); p, _ = proj(self.tmp, 'inv_cache'); self.assertTrue(C.lr_inverted(self.inv, None, p)); C._CH_CACHE.clear()      # 換一個程序（記憶體裡的沒了）
        with mock.patch.object(subprocess, 'run', side_effect=AssertionError('量過的要記在專案的快取，不重量')): self.assertTrue(C.lr_inverted(self.inv, None, p))

    def test_main_mix_takes_the_left_channel(self):
        want = db(pcm(self.same, ['-ac', '1'])); self.assertLess(db(pcm(self.inv, ['-ac', '1'])), -80)      # 原檔照逐字稿的讀法（-ac 1）＝靜音；want＝正常的雙聲道檔照同樣讀法的音量
        p, s = proj(self.tmp, 'inv_main', main={'file': self.inv})
        with contextlib.redirect_stdout(io.StringIO()) as out: m = C.main_audio(s, p)
        self.assertNotEqual(m, self.inv); self.assertAlmostEqual(db(pcm(m, ['-ac', '1'])), want, delta=0.5); self.assertEqual(pcm(m).shape[1], 2)      # 兩邊相同的雙聲道（匯出宣告 2 聲道）
        self.assertIn('⚠ ' + C.msg('audioq.mainInv'), out.getvalue().splitlines())                             # 行首 ⚠＝掛到步驟的警告
        p2, s2 = proj(self.tmp, 'same_main', main={'file': self.same}); self.assertEqual(C.main_audio(s2, p2), self.same)                             # 正常的立體聲：原檔原樣

    def test_stem_takes_the_left_channel(self):
        left = db(self.A); sp = {'name': 'A', 'audio': {'file': self.inv}}; p, s = proj(self.tmp, 'inv_spk', speakers=[sp])
        self.assertEqual(C.spk_audio(s, p, sp), {'file': self.inv, 'channel': 0, 'stream': None})      # 沒有偏移＝原檔，但帶聲道（各步驟照聲道讀）
        sp['audio']['offset_s'] = 1.0
        with contextlib.redirect_stdout(io.StringIO()) as out: r = C.spk_audio(s, p, sp)
        self.assertAlmostEqual(db(pcm(r['file'])), left, delta=1.5); self.assertIn('⚠ ' + C.msg('audioq.spkInv') % 'A', out.getvalue().splitlines())
        sp2 = {'name': 'B', 'audio': {'file': self.same}}; self.assertEqual(C.spk_audio(s, p, sp2), {'file': self.same, 'channel': None, 'stream': None})

    def test_shared_input_filter_takes_the_left_channel(self):
        """自動混音、短片分軌、降噪、試聽都走 _am_in"""
        self.assertEqual(C._am_in({'file': self.inv, 'channel': None, 'stream': None})[1], ['pan=mono|c0=c0'])
        self.assertEqual(C._am_in({'file': self.same, 'channel': None, 'stream': None})[1], ['aformat=channel_layouts=mono'])
        self.assertEqual(C._am_in({'file': self.inv, 'channel': 1, 'stream': None})[1], ['pan=mono|c0=c1'])       # 使用者指定了聲道＝照指定

    def test_new_project_reads_it_as_a_mono_mic(self):
        with open(os.path.join(ROOT, 'core', 'new_project.py'), encoding='utf-8') as h: src = h.read()
        i = src.index('def stereo_probe('); j = src.index('\ndef ', i + 10)
        ns = {'subprocess': subprocess, 're': re, 'os': os, 'SILENT_DB': -46.0, '_tools': C.load_tools, '_t': C.msg}; exec(src[i:j], ns)
        r = ns['stereo_probe'](self.inv, 60.0); self.assertEqual((r['kind'], r.get('channel')), ('mono', 0), r); self.assertIn('-1.00', r['why'])
        self.assertEqual(ns['stereo_probe'](self.same, 60.0)['kind'], 'stereo'); self.assertEqual(ns['stereo_probe'](self.two, 60.0)['kind'], 'split')


class MainChannel(Base):
    """主混音＝多聲道錄音檔的第 3 軌以後：main_audio() 回的是「取好聲道的雙聲道檔」，量音量時不能照原檔的聲道再取一次
    （ffmpeg 遇到不存在的聲道不報錯、直接給靜音 → 整條包絡 −120 dB，還蓋掉各步驟共用的 talk/lv_main.json）"""
    def test_subtitle_reuse_envelope_reads_the_materialized_file_as_is(self):
        import sub_reuse
        z = np.zeros_like(self.A); poly = wav(os.path.join(self.tmp, 'poly.wav'), [z, z, self.A, self.B]); p, s = proj(self.tmp, 'poly', main={'file': poly, 'channel': 2})
        with contextlib.redirect_stdout(io.StringIO()): v = sub_reuse.envelope(p, s)
        self.assertGreater(sorted(v)[int(len(v) * 0.95)], -60.0, '讀到不存在的聲道，整條是靜音')

    def test_caption_levels_read_the_materialized_file_as_is(self):
        """caption_build 是腳本（import 會跑主流程）→ 只把 levels() 與呼叫主混音的那一行取出來執行"""
        with open(os.path.join(ROOT, 'core', 'caption_build.py'), encoding='utf-8') as h: src = h.read()
        i = src.index('def levels('); fn = src[i:src.index('\n\n', i)]; call = next(l for l in src.splitlines() if l.startswith("lv = levels('lv_main.json'"))
        z = np.zeros_like(self.A); poly = wav(os.path.join(self.tmp, 'poly2.wav'), [z, z, self.A, self.B]); p, s = proj(self.tmp, 'poly2', main={'file': poly, 'channel': 2})
        ns = {'os': os, 'json': json, 'common': C, 'spec': s, 'PROJ': p, 'T': os.path.join(p, 'talk')}
        with contextlib.redirect_stdout(io.StringIO()): exec(fn + '\n' + call, ns)
        self.assertGreater(sorted(ns['lv'])[int(len(ns['lv']) * 0.95)], -60.0, '讀到不存在的聲道，整條是靜音')


def gap_file(tmp, name, parts, gap, video=None):
    """parts＝[單聲道陣列…]，段與段之間的時間戳跳過 gap 秒（封包照抄，樣本是接在一起的）→ mkv。video＝畫面長度秒（None＝只有聲音）"""
    d = os.path.join(tmp, name + '_parts'); os.makedirs(d, exist_ok=True); lst = ['ffconcat version 1.0']
    for i, x in enumerate(parts):
        w = wav(os.path.join(d, 'x%d.wav' % i), [x, x]); m = os.path.join(d, 'a%d.m4a' % i)
        subprocess.run([FF, '-nostdin', '-v', 'error', '-y', '-i', w, '-c:a', 'aac', '-b:a', '96k', '-ar', '48000', m], check=True)
        lst += ["file 'a%d.m4a'" % i] + (['duration %.3f' % (len(x) / SR + gap)] if i < len(parts) - 1 else [])
    with open(os.path.join(d, 'l.txt'), 'w') as h: h.write('\n'.join(lst) + '\n')
    out = os.path.join(tmp, name + '.mkv')
    vid = ['-f', 'lavfi', '-i', 'color=c=blue:s=64x36:r=24:d=%.3f' % video] if video else []
    subprocess.run([FF, '-nostdin', '-v', 'error', '-y'] + vid + ['-f', 'concat', '-safe', '0', '-i', os.path.join(d, 'l.txt')] + (['-map', '0:v', '-map', '1:a', '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'copy'] if video else ['-c', 'copy']) + [out], check=True)
    shutil.rmtree(d, ignore_errors=True); return out


class Gap(Base):
    def test_levels_fill_the_gap_with_silence(self):
        f = gap_file(self.tmp, 'gap', [self.A[:20 * SR], self.A[20 * SR:40 * SR]], 3.0)
        with contextlib.redirect_stdout(io.StringIO()) as out: lv = C.track_levels(f, None, None, FF)
        self.assertAlmostEqual(len(lv) * C.FRAME_S, 43.0, delta=0.15, msg='缺口沒有補，包絡比畫面的時間短')
        self.assertEqual(max(lv[int(20.2 / C.FRAME_S):int(22.8 / C.FRAME_S)]), -120.0); self.assertGreater(max(lv[int(23.2 / C.FRAME_S):int(25 / C.FRAME_S)]), -60.0)
        self.assertEqual(out.getvalue(), '')                                                        # 這裡不能印東西：建專案等程序的標準輸出是 JSON
        g = C.LV_GAPS[os.path.abspath(f)]; self.assertEqual(len(g), 1); self.assertAlmostEqual(g[0][0], 20.0, delta=0.1); self.assertAlmostEqual(g[0][1], 3.0, delta=0.1)
        p, s = proj(self.tmp, 'gapcache'); C.lv_shared(s, p, f, None, None, FF); C.LV_GAPS.clear()                                     # 快取旁邊記一份，之後的程序（對時）讀得到
        self.assertEqual(len(C.lv_gaps(s, p, f)), 1); self.assertEqual(C.lv_gaps(s, p, self.mono), [])

    def test_plain_files_are_unchanged(self):
        with contextlib.redirect_stdout(io.StringIO()) as out: lv = C.track_levels(self.mono, None, None, FF)
        self.assertEqual(len(lv), 3000); self.assertEqual(out.getvalue(), '')


class Sync(unittest.TestCase):
    """整支 av_sync：聲音有缺口的攝影機、總混音沒聲音"""
    @classmethod
    def setUpClass(cls): cls.tmp = tempfile.mkdtemp(prefix='asrc_sync_'); cls.sc = T.Scene(600, 2)

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, ignore_errors=True)

    def rec(self, md, main='mix'):
        os.makedirs(md, exist_ok=True)
        for n, c in (('main', main), ('micA', 'micA'), ('micB', 'micB')): self.sc.write(os.path.join(md, n + '.wav'), [c], 5, 595)
        return [{'name': 'A', 'camera': '', 'audio': {'file': os.path.join(md, 'micA.wav')}}, {'name': 'B', 'camera': '', 'audio': {'file': os.path.join(md, 'micB.wav')}}]

    def test_camera_with_an_audio_gap_is_placed_by_picture_time(self):
        md = os.path.join(self.tmp, 'gap_m'); sps = self.rec(md); room = self.sc.src['room']
        f = gap_file(md, 'cam', [room[20 * SR:220 * SR], room[223 * SR:580 * SR]], 3.0, video=560.0)      # 相機 20 秒開錄；200 秒時聲音斷 3 秒（時間戳跳過去）
        p = T.project(self.tmp, md, 'gap', sps, os.path.basename(f), (), os.path.join(md, 'main.wav'))
        r, res, _ = T.sync(p); self.assertEqual(r.returncode, 0, (r.stderr or '')[-600:]); w = C.load_json(os.path.join(p, 'project.json'))['podcast']['wide']
        self.assertAlmostEqual(w['offset_s'], -15.0, delta=0.06, msg='缺口之後的聲音被當成接在一起，整支位置錯了：%s' % {k: v for k, v in (res.get('wide') or {}).items() if k != 'drift'})
        self.assertTrue(any(l.startswith('⚠ ') and 'cam.mkv' in l for l in r.stdout.splitlines()), '聲音有缺口要告訴使用者')

    def test_silent_main_mix_with_stems_says_so(self):
        self.sc.src['zero'] = np.zeros_like(self.sc.src['mix']); md = os.path.join(self.tmp, 'zero_m'); sps = self.rec(md, 'zero')
        self.sc.write(os.path.join(md, 'W.mp4'), ['room', 'room'], 20, 580, 0.0, T.T0 + datetime.timedelta(seconds=20))
        p = T.project(self.tmp, md, 'zero', sps, 'W.mp4', (), os.path.join(md, 'main.wav'))
        r, res, _ = T.sync(p); self.assertEqual(r.returncode, 0, (r.stderr or '')[-600:]); pc = C.load_json(os.path.join(p, 'project.json'))['podcast']
        self.assertEqual((pc.get('sync_unsure') or {}).get('main_audio', {}).get('why'), 'main_silent'); self.assertNotEqual(C.msg('syncq.why.main_silent'), 'syncq.why.main_silent')
        self.assertAlmostEqual(pc['wide']['offset_s'], -15.0, delta=0.06)                                   # 攝影機改對分軌，照樣對得上

    def test_silent_main_mix_alone_says_so(self):
        self.sc.src['zero'] = np.zeros_like(self.sc.src['mix']); md = os.path.join(self.tmp, 'zero1_m'); os.makedirs(md)
        self.sc.write(os.path.join(md, 'main.wav'), ['zero'], 5, 595); self.sc.write(os.path.join(md, 'W.mp4'), ['room', 'room'], 20, 580, 0.0, T.T0 + datetime.timedelta(seconds=20))
        p = T.project(self.tmp, md, 'zero1', [{'name': 'A', 'camera': ''}], 'W.mp4', (), os.path.join(md, 'main.wav'))
        r, res, _ = T.sync(p); self.assertEqual(r.returncode, 0, (r.stderr or '')[-600:])
        self.assertTrue(any(l.startswith('⚠ ' + C.msg('audioq.mainSilent').split('%')[0]) for l in r.stdout.splitlines()), r.stdout[-1500:])
        self.assertIn('wide', C.load_json(os.path.join(p, 'project.json'))['podcast'].get('sync_unsure') or {})      # 位置定不下來＝照舊排進待確認，不卡住


if __name__ == '__main__':
    unittest.main(verbosity=1)
