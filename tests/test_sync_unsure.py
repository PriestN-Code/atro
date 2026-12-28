"""-77 不卡住 下游（77-乙、己）：沒對上／忽略的機位不被自動化選到、交棒檔有標記、沒有未確認的專案一個位元組都不變。
python3 -X utf8 -m unittest tests.test_sync_unsure
合成小專案（ffmpeg 產）：2 位講話者輪流講、A／B 特寫＋全景；切機位（py／rust）→ 套用剪輯 → Premiere XML／FCPXML → 交棒檢查。
rust 版需要 atro-alg（EDITDESK_ALG_BIN 或開發樹）；沒有就略過那幾項。"""
import array, glob, json, math, os, random, shutil, subprocess, sys, tempfile, unittest, wave
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
import common
sys.path.insert(1, os.path.join(ROOT, 'tests')); import pubtree  # noqa: E402

FF = common.load_tools().get('ffmpeg', 'ffmpeg')
SR, FPS, T = 16000, 30, 60


def wav(path, on):
    rnd = random.Random(path[-6:])
    s = array.array('h', (int(rnd.uniform(-1, 1) * (9000 if on(i / SR) else 8)) for i in range(T * SR)))
    with wave.open(path, 'wb') as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(s.tobytes())


def make_media(d):
    turn = lambda k: (lambda t: int(t // 10) % 2 == k and t % 10 < 9)
    wav(os.path.join(d, 'a.wav'), turn(0)); wav(os.path.join(d, 'b.wav'), turn(1))
    wav(os.path.join(d, 'mix.wav'), lambda t: t % 10 < 9)
    for n, L in (('a.mp4', T), ('b.mp4', T), ('wide.mp4', T), ('b2.mp4', 20)):
        subprocess.run([FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=gray:s=64x36:r=30:d=%d' % L, '-f', 'lavfi', '-i', 'sine=d=%d' % L,
                        '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-shortest', os.path.join(d, n)], check=True)


def read(p):
    with open(p, 'rb') as f: return f.read()


def unsure(f, level, why='no_overlap', by='head'):
    return {'file': f, 'level': level, 'by': by, 'offset_s': 0.0, 'why': why, 'candidates': [], 'confirmed': False}


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.media = tempfile.mkdtemp(prefix='su_media_'); make_media(cls.media)

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.media, ignore_errors=True)

    def proj(self, extra=None, engine='rules', wide=True):
        d = tempfile.mkdtemp(prefix='su_proj_'); self.addCleanup(shutil.rmtree, d, True)
        pod = {'speakers': [{'name': n.upper(), 'audio': {'file': os.path.join(self.media, n + '.wav')}, 'camera': n + '.mp4', 'camera_offset_s': 0.0} for n in 'ab'],
               'main_audio': {'file': os.path.join(self.media, 'mix.wav')}, 'switch': {'engine': engine}}
        if wide: pod['wide'] = {'camera': 'wide.mp4', 'offset_s': 0.0}
        pod.update(extra or {})
        spec = {'name': 'su', 'mode': '訪談', 'output': {'width': 1920, 'height': 1080, 'fps_num': FPS, 'fps_den': 1},
                'media': {'dir': self.media, 'glob': '*.mp4'}, 'podcast': pod}
        common.save_json(os.path.join(d, 'project.json'), spec, ensure_ascii=False, indent=1)
        return d

    def py(self, script, d, *a, alg='py'):
        if pubtree.missing('core/' + script): self.skipTest('公開樹沒有 core/%s（匯出時排除）' % script)
        r = subprocess.run([sys.executable, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', script), '--project', d] + list(a),
                           capture_output=True, text=True, encoding='utf-8', errors='replace', env=dict(os.environ, ATRO_ALG=alg))
        self.assertEqual(r.returncode, 0, script + '\n' + r.stdout[-1500:] + r.stderr[-1500:])
        return r.stdout

    def cut(self, d, alg='py'):
        out = self.py('speaker_switch.py', d, alg=alg)
        if alg == 'rust': self.assertFalse(os.path.exists(os.path.join(d, 'logs', 'alg_fallback.jsonl')), '退回了 Python 版')
        return common.load_json(os.path.join(d, 'speaker_switch', 'cutlist.json')), out

    def check(self, cl, banned):
        self.assertIn(sum(c['frames'] for c in cl['clips']), (T * FPS - 1, T * FPS))      # 檔長可能少最後一格（切機位原本就夾掉）
        self.assertEqual([c for c in cl['clips'] if c['source'] in banned], [])


class Unit(unittest.TestCase):
    def test_which_cameras(self):
        pc = {'speakers': [{'name': 'A', 'camera': 'a.mp4'}, {'name': 'B', 'camera': 'b.mp4', 'sync_src': 'guess'}], 'wide': {'camera': 'w.mp4'},
              'cameras': [{'file': 'x/a2.mp4', 'role': 'more', 'of': 'a.mp4'}],
              'sync_unsure': {'wide': unsure('w.mp4', 'mid'), 'main_audio': unsure('a.mp4', 'low'), 'src:A': unsure('a.mp4', 'none')}, 'sync_fix': {'續錄 a2.mp4': {'mode': 'ignore'}, 'main_audio': {'mode': 'ignore'}}}
        self.assertEqual(common.unsure_cams(pc), {'b.mp4', 'x/a2.mp4'})            # 黃（mid）照用
        self.assertTrue(common.cam_unsure(pc, 'x\\a2.mp4'))
        pc['sync_fix'] = {'wide': {'mode': 'ignore'}, 'A': {'mode': 'ignore'}}
        self.assertEqual(common.unsure_cams(pc), {'a.mp4', 'b.mp4', 'w.mp4'})
        self.assertEqual(common.auto_avoid(pc), set())                               # 全部沒把握＝照用，不整支黑


    def test_clock_reset_text(self):
        """差超過 2 天（舊專案記的 clock_conflict 也一樣）、或早於 2010 年＝說時鐘不可信，不寫天數"""
        import datetime
        T = lambda s, **k: common.unsure_text(dict(why='clock_conflict', by='audio', diff_s=s, **k))
        reset = common.msg('syncq.why.clock_reset'); self.assertNotEqual(reset, 'syncq.why.clock_reset')
        for s in (9847 * 86400, -9847 * 86400, 172801): self.assertTrue(T(s).startswith(reset)); self.assertNotIn(common.dur_text(s), T(s))
        for s in (7200, -172800): self.assertIn(common.dur_text(s), T(s))
        self.assertEqual(common.seam_clock_text(9847 * 86400), common.msg('syncq.seamReset')); self.assertIn(common.dur_text(60), common.seam_clock_text(60))
        D = datetime.datetime; self.assertTrue(common.clock_off(10, None, D(2009, 12, 31))); self.assertFalse(common.clock_off(10, None, D(2010, 1, 1)))


class Switch(Base):
    def engines(self):
        yield 'py', 'rules'; yield 'py', 'content'
        if common.alg_bin(): yield 'rust', 'rules'; yield 'rust', 'content'

    def test_red_ignore_and_stand_in(self):
        for alg, engine in self.engines():
            with self.subTest(alg=alg, engine=engine):
                base, _ = self.cut(self.proj(engine=engine), alg)
                self.assertIn('b.mp4', {c['source'] for c in base['clips']})
                self.assertFalse([m for m in base['markers'] if m['kind'] == 'sync_unsure'])
                red, out = self.cut(self.proj({'sync_unsure': {'B': unsure('b.mp4', 'low')}}, engine), alg)
                self.check(red, {'b.mp4'}); mk = [m for m in red['markers'] if m['kind'] == 'sync_unsure']
                self.assertEqual(len(mk), 1); self.assertIn('b.mp4', mk[0]['note']); self.assertNotIn('color', mk[0])
                ign, _ = self.cut(self.proj({'sync_fix': {'B': {'mode': 'ignore'}}}, engine), alg)
                self.check(ign, {'b.mp4'}); self.assertFalse([m for m in ign['markers'] if m['kind'] == 'sync_unsure'])
                w, out = self.cut(self.proj({'sync_unsure': {'wide': unsure('wide.mp4', 'none')}}, engine), alg)
                self.check(w, {'wide.mp4'}); self.assertFalse([c for c in w['clips'] if c['camera'] == 'blank'])

    def test_mid_used_and_marked_blue(self):
        cl, _ = self.cut(self.proj({'sync_unsure': {'B': unsure('b.mp4', 'mid', 'weak', 'audio')}}))
        base, _ = self.cut(self.proj())
        self.assertEqual(cl['clips'], base['clips'])
        m = [m for m in cl['markers'] if m['kind'] == 'sync_unsure'][0]
        self.assertEqual(m['color'], 'blue'); self.assertIn('請確認', m['note'])

    def test_red_continuation_and_no_other_camera(self):
        extra = {'cameras': [{'file': 'b2.mp4', 'role': 'more', 'of': 'b.mp4', 'offset_s': -30.0}],
                 'sync_unsure': {'續錄 b2.mp4': unsure('b2.mp4', 'low', by='clock_same')}}
        cl, _ = self.cut(self.proj(extra)); self.check(cl, {'b2.mp4'})
        self.assertEqual([m['t_s'] for m in cl['markers'] if m['kind'] == 'sync_unsure'], [30.0])
        d = self.proj({'sync_unsure': {'B': unsure('b.mp4', 'low')}}, wide=False)
        cl, _ = self.cut(d); self.check(cl, {'b.mp4'})

    def test_rerun_is_stable_and_clean_project_untouched(self):
        import alg_prepare
        for extra in ({}, {'sync_unsure': {'B': unsure('b.mp4', 'low')}}):
            d = self.proj(extra); self.cut(d)
            p = os.path.join(d, 'speaker_switch', 'cutlist.json'); before = read(p)
            alg_prepare.finish_speaker_switch(d, [])
            self.assertEqual(read(p), before)


class Downstream(Base):
    def test_apply_auto_choices_and_handoff(self):
        extra = {'sync_unsure': {'B': unsure('b.mp4', 'low'), 'main_audio': unsure('mix.wav', 'mid', 'main_mismatch', 'audio')}}
        d = self.proj(extra); self.cut(d)
        os.makedirs(os.path.join(d, 'talk'), exist_ok=True)
        common.save_json(os.path.join(d, 'talk', 'cut_plan.json'), [{'src_a': 0.0, 'src_b': 3.0, 'action': 'remove'}, {'src_a': 22.0, 'src_b': 24.0, 'action': 'remove'}])
        self.py('apply_cuts.py', d)
        fin = common.load_json(os.path.join(d, 'speaker_switch', 'cutlist_final.json'))
        self.assertEqual([c for c in fin['clips'] if c['source'] == 'b.mp4'], [])
        mk = [m for m in fin['markers'] if m['kind'] == 'sync_unsure']
        self.assertEqual(len(mk), 2)                                                # 開頭被剪掉，整支檔的提醒仍在
        for s in ('export_pr_stack.py', 'export_fcpxml.py'): self.py(s, d)
        files = glob.glob(os.path.join(d, 'exports', '*.xml')) + glob.glob(os.path.join(d, 'exports', '*.fcpxml'))
        self.assertGreaterEqual(len(files), 2)
        for f in files:
            self.assertIn('對齊未確認', open(f, encoding='utf-8').read(), f)
        out = self.py('handoff_check.py', d)
        self.assertIn('含 2 支未確認對齊的素材', out)

    def test_manual_override_still_allowed(self):
        d = self.proj({'sync_unsure': {'B': unsure('b.mp4', 'low')}}); self.cut(d)
        p = os.path.join(d, 'project.json'); P = common.load_json(p)
        P['talk'] = {'apply': {'overrides': [[5.0, 15.0, 'B']]}}; common.save_json(p, P, ensure_ascii=False, indent=1)
        self.py('apply_cuts.py', d)
        fin = common.load_json(os.path.join(d, 'speaker_switch', 'cutlist_final.json'))
        self.assertIn('b.mp4', {c['source'] for c in fin['clips'] if c['reason'] == 'override'})


if __name__ == '__main__':
    unittest.main()
