// 加回被剪掉的字（2026-11-04）自動測試：EDITDESK_CUTTEST=1 時由 main.js 注入（接在原本的選字即剪測試後面）。結果寫進 preview.json 的 extra.keep
// A 手動剪 3 字 → Shift+點選同 3 字 → 右鍵選單「恢復」→ Ctrl+Z（又剪掉）→ 選取＋R 恢復 → Ctrl+Z → Ctrl+Z（手動剪也復原）
// B 自動整理（cut_plan）砍掉的字：選中間幾個灰字 → Backspace（全是灰字＝加回）；留著給 main.js 重跑 apply_cuts 驗證，最後由 main.js 呼叫 undoLast() 復原
(async () => {
  const R = {}; const sleep = ms => new Promise(r => setTimeout(r, ms));
  const until = async (fn, n = 60, ms = 500) => { for (let i = 0; i < n; i++) { if (fn()) return true; await sleep(ms); } return !!fn(); };
  const kd = (key, code, extra) => document.dispatchEvent(new KeyboardEvent('keydown', Object.assign({ key, code: code || key, bubbles: true, cancelable: true }, extra || {})));
  const undoKey = () => kd('z', 'KeyZ', /Mac/.test(navigator.platform) ? { metaKey: true } : { ctrlKey: true });
  const byA = as => as.map(a => wordEls.find(e => Number(e.dataset.a) === a)).filter(Boolean);
  const cls = as => byA(as).map(e => e.classList.contains('cut'));
  const ov = (a, b) => (D.cuts || []).filter(([x, y]) => a < y && b > x).map(([x, y]) => [x, y]);
  const cutLen = () => (D.cuts || []).reduce((s, [x, y]) => s + (y - x), 0);
  const mc = async () => (await window.APP.call('manual_cuts_get', {})).list || [];
  const pick = els => { try { window.getSelection().removeAllRanges(); } catch (e) {} for (const e of $('txb').querySelectorAll('.w.pick')) e.classList.remove('pick');   /* selRange() 先看瀏覽器選取：上一步（對照模式載入、點字）留下的選取會把剪的範圍往前拉（P 對照撤銷：實際剪點 198.007、測試以為 200.007，位置差 1.978 秒） */ for (const e of els) e.dispatchEvent(new MouseEvent('click', { shiftKey: true, bubbles: true })); };
  const boots = () => window.__boots;
  const menu = () => { const m = $('txMenu'), it = a => m.querySelector('[data-act="' + a + '"]'), r = m.getBoundingClientRect(), tb = document.querySelector('.tx').getBoundingClientRect(); return { shown: !m.hidden, cut: !it('cut').disabled, keep: !it('keep').disabled, undo: !it('undo').disabled, items: [...m.querySelectorAll('button')].map(b => b.textContent), inPane: r.left >= tb.left && r.right <= tb.right }; };
  const ctx = el => { const r = el.getBoundingClientRect(); el.dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true, clientX: r.left + 2, clientY: r.bottom - 2, button: 2 })); };
  /* 位置（2026-11-04）：剪掉／恢復／復原後播放頭要停在被操作的地方（新時間軸秒），模式與暫停不變；結果在 R.P（pass＝每筆都過） */
  const P = { checks: [] }; R.P = P;
  const near = a => { const t = recToTl(a); if (t != null) return t; const w = wordEls.find(e => Number(e.dataset.a) >= a - 1e-3 && recToTl(Number(e.dataset.a)) != null); return w ? recToTl(Number(w.dataset.a)) : null; };
  const st = () => ({ mode, cam: cmpCam, pos: tlPos() }); const st2 = async () => ({ ...st(), pause: !!(await mpv('get_property', 'pause')) });   /* 暫停狀態以 mpv 實際值為準（paused 變數是事件回報，會慢一拍） */
  const spot = async (label, a, s0) => {
    await sleep(250); clampView(); const t = near(a), p = tlPos(), pz = await mpv('get_property', 'pause'), vis = ($('tlc').clientWidth - HEAD_W) / view.z;   /* 全螢幕測試切換視窗大小後 view 可能過期，先夾一次再量 */
    const box = $('txb').getBoundingClientRect(), cr = lastCur && lastCur.isConnected ? lastCur.getBoundingClientRect() : null;
    const c = { label, a, before: s0.pos == null ? null : +s0.pos.toFixed(3), want: t == null ? null : +t.toFixed(3), pos: p == null ? null : +p.toFixed(3), diff: t == null || p == null ? null : +(p - t).toFixed(3), mode, wantMode: s0.mode, cam: cmpCam, wantCam: s0.cam, pause: pz, wantPause: s0.pause,
      txCur: !!(cr && cr.top >= box.top && cr.bottom <= box.bottom), txCurA: lastCur ? Number(lastCur.dataset.a) : null, inView: t != null && t >= view.x0 && t <= view.x0 + vis };
    c.played = window.__txLand ? +((performance.now() - window.__txLand.at) / 1000).toFixed(3) : 0;   /* 播放中：落點之後播了多久（容許往後這麼多） */
    c.pass = c.diff != null && (s0.pause ? Math.abs(c.diff) < 0.15 : c.diff > -0.15 && c.diff < c.played + 0.3) && mode === s0.mode && pz === s0.pause && (s0.mode !== 'cmp' || cmpCam === s0.cam) && c.txCur && c.inView;
    P.checks.push(c); P.pass = P.checks.every(x => x.pass); return c;
  };
  const done = async (b0, re) => { await until(() => boots() > b0 && re.test($('toast').textContent)); await sleep(1200); };   /* lastAction 在 boot 之前就設了：要等 boot 完成後的提示字才算重載完 */
  try {
    await mpv('set_property', 'pause', true); await sleep(300); await loadMode('prog'); await sleep(800); try { window.getSelection().removeAllRanges(); } catch (e) {}
    R.mc0 = (await mc()).length; R.total0 = D.total_s; R.cutLen0 = +cutLen().toFixed(3);
    // A：找 120 秒後、前後兩字都沒被剪的連續 3 字
    let i = wordEls.findIndex((e, k) => Number(e.dataset.a) > 120 && k > 0 && k + 3 < wordEls.length && wordEls.slice(k - 1, k + 4).every(x => !x.classList.contains('cut')));
    const A = wordEls.slice(i, i + 3).map(e => Number(e.dataset.a)); const ra = Number(wordEls[i].dataset.a), rb = Number(wordEls[i + 2].dataset.b);
    R.A = { words: wordEls.slice(i, i + 3).map(e => e.textContent).join(''), a: ra, b: rb };
    for (const e of $('txb').querySelectorAll('.w.pick')) e.classList.remove('pick');
    ctx(byA(A)[1]); R.A.menuOnKept = menu(); kd('Escape', 'Escape'); R.A.menuEsc = $('txMenu').hidden;   // 沒選字、右鍵沒被剪的字：「剪掉」可用、「恢復」灰掉；Esc 關
    for (const e of $('txb').querySelectorAll('.w.pick')) e.classList.remove('pick'); kd('r', 'KeyR'); await sleep(300); R.A.rNoSel = { boots: boots(), lastAction };   // 沒選字按 R：不作用
    pick(byA(A));
    let s0 = await st2(); P.pausedAtStart = s0.pause; await cutRange(selRange()); await spot('A 剪掉', ra, s0);
    R.A.afterCut = { cls: cls(A), ov: ov(ra, rb), mcLast: (await mc()).slice(-1)[0], total: D.total_s, lastAction };
    pick(byA(A)); ctx(byA(A)[0]); R.A.menuOnCut = menu();
    s0 = await st2(); const b0 = boots(); $('txMenu').querySelector('[data-act="keep"]').click();
    await done(b0, /^已恢復/);
    const mcK = await mc(); const ka = mcK.slice(-1)[0].src_a; await spot('A 恢復（右鍵）', ka, s0);
    R.A.afterKeep = { cls: cls(A), ov: ov(ra, rb), mcLen: mcK.length, mcLast: mcK.slice(-1)[0], total: D.total_s, lastAction, menuHidden: $('txMenu').hidden, toast: $('toast').textContent };
    s0 = await st2(); const b1 = boots(); undoKey(); await done(b1, /^已復原：恢復/); await spot('A 撤銷恢復', ka, s0);
    R.A.afterUndo1 = { cls: cls(A), ov: ov(ra, rb), mc: (await mc()).map(x => x.action), total: D.total_s, toast: $('toast').textContent };
    pick(byA(A)); s0 = await st2(); const bR = boots(); kd('r', 'KeyR'); await done(bR, /^已恢復/); await spot('A 恢復（R）', (await mc()).slice(-1)[0].src_a, s0);                   // 快捷鍵 R
    R.A.afterR = { cls: cls(A), ov: ov(ra, rb), mc: (await mc()).map(x => x.action), lastAction };
    const bU = boots(); ctx(byA(A)[0]); R.A.menuUndo = menu().undo; $('txMenu').querySelector('[data-act="undo"]').click(); await done(bU, /^已復原：恢復/);   // 選單「復原上一步」
    R.A.afterMenuUndo = { cls: cls(A), mc: (await mc()).map(x => x.action) }; hideTxMenu();
    s0 = await st2(); const b2 = boots(); undoKey(); await done(b2, /^已復原：上一個剪/); await spot('A 撤銷剪掉', ra, s0);
    // P：對照模式（暫停）與節目模式（播放中）各剪一次＋撤銷
    const P3 = from => { const k = wordEls.findIndex((e, j) => Number(e.dataset.a) > from && j > 0 && j + 3 < wordEls.length && wordEls.slice(j - 1, j + 4).every(x => !x.classList.contains('cut')) && wordEls.slice(j, j + 3).every((x, i, ar) => i === 0 || Number(x.dataset.a) > Number(ar[i - 1].dataset.a)) && Number(wordEls[j + 2].dataset.b) - Number(wordEls[j].dataset.a) < 3);   /* 三個字要時間連續：小安夾具 200 秒附近兩位講者的字交錯（200.007 後面接 198.007），原本挑到不連續的三字 → 剪的範圍往前多 2 秒、撤銷後位置差 1.978 */ return k < 0 ? null : wordEls.slice(k, k + 3).map(e => Number(e.dataset.a)); };
    const cam = (D.cams[1] || D.cams[0]).key; await loadMode('cmp', cam); await sleep(800);
    let W = P3(200); if (W) { const a0 = W[0]; pick(byA(W)); s0 = await st2(); await cutRange(selRange()); await spot('P 對照剪掉', a0, s0);
      s0 = await st2(); const bc = boots(); undoKey(); await done(bc, /^已復原：上一個剪/); await spot('P 對照撤銷', a0, s0); }
    await loadMode('prog'); await sleep(500); await mpv('set_property', 'pause', false); await sleep(500);
    W = P3(300); if (W) { const a0 = W[0]; pick(byA(W)); s0 = await st2(); await cutRange(selRange()); await spot('P 播放中剪掉', a0, s0);
      s0 = await st2(); const bp = boots(); undoKey(); await done(bp, /^已復原：上一個剪/); await spot('P 播放中撤銷', a0, s0); }
    await mpv('set_property', 'pause', true); await sleep(300);
    R.A.afterUndo2 = { cls: cls(A), ov: ov(ra, rb), mc: (await mc()).length, total: D.total_s };
    // B：自動整理砍掉的字（現在沒有手動剪，灰字都是 cut_plan 的）——找一段被剪的、裡面至少 5 字，選中間的字（不碰頭尾）
    let best = null;
    for (const [x, y] of D.cuts || []) { const ws = wordEls.filter(e => Number(e.dataset.a) >= x && Number(e.dataset.b) <= y); if (ws.length >= 5 && x > 1 && (!best || ws.length < best.ws.length)) best = { x, y, ws }; }
    if (!best) { R.B = { skip: '沒有含 5 字以上的自動刪除段' }; return R; }
    const mid = best.ws.slice(1, Math.min(best.ws.length - 1, 4)); const B = mid.map(e => Number(e.dataset.a));
    R.B = { cut: [best.x, best.y], nIn: best.ws.length, words: mid.map(e => e.textContent).join(''), a: Number(mid[0].dataset.a), b: Number(mid[mid.length - 1].dataset.b), before: { cls: cls(B), cutLen: +cutLen().toFixed(3), total: D.total_s } };
    pick(byA(B)); ctx(byA(B)[0]); R.B.menu = menu(); hideTxMenu();
    const sB = await st2(); const b3 = boots(); kd('Backspace', 'Backspace'); await done(b3, /^已恢復/);
    const mcB = await mc(); await spot('B 恢復（自動刪）', mcB.slice(-1)[0].src_a, sB);
    R.B.afterKeep = { cls: cls(B), cutLen: +cutLen().toFixed(3), total: D.total_s, ov: ov(R.B.a, R.B.b), mcLast: mcB.slice(-1)[0], mcLen: mcB.length, lastAction, mpvDur: await mpv('get_property', 'duration') };
    ctx(byA(B)[0]);   /* 選單開著給 main.js 拍 preview_keep.png，main.js 之後會關掉 */
    const t = recToTl(R.B.a); R.B.seekable = t != null; if (t != null) { await seekTl(t); await sleep(700); R.B.seek = { want: t, pos: await mpv('get_property', 'time-pos') }; }
  } catch (e) { R.error = String(e.stack || e); }
  return R;
})()
