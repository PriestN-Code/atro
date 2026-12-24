// 時間軸剪輯自動測試（EDITDESK_TRIMTEST=1）：拖接點 +10 幀→寫回→復原；點片段選取→Delete 剪掉→復原；鎖定接點游標
// 2026-11-03 Windows 驗證加測 v0.3.3～v0.3.7 的新功能：剃刀（點切／Ctrl+K）、V／C 工具鍵、拖片段到別軌換機位、隱藏音軌（手動＋自動）、
// 改字＋復原、產生字幕、編輯後保留縮放、復原閃示、全螢幕 IPC。結果寫進 preview.json 的 trimtest 欄
// 2026-12-04 tlfix：數字換機位不滾雪球（暫停＝只換目前一段、播放中＝從播放頭切）、拖接點途中滾動不改縮放
(async () => {
  const R = {}; const sleep = ms => new Promise(r => setTimeout(r, ms));
  const until = async (fn, n = 40, ms = 500) => { for (let i = 0; i < n; i++) { if (fn()) return true; await sleep(ms); } return !!fn(); };
  const kd = (key, code, extra) => document.dispatchEvent(new KeyboardEvent('keydown', Object.assign({ key, code: code || key, bubbles: true, cancelable: true }, extra || {})));
  const undoKey = () => kd('z', 'KeyZ', /Mac/.test(navigator.platform) ? { metaKey: true } : { ctrlKey: true });
  const vRows = () => rowsLayout().filter(q => q.kind === 'v'), aRows = () => rowsLayout().filter(q => q.kind === 'a');
  try {
    await loadMode('prog'); await sleep(800);
    view.z = 40; view.x0 = 30; clampView(); draw();
    const c = $('tlc'); const r = c.getBoundingClientRect(); const x = t => HEAD_W + (t - view.x0) * view.z;
    let idx = -1; for (let i = 0; i < D.clips.length - 1; i++) { const sx = x(D.clips[i].tl_s + D.clips[i].dur_s); if (sx > HEAD_W + 20 && sx < c.clientWidth - 60 && !seamLocked(i) && frames(D.clips[i + 1].dur_s) > 12) { idx = i; break; } }
    R.idx = idx; if (idx < 0) { R.error = '畫面裡沒有可拖的接點'; return R; }
    const a = D.clips[idx]; const aid = a.id; const f0 = [frames(a.dur_s), frames(D.clips[idx + 1].dur_s)]; const sx = x(a.tl_s + a.dur_s); const rows = rowsLayout(); const vy = rows.find(q => q.kind === 'v').y + 10;
    const dxpx = 10 / D.fps * view.z;
    { const sT = a.tl_s + a.dur_s + 3 / D.fps; scrubSeek(sT, true); await until(() => Math.abs((tlPos() ?? -1) - sT) < 0.6 / D.fps, 20, 100);   // 吸附播放頭：播放頭在接點後 3 幀、從接點往右拖 5px（約 3 幀）（8px 內）→ 吸附、delta=3；Alt 拖回不吸附、不寫檔
      c.dispatchEvent(new MouseEvent('mousedown', { clientX: r.left + sx, clientY: r.top + vy, button: 0, bubbles: true }));
      c.dispatchEvent(new MouseEvent('mousemove', { clientX: r.left + sx + 5, clientY: r.top + vy, bubbles: true }));
      R.snapPlayhead = { snap: trim && trim.snap, delta: trim && trim.delta, tip: $('trimtip').textContent };
      c.dispatchEvent(new MouseEvent('mousemove', { clientX: r.left + sx, clientY: r.top + vy, altKey: true, bubbles: true }));   // 2026-11-07：暫停吸附改 Alt（跟短片統一）
      R.snapPlayhead.shiftOff = trim && trim.snap === false; window.dispatchEvent(new MouseEvent('mouseup')); await sleep(300); }
    c.dispatchEvent(new MouseEvent('mousedown', { clientX: r.left + sx, clientY: r.top + vy, button: 0, bubbles: true }));
    R.trimStarted = !!trim;
    c.dispatchEvent(new MouseEvent('mousemove', { clientX: r.left + sx + dxpx, clientY: r.top + vy, bubbles: true }));
    R.tip = $('trimtip').textContent; R.delta = trim && trim.delta;
    { const want = a.tl_s + a.dur_s + 10 / D.fps; await until(() => Math.abs((tlPos() ?? -1) - want) < 1 / D.fps, 20, 100); R.trimFollow = { pos: tlPos(), want, paused, ok: Math.abs((tlPos() ?? -1) - want) < 1 / D.fps }; }   // 拖接點：播放頭／監視器跟到新接點（2026-11-05）
    window.dispatchEvent(new MouseEvent('mouseup'));
    await until(() => { const a2 = D.clips.find(k => k.id === aid); return a2 && frames(a2.dur_s) !== f0[0]; });
    const i2 = D.clips.findIndex(k => k.id === aid); R.before = f0; R.after = [frames(D.clips[i2].dur_s), frames(D.clips[i2 + 1].dur_s)]; R.total = D.total_s; R.lastAction = lastAction;
    R.trimFollow.after = tlPos(); R.trimFollow.okAfter = Math.abs(R.trimFollow.after - R.trimFollow.want) < 1 / D.fps;   /* Windows mpv seek 落點偏 ~0.7 幀（39.736 vs 39.706），容差 1 幀 */   // 放開寫回後播放頭留在新接點
    R.keepZoom = { z: view.z, x0: view.x0 };                              // 編輯後重載要保留縮放（之前每次都縮回整條）
    undoKey();   // Mac 用 ⌘Z、其他 Ctrl+Z（下面 Delete 的復原固定用 Ctrl+Z，兩種都測到）
    const seen = { dim: false, flash: false }; { const t0 = Date.now(); while (Date.now() - t0 < 20000) { if ($('tlc').classList.contains('undoing')) seen.dim = true; if (flash) seen.flash = true; const a3 = D.clips.find(k => k.id === aid); if (seen.flash || (a3 && frames(a3.dur_s) === f0[0] && Date.now() - t0 > 2500)) break; await sleep(30); } }
    R.undoVisible = seen;                                                 // 復原看得見：先暗一下（.undoing）、改完黃色閃示（flash）
    await until(() => { const a3 = D.clips.find(k => k.id === aid); return a3 && frames(a3.dur_s) === f0[0]; });
    const i3 = D.clips.findIndex(k => k.id === aid); R.undone = [frames(D.clips[i3].dur_s), frames(D.clips[i3 + 1].dur_s)];
    // 選取片段 → Delete → 復原
    view.z = 40; view.x0 = Math.max(0, D.clips[i3].tl_s - 3); clampView(); draw();
    const tgt = D.clips[i3]; const row = rowOfClip(tgt); const cx = x(tgt.tl_s + tgt.dur_s / 2);
    c.dispatchEvent(new MouseEvent('mousedown', { clientX: r.left + cx, clientY: r.top + row.y + 10, button: 0, bubbles: true })); window.dispatchEvent(new MouseEvent('mouseup')); await sleep(300);
    R.selected = selClip === tgt.id; R.selDbg = { sel: selClip, want: tgt.id }; const cuts0 = D.cuts.length;
    kd('Delete', 'Delete');
    await until(() => D.cuts.length !== cuts0);
    R.cutsAfterDelete = [cuts0, D.cuts.length]; R.lastAction2 = lastAction;
    kd('z', 'KeyZ', { ctrlKey: true });
    await until(() => D.cuts.length === cuts0);
    R.cutsAfterUndo = D.cuts.length;
    // 鎖定接點：游標
    let li = -1; for (let i = 0; i < D.clips.length - 1; i++) if (seamLocked(i)) { li = i; break; }
    if (li >= 0) { view.z = 40; view.x0 = Math.max(0, D.clips[li].tl_s + D.clips[li].dur_s - 5); clampView(); draw(); const lx = x(D.clips[li].tl_s + D.clips[li].dur_s); c.dispatchEvent(new MouseEvent('mousemove', { clientX: r.left + lx, clientY: r.top + vy, bubbles: true })); R.lockedCursor = c.classList.contains('locked'); c.dispatchEvent(new MouseEvent('mousedown', { clientX: r.left + lx, clientY: r.top + vy, button: 0, bubbles: true })); R.lockedNoTrim = !!(trim && trim.ripple); window.dispatchEvent(new MouseEvent('mouseup')); }   /* 2026-11-11：刪除接點可直接拖（＝剪除／加回），游標 trim 不再 locked；lockedCursor 應為 false、lockedNoTrim（名稱沿用）應為 true＝進入 ripple */
    { const SD = R.seamdrag = {}; await loadMode('prog'); await sleep(600); const c = $('tlc'); view.z = 40; let i = -1;   /* 刪除接點上不按修飾鍵拖 → 剪除／加回（2026-11-11 作者：不要禁止拖剪接點） */
      for (let k = 0; k < D.clips.length - 1; k++) if (seamLocked(k) && !seamTrackLocked(k) && frames(D.clips[k].dur_s) > 40 && frames(D.clips[k + 1].dur_s) > 40 && seamGap(k) > 0.3) { i = k; break; }
      SD.idx = i; SD.n = D.clips.length; if (i < 0) SD.error = '找不到刪除接點';
      else {
        const aid = D.clips[i].id; const at = () => D.clips.findIndex(k => k.id === aid); const T0 = D.total_s;
        const drag = async (side, fr) => { view.x0 = Math.max(0, D.clips[at()].tl_s + D.clips[at()].dur_s - 6); clampView(); draw(); await sleep(100);
          const r = c.getBoundingClientRect(); const a = D.clips[at()]; const sx = HEAD_W + (a.tl_s + a.dur_s - view.x0) * view.z; const vy = rowsLayout().find(q => q.kind === 'v').y + 10; const x0 = sx + (side === 'out' ? -2 : 2);
          c.dispatchEvent(new MouseEvent('mousemove', { clientX: r.left + x0, clientY: r.top + vy, bubbles: true })); const cur = { locked: c.classList.contains('locked'), trim: c.classList.contains('trim'), title: c.title };
          c.dispatchEvent(new MouseEvent('mousedown', { clientX: r.left + x0, clientY: r.top + vy, button: 0, bubbles: true })); const st = trim ? { ripple: trim.ripple, gap: trim.gap } : null;
          c.dispatchEvent(new MouseEvent('mousemove', { clientX: r.left + x0 + fr / D.fps * view.z, clientY: r.top + vy, bubbles: true })); const tip = $('trimtip').textContent, d = trim && trim.delta;
          const t0 = D.total_s; window.dispatchEvent(new MouseEvent('mouseup')); await until(() => Math.abs(D.total_s - t0) > 0.5 / D.fps, 40, 250); for (let q = 0, last = -1, same = 0; q < 40 && same < 3; q++) { await sleep(150); same = D.total_s === last ? same + 1 : 0; last = D.total_s; }   /* 總長第一次變了還會再動（先樂觀更新、再重載）：等連續 3 次相同再量，不然 dt 會比 d 多幾幀 */
          return { cur, st, tip, d, total: D.total_s }; };
        const mc = async () => ((await window.APP.call('manual_cuts_get', {})).list || []).slice(-1)[0] || null;
        const n0 = ((await window.APP.call('manual_cuts_get', {})).list || []).length;
        SD.cut = await drag('out', -10); SD.cut.dt = Math.round((T0 - SD.cut.total) * D.fps); SD.cut.mc = await mc(); SD.cut.n = ((await window.APP.call('manual_cuts_get', {})).list || []).length;
        SD.cut.ok = !SD.cut.cur.locked && SD.cut.cur.trim && /刪除接點/.test(SD.cut.cur.title) && SD.cut.st && SD.cut.st.ripple === 'out' && SD.cut.d <= -9 && SD.cut.dt === -SD.cut.d && SD.cut.mc && SD.cut.mc.action === 'remove' && SD.cut.mc.exact === true && SD.cut.n === n0 + 1 && SD.cut.tip === '剪除 ' + (-SD.cut.d) + ' 幀';
        undoKey(); await until(() => Math.abs(D.total_s - T0) < 0.5 / D.fps, 40, 250); SD.undone = Math.abs(D.total_s - T0) < 0.5 / D.fps; SD.nAfterUndo = ((await window.APP.call('manual_cuts_get', {})).list || []).length;
        SD.undoOk = SD.undone && SD.nAfterUndo === n0;
        SD.cutIn = await drag('in', 8); SD.cutIn.dt = Math.round((T0 - SD.cutIn.total) * D.fps); SD.cutIn.ok = SD.cutIn.st && SD.cutIn.st.ripple === 'in' && (SD.cutIn.d >= 7 || (/吸附播放頭/.test(SD.cutIn.tip) && SD.cutIn.d > 0)) && SD.cutIn.dt === SD.cutIn.d;   /* 播放頭恰好在接點附近（前面的拖曳／復原會留在那）＝8px 吸附播放頭把 8 幀吃成到播放頭的幀數（App 功能）：吸附時只要求 d>0 且總長變化＝d */
        await sleep(600); undoKey(); await until(() => Math.abs(D.total_s - T0) < 0.5 / D.fps, 40, 250); SD.cutIn.undone = Math.abs(D.total_s - T0) < 0.5 / D.fps;
        SD.ok = !!(SD.cut.ok && SD.undoOk && SD.cutIn.ok && SD.cutIn.undone);
      } }
    fit(); draw();
    R.binPane = { exists: !!document.getElementById('paneBin'), items: document.querySelectorAll('#bin .it').length, rightOfTimeline: (() => { const b = document.getElementById('paneBin').getBoundingClientRect(), t = $('tlc').getBoundingClientRect(); return b.left >= t.right - 2 && Math.abs(b.top - t.top) < 40; })() };
    R.tabs = [...document.querySelectorAll('.tx .tabs button')].map(b => b.textContent);
    // 點軌頭選取軌道（影像軌）→ 再點取消；音軌 + S 鍵 Solo
    const vrow = vRows()[0]; c.dispatchEvent(new MouseEvent('mousedown', { clientX: r.left + 60, clientY: r.top + vrow.y + 10, button: 0, bubbles: true })); window.dispatchEvent(new MouseEvent('mouseup')); R.trackSel = selTrack;
    c.dispatchEvent(new MouseEvent('mousedown', { clientX: r.left + 60, clientY: r.top + vrow.y + 10, button: 0, bubbles: true })); window.dispatchEvent(new MouseEvent('mouseup')); R.trackSelOff = selTrack;
    const arow = aRows()[0]; c.dispatchEvent(new MouseEvent('mousedown', { clientX: r.left + 60, clientY: r.top + arow.y + 10, button: 0, bubbles: true })); window.dispatchEvent(new MouseEvent('mouseup')); R.trackSelA = selTrack;
    kd('s', 'KeyS'); await sleep(700); R.soloAfterS = [...AU.solo]; kd('s', 'KeyS'); await sleep(500); R.soloAfterS2 = [...AU.solo];
    kd('Escape', 'Escape'); R.trackSelEsc = selTrack;

    /* ---- V／C 工具鍵＋剃刀（點片段切開 → 復原；Ctrl+K 在播放頭切 → 復原） ---- */
    const tool = () => ({ blade, razor: $('toolRazor').getAttribute('aria-pressed'), sel: $('toolSel').getAttribute('aria-pressed'), cls: c.classList.contains('blade') });
    kd('c', 'KeyC'); R.toolC = tool(); kd('v', 'KeyV'); R.toolV = tool(); $('toolRazor').click(); R.toolBtn = tool(); kd('Escape', 'Escape'); R.toolEsc = tool();
    const findClip = minFr => D.clips.find(k => frames(k.dur_s) >= minFr && k.tl_s > 5);
    { const k = findClip(24); const n0 = D.clips.length; const kid = k.id; const kf = frames(k.dur_s);
      view.z = 40; view.x0 = Math.max(0, k.tl_s - 2); clampView(); draw(); const rw = rowOfClip(k); const mx = x(k.tl_s + k.dur_s / 2);
      setBlade(true); c.dispatchEvent(new MouseEvent('mousemove', { clientX: r.left + mx, clientY: r.top + rw.y + 10, bubbles: true })); R.razorLine = bladeX;
      c.dispatchEvent(new MouseEvent('mousedown', { clientX: r.left + mx, clientY: r.top + rw.y + 10, button: 0, bubbles: true })); window.dispatchEvent(new MouseEvent('mouseup'));
      await until(() => D.clips.length === n0 + 1);
      const k1 = D.clips.find(q => q.id === kid), k1i = D.clips.indexOf(k1); const k2 = D.clips[k1i + 1];
      R.razor = { before: n0, after: D.clips.length, frames: k1 && k2 ? [frames(k1.dur_s), frames(k2.dur_s), kf] : null, sameCam: !!(k1 && k2 && k1.camera === k2.camera), contiguous: !!(k1 && k2 && Math.abs(k1.src_s + k1.dur_s - k2.src_s) < 0.5 / D.fps), lastAction, bladeStillOn: blade, keepZoom: view.z };
      setBlade(false); undoKey(); await until(() => D.clips.length === n0); R.razor.afterUndo = D.clips.length; R.razor.framesAfterUndo = frames((D.clips.find(q => q.id === kid) || {}).dur_s || 0); }
    { const k = findClip(24); const n0 = D.clips.length; const t = k.tl_s + k.dur_s / 2; const savePos = pos; pos = t;   // Ctrl+K：在播放頭切（prog 模式 tlPos()＝pos）
      kd('k', 'KeyK', { ctrlKey: true }); await until(() => D.clips.length === n0 + 1); R.ctrlK = { before: n0, after: D.clips.length, at: t };
      pos = savePos; undoKey(); await until(() => D.clips.length === n0); R.ctrlK.afterUndo = D.clips.length; }

    /* ---- 片段上下拖到別的機位軌＝換機位 → 復原 ---- */
    { const vr = vRows(); const k = D.clips.find(q => frames(q.dur_s) >= 12 && q.tl_s > 5 && rowOfClip(q)); const home = rowOfClip(k); const target = vr.find(q => q.key !== home.key);
      view.z = 40; view.x0 = Math.max(0, k.tl_s - 2); clampView(); draw(); const mx = x(k.tl_s + k.dur_s / 2); const mid = k.tl_s + k.dur_s / 2; const cam0 = k.camera;
      c.dispatchEvent(new MouseEvent('mousedown', { clientX: r.left + mx, clientY: r.top + home.y + 10, button: 0, bubbles: true }));
      c.dispatchEvent(new MouseEvent('mousemove', { clientX: r.left + mx + 2, clientY: r.top + target.y + 10, bubbles: true }));
      R.camDrag = { from: home.key, to: target.key, active: !!(clipDrag && clipDrag.active), target: clipDrag && clipDrag.target && clipDrag.target.key, cursor: c.classList.contains('movecam') };
      window.dispatchEvent(new MouseEvent('mouseup'));
      await until(() => { const q = clipAt(mid); return q && q.camera !== cam0; });
      R.camDrag.after = clipAt(mid).camera; R.camDrag.lastAction = lastAction;
      undoKey(); await until(() => clipAt(mid).camera === cam0); R.camDrag.undone = clipAt(mid).camera; }

    /* ---- 隱藏音軌：H＝自動藏聽不到的（主音軌保留）→ 再按全部顯示；軌頭眼睛鈕＝手動藏一軌；設定存 localStorage ---- */
    { const n0 = aRows().length, h0 = c.clientHeight; kd('h', 'KeyH'); await sleep(350);
      R.hide = { before: n0, auto: aRows().length, autoKeys: aRows().map(q => q.key), badge: $('hideCnt').hidden ? '' : $('hideCnt').textContent, pressed: $('toolHide').getAttribute('aria-pressed'), btns: document.querySelectorAll('#tlbtns button').length, heightBefore: h0, heightAuto: c.clientHeight, toast: $('toast').textContent };
      kd('h', 'KeyH'); await sleep(350); R.hide.restored = aRows().length;
      const eye = document.querySelector('#tlbtns button.h'); if (eye) eye.click(); await sleep(350); R.hide.manual = aRows().length; R.hide.manualKeys = aRows().map(q => q.key); R.hide.saved = (() => { try { return localStorage.getItem(hideKey()); } catch (e) { return String(e); } })();
      $('toolHide').click(); await sleep(350); R.hide.final = aRows().length; R.hide.btnsFinal = document.querySelectorAll('#tlbtns button').length; }

    /* ---- 逐字稿改字：改一句 → 存（詞級時間保留）→ Ctrl+Z 復原 ---- */
    showTab('tx'); setTxEdit(true); await sleep(400);
    { const segEds = [...document.querySelectorAll('#txb .seg')].map(d => [...d.querySelectorAll('.ed')]), eds = segEds.flat(); R.tx = { eds: segEds.filter(x => x.length).length, segs: (T || []).length, info: $('txinfo').textContent, foot: $('txfoot').textContent, btn: $('txEdit').textContent };   /* 有字幕時一句分成幾行（每條字幕一個 .ed）：改最後一行、存整句 */
      /* 有字幕時面板一行＝一條字幕（.seg 不再對應 T[i]，改字走 saveCue，見 uitest capSrt）→ 這裡測整句模式：暫時拿掉 CAP 重建面板，用 div._seg 找那一句（同 uitest capPunct） */
      const i = (T || []).findIndex(g => (g.w || []).length >= 3), seg = T[i], cap0 = CAP; R.tx.capMode = !!cap0; if (cap0) { setTxEdit(false); CAP = null; buildTranscript(); setTxEdit(true); await sleep(300); }
      const d0 = [...document.querySelectorAll('#txb .seg')].find(x => x._seg === seg), L = d0 ? [...d0.querySelectorAll('.ed')] : [], ed = L[L.length - 1];
      try { if (ed && seg) { const orig = (seg.w || []).map(q => q[2]).join(''), o1 = ed.textContent; const wlen = (seg.w || []).length; ed.textContent = o1 + '測試'; await saveSeg(seg, ed, orig);
        R.tx.saved = { text: seg.t, ok: seg.t === orig + '測試', wlen: [wlen, (seg.w || []).length], joined: (seg.w || []).map(q => q[2]).join('') === orig + '測試', edited: ed.closest('.seg').classList.contains('edited'), lastAction, toast: $('toast').textContent };
        await undoLast(); await sleep(300); const seg2 = T[i];
        R.tx.undone = { text: (seg2.w || []).map(q => q[2]).join(''), ok: (seg2.w || []).map(q => q[2]).join('') === orig, toast: $('toast').textContent, lastAction }; } else R.tx.saved = { ok: false, error: '整句模式找不到那一句' };
      } finally { if (cap0) { setTxEdit(false); CAP = cap0; buildTranscript(); setTxEdit(true); await sleep(200); } }
      setTxEdit(false); await sleep(200); R.tx.off = { btn: $('txEdit').textContent, words: document.querySelectorAll('#txb .w').length, foot: $('txfoot').textContent }; }

    /* ---- 產生字幕（照目前逐字稿＋剪輯 → captions/captions.srt） ---- */
    { $('capBtn').click(); await sleep(300); R.cap = { busy: $('capBtn').textContent }; await until(() => !$('capBtn').disabled, 120, 500);
      R.cap.done = $('capBtn').textContent; R.cap.reveal = !$('capReveal').hidden; R.cap.toast = $('toast').textContent; }

    /* ---- 拖邊緣剪除／加回（ripple，2026-11-05）：⌘／Ctrl＋拖前一段尾巴 −12 幀＝剪除 → 同一個接點（變成刪除接點）＋拖 +12 幀＝加回 → 復原兩次；後一段開頭 +8 幀剪除；對調開關 ---- */
    { const RP = R.ripple = {}; await loadMode('prog'); await sleep(600); const MACK = /Mac/.test(navigator.platform); const mod = MACK ? { metaKey: true } : { ctrlKey: true };
      const c = $('tlc'); view.z = 40; let i = -1;
      for (let k = 5; k < D.clips.length - 1; k++) if (!seamLocked(k) && frames(D.clips[k].dur_s) > 40 && frames(D.clips[k + 1].dur_s) > 40 && !seamTrackLocked(k)) { i = k; break; }
      RP.idx = i; if (i < 0) RP.error = '找不到可拖的接點';
      else {
        const aid = D.clips[i].id; const at = () => D.clips.findIndex(k => k.id === aid);
        const drag = async (side, fr, extra) => { view.x0 = Math.max(0, D.clips[at()].tl_s + D.clips[at()].dur_s - 6); clampView(); draw(); await sleep(100);
          const r = c.getBoundingClientRect(); const a = D.clips[at()]; const sx = HEAD_W + (a.tl_s + a.dur_s - view.x0) * view.z; const vy = rowsLayout().find(q => q.kind === 'v').y + 10; const x0 = sx + (side === 'out' ? -2 : 2);
          c.dispatchEvent(new MouseEvent('mousedown', Object.assign({ clientX: r.left + x0, clientY: r.top + vy, button: 0, bubbles: true }, extra || {}))); const st = trim ? { ripple: trim.ripple, gap: trim.gap } : null;
          c.dispatchEvent(new MouseEvent('mousemove', { clientX: r.left + x0 + fr / D.fps * view.z, clientY: r.top + vy, bubbles: true })); const tip = $('trimtip').textContent, d = trim && trim.delta;
          const t0 = D.total_s; window.dispatchEvent(new MouseEvent('mouseup')); await until(() => Math.abs(D.total_s - t0) > 0.5 / D.fps, 40, 250); for (let q = 0, last = -1, same = 0; q < 40 && same < 3; q++) { await sleep(150); same = D.total_s === last ? same + 1 : 0; last = D.total_s; }   /* 總長第一次變了還會再動（先樂觀更新、再重載）：等連續 3 次相同再量，不然 dt 會比 d 多幾幀 */
          return { st, tip, d, total: D.total_s }; };
        const T0 = D.total_s; const mc = async () => ((await window.APP.call('manual_cuts_get', {})).list || []).slice(-1)[0] || null;
        RP.cutOut = await drag('out', -12, mod); RP.cutOut.dt = Math.round((T0 - RP.cutOut.total) * D.fps); RP.cutOut.mc = await mc();
        RP.cutOut.ok = RP.cutOut.st && RP.cutOut.st.ripple === 'out' && RP.cutOut.d <= -11 && RP.cutOut.dt === -RP.cutOut.d && RP.cutOut.mc && RP.cutOut.mc.action === 'remove' && RP.cutOut.mc.exact === true && RP.cutOut.tip === '剪除 ' + (-RP.cutOut.d) + ' 幀';   /* 合成滑鼠座標會取整，幀數可能差 1，用實際 delta 比 */
        RP.keepOut = await drag('out', 12, mod); RP.keepOut.dt = Math.round((RP.keepOut.total - T0) * D.fps); RP.keepOut.mc = await mc();
        RP.keepOut.ok = RP.keepOut.st && RP.keepOut.st.gap > 0.4 && Math.abs(RP.keepOut.dt) <= 1 && RP.keepOut.mc && RP.keepOut.mc.action === 'keep' && RP.keepOut.tip === '加回 ' + RP.keepOut.d + ' 幀';
        undoKey(); await until(() => Math.abs(D.total_s - RP.cutOut.total) < 0.5 / D.fps, 40, 250); RP.undo1 = Math.round((T0 - D.total_s) * D.fps);
        await sleep(600); undoKey(); await until(() => Math.abs(D.total_s - T0) < 0.5 / D.fps, 40, 250); RP.undo2 = Math.round((T0 - D.total_s) * D.fps);
        RP.undoOk = RP.undo1 === -RP.cutOut.d && RP.undo2 === 0;
        RP.cutIn = await drag('in', 8, mod); RP.cutIn.dt = Math.round((T0 - RP.cutIn.total) * D.fps); RP.cutIn.ok = RP.cutIn.st && RP.cutIn.st.ripple === 'in' && (RP.cutIn.d >= 7 || (/吸附播放頭/.test(RP.cutIn.tip) && RP.cutIn.d > 0)) && RP.cutIn.dt === RP.cutIn.d;   /* 播放頭恰好在接點附近（前面的拖曳／復原會留在那）＝8px 吸附播放頭把 8 幀吃成到播放頭的幀數（App 功能）：吸附時只要求 d>0 且總長變化＝d */
        await sleep(600); undoKey(); await until(() => Math.abs(D.total_s - T0) < 0.5 / D.fps, 40, 250); RP.cutIn.undone = Math.abs(D.total_s - T0) < 0.5 / D.fps;
        RP.noGrow = await (async () => { view.x0 = Math.max(0, D.clips[at()].tl_s + D.clips[at()].dur_s - 6); clampView(); draw(); const r = c.getBoundingClientRect(); const a = D.clips[at()]; const sx = HEAD_W + (a.tl_s + a.dur_s - view.x0) * view.z; const vy = rowsLayout().find(q => q.kind === 'v').y + 10;   /* 不是刪除接點：拉長不動（沒東西可加回） */
          c.dispatchEvent(new MouseEvent('mousedown', Object.assign({ clientX: r.left + sx - 2, clientY: r.top + vy, button: 0, bubbles: true }, mod))); c.dispatchEvent(new MouseEvent('mousemove', { clientX: r.left + sx - 2 + 10 / D.fps * view.z, clientY: r.top + vy, bubbles: true })); const d = trim && trim.delta; trim = null; tlc.classList.remove('trim'); $('trimtip').style.display = 'none'; draw(); return d === 0; })();
        const sw = await window.APP.call('trim_swap_set', { on: true }); await sleep(300); RP.swap = { ipc: sw && sw.trim_swap, page: trimSwap };
        { view.x0 = Math.max(0, D.clips[at()].tl_s + D.clips[at()].dur_s - 6); clampView(); draw(); const r = c.getBoundingClientRect(); const a = D.clips[at()]; const sx = HEAD_W + (a.tl_s + a.dur_s - view.x0) * view.z; const vy = rowsLayout().find(q => q.kind === 'v').y + 10;
          c.dispatchEvent(new MouseEvent('mousedown', { clientX: r.left + sx - 2, clientY: r.top + vy, button: 0, bubbles: true })); RP.swap.plainRipple = !!(trim && trim.ripple); trim = null;
          c.dispatchEvent(new MouseEvent('mousedown', Object.assign({ clientX: r.left + sx - 2, clientY: r.top + vy, button: 0, bubbles: true }, mod))); RP.swap.modRoll = !!(trim && !trim.ripple); trim = null; tlc.classList.remove('trim'); draw(); }
        const sw2 = await window.APP.call('trim_swap_set', { on: false }); await sleep(300); RP.swap.back = sw2 && sw2.trim_swap === false && trimSwap === false;
        RP.swap.ok = RP.swap.ipc === true && RP.swap.page === true && RP.swap.plainRipple && RP.swap.modRoll && RP.swap.back;
        RP.ok = !!(RP.cutOut.ok && RP.keepOut.ok && RP.undoOk && RP.cutIn.ok && RP.cutIn.undone && RP.noGrow && RP.swap.ok);
      } }

    /* ---- 拖到一半按 Tab（2026-11-07）：調整接點 → 剪除／加回 → 調整接點，拖回 0 放開不寫檔 ---- */
    { const TF = R.tabFlip = {}; const c = $('tlc'); view.z = 40; let i = -1; const mode = () => (trim ? (trim.ripple || 'roll') : null);
      for (let k = 5; k < D.clips.length - 1; k++) if (!seamLocked(k) && frames(D.clips[k].dur_s) > 40 && frames(D.clips[k + 1].dur_s) > 40 && !seamTrackLocked(k)) { i = k; break; }
      if (i < 0) TF.error = '找不到可拖的接點';
      else { view.x0 = Math.max(0, D.clips[i].tl_s + D.clips[i].dur_s - 6); clampView(); draw(); await seekTl(D.clips[i].tl_s); await sleep(500);   /* 播放頭放到這段開頭：拖接點會吸附原播放頭（8px），上一個測試留下的播放頭剛好在接縫附近就會讓放回原位量到 -1 幀 */
        const r = c.getBoundingClientRect(); const a = D.clips[i]; const sx = HEAD_W + (a.tl_s + a.dur_s - view.x0) * view.z; const vy = rowsLayout().find(q => q.kind === 'v').y + 10; const x0 = sx - 2; const T0 = D.total_s, sw0 = trimSwap;
        c.dispatchEvent(new MouseEvent('mousedown', { clientX: r.left + x0, clientY: r.top + vy, button: 0, bubbles: true })); TF.start = mode();
        c.dispatchEvent(new MouseEvent('mousemove', { clientX: r.left + x0 + 6 / D.fps * view.z, clientY: r.top + vy, bubbles: true })); TF.tip0 = $('trimtip').textContent;
        kd('Tab', 'Tab'); TF.flip1 = mode(); TF.tip1 = $('trimtip').textContent;
        kd('Tab', 'Tab'); TF.flip2 = mode(); TF.tip2 = $('trimtip').textContent; TF.swapSame = trimSwap === sw0;
        c.dispatchEvent(new MouseEvent('mousemove', { clientX: r.left + x0, clientY: r.top + vy, bubbles: true })); TF.d0 = trim && trim.delta;
        window.dispatchEvent(new MouseEvent('mouseup')); await sleep(800); TF.noWrite = Math.abs(D.total_s - T0) < 0.5 / D.fps;
        TF.ok = TF.start === 'roll' && TF.flip1 === 'out' && /剪除|加回|前一段尾巴|後一段開頭/.test(TF.tip1) && TF.flip2 === 'roll' && /^調整接點/.test(TF.tip2) && Math.abs(TF.d0) <= 1 && TF.swapSame && TF.noWrite && !trim; } }

    /* ---- tlfix（2026-12-04 作者）：①暫停時輪流按兩個數字換機位＝每次都只換同一段、接點與段數不變（之前換完併段，連按幾次範圍一路擴大）；播放中按數字＝從播放頭切到原本下一個接點，跟後面同機位的段不併
       ②拖接點途中 ⌥／捏合滾動不改縮放（之前慣性滾動會一路縮到整條時間軸）；放開後照常能縮放。做完全部復原 ---- */
    { const X = R.tlfix = {}; const dk = n => kd(String(n), 'Digit' + n); const idle = async bt => { await until(() => window.__boots > bt, 80, 250); await until(() => editIdle(), 80, 250); await sleep(800); };
      const camN = key => D.cams.findIndex(q => q.key === key) + 1, sig = () => D.clips.map(c => frames(c.tl_s) + ':' + c.camera).join(',');
      await loadMode('prog'); await sleep(600); await mpv('set_property', 'pause', true); await until(() => paused, 20, 100);
      let i = -1; for (let k = 2; k < D.clips.length - 2; k++) { const p = D.clips[k - 1], c = D.clips[k], n = D.clips[k + 1]; if (p.camera === n.camera && p.camera !== c.camera && camN(p.camera) && camN(c.camera) && frames(c.dur_s) > 48 && !clipLocked(c) && !lockSet.has(p.camera)) { i = k; break; } }
      if (i < 0) X.error = '找不到夾在同機位兩段中間的片段';
      else { const sig0 = sig(), c0 = D.clips[i], fa = frames(c0.tl_s), fb = frames(c0.tl_s + c0.dur_s), n0 = D.clips.length, kA = camN(D.clips[i - 1].camera), kB = camN(c0.camera); let nOv = 0;
        await seekTl(c0.tl_s + c0.dur_s / 2); await sleep(600); X.ranges = [];
        for (const k of [kA, kB, kA, kB]) { const bt = window.__boots; dk(k); await idle(bt); nOv++; const c = clipAt(tlPos()); X.ranges.push([frames(c.tl_s), frames(c.tl_s + c.dur_s), c.camera, D.clips.length]); }
        X.want = [fa, fb, n0]; X.paused = X.ranges.length === 4 && X.ranges.every((r, q) => r[0] === fa && r[1] === fb && r[3] === n0 && r[2] === D.cams[[kA, kB][q % 2] - 1].key);
        const j1 = D.clips.findIndex((c, k) => k > i + 1 && k < D.clips.length - 1 && frames(c.dur_s) > 120 && camN(c.camera) && camN(D.clips[k + 1].camera) && D.clips[k + 1].camera !== c.camera && !clipLocked(c) && !lockSet.has(D.clips[k + 1].camera));
        if (j1 < 0) X.playError = '找不到夠長的片段';
        else { const c1 = D.clips[j1], e1 = frames(c1.tl_s + c1.dur_s), k1 = camN(D.clips[j1 + 1].camera), n1 = D.clips.length;
          await seekTl(c1.tl_s + 0.5); await sleep(600); await mpv('set_property', 'pause', false); await until(() => (tlPos() ?? 0) >= c1.tl_s + 2, 120, 50);
          const tk = tlPos(), bt = window.__boots; dk(k1); const wasPlaying = !paused; await idle(bt); nOv++; await mpv('set_property', 'pause', true); await until(() => paused, 20, 100);
          const nc = D.clips.find(c => frames(c.tl_s + c.dur_s) === e1);
          X.playing = { playing: wasPlaying, key: frames(tk), from: nc && frames(nc.tl_s), end: e1, cam: nc && nc.camera, n: [n1, D.clips.length] };
          X.playOk = wasPlaying && !!nc && nc.camera === D.cams[k1 - 1].key && Math.abs(frames(nc.tl_s) - frames(tk)) <= 1 && frames(nc.tl_s) > frames(c1.tl_s) && D.clips.length === n1 + 1; }
        for (let k = 0; k < nOv; k++) { const bt = window.__boots; undoKey(); await idle(bt); }
        X.undone = sig() === sig0; }
      { const c = $('tlc'); let i2 = -1; for (let k = 5; k < D.clips.length - 1; k++) if (!seamLocked(k) && frames(D.clips[k].dur_s) > 40 && frames(D.clips[k + 1].dur_s) > 40 && !seamTrackLocked(k)) { i2 = k; break; }
        if (i2 < 0) X.wheelError = '找不到可拖的接點';
        else { view.z = 40; view.x0 = Math.max(0, D.clips[i2].tl_s + D.clips[i2].dur_s - 6); clampView(); draw(); await seekTl(D.clips[i2].tl_s); await sleep(500);
          const r = c.getBoundingClientRect(), a = D.clips[i2], sx = HEAD_W + (a.tl_s + a.dur_s - view.x0) * view.z, vy = rowsLayout().find(q => q.kind === 'v').y + 10, x0 = sx - 2, v0 = [view.z, view.x0], T0 = D.total_s;
          const wh = mod => { for (let k = 0; k < 30; k++) c.dispatchEvent(new WheelEvent('wheel', Object.assign({ clientX: r.left + x0, clientY: r.top + vy, deltaY: 60, deltaMode: 0, bubbles: true, cancelable: true }, mod))); };
          c.dispatchEvent(new MouseEvent('mousedown', { clientX: r.left + x0, clientY: r.top + vy, button: 0, bubbles: true }));
          c.dispatchEvent(new MouseEvent('mousemove', { clientX: r.left + x0 + 6 / D.fps * view.z, clientY: r.top + vy, bubbles: true })); X.wheelHeld = !!trim;
          wh({ altKey: true }); if (/Mac/.test(navigator.platform)) wh({ ctrlKey: true }); X.wheelDrag = [view.z, view.x0];
          c.dispatchEvent(new MouseEvent('mousemove', { clientX: r.left + x0, clientY: r.top + vy, bubbles: true })); window.dispatchEvent(new MouseEvent('mouseup')); await sleep(800);
          wh({ altKey: true, buttons: 1 }); X.wheelBtn = [view.z, view.x0];   /* 左鍵按著（別種拖曳）也不縮放 */
          wh({ altKey: true }); X.wheelFree = view.z;                         /* 沒在拖：⌥＋滾輪照常縮放 */
          X.wheelOk = X.wheelHeld && X.wheelDrag[0] === v0[0] && X.wheelDrag[1] === v0[1] && X.wheelBtn[0] === v0[0] && X.wheelFree < v0[0] && Math.abs(D.total_s - T0) < 0.5 / D.fps && !trim; } }
      X.ok = !!(X.paused && X.playOk && X.undone && X.wheelOk); }

    showTab('flow'); await sleep(3000); R.flowRows = document.querySelectorAll('#flow .fstep').length; R.flowRowsAfterWait = (await (async () => { await sleep(4000); return document.querySelectorAll('#flow .fstep').length; })());

    /* ---- 全螢幕（專案設定頂列左上角的鈕走同一個 IPC）：進 → 視窗變大 → 出 ---- */
    { const w0 = innerWidth, h0 = innerHeight; const f0 = await window.APP.call('fullscreen_get'); await window.APP.call('fullscreen', { on: true }); await sleep(1800); const f1 = await window.APP.call('fullscreen_get'); const w1 = innerWidth, h1 = innerHeight;
      await window.APP.call('fullscreen', { on: false }); await sleep(1800); const f2 = await window.APP.call('fullscreen_get');
      R.full = { before: f0 && f0.on, on: f1 && f1.on, after: f2 && f2.on, size: [w0, h0, w1, h1, innerWidth, innerHeight], grew: w1 >= w0 && h1 > h0, restored: Math.abs(innerWidth - w0) < 4 && Math.abs(innerHeight - h0) < 4 }; }
  } catch (e) { R.error = String(e.stack || e); }
  return R;
})()
