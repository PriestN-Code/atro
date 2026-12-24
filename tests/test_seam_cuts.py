"""77fix7（2026-12-24）：總混音是續錄相機的聲音、重跑對齊後接縫的位置變了 → 看畫面剪的、手選機位、剪刀、拖接點都要跟字一樣逐段移。
python -I -X utf8 tests/test_seam_cuts.py            （約 1 分鐘；要 numpy、ffmpeg；SYNC_CORE=<別版的 core> 可拿舊版來比）
現場 100 秒：全景 W1＝0～40、停錄 15 秒、W2＝55～100；甲、乙的麥從 2.5 秒一直錄到底。-76 對齊過的樣子：錄音機 0 秒＝麥的開頭。
clock：拍攝時間不準，-76 把兩支直接相接（W2 的內容早 15 秒）；good：-76 就留對空檔；rec：總混音是錄音機單一長檔。"""
import json, os, shutil, subprocess, sys, tempfile, unittest
import numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE = os.environ.get('SYNC_CORE') or os.path.join(ROOT, 'core')
sys.path.insert(0, CORE); sys.path.insert(0, os.path.join(ROOT, 'tests'))
import common as C
from test_rec_join import wav, sh, FF, SR
END, CUT, BACK, MS = 100.0, 40.0, 55.0, 2.5
A, B = (10.0, 12.0), (70.0, 73.0)                      # 第 1 支、第 2 支裡的一段（現場秒）


def jr(*p): return json.load(open(os.path.join(*p), encoding='utf-8'))
def jw(x, *p): os.makedirs(os.path.dirname(os.path.join(*p)), exist_ok=True); json.dump(x, open(os.path.join(*p), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


def field(seed):
    r = np.random.default_rng(seed); x = np.zeros(int(END * SR)); t = 1.0
    while t < END - 3:
        n = int(r.uniform(0.5, 1.4) * SR); x[int(t * SR):int(t * SR) + n] += np.sin(2 * np.pi * r.uniform(150, 900) * np.arange(n) / SR) * np.repeat(r.uniform(0.3, 1.0, n // 800 + 1), 800)[:n] * 0.35; t += n / SR + r.uniform(0.5, 2.0)
    return x


class Base(unittest.TestCase):
    kind = 'clock'

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='seam_'); cls.m = M = os.path.join(cls.tmp, 'm'); os.makedirs(M); a, b = field(1), field(2); nz = lambda s: np.random.default_rng(s).normal(0, 0.0008, len(a)); w = 0.5 * (a + b) + nz(3)
        for n, x, y, ct in (('W1', 0.0, CUT, 0), ('W2', BACK, END, BACK if cls.kind == 'good' else CUT)):
            t = os.path.join(M, 't.wav'); wav(t, [w[int(x * SR):int(y * SR)]])
            sh([FF, '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=gray:s=64x36:r=24:d=%g' % (y - x), '-i', t, '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'pcm_s16le', '-metadata', 'creation_time=2026-11-20T10:%02d:%02dZ' % divmod(int(ct), 60), os.path.join(M, n + '.mov')]); os.remove(t)
        for n, x, s in (('A', a + 0.12 * b, 4), ('B', b + 0.12 * a, 5)): wav(os.path.join(M, n + '.wav'), [(x + nz(s))[int(MS * SR):]])
        if cls.kind == 'rec': wav(os.path.join(M, 'R.wav'), [0.45 * (a + b) + nz(6)])
        cls.p = os.path.join(cls.tmp, 'p'); os.makedirs(os.path.join(cls.p, 'talk')); full = lambda n: os.path.join(M, n).replace('\\', '/')
        S = {'name': 'old', 'mode': '訪談', 'language': 'zh', 'media': {'dir': M}, 'output': {'width': 64, 'height': 36, 'fps_num': 24, 'fps_den': 1},
             'podcast': {'main_audio': {'file': full('R.wav' if cls.kind == 'rec' else 'W1.mov'), 'offset_s': MS}, 'wide': {'camera': 'W1.mov', 'offset_s': MS}, 'speakers': [], 'cameras': [{'file': 'W2.mov', 'role': 'more', 'of': 'W1.mov', 'offset_s': cls.old_w2()}], 'start_s': -MS}}
        if cls.kind != 'rec':                          # -76 接好的樣子：沒有別台可以比＝直接相接；good 自己補 15 秒
            C.cam_join(S, cls.p, lambda m: None); pc = S['podcast']; pc['main_audio']['offset_s'] = pc['wide']['offset_s'] = MS; pc['cameras'][0]['offset_s'] = cls.old_w2(); j = pc['cam_joins'][0]; assert j['gaps'] == [0.0], j
            if cls.kind == 'good': j.update(gaps=[BACK - CUT], starts=[0.0, BACK])
        S['podcast']['speakers'] = [{'name': n, 'camera': '', 'audio': {'file': full(f + '.wav'), 'offset_s': 0}} for n, f in (('甲', 'A'), ('乙', 'B'))]
        jw(S, cls.p, 'project.json'); cls.old = staticmethod(lambda t: round(t - MS - (BACK - CUT if t >= BACK and cls.kind == 'clock' else 0), 3))
        cls.fill(cls.p); cls.p0 = os.path.join(cls.tmp, 'p0'); shutil.copytree(cls.p, cls.p0); cls.log0 = cls.sync(cls.p)

    @classmethod
    def old_w2(cls): return MS - (CUT if cls.kind == 'clock' else BACK)

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def fill(cls, p):
        """-76 專案裡手動做過的每一種東西，第 1 支、第 2 支各一份"""
        o = cls.old; seg = lambda r, **k: dict({'src_a': o(r[0]), 'src_b': o(r[1])}, **k); w = lambda t, x: {'s': o(t), 'e': round(o(t) + 0.8, 3), 't': x, 'w': [[o(t), round(o(t) + 0.8, 3), x]]}
        T = os.path.join(p, 'talk'); mix = [w(8.0, '第一支'), w(75.0, '第二支')]; jw(mix, T, 'transcript_mix.json'); jw([dict(mix[0]), dict(mix[1], t='改過', w=[mix[1]['w'][0][:2] + ['改過']])], T, 'transcript_甲.json'); jw([], T, 'transcript_乙.json')
        cut = lambda r, how, **k: seg(r, action='remove', source='manual', how=how, **k)
        jw([cut(r, h, **k) for r in (A, B) for h, k in (('選字', {}), ('看畫面', {'exact': True}))] + [cut((30.0, 60.0), '跨接縫', exact=True), cut((37.0, 40.0), '剛好到接縫', exact=True), cut((55.0, 57.0), '剛好從接縫開始', exact=True)] + [seg(B, action='keep', source='manual', how='加回')], T, 'manual_cuts.json')
        S = jr(p, 'project.json'); S.setdefault('talk', {})['apply'] = {'overrides': [seg(A, cam='wide', seam=1), seg(B, cam='wide', seam=1, repl=[[0, seg(B, cam='甲', seam=1)]])]}; jw(S, p, 'project.json')
        jw([{'op': 'roll', 'clip': 1, 'delta': 3, 'src': o(A[0]), 'cams': ['wide', '甲']}, {'op': 'split', 'clip': 2, 'new': 3, 'at': 9, 'src': o(71.0), 'cam': 'wide'}, {'op': 'roll', 'clip': 4, 'delta': 3, 'src': o(B[0]), 'cams': ['wide', '甲']}], p, 'speaker_switch', 'timeline_edits.json')
        n = int(round((o(END) + MS) * 24)); L = {'start_s': -MS, 'clips': [{'id': 1, 'camera': 'wide', 'source': 'W1.mov', 'in_s': 0.0, 'src_s': -MS, 'frames': n}], 'audio_pieces': [{'src_s': -MS, 'frames': n}]}
        for f in ('cutlist.json', 'cutlist_final.json'): jw(dict(L, own_ov=S['talk']['apply']['overrides']), p, 'speaker_switch', f)
        jw({'mode': 'talk', 'steps': {k: {'state': 'done'} for k in ('setup', 'sync', 'transcript', 'switch')}}, p, 'run_state.json')

    @classmethod
    def sync(cls, p):
        r = subprocess.run([sys.executable, '-W', 'ignore', '-X', 'utf8', os.path.join(CORE, 'run_pipeline.py'), '--project', p, '--only', 'sync'], capture_output=True, text=True, encoding='utf-8', errors='replace', env=dict(os.environ, HOME=cls.tmp, PYTHONDONTWRITEBYTECODE='1', EDITDESK_NO_VLM='1'))
        f = os.path.join(p, 'run_logs', 'sync.log'); cls.log = (open(f, encoding='utf-8', errors='replace').read() if os.path.exists(f) else '') + r.stdout[-1500:] + r.stderr[-1500:]; return cls.log

    def again(self, q=None): q = q or self.copy(); self.sync(q); return q

    def before(self, tag='_b'): return self.copy(self.p0, tag)      # 還沒用 -77 對齊的那份

    def copy(self, src=None, tag=''):
        src = src or self.p; q = os.path.join(self.tmp, 'c_' + self._testMethodName + tag); shutil.rmtree(q, True); shutil.copytree(src, q)
        for d, _x, fs in os.walk(q):
            for f in fs:
                if f.endswith(('.json', '.src')):
                    x = os.path.join(d, f); s = open(x, encoding='utf-8').read(); s = s.replace(src + '/', q + '/').replace(self.p + '/', q + '/'); open(x, 'w', encoding='utf-8').write(s)
        return q

    def near(self, got, want, why=''):
        self.assertEqual(len(got), len(want), (why, got)); [self.assertAlmostEqual(g, w, delta=0.08, msg='%s %s 應為 %s' % (why, got, want)) for g, w in zip(got, want)]

    def times(self, p):
        """所有手動做的東西現在在哪（錄音機秒）"""
        ov = jr(p, 'project.json')['talk']['apply']['overrides']; c = {}
        for x in jr(p, 'talk', 'manual_cuts.json'): c.setdefault(x['how'], []).extend([x['src_a'], x['src_b']])
        return dict(c, 機位=[x[k] for x in ov for k in ('src_a', 'src_b')], 取代掉的=[ov[1]['repl'][0][1][k] for k in ('src_a', 'src_b')], 時間軸=[x['src'] for x in jr(p, 'speaker_switch', 'timeline_edits.json')], 字=[x['s'] for x in jr(p, 'talk', 'transcript_甲.json')])

    WANT = {'選字': A + B, '看畫面': A + B, '跨接縫': (30.0, 60.0), '剛好到接縫': (37.0, 40.0), '剛好從接縫開始': (55.0, 57.0), '加回': B, '機位': A + B, '取代掉的': B, '時間軸': (A[0], 71.0, B[0]), '字': (8.0, 75.0)}

    def check(self, p, **other):
        t = self.times(p); self.assertEqual(set(t), set(self.WANT))
        for k, w in dict(self.WANT, **other).items():
            with self.subTest(k): self.near(t[k], w, k)


class Clock(Base):
    """接縫從直接相接變成留空 15 秒，時間軸原點同時往前移 2.5 秒"""
    def test_everything_follows_its_own_file(self):
        self.assertIn('[%.1f]' % (BACK - CUT), str([round(x, 1) for x in jr(self.p, 'project.json')['podcast']['cam_joins'][0]['gaps']])); self.check(self.p); self.assertIn('cuts_unmoved=0', self.log0); self.assertNotIn(C.msg('retime.cutsUnmoved').split('{n}')[1], self.log0)

    def test_only_once(self):
        """再跑兩次對齊：不再移"""
        was = self.times(self.p); q = self.again(); self.assertEqual(self.times(q), was); self.again(q); self.assertEqual(self.times(q), was)

    def test_lists_are_remade(self):
        """切機位的清單是算出來的：標記從後面的步驟重做；換機位紀錄的副本跟著移，才不會被當成新加的"""
        self.assertEqual(jr(self.p, 'logic.json').get('stale_from'), 'cleanup'); self.assertEqual(jr(self.p, 'speaker_switch', 'cutlist_final.json')['own_ov'], jr(self.p, 'project.json')['talk']['apply']['overrides'])
        x = jr(self.p, 'speaker_switch', 'cutlist_final.json')['audio_pieces']; self.near([y['src_s'] for y in x], [0.0, BACK]); self.assertAlmostEqual(x[0]['frames'] / 24, CUT, delta=0.08)

    def test_words_interrupted(self):
        """剪口移好了、逐字稿平移那一步沒跑成：下次先接著移字，手動的不再移"""
        q = self.before(); run = lambda *a: subprocess.run([sys.executable, '-W', 'ignore', '-X', 'utf8', os.path.join(CORE, a[0]), '--project', q] + list(a[1:]), capture_output=True, text=True, encoding='utf-8', env=dict(os.environ, HOME=self.tmp, PYTHONDONTWRITEBYTECODE='1'))
        run('talk_transcribe_mix.py', '--retime'); r = run('av_sync.py', '--write'); self.assertEqual(r.returncode, 0, r.stderr[-800:]); self.near(self.times(q)['看畫面'], self.WANT['看畫面']); self.near(self.times(q)['字'], (5.5, 57.5)); self.assertTrue(jr(q, 'talk', 'time_map.json')['seam'])
        self.sync(q); self.check(q); self.assertNotIn('seam', jr(q, 'talk', 'time_map.json')); self.sync(q); self.check(q)

    def test_relisten_not_answered(self):
        """逐字稿等著重聽（沒有平移）：看畫面剪的照移；選逐字稿剪的留在原位、要講幾個；再跑一次不再移、不再講"""
        q = self.before(); subprocess.run([sys.executable, '-X', 'utf8', os.path.join(CORE, 'talk_transcribe_mix.py'), '--project', q, '--retime'], capture_output=True, env=dict(os.environ, HOME=self.tmp)); s = jr(q, 'talk', 'asr_sig.json'); jw(dict(s, content=[s['content'][0], 'y']), q, 'talk', 'asr_sig.json')
        log = self.sync(q); self.check(q, 選字=(10.0, 12.0, 55.0, 58.0), 字=(5.5, 57.5)); self.assertIn('cuts_unmoved=1', log); was = self.times(q); self.assertNotIn('cuts_unmoved=1', self.sync(q)); self.assertEqual(self.times(q), was)

    def test_whole_backup_put_back(self):
        """換回對齊前的整份自動存檔（平移紀錄也回去）再跑對齊：照備份移一次"""
        q, o = self.copy(), self.before('_o')
        for f in ('project.json', 'talk/manual_cuts.json', 'talk/transcript_mix.json', 'talk/transcript_甲.json', 'speaker_switch/timeline_edits.json'): shutil.copy2(os.path.join(o, *f.split('/')), os.path.join(q, *f.split('/')))
        s = open(os.path.join(q, 'project.json'), encoding='utf-8').read(); open(os.path.join(q, 'project.json'), 'w', encoding='utf-8').write(s.replace(o + '/', q + '/')); [os.remove(os.path.join(q, 'talk', f)) for f in ('asr_sig.json', 'cuts_shift.json')]
        self.sync(q); self.check(q)

    def test_camera_added_before_sync(self):
        """先加一台機位（那時就重接、接縫已經換過並存進專案）再對齊：手動的跟字都要從舊接縫移"""
        q = self.before(); shutil.copy2(os.path.join(self.m, 'W1.mov'), os.path.join(self.m, 'X.mov')); self.addCleanup(os.remove, os.path.join(self.m, 'X.mov'))
        r = subprocess.run([sys.executable, '-X', 'utf8', os.path.join(CORE, 'cam_override.py'), '--project', q, '--set-track', json.dumps({'file': os.path.join(self.m, 'X.mov'), 'role': 'cam', 'speaker': '甲'})], capture_output=True, text=True, encoding='utf-8', env=dict(os.environ, HOME=self.tmp)); self.assertEqual(r.returncode, 0, r.stdout[-300:] + r.stderr[-600:])
        self.assertGreater(jr(q, 'project.json')['podcast']['cam_joins'][0]['gaps'][0], 14, '加機位時就重接了')
        self.sync(q); self.check(q); self.assertNotIn('was', jr(q, 'project.json')['podcast']['cam_joins'][0]); was = self.times(q); self.sync(q); self.assertEqual(self.times(q), was)

    def test_clip_appended_before_sync(self):
        """先加一支續錄（--append：那時就先拆、重接、存進專案）再對齊：一樣要從舊接縫移"""
        q = self.before(); f = os.path.join(self.m, 'W3.mov'); self.addCleanup(os.remove, f)
        sh([FF, '-nostdin', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=gray:s=64x36:r=24:d=8', '-f', 'lavfi', '-i', 'anoisesrc=d=8:a=0.002:r=%d' % SR, '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'pcm_s16le', '-ac', '1', '-metadata', 'creation_time=2026-11-20T10:03:00Z', f])
        r = subprocess.run([sys.executable, '-X', 'utf8', os.path.join(CORE, 'cam_override.py'), '--project', q, '--append', json.dumps([{'file': f, 'of': 'W1.mov'}])], capture_output=True, text=True, encoding='utf-8', env=dict(os.environ, HOME=self.tmp)); self.assertIn('"ok": true', r.stdout, r.stderr[-600:])
        j = jr(q, 'project.json')['podcast']['cam_joins'][0]; self.assertEqual(len(j['parts']), 3); self.assertGreater(j['gaps'][0], 14); self.sync(q); self.check(q); was = self.times(q); self.sync(q); self.assertEqual(self.times(q), was)

    def test_broken_then_camera_changed(self):
        """移到一半中斷、之後又改過機位的偏移才再對齊：還原重來，不能移兩次"""
        q = self.broken(1, '_x'); S = jr(q, 'project.json'); S['podcast']['cameras'].append({'file': 'gone.mov', 'offset_s': 3.0}); S['podcast']['speakers'][0]['audio']['offset_s'] = 0.01; jw(S, q, 'project.json'); self.sync(q); self.check(q)
        self.assertFalse([f for d in ('talk', 'speaker_switch') for f in os.listdir(os.path.join(q, d)) if '.move' in f or 'move_pending' in f])

    def test_write_broken_halfway(self):
        """移到一半中斷（第 n 個檔換不上去）、或移完還沒存 project.json 就中斷：重跑只移一次（原點與接縫一起）"""
        for n in (1, 3, 99):
            with self.subTest(n): q = self.broken(n, '_%d' % n); self.sync(q); self.check(q)

    def broken(self, n, tag):
        q = self.before(tag); code = "import sys, os, runpy; sys.path.insert(0, %r); import common as C; n = [0]; R, S = os.replace, C.save_json\ndef rep(a, b, *k):\n    if str(b).endswith(('manual_cuts.json', 'timeline_edits.json', 'cutlist.json', 'cutlist_final.json', 'cuts_shift.json')):\n        n[0] += 1\n        if n[0] > %d: os._exit(9)\n    return R(a, b, *k)\ndef sav(p, *a, **k):\n    if n[0] and str(p).endswith('project.json'): os._exit(9)\n    return S(p, *a, **k)\nos.replace, C.save_json = rep, sav\nsys.argv = ['av_sync.py', '--project', %r, '--write']; runpy.run_path(%r, run_name='__main__')" % (CORE, n, q, os.path.join(CORE, 'av_sync.py'))
        subprocess.run([sys.executable, '-X', 'utf8', os.path.join(CORE, 'talk_transcribe_mix.py'), '--project', q, '--retime'], capture_output=True, env=dict(os.environ, HOME=self.tmp))
        self.assertEqual(subprocess.run([sys.executable, '-X', 'utf8', '-c', code], capture_output=True, env=dict(os.environ, HOME=self.tmp)).returncode, 9); return q

    def test_whole_project_file_put_back(self):
        """整份 project.json 換回對齊前的（原點與接縫都是舊的）、其他檔都在新位置"""
        q, o = self.copy(), self.before('_o'); s = open(os.path.join(o, 'project.json'), encoding='utf-8').read(); open(os.path.join(q, 'project.json'), 'w', encoding='utf-8').write(s.replace(o + '/', q + '/')); self.sync(q); self.check(q)

    def test_project_put_back_alone(self):
        """只有 project.json 換回對齊前的那份：它裡面的換機位要再移，已經移過的剪口不能再移"""
        q = self.copy(); S = jr(q, 'project.json'); pc = S['podcast']; j = pc['cam_joins'][0]; j.update(starts=[0.0, CUT], gaps=[0.0]); pc['cameras'][0]['offset_s'] = -CUT
        for x in S['talk']['apply']['overrides'][1:]:
            for y in [x, x['repl'][0][1]]: y.update(src_a=y['src_a'] - 15, src_b=y['src_b'] - 15)
        jw(S, q, 'project.json'); self.sync(q); self.check(q)


class Good(Base):
    kind = 'good'

    def test_nothing_but_the_origin_moves(self):
        self.check(self.p); self.assertFalse([x for x in jr(self.p, 'talk', 'cuts_shift.json') if 'seam' in x]); self.assertNotIn('seam', jr(self.p, 'talk', 'time_map.json'))


class Rec(Base):
    kind = 'rec'

    def test_nothing_but_the_origin_moves(self):
        self.check(self.p); self.assertFalse([x for x in jr(self.p, 'talk', 'cuts_shift.json') if 'seam' in x]); self.assertNotIn('seam', jr(self.p, 'talk', 'time_map.json'))


class Rule(unittest.TestCase):
    """不跑影音：換算規則"""
    O = {'parts': ['a', 'b', 'c'], 'at': [0.0, 45.0, 100.0], 'cut': [0.0, 0.0, 0.0], 'end': [40.0, 100.0, None]}      # a～b 停錄 5 秒、b～c 直接相接

    def op(self, *at, od=0.0): return C.seam_op(self.O, dict(self.O, at=list(at)), od)

    def test_first_file_was_the_wrong_one(self):
        """舊的把整串照第 2 支對上（第 1 支錯了 15 秒）、麥和講話者相機沒動（原點沒移）：第 2 支的不能動、第 1 支的移"""
        a, b = {'parts': ['a', 'b'], 'at': [15.0, 55.0], 'cut': [0.0, 0.0], 'end': [25.0, None]}, {'parts': ['a', 'b'], 'at': [0.0, 55.0], 'cut': [0.0, 0.0], 'end': [10.0, None]}
        op = C.seam_op(a, b, 0.0); self.assertEqual([C.seam_at(op, 70.0), C.seam_at(op, 20.0)], [70.0, 5.0]); op = C.seam_op(a, b, -15.0); self.assertEqual([C.seam_at(op, 55.0), C.seam_at(op, 5.0)], [70.0, 5.0], '原點已經移過 -15：第 2 支移回來')

    def test_cut_exactly_the_silence(self):
        """剛好剪掉整個停錄空檔（40～45）：空檔變短、變長都跟著；空檔沒了＝沒有東西可剪，留著提醒"""
        f = lambda *at: (lambda x: (C.seam_span(x, self.op(*at)), x['src_a'], x['src_b']))({'src_a': 40.0, 'src_b': 45.0})
        self.assertEqual([f(0.0, 60.0, 115.0), f(0.0, 42.0, 97.0), f(0.0, 40.0, 95.0)], [(True, 40.0, 60.0), (True, 40.0, 42.0), (False, 40.0, 45.0)])

    def test_measured_a_millisecond_apart(self):
        """b、c 之間有空檔、兩支都往後 15 秒但差 3 毫秒：空檔裡的照移"""
        o = dict(self.O, at=[0.0, 45.0, 110.0]); op = C.seam_op(o, dict(o, at=[0.0, 60.0, 125.003]), 0.0); self.assertAlmostEqual(C.seam_at(op, 105.0), 120.0, delta=0.01); self.assertAlmostEqual(C.seam_at(op, 107.0, True), 122.0, delta=0.01)

    def test_which_file(self):
        op = self.op(0.0, 60.0, 130.0); f = lambda t, e=False: C.seam_at(op, t, e); self.assertEqual([f(10.0), f(45.0), f(99.0), f(100.0), f(100.0, True), f(120.0)], [10.0, 60.0, 114.0, 130.0, 115.0, 150.0])
        self.assertEqual([f(40.0, True), f(42.0), f(42.0, True), f(44.96)], [40.0, None, None, 59.96], '停錄的空檔裡換算不過來；差不到 1 格照旁邊那支')

    def test_nothing_to_do(self):
        self.assertIsNone(self.op(2.5, 47.5, 102.5), '整條一起移＝原點的事'); self.assertIsNone(self.op(2.5, 47.5, 102.5, od=2.5)); self.assertIsNone(self.op(0.0, 45.01, 100.0)); self.assertIsNone(C.seam_op(dict(self.O, parts=['a'], at=[0.0]), self.O), '只有一支')

    def test_already_moved_or_not(self):
        """接縫移過之後：每次只差一點點也要跟著（不累積）；之後原點又移過、再只換回 project.json：不再移"""
        d = tempfile.mkdtemp(prefix='seam_t_'); self.addCleanup(shutil.rmtree, d, True); jw([{'src_a': 70.0, 'src_b': 72.0, 'action': 'remove', 'source': 'manual', 'exact': True}], d, 'talk', 'manual_cuts.json')
        L = lambda b, o=0.0: {'parts': ['a', 'b'], 'at': [o, b + o], 'cut': [0.0, 0.0], 'end': [40.0 + o, None]}; P = {'output': {'fps_num': 24, 'fps_den': 1}}; at = lambda: jr(d, 'talk', 'manual_cuts.json')[0]['src_a']
        C.move_manual(d, P, 0.0, 0.0, L(45.0), L(60.0)); self.assertAlmostEqual(at(), 85.0)
        for k in range(4): C.move_manual(d, P, 0.0, 0.0, L(60.0 + 0.04 * k), L(60.04 + 0.04 * k))
        self.assertAlmostEqual(at(), 85.16, places=3); C.move_manual(d, P, 2.0, 0.0, L(60.16), L(60.16, 2.0)); self.assertAlmostEqual(at(), 87.16, places=3)
        self.assertTrue(C.move_manual(d, P, 2.0, 0.0, L(45.0), L(60.16, 2.0))[2]); self.assertAlmostEqual(at(), 87.16, places=3)

    def test_cannot_convert_is_counted(self):
        """落在停錄空檔裡的、那支檔已經不在的：不猜，留在原位、算進提示"""
        d = tempfile.mkdtemp(prefix='seam_r_'); self.addCleanup(shutil.rmtree, d, True); r = lambda a, b, **k: dict({'src_a': a, 'src_b': b, 'action': 'remove', 'source': 'manual', 'exact': True}, **k)
        rows = [r(41.0, 50.0), r(50.0, 52.0), r(110.0, 111.0), r(41.0, 50.0, exact=False)]; jw(rows, d, 'talk', 'manual_cuts.json'); jw([{'op': 'split', 'src': 42.0}, {'op': 'roll', 'src': 42.0, 'dormant': True}], d, 'speaker_switch', 'timeline_edits.json')
        P = {'output': {'fps_num': 24, 'fps_den': 1}, 'talk': {'apply': {'overrides': [{'src_a': 41.0, 'src_b': 50.0, 'cam': 'A'}, [3.0, 5.0, 'A']]}}}
        n, op, _there = C.move_manual(d, P, 0.0, 0.0, self.O, {'parts': ['a', 'b'], 'at': [0.0, 60.0], 'cut': [0.0, 0.0], 'end': [40.0, None]}, 'k'); self.assertTrue(op); self.assertEqual(n, 5)
        self.assertEqual([x['src_a'] for x in jr(d, 'talk', 'manual_cuts.json')], [41.0, 65.0, 110.0, 41.0]); self.assertEqual(P['talk']['apply']['overrides'][0]['src_a'], 41.0)

    def test_origin_with_a_camera_picked_twice(self):
        """同一段換過兩次機位（repl），時間軸原點移了：以前整個影音對齊當掉"""
        q = {'src_a': 10.0, 'src_b': 12.0, 'cam': 'A'}; P = {'talk': {'apply': {'overrides': [dict(q, repl=[[0, dict(q, cam='wide')], [1, [3.0, 5.0, 'A']]]), dict(q, repl=[dict(q)])]}}}; d = tempfile.mkdtemp(prefix='seam_o_'); self.addCleanup(shutil.rmtree, d, True)
        C.move_origin(d, P, 2.5, 1.0); o = P['talk']['apply']['overrides'][0]; self.assertEqual((o['src_a'], o['repl'][0], o['repl'][1]), (12.5, [0, {'src_a': 12.5, 'src_b': 14.5, 'cam': 'wide'}], [1, [4.0, 6.0, 'A']])); self.assertEqual(P['talk']['apply']['overrides'][1]['repl'][0]['src_a'], 12.5, '直接放紀錄的寫法也認')


if __name__ == '__main__': unittest.main()
