# -*- coding: utf-8 -*-
"""vmulti：正片交棒檔的影像多軌（core/reel_xml.py）。夾具＝test_tofree 的訪談母專案（全景＋甲〔含續錄檔〕＋乙，5 段）交棒出來的正片。
  1. Premiere XML：每台攝影機一條影像軌（順序＝訪談數字鍵順序），每段在每台各一個片段、起訖相同；目前用的那台啟用、其他停用；備用片段的入點＝同一刻（差 ≤1 格）
  2. FCPXML：主故事線照舊；其他機位＝停用的連接片段（lane＝第幾台）
  3. 溶接：有溶接的那段啟用片段接在前一段那條軌上（溶接不能跨軌），啟用片段合起來仍然頭尾相接
  4. 換機位後再出：啟用的那台跟著換、主混音片段不變
  5. 換機位後出片（MP4）：總幀數不變、聲音逐樣本相同（輸出只用目前那台；主混音位置不變）
執行：~/venvs/editdesk/bin/python -I tests/test_vmulti_xml.py（要 ffmpeg、numpy、Pillow）"""
import os, shutil, sys, tempfile, unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'core'))
import common as C
from test_family import HAS, core, last, make_media, rj, wj
from test_tofree import CLIPS, build, pcm
import reel_data

OFF = {'camA.mp4': 1.0, 'wide.mp4': 0.5, 'camA2.mp4': -5.0, 'camB.mp4': 0.75}
ORDER = ['camA', 'camB', 'wide']                                       # 夾具有代理檔＝特寫在前、全景最後（common.cam_order，同訪談數字鍵）；續錄檔 camA2 歸甲那台
TRK = {'camA.mp4': 0, 'camA2.mp4': 0, 'camB.mp4': 1, 'wide.mp4': 2}


@unittest.skipUnless(HAS, '需要 ffmpeg、numpy、Pillow')
class VmultiXml(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = os.path.realpath(tempfile.mkdtemp(prefix='vmxml_'))
        cls.media = os.path.join(cls.tmp, '素材'); make_media(cls.media)
        cls.root = os.path.join(cls.tmp, '20261204_多軌訪談'); build(cls.root, cls.media)
        cls.child = os.path.normpath(last(core('new_project.py', '--family-handoff', '--project', cls.root))['project'])
        cls.story0 = rj(cls.child, '專案檔', 'story.json')

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self): wj(self.story0, self.child, '專案檔', 'story.json')

    def export(self):
        r = last(core('reel_xml.py', '--project', self.child)); self.assertTrue(r['ok'], r)
        ex = os.path.join(self.child, 'exports')
        pr = ET.parse([os.path.join(ex, f) for f in os.listdir(ex) if f.endswith('_premiere.xml')][0]).getroot()
        fc = ET.parse([os.path.join(ex, f) for f in os.listdir(ex) if f.endswith('.fcpxml')][0]).getroot()
        return pr, fc, r

    def tracks(self, pr):
        out = []
        for t in pr.findall('./sequence/media/video/track')[:3]:
            out.append([{'name': c.find('name').text, 'on': c.find('enabled').text == 'TRUE', 'a': int(c.find('start').text), 'b': int(c.find('end').text), 'in': int(c.find('in').text), 'out': int(c.find('out').text)} for c in t.findall('clipitem')])
        return out

    def test_1_premiere_tracks(self):
        pr, _fc, _r = self.export(); tk = self.tracks(pr)
        self.assertEqual([sorted({c['name'].rstrip('2') for c in t}) for t in tk], [[n] for n in ORDER])
        spans = [(0, 75), (75, 135), (135, 165), (165, 225), (225, 270)]
        for i, t in enumerate(tk): self.assertEqual([(c['a'], c['b']) for c in t], spans, '第 %d 條軌每段各一個片段、起訖相同' % (i + 1))
        on = [[c['on'] for c in t] for t in tk]
        self.assertEqual(on, [[TRK[f] == i for f, *_ in CLIPS] for i in range(3)])
        for i, t in enumerate(tk):                                     # 每個片段的入點＝那台在同一刻（錄音機秒＋那個檔的偏移），差 ≤1 格
            for c, (_f, _o, r0, r1) in zip(t, CLIPS):
                self.assertLessEqual(abs(c['in'] - (r0 + OFF[c['name'] + '.mp4']) * 30), 1.0, (i, c)); self.assertEqual(c['out'] - c['in'], c['b'] - c['a'])
        self.assertEqual(tk[0][2]['name'], 'camA2')                    # 第 3 段本來就用續錄檔；甲那台其他段的備用＝主檔
        self.assertEqual([c['name'] for c in tk[0]][:2], ['camA', 'camA'])
        self.assertEqual(len(pr.findall('./sequence/media/video/track')), 3)

    def test_2_fcpxml_lanes(self):
        _pr, fc, _r = self.export()
        sp = [e for e in fc.find('.//sequence/spine') if e.tag == 'asset-clip']
        self.assertEqual([e.get('name') for e in sp], [f[:-4] for f, *_ in CLIPS])
        for e, (f, *_r) in zip(sp, CLIPS):
            alt = [c for c in e.findall('asset-clip') if int(c.get('lane')) > 0]
            self.assertEqual(sorted(int(c.get('lane')) for c in alt), sorted({1, 2, 3} - {TRK[f] + 1}))
            for c in alt:
                self.assertEqual((c.get('enabled'), c.get('srcEnable'), c.get('offset'), c.get('duration')), ('0', 'video', e.get('start'), e.get('duration')))
                self.assertEqual(ORDER[int(c.get('lane')) - 1], c.get('name').rstrip('2'))

    def test_3_dissolve_same_track(self):
        st = rj(self.child, '專案檔', 'story.json'); st['story'][1]['trans_in'] = {'type': 'dissolve', 'dur': 0.4}; wj(st, self.child, '專案檔', 'story.json')
        pr, _fc, _r = self.export(); tk = self.tracks(pr)
        on = sorted((c['a'], c['b'], i, c['name']) for i, t in enumerate(tk) for c in t if c['on'])
        self.assertEqual([(i, n) for _a, _b, i, n in on], [(0, 'camA'), (0, 'wide'), (0, 'camA2'), (1, 'camB'), (0, 'camA')])   # 第 2 段（全景）接在甲那條軌上
        for (a0, b0, *_), (a1, b1, *_) in zip(on, on[1:]): self.assertEqual(b0, a1)
        self.assertEqual([len(t.findall('transitionitem')) for t in pr.findall('./sequence/media/video/track')[:3]], [1, 0, 0])
        for t in tk:                                                   # 同一條軌上不重疊
            e = 0
            for c in t: self.assertGreaterEqual(c['a'], e); e = c['b']

    def test_4_after_switch(self):
        pr0, _f, _r = self.export(); mm0 = [(c.find('start').text, c.find('in').text) for c in pr0.iter('clipitem') if (c.get('id') or '').startswith('mm1-')]
        spec = C.load_spec(self.child); st = rj(self.child, '專案檔', 'story.json')
        media = [{'id': reel_data.media_id(rel), 'rel': rel, 'abs': ab, 'kind': kind, 'dur': 12.0} for rel, ab, kind in reel_data.list_files(spec)[0]]
        reel_data.rec_offsets(spec, media); cams = reel_data.cam_tracks(self.child, spec, media)
        self.assertEqual([c['key'] for c in cams], ['甲', '乙', 'wide'])
        new, why = reel_data.cam_switch(st['story'][0], cams, {m['id']: m for m in media}, 1); self.assertEqual(why, '')
        st['story'][0] = new; wj(st, self.child, '專案檔', 'story.json')
        pr, _fc, _r = self.export(); tk = self.tracks(pr)
        self.assertEqual([t[0]['on'] for t in tk], [False, True, False])
        self.assertEqual([(c.find('start').text, c.find('in').text) for c in pr.iter('clipitem') if (c.get('id') or '').startswith('mm1-')], mm0)

    def test_5_render_after_switch(self):
        wj({'audio': {'loudnorm': False}}, self.child, '專案檔', 'settings.json')
        def render():
            r = last(core('reel_render.py', '--project', self.child, env={'EDITDESK_REEL_ENC': 'cpu'})); self.assertTrue(r['ok'], r)
            return r.get('frames'), pcm(r['file'])
        f0, a0 = render()
        spec = C.load_spec(self.child); st = rj(self.child, '專案檔', 'story.json')
        media = [{'id': reel_data.media_id(rel), 'rel': rel, 'abs': ab, 'kind': kind, 'dur': 12.0} for rel, ab, kind in reel_data.list_files(spec)[0]]
        reel_data.rec_offsets(spec, media); cams = reel_data.cam_tracks(self.child, spec, media); by = {m['id']: m for m in media}
        for i, to in ((0, 1), (3, 2), (4, 2)):                         # 甲→乙、乙→全景、甲→全景
            new, why = reel_data.cam_switch(st['story'][i], cams, by, to); self.assertEqual(why, ''); st['story'][i] = new
        wj(st, self.child, '專案檔', 'story.json')
        f1, a1 = render()
        self.assertEqual(f0, f1); self.assertEqual(len(a0), len(a1))
        import numpy as np
        self.assertEqual(float(np.max(np.abs(a0 - a1))), 0.0)


if __name__ == '__main__':
    unittest.main(verbosity=1)
