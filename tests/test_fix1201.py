# -*- coding: utf-8 -*-
"""fix1201（rev1201 審查的 R1／R2／Y1／Y3）：python -I -X utf8 tests/test_fix1201.py   （要 numpy＋ffmpeg）
R1 訪談 MP4：機位在子資料夾時，機位調色／構圖要照 source（含子資料夾）查，不是檔名
R2 f6join：兩台錄音機的續錄第一段同名（A/、B/）→ 串好的檔不互蓋；不同名＝檔名跟以前一樣
Y1 talk_master：聲音處理分析失敗要印 ⚠
Y3 track_activity：32-bit float 低電平講話（約 −48 dB）不算無聲；真的無聲（−85）仍算"""
import contextlib, io, json, os, shutil, struct, subprocess, sys, tempfile, unittest
import numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core')); sys.path.insert(0, os.path.join(ROOT, 'tests'))
import common as C
T = C.load_tools(); FF = T.get('ffmpeg', 'ffmpeg')
SR = 48000
os.environ['EDITDESK_PROJECTS'] = tempfile.mkdtemp(prefix='fix1201_projs_')   # new_project 一匯入就會建空白專案；放暫存


def sh(a): return subprocess.run(a, check=True, capture_output=True)


def wav(path, x, float32=False):
    """單聲道 WAV（16-bit PCM 或 32-bit float）；x＝float 陣列"""
    ch = lambda cid, b: cid + struct.pack('<I', len(b)) + b + (b'\0' if len(b) & 1 else b'')
    if float32: fmt = struct.pack('<HHIIHH', 3, 1, SR, SR * 4, 4, 32); data = np.asarray(x, '<f4').tobytes()
    else: fmt = struct.pack('<HHIIHH', 1, 1, SR, SR * 2, 2, 16); data = (np.clip(x, -1, 1) * 32767).astype('<i2').tobytes()
    body = ch(b'fmt ', fmt) + ch(b'data', data)
    open(path, 'wb').write(b'RIFF' + struct.pack('<I', 4 + len(body)) + b'WAVE' + body)


def speech(dur, db, seed=1):
    """間歇的講話（RMS 約 db dBFS）＋極小底噪"""
    rng = np.random.default_rng(seed); n = int(dur * SR); x = rng.normal(0, 1e-5, n); t = 0.3
    while t < dur:
        L = 0.8 + rng.random(); a, b = int(t * SR), min(n, int((t + L) * SR)); k = np.arange(b - a)
        s = np.sin(2 * np.pi * (150 + 30 * seed) * k / SR) * (1 + .5 * np.sin(2 * np.pi * 4 * k / SR)); x[a:b] += s / np.sqrt((s ** 2).mean()) * 10 ** (db / 20); t += L + .6 + rng.random()
    return x


class R1(unittest.TestCase):
    """機位放在子資料夾（A/C0001.MP4）：調色（黑白）要套到 MP4 輸出；沒調色的對照機有顏色"""
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp(prefix='fix1201_r1_'); cls.M = os.path.join(cls.d, 'media'); cls.P = os.path.join(cls.d, 'p')
        for k in ('A', 'B'):
            os.makedirs(os.path.join(cls.M, k))
            sh([FF, '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=s=320x180:r=24:d=3', '-f', 'lavfi', '-i', 'sine=f=300:d=3', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', os.path.join(cls.M, k, 'C0001.MP4')])
        os.makedirs(os.path.join(cls.P, 'speaker_switch')); cls.write()

    @classmethod
    def write(cls, **pcx):
        pc = {'cameras': [{'file': 'A/C0001.MP4'}, {'file': 'B/C0001.MP4'}], 'main_audio': {'file': os.path.join(cls.M, 'A', 'C0001.MP4')}}; pc.update(pcx)
        spec = {'mode': 'PODCAST', 'output': {'width': 320, 'height': 180, 'fps_num': 24, 'fps_den': 1}, 'media': {'dir': cls.M}, 'podcast': pc}
        json.dump(spec, open(os.path.join(cls.P, 'project.json'), 'w', encoding='utf-8'), ensure_ascii=False)
        json.dump({'clips': [{'id': 1, 'source': 'A/C0001.MP4', 'in_s': 0.0, 'frames': 36}, {'id': 2, 'source': 'B/C0001.MP4', 'in_s': 0.0, 'frames': 36}]}, open(os.path.join(cls.P, 'speaker_switch', 'cutlist_final.json'), 'w', encoding='utf-8'))

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.d, ignore_errors=True)

    def _exp(self, out):
        env = dict(os.environ, EDITDESK_REEL_ENC='cpu')
        r = subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'core', 'export_mp4.py'), '--project', self.P, '--limit', '2', '--out', os.path.join(self.d, out)], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=300, env=env)
        self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1500:])

    def _sat(self, f, t):
        raw = sh([FF, '-v', 'error', '-ss', '%.3f' % t, '-i', os.path.join(self.d, f), '-frames:v', '1', '-vf', 'scale=64:36,format=rgb24', '-f', 'rawvideo', '-']).stdout
        px = [raw[i:i + 3] for i in range(0, len(raw) - 2, 3)]; return sum(max(p) - min(p) for p in px) / max(1, len(px))

    def _segs(self): return sorted(f for f in os.listdir(os.path.join(self.P, 'exports', '_mp4_segs')) if f.startswith('seg'))

    def test_color_with_subdir_source(self):
        shutil.rmtree(os.path.join(self.P, 'exports'), ignore_errors=True); self.write(); self._exp('a.mp4')
        self.assertGreater(self._sat('a.mp4', .5), 20); self.assertGreater(self._sat('a.mp4', 2.0), 20)
        self.write(cam_colors={'A/C0001.MP4': {'preset': 'bw'}}); shutil.rmtree(os.path.join(self.P, 'exports'), ignore_errors=True); self._exp('b.mp4')
        self.assertLess(self._sat('b.mp4', .5), 3, 'A 機（子資料夾）調黑白 → 第 1 段彩度≈0（修前：用檔名查不到、仍是原色）')
        self.assertGreater(self._sat('b.mp4', 2.0), 20, 'B 機沒調色＝原色')

    def test_frame_with_subdir_source(self):
        """構圖同病：cam_frames 的鍵是 source；A 機有構圖 → 只有第 1 段的段名變"""
        shutil.rmtree(os.path.join(self.P, 'exports'), ignore_errors=True); self.write(); self._exp('c.mp4'); s0 = self._segs()
        self.write(cam_frames={'A/C0001.MP4': {'zoom': 1.3, 'x': 0, 'y': 0}}); self._exp('d.mp4'); s1 = self._segs()
        new = [x for x in s1 if x not in s0]; self.assertEqual(len(new), 1, (s0, s1)); self.assertTrue(new[0].startswith('seg0001_'), new)
        self.assertIn([x for x in s0 if x.startswith('seg0002_')][0], s1, 'B 機沒構圖＝段名不變')


class R2(unittest.TestCase):
    """兩台錄音機各在 A/、B/，續錄檔檔名一樣：串好的檔要分開"""
    def _items(self, rels):
        its = []
        for r in rels:
            m = r.endswith('_0002.WAV')
            its.append({'rel': r, 'role': 'more' if m else 'speaker', 'speaker': '' if m else ('甲' if r.startswith('A/') else '乙'), 'channel': None, 'stream': None, 'of': (r.split('/')[0] + '/240101_0001.WAV') if m else None})
        return its

    def _build(self, d, kinds):
        import new_project as NP
        M = os.path.join(d, 'media'); J = os.path.join(d, 'audio'); os.makedirs(J); rels = []
        for k, sd in kinds:
            os.makedirs(os.path.join(M, k))
            for n in ('0001', '0002'): wav(os.path.join(M, k, '240101_%s.WAV' % n), speech(2, -20, sd * 10 + int(n))); rels.append('%s/240101_%s.WAV' % (k, n))
        spec = {'media': {'dir': M}, 'podcast': {}, 'deliver': {'project': {}}}; NP.build_talk_assign(spec, M, self._items(rels), [], rels, J)
        return [s['audio']['file'] for s in spec['podcast']['speakers']], J

    def test_same_name_two_recorders(self):
        d = tempfile.mkdtemp(prefix='fix1201_r2_')
        try:
            files, J = self._build(d, (('A', 1), ('B', 2)))
            self.assertEqual(len(files), 2); self.assertEqual(len(set(files)), 2, '兩位講話者不能指到同一支串好的檔：%s' % files)
            raws = [open(f, 'rb').read() for f in files]; self.assertNotEqual(raws[0], raws[1], '各是各的錄音機')
        finally: shutil.rmtree(d, True)

    def test_unique_name_unchanged(self):
        """只有一組續錄：串好的檔名＝以前（只用檔名），舊專案相容"""
        d = tempfile.mkdtemp(prefix='fix1201_r2b_')
        try:
            files, J = self._build(d, (('A', 1),))
            self.assertEqual(files[0].replace('\\', '/').rsplit('/', 1)[-1], '240101_0001.WAV')
        finally: shutil.rmtree(d, True)


class Y1(unittest.TestCase):
    def test_talk_master_warns(self):
        import reel_audio
        o1, o2 = reel_audio.bus_on, reel_audio.talk_analyze
        reel_audio.bus_on = lambda spec: True; reel_audio.talk_analyze = lambda *a, **k: {'ok': False, 'errors': ['量不到響度（可能整段都是靜音）']}
        try:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf): r = reel_audio.talk_master({}, '.')
            self.assertEqual(r, ''); self.assertIn('⚠', buf.getvalue()); self.assertIn('量不到響度', buf.getvalue())
            reel_audio.talk_analyze = lambda *a, **k: {'ok': True, 'file': 'x.wav'}; buf = io.StringIO()
            with contextlib.redirect_stdout(buf): self.assertEqual(reel_audio.talk_master({}, '.'), 'x.wav')
            self.assertNotIn('⚠', buf.getvalue())
        finally: reel_audio.bus_on, reel_audio.talk_analyze = o1, o2


class Y3(unittest.TestCase):
    def test_float_low_level(self):
        d = tempfile.mkdtemp(prefix='fix1201_y3_')
        try:
            lo, dead = os.path.join(d, 'lo.wav'), os.path.join(d, 'dead.wav')
            wav(lo, speech(30, -56), float32=True); wav(dead, np.random.default_rng(3).normal(0, 10 ** (-85 / 20), 30 * SR), float32=True)
            r = C.track_activity(lo, 30.0, 1); self.assertTrue(r and not r[0]['silent'], '講話約 −56 dB（p95 約 −50）的 32-bit float 不該是無聲：%s' % r)
            r = C.track_activity(dead, 30.0, 1); self.assertTrue(r and r[0]['silent'], '−85 dB 的底噪＝無聲：%s' % r)
        finally: shutil.rmtree(d, True)


if __name__ == '__main__': unittest.main()
