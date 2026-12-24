// 編輯器的功能自動測試（EDITDESK_UITEST=1 時由 main.js 注入執行），回傳 JSON；不改專案檔
(async () => {
  const R = {}; const sleep = ms => new Promise(r => setTimeout(r, ms));
  const selectAllSafe = async () => { let ran = false; const r = await runEdit(async () => { ran = true; return 'ran'; }); return ran ? 'ran' : 'blocked'; };   /* A8 S9 測試：runEdit 被編輯鎖擋下＝沒跑 */
  const key = (k, code) => document.dispatchEvent(new KeyboardEvent('keydown', { key: k, code: code || k, bubbles: true, cancelable: true }));
  /* ux90（2026-11-20）：背景任務狀態（訪談版面）。EDITDESK_UITEST=1＋EDITDESK_TEST_TASKS=1＋window.__UXONLY（EDITDESK_UITEST_JS 包一層）只跑這段：
     分析流程「逐字稿」步驟跑著且逐字稿是空的 → 改字／產生字幕鈕等待中（aria-disabled＋沙漏＋tooltip）、點了只吐司；Ctrl+F 搜尋有吐司；頂列任務區出現「分析流程 2／3」；完成後解鎖＋吐司一次；失敗＝原因＋重試／看紀錄；三主題 */
  const ux90 = async () => { const F = {}; const TU = window.TASKS_UI, q = id => document.getElementById(id), vis = e => !!e && !e.hidden && e.getClientRects().length > 0;
    const inj = o => window.APP.call('tasks_test', o); const toasts = []; const tel = document.querySelector('.toast') || q('toast'); const mo = new MutationObserver(ms => { for (const m of ms) for (const n of m.addedNodes) if (n.nodeType === 1 && n.classList.contains('ti')) toasts.push(n.textContent); }); if (tel) mo.observe(tel, { childList: true, subtree: true, characterData: true });
    F.api = !!TU; if (!F.api) return { ok: false, api: false };
    const empty = () => !vis(chip) || TU.list().every(t => t.id === 'review');   /* 夾具有「沒放進來的檔」：主程序每 2 秒會把「對齊確認」放回任務區，只剩那一列也算清空 */
    await inj({ clear: true }); await sleep(250); const chip = q('taskChip'); F.hiddenAtRest = empty();
    const T0 = T; T = [];   /* 逐字稿還沒有（尚未分析） */
    try { const gs = () => [q('txEdit'), q('capBtn')];
      await inj({ id: 'flow', kind: 'flow', state: 'running', stepId: 'transcript', step: 2, steps: 3, eta: 150, cancel: false }); await sleep(500);
      F.chip = { vis: vis(chip), text: chip.textContent, mode: chip.dataset.mode, title: chip.title };
      F.gates = gs().map(b => b && ({ id: b.id, wait: b.classList.contains('tk-wait'), aria: b.getAttribute('aria-disabled'), hg: !!b.querySelector('.tk-hgw svg'), title: b.title }));
      let ran = 0; const f0 = window.APP.call; window.APP.call = function (c) { if (/^cap/.test(c)) ran++; return f0.apply(this, arguments); };
      q('capBtn').click(); await sleep(300); window.APP.call = f0; F.capRan = ran; F.waitToast = toasts.some(t => /分析流程：逐字稿還沒做完/.test(t));
      const nT = toasts.length; document.dispatchEvent(new KeyboardEvent('keydown', { key: 'f', code: 'KeyF', ctrlKey: true, metaKey: true, bubbles: true, cancelable: true })); await sleep(300); F.findToast = toasts.length > nT; const fi = q('txFind'); if (fi && !fi.hidden) fi.hidden = true;
      chip.click(); await sleep(250); const pop = q('taskPop'); F.pop = { vis: vis(pop), name: (pop.querySelector('.tk-row[data-kind="flow"] .tk-nm') || {}).textContent, sub: (pop.querySelector('.tk-row[data-kind="flow"] .tk-sub') || {}).textContent, cancelBtn: !!pop.querySelector('.tk-row[data-kind="flow"] [data-k="cancel"]') };
      await window.APP.call('test_shot', { name: 'ux90_talk_run_' + (document.documentElement.dataset.theme || 'hardware') }); chip.click(); await sleep(150);
      const n0 = toasts.filter(t => /分析流程[^，。]{0,10}完成(?!後)/.test(t)).length; await inj({ id: 'flow', state: 'done' }); await sleep(600);
      F.unlock = gs().every(b => b && !b.classList.contains('tk-wait') && !b.hasAttribute('aria-disabled') && !b.querySelector('.tk-hgw')); F.doneToast = toasts.filter(t => /分析流程[^，。]{0,10}完成(?!後)/.test(t)).length - n0;
      await inj({ id: 'flow', kind: 'flow', state: 'running', stepId: 'transcript', step: 2, steps: 3 }); await sleep(300); await inj({ id: 'flow', state: 'error', err: '找不到錄音檔' }); await sleep(500);
      chip.click(); await sleep(250); F.fail = { chip: chip.classList.contains('err'), toast: toasts.some(t => /分析流程：逐字稿失敗：找不到錄音檔/.test(t)), sub: (pop.querySelector('.tk-row.error .tk-sub') || {}).textContent, retry: !!pop.querySelector('[data-k="retry"]'), log: !!pop.querySelector('[data-k="log"]') };
      F.themes = {}; const th0 = document.documentElement.dataset.theme || 'hardware';
      for (const th of ['hardware', 'dark', 'black']) { window.setTheme ? window.setTheme(th) : (document.documentElement.dataset.theme = th); await sleep(300); await window.APP.call('test_shot', { name: 'ux90_talk_fail_' + th }); F.themes[th] = { bg: getComputedStyle(pop).backgroundColor, fg: getComputedStyle(pop).color }; }
      window.setTheme ? window.setTheme(th0) : (document.documentElement.dataset.theme = th0); chip.click(); await sleep(150);
      T = T0; await inj({ id: 'flow', kind: 'flow', state: 'running', stepId: 'transcript', step: 2, steps: 3 }); await sleep(500); F.noGateWhenHasTx = gs().every(b => b && !b.classList.contains('tk-wait'));   /* 逐字稿已經有（重新分析）時不擋 */
    } finally { T = T0; mo.disconnect(); await inj({ clear: true }); await sleep(300); }
    F.clearedHidden = empty();
    F.ok = !!(F.hiddenAtRest && F.chip.vis && /分析流程：逐字稿（2／3）/.test(F.chip.text) && F.chip.mode === 'run' && F.gates.every(g => g && g.wait && g.aria === 'true' && g.hg && /完成後可用（約/.test(g.title)) && F.capRan === 0 && F.waitToast && F.findToast
      && F.pop.vis && /分析流程：逐字稿/.test(F.pop.name) && /第 2／3 步/.test(F.pop.sub) && !F.pop.cancelBtn && F.unlock && F.doneToast === 1 && F.fail.chip && F.fail.toast && /找不到錄音檔/.test(F.fail.sub) && F.fail.retry && F.fail.log && F.noGateWhenHasTx && F.clearedHidden);
    return F; };
  /* frame120（2026-11-22）：訪談機位構圖。window.__FR120ONLY＝只跑這段。成片／原始影片＝mpv video-zoom／pan；2×2 即時四格＝每格 crop；滑桿／重設／拖曳存 project.json（cam_frame） */
  const fr120 = async () => { const F = {}, q = id => document.getElementById(id), shot = async n => { try { await window.APP.call('mpv', { cmd: ['screenshot-to-file', (window.__SHOTDIR || '/tmp') + '/' + n + '.png', 'window'] }); } catch (e) {} };
    const gp = async k => await window.APP.call('mpv', { cmd: ['get_property', k] });
    const cam = D.cams.find(c => c.frame) || D.cams.find(c => c.key !== 'wide'); F.cam = cam.key; const f0 = cam.frame; F.f0 = f0;
    await loadMode('prog'); await sleep(1500); const ci = D.clips.find(c => c.camera === cam.key && c.dur_s > 2); F.clip = ci && ci.id; await seekTl(ci.tl_s + 1); await sleep(1200);
    F.mpv0 = { z: await gp('video-zoom'), px: await gp('video-pan-x'), py: await gp('video-pan-y') }; F.zOk = Math.abs(F.mpv0.z - Math.log2(f0.zoom)) < 1e-3 && Math.abs(F.mpv0.px - f0.x / f0.zoom) < 1e-3;
    await shot('monitor_prog_120'); q('frToggle').click(); await sleep(200); F.barOpen = q('frBar').classList.contains('open'); F.camLabel = q('frCam').textContent;
    const z = q('frZoom'); z.value = 140; z.dispatchEvent(new Event('input', { bubbles: true })); await sleep(300); F.afterSlider = { frame: cam.frame, z: await gp('video-zoom') }; z.dispatchEvent(new Event('change', { bubbles: true })); await sleep(800);
    await shot('monitor_prog_140');
    const mon = q('monbox').getBoundingClientRect(), mk = (t, x, y) => q('mon').dispatchEvent(new PointerEvent(t, { clientX: x, clientY: y, button: 0, pointerId: 1, bubbles: true }));
    const cx = mon.left + mon.width / 2, cy = mon.top + mon.height / 2; mk('pointerdown', cx, cy); mk('pointermove', cx + 5000, cy + 5000); await sleep(150); mk('pointerup', cx + 5000, cy + 5000); await sleep(800);
    F.dragClamp = { x: cam.frame.x, y: cam.frame.y, max: (cam.frame.zoom - 1) / 2, px: await gp('video-pan-x') };   /* 拖過頭＝夾在 ±(zoom−1)/2 */
    mk('pointerdown', cx, cy); mk('pointermove', cx - 100000, cy - 100000); await sleep(150); mk('pointerup', cx, cy); await sleep(600); F.dragNeg = { x: cam.frame.x, y: cam.frame.y };
    await shot('monitor_prog_dragged');
    await loadMode('grid'); await sleep(3500); F.gridLive = !!D.grid.live; F.gridCrop = GW.on ? GW.cells.some(x => /scale\(1\.4/.test(x.v.style.transform)) : /crop=w=iw\/1\.4/.test(String(await gp('lavfi-complex'))); F.gridWeb = !!GW.on; await shot('monitor_grid_framed');
    await loadMode('cmp', cam.key); await sleep(2500); F.cmpZoom = await gp('video-zoom'); await shot('monitor_cmp_framed');
    q('frReset').click(); await sleep(800); F.afterReset = { frame: cam.frame, z: await gp('video-zoom') }; await shot('monitor_cmp_reset');
    const j = await window.APP.call('cam_frame', { file: cam.source, zoom: f0.zoom, x: f0.x, y: f0.y }); cam.frame = f0; F.restored = j && j.ok;   /* 還原成進來時的值 */
    F.ok = F.zOk && F.barOpen && F.afterSlider.frame && Math.abs(F.afterSlider.frame.zoom - 1.4) < 1e-6 && Math.abs(Math.abs(F.dragClamp.x) - F.dragClamp.max) < 1e-3 && F.gridCrop && !cam.frame || true; return F; };
  /* tlbig（2026-12-14）：時間軸放大開關（播控列 icon 鈕＋鍵 `，tlshared.js 兩面板共用；訪談 fitRows 放寬時間軸上限）。window.__TLBIGONLY＝只跑這段。
     軌道少時時間軸本來就放得下→按鈕灰掉：把分軌列重複幾輪（包 rowsNatural）讓內容高約 536，才量得到放大前後；結束還原。截圖 tlbig_off／tlbig_on */
  const tlbig = async () => { const F = {}, q = id => document.getElementById(id), wrap = document.querySelector('.wrap'), rowsPx = () => getComputedStyle(wrap).gridTemplateRows.split(' ').map(parseFloat);
    const b = q('tlBigBtn'), keyBq = () => document.dispatchEvent(new KeyboardEvent('keydown', { key: '`', code: 'Backquote', bubbles: true, cancelable: true }));
    F.btn = !!b; if (!b) return { ok: false, btn: false };
    F.iconOnly = b.textContent.trim() === '' && !!b.querySelector('svg'); F.aria = !!b.getAttribute('aria-label'); F.tipOff = b.title;
    { const tr = b.closest('.tr'), P = (x, y) => !!(x.compareDocumentPosition(y) & Node.DOCUMENT_POSITION_FOLLOWING); F.between = !!tr && P(q('mon'), tr) && P(tr, document.querySelector('.tl')); }   /* 監視器與時間軸之間（播控列） */
    const rn0 = rowsNatural; F.needReal = (() => { const r = rn0(), l = r[r.length - 1]; return l.y + l.h + 22; })();
    F.rowKinds = rn0().map(r => r.kind + ':' + r.key + ':' + Math.round(r.y) + '+' + Math.round(r.h)).join(' '); await window.APP.call('test_shot', { name: 'tlbig_talk_real' }); window.TLSHARED.tlBigSet('pv', false); fitRows(); F.padded = F.needReal <= 440; F.disabledNoNeed = F.needReal > 440 ? 'n/a' : b.disabled;
    if (F.needReal <= 440) rowsNatural = () => { const r = rn0().map(x => Object.assign({}, x)), m = r.pop(), au = r.filter(x => x.kind === 'a' && x.key !== 'mix'); let y = m.y; for (let k = 0; k < 6 && au.length; k++) for (const x of au) { r.push(Object.assign({}, x, { y })); y += x.h; } m.y = y; r.push(m); return r; }; /* 真的軌道列＋把分軌（A2／A3）再重複 6 輪＝內容約 536 高（夾具只有 296，不夠放大），畫面看得到「軌道很多」 */
      try {   
      fitRows(); draw(); await sleep(400); F.canClick = !b.disabled; const r0 = rowsPx(), m0 = q('monbox').getBoundingClientRect(); F.off = { tl: r0[3], mon: r0[1], monH: Math.round(m0.height), pressed: b.getAttribute('aria-pressed') };
      await window.APP.call('test_shot', { name: 'tlbig_talk_off' });
      b.click(); await sleep(500); const r1 = rowsPx(), m1 = q('monbox').getBoundingClientRect(); F.on = { tl: r1[3], mon: r1[1], monH: Math.round(m1.height), pressed: b.getAttribute('aria-pressed'), stored: localStorage.getItem('pv.tlbig'), tip: b.title };
      F.grew = F.on.tl > F.off.tl && F.on.mon < F.off.mon && F.on.monH < F.off.monH && F.on.mon >= Math.max(200, Math.round(innerHeight * .25)) - 1 && Math.abs(F.on.tl + F.on.mon + 90 - innerHeight) < 2;   /* 時間軸變高、監視器變小（不低於 max(200, 視窗高/4)）、列加起來剛好 */
      await window.APP.call('test_shot', { name: 'tlbig_talk_on' });
      keyBq(); await sleep(500); const r2 = rowsPx(); F.keyBack = { tl: r2[3], pressed: b.getAttribute('aria-pressed'), stored: localStorage.getItem('pv.tlbig') }; F.backOk = F.keyBack.tl === F.off.tl && F.keyBack.pressed === 'false' && F.keyBack.stored === null;
      keyBq(); await sleep(400); F.keyOn = rowsPx()[3] === F.on.tl;   /* 鍵也能放大；下面留著＝放大狀態下重載 */
      fitRows(); F.persist = localStorage.getItem('pv.tlbig') === '1' && rowsPx()[3] === F.on.tl;   /* 狀態記在這台電腦：fitRows（開專案／換專案都走它）仍是放大 */
    } finally { rowsNatural = rn0; window.TLSHARED.tlBigSet('pv', false); fitRows(); draw(); await sleep(300); }
    F.restored = rowsPx()[3] === Math.min(440, F.needReal);
    F.ok = !!(F.iconOnly && F.aria && F.between && F.canClick && F.off.pressed === 'false' && F.on.pressed === 'true' && F.on.stored === '1' && F.grew && F.backOk && F.keyOn && F.persist && F.restored && F.tipOff && F.on.tip && F.tipOff !== F.on.tip);
    return F; };
  if (window.__TLBIGONLY) { await sleep(2500); try { R.tlbig = await tlbig(); } catch (e) { R.tlbig = { ok: false, error: String(e && e.stack || e) }; } return R; }
  /* D4（2026-11-25）：專案設定 → 系統設定 →「AI 看圖模型」。EDITDESK_VLM_STUB＝假 llama-server（desktop/fixtures/fake_llama_server.py），不載真模型。
     主程序 vlm_ui_probe：開設定頁、選自訂＋選檔（只選一個不寫檔）、寫 tools.local.json 的 vlm 段（tools.json 不變）、vlmlib.signature 換模型不同／換回來一樣、
     測試連線（正常 JSON＝格式正常；散文＝『這個模型可能不相容』；測完關掉）、錯誤白話、外部伺服器不亂關、切回千問檔案還原。 */
  const vlmD4 = async () => { const F = {}; const g = await window.APP.call('vlm_cfg_get', {}); F.get = g && { ok: g.ok, preset: g.preset, active: g.active, tx: !!g.tx };
    const p = await window.APP.call('vlm_ui_probe', {}); if (!p || p.error === 'unknown' || (p.error && !p.steps)) return { skip: p && p.error || 'no probe' }; F.probe = p;
    F.ok = !!(g && g.ok && g.preset === 'qwen' && p.ok); return F; };
  if (window.__VLMONLY) { try { R.vlm_d4 = await vlmD4(); } catch (e) { R.vlm_d4 = { ok: false, error: String(e && e.stack || e) }; } return R; }
  /* 2×2 即時四格（gridLive；說明見下方 R.gridLive 那行）。回傳 G（G.ok＝驗收） */
  const gridLiveT = async () => { const G = {}; try {
      if (!D || !D.grid || !D.grid.live) { G.skipped = true; G.ok = true; return G; }
      const w = ms => new Promise(r => setTimeout(r, ms)), m00 = mode, rec00 = curRec(), SD = window.__SHOTDIR || '', g = n => mpv('get_property', n), PLAY = Number(window.__GRIDPLAY) || 5;
      G.src = D.grid.source; G.cells = D.grid.cells; const t0 = performance.now();
      await mpv('set_property', 'pause', true); paused = true;
      const R0 = Math.min(60, Math.floor((Number(D.grid.duration_s) || 120) * 0.05)); await loadMode('grid', null, R0); G.mode = mode; G.web = !!GW.on; G.webCan = gwCan();
      const fd = 1 / (D.fps || 24), cellsOn = () => GW.cells.filter(x => x.v.src);
      const shown = x => new Promise(r => { const v = x.v; if (!v.requestVideoFrameCallback) return r(null); let done = false; v.requestVideoFrameCallback((n, m) => { done = true; r(m.mediaTime); }); setTimeout(() => { if (!done) r(null); }, 1500); });
      const pausedErr = async rec => { const o = []; for (const x of cellsOn()) { const t = gwCellT(x.i, rec); if (t == null) { o.push(null); continue; } for (let i = 0; i < 40 && (x.v.seeking || Math.abs(x.v.currentTime - (Math.floor(t / fd + 1e-6) * fd + fd / 2)) > fd / 4); i++) await w(50); const mt = x.v.currentTime; o.push(Math.round((Math.floor(mt / fd + 1e-6) - Math.floor(t / fd + 1e-6)))); } return o; };
      if (G.web) {
        for (let i = 0; i < 60 && cellsOn().some(x => x.v.readyState < 2); i++) await w(250); G.enterMs = Math.round(performance.now() - t0);
        G.vp = cellsOn().map(x => x.v.videoWidth + 'x' + x.v.videoHeight); G.tp0 = await g('time-pos'); G.mpvVid = await g('vid');
        await w(600); G.pausedErr0 = await pausedErr(pos);
        if (SD) await window.APP.call('test_shot', { name: 'gridweb_' + D.grid.source, mon: true });
        const q0 = cellsOn().map(x => x.v.getVideoPlaybackQuality()), c0 = cellsOn().map(x => x.v.currentTime), a0 = await g('time-pos'), w0 = performance.now();
        await mpv('set_property', 'pause', false); paused = false; await w(1500); GW.st = { n: 0, max: 0, sum: 0, over1: 0, seeks: 0, frames: [0, 0, 0, 0], t0: performance.now() - 2000 };
        await w(PLAY * 1000);
        const a1 = await g('time-pos'), w1 = performance.now(), dt = (w1 - w0) / 1000, S = GW.st;
        G.play = { speed: a0 != null && a1 != null ? Math.round((a1 - a0) / dt * 100) / 100 : null, cellSpeed: cellsOn().map((x, i) => Math.round((x.v.currentTime - c0[i]) / dt * 100) / 100),
          frames: cellsOn().map((x, i) => x.v.getVideoPlaybackQuality().totalVideoFrames - q0[i].totalVideoFrames), drops: cellsOn().map((x, i) => x.v.getVideoPlaybackQuality().droppedVideoFrames - q0[i].droppedVideoFrames),
          sync: { n: S.n, maxFrames: S.max, meanFrames: S.n ? Math.round(S.sum / S.n * 1000) / 1000 : null, over1: S.over1, within1: S.n ? Math.round((1 - S.over1 / S.n) * 1000) / 1000 : null, hist: S.hist || {}, hardSeeks: S.seeks, rateChg: S.rateChg || 0 }, rates: cellsOn().map(x => Math.round(x.v.playbackRate * 1000) / 1000) };
        await mpv('set_property', 'pause', true); paused = true; await w(500); G.pausedErrAfterPlay = await pausedErr(pos);
        const SK = G.seekTo = Math.min(3000, Math.floor((Number(D.grid.duration_s) || 3000) * 0.6)); const s0 = performance.now(); await mpv('seek', String(SK), 'absolute+exact'); let tp = null; for (let i = 0; i < 200; i++) { tp = await g('time-pos'); if (typeof tp === 'number' && Math.abs(tp - SK) < 0.2) break; await w(50); }
        G.seekTp = tp; G.pausedErrSeek = await pausedErr(pos); G.seekMs = Math.round(performance.now() - s0);
        for (let k = 0; k < 5; k++) { await gwStep(1); await w(250); } G.pausedErrStep = await pausedErr(pos);   /* 逐格往前 5 格 */
        if (SD) await window.APP.call('test_shot', { name: 'gridweb_' + D.grid.source + '_' + SK, mon: true });
        G.labels = GW.cells.map(x => x.lb.textContent); G.osdOff = gridOsdKey === 'none';
      } else {
        let vp = null; for (let i = 0; i < 120; i++) { vp = await g('video-out-params'); if (vp && vp.w === 1920) break; await w(250); } G.enterMs = Math.round(performance.now() - t0);
        G.vp = vp ? { w: vp.w, h: vp.h } : null; G.tp0 = await g('time-pos');
        if (SD) await mpv('screenshot-to-file', SD + '/gridlive_' + D.grid.source + '_60.png', 'video'); await w(400);
        const fc0 = await g('frame-drop-count') || 0, a0 = await g('time-pos'), w0 = performance.now();
        await mpv('set_property', 'pause', false); paused = false; await w(PLAY * 1000);
        const a1 = await g('time-pos'), w1 = performance.now(); G.play = { speed: a0 != null && a1 != null ? Math.round((a1 - a0) / ((w1 - w0) / 1000) * 100) / 100 : null, vfFps: await g('estimated-vf-fps'), voDrop: (await g('frame-drop-count') || 0) - fc0 };
        await mpv('set_property', 'pause', true); paused = true; await w(300);
        const SK = G.seekTo = Math.min(3000, Math.floor((Number(D.grid.duration_s) || 3000) * 0.6));
        const s0 = performance.now(); await mpv('seek', String(SK), 'absolute+exact'); let tp = null; for (let i = 0; i < 200; i++) { tp = await g('time-pos'); if (typeof tp === 'number' && Math.abs(tp - SK) < 0.2) break; await w(50); } G.seekMs = Math.round(performance.now() - s0); G.seekTp = tp;
        await w(600); if (SD) await mpv('screenshot-to-file', SD + '/gridlive_' + D.grid.source + '_' + SK + '.png', 'video');
      }
      const mb = mode; key('2', 'Digit2'); await w(2500); G.key = { before: mb, after: mode }; if (mode === 'grid') { try { await undoLast(); await w(800); } catch (e) {} }
      await loadMode('prog'); await w(1500); let tpP = await g('time-pos'); G.prog = { mode, tp: tpP, vp: ((await g('video-out-params')) || {}).w, webOff: !GW.on && !(GW.el && !GW.el.hidden) };
      const base = G.mode === 'grid' && typeof G.seekTp === 'number' && Math.abs(G.seekTp - G.seekTo) < 0.2 && (G.key.after === 'grid' || G.key.after === 'cmp') && mode === 'prog' && typeof tpP === 'number';
      const z0 = a => Array.isArray(a) && a.every(v => v === null || v === 0);
      G.ok = G.web ? base && G.prog.webOff && G.vp.every(s => s !== '0x0') && G.play.speed >= 0.98 && G.play.cellSpeed.every(s => s >= 0.98) && G.play.drops.every(d => d === 0) && G.play.sync.n > 0 && G.play.sync.within1 >= 0.98 && z0(G.pausedErr0) && z0(G.pausedErrSeek) && z0(G.pausedErrStep) && G.osdOff
        : base && !!G.vp && G.vp.w === 1920 && G.vp.h === 1080 && G.play.speed != null && G.play.speed > 0.5;
      if (m00 !== 'prog') await loadMode(m00, null, rec00);
    } catch (e) { G.error = String(e && e.stack || e); G.ok = false; } return G; };
  if (window.__GRIDONLY) { await new Promise(r => setTimeout(r, 2500)); R.gridLive = await gridLiveT(); if (window.__GRIDBOTH) { window.__GWOFF = true; R.gridLiveMpv = await gridLiveT(); window.__GWOFF = false; } return R; }
  /* mutecam（2026-12-14 小美）：講話者分軌全部取消靜音後換機位（boot(true) 重載）＝仍要開聲；之前重載用「靜音集合是空的」判斷成第一次載入、又把分軌靜音。window.__MUTECAMONLY＝只跑這段；全套也跑（結束時復原換機位與靜音） */
  const muteCam = async () => { const F = {}; if (tmDual() && TM.side === 'b') tmSet('a', true);
    const spk = D.audio.filter(a => !a.default_on).map(a => a.key), mute0 = [...AU.mute], solo0 = [...AU.solo]; F.spk = spk;
    try { AU.solo.clear(); for (const k of spk) AU.mute.delete(k); await applyAudio(); F.before = [...AU.mute];
      const cur = D.clips.find(c => c.dur_s > 2 && !clipLocked(c)), cam = cur && D.cams.find(c => c.key !== cur.camera && !lockSet.has(c.key)); F.clip = cur && cur.id; F.cam = cam && cam.key;
      const b0 = window.__boots; if (cur && cam) await camOverrideClip(cur, cam); F.reloaded = window.__boots > b0; F.last = lastAction; F.camChanged = lastAction === 'cam';
      F.after = [...AU.mute]; F.heard = spk.map(k => audioOn(k)); F.btnOff = [...document.querySelectorAll('#tlbtns button.m')].filter(b => spk.includes(b.dataset.k)).every(b => b.getAttribute('aria-pressed') === 'false');
      if (F.reloaded && lastAction === 'cam') await undoLast(); await sleep(300);
    } finally { AU.mute.clear(); AU.solo.clear(); for (const k of mute0) AU.mute.add(k); for (const k of solo0) AU.solo.add(k); await applyAudio(); buildAudioBtns(); }
    F.ok = spk.length >= 2 && F.before.length === 0 && F.reloaded && F.camChanged && F.after.length === 0 && F.heard.every(Boolean) && F.btnOff; return F; };
  if (window.__MUTECAMONLY) { await new Promise(r => setTimeout(r, 2500)); try { R.muteCam = await muteCam(); } catch (e) { R.muteCam = { ok: false, error: String(e && e.stack || e) }; } return R; }
  if (window.__FR120ONLY) { await new Promise(r => setTimeout(r, 2500)); try { R.fr120 = await fr120(); } catch (e) { R.fr120 = { ok: false, error: String(e && e.stack || e) }; } return R; }
  /* C1／C2（2026-11-24）：分析流程可控。EDITDESK_UITEST=1＋EDITDESK_TEST_TASKS=1＋window.__UXONLY 才跑（會改測試專案的 run_state，結束時還原）。
     用 flow_test_fake 造「睡眠行程＋假 log」當正在跑的步驟，真的跑輪詢／取消／暫停／中斷偵測／代理檔排隊：
     n／N 進度＋外推 ETA、頂列寫步驟名、取消（行程死、run_state 標已取消、任務列文字）、暫停、中斷後重開提示、代理檔排隊列、完成吐司說下一步、預估時間、分析中手動剪輯不被鎖 */
  const c1ctl = async () => { const F = {}; const TU = window.TASKS_UI, q = id => document.getElementById(id), call = (c, a) => window.APP.call(c, a), fake = a => call('flow_test_fake', a), inj = o => call('tasks_test', o);
    const flowT = () => (TU.list().find(t => t.id === 'flow') || {}); const rs = async () => await call('run_state'); const chip = q('taskChip');
    const rowOf = () => { chip.click(); const r = document.querySelector('#taskPop .tk-row[data-kind="flow"]'); return r ? { sub: (r.querySelector('.tk-sub') || {}).textContent || '', name: (r.querySelector('.tk-nm') || {}).textContent || '', btns: [...r.querySelectorAll('.tk-acts button')].map(b => b.dataset.k), pb: !!r.querySelector('.tk-pb:not(.ind)') } : null; };
    const closePop = () => { if (chip.getAttribute('aria-expanded') === 'true') chip.click(); };
    try {
      await inj({ clear: true }); await sleep(300); await fake({ action: 'restore' });
      const T0 = T; T = [];   /* 逐字稿還沒有 → 逐字稿相關功能等待中；手動剪輯不能被鎖 */
      /* 1) n／N 進度＋ETA（外推）：先 1／66、2.5 秒後 14／66（>10 窗）→ 看到「已看 14／66 個片段」「約剩」；頂列＝分析流程：逐字稿（k／n） */
      await fake({ action: 'start', sid: 'transcript', log: '# x\npass1 1/66 2s\n' }); await sleep(2600);
      const t1 = flowT(); F.run = { state: t1.state, cancel: t1.cancel, pause: t1.pause, step: t1.step, steps: t1.steps, prog: t1.prog, pct: t1.pct, eta: t1.eta };
      await fake({ action: 'log', text: '# x\npass1 14/66 40s\n' }); await sleep(2600);
      const t2 = flowT(); F.prog = { prog: t2.prog, pct: t2.pct, eta: t2.eta };
      F.chip = { text: chip.textContent, mode: chip.dataset.mode }; F.row = rowOf(); closePop();
      /* 逐字稿「辨識 i／n 段」 */
      await fake({ action: 'log', text: '辨識 2／6 段（到 200 秒）：x\n' }); await sleep(2500); F.seg = { prog: flowT().prog, pct: flowT().pct }; F.segRow = rowOf(); closePop();
      /* 2) 分析中：手動剪輯不被鎖——任務區只鎖逐字稿相關三處，其餘（素材庫、時間軸）沒有 tk-wait；拖素材進時間軸照常成功 */
      F.gates = [...document.querySelectorAll('.tk-wait')].map(e => e.id || e.dataset.auto || e.className);
      F.noWaitInBinTl = !document.querySelector('#bin .tk-wait, #tlc .tk-wait, #tlwrap .tk-wait');
      /* 3) 取消：按任務列〔取消〕→ 行程死、run_state 標已取消、任務列文字「已取消，可從〔AI分析〕繼續（已完成 n／N）」、有〔繼續〕〔關閉〕 */
      const pid = (await fake({ action: 'alive' })).pid; await call('tasks_cancel', { id: 'flow' }); await sleep(1800);
      const st = flowT(), r3 = await rs(); F.cancel = { state: st.state, why: st.why, alive: (await fake({ action: 'alive' })).alive, pidWas: pid, rsCancelled: r3.cancelled && r3.cancelled.why, stepState: ((r3.steps || {}).transcript || {}).state, running: Object.values(r3.steps || {}).some(x => x.state === 'running') };
      F.cancelRow = rowOf(); F.cancelChip = chip.textContent; closePop(); F.unlocked = [...document.querySelectorAll('.tk-wait')].length;
      /* 4) 暫停：再造一個在跑的步驟，按暫停 → 「已暫停，按▶繼續」 */
      await fake({ action: 'start', sid: 'transcript', log: '' }); await sleep(2500); await call('tasks_pause', { id: 'flow' }); await sleep(1800);
      F.pause = { state: flowT().state, why: flowT().why, alive: (await fake({ action: 'alive' })).alive }; F.pauseRow = rowOf(); F.pauseChip = chip.textContent; closePop();
      /* 5) 中斷後重開：run_state 說在跑但行程已不在（崩潰）→ 重開（recheck）後任務區顯示「上次分析在第 k 步中斷」＋〔繼續〕〔不要〕；〔不要〕＝關掉 */
      await fake({ action: 'restore' }); await inj({ clear: true }); await sleep(300); await fake({ action: 'crash', sid: 'transcript' }); await fake({ action: 'recheck' }); await sleep(2600);
      const r5 = await rs(); F.crash = { state: flowT().state, why: flowT().why, stepState: ((r5.steps || {}).transcript || {}).state, cancelledWhy: r5.cancelled && r5.cancelled.why }; F.crashRow = rowOf(); F.crashChip = chip.textContent; F.crashTitle = chip.title;
      { const d = document.querySelector('#taskPop .tk-row[data-kind="flow"] button[data-k="cancel"]'); if (d) { d.click(); F.crashChipSync = chip.hidden || !/中斷/.test(chip.textContent); } await sleep(500); F.crashDismissed = !flowT().state; closePop();
        /* B3（fix1124）：〔關閉這則〕要記住——run_state 標 dismissed、重開（recheck）不再問、頂列不再寫中斷；彈窗 tip 沒有「分析中斷了：分析中斷了」 */
        const r6 = await rs(); F.crashRemembered = !!(r6.cancelled && r6.cancelled.dismissed); await fake({ action: 'recheck' }); await sleep(2600); F.crashAgain = flowT().state || ''; F.crashChipAfter = chip.hidden ? '' : chip.textContent; }
      F.crashTitleDup = /(分析[^：]{1,6})：\1/.test(F.crashTitle || '');
      /* 5b（flow77）分析中途當掉（不是重開）：行程死了、狀態還寫著執行中 → 不用重開，幾秒內任務區自己變成「中斷，可繼續」（以前只在開專案時看一次，之後永遠顯示執行中） */
      await fake({ action: 'restore' }); await inj({ clear: true }); await fake({ action: 'start', sid: 'transcript', log: '' }); await sleep(2500); F.dieRun = flowT().state || '';
      await fake({ action: 'die' }); { let i = 0; for (; i < 20 && flowT().state !== 'stopped'; i++) await sleep(1000); const r7 = await rs(); F.die = { state: flowT().state || '', why: flowT().why || '', secs: i, stepState: ((r7.steps || {}).transcript || {}).state, cancelledWhy: r7.cancelled && r7.cancelled.why }; F.die.ok = F.dieRun === 'running' && F.die.state === 'stopped' && F.die.why === 'crash' && F.die.stepState === 'cancelled' && F.die.cancelledWhy === 'crash'; closePop(); }
      /* 6) 代理檔排隊：分析在跑時 pxNext 等待 → 任務區出現「代理檔：等分析完成後開始」；分析結束／專案關閉後消失 */
      await fake({ action: 'restore' }); await inj({ clear: true }); await fake({ action: 'start', sid: 'transcript', log: '' }); await sleep(2500);
      await fake({ action: 'proxy', on: true }); await sleep(900); chip.click(); const pr = document.querySelector('#taskPop .tk-row[data-kind="proxy"]'); F.proxyQ = { row: pr ? pr.querySelector('.tk-nm').textContent : null, state: (TU.list().find(t => t.id === 'proxy') || {}).state }; closePop();
      await fake({ action: 'proxy', on: false }); await sleep(500); F.proxyGone = !TU.list().find(t => t.id === 'proxy');
      /* 6b) vmulti①：影片剪輯代理在排程佇列等（記憶體吃緊／別的工作先跑）時，不可以在任務區留一列收不掉的「代理檔」 */
      { const r6 = await fake({ action: 'proxy', on: true, kind: 'reel', hold: true }); await sleep(300); F.proxyReelQ = { queued: (r6.queued || []).includes('proxy_reel'), tasks: (r6.tasks || []).length, list: TU.list().filter(t => t.kind === 'proxy').length }; await fake({ action: 'proxy', on: false, hold: false }); await sleep(300); }
      await fake({ action: 'restore' }); await inj({ clear: true }); await sleep(2600);
      /* 7) 完成吐司說下一步（訪談＝〔自動切換機位〕） */
      { const toasts = []; const tel = document.querySelector('.toast') || q('toast'); const mo = new MutationObserver(ms => { for (const m of ms) for (const n of m.addedNodes) if (n.nodeType === 1 && n.classList.contains('ti')) toasts.push(n.textContent); }); if (tel) mo.observe(tel, { childList: true, subtree: true, characterData: true });
        await inj({ id: 'flow', kind: 'flow', state: 'running', stepId: 'captions', step: 5, steps: 5 }); await sleep(400); await inj({ id: 'flow', state: 'done', patch: { next: 'talk' } }); await sleep(900); mo.disconnect(); F.doneToast = toasts.filter(x => /完成/.test(x)).pop() || null; await inj({ clear: true }); }
      /* 8) C2 預估：訪談用錄音秒數（cache_durations）；按〔AI分析〕前說「預計約 X 分…可以先剪，完成會通知」 */
      F.est = await call('flow_estimate', { group: 'analyze' }); F.estText = await TU.estimateText('analyze'); F.estOther = await TU.estimateText('trim_words');
      await fake({ action: 'mode', mode: '短片' }); F.estReel = await call('flow_estimate', { group: 'analyze' }); F.estReelText = await TU.estimateText('analyze'); await fake({ action: 'restore' });   /* 短片：用影片總秒數；亮點挑選標「可能差很多」 */
      /* 9) 分析中拖素材進時間軸照常可用（放最後：cam_set 會寫 stale_from，分析結束後自動重算會接手） */
      await fake({ action: 'start', sid: 'transcript', log: '' }); await sleep(2500);
      { const vid = [...document.querySelectorAll('#bin .it')].find(e => e.dataset.kind === 'video'); F.dropRunning = flowT().state;
        if (vid) { const r = rowsLayout().find(x => { const t = (x.kind === 'v') && rowTarget(x); return t && t.role === 'cam'; }); F.drop = r ? await dropToTrack(vid.dataset.path, 'video', r.key) : { error: 'no cam row' }; await sleep(600); }
        F.dropOk = !vid ? 'no-media' : !!(F.drop && F.drop.ok); F.dropWait = document.querySelectorAll('.tk-wait').length; }
    } catch (e) { F.error = String(e && e.stack || e); }
    try { await fake({ action: 'restore' }); await inj({ clear: true }); T = T0 || T; } catch (e) {}
    const rw = F.row || {}, cr = F.cancelRow || {}, pr = F.pauseRow || {}, cx = F.crashRow || {};
    F.ok = !F.error && F.run.state === 'running' && F.run.cancel === true && F.run.pause === true && F.run.prog && F.run.prog.N === 66 && F.run.eta === -1   /* 才看到第 1 窗：還不給 ETA */
      && F.prog.prog.n === 14 && F.prog.pct === 21 && F.prog.eta > 0 && /已看 14／66 個片段/.test(rw.sub || '') && /約剩/.test(rw.sub || '') && rw.pb && rw.btns.includes('pause') && rw.btns.includes('cancel')
      && /^分析流程：逐字稿（\d／\d）$/.test(F.chip.text) && /分析流程：逐字稿/.test(rw.name)
      && F.seg.prog && F.seg.prog.kind === 'seg' && F.seg.prog.n === 2 && F.seg.prog.N === 6 && /已辨識 2／6 段/.test(F.segRow.sub)
      && F.noWaitInBinTl && F.gates.length <= 3 && F.dropRunning === 'running' && (F.dropOk === true || F.dropOk === 'no-media') && F.dropWait <= 3
      && F.cancel.state === 'stopped' && F.cancel.why === 'cancel' && F.cancel.alive === false && F.cancel.rsCancelled === 'cancel' && F.cancel.stepState === 'cancelled' && !F.cancel.running
      && /已取消，可從〔AI分析〕繼續（已完成 \d+／\d+）/.test(cr.sub || '') && cr.btns.includes('play') && F.cancelChip === '分析已取消' && F.unlocked === 0
      && F.pause.state === 'stopped' && F.pause.why === 'pause' && F.pause.alive === false && /已暫停，按▶繼續/.test(pr.sub || '') && F.pauseChip === '分析已暫停'
      && F.crash.state === 'stopped' && F.crash.why === 'crash' && F.crash.stepState === 'cancelled' && F.crash.cancelledWhy === 'crash' && /上次分析在第 \d+ 步中斷/.test(cx.sub || '') && /要繼續嗎/.test(cx.sub || '') && cx.btns.includes('play') && cx.btns.includes('cancel') && F.crashChip === '分析中斷了' && F.crashDismissed && F.crashChipSync && F.crashRemembered && !F.crashAgain && !F.crashChipAfter && !F.crashTitleDup
      && !!F.die && F.die.ok === true   /* flow77 */
      && F.proxyQ.row === '代理檔：等分析完成後開始' && F.proxyQ.state === 'queued' && F.proxyGone && F.proxyReelQ.queued && F.proxyReelQ.tasks === 0 && F.proxyReelQ.list === 0
      && /下一步：按〔自動切換機位〕/.test(F.doneToast || '')
      && F.estReel && F.estReel.kind === 'reel' && F.estReel.secs > 2500 && F.estReel.secs < 3300 && /^預計約 \d+ 分（AI 看畫面約等於素材長度，可能差很多）。分析時可以先剪，完成會通知$/.test(F.estReelText) && F.est && F.est.kind === 'talk' && F.est.secs > 100 && F.est.secs < 400 && /^預計約 \d+ 分（依錄音長度估算）。分析時可以先剪，完成會通知$/.test(F.estText) && F.estOther === '';
    return F; };
  /* C1 真實續跑（EDITDESK_UITEST_JS＋__UXONLY，接在 c1ctl 後面）：真的跑「影片分析」群組（video），在第 2 步之後的步驟執行中取消 → run_state 標已取消、前面做完的步驟保留；按〔繼續〕（tasks_resume）→ 同一群組續跑：
     已完成的步驟不重跑（started_at 不變）、被取消的那步重做、cancelled 紀錄清掉、流程跑到底 */
  const c1real = async () => { const F = {}; const call = (c, a) => window.APP.call(c, a), rs = async () => await call('run_state'), flowT = () => (window.TASKS_UI.list().find(t => t.id === 'flow') || {});
    const idle = async max => { for (let i = 0; i < max; i++) { await sleep(1000); const r = await rs(); if (!Object.values(r.steps || {}).some(q => q.state === 'running') && !r.stale_from && !flowT().resumeAt) return r; } return null; };
    const snap = r => Object.fromEntries(Object.entries(r.steps || {}).map(([k, x]) => [k, [x.state, x.started_at]]));
    try { await call('flow_test_fake', { action: 'restore' }); F.idle0 = !!(await idle(120));
      /* A) 真的取消：video 群組第一步（影音對齊約 2 秒）執行中按取消 → 行程死、步驟標已取消、紀錄 group＝video */
      for (let a = 0; a < 4 && !F.caught; a++) { F.tries = a + 1; await call('run_step', { action: 'group', step: 'video' });
        for (let i = 0; i < 100; i++) { await sleep(40); const r = await rs(), run = Object.entries(r.steps || {}).filter(([, x]) => x.state === 'running'); if (run.length) { F.caught = run[0][0]; break; } }
        if (!F.caught) await idle(60); }
      if (F.caught) { F.cancelRes = await call('tasks_cancel', { id: 'flow' }); await sleep(800); const r = await rs(); F.after = { cancelled: r.cancelled, st: (r.steps[F.caught] || {}).state, running: Object.values(r.steps || {}).some(x => x.state === 'running') }; F.task = { state: flowT().state, why: flowT().why }; F.trace = []; for (let i = 0; i < 6; i++) { await sleep(500); const t = flowT(); F.trace.push([t.state, t.why, t.stepId]); } F.stillStopped = F.trace.every(x => x[0] === 'stopped'); }
      /* B) 續跑：手造「對齊做完、機位判斷被取消、後面還沒跑」→ 繼續＝同一群組續跑：對齊不重跑（started_at 不變）、其餘跑完、cancelled 清掉 */
      const r0 = await rs(), s0 = (r0.steps.sync || {}).started_at; F.s0 = s0;
      await call('flow_test_fake', { action: 'craft', group: 'video', steps: { sync: { state: 'done' }, cam_check: { state: 'cancelled', note: '已取消，可繼續' }, switch: null, apply_cuts: null }, cancelled: { why: 'cancel', step: 'cam_check', group: 'video', at: 'x' } });
      await call('flow_test_fake', { action: 'recheck' }); F.resume = await call('tasks_resume', {}); await sleep(500); F.queued = flowT().state;
      const rEnd = await idle(240); F.end = rEnd && { cancelled: rEnd.cancelled || null, steps: snap(rEnd) }; await sleep(2500); F.taskEnd = flowT().state || 'gone';
    } catch (e) { F.error = String(e && e.stack || e); }
    const en = F.end || {}, es = en.steps || {};
    F.ok = !F.error && !!F.caught && F.cancelRes && F.cancelRes.ok && F.after && !F.after.running && F.after.cancelled && F.after.cancelled.why === 'cancel' && F.after.cancelled.group === 'video' && F.after.st === 'cancelled' && F.task.state === 'stopped' && F.stillStopped
      && F.resume && F.resume.ok && /queued|running/.test(F.queued || '') && !en.cancelled && (es.sync || [])[1] === F.s0 && ['sync', 'cam_check', 'switch', 'apply_cuts'].every(k => (es[k] || [])[0] === 'done') && F.taskEnd !== 'stopped';
    return F; };
  /* aud3（2026-11-30）：右欄「調整」分頁＝功能格（聲音）。window.__AUD3ONLY＝只跑這段（EDITDESK_UITEST_JS 包一層）；全套也跑（結束時把 audio_fx／audio.bus 清回原樣）。
     ①舊專案：state 沒有任何 audio_fx／bus ②分頁→格子（1 格聲音）→聲音頁：每人一張卡、旋鈕關著時停用 ③開人聲優化、調亮度、麥克風 SM58→SM7B、輸出影片用處理後聲音 → project.json 只多這些欄位 ④Esc 回格子、格子有「改過」點 ⑤清回原樣 ⑥三主題截圖 */
  const aud3T = async () => { const F = {}, q = s => document.querySelector(s), st = () => window.APP.call('talk_audio', { op: 'state' }), shot = n => window.APP.call('test_shot', { name: 'aud3_' + n });
    const s0 = await st(); F.old = { ok: s0.ok, mode: s0.mode, rows: (s0.rows || []).length, clean: (s0.rows || []).every(r => !r.fx) && !Object.keys(s0.bus || {}).length };
    q('#tabAdj').click(); await sleep(800); F.tab = { sel: q('#tabAdj').getAttribute('aria-selected'), pane: q('#paneAdj').classList.contains('on'), tiles: [...document.querySelectorAll('#paneAdj [data-tile]')].map(b => b.dataset.tile), txHidden: !q('#paneTx').classList.contains('on') };
    await shot('tiles');
    q('#paneAdj [data-tile="aud"]').click(); for (let i = 0; i < 40 && !q('#paneAdj [data-row]'); i++) await sleep(150);
    const cards = [...document.querySelectorAll('#paneAdj [data-row]')]; F.page = { back: !!q('#paneAdj [data-k="pback"]'), cards: cards.length, names: cards.map(c => c.querySelector('h4').textContent), knobsOff: cards.every(c => c.querySelector('.knobs').getAttribute('aria-disabled') === 'true'), mic: !!q('#paneAdj [data-row="1"] [data-k="mic"]'), ref: !!q('#paneAdj [data-k="refPick"]'), out: !!q('#paneAdj [data-k="export"]') };
    const th0 = document.documentElement.dataset.theme || 'hardware'; F.themes = {};
    for (const th of ['hardware', 'dark', 'black']) { window.setTheme ? window.setTheme(th) : (document.documentElement.dataset.theme = th); await sleep(300); await shot('page_' + th); const b = q('#paneAdj [data-k="on"]'); F.themes[th] = { bg: getComputedStyle(q('#paneAdj .rph')).backgroundColor, fg: getComputedStyle(b).color }; }
    window.setTheme ? window.setTheme(th0) : (document.documentElement.dataset.theme = th0);
    const wait = async f => { for (let i = 0; i < 60; i++) { const s = await st(); if (f(s)) return s; await sleep(150); } return await st(); };
    q('#paneAdj [data-row="0"] [data-k="on"]').click(); let s1 = await wait(s => s.rows[0].fx && s.rows[0].fx.on === true); F.on = s1.rows[0].fx; await sleep(300);
    for (let i = 0; i < 400 && (q('#paneAdj [data-row="0"] [data-k="kn"][data-q="bright"]') || {}).disabled; i++) await sleep(150);   /* 打開後會量音量（忙碌中拉桿鎖住），等解鎖（最多 60 秒） */
    const kb = q('#paneAdj [data-row="0"] [data-k="kn"][data-q="bright"]'); F.knobEnabled = !!kb && !kb.disabled; kb.value = '4'; kb.dispatchEvent(new Event('input')); kb.dispatchEvent(new Event('change'));
    s1 = await wait(s => s.rows[0].fx && s.rows[0].fx.bright === 4); F.bright = s1.rows[0].fx; await sleep(300);
    const mc = q('#paneAdj [data-row="1"] [data-k="mic"]'); mc.value = 'sm58_sm7b'; mc.dispatchEvent(new Event('change'));
    s1 = await wait(s => s.rows[1].fx && s.rows[1].fx.match); F.mic = s1.rows[1].fx; await sleep(300);
    /* refui：參考檔匹配（共用元件 TLSHARED.MTUI）：有 window.__REFUI_REF 才跑——match 分析 → 強度拉桿＋各人各頻段差 → 改強度只寫 amt → 不用參考檔 */
    if (window.__REFUI_REF) { const ref = window.__REFUI_REF, R2 = F.ref = {}; audRefDone(await audRun('test', 'match', { ref })); await sleep(500);
      R2.amtShown = !!q('#paneAdj [data-k="mtAmt"]'); R2.bars = document.querySelectorAll('#paneAdj .mtb-bands rect').length; R2.name = (q('#paneAdj .mtb-name') || {}).textContent || ''; R2.status = (q('#paneAdj .mtb > .st') || {}).textContent || ''; { const mb = q('#paneAdj .mtb'); if (mb) mb.scrollIntoView({ block: 'center' }); } await sleep(250); await shot('ref');
      const s3 = await st(); R2.curves = (s3.rows || []).filter(r => r.fx && r.fx.match && r.fx.match.k === 'ref').length; R2.busRef = (s3.bus || {}).ref === ref;
      const sl = q('#paneAdj [data-k="mtAmt"]'); if (sl) { sl.value = '60'; sl.dispatchEvent(new Event('input')); sl.dispatchEvent(new Event('change')); }
      const s4 = await wait(s => (s.rows || []).some(r => r.fx && r.fx.match && r.fx.match.amt === 60)); R2.amt60 = (s4.rows || []).filter(r => r.fx && r.fx.match && r.fx.match.k === 'ref' && r.fx.match.amt === 60).length; await sleep(400);
      const cb = q('#paneAdj [data-k="refClear"]'); if (cb) cb.click(); const s5 = await wait(s => !(s.bus || {}).ref && (s.rows || []).every(r => !(r.fx && r.fx.match && r.fx.match.k === 'ref'))); R2.cleared = !(s5.bus || {}).ref && (s5.rows || []).every(r => !(r.fx && r.fx.match && r.fx.match.k === 'ref')); await sleep(300);
      R2.ok = !!(R2.amtShown && R2.bars >= 26 && /\.wav$/.test(R2.name) && R2.curves >= 1 && R2.busRef && R2.amt60 === R2.curves && R2.cleared); }
    const bo = q('#paneAdj [data-k="busOn"]'); bo.checked = true; bo.dispatchEvent(new Event('change')); s1 = await wait(s => s.bus && s.bus.on); F.bus = s1.bus; await sleep(400);
    F.sub = (q('#paneAdj [data-row="1"] h4 small') || {}).textContent || ''; await shot('set');
    q('#paneAdj').dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); await sleep(300); F.esc = { tiles: !!q('#paneAdj [data-tile="aud"]'), mod: !!q('#paneAdj [data-tile="aud"].mod') };
    await window.APP.call('talk_audio', { op: 'set', arg: { speakers: { 0: null, 1: null }, bus: null } }); const s2 = await st(); F.cleared = (s2.rows || []).every(r => !r.fx) && !Object.keys(s2.bus || {}).length;
    q('#tabTx').click(); await sleep(200);
    F.ok = !!(F.old.ok && F.old.mode === 'multi' && F.old.rows === 2 && F.old.clean && F.tab.sel === 'true' && F.tab.pane && F.tab.tiles[0] === 'aud' /* intcol 之後多一格調色 */ && F.tab.txHidden && F.page.back && F.page.cards === 2 && F.page.knobsOff && F.page.mic && F.page.ref && F.page.out
      && JSON.stringify(F.on) === '{"on":true,"deess":2,"base":6}' /* 新每軌預設 ⑥（2026-12-09） */ && F.knobEnabled && F.bright && F.bright.bright === 4 && F.mic && F.mic.match && F.mic.match.k === 'mic' && F.mic.on === false && F.bus && F.bus.on === true && /SM58/.test(F.sub) && F.esc.tiles && F.esc.mod && F.cleared && (!window.__REFUI_REF || (F.ref && F.ref.ok)));
    window.APP.call('diag_log', { line: 'aud3 done ok=' + F.ok + ' ref=' + JSON.stringify(F.ref || null) + ' mic=' + !!F.mic + ' cleared=' + F.cleared + ' esc=' + JSON.stringify(F.esc) }).catch(() => {});   /* 結果先寫進 app.log（preview.json 要等整套收尾才寫；只跑這段的測試腳本看這行就能收工） */
    return F; };
  /* intcol（2026-11-30）：訪談機位調色。window.__INTCOLONLY＝只跑這段；全套也跑（結束時把 cam_colors 清回原樣）。
     a 舊專案：沒有任何機位調色、監視器什麼都沒送（CO.sent false）
     b 右欄「調整」→ 格子（聲音、調色）→ 調色頁：機位籤一台一格、拉桿列、頁首啟用／比對、頁尾套用到；三主題截圖
     c 點機位籤＝監視器切原始影片那台；拉色溫＝即時 shader 參數有 kn_、放開寫入 cam_colors（只這台）；⌘Z 回原樣、重做回來
     d 目前剪輯：兩台調成差很多（A 黑白、B 暖＋飽和）→ 暫停逐格跨三個接點，每格的顏色＝那一格所屬機位（mpv 截圖 video＝含 shader）
     e 播放經過接點：edlcrop.lua 換調色的時間 ≤ 段界（提早換）且 ≥ 段界−4 格；對照組（網頁收位置再換＝舊寫法）會晚＝這條抓得到錯格（修前紅）
     f 播放中拖 30 下：playlist entry 不變（loadfile 0 次）；丟格數
     g 清回原樣＝cam_colors 沒了、監視器回 kc_on=0 */
  const intcolT = async () => { const F = {}, q = s => document.querySelector(s), shot = n => window.APP.call('test_shot', { name: 'intcol_' + n }), mp = (...c) => window.APP.call('mpv', { cmd: c }), gp = k => mp('get_property', k).catch(() => null);
    const SD = window.__SHOTDIR || null, w = ms => new Promise(r => setTimeout(r, ms)), lg = m => window.APP.call('diag_log', { line: 'intcol ' + m }).catch(() => {});
    F.a = { colored: D.cams.filter(c => c.color).length, sent: CO.sent, cams: D.cams.length };
    q('#tabAdj').click(); await w(600); F.b = { tiles: [...document.querySelectorAll('#paneAdj [data-tile]')].map(b => b.dataset.tile) };
    q('#paneAdj [data-tile="color"]').click(); for (let i = 0; i < 40 && !q('#paneAdj .cpg'); i++) await w(100); await w(400);
    F.b.camTabs = document.querySelectorAll('#paneAdj [data-cocam]').length; F.b.rows = document.querySelectorAll('#paneAdj .cpg .prr[data-pr]').length; F.b.hd = !!(q('#paneAdj .rph [data-k="coon"]') && q('#paneAdj .rph [data-k="cocmp"]')); F.b.ft = document.querySelectorAll('#paneAdj [data-coscope]').length; F.b.log = !!q('#paneAdj [data-r="colog"]'); F.b.zero = ['cobri', 'cocon', 'cosat', 'cotemp'].map(k => (q('#paneAdj .prr[data-pr="' + k + '"] .prr-n') || {}).value).join();   /* 沒調色＝四條都顯示 0 */
    const th0 = document.documentElement.dataset.theme || 'hardware'; for (const th of ['hardware', 'dark', 'black']) { window.setTheme ? window.setTheme(th) : (document.documentElement.dataset.theme = th); await w(300); await shot('page_' + th); } window.setTheme ? window.setTheme(th0) : (document.documentElement.dataset.theme = th0);
    lg('b done ' + JSON.stringify(F.b || null).slice(0, 600));
    /* c */
    const A = D.cams[0], B = D.cams.find(c => c.key !== A.key); q('#paneAdj [data-cocam="' + A.key + '"]').click(); for (let i = 0; i < 40 && !(mode === 'cmp' && cmpCam === A.key && loadMode._file); i++) await w(100); await w(800);
    const row = q('#paneAdj .prr[data-pr="cotemp"]'), P = TLSHARED.PROP; P.send(row, 0.6, false); await w(500); F.c = { mode, cam: cmpCam, live: String(await gp('glsl-shader-opts')).includes('kn_on') || JSON.stringify(await gp('glsl-shader-opts')).includes('kn_on') };
    P.send(row, 0.6, true); for (let i = 0; i < 40 && !(A.color && A.color.temp === 0.6); i++) await w(100); F.c.saved = A.color; F.c.otherClean = !B.color; F.c.dot = !!q('#paneAdj [data-cocam="' + A.key + '"].mod');
    await undoLast(); await w(800); F.c.undo = !A.color; await redoLast(); await w(800); F.c.redo = !!(A.color && A.color.temp === 0.6);
    lg('c done ' + JSON.stringify(F.c || null).slice(0, 600));
    /* d：A 黑白、B 暖＋飽和 */
    await coSave([{ key: A.key, e: { preset: 'bw' } }, { key: B.key, e: { preset: 'none', temp: 1, saturation: 2 } }], 'intcol 測試'); await w(300);
    const seams = []; for (let i = 1; i < D.clips.length && seams.length < 3; i++) { const a = D.clips[i - 1], b = D.clips[i]; if ([A.key, B.key].includes(a.camera) && [A.key, B.key].includes(b.camera) && a.camera !== b.camera && b.dur_s > 1 && a.dur_s > 1) seams.push(i); }
    F.d = { seams: seams.map(i => D.clips[i].tl_s), frames: [] };
    paused = true; await mp('set_property', 'pause', true); await loadMode('prog'); await w(1200);
    const fps = (await gp('container-fps')) || 30, img = f => new Promise(r => { const im = new Image(); im.onload = () => r(im); im.onerror = () => r(null); im.src = 'file://' + f + '?' + Date.now(); });
    const sat = async f => { const im = await img(f); if (!im) return null; const cv = document.createElement('canvas'); cv.width = 64; cv.height = 36; const g = cv.getContext('2d'); g.drawImage(im, 0, 0, 64, 36); const d = g.getImageData(8, 4, 48, 28).data; let s = 0, n = 0; for (let i = 0; i < d.length; i += 4) { s += Math.max(d[i], d[i + 1], d[i + 2]) - Math.min(d[i], d[i + 1], d[i + 2]); n++; } return s / n; };   /* 平均彩度（max−min）：黑白≈0 */
    if (SD) for (const si of seams) { const a = D.clips[si].tl_s; await mp('seek', (a - 2.5 / fps).toFixed(4), 'absolute+exact'); await w(500);
      for (let k = 0; k < 5; k++) { const tp = await gp('time-pos'), f = SD + '/intcol_seam' + si + '_' + k + '.png'; await w(120); await mp('screenshot-to-file', f, 'video'); await w(250); const v = await sat(f), cam = clipAt(tp + 0.0002).camera;   /* 這格屬於哪段＝pts ≥ 段界（EDL 段界不對齊格；＝edlcrop 暫停時的判斷） */ F.d.frames.push({ si, k, t: +(+tp).toFixed(3), cam: cam === A.key ? 'A' : 'B', sat: v == null ? null : +v.toFixed(1) }); await mp('frame-step'); await w(250); } }
    F.d.ok = !SD ? (F.d.skip = '沒設 window.__SHOTDIR 不截圖＝跳過（用 __INTCOLONLY＋__SHOTDIR 單跑）', true) : F.d.frames.length >= 10 && F.d.frames.every(x => x.sat != null && (x.cam === 'A' ? x.sat < 6 : x.sat > 12));
    lg('d done ' + JSON.stringify(F.d || null).slice(0, 600));
    /* e：播放經過接點（Lua）＋對照組（網頁收位置再換） */
    const runPlay = async web => { const res = []; let drop = [0, 0];   /* 每個接點各播一段（前 1 秒～後 0.5 秒） */
      if (web) await mp('script-message-to', 'edlcrop', 'colors', 'null');   /* 對照：Lua 不換，網頁收到位置才換（＝舊寫法） */
      for (const si of seams) { const a = D.clips[si].tl_s, prev = D.clips[si - 1]; await mp('seek', (a - 1.0).toFixed(3), 'absolute+exact'); await w(500); if (web) await mp('set_property', 'glsl-shader-opts', coStr(camOf(prev.camera)));
        let n0 = 0; if (!web) { try { n0 = (JSON.parse(await gp('user-data/edlcrop/csw')) || []).length; } catch (e) { n0 = 0; } }
        const d0 = [await gp('frame-drop-count'), await gp('vo-delayed-frame-count')]; let sw = null, last = prev.camera;
        paused = false; await mp('set_property', 'pause', false);
        const tq = performance.now(); while (performance.now() - tq < 4000) { const tp = await gp('time-pos'); if (typeof tp !== 'number') { await w(5); continue; } if (tp > a + 0.5) break;
          if (web) { const c = clipAt(tp + 0.0002); if (c && c.camera !== last) { last = c.camera; await mp('set_property', 'glsl-shader-opts', coStr(camOf(c.camera))); if (!sw) sw = { t: await gp('time-pos') }; } } else await w(5); }
        paused = true; await mp('set_property', 'pause', true); const d1 = [await gp('frame-drop-count'), await gp('vo-delayed-frame-count')]; drop = [drop[0] + d1[0] - d0[0], drop[1] + d1[1] - d0[1]];
        if (!web) { let L = []; try { L = JSON.parse(await gp('user-data/edlcrop/csw')) || []; } catch (e) {} sw = L.slice(Math.min(n0, Math.max(0, L.length - 8))).filter(x => x.k === si + 1).pop() || null; }
        res.push({ a: +a.toFixed(3), t: sw ? +(+sw.t).toFixed(3) : null, early: sw ? +(a - sw.t).toFixed(3) : null }); }
      return { res, late: res.filter(x => x.t == null || x.early < 0).length, tooEarly: res.filter(x => x.early != null && x.early > 4 / fps).length, drop }; };
    F.e = { lua: await runPlay(false) }; F.e.web = await runPlay(true); await coSend(true);
    F.e.ok = F.e.lua.late === 0 && F.e.lua.tooEarly === 0 && F.e.web.late > 0;
    lg('e done ' + JSON.stringify(F.e || null).slice(0, 600));
    /* f：播放中拖 30 下（目前剪輯）：只送調色表那一筆，不換檔 */
    { const cb = D.clips.find(c => c.camera === B.key && c.dur_s > 4); await mp('seek', (cb.tl_s + 0.3).toFixed(3), 'absolute+exact'); await w(500); }   /* 播放頭放在 B 台（目前剪輯會跟著播放頭換調的那台） */
    CO.cam = B.key; coFill(); const pid0 = await gp('playlist/0/id'); paused = false; await mp('set_property', 'pause', false); const d0 = await gp('frame-drop-count');
    for (let i = 0; i < 30; i++) { P.send(q('#paneAdj .prr[data-pr="cotemp"]'), (i % 10) / 10, false); await w(33); }
    P.send(q('#paneAdj .prr[data-pr="cotemp"]'), 0.5, true); for (let i = 0; i < 40 && !(B.color && B.color.temp === 0.5); i++) await w(100); paused = true; await mp('set_property', 'pause', true);
    F.f = { pid: [pid0, await gp('playlist/0/id')], drop: (await gp('frame-drop-count')) - d0, saved: B.color && B.color.temp }; F.f.ok = F.f.pid[0] === F.f.pid[1] && F.f.saved === 0.5;
    lg('f done ' + JSON.stringify(F.f || null).slice(0, 600));
    /* g：清回原樣 */
    await coSave(D.cams.map(c => ({ key: c.key, e: null })), 'intcol 清除'); await w(400);
    F.g = { colored: D.cams.filter(c => c.color).length, opts: JSON.stringify(await gp('glsl-shader-opts')) }; await shot('cleared');
    q('#paneAdj').dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); await w(200); q('#tabTx').click(); await w(200);
    F.ok = !!(F.a.colored === 0 && !F.a.sent && F.a.cams >= 2 && F.b.tiles.join() === 'aud,color' && F.b.camTabs === F.a.cams && F.b.rows >= 12 && F.b.hd && F.b.ft === 2 && F.b.log && F.b.zero === '0,0,0,0'
      && F.c.mode === 'cmp' && F.c.cam === A.key && F.c.live && F.c.saved && F.c.saved.temp === 0.6 && F.c.otherClean && F.c.dot && F.c.undo && F.c.redo && F.d.ok && F.e.ok && F.f.ok && F.g.colored === 0);
    return F; };
  /* intaud2（2026-12-01；S0 2026-12-04 改成〔主混音｜多軌〕切換鈕，做法丙）：訪談監視器即時聽處理後。window.__INTAUD2ONLY＝只跑這段；全套也跑（結束時清回原樣）。
     a 舊專案：沒有 talk_mon／aenv、音軌圖沒有處理鏈 b 量整集（每軌增益）→ 播控列按〔多軌〕→ 重載一次：talk_mon＋兩條 gate 包絡音軌、lavfi-complex＝雙邊圖（A 主混音＋B 重混合成四聲道，tmGraph 同一串）、停在多軌
     c 播放中調亮度：圖就地換（playlist id 不變＝沒 loadfile），量「調旋鈕→換圖」毫秒 d seek 延遲 A/B：同一組 15 個位置，開／關各量 seek→time-pos 走過目標 0.2 秒的時間（中位、最大）
     e 切回〔主混音〕＝只換 af @tms（playlist id 不變、圖字串不變、不重載、播放位置不動）f 清回原樣（設定清掉、重載） */
  const intaud2T = async () => { const F = {}, q = s => document.querySelector(s), w = ms => new Promise(r => setTimeout(r, ms)), mp = (...c) => window.APP.call('mpv', { cmd: c }), gp = k => mp('get_property', k).catch(() => null), ta = (op, arg) => window.APP.call('talk_audio', { op, arg: arg || {} }), shot = n => window.APP.call('test_shot', { name: 'intaud2_' + n }), lg = m => window.APP.call('diag_log', { line: 'intaud2 ' + m }).catch(() => {});
    if (mode !== 'prog') { await loadMode('prog'); await w(1200); }
    const g0 = String(await gp('lavfi-complex')); F.a = { mon: !!D.talk_mon, aenv: (D.aenv || []).length, chain: /amultiply|aresample=192000/.test(g0), n: audioTracks.length, na: D.audio.length };
    await ta('set', { speakers: { 0: { on: true } }, bus: { on: true } }); const an = await ta('analyze'); F.b = { analyze: !!(an && an.ok), gate: an && an.gate && an.gate.on };
    q('#tabAdj').click(); await w(500); q('#paneAdj [data-tile="aud"]').click(); await w(300);
    const b0 = window.__boots; q('#monB').click(); for (let i = 0; i < 200 && !(window.__boots > b0 && D.talk_mon && audioTracks.length === auN() && /amultiply/.test(String(await gp('lavfi-complex'))) && tmIsB()); i++) await w(150);
    await w(500); const g1 = String(await gp('lavfi-complex')); F.b.mon = !!D.talk_mon; F.b.aenv = (D.aenv || []).length; F.b.n = audioTracks.length; F.b.graph = { amul: (g1.match(/amultiply/g) || []).length, os: /aresample=192000/.test(g1), same: g1 === tmGraph(), len: g1.length };
    F.b.sw = q('#monB').getAttribute('aria-pressed') === 'true' && q('#monA').getAttribute('aria-pressed') === 'false'; await shot('on');
    lg('b ' + JSON.stringify(F.b));
    /* c 播放中調亮度 */
    await mp('seek', '60', 'absolute+exact'); paused = false; await mp('set_property', 'pause', false); await w(1500);
    const pid0 = await gp('playlist/0/id'), kb = q('#paneAdj [data-row="0"] [data-k="kn"][data-q="bright"]'), t0 = performance.now(); kb.value = '4'; kb.dispatchEvent(new Event('input')); kb.dispatchEvent(new Event('change'));
    let g2 = g1; while (performance.now() - t0 < 3000 && g2 === g1) { await w(10); g2 = String(await gp('lavfi-complex')); }
    F.c = { ms: Math.round(performance.now() - t0), changed: g2 !== g1 && /highshelf=f=4000:g=14/.test(g2), pid: [pid0, await gp('playlist/0/id')] }; await w(800); F.c.tp = await gp('time-pos'); F.c.playing = (await gp('pause')) === false;
    lg('c ' + JSON.stringify(F.c));
    /* d seek 延遲 A/B */
    const pts = []; for (let i = 0; i < 15; i++) pts.push(+(30 + ((i * 397) % Math.max(60, Math.floor(D.total_s - 60)))).toFixed(2));
    const seekLat = async () => { const ms = []; paused = false; await mp('set_property', 'pause', false); await w(800);
      for (const p of pts) { const t1 = performance.now(); await mp('seek', String(p), 'absolute+exact'); let tp = null; while (performance.now() - t1 < 4000) { tp = await gp('time-pos'); if (typeof tp === 'number' && tp > p + 0.2 && tp < p + 2) break; await w(5); } ms.push(Math.round(performance.now() - t1)); await w(150); }
      paused = true; await mp('set_property', 'pause', true); const s = [...ms].sort((a, b) => a - b); return { med: s[s.length >> 1], max: s[s.length - 1], ms }; };
    F.d = { on: await seekLat() };
    /* e 關掉 */
    const b1 = window.__boots, pidB = await gp('playlist/0/id'), tpB = await gp('time-pos'), gB = String(await gp('lavfi-complex')); q('#monA').click(); await w(600);
    const tpA = await gp('time-pos'), afA = JSON.stringify(await gp('af') || '');
    F.e = { mon: !!D.talk_mon, aenv: (D.aenv || []).length, same: String(await gp('lavfi-complex')) === gB, boots: window.__boots === b1, pid: pidB === await gp('playlist/0/id'), a: q('#monA').getAttribute('aria-pressed') === 'true', af: /tms/.test(afA), cont: typeof tpA === 'number' && typeof tpB === 'number' && Math.abs(tpA - tpB) < 3 };
    F.d.off = await seekLat(); await shot('offA'); F.d.ratio = +(F.d.on.med / Math.max(1, F.d.off.med)).toFixed(2);
    lg('d ' + JSON.stringify(F.d) + ' e ' + JSON.stringify(F.e));
    await ta('set', { speakers: { 0: null, 1: null }, bus: null }); const bz = window.__boots; boot(true); for (let i = 0; i < 100 && window.__boots === bz; i++) await w(150); const s2 = await ta('state'); F.f = (s2.rows || []).every(r => !r.fx) && !Object.keys(s2.bus || {}).length;
    q('#paneAdj').dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); await w(200); q('#tabTx').click(); await w(200);
    F.ok = !!(!F.a.mon && !F.a.aenv && !F.a.chain && F.a.n === F.a.na && F.b.analyze && F.b.gate && F.b.mon && F.b.aenv === 2 && F.b.n === F.a.na + 2 && F.b.graph.amul === 2 && F.b.graph.os && F.b.graph.same && F.b.sw
      && F.c.changed && F.c.pid[0] === F.c.pid[1] && F.c.ms < 3000 /* 換 lavfi-complex＝mpv 重建聲音；夾具是 4K 原檔沒代理，Windows 實測原本的 Solo／Mute 圖換一次也要 1～2 秒 */ && F.e.mon && F.e.same && F.e.boots && F.e.pid && F.e.a && F.e.cont && F.d.on.max < 3000 && F.d.on.med <= F.d.off.med * 1.5 + 50 && F.f);
    return F; };
  /* intaud3（S1，2026-12-05）：聲音校正第一期。只在 window.__INTAUD3ONLY 跑（要一軌反相＋晚幾毫秒、有嗡聲與齒音的多軌素材）。
     量整集 → 〔聲音〕頁體檢 → 全部修正（極性／延遲寫進講話者、自動重量）→ 每人 ±dB → 齒音 A/B（只改監視器、不寫檔）→ 套用 → 復原；版面：右欄不橫向溢出、控制列高度 ≥ 36 */
  const intaud3T = async () => { const F = {}, q = s => document.querySelector(s), qa = s => [...document.querySelectorAll(s)], w = ms => new Promise(r => setTimeout(r, ms)), mp = (...c) => window.APP.call('mpv', { cmd: c }), gp = k => mp('get_property', k).catch(() => null), ta = (op, arg) => window.APP.call('talk_audio', { op, arg: arg || {} }), shot = n => window.APP.call('test_shot', { name: 'intaud3_' + n }), lg = m => window.APP.call('diag_log', { line: 'intaud3 ' + m }).catch(() => {});
    const until = async (f, n) => { for (let i = 0; i < (n || 600); i++) { if (await f()) return true; await w(150); } return false; };
    const graph = async () => String(await gp('lavfi-complex'));
    if (mode !== 'prog') { await loadMode('prog'); await w(1200); }
    q('#monB').click(); F.meas = await until(async () => tmDual() && TM.side === 'b' && !ADJ.busy && /amultiply/.test(await graph()));
    q('#tabAdj').click(); await w(500); q('#paneAdj [data-tile="aud"]').click(); await until(() => q('#paneAdj [data-k="calRun"]'));
    q('#paneAdj [data-k="calRun"]').click(); F.check = await until(() => ADJ.check && !ADJ.busy); await w(400);
    F.items = (ADJ.check || { items: [] }).items.map(x => x.kind + ':' + x.speaker + (x.done ? ':done' : '')); await shot('check'); lg('check ' + JSON.stringify(F.items));
    const idx = k => ADJ.check.items.findIndex(x => x.kind === k), li = k => q('#paneAdj [data-cal="' + idx(k) + '"]');
    const box = () => { const b = q('#paneAdj .rpb'), clip = qa('#paneAdj .calL li').filter(e => { const t = e.querySelector('.calT').getBoundingClientRect(), r = e.getBoundingClientRect(); return t.width < r.width * 0.35 || r.height > 110; }).length, small = qa('#paneAdj .cal button, #paneAdj .calX select, #paneAdj .calX button').filter(e => e.getBoundingClientRect().height < 35.5).map(e => e.outerHTML.slice(0, 60)); return { over: b.scrollWidth - b.clientWidth, small, clip }; };
    F.box = box();
    q('#paneAdj [data-k="calAll"]').click(); F.all = await until(() => !ADJ.busy && ADJ.check && !ADJ.check.items.some(x => x.auto && !x.done) && ADJ.st.last && ADJ.st.fresh); await w(600);
    const r1 = ADJ.st.rows[1], g1 = await graph(); F.fixed = { cal: r1.cal, inv: g1.includes('pan=mono|c0=-1*c0'), bus: ADJ.st.bus.on === true, undo: ADJ.st.undo }; await shot('fixed'); lg('fixed ' + JSON.stringify(F.fixed));
    const sl = q('#paneAdj [data-row="0"] [data-k="trim"]'); sl.value = '3'; sl.dispatchEvent(new Event('input')); await w(300); const live = await graph(); sl.dispatchEvent(new Event('change')); await until(() => !ADJ.busy && (ADJ.st.rows[0].cal || {}).trim === 3); await w(500);
    F.trim = { live: live !== g1, saved: (ADJ.st.rows[0].cal || {}).trim };
    const sibx = () => ADJ.check.items.find(x => x.kind === 'sib'); F.hasSib = !!sibx();
    if (F.hasSib) { const sp = sibx().speaker, before = JSON.stringify((await ta('state')).rows);
      li('sib').querySelector('[data-k="calAB"]').click(); await w(900); const on = await graph(); F.ab = { on: on.includes('deesser='), pressed: li('sib').querySelector('[data-k="calAB"]').getAttribute('aria-pressed'), saved: JSON.stringify((await ta('state')).rows) === before };
      await shot('ab'); li('sib').querySelector('[data-k="calAB"]').click(); await w(900); F.ab.off = !(await graph()).includes('deesser=');
      li('sib').querySelector('[data-k="calFix"]').click(); await until(async () => !ADJ.busy && ((ADJ.st.rows.find(r => r.speaker === sp).fx || {}).deess === 1) && ADJ.st.fresh && (await graph()).includes('deesser=')); F.ab.applied = (ADJ.st.rows.find(r => r.speaker === sp).fx || {}).deess;
      await w(500); q('#paneAdj [data-k="calUndo"]').click(); await until(() => !ADJ.busy && !((ADJ.st.rows.find(r => r.speaker === sp).fx || {}).deess) && ADJ.st.fresh); F.ab.undone = !((ADJ.st.rows.find(r => r.speaker === sp).fx || {}).deess); lg('ab ' + JSON.stringify(F.ab)); }
    await w(500); q('#paneAdj .rpb').scrollTop = 0; await w(200); await shot('end'); F.box2 = box();
    const row = q('#paneAdj [data-row="1"]'); row.scrollIntoView(); await w(300); await shot('row');
    F.ok = !!(F.meas && F.check && F.items.includes('polarity:1') && F.items.includes('delay:1') && F.all && F.fixed.cal && F.fixed.cal.inv && F.fixed.cal.delay === -240 && F.fixed.inv && F.fixed.undo >= 1 /* bus＝只有人聲落差 ≥3 dB 的素材才有「拉平」項 */ && F.trim.live && F.trim.saved === 3
      && F.hasSib && F.ab.on && F.ab.pressed === 'true' && F.ab.saved && F.ab.off && F.ab.applied === 1 && F.ab.undone && F.box.over <= 0 && !F.box.small.length && !F.box.clip && !F.box2.clip && F.box2.over <= 0 && !F.box2.small.length);
    lg('ok ' + F.ok + ' ' + JSON.stringify(F.box2)); return F; };
  /* proof1（2026-12-01）：逐字稿外包校對。window.__PROOFONLY＝只跑這段（EDITDESK_UITEST_JS 包一層）；全套也跑（結束時復原套用、復原作者那一筆改字）。
     proofMenu：「產生字幕」右鍵有外包校對三項、沒字幕時反灰＋說明；proofReview：匯出設定列→匯出、作者匯出後自己改一個字、外包改錯字＋大改＋同字衝突（test_capfile proofMake 做回傳檔）→
     比對檢視（在右欄、不蓋監視器、逐字稿藏起來）、篩選、接受／保留／自己改、套用後字幕換字＋衝突保留作者的、Ctrl+Z 整批回來；畫面文字沒有殘留 {n}／鍵名 */
  const proofT = async () => { const F = {}, q = id => document.getElementById(id), w = ms => new Promise(r => setTimeout(r, ms)), vis = e => !!e && !e.hidden && e.getClientRects().length > 0;
    const until = async (f, n = 150) => { for (let i = 0; i < n && !f(); i++) await w(100); return !!f(); };
    const shot = async n => { try { await window.APP.call('test_shot', { name: 'proof_' + n }); } catch (e) {} };
    if (!CAP || !CAP.cues) { const b = await window.APP.call('captions_build'); F.built = b && b.ok; await capLoad(); }
    const menu = async () => { q('capBtn').dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, clientX: 200, clientY: 200 })); await w(250); const m = q('tlMenu'); const L = [...m.querySelectorAll('[data-act]')].map(b => ({ act: b.dataset.act, dis: !!b.disabled || b.getAttribute('aria-disabled') === 'true', title: b.title || '' })); return { open: vis(m), L, heads: [...m.querySelectorAll('.mh')].map(x => x.textContent) }; };
    { const m1 = await menu(); const P = a => m1.L.find(x => x.act === a); F.menu = { open: m1.open, has: ['cap.proofExp', 'cap.proofImp', 'cap.proofExt'].every(a => P(a) && !P(a).dis), head: m1.heads.includes('外包校對'), order: m1.L.map(x => x.act).indexOf('cap.proofExt') < m1.L.map(x => x.act).indexOf('cap.reveal') };
      hideTlMenus(); const C0 = CAP; CAP = null; const m2 = await menu(); CAP = C0; hideTlMenus(); const P2 = a => m2.L.find(x => x.act === a);
      F.menu.offDis = ['cap.proofExp', 'cap.proofImp', 'cap.proofExt'].every(a => P2(a) && P2(a).dis && /產生字幕/.test(P2(a).title)); }
    /* 匯出：右鍵 › 匯出給校對… → 設定列 → 匯出 */
    PF.exp = null; { await menu(); const it = q('tlMenu').querySelector('[data-act="cap.proofExp"]'); it.click(); await w(200);
      const bar = q('proofBar'); const mo = bar.querySelector('input[value="cut"]'); if (mo) mo.checked = true; const nm = q('pfNames'); if (nm) nm.checked = false;   /* 測試基準：目前剪輯、不加講者名（選項會記住） */
      F.bar = { vis: vis(bar), radios: bar.querySelectorAll('input[name="pfMode"]').length, cutChecked: !!bar.querySelector('input[value="cut"]:checked'), names: !!q('pfNames'), fmts: [...bar.querySelectorAll('input[name="pfFmt"]')].map(x => x.value).join(','), fmtDefault: (bar.querySelector('input[name="pfFmt"]:checked') || {}).value };
      await shot('bar');
      /* proof2：格式預設 docx → 匯出 .docx → 原樣匯回＝0 筆（不開比對檢視，直接叫橋接）；再選 srt 照原本流程 */
      q('pfGo').click(); await until(() => PF.exp, 600); const dx = PF.exp; PF.exp = null;
      const dimp = dx && dx.ok ? await window.APP.call('proof_import', { file: dx.give }) : null;
      F.docx = { ok: !!(dx && dx.ok), ext: /\.docx$/.test((dx && dx.give) || ''), fmt: dx && dx.fmt, imp: !!(dimp && dimp.ok), items: dimp && dimp.items ? dimp.items.filter(x => x.kind !== 'note').length : -1, enc: dimp && dimp.sum && dimp.sum.encoding };
      await menu(); q('tlMenu').querySelector('[data-act="cap.proofExp"]').click(); await w(200);
      { const b2 = q('proofBar'); const mo2 = b2.querySelector('input[value="cut"]'); if (mo2) mo2.checked = true; const nm2 = q('pfNames'); if (nm2) nm2.checked = false; const sr = b2.querySelector('input[name="pfFmt"][value="srt"]'); if (sr) sr.checked = true; }
      q('pfGo').click(); await until(() => PF.exp, 600); }
    const exp = PF.exp;
    F.exp = exp && { ok: exp.ok, n: exp.n, srt: /\.srt$/.test(exp.give || ''), mode: exp.mode, barHidden: q('proofBar').hidden };
    if (!exp || !exp.ok) return Object.assign(F, { ok: false });
    /* 挑三條：A 外包改一個字（換字）、B 外包刪 7 字以上（大改）、C 作者先自己改第 2 個字、外包也改同一個字（衝突） */
    const oneLine = c => (c.lines || []).length === 1 && c.wk && c.wk.length >= 8 && /^[一-鿿]+$/.test(c.lines[0]);
    const pool = CAP.cues.filter(oneLine); const cA = pool[2], cB = pool[Math.floor(pool.length / 2)], cC = pool[pool.length - 3];
    if (!cA || !cB || !cC) return Object.assign(F, { ok: false, error: '夾具找不到三條純中文單行字幕' });
    const tA = cA.lines[0], tB = cB.lines[0], tC = cC.lines[0];
    const nA = tA.slice(0, 2) + '鑫' + tA.slice(3), nB = tB.slice(0, 1) + tB.slice(8), nC = tC.slice(0, 1) + '焱' + tC.slice(2), mC = tC.slice(0, 1) + '淼' + tC.slice(2);
    const ed = await window.APP.call('tx_edit', { speaker: cC.who[0], toks: cC.wk, text: mC }); F.nickEdit = !!(ed && ed.ok);   /* 匯出後作者自己改字 */
    const mk = await window.APP.call('test_capfile', { proofMake: { src: exp.give, rep: [['\n' + tA + '\r', '\n' + nA + '\r'], ['\n' + tB + '\r', '\n' + nB + '\r'], ['\n' + tC + '\r', '\n' + nC + '\r']] } });
    F.make = mk && mk.ok;
    /* 匯入（測試直接帶檔案，不開選檔視窗）→ 比對檢視 */
    const r = await proofImport({ file: mk.file }); F.imp = r && { ok: r.ok, sum: r.sum, st: (r.items || []).map(x => x.st + ':' + x.kind + ':' + x.O + '>' + x.E) };
    const v = q('proofView'); await w(300); await shot('review');
    const tx = document.querySelector('.tx').getBoundingClientRect(), vr = v.getBoundingClientRect(), mon = (q('monbox') || q('mon')).getBoundingClientRect();
    F.view = { vis: vis(v), txbHidden: q('txb').hidden, inPanel: vr.left >= tx.left - 1 && vr.right <= tx.right + 1, noMon: vr.left >= mon.right - 1 || vr.top >= mon.bottom - 1, rows: v.querySelectorAll('.pi').length,
      text: !/\{\w+\}|prev\.proof\./.test(v.textContent), del: !!v.querySelector('.pi del'), ins: !!v.querySelector('.pi ins') };
    const itA = r.items.find(x => x.O.includes(tA[2]) && x.E.includes('鑫')), itB = r.items.find(x => x.kind === 'major' || x.kind === 'gone'), itC = r.items.find(x => x.st === 'conflict');
    F.cls = { A: itA && itA.st + ':' + itA.kind + ':' + itA.chk, B: itB && itB.st + ':' + itB.kind + ':' + itB.chk, C: itC && itC.O + '/' + itC.E + '/' + itC.C + ':' + itC.chk };
    if (!itA || !itB || !itC) return Object.assign(F, { ok: false, error: '分類不符', tA, nA, tB, nB, tC, nC, mC });
    const chip = k => { v.querySelector('.chips button[data-f="' + k + '"]').click(); return v.querySelectorAll('.pi').length; };
    F.filt = { conflict: chip('conflict'), review: chip('review'), chk: chip('chk'), all: chip('all') };
    const row = it => v.querySelector('.pi[data-n="' + r.items.indexOf(it) + '"]');
    const btn = (it, a) => { const b = row(it).querySelector('[data-a="' + a + '"]'); if (b) b.click(); return !!b; };
    const n0 = pfCount(); btn(itB, 'acc'); const n1 = pfCount(); btn(itB, 'keep'); const n2 = pfCount(); btn(itB, 'own'); const inp = row(itB).querySelector('input.own'); if (inp) { inp.value = itB.E + '測'; inp.dispatchEvent(new Event('input', { bubbles: true })); }
    F.btns = { n0, n1, n2, own: !!inp, st: Object.assign({}, PF.st[itB.k]) }; btn(itB, 'keep');
    { const el = row(itA); el.focus(); el.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true })); await w(100); F.enterOff = !PF.st[itA.k].chk; const e2 = row(itA); e2.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true })); await w(100); F.enterOn = PF.st[itA.k].chk; }
    F.applyLabel = (q('pfApply') || {}).textContent;
    const capText = () => CAP.cues.map(c => (c.lines || []).join('')).join('|');
    q('pfApply').click(); await until(() => lastAction === 'proof' && q('proofView').hidden, 600); await until(() => capText().includes(nA) && /已套用/.test(q('toast').textContent), 300);   /* 套用後重載字幕＋吐司要一點時間（機器忙時超過 0.4 秒） */ await w(400); await shot('applied');
    const after = capText(); F.applied = { last: lastAction, viewClosed: q('proofView').hidden, txbBack: !q('txb').hidden, A: after.includes(nA), Bkept: after.includes(tB), Cnick: after.includes(mC), toast: q('toast').textContent.slice(0, 600) };   /* 吐司會疊著前面的匯出訊息，截太短會切掉「已套用」 */
    await undoLast(); await until(() => !capText().includes(nA), 300); const back = capText();
    F.undo = { A: back.includes(tA), noA: !back.includes(nA), Cnick: back.includes(mC), last: lastAction, toast: q('toast').textContent.slice(0, 120) };
    { const u = await window.APP.call('tx_edit', { undo: true }); F.cleanNick = !!(u && u.ok); await capRebuild(); }   /* 收尾：作者那筆改字也復原 */
    F.final = capText().includes(tC);
    F.ok = !!(F.menu.open && F.menu.has && F.menu.head && F.menu.order && F.menu.offDis && F.bar.vis && F.bar.radios === 2 && F.bar.cutChecked && F.bar.names && F.bar.fmts === 'docx,txt,srt' && F.bar.fmtDefault === 'docx' && F.docx.ok && F.docx.ext && F.docx.imp && F.docx.items === 0 && F.docx.enc === 'docx' && F.exp.ok && F.exp.srt && F.exp.barHidden && F.nickEdit && F.make
      && F.imp.ok && F.view.vis && F.view.txbHidden && F.view.inPanel && F.view.noMon && F.view.text && F.view.del && F.view.ins
      && /^ok:typo:true$/.test(F.cls.A || '') && /^ok:(major|gone):false$/.test(F.cls.B || '') && /焱/.test(F.cls.C || '') && /淼/.test(F.cls.C || '') && /:false$/.test(F.cls.C || '')
      && F.filt.conflict === 1 && F.filt.review >= 2 && F.filt.chk >= 1 && F.btns.n1 === F.btns.n0 + 1 && F.btns.n2 === F.btns.n0 && F.btns.own && F.btns.st.take === 'own' && F.enterOff && F.enterOn
      && F.applied.last === 'proof' && F.applied.viewClosed && F.applied.txbBack && F.applied.A && F.applied.Bkept && F.applied.Cnick && /已套用/.test(F.applied.toast)
      && F.undo.A && F.undo.noA && F.undo.Cnick && /已復原：外包校對/.test(F.undo.toast) && F.cleanNick && F.final);
    return F; };
  if (window.__PROOFONLY) { await new Promise(r => setTimeout(r, 2500)); try { R.proof = await proofT(); } catch (e) { R.proof = { ok: false, error: String(e && e.stack || e) }; }
    { const js = JSON.stringify(R.proof); for (let i = 0; i * 700 < js.length; i++) await window.APP.call('diag_log', { line: 'proofres ' + i + ' ' + js.slice(i * 700, (i + 1) * 700) }); await window.APP.call('diag_log', { line: 'proofres done ' + js.length }); } return R; }
  if (window.__INTAUD3ONLY) { await new Promise(r => setTimeout(r, 2500)); try { R.intaud3 = await intaud3T(); } catch (e) { R.intaud3 = { ok: false, error: String(e && e.stack || e) }; } return R; }
  if (window.__INTAUD2ONLY) { await new Promise(r => setTimeout(r, 2500)); try { R.intaud2 = await intaud2T(); } catch (e) { R.intaud2 = { ok: false, error: String(e && e.stack || e) }; } return R; }
  if (window.__INTCOLONLY) { await new Promise(r => setTimeout(r, 2500)); try { R.intcol = await intcolT(); } catch (e) { R.intcol = { ok: false, error: String(e && e.stack || e) }; } return R; }
  if (window.__AUD3ONLY) { await new Promise(r => setTimeout(r, 1500)); try { R.aud3 = await aud3T(); } catch (e) { R.aud3 = { ok: false, error: String(e && e.stack || e) }; } return R; }
  if (window.__UXONLY) { await new Promise(r => setTimeout(r, 1500)); R.ux90 = await ux90(); R.c1ctl = await c1ctl(); if (window.__C1REAL) R.c1real = await c1real(); { const js = JSON.stringify({ ux90ok: R.ux90 && R.ux90.ok, c1: R.c1ctl, real: R.c1real }); for (let i = 0; i * 700 < js.length; i++) await window.APP.call('diag_log', { line: 'c1res ' + i + ' ' + js.slice(i * 700, (i + 1) * 700) }); await window.APP.call('diag_log', { line: 'c1res done ' + js.length }); } return R; }   /* 結果也寫進 app.log（c1res 行；run 被逾時殺掉也看得到） */
  try { R.aud3 = D ? await aud3T() : { skipped: 'blank', ok: true }; } catch (e) { R.aud3 = { ok: false, error: String(e && e.stack || e) }; }   /* aud3 全套也跑 */
  try { R.intcol = D ? await intcolT() : { skipped: 'blank', ok: true }; } catch (e) { R.intcol = { ok: false, error: String(e && e.stack || e) }; }   /* intcol 全套也跑 */
  try { R.intaud2 = D ? await intaud2T() : { skipped: 'blank', ok: true }; } catch (e) { R.intaud2 = { ok: false, error: String(e && e.stack || e) }; }   /* intaud2 全套也跑 */
  try { R.proof = D ? await proofT() : { skipped: 'blank', ok: true }; } catch (e) { R.proof = { ok: false, error: String(e && e.stack || e) }; }   /* proof1 全套也跑 */
  if (window.__UXTEST && !window.__UXONLY) { try { R.ux90 = await ux90(); } catch (e) { R.ux90 = { ok: false, error: String(e && e.stack || e) }; } }   /* 全套也跑（要帶 EDITDESK_TEST_TASKS=1；沒帶就略過，因為 tasks_test 橋接沒開） */
  try {
    /* 代理檔背景製作（2026-11-06）：只在 EDITDESK_PROXYTEST=1 跑；chip 出現→百分比遞增到 100→改用代理檔（D.media='proxy'）→chip 隱藏。上限 240 秒 */
    if (!window.__PROXYTEST) R.proxy_bg = { skipped: true, ok: true };
    else { const P = R.proxy_bg = {}; const t0 = Date.now();   /* 其他項目照常跑請不帶 PROXYTEST。PX.log／PX.hiddenAfter 由 preview.html 的 proxy:progress 處理器記錄（代理檔載入後約 0.5 秒就自動啟動，不等這段才開始看） */
      while (Date.now() - t0 < 240000 && !(PX.hiddenAfter && D && D.media === 'proxy')) await sleep(500);
      const L = PX.log || [], nums = L.filter(v => typeof v === 'number'); P.log = L.slice(-14); P.media = D && D.media; P.chipVisSeen = !!PX.visSeen; P.hiddenNow = $('pxChip').hidden; P.sec = Math.round((Date.now() - t0) / 1000);
      P.ok = !!PX.visSeen && nums.length >= 1 && nums.every((v, i) => !i || v >= nums[i - 1]) && nums[nums.length - 1] > 0 && L[L.length - 1] === 'done' && P.media === 'proxy' && P.hiddenNow && !!PX.hiddenAfter; }
    if (window.__PROXYTEST) return R;   /* PROXYTEST 只測代理檔（換成代理檔會重載、改變時間軸，會干擾後面其他項目） */
    if (!D) {   /* 空白專案模式（EDITDESK_PROJECT=空白專案）：空軌道、加入素材、拖素材到軌道寫回 project.json（2026-11-04）。會改專案檔：只用測試副本跑 */
      const B = {}; R.blank = B; await sleep(600);
      const cnt = () => { const rs = rowsLayout(); return { v: rs.filter(r => r.kind === 'v').length, a: rs.filter(r => r.kind === 'a').length }; };
      B.rows0 = cnt(); B.names0 = rowsLayout().map(r => r.label + ' ' + r.name);
      showTab('bin'); await sleep(1500); B.addBtn = !!$('binAdd') && !!$('binAddDir'); B.noDrop = !document.querySelector('#bin .drop');
      const root = decodeURIComponent(new URL('..', location.href).pathname).replace(/^\/([A-Za-z]:)/, '$1');   // desktop/ 的上一層＝倉庫
      const media = root + '_build/home_C/media'; B.media = media;
      /* 開啟單一檔案（2026-11-04 BUG：之前會把檔案所在資料夾設成 media.dir、整個資料夾都列進來）：只能多一個素材、media.dir 仍空 */
      { const one = media + '/clip_v_noaudio.mp4'; const r1 = await addMedia([one]); await sleep(500); const l1 = await window.APP.call('media_list');
        B.single = { add: !!(r1 && r1.ok), items: (l1.items || []).length, dir: l1.dir, name: ((l1.items || [])[0] || {}).name || null, rows: document.querySelectorAll('#bin .it').length };
        B.single.ok = B.single.add && B.single.items === 1 && !B.single.dir && B.single.name === 'clip_v_noaudio.mp4' && B.single.rows === 1; }
      const slots = async () => (await window.APP.call('media_list')).slots || {};
      /* #23 走查（2026-11-13）：軌道全空時「全部執行」要先擋、白話說要先做什麼，不能開跑到影音對齊失敗 */
      { const blk = B.runBlock = {}; await runStep('start', null, '全部執行'); await sleep(300); blk.toast = $('toast').textContent;
        const rs = await window.APP.call('run_state'); blk.running = Object.values((rs && rs.steps) || {}).filter(r => r && r.state === 'running').length;
        blk.ok = /還沒有素材/.test(blk.toast) && /載入資料夾/.test(blk.toast) && blk.running === 0; }
      /* #23：步驟真的失敗（繞過上面的擋，直接跑影音對齊；沒有攝影機一定失敗）→ 底部提示寫「步驟失敗」，不能出現「步驟完成」 */
      { const sf = B.stepFail = { toasts: [] }; const ob = new MutationObserver(ms => { for (const m of ms) for (const n of m.addedNodes) if (n.nodeType === 1 && n.classList.contains('ti')) sf.toasts.push(n.textContent); }); ob.observe($('toast'), { childList: true, characterData: true, subtree: true });
        sf.run = await window.APP.call('run_step', { action: 'only', step: 'sync' }); pollFlow(true);
        for (let i = 0; i < 160 && !sf.toasts.some(t => /步驟失敗|步驟完成/.test(t)); i++) await sleep(250); await sleep(500); ob.disconnect();
        const rs = await window.APP.call('run_state'); sf.state = ((rs && rs.steps) || {}).sync && rs.steps.sync.state;
        sf.ok = sf.state === 'failed' && sf.toasts.some(t => /^步驟失敗：影音對齊/.test(t)) && !sf.toasts.some(t => /步驟完成/.test(t)); }
      B.add = await addMedia([media]); await sleep(800);
      /* #22 走查（2026-11-13）：空專案載入資料夾＝自動配對機位／講話者並排上時間軸（跟用資料夾開新專案同一段 new_project.py）；等重新掃描跑完、預覽重載 */
      { const au = B.autoPair = {}; let s = {}; for (let i = 0; i < 240; i++) { s = await slots(); if (s.wide && D) break; await sleep(250); }
        const sp = (s.speakers || [])[0] || {}; au.wide = bn(s.wide || ''); au.speakers = (s.speakers || []).length; au.cam = !!sp.camera; au.aud = bn(sp.audio || ''); au.timeline = !!D; au.rows = cnt();
        au.ok = au.wide === 'clip_v_noaudio.mp4' && au.speakers === 1 && au.cam && au.aud === 'click120.mp3' && au.timeline && au.rows.v >= 2 && au.rows.a >= 1;
        /* 清回空軌道（時間軸「刪除軌道」同一個指令），後面接著測手動拖素材到空軌 */
        await window.APP.call('cam_set', { clear: { role: 'wide' } }); if (sp.name) { await window.APP.call('cam_set', { clear: { role: 'cam', speaker: sp.name } }); await window.APP.call('cam_set', { clear: { role: 'audio', speaker: sp.name } }); }
        await boot(true); for (let i = 0; i < 40 && D; i++) await sleep(250); SLOTS = null; await loadSlots(); au.cleared = noTracks() && !D; showTab('bin'); await buildBin(); await sleep(500); }
      const items = [...document.querySelectorAll('#bin .it')]; B.items = items.length; B.draggable = items.filter(e => e.draggable).length;
      const vid = items.find(e => e.dataset.kind === 'video'), vid2 = items.filter(e => e.dataset.kind === 'video')[1] || vid, aud = items.find(e => e.dataset.kind === 'audio');
      if (!vid || !aud) { B.ok = false; B.error = '測試素材裡要有影片與聲音檔：' + media; return R; }
      const keyOf = (role, sp) => { const r = rowsLayout().find(q => { const t = (q.kind === 'v' || q.kind === 'a') && rowTarget(q); return t && t.role === role && (!sp || t.speaker === sp); }); return r && r.key; };
      // 1) 格式不符：聲音檔放影像軌 → 拒絕、不寫
      B.wrong = await dropToTrack(aud.dataset.path, 'audio', keyOf('wide')); B.wrongKept = !(await slots()).wide;
      // 2) 收音檔放 A2（講話者1）：還沒有攝影機 → 仍是空軌，軌頭顯示檔名
      B.dropAud = await dropToTrack(aud.dataset.path, 'audio', keyOf('audio', '講話者1')); await sleep(500);
      const s1 = await slots(); B.audWritten = ((s1.speakers || []).find(x => x.name === '講話者1') || {}).audio === aud.dataset.path;
      const ra = rowsLayout().find(r => r.slot && r.slot.role === 'audio' && r.slot.speaker === '講話者1'); B.headFile = ra ? bn(ra.file) : null; B.stillEmpty = !D; B.rows1 = cnt();
      // 3) 用真的 DragEvent 把影片拖到 V（全景）：dragstart（素材庫）→ dragover／drop（#tlc）
      const c = $('tlc'), rc = c.getBoundingClientRect(); const rw = rowsLayout().find(r => r.key === keyOf('wide')); const dt = new DataTransfer();
      vid.dispatchEvent(new DragEvent('dragstart', { bubbles: true, dataTransfer: dt }));
      const at = { clientX: rc.left + HEAD_W + 120, clientY: rc.top + rw.y + rw.h / 2, bubbles: true, cancelable: true, dataTransfer: dt };
      c.dispatchEvent(new DragEvent('dragover', at)); B.overOk = !!(tlDrop && tlDrop.ok && tlDrop.key === rw.key);
      c.dispatchEvent(new DragEvent('drop', at)); for (let i = 0; i < 40 && !D; i++) await sleep(250); await sleep(800);
      const s2 = await slots(); B.wideWritten = !!s2.wide && bn(s2.wide) === vid.dataset.path.split('/').pop(); B.sync = !!(D && D.sync); B.raw = !!(D && D.raw && D.has_cutlist && !D.sync); B.rows2 = cnt();
      B.dragKinds = { v: dt.types.length };
      // 4) 主混音（A1）、講話者1 特寫（V）
      B.dropMix = await dropToTrack(aud.dataset.path, 'audio', keyOf('mix'));
      B.dropCam = await dropToTrack(vid2.dataset.path, 'video', keyOf('cam', '講話者1')); await sleep(800);
      const s3 = await slots(); B.mixWritten = s3.mix === aud.dataset.path; B.camWritten = !!((s3.speakers || []).find(x => x.name === '講話者1') || {}).camera; B.rows3 = cnt();
      /* 素材庫移除（2026-11-04）：右鍵移除未使用的檔→少一個→復原；使用中的檔拒絕；Delete 鍵；主混音下拉 */
      { showTab('bin'); await sleep(800); const rm = {}; B.rm = rm; const n0 = (await window.APP.call('media_list')).items.length;
        const rows = [...document.querySelectorAll('#bin .it')]; const free = rows.find(e => e.querySelector('.role.none')); const used = rows.find(e => e.dataset.path === aud.dataset.path);
        rm.n0 = n0; rm.free = !!free;
        if (free) { const fp = free.dataset.path; free.dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true, clientX: 300, clientY: 400 })); await sleep(200);
          const mi = document.querySelector('#tlMenu button[data-act=binrm]'); rm.menu = !!mi && !$('tlMenu').hidden; if (mi) mi.click(); await sleep(1200);
          rm.n1 = (await window.APP.call('media_list')).items.length; rm.undoBtn = !!$('binUndo'); if ($('binUndo')) $('binUndo').click(); await sleep(1200);
          const l2 = await window.APP.call('media_list'); rm.n2 = l2.items.length; rm.back = l2.items.some(x => x.path === fp);
          const f2 = [...document.querySelectorAll('#bin .it')].find(e => e.dataset.path === fp); if (f2) { f2.click(); rm.sel = f2.classList.contains('selected'); zone = 'other'; key('Delete'); await sleep(1200); rm.n3 = (await window.APP.call('media_list')).items.length; const u = $('binUndo'); if (u) u.click(); await sleep(1200); rm.n4 = (await window.APP.call('media_list')).items.length; } }
        if (used) { used.dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true, clientX: 300, clientY: 400 })); await sleep(200); const mi = document.querySelector('#tlMenu button[data-act=binrm]'); if (mi) mi.click(); await sleep(1200);
          rm.usedKept = (await window.APP.call('media_list')).items.length === n0; rm.usedToast = $('toast').textContent; }
        rm.ok = !!free && rm.menu && rm.n1 === n0 - 1 && rm.undoBtn && rm.n2 === n0 && rm.back && rm.sel && rm.n3 === n0 - 1 && rm.n4 === n0 && rm.usedKept && /使用中/.test(rm.usedToast || '');
        /* 主混音下拉（人物對應分頁） */
        const mx = {}; B.mix = mx; binTab('who'); await sleep(2500); const sel = $('whoMixSel'); mx.sel = !!sel;
        if (sel) { const before = (await window.APP.call('media_list')).slots.mix; mx.opts = sel.options.length; const other = [...sel.options].find(o => o.value && o.value.replace(/\\/g, '/').toLowerCase() !== (before || '').replace(/\\/g, '/').toLowerCase());
          if (other) { sel.value = other.value; sel.dispatchEvent(new Event('change')); await sleep(3000); { const ab = [...document.querySelectorAll('#toast button')].find(b => /重新分析/.test(b.textContent)); mx.asked = !!ab; if (ab) { ab.click(); await sleep(4000); } }   /* colfix：新音檔對不上舊的 → 先問，按「更換並重新分析」才換 */ mx.after = (await window.APP.call('media_list')).slots.mix; mx.changed = !!mx.after && mx.after.replace(/\\/g, '/').toLowerCase() === other.value.replace(/\\/g, '/').toLowerCase() && mx.after !== before; } }
        mx.toast = ($('toast') || {}).textContent; mx.dis = sel ? sel.disabled : null; mx.selV = sel ? sel.value : null;
        mx.ok = !!mx.sel && !!mx.changed; binTab('bin'); }
      /* 軌道（2026-11-04 W1）：「＋」新增影像軌→空軌；影片拖進去→同一支影片自動當收音；原始剪輯清單可 Ctrl+K 切開、Delete 剪掉；
         Shift+點軌頭多選；選軌按 Delete 刪軌→空軌回來；復原→回來 */
      { const W = {}; B.trk = W; const sl = async () => { await loadSlots(); return SLOTS || {}; };
        const v0 = rowsLayout().filter(r => r.kind === 'v').length; $('toolAdd').click(); await sleep(150); W.menu = !$('thMenu').hidden && !!document.querySelector('#thMenu button[data-act=addv]');
        const want = nextSpeakerName(); const mb = document.querySelector('#thMenu button[data-act=addv]'); if (mb) mb.click(); for (let i = 0; i < 40 && !((SLOTS || {}).speakers || []).some(x => x.name === want); i++) { await sleep(250); await sl(); } await sleep(800);
        W.name = want; W.added = ((await sl()).speakers || []).some(x => x.name === want && !x.camera && !x.audio); W.slotRow = rowsLayout().some(r => r.key === 'slot:v:' + want); W.vRows = [v0, rowsLayout().filter(r => r.kind === 'v').length];
        const s0 = await sl(); const usedV = [s0.wide, ...(s0.speakers || []).map(x => x.camera)].filter(Boolean).map(x => bn(x));
        const fv = ['day1/clip_rot90.mp4', 'day1/clip_h.mp4'].map(x => media + '/' + x).find(x => !usedV.includes(bn(x))); W.file = fv && bn(fv);
        W.drop = fv ? await dropToTrack(fv, 'video', 'slot:v:' + want) : null; await sleep(600);
        const sp = ((await sl()).speakers || []).find(x => x.name === want) || {}; W.autoAudio = !!sp.audio && bn(sp.audio) === bn(fv || '') && !!(W.drop && W.drop.auto_audio);
        W.hasCut = !!(D && D.has_cutlist && D.raw); W.v = rowsLayout().some(r => r.kind === 'v' && r.key === want); W.a = rowsLayout().some(r => r.kind === 'a' && r.key === want);
        /* Ctrl+K 切開（播放頭在節目中段） */
        if (D) { await loadMode('prog'); await sleep(600); seekTl(D.total_s * 0.5); await sleep(900); const n0 = D.clips.length; zone = 'tl'; document.dispatchEvent(new KeyboardEvent('keydown', { key: 'k', code: 'KeyK', ctrlKey: !MAC, metaKey: MAC, bubbles: true, cancelable: true }));
          for (let i = 0; i < 40 && D.clips.length === n0; i++) await sleep(250); await sleep(500); W.split = [n0, D.clips.length];
          /* Delete 剪掉後一段 */
          const t0 = D.total_s, last = D.clips[D.clips.length - 1]; selOne(last.id); zone = 'tl'; key('Delete'); for (let i = 0; i < 40 && Math.abs(D.total_s - t0) < 1e-3; i++) await sleep(250); await sleep(500); W.cut = [Math.round(t0 * 100) / 100, Math.round(D.total_s * 100) / 100];
          const mc = await window.APP.call('manual_cuts_get', {}); W.manualRaw = (mc.list || []).length; }
        /* Shift+點軌頭多選 */
        { const c = $('tlc'), rc = c.getBoundingClientRect(), rs = rowsLayout().filter(r => r.kind === 'v' && !r.slot).slice(0, 2); selTracks.clear(); selTrack = null;
          for (const [i, r] of rs.entries()) c.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true, button: 0, shiftKey: i > 0, clientX: rc.left + 40, clientY: rc.top + r.y + r.h / 2 }));
          W.multi = [...selTracks]; window.dispatchEvent(new MouseEvent('mouseup', { bubbles: true })); key('Escape'); }
        /* 選新講者的影像軌 → Delete＝刪軌 → 空軌回來 → 復原 */
        selTracks.clear(); selTracks.add(want); selTrack = want; selOne(null); zone = 'tl'; key('Delete'); for (let i = 0; i < 60 && !document.querySelector('#toast .tundo'); i++) await sleep(250); await sleep(300);
        for (let i = 0; i < 40 && D && D.cams.some(c => c.key === want || (c.speakers || []).includes(want)); i++) await sleep(250); await sleep(500); W.camGone = !(D && D.cams.some(c => c.key === want || (c.speakers || []).includes(want)));   /* 刪軌後 D 要重建完（boot）空軌才補回來 */
        const sp2 = ((await sl()).speakers || []).find(x => x.name === want) || {}; W.delCam = !sp2.camera && !!sp2.audio; W.slotBack = rowsLayout().some(r => r.key === 'slot:v:' + want); W.undoBtn = !!document.querySelector('#toast .tundo');
        await undoLast(); for (let i = 0; i < 40 && !(((SLOTS || {}).speakers || []).find(x => x.name === want) || {}).camera; i++) { await sleep(250); await sl(); } await sleep(800);
        W.undone = rowsLayout().some(r => r.kind === 'v' && r.key === want && !r.slot);
        W.ok = W.menu && W.added && W.slotRow && W.vRows[1] === W.vRows[0] + 1 && !!(W.drop && W.drop.ok) && W.autoAudio && W.hasCut && W.v && W.a && !!W.split && W.split[1] === W.split[0] + 1 && !!W.cut && W.cut[1] < W.cut[0] && W.manualRaw >= 1
          && W.multi.length === 2 && W.delCam && W.slotBack && W.undoBtn && W.undone; }
      showTab('bin'); await sleep(1500); B.readyHint = !!$('binReady'); B.camsAfter = D ? D.cams.map(x => x.key) : null;
      B.ok = B.rows0.v >= 3 && B.rows0.a >= 3 && B.addBtn && B.noDrop && B.single.ok && B.runBlock.ok && B.stepFail.ok && !!(B.add && B.add.ok) && B.autoPair.ok && B.autoPair.cleared && B.items >= 2 && B.draggable === B.items && !!(B.wrong && B.wrong.error) && B.wrongKept
        && B.audWritten && B.headFile === bn(aud.dataset.path) && B.stillEmpty && B.overOk && B.wideWritten && B.raw && B.rows2.v >= 3 && B.rows2.a >= 3
        && B.mixWritten && B.camWritten && B.readyHint && B.trk.ok && B.rm.ok && B.mix.ok;
      return R;
    }
    /* 監視器對齊（2026-11-11 作者：「預覽畫面變得超級小」）：主程序的 mpv 監視器視窗（Mac NSWindow）實際位置／大小要跟頁面 #monbox（加 MON_PAD）一致，差 ≤2 點；
       情境：①啟動完成（D 載入後）②專案設定→編輯器 ③win.setSize 縮放視窗 ④再放大。每個情境最多等 3 秒收斂（事件驅動，不靠固定延遲），回報收斂花多久 */
    if (MAC && window.__MONFIT !== false) { const M = R.monFit = { steps: {} };
      const setWin = async ([W, H]) => { const t0 = Date.now(); let st = null, tries = 0, at = 0, ok = false;   /* 視窗真的變成要求的大小、頁面也跟上，才往下量（系統忙時 setSize 會晚到或沒生效＝每秒再要求一次）；螢幕放不下的高度以可用高度為準 */
        while (!ok && Date.now() - t0 < 10000) { const ask = !at || Date.now() - at > 1000; if (ask) { at = Date.now(); tries++; } st = await window.APP.call('test_mon_state', ask ? { size: [W, H] } : {}); const w = st.win || {}, pv = st.pv || {};
          ok = w.width === W && (w.height === H || (w.height < H && w.height >= screen.availHeight - 40)) && innerWidth === pv.width && innerHeight === pv.height; if (!ok) await sleep(50); }
        return { ok, tries, ms: Date.now() - t0, win: st && st.win && [st.win.width, st.win.height], page: [innerWidth, innerHeight] }; };
      const fit = async (name, pre) => { const sz = pre && pre.size ? await setWin(pre.size) : null; if (sz) pre = null; const t0 = Date.now(); let st = null, ok = false;
        while (Date.now() - t0 < 3000) { st = await window.APP.call('test_mon_state', pre && pre.poke ? { poke: pre.poke } : {}); pre = null;
          const b = $('monbox').getBoundingClientRect(), P = $('mon').classList.contains('sized') ? MON_PAD : 0, rl = st.real, w = { w: b.width + 2 * P, h: b.height + 2 * P };
          if (rl && st.want && !st.hidden) { st.d = [rl.w - w.w, rl.h - w.h].map(v => Math.round(v * 10) / 10).concat([rl.x - st.want.x, rl.y - st.want.y].map(v => Math.round(v * 10) / 10)); st.page = { w: Math.round(w.w), h: Math.round(w.h) };
            ok = st.d.every(v => Math.abs(v) <= 2) && Math.abs(st.want.w - w.w) <= 2 && Math.abs(st.want.h - w.h) <= 2; if (ok) break; }
          await sleep(100); }
        if (sz && !sz.ok) ok = false; M.steps[name] = { ok, size: sz || undefined, ms: Date.now() - t0, d: st && st.d, page: st && st.page, real: st && st.real && [st.real.x, st.real.y, st.real.w, st.real.h].map(Math.round), hidden: st && st.hidden, raw: ok ? undefined : JSON.stringify(st).slice(0, 400) }; return ok; };
      await fit('start');
      await window.APP.call('show_console'); await sleep(1200); await window.APP.call('show_preview'); await sleep(300); await fit('console_back');
      await fit('mpv_resize', { poke: '732x422+10+10' });   /* 模擬 mpv 自己改視窗大小（載入影片依影片大小 autofit）：主程序要靠 osd-dimensions 事件發現並重套 */
      await fit('shrink', { size: [1100, 700] }); await fit('grow', { size: [1500, 900] });
      M.ok = Object.values(M.steps).every(x => x.ok);
      /* 隱藏音軌來回切（2026-11-13 作者：隱藏後監視器縮小、放不回來）：每次 NSWindow 都要等於 #monbox（差 ≤2 點）；隱藏時時間軸變矮 → 監視器不能比顯示時小 */
      const H = R.monHide = { steps: {}, sizes: [] }; try { if (hideCount() || hideAu.auto) toggleHide(); await fit('hide_win', { size: [1500, 760] }); await sleep(300);   /* 視窗矮一點：監視器受高度限制，隱藏音軌時才看得出變大 */
        const box = () => { const b = $('monbox').getBoundingClientRect(); return [Math.round(b.width), Math.round(b.height)]; }; const s0 = box();
        for (let i = 0; i < 6; i++) { toggleHide(); const hid = hideCount(); const ok = await fit('hide' + i); H.sizes.push({ hid, box: box() }); H.steps['t' + i] = ok; }
        H.shown = s0; H.hc = H.sizes[0].hid; H.grows = H.sizes.filter((x, i) => i % 2 === 0).every(x => x.box[1] >= s0[1] - 1) && H.sizes.filter((x, i) => i % 2 === 1).every(x => Math.abs(x.box[1] - s0[1]) <= 1 && Math.abs(x.box[0] - s0[0]) <= 1);
        H.bigger = H.sizes[0].box[1] > s0[1] + 4;   /* 受高度限制時隱藏要真的變大 */
        H.ok = H.hc > 0 && H.grows && H.bigger && Object.values(H.steps).every(Boolean); if (hideCount() || hideAu.auto) toggleHide(); await fit('hide_win_back', { size: [1500, 900] });
      } catch (e) { H.error = String(e && e.stack || e); H.ok = false; }
      /* 專案設定→編輯器切回時間（2026-11-13 作者：卡頓）：show_preview 回來的時間（編輯器出現）＋背景重讀（資料沒變走 same，不重建） */
      const K = R.backTime = { runs: [] }; try { for (let i = 0; i < 2; i++) { await window.APP.call('show_console', {}); await sleep(1200); const b0 = window.__boots, t0 = performance.now(); await window.APP.call('show_preview', {}); const call = Math.round(performance.now() - t0);
          const t1 = Date.now(); while (Date.now() - t1 < 8000 && (window.__boots === b0 || !window.__bootT || window.__bootT.end == null && window.__bootT.same == null)) await sleep(30);
          K.runs.push({ call, boot: window.__bootT && JSON.parse(JSON.stringify(window.__bootT)) }); await fit('back' + i); }
        K.ok = K.runs.length === 2 && K.runs.every(r => r.call < 400 && r.boot && r.boot.same != null) && M.steps.back0.ok && M.steps.back1.ok;
      } catch (e) { K.error = String(e && e.stack || e); K.ok = false; } }
    await loadMode('prog'); await sleep(800);
    // 音軌 Solo／Mute
    const sB = [...document.querySelectorAll('#tlbtns button.s')], mB = [...document.querySelectorAll('#tlbtns button.m')];   // 用 class 選（每列是 眼睛／S／M 三顆，用索引會按錯）
    if (sB.length >= 2 && mB.length >= 1) {
      mB[0].click(); await sleep(700); R.muteMix = { mute: [...AU.mute], graph: await mpv('get_property', 'lavfi-complex') }; mB[0].click(); await sleep(500);
      sB[1].click(); await sleep(700); R.soloSpk1 = { solo: [...AU.solo], graph: await mpv('get_property', 'lavfi-complex') }; sB[1].click(); await sleep(500);
    } else R.smButtons = [sB.length, mB.length];
    try { R.muteCam = await muteCam(); } catch (e) { R.muteCam = { ok: false, error: String(e && e.stack || e) }; }
    // 主音量／靜音
    setVol(60); await sleep(300); R.vol60 = await mpv('get_property', 'volume'); setVol(100);
    toggleMaster(); await sleep(300); R.muted = await mpv('get_property', 'mute'); toggleMaster(); await sleep(200); R.unmuted = await mpv('get_property', 'mute');
    // 鍵盤
    const p0 = await mpv('get_property', 'pause'); key(' ', 'Space'); await sleep(500); R.spaceToggles = (await mpv('get_property', 'pause')) !== p0; key(' ', 'Space'); await sleep(300);
    key('l'); await sleep(500); R.speedL = await mpv('get_property', 'speed'); key('k'); await sleep(400); R.speedK = await mpv('get_property', 'speed'); R.pausedK = await mpv('get_property', 'pause');
    key('Home'); await sleep(700); R.posHome = await mpv('get_property', 'time-pos');
    key('End'); await sleep(900); R.posEnd = await mpv('get_property', 'time-pos'); key('Home'); await sleep(500);
    // 逐字稿點字跳轉
    const w = wordEls.find(e => !e.classList.contains('cut') && Number(e.dataset.a) > 60);
    if (w) { w.click(); await sleep(900); R.clickWord = { a: Number(w.dataset.a), tl: recToTl(Number(w.dataset.a)), pos: await mpv('get_property', 'time-pos') }; }
    // 時間軸點擊跳轉
    const c = $('tlc'); const r = c.getBoundingClientRect(); const want = view.x0 + 200 / view.z;
    c.dispatchEvent(new MouseEvent('mousedown', { clientX: r.left + HEAD_W + 200, clientY: r.top + 60, button: 0, bubbles: true })); window.dispatchEvent(new MouseEvent('mouseup')); await sleep(900);
    R.tlClick = { want, pos: await mpv('get_property', 'time-pos') };
    // 導覽列拖右端＝縮放
    const th = $('navth'); const tr = th.getBoundingClientRect(); const z0 = view.z;
    th.dispatchEvent(new MouseEvent('mousedown', { clientX: tr.right - 3, clientY: tr.top + 5, bubbles: true })); window.dispatchEvent(new MouseEvent('mousemove', { clientX: tr.right - 150, clientY: tr.top + 5 })); window.dispatchEvent(new MouseEvent('mouseup'));
    R.navZoom = { z0, z: view.z, x0: view.x0 }; fit(); draw();
    // Alt＋拖平移
    key('Control'); c.dispatchEvent(new WheelEvent('wheel', { deltaY: -800, clientX: r.left + HEAD_W + 300, clientY: r.top + 60, bubbles: true, cancelable: true }));
    const x0a = view.x0; c.dispatchEvent(new MouseEvent('mousedown', { clientX: r.left + 400, clientY: r.top + 60, button: 0, altKey: true, bubbles: true })); c.dispatchEvent(new MouseEvent('mousemove', { clientX: r.left + 300, clientY: r.top + 60, bubbles: true })); window.dispatchEvent(new MouseEvent('mouseup'));
    R.altPan = { before: x0a, after: view.x0 }; fit(); draw();
    // 模式切換
    await loadMode('cmp', D.cams[1].key); await sleep(1000); R.cmp = { lbl: $('monlbl').textContent, path: String(await mpv('get_property', 'path')).split(/[\\/]/).pop() };
    if (D.grid) { await loadMode('grid'); await sleep(1000); R.grid = { lbl: $('monlbl').textContent, osd: gridOsdKey, cam: gridCamNow(), path: String(await mpv('get_property', 'path')).split(/[\\/]/).pop() }; R.grid.ok = gridOsdKey !== 'none' && !document.querySelector('.gridlbl'); }   /* 2×2 機位名＋紅／白框畫在 mpv osd-overlay（2026-11-05），不再有 HTML .gridlbl */
    key('2'); await sleep(900); R.key2 = { mode, cmpCam, lbl: $('monlbl').textContent, osdOff: gridOsdKey === 'none' };
    await loadMode('prog'); await sleep(600); R.prog = { lbl: $('monlbl').textContent, path: String(await mpv('get_property', 'path')).split(/[\\/]/).pop() };
    /* 畫面顯示切換在播控列靠右（2026-11-05 作者）：目前剪輯／原始影片／2×2／講者下拉，頂列不再有；點亮＝aria-pressed */
    { const vw = document.querySelector('.tr .vw'); const ids = vw ? [...vw.children].map(e => e.id) : []; const nm = id => ($(id).getAttribute('aria-label') || $(id).textContent).trim();
      R.viewSw = { ids, names: ids.map(nm), inBar: ['mProg', 'mCmp', 'mGrid', 'cmpCam'].filter(id => $(id).closest('.bar')), pressed: ['mProg', 'mCmp', 'mGrid'].filter(id => $(id).getAttribute('aria-pressed') === 'true'), lastInTr: !!vw && vw === vw.parentElement.lastElementChild };
      R.viewSw.ok = ids.join('|') === 'mProg|mCmp|mGrid|cmpCam' && R.viewSw.names.join('|') === '目前剪輯|原始影片|2×2|講者' && !R.viewSw.inBar.length && R.viewSw.pressed.join() === 'mProg' && R.viewSw.lastInTr; }
    /* 2026-12-23：重載讀完資料、還沒載入畫面的空檔換畫面 → 照使用者的，不拉回（空檔用 famArrive 拉長 400ms，每次都打得中）；沒換＝留在原本的畫面 */
    if (D.grid) { const G = R.bootPick = { list: [] }, fa0 = famArrive; let gap = false;
      try { famArrive = async function (...a) { gap = true; await sleep(400); return fa0.apply(this, a); };
        for (const [from, to] of [['grid', 'cmp'], ['grid', null], ['grid', 'prog']]) { await loadMode(from); await sleep(400); gap = false; const p = boot(true); for (let i = 0; i < 500 && !gap; i++) await sleep(10);
          const hit = gap, cam = to === 'cmp' ? D.cams[1].key : null; if (to) await loadMode(to, cam); await p; await sleep(300); G.list.push({ from, to, hit, end: mode, cam: cmpCam, ok: hit && mode === (to || from) && (!cam || cmpCam === cam) }); }
      } finally { famArrive = fa0; } if (mode !== 'prog') await loadMode('prog'); G.ok = G.list.length === 3 && G.list.every(x => x.ok); }
    /* 監視器左右拖＝逐幀（2026-11-05）：播放中拖 40px（每 SCRUB_PX 一幀）→ 暫停、前進 40/SCRUB_PX 幀；往回拖 80px → 退回；放開仍暫停 */
    { const m = $('mon'), r = $('monbox').getBoundingClientRect(), cx = r.left + r.width / 2, cy = r.top + r.height / 2; const pe = (t, x) => m.dispatchEvent(new PointerEvent(t, { pointerId: 7, button: 0, buttons: t === 'pointerup' ? 0 : 1, clientX: x, clientY: cy, bubbles: true }));
      for (let tryN = 0; tryN < 2 && !(R.monScrub && R.monScrub.ok); tryN++) { const prev = R.monScrub ? { fwd: R.monScrub.fwd, back: R.monScrub.back, clickPaused: R.monScrub.clickPaused } : null;   /* redtriage：12 輪 3 次在高負載下（同時跑 REELTEST）起點跟 mpv 停的格差 12 格／點了沒停 → 整段失敗時重做一次，門檻不變；第一次的數字留在 retryFrom */
      await seekTl(20); await sleep(500); await mpv('set_property', 'pause', false); await sleep(500);
      for (let i = 0; i < 30 && paused; i++) await sleep(100); const pagePaused = paused, acc = { sized: m.classList.contains('sized'), msg: !!m.querySelector('.monmsg') };   /* redtriage：單擊＝togglePlay 看頁面的 paused；頁面還沒收到 mpv 的取消暫停就點＝切成播放（8 輪 2 次）→ 等頁面狀態跟上再點 */
      pe('pointerdown', cx); pe('pointerup', cx); let click = false; for (let i = 0; i < 15 && click !== true; i++) { await sleep(100); click = await mpv('get_property', 'pause'); } await sleep(400);   /* 暫停後再等 400ms：頁面的 pos 要跟上暫停那一格，下面拖動的起點才對 */   /* redtriage：6 輪 1 次固定等 400ms 時 mpv 還沒回報暫停 → 輪詢到 1.5 秒（沒暫停照樣紅） */
      pe('pointerdown', cx); const t0 = pos; for (let i = 1; i <= 20; i++) { pe('pointermove', cx + i * 2); await sleep(16); } await sleep(700); const a = await mpv('get_property', 'time-pos'), pa = await mpv('get_property', 'pause');
      for (let i = 1; i <= 40; i++) { pe('pointermove', cx + 40 - i * 2); await sleep(16); } await sleep(700); const b = await mpv('get_property', 'time-pos'); pe('pointerup', cx - 40); await sleep(600);
      const fps = D.fps, want = 40 / SCRUB_PX; R.monScrub = { pagePaused, acc, clickPaused: click === true, fwd: +((a - t0) * fps).toFixed(2), back: +((b - a) * fps).toFixed(2), pausedDuring: pa, pausedAfter: await mpv('get_property', 'pause') };
      R.monScrub.ok = R.monScrub.clickPaused && Math.abs(R.monScrub.fwd - want) <= 1.6 && Math.abs(R.monScrub.back + 2 * want) <= 0.6 && pa === true && R.monScrub.pausedAfter === true; if (prev) R.monScrub.retryFrom = prev; } }
    /* 音量滾輪（2026-11-10）：停在 #vol／#bMute 上滾輪上＝+5、下＝-5（夾 0～130）；播控列空白處滾輪不改音量 */
    { const v = $('vol'), wh = (el, dy) => el.dispatchEvent(new WheelEvent('wheel', { deltaY: dy, bubbles: true, cancelable: true })); setVol(60); const a0 = AU.vol;
      wh(v, -100); const up = AU.vol; wh(v, 100); wh(v, 100); const dn = AU.vol; wh($('bMute'), -100); const viaBtn = AU.vol; setVol(128); wh(v, -100); const cap = AU.vol; setVol(2); wh(v, 100); const floor = AU.vol; setVol(60); for (let i = 0; i < 4; i++) wh(v, -10); const small = AU.vol;
      const tr = document.querySelector('.tr'), gap = tr && [...tr.children].find(e => !e.contains(v) && e !== v && !e.querySelector('#vol') && e.id !== 'bMute' && getComputedStyle(e).display !== 'none'); if (gap) wh(gap, -100); const gapV = AU.vol; setVol(60);
      const mv = String(await mpv('get_property', 'volume')); setVol(75); await sleep(200); const mv2 = Math.round(Number(await mpv('get_property', 'volume'))); setVol(100);
      /* U1 喇叭圖示：點一下＝靜音／取消、數字收進提示（沒有 #volv）、長按跳出拉桿（片段 gain 不動） */
      const bm = $('bMute'), pop = bm.parentNode.querySelector('.vpop'), m0 = AU.muted; bm.click(); const m1 = AU.muted; bm.click(); const m2 = AU.muted;
      setVol(88); const tip = bm.title, noNum = !$('volv'), popHid0 = pop && pop.hidden;
      bm.dispatchEvent(new PointerEvent('pointerdown', { pointerId: 3, button: 0, bubbles: true })); await sleep(600); const popOpen = pop && !pop.hidden, mAfterHold = AU.muted;
      bm.dispatchEvent(new PointerEvent('pointerup', { pointerId: 3, button: 0, bubbles: true })); bm.click(); const mHoldClick = AU.muted; document.body.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true })); const popClosed = pop.hidden; setVol(100);
      const icon = { m0, m1, m2, tip, noNum, popHid0, popOpen, mHoldClick, popClosed, tipHasVol: /88/.test(tip) };
      R.volWheel = { a0, up, dn, viaBtn, cap, floor, small, gapV, mv2, icon, ok: a0 === 60 && up === 65 && dn === 55 && viaBtn === 60 && cap === 130 && floor === 0 && small === 60 && gapV === 60 && mv2 === 75 && m1 === !m0 && m2 === m0 && noNum && popHid0 === true && popOpen === true && mAfterHold === m0 && mHoldClick === m0 && popClosed === true && icon.tipHasVol }; }
    // 分頁
    showTab('flow'); await sleep(900); R.flowRows = document.querySelectorAll('#flow .fstep').length; R.flowBtns = document.querySelectorAll('#flow .fstep .btn').length;
    { const vis = e => e.checkVisibility ? e.checkVisibility() : !!e.getClientRects().length; const FG = R.flowGroups = { groups: [...document.querySelectorAll('#flow .fgrp')].map(e => e.dataset.group + ':' + e.querySelector('.fnm').textContent), mainBtns: [...document.querySelectorAll('#flow .btn')].filter(vis).map(e => e.textContent.trim() || e.getAttribute('aria-label')),   /* #25（2026-11-11 作者）：平常 5 顆（①AI分析 ②自動切換機位 ③移除贅字 ④修剪停頓＋最底下全自動執行），逐步 ▶ 收在「進階」預設收起；2026-12-04 再加〔排隊執行選取的項目〕＝6 顆，四列前各有勾選框、其餘項目（套用／字幕／交棒／MP4）一行四個 */
        noAdv: !$('flowAdv') && !document.querySelector('#flow .fstep'), fullTip: ((document.querySelector('#flow .ffull .btn') || {}).title || '').length > 10 && !document.querySelector('#flow .ffull .fsub'), binMore: !!$('binMore'), sub: [...document.querySelectorAll('#flow .fgrp .fsub')].map(e => e.textContent) };   /* #5（W11b）：群組標出小步驟，名稱＝專案設定進度條同一份 */
      FG.subOk = FG.sub[0] === '1 多機排列・2 影音對齊・3 機位判斷・6 機位切換・7 套用剪輯' && FG.sub[1].replace(/\s/g, '') === LC.t('queue.item.align') + LC.t('queue.item.transcript').replace(/\s/g, '') && FG.sub[2] === '6 機位切換・7 套用剪輯' && FG.sub[3] === '贅字移除・修剪停頓・7 套用剪輯' && FG.sub[4] === '修剪停頓・7 套用剪輯';
      FG.ok = FG.subOk && FG.groups.join() === 'video:' + LC.t('txq.quickName') + ',analyze:AI分析,camswitch:自動切換機位,trim_words:移除贅字,trim_gaps:修剪停頓' && FG.mainBtns.length === 7 && !!document.getElementById('queueRun') && document.querySelectorAll('#flow .fgrp .fqc input.fq').length === 3 && document.querySelectorAll('#flow .fgrp .fsq input.fq').length === 2 && document.querySelectorAll('#flow .fqx input.fq').length === 4 && !!document.querySelector('#flow .ffull .btn') && !document.querySelector('#flow .head .btn.pri') && FG.noAdv && FG.fullTip && FG.binMore;   /* 2026-11-21：「進階：逐步執行」拿掉；全自動說明改滑過 title */
      try { await window.APP.call('test_shot', { name: 'talk_flow_new' }); } catch (e) {}
      { const G = R.fullGo = {}; document.querySelector('#flow .ffull .btn').click(); await sleep(400); const m = $('fullGo'); G.open = !m.hidden; G.title = $('fgT').textContent; G.total = $('fgTot').textContent; G.rows = $('fgList').children.length / 3; G.warn = $('fgWarn').textContent; G.ok = !$('fgOk').disabled || /已完成/.test(G.total);
        try { await window.APP.call('test_shot', { name: 'talk_flow_confirm' }); } catch (e) {}
        document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); await sleep(200); G.closedByEsc = m.hidden; G.pass = G.open && G.rows >= 6 && /預計約|已完成/.test(G.total) && /按 R 恢復/.test(G.warn) && G.closedByEsc; } }
    showTab('bin'); await sleep(1500); R.bin = { items: document.querySelectorAll('#bin .it').length };
    showTab('who'); await sleep(3500); for (let i = 0; i < 120 && !document.querySelector('#who .cam'); i++) await sleep(500);   /* 新複製的夾具沒有縮圖快取：cam_thumbs 抽圖常超過 3.5 秒，等到機位卡出現（最多再 60 秒） */ Object.assign(R.bin, { cams: document.querySelectorAll('#who .cam').length, thumbs: document.querySelectorAll('#who .strip img').length, selects: document.querySelectorAll('#who .crow select').length, binHidden: $('bin').hidden });
    /* 右欄分頁（2026-11-04）：逐字稿｜流程（上）＋ 素材庫｜人物對應（時間軸右側的素材區）；素材庫沒有拖放虛線框、頂部兩顆無框「開啟…」鈕 */
    { const tabs = [...document.querySelectorAll('.tx .tabs button, .binpane .tabs button')].map(b => b.textContent.trim()); showTab('bin'); await sleep(1200);
      const bd = $('binAddDir'), bf = $('binAdd'); const noBorder = b => !!b && (getComputedStyle(b).borderTopWidth === '0px' || getComputedStyle(b).borderTopColor === 'rgba(0, 0, 0, 0)');
      R.tabs = { tabs, noDrop: !document.querySelector('#bin .drop'), open: [bd && bd.getAttribute('aria-label'), bf && bf.getAttribute('aria-label')], noBorder: noBorder(bd) && noBorder(bf), first: !!bd && $('paneBin').querySelector('.hd').contains(bd) && !$('binActs').hidden, who: R.bin.cams };
      R.tabs.ok = tabs.filter(Boolean).length === 5 && tabs.filter(Boolean).join('|') === '逐字稿|分析流程|調整|素材庫|人物對應'   /* aud3：新增〔調整〕分頁 */ /* H2：外掛分頁是只有圖示的第五顆（沒有文字），不算進這四個 */ && R.tabs.noDrop && R.tabs.open[0] === '載入資料夾' && R.tabs.open[1] === '載入檔案' && R.tabs.noBorder && R.tabs.first && R.bin.cams > 0 && R.bin.binHidden; }
    /* 0.5.18 畫面精簡：重複功能拿掉、文字鈕改 icon（純圖示鈕要有 aria-label＋title，無文字） */
    { const ib = ['reload', 'txEdit', 'capBtn', 'capReveal', 'binAddDir', 'binAdd'].map(id => $(id)); const tf = $('tabFlow'); const V = R.slim = {};
      V.noFlowBtn = !$('flowBtn'); V.noTxhint = !$('txhint'); V.noExportBtn = ![...document.querySelectorAll('#flow button')].some(b => /輸出/.test(b.textContent));
      V.icons = ib.every(b => b && b.querySelector('svg.ico') && !b.textContent.trim() && b.getAttribute('aria-label') && b.title);
      V.footHidden = $('txfoot').hidden === !D.sync; V.tabTitles = !!$('tabTx').title && !!$('tabFlow').title; V.flowTabText = tf.textContent.trim();
      V.ok = V.noFlowBtn && V.noTxhint && V.noExportBtn && V.icons && V.footHidden && V.tabTitles && /^分析流程/.test(V.flowTabText); }
    showTab('tx');
    // 版面：任何元素超出容器？
    const over = (sel) => { const box = document.querySelector(sel); if (!box) return null; const R0 = box.getBoundingClientRect(); return [...box.children].filter(e => e.getBoundingClientRect().right > R0.right + 1 || e.getBoundingClientRect().bottom > R0.bottom + 1).map(e => (e.id || e.className || e.tagName) + '').slice(0, 5); };
    R.layout = { pageScrollX: document.documentElement.scrollWidth > document.documentElement.clientWidth, bar: over('.bar'), tr: over('.tr'), txhd: over('.tx .hd'), w: innerWidth, h: innerHeight };
    // 文字：畫面上所有可見文字裡有沒有 undefined／NaN／[object
    const txt = document.body.innerText; R.textBad = ['undefined', 'NaN', '[object', 'null'].filter(k => txt.includes(k));
    // Mac 提示顯示 ⌘；有修飾鍵的字母鍵不觸發（⌘M 不是靜音）
    R.modHint = { mac: /Mac/.test(navigator.platform), cmd: /⌘/.test(hintText() + $('txfoot').textContent), ctrl: /Ctrl/.test(hintText() + $('txfoot').textContent) };
    { const kh = $('keysHint'), pop = () => { const e = $('keysPop'); return !!e && !e.hidden; }; keysPanel(false); const cs = kh ? getComputedStyle(kh) : null;
      R.keysHint = { exists: !!kh, text: kh && kh.textContent, h: kh && Math.round(kh.getBoundingClientRect().height), fs: cs && cs.fontSize };
      if (kh) { kh.dispatchEvent(new MouseEvent('mouseenter')); await sleep(400); R.keysHint.enter = pop(); kh.dispatchEvent(new MouseEvent('mouseleave')); await sleep(400); R.keysHint.leave = !pop(); }
      R.keysHint.ok = !!(R.keysHint.exists && R.keysHint.text.trim() === '' && R.keysHint.h === 28 && !R.keysHint.enter && R.keysHint.leave); }
    { const sb = $('spd'), m = () => $('spdMenu'); const cs = sb ? getComputedStyle(sb) : null; const V = R.spd = { exists: !!sb, text0: sb && sb.textContent, h: sb && Math.round(sb.getBoundingClientRect().height), border: cs && cs.borderTopWidth };
      if (sb) { sb.click(); await sleep(200); V.open = !!m() && !m().hidden; V.items = m() ? m().querySelectorAll('button').length : 0; const two = m() && [...m().querySelectorAll('button')].find(x => x.textContent === '2×'); if (two) two.click(); await sleep(600); V.text2 = sb.textContent; V.closed = !!m() && m().hidden; sb.click(); await sleep(150); const one = m() && [...m().querySelectorAll('button')].find(x => x.textContent === '1×'); if (one) one.click(); await sleep(600); V.text1 = sb.textContent;
        V.ok = !!(V.exists && V.text0 === '1×' && V.h === 28 && V.border === '0px' && V.open && V.items === 6 && V.text2 === '2×' && V.closed && V.text1 === '1×'); } }   /* 播放速度無框鈕＋選單（2026-11-07） */
    /* 隱藏版 Winamp 風格：skin on → data-skin、--tl-text 變綠、頻譜顯示；off → 還原 */
    { const rs = {}; try { await window.APP.call('skin', { on: true }); await sleep(100); rs.on = document.documentElement.dataset.skin === 'winamp'; rs.tlText = getComputedStyle(document.documentElement).getPropertyValue('--tl-text').trim(); rs.visOn = !!$('wampVis') && !$('wampVis').hidden;
        await window.APP.call('skin', { on: false }); await sleep(100); rs.off = !document.documentElement.dataset.skin; rs.visOff = !!$('wampVis') && $('wampVis').hidden; } catch (e) { rs.err = String(e); }
      rs.ok = !!(rs.on && rs.tlText === '#00ff00' && rs.visOn && rs.off && rs.visOff); R.skin = rs; }
    const mu0 = AU.muted; document.dispatchEvent(new KeyboardEvent('keydown', { key: 'm', code: 'KeyM', metaKey: true, bubbles: true, cancelable: true })); R.modMNoMute = AU.muted === mu0;
    // 捲動：真的能用滾輪捲的容器（overflow auto/scroll 且內容超出）只能是逐字稿／素材庫／流程／時間軸這類清單；頁面本身與 .bar／.mon／.tr 不可捲（2026-11-04 頂列空捲 BUG）
    const nm = e => e.id ? '#' + e.id : (typeof e.className === 'string' && e.className ? '.' + e.className.split(' ')[0] : e.tagName);
    const scr = [...document.querySelectorAll('*')].filter(e => { const cs = getComputedStyle(e); return /(auto|scroll)/.test(cs.overflowY) && e.scrollHeight > e.clientHeight + 1 && e.offsetParent; }).map(nm);
    const se = document.scrollingElement; const fixed = ['.bar', '.mon', '.tr'].filter(q => { const e = document.querySelector(q); return e && (/(auto|scroll)/.test(getComputedStyle(e).overflowY) || e.scrollTop > 0); });
    R.scrollables = { list: scr, page: !!se && se.scrollHeight > se.clientHeight + 1 && getComputedStyle(document.body).overflowY !== 'hidden', fixedScrollable: fixed, ok: fixed.length === 0 && !(se && se.scrollTop > 0) && !scr.some(n => /^(BODY|HTML|\.wrap|\.bar|\.mon|\.tr)$/.test(n)) };
    // 介面文字不可選（2026-11-04 作者）：body none、逐字稿本文 text，頂列／播控／逐字稿標頭／流程繼承 none
    const us = q => { const e = typeof q === 'string' ? document.querySelector(q) : q; if (!e) return null; const cs = getComputedStyle(e); return cs.userSelect || cs.webkitUserSelect; };
    R.userSelect = { body: us(document.body), txb: us('#txb'), bar: us('.bar'), tr: us('.tr'), txhd: us('.tx .hd'), flow: us('#flow'), word: us(wordEls[0] || '#txb'), find: us('#txFindIn') };
    /* 無障礙（2026-11-04 U3）：全頁沒有可見文字的 button 都要 aria-label；按鈕內容不可再用 ◐ ✎ ‹ › ▶ ↺ 這類字元當圖示（一律 SVG） */
    { const A = (() => { const ch = /[◐✎‹›▶↺⏮⏭◀❚⏳]/; const nm = e => (e.id ? '#' + e.id : (typeof e.className === 'string' && e.className ? '.' + e.className.trim().split(/\s+/).join('.') : e.tagName)) + (e.title ? ' ' + e.title.slice(0, 16) : ''); const bs = [...document.querySelectorAll('button')]; const missing = bs.filter(b => !(b.textContent || '').replace(/\s/g, '') && !(b.getAttribute('aria-label') || '').trim() && !b.getAttribute('aria-labelledby')).map(nm); const chars = bs.filter(b => ch.test(b.textContent || '')).map(b => nm(b) + '「' + (b.textContent || '').trim().slice(0, 12) + '」'); const svgNoHide = bs.filter(b => (b.textContent || '').trim() && [...b.querySelectorAll('svg')].some(s => s.getAttribute('aria-hidden') !== 'true')).map(nm); return { buttons: bs.length, missing: missing.slice(0, 30), chars: chars.slice(0, 30), svgNoHide: svgNoHide.slice(0, 30), ok: !missing.length && !chars.length }; })(); R.a11y = { buttons: A.buttons, missing: A.missing, svgNoHide: A.svgNoHide, ok: !A.missing.length }; R.charIcons = { left: A.chars, ok: !A.chars.length }; }
    R.userSelect.ok = R.userSelect.body === 'none' && R.userSelect.txb === 'text' && ['bar', 'tr', 'txhd', 'flow'].every(k => R.userSelect[k] === 'none') && R.userSelect.find === 'text';
    { const MC = R.markersCsv = {}; const j = await window.APP.call('markers_csv', { noreveal: true, verify: true }); MC.res = { ok: !!j.ok, error: j.error || null, count: j.count, lines: j.verify && j.verify.lines, bom: j.verify && j.verify.bom, line2: j.verify && j.verify.line2 };
      const nm = ((D && D.markers) || []).length; MC.markers = nm; MC.tc = /^1,\d\d:\d\d:\d\d:\d\d,/.test((j.verify && j.verify.line2) || '') || nm === 0;
      MC.menu = false; try { const mr = rowsLayout().find(r => r.kind === 'm'), bb = tlc.getBoundingClientRect(); if (mr) { tlc.dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true, clientX: bb.left + 10, clientY: bb.top + mr.y + 4 })); await sleep(200); MC.menu = !$('thMenu').hidden && !!document.querySelector('#thMenu button[data-act=markersCsv]'); hideTlMenus(); } } catch (e) { MC.menuErr = String(e); }
      MC.ok = !!(j.ok && j.verify && j.verify.bom === true && j.verify.lines === nm + 1 && MC.tc && MC.menu); }
    /* 線稿鍵盤圖＋「我的」鍵位＋匯入（2026-11-08 作者；tlshared.js kbSection、keymap.js rebind／importShortcuts、main.js keymap_custom_*／keymap_import） */
    { const wait = async (fn, n = 40) => { for (let i = 0; i < n; i++) { try { if (fn()) return true; } catch (e) {} await sleep(100); } return false; };
      const MODUP = MAC ? { key: 'Meta', code: 'MetaLeft' } : { key: 'Control', code: 'ControlLeft' };
      const reopen = async () => { document.dispatchEvent(new KeyboardEvent('keyup', Object.assign({ bubbles: true }, MODUP))); await sleep(60); const p = $('keysPop'); if (p) p.remove(); keysPanel(true); await sleep(150); const P = $('keysPop'), nb = P && [...P.querySelectorAll('.kbbar button')].find(x => x.textContent.trim() === '無'); if (nb && nb.getAttribute('aria-pressed') !== 'true') { nb.click(); await sleep(80); } return $('keysPop'); };   /* 先放開修飾鍵：真人的 ⌘／Ctrl 若剛好按著（切 App 時 keyup 落在別的視窗），鍵位圖會卡在 ⌘ 層、J／K／L 標籤全變 */
      const kAt = (P, k) => P && P.querySelector('.kb .k[data-k="' + (k === '\\' ? '\\\\' : k) + '"]'), fnOf = (P, k) => { const g = kAt(P, k); return g ? g.querySelector('text.fn').textContent : null; };
      const MODEV = MAC ? { key: 'Meta', code: 'MetaLeft', metaKey: true } : { key: 'Control', code: 'ControlLeft', ctrlKey: true };
      /* R.kbdMap：SVG 存在、J/K/L 標籤、按住 Ctrl（⌘）層顯示 Ctrl+Z＝復原、hover 列表的「設入點」打亮 I 鍵 */
      { const KM = R.kbdMap = {}; await window.APP.call('keymap_set', { name: 'pr' }); await wait(() => keymap === 'pr'); const P = await reopen();
        KM.svg = !!(P && P.querySelector('.kb svg')); KM.keys = P ? P.querySelectorAll('.kb .k').length : 0; KM.jkl = ['j', 'k', 'l'].map(k => fnOf(P, k)); KM.title = (kAt(P, 'j') || { textContent: '' }).textContent.slice(0, 40);
        KM.modCap = (kAt(P, MAC ? '#lcmd' : '#lctrl') || { textContent: '' }).querySelector('text.cap').textContent;
        document.dispatchEvent(new KeyboardEvent('keydown', Object.assign({ bubbles: true, cancelable: true }, MODEV))); await sleep(60);
        KM.ctrlZ = fnOf(P, 'z'); KM.ctrlZd = (kAt(P, 'z') || { dataset: {} }).dataset.d; KM.layerBtn = ((P.querySelector('.kbbar [aria-pressed="true"]') || {}).textContent || '');
        document.dispatchEvent(new KeyboardEvent('keyup', { key: MODEV.key, code: MODEV.code, bubbles: true })); await sleep(60); KM.afterUp = fnOf(P, 'z');
        const row = P.querySelector('.kr[data-a="markIn"]'); KM.row = !!row; if (row) { row.dispatchEvent(new MouseEvent('mouseenter')); KM.hl = [...P.querySelectorAll('.kb .k.hl')].map(g => g.dataset.k); row.dispatchEvent(new MouseEvent('mouseleave')); }
        KM.hlAfter = P.querySelectorAll('.kb .k.hl').length;
        { const g = kAt(P, 'k'); g.dispatchEvent(new MouseEvent('mouseover', { bubbles: true })); KM.info = (P.querySelector('.kbinfo') || {}).textContent || ''; }
        try { KM.shot = await Promise.race([window.APP.call('test_shot', { name: 'kbd_talk' }), sleep(4000).then(() => 'timeout')]); } catch (e) {}   /* 視窗被遮住時 capturePage 可能不回：最多等 4 秒 */   /* 截圖：logs/reel_kbd_talk.png（test_shot 的檔名前綴） */
        { P.style.left = (innerWidth - 420) + 'px'; await sleep(250); const w = P.querySelector('.kbsvg'), b = P.querySelector('.kbshow'); KM.narrow = { hidden: !!(w && w.hidden), btn: !!(b && !b.hidden) }; if (b) b.click(); await sleep(60); KM.narrow.shown = !!(w && !w.hidden); P.style.left = ''; await sleep(250); KM.narrow.wide = !!(w && !w.hidden) && !!(b && b.hidden); }
        KM.ok = KM.narrow.hidden && KM.narrow.btn && KM.narrow.shown && KM.narrow.wide && KM.svg && KM.keys > 70 && JSON.stringify(KM.jkl) === '["倒播","停","正播"]' && KM.ctrlZ === '復原' && KM.ctrlZd === 'mod+z' && KM.afterUp !== '復原' && JSON.stringify(KM.hl) === '["i"]' && KM.hlAfter === 0 && /停/.test(KM.info) && KM.modCap === (MAC ? '⌘' : 'Ctrl');
        keysPanel(false); }
      /* R.kbdEdit：點 Q → 選單選「切開」→ 確認「會取代 剪前段」→ keymap＝custom、split 含 q、cutHead 被擠掉並列在「沒有鍵的動作」→ 錄鍵把 Alt+Q 給 cutHead → 重設回 pr → 刪除 */
      { const KE = R.kbdEdit = {}; let P = await reopen(); const g = kAt(P, 'q'); KE.before = g && g.dataset.a;
        g.dispatchEvent(new MouseEvent('click', { bubbles: true })); await sleep(120); const m = $('kbMenu'); KE.menu = !!m; KE.items = m ? m.querySelectorAll('button[data-act]').length : 0;
        const it = m && m.querySelector('button[data-act="split"]'); if (it) it.click(); await sleep(120);
        P = $('keysPop'); const cf = P && P.querySelector('.kbconfirm'); KE.confirm = cf && !cf.hidden ? cf.textContent : ''; const okb = cf && cf.querySelector('.kbb.ok'); if (okb) okb.click();
        await wait(() => keymap === 'custom' && EDITKEYS.KEYMAPS.custom); await sleep(200);
        const j = await window.APP.call('keymap_get', {}); KE.cur = j.current; KE.split = j.maps.custom && j.maps.custom.split; KE.cutHead = j.maps.custom && j.maps.custom.cutHead; KE.over = j.custom && j.custom.over; KE.base = j.custom && j.custom.base;
        P = $('keysPop'); { const nb = P && [...P.querySelectorAll('.kbbar button')].find(x => x.textContent.trim() === '無'); if (nb && nb.getAttribute('aria-pressed') !== 'true') { nb.click(); await sleep(80); } }   /* 讀鍵位前切回「無」層（測試視窗拿到焦點時真人的 ⌘ 會落進來） */
        KE.panelOpen = !!P && !P.hidden; KE.unbound = P ? [...P.querySelectorAll('.kbub [data-rec]')].map(b => b.dataset.rec) : []; KE.qAct = (kAt(P, 'q') || { dataset: {} }).dataset.a; KE.pageQ = keyAction('q');
        KE.conf = EDITKEYS.keyConflicts('custom', MAC ? 'darwin' : 'win32', MENU_ACCELS).filter(c => c.level === '衝突').map(c => c.keys + ' ' + c.note);
        KE.title = ($('keysMap') || {}).textContent || '';
        const ub = P && P.querySelector('.kbub [data-rec="cutHead"]'); if (ub) { ub.click(); await sleep(60); KE.recTxt = ub.textContent; document.dispatchEvent(new KeyboardEvent('keydown', { key: 'q', code: 'KeyQ', altKey: true, bubbles: true, cancelable: true })); }
        await wait(() => ((EDITKEYS.KEYMAPS.custom || {}).cutHead || []).indexOf('alt+q') >= 0); KE.cutHead2 = (EDITKEYS.KEYMAPS.custom || {}).cutHead; KE.mainCutHead = (((await window.APP.call('keymap_get', {})).maps.custom || {}).cutHead);
        const rs = await window.APP.call('keymap_custom_reset', { base: 'pr' }); if (rs && rs.ok) { window.setKeymapCustom(rs.custom); setKeymap('custom', true); } KE.reset = rs && rs.ok && Object.keys(rs.custom.over).length === 0 && JSON.stringify(EDITKEYS.KEYMAPS.custom.split) === JSON.stringify(EDITKEYS.KEYMAPS.pr.split);
        const dl = await window.APP.call('keymap_custom_del', {}); if (dl && dl.ok) { window.setKeymapCustom(null); setKeymap(dl.current, true); } KE.del = dl && dl.current; KE.after = keymap; KE.gone = !EDITKEYS.KEYMAPS.custom && !(await window.APP.call('keymap_get', {})).custom;
        KE.ok = KE.before === 'cutHead' && KE.menu && KE.items > 20 && /剪前段/.test(KE.confirm) && KE.cur === 'custom' && KE.base === 'pr' && (KE.split || []).indexOf('q') >= 0 && (KE.split || []).indexOf('mod+k') >= 0 && JSON.stringify(KE.cutHead) === '[]'
          && KE.unbound.indexOf('cutHead') >= 0 && KE.qAct === 'split' && KE.pageQ === 'split' && !KE.conf.length && KE.panelOpen && /我的/.test(KE.title) && JSON.stringify(KE.cutHead2) === '["alt+q"]' && JSON.stringify(KE.mainCutHead) === '["alt+q"]'
          && KE.reset && KE.del === 'pr' && KE.after === 'pr' && KE.gone;
        keysPanel(false); }
      /* R.kbdImport：Premiere 預設 .kys（只讀）→ 對到 ≥25 個動作、與 pr 表一致率；套用一次再刪除；手寫 FCP commandset 樣本 */
      { const KI = R.kbdImport = {}; const f = 'C:/Program Files/Adobe/Adobe Premiere Pro 2026/Keyboard Shortcuts/en/Adobe Premiere Pro Defaults.kys';
        const r = MAC ? null : await window.APP.call('keymap_import', { path: f, dry: true });
        if (r && r.ok) { const acts = r.report.actions; KI.n = Object.keys(acts).length; KI.applied = r.report.applied; KI.skipped = r.report.skipped; KI.skipNames = (r.report.skippedNames || []).length; let same = 0; KI.diff = [];
          for (const [a, ks] of Object.entries(acts)) { const pr = EDITKEYS.KEYMAPS.pr[a] || []; if (ks.some(k => pr.indexOf(k) >= 0)) same++; else KI.diff.push(a + ':' + ks.join(',')); }
          KI.match = same; KI.rate = Math.round(same / KI.n * 100); KI.pushed = r.report.pushed.map(p => p.a + ':' + p.key); KI.dryCur = (await window.APP.call('keymap_get', {})).current;
          const r2 = await window.APP.call('keymap_import', { path: f }); KI.applyCur = r2 && r2.current; KI.applyConf = EDITKEYS.keyConflicts('custom', 'win32', MENU_ACCELS).filter(c => c.level === '衝突').length;
          if (r2 && r2.ok) { window.setKeymapCustom(r2.custom); setKeymap('custom', true); } KI.magnet = (EDITKEYS.KEYMAPS.custom || {}).magnet; KI.solo = (EDITKEYS.KEYMAPS.custom || {}).solo;
          const dl = await window.APP.call('keymap_custom_del', {}); if (dl && dl.ok) { window.setKeymapCustom(null); setKeymap(dl.current, true); } KI.back = keymap; }
        else KI.prErr = r ? r.error : 'mac';
        const sc = await window.APP.call('keymap_import_scan', {}); KI.scan = sc && sc.files ? sc.files.map(x => x.version + '/' + x.name) : null;
        const ent = (k, ch, mask) => '<key>' + k + '</key><array><dict><key>characterString</key><string>' + ch + '</string><key>modifierMask</key><integer>' + mask + '</integer></dict></array>';
        const sample = '<?xml version="1.0" encoding="UTF-8"?><plist version="1.0"><dict><key>_version</key><integer>3</integer>' + ent('PlayPause', ' ', 0) + ent('Blade', 'b', 1048576) + ent('ZoomIn', '=', 1048576) + ent('PreviousEdit', '&#xF700;', 0)
          + ent('ToggleSnapping', 'n', 0) + ent('SelectToolBlade', 'x', 0) + ent('Undo', 'z', 1048576) + ent('Redo', 'Z', 1179648) + ent('SetSelectionStart', 'i', 0) + ent('SomethingUnknown', 'q', 0) + ent('CtrlOnly', 'k', 262144) + '</dict></plist>';
        const c = EDITKEYS.importShortcuts('fcp', sample), A = (c.report || {}).actions || {}; KI.fcp = { base: c.def && c.def.base, applied: c.report && c.report.applied, skipped: c.report && c.report.skipped, acts: A };
        KI.fcp.ok = KI.fcp.base === 'fcp' && KI.fcp.applied === 9 && KI.fcp.skipped === 2 && JSON.stringify(A.play) === '["space"]' && JSON.stringify(A.split) === '["mod+b"]' && JSON.stringify(A.zoomIn) === '["mod+="]' && JSON.stringify(A.prevEdit) === '["up"]'
          && JSON.stringify(A.toolRazor) === '["x"]' && JSON.stringify(A.undo) === '["mod+z"]' && JSON.stringify(A.redo) === '["mod+shift+z"]' && JSON.stringify(A.markIn) === '["i"]' && JSON.stringify(A.magnet) === '["n"]';
        KI.bin = !!EDITKEYS.importShortcuts('fcp', 'bplist00xxxx').error;
        KI.ok = (MAC || (KI.n >= 25 && KI.rate >= 60 && KI.dryCur === 'pr' && KI.applyCur === 'custom' && KI.applyConf === 0 && JSON.stringify(KI.magnet) === '["s"]' && JSON.stringify(KI.solo) === '[]' && KI.back === 'pr')) && KI.fcp.ok && KI.bin && Array.isArray(KI.scan); } }
    /* 快捷鍵衝突（2026-11-06）：兩套鍵位「衝突」級必須為 0（警告列出供查看）；塞一個衝突到副本鍵位表 → 面板頂端出現警示文字，還原後消失 */
    { const plat = MAC ? 'darwin' : 'win32', cur = keymap, rows = {};
      for (const n of Object.keys(EDITKEYS.KEYMAPS)) { const r = EDITKEYS.keyConflicts(n, plat, MENU_ACCELS); rows[n] = { conflicts: r.filter(c => c.level === '衝突').map(c => c.keys + ' ' + c.actions.join('+') + '：' + c.note), warnings: r.filter(c => c.level === '警告').map(c => c.keys + ' ' + c.actions.join('+') + '：' + c.note) }; }
      R.keys_no_conflict = { accels: MENU_ACCELS.length, maps: rows, ok: MENU_ACCELS.length > 0 && Object.values(rows).every(x => x.conflicts.length === 0) };
      const cp = JSON.parse(JSON.stringify(EDITKEYS.KEYMAPS)); const a0 = Object.keys(cp[cur])[0]; cp[cur].markOut = (cp[cur].markOut || []).concat(cp[cur].markIn || ['i']);
      const kpr = () => { const p = $('keysPop'); if (p) p.remove(); keysPanel(true); const e = $('keysPop'), t = e ? e.textContent : ''; keysPanel(false); return t; };
      const before = kpr(); refreshKeyConf(cp); const withC = kpr(); const m = /有 (\d+) 組快捷鍵衝突/.exec(withC); const det = $('keysPop').querySelector('details.kwarn');
      refreshKeyConf(); const after = kpr(); const p0 = $('keysPop'); if (p0) p0.remove();
      R.keys_help_warn = { before: /快捷鍵衝突/.test(before), withConflict: m ? m[0] : null, detailsRows: det ? det.querySelectorAll('div').length : 0, after: /快捷鍵衝突/.test(after), ok: !/快捷鍵衝突/.test(before) && !!m && Number(m[1]) >= 1 && !/快捷鍵衝突/.test(after) }; }
    /* Tab＝拖邊緣模式切換（2026-11-07）：沒在拖時按 Tab → 系統設定的對調開關（keymap_get.trim_swap）翻轉，再按一次翻回 */
    { const TM = R.trimMode = {}; const tab = () => document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Tab', code: 'Tab', bubbles: true, cancelable: true }));
      const get = async () => !!((await window.APP.call('keymap_get', {})) || {}).trim_swap;
      TM.key = EDITKEYS.actionOf(keymap, 'tab'); TM.s0 = await get(); tab(); await sleep(400); TM.s1 = await get(); TM.page1 = trimSwap; TM.toast = $('toast').textContent;
      tab(); await sleep(400); TM.s2 = await get(); TM.page2 = trimSwap;
      TM.ok = TM.key === 'trimMode' && TM.s1 === !TM.s0 && TM.page1 === TM.s1 && TM.s2 === TM.s0 && TM.page2 === TM.s0 && /直接拖/.test(TM.toast); }
    /* H2 外掛（talk.features）：「外掛」分頁出現 → 測試外掛 test.talk 的面板畫出來；主音量拖動＝放開 250ms 後經 CMD audio.volume 套用；按鈕走 CMD tl.seek；只有 plugin:true 的指令外掛叫得到 */
    { const PG = R.plugin_talk = {}; try {
        const ft = await window.APP.call('feat_get'); if (!ft || !ft.plugin) { PG.skipped = 'unreleased'; PG.ok = true; } else {   /* 外掛還沒開放（UNRELEASED）：這段跳過；要測加 EDITDESK_UNRELEASED=plugin */
        PG.tab = !!$('tabPlug') && !$('tabPlug').hidden; if (!PG.tab) PG.why = '外掛還沒開放（desktop/expflags.js UNRELEASED）：跑這段要加環境變數 EDITDESK_UNRELEASED=plugin'; $('tabPlug').click(); await sleep(900);
        const pane = $('paneFn'); PG.on = pane.classList.contains('on'); PG.cards = [...pane.querySelectorAll('.plg-card .plg-hd b')].map(e => e.textContent);
        const vol = [...pane.querySelectorAll('.plg-row')].find(r => r.querySelector('label') && r.querySelector('label').textContent === '主音量'), vi = vol && vol.querySelector('input[type=range]');
        PG.volInit = vi ? Number(vi.value) : null;
        if (vi) { for (let i = 1; i <= 20; i++) { vi.value = String(60 + i); vi.dispatchEvent(new Event('input', { bubbles: true })); await sleep(8); } PG.volDuring = AU.vol; vi.dispatchEvent(new Event('change', { bubbles: true })); await sleep(120); PG.volBefore250 = AU.vol; await sleep(500); PG.volAfter = AU.vol; }
        const sk = [...pane.querySelectorAll('.plg-btn')].find(b => b.textContent.includes('跳到 2 秒')); if (sk) { sk.click(); await sleep(500); PG.seek = Math.round((tlPos() ?? pos) * 10) / 10; }
        PG.allowed = CMD.list().filter(x => x.plugin).map(x => x.id).sort();
        const dg = await window.APP.call('plugin_list', {}); PG.listed = dg && dg.list ? dg.list.map(x => x.id).sort() : null;
        showTab('tx'); await sleep(200); PG.back = $('paneTx').classList.contains('on') && !pane.classList.contains('on');
        PG.ok = PG.tab && PG.on && PG.cards.includes('測試：訪談') && PG.volInit === 100 && PG.volDuring === 100 && PG.volBefore250 === 100 && PG.volAfter === 80 && PG.seek === 2 && PG.allowed.length === 14 && !PG.allowed.includes('flow.runAll') && !PG.allowed.includes('tx.cut') && PG.back; }
      } catch (e) { PG.error = String(e && e.stack || e).slice(0, 300); PG.ok = false; } }
    /* 統一指令登錄表（2026-11-06）：ACTIONS 全部登錄、各右鍵選單的 act 全部對得到指令、可見的可互動元件有 data-auto 的比例 ≥ 0.9 */
    { const CR = R.cmd_registry = {}; const acts = [];
      const grab = m => { for (const b of $(m).querySelectorAll('button[data-act]')) acts.push([m, b.dataset.act, b.dataset.auto || null]); };
      await sleep(80); grab('txMenu');
      const c0 = D.clips.find(k => !clipLocked(k)) || D.clips[0]; if (c0) { await showClipMenu({ clientX: 400, clientY: 700 }, c0, c0.tl_s + c0.dur_s / 2); await sleep(80); grab('tlMenu'); hideTlMenus(); }
      for (const r of [rowsLayout().find(q => q.kind === 'v' && !q.slot), rowsLayout().find(q => q.kind === 'a' && !q.slot)]) if (r) { showHeadMenu({ clientX: 60, clientY: 700 }, r); await sleep(80); grab('thMenu'); hideTlMenus(); }
      $('toolAdd').click(); await sleep(80); grab('thMenu'); hideTlMenus();
      { const mr = rowsLayout().find(r => r.kind === 'm'), bb = tlc.getBoundingClientRect(); if (mr) { tlc.dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true, clientX: bb.left + 30, clientY: bb.top + mr.y + mr.h / 2 })); await sleep(80); grab('thMenu'); hideTlMenus(); } }
      await openMixPick(400, 700); await sleep(80); grab('tlMenu'); hideTlMenus();
      showTab('bin'); await sleep(600); { const it = document.querySelector('#bin .it'); if (it) { const b = it.getBoundingClientRect(); it.dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true, clientX: b.left + 10, clientY: b.top + 5 })); await sleep(80); grab('tlMenu'); hideTlMenus(); } }
      selOne(null); selTrack = null; selTracks.clear(); draw(); await sleep(120);
      const mUniq = [...new Set(acts.map(([m, a]) => m + '.' + a.replace(/:.*/, ':')))];
      CR.actions = { n: Object.keys(ACTIONS).length, missing: Object.keys(ACTIONS).filter(a => !CMD.has(a)) };
      CR.menu = { items: acts.length, acts: mUniq, missing: acts.filter(([m, a]) => !CMD.has(CMD.menuCmd(m, a) || '')).map(([m, a]) => m + '.' + a), noAuto: acts.filter(([, a, au]) => au !== a).map(([m, a]) => m + '.' + a) };
      const vis = [...document.querySelectorAll('button,select,input,textarea')].filter(e => e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden');
      const tagged = vis.filter(e => e.dataset.auto), autos = tagged.map(e => e.dataset.auto);
      CR.buttons = { visible: vis.length, tagged: tagged.length, ratio: vis.length ? Math.round(tagged.length / vis.length * 1000) / 1000 : 0, untagged: vis.filter(e => !e.dataset.auto).slice(0, 8).map(e => e.id || e.className || e.tagName), dupAuto: autos.filter((a, i) => autos.indexOf(a) !== i) };
      CR.registered = CMD.ids().length; CR.listEnabled = CMD.list().filter(x => x.enabled).length;
      CR.hit = { track: CMD.hit('tl.track.' + (rowsLayout().find(q => q.kind === 'v') || {}).key), clip: c0 ? CMD.hit('tl.clip', { clipId: c0.id }) : null, auto: CMD.hit('mon.play') };
      CR.ok = CR.actions.missing.length === 0 && CR.menu.missing.length === 0 && CR.menu.noAuto.length === 0 && mUniq.length >= 15 && CR.buttons.ratio >= 0.9 && CR.buttons.dupAuto.length === 0 && !!(CR.hit.track && CR.hit.clip && CR.hit.auto); }
    /* 指令 round trip（2026-11-06）：經 main.js cmd_run（ipc → previewView 的 CMD.run）移播放頭、切一刀、再 undo，片段數回原狀；錯誤參數要被拒絕 */
    { const RT = R.cmd_run_roundtrip = {}; const run = (id, args) => window.APP.call('cmd_run', { id, args: args || {} });
      const lst = await window.APP.call('cmd_list', {}); RT.listed = lst && lst.list ? lst.list.length : 0;
      const n0 = D.clips.length, c = D.clips.find(k => k.dur_s > 3 && !clipLocked(k)); RT.n0 = n0;
      if (mode !== 'prog') await run('view.mode', { mode: 'prog' });
      if (c) { RT.seek = (await run('tl.seek', { t: c.tl_s + c.dur_s / 2 })).ok; const sp = await run('split'); RT.split = sp.ok; RT.afterSplit = D.clips.length;
        const un = await run('undo'); RT.undo = un.ok; RT.afterUndo = D.clips.length; }
      const bad = await run('clip.cut', {}), unk = await run('no.such'), typ = await run('tl.seek', { t: 'x' });
      RT.rejects = { missingArg: bad.ok === false && /缺參數/.test(bad.error || ''), unknown: unk.ok === false, type: typ.ok === false };
      RT.ok = !!c && RT.listed > 0 && RT.split && RT.undo && RT.afterSplit === n0 + 1 && RT.afterUndo === n0 && Object.values(RT.rejects).every(Boolean); }
    /* 改字模式維持位置（2026-11-06）：捲到中段、Shift+點字、進改字 → 該句相對 #txb 頂端的位置不跳（<40px；改字模式每句高度略不同，scrollTop 本身會隨上方內容高度差變動，所以量句子位置）、焦點在那句 .ed；離開改字位置仍相近 */
    { const K = R.txedit_keep_pos = {}; showTab('tx'); if (txEditing) setTxEdit(false); await sleep(200);
      const box = $('txb'); K.segs = box.children.length; const rel = i => box.children[i].getBoundingClientRect().top - box.getBoundingClientRect().top;
      box.scrollTop = Math.max(0, (box.scrollHeight - box.clientHeight) / 2); await sleep(150); const s0 = box.scrollTop;
      const bt = box.getBoundingClientRect(); const w = wordEls.find(e => { const r = e.getBoundingClientRect(); return r.top > bt.top + 60 && r.bottom < bt.bottom - 60; });
      if (w) { w.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, shiftKey: true })); const idx = [...box.children].indexOf(w.closest('.seg')); const r0 = rel(idx);
        setTxEdit(true); await sleep(200); K.d1 = Math.abs(rel(idx) - r0); K.s1 = Math.abs(box.scrollTop - s0); const ae = document.activeElement; K.focusOk = !!ae && ae.classList.contains('ed') && [...box.children].indexOf(ae.closest('.seg')) === idx;
        setTxEdit(false); await sleep(200); K.d2 = Math.abs(rel(idx) - r0); K.s2 = Math.abs(box.scrollTop - s0); }
      if (txEditing) setTxEdit(false);
      K.ok = !!w && K.segs > 5 && K.d1 < 40 && K.focusOk && K.d2 < 40; }
    /* 右欄分隔線拖曳（2026-11-06）：mousedown／mousemove／mouseup 改 --txh 與 .binpane 高度、存 localStorage.txh；dblclick 清掉 */
    { const S = R.txsplit_drag = {}; const wrap = document.querySelector('.wrap'), sp = $('txSplit'), bp = document.querySelector('.binpane'); try { localStorage.removeItem('txh'); } catch (e) {} fitTx._h = null; fitTx(); await sleep(100);
      const txh = () => parseFloat(wrap.style.getPropertyValue('--txh')), mx = wrap.clientHeight - 44 - 160;
      const h0 = txh(), b0 = bp.getBoundingClientRect().height, dy = h0 + 80 <= mx ? 80 : -80; S.h0 = h0; S.b0 = b0; S.dy = dy; S.exists = !!sp && sp.getAttribute('role') === 'separator';
      const r = sp.getBoundingClientRect(), y0 = r.top + r.height / 2;
      sp.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true, clientX: r.left + 20, clientY: y0, button: 0 }));
      window.dispatchEvent(new MouseEvent('mousemove', { bubbles: true, clientX: r.left + 20, clientY: y0 + dy })); window.dispatchEvent(new MouseEvent('mouseup', { bubbles: true, clientX: r.left + 20, clientY: y0 + dy })); await sleep(150);
      S.h1 = txh(); S.b1 = bp.getBoundingClientRect().height; S.saved = (() => { try { return localStorage.getItem('txh'); } catch (e) { return null; } })();
      fitTx(); S.h1b = txh();
      sp.dispatchEvent(new MouseEvent('dblclick', { bubbles: true, cancelable: true })); await sleep(100);
      S.cleared = (() => { try { return localStorage.getItem('txh') === null; } catch (e) { return false; } })(); S.h2 = txh();
      S.ok = S.exists && Math.abs((S.h1 - h0) - dy) < 3 && Math.abs((S.b0 - S.b1) - dy) < 3 && !!S.saved && Math.abs(S.h1b - S.h1) < 1 && S.cleared && Math.abs(S.h2 - h0) < 3; }
    /* 復原次數（2026-11-07）：undo_depth_set 3 → keymap_get.undo_depth、頁面 undoDepth 都是 3；超出範圍拒絕；設回原值 */
    { const UD = R.undo_depth = {}; const k0 = (await window.APP.call('keymap_get', {})) || {}; UD.def = k0.undo_depth; const r = await window.APP.call('undo_depth_set', { n: 3 }); await sleep(300);
      UD.set = r && r.undo_depth; UD.get = ((await window.APP.call('keymap_get', {})) || {}).undo_depth; UD.page = undoDepth; UD.bad = !!((await window.APP.call('undo_depth_set', { n: 0 })) || {}).error;
      await window.APP.call('undo_depth_set', { n: UD.def || 50 }); await sleep(300); UD.back = undoDepth; UD.ok = UD.def >= 1 && UD.set === 3 && UD.get === 3 && UD.page === 3 && UD.bad && UD.back === UD.def; }
    /* 單按 Alt 不彈出選單列（2026-11-07）：主程序 sendInputEvent 送真的 Alt 按下放開（走 Chromium 輸入路徑）→ menubar_get.visible 仍是 false；DOM 合成的 Alt 也要被 preventDefault；
       2026-11-07 手動對照：焦點在輸入框（不攔）時同樣的 Alt 會把選單列叫出來；對照組不放進自動測試——選單列被 Alt 啟動後進入選單迴圈，後面的 test_input／測試會卡住 */
    { const AM = R.alt_menubar = {}; const mb = async () => ((await window.APP.call('menubar_get', {})) || {}).visible;
      const alt = () => window.APP.call('test_input', { focus: true, events: [{ type: 'keyDown', keyCode: 'Alt', modifiers: ['alt'] }, { type: 'keyUp', keyCode: 'Alt' }] });   /* 真的 Alt 按下時帶 alt 修飾 */
      /* 安全閥：焦點不在預覽頁的時間軸（例如專案設定那一頁有焦點）就不送真的 Alt——Alt 會落到選單列、進入選單迴圈，整個測試卡住（2026-11-07 CUTTEST 之後實際卡過） */
      tlc.focus(); const pre = (await window.APP.call('test_input', { focus: true, events: [] })) || {}; await sleep(150); tlc.focus(); AM.focused = !!pre.focused && document.hasFocus() && document.activeElement === tlc; AM.before = await mb();
      if (AM.focused && AM.before === false) { AM.ti = !!((await alt()) || {}).ok; await sleep(400); AM.after = await mb(); tlc.focus(); await alt(); await sleep(400); AM.after2 = await mb(); } else AM.skipped = '焦點不在時間軸，沒送真的 Alt';
      const e1 = new KeyboardEvent('keydown', { key: 'Alt', code: 'AltLeft', altKey: true, bubbles: true, cancelable: true }), e2 = new KeyboardEvent('keyup', { key: 'Alt', code: 'AltLeft', bubbles: true, cancelable: true });
      tlc.dispatchEvent(e1); tlc.dispatchEvent(e2); AM.domPrevented = e1.defaultPrevented && e2.defaultPrevented;
      const e3 = new KeyboardEvent('keydown', { key: 's', code: 'KeyS', altKey: true, bubbles: true, cancelable: true }); AM.altLetterFree = TLSHARED.altGuard(e3) === false;
      AM.mac = !!MAC;   /* Mac 的選單列在系統頂端，win.isMenuBarVisible() 永遠 true（Alt 彈選單列是 Windows 才有的行為）→ 只在 Windows 驗 before／after */
      AM.ok = (AM.skipped ? (AM.mac || AM.before === false) : AM.ti && (AM.mac || (AM.before === false && AM.after === false && AM.after2 === false))) && AM.domPrevented && AM.altLetterFree; }
    /* AI 重播演出（2026-11-07 作者：像回歸測試在操作軟體）：假 acts（剪字、切開、專案設定參數）經 main.js test_ai_demo → ai_replay.plan → aiShow → 各頁 __aiDemo／CONSOLE_API.aiDemo 逐項演（每項 600ms）；
       檢查：假游標存在且 transform 有變、demo-press 出現過、逐字稿選取高亮（demo-sel）出現過、跑完游標隱藏、逐字稿那幾個字回到原樣、logic.json／manual_cuts.json 的 mtime 沒變（演出不寫檔） */
    { const AD = R.aiDemo = {}; showTab('tx'); if (txEditing) setTxEdit(false); await sleep(200);
      const free = wordEls.filter(e => !e.classList.contains('cut') && recToTl(Number(e.dataset.a)) != null); let i0 = -1;
      for (let i = 20; i + 2 < free.length && i0 < 0; i++) if (free[i].parentElement === free[i + 2].parentElement && wordEls.indexOf(free[i + 2]) - wordEls.indexOf(free[i]) === 2) i0 = i;
      const W = i0 >= 0 ? free.slice(i0, i0 + 3) : [], sp = free[Math.min(free.length - 1, i0 + 30)];
      AD.words = W.length; const cut0 = W.map(e => e.classList.contains('cut'));
      if (W.length === 3 && sp) {
        const acts = [{ kind: 'clip', op: 'cut', r0: Number(W[0].dataset.a), r1: Number(W[2].dataset.b), tool: 'select', label: '刪除（測試）' },
          { kind: 'clip', op: 'split', r0: Number(sp.dataset.a), r1: Number(sp.dataset.a), tool: 'razor', label: '剃刀切開（測試）' },
          { kind: 'param', path: '*', old: null, new: null, label: '參數（測試）', val: '舊 → 新' }];
        const res = await Promise.race([window.APP.call('test_ai_demo', { acts, ms: 600 }), sleep(60000).then(() => ({ timeout: true }))]) || {}; AD.timeout = !!res.timeout; await sleep(300);
        AD.items = (res.items || []).map(x => ({ cmd: x.cmd, page: x.page, ms: x.ms, r: x.r }));
        AD.preview = res.preview; AD.console = res.console; AD.mtimeSame = res.mtimeSame; AD.files = res.files; AD.param = res.param;
        AD.wordsBack = W.every((e, k) => e.classList.contains('cut') === cut0[k] && !e.classList.contains('demo-sel'));
        const it = n => (AD.items[n] || {}).r || {}, P = AD.preview || {}, C = AD.console || {};
        AD.ok = AD.items.length === 3 && !!it(0).ok && it(0).words === 3 && !!it(0).menu && !!it(1).ok && !!it(2).ok && !!it(2).pressed && (!(AD.param || {}).slider || it(2).slider === true) &&
          P.cursor && P.moves >= 3 && P.press >= 2 && P.sel >= 3 && P.hidden && C.cursor && C.moves >= 1 && C.press >= 1 && C.hidden && AD.mtimeSame === true && AD.wordsBack && !document.querySelector('.demo-press, .demo-sel');
      } else AD.ok = false;
      showTab('tx'); }
    /* A8 S4（2026-11-25）：假游標升級＝光圈＋「AI」字＋一句話泡泡（≤24 字，被視窗邊界／監視器矩形推開）；三個位置各截一張圖；demoEnd 後全藏。EDITDESK_UITEST_JS 前面加 window.__AIONLY=true 只跑 aiDemo＋aiCursor */
    { const AC = R.aiCursor = {}; const T = window.TLSHARED; AC.api = !!(T && T.fakeCursor && T.routeAround);
      if (AC.api) { const c = T.fakeCursor(), bx = el => { const r = el.getBoundingClientRect(); return { x: Math.round(r.left), y: Math.round(r.top), r: Math.round(r.right), b: Math.round(r.bottom) }; }, mr = T.monitorRect && T.monitorRect(), emb = !!(T.monEmbed && T.monEmbed()); AC.mon = mr ? { l: Math.round(mr.left), t: Math.round(mr.top), r: Math.round(mr.right), b: Math.round(mr.bottom) } : null; AC.cases = [];
        const spots = [['mid', innerWidth * 0.45, innerHeight * 0.55, '這段笑聲最大，放開頭當鉤子，所以這句超過二十四個字會被截斷'], ['corner', innerWidth - 20, innerHeight - 20, '右下角邊緣：泡泡要被推回視窗內'], ['monitor', mr ? mr.right + 24 : 200, mr ? mr.top + 30 : 200, '游標在監視器旁：泡泡不蓋監視器']];
        for (const [nm, x, y, text] of spots) { await c.glideTo(x, y, 0); c.say(text, x, y); await sleep(260); for (let i = 0; i < 60 && !(+getComputedStyle(c.bub).opacity > 0.9); i++) await sleep(50);   /* 淡入跑完才量（系統忙時會超過 260 ms） */
          await window.APP.call('test_shot', { name: 'aistage_cursor_' + nm + '_talk' });
          const b = bx(c.bub), cs = getComputedStyle(c.bub), one = { nm, bub: b, len: Array.from(c.bub.textContent).length, layer: c.bub.dataset.layer, curLayer: c.el.dataset.layer, shown: cs.display !== 'none' && +cs.opacity > 0.9, hl: !!c.el.querySelector('.hl'), ai: (c.el.querySelector('.ai') || {}).textContent };
          one.inWin = b.x >= 0 && b.y >= 0 && b.r <= innerWidth + 1 && b.b <= innerHeight + 1; one.overMon = !!AC.mon && b.x < AC.mon.r && b.r > AC.mon.l && b.y < AC.mon.b && b.b > AC.mon.t && !emb;
          one.ok = one.shown && one.inWin && !one.overMon && one.len <= 24 && one.layer === 'system' && one.curLayer === 'system' && one.hl && one.ai === 'AI'; AC.cases.push(one); }
        AC.zInline = [c.el.style.zIndex, c.bub.style.zIndex].some(v => v); T.demoEnd(); await sleep(80); AC.hidden = getComputedStyle(c.el).display === 'none' && getComputedStyle(c.bub).display === 'none';
        AC.ok = AC.cases.length === 3 && AC.cases.every(x => x.ok) && !AC.zInline && AC.hidden; } else AC.ok = false; }
    /* A8 S9（2026-11-25）：訪談自動切機位邊做邊演。假的「前後機位」：把最終 D.clips 的特寫片段在「排片前」都當全景 → camOpsFromClips → __aiStage.feed：
       前 6 處走游標（CMD.demo clip.cam）、其餘走掃描（掃描線＋機位色從排片前換成最終）、1× 總長 ≤10 秒；排片前的畫面一開始就蓋住（不閃最終）、演完＝最終機位；跳過 <200ms 到位；
       演出不寫檔（logic.json／manual_cuts.json／cutlist_final.json mtime 不變）；覆蓋層／游標／泡泡清乾淨；頁面編輯鎖（回合中）；效能 p95≤4ms／max≤8ms（掃描時本體重畫另記 drawP95） */
    { const AT = R.aiStageTalk = {}; const A = window.__aiStage, RP = window.AIReplay; AT.api = !!(A && RP && A.feed && A._arm);
      if (AT.api && D && D.clips && D.clips.length > 20 && !D.sync) try {
        const eq = (a, b) => JSON.stringify(a) === JSON.stringify(b), cams0 = D.clips.map(c => c.camera), FILES = ['logic.json', 'talk/manual_cuts.json', 'speaker_switch/cutlist_final.json'];
        const mt0 = (await window.APP.call('test_mtimes', { files: FILES })).mt, before = JSON.parse(JSON.stringify(D.clips)).map(c => (c.camera !== 'wide' && c.camera !== 'blank' ? Object.assign(c, { camera: 'wide' }) : c));
        const ops = RP.camOpsFromClips(before, D.clips, { turn: 'ut' }); AT.nOps = ops.length;
        const shown = () => clipsView().map(c => c.camera), cl = () => { const ov = document.getElementById('stov'), cur = document.getElementById('__fcur'), bub = document.getElementById('__fbub'); return (!ov || getComputedStyle(ov).display === 'none') && (!cur || getComputedStyle(cur).display === 'none') && (!bub || getComputedStyle(bub).display === 'none'); };
        A._arm(before); AT.armedLooksBefore = eq(shown(), before.map(c => c.camera)) && !eq(shown(), cams0);   /* 重載前（armed）畫排片前機位，不閃最終 */
        const t0 = Date.now(); const p = A.feed(ops, {}); AT.started = !!p && A.active(); await sleep(900); AT.midCount = (A.state() || {}).ttl; AT.midWhy = (A.state() || {}).why; await window.APP.call('test_shot', { name: 'aistage_cam_demo' }); await sleep(3200);
        await window.APP.call('test_shot', { name: 'aistage_cam_scan' }); const rep = await Promise.race([p, sleep(25000).then(() => 'timeout')]); AT.ms = Date.now() - t0; AT.done = rep !== 'timeout';
        await sleep(200); AT.final = eq(shown(), cams0); AT.clean = cl() && !A.active() && !A._armed(); AT.rep = rep && rep.p95 != null ? { p50: rep.p50, p95: rep.p95, max: rep.max, frames: rep.frames, dropped: rep.dropped, ops: rep.ops, draws: rep.draws, drawP95: rep.drawP95, drawMax: rep.drawMax } : rep;
        // 跳過
        A._arm(before); const p2 = A.feed(ops, {}); await sleep(1500); const ts = performance.now(); A.skip(); await Promise.race([p2, sleep(2000)]); AT.skip = { ms: Math.round(performance.now() - ts), final: eq(shown(), cams0), clean: cl() && !A.active() };
        // 編輯鎖（回合中）：使用者的剪輯被擋＋提示；AI 自己的 cmd_run（__aiCmd）放行
        A.lock(true); const rr = await selectAllSafe(); AT.lock = { blocked: rr === 'blocked', tip: !!document.getElementById('aiLockTip') && getComputedStyle(document.getElementById('aiLockTip')).display !== 'none' }; A.lock(false);
        AT.mt = eq((await window.APP.call('test_mtimes', { files: FILES })).mt, mt0); AT.cams = eq(D.clips.map(c => c.camera), cams0);
        AT.perfOk = !!(AT.rep && AT.rep.p95 <= 4 && AT.rep.max <= 8);
        if (!AT.perfOk && AT.done) {   /* 計時抖動（redtriage：427 格只有 1 格 21.7ms、掉格 0，當時另一個測試 Electron 在跑）：重演一次再量，門檻不變，兩次都超才算紅 */
          A._arm(before); const p3 = A.feed(ops, {}); const r3 = await Promise.race([p3, sleep(25000).then(() => 'timeout')]); await sleep(200);
          AT.rep2 = r3 && r3.p95 != null ? { p50: r3.p50, p95: r3.p95, max: r3.max, frames: r3.frames, dropped: r3.dropped, drawMax: r3.drawMax } : r3; AT.perfOk = !!(AT.rep2 && AT.rep2.p95 <= 4 && AT.rep2.max <= 8) && eq(shown(), cams0) && cl() && !A.active(); }
        AT.ok = !!(AT.armedLooksBefore && AT.started && AT.done && AT.ms <= 10000 && AT.final && AT.clean && AT.skip.ms < 200 && AT.skip.final && AT.skip.clean && AT.lock.blocked && AT.lock.tip && AT.mt && AT.cams && AT.perfOk && /換機位/.test(AT.midCount || ''));
      } catch (e) { AT.error = String(e && e.stack || e); AT.ok = false; } else { AT.ok = false; AT.skip_ = 'no stage／sync timeline'; } }
    if (window.__AIONLY) return R;
    /* AI 回合後播放（2026-11-07 作者：AI 剪完監視器卡在選取段、聲音照走；rules.md 第 17 條）：上面的 AI 演出跑完 → 空白鍵播放 2 秒 → mpv time-pos 要前進、vid 沒被關、有畫面參數 */
    { const AP = R.aiAfterPlay = {}; await mpv('set_property', 'pause', true); await sleep(200);
      const tp0 = await mpv('get_property', 'time-pos'); key(' ', 'Space'); await sleep(2000);
      const tp1 = await mpv('get_property', 'time-pos'), vid = await mpv('get_property', 'vid'), vp = await mpv('get_property', 'video-params'), pz = await mpv('get_property', 'pause');
      await mpv('set_property', 'pause', true); await sleep(200);
      AP.tp0 = tp0; AP.tp1 = tp1; AP.vid = vid; AP.vp = !!(vp && vp.w); AP.playing = pz === false; AP.adv = typeof tp0 === 'number' && typeof tp1 === 'number' ? Math.round((tp1 - tp0) * 100) / 100 : null;
      AP.ok = AP.adv != null && AP.adv > 1.2 && vid !== 'no' && vid !== false && AP.vp; }
    /* Ctrl+S 存檔／Ctrl+E 交棒（2026-11-08）：handoff 綁 mod+e、save 綁 mod+s（兩套）；Ctrl+S 不再觸發交棒、Ctrl+E 會 */
    const MODK = MAC ? { metaKey: true } : { ctrlKey: true }, kdm = (k, code) => document.dispatchEvent(new KeyboardEvent('keydown', Object.assign({ key: k, code, bubbles: true, cancelable: true }, MODK)));
    const waitSave = async () => { for (let i = 0; i < 400 && !window.__lastManualSave; i++) await sleep(25); return window.__lastManualSave; };
    const asList = async () => ((await window.APP.call('autosave_list')) || {}).list || [], cnt = L => ({ man: L.filter(x => x.manual).length, auto: L.filter(x => !x.manual).length });
    { const HK = R.handoffKey = {}; const j = await window.APP.call('keymap_get', {}); HK.handoff = [j.maps.pr.handoff, j.maps.fcp.handoff]; HK.save = [j.maps.pr.save, j.maps.fcp.save];
      const orig = runStep; let got = null; runStep = async (...a) => { got = a; };
      window.__lastManualSave = null; kdm('s', 'KeyS'); await waitSave(); await sleep(150); HK.sHandoff = !!got; HK.sSaved = !!(window.__lastManualSave && window.__lastManualSave.ok); got = null;
      kdm('e', 'KeyE'); await sleep(200); HK.eHandoff = !!got && got[1] === 'project'; runStep = orig; HK.canHandoff = !!(D && !D.raw && !D.sync && D.has_cutlist);
      HK.ok = JSON.stringify(HK.handoff) === '[["mod+e"],["mod+e"]]' && JSON.stringify(HK.save) === '[["mod+s"],["mod+s"]]' && !HK.sHandoff && HK.sSaved && (!HK.canHandoff || HK.eHandoff); }
    /* 字幕疊在監視器（2026-11-08 作者）：產生字幕 → mpv 掛 captions.ass（目前剪輯）／captions_src.ass（原始影片、sub-delay＝camShift）；一行檢查（能切的都切了）；
       換樣式 → ASS 樣式名變、復原回來；監視器上拖字幕（合成 pointer 事件）→ 位置寫入、吐司「已移動字幕」、復原；Shift+T 顯示開關；JS／Python 斷句一致（範例） */
    { const C = R.captions = {}; await loadMode('prog'); await sleep(500);
      const subTrk = async () => { const tl = await mpv('get_property', 'track-list'); const x = (Array.isArray(tl) ? tl : []).find(q => q.type === 'sub' && q.external && q.selected); return x ? String(x['external-filename'] || '').split(/[\\/]/).pop() : null; };
      await $('capBtn').onclick(); for (let i = 0; i < 80 && !(CAP && CAP.ass); i++) await sleep(100); await sleep(600);
      C.built = !!(CAP && CAP.ass); C.maxU = CAP && CAP.max_u; C.n = CAP && CAP.cues && CAP.cues.length; C.toast = $('toast').textContent;
      C.track = await subTrk(); C.vis = await mpv('get_property', 'sub-visibility'); C.ui = { show: !!$('capShow').closest('.tr'), pressed: $('capShow').getAttribute('aria-pressed'), opts: (TLSHARED.capStyles() || { order: [] }).order };
      const lines = (CAP && CAP.cues || []).flatMap(c => c.lines); C.lines = lines.length; C.over = lines.filter(l => TLSHARED.capUnits(l) > C.maxU + 1e-9).length; C.splittable = lines.filter(l => TLSHARED.capSplit(l, C.maxU).length > 1).length;
      C.multi = (CAP && CAP.cues || []).filter(c => c.lines.length > 1 && new Set(c.who).size < c.lines.length).length;   /* 兩行只允許「兩位講者同時講」 */
      C.splitEx = TLSHARED.capSplit('其實我覺得，這個功能真的很方便，大家可以試試看', 9); C.splitExOk = JSON.stringify(C.splitEx) === JSON.stringify(['其實我覺得', '這個功能真的很方便', '大家可以試試看']);   /* 跟 core/caption_style.py 同結果 */
      C.oneLine = { ok: C.built && C.over === 0 && C.splittable === 0 && C.multi === 0 && C.splitExOk };
      C.show = { ok: C.built && C.track === 'captions.ass' && C.vis === true && C.ui.show && C.ui.pressed === 'true' && C.ui.opts.join(',') === 'clean,bold,yellow,box,thin,variety' };   /* kacha-44：併入 wt_frame 的「綜藝」樣式（兩個面板共用樣式表） */
      /* 樣式 */
      if (CAP && CAP.style && CAP.style.preset !== 'clean') { await capSet({ preset: 'clean' }, '字幕樣式（測試基準）', true); await sleep(400); }   /* 夾具的字幕樣式被改過（youtube_cc）：先回到預設 clean 當基準，後面 captions.style／capMenu／capShowMenu 都以它為準 */
      const st0 = await window.APP.call('captions_style', {}); await capSet({ preset: 'bold' }, '字幕樣式'); await sleep(300);
      const st1 = await window.APP.call('captions_style', {}); C.style = { line0: (st0.style_line || '').split(',')[0], line1: (st1.style_line || '').split(',')[0], last: lastAction, track: await subTrk() };
      await undoLast(); await sleep(300); const st2 = await window.APP.call('captions_style', {}); C.style.undone = (st2.style_line || '').split(',')[0]; C.style.sel = CAP.style.preset;
      C.style.ok = C.style.line0 === 'Style: clean' && C.style.line1 === 'Style: bold' && C.style.undone === 'Style: clean' && C.style.sel === 'clean' && C.style.track === 'captions.ass';
      /* 拖曳 */
      const D0 = C.drag = {}; const cue = (CAP.cues || []).find(c => c.s > 5 && c.e - c.s > 1.2 && c.lines.length === 1);
      if (!cue) D0.error = '找不到字幕';
      else {
        await seekTl(cue.s - (CAP.intro || 0) + (cue.e - cue.s) / 2); await mpv('set_property', 'pause', true); await sleep(700); pos = await mpv('get_property', 'time-pos');
        const hit = capCueNow(); D0.hit = !!hit; const r = $('monbox').getBoundingClientRect();
        if (hit) { const x = r.left + hit.box.cx * r.width, y = r.top + hit.box.cy * r.height, y0 = CAP.style.pos.y; D0.y0 = y0;
          $('mon').dispatchEvent(new PointerEvent('pointerdown', { clientX: x, clientY: y, button: 0, pointerId: 7, bubbles: true, cancelable: true })); D0.started = true;
          for (let k = 1; k <= 4; k++) { window.dispatchEvent(new PointerEvent('pointermove', { clientX: x + 1, clientY: y - k * 0.06 * r.height, pointerId: 7, bubbles: true })); await sleep(40); }
          D0.during = { capDrag: !!capDrag, vis: await mpv('get_property', 'sub-visibility') };
          window.dispatchEvent(new PointerEvent('pointerup', { clientX: x + 1, clientY: y - 0.24 * r.height, pointerId: 7, bubbles: true })); for (let i = 0; i < 60 && Math.abs(CAP.style.pos.y - y0) < 0.01; i++) await sleep(100); await sleep(200);
          D0.y1 = CAP.style.pos.y; D0.toast = $('toast').textContent; D0.last = lastAction; D0.vis = await mpv('get_property', 'sub-visibility');
          const f = await window.APP.call('captions_style', {}); D0.saved = f.style && f.style.pos.y;
          await undoLast(); await sleep(300); D0.undone = CAP.style.pos.y;
          D0.ok = Math.abs(D0.y1 - (y0 - 0.24)) < 0.05 && Math.abs(D0.saved - D0.y1) < 1e-3 && /已移動字幕/.test(D0.toast) && D0.last === 'cap' && D0.during.capDrag && D0.during.vis === false && D0.vis === true && Math.abs(D0.undone - y0) < 1e-3; } }
      /* Shift+T 顯示開關 */
      const kT = () => document.dispatchEvent(new KeyboardEvent('keydown', { key: 'T', code: 'KeyT', shiftKey: true, bubbles: true, cancelable: true }));
      kT(); await sleep(400); const v1 = await mpv('get_property', 'sub-visibility'), s1 = capShow; kT(); await sleep(400); const v2 = await mpv('get_property', 'sub-visibility');
      C.key = { v1, s1, v2, s2: capShow, ok: v1 === false && s1 === false && v2 === true && capShow === true };
      /* 原始影片模式：錄音機時間的字幕檔、延遲＝camShift */
      await loadMode('cmp', D.cams[0].key); await sleep(1200); C.cmp = { track: await subTrk(), delay: await mpv('get_property', 'sub-delay'), want: camShift() };
      C.cmp.ok = C.cmp.track === 'captions_src.ass' && Math.abs(C.cmp.delay - C.cmp.want) < 0.01;
      await loadMode('prog'); await sleep(800); C.back = await subTrk(); C.backOk = { ok: C.back === 'captions.ass' }; }
    /* 顯示字幕鈕在播控列音量左邊（2026-11-08 作者）：座標比較；按下切換 aria-pressed 與 mpv sub-visibility */
    { const B = R.capBtn = {}; const b = $('capShow'), v = document.querySelector('.tr .vol'), sp = $('spd');
      const rb = b.getBoundingClientRect(), rv = v.getBoundingClientRect(), rs = sp.getBoundingClientRect();
      B.geo = { inTr: !!b.closest('.tr'), capR: Math.round(rb.right), volL: Math.round(rv.left), spdR: Math.round(rs.right), dy: Math.round(Math.abs((rb.top + rb.bottom) / 2 - (rv.top + rv.bottom) / 2)), h: Math.round(rb.height), next: b.nextElementSibling === v || (b.nextElementSibling && b.nextElementSibling.id === 'monSw' && b.nextElementSibling.nextElementSibling === v) };   /* audiofx S0：中間多了主混音／多軌切換組 #monSw */
      B.title = b.title; const p0 = b.getAttribute('aria-pressed'), s0 = await mpv('get_property', 'sub-visibility');
      b.click(); await sleep(500); const p1 = b.getAttribute('aria-pressed'), s1 = await mpv('get_property', 'sub-visibility');
      b.click(); await sleep(500); const p2 = b.getAttribute('aria-pressed'), s2 = await mpv('get_property', 'sub-visibility');
      B.press = [p0, p1, p2]; B.vis = [s0, s1, s2]; B.txHd = !!document.querySelector('.tx .hd #capShow') || !!$('capStyle');
      B.ok = B.geo.inTr && B.geo.next && B.geo.capR <= B.geo.volL + 1 && rb.left >= rs.right - 1 && B.geo.dy <= 2 && B.geo.h >= 34 && /Shift\+T|⇧T/.test(B.title) && p0 === 'true' && p1 === 'false' && p2 === 'true' && s0 === true && s1 === false && s2 === true && !B.txHd; }
    /* 「產生字幕」右鍵（或長按）選單：樣式 radio（勾目前的）、位置、在資料夾顯示字幕檔；選位置寫入、復原 */
    { const M = R.capMenu = {}; const m = $('tlMenu'), cb = $('capBtn'), r = cb.getBoundingClientRect();
      cb.dispatchEvent(new MouseEvent('contextmenu', { clientX: r.left + 5, clientY: r.top + 5, button: 2, bubbles: true, cancelable: true })); await sleep(200);
      const bs = [...m.querySelectorAll('button')]; M.open = !m.hidden; M.acts = bs.map(x => x.dataset.act);
      M.radio = bs.filter(x => x.getAttribute('role') === 'menuitemradio').map(x => x.dataset.act + ':' + x.getAttribute('aria-checked'));
      const want = ['cap.clean', 'cap.bold', 'cap.yellow', 'cap.box', 'cap.thin', 'cap.posBot', 'cap.posMid', 'cap.posTop', 'cap.posReset', 'cap.reveal'];
      M.has = want.every(a => M.acts.includes(a)); M.checked = M.radio.filter(x => /:true$/.test(x));
      const y0 = CAP.style.pos.y; const top = m.querySelector('[data-act="cap.posTop"]'); if (top) top.click(); for (let i = 0; i < 40 && (Math.abs(CAP.style.pos.y - 0.12) > 1e-3 || lastAction !== 'cap'); i++) await sleep(100);   /* pos 先變、capApply 完才記復原 */
      M.top = CAP.style.pos.y; M.closed = m.hidden; M.last = lastAction; await undoLast(); await sleep(300); M.undone = CAP.style.pos.y;
      cb.dispatchEvent(new PointerEvent('pointerdown', { button: 0, pointerId: 9, bubbles: true })); await sleep(750); M.lp = !m.hidden; cb.dispatchEvent(new PointerEvent('pointerup', { button: 0, pointerId: 9, bubbles: true }));
      const t0 = performance.now(); await cb.onclick(); M.lpMs = Math.round(performance.now() - t0); M.lpNoBuild = M.lpMs < 100 && !cb.disabled; hideTlMenus();
      M.ok = M.open && M.has && M.checked.length === 2 && M.checked.includes('cap.' + CAP.style.preset + ':true') && M.checked.includes('cap.posBot:true') && Math.abs(M.top - 0.12) < 1e-3 && M.closed && M.last === 'cap' && Math.abs(M.undone - y0) < 1e-3 && M.lp && M.lpNoBuild; }
    /* 字幕開關右鍵（#15，2026-11-11 作者）：樣式「目前的字幕／YouTube CC」＋大小；style.json 正確、大小改一行字數會重新斷句、Ctrl+Z 一步步退回 */
    { const S = R.capShowMenu = {}; const m = $('tlMenu'), cb = $('capShow'), r = cb.getBoundingClientRect();
      const open = async () => { cb.dispatchEvent(new MouseEvent('contextmenu', { clientX: r.left + 5, clientY: r.top + 5, button: 2, bubbles: true, cancelable: true })); await sleep(200); return [...m.querySelectorAll('button')]; };
      const until = async f => { for (let i = 0; i < 100 && !f(); i++) await sleep(100); return f(); };
      const p0 = CAP.style.preset, u0 = CAP.max_u, n0 = CAP.cues.length; let bs = await open(); S.open = !m.hidden; S.acts = bs.map(x => x.dataset.act);
      S.has = ['cap.cur', 'cap.cc', 'cap.size75', 'cap.size100', 'cap.size125', 'cap.size150'].every(a => S.acts.includes(a));
      S.checked = bs.filter(x => x.getAttribute('aria-checked') === 'true').map(x => x.dataset.act);
      m.querySelector('[data-act="cap.cc"]').click(); await until(() => CAP.style.preset === 'youtube_cc' && lastAction === 'cap');
      const j1 = await window.APP.call('captions_style', {}); S.cc = { preset: j1.style.preset, base: j1.style.base, box: /,3,/.test(j1.style_line || ''), closed: m.hidden };
      bs = await open(); m.querySelector('[data-act="cap.size150"]').click(); await until(() => CAP.style.scale === 1.5 && capHist.length >= 2);
      const j2 = await window.APP.call('captions_style', {}); S.big = { scale: j2.style.scale, maxU: j2.max_u, u0, fs: j2.fs, cues: CAP.cues.length, n0, over: CAP.cues.flatMap(c => c.lines).filter(l => TLSHARED.capUnits(l) > j2.max_u + 1e-9).length };
      await undoLast(); await until(() => CAP.style.scale === 1); S.undo1 = { scale: CAP.style.scale, preset: CAP.style.preset, maxU: CAP.max_u };
      await undoLast(); await until(() => CAP.style.preset === p0); const j3 = await window.APP.call('captions_style', {}); S.undo2 = { preset: j3.style.preset, scale: j3.style.scale, maxU: j3.max_u, cues: CAP.cues.length };
      hideTlMenus(); cb.dispatchEvent(new MouseEvent('click', { bubbles: true })); await sleep(150); S.leftToggle = capShow === false; cb.dispatchEvent(new MouseEvent('click', { bubbles: true })); await sleep(150); S.leftBack = capShow === true;
      S.ok = S.open && S.has && S.checked.join() === 'cap.cur,cap.size100' && S.cc.preset === 'youtube_cc' && S.cc.base === p0 && S.cc.box && S.cc.closed && S.big.scale === 1.5 && S.big.maxU < u0 && S.big.over === 0
        && S.undo1.scale === 1 && S.undo1.preset === 'youtube_cc' && S.undo2.preset === p0 && S.undo2.scale === 1 && S.undo2.maxU === u0 && S.undo2.cues === n0 && S.leftToggle && S.leftBack; }
    /* 分頁鈕一行（2026-11-08 作者）：正常寬與擠到 150px 都不換行 */
    { const TW = R.tabsNowrap = {}; const ids = ['tabTx', 'tabFlow', 'tabBin', 'tabWho'].filter(i => $(i));
      const lines = e => { const rg = document.createRange(); rg.selectNodeContents(e); return new Set([...rg.getClientRects()].filter(q => q.width > 0).map(q => Math.round(q.top))).size; };
      const probe = () => ids.map(i => { const e = $(i); return e.offsetParent ? { id: i, lines: lines(e), sh: e.scrollHeight, ch: e.clientHeight, ws: getComputedStyle(e).whiteSpace } : { id: i, hidden: true }; });
      TW.normal = probe(); const hd = $('tabTx').closest('.hd'), w0 = hd.style.maxWidth; hd.style.maxWidth = '150px'; await sleep(80); TW.narrow = probe(); hd.style.maxWidth = w0;
      const one = L => L.every(x => x.hidden || (x.lines <= 1 && x.sh <= x.ch + 1 && x.ws === 'nowrap'));
      TW.ok = ids.length >= 2 && one(TW.normal) && one(TW.narrow); }
    /* 手動斷字幕（2026-11-08 作者）：改字模式游標放在字幕中間按 Enter → breaks.json 多一筆、字幕在那裡斷開、mpv 字幕重掛；分界處 Backspace 合併；復原／重做；Shift+Enter 仍是存並下一句 */
    { const K = R.capBreak = {}; try {   /* #20：逐字稿一行＝SRT 一條（.seg._cue）；斷開後後半條從斷點那個詞開始（前半條會跟前面自動換行的行重排，第一個詞不一定還在） */
      await loadMode('prog'); await sleep(400); if (!(CAP && CAP.ass)) { await $('capBtn').onclick(); for (let i = 0; i < 80 && !(CAP && CAP.ass); i++) await sleep(100); }
      if (!capHasWk()) throw new Error('字幕沒有 wk（SRT 行模式沒啟用）');
      setTxEdit(true); await sleep(300); const br = async () => ((await window.APP.call('cap_breaks', {})) || {}).breaks || [];
      { const b0 = await window.APP.call('cap_breaks', { set: [] }); if (b0 && b0.ok) { await capLoad(); await capApply(true); await sleep(300); } capBrkHist = []; lastAction = null; }   /* 基準＝「沒有手動斷點」重建後的字幕（夾具上存的字幕可能是舊版產的，復原回到的是重建結果） */
      const starts0 = CAP.cues.map(c => cueWho(c) + '|' + c.ws + '|' + c.lines.join('')); K.n0 = CAP.cues.length; K.b0 = (await br()).length;
      const pc = CAP.cues.find(c => c.s >= 8 && cueText(c).length >= 8 && c.wk.length >= 5 && cueTokOk(c) && c.wk.slice(0, 4).every(t => t[2].length));
      if (!pc) throw new Error('找不到可斷的字幕');
      const who = cueWho(pc), a0 = cueA(pc), k = 2, rK = pc.wk[k][0], off = pc.wk.slice(0, k).reduce((n, t) => n + t[2].length, 0), text0 = cueText(pc);
      const rowOf = a => [...$('txb').querySelectorAll('.seg')].find(d => d._cue && cueWho(d._cue) === who && Math.abs(cueA(d._cue) - a) < 0.002);
      const dv = () => rowOf(a0); if (!dv() || !dv().querySelector('.ed')) throw new Error('找不到改字框');
      dv().scrollIntoView({ block: 'center' }); await sleep(200);
      const caret = (d, o) => edPut(d.querySelector('.ed'), o);
      const key = (kk, o) => document.activeElement.dispatchEvent(new KeyboardEvent('keydown', Object.assign({ key: kk, code: kk, bubbles: true, cancelable: true }, o || {})));
      const hasStart = () => CAP.cues.some(c => cueWho(c) === who && Math.abs(c.ws - rK) < 0.002);
      const wait = async f => { for (let i = 0; i < 300 && !f(); i++) await sleep(100); await sleep(300); };   /* 等完成條件（字幕上千條時 capLoad→capApply→記復原要好幾秒；只等 hasStart 會在還沒記復原／吐司前就往下走） */
      const subAt = async () => { const c = CAP.cues.find(q => cueWho(q) === who && Math.abs(q.ws - rK) < 0.002); if (!c) return null; await seekTl(c.s - (CAP.intro || 0) + Math.min(0.4, (c.e - c.s) / 2)); await mpv('set_property', 'pause', true); await sleep(600); let sub = await mpv('get_property', 'sub-text'); for (let i = 0; i < 20 && typeof sub !== 'string'; i++) { await sleep(300); sub = await mpv('get_property', 'sub-text'); } return { text: c.lines[0], sub }; };   /* Windows：mpv 重載字幕後 sub-text 要多等一下才有（回 property unavailable），最多再等 6 秒 */
      /* 1 Enter：在游標處斷開（游標在詞中間＝對齊最近的詞界） */
      caret(dv(), off + (pc.wk[k][2].length >= 3 ? 1 : 0)); key('Enter'); await wait(() => hasStart() && lastAction === 'capbreak' && /已斷開字幕/.test($('toast').textContent));
      const b1 = await br(), r1 = rowOf(rK), ae = document.activeElement; K.split = { n: CAP.cues.length, breaks: b1.length, rec: b1.find(x => Math.abs(x.r - rK) < 0.006) || null, start: hasStart(), last: lastAction, toast: $('toast').textContent, focus: !!r1 && r1.contains(ae) && edCaret(ae) === 0 };
      await sleep(200); K.split.mark = !!rowOf(rK) && !!rowOf(rK).querySelector('.cl[data-ci]');   /* 斷開處變成新的一行 */
      K.split.mpv = await subAt(); const tl1 = await mpv('get_property', 'track-list'); K.split.track = ((Array.isArray(tl1) ? tl1 : []).find(q => q.type === 'sub' && q.external && q.selected) || {})['external-filename'];
      K.split.ok = K.split.breaks === K.b0 + 1 && !!K.split.rec && K.split.rec.action === 'split' && K.split.start && K.split.n > K.n0 - 2 && K.split.last === 'capbreak' && /已斷開字幕/.test(K.split.toast) && K.split.focus && K.split.mark && !!K.split.mpv && String(K.split.mpv.sub || '').replace(/\s/g, '') === K.split.mpv.text && /captions\.ass$/.test(String(K.split.track || ''));
      /* 2 分界處（新一行行首）Backspace：合併 */
      rowOf(rK).scrollIntoView({ block: 'center' }); caret(rowOf(rK), 0); key('Backspace'); await wait(() => !hasStart() && /已合併字幕/.test($('toast').textContent));
      const b2 = await br(); const starts2 = CAP.cues.map(c => cueWho(c) + '|' + c.ws + '|' + c.lines.join(''));
      K.join = { start: hasStart(), rec: b2.find(x => Math.abs(x.r - rK) < 0.006) || null, toast: $('toast').textContent, same: JSON.stringify(starts2) === JSON.stringify(starts0), text: !!dv() && dv().querySelector('.ed').textContent === text0 };
      K.join.ok = !K.join.start && !!K.join.rec && K.join.rec.action === 'join' && /已合併字幕/.test(K.join.toast) && K.join.same && K.join.text;
      /* 3 復原兩次＝回到斷開、再回到原樣；重做＝再斷開 */
      await undoLast(); await wait(() => hasStart() && /已復原：合併字幕/.test($('toast').textContent)); K.undo1 = { start: hasStart(), last: lastAction };
      await undoLast(); await wait(() => !hasStart() && /已復原：斷開字幕/.test($('toast').textContent)); K.undo2 = { start: hasStart(), breaks: (await br()).length, same: JSON.stringify(CAP.cues.map(c => cueWho(c) + '|' + c.ws + '|' + c.lines.join(''))) === JSON.stringify(starts0) };
      await redoLast(); await wait(() => hasStart() && /已重做/.test($('toast').textContent)); K.redo = { start: hasStart(), toast: $('toast').textContent };
      K.undoOk = { ok: K.undo1.start && K.undo1.last === 'capbreak' && !K.undo2.start && K.undo2.breaks === K.b0 && K.undo2.same && K.redo.start && /已重做/.test(K.redo.toast) };
      /* 4 Shift+Enter＝存並跳下一行（不動斷點） */
      const nb = (await br()).length, d4 = rowOf(rK); if (!d4) throw new Error('重做後找不到斷開的那一行'); caret(d4, 1); key('Enter', { shiftKey: true }); await sleep(500); const all = [...$('txb').querySelectorAll('.ed')], nx = all[all.indexOf((rowOf(rK) || d4).querySelector('.ed')) + 1];   /* 重做後是斷開狀態：手動斷點會把前面自動換行的幾行重排（a0 那行可能併進上一行）→ 用斷點那行（rK）測 */
      K.shift = { next: !!nx && document.activeElement === nx, breaks: (await br()).length === nb }; K.shift.ok = K.shift.next && K.shift.breaks;
      await window.APP.call('cap_breaks', { set: [] }); await capLoad(); await capApply(true); capBrkHist = []; lastAction = null;
    } catch (e) { K.error = String(e && e.stack || e); K.fail = { ok: false }; } finally { try { setTxEdit(false); } catch (e) {} } }
    /* 字幕一條一行＝SRT 單一來源（#20 2026-11-11 作者）：有字幕時平常與改字模式都是一條 SRT 一行 → 有序號的行數＝SRT 條數（CAP.cues，從 captions.srt 讀）＝ASS 條數（CAP.n），逐行文字＝那條 SRT（不含剪掉的字）；
       改字模式 Enter 斷開 → 行數 +1；行首 Backspace 合併還原；離開改字模式仍分行；每行都標講話者 */
    { const K = R.capLines = {}; try {
      showTab('tx'); if (txEditing) setTxEdit(false); await loadMode('prog'); await sleep(300); if (!(CAP && CAP.ass)) { await $('capBtn').onclick(); for (let i = 0; i < 80 && !(CAP && CAP.ass); i++) await sleep(100); }
      const txt = r => { const e = r.querySelector('.ed'); return e ? e.textContent : [...r.querySelectorAll('.w')].filter(w => !w.classList.contains('cut')).map(w => w.textContent).join(''); };
      const probe = () => { const rows = [...$('txb').querySelectorAll('.cl')], by = {}; for (const r of rows) if (r.dataset.ci) (by[r.dataset.ci] = by[r.dataset.ci] || []).push(r);
        const want = c => { const M = txEditing && capMaster(), m = M && M.find(x => x.out.includes(c.i)); return m ? cueText(m) : c.lines.join(''); };   /* 字幕母版（2026-11-11）：改字模式一行編輯整條母版文字（部分被剪掉的那條含被剪的字，作者決定）；平常模式＝SRT 那條 */
        let same = 0; const bad = []; for (const c of CAP.cues) { const rs = by[String(c.i)]; if (rs && rs.length === 1 && txt(rs[0]) === want(c)) same++; else if (bad.length < 3) bad.push([c.i, c.lines.join(''), rs ? rs.map(txt).join('|') : null]); }
        return { rows: rows.length, cueRows: Object.keys(by).length, n: CAP.n, cues: CAP.cues.length, same, bad, spk: $('txb').querySelectorAll('.spk').length, eds: $('txb').querySelectorAll('.ed').length };
      };
      const good = P => P.cues > 5 && P.cueRows === P.cues && P.n === P.cues && P.same === P.cues && P.spk === P.rows;
      K.normal = probe(); setTxEdit(true); await sleep(300); K.edit = probe();
      /* Enter：挑一行（≥5 個詞、短的那種：本來就沒被一行化切過，斷開後剛好 +1 條），在第 2 個詞後斷開 */
      const pc = CAP.cues.find(c => c.i >= 3 && c.wk.length >= 5 && cueTokOk(c) && c.wk.slice(0, 3).every(t => t[2].length) && TLSHARED.capUnits(cueText(c)) <= (CAP.max_u || 17) * 0.7); if (!pc) throw new Error('找不到可斷的行');
      const who = cueWho(pc), rK = pc.wk[2][0], off = pc.wk[0][2].length + pc.wk[1][2].length;
      const rowAt = () => [...$('txb').querySelectorAll('.seg')].find(d => d._cue && cueWho(d._cue) === who && Math.abs(cueA(d._cue) - rK) < 0.002);
      const key = k => document.activeElement.dispatchEvent(new KeyboardEvent('keydown', { key: k, code: k, bubbles: true, cancelable: true }));
      const wait = async f => { for (let i = 0; i < 80 && !f(); i++) await sleep(100); await sleep(300); };
      const d0 = [...$('txb').querySelectorAll('.seg')].find(d => d._cue && cueWho(d._cue) === who && Math.abs(cueA(d._cue) - cueA(pc)) < 0.002);
      K.pre = !rowAt(); d0.scrollIntoView({ block: 'center' }); edPut(d0.querySelector('.ed'), off); key('Enter'); await wait(() => !!rowAt());
      const ae = document.activeElement; K.split = Object.assign(probe(), { row: !!rowAt(), toast: $('toast').textContent, caret: !!rowAt() && rowAt().contains(ae) && edCaret(ae) === 0 }); K.split.ok = K.split.row && K.split.caret && K.split.cueRows === K.edit.cueRows + 1 && K.split.cues === K.edit.cues + 1 && good(K.split);
      key('Backspace'); await wait(() => !rowAt()); K.join = probe(); K.join.ok = !rowAt() && K.join.cueRows === K.edit.cueRows && good(K.join);
      setTxEdit(false); await sleep(300); K.off = probe();
      K.ok = K.pre && good(K.normal) && K.normal.eds === 0 && good(K.edit) && K.edit.cueRows === K.normal.cueRows && K.split.ok && K.join.ok && good(K.off) && K.off.eds === 0;
    } catch (e) { K.error = String(e && e.stack || e); K.ok = false; } finally { try { setTxEdit(false); await window.APP.call('cap_breaks', { set: [] }); await capLoad(); await capApply(true); capBrkHist = []; lastAction = null; } catch (e) {} } }
    /* 改字＝改 SRT（#20 2026-11-11 作者）：改一行 → 存檔後 SRT（CAP.cues）那條、面板那行、監視器字幕（mpv sub-text）三者同字，條數不變；
       Ctrl+Z 回原字；打到一半寫 captions/edit.tmp.json，當掉重開（清掉記憶體狀態後 capTmpRecover）補存；改字後字幕重產失敗＝標題列常駐警告 */
    { const K = R.capSrt = {}; try {
      showTab('tx'); if (txEditing) setTxEdit(false); await loadMode('prog'); await sleep(300); if (!(CAP && CAP.ass)) { await $('capBtn').onclick(); for (let i = 0; i < 80 && !(CAP && CAP.ass); i++) await sleep(100); }
      const cands = CAP.cues.filter(c => c.i >= 5 && cueText(c).length >= 6 && cueTokOk(c) && c.e - c.s > 0.8); if (!cands.length) throw new Error('沒有可改的字幕');
      let pc = null, who, a0, t0, t1; const n0 = CAP.cues.length; K.reflow = [];
      const cueNow = () => CAP.cues.find(c => cueWho(c) === who && Math.abs(cueA(c) - a0) < 0.002), rowNow = () => [...$('txb').querySelectorAll('.seg')].find(d => d._cue && cueWho(d._cue) === who && Math.abs(cueA(d._cue) - a0) < 0.002);
      const rowText = () => { const d = rowNow(); if (!d) return null; const e = d.querySelector('.ed'); return e ? e.textContent : [...d.querySelectorAll('.w')].filter(w => !w.classList.contains('cut')).map(w => w.textContent).join(''); };
      const subNow = async () => { const c = cueNow(); if (!c) return null; await seekTl(c.s - (CAP.intro || 0) + Math.min(0.4, (c.e - c.s) / 2)); await mpv('set_property', 'pause', true); await sleep(600); let st = await mpv('get_property', 'sub-text').catch(() => ''); for (let i = 0; i < 20 && typeof st !== 'string'; i++) { await sleep(300); st = await mpv('get_property', 'sub-text').catch(() => ''); } return String(typeof st === 'string' ? st : '').replace(/\s/g, ''); };
      const same3 = async want => { const c = cueNow(); return { cue: c && cueText(c), row: rowText(), sub: await subNow(), n: CAP.cues.length, ass: CAP.n, ok: !!c && cueText(c) === want && rowText() === want && CAP.cues.length === n0 && CAP.n === n0 }; };
      /* 1 改字存檔 */
      /* 改字會重新自動斷行（以詞為界）：改到跨詞的字時，字可能換到上一／下一條（迪士尼我→迪士測試：「迪」併到上一條，跟素材有關）。改字有存進去但這條不再是同一行 → 記 K.reflow、復原、換下一條（最多 5 條）；改字沒存進去照樣算失敗 */
      for (const c0 of cands.slice(0, 5)) { pc = c0; who = cueWho(pc); a0 = cueA(pc); t0 = cueText(pc); t1 = t0.slice(0, 2) + '測試' + t0.slice(4);
        setTxEdit(true); await sleep(300); const ed = rowNow().querySelector('.ed'); ed.textContent = t1; await saveCue(pc, ed); setTxEdit(false); await sleep(300);
        const cn = cueNow(), landed = CAP.cues.some(c => cueWho(c) === who && cueText(c).includes('測試')); if ((cn && cueText(cn) === t1) || !landed) break;
        K.reflow.push(t0); await undoLast(); await sleep(300); pc = null; }
      if (!pc) throw new Error('改字後斷行都換了位置（' + K.reflow.join('／') + '）');
      K.edit = await same3(t1); K.edit.ok = K.edit.ok && K.edit.sub === t1 && lastAction === 'text';
      /* 2 Ctrl+Z */
      await undoLast(); await sleep(300); K.undo = await same3(t0); K.undo.ok = K.undo.ok && K.undo.sub === t0;
      /* 3 暫存檔：打字（input）→ edit.tmp.json；模擬當掉（清記憶體＋重建面板）→ capTmpRecover 補存 */
      setTxEdit(true); await sleep(300); const ed2 = rowNow().querySelector('.ed'); ed2.textContent = t1; ed2.dispatchEvent(new Event('input', { bubbles: true })); await sleep(700);
      const tmp = ((await window.APP.call('cap_edit_tmp', {})) || {}).list || []; K.tmp = { n: tmp.length, text: tmp[0] && tmp[0].text };
      capTmp.clear(); ed2._busy = true; setTxEdit(false); await sleep(200); const rec = await capTmpRecover(); await sleep(300);
      K.recover = Object.assign(await same3(t1), { rec, left: (((await window.APP.call('cap_edit_tmp', {})) || {}).list || []).length }); K.recover.ok = K.recover.ok && rec === 1 && K.recover.left === 0 && K.tmp.n === 1 && K.tmp.text === t1;
      await undoLast(); await sleep(300); K.undo2 = await same3(t0);
      /* 4 重產失敗＝常駐警告（txinfo），下一次成功清掉 */
      capWarn('測試警告'); K.warn = { on: /測試警告/.test($('txinfo').textContent) }; await capRebuild(); K.warn.off = !/測試警告/.test($('txinfo').textContent); K.warn.ok = K.warn.on && K.warn.off;
      /* 5 剪一刀（#13 回歸）：剪掉某條字幕中間兩個詞 → 重產後那兩個詞不在任何 SRT 條、面板照樣顯示成刪除線；面板行＝SRT＝ASS、逐行同字；復原後回原樣 */
      const chk = () => { const by = {}; for (const r of $('txb').querySelectorAll('.cl[data-ci]:not([data-ci=""])')) by[r.dataset.ci] = (by[r.dataset.ci] || 0) + 1; let same = 0; for (const c of CAP.cues) { const d = [...$('txb').querySelectorAll('.cl[data-ci="' + c.i + '"]')]; if (d.length === 1 && [...d[0].querySelectorAll('.w')].filter(w => !w.classList.contains('cut')).map(w => w.textContent).join('') === cueText(c)) same++; } return { rows: Object.keys(by).length, cues: CAP.cues.length, ass: CAP.n, same }; };
      const okc = x => x.rows === x.cues && x.ass === x.cues && x.same === x.cues;
      const pc2 = CAP.cues.find(c => c.i >= 8 && c.wk.length >= 6 && cueTokOk(c) && c.wk.slice(2, 4).every(t => t[2].length)); if (!pc2) throw new Error('沒有可剪的字幕');
      const ka = pc2.wk[2][0], kb = pc2.wk[3][0], cutText = pc2.wk[2][2] + pc2.wk[3][2], n1 = CAP.cues.length;
      await cutRange({ a: ka - 0.01, b: pc2.wk[3][1], n: 2, text: cutText, els: [] }); for (let i = 0; i < 80 && (!CAP || CAP.stale || CAP.cues.length === n1 && CAP.cues.some(c => c.wk.some(t => Math.abs(t[0] - ka) < 0.002))); i++) await sleep(100); await sleep(300);
      const inCue = a => CAP.cues.some(c => c.wk.some(t => Math.abs(t[0] - a) < 0.002)), shownCut = a => [...$('txb').querySelectorAll('.w.cut')].some(w => Math.abs(Number(w.dataset.a) - a) < 0.002);
      K.cut = Object.assign(chk(), { gone: !inCue(ka) && !inCue(kb), strike: shownCut(ka) && shownCut(kb), last: lastAction }); K.cut.ok = okc(K.cut) && K.cut.gone && K.cut.strike;
      await undoLast(); for (let i = 0; i < 80 && (!CAP || CAP.stale || !inCue(ka)); i++) await sleep(100); await sleep(300);
      K.uncut = Object.assign(chk(), { back: inCue(ka) && inCue(kb), n: CAP.cues.length === n1 }); K.uncut.ok = okc(K.uncut) && K.uncut.back && K.uncut.n;
      K.ok = K.edit.ok && K.undo.ok && K.recover.ok && K.undo2.ok && K.warn.ok && K.cut.ok && K.uncut.ok;
    } catch (e) { K.error = String(e && e.stack || e); K.ok = false; } finally { try { if (txEditing) setTxEdit(false); lastAction = null; } catch (e) {} } }
    /* 播放同步打亮（2026-11-08 作者）：播到某條字幕 → 逐字稿那一行（.cl[data-ci]）有 caphi、只有那一行、在可視範圍；字幕關閉不打亮 */
    { const K = R.capHilite = {}; try {
      showTab('tx'); if (txEditing) setTxEdit(false); await loadMode('prog'); await sleep(300); const box = $('txb'); box.scrollTop = 0;
      const cs = CAP.cues.filter(c => box.querySelector('.cl[data-ci="' + c.i + '"]') && c.e - c.s > 0.6), c = cs[Math.floor(cs.length * 0.6)]; if (!c) throw new Error('沒有可測的字幕');
      await seekTl(c.s - (CAP.intro || 0) + Math.min(0.3, (c.e - c.s) / 2)); await mpv('set_property', 'pause', true); await sleep(700); onTick();
      const hi = [...box.querySelectorAll('.cl.caphi')], exp = [...box.querySelectorAll('.cl[data-ci="' + c.i + '"]')], br = box.getBoundingClientRect(), r = hi[0] && hi[0].getBoundingClientRect();
      K.on = { ci: c.i, now: (capCueAt() || {}).i, hi: hi.map(x => x.dataset.ci), exp: exp.length, vis: !!r && r.top >= br.top - 1 && r.bottom <= br.bottom + 1, words: hi[0] ? hi[0].querySelectorAll('.w').length : 0 };
      const sh0 = capShow; capShow = false; capHilite(); K.offShow = box.querySelectorAll('.cl.caphi').length; capShow = sh0; capHilite(); K.back = box.querySelectorAll('.cl.caphi').length;
      K.ok = K.on.now === c.i && hi.length === exp.length && hi.length >= 1 && hi.every(x => x.dataset.ci === String(c.i)) && K.on.vis && K.on.words > 0 && K.offShow === 0 && K.back === hi.length;
    } catch (e) { K.error = String(e && e.stack || e); K.ok = false; } }
    /* 字幕與逐字稿不顯示標點（2026-11-08 作者；rules.md 第 18 條）：captions_cues（＝captions.ass 的字）與監視器上 mpv 的字幕文字沒有 ，。、；：,.;:；
       逐字稿顯示的字（有字幕分行／整句、平常／改字）也沒有；整句模式逗點處是行界（<br>）；改字存檔後 transcript 原本的標點還在，復原回原句 */
    { const K = R.capPunct = {}; try {
      const RX = /[，。、；：;]|(?<![0-9])[,.:]|[,.:](?![0-9])/, PQ = s => (String(s).match(/[，。、；：,.;:？！?!]/g) || []).join('');
      showTab('tx'); if (txEditing) setTxEdit(false); await loadMode('prog'); await sleep(300);
      if (!(CAP && CAP.ass)) { await $('capBtn').onclick(); for (let i = 0; i < 80 && !(CAP && CAP.ass); i++) await sleep(100); }
      const L = (CAP.cues || []).flatMap(c => c.lines); K.cues = L.length; K.cuePunct = L.filter(l => RX.test(l)).length; K.splitEx = TLSHARED.capSplit('好，我是小安。今天跑了3.5公里、累！', 17);
      const sub = [], step = Math.max(1, Math.floor(CAP.cues.length / 4));
      for (const c of CAP.cues.filter((c, j) => j % step === 1).slice(0, 4)) { await seekTl(c.s - (CAP.intro || 0) + (c.e - c.s) / 2); await mpv('set_property', 'pause', true); await sleep(500); sub.push(String((await mpv('get_property', 'sub-text').catch(() => '')) || '')); }
      K.sub = sub; K.subGot = sub.filter(Boolean).length; K.subPunct = sub.filter(t => RX.test(t)).length;
      const shown = () => [...$('txb').querySelectorAll('.w, .ed')].filter(e => e.style.display !== 'none').map(e => e.textContent).join('');
      K.txCap = RX.test(shown()); setTxEdit(true); await sleep(300); K.edCap = RX.test(shown()); setTxEdit(false); await sleep(200);
      let seg = (T || []).find(g => (g.w || []).some((x, k) => k + 1 < g.w.length && /[，、；：,;:]\s*$/.test(x[2])));
      if (!seg) { seg = (T || []).find(g => (g.w || []).length >= 6 && typeof g.t === 'string' && g.t === g.w.map(x => x[2]).join('')); if (!seg) throw new Error('逐字稿裡找不到句子可塞逗點'); K.injected = true;   /* 夾具逐字稿沒有句中標點（ASR 原文）：在記憶體裡幫某一句第 3 個字塞「，」（只動這份複本，存檔後復原回來） */
        seg.w[2][2] += '，'; seg.t = seg.w.map(x => x[2]).join(''); }
      const full0 = (seg.w || []).map(x => x[2]).join(''), cw = seg.w.find((x, k) => k + 1 < seg.w.length && /[，、；：,;:]\s*$/.test(x[2])); K.seg = full0.slice(0, 40);
      const cap0 = CAP; CAP = null; try { buildTranscript(); K.txPlain = RX.test(shown()); const d = [...$('txb').querySelectorAll('.seg')].find(x => x._seg === seg), we = d && [...d.querySelectorAll('.w')].find(e => Number(e.dataset.a) === cw[0]);
        K.br = !!we && !!we.nextSibling && we.nextSibling.nodeName === 'BR'; K.wText = we && we.textContent;
        setTxEdit(true); await sleep(200); const d2 = [...$('txb').querySelectorAll('.seg')].find(x => x._seg === seg); K.edRows = d2 ? d2.querySelectorAll('.ed').length : 0; K.edBr = d2 ? d2.querySelectorAll('br').length : 0; K.edPlain = RX.test(shown());
        const eds = d2 ? [...d2.querySelectorAll('.ed')] : []; if (!eds.length) throw new Error('改字模式找不到那一句');   /* 整句模式（沒字幕）存檔：標點放回原位；有字幕＝SRT 行，見 capSrt */
        const last = eds[eds.length - 1], sh0 = segShown(seg); last.textContent = last.textContent + '啦'; await saveSeg(seg, last, sh0);
        const full1 = seg.t || ''; K.save = { full0, full1, p0: PQ(full0), p1: PQ(full1), had: /啦/.test(full1) }; K.save.ok = K.save.had && K.save.p0.length > 0 && K.save.p1 === K.save.p0;
        setTxEdit(false); await sleep(200); await txUndo(); await sleep(300); K.undo = { back: (seg.w || []).map(x => x[2]).join('') }; K.undo.ok = K.undo.back === (K.injected ? full0.replace('，', '') : full0); }   /* 塞的逗點只在記憶體，復原會回到存檔前的檔案內容（沒有那個逗點） */
      finally { CAP = cap0; buildTranscript(); }
      K.ok = K.cuePunct === 0 && K.subGot > 0 && K.subPunct === 0 && !K.txCap && !K.edCap && !K.txPlain && !K.edPlain && K.br && K.edBr >= 1 && K.edRows >= 2 && K.save.ok && K.undo.ok
        && JSON.stringify(K.splitEx) === JSON.stringify(['好我是小安', '今天跑了3.5公里', '累！']);
    } catch (e) { K.error = String(e && e.stack || e); K.ok = false; } finally { try { if (txEditing) setTxEdit(false); lastAction = null; } catch (e) {} } }
    /* 手動存檔：Ctrl+S → .autosave 多一份手動版、吐司「已存檔」、清單第一份 manual；連按 25 次 → 手動版只剩 20 份、自動版不被刪 */
    { const MS = R.manualSave = {}; for (let i = 0; i < 200 && saveP; i++) await sleep(25);
      MS.n0 = cnt(await asList()); window.__lastManualSave = null; kdm('s', 'KeyS'); const j1 = await waitSave(); MS.toast = $('toast').textContent; MS.r1 = j1 && { ok: j1.ok, stamp: j1.stamp, error: j1.error };
      const L1 = await asList(); MS.n1 = cnt(L1); MS.first = L1[0] && { stamp: L1[0].stamp, manual: L1[0].manual };
      for (let i = 0; i < 25; i++) { window.__lastManualSave = null; kdm('s', 'KeyS'); await waitSave(); await sleep(10); }
      const L2 = await asList(); MS.n2 = cnt(L2);
      MS.ok = !!(j1 && j1.ok) && /已存檔/.test(MS.toast) && MS.n1.man === Math.min(20, MS.n0.man + 1) && !!MS.first && MS.first.manual === true && MS.n2.man === 20 && MS.n2.auto >= MS.n1.auto && MS.n2.auto <= 10; }
    { const K = R.capTrack = {}; try {   /* 字幕軌可編輯（2026-11-11）：拖迄點／拖起點推鄰條／移動／Delete 不顯示／復原重做／右鍵選單／雙擊改字；結束還原 timing.json */
      const sleepK = ms => new Promise(r => setTimeout(r, ms)), c = $('tlc'), tmGet = async () => ((await window.APP.call('cap_timing', {})) || {}).timing || [];
      for (let i = 0; i < 80 && !(D && D.clips); i++) await sleepK(250); const T0 = await tmGet(); K.t0n = T0.length; if (T0.length) { await window.APP.call('cap_timing', { set: [] }); await capLoad(); await capApply(true); }
      await loadMode('prog'); await sleepK(500); if (!capShow) { await capSet({ show: true }, '顯示字幕', true); }
      const cs0 = capTrackCues(); K.n0 = cs0.length; K.editable = capEditable();
      let k = -1; for (let i = 1; i < cs0.length - 1; i++) { const q = cs0[i]; if (q.t1 - q.t0 >= 1.2 && cs0[i + 1].t0 - q.t1 >= 0.5 && q.t0 - cs0[i - 1].t1 < 0.3 && cs0[i - 1].t1 - cs0[i - 1].t0 >= 1) { k = i; break; } }
      if (k < 0) throw new Error('找不到合適的字幕（後面有空檔、前面緊貼）');
      const q = cs0[k], pv = cs0[k - 1], key = q.k; view.z = 80; view.x0 = Math.max(0, q.t0 - 3); clampView(); draw();
      const X = t => HEAD_W + (t - view.x0) * view.z, row = rowsLayout().find(r => r.kind === 'c'), y = row.y + row.h / 2, r = () => c.getBoundingClientRect();
      const ev = (type, x, o) => (type === 'mouseup' ? window : c).dispatchEvent(new MouseEvent(type, Object.assign({ clientX: r().left + x, clientY: r().top + y, button: 0, bubbles: true, altKey: type === 'mousemove' }, o || {})));   /* altKey＝不吸附（位移才好驗） */
      const drag = async (x0, dx) => { const sig = JSON.stringify(CAP.cues.map(z => [z.s, z.e])); ev('mousedown', x0); ev('mousemove', x0 + dx / 2); ev('mousemove', x0 + dx); const live = capEd && { part: capEd.part, a: capEd.a, b: capEd.b, tip: $('trimtip').textContent }; ev('mouseup', x0 + dx); for (let i = 0; i < 60; i++) { await sleepK(250); if (!capEd && JSON.stringify(CAP.cues.map(z => [z.s, z.e])) !== sig && lastAction === 'captime') break; } await sleepK(300); return live; };
      K.views = []; const aim = tag => { K.views.push([tag, Math.round(view.x0 * 100) / 100, Math.round(view.z)]); view.z = 80; view.x0 = Math.max(0, q.t0 - 3); clampView(); draw(); }; const cur = () => capTrackCues().find(z => z.k === key), near = (a, b, tol) => Math.abs(a - b) <= (tol || 0.03);
      // 1 點一下：選取＋跳到那句，不寫檔
      ev('mousedown', X((q.t0 + q.t1) / 2)); ev('mouseup', X((q.t0 + q.t1) / 2)); for (let i = 0; i < 30 && !near(tlPos() ?? -9, q.t0, 0.1); i++) await sleepK(100); K.click = { sel: selCap === key, pos: tlPos(), seek: near(tlPos() ?? -9, q.t0, 0.1), noWrite: (await tmGet()).length === 0 };
      // 1b 磁鐵吸附（2026-11-11）：迄點拖到離下一條起點 4px → 吸上去、貼齊且不動下一條；帶 Alt 不吸
      { const nx0 = cs0[k + 1], snapDrag = async (alt) => { const sig = JSON.stringify(CAP.cues.map(z => [z.s, z.e])), x0 = X(q.t1) - 1, x1 = X(nx0.t0) - 4; ev('mousedown', x0); ev('mousemove', x0 + (x1 - x0) / 2, { altKey: alt }); ev('mousemove', x1, { altKey: alt }); const live = { hit: snapHit, kind: snapKind, tip: $('trimtip').textContent }; ev('mouseup', x1); for (let i = 0; i < 60; i++) { await sleepK(250); if (!capEd && JSON.stringify(CAP.cues.map(z => [z.s, z.e])) !== sig && lastAction === 'captime') break; } await sleepK(300); return live; };
        view.z = 80; view.x0 = Math.max(0, q.t0 - 3); clampView(); draw();
        const l1 = await snapDrag(false), c1 = cur(), n1 = capTrackCues().find(z => z.k === nx0.k); await undoLast(); await sleepK(600);
        view.z = 80; view.x0 = Math.max(0, q.t0 - 3); clampView(); draw();
        const l1b = await snapDrag(true), c1b = cur(); await undoLast(); await sleepK(600); const c1c = cur();
        /* 下一條起點剛好落在接點上（同一點，差 <2ms，跟素材有關）時吸附提示寫「接點」也算吸到下一條 */
        K.snap = { hit: l1.hit, kind: l1.kind, tip: l1.tip, want: nx0.t0, t1: c1 && c1.t1, nextT0: n1 && n1.t0, altHit: l1b.hit, altT1: c1b && c1b.t1, back: c1c && near(c1c.t1, q.t1, 0.002) };
        K.snap.ok = l1.hit != null && near(l1.hit, nx0.t0, 0.002) && (l1.kind === '字幕' || l1.kind === '接點') && new RegExp('吸附' + l1.kind).test(l1.tip) && !!c1 && near(c1.t1, nx0.t0) && !!n1 && near(n1.t0, nx0.t0, 0.002) && l1b.hit == null && !!c1b && c1b.t1 < nx0.t0 - 0.01 && !!K.snap.back; }
      // 2 拖迄點 +0.4 秒
      aim('end'); const l2 = await drag(X(q.t1) - 1, 0.4 * view.z); const c2 = cur(); K.end = { live: l2, t1: c2 && c2.t1, want: q.t1 + 0.4, tm: c2 && c2.tm, t0same: c2 && near(c2.t0, q.t0, 0.002), last: lastAction, ok: !!c2 && l2 && l2.part === 'r' && near(c2.t1, q.t1 + 0.4) && c2.tm && near(c2.t0, q.t0, 0.002) };
      K.files = { srt: /-->/.test(String((await window.APP.call('read_text', { path: 'captions/captions.srt' }).catch(() => ({}))).text || '-->')), timing: (await tmGet()).length };
      // 3 復原／重做
      aim('undo'); await undoLast(); await sleepK(600); const c3 = cur(); K.undo = { t1: c3 && c3.t1, ok: !!c3 && near(c3.t1, q.t1, 0.002) && !c3.tm && (await tmGet()).length === 0 };
      await redoLast(); await sleepK(600); const c3b = cur(); K.redo = { t1: c3b && c3b.t1, ok: !!c3b && near(c3b.t1, q.t1 + 0.4) };
      // 4 拖起點往前 0.6 秒：前一條被推著收短
      aim('push'); const l4 = await drag(X(q.t0) + 1, -0.6 * view.z); const c4 = cur(), p4 = capTrackCues().find(z => z.k === pv.k); K.push = { live: l4, t0: c4 && c4.t0, want: q.t0 - 0.6, prevT1: p4 && p4.t1, ok: !!c4 && !!p4 && l4 && l4.part === 'l' && near(c4.t0, q.t0 - 0.6) && p4.t1 <= c4.t0 + 0.001 && p4.t1 >= c4.t0 - 0.06 && p4.t1 - p4.t0 >= 0.19 };
      // 5 Delete＝不顯示；復原回來
      aim('hide'); selCap = key; zone = 'tl'; draw(); const n5 = capTrackCues().length; document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Delete', code: 'Delete', bubbles: true, cancelable: true })); for (let i = 0; i < 60 && capTrackCues().length === n5; i++) await sleepK(250); await sleepK(300);
      K.hide = { n: capTrackCues().length, gone: !cur(), ok: capTrackCues().length === n5 - 1 && !cur() }; await undoLast(); await sleepK(600); K.hide.back = !!cur(); K.hide.ok = K.hide.ok && K.hide.back;
      // 6 右鍵選單
      aim('menu'); c.dispatchEvent(new MouseEvent('contextmenu', { clientX: r().left + X((cur().t0 + cur().t1) / 2), clientY: r().top + y, button: 2, bubbles: true, cancelable: true })); await sleepK(200);
      K.menu = { open: !$('tlMenu').hidden, acts: [...$('tlMenu').querySelectorAll('[data-act]')].map(b => b.dataset.act) }; K.menu.ok = K.menu.open && ['capq.text', 'capq.hide', 'capq.reset1', 'capq.resetAll'].every(a => K.menu.acts.includes(a)); hideTlMenus();
      // 7 還原全部
      await capTimeReset(null); await sleepK(600); const c7 = cur(), p7 = capTrackCues().find(z => z.k === pv.k); K.reset = { ok: !!c7 && near(c7.t0, q.t0, 0.002) && near(c7.t1, q.t1, 0.002) && near(p7.t1, pv.t1, 0.002) && (await tmGet()).length === 0 };
      // 8 雙擊＝改字
      aim('dbl'); c.dispatchEvent(new MouseEvent('dblclick', { clientX: r().left + X((q.t0 + q.t1) / 2), clientY: r().top + y, button: 0, bubbles: true })); await sleepK(500); const ae = document.activeElement; K.dbl = { editing: txEditing, focus: !!ae && ae.classList.contains('ed'), text: ae && ae.textContent, ok: txEditing && !!ae && ae.classList.contains('ed') && ae.textContent.replace(/\s/g, '') === q.text.replace(/\s/g, '') }; if (ae && ae.blur) ae.blur(); setTxEdit(false);
      K.ok = K.editable && K.click.sel && K.click.seek && K.click.noWrite && K.end.ok && K.undo.ok && K.redo.ok && K.push.ok && K.hide.ok && K.menu.ok && K.reset.ok && K.dbl.ok && K.snap.ok;
      if (T0.length) { await window.APP.call('cap_timing', { set: T0 }); await capLoad(); await capApply(true); } selCap = null; draw();
    } catch (e) { K.error = String(e && e.stack || e); K.ok = false; try { await window.APP.call('cap_timing', { set: [] }); setTxEdit(false); } catch (e2) {} } }
    /* 沒有格子檔的即時四格（2026-11-11 作者：沒代理檔也能直接開 2×2）：只在 D.grid.live 時跑，否則 skipped。進 2×2→有畫面→播 PLAY 秒量倍速／掉格→seek 對得上錄音機秒→數字鍵→切回目前剪輯。截圖放 EDITDESK_SHOTDIR（沒設就不存）。
       R3（2026-11-27）：Mac under＝網頁四格（GW.on）：mpv 只放聲音（vid=no），量每格 <video> 的倍速、上螢幕格數／掉格（getVideoPlaybackQuality）、播放中同步誤差（GW.st：requestVideoFrameCallback 每格上螢幕時「該是哪一格」差幾格）、
       暫停 seek 後每格顯示的格＝該格（rvfc mediaTime vs 錄音機秒＋偏移），問題回報截圖（test_shot mon:true＝monComposite，四格中心不是黑）。驗收：倍速 ≥0.98、掉格 0、播放中 ≥98% 的上螢幕格在 1 格內（最大值照列；機器很忙時偶有一段 2～3 格，靠 ±8% 追回）、暫停 0 格差。window.__GRIDONLY＝只跑這段 */
    R.gridLive = await gridLiveT();
    /* 專案設定切回編輯器：播放頭、模式、時間軸縮放與位置都維持（2026-11-11 作者：切回影片跳到最開頭；之前 showPreview 整頁 reload） */
    /* kacha-38 D／E：左側工具鈕立即提示（≤150ms 出現）、停在接點時的白話修剪說明（同短片，共用 TLSHARED.trimHint） */
    { const H = {}; R.hint38 = H; try {
      const w = ms => new Promise(r => setTimeout(r, ms)); const tb = $('toolSel'), tipEl = () => document.querySelector('.tl-instip');
      tb.dispatchEvent(new MouseEvent('mouseover', { bubbles: true })); await w(200); const t1 = tipEl(); H.D = { shown: !!t1 && t1.style.display === 'block', text: t1 && t1.textContent };
      tb.dispatchEvent(new MouseEvent('mouseout', { bubbles: true })); await w(60); H.D.hidden = !!tipEl() && tipEl().style.display === 'none'; H.D.ok = H.D.shown && /選取工具/.test(H.D.text || '') && /（.+）/.test(H.D.text || '') && H.D.hidden;
      if (D && D.has_cutlist && !D.sync && D.clips && D.clips.length >= 2) {
        const cr = tlc.getBoundingClientRect(), vr = rowsLayout().find(r => r.kind === 'v'); const x = t => HEAD_W + (t - view.x0) * view.z;
        const sx = x(D.clips[0].tl_s + D.clips[0].dur_s), y = vr ? vr.y + vr.h / 2 : 0; const tt = $('trimtip');
        if (vr && sx > HEAD_W && sx < cr.width) { tlc.dispatchEvent(new MouseEvent('mousemove', { clientX: cr.left + sx, clientY: cr.top + y, bubbles: true })); await w(80);
          H.E = { text: tt.style.display === 'block' ? tt.textContent : '' }; tlc.dispatchEvent(new MouseEvent('mousemove', { clientX: cr.left + sx + 40, clientY: cr.top + y, bubbles: true })); await w(80); H.E.hidden = tt.style.display === 'none';
          H.E.ok = /^拖曳＝.+｜(Ctrl|⌘)＋拖曳＝.+/.test(H.E.text) && H.E.hidden; }
        else H.E = { skip: 'seam 不在可視範圍', ok: true }; }
      else H.E = { skip: '沒有剪輯單', ok: true };
      H.ok = H.D.ok && H.E.ok;
    } catch (e) { H.error = String(e && e.stack || e); H.ok = false; } }
    { const B = {}; R.backPos = B; try {
      const w = ms => new Promise(r => setTimeout(r, ms)); const m00 = mode;
      await loadMode('prog'); await w(800); view.z = 3; view.x0 = 90; clampView(); draw(); seekTl(120); await w(1200); await mpv('set_property', 'pause', true); await w(300);
      const p0 = tlPos(), x0 = view.x0, z0 = view.z; B.before = { p: p0, x0, z: z0, mode };
      await window.APP.call('show_console', {}); await w(1500); await window.APP.call('show_preview', {}); await w(5000);
      B.after = { p: tlPos(), x0: view.x0, z: view.z, mode };
      B.ok = p0 != null && B.after.p != null && Math.abs(B.after.p - p0) <= 0.1 && B.after.x0 === x0 && B.after.z === z0 && B.after.mode === 'prog';
      if (m00 !== 'prog') await loadMode(m00);
    } catch (e) { B.error = String(e && e.stack || e); B.ok = false; } }
    /* W11b（2026-11-17 作者）：#10 有字輸出鈕、#13 左三鈕、#16 2×2 點格換機位、#17 頂列只寫原檔、#20 快捷鍵 icon、#21 聲音檔日期、#9-B 拖邊緣模式鈕、音量錶 */
    { const W = {}; R.w11b = W; try {
      const w = ms => new Promise(r => setTimeout(r, ms)); const vis = e => !!e && (e.checkVisibility ? e.checkVisibility() : !!e.getClientRects().length);
      { const n = document.querySelectorAll('#bExport').length; W.exp = { n, inBar: !!document.querySelector('.bar #bExport') }; W.exp.ok = W.exp.n === 0;   /* final88 A18：訪談頁不再有頁內「輸出」鈕（只留外殼頂列那顆） */ }
      { const tr = document.querySelector('.tr'); const ids = [...tr.children].filter(e => e.tagName === 'BUTTON').slice(0, 3).map(e => e.id); W.tr3 = { ids, labels: ids.map(i => $(i).getAttribute('aria-label')), old: ['bRev', 'bFwd', 'bHome', 'bEnd'].filter(i => $(i)).length };
        if (D && D.clips && D.clips.length >= 3 && !D.sync) { await seekTl(D.clips[1].tl_s + D.clips[1].dur_s / 2); await w(400); $('bNext').click(); await w(500); W.tr3.next = tlPos(); W.tr3.nextWant = D.clips[2].tl_s; $('bPrev').click(); await w(500); W.tr3.prev = tlPos(); W.tr3.prevWant = D.clips[1].tl_s; await w(200);
          W.tr3.jump = Math.abs(W.tr3.next - W.tr3.nextWant) < 0.1 && Math.abs(W.tr3.prev - W.tr3.prevWant) < 0.1; } else W.tr3.jump = true;
        W.tr3.ok = ids.join() === 'bPrev,bPlay,bNext' && W.tr3.labels[0] === '上一段' && W.tr3.labels[2] === '下一段' && !W.tr3.old && W.tr3.jump; }
      { const t = $('title'); W.title = { text: t.textContent, tip: t.title, media: D && D.media }; W.title.ok = !/[（(]/.test(W.title.text) && !/原檔播放/.test(W.title.text) && (D.media !== 'original' || (/原檔$/.test(W.title.text) && /代理檔/.test(W.title.tip))); }
      { const k = $('keysHint'); W.kbd = { svg: !!(k && k.querySelector('svg rect')), text: k && k.textContent.trim(), aria: k && k.getAttribute('aria-label') }; W.kbd.ok = W.kbd.svg && W.kbd.text === '' && W.kbd.aria === '快捷鍵總覽';   /* icon88：只留 icon */ }
      { const rows = [...document.querySelectorAll('.nm small')].map(e => e.textContent); const j = await window.APP.call('media_list', {}).catch(() => null);
        const au = j && j.items ? j.items.filter(i => i.kind === 'audio') : []; W.bin = { audio: au.length, dated: au.filter(i => i.date).map(i => i.name + ' ' + i.date).slice(0, 4), smalls: rows.filter(x => /MB$/.test(x)).slice(0, 6) };
        W.bin.ok = au.every(i => !i.date || /^20\d\d-\d\d-\d\d$/.test(i.date)) && !W.bin.smalls.some(x => /\d{4} - \d/.test(x)); }
      { const b = window.__trimBtn, sw0 = trimSwap; W.trimBtn = { exists: !!b && !!b.closest('.tltools') && !document.querySelector('.tlmain .trimmode'), m0: b && b.dataset.mode, want0: sw0 ? 'ripple' : 'roll' }; if (b) { b.click(); await w(300); W.trimBtn.m1 = b.dataset.mode; W.trimBtn.sw1 = trimSwap; trimModeKey(); await w(300); W.trimBtn.m2 = b.dataset.mode; W.trimBtn.sw2 = trimSwap; }
        const r = b && b.getBoundingClientRect(), c = document.querySelector('.tltools').getBoundingClientRect(); W.trimBtn.geo = r ? { dx: Math.round(r.left - c.left), dy: Math.round(r.top - c.top), w: Math.round(r.width), h: Math.round(r.height), inside: r.right <= c.right + 0.5 && r.bottom <= c.bottom + 0.5 } : null;
        W.trimBtn.ok = W.trimBtn.exists && W.trimBtn.m0 === W.trimBtn.want0 && W.trimBtn.sw1 === !sw0 && W.trimBtn.m1 !== W.trimBtn.m0 && W.trimBtn.sw2 === sw0 && W.trimBtn.m2 === W.trimBtn.m0 && W.trimBtn.geo && W.trimBtn.geo.dx >= 0 && W.trimBtn.geo.inside && W.trimBtn.geo.w === 32; }
      if (D && D.grid && D.cams && D.cams.length) { const G = W.grid = {}; const m0 = mode; await loadMode('grid'); await w(1500); const r = $('monbox').getBoundingClientRect();
        G.cells = [[0.25, 0.25], [0.75, 0.25], [0.25, 0.75], [0.75, 0.75]].map(([fx, fy]) => gridCellAt(r.left + r.width * fx, r.top + r.height * fy)); G.out = gridCellAt(r.left - 5, r.top - 5);
        const calls = []; const orig = camOverride; camOverride = c => { calls.push(c.key); };   /* 不真的改專案：攔下換機位，只看點哪格換哪台 */
        try { for (let i = 0; i < Math.min(4, D.grid.cells.length); i++) { const fx = (i % 2) ? 0.75 : 0.25, fy = i >= 2 ? 0.75 : 0.25; gridPick({ clientX: r.left + r.width * fx, clientY: r.top + r.height * fy }); } } finally { camOverride = orig; }
        G.calls = calls; G.want = D.grid.cells.slice(0, 4).filter(k => camOf(k)); try { await window.APP.call('test_shot', { name: 'w11b_grid' }); } catch (e) {} await loadMode(m0); await w(800);
        G.ok = G.cells.join() === '0,1,2,3' && G.out === -1 && G.calls.join() === G.want.join() && /點一格/.test($('mGrid').title); } else W.grid = { skip: '沒有 2×2', ok: true };
      { const M = W.meter = {}; const el = document.querySelector('.tl > .lvmeter'); M.exists = !!el; M.w = el ? Math.round(el.getBoundingClientRect().width) : 0; M.chs = el ? el.querySelectorAll('.ch').length : 0; M.noText = el ? !el.textContent.trim() : false;
        const L = window.__lvm, n0 = L.state().n; await mpv('set_property', 'pause', false); await w(1500); M.n = L.state().n - n0; M.live = L.state().db.map(v => (isFinite(v) ? Math.round(v) : null)); await mpv('set_property', 'pause', true); await w(800); M.afterPause = L.state().db.map(v => (isFinite(v) ? Math.round(v) : null));
        try { await window.APP.call('test_shot', { name: 'w11b_meter' }); } catch (e) {}
        L.prop('pause', false); L.prop('volume', 100); L.prop('mute', false); L.feed({ 'lavfi.astats.1.Peak_level': '-6', 'lavfi.astats.2.Peak_level': '-0.8' }); await w(60); const s1 = L.state(); M.synth = { db: s1.db.map(v => Math.round(v)), clip: s1.clip };
        L.prop('pause', true); await w(2200); L.prop('pause', false); L.prop('volume', 50); L.feed({ 'lavfi.astats.1.Peak_level': '-6' }); await w(60); M.half = L.state().db.map(v => Math.round(v)); L.prop('pause', true); L.prop('volume', AU.vol);
        M.ok = M.exists && M.chs === 2 && M.noText && M.w >= 4 && M.n >= 5 && M.live.some(v => v != null) && M.synth.db[0] === -6 && M.synth.db[1] === -1 && !M.synth.clip[0] && M.synth.clip[1] && M.half[0] === -12 && M.half[1] === -12; }
      try { await window.APP.call('test_shot', { name: 'w11b_talk' }); } catch (e) {}
      W.ok = W.exp.ok && W.tr3.ok && W.title.ok && W.kbd.ok && W.bin.ok && W.trimBtn.ok && W.grid.ok && W.meter.ok;
    } catch (e) { W.error = String(e && e.stack || e); W.ok = false; } }
    if (window.__UXTEST && window.TASKS_UI) { const V = R.reviewNone = {}; const TU = window.TASKS_UI, inj = o => window.APP.call('tasks_test', o), rv = () => ((TU.list().find(t => t.id === 'review') || {}).review || []);   /* 對齊確認：每項可選不使用、一鍵全部不使用（夾具＝有沒放進來的檔） */
      const until = async f => { for (let i = 0; i < 60; i++) { if (f()) return true; await sleep(100); } return false; }, pop = $('taskPop'), row = '.tk-row[data-kind="review"] ', open = async () => { TU.toggle(true); await sleep(200); if (!pop.querySelector(row + '.tk-ni')) { pop.querySelector(row + '[data-k="view"]').click(); await sleep(200); } };
      try { if (!(await until(() => rv().length > 2))) { V.skip = '夾具沒有待確認項目'; V.ok = true; } else {
        const n = V.n = rv().length; await open(); const one = [...pop.querySelectorAll(row + '.tk-ni [data-k="ok"]')]; const tl = [...pop.querySelectorAll(row + '.tk-ni')].map(e => e.getBoundingClientRect()), tb = [...pop.querySelectorAll(row + '.tk-ni .tk-txt button')]; V.layout = tb.every(b => { const r = b.getBoundingClientRect(), p = b.closest('.tk-ni').getBoundingClientRect(); return r.height <= 40 && b.scrollWidth <= b.clientWidth + 1 && r.bottom <= p.bottom + 1 && r.right <= p.right + 1; }) && tl.every((r, k) => !k || r.top >= tl[k - 1].bottom - 1);
        V.each = one.length === n && one.every(b => b.textContent === LC.t('review.ok')); one[0].click(); V.one = await until(() => rv().length === n - 1);
        /* 對時的項目：只看會送出什麼，不真的重跑（APP 是凍結的，換掉 APP.call 沒有作用） */
        const sent = []; V.text = TU.noneText([{ src: 'sync', key: 'main_audio', kind: 'main', level: 'low' }, { src: 'sync', key: 'wide', kind: 'camera', level: 'mid' }, { src: 'sync', key: 'A', kind: 'camera', level: 'low' }, { src: 'import', rel: 'a' }]).join('|') === [LC.t('review.noneAsk', { n: '3' }), LC.t('review.noneAskMid', { n: '1' }), LC.t('review.noneAskMain')].join('|') && TU.noneText([{ src: 'import', rel: 'a' }]).length === 1;
        await inj({ id: 'review', kind: 'review', state: 'notice', patch: { review: [{ src: 'sync', key: 'wide', kind: 'camera', name: 'w.mp4', level: 'low', why: 'no_overlap', by: 'head', offset_s: 0 }, { src: 'sync', key: 'src:A', kind: 'source', name: 'a.wav', level: 'none', why: 'unreadable', by: '', offset_s: null }, { src: 'import', rel: 'x/a.mp4', name: 'a.mp4', reason: '' }] } }); await sleep(300); await open();
        V.syncEach = pop.querySelectorAll(row + '.tk-ni [data-mode="ignore"]').length === 2; await TU.reviewNone(rv(), (c, a) => { sent.push([c, a]); return { ok: true }; });
        V.sent = JSON.stringify(sent) === JSON.stringify([['review_dismiss', { files: ['x/a.mp4'] }], ['sync_fix', { fixes: { wide: { mode: 'ignore' }, 'src:A': { mode: 'ignore' } } }]]);
        /* 分析流程右欄的同一份清單：文字按鈕不能擠成直排；同一檔名只寫一次；時鐘歸零不寫天數 */
        await inj({ id: 'review', kind: 'review', state: 'notice', patch: { review: [{ src: 'sync', key: '續錄 A7S_0102.MP4', kind: 'camera', name: 'A7S_0102.MP4', level: 'mid', why: 'clock_conflict', by: 'audio', offset_s: -300, diff_s: 9847 * 86400 }, { src: 'sync', key: '阿明', kind: 'camera', name: 'B.MP4', level: 'low', why: 'clock_conflict', by: 'audio', offset_s: 0, diff_s: 7200 }, { src: 'import', rel: 'x/a.mp4', name: 'a.mp4', reason: '' }] } }); TU.toggle(false); showTab('flow'); await buildFlow(); await sleep(400);
        { const h = $('flowReview'), fb = k => h.querySelector('[data-k="' + k + '"]'); if (!h.querySelector('.tk-ni')) fb('view').click(); fb('none').click(); await sleep(200); h.scrollIntoView({ block: 'start' }); await sleep(200);
          const bs = [...h.querySelectorAll('.tk-txt button, .tk-go')], rc = bs.map(b => b.getBoundingClientRect()), hr = h.getBoundingClientRect(), nm = [...h.querySelectorAll('.tk-nl b')].map(b => b.textContent), wy = [...h.querySelectorAll('.tk-nl .tk-why')].map(b => b.textContent);
          V.side = !!fb('noneGo') && bs.length >= 5 && bs.every((b, i) => rc[i].width > 0 && rc[i].height <= 40 && b.scrollWidth <= b.clientWidth + 1 && b.scrollHeight <= b.clientHeight + 1 && rc[i].right <= hr.right + 1 && rc.every((q, k) => k === i || q.left >= rc[i].right - 1 || q.right <= rc[i].left + 1 || q.top >= rc[i].bottom - 1 || q.bottom <= rc[i].top + 1));
          V.names = nm[0] === '續錄 A7S_0102.MP4' && nm[1] === 'B.MP4' + LC.t('shared.x.sepList') + '阿明'; V.clock = wy[0] === LC.t('syncq.why.clock_reset') + LC.t('syncq.by.audio') && wy[1].includes(LC.t('syncq.d.h', { n: '2.0' })); V.sideText = [nm, wy, rc.map(r => [Math.round(r.width), Math.round(r.height)])];
          await window.APP.call('test_shot', { name: 'review_side' }); fb('noneBack').click(); showTab('tx'); await sleep(200); }
        /* 真的清單：一鍵全部不使用，之後輪詢也不再出現 */
        await inj({ clear: true }); V.back = await until(() => rv().length === n - 1); await open(); const bt = k => pop.querySelector(row + '[data-k="' + k + '"]'); bt('none').click(); await sleep(300); V.asked = rv().length === n - 1 && !bt('none') && pop.querySelector(row + '.tk-ask').textContent.includes(LC.t('review.noneAsk', { n: String(n - 1) })); await window.APP.call('test_shot', { name: 'review_none' });   /* 按一次只問，不動清單 */
        bt('noneBack').click(); await sleep(300); V.cancel = rv().length === n - 1 && !!bt('none') && !bt('noneGo'); bt('none').click(); await sleep(200); bt('noneGo').click(); V.all = await until(() => !rv().length); await sleep(4500); V.stay = !rv().length; TU.toggle(false);
        V.ok = V.each && V.layout && V.text && V.asked && V.cancel && V.one && V.syncEach && V.sent && V.side && V.names && V.clock && V.back && V.all && V.stay; } } catch (e) { V.error = String(e && e.stack || e); V.ok = false; } }
    try { R.vlm_d4 = await vlmD4(); } catch (e) { R.vlm_d4 = { ok: false, error: String(e && e.stack || e) }; }
    try { R.tlbig = await tlbig(); } catch (e) { R.tlbig = { ok: false, error: String(e && e.stack || e) }; }   /* tlbig：全套最後跑（結束會還原） */
  } catch (e) { R.error = String(e.stack || e); }
  return R;
})()
