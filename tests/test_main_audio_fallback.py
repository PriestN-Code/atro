"""沒有 mix 總音軌的初次使用者（2026-11-15 #25）＋步驟失敗訊息白話、不亂碼（#24）。
python -I -X utf8 tests/test_main_audio_fallback.py
- common.main_audio_src：有指定就照舊；只有一個收音檔用它；沒有收音檔用全景攝影機；好幾個收音檔不猜
- 用 ffmpeg 合成素材（一台相機＋一支麥克風／只有相機／相機＋兩支麥克風）→ new_project 建專案 → run_pipeline --only sync
- 範例專案 20261102_小安預錄：主混音決定結果跟指定的檔一樣"""
import json, os, shutil, subprocess, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import common as C
SAMPLE = os.path.join(C.projects_dir(), '20261102_小安預錄')      # 真實專案：在專案根目錄（W8：不再進 git，沒有就略過）
FF = C.load_tools().get('ffmpeg', 'ffmpeg')
PAT = r"sin(2*PI*440*t)*0.5*gt(sin(2*PI*t*0.37)+sin(2*PI*t*1.13)+sin(2*PI*t*0.071)\,0.6)"     # 不規則開關的嗶聲：包絡互相關才找得到唯一位置（濾鏡裡的逗號要跳脫）


def sp(name, audio='', camera=''): return {'name': name, 'audio': {'file': audio}, 'camera': camera, 'camera_offset_s': 0.0}


class Src(unittest.TestCase):
    def spec(self, speakers=(), wide='', mix=''): return {'media': {'dir': '/m'}, 'podcast': {'speakers': list(speakers), 'wide': {'camera': wide}, 'main_audio': {'file': mix}}}

    def test_explicit_unchanged(self):
        self.assertEqual(C.main_audio_src(self.spec([sp('a', '/m/a.wav')], 'w.mp4', '/m/mix.wav')), '/m/mix.wav')

    def test_one_mic(self):
        self.assertEqual(C.main_audio_src(self.spec([sp('a', '/m/a.wav', 'b.mp4')], 'w.mp4')), '/m/a.wav')

    def test_same_mic_twice_is_one(self):
        self.assertEqual(C.main_audio_src(self.spec([sp('a', '/m/a.wav'), sp('b', '/m/a.wav')])), '/m/a.wav')

    def test_no_mic_uses_wide(self):
        self.assertEqual(C.main_audio_src(self.spec([sp('a', '', 'b.mp4')], 'w.mp4')).replace('\\', '/'), '/m/w.mp4')

    def test_no_wide_one_closeup(self):
        self.assertEqual(C.main_audio_src(self.spec([sp('a', '', 'b.mp4')])).replace('\\', '/'), '/m/b.mp4')

    def test_ambiguous(self):
        s = self.spec([sp('a', '/m/a.wav'), sp('b', '/m/b.wav')], 'w.mp4')
        self.assertEqual(C.main_audio_src(s), ''); self.assertIn('主混音', C.no_main_audio_msg(s)); self.assertIn('2 個收音檔', C.no_main_audio_msg(s))
        self.assertEqual(C.main_audio_src(self.spec([sp('a', '', 'b.mp4'), sp('b', '', 'c.mp4')])), '')

    def test_empty(self):
        s = self.spec(); self.assertEqual(C.main_audio_src(s), ''); self.assertEqual(C.main_audio(s, '/tmp'), '')

    def test_fallback_ignores_stale_offset(self):                      # 指定的檔清掉後殘留的 offset_s 不套到退路上
        s = self.spec([sp('a', __file__)]); s['podcast']['main_audio']['offset_s'] = 3.0
        self.assertEqual(C.main_audio(s, '/tmp'), __file__)


@unittest.skipUnless(os.path.isdir(SAMPLE), '沒有範例專案')
class Sample(unittest.TestCase):
    def test_same_as_before(self):
        spec = C.load_spec(SAMPLE); f = C.get_path(spec, 'podcast.main_audio.file')
        self.assertTrue(f); self.assertEqual(C.main_audio_src(spec), f)


class Pipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='nomix_')
        def ff(*a): subprocess.run([FF, '-nostdin', '-v', 'error', '-y'] + list(a), check=True)
        def cam(p, delay_ms): ff('-f', 'lavfi', '-i', 'color=c=gray:s=160x90:r=15:d=90', '-f', 'lavfi', '-i', 'aevalsrc=%s:s=48000:d=90' % PAT,
                                 '-af', 'adelay=%d:all=1,atrim=0:90' % delay_ms, '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'aac', '-shortest', p)
        def mic(p, gain=1.0): ff('-f', 'lavfi', '-i', 'aevalsrc=%s:s=48000:d=90' % PAT, '-af', 'volume=%g' % gain, p)
        cls.dirs = {}
        for k in ('cam_mic', 'cam_only', 'two_mics'):
            d = os.path.join(cls.tmp, 'media_' + k); os.makedirs(d); cls.dirs[k] = d
            cam(os.path.join(d, '訪談 A機.mp4'), 1000)
            if k != 'cam_only': mic(os.path.join(d, '收音 主麥.wav'))
            if k == 'two_mics': mic(os.path.join(d, '來賓.wav'), 0.7)
        cls.proj = {}
        for k, d in cls.dirs.items():
            r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'new_project.py'), '--media', d, '--dir', os.path.join(cls.tmp, 'p_' + k)], capture_output=True, text=True, encoding='utf-8')
            cls.proj[k] = json.loads(r.stdout.strip().splitlines()[-1])['project']

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, ignore_errors=True)

    def sync(self, k):
        p = self.proj[k]
        subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'run_pipeline.py'), '--project', p, '--only', 'sync'], capture_output=True, text=True, encoding='utf-8')
        st = C.load_json(os.path.join(p, 'run_state.json'))['steps']['sync']
        return p, st

    def test_cam_mic(self):
        p, st = self.sync('cam_mic')
        self.assertEqual(st['state'], 'done', st.get('note'))
        self.assertEqual(C.get_path(C.load_spec(p), 'podcast.main_audio.file'), '')        # 專案檔不改：退路只在讀的時候決定
        r = C.load_json(os.path.join(p, 'talk', 'av_sync.json'))['wide']
        self.assertTrue(r['reliable']); self.assertAlmostEqual(r['offset_s'], 1.0, delta=0.05)

    def test_cam_only(self):
        p, st = self.sync('cam_only')
        self.assertEqual(st['state'], 'done', st.get('note'))
        self.assertAlmostEqual(C.load_json(os.path.join(p, 'talk', 'av_sync.json'))['wide']['offset_s'], 0.0, delta=0.05)

    @unittest.skipUnless(C.am_available(), '略過：沒有自動混音引擎')
    def test_two_mics_automix(self):                                   # mix90（2026-11-20 作者 ★1–★9）：兩支麥、沒有混音檔 → 新專案寫 main_audio.auto，影音對齊時自動混音
        p, st = self.sync('two_mics')
        self.assertEqual(st['state'], 'done', st.get('note'))
        self.assertTrue(C.get_path(C.load_spec(p), 'podcast.main_audio.auto'))
        self.assertTrue(os.path.exists(os.path.join(p, 'talk', 'main_aligned.wav')) and os.path.exists(os.path.join(p, 'talk', 'automix.json')))

    def test_two_mics_plain_message(self):                             # 自動混音關掉（auto 拿掉）＝以前的行為：失敗並給白話訊息
        p = self.proj['two_mics']; pj = os.path.join(p, 'project.json'); s = C.load_json(pj); s['podcast']['main_audio'] = {'file': ''}
        for sp_ in s['podcast']['speakers']: (sp_.get('audio') or {}).pop('offset_s', None); (sp_.get('audio') or {}).pop('drift_ppm', None)
        C.save_json(pj, s, ensure_ascii=False, indent=1)
        p, st = self.sync('two_mics')
        self.assertEqual(st['state'], 'failed')
        self.assertEqual(st['note'], C.no_main_audio_msg(C.load_spec(p)))                  # Windows 也是正常中文（-X utf8），不是 cp950 亂碼
        self.assertNotIn('Error', st['note']); self.assertNotIn('�', st['note'])


if __name__ == '__main__':
    unittest.main(verbosity=1)
