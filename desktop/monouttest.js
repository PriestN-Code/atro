/* A2 監視器獨立視窗回歸（Mac；主程序跑，EDITDESK_MONOUTTEST=1；設計 knowledge/設計_監視器獨立視窗_A2.md §五 步 2、3 的驗收）
   結果寫 HOME/logs/monouttest.json（每段 ok＋數字）。量法：
   - d＝host（影片實際所在的 NSView）在螢幕上的矩形 vs 該在的矩形（彈出＝獨立視窗內容區；放回＝預覽頁監視器區塊＋pad）四邊最大差（點）
   - 掉格＝mpv frame-drop-count 的增量；播放位置跳動＝time-pos 增量與經過時間的差
   只動自己開的視窗，不碰真滑鼠（快捷鍵用 webContents.sendInputEvent 送進獨立視窗的頁面） */
const fs = require('fs'), path = require('path');
const wait = ms => new Promise(r => setTimeout(r, ms));

exports.run = async function run(c) {
  /* 螢幕避讓（作者 2026-11-26：SONY 那台正在用，測試視窗不准出現在上面）：MOT_AVOID="x,y,w,h"（DIP，可多組用 ; 分隔）——任何視窗（含獨立視窗）跟這些矩形相交就立刻移到主螢幕工作區；每 250ms 巡一次 */
  if (process.env.MOT_AVOID) { const AV = process.env.MOT_AVOID.split(';').map(t => t.split(',').map(Number)), E = require('electron'), hit = b => AV.some(([x, y, w, h]) => b.x < x + w - 20 && x + 20 < b.x + b.width && b.y < y + h - 20 && y + 20 < b.y + b.height);
    const guard = () => { try { for (const w of E.BaseWindow.getAllWindows()) { if (w.isDestroyed() || w.isFullScreen()) { if (!w.isDestroyed() && w.isFullScreen() && hit(w.getBounds())) w.setFullScreen(false); continue; } const b = w.getBounds(); if (hit(b)) { const wa = E.screen.getPrimaryDisplay().workArea; w.setBounds({ x: wa.x + 40, y: wa.y + 40, width: Math.min(b.width, wa.width - 80), height: Math.min(b.height, wa.height - 80) }); c.log('monouttest: 視窗在避讓螢幕上，已移回主螢幕', JSON.stringify(b)); } } } catch (e) {} };
    guard(); setInterval(guard, 250); }
  const R = { t0: new Date().toISOString(), layout: c.LAYOUT, page: c.previewPage, steps: {} }, out = path.join(c.HOME, 'logs', 'monouttest.json');
  const save = () => { try { fs.writeFileSync(out, JSON.stringify(R, null, 1)); } catch (e) {} };
  const step = (k, v) => { R.steps[k] = v; c.log('monouttest', k, JSON.stringify(v).slice(0, 400)); save(); };
  const prop = async k => { const v = await c.mpvCmd(['get_property', k]); return v && v.error ? null : v; };
  const pv = js => c.previewView.webContents.executeJavaScript(js).catch(e => 'ERR ' + e.message);
  const ov = js => c.monOutView ? c.monOutView.webContents.executeJavaScript(js).catch(e => 'ERR ' + e.message) : Promise.resolve('NOVIEW');
  const pos = async () => [Date.now(), Number(await prop('time-pos')) || 0];
  const drops = async () => Number(await prop('frame-drop-count')) || 0;
  const rewind = async () => { const p = Number(await prop('time-pos')) || 0, d = Number(await prop('duration')) || 0; if (d && p > d - 12) { await c.mpvCmd(['seek', 0, 'absolute']); await wait(400); } await c.mpvCmd(['set_property', 'pause', false]); await wait(200); };   /* 短片只有 30 多秒：快播完就倒回開頭，量跳動／控制列才不會撞到片尾 */
  const pageOut = () => pv("({ out: document.body.classList.contains('mon-out'), rect: window.__monRect || null, hint: !!document.querySelector('.monout-hint:not([hidden])'), btn: (() => { const b = document.getElementById('monPopBtn'); return b ? { hidden: b.hidden, pressed: b.getAttribute('aria-pressed') } : null; })() })");
  /* pop1：獨立視窗「進全螢幕→離開」畫面範圍（mpv 畫面要填滿內容區、置中；過場不能卡住）。screencapture -l 拍獨立視窗本身，nativeImage 讀像素：
     內容區（標題列以下）非黑像素的外框 vs 內容區——影片依比例留黑邊，所以判準＝外框置中（中心差 ≤3%）且寬或高其中一邊填滿（≥97%） */
  const shotFit = async (tag, again) => { const s = c.monSnap(); if (!s.outWid) return { tag, err: 'no wid' };
    const f = path.join(c.HOME, 'logs', 'pop1_' + tag + '.png'); try { fs.unlinkSync(f); } catch (e) {}
    let se = ''; await new Promise(r => require('child_process').execFile('/usr/sbin/screencapture', ['-x', '-o', '-l' + s.outWid, f], (e, o, er) => { se = String(er || (e && e.message) || ''); r(); }));
    if (!fs.existsSync(f) && !again) { c.monOutWin.show(); c.monOutWin.focus(); await wait(900); const r2 = await shotFit(tag, true); r2.retried = { se: se.trim(), occ: s.outOcc }; return r2; }   /* 台前調度：測試 App 不是前景 App 時（作者正在用電腦），視窗會被收到左邊的條（CGWindow X 負值、occlusionState 沒有 visible）＝拍不到；叫回舞台再拍一次 */
    if (!fs.existsSync(f)) return { tag, err: 'no shot', se: se.trim(), occ: s.outOcc, wid: s.outWid, b: c.monOutWin.getBounds() };
    const img = require('electron').nativeImage.createFromPath(f), sz = img.getSize(), bm = img.toBitmap(), W = sz.width, H = sz.height;
    const wb = c.monOutWin.getBounds(), cb = c.monOutWin.getContentBounds(), k = W / wb.width, top = Math.round((cb.y - wb.y) * k) + 2;   /* 標題列以下 */
    let x0 = W, y0 = H, x1 = -1, y1 = -1; for (let y = top; y < H; y += 2) for (let x = 0; x < W; x += 2) { const i = (y * W + x) * 4; if (bm[i] + bm[i + 1] + bm[i + 2] > 60) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; } }
    const cw = W, ch = H - top + 2; if (x1 < 0) return { tag, img: [W, H], blank: true, s: { native: s.outNative, mask: s.outMask, d: s.d } };
    const bw = x1 - x0 + 2, bh = y1 - y0 + 2, dcx = Math.abs((x0 + x1) / 2 - W / 2) / W, dcy = Math.abs((y0 + y1) / 2 - (top + H) / 2) / ch, fill = Math.max(bw / cw, bh / ch);
    return { tag, ok: dcx <= 0.03 && dcy <= 0.03 && fill >= 0.97, img: [W, H], box: [x0, y0, bw, bh], top, dcx: +dcx.toFixed(3), dcy: +dcy.toFixed(3), fill: +fill.toFixed(3), s: { native: s.outNative, mask: s.outMask, d: s.d, host: s.host, proxy: s.proxy, want: s.want } }; };
  /* R3（2026-11-27）：訪談 2×2 即時四格（沒有格子檔）＋獨立視窗。主畫面＝網頁四格（GW.on：mpv 只放聲音、四格是網頁 <video>）；彈出＝網頁蓋不到獨立視窗 → 換回 mpv xstack（獨立視窗裡要看得到四格）；收回＝回網頁四格。
     EDITDESK_MONOUTTEST=grid 只跑這段；全套在最後 final_back 前也跑（不是訪談或沒有即時四格＝skip） */
  const gridStep = async () => {
    const st = () => pv("(async () => ({ mode, on: !!(window.__gw && __gw.on), web: !!(window.__gw && __gw.web), live: !!(D && D.grid && D.grid.live), lv: String(await mpv('get_property', 'lavfi-complex')).slice(0, 12), cells: window.__gw ? __gw.cells.filter(x => x.v.src && x.v.readyState >= 2).length : 0 }))()");
    const s0 = await st(); if (!s0 || s0.live !== true) { step('grid_pop', { ok: true, skip: 'no live grid', s0 }); return; }
    if (c.monSnap().out) { c.monPop(false, 'test'); await wait(1200); }
    await pv("(async () => { await mpv('set_property', 'pause', true); await loadMode('grid', null, 120); })()"); await wait(3000); const a = await st();
    c.monPop(true, 'test'); await wait(3000); const b = await st(), vo = await prop('video-out-params'), bw = vo && vo.w;
    await c.mpvCmd(['set_property', 'pause', false]); await wait(800); const p0 = await pos(); await wait(4000); const p1 = await pos(); await c.mpvCmd(['set_property', 'pause', true]);
    c.monPop(false, 'test'); await wait(3500); const d = await st();
    await pv("loadMode('prog')"); await wait(1500);
    step('grid_pop', { ok: process.platform === 'win32' ? (/^\[vid/.test(a.lv) && /^\[vid/.test(b.lv) && /^\[vid/.test(d.lv) && bw === 1920 && (p1[1] - p0[1]) >= 3.5) : (a.on && a.cells > 0 && !b.on && /^\[vid/.test(b.lv) && bw === 1920 && d.on && d.cells > 0),   /* R3：網頁四格只在 Mac；Windows 仍是 mpv lavfi 四格（主畫面、獨立視窗都是 [vid…]），判準＝三處都在 lavfi 四格、輸出寬 1920、播放前進 ≥3.5 s／4 s */ main: a, out: { ...b, voW: bw, adv: +(p1[1] - p0[1]).toFixed(2), el: (p1[0] - p0[0]) / 1000 }, back: d });
  };
  if (process.env.EDITDESK_MONOUTTEST === 'grid') { try { let dur = 0; for (let i = 0; i < 120 && !(dur > 0); i++) { await wait(500); dur = Number(await prop('duration')) || 0; } await wait(1500); await gridStep(); } catch (e) { step('error', { ok: false, e: String(e && e.stack || e) }); }
    R.ok = Object.values(R.steps).every(x => x.ok); R.t1 = new Date().toISOString(); save(); return c.quit(); }
  if (process.env.EDITDESK_MONOUTTEST === 'native') {   /* 只做 pop1：綠點原生全螢幕進出 N 次（MOT_FULL_N，預設 3），每次量過場有沒有完成＋畫面範圍 */
    let dur = 0; for (let i = 0; i < 120 && !(dur > 0); i++) { await wait(500); dur = Number(await prop('duration')) || 0; }
    await c.mpvCmd(['set_property', 'pause', true]); await c.mpvCmd(['seek', Math.min(5, dur / 3), 'absolute']);
    c.monPop(true, 'test'); await wait(1200); c.monOutWin.setBounds({ x: 160, y: 120, width: 960, height: 540 }); await wait(900);
    const ev = []; for (const e of ['enter-full-screen', 'leave-full-screen']) c.monOutWin.on(e, () => ev.push([e, Date.now()]));
    const until = async (fn, ms) => { const t0 = Date.now(); while (Date.now() - t0 < ms) { if (fn()) return Date.now() - t0; await wait(100); } return -1; };
    const rows = [await shotFit('before')]; let bad = rows[0].ok ? 0 : 1; const n = +process.env.MOT_FULL_N || 3;
    for (let i = 0; i < n; i++) {
      const e0 = ev.length; c.monOutWin.setFullScreen(true); const tIn = await until(() => ev.slice(e0).some(x => x[0] === 'enter-full-screen'), 6000); await wait(1200);
      const a = await shotFit('in' + i); a.tIn = tIn;
      const e1 = ev.length; c.monOutWin.setFullScreen(false); const tOut = await until(() => ev.slice(e1).some(x => x[0] === 'leave-full-screen'), 6000); await wait(1200);
      const b = await shotFit('out' + i); b.tOut = tOut; b.native = c.monOutWin.isFullScreen();
      const ok = a.ok && tIn >= 0 && b.ok && tOut >= 0 && !b.native; if (!ok) bad++; rows.push({ i, ok, a, b });
      R.steps.native_full = { ok: false, done: i + 1, of: n, rows }; save(); if (tOut < 0) break; }
    R.steps.native_full = { ok: bad === 0, bad, rows }; save();
    /* 作者 0.5.87-44 閃退的順序：綠點進原生全螢幕 → 按控制列的全螢幕鈕（以前＝在原生全螢幕上再疊 simple fullscreen，改了 styleMask）→ 綠點離開 → 過場卡住、再按＝SIGABRT。
       現在：原生全螢幕中按全螢幕鈕＝離開原生全螢幕；之後綠點進出都要完成、畫面填滿 */
    { const mix = []; let mb = 0;
      const e0 = ev.length; c.monOutWin.setFullScreen(true); const tIn = await until(() => ev.slice(e0).some(x => x[0] === 'enter-full-screen'), 6000); await wait(1200);
      const e1 = ev.length; await ov("document.getElementById('bFull').click()"); const tBtn = await until(() => ev.slice(e1).some(x => x[0] === 'leave-full-screen'), 6000); await wait(1200);
      const s1 = c.monSnap(); const a = await shotFit('mix_btn'); const ok1 = tIn >= 0 && tBtn >= 0 && !c.monOutWin.isFullScreen() && !c.monOutWin.isSimpleFullScreen() && a.ok && (s1.outMask & 0x4000) === 0; if (!ok1) mb++; mix.push({ step: 'native→button', ok: ok1, tIn, tBtn, simple: c.monOutWin.isSimpleFullScreen(), native: c.monOutWin.isFullScreen(), mask: s1.outMask, a });
      for (let i = 0; i < 2; i++) { const e2 = ev.length; c.monOutWin.setFullScreen(true); const t2 = await until(() => ev.slice(e2).some(x => x[0] === 'enter-full-screen'), 6000); await wait(1000); const e3 = ev.length; c.monOutWin.setFullScreen(false); const t3 = await until(() => ev.slice(e3).some(x => x[0] === 'leave-full-screen'), 6000); await wait(1200);
        const b = await shotFit('mix_after' + i); const ok2 = t2 >= 0 && t3 >= 0 && !c.monOutWin.isFullScreen() && b.ok; if (!ok2) mb++; mix.push({ step: 'native again', ok: ok2, t2, t3, b }); if (t3 < 0) break; }
      /* 原生全螢幕中直接放回（⌘⇧M／關窗）：要先離開原生全螢幕再藏，主畫面恢復 */
      { const e4 = ev.length; c.monOutWin.setFullScreen(true); await until(() => ev.slice(e4).some(x => x[0] === 'enter-full-screen'), 6000); await wait(1000); c.monPop(false, 'test'); await wait(2500); const s = c.monSnap(); const ok3 = !s.out && s.inMain && s.d != null && s.d <= 1 && !c.monOutWin.isFullScreen() && !c.monOutWin.isVisible(); if (!ok3) mb++; mix.push({ step: 'native→back', ok: ok3, d: s.d, native: c.monOutWin.isFullScreen(), vis: c.monOutWin.isVisible() });
        c.monPop(true, 'test'); await wait(1500); const a2 = await shotFit('mix_repop'); const ok4 = a2.ok && !c.monOutWin.isFullScreen(); if (!ok4) mb++; mix.push({ step: 'repop', ok: ok4, a2 }); }
      R.steps.native_mix = { ok: mb === 0, bad: mb, rows: mix }; if (mb) bad++; }
    /* 最大化（⌥綠點／雙擊標題列＝zoom）→還原、改大小：畫面範圍每次都要填滿內容區 */
    { if (c.monOutWin.isSimpleFullScreen()) { c.monOutFull(false); await wait(900); } const zr = []; let zb = 0;
      const chk = async (tag, f) => { f(); await wait(1000); const r = await shotFit(tag); if (!r.ok) zb++; zr.push(r); };
      await chk('zoom_max', () => c.monOutWin.maximize()); await chk('zoom_back', () => c.monOutWin.unmaximize());
      await chk('size_tall', () => c.monOutWin.setBounds({ x: 200, y: 60, width: 420, height: 760 })); await chk('size_wide', () => c.monOutWin.setBounds({ x: 100, y: 200, width: 1200, height: 420 }));
      await chk('zoom_max2', () => c.monOutWin.maximize()); await chk('zoom_back2', () => c.monOutWin.unmaximize());
      R.steps.zoom_resize = { ok: zb === 0, bad: zb, rows: zr }; if (zb) bad++; }
    R.ok = bad === 0; R.t1 = new Date().toISOString(); save(); return c.quit();
  }
  /* ig1（作者 0.5.87-44 實機：獨立視窗放大後 IG 介面預覽疊圖被拉成整個視窗寬、字卡變形）：疊在影片上的 osd 層（介面預覽＝ASS 疊圖、v1 字卡＝ASS、v2 字卡＝overlay-add 點陣）
     一律要對齊「影片內容矩形」並保持比例，視窗任意比例／最大化／原生全螢幕都一樣。量法：mpv `screenshot-to-file window`（含 osd 疊圖，不靠螢幕截圖、不受台前調度影響）——
     同一格暫停畫面上，關疊層的基準圖 vs 開了某個疊層的圖，逐像素相減的外框＝該疊層實際畫在哪；影片矩形取 mpv osd-dimensions（w,h,ml,mt,mr,mb）。
     判準：① 外框在影片矩形內（±2px）；② 外框相對影片矩形的位置／大小跟「剛好 9:16 的視窗」（疊層本來就對的那種）一致（±2px）；字卡外框的寬高比不變（±2%）。
     MOT_NOFS=1 略過原生全螢幕（會切 Space，打擾正在用電腦的人）。 */
  if (process.env.EDITDESK_MONOUTTEST === 'ig1') {
    let dur = 0; for (let i = 0; i < 120 && !(dur > 0); i++) { await wait(500); dur = Number(await prop('duration')) || 0; }
    const st = await pv(`(async () => { const S = window.REEL && window.REEL.store, MON = window.ReelMonitor, CR = window.CardRender; for (let i = 0; i < 60 && !(S && S.data && S.data.media && MON && CR && CR.ready && CR.ready()); i++) await new Promise(r => setTimeout(r, 500));
      if (!(S && S.data && MON)) return { err: 'no store' }; const t0 = 1.0, out = { ids: [] };
      const v1 = S.addCard('title', t0, { text: '這是車車', x: 300, y: 1500 }); out.ids.push(v1 && v1.id);
      const k = CR && CR.tpls && CR.tpls()[0], key = k && (k.key || k.id || k.k), c2 = key && CR.newCard ? CR.newCard(key) : null;
      if (c2) { c2.id = 'ig1v2'; c2.start_s = t0; c2.dur = 3; c2.x = 480; c2.y = 820; S.editCards('ig1', L => { L.push(c2); }); out.ids.push(c2.id); out.tpl = key; }
      S.select(null); await new Promise(r => setTimeout(r, 400)); MON.seek(t0 + 1.5); await new Promise(r => setTimeout(r, 600)); return out; })()`);
    step('prep', { ok: !!(st && st.ids && st.ids[0]), st });
    if (!(st && st.ids && st.ids[0])) { R.ok = false; save(); return c.quit(); }
    await c.mpvCmd(['set_property', 'pause', true]);
    /* 疊層狀態：sim＝介面預覽 ig／off；cards＝要顯示的字卡 id 陣列（其餘把 start_s 移到片尾之後＝同一格畫面上看不到） */
    const setS = async (sim, show) => pv(`(async () => { const S = window.REEL.store, MON = window.ReelMonitor, ids = ${JSON.stringify(st.ids)}, show = ${JSON.stringify(show)}; MON.setSim(${JSON.stringify(sim)});
      S.editCards('ig1 state', L => { const T0 = window.__ig1T0 = window.__ig1T0 || {}; for (const i of ids) T0[i] = 1.0; for (const c of L) { if (!(c.id in T0)) T0[c.id] = c.start_s; c.start_s = show.includes(c.id) ? T0[c.id] : 9000; } }); S.select(null);
      await new Promise(r => setTimeout(r, 900)); return true; })()`);
    const grab = async tag => { const f = path.join(c.HOME, 'logs', 'ig1_' + tag + '.png'); try { fs.unlinkSync(f); } catch (e) {}
      if (process.platform === 'win32') {   /* Windows：mpv 是 SetParent 進 host 的子視窗，`screenshot-to-file window` 不回（ig1 reel 整輪卡到逾時）→ 改螢幕擷取獨立視窗內容區（子視窗含 osd 疊圖都在螢幕合成裡）；置頂避免被別的視窗蓋到 */
        const E = require('electron'), w = c.monOutWin; w.setAlwaysOnTop(true); w.moveTop(); await wait(500);
        const od = await prop('osd-dimensions') || {}, cb = w.getContentBounds(), d = E.screen.getDisplayMatching(cb), sf = d.scaleFactor, pw = Math.round(cb.width * sf), ph = Math.round(cb.height * sf);
        const srcs = await E.desktopCapturer.getSources({ types: ['screen'], thumbnailSize: { width: Math.round(d.bounds.width * sf), height: Math.round(d.bounds.height * sf) } });
        const src = srcs.find(x => String(x.display_id) === String(d.id)) || srcs[0], full = src.thumbnail, fs0 = full.getSize();
        const x = Math.max(0, Math.round((cb.x - d.bounds.x) * sf)), y = Math.max(0, Math.round((cb.y - d.bounds.y) * sf)), cw = Math.min(od.w || pw, fs0.width - x), ch = Math.min(od.h || ph, fs0.height - y);
        const img = full.crop({ x, y, width: cw, height: ch }); try { fs.writeFileSync(f, img.toPNG()); } catch (e) {} w.setAlwaysOnTop(false); const sz = img.getSize(); return { W: sz.width, H: sz.height, bm: img.toBitmap() }; }
      const sz0 = async () => { let n = -1; for (let i = 0; i < 90; i++) { await wait(500); try { const z = fs.statSync(f).size; if (z > 0 && z === n) return z; n = z; } catch (e) {} } return 0; };   /* 大視窗（2940×1782）mpv 轉 rgba64＋存 PNG 要 8～15 秒，期間 IPC 回不來：等檔案出現且大小不再變（最多 45 秒），別重複下指令 */
      let ok = 0; for (let k = 0; k < 3 && !ok; k++) { c.mpvCmd(['screenshot-to-file', f, 'window']).catch(() => {}); ok = await sz0(); }
      const img = require('electron').nativeImage.createFromPath(f), sz = img.getSize(); return { W: sz.width, H: sz.height, bm: img.toBitmap() }; };
    const diff = (a, b, thr = 40, ya = 0, yb = 1e9) => { if (a.W !== b.W || a.H !== b.H) return null; let x0 = 1e9, y0 = 1e9, x1 = -1, y1 = -1, n = 0; const A = a.bm, B = b.bm, W = a.W;
      for (let y = Math.max(0, ya); y < Math.min(a.H, yb); y++) for (let x = 0; x < W; x++) { const i = (y * W + x) * 4; if (Math.abs(A[i] - B[i]) + Math.abs(A[i + 1] - B[i + 1]) + Math.abs(A[i + 2] - B[i + 2]) > thr) { n++; if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; } }
      return n ? { x0, y0, x1: x1 + 1, y1: y1 + 1, n } : null; };
    /* 背景整支預覽（reel_render）在跑時 mpv 會被拖慢、做好後又換檔重載＝量到一半畫面換掉；等它做完、安靜 5 秒再量（最多 150 秒） */
    const quiet = async () => { let calm = 0; for (let i = 0; i < 75 && calm < 5; i++) { const b = await pv("(() => { const s = window.ReelMonitor._state(); return !!(s.render && s.render.busy) || !!s.ld; })()"); calm = b === false ? calm + 1 : 0; await wait(b === false ? 1000 : 2000); } };
    const measure = async tag => {
      await quiet(); await wait(700); const od = await prop('osd-dimensions') || {}, W = od.w, H = od.h, AR = 9 / 16, vw = W / H > AR ? H * AR : W, vh = W / H > AR ? H : W / AR, vr = { x: (W - vw) / 2, y: (H - vh) / 2, w: vw, h: vh };   /* 影片內容矩形＝監視器 9:16 畫面依視窗大小置中縮放（osd-dimensions 的 ml／mt 是來源整張圖的邊界，短片用 zoom 裁成 9:16 時會是負的，不能用） */
      await setS('off', []); const b0 = await grab(tag + '_b0');
      await setS('ig', []); const g1 = await grab(tag + '_ig'); await setS('off', st.ids); const g2 = await grab(tag + '_cards');   /* 兩張字卡一起拍：v1 在下半（y>60%）、v2 在上半，依這條線把差異分開 */
      const rel = b => b && { l: +((b.x0 - vr.x) / vr.w).toFixed(4), t: +((b.y0 - vr.y) / vr.h).toFixed(4), r: +((b.x1 - vr.x) / vr.w).toFixed(4), b: +((b.y1 - vr.y) / vr.h).toFixed(4), ar: +((b.x1 - b.x0) / (b.y1 - b.y0)).toFixed(4) };
      const cut = Math.round(vr.y + 0.6 * vr.h), bb = { ig: diff(b0, g1), v1: diff(b0, g2, 40, cut, 1e9), v2: st.ids[1] ? diff(b0, g2, 40, 0, cut) : null };
      return { tag, win: [W, H], sz: [b0.W + 'x' + b0.H, g1.W + 'x' + g1.H, g2.W + 'x' + g2.H], vr, bb, rel: { ig: rel(bb.ig), v1: rel(bb.v1), v2: rel(bb.v2) }, out: await pageOut() }; };
    const rows = []; let ref = null, bad = 0;
    const judge = r => { const { vr } = r, why = []; if (!(vr.w > 100 && vr.h > 100)) why.push('no osd-dimensions');
      const ex = 2 + 5 * vr.w / 1080;   /* 介面預覽的細線（底部導覽列分隔線）描邊與暗邊本來就會超出 1080 畫布約 4 個單位（≈0.4%），所以外框容許 2px＋5 個單位 */
      const inside = (b, e) => b && b.x0 >= vr.x - e && b.y0 >= vr.y - e && b.x1 <= vr.x + vr.w + e && b.y1 <= vr.y + vr.h + e;
      for (const k of ['ig', 'v1', 'v2']) { if (k === 'v2' && !st.ids[1]) continue; const b = r.bb[k]; if (!b) { why.push(k + ' 沒畫出來'); continue; } if (!inside(b, k === 'ig' ? ex : 2)) why.push(k + ' 超出影片矩形');
        if (k === 'ig' && (b.x1 - b.x0) < vr.w * 0.985 - 2 || k === 'ig' && (b.y1 - b.y0) < vr.h * 0.985 - 2) why.push('ig 沒蓋滿影片矩形（被縮小或拉歪）');
        if (ref && k !== 'ig') { const q = ref.rel[k], p = r.rel[k]; if (q && p) { const v2 = k === 'v2';   /* v2 字卡帶柔邊陰影，右／下緣的外框隨縮放浮動 → 只比外框中心（±2.5%＋1px）與寬高比（±10%）；v1 比四邊（±3px）、寬高比 ±5%（外框只有幾十 px 高，差 1px＝3%） */
        const dx = (v2 ? Math.abs((p.l + p.r) - (q.l + q.r)) / 2 : Math.max(Math.abs(p.l - q.l), Math.abs(p.r - q.r))) * vr.w, dy = (v2 ? Math.abs((p.t + p.b) - (q.t + q.b)) / 2 : Math.max(Math.abs(p.t - q.t), Math.abs(p.b - q.b))) * vr.h, tol = v2 ? 0.025 * vr.w + 1 : 3;
        if (dx > tol || dy > tol) why.push(k + ' 位置／大小跟基準不同 dx=' + dx.toFixed(1) + ' dy=' + dy.toFixed(1)); if (Math.abs(p.ar / q.ar - 1) > (v2 ? 0.1 : 0.05)) why.push(k + ' 寬高比變了 ' + q.ar + '→' + p.ar); } } }
      return why; };
    /* Windows 判準：擷取圖含底部控制列（約 52 DIP，蓋在影片下緣），osd-dimensions 又含它 → 影片矩形高度量不準，垂直方向不判。只判水平＋比例：ig 寬＝影片寬（±0.5%）；v1 左右緣、寬高比跟 9:16 基準窗相同；v2 中心 x、寬高比跟基準相同。back_in_main（內嵌小畫面、被控制列與面板切到）不判。 */
    const judgeWin = r => { const why = [], q = ref && ref.rel, p = r.rel; if (r.tag === 'back_in_main') return why; const ig = p.ig;
      if (!ig) why.push('ig 沒畫出來'); else if (ig.l < -0.005 || ig.r > 1.005 || ig.r - ig.l < 0.99) why.push('ig 左右沒對齊影片寬 l=' + ig.l + ' r=' + ig.r);
      if (q && r.tag !== 'ref_9x16') { const v1 = p.v1, w1 = q.v1, v2 = p.v2, w2 = q.v2;
        if (!v1) why.push('v1 沒畫出來'); else if (Math.abs(v1.l - w1.l) > 0.004 || Math.abs(v1.r - w1.r) > 0.004 || Math.abs(v1.ar / w1.ar - 1) > 0.05) why.push('v1 水平位置／寬高比跟基準不同 ' + JSON.stringify([v1.l, v1.r, v1.ar]) + ' vs ' + JSON.stringify([w1.l, w1.r, w1.ar]));
        if (st.ids[1]) { if (!v2) why.push('v2 沒畫出來'); else if (Math.abs((v2.l + v2.r) - (w2.l + w2.r)) / 2 > 0.005 || Math.abs(v2.ar / w2.ar - 1) > 0.1) why.push('v2 中心／寬高比跟基準不同'); } }
      return why; };
    const run = async (tag, fn) => { try { await fn(); } catch (e) { rows.push({ tag, ok: false, why: ['例外 ' + e.message] }); bad++; return; } const r = await measure(tag); if (!ref && tag === 'ref') ref = r; const why = process.platform === 'win32' ? judgeWin(r) : judge(r); r.ok = why.length === 0; r.why = why; if (!r.ok) bad++; rows.push(r); R.steps.ig1 = { ok: false, done: rows.length, rows }; save(); };
    c.monPop(true, 'test'); await wait(1500);
    await run('ref_9x16', async () => { c.monOutWin.setContentSize(360, 640); await wait(1200); }); if (rows[0]) ref = rows[0];
    await run('wide_1200x420', async () => { c.monOutWin.setContentSize(1200, 420); await wait(1200); });
    await run('tall_420x900', async () => { c.monOutWin.setContentSize(420, 900); await wait(1200); });
    await run('std_960x540', async () => { c.monOutWin.setContentSize(960, 540); await wait(1200); });
    await run('maximized', async () => { c.monOutWin.maximize(); await wait(1500); });
    await run('unmaximized', async () => { c.monOutWin.unmaximize(); await wait(1500); });
    if (process.env.MOT_NOFS !== '1') {
      const settle = async (full) => { for (let i = 0; i < 40; i++) { await wait(500); const od = await prop('osd-dimensions'); if (od && od.w > 0 && (full ? c.monOutWin.isFullScreen() : !c.monOutWin.isFullScreen())) { await wait(1500); return; } } };   /* 原生全螢幕＝新 Space，過場中 mpv 的 VO 會停一陣子（IPC 逾時）；等 mpv 回應、狀態到位再量 */
      await run('native_fullscreen', async () => { c.monOutWin.setFullScreen(true); await wait(3000); await settle(true); });
      await run('native_fullscreen_left', async () => { c.monOutWin.setFullScreen(false); await wait(3000); await settle(false); });
    }
    await run('back_in_main', async () => { c.monPop(false, 'test'); await wait(2500); });
    R.steps.ig1 = { ok: bad === 0, bad, rows }; R.ok = bad === 0; R.t1 = new Date().toISOString(); save(); return c.quit();
  }
  if (process.env.EDITDESK_MONOUTTEST === 'full') {   /* 主視窗全螢幕進出 N 次（presentFull 重入閃退的重現／修後驗證；閃退＝這個 JSON 停在最後一次之前） */
    await wait(8000); const n = +process.env.MOT_FULL_N || 10, rows = [];
    for (let i = 0; i < n; i++) { for (const on of [true, false]) { c.toggleFull(on); await wait(1800); const sn = c.monSnap(); rows.push({ i, on, full: c.fullOn, d: sn.d, po: sn.presentOpts }); R.steps.full_main = { ok: false, done: rows.length, of: 2 * n, rows }; save(); } }
    R.steps.full_main.ok = rows.length === 2 * n && rows.every(r => r.full === r.on && (process.platform !== 'darwin' || (r.on ? (r.po & 10) === 10 : (r.po & 10) === 0)));   /* 全螢幕＝Dock＋選單列藏起來（2｜8），離開＝還原 */ R.ok = R.steps.full_main.ok; R.t1 = new Date().toISOString(); save(); return c.quit();
  }
  try {
    /* 0. 等專案載好（有長度）並開始播 */
    let dur = 0; for (let i = 0; i < 120 && !(dur > 0); i++) { await wait(500); dur = Number(await prop('duration')) || 0; }
    R.media = { duration: dur, w: await prop('width'), h: await prop('height'), codec: await prop('video-codec'), hwdec: await prop('hwdec-current'), fmt: await prop('video-params/pixelformat') };
    if (!(dur > 0)) { step('load', { ok: false, why: '60 秒內沒有載入影片' }); return c.quit(); }
    await c.mpvCmd(['seek', 0, 'absolute']); await c.mpvCmd(['set_property', 'pause', false]); await wait(1500);
    { const d0 = await drops(), p0 = await pos(); await wait(10000); const p1 = await pos(), d1 = await drops(); step('baseline_main_10s', { ok: true, drops: d1 - d0, adv: +(p1[1] - p0[1]).toFixed(3), el: (p1[0] - p0[0]) / 1000, snap: c.monSnap() }); }

    /* 0b.（Windows 對照組）不彈出、同樣 40 段 700ms：這台 4K 4:2:2 HEVC 是軟解、自己就會掉格與偶爾跳（見 gotchas 79）；彈出的掉格／跳動要跟這組比，不是跟 0 比 */
    if (process.platform === 'win32') { await rewind(); const d0 = await drops(); let worst = 0; for (let i = 0; i < 40; i++) { const a = await pos(); await wait(700); const b = await pos(); worst = Math.max(worst, Math.abs((b[1] - a[1]) - (b[0] - a[0]) / 1000)); }
      step('control_no_pop_40', { ok: true, drops: (await drops()) - d0, worstJump: +worst.toFixed(3) }); }
    const JT = process.platform === 'win32' && R.steps.control_no_pop_40 ? Math.max(0.35, R.steps.control_no_pop_40.worstJump) : 0.35;   /* Windows：跳動門檻＝對照組（不彈出）自己的最大跳動 */
    /* 1. 彈出→放回 20 次（播放中）：d、host 所在、代理父視窗、頁面讓位、播放位置不跳、掉格 */
    { const rows = [], d0 = await drops(); let worstD = 0, worstJump = 0, bad = 0;
      for (let i = 0; i < 20; i++) {
        await rewind();
        for (const on of [true, false]) {
          const a = await pos(); c.monPop(on, 'test'); await wait(700); const b = await pos(); const s = c.monSnap(), pg = await pageOut();
          const jump = Math.abs((b[1] - a[1]) - (b[0] - a[0]) / 1000); worstJump = Math.max(worstJump, jump); if (s.d != null) worstD = Math.max(worstD, s.d);
          const ok = s.out === on && (on ? s.inOut && s.proxyParent === 'out' && pg.out && !pg.rect && pg.hint : s.inMain && s.proxyParent === 'main' && !pg.out && !!pg.rect) && s.order && s.d != null && s.d <= 1 && !s.viewHidden && !s.hostHidden && jump < JT;
          if (!ok) bad++; if (!ok || i < 2) rows.push({ i, on, ok, d: s.d, jump: +jump.toFixed(3), s, pg });
        } }
      step('pop_back_20', { ok: bad === 0, bad, worstD, worstJump: +worstJump.toFixed(3), drops: (await drops()) - d0, rows }); }

    /* 1b.（Windows）焦點不被 mpv 拿走：彈出中對影片中央送一次真的滑鼠左鍵點擊（只這一次，點完把游標放回原位）→ 鍵盤焦點不在 mpv 子視窗、控制列頁仍有焦點；子視窗為停用（不吃滑鼠） */
    if (process.platform === 'win32') {
      const k = require('koffi'), u = k.load('user32.dll'), IsEn = u.func('bool __stdcall IsWindowEnabled(intptr_t)'), GetCur = u.func('bool __stdcall GetCursorPos(_Out_ int *)'), SetCur = u.func('bool __stdcall SetCursorPos(int, int)'), Mev = u.func('void __stdcall mouse_event(uint32_t, uint32_t, uint32_t, uint32_t, uintptr_t)');
      const rows = []; let bad = 0;
      for (let i = 0; i < 3; i++) {
        c.monPop(true, 'test'); await wait(900); c.monOutWin.focus(); c.monOutView.webContents.focus(); await wait(300);
        const enabled0 = IsEn(c.monSnap().child), s0 = c.monSnap(), r = s0.rect || [0, 0, 0, 0], cx = Math.round((r[0] + r[2]) / 2), cy = Math.round((r[1] + r[3]) / 2), cur = [0, 0]; GetCur(cur);
        SetCur(cx, cy); await wait(80); Mev(0x2, 0, 0, 0, 0); await wait(40); Mev(0x4, 0, 0, 0, 0); await wait(40); Mev(0x2, 0, 0, 0, 0); await wait(40); Mev(0x4, 0, 0, 0, 0); await wait(400); SetCur(cur[0], cur[1]);
        const mp0 = await prop('mouse-pos'), s1 = c.monSnap(), enabled = IsEn(s1.child), docFocus = await ov('document.hasFocus()'), viewFocus = c.monOutView.webContents.isFocused(), fs1 = c.monOutWin.isFullScreen();
        const ok = s1.child && s1.focusIsMpv === false && docFocus === true && viewFocus === true; if (!ok) bad++; rows.push({ i, ok, mp0, enabled0, focusHwnd: s1.focusHwnd, child: s1.child, enabled, docFocus, viewFocus, fs: fs1 });
        c.monPop(false, 'test'); await wait(700);
        const s2 = c.monSnap(); const ok2 = s2.parent === 'main' && s2.focusIsMpv === false; if (!ok2) bad++; rows.push({ back: true, i, ok: ok2, focusHwnd: s2.focusHwnd, parent: s2.parent });
      }
      step('win_focus', { ok: bad === 0, bad, rows }); }

    /* 2. 彈出後換位置／大小（沒有第二螢幕：用不同位置與大小模擬；有第二螢幕就丟過去） */
    c.monPop(true, 'test'); await wait(700);
    { const ds = c.screen.getAllDisplays(), rows = []; let bad = 0;
      const tries = [{ x: 40, y: 60, width: 640, height: 360 }, { x: 300, y: 120, width: 1280, height: 720 }, { x: 0, y: 30, width: 420, height: 700 }, { x: 600, y: 200, width: 800, height: 450 }];
      for (const d of ds) if (d.id !== c.screen.getDisplayMatching(c.win.getBounds()).id && !(process.env.MOT_AVOID && d.bounds.x < 0)) tries.push({ x: d.workArea.x + 40, y: d.workArea.y + 40, width: 960, height: 540, display: d.id });
      for (const b of tries) { c.monOutWin.setBounds({ x: b.x, y: b.y, width: b.width, height: b.height }); await wait(700); const s = c.monSnap(); const ok = s.out && s.inOut && s.d != null && s.d <= 1 && s.proxyParent === 'out'; if (!ok) bad++; rows.push({ b, ok, d: s.d, host: s.host, want: s.want, rect: s.rect, proxy: s.proxy, disp: s.outDisplay }); }
      c.monOutWin.maximize(); await wait(900); { const s = c.monSnap(); const ok = s.d != null && s.d <= 1; if (!ok) bad++; rows.push({ b: 'maximize', ok, d: s.d, want: s.want }); } c.monOutWin.unmaximize(); await wait(700);
      step('out_move_resize', { ok: bad === 0, displays: ds.map(d => ({ id: d.id, b: d.bounds, s: d.scaleFactor })), rows }); }

    /* 3. 獨立視窗的控制列：播放鈕＝mon_action play（走預覽頁同一張動作表）；時間碼有轉過來 */
    { await c.mpvCmd(['seek', 0, 'absolute']); await c.mpvCmd(['set_property', 'pause', false]); await wait(600); const p1 = await prop('pause');
      await ov("document.getElementById('bPlay').click()"); await wait(500); const p2 = await prop('pause'); const st2 = await ov('window.__monOut.state()');
      await ov("document.getElementById('bPlay').click()"); await wait(500); const p3 = await prop('pause'); await wait(400); const st3 = await ov('window.__monOut.state()');
      step('out_controls', { ok: p1 === false && p2 === true && p3 === false && st2.paused === true && st3.paused === false && /\d\d:\d\d/.test(String(st3.tc)), p1, p2, p3, st2, st3 }); }

    /* 4. 主視窗的變化不影響獨立視窗：主視窗全螢幕進出、改大小 */
    { const rows = []; let bad = 0; const b0 = c.win.getBounds();
      for (const f of [() => c.toggleFull(true), () => c.toggleFull(false), () => c.win.setBounds({ x: b0.x, y: b0.y, width: 1280, height: 800 }), () => c.win.setBounds(b0)]) { f(); await wait(1500); const s = c.monSnap(); const ok = s.out && s.inOut && s.d != null && s.d <= 1; if (!ok) bad++; rows.push({ ok, d: s.d, full: c.fullOn }); }
      step('main_changes_while_out', { ok: bad === 0, rows }); }

    /* 6. 獨立視窗播 60 秒（彈出中、預設大小）：掉格 */
    { c.monOutWin.setBounds({ x: 200, y: 120, width: 1280, height: 720 }); await wait(600); await c.mpvCmd(['seek', 0, 'absolute']); await c.mpvCmd(['set_property', 'pause', false]); await wait(1500);
      const d0 = await drops(), p0 = await pos(); await wait((+process.env.MOT_PLAY_S || 60) * 1000); const p1 = await pos(), d1 = await drops();
      step('out_play_60s', { ok: process.platform === 'win32' ? (p1[1] - p0[1]) > (+process.env.MOT_PLAY_S || 60) - 5 : d1 - d0 === 0,   /* Windows：這台 4K 4:2:2 HEVC 軟解主畫面也掉格，判準＝播放不停（前進秒數）；掉格數跟 main_play_60s 對照 */ drops: d1 - d0, adv: +(p1[1] - p0[1]).toFixed(2), el: (p1[0] - p0[0]) / 1000, scale: c.screen.getDisplayMatching(c.monOutWin.getBounds()).scaleFactor, media: R.media }); }

    /* 6b.（Windows）同一支 4K 原檔放回主畫面再播同樣秒數：對照獨立視窗的掉格 */
    if (process.platform === 'win32') { c.monPop(false, 'test'); await wait(1200); await c.mpvCmd(['seek', 0, 'absolute']); await c.mpvCmd(['set_property', 'pause', false]); await wait(1500);
      const d0 = await drops(), p0 = await pos(); await wait((+process.env.MOT_PLAY_S || 60) * 1000); const p1 = await pos(), d1 = await drops();
      step('main_play_60s', { ok: true, drops: d1 - d0, adv: +(p1[1] - p0[1]).toFixed(2), el: (p1[0] - p0[0]) / 1000 }); c.monPop(true, 'test'); await wait(900); }

    /* ── 步 3 ── */
    const KC = { space: 'Space', left: 'Left', right: 'Right', up: 'Up', down: 'Down', delete: 'Delete', backspace: 'Backspace', escape: 'Escape', enter: 'Enter', tab: 'Tab', home: 'Home', end: 'End' };
    const sendKey = async d => { const parts = d.split('+'), k = parts.pop(), mods = parts.map(m => m === 'mod' ? 'meta' : m); const keyCode = KC[k] || (/^f\d+$/.test(k) ? k.toUpperCase() : k.length === 1 ? (/[a-z]/.test(k) ? k.toUpperCase() : k) : k);
      c.monOutView.webContents.sendInputEvent({ type: 'keyDown', keyCode, modifiers: mods }); c.monOutView.webContents.sendInputEvent({ type: 'char', keyCode, modifiers: mods }); c.monOutView.webContents.sendInputEvent({ type: 'keyUp', keyCode, modifiers: mods }); };
    /* 7. 快捷鍵轉送：焦點在獨立視窗，keymap p／c／r 區每個動作的第一個鍵逐一按 → 預覽頁 __monAction 收到同名動作 */
    if (!c.monSnap().out) { c.monPop(true, 'test'); await wait(800); }
    { c.monOutWin.focus(); c.monOutView.webContents.focus(); await wait(400);
      const km = await pv("(window.APP.call('keymap_get', {})).then(j => ({ cur: j.current, maps: j.maps, info: j.actions }))"), page = (await pv('!!window.REEL')) === true ? 'reel' : 'talk';   /* 實際載著的那頁 */
      const EK = require('./keymap.js'); if (km.cur === 'custom') { const j = await pv("window.APP.call('keymap_get', {})"); EK.setCustom(j.custom); }
      const SKIP = ['handoff', 'exportReel', 'reload', 'help', 'layStd', 'layVert', 'find', 'save'];   /* 開視窗／換頁／重載的不按（存檔走 App 選單） */
      const acts = Object.keys(EK.INFO).filter(a => /^[pcr]$/.test(EK.INFO[a][1]) && !SKIP.includes(a) && (page === 'reel' ? EK.inReel(a) : EK.inTalk(a)));
      await pv("window.__monLog = []; if (!window.__monWrap) { window.__monWrap = 1; const f = window.__monAction; window.__monAction = (n, m) => { window.__monLog.push(n); return f(n, m); }; } 1");
      const rows = [], miss = []; let tried = 0;
      for (const a of acts) { const k = ((EK.KEYMAPS[km.cur] || EK.KEYMAPS.pr)[a] || [])[0]; if (!k) continue; if (EK.actionOf(km.cur, k, page === 'reel' ? 'reel' : undefined) !== a) continue;   /* 同鍵綁兩個動作、這頁取另一個 */
        tried++; const n0 = (await pv('window.__monLog.length')); await sendKey(k); await wait(160); const L = await pv('window.__monLog.slice(' + n0 + ')'); const ok = Array.isArray(L) && L.includes(a); if (!ok) miss.push({ a, k, got: L }); rows.push([a, k, ok]); }
      await c.mpvCmd(['set_property', 'pause', true]);
      step('keys_forward', { ok: tried > 10 && miss.length === 0, page, keymap: km.cur, tried, miss, fwd: await ov('window.__monOut.fwd()'), rows }); }
    /* 5.（排在快捷鍵之後：EDITDESK_LAYOUT 強制的版面只管第一次開，重開會回到專案記的版面）換專案（重開同一個專案）中彈出狀態保留；之後快捷鍵頁型要跟著換 */
    { const pj = c.PROJECT; await c.openProject(pj); await c.showPreview(true); await wait(6000);   /* 開專案先到專案設定頁＝跟使用者一樣再切回編輯器 */ let dd = 0; for (let i = 0; i < 40 && !(dd > 0); i++) { await wait(250); dd = Number(await prop('duration')) || 0; }
      const s = c.monSnap(), pg = await pageOut(), real = (await pv('!!window.REEL')) === true ? 'reel' : 'talk', os = await ov('window.__monOut.state()'); step('project_reopen_while_out', { ok: s.out && s.inOut && s.d != null && s.d <= 1 && pg.out && dd > 0 && os.page === real, d: s.d, dur: dd, pg, page: real, outPage: os.page }); }

    /* 8. 全螢幕（simple）進出 10 次＋原生全螢幕（綠點）一次 */
    { const rows = []; let bad = 0; await c.mpvCmd(['set_property', 'pause', false]);
      for (let i = 0; i < 10; i++) for (const on of [true, false]) { c.monOutFull(on); await wait(800); const s = c.monSnap(); const ok = s.out && s.outFull === on && s.d != null && s.d <= 1 && s.proxyParent === 'out'; if (!ok) bad++; if (!ok || i === 0) rows.push({ i, on, ok, d: s.d, want: s.want }); }
      c.monOutWin.setFullScreen(true); await wait(2500); for (let k = 0; k < 12 && !(c.monSnap().outSpace && c.monOutWin.isFullScreen()); k++) await wait(500); await wait(800); { const s = c.monSnap();   /* 原生全螢幕要等切 Space 的動畫走完（獨立視窗自己在新 Space 上）才量代理有沒有跟過去 */ const ok = s.d != null && s.d <= 1 && s.proxyParent === 'out' && s.proxySpace !== false; if (!ok) bad++; rows.push({ native: true, ok, d: s.d, proxySpace: s.proxySpace, outSpace: s.outSpace, want: s.want }); }
      c.monOutWin.setFullScreen(false); await wait(2500); { const s = c.monSnap(); const ok = s.d != null && s.d <= 1 && s.proxySpace !== false; if (!ok) bad++; rows.push({ native: false, ok, d: s.d, proxySpace: s.proxySpace }); }
      step('fullscreen', { ok: bad === 0, bad, alive: true, rows }); }
    /* 9. 記住位置／大小；記的螢幕不在＝預設位置 */
    { const B = { x: 120, y: 90, width: 720, height: 405 }; c.monOutWin.setBounds(B); await wait(900); c.monPop(false, 'test'); await wait(600); c.monPop(true, 'test'); await wait(900);
      const b1 = c.monOutWin.getBounds(), m1 = JSON.parse(JSON.stringify(c.S.mon_out || null)); const same = ['x', 'y', 'width', 'height'].every(k => Math.abs(b1[k] - B[k]) <= 2);
      c.S.mon_out = { ...c.S.mon_out, display: -12345 }; c.monPop(false, 'test'); await wait(600); c.monPop(true, 'test'); await wait(900); const b2 = c.monOutWin.getBounds();
      step('remember', { ok: same && !(Math.abs(b2.x - B.x) <= 2 && Math.abs(b2.y - B.y) <= 2), saved: m1, back: b1, fallback: b2 }); }
    /* 10. 螢幕拔掉（模擬 display-removed：沒有第二螢幕可拔）→ 自動放回＋吐司 */
    { const s0 = c.monSnap(); const r = c.monOutDisplayGone(s0.outDisplay); await wait(900); const s = c.monSnap(), tt = await pv("document.body.innerText.includes(LC.t('monout.displayGone'))");
      step('display_removed', { ok: r === true && !s.out && s.inMain && s.d != null && s.d <= 1 && tt === true, r, d: s.d, toast: tt }); }
    /* 11. ⌘W（焦點在獨立視窗）＝放回 */
    { c.monPop(true, 'test'); await wait(800); c.monOutWin.focus(); c.monOutView.webContents.focus(); await wait(300); await sendKey('mod+w'); await wait(800); const s = c.monSnap(); step('cmd_w_back', { ok: !s.out && s.inMain, d: s.d }); c.monPop(true, 'test'); await wait(700); }

    /* 12. 4K 原檔（MOT_4K＝原始素材路徑，只讀）：獨立視窗 60 秒＋放回主畫面 60 秒，掉格與實際前進秒數 */
    if (process.env.MOT_4K && fs.existsSync(process.env.MOT_4K)) {
      await c.mpvCmd(['loadfile', process.env.MOT_4K]); let d4 = 0; for (let i = 0; i < 60 && !(d4 > 0); i++) { await wait(250); d4 = Number(await prop('duration')) || 0; }
      const m4 = { w: await prop('width'), h: await prop('height'), codec: await prop('video-codec'), hwdec: await prop('hwdec-current'), fmt: await prop('video-params/pixelformat'), fps: await prop('container-fps') };
      const run60 = async where => { await c.mpvCmd(['seek', 600, 'absolute']); await c.mpvCmd(['set_property', 'pause', false]); await wait(2000); const d0 = await drops(), dd0 = Number(await prop('decoder-frame-drop-count')) || 0, p0 = await pos(); await wait(60000); const p1 = await pos(); return { where, drops: (await drops()) - d0, decDrops: (Number(await prop('decoder-frame-drop-count')) || 0) - dd0, adv: +(p1[1] - p0[1]).toFixed(2), el: (p1[0] - p0[0]) / 1000, snap: c.monSnap().d }; };
      if (!c.monSnap().out) { c.monPop(true, 'test'); await wait(800); } c.monOutWin.setBounds({ x: 120, y: 80, width: 1280, height: 720 }); await wait(800);
      const a = await run60('out_1280x720'); c.monPop(false, 'test'); await wait(1200); const b = await run60('main');
      await c.mpvCmd(['set_property', 'pause', true]);
      step('play_4k', { ok: d4 > 0 && a.drops === 0 && b.drops === 0 && a.adv > 55 && b.adv > 55, file: path.basename(process.env.MOT_4K), media: m4, rows: [a, b] }); }
    if (c.previewPage !== 'reel') await gridStep();
    /* 最後：放回、主畫面恢復 */
    c.monPop(false, 'test'); await wait(900); { const s = c.monSnap(), pg = await pageOut(); step('final_back', { ok: !s.out && s.inMain && s.d != null && s.d <= 1 && !pg.out, d: s.d, pg }); }
  } catch (e) { step('error', { ok: false, e: String(e && e.stack || e) }); }
  R.ok = Object.values(R.steps).every(v => v.ok !== false); R.t1 = new Date().toISOString(); save(); c.quit();
};
