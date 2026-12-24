"""subui2：沿用舊分析（core/sub_reuse.py）。python -I -X utf8 tests/test_sub_reuse.py（要有 numpy 與 ffmpeg；不跑聽寫模型）
素材全部現做：「舊訪談」＝90 秒起伏雜訊＋兩位講話者的字幕（其中一條待確認）；「成片」＝舊 40～70 秒＋12 秒全新聲音＋舊 5～25 秒（剪過、插廣告、搬順序、換檔名）。
  1 --find 只靠聲音認出舊專案
  2 --analyze：對得上的句子時間照聲音搬、說話人照舊；新段落與舊的待確認＝沒有說話人
  3 --apply：一條進一條出（同一人兩詞同一毫秒不會多切）、說話人 0 錯、待確認只有一個；手動指定生效
  4 --speaker 改單句；--undo 整批復原成沒有字幕
  6 套用 → 改字 → 再套用 → 復原：改的字還在；⌘Z／⇧⌘Z（--swap）往返；改說話人可換回
  5 --pack 附檔（不含待確認名單、可再拿來認與比對）；舊專案全程沒被改
  7 B6：同一支片的附檔傳回＝逐條差異（只列改過的字與說話人；附檔待確認不蓋本機）→ --merge 只套勾選 → ⌘Z 整批換回；不同片照舊沿用"""
import array, gzip, hashlib, json, os, random, shutil, subprocess, sys, tempfile, unittest, wave
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import common as C

FF = C.load_tools().get('ffmpeg', 'ffmpeg')
PY = sys.executable
SR = 16000


def noise(seconds, seed):
    r = random.Random(seed); a = array.array('h'); n = int(seconds * SR)
    while len(a) < n:
        amp = r.choice([0, 200, 900, 3000, 9000]); L = int(r.uniform(0.06, 0.35) * SR)
        a.extend(int(r.uniform(-1, 1) * amp) for _ in range(L))
    return a[:n]


def mk_media(path, samples):
    wav = path + '.wav'
    with wave.open(wav, 'wb') as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(samples.tobytes())
    subprocess.run([FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=gray:s=128x72:r=30:d=%f' % (len(samples) / SR), '-i', wav, '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', path], check=True)
    os.remove(wav)


def J(p):
    with open(p, encoding='utf-8') as f: return json.load(f)


def S(p, o):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8') as f: json.dump(o, f, ensure_ascii=False)


def rb(p):
    with open(p, 'rb') as f: return f.read()


def tree_hash(d):
    h = hashlib.sha1()
    for root, ds, fs in os.walk(d):
        ds.sort()
        for f in sorted(fs): p = os.path.join(root, f); h.update(os.path.relpath(p, d).encode()); h.update(rb(p))
    return h.hexdigest()


DIG = '零一二三四五六七八九'


def say(i): return '第' + DIG[i // 10] + DIG[i % 10] + '句話'     # 不用阿拉伯數字：字幕重產會在相鄰數字詞之間補空格


def cue(i, s, who, text):
    wk = [[round(s + 0.2 + k * 0.3, 3), round(s + 0.45 + k * 0.3, 3), ch] for k, ch in enumerate(text)]
    return {'i': i, 's': s, 'e': s + 2.6, 'r0': s, 'r1': s + 2.6, 'who': [who], 'lines': [text], 'wk': wk, 'ws': wk[0][0]}


class Reuse(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='subui2_'); media = os.path.join(cls.tmp, 'media'); pdir = os.path.join(cls.tmp, 'projs'); os.makedirs(media); os.makedirs(pdir)
        old = noise(90, 1); new = old[40 * SR:70 * SR] + noise(12, 2) + old[5 * SR:25 * SR]
        def sub(name, samples):
            v = os.path.join(media, name); mk_media(v, samples)
            r = subprocess.run([PY, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'new_project.py'), '--sub', v, '--dir', pdir], capture_output=True, text=True, encoding='utf-8')
            return json.loads(r.stdout.strip().splitlines()[-1])['project']
        cls.old = sub('原始訪談.mp4', old); cls.new = sub('剪好插廣告_v7.mp4', new)
        spec = J(os.path.join(cls.old, 'project.json')); base = spec['podcast']['speakers'][0]; del spec['sub']
        spec['podcast']['speakers'] = [dict(base, name=n) for n in ('阿明', '小美')]; S(os.path.join(cls.old, 'project.json'), spec)
        cues = [cue(i + 1, 1.0 + i * 3, '阿明' if i % 2 == 0 else '小美', say(i)) for i in range(29)]
        cues[15]['who'] = ['待確認']                                  # 舊分析裡還沒確認的一句（46 秒 → 成片 6 秒）
        a, b = cues[16], cues[18]                                     # 同一人（阿明）：前一條尾詞與後一條首詞同一毫秒
        cues[17]['who'] = ['阿明']; cues[17]['wk'][0][0] = a['wk'][-1][0]; cues[17]['ws'] = a['wk'][-1][0]; cues[17]['r0'] = cues[17]['s'] = 52.0
        S(os.path.join(cls.old, 'captions', 'captions_cues.json'), cues)
        sys.path.insert(0, os.path.join(ROOT, 'core')); import sub_reuse as R
        R.envelope(cls.old); cls.R = R
        words = [[30.5 + k * 0.4, 30.8 + k * 0.4, ch] for k, ch in enumerate('這是新插的廣告內容')]
        seam = [[round(41.3 + k * 0.16, 3), round(41.44 + k * 0.16, 3), ch] for k, ch in enumerate('剪接點整句重聽寫')]   # 舊字幕第 2 句（舊 4.0～6.6 秒）在舊 5 秒被剪開（＝新片 42 秒）：整片聽寫裡這裡是一整句
        S(os.path.join(cls.new, 'talk', 'transcript_mix.json'), [{'s': g[0][0], 'e': g[-1][1], 't': ''.join(x[2] for x in g), 'w': g} for g in (words, seam)])
        cls.old_hash = tree_hash(cls.old)

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_(self, proj, *a, req=None):
        a = list(a)
        if req is not None: p = os.path.join(self.tmp, 'req.json'); S(p, req); a.append(p)
        r = subprocess.run([PY, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'sub_reuse.py'), '--project', proj] + a, capture_output=True, text=True, encoding='utf-8', env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))
        self.assertTrue(r.stdout.strip(), r.stderr[-1500:])
        return json.loads(r.stdout.strip().splitlines()[-1])

    def cues(self): return J(os.path.join(self.new, 'captions', 'captions_cues.json'))

    def result(self): return J(os.path.join(self.new, 'captions', 'match', 'result.json'))

    def expect(self, text):
        i = DIG.index(text[1]) * 10 + DIG.index(text[2])
        return '' if i == 15 else '阿明' if i % 2 == 0 or i == 17 else '小美'

    def test_1_find(self):
        j = self.run_(self.new, '--find', req=[self.old])
        self.assertTrue(j['ok'] and j['found'], j); self.assertEqual(j['found'][0]['speakers'], ['阿明', '小美'])

    def test_2_analyze(self):
        j = self.run_(self.new, '--analyze', self.old); self.assertTrue(j.get('ok'), j)
        r = self.result(); old = [c for c in r['items'] if c['st'] != 'new']; new = [c for c in r['items'] if c['st'] == 'new']
        self.assertGreaterEqual(len(old), 13); self.assertTrue(new and all(c['who'] == '' and 29 < c['s'] < 43 for c in new), new)
        for c in old:
            if c['st'] == 'weak': self.assertEqual(c['who'], ''); continue
            self.assertEqual(c['who'], self.expect(c['full']), c)
            if c['st'] == 'part': continue                           # 被剪掉頭尾的句子：起點本來就不是舊起點平移
            off = 40 if c['s'] < 31 else -37
            self.assertAlmostEqual(c['old'][0] - off, c['s'], delta=0.6, msg=c)
        self.assertEqual(r['source']['speakers'], ['阿明', '小美'])
        self.assertFalse(os.path.exists(os.path.join(self.new, 'captions', 'captions.srt')), '比對階段不改字幕')

    def test_2b_seam(self):                                          # subfixb B9：剪接點上的半句不再拼「新聽寫半句＋舊字幕半句」
        r = self.result(); at = [c for c in r['items'] if min(c['wk'][-1][1], 42.6) - max(c['wk'][0][0], 41.3) > 0.05]
        self.assertTrue(at and all(c['st'] == 'new' for c in at), at)
        self.assertIn('剪接點整句重聽寫', ''.join(c['text'] for c in at))
        hit = [c for c in at if c.get('seam')]
        self.assertTrue(hit and all(c['who'] == '' and c['suggest'] == '小美' and c['full'] == say(1) for c in hit), at)

    def test_2c_seam_silent(self):                                   # 重聽沒聽到字：半句放回去，不能整句不見
        R = self.R
        keep, ranges, seams = R.seam_merge([{'s': 42.0, 'e': 43.6, 'who': '小美', 'cut': ['head'], 'full': '整句'}], [[30.0, 41.9]])
        self.assertEqual((keep, ranges), ([], [[30.0, 43.6]])); self.assertEqual(R.seam_mark([], seams), seams)
        keep, ranges, seams = R.seam_merge([{'s': 42.0, 'e': 44.9, 'who': '小美', 'cut': ['head'], 'wk': [[42.0, 43.0, '字']]}], [[30.0, 41.9]])   # 顯示迄點蓋到下一句：範圍只擴到最後一個詞
        self.assertEqual(ranges, [[30.0, 43.0]])
        keep, ranges, seams = R.seam_merge([{'s': 42.0, 'e': 43.6, 'who': '小美', 'cut': ['tail']}], [[45.0, 50.0]])   # 缺尾、但新段落在 1 秒外＝不併
        self.assertEqual((len(keep), ranges, seams), (1, [[45.0, 50.0]], []))

    def test_3_apply(self):
        r = self.result(); first_new = next(c for c in r['items'] if c['st'] == 'new')
        j = self.run_(self.new, '--apply', req={'who': {str(first_new['k']): '廣告旁白'}}); self.assertTrue(j.get('ok'), j)
        cs = self.cues(); self.assertEqual(len(cs), len(r['items']))
        want = sorted((''.join(w[2] for w in c['wk']), '廣告旁白' if c['k'] == first_new['k'] else c['who'] or '待確認') for c in r['items'])
        self.assertEqual(sorted((''.join(w[2] for w in c['wk']), c['who'][0]) for c in cs), want)
        names = [x['name'] for x in J(os.path.join(self.new, 'project.json'))['podcast']['speakers']]
        self.assertEqual(len(names), len(set(names))); self.assertEqual(names.count('待確認'), 1)

    def test_4_speaker_undo(self):
        c = next(c for c in self.cues() if c['who'][0] == '待確認')
        j = self.run_(self.new, '--speaker', req={'toks': c['wk'], 'from': '待確認', 'to': '小美'}); self.assertTrue(j.get('ok'), j)
        self.assertEqual(next(x for x in self.cues() if x['wk'][0][0] == c['wk'][0][0])['who'], ['小美'])
        j = self.run_(self.new, '--undo'); self.assertTrue(j.get('ok'), j)
        self.assertFalse(os.path.exists(os.path.join(self.new, 'captions', 'captions_cues.json')))
        self.assertEqual([x['name'] for x in J(os.path.join(self.new, 'project.json'))['podcast']['speakers']], ['講話者1'])

    def text_of(self): return ''.join(c['lines'][0] for c in self.cues())

    def test_6_reapply_keeps_edits(self):
        """檢查 A2：套用 → 改字、指定說話人 → 再套用 → 復原＝只退回第二次套用"""
        self.assertTrue(self.run_(self.new, '--analyze', self.old).get('ok'))
        a = self.run_(self.new, '--apply', req={}); self.assertTrue(a.get('ok') and a.get('snap'), a)
        T = os.path.join(self.new, 'talk'); p = os.path.join(T, 'transcript_阿明.json'); segs = J(p); segs[0]['w'][0][2] = '改'; segs[0]['t'] = ''.join(w[2] for w in segs[0]['w']); S(p, segs)
        self.R.build(self.new); self.assertIn('改', self.text_of())
        c = self.cues()[1]; j = self.run_(self.new, '--speaker', req={'toks': c['wk'], 'from': c['who'][0], 'to': '廣告旁白'}); self.assertTrue(j.get('ok') and j.get('snap'), j)
        before = self.cues()
        b = self.run_(self.new, '--apply', req={}); self.assertTrue(b.get('ok'), b); self.assertNotIn('改', self.text_of())
        u = self.run_(self.new, '--undo'); self.assertTrue(u.get('ok') and u['had_cues'] and u['from'] == b['snap'], u)
        self.assertEqual(self.cues(), before); self.assertIn('改', self.text_of())
        r = self.run_(self.new, '--swap', str(u['snap'])); self.assertTrue(r.get('ok'), r); self.assertNotIn('改', self.text_of())      # 重做
        r2 = self.run_(self.new, '--swap', str(r['snap'])); self.assertTrue(r2.get('ok'), r2); self.assertEqual(self.cues(), before)    # 再復原
        sp = self.run_(self.new, '--swap', str(j['snap'])); self.assertTrue(sp.get('ok'), sp)                                       # 換回改說話人之前
        self.assertNotIn('廣告旁白', [x['who'][0] for x in self.cues()]); self.assertIn('改', self.text_of())
        self.assertTrue(self.run_(self.new, '--swap', str(sp['snap'])).get('ok')); self.assertEqual(self.cues(), before)
        f = self.run_(self.new, '--undo'); self.assertTrue(f.get('ok'), f)                                                           # 再退一步＝第一次套用前
        self.assertFalse(os.path.exists(os.path.join(self.new, 'captions', 'captions_cues.json')))
        self.assertFalse(os.path.isdir(os.path.join(self.new, 'captions', 'match', 'orig')))
        self.assertEqual(self.run_(self.new, '--undo').get('error'), 'noundo')
        self.assertTrue(self.run_(self.new, '--swap', str(f['snap'])).get('ok')); self.assertEqual(self.cues(), before)                # 重做第一次套用後仍拿得回改過的字

    def test_5_pack(self):
        out = os.path.join(self.tmp, '帶走.atrosub')
        j = self.run_(self.old, '--pack', out); self.assertTrue(j.get('ok'), j); self.assertEqual(j['speakers'], ['阿明', '小美'])
        with gzip.open(out, 'rt', encoding='utf-8') as f: d = json.load(f)
        self.assertNotIn(self.tmp, json.dumps(d), '附檔不帶本機路徑')
        self.assertTrue(self.run_(self.new, '--find', req=[out])['found'])
        j = self.run_(self.new, '--analyze', out); self.assertTrue(j.get('ok'), j)
        self.assertEqual(tree_hash(self.old), self.old_hash, '舊專案不能被改')

    def test_7_roundtrip(self):
        """檢查 B6：外包改兩句字、把本機指定的說話人變回待確認、替一句待確認指定說話人 → 傳回附檔"""
        if not os.path.exists(os.path.join(self.new, 'captions', 'captions_cues.json')): self.assertTrue(self.run_(self.new, '--apply', req={}).get('ok'))
        mine = self.cues(); named = [c for c in mine if c['who'][0] not in ('待確認', '')]; pend = [c for c in mine if c['who'][0] == '待確認']
        self.assertTrue(len(named) >= 4 and pend, [c['who'] for c in mine])
        out = os.path.join(self.tmp, '外包傳回.atrosub'); self.assertTrue(self.run_(self.new, '--pack', out).get('ok'))
        with gzip.open(out, 'rt', encoding='utf-8') as f: d = json.load(f)
        ms = lambda c: int(round(c['wk'][0][0] * 1000)); by = {ms(c): c for c in d['cues']}
        edit = [by[ms(named[0])], by[ms(named[2])]]
        for c in edit: c['text'] = c['text'][:-1] + '活'; c['wk'][-1][2] = '活'
        for c in named[:3]: by[ms(c)]['who'] = '待確認'                   # 對方沒有這幾位：附檔是待確認
        by[ms(pend[0])]['who'] = '小美'                                   # 對方替一句待確認指定了說話人
        d['pending'] = '待確認'
        with gzip.open(out, 'wt', encoding='utf-8') as f: json.dump(d, f, ensure_ascii=False)
        j = self.run_(self.new, '--analyze', out); self.assertTrue(j.get('ok') and j.get('diff'), j)
        self.assertEqual((j['text'], j['spk'], j['kept']), (2, 1, 3), j)
        rv = J(os.path.join(self.new, 'captions', 'proof', j['batch'], 'review.json')); its = rv['items']
        self.assertEqual(sorted(x['E'][-1] for x in its if x['kind'] != 'spk'), ['活', '活'])
        sp = next(x for x in its if x['kind'] == 'spk'); self.assertEqual((sp['who'], sp['to'], sp['chk']), ('待確認', '小美', True))
        self.assertFalse(os.path.exists(os.path.join(self.new, 'captions', 'proof', j['batch'], 'base.json')), '不能混進校對檔批次')
        before = self.cues()
        k1 = next(x['k'] for x in its if x['kind'] != 'spk')
        m = self.run_(self.new, '--merge', req={'batch': j['batch'], 'picks': [{'k': k1}, {'k': sp['k']}]}); self.assertTrue(m.get('ok') and m['text'] == 1 and m['spk'] == 1 and m.get('snap'), m)
        after = self.cues(); self.assertEqual(len(after), len(before))
        self.assertEqual(sum(1 for c in after if c['lines'][0].endswith('活')), 1)
        self.assertEqual(next(c for c in after if c['wk'][0][0] == pend[0]['wk'][0][0])['who'], ['小美'])
        for c in named[:3]: self.assertEqual(next(x for x in after if x['wk'][0][0] == c['wk'][0][0])['who'], c['who'], '本機指定的說話人不能被待確認蓋掉')
        u = self.run_(self.new, '--swap', str(m['snap'])); self.assertTrue(u.get('ok') and u['tag'] == 'merge', u); self.assertEqual(self.cues(), before)
        r = self.run_(self.new, '--swap', str(u['snap'])); self.assertTrue(r.get('ok'), r); self.assertEqual(self.cues(), after)   # 重做
        z = self.run_(self.new, '--undo'); self.assertTrue(z.get('ok') and z['tag'] == 'merge', z); self.assertEqual(self.cues(), before)   # 匯入選單〔復原上次的比對套用〕＝退這一次
        old = os.path.join(self.tmp, '帶走.atrosub')
        if os.path.exists(old):                                         # 不同片的附檔：照原本的沿用流程
            j2 = self.run_(self.new, '--analyze', old); self.assertTrue(j2.get('ok') and not j2.get('diff'), j2)


if __name__ == '__main__':
    unittest.main(verbosity=2)
