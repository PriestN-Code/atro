# -*- coding: utf-8 -*-
"""字卡內容驗證（cardc，2026-11-18）：core/card_templates、core/card_assets 的 JSON／SVG／PNG。
檢查：JSON 合法；樣板引用的貼圖／字型（core/fonts.json）／形狀／材質／文字樣式都存在；fields 有 max；
名稱、欄位、範例都走 key（JSON 值裡沒有寫死的中文，_ 開頭的註解欄位除外）；SVG 沒有 script／外部 href；
舊 16 組 CARD_PRESETS 都轉過來且 key 不變；總大小 < 3 MB。執行：python -I tests/test_card_content.py"""
import json, os, re, struct, sys, unittest
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tests'))
import pubtree  # noqa: E402
TPL = os.path.join(ROOT, 'core', 'card_templates')
AST = os.path.join(ROOT, 'core', 'card_assets')
CATS = ['editorial', 'badge', 'glass', 'bubble', 'plain', 'caption', 'neon', 'effect']
FX_TEXT = {'fill', 'stroke', 'shadow', 'glow', 'inner', 'bevel', 'chroma', 'plate'}
FX_SHAPE = {'fill', 'stroke', 'shadow', 'glow', 'inner', 'glass'}
CJK = re.compile(r'[　-〿㐀-鿿＀-￯]')
PREF = re.compile(r'^\$p(\d+)$')


def read(p, mode='r'):
    with open(p, mode, **({} if 'b' in mode else {'encoding': 'utf-8'})) as f: return f.read()


def load(p):
    with open(p, encoding='utf-8') as f: return json.load(f)


def walk(o, path=''):
    """(path, key, value)；跳過 _ 開頭的鍵（註解）"""
    if isinstance(o, dict):
        for k, v in o.items():
            if k.startswith('_'): continue
            yield from walk(v, path + '.' + k)
    elif isinstance(o, list):
        for i, v in enumerate(o): yield from walk(v, '%s[%d]' % (path, i))
    else:
        yield path, o


class CardContent(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fj = load(os.path.join(ROOT, 'core', 'fonts.json'))
        cls.fonts = {f['id'] for f in fj['fonts']} | set(fj.get('alias', {}))
        cls.str = load(os.path.join(TPL, 'strings.zh-TW.json'))
        cls.stk = {s['id']: s for s in load(os.path.join(AST, 'stickers', 'index.json'))['stickers']}
        cls.tex = {t['id']: t for t in load(os.path.join(AST, 'textures', 'index.json'))['textures']}
        cls.shapes = {s['key']: s for s in load(os.path.join(AST, 'shapes.json'))['shapes']}
        cls.styles = {s['key']: s for s in load(os.path.join(TPL, 'text_styles.json'))['styles']}
        cls.files = {c: load(os.path.join(TPL, c + '.json')) for c in CATS}
        cls.tpls = [t for c in CATS for t in cls.files[c]['templates']]

    def test_json_valid(self):
        n = 0
        for d in (TPL, AST):
            for r, _, fs in os.walk(d):
                for f in fs:
                    if f.endswith('.json'): load(os.path.join(r, f)); n += 1
        self.assertGreaterEqual(n, 12)

    def test_counts(self):
        new = [t for t in self.tpls if not t.get('legacy')]
        self.assertEqual(len(new), 45, '內建新樣板 45 個（cardb1 質感 10 個＋cardb2 5 個）')
        self.assertEqual(len(self.styles), 10, '文字樣式 10 種')
        self.assertGreaterEqual(len(self.stk), 40, '貼圖約 40 個')
        self.assertEqual(sum(1 for s in self.shapes.values() if s['tier'] == 'a12'), 12, '12 種 A 形狀')
        self.assertEqual(sum(1 for t in self.tex.values() if t.get('file')), 3, '3 張材質')
        for c in CATS: self.assertTrue(any(t['cat'] == c and not t.get('legacy') for t in self.tpls) or c == 'plain', c)

    def test_new_fonts_exist(self):
        for fid in ('chiron-goround-tc-black', 'lineseed-tw-eb', 'nunito-black'):   # 源樣圓體、LINE Seed、Nunito
            self.assertIn(fid, self.fonts)

    def test_keys_unique_and_strings(self):
        keys = [t['key'] for t in self.tpls]
        self.assertEqual(len(keys), len(set(keys)), '樣板 key 重複')
        for c in CATS:
            self.assertIn(self.files[c]['name_key'], self.str)
            for t in self.files[c]['templates']: self.assertEqual(t['cat'], c, t['key'])
        for t in self.tpls:
            self.assertIn(t['name_key'], self.str, t['key'])
            for f in t['fields']:
                self.assertIn(f['label_key'], self.str); self.assertIn(f['sample_key'], self.str)
        for s in self.styles.values(): self.assertIn(s['name_key'], self.str)
        for s in self.shapes.values():
            self.assertIn(s['name_key'], self.str)
            for p in s['params'].values(): self.assertIn(p['label_key'], self.str)
        for s in self.stk.values(): self.assertIn(s['name_key'], self.str)
        for t in self.tex.values(): self.assertIn(t['name_key'], self.str)

    def test_fields_have_max(self):
        for t in self.tpls:
            self.assertTrue(t['fields'], t['key'])
            for f in t['fields']:
                self.assertIsInstance(f.get('max'), int, t['key']); self.assertGreater(f['max'], 0)
                self.assertTrue(f['sample_key'] and f['label_key'])
            # 範例文字不超過 max
            for f in t['fields']: self.assertLessEqual(len(self.str[f['sample_key']]), f['max'], t['key'] + '.' + f['key'])

    def test_no_hardcoded_chinese(self):
        for name in CATS + ['text_styles']:
            for path, v in walk(load(os.path.join(TPL, name + '.json'))):
                if isinstance(v, str): self.assertIsNone(CJK.search(v), '%s%s 寫死中文：%s' % (name, path, v))
        for p in ('shapes.json', 'stickers/index.json', 'textures/index.json'):
            for path, v in walk(load(os.path.join(AST, p))):
                if isinstance(v, str): self.assertIsNone(CJK.search(v), '%s%s 寫死中文：%s' % (p, path, v))

    def _fx(self, fx, allowed, where):
        self.assertIsInstance(fx, list, where)
        for e in fx: self.assertIn(e.get('t'), allowed, where)

    def test_references(self):
        for t in self.tpls:
            k = t['key']; ids = [L['id'] for L in t['layers']]
            self.assertEqual(len(ids), len(set(ids)), k + ' 圖層 id 重複')
            fields = {f['key'] for f in t['fields']}
            self.assertTrue(t['palettes'] and all(isinstance(p, list) and p for p in t['palettes']), k)
            npal = min(len(p) for p in t['palettes'])
            for path, v in walk(t['layers']):
                m = isinstance(v, str) and PREF.match(v)
                if m: self.assertLess(int(m.group(1)), npal, '%s%s 用 %s，palette 只有 %d 色' % (k, path, v, npal))
            if 'stack' in t:
                for i in t['stack']['items']: self.assertIn(i, ids, k)
            for L in t['layers']:
                w = '%s.%s' % (k, L['id'])
                self.assertIn(L['type'], ('text', 'shape', 'sticker', 'ring'), w)
                if L['type'] == 'ring':   # cardb2 環形文字（圓章）
                    self.assertIn(L['field'], fields, w); self.assertIn(L['font'], self.fonts, w + ' 字型不在 fonts.json'); self._fx(L['fx'], FX_TEXT, w); self.assertGreater(L.get('r', 0), 0, w)
                elif L['type'] == 'text':
                    self.assertIn(L['field'], fields, w)
                    self.assertIn(L['font'], self.fonts, w + ' 字型不在 fonts.json')
                    if 'style' in L: self.assertIn(L['style'], self.styles, w)
                    self.assertTrue('fx' in L or 'style' in L, w)
                    if 'fx' in L: self._fx(L['fx'], FX_TEXT, w)
                elif L['type'] == 'shape':
                    self.assertIn(L['shape'], self.shapes, w)
                    for pk in (L.get('p') or {}): self.assertIn(pk, self.shapes[L['shape']]['params'], w + ' 形狀參數 ' + pk)
                    self.assertTrue(('fit' in L) or ('box' in L) or ('w' in L and 'h' in L), w)
                    if 'fit' in L:
                        for i in L['fit']['to']: self.assertIn(i, ids, w)
                    if 'box' in L: self.assertIn(L['box']['to'], ids, w)
                    for kk in ('mask', 'tex'):
                        if kk in L:
                            src = L[kk]['src']; tid = src[len('b:tex/'):] if src.startswith('b:tex/') else src
                            self.assertIn(tid, self.tex, w + ' 材質 ' + src)
                            if kk == 'mask': self.assertEqual(self.tex[tid]['kind'], 'mask', w)
                    for role in (L.get('roles') or {}): self.assertRegex(role, r'^(back|shade|panel|line|p\d)$', w)
                    self._fx(L.get('fx', []), FX_SHAPE, w)
                else:
                    self.assertTrue(L['src'].startswith('b:'), w); sid = L['src'][2:]
                    self.assertIn(sid, self.stk, w + ' 貼圖不存在')
                    self.assertIn(L['anchor']['to'], ids, w)
                    for slot in (L.get('colors') or {}): self.assertIn(slot, self.stk[sid]['colors'], w + ' 色槽 ' + slot)
        for s in self.styles.values():
            self.assertIn(s['title']['font'], self.fonts); self.assertIn(s['sub']['font'], self.fonts)
            self._fx(s['title']['fx'], FX_TEXT, s['key']); self._fx(s['sub']['fx'], FX_TEXT, s['key'])

    @pubtree.skip_if_missing('內部原型檔')      # 公開樹沒有原型檔；私有樹缺檔＝紅
    def test_shapes_match_prototype(self):
        src = read(os.path.join(ROOT, 'knowledge', 'cardsys_proto', 'frames.js'))
        for s in self.shapes.values(): self.assertIn('S.%s =' % s['fn'], src, s['key'])

    def test_legacy_presets(self):
        shell = read(os.path.join(ROOT, 'desktop', 'reel', 'shell.js'))
        block = shell[shell.index('const CARD_PRESETS = ['):shell.index('store.CARD_PRESETS = CARD_PRESETS')]
        old = re.findall(r"\{ k: '(\w+)'", block)
        self.assertEqual(len(old), 16)
        plain = {t['key']: t for t in self.files['plain']['templates'] if t.get('legacy')}
        self.assertEqual(sorted(plain), sorted(old), '舊 preset key 要原樣保留')

    def test_svgs_safe(self):
        d = os.path.join(AST, 'stickers')
        files = {f[:-4] for f in os.listdir(d) if f.endswith('.svg')}
        self.assertEqual(files, set(self.stk), 'index.json 與 SVG 檔不一致')
        for sid, meta in self.stk.items():
            raw = read(os.path.join(d, meta['file']))
            self.assertLess(len(raw.encode()), 4096, sid + ' 檔案太大')
            low = raw.lower()
            for bad in ('<script', 'foreignobject', 'href', 'url(', '<image', '<text', '@import', 'javascript:'):
                self.assertNotIn(bad, low, '%s 含 %s' % (sid, bad))
            root = ET.fromstring(raw)
            self.assertEqual(root.get('viewBox'), '0 0 100 100', sid)
            for el in root.iter():
                for a in el.attrib: self.assertFalse(a.lower().startswith('on'), sid + ' 事件屬性 ' + a)
            if 'c' in meta['colors']: self.assertIn('currentColor', raw, sid)
            for slot in meta['colors']:
                if slot != 'c': self.assertRegex(raw, r'data-(fill|stroke)="%s"' % slot, sid)

    def test_textures(self):
        d = os.path.join(AST, 'textures')
        for t in self.tex.values():
            if not t.get('file'): self.assertTrue(t['id'].startswith('gen:')); continue
            b = read(os.path.join(d, t['file']), 'rb')
            self.assertEqual(b[:8], b'\x89PNG\r\n\x1a\n', t['id'])
            w, h, depth, ctype = struct.unpack('>IIBB', b[16:26])
            self.assertEqual([w, h], t['size'], t['id']); self.assertEqual((depth, ctype), (8, 0), t['id'] + ' 要 8-bit 灰階')
            if 'slice' in t:
                s = t['slice']; self.assertEqual(s['head'][0], 0); self.assertEqual(s['head'][1], s['mid'][0])
                self.assertEqual(s['mid'][1], s['tail'][0]); self.assertEqual(s['tail'][1], w)

    def test_total_size(self):
        tot = 0
        for d in (TPL, AST):
            for r, _, fs in os.walk(d): tot += sum(os.path.getsize(os.path.join(r, f)) for f in fs)
        self.assertLess(tot, 3 * 1024 * 1024, '字卡內容總計 %d bytes' % tot)


if __name__ == '__main__':
    unittest.main(verbosity=1)
