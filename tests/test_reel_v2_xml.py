# -*- coding: utf-8 -*-
"""A5 V2 疊加影像軌（N1 V3 步）：交棒 Premiere（xmeml）多軌＋FCPXML connected clip lane。
夾具同 test_reel_v2_render（ffmpeg 現做）：V1 兩段、疊加三個（V2 兩個互相重疊＝要開第二條、V3 一個打開聲音），字幕開著。
檢查：兩個檔都是合法 XML（xmllint）；Premiere 影像軌＝V1＋3 條疊加＋字幕軌、片段起訖格正確、同軌不重疊、Scale／Center／Rotation 照公式、打開聲音的有音軌；
FCP 疊加是 lane 1～3 的 connected clip、字幕 lane ≥4、每個 offset／duration 對齊影格、換算回成片時間＝疊加起點。
執行：~/venvs/editdesk/bin/python -I tests/test_reel_v2_xml.py"""
import os, shutil, subprocess, sys, tempfile, unittest, json
import xml.etree.ElementTree as ET
from fractions import Fraction

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tests')); sys.path.insert(0, os.path.join(ROOT, 'core'))
import test_reel_v2_render as R  # noqa: E402

XL = shutil.which('xmllint')


def run_xml(d):
    r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'reel_xml.py'), '--project', d, '--format', 'both'], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=300)
    j = json.loads([l for l in r.stdout.splitlines() if l.startswith('{')][-1])
    if not j.get('ok'): raise RuntimeError(r.stdout[-1500:] + r.stderr[-800:])
    return j, r.stdout


@unittest.skipUnless(R.HAS, '需要 ffmpeg、numpy、Pillow')
class V2Xml(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='v2x_'); media = R.make_media(cls.tmp); d = cls.d = os.path.join(cls.tmp, 'px')
        st = [R.clip(1, 'ma', caption='第一段字幕'), R.clip(2, 'mb', trans_in={'type': 'dissolve', 'dur': 0.4}, caption='第二段')]
        o1 = R.ovitem('s1', 0.5, 1.0); o2 = dict(R.ovitem('s1', 1.0, 1.0), id='o2', tf=dict(R.TF, rot=15, opacity=0.8), fade={'in': 0.2, 'out': 0.2})
        o3 = dict(R.ovitem('s2', 0.5, 1.0), id='o3', track='v3', mute=False, crop={'cx': .5, 'cy': .5, 'zoom': 2, 'aspect': '1:1'})
        R.make_project(d, media, st, {'items': [o1, o2, o3]}, {'captions': {'enabled': True}})
        cls.j, cls.log = run_xml(d)
        cls.pr = [f for f in cls.j['files'] if f.endswith('_premiere.xml')][0]; cls.fc = [f for f in cls.j['files'] if f.endswith('.fcpxml')][0]

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, ignore_errors=True)

    @unittest.skipUnless(XL, '沒有 xmllint')
    def test_wellformed(self):
        for f in (self.pr, self.fc): self.assertEqual(subprocess.run([XL, '--noout', f], capture_output=True).returncode, 0, f)

    def test_premiere_tracks(self):
        root = ET.parse(self.pr).getroot(); vt = root.findall('./sequence/media/video/track')
        names = [[c.get('id') for c in t.findall('clipitem')] for t in vt]
        self.assertTrue(all(x.startswith('v-') for x in names[0]), names[0])
        self.assertEqual(names[1:4], [['ov-1'], ['ov-2'], ['ov-3']], 'V2 兩個重疊→兩軌，V3 一軌，在字幕軌下面')
        self.assertTrue(all(x.startswith('cap-') for t in names[4:] for x in t) and len(names) > 4, names)
        c1 = vt[1].find('clipitem'); self.assertEqual((int(c1.find('start').text), int(c1.find('end').text)), (15, 45))
        c3 = vt[3].find('clipitem'); s3 = int(c3.find('start').text)
        xf = int(round(0.4 * 30)); self.assertEqual(s3, 90 - xf + 15, '接在 s2（溶接後起點）＋0.5 秒')
        p = {e.find('parameterid').text: e for e in c1.iter('parameter')}
        self.assertAlmostEqual(float(p['scale'].find('value').text), 162.0, 2)   # 框 324 / 來源 200
        ex = (R.EXP_C[0] - 540) / 200.0; self.assertAlmostEqual(float(p['center'].find('value/horiz').text), ex, 3)
        p2 = {e.find('parameterid').text: e for e in vt[2].find('clipitem').iter('parameter')}
        self.assertAlmostEqual(float(p2['rotation'].find('value').text), 15.0, 3)
        self.assertEqual(len(p2['opacity'].findall('keyframe')), 4, '淡入淡出＝4 個關鍵影格')
        p3 = {e.find('parameterid').text: e for e in c3.iter('parameter')}
        self.assertAlmostEqual(float(p3['left'].find('value').text), 25.0, 3, '1:1 zoom 2＝取中間 100×100')
        aud = [c.get('id') for t in root.findall('./sequence/media/audio/track') for c in t.findall('clipitem')]
        self.assertIn('oa1-3', aud); self.assertFalse([a for a in aud if a.startswith('oa') and not a.endswith('-3')], 'D4：靜音的疊加不放聲音')

    def test_fcpxml_lanes(self):
        root = ET.parse(self.fc).getroot()
        def sec(v): return Fraction(v[:-1]) if v.endswith('s') else Fraction(v)
        def fr(v): f = sec(v) * 30; self.assertEqual(f.denominator, 1, v); return int(f)
        spine = root.find('.//sequence/spine'); got = {}
        for par in spine:
            if par.tag not in ('asset-clip', 'video'): continue
            for ch in par:
                if ch.get('lane') is None: continue
                ln = int(ch.get('lane')); fr(ch.get('offset')); fr(ch.get('duration'))
                abs_f = fr(par.get('offset')) + fr(ch.get('offset')) - fr(par.get('start', '0s')) if par.tag == 'asset-clip' else None
                if ch.get('name', '').startswith('字幕'): self.assertGreaterEqual(ln, 4, '字幕 lane 要在疊加之上')
                elif ln > 0: got[ln] = (abs_f, ch.get('srcEnable'), ch.find('adjust-transform'))
        self.assertEqual(sorted(got), [1, 2, 3])
        self.assertEqual(got[1][0], 15); self.assertEqual(got[2][0], 30); self.assertEqual(got[3][1], 'all'); self.assertEqual(got[1][1], 'video')
        self.assertAlmostEqual(float(got[2][2].get('rotation')), -15.0, 3, 'FCP 逆時針為正')


@unittest.skipUnless(R.HAS, '需要 ffmpeg、numpy、Pillow')
class LogOnlyWarn(unittest.TestCase):
    """colorfix 🟢13：只有 Log 還原（沒有 color）的片段，交棒 XML 也要警告「調色帶不過去」；沒 Log 沒調色＝不警告"""
    def test_warn(self):
        tmp = tempfile.mkdtemp(prefix='v2xl_')
        try:
            media = R.make_media(tmp); st = [R.clip(1, 'ma'), R.clip(2, 'mb')]
            R.make_project(os.path.join(tmp, 'p0'), media, st, {'items': []}); _, log0 = run_xml(os.path.join(tmp, 'p0'))
            R.make_project(os.path.join(tmp, 'p1'), media, st, {'items': []}, {'media_log': {'ma': {'lut': 'x.cube', 'on': True}}}); _, log1 = run_xml(os.path.join(tmp, 'p1'))
            R.make_project(os.path.join(tmp, 'p2'), media, st, {'items': []}, {'media_log': {'ma': {'lut': 'x.cube', 'on': False}}}); _, log2 = run_xml(os.path.join(tmp, 'p2'))
            self.assertNotIn('Log 還原帶不過去', log0); self.assertIn('Log 還原帶不過去', log1); self.assertNotIn('Log 還原帶不過去', log2)   # xmlwarn：Log 另一句
            self.assertNotIn('調色帶不過去', log1, '只有 Log 不算調色')
        finally: shutil.rmtree(tmp, ignore_errors=True)


@unittest.skipUnless(R.HAS, '需要 ffmpeg、numpy、Pillow')
class AudioFxWarn(unittest.TestCase):
    """xmlwarn（fabrev C1）：片段／旁白有人聲優化或 EQ＝交棒 XML 警告「人聲優化／EQ 帶不過去」，列出 id；關著又沒 EQ＝不警告"""
    def test_warn(self):
        tmp = tempfile.mkdtemp(prefix='v2xa_')
        try:
            media = R.make_media(tmp); eq = [{'t': 'bell', 'f': 1000, 'g': 6, 'q': 1}]
            cases = {'off': ([R.clip(1, 'ma', audio_fx={'on': False, 'low': 3}), R.clip(2, 'mb')], None),
                     'on': ([R.clip(1, 'ma', audio_fx={'on': True}), R.clip(2, 'mb')], None),
                     'eq': ([R.clip(1, 'ma'), R.clip(2, 'mb', audio_fx={'on': False, 'eq': eq})], None),
                     'vo': ([R.clip(1, 'ma'), R.clip(2, 'mb')], {'voice': [{'id': 'v9', 'file': media[2], 'start_s': 0.5, 'audio_fx': {'on': True}}]})}
            got = {}
            for k, (st, vo) in cases.items():
                d = os.path.join(tmp, k); R.make_project(d, media, st, {'items': []})
                if vo: json.dump(vo, open(os.path.join(d, 'reel', 'voice.json'), 'w', encoding='utf-8'))
                j, _ = run_xml(d); got[k] = [w for w in j.get('warnings', []) if '人聲優化／EQ 帶不過去' in w]
            self.assertEqual(got['off'], []); self.assertEqual(len(got['on']), 1); self.assertIn('s1', got['on'][0])
            self.assertEqual(len(got['eq']), 1, 'EQ 關著人聲優化也照樣作用'); self.assertIn('s2', got['eq'][0])
            self.assertEqual(len(got['vo']), 1); self.assertIn('v9', got['vo'][0])
        finally: shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    unittest.main(verbosity=2)
