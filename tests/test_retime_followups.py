"""-77 後續（2026-12-22）：逐字稿平移後自動重跑字幕；快速路線沒代理檔先用舊規則切機位、代理檔好了重切。
python3 -X utf8 -m unittest tests.test_retime_followups（不載模型、不出聲、不開 App）
run_pipeline 是腳本：載入後把 subprocess.Popen 換成假的（只記指令、寫 log），驗「實際會跑哪些步驟、帶什麼參數」。"""
import contextlib, io, json, os, runpy, shutil, subprocess, sys, tempfile, unittest
from unittest import mock
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
sys.path.insert(1, os.path.join(ROOT, 'tests')); import pubtree  # noqa: E402


def jw(p, o):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w', encoding='utf-8') as f: json.dump(o, f, ensure_ascii=False)


def jr(*p):
    with open(os.path.join(*p), encoding='utf-8') as f: return json.load(f)


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix='retime_fu_'); self.ran = []; self.sync_out = ''
        jw(os.path.join(self.d, 'project.json'), {'name': 'fu', 'mode': '訪談長片', 'media': {'dir': self.d}, 'talk': {},
            'podcast': {'speakers': [{'name': '甲', 'camera': 'a.mp4'}, {'name': '乙', 'camera': 'b.mp4'}], 'wide': {'camera': 'w.mp4'}}})

    def tearDown(self): shutil.rmtree(self.d, ignore_errors=True)

    def state(self, **steps): jw(os.path.join(self.d, 'run_state.json'), {'mode': 'talk', 'steps': {k: dict(v) for k, v in steps.items()}})

    def run_pl(self, *a):
        test = self
        class P:
            pid = os.getpid()
            def __init__(s, cmd, **kw):
                sc = next((os.path.basename(c)[:-3] for c in cmd if c.endswith('.py')), '')
                test.ran.append((sc, cmd))
                if sc == 'av_sync' and test.sync_out: kw['stdout'].write(test.sync_out); kw['stdout'].flush()
        out = io.TextIOWrapper(io.BytesIO(), encoding='utf-8')
        def text(): out.flush(); return out.buffer.getvalue().decode('utf-8')
        with mock.patch.object(subprocess, 'Popen', P), mock.patch('perf.wait_peak', lambda p: (0, None)), mock.patch.object(sys, 'argv', ['run_pipeline.py', '--project', self.d] + list(a)), \
             mock.patch.object(sys, 'platform', 'win32'), mock.patch.dict(os.environ, {'EDITDESK_SWITCH_ENGINE': 'content'}), contextlib.redirect_stdout(out):
            try: runpy.run_path(os.path.join(ROOT, 'core', 'run_pipeline.py'), run_name='__main__')
            except SystemExit as e:
                if e.code not in (0, None): self.fail('%s\n%s' % (e.code, text()))
        with contextlib.suppress(FileNotFoundError): os.remove(os.path.join(self.d, 'run.lock'))   # 正式執行時行程結束就刪；這裡同一個行程
        return text()

    def names(self): return [n for n, _ in self.ran if n]                 # 只看流程腳本（有內附工具時 load_tools 會先問一次 llama-server --list-devices）
    def engine(self):
        c = next(c for n, c in self.ran if n == 'speaker_switch'); return c[c.index('--engine') + 1] if '--engine' in c else None


class Fill5(Base):
    """77fix5：補段／補聽的提醒收進任務區；要整支重聽、又有改過的字＝先問，後面要靠逐字稿的步驟不拿舊的去做"""
    ALL = ('setup', 'sync', 'cam_check', 'transcript', 'captions', 'switch', 'cleanup', 'cuts', 'apply_cuts')
    def setUp(self):
        super().setUp(); self.T = os.path.join(self.d, 'talk'); jw(os.path.join(self.T, 'transcript_mix.json'), []); jw(os.path.join(self.d, 'captions', 'captions.srt'), []); self.out = {}
        self.state(**{k: {'state': 'done'} for k in self.ALL})

    def run_pl(self, *a):
        test = self; out = io.TextIOWrapper(io.BytesIO(), encoding='utf-8'); self.ran = []
        class P:
            pid = os.getpid()
            def __init__(s, cmd, **kw):
                sc = next((os.path.basename(c)[:-3] for c in cmd if c.endswith('.py')), ''); test.ran.append((sc, cmd))
                if sc in test.out: kw['stdout'].write(test.out[sc]); kw['stdout'].flush()
        with mock.patch.object(subprocess, 'Popen', P), mock.patch('perf.wait_peak', lambda p: (0, None)), mock.patch.object(sys, 'argv', ['run_pipeline.py', '--project', self.d] + list(a)), mock.patch.object(sys, 'platform', 'win32'), contextlib.redirect_stdout(out):
            try: runpy.run_path(os.path.join(ROOT, 'core', 'run_pipeline.py'), run_name='__main__')
            except SystemExit as e: self.assertIn(e.code, (0, None))
        with contextlib.suppress(FileNotFoundError): os.remove(os.path.join(self.d, 'run.lock'))
        return jr(self.d, 'run_state.json')['steps']

    def m(self, k, a=None):
        import common
        return '⚠ ' + (common.msg(k) % a if a else common.msg(k)) + '\n'

    @pubtree.skip_if_missing('core/cam_assign.py')
    def test_notices_and_cleared_after_transcript(self):
        fill, todo = self.m('mainfill.note', (1, 59.9, '1:00–2:00')), self.m('asr.fill.todo', (1, 59.9, '1:00–2:00')); self.out = {'av_sync': fill + todo}
        self.assertEqual(self.run_pl('--only', 'sync')['sync']['notice'], [fill.strip(), todo.strip()])
        self.assertEqual(self.run_pl('--group', 'analyze')['sync']['notice'], [fill.strip()], '補聽完：「還沒有逐字稿」收掉，補段的說明留著')
        self.out = {'talk_transcribe_mix': self.m('asr.fill.failed', (1, 59.9, '1:00–2:00', 'x'))}; self.assertEqual(len(self.run_pl('--group', 'analyze')['transcript']['notice']), 1)

    @pubtree.skip_if_missing('core/cam_assign.py')
    def test_ask_holds_everything_that_uses_the_words(self):
        self.out = {'talk_transcribe_mix': 'relisten_ask=3 hold=1\n'}
        for a in (['--group', 'full'], ['--group', 'analyze'], []):
            jw(os.path.join(self.T, 'transcript_extend.json'), {'full': True})
            if not a: self.state()
            s = self.run_pl(*a); self.assertEqual((s['transcript'].get('relisten_ask'), s['transcript']['state']), (3, 'done'), a); self.assertIn('talk_transcribe_mix', self.names())
            self.assertFalse({'caption_build', 'talk_cleanup', 'cut_refine'} & set(self.names()), (a, self.names())); self.assertFalse([c for n, c in self.ran if '--force' in c], a)
        jw(os.path.join(self.T, 'transcript_extend.json'), {'full': True}); self.out = {}                     # 使用者按了重聽
        s = self.run_pl('--only', 'transcript'); self.assertNotIn('relisten_ask', s['transcript']); self.assertIn('--force', next(c for n, c in self.ran if n == 'talk_transcribe_mix')); self.assertIn('caption_build', self.names(), '先沒做的字幕接著補')

    @pubtree.skip_if_missing('core/cam_assign.py')
    def test_queue_stops_and_waits_for_the_answer(self):
        """排隊（含輸出）：聲音變了、等使用者決定要不要重聽 → 停在逐字稿，後面的切機位、套用剪輯、輸出都不做；決定後同一份排隊接著做完。單獨按輸出不擋"""
        Q = ['--queue', 'align,transcript,camswitch,project,mp4']; self.out = {'talk_transcribe_mix': 'relisten_ask=3 hold=1\n'}; jw(os.path.join(self.T, 'transcript_extend.json'), {'full': True})
        s = self.run_pl(*Q); q = jr(self.d, 'run_state.json')['queue']; self.assertFalse({'caption_build', 'speaker_switch', 'apply_cuts', 'export_handoff', 'export_mp4'} & set(self.names()), self.names())
        self.assertEqual((q['state'], q['step'], s['transcript']['relisten_ask']), ('waiting', 'transcript', 3)); self.assertTrue({'project', 'mp4', 'apply_cuts'} <= set(q['left']), q); self.assertIn('等你決定', q['note'])
        self.run_pl('--only', 'mp4'); self.assertIn('export_mp4', self.names(), '單獨按輸出照做')
        self.run_pl(*Q); self.assertEqual(jr(self.d, 'run_state.json')['queue']['state'], 'waiting', '還沒決定：再排一次還是停在這裡')
        self.out = {}; self.run_pl('--only', 'transcript'); self.run_pl(*Q); self.assertEqual(jr(self.d, 'run_state.json')['queue']['state'], 'done'); self.assertTrue({'export_handoff', 'export_mp4'} <= set(self.names()), self.names())

    @pubtree.skip_if_missing('core/cam_assign.py')
    def test_queue_after_answer_redoes_camera_switch(self):
        """這次排隊重跑過對齊（上次對齊失敗或被取消）才停下來問：使用者重聽後再跑同一份排隊，切機位要重做再輸出；做完就不再重做"""
        Q = ['--queue', 'align,transcript,camswitch,mp4']; X = os.path.join(self.T, 'transcript_extend.json')
        for bad in ({'state': 'failed'}, {'state': 'cancelled'}):
            self.state(**{k: {'state': 'done'} for k in self.ALL if k != 'sync'}, sync=bad); jw(X, {'full': True}); self.out = {'talk_transcribe_mix': 'relisten_ask=3 hold=1\n'}; self.run_pl(*Q); self.assertIn('av_sync', self.names()); self.assertNotIn('speaker_switch', self.names())
            os.remove(X); self.out = {}; self.run_pl('--only', 'transcript'); self.run_pl(*Q); n = self.names(); self.assertIn('speaker_switch', n, bad); self.assertLess(n.index('speaker_switch'), n.index('apply_cuts')); self.assertLess(n.index('apply_cuts'), n.index('export_mp4'))
            self.run_pl(*Q); self.assertNotIn('speaker_switch', self.names(), '做過就不再重做')

    @pubtree.skip_if_missing('core/cam_assign.py')
    def test_queue_goes_on_for_settings_only(self):
        self.out = {'talk_transcribe_mix': 'relisten_ask=3 hold=0\n'}; jw(os.path.join(self.T, 'transcript_extend.json'), {'full': True}); self.run_pl('--queue', 'align,transcript,camswitch,mp4')
        self.assertEqual(jr(self.d, 'run_state.json')['queue']['state'], 'done'); self.assertIn('export_mp4', self.names())

    @pubtree.skip_if_missing('core/cam_assign.py')
    def test_ask_for_settings_only_keeps_going(self):
        self.out = {'talk_transcribe_mix': 'relisten_ask=3 hold=0\n'}; s = self.run_pl('--group', 'analyze'); self.assertEqual(s['transcript']['relisten_ask'], 3); self.assertIn('caption_build', self.names(), '聲音沒變、只是設定改了：舊的字照用')

    @pubtree.skip_if_missing('core/cam_assign.py')
    def test_full_asks_again_when_unanswered(self):
        self.out = {'talk_transcribe_mix': 'relisten_ask=3 hold=1\n'}; self.run_pl('--group', 'analyze'); self.run_pl('--group', 'full'); self.assertIn('talk_transcribe_mix', self.names())


class Front(Base):
    """-77 g3：開始時間往前移（transcript_extend.json 只有 front）、換了總混音的提醒"""
    def setUp(self):
        super().setUp(); wav = os.path.join(self.d, 'a.wav'); open(wav, 'wb').close()
        p = os.path.join(self.d, 'project.json'); x = jr(p); x['podcast']['speakers'][0]['audio'] = {'file': wav}; jw(p, x)
        self.T = os.path.join(self.d, 'talk'); jw(os.path.join(self.T, 'transcript_mix.json'), []); jw(os.path.join(self.T, 'transcript_甲.json'), [])
        jw(os.path.join(self.T, 'transcript_extend.json'), {'front': True})
        self.state(**{k: {'state': 'done'} for k in ('setup', 'sync', 'cam_check', 'transcript', 'captions', 'switch', 'cleanup', 'cuts', 'apply_cuts')})

    def tx(self): return [c for n, c in self.ran if n == 'talk_transcribe_mix']

    def test_done_transcript_runs_to_hear_the_head(self):
        self.run_pl('--group', 'full'); self.assertEqual(len(self.tx()), 1, self.names()); self.assertFalse({'--reassign', '--force'} & set(self.tx()[0]))

    def test_reassign_is_still_inserted(self):
        os.remove(os.path.join(self.T, 'transcript_甲.json')); self.run_pl('--group', 'camswitch'); self.assertEqual(len(self.tx()), 1, self.names()); self.assertIn('--reassign', self.tx()[0])

    def test_transcript_alone_still_relistens(self): self.run_pl('--only', 'transcript'); self.assertIn('--force', self.tx()[0])

    def test_old_sound_count_is_recorded(self):
        self.sync_out = 'cuts_oldsound=3\n'; self.run_pl('--only', 'sync'); self.assertEqual(jr(self.d, 'run_state.json')['steps']['sync']['cuts_oldsound'], 3)
        self.sync_out = ''; self.run_pl('--only', 'sync'); self.assertNotIn('cuts_oldsound', jr(self.d, 'run_state.json')['steps']['sync'])


class Captions(Base):
    def setUp(self):
        super().setUp(); self.state(apply_cuts={'state': 'done'}, captions={'state': 'done'})
        jw(os.path.join(self.d, 'captions', 'captions.srt'), '')

    def test_shift_reruns_apply_then_captions(self):
        self.sync_out = 'retimed=1 cuts_unmoved=2\n'; self.run_pl('--only', 'sync')
        self.assertEqual(self.names(), ['av_sync', 'apply_cuts', 'caption_build'])
        st = jr(self.d, 'run_state.json'); self.assertEqual(st['steps']['sync']['cuts_unmoved'], 2); self.assertNotIn('captions_retime', st)

    def test_no_shift_no_extra(self):
        self.run_pl('--only', 'sync'); self.assertEqual(self.names(), ['av_sync'])
        self.assertNotIn('cuts_unmoved', jr(self.d, 'run_state.json')['steps']['sync'])

    def test_no_captions_yet(self):
        # -77 再檢查：還沒有字幕檔＝字幕不用重產，但套用剪輯做過就要重套（剪口計畫已經跟著移了）。以前這裡什麼都不補做
        os.remove(os.path.join(self.d, 'captions', 'captions.srt'))
        self.sync_out = 'retimed=1 cuts_unmoved=0\n'; self.run_pl('--only', 'sync'); self.assertEqual(self.names(), ['av_sync', 'apply_cuts'])
        self.assertNotIn('captions_retime', jr(self.d, 'run_state.json'))

    def test_nothing_to_redo(self):
        os.remove(os.path.join(self.d, 'captions', 'captions.srt')); self.state(sync={'state': 'done'})   # 沒有字幕、也沒套用過剪輯
        self.sync_out = 'retimed=1 cuts_unmoved=0\n'; self.run_pl('--only', 'sync'); self.assertEqual(self.names(), ['av_sync'])
        self.assertNotIn('captions_retime', jr(self.d, 'run_state.json'))

    def test_pending_from_stopped_run(self):
        # 上一次平移後還沒補做就停了（中途失敗／取消）：旗標留在 run_state。下一次不含對齊的執行（例如直接匯出）要先補做，排在輸出之前
        st = jr(self.d, 'run_state.json'); st['captions_retime'] = True; jw(os.path.join(self.d, 'run_state.json'), st)
        self.run_pl('--only', 'project'); self.assertEqual(self.names()[:2], ['apply_cuts', 'caption_build']); self.assertEqual(len(self.names()), 3)
        self.assertNotIn('captions_retime', jr(self.d, 'run_state.json'))


class Recut(Base):
    def proxies(self): jw(os.path.join(self.d, 'proxy', 'proxies.json'), {'cams': []})

    @pubtree.skip_if_missing('core/speaker_switch.py')
    def test_quick_without_proxies_uses_rules_and_marks(self):
        self.run_pl('--group', 'video'); self.assertEqual(self.engine(), 'rules')
        self.assertTrue(jr(self.d, 'run_state.json')['steps']['switch']['recut_pending'])
        self.assertIn('"recut": false', self.run_pl('--recut-check'), '代理檔還沒好')
        self.proxies(); self.assertIn('"recut": true', self.run_pl('--recut-check'))
        self.ran = []; self.run_pl('--group', 'camswitch'); self.assertIsNone(self.engine(), '重切用看內容的版本')
        self.assertNotIn('recut_pending', jr(self.d, 'run_state.json')['steps']['switch']); self.assertIn('"recut": false', self.run_pl('--recut-check'))

    @pubtree.skip_if_missing('core/speaker_switch.py')
    def test_quick_queue(self):
        self.run_pl('--queue', 'align,camswitch'); self.assertEqual(self.engine(), 'rules')

    @pubtree.skip_if_missing('core/speaker_switch.py')
    def test_full_auto_too(self):
        # 77g4：全自動（含逐字稿）、排隊有勾逐字稿、背景重算也先用舊規則——代理檔要等整個流程跑完才開始做，以前這幾條直接解幾小時的 4K 原檔
        for a in (['--group', 'full'], ['--queue', 'align,transcript,camswitch'], ['--from', 'sync']):
            self.ran = []; self.state(); self.run_pl(*a); self.assertEqual(self.engine(), 'rules', a)
            self.assertTrue(jr(self.d, 'run_state.json')['steps']['switch']['recut_pending'], a)
        self.proxies(); self.assertIn('"recut": true', self.run_pl('--recut-check'))
        os.remove(os.path.join(self.d, 'proxy', 'proxies.json')); jw(os.path.join(self.d, 'logic.json'), {'stale_from': 'switch'})
        self.ran = []; self.run_pl('--auto-stale'); self.assertEqual(self.engine(), 'rules', '背景重算')

    def test_full_auto_hand_picked(self):
        self.run_pl('--group', 'full'); self.proxies()
        jw(os.path.join(self.d, 'speaker_switch', 'timeline_edits.json'), [{'op': 'roll'}])
        self.assertIn('"recut": false', self.run_pl('--recut-check'), '手選過機位就不重切')

    @pubtree.skip_if_missing('core/speaker_switch.py')
    def test_exported_before_recut(self):
        self.run_pl('--group', 'full'); self.proxies(); self.assertIn('"exported": false', self.run_pl('--recut-check'))
        st = jr(self.d, 'run_state.json'); st['steps']['mp4'] = {'state': 'done', 'ended': '2000-01-01 00:00:00'}; jw(os.path.join(self.d, 'run_state.json'), st)
        self.assertIn('"exported": false', self.run_pl('--recut-check'), '切機位之前輸出的不算')
        st['steps']['mp4']['ended'] = '2999-01-01 00:00:00'; jw(os.path.join(self.d, 'run_state.json'), st); self.assertIn('"exported": true', self.run_pl('--recut-check'))

    @pubtree.skip_if_missing('core/speaker_switch.py')
    def test_proxies_ready_or_single_press(self):
        self.proxies(); self.run_pl('--group', 'video'); self.assertIsNone(self.engine())
        os.remove(os.path.join(self.d, 'proxy', 'proxies.json')); self.ran = []
        self.run_pl('--group', 'camswitch'); self.assertIsNone(self.engine(), '單按自動切換機位照舊')

    @pubtree.skip_if_missing('core/speaker_switch.py')
    def test_hand_picked_not_overwritten(self):
        self.run_pl('--group', 'video'); self.proxies()
        pj = jr(self.d, 'project.json'); pj['talk']['apply'] = {'overrides': [{'src_a': 1, 'src_b': 2, 'cam': 'wide'}]}; jw(os.path.join(self.d, 'project.json'), pj)
        self.assertIn('"recut": false', self.run_pl('--recut-check'))
        self.assertNotIn('recut_pending', jr(self.d, 'run_state.json')['steps']['switch'])


if __name__ == '__main__': unittest.main(verbosity=2)
