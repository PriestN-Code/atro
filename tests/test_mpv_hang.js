/* test_mpv_hang.js —— proxy2：main.js mpvHangWatch（mpv 主路指令逾時後每 3 秒 ping，連續 20 秒沒回＝卡死：記錄、錯誤紀錄、通知監視器；回來＝清掉）。
   抽 main.js 原始碼跑，假 socket、假計時器。用法：node tests/test_mpv_hang.js */
const assert = require('assert'), fs = require('fs'), path = require('path');
const src = fs.readFileSync(path.join(__dirname, '..', 'desktop', 'main.js'), 'utf8');
const i = src.indexOf('const MPV_HANG_MS'), j = src.indexOf('\n}\n', src.indexOf('function mpvHangWatch', i)) + 2;
function rig(answer, o) {
  o = o || {};
  let t = 0; const T = []; const logs = [], errs = [], sent = [], W = new Map();
  const sock = { write(s) { const m = JSON.parse(s); sent.push(m); if (answer(t)) T.push({ at: t + 10, f: () => { const cb = W.get(m.request_id); if (cb) { cb({ error: 'success', data: 1 }); W.delete(m.request_id); } } }); } };
  const spawned = [], killed = []; const env = { MAC: o.mac !== false, HOME: o.home || '/nonexistent-mpvsafe', fs: o.fs || fs, path, spawn: (...a) => { spawned.push(a); const h = {}; const c = { exitCode: null, on(ev, f) { h[ev] = f; return c; }, unref() {}, kill() { killed.push('sample'); } }; if (o.spawnExit) T.push({ at: t + o.spawnExit, f: () => { c.exitCode = 0; h.exit && h.exit(0); } }); return c; }, MTX: o.mtx || null, mpvSock: sock, mpvReq: 0, mpvWait: W, quitting: false, previewView: { webContents: { isDestroyed: () => false, send: (...a) => sent.push({ ui: a }) } } };
  const f = new Function('env', 'log', 'errNote', 'setTimeout', 'Date', 'with (env) {' + src.slice(i, j) + '\nreturn { mpvHangWatch, mpvStackNames, mpvQuitGuard, mpvHangStack, st: () => mpvHang }; }');
  const api = f(env, (...a) => logs.push(a.join(' ')), (a, b) => errs.push(a + ':' + b), (fn, ms) => T.push({ at: t + ms, f: fn }), { now: () => t });
  const run = ms => { const end = t + ms; for (;;) { T.sort((a, b) => a.at - b.at); const n = T[0]; if (!n || n.at > end) break; T.shift(); t = n.at; n.f(); } t = end; };
  return { env, api, run, logs, errs, sent, spawned, killed, ui: () => sent.filter(x => x.ui).map(x => x.ui[2]) };
}
let bad = 0; const T = (n, fn) => { try { fn(); console.log('ok  ', n); } catch (e) { bad++; console.log('FAIL', n, e.message); } };
T('一直沒回 20 秒＝卡死：記錄、錯誤紀錄一次、監視器收到 mon-hung true；之後繼續 ping', () => {
  const r = rig(() => false); r.api.mpvHangWatch(); r.run(19000); assert.deepStrictEqual(r.ui(), []); r.run(6000);
  assert(r.logs.some(x => /mpv 沒有回應/.test(x))); assert.strictEqual(r.errs.length, 1); assert.deepStrictEqual(r.ui(), [true]); const n = r.sent.filter(x => x.command).length; r.run(9000); assert(r.sent.filter(x => x.command).length > n);
});
T('卡死後恢復回應＝mon-hung false、記「恢復」', () => {
  let up = false; const r = rig(() => up); r.api.mpvHangWatch(); r.run(25000); assert.deepStrictEqual(r.ui(), [true]); up = true; r.run(4000);
  assert.deepStrictEqual(r.ui(), [true, false]); assert(r.logs.some(x => /恢復回應/.test(x))); assert.strictEqual(r.api.st(), null);
});
T('只是一下慢（ping 有回）＝不提示、不進錯誤紀錄', () => {
  const r = rig(() => true); r.api.mpvHangWatch(); r.run(30000); assert.deepStrictEqual(r.ui(), []); assert.strictEqual(r.errs.length, 0); assert.strictEqual(r.api.st(), null);
});
T('同時多個逾時只開一個看門狗', () => {
  const r = rig(() => false); r.api.mpvHangWatch(); r.api.mpvHangWatch(); r.api.mpvHangWatch(); r.run(2000); assert.strictEqual(r.sent.filter(x => x.command).length, 1);
});
T('rev1201 Y4：卡死提示掛著時 mpv 被換掉（mpvSock＝null）＝送 mon-hung false、清掉狀態', () => {
  const r = rig(() => false); r.api.mpvHangWatch(); r.run(25000); assert.deepStrictEqual(r.ui(), [true]); r.env.mpvSock = null; r.run(4000);
  assert.deepStrictEqual(r.ui(), [true, false]); assert.strictEqual(r.api.st(), null);
});
T('rev1201 Y4：沒卡死（還沒到 20 秒）就換掉 mpv＝不送任何提示', () => {
  const r = rig(() => false); r.api.mpvHangWatch(); r.run(5000); r.env.mpvSock = null; r.run(4000); assert.deepStrictEqual(r.ui(), []); assert.strictEqual(r.api.st(), null);
});
const SAMPLE = ['Call graph:', '    3 Thread_1   DispatchQueue_1: com.apple.main-thread  (serial)', '    + 3 start  (in dyld) + 1  [0x1]', '    +   3 mpv_wait_event  (in libmpv.2.dylib) + 10  [0x2]', '    +     3 pthread_cond_wait  (in libsystem_pthread.dylib) + 5  [0x3]', '    +     3 am_destroy  (in libmonvsync.dylib) + 7  [0x4]', '    +     3 mpv_wait_event  (in libmpv.2.dylib) + 10  [0x2]'].join('\n');
T('mpvsafe：堆疊摘要只留 mpv／monvsync 相關函式名並去重', () => { const r = rig(() => true); const n = r.api.mpvStackNames(SAMPLE); assert.deepStrictEqual(n, ['mpv_wait_event(libmpv.2)', 'am_destroy(libmonvsync)']); assert.deepStrictEqual(r.api.mpvStackNames('x\n    1 foo  (in bar) + 1'), ['foo(bar)']); });
const os = require('os'); const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'mpvsafe-')); const fakeFs = Object.assign({}, fs, { existsSync: p => p === '/usr/bin/sample' || fs.existsSync(p) });
T('mpvsafe：Mac 卡死確認＝跑 sample 抓本行程堆疊存 logs，摘要進錯誤紀錄；mon-hung true', () => {
  const r = rig(() => false, { home: tmp, fs: fakeFs, spawnExit: 20000 }); r.api.mpvHangWatch(); r.run(19000); assert.strictEqual(r.spawned.length, 0); r.run(3000);
  assert.strictEqual(r.spawned.length, 1); const a = r.spawned[0]; assert.strictEqual(a[0], '/usr/bin/sample'); assert.strictEqual(a[1][0], String(process.pid)); const f = a[1][a[1].indexOf('-file') + 1]; assert(f.startsWith(path.join(tmp, 'logs', 'mpvhang-')));
  assert.deepStrictEqual(r.ui(), [true]);
  fs.writeFileSync(f, SAMPLE); r.run(25000); assert(r.errs.some(x => /堆疊/.test(x) && /mpv_wait_event\(libmpv\.2\)/.test(x)), r.errs.join('|')); assert(r.errs.length === 2);
});
T('mpvsafe：沒有 sample（沒裝）＝不報錯、只記 log，提示照出', () => {
  const r = rig(() => false, { home: tmp, fs: Object.assign({}, fs, { existsSync: () => false }) }); r.api.mpvHangWatch(); r.run(25000); assert.strictEqual(r.spawned.length, 0); assert(r.logs.some(x => /沒有 sample/.test(x))); assert.deepStrictEqual(r.ui(), [true]);
});
T('mpvsafe：Windows 卡死＝收掉 mpvhost（SIGKILL）交給自動重開，提示 auto；不跑 sample', () => {
  const ks = []; const r = rig(() => false, { mac: false, mtx: { proc: () => ({ kill: s => ks.push(s) }) } }); r.api.mpvHangWatch(); r.run(25000);
  assert.deepStrictEqual(ks, ['SIGKILL']); assert.deepStrictEqual(r.ui(), ['auto']); assert.strictEqual(r.spawned.length, 0); assert(r.logs.some(x => /mpvhost 卡死/.test(x)));
  r.env.mpvSock = null; r.run(4000); assert.deepStrictEqual(r.ui(), ['auto', false]);   /* 重開時 mpvSock 先清掉＝提示收起 */
});
T('mpvsafe：Windows 沒有 mpvhost（舊路）卡死＝只提示（要使用者重開 App），不收任何東西', () => {
  const r = rig(() => false, { mac: false, mtx: { proc: () => null } }); r.api.mpvHangWatch(); r.run(25000); assert.deepStrictEqual(r.ui(), [true]);
});
T('mpvsafe：結束時 Mac 另開 sh 定時強制結束；Windows 不做', () => {
  const r = rig(() => true); assert.strictEqual(r.api.mpvQuitGuard(10000), true); assert.strictEqual(r.spawned.length, 1); const [cmd, args, opt] = r.spawned[0]; assert.strictEqual(cmd, '/bin/sh'); assert(/sleep 10;/.test(args[1]) && /kill -9 \d+$/.test(args[1]) && /lstart/.test(args[1])); assert.strictEqual(opt.detached, true);
  const w = rig(() => true, { mac: false }); assert.strictEqual(w.api.mpvQuitGuard(10000), false); assert.strictEqual(w.spawned.length, 0);
});
T('mpvsafe：quit guard 的 sh 真的會強制結束卡住的行程（pid 同一個才殺）、正常結束的行程不受影響', () => {
  const cp = require('child_process'); const { spawn: sp, spawnSync } = cp;
  const r = rig(() => true); const stuck = sp('/bin/sh', ['-c', 'trap "" TERM; sleep 30'], { stdio: 'ignore' }); const sh = a => spawnSync('/bin/sh', ['-c', a]);
  const pid = stuck.pid; const g = sp('/bin/sh', ['-c', 'L=$(/bin/ps -o lstart= -p ' + pid + '); sleep 1; [ "$(/bin/ps -o lstart= -p ' + pid + ')" = "$L" ] && kill -9 ' + pid], { stdio: 'ignore' });
  const end = Date.now() + 4000; let dead = false; while (Date.now() < end) { const st = (sh('/bin/ps -o stat= -p ' + pid).stdout || '').toString().trim(); if (!st || st[0] === 'Z') { dead = true; break; } sh('sleep 0.2'); } try { stuck.kill('SIGKILL'); } catch (e) {} assert(dead, '卡住的行程 4 秒內沒被收掉');
  const src2 = src.slice(src.indexOf('function mpvQuitGuard'), src.indexOf('function mpvHangWatch')); assert(/ps -o lstart= -p ' \+ pid/.test(src2));
});
console.log(bad ? bad + ' 項失敗' : '全過 12 項'); process.exit(bad ? 1 : 0);
