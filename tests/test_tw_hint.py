"""台語句子提示（twimpl，2026-12-07；core/tw_hint.py）單元測試：相似度判斷、切句、標記寫入、檢視（沿用外包校對格式）、採用建議／自己改＋整批復原、記住用語、
跨 token 詞表、開關關著完全不走新程式（caption_build 輸出與 HEAD 逐位元相同、不 import tw_hint）。
python -I -X utf8 tests/test_tw_hint.py      （不需要語音模型：第二意見用假模型）"""
import json, os, shutil, subprocess, sys, tempfile, unittest
from types import SimpleNamespace as NS
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE = os.path.join(ROOT, 'core')
sys.path.insert(0, CORE); sys.path.insert(0, os.path.join(ROOT, 'tests'))
os.environ['EDITDESK_TW_HINT'] = '0'
import tw_hint as TW
import caption_proof as P
import test_proof as TP

SENTS = [('小安', '我們那時候在做品牌的設計。'), ('阿哲', '外口真寒你愛加疊一領外衫。'), ('小安', '其實時間很趕應該要早一點開始。'),
         ('阿哲', '好。'), ('小安', '我阿罵講伊真歹勢。'), ('阿哲', '所以說到底還是要看資料怎麼講。')]
BREEZE = {'外口真寒你愛加疊一領外衫。': '外面很冷你要多穿一件外套', '我們那時候在做品牌的設計。': '我們那時候在做品牌的設計',
          '其實時間很趕應該要早一點開始。': '其實時間很趕應該要早點開始', '我阿罵講伊真歹勢。': '我阿嬤說她很不好意思', '所以說到底還是要看資料怎麼講。': '所以說到底還是要看資料怎麼說'}


class FakeModel:
    """假第二意見：依這段音訊對到哪一句（用時間反查）回 BREEZE 的字。"""
    def __init__(self, us): self.us = us; self.i = 0; self.calls = 0
    def transcribe(self, audio, **kw):
        self.calls += 1; u = self.us[self.i]; self.i += 1
        return [NS(text=BREEZE.get(u['q'], u['q']))], NS(language='zh')
    def close(self): pass


def run_tw(d, env='1'):
    T = {who: json.load(open(os.path.join(d, 'talk', 'transcript_%s.json' % who), encoding='utf-8')) for who in ('小安', '阿哲')}
    us = TW.units(T); todo = [u for u in us if len(TW.norm(u['q'])) >= TW.MIN_CHARS]
    items = TW.second_opinion(d, [0.0] * (16000 * 40), 0.0, us, printer=lambda m: None, model=FakeModel(todo), pack=False)
    return TW.write(d, items), items


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='tw_'); TP.make_proj(self.d, SENTS); TP.build(self.d)

    def tearDown(self): shutil.rmtree(self.d, ignore_errors=True)

    # ---- 相似度判斷 ----
    def test_similarity_judge(self):
        self.assertEqual(TW.similarity('今天天氣很好。', '今天天氣很好'), 1.0)          # 標點、空白不算
        self.assertEqual(TW.similarity('软件', '軟體'), 1.0)                            # 先轉繁體（台灣用語）再比
        self.assertLess(TW.similarity('外口真寒', '外面很冷'), 0.6)
        f, s = TW.judge('外口真寒你愛加疊一領外衫', '外面很冷你要多穿一件外套'); self.assertTrue(f); self.assertLess(s, 0.6)
        f, s = TW.judge('其實時間很趕應該要早一點開始', '其實時間很趕應該要早點開始'); self.assertFalse(f); self.assertGreater(s, 0.9)
        self.assertEqual(TW.judge('好。', '後'), (False, None))                          # 太短不比
        self.assertEqual(TW.judge('外口真寒你愛', ''), (False, 0.0))                      # 第二意見空白＝不標（漏聽不是台語的證據）
        self.assertTrue(TW.judge('abcdefghij', 'abcdeXXXXX', th=0.6)[0])                   # 門檻邊界：0.5 < 0.6
        self.assertFalse(TW.judge('abcdefghij', 'abcdeXXXXX', th=0.5)[0])                 # 0.5 不 < 0.5

    # ---- 切句 ----
    def test_units(self):
        w = lambda t0, s: [[round(t0 + k * 0.2, 2), round(t0 + k * 0.2 + 0.18, 2), ch] for k, ch in enumerate(s)]
        seg = lambda t0, s: {'s': t0, 'e': t0 + len(s) * 0.2, 't': s, 'w': w(t0, s)}
        by = {'A': [seg(0.0, '我覺得，'), seg(1.0, '這樣很好。'), seg(2.2, '可是呢'), seg(10.0, '下一句。')], 'B': [seg(3.5, '對對對。')]}
        us = TW.units(by)
        self.assertEqual([u['q'] for u in us], ['我覺得，這樣很好。', '可是呢', '對對對。', '下一句。'])   # 逗號後併句；句號後斷；不同講者分開；間隔太大分開
        self.assertEqual(us[0]['ws'][0], 0); self.assertEqual(len(us[0]['ws']), 9)
        long = {'A': [seg(k * 1.0, '一二三四，') for k in range(30)]}
        self.assertTrue(all(u['e'] - u['s'] <= TW.UNIT_MAX_S for u in TW.units(long)))

    # ---- 標記寫入 ----
    def test_marks_written(self):
        p, items = run_tw(self.d)
        j = json.load(open(p, encoding='utf-8'))
        fl = [x['q'] for x in j['items'] if x['flag']]
        self.assertIn('外口真寒你愛加疊一領外衫。', fl); self.assertIn('我阿罵講伊真歹勢。', fl)
        self.assertNotIn('其實時間很趕應該要早一點開始。', fl)
        self.assertEqual(j['n_flag'], len(fl)); self.assertEqual(j['th'], TW.TH)
        x = next(x for x in j['items'] if x['q'].startswith('外口'))
        self.assertEqual(x['who'], '阿哲'); self.assertEqual(x['b'], '外面很冷你要多穿一件外套'); self.assertTrue(x['ws'])
        self.assertFalse(any(x['q'] == '好。' for x in j['items']))                     # 太短的沒送第二意見
        self.assertFalse(os.path.exists(os.path.join(self.d, 'talk', 'tw_hint.partial.json')))

    def test_resume_partial(self):
        T_ = {who: json.load(open(os.path.join(self.d, 'talk', 'transcript_%s.json' % who), encoding='utf-8')) for who in ('小安', '阿哲')}
        us = TW.units(T_); todo = [u for u in us if len(TW.norm(u['q'])) >= TW.MIN_CHARS]
        json.dump({TW.ukey(todo[0]): 'X'}, open(os.path.join(self.d, 'talk', 'tw_hint.partial.json'), 'w', encoding='utf-8'), ensure_ascii=False)
        fm = FakeModel(todo[1:])
        TW.second_opinion(self.d, [0.0] * (16000 * 40), 0.0, us, printer=lambda m: None, model=fm, pack=False)
        self.assertEqual(fm.calls, len(todo) - 1)                                           # 續跑：已聽過的句子不再送模型

    # ---- 檢視（外包校對同格式）＋採用建議 ----
    def test_review_and_apply_suggestion(self):
        run_tw(self.d); r = TW.review(self.d)
        self.assertTrue(r['ok']); self.assertTrue(r['tw']); self.assertEqual(r['batch'], 'tw')
        self.assertEqual(len(r['items']), 2)
        it = next(x for x in r['items'] if x['C'].startswith('外口'))
        self.assertEqual(it['kind'], 'tw'); self.assertEqual(it['st'], 'ok'); self.assertFalse(it['chk'])   # 只提示：預設不打勾
        self.assertEqual(it['E'], '外面很冷你要多穿一件外套'); self.assertEqual(it['who'], '阿哲')
        self.assertTrue(os.path.exists(P.pdir(self.d, 'tw', 'review.json')))
        self.assertEqual(P.batches(self.d), [])                                             # 不混進外包校對的批次清單
        a = P.apply(self.d, {'batch': 'tw', 'picks': [{'k': it['k'], 'take': 'ext'}]})
        self.assertTrue(a['ok'], a); self.assertEqual(a['applied'], 1); self.assertFalse(a['drift'])
        cues = json.load(open(os.path.join(self.d, 'captions', 'captions_cues.json'), encoding='utf-8'))
        txt = ''.join(w[2] for c in cues for w in c['wk'])
        self.assertIn('外面很冷你要多穿一件外套', txt); self.assertNotIn('外口真寒', txt)
        r2 = TW.review(self.d); self.assertEqual(len(r2['items']), 1)                      # 套過的不再列
        u = P.undo(self.d); self.assertTrue(u.get('ok'), u)                                 # Ctrl+Z 整批復原
        txt = ''.join(w[2] for c in json.load(open(os.path.join(self.d, 'captions', 'captions_cues.json'), encoding='utf-8')) for w in c['wk'])
        self.assertIn('外口真寒', txt)

    def test_apply_own_text_and_state(self):
        run_tw(self.d); r = TW.review(self.d); it = next(x for x in r['items'] if x['C'].startswith('我阿罵'))
        self.assertTrue(P.save_state(self.d, {'batch': 'tw', 'sha': TW.SHA, 'state': {it['k']: {'chk': False, 'take': 'ext'}}})['ok'])
        self.assertIn(it['k'], TW.review(self.d)['state'])                                 # 審到一半的勾選留著
        a = P.apply(self.d, {'batch': 'tw', 'picks': [{'k': it['k'], 'take': 'own', 'text': '我阿嬤說她很歹勢'}]}); self.assertEqual(a['applied'], 1, a)
        txt = ''.join(w[2] for c in json.load(open(os.path.join(self.d, 'captions', 'captions_cues.json'), encoding='utf-8')) for w in c['wk'])
        self.assertIn('我阿嬤說她很歹勢', txt)

    def test_pack_windows_assign(self):
        us = [{'s': float(t), 'e': float(t) + d} for t, d in ((0, 5), (6, 8), (15, 10), (26, 3), (40, 31))]
        W = TW.windows(us)
        self.assertEqual([len(w) for w in W], [3, 1, 1])                                    # 5.3＋1＋8.3＋1＋10.3＝25.9；再＋1＋3.3 超過 28 → 換窗；31 秒單獨一窗
        self.assertTrue(all(sum(u['e'] - u['s'] + 2 * TW.PAD_S for u in w) + TW.SPACER_S * (len(w) - 1) <= TW.WIN_S for w in W if len(w) > 1))
        spans = [[0.0, 5.3], [6.3, 14.6], [15.6, 20.0]]
        t, r = TW.assign([(0.1, 5.0, '甲'), (6.5, 14.0, '乙'), (15.8, 19.0, '丙')], spans); self.assertEqual((t, r), (['甲', '乙', '丙'], set()))
        t, r = TW.assign([(0.1, 10.0, '甲乙'), (15.8, 19.0, '丙')], spans); self.assertEqual(r, {0, 1})   # 一段跨兩句＝兩句都重聽
        t, r = TW.assign([(0.1, 5.0, '甲'), (15.8, 19.0, '丙')], spans); self.assertEqual(r, {1})          # 中間那句一個字都沒分到＝重聽
        t, r = TW.assign([], spans); self.assertEqual((t, r), (['', '', ''], set()))                         # 整窗沒字（真的靜音）不重聽
        w = [(0.2, 0.6, '甲'), (4.9, 5.5, '一'), (6.4, 6.8, '乙'), (14.4, 15.0, '二'), (15.7, 16.0, '丙')]   # 詞時間（打包視窗）：跨靜音的段落拆成字，各字依重疊分回、不用重聽
        t, r = TW.assign(w, spans); self.assertEqual((t, r), (['甲一', '乙二', '丙'], set()))

    def test_review_without_marks(self):
        self.assertEqual(TW.review(self.d)['error'], 'notw')
        self.assertEqual(TW.count(self.d), 0)

    # ---- 記住用語＋跨 token 詞表 ----
    def test_remember(self):
        r = TW.remember(self.d, [['阿罵', '阿嬤'], ['', 'x'], ['同', '同']]); self.assertTrue(r['ok']); self.assertEqual(r['n'], 1)
        L = json.load(open(os.path.join(self.d, 'logic.json'), encoding='utf-8'))
        self.assertEqual(L['params']['captions.term_map'], {'阿罵': '阿嬤'}); self.assertTrue(L['params']['captions.term_cross'])
        TW.remember(self.d, [['資料', '數據']]); L = json.load(open(os.path.join(self.d, 'logic.json'), encoding='utf-8'))
        self.assertEqual(L['params']['captions.term_map'], {'阿罵': '阿嬤', '資料': '數據'})   # 併入、不蓋掉舊的
        cues = TP.build(self.d)                                                             # 開關關著，但專案記過用語＝跨 token 照樣換
        txt = ''.join(w[2] for c in cues for w in c['wk'])
        self.assertIn('我阿嬤講伊真歹勢', txt); self.assertIn('看數據怎麼講', txt); self.assertNotIn('阿罵', txt)
        self.assertFalse(TW.remember(self.d, [])['ok'])

    def test_cross_apply(self):
        self.assertEqual(TW.cross_apply(['拍', '謝', '啦'], {'拍謝': '歹勢'}), ['歹', '勢', '啦'])
        self.assertEqual(TW.cross_apply(['我', '了', '落', '去', '了'], {'了落去': '撩落去'}), ['我', '撩', '落', '去', '了'])
        self.assertEqual(TW.cross_apply(['阿', '罵', '好'], {'阿罵': '阿嬤', '好': '好啊'}), ['阿', '嬤', '好啊'])
        self.assertEqual(TW.cross_apply(['帶', '誌', '帶', '誌'], {'帶誌': '代誌'}), ['代', '誌', '代', '誌'])
        self.assertEqual(TW.cross_apply(['今天', '天氣'], {'拍謝': '歹勢'}), ['今天', '天氣'])
        self.assertEqual(len(TW.cross_apply(['母', '湯'], {'母湯': '毋通'})), 2)
        m = TW.term_map({'captions': {'term_map': {'A': 'AB', '阿罵': '阿嬤'}}}, True)
        self.assertNotIn('A', m); self.assertIn('拍謝', m); self.assertEqual(m['阿罵'], '阿嬤')   # 新字含舊字的不收；開關開＝內建＋專案
        self.assertEqual(TW.term_map({'captions': {'term_map': {'阿罵': '阿嬤'}}}, False), {})   # 開關關、沒記過＝不走跨 token
        self.assertEqual(TW.term_map({'captions': {'term_map': {'阿罵': '阿嬤'}, 'term_cross': True}}, False), {'阿罵': '阿嬤'})

    def test_builtin_when_on(self):
        TP.make_proj(self.d, [('小安', '真的很拍謝啦這件帶誌。')])
        env = dict(os.environ, EDITDESK_TW_HINT='1')
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(CORE, 'caption_build.py'), '--project', self.d, '--srt', '--timeline'], capture_output=True, text=True, encoding='utf-8', env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        txt = ''.join(w[2] for c in json.load(open(os.path.join(self.d, 'captions', 'captions_cues.json'), encoding='utf-8')) for w in c['wk'])
        self.assertIn('歹勢', txt); self.assertIn('代誌', txt)

    # ---- 開關關著完全不走新程式 ----
    def test_flag_default_off(self):
        import common
        env = os.environ.pop('EDITDESK_TW_HINT', None)
        try:
            saved = common.app_settings
            common.app_settings = lambda: {}; self.assertFalse(common.exp_tw_hint())
            common.app_settings = lambda: {'exp_tw_hint': 'true'}; self.assertFalse(common.exp_tw_hint())   # 只有 True 才算開
            common.app_settings = lambda: {'exp_tw_hint': True}; self.assertTrue(common.exp_tw_hint())
            os.environ['EDITDESK_TW_HINT'] = '0'; self.assertFalse(common.exp_tw_hint())                   # 環境變數蓋過設定檔
        finally:
            common.app_settings = saved
            os.environ['EDITDESK_TW_HINT'] = env or '0'

    def test_off_identical_to_head(self):
        """開關關著：caption_build（同一個夾具，專案 term_map 有多字的鍵）輸出跟 HEAD 版逐位元相同，而且沒有 import tw_hint。"""
        TP.make_proj(self.d, SENTS, captions={'term_map': {'阿罵': '阿嬤', '資料': '數據'}})
        head = tempfile.mkdtemp(prefix='twhead_')
        try:
            arc = subprocess.run(['git', '-C', ROOT, 'archive', 'HEAD', 'core', 'runtime/pylib'], capture_output=True)
            if arc.returncode: self.skipTest('沒有 git HEAD')
            subprocess.run(['tar', '-x', '-C', head], input=arc.stdout, check=True)
            env = dict(os.environ, EDITDESK_TW_HINT='0')
            outs = []
            for core in (os.path.join(head, 'core'), CORE):
                r = subprocess.run([sys.executable, '-I', '-X', 'utf8', '-X', 'importtime', os.path.join(core, 'caption_build.py'), '--project', self.d, '--srt', '--timeline'], capture_output=True, text=True, encoding='utf-8', env=env)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                if core == CORE: self.assertNotIn('tw_hint', r.stderr)
                outs.append({f: open(os.path.join(self.d, 'captions', f), 'rb').read() for f in ('captions.srt', 'captions_cues.json', 'captions_master.json')})
            self.assertEqual(outs[0], outs[1])
        finally: shutil.rmtree(head, ignore_errors=True)

    def test_transcribe_gate_source(self):
        """talk_transcribe_mix：tw_hint 只在 common.exp_tw_hint() 為真那個 if 裡 import（關著＝不 import、不跑）。"""
        src = open(os.path.join(CORE, 'talk_transcribe_mix.py'), encoding='utf-8').read()
        i = src.index('import tw_hint'); gate = src.rfind('\n', 0, i); line = src[src.rfind('\n', 0, gate - 1):gate]
        self.assertIn('common.exp_tw_hint()', line); self.assertEqual(src.count('tw_hint'), src[src.index('# twimpl'):].count('tw_hint'))


if __name__ == '__main__':
    unittest.main(verbosity=1)
