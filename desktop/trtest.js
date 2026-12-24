// 字幕「翻譯英文內容」自動測試（C4，2026-11-24）：用 EDITDESK_UITEST=1＋EDITDESK_UITEST_JS=desktop/trtest.js＋EDITDESK_TEST_CHAT_CLI（假 Claude）跑；不呼叫真 CLI／網路。
// 流程：改幾條字幕原文成英文（test_capfile edit）→ 選單項目（有／灰）→ 取消 → 開（部分失敗）→ 輸出 ASS 是譯文 → 關回原文 → 原文改了只重翻那條 → 快取全中不再呼叫 → Ctrl+Z → CLI 沒裝反灰
(async () => {
  const R = { capTr: {} }; const T = R.capTr, sleep = ms => new Promise(r => setTimeout(r, ms));
  const until = async (fn, n = 80, ms = 100) => { for (let i = 0; i < n; i++) { if (await fn()) return true; await sleep(ms); } return !!(await fn()); };
  const file = async rel => (await window.APP.call('test_capfile', { rel })).text;
  const nTr = async () => ((await window.APP.call('test_capfile', { log: true })).text.match(/^translate /mg) || []).length;
  const lastTr = async () => ((await window.APP.call('test_capfile', { log: true })).text.match(/^translate .*$/mg) || []).pop() || '';
  const CUR = {}; const edit = async o => { Object.assign(CUR, o);   // 開機後的字幕重產可能晚到、把改過的原文蓋回去 → 改完等一下確認，沒留住就再改（最多 6 次）
    for (let k = 0; k < 6; k++) { await window.APP.call('test_capfile', { edit: CUR }); await capLoad(); await capApply(true); await sleep(700); await capLoad(); if (Object.entries(CUR).every(([i, t]) => CAP.cues[i] && CAP.cues[i].lines.join('') === t)) return true; } return false; };
  const menu = async () => { const m = $('tlMenu'), cb = $('capShow'), r = cb.getBoundingClientRect(); cb.dispatchEvent(new MouseEvent('contextmenu', { clientX: r.left + 5, clientY: r.top + 5, button: 2, bubbles: true, cancelable: true })); await until(() => !m.hidden && m.querySelector('[data-act="cap.tr"]'), 30, 100); return m; };
  try {
    await until(() => typeof D !== 'undefined' && D, 150, 200); await loadMode('prog'); await sleep(5000);
    if (!(CAP && CAP.ass)) { await $('capBtn').onclick(); await until(() => CAP && CAP.ass, 100, 100); }
    if (CAP && CAP.style && CAP.style.tr) await capSet({ tr: false }, '測試基準', true);
    // 1 夾具改成：0 與 1 同一句（去重）、2＝FAIL 句（假 CLI 不回）、3＝SLOW 句（取消測試用）；其餘維持中文
    await edit({ 0: 'Hello world nice to meet you', 1: 'Hello world nice to meet you', 2: 'FAIL this sentence never works', 3: 'SLOW sentence for cancel test' });
    T.base = { total: CAP.tr && CAP.tr.total, done: CAP.tr && CAP.tr.done, on: !!CAP.style.tr };
    // 2 右鍵選單：有「翻譯英文內容」、可按、未勾
    let m = await menu(), it = m.querySelector('[data-act="cap.tr"]');
    T.menu = { has: !!it, enabled: !!it && !it.disabled, checked: !!it && it.getAttribute('aria-checked') === 'true', label: it && it.textContent, head: [...m.querySelectorAll('.mh')].map(x => x.textContent).includes('字幕語言') };
    hideTlMenus();
    // 3 取消：開始翻（SLOW 那批假 CLI 等 4 秒）→ 吐司出現進度與〔取消〕→ 取消 → 開關維持關、快取沒寫
    const n0 = await nTr(); const pr = capTrToggle(true); await until(async () => (await nTr()) > n0, 40, 100); await sleep(500);
    T.cancel = { toast: $('toast').textContent, hasCancelBtn: !!$('toast').querySelector('button') };
    await window.APP.call('cap_tr', { op: 'cancel' }); const r0 = await pr; await sleep(300);
    T.cancel.ret = r0; T.cancel.on = !!CAP.style.tr; T.cancel.cache = await file('captions_tr.json'); T.cancel.toastAfter = $('toast').textContent;
    // 4 把 SLOW 句改掉；開：同批翻（重複句只翻一次）、FAIL 句再試一次還是沒有 → 保留原文
    await edit({ 3: 'Normal sentence number three' }); const n1 = await nTr();
    const ok1 = await capTrToggle(true); await sleep(300);
    const log1 = (await window.APP.call('test_capfile', { log: true })).text.split('\n').filter(l => /^translate /.test(l)).slice(n1);
    const ass1 = await file('captions.ass'), srt1 = await file('captions.srt');
    T.on = { ok: ok1, tr: !!CAP.style.tr, calls: log1.length, first: log1[0] || '', retry: log1[1] || '', toast: $('toast').textContent,
      assTr: /【譯】Hello/.test(ass1), assTr3: /【譯】Normal/.test(ass1), assFailOrig: /FAIL this sentence never works/.test(ass1) && !/【譯】FAIL/.test(ass1),
      srtOrig: /Hello world nice to meet you/.test(srt1) && !/【譯】/.test(srt1), panelOrig: CAP.cues.every(c => !c.lines.join('').includes('【譯】')) && CAP.cues[0].lines.join('').includes('Hello world'),
      cacheKeys: Object.keys((JSON.parse((await file('captions_tr.json')) || '{}').tr) || {}).length, after: { total: CAP.tr.total, done: CAP.tr.done } };
    // 5 關：回原文（ASS 沒有譯文、不呼叫 CLI）
    const n2 = await nTr(); await capTrToggle(false); await sleep(300); const ass2 = await file('captions.ass');
    T.off = { tr: !!CAP.style.tr, assOrig: /Hello world nice to meet you/.test(ass2) && !/【譯】/.test(ass2), calls: (await nTr()) - n2 };
    // 6 原文改了（FAIL 句換成新句）→ 只重翻那一條，其它從快取
    await edit({ 2: 'A brand new changed sentence' }); const n3 = await nTr(); await capTrToggle(true); await sleep(300);
    const ass3 = await file('captions.ass');
    T.changed = { calls: (await nTr()) - n3, last: await lastTr(), tr: !!CAP.style.tr, assNew: /【譯】A brand/.test(ass3), assOld: /【譯】Hello/.test(ass3), pend: CAP.tr.total - CAP.tr.done };
    // 7 快取全中：關再開，不再叫 CLI；Ctrl+Z 退回
    await capTrToggle(false); await sleep(200); const n4 = await nTr(); await capTrToggle(true); await sleep(300);
    T.cached = { calls: (await nTr()) - n4, tr: !!CAP.style.tr, ass: /【譯】Hello world/.test(await file('captions.ass')) };
    await undoLast(); await until(() => !CAP.style.tr, 30, 100); T.undo = { tr: !!CAP.style.tr, assOrig: !/【譯】/.test(await file('captions.ass')) };
    await undoLast(); await until(() => !!CAP.style.tr, 30, 100); T.redoBack = { tr: !!CAP.style.tr };   // 再退一步＝回到「開」之前的關→開（上一個動作是關），確認復原堆疊有序
    // 8 CLI 沒裝：選單項目反灰＋說明；start 直接回錯誤、不翻
    await capTrToggle(false); await sleep(300); await edit({ 3: 'Yet another new sentence' }); await window.APP.call('test_cli_hide', { claude: true });
    m = await menu(); it = m.querySelector('[data-act="cap.tr"]');
    T.noCli = { disabled: !!it && it.disabled, title: it && it.title }; hideTlMenus();
    const st = await window.APP.call('cap_tr', { op: 'status' }); const n5 = await nTr(); const sr = await window.APP.call('cap_tr', { op: 'start' });
    T.noCli.status = { ready: st.ready, why: st.why }; T.noCli.start = sr && sr.error; T.noCli.calls = (await nTr()) - n5;
    await window.APP.call('test_cli_hide', {});
    // 9 CLI 回來：已開時選單多一條「補翻 N 句」，補翻後 N 歸零
    await capTrToggle(true); await sleep(300); await edit({ 3: 'Yet another new sentence two' });
    m = await menu(); const more2 = m.querySelector('[data-act="cap.trMore"]'); T.more = { has: !!more2, enabled: !!more2 && !more2.disabled, label: more2 && more2.textContent };
    if (more2) { more2.click(); await until(() => CAP.tr.total - CAP.tr.done === 0 && !capTrBusy, 60, 100); } T.more.after = CAP.tr.total - CAP.tr.done; T.more.ass = /【譯】Yet another/.test(await file('captions.ass')); hideTlMenus();
    // 10 結論
    T.ok = T.base.total >= 4 && T.base.done === 0 && !T.base.on
      && T.menu.has && T.menu.enabled && !T.menu.checked && T.menu.head
      && T.cancel.hasCancelBtn && /翻譯字幕/.test(T.cancel.toast) && T.cancel.ret === false && !T.cancel.on && !T.cancel.cache && /取消/.test(T.cancel.toastAfter)
      && T.on.ok && T.on.tr && T.on.calls === 2 && /^translate \d+｜/.test(T.on.first) && /Hello world nice to meet you/.test(T.on.first) && (T.on.first.match(/Hello world nice/g) || []).length === 1 && /^translate 1｜FAIL/.test(T.on.retry) && /沒翻成/.test(T.on.toast)
      && T.on.assTr && T.on.assTr3 && T.on.assFailOrig && T.on.srtOrig && T.on.panelOrig && T.on.after.total - T.on.after.done === 1 && T.on.cacheKeys === Number(T.on.first.match(/^translate (\d+)/)[1]) - 1
      && !T.off.tr && T.off.assOrig && T.off.calls === 0
      && T.changed.calls === 1 && /^translate 1｜A brand new changed sentence/.test(T.changed.last) && T.changed.tr && T.changed.assNew && T.changed.assOld && T.changed.pend === 0
      && T.cached.calls === 0 && T.cached.tr && T.cached.ass
      && !T.undo.tr && T.undo.assOrig && T.redoBack.tr === true
      && T.noCli.disabled && /Claude Code/.test(T.noCli.title) && T.noCli.status.ready === false && /沒有安裝/.test(T.noCli.start || '') && T.noCli.calls === 0
      && T.more.has && T.more.enabled && /1 句/.test(T.more.label) && T.more.after === 0 && T.more.ass;
  } catch (e) { T.error = String(e && e.stack || e); T.ok = false; }
  return R;
})()
