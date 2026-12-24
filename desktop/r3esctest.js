// R3 字幕翻譯選單 Esc 驗證：EDITDESK_REELTEST=quit EDITDESK_REELTEST_JS=desktop/r3esctest.js EDITDESK_LAYOUT=reel（小安夾具複本）
// 重現：右鍵字幕鈕開選單時，選單內容要等 cap_tr status 回來才畫；這段時間按 Esc 沒有任何東西接，之後選單才跳出來＝Esc 沒關。
(async () => {
  const R = { r3esc: {} }, T = R.r3esc, sleep = ms => new Promise(r => setTimeout(r, ms));
  const until = async (fn, n = 80, ms = 150) => { for (let i = 0; i < n; i++) { if (await fn()) return true; await sleep(ms); } return !!(await fn()); };
  const esc = () => document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
  const menu = () => document.getElementById('capTrMenu'), vis = () => { const m = menu(); return !!m && !m.hidden && m.getClientRects().length > 0; };
  try {
    await until(() => window.REEL && window.REEL.store.data && window.REEL_CAPTR, 120, 250); await sleep(2500);
    const btn = document.getElementById('capShow'); T.btn = !!btn; const r0 = btn.getBoundingClientRect();
    const rc = () => btn.dispatchEvent(new MouseEvent('contextmenu', { clientX: r0.left + 5, clientY: r0.top + 5, button: 2, bubbles: true, cancelable: true }));
    // A 右鍵後立刻 Esc（選單還在等狀態）→ 等 2 秒仍不該出現
    rc(); esc(); await sleep(2000); T.A = { visible: vis() };
    // B 等選單出來再 Esc → 關
    rc(); T.B = { opened: await until(vis, 60, 100) }; esc(); await sleep(300); T.B.closed = !vis();
    // C 連開兩次再 Esc → 關（不能留下沒人管的舊監聽）
    rc(); await until(vis, 60, 100); rc(); await sleep(800); esc(); await sleep(300); T.C = { closed: !vis() };
    // D 點空白也關
    rc(); await until(vis, 60, 100); document.body.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, clientX: 3, clientY: 3 })); await sleep(300); T.D = { closed: !vis() };
    T.ok = !T.A.visible && T.B.opened && T.B.closed && T.C.closed && T.D.closed;
  } catch (e) { T.error = String(e && e.stack || e); T.ok = false; }
  return R;
})()
