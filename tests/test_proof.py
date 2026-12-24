"""逐字稿外包校對（proof1，計畫 內部計畫文件 §7.1 T1～T17）。
python -I -X utf8 tests/test_proof.py
合成訪談夾具：兩位講者、單字詞、句尾標點藏在詞尾、音量包絡照詞產生；T5／T6／T12／T15 跑真的 core/caption_build.py。"""
import json, os, random, re, shutil, subprocess, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE = os.path.join(ROOT, 'core')
sys.path.insert(0, CORE)
import caption_proof as P

SENTS = [('小安', '我們那時候在做品排的設計。'), ('阿哲', '對。'), ('小安', '其實時間很趕因該要早一點開始。'), ('阿哲', '這個企化後來沒有過。'),
         ('小安', '他說那個叫賽爾維亞的地方，'), ('小安', '然後其實我們那個時候就是想要重新定位。'), ('阿哲', '我覺得重點不在於誰對誰錯。'),
         ('小安', '而是我們怎麼看待這個問題。'), ('阿哲', '你剛剛說的那個例子很有意思，'), ('阿哲', '不過我想補充一下背景。'),
         ('小安', '之前也有類似的狀況那時候大家的反應完全不一樣。'), ('阿哲', '所以說到底還是要看資料怎麼講。'), ('小安', '我們不能只憑感覺。'),
         ('阿哲', '現場的氣氛也很重要觀眾的感受是真的。'), ('小安', '好那我們今天就先聊到這裡。')]


def words_of(sents, t0=1.0, cw=0.22, gap=0.7, shift=0.0):
    """→ {講者: [段]}；段＝{s, e, t, w:[[起, 迄, 字]]}，句尾標點藏在最後一個字（同 ASR）。"""
    T = {}; t = t0
    for who, s in sents:
        chars = re.findall(r'[^，。、？！]', s); tail = s[len(''.join(chars)):] if False else ''
        ws = []
        for k, ch in enumerate(chars):
            ws.append([round(t + shift, 3), round(t + cw - 0.02 + shift, 3), ch]); t += cw
        m = re.search(r'[，。、？！]+$', s)
        if m and ws: ws[-1][2] += m.group(0)
        T.setdefault(who, []).append({'s': ws[0][0], 'e': ws[-1][1], 't': ''.join(w[2] for w in ws), 'w': ws})
        t += gap
    return T, t


def make_proj(d, sents=SENTS, cuts=None, captions=None):
    os.makedirs(os.path.join(d, 'talk'), exist_ok=True); os.makedirs(os.path.join(d, 'captions'), exist_ok=True)
    T, end = words_of(sents)
    spk = sorted(T)
    json.dump({'podcast': {'speakers': [{'name': n} for n in ['小安', '阿哲']], 'start_s': 0.0}, 'output': {'width': 1920, 'height': 1080, 'fps_num': 30000, 'fps_den': 1001},
               'captions': dict({'s2t': False}, **(captions or {}))}, open(os.path.join(d, 'project.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    for who, segs in T.items():
        json.dump(segs, open(os.path.join(d, 'talk', 'transcript_%s.json' % who), 'w', encoding='utf-8'), ensure_ascii=False)
    n = int((end + 2) / 0.02); lv = [-60.0] * n; per = {w: [-60.0] * n for w in T}
    for who, segs in T.items():
        for g in segs:
            for a, b, _ in g['w']:
                for i in range(int(a / 0.02), min(n, int(b / 0.02) + 1)): lv[i] = -20.0; per[who][i] = -20.0
    json.dump(lv, open(os.path.join(d, 'talk', 'lv_main.json'), 'w'))
    for who in T: json.dump(per[who], open(os.path.join(d, 'talk', 'lv_%s.json' % who), 'w'))
    json.dump(cuts or [], open(os.path.join(d, 'talk', 'cut_plan.json'), 'w'))
    return T


def build(d):
    r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(CORE, 'caption_build.py'), '--project', d, '--srt', '--timeline'], capture_output=True, text=True, encoding='utf-8')
    assert r.returncode == 0 and 'SRT' in r.stdout, r.stdout + r.stderr
    return json.load(open(os.path.join(d, 'captions', 'captions_cues.json'), encoding='utf-8'))


def srt_blocks(path):
    raw = open(path, 'rb').read()
    return raw, [b for b in re.split(r'\r?\n\r?\n', raw.decode('utf-8-sig').strip()) if b.strip()]


def rewrite(blocks, fn):
    """blocks＝SRT 區塊字串；fn(編號, 時間行, 文字行們) → 新區塊（None＝刪掉）。回整份 SRT 文字。"""
    out = []
    for b in blocks:
        L = b.splitlines(); r = fn(L[0], L[1], L[2:])
        if r is not None: out.append(r)
    return '\n\n'.join(out) + '\n'


def blk(i, tc, lines): return '%s\n%s\n%s' % (i, tc, '\n'.join(lines))


def transcript(d, who): return json.load(open(os.path.join(d, 'talk', 'transcript_%s.json' % who), encoding='utf-8'))


def times(d): return {w: [[x[0], x[1]] for g in transcript(d, w) for x in g['w']] for w in ('小安', '阿哲')}


def srt_text(d): return [b.splitlines()[2:] for b in srt_blocks(os.path.join(d, 'captions', 'captions.srt'))[1]]


def set_words(d, who, rep):
    """模擬作者匯出後在 App 裡自己改字：連續的單字詞拼起來等於 old 的，逐字換成 new（同長度）。"""
    p = os.path.join(d, 'talk', 'transcript_%s.json' % who); T = json.load(open(p, encoding='utf-8'))
    W = [x for g in T for x in g['w']]
    core = lambda t: re.sub(r'[，。、？！]', '', t)
    for old, new in rep.items():
        for i in range(len(W) - len(old) + 1):
            if ''.join(core(W[i + k][2]) for k in range(len(old))) == old:
                for k in range(len(old)): W[i + k][2] = new[k] + W[i + k][2][len(core(W[i + k][2])):]
    for g in T: g['t'] = ''.join(x[2] for x in g['w'])
    json.dump(T, open(p, 'w', encoding='utf-8'), ensure_ascii=False)


class Proof(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='proof_'); make_proj(self.d); build(self.d)

    def tearDown(self): shutil.rmtree(self.d, ignore_errors=True)

    def export(self, **kw):
        r = P.export(self.d, **kw); self.assertTrue(r.get('ok'), r); return r

    def analyze(self, text, enc='utf-8-sig', **kw):
        f = os.path.join(self.d, 'back.srt'); open(f, 'wb').write(text.encode(enc) if isinstance(text, str) else text)
        r = P.analyze(self.d, f, **kw); self.assertTrue(r.get('ok'), r); return r

    def sent(self, r): return srt_blocks(r['give'])[1]

    def by(self, r, st=None, kind=None): return [x for x in r['items'] if (st is None or x['st'] == st) and (kind is None or x['kind'] == kind)]

    def apply_all(self, r, only=None):
        picks = [{'k': x['k'], 'take': 'ext'} for x in r['items'] if (x['chk'] if only is None else only(x))]
        a = P.apply(self.d, {'batch': r['batch'], 'picks': picks}); self.assertTrue(a.get('ok'), a); return a

    # T1 原樣匯入（BOM＋CRLF）＝0 筆
    def test_t1_roundtrip(self):
        r = self.export(); raw, bl = srt_blocks(r['give'])
        self.assertTrue(raw.startswith(b'\xef\xbb\xbf')); self.assertIn(b'\r\n', raw); self.assertNotIn(b'\n', raw.replace(b'\r\n', b''))
        self.assertTrue(os.path.exists(os.path.join(os.path.dirname(r['give']), P.readme_name('zh-TW'))))
        a = self.analyze(raw, enc=None)
        self.assertEqual([x for x in a['items'] if x['kind'] not in ('note',)], []); self.assertEqual(a['sum']['tc'], 0)

    # C7（subrest）：外包直接改 SRT 傳回、這個專案沒有任何匯出批次＝用目前字幕當基準，不再回「找不到匯出紀錄」
    def test_c7_no_batch_srt(self):
        r = self.export(); bl = self.sent(r); shutil.rmtree(os.path.join(self.d, 'captions', 'proof'))
        self.assertEqual(P.batches(self.d), [])
        def f(i, tc, L): return blk(i, tc, [''.join(L).replace('品排', '品牌')])
        a = self.analyze(rewrite(bl, f)); ok = self.by(a, 'ok'); self.assertEqual(len(ok), 1, a['items']); self.assertTrue(a['batch'].endswith('i'))
        self.assertEqual(len(P.batches(self.d)), 1); self.apply_all(a)
        self.assertEqual(P.analyze(self.d, r['give'], batch=None).get('ok'), True)

    # T2 30 個錯字（這裡用夾具能放的數量）全抓、全可直接套；套完詞時間不變、詞尾藏的標點還在
    def test_t2_typos(self):
        r = self.export(); bl = self.sent(r); t0 = times(self.d)
        fix = {'品排': '品牌', '因該': '應該', '企化': '企劃', '賽爾維亞': '塞爾維亞', '看待': '看代', '背景': '背境', '狀況': '狀態', '資料': '資訊', '感覺': '感受'}
        def f(i, tc, L):
            s = ''.join(L)
            for k, v in fix.items(): s = s.replace(k, v)
            return blk(i, tc, [s])
        a = self.analyze(rewrite(bl, f))
        ok = self.by(a, 'ok'); self.assertEqual(len(ok), len(fix), a['items']); self.assertTrue(all(x['chk'] for x in ok))
        self.apply_all(a); self.assertEqual(times(self.d), t0)
        allw = ''.join(x[2] for w in ('小安', '阿哲') for g in transcript(self.d, w) for x in g['w'])
        for v in fix.values(): self.assertIn(v, allw)
        self.assertIn('品牌的設計。', allw); self.assertIn('應該要早一點開始。', allw)   # 句尾標點還在

    # T3 合併兩條、拆一條：不產生假修正；同區塊錯字照抓
    def test_t3_merge_split(self):
        r = self.export(); bl = self.sent(r)
        L = [b.splitlines() for b in bl]
        out = [blk(L[0][0], L[0][1], [''.join(L[0][2:]) + ''.join(L[1][2:])])]          # 1+2 併
        s3 = ''.join(L[2][2:]).replace('因該', '應該'); out.append(blk(L[2][0], L[2][1], [s3[:5]])); out.append(blk('99', L[2][1], [s3[5:]]))   # 3 拆兩條＋改字
        out += [blk(x[0], x[1], x[2:]) for x in L[3:]]
        a = self.analyze('\n\n'.join(out) + '\n')
        it = [x for x in a['items'] if x['kind'] != 'note']; self.assertEqual(len(it), 1, it); self.assertEqual((it[0]['O'], it[0]['E']), ('因', '應'))

    # T4 時間碼平移、重新編號、刪掉編號行 → 同 T2；摘要有動了時間碼的數字
    def test_t4_timecodes(self):
        r = self.export(); bl = self.sent(r)
        def sh(tc, d):
            def one(x):
                h, m, s = x.strip().split(':'); s, ms = s.split(','); t = int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000 + d
                return '%02d:%02d:%02d,%03d' % (t // 3600, t % 3600 // 60, t % 60, round(t * 1000) % 1000)
            a, b = tc.split('-->'); return one(a) + ' --> ' + one(b)
        txt = rewrite(bl, lambda i, tc, L: '%s\n%s' % (sh(tc, 1.5), ''.join(L).replace('品排', '品牌')))   # 沒有編號行
        a = self.analyze(txt)
        it = [x for x in a['items'] if x['kind'] != 'note']; self.assertEqual([(x['O'], x['E'], x['st']) for x in it], [('排', '牌', 'ok')]); self.assertEqual(a['sum']['tc'], len(bl))

    # T5 匯出後 Atro 剪掉一段：那段的修正照套進母版、輸出 SRT 沒有那段、恢復後是改好的字
    def test_t5_cut_after_export(self):
        r = self.export(); bl = self.sent(r)
        T = transcript(self.d, '阿哲'); g = next(x for x in T if x['t'].startswith('這個企化'))
        json.dump([{'src_a': g['s'] - 0.1, 'src_b': g['e'] + 0.1}], open(os.path.join(self.d, 'talk', 'cut_plan.json'), 'w')); build(self.d)
        self.assertFalse(any('企' in ''.join(x) for x in srt_text(self.d)))
        a = self.analyze(rewrite(bl, lambda i, tc, L: blk(i, tc, [''.join(L).replace('企化', '企劃')])))
        it = self.by(a, 'ok'); self.assertEqual(len(it), 1); self.assertTrue(it[0]['cut']); self.assertEqual(a['sum']['cut'], 1)
        self.apply_all(a)
        self.assertFalse(any('企' in ''.join(x) for x in srt_text(self.d)))
        json.dump([], open(os.path.join(self.d, 'talk', 'cut_plan.json'), 'w')); build(self.d)
        self.assertTrue(any('這個企劃後來沒有過' in ''.join(x) for x in srt_text(self.d)))

    # T6 匯出後改斷句（手動斷開＋合併）＋手動拖字幕時間：修正全套到、手動斷點與時間還在
    def test_t6_breaks_timing(self):
        r = self.export(); bl = self.sent(r)
        T = transcript(self.d, '小安'); g = next(x for x in T if x['t'].startswith('其實時間'))
        w = g['w'][4]                                    # 「很趕」前面斷開
        g2 = next(x for x in transcript(self.d, '小安') if x['t'].startswith('之前'))
        brk = [{'r': w[0], 'who': '小安', 'action': 'split'}]
        tim = [{'who': '小安', 'ws': g2['w'][0][0], 'r0': g2['w'][0][0] - 0.3}]
        json.dump(brk, open(os.path.join(self.d, 'captions', 'breaks.json'), 'w')); json.dump(tim, open(os.path.join(self.d, 'captions', 'timing.json'), 'w')); build(self.d)
        a = self.analyze(rewrite(bl, lambda i, tc, L: blk(i, tc, [''.join(L).replace('因該', '應該').replace('狀況', '狀態')])))
        self.assertEqual(len(self.by(a, 'ok')), 2); self.apply_all(a)
        cues = json.load(open(os.path.join(self.d, 'captions', 'captions_cues.json'), encoding='utf-8'))
        self.assertTrue(any(''.join(c['lines']) == '很趕應該要早一點開始' for c in cues), [c['lines'] for c in cues])
        c2 = next(c for c in cues if ''.join(c['lines']).startswith('之前')); self.assertTrue(c2.get('tm'))
        self.assertTrue(any('類似的狀態' in ''.join(c['lines']) for c in cues))
        self.assertEqual(json.load(open(os.path.join(self.d, 'captions', 'breaks.json'))), brk); self.assertEqual(json.load(open(os.path.join(self.d, 'captions', 'timing.json'))), tim)

    # R6：外包刪掉某條的第一個字，那條有手動時間／手動斷點 → 移到下一個詞，字幕仍是手動的；復原換回
    def test_r6_first_word(self):
        g = next(x for x in transcript(self.d, '小安') if x['t'].startswith('之前'))
        tim = [{'who': '小安', 'ws': g['w'][0][0], 'r0': round(g['w'][0][0] - 0.3, 3)}]; brk = [{'r': g['w'][0][0], 'who': '小安', 'action': 'split'}]
        json.dump(tim, open(os.path.join(self.d, 'captions', 'timing.json'), 'w')); json.dump(brk, open(os.path.join(self.d, 'captions', 'breaks.json'), 'w')); build(self.d)
        r = self.export(); bl = self.sent(r)
        a = self.analyze(rewrite(bl, lambda i, tc, L: blk(i, tc, [''.join(L)[1:] if ''.join(L).startswith('之前') else ''.join(L)])))
        self.assertEqual([(x['O'], x['E'], x['kind'], x['chk']) for x in a['items'] if x['kind'] != 'note'], [('之', '', 'minor', True)])
        self.apply_all(a)
        cues = json.load(open(os.path.join(self.d, 'captions', 'captions_cues.json'), encoding='utf-8'))
        c = next(c for c in cues if ''.join(c['lines']).startswith('前')); self.assertTrue(c.get('tm'))
        self.assertAlmostEqual(json.load(open(os.path.join(self.d, 'captions', 'timing.json')))[0]['ws'], g['w'][1][0], 3)
        self.assertAlmostEqual(json.load(open(os.path.join(self.d, 'captions', 'breaks.json')))[0]['r'], g['w'][1][0], 3)
        P.undo(self.d)
        self.assertEqual(json.load(open(os.path.join(self.d, 'captions', 'timing.json'))), tim); self.assertEqual(json.load(open(os.path.join(self.d, 'captions', 'breaks.json'))), brk)

    # T7 衝突：同一個詞作者跟外包改成不同字 → 衝突不自動套；另一個兩邊改一樣 → 已經一樣
    def test_t7_conflict(self):
        r = self.export(); bl = self.sent(r)
        set_words(self.d, '阿哲', {'企化': '企畫'}); set_words(self.d, '小安', {'品排': '品牌'}); build(self.d)
        a = self.analyze(rewrite(bl, lambda i, tc, L: blk(i, tc, [''.join(L).replace('企化', '企劃').replace('品排', '品牌')])))
        c = self.by(a, 'conflict'); s = self.by(a, 'same')
        self.assertEqual([(x['O'], x['E'], x['C'], x['chk']) for x in c], [('化', '劃', '畫', False)]); self.assertEqual(len(s), 1)

    # T8 外包刪整條、重寫大半 → 待確認、不勾
    def test_t8_gone_major(self):
        r = self.export(); bl = self.sent(r)
        def f(i, tc, L):
            s = ''.join(L)
            if s == '對': return None
            if s.startswith('然後其實'): return blk(i, tc, ['然後想要重新定位'])
            return blk(i, tc, L)
        a = self.analyze(rewrite(bl, f))
        g = self.by(a, kind='gone'); m = self.by(a, kind='major')
        self.assertEqual(len(g), 1); self.assertEqual(len(m), 1); self.assertFalse(g[0]['chk'] or m[0]['chk'])

    # T9 外包加逗號句號、中英文之間加空格 → 0 筆
    def test_t9_punct_space(self):
        r = self.export(); bl = self.sent(r)
        a = self.analyze(rewrite(bl, lambda i, tc, L: blk(i, tc, [' '.join(L[0][k:k + 3] for k in range(0, len(L[0]), 3)) + '。'])))
        self.assertEqual([x for x in a['items'] if x['kind'] != 'note'], [])

    # T10 編碼：UTF-16、Big5 讀得進來；亂碼檔白話錯誤；存檔掉字（多了 ?）警告、那幾筆不勾
    def test_t10_encodings(self):
        r = self.export(); bl = self.sent(r); txt = rewrite(bl, lambda i, tc, L: blk(i, tc, [''.join(L).replace('品排', '品牌')]))
        for enc in ('utf-16', 'cp950'):
            a = self.analyze(txt, enc=enc); self.assertEqual([(x['O'], x['E']) for x in self.by(a, 'ok')], [('排', '牌')], enc)
        f = os.path.join(self.d, 'junk.srt'); open(f, 'wb').write(bytes(random.Random(1).randrange(128, 256) for _ in range(3000)))
        e = P.analyze(self.d, f); self.assertFalse(e.get('ok')); self.assertIn(e.get('error'), ('enc', 'lowsim')); self.assertTrue(e.get('msg'))
        lost = rewrite(bl, lambda i, tc, L: blk(i, tc, [''.join(L).replace('賽爾維亞', '賽爾維?')]))
        a = self.analyze(lost); x = self.by(a, kind='enc'); self.assertEqual(len(x), 1); self.assertFalse(x[0]['chk']); self.assertTrue(a['sum']['enc'])

    # T11 匯出後重跑逐字稿（詞時間全部偏 0.3 秒、部分切詞不同）→ 走前後文備援；沒有任何一筆套錯位置
    def test_t11_retranscribed(self):
        r = self.export(); bl = self.sent(r)
        T, _ = words_of(SENTS, shift=0.3)
        for who, segs in T.items():
            for g in segs:                               # 部分切詞不同：每段前兩個字併成一個詞
                if len(g['w']) > 3: g['w'][0:2] = [[g['w'][0][0], g['w'][1][1], g['w'][0][2] + g['w'][1][2]]]
            json.dump(segs, open(os.path.join(self.d, 'talk', 'transcript_%s.json' % who), 'w', encoding='utf-8'), ensure_ascii=False)
        build(self.d)
        a = self.analyze(rewrite(bl, lambda i, tc, L: blk(i, tc, ['嗯' if ''.join(L) == '對' else ''.join(L).replace('品排', '品牌')])))
        for x in a['items']:
            if x['kind'] == 'note': continue
            self.assertTrue(x['fb'] or x['st'] == 'lost', x)
        self.apply_all(a, only=lambda x: x['st'] == 'ok')
        allw = ''.join(x[2] for w in ('小安', '阿哲') for g in transcript(self.d, w) for x in g['w'])
        self.assertIn('品牌的設計', allw)
        self.assertEqual(allw.count('嗯'), sum(1 for x in a['items'] if x['st'] == 'ok' and x['E'].endswith('嗯')))
        for s in ('誰對誰錯',): self.assertIn(s, allw)       # 句中的「對」沒被套錯

    # T12 套用 → 復原：逐字稿檔案跟套用前逐位元相同
    def test_t12_undo(self):
        r = self.export(); bl = self.sent(r)
        before = {w: open(os.path.join(self.d, 'talk', 'transcript_%s.json' % w), 'rb').read() for w in ('小安', '阿哲')}
        a = self.analyze(rewrite(bl, lambda i, tc, L: blk(i, tc, [''.join(L).replace('品排', '品牌').replace('企化', '企劃')])))
        self.apply_all(a); self.assertNotEqual(open(os.path.join(self.d, 'talk', 'transcript_小安.json'), 'rb').read(), before['小安'])
        u = P.undo(self.d); self.assertTrue(u.get('ok'), u)
        for w in before: self.assertEqual(open(os.path.join(self.d, 'talk', 'transcript_%s.json' % w), 'rb').read(), before[w], w)
        self.assertTrue(any('品排' in ''.join(x) for x in srt_text(self.d)))

    # T13 連續 20 條都是「對」，外包只改其中一條 → 套到正確那一條
    def test_t13_repeats(self):
        d = tempfile.mkdtemp(prefix='proof13_')
        try:
            S = [('小安', '開頭先講一句。')] + [('阿哲', '對。')] * 20 + [('小安', '結尾再講一句。')]
            make_proj(d, S, captions={'break_pause_s': 0.35}); build(d)
            r = P.export(d); bl = srt_blocks(r['give'])[1]; self.assertEqual(sum(1 for b in bl if b.splitlines()[2] == '對'), 20)
            k = [n for n, b in enumerate(bl) if b.splitlines()[2] == '對'][11]
            txt = '\n\n'.join(blk(*b.splitlines()[:2], ['嗯'] if n == k else b.splitlines()[2:]) for n, b in enumerate(bl)) + '\n'
            f = os.path.join(d, 'back.srt'); open(f, 'w', encoding='utf-8').write(txt)
            a = P.analyze(d, f); it = [x for x in a['items'] if x['kind'] != 'note']; self.assertEqual(len(it), 1)
            P.apply(d, {'batch': a['batch'], 'picks': [{'k': it[0]['k'], 'take': 'ext'}]})
            W = [g['w'][0][2] for g in json.load(open(os.path.join(d, 'talk', 'transcript_阿哲.json'), encoding='utf-8'))]
            self.assertEqual([n for n, w in enumerate(W) if w.startswith('嗯')], [11])
        finally: shutil.rmtree(d, ignore_errors=True)

    # T14 講者名前綴、Aegisub 標籤 → 自動拿掉
    def test_t14_prefix_tags(self):
        r = self.export(names=True); bl = self.sent(r)
        self.assertTrue(bl[0].splitlines()[2].startswith('[小安] '))
        a = self.analyze(rewrite(bl, lambda i, tc, L: blk(i, tc, ['{\\an8}<i>' + L[0] + '</i>'])))
        self.assertEqual([x for x in a['items'] if x['kind'] != 'note'], [])

    # 標記：?? 不確定、## 建議刪 → 不勾
    def test_marks(self):
        r = self.export(); bl = self.sent(r)
        def f(i, tc, L):
            s = ''.join(L)
            if '賽爾維亞' in s: return blk(i, tc, [s.replace('賽爾維亞', '塞爾維亞') + '??'])
            if s == '對': return blk(i, tc, [s + '##'])
            return blk(i, tc, L)
        a = self.analyze(rewrite(bl, f))
        u = [x for x in a['items'] if 'unsure' in x['flags']]; dl = [x for x in a['items'] if 'del' in x['flags']]
        self.assertEqual(len(u), 1); self.assertFalse(u[0]['chk']); self.assertEqual(u[0]['E'], '塞')
        self.assertEqual(len(dl), 1); self.assertEqual(dl[0]['kind'], 'note'); self.assertFalse(dl[0]['chk'])

    # 完整母版匯出：時間＝錄音機秒、含剪掉的
    def test_master_mode(self):
        T = transcript(self.d, '阿哲'); g = next(x for x in T if x['t'].startswith('這個企化'))
        json.dump([{'src_a': g['s'] - 0.1, 'src_b': g['e'] + 0.1}], open(os.path.join(self.d, 'talk', 'cut_plan.json'), 'w')); build(self.d)
        r1 = self.export(mode='cut'); r2 = self.export(mode='master')
        self.assertEqual(len(self.sent(r2)), len(self.sent(r1)) + 1); self.assertTrue(any('企化' in b for b in self.sent(r2)))

    # 同一份回傳檔重複匯入：套過的變「已經一樣」
    def test_reimport(self):
        r = self.export(); bl = self.sent(r); txt = rewrite(bl, lambda i, tc, L: blk(i, tc, [''.join(L).replace('品排', '品牌')]))
        a = self.analyze(txt); self.apply_all(a); build(self.d)
        b = self.analyze(txt); self.assertEqual([x['st'] for x in b['items'] if x['kind'] != 'note'], ['same'])

    # T15 任務指定組合：外包改錯字＋Atro 同時剪掉段落＋斷句改變＋外包動時間碼＋衝突（真的 caption_build）
    def test_t15_combo(self):
        r = self.export(); bl = self.sent(r)
        T = transcript(self.d, '阿哲'); g = next(x for x in T if x['t'].startswith('我覺得'))
        json.dump([{'src_a': g['s'] - 0.1, 'src_b': g['e'] + 0.1}], open(os.path.join(self.d, 'talk', 'cut_plan.json'), 'w'))   # 剪掉「我覺得重點不在於誰對誰錯」
        gk = next(x for x in transcript(self.d, '小安') if x['t'].startswith('之前'))
        json.dump([{'r': gk['w'][9][0], 'who': '小安', 'action': 'split'}], open(os.path.join(self.d, 'captions', 'breaks.json'), 'w'))   # 斷句改變
        set_words(self.d, '小安', {'看待': '觀看', '這裡': '這邊'}); build(self.d)    # 作者自己改了「看待」（外包也改同一個字＝衝突）；同一條另一處作者改「這裡」、外包改「今天」＝各自保留
        n0 = len(srt_text(self.d))
        def f(i, tc, L):
            s = ''.join(L).replace('品排', '品牌').replace('因該', '應該').replace('重點', '重典').replace('看待', '對待').replace('狀況', '狀態').replace('今天', '今日')
            return '%s\n%s\n%s' % (int(i) + 100, tc.replace('00:00:0', '00:00:1'), s)
        a = self.analyze(rewrite(bl, f))
        st = {x['O'] + '>' + x['E']: x['st'] for x in a['items'] if x['kind'] != 'note'}
        self.assertEqual(st, {'排>牌': 'ok', '因>應': 'ok', '點>典': 'ok', '看>對': 'conflict', '況>態': 'ok', '天>日': 'ok'}, st)
        conf = self.by(a, 'conflict'); self.assertEqual(len(conf), 1); self.assertFalse(conf[0]['chk'])
        self.assertGreater(a['sum']['tc'], 0); self.assertEqual(a['sum']['cut'], 1)
        res = self.apply_all(a)
        S = [''.join(x) for x in srt_text(self.d)]
        self.assertEqual(len(S), n0)                                        # 條數照新剪輯（套字不改條數）
        J = '|'.join(S)
        for w in ('品牌', '應該', '狀態', '觀看', '今日就先聊到這邊'): self.assertIn(w, J)   # 衝突保留作者的「觀看」；同條不同處兩邊都留
        for w in ('品排', '因該', '狀況', '重點', '重典', '誰對誰錯'): self.assertNotIn(w, J)   # 剪掉的段落不出現（字已改進母版）
        cues = json.load(open(os.path.join(self.d, 'captions', 'captions_cues.json'), encoding='utf-8'))
        self.assertTrue(any(''.join(c['lines']).startswith(gk['t'][9]) for c in cues))   # 手動斷點還在
        m = json.load(open(os.path.join(self.d, 'captions', 'captions_master.json'), encoding='utf-8'))
        self.assertTrue(any('重典' in ''.join(x['lines']) and x['cut'] == 'full' for x in m))
        self.assertEqual(res['cut'], 1)

    # 三方合併：同一批詞裡作者跟外包改的是不同字＝自動合併；重疊＝衝突
    def test_three(self):
        self.assertEqual(P._three('看待這個', '對待這個', '看待這款', 0, 1), '對待這款')
        self.assertIsNone(P._three('看待這個', '對待這個', '觀待這個', 0, 1))
        self.assertEqual(P._three('品排設計', '品排的設計', '產品排設計', 2, 2), '產品排的設計')
        self.assertIsNone(P._three('品排設計', '品排的設計', '品排呀設計', 2, 2))

    # 交棒字幕：exports 裡有 <專案名>_captions.srt 就跟著更新；沒有就不產
    def test_exports_update(self):
        nm = os.path.basename(self.d).split('_', 1)[-1]; ex = os.path.join(self.d, 'exports'); os.makedirs(ex)
        shutil.copyfile(os.path.join(self.d, 'captions', 'captions.srt'), os.path.join(ex, nm + '_captions.srt'))
        r = self.export(); bl = self.sent(r)
        a = self.analyze(rewrite(bl, lambda i, tc, L: blk(i, tc, [''.join(L).replace('品排', '品牌')])))
        res = self.apply_all(a); self.assertTrue(res['exports'])
        self.assertIn('品牌', open(os.path.join(ex, nm + '_captions.srt'), encoding='utf-8').read())
        self.assertFalse(any(f.endswith('.xml') or f.endswith('.fcpxml') for f in os.listdir(ex)))
        self.assertFalse(res['handoff_old'])
        os.makedirs(os.path.join(self.d, 'speaker_switch')); x = os.path.join(ex, nm + '.fcpxml'); open(x, 'w').write('<x/>'); os.utime(x, (1, 1))
        open(os.path.join(self.d, 'speaker_switch', 'cutlist_final.json'), 'w').write('{}'); self.assertTrue(P.handoff_old(self.d))   # 交棒之後又剪過


class Stress(unittest.TestCase):
    # T16 亂數壓力：200 組種子（純資料，不跑 caption_build）
    def test_t16_random(self):
        for seed in range(200):
            rnd = random.Random(seed)
            T, _ = words_of(SENTS)
            toks = sorted([(w, x) for w, segs in T.items() for g in segs for x in g['w']], key=lambda z: z[1][0])
            def strip(s): return re.sub(r'[，。、；：]', '', s)
            def group(sizes_rnd):                                 # 隨機斷句（同講者連續的詞分成幾條）
                cues, cur = [], []
                for w, x in toks:
                    if cur and (cur[-1][0] != w or sizes_rnd.random() < 0.15): cues.append(cur); cur = []
                    cur.append((w, x))
                cues.append(cur)
                return [{'i': n + 1, 'who': c[0][0], 'wk': [[x[0], x[1], strip(x[2])] for _, x in c]} for n, c in enumerate(cues)]
            base = group(random.Random(seed * 7 + 1))
            text = {(w, round(x[0] * 1000)): strip(x[2]) for w, x in toks}
            exp = dict(text)
            pool = '品牌應該企劃塞維亞重新定位資料感受'
            blocks = []
            for c in base:
                s = ''.join(t for _, _, t in c['wk']); new = list(s)
                for k in range(len(new)):
                    if rnd.random() < 0.05: new[k] = rnd.choice(pool)
                if ''.join(new) != s:
                    for (a, b, t), ch_new, ch_old in zip(c['wk'], new, s): exp[(c['who'], round(a * 1000))] = ch_new
                blocks.append({'text': ''.join(new), 'flags': [], 's': None, 'e': None})
            k = 0                                                 # 外包隨機合併拆行
            while k < len(blocks) - 1:
                if rnd.random() < 0.1: blocks[k] = dict(blocks[k], text=blocks[k]['text'] + blocks[k + 1]['text']); del blocks[k + 1]
                k += 1
            nick = {}                                             # 作者匯出後自己改的字（跟外包不同詞）＝要保留
            for key in rnd.sample(sorted(text), 5):
                if exp[key] == text[key]: nick[key] = '喔'; exp[key] = '喔'
            cur_text = dict(text); cur_text.update(nick)
            cur = group(random.Random(seed * 7 + 2))               # 斷句也變了
            for c in cur:
                for w in c['wk']: w[2] = cur_text[(c['who'], round(w[0] * 1000))]
            res = P.analyze_data(base, blocks, cur, visible=None)
            got = dict(cur_text); conf = set(); seen = set()
            for it in res['items']:
                if it['kind'] == 'note': continue
                keys = [tuple(t) for t in it['toks']]; seen |= set(keys)
                if it['st'] == 'conflict': conf |= set(keys); continue
                self.assertEqual(it['st'], 'ok', (seed, it))
                tgt = list(it['E']); self.assertEqual(len(keys), len(tgt), (seed, it))   # 單字詞：一個詞一個字
                for kk, ch in zip(keys, tgt): got[kk] = ch                          # 「待確認全部接受」＝可套的全套
            for kk in exp:
                if exp[kk] != text[kk] and kk not in nick: self.assertIn(kk, seen, (seed, kk))   # 每處外包改動都有一筆
                self.assertEqual(got[kk], cur_text[kk] if kk in conf else exp[kk], (seed, kk))


class Align(unittest.TestCase):
    # 對齊：照 opcodes 重組一定等於新字串；同長度只換字時一律是換字（不拆成插入＋刪除）
    def test_align(self):
        rnd = random.Random(5); al = '剛說你企亞對嗯的了'
        for _ in range(2000):
            A = ''.join(rnd.choice(al) for _ in range(rnd.randrange(0, 12))); B = list(A)
            for k in range(len(B)):
                if rnd.random() < 0.3: B[k] = rnd.choice(al)
            B = ''.join(B)
            if rnd.random() < 0.3: B = B[:3] + ''.join(rnd.choice(al) for _ in range(rnd.randrange(0, 3))) + B[5:]
            ops = P.align(A, B); out = ''
            for t, i1, i2, j1, j2 in ops: out += A[i1:i2] if t == 'equal' else B[j1:j2]
            self.assertEqual(out, B, (A, B, ops))
            if len(A) == len(B) and sum(x != y for x, y in zip(A, B)) == sum(1 for o in P._lev(A, B) if o[0] != '='): self.assertTrue(all(t in ('equal', 'replace') and i2 - i1 == j2 - j1 for t, i1, i2, j1, j2 in ops), (A, B, ops))
        self.assertEqual(P.realign(['你', '剛', '剛', '說'], '你企剛亞'), ['你', '企', '剛', '亞'])


class Ext(unittest.TestCase):
    # T17（二期）外部 SRT：少了幾條、重新斷行、時間碼不同 → 條數與時間碼跟輸入完全相同，只有字變了；對不上的有列出
    def test_t17_external(self):
        d = tempfile.mkdtemp(prefix='proof17_')
        try:
            make_proj(d); build(d)
            S = srt_blocks(os.path.join(d, 'captions', 'captions.srt'))[1]
            set_words(d, '小安', {'品排': '品牌', '因該': '應該'}); set_words(d, '阿哲', {'企化': '企劃'}); build(d)
            out = []
            for n, b in enumerate(S):
                L = b.splitlines()
                if n in (1, 6): continue                            # PR 那邊剪掉的
                s = ''.join(L[2:]); tc = L[1].replace('00:00:', '00:01:')
                if len(s) > 8: out.append('%d\n%s\n%s\n%s' % (n + 1, tc, s[:len(s) // 2], s[len(s) // 2:]))   # 重新斷成兩行
                else: out.append('%d\n%s\n%s' % (n + 1, tc, s))
            out.append('%d\n00:09:00,000 --> 00:09:02,000\n這一條是剪輯師自己加的旁白' % 99)
            f = os.path.join(d, 'pr.srt'); open(f, 'w', encoding='utf-8', newline='\r\n').write('\n\n'.join(out) + '\n')
            r = P.ext_update(d, f); self.assertTrue(r.get('ok'), r)
            o = [b for b in re.split(r'\r?\n\r?\n', open(r['out'], encoding='utf-8-sig').read().strip())]
            i = [b for b in re.split(r'\r?\n\r?\n', open(f, encoding='utf-8-sig').read().strip())]
            self.assertEqual(len(o), len(i))
            for x, y in zip(o, i):
                self.assertEqual(x.splitlines()[:2], y.splitlines()[:2]); self.assertEqual(len(x.splitlines()), len(y.splitlines()))
            J = '|'.join(''.join(b.splitlines()[2:]) for b in o)
            for w in ('品牌', '應該', '企劃'): self.assertIn(w, J)
            for w in ('品排', '因該', '企化'): self.assertNotIn(w, J)
            self.assertEqual(r['changed'], 3); self.assertEqual([x['i'] for x in r['miss']], ['99'])
            self.assertTrue(os.path.basename(r['out']).startswith('pr_')); self.assertIn(b'\r\n', open(r['out'], 'rb').read())
        finally: shutil.rmtree(d, ignore_errors=True)


# ---------- Google 文件／記事本往返（proof2，2026-12-02）----------
W_NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def gdocx(path, paras, tables=None):
    """照 Google 文件「下載→Microsoft Word」的樣子做 .docx：pStyle normal、字分好幾個 run、proofErr／bookmark 夾在中間、
    自動清單（numPr，編號不在文字裡）、空段落、軟換行 w:br。paras＝[{'runs':[字…], 'list':bool, 'br':[…]}]"""
    def run(t): return '<w:r><w:rPr><w:rFonts w:ascii="Arial" w:eastAsia="Arial"/><w:sz w:val="22"/></w:rPr><w:t xml:space="preserve">%s</w:t></w:r>' % P._xesc(t)
    body = []
    for q in paras:
        pr = '<w:pPr><w:pStyle w:val="normal"/>%s<w:rPr/></w:pPr>' % ('<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>' if q.get('list') else '')
        rs = ''; 
        for k, t in enumerate(q['runs']):
            rs += ('<w:proofErr w:type="spellStart"/>' if k == 1 else '') + run(t) + ('<w:bookmarkStart w:id="%d" w:name="x%d"/><w:bookmarkEnd w:id="%d"/>' % (k, k, k) if k == 0 else '')
            if q.get('br') and k == len(q['runs']) // 2 - 1: rs += '<w:r><w:br/></w:r>'
        body.append('<w:p>%s%s</w:p>' % (pr, rs))
    for rows in tables or []:
        body.append('<w:tbl><w:tblPr/><w:tblGrid/>' + ''.join('<w:tr>' + ''.join('<w:tc><w:p>%s</w:p></w:tc>' % run(c) for c in r) + '</w:tr>' for r in rows) + '</w:tbl>')
    xml = '<?xml version="1.0" encoding="UTF-8"?><w:document %s><w:body>%s<w:sectPr/></w:body></w:document>' % (W_NS, ''.join(body))
    import zipfile
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="xml" ContentType="application/xml"/></Types>')
        z.writestr('word/document.xml', xml)


def split_runs(s, n=3):
    k = max(1, len(s) // n); return [s[i:i + k] for i in range(0, len(s), k)] or ['']


def edit_blocks(blocks, rep):
    """blocks＝SRT 區塊字串；rep＝{編號(1 起): 新字}（整條字取代）→ [(編號, 時間碼 'a --> b', 字)]"""
    out = []
    for n, b in enumerate(blocks, 1):
        L = b.splitlines(); out.append((n, L[1], rep.get(n, ''.join(L[2:]))))
    return out


def google_style(tc, how):
    """Google 文件／Word 會自動改的時間碼符號"""
    if how == 'full': return tc.replace(':', '：').replace(',', '，').replace('-->', '→')
    if how == 'dot': return tc.replace(',', '.').replace('-->', '–>')
    if how == 'dash': return tc.replace('-->', '—')
    return tc


class DocFmt(unittest.TestCase):
    def setUp(self): self.d = tempfile.mkdtemp(prefix='proofdoc_'); make_proj(self.d); build(self.d)

    def tearDown(self): shutil.rmtree(self.d, ignore_errors=True)

    def export(self, **kw):
        r = P.export(self.d, **kw); self.assertTrue(r.get('ok'), r); return r

    def analyze(self, f, **kw):
        r = P.analyze(self.d, f, **kw); self.assertTrue(r.get('ok'), r); return r

    def blocks(self): return srt_blocks(os.path.join(self.d, 'captions', 'captions.srt'))[1]

    def items(self, a): return sorted((x['O'], x['E']) for x in a['items'] if x['kind'] != 'note')

    # 匯出 docx：合法 zip、每條一段「編號｜時間碼｜字」、不加講者名／加講者名、說明檔也在
    def test_docx_layout(self):
        import zipfile
        from xml.etree import ElementTree as ET
        r = self.export(fmt='docx'); self.assertTrue(r['give'].endswith('.docx')); self.assertEqual(r['fmt'], 'docx')
        z = zipfile.ZipFile(r['give']); self.assertIsNone(z.testzip())
        for n in z.namelist():
            if n.endswith('.xml') or n.endswith('.rels'): ET.fromstring(z.read(n))
        lines = [l for l in P.docx_text(open(r['give'], 'rb').read()).split('\n') if re.match(r'^\d+｜', l)]
        self.assertEqual(len(lines), r['n'])
        self.assertTrue(all(re.fullmatch(r'\d+｜\d\d:\d\d:\d\d,\d{3} --> \d\d:\d\d:\d\d,\d{3}｜.+', l) for l in lines), lines[:3])
        self.assertIn('品排', ''.join(lines)); self.assertTrue(os.path.exists(os.path.join(r['dir'], P.readme_name('zh-TW'))))
        rn = self.export(fmt='docx', names=True); ln = [l for l in P.docx_text(open(rn['give'], 'rb').read()).split('\n') if re.match(r'^\d+｜', l)]
        self.assertTrue(all(re.fullmatch(r'\d+｜[\d:,]+ --> [\d:,]+｜（[^）]+）｜.+', l) for l in ln), ln[:2])
        self.assertEqual(self.items(self.analyze(rn['give'])), [])
        b = os.path.join(self.d, 'captions', 'proof', rn['batch']); self.assertTrue(os.path.exists(os.path.join(b, 'sent.srt')))
        self.assertEqual(json.load(open(os.path.join(b, 'meta.json'), encoding='utf-8'))['fmt'], 'docx')

    # 三種格式原樣匯回＝0 筆、時間碼 0 動；txt 是 BOM＋CRLF、一條一行
    def test_roundtrip_all_formats(self):
        for fmt in ('docx', 'txt', 'srt'):
            r = self.export(fmt=fmt); a = self.analyze(r['give'])
            self.assertEqual(self.items(a), [], fmt); self.assertEqual(a['sum']['tc'], 0, fmt)
        raw = open(self.export(fmt='txt')['give'], 'rb').read()
        self.assertTrue(raw.startswith(b'\xef\xbb\xbf')); t = raw[3:].decode('utf-8')
        self.assertNotIn('\n', t.replace('\r\n', '')); L = t.split('\r\n')[:-1]
        self.assertEqual(len(L), len(self.blocks())); self.assertTrue(all(re.match(r'^\d+｜[\d:,]+ --> [\d:,]+｜', l) for l in L))

    # 真實 Google 文件 .docx：自動清單吃掉編號、全形冒號／→／長破折號、run 被切碎、空段落、軟換行 → 3 處錯字全抓、不掉字
    def test_google_docx_fixture(self):
        r = self.export(fmt='docx'); bl = srt_blocks(os.path.join(self.d, 'captions', 'proof', r['batch'], 'sent.srt'))[1]
        rep = {1: '我們那時候在做品牌的設計。', 3: '其實時間很趕應該要早一點開始。', 4: '這個企劃後來沒有過。'}
        paras = [{'runs': ['校對說明'], 'list': False}, {'runs': ['1. 只改錯字與用詞'], 'list': True}, {'runs': [''], 'list': False}]
        for k, (n, tc, t) in enumerate(edit_blocks(bl, rep)):
            how = ['full', 'dot', 'dash', 'same'][k % 4]; head = ('' if k % 2 else '%d｜' % n) + google_style(tc, how) + '｜'
            paras.append({'runs': [head] + split_runs(t), 'list': k % 2 == 1, 'br': False}); paras.append({'runs': [''], 'list': False})
        f = os.path.join(self.d, 'google.docx'); gdocx(f, paras)
        a = self.analyze(f); self.assertEqual(self.items(a), sorted([('排', '牌'), ('因', '應'), ('化', '劃')])); self.assertEqual(a['sum']['tc'], 0)
        self.assertEqual(a['sum']['encoding'], 'docx')
        ap = P.apply(self.d, {'batch': a['batch'], 'picks': [{'k': x['k'], 'take': 'ext'} for x in a['items'] if x['chk']]}); self.assertTrue(ap.get('ok'), ap)
        allw = ''.join(x[2] for w in ('小安', '阿哲') for g in transcript(self.d, w) for x in g['w'])
        for w in ('品牌的設計', '應該要早', '企劃後來'): self.assertIn(w, allw)
        for w in ('品排', '因該', '企化'): self.assertNotIn(w, allw)

    # 真實 Google 文件「下載→純文字」：BOM＋CRLF、段落之間空行、軟換行 \x0b、行首被清單化「1. 」、（講者）｜、全形
    def test_google_txt_fixture(self):
        r = self.export(fmt='txt', names=True); bl = srt_blocks(os.path.join(self.d, 'captions', 'proof', r['batch'], 'sent.srt'))[1]
        fix = {1: lambda t: t.replace('品排', '品牌'), 3: lambda t: t.replace('因該', '應該'), 2: lambda t: t + '？'}
        out = ['\ufeff校對說明', '', '1. 只改錯字', '']
        who = {n: re.match(r'\[(.+?)\]', b.splitlines()[2]).group(1) for n, b in enumerate(bl, 1)}
        for k, (n, tc, t) in enumerate(edit_blocks(bl, {})):
            t = re.sub(r'^\[.+?\]\s*', '', t)
            if n in fix: t = fix[n](t)
            half = len(t) // 2; body = t if k % 3 else t[:half] + '\x0b' + t[half:]
            line = '%s%d｜%s｜（%s）｜%s' % ('%d. ' % (k + 1) if k % 4 == 0 else '', n, google_style(tc, 'full' if k % 2 else 'dot'), who[n], body)
            out += [line, '']
        f = os.path.join(self.d, 'google.txt'); open(f, 'wb').write('\r\n'.join(out).encode('utf-8'))
        a = self.analyze(f); self.assertEqual([x for x in self.items(a) if x[0] != '對'], sorted([('排', '牌'), ('因', '應')])); self.assertEqual(a['sum']['tc'], 0)
        self.assertEqual([x['kind'] for x in a['items'] if x['O'] == '對'], ['punct'])   # 加問號＝問號驚嘆號那一類（預設打勾）；逗號句號本來就不顯示

    # 智慧引號／刪節號／全形 ASCII 標點自動換：比字時攤平，不算修改
    def test_smart_punct_not_edits(self):
        self.assertEqual(P.norm('他說"好"，I\'m ok...'), P.norm('他說“好”，I’m ok…'))
        base = [{'who': '小安', 's': 0, 'e': 1, 'wk': [[0.0, 0.2, '他'], [0.2, 0.4, '說'], [0.4, 0.6, '"'], [0.6, 0.8, '好'], [0.8, 1.0, '"']]}]
        blocks = P.parse_text('1｜00：00：00，000 → 00：00：01，000｜他說“好”\n')
        res = P.analyze_data(base, blocks, [{'who': '小安', 'wk': base[0]['wk'], 'r': 0}], visible=None)
        self.assertEqual([x for x in res['items'] if x['kind'] != 'note'], [])

    # 時間碼輔助對位：條數一樣、時間碼大致沒動＝一條對一條；其他情形走原本的文字對位，結果一樣
    def test_tc_hint(self):
        r = self.export(fmt='srt'); bl = srt_blocks(os.path.join(self.d, 'captions', 'proof', r['batch'], 'sent.srt'))[1]
        base = json.load(open(os.path.join(self.d, 'captions', 'proof', r['batch'], 'base.json'), encoding='utf-8'))
        mk = lambda rep, how='same', shift=0: P.parse_text('\n'.join('%d｜%s｜%s' % (n, google_style(P.caption_style._srt_ts(base[n - 1]['s'] + shift) + ' --> ' + P.caption_style._srt_ts(base[n - 1]['e'] + shift), how), t) for n, tc, t in edit_blocks(bl, rep)))
        rep = {3: '其實時間很趕應該要早一點開始。', 5: '他說了完全不一樣的另外一段話語。'}
        b1 = mk(rep); self.assertTrue(P.tc_hint(base, b1)); self.assertTrue(P.tc_hint(base, mk(rep, 'full')))
        b2 = mk(rep, shift=60); self.assertFalse(P.tc_hint(base, b2))                        # 時間碼全被改（外包重打）
        self.assertFalse(P.tc_hint(base, b1[:-1])); self.assertFalse(P.tc_hint(base, P.parse_text('\n'.join(x['text'] for x in b1))))   # 少一條／沒時間碼
        cur = [{'who': c['who'], 'wk': c['wk'], 'r': c['s']} for c in base]
        A = P.analyze_data(base, b1, cur, visible=None); B = P.analyze_data(base, b2, cur, visible=None)
        self.assertEqual(sorted((x['O'], x['E']) for x in A['items'] if x['kind'] != 'note'), sorted((x['O'], x['E']) for x in B['items'] if x['kind'] != 'note'))
        self.assertIn(('因', '應'), [(x['O'], x['E']) for x in A['items']])

    # 整條改寫、條數不變：時間碼對得上就不會被文字相似度帶歪到隔壁條
    def test_tc_hint_rewrite(self):
        r = self.export(fmt='srt'); bl = srt_blocks(os.path.join(self.d, 'captions', 'proof', r['batch'], 'sent.srt'))[1]
        base = json.load(open(os.path.join(self.d, 'captions', 'proof', r['batch'], 'base.json'), encoding='utf-8'))
        rep = {7: '我覺得重點在於誰是誰非', 8: '而是我們要怎麼面對這個問題'}
        blocks = P.parse_text('\n'.join('%d｜%s｜%s' % (n, tc, t) for n, tc, t in edit_blocks(bl, rep)))
        self.assertTrue(P.tc_hint(base, blocks))
        res = P.analyze_data(base, blocks, [{'who': c['who'], 'wk': c['wk'], 'r': c['s']} for c in base], visible=None)
        touched = {w for x in res['items'] if x['kind'] != 'note' for t in x.get('toks') or [] for w in [tuple(t)]}
        ends = {(c['who'], round(w[0] * 1000)) for i in (6, 7) for c in [base[i]] for w in c['wk']}
        self.assertTrue(touched and touched <= ends, (touched - ends))

    # 表格（兩欄／多欄）、追蹤變更（刪除字不算、插入字算）、捷徑檔、壞檔
    def test_docx_misc(self):
        r = self.export(fmt='srt'); bl = srt_blocks(os.path.join(self.d, 'captions', 'proof', r['batch'], 'sent.srt'))[1]
        rows = [[str(n), tc, t.replace('品排', '品牌')] for n, tc, t in edit_blocks(bl, {})]
        f = os.path.join(self.d, 't.docx'); gdocx(f, [{'runs': ['說明']}], tables=[rows]); a = self.analyze(f); self.assertEqual(self.items(a), [('排', '牌')])
        import zipfile
        x = zipfile.ZipFile(f).read('word/document.xml').decode('utf-8')
        g = os.path.join(self.d, 'trk.docx'); gdocx(g, [{'runs': ['1｜00:00:01,000 --> 00:00:03,000｜我們那時候在做品']}])
        z = zipfile.ZipFile(g).read('word/document.xml').decode('utf-8').replace('</w:p>', '<w:del w:id="9"><w:r><w:delText>排排排</w:delText></w:r></w:del><w:ins w:id="8"><w:r><w:t>牌</w:t></w:r></w:ins></w:p>', 1)
        self.assertIn('我們那時候在做品牌', P.docx_text(self.rezip(g, z)))
        self.assertNotIn('排排排', P.docx_text(self.rezip(g, z)))
        gd = os.path.join(self.d, 'a.gdoc'); open(gd, 'w').write('{"doc_id": "x"}'); e = P.analyze(self.d, gd); self.assertEqual(e.get('error'), 'gdoc')
        bad = os.path.join(self.d, 'bad.docx'); open(bad, 'wb').write(b'PK\x03\x04junk'); e = P.analyze(self.d, bad); self.assertEqual(e.get('error'), 'baddoc'); self.assertTrue(e.get('msg'))

    def rezip(self, path, xml):
        import zipfile, io
        b = io.BytesIO()
        with zipfile.ZipFile(b, 'w') as z: z.writestr('word/document.xml', xml)
        return b.getvalue()

    # 亂數：每個格式、隨機換字（每條最多一處），Google 式符號亂入 → 每處都抓到、舊字新字都對、時間碼 0 動
    def test_random_formats(self):
        r0 = self.export(fmt='srt'); bl0 = srt_blocks(os.path.join(self.d, 'captions', 'proof', r0['batch'], 'sent.srt'))[1]
        pool = '嗯啊喔呢吧哦欸'
        for seed in range(24):
            rnd = random.Random(seed); fmt = ('docx', 'txt', 'srt')[seed % 3]
            r = self.export(fmt=fmt, names=bool(seed % 2), now=__import__('time').localtime(1700000000 + seed * 3)) if False else self.export(fmt=fmt, names=bool(seed % 2))
            ids = rnd.sample(range(1, len(bl0) + 1), 4); rep = {}; want = []
            for n in ids:
                t = ''.join(bl0[n - 1].splitlines()[2:]); pos = [i for i, ch in enumerate(t) if '一' <= ch <= '鿿']
                if not pos: continue
                k = rnd.choice(pos); new = rnd.choice([c for c in pool if c != t[k]]); rep[n] = t[:k] + new + t[k + 1:]; want.append((t[k], new))
            f = os.path.join(self.d, 'rt_%d.%s' % (seed, fmt)); how = rnd.choice(['full', 'dot', 'dash', 'same'])
            if fmt == 'srt': open(f, 'wb').write(('\r\n\r\n'.join('%d\r\n%s\r\n%s' % (n, tc, t) for n, tc, t in edit_blocks(bl0, rep)) + '\r\n').encode('utf-8'))
            elif fmt == 'txt': open(f, 'wb').write(('\r\n\r\n'.join('%d｜%s｜%s' % (n, google_style(tc, how), t) for n, tc, t in edit_blocks(bl0, rep))).encode('utf-8'))
            else: gdocx(f, [{'runs': ['%d｜' % n + google_style(tc, how) + '｜'] + split_runs(t, rnd.choice([1, 2, 3])), 'list': rnd.random() < .3} for n, tc, t in edit_blocks(bl0, rep)])
            a = self.analyze(f, batch=r['batch'])
            self.assertEqual(self.items(a), sorted(want), (seed, fmt)); self.assertEqual(a['sum']['tc'], 0, (seed, fmt)); self.assertTrue(all(x['chk'] for x in a['items'] if x['kind'] != 'note'))


if __name__ == '__main__': unittest.main()
