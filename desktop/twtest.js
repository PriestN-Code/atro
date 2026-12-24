// 台語句子提示（twimpl，2026-12-07）的 App 內測試：EDITDESK_UITEST=1＋EDITDESK_UITEST_JS=desktop/twtest.js＋EDITDESK_LAYOUT=talk＋EDITDESK_TW_HINT=1（或 0＝驗「關著時沒有入口」）
// 專案＝已有逐字稿與字幕的訪談專案複本；啟動前在複本 talk/tw_hint.json 放 2 句標記（內部開發報告 產生，建議字＝固定的測試字）。不跑語音模型。
// 驗：右鍵選單有／沒有「台語句子提示…」→ 開檢視（外包校對同一個畫面，只列標記句、標「台語・待確認」、預設不勾）→〔採用建議〕＋套用 → 字幕換字 → Ctrl+Z 整批復原 →
//     〔自己改〕＋套用 → 吐司問〔記住〕→ 按下去 → 專案用語對照有這筆、字幕更新。結果在 preview.json 的 uitest；截圖 logs/tw_*.png。
(async () => {
  const R = { ok: false }, sleep = ms => new Promise(r => setTimeout(r, ms)), call = (c, a) => window.APP.call(c, a), q = id => document.getElementById(id);
  const until = async (fn, ms = 30000, step = 200) => { const t = Date.now(); while (Date.now() - t < ms) { try { const v = await fn(); if (v) return v; } catch (e) {} await sleep(step); } return null; };
  const shot = n => call('test_shot', { name: 'tw_' + n }).catch(() => {});
  const capTxt = () => (CAP && CAP.cues || []).map(c => (c.wk || []).map(w => w[2]).join('')).join('|');
  const toasts = []; const mo = new MutationObserver(ms => { for (const m of ms) for (const n of m.addedNodes) if (n.nodeType === 1) toasts.push({ t: n.textContent, el: n }); });
  mo.observe(document.body, { childList: true, subtree: true });
  const menuLabels = async () => { const b = q('capBtn'); b.dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true, clientX: 200, clientY: 200 })); await until(() => !q('tlMenu').hidden && q('tlMenu').querySelector('[data-act="cap.reveal"]'), 8000); if (R.on) await until(() => q('tlMenu').querySelector('[data-act="cap.tw"]'), 5000);
    const m = q('tlMenu'), L = m ? [...m.querySelectorAll('[data-act]')].map(e => e.dataset.act + '=' + e.textContent.trim()) : []; R.menuAll = L.length; R.menuHidden = m && m.hidden; hideTlMenus(); return L; };
  try {
    const st = await call('tw_status', {}); R.status = st; R.on = !!(st && st.on);
    const L = await menuLabels(); R.menu = L.filter(x => x.startsWith('cap.tw')); R.menuOk = R.on ? R.menu.length === 1 && /台語句子提示/.test(R.menu[0]) : R.menu.length === 0;
    if (!R.on) { R.ok = R.menuOk && st.n === 0; return R; }   /* 關著：沒有入口、不跑 Python */
    /* ---- 1 開檢視 ---- */
    const before = capTxt(); await twOpen(); const pv = await until(() => !q('proofView').hidden && q('proofView').querySelectorAll('.pi').length);
    const v = q('proofView'), rows = [...v.querySelectorAll('.pi')];
    R.view = { rows: rows.length, title: (v.querySelector('.ph b') || {}).textContent, kind: rows.map(r => /台語・待確認/.test(r.textContent)), unchecked: rows.every(r => !(r.querySelector('input[data-a="chk"]') || {}).checked),
      btns: rows.map(r => [...r.querySelectorAll('.acts .btn')].map(b => b.textContent)), apply: q('pfApply') && q('pfApply').disabled };
    R.view.ok = !!pv && rows.length === 2 && R.view.title === '台語句子提示（實驗）' && R.view.kind.every(Boolean) && R.view.unchecked && R.view.btns.every(b => b[0] === '採用建議' && b[1] === '保留原文' && b[2] === '自己改') && R.view.apply === true;
    for (const th of ['hardware', 'dark']) { window.setTheme ? window.setTheme(th) : (document.documentElement.dataset.theme = th); await sleep(300); await shot('view_' + th); }
    /* ---- 2 採用建議＋套用 → 字幕換字 → Ctrl+Z 整批復原 ---- */
    const x0 = PF.r.items[0]; rows[0].querySelector('.acts .btn[data-a="acc"]').click(); await sleep(200);
    R.chk1 = !!(PF.st[x0.k] || {}).chk; q('pfApply').click();
    await until(() => q('proofView').hidden, 30000); await until(() => capTxt() !== before, 15000);
    const after = capTxt(), flat = after.replace(/[|\s，。、！？,.!?]/g, ''); R.applied = { hasSugg: flat.includes(x0.E), gone: !after.includes(x0.C), closed: q('proofView').hidden };
    R.applied.ok = R.chk1 && R.applied.hasSugg && R.applied.gone && R.applied.closed;
    await shot('applied');
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'z', code: 'KeyZ', metaKey: true, ctrlKey: true, bubbles: true, cancelable: true }));
    await until(() => capTxt() === before, 20000); R.undo = { ok: capTxt() === before };
    /* ---- 3 自己改＋套用 → 問〔記住〕→ 記住 ---- */
    await twOpen(); await until(() => !q('proofView').hidden && q('proofView').querySelectorAll('.pi').length);
    const x1 = PF.r.items[PF.r.items.length - 1], r1 = [...q('proofView').querySelectorAll('.pi')].pop();
    r1.querySelector('.acts .btn[data-a="own"]').click(); await sleep(300);
    const inp = q('proofView').querySelector('input.own'); const C = x1.C, own = C.slice(0, 1) + '測試' + C.slice(3);   /* 把第 2～3 個字換成「測試」 */
    inp.value = own; inp.dispatchEvent(new Event('input', { bubbles: true })); await sleep(700);
    const nT = toasts.length; q('pfApply').click(); await until(() => q('proofView').hidden, 30000);
    const ask = await until(() => toasts.slice(nT).find(t => /要記住「/.test(t.t)), 15000);
    R.own = { applied: capTxt().includes(own), ask: ask ? ask.t : null };
    const btn = ask && [...ask.el.querySelectorAll('button')].find(b => /記住/.test(b.textContent));
    if (btn) { btn.click(); await until(() => toasts.slice(nT).some(t => /已記住/.test(t.t)), 30000); }
    R.own.remembered = toasts.slice(nT).some(t => /已記住 1 個用語/.test(t.t));
    R.own.ok = R.own.applied && !!R.own.ask && R.own.remembered;
    await shot('remembered');
    R.ok = R.menuOk && R.view.ok && R.applied.ok && R.undo.ok && R.own.ok;
  } catch (e) { R.error = String((e && e.stack) || e); } finally { mo.disconnect(); }
  return R;
})()
