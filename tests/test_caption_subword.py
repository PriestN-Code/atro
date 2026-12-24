"""英文被 ASR 拆成子詞（Whisper：P｜rem｜iere）字幕不補空白；Qwen 英文單字之間（Final｜Cut）照舊補；使用者改字後照使用者的字。
python -I -X utf8 tests/test_caption_subword.py"""
import json, os, shutil, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core')); sys.path.insert(0, os.path.join(ROOT, 'tests'))
import test_proof as TP


def seg(toks, t):
    return {'s': 0.0, 'e': 0.2 * len(toks), 't': t, 'w': [[round(0.2 * i, 2), round(0.2 * i + 0.2, 2), w] for i, w in enumerate(toks)]}


class Sub(unittest.TestCase):
    def setUp(self): self.d = tempfile.mkdtemp(prefix='capsub_')
    def tearDown(self): shutil.rmtree(self.d, ignore_errors=True)

    def text(self, toks, t):
        TP.make_proj(self.d, [('小安', '先放著'), ('阿哲', '好的')])
        json.dump([seg(toks, t)], open(os.path.join(self.d, 'talk', 'transcript_小安.json'), 'w', encoding='utf-8'), ensure_ascii=False)
        cues = TP.build(self.d)
        return ''.join(w[2] for c in cues for w in c['wk']).replace('好的', '')

    def test_whisper_subwords(self):   # Windows Whisper large-v3 實際輸出
        self.assertEqual(self.text(['P', 'rem', 'iere', '或', 'F', 'inal', ' Cut', '做微調'], 'Premiere或Final Cut做微調'), 'Premiere或Final Cut做微調')

    def test_qwen_words(self):         # Qwen：英文單字一個 token、都沒前置空白 → 單字之間要補空白
        self.assertEqual(self.text(['用', 'Final', 'Cut', 'Pro', '剪'], '用Final Cut Pro剪'), '用Final Cut Pro剪')

    def test_user_edit(self):          # op:cue 改字後：第一個詞換成使用者打的字、其餘清空，保留前置空白標記
        self.assertEqual(self.text(['Premiere或', '', '', '', 'F', 'inal', ' Cut', '做微調'], 'Premiere或Final Cut做微調'), 'Premiere或Final Cut做微調')


if __name__ == '__main__': unittest.main()
