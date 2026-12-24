/* 空白專案頁（onb2，2026-12-05）：大〔選影片〕＋「最近的影片」（影片／下載／桌面）。訪談（preview.html）與短片（reel.html）共用，只有「加進專案」的做法不同（由頁面傳進來）。
   用法：OnboardEmpty.mount(host, { call, t, add(paths)→{ok}｜{error}, pick()→paths[], mac })，回 { destroy }。
   點一下影片＝用它開始；按住 ⌘（Windows Ctrl）點、或點卡片左上的勾＝多選，選了之後下方出現〔用這 N 支開始〕；拖放保留（放開＝同「點一下」）。
   權限（macOS）：第一次先在清單上方說明一句，使用者按〔好〕才讓系統詢問；被拒只列「影片」，說明去哪開。
   樣式只用 theme.css 的 token 與 .btn；控制項 36px、圖示 SVG 16px stroke 1.6。 */
(function () {
  const svg = d => '<svg class="oe-i" viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">' + d + '</svg>';
  const IC = {
    plus: svg('<path d="M8 3v10M3 8h10"/>'),
    drop: svg('<path d="M8 2v8M5 7l3 3 3-3M3 13h10"/>'),
    help: svg('<circle cx="8" cy="8" r="6"/><path d="M6.2 6.2a1.9 1.9 0 1 1 2.7 1.7c-.6.3-.9.7-.9 1.3M8 11.6v.1"/>'),
    play: svg('<path d="M5.5 3.5v9l7-4.5z"/>'),
    check: svg('<path d="M3.5 8.5l3 3 6-6.5"/>'),
    x: svg('<path d="M4 4l8 8M12 4l-8 8"/>'),
    down: svg('<path d="M4 6.5l4 4 4-4"/>'),
    film: svg('<rect x="2.5" y="3" width="11" height="10" rx="1.5"/><path d="M6 3v10M10 3v10M2.5 6h3.5M10 6h3.5M2.5 10h3.5M10 10h3.5"/>'),
    dl: svg('<path d="M8 2.5v7M5 7l3 3 3-3M3 13h10"/>'),
    desk: svg('<rect x="2" y="3" width="12" height="8" rx="1.5"/><path d="M6 13.5h4M8 11v2.5"/>'),
    warn: svg('<path d="M8 2.6 14 13H2z"/><path d="M8 6.6v3M8 11.3v.2"/>'),
    shield: svg('<path d="M8 2l5 2v4c0 3-2.2 5-5 6-2.8-1-5-3-5-6V4z"/>'),
  };
  const SRC_IC = { movies: IC.film, downloads: IC.dl, desktop: IC.desk }, TABS = ['all', 'movies', 'downloads', 'desktop'], PAGE = 12;
  const STYLE = `
.oe { position: absolute; inset: 0; overflow: hidden; background: var(--bg); color: var(--ink); text-align: left; font-size: 15px; line-height: 1.5; }
.oe-sc { position: absolute; inset: 0; overflow: auto; box-sizing: border-box; padding: 28px 40px 96px; }
.oe.drag::after { content: ''; position: absolute; inset: 10px; border: 2px dashed var(--accent); border-radius: 12px; pointer-events: none; }
.oe-in { max-width: 1120px; margin: 0 auto; }
.oe-top { display: flex; align-items: center; gap: 18px; flex-wrap: wrap; }
.oe .btn { display: inline-flex; align-items: center; justify-content: center; gap: 8px; border: 1px solid transparent; border-radius: 8px; }
.oe .btn:hover, .oe .btn:focus-visible { border-color: var(--line2); background: var(--panel2); }
.oe .btn.pri, .oe .btn.pri:hover { background: var(--accent-fill); border-color: var(--accent-fill); color: var(--on-accent); }
.oe-pick { min-height: 44px; padding: 0 22px; font-size: 16px; font-weight: 600; gap: 8px; }
.oe-pick .oe-i { width: 18px; height: 18px; }
.oe-drop { display: inline-flex; align-items: center; gap: 8px; color: var(--mute); font-size: 14px; }
.oe-hd { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin: 28px 0 14px; }
.oe-hd h2 { margin: 0; font-size: 17px; font-weight: 600; color: var(--ink); }
.oe-q { width: 28px; height: 28px; min-height: 28px; padding: 0; display: inline-grid; place-items: center; border-radius: 50%; border: 0; background: transparent; color: var(--mute); cursor: pointer; }
.oe-q:hover, .oe-q[aria-expanded="true"] { background: var(--act-bg); color: var(--act-fg); }
.oe-sp { flex: 1; }
.oe-tabs { display: inline-flex; border: 1px solid var(--line2); border-radius: 999px; padding: 1px; }
.oe-tabs button { min-height: 32px; padding: 0 14px; border: 0; border-radius: 999px; background: transparent; color: var(--text2); font: inherit; font-size: 14px; cursor: pointer; }
.oe-tabs button:hover { color: var(--ink); }
.oe-tabs button[aria-selected="true"] { background: var(--act-bg); color: var(--act-fg); }
.oe-help { margin: -4px 0 14px; padding: 10px 14px; border-radius: 8px; background: var(--panel2); color: var(--text2); font-size: 14px; }
.oe-note { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; margin: 0 0 16px; padding: 10px 14px; border-radius: 8px; background: var(--panel2); border: 1px solid var(--line); color: var(--text2); font-size: 14px; }
.oe-note .oe-i { color: var(--accent); flex: none; }
.oe-note:not(.warn) { padding: 0; background: transparent; border: 0; color: var(--mute); }   /* 權限說明：一行灰字＋文字鈕，不畫框 */
.oe-note span { flex: 1 1 18em; }
.oe-note.warn .oe-i { color: var(--warn); }
.oe-wnv { display: inline-flex; align-items: center; gap: 6px; font-size: 14px; color: var(--text2); cursor: pointer; } .oe-wnv input { width: 16px; height: 16px; margin: 0; accent-color: var(--accent-fill); }
.oe-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 16px; }
.oe-card { position: relative; border-radius: 10px; }
.oe-main { display: block; width: 100%; padding: 0; border: 0; background: transparent; color: inherit; font: inherit; text-align: left; cursor: pointer; border-radius: 10px; }
.oe-th { position: relative; isolation: isolate; aspect-ratio: 16 / 9; border-radius: 10px; overflow: hidden; background: #0c0c0d; border: 1px solid var(--line); display: grid; place-items: center; color: var(--mute); }
.oe-th img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: contain; display: block; }
.oe-dur { position: absolute; right: 6px; bottom: 6px; padding: 1px 6px; border-radius: 4px; background: rgba(0,0,0,.66); color: #fff; font: 12px/18px var(--mono); }
.oe-go { position: absolute; left: 50%; top: 50%; transform: translate(-50%, -50%); display: none; align-items: center; gap: 6px; min-height: 32px; padding: 0 14px; border-radius: 999px; background: var(--accent-fill); color: var(--on-accent); font-size: 14px; white-space: nowrap; pointer-events: none; }
.oe-card:hover .oe-go, .oe-main:focus-visible .oe-go { display: inline-flex; }
.oe.multi .oe-go { display: none !important; }
.oe-main:hover .oe-th { border-color: var(--line2); }
.oe-main:focus-visible { outline: 2px solid var(--focus); outline-offset: 2px; }
.oe-card.on .oe-th { border-color: var(--accent); box-shadow: 0 0 0 2px var(--accent); }
.oe-nm { margin: 8px 2px 0; font-size: 14px; color: var(--ink); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.oe-meta { margin: 2px 2px 0; display: flex; align-items: center; gap: 5px; font-size: 13px; color: var(--mute); white-space: nowrap; overflow: hidden; }
.oe-meta .oe-i { width: 14px; height: 14px; flex: none; }
.oe-chk { position: absolute; left: 8px; top: 8px; width: 28px; height: 28px; min-height: 28px; padding: 0; display: none; place-items: center; border-radius: 50%; border: 1.5px solid #fff; background: rgba(0,0,0,.5); color: transparent; cursor: pointer; }
.oe-card:hover .oe-chk, .oe-chk:focus-visible, .oe.multi .oe-chk { display: grid; }
.oe-chk:focus-visible { outline: 2px solid var(--focus); outline-offset: 2px; }
.oe-chk[aria-pressed="true"] { background: var(--accent-fill); border-color: var(--accent-fill); color: #fff; }
.oe-more { display: flex; width: fit-content; margin: 22px auto 0; }
.oe-empty { padding: 36px 0; text-align: center; color: var(--mute); }
.oe-bar { position: absolute; left: 0; right: 0; bottom: 0; padding: 12px 40px; display: flex; align-items: center; justify-content: center; gap: 10px; background: var(--panel); border-top: 1px solid var(--line); }
.oe-bar[hidden] { display: none; }
.oe-err { margin: 12px 0 0; color: var(--bad); font-size: 14px; }
.oe.busy .oe-in, .oe.busy .oe-bar { opacity: .5; pointer-events: none; }
.oe-busy { position: sticky; top: 0; z-index: var(--z-panel); text-align: center; color: var(--text2); }
`;
  function injectCss() { if (document.getElementById('oeCss')) return; const s = document.createElement('style'); s.id = 'oeCss'; s.textContent = STYLE; document.head.append(s); }
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const p2 = n => (n < 10 ? '0' : '') + n;
  function fmtDur(s) { s = Math.round(s || 0); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60); return h ? h + ':' + p2(m) + ':' + p2(s % 60) : m + ':' + p2(s % 60); }

  const NOWARN_K = 'atro.onb.noCleanWarn';   /* N4：勾了「不再提醒」就記在這台（localStorage；讀寫失敗＝照常提醒） */
  const noWarn = () => { try { return localStorage.getItem(NOWARN_K) === '1'; } catch (e) { return false; } };
  function mount(host, o) {
    injectCss(); const t = o.t, call = o.call, KEY = o.mac ? '⌘' : 'Ctrl';
    const st = { items: [], asked: true, denied: [], tab: 'all', shown: PAGE, sel: new Set(), loading: true, busy: false, helpOpen: false, err: '', gone: false, warn: null };
    host.classList.add('oe'); host.innerHTML = '<div class="oe-sc"><div class="oe-in"></div></div><div class="oe-bar" hidden></div>';
    const sc = host.firstChild, inn = sc.firstChild, bar = host.lastChild, thumbs = new Map();
    const io = 'IntersectionObserver' in window ? new IntersectionObserver(es => { for (const e of es) if (e.isIntersecting) { io.unobserve(e.target); loadThumb(e.target); } }, { root: sc, rootMargin: '200px' }) : null;
    function loadThumb(el) {
      const p = el.dataset.p; if (thumbs.has(p)) return fillThumb(el, thumbs.get(p));
      Promise.resolve(call('recent_thumb', { path: p })).then(r => { thumbs.set(p, r || {}); if (!st.gone) fillThumb(el, r || {}); }).catch(() => {});
    }
    function fillThumb(el, r) {
      if (!el.isConnected) { const q = host.querySelector('.oe-th[data-p="' + CSS_ESC(el.dataset.p) + '"]'); if (!q) return; el = q; }
      if (r.url && !el.querySelector('img')) { const im = new Image(); im.alt = ''; im.draggable = false; im.src = r.url; el.prepend(im); const f = el.querySelector('.oe-i'); if (f) f.remove(); }
      if (r.dur && !el.querySelector('.oe-dur')) { const d = document.createElement('span'); d.className = 'oe-dur'; d.textContent = fmtDur(r.dur); el.append(d); }
    }
    const CSS_ESC = s => (window.CSS && window.CSS.escape) ? window.CSS.escape(s) : String(s).replace(/["\\]/g, '\\$&');
    function when(ms) {
      const d = new Date(ms), n = new Date(), tm = p2(d.getHours()) + ':' + p2(d.getMinutes()), day0 = x => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime(), diff = Math.round((day0(n) - day0(d)) / 864e5);
      return diff === 0 ? t('onboard.empty.today', { t: tm }) : diff === 1 ? t('onboard.empty.yesterday', { t: tm }) : t('onboard.empty.date', { m: d.getMonth() + 1, d: d.getDate() });
    }
    const visible = () => st.items.filter(x => st.tab === 'all' || x.src === st.tab);
    function render() {
      if (st.gone) return;
      const all = visible(), list = all.slice(0, st.shown), multi = st.sel.size > 0;
      host.classList.toggle('multi', multi); host.classList.toggle('busy', st.busy);
      let h = '<div class="oe-top"><button type="button" class="btn pri oe-pick">' + IC.plus + '<span>' + esc(t('onboard.empty.pick')) + '</span></button><span class="oe-drop">' + IC.drop + esc(t('onboard.empty.drop')) + '</span></div>';
      h += '<div class="oe-hd"><h2>' + esc(t('onboard.empty.recent')) + '</h2><button type="button" class="oe-q" aria-expanded="' + st.helpOpen + '" title="' + esc(t('onboard.empty.helpTip')) + '" aria-label="' + esc(t('onboard.empty.helpTip')) + '">' + IC.help + '</button><span class="oe-sp"></span>'
        + '<div class="oe-tabs" role="tablist" aria-label="' + esc(t('onboard.empty.tabs')) + '">' + TABS.map(k => '<button type="button" role="tab" data-tab="' + k + '" aria-selected="' + (st.tab === k) + '">' + esc(t('onboard.empty.tab.' + k)) + '</button>').join('') + '</div></div>';
      if (st.warn) h += '<div class="oe-note warn oe-w" role="alert">' + IC.warn + '<span>' + esc(t('onboard.empty.warn.' + st.warn.k)) + '</span><label class="oe-wnv"><input type="checkbox" class="oe-wnv-c"> ' + esc(t('onboard.empty.warn.never')) + '</label><button type="button" class="btn pri oe-wgo">' + esc(t('onboard.empty.warn.go')) + '</button><button type="button" class="btn oe-wno">' + esc(t('onboard.empty.warn.cancel')) + '</button></div>';
      if (st.helpOpen) h += '<div class="oe-help">' + esc(t('onboard.empty.help', { key: KEY })) + '</div>';
      if (!st.asked) h += '<div class="oe-note"><span>' + esc(t('onboard.empty.perm.why')) + '</span><button type="button" class="btn oe-ask">' + esc(t('onboard.empty.perm.go')) + '</button></div>';
      else if (st.denied.length) h += '<div class="oe-note warn">' + IC.shield + '<span>' + esc(t('onboard.empty.perm.denied')) + '</span><button type="button" class="btn oe-open">' + esc(t('onboard.empty.perm.open')) + '</button></div>';
      if (st.loading) h += '<div class="oe-empty">' + esc(t('onboard.empty.loading')) + '</div>';
      else if (!list.length) h += '<div class="oe-empty">' + esc(t(st.tab === 'all' ? 'onboard.empty.none' : 'onboard.empty.noneTab')) + '</div>';
      else {
        h += '<div class="oe-grid">' + list.map(x => '<div class="oe-card' + (st.sel.has(x.path) ? ' on' : '') + '"><button type="button" class="oe-main" data-p="' + esc(x.path) + '" title="' + esc(x.name) + '"><div class="oe-th" data-p="' + esc(x.path) + '">' + IC.film + '<span class="oe-go">' + IC.play + esc(t('onboard.empty.use')) + '</span></div><div class="oe-nm">' + esc(x.name) + '</div><div class="oe-meta">' + SRC_IC[x.src] + '<span>' + esc(t('onboard.empty.tab.' + x.src)) + ' · ' + esc(when(x.mtime)) + '</span></div></button>'
          + '<button type="button" class="oe-chk" data-p="' + esc(x.path) + '" aria-pressed="' + st.sel.has(x.path) + '" title="' + esc(t('onboard.empty.select', { name: x.name })) + '" aria-label="' + esc(t('onboard.empty.select', { name: x.name })) + '">' + IC.check + '</button></div>').join('') + '</div>';
        if (all.length > list.length) h += '<button type="button" class="btn oe-more">' + IC.down + '<span>' + esc(t('onboard.empty.more')) + '</span></button>';
      }
      if (st.err) h += '<div class="oe-err" role="alert">' + esc(st.err) + '</div>';
      if (st.busy) h = '<div class="oe-busy">' + esc(t('onboard.empty.adding')) + '</div>' + h;
      const keep = sc.scrollTop; inn.innerHTML = h; sc.scrollTop = keep;
      bar.hidden = !multi; bar.innerHTML = multi ? '<button type="button" class="btn pri oe-start">' + IC.play + '<span>' + esc(t('onboard.empty.useN', { n: st.sel.size })) + '</span></button><button type="button" class="btn oe-clr" title="' + esc(t('onboard.empty.clear')) + '" aria-label="' + esc(t('onboard.empty.clear')) + '">' + IC.x + '</button>' : '';
      for (const el of inn.querySelectorAll('.oe-th')) { if (thumbs.has(el.dataset.p)) fillThumb(el, thumbs.get(el.dataset.p)); else if (io) io.observe(el); else loadThumb(el); }
    }
    function riskOf(paths) {   /* 選的影片裡有放在「下載」「桌面」的（只認最近清單帶來源的；選影片、拖進來的沒有來源就不提醒） */
      const sr = new Set(st.items.filter(x => paths.includes(x.path) && (x.src === 'downloads' || x.src === 'desktop')).map(x => x.src)); return sr.size === 2 ? 'both' : sr.has('downloads') ? 'downloads' : sr.has('desktop') ? 'desktop' : '';
    }
    function start(paths) {   /* N4：影片在下載／桌面＝先提醒一句（不自動複製）；使用者按〔還是用〕才加進專案 */
      if (st.busy || !paths.length) return; const k = noWarn() ? '' : riskOf(paths);
      if (k) { st.warn = { paths, k }; render(); const b = host.querySelector('.oe-wgo'); if (b) b.focus({ preventScroll: true }); return; }
      return go(paths);
    }
    async function go(paths) {
      if (st.busy || !paths.length) return; st.warn = null; st.busy = true; st.err = ''; render();
      let r = null; try { r = await o.add(paths); } catch (e) { r = { error: String(e && e.message || e) }; }
      if (st.gone) return;
      if (r && (r.canceled || r.busy)) { st.busy = false; render(); return; }   /* dropfix：確認素材對應按取消＝回到清單，不算失敗 */
      if (!r || r.error || r.ok === false) { st.busy = false; st.err = t('onboard.empty.fail', { msg: (r && r.error) || '' }); render(); }
    }
    async function load(ask) {
      let r = null; try { r = await call('recent_list', ask ? { ask: true, mode: o.mode } : { mode: o.mode }); } catch (e) {}
      if (st.gone) return; r = r || {}; st.items = r.items || []; st.denied = r.denied || []; st.asked = r.asked !== false; st.loading = false; st.shown = PAGE; render();
    }
    inn.addEventListener('click', ev => {
      const q = ev.target.closest('button'); if (!q) return;
      if (q.classList.contains('oe-wgo')) { const c = inn.querySelector('.oe-wnv-c'); if (c && c.checked) { try { localStorage.setItem(NOWARN_K, '1'); } catch (e) {} } const ps = st.warn && st.warn.paths; if (ps) go(ps); return; }
      if (q.classList.contains('oe-wno')) { st.warn = null; render(); return; }
      if (q.classList.contains('oe-pick')) { Promise.resolve(o.pick()).then(ps => { if (ps && ps.length) start(ps); }); return; }
      if (q.classList.contains('oe-q')) { st.helpOpen = !st.helpOpen; render(); return; }
      if (q.dataset.tab) { st.tab = q.dataset.tab; st.shown = PAGE; render(); return; }
      if (q.classList.contains('oe-ask')) { st.loading = true; render(); load(true); return; }
      if (q.classList.contains('oe-open')) { call('recent_perm_open', {}); return; }
      if (q.classList.contains('oe-more')) { st.shown += PAGE; render(); return; }
      if (q.classList.contains('oe-chk')) { const p = q.dataset.p; st.sel.has(p) ? st.sel.delete(p) : st.sel.add(p); render(); const b = inn.querySelector('.oe-chk[data-p="' + CSS_ESC(p) + '"]'); if (b && ev.detail === 0) b.focus({ preventScroll: true }); return; }
      if (q.classList.contains('oe-main')) { const p = q.dataset.p;
        if ((o.mac ? ev.metaKey : ev.ctrlKey) || st.sel.size) { st.sel.has(p) ? st.sel.delete(p) : st.sel.add(p); render(); const b = inn.querySelector('.oe-main[data-p="' + CSS_ESC(p) + '"]'); if (b && ev.detail === 0) b.focus({ preventScroll: true }); }
        else start([p]); }
    });
    bar.addEventListener('click', ev => { const q = ev.target.closest('button'); if (!q) return;
      if (q.classList.contains('oe-start')) { const ps = st.items.filter(x => st.sel.has(x.path)).map(x => x.path); start(ps); }
      else if (q.classList.contains('oe-clr')) { st.sel.clear(); render(); } });
    /* 拖放：放開＝跟〔選影片〕同一條路；擋掉頁面原本的拖放處理，免得同一批檔加兩次 */
    const hasFiles = e => e.dataTransfer && Array.from(e.dataTransfer.types || []).includes('Files');
    host.addEventListener('dragover', e => { if (!hasFiles(e)) return; e.preventDefault(); e.stopPropagation(); e.dataTransfer.dropEffect = 'copy'; host.classList.add('drag'); });
    host.addEventListener('dragleave', e => { if (!host.contains(e.relatedTarget)) host.classList.remove('drag'); });
    host.addEventListener('drop', e => { if (!hasFiles(e)) return; e.preventDefault(); e.stopPropagation(); host.classList.remove('drag');
      const ps = Array.from(e.dataTransfer.files).map(f => (window.APP && window.APP.pathOf ? window.APP.pathOf(f) : f.path)).filter(Boolean).map(x => x.replace(/\\/g, '/')); start(ps); });
    render(); load(false);
    return { destroy() { st.gone = true; if (io) io.disconnect(); host.classList.remove('oe', 'multi', 'busy', 'drag'); } };
  }
  window.OnboardEmpty = { mount };
})();
