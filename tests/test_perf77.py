# -*- coding: utf-8 -*-
"""perf77（2026-12-23）：長素材的效能回歸（1～3 小時、多台 4K、各台多次續錄）。
1. 音量包絡量測只算整體 RMS：數值跟全項統計逐位元相同（1 小時聲軌約 13 秒 → 5 秒）；很舊的 ffmpeg 不認得選項時退回全項統計。
2. 預覽的黑畫面檔：超過 10 秒的不再整條即時編（4K、別台晚半小時開錄＝開專案要等近 4 分鐘），只編 10 秒再原樣重複接；10 秒以內照舊。
執行：python -I tests/test_perf77.py（要 ffmpeg）"""
import json, os, random, re, shutil, struct, subprocess, sys, tempfile, unittest, wave
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import common as C  # noqa: E402

TOOLS = C.load_tools(); FF = TOOLS.get('ffmpeg', 'ffmpeg'); FP = TOOLS.get('ffprobe', 'ffprobe')


def ff(*a): subprocess.run([FF, '-v', 'error', '-y', '-nostdin'] + list(a), check=True)


class Levels(unittest.TestCase):
    """音量包絡：快的量法跟原本的量法數值完全一樣。"""
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp(prefix='perf77lv_'); cls.wav = os.path.join(cls.d, 'a.wav'); rnd = random.Random(7); sr = 48000
        with wave.open(cls.wav, 'wb') as w:                                # 左：開頭 1 秒全零、之後忽大忽小的雜訊；右：小聲的雜訊
            w.setnchannels(2); w.setsampwidth(2); w.setframerate(sr); buf = bytearray()
            for i in range(sr * 8):
                g = 0 if i < sr else (2000 if (i // 4800) % 3 else 20000)
                buf += struct.pack('<hh', int(rnd.uniform(-1, 1) * g), int(rnd.uniform(-1, 1) * 300))
            w.writeframes(bytes(buf))

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.d, ignore_errors=True)

    def ref(self, **kw):
        """原本的量法（astats 全項統計）直接跑一次"""
        r = subprocess.run(C.track_levels_cmd(self.wav, ffmpeg=FF, astats=C.LV_ASTATS, **kw), capture_output=True, text=True, encoding='utf-8', errors='replace')
        self.assertEqual(r.returncode, 0, r.stdout[-400:])
        out = []
        for line in r.stdout.splitlines():
            if line.startswith('lavfi.astats'):
                v = line.split('=', 1)[1].strip(); out.append(-120.0 if v in ('-inf', 'inf', 'nan') else max(-120.0, float(v)))
        return out

    def test_fast_meter_is_used_and_values_identical(self):
        self.assertIn('measure_overall=RMS_level', ' '.join(C.track_levels_cmd(self.wav)))
        self.assertIn('measure_perchannel=none', ' '.join(C.track_levels_cmd(self.wav)))
        for kw in ({}, {'channel': 0}, {'channel': 1}, {'stream': 0}, {'start': 1.0, 'end': 3.5}):
            got = C.track_levels(self.wav, ffmpeg=FF, **kw); want = self.ref(**kw)
            self.assertGreater(len(want), 100, kw); self.assertEqual(got, want, kw)
        lv = C.track_levels(self.wav, channel=0, ffmpeg=FF)
        self.assertEqual(len(lv), 400); self.assertEqual(lv[10], -120.0); self.assertGreater(max(lv), -20.0)

    def test_old_ffmpeg_falls_back_to_full_stats(self):
        want = self.ref(); keep = C.LV_ASTATS_RMS
        C.LV_ASTATS_RMS = C.LV_ASTATS + ':no_such_option=1'              # 當作 ffmpeg 不認得新選項
        try: got = C.track_levels(self.wav, ffmpeg=FF)
        finally: C.LV_ASTATS_RMS = keep
        self.assertEqual(got, want)

    def test_unreadable_still_raises(self):
        bad = os.path.join(self.d, 'zero.wav'); open(bad, 'wb').close()
        with self.assertRaises(RuntimeError): C.track_levels(bad, ffmpeg=FF)


SHIM = r'''
import json, os, runpy, subprocess, sys
script, logf, breakloop, proj = sys.argv[1:5]
real = subprocess.run
def run(cmd, *a, **k):
    if isinstance(cmd, (list, tuple)):
        with open(logf, 'a', encoding='utf-8') as f: f.write(json.dumps([str(x) for x in cmd], ensure_ascii=False) + '\n')
        if breakloop == '1' and '-stream_loop' in cmd: raise subprocess.CalledProcessError(1, cmd)
    return real(cmd, *a, **k)
subprocess.run = run
sys.path.insert(0, os.path.dirname(script)); sys.argv = [script, '--project', proj]
runpy.run_path(script, run_name='__main__')
'''


class Black(unittest.TestCase):
    """預覽黑畫面檔：長的不整條即時編。"""
    FPS = 10

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='perf77bk_'); self.m = os.path.join(self.d, 'media'); os.makedirs(self.m)
        self.p = os.path.join(self.d, 'proj'); os.makedirs(self.p); self.pv = os.path.join(self.p, 'preview'); self.log = os.path.join(self.d, 'cmds.jsonl')
        ff('-f', 'lavfi', '-i', 'color=c=blue:s=160x90:r=%d:d=6' % self.FPS, '-pix_fmt', 'yuv420p', os.path.join(self.m, 'A.mp4'))

    def tearDown(self): shutil.rmtree(self.d, ignore_errors=True)

    def project(self, mix_s, mic_s):                                    # 收音比主混音短多少，黑畫面（靜音）就要多長
        ff('-f', 'lavfi', '-i', 'sine=d=%d' % mix_s, os.path.join(self.m, 'mix.wav')); ff('-f', 'lavfi', '-i', 'sine=d=%d' % mic_s, os.path.join(self.m, 'mic.wav'))
        C.save_json(os.path.join(self.p, 'project.json'), {'media': {'dir': self.m}, 'output': {'width': 160, 'height': 90, 'fps_num': self.FPS, 'fps_den': 1}, 'podcast': {
            'main_audio': {'file': os.path.join(self.m, 'mix.wav')}, 'wide': {'camera': 'A.mp4', 'offset_s': 0.0},
            'speakers': [{'name': 'S', 'camera': '', 'audio': {'file': os.path.join(self.m, 'mic.wav')}}]}}, ensure_ascii=False)

    def build(self, breakloop='0'):
        if os.path.exists(self.log): os.remove(self.log)
        r = subprocess.run([sys.executable, '-X', 'utf8', '-c', SHIM, os.path.join(ROOT, 'core', 'edl_build.py'), self.log, breakloop, self.p], capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-800:])
        return [json.loads(l) for l in open(self.log, encoding='utf-8')] if os.path.exists(self.log) else []

    def enc_seconds(self, cmd):
        """這個指令即時編了幾秒的黑畫面（不是編黑畫面的回 0）"""
        if 'libx264' not in cmd or not any('color=c=black' in x for x in cmd): return 0.0
        if '-frames:v' in cmd: return int(cmd[cmd.index('-frames:v') + 1]) / float(self.FPS)
        return float(cmd[cmd.index('-t') + 1]) if '-t' in cmd else 1e9

    def info(self):
        f = os.path.join(self.pv, 'black.mp4')
        j = json.loads(subprocess.run([FP, '-v', 'error', '-count_packets', '-show_entries', 'format=duration:stream=codec_name,codec_type,width,height,r_frame_rate,nb_read_packets', '-of', 'json', f],
                                      capture_output=True, text=True, encoding='utf-8').stdout)
        v = next(s for s in j['streams'] if s['codec_type'] == 'video'); a = [s for s in j['streams'] if s['codec_type'] == 'audio']
        return float(j['format']['duration']), v, a

    def test_long_black_is_not_encoded_in_real_time(self):
        self.project(60, 4)                                             # 要 56 秒的黑畫面
        cmds = self.build()
        self.assertLessEqual(max(self.enc_seconds(c) for c in cmds), 10.0, '黑畫面即時編碼不能超過 10 秒')
        self.assertTrue(any('-stream_loop' in c for c in cmds))
        dur, v, a = self.info()
        self.assertGreaterEqual(dur, 56.0); self.assertLess(dur, 59.0)
        self.assertEqual((v['codec_name'], v['width'], v['height'], v['r_frame_rate']), ('h264', 160, 90, '%d/1' % self.FPS))
        self.assertEqual(int(v['nb_read_packets']), 57 * self.FPS)       # 跟整條編的格數一樣（需要 56 秒 → 做 57 秒）
        self.assertEqual([s['codec_name'] for s in a], ['aac'])
        r = subprocess.run([FF, '-v', 'error', '-nostdin', '-i', os.path.join(self.pv, 'black.mp4'), '-f', 'null', '-'], capture_output=True, text=True, encoding='utf-8', errors='replace')
        self.assertEqual((r.returncode, r.stderr.strip()), (0, ''))       # 整支解得開、沒有錯誤
        keys = subprocess.run([FP, '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'packet=pts_time,flags', '-of', 'csv=p=0', os.path.join(self.pv, 'black.mp4')],
                              capture_output=True, text=True, encoding='utf-8').stdout.split()
        kt = [float(x.split(',')[0]) for x in keys if ',K' in x]; pts = [float(x.split(',')[0]) for x in keys]
        self.assertEqual(pts, sorted(pts)); self.assertLessEqual(max(b - a_ for a_, b in zip(pts, pts[1:])), 1.5 / self.FPS)   # 時間連續、沒有缺格
        self.assertLessEqual(max(b - a_ for a_, b in zip(kt, kt[1:])), 1.0 + 1e-3)                                               # 關鍵幀間隔照舊（每秒一個）
        self.assertEqual([f for f in os.listdir(self.pv) if f.endswith('.tmp.mp4')], [])
        edl = open(os.path.join(self.pv, 'timeline.edl'), encoding='utf-8').read()
        self.assertIn('black.mp4', edl)
        self.assertEqual([c for c in self.build() if self.enc_seconds(c)], [])                                                   # 第二次：沿用，不再編黑畫面

    def test_short_black_unchanged(self):
        self.project(8, 6)                                              # 只要 2 秒（畫面 6 秒、主混音 8 秒）：照以前一次編完
        cmds = self.build(); enc = [c for c in cmds if self.enc_seconds(c)]
        self.assertEqual(len(enc), 1); self.assertNotIn('-frames:v', enc[0]); self.assertEqual(self.enc_seconds(enc[0]), 3.0); self.assertFalse(any('-stream_loop' in c for c in cmds))
        dur, v, a = self.info(); self.assertGreaterEqual(dur, 2.0); self.assertEqual(int(v['nb_read_packets']), 3 * self.FPS)

    def test_falls_back_when_repeat_fails(self):
        self.project(60, 4)
        cmds = self.build(breakloop='1')                                 # 重複接那一步失敗 → 照以前整條編，預覽照樣做得出來
        self.assertEqual(max(self.enc_seconds(c) for c in cmds), 57.0)
        dur, v, a = self.info(); self.assertGreaterEqual(dur, 56.0); self.assertEqual(int(v['nb_read_packets']), 57 * self.FPS)
        self.assertEqual([f for f in os.listdir(self.pv) if f.endswith('.tmp.mp4')], [])


# 假辨識（同 test_asr_resume）：主混音每個取樣值＝時間（百分之一秒），每 5 秒一句（k*5+0.5～k*5+4.1，四個字）。另外記下 numpy rfft 的長度。
WRAP = r'''
import os, runpy, sys, types, wave, struct
from types import SimpleNamespace as NS
import numpy as np
core = sys.argv[1]; sys.path.insert(0, core)
_rfft = np.fft.rfft
def rfft(x, n=None, *a, **k):
    with open(os.environ['PERF77_FFT'], 'a') as f: f.write('%d\n' % (n or len(x)))
    return _rfft(x, n, *a, **k)
np.fft.rfft = rfft

class Model:
    def transcribe(self, wav, vad_filter=True, **k):
        w = wave.open(wav); n = w.getnframes(); off = struct.unpack('<h', w.readframes(1))[0] / 100.0; dur = n / 16000.0; w.close()
        def gen():
            for i in range(int((off + dur) // 5) + 1):
                ws = [(i * 5 + 0.5 + j * 0.9, i * 5 + 1.3 + j * 0.9, '字%d_%d ' % (i, j)) for j in range(4)]
                ws = [x for x in ws if x[0] >= off - 0.01 and x[1] <= off + dur]
                if ws: yield NS(start=ws[0][0] - off, end=ws[-1][1] - off, text=''.join(x[2] for x in ws), words=[NS(start=a - off, end=b - off, word=t) for a, b, t in ws])
        return gen(), NS(duration=dur, language='zh')

sys.modules['asr'] = types.SimpleNamespace(NO_CUDA=False, load=lambda tools, model=None, repo=None: (Model(), 'cuda'))
sys.modules['asr_qwen'] = types.SimpleNamespace(available=lambda: (False, '測試'), fast_available=lambda: (False, '測試'))
sys.argv = ['talk_transcribe_mix.py'] + sys.argv[2:]
runpy.run_path(os.path.join(core, 'talk_transcribe_mix.py'), run_name='__main__')
'''


class Transcript(unittest.TestCase):
    """逐字稿：分句用的『聲音先到誰的麥』算得快、結果不變；16 kHz 暫存聲音跑完要收掉。"""
    SEC = 60

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='perf77tx_'); self.tmp = os.path.join(self.d, 'tmp'); os.makedirs(self.tmp)
        self.wrap = os.path.join(self.d, 'wrap.py'); open(self.wrap, 'w', encoding='utf-8').write(WRAP); self.fft = os.path.join(self.d, 'fft.txt')
        self.p = os.path.join(self.d, 'proj'); os.makedirs(self.p)
        with wave.open(os.path.join(self.p, 'mix.wav'), 'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
            w.writeframes(b''.join((i // 160).to_bytes(2, 'little', signed=True) for i in range(16000 * self.SEC)))

    def tearDown(self): shutil.rmtree(self.d, ignore_errors=True)

    def mics(self, late=240):
        """兩支麥收到同一個人的聲音，「早」那支比「晚」那支早 late 個取樣點（48 kHz、5 ms）：音量一樣大，只能靠到達時間分。"""
        rnd = random.Random(3); sr = 48000; n = sr * self.SEC; x = [0] * n
        for k in range(self.SEC // 5):
            for i in range(int((k * 5 + 0.4) * sr), int((k * 5 + 4.3) * sr)): x[i] = int(rnd.uniform(-1, 1) * 9000)
        for name, sh in (('晚', late), ('早', 0)):
            with wave.open(os.path.join(self.p, name + '.wav'), 'wb') as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(struct.pack('<%dh' % n, *([0] * sh + x[:n - sh])))
        return [{'name': s, 'audio': {'file': os.path.join(self.p, s + '.wav')}} for s in ('晚', '早')]

    def run_tx(self, speakers=()):
        json.dump({'language': 'zh', 'podcast': {'main_audio': {'file': os.path.join(self.p, 'mix.wav')}, 'speakers': list(speakers), 'start_s': 0.0},
                   'talk': {'transcript': {'engine': 'whisper', 'align_words': False, 'zh_variant': '不轉換', 'opening_window_s': 10.0}}}, open(os.path.join(self.p, 'project.json'), 'w', encoding='utf-8'), ensure_ascii=False)
        env = dict(os.environ, EDITDESK_MODELS_DIR=os.path.join(self.d, 'models'), PERF77_FFT=self.fft, TMP=self.tmp, TEMP=self.tmp, TMPDIR=self.tmp)
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', self.wrap, os.path.join(ROOT, 'core'), '--project', self.p], capture_output=True, text=True, encoding='utf-8', env=env)
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-1500:])
        return r.stdout

    def test_arrival_vote_fast_and_same_answer(self):
        out = self.run_tx(self.mics())
        tx = lambda s: json.load(open(os.path.join(self.p, 'talk', 'transcript_%s.json' % s), encoding='utf-8'))
        self.assertEqual((len(tx('早')), len(tx('晚'))), (self.SEC // 5, 0), out[-600:])      # 每一句都判給聲音先到的那支麥
        m = re.search(r'備援 (\d+)、到達時間改判 (\d+)', out); self.assertTrue(m and int(m.group(1)) == self.SEC // 5 and int(m.group(2)) >= 1, out[-600:])   # 音量分不出來 → 每句都比到達時間
        sizes = [int(x) for x in open(self.fft).read().split()]
        self.assertEqual(len(sizes), 2 * (self.SEC // 5))                              # 每句每支麥只轉一次（以前每一對各轉一次）
        self.assertTrue(all(n & (n - 1) == 0 for n in sizes), sorted(set(sizes)))       # 長度是 2 的次方（以前是 2×取樣數，含大質因數時慢十倍）

    def test_no_temp_audio_left_behind(self):
        old = os.path.join(self.tmp, 'atro_asr_old'); new = os.path.join(self.tmp, 'atro_asr_new'); other = os.path.join(self.tmp, 'someone_else')
        for q in (old, new, other):
            os.makedirs(q); open(os.path.join(q, 'a.wav'), 'w').write('x')
        t = __import__('time').time() - 3 * 86400; os.utime(old, (t, t)); os.utime(other, (t, t))
        self.run_tx()
        left = sorted(os.listdir(self.tmp))
        self.assertEqual(left, ['atro_asr_new', 'someone_else'])                         # 這次的暫存收掉了、三天前沒收到的也清了；別人的、還在用的（兩天內）不動


class MoreProxies(unittest.TestCase):
    """續錄檔（同一台攝影機重開之後的檔）也要有代理檔：以前只做每台第一支，重開之後的部分在編輯器裡一直播 4K 原檔。"""
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='perf77px_'); self.m = os.path.join(self.d, 'media'); os.makedirs(self.m); self.p = os.path.join(self.d, 'proj'); os.makedirs(self.p)
        for n, sec in (('A1.mp4', 6), ('A2.mp4', 5), ('A3.mp4', 4), ('B1.mp4', 6)): self.video(n, sec)
        open(os.path.join(self.m, 'bad.mp4'), 'wb').close()               # 0 位元組：做不出代理
        ff('-f', 'lavfi', '-i', 'sine=d=30', os.path.join(self.m, 'mix.wav'))
        C.save_json(os.path.join(self.p, 'project.json'), {'media': {'dir': self.m}, 'output': {'width': 320, 'height': 180, 'fps_num': 10, 'fps_den': 1}, 'podcast': {
            'main_audio': {'file': os.path.join(self.m, 'mix.wav')}, 'wide': {'camera': 'A1.mp4', 'offset_s': 0.0},
            'speakers': [{'name': 'S', 'camera': 'B1.mp4', 'camera_offset_s': 0.0}],
            'cameras': [{'file': 'A2.mp4', 'offset_s': -8.0, 'role': 'more', 'of': 'A1.mp4'}, {'file': 'A3.mp4', 'offset_s': None, 'role': 'more', 'of': 'A1.mp4'},
                        {'file': 'bad.mp4', 'offset_s': -20.0, 'role': 'more', 'of': 'A1.mp4'}]}}, ensure_ascii=False)

    def tearDown(self): shutil.rmtree(self.d, ignore_errors=True)

    def video(self, name, sec): ff('-f', 'lavfi', '-i', 'testsrc2=s=320x180:r=10:d=%d' % sec, '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', os.path.join(self.m, name))

    def px(self, *a):
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'make_proxies.py'), '--project', self.p, '--height', '90', '--no-grid'] + list(a), capture_output=True, text=True, encoding='utf-8', errors='replace')
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-900:])
        return r.stdout, json.load(open(os.path.join(self.p, 'proxy', 'proxies.json'), encoding='utf-8')) if os.path.exists(os.path.join(self.p, 'proxy', 'proxies.json')) else None

    def test_continuation_files_get_proxies(self):
        out, j = self.px('--more'); self.assertIn('不需要代理', out); self.assertIsNone(j)           # 主檔還沒做：第二階段不搶先
        out, j = self.px(); self.assertEqual(sorted(c['source'] for c in j['cams']), ['A1.mp4', 'B1.mp4']); self.assertFalse(j.get('more'))
        cams = json.dumps(j['cams'])
        out, j = self.px('--more'); rows = {x['source']: x for x in j['more']}
        self.assertEqual(sorted(rows), ['A2.mp4', 'bad.mp4'])                                        # 還沒對上位置的 A3 不做
        self.assertEqual(rows['A2.mp4']['of'], 'A1.mp4'); self.assertTrue(os.path.getsize(os.path.join(self.p, rows['A2.mp4']['proxy'])) > 0)
        self.assertAlmostEqual(rows['A2.mp4']['duration_s'], 5.0, delta=0.3)
        self.assertIsNone(rows['bad.mp4']['proxy']); self.assertTrue(rows['bad.mp4']['error']); self.assertIn('做不出來', out)
        self.assertEqual(json.dumps(j['cams']), cams)                                                # 主檔那一段原樣
        out, j2 = self.px('--more'); self.assertIn('不需要代理', out); self.assertNotIn('做不出來', out); self.assertEqual(j2['more'], j['more'])   # 再跑：都有紀錄了，壞檔不重試
        self.video('bad.mp4', 3)                                                                     # 素材換成好的 → 補做
        out, j3 = self.px('--more'); r = {x['source']: x for x in j3['more']}['bad.mp4']
        self.assertTrue(r['proxy'] and os.path.exists(os.path.join(self.p, r['proxy'])))
        out, j4 = self.px(); self.assertEqual(j4.get('more'), j3['more'])                             # 主檔那一階段重跑：續錄檔的紀錄照留
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'edl_build.py'), '--project', self.p], capture_output=True, text=True, encoding='utf-8', errors='replace')
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-900:])
        edl = ''.join(open(os.path.join(self.p, 'preview', f), encoding='utf-8').read() for f in os.listdir(os.path.join(self.p, 'preview')) if f.endswith('.edl'))
        a2 = os.path.basename({x['source']: x for x in j4['more']}['A2.mp4']['proxy'])
        self.assertIn(a2, edl); self.assertNotIn('media/A2.mp4', edl)                                # 預覽播續錄檔的代理，不是原檔


class Export(unittest.TestCase):
    """輸出 MP4：剪口很多（長節目移除贅字後）時，聲音那條濾鏡不能整串放在命令列（Windows 上限 32767 字元 → WinError 206，而且是整支影像編完才失敗）。"""
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp(prefix='perf77ex_'); cls.m = os.path.join(cls.d, 'media'); os.makedirs(cls.m)
        ff('-f', 'lavfi', '-i', 'testsrc2=s=160x90:r=24000/1001:d=30', '-f', 'lavfi', '-i', 'sine=f=300:r=48000:d=30', '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', os.path.join(cls.m, 'A.MP4'))

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.d, ignore_errors=True)

    def export(self, name, pieces):
        p = os.path.join(self.d, name); os.makedirs(os.path.join(p, 'speaker_switch'))
        json.dump({'mode': 'PODCAST', 'output': {'width': 160, 'height': 90, 'fps_num': 24000, 'fps_den': 1001}, 'media': {'dir': self.m},
                   'podcast': {'cameras': [{'file': 'A.MP4'}], 'main_audio': {'file': os.path.join(self.m, 'A.MP4')}}}, open(os.path.join(p, 'project.json'), 'w', encoding='utf-8'), ensure_ascii=False)
        ap = [{'src_s': round(0.3 + (i * 0.09) % 28, 4), 'frames': 2} for i in range(pieces)]
        json.dump({'clips': [{'id': 1, 'source': 'A.MP4', 'in_s': 0.3, 'frames': 2 * pieces}], 'audio_pieces': ap}, open(os.path.join(p, 'speaker_switch', 'cutlist_final.json'), 'w', encoding='utf-8'))
        out = os.path.join(self.d, name + '.mp4')
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'export_mp4.py'), '--project', p, '--out', out, '--limit', '1'], capture_output=True, text=True, encoding='utf-8', errors='replace',
                           env=dict(os.environ, EDITDESK_REEL_ENC='cpu', EDITDESK_LANG='zh'))
        return r, out, os.path.join(p, 'exports', '_mp4_segs')

    def test_many_cuts_audio_filter_goes_to_a_file(self):
        r, out, segd = self.export('many', 320)                           # 320 處＝濾鏡約 3.5 萬字元
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-900:])
        self.assertTrue(os.path.exists(os.path.join(segd, 'audio_fc.txt')))
        self.assertGreater(os.path.getsize(os.path.join(segd, 'audio_fc.txt')), 32767)
        c = C.ts_check(out, (24000, 1001), FP, 640)
        self.assertTrue(c['ok'], c); self.assertLessEqual(abs(c['av_s']), 0.05)

    def test_few_cuts_command_unchanged(self):
        r, out, segd = self.export('few', 10)
        self.assertEqual(r.returncode, 0, (r.stdout + r.stderr)[-900:])
        self.assertFalse(os.path.exists(os.path.join(segd, 'audio_fc.txt')))  # 短的照舊放命令列


if __name__ == '__main__': unittest.main()
