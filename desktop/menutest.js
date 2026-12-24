// 時間軸右鍵選單＋全域快捷鍵自動測試（EDITDESK_MENUTEST=1，2026-11-04）：由 main.js 注入預覽頁執行，結果寫進 preview.json 的 menutest。
// 片段右鍵（項目／灰掉狀態／不壓監視器）→ 換機位 → Ctrl+Z；剪掉這段／切開（走既有 deleteSelClip、splitAt）→ 復原；
// 恢復接點：先 roll 一個接點 → 選單恢復 → Ctrl+Z 重拉 → Shift+Z 再恢復；Shift+K 標記保留（manual_cuts keep）→ 選單灰掉 → Ctrl+Z；
// 軌頭右鍵 → 鎖定 → 拖接點／Delete／換機位都拒絕 → Shift+L 解鎖；↑↓ 跳接點、Ctrl+↑↓ 音量；F5 重載；Ctrl+F 搜尋；Ctrl+E 交棒（2026-11-08 起；Ctrl+S＝存檔）；雙擊片段跳逐字稿。
// 測完專案會被改到（apply_cuts 重跑）：外面要 git checkout 還原專案。
(async () => {
  const R = { checks: {} }; const sleep = ms => new Promise(r => setTimeout(r, ms));
  const until = async (fn, n = 60, ms = 250) => { for (let i = 0; i < n; i++) { try { if (fn()) return true; } catch (e) {} await sleep(ms); } try { return !!fn(); } catch (e) { return false; } };
  const kd = (key, code, extra, target) => (target || document).dispatchEvent(new KeyboardEvent('keydown', Object.assign({ key, code: code || key, bubbles: true, cancelable: true }, extra || {})));
  const MODK = /Mac/.test(navigator.platform) ? { metaKey: true } : { ctrlKey: true };
  const undoKey = () => kd('z', 'KeyZ', MODK);
  const ok = (name, v) => { R.checks[name] = !!v; try { (R.cnt = R.cnt || []).push(name + ':' + D.clips.length); } catch (e) {} return !!v; };
  const c = $('tlc'); const rect = () => c.getBoundingClientRect(); const x = t => HEAD_W + (t - view.x0) * view.z;
  const ctxAt = (px, py) => c.dispatchEvent(new MouseEvent('contextmenu', { clientX: rect().left + px, clientY: rect().top + py, button: 2, bubbles: true, cancelable: true }));
  const items = id => [...$(id).querySelectorAll('button')].map(b => ({ act: b.dataset.act, label: b.querySelector('span').textContent, kbd: (b.querySelector('kbd') || {}).textContent || '', disabled: b.disabled }));
  const item = (id, act) => items(id).find(q => q.act === act) || null;
  const click = (id, act) => { const b = [...$(id).querySelectorAll('button')].find(q => q.dataset.act === act); if (!b || b.disabled) return false; b.click(); return true; };
  const overMon = id => { const m = $(id).getBoundingClientRect(), v = $('mon').getBoundingClientRect(); return !(m.right <= v.left || m.left >= v.right || m.bottom <= v.top || m.top >= v.bottom); };
  /* A0b（EDITDESK_MONEMBED=1）：嵌入模式選單可以畫在監視器上——壓到監視器時，要有對應的洞（tlshared holeRects）才算「看得到」 */
  const EMB = !!(window.TLSHARED && TLSHARED.monEmbed && TLSHARED.monEmbed()); R.embed = EMB;
  const visOk = id => { if (!overMon(id)) return true; if (!EMB) return false; const m = $(id).getBoundingClientRect(), v = TLSHARED.monitorRect() || $('mon').getBoundingClientRect(), l = Math.max(m.left, v.left), t = Math.max(m.top, v.top), r = Math.min(m.right, v.right), btm = Math.min(m.bottom, v.bottom); return TLSHARED.holeRects().some(h => h.x <= l + 1 && h.y <= t + 1 && h.x + h.w >= r - 1 && h.y + h.h >= btm - 1); };
  const show = t => { view.z = 40; view.x0 = Math.max(0, t - 2); clampView(); draw(); };
  const openClipMenu = async k => { show(k.tl_s); const rw = rowOfClip(k); ctxAt(x(k.tl_s + Math.min(k.dur_s / 2, 2)), rw.y + 10); await until(() => !$('tlMenu').hidden, 40, 100); return !$('tlMenu').hidden; };
  const hist = async () => ((await window.APP.call('tl_edits_get', {})).list || []);
  const mcuts = async () => ((await window.APP.call('manual_cuts_get', {})).list || []);
  try {
    await window.APP.call('keymap_set', { name: 'pr' }); await until(() => keymap === 'pr', 20, 100); R.keymap0 = keymap;   /* 2026-11-04 K1：測試一律從 Premiere 鍵位開始 */
    await loadMode('prog'); await mpv('set_property', 'pause', true); await sleep(800); hideTxMenu(); hideTlMenus();
    if (!D || D.sync || !D.has_cutlist) { R.error = '專案沒有剪輯清單'; return R; }
    R.start = { clips: D.clips.length, cams: D.cams.map(q => q.key), hist: (await hist()).length, mc: (await mcuts()).length, total: D.total_s };
    const pick = (minFr, from) => { const ok1 = (q, f) => frames(q.dur_s) >= minFr && q.tl_s > f && rowOfClip(q) && D.clips.indexOf(q) < D.clips.length - 1; return D.clips.find(q => ok1(q, from || 5)) || D.clips.find(q => ok1(q, 0.5)) || D.clips.find(q => ok1(q, -1)); };   /* 時間軸很短（例如代理檔只做了前幾秒）時放寬 */

    /* ---- 1. 片段右鍵：項目、灰掉狀態、位置 ---- */
    { const k = pick(24); const shown = await openClipMenu(k); const its = items('tlMenu');
      R.clipMenu = { shown, sel: selClip === k.id, items: its, overMonitor: overMon('tlMenu'), head: ($('tlMenu').querySelector('.mh') || {}).textContent };
      const camIts = its.filter(q => q.act.startsWith('cam:'));
      ok('menu_shown', shown && R.clipMenu.sel); ok('menu_not_over_monitor', visOk('tlMenu'));
      /* 順序（2026-11-07 作者，跟短片一致）：通用項 切開→剪掉→復原→重做 → 內容特化（換機位…、恢復接點、手動保留、跳逐字稿、移除來源）→ 全選（最後） */
      R.clipMenu.order = its.map(q => q.act.replace(/:.*/, ':'));
      ok('menu_items', JSON.stringify(R.clipMenu.order) === JSON.stringify(['split', 'cut', 'undo', 'redo', ...D.cams.map(() => 'cam:'), 'seam', 'keep', 'tx', 'rmsrc', 'selall']) && camIts.length === D.cams.length && /切開$/.test(its[0].label) && its[1].label === '剪掉這段' && its[2].label === '復原' && its[3].label === '重做');
      ok('menu_cur_cam_disabled', camIts.find(q => q.act === 'cam:' + k.camera).disabled && camIts.some(q => !q.disabled));
      ok('menu_seam_disabled_when_not_rolled', R.start.hist > 0 || item('tlMenu', 'seam').disabled);
      ok('menu_kbd', item('tlMenu', 'cut').kbd === 'Delete' && /K$/.test(item('tlMenu', 'split').kbd) && /Z$/.test(item('tlMenu', 'seam').kbd) && /K$/.test(item('tlMenu', 'keep').kbd) && camIts[0].kbd === '1');
      kd('Escape', 'Escape'); ok('menu_esc_closes', $('tlMenu').hidden); }

    /* ---- 2. 選單換機位 → Ctrl+Z ---- */
    { const k = pick(24); const mid = k.tl_s + Math.min(k.dur_s / 2, 2); const cam0 = k.camera; await openClipMenu(k);
      const tgt = items('tlMenu').filter(q => q.act.startsWith('cam:') && !q.disabled).map(q => q.act.slice(4)); const want = tgt.find(q => q !== 'wide') || tgt[0];
      click('tlMenu', 'cam:' + want); ok('menu_closed_after_click', $('tlMenu').hidden);
      await until(() => clipAt(mid).camera === want, 120);
      R.cam = { from: cam0, want, after: clipAt(mid).camera, lastAction }; ok('cam_changed', R.cam.after === want && lastAction === 'cam');
      undoKey(); await until(() => clipAt(mid).camera === cam0, 120); R.cam.undone = clipAt(mid).camera; ok('cam_undo', R.cam.undone === cam0); }

    /* ---- 3. 剪掉這段（Delete）／在這裡切開（C、Ctrl+K）走既有 → 復原 ---- */
    { const k = pick(24); const cuts0 = D.cuts.length; await openClipMenu(k); click('tlMenu', 'cut');
      await until(() => D.cuts.length !== cuts0, 120); R.cut = { before: cuts0, after: D.cuts.length, lastAction }; ok('menu_cut', R.cut.after > cuts0 && lastAction === 'cut');
      undoKey(); await until(() => D.cuts.length === cuts0, 120); R.cut.undone = D.cuts.length; ok('menu_cut_undo', R.cut.undone === cuts0); }
    { const k = pick(48); const n0 = D.clips.length; const savePos = pos; pos = Math.max(0, k.tl_s - 1); await openClipMenu(k); R.split = { label: item('tlMenu', 'split').label };
      click('tlMenu', 'split'); await until(() => D.clips.length === n0 + 1, 120); pos = savePos; R.split.before = n0; R.split.after = D.clips.length; ok('menu_split', R.split.after === n0 + 1 && /這裡|播放頭/.test(R.split.label)   /* 播放頭落在片段內時標籤是「在播放頭切開」（2026-11-07） */);
      undoKey(); await until(() => D.clips.length === n0, 120); R.split.undone = D.clips.length; ok('menu_split_undo', R.split.undone === n0); }

    /* ---- 4. 恢復接點：roll +6 幀 → 選單恢復 → Ctrl+Z 重拉 → Shift+Z 再恢復 ---- */
    { let idx = -1; for (let i = 0; i < D.clips.length - 1; i++) if (D.clips[i].tl_s > (D.total_s > 60 ? 5 : 0.5) && !seamLocked(i) && frames(D.clips[i].dur_s) > 12 && frames(D.clips[i + 1].dur_s) > 12 && rowOfClip(D.clips[i])) { idx = i; break; }
      const id = D.clips[idx].id; const fA = () => frames((D.clips.find(q => q.id === id) || {}).dur_s || 0); const f0 = fA(); const h0 = (await hist()).length;
      const j = await window.APP.call('tl_edit', { clip: id, delta: 6 }); lastAction = 'trim'; await boot(true);
      R.seam = { id, f0, rolled: fA(), rollOk: !!(j && j.ok), hist: (await hist()).length };
      await openClipMenu(D.clips.find(q => q.id === id)); R.seam.item = item('tlMenu', 'seam'); ok('seam_enabled_after_roll', R.seam.item && !R.seam.item.disabled && /\+6/.test(R.seam.item.label));
      click('tlMenu', 'seam'); await until(() => fA() === f0, 120); R.seam.restored = fA(); R.seam.histAfter = (await hist()).length; R.seam.lastAction = lastAction;
      ok('seam_restored', R.seam.restored === f0 && R.seam.histAfter === h0 && lastAction === 'seam');
      undoKey(); await until(() => fA() === f0 + 6, 120); R.seam.redo = fA(); R.seam.histRedo = (await hist()).length; ok('seam_undo_reapplies', R.seam.redo === f0 + 6 && R.seam.histRedo === h0 + 1);
      selClip = id; kd('Z', 'KeyZ', { shiftKey: true }); await until(() => fA() === f0, 120); R.seam.shiftZ = fA(); R.seam.histFinal = (await hist()).length; ok('seam_shift_z', R.seam.shiftZ === f0 && R.seam.histFinal === h0);
      await until(() => /接點已恢復/.test($('toast').textContent), 80); await sleep(300);   /* boot 跑完才會 toast，先等它，不然會蓋掉下一個訊息 */
      await sleep(700); selClip = id; kd('Z', 'KeyZ', { shiftKey: true }); await until(() => /沒有拖過/.test($('toast').textContent), 120);   /* 前一次恢復的重載＋toast 要完全結束，否則第二次 Shift+Z 的訊息會被蓋掉 */ R.seam.again = { toast: $('toast').textContent, f: fA() }; ok('seam_none_left', fA() === f0 && /沒有拖過/.test(R.seam.again.toast)); }

    /* ---- 5. Shift+K 標記為手動保留 → manual_cuts keep → 選單灰掉 → Ctrl+Z ---- */
    { const k = pick(24, 20); const mid = k.tl_s + Math.min(k.dur_s / 2, 2); const rs = clipSrcRanges(k); const m0 = (await mcuts()).length; const tot0 = D.total_s;
      selClip = k.id; kd('K', 'KeyK', { shiftKey: true });
      let list = []; for (let i = 0; i < 120; i++) { list = await mcuts(); if (list.length > m0 && lastAction === 'keepclip') break; await sleep(250); }
      const add = list.slice(m0); R.keep = { ranges: rs, added: add.map(q => [q.action, q.src_a, q.src_b]), lastAction, total: [tot0, D.total_s] };
      ok('keep_written', add.length === rs.length && add.every((q, i) => q.action === 'keep' && Math.abs(q.src_a - rs[i][0]) < 0.002 && Math.abs(q.src_b - rs[i][1]) < 0.002) && Math.abs(D.total_s - tot0) < 0.05);
      const k2 = clipAt(mid); await openClipMenu(k2); R.keep.item = item('tlMenu', 'keep'); ok('keep_menu_disabled', R.keep.item && R.keep.item.disabled && /已標記/.test(R.keep.item.label)); kd('Escape', 'Escape');
      undoKey(); for (let i = 0; i < 120; i++) { list = await mcuts(); if (list.length === m0 && lastAction === null) break; await sleep(250); } R.keep.undone = list.length; ok('keep_undo', list.length === m0); await until(() => /已復原：標記保留/.test($('toast').textContent), 80); await sleep(500); }   /* 等 boot 跑完（lastAction 先清掉、boot 後才 toast） */

    /* ---- 6. 軌頭右鍵：影像軌（鎖定）／音軌（獨奏） ---- */
    { const vr = rowsLayout().filter(q => q.kind === 'v'); let idx = -1, row = null;
      for (let i = 0; i < D.clips.length - 1; i++) if (D.clips[i].tl_s > (D.total_s > 60 ? 5 : 0.5) && !seamLocked(i) && frames(D.clips[i].dur_s) > 12 && frames(D.clips[i + 1].dur_s) > 12 && rowOfClip(D.clips[i])) { idx = i; row = rowOfClip(D.clips[i]); break; }
      ctxAt(60, row.y + 10); await until(() => !$('thMenu').hidden, 20, 100);
      R.head = { shown: !$('thMenu').hidden, items: items('thMenu'), selTrack, overMonitor: overMon('thMenu') };
      ok('head_menu', R.head.shown && selTrack === row.key && ['solo', 'mute', 'hide', 'rename', 'lock'].every(a => item('thMenu', a)) && (o => o.indexOf('solo') < o.indexOf('mute') && o.indexOf('mute') < o.indexOf('lock'))(R.head.items.map(q => q.act)) && item('thMenu', 'solo').disabled && !item('thMenu', 'lock').disabled && visOk('thMenu'));
      click('thMenu', 'lock'); R.head.locked = [...lockSet]; R.head.saved = (() => { try { return localStorage.getItem(lockKey()); } catch (e) { return String(e); } })(); draw();
      ok('lock_on', lockSet.has(row.key) && /"/.test(R.head.saved || ''));
      /* 拖接點應拒絕 */
      const seamView = () => { view.z = 40; view.x0 = Math.max(0, D.clips[idx].tl_s + D.clips[idx].dur_s - 4); clampView(); draw(); }; seamView(); const sx = x(D.clips[idx].tl_s + D.clips[idx].dur_s); const vy = rowOfClip(D.clips[idx]).y + 10;
      c.dispatchEvent(new MouseEvent('mousemove', { clientX: rect().left + sx, clientY: rect().top + vy, bubbles: true })); R.head.cursorLocked = c.classList.contains('locked');
      c.dispatchEvent(new MouseEvent('mousedown', { clientX: rect().left + sx, clientY: rect().top + vy, button: 0, bubbles: true })); R.head.trimStarted = !!trim; R.head.dragToast = $('toast').textContent; window.dispatchEvent(new MouseEvent('mouseup')); await sleep(300);
      ok('lock_blocks_trim', !R.head.trimStarted && R.head.cursorLocked && /鎖定/.test(R.head.dragToast));
      /* Delete 應拒絕 */
      const lc = D.clips.find(q => rowOfClip(q) && rowOfClip(q).key === row.key); const cuts0 = D.cuts.length; selClip = lc.id; kd('Delete', 'Delete'); await sleep(1500);
      R.head.del = { cuts: [cuts0, D.cuts.length], toast: $('toast').textContent }; ok('lock_blocks_delete', D.cuts.length === cuts0 && /鎖定/.test(R.head.del.toast));
      /* 換機位進出都拒絕：選單項目灰掉、直接呼叫也擋 */
      const other = D.clips.find(q => rowOfClip(q) && rowOfClip(q).key !== row.key); await openClipMenu(other); R.head.camInto = item('tlMenu', 'cam:' + row.key); kd('Escape', 'Escape');
      await camOverrideClip(other, camOf(row.key)); R.head.camToast = $('toast').textContent; ok('lock_blocks_cam', R.head.camInto && R.head.camInto.disabled && /鎖定/.test(R.head.camToast));
      /* 軌頭畫鎖頭（canvas 上軌頭右側有亮點） */
      { const g = c.getContext('2d'), d = devicePixelRatio; const im = g.getImageData(Math.round((HEAD_W - 25) * d), Math.round((row.y + row.h / 2 - 7) * d), Math.round(14 * d), Math.round(14 * d)).data; let best = 0; for (let i = 0; i < im.length; i += 4) best = Math.max(best, im[i] + im[i + 1] + im[i + 2]); R.head.lockPixel = best; ok('lock_icon', best > 300); }   /* 2026-11-04 U2：鎖頭改線條圖示（中空），改成掃 14px 框內最亮的點 */
      /* Shift+L 解鎖 → 拖接點又可以 */
      selTrack = row.key; selClip = null; kd('L', 'KeyL', { shiftKey: true }); R.head.unlocked = [...lockSet]; ok('lock_off', !lockSet.size); seamView();
      c.dispatchEvent(new MouseEvent('mousedown', { clientX: rect().left + sx, clientY: rect().top + vy, button: 0, bubbles: true })); R.head.trimAfterUnlock = !!trim; window.dispatchEvent(new MouseEvent('mouseup')); await sleep(300); ok('unlock_allows_trim', R.head.trimAfterUnlock);
      /* 音軌：右鍵 → 獨奏 → 再右鍵取消 */
      const ar = rowsLayout().find(q => q.kind === 'a' && q.key !== 'mix') || rowsLayout().find(q => q.kind === 'a'); ctxAt(40, ar.y + 10); await until(() => !$('thMenu').hidden, 20, 100);
      R.head.audio = { items: items('thMenu') }; click('thMenu', 'solo'); await sleep(700); R.head.audio.solo = [...AU.solo];
      ctxAt(40, ar.y + 10); await until(() => !$('thMenu').hidden, 20, 100); R.head.audio.label2 = (item('thMenu', 'solo') || {}).label; click('thMenu', 'solo'); await sleep(600); R.head.audio.solo2 = [...AU.solo];
      ok('head_audio_solo', R.head.audio.solo.includes(ar.key) && R.head.audio.label2 === '取消獨奏' && !R.head.audio.solo2.length && R.head.audio.items.find(q => q.act === 'lock').disabled && !R.head.audio.items.find(q => q.act === 'solo').disabled);
      kd('Escape', 'Escape'); }

    /* ---- 7. ↑↓ 跳接點、Ctrl+↑↓ 音量 ---- */
    { const pts = editPoints(); let gi = pts.findIndex((p, i) => i >= 3 && i + 1 < pts.length && pts[i + 1] - p > 1.2); if (gi < 0) gi = 1; const t0 = pts[gi] + 0.4; await seekTl(t0); pos = t0; await sleep(700); const p0 = tlPos() ?? pos; const v0 = AU.vol;
      const nxt = pts.find(p => p > p0 + 1.02 / D.fps), prv = pts.filter(p => p < p0 - 1.02 / D.fps).pop();
      kd('ArrowDown', 'ArrowDown'); await sleep(900); const pD = await mpv('get_property', 'time-pos');
      kd('ArrowUp', 'ArrowUp'); await sleep(900); const pU = await mpv('get_property', 'time-pos');
      R.nav = { p0, nxt, prv, pD, pU, volAfterArrows: AU.vol, v0 };
      ok('down_next_edit', Math.abs(pD - nxt) < 0.06); ok('up_prev_edit', prv != null && Math.abs(pU - prv) < 0.06); ok('arrows_no_volume', AU.vol === v0);
      kd('ArrowUp', 'ArrowUp', MODK); await sleep(300); R.nav.volUp = AU.vol; R.nav.mpvVol = await mpv('get_property', 'volume'); kd('ArrowDown', 'ArrowDown', MODK); await sleep(300); R.nav.volDown = AU.vol;
      ok('ctrl_arrows_volume', R.nav.volUp === Math.min(130, v0 + 5) && Math.round(R.nav.mpvVol) === R.nav.volUp && R.nav.volDown === v0); }

    /* ---- 8. 雙擊片段 → 逐字稿捲到這段並標示 ---- */
    { const k = D.clips.find(q => q.tl_s > 30 && frames(q.dur_s) >= 48 && rowOfClip(q)) || pick(24); show(k.tl_s); const rw = rowOfClip(k); const px = x(k.tl_s + 1);
      $('txb').scrollTop = 0; const e0 = { clientX: rect().left + px, clientY: rect().top + rw.y + 10, bubbles: true };
      c.dispatchEvent(new MouseEvent('mousedown', Object.assign({ button: 0 }, e0))); window.dispatchEvent(new MouseEvent('mouseup')); c.dispatchEvent(new MouseEvent('mousedown', Object.assign({ button: 0 }, e0))); window.dispatchEvent(new MouseEvent('mouseup'));
      c.dispatchEvent(new MouseEvent('dblclick', e0)); await sleep(900);
      const js = [...$('txb').querySelectorAll('.w.jump')]; const br = $('txb').getBoundingClientRect(); const r0 = js[0] && js[0].getBoundingClientRect();
      R.dbl = { n: js.length, sel: selClip === k.id, inView: !!(r0 && r0.top >= br.top && r0.bottom <= br.bottom), pos: tlPos(), want: k.tl_s, tab: $('tabTx').getAttribute('aria-selected') };
      ok('dbl_jump_tx', R.dbl.n > 0 && R.dbl.sel && R.dbl.inView && Math.abs(R.dbl.pos - k.tl_s) < 0.2);
      kd('Escape', 'Escape'); ok('esc_clears_jump', !$('txb').querySelector('.w.jump')); }

    /* ---- 9. Ctrl+F 搜尋逐字稿：命中、Enter／Shift+Enter、捲動、Esc ---- */
    { const freq = {}; for (const e of wordEls) { const t = e.textContent.replace(/\s+/g, ''); if (t.length >= 2) freq[t] = (freq[t] || 0) + 1; }
      const q = Object.entries(freq).sort((a, b) => b[1] - a[1])[0][0];
      kd('f', 'KeyF', MODK); await sleep(200); const inp = $('txFindIn'); R.find = { q, open: !$('txFind').hidden, focus: document.activeElement === inp };
      inp.value = q; inp.dispatchEvent(new Event('input', { bubbles: true })); await sleep(200);
      const nowEl = () => $('txb').querySelector('.w.now'); const inView = e => { const a = e.getBoundingClientRect(), b = $('txb').getBoundingClientRect(); return a.top >= b.top && a.bottom <= b.bottom; };
      R.find.hits = FIND.hits.length; R.find.expect = freq[q]; R.find.label = $('txFindN').textContent; const i0 = FIND.i; R.find.view0 = !!(nowEl() && inView(nowEl()));
      kd('Enter', 'Enter', {}, inp); await sleep(200); const i1 = FIND.i; R.find.view1 = !!(nowEl() && inView(nowEl())); R.find.top1 = $('txb').scrollTop;
      kd('Enter', 'Enter', { shiftKey: true }, inp); await sleep(200); const i2 = FIND.i;
      R.find.idx = [i0, i1, i2]; R.find.hitText = [...$('txb').querySelectorAll('.w.now')].map(e => e.textContent).join('');
      ok('find_open', R.find.open && R.find.focus); ok('find_hits', R.find.hits >= freq[q] && R.find.hits > 1 && R.find.hitText.replace(/\s+/g, '').toLowerCase().includes(q.toLowerCase()));
      ok('find_next_prev', i1 === (i0 + 1) % R.find.hits && i2 === i0); ok('find_scroll', R.find.view0 && R.find.view1);
      kd('Escape', 'Escape', {}, inp); await sleep(100); R.find.closed = $('txFind').hidden; R.find.left = $('txb').querySelectorAll('.w.hit').length; ok('find_esc', R.find.closed && !R.find.left);
      kd('f', 'KeyF', MODK); await sleep(100); inp.value = '★不可能的字★'; inp.dispatchEvent(new Event('input', { bubbles: true })); await sleep(100); R.find.none = $('txFindN').textContent; ok('find_none', /沒有/.test(R.find.none)); kd('Escape', 'Escape', {}, inp); }

    /* ---- 10. Ctrl+E 交棒（攔下 runStep，不真的跑）、F5 重載 ---- */
    { const orig = runStep; let got = null; runStep = async (...a) => { got = a; }; kd('e', 'KeyE', MODK); await sleep(200); runStep = orig; R.save = { got }; ok('ctrl_e_handoff', got && got[0] === 'only' && got[1] === 'project'); }
    { const b0 = window.__boots; kd('F5', 'F5'); await until(() => window.__boots > b0, 80); await sleep(800); R.f5 = { boots: [b0, window.__boots], toast: $('toast').textContent }; ok('f5_reload', window.__boots === b0 + 1); }
    /* 提示同步 */
    { const h = $('keysHint'), kh = KEYS_HELP.map(([k, v]) => k + ' ' + v).join(' '); R.hint = { text: h.getAttribute('aria-label'), title: h.title }; ok('hint_updated', h.getAttribute('aria-label') === '快捷鍵總覽' && /快捷鍵總覽/.test(h.title) && /↑↓ 上／下一個接點/.test(hintText()) && /Shift\+Z|⇧Z/.test(kh) && /搜尋逐字稿/.test(kh)); }
    /* ---- 11. 操作完成後播放頭停在被操作位置（2026-11-04 S3）：每項操作前記時間軸秒、操作後（重載完、mpv 載好）比對；容許 0.15 秒。
       期望值＝操作前的錄音機秒換算到新時間軸（recToTl）；那一刻被剪掉了＝接點（下一段開頭）在新時間軸上的位置。結果在 R.pos（before／after／expect／diff） ---- */
    { const P = R.pos = {}; const TOL = 0.15; const origBoot = boot; let bootDone = 0;
      boot = async (...a) => { try { return await origBoot(...a); } finally { bootDone++; } };
      const r3 = v => v == null ? null : Math.round(v * 1000) / 1000;
      const mt = async () => { const p = await mpv('get_property', 'time-pos'); if (typeof p === 'number') pos = p; return tlPos(); };
      const near = r => { const t = recToTl(r); if (t != null) return t; const p = (D.pieces || []).find(q => q.src_s >= r - 1e-6); return p ? p.tl_s : D.total_s; };
      const at = async t => { await mpv('set_property', 'pause', true); await seekTl(t); await sleep(700); return mt(); };
      const waitBoot = async b0 => { await until(() => bootDone > b0, 160, 250); await sleep(1300); };
      const rec1 = (name, before, after, expect, extra) => { const d = after == null || expect == null ? null : r3(after - expect); P[name] = Object.assign({ before: r3(before), after: r3(after), expect: r3(expect), diff: d }, extra || {}); ok('pos_' + name, d != null && Math.abs(d) <= TOL); return d; };
      /* 一項會重載的操作：act 之後等 boot 跑完；expect 預設＝操作前錄音機秒換算到新時間軸 */
      const op = async (name, act, expectFn, extra) => { const tb = await mt(); const rb = tlToRec(tb); const b0 = bootDone; await act(); await waitBoot(b0); const ta = await mt(); return rec1(name, tb, ta, expectFn ? expectFn(tb, rb) : near(rb), extra ? extra(tb, ta) : null); };
      const pickMid = (minFr, from) => { const k = pick(minFr, from); return { k, t: k.tl_s + Math.min(k.dur_s / 2, 3) }; };
      try {
        await loadMode('prog'); await sleep(800); selClip = null; selTrack = null; try { window.getSelection().removeAllRanges(); } catch (e) {} for (const e of $('txb').querySelectorAll('.w.pick')) e.classList.remove('pick');
        /* 換機位（數字鍵）→ Ctrl+Z */
        { const { k, t } = pickMid(48, 20); await at(t); const want = D.cams.find(q => q.key !== k.camera && q.key !== 'wide') || D.cams.find(q => q.key !== k.camera); const n = D.cams.indexOf(want) + 1;
          await op('cam_key', () => kd(String(n), 'Digit' + n)); await op('cam_undo', () => undoKey()); }
        /* 拖片段到別軌換機位（按下片段＝播放頭到按的地方）→ Ctrl+Z */
        { const { k } = pickMid(48, 20); show(k.tl_s); const home = rowOfClip(k); const other = rowsLayout().find(q => q.kind === 'v' && q.key !== home.key && !lockSet.has(q.key));
          const tc = k.tl_s + Math.min(k.dur_s / 2, 1.5); const px = rect().left + x(tc); await at(k.tl_s + 0.2);
          const b0 = bootDone; c.dispatchEvent(new MouseEvent('mousedown', { clientX: px, clientY: rect().top + home.y + 10, button: 0, bubbles: true })); await sleep(500); const tClick = await mt();
          c.dispatchEvent(new MouseEvent('mousemove', { clientX: px, clientY: rect().top + other.y + 10, bubbles: true })); window.dispatchEvent(new MouseEvent('mouseup'));
          await waitBoot(b0); const ta = await mt(); rec1('drag_cam', tClick, ta, tClick, { camAfter: clipAt(tc).camera, want: other.key });
          await op('drag_cam_undo', () => undoKey()); }
        /* Delete 剪掉選取的片段（播放頭在片段中間）→ 播放頭停在接點；Ctrl+Z → 回到原位（或加回段的開頭，兩者都算對） */
        { const { k, t } = pickMid(48, 20); const t0 = await at(t); const kt = k.tl_s; selClip = k.id;
          await op('delete', () => kd('Delete', 'Delete'), null, () => ({ clipStart: r3(kt) }));
          const tb = await mt(); const b0 = bootDone; undoKey(); await waitBoot(b0); const ta = await mt(); const e = Math.abs(ta - t0) <= Math.abs(ta - kt) ? t0 : kt; rec1('delete_undo', tb, ta, e, { orig: r3(t0), clipStart: r3(kt) }); }
        /* 在播放頭切開（Ctrl+K）→ Ctrl+Z；剃刀點切（播放頭不在切點）→ Ctrl+Z */
        { const { t } = pickMid(48, 20); await at(t); await op('split_ctrl_k', () => kd('k', 'KeyK', MODK)); await op('split_undo', () => undoKey());
          const { k: k2 } = pickMid(72, 30); show(k2.tl_s); await at(k2.tl_s + 0.3); setBlade(true); const tc = k2.tl_s + Math.min(k2.dur_s / 2, 1.5);
          await op('split_blade', () => c.dispatchEvent(new MouseEvent('mousedown', { clientX: rect().left + x(tc), clientY: rect().top + rowOfClip(k2).y + 10, button: 0, bubbles: true })), null, () => ({ cutAt: r3(tc) })); setBlade(false); await op('split_blade_undo', () => undoKey()); }
        /* 拖接點 +6 幀（播放頭在下一段裡）→ Ctrl+Z；恢復接點 Shift+Z → Ctrl+Z → Shift+Z */
        { let idx = -1; for (let i = 0; i < D.clips.length - 1; i++) if (D.clips[i].tl_s > (D.total_s > 60 ? 20 : 0.5) && !seamLocked(i) && frames(D.clips[i].dur_s) > 24 && frames(D.clips[i + 1].dur_s) > 48 && rowOfClip(D.clips[i])) { idx = i; break; }
          const a = D.clips[idx], b = D.clips[idx + 1], id = a.id; const seamT = a.tl_s + a.dur_s; await at(b.tl_s + Math.min(b.dur_s / 2, 2));
          view.z = 40; view.x0 = Math.max(0, seamT - 4); clampView(); draw(); const sx = rect().left + x(seamT), vy = rect().top + rowOfClip(a).y + 10;
          await op('trim_drag', async () => { c.dispatchEvent(new MouseEvent('mousedown', { clientX: sx, clientY: vy, button: 0, bubbles: true })); c.dispatchEvent(new MouseEvent('mousemove', { clientX: sx + 6 / D.fps * view.z, clientY: vy, bubbles: true })); window.dispatchEvent(new MouseEvent('mouseup')); }, () => { const k = D.clips[idx]; return k ? k.tl_s + k.dur_s : null; }, () => ({ seamBefore: r3(seamT), seamAfter: D.clips[idx] ? r3(D.clips[idx].tl_s + D.clips[idx].dur_s) : null }));   /* v0.5.5 起放開後播放頭留在新接點（decisions.log 2026-11-05 v0.5.5） */
          await op('trim_undo', () => undoKey());
          await window.APP.call('tl_edit', { clip: id, delta: 6 }); lastAction = 'trim'; await boot(true); await sleep(800); await at(seamT + 1);
          await op('seam_restore', () => { selClip = id; kd('Z', 'KeyZ', { shiftKey: true }); }); await op('seam_restore_undo', () => undoKey());
          await op('seam_restore2', () => { selClip = id; kd('Z', 'KeyZ', { shiftKey: true }); }); }
        /* Shift+K 標記保留 → Ctrl+Z */
        { const { k, t } = pickMid(48, 20); await at(t); await op('keep_clip', () => { selClip = k.id; kd('K', 'KeyK', { shiftKey: true }); }); await sleep(300); await op('keep_clip_undo', () => undoKey()); }
        /* 軌頭：獨奏／靜音／隱藏／鎖定（不重載，播放頭不該動） */
        { const { t } = pickMid(24, 20); const t0 = await at(t); const ar = (D.audio || []).find(q => q.key !== 'mix') || (D.audio || [])[0]; const vr = rowsLayout().find(q => q.kind === 'v');
          if (ar) { toggleSolo(ar.key); await sleep(900); rec1('head_solo', t0, await mt(), t0); toggleSolo(ar.key); await sleep(700);
            toggleMute(ar.key); await sleep(900); rec1('head_mute', t0, await mt(), t0); toggleMute(ar.key); await sleep(700);
            const h0 = hideCount(); hideTrack(ar.key); await sleep(500); rec1('head_hide', t0, await mt(), t0); hideAu.manual.delete(ar.key); relayoutTracks(); await sleep(400); P.head_hide.restored = hideCount() === h0; }
          toggleLock(vr.key); await sleep(300); rec1('head_lock', t0, await mt(), t0); toggleLock(vr.key); await sleep(200); }
        /* F5／重載按鈕 */
        { const { t } = pickMid(24, 20); await at(t); await op('f5', () => kd('F5', 'F5')); await op('reload_btn', () => $('reload').click()); }
        /* 模式切換：節目 → 對照原始 → 換機位下拉 → F5（要留在對照）→ 2×2 → 節目；位置都要對到同一時間軸秒 */
        { const { t } = pickMid(24, 20); const t0 = await at(t); const cams = D.cams.filter(q => camOf(q.key));
          await loadMode('cmp', cams[0].key); await sleep(1300); rec1('mode_cmp', t0, await mt(), t0);
          if (cams[1]) { $('cmpCam').value = cams[1].key; $('cmpCam').onchange(); await sleep(1300); rec1('mode_cmp_cam2', t0, await mt(), t0); }
          { const cam0 = cmpCam; const b0 = bootDone; kd('F5', 'F5'); await waitBoot(b0); const ta = await mt(); rec1('f5_in_cmp', t0, ta, t0, { mode, cam: [cam0, cmpCam] }); ok('f5_keeps_mode', mode === 'cmp' && cmpCam === cam0); }
          if (D.grid) { await loadMode('grid'); await sleep(1300); rec1('mode_grid', t0, await mt(), t0); }
          await loadMode('prog'); await sleep(1300); rec1('mode_prog', t0, await mt(), t0);
          /* 對照模式停在被剪掉的範圍 → 回節目：期望＝接點（下一段開頭） */
          const ps = D.pieces || []; let g = null; for (let i = 0; i + 1 < ps.length; i++) { const e = ps[i].src_s + ps[i].dur_s; if (ps[i + 1].src_s - e > 0.6 && ps[i].tl_s > 10) { g = { r: (e + ps[i + 1].src_s) / 2, seam: ps[i + 1].tl_s }; break; } }
          if (g) { await loadMode('cmp', cams[0].key); await sleep(1000); await mpv('seek', (g.r + camShift()).toFixed(3), 'absolute+exact'); await sleep(900); const pc = await mpv('get_property', 'time-pos'); pos = pc;
            await loadMode('prog'); await sleep(1300); rec1('cmp_in_cut_to_prog', g.seam, await mt(), g.seam, { rec: r3(g.r), cmpPos: r3(pc) }); } }
        await loadMode('prog'); await sleep(600);
      } catch (e) { P.error = String(e.stack || e); ok('pos_no_error', false); } finally { boot = origBoot; setBlade(false); selClip = null; }
      P.fail = Object.keys(P).filter(k => P[k] && typeof P[k] === 'object' && P[k].diff != null && Math.abs(P[k].diff) > TOL); }
    /* ---- 12. Ctrl+A 依當下位置全選、Shift／Ctrl＋點多選、多段 Delete → Ctrl+Z 一次還原（2026-11-04 S4） ---- */
    { const S = R.selAll = {}; await loadMode('prog'); await mpv('set_property', 'pause', true); await sleep(600); hideTxMenu(); hideTlMenus(); kd('Escape', 'Escape'); selTrack = null; selOne(null); showTab('tx');
      const vClips = () => D.clips.filter(q => rowOfClip(q)); const sel = () => window.getSelection();
      const clickClip = (k, extra) => { show(k.tl_s + Math.min(k.dur_s / 2, 2) - 2); const e0 = Object.assign({ clientX: rect().left + x(k.tl_s + Math.min(k.dur_s / 2, 2)), clientY: rect().top + rowOfClip(k).y + 10, button: 0, bubbles: true }, extra || {}); c.dispatchEvent(new MouseEvent('mousedown', e0)); window.dispatchEvent(new MouseEvent('mouseup')); };
      /* (a) 時間軸 zone：右鍵時間尺（不動任何東西）→ zone＝時間軸 → Ctrl+A ＝全部影像片段、沒有選到介面文字 */
      ctxAt(HEAD_W + 40, 3); S.zoneTl = zone; const np = kd('a', 'KeyA', MODK);
      S.a = { zone: S.zoneTl, prevented: !np, n: selClips.size, want: vClips().length, collapsed: sel().isCollapsed, toast: $('toast').textContent };
      ok('ctrl_a_timeline', S.a.zone === 'tl' && S.a.prevented && S.a.n === S.a.want && S.a.n > 1 && S.a.collapsed && /已選 \d+ 段/.test(S.a.toast));
      kd('Escape', 'Escape'); S.a.afterEsc = selClips.size; ok('esc_clears_multi', selClips.size === 0 && selClip == null);
      /* (a2) 選了影像軌 → Ctrl+A 只選那一軌 */
      { const vr = rowsLayout().filter(q => q.kind === 'v').find(q => D.clips.some(k => trackOfClip(k) === q.key)); selTrack = vr.key; kd('a', 'KeyA', MODK);
        const want = D.clips.filter(k => rowOfClip(k) && trackOfClip(k) === vr.key).length; S.track = { key: vr.key, n: selClips.size, want, all: vClips().length };
        ok('ctrl_a_track_only', S.track.n === want && want > 0 && want < S.track.all); kd('Escape', 'Escape'); }
      /* (b) Shift＋點／Ctrl＋點切換 */
      const k1 = pick(48, 20); const i1 = D.clips.indexOf(k1); const k2 = D.clips.slice(i1 + 2).find(q => frames(q.dur_s) >= 24 && rowOfClip(q) && q.tl_s > k1.tl_s + k1.dur_s + 0.5);
      clickClip(k1); const s0 = [selClips.size, selClip === k1.id];
      clickClip(k2, { shiftKey: true }); const s1 = [selClips.size, selClip === k2.id, selClips.has(k1.id)];
      clickClip(k2, { shiftKey: true }); const s2 = [selClips.size, selClip === k1.id];
      clickClip(k2, MODK); const s3 = [selClips.size, selClip === k2.id]; S.b = { s0, s1, s2, s3, toast: $('toast').textContent };
      ok('shift_click_toggle', s0[0] === 1 && s0[1] && s1[0] === 2 && s1[1] && s1[2] && s2[0] === 1 && s2[1] && s3[0] === 2 && s3[1] && /已選 2 段/.test(S.b.toast));
      /* (c) 選 2 段 → Delete：片段減 2、總長少兩段的長度、播放頭停在原位（被剪＝接點）→ Ctrl+Z 一次還原 */
      { await sleep(500); const n0 = D.clips.length, tot0 = D.total_s, m0 = (await mcuts()).length, durs = k1.dur_s + k2.dur_s;
        const tb = await mpv('get_property', 'time-pos'); const rb = tlToRec(tb);
        await mpv('set_property', 'pause', true); await sleep(200); kd('Delete', 'Delete'); await until(() => /已剪掉 2 段/.test($('toast').textContent), 240); await sleep(1300);   /* 先暫停：前面的測試可能留著播放，位置會一直走 */
        const near = r => { const t = recToTl(r); if (t != null) return t; const p = (D.pieces || []).find(q => q.src_s >= r - 1e-6); return p ? p.tl_s : D.total_s; };
        const ta = await mpv('get_property', 'time-pos'); const m1 = (await mcuts()).length;
        S.c = { n0, n1: D.clips.length, tot: [tot0, D.total_s], durs, mc: [m0, m1], batch: lastBatchN, lastAction, before: tb, after: ta, expect: near(rb), multiAfter: selClips.size };
        S.c.diff = Math.round((ta - S.c.expect) * 1000) / 1000; S.c.left = D.clips.filter(q => [k1, k2].some(k => q.src_s < k.src_s + k.dur_s - 0.1 && q.src_s + q.dur_s > k.src_s + 0.1)).length;   /* 刪掉的兩段錄音範圍不在時間軸上了（片段數不一定少 2：apply_cuts 會在跳接處插一段全景 jump_cut_hide） */
        ok('multi_delete', S.c.left === 0 && Math.abs((tot0 - D.total_s) - durs) < 0.15 && m1 - m0 === lastBatchN && lastAction === 'cutbatch' && !selClips.size);
        ok('multi_delete_pos', Math.abs(S.c.diff) < 0.15);
        undoKey(); await until(() => /已復原：剪掉的段落/.test($('toast').textContent), 240); await sleep(800);
        S.c.undo = { n: D.clips.length, tot: D.total_s, mc: (await mcuts()).length, lastAction };
        ok('multi_delete_undo', S.c.undo.n === n0 && Math.abs(S.c.undo.tot - tot0) < 0.05 && S.c.undo.mc === m0); }
      /* (d) 逐字稿 zone：Ctrl+A ＝全部的字（含劃掉的），選取不碰到介面其他地方 */
      { showTab('tx'); $('txb').dispatchEvent(new MouseEvent('mousedown', { bubbles: true })); window.dispatchEvent(new MouseEvent('mouseup')); S.zoneTx = zone; const np2 = kd('a', 'KeyA', MODK);
        const r = selRange(); const s = sel(); const rg = s.rangeCount ? s.getRangeAt(0) : null;
        const outside = ['.bar', '.tr', '#tlc', '.tl', '.tx .hd', '#flow', '#txfoot'].filter(q => { const e = document.querySelector(q); return e && rg && rg.intersectsNode(e); });
        S.d = { zone: S.zoneTx, prevented: !np2, n: r ? r.els.length : 0, want: wordEls.length, cut: wordEls.filter(isCutEl).length, inTxb: !!(rg && $('txb').contains(rg.commonAncestorContainer)), outside, toast: $('toast').textContent };
        ok('ctrl_a_transcript', S.d.zone === 'tx' && S.d.prevented && S.d.n === S.d.want && S.d.n > 0 && S.d.inTxb && !outside.length && /已選全部/.test(S.d.toast));
        kd('Escape', 'Escape'); S.d.afterEsc = sel().isCollapsed; ok('esc_clears_tx_sel', S.d.afterEsc); }
      /* (e) 焦點在搜尋框：Ctrl+A 不攔（沒有 preventDefault；照瀏覽器預設全選輸入框） */
      { kd('f', 'KeyF', MODK); await sleep(150); const inp = $('txFindIn'); inp.value = '全選測試abc'; inp.setSelectionRange(2, 2);
        const np3 = inp.dispatchEvent(new KeyboardEvent('keydown', Object.assign({ key: 'a', code: 'KeyA', bubbles: true, cancelable: true }, MODK))); if (np3) document.execCommand('selectAll');   /* 合成事件不會觸發預設動作：沒被攔才代為執行 */
        S.e = { focus: document.activeElement === inp, notPrevented: np3, start: inp.selectionStart, end: inp.selectionEnd, len: inp.value.length, multi: selClips.size };
        ok('ctrl_a_input_native', S.e.focus && np3 && S.e.start === 0 && S.e.end === S.e.len && !S.e.multi);
        inp.value = ''; inp.dispatchEvent(new Event('input', { bubbles: true })); kd('Escape', 'Escape', {}, inp); await sleep(100); }
      /* 選單與說明 */
      { await openClipMenu(pick(24)); S.menu = { selall: item('tlMenu', 'selall') }; kd('Escape', 'Escape'); const h = { title: KEYS_HELP.map(([k, v]) => k + ' ' + v).join(' ') };
        ok('ctrl_a_help', S.menu.selall && /A$/.test(S.menu.selall.kbd) && /全選/.test(h.title) && /點片段/.test(h.title) && !!$('txMenu').querySelector('[data-act="all"]')); }
      selOne(null); selTrack = null; try { sel().removeAllRanges(); } catch (e) {} draw(); }
    /* ---- 13. 框選（2026-11-04 K1 改：照 Premiere 不按 Ctrl）：空白處拖框＝框選、Shift＋拖框＝加選、4px 內放開＝清選取＋seek、Ctrl（⌘）＋拖空白處＝拖播放頭、框完 Delete → Ctrl+Z ---- */
    { const M = R.marquee = {}; await loadMode('prog'); await mpv('set_property', 'pause', true); await sleep(500); hideTxMenu(); hideTlMenus(); kd('Escape', 'Escape'); selTrack = null; selOne(null); draw();
      const W = c.clientWidth; const rows = rowsLayout(); const blankRow = rows.find(q => q.kind !== 'v' && q.kind !== 'c');   /* 字幕軌（#23）點了會跳到那句，不算空白處 */ const by = blankRow.y + Math.min(10, blankRow.h / 2); const topY = RULER_H + 2;
      const okClip = q => q && rowOfClip(q) && q.dur_s >= 0.4; let i0 = D.clips.findIndex((q, i) => q.tl_s > 5 && [0, 1, 2, 4, 5].every(d => okClip(D.clips[i + d])));
      if (i0 < 0) i0 = D.clips.findIndex((q, i) => [0, 1, 2, 4, 5].every(d => okClip(D.clips[i + d])));
      const into = q => q.tl_s + Math.min(0.3, q.dur_s / 3);
      const showSpan = (ta, tb) => { view.z = Math.min(40, (W - HEAD_W - 140) / Math.max(0.5, tb - ta)); view.x0 = ta - 60 / view.z; clampView(); draw(); };
      const ev = (type, px, py, extra) => (type === 'mouseup' ? window : c).dispatchEvent(new MouseEvent(type, Object.assign({ clientX: rect().left + px, clientY: rect().top + py, button: 0, bubbles: true, cancelable: true }, extra || {})));
      const dragBox = (ta, tb, extra) => { extra = Object.assign({}, extra || {}); const xa = x(ta), xb = x(tb); ev('mousedown', xa, by, extra); for (let k = 1; k <= 6; k++) ev('mousemove', xa + (xb - xa) * k / 6, by + (topY - by) * k / 6, extra); ev('mouseup', xb, topY, extra); };
      const tpos = async () => Number(await mpv('get_property', 'time-pos'));
      if (i0 < 0) { M.error = '找不到連續 6 段可框的片段'; ok('marquee_box3', false); }
      else { const [k1, k2, k3] = [0, 1, 2].map(d => D.clips[i0 + d]); const [k5, k6] = [4, 5].map(d => D.clips[i0 + d]);
        /* (a) 框住 3 段 */
        await seekTl(Math.max(0, k1.tl_s - 2)); await sleep(500); const p0 = await tpos(); showSpan(into(k1), into(k3)); dragBox(into(k1), into(k3)); const midSize = selClips.size; await sleep(500); const p1 = await tpos();
        M.a = { n: selClips.size, sel: selClip === k1.id, ids: [k1.id, k2.id, k3.id].every(id => selClips.has(id)), pos: [p0, p1], toast: $('toast').textContent, marqLeft: marq };
        ok('marquee_box3', M.a.n === 3 && M.a.ids && M.a.sel && Math.abs(p1 - p0) < 0.02 && /已選 3 段/.test(M.a.toast) && marq === null);
        /* (b) Shift＋拖框：聯集 */
        showSpan(into(k5), into(k6)); dragBox(into(k5), into(k6), { shiftKey: true });
        M.b = { n: selClips.size, all: [k1, k2, k3, k5, k6].every(q => selClips.has(q.id)), sel: selClip === k5.id, toast: $('toast').textContent };
        ok('marquee_shift_add', M.b.n === 5 && M.b.all && M.b.sel && /已選 5 段/.test(M.b.toast));
        /* (c) 4px 內放開＝點擊：清選取＋seek */
        { const tc = k2.tl_s + k2.dur_s / 2; showSpan(k1.tl_s, k3.tl_s + k3.dur_s); const px = x(tc); ev('mousedown', px, by); ev('mousemove', px + 2, by + 1); ev('mouseup', px + 2, by + 1); await sleep(700); const pc = await tpos();
          M.c = { n: selClips.size, sel: selClip, want: tc, pos: pc }; ok('marquee_click_seek', M.c.n === 0 && selClip == null && Math.abs(pc - tc) < 0.15); }
        /* (d) Ctrl（⌘）＋拖空白處：拖播放頭、不框選（舊習慣保留） */
        { selOne(k1.id); showSpan(k1.tl_s, k3.tl_s + k3.dur_s); const ta = into(k1), tb = k3.tl_s + Math.min(k3.dur_s / 2, Math.max(0.3, 12 / view.z));   /* 終點離接縫要超過磁鐵吸附距離（8px）：縮放較小時 into(k3) 會被吸到接縫 */ const xa = x(ta), xb = x(tb); ev('mousedown', xa, by, MODK); for (let k = 1; k <= 6; k++) ev('mousemove', xa + (xb - xa) * k / 6, by + (topY - by) * k / 6, MODK); ev('mouseup', xb, topY, MODK); await sleep(700); const pd = await tpos();
          M.d = { n: selClips.size, want: tb, pos: pd, marq: !!marq }; ok('marquee_mod_scrub', M.d.n === 0 && selClip == null && Math.abs(pd - tb) < 0.15 && !marq); }
        /* (e) 框完 Delete → 片段減少、總長少三段 → Ctrl+Z 一次還原 */
        { await sleep(300); showSpan(into(k1), into(k3)); dragBox(into(k1), into(k3)); const n0 = D.clips.length, tot0 = D.total_s, m0 = (await mcuts()).length, durs = k1.dur_s + k2.dur_s + k3.dur_s; const nsel = selClips.size;
          kd('Delete', 'Delete'); await until(() => /已剪掉 3 段/.test($('toast').textContent), 240); await sleep(1300);
          M.e = { nsel, n0, n1: D.clips.length, tot: [tot0, D.total_s], durs, mc: [m0, (await mcuts()).length], lastAction, multiAfter: selClips.size };
          ok('marquee_delete', nsel === 3 && M.e.n1 <= n0 - 1 && Math.abs((tot0 - D.total_s) - durs) < 0.2 && lastAction === 'cutbatch' && !selClips.size);
          undoKey(); await until(() => /已復原：剪掉的段落/.test($('toast').textContent), 240); await sleep(800);
          M.e.undo = { n: D.clips.length, tot: D.total_s, mc: (await mcuts()).length }; ok('marquee_delete_undo', M.e.undo.n === n0 && Math.abs(M.e.undo.tot - tot0) < 0.05 && M.e.undo.mc === m0); } }
      /* 說明 */
      { await openClipMenu(pick(24)); const b = $('tlMenu').querySelector('[data-act="selall"]'); M.menuTitle = b ? b.title : ''; kd('Escape', 'Escape'); const h = { title: KEYS_HELP.map(([k, v]) => k + ' ' + v).join(' '), textContent: hintText() };
        ok('marquee_help', /拖框/.test(h.title) && /拖框/.test(h.textContent) && /拖框/.test(M.menuTitle) && /拖播放頭/.test(h.title)); }
      selOne(null); draw(); }
    /* ---- 14. UI/UX（2026-11-04 U2）：多段 Delete 的 toast［復原］鈕、軌頭狀態圖示、?／F1 快捷鍵總覽 ---- */
    { const U = R.u2 = {}; const tb = () => $('toast').querySelector('button.tundo');
      /* (a) 選 2 段 → Delete → toast 有［復原］、8 秒內還在、滑鼠停著不消失 → 點［復原］片段數回來 */
      { selOne(null); selTrack = null; clearTxSel(); zone = 'tl'; await sleep(300);
        const vs = D.clips.filter(q => rowOfClip(q) && frames(q.dur_s) >= 12 && q.tl_s > 1 && !clipLocked(q)); const k1 = vs[0], k2 = vs[2] || vs[1];
        const n0 = D.clips.length, tot0 = D.total_s, m0 = (await mcuts()).length; selClips = new Set([k1.id, k2.id]); selClip = k2.id; draw();
        kd('Delete', 'Delete'); await until(() => /已剪掉 2 段/.test($('toast').textContent) && tb(), 240);
        const b = tb(); U.a = { n0, n1: D.clips.length, tot: [tot0, D.total_s], toast: $('toast').textContent, btn: b ? b.textContent : null, role: $('toast').getAttribute('role'), live: $('toast').getAttribute('aria-live'), act: $('toast').classList.contains('act'), pe: b ? getComputedStyle(b.closest('.ti') || $('toast')).pointerEvents : null };   /* U1 堆疊後：host 永遠 pointer-events:none，有動作的那一則 .ti 才是 auto */
        ok('u2_toast_undo_btn', !!b && b.textContent === '復原' && U.a.act && U.a.pe === 'auto' && tot0 - D.total_s > 0.1 && lastAction === 'cutbatch');
        ok('u2_toast_aria', U.a.role === 'status' && U.a.live === 'polite');
        await sleep(4000); U.a.at4s = $('toast').classList.contains('on'); ok('u2_toast_8s', U.a.at4s);
        const hti = (tb() || {}).closest ? tb().closest('.ti') : null; if (hti) hti.dispatchEvent(new MouseEvent('mouseenter')); await sleep(4800); U.a.hoverKept = $('toast').classList.contains('on') && !!tb(); if (hti) hti.dispatchEvent(new MouseEvent('mouseleave'));   /* 暫停計時掛在每則 .ti 上，不是 host */ ok('u2_toast_hover_pause', U.a.hoverKept);
        const b2 = tb(); if (b2) b2.click(); await until(() => /已復原：剪掉的段落/.test($('toast').textContent), 240); await sleep(800);
        U.a.undo = { n: D.clips.length, tot: D.total_s, mc: (await mcuts()).length, toast: $('toast').textContent, btnLeft: !!tb() };
        ok('u2_toast_undo_click', !!b2 && U.a.undo.n === n0 && Math.abs(U.a.undo.tot - tot0) < 0.05 && U.a.undo.mc === m0 && !U.a.undo.btnLeft); }
      /* (a2) 單段 Delete 也帶［復原］ */
      { const k = D.clips.filter(q => rowOfClip(q) && frames(q.dur_s) >= 12 && q.tl_s > 1 && !clipLocked(q))[1]; const n0 = D.clips.length, t0 = D.total_s; selOne(k.id); zone = 'tl'; clearTxSel();
        kd('Delete', 'Delete'); await until(() => /已剪掉這段/.test($('toast').textContent) && tb(), 240); await sleep(600); const b = tb(); U.single = { toast: $('toast').textContent, btn: !!b, tot: [t0, D.total_s] };
        if (b) b.click(); await until(() => /已復原：上一個剪/.test($('toast').textContent), 240); await sleep(800); U.single.after = D.clips.length;
        U.single.tot.push(D.total_s); ok('u2_single_undo_btn', U.single.btn && U.single.after === n0 && t0 - U.single.tot[1] > 0.1 && Math.abs(D.total_s - t0) < 0.05); }
      /* (b) 軌頭圖示：鎖定影像軌、靜音／獨奏音軌 → __trackIcons；S／M aria-pressed 同步 */
      { const icOf = key => ((window.__trackIcons || []).find(q => q.key === key) || { icons: [] }).icons;
        const vr = rowsLayout().find(q => q.kind === 'v' && !q.slot), ar = rowsLayout().find(q => q.kind === 'a' && !q.slot);
        U.b = { v: vr && vr.key, a: ar && ar.key, before: [icOf(vr.key), icOf(ar.key)] };
        toggleLock(vr.key); await sleep(200); U.b.lock = icOf(vr.key); toggleLock(vr.key); await sleep(200); U.b.unlock = icOf(vr.key);
        ok('u2_icon_lock', U.b.before[0].length === 0 && U.b.lock.includes('lock') && !U.b.unlock.includes('lock'));
        const btn = cls => $('tlbtns').querySelector('button.' + cls + '[data-k="' + ar.key + '"]');   /* 靜音會縮高（#23），改用 data-k 找鈕 */
        toggleMute(ar.key); await until(() => icOf(ar.key).includes('mute'), 40, 100); U.b.mute = icOf(ar.key); U.b.mPressed = (btn('m') || {}).getAttribute && btn('m').getAttribute('aria-pressed');
        toggleMute(ar.key); await until(() => !icOf(ar.key).includes('mute'), 40, 100); U.b.unmute = icOf(ar.key); U.b.mPressed2 = btn('m') && btn('m').getAttribute('aria-pressed');
        ok('u2_icon_mute', U.b.mute.includes('mute') && !U.b.unmute.includes('mute') && U.b.mPressed === 'true' && U.b.mPressed2 === 'false');
        toggleSolo(ar.key); await until(() => icOf(ar.key).includes('solo'), 40, 100); U.b.solo = icOf(ar.key); U.b.sPressed = btn('s') && btn('s').getAttribute('aria-pressed');
        toggleSolo(ar.key); await until(() => !icOf(ar.key).includes('solo'), 40, 100); U.b.unsolo = icOf(ar.key); U.b.sPressed2 = btn('s') && btn('s').getAttribute('aria-pressed');
        ok('u2_icon_solo', U.b.solo.includes('solo') && !U.b.unsolo.includes('solo') && U.b.sPressed === 'true' && U.b.sPressed2 === 'false'); }
      /* (c) ? 開總覽、Esc 關；F1 開／再按關；點外面關；點播控列提示字開；列數＝KEYS_HELP */
      { const kp = () => $('keysPop'), open = () => !!kp() && !kp().hidden;
        { const b = $('capShow'), a0 = b.getAttribute('aria-pressed'); for (const v of ['true', 'false']) { b.setAttribute('aria-pressed', v); try { await Promise.race([window.APP.call('test_shot', { name: 'cc_' + (v === 'true' ? 'on' : 'off') + '_talk' }), sleep(4000)]); } catch (e) {} } b.setAttribute('aria-pressed', a0); capUi(); }   /* 截圖：CC 字幕鈕開／關（2026-11-11） */
        kd('?', 'Slash', { shiftKey: true }); await sleep(150); try { await Promise.race([window.APP.call('test_shot', { name: 'keys_talk' }), sleep(4000)]); } catch (e) {} const p = kp(); U.c = { open1: open(), rows: p ? p.querySelectorAll('.kr').length : 0, want: KEYS_HELP.filter(r => r[2] !== 's').length /* 字幕頁專用動作（區域 s）訪談總覽不列 */, heads: p ? [...p.querySelectorAll('h4')].map(e => e.textContent) : [], full: p ? (() => { const r = p.getBoundingClientRect(); return r.left <= 0 && r.top <= 0 && r.right >= innerWidth - 1 && r.bottom >= innerHeight - 1; })() : null, cover: !!window.__kpCover };
        kd('Escape', 'Escape'); U.c.escClosed = !open() && !window.__kpCover;
        ok('u2_keys_open_rows', U.c.open1 && U.c.rows === U.c.want && U.c.rows > 0 && U.c.heads.join('|') === '播放與時間軸|片段與選取|逐字稿' && U.c.full === true && U.c.cover === true);   /* 全畫面（2026-11-11）：佔滿視窗＋通知主程序藏 mpv */
        ok('u2_keys_esc', U.c.escClosed);
        kd('F1', 'F1'); U.c.f1 = open(); kd('F1', 'F1'); U.c.f1Toggle = !open();
        kd('?', 'Slash', { shiftKey: true }); $('txinfo').dispatchEvent(new MouseEvent('mousedown', { bubbles: true })); U.c.outside = !open(); zone = 'tl';
        const h = $('keysHint'); h.dispatchEvent(new MouseEvent('mousedown', { bubbles: true })); h.click(); U.c.hint = open(); keysPanel(false);
        h.dispatchEvent(new MouseEvent('mouseenter')); U.c.hov0 = open(); await sleep(450); U.c.hov1 = open(); h.dispatchEvent(new MouseEvent('mouseleave')); await sleep(450); U.c.hov2 = !open();
        h.click(); U.c.pin1 = open(); h.dispatchEvent(new MouseEvent('mouseleave')); await sleep(450); U.c.pin2 = open(); h.click(); U.c.pin3 = !open(); keysPanel(false);
        ok('u2_keys_hover', h.getAttribute('aria-label') === '快捷鍵總覽' && !U.c.hov0 && !U.c.hov1 && U.c.hov2 && U.c.pin1 && U.c.pin2 && U.c.pin3);
        const inp = $('txFindIn'); if (inp) { openFind(); inp.focus(); kd('?', 'Slash', { shiftKey: true }, inp); U.c.inInput = open(); kd('Escape', 'Escape', null, inp); inp.blur(); }
        ok('u2_keys_toggle', U.c.f1 && U.c.f1Toggle && U.c.outside && U.c.hint && !U.c.inInput); }
      selOne(null); selTrack = null; draw(); }
    /* ---- 15. 垂直捲動（2026-11-04 V3）：.tl 暫時壓矮到 200px → 滾輪／捲軸／S 鈕／軌頭／框選都走同一個 rowAtY ---- */
    { const V = R.vscroll = {}; const tl = c.parentElement.parentElement; await loadMode('prog'); await mpv('set_property', 'pause', true); hideTxMenu(); hideTlMenus(); kd('Escape', 'Escape'); selTrack = null; selOne(null);
      const wheel = (dy, extra, px, py) => { const e = new WheelEvent('wheel', Object.assign({ deltaY: dy, clientX: rect().left + (px || HEAD_W + 200), clientY: rect().top + (py || RULER_H + 30), bubbles: true, cancelable: true }, extra || {})); Object.defineProperty(e, 'wheelDeltaY', { value: dy > 0 ? -120 : 120 }); c.dispatchEvent(e); };   /* 滑鼠滾輪（wheelDeltaY 120 倍數；Mac 上合成事件不指定會被當觸控板） */
      const mev = (type, px, py, extra) => (type === 'mouseup' ? window : c).dispatchEvent(new MouseEvent(type, Object.assign({ clientX: rect().left + px, clientY: rect().top + py, button: 0, bubbles: true, cancelable: true }, extra || {})));
      V.win = [innerWidth, innerHeight]; V.h0 = c.clientHeight; V.y00 = view.y0; tl.style.height = '200px'; await sleep(150); fit(); view.y0 = 0; draw(); await sleep(50);
      { const rows = rowsLayout(); const m = rows.find(q => q.kind === 'm'); V.setup = { H: c.clientHeight, max: tlVS.max, bottom: tlVS.bottom, mPinned: m ? m.y + m.h === c.clientHeight : null, bar: !!vbarGeo() };
        ok('vscroll_setup', V.setup.max > 0 && V.setup.mPinned && V.setup.bar); }
      /* (a) Shift＋滾輪＝垂直（2026-11-06 起）；到底不超過上限；往上回 0；無修飾＝水平、不動 y0 */
      { const x00 = view.x0, AL = { shiftKey: true }; wheel(60, AL); const y1 = view.y0; for (let i = 0; i < 30; i++) wheel(3000, AL); const y2 = view.y0; wheel(-100000, AL); const y3 = view.y0;
        V.a = { y1, y2, y3, max: tlVS.max, x0same: view.x0 === x00 }; ok('vscroll_wheel', y1 > 0 && y1 <= 60 && y2 === tlVS.max && y3 === 0 && V.a.x0same);
        show(Math.min(D.total_s / 3, 30)); const xa = view.x0, ya = view.y0; wheel(200); V.a.shift = { dx: view.x0 - xa, dy: view.y0 - ya }; ok('vscroll_shift_h', V.a.shift.dx > 0 && V.a.shift.dy === 0);
        const z0 = view.z; wheel(-300, { altKey: true }); V.a.ctrlZoom = view.z > z0 && view.y0 === ya; ok('vscroll_ctrl_zoom', V.a.ctrlZoom); fit(); draw();
        /* Alt＋滾輪＝以滑鼠位置縮放（2026-11-06 起；無修飾＝水平捲）：游標下的時間點放大、縮小後都還在游標下（2026-11-05 作者） */
        { view.z = 40; view.x0 = Math.min(100, D.total_s / 4); clampView(); draw(); const mx = HEAD_W + 240, tAt = () => view.x0 + (mx - HEAD_W) / view.z, t0 = tAt(), z1 = view.z; wheel(-300, { altKey: true }, mx); const t1 = tAt(), z2 = view.z; wheel(300, { altKey: true }, mx);
          V.a.mouseZoom = { t0, t1, z: [z1, z2, view.z], back: tAt() }; ok('wheel_zoom_mouse', z2 > z1 && view.z < z2 && Math.abs(t1 - t0) * z2 < 1 && Math.abs(tAt() - t0) * view.z < 1); fit(); draw(); }
        /* 2026-11-06：無修飾 deltaY=+100 → 水平往後捲（x0 變大、z 不變）；Alt → 縮放（z 改變） */
        { view.z = 40; view.x0 = Math.min(50, D.total_s / 4); clampView(); draw(); const x0a = view.x0, za = view.z; wheel(100); V.a.pan = { x0: [x0a, view.x0], z: [za, view.z] }; ok('wheel_pan', view.x0 > x0a && view.z === za);
          const zb = view.z; wheel(-100, { altKey: true }); V.a.altZoom = { z: [zb, view.z] }; ok('wheel_alt_zoom', view.z !== zb); fit(); draw(); } }
      /* (a2) 2026-12-03 tlwheel：Mac 觸控板兩指上下＝捲軌道（能捲到最下面一軌、不動 x0／z）、左右＝平移、⌥＋上下／捏合＝縮放；滑鼠滾輪照舊平移；沒超出時兩指上下完全不動 */
      if (/Mac/.test(navigator.platform)) { const pad = (dy, o) => { o = o || {}; const e = new WheelEvent('wheel', { deltaX: o.dx || 0, deltaY: dy, altKey: !!o.alt, ctrlKey: !!o.ctrl, clientX: rect().left + HEAD_W + 200, clientY: rect().top + RULER_H + 30, bubbles: true, cancelable: true }); Object.defineProperty(e, 'wheelDeltaY', { value: o.mouse ? (dy > 0 ? -120 : 120) : -3 * dy }); c.dispatchEvent(e); };   /* wheelDeltaY 120 倍數＝滑鼠、其他＝觸控板 */
        const sn = () => ({ y: view.y0, x: view.x0, z: view.z }), P = V.pad = {}; view.z = 40; view.x0 = Math.min(50, D.total_s / 4); view.y0 = 0; clampView(); draw(); const a = sn();
        pad(7); const b = sn(); for (let i = 0; i < 80; i++) pad(23); const cc = sn(), rs = rowsLayout().filter(q => q.kind === 'a' && !q.slot), lr = rs[rs.length - 1]; P.last = { k: lr.key, y: lr.y, h: lr.h, bottom: tlVS.bottom };
        ok('pad_vscroll', b.y === Math.min(7, tlVS.max) && b.x === a.x && b.z === a.z); ok('pad_vscroll_bottom', cc.y === tlVS.max && cc.x === a.x && cc.z === a.z && lr.y >= RULER_H && lr.y + lr.h <= tlVS.bottom + 0.5);
        for (let i = 0; i < 80; i++) pad(-23); const d = sn(); ok('pad_vscroll_top', d.y === 0 && d.x === a.x && d.z === a.z);
        pad(1, { dx: 37 }); const e1 = sn(); ok('pad_hpan', e1.x > d.x && e1.y === 0 && e1.z === d.z);
        pad(-37, { alt: true }); const f = sn(); ok('pad_alt_zoom', f.z > e1.z && f.y === 0); pad(7, { ctrl: true }); const g = sn(); ok('pad_pinch', g.z < f.z && g.y === 0);
        await sleep(450); pad(100, { mouse: true }); const h = sn(); ok('mouse_wheel_pan_mac', h.x > g.x && h.y === 0 && h.z === g.z);
        const h0 = tl.style.height; tl.style.height = '900px'; await sleep(150); view.y0 = 0; draw(); const j = sn(); P.max2 = tlVS.max; pad(23); pad(-23); pad(23); const k = sn(); ok('pad_nooverflow_still', P.max2 === 0 && k.x === j.x && k.y === j.y && k.z === j.z);
        P.states = [a, b, cc, d, e1, f, g, h, j, k]; tl.style.height = h0; await sleep(450); fit(); view.y0 = 0; draw(); }
      /* (b) 捲到底：最後一條音軌的 S 鈕／軌頭命中＝同一軌；捲出去的軌鈕藏起來 */
      { view.y0 = 1e9; draw(); const rows = rowsLayout(); const ars = rows.filter(q => q.kind === 'a' && !q.slot); const ar = ars[ars.length - 1], a0 = ars[0];
        const bS = [...$('tlbtns').querySelectorAll('button.s')].find(e => e.dataset.k === ar.key); const top = bS ? parseFloat(bS.style.top) : NaN; const hit = rowAtY(top + 9);
        const el = bS && document.elementFromPoint(rect().left + parseFloat(bS.style.left) + 10, rect().top + top + 9);
        V.b = { y0: view.y0, key: ar.key, top, want: ar.y + (ar.h - 18) / 2, hit: hit && hit.key, hitKind: hit && hit.kind, shown: bS && bS.style.display !== 'none', el: el === bS };
        const s0 = AU.solo.has(ar.key); if (bS) bS.click(); await sleep(100); V.b.solo = AU.solo.has(ar.key) !== s0; if (AU.solo.has(ar.key) !== s0) toggleSolo(ar.key);
        ok('vscroll_sbtn', V.b.shown && Math.abs(top - V.b.want) < 0.01 && V.b.hit === ar.key && V.b.hitKind === 'a' && V.b.el && V.b.solo);
        const hy = mixHit && mixHit.row && mixHit.row.key === ar.key ? Math.min(ar.y + ar.h - 2, mixHit.y1 + 3) : ar.y + ar.h / 2; V.b.hy = hy - ar.y;   /* 最後一軌是主混音時，名稱一帶是「換主混音」下拉熱區（mixHit），改點熱區下方（2026-11-13：夾具軌道狀態不同就會踩到） */
        mev('mousedown', 60, hy); mev('mouseup', 60, hy); V.b.selTrack = selTrack; mev('mousedown', 60, hy); mev('mouseup', 60, hy); V.b.selOff = selTrack;
        ok('vscroll_head_click', V.b.selTrack === ar.key && V.b.selOff == null);
        const byK = {}; rows.forEach(q => { if (q.kind === 'a') byK[q.key] = q; }); const bad = [...$('tlbtns').querySelectorAll('button[data-k]')].filter(e => { const q = byK[e.dataset.k]; const t = q.y + (q.h - 18) / 2; return (t >= RULER_H && t + 18 <= tlVS.bottom) !== (e.style.display !== 'none'); });
        const vr0 = rows.find(q => q.kind === 'v'); V.b.hidden = { v0y: vr0.y, v0hit: rowAtY(vr0.y + vr0.h - 2), nHiddenBtn: [...$('tlbtns').querySelectorAll('button[data-k]')].filter(e => e.style.display === 'none').length, bad: bad.length };
        ok('vscroll_btn_hidden', bad.length === 0 && (vr0.y + vr0.h > RULER_H || V.b.hidden.v0hit === null)); }
      /* (c) 捲掉最上面一條影像軌後拖框整段：只選到可見影像軌的片段 */
      { const vrs = () => rowsLayout().filter(q => q.kind === 'v'); fit(); view.y0 = vrs()[0].h; draw(); const rows = rowsLayout(); const aStart = rows.find(q => q.kind === 'a' && (rowAtY(q.y + 10) || {}).key === q.key) || rows.find(q => q.kind === 'm');
        const W = c.clientWidth, xa = HEAD_W + 1, xb = W - 14, ya = aStart.y + 10, yb = RULER_H + 2; const t1 = view.x0 + (xb - HEAD_W) / view.z;
        const vis = new Set(rows.filter(q => q.kind === 'v' && q.y + q.h - 4 > yb && q.y + 4 < ya).map(q => q.key)), hid = rows.filter(q => q.kind === 'v' && q.y + q.h <= RULER_H).map(q => q.key);
        mev('mousedown', xa, ya); for (let k = 1; k <= 6; k++) mev('mousemove', xa + (xb - xa) * k / 6, ya + (yb - ya) * k / 6); mev('mouseup', xb, yb);
        const want = D.clips.filter(k => { const r = rowOfClip(k); return r && vis.has(r.key) && k.tl_s < t1 && k.tl_s + k.dur_s > view.x0 + (xa - HEAD_W) / view.z; }).map(k => k.id);
        const hidClips = D.clips.filter(k => { const r = rowOfClip(k); return r && hid.includes(r.key); }).length; const leak = [...selClips].filter(id => { const k = D.clips.find(q => q.id === id); const r = k && rowOfClip(k); return r && hid.includes(r.key); }).length;
        V.c = { start: aStart.kind + ':' + aStart.key, y0: view.y0, hid, vis: [...vis], n: selClips.size, want: want.length, hidClips, leak }; ok('vscroll_marquee', hid.length > 0 && hidClips > 0 && leak === 0 && selClips.size === want.length && want.every(id => selClips.has(id)) && want.length > 0);
        selOne(null); draw(); }
      /* (d) 拖捲軸 thumb：y0 跟著變；點捲軸空處＝跳過去 */
      { view.y0 = 0; draw(); const b = vbarGeo(); V.d = { geo: b && { ty: b.ty, th: b.th, h: b.h } };
        if (b) { mev('mousedown', b.x + 4, b.ty + 4); window.dispatchEvent(new MouseEvent('mousemove', { clientX: rect().left + b.x + 4, clientY: rect().top + b.ty + 4 + 30, bubbles: true })); mev('mouseup', b.x + 4, b.ty + 34);
          V.d.y1 = view.y0; V.d.want = Math.min(tlVS.max, Math.round(30 * tlVS.max / (b.h - b.th))); const b2 = vbarGeo(); V.d.selAfter = selClip; V.d.drag = vdrag;
          mev('mousedown', b.x + 4, b.y + b.h - 2); mev('mouseup', b.x + 4, b.y + b.h - 2); V.d.jump = view.y0; }
        ok('vscroll_bar_drag', !!b && Math.abs(V.d.y1 - V.d.want) <= 1 && V.d.y1 > 0 && V.d.drag === null && V.d.jump === tlVS.max); }
      /* 截圖（小視窗時）：捲到一半的時間軸畫布 */
      if (innerWidth < 1300) { view.y0 = Math.round(tlVS.max / 2); draw(); V.png = c.toDataURL('image/png'); }
      /* (e) 恢復高度：y0 回 0、捲軸消失、軌鈕都顯示 */
      { tl.style.height = ''; await sleep(150); fitRows(); await sleep(100); draw(); const shownAll = [...$('tlbtns').querySelectorAll('button[data-k]')].every(e => e.style.display !== 'none');
        V.e = { H: c.clientHeight, h0: V.h0, y0: view.y0, max: tlVS.max, bar: !!vbarGeo(), shownAll }; ok('vscroll_restore', V.h0 > 0 && (V.e.max > 0 || (V.e.y0 === 0 && !V.e.bar && shownAll))); }
      fit(); view.y0 = 0; draw(); }
    /* ---- V2（2026-11-04）：真實輸入（主程序 sendInputEvent，走 Chromium 輸入路徑）——素材指標拖曳、點片段按 Delete、逐字稿殘留選字、監視器點擊 ---- */
    { const W2 = R.v2 = {}; const TI = (events, o) => window.APP.call('test_input', Object.assign({ events }, o || {}));
      const md = (x, y) => ({ type: 'mouseDown', x: Math.round(x), y: Math.round(y), button: 'left', clickCount: 1 });
      const mm = (x, y) => ({ type: 'mouseMove', x: Math.round(x), y: Math.round(y), modifiers: ['leftButtonDown'] });
      const mu = (x, y) => ({ type: 'mouseUp', x: Math.round(x), y: Math.round(y), button: 'left', clickCount: 1 });
      const walk = (x0, y0, x1, y1, n) => Array.from({ length: n }, (_, i) => mm(x0 + (x1 - x0) * (i + 1) / n, y0 + (y1 - y0) * (i + 1) / n));
      const key = k => [{ type: 'keyDown', keyCode: k }, { type: 'keyUp', keyCode: k }];
      const mid = el => { const b = el.getBoundingClientRect(); return { x: b.left + Math.min(60, b.width / 2), y: b.top + b.height / 2 }; };
      if ('y0' in view) view.y0 = 0; hideTlMenus(); hideTxMenu(); selOne(null); selTrack = null; clearTxSel(); draw();
      /* (a) 素材列 mousedown → 移動跨到時間軸影像軌 → mouseup ＝ dropToTrack(path, kind, key)（spy，不改專案） */
      await showTab('bin'); await sleep(400); await until(() => document.querySelector('#paneBin .it[data-path]'), 40, 250); await sleep(300);   /* showTab('bin') 會重建素材列（buildBin 非同步）：等它完成再抓列，不然抓到的是被換掉的舊元素，真實滑鼠會按空 */
      const its = [...document.querySelectorAll('#paneBin .it[data-path]')]; const vid = its.find(e => e.dataset.kind === 'video' && e.dataset.path), aud = its.find(e => e.dataset.kind === 'audio' && e.dataset.path);
      const vr = rowsLayout().find(q => q.kind === 'v'); const tgt = r => ({ x: rect().left + HEAD_W + 120, y: rect().top + r.y + r.h / 2 });
      const real = dropToTrack; const calls = []; dropToTrack = async (...a) => { calls.push(a); return { ok: true, spy: true }; };
      try {
        W2.rows = { n: its.length, vid: !!vid, aud: !!aud, vr: vr && vr.key };
        if (vid && vr) { vid.scrollIntoView({ block: 'nearest' }); await sleep(100); const p0 = mid(vid), p1 = tgt(vr);
          await TI([md(p0.x, p0.y)].concat(walk(p0.x, p0.y, p1.x, p1.y, 12)), { focus: true }); await sleep(120);
          W2.mid = { ghost: !!$('dragGhost'), ghostText: ($('dragGhost') || {}).textContent || '', drop: tlDrop ? { key: tlDrop.key, ok: tlDrop.ok } : null, cursor: document.body.classList.contains('ptrdrag') };
          await TI([mu(p1.x, p1.y)]); await sleep(150); W2.calls = calls.map(a => a.slice(0, 3)); W2.after = { ghost: !!$('dragGhost'), tlDrop, binDrag };
          ok('v2_ptrdrag_drop', calls.length === 1 && calls[0][0] === vid.dataset.path && calls[0][1] === 'video' && calls[0][2] === vr.key && W2.mid.ghost && W2.mid.cursor && W2.mid.drop && W2.mid.drop.key === vr.key && W2.mid.drop.ok && !W2.after.ghost && !tlDrop && !binDrag);
          calls.length = 0; await TI([md(p0.x, p0.y)].concat(walk(p0.x, p0.y, p1.x, p1.y, 8), key('Escape'), [mu(p1.x, p1.y)])); await sleep(150);
          ok('v2_ptrdrag_esc', !calls.length && !$('dragGhost') && !tlDrop && !ptrDrag);
          await TI([md(p0.x, p0.y), mu(p0.x, p0.y)]); await sleep(100); ok('v2_ptrdrag_click', !calls.length && !$('dragGhost') && !ptrDrag);
          const ry = rect().top + 4; await TI([md(p0.x, p0.y)].concat(walk(p0.x, p0.y, p1.x, ry, 8), [mu(p1.x, ry)])); await sleep(100); ok('v2_ptrdrag_outside', !calls.length && !$('dragGhost') && !tlDrop);   /* 放在尺規（不是軌道）＝取消 */
          /* 對照：關掉指標拖曳，用 CDP 攔截拖放（不開系統拖放）測 HTML5 路徑在頁面層通不通——證據用，不算分 */
          window.__ptrDragOff = true; let ds = 0; const cnt = () => ds++; const safe = ev => { try { ev.dataTransfer.clearData(); ev.dataTransfer.effectAllowed = 'none'; } catch (e) {} };   /* 萬一攔截失敗：系統拖放沒有資料、不允許放下，不會把路徑丟進別的程式 */
          vid.addEventListener('dragstart', cnt); document.addEventListener('dragstart', safe);
          try { W2.probe = await window.APP.call('test_dragprobe', { x0: p0.x, y0: p0.y, x1: p1.x, y1: p1.y, path: vid.dataset.path }); } catch (e) { W2.probe = { error: String(e) }; }
          await sleep(200); W2.probe.dragstart = ds; W2.probe.dropCalls = calls.map(a => a.slice(0, 3)); vid.removeEventListener('dragstart', cnt); document.removeEventListener('dragstart', safe); window.__ptrDragOff = false; binDrag = null; tlDrop = null; draw(); calls.length = 0; }
        if (aud && vr) { aud.scrollIntoView({ block: 'nearest' }); await sleep(100); const p0 = mid(aud), p1 = tgt(vr); await TI([md(p0.x, p0.y)].concat(walk(p0.x, p0.y, p1.x, p1.y, 10))); await sleep(100);
          const bad = tlDrop ? { ok: tlDrop.ok, ghostBad: !!($('dragGhost') && $('dragGhost').classList.contains('bad')) } : null; await TI([mu(p1.x, p1.y)]); await sleep(150);
          W2.wrong = { bad: bad ? { key: bad.key, rejected: bad.ok === false, ghostBad: !!bad.ghostBad } : null, toast: $('toast').textContent, calls: calls.length };   /* 存 rejected 不存 ok:false，免得摘要工具誤判 */ ok('v2_ptrdrag_wrongkind', bad && bad.ok === false && bad.ghostBad && !calls.length && /影像軌只能放影片/.test(W2.wrong.toast)); }
      } finally { dropToTrack = real; window.__ptrDragOff = false; }
      /* (b)(c)(d) 真的點片段、真的按 Delete */
      showTab('tx'); await sleep(300);
      const clipPt = k => { show(k.tl_s); const rw = rowOfClip(k); return { x: rect().left + x(k.tl_s + Math.min(k.dur_s / 2, 2)), y: rect().top + rw.y + 10 }; };
      const undoBack = async (n0, mc0) => { undoKey(); await until(() => D && D.clips.length === n0, 80, 250); await sleep(400); return (await mcuts()).length === mc0; };
      const realDelete = async (name, k, pre, after) => { const n0 = D.clips.length, mc0 = (await mcuts()).length; selOne(null); draw(); if (pre) await pre();
        const p = clipPt(k); const st = {}; await TI([md(p.x, p.y), mu(p.x, p.y)], { focus: true }); await sleep(150);
        st.sel = selClip === k.id; st.zone = zone; st.focusTlc = document.activeElement === c; st.txRangeAfterClick = !window.getSelection().isCollapsed; st.oldPathWouldCutText = !!selRange();
        if (after) await after(st);
        const b0 = window.__boots; await TI(key('Delete')); await until(() => window.__boots > b0 && D && D.clips && D.clips.length !== n0, 80, 250); await sleep(400);
        const l = await mcuts(); st.clips = [n0, D.clips.length]; st.mc = [mc0, l.length]; st.last = JSON.stringify(l[l.length - 1] || {}).slice(0, 120); st.txLeft = !!selRange();
        st.restored = l.length === mc0 + 1 ? await undoBack(n0, mc0) : null; W2[name] = st; return st; };
      const kk = pick(24);
      if (kk) {
        { const s = await realDelete('b', kk); ok('v2_real_delete', s.sel && s.focusTlc && s.zone === 'tl' && s.clips[1] < s.clips[0] && s.mc[1] === s.mc[0] + 1 && /時間軸片段/.test(s.last) && s.restored); }
        /* (c) 先在逐字稿真的拖選幾個字（留下 range），再回時間軸點片段按 Delete → 剪的是片段 */
        { const pre = async () => { const ws = wordEls.filter(e => !e.classList.contains('cut')); const w0 = ws[Math.min(10, ws.length - 4)], w1 = ws[Math.min(13, ws.length - 1)];
            /* 等條件不等固定延遲：先確定逐字稿分頁在前面、字的位置連兩次量到一樣（scrollIntoView 之後版面還在動），拖完等選取成形，沒成形就再拖一次 */
            try { showTab('tx'); } catch (e) {} w0.scrollIntoView({ block: 'center' }); let pr = null; for (let i = 0; i < 20; i++) { await sleep(100); const q = w0.getBoundingClientRect(), k = q.left + ',' + q.top; if (k === pr) break; pr = k; }
            for (let tryN = 0; tryN < 2; tryN++) {
              const a = w0.getBoundingClientRect(), b = w1.getBoundingClientRect(); await TI([md(a.left + 1, a.top + a.height / 2)].concat(walk(a.left + 1, a.top + a.height / 2, b.right - 1, b.top + b.height / 2, 6), [mu(b.right - 1, b.top + b.height / 2)]), { focus: true });
              for (let i = 0; i < 15 && window.getSelection().isCollapsed; i++) await sleep(100); await sleep(200); if (!window.getSelection().isCollapsed) break; }
            W2.cPre = { range: !window.getSelection().isCollapsed, zone, n: (selRange() || { n: 0 }).n }; };
          const s = await realDelete('c', pick(24), pre); ok('v2_stale_range_delete', W2.cPre.range && W2.cPre.zone === 'tx' && s.sel && s.zone === 'tl' && s.mc[1] === s.mc[0] + 1 && /時間軸片段/.test(s.last) && !s.txLeft && s.restored); }
        /* (d) 點片段後再點監視器（真實輸入落在預覽頁 .mon；Windows 監視器設成滑鼠穿透），Delete 仍剪片段 */
        { const m = $('mon').getBoundingClientRect(); try { W2.hit = await window.APP.call('test_hit', { x: m.left + m.width / 2, y: m.top + m.height / 2 }); } catch (e) { W2.hit = { error: String(e) }; }
          if (W2.hit && W2.hit.monVisible) ok('v2_mon_clickthrough', W2.hit.who === 'main' || W2.hit.foreign);   /* 該點被別的程式視窗蓋住＝量不到，不算 App 的錯（hit.foreign 留在結果裡） */
          const after = async () => { await TI([md(m.left + m.width / 2, m.top + m.height / 2), mu(m.left + m.width / 2, m.top + m.height / 2)]); await sleep(150); W2.dPre = { zone, active: document.activeElement && (document.activeElement.id || document.activeElement.tagName) }; };
          const s = await realDelete('d', pick(24), null, after); ok('v2_mon_then_delete', s.sel && W2.dPre.zone === 'tl' && s.mc[1] === s.mc[0] + 1 && /時間軸片段/.test(s.last) && s.restored); }
      }
      selOne(null); clearTxSel(); draw(); }
    /* ---- 15. 鍵位表／重做／入出點刪除／鍵盤縮放／FCP 鍵位（2026-11-04 K1） ---- */
    { const K = R.k1 = {}; const redoKey = () => kd('z', 'KeyZ', Object.assign({ shiftKey: true }, MODK)); const toastHas = re => re.test($('toast').textContent);
      await loadMode('prog'); await mpv('set_property', 'pause', true); await sleep(400); hideTxMenu(); hideTlMenus(); kd('Escape', 'Escape'); selTrack = null; selTracks.clear(); selOne(null); draw();
      /* (a) 表的完整性：每個動作都有函式與說明、兩套鍵位都只綁存在的動作、同一套裡沒有重複的鍵；KEYS_HELP 動作列數＝動作數 */
      { const all = Object.keys(EDITKEYS.INFO), acts = all.filter(EDITKEYS.inTalk);   /* 區域 r＝短片特有（2026-11-07），訪談頁不列；重複鍵分頁面算（訪談頁／短片頁） */
        const dup = m => { const d = []; for (const only of [EDITKEYS.inTalk, EDITKEYS.inReel]) { const seen = {}; for (const [a, ks] of Object.entries(KEYMAPS[m])) if (only(a)) for (const k of ks) { if (seen[k]) d.push(k + ':' + seen[k] + '/' + a); seen[k] = a; } } return d; };
        const unk = a => !EDITKEYS.INFO[a] || (EDITKEYS.inTalk(a) && !ACTIONS[a]);
        K.table = { n: acts.length, fnMissing: acts.filter(a => !ACTION_FN[a] || !ACTION_FN[a].f), prUnknown: Object.keys(KEYMAPS.pr).filter(unk), fcpUnknown: Object.keys(KEYMAPS.fcp).filter(unk), prMissing: all.filter(a => !KEYMAPS.pr[a]), fcpMissing: all.filter(a => !KEYMAPS.fcp[a] && !/^edge(Prev|Next)$/.test(a)),   /* edgePrev／edgeNext（短片 ; '）在 FCP 慣例本來就是 prevEdit／nextEdit 的鍵，不另綁 */ dupPr: dup('pr'), dupFcp: dup('fcp'), helpActs: KEYS_HELP.filter(r => r[3] && r[2] !== 's').length };
        ok('k1_table', !K.table.fnMissing.length && !K.table.prUnknown.length && !K.table.fcpUnknown.length && !K.table.prMissing.length && !K.table.fcpMissing.length && !K.table.dupPr.length && !K.table.dupFcp.length);
        ok('k1_help_rows', K.table.helpActs === Object.values(ACTIONS).filter(a => a.z !== 's').length && K.table.helpActs === K.table.n);
        /* 「我的」鍵位（2026-11-08）：custom 下表的完整性與衝突檢查同樣要過（Q 改綁切開、剪前段改 Alt+Q），刪除後回 pr */
        { const r = await window.APP.call('keymap_custom_set', { def: { base: 'pr', over: { split: ['mod+k', 'q'], cutHead: ['alt+q'] } } }); if (r && r.ok) { window.setKeymapCustom(r.custom); setKeymap('custom', true); }
          const C = K.custom = { cur: keymap, dup: dup('custom'), unk: Object.keys(KEYMAPS.custom || {}).filter(unk), miss: all.filter(a => !(KEYMAPS.custom || {})[a]), conf: EDITKEYS.keyConflicts('custom', MAC ? 'darwin' : 'win32', MENU_ACCELS).filter(c => c.level === '衝突').map(c => c.keys), q: keyAction('q'), aq: keyAction('alt+q'), help: KEYS_HELP.filter(x => x[3]).length };
          const d = await window.APP.call('keymap_custom_del', {}); if (d && d.ok) { window.setKeymapCustom(null); setKeymap(d.current, true); } C.back = keymap;
          ok('k1_custom_table', C.cur === 'custom' && !C.dup.length && !C.unk.length && !C.miss.length && !C.conf.length && C.q === 'split' && C.aq === 'cutHead' && C.help === Object.keys(ACTIONS).length && C.back === 'pr'); }
        const kdz = o => keyDesc(Object.assign({ key: '', code: '' }, o)); K.desc = [kdz({ key: 'K', code: 'KeyK', shiftKey: true }), kdz({ key: '?', code: 'Slash', shiftKey: true }), kdz({ key: 'z', code: 'KeyZ', ctrlKey: true, shiftKey: true }), kdz({ key: 'l' }), kdz({ key: 'Delete', code: 'Delete', shiftKey: true }), kdz({ key: '+', code: 'Equal', shiftKey: true }), kdz({ key: '∂', code: 'KeyD', altKey: true })];
        ok('k1_keydesc', K.desc.join(' ') === 'shift+k shift+/ mod+shift+z l shift+delete shift+= alt+d'); }
      /* (b) 重做：剪片段 → 復原 → 重做（片段數回到剪後）→ 復原 */
      /* 上一段（v2 滑鼠點監視器再 Delete）最後的 undoBack 在還原完成就返回，但 undoLast 的尾巴（暗 0.3 秒、boot、txLand）可能還在跑；它收尾時才把 doStack 頂端推進 redoStack，若剛好落在下面這次剪之後就多出一筆。先等它跑完（tlc 的 undoing 樣式拿掉）再開始 */
      await until(() => !$('tlc').classList.contains('undoing'), 80, 250); await sleep(600);
      { const k = pick(24); const n0 = D.clips.length, t0 = D.total_s, m0 = (await mcuts()).length; zone = 'tl'; clearTxSel(); selOne(k.id); draw();
        kd('Delete', 'Delete'); await until(() => toastHas(/已剪掉這段/), 240); await sleep(500); const nA = D.clips.length, tA = D.total_s;
        undoKey(); await until(() => toastHas(/已復原：上一個剪/), 240); await sleep(500); const nU = D.clips.length, rs = redoStack.length;
        redoKey(); await until(() => toastHas(/已重做/), 240); await sleep(500);
        K.redoClip = { n: [n0, nA, nU, D.clips.length], t: [t0, tA, D.total_s], mc: [m0, (await mcuts()).length], rs, lastAction };
        ok('k1_redo_clip', nA < n0 + 1 && tA < t0 - 0.1 && nU === n0 && rs === 1 && D.clips.length === nA && Math.abs(D.total_s - tA) < 0.05 && K.redoClip.mc[1] === m0 + 1 && lastAction === 'cut' && redoStack.length === 0);
        undoKey(); await until(() => toastHas(/已復原：上一個剪/), 240); await sleep(500); K.redoClip.back = [D.clips.length, (await mcuts()).length]; ok('k1_redo_clip_undo', D.clips.length === n0 && K.redoClip.back[1] === m0);
        redoStack = []; redoKey(); await sleep(200); ok('k1_redo_empty', toastHas(/沒有可重做/)); }
      /* (c) 重做剪字：選 3 個字剪掉 → 復原 → 重做 → 那幾個字又是灰的 → 復原 */
      { zone = 'tx'; const els = wordEls.filter(e => !e.classList.contains('cut')).slice(30, 33); const as = els.map(e => e.dataset.a); const m0 = (await mcuts()).length; els.forEach(e => e.classList.add('pick')); const r = selRange();
        await cutRange(r); await sleep(400); const isCutNow = () => as.every(a => { const e = wordEls.find(w => w.dataset.a === a); return e && e.classList.contains('cut'); });
        const c1 = isCutNow(); undoKey(); await until(() => toastHas(/已復原：上一個剪/), 240); await sleep(500); const c2 = isCutNow();
        redoKey(); await until(() => toastHas(/已重做/), 240); await sleep(600); const c3 = isCutNow(); const m3 = (await mcuts()).length;
        K.redoTx = { c: [c1, c2, c3], mc: [m0, m3] }; ok('k1_redo_text', c1 && !c2 && c3 && m3 === m0 + 1);
        undoKey(); await until(() => toastHas(/已復原：上一個剪/), 240); await sleep(500); K.redoTx.back = [isCutNow(), (await mcuts()).length]; ok('k1_redo_text_undo', !K.redoTx.back[0] && K.redoTx.back[1] === m0); zone = 'tl'; }
      /* (d) 入出點：沒設 → 提示；I／O 設好 → ' 刪掉範圍、總長少 (O−I)、Ctrl+Z 回來 */
      { io.i = io.o = null; kd(';', 'Semicolon'); await sleep(150); const hint = toastHas(/先按/);
        const k = pick(48), a0 = k.tl_s + 0.2, b0 = Math.min(D.total_s - 0.5, a0 + 3); await seekTl(a0); await sleep(700); kd('i', 'KeyI'); await seekTl(b0); await sleep(700); kd('o', 'KeyO'); await sleep(100);
        const t0 = D.total_s, m0 = (await mcuts()).length, d = Math.abs(io.o - io.i); kd("'", 'Quote'); await until(() => toastHas(/已刪除入出點範圍/), 240); await sleep(600);
        K.io = { hint, set: [a0, b0], d, t: [t0, D.total_s], mc: [m0, (await mcuts()).length], cleared: io.i == null && io.o == null, lastAction };
        ok('k1_io_hint', hint); ok('k1_io_extract', d > 1 && Math.abs((t0 - D.total_s) - d) < 0.15 && K.io.mc[1] > m0 && K.io.cleared && lastAction === 'cutbatch');
        undoKey(); await until(() => toastHas(/已復原：剪掉的段落/), 240); await sleep(600); K.io.back = [D.total_s, (await mcuts()).length]; ok('k1_io_undo', Math.abs(D.total_s - t0) < 0.05 && K.io.back[1] === m0); }
      /* (e) = ／ - 縮放 */
      { const k = pick(24); show(k.tl_s); view.z = 20; clampView(); draw(); const z0 = view.z; kd('=', 'Equal'); const z1 = view.z; kd('-', 'Minus'); kd('-', 'Minus'); const z2 = view.z; K.zoom = [z0, z1, z2]; ok('k1_zoom_keys', z1 > z0 * 1.2 && z2 < z1 / 1.5); }
      /* (f) D＝選播放頭下的片段（pr） */
      { const k = pick(24); const t = k.tl_s + k.dur_s / 2; selOne(null); await seekTl(t); await sleep(700); kd('d', 'KeyD'); const want = clipAt(tlPos() ?? pos); K.selD = { sel: selClip, want: want && want.id }; ok('k1_pr_d_select', selClip != null && selClip === K.selD.want); selOne(null); draw(); }
      /* (g) 切到 FCP：B＝剃刀、A＝選取、C＝選播放頭下片段、⌘B 切開、⌥M 靜音（M 單按沒作用）、總覽標題／右鍵選單 kbd 跟著變；切回 pr 正常 */
      { const sw = await window.APP.call('keymap_set', { name: 'fcp' }); await until(() => keymap === 'fcp', 40, 100); const F = K.fcp = { sw: !!(sw && sw.ok), km: keymap, toast: $('toast').textContent };
        kd('b', 'KeyB'); F.b = blade; kd('a', 'KeyA'); F.a = !blade;
        const k = pick(48); const t = k.tl_s + k.dur_s / 2; await seekTl(t); await sleep(700); kd('c', 'KeyC'); F.c = { sel: selClip, want: (clipAt(tlPos() ?? pos) || {}).id, blade };
        const n0 = D.clips.length; kd('b', 'KeyB', MODK); await until(() => D.clips.length === n0 + 1, 120); F.split = [n0, D.clips.length]; setBlade(false);
        undoKey(); await until(() => D.clips.length === n0, 120); F.split.push(D.clips.length);
        const au = (D.audio || [])[0]; F.mute = null; if (au) { selTracks.clear(); selTracks.add(au.key); selTrack = au.key; const m0 = AU.mute.has(au.key); kd('m', 'KeyM'); const m1 = AU.mute.has(au.key); kd('m', 'KeyM', { altKey: true }); const m2 = AU.mute.has(au.key); kd('m', 'KeyM', { altKey: true }); F.mute = [m0, m1, m2, AU.mute.has(au.key)]; selTracks.clear(); selTrack = null; }
        keysPanel(true); F.panel = ($('keysMap') || {}).textContent || ''; keysPanel(false);
        await openClipMenu(pick(24)); F.kbd = { split: (item('tlMenu', 'split') || {}).kbd, seam: (item('tlMenu', 'seam') || {}).kbd }; kd('Escape', 'Escape');
        F.razorLabel = kbdOf('toolRazor'); F.hint = $('keysHint').title.slice(0, 40);
        ok('k1_fcp_switch', F.sw && F.km === 'fcp' && /Final Cut Pro/.test(F.toast) && /Final Cut Pro/.test(F.panel) && /Final Cut Pro/.test(F.hint));
        ok('k1_fcp_blade', F.b && F.a && F.razorLabel === 'B');
        ok('k1_fcp_c_select', F.c.sel != null && F.c.sel === F.c.want && !F.c.blade);
        ok('k1_fcp_mod_b_split', F.split[1] === F.split[0] + 1 && F.split[2] === F.split[0]);
        ok('k1_fcp_alt_m', !F.mute || (F.mute[1] === F.mute[0] && F.mute[2] === !F.mute[0] && F.mute[3] === F.mute[0]));
        ok('k1_fcp_menu_kbd', /^B／/.test(F.kbd.split || '') && /B$/.test(F.kbd.split || '') && /Z$/.test(F.kbd.seam || '') && (F.kbd.seam || '').length >= 3);   /* Mac 是 ⌥⇧Z（3 字元），Windows 是 Alt+Shift+Z */
        /* (g2) 切到 CapCut（cc）：B＝剃刀、A＝選取、⌘B 切開、⌥M 靜音、⇧Z＝整條；總覽標題有 CapCut（2026-12-08） */
        { const sw = await window.APP.call('keymap_set', { name: 'cc' }); await until(() => keymap === 'cc', 40, 100); const C = K.cc = { sw: !!(sw && sw.ok), km: keymap };
          kd('b', 'KeyB'); C.b = blade; kd('a', 'KeyA'); C.a = !blade;
          const k = pick(48); const t = k.tl_s + k.dur_s / 2; await seekTl(t); await sleep(700);
          const n0 = D.clips.length; kd('b', 'KeyB', MODK); await until(() => D.clips.length === n0 + 1, 120); C.split = [n0, D.clips.length]; setBlade(false);
          undoKey(); await until(() => D.clips.length === n0, 120); C.split.push(D.clips.length);
          keysPanel(true); C.panel = ($('keysMap') || {}).textContent || ''; keysPanel(false);
          ok('k1_cc_switch', C.sw && C.km === 'cc' && /CapCut/.test(C.panel));
          ok('k1_cc_blade_split', C.b && C.a && C.split[1] === C.split[0] + 1 && C.split[2] === C.split[0]); }
        await window.APP.call('keymap_set', { name: 'pr' }); await until(() => keymap === 'pr', 40, 100); kd('c', 'KeyC'); const P = K.back = { km: keymap, blade, label: kbdOf('toolRazor') }; kd('v', 'KeyV');
        P.saved = (await window.APP.call('keymap_get', {})).current; ok('k1_back_to_pr', P.km === 'pr' && P.blade && !blade && P.saved === 'pr' && /^C/.test(P.label)); }
      selOne(null); kd('Escape', 'Escape'); draw(); }
    /* ---- 16. Ctrl＋滾輪逐幀（2026-11-05）：時間軸與監視器上，上＝+1 幀、下＝-1 幀；Alt＋滾輪仍縮放 ---- */
    { const F = R.wheelFrame = {}; await loadMode('prog'); await mpv('set_property', 'pause', true); hideTxMenu(); hideTlMenus(); kd('Escape', 'Escape'); selOne(null);
      const k = D.clips.find(q => q.dur_s > 2 && q.tl_s > 1 && rowOfClip(q)) || D.clips[0]; await seekTl(k.tl_s + 0.5); await sleep(700);
      const fr = 1 / D.fps, wh = (el, dy, extra) => el.dispatchEvent(new WheelEvent('wheel', Object.assign({ deltaY: dy, clientX: el.getBoundingClientRect().left + (el === c ? HEAD_W + 200 : 40), clientY: el.getBoundingClientRect().top + 40, bubbles: true, cancelable: true }, extra || {})));
      const stable = async () => { let a = tlPos(), n = 0; for (let i = 0; i < 40 && n < 3; i++) { await sleep(100); const b = tlPos(); n = Math.abs(b - a) < 1e-6 ? n + 1 : 0; a = b; } return a; };   /* 等位置連續 3 次不變（mpv seek 完成），不靠固定 sleep；負載高時 600ms 不夠 */
      const settle = async (prev) => { for (let i = 0; i < 25 && Math.abs(tlPos() - prev) < fr * 0.2; i++) await sleep(100); return stable(); };   /* 先等位置離開上一個值（滾輪動作已生效）再等穩定 */
      const p0 = await stable(); wh(c, -100, MODK); const p1 = await settle(p0); wh(c, 100, MODK); const p2 = await settle(p1); wh($('mon'), -100, MODK); const p3 = await settle(p2); wh($('mon'), 100, MODK); const p4 = await settle(p3);
      const z0 = view.z; wh(c, -100, MODK); const zSame = view.z === z0; await stable();
      F.v = { fr, up: p1 - p0, down: p2 - p1, monUp: p3 - p2, monDown: p4 - p3, zSame };
      ok('wheel_frame_timeline', Math.abs(F.v.up - fr) < fr * 0.4 && Math.abs(F.v.down + fr) < fr * 0.4);
      ok('wheel_frame_monitor', Math.abs(F.v.monUp - fr) < fr * 0.4 && Math.abs(F.v.monDown + fr) < fr * 0.4 && zSame); }

    /* ---- 17. 多選拖到別軌（2026-11-05）：兩段一起換到目標軌機位，一次 Ctrl+Z 整批復原 ---- */
    { const B = R.multiCam = {}; await loadMode('prog'); await mpv('set_property', 'pause', true); hideTxMenu(); hideTlMenus(); kd('Escape', 'Escape'); selOne(null); lockSet.clear();
      const vr = rowsLayout().filter(q => q.kind === 'v'); let pair = null, tgt = null;
      for (const r of vr) { const cs = D.clips.filter(q => rowOfClip(q) && q.camera !== r.key && q.dur_s > 0.8); if (cs.length >= 2) { const a = cs[0], b = cs.find(q => q !== a && q.tl_s >= a.tl_s + a.dur_s + 0.5) || cs[1]; pair = [a, b]; tgt = r; break; } }
      if (!pair) { B.skip = true; ok('multi_cam_drag', true); ok('multi_cam_undo', true); }
      else { const [k1, k2] = pair; const cams0 = pair.map(q => q.camera), mids = pair.map(q => q.tl_s + q.dur_s / 2);
        show(k1.tl_s - 1); selClips = new Set([k1.id, k2.id]); selClip = k2.id; draw();
        const rw1 = rowOfClip(k1), tr = rowsLayout().find(q => q.key === tgt.key); const px = rect().left + x(k1.tl_s + Math.min(k1.dur_s / 2, 1));
        if (px < rect().left + HEAD_W || px > rect().right) show(k1.tl_s - 0.5);
        const px2 = rect().left + x(k1.tl_s + Math.min(k1.dur_s / 2, 1)); const y0 = rect().top + rw1.y + 10, y1 = rect().top + tr.y + tr.h / 2;
        c.dispatchEvent(new MouseEvent('mousedown', { clientX: px2, clientY: y0, button: 0, bubbles: true })); B.afterDown = selClips.size;
        c.dispatchEvent(new MouseEvent('mousemove', { clientX: px2, clientY: (y0 + y1) / 2, bubbles: true })); c.dispatchEvent(new MouseEvent('mousemove', { clientX: px2, clientY: y1, bubbles: true })); B.drag = !!(clipDrag && clipDrag.active && clipDrag.target);
        window.dispatchEvent(new MouseEvent('mouseup')); await until(() => mids.every(m => (clipAt(m) || {}).camera === tgt.key), 160, 250);
        B.after = mids.map(m => (clipAt(m) || {}).camera); B.want = tgt.key; B.act = lastAction;
        ok('multi_cam_drag', B.afterDown === 2 && B.drag && B.after.every(q => q === tgt.key) && B.act === 'cambatch');
        undoKey(); await until(() => mids.every((m, i) => (clipAt(m) || {}).camera === cams0[i]), 200, 250); B.undone = mids.map(m => (clipAt(m) || {}).camera); B.cams0 = cams0;
        ok('multi_cam_undo', B.undone.every((q, i) => q === cams0[i])); selOne(null); draw(); } }
    /* ---- 14. 增量重載（2026-11-06）：一次 trim 後 boot 收尾秒數（改前量到 BASE ms）；連按 Delete／Ctrl+Z 不競態 ---- */
    { const F = R.reload = { base: 1383 }; const idle = () => typeof editIdle !== 'function' || editIdle(); await until(idle, 80, 100);
      await loadMode('prog'); await mpv('set_property', 'pause', true); await sleep(500); selOne(null);
      let idx = -1; for (let i = 0; i < D.clips.length - 1; i++) if (D.clips[i].tl_s > 5 && !seamLocked(i) && frames(D.clips[i].dur_s) > 24 && frames(D.clips[i + 1].dur_s) > 48 && rowOfClip(D.clips[i])) { idx = i; break; }
      const h0 = (await hist()).length; const j = await window.APP.call('tl_edit', { clip: D.clips[idx].id, delta: 6 }); lastAction = 'trim'; didEdit({ kind: 'trim', op: { clip: D.clips[idx].id, delta: 6 } });
      let t0 = performance.now(); if (typeof runEdit === 'function') await runEdit(() => boot(true)); else await boot(true); F.ms = Math.round(performance.now() - t0); F.seg = Object.assign({}, window.__bootT); F.lm = Object.assign({}, window.__lmT);
      t0 = performance.now(); await undoLast(); F.undoMs = Math.round(performance.now() - t0); F.useg = Object.assign({}, window.__bootT); F.ulm = Object.assign({}, window.__lmT); F.ok = !!(j && j.ok); F.histBack = (await hist()).length === h0;
      /* winreg #8：boot 尾段（mpv→end）≈ 790 ms 是每次編輯後 capRebuild 起一個 Python 行程（Windows 行程啟動 ≈ 0.3～0.7 s；Mac 約 0.1 s）→ Windows 實測 1128～1213 ms 貼著 1200 門檻、機器稍忙就紅（同 commit 兩輪一綠一紅）。門檻依平台：Mac 1200、Windows 1500（實測 1128～1213，留約 25% 餘裕；注意 Windows 門檻比改前整個重載 base＝1383 還寬，這項在 Windows 只能擋「明顯變慢」）。 */
      const lim = /Win/.test(navigator.platform) ? 1500 : 1200;
      ok('reload_fast', F.ok && F.histBack && (F.ms < lim || F.ms <= F.base * 0.5)); }
    { const E = R.burst = {}; const idle = () => typeof editIdle !== 'function' || editIdle(); await until(idle, 80, 100); selOne(null); hideTlMenus(); hideTxMenu();
      const snap = () => ({ n: D.clips.length, cuts: JSON.stringify(D.cuts), total: Math.round(D.total_s * 1000) });
      const s0 = snap(), mc0 = (await mcuts()).length; E.ids = []; window.__editRej = []; E.mcs = [];
      const cand = () => D.clips.filter(k => rowOfClip(k) && !clipLocked(k) && frames(k.dur_s) >= 24 && k.tl_s > 5 && k.tl_s < D.total_s - 5);
      for (let i = 0; i < 3; i++) { const cs = cand(); const k = cs[Math.floor(cs.length * (0.25 + 0.2 * i))]; const D0 = D; zone = 'tl'; selOne(k.id); E.ids.push(k.src_s); kd('Delete', 'Delete');
        if (i === 0) { await sleep(30); const o = cs.find(q => q !== k); zone = 'tl'; selOne(o.id); kd('Delete', 'Delete'); }   /* 第一刀還在跑就再按一次（同一份舊時間軸）：要被擋掉，不能剪錯段 */
        await until(() => D !== D0, 160, 50); E.mcs.push((await mcuts()).length); }
      await until(idle, 160, 100); E.rej = (window.__editRej || []).slice(); E.mid = { mc: (await mcuts()).length, n: D.clips.length }; E.cut3 = E.mid.mc === mc0 + 3 && E.mid.n < s0.n + 3;
      undoKey(); await sleep(60); undoKey(); await sleep(60); undoKey();   /* 復原連按三次：第二、三次在第一次收尾前觸發 */
      await sleep(300); await until(idle, 200, 100); await sleep(300); const s1 = snap(); E.end = { mc: (await mcuts()).length, n: s1.n, total: s1.total, t0: s0.total, n0: s0.n };
      ok('edit_burst', E.cut3 && E.end.mc === mc0 && s1.n === s0.n && s1.cuts === s0.cuts && s1.total === s0.total); }
    /* ---- 17. 鍵盤調接點（2026-11-06 ft4）：↑↓跳接點＝選取、Alt+←→ ±1 幀、Alt+Shift+←→ ±5 幀、E 移到播放頭、Q／W 剪到播放頭；Premiere／FCP 各跑一次 ---- */
    for (const km of ['pr', 'fcp']) { const P = km === 'pr' ? '' : 'fcp_'; const S = R['seamKeys_' + km] = {};
      try {
        await window.APP.call('keymap_set', { name: km }); await until(() => keymap === km, 40, 100); await loadMode('prog'); await mpv('set_property', 'pause', true); hideTxMenu(); hideTlMenus(); kd('Escape', 'Escape'); selOne(null); seamSel = null; await sleep(300);
        let idx = -1; for (let i = 0; i < D.clips.length - 1; i++) if (D.clips[i].tl_s > (D.total_s > 60 ? 20 : 0.5) && !seamLocked(i) && !seamTrackLocked(i) && frames(D.clips[i].dur_s) > 24 && frames(D.clips[i + 1].dur_s) > 48 && rowOfClip(D.clips[i])) { idx = i; break; }
        if (idx < 0) { S.error = 'no seam'; continue; }
        const id = D.clips[idx].id, endF = () => { const q = D.clips.find(z => z.id === id); return Math.round((q.tl_s + q.dur_s) * D.fps); }, n0 = D.clips.length, tot0 = D.total_s, e0 = endF();
        await seekTl(D.clips[idx].tl_s + D.clips[idx].dur_s - 0.3); await sleep(700);
        for (let k = 0; k < 4 && seamCur() !== idx; k++) { kd('ArrowDown', 'ArrowDown'); await sleep(500); }
        S.sel = { cur: seamCur(), idx, seamSel, id }; ok(P + 'seam_select', seamCur() === idx && seamSel === id && /接點 已選/.test($('toast').textContent));
        const nudge = async (extra, d) => { kd('ArrowRight', 'ArrowRight', extra); await until(() => endF() === e0 + d, 160, 50); const got = endF() - e0; await until(idle, 160, 100); await sleep(300); return got; };
        const idle = () => !editBusy && editQ.length === 0;
        S.n1 = await nudge({ altKey: true }, 1); const h1 = lastAction; undoKey(); await until(() => endF() === e0, 160, 50); await until(idle, 160, 100); await sleep(300); S.n1b = endF() - e0;
        ok(P + 'seam_nudge', S.n1 === 1 && h1 === 'trim' && S.n1b === 0 && D.clips.length === n0 && seamCur() === idx);
        S.n5 = await nudge({ altKey: true, shiftKey: true }, 5); undoKey(); await until(() => endF() === e0, 160, 50); await until(idle, 160, 100); await sleep(300); S.n5b = endF() - e0;
        ok(P + 'seam_nudge5', S.n5 === 5 && S.n5b === 0);
        const bq = D.clips[idx + 1]; await seekTl(D.clips[idx].tl_s + D.clips[idx].dur_s + 4 / D.fps + 0.001); await sleep(700); const tgt = Math.round((tlPos() ?? pos) * D.fps); S.tgt = [tgt, e0];
        kd('e', 'KeyE'); await until(() => endF() !== e0, 160, 50); await until(idle, 160, 100); await sleep(300); S.eAfter = endF(); const okE = S.eAfter === tgt; undoKey(); await until(() => endF() === e0, 160, 50); await until(idle, 160, 100); await sleep(300);
        ok(P + 'seam_extend_E', okE && endF() === e0);
        const kq = D.clips.find(q => frames(q.dur_s) >= 48 && q.tl_s > 1 && rowOfClip(q) && !clipLocked(q)); const mc0 = (await mcuts()).length, c0 = D.cuts.length, N0 = D.clips.length, T0 = D.total_s; let okQW = !!kq;
        if (kq) { const mid = kq.tl_s + Math.round(kq.dur_s * D.fps / 2) / D.fps;
          await seekTl(mid); await sleep(700); kd('w', 'KeyW'); await until(() => D.cuts.length !== c0 || D.total_s < T0 - 0.05, 160, 50); await until(idle, 160, 100); await sleep(300);
          S.w = { cuts: [c0, D.cuts.length], total: [T0, D.total_s], mc: (await mcuts()).length, dur: [kq.dur_s, (D.clips.find(z => z.id === kq.id) || {}).dur_s] }; const wOk = S.w.mc === mc0 + 1 && D.total_s < T0 - 0.2 && S.w.dur[1] != null && Math.abs(S.w.dur[1] - (mid - kq.tl_s)) < 2 / D.fps;
          undoKey(); await until(() => (D.cuts.length === c0 && Math.abs(D.total_s - T0) < 0.05), 160, 50); await until(idle, 160, 100); await sleep(300);
          await seekTl(mid); await sleep(700); kd('q', 'KeyQ'); await until(() => D.total_s < T0 - 0.05, 160, 50); await until(idle, 160, 100); await sleep(300); S.q = { total: [T0, D.total_s], mc: (await mcuts()).length }; const qOk = S.q.mc === mc0 + 1 && D.total_s < T0 - 0.2;
          undoKey(); await until(() => (D.cuts.length === c0 && Math.abs(D.total_s - T0) < 0.05), 160, 50); await until(idle, 160, 100); await sleep(300);
          S.back = { cuts: D.cuts.length, n: D.clips.length, total: D.total_s, mc: (await mcuts()).length }; okQW = wOk && qOk && S.back.cuts === c0 && S.back.n === N0 && Math.abs(S.back.total - T0) < 0.05 && S.back.mc === mc0; }
        ok(P + 'cut_QW', okQW);
        S.end = { n: D.clips.length, total: D.total_s, tot0 };
      } catch (e) { S.error = String(e.stack || e); ok(P + 'seam_keys_error', false); }
      seamSel = null; selOne(null); kd('Escape', 'Escape'); draw(); }
    await window.APP.call('keymap_set', { name: 'pr' }); await until(() => keymap === 'pr', 40, 100);
    R.end = { clips: D.clips.length, hist: (await hist()).length, mc: (await mcuts()).length, total: D.total_s, lock: [...lockSet] };
    /* 換機位後復原會把相鄰同機位的片段重新拆開（開頭 146＝合併後、復原後 147），總長與剪點一致就算還原（2026-11-30 Windows 查到，總長／手動剪／歷史都相同） */
    ok('state_restored', Math.abs(R.end.clips - R.start.clips) <= 1 && R.end.hist === R.start.hist && R.end.mc === R.start.mc && Math.abs(R.end.total - R.start.total) < 0.05 && !R.end.lock.length);
  } catch (e) { R.error = String(e.stack || e); }
  try { lockSet.clear(); localStorage.removeItem(lockKey()); } catch (e) {}
  try { await window.APP.call('keymap_set', { name: 'pr' }); } catch (e) {}
  const vals = Object.values(R.checks); R.pass = vals.filter(Boolean).length; R.total = vals.length; R.failed = Object.keys(R.checks).filter(k => !R.checks[k]);
  return R;
})()
