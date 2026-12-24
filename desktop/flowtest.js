// 「人物對應」套用 → 自動跑「影片分析」群組（#25，2026-11-11 作者；原本要再按「從那步重跑」）→ 流程狀態輪詢 → 再換回來；另驗 ③自動修剪 的「刪 N 處、標記 M 處」與群組失敗顯示（EDITDESK_FLOWTEST=1 時由 main.js 注入）。會改專案，只用在測試專案。
(async () => {
  const R = {}; const sleep = ms => new Promise(r => setTimeout(r, ms));
  const waitIdle = async (max) => { for (let i = 0; i < max; i++) { await sleep(2000); const rs = await window.APP.call('run_state'); const st = rs.steps || {}; const running = Object.values(st).some(r => r.state === 'running'); R.chip = $('tabFlow').textContent; if (!running && i >= 1) return st; } return null; };
  const sampleRun = async () => { const txt = [], chips = [], grp = [], grpIds = new Set(); let rec = null; showTab('flow');   /* 執行中進度（2026-11-04）：右欄流程那一步顯示「執行中 0:42／上次 2:09」，每秒跳 */
    for (let i = 0; i < 80; i++) { const rs = await window.APP.call('run_state'); const run = Object.entries((rs && rs.steps) || {}).filter(([, r]) => r.state === 'running');
      if (run.length) { if (rs.group) grpIds.add(rs.group); if (!document.querySelector('#flow .fstep.running')) await buildFlow(); const e = document.querySelector('#flow .fstep.running .fst'); if (e) txt.push(e.textContent); const ge = document.querySelector('#flow .fgrp.running .fst'); if (ge) grp.push(ge.closest('.fgrp').dataset.group + '|' + ge.textContent); chips.push($('tabFlow').textContent); const r0 = run[0][1]; rec = { step: run[0][0], started_at: !!r0.started_at, last_seconds: r0.last_seconds == null ? null : r0.last_seconds, elapsed_s: r0.elapsed_s == null ? null : r0.elapsed_s }; if (txt.length >= 6) break; }
      else if (txt.length) break;
      await sleep(150); }
    return { text: [...new Set(txt)].slice(0, 6), chip: [...new Set(chips)].slice(0, 4), grp: [...new Set(grp)].slice(0, 6), groups: [...grpIds], rec, ok: txt.length ? txt.every(t => /執行中 \d+:\d\d/.test(t)) : null }; };   /* 步驟 0.1 秒就跑完時抓不到「執行中」：不算失敗（null），格式另由 runFmt 驗 */
  try {
    showTab('who'); await sleep(4500);
    const cards = () => [...document.querySelectorAll('#who .who .cam')].filter(c => c.querySelector('.who-sp')); const on = c => [...c.querySelectorAll('.who-sp input')].filter(x => x.checked).map(x => x.dataset.sp);   /* 2026-11-04 起「人物對應」是勾選鈕（同一台可多人），不是下拉選單 */
    for (let i = 0; i < 120 && cards().length < 2; i++) await sleep(500);   /* 全新夾具沒有縮圖快取：等機位卡出現（同 uitest） */
    R.camsBefore = cards().map(c => on(c).join('+'));
    if (cards().length < 2) { R.error = '少於兩台特寫機'; return R; }
    const swap = async () => {
      const cs = cards(); const a = on(cs[0]), b = on(cs[1]); const tick = (c, sp) => { const cb = [...c.querySelectorAll('.who-sp input')].find(x => x.dataset.sp === sp); if (cb && !cb.checked) cb.click(); };   /* 對調：第一台改勾第二台的人、第二台改勾第一台的人（勾了別台會自動取消） */
      for (const sp of b) tick(cs[0], sp); for (const sp of a) tick(cs[1], sp);
      document.querySelector('#who .who .acts .btn.pri').click();
      const before = D.cams.map(c => c.key + c.source).join('|');
      for (let i = 0; i < 80; i++) { await sleep(500); const st = document.querySelector('#who .acts .st'); if (st && /失敗|不能/.test(st.textContent)) return st.textContent; if (D.cams.map(c => c.key + c.source).join('|') !== before) return 'swapped'; }
      return 'timeout';
    };
    R.apply1 = await swap(); await sleep(2500);                         // 套用後 boot(true) 會重載
    R.flowWarn = (document.querySelector('#flow .st.warn') || {}).textContent || null;
    R.run1Text = await sampleRun(); R.run1 = R.run1Text.groups.join() || 'no-run';   /* 套用後自動跑 → run_state.group＝video */
    showTab('flow'); await sleep(1500); R.chipRunning = $('tabFlow').textContent;
    const st1 = await waitIdle(120); R.steps1 = st1 && Object.fromEntries(Object.entries(st1).map(([k, r]) => [k, r.state]));
    await sleep(3000);                                                  // pollFlow 偵測完成後 boot(true)
    R.camsAfter1 = D.cams.map(c => c.key + ':' + c.source.slice(-10));
    R.titleAfter1 = $('title').textContent;
    showTab('who'); await sleep(4500); R.apply2 = await swap(); await sleep(2500);
    R.run2Text = await sampleRun(); R.run2 = R.run2Text.groups.join() || 'no-run'; R.lastShown = R.run2Text.text.some(t => /／上次 \d+:\d\d/.test(t));   /* 第二次跑同一步：要顯示上次耗時 */
    const st2 = await waitIdle(120); R.steps2 = st2 && Object.fromEntries(Object.entries(st2).map(([k, r]) => [k, r.state]));
    { const ex = stateText('running', { started_at: Date.now() / 1000 - 42.3, last_seconds: 129 }); const st = (await window.APP.call('run_state')).steps || {}; const sw = st.switch || {};   /* 步驟太快（<1 秒）時輪詢可能看不到執行中：另外用 stateText 驗格式，並確認 run_state 有記 started_at／last_seconds */
      R.runFmt = { sample: ex, ok: ex === '執行中 0:42／上次 2:09' }; R.runData = { started_at: !!sw.started_at, last_seconds: sw.last_seconds == null ? null : sw.last_seconds, seconds: sw.seconds };
      const live = [R.run1Text, R.run2Text].filter(x => x.text.length); R.runLive = live.length; R.runTextOk = R.runFmt.ok && live.every(x => x.ok) && !!sw.started_at && sw.last_seconds != null; }
    await sleep(3000); R.camsAfter2 = D.cams.map(c => c.key + ':' + c.source.slice(-10)); R.stale = (await window.APP.call('run_state')).stale_from || null;
    { const A = R.autoVideo = { run1: R.run1, run2: R.run2, grpText: [...R.run1Text.grp, ...R.run2Text.grp].slice(0, 6), steps1: R.steps1, stale: R.stale };   /* 套用＝自動跑影片分析：兩次都是 video 群組、五步（排列為設定）跑完、設定改過提示清掉 */
      const ok5 = st => !!st && ['sync', 'cam_check', 'switch', 'apply_cuts'].every(k => st[k] === 'done');
      A.grpTextOk = A.grpText.every(t => /^\w+\|\d\/\d：.+執行中 \d+:\d\d/.test(t));   /* 2026-11-21：套用後可能由 video 群組、也可能由設定改了的自動重算先啟動（兩者擇一，另一個等它） */
      A.ok = (ok5(R.steps1) || (ok5(R.steps2) && /video/.test(R.run1 + R.run2))) && ok5(R.steps2) &&   /* 設定改過的自動重算（贅字移除）與 video 群組誰先啟動不固定（Windows 約一半機率先跑贅字）：第一次沒跑到 video 時，第二次要有 */  R.stale === null && A.grpTextOk && R.apply1 === 'swapped' && R.apply2 === 'swapped'; }
    { const T = R.trim = {}; const t0 = Date.now(); const j = await window.APP.call('run_step', { action: 'group', step: 'trim_words' }); T.start = j && (j.ok || j.error);   /* 移除贅字：跑完顯示「刪 N 處、標記 M 處」，點了跳逐字稿 */
      await sleep(1500); const st = await waitIdle(90); T.secs = Math.round((Date.now() - t0) / 100) / 10; T.steps = st && ['cleanup', 'cuts', 'apply_cuts'].map(k => k + ':' + (st[k] || {}).state + ':' + (st[k] || {}).seconds);
      await sleep(3000); showTab('flow'); await buildFlow(); const row = document.querySelector('#flow .fgrp[data-group="trim_words"] .fst'); T.row = row && row.textContent; const l = $('trimSum'); T.sum = l && l.textContent;
      if (l) { l.click(); await sleep(600); T.tab = document.querySelector('#tabTx[aria-selected="true"]') ? 'tx' : 'other'; const w = document.querySelector('#txb .w.jump'); T.jumpWord = w && w.textContent; T.jumpA = w && Number(w.dataset.a); }
      T.counts = ((st || {}).cleanup || {}).counts || null;
      T.ok = !!st && ['cleanup', 'cuts', 'apply_cuts'].every(k => (st[k] || {}).state === 'done') && /^完成/.test(T.row || '') && /^刪 \d+ 處、標記 \d+ 處$/.test(T.sum || '') && T.tab === 'tx' && (T.counts && T.counts.flag ? !!T.jumpWord : true); }
    { const F = R.fail = {}; const g = flowGroups.find(x => x.id === 'video'); const FI = await window.APP.call('flow_info');   /* 群組失敗：清楚顯示是哪一步壞（用假的 run_state 驗彙總；真的失敗會自動展開進階、捲到那一列） */
      const fake = { sync: { state: 'done', seconds: 2 }, cam_check: { state: 'failed', note: 'boom' }, switch: { state: 'done' } };
      const i1 = grpInfo(g, FI, fake, null), i2 = grpInfo(g, FI, { sync: { state: 'running', started_at: Date.now() / 1000 - 3 } }, 'video'), i3 = grpInfo(g, FI, { sync: { state: 'running', started_at: Date.now() / 1000 } }, 'analyze');
      F.failed = i1.text; F.running = i2.text; F.otherGroup = i3.state;
      F.ok = i1.state === 'failed' && i1.text === '失敗在：機位判斷' && /^1\/4：影音對齊 執行中 0:0\d/.test(i2.text) && i3.state !== 'running'; }
    { const A = R.autoStale = {};   /* 2026-11-21：改設定→自動背景重算→沒有「要重跑」警告；重算中又改＝取消舊的用新的 */
      const rsx = async () => await window.APP.call('run_state'); const idleX = async (max) => { for (let i = 0; i < max; i++) { await sleep(1000); const r = await rsx(); if (!Object.values(r.steps || {}).some(q => q.state === 'running') && !r.stale_from) return r; } return null; };
      const set = v => window.APP.call('save_edit', { module: 'qc.av_sync', doc: { params: { p1: v } } });
      const r0 = await rsx(); A.t0 = (r0.steps.switch || {}).started_at; const clean0 = (r0.steps.cleanup || {}).started_at;
      const j1 = await set(3); A.set1 = !!(j1 && j1.ok); A.stale1 = j1 && j1.stale_from;
      let runX = null; for (let i = 0; i < 160 && !runX; i++) { await sleep(120); const r = await rsx(); runX = Object.entries(r.steps || {}).find(([, q]) => q.state === 'running'); }
      A.running = runX && runX[0]; A.startedAuto = !!runX;
      if (runX) { await sleep(1200); const j2 = await set(4); A.set2 = !!(j2 && j2.ok); }   /* 重算中又改 */
      const rEnd = await idleX(150); A.finished = !!rEnd; const st = (rEnd && rEnd.steps) || {};
      A.stale = rEnd ? rEnd.stale_from || null : 'timeout'; A.switchRerun = (st.switch || {}).started_at !== A.t0; A.transcriptKept = (st.transcript || {}).started_at === (r0.steps.transcript || {}).started_at;   /* 逐字稿（重活）不因對時設定重跑 */
      A.stepStates = Object.fromEntries(Object.entries(st).filter(([k]) => ['sync', 'cam_check', 'captions', 'switch', 'cleanup', 'cuts', 'apply_cuts'].includes(k)).map(([k, q]) => [k, q.state]));
      showTab('flow'); await buildFlow(); await sleep(400); A.warnShown = !!document.querySelector('#flow .st.warn') || /要重跑/.test(($('flow') || {}).textContent || '');
      A.ok = A.set1 && A.startedAuto && A.transcriptKept && A.finished && A.stale === null && A.switchRerun && !A.warnShown && Object.values(A.stepStates).every(v => v === 'done'); }
    { const U = R.audioSum = {};   /* 影音對齊後的聲音整理摘要（小安夾具沒有 talk/automix.json：G2 起由 test_seed_audio 在讀之前補種——必須在 waitIdle 之後，同步步驟重跑會換掉 av_sync；補種內容：配對 1、斷訊 3（補 2）、摩擦 1；av_sync 漂移修正；同步步驟重跑後會換成真實漂移軌數） */
      await waitIdle(200); U.seed = await window.APP.call('test_seed_audio'); showTab('flow'); await buildFlow(); await sleep(300); const d = $('audioSum'); U.api = await window.APP.call('audio_summary'); U.shown = !!d; U.text = d && d.querySelector('summary').textContent;
      if (d) { d.open = true; await sleep(200); U.rows = d.querySelectorAll('.fari').length; U.clickable = d.querySelectorAll('button.fari').length; const b = d.querySelector('button.fari'); U.row1 = b && b.textContent; if (b) { b.click(); await sleep(300); } U.after = !!$('audioSum'); }
      U.ok = U.shown && /^配對 1 人（內錄＋接收器）・補 2 處斷訊・1 處斷訊沒補到・摩擦 1 處・修正漂移 \d 軌(・對時體檢正常)?$/.test(U.text) && U.api.check && U.api.check.steps.length === 0 && U.rows >= 7 && U.clickable === 4 && U.api && U.api.pairs.length === 1; }
    showTab('flow'); await buildFlow(); await sleep(800);              // 截圖 preview_flowtest.png＝流程分頁（群組列＋刪 N 處）
  } catch (e) { R.error = String(e.stack || e); }
  return R;
})()
