# -*- coding: utf-8 -*-
"""N2〔備份後重交〕：設定類保留（分軌開關與音量、聲音設定、輸出範圍、開頭留空）、內容類清掉（字卡、音樂、旁白、疊加、換過的機位、中間間隙），
確認框資料（family_handoff_info 的 targets[].redo）逐項給數量。夾具＝test_tofree 的訪談母專案（剪輯清單補 src_id）。
執行：~/venvs/editdesk/bin/python -I tests/test_n2_redo.py"""
import json, os, shutil, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'core'))
from test_family import HAS, core, last, make_media, rj, wj
import test_tofree as T


@unittest.skipUnless(HAS, '需要 ffmpeg、numpy、Pillow')
class Redo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = os.path.realpath(tempfile.mkdtemp(prefix='n2redo_'))
        cls.media = os.path.join(cls.tmp, '素材'); make_media(cls.media)
        cls.root = os.path.join(cls.tmp, '20261205_重交訪談'); T.build(cls.root, cls.media)
        cf = rj(cls.root, 'speaker_switch', 'cutlist_final.json')
        for c in cf['clips']: c['src_id'] = 'c%d' % c['id']
        wj(cf, cls.root, 'speaker_switch', 'cutlist_final.json')
        cls.res = last(core('new_project.py', '--family-handoff', '--project', cls.root)); cls.child = os.path.normpath(cls.res['project'])
        cls.orig = rj(cls.child, '專案檔', 'story.json')
        d = os.path.join(cls.child, '專案檔')
        sj = rj(cls.child, '專案檔', 'story.json'); other = next(m['id'] for m in sj['media'] if m['id'] != sj['story'][1]['media'])
        sj['story'][0]['gap_s'] = 1.5; sj['story'][2]['gap_s'] = 0.5; sj['story'][1]['media'] = other
        sj['media'] = sj['media'] + [m for m in cls.orig['media'] if m['id'] == other and m not in sj['media']]
        wj(sj, d, 'story.json')
        cls.tracks = {'spk:spk_x': {'mute': False, 'solo': False, 'gain_db': 2.5}, 'main': {'mute': True, 'solo': False, 'gain_db': 0.0}}
        st = {'tracks': cls.tracks, 'audio': {'loudnorm': False, 'duck': False}, 'range': {'in_s': 1.0, 'out_s': 4.0}, 'export': {'preset': 'ig', 'range_on': True}, 'vo_script': '旁白稿'}
        wj(st, d, 'settings.json')
        wj({'cards': [{'id': 'k1', 't': 0, 'dur': 1}, {'id': 'k2', 't': 2, 'dur': 1}]}, d, 'cards.json')
        wj({'music': [{'id': 'm1', 'file': 'x.mp3'}]}, d, 'music.json'); wj({'voice': [{'id': 'v1', 'file': 'y.wav'}]}, d, 'voice.json'); wj({'items': [{'id': 'o1'}]}, d, 'layers.json')

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_1_info_counts(self):
        info = last(core('new_project.py', '--family-handoff', '--info', '--project', self.root)); r = info['targets'][0]['redo']
        self.assertEqual(r['wipe'], {'cards': 2, 'music': 1, 'voice': 1, 'layers': 1, 'gaps': 1, 'cams': 1, 'script': 1})
        self.assertEqual(r['keep']['lead_s'], 1.5); self.assertEqual(r['keep']['tracks'], 2); self.assertEqual(r['keep']['audio'], 1); self.assertEqual(r['keep']['range'], 1)

    def test_2_replace_keeps_settings_clears_content(self):
        res = last(core('new_project.py', '--family-handoff', '--mode', 'replace', '--project', self.root)); self.assertTrue(res.get('replaced'))
        d = os.path.join(self.child, '專案檔'); st = rj(self.child, '專案檔', 'settings.json')
        self.assertEqual(st['tracks'], self.tracks); self.assertEqual(st['audio'], {'loudnorm': False, 'duck': False})
        self.assertEqual(st['range'], {'in_s': 1.0, 'out_s': 4.0}); self.assertEqual(st['export']['range_on'], True); self.assertNotIn('vo_script', st)
        for f in ('cards.json', 'music.json', 'voice.json', 'layers.json'): self.assertFalse(os.path.exists(os.path.join(d, f)), f)
        sj = rj(self.child, '專案檔', 'story.json'); gaps = [s.get('gap_s') for s in sj['story']]
        self.assertEqual(gaps[0], 1.5); self.assertTrue(all(not g for g in gaps[1:]))                       # 開頭留空保留、中間間隙清掉
        rel = {m['id']: m['rel'] for m in sj['media']}
        self.assertEqual([rel[s['media']] for s in sj['story']], [c[0] for c in T.CLIPS])                  # 換過的機位回到訪談的
        info = last(core('new_project.py', '--family-handoff', '--info', '--project', self.root))
        self.assertEqual(info['targets'][0]['redo']['wipe'], {})                                           # 清完再盤點＝沒有內容會被清


if __name__ == '__main__': unittest.main()
