// F7 Artlist 試點 Electron 實測（EDITDESK_REELTEST=1 EDITDESK_REELTEST_JS=desktop/arttest.js EDITDESK_LAYOUT=reel）。
// 前提（由外層腳本準備）：HOME/settings.json 預設 artlist.watch＝true、dir＝假下載資料夾（EDITDESK_ART_DL）；專案資料夾有 artlist_pending.json；
// 外層在 App 開始盯資料夾（app.log 出現「artlist watch」）後，先寫 .crdownload 暫存檔、再改名成 new.wav（模擬瀏覽器下載）。
// 檢查：①面板 Artlist 列 4 鈕與狀態 ②自動加入（音樂軌多一條、帶授權資訊、pending 用過刪除）③暫存檔不被收 ④屬性面板「授權」格可看可改、存檔 ⑤從下載加入（take）⑥MCP 開關寫進 mcp_allow.json／允許工具／系統提示，Codex 系統提示有說明 ⑦文字沒寫死（鈕都有 title＋aria-label）。
(async () => {
  const R = { ok: false, t0: Date.now(), steps: [] }; window.__reelR = R; const sleep = ms => new Promise(r => setTimeout(r, ms));
  const until = async (fn, ms = 6000) => { const t = Date.now(); while (Date.now() - t < ms) { try { const v = fn(); if (v) return v; } catch (e) {} await sleep(50); } return null; };
  const $ = id => document.getElementById(id), qa = s => [...document.querySelectorAll(s)];
  try {
    const S = await until(() => window.REEL && window.REEL.store && window.REEL.store.data && window.REEL.store, 30000); if (!S) { R.error = 'store 沒載入'; return R; }
    const call = (c, a) => window.APP.call(c, a);
    { const f = await call('feat_get'); if (!f || !f.artlist) { R.error = 'Artlist 還沒開放（desktop/expflags.js UNRELEASED）：跑這支要加環境變數 EDITDESK_UNRELEASED=artlist'; return R; } }   // eqsel 第三部分
    const n0 = (S.data.music || []).length; R.n0 = n0;
    window.REEL.setDrawer('music', true); await sleep(1200);
    const P = R.panel = {}; const btns = qa('#rDrMusic [data-art]'); P.keys = btns.map(b => b.dataset.art).join(',');
    P.labeled = btns.length === 4 && btns.every(b => b.title && b.getAttribute('aria-label') && b.querySelector('svg'));
    const st0 = await call('artlist', { op: 'state' }); P.watching = st0.watching; P.watch = st0.watch; P.pendingTitle = st0.pending && st0.pending.title;
    P.watchPressed = (qa('#rDrMusic [data-art="watch"]')[0] || {}).getAttribute && qa('#rDrMusic [data-art="watch"]')[0].getAttribute('aria-pressed');
    P.ok = P.keys === 'mcp,watch,from,dir' && P.labeled && P.watching && P.watch && P.pendingTitle === 'Test Song' && P.watchPressed === 'true';
    // ②③ 自動加入：外層寫 .crdownload → 改名 new.wav
    const got = await until(() => (S.data.music || []).length > n0, 90000); const A = R.auto = { got: !!got, n: (S.data.music || []).length };
    if (got) { const m = S.data.music[S.data.music.length - 1]; A.file = String(m.file).replace(/^.*[\/\\]/, ''); A.lic = m.lic; A.inLib = /[\/\\]sounds[\/\\]music[\/\\]/.test(String(m.file)); }
    A.ok = !!got && A.n === n0 + 1 && A.file === 'new.wav' && A.inLib && A.lic && A.lic.title === 'Test Song' && A.lic.artist === 'Tester' && A.lic.code === 'AL-123' && /artlist\.io/.test(A.lic.url || '');
    await sleep(2500); const st1 = await call('artlist', { op: 'state' }); A.pendingGone = !st1.pending; A.noPartial = (S.data.music || []).length === n0 + 1; A.ok = A.ok && A.pendingGone && A.noPartial;
    // ④ 屬性面板授權格
    const mid = S.data.music[S.data.music.length - 1].id; S.select('music', mid); await sleep(600);
    const I = R.insp = {}; const tile = qa('[data-tile="info"]')[0]; I.tile = !!tile; I.tv = tile && (tile.querySelector('[data-tv]') || {}).textContent;
    if (tile) { tile.click(); await sleep(400); const f = k => qa('[data-k="m-lic-' + k + '"]')[0]; I.title = f('title') && f('title').value; I.code = f('code') && f('code').value;
      const c = f('code'); c.value = 'AL-999'; c.dispatchEvent(new Event('change', { bubbles: true })); await sleep(600); I.stored = (S.data.music.find(x => x.id === mid) || {}).lic; }
    I.ok = !!tile && I.title === 'Test Song' && I.code === 'AL-123' && I.stored && I.stored.code === 'AL-999' && I.stored.title === 'Test Song';
    // ⑤ 從下載加入（take）：old.wav 是監看開始前就在的（不會被自動收）
    const dl = st0.dirNow; const T = R.take = {}; const oldOk = (S.data.music || []).length; const r = await call('artlist', { op: 'take', file: dl + '/old.wav' }); T.r = r && { ok: r.ok, name: r.name, lic: r.lic };
    await until(() => (S.data.music || []).length > oldOk, 15000); T.n = (S.data.music || []).length; T.ok = !!(r && r.ok && r.name === 'old' && T.n === oldOk + 1);
    // ⑥ MCP 開關
    const M = R.mcp = {}; const off = await call('artlist', { op: 'state' }); M.off = off.test; await call('artlist', { op: 'set', mcp: true }); const on = await call('artlist', { op: 'state' }); M.on = on.test;
    M.ok = off.test && !off.test.mcp && !off.test.allowed && on.test && on.test.mcp && on.test.mcp.url === 'https://mcp.artlist.io/mcp' && on.test.mcp.type === 'http' && on.test.allowed && on.test.ctxClaude && on.test.ctxCodex;
    await call('artlist', { op: 'set', mcp: false });
    R.ok = !!(P.ok && A.ok && I.ok && T.ok && M.ok);
  } catch (e) { R.error = String(e && e.stack || e); }
  return R;
})();
