# -*- coding: utf-8 -*-
"""N1：正片交棒（Premiere XML＋FCPXML）比照 MP4——分軌開著＝主混音片段停用（不刪）、分軌 ±dB（軌道音量＋母專案講話者校正 trim）寫進片段音量、反相／延遲列進 warnings。
夾具：test_reel_v2_render 的媒體＋ffmpeg 現做主混音／分軌 wav；a.mp4 掛在講話者甲的攝影機上（對得上主混音）。
執行：~/venvs/editdesk/bin/python -I tests/test_n1_stems_xml.py"""
import json, os, shutil, subprocess, sys, tempfile, unittest
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tests')); sys.path.insert(0, os.path.join(ROOT, 'core'))
import test_reel_v2_render as R  # noqa: E402
import test_reel_v2_xml as X  # noqa: E402
XL = shutil.which('xmllint')


def build(tmp, name, tracks, cal=None):
    media = R.make_media(tmp); d = os.path.join(tmp, name)
    mix, spk = os.path.join(tmp, 'mix.wav'), os.path.join(tmp, 'spk.wav')
    for f in (mix, spk): R.sh([R.FF, '-y', '-v', 'error', '-f', 'lavfi', '-i', 'sine=f=300:d=6:sample_rate=48000', '-ac', '2' if f == mix else '1', f])
    R.make_project(d, media, [R.clip(1, 'ma', mute=False), R.clip(2, 'mb', mute=False)], {'items': []}, {'tracks': tracks})
    pj = os.path.join(d, 'project.json'); p = json.load(open(pj, encoding='utf-8'))
    sp = {'name': '甲', 'camera': 'a.mp4', 'camera_offset_s': 0.0, 'audio': {'file': spk}}
    if cal: sp['audio_cal'] = cal
    p['media'] = {'dir': tmp}; p['podcast'] = {'main_audio': {'file': mix, 'offset_s': 0.0}, 'speakers': [sp]}
    json.dump(p, open(pj, 'w', encoding='utf-8'))
    return d


@unittest.skipUnless(R.HAS, '需要 ffmpeg、numpy、Pillow')
class N1(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='n1x_')
        import common
        cls.sid = None
        d0 = build(cls.tmp, 'p0', {})
        cls.sid = common.spk_id(common.spk_list(json.load(open(os.path.join(d0, 'project.json'), encoding='utf-8')))[0])
        cls.on = build(cls.tmp, 'on', {'spk:' + cls.sid: {'mute': False, 'gain_db': 3.0}}, {'trim': 1.5, 'inv': True, 'delay': 12})
        cls.off = build(cls.tmp, 'off', {'spk:' + cls.sid: {'mute': True}})
        cls.jon, _ = X.run_xml(cls.on); cls.joff, _ = X.run_xml(cls.off)

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, ignore_errors=True)

    def clips(self, j, pre):
        f = [x for x in j['files'] if x.endswith('_premiere.xml')][0]
        return [c for c in ET.parse(f).getroot().iter('clipitem') if (c.get('id') or '').startswith(pre)]

    def test_main_disabled_when_stem_on(self):
        mm = self.clips(self.jon, 'mm'); self.assertTrue(mm)
        self.assertTrue(all(c.find('enabled').text == 'FALSE' for c in mm))      # 停用、沒刪
        sk = self.clips(self.jon, 'sk'); self.assertTrue(sk)
        self.assertTrue(all(c.find('enabled').text == 'TRUE' for c in sk))

    def test_main_enabled_when_stem_off(self):
        self.assertTrue(all(c.find('enabled').text == 'TRUE' for c in self.clips(self.joff, 'mm')))
        self.assertTrue(all(c.find('enabled').text == 'FALSE' for c in self.clips(self.joff, 'sk')))

    def test_stem_level_db(self):
        c = self.clips(self.jon, 'sk')[0]; v = float(c.find('.//parameter[parameterid="level"]/value').text)
        self.assertAlmostEqual(20 * __import__('math').log10(v), 4.5, places=2)   # 軌道 +3 ＋ 校正 trim +1.5

    def test_fcpxml(self):
        f = [x for x in self.jon['files'] if x.endswith('.fcpxml')][0]; root = ET.parse(f).getroot()
        ac = [a for a in root.iter('asset-clip') if a.get('audioRole') == 'dialogue']; self.assertTrue(ac)
        self.assertTrue(all(a.get('enabled') == '0' for a in ac))                  # 主混音停用
        st = [a for a in root.iter('asset-clip') if (a.get('audioRole') or '').startswith('dialogue.')]
        self.assertTrue(st and all(a.get('enabled') is None for a in st))
        self.assertAlmostEqual(float(st[0].find('adjust-volume').get('amount')[:-2]), 4.5, places=2)

    def test_warn(self):
        w = ' '.join(self.jon.get('warnings') or [])
        self.assertIn('反相', w); self.assertIn('延遲', w)
        self.assertNotIn('反相', ' '.join(self.joff.get('warnings') or []))

    @unittest.skipUnless(XL, '沒有 xmllint')
    def test_wellformed(self):
        for f in self.jon['files']: self.assertEqual(subprocess.run([XL, '--noout', f], capture_output=True).returncode, 0, f)


if __name__ == '__main__': unittest.main()
