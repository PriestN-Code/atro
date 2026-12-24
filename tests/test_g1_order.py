# -*- coding: utf-8 -*-
"""-77 第四輪 g1 追加：同一支收音／同一台相機分成好幾檔時的接法。拿修改前的程式跑都會失敗。
python -X utf8 -m unittest tests.test_g1_order.<類別>
Fmt ① 各段格式不同：先轉成同一種再接，長度與音高都對、有講；相同格式照舊無損
Names ⑤ 檔名照數字大小排；C9999→C0001 換卷接在後面
Seq ⑥ 重開素材對應視窗：使用者排過的順序還在，再按確定也一樣"""
import json, os, shutil, subprocess, sys, tempfile, unittest, wave
import numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core')); sys.path.insert(0, os.path.join(ROOT, 'tests'))
import common as C
from test_rec_join import run_np
FF = C.load_tools().get('ffmpeg', 'ffmpeg')


def tone(p, hz, sec, sr=48000, codec='pcm_s24le', ch=1):
    subprocess.run([FF, '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'sine=frequency=%d:sample_rate=%d:duration=%s' % (hz, sr, sec), '-ac', str(ch), '-c:a', codec, p], check=True)


def pitch(p, a, b):
    """a～b 秒的主要頻率"""
    x = np.frombuffer(subprocess.run([FF, '-nostdin', '-v', 'error', '-ss', str(a), '-t', str(b - a), '-i', p, '-ac', '1', '-ar', '16000', '-f', 'f32le', '-'], capture_output=True, check=True).stdout, np.float32)
    return float(np.argmax(np.abs(np.fft.rfft(x * np.hanning(len(x)))))) * 16000 / len(x)


class Base(unittest.TestCase):
    def setUp(self): self.d = tempfile.mkdtemp(prefix='g1o_'); self.m = os.path.join(self.d, 'm'); os.makedirs(self.m)
    def tearDown(self): shutil.rmtree(self.d, True)
    def f(self, n): return os.path.join(self.m, n)

    def build(self, items, proj=None):
        a = os.path.join(self.d, 'assign.json')
        with open(a, 'w', encoding='utf-8') as h: json.dump({'items': items}, h, ensure_ascii=False)
        res, out = run_np(*((['--rescan', '--project', proj] if proj else ['--dir', os.path.join(self.d, 'pj')]) + ['--media', self.m, '--mode', 'talk', '--assign', a])); self.said = out
        p = proj or res.get('project') or res.get('dir') or res.get('path'); return p, C.load_json(os.path.join(p, 'project.json'))


class Fmt(Base):
    def test_project_with_mixed_formats(self):
        tone(self.f('REC_0001.wav'), 440, 6); tone(self.f('REC_0002.wav'), 880, 6, 44100, 'pcm_s16le')
        p, P = self.build([{'rel': 'REC_0001.wav', 'role': 'main'}, {'rel': 'REC_0002.wav', 'role': 'more', 'of': 'REC_0001.wav'}]); f = P['podcast']['main_audio']['file']
        self.assertAlmostEqual(C.media_dur(f) if hasattr(C, 'media_dur') else wave.open(f).getnframes() / 48000, 12.0, delta=0.002)
        self.assertAlmostEqual(pitch(f, 1, 5), 440, delta=2); self.assertAlmostEqual(pitch(f, 7, 11), 880, delta=2)
        self.assertIn(C.msg('np.184') % 'REC_0001.wav＋REC_0002.wav', self.said); m = C.wav_meta(f); self.assertEqual((m['sr'], m['bits'], m['channels']), (48000, 24, 1))

    def join(self, *ps, gaps=None): return C.rec_join([self.f(p) for p in ps], os.path.join(self.d, 'out.wav'), gaps)

    def test_kinds(self):
        """聲道數、浮點、壓縮格式都接得起來，空檔照留；位元數取最大"""
        tone(self.f('a.wav'), 440, 3, 44100, 'pcm_s16le'); tone(self.f('b.wav'), 880, 3, 48000, 'pcm_f32le', 2); tone(self.f('c.mp3'), 660, 3, 48000, 'libmp3lame')
        o = self.join('a.wav', 'b.wav', 'c.mp3', gaps=[1.0, 0]); m = C.wav_meta(o); self.assertEqual((m['sr'], m['channels'], m['bits'], bool(m.get('float'))), (44100, 1, 32, True))
        self.assertAlmostEqual(m['nsamp'] / 44100, 10.0, delta=0.08)
        for a, hz in ((0.5, 440), (4.5, 880), (7.5, 660)): self.assertAlmostEqual(pitch(o, a, a + 2), hz, delta=2)
        self.assertFalse([x for x in os.listdir(self.d) if '.fmt' in x or '.gap' in x], '暫存要收乾淨')

    def test_old_broken_join_is_redone(self):
        """以前硬接出來的檔（舊簽章）不沿用"""
        tone(self.f('a.wav'), 440, 2); tone(self.f('b.wav'), 880, 2, 44100, 'pcm_s16le'); o = os.path.join(self.d, 'out.wav'); shutil.copy(self.f('a.wav'), o); C.put_file(shutil.copy(o, o + '.t'), o, '|'.join(C.file_sig(self.f(x)) for x in ('a.wav', 'b.wav')) + '|gaps=0.000')
        self.assertAlmostEqual(C.wav_meta(self.join('a.wav', 'b.wav'))['nsamp'] / 48000, 4.0, delta=0.001)

    def test_same_format_is_still_lossless(self):
        tone(self.f('a.wav'), 440, 1); tone(self.f('b.wav'), 880, 1); self.assertIsNone(C.join_fmt([self.f('a.wav'), self.f('b.wav')])); o = self.join('a.wav', 'b.wav')
        def raw(p): return subprocess.run([FF, '-nostdin', '-v', 'error', '-i', p, '-f', 's24le', '-c:a', 'pcm_s24le', '-'], capture_output=True, check=True).stdout
        self.assertEqual(raw(o), raw(self.f('a.wav')) + raw(self.f('b.wav')))


class Names(Base):
    def test_order(self):
        for want in (['全景-2.mp4', '全景-10.mp4'], ['C9998.MP4', 'C9999.MP4', 'C0001.MP4', 'C0002.MP4'], ['A/x1.wav', 'A/x12.wav', 'B/x2.wav'], ['x.wav', 'x_0001.wav', 'x_0002.wav'], ['C0001.MP4', 'C0002.MP4', 'C0010.MP4']):
            self.assertEqual(C.name_order(sorted(want)), want); self.assertEqual(C.name_order(want[::-1]), want)
        self.assertEqual(C.name_order(['C9999.MP4', 'D0001.MP4', 'C0500.MP4']), ['C0500.MP4', 'C9999.MP4', 'D0001.MP4'], '不是同一卷的不亂搬')

    def test_wrap_is_a_continuation(self):
        self.assertTrue(C.seq_next('C9999', 'C0001')); self.assertFalse(C.seq_next('C9999', 'D0001')); self.assertFalse(C.seq_next('C9998', 'C0001')); self.assertFalse(C.seq_next('cam_9', 'cam_1'))
        v = lambda n, t: {'rel': n, 'dur': 600.0, 'w': 1920, 'h': 1080, 'fps': 25, 'start': t}
        an = C.rec_analyze([v('C0001.MP4', '2026-12-01T10:10:00'), v('C9999.MP4', '2026-12-01T10:00:00')], 'video'); self.assertEqual([c['parts'] for c in an['chains']], [['C9999.MP4', 'C0001.MP4']])
        an = C.rec_analyze([v('C0001.MP4', '2026-11-01T10:00:00'), v('C9999.MP4', '2026-12-01T10:00:00')], 'video'); self.assertFalse(an['chains'], '時間對不上就不接')

    def test_nine_to_ten(self):
        v = lambda n, t: {'rel': n, 'dur': 60.0, 'w': 1920, 'h': 1080, 'fps': 25, 'start': '2026-12-01T10:%02d:00' % t}
        an = C.rec_analyze([v('全景-%d.mp4' % k, k) for k in (10, 8, 9)], 'video'); self.assertEqual([c['parts'] for c in an['chains']], [['全景-8.mp4', '全景-9.mp4', '全景-10.mp4']])

    def test_project_joins_in_natural_order(self):
        for k, hz in ((1, 300), (2, 600), (10, 900)): tone(self.f('收音-%d.wav' % k), hz, 3)
        its = [{'rel': '收音-1.wav', 'role': 'main'}] + [{'rel': '收音-%d.wav' % k, 'role': 'more', 'of': '收音-1.wav'} for k in (10, 2)]; _, P = self.build(its)
        self.assertEqual([os.path.basename(x) for x in P['podcast']['audio_joins'][0]['parts']], ['收音-1.wav', '收音-2.wav', '收音-10.wav'])


class Seq(Base):
    def test_order_survives_reopen(self):
        for k in (1, 2, 3): tone(self.f('R_%d.wav' % k), 200 * k, 2 + k * 0.5)
        for k in (1, 2, 3): subprocess.run([FF, '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=blue:s=64x36:r=10:d=%s' % (2 + k), '-pix_fmt', 'yuv420p', self.f('V_%d.mp4' % k)], check=True)
        more = lambda f, h, n: {'rel': f, 'role': 'more', 'of': h, 'seq': n}
        its = [{'rel': 'R_1.wav', 'role': 'main'}, more('R_2.wav', 'R_1.wav', 2), more('R_3.wav', 'R_1.wav', 1), {'rel': 'V_1.mp4', 'role': 'wide'}, more('V_2.mp4', 'V_1.mp4', 2), more('V_3.mp4', 'V_1.mp4', 1)]
        p, P = self.build(its)
        def order(P): return [os.path.basename(x) for x in P['podcast']['audio_joins'][0]['parts']], [c['file'] for c in P['podcast']['cameras'] if c.get('role') == 'more']
        want = (['R_1.wav', 'R_3.wav', 'R_2.wav'], ['V_3.mp4', 'V_2.mp4']); self.assertEqual(order(P), want)
        rows = run_np('--suggest', '--project', p)[0]['rows']; sq = {r['rel']: r.get('seq') for r in rows if r['role'] == 'more'}
        self.assertEqual(sq, {'R_2.wav': 2, 'R_3.wav': 1, 'V_2.mp4': 2, 'V_3.mp4': 1})
        keep = ('rel', 'channel', 'stream', 'role', 'speaker', 'of', 'seq'); _, P2 = self.build([{k: r[k] for k in keep if r.get(k) is not None} for r in rows], p); self.assertEqual(order(P2), want)      # 視窗裡什麼都沒改、再按確定
        P2.pop('media_map', None); C.save_json(os.path.join(p, 'project.json'), P2, ensure_ascii=False)      # 沒有確認紀錄的專案：由目前接好的順序反推
        sq = {r['rel']: r.get('seq') for r in run_np('--suggest', '--project', p)[0]['rows'] if r['role'] == 'more'}; self.assertEqual(sq, {'R_2.wav': 2, 'R_3.wav': 1, 'V_2.mp4': 2, 'V_3.mp4': 1})

    def test_mixing_ordered_and_new(self):
        import ast
        src = open(os.path.join(ROOT, 'core', 'new_project.py'), encoding='utf-8').read(); fn = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == 'more_order'); ns = {'common': C}; exec(ast.get_source_segment(src, fn), ns); f = ns['more_order']
        self.assertEqual(f(['a10', 'a2'], {}), ['a2', 'a10']); self.assertEqual(f(['a2', 'a3', 'a4'], {'a4': 1, 'a2': 2}), ['a3', 'a4', 'a2']); self.assertEqual(f(['a1', 'a5', 'a6'], {'a1': 1000, 'a5': 1}), ['a5', 'a6', 'a1'])


if __name__ == '__main__': unittest.main()
