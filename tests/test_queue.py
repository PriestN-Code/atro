"""queue（2026-12-04）：〔排隊執行選取的項目〕的後端——core/run_pipeline.py --queue 與 logic_template.json flows.talk.queue。
python -I -X utf8 tests/test_queue.py            （約 2 秒；不跑真的分析，步驟用假的 run_step）

Template：每個排隊項目都指到存在的群組／步驟／輸出項目，id 不重複；flow_info 把輸出項目名稱交給畫面（確認視窗列計畫用）。
Plan    ：勾選的項目併成一份步驟清單（流程順序、重複步驟一次、輸出最後）；已完成的略過、前面重跑後面跟著重跑（逐字稿除外）、
          剪除有跑字幕最後再產；輸出比剪輯清單新才略過；設定改過（stale_from）受影響的已完成步驟一起重跑。
Run     ：失敗就停，run_state.queue 記停在哪一步與還沒做的；再跑同一份＝從那一步接著做；全部完成＝state done；
          沒選／選錯項目、沒有贅字結果卻只排修剪停頓＝開跑前就說明；請求檔 action=queue。"""
import importlib, json, os, shutil, subprocess, sys, tempfile, time, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
PY = sys.executable
TPL = json.load(open(os.path.join(ROOT, 'core', 'logic_template.json'), encoding='utf-8'))
TALK = TPL['flows']['talk']
ALL = ['sync', 'cam_check', 'transcript', 'captions', 'switch', 'cleanup', 'cuts', 'apply_cuts']


def make_project(tmp, name='q'):
    p = os.path.join(tmp, name); os.makedirs(os.path.join(p, 'speaker_switch'))
    json.dump({'name': name, 'mode': '訪談長片'}, open(os.path.join(p, 'project.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    return p


def load_rp(proj):
    """把 run_pipeline 當模組載入（頂層只讀專案與流程定義，不開跑）。"""
    old = sys.argv; sys.argv = ['run_pipeline.py', '--project', proj]
    try:
        sys.modules.pop('run_pipeline', None); return importlib.import_module('run_pipeline')
    finally: sys.argv = old


class Template(unittest.TestCase):
    def test_items_point_to_flow(self):
        Q = TALK['queue']; ids = [q['id'] for q in Q]
        self.assertEqual(ids, ['align', 'transcript', 'camswitch', 'trim_words', 'trim_gaps', 'apply', 'captions', 'project', 'mp4'])
        groups = {g['id']: g for g in TALK['groups']}; steps = {s['id'] for s in TALK['steps']}; exps = {s['id'] for s in TALK['exports']}
        for q in Q:
            self.assertEqual(sum(1 for k in ('group', 'steps', 'export') if k in q), 1, q)
            if 'group' in q: self.assertIn(q['group'], groups); self.assertFalse(groups[q['group']].get('hidden'))
            for s in q.get('steps', []): self.assertIn(s, steps)
            if 'export' in q: self.assertIn(q['export'], exps)
        self.assertNotIn('queue', TPL['flows']['reel'])                      # 只有訪談流程有排隊

    def test_flow_info(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = make_project(tmp)
            r = subprocess.run([PY, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'flow_info.py'), '--project', p], capture_output=True, text=True, encoding='utf-8', cwd=ROOT, env=dict(os.environ, EDITDESK_HOME=tmp))
            F = json.loads(r.stdout.strip().splitlines()[-1])
            self.assertEqual([e['id'] for e in F['exports']], [s['id'] for s in TALK['exports']])
            self.assertTrue(all(e['name'] for e in F['exports']))


class Plan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='queue_'); os.environ['EDITDESK_HOME'] = cls.tmp
        cls.p = make_project(cls.tmp); cls.rp = load_rp(cls.p)

    @classmethod
    def tearDownClass(cls): shutil.rmtree(cls.tmp, True)

    def setUp(self):
        self.rp.logic.pop('stale_from', None)
        for f in ('speaker_switch/cutlist_final.json',):
            try: os.remove(os.path.join(self.p, f))
            except OSError: pass

    def st(self, done=(), **more):
        steps = {i: {'state': 'done', 'ended': self.rp.now()} for i in done}; steps.update(more)
        return {'mode': self.rp.MODE, 'steps': steps, 'waiting': None}

    def plan(self, items, st):
        items = [y for x in items for y in TALK['queue_alias'].get(x, [x])]   # main() 先展開舊 id
        mark, plan, xs, force = self.rp.queue_plan(items, st)
        return [s['id'] for s in mark], [s['id'] for s in plan], [s['id'] for s in xs], force

    def test_fresh_project(self):
        mark, plan, xs, _ = self.plan(['analyze', 'camswitch'], self.st())
        self.assertEqual(mark, ['setup'])                                     # 設定型步驟只標記，不算執行
        self.assertEqual(plan, ['sync', 'cam_check', 'transcript', 'captions', 'switch', 'apply_cuts'])
        self.assertEqual(xs, [])

    def test_all_done_skips(self):
        st = self.st(ALL, setup={'state': 'setting'})
        self.assertEqual(self.plan(['analyze', 'camswitch', 'trim_words', 'trim_gaps', 'apply', 'captions'], st)[:3], ([], [], []))

    def test_setup_unmarked_does_not_rerun(self):
        mark, plan, _, _ = self.plan(['analyze'], self.st(ALL))               # 沒有多機排列的紀錄：只補標記，後面已完成的不重跑
        self.assertEqual((mark, plan), (['setup'], []))

    def test_rerun_propagates_but_not_transcript(self):
        st = self.st([i for i in ALL if i != 'sync'], setup={'state': 'setting'})
        _, plan, _, _ = self.plan(['analyze', 'camswitch', 'trim_words'], st)
        self.assertEqual(plan, ['sync', 'cam_check', 'switch', 'cleanup', 'cuts', 'apply_cuts', 'captions'])   # 逐字稿不重做；剪除有跑＝字幕排到最後

    def test_transcript_reruns_when_speaker_transcript_missing(self):      # winfix71：沒指定講話者跑過、之後改好對應：逐字稿不能被「已完成」略過（只重新分字）
        T = os.path.join(self.p, 'talk'); os.makedirs(T, exist_ok=True)
        pj = os.path.join(self.p, 'project.json'); old = open(pj, encoding='utf-8').read()
        try:
            open(os.path.join(T, 'transcript_mix.json'), 'w').write('[]')
            json.dump({'name': 'q', 'mode': '訪談長片', 'podcast': {'speakers': [{'name': '講話者1', 'audio': {'file': 'a.wav'}}]}}, open(pj, 'w', encoding='utf-8'), ensure_ascii=False)
            self.rp.spec = self.rp.common.load_spec(self.p)
            _, plan, _, _ = self.plan(['analyze'], self.st(ALL, setup={'state': 'setting'}))
            self.assertIn('transcript', plan)
            _, plan, _, _ = self.plan(['analyze'], self.st([i for i in ALL if i != 'captions'], setup={'state': 'setting'}, captions={'state': 'failed'}))   # 實際情境：字幕上次失敗＝一起重跑
            self.assertEqual(plan, ['transcript', 'captions'])
            open(os.path.join(T, 'transcript_講話者1.json'), 'w').write('[]')
            _, plan, _, _ = self.plan(['analyze'], self.st(ALL, setup={'state': 'setting'}))
            self.assertEqual(plan, [])
        finally:
            open(pj, 'w', encoding='utf-8').write(old)
            for f in ('transcript_mix.json', 'transcript_講話者1.json'):
                try: os.remove(os.path.join(T, f))
                except OSError: pass

    def test_dedupe_and_order(self):
        _, plan, _, _ = self.plan(['trim_gaps', 'trim_words', 'camswitch', 'apply'], self.st(['sync', 'cam_check', 'transcript', 'captions']))
        self.assertEqual(plan, ['switch', 'cleanup', 'cuts', 'apply_cuts', 'captions'])

    def test_single_items(self):
        st = self.st(ALL)
        st['steps']['apply_cuts']['state'] = 'failed'
        self.assertEqual(self.plan(['apply'], st)[1], ['apply_cuts'])
        self.assertEqual(self.plan(['captions'], self.st([i for i in ALL if i != 'captions']))[1], ['captions'])

    def test_cancelled_step_runs_again(self):
        st = self.st(ALL); st['steps']['switch'] = {'state': 'cancelled'}
        self.assertEqual(self.plan(['camswitch'], st)[1], ['switch', 'apply_cuts'])
        st = self.st(ALL); st['steps']['switch']['note'] = '已取消，等重新計算'
        self.assertEqual(self.plan(['camswitch'], st)[1], ['switch', 'apply_cuts'])

    def cutlist(self, age):
        f = os.path.join(self.p, 'speaker_switch', 'cutlist_final.json'); open(f, 'w').write('{}'); t = time.time() + age; os.utime(f, (t, t))

    def test_export_fresh_is_skipped(self):
        self.cutlist(-600); st = self.st(ALL + ['mp4', 'project'])
        self.assertEqual(self.plan(['camswitch', 'project', 'mp4'], st)[1:3], ([], []))

    def test_export_after_cutlist_changed(self):
        st = self.st(ALL + ['mp4', 'project']); self.cutlist(+600)            # 輸出之後剪輯清單又改過
        self.assertEqual(self.plan(['project', 'mp4'], st)[2], ['project', 'mp4'])

    def test_export_never_done_or_failed(self):
        self.cutlist(-600); st = self.st(ALL + ['project']); st['steps']['mp4'] = {'state': 'failed', 'ended': self.rp.now()}
        self.assertEqual(self.plan(['project', 'mp4'], st)[2], ['mp4'])

    def test_export_reruns_when_steps_run(self):
        self.cutlist(-600); st = self.st([i for i in ALL if i != 'switch'] + ['mp4'])
        _, plan, xs, _ = self.plan(['camswitch', 'mp4'], st)
        self.assertEqual((plan, xs), (['switch', 'apply_cuts'], ['mp4']))

    def test_stale_setting_reruns_affected_done_steps(self):
        self.rp.logic['stale_from'] = 'switch'; st = self.st(['sync', 'cam_check', 'transcript', 'captions', 'switch', 'apply_cuts'])
        _, plan, _, force = self.plan(['captions'], st)
        self.assertEqual(force, {'switch', 'apply_cuts'})                     # 沒按過的剪除不會因為設定改動被啟動
        self.assertEqual(plan, ['switch', 'apply_cuts'])


class Run(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='queue_'); os.environ['EDITDESK_HOME'] = self.tmp
        self.p = make_project(self.tmp); self.rp = load_rp(self.p); self.calls = []; self.fail = set()
        rp = self.rp

        def fake(step, st):
            rec = st['steps'].setdefault(step['id'], {}); self.calls.append(step['id'])
            if step.get('kind') == 'setting' and not step.get('run'): rec.update(state='setting'); return 'setting'
            if step['id'] in self.fail: rec.update(state='failed', note='假的失敗原因', ended=rp.now()); return 'failed'
            rec.update(state='done', seconds=1, ended=rp.now()); return 'done'
        rp.run_step = fake

    def tearDown(self):
        try: os.remove(os.path.join(self.p, 'run.lock'))
        except OSError: pass
        shutil.rmtree(self.tmp, True)

    def go(self, items):
        self.calls.clear(); self.rp.ARGV = ['--project', self.p, '--queue', items]; self.rp.QUEUE_EXP.clear()
        self.rp.main(); return json.load(open(os.path.join(self.p, 'run_state.json'), encoding='utf-8'))

    def test_stop_on_failure_then_resume(self):
        self.fail = {'cam_check'}
        rs = self.go('analyze,camswitch,mp4'); q = rs['queue']
        self.assertEqual(self.calls, ['setup', 'sync', 'cam_check'])          # 失敗就停，後面不跑
        self.assertEqual((q['state'], q['step']), ('failed', 'cam_check'))
        self.assertEqual(q['left'], ['transcript', 'captions', 'switch', 'apply_cuts', 'mp4'])
        self.assertEqual(q['items'], ['align', 'transcript', 'camswitch', 'mp4'])
        self.assertEqual(q['steps'], ['sync', 'cam_check', 'transcript', 'captions', 'switch', 'apply_cuts', 'mp4'])
        self.assertIsNone(rs['group'])
        self.fail = set()
        rs = self.go('analyze,camswitch,mp4'); q = rs['queue']
        self.assertEqual(self.calls, ['cam_check', 'transcript', 'captions', 'switch', 'apply_cuts', 'mp4'])   # 影音對齊已完成＝不重跑
        self.assertEqual(q['state'], 'done'); self.assertNotIn('left', q); self.assertIn('mp4', self.rp.QUEUE_EXP)
        rs = self.go('analyze,camswitch')                                     # 都做完了：不跑任何步驟
        self.assertEqual(self.calls, []); self.assertEqual((rs['queue']['state'], rs['queue']['steps']), ('done', []))

    def test_handoff_export_failure_does_not_block_mp4(self):             # winfix71：交棒檔（project）失敗不擋後面的 MP4；失敗仍記在排隊結果
        self.fail = {'project'}
        rs = self.go('project,mp4'); q = rs['queue']
        self.assertEqual(self.calls[-2:], ['project', 'mp4'])
        self.assertEqual((q['state'], q['step']), ('failed', 'project'))
        self.fail = {'mp4'}
        rs = self.go('project,mp4'); self.assertEqual((rs['queue']['state'], rs['queue']['step']), ('failed', 'mp4'))

    def test_order_follows_template_not_request(self):
        rs = self.go('mp4,camswitch,analyze')
        self.assertEqual(rs['queue']['items'], ['align', 'transcript', 'camswitch', 'mp4'])
        self.assertEqual(self.calls[-1], 'mp4')

    def test_fast_path_then_transcript(self):                             # -77：先只做對齊＋切機位；之後再排對齊＋逐字稿＝對齊不重做
        rs = self.go('align,camswitch')
        self.assertEqual(self.calls, ['setup', 'sync', 'cam_check', 'switch', 'apply_cuts']); self.assertNotIn('transcript', rs['steps'])
        rs = self.go('align,transcript')
        self.assertEqual(self.calls, ['transcript', 'captions']); self.assertEqual(rs['queue']['state'], 'done')

    def test_bad_items(self):
        for items, word in (('nope', '沒有這個項目'), ('', '沒有選任何項目')):
            with self.assertRaises(SystemExit) as e: self.go(items)
            self.assertIn(word, str(e.exception.code))
        with self.assertRaises(SystemExit) as e: self.go('trim_gaps')         # 沒有贅字結果、又沒排移除贅字
        self.assertIn('移除贅字', str(e.exception.code)); self.assertEqual(self.calls, [])
        os.makedirs(os.path.join(self.p, 'talk')); open(os.path.join(self.p, 'talk', 'cleanup_plan.json'), 'w').write('{}')
        self.go('trim_gaps'); self.assertEqual(self.calls, ['cuts', 'apply_cuts', 'captions'])

    def test_stale_cleared_only_when_finished(self):
        lp = os.path.join(self.p, 'logic.json')
        self.go('analyze,camswitch')
        self.rp.logic['stale_from'] = 'switch'; json.dump({'stale_from': 'switch'}, open(lp, 'w'))
        self.fail = {'apply_cuts'}; self.go('captions')
        self.assertEqual(self.calls, ['switch', 'apply_cuts']); self.assertEqual(json.load(open(lp)).get('stale_from'), 'switch')
        self.fail = set(); self.go('captions')
        self.assertNotIn('stale_from', json.load(open(lp)))

    def test_other_run_clears_queue_record(self):
        self.fail = {'sync'}; self.go('analyze'); self.fail = set()
        self.rp.ARGV = ['--project', self.p, '--only', 'sync']; self.rp.main()
        self.assertNotIn('queue', json.load(open(os.path.join(self.p, 'run_state.json'), encoding='utf-8')))

    def test_request_file(self):
        req = os.path.join(self.tmp, 'req.json'); json.dump({'project': self.p, 'action': 'queue', 'items': ['analyze', 'nope']}, open(req, 'w', encoding='utf-8'))
        r = subprocess.run([PY, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'run_pipeline.py'), '--request', req], capture_output=True, text=True, encoding='utf-8', errors='replace', cwd=ROOT, env=dict(os.environ, EDITDESK_HOME=self.tmp))
        self.assertNotEqual(r.returncode, 0); self.assertIn('沒有這個項目 nope', r.stdout + r.stderr)


if __name__ == '__main__':
    unittest.main(verbosity=1)
