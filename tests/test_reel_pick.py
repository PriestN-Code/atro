# -*- coding: utf-8 -*-
"""F3 金句 Reel：訪談逐字稿挑句子 → 直式子專案（common.family_create(picks=…)）。
夾具＝test_family 的訪談母專案，換上：有 src_s 的剪輯清單（中間剪掉 1 秒）、兩位講者的逐字稿、改過字的字幕、右聲道是雜訊的主混音（對得出位置）。
  1. CLI 挑三句不相鄰的話（跨講者）：1080×1920／30、三段、入出點（錄音機秒、影格格線）、時間軸長度、短片字幕的字與時間、母專案沒被改內容
  2. 出片：每一段的聲音在主混音上的位置差 < 1 毫秒（只有畫面收來源格線）
  3. 一句跨鏡頭：切成兩段、聲音連續、字不掉；段落邊緣的短鏡頭併進隔壁
  4. 有正片（橫式、整條）時預設從正片取、字幕帶正片修過的；整條直式與金句 Reel 不算正片；--from talk 可改；正片剪掉的句子會回報
  5. 範圍合併、臉部中心、挑不到東西時什麼都不建
執行：~/venvs/editdesk/bin/python -I tests/test_reel_pick.py（要 ffmpeg、numpy、Pillow）"""
import json, os, shutil, subprocess, sys, tempfile, unittest, wave

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'core'))
import common as C
from test_family import HAS, core, last, make_media, make_parent, rj, sh, tree, wj
if HAS:
    import numpy as np
    from test_family import FF

SR = 48000


def words(who, a, b, text):
    d = (b - a) / len(text)
    return {'s': a, 'e': b, 't': text, 'speaker': who, 'w': [[round(a + i * d, 3), round(a + (i + 1) * d, 3), ch] for i, ch in enumerate(text)]}


S1 = words('甲', 1.0, 2.6, '我們一開始很掙扎')
UM = words('乙', 2.8, 3.1, '嗯')
S2 = words('乙', 3.5, 4.8, '後來想通了')
S3 = words('乙', 7.0, 8.9, '這一句跨過鏡頭切點')
S4 = words('甲', 9.2, 9.9, '謝謝大家')


def picks(*segs): return [[a, b, s['speaker']] for s in segs for a, b, _ in s['w']]


def clip(i, cam, off, r0, r1, who=None):
    return {'id': i, 'source': cam, 'in_s': round(r0 + off, 4), 'src_s': r0, 'frames': int(round((r1 - r0) * 30)), 'camera': who or 'wide', 'speaker': who}


def build_parent(d, media):
    make_parent(d, media)
    wj({'version': 1, 'start_s': 0.0, 'clips': [clip(1, 'camA.mp4', 1.0, 0.5, 3.0, '甲'), clip(2, 'wide.mp4', 0.5, 3.0, 5.0), clip(3, 'camB.mp4', 0.75, 6.0, 8.0, '乙'), clip(4, 'camA.mp4', 1.0, 8.0, 10.5, '甲')]},
       d, 'speaker_switch', 'cutlist_final.json')
    wj([S1, S4], d, 'talk', 'transcript_甲.json'); wj([UM, S2, S3], d, 'talk', 'transcript_乙.json')
    cue = lambda s, text: {'who': [s['speaker']], 'lines': [text], 'wk': [[a, b, ch] for (a, b, _), ch in zip(s['w'], text)]}
    wj([cue(S1, '我們一開始很糾結'), cue(UM, '嗯'), cue(S2, '後來想通了'), cue(S3, '這一句跨過鏡頭切點'), cue(S4, '謝謝大家')], d, 'captions', 'captions_cues.json')   # 第一句改過字


def noisy_media(d):
    make_media(d)
    x = (np.random.RandomState(7).standard_normal(12 * SR) * 3000).astype(np.int16)
    with wave.open(os.path.join(d, 'REC.wav'), 'wb') as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(np.stack([np.zeros_like(x), x], 1).tobytes())
    return x.astype(float)


def story(p): return rj(p, '專案檔', 'story.json')['story']
def caps(s): return ''.join(c['text'] for c in s.get('captions_auto') or [])


@unittest.skipUnless(HAS, '需要 ffmpeg、numpy、Pillow')
class ReelPick(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = os.path.realpath(tempfile.mkdtemp(prefix='reelpick_'))
        cls.media = os.path.join(cls.tmp, '素材'); cls.rec = noisy_media(cls.media)
        cls.root = os.path.join(cls.tmp, '20261204_挑句訪談'); build_parent(cls.root, cls.media)
        cls.before = tree(cls.root)
        req = os.path.join(cls.tmp, 'picks.json'); wj({'words': picks(S4, S1, S2)}, req)               # 順序亂給：照錄音時間排
        cls.res = last(core('new_project.py', '--family-create', '--project', cls.root, '--picks', req, '--name', '金句'))
        cls.child = os.path.normpath(cls.res['project'])

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_1_three_sentences(self):
        pj = rj(self.child, 'project.json'); o = pj['output']
        self.assertEqual((o['width'], o['height'], o['fps_num'], o.get('fps_den', 1)), (1080, 1920, 30, 1))
        self.assertEqual((self.res['from'], self.res['clips'], self.res['skipped']), ('talk', 3, 0))
        self.assertEqual(pj['parent']['range'], [[0.88, 2.8], [3.38, 5.0], [9.08, 10.1]])
        st = story(self.child)
        self.assertEqual([s['source'] for s in st], ['camA.mp4', 'wide.mp4', 'camA.mp4'])              # 機位＝訪談切換結果
        for s, (a, n) in zip(st, [(1.88, 58), (3.88, 49), (10.08, 31)]):                               # 素材秒＝錄音機秒＋偏移；長度＝整數格
            self.assertAlmostEqual(s['in_s'], a, delta=6e-4); self.assertAlmostEqual(s['out_s'] - s['in_s'], n / 30, delta=2e-4)
        self.assertAlmostEqual(rj(self.child, '專案檔', 'story.json')['total_s'], 138 / 30, delta=2e-3)
        self.assertEqual([c['frames'] for c in rj(self.child, 'cutlist.json')['clips']], [58, 49, 31])
        self.assertEqual([caps(s) for s in st], ['我們一開始很糾結', '後來想通了', '謝謝大家'])               # 改過的字；沒挑的「嗯」不放
        for s, sent, off in zip(st, (S1, S2, S4), (1.0, 0.5, 1.0)):
            c = s['captions_auto']
            self.assertAlmostEqual(c[0]['t0'], sent['s'] + off, delta=2e-3); self.assertAlmostEqual(c[-1]['t1'], sent['e'] + off, delta=0.36)
            self.assertTrue(all(s['in_s'] <= x['t0'] < x['t1'] <= s['out_s'] + 1e-3 and len(x['text']) <= 14 for x in c), c)
        self.assertEqual(rj(self.child, '專案檔', 'settings.json')['captions']['source'], 'auto')
        d = last(core('reel_data.py', '--project', self.child, '--no-thumbs'))
        self.assertEqual((len(d['story']), d['settings']['captions']['source']), (3, 'auto'))
        req = os.path.join(self.tmp, 'v.json'); wj({'op': 'validate', 'story': d['story']}, req)
        self.assertTrue(last(core('reel_edit.py', '--project', self.child, '--file', req))['ok'])
        now = tree(self.root)
        changed = {k for k, v in self.before.items() if now.get(k) != v}
        self.assertEqual(changed, {'project.json'})                                                    # 母專案只多 family

    def test_2_audio_matches_main_mix(self):
        wj(dict(rj(self.child, '專案檔', 'settings.json'), audio={'loudnorm': False}), self.child, '專案檔', 'settings.json')
        self.assertTrue(last(core('reel_render.py', '--project', self.child, env={'EDITDESK_REEL_ENC': 'cpu'}))['ok'])
        mp4 = [f for f in os.listdir(os.path.join(self.child, 'exports')) if f.endswith('_reel.mp4')][0]
        raw = subprocess.run([FF, '-v', 'error', '-i', os.path.join(self.child, 'exports', mp4), '-map', '0:a:0', '-ac', '1', '-ar', str(SR), '-f', 's16le', '-'], capture_output=True, check=True).stdout
        out = np.frombuffer(raw, np.int16).astype(float)
        at = 0
        for rec, n in ((0.88, 58), (3.38, 49), (9.08, 31)):
            i, L, pad = at * SR // 30 + SR // 5, SR // 2, SR // 20                                         # 每段中間取半秒，在主混音上 ±50 ms 找
            x = out[i:i + L]; j = int(round(rec * SR)) + SR // 5
            ref = self.rec[j - pad:j + L + pad]
            lag = int(np.argmax(np.correlate(ref, x, 'valid'))) - pad
            self.assertLess(abs(lag) / SR, 0.001, '段 %.2f 差 %.2f ms' % (rec, lag / SR * 1000))
            at += n

    def test_3_across_cameras(self):
        r = C.family_create(self.root, name='跨鏡', source='talk', picks=picks(S3))
        try:
            st = story(r['project'])
            self.assertEqual([s['source'] for s in st], ['camB.mp4', 'camA.mp4'])
            a, b = st
            self.assertAlmostEqual(a['in_s'] - 0.75, 6.88, delta=6e-4)
            self.assertAlmostEqual((b['in_s'] - 1.0) - (a['out_s'] - 0.75), 0, delta=6e-4)               # 錄音機時間接著
            for s in st: self.assertAlmostEqual((s['out_s'] - s['in_s']) * 30, round((s['out_s'] - s['in_s']) * 30), delta=0.02)
            self.assertEqual(caps(a) + caps(b), '這一句跨過鏡頭切點')
        finally: shutil.rmtree(r['project'])
        seg = lambda k, r0, r1: {'r0': r0, 'r1': r1, 'in0': r0 + k, 'item': {'speed': 1}}
        P = C.pick_pieces([{'lo': 1.9, 'hi': 4.0}], [seg(0, 0, 2.0), seg(1, 2.0, 3.8), seg(2, 3.8, 9)], 30)
        self.assertEqual([(round(p['x'], 3), round(p['y'], 3), p['seg']['in0'] - p['seg']['r0']) for p in P], [(1.9, 4.0, 1)])

    def test_4_main_cut_source(self):
        whole = C.family_create(self.root, name='整條直式', source='talk', size=(1080, 1920))
        main = C.family_create(self.root, source='talk')                                               # 正片：整條、照訪談（橫式）
        made = [whole, main]
        try:
            self.assertEqual({m['folder']: m['main'] for m in C.family_list(self.root)['members']}, {'金句': False, '整條直式': False, '正片': True})
            self.assertEqual(C.family_main_cut(self.root), '正片')
            sf = os.path.join(main['project'], '專案檔', 'story.json'); doc = rj(sf)
            first = doc['story'][0]                                                                    # camA r0.5～3.0＝素材 1.5～4.0
            first['captions_auto'] = [{'t0': 2.0, 't1': 3.6, 'text': '正片修過的第一句'}]
            doc['story'] = [first, doc['story'][1], doc['story'][3]]                                   # 正片剪掉 camB 那段
            doc['story'].insert(0, {'id': 's9', 'media': first['media'], 'source': 'camA.mp4', 'in_s': 2.0, 'out_s': 2.5, 'speed': 1, 'crop': {'cx': .5, 'cy': .5, 'zoom': 1}})   # 片頭重播同一段
            wj(doc, sf)
            r = C.family_create(self.root, name='從正片', picks=picks(S1, words('乙', 6.4, 6.9, '剪掉了'))); made.append(r)
            self.assertEqual((r['from'], r['skipped'], r['clips']), ('正片', 1, 1))
            self.assertEqual(caps(story(r['project'])[0]), '正片修過的第一句')
            t = C.family_create(self.root, name='改從訪談', source='talk', picks=picks(S1)); made.append(t)
            self.assertEqual((t['from'], caps(story(t['project'])[0])), ('talk', '我們一開始很糾結'))
        finally:
            for x in made: shutil.rmtree(x['project'], ignore_errors=True)

    def test_5_spans_faces_errors(self):
        W = [(a, b, t, s['speaker']) for s in (S1, UM, S2) for a, b, t in s['w']]
        self.assertEqual(len(C.pick_spans(picks(S1, UM, S2), W)), 1)                                   # 連著挑＝一段
        self.assertEqual(len(C.pick_spans(picks(S1, S2), W)), 2)                                       # 中間有沒挑的話＝分開
        face = lambda cx, w: {'box': [cx - w / 2, 0.3, cx + w / 2, 0.3 + w], 'score': 0.9}
        self.assertAlmostEqual(C.face_center_x([face(0.25, 0.2), face(0.26, 0.2), face(0.8, 0.08)]), 0.255, delta=0.002)
        self.assertIsNone(C.face_center_x([]))
        # 母字幕的詞接起來＝整行（「D」「NA」是 DNA）：不能再補空格；逐字稿的英文詞照樣補
        W2 = [(1.0, 1.4, 'D', '甲'), (1.4, 1.9, 'NA', '甲')]
        piece = [{'x': 1.0, 'y': 1.9, 'span': 0, 'seg': {'item': {}}}]
        for rows, want in (([('甲', [w[:3] for w in W2])], 'DNA'), ([], 'D NA')):
            st = [{'in_s': 11.0, 'out_s': 11.9}]; C._pick_captions(piece, st, [(1.0, 1.9, '甲')], rows, W2, 'zh')
            self.assertEqual(caps(st[0]), want)
        before = tree(self.root)
        self.assertRaises(C.FamilyError, C.family_create, self.root, picks=[])
        self.assertRaises(C.FamilyError, C.family_create, self.root, source='talk', picks=[[5.2, 5.6, '甲']])    # 整段在剪掉的地方
        self.assertEqual(tree(self.root), before)


if __name__ == '__main__':
    unittest.main(verbosity=2)
