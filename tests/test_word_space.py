"""英文詞之間補空格（common.word_space／reel_asr._tokens）。python -I -X utf8 tests/test_word_space.py"""
import os, sys, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import common as C
import reel_asr


def j(ws):
    out = ''
    for w in ws: out += (' ' if out and C.word_space(out, w) else '') + w
    return out


class WordSpace(unittest.TestCase):
    def test_en(self): self.assertEqual(j(['I', 'love', 'you']), 'I love you')
    def test_apostrophe(self): self.assertEqual(j(['I', "don't", 'know']), "I don't know")
    def test_digit(self): self.assertEqual(j(['這是', '3D', 'model']), '這是3D model')
    def test_mixed_zh(self): self.assertEqual(j(['我', '喜歡', 'Apple', '手機']), '我喜歡Apple手機')
    def test_punct(self): self.assertFalse(C.word_space('hello', ','))
    def test_url(self): self.assertEqual(j(['visit', 'apple.com', 'now']), 'visit apple.com now')
    def test_reel_tokens(self):
        raw = [{'s': 0, 'e': 3, 't': 'I love you', 'w': [[0, 1, 'I'], [1, 2, 'love'], [2, 3, 'you']]}]
        self.assertEqual(''.join(w for _, _, w in reel_asr._tokens(raw, 0, 3)), 'I love you')
        raw = [{'s': 0, 'e': 3, 't': 'x', 'w': [[0, 1, 'I'], [1, 2, ' love'], [2, 3, '你']]}]
        self.assertEqual(''.join(w for _, _, w in reel_asr._tokens(raw, 0, 3)), 'I love你')


if __name__ == '__main__': unittest.main()
