/* aud2 弧線 EQ 抽屜（計畫_聲音調整_2026-11-29 §3、§4.3～4.5；2026-11-29 作者「照建議」）。
   ■ 位置：從時間軸上緣往上滑出的抽屜（高 min(280 px, 36vh)）：.r-wrap.eq-open 讓時間軸那一列往上長同樣高度＝監視器變矮、不被蓋，時間軸本身高度不變、照常捲動與播放。
   ■ 畫面：深底細格線；背景＝這段聲音的頻譜（預算檔 reel_edit op 'spectrum'，播放頭在這段裡＝那一刻、不在＝整段平均；「後」＝頻譜＋EQ 曲線＝等化後）；
     每段一色的發光細弧線、粗亮的總和曲線、帶編號的彩色圓點（DOM 按鈕，可 Tab 聚焦、螢幕閱讀器念數值）、淡灰虛線＝人聲優化旋鈕本身的等化。
     選中的圓點旁浮一張小卡：型態、頻率／增益／Q 輸入框、🔈 獨奏（按住）、開關、刪除。
   ■ 互動：拖圓點＝頻率／增益（Shift 微調、Alt 拖＝邊拖邊獨奏）；滾輪＝Q；雙擊圓點＝增益歸零；雙擊空白＝新增一段（最多 6）；右鍵＝型態／停用／刪除；
     鍵盤：←→ 頻率（Shift 細）、↑↓ 增益 ±0.5（Shift ±0.1）、PageUp／PageDown Q、0＝歸零、Delete＝刪除、Esc＝關抽屜。
   ■ 聽：拖動中 ctx.live(eq) → 監視器 store.run('eq.live')：這一軌改走 mpv af（@keq，濾鏡帶名字、af-command 就地改，不重建圖；混音時其他軌暫時靜音＝「單獨聽這一軌」），
     放開 250 ms 後 ctx.commit 一個復原點、ctx.live(null) 烤回原本的濾鏡圖。抽屜開著時監視器把 audio-buffer 降到 30 ms（拖動到聽見中位約 125 ms，關抽屜還原）。
   ■ 資料：audio_fx.eq（TLSHARED.AUDFX.eqClean；core/reel_audio.eq_clean 同一套）。沒動過＝不存；預設 6 段全 0 dB＝跟沒有 EQ 一字不差。
   介面文字全在 locales reel.eq.*。icon 用 window.ReelIcon（shell.js ICON 表）與 TLSHARED.PROP 的 help，不自己畫。
   window.ReelEQ = { open(ctx), close(), isOpen(), refresh(), ctxKey(), thumb(canvas, audio_fx), presetOf(eq) }
   ctx＝{ key, name, read()→audio_fx, commit(label, eq), live(eq|null, solo?), srcAt(t)→素材秒｜null, range()→[a,b] 素材秒, file()→{file, shift}, alive()→bool, store } */
(function () {
  'use strict';
  const T = (k, o) => window.LC.t('reel.eq.' + k, o);
  const AF = () => window.TLSHARED.AUDFX;
  const F0 = 20, F1 = 20000, GMAX = 18, GRID = [-12, -6, 0, 6, 12], FTICK = [20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000];
  const SPEC_LO = -96, SPEC_HI = -12;
  const S = { ctx: null, eq: null, sel: -1, drag: null, spec: null, specKey: '', specBusy: false, view: 'post', raf: 0, liveT: 0, liveQ: null, endT: 0, el: null };
  const reduce = () => !!(window.TLSHARED.REDUCE_MOTION && window.TLSHARED.REDUCE_MOTION.matches);
  const ico = n => (window.ReelIcon ? window.ReelIcon(n) : '');
  const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
  const fmtF = f => f >= 1000 ? (f / 1000).toFixed(f >= 10000 ? 1 : 2).replace(/\.?0+$/, '') + ' kHz' : Math.round(f) + ' Hz';
  const fmtG = g => (g > 0 ? '+' : '') + (+g).toFixed(1) + ' dB';
  const hasG = o => o.t !== 'hp' && o.t !== 'lp';

  /* ---------- 座標 ---------- */
  function geo() { const c = S.el && S.el.cv; if (!c) return null; const w = c.clientWidth, h = c.clientHeight, L = 34, R = 10, TP = 8, B = 20; return { w, h, L, R, TP, B, pw: Math.max(10, w - L - R), ph: Math.max(10, h - TP - B) }; }
  const fx = (G, f) => G.L + Math.log(f / F0) / Math.log(F1 / F0) * G.pw;
  const xf = (G, x) => F0 * Math.pow(F1 / F0, clamp((x - G.L) / G.pw, 0, 1));
  const gy = (G, g) => G.TP + (1 - (g + GMAX) / (2 * GMAX)) * G.ph;
  const yg = (G, y) => clamp((1 - (y - G.TP) / G.ph) * 2 * GMAX - GMAX, -GMAX, GMAX);
  const sy = (G, d) => G.TP + (1 - clamp((d - SPEC_LO) / (SPEC_HI - SPEC_LO), 0, 1)) * G.ph;

  /* ---------- 顏色（主題 token：reel.css 的 --eq1…--eq6、--eqsum、--eqgrid） ---------- */
  function colors() { const cs = getComputedStyle(S.el.root), v = k => cs.getPropertyValue(k).trim(); return { band: [1, 2, 3, 4, 5, 6].map(i => v('--eq' + i) || '#8cf'), sum: v('--eqsum') || '#fff', grid: v('--eqgrid') || 'rgba(255,255,255,.08)', txt: v('--mute') || '#999', spec: v('--eqspec') || 'rgba(120,160,220,.28)', knob: v('--text2') || '#aaa' }; }

  /* ---------- DOM ---------- */
  function build() {
    if (S.el) return S.el;
    const host = document.getElementById('rTl') || document.body;
    const root = document.createElement('section'); root.className = 'eqd'; root.dataset.layer = 'panel-float'; root.setAttribute('aria-label', T('title')); root.hidden = true;
    const hb = (k, icon, tip, extra) => '<button type="button" class="btn ic eqb" data-k="' + k + '" title="' + esc(tip) + '" aria-label="' + esc(tip) + '"' + (extra || '') + '>' + icon + '</button>';
    root.innerHTML = '<div class="eqh"><b class="eqt"></b><span class="sp"></span>' +
      '<select class="btn eqpre" data-k="pre" aria-label="' + esc(T('pre')) + '" title="' + esc(T('pre.tip')) + '"></select>' +
      hb('reset', ico('reset'), T('reset')) +
      '<button type="button" class="btn ic eqb eqab" data-k="ab" aria-pressed="false" title="' + esc(T('ab.tip')) + '" aria-label="' + esc(T('ab')) + '"><span>A/B</span></button>' +
      '<span class="eqseg" role="group" aria-label="' + esc(T('spec')) + '" title="' + esc(T('spec.tip')) + '">' + ico('wave') + '<button type="button" data-v="pre" aria-pressed="false">' + esc(T('spec.pre')) + '</button><button type="button" data-v="post" aria-pressed="true">' + esc(T('spec.post')) + '</button></span>' +
      '<span class="qm" tabindex="0" role="note" aria-label="' + esc(T('help')) + '">' + window.TLSHARED.PROP.svg(window.TLSHARED.PROP.ICON.help) + '<span class="qm-t" role="tooltip">' + esc(T('help')) + '</span></span>' +
      '<button type="button" class="btn eqb eqdone" data-k="close" title="' + esc(T('close')) + '" aria-label="' + esc(T('close')) + '">' + ico('check') + '<span>' + esc(T('done')) + '</span></button></div>' +   /* fb1201：右上角＝「完成」（打勾＋字），按了就收 */
      '<div class="eqbody"><canvas class="eqcv" aria-hidden="true"></canvas><div class="eqnodes" role="group" aria-label="' + esc(T('nodes')) + '"></div>' +
      '<div class="eqcard" data-layer="popover" hidden></div><div class="eqst" role="status" aria-live="polite"></div><div class="eqlive" hidden>' + esc(T('solo.track')) + '</div></div>';
    host.appendChild(root);
    const q = s => root.querySelector(s);
    S.el = { root, cv: q('.eqcv'), nodes: q('.eqnodes'), card: q('.eqcard'), st: q('.eqst'), title: q('.eqt'), pre: q('.eqpre'), ab: q('.eqab'), seg: q('.eqseg'), live: q('.eqlive') };
    S.el.pre.innerHTML = '<option value="">' + esc(T('pre.custom')) + '</option>' + Object.keys(AF().EQ_PRESETS).map(k => '<option value="' + k + '">' + esc(T('pre.' + k)) + '</option>').join('');
    S.el.pre.addEventListener('change', () => { const k = S.el.pre.value; if (!k) return; setEq(JSON.parse(JSON.stringify(AF().EQ_PRESETS[k])), true, T('undo.pre', { name: T('pre.' + k) })); });
    q('[data-k="reset"]').addEventListener('click', () => setEq(AF().EQ_DEF.map(AF().eqBand), true, T('undo.reset')));
    q('[data-k="close"]').addEventListener('click', () => close());
    S.el.seg.addEventListener('click', e => { const b = e.target.closest('button[data-v]'); if (!b) return; S.view = b.dataset.v; S.el.seg.querySelectorAll('button').forEach(x => x.setAttribute('aria-pressed', String(x === b))); draw(); });
    const ab = S.el.ab, hold = on => { if (ab.getAttribute('aria-pressed') === String(on)) return; ab.setAttribute('aria-pressed', String(on)); const st = S.ctx && S.ctx.store; if (st && st.run) st.run('fx.bypass', on); };
    ab.addEventListener('pointerdown', e => { if (e.button === 0) { try { ab.setPointerCapture(e.pointerId); } catch (x) {} hold(true); } });
    ['pointerup', 'pointercancel', 'blur'].forEach(n => ab.addEventListener(n, () => hold(false)));
    ab.addEventListener('keydown', e => { if ((e.key === ' ' || e.key === 'Enter') && !e.repeat) { e.preventDefault(); hold(true); } });
    ab.addEventListener('keyup', e => { if (e.key === ' ' || e.key === 'Enter') hold(false); });
    const body = q('.eqbody');
    body.addEventListener('dblclick', e => { if (e.target.closest('.eqn, .eqcard')) return; addAt(e); });
    body.addEventListener('pointerdown', e => { if (!e.target.closest('.eqn, .eqcard, .ctx')) { selBand(-1); closeMenu(); } });
    root.addEventListener('keydown', e => { if (e.key === 'Escape' && !e.target.closest('input, select')) { e.preventDefault(); e.stopPropagation(); if (document.querySelector('.eqd .ctx')) closeMenu(); else close(); } });
    new ResizeObserver(() => { fit(); draw(); }).observe(body);
    window.addEventListener('resize', fit);
    return S.el;
  }
  /* fb1201：點抽屜外（時間軸／監視器／右欄空白）＝收回；Esc 也關。拖曳（圓點、或在抽屜裡按下後拖到外面放開）不算；右欄 EQ 鈕／迷你曲線自己會切換開關，不在這裡處理 */
  const INSIDE = '.eqd, [data-k^="fx-eq"], .fxeqc, .fxeqs';
  const onDown = e => { S.downIn = !!(e.target && e.target.closest && e.target.closest(INSIDE)); };
  const CTRL = 'button, input, select, textarea, summary, label, a, canvas, [role="button"], [role="slider"]';   /* 右欄的控制項（旋鈕、預設、列）＝繼續調聲音，不收；右欄空白處才算外面 */
  const onClick = e => { if (!isOpen() || S.drag) return; if (S.downIn) { S.downIn = false; return; } const t = e.target; if (!t || !t.closest) return; if (t.closest(INSIDE)) return; if (t.closest('.ri') && t.closest(CTRL)) return; close(); };
  const onKey = e => { if (e.key !== 'Escape' || e.defaultPrevented || !isOpen()) return; const t = e.target; if (t && t.closest && t.closest('input, select, textarea, [contenteditable]')) return; if (document.querySelector('.eqd .ctx')) { closeMenu(); return; } e.preventDefault(); close(); };
  function outside(on) { const f = on ? 'addEventListener' : 'removeEventListener'; document[f]('pointerdown', onDown, true); document[f]('click', onClick, true); document[f]('keydown', onKey); }
  function fit() { if (!S.el) return; const c = S.el.cv, d = window.devicePixelRatio || 1, w = c.clientWidth, h = c.clientHeight; if (c.width !== Math.round(w * d) || c.height !== Math.round(h * d)) { c.width = Math.round(w * d); c.height = Math.round(h * d); } }

  /* ---------- 開／關 ---------- */
  function open(ctx) {
    build(); const same = S.ctx && S.ctx.key === ctx.key; S.ctx = ctx;
    if (!same) { S.sel = -1; S.drag = null; }
    S.eq = AF().eqOf(ctx.read()); S.el.title.textContent = T('head', { name: (typeof ctx.name === 'function' ? ctx.name() : ctx.name) || '' });
    if (S.el.root.hidden) { S.el.root.hidden = false; wrap(true); requestAnimationFrame(() => S.el.root.classList.add('in')); if (ctx.store && ctx.store.run) ctx.store.run('eq.lowlat', true); outside(true); }
    fit(); nodes(); card(); draw(); loadSpec(); watch(true);
    return true;
  }
  function close() {
    if (!S.el || S.el.root.hidden) return; endLive(true); const st = S.ctx && S.ctx.store;
    S.el.root.classList.remove('in'); S.el.root.hidden = true; wrap(false); closeMenu(); if (st && st.run) { st.run('eq.lowlat', false); if (S.el.ab.getAttribute('aria-pressed') === 'true') { S.el.ab.setAttribute('aria-pressed', 'false'); st.run('fx.bypass', false); } }
    outside(false); watch(false); const k = S.ctx && S.ctx.key; S.ctx = null; S.sel = -1;
    document.dispatchEvent(new CustomEvent('reeleq', { detail: { open: false, key: k } }));
  }
  function wrap(on) { const w = document.getElementById('rWrap'); if (w) w.classList.toggle('eq-open', on); const st = S.ctx && S.ctx.store; if (st && st.emit) st.emit('layout'); window.dispatchEvent(new Event('resize')); }
  const isOpen = () => !!(S.el && !S.el.root.hidden);
  function refresh() {   /* 資料變了（復原、別處改）：拖動中不蓋 */
    if (!isOpen() || !S.ctx) return; if (S.ctx.alive && !S.ctx.alive()) { close(); return; } if (S.drag) return;
    S.eq = AF().eqOf(S.ctx.read()); nodes(); card(); draw();
  }
  let unT = null;
  function watch(on) {
    if (unT) { unT.forEach(f => { try { f(); } catch (e) {} }); unT = null; } if (!on || !S.ctx || !S.ctx.store || !S.ctx.store.on) return; const st = S.ctx.store;
    let last = 0; const tick = () => { const now = performance.now(), gap = reduce() ? 100 : 33; if (now - last < gap) { if (!S.raf) S.raf = requestAnimationFrame(() => { S.raf = 0; tick(); }); return; } last = now; draw(); };
    unT = [st.on('time', tick), st.on('story', refresh), st.on('music', refresh), st.on('select', () => { if (S.ctx && S.ctx.alive && !S.ctx.alive()) close(); })];
  }

  /* ---------- 改值 ---------- */
  function setEq(eq, commit, label) {
    S.eq = eq; nodes(); card(); draw(); presetSync();
    if (commit && S.ctx) { S.ctx.commit(label || T('undo.set'), AF().eqClean(eq)); }
  }
  function presetSync() { const c = JSON.stringify(AF().eqClean(S.eq)); let k = ''; for (const n of Object.keys(AF().EQ_PRESETS)) if (JSON.stringify(AF().eqClean(AF().EQ_PRESETS[n])) === c) k = n; S.el.pre.value = k; }
  function liveSend(solo) {   /* 拖動中：最多 15 次／秒送監視器 */
    if (!S.ctx || !S.ctx.live) return; S.liveQ = { eq: S.eq.map(o => Object.assign({}, o)), solo: solo || null };
    clearTimeout(S.endT); const now = performance.now(), go = () => { S.liveT = performance.now(); const q = S.liveQ; S.liveQ = null; if (q) S.ctx.live(q.eq, q.solo); };
    if (now - S.liveT >= 66) go(); else if (!S.liveTm) S.liveTm = setTimeout(() => { S.liveTm = 0; go(); }, 66 - (now - S.liveT));
    S.el.live.hidden = false;
  }
  function endLive(now) {   /* 放開 250 ms 後烤回原本的濾鏡圖（同既有 settle_ms） */
    clearTimeout(S.endT); clearTimeout(S.liveTm); S.liveTm = 0; const f = () => { if (S.ctx && S.ctx.live) S.ctx.live(null); if (S.el) S.el.live.hidden = true; };
    if (now) f(); else S.endT = setTimeout(f, 250);
  }
  function addAt(e) {
    const G = geo(); if (!G || S.eq.length >= AF().EQ_N) { if (S.eq.length >= AF().EQ_N) status(T('full')); return; } const r = S.el.cv.getBoundingClientRect();
    const b = AF().eqBand({ t: 'bell', f: xf(G, e.clientX - r.left), g: yg(G, e.clientY - r.top), q: 1 }); const eq = S.eq.concat([b]); S.sel = eq.length - 1; setEq(eq, true, T('undo.add'));
    focusNode(S.sel);
  }
  function delBand(i) { if (i < 0 || i >= S.eq.length) return; const eq = S.eq.filter((_, k) => k !== i); S.sel = -1; setEq(eq.length ? eq : [], true, T('undo.del')); if (!AF().eqClean(eq)) refresh(); }
  function patch(i, p, commit, label) { const eq = S.eq.map((o, k) => k === i ? AF().eqBand(Object.assign({}, o, p)) || o : o); setEq(eq, commit, label); }

  /* ---------- 圓點（DOM：可聚焦、鍵盤、螢幕閱讀器） ---------- */
  function nodes() {
    const box = S.el.nodes, G = geo(); if (!G) return; const C = colors();
    while (box.children.length > S.eq.length) box.lastChild.remove();
    while (box.children.length < S.eq.length) { const b = document.createElement('button'); b.type = 'button'; b.className = 'eqn'; b.setAttribute('role', 'slider'); box.appendChild(b); wireNode(b); }
    S.eq.forEach((o, i) => { const b = box.children[i], y = hasG(o) ? gy(G, o.g) : gy(G, 0); b.dataset.i = i; b.textContent = String(i + 1);
      b.style.left = fx(G, o.f) + 'px'; b.style.top = y + 'px'; b.style.setProperty('--c', C.band[i % 6]); b.classList.toggle('off', o.on === false); b.classList.toggle('sel', i === S.sel);
      const txt = T('type.' + o.t) + ' ' + fmtF(o.f) + (hasG(o) ? ' ' + fmtG(o.g) : '') + ' Q ' + o.q + (o.on === false ? '，' + T('off') : '');
      b.setAttribute('aria-label', T('node', { n: i + 1 })); b.setAttribute('aria-valuetext', txt); b.title = txt; b.setAttribute('aria-valuenow', String(o.f)); b.setAttribute('aria-valuemin', String(F0)); b.setAttribute('aria-valuemax', String(F1)); });
  }
  const focusNode = i => { const b = S.el.nodes.children[i]; if (b) b.focus({ preventScroll: true }); };
  function selBand(i) { S.sel = i; nodes(); card(); draw(); }
  function wireNode(b) {
    const idx = () => +b.dataset.i;
    b.addEventListener('focus', () => { if (S.sel !== idx()) selBand(idx()); });
    b.addEventListener('pointerdown', e => {
      if (e.button === 2) return; if (e.button !== 0) return; e.preventDefault(); const i = idx(); selBand(i); b.focus({ preventScroll: true }); try { b.setPointerCapture(e.pointerId); } catch (x) {}
      const o = S.eq[i], G = geo(); S.drag = { i, x0: e.clientX, y0: e.clientY, f0: o.f, g0: hasG(o) ? o.g : 0, moved: false, solo: e.altKey, G, wasOff: o.on === false };
      if (o.on === false) S.eq = S.eq.map((x, k) => k === i ? Object.assign({}, x, { on: true }) : x);   /* 拖停用的段＝打開它 */
    });
    b.addEventListener('pointermove', e => {
      const d = S.drag; if (!d || d.i !== idx()) return; const k = e.shiftKey ? 0.2 : 1, dx = (e.clientX - d.x0) * k, dy = (e.clientY - d.y0) * k; if (!d.moved && Math.abs(dx) + Math.abs(dy) < 2) return; d.moved = true;
      const o = S.eq[d.i], f = xf(d.G, fx(d.G, d.f0) + dx), p = { f }; if (hasG(o)) p.g = yg(d.G, gy(d.G, d.g0) + dy);
      S.eq = S.eq.map((x, j) => j === d.i ? AF().eqBand(Object.assign({}, x, p)) : x); nodes(); card(); draw(); presetSync(); liveSend(d.solo || e.altKey ? soloOf(S.eq[d.i]) : null);
    });
    const up = () => { const d = S.drag; if (!d) return; S.drag = null; if (d.moved || d.wasOff) { setEq(S.eq, true, T('undo.drag')); endLive(false); } };
    b.addEventListener('pointerup', up); b.addEventListener('pointercancel', up); b.addEventListener('lostpointercapture', up);
    b.addEventListener('dblclick', e => { e.stopPropagation(); const i = idx(), o = S.eq[i]; if (hasG(o)) patch(i, { g: 0 }, true, T('undo.zero')); });
    b.addEventListener('wheel', e => { e.preventDefault(); const i = idx(), o = S.eq[i], q = clamp(o.q * Math.pow(1.1, e.deltaY < 0 ? 1 : -1), 0.1, 10); S.eq = S.eq.map((x, j) => j === i ? AF().eqBand(Object.assign({}, x, { q })) : x); nodes(); card(); draw(); liveSend(null); clearTimeout(S.wheelT); S.wheelT = setTimeout(() => { setEq(S.eq, true, T('undo.q')); endLive(false); }, 300); }, { passive: false });
    b.addEventListener('contextmenu', e => { e.preventDefault(); selBand(idx()); menu(idx(), e.clientX, e.clientY); });
    b.addEventListener('keydown', e => {
      const i = idx(), o = S.eq[i]; let p = null; const fine = e.shiftKey, st = Math.pow(2, fine ? 1 / 48 : 1 / 12);
      if (e.key === 'ArrowLeft') p = { f: o.f / st }; else if (e.key === 'ArrowRight') p = { f: o.f * st };
      else if ((e.key === 'ArrowUp' || e.key === 'ArrowDown') && hasG(o)) p = { g: o.g + (e.key === 'ArrowUp' ? 1 : -1) * (fine ? 0.1 : 0.5) };
      else if (e.key === 'PageUp' || e.key === 'PageDown') p = { q: o.q * (e.key === 'PageUp' ? 1.1 : 1 / 1.1) };
      else if (e.key === '0' && hasG(o)) p = { g: 0 };
      else if (e.key === 'Delete' || e.key === 'Backspace') { e.preventDefault(); delBand(i); return; }
      else if (e.key === 'ContextMenu' || (e.key === 'F10' && e.shiftKey)) { e.preventDefault(); const r = b.getBoundingClientRect(); menu(i, r.right, r.bottom); return; }
      if (!p) return; e.preventDefault(); e.stopPropagation(); S.eq = S.eq.map((x, j) => j === i ? AF().eqBand(Object.assign({}, x, p)) : x); nodes(); card(); draw(); presetSync(); liveSend(null);
      clearTimeout(S.keyT); S.keyT = setTimeout(() => { setEq(S.eq, true, T('undo.key')); endLive(false); }, 400);
    });
  }
  const soloOf = o => ({ f: o.f, q: Math.max(0.7, o.q) });

  /* ---------- 浮動小卡 ---------- */
  function card() {
    const c = S.el.card, i = S.sel, o = S.eq[i], G = geo(); if (S.drag && S.drag.moved) { c.hidden = true; return; }   /* 拖動中先收起（不擋曲線），放開再出現 */
    if (!o || !G) { c.hidden = true; return; }
    const keep = c.contains(document.activeElement) && document.activeElement.tagName === 'INPUT';
    if (!keep || c.dataset.i !== String(i)) {
      c.dataset.i = i;
      c.innerHTML = '<div class="eqch"><i style="--c:' + colors().band[i % 6] + '">' + (i + 1) + '</i><select class="btn" data-c="t" aria-label="' + esc(T('type')) + '">' + AF().EQ_TYPES.map(t => '<option value="' + t + '"' + (t === o.t ? ' selected' : '') + '>' + esc(T('type.' + t)) + '</option>').join('') + '</select></div>' +
        '<div class="eqcf"><label>' + esc(T('f')) + '<input type="number" data-c="f" min="20" max="20000" step="1" value="' + o.f + '"></label>' +
        (hasG(o) ? '<label>' + esc(T('g')) + '<input type="number" data-c="g" min="-18" max="18" step="0.5" value="' + o.g + '"></label>' : '') +
        '<label>Q<input type="number" data-c="q" min="0.1" max="10" step="0.1" value="' + o.q + '"></label></div>' +
        '<div class="eqca"><button type="button" class="btn ic" data-c="solo" title="' + esc(T('solo.tip')) + '" aria-label="' + esc(T('solo')) + '">' + ico('sfx') + '</button>' +
        '<button type="button" class="btn ic" data-c="on" role="switch" aria-checked="' + (o.on !== false) + '" title="' + esc(T(o.on === false ? 'enable' : 'disable')) + '" aria-label="' + esc(T(o.on === false ? 'enable' : 'disable')) + '">' + ico('check') + '</button>' +
        '<button type="button" class="btn ic" data-c="del" title="' + esc(T('del')) + '" aria-label="' + esc(T('del')) + '">' + ico('trash') + '</button></div>';
      cardWire(c, i);
    } else { c.querySelectorAll('input[data-c]').forEach(inp => { if (inp !== document.activeElement) inp.value = o[inp.dataset.c]; }); }
    c.hidden = false; const x = fx(G, o.f), y = hasG(o) ? gy(G, o.g) : gy(G, 0), cw = c.offsetWidth || 210, ch = c.offsetHeight || 90;
    let L = x + 18, Tp = y - ch / 2; if (L + cw > G.w - 4) L = x - 18 - cw; Tp = clamp(Tp, 4, G.h - ch - 4); c.style.left = Math.max(4, L) + 'px'; c.style.top = Tp + 'px';
  }
  function cardWire(c, i) {
    c.querySelector('[data-c="t"]').addEventListener('change', e => patch(i, { t: e.target.value, g: S.eq[i].g || 0 }, true, T('undo.type')));
    c.querySelectorAll('input[data-c]').forEach(inp => { inp.addEventListener('change', () => { const v = +inp.value; if (isFinite(v)) patch(i, { [inp.dataset.c]: v }, true, T('undo.set')); });
      inp.addEventListener('keydown', e => { if (e.key === 'Escape') { e.stopPropagation(); inp.blur(); } }); });
    const so = c.querySelector('[data-c="solo"]'), son = on => { if (!S.ctx || !S.ctx.live) return; if (on) { clearTimeout(S.endT); S.ctx.live(S.eq, soloOf(S.eq[i])); S.el.live.hidden = false; } else endLive(true); };
    so.addEventListener('pointerdown', e => { if (e.button === 0) { try { so.setPointerCapture(e.pointerId); } catch (x) {} son(true); so.setAttribute('aria-pressed', 'true'); } });
    ['pointerup', 'pointercancel'].forEach(n => so.addEventListener(n, () => { son(false); so.setAttribute('aria-pressed', 'false'); }));
    so.addEventListener('keydown', e => { if ((e.key === ' ' || e.key === 'Enter') && !e.repeat) { e.preventDefault(); son(true); } });
    so.addEventListener('keyup', e => { if (e.key === ' ' || e.key === 'Enter') son(false); });
    c.querySelector('[data-c="on"]').addEventListener('click', () => patch(i, { on: S.eq[i].on === false }, true, T('undo.onoff')));
    c.querySelector('[data-c="del"]').addEventListener('click', () => delBand(i));
  }

  /* ---------- 右鍵選單（TLSHARED.menuItems；class ctx＝popover 層） ---------- */
  function closeMenu() { const m = S.el && S.el.root.querySelector('.ctx'); if (m) m.remove(); }
  function menu(i, x, y) {
    closeMenu(); const o = S.eq[i], m = document.createElement('div'); m.className = 'ctx eqmenu'; m.setAttribute('role', 'menu'); S.el.root.appendChild(m);
    const items = AF().EQ_TYPES.map(t => ({ label: T('type.' + t), checked: o.t === t, run: () => patch(i, { t, g: o.g || 0 }, true, T('undo.type')) }));
    items.push('sep', { label: T(o.on === false ? 'enable' : 'disable'), run: () => patch(i, { on: o.on === false }, true, T('undo.onoff')) }, { label: T('del'), run: () => delBand(i) });
    window.TLSHARED.menuItems(m, items, closeMenu, () => focusNode(Math.min(i, S.eq.length - 1)));
    const r = S.el.root.getBoundingClientRect(); m.style.left = clamp(x - r.left, 4, r.width - 170) + 'px'; m.style.top = clamp(y - r.top, 4, Math.max(4, r.height - m.offsetHeight - 4)) + 'px';
    const f = m.querySelector('button'); if (f) f.focus();
    m.addEventListener('keydown', e => { const bs = [...m.querySelectorAll('button')], k = bs.indexOf(document.activeElement); if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); bs[(k + (e.key === 'ArrowDown' ? 1 : bs.length - 1)) % bs.length].focus(); } });
    setTimeout(() => document.addEventListener('pointerdown', function h(e) { if (!m.contains(e.target)) { closeMenu(); document.removeEventListener('pointerdown', h, true); } }, true), 0);
  }

  /* ---------- 頻譜 ---------- */
  function loadSpec() {
    const ctx = S.ctx; if (!ctx || !ctx.file) return; const fi = ctx.file(); if (!fi || !fi.file) { S.spec = null; status(T('spec.none')); return; }
    if (S.specKey === fi.file && (S.spec || S.specBusy)) { S.spec && (S.spec.shift = fi.shift || 0); return; }
    S.specKey = fi.file; S.spec = null; S.specBusy = true; status(T('spec.busy')); const my = fi.file;
    Promise.resolve(ctx.store.call('reel_edit', { op: 'spectrum', file: fi.file })).then(j => {
      if (S.specKey !== my) return; S.specBusy = false;
      if (!j || !j.ok || !j.data) { status(T('spec.err')); return; }
      const bin = atob(j.data), u = new Uint8Array(bin.length); for (let k = 0; k < bin.length; k++) u[k] = bin.charCodeAt(k);
      S.spec = { fps: j.fps, nb: j.bands, f0: j.f0, po: j.per_oct, n: j.n, u, db0: j.db0, k: j.k, shift: fi.shift || 0, avgKey: '', avg: null }; status(''); draw();
    }, () => { if (S.specKey === my) { S.specBusy = false; status(T('spec.err')); } });
  }
  function specRow() {   /* 播放頭在這段裡＝那一刻；不在＝整段平均（素材區間） */
    const sp = S.spec, ctx = S.ctx; if (!sp || !ctx) return null; const nb = sp.nb, row = new Float32Array(nb), t = ctx.store && ctx.store.view ? ctx.store.view.t : null, s = t == null ? null : ctx.srcAt(t);
    if (s != null) { const i = Math.round((s - sp.shift) * sp.fps); if (i >= 0 && i < sp.n) { for (let b = 0; b < nb; b++) row[b] = sp.u[i * nb + b] / sp.k + sp.db0; return { row, now: true }; } }
    const r = ctx.range ? ctx.range() : null, key = r ? r.join(',') : 'all';
    if (sp.avgKey !== key) { let a = 0, b = sp.n; if (r) { a = clamp(Math.floor((r[0] - sp.shift) * sp.fps), 0, sp.n); b = clamp(Math.ceil((r[1] - sp.shift) * sp.fps), a, sp.n); } if (b <= a) { a = 0; b = sp.n; }
      const acc = new Float64Array(nb); for (let i = a; i < b; i++) for (let k = 0; k < nb; k++) acc[k] += Math.pow(10, (sp.u[i * nb + k] / sp.k + sp.db0) / 10);
      sp.avg = Float32Array.from(acc, v => 10 * Math.log10(Math.max(1e-12, v / Math.max(1, b - a)))); sp.avgKey = key; }
    return { row: sp.avg, now: false };
  }
  function status(s) { if (S.el) S.el.st.textContent = s || ''; }

  /* ---------- 畫 ---------- */
  function draw() {
    if (!isOpen()) return; fit(); const G = geo(), c = S.el.cv, g = c.getContext('2d'), d = window.devicePixelRatio || 1, C = colors(); if (!G) return;
    g.setTransform(d, 0, 0, d, 0, 0); g.clearRect(0, 0, G.w, G.h);
    g.strokeStyle = C.grid; g.lineWidth = 1; g.fillStyle = C.txt; g.font = '11px ' + (getComputedStyle(document.body).getPropertyValue('--mono') || 'monospace'); g.textBaseline = 'middle';
    for (const v of GRID) { const y = Math.round(gy(G, v)) + 0.5; g.beginPath(); g.moveTo(G.L, y); g.lineTo(G.L + G.pw, y); g.stroke(); g.textAlign = 'right'; g.fillText((v > 0 ? '+' : '') + v, G.L - 6, y); }
    g.textAlign = 'center'; g.textBaseline = 'top';
    for (const f of FTICK) { const x = Math.round(fx(G, f)) + 0.5; g.beginPath(); g.moveTo(x, G.TP); g.lineTo(x, G.TP + G.ph); g.stroke(); g.fillText(f >= 1000 ? f / 1000 + 'k' : String(f), x, G.TP + G.ph + 4); }
    const N = Math.max(80, Math.round(G.pw / 3)), FR = []; for (let k = 0; k <= N; k++) FR.push(F0 * Math.pow(F1 / F0, k / N));
    const fxv = S.ctx ? S.ctx.read() : null, kb = AF().on(fxv) ? AF().knobBands(fxv) : [], act = S.eq.filter(AF().eqActive);
    const sr = specRow();   /* 頻譜（半透明色塊）：「後」＝原頻譜＋EQ 曲線＋旋鈕等化（壓縮是非線性的，不算在內） */
    if (sr) { const sp = S.spec; g.beginPath(); g.moveTo(G.L, G.TP + G.ph);
      for (let k = 0; k <= N; k++) { const f = FR[k], bi = Math.log2(f / sp.f0) * sp.po, b0 = clamp(Math.floor(bi), 0, sp.nb - 1), b1 = clamp(b0 + 1, 0, sp.nb - 1), w = clamp(bi - b0, 0, 1), v = sr.row[b0] * (1 - w) + sr.row[b1] * w + (S.view === 'post' ? AF().eqDb(act, f) + AF().eqDb(kb, f) : 0); g.lineTo(fx(G, f), sy(G, v)); }
      g.lineTo(G.L + G.pw, G.TP + G.ph); g.closePath(); const gr = g.createLinearGradient(0, G.TP, 0, G.TP + G.ph); gr.addColorStop(0, C.spec); gr.addColorStop(1, 'rgba(0,0,0,0)'); g.fillStyle = gr; g.fill(); }
    if (kb.length) { g.setLineDash([4, 4]); g.strokeStyle = C.knob; g.globalAlpha = 0.45; g.lineWidth = 1; path(g, G, FR, f => AF().eqDb(kb, f)); g.stroke(); g.setLineDash([]); g.globalAlpha = 1; }
    const glow = !reduce();
    S.eq.forEach((o, i) => { if (!AF().eqActive(o)) return; g.strokeStyle = C.band[i % 6]; g.lineWidth = i === S.sel ? 2 : 1.25; g.globalAlpha = i === S.sel ? 1 : 0.8; if (glow) { g.shadowColor = C.band[i % 6]; g.shadowBlur = 8; }
      path(g, G, FR, f => AF().bandDb(o, f)); g.stroke(); g.shadowBlur = 0; g.globalAlpha = 1; });
    g.strokeStyle = C.sum; g.lineWidth = 2.6; if (glow) { g.shadowColor = C.sum; g.shadowBlur = 6; } path(g, G, FR, f => AF().eqDb(act, f)); g.stroke(); g.shadowBlur = 0;
    if (!S.drag) nodes(); if (S.sel >= 0) card();
  }
  function path(g, G, FR, fn) { g.beginPath(); FR.forEach((f, k) => { const y = gy(G, clamp(fn(f), -GMAX - 2, GMAX + 2)); if (k) g.lineTo(fx(G, f), y); else g.moveTo(fx(G, f), y); }); }

  /* ---------- 右欄「進階」用的迷你曲線 ---------- */
  function thumb(cv, fxv) {   /* fb1201：迷你曲線自動縮放（原本固定 ±18 dB，一般只動幾 dB＝幾乎一條平線）＋曲線下淡色填滿，收合列也畫 */
    if (!cv) return; const d = window.devicePixelRatio || 1, w = cv.clientWidth || 120, h = cv.clientHeight || 32; cv.width = w * d; cv.height = h * d; const g = cv.getContext('2d'); g.setTransform(d, 0, 0, d, 0, 0); g.clearRect(0, 0, w, h);
    const eq = AF().eqOf(fxv).filter(AF().eqActive), cs = getComputedStyle(cv), pad = 3; g.strokeStyle = cs.getPropertyValue('--line2') || '#555'; g.lineWidth = 1; g.beginPath(); g.moveTo(0, Math.round(h / 2) + 0.5); g.lineTo(w, Math.round(h / 2) + 0.5); g.stroke();
    const N = 60, vs = []; let mx = 0; for (let k = 0; k <= N; k++) { const v = clamp(AF().eqDb(eq, F0 * Math.pow(F1 / F0, k / N)), -GMAX, GMAX); vs.push(v); mx = Math.max(mx, Math.abs(v)); }
    const R = clamp(Math.ceil(mx * 1.25), 6, GMAX), Y = v => h / 2 - v / R * (h / 2 - pad);
    const col = eq.length ? (cs.getPropertyValue('--accent').trim() || '#4af') : (cs.getPropertyValue('--mute').trim() || '#888');
    if (eq.length) { g.beginPath(); vs.forEach((v, k) => { const x = k / N * w, y = Y(v); if (k) g.lineTo(x, y); else g.moveTo(x, y); }); g.lineTo(w, h / 2); g.lineTo(0, h / 2); g.closePath(); g.globalAlpha = 0.16; g.fillStyle = col; g.fill(); g.globalAlpha = 1; }
    g.strokeStyle = col; g.lineWidth = 1.8; g.lineJoin = 'round'; g.beginPath(); vs.forEach((v, k) => { const x = k / N * w, y = Y(v); if (k) g.lineTo(x, y); else g.moveTo(x, y); }); g.stroke();
  }
  function presetOf(eq) { const c = JSON.stringify(AF().eqClean(eq)); for (const n of Object.keys(AF().EQ_PRESETS)) if (JSON.stringify(AF().eqClean(AF().EQ_PRESETS[n])) === c) return n; return ''; }

  window.ReelEQ = { open, close, isOpen, refresh, thumb, presetOf, ctxKey: () => S.ctx && S.ctx.key, _state: () => ({ open: isOpen(), sel: S.sel, eq: S.eq, spec: !!S.spec, specN: S.spec ? S.spec.n : 0, key: S.ctx && S.ctx.key }) };
})();
