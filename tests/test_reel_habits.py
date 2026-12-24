# -*- coding: utf-8 -*-
"""C：建 Reel 套作者的習慣（common.pick_habits／family_create）。夾具＝test_reel_pick 的訪談母專案（甲乙兩位講者）。
  1. 每位講者第一次出場一張名字字卡（講者名、時間軸秒＝該段開頭、2 秒、淡入淡出、字級 72）；同一人第二次不再加；cards.json 讀得進 reel_data、驗證過
  2. 鉤子結束點＝第一個挑句範圍結束的時間軸秒，記在 project.json parent.hook_end_s；目標長度 45 秒、開著；沒有加大標題（字卡只有名字）
  3. 加配樂（music_add）沒給起點＝從鉤子結束點進；音效或自己給起點照給的
執行：~/venvs/editdesk/bin/python -I tests/test_reel_habits.py"""
import os, shutil, subprocess, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'core'))
from test_family import HAS, core, last, rj, wj
from test_reel_pick import S1, S2, S4, UM, build_parent, noisy_media, picks
if HAS:
    from test_family import FF


@unittest.skipUnless(HAS, '需要 ffmpeg、numpy、Pillow')
class ReelHabits(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = os.path.realpath(tempfile.mkdtemp(prefix='reelhab_'))
        cls.media = os.path.join(cls.tmp, '素材'); noisy_media(cls.media)
        cls.root = os.path.join(cls.tmp, '20261204_習慣訪談'); build_parent(cls.root, cls.media)
        req = os.path.join(cls.tmp, 'picks.json'); wj({'words': picks(S1, S2, S4)}, req)             # 甲、乙、甲
        cls.res = last(core('new_project.py', '--family-create', '--project', cls.root, '--picks', req, '--name', '習慣'))
        cls.child = os.path.normpath(cls.res['project'])

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_1_name_cards(self):
        cards = rj(self.child, '專案檔', 'cards.json')['cards']
        self.assertEqual([c['text'] for c in cards], ['甲', '乙'])                                      # 甲第二次出現（第三段）不再加
        self.assertAlmostEqual(cards[0]['start_s'], 0.0, delta=1e-6)
        self.assertAlmostEqual(cards[1]['start_s'], 58 / 30, delta=1 / 30)                              # 第二段開頭
        self.assertTrue(all(c['dur'] == 2.0 and c['fx'] == {'in': 'fade', 'out': 'fade'} and c['style']['size'] == 72 for c in cards))
        d = last(core('reel_data.py', '--project', self.child, '--no-thumbs'))
        self.assertEqual([c['text'] for c in d['cards']], ['甲', '乙'])                                 # 讀得進來、沒有大標題
        self.assertEqual(len(d['cards']), 2)

    def test_2_hook_and_target(self):
        pj = rj(self.child, 'project.json')
        self.assertAlmostEqual(pj['parent']['hook_end_s'], 58 / 30, delta=1 / 30)                       # 鉤子＝第一個範圍（第一段 58 格）
        self.assertEqual((pj['output']['target_seconds'], pj['output']['target_enabled']), (45.0, True))

    def test_3_music_starts_after_hook(self):
        aud = os.path.join(self.tmp, 'bgm.wav')
        subprocess.run([FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'sine=frequency=220:duration=8', aud], check=True)
        def add(**kw):
            req = os.path.join(self.tmp, 'm.json'); wj(dict({'op': 'music_add', 'file': aud}, **kw), req)
            return last(core('reel_edit.py', '--project', self.child, '--file', req))
        r = add(); self.assertTrue(r['ok']); self.assertAlmostEqual(r['music']['start_s'], 58 / 30, delta=1 / 30)
        r = add(start_s=0.5); self.assertEqual(r['music']['start_s'], 0.5)                              # 自己給起點照給
        r = add(kind='sfx', start_s=0.0); self.assertEqual(r['music']['start_s'], 0.0)


if __name__ == '__main__': unittest.main()
