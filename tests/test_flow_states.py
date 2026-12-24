"""flow77（2026-12-23 打包前全面再檢查・流程狀態機）：core/run_pipeline.py 與 core/pick_server.py 遇到「狀態檔壞掉、鎖檔殘留、PID 被別的程式重用、
執行中又改設定／回答對齊確認、步驟被中斷後再跑」時不能卡住，也不能默默丟掉使用者的決定。清單與判定見 knowledge/檢查_flow_2026-12-23.md。
python -I -X utf8 tests/test_flow_states.py            （約 15 秒；步驟用假的 run_step，不跑真的分析）

Corrupt    ：run_state.json 壞掉（半個檔、空檔、不是物件、步驟紀錄不是物件）→ 另存 run_state.bad.json、照常執行（以前每個按鈕都直接死在讀檔）。
Lock       ：run.lock 記的 PID 被別的程式重用 → 不算「已經有分析在跑」（以前永遠結束碼 4）；真的還在跑的照樣擋；鎖檔多記行程開始時間。
Interrupted：步驟停在 running 但行程已不在 → 全部執行不能把它當做完略過、--list 不顯示打勾、背景重算要算到它；別的 run_pipeline 還活著時不動它的狀態。
StaleMark  ：「設定改過」標記在執行中又被寫一次（回答對齊確認、改設定）→ 跑完不清掉、不往後移；執行前就有的照舊清掉；跑完不把開跑時讀的舊設定整份寫回去。
Scope      ：run_state 記這次是單步（only）／背景重算（auto），執行中記自己的 PID、跑完拿掉（外殼據此「繼續」同一個範圍、停止時殺得到）。
SyncFix    ：分析還在跑時送對齊決定 → 決定與標記都寫進去（結束碼 4＝這次不重跑，等跑完自動重算）。
Server     ：/run_state 讀到形狀不對的狀態檔不丟例外；用戶端中途斷線不印整段 traceback。"""
import importlib, io, json, os, shutil, subprocess, sys, tempfile, threading, time, unittest, urllib.request
from contextlib import redirect_stdout, redirect_stderr
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'core'))
PY = sys.executable
RUN = [PY, '-I', '-X', 'utf8', os.path.join(ROOT, 'core', 'run_pipeline.py')]
NOTE = '已取消，等重新計算'
VIDEO = ['setup', 'sync', 'cam_check', 'switch', 'apply_cuts']


def make_project(tmp, name='f'):
    p = os.path.join(tmp, name); os.makedirs(os.path.join(p, 'speaker_switch'))
    json.dump({'name': name, 'mode': '訪談長片'}, open(os.path.join(p, 'project.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    return p


def load_rp(proj):
    """把 run_pipeline 當模組載入（頂層只讀專案與流程定義，不開跑）。"""
    old = sys.argv; sys.argv = ['run_pipeline.py', '--project', proj]
    try:
        sys.modules.pop('run_pipeline', None); return importlib.import_module('run_pipeline')
    finally: sys.argv = old


def cli(proj, *a, home=None):
    r = subprocess.run(RUN + ['--project', proj] + list(a), capture_output=True, text=True, encoding='utf-8', errors='replace', cwd=ROOT,
                       env=dict(os.environ, EDITDESK_HOME=home or os.path.dirname(proj), PYTHONUTF8='1'))
    return r.returncode, (r.stdout or '') + (r.stderr or '')


def sleeper(): return subprocess.Popen([PY, '-c', 'import time; time.sleep(120)'])


def dead_pid():
    p = subprocess.Popen([PY, '-c', 'pass']); p.wait(); return p.pid


def stamp(t): return time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(t))


def J(p): return json.load(open(p, encoding='utf-8'))


def W(p, o): json.dump(o, open(p, 'w', encoding='utf-8'), ensure_ascii=False)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='flow77_'); os.environ['EDITDESK_HOME'] = self.tmp
        self.p = make_project(self.tmp); self.kids = []
        self.rsf = os.path.join(self.p, 'run_state.json'); self.lock = os.path.join(self.p, 'run.lock'); self.lp = os.path.join(self.p, 'logic.json'); self.pj = os.path.join(self.p, 'project.json')

    def tearDown(self):
        for k in self.kids:
            try: k.kill(); k.wait()
            except Exception: pass
        shutil.rmtree(self.tmp, True)

    def kid(self):
        k = sleeper(); self.kids.append(k); return k

    def harness(self):
        """假的 run_step：每一步只記名字、標 done；self.during[步驟 id]＝那一步「執行中」要做的事（模擬使用者同時在改東西）。"""
        self.rp = rp = load_rp(self.p); self.calls = []; self.during = {}

        def fake(step, st):
            rec = st['steps'].setdefault(step['id'], {}); self.calls.append(step['id'])
            if step.get('kind') == 'setting' and not step.get('run'): rec.update(state='setting'); return 'setting'
            if step['id'] in self.during: self.during[step['id']]()
            rec.update(state='done', seconds=1, ended=rp.now()); return 'done'
        rp.run_step = fake
        return rp

    def go(self, *argv):
        self.calls.clear(); self.rp.ARGV = ['--project', self.p] + list(argv); self.rp.QUEUE_EXP.clear()
        buf = io.StringIO()
        with redirect_stdout(buf): self.rp.main()
        self.out = buf.getvalue()
        return J(self.rsf) if os.path.exists(self.rsf) else {}

    def state(self, done=(), **more):
        steps = {i: {'state': 'done', 'ended': stamp(time.time())} for i in done}; steps.update(more)
        W(self.rsf, {'mode': 'talk', 'flow': '訪談', 'steps': steps, 'waiting': None}); return steps


class Corrupt(Base):
    def test_half_written_state_does_not_kill_every_run(self):
        open(self.rsf, 'w', encoding='utf-8').write('{"mode": "talk", "steps": {"sync": {"state": "do')
        rc, out = cli(self.p, '--list')
        self.assertEqual(rc, 0, out[-400:])
        bad = os.path.join(self.p, 'run_state.bad.json')
        self.assertTrue(os.path.exists(bad)); self.assertIn('"do', open(bad, encoding='utf-8').read())     # 壞的那份留著（回報時看得到）
        self.assertIn('run_state.bad.json', out)                                                          # 有告訴使用者
        rc, out = cli(self.p, '--only', 'setup')
        self.assertEqual(rc, 0, out[-400:]); self.assertEqual(J(self.rsf)['steps']['setup']['state'], 'setting')

    def test_empty_and_wrong_shapes(self):
        for txt in ('', '[]', '"x"', '{"mode": "talk", "steps": null}', '{"mode": "talk", "steps": {"sync": null, "setup": {"state": "setting"}}}', '{"mode": "talk", "steps": []}'):
            open(self.rsf, 'w', encoding='utf-8').write(txt)
            rc, out = cli(self.p, '--only', 'setup')
            self.assertEqual(rc, 0, '%r → %s' % (txt, out[-300:]))
            self.assertEqual(J(self.rsf)['steps']['setup']['state'], 'setting', txt)


class Lock(Base):
    def test_proc_born(self):
        rp = load_rp(self.p); k = self.kid(); time.sleep(0.3)
        b = rp.proc_born(k.pid)
        self.assertIsNotNone(b); self.assertLess(abs(b - time.time()), 30)
        self.assertIsNone(rp.proc_born(dead_pid()))
        self.assertTrue(rp.pid_ours(k.pid)); self.assertTrue(rp.pid_ours(k.pid, born=b)); self.assertTrue(rp.pid_ours(k.pid, before=time.time() + 5))
        self.assertFalse(rp.pid_ours(k.pid, born=b - 500))                    # 當初記的行程 500 秒前就開始了：這個是後來才出現的別人
        self.assertFalse(rp.pid_ours(k.pid, before=time.time() - 500))        # 鎖是 500 秒前寫的，這個行程卻是剛剛才開始
        self.assertFalse(rp.pid_ours(dead_pid())); self.assertFalse(rp.pid_ours(None))

    def test_reused_pid_is_not_busy(self):
        k = self.kid(); time.sleep(0.3)
        for lock in ({'pid': k.pid, 'started': stamp(time.time() - 3600), 'argv': []},                    # 舊格式：只有 started
                     {'pid': k.pid, 'started': stamp(time.time() - 3600), 'born': time.time() - 3700, 'argv': []}):
            W(self.lock, lock)
            rc, out = cli(self.p, '--only', 'setup')
            self.assertEqual(rc, 0, out[-400:]); self.assertNotIn('"busy"', out)
            self.assertFalse(os.path.exists(self.lock))                                                   # 跑完鎖有放掉

    def test_live_run_still_blocks(self):
        rp = load_rp(self.p); k = self.kid(); time.sleep(1.2)
        for lock in ({'pid': k.pid, 'started': stamp(time.time()), 'argv': []},
                     {'pid': k.pid, 'started': stamp(time.time()), 'born': rp.proc_born(k.pid), 'argv': []}):
            W(self.lock, lock)
            rc, out = cli(self.p, '--only', 'setup')
            self.assertEqual(rc, 4, out[-400:]); self.assertIn('"busy": true', out)
            self.assertEqual(J(self.lock)['pid'], k.pid)                                                  # 別人的鎖不能動

    def test_lock_and_state_record_who_is_running(self):
        rp = self.harness(); seen = {}
        self.during['sync'] = lambda: seen.update(lock=J(self.lock), rs=J(self.rsf))
        rs = self.go('--only', 'sync')
        self.assertEqual(seen['lock']['pid'], os.getpid()); self.assertLess(abs(seen['lock']['born'] - rp.proc_born(os.getpid())), 2)
        self.assertEqual(seen['rs'].get('pid'), os.getpid())                  # 執行中：外殼要停止時殺得到 run_pipeline 本身（步驟還沒開子行程也一樣）
        self.assertNotIn('pid', rs); self.assertFalse(os.path.exists(self.lock) and J(self.lock).get('pid') != os.getpid())


    def test_born_written_to_files_is_plain_json(self):
        rp = load_rp(self.p)
        b = rp.born_of(os.getpid()); self.assertIsInstance(b, float); self.assertTrue(b == b and b not in (float('inf'), float('-inf')))
        self.assertIsNone(rp.born_of(dead_pid()))
        rp.proc_born = lambda pid: float('inf')                               # Windows：行程在、但不是我們開得了的
        self.assertIsNone(rp.born_of(1))                                      # 不能把 inf 寫進檔（JSON 沒有 Infinity，外殼會整份讀不出來）
        self.assertFalse(rp.pid_ours(os.getpid(), born=time.time()))          # 開不了的行程不可能是我們當初記的那個

    def test_empty_lock_file_does_not_block(self):
        open(self.lock, 'w').close()                                          # 斷電留下的空鎖檔
        rc, out = cli(self.p, '--only', 'setup')
        self.assertEqual(rc, 0, out[-400:]); self.assertFalse(os.path.exists(self.lock))


class Interrupted(Base):
    def test_start_does_not_skip_dead_running_step(self):
        self.state(rescan={'state': 'manual'}, setup={'state': 'setting'}, sync={'state': 'running', 'pid': dead_pid(), 'started': stamp(time.time() - 60)})
        self.harness(); self.go()
        self.assertEqual(self.calls[:2], ['sync', 'cam_check'])               # 被中斷的影音對齊要重跑，不是從下一步開始

    def test_list_does_not_tick_interrupted_step(self):
        self.state(setup={'state': 'setting'}, sync={'state': 'running', 'pid': dead_pid(), 'started': stamp(time.time() - 60)})
        rc, out = cli(self.p, '--list'); line = next(l for l in out.splitlines() if '影音對齊' in l and '群組' not in l)
        self.assertNotIn('✓', line); self.assertIn('cancelled', line)

    def test_running_without_pid_is_recomputed(self):
        self.state(['cam_check', 'switch', 'apply_cuts'], setup={'state': 'setting'}, sync={'state': 'running', 'pid': None, 'started': stamp(time.time() - 60)})
        W(self.lp, {'stale_from': 'sync'})
        self.harness(); self.go('--auto-stale')
        self.assertEqual(self.calls, ['sync', 'cam_check', 'switch', 'apply_cuts'])   # 還沒記到 PID 就被停掉的步驟也要算進去
        self.assertNotIn('stale_from', J(self.lp))

    def test_reused_step_pid_is_treated_as_dead(self):
        k = self.kid(); time.sleep(0.3)
        self.state(['cam_check'], setup={'state': 'setting'}, sync={'state': 'running', 'pid': k.pid, 'pid_born': time.time() - 900, 'started': stamp(time.time() - 900)})
        rp = load_rp(self.p); st = rp.load_state()
        self.assertEqual((st['steps']['sync']['state'], st['steps']['sync']['note']), ('done', NOTE))

    def test_other_live_run_is_left_alone(self):
        rp = load_rp(self.p); k = self.kid(); time.sleep(0.3)
        W(self.lock, {'pid': k.pid, 'started': stamp(time.time()), 'born': rp.proc_born(k.pid), 'argv': []})
        self.state(setup={'state': 'setting'}, sync={'state': 'running', 'pid': None, 'started': stamp(time.time())})
        self.assertEqual(rp.load_state()['steps']['sync']['state'], 'running')   # 另一個 run_pipeline 正在跑這一步（還沒開子行程）：不能改成已取消


    def test_step_that_cannot_start_is_reported(self):
        self.harness(); self.state(setup={'state': 'setting'})

        def boom(): raise OSError(63, 'File name too long')                   # log 檔開不了、路徑太長、沒有權限…
        self.during['sync'] = boom
        rs = self.go('--group', 'video')                                      # 以前：例外一路往外丟，run_pipeline 死掉、畫面沒有說明
        self.assertEqual(rs['steps']['sync']['state'], 'failed'); self.assertIn('File name too long', rs['steps']['sync']['note'])
        self.assertEqual(self.calls, ['setup', 'sync']); self.assertNotIn('pid', rs)       # 後面的步驟沒跑；收尾照做

    def test_nothing_left_to_run_clears_stopped_record(self):
        rp = self.harness(); done = [x['id'] for x in rp.FLOW['steps'] if x['id'] not in ('rescan', 'setup')]
        for argv in (('--group', 'video'), ()):                               # 按〔繼續〕（同一群組／全部執行）但其實都做完了
            st = self.state(done, rescan={'state': 'manual'}, setup={'state': 'setting'})
            W(self.rsf, {'mode': 'talk', 'flow': '訪談', 'steps': st, 'waiting': None, 'cancelled': {'why': 'cancel', 'step': 'sync', 'group': 'video' if argv else None}})
            rs = self.go(*argv); self.assertEqual(self.calls, []); self.assertNotIn('cancelled', rs, argv)   # 留著的話，外殼會一直顯示「已停止，可繼續」、按了又回來


class StaleMark(Base):
    def user_decides(self, key='B'):
        """執行中使用者回答了對齊確認（另一個 run_pipeline 把決定寫進 project.json、標 stale_from＝sync，然後因為忙碌結束）。"""
        def f():
            P = J(self.pj); P.setdefault('podcast', {}).setdefault('sync_fix', {})[key] = {'mode': 'ignore', 'at': stamp(time.time())}; W(self.pj, P)
            lg = J(self.lp) if os.path.exists(self.lp) else {}; lg['stale_from'] = 'sync'; W(self.lp, lg)
        return f

    def test_group_keeps_mark_set_during_run(self):
        self.harness(); self.during['cam_check'] = self.user_decides()
        self.go('--group', 'video')
        self.assertEqual(self.calls, VIDEO)
        self.assertEqual(J(self.lp).get('stale_from'), 'sync')                # 影音對齊是在決定之前跑的：標記要留著，跑完由背景重算套用

    def test_group_clears_mark_set_before_run(self):
        W(self.lp, {'stale_from': 'sync', 'params': {}}); self.harness()
        self.go('--group', 'video')
        self.assertNotIn('stale_from', J(self.lp))

    def test_group_step_rewriting_file_itself_is_not_a_change(self):
        W(self.lp, {'stale_from': 'sync', 'params': {}}); self.harness()
        self.during['sync'] = lambda: W(self.lp, dict(J(self.lp), synced='2026-12-23 10:00', edit_fps=[30, 1]))   # 步驟自己重寫 logic.json（起點改了、記 fps）不是使用者又改設定
        self.go('--group', 'video')
        self.assertNotIn('stale_from', J(self.lp))                            # 不然每次都多重算一輪

    def test_group_does_not_clear_when_stale_step_was_skipped(self):
        self.state(['sync', 'cam_check', 'transcript', 'captions', 'switch'], setup={'state': 'setting'})
        W(self.lp, {'stale_from': 'sync'}); self.harness()
        self.go('--group', 'full')
        self.assertNotIn('sync', self.calls)                                  # 已完成的略過
        self.assertEqual(J(self.lp).get('stale_from'), 'sync')                # 影音對齊這次沒重跑：改過的設定還沒生效，不能清

    def test_only_keeps_mark_set_during_run(self):
        self.harness(); self.during['sync'] = self.user_decides()
        self.go('--only', 'sync')
        self.assertEqual(J(self.lp).get('stale_from'), 'sync')                # 不能移到下一步（這次的對齊沒用到新決定）

    def test_only_moves_mark_set_before_run(self):
        W(self.lp, {'stale_from': 'sync'}); self.harness()
        self.go('--only', 'sync')
        self.assertEqual(J(self.lp).get('stale_from'), 'cam_check')

    def test_auto_stale_keeps_second_decision(self):
        self.state(['sync', 'cam_check', 'switch', 'apply_cuts'], setup={'state': 'setting'})
        W(self.pj, dict(J(self.pj), podcast={'sync_fix': {'A': {'mode': 'ignore', 'at': '2026-12-23 10:00:00'}}})); W(self.lp, {'stale_from': 'sync'})
        self.harness(); self.during['cam_check'] = self.user_decides('B')     # 第一個決定重算到一半，使用者又決定了第二項
        self.go('--auto-stale')
        self.assertEqual(self.calls, ['sync', 'cam_check', 'switch', 'apply_cuts'])
        self.assertEqual(J(self.lp).get('stale_from'), 'sync')                # 第二個決定還沒算進去：標記留著再算一次

    def test_auto_stale_clears_when_nothing_changed(self):
        self.state(['sync', 'cam_check', 'switch', 'apply_cuts'], setup={'state': 'setting'}); W(self.lp, {'stale_from': 'sync'})
        self.harness(); self.go('--auto-stale')
        self.assertNotIn('stale_from', J(self.lp))

    def test_queue_end_does_not_write_back_old_settings(self):
        self.state(['sync', 'cam_check', 'transcript', 'captions', 'switch', 'apply_cuts'], setup={'state': 'setting'})
        W(self.lp, {'stale_from': 'switch', 'params': {}}); self.harness()
        self.during['apply_cuts'] = lambda: W(self.lp, {'stale_from': 'switch', 'params': {'podcast.switch.min_shot_s': 4.0}})   # 排隊跑到一半使用者改了設定
        self.go('--queue', 'captions')
        self.assertEqual(self.calls, ['switch', 'apply_cuts'])
        lg = J(self.lp)
        self.assertEqual(lg.get('params'), {'podcast.switch.min_shot_s': 4.0})   # 以前：跑完把開跑時讀的 logic.json 整份寫回，剛改的設定不見
        self.assertEqual(lg.get('stale_from'), 'switch')                         # 機位切換是在改設定之前跑的：留著重算

    def test_queue_end_still_clears_plain_mark(self):
        self.state(['sync', 'cam_check', 'transcript', 'captions', 'switch', 'apply_cuts'], setup={'state': 'setting'})
        W(self.lp, {'stale_from': 'switch', 'params': {'a.b': 1}}); self.harness()
        self.go('--queue', 'captions')
        self.assertEqual(J(self.lp), {'params': {'a.b': 1}})


class Scope(Base):
    def test_scope_is_recorded(self):
        self.harness(); seen = {}
        self.during['sync'] = lambda: seen.update(J(self.rsf))
        self.go('--only', 'sync'); self.assertEqual((seen.get('only'), seen.get('group'), seen.get('auto')), ('sync', None, None))
        self.go('--group', 'video'); self.assertEqual((seen.get('only'), seen.get('group'), seen.get('auto')), (None, 'video', None))
        W(self.lp, {'stale_from': 'sync'}); self.rp.logic['stale_from'] = 'sync'; seen.clear()
        self.go('--auto-stale'); self.assertEqual((seen.get('only'), seen.get('group'), seen.get('auto')), (None, None, True))
        self.state(setup={'state': 'setting'}); seen.clear(); rs = self.go('--queue', 'align'); self.assertEqual((seen.get('only'), seen.get('group'), seen.get('auto')), (None, 'queue', None))
        self.assertFalse({'only', 'auto', 'pid', 'pid_born'} & set(rs))        # 跑完不留

    def test_export_wait_flag_is_recorded(self):
        self.harness(); seen = {}; self.state(['sync'])
        self.during['mp4'] = lambda: seen.update(J(self.rsf))
        rs = self.go('--only', 'mp4', '--wait-dn'); self.assertEqual((seen.get('only'), seen.get('wait_dn')), ('mp4', True))   # 輸出被停掉後按〔繼續〕要接回「輸出 MP4、等降噪做完」
        self.assertFalse({'only', 'wait_dn'} & set(rs))
        seen.clear(); self.go('--only', 'mp4'); self.assertEqual((seen.get('only'), seen.get('wait_dn')), ('mp4', None))


class SyncFix(Base):
    def test_decision_while_busy_is_kept_for_later(self):
        rp = load_rp(self.p); k = self.kid(); time.sleep(0.3)
        W(self.pj, {'name': 'f', 'mode': '訪談長片', 'podcast': {'sync_unsure': {'B': {'level': 'low', 'offset_s': 1.5}}}})
        W(self.lock, {'pid': k.pid, 'started': stamp(time.time()), 'born': rp.proc_born(k.pid), 'argv': []})
        req = os.path.join(self.tmp, 'req.json'); W(req, {'project': self.p, 'action': 'sync_fix', 'fixes': {'B': {'mode': 'ignore'}}})
        r = subprocess.run(RUN + ['--request', req], capture_output=True, text=True, encoding='utf-8', errors='replace', cwd=ROOT, env=dict(os.environ, EDITDESK_HOME=self.tmp, PYTHONUTF8='1'))
        self.assertEqual(r.returncode, 4, (r.stdout + r.stderr)[-400:])
        self.assertEqual(J(self.pj)['podcast']['sync_fix']['B']['mode'], 'ignore')
        self.assertEqual(J(self.lp).get('stale_from'), 'sync')


class Server(Base):
    def serve(self):
        import pick_server as P
        P.TOKEN = ''; srv = P.Server(('127.0.0.1', 0), P.H); P.CFG['port'] = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start(); self.addCleanup(srv.shutdown); self.addCleanup(srv.server_close)
        return P, 'http://127.0.0.1:%d' % srv.server_address[1]

    def get(self, base, proj):
        return json.loads(urllib.request.urlopen(base + '/run_state?' + urllib.parse.urlencode({'project': proj}), timeout=10).read().decode('utf-8'))

    def test_run_state_bad_shapes(self):
        err = io.StringIO()
        with redirect_stderr(err):
            P, base = self.serve()
            for txt in ('[]', '"x"', '{"steps": null}', '{"steps": {"sync": null, "setup": {"state": "setting"}}}', '{"steps": {"sync": {"state": "running", "pid": null}}}', '{"mode": "ta'):
                open(self.rsf, 'w', encoding='utf-8').write(txt)
                j = self.get(base, self.p)
                self.assertIsInstance(j.get('steps'), dict, txt); self.assertIn('has_cleanup', j)
                self.assertTrue(all(isinstance(v, dict) for v in j['steps'].values()), txt)
        self.assertNotIn('Traceback', err.getvalue())

    def test_client_abort_is_quiet(self):
        import pick_server as P
        srv = P.Server(('127.0.0.1', 0), P.H); self.addCleanup(srv.server_close)
        for exc, loud in ((ConnectionAbortedError(10053, '連線已被您主機上的軟體中止'), False), (BrokenPipeError(32, 'Broken pipe'), False), (ConnectionResetError(54, 'reset'), False), (ValueError('真的錯誤'), True)):
            err = io.StringIO()
            with redirect_stderr(err):
                try: raise exc
                except Exception: srv.handle_error(None, ('127.0.0.1', 1))
            self.assertEqual('Traceback' in err.getvalue(), loud, repr(exc))


if __name__ == '__main__':
    unittest.main(verbosity=1)
