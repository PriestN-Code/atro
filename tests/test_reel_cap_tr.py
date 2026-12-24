"""短片字幕翻譯（B3）：設定開關保留、待辦／對照表、caption_items 與 ass_events 跟開關、同訪談的快取鍵。~/venvs/editdesk/bin/python tests/test_reel_cap_tr.py"""
import json, os, shutil, subprocess, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import caption_style as CS, reel_text as RT, reel_data as RD, common

EN = 'Hello world, nice to meet you'
STORY = [{'id': 's1', 'in_s': 0, 'out_s': 4, 'speed': 1, 'caption': 'Welcome to the show everyone',
          'captions_auto': [{'t0': 0, 't1': 2, 'text': EN}, {'t0': 2, 't1': 4, 'text': '這是中文句子'}]},
         {'id': 's2', 'in_s': 0, 'out_s': 2, 'speed': 1, 'caption': '', 'captions_auto': [{'t0': 0, 't1': 2, 'text': EN}]}]


def mk(tmp, tr=None, source='both'):
    os.makedirs(os.path.dirname(common.rpath(tmp, 'story.json')), exist_ok=True); os.makedirs(os.path.join(tmp, 'captions'), exist_ok=True)
    json.dump({'story': STORY, 'media': []}, open(common.rpath(tmp, 'story.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    c = {'enabled': True, 'source': source, 'style': {'preset': 'clean', 'pos': 'bottom', 'size': 1}}
    if tr is not None: c['tr'] = tr
    json.dump({'captions': c}, open(common.rpath(tmp, 'settings.json'), 'w', encoding='utf-8'))


def put_cache(tmp, d):
    json.dump({'v': 1, 'tr': {CS.tr_hash(k): v for k, v in d.items()}}, open(CS.tr_path(tmp), 'w', encoding='utf-8'), ensure_ascii=False)


def texts(st, it): return [t for t, _s, _a, _b in RT.caption_items(it, st, 4.0, 'ig')]


class ReelTr(unittest.TestCase):
    def setUp(self): d = os.path.join(ROOT, '_build', 'tmp'); os.makedirs(d, exist_ok=True); self.tmp = tempfile.mkdtemp(dir=d)
    def tearDown(self): shutil.rmtree(self.tmp, ignore_errors=True)

    def test_settings_keep_tr_only_true(self):
        self.assertTrue(RD.clean_settings({'captions': {'tr': True}})['captions'].get('tr'))
        for v in (False, 'yes', 1, None): self.assertNotIn('tr', RD.clean_settings({'captions': {'tr': v}})['captions'])

    def test_info_dedupe_and_cache(self):
        mk(self.tmp); st = RT.load_settings(self.tmp); r = RT.tr_info(self.tmp, STORY, st)
        self.assertEqual((r['total'], r['done'], len(r['todo'])), (3, 0, 2))     # 手打標題＋自動字幕兩句同文＝3 條要翻、同句只列一次
        self.assertEqual(CS.tr_hash(EN), [x['h'] for x in r['todo'] if x['t'] == EN][0])   # 跟訪談同一種鍵 → 同句共用快取
        put_cache(self.tmp, {EN: '哈囉世界，很高興認識你'}); r = RT.tr_info(self.tmp, STORY, st)
        self.assertEqual((r['total'], r['done'], len(r['todo'])), (3, 2, 1)); self.assertEqual(r['map'], {EN: '哈囉世界，很高興認識你'})

    def test_source_follows_settings(self):
        mk(self.tmp, source='auto'); r = RT.tr_info(self.tmp, STORY, RT.load_settings(self.tmp)); self.assertEqual(r['total'], 2)   # 只顯示自動字幕：手打標題不翻
        mk2 = common.rpath(self.tmp, 'settings.json')
        json.dump({'captions': {'source': 'manual'}}, open(mk2, 'w')); r = RT.tr_info(self.tmp, STORY, RT.load_settings(self.tmp)); self.assertEqual(r['total'], 1)

    def test_items_follow_switch(self):
        mk(self.tmp, tr=None); put_cache(self.tmp, {EN: '哈囉世界很高興認識你', 'Welcome to the show everyone': '歡迎大家收看'})
        st = RT.load_settings(self.tmp); self.assertNotIn('_tr', st['captions'])
        self.assertIn('Hello world nice to meet you', ' '.join(texts(st, STORY[0])))   # 關：原文（太長會照字寬切成連續幾句）
        mk(self.tmp, tr=True); st = RT.load_settings(self.tmp)
        t = texts(st, STORY[0]); j = ''.join(t); self.assertIn('哈囉世界很高興認識你', j); self.assertIn('這是中文句子', j); self.assertNotIn('Hello', j)
        self.assertIn('歡迎大家收看', j)
        ev = RT.ass_events(STORY[1], st); self.assertTrue(ev and '哈囉' in ev[0]['ass'])   # 監視器／預覽用的 ASS
        put_cache(self.tmp, {}); st = RT.load_settings(self.tmp); self.assertIn('Hello world nice to meet you', ' '.join(texts(st, STORY[0])))   # 沒譯文＝保留原文
        self.assertEqual(STORY[0]['captions_auto'][0]['text'], EN)                  # 不動原資料

    def test_cli_tr_info(self):
        mk(self.tmp); put_cache(self.tmp, {EN: '哈囉'})
        o = subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'core', 'reel_text.py'), '--project', self.tmp, '--tr-info'], capture_output=True, text=True, encoding='utf-8', env=dict(os.environ, PYTHONUTF8='1'))
        j = json.loads(o.stdout.strip().splitlines()[-1]); self.assertEqual((j['total'], j['done']), (3, 2)); self.assertEqual(j['map'][EN], '哈囉')

    def test_png_follows_switch(self):
        mk(self.tmp, tr=True); put_cache(self.tmp, {EN: '哈囉世界很高興認識你'}); od = os.path.join(self.tmp, 'png'); os.makedirs(od)
        a = RT.seg_captions(STORY[1], RT.load_settings(self.tmp), 2.0, 1080, 1920, od)
        mk(self.tmp, tr=None); b = RT.seg_captions(STORY[1], RT.load_settings(self.tmp), 2.0, 1080, 1920, od)
        self.assertEqual(''.join(x['text'] for x in a), '哈囉世界很高興認識你'); self.assertIn('Hello', b[0]['text']); self.assertNotEqual(a[0]['png'], b[0]['png'])   # 燒字幕／交棒字幕圖畫的字跟開關


if __name__ == '__main__': unittest.main()
