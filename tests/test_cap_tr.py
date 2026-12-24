"""字幕「翻譯英文內容」（C4）：快取鍵／待辦／套用／ASS 與 SRT 輸出跟開關。PYTHONUTF8=1 python tests/test_cap_tr.py"""
import json, os, shutil, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import caption_style as CS


def mk(tmp):
    D = os.path.join(tmp, 'captions'); os.makedirs(D)
    cues = [{'i': 1, 's': 0.0, 'e': 2.0, 'r0': 0.0, 'r1': 2.0, 'lines': ['Hello world, nice to meet you']},
            {'i': 2, 's': 2.0, 'e': 4.0, 'r0': 2.0, 'r1': 4.0, 'lines': ['這是中文句子']},
            {'i': 3, 's': 4.0, 'e': 6.0, 'r0': 4.0, 'r1': 6.0, 'lines': ['我用 Premiere 剪片']},
            {'i': 4, 's': 6.0, 'e': 8.0, 'r0': 6.0, 'r1': 8.0, 'lines': ['Hello world, nice to meet you']}]
    json.dump(cues, open(os.path.join(D, 'captions_cues.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    CS.write_srt(os.path.join(D, 'captions.srt'), cues)
    json.dump({'output': {'width': 1920, 'height': 1080}}, open(os.path.join(tmp, 'project.json'), 'w'))
    return cues


class CapTr(unittest.TestCase):
    def setUp(self): d = os.path.join(ROOT, '_build', 'tmp'); os.makedirs(d, exist_ok=True); self.tmp = tempfile.mkdtemp(dir=d); self.cues = mk(self.tmp)
    def tearDown(self): shutil.rmtree(self.tmp, ignore_errors=True)

    def test_needs(self):
        self.assertTrue(CS.tr_needs('Hello world'))
        self.assertFalse(CS.tr_needs('這是中文句子'))
        self.assertFalse(CS.tr_needs('我用 Premiere 剪片'))   # 中文為主、夾英文名詞：不翻
        self.assertFalse(CS.tr_needs('OK'))

    def test_todo_dedupe_and_cache(self):
        r = CS.tr_todo(self.tmp, self.cues)
        self.assertEqual((r['total'], r['done'], len(r['todo'])), (2, 0, 1))   # 兩條同句只列一次
        h = r['todo'][0]['h']; self.assertEqual(h, CS.tr_hash('Hello world, nice to meet you'))
        json.dump({'v': 1, 'tr': {h: '哈囉世界，很高興認識你'}}, open(CS.tr_path(self.tmp), 'w', encoding='utf-8'), ensure_ascii=False)
        r = CS.tr_todo(self.tmp, self.cues); self.assertEqual((r['total'], r['done'], len(r['todo'])), (2, 2, 0))   # 快取命中：不再待辦
        c2 = [dict(c) for c in self.cues]; c2[0]['lines'] = ['Hello world, nice to see you']   # 原文改了 → 鍵變 → 重翻
        r = CS.tr_todo(self.tmp, c2); self.assertEqual((r['done'], len(r['todo'])), (1, 1))

    def test_apply_keeps_original(self):
        h = CS.tr_hash('Hello world, nice to meet you')
        json.dump({'v': 1, 'tr': {h: '哈囉世界，很高興認識你'}}, open(CS.tr_path(self.tmp), 'w', encoding='utf-8'), ensure_ascii=False)
        out = CS.tr_apply(self.tmp, self.cues, 17)
        self.assertEqual(''.join(out[0]['lines']).replace('，', ''), '哈囉世界很高興認識你'); self.assertEqual(out[1]['lines'], ['這是中文句子'])
        self.assertEqual(self.cues[0]['lines'], ['Hello world, nice to meet you'])   # 不動原本的 cues

    def test_ass_and_srt_follow_switch(self):
        h = CS.tr_hash('Hello world, nice to meet you')
        json.dump({'v': 1, 'tr': {h: '哈囉世界很高興認識你'}}, open(CS.tr_path(self.tmp), 'w', encoding='utf-8'), ensure_ascii=False)
        r = CS.write_ass(self.tmp); a = open(r['ass'], encoding='utf-8').read()
        self.assertIn('Hello world', a); self.assertNotIn('哈囉', a); self.assertIsNone(CS.tr_srt(self.tmp))   # 開關關：原文
        st = CS.load_style(self.tmp); st['tr'] = True; CS.save_style(self.tmp, st)
        r = CS.write_ass(self.tmp); a = open(r['ass'], encoding='utf-8').read()
        self.assertIn('哈囉', a); self.assertNotIn('Hello world', a)
        self.assertEqual(r['cues'][0]['lines'], ['Hello world, nice to meet you'])   # 回給面板的仍是原文
        s = CS.tr_srt(self.tmp); self.assertIn('哈囉', s); self.assertIn('這是中文句子', s)
        self.assertIn('Hello world', open(os.path.join(self.tmp, 'captions', 'captions.srt'), encoding='utf-8').read())   # 母檔仍是原文
        st['tr'] = False; CS.save_style(self.tmp, st); self.assertNotIn('tr', CS.load_style(self.tmp))


if __name__ == '__main__': unittest.main()
