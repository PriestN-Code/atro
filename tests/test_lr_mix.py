"""錄音機的 _LR 檔當主混音，不當講話者（Zoom 等：ZOOM0007_LR.WAV＋ZOOM0007_Tr1.WAV…）。
python -I -X utf8 tests/test_lr_mix.py
以前樣式只認 mix／stereo／master，_LR 被列成多一位講話者，整支不切機位、步驟卻全部打勾。
_LR 是弱證據（也可能是機身麥克風，或左右各錄一個人）：旁邊有別的收音軌才算、標黃請使用者確認；真正寫 Mix 的檔優先。"""
import json, os, re, shutil, subprocess, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import common as C
FF = C.load_tools().get('ffmpeg', 'ffmpeg'); NP = os.path.join(ROOT, 'core', 'new_project.py')


class LrMix(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.tmp = tempfile.mkdtemp(prefix='lrmix_')

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, ignore_errors=True)

    def rows(self, name, files):
        """files＝{相對路徑: (秒, 聲道)}；聲道 'split'＝左右各一個人輪流講。回 {相對路徑: [列…]}。"""
        d = os.path.join(self.tmp, name)
        for k, (rel, (dur, ch)) in enumerate(files.items()):
            p = os.path.join(d, rel); os.makedirs(os.path.dirname(p), exist_ok=True)
            tone = lambda f, on: 'sin(2*PI*%d*t)*0.4*%s' % (f, on)
            ex = {1: tone(300 + 70 * k, 'gt(sin(2*PI*t/%g),0)' % (3 + k)), 2: '|'.join([tone(300 + 70 * k, '1')] * 2),
                  'split': tone(300, 'lt(mod(t,8),4)') + '|' + tone(520, 'gte(mod(t,8),4)')}[ch]
            subprocess.run([FF, '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'aevalsrc=%s:s=48000:d=%g' % (ex.replace(',', '\\,'), dur), '-c:a', 'pcm_s16le', p], check=True)
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', NP, '--suggest', '--media', d, '--mode', 'talk'], capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(r.returncode, 0, r.stderr[-1500:]); out = {}
        for x in json.loads(r.stdout.strip().splitlines()[-1])['rows']: out.setdefault(x['rel'].replace('\\', '/'), []).append(x)
        return out

    def role(self, rs, rel): return [x['role'] for x in rs[rel]]

    def test_zoom_lr_is_main(self):
        rs = self.rows('zoom', {'ZOOM0007_LR.WAV': (20, 2), 'ZOOM0007_Tr1.WAV': (20, 1), 'ZOOM0007_Tr2.WAV': (20, 1), 'ZOOM0007_Tr3.WAV': (20, 1)})
        self.assertEqual(self.role(rs, 'ZOOM0007_LR.WAV'), ['main'])
        self.assertLess(rs['ZOOM0007_LR.WAV'][0]['conf'], 0.6)                    # 弱證據：標黃
        self.assertIn('LR', rs['ZOOM0007_LR.WAV'][0]['reason'])
        for k in (1, 2, 3): self.assertEqual(self.role(rs, 'ZOOM0007_Tr%d.WAV' % k), ['speaker'])

    def test_named_mix_wins(self):
        rs = self.rows('both', {'A_LR.wav': (20, 2), 'Stereo Mix.wav': (20, 2), 'A_Tr1.wav': (20, 1), 'A_Tr2.wav': (20, 1)})
        self.assertEqual(self.role(rs, 'Stereo Mix.wav'), ['main']); self.assertEqual(self.role(rs, 'A_LR.wav'), ['unused'])
        for k in (1, 2): self.assertEqual(self.role(rs, 'A_Tr%d.wav' % k), ['speaker'])

    def test_short_test_take_does_not_win(self):
        """先錄 3 秒／8 秒試音，再錄正式的：正式那場的分軌不能被當成「跟主混音不在同一個資料夾」丟掉"""
        for s in (3, 8):
            rs = self.rows('take%d' % s, {'ZOOM0001/ZOOM0001_LR.WAV': (s, 2), 'ZOOM0001/ZOOM0001_Tr1.WAV': (s, 1),
                                          'ZOOM0002/ZOOM0002_LR.WAV': (24, 2), 'ZOOM0002/ZOOM0002_Tr1.WAV': (24, 1), 'ZOOM0002/ZOOM0002_Tr2.WAV': (24, 1)})
            self.assertEqual(self.role(rs, 'ZOOM0002/ZOOM0002_LR.WAV'), ['main']); self.assertEqual(self.role(rs, 'ZOOM0001/ZOOM0001_LR.WAV'), ['unused'])
            for k in (1, 2): self.assertEqual(self.role(rs, 'ZOOM0002/ZOOM0002_Tr%d.WAV' % k), ['speaker'])

    def test_mics_in_other_folder_kept(self):
        """錄音機資料夾只有 _LR、領夾麥在另一個資料夾：領夾麥照樣是講話者"""
        rs = self.rows('lav', {'H6/ZOOM0001_LR.WAV': (20, 2), 'Lav/Lav_A.wav': (20, 1), 'Lav/Lav_B.wav': (20, 1)})
        self.assertEqual(self.role(rs, 'H6/ZOOM0001_LR.WAV'), ['main'])
        for n in 'AB': self.assertEqual(self.role(rs, 'Lav/Lav_%s.wav' % n), ['speaker'])

    def test_lone_lr_split_stays_speakers(self):
        """只有一支 _LR、左右各一個人：照舊拆成兩位講話者"""
        rs = self.rows('lone', {'ZOOM0001_LR.WAV': (40, 'split')})
        self.assertEqual(self.role(rs, 'ZOOM0001_LR.WAV'), ['speaker', 'speaker'])

    def test_mapping_page_same_rule(self):
        """確認素材對應視窗自己有一份樣式（勾回「不使用」的檔時用）：跟 Python 同一套"""
        s = open(os.path.join(ROOT, 'desktop', 'mediamap.html'), encoding='utf-8').read(); m = re.search(r'return /(mix\|stereo\|master[^/]*)/i\.test\(r\.name\)', s)
        self.assertTrue(m); rx = re.compile(m.group(1), re.I)
        for n in ('ZOOM0007_LR.WAV', 'rec_L_R.wav', 'Stereo Mix.wav'): self.assertTrue(rx.search(n), n)
        for n in ('ZOOM0007_Tr1.WAV', 'Walrus.wav', 'Mic_L.wav', 'Mic_R.wav'): self.assertFalse(rx.search(n), n)


if __name__ == '__main__':
    unittest.main(verbosity=1)
