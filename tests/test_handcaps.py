# -*- coding: utf-8 -*-
"""H3 訪談字幕 → 影片剪輯（正片）字幕（common.talk_captions／talk_caption_settings／family_captions／family_talk_captions）。
A. 轉換本身（合成資料，不用 ffmpeg）：
  1. 一句跨過換機位的接點：兩邊各一份整句、時間首尾相接、不重複不留洞
  2. 被剪掉的字不出現（句尾剪掉、整句剪掉）；跳接（中間剪掉贅字）＝剩下的字連成一句跨過去
  3. 片段搬過位置（剩下的字不相鄰）＝各自成句；同一段錄音用兩次＝兩邊都有
  4. 變速片段：字幕存素材秒、成片上長度照速度
  5. 中間插了片頭／廣告（沒有錄音機時間）＝句子不伸進去
  6. 句頭／句尾伸進隔壁片段一點點＝不留碎句；太短的句子延到最短顯示
  7. 跨片段的長句先照時間切好，兩邊不會各自再切一次
B. 交棒（夾具＝test_tofree 的訪談母專案＋字幕）：
  1. 交棒帶字幕、樣式（字級、位置依 1280×720 換算）、確認框資料
  2. 輸出比對：訪談燒進畫面的字幕（captions.ass）＝正片各片段輸出時會畫的字幕，一句一句的字與時間相同
  3. 字級與位置的像素比對（訪談 talk_metrics／safe_pos vs 影片剪輯 layout）
  4. 重交：字幕跟著新的剪輯一起更新，舊字幕在備份裡
  5. 已交過的正片補帶入（--family-captions）：照正片目前的時間軸（調過順序、變速、插了別的素材）、改過的樣式不動
執行：~/venvs/editdesk/bin/python -I tests/test_handcaps.py（B 要 ffmpeg、numpy、Pillow）"""
import json, os, re, shutil, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'core'))
import common as C
import caption_style as CS
from test_family import HAS, core, last, make_media, rj, wj


def mk(clips):
    """[(id, 錄音機起, 錄音機迄, 素材偏移, 速度)]；錄音機起＝None＝沒有錄音機時間的片段（片頭、廣告，長度＝錄音機迄）→ (story, segs)"""
    story, segs = [], []
    for k, (i, r0, r1, off, sp) in enumerate(clips):
        if r0 is None: story.append({'id': i, 'in_s': 0.0, 'out_s': float(r1), 'speed': sp}); continue
        c = {'id': i, 'in_s': r0 + off, 'out_s': r1 + off, 'speed': sp}; story.append(c)
        segs.append({'k': k, 'r0': r0, 'r1': r1, 'in0': r0 + off, 'item': c})
    return story, segs


def cue(who, a, b, text, r0=None, r1=None, tm=False):
    d = (b - a) / len(text)
    return {'r0': a - 0.05 if r0 is None else r0, 'r1': b + 0.05 if r1 is None else r1, 'who': who, 'text': text, 'tm': tm,
            'wk': [(round(a + i * d, 4), round(a + (i + 1) * d, 4), ch) for i, ch in enumerate(text)]}


def flat(story, caps):
    """各片段的字幕 → 成片時間軸 [(起, 迄, 字, 片段 id)]"""
    out, at = [], 0.0
    for c in story:
        sp = c['speed']
        for q in caps.get(c['id'], []): out.append((round(at + (q['t0'] - c['in_s']) / sp, 3), round(at + (q['t1'] - c['in_s']) / sp, 3), q['text'], c['id']))
        at += (c['out_s'] - c['in_s']) / sp
    return out


def joined(rows, tol=0.011):
    """成片上首尾相接、字相同的幾塊併成一句 → [(起, 迄, 字)]"""
    out = []
    for a, b, t, *_ in sorted(rows):
        if out and out[-1][2] == t and abs(a - out[-1][1]) <= tol: out[-1] = (out[-1][0], b, t)
        else: out.append((a, b, t))
    return out


class Convert(unittest.TestCase):
    def test_1_cross_camera_cut(self):
        story, segs = mk([('s1', 0.0, 3.0, 1.0, 1), ('s2', 3.0, 6.0, 0.5, 1)])
        caps, st = C.talk_captions(story, segs, [cue('甲', 2.2, 3.8, '第一句話跨過鏡頭')])
        self.assertEqual(caps['s1'], [{'t0': 3.15, 't1': 4.0, 'text': '第一句話跨過鏡頭'}])        # 素材秒＝錄音機＋偏移，收在片段出點
        self.assertEqual(caps['s2'], [{'t0': 3.5, 't1': 4.35, 'text': '第一句話跨過鏡頭'}])
        self.assertEqual(joined(flat(story, caps)), [(2.15, 3.85, '第一句話跨過鏡頭')])            # 成片上＝一句、連續、不重複
        self.assertEqual((st['cues'], st['carried'], st['cut'], st['part'], st['cont']), (1, 1, 0, 0, 1))

    def test_2_cut_words(self):
        story, segs = mk([('s1', 0.0, 6.0, 0.0, 1), ('s2', 7.0, 10.0, 0.0, 1)])
        cues = [cue('乙', 5.2, 6.8, '這句尾巴被剪掉了'),                                           # 5.2～6.0 留著、6.0 之後剪掉
                cue('乙', 6.1, 6.9, '整句剪掉', r0=6.1, r1=6.9),
                cue('甲', 7.4, 8.6, '開頭剪掉這句還在', r0=7.35, r1=8.65)]
        cues[2]['wk'] = [(6.5 + 0.3 * i, 6.8 + 0.3 * i, ch) for i, ch in enumerate('開頭剪掉這句還在')]   # 前兩個字（6.5～7.1）在剪掉範圍
        caps, st = C.talk_captions(story, segs, cues)
        F = joined(flat(story, caps))
        self.assertEqual([t for _, _, t in F], ['這句尾巴', '剪掉這句還在'])
        self.assertAlmostEqual(F[0][1], 6.0, places=2)                                              # 收在最後一個留著的字
        self.assertAlmostEqual(F[1][0], 6.0 + 0.1, places=2)                                        # 從剩下的第一個字（錄音機 7.1）開始
        self.assertEqual((st['carried'], st['cut'], st['part']), (2, 1, 2))
        self.assertNotIn('被', ''.join(q['text'] for L in caps.values() for q in L))

    def test_2b_jump_cut_keeps_one_sentence(self):
        story, segs = mk([('s1', 5.0, 6.0, -5.0, 1), ('s2', 7.0, 9.0, 0.75, 1)])
        c = cue('甲', 5.5, 7.5, '跳接嗯啊之後'); c['wk'] = [(5.5, 5.7, '跳'), (5.7, 5.9, '接'), (6.2, 6.4, '嗯'), (6.4, 6.6, '啊'), (7.1, 7.3, '之'), (7.3, 7.5, '後')]
        caps, st = C.talk_captions(story, segs, [c])
        self.assertEqual(joined(flat(story, caps)), [(0.45, 1.55, '跳接之後')])
        self.assertEqual([q['text'] for q in caps['s1'] + caps['s2']], ['跳接之後', '跳接之後'])
        self.assertEqual((caps['s1'][0]['t1'], caps['s2'][0]['t0']), (1.0, 7.75))

    def test_3_moved_and_reused(self):
        c = cue('甲', 2.0, 4.0, '前半句後半句')                                                     # 2.0～3.0「前半句」、3.0～4.0「後半句」
        story, segs = mk([('s1', 3.0, 5.0, 0.0, 1), ('s2', 0.0, 3.0, 0.0, 1)])                      # 後半先播（片段對調）
        caps, _ = C.talk_captions(story, segs, [c])
        self.assertEqual([(t, i) for _, _, t, i in flat(story, caps)], [('後半句', 's1'), ('前半句', 's2')])
        story, segs = mk([('teaser', 2.0, 4.0, 0.0, 1), ('s1', 0.0, 6.0, 0.0, 1)])                  # 同一段錄音用兩次（片頭預告）
        caps, st = C.talk_captions(story, segs, [c])
        self.assertEqual([(t, i) for _, _, t, i in flat(story, caps)], [('前半句後半句', 'teaser'), ('前半句後半句', 's1')])
        self.assertEqual(st['carried'], 1)

    def test_4_speed(self):
        story, segs = mk([('s1', 0.0, 4.0, 2.0, 2), ('s2', 4.0, 8.0, 2.0, 1)])
        caps, _ = C.talk_captions(story, segs, [cue('甲', 1.0, 3.0, '兩倍速的句子'), cue('甲', 3.6, 5.0, '跨到正常速度')])
        self.assertEqual(caps['s1'][0], {'t0': 2.95, 't1': 5.05, 'text': '兩倍速的句子'})           # 素材秒照舊
        F = flat(story, caps)
        self.assertEqual(F[0][:3], (0.475, 1.525, '兩倍速的句子'))                                  # 成片上只有一半長
        self.assertEqual(joined(F)[1], (1.775, 3.05, '跨到正常速度'))                               # 2 倍速那半 0.225 秒＋正常那半 1.05 秒，接起來一句

    def test_5_inserted_clip_breaks(self):
        story, segs = mk([('s1', 0.0, 3.0, 0.0, 1), ('ad', None, 5.0, 0.0, 1), ('s2', 3.0, 6.0, 0.0, 1)])
        caps, _ = C.talk_captions(story, segs, [cue('甲', 2.0, 4.0, '前半句後半句')])
        self.assertNotIn('ad', caps)
        self.assertEqual([(t, i) for _, _, t, i in flat(story, caps)], [('前半句', 's1'), ('後半句', 's2')])

    def test_6_sliver_and_min_show(self):
        story, segs = mk([('s1', 0.0, 3.0, 0.0, 1), ('s2', 3.0, 6.0, 0.0, 1), ('s3', 6.0, 9.0, 0.0, 1)])
        cues = [cue('甲', 2.0, 3.05, '尾巴伸過去一點', r0=1.95, r1=3.1),                           # 伸進 s2 只有 0.1 秒
                cue('乙', 4.0, 4.2, '對', r0=3.98, r1=4.2),                                         # 0.22 秒、後面有空檔
                cue('乙', 5.0, 5.2, '嗯', r0=4.98, r1=5.2), cue('甲', 5.4, 5.9, '緊接著講', r0=5.4, r1=5.95),   # 後面沒空檔
                cue('甲', 7.0, 7.2, '手調', r0=7.0, r1=7.2, tm=True)]
        caps, st = C.talk_captions(story, segs, cues)
        self.assertEqual(caps['s1'], [{'t0': 1.95, 't1': 3.0, 'text': '尾巴伸過去一點'}])
        self.assertEqual([(q['t0'], q['t1'], q['text']) for q in caps['s2']], [(3.98, 4.68, '對'), (4.98, 5.38, '嗯'), (5.4, 6.0, '緊接著講')])   # 最後一句不到 0.7 秒往後延；伸進 s3 的 0.1 秒不留
        self.assertEqual(caps['s3'], [{'t0': 7.0, 't1': 7.2, 'text': '手調'}])                      # 手動調過時間的不延
        self.assertEqual(st['cont'], 0)

    def test_7_long_sentence_split_once(self):
        story, segs = mk([('s1', 0.0, 3.0, 0.0, 1), ('s2', 3.0, 6.0, 0.0, 1)])
        text = '這一句很長很長超過一行所以要先切開'
        caps, _ = C.talk_captions(story, segs, [cue('甲', 1.0, 5.0, text, r0=1.0, r1=5.0)], mu=10)
        F = flat(story, caps); J = joined(F)
        self.assertEqual(''.join(t for _, _, t in J), text)                                         # 每個字只出現一次
        self.assertTrue(all(CS.units(t) <= 10 for _, _, t in J))
        self.assertEqual((J[0][0], J[-1][1]), (1.0, 5.0))
        for (a0, b0, _), (a1, b1, _) in zip(J, J[1:]): self.assertAlmostEqual(b0, a1, places=2)
        for c in story:                                                                             # 輸出時每個片段不會再把字切一次
            for q in caps[c['id']]: self.assertEqual(len(CS.split_timed(q['text'], q['t0'], q['t1'], 10)), 1)

    def test_8_cues_file(self):
        d = tempfile.mkdtemp(prefix='h3cues_')
        try:
            wj([{'i': 1, 's': 0, 'e': 1, 'r0': 1.0, 'r1': 2.0, 'who': ['甲'], 'lines': ['你好嗎'], 'wk': [[1.0, 1.3, '你'], [1.3, 1.6, '好'], [1.6, 2.0, '嗎']]},
                {'i': 2, 's': 1, 'e': 2, 'r0': 3.0, 'r1': 4.0, 'who': ['乙'], 'lines': ['hello', 'world'], 'wk': [[3.0, 3.5, 'hello'], [3.5, 4.0, ' world']], 'tm': True}], d, 'captions', 'captions_cues.json')
            L = C._talk_cues(d)
            self.assertEqual([(c['text'], len(c['wk']), c['tm']) for c in L], [('你好嗎', 3, False), ('hello world', 1, True)])
            with open(os.path.join(d, 'captions', 'captions.srt'), 'w', encoding='utf-8') as f:     # 字以 SRT 為準（改過字、對不回詞＝整條一個詞）
                f.write('1\n00:00:00,000 --> 00:00:01,000\n妳好嗎\n\n2\n00:00:01,000 --> 00:00:02,000\nhello\nworld\n')
            L = C._talk_cues(d)
            self.assertEqual([(c['text'], len(c['wk'])) for c in L], [('妳好嗎', 1), ('hello world', 1)])
            self.assertEqual(C._talk_cues(os.path.join(d, 'none')), [])
        finally: shutil.rmtree(d, ignore_errors=True)


# ---------- B：交棒 ----------
if HAS:
    import reel_data as RD, reel_text as RT
    from test_tofree import CLIPS, build

W, H, FPS = 1280, 720, 30


def tl(r):
    """錄音機秒 → 訪談節目秒（照 test_tofree.CLIPS 的剪輯清單）"""
    at = 0.0
    for _, _, r0, r1 in CLIPS:
        if r0 - 1e-9 <= r <= r1 + 1e-9: return round(at + r - r0, 3)
        at += r1 - r0
    raise ValueError(r)


def fresh_cue(i, who, a, b, text, r0=None, r1=None, wk=None):
    c = cue(who, a, b, text, r0, r1)
    return {'i': i, 's': tl(c['r0']), 'e': tl(c['r1']), 'r0': round(c['r0'], 3), 'r1': round(c['r1'], 3), 'ws': a, 'we': b, 'lines': [text], 'who': [who],
            'wk': [list(t) for t in (wk or c['wk'])], 'id': '%s|%d' % (who, round(a * 1000))}


def write_caps(root, style=None):
    """跟剪輯清單對得上的訪談字幕（＝caption_build 遮罩後的輸出條）＋樣式"""
    cues = [fresh_cue(1, '甲', 1.0, 2.0, '第一句話'),
            fresh_cue(2, '甲', 2.4, 3.8, '這句跨過換機位'),                                          # 3.0 換機位
            fresh_cue(3, '乙', 4.2, 4.8, '短句'),
            fresh_cue(4, '甲', 5.5, 7.5, '跳接之後', wk=[(5.5, 5.7, '跳'), (5.7, 5.9, '接'), (7.1, 7.3, '之'), (7.3, 7.5, '後')]),   # 6～7 剪掉了
            fresh_cue(5, '乙', 8.2, 8.9, '乙講的話'),
            fresh_cue(6, '甲', 9.2, 10.0, '最後一句')]
    wj(cues, root, 'captions', 'captions_cues.json')
    if style is not None: wj(style, root, 'captions', 'style.json')
    return cues


def ass_rows(path):
    def sec(x): h, m, s = x.split(':'); return int(h) * 3600 + int(m) * 60 + float(s)
    out = []
    for l in open(path, encoding='utf-8'):
        if not l.startswith('Dialogue:'): continue
        f = l.rstrip('\n').split(',', 9)
        out.append((sec(f[1]), sec(f[2]), re.sub(r'\{[^}]*\}', '', f[9]).replace('\\N', '')))
    return out


@unittest.skipUnless(HAS, '需要 ffmpeg、numpy、Pillow')
class HandoffCaptions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = os.path.realpath(tempfile.mkdtemp(prefix='handcaps_'))
        cls.media = os.path.join(cls.tmp, '素材'); make_media(cls.media)
        cls.root = os.path.join(cls.tmp, '20261204_字幕交棒'); build(cls.root, cls.media)
        cls.cues = write_caps(cls.root, {'preset': 'yellow', 'pos': {'x': 0.5, 'y': 0.82}, 'show': True, 'scale': 1.1})
        cls.info = last(core('new_project.py', '--family-handoff', '--info', '--project', cls.root))
        cls.res = last(core('new_project.py', '--family-handoff', '--project', cls.root))
        cls.child = os.path.normpath(cls.res['project'])

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, ignore_errors=True)

    def story(self, p=None): return rj(p or self.child, '專案檔', 'story.json')['story']

    def timeline(self, proj):
        """正片輸出時真的會畫的字幕（reel_text.caption_items，一段一段）→ 成片時間軸 [(起, 迄, 字)]"""
        st = RT.load_settings(proj); rows, at = [], 0.0
        for c in self.story(proj):
            d = (c['out_s'] - c['in_s']) / (c.get('speed') or 1)
            rows += [(round(at + t0, 3), round(at + t1, 3), txt) for txt, _, t0, t1 in RT.caption_items(c, st, d)]
            at += d
        return joined(rows)

    def test_1_handoff_carries(self):
        self.assertEqual(self.info['captions'], 6)
        self.assertEqual(self.res['captions'], {'cues': 6, 'carried': 6, 'cut': 0, 'part': 0, 'cont': 2, 'lines': 8, 'clips': 5, 'notes': []})
        st = self.story()
        self.assertEqual([[q['text'] for q in s.get('captions_auto', [])] for s in st],
                         [['第一句話', '這句跨過換機位'], ['這句跨過換機位', '短句'], ['跳接之後'], ['跳接之後', '乙講的話'], ['最後一句']])
        q = st[0]['captions_auto'][1]                                                               # camA 偏移 1.0：錄音機 2.35～3.0 → 素材 3.35～4.0
        self.assertEqual((q['t0'], q['t1']), (3.35, 4.0))
        self.assertTrue(all(not s.get('caption') for s in st))
        cap = rj(self.child, '專案檔', 'settings.json')['captions']
        self.assertEqual((cap['enabled'], cap['source']), (True, 'auto'))
        self.assertEqual((cap['style']['preset'], cap['style']['pos'], cap['style']['size']), ('yellow', 'custom', 1.32))   # 1.2×1.1
        self.assertEqual(cap['style']['x'], 960.0)                                                  # 畫布 1920×1080 的正中
        self.assertAlmostEqual(cap['style']['y'], 0.82 * 1080, delta=1)
        self.assertEqual(RD.clean_settings({'captions': cap})['captions'], dict(cap))               # 存的就是合法設定
        d = last(core('reel_data.py', '--project', self.child, '--no-thumbs'))
        self.assertEqual(sum(len(s.get('captions_auto') or []) for s in d['story']), 8)

    def test_2_same_as_talk_output(self):
        r = CS.write_ass(self.root)
        self.assertTrue(r['ok'], r)
        talk = ass_rows(r['ass']); mine = self.timeline(self.child)
        self.assertEqual([t for _, _, t in mine], [t for _, _, t in talk])
        for (a0, b0, t), (a1, b1, _) in zip(mine, talk):
            self.assertLess(abs(a0 - a1), 0.011, '%s 起點 %.3f vs 訪談 %.3f' % (t, a0, a1))        # ASS 時間只有百分之一秒
            self.assertLess(abs(b0 - b1), 0.011, '%s 迄點 %.3f vs 訪談 %.3f' % (t, b0, b1))

    def test_3_size_and_position_px(self):
        st = CS.load_style(self.root); M = CS.talk_metrics(st['preset'], W, H, st['scale'])
        cap = rj(self.child, '專案檔', 'settings.json')['captions']
        RT.set_canvas(W, H)
        try:
            L = RT.layout('這句跨過換機位', cap['style'], RT.zone_for({'captions': cap}, W, H)); k = W / float(RT.BASE_W)
            self.assertLessEqual(abs(L['fs'] * k - M['fs']), 1.0, '字級 %.1f px vs 訪談 %d px' % (L['fs'] * k, M['fs']))
            self.assertLessEqual(abs(L['stroke'] * k - M['stroke']), 1.0)
            cy = (L['box'][1] + L['box'][3]) / 2 * k; cx = (L['box'][0] + L['box'][2]) / 2 * k
            w, h = CS.cue_box(['這句跨過換機位'], M); tx, ty = CS.safe_pos(st['pos']['x'] * W, st['pos']['y'] * H, w, h, W, H)
            self.assertLess(abs(cx - tx), 2.0); self.assertLess(abs(cy - ty), 0.01 * H, '位置 y %.1f vs 訪談 %.1f' % (cy, ty))
            self.assertEqual(RT.max_units(RT.norm_style(cap['style']), RT.zone_for({'captions': cap}, W, H)), M['max_u'])   # 一行字數相同＝斷句不變
        finally: RT.set_canvas(1080, 1920)
        cap2, notes = C.talk_caption_settings(self.root, 1920, 1080)                                 # 1080p：同一份樣式，畫布座標不變
        self.assertEqual(cap2['style'], cap['style']); self.assertEqual(notes, [])
        d = tempfile.mkdtemp(prefix='h3style_')
        try:
            wj({'preset': 'youtube_cc', 'pos': {'x': 0.5, 'y': 0.9}, 'show': False, 'scale': 2.0, 'tr': True}, d, 'captions', 'style.json')
            cap3, notes = C.talk_caption_settings(d, 1920, 1080)
            self.assertEqual((cap3['style']['preset'], cap3['style']['size'], cap3['enabled'], cap3.get('tr')), ('box', 1.6, False, True))
            self.assertEqual(notes, ['cc', 'size'])
            self.assertLess(cap3['style']['y'], 0.9 * 1080)                                         # 預設位置：訪談會把字塊夾進安全框
        finally: shutil.rmtree(d, ignore_errors=True)

    def test_4_rehandoff_updates(self):
        cut = rj(self.root, 'speaker_switch', 'cutlist_final.json'); old = json.dumps(self.story(), ensure_ascii=False)
        keep = cut['clips']
        try:
            cut2 = dict(cut, clips=[c for c in cut['clips'] if c['id'] != 2])                       # 訪談把 wide（錄音機 3～5）整段剪掉、字幕沒重產
            wj(cut2, self.root, 'speaker_switch', 'cutlist_final.json')
            r = last(core('new_project.py', '--family-handoff', '--mode', 'replace', '--project', self.root))
            self.assertTrue(r['replaced']); self.assertEqual((r['captions']['carried'], r['captions']['cut'], r['captions']['part']), (5, 1, 1))
            st = self.story()
            self.assertEqual([[q['text'] for q in s.get('captions_auto', [])] for s in st], [['第一句話', '這句跨'], ['跳接之後'], ['跳接之後', '乙講的話'], ['最後一句']])
            bk = os.path.join(self.child, '.autosave', r['backup'], '專案檔')
            self.assertEqual(json.dumps(rj(bk, 'story.json')['story'], ensure_ascii=False), old)   # 重交前的字幕在備份裡
            self.assertEqual(rj(bk, 'settings.json')['captions']['style']['preset'], 'yellow')
            self.assertEqual(rj(self.child, '專案檔', 'settings.json')['captions']['source'], 'auto')
        finally:
            wj(dict(cut, clips=keep), self.root, 'speaker_switch', 'cutlist_final.json')
            last(core('new_project.py', '--family-handoff', '--mode', 'replace', '--project', self.root))

    def test_5_bring_in_later(self):
        st = self.story()
        for s in st: s.pop('captions_auto', None)                                                   # H2 時交出去的正片：沒有字幕
        a, b, c, d, e = st
        b['speed'] = 2.0; d['caption'] = '自己打的標題'
        ad = dict(a, id='ad1', media='nope', source='片頭.mp4', in_s=0.0, out_s=2.0)                 # 沒有錄音機時間的素材
        edited = [ad, b, a, c, d, e]                                                                # a、b 對調
        f = os.path.join(self.tmp, 'cur_story.json'); wj({'story': edited}, f)
        wj({'captions': {'enabled': True, 'source': 'manual', 'style': {'preset': 'bold', 'pos': 'bottom', 'size': 0.9}}}, self.child, '專案檔', 'settings.json')
        before = json.dumps(rj(self.child, '專案檔', 'story.json'), ensure_ascii=False)
        r = last(core('new_project.py', '--family-captions', '--project', self.child, '--story', f))
        self.assertTrue(r['ok']); self.assertEqual(r['ids'], [x['id'] for x in (b, a, c, d, e)])
        self.assertEqual(json.dumps(rj(self.child, '專案檔', 'story.json'), ensure_ascii=False), before)   # 只回結果、不寫檔
        self.assertNotIn('ad1', r['captions'])
        self.assertEqual([q['text'] for q in r['captions'][b['id']]], ['過換機位', '短句'])          # 對調後前半句不相鄰＝各自成句
        self.assertEqual([q['text'] for q in r['captions'][a['id']]], ['第一句話', '這句跨'])
        q = r['captions'][b['id']][1]; self.assertEqual((q['t0'], q['t1']), (4.65, 5.5))            # wide 偏移 0.5：錄音機 4.15 起（素材秒不看速度）；2 倍速下只有 0.35 秒＝延到這段結尾，不伸進對調過來的 a
        self.assertEqual(r['settings']['style'], {'preset': 'bold', 'pos': 'bottom', 'size': 0.9})  # 改過的樣式不動
        self.assertEqual((r['style_kept'], r['settings']['enabled']), (True, True))
        self.assertEqual(r['settings']['source'], 'both')                                           # 有自己打的字幕：兩種都顯示
        os.remove(os.path.join(self.child, '專案檔', 'settings.json'))
        r = last(core('new_project.py', '--family-captions', '--project', self.child))               # 沒改過樣式＝帶訪談的；沒給故事＝讀 story.json
        self.assertEqual((r['settings']['style']['preset'], r['settings']['source'], r['stat']['lines'], r['style_kept']), ('yellow', 'auto', 8, False))
        x = core('new_project.py', '--family-captions', '--project', self.root, ok=False)
        self.assertEqual(x.returncode, 1); self.assertIn('error', last(x))
        shutil.move(os.path.join(self.root, 'captions', 'captions_cues.json'), os.path.join(self.tmp, 'cues.bak'))
        try:
            x = core('new_project.py', '--family-captions', '--project', self.child, ok=False)
            self.assertIn('訪談還沒有字幕', last(x)['error'])
        finally: shutil.move(os.path.join(self.tmp, 'cues.bak'), os.path.join(self.root, 'captions', 'captions_cues.json'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
