/* 外掛面板（H2 第一期，2026-11-28）：短片頁（reel.html 左欄「外掛」抽屜＝reel.features）與訪談頁（preview.html 分頁＝talk.features）共用。
   規格：knowledge/設計_外掛_H2.md §1.3／§2／§4；knowledge/外掛開發說明.md。載入／驗證／執行在主程序（desktop/plugins.js），這裡只畫面板、接參數管線、套用 L1 回傳的動作。
   三塊：① createPipe＝U3「參數不換檔」管線（live 參數 ≤15 次／秒、放開補送；非 live 放開 250 ms 後才套用）
         ② applyOps＝L1 回應的動作（一次回應＝一個復原點；只收白名單指令）；reelHost／talkHost＝兩個版面的轉接
         ③ mount＝畫面（icon 優先、說明收進小問號、文字全走字串表 plugin.*；管理頁、使用說明頁、草稿預覽）
   純邏輯（①②與 host 路徑存取）不碰 DOM，tests/test_plugins_panel.js 用假 store 驗證。 */
(function (root, factory) { if (typeof module === 'object' && module.exports) module.exports = factory(); else root.PluginPanel = factory(); })(typeof self !== 'undefined' ? self : this, function () {
  'use strict';
  const LIVE_MS = 1000 / 15, SETTLE_MS = 250;
  const isObj = v => !!v && typeof v === 'object' && !Array.isArray(v);
  const clone = v => v === undefined ? undefined : JSON.parse(JSON.stringify(v));
  const r3 = v => Math.round(v * 1000) / 1000;
  const getIn = (o, p) => p.split('.').reduce((a, k) => (a == null ? undefined : a[k]), o);
  const nest = (p, v) => p.split('.').reverse().reduce((a, k) => ({ [k]: a }), v);

  /* ① 參數管線。o：{ live, send(v) 只送參數不寫檔, preview(v) 拖動中更新數字, commit(v) 寫進資料（進復原）, now(), setT(fn, ms), clrT(id) } */
  function createPipe(o) {
    let last = -1e9, pending = null, tLive = null, tSet = null, sent, hasPending = false; const st = { sends: 0, commits: 0 };
    const flushLive = () => { tLive = null; if (hasPending) { const v = pending; hasPending = false; last = o.now(); sent = v; st.sends++; o.send(v); } };
    const cancel = () => { if (tLive != null) { o.clrT(tLive); tLive = null; } if (tSet != null) { o.clrT(tSet); tSet = null; } };
    return {
      stats: st,
      input(v) {
        if (o.preview) o.preview(v);
        if (tSet != null) { o.clrT(tSet); tSet = null; }   /* 連續動＝只做最後一次 */
        if (!o.live) return;
        pending = v; hasPending = true; const dt = o.now() - last;
        if (dt >= LIVE_MS && tLive == null) flushLive(); else if (tLive == null) tLive = o.setT(flushLive, Math.max(1, LIVE_MS - dt));
      },
      release(v) {
        if (o.live) {
          if (tLive != null) { o.clrT(tLive); tLive = null; } hasPending = false;
          if (sent !== v) { sent = v; st.sends++; o.send(v); }   /* 放開補送最後一次精確值 */
          st.commits++; o.commit(v); sent = undefined; return;
        }
        if (tSet != null) o.clrT(tSet);
        tSet = o.setT(() => { tSet = null; st.commits++; o.commit(v); }, SETTLE_MS);
      },
      cancel
    };
  }

  /* ② 動作套用：host.group(label, fn) 把 fn 裡同步做的編輯收成一個復原點；host.exec(op) 同步或回 Promise。回 { ok, done, failed:[{op,error}] } */
  async function applyOps(host, ops, label) {
    const list = (ops || []).filter(o => isObj(o) && typeof o.cmd === 'string'); const failed = []; let done = 0;
    if (!list.length) return { ok: true, done: 0, failed };
    const pend = [];
    const one = op => { try { const r = host.exec(op); if (r && typeof r.then === 'function') pend.push(r.then(x => note(op, x), e => note(op, { error: String(e && e.message || e) }))); else note(op, r); } catch (e) { note(op, { error: String(e && e.message || e) }); } };
    const note = (op, r) => { if (r === false || (r && typeof r === 'object' && r.error)) failed.push({ op, error: (r && r.error) || 'failed' }); else done++; };
    const g = host.group ? host.group(label, () => { for (const op of list) one(op); }) : (list.forEach(one), undefined);
    if (g && typeof g.then === 'function') await g; await Promise.all(pend);
    return { ok: !failed.length, done, failed };
  }

  /* 片段欄位存取（reel）：clip.color.X 與 clip.gain ↔ story 片段（跟右欄 inspector 的 coNow／setCo 同一套規則：全預設就刪掉 color 欄） */
  const COL_DEF = { brightness: 0, contrast: 1, saturation: 1, temp: 0, tint: 0, exposure: 0, highlights: 0, shadows: 0, whites: 0, blacks: 0, vibrance: 0, vignette: 0 };   /* col1：預設值＝core/color_params.json（tests/test_color_grade.py 核對） */
  const COL_NEW = ['temp', 'tint', 'exposure', 'highlights', 'shadows', 'whites', 'blacks', 'vibrance', 'vignette'];
  const FXD = { low: 2, bright: 3, dyn: 2, nr: 1 };   /* aud1 人聲優化旋鈕預設（＝core/reel_audio.FX_DEF＝TLSHARED.AUDFX.DEF；tests/test_plugins.js 對拍）；沒動過不寫欄位 */
  function fxPut(c, f) { const o = {}; for (const k of Object.keys(FXD)) { const v = f[k]; if (v != null && v !== FXD[k]) o[k] = v; } if (f.eq) o.eq = f.eq; if (f.deess != null) o.deess = f.deess; if (f.base != null) o.base = f.base; /* 新每軌預設 ⑥（base:6＋去齒音）跟著原本的 audio_fx 留著，不然聲音跳回舊表 */ if (f.on === true) c.audio_fx = Object.assign({ on: true }, o); else if (Object.keys(o).length) c.audio_fx = Object.assign({ on: false }, o); else delete c.audio_fx; }
  /* aud2 弧線 EQ：clip.audio_fx.eq.preset（enum eq.presets）與 clip.audio_fx.eq.<1～6>.<f|g|q>。資料規則＝TLSHARED.AUDFX（eqClean：跟預設 6 段一樣＝不存）；
     node 測試沒有 TLSHARED＝退回 EQD（＝AUDFX.EQ_DEF，tests/test_plugins.js 對拍）、照原值存。 */
  const EQD = [{ t: 'hp', f: 70, q: 0.71, on: false }, { t: 'ls', f: 150, g: 0, q: 0.71 }, { t: 'bell', f: 300, g: 0, q: 1 }, { t: 'bell', f: 630, g: 0, q: 1.4 }, { t: 'bell', f: 3000, g: 0, q: 1 }, { t: 'hs', f: 8000, g: 0, q: 0.71 }];
  const eqA = () => (typeof window !== 'undefined' && window.TLSHARED && window.TLSHARED.AUDFX) || null;
  const eqBands = f => { const A = eqA(); return A ? A.eqOf(f) : (Array.isArray(f.eq) && f.eq.length ? f.eq : EQD).map(b => Object.assign({}, b)); };
  const eqSave = (f, bands) => { const A = eqA(), e = A ? A.eqClean(bands) : bands; if (e) f.eq = e; else delete f.eq; };
  function eqGet(f, k) {
    const A = eqA(); if (k === 'preset') { if (!A) return f.eq ? 'custom' : 'flat'; const cur = JSON.stringify(A.eqClean(f.eq)); for (const n of Object.keys(A.EQ_PRESETS)) if (JSON.stringify(A.eqClean(A.EQ_PRESETS[n])) === cur) return n; return 'custom'; }
    const m = /^(\d)\.(f|g|q)$/.exec(k), b = m && eqBands(f)[+m[1] - 1], d = m && EQD[+m[1] - 1]; if (!m) return 0; const v = b ? b[m[2]] : d ? d[m[2]] : 0; return Number.isFinite(+v) && v != null ? +v : 0;
  }
  function eqSet(f, k, v) {
    const A = eqA(); if (k === 'preset') { if (A && A.EQ_PRESETS[v]) eqSave(f, JSON.parse(JSON.stringify(A.EQ_PRESETS[v]))); return; }
    const m = /^(\d)\.(f|g|q)$/.exec(k); if (!m) return; const B = eqBands(f), i = +m[1] - 1; if (!B[i]) return; B[i][m[2]] = +v; if (m[2] === 'g' && B[i].on === false && +v !== 0) delete B[i].on; eqSave(f, B);
  }
  function clipGet(c, path) {
    if (path === 'clip.gain') return Number(c.gain_db) || 0;
    if (path.indexOf('clip.audio_fx.eq.') === 0) return eqGet(c.audio_fx || {}, path.slice('clip.audio_fx.eq.'.length));
    if (path.indexOf('clip.audio_fx.') === 0) { const k = path.slice('clip.audio_fx.'.length), f = c.audio_fx || {}; return k === 'on' ? f.on === true : (Number.isFinite(+f[k]) && f[k] != null ? +f[k] : FXD[k]); }
    const k = path.slice('clip.color.'.length), o = c.color || {};
    if (k === 'preset') return o.preset || 'none'; const v = Number(o[k]); return isFinite(v) && o[k] != null ? v : COL_DEF[k];
  }
  function clipSet(c, path, v) {
    if (path.indexOf('clip.audio_fx.eq.') === 0) { const f = Object.assign({}, c.audio_fx || {}); eqSet(f, path.slice('clip.audio_fx.eq.'.length), v); fxPut(c, f); return; }
    if (path.indexOf('clip.audio_fx.') === 0) { const k = path.slice('clip.audio_fx.'.length), f = Object.assign({}, c.audio_fx || {}); if (k === 'on') f.on = !!v; else f[k] = Math.round(v); fxPut(c, f); return; }
    if (path === 'clip.gain') { v = Math.round(v * 2) / 2; if (v === 0) delete c.gain_db; else c.gain_db = v; return; }
    const k = path.slice('clip.color.'.length), o = Object.assign({ preset: 'none', brightness: 0, contrast: 1, saturation: 1 }, c.color || {});
    o[k] = k === 'preset' ? v : r3(v);
    const T = typeof window !== 'undefined' && window.TLSHARED && window.TLSHARED.colorClean;   /* col1：跟右欄同一套（新欄位、on、look 都留著） */
    if (T) { const n = T(o); if (n) c.color = n; else delete c.color; return; }
    const n = { preset: o.preset, brightness: r3(o.brightness), contrast: r3(o.contrast), saturation: r3(o.saturation) };
    COL_NEW.forEach(x => { if (Math.abs(Number(o[x]) || 0) >= 0.0005) n[x] = r3(o[x]); });
    if (o.on === false) n.on = false; if (o.look && o.look.lut) n.look = o.look;
    if (n.preset === 'none' && Math.abs(n.brightness) < 0.005 && Math.abs(n.contrast - 1) < 0.005 && Math.abs(n.saturation - 1) < 0.005 && !COL_NEW.some(x => x in n) && !n.look) delete c.color; else c.color = n;
  }

  /* reel 轉接。store＝reel/shell.js 的 store；P＝plugin_params.json（白名單）；deps.t＝字串表 */
  function reelHost(store, P, deps) {
    deps = deps || {}; const T = deps.t || (k => k), byPath = new Map(P.params.map(p => [p.path, p]));
    const ids = scope => scope === 'all' ? store.story.map(c => c.id) : store.selected();
    const sets = () => (store.settings && store.settings()) || {};
    const label = (path, v) => T('plugin.undo.set', { name: T('plugin.param.' + path), v: typeof v === 'number' ? String(r3(v)) : String(v) });
    const host = {
      kind: 'reel', slot: 'reel.features',
      projectDir: () => (store.data && (store.data.dir || store.data.project_dir)) || (store.project && store.project.dir) || '',
      hasTarget: (path, scope) => /^clip\./.test(path) ? ids(scope).length > 0 : !!store.data,
      get(path, scope) {
        const d = byPath.get(path); if (!d) return undefined;
        if (/^clip\./.test(path)) { const id = ids(scope)[0], c = id && store.story.find(x => x.id === id); return c ? clipGet(c, path) : d.default; }
        const v = getIn(sets(), path.replace(/^settings\./, '')); return v === undefined ? d.default : v;
      },
      live(path, v, scope) { if (!/^clip\.color\./.test(path) || scope === 'all') return false; const k = path.slice('clip.color.'.length); for (const id of ids('selected').slice(0, 8)) store.run('color.live', id, { [k]: v }); return true; },
      commit(path, v, scope, lab) {
        const d = byPath.get(path); if (!d) return false; v = clampTo(d, v); lab = lab || label(path, v);
        if (/^clip\./.test(path)) { const want = new Set(ids(scope)); if (!want.size) return false; return store.edit(lab, st => { for (const c of st) if (want.has(c.id)) clipSet(c, path, v); }, { merge: 'plg:' + path + ':' + scope }); }
        if (path === 'settings.export.preset') { store.setSettings(nest(path.replace(/^settings\./, ''), v), lab); return true; }   /* 輸出預設不在復原記錄裡（設定頁同） */
        return store.editSettings(lab, nest(path.replace(/^settings\./, ''), v));
      },
      group: (lab, fn) => store.batch(lab, fn),
      exec(op) {
        const a = op.args || {};
        switch (op.cmd) {
          case 'reel.seek': store.setTime(Math.max(0, Number(a.t) || 0)); return { ok: true };
          case 'reel.select': { const want = (a.ids || []).filter(id => store.clip(id)); if (want.length > 1) store.selectMany(want); else store.select(want.length ? 'story' : null, want[0]); return { ok: true }; }
          case 'reel.set_param': { const d = byPath.get(a.path); if (!d || d.layout !== 'reel') return { error: 'path' }; host.commit(a.path, a.value, a.scope === 'all' ? 'all' : 'selected'); return { ok: true }; }
          case 'reel.target': store.setTarget(a.seconds); return { ok: true };
          case 'reel.music_add': return store.addMusic(a.file);
          case 'reel.apply_to_all': return applyToAll(a.paths || []);
        }
        return { error: 'unknown ' + op.cmd };
      }
    };
    /* 〔套到全部片段〕：把「選中片段」目前的值（paths＝路徑前綴，例 clip.color）複製給每個片段，一次、一個復原點 */
    function applyToAll(paths) {
      const sid = store.selected()[0], src = sid && store.story.find(x => x.id === sid); if (!src) return { error: T('plugin.noSel') };
      const ps = P.params.filter(d => /^clip\./.test(d.path) && paths.some(p => d.path === p || d.path.startsWith(p + '.')));
      const ok = store.edit(T('plugin.undo.all'), st => { for (const c of st) for (const d of ps) clipSet(c, d.path, clipGet(src, d.path)); });
      return ok ? { ok: true } : { ok: true, same: true };
    }
    host.snapshot = () => buildReelSnapshot(store);
    host.selection = () => ({ clips: store.selected(), t: (store.view && store.view.t) || 0 });
    host.fingerprint = () => fp(host.projectDir());
    host.seekTo = t => host.exec({ cmd: 'reel.seek', args: { t } });
    return host;
  }
  const clampTo = (d, v) => d.type === 'number' ? Math.min(d.range[1], Math.max(d.range[0], Number(v))) : v;
  function fp(s) { let h = 5381; s = String(s || ''); for (let i = 0; i < s.length; i++) h = ((h * 33) ^ s.charCodeAt(i)) >>> 0; return h.toString(16); }
  /* 公開 snapshot 格式 v1（外掛看得懂的版本；exp12 起多帶 targets（勾選平台的安全框與長度，可選欄位）；不帶內部分析快取、不帶 logic.json）：片段時間（成片秒）、設定、音樂（檔名只給 basename）。改格式要升 format */
  function buildReelSnapshot(store) {
    let t = 0; const clips = [];
    for (const c of store.story || []) {
      const dur = store.clipDur ? store.clipDur(c) : Math.max(0, ((c.out_s || 0) - (c.in_s || 0)) / (c.speed || 1)), tin = c.trans_in && c.trans_in.type === 'dissolve' ? Math.min(Number(c.trans_in.dur) || 0, t) : 0;
      const st = Math.max(0, t - tin); clips.push({ id: c.id, source: c.source || c.media || '', start_s: r3(st), dur_s: r3(dur), in_s: r3(c.in_s || 0), out_s: r3(c.out_s || 0), speed: c.speed || 1, mute: !!c.mute, gain_db: Number(c.gain_db) || 0, caption: typeof c.caption === 'string' ? c.caption : '' }); t = st + dur;
    }
    const s = (store.settings && store.settings()) || {}, d = store.data || {};
    return { format: 1, kind: 'reel', total_s: r3(store.total ? store.total() : t), output: { width: 1080, height: 1920 }, clips,
      music: (d.music || []).map(m => ({ id: m.id, file: String(m.file || '').split(/[\\/]/).pop(), start_s: m.start_s || 0, in_s: m.in_s || 0, dur_s: typeof m.dur === 'number' ? m.dur : undefined, kind: m.kind || 'music', gain_db: m.gain_db || 0, mute: !!m.mute })),
      settings: { captions: clone(s.captions || {}), audio: clone(s.audio || {}), export: clone(s.export || {}) },
      targets: snapTargets(s, d) };   /* exp12（v1 加欄位，舊外掛不讀不受影響）：勾選平台的規格 {鍵: {name, safe, limits}}，數字來自 core/export_presets.json，外掛不用自己抄 */
  }
  function snapTargets(s, d) {
    const P = d.presets && d.presets.targets, ex = s.export || {}, pl = Array.isArray(ex.platforms) ? ex.platforms : [ex.preset || 'ig'], o = {};
    if (P) for (const k of pl) if (P[k] && P[k].safe) o[k] = { name: P[k].name, safe: clone(P[k].safe), limits: clone(P[k].limits || {}) };
    return o;
  }

  /* talk 轉接：全部走 CMD（訪談的指令登錄表，plugin:true 才能叫） */
  function talkHost(CMD, P, deps) {
    deps = deps || {}; const byPath = new Map(P.params.map(p => [p.path, p]));
    const run = (id, a) => CMD.run(id, a).then(r => { if (!r.ok) return { error: r.error }; return r.result == null ? { ok: true } : r.result; });
    const host = {
      kind: 'talk', slot: 'talk.features', cache: {},
      projectDir: () => deps.projectDir ? deps.projectDir() : '',
      hasTarget: () => true,
      get(path) { const d = byPath.get(path); if (!d) return undefined; return host.cache[path] !== undefined ? host.cache[path] : d.default; },
      async refresh() { const c = await CMD.run('tx.captionsStyle', {}); if (c.ok && c.result && c.result.preset) host.cache['talk.captions.preset'] = c.result.preset; const s = await CMD.run('state.get', {}); if (s.ok && s.result && typeof s.result.vol === 'number') host.cache['talk.audio.volume'] = s.result.vol; },
      live() { return false },
      commit(path, v) { const d = byPath.get(path); if (!d) return false; v = clampTo(d, v); host.cache[path] = v; return run(d.apply, path === 'talk.audio.volume' ? { v } : { preset: v }); },
      group: (lab, fn) => fn(),
      exec(op) { return run(op.cmd, op.args || {}); },
      snapshot: async () => { const r = await CMD.run('state.clips', {}); return { format: 1, kind: 'talk', clips: r.ok ? (r.result || []).map(c => ({ id: c.id, camera: c.camera, start_s: c.tl_s, dur_s: c.dur_s })) : [] }; },
      selection: () => ({ clips: [], t: 0 }), fingerprint: () => fp(host.projectDir()),
      seekTo: t => host.exec({ cmd: 'tl.seek', args: { t } })
    };
    return host;
  }

  /* ③ 畫面 -------------------------------------------------------------------------------- */
  const ICONS = {
    palette: '<path d="M8 2.2a5.8 5.8 0 1 0 0 11.6c.9 0 1.3-.6 1-1.4-.3-.8.1-1.6 1-1.6h1.4a2.4 2.4 0 0 0 2.4-2.4C13.8 4.4 11.3 2.2 8 2.2z"/><path d="M4.8 7.6h.01M7 5h.01M10 5h.01"/>',
    sliders: '<path d="M2.5 4.5h6M11.5 4.5h2M2.5 8h2M7.5 8h6M2.5 11.5h8M13 11.5h.5"/><circle cx="10" cy="4.5" r="1.5"/><circle cx="6" cy="8" r="1.5"/><circle cx="11.7" cy="11.5" r="1.5"/>',
    volume: '<path d="M2.5 6.3h2.2L8 3.6v8.8L4.7 9.7H2.5z"/><path d="M10.6 5.6a3.4 3.4 0 0 1 0 4.8M12.3 4a5.7 5.7 0 0 1 0 8"/>',
    check: '<path d="M3 8.5l3.2 3.2L13 4.8"/>', list: '<path d="M5.5 4h8M5.5 8h8M5.5 12h8M2.5 4h.01M2.5 8h.01M2.5 12h.01"/>', wand: '<path d="M2.8 13.2l7-7M9.6 2.6v2M8.6 3.6h2M12.4 7v2M11.4 8h2"/>',
    text: '<path d="M3 4V3h10v1M8 3v10M6 13h4"/>', film: '<rect x="2" y="2.5" width="12" height="11" rx="1.4"/><path d="M5 2.5v11M11 2.5v11M2 6h3M2 10h3M11 6h3M11 10h3"/>', music: '<path d="M6 12V3.6l7-1.4V10.6"/><circle cx="4.5" cy="12" r="1.6"/><circle cx="11.5" cy="10.6" r="1.6"/>',
    star: '<path d="M8 2l1.8 3.8 4.2.5-3.1 2.9.8 4.1L8 11.2l-3.7 2.1.8-4.1L2 6.3l4.2-.5z"/>', bolt: '<path d="M9 1.8L3.5 9H8l-1 5.2L12.5 7H8z"/>', gear: '<circle cx="8" cy="8" r="2.2"/><path d="M8 1.8v1.7M8 12.5v1.7M1.8 8h1.7M12.5 8h1.7M3.6 3.6l1.2 1.2M11.2 11.2l1.2 1.2M12.4 3.6l-1.2 1.2M4.8 11.2l-1.2 1.2"/>',
    help: '<circle cx="8" cy="8" r="6"/><path d="M6.2 6.2a1.9 1.9 0 1 1 2.7 1.7c-.6.3-.9.7-.9 1.3M8 11.4h.01"/>', stop: '<rect x="4" y="4" width="8" height="8" rx="1"/>', back: '<path d="M9.5 3.5L5 8l4.5 4.5"/>',
    plus: '<path d="M8 3v10M3 8h10"/>', trash: '<path d="M3 4.5h10M6.5 4.5V3h3v1.5M4.5 4.5l.6 8.5h5.8l.6-8.5"/>', book: '<path d="M3 3h4.5a1.5 1.5 0 0 1 1.5 1.5V13a1.2 1.2 0 0 0-1.2-1H3zM13 3H9"/><path d="M13 3v9H9"/>', reset: '<path d="M3 8a5 5 0 1 0 1.6-3.7"/><path d="M3 2.6v2.8h2.8"/>', warn: '<path d="M8 2.2L14.2 13H1.8z"/><path d="M8 6.6v3M8 11.4h.01"/>'
  };
  const svg = n => '<svg class="plg-ico" viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">' + (ICONS[n] || ICONS.sliders) + '</svg>';
  const CSS = `
.plg{display:flex;flex-direction:column;gap:10px;padding:8px 10px 14px;color:var(--ink);font-size:var(--fs-s,12px)}
.plg-bar{display:flex;align-items:center;gap:6px;position:sticky;top:0;background:var(--panel,inherit);padding:2px 0 4px;z-index:var(--z-panel)}
.plg-bar b{flex:1;font-size:13px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.plg button{font:inherit;color:inherit}
.plg-ib{display:inline-flex;align-items:center;justify-content:center;width:26px;height:26px;border:1px solid transparent;border-radius:6px;background:transparent;cursor:pointer;color:var(--text2)}
.plg-ib:hover{background:var(--field,rgba(128,128,128,.15));color:var(--ink)}.plg-ib:focus-visible,.plg input:focus-visible,.plg select:focus-visible,.plg-btn:focus-visible{outline:2px solid var(--focus,#4a9ff0);outline-offset:1px}
.plg-ib[aria-pressed=true]{background:var(--sel,rgba(74,159,240,.2));color:var(--ink)}
.plg-card{border:1px solid var(--line);border-radius:8px;background:var(--panel2,transparent)}
.plg-hd{display:flex;align-items:center;gap:6px;padding:7px 8px;border-bottom:1px solid var(--line)}.plg-hd b{flex:1;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.plg-hd .plg-tag{font-size:10px;padding:1px 5px;border-radius:8px;background:var(--accent-soft,rgba(74,159,240,.2));color:var(--ink)}
.plg-help{margin:0;padding:6px 10px;color:var(--text2);line-height:1.6;border-bottom:1px solid var(--line)}
.plg-bd{display:flex;flex-direction:column;gap:9px;padding:9px 10px}
.plg-row{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:2px 8px;align-items:center}
.plg-row label{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--text2)}
.plg-row .plg-v{font-variant-numeric:tabular-nums;color:var(--ink);min-width:3.2em;text-align:right}.plg-row .plg-v.pend{color:var(--accent)}
.plg-row input[type=range]{grid-column:1/3;width:100%;margin:0;accent-color:var(--accent-fill,#1e6fcc)}
.plg-row select{grid-column:1/3;width:100%;padding:3px 6px;background:var(--field);color:var(--ink);border:1px solid var(--line);border-radius:5px}
.plg-row.dis{opacity:.45}
.plg-tog{display:flex;align-items:center;gap:8px;cursor:pointer;color:var(--text2)}.plg-tog input{margin:0}
.plg-btn{align-self:flex-start;display:inline-flex;align-items:center;gap:6px;padding:5px 10px;border:1px solid var(--line2,var(--line));border-radius:6px;background:var(--field,transparent);cursor:pointer;color:var(--ink)}
.plg-btn:hover:not(:disabled){background:var(--sel,rgba(128,128,128,.2))}.plg-btn:disabled{opacity:.45;cursor:default}
.plg-btn.pri{background:var(--accent-fill,#1e6fcc);border-color:transparent;color:var(--on-accent,#fff)}
.plg-grp>summary{cursor:pointer;color:var(--text2);padding:2px 0;list-style:none;display:flex;align-items:center;gap:6px}.plg-grp>summary::before{content:'›';display:inline-block;transition:transform .15s}.plg-grp[open]>summary::before{transform:rotate(90deg)}
.plg-grp>div{display:flex;flex-direction:column;gap:9px;padding-top:7px}
.plg-prog{height:3px;background:var(--line);border-radius:2px;overflow:hidden}.plg-prog i{display:block;height:100%;background:var(--accent);width:0}
.plg-res{margin:0;padding:0;list-style:none;display:flex;flex-direction:column;gap:3px}
.plg-res li button{width:100%;text-align:left;display:flex;gap:6px;align-items:flex-start;padding:4px 6px;border:0;border-radius:5px;background:transparent;cursor:pointer;line-height:1.5}
.plg-res li button:hover{background:var(--sel,rgba(128,128,128,.2))}.plg-res .t{color:var(--mute);font-variant-numeric:tabular-nums;min-width:3.4em}
.plg-res .warn svg{color:#d9a400}.plg-msg{color:var(--text2);line-height:1.6}.plg-err{color:#e5645b;line-height:1.6}
.plg-empty{padding:22px 10px;text-align:center;color:var(--text2);line-height:1.8}
.plg-mg{display:flex;flex-direction:column;gap:2px}.plg-mg .plg-mrow{display:flex;align-items:center;gap:6px;padding:6px 4px;border-bottom:1px solid var(--line)}.plg-mrow .nm{flex:1;min-width:0}.plg-mrow .nm div{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.plg-mrow .sub{color:var(--mute);font-size:11px}
.plg-chip{display:inline-block;font-size:10px;padding:0 5px;margin-right:3px;border:1px solid var(--line2,var(--line));border-radius:8px;color:var(--text2)}
.plg-doc{line-height:1.75;user-select:text}.plg-doc h1,.plg-doc h2,.plg-doc h3{margin:14px 0 6px;font-size:13px}.plg-doc h1{font-size:15px}.plg-doc pre{background:var(--field);border:1px solid var(--line);border-radius:6px;padding:8px;overflow:auto;font-size:11px;line-height:1.5}.plg-doc code{font-family:var(--mono,monospace);font-size:11px;background:var(--field);padding:0 3px;border-radius:3px}.plg-doc pre code{background:none;padding:0}.plg-doc table{border-collapse:collapse;font-size:11px}.plg-doc td,.plg-doc th{border:1px solid var(--line);padding:2px 6px;text-align:left;vertical-align:top}.plg-doc ul,.plg-doc ol{padding-left:18px;margin:4px 0}
`;
  const ESC = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  /* 超小的 Markdown → HTML（說明頁用；只吃 knowledge/外掛開發說明.md 會用到的語法：標題、程式區塊、表格、清單、粗體、行內碼） */
  function md(src) {
    const lines = String(src || '').replace(/\r/g, '').split('\n'), out = []; let i = 0;
    const inl = s => ESC(s).replace(/`([^`]+)`/g, '<code>$1</code>').replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>');
    while (i < lines.length) {
      const l = lines[i];
      if (/^```/.test(l)) { const buf = []; i++; while (i < lines.length && !/^```/.test(lines[i])) buf.push(lines[i++]); i++; out.push('<pre><code>' + ESC(buf.join('\n')) + '</code></pre>'); continue; }
      let m = /^(#{1,3})\s+(.*)$/.exec(l); if (m) { out.push('<h' + m[1].length + '>' + inl(m[2]) + '</h' + m[1].length + '>'); i++; continue; }
      if (/^\|.*\|\s*$/.test(l) && /^\|[\s:|-]+\|\s*$/.test(lines[i + 1] || '')) { const cells = r => r.replace(/^\||\|\s*$/g, '').split('|').map(x => inl(x.trim())); const hd = cells(l); i += 2; const rows = []; while (i < lines.length && /^\|.*\|\s*$/.test(lines[i])) rows.push(cells(lines[i++])); out.push('<table><tr>' + hd.map(x => '<th>' + x + '</th>').join('') + '</tr>' + rows.map(r => '<tr>' + r.map(x => '<td>' + x + '</td>').join('') + '</tr>').join('') + '</table>'); continue; }
      if (/^\s*[-*]\s+/.test(l)) { const buf = []; while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) buf.push('<li>' + inl(lines[i++].replace(/^\s*[-*]\s+/, '')) + '</li>'); out.push('<ul>' + buf.join('') + '</ul>'); continue; }
      if (/^\s*\d+\.\s+/.test(l)) { const buf = []; while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) buf.push('<li>' + inl(lines[i++].replace(/^\s*\d+\.\s+/, '')) + '</li>'); out.push('<ol>' + buf.join('') + '</ol>'); continue; }
      if (!l.trim()) { i++; continue; }
      const buf = [l]; i++; while (i < lines.length && lines[i].trim() && !/^(#{1,3}\s|```|\s*[-*]\s|\s*\d+\.\s|\|)/.test(lines[i])) buf.push(lines[i++]); out.push('<p>' + inl(buf.join(' ')) + '</p>');
    }
    return out.join('\n');
  }

  /* mount：opt { el, api(name, args) → Promise, host, P(白名單), t(key, params), lang, toast(msg), onUndoTip? } → { refresh, dispose } */
  function mount(opt) {
    const { el, api, host, P } = opt, T = opt.t || (k => k), lang = opt.lang || 'zh-TW', doc = el.ownerDocument;
    const txt = v => typeof v === 'string' ? v : isObj(v) ? (v[lang] || v['zh-TW'] || v.en || Object.values(v).find(x => typeof x === 'string') || '') : '';
    let view = 'panels', panels = [], all = [], drafts = [], docText = '', disposed = false; const running = new Map(), results = new Map(), pipes = [], acked = new Set(), refs = [];
    if (!doc.getElementById('plg-css')) { const s = doc.createElement('style'); s.id = 'plg-css'; s.textContent = CSS; doc.head.appendChild(s); }
    const h = (tag, cls, html) => { const e = doc.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; };
    const ib = (icon, tip, fn, pressed) => { const b = h('button', 'plg-ib', svg(icon)); b.type = 'button'; b.title = tip; b.setAttribute('aria-label', tip); if (pressed != null) b.setAttribute('aria-pressed', String(!!pressed)); b.onclick = fn; return b; };
    const optText = (c, o) => { if (c.optionLabels && c.optionLabels[o] != null) return txt(c.optionLabels[o]); const k = 'plugin.opt.' + (c.bind.indexOf('color') >= 0 ? 'color' : c.bind.indexOf('export') >= 0 ? 'export' : c.bind.indexOf('pos') >= 0 ? 'pos' : 'cap') + '.' + o; const s = T(k); return s === k ? o : s; };
    const toast = m => { try { (opt.toast || (() => {}))(m); } catch (e) {} };
    async function load() {
      const [a, p, d] = await Promise.all([api('plugin_list'), api('plugin_panels', { slot: host.slot }), api('plugin_drafts')]);
      all = (a && a.list) || []; panels = (p && p.panels) || []; drafts = ((d && d.drafts) || []).filter(x => x.slot === host.slot && x.panel && !(x.errors || []).length);
    }
    function draw() {
      if (disposed) return; pipes.forEach(p => p.cancel()); pipes.length = 0; refs.length = 0; el.textContent = '';
      const root_ = h('div', 'plg'), bar = h('div', 'plg-bar');
      if (view !== 'panels') bar.appendChild(ib('back', T('plugin.back'), () => { view = 'panels'; draw(); }));
      bar.appendChild(h('b', '', view === 'panels' ? '' : ESC(view === 'manage' ? T('plugin.manage') : T('plugin.docs'))));   /* 抽屜標頭已經寫「外掛」，面板頁不重複 */
      if (view === 'panels') { bar.appendChild(ib('book', T('plugin.docs'), async () => { view = 'docs'; if (!docText) { const r = await api('plugin_docs'); docText = (r && r.text) || ''; } draw(); })); bar.appendChild(ib('gear', T('plugin.manage'), () => { view = 'manage'; draw(); })); }
      root_.appendChild(bar);
      if (view === 'docs') { const d = h('div', 'plg-doc', md(docText) || ESC(T('plugin.docsMissing'))); root_.appendChild(d); }
      else if (view === 'manage') drawManage(root_); else drawPanels(root_);
      el.appendChild(root_); refreshValues();
    }
    function drawPanels(root_) {
      const list = panels.concat(drafts.filter(d => !panels.some(p => p.id === d.id)).map(d => Object.assign({}, d, { _draft: true })));
      if (!list.length) { const e = h('div', 'plg-empty', '<div>' + svg('sliders') + '</div>' + ESC(T('plugin.empty'))); root_.appendChild(e); return; }
      for (const p of list) {
        const card = h('section', 'plg-card'), hd = h('div', 'plg-hd', svg(p.icon) + '<b>' + ESC(txt(p.name)) + '</b>');
        if (p._draft) hd.appendChild(h('span', 'plg-tag', ESC(T('plugin.preview'))));
        const desc = txt(p.description); let helpEl = null;
        if (desc) { helpEl = h('p', 'plg-help', ESC(desc)); helpEl.hidden = true; hd.appendChild(ib('help', T('plugin.help'), () => { helpEl.hidden = !helpEl.hidden; })); }
        card.appendChild(hd); if (helpEl) card.appendChild(helpEl);
        const bd = h('div', 'plg-bd'); card.appendChild(bd); renderControls(bd, p, p.panel.controls);
        if (p.hasCode) { const o = h('div', 'plg-out'); o.dataset.pid = p.id; bd.appendChild(o); root_.appendChild(card); drawResult(p.id); } else root_.appendChild(card);
      }
    }
    function renderControls(bd, p, controls) {
      for (const c of controls) {
        if (c.type === 'group') { const g = h('details', 'plg-grp'); if (!c.collapsed) g.open = true; g.appendChild(h('summary', '', ESC(txt(c.label)))); const inner = h('div'); g.appendChild(inner); renderControls(inner, p, c.controls); bd.appendChild(g); continue; }
        if (c.type === 'button') { bd.appendChild(buttonEl(p, c)); continue; }
        bd.appendChild(paramEl(p, c));
      }
    }
    function paramEl(p, c) {
      const row = h('div', 'plg-row'), lab = h('label', '', ESC(txt(c.label))), val = h('span', 'plg-v'); row.appendChild(lab);
      const needSel = /^clip\./.test(c.bind) && (c.scope || 'selected') === 'selected';
      const ref = { row, c, update: null, needSel }; refs.push(ref);
      const bindPipe = (live, onPrev) => createPipe({ live, now: () => Date.now(), setT: (f, ms) => setTimeout(f, ms), clrT: id => clearTimeout(id), preview: onPrev,
        send: v => host.live(c.bind, v, c.scope || 'selected'), commit: v => { val.classList.remove('pend'); host.commit(c.bind, v, c.scope || 'selected'); } });
      if (c.type === 'slider') {
        const inp = h('input'); inp.type = 'range'; inp.min = c.min; inp.max = c.max; inp.step = c.step; inp.setAttribute('aria-label', txt(c.label));
        const show = v => { val.textContent = String(Math.round(v * 1000) / 1000); };
        const pipe = bindPipe(c.live && (c.scope || 'selected') !== 'all', v => { show(v); if (!c.live) val.classList.add('pend'); }); pipes.push(pipe);
        inp.oninput = () => pipe.input(Number(inp.value)); inp.onchange = () => pipe.release(Number(inp.value));
        inp.ondblclick = () => { inp.value = c.default; show(c.default); pipe.release(c.default); };
        if (!c.live) val.title = T('plugin.releaseApply');
        row.append(val, inp); ref.update = () => { if (doc.activeElement === inp) return; const v = Number(host.get(c.bind, c.scope || 'selected')); inp.value = v; show(v); };
      } else if (c.type === 'toggle') {
        row.removeChild(lab); const t = h('label', 'plg-tog'), cb = h('input'); cb.type = 'checkbox'; t.append(cb, doc.createTextNode(txt(c.label))); row.style.display = 'block'; row.appendChild(t);
        cb.onchange = () => { host.commit(c.bind, cb.checked, c.scope || 'selected'); }; ref.update = () => { cb.checked = !!host.get(c.bind, c.scope || 'selected'); };
      } else if (c.type === 'select') {
        const sel = h('select'); sel.setAttribute('aria-label', txt(c.label)); for (const o of c.options) { const op = h('option', '', ESC(optText(c, o))); op.value = o; sel.appendChild(op); }
        sel.onchange = () => host.commit(c.bind, sel.value, c.scope || 'selected'); row.appendChild(sel); ref.update = () => { if (doc.activeElement !== sel) sel.value = host.get(c.bind, c.scope || 'selected'); };
      }
      return row;
    }
    function refreshValues() {
      for (const r of refs) { let ok = true; try { ok = host.hasTarget(r.c.bind, r.c.scope || 'selected'); } catch (e) { ok = false; } r.row.classList.toggle('dis', !ok); r.row.querySelectorAll('input,select').forEach(i => { i.disabled = !ok; }); if (ok && r.update) { try { r.update(); } catch (e) {} } if (!ok) r.row.title = T('plugin.noSel'); else r.row.removeAttribute('title'); }
      el.querySelectorAll('.plg-card').forEach(c => { const off = refs.some(r => r.needSel && c.contains(r.row) && r.row.classList.contains('dis')); let n = c.querySelector('.plg-note'); if (off && !n) { n = h('div', 'plg-msg plg-note', ESC(T('plugin.noSel'))); c.querySelector('.plg-bd').prepend(n); } else if (!off && n) n.remove(); });
    }
    function buttonEl(p, c) {
      const b = h('button', 'plg-btn' + (String(c.action.cmd).startsWith('@self:') ? ' pri' : ''), (c.icon ? svg(c.icon) : '') + '<span>' + ESC(txt(c.label)) + '</span>'); b.type = 'button';
      if (p._draft) { b.disabled = true; b.title = T('plugin.draftNoRun'); return b; }
      b.onclick = async () => {
        const cmd = c.action.cmd;
        if (cmd.startsWith('@self:')) return runVerb(p, cmd.slice(6), c.action.args || {});
        const r = await applyOps(host, [{ cmd, args: c.action.args || {} }], txt(c.label)); if (!r.ok) toast(T('plugin.opFail', { err: String((r.failed[0] || {}).error || '') })); refreshValues();
      };
      return b;
    }
    async function runVerb(p, verb, args) {
      if (running.has(p.id)) return;
      if ((p.permissions || []).some(x => x === 'exec' || x === 'net') && !acked.has(p.id)) { if (!(await ask(T('plugin.firstUse', { name: txt(p.name), perms: p.permissions.join('、') })))) return; acked.add(p.id); }
      running.set(p.id, { progress: 0, text: '' }); results.delete(p.id); drawResult(p.id);
      const ctx = { kind: host.kind, projectDir: host.projectDir(), fingerprint: host.fingerprint(), selection: host.selection(), lang };
      if ((p.permissions || []).includes('project.read')) ctx.snapshot = await host.snapshot();
      const off = opt.onProgress ? opt.onProgress(p.id, pr => { const s = running.get(p.id); if (s) { Object.assign(s, pr); drawResult(p.id); } }) : null;
      let r; try { r = await api('plugin_run', { id: p.id, verb, args, ctx }); } catch (e) { r = { ok: false, error: String(e && e.message || e) }; }
      if (off) off(); running.delete(p.id);
      if (r && r.stopped) { drawResult(p.id); return; }
      if (r && r.ok && Array.isArray(r.ops) && r.ops.length) { const ap = await applyOps(host, r.ops, T('plugin.undo.run', { name: txt(p.name) })); if (!ap.ok) r.warnings = (r.warnings || []).concat(ap.failed.map(f => f.error)); }
      results.set(p.id, r || { ok: false, error: '?' }); if (r && r.auto_disabled) { toast(T('plugin.autoDisabled', { name: txt(p.name) })); await load(); draw(); } else drawResult(p.id); refreshValues();
    }
    function ask(msg) {   /* 不用 window.confirm（會擋住橋接）：面板內一列確認 */
      return new Promise(res => { const bar = h('div', 'plg-card'); bar.style.padding = '8px'; bar.innerHTML = '<div class="plg-msg">' + ESC(msg) + '</div>'; const row = h('div'); row.style.cssText = 'display:flex;gap:6px;margin-top:6px'; const y = h('button', 'plg-btn pri', ESC(T('plugin.allow'))), n = h('button', 'plg-btn', ESC(T('plugin.cancel'))); y.type = n.type = 'button'; y.onclick = () => { bar.remove(); res(true); }; n.onclick = () => { bar.remove(); res(false); }; row.append(y, n); bar.appendChild(row); const first = el.querySelector('.plg'); first.insertBefore(bar, first.children[1] || null); });
    }
    function drawResult(id) {
      const out = el.querySelector('.plg-out[data-pid="' + id + '"]'); if (!out) return; out.textContent = '';
      const st = running.get(id), r = results.get(id);
      if (st) { const row = h('div'); row.style.cssText = 'display:flex;align-items:center;gap:8px'; const pr = h('div', 'plg-prog'); pr.style.flex = '1'; pr.innerHTML = '<i style="width:' + Math.round((st.progress || 0) * 100) + '%"></i>'; const stop = ib('stop', T('plugin.stop'), () => api('plugin_stop', { id })); row.append(pr, stop); out.appendChild(row); if (st.text) out.appendChild(h('div', 'plg-msg', ESC(st.text))); return; }
      if (!r) return;
      if (!r.ok) { out.appendChild(h('div', 'plg-err', ESC(r.timeout ? T('plugin.timeout') : T('plugin.failed', { err: r.error || '' })))); return; }
      const m = txt(r.message); if (m) out.appendChild(h('div', 'plg-msg', ESC(m)));
      if (Array.isArray(r.items) && r.items.length) { const ul = h('ul', 'plg-res'); for (const it of r.items.slice(0, 200)) { const li = h('li', it.kind || ''), b = h('button', '', svg(it.kind === 'warn' ? 'warn' : 'list') + '<span class="t">' + ESC(fmt(it.t)) + '</span><span>' + ESC(txt(it.text)) + '</span>'); b.type = 'button'; b.onclick = () => { if (typeof it.t === 'number') host.seekTo(it.t); }; li.appendChild(b); ul.appendChild(li); } out.appendChild(ul); }
      for (const w of (r.warnings || []).slice(0, 3)) out.appendChild(h('div', 'plg-msg', ESC('⚠ ' + w)));
    }
    const fmt = s => { s = Math.max(0, Number(s) || 0); return Math.floor(s / 60) + ':' + (s % 60).toFixed(1).padStart(4, '0'); };
    const PERM_TXT = k => T('plugin.perm.' + k.replace('.', '_'));
    function drawManage(root_) {
      const mg = h('div', 'plg-mg');
      for (const r of all) {
        const row = h('div', 'plg-mrow'), nm = h('div', 'nm'); const bad = r.status === 'invalid' || r.status === 'blocked';
        nm.innerHTML = '<div>' + ESC(txt(r.name) || r.id) + (r.builtin ? ' <span class="plg-chip">' + ESC(T('plugin.builtin')) + '</span>' : '') + '</div><div class="sub">' + ESC(T('plugin.status.' + r.status)) + (r.hasCode ? ' · ' + ESC(T('plugin.hasCode')) : '') + (r.stats && r.stats.runs ? ' · ' + ESC(T('plugin.stats', { n: r.stats.runs, max: (r.stats.max_ms / 1000).toFixed(1), f: r.stats.fails })) : '') + '</div>'
          + (r.permissions.length ? '<div class="sub">' + r.permissions.map(x => '<span class="plg-chip">' + ESC(PERM_TXT(x)) + '</span>').join('') + '</div>' : '') + (r.permissions.includes('net') ? '<div class="sub">' + ESC(T('plugin.netNote')) + '</div>' : '')
          + (bad || r.status === 'changed' ? '<div class="plg-err">' + ESC((r.errors[0] || r.warnings[0] || '')) + '</div>' : '');
        row.appendChild(nm);
        if (r.status === 'needs_consent' || r.status === 'changed') { const b = h('button', 'plg-btn pri', svg('check') + '<span>' + ESC(T('plugin.allow')) + '</span>'); b.type = 'button'; b.onclick = async () => { const x = await api('plugin_consent', { id: r.id, granted: r.permissions }); if (!x.ok) toast(x.error); await load(); draw(); }; row.appendChild(b); }
        else if (!bad) { const on = r.status === 'ok'; const b = h('button', 'plg-btn', ESC(T(on ? 'plugin.disable' : 'plugin.enable'))); b.type = 'button'; b.onclick = async () => { const x = await api('plugin_enable', { id: r.id, on: !on }); if (!x.ok) toast(x.error); await load(); draw(); }; row.appendChild(b); }
        if (!r.builtin) row.appendChild(ib('trash', T('plugin.remove'), async () => { if (await api('plugin_remove', { id: r.id }).then(x => x.ok)) { await load(); draw(); } }));
        mg.appendChild(row);
      }
      for (const d of drafts.concat([])) { const row = h('div', 'plg-mrow'), nm = h('div', 'nm'); nm.innerHTML = '<div>' + ESC(txt(d.name) || d.id) + ' <span class="plg-chip">' + ESC(T('plugin.preview')) + '</span></div>'; row.appendChild(nm);
        const ok = h('button', 'plg-btn pri', svg('plus') + '<span>' + ESC(T('plugin.add')) + '</span>'); ok.type = 'button'; ok.onclick = async () => { const x = await api('plugin_accept', { id: d.id }); if (!x.ok) toast(x.error); await load(); draw(); };
        row.append(ok, ib('trash', T('plugin.discard'), async () => { await api('plugin_discard', { id: d.id }); await load(); draw(); })); mg.appendChild(row); }
      if (!all.length && !drafts.length) mg.appendChild(h('div', 'plg-empty', ESC(T('plugin.empty'))));
      root_.appendChild(mg);
      const add = h('button', 'plg-btn', svg('plus') + '<span>' + ESC(T('plugin.import')) + '</span>'); add.type = 'button'; add.onclick = async () => { const x = await api('plugin_import', {}); if (x && x.error) toast(x.error); await load(); draw(); }; root_.appendChild(add);
      root_.appendChild(h('div', 'plg-msg', ESC(T('plugin.safeNote'))));
    }
    async function refresh() { await load(); if (host.refresh) await host.refresh(); draw(); }
    refresh();
    return { refresh, update: refreshValues, redraw: draw, dispose() { disposed = true; pipes.forEach(p => p.cancel()); el.textContent = ''; } };
  }

  return { createPipe, applyOps, reelHost, talkHost, mount, md, buildReelSnapshot, clipGet, clipSet, LIVE_MS, SETTLE_MS, ICONS };
});
