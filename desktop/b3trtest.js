// 短片字幕翻譯 Electron 驗證（B3）：EDITDESK_HOME=<暫存> EDITDESK_PROJECT=<小安夾具複本，story 加英文 captions_auto> EDITDESK_LAYOUT=reel EDITDESK_REELTEST=quit EDITDESK_REELTEST_JS=desktop/b3trtest.js EDITDESK_TEST_CHAT_CLI=desktop/fixtures/fake_claude.js
(async () => {
  const R = { b3: {} }, T = R.b3, sleep = ms => new Promise(r => setTimeout(r, ms));
  const until = async (fn, n = 80, ms = 150) => { for (let i = 0; i < n; i++) { if (await fn()) return true; await sleep(ms); } return !!(await fn()); };
  try {
    await until(() => window.REEL && window.REEL.store.data && window.REEL_CAPTR, 120, 250); await sleep(3000);
    const st = window.REEL.store, C = () => (st.settings().captions || {});
    const btn = document.getElementById('capShow'); T.btn = !!btn;
    const r0 = btn.getBoundingClientRect(); T.btnRect = [r0.left, r0.top, r0.width, r0.height];
    // 1 右鍵 → 選單
    btn.dispatchEvent(new MouseEvent('contextmenu', { clientX: r0.left + 5, clientY: r0.top + 5, button: 2, bubbles: true, cancelable: true }));
    await until(() => { const m = document.getElementById('capTrMenu'); return m && !m.hidden && m.querySelector('[data-act="cap.tr"]'); }, 40, 100);
    const m = document.getElementById('capTrMenu'), it = m && m.querySelector('[data-act="cap.tr"]');
    T.menu = { has: !!it, enabled: !!it && !it.disabled, checked: !!it && it.getAttribute('aria-checked') === 'true', label: it && it.textContent, head: m && m.querySelector('.mh') && m.querySelector('.mh').textContent, title: it && it.title };
    T.menuRect = m.getBoundingClientRect().toJSON();
    // 2 開（走選單項目）
    it.click(); await until(() => C().tr === true, 100, 200); await sleep(800);
    T.on = { tr: C().tr, capTr: st.capTr && { total: st.capTr.total, done: st.capTr.done, keys: Object.keys(st.capTr.map) }, toast: (document.getElementById('rToast') || {}).textContent };
    // 3 監視器目前字幕（播放頭移到第一段）
    const mon = window.ReelMonitor; T.monApi = !!(mon && mon._capNow);
    await window.APP.call('mpv', { cmd: ['set_property', 'pause', 'yes'] }).catch(() => {});
    mon.seek((st.layoutOf ? st.layoutOf(st.story)[0].t : 0) + 0.4); await sleep(1500);
    const nowIt = () => { try { const c = mon._capNow(true); return c ? c.items.map(x => x.text) : null; } catch (e) { return 'ERR ' + e; } };
    await until(() => nowIt() && nowIt().length, 30, 200);
    T.on.items = nowIt();
    // 4 關 → 原文；Ctrl+Z 退回
    await window.REEL_CAPTR.toggle(false); await sleep(600); T.off = { tr: C().tr, items: nowIt() };
    st.undo(); await until(() => C().tr === true, 60, 150); await sleep(600); T.undo = { tr: C().tr, items: nowIt() };
    T.ok = !!(T.menu.has && T.menu.enabled && T.on.tr && T.on.capTr && T.on.capTr.done === 1 && T.on.capTr.total === 2 && Array.isArray(T.on.items) && T.on.items.join('').includes('【譯】') && !T.off.tr && String(T.off.items).includes('Hello') && T.undo.tr);
  } catch (e) { T.error = String(e && e.stack || e); }
  return R;
})()
