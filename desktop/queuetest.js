// 排隊執行選取的項目（2026-12-04）的 App 內測試：EDITDESK_UITEST=1＋EDITDESK_TEST_TASKS=1＋EDITDESK_UITEST_JS=desktop/queuetest.js＋EDITDESK_LAYOUT=talk
// 專案＝已分析過的訪談專案複本（影音對齊～套用剪輯都完成、沒有移除贅字的結果）；要讓「停下來」那段成立，啟動前把複本的 exports 換成一個檔案（交棒輸出、MP4 都寫不進去）。
// 真的跑 run_pipeline --queue（影音對齊、機位判斷、切機位、套用、交棒輸出），不跑逐字稿；MP4 只走到寫不進去就失敗。結果在 preview.json 的 uitest；截圖 logs/reel_queue_*.png。
(async () => {
  const R = { ok: false }, sleep = ms => new Promise(r => setTimeout(r, ms)), call = (c, a) => window.APP.call(c, a), q = id => document.getElementById(id);
  const until = async (fn, ms = 30000, step = 200) => { const t = Date.now(); while (Date.now() - t < ms) { try { const v = await fn(); if (v) return v; } catch (e) {} await sleep(step); } return null; };
  const shot = n => call('test_shot', { name: 'queue_' + n }).catch(() => {});
  const TU = window.TASKS_UI, chip = q('taskChip'), flowT = () => (TU.list().find(t => t.id === 'flow') || {});
  const rowOf = () => { if (chip.getAttribute('aria-expanded') !== 'true') chip.click(); const r = document.querySelector('#taskPop .tk-row[data-kind="flow"]'); return r ? { name: (r.querySelector('.tk-nm') || {}).textContent || '', sub: [...r.querySelectorAll('.tk-sub')].map(e => e.textContent), btns: [...r.querySelectorAll('.tk-acts button')].map(b => b.dataset.k), cls: r.className } : null; };
  const closePop = () => { if (chip.getAttribute('aria-expanded') === 'true') chip.click(); };
  const box = id => document.querySelector('#flow input.fq[data-q="' + id + '"]');
  const view = () => Object.fromEntries([...document.querySelectorAll('#flow input.fq')].map(c => [c.dataset.q, (c.checked ? 'on' : 'off') + (c.disabled ? ':locked' : '')]));
  const set = (id, on) => { const c = box(id); if (c && !c.disabled && c.checked !== on) c.click(); };
  const only = async ids => { for (const d of QDEF) set(d.id, false); for (const d of QDEF) if (ids.includes(d.id)) set(d.id, true); await sleep(60); };
  const rs = () => call('run_state'), notify = async () => (await call('queue_test_notify', {})).last;
  try {
    showTab('flow'); await buildFlow(); await sleep(300);
    /* ---- 1 畫面：每個群組列前有勾選框、其餘項目一行、鈕在〔全自動執行〕旁；第一次預設勾 AI分析＋切機位 ---- */
    const U = R.ui = {};
    U.rows = [...document.querySelectorAll('#flow .fgrp')].map(e => e.dataset.group + ':' + !!e.querySelector('.fqc input.fq'));
    U.extras = [...document.querySelectorAll('#flow .fqx .fqi')].map(e => e.querySelector('input').dataset.q + ':' + e.textContent.trim());
    U.btns = [...document.querySelectorAll('#flow .ffull .btn')].map(b => b.id || b.dataset.auto); U.btnText = q('queueRun').textContent.trim(); U.pri = [...document.querySelectorAll('#flow .ffull .btn.pri')].length;
    U.default = view(); U.names = [...document.querySelectorAll('#flow input.fq')].every(c => (c.getAttribute('aria-label') || '').length > 2);
    { const a = q('queueRun').getBoundingClientRect(), b = document.querySelector('#flow .ffull .btn.pri').getBoundingClientRect(), f = q('flow').getBoundingClientRect(); U.sameRow = Math.abs(a.top - b.top) < 2; U.fits = a.right <= f.right + 1 && q('flow').scrollWidth <= q('flow').clientWidth + 1; }
    U.ok = U.rows.join() === 'video:false,analyze:false,camswitch:true,trim_words:true,trim_gaps:true' && U.extras.map(x => x.split(':')[0]).join() === 'apply,captions,project,mp4' && U.btns.join() === 'flow.group.full,queueRun' && U.pri === 1 && U.names && U.fits
      && U.default.align === 'on' && U.default.transcript === 'on' && U.default.camswitch === 'on' && U.default.trim_words === 'off' && U.default.mp4 === 'off' && U.extras[2] === 'project:' + stepName('project') && U.extras[3] === 'mp4:' + stepName('mp4');   /* 勾選框的名字跟計畫視窗（流程定義）同一個 */
    await shot('flow_default');
    /* ---- 2 勾選規則：被包含的項目鎖住、修剪停頓要先有贅字結果、都不勾＝鈕反灰；記住勾選 ---- */
    const K = R.rules = {};
    K.implied = [U.default.captions, U.default.apply].join();                       // AI分析含字幕、切機位含套用
    await only(['trim_gaps']); K.gapsAlone = view().trim_gaps; K.gapsTip = box('trim_gaps').closest('label').title;
    await only(['trim_words']); K.words = view(); K.lockTip = box('trim_gaps').closest('label').title;
    await only([]); K.none = q('queueRun').disabled; K.noneTip = q('queueRun').title;
    await only(['align', 'camswitch', 'project']); K.saved = (await call('queue_pref', {})).items.slice().sort().join();
    QDEF = null; await buildFlow(); await sleep(200); K.reloaded = view();                // 重新載入定義與勾選（＝下次開 App）
    K.ok = K.implied === 'on:locked,on:locked' && K.gapsAlone === 'off:locked' && /移除贅字/.test(K.gapsTip) && K.words.trim_gaps === 'on:locked' && K.words.apply === 'on:locked' && K.words.captions === 'on:locked' && /移除贅字/.test(K.lockTip)
      && K.none === true && K.noneTip.length > 3 && K.saved === 'align,camswitch,project' && K.reloaded.project === 'on' && K.reloaded.align === 'on' && K.reloaded.mp4 === 'off';
    /* ---- 3 確認視窗：列出會跑／略過；取消＝不跑 ---- */
    const C = R.confirm = {}; const rs0 = await rs(); C.before = Object.fromEntries(Object.entries(rs0.steps).map(([k, v]) => [k, v.state]));
    q('queueRun').click(); await until(() => !q('fullGo').hidden, 8000); C.title = q('fgT').textContent; C.total = q('fgTot').textContent;
    C.rows = [...q('fgList').children].map(e => e.textContent).reduce((a, x, i) => { if (i % 3 === 0) a.push([x]); else a[a.length - 1].push(x); return a; }, []).map(r => r[0] + '=' + r[1]);
    await shot('confirm'); document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); await sleep(200); C.closed = q('fullGo').hidden; C.notRun = !(await rs()).queue;
    C.ok = C.title === LC.t('queue.btn') && C.rows.length === 5 && C.rows.slice(0, 4).every(x => x.endsWith(STR.fullSkip)) && C.rows[4].endsWith(STR.fullRun) && C.closed && C.notRun;
    /* ---- 4 真的跑：影音對齊要重做 → 後面跟著重跑；任務區有進度與剩餘步驟；取消 → 繼續 → 做完 → 系統通知 ---- */
    const A = R.run = {}; await call('flow_test_fake', { action: 'craft', steps: { sync: null } }); await only(['align', 'transcript', 'camswitch']); await buildFlow();
    A.plan = (await openQueueGo(FLOW)).rows; q('fgOk').click();
    A.running = !!(await until(() => { const t = flowT(); return t.state === 'running' && t.queue && t.stepId === 'sync'; }, 40000));
    A.task = (({ step, steps, group, cancel, queue }) => ({ step, steps, group, cancel, left: queue && queue.left }))(flowT()); A.row = rowOf(); A.chip = chip.textContent.trim(); A.rowsBusy = [...document.querySelectorAll('#flow .fgrp')].map(e => e.dataset.group + ':' + e.className.replace(/fgrp|\bq\b|manual/g, '').trim()); A.btnBusy = q('queueRun').disabled;
    await sleep(400); await shot('task_running'); closePop(); await sleep(150); await shot('flow_running');
    A.cancelRes = await call('tasks_cancel', { id: 'flow' }); A.stopped = !!(await until(() => flowT().state === 'stopped', 15000)); A.rsCancel = ((await rs()).queue || {}).state; A.rowStopped = rowOf(); A.chipStopped = (chip.querySelector('.tk-t') || chip).textContent.trim();   /* 只看文字：夾具有「沒放進來的檔」時任務區多一列「對齊確認」，鈕上會多數字 */
    A.notifyAfterCancel = await notify(); await sleep(400); await shot('task_stopped'); closePop();
    A.resume = await call('tasks_resume', { id: 'flow' });
    A.done = await until(async () => { const x = (await rs()).queue; return x && x.state === 'done' ? x : null; }, 180000, 500);
    A.note = await until(notify, 15000); A.rowDone = await until(() => { const t = flowT(); return t.state === 'done' ? rowOf() : null; }, 8000); await sleep(400); await shot('task_done'); closePop();
    A.after = Object.fromEntries(Object.entries((await rs()).steps).map(([k, v]) => [k, v.state]));
    A.ok = A.plan.join() === 'sync:run,cam_check:run,transcript:skip,captions:skip,switch:run,apply_cuts:run' && A.running && A.task.steps === 4 && A.task.step === 1 && A.task.cancel === true && A.task.left.join() === 'cam_check,switch,apply_cuts' && A.row && A.row.name.startsWith(LC.t('tasks.names.flowQueue')) && A.row.sub.length === 2 && A.row.btns.includes('cancel') && A.btnBusy
      && A.stopped && A.rsCancel === 'cancelled' && !A.notifyAfterCancel && A.rowStopped && A.rowStopped.btns.includes('play') && A.rowStopped.sub[0] === LC.t('tasks.queueStopped.cancel', { k: 1, N: 4 }) && A.chipStopped === LC.t('tasks.queueStoppedChip.cancel') && A.resume && A.resume.ok && !!A.done && A.done.steps.join() === 'sync,cam_check,switch,apply_cuts'
      && !!A.note && A.note.title === LC.t('main.queue.doneTitle') && ['sync', 'cam_check', 'switch', 'apply_cuts', 'transcript'].every(k => A.after[k] === 'done');
    /* ---- 5 停下來：交棒輸出失敗不擋後面的輸出 MP4（winfix71，e582bbdb）→ MP4 照跑、這裡也寫不進去；說明停在哪一步、下一步怎麼做；通知一次。只有交棒失敗的情況見 tests/test_queue.py ---- */
    const F = R.fail = {}; await until(() => !flowRunning.length, 20000); await sleep(2500); await buildFlow(); await only(['project', 'mp4']);
    const n0 = await notify(); F.plan = (await openQueueGo(FLOW)).rows; q('fgOk').click();
    F.q = await until(async () => { const x = (await rs()).queue; return x && x.state === 'failed' ? x : null; }, 60000, 400);
    F.note = await until(async () => { const n = await notify(); return n && (!n0 || n.at !== n0.at) ? n : null; }, 15000);
    await until(() => flowT().state === 'error', 10000);   /* 通知由主程序先記下，頁面的任務清單晚一拍才收到 */
    F.task = (({ state, stepId, err, queue }) => ({ state, stepId, err: String(err || '').slice(0, 80), left: queue && queue.left }))(flowT()); F.row = rowOf(); await sleep(400); await shot('task_failed'); closePop();
    await buildFlow(); await sleep(300); F.line = (q('queueStop') || {}).textContent || ''; { const st = (await rs()).steps; F.project = (st.project || {}).state || 'none'; F.mp4 = (st.mp4 || {}).state || 'none'; } await shot('flow_failed');
    F.ok = F.plan.join() === 'project:run,mp4:run' && !!F.q && F.project === 'failed' && F.mp4 === 'failed' && F.q.step === 'mp4' && F.q.left.length === 0 && !!F.note && F.note.title === LC.t('main.queue.failTitle', { step: LC.t('tasks.steps.mp4') })
      && F.task.state === 'error' && F.task.stepId === 'mp4' && F.task.left.length === 0 && F.row && F.row.btns.includes('retry') && F.row.sub.length === 2 && F.line.includes(stepName('mp4'));
    R.ok = U.ok && K.ok && C.ok && A.ok && F.ok;
  } catch (e) { R.error = String((e && e.stack) || e); }
  try { console.log('queuetest done ' + JSON.stringify({ ok: R.ok, ui: R.ui && R.ui.ok, rules: R.rules && R.rules.ok, confirm: R.confirm && R.confirm.ok, run: R.run && R.run.ok, fail: R.fail && R.fail.ok, error: R.error })); } catch (e) {}
  return R;
})()
