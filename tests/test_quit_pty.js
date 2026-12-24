/* test_quit_pty.js —— 77quitfix：素材保護的自我檢查還沒跑完就關 App，檢查完才輪到的「開終端機」「送出對話」不能在結束途中又開一個 claude。
   抽 main.js 的 ptyStart、chatSend、guardTest、guardWait 原始碼跑，假終端機元件、假自我檢查，不開 App。用法：node tests/test_quit_pty.js */
const assert = require('assert'), fs = require('fs'), path = require('path');
const src = fs.readFileSync(path.join(__dirname, '..', 'desktop', 'main.js'), 'utf8');
const cut = (a, b) => { const i = src.indexOf(a); assert(i >= 0, '找不到 ' + a); const j = src.indexOf(b, i + a.length); assert(j > i, '找不到結尾 ' + a); return src.slice(i, j + b.length); };
const code = cut('\nfunction ptyStart(cwd, o) {', '\n}\n') + cut('\nconst GUARD = {', '\n') + cut('\nfunction guardTest() {', '\n}\n') + cut('\nfunction guardWait(', '\n') + cut('\nfunction chatSend(text) {', '\n}\n');
const wait = ms => new Promise(r => setTimeout(r, ms));
function rig() {
  let done; const spawned = [], killed = [], chats = [], any = new Proxy(function () {}, { get: (t, k) => k === Symbol.toPrimitive ? () => '' : any, apply: () => any });
  const mk = n => ({ kill: () => killed.push(n), onData() {}, onExit() {} });
  const E = { MAC: true, HOME: '/h', ZONE: '/z', PROJECT: '/p', quitting: false, pty: null, ptyCwd: '', ptyInfo: {}, ptySize: [80, 24], aiHookFile: '/h/ai_hooks.json', TEST_BLOCK_CLI: false, CLI_TEST_WRAP: null, AI: { state: 'idle' }, CLI_NAME: { claude: 'Claude Code' }, sideRecheckT: 1, chat: null, extActive: () => false, chatReady: () => ({ ok: true }), chatEmit() {}, aiStart() {}, memPrefix: () => '', chatStart: () => { const c = { cli: 'claude', sent: [], send(t) { this.sent.push(t); return true; } }; chats.push(c); return c; },
    ptyLib: { spawn: f => { spawned.push(f); return mk('new'); } }, AC: { guardSelfTest: () => new Promise(r => { done = r; }) }, fs: { writeFileSync() {}, existsSync: () => true }, path, log() {}, ptyEnv: () => ({}), sideCli: () => 'claude', whichCli: () => '/bin/claude', authBadOn: () => false, cliAuth: () => true, aiFullEnsure: () => false, claudeArgs: () => [], cliAuthed: { claude: true }, process, setTimeout, clearTimeout, setInterval: () => 1, Date, Promise, String, Object, JSON, Math, Array, RegExp };
  const env = new Proxy(E, { has: (t, k) => typeof k === 'string' && k !== 'api', get: (t, k) => k === Symbol.unscopables ? undefined : k in t ? t[k] : any, set: (t, k, v) => { t[k] = v; return true; } });
  const f = new Function('env', 'with (env) {' + code + '\nreturn { ptyStart, chatSend, GUARD }; }')(env);
  return { E, f, spawned, killed, chats, mk, finish: ok => done({ ok, why: ok ? '' : 'timeout', ms: 5 }) };
}
let bad = 0; const T = async (n, fn) => { try { await fn(); console.log('ok  ', n); } catch (e) { bad++; console.log('FAIL', n, e.message); } };
/* 77quitfix2：結束流程。抽 main.js 的 quitApp、flowAskClose、主視窗 close／closed、before-quit、window-all-closed 原始碼，配一個照 Electron 順序走的假 app（沒人擋且沒視窗＝馬上關；app.exit 不再發 before-quit）與假時鐘 */
const qcode = cut('\nfunction flowAskClose(e, again) {', '\n}\n') + cut('\nfunction quitApp(why) {', 'app.quit(); }\n') + 'const hook = () => { ' + cut("win.on('close', e => { if (flowAskClose(", "quitApp('win-closed'); });") + ' };\n' + cut("\napp.on('before-quit', e => { if (quitting)", '\n') + cut("\napp.on('window-all-closed'", '\n');
function qrig(o) {
  o = Object.assign({ mac: true, ptyMs: 5, pty: true }, o); let now = 0, seq = 0; const timers = [], L = [], H = {}, asks = [], any = new Proxy(function () {}, { get: (t, k) => k === Symbol.toPrimitive ? () => '' : k === Symbol.iterator ? undefined : any, apply: () => any });
  const st = (f, ms) => { timers.push({ f, t: now + (ms || 0), n: seq++ }); return seq; }, on = (h, n, f) => (h[n] = h[n] || []).push(f), fire = (h, n, e) => { for (const f of h[n] || []) f(e); }, ev = () => ({ p: false, preventDefault() { this.p = true; } });
  const app = { quitting: false, gone: false, on: (n, f) => on(H, n, f), relaunch: () => L.push('relaunch'),
    quit() { if (app.quitting || app.gone) return; const e = ev(); try { fire(H, 'before-quit', e); } catch (x) { L.push('throw'); } if (e.p) return; app.quitting = true; if (E.win) E.win.close(); if (!E.win) app.shut(); },
    shut() { if (app.gone) return; app.gone = true; L.push('shutdown@' + now); },
    exit() { L.push('exit@' + now); app.quitting = app.gone = true; } };
  const mkWin = () => { const h = {}, w = { on: (n, f) => on(h, n, f), isDestroyed: () => false, close() { const e = ev(); fire(h, 'close', e); if (e.p) { app.quitting = false; return; } fire(h, 'closed'); if (app.gone) return; if (app.quitting) app.shut(); else fire(H, 'window-all-closed'); } }; return w; };
  let exitCb = null; const pty = { dead: false, onExit: f => { exitCb = f; }, kill(sig) { L.push('ptykill' + (sig ? ':' + sig : '')); if (sig && !o.mac) throw Error('Signals not supported on windows'); if (sig ? !o.stuck : o.ptyMs != null) st(() => { if (!pty.dead) { pty.dead = true; L.push((app.gone ? 'CRASH' : 'ptyexit') + '@' + now); if (exitCb) exitCb(); } }, sig ? 5 : o.ptyMs); } };
  const E = { MAC: o.mac, app, win: mkWin(), PROJECT: '', quitWhy: '', quitting: false, flowCloseOK: false, flowAskOff: () => false, flowRunningNow: () => !!o.busy, askCard: () => new Promise(r => asks.push(r)), TX_MAIN: {}, CLOSING: { add() {} }, log: (...a) => L.push('log ' + a.join(' ')), svcGen: 1, SCHED: { resumeAll() {} }, MDL: { stopAll: () => 0 }, MJOBS: { values: () => [] }, mpvStop: () => { if (o.boom) throw Error('boom'); }, pxStop() {}, reelJob: null, reelDataCh: null, pty: o.pty ? pty : null, svcProc: { pid: 7, kill() {} }, vlmProc: null, spawnSync: (c, a) => L.push(c + ' ' + a.join(' ')), process: { kill: (p, s) => L.push('kill ' + p + ' ' + s) }, exitCleanup: () => L.push('cleanup'), setTimeout: st, Promise, String, Object, Math };
  const env = new Proxy(E, { has: (t, k) => typeof k === 'string', get: (t, k) => k === Symbol.unscopables ? undefined : k in t ? t[k] : any, set: (t, k, v) => { t[k] = v; return true; } });
  const f = new Function('env', 'with (env) {' + qcode + '\nhook(); return { quitApp }; }')(env), flush = async () => { for (let i = 0; i < 12; i++) await null; };
  const run = async ms => { const end = now + ms; await flush(); for (;;) { timers.sort((a, b) => a.t - b.t || a.n - b.n); if (!timers.length || timers[0].t > end) break; const x = timers.shift(); now = Math.max(now, x.t); if (!app.gone || /ptyexit|CRASH/.test(String(x.f))) x.f(); await flush(); } now = end; };
  return { E, L, app, f, run, asks, exits: () => L.filter(x => /^(exit|shutdown)@/.test(x)), t: () => +(/@(\d+)/.exec(L.find(x => /^(exit|shutdown)@/.test(x)) || '') || [])[1], crash: () => L.some(x => /^CRASH/.test(x)) };
}
/* 正常結束：只用 app.exit 結束一次、終端機先結束、有收尾紀錄、沒走到保底 */
const good = (r, max) => { assert.strictEqual(r.exits().length, 1, JSON.stringify(r.L)); assert(/^exit@/.test(r.exits()[0]), '沒等就關了 ' + JSON.stringify(r.L)); assert(!r.crash(), '終端機在收尾途中才結束 ' + JSON.stringify(r.L)); assert.strictEqual(r.L.filter(x => x === 'cleanup').length, 1); assert(!r.L.some(x => /4s fallback/.test(x))); assert(r.t() <= (max || 400), '太慢 ' + r.t()); };
async function quitTests() {
  for (const mac of [true, false]) { const w = mac ? 'Mac：' : 'Windows：';
    await T(w + '按關閉鈕，等終端機結束才離開', async () => { const r = qrig({ mac }); r.E.win.close(); await r.run(9000); good(r); assert(r.L.indexOf('ptyexit@5') < r.L.findIndex(x => /^exit@/.test(x))); assert(r.L.includes(mac ? 'kill -7 SIGTERM' : 'taskkill /T /F /PID 7')); });
    await T(w + '選單結束（⌘Q），等待中再按關閉鈕', async () => { const r = qrig({ mac }); r.f.quitApp('menu'); await r.run(3); r.E.win.close(); await r.run(9000); good(r); });
    await T(w + '重複要求結束很多次，只結束一次', async () => { const r = qrig({ mac, ptyMs: 200 }); r.f.quitApp('menu'); for (let i = 0; i < 8; i++) { r.f.quitApp('menu'); r.app.quit(); await r.run(10); } await r.run(9000); good(r); assert.strictEqual(r.L.filter(x => x === 'ptykill').length, 1); });
    await T(w + '系統要求結束（沒填原因）', async () => { const r = qrig({ mac }); r.app.quit(); await r.run(9000); good(r); });
    await T(w + '沒有終端機也會結束', async () => { const r = qrig({ mac, pty: false }); r.E.win.close(); await r.run(9000); good(r); });
    await T(w + '終端機不理結束要求：最多約 2.6 秒', async () => { const r = qrig({ mac, ptyMs: null, stuck: true }); r.E.win.close(); await r.run(9000); good(r, 2700); });
    await T(w + '收尾中途丟例外：4 秒保底會結束，關閉鈕與選單都一樣', async () => { for (const go of [r => r.E.win.close(), r => r.f.quitApp('menu')]) { const r = qrig({ mac, boom: true }); try { go(r); } catch (e) {} await r.run(9000); assert.strictEqual(r.exits().join(), 'exit@4000', JSON.stringify(r.L)); assert(r.L.includes('cleanup')); } });
    await T(w + '要重開的結束（換工作區、監視器卡住）：登記重開後一樣等完才離開', async () => { const r = qrig({ mac }); r.app.relaunch(); r.f.quitApp('change-workspace'); await r.run(9000); good(r); assert.strictEqual(r.L[0], 'relaunch'); });
    for (const [n, go] of [['關閉鈕', r => r.E.win.close()], ['選單', r => r.f.quitApp('menu')], ['系統', r => r.app.quit()]]) await T(w + '有工作在跑，' + n + '：先問；取消就不關，再按再問；確定才關', async () => { const r = qrig({ mac, busy: true }); go(r); await r.run(6000); assert.strictEqual(r.asks.length, 1); assert(!r.E.quitting); r.asks[0]({ response: 1 }); await r.run(6000); assert.strictEqual(r.exits().length, 0); assert(r.E.win); go(r); await r.run(10); assert.strictEqual(r.asks.length, 2); r.asks[1]({ response: 0 }); const t0 = 12010; await r.run(9000); good(r, t0 + 400); });
  }
}
(async () => {
  await quitTests();
  await T('平常：檢查沒跑完先等，跑完開一個終端機', async () => { const r = rig(); r.f.ptyStart('/p'); assert.strictEqual(r.spawned.length, 0); assert.strictEqual(Object.keys(r.f.GUARD.wait).join(), 'pty'); r.finish(true); await wait(30); assert.deepStrictEqual(r.spawned, ['/bin/claude']); });
  for (const ok of [true, false]) await T('檢查還沒跑完就關 App，之後檢查' + (ok ? '通過' : '沒過') + '：不再開終端機', async () => { const r = rig(); r.f.ptyStart('/p'); r.E.quitting = true; r.finish(ok); await wait(30); assert.strictEqual(r.f.GUARD.ok, ok); assert.strictEqual(r.spawned.length, 0); });
  await T('結束途中直接要求重開：不開新的，也不丟掉 before-quit 正在等的那個', async () => { const r = rig(), old = r.mk('old'); r.f.GUARD.ok = true; r.E.pty = old; r.E.quitting = true; r.f.ptyStart('/p'); await wait(10); assert.strictEqual(r.spawned.length, 0); assert.strictEqual(r.E.pty, old); assert.strictEqual(r.killed.length, 0); });
  await T('沒在結束時重開：舊的收掉、開新的', async () => { const r = rig(); r.f.GUARD.ok = true; r.E.pty = r.mk('old'); r.f.ptyStart('/p'); assert.deepStrictEqual(r.killed, ['old']); assert.strictEqual(r.spawned.length, 1); });
  await T('平常：檢查沒跑完時送出的對話先等，跑完才開對話程序並送出', async () => { const r = rig(); assert.deepStrictEqual(r.f.chatSend('你好'), { ok: false, pending: true }); assert.strictEqual(r.chats.length, 0); r.finish(true); await wait(30); assert.strictEqual(r.chats.length, 1); assert.deepStrictEqual(r.chats[0].sent, ['你好']); });
  for (const ok of [true, false]) await T('送出對話後檢查還沒跑完就關 App，之後檢查' + (ok ? '通過' : '沒過') + '：不開對話程序', async () => { const r = rig(); r.f.chatSend('你好'); r.E.quitting = true; r.finish(ok); await wait(30); assert.strictEqual(r.f.GUARD.ok, ok); assert.strictEqual(r.chats.length, 0); });
  console.log(bad ? bad + ' 項失敗' : '全部通過'); process.exit(bad ? 1 : 0);
})();
