# -*- coding: utf-8 -*-
"""字卡 B2（cardb2）：分層動態＋循環、環形文字／玻璃／自動填字欄位的存檔夾值、Python 與 JS 公式對拍、舊字卡狀態與 PNG 鍵不變。
執行：python3 -I tests/test_cardb2.py（對拍要 node；對照組＝git 基準提交 BASE 的 core/reel_text.py）"""
import importlib.util, json, math, os, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import reel_text as rt  # noqa: E402

BASE = 'dd59beb6'   # cardb2 開工時的提交（字卡 B1＋H1 之後）
TPL = os.path.join(ROOT, 'core', 'card_templates')
CATS = ['editorial', 'badge', 'bubble', 'plain', 'caption', 'neon']
STR = json.load(open(os.path.join(TPL, 'strings.zh-TW.json'), encoding='utf-8'))


def tpls():
    for c in CATS:
        with open(os.path.join(TPL, c + '.json'), encoding='utf-8') as fh: j = json.load(fh)
        for t in j['templates']: yield t


def v2card(t, **kw):
    c = {'id': 'k1', 'v': 2, 'tpl': t['key'], 'fields': {f['key']: STR.get(f['sample_key'], 'x') for f in t['fields']}, 'palette': t['palettes'][0],
         'layers': t['layers'], 'style': {'size': 100}, 'start_s': 1, 'dur': 3, 'x': 540, 'y': 700, 'fx': dict(t['fx'])}
    if t.get('stack'): c['stack'] = t['stack']
    c.update(kw); return c


def base_reel_text():
    try: src = subprocess.run(['git', '-C', ROOT, 'show', BASE + ':core/reel_text.py'], capture_output=True, check=True).stdout
    except Exception: return None
    d = tempfile.mkdtemp(); p = os.path.join(d, 'reel_text_base.py'); open(p, 'wb').write(src)
    for extra in ('export_presets.json', 'card_assets'):                  # 對照組從自己的資料夾讀參數表／形狀表：用連結指到現在的（形狀表只多了新形狀）
        try: os.symlink(os.path.join(ROOT, 'core', extra), os.path.join(d, extra))
        except Exception: pass
    sp = importlib.util.spec_from_file_location('reel_text_base', p); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m


def js_eval(cards, times):
    """card_render.js 的 layerAnim／loopCard（不碰 DOM）→ [[每個時間的 layerAnim], [loopCard]]"""
    js = r"""
global.window = { TLSHARED: { fontEntry: () => null, fontReady: () => true, fontEnsure: () => Promise.resolve(true), fontFamily: (id, fb) => fb } };
require(%s); const CR = window.CardRender, I = JSON.parse(require('fs').readFileSync(0, 'utf8'));
console.log(JSON.stringify(I.cards.map(c => I.times.map(u => [CR.layerAnim(c, u, c.dur), CR.loopCard(c, u)]))));
""" % json.dumps(os.path.join(ROOT, 'desktop', 'reel', 'card_render.js'))
    r = subprocess.run(['node', '-e', js], input=json.dumps({'cards': cards, 'times': times}).encode(), capture_output=True, check=True)
    return json.loads(r.stdout)


class Cardb2(unittest.TestCase):
    def test_clean_new_fields(self):
        """fx.in／out／loop、圖層 an／lp、ring、fitw、glass 存檔夾值；不認得的值退回預設"""
        c = rt.clean_card_v2({'id': 'a', 'fx': {'in': 'stamp', 'out': 'sink', 'loop': 'spin'}, 'fields': {'title': '哈', 'ring': 'AB'},
                              'layers': [{'id': 'r', 'type': 'ring', 'field': 'ring', 'r': 99999, 'span': 900, 'lp': True, 'an': {'d': 9, 'still': 1}},
                                         {'id': 'title', 'type': 'text', 'field': 'title', 'size': 80, 'fitw': 5, 'maxl': 99, 'minr': 0.01},
                                         {'id': 'g', 'type': 'shape', 'shape': 'rect', 'fx': [{'t': 'glass', 'blur': 9999, 'edge': 'rgba(1,2,3,0.5)'}]}]})
        self.assertEqual(c['fx'], {'in': 'stamp', 'out': 'sink', 'loop': 'spin'})
        r, t, g = c['layers']
        self.assertEqual((r['type'], r['r'], r['span'], r['lp'], r['an']), ('ring', 1200, 360, True, {'d': 3, 'still': True}))
        self.assertEqual((t['fitw'], t['maxl'], t['minr']), (40, 6, 0.3)); self.assertEqual((g['fx'][0]['t'], g['fx'][0]['blur'], g['fx'][0]['edge']), ('glass', 80, 'rgba(1,2,3,0.5)'))
        bad = rt.clean_card_v2({'id': 'a', 'fx': {'in': 'wobble', 'out': 'sink2', 'loop': 'spinn'}, 'fields': {'title': 'x'}, 'layers': []})
        self.assertEqual(bad['fx'], {'in': 'none', 'out': 'none'})                     # 沒設循環＝fx 欄位跟以前一樣（沒有 loop 鍵）
        v1 = rt.clean_card({'id': 'v1', 'text': 'hi', 'fx': {'in': 'rise', 'out': 'sink'}}); self.assertEqual(v1['fx'], {'in': 'none', 'out': 'none'})   # v1 不吃新值

    def test_old_cards_state_unchanged(self):
        """舊樣板（沒有新欄位）：每格狀態＝BASE 版（8 個值、同一個鍵）→ 輸出 PNG 鍵不變、直式既有字卡輸出不變"""
        B = base_reel_text()
        if B is None: self.skipTest('沒有 git 基準提交')
        n = 0
        for t in tpls():
            if t['key'] in ('ed_ticket', 'ed_stamp', 'ed_receipt', 'ed_glass_name', 'ed_glass_quote'): continue
            c = rt.clean_card_v2(v2card(t)); cb = B.clean_card_v2(v2card(t))
            if t['key'].startswith('ed_'): c['fx'] = {'in': c['fx']['in'], 'out': c['fx']['out']}   # B1 樣板的進場是舊值，沒有分層
            self.assertEqual(c, cb, t['key'])
            for f in range(30, 130, 7):
                s, sb = rt.card_v2_frame(c, f, 30, 30, rt.card_v2_chars(c)), B.card_v2_frame(cb, f, 30, 30, B.card_v2_chars(cb))
                self.assertEqual(s, sb, (t['key'], f)); self.assertEqual(len(s), 8)
                self.assertEqual(rt.card_v2_key(c, s, 1080, 1920), B.card_v2_key(cb, sb, 1080, 1920), (t['key'], f)); n += 1
        self.assertGreater(n, 600)

    def test_js_python_parity(self):
        """分層動態＋循環：Python card_layer_anim／card_loop_card ＝ JS layerAnim／loopCard（每個樣板 × 每種進退場循環 × 多個時間點）"""
        cards = []; pys = []
        times = [0, 0.05, 0.2, 0.45, 0.9, 1.4, 2.1, 2.55, 2.8, 2.95]
        for t in tpls():
            for fi, fo, lp in (('rise', 'sink', 'none'), ('write', 'none', 'sway'), ('drop', 'fade', 'float'), ('stamp', 'sink', 'spin'), ('none', 'none', 'breathe'), ('none', 'none', 'spin')):
                c = rt.clean_card_v2(v2card(t, fx={'in': fi, 'out': fo, 'loop': lp}, dur=3.0))
                for d in (3.0, 0.8):
                    c2 = dict(c, dur=d); cards.append(c2)
        J = js_eval(cards, times); n = 0
        for c, row in zip(cards, J):
            for u, (ly, lc) in zip(times, row):
                P = rt.card_layer_anim(c, u); self.assertEqual([x[0] for x in P], [x[0] for x in ly], (c['tpl'], c['fx'], c['dur'], u))
                for a, b in zip(P, ly):
                    for va, vb in zip(a[1:], b[1:]): self.assertAlmostEqual(va, vb, delta=0.0021, msg=(c['tpl'], c['fx'], c['dur'], u, a, b))
                for va, vb in zip(rt.card_loop_card(c, u), lc): self.assertAlmostEqual(va, vb, delta=0.0021, msg=(c['tpl'], c['fx'], u))
                n += 1
        self.assertGreater(n, 2000)

    def test_anim_shape(self):
        """進場結束後回到不動；退場結束全透明；loop 只動標 lp 的圖層（沒標＝整張）"""
        t = [x for x in tpls() if x['key'] == 'ed_stamp'][0]
        c = rt.clean_card_v2(v2card(t, fx={'in': 'stamp', 'out': 'sink', 'loop': 'sway'}, dur=3.0))
        ly0 = {x[0]: x for x in rt.card_layer_anim(c, 0.0)}; self.assertEqual(ly0['disc'][1], 0.0)                         # 進場前：全透明
        mid = {x[0]: x for x in rt.card_layer_anim(c, 1.5)}; self.assertEqual(set(mid), {'ring'})                          # 停留：只有標 lp 的 ring 在動
        end = {x[0]: x for x in rt.card_layer_anim(c, 2.999)}; self.assertTrue(all(v[1] < 0.02 for k, v in end.items() if k != 'ring') and len(end) >= 5)
        c2 = rt.clean_card_v2(v2card([x for x in tpls() if x['key'] == 'ed_title'][0], fx={'in': 'none', 'out': 'none', 'loop': 'sway'}))
        self.assertEqual(rt.card_layer_anim(c2, 0.7), [])                                                                   # 沒標 lp：分層不動
        s = rt.card_v2_frame(c2, 30 + 20, 30, 30, 5); self.assertNotEqual(s[7], 0.0); self.assertEqual(len(s), 8)          # 整張循環＝旋轉進第 8 格
        s = rt.card_v2_frame(c, 30 + 45, 30, 30, 5); self.assertEqual(len(s), 9)                                            # 分層＝第 9 格（ring 在轉）

    def test_card_plan_runs(self):
        """停留期沒有循環的分層字卡＝連續格合成一筆（不是每格一張）；有循環＝每格一張"""
        t = [x for x in tpls() if x['key'] == 'ed_ticket'][0]
        c = rt.clean_card_v2(v2card(t, fx={'in': 'drop', 'out': 'none'}, start_s=0, dur=3.0)); runs = rt.card_v2_runs(c, 0, 90, 30)
        self.assertLess(len(runs), 60); self.assertTrue(any(r[1] - r[0] > 20 for r in runs))
        c = rt.clean_card_v2(v2card(t, fx={'in': 'none', 'out': 'none', 'loop': 'float'}, start_s=0, dur=3.0, layers=[dict(L, lp=True) if L['id'] == 'body' else L for L in t['layers']]))
        self.assertGreater(len(rt.card_v2_runs(c, 0, 90, 30)), 60)

    def test_seg_keeps_card_with_empty_state(self):
        """分層進場第一格全透明＝App 只寫 {"empty":true}、沒有 PNG；匯出不能因此整張丟掉"""
        c = rt.clean_card_v2(v2card([x for x in tpls() if x['key'] == 'ed_ticket'][0], fx={'in': 'drop', 'out': 'none'}, start_s=0, dur=2.0))
        runs = [r for r in rt.card_v2_runs(c, 0, 60, 30) if r[2][0] > 0.004 and r[2][1] >= 0.02]
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(d + '/reel'); pd = rt.common.rpath(d, rt.CARD_V2_DIR); os.makedirs(pd, exist_ok=True)
            for i, (f0, f1, s) in enumerate(runs):
                k = os.path.join(pd, rt.card_v2_key(c, s, 1080, 1920))
                with open(k + '.json', 'w') as fh: json.dump({'empty': True} if i == 0 else {'x': 1, 'y': 2, 'w': 4, 'h': 4}, fh)
                if i: open(k + '.png', 'wb').close()
            del rt.WARN[:]; out = rt.seg_cards([c], 0, 60, 30, 1080, 1920, d, d)
            self.assertEqual((len(out), rt.WARN), (len(runs) - 1, []))

    def test_card_facts_and_sense(self):
        """自動填字：有拍攝日期／座標／講者才給（同一天一次、沒標籤不猜）；看畫面：亮底上方空、右下有主體＝挑上方＋淺底配色"""
        import shutil
        import reel_edit
        from PIL import Image, ImageDraw
        if not shutil.which('ffmpeg'): self.skipTest('沒有 ffmpeg')
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(d + '/reel'); os.makedirs(d + '/media')
            im = Image.new('RGB', (1080, 1920), (232, 234, 230)); dr = ImageDraw.Draw(im)
            for i in range(0, 1080, 40): dr.rectangle([i, 1250, i + 18, 1750], fill=(20, 20, 24))
            im.save(d + '/media/a.png')
            def clip(name, meta):
                subprocess.run(['ffmpeg', '-v', 'error', '-y', '-loop', '1', '-i', d + '/media/a.png', '-t', '2', '-r', '30', '-pix_fmt', 'yuv420p', '-movflags', 'use_metadata_tags'] + meta + [d + '/media/' + name], check=True)
                return os.path.abspath(d + '/media/' + name)
            a = clip('a.mp4', ['-metadata', 'creation_time=2026-10-03T04:00:00Z', '-metadata', 'com.apple.quicktime.location.ISO6709=+24.1830+121.2800+3000.0/'])
            b = clip('b.mp4', ['-metadata', 'creation_time=2026-10-03T05:00:00Z'])
            c = clip('c.mp4', [])
            media = [{'id': 'm%d' % i, 'rel': os.path.basename(p), 'abs': p, 'kind': 'video'} for i, p in enumerate((a, b, c), 1)]
            story = [{'id': 's%d' % i, 'media': 'm%d' % i, 'in_s': 0.0, 'out_s': 2.0, 'speed': 1.0, 'mute': True, 'source': media[i - 1]['rel'], 'crop': {'cx': 0.5, 'cy': 0.5, 'zoom': 1.0}} for i in (1, 2, 3)]
            story[2]['speaker'] = '林小山'
            json.dump({'version': 1, 'fps': 30, 'story': story, 'media': media}, open(d + '/reel/story.json', 'w', encoding='utf-8'), ensure_ascii=False)
            json.dump({'name': 't', 'mode': '自由剪輯', 'output': {'width': 1080, 'height': 1920, 'fps_num': 30, 'fps_den': 1}, 'media': {'dir': os.path.abspath(d + '/media')}}, open(d + '/project.json', 'w', encoding='utf-8'), ensure_ascii=False)
            r = reel_edit.run(d, {'op': 'card_facts'}); self.assertTrue(r['ok'], r)
            self.assertEqual([(f['kind'], f['text'], f['t']) for f in r['facts']], [('date', '2026.10.03', 0.0), ('place', '24.183°N 121.280°E', 0.0), ('name', '林小山', 4.0)])
            r = reel_edit.run(d, {'op': 'card_sense', 'items': [{'id': 'k', 't': 1.0, 'w': 600, 'h': 220, 'canvas': [1080, 1920], 'places': [{'x': 540, 'y': 1500}, {'x': 540, 'y': 420}], 'tones': ['on-dark', 'on-light', 'any']}]})
            self.assertTrue(r['ok'], r); x = r['results'][0]; self.assertNotIn('error', x, x); self.assertEqual((x['place'], x['pal']), (1, 1), x)


if __name__ == '__main__':
    unittest.main(verbosity=1)
