"""subui1：「字幕／翻譯」版面第一期（計畫 內部計畫文件）的核心檢查。
python -I -X utf8 tests/test_sub.py
  1. new_project.sub_project：一支成片 → 訪談格式專案（影片＝全景、自己的聲音＝唯一講話者＋主聲音），sub 區塊（來源、時間碼、NTSC 幀率分數）；同一支檔再建＝沿用
     沒聲音／不支援的副檔名＝明確錯誤；CLI --sub 最後一行是 JSON
  2. caption_style.tc_offset：01:00:00:00 @23.976＝3603.6 秒（不是 3600）、@25＝3600、空＝0、格式錯＝None
  3. vtt_text：WEBVTT 開頭、毫秒用句點、不寫編號
  4. sub_export：影片旁同檔名、SRT／VTT、時間碼偏移、同名檔 ask／serial（_2）／overwrite、沒有字幕＝nocap、時間碼錯＝badtc、影片資料夾不能寫＝退到 exports/
  5. caption_build：沒有講話者（字幕會 0 條）＝非零結束＋明確訊息（卡點 3）
  6. logic_template：流程群組 sub＝transcript→switch→apply_cuts、之後 captions
  7. keymap.js：I／O 在字幕頁＝subIn／subOut、訪談頁照舊＝markIn／markOut；字幕頁擋掉剪片／機位動作（R1）；預設鍵位沒有新衝突
  8. talk_transcribe_mix._derep：Qwen 重複迴圈壓縮（1～4 字連續 ≥10 次 → 3 次），正常疊字不動
  9. B5（subdecb）：字幕專案語言＝auto；英日文斷句；英文空格（show!Today）、日文漢字不轉繁；改語言（只重新斷句／重新聽寫／換回）"""
import json, os, re, shutil, stat, subprocess, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import common as C
import caption_style as CS

FF = C.load_tools().get('ffmpeg', 'ffmpeg')
PY = sys.executable


def mk_video(path, tc='01:00:00:00', audio=True, d=2):
    a = ['-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000:d=%d' % d] if audio else []
    m = ['-map', '0:v', '-map', '1:a', '-c:a', 'aac'] if audio else []
    subprocess.run([FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=gray:s=128x72:r=24000/1001:d=%d' % d] + a + m + ['-c:v', 'libx264', '-pix_fmt', 'yuv420p'] + (['-timecode', tc] if tc else []) + [path], check=True)


SRT = '1\n00:00:01,000 --> 00:00:02,500\n第一句\n\n2\n00:00:03,000 --> 00:00:04,000\n第二句\n第二行\n'


class Sub(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='subui1_'); cls.media = os.path.join(cls.tmp, 'media'); cls.pdir = os.path.join(cls.tmp, 'projs')
        os.makedirs(cls.media); os.makedirs(cls.pdir)
        cls.vid = os.path.join(cls.media, 'EP01_成片.mp4'); mk_video(cls.vid)
        r = subprocess.run([PY, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'new_project.py'), '--sub', cls.vid, '--dir', cls.pdir], capture_output=True, text=True, encoding='utf-8')
        cls.res = json.loads(r.stdout.strip().splitlines()[-1]); cls.proj = cls.res.get('project')

    @classmethod
    def tearDownClass(cls):
        for root, ds, fs in os.walk(cls.tmp):
            for d in ds: os.chmod(os.path.join(root, d), 0o755)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def spec_at(self, P):
        with open(os.path.join(P, 'project.json'), encoding='utf-8') as f: return json.load(f)

    def spec(self): return self.spec_at(self.proj)

    def test_1_project(self):
        self.assertFalse(self.res.get('error'), self.res); self.assertFalse(self.res['reused'])
        sp = self.spec(); s = sp['sub']; pc = sp['podcast']
        self.assertEqual(s['src'], self.vid.replace('\\', '/')); self.assertEqual(s['kind'], 'video'); self.assertEqual(s['tc'], '01:00:00:00')
        self.assertAlmostEqual(s['tc_s'], 3603.6, places=3)
        self.assertEqual((sp['output']['fps_num'], sp['output']['fps_den']), (24000, 1001)); self.assertEqual((sp['output']['width'], sp['output']['height']), (128, 72))
        self.assertEqual([x['name'] for x in pc['speakers']], ['講話者1']); self.assertEqual(pc['speakers'][0]['audio']['file'], s['src'])
        self.assertEqual(pc['wide']['camera'], 'EP01_成片.mp4'); self.assertEqual(pc['cameras'], []); self.assertEqual(pc['main_audio']['file'], s['src'])
        self.assertTrue(sp['media_map']['confirmed'] and sp['media_map']['sub']); self.assertEqual(sp['media']['only'], ['EP01_成片.mp4'])
        self.assertTrue(os.path.basename(self.proj).endswith('_EP01_成片'))
        self.assertEqual(sp['language'], 'auto')                   # B5：拖進來不用管語言（訪談範本寫死 zh）

    def test_1b_reuse_and_errors(self):
        import new_project_sub_shim as N   # noqa（見 _shim）
        r = N.sub_project(self.vid, self.pdir); self.assertTrue(r['reused']); self.assertEqual(os.path.normcase(r['project']), os.path.normcase(self.proj))
        silent = os.path.join(self.media, '無聲.mp4'); mk_video(silent, tc='', audio=False)
        self.assertIn('沒有聲音', N.sub_project(silent, self.pdir).get('error', ''))
        bad = os.path.join(self.media, 'x.txt')
        with open(bad, 'w') as f: f.write('x')
        self.assertIn('不支援', N.sub_project(bad, self.pdir).get('error', ''))

    def test_2_tc_offset(self):
        self.assertAlmostEqual(CS.tc_offset('01:00:00:00', 24000 / 1001), 3603.6, places=4)
        self.assertAlmostEqual(CS.tc_offset('01:00:00:00', 25), 3600.0, places=6)
        self.assertAlmostEqual(CS.tc_offset('00:00:10:12', 24), 10.5, places=6)
        self.assertEqual(CS.tc_offset('', 24), 0.0); self.assertEqual(CS.tc_offset('00:00:00:00', 24), 0.0); self.assertIsNone(CS.tc_offset('abc', 24))

    def test_3_vtt(self):
        v = CS.vtt_text([{'s': 1, 'e': 2.5, 'lines': ['第一句']}, {'s': 3661.04, 'e': 3662, 'lines': ['a', 'b']}])
        self.assertTrue(v.startswith('WEBVTT\n\n')); self.assertIn('00:00:01.000 --> 00:00:02.500\n第一句\n', v); self.assertIn('01:01:01.040 --> 01:01:02.000\na\nb\n', v); self.assertNotIn(',', v)

    def test_4_export(self):
        P = self.proj; cap = os.path.join(P, 'captions'); os.makedirs(cap, exist_ok=True)
        self.assertEqual(CS.sub_export(P, 'srt').get('error'), 'nocap')
        open(os.path.join(cap, 'captions.srt'), 'w', encoding='utf-8').write(SRT)
        r = CS.sub_export(P, 'srt'); out = os.path.join(self.media, 'EP01_成片.srt')
        self.assertTrue(r['ok'], r); self.assertEqual(os.path.normcase(r['path']), os.path.normcase(out.replace('\\', '/'))); self.assertEqual(r['n'], 2); self.assertEqual(r['offset_s'], 0)
        self.assertIn('00:00:01,000 --> 00:00:02,500', open(out, encoding='utf-8').read())
        a = CS.sub_export(P, 'srt'); self.assertTrue(a.get('exists') and not a.get('ok'))
        s2 = CS.sub_export(P, 'srt', exists='serial'); self.assertTrue(s2['path'].endswith('EP01_成片_2.srt'))
        ow = CS.sub_export(P, 'srt', tc='01:00:00:00', exists='overwrite'); self.assertTrue(ow['ok']); self.assertAlmostEqual(ow['offset_s'], 3603.6, places=3)
        self.assertIn('01:00:04,600 --> 01:00:06,100', open(out, encoding='utf-8').read())
        v = CS.sub_export(P, 'vtt', tc='01:00:00:00'); self.assertTrue(v['ok']); t = open(v['path'], encoding='utf-8').read()
        self.assertTrue(v['path'].endswith('EP01_成片.vtt')); self.assertTrue(t.startswith('WEBVTT')); self.assertIn('01:00:04.600 --> 01:00:06.100', t)
        self.assertEqual(CS.sub_export(P, 'srt', tc='1:xx', exists='overwrite').get('error'), 'badtc')
        if os.name != 'nt' and os.geteuid() != 0:   # 影片資料夾不能寫 → 專案 exports/
            os.chmod(self.media, stat.S_IRUSR | stat.S_IXUSR)
            try: f = CS.sub_export(P, 'vtt', exists='overwrite')
            finally: os.chmod(self.media, 0o755)
            self.assertTrue(f['ok'] and f['fallback'], f); self.assertIn('/exports/EP01_成片.vtt', f['path'])
        cli = subprocess.run([PY, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'caption_style.py'), '--project', P, '--sub-export', 'srt', '--exists', 'serial'], capture_output=True, text=True, encoding='utf-8')
        j = json.loads(cli.stdout.strip().splitlines()[-1]); self.assertTrue(j['ok'] and j['path'].endswith('_3.srt'), j)

    def test_5_zero_speakers(self):
        P = os.path.join(self.tmp, 'zero'); shutil.copytree(self.proj, P)
        sp = self.spec_at(P); sp['podcast']['speakers'] = []; C.save_json(os.path.join(P, 'project.json'), sp, ensure_ascii=False, indent=1)
        os.makedirs(os.path.join(P, 'talk'), exist_ok=True); C.save_json(os.path.join(P, 'talk', 'transcript_mix.json'), [{'s': 0.1, 'e': 0.5, 't': '好', 'w': [[0.1, 0.5, '好']]}])
        r = subprocess.run([PY, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'caption_build.py'), '--project', P, '--srt'], capture_output=True, text=True, encoding='utf-8')
        self.assertNotEqual(r.returncode, 0); self.assertIn('字幕 0 條', r.stdout + r.stderr)

    def test_6_logic_group(self):
        def walk(o):   # 整份找 id＝sub 的流程群組
            if isinstance(o, dict):
                if o.get('id') == 'sub' and 'steps' in o: yield o
                for v in o.values(): yield from walk(v)
            elif isinstance(o, list):
                for v in o: yield from walk(v)
        with open(os.path.join(ROOT, 'core', 'logic_template.json'), encoding='utf-8') as f: g = list(walk(json.load(f)))
        self.assertEqual(len(g), 1); self.assertEqual(g[0]['steps'], ['transcript', 'switch', 'apply_cuts']); self.assertEqual(g[0].get('after'), ['captions'])

    def test_7_keymap(self):
        node = shutil.which('node')
        if not node: self.skipTest('沒有 node')
        js = ("const K=require(%r);const r={};for(const m of ['pr','fcp','cc']){r[m]=[K.actionOf(m,'i','sub'),K.actionOf(m,'o','sub'),K.actionOf(m,'i'),K.actionOf(m,'o')];}"
              "r.off=K.SUB_OFF.filter(a=>K.inSub(a));r.talk=[K.inTalk('subIn'),K.inReel('subIn'),K.inSub('subIn'),K.inSub('play'),K.inSub('markIn')];"
              "r.conf=['pr','fcp','cc'].map(m=>K.keyConflicts(m,'darwin',[],K.KEYMAPS).filter(c=>c.level==='衝突'&&c.actions.some(a=>/^sub/.test(a))));console.log(JSON.stringify(r))") % os.path.join(ROOT, 'desktop', 'keymap.js')
        out = subprocess.run([node, '-e', js], capture_output=True, text=True).stdout.strip(); r = json.loads(out)
        for m in ('pr', 'fcp', 'cc'): self.assertEqual(r[m], ['subIn', 'subOut', 'markIn', 'markOut'], m)
        self.assertEqual(r['off'], []); self.assertEqual(r['talk'], [False, False, True, True, False]); self.assertEqual(r['conf'], [[], [], []])


    def test_8_asr_repeat_guard(self):   # Qwen 重複迴圈（一句變成上千個「對」）壓縮；正常的疊字不動
        src = open(os.path.join(ROOT, 'core', 'talk_transcribe_mix.py'), encoding='utf-8').read()
        m = re.search(r"\ndef _derep\(.*?\n\n\n", src, re.S); self.assertTrue(m); g = {}; exec(m.group(0), g)
        import io, contextlib
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(g['_derep']('好' + '對' * 600 + '你好'), '好對對對你好'); self.assertEqual(g['_derep']('好的' * 12 + '結束'), '好的好的好的結束')
        for t in ('對對對對對我知道', '哈哈哈哈哈哈哈', '一六年雙重謀殺', ''): self.assertEqual(g['_derep'](t), t)

    def test_9_lang_split(self):                           # B5：英文／日文的硬斷點與一行排法
        self.assertTrue(CS.lang_hard('en', 'welcome to the show!', ' Today', 0.1, False))
        self.assertFalse(CS.lang_hard('en', 'I met Mr.', ' Smith', 0.1, False))
        self.assertTrue(CS.lang_hard('en', 'Yes. I met Mr. Smith today.', ' Then', 0.1, False))     # 只看最後一個詞：前面有句點不影響
        self.assertTrue(CS.lang_hard('en', 'and then', ' we', 1.2, False))
        self.assertTrue(CS.lang_hard('ja', '作るツールを使い始めました', 'もちろん', 0.1, True)); self.assertFalse(CS.lang_hard('ja', '今日は', '動画', 0.1, False))
        for mode, toks, mu, bad_end, bad_head in (('en', ['My'] + [' ' + w for w in 'guest today has been building software for about fifteen years in the middle of a small town'.split()], 30, ('the', 'a', 'of', 'for', 'in', 'about', 'My'), ()),
                                                  ('ja', ['私', 'は', 'いつも', 'インタビュー', 'の', '文字起こし', 'を', 'しながら', '面白い', 'ところ', 'を', '見つけて', 'い', 'ます'], 16, (), ('は', 'の', 'を', 'ます', 'い'))):
            st = [i * 0.3 for i in range(len(toks))]; r = CS.split_lang(mode, toks, st, [x + 0.28 for x in st], mu, 6.0)
            self.assertEqual([i for a, b in r for i in range(a, b)], list(range(len(toks))), (mode, r)); self.assertGreater(len(r), 1)
            for a, b in r:
                if b < len(toks): self.assertNotIn(toks[b - 1].strip(), bad_end, (mode, r))
                if a: self.assertNotIn(toks[a].strip(), bad_head, (mode, r))

class Build(unittest.TestCase):
    """subfixb（2026-12-03）：caption_build 的字幕起訖（B1）與局部手動拆／併（B2）。合成逐字稿＋音量包絡，不跑模型。"""
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='subfixb_'); media = os.path.join(cls.tmp, 'media'); pdir = os.path.join(cls.tmp, 'projs'); os.makedirs(media); os.makedirs(pdir)
        v = os.path.join(media, 'a.mp4'); mk_video(v)
        r = subprocess.run([PY, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'new_project.py'), '--sub', v, '--dir', pdir], capture_output=True, text=True, encoding='utf-8')
        cls.proj = json.loads(r.stdout.strip().splitlines()[-1])['project']
        loud = [(2.0, 3.2), (5.9, 7.0), (8.1, 9.2), (10.0, 13.0), (20.0, 40.0)]       # 有聲範圍（秒）；其餘 -60 dB
        lv = [-20.0 if any(a <= i * 0.02 < b for a, b in loud) else -60.0 for i in range(2500)]
        T = os.path.join(cls.proj, 'talk'); os.makedirs(T, exist_ok=True)
        def seg(t0, text, step=0.2): w = [[round(t0 + k * step, 3), round(t0 + (k + 1) * step, 3), c] for k, c in enumerate(text)]; return {'s': w[0][0], 'e': w[-1][1], 't': text, 'w': w}
        segs = [seg(2.0, '安靜後開始講'), seg(6.0, '偏晚了'), seg(8.0, '偏早了'), seg(10.0, '前一句'), seg(12.0, '連續講'),
                seg(21.0, '今天我們要聊的是一個很長的故事它發生在很多年以前的一個小鎮上面然後大家都不知道後來怎麼了')]
        for fn, o in (('transcript_講話者1.json', segs), ('lv_main.json', lv), ('lv_講話者1.json', lv)):
            with open(os.path.join(T, fn), 'w', encoding='utf-8') as f: json.dump(o, f, ensure_ascii=False)

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, ignore_errors=True)

    def build(self, breaks=None):
        p = os.path.join(self.proj, 'captions', 'breaks.json'); os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', encoding='utf-8') as f: json.dump(breaks or [], f)
        py = C.load_tools().get('whisper', {}).get('python') or PY
        r = subprocess.run([py, '-X', 'utf8', os.path.join(ROOT, 'core', 'caption_build.py'), '--project', self.proj, '--srt'], capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        with open(os.path.join(self.proj, 'captions', 'captions_cues.json'), encoding='utf-8') as f: return json.load(f)

    def test_1_onset(self):                                # 提前量＝lead_s 0.05；不再固定早 start_search_s＋lead＝0.45
        c = {x['ws']: x for x in self.build()}
        for ws, want in ((2.0, 1.95), (6.0, 5.85), (8.0, 8.05), (10.0, 9.95), (12.0, 11.95), (21.0, 20.95)):   # 安靜→講、對齊偏晚、對齊偏早、安靜→講、連續講話（用對齊器時間）、連續講話
            self.assertAlmostEqual(c[ws]['r0'], want, delta=0.025, msg=(ws, c[ws]['r0']))
        self.assertGreaterEqual(c[10.0]['e'], 10.6 - 0.001)          # 前一句不被下一句的提早起點切掉

    def test_2_local_breaks(self):                         # 手動拆只動那一條；同一點改成併＝回到原樣
        base = self.build(); sig = lambda L: [(x['ws'], x['lines'][0]) for x in L]
        long = [x for x in base if x['ws'] >= 21.0]; self.assertGreaterEqual(len(long), 3)
        t = long[1]; r = t['wk'][len(t['wk']) // 2][0]; who = t['who'][0]
        got = self.build([{'r': r, 'who': who, 'action': 'split', 'local': True}])
        want = []
        for x in base:
            if x['ws'] != t['ws']: want.append((x['ws'], x['lines'][0])); continue
            k = len(t['wk']) // 2; want += [(t['ws'], ''.join(w[2] for w in t['wk'][:k])), (r, ''.join(w[2] for w in t['wk'][k:]))]
        self.assertEqual(sig(got), want)
        self.assertEqual(sig(self.build([{'r': r, 'who': who, 'action': 'join', 'local': True}])), sig(base))
        j = self.build([{'r': long[2]['ws'], 'who': who, 'action': 'join', 'local': True}])      # 併兩條：只有那兩條變一條
        self.assertEqual(sig(j), sig(base)[:base.index(long[1])] + [(long[1]['ws'], long[1]['lines'][0] + long[2]['lines'][0])] + sig(base)[base.index(long[2]) + 1:])
        both = [{'r': long[2]['ws'], 'who': who, 'action': 'split'}, {'r': long[2]['ws'], 'who': who, 'action': 'join', 'local': True}]   # 舊格式固定邊界（沿用舊分析）上面再併
        legacy = self.build(both[:1]); merged = self.build(both)
        self.assertEqual(len(merged), len(legacy) - 1)

    def with_lang(self, lang, segs):                       # 換語言與逐字稿跑一次，做完還原（同一個專案其他測試是中文）
        pj = os.path.join(self.proj, 'project.json'); tp = os.path.join(self.proj, 'talk', 'transcript_講話者1.json')
        keep = [(p, open(p, 'rb').read()) for p in (pj, tp)]
        def put(p, o):
            with open(p, 'w', encoding='utf-8') as f: json.dump(o, f, ensure_ascii=False)
        try:
            with open(pj, encoding='utf-8') as f: sp = json.load(f)
            sp['language'] = lang; put(pj, sp); put(tp, segs); return self.build()
        finally:
            for p, b in keep:
                with open(p, 'wb') as f: f.write(b)

    @staticmethod
    def words(t0, toks, step=0.3):
        w = [[round(t0 + k * step, 3), round(t0 + (k + 1) * step - 0.02, 3), c] for k, c in enumerate(toks)]
        return {'s': w[0][0], 'e': w[-1][1], 't': ''.join(toks), 'w': w}

    def test_3_en_spaces(self):                            # 中文模式聽寫的英文（句段第一個詞沒帶空白）改字加標點後不能黏成「show!Today」
        segs = [self.words(21.0, ['welcome', 'to', 'the', 'show!']), self.words(22.2, ['Today', 'we', 'talk'])]
        for lang in ('zh', 'en'):
            text = ' '.join(x['lines'][0] for x in self.with_lang(lang, segs))
            self.assertNotIn('show!Today', text, (lang, text)); self.assertIn('welcome to the show', text, (lang, text))

    def test_4_ja_kanji(self):                             # 日文漢字不轉繁體、詞不切開
        L = [x['lines'][0] for x in self.with_lang('ja', [self.words(21.0, list('今日は動画編集の画質と学習の話を会社でします'))])]
        self.assertEqual(''.join(L).replace(' ', ''), '今日は動画編集の画質と学習の話を会社でします', L)

    def test_5_relang(self):                               # 改語言：只重新斷句／重新聽寫（清掉舊聽寫與步驟紀錄），--swap 換得回來
        d = tempfile.mkdtemp(dir=self.tmp); P = os.path.join(d, 'p'); self.build(); shutil.copytree(self.proj, P)
        def run(*a, req=None):
            a = list(a)
            if req is not None:
                p = os.path.join(d, 'req.json')
                with open(p, 'w', encoding='utf-8') as f: json.dump(req, f)
                a.append(p)
            r = subprocess.run([PY, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'sub_reuse.py'), '--project', P] + a, capture_output=True, text=True, encoding='utf-8', env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))
            return json.loads(r.stdout.strip().splitlines()[-1])
        def read(rel):
            with open(os.path.join(P, rel), 'rb') as f: return f.read()
        with open(os.path.join(P, 'run_state.json'), 'w', encoding='utf-8') as f: json.dump({'steps': {k: {'state': 'done'} for k in ('transcript', 'switch', 'apply_cuts', 'captions')}}, f)
        before = read('captions/captions_cues.json'); tx = read('talk/transcript_講話者1.json')
        j = run('--lang', req={'lang': 'ja', 'redo': False}); self.assertTrue(j.get('ok') and j['n'] > 0, j); self.assertEqual(json.loads(read('project.json'))['language'], 'ja')
        self.assertEqual(read('talk/transcript_講話者1.json'), tx)
        k = run('--lang', req={'lang': 'en', 'redo': True}); self.assertTrue(k.get('ok'), k)
        self.assertFalse(os.path.exists(os.path.join(P, 'talk', 'transcript_講話者1.json'))); self.assertFalse(os.path.exists(os.path.join(P, 'captions', 'captions_cues.json')))
        self.assertEqual(json.loads(read('run_state.json'))['steps'], {})
        u = run('--swap', str(k['snap'])); self.assertTrue(u.get('ok'), u); self.assertEqual(json.loads(read('project.json'))['language'], 'ja'); self.assertEqual(read('talk/transcript_講話者1.json'), tx)
        self.assertEqual(run('--lang', req={'lang': 'xx'}).get('error'), 'usage'); self.assertTrue(before)


class MinShow(unittest.TestCase):
    def test_hold_min(self):
        L = [{'s': 0.0, 'e': 0.3, 'r1': 0.35}, {'s': 2.0, 'e': 2.2}, {'s': 2.3, 'e': 2.5}, {'s': 3.0, 'e': 3.2, 'tm': True}, {'s': 5.0, 'e': 5.2}]
        CS.hold_min(L, lambda c: c.get('tm'), 5.4)
        self.assertEqual([c['e'] for c in L], [0.7, 2.28, 2.98, 3.2, 5.4])   # 有空檔延到 0.7；貼著下一條只到它前 0.02；手動不動；不超過片尾
        self.assertEqual(L[0]['r1'], 0.75)

    def test_reuse_keeps_manual(self):
        import sub_reuse as SR
        mk = lambda s, **k: dict({'s': s, 'e': s + 0.3, 'who': 'A', 'text': '對', 'wk': [[s, s + 0.3, '對']], 'st': 'moved'}, **k)
        r = SR.timeline([mk(1.0), mk(3.0, tm=True)], 10.0)
        self.assertEqual([c['e'] for c in r], [1.7, 3.3])


# new_project.py 是腳本（import 時會跑 CLI 解析）：只拿 sub_project 這個函式出來測
import types
_src = open(os.path.join(ROOT, 'core', 'new_project.py'), encoding='utf-8').read()
_shim = types.ModuleType('new_project_sub_shim'); _shim.__file__ = os.path.join(ROOT, 'core', 'new_project.py')
_old = sys.argv; sys.argv = ['new_project.py', '--sub', '__none__']
try:
    exec(compile(_src.split("\nif arg('--sub'):")[0], _shim.__file__, 'exec'), _shim.__dict__)
finally: sys.argv = _old
sys.modules['new_project_sub_shim'] = _shim

if __name__ == '__main__':
    r = unittest.main(exit=False, verbosity=1).result
    print(('✓ 字幕版面（subui1）%d 項通過' % r.testsRun) if r.wasSuccessful() else '✗ 字幕版面（subui1）有失敗'); sys.exit(0 if r.wasSuccessful() else 1)
