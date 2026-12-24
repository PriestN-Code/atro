"""ivp2（2026-12-03，研究_訪談多段素材 §五 P2）：聲音在相機裡、相機自動切檔 → 各段聲音接成主混音。
python -I -X utf8 tests/test_cam_join.py   （需要 numpy、ffmpeg）
夾具全合成、幾十秒長（情境縮短自研究的 S6／S2／S3）：一場 80 秒的「現場聲」，每支影片＝其中一段。
① 只有一台、切三檔：建專案就接成一支、續錄段偏移寫好、原始時間軸整串；影音對齊不停、偏移照舊
② 停錄時別台一直在錄＝照它的聲音留空；全部都停了＝直接相接
③ 相機左右聲道是兩個人（兩位講話者）：兩個聲道都指整串
④ 重新掃描不重做、確認視窗看得到原本的續錄列；取消續錄＝改回原本的檔
⑤ 有錄音機的專案不動"""
import json, os, shutil, subprocess, sys, tempfile, unittest
import numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core')); sys.path.insert(0, os.path.join(ROOT, 'tests'))
import common as C
from test_rec_join import wav, talk, run_np, sh, FF, SR

PY = sys.executable
DUR = 80.0
FIELD = talk(DUR, 1) + talk(DUR, 2)


def video(path, chans, a, b, created_s):
    """影片＝現場聲 [a, b) 秒；chans＝1 或 2 條整場長的聲道；拍攝時間＝10:00:00＋created_s"""
    os.makedirs(os.path.dirname(path), exist_ok=True); tmp = path + '.wav'
    wav(tmp, [c[int(a * SR):int(b * SR)] for c in chans])
    sh([FF, '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=gray:s=160x90:r=10:d=%g' % (b - a), '-i', tmp, '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '160k', '-shortest',
        '-metadata', 'creation_time=2026-11-20T10:%02d:%02dZ' % divmod(int(created_s), 60), path])
    os.remove(tmp)


def core(script, *a, ok=(0,)):
    r = subprocess.run([PY, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', script)] + list(a), capture_output=True, text=True, encoding='utf-8', cwd=ROOT)
    if r.returncode not in ok: raise AssertionError(r.stdout[-1500:] + r.stderr[-1500:])
    return r.stdout


def load(p): return json.load(open(os.path.join(p, 'project.json'), encoding='utf-8'))


def samples(path, at, n=2.0, ch=0):
    r = subprocess.run([FF, '-nostdin', '-v', 'error', '-ss', '%g' % at, '-t', '%g' % n, '-i', path, '-af', 'pan=mono|c0=c%d' % ch, '-ar', str(SR), '-f', 'f32le', '-'], capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.float32)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.d = tempfile.mkdtemp(prefix='ivp2_')

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.d, ignore_errors=True)

    @classmethod
    def make(cls, name, media):
        res, _ = run_np('--media', media, '--mode', 'talk', '--dir', os.path.join(cls.d, 'pj_' + name))
        return res['project']

    def same_sound(self, joined, at, field, field_at, ch=0):
        """接好的檔第 at 秒＝現場聲第 field_at 秒（容許 50 ms 內的位移）"""
        x = samples(joined, at, 2.0, ch).astype(float); y = field[int((field_at - 0.05) * SR):int((field_at + 2.05) * SR)]
        n = len(x); size = 1 << int(len(y) + n).bit_length()
        cc = np.fft.irfft(np.conj(np.fft.rfft(x, size)) * np.fft.rfft(y, size), size)[:len(y) - n + 1]
        k = int(np.argmax(cc)); v = np.corrcoef(x, y[k:k + n])[0, 1]
        self.assertGreater(v, 0.9, (at, field_at)); self.assertAlmostEqual(k / SR - 0.05, 0.0, delta=0.01)


class OneCamera(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass(); cls.media = os.path.join(cls.d, 'm')
        for i in range(3): video(os.path.join(cls.media, 'A%04d.mp4' % (i + 1)), [FIELD], i * 24, (i + 1) * 24, i * 24)
        cls.p = cls.make('one', cls.media)

    def check(self, p):
        pc = load(p)['podcast']; j = pc['cam_joins'][0]
        self.assertEqual(pc['main_audio']['file'], j['file']); self.assertTrue(j['file'].endswith('.cam.wav'))
        self.assertEqual(j['parts'], ['A0001.mp4', 'A0002.mp4', 'A0003.mp4'])
        self.assertEqual([round(c['offset_s']) for c in pc['cameras']], [-24, -48]); self.assertEqual(pc['wide']['offset_s'], 0.0)
        m = C.main_audio(load(p), p); self.assertAlmostEqual(C.wav_meta(m)['nsamp'] / SR, 72.0, delta=0.1)
        for t in (10, 30, 60): self.same_sound(m, t, FIELD, t)

    def test_1_new_project_and_raw_timeline(self):
        self.check(self.p); core('edl_build.py', '--project', self.p)
        T = json.load(open(os.path.join(self.p, 'preview', 'timeline.json'), encoding='utf-8'))
        self.assertAlmostEqual(T['total_s'], 72.0, delta=0.2)
        c = next(c for c in T['clips'] if c['tl_s'] <= 60 < c['tl_s'] + c['dur_s']); self.assertEqual(c['source'], 'A0003.mp4'); self.assertAlmostEqual(c['in_s'] + 60 - c['tl_s'], 12.0, delta=0.2)

    def test_2_sync_passes(self):
        out = core('av_sync.py', '--project', self.p, '--write'); self.assertNotIn('對時失敗', out)
        res = json.load(open(os.path.join(self.p, 'talk', 'av_sync.json'), encoding='utf-8'))
        self.assertTrue(all(res[k]['reliable'] for k in ('wide', '續錄 A0002.mp4', '續錄 A0003.mp4')))
        self.check(self.p); self.assertEqual(load(self.p)['podcast']['start_s'], 0.0)

    def test_3_rescan_and_suggest_keep_rows(self):
        j = load(self.p)['podcast']['cam_joins'][0]['file']; os.utime(j, (1000, 1000))
        res, _ = run_np('--media', self.media, '--suggest', '--project', self.p)
        R = {r['rel']: r for r in res['rows']}; self.assertEqual(R['A0001.mp4']['role'], 'wide'); self.assertEqual(R['A0002.mp4']['role'], 'more')
        run_np('--rescan', '--project', self.p); self.check(self.p)
        self.assertEqual(os.path.getmtime(j), 1000, '素材沒變不重接')

    def test_4_remove_more_restores(self):
        spec = load(self.p); spec['podcast']['cameras'] = []
        self.assertTrue(C.cam_join(spec, self.p)); self.assertNotIn('cam_joins', spec['podcast'])
        src = os.path.normpath(os.path.join(self.media, 'A0001.mp4'))                                    # ivp3：只有相機＝建了講話者候選，改回原本的影片
        self.assertEqual({os.path.normpath(spec['podcast']['main_audio']['file']), os.path.normpath(spec['podcast']['speakers'][0]['audio']['file'])}, {src})
        spec = load(self.p); self.assertFalse(C.cam_join(spec, self.p), '重複呼叫不改東西')


class Stops(Base):
    """全景 wide：0～24 秒、停 20 秒、44～68 秒"""
    def media_of(self, name, b):
        m = os.path.join(self.d, name)
        video(os.path.join(m, 'wide_0001.mp4'), [FIELD], 0, 24, 0); video(os.path.join(m, 'wide_0002.mp4'), [FIELD], 44, 68, 44)
        for n, s, e in b: video(os.path.join(m, n), [FIELD], s, e, s)
        return m

    def test_other_camera_keeps_recording(self):
        p = self.make('c1', self.media_of('c1', [('closeB.mp4', 2, 56)])); pc = load(p)['podcast']; j = pc['cam_joins'][0]
        self.assertEqual(pc['wide']['camera'], 'wide_0001.mp4'); self.assertAlmostEqual(j['gaps'][0], 20.0, delta=0.08)
        self.assertAlmostEqual(next(c['offset_s'] for c in pc['cameras'] if c['file'] == 'wide_0002.mp4'), -44.0, delta=0.08)
        self.same_sound(j['file'], 50, FIELD, 50)
        core('av_sync.py', '--project', p, '--write'); self.assertAlmostEqual(load(p)['podcast']['cam_joins'][0]['gaps'][0], 20.0, delta=0.08)

    def test_everything_stopped_joins_directly(self):
        p = self.make('c2', self.media_of('c2', [('closeB_0001.mp4', 2, 25), ('closeB_0002.mp4', 46, 66)])); pc = load(p)['podcast']; j = pc['cam_joins'][0]
        self.assertEqual(j['gaps'], [0.0]); self.assertAlmostEqual(j['starts'][1], 24.0, delta=0.05)
        self.same_sound(j['file'], 30, FIELD, 50)
        core('av_sync.py', '--project', p, '--write')
        b2 = next(c for c in load(p)['podcast']['cameras'] if c['file'] == 'closeB_0002.mp4'); self.assertAlmostEqual(b2['offset_s'], -26.0, delta=0.08)   # 整串第 26 秒＝現場第 46 秒


class TwoMicsInCamera(Base):
    @unittest.skipUnless(C.am_available(), '略過：沒有自動混音引擎')
    def test_left_right_speakers(self):
        t = np.arange(int(DUR * SR)) / SR; turn = (np.floor(t / 3) % 2 == 0)
        L = talk(DUR, 3) * np.where(turn, 1.0, 0.03); R = talk(DUR, 5) * np.where(turn, 0.03, 1.0); m = os.path.join(self.d, 'lr')
        for i in range(2): video(os.path.join(m, 'A%04d.mp4' % (i + 1)), [L, R], i * 36, (i + 1) * 36, i * 36)
        p = self.make('lr', m); pc = load(p)['podcast']; self.assertEqual(len(pc['speakers']), 2, pc['speakers'])
        j = pc['cam_joins'][0]; self.assertEqual({s['audio']['file'] for s in pc['speakers']}, {j['file']}); self.assertEqual(sorted(s['audio']['channel'] for s in pc['speakers']), [0, 1])
        self.assertTrue(j['master']); self.assertAlmostEqual(pc['cameras'][0]['offset_s'], -36.0, delta=0.05)
        self.same_sound(j['file'], 50, L, 50, 0)
        core('av_sync.py', '--project', p, '--write'); pc = load(p)['podcast']
        self.assertAlmostEqual(pc['cameras'][0]['offset_s'], -36.0, delta=0.05)
        self.assertAlmostEqual(C.wav_meta(C.main_audio(load(p), p))['nsamp'] / SR, 72.0, delta=0.2)


class WithRecorder(Base):
    def test_recorder_project_untouched(self):
        m = os.path.join(self.d, 'rec')
        for i in range(2): video(os.path.join(m, 'A%04d.mp4' % (i + 1)), [FIELD], i * 24, (i + 1) * 24, i * 24)
        wav(os.path.join(m, 'mix.wav'), [FIELD[:48 * SR]])
        p = self.make('rec', m); pc = load(p)['podcast']
        self.assertNotIn('cam_joins', pc); self.assertTrue(pc['main_audio']['file'].endswith('mix.wav')); self.assertIsNone(pc['cameras'][0]['offset_s'])


if __name__ == '__main__': unittest.main()
