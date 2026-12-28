"""還沒按過「自動切換機位」就手動剪（剪輯在 talk/cutlist_manual.json，沒有 speaker_switch/cutlist_final.json）：字幕與其他產物要跟影片用同一份剪輯清單。
python -I -X utf8 tests/test_capcut.py   （需要 numpy、Pillow、ffmpeg）
夾具：30 秒合成影片、7 句話（每 4 秒一句），在逐字稿剪掉第 3、4 句（跟 App 的 manualCut 寫同樣的檔）。以前影片有剪、字幕 7 句全在，第 5 句晚將近 10 秒。
切機位、套用剪輯、輸出都真的跑。"""
import json, os, re, shutil, subprocess, sys, tempfile, time, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); CORE = os.path.join(ROOT, 'core')
sys.path[:0] = [CORE, os.path.join(ROOT, 'tests')]
import common as C, cutmap
import pubtree
PY = sys.executable; FF = C.load_tools().get('ffmpeg', 'ffmpeg')
LINES = ['一一一一', '二二二二', '三三三三', '四四四四', '五五五五', '六六六六', '七七七七']; CUT = (9.0, 15.0)
SHELVED = ['core/%s.py' % x for x in ('media_search', 'chapters', 'auto_zoom', 'thumb_pick', 'broll_plan')]      # 擱置的腳本：公開樹沒有就略過；私有樹缺檔＝紅


def jw(p, o): os.makedirs(os.path.dirname(p), exist_ok=True); json.dump(o, open(p, 'w', encoding='utf-8'), ensure_ascii=False)
def jr(*p): return json.load(open(os.path.join(*p), encoding='utf-8-sig'))
def rd(*p): return open(os.path.join(*p), encoding='utf-8-sig').read()


def core(script, proj, *a, ok=True):
    r = subprocess.run([PY, '-I', '-X', 'utf8', os.path.join(CORE, script), '--project', proj] + list(a), capture_output=True, text=True, encoding='utf-8', errors='replace', cwd=ROOT, env=dict(os.environ, EDITDESK_REEL_ENC='cpu', PYTHONUTF8='1'))
    if ok and r.returncode: raise AssertionError('%s %s：%s' % (script, a, (r.stdout + r.stderr)[-1500:]))
    return r


def srt(txt):
    """SRT → [(起秒, 字)]"""
    sec = lambda x: sum(float(v) * k for v, k in zip(x.replace(',', '.').split(':'), (3600, 60, 1)))
    return [(sec(b.split('\n')[1].split(' --> ')[0]), b.split('\n')[2]) for b in txt.strip().replace('\r', '').split('\n\n') if b.count('\n') >= 2]


def ass(txt): return [(sum(float(v) * k for v, k in zip(l.split(',')[1].split(':'), (3600, 60, 1))), re.sub(r'\{.*?\}', '', l.split(',', 9)[9]).strip()) for l in txt.splitlines() if l.startswith('Dialogue')]


class Base(unittest.TestCase):
    N = 2
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp(prefix='capcut_'); cls.m = os.path.join(cls.d, 'm'); os.makedirs(cls.m)
        for i, c in enumerate('AB'[:cls.N]):             # 甲講 1、3、5、7 句，乙講 2、4、6 句（單機＝都是甲）
            on = 'between(mod(t,%d),%d,%d)' % (4 * cls.N, 1 + 4 * i, 3 + 4 * i)
            subprocess.run([FF, '-v', 'error', '-y', '-threads', '2', '-f', 'lavfi', '-i', 'testsrc=s=320x180:r=24:d=30', '-f', 'lavfi', '-i', "aevalsrc='0.3*sin(2*PI*%d*t)*%s':s=48000:d=30" % (300 + 200 * i, on),
                            '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', os.path.join(cls.m, c + '.mp4')], check=True)
        cls.base = os.path.join(cls.d, 'base'); cls.make(cls.base)

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.d, ignore_errors=True)

    @classmethod
    def make(cls, p):
        for x in ('talk', 'captions', 'exports'): os.makedirs(os.path.join(p, x))
        spk = [{'name': '甲乙'[i], 'camera': 'AB'[i] + '.mp4', 'camera_offset_s': 0.0, 'audio': {'file': os.path.join(cls.m, 'AB'[i] + '.mp4')}} for i in range(cls.N)]
        jw(os.path.join(p, 'project.json'), {'name': 't', 'mode': '訪談長片', 'language': 'zh', 'output': {'width': 320, 'height': 180, 'fps_num': 24, 'fps_den': 1}, 'media': {'dir': cls.m, 'glob': '*.mp4'},
            'podcast': {'start_s': 0.0, 'speakers': spk, 'main_audio': {'file': os.path.join(cls.m, 'A.mp4'), 'offset_s': 0.0}}, 'deliver': {'project': {'targets': ['premiere', 'fcp']}},
            'talk': {'chapters': {'min_s': 3, 'max_s': 6, 'title_source': '第一句'}, 'zoom': {'trigger': '關鍵字', 'keywords': '五', 'min_gap_s': 1, 'hold_min_s': 0.5}}})
        for i in range(cls.N):
            jw(os.path.join(p, 'talk', 'transcript_%s.json' % '甲乙'[i]), [{'s': 1 + 4 * k, 'e': 3 + 4 * k, 't': t, 'w': [[1 + 4 * k + .5 * j, 1.5 + 4 * k + .5 * j, ch] for j, ch in enumerate(t)]} for k, t in enumerate(LINES) if k % cls.N == i])
        jw(os.path.join(p, 'talk', 'lv_main.json'), [-20.0 if (i * .02 - 1) % 4 < 2 else -70.0 for i in range(1500)])
        core('edl_build.py', p); core('caption_build.py', p, '--srt', '--timeline')

    def proj(self, name, cut=True):
        p = os.path.join(self.d, name); shutil.copytree(self.base, p)
        if cut: self.cut(p, 'manual_cuts_raw.json')
        return p

    def cut(self, p, f, captions=True):
        jw(os.path.join(p, 'talk', f), [{'src_a': CUT[0], 'src_b': CUT[1], 'action': 'remove', 'source': 'manual', 'text': '三三三三四四四四', 'from': 'transcript'}]); core('apply_cuts.py', p)
        if captions: core('caption_build.py', p, '--srt', '--timeline')

    def want(self, p):
        """照輸出影片用的那份剪輯清單自己算：[(起秒, 字)]（不經過 CutMap）"""
        cl = jr(C.final_cutlist(p)); out = []; pos = 0
        for c in cl['clips']:
            a = float(c['src_s']); b = a + c['frames'] / 24
            for k, t in enumerate(LINES):
                if a <= 1 + 4 * k + .25 < b: out.append((pos / 24 + 1 + 4 * k - a, t))
            pos += c['frames']
        return out

    def same(self, got, want, what):
        self.assertEqual([t for _, t in got], [t for _, t in want], what)
        for (a, t), (b, _) in zip(got, want): self.assertAlmostEqual(a, b, delta=0.12, msg='%s「%s」' % (what, t))


class RawCut(Base):
    """多機"""
    def test_captions_follow_manual_cut(self):
        p = self.proj('cap'); self.assertFalse(os.path.exists(os.path.join(p, 'speaker_switch', 'cutlist_final.json')))
        W = self.want(p); self.assertEqual([t for _, t in W], [LINES[i] for i in (0, 1, 4, 5, 6)]); self.assertLess(W[2][0], 8.0)
        self.same(srt(rd(p, 'captions', 'captions.srt')), W, 'captions.srt'); self.same(ass(rd(p, 'captions', 'captions.ass')), W, '監視器字幕')
        for fmt in ('srt', 'vtt'):
            j = json.loads(core('caption_style.py', p, '--sub-export', fmt, '--exists', 'overwrite').stdout.strip().splitlines()[-1]); s = rd(j['path'])
            self.assertNotIn('三', s); self.assertNotIn('四', s); self.assertIn('五五五五', s)
        self.assertEqual([m['cut'] for m in sorted(jr(p, 'captions', 'captions_master.json'), key=lambda m: m['ws'])], ['', '', 'full', 'full', '', '', ''])   # 逐字稿面板：剪掉的仍看得到、標成剪掉

    def test_start_offset(self):
        """設了節目起點（podcast.start_s）、還沒切機位：原始剪輯清單從 0 開始，字幕也要從 0 算（以前整份早 start_s 秒）"""
        p = self.proj('start', cut=False); s = jr(p, 'project.json'); s['podcast']['start_s'] = 0.5; jw(os.path.join(p, 'project.json'), s); core('caption_build.py', p, '--srt', '--timeline')
        self.same(srt(rd(p, 'captions', 'captions.srt')), self.want(p), '節目起點'); self.assertAlmostEqual(srt(rd(p, 'captions', 'captions.srt'))[0][0], 1.0, delta=0.12)

    def test_handoff_and_burned_captions(self):
        p = self.proj('out'); W = self.want(p); core('export_handoff.py', p); E = os.path.join(p, 'exports'); fs = os.listdir(E)
        self.same(srt(rd(E, next(f for f in fs if f.endswith('_captions.srt')))), W, '交棒 SRT'); self.same(ass(rd(E, next(f for f in fs if f.endswith('_captions.ass')))), W, '交棒 ASS')
        core('export_mp4.py', p, '--out', os.path.join(self.d, 'o%d.mp4' % self.N), '--limit', '99')
        b = [os.path.join(a, 'burn.ass') for a, _, f in os.walk(p) if 'burn.ass' in f]; self.assertEqual(len(b), 1); self.same(ass(rd(b[0])), W, '燒進影片的字幕')

    @unittest.skipIf(any(map(pubtree.missing, SHELVED)), '公開樹沒有擱置的腳本（匯出時排除）')
    def test_other_users_of_the_cutlist(self):
        p = self.proj('misc'); W = dict((t, a) for a, t in self.want(p)); tot = sum(c['frames'] for c in jr(p, 'talk', 'cutlist_manual.json')['clips']) / 24
        core('media_search.py', p, '--query', '五,三'); H = {h['query']: h for h in jr(p, 'search', '五+三.json')['hits']}
        self.assertAlmostEqual(H['五']['tl_s'], W[LINES[4]], delta=0.05); self.assertFalse(H['三']['kept'])
        core('chapters.py', p); ch = jr(p, 'talk', 'chapters.json'); ch = ch.get('chapters') if isinstance(ch, dict) else ch
        self.assertGreater(len(ch), 1); self.assertTrue(all(c['tl_s'] <= tot for c in ch), ch)
        mk = jr(p, 'talk', 'cutlist_manual.json')['markers']; self.assertTrue({'SEARCH', 'CHAPTER'} <= {m['kind'] for m in mk}, mk)
        core('auto_zoom.py', p); z = jr(p, 'talk', 'zoom_plan.json')['zooms']; self.assertEqual(len(z), 1); self.assertTrue(-0.05 <= z[0]['tl_s'] - W[LINES[4]] <= 1.55, z)   # 第一個「五」離接點不到 0.5 秒就取下一個字
        core('thumb_pick.py', p); cs = jr(p, 'thumbs', 'candidates.json')['candidates']; self.assertTrue(cs); self.assertTrue(all(c['tl_s'] < tot for c in cs), cs)
        os.makedirs(os.path.join(self.d, 'br'), exist_ok=True); shutil.copy(os.path.join(self.m, 'A.mp4'), os.path.join(self.d, 'br', '五五.mp4'))
        s = jr(p, 'project.json'); s['talk']['broll'] = {'dir': os.path.join(self.d, 'br'), 'min_s': 0.5, 'avoid_cut_s': 0}; jw(os.path.join(p, 'project.json'), s); core('broll_plan.py', p)
        ov = jr(p, 'talk', 'broll_plan.json')['overlays']; self.assertEqual(len(ov), 1); self.assertAlmostEqual(ov[0]['tl_s'], W[LINES[4]] + 0.3, delta=0.05)
        self.assertEqual(sum(c['frames'] for c in jr(p, 'talk', 'cutlist_manual.json')['clips']) / 24, tot)      # 變焦切段不改總長

    def test_marker_table_length_and_stale(self):
        p = self.proj('info'); f = os.path.join(p, 'talk', 'cutlist_manual.json'); q = jr(f); q.setdefault('markers', []).append({'t_s': 1.0, 'kind': 'SEARCH', 'note': '五五五五'}); jw(f, q); j = json.loads(core('export_info.py', p, '--markers-csv').stdout.strip().splitlines()[-1]); self.assertTrue(j.get('ok'), j); self.assertIn('五五五五', rd(j['file']))
        info = lambda: json.loads(core('export_info.py', p).stdout.strip().splitlines()[-1])
        self.assertAlmostEqual(info()['pub']['total_s'], sum(c['frames'] for c in jr(p, 'talk', 'cutlist_manual.json')['clips']) / 24, delta=0.01)
        now = time.time(); x = os.path.join(p, 'exports', 't_premiere.xml'); open(x, 'w').write('<xmeml/>'); cl = os.path.join(p, 'talk', 'cutlist_manual.json')
        for a, _, f in os.walk(os.path.join(p, 'captions')):
            for n in f: os.utime(os.path.join(a, n), (now - 400, now - 400))
        import caption_proof
        for t, state in ((now - 300, 'done'), (now - 10, 'stale')):
            os.utime(cl, (t, t)); os.utime(x, (now - 100, now - 100))
            self.assertEqual(next(i for i in info()['items'] if i['key'] == 'project')['state'], state); self.assertEqual(caption_proof.handoff_old(p), state == 'stale')

    def test_broken_list_names_the_right_file(self):
        p = self.proj('bad'); open(os.path.join(p, 'talk', 'cutlist_manual.json'), 'w').write('{"clips": ['); r = core('caption_build.py', p, '--srt', '--timeline', ok=False)
        self.assertNotEqual(r.returncode, 0); self.assertIn('talk/cutlist_manual.json', r.stdout + r.stderr); self.assertNotIn('Traceback', r.stdout + r.stderr)

    def test_old_captions_are_detected(self):
        """舊版做壞的字幕（剪了、字幕沒跟）：開專案時要認得出來；沒剪的、剛重產的、手動調過時間的不能誤報"""
        p = self.proj('old', cut=False); self.assertFalse(self.old(p)); self.cut(p, 'manual_cuts_raw.json', captions=False); self.assertTrue(self.old(p))
        core('caption_build.py', p, '--srt', '--timeline'); self.assertFalse(self.old(p))
        ws = jr(p, 'captions', 'captions_cues.json')[2]; jw(os.path.join(p, 'captions', 'timing.json'), [{'who': ws['who'][0], 'ws': ws['ws'], 'r0': ws['r0'] - 0.6, 'r1': ws['r1'] + 0.9}]); core('caption_build.py', p, '--srt', '--timeline'); self.assertFalse(self.old(p))

    def old(self, p): return bool(json.loads(core('caption_style.py', p, '--ass', '--cues').stdout.strip().splitlines()[-1]).get('cut_old'))


@pubtree.skip_if_missing('core/speaker_switch.py')      # 保密模組，公開樹沒有；私有樹缺檔＝紅
class ThenSwitch(Base):
    """先手動剪、之後才切機位：切之前、之後，字幕都要跟影片同一份剪輯"""
    def test_group_camswitch(self):
        p = self.proj('sw'); self.same(srt(rd(p, 'captions', 'captions.srt')), self.want(p), '切之前')
        core('run_pipeline.py', p, '--group', 'camswitch'); self.assertTrue(C.final_cutlist(p).endswith('cutlist_final.json'))
        self.same(srt(rd(p, 'captions', 'captions.srt')), self.want(p), '切之後'); self.assertNotIn('captions_retime', jr(p, 'run_state.json'))
        self.cut(p, 'manual_cuts.json'); W = self.want(p); self.assertEqual(len(W), 5); self.same(srt(rd(p, 'captions', 'captions.srt')), W, '切完再剪')

    def test_queue_switch_then_export(self):
        p = self.proj('q'); s = jr(p, 'run_state.json') if os.path.exists(os.path.join(p, 'run_state.json')) else {'mode': 'talk', 'steps': {}}
        core('run_pipeline.py', p, '--queue', 'camswitch,project'); st = jr(p, 'run_state.json'); self.assertEqual(st['queue']['state'], 'done', st)
        E = os.path.join(p, 'exports'); self.same(srt(rd(E, next(f for f in os.listdir(E) if f.endswith('_captions.srt')))), self.want(p), '排隊切機位＋匯出：交棒字幕')

    def test_stopped_between_switch_and_apply(self):
        """切完機位、套用剪輯之前就停了：下次補做"""
        p = self.proj('half'); core('run_pipeline.py', p, '--only', 'switch'); core('run_pipeline.py', p, '--only', 'apply_cuts'); self.same(srt(rd(p, 'captions', 'captions.srt')), self.want(p), '分兩次跑')

    PLAN = [{'src_a': CUT[0], 'src_b': CUT[1], 'action': 'remove'}]
    def out_srt(self, p): E = os.path.join(p, 'exports'); return srt(rd(E, next(f for f in os.listdir(E) if f.endswith('_captions.srt'))))

    def test_trimmed_before_switch(self):
        """切機位之前按過「移除贅字」（talk/cut_plan.json）：還沒切時剪輯不套它，切完套用剪輯才剪 → 要在套用剪輯之後比對，不是切機位之後"""
        p = self.proj('trim', cut=False); jw(os.path.join(p, 'talk', 'cut_plan.json'), self.PLAN); core('caption_build.py', p, '--srt', '--timeline'); self.assertEqual(len(srt(rd(p, 'captions', 'captions.srt'))), 7)
        core('run_pipeline.py', p, '--queue', 'camswitch,project'); W = self.want(p); self.assertEqual(len(W), 5); self.same(self.out_srt(p), W, '交棒字幕'); self.assertFalse({'captions_retime', 'captions_check'} & set(jr(p, 'run_state.json')))

    def test_trimmed_before_switch_in_two_runs(self):
        p = self.proj('trim2', cut=False); jw(os.path.join(p, 'talk', 'cut_plan.json'), self.PLAN); core('caption_build.py', p, '--srt', '--timeline')
        core('run_pipeline.py', p, '--only', 'switch'); core('run_pipeline.py', p, '--only', 'apply_cuts'); W = self.want(p); self.assertEqual(len(W), 5); self.same(srt(rd(p, 'captions', 'captions.srt')), W, '分兩次跑'); self.assertFalse({'captions_retime', 'captions_check'} & set(jr(p, 'run_state.json')))

    STOP = {'compare': "import cutmap; cutmap.captions_old = lambda *a, **k: os._exit(9)",                    # 套用剪輯做完、開始比字幕的那一刻
            'captions': "sv = m.save_state\ndef save(st):\n    sv(st)\n    if st['steps'].get('captions', {}).get('state') == 'running': os._exit(9)\nm.save_state = save"}      # 字幕重產已經開始、還沒做完
    def stopped(self, name, where):
        """切機位＋交棒跑到一半，整個流程當場結束（結束碼 9）；回專案"""
        p = self.proj(name, cut=False); jw(os.path.join(p, 'talk', 'cut_plan.json'), self.PLAN); core('caption_build.py', p, '--srt', '--timeline'); f = os.path.join(CORE, 'run_pipeline.py')
        code = 'import importlib.util, os, sys\nsys.path.insert(0, %r); sys.argv = [%r, "--project", %r, "--queue", "camswitch,project"]\nz = importlib.util.spec_from_file_location("run_pipeline", sys.argv[0]); m = importlib.util.module_from_spec(z); z.loader.exec_module(m)\n%s\nm.main()' % (CORE, f, p, self.STOP[where])
        r = subprocess.run([PY, '-I', '-X', 'utf8', '-c', code], capture_output=True, text=True, encoding='utf-8', errors='replace', cwd=ROOT, env=dict(os.environ, EDITDESK_REEL_ENC='cpu', PYTHONUTF8='1')); self.assertEqual(r.returncode, 9, (r.stdout + r.stderr)[-900:])
        self.assertEqual(jr(p, 'run_state.json')['steps']['apply_cuts']['state'], 'done'); self.assertEqual(os.listdir(os.path.join(p, 'exports')), []); self.assertEqual(len(srt(rd(p, 'captions', 'captions.srt'))), 7); return p

    def resumed(self, where, runs):
        for k, a in enumerate(runs):
            p = self.stopped('%s%d' % (where, k), where); core('run_pipeline.py', p, *a); W = self.want(p); self.assertEqual(len(W), 5); self.same(self.out_srt(p), W, '停在 %s 之後 %s' % (where, a)); self.assertFalse({'captions_retime', 'captions_check'} & set(jr(p, 'run_state.json')))

    def test_stopped_before_the_compare(self):
        """套用剪輯做完、字幕還沒比完就停：續跑（同一份排隊、只排交棒、單獨按交棒）都要先比、先重產，不能交出舊字幕"""
        self.resumed('compare', (('--queue', 'camswitch,project'), ('--queue', 'project'), ('--only', 'project')))

    def test_stopped_while_rebuilding_captions(self):
        """字幕重產到一半停：續跑要補做，排在交棒之前"""
        self.resumed('captions', (('--queue', 'camswitch,project'), ('--only', 'project')))

    def test_broken_caption_files_do_not_kill_the_flow(self):
        """字幕檔有怪值／寫到一半：比不出來就重產，流程不能當掉、不能交出舊字幕"""
        def bad(p, k): f = os.path.join(p, 'captions', 'captions_cues.json'); q = jr(f); q[0].update({'who': []} if k == 'who' else {'wk': [w[:1] for w in q[0]['wk']]}); jw(f, q)
        for k in ('who', 'wk', 'half'):
            p = self.proj('bad_' + k); open(os.path.join(p, 'captions', 'captions_cues.json'), 'w').write('[{"i": 1,') if k == 'half' else bad(p, k)
            core('run_pipeline.py', p, '--queue', 'camswitch,project'); self.assertEqual(jr(p, 'run_state.json')['queue']['state'], 'done', k); self.same(self.out_srt(p), self.want(p), k)

    def test_hand_edits_survive_the_first_switch(self):
        """改過的字（含會被簡轉繁動到的）、隱藏的條，第一次切機位重產後都要在"""
        p = self.proj('edit', cut=False); q = jr(p, 'captions', 'captions_cues.json'); f = os.path.join(p, 'req.json'); jw(f, {'op': 'cue', 'speaker': q[0]['who'][0], 'toks': q[0]['wk'], 'text': '台灣西西里'}); core('transcript_edit.py', p, '--file', f)
        jw(os.path.join(p, 'captions', 'timing.json'), [{'who': q[1]['who'][0], 'ws': q[1]['ws'], 'hide': True}]); self.cut(p, 'manual_cuts_raw.json'); core('run_pipeline.py', p, '--queue', 'camswitch,project')
        self.assertEqual([t for _, t in self.out_srt(p)], ['台灣西西里'] + LINES[2:])

    def test_switched_project_ignores_raw_list(self):
        """切過機位的專案：talk/cutlist_manual.json 還在，也一律用正式那份（輸出跟以前一樣）"""
        p = self.proj('both'); core('run_pipeline.py', p, '--group', 'camswitch'); self.assertTrue(os.path.exists(os.path.join(p, 'talk', 'cutlist_manual.json')))
        spec = C.load_spec(p); f = os.path.join(p, 'speaker_switch', 'cutlist_final.json'); self.assertEqual(cutmap.CutMap(p, spec).path, f); self.assertEqual(cutmap.CutMap(p, spec, f).path, f)
        os.remove(f); self.assertEqual(cutmap.CutMap(p, spec).path, os.path.join(p, 'speaker_switch', 'cutlist.json'))      # 切完、還沒套用：照舊退回切機位的清單


class OneCam(RawCut):
    """單機"""
    N = 1


if __name__ == '__main__':
    unittest.main()
