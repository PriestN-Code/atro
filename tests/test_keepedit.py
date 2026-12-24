"""使用者手動改過的字原樣保留（nx-78-keepedit，2026-12-24）：重產字幕時不再簡轉繁、不套用語對照；沒改過的字照舊轉。
python -I -X utf8 tests/test_keepedit.py      （KEEPEDIT_CORE＝別份 core：拿舊程式重現）
涵蓋：字幕清單改字（cue）、AI／整句改字（set）、復原、外包校對、換說話人、沿用舊分析、用語對照（單詞與跨 token）、重新分字用的句子鍵、舊專案沒有記號。"""
import json, os, shutil, subprocess, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE = os.environ.get('KEEPEDIT_CORE') or os.path.join(ROOT, 'core')
sys.path[:0] = [CORE, os.path.join(ROOT, 'tests')]
import test_proof as TP
TP.CORE = CORE
import caption_proof as P

SENTS = [('小安', '我去過西西裡島那裡很漂亮。'), ('阿哲', '這裡是臺灣的臺北。'), ('小安', '后面还有一個软件。'), ('阿哲', '我阿罵支持你。')]
jr = lambda p: json.load(open(p, encoding='utf-8'))
def jw(p, o): json.dump(o, open(p, 'w', encoding='utf-8'), ensure_ascii=False)


class Keep(unittest.TestCase):
    CAP = {'s2t': True}

    def setUp(self):
        self.d = os.path.join(tempfile.mkdtemp(prefix='keep_'), 'p'); TP.make_proj(self.d, SENTS, captions=self.CAP); TP.build(self.d)
    def tearDown(self): shutil.rmtree(os.path.dirname(self.d), ignore_errors=True)

    def tp(self, who): return os.path.join(self.d, 'talk', 'transcript_%s.json' % who)
    def srt(self): return '|'.join(''.join(b.splitlines()[2:]) for b in TP.srt_blocks(os.path.join(self.d, 'captions', 'captions.srt'))[1])
    def rebuild(self): TP.build(self.d); return self.srt()

    def edit(self, req):
        f = os.path.join(self.d, 'req.json'); jw(f, req)
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(CORE, 'transcript_edit.py'), '--project', self.d, '--file', f], capture_output=True, text=True, encoding='utf-8')
        j = json.loads(r.stdout.strip().splitlines()[-1]); self.assertTrue(j.get('ok'), (j, r.stderr)); return j

    def cue(self, old, new):
        """字幕清單改字：找到含 old 的那條，換成 new（同畫面送的 toks＋整條新文字）"""
        c = next(c for c in jr(os.path.join(self.d, 'captions', 'captions_master.json')) if old in ''.join(c['lines']))
        return self.edit({'op': 'cue', 'speaker': c['who'][0], 'toks': c['wk'], 'text': ''.join(c['lines']).replace(old, new)})

    def test_auto_text_unchanged(self):                      # 沒改過＝照舊轉
        self.assertEqual(self.srt(), '我去過西西裡島那裡很漂亮|這裡是臺灣的臺北|後面還有一個軟件|我阿罵支持你')

    def test_cue_edit(self):
        self.cue('西西裡島', '西西里島'); s = self.rebuild()
        self.assertIn('西西里島那裡很漂亮', s)                  # 改的那個字留著；同一條沒改的「那裡」照舊
        self.cue('臺灣', '台灣'); s = self.rebuild(); self.assertIn('這裡是台灣的臺北', s); self.assertIn('西西里島', s)
        self.assertEqual(self.rebuild(), s)                    # 再重產幾次都一樣

    def test_cue_same_raw(self):                             # 逐字稿原本就是「台」、畫面顯示「臺」，使用者改成「台」：檔案的字沒變也要記住
        S = jr(self.tp('阿哲')); g = S[0]
        for w in g['w']: w[2] = w[2].replace('臺', '台')
        g['t'] = ''.join(w[2] for w in g['w']); jw(self.tp('阿哲'), S); self.assertIn('臺灣的臺北', self.rebuild())
        self.cue('臺灣', '台灣'); self.assertIn('台灣的臺北', self.rebuild())
        self.edit({'op': 'undo'}); self.assertIn('臺灣的臺北', self.rebuild())

    def test_undo(self):
        a = jr(self.tp('小安')); s0 = self.srt(); self.cue('西西裡', '西西里'); self.rebuild(); self.cue('漂亮', '好台'); self.assertIn('西西里島那裡很好台', self.rebuild())
        self.edit({'op': 'undo'}); self.assertIn('西西里島那裡很漂亮', self.rebuild())
        self.edit({'op': 'undo'}); self.assertEqual(self.rebuild(), s0); self.assertEqual(jr(self.tp('小安')), a)

    def test_set_edit(self):                                 # AI 改字：整句
        g = jr(self.tp('小安'))[0]
        self.edit({'op': 'set', 'speaker': '小安', 's': g['s'], 'text': g['t'].replace('西西裡', '西西里')}); self.assertIn('西西里島那裡很漂亮', self.rebuild())
        self.edit({'op': 'undo'}); self.assertIn('西西裡島', self.rebuild())

    def test_set_partial_token(self):                        # 一個詞好幾個字（Whisper）：只有改的字原樣，同一個詞裡沒改的字照舊轉
        S = jr(self.tp('小安')); g = S[1]; w = g['w']
        g['w'] = [[w[0][0], w[1][1], '后面'], [w[2][0], w[4][1], ' 发现里'], [w[5][0], w[-1][1], '头。']]; g['t'] = ''.join(x[2] for x in g['w']); jw(self.tp('小安'), S)
        self.assertIn('後面發現裡頭', self.rebuild())
        self.edit({'op': 'set', 'speaker': '小安', 's': g['s'], 'text': '后面 发现台头。'}); self.assertIn('後面發現台頭', self.rebuild())

    def test_set_over_kept(self):                            # 同一個詞先後改兩次（清單改一次、AI 整句再改一次）：兩次改的字都留著
        S = jr(self.tp('小安')); g = S[1]; w = g['w']; g['w'] = [[w[0][0], w[3][1], '這裡很颱'], [w[4][0], w[-1][1], '風。']]; g['t'] = '這裡很颱風。'; jw(self.tp('小安'), S)
        self.assertIn('這裡很颱風', self.rebuild()); self.cue('這裡很颱', '這里很颱'); self.assertIn('這里很颱風', self.rebuild())
        self.edit({'op': 'set', 'speaker': '小安', 's': g['s'], 'text': '這里很台風。'}); self.assertIn('這里很台風', self.rebuild())
        self.edit({'op': 'set', 'speaker': '小安', 's': g['s'], 'text': '這里台風。'}); self.assertIn('這里台風', self.rebuild())     # 只刪字：留下來的手改字照樣保留

    def test_proof(self):                                    # 外包校對回傳（附檔合併、台語提示採用也走同一個 apply）
        a0 = open(self.tp('小安'), 'rb').read()
        r = P.export(self.d); self.assertTrue(r['ok'], r); bl = TP.srt_blocks(r['give'])[1]
        f = os.path.join(self.d, 'back.srt'); open(f, 'w', encoding='utf-8').write(TP.rewrite(bl, lambda i, tc, L: TP.blk(i, tc, [''.join(L).replace('西西裡', '西西里')])))
        a = P.analyze(self.d, f); self.assertTrue(a['ok'], a); it = [x for x in a['items'] if x['st'] == 'ok']; self.assertEqual(len(it), 1)
        res = P.apply(self.d, {'batch': a['batch'], 'picks': [{'k': it[0]['k'], 'take': 'ext'}]})
        self.assertEqual((res['applied'], res['drift']), (1, [])); self.assertIn('西西里島那裡', self.srt())
        self.assertTrue(P.undo(self.d)['ok']); self.assertEqual(open(self.tp('小安'), 'rb').read(), a0); self.assertIn('西西裡島', self.srt())

    def test_set_speaker(self):                              # 換說話人：詞搬到另一位，記號跟著走
        import sub_reuse as R
        self.cue('西西裡', '西西里'); self.cue('漂亮', '好台'); self.rebuild(); K = jr(self.tp('小安'))[0]['w']
        jw(os.path.join(self.d, 'captions', 'breaks.json'), []); jw(os.path.join(self.d, 'captions', 'timing.json'), [])
        p = jr(os.path.join(self.d, 'project.json')); p['deliver'] = {'project': {}}; jw(os.path.join(self.d, 'project.json'), p)
        R.set_speaker(self.d, {'from': '小安', 'to': '阿哲', 'toks': K[:6]}, snap=False, rebuild=False)
        s = self.rebuild(); self.assertIn('西西里', s); self.assertIn('好台', s)

    def test_reuse(self):                                    # 沿用舊分析／附檔：手動改過的字帶著記號到新片；沒改過的、新聽寫的照舊轉
        import sub_reuse as R
        self.cue('西西裡', '西西里'); self.rebuild(); K = lambda L: [w[2] for c in L for w in c['wk'] if len(w) > 3]
        old = R.old_cues(self.d); self.assertEqual((K(old), K(R.delivered_cues(self.d))), (['里'], ['里']))
        its, _ = R.reuse_items([{'a': 0.0, 'b': 60.0, 'off': 0.0, 'score': 1.0}], old); self.assertEqual(K(its), ['里'])
        self.assertEqual(R.retext([[0, 1, '裡'], [1, 2, '台']], '里台'), [[0, 1, '里', 1], [1, 2, '台']])      # 直接改 SRT 的字
        w = lambda t0, s: [[round(t0 + k * .2, 3), round(t0 + k * .2 + .18, 3), c] for k, c in enumerate(s)]
        it = lambda k, t0, s, st: {'k': k, 's': t0, 'e': t0 + len(s) * .2, 'who': '小安', 'text': s, 'wk': w(t0, s), 'st': st}
        os.makedirs(os.path.join(self.d, 'captions', 'match')); os.makedirs(os.path.join(self.d, 'speaker_switch'), exist_ok=True)
        jw(os.path.join(self.d, 'captions', 'match', 'result.json'), {'source': {'speakers': ['小安'], 'name': 'x'}, 'items': [dict(a, wk=[x + [1] if x[2] == '里' else x for x in a['wk']]) if a['st'] == 'same' else a for a in (it(1, 1.0, '西西里那台', 'same'), it(2, 4.0, '這里', 'new'))]})
        p = jr(os.path.join(self.d, 'project.json')); p['sub'] = {}; jw(os.path.join(self.d, 'project.json'), p)
        ec, R.ensure_cutlist = R.ensure_cutlist, lambda proj: None; bd, R.build = R.build, lambda proj: TP.build(proj)
        try: R.apply(self.d, {})
        finally: R.ensure_cutlist, R.build = ec, bd
        self.assertEqual(self.srt(), '西西里那臺|這裡')

    def test_stale_mark(self):                               # 舊版 App 又改了那個字（不認得記號）：字對不上＝記號不算，照舊轉
        self.cue('西西裡', '西西里'); S = jr(self.tp('小安')); k = next(i for i, w in enumerate(S[0]['w']) if w[2] == '里'); S[0]['w'][k][2] = '台'; jw(self.tp('小安'), S)
        self.assertIn('西西臺島', self.rebuild())

    def test_reassign_keeps(self):                           # 重新分字換回改過的句子：字沒變、只有記號也算改過
        src = open(os.path.join(CORE, 'talk_transcribe_mix.py'), encoding='utf-8').read()
        i = src.index('o = _old.get(_seg_key(g))'); self.assertIn("or o.get('kept')", src[i:i + 260])

    def test_zh_tw_tool(self):                               # zh_tw.py 整份轉繁體的工具：改過的字不動
        self.cue('西西裡', '西西里'); self.cue('漂亮', '好台')
        subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(CORE, 'zh_tw.py'), '--project', self.d], check=True, capture_output=True)
        s = self.rebuild(); self.assertIn('西西里島那裡很好台', s); self.assertIn('後面還有', s); self.assertIn('西西里島', jr(self.tp('小安'))[0]['t'])


class Terms(Keep):
    """專案用語：沒改過的字照樣換，使用者改過的字不換回去"""
    CAP = {'s2t': True, 'term_map': {'漂': '飄', '阿罵': '阿嬤'}, 'term_cross': True}
    def test_auto_text_unchanged(self): self.assertEqual(self.srt(), '我去過西西裡島那裡很飄亮|這裡是臺灣的臺北|後面還有一個軟件|我阿嬤支持你')
    def test_term_word(self): self.cue('飄', '漂'); self.assertIn('很漂亮', self.rebuild())
    def test_term_cross(self): self.cue('嬤', '罵'); self.assertIn('我阿罵支持你', self.rebuild())
    def _na(self): pass
    test_cue_edit = test_undo = test_set_edit = test_set_speaker = test_zh_tw_tool = test_cue_same_raw = test_set_partial_token = test_proof = test_reuse = test_stale_mark = test_reassign_keeps = test_set_over_kept = _na


if __name__ == '__main__': unittest.main()
