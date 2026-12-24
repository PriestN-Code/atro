/* 統一指令登錄表（2026-11-06，參考 FilmCraft）：每個選單項、按鈕、鍵盤動作都是一個有 id、型別參數、enabled 狀態的指令。
   UI、CLI（desktop/cli.js）、main.js 的 cmd_list／cmd_run（ipc 與本機 ai hook server 的 /cmd/*）共用同一套分派。
   這是「薄薄一層」：只登錄、不搬動 preview.html 既有函式；preview.html 以 <script src> 載入，最後呼叫 CMD.installBuiltins()。
   CMD.register({id,label,group,params:{名:{type,required,default,enum}},enabled:()=>bool,run:(args)=>Promise,auto,desc})
   plugin:true＝外掛（desktop/plugins.js）可以叫的指令；白名單在 desktop/plugin_params.json cmds.talk，兩邊要一致（tests/test_plugins.js 核對）
   CMD.list()／CMD.describe(id)／CMD.run(id,args) → {ok,result|error}／CMD.hit(id,args) → 畫面座標（canvas 元件查詢）
   CMD.run 一次一個（排隊）；執行前後等 editIdle()（編輯入口已是 serialEdit 包過的 → 走 runEdit 排隊，這裡不再包一層以免互相拒絕）。
   CMD.demo(id,args,opt) → Promise：演出模式（AI 重播用）——不執行指令，只用假游標演一遍（見下方「演出模式」）
   automation id：可互動元件自動加 data-auto="區域.名稱"（AUTO_ID 表＋規則；右鍵選單項目＝它的 act），MutationObserver 補上動態產生的元件。 */
(function (root) {
  const REG = new Map();
  const TYPES = { string: v => typeof v === 'string', number: v => typeof v === 'number' && isFinite(v), boolean: v => typeof v === 'boolean', array: v => Array.isArray(v), object: v => !!v && typeof v === 'object' && !Array.isArray(v), any: () => true };
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  function register(spec) {
    if (!spec || !spec.id || typeof spec.run !== 'function') throw new Error('CMD.register：要有 id 與 run');
    REG.set(spec.id, Object.assign({ label: spec.id, group: 'misc', params: {} }, spec)); return spec.id;
  }
  const isOn = c => { try { return c.enabled ? !!c.enabled() : true; } catch (e) { return false; } };
  function describe(id) {
    const c = REG.get(id); if (!c) return null; let keys = []; try { keys = c.keys ? [].concat(c.keys() || []).filter(Boolean) : []; } catch (e) {}
    return { id: c.id, label: c.label, group: c.group, desc: c.desc || '', params: c.params, enabled: isOn(c), keys, auto: c.auto || null, menu: c.menu || null, plugin: !!c.plugin };
  }
  const list = () => [...REG.keys()].map(describe);
  function checkArgs(c, a) {
    const out = {}; a = a && typeof a === 'object' ? a : {};
    for (const k of Object.keys(a)) if (!(k in c.params)) return { error: '未知參數：' + k };
    for (const [k, p] of Object.entries(c.params)) {
      let v = a[k]; if (v === undefined) { if (p.required) return { error: '缺參數：' + k }; v = typeof p.default === 'function' ? p.default() : p.default; if (v === undefined) continue; }
      if (p.type && TYPES[p.type] && !TYPES[p.type](v)) return { error: '參數 ' + k + ' 要是 ' + p.type };
      if (p.enum && !p.enum.includes(v)) return { error: '參數 ' + k + ' 只能是 ' + p.enum.join('／') };
      out[k] = v;
    }
    return { args: out };
  }
  async function waitIdle(ms) { const t0 = Date.now(); while (typeof editIdle === 'function' && !editIdle() && Date.now() - t0 < (ms || 60000)) await sleep(40); }
  const plain = r => { if (r === undefined) return null; try { return JSON.parse(JSON.stringify(r)); } catch (e) { return String(r); } };
  async function run1(id, args) {
    const c = REG.get(id); if (!c) return { ok: false, error: '沒有這個指令：' + id };
    const ca = checkArgs(c, args); if (ca.error) return { ok: false, error: ca.error };
    await waitIdle(); if (!isOn(c)) return { ok: false, error: '目前不能用：' + id };
    try { const r = await c.run(ca.args); await waitIdle(); if (r === false || (r && typeof r === 'object' && r.error)) return { ok: false, error: (r && r.error) || '沒有執行', result: plain(r) }; return { ok: true, result: plain(r) }; }
    catch (e) { return { ok: false, error: String((e && e.message) || e) }; }
  }
  let chain = Promise.resolve();
  function run(id, args) { const p = chain.then(() => run1(id, args)); chain = p.catch(() => {}); return p; }

  /* ---------- automation id ---------- */
  const AUTO_ID = { reload: 'top.reload', tabTx: 'tx.tab', tabFlow: 'flow.tab', txEdit: 'tx.edit', capBtn: 'tx.captions', capReveal: 'tx.captionsReveal', capShow: 'mon.captionsShow',
    txFindIn: 'tx.findInput', txFindPrev: 'tx.findPrev', txFindNext: 'tx.findNext', txFindX: 'tx.findClose',
    bPrev: 'mon.prev', bPlay: 'mon.play', bNext: 'mon.next', spd: 'mon.speed', bExport: 'top.export', bMute: 'mon.mute', vol: 'mon.vol', mProg: 'mon.prog', mCmp: 'mon.cmp', mGrid: 'mon.grid', cmpCam: 'mon.cam',
    toolSel: 'tl.toolSel', toolHide: 'tl.toolHide', toolRazor: 'tl.toolRazor', toolAdd: 'tl.toolAdd', tabBin: 'bin.tab', tabWho: 'who.tab', binAddDir: 'bin.loadDir', binAdd: 'bin.addFile', binMore: 'bin.more',
    binUndo: 'toast.binUndo', whoMixSel: 'who.mix', rnIn: 'rn.input', rnCancel: 'rn.cancel', rnOk: 'rn.ok' };
  const REGION_ID = { txMenu: 'tx.menu', tlMenu: 'tl.menu', thMenu: 'tl.menu', flow: 'flow', paneFlow: 'flow', who: 'who', bin: 'bin', paneBin: 'bin', keysPop: 'keys', toast: 'toast', tlbtns: 'tl.au', rn: 'rn', txFind: 'tx' };
  const REGION_CLS = [['.bar', 'top'], ['.tr', 'mon'], ['.tltools', 'tl'], ['.tx', 'tx']];
  const FLOW_TXT = { '全自動執行': 'flow.runAll', '全部執行': 'flow.runAll', '繼續': 'flow.continue', '套用': 'apply' };
  const slug = s => String(s || '').replace(/[（(].*$/, '').replace(/[\s:：…,，、/／]+/g, '').slice(0, 16);
  function region(e) {
    for (let p = e.parentElement; p; p = p.parentElement) if (p.id && REGION_ID[p.id]) return REGION_ID[p.id];
    for (const [q, r] of REGION_CLS) if (e.closest(q)) return r; return 'ui';
  }
  function autoName(e) {
    if (e.id && AUTO_ID[e.id]) return AUTO_ID[e.id];
    if (e.dataset.act != null && e.closest('.ctx')) return e.dataset.act;   /* 右鍵選單項目＝它的 act */
    if (e.classList.contains('tundo')) return 'toast.undo';
    if (e.dataset.k && e.closest('#tlbtns')) return 'tl.au.' + e.dataset.k + '.' + ({ h: 'hide', s: 'solo', m: 'mute' }[e.className.split(' ')[0]] || 'btn');
    const st = e.closest('#flow .fstep[data-step]'); if (st) return 'flow.step.' + st.dataset.step;
    const t = (e.textContent || '').trim(), rg = region(e);
    if (FLOW_TXT[t]) return FLOW_TXT[t].includes('.') ? FLOW_TXT[t] : rg + '.' + FLOW_TXT[t];
    if (e.classList.contains('kx')) return 'keys.close';
    return rg + '.' + (e.id || slug(e.getAttribute('aria-label') || e.title || t || (e.closest('label') || {}).textContent) || e.tagName.toLowerCase());
  }
  const AUTO_Q = 'button:not([data-auto]),select:not([data-auto]),input:not([data-auto]),textarea:not([data-auto])';
  function tagAll(rootEl) {
    for (const e of (rootEl || document).querySelectorAll(AUTO_Q)) {
      let n = autoName(e), k = 2; const base = n; if (!(e.dataset.act != null && e.closest('.ctx'))) while (document.querySelector('[data-auto="' + CSS.escape(n) + '"]')) n = base + '.' + k++;   /* 右鍵選單項目＝act 原樣（選單同時只開一個） */
      e.dataset.auto = n;
    }
  }
  let tagQ = false;
  function watch() { tagAll(); new MutationObserver(() => { if (tagQ) return; tagQ = true; setTimeout(() => { tagQ = false; tagAll(); }, 0); }).observe(document.body, { childList: true, subtree: true }); }   /* setTimeout 不用 rAF：視窗被完全遮住時 Chromium 停掉 rAF，tagQ 會卡住、之後的元件都沒標到（2026-11-07 回歸被作者的視窗蓋住時 cmd_registry 紅） */
  const byAuto = id => document.querySelector('[data-auto="' + CSS.escape(id) + '"]');
  function rectOf(e) { if (!e) return null; const b = e.getBoundingClientRect(); return { x: Math.round(b.left + b.width / 2), y: Math.round(b.top + b.height / 2), w: Math.round(b.width), h: Math.round(b.height), visible: !!e.getClientRects().length && b.width > 0 }; }

  /* ---------- 畫布元件查詢（軌頭／片段／時間點／標記）：回傳 client 座標（CSS px，與 sendInputEvent／MouseEvent clientX 同一套） ---------- */
  function hit(id, a) {
    a = a || {}; if (typeof D === 'undefined' || !D) { const e = byAuto(id); return e ? rectOf(e) : null; }
    const cb = tlc.getBoundingClientRect(), rows = rowsLayout(), tx = t => cb.left + HEAD_W + (t - view.x0) * view.z;
    const vis = (x, y) => x >= cb.left && x <= cb.right && y >= cb.top && y <= cb.bottom;
    const out = (x, y, w, h) => ({ x: Math.round(x), y: Math.round(y), w: Math.round(w || 0), h: Math.round(h || 0), visible: vis(x, y) });
    let m;
    if ((m = /^tl\.track(?:\.(.+))?$/.exec(id))) { const k = m[1] || a.track; const r = rows.find(q => q.key === k || q.label === k); return r ? out(cb.left + HEAD_W / 2, cb.top + r.y + r.h / 2, HEAD_W, r.h) : null; }
    if (id === 'tl.clip' || id === 'tl.edge') { const c = D.clips.find(q => q.id === a.clipId); const r = c && (rowOfClip(c) || (c.camera === 'blank' ? rows.find(q => q.kind === 'v') : null)); if (!r) return null;   /* 黑畫面（2026-11-07）跨所有影像軌畫，點第一條影像軌 */
      const x0 = tx(c.tl_s), x1 = tx(c.tl_s + c.dur_s), y = cb.top + r.y + r.h / 2;
      if (id === 'tl.edge') return out(a.side === 'tail' ? x1 - 1 : x0 + 1, y, 0, r.h);
      const L = Math.max(x0, cb.left + HEAD_W), R = Math.min(x1, cb.right); return out((L + R) / 2, y, R - L, r.h); }
    if (id === 'tl.time') { const r = a.track ? rows.find(q => q.key === a.track) : null; return out(tx(Number(a.t) || 0), r ? cb.top + r.y + r.h / 2 : cb.top + RULER_H / 2); }
    if (id === 'tl.marker') { const mk = (D.markers || []).find(q => q.key === a.key); const r = rows.find(q => q.kind === 'm'); return mk && r ? out(tx(mk.t_s), cb.top + r.y + r.h / 2, 0, r.h) : null; }
    return rectOf(byAuto(id));
  }

  /* ---------- 演出模式（2026-11-07 作者：AI 回合重播「看起來像回歸測試在操作軟體」）----------
     demo(id, args, opt)：不執行指令、不改資料、不寫檔（頁面已是 AI 改完的最終狀態），只演視覺：假游標（tlshared.js fakeCursor）滑到元件、按下；
     要開選單的（逐字稿／片段右鍵選單）真的打開、滑到項目、按下後關掉（不點項目）。opt＝{ ms 整段時間, onPress() 按下那一刻（呼叫端放閃示／點亮）, el 直接指定目標 }
       tx.cut／tx.keep  args { r0, r1 }（錄音機秒）：游標掃過那幾個字（demo-sel）→ 右鍵選單「剪掉／恢復」按下 → 字回到最終樣式；找不到字回 { miss }
       clip.split      args { t, track }：先按剃刀工具 → 滑到時間點、換剃刀游標閃一下
       clip.cut／cam／restoreSeam／keep  args { t, clipId, track, cam }：滑到片段 → 片段右鍵選單 → 滑到「剪掉這段／換到…／恢復接點／標記保留」按下
       其他有 auto 的指令：滑到那個元件按下；focus（或找不到元件）：直接 onPress
     重播結束、略過、再下指令 → TLSHARED.demoEnd()：進行中的演出立刻結束 */
  async function demo(id, args, opt) {
    const TS = root.TLSHARED; opt = opt || {}; args = args || {};
    const fire = () => { if (opt.onPress) { try { opt.onPress(); } catch (e) {} } };
    if (!TS || !TS.fakeCursor) { fire(); return { skip: 'no cursor' }; }
    const ms = Math.max(300, Number(opt.ms) || 1200), g = TS.demoGen(), live = () => TS.demoLive(g), cur = TS.fakeCursor();
    const wait = f => TS.demoSleep(ms * f, g);
    const at = e => { if (!e || !e.getBoundingClientRect) return null; const r = e.getBoundingClientRect(); return r.width || r.height ? { x: r.left + r.width / 2, y: r.top + r.height / 2 } : null; };
    const go = (p, f) => p && live() ? cur.glideTo(p.x, p.y, ms * f) : Promise.resolve();
    const tap = async (e, f) => { const p = at(e); if (!p) return false; await go(p, f); if (!live()) return false; await cur.press(e); return true; };
    let m;
    if (id === 'tx.cut' || id === 'tx.keep') {
      const r0 = Number(args.r0), r1 = Number(args.r1), cut = id === 'tx.cut';
      const W = (typeof wordEls !== 'undefined' ? wordEls : []).filter(e => e.isConnected && Number(e.dataset.a) >= r0 - 0.05 && Number(e.dataset.b) <= r1 + 0.05).slice(0, 40);
      if (!W.length) return { miss: true };
      const was = W.map(e => e.classList.contains('cut')), back = () => W.forEach((e, i) => { e.classList.toggle('cut', was[i]); e.classList.remove('demo-sel'); });
      TS.demoOnEnd(back); W.forEach(e => e.classList.toggle('cut', !cut));   /* 演之前的樣子：剪字＝還沒剪、恢復＝還是剪掉的；按下後 back() 回到最終樣式 */
      W[0].scrollIntoView({ block: 'center' }); await wait(0.02);
      await go(at(W[0]), 0.26);
      const per = ms * 0.22 / W.length;
      for (const e of W) { if (!live()) break; e.classList.add('demo-sel'); const p = at(e); if (p) await cur.glideTo(p.x + Math.min(8, e.offsetWidth / 2), p.y, per); }
      if (!live()) { back(); return { skip: true }; }
      const last = at(W[W.length - 1]) || cur.pos; let menu = false;
      if (typeof showTxMenu === 'function') { await cur.press(); showTxMenu(last.x + 6, last.y + 8, { els: W }); menu = true; await wait(0.06);
        await tap(document.querySelector('#txMenu [data-act="' + (cut ? 'cut' : 'keep') + '"]'), 0.14); hideTxMenu(); }
      back(); fire(); await wait(0.12); return { ok: true, words: W.length, menu };
    }
    if ((m = /^clip\.(split|cut|cam|restoreSeam|keep)$/.exec(id))) {
      const t = Number(args.t), c = typeof D !== 'undefined' && D && D.clips.find(q => q.id === args.clipId);
      const p = isFinite(t) ? hit('tl.time', { t, track: args.track }) : c ? hit('tl.clip', { clipId: c.id }) : null; if (!p) return { miss: true };
      if (m[1] === 'split') {
        await tap(byAuto('tl.toolRazor'), 0.24); await go(p, 0.3); if (!live()) return { skip: true };
        cur.razor(true); await cur.press(); fire(); await wait(0.22); cur.razor(false); return { ok: true };
      }
      await go(p, 0.3); if (!live()) return { skip: true };
      let item = false;
      if (c && typeof showClipMenu === 'function') {
        await cur.press(); await Promise.race([showClipMenu({ clientX: p.x, clientY: p.y, preventDefault() {}, stopPropagation() {} }, c, t), TS.demoSleep(900, g)]);
        const act = m[1] === 'cam' ? 'cam:' + args.cam : { cut: 'cut', restoreSeam: 'seam', keep: 'keep' }[m[1]];
        const mn = document.getElementById('tlMenu'), b = mn && !mn.hidden && mn.querySelector('button[data-act="' + CSS.escape(act) + '"]');
        if (b) item = await tap(b, 0.2); else await wait(0.12);
        if (typeof hideTlMenus === 'function') hideTlMenus();
      } else await cur.press();
      fire(); await wait(0.15); return { ok: true, item };
    }
    if (id === 'focus') { fire(); return { ok: true, focus: true }; }
    const c = REG.get(id), el = opt.el || byAuto(String((c && c.auto) || id).split('／')[0]);
    const ok = await tap(el, 0.35); fire(); await wait(0.2); return ok ? { ok: true } : { miss: true };
  }

  /* ---------- 右鍵選單 act → 指令 id（tlMenu＝片段／主混音清單／素材庫；thMenu＝軌頭／新增軌道／標記列；txMenu＝逐字稿） ---------- */
  const MENU = {
    tlMenu: { 'cam:': 'clip.cam', cut: 'clip.cut', split: 'clip.split', seam: 'clip.restoreSeam', keep: 'clip.keep', tx: 'clip.jumpTx', rmsrc: 'clip.removeSource', selall: 'clip.selectAll', undo: 'undo', redo: 'redo', 'mix:': 'mix.set', binrm: 'bin.remove', rescan: 'bin.rescan' },
    thMenu: { solo: 'track.solo', mute: 'track.mute', hide: 'track.hide', rename: 'track.rename', lock: 'track.lock', deltrack: 'track.delete', cvsplit: 'track.splitAudio', addv: 'track.addVideo', adda: 'track.addAudio', markersCsv: 'markers.exportCsv' },
    txMenu: { cut: 'tx.cut', keep: 'tx.keep', all: 'tx.selectAll', undo: 'tx.undo', pick: 'tx.reelPick', reel: 'tx.reelNew' }
  };
  function menuCmd(menu, act) { const m = MENU[menu] || {}; if (m[act]) return m[act]; const p = String(act).split(':')[0] + ':'; return m[p] || null; }

  /* ---------- 內建指令（preview.html 全部載入、serialEdit 包好之後呼叫） ---------- */
  function installBuiltins() {
    if (installBuiltins.done) return; installBuiltins.done = true;
    const has = () => typeof D !== 'undefined' && !!D, canEdit = () => has() && !D.sync && D.has_cutlist;
    const FEV = { preventDefault() {}, stopPropagation() {}, shiftKey: false, ctrlKey: false, metaKey: false, altKey: false };
    const clipOf = id => { const c = has() && D.clips.find(q => q.id === id); if (!c) throw new Error('找不到片段 ' + id); return c; };
    const camKey = k => { const c = has() && (camOf(k) || D.cams.find(q => q.label === k)); if (!c) throw new Error('找不到機位 ' + k); return c; };
    const P = { clipId: { type: 'number', required: true }, track: { type: 'string', required: true } };
    const ACT_AUTO = { play: 'mon.play', prevEdit: 'mon.prev', nextEdit: 'mon.next', reload: 'top.reload', toolSel: 'tl.toolSel', toolRazor: 'tl.toolRazor', hide: 'tl.toolHide' };
    const ACT_MENU = { split: ['tlMenu.split'], selectAll: ['tlMenu.selall', 'txMenu.all'], undo: ['txMenu.undo', 'tlMenu.undo'], redo: ['tlMenu.redo'], keepClip: ['tlMenu.keep'], restoreSeam: ['tlMenu.seam'], solo: ['thMenu.solo'], mute: ['thMenu.mute'], lock: ['thMenu.lock'] };
    /* 1) ACTIONS（鍵盤動作）全部登錄：id＝動作名、label＝ACTIONS 文案、run＝ACTION_FN[id].f(假事件, 按鍵描述) */
    for (const [id, A] of Object.entries(ACTIONS)) {
      if (typeof A.f !== 'function') continue; const always = id === 'reload' || id === 'help';
      const params = { zone: { type: 'string', enum: ['tl', 'tx', 'other'] } }; if (id === 'cam') params.n = { type: 'number', required: true };
      register({ id, label: A.d, group: 'key.' + (A.z || 'p'), params, enabled: always ? () => true : has, keys: () => kbdOf(id), auto: ACT_AUTO[id], menu: ACT_MENU[id],
        run: a => { if (a.zone) zone = a.zone; const d = id === 'cam' ? String(a.n) : (keysOf(id)[0] || ''); return A.f(FEV, id === 'toolRazor' ? '' : d); } });
    }
    /* 2) 查詢／基本操作（給外部代理：先查狀態、移播放頭、選片段） */
    register({ id: 'state.get', plugin: true, label: '目前狀態（片段數、播放頭、選取、模式）', group: 'query', run: () => ({ loaded: has(), clips: has() ? D.clips.length : 0, pos: has() ? (tlPos() ?? pos) : 0, mode, zone, vol: (typeof AU !== 'undefined' && AU) ? AU.vol : null, selClips: [...selClips], selTracks: [...selTracks], idle: editIdle(), cams: has() ? D.cams.map(c => c.key) : [], tracks: has() ? rowsLayout().filter(r => r.kind === 'v' || r.kind === 'a').map(r => ({ key: r.key, kind: r.kind, name: r.name })) : [] }) });
    register({ id: 'state.clips', plugin: true, label: '片段清單（id、機位、時間軸秒）', group: 'query', enabled: has, run: () => D.clips.map(c => ({ id: c.id, camera: c.camera, tl_s: c.tl_s, dur_s: c.dur_s })) });
    register({ id: 'tl.seek', plugin: true, label: '移動播放頭到時間軸秒', group: 'tl', params: { t: { type: 'number', required: true } }, enabled: has, run: async a => { seekTl(a.t); if (mode === 'prog') { pos = a.t; onTick(); } await sleep(150); return { t: a.t }; } });
    register({ id: 'tl.select', plugin: true, label: '選取片段（clipIds 空陣列＝取消）', group: 'tl', params: { clipIds: { type: 'array', required: true } }, enabled: has, run: a => { zone = 'tl'; selOne(null); for (const id of a.clipIds) { clipOf(id); selClips.add(id); } selClip = a.clipIds.length ? a.clipIds[a.clipIds.length - 1] : null; draw(); return { sel: [...selClips] }; } });
    /* 3) 時間軸片段右鍵選單（tlMenu） */
    register({ id: 'clip.cam', label: '換到指定機位（片段選單「換到…」）', group: 'clip', params: { clipId: P.clipId, cam: { type: 'string', required: true } }, enabled: () => canEdit() && mode === 'prog', menu: ['tlMenu.cam:<key>'], run: a => camOverrideClip(clipOf(a.clipId), camKey(a.cam)) });
    register({ id: 'clips.cam', label: '多選換機位（全部換到同一台、一次復原）', group: 'clip', params: { clipIds: { type: 'array', required: true }, cam: { type: 'string', required: true } }, enabled: () => canEdit() && mode === 'prog', run: a => camOverrideBatch(a.clipIds.map(clipOf), camKey(a.cam)) });
    register({ id: 'clip.cut', label: '剪掉這段', group: 'clip', params: { clipId: P.clipId }, enabled: canEdit, menu: ['tlMenu.cut'], run: a => { clipOf(a.clipId); selOne(a.clipId); return deleteSelClip(); } });
    register({ id: 'clip.split', label: '切開（t＝時間軸秒；沒給＝播放頭在這段裡用播放頭，否則這段中間）', group: 'clip', params: { clipId: P.clipId, t: { type: 'number' } }, enabled: canEdit, menu: ['tlMenu.split'], run: a => { const c = clipOf(a.clipId), p = tlPos() ?? pos; return splitAt(a.t != null ? a.t : (p > c.tl_s && p < c.tl_s + c.dur_s ? p : c.tl_s + c.dur_s / 2)); } });
    register({ id: 'clip.restoreSeam', label: '恢復接點（這段與下一段）', group: 'clip', params: { clipId: P.clipId }, enabled: canEdit, menu: ['tlMenu.seam'], run: a => restoreSeam(clipOf(a.clipId)) });
    register({ id: 'clip.keep', label: '標記為手動保留', group: 'clip', params: { clipId: P.clipId }, enabled: canEdit, menu: ['tlMenu.keep'], run: a => keepClip(clipOf(a.clipId)) });
    register({ id: 'clip.jumpTx', label: '跳到這段的逐字稿', group: 'clip', params: { clipId: P.clipId }, enabled: has, menu: ['tlMenu.tx'], run: a => jumpTx(clipOf(a.clipId)) });
    register({ id: 'clip.removeSource', label: '移除這條軌的來源檔', group: 'clip', params: { clipId: P.clipId }, enabled: has, menu: ['tlMenu.rmsrc'], run: a => { const r = rowOfClip(clipOf(a.clipId)); if (!r) return { error: '找不到軌道' }; return deleteTracks([r.key]); } });
    register({ id: 'clip.selectAll', label: '全選片段', group: 'clip', enabled: has, menu: ['tlMenu.selall'], run: () => { zone = 'tl'; selectAllClips(); return { sel: [...selClips].length }; } });
    /* 4) 軌頭右鍵選單（thMenu）、新增軌道、標記列 */
    register({ id: 'track.solo', label: '獨奏／取消獨奏', group: 'track', params: { track: P.track }, enabled: has, menu: ['thMenu.solo'], run: a => toggleSolo(a.track) });
    register({ id: 'track.mute', label: '靜音／取消靜音', group: 'track', params: { track: P.track }, enabled: has, menu: ['thMenu.mute'], run: a => toggleMute(a.track) });
    register({ id: 'track.hide', label: '隱藏這軌', group: 'track', params: { track: P.track }, enabled: has, menu: ['thMenu.hide'], run: a => hideTrack(a.track) });
    register({ id: 'track.lock', label: '鎖定／解除鎖定軌道', group: 'track', params: { track: P.track }, enabled: has, menu: ['thMenu.lock'], run: a => toggleLock(a.track) });
    register({ id: 'track.rename', label: '重新命名講話者（給 name 直接套用，沒給＝開改名框）', group: 'track', params: { track: P.track, name: { type: 'string' } }, enabled: has, menu: ['thMenu.rename'], auto: 'rn.ok',
      run: async a => { openRename(a.track); if (a.name == null || document.getElementById('rn').hidden) return { open: true }; document.getElementById('rnIn').value = a.name; await doRename(); return { name: a.name }; } });
    register({ id: 'track.delete', label: '刪除軌道（清掉來源，素材檔不刪；可復原）', group: 'track', params: { tracks: { type: 'array', required: true } }, enabled: has, menu: ['thMenu.deltrack'], run: a => deleteTracks(a.tracks) });
    register({ id: 'track.splitAudio', label: '拆出音軌／併回影像（影像軌自帶聲音變獨立音軌；on 省略＝切換；可復原）', group: 'track', params: { track: P.track, on: { type: 'boolean' } }, enabled: has, menu: ['thMenu.cvsplit'],
      run: async a => { const k = String(a.track).replace(/^cv:/, ''); if (!camOf(k)) return { error: '找不到影像軌 ' + a.track }; const on = a.on != null ? !!a.on : !(D.audio || []).some(x => x.cam === k); await splitCamAudio(k, on); return { on, audio: (D.audio || []).map(x => x.key) }; } });
    register({ id: 'track.addVideo', label: '新增影像軌', group: 'track', auto: 'tl.toolAdd', menu: ['thMenu.addv'], run: () => addTrack('v') });
    register({ id: 'track.addAudio', label: '新增聲音軌', group: 'track', auto: 'tl.toolAdd', menu: ['thMenu.adda'], run: () => addTrack('a') });
    register({ id: 'markers.exportCsv', label: '匯出標記 CSV', group: 'marker', enabled: has, menu: ['thMenu.markersCsv'], run: () => exportMarkersCsv() });
    register({ id: 'marker.done', plugin: true, label: '標記完成／改回未確認', group: 'marker', params: { key: { type: 'string', required: true } }, enabled: has, run: a => { const m = (D.markers || []).find(q => q.key === a.key); if (!m) return { error: '找不到標記 ' + a.key }; return markDone(m); } });
    register({ id: 'mix.set', label: '設定主混音（素材庫的音檔或影片）', group: 'audio', params: { file: { type: 'string', required: true } }, auto: 'who.mix', menu: ['tlMenu.mix:<name>'], run: async a => (await applyMix(a.file)) ? { ok: true } : { error: '指定失敗' } });
    register({ id: 'audio.masterMute', plugin: true, label: '主音量靜音／取消', group: 'audio', auto: 'mon.mute', run: () => { toggleMaster(); return { muted: AU.muted }; } });
    register({ id: 'audio.volume', plugin: true, label: '主音量（0～130）', group: 'audio', params: { v: { type: 'number', required: true } }, auto: 'mon.vol', run: a => { setVol(a.v); return { vol: AU.vol }; } });
    /* 5) 逐字稿右鍵選單（txMenu）與逐字稿工具 */
    const txR = () => { try { return selRange(); } catch (e) { return null; } };
    register({ id: 'tx.cut', label: '剪掉選取的字', group: 'tx', enabled: () => has() && !!txR(), menu: ['txMenu.cut'], run: () => cutRange(txR()) });
    register({ id: 'tx.keep', label: '恢復選取的字', group: 'tx', enabled: () => has() && !!txR(), menu: ['txMenu.keep'], run: () => keepRange(txR()) });
    register({ id: 'tx.selectAll', label: '逐字稿全選', group: 'tx', enabled: has, menu: ['txMenu.all'], run: () => { zone = 'tx'; selectAllHere(); } });
    register({ id: 'tx.undo', label: '復原（逐字稿選單）', group: 'tx', enabled: has, menu: ['txMenu.undo'], run: () => undoLast() });
    register({ id: 'tx.reelPick', label: '把選取的字加入／移出 Reel 挑句', group: 'tx', enabled: () => reelCan() && !!txR(), menu: ['txMenu.pick'], run: () => ({ ok: reelToggle(txR().els) }) });
    register({ id: 'tx.reelNew', label: '用挑的句子建立 Reel 子專案（開對話框）', group: 'tx', enabled: () => reelCan() && !!(txR() || reelPicks.size), menu: ['txMenu.reel'], run: () => reelOpen(txR() ? txR().els : []) });
    register({ id: 'tx.edit', label: '改字模式開／關', group: 'tx', params: { on: { type: 'boolean' } }, enabled: has, auto: 'tx.edit', run: a => { setTxEdit(a.on); return { on: txEditing }; } });
    register({ id: 'tx.captions', label: '產生字幕（captions/captions.srt）', group: 'tx', enabled: has, auto: 'tx.captions', run: () => document.getElementById('capBtn').onclick() });
    register({ id: 'tx.captionsShow', label: '顯示字幕 開／關（監視器與 MP4 輸出；鈕在播控列音量左邊）', group: 'tx', enabled: has, auto: 'mon.captionsShow', run: () => capToggle() });   /* 2026-11-08 */
    register({ id: 'tx.captionsStyle', plugin: true, label: '字幕樣式（preset：core/caption_styles.json，跟短片同名；在「產生字幕」右鍵選單）', group: 'tx', params: { preset: { type: 'string' } }, enabled: () => !!(CAP && CAP.ass), auto: 'tx.captions', run: async a => { if (a.preset && CAP.style.preset !== a.preset) await capSet({ preset: a.preset }, '字幕樣式'); return { preset: CAP.style.preset }; } });
    register({ id: 'tx.captionsReveal', label: '在檔案總管顯示字幕檔', group: 'tx', enabled: () => !document.getElementById('capReveal').hidden, auto: 'tx.captionsReveal', run: () => document.getElementById('capReveal').click() });
    register({ id: 'tx.find', plugin: true, label: '搜尋逐字稿（q 空＝只開搜尋列）', group: 'tx', params: { q: { type: 'string' } }, enabled: has, auto: 'tx.findInput', run: a => { openFind(); if (a.q != null) { document.getElementById('txFindIn').value = a.q; runFind(a.q, true); } return { hits: FIND.hits.length }; } });
    for (const [id, el, l] of [['tx.findNext', 'txFindNext', '搜尋：下一個'], ['tx.findPrev', 'txFindPrev', '搜尋：上一個'], ['tx.findClose', 'txFindX', '關閉搜尋']])
      register({ id, plugin: true, label: l, group: 'tx', enabled: () => !document.getElementById('txFind').hidden, auto: AUTO_ID[el], run: () => document.getElementById(el).click() });
    /* 6) 工具列：模式切換、分頁、重載、素材庫、流程 */
    register({ id: 'view.mode', plugin: true, label: '畫面：目前剪輯／原始影片／四台', group: 'view', params: { mode: { type: 'string', required: true, enum: ['prog', 'cmp', 'grid'] }, cam: { type: 'string' } }, enabled: has, auto: 'mon.prog／mon.cmp／mon.grid／mon.cam',
      run: async a => { if (a.mode === 'cmp') { if (a.cam) document.getElementById('cmpCam').value = a.cam; await loadMode('cmp', document.getElementById('cmpCam').value || null); } else if (a.mode === 'grid') { if (!D.grid) return { error: '沒有四台畫面' }; await loadMode('grid'); } else await loadMode('prog'); return { mode }; } });
    register({ id: 'view.tab', plugin: true, label: '切換分頁（逐字稿／流程／素材庫／人物對應）', group: 'view', params: { tab: { type: 'string', required: true, enum: ['tx', 'flow', 'bin', 'who'] } }, auto: 'tx.tab／flow.tab／bin.tab／who.tab', run: a => { showTab(a.tab); return { tab: a.tab }; } });
    register({ id: 'view.flow', label: '分析流程（切到流程分頁）', group: 'view', auto: 'flow.tab', run: () => { showTab('flow'); return { tab: 'flow' }; } });
    register({ id: 'bin.loadDir', label: '載入素材資料夾（給 path 不開對話框）', group: 'bin', params: { path: { type: 'string' } }, auto: 'bin.loadDir', run: async a => { if (a.path) return addMedia([a.path]); const r = await window.APP.call('pick_media', { dir: true }); return r && r.paths && r.paths.length ? addMedia(r.paths) : { cancel: true }; } });
    register({ id: 'bin.addFile', label: '加入單一素材檔（給 paths 不開對話框）', group: 'bin', params: { paths: { type: 'array' } }, auto: 'bin.addFile', run: async a => { if (a.paths) return addMedia(a.paths); const r = await window.APP.call('pick_media', {}); return r && r.paths && r.paths.length ? addMedia(r.paths) : { cancel: true }; } });
    register({ id: 'bin.remove', label: '從素材庫移除（不刪實體檔）', group: 'bin', params: { path: { type: 'string', required: true }, name: { type: 'string' } }, menu: ['tlMenu.binrm'], run: a => removeMedia(a.path, a.name || a.path.split(/[\\/]/).pop()) });
    register({ id: 'asset.fetch', label: '抓素材（網路圖片／影片／音檔存進專案「網路素材」，先進素材庫待確認；授權不明拒絕）', group: 'bin', params: { url: { type: 'string', required: true }, page: { type: 'string' }, author: { type: 'string' }, license: { type: 'string' }, title: { type: 'string' } },
      run: a => window.APP.call('web_fetch', a) });   /* aifetch（2026-12-01 作者）：本體在 main.js webFetchCmd（cli.js／AI 走 cmdDispatch 直接到主程序，短片版面也能用） */
    register({ id: 'bin.rescan', label: '重新掃描素材（素材庫 ⋯；機位、講話者、主混音）', group: 'bin', auto: 'bin.more', menu: ['tlMenu.rescan'], run: () => runStep('only', 'rescan', '重新掃描素材') });   /* #25：原流程分頁「影片分析」按鈕改名移到素材庫 */
    register({ id: 'flow.group', label: '自動化：跑一組（full／trim_words／trim_gaps 只開確認視窗，使用者按了才跑；analyze＝AI分析、camswitch＝自動切換機位、trim_words＝移除贅字、trim_gaps＝修剪停頓（這兩組會刪東西，使用者要剪才跑）、full＝全自動執行（含剪除）、video＝對齊＋切機位（不做逐字稿；對時改過要重算用這個）；同點流程分頁的鈕）', group: 'flow', params: { group: { type: 'string', required: true, enum: ['analyze', 'camswitch', 'trim_words', 'trim_gaps', 'full', 'video'] } }, auto: 'flow.group.<group>',
      run: a => { if (ASK_GROUPS.includes(a.group)) return askRun(a.group); const g = (flowGroups || []).find(x => x.id === a.group); runStep('group', a.group, g ? g.name : a.group); return { group: a.group }; } });   /* #25 */
    register({ id: 'flow.runAll', label: '自動化：全自動執行（含移除贅字、修剪停頓；只開確認視窗，使用者按了才跑）', group: 'flow', auto: 'flow.runAll', run: () => askRun('full') });
    register({ id: 'flow.continue', label: '自動化：繼續', group: 'flow', auto: 'flow.continue', run: () => runStep('continue', null, '繼續') });
    register({ id: 'flow.export', label: '輸出…（匯出到剪輯軟體、MP4 視窗）', group: 'flow', run: () => window.APP.call('open_export') });
    register({ id: 'flow.step', label: '自動化：跑單一步驟（進階逐步執行已收掉，改為指令／AI 才能單步；cleanup／cuts 會刪內容、transcript 會蓋掉改過的字，只開確認視窗）', group: 'flow', params: { step: { type: 'string', required: true } }, auto: 'flow.step.<step>',
      run: async a => { if (ASK_STEPS.includes(a.step) || (a.step === 'transcript' && ((await window.APP.call('tx_edited').catch(() => null)) || {}).n)) return askRun(null, a.step);   /* 單獨按逐字稿＝整支重聽：有改過的字先問 */ showTab('flow'); const st = (FLOW && FLOW.steps || []).find(s => s.id === a.step); if (!st && a.step !== 'rescan') return { error: '找不到步驟 ' + a.step }; runStep('only', a.step, st ? st.name : '重新掃描素材'); return { step: a.step }; } });   /* 2026-11-21：流程頁拿掉「進階：逐步執行」，單步只剩這個指令（AI／測試）；做代理檔移到素材庫 ⋯ */
    for (const c of REG.values()) if (c.auto == null) { const k = Object.entries(AUTO_ID).find(([, v]) => v === c.id); if (k) c.auto = k[1]; }
    watch();
  }
  root.CMD = { register, list, describe, run, hit, demo, has: id => REG.has(id), ids: () => [...REG.keys()], menuCmd, MENU, tagAll, AUTO_ID, installBuiltins };
})(window);
