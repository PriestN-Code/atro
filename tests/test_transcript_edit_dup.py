"""transcript_edit 同起點兩段（Whisper 重疊段）改字＋復原＋重做（undofix）。python -I -X utf8 tests/test_transcript_edit_dup.py"""
import copy, json, os, shutil, subprocess, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TE = os.path.join(ROOT, 'core', 'transcript_edit.py')


def seg(s, text, cw=0.2):
    return {'s': s, 'e': round(s + cw * len(text), 3), 't': text, 'w': [[round(s + k * cw, 3), round(s + (k + 1) * cw - .02, 3), c] for k, c in enumerate(text)]}


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='te_dup_'); os.makedirs(os.path.join(self.d, 'talk'))
        # 兩個同起點的段（5.0 開頭）＋前後各一般段
        self.segs = [seg(1.0, '前面一句'), seg(5.0, '農作物有問題啊'), seg(5.0, '還有魚啊'), seg(9.0, '後面一句')]
        self.p = os.path.join(self.d, 'talk', 'transcript_A.json')
        json.dump(self.segs, open(self.p, 'w', encoding='utf-8'), ensure_ascii=False)
        self.n = 0

    def tearDown(self): shutil.rmtree(self.d, ignore_errors=True)

    def run_te(self, req):
        self.n += 1; f = os.path.join(self.d, 'req%d.json' % self.n); json.dump(req, open(f, 'w', encoding='utf-8'), ensure_ascii=False)
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', TE, '--project', self.d, '--file', f], capture_output=True, text=True, encoding='utf-8')
        return json.loads(r.stdout.strip().splitlines()[-1])

    def cur(self): return json.load(open(self.p, encoding='utf-8'))

    def cue(self, i, text):
        g = self.cur()[i]
        return {'op': 'cue', 'speaker': 'A', 'toks': [[w[0], w[1], w[2]] for w in g['w']], 'text': text}

    def test_dup_cue_undo_redo(self):
        for i, new in ((1, '農作物有問提啊'), (2, '還有魚阿')):
            self.setUp() if i == 2 else None
            before = self.cur(); req = self.cue(i, new)
            r = self.run_te(req); self.assertTrue(r.get('ok'), r)
            after = self.cur(); self.assertEqual(after[i]['t'], new)
            for j in range(len(before)):
                if j != i: self.assertEqual(after[j], before[j], '別段被動到 %d' % j)
            u = self.run_te({'op': 'undo'}); self.assertTrue(u.get('ok'), u)
            self.assertEqual(self.cur(), before, '復原後逐字稿沒完全還原')
            r2 = self.run_te(req); self.assertTrue(r2.get('ok'), r2)      # 重做＝同請求再送一次
            self.assertEqual(self.cur(), after)
            self.run_te({'op': 'undo'}); self.assertEqual(self.cur(), before)

    def test_two_edits_then_two_undos(self):
        before = self.cur()
        self.run_te(self.cue(1, '農作物有問提啊')); self.run_te(self.cue(2, '還有魚阿'))
        self.run_te({'op': 'undo'}); self.run_te({'op': 'undo'})
        self.assertEqual(self.cur(), before)

    def test_legacy_history_no_index(self):
        """舊紀錄沒有 i：復原要讀得到、不崩，且同 s 時對回詞數相同的段"""
        before = self.cur(); self.run_te(self.cue(2, '還有魚阿'))
        hp = os.path.join(self.d, 'talk', 'transcript_edits.json'); h = json.load(open(hp, encoding='utf-8'))
        for e in h:
            for x in e.get('segs', []): x.pop('i', None)
            e.pop('i', None)
        json.dump(h, open(hp, 'w', encoding='utf-8'), ensure_ascii=False)
        self.assertTrue(self.run_te({'op': 'undo'}).get('ok')); self.assertEqual(self.cur(), before)

    def test_old_w_is_deep_copied_in_set(self):
        before = self.cur(); r = self.run_te({'op': 'set', 'speaker': 'A', 's': 1.0, 'text': '前面二句'}); self.assertTrue(r.get('ok'), r)
        u = self.run_te({'op': 'undo'}); self.assertEqual(''.join(w[2] for w in u['w']), '前面一句'); self.assertEqual(self.cur(), before)

    def test_normal_cue_across_segs(self):
        before = self.cur(); g = self.cur(); toks = [[w[0], w[1], w[2]] for w in g[0]['w']]
        r = self.run_te({'op': 'cue', 'speaker': 'A', 'toks': toks, 'text': '前面三句'}); self.assertTrue(r.get('ok'), r)
        self.assertEqual(self.cur()[0]['t'], '前面三句'); self.run_te({'op': 'undo'}); self.assertEqual(self.cur(), before)


if __name__ == '__main__': unittest.main()
