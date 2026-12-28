/* test_montex.js —— mon82：Windows 監視器貼圖（desktop/montex.js＋montex_page.js＋monpace.js）送收。
   真的跑這三支，外面換成假的：Electron（共享貼圖＋IPC，含「sendSharedTexture 固定等 1 秒」）、mpvhost（4 格輪流畫、用完要還）、頁面（可以卡住 N 毫秒）、虛擬時鐘。
   看的是使用者看得到的事：canvas 上是哪一格、主機送幾格／頁面畫幾格、貼圖與控制代碼有沒有還。
   用法：node tests/test_montex.js        （MONTEX_DIR＝改測別的 desktop 資料夾，例：修之前的版本＝應該紅） */
const assert = require('assert'), fs = require('fs'), path = require('path');
const DIR = process.env.MONTEX_DIR || path.join(__dirname, '..', 'desktop'), rd = n => fs.readFileSync(path.join(DIR, n), 'utf8');
const SRC = rd('montex.js'), PAGE = rd('montex_page.js'), PACE = rd('monpace.js');
require('v8').setFlagsFromString('--expose-gc'); const gc = require('vm').runInNewContext('gc');   // 真的跑垃圾回收：Electron 匯入的物件沒人握著＝回收時就被釋放
const micro = () => new Promise(r => setImmediate(r));

function rig() {
  let now = 0, tid = 0; const T = []; const at = (ms, f) => { T.push({ id: ++tid, t: now + Math.max(0, ms || 0), f }); return tid; }, un = id => { const i = T.findIndex(x => x.id === id); if (i >= 0) T.splice(i, 1); };
  const run = async ms => { const end = now + ms; await micro(); for (;;) { T.sort((a, b) => a.t - b.t || a.id - b.id); if (!T.length || T[0].t > end) break; const x = T.shift(); now = Math.max(now, x.t); x.f(); await micro(); } now = end; };
  /* 共享貼圖：tex＝底層那張（內容＝主機最後畫的格）；mbox＝主程序匯入的來源（ref 歸零後別人再匯入＝壞掉的來源） */
  const G = { handles: new Map(), hseq: 100, main: 0, page: 0, dead: 0, sendN: 0, gced: 0 };
  const FR = new FinalizationRegistry(box => { if (box.alive) { box.alive = false; G.main--; G.gced++; } });
  const openHandle = tex => { const h = ++G.hseq; G.handles.set(h, tex); return h; };
  function mainImport(info) { const h = Number(info.handle.ntHandle.readBigUInt64LE(0)), tex = G.handles.get(h); if (!tex) throw new Error('bad handle'); const box = { tex, alive: true }; G.main++;
    const im = { release() { if (box.alive) { box.alive = false; G.main--; } }, startTransferSharedTexture: () => ({ box, codedSize: info.codedSize, syncToken: 'c' }), setReleaseSyncToken() {}, getFrameCreationSyncToken: () => ({ syncToken: 'x' }) }; FR.register(im, box); return im; }
  function pageFinish(tr) { if (!tr.box.alive) G.dead++; let live = true; G.page++; const box = tr.box;
    return { release() { if (live) { live = false; G.page--; } }, getFrameCreationSyncToken: () => ({ syncToken: 'p' }), getVideoFrame() { if (!live) throw new Error('released'); return { codedWidth: box.tex.W, codedHeight: box.tex.H, pix: box.tex.pix, close() {} }; } }; }
  const ipcOn = {}, ipcMain = { on(ch, f) { (ipcOn[ch] = ipcOn[ch] || []).push(f); } };
  const sharedTexture = { subtle: { importSharedTexture: mainImport },
    importSharedTexture({ textureInfo }) { const m = mainImport(textureInfo); let main = true, n = 0; const end = () => { if (!main && !n) m.release(); }; return { subtle: m, release() { main = false; end(); }, _ref() { n++; }, _unref() { n--; end(); } }; },
    sendSharedTexture({ frame, importedSharedTexture: x }, ...args) { G.sendN++; const tr = x.subtle.startTransferSharedTexture(); return new Promise((res, rej) => { let done = false; const t = at(1000, () => { done = true; rej(new Error('transfer shared texture timed out after 1000ms')); });
      frame.wc._post(() => { const im = pageFinish(tr); at(0, () => { if (done) return; un(t); x._ref(); res(); }); frame.wc.recv({ importedSharedTexture: { getVideoFrame: im.getVideoFrame, subtle: im, release() { im.release(); x._unref(); } } }, ...args); }); }); } };
  /* 頁面 */
  function page(name) {
    let doc = 0, q = [], busy = 0, on = {}; const wc = { destroyed: false, shown: null, draws: 0, hist: [], breakTex: 0 };
    const pump = () => { if (now < busy) { at(busy - now, pump); return; } if (!q.length) return; const [d, f] = q.shift(); if (d === doc) f(); if (q.length) at(1, pump); };   // 一則一則收：頁面收到一半時，主程序已經在處理前幾則的回覆
    wc._post = f => { q.push([doc, f]); if (q.length === 1) at(0, pump); };
    wc.isDestroyed = () => wc.destroyed; wc.getURL = () => 'file:///' + name; wc.mainFrame = { wc };
    wc.send = (ch, ...a) => { if (wc.destroyed) throw new Error('destroyed'); wc._post(() => { for (const f of on[ch] || []) f({}, ...a); }); };
    wc.freeze = ms => { busy = Math.max(busy, now + ms); };
    wc.load = () => { doc++; q = []; on = {}; const d = doc; wc.shown = null;
      const ev = {}; wc.lostCtx = () => { if (ev.contextrestored) ev.contextrestored(); };
      const cv = { style: {}, dataset: {}, setAttribute() {}, addEventListener(n, f) { ev[n] = f; }, isConnected: true, width: 0, height: 0, getContext: () => ({ drawImage(vf) { wc.shown = vf.pix; wc.draws++; wc.hist.push(vf.pix); } }) };
      const document = { createElement: () => cv, body: { prepend() {} }, hidden: false, readyState: 'complete', addEventListener() {} };
      const raf = f => at(1000 / 60 - (now % (1000 / 60)) || 1000 / 60, function g() { if (d !== doc) return; if (now < busy) { at(busy - now, g); return; } f(now); });
      const ipcRenderer = { on(ch, f) { (on[ch] = on[ch] || []).push(f); }, send(ch, ...a) { at(0, () => { for (const f of ipcOn[ch] || []) f({ sender: wc }, ...a); }); } };
      const st = { setSharedTextureReceiver(f) { wc.recv = f; }, subtle: { finishTransferSharedTexture: tr => { if (wc.breakTex > 0) { wc.breakTex--; throw new Error('GPU is not available'); } return pageFinish(tr); } } };
      const m = { exports: {} }; new Function('module', 'exports', PACE)(m, m.exports);
      wc.api = new Function('MonPace', 'ipcRenderer', 'sharedTexture', 'document', 'requestAnimationFrame', 'performance', PAGE)(m.exports, ipcRenderer, st, document, raf, { now: () => now, timeOrigin: 0 }); };
    wc.load(); return wc;
  }
  /* mpvhost：4 格一組、用完要還；cur＝mpv 目前那格 */
  const hosts = [];
  function host() {
    const L = {}; const h = { exitCode: null, gen: 0, ring: null, slot: 0, f: 0, cur: 0, sent: 0, dead: false, quitLag: 0 };
    h.stdout = { on(e, f) { L.out = f; } }; h.on = (e, f) => { L[e] = f; return h; }; h.kill = () => { h.exitCode = 1; };
    const out = o => { if (!h.dead) L.out(Buffer.from(JSON.stringify(o) + '\n')); };
    const draw = tt => { const r = h.ring; if (!r) return; let s = -1; for (let k = 0; k < 4; k++) { const c = (h.slot + k) % 4; if (!r.busy[c]) { s = c; break; } } if (s < 0) return; r.tex[s].pix = h.cur; r.busy[s] = true; h.slot = (s + 1) % 4; h.sent++; out({ f: h.f++, g: r.g, s, tt: tt || 0 }); };
    h.draw = draw; h.show = n => { h.cur = n; draw(0); };
    h.play = async (n, fps) => { for (let i = 0; i < n; i++) { h.cur++; draw(now + 15); await run(1000 / (fps || 24)); } };
    h.stdin = { writable: true, on() {}, write(s) { for (const l of s.trim().split('\n')) at(0, () => { let m; if (h.dead) return;
      if ((m = /^rel (\d+) (\d+)/.exec(l))) { if (h.ring && h.ring.g === +m[1]) h.ring.busy[+m[2]] = false; }
      else if ((m = /^size (\d+) (\d+)/.exec(l))) { const g = ++h.gen; h.ring = { g, busy: [0, 0, 0, 0], tex: [0, 1, 2, 3].map(() => ({ W: +m[1], H: +m[2], pix: null })) }; h.slot = 0; out({ tex: g, w: +m[1], h: +m[2], fmt: 'rgba', handles: h.ring.tex.map(openHandle) }); draw(0); }
      else if (l === 'redraw') draw(0);
      else if (l === 'quit') at(h.quitLag, () => { h.dead = true; h.exitCode = 0; if (L.exit) L.exit(0); }); }); } };
    hosts.push(h); return h;
  }
  const logs = [], fails = []; const m = { exports: {} };
  const req = n => n === 'child_process' ? { spawn: () => host() } : n === 'electron' ? { sharedTexture, ipcMain } : require(n);
  new Function('require', 'module', 'exports', 'setTimeout', 'clearTimeout', SRC)(req, m, m.exports, (f, ms) => at(ms, f), un);
  const M = m.exports.create({ log: (...a) => logs.push(a.join(' ')), onFail: w => fails.push(w), closeHandle: h => G.handles.delete(Number(h)) });
  return { M, G, page, run, logs, fails, hosts, get host() { return hosts[hosts.length - 1]; }, now: () => now };
}
const R = { x: 0, y: 0, w: 800, h: 450 };
async function opened(o) {   // 開專案：主機起來 → 頁面第一次報矩形（第 1 代）→ 大小定下來（第 2 代）時頁面卡住 busy 毫秒 → 影片第一格在卡住時解好
  const r = rig(), p = r.page('reel.html'); o = o || {}; r.M.setSize(1280, 720); r.M.start('x', []); r.M.setTarget(p, null); await r.run(300);
  p.freeze(o.busy || 0); r.M.setSize(786, 442); r.M.setTarget(p, R); await r.run(400); r.host.show(1); await r.run((o.busy || 0) + 3000); return { r, p };
}
let bad = 0; const TS = []; const T = (n, f) => TS.push([n, f]);
const ratio = async (r, p, n) => { const a = r.host.sent, b = p.draws; await r.host.play(n); await r.run(200); return [r.host.sent - a, p.draws - b]; };
const smooth = (x, why) => assert(x[1] >= x[0] * 0.95, (why || '') + '主機送 ' + x[0] + ' 格、頁面只畫 ' + x[1] + ' 格');

T('頁面不忙：第一格看得到、播放逐格畫', async () => { const { r, p } = await opened(); assert.strictEqual(p.shown, 1); smooth(await ratio(r, p, 96)); });
T('開專案時頁面忙 1.6 秒：第一格看得到（暫停中，不靠按播放）', async () => { const { p } = await opened({ busy: 1600 }); assert.strictEqual(p.shown, 1, '畫面上是 ' + p.shown); });
T('同上，之後播放：主機送幾格頁面就畫幾格', async () => { const { r, p } = await opened({ busy: 1600 }); smooth(await ratio(r, p, 96)); });
T('同上，之後逐格 20 次、跳轉 10 次：畫面都是那一格', async () => {
  const { r, p } = await opened({ busy: 1600 }), miss = []; for (let i = 2; i <= 21; i++) { r.host.show(i); await r.run(120); if (p.shown !== i) miss.push(i + '→' + p.shown); }
  for (let i = 1; i <= 10; i++) { r.host.show(1000 + i * 37); await r.run(120); if (p.shown !== 1000 + i * 37) miss.push(1000 + i * 37 + '→' + p.shown); } assert.deepStrictEqual(miss, []); });
T('播放中改大小、同時頁面忙 2.5 秒：恢復後逐格畫', async () => { const { r, p } = await opened(); const a = r.host.play(100); await r.run(300); p.freeze(2500); r.M.setSize(900, 506); await a; smooth(await ratio(r, p, 72)); });
T('頁面卡 20 秒：醒來自己恢復，不跳提示', async () => { const { r, p } = await opened({ busy: 20000 }); assert.strictEqual(p.shown, 1); assert.deepStrictEqual(r.fails, []); smooth(await ratio(r, p, 48)); });
T('頁面匯入失敗兩次：重送缺的那幾張就好', async () => {
  const { r, p } = await opened(); p.breakTex = 2; r.M.setSize(900, 506); await r.run(5000); r.host.show(7); await r.run(200); assert.strictEqual(p.shown, 7); assert.deepStrictEqual(r.fails, []); assert(r.logs.some(x => /重送/.test(x))); smooth(await ratio(r, p, 48)); });
T('怎麼送都收不到：有上限、記錄、只告訴使用者一次；換一代好了就恢復，再壞會再提示', async () => {
  const { r, p } = await opened(); p.breakTex = 1e9; r.M.setSize(900, 506); await r.run(60000); assert.deepStrictEqual(r.fails, ['send']); assert(r.logs.some(x => /送不到/.test(x)), r.logs.join('\n')); const n = r.logs.length; await r.run(60000); assert.strictEqual(r.logs.length, n, '到上限後還在一直送');
  p.breakTex = 0; r.M.setSize(786, 442); await r.run(1000); r.host.show(9); await r.run(200); assert.strictEqual(p.shown, 9); p.breakTex = 1e9; r.M.setSize(900, 506); await r.run(60000); assert.strictEqual(r.fails.length, 2); });
T('改大小 60 次（頁面忙忙停停）：貼圖、控制代碼不累積，也沒有匯入已放掉的來源', async () => {
  const { r, p } = await opened(); for (let i = 0; i < 60; i++) { if (i % 5 === 0) p.freeze(1500); r.M.setSize(800 + i * 4, 450); r.host.cur++; await r.run(i % 7 === 0 ? 2600 : 130); }
  await r.run(8000); const g = r.G; assert(g.main <= 12, '主程序還留 ' + g.main + ' 張'); assert(g.page <= 8, '頁面還留 ' + g.page + ' 張'); assert.strictEqual(g.handles.size, 0, '控制代碼沒關 ' + g.handles.size); assert.strictEqual(g.dead, 0, '匯入已放掉的來源 ' + g.dead); assert.strictEqual(p.shown, r.host.cur); smooth(await ratio(r, p, 48)); });
T('重送時頁面已經有的那張不再匯入第二份', async () => { const { r } = await opened({ busy: 7000 }); assert(r.logs.filter(x => /重送/.test(x)).length >= 2); assert(r.G.page <= 8, '頁面 ' + r.G.page + ' 張'); });
T('頁面重新載入：貼圖重送、暫停中也看得到', async () => { const { r, p } = await opened(); r.host.show(5); await r.run(100); p.load(); r.M.setTarget(p, R); await r.run(500); assert.strictEqual(p.shown, 5); smooth(await ratio(r, p, 48)); });
T('重新載入撞上還沒收齊的那一代：照樣恢復', async () => { const { r, p } = await opened(); p.freeze(4000); r.M.setSize(900, 506); await r.run(3000); p.load(); await r.run(3000); r.host.show(6); await r.run(200); assert.strictEqual(p.shown, 6); smooth(await ratio(r, p, 48)); });
T('彈出、放回（彈出的頁面剛開也忙）：兩邊都看得到、逐格畫', async () => {
  const { r, p } = await opened(); const o = r.page('monout.html'); o.freeze(1800); r.M.setSize(960, 540); r.M.setTarget(o, R); await r.run(5000); assert.strictEqual(o.shown, 1); smooth(await ratio(r, o, 48), '彈出：');
  const c = r.host.cur; p.freeze(1800); r.M.setSize(786, 442); r.M.setTarget(p, R); await r.run(5000); assert.strictEqual(p.shown, c); smooth(await ratio(r, p, 48), '放回：'); });
T('播放器重開（舊的那支晚到的輸出不算數）：新的畫得出來，舊貼圖放掉', async () => {
  const { r, p } = await opened(); for (let k = 0; k < 12; k++) { const old = r.host; old.quitLag = 400; r.M.stop(); r.M.start('x', []); p.freeze(1300); old.stdin.write('size 500 280\n'); await r.run(3500); r.host.show(100 + k); await r.run(200); assert.strictEqual(p.shown, 100 + k, '第 ' + (k + 1) + ' 次'); }
  assert(r.G.main <= 12, '主程序還留 ' + r.G.main + ' 張'); assert(r.G.page <= 8, '頁面還留 ' + r.G.page); smooth(await ratio(r, p, 48)); });
T('頁面忙的時候 4 格先被占滿（影片還沒出來的黑格），第一格真的畫面排不進去：醒來要補畫', async () => {
  for (const n of [3, 4, 5, 9]) { const r = rig(), p = r.page('reel.html'); r.M.setSize(1280, 720); r.M.start('x', []); r.M.setTarget(p, null); await r.run(300);
    p.freeze(1600); r.M.setSize(786, 442); r.M.setTarget(p, R); for (let i = 0; i < n; i++) { await r.run(150); r.host.show(0); } r.host.show(1); await r.run(5000); assert.strictEqual(p.shown, 1, n + ' 格黑的之後，畫面上是 ' + p.shown); } });
T('頁面忙的時候連按逐格 7 次：醒來停在最後那一格', async () => { const { r, p } = await opened(); p.freeze(1500); for (let i = 2; i <= 8; i++) { r.host.show(i); await r.run(120); } await r.run(3000); assert.strictEqual(p.shown, 8); });
T('60p 播放中頁面連卡兩次（中間醒 5～95 毫秒），第二次卡住時暫停：停在最後那一格', async () => {   /* 審查反例：補畫的計時器到點時 4 格又滿了，補畫被丟、記號也清掉 */
  const miss = []; for (let gap = 5; gap <= 95; gap += 5) { const { r, p } = await opened(), pl = r.host.play(156, 60); await r.run(300); p.freeze(1500); await r.run(1500 + gap); p.freeze(1500); await pl; await r.run(5000); if (p.shown !== r.host.cur) miss.push('醒 ' + gap + ' 毫秒：' + p.shown + '／' + r.host.cur); } assert.strictEqual(miss.length, 0, miss.length + '/19 停在舊畫面 ' + miss[0]); });
T('開專案時頁面連卡兩次、中間又來幾格黑的：第一格真的畫面照樣看得到', async () => {
  const { r, p } = await opened(); p.freeze(1500); for (let i = 0; i < 5; i++) { r.host.show(0); await r.run(100); } await r.run(1010); p.freeze(1500); for (let i = 0; i < 4; i++) { r.host.show(0); await r.run(20); } await r.run(500); r.host.show(77); await r.run(6000); assert.strictEqual(p.shown, 77); });
T('頁面卡 16～40 秒、期間換 4～5 代大小：醒來不會匯入已放掉的貼圖，畫面回來', async () => {   /* 審查反例：放棄的那一代後來被擠出舊代清單時還是被放掉（匯入已放掉的＝GPU 程序切斷整頁） */
  for (const [ms, n, gap] of [[40000, 5, 4000], [20000, 5, 4000], [20000, 4, 5000], [16000, 4, 4000]]) { const { r, p } = await opened(); p.freeze(ms); for (let i = 0; i < n; i++) { r.M.setSize(900 + i * 20, 506); await r.run(i === 0 && ms === 40000 ? 14000 : gap); gc(); await micro(); await micro(); } await r.run(30000); r.host.show(5); await r.run(500); assert.strictEqual(r.G.dead, 0, '卡 ' + ms / 1000 + ' 秒換 ' + n + ' 代：匯入已放掉的 ' + r.G.dead + ' 次'); assert.strictEqual(r.G.gced, 0, '靠垃圾回收才放的 ' + r.G.gced + ' 張'); assert.strictEqual(p.shown, 5); for (let i = 0; i < 3; i++) { r.M.setSize(700 + i * 20, 400); await r.run(500); } assert(r.G.main <= 12, '醒來後主程序還留 ' + r.G.main + ' 張'); } });
T('兩頁都放棄過同一代、先後醒來：先醒的那頁回覆，不會把另一頁還沒收的放掉', async () => {
  const { r, p } = await opened(), o = r.page('monout.html'); r.M.setSize(900, 506); await r.run(300); p.freeze(60000); o.freeze(45000); r.M.setSize(920, 506); r.M.setTarget(p, R); await r.run(200); r.M.setTarget(o, R);
  for (let i = 0; i < 6; i++) { await r.run(5000); r.M.setSize(940 + i * 20, 506); r.M.setTarget(i % 2 ? p : o, R); } await r.run(60000); r.host.show(5); await r.run(500); assert.strictEqual(r.G.dead, 0, '匯入已放掉的 ' + r.G.dead + ' 次'); assert.strictEqual(r.M.target().shown, 5); });
T('畫布的繪圖環境斷過、恢復後（暫停中）：補畫', async () => { const { r, p } = await opened(); p.shown = null; p.lostCtx(); await r.run(500); assert.strictEqual(p.shown, 1); });
T('播放中頁面忙：補畫不多送（主機送的格數不會變多）', async () => { const { r, p } = await opened(); const a = r.host.sent, c = r.host.cur, pl = r.host.play(120); await r.run(500); p.freeze(700); await pl; await r.run(300); assert(r.host.sent - a <= r.host.cur - c + 1, '多送了 ' + (r.host.sent - a - (r.host.cur - c))); });
(async () => { for (const [n, f] of TS) try { await f(); console.log('ok  ', n); } catch (e) { bad++; console.log('FAIL', n, '｜', String(e.message).split('\n')[0]); } console.log(bad ? bad + ' 項失敗／' : '全過 ', TS.length + ' 項'); process.exit(bad ? 1 : 0); })();
