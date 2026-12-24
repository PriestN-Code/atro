# -*- coding: utf-8 -*-
"""win87（0.5.87 線 1）缺字後備字型與使用者字體——輸出端（Pillow／ASS）。監視器端在 reeltest win87 段。
檢查：
  1. core/fonts.json 的 cjk:false 跟字體檔 cmap 一致（main.js fontCjk 同一個判斷：常用 20 字至少 18 個有字形）
  2. caption_style.CJK_RE 跟 desktop/tlshared.js CJK_RE 同一份範圍
  3. fb_runs／fb_ass：沒中文的字體把漢字段包成 {\\fn後備}…{\\fn原字體}，有中文／沒選字體＝原樣；ASS 名稱一律 family
  4. fonts_active：用到沒中文的字體＝後備字型檔一起進 fontsdir
  5. 使用者字體（EDITDESK_FONTS_USER）的 cjk:false 也走後備
  6. Pillow（reel_text）：Anton 打中文＝漢字畫成後備字型（跟 Noto Sans TC Bold 直接畫一樣）、不是缺字框；量寬＝分段相加；字幕／字卡 PNG 的快取鍵帶 fb1
執行：<venv python> -I -X utf8 tests/test_font_fallback.py（要 Pillow；字體在 runtime/fonts）"""
import json, os, re, shutil, struct, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
FDIR = os.path.join(ROOT, 'runtime', 'fonts')
os.environ['EDITDESK_FONTS'] = FDIR
TMP = tempfile.mkdtemp(prefix='w87ff_')
os.environ['EDITDESK_FONTS_ACTIVE'] = os.path.join(TMP, 'active')
os.environ['EDITDESK_FONTS_USER'] = os.path.join(TMP, 'user')
import caption_style  # noqa: E402
import reel_text  # noqa: E402

PROBE = '的一是不了人我在有他這中大來上國個到說們'


def rd(p, mode='r'):
    with open(p, mode, **({} if 'b' in mode else {'encoding': 'utf-8'})) as f: return f.read()


def cmap_has(path, cp):
    b = rd(path, 'rb'); n = struct.unpack('>H', b[4:6])[0]; cm = None
    for i in range(n):
        o = 12 + 16 * i
        if b[o:o + 4] == b'cmap': cm = struct.unpack('>I', b[o + 8:o + 12])[0]
    if cm is None: return True
    ns = struct.unpack('>H', b[cm + 2:cm + 4])[0]
    for i in range(ns):
        o = cm + 4 + 8 * i; pid, eid, off = struct.unpack('>HHI', b[o:o + 8]); off += cm
        if not ((pid == 3 and eid in (1, 10)) or pid == 0): continue
        fmt = struct.unpack('>H', b[off:off + 2])[0]
        if fmt == 4:
            segx2 = struct.unpack('>H', b[off + 6:off + 8])[0]; ends = off + 14; starts = ends + segx2 + 2; deltas = starts + segx2; ros = deltas + segx2
            for k in range(0, segx2, 2):
                e = struct.unpack('>H', b[ends + k:ends + k + 2])[0]
                if cp > e: continue
                st = struct.unpack('>H', b[starts + k:starts + k + 2])[0]
                if cp < st: break
                ro = struct.unpack('>H', b[ros + k:ros + k + 2])[0]
                if not ro: return ((cp + struct.unpack('>h', b[deltas + k:deltas + k + 2])[0]) & 0xFFFF) != 0
                g = struct.unpack('>H', b[ros + k + ro + 2 * (cp - st):ros + k + ro + 2 * (cp - st) + 2])[0]
                return g != 0
        elif fmt == 12:
            ng = struct.unpack('>I', b[off + 12:off + 16])[0]
            for k in range(ng):
                a, z = struct.unpack('>II', b[off + 16 + 12 * k:off + 24 + 12 * k])
                if a <= cp <= z: return True
    return False


class T(unittest.TestCase):
    @classmethod
    def tearDownClass(cls): shutil.rmtree(TMP, ignore_errors=True)

    def test_1_cjk_flags_match_cmap(self):
        L = json.loads(rd(os.path.join(ROOT, 'core', 'fonts.json')))['fonts']
        n = 0
        for e in L:
            p = os.path.join(FDIR, e['file'])
            if not os.path.isfile(p): continue
            has = sum(cmap_has(p, ord(c)) for c in PROBE) >= 18
            self.assertEqual(e.get('cjk', True) is not False, has, e['id']); n += 1
        self.assertGreater(n, 30)

    def test_2_regex_same_as_js(self):
        js = rd(os.path.join(ROOT, 'desktop', 'tlshared.js'))
        m = re.search(r"const CJK_RE = /\[(.*?)\]\+/gu;", js); self.assertTrue(m)
        rng = lambda s: re.findall(r'\\u\{?([0-9a-fA-F]+)\}?-\\u\{?([0-9a-fA-F]+)\}?', s)
        py = caption_style.CJK_RE.pattern
        pyr = [(hex(ord(a)), hex(ord(b))) for a, b in re.findall(r'(.)-(.)', py[1:-2])]
        jsr = [(hex(int(a, 16)), hex(int(b, 16))) for a, b in rng(m.group(1))]
        self.assertEqual(pyr, jsr)

    def test_3_fb_ass(self):
        self.assertFalse(caption_style.font_cjk('anton')); self.assertTrue(caption_style.font_cjk('huninn')); self.assertTrue(caption_style.font_cjk(None))
        self.assertEqual(caption_style.font_fallback()['id'], 'noto-sans-tc-bold')
        self.assertEqual(caption_style.fb_ass('Hi 你好！ok', 'anton'), 'Hi {\\fnNoto Sans TC}你好！{\\fnAnton}ok')
        self.assertEqual(caption_style.fb_ass('Hi 你好', 'huninn'), 'Hi 你好')
        self.assertEqual(caption_style.fb_runs('A中B', 'anton'), [('A', False), ('中', True), ('B', False)])
        self.assertEqual(caption_style.font_name('noto-sans-tc-bold'), 'Noto Sans TC')   # family，不是全名
        a = reel_text.ass_for('Hi 你好', {'preset': 'clean', 'font': 'anton'})
        self.assertIn('\\fnAnton\\', a); self.assertIn('Hi {\\fnNoto Sans TC}你好{\\fnAnton}', a)

    def test_4_fonts_active_has_fallback(self):
        d = caption_style.fonts_active(['anton']); fs = sorted(os.listdir(d))
        self.assertEqual(fs, ['Anton-Regular.ttf', 'NotoSansTC-Bold.otf'])
        d = caption_style.fonts_active(['huninn']); self.assertEqual(sorted(os.listdir(d)), ['Huninn-Regular.ttf'])

    def test_5_user_font(self):
        u = os.environ['EDITDESK_FONTS_USER']; os.makedirs(os.path.join(u, 'user-anton'), exist_ok=True)
        shutil.copy(os.path.join(FDIR, 'anton', 'Anton-Regular.ttf'), os.path.join(u, 'user-anton', 'MyAnton.ttf'))
        with open(os.path.join(u, 'fonts.json'), 'w', encoding='utf-8') as fo: json.dump({'fonts': [{'id': 'user-anton', 'name': 'Anton', 'family': 'Anton', 'web': 'kacha-user-anton', 'file': 'user-anton/MyAnton.ttf', 'cat': '自訂', 'subtitle': True, 'asr': 1.7334, 'ady': 0, 'cjk': False}]}, fo)
        caption_style._F = None
        self.assertEqual(caption_style.font_name('user-anton'), 'Anton')   # ASS 用 family（不是網頁別名 kacha-user-…）
        self.assertEqual(caption_style.fb_ass('你', 'user-anton'), '{\\fnNoto Sans TC}你{\\fnAnton}')
        self.assertIn('NotoSansTC-Bold.otf', os.listdir(caption_style.fonts_active(['user-anton'])))

    def test_6_pillow(self):
        from PIL import Image, ImageDraw, ImageFont
        f, _ = reel_text.font(80, False, 'anton'); self.assertIsNotNone(getattr(f, 'kfb', None))
        noto = ImageFont.truetype(os.path.join(FDIR, 'noto-sans-tc-bold', 'NotoSansTC-Bold.otf'), 80)
        self.assertAlmostEqual(reel_text.tlen(f, 'Hi你好'), f.getlength('Hi') + noto.getlength('你好'), places=3)
        self.assertEqual(reel_text.tlen(f, 'Hello'), f.getlength('Hello'))   # 沒中文＝原本的量法
        def draw(fn):
            im = Image.new('L', (400, 160)); fn(ImageDraw.Draw(im)); return im
        a = draw(lambda d: reel_text.dtext(d, (10, 100), '你好', f, anchor='ls', fill=255))
        b = draw(lambda d: d.text((10, 100), '你好', font=noto, anchor='ls', fill=255))
        self.assertEqual(a.tobytes(), b.tobytes())   # 漢字＝後備字型直接畫
        raw = lambda c: draw(lambda d: d.text((10, 100), c, font=f, anchor='ls', fill=255)).tobytes()
        self.assertEqual(raw('你'), raw('好'))   # 修前：Anton 直接畫中文＝每個字都是同一個缺字框
        c1 = draw(lambda d: reel_text.dtext(d, (10, 100), '你', f, anchor='ls', fill=255)).tobytes(); c2 = draw(lambda d: reel_text.dtext(d, (10, 100), '好', f, anchor='ls', fill=255)).tobytes()
        self.assertNotEqual(c1, c2)
        g, _ = reel_text.font(80, False, 'huninn'); self.assertIsNone(getattr(g, 'kfb', None))   # 有中文的字體不掛後備
        out = os.path.join(TMP, 'cap.png'); r = reel_text.render_png('Hi 你好', {'preset': 'clean', 'font': 'anton'}, 1080, 1920, out); self.assertTrue(r and os.path.isfile(out))
        c = {'id': 'k', 'text': 'BIG 中文', 'x': 540, 'y': 900, 'style': dict(reel_text.CARD_DEF, font='anton', size=100), 'fx': {}}
        self.assertTrue(reel_text.card_png(c, (1, 1, 0, None), 1080, 1920, TMP))


if __name__ == '__main__':
    unittest.main(verbosity=2)
