"""-77 後續（2026-12-22）：② 聲音比畫面晚開始的攝影機檔，偏移要是「畫面」的；③ 所有設備都停錄的空檔不留空白。需要 ffmpeg＋numpy（App 的 venv）。
python -I -X utf8 tests/test_sync_lag.py        （SYNC_CORE=<別版的 core> 可拿舊版來比：該紅）
真值一律從「世界時間」（每支檔第一個畫面是第幾秒拍的）獨立算，不拿專案裡的偏移來對。"""
import os, shutil, subprocess, sys, tempfile, unittest
import xml.etree.ElementTree as ET
from fractions import Fraction
from urllib.parse import unquote
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_sync_bigoffset as B
from test_sync_bigoffset import C, CORE, FF, PY, R2, R3
import numpy as np


def late(sc, path, chans, a, b, lag):
    """世界 a～b 秒的影片（第一個畫面＝a），聲音晚 lag 秒才開始錄（a+lag～b）"""
    sc.write(path + '.wav', chans, a + lag, b)
    subprocess.run([FF, '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=blue:s=64x36:r=24:d=%g' % (b - a), '-itsoffset', '%g' % lag, '-i', path + '.wav', '-map', '0:v', '-map', '1:a', '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p']
                   + (['-c:a', 'pcm_s16le'] if path.endswith('.mov') else ['-c:a', 'aac', '-b:a', '96k']) + [path], check=True, capture_output=True); os.remove(path + '.wav')


def export(p, clips):
    """clips＝[(來源檔, 錄音機秒, 秒數)] → 真的跑三種交棒，回 [(哪一種, 檔名, 錄音機秒, 這一刻用到的檔案秒)]、{檔名: 多機位角度裡的開頭秒}、序列幀率"""
    P = C.load_json(os.path.join(p, 'project.json')); S = Fraction(C.fps(P)); fr = lambda s: int(round(s * S)); os.makedirs(os.path.join(p, 'speaker_switch'), exist_ok=True); cl = os.path.join(p, 'speaker_switch', 'cutlist_final.json')
    P.pop('intro', None); P['deliver'] = {'project': {'targets': ['fcp'], 'sequence_name': 'x', 'markers': False}}; C.save_json(os.path.join(p, 'project.json'), P, ensure_ascii=False)
    cs = [{'id': i + 1, 'source': f, 'src_s': t, 'frames': fr(d)} for i, (f, t, d) in enumerate(clips)]
    au = []
    for c in cs:                                                                     # 連續的併成一段（同 apply_cuts）
        if au and abs(au[-1]['src_s'] + float(au[-1]['frames'] / S) - c['src_s']) < 0.01: au[-1]['frames'] += c['frames']
        else: au.append({'src_s': c['src_s'], 'frames': c['frames']})
    C.save_json(cl, {'start_s': cs[0]['src_s'], 'markers': [], 'clips': cs, 'audio_pieces': au})
    for a in (['export_fcpxml.py'], ['export_fcpxml.py', '--multicam'], ['export_pr_stack.py', '--cutlist', cl]):
        r = subprocess.run([PY, '-I', '-X', 'utf8', os.path.join(CORE, a[0]), '--project', p] + a[1:], capture_output=True, text=True, encoding='utf-8', errors='replace'); assert r.returncode == 0, r.stdout[-1500:] + r.stderr[-1500:]
    def rec(pos):
        for c in cs:
            if pos < c['frames']: return c['src_s'] + float(pos / S)
            pos -= c['frames']
    ex = os.path.join(p, 'exports'); xs = sorted(os.listdir(ex)); name = lambda u: os.path.basename(unquote(u)); sec = lambda s: Fraction(s.rstrip('s')); out, ang = [], {}
    for x in xs:
        if not x.endswith(('.xml', '.fcpxml')): continue
        root = ET.parse(os.path.join(ex, x)).getroot()
        if x.endswith('.xml'):
            F = {f.get('id'): name(f.find('pathurl').text) for f in root.iter('file') if f.find('pathurl') is not None}
            out += [('Premiere', F[c.find('file').get('id')], rec(int(c.find('start').text)), float(int(c.find('in').text) / S)) for c in root.iter('clipitem')]
            continue
        A = {a.get('id'): (name(a.find('media-rep').get('src')), sec(a.get('start'))) for a in root.iter('asset')}
        if '_multicam' in x:
            for g in root.iter('mc-angle'):
                for c in g.findall('asset-clip'): ang[A[c.get('ref')][0]] = float(sec(c.get('offset')) - (sec(c.get('start')) - A[c.get('ref')][1]))
        else: out += [('FCPXML', A[c.get('ref')][0], rec(sec(c.get('offset')) * S), float(sec(c.get('start')) - A[c.get('ref')][1])) for c in root.iter('asset-clip') if c.get('lane')]
    return out, ang, float(S)


class Case(unittest.TestCase):
    DUR, SEED = 200.0, 4
    @classmethod
    def setUpClass(cls): cls.tmp = tempfile.mkdtemp(prefix='synclag_'); cls.sc = B.Scene(cls.DUR, cls.SEED)

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, True)

    def md(self, name): d = os.path.join(self.tmp, name + '_m'); os.makedirs(d); return d

    def run_sync(self, p):
        r, res, _ = B.sync(p); self.assertEqual(r.returncode, 0, r.stdout[-2500:] + r.stderr[-1500:]); return C.load_json(os.path.join(p, 'project.json')), res, r

    def handoff(self, p, clips, start, mixes=()):
        """start＝{檔名: 第一個畫面在錄音機時間的第幾秒（真值）}；交棒檔每一段用到的素材位置都要對得上"""
        rows, ang, S = export(p, clips); seen = set(); tol = 0.03 + 1.01 / S
        for kind, f, rec, at in rows:
            if f in mixes: self.assertAlmostEqual(at, rec, delta=tol, msg=(kind, f)); seen.add((kind, 'mix')); continue
            self.assertAlmostEqual(at, rec - start[f], delta=tol, msg='%s %s 錄音機 %.2f 秒' % (kind, f, rec)); seen.add((kind, f))
        base = min(ang[f] - start[f] for f in start); self.assertEqual(set(start) - set(ang), set())
        for f in start: self.assertAlmostEqual(ang[f] - start[f], base, delta=0.06 + 1.01 / S, msg='多機位 ' + f)      # 兩支檔的差＝兩份量測誤差（各 0.03）＋兩次取整（各半格）
        pc = C.load_json(os.path.join(p, 'project.json'))['podcast']; d = {f: (ang[f] + C.cam_sync(pc, f)[0]) * S for f in start}; self.assertLessEqual(max(d.values()) - min(d.values()), 1.01, '多機位角度跟專案偏移差超過一格：%s' % d)
        return seen


class Lag(Case):
    """② 聲音比畫面晚開始"""
    def test_cam_lag_and_envelope(self):
        """cam_lag＋包絡位置＝檔案時間（各種容器）；聲音沒晚＝0；畫面比聲音晚＝不算"""
        d = self.md('unit'); t = np.arange(16000 * 6) / 16000; w = os.path.join(d, 'x.wav'); import wave
        with wave.open(w, 'wb') as f: f.setnchannels(1); f.setsampwidth(2); f.setframerate(16000); f.writeframes((np.where(t > 1, 0.5 * np.sin(2 * np.pi * 440 * t), 0) * 32767).astype('<i2').tobytes())
        V = ['-f', 'lavfi', '-i', 'color=c=blue:s=64x36:r=24:d=6']; A = ['-i', w]
        for name, args, onset, late_ in (('zero.mp4', V + A, 1.0, False), ('a.mp4', V + ['-itsoffset', '0.36'] + A, 1.36, True), ('a.mov', V + ['-itsoffset', '0.14'] + A + ['-c:a', 'pcm_s16le'], 1.14, True),
                                         ('a.mkv', V + ['-itsoffset', '0.36'] + A, 1.36, True), ('a.ts', V + ['-itsoffset', '0.36'] + A, 1.36, True), ('v.mp4', ['-itsoffset', '0.36'] + V + A, 1.0, False)):
            p = os.path.join(d, name); subprocess.run([FF, '-nostdin', '-v', 'error', '-y'] + args + ['-map', '0:v', '-map', '1:a', '-pix_fmt', 'yuv420p'] + (['-b:a', '96k'] if name.endswith('.mp4') else []) + [p], check=True); lag = C.cam_lag(p); lv = C.track_levels(p, None, 0, FF)
            self.assertEqual(lag > 0, late_, (name, lag)); self.assertAlmostEqual(next(i for i, x in enumerate(lv) if x > -20) * C.FRAME_S + lag, onset, delta=0.025, msg=name)
        self.assertEqual(C.cam_lag(w), 0.0); self.assertEqual(C.cam_lag(os.path.join(d, 'none.mp4')), 0.0)

    def test_recorder_project(self):
        """錄音機當總混音，全景晚 0.36 秒、A 機晚 0.14 秒、B 機正常：偏移＝畫面的；交棒三種檔都對；波形與機位判斷讀的包絡跟著對"""
        md = self.md('rec'); sc = self.sc; j = lambda f: os.path.join(md, f); at = {'W.mp4': 12.0, 'A.mov': 7.5, 'B.mp4': 9.0}
        for m in ('micA', 'micB', 'mix'): sc.write(j(m + '.wav'), [m], 5, 195)
        late(sc, j('W.mp4'), R3, 12.0, 190, 0.36); late(sc, j('A.mov'), R3, 7.5, 188, 0.14); sc.write(j('B.mp4'), R3, 9.0, 192)
        p = B.project(self.tmp, md, 'rec', [{'name': n, 'camera': c, 'audio': {'file': j('mic%s.wav' % n)}} for n, c in (('A', 'A.mov'), ('B', 'B.mp4'))], 'W.mp4', main=j('mix.wav'))
        P, res, r = self.run_sync(p); pc = P['podcast']
        for f, a in at.items(): self.assertAlmostEqual(C.cam_sync(pc, f)[0], 5 - a, delta=0.025, msg=f)
        self.assertIn('av_lag_s', res['wide']); self.assertNotIn('av_lag_s', res['B']); self.assertNotIn('總混音是影片', r.stdout)
        start = {f: a - 5 for f, a in at.items()}
        seen = self.handoff(p, [('W.mp4', 20.0, 8), ('A.mov', 28.0, 8), ('B.mp4', 100.0, 8)], start, mixes=('mix.wav',)); self.assertEqual({k for k, f in seen if f == 'mix'}, {'Premiere', 'FCPXML'}); self.assertEqual(len(seen), 8)
        for t in C.level_targets(P, p):
            if not t['key'].startswith('cam:'): continue
            lv = C.target_levels(t); f = os.path.basename(t['src']); self.assertEqual(t['json'].endswith('_pic.json'), f != 'B.mp4'); self.assertTrue(os.path.exists(t['json']))
            self.assertAlmostEqual(C.env_locate(C.target_levels(C.level_targets(P, p)[0]), lv)['offset_s'], C.cam_sync(pc, f)[0], delta=0.03, msg=f)

    def test_video_as_main_mix_is_only_logged(self):
        """總混音就是一支聲音晚開始的影片：那支維持 0，別台跟它的畫面對齊，log 說明還沒修的部分"""
        md = self.md('vm'); sc = self.sc; j = lambda f: os.path.join(md, f)
        late(sc, j('W.mp4'), R3, 5.0, 190, 0.36); late(sc, j('A.mp4'), R3, 7.0, 188, 0.36); sc.write(j('B.mp4'), R3, 9.0, 192)
        p = B.project(self.tmp, md, 'vm', [{'name': 'A', 'camera': 'A.mp4', 'audio': {'file': ''}}, {'name': 'B', 'camera': 'B.mp4', 'audio': {'file': ''}}], 'W.mp4', main=j('W.mp4'))
        P, _res, r = self.run_sync(p); self.assertIn('總混音是影片「W.mp4」', r.stdout)
        for f, o in (('W.mp4', 0.0), ('A.mp4', -2.0), ('B.mp4', -4.0)): self.assertAlmostEqual(C.cam_sync(P['podcast'], f)[0], o, delta=0.025, msg=f)

    @unittest.skipUnless(C.am_available(), '略過：沒有自動混音引擎')
    def test_automix_from_late_camera(self):
        """自動混音、兩人的麥就是 A 機的左右聲道（晚 0.36 秒開始）：混好的聲音從第一個樣本算起 → A 機的畫面偏移不是 0，兩台都照畫面"""
        md = self.md('am'); sc = self.sc; j = lambda f: os.path.join(md, f); late(sc, j('A.mp4'), R2, 5.0, 190, 0.36); sc.write(j('W.mp4'), R3, 9.0, 192)
        p = B.project(self.tmp, md, 'am', [{'name': n, 'camera': 'A.mp4' if n == 'A' else '', 'audio': {'file': j('A.mp4'), 'channel': i}} for i, n in enumerate('AB')], 'W.mp4')
        P, _res, _r = self.run_sync(p)
        mix = C.track_levels(C.main_audio(P, p), None, None, FF); x = self.sc.src['lavA'] + self.sc.src['lavB']; n = len(x) // 320; w = 10 * np.log10((x[:n * 320].reshape(n, 320).astype(float) ** 2).mean(1) + 1e-7)
        t0 = -C.env_locate(list(w), mix)['offset_s']; self.assertAlmostEqual(t0, 5.3, delta=0.08)                                  # 混好的聲音第 0 秒是世界的第幾秒（AAC 前導也會解進來，所以不是剛好 5.36）
        for f, a in (('A.mp4', 5.0), ('W.mp4', 9.0)): self.assertAlmostEqual(C.cam_sync(P['podcast'], f)[0], t0 - a, delta=0.03, msg=f)


class Gap(Case):
    """③ 三機各重開一次、全部停過：最晚停的（A）跟最早重開的（B）不是同一台，沒有任何素材的只有 205～212 秒"""
    DUR = 440.0
    CAMS = {'W1.mp4': (10, 200), 'W2.mp4': (220, 430), 'A1.mp4': (40, 205), 'A2.mp4': (235, 425), 'B1.mp4': (25, 195), 'B2.mp4': (212, 420)}

    def test_all_stopped_gap_is_squeezed(self):
        md = self.md('gap'); j = lambda f: os.path.join(md, f)
        for f, (a, b) in self.CAMS.items(): self.sc.write(j(f), R2 if f[0] == 'A' else R3, a, b)
        p = B.project(self.tmp, md, 'gap', [{'name': 'A', 'camera': 'A1.mp4', 'audio': {'file': j('A1.mp4'), 'channel': 0}}, {'name': 'B', 'camera': 'B1.mp4', 'audio': {'file': j('A1.mp4'), 'channel': 1}}], 'W1.mp4', [(c + '2.mp4', c + '1.mp4') for c in 'WAB'], j('W1.mp4'))
        P, _res, r = self.run_sync(p); pc = P['podcast']; at = {f: -C.cam_sync(pc, f)[0] for f in self.CAMS}; w0 = at['W1.mp4']
        start = {f: a - 10 + w0 - (7 if f[1] == '2' else 0) for f, (a, _b) in self.CAMS.items()}                                 # 真值：後半整群往前 7 秒，各檔彼此的位置不變
        for f in at: self.assertAlmostEqual(at[f], start[f], delta=0.06, msg=f + '\n' + r.stdout[-1500:])
        iv = sorted((at[f], at[f] + b - a) for f, (a, b) in self.CAMS.items()); end = iv[0][1]
        for a, b in iv: self.assertLessEqual(a - end, 0.06, '時間軸有空白'); end = max(end, b)
        for c in 'WAB': self.assertGreaterEqual(at[c + '2.mp4'] - at[c + '1.mp4'], self.CAMS[c + '1.mp4'][1] - self.CAMS[c + '1.mp4'][0] - 0.01)      # 同一台不重疊
        J = {k['cam']: k for k in pc['cam_joins']}; self.assertAlmostEqual(J['W1.mp4']['gaps'][0], 13.0, delta=0.06); self.assertAlmostEqual(J['A1.mp4']['gaps'][0], 23.0, delta=0.06)
        self.handoff(p, [('W1.mp4', w0 + 100, 8), ('A1.mp4', w0 + 180, 30), ('B1.mp4', w0 + 300, 8)], start, mixes=('W1.cam.wav', 'main_aligned.wav', 'main_filled.wav'))      # 第二段跨過接縫；main_filled＝總混音停錄、別台還在收音的那幾秒補過分軌（77-g2），時間軸不變

    def test_layout_only(self):
        """cam_layout：只有一台續錄＝直接相接；兩群之間照整場最晚停／最早開接"""
        rng = np.random.default_rng(5); world = np.repeat(rng.uniform(-60, -20, 8000), 5); cut = lambda a, b: list(world[int(a * 50):int(b * 50)])
        for cams, gap in (({'W1': (10, 200), 'W2': (220, 430)}, 20), ({'W1': (10, 200), 'W2': (220, 430), 'A1': (40, 205), 'A2': (235, 425), 'B1': (25, 195), 'B2': (212, 420)}, 7)):
            pos, _g = C.cam_layout({f: cut(*v) for f, v in cams.items()}, {f: b - a for f, (a, b) in cams.items()}, [[c + '1', c + '2'] for c in 'WAB' if c + '1' in cams])
            for f, (a, _b) in cams.items(): self.assertAlmostEqual(pos[f] - pos['W1'], a - 10 - (gap if f[1] == '2' else 0), delta=0.03, msg=f)


class GapWin(Case):
    """Windows 實測 v4（2026-12-22）：總混音＝全景 A，A 停錄 199.9～259.8；B1 錄到 229.9、C1 錄到 249.9，兩台都比 A 晚重開；拍攝時間正確。
    三台全停只有 249.9～259.8＝9.9 秒；舊版把 A 的空檔 59.9 秒整段壓掉。"""
    DUR = 490.0
    CAMS = {'A_0101.mp4': (0, 199.9), 'A_0102.mp4': (259.8, 480), 'B_0201.mp4': (10, 229.9), 'B_0202.mp4': (300, 475), 'C_0301.mp4': (5, 249.9), 'C_0302.mp4': (320, 470)}

    def test_only_common_blank_is_removed(self):
        md = self.md('v4'); j = lambda f: os.path.join(md, f); D = B.datetime.timedelta
        for f, (a, b) in self.CAMS.items(): self.sc.write(j(f), R2 if f[0] == 'B' else R3, a, b, ctime=B.T0 + D(seconds=a))
        p = B.project(self.tmp, md, 'v4', [{'name': 'B', 'camera': 'B_0201.mp4', 'audio': {'file': j('B_0201.mp4'), 'channel': 0}}, {'name': 'C', 'camera': 'C_0301.mp4', 'audio': {'file': j('B_0201.mp4'), 'channel': 1}}], 'A_0101.mp4',
                      [('A_0102.mp4', 'A_0101.mp4'), ('B_0202.mp4', 'B_0201.mp4'), ('C_0302.mp4', 'C_0301.mp4')], j('A_0101.mp4'))
        P, _res, r = self.run_sync(p); pc = P['podcast']; at = {f: -C.cam_sync(pc, f)[0] for f in self.CAMS}; w0 = at['A_0101.mp4']
        start = {f: w0 + a - (9.9 if f[-5] == '2' else 0) for f, (a, _b) in self.CAMS.items()}
        for f in at: self.assertAlmostEqual(at[f], start[f], delta=0.06, msg=f + '\n' + r.stdout[-1500:])
        self.assertAlmostEqual(next(k for k in pc['cam_joins'] if k['cam'] == 'A_0101.mp4')['gaps'][0], 50.0, delta=0.06)      # A 停錄 59.9 秒，其中 50 秒有 B 或 C 在錄
        self.handoff(p, [('A_0101.mp4', w0 + 150, 8), ('C_0301.mp4', w0 + 235, 30), ('B_0201.mp4', w0 + 350, 8)], start, mixes=('A_0101.cam.wav', 'main_aligned.wav', 'main_filled.wav'))      # 第二段跨過接縫；main_filled＝總混音停錄、別台還在收音的那幾秒補過分軌（77-g2），時間軸不變


class Head(Case):
    """總混音比分軌早開錄 56.76 秒（Windows 實測 2026-12-22）：前面那段要留著，時間軸從總混音開頭算；以前 main_aligned.wav 把它裁掉"""
    DUR = 260.0

    def check(self, p, start, mics, total, mixf, cams):
        P, res, _r = self.run_sync(p); pc = P['podcast']; self.assertEqual(pc['main_audio']['offset_s'], 0.0); self.assertAlmostEqual(res['main_audio']['head_s'], 56.76, delta=0.03); self.assertEqual(pc['start_s'], 0.0)
        mix = C.main_audio(P, p); lv = C.track_levels(mix, None, None, FF); self.assertAlmostEqual(len(lv) * C.FRAME_S, total, delta=0.1)                      # 一秒都沒裁
        self.assertGreater(max(lv[:50 * 50]), -40)                                                                                                         # 前 50 秒有聲音
        for f, t in start.items(): self.assertAlmostEqual(-C.cam_sync(pc, f)[0], t, delta=0.03, msg=f)
        for sp in pc['speakers']:                                                                                                                         # 分軌對齊檔：前面靜音、之後跟總混音同一時刻
            self.assertAlmostEqual(sp['audio']['offset_s'], -mics, delta=0.03); a = C.spk_audio(P, p, sp); l2 = C.track_levels(a['file'], a['channel'], a['stream'], FF)
            self.assertLess(max(l2[:int((mics - 0.1) * 50)]), -100); self.assertAlmostEqual(C.env_locate(lv, l2)['offset_s'], 0.0, delta=0.03)
        rows, _ang, S = export(p, cams); m = [(k, rec, at) for k, f, rec, at in rows if f == mixf]; self.assertEqual({k for k, *_ in m}, {'Premiere', 'FCPXML'})
        for k in ('Premiere', 'FCPXML'): self.assertAlmostEqual(min(rec for q, rec, _a in m if q == k), 0.0, delta=0.001)                                    # 交棒檔第 0 格就有總混音
        self.handoff(p, cams, start, mixes=(mixf,)); return P

    def test_camera_as_main_mix(self):
        """總混音＝全景相機 A，分軌＝B 機左右聲道；舊版對過的專案重跑：時間對映 +56.76 秒，再跑一次不變"""
        md = self.md('hc'); j = lambda f: os.path.join(md, f)
        for f, ch, a, b in (('A.mp4', R3, 3, 253), ('B.mp4', R2, 59.76, 250), ('C.mp4', R3, 70, 248)): self.sc.write(j(f), ch, a, b)
        p = B.project(self.tmp, md, 'hc', [{'name': n, 'camera': c, 'audio': {'file': j('B.mp4'), 'channel': i}} for i, (n, c) in enumerate((('B', 'B.mp4'), ('C', 'C.mp4')))], 'A.mp4', main=j('A.mp4'))
        pj = os.path.join(p, 'project.json'); P = C.load_json(pj); P['podcast']['main_audio']['offset_s'] = 56.76; C.save_json(pj, P); C.save_json(os.path.join(p, 'talk', 'transcript_mix.json'), [])
        P = self.check(p, {'A.mp4': 0.0, 'B.mp4': 56.76, 'C.mp4': 67.0}, 56.76, 250.0, 'A.mp4', [('A.mp4', 0.0, 20), ('B.mp4', 100.0, 8), ('C.mp4', 108.0, 8)])
        g, = C.load_json(os.path.join(p, 'talk', 'time_map.json'))['segs']; self.assertAlmostEqual(g['shift'], 56.76, delta=0.001)
        P2, _res, _r = self.run_sync(p); self.assertEqual(P2['podcast']['speakers'], P['podcast']['speakers']); m = C.load_json(os.path.join(p, 'talk', 'time_map.json')); self.assertEqual(m['segs'], []); self.assertAlmostEqual(m['origin'], 56.76, delta=0.001)      # 逐字稿那邊還沒讀走：留著

    def test_old_project_manual_edits_follow_origin(self):
        """舊版對過的專案（總混音 +56.76、分軌 0）有手動剪口與換機位 → 重跑對齊＝座標原點平移：全部跟著移、畫面與聲音對位不變；逐字稿那邊不重複移"""
        md = self.md('ho'); j = lambda f: os.path.join(md, f); W = lambda p, *q: os.path.join(p, *q)
        for f, ch, a, b in (('A.mp4', R3, 3, 253), ('B.mp4', R2, 59.76, 250), ('C.mp4', R3, 70, 248)): self.sc.write(j(f), ch, a, b)
        with open(j('D.mp4'), 'wb'): pass                                                                                # 讀不了的檔：沒有重新量，也要跟著原點
        p = B.project(self.tmp, md, 'ho', [{'name': n, 'camera': c, 'audio': {'file': j('B.mp4'), 'channel': i}} for i, (n, c) in enumerate((('B', 'B.mp4'), ('C', 'C.mp4')))], 'A.mp4', main=j('A.mp4'), cameras=[{'file': 'B.mp4', 'offset_s': 0.0}, {'file': 'C.mp4', 'offset_s': -10.24}])
        pj = W(p, 'project.json'); P = C.load_json(pj); pc = P['podcast']; pc['main_audio']['offset_s'] = 56.76; pc['wide']['offset_s'] = 56.76; pc['start_s'] = -56.76
        pc['speakers'][0]['camera_offset_s'] = 0.0; pc['speakers'][1]['camera_offset_s'] = -10.24; pc['speakers'].append({'name': 'D', 'camera': 'D.mp4', 'camera_offset_s': -20.0}); pc['sync_fix'] = {'D': {'mode': 'offset', 'offset_s': -20.0}}
        P.setdefault('talk', {})['apply'] = {'overrides': [{'src_a': 60.0, 'src_b': 70.0, 'cam': 'wide', 'seam': 1, 'repl': [{'src_a': 61.0, 'src_b': 62.0, 'cam': 'B'}]}, [150.0, 155.0, 'B']]}; C.save_json(pj, P)
        seg = lambda s, t: {'s': s, 'e': s + 1.0, 't': t, 'w': [[s, s + 1.0, t]]}
        for n in ('mix', 'B'): C.save_json(W(p, 'talk', 'transcript_%s.json' % n), [seg(30.0, '甲'), seg(40.0, '乙')])
        C.save_json(W(p, 'talk', 'manual_cuts.json'), [{'src_a': 30.0, 'src_b': 31.0, 'action': 'remove', 'source': 'manual', 'from': 'transcript'}, {'src_a': 80.0, 'src_b': 82.5, 'action': 'remove', 'source': 'manual', 'exact': True, 'from': 'timeline'}, {'src_a': 90.0, 'src_b': 91.0, 'action': 'keep', 'source': 'manual'}])
        C.save_json(W(p, 'speaker_switch', 'timeline_edits.json'), [{'op': 'roll', 'src': 31.0, 'delta': 3}, {'op': 'split', 'src': 100.0}])
        cut = {'start_s': -56.76, 'clips': [{'id': 1, 'source': 'B.mp4', 'in_s': 100.0, 'src_s': 100.0, 'frames': 240, 'camera': 'B'}], 'audio_pieces': [{'src_s': 100.0, 'frames': 240}], 'cuts_applied': [[30.0, 31.0]]}
        C.save_json(W(p, 'speaker_switch', 'cutlist_final.json'), cut)
        tr = lambda *a: subprocess.run([B.PY, '-I', '-X', 'utf8', os.path.join(B.CORE, 'talk_transcribe_mix.py'), '--project', p, '--retime'] + list(a), capture_output=True, text=True, encoding='utf-8')
        r = tr(); self.assertEqual(r.returncode, 0, r.stderr[-800:]); P, _res, r = self.run_sync(p); self.assertIn('原點移了', r.stdout)
        def check(P, d=56.76):
            near = lambda a, b, m='': self.assertAlmostEqual(a, b, delta=0.03, msg=m); mc = C.load_json(W(p, 'talk', 'manual_cuts.json')); pc = P['podcast']
            for m, (a, b) in zip(mc, ((30.0, 31.0), (80.0, 82.5), (90.0, 91.0))): near(m['src_a'], a + d, m); near(m['src_b'], b + d, m)
            o, old = P['talk']['apply']['overrides']; near(o['src_a'], 60 + d); near(o['src_b'], 70 + d); near(o['repl'][0]['src_a'], 61 + d); near(old[0], 150.0, '時間軸秒：開頭本來就從總混音算，不動')
            for h, s in zip(C.load_json(W(p, 'speaker_switch', 'timeline_edits.json')), (31.0, 100.0)): near(h['src'], s + d)
            near(pc['speakers'][2]['camera_offset_s'], -20.0 - d, '讀不了的檔'); near(pc['sync_fix']['D']['offset_s'], -20.0 - d); near(pc['cameras'][1]['offset_s'], pc['speakers'][1]['camera_offset_s'])
            cl = C.load_json(W(p, 'speaker_switch', 'cutlist_final.json')); near(cl['start_s'], pc['start_s']); near(cl['audio_pieces'][0]['src_s'], 100 + d); self.assertEqual(cl['clips'][0]['in_s'], 100.0)
            near(cl['clips'][0]['src_s'] + C.cam_sync(pc, 'B.mp4')[0], cl['clips'][0]['in_s'], '畫面對位'); near(cl['audio_pieces'][0]['src_s'] + pc['main_audio']['offset_s'], 100 + 56.76, '總混音檔裡的位置')
        check(P); r = tr(); self.assertIn('cuts_unmoved=0', r.stdout, r.stderr[-800:]); check(P)
        self.assertAlmostEqual(C.load_json(W(p, 'talk', 'transcript_B.json'))[0]['s'], 86.76, delta=0.03); self.assertNotIn('origin', C.load_json(W(p, 'talk', 'time_map.json')))
        P, _res, r = self.run_sync(p); self.assertNotIn('原點移了', r.stdout); tr(); check(P); self.assertAlmostEqual(C.load_json(W(p, 'talk', 'transcript_B.json'))[0]['s'], 86.76, delta=0.03)      # 再跑一次都不變

    def test_recorder_as_main_mix(self):
        """總混音是錄音機的檔也一樣"""
        md = self.md('hr'); j = lambda f: os.path.join(md, f); self.sc.write(j('mix.wav'), ['mix'], 3, 253); self.sc.write(j('cam.mp4'), R3, 10, 250)
        for m in ('micA', 'micB'): self.sc.write(j(m + '.wav'), [m], 59.76, 252)
        p = B.project(self.tmp, md, 'hr', [{'name': 'A', 'camera': '', 'audio': {'file': j('micA.wav')}}, {'name': 'B', 'camera': '', 'audio': {'file': j('micB.wav')}}], 'cam.mp4', main=j('mix.wav'))
        self.check(p, {'cam.mp4': 7.0}, 56.76, 250.0, 'mix.wav', [('cam.mp4', 0.0, 20), ('cam.mp4', 100.0, 8)])


if __name__ == '__main__': unittest.main(verbosity=1)
