# -*- coding: utf-8 -*-
"""字卡系統第一版（card87）的 Python 端：clean_card v2、migrate_v1、v2 每格狀態／PNG 鍵、--card-plan、seg_cards 取 App 畫好的 PNG、v1 外觀不變。
執行：python -I tests/test_card87.py（v1 像素比對要 Pillow；沒有就跳過那兩項。main 的對照組用 git show main:core/reel_text.py 臨時載入）"""
import importlib.util, json, os, shutil, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import reel_text as rt  # noqa: E402

TPL = os.path.join(ROOT, 'core', 'card_templates')
CATS = ['editorial', 'badge', 'glass', 'bubble', 'plain', 'caption', 'neon', 'effect']
STR = json.load(open(os.path.join(TPL, 'strings.zh-TW.json'), encoding='utf-8'))
try:
    import PIL  # noqa: F401
    HAS_PIL = True
except Exception:
    HAS_PIL = False


def _nf(layers):
    """下載制字型（霞鶩新晰黑等）沒下載／公開倉庫不帶時，migrate_v1 會把它退成預設字型（font 空字串）：比對前把「本機沒有的字型」都當成空字串"""
    out = []
    for l in layers:
        l = dict(l); f = l.get('font')
        if f and not os.path.isdir(os.path.join(ROOT, 'runtime', 'fonts', str(f))): l['font'] = ''
        out.append(l)
    return out


def tpls():
    for c in CATS:
        for t in json.load(open(os.path.join(TPL, c + '.json'), encoding='utf-8'))['templates']: yield t


def v2card(t, **kw):
    c = {'id': 'k1', 'v': 2, 'tpl': t['key'], 'fields': {f['key']: STR.get(f['sample_key'], 'x') for f in t['fields']}, 'palette': t['palettes'][0],
         'layers': t['layers'], 'style': {'size': 100}, 'start_s': 1, 'dur': 3, 'x': 540, 'y': 700, 'fx': t['fx']}
    if t.get('stack'): c['stack'] = t['stack']
    c.update(kw); return c


def main_reel_text():
    """main 分支的 reel_text（對照組）；拿不到（沒有 git／沒有 main）＝None。"""
    try: src = subprocess.run(['git', '-C', ROOT, 'show', 'main:core/reel_text.py'], capture_output=True, check=True).stdout
    except Exception: return None
    d = tempfile.mkdtemp(); p = os.path.join(d, 'reel_text_main.py'); open(p, 'wb').write(src)
    for extra in ('export_presets.json',):   # exp12：reel_text 從自己的資料夾讀參數表；對照組也要帶同一份
        try: open(os.path.join(d, extra), 'wb').write(subprocess.run(['git', '-C', ROOT, 'show', 'main:core/' + extra], capture_output=True, check=True).stdout)
        except Exception: pass
    import caption_style, reel_text                                       # exp12：reel_under 從 caption_styles.json 搬到 core/export_presets.json；舊版 reel_text 載入時還讀 table()['reel_under'] → 臨時補回同一份數字
    T = caption_style.table(); had = 'reel_under' in T
    if not had: T['reel_under'] = {k: dict(v) for k, v in reel_text.UNDER.items() if k in ('ig', 'tiktok')}
    try: sp = importlib.util.spec_from_file_location('reel_text_main', p); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
    finally:
        if not had: T.pop('reel_under', None)


class Card87(unittest.TestCase):
    def test_migrate_v1_equals_templates(self):
        """migrate_v1 的圖層＝plain.json 舊 16 組（cardc 產生器同一套對應）"""
        n = 0
        for t in tpls():
            if not t.get('legacy'): continue
            m = rt.migrate_v1({'id': 'k9', 'text': '哈囉', 'style': t['v1'], 'start_s': 2, 'dur': 3, 'x': 500, 'y': 800, 'fx': {'in': 'pop', 'out': 'fade'}})
            self.assertEqual(_nf(m['layers']), _nf(t['layers']), t['key']); self.assertEqual(m['fields'], {'title': '哈囉'}); self.assertEqual((m['x'], m['y'], m['start_s']), (500, 800, 2)); n += 1
        self.assertEqual(n, 16)

    def test_clean_v2_keeps_templates(self):
        """全部 46 個樣板（含舊 16）存檔再讀＝圖層不變（數值只夾不改）、沒有警告"""
        for t in tpls():
            w = []; c = rt.clean_card(v2card(t), w, t['key'])
            self.assertIsNotNone(c, t['key']); self.assertEqual(w, [], t['key']); self.assertEqual(c['layers'], t['layers'], t['key'])
            self.assertEqual(c['v'], 2); self.assertTrue(c['text']); self.assertEqual(rt.clean_card(c), c, t['key'])   # 冪等

    def test_clean_v2_clamps(self):
        t = next(x for x in tpls() if x['key'] == 'badge_challenge')
        bad = v2card(t, style={'size': 999}, palette=['#FFF', 'red', '$p9', '#12345G', 'rgba(1,2,3,0.5)'], fields={'title': 'A' * 500, 'sub': 'b', '壞 key': 'x'})
        L = json.loads(json.dumps(bad['layers'])); L[0]['fx'] = [{'t': 'stroke', 'w': 999, 'paint': '#000'}, {'t': 'nope'}, {'t': 'shadow', 'kind': 'long', 'len': 500, 'paint': 'javascript:1'}] + [{'t': 'fill', 'paint': '#fff'}] * 20
        L.append({'id': 'x', 'type': 'sticker', 'src': 'b:不存在'}); L.append({'id': 'y', 'type': 'script'}); bad['layers'] = L
        w = []; c = rt.clean_card(bad, w)
        self.assertEqual(c['style']['size'], 300); self.assertEqual(c['palette'], ['#FFF', 'rgba(1,2,3,0.5)']); self.assertEqual(len(c['fields']['title']), 200); self.assertNotIn('壞 key', c['fields'])
        fx = c['layers'][0]['fx'];   # 先截 12 個再丟掉不認得的（nope）＝11
        self.assertEqual(len(fx), 11); self.assertEqual(fx[0]['w'], 40); self.assertEqual(fx[1]['len'], 80); self.assertNotIn('paint', fx[1])
        self.assertFalse(any(x['id'] in ('x', 'y') for x in c['layers'])); self.assertTrue(any('不認得' in s for s in w))
        self.assertIsNone(rt.clean_card(v2card(t, fields={'title': ' ', 'sub': ''})))   # 欄位全空＝略過（跟 v1 沒字一樣）
        self.assertEqual(rt.clean_card({'v': 2, 'fields': {'title': '只有字'}, 'layers': []})['layers'][0]['type'], 'text')   # 沒有文字圖層＝補一個

    def test_cardb1_text_layout(self):
        """cardb1：字重／靠邊／多行／行高／逐字傾角／相對定位 存檔保留並夾值；舊圖層不多長欄位"""
        L = [{'id': 'title', 'type': 'text', 'field': 'title', 'font': 'noto-sans-tc-var', 'size': 80, 'wght': 5000, 'align': 'right', 'multi': True, 'lh': 9, 'jit': [-90, 3]},
             {'id': 's', 'type': 'text', 'field': 'sub', 'align': 'center', 'at': {'to': 'title', 'x': 'r', 'y': 'zz'}},
             {'id': 'r', 'type': 'shape', 'shape': 'ticket', 'w': 10, 'h': 10, 'at': {'to': 'title', 'x': 'c', 'y': 'b'}}]
        c = rt.clean_card({'v': 2, 'fields': {'title': '兩\n行', 'sub': 'b'}, 'layers': L, 'stack': {'items': [], 'align': 'right'}})
        a, s, r = c['layers']
        self.assertEqual((a['wght'], a['align'], a['multi'], a['lh'], a['jit']), (900, 'right', True, 3, [-30, 3]))
        self.assertNotIn('align', s); self.assertEqual(s['at'], {'to': 'title', 'x': 'r', 'y': 't'}); self.assertEqual((r['shape'], r['at']['y']), ('ticket', 'b'))
        self.assertEqual(c['fields']['title'], '兩\n行'); self.assertEqual(c['stack']['align'], 'right'); self.assertEqual(rt.clean_card(c), c)
        old = rt.clean_card({'v': 2, 'fields': {'title': 'x'}, 'layers': [{'id': 'title', 'type': 'text', 'field': 'title'}]})['layers'][0]
        self.assertFalse({'wght', 'align', 'multi', 'lh', 'jit', 'at'} & set(old))

    def test_cardb1_download_font(self):
        """下載制字型（fonts.json dl）：runtime/fonts 沒有＝清單不列、字卡 PNG 鍵不同；下載資料夾有大小對的檔＝列出、路徑指到那裡"""
        import caption_style as cs, model_dl
        tmp = tempfile.mkdtemp(); man = os.path.join(tmp, 'm.json'); fd = os.path.join(tmp, 'fonts'); os.makedirs(fd)
        e = next(x for x in json.load(open(os.path.join(ROOT, 'core', 'fonts.json'), encoding='utf-8'))['fonts'] if x['id'] == 'lxgw-wenkai-tc-light')
        m = dict(model_dl.load_manifest()[e['dl']]); name = os.path.basename(e['file']); m['files'] = [dict(m['files'][0], size=3)]
        json.dump({'models': {e['dl']: m}}, open(man, 'w'))
        keep = {k: os.environ.get(k) for k in ('EDITDESK_FONTS', 'EDITDESK_MODELS_DIR', 'EDITDESK_MODELS_MANIFEST')}
        os.environ.update(EDITDESK_FONTS=fd, EDITDESK_MODELS_DIR=tmp, EDITDESK_MODELS_MANIFEST=man); cs._F = None
        try:
            card = rt.clean_card({'v': 2, 'fields': {'title': 'x'}, 'layers': [{'id': 'title', 'type': 'text', 'field': 'title', 'font': e['id']}]})
            self.assertIsNone(cs.font_entry(e['id'])); k0 = rt.card_v2_key(card, [1, 1, 0, 9, 540, 700, 100, 0], 1080, 1920)
            os.makedirs(os.path.join(tmp, m['dir'])); open(os.path.join(tmp, m['dir'], name), 'wb').write(b'abc')
            got = cs.font_entry(e['id']); self.assertEqual(cs.font_path(got), os.path.join(tmp, m['dir'], name))
            self.assertNotEqual(rt.card_v2_key(card, [1, 1, 0, 9, 540, 700, 100, 0], 1080, 1920), k0)
        finally:
            for k, v in keep.items(): os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
            cs._F = None; shutil.rmtree(tmp, ignore_errors=True)

    def test_v1_untouched(self):
        """v1 字卡 clean_card 結果跟 main 一模一樣（不會被當成 v2）"""
        M = main_reel_text()
        if M is None: self.skipTest('拿不到 main 的 reel_text')
        for t in tpls():
            if not t.get('legacy'): continue
            c = {'id': 'k1', 'text': '今日重點\n第二行', 'style': t['v1'], 'start_s': 1.5, 'dur': 2, 'x': 300, 'y': 900, 'rot': 12, 'fx': {'in': 'type', 'out': 'fade'}, 'opacity': 0.8,
                 'kf': {'x': [{'t': 0, 'v': 300}, {'t': 1, 'v': 500}]}}
            self.assertEqual(rt.clean_card(c), M.clean_card(c), t['key'])

    @unittest.skipUnless(HAS_PIL, '沒有 Pillow')
    def test_v1_pixels_same_as_main(self):
        """舊字卡遷移外觀不變：v1 字卡輸出 PNG 跟 main 逐位元相同（16 組 × 4 種狀態，含旋轉、打字機、縮放）"""
        M = main_reel_text()
        if M is None: self.skipTest('拿不到 main 的 reel_text')
        from PIL import Image, ImageChops
        d1, d2 = tempfile.mkdtemp(), tempfile.mkdtemp(); n = 0
        try:
            for t in tpls():
                if not t.get('legacy'): continue
                for rot, st in ((0, (1.0, 1.0, 0.0, 99)), (15, (0.6, 1.1, 30.0, 99)), (0, (1.0, 1.0, 0.0, 2)), (-8, (0.3, 0.7, 0.0, 99))):
                    c = rt.clean_card({'id': 'k1', 'text': '今日重點 OK', 'style': t['v1'], 'x': 540, 'y': 700, 'rot': rot})
                    a, b = rt.card_png(c, st, 1080, 1920, d1), M.card_png(M.clean_card({'id': 'k1', 'text': '今日重點 OK', 'style': t['v1'], 'x': 540, 'y': 700, 'rot': rot}), st, 1080, 1920, d2)
                    self.assertEqual((a['x'], a['y']), (b['x'], b['y']), t['key'])
                    ia, ib = Image.open(a['png']), Image.open(b['png']); self.assertEqual(ia.size, ib.size); self.assertIsNone(ImageChops.difference(ia, ib).getbbox(), t['key']); n += 1
        finally: shutil.rmtree(d1, True); shutil.rmtree(d2, True)
        self.assertEqual(n, 64)

    def test_states_and_plan(self):
        t = next(x for x in tpls() if x['key'] == 'bubble_speech')
        c = rt.clean_card(v2card(t, start_s=1.0, dur=2.0, fx={'in': 'pop', 'out': 'fade'}, kf={'x': [{'t': 0, 'v': 400}, {'t': 2, 'v': 600}]}))
        runs = rt.card_v2_runs(c, 30, 90, 30.0)
        self.assertEqual(runs[0][0], 30); self.assertEqual(runs[-1][1], 90)
        self.assertEqual(runs[0][2][4], 400.0); self.assertAlmostEqual(runs[-1][2][4], 600.0, delta=5)   # 關鍵幀 x
        self.assertLess(runs[0][2][0], 1)                                                                  # 彈入第一格半透明
        c2 = rt.clean_card(v2card(t, start_s=0, dur=1, fx={'in': 'none', 'out': 'none'}))
        r2 = rt.card_v2_runs(c2, 0, 30, 30.0); self.assertEqual(len(r2), 1)                                  # 靜止＝一個狀態
        self.assertEqual(r2[0][2], (1.0, 1.0, 0.0, rt.card_v2_chars(c2), 540.0, 700.0, 100.0, 0))
        pl = rt.card_v2_plan([c2, c2, rt.clean_card({'id': 'k3', 'text': 'v1', 'start_s': 0})], 30.0, [(1080, 1920), (1080, 1080)])
        self.assertEqual(len(pl), 2); self.assertEqual({(p['W'], p['H']) for p in pl}, {(1080, 1920), (1080, 1080)})   # 同鍵一次、v1 不列
        self.assertEqual(rt.card_v2_key(c2, r2[0][2], 1080, 1920), pl[0]['key'])

    def test_seg_cards_manifest(self):
        t = next(x for x in tpls() if x['key'] == 'neon_sign')
        c = rt.clean_card(v2card(t, start_s=0, dur=1, fx={'in': 'none', 'out': 'none'}))
        proj = tempfile.mkdtemp(); rt.WARN.clear()
        try:
            self.assertEqual(rt.seg_cards([c], 0, 30, 30.0, 1080, 1920, proj, proj), []); self.assertTrue(any('App 內輸出' in w for w in rt.WARN))   # 沒畫＝略過＋警告
            k = rt.card_v2_key(c, rt.card_v2_runs(c, 0, 1, 30.0)[0][2], 1080, 1920); d = os.path.join(proj, 'reel', rt.CARD_V2_DIR); os.makedirs(d)
            open(os.path.join(d, k + '.png'), 'wb').write(b'\x89PNG'); json.dump({'x': 100, 'y': 200, 'w': 10, 'h': 10}, open(os.path.join(d, k + '.json'), 'w'))
            out = rt.seg_cards([c], 10, 30, 30.0, 1080, 1920, proj, proj)
            self.assertEqual(out, [{'png': os.path.join(d, k + '.png'), 'x': 100, 'y': 200, 'f0': 0, 'f1': 20}])   # 段內格
        finally: shutil.rmtree(proj, True)

    def test_card_plan_cli(self):
        """reel_render.py --card-plan：只印清單、不輸出影片"""
        proj = tempfile.mkdtemp()
        try:
            os.makedirs(os.path.join(proj, 'reel'))
            json.dump({'output': {'width': 1080, 'height': 1920, 'fps_num': 30, 'fps_den': 1}}, open(os.path.join(proj, 'project.json'), 'w'))
            t = next(x for x in tpls() if x['key'] == 'caption_bar')
            json.dump({'cards': [v2card(t, start_s=0, dur=1, fx={'in': 'fade', 'out': 'none'})]}, open(os.path.join(proj, 'reel', 'cards.json'), 'w'), ensure_ascii=False)
            r = subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'core', 'reel_render.py'), '--project', proj, '--card-plan'], capture_output=True, text=True, timeout=120)
            j = json.loads(r.stdout.strip().splitlines()[-1]); self.assertTrue(j['ok'], r.stderr[-400:])
            self.assertEqual(len(j['items']), 12)   # 淡入 0.4 秒：第 0 格全透明不畫、11 格不同透明度＋停住 1 個狀態
            self.assertFalse(os.path.exists(os.path.join(proj, 'exports')))
        finally: shutil.rmtree(proj, True)


if __name__ == '__main__':
    unittest.main(verbosity=1)
