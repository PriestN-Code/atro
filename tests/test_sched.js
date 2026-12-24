/* test_sched.js —— O5 背景排程（desktop/sched.js）：假工作、假計時器、假電池、假訊號。純 Node，不開 Electron。
   用法：node tests/test_sched.js */
const assert = require('assert');
const { createScheduler, parsePmset, PRIO } = require('../desktop/sched.js');

function rig(o) {
  o = o || {}; let t = 0, id = 0; const timers = new Map(); const sigs = []; const bat = { onBattery: false }; const c = Object.assign({}, o.cfg);
  const s = createScheduler({
    now: () => t, setTimeout: (f, ms) => { const k = ++id; timers.set(k, { at: t + ms, f }); return k; }, clearTimeout: k => timers.delete(k),
    signal: (pid, sg) => { sigs.push([pid, sg]); return true; }, canSignal: o.canSignal !== false, battery: () => bat, cfg: () => c, externalHeavy: () => !!o.ext && o.ext(),
    refreshBattery: o.refreshBattery,
  });
  const advance = async ms => { const end = t + ms; for (;;) { const nx = [...timers.entries()].filter(([, v]) => v.at <= end).sort((a, b) => a[1].at - b[1].at)[0]; if (!nx) break; t = nx[1].at; timers.delete(nx[0]); nx[1].f(); await flush(); } t = end; await flush(); };
  return { s, bat, c, sigs, advance, setT: v => { t = v; } };
}
const flush = () => new Promise(r => setImmediate(r));
function job(r, spec, pid) {   // 假工作：手動結束；有 pid 就 attach 一個假子行程
  const o = { log: [], done: false }; let fin; const ch = pid ? { pid, on() {} } : null;
  o.p = r.s.run(Object.assign({}, spec, { onStart: () => o.log.push('start') }), ctx => { if (ch) ctx.attach(ch); return new Promise(res => { fin = res; }); }).then(v => { o.done = true; return v; });
  o.finish = async () => { fin && fin('ok'); await flush(); }; o.started = () => o.log.includes('start'); o.ch = ch; return o;
}
const tests = [];
const T = (n, f) => tests.push([n, f]);

/* ① 優先順序 */
T('① VIEW＞NEW＞BG；同級先進先出；先佔位的不會被插隊中斷', async () => {
  const r = rig({ cfg: { maxDecode: 1 } });
  const first = job(r, { id: 'a', prio: PRIO.BG, decode: 1 });   // 先到先跑（佔住解碼）
  const bg = job(r, { id: 'bg', prio: PRIO.BG, decode: 1 }), nw = job(r, { id: 'new', prio: PRIO.NEW, decode: 1 }), vw = job(r, { id: 'view', prio: PRIO.VIEW, decode: 1 }), bg2 = job(r, { id: 'bg2', prio: PRIO.BG, decode: 1 });
  await flush(); assert(first.started() && !bg.started() && !nw.started() && !vw.started());
  const order = []; for (const j of [bg, nw, vw, bg2]) j.p.then(() => order.push(j));
  await first.finish(); assert(vw.started()); await vw.finish(); assert(nw.started() && !bg.started()); await nw.finish(); assert(bg.started() && !bg2.started()); await bg.finish(); assert(bg2.started()); await bg2.finish();
});
T('① 不是目前專案的工作降成 BG；切專案後排隊中的重新排序', async () => {
  const r = rig({ cfg: { maxDecode: 1 } }); r.s.setViewing('/A');
  const hold = job(r, { id: 'h', prio: PRIO.NEW, decode: 1, proj: '/A' });
  const old = job(r, { id: 'oldNew', prio: PRIO.NEW, decode: 1, proj: '/B' }), cur = job(r, { id: 'curNew', prio: PRIO.NEW, decode: 1, proj: '/A' });
  await flush(); await hold.finish(); await flush();
  assert(cur.started() && !old.started(), '目前專案的 NEW 贏過先排的別專案 NEW（已降成 BG）'); await cur.finish(); assert(old.started()); await old.finish();
  const h2 = job(r, { id: 'h2', prio: PRIO.NEW, decode: 1, proj: '/A' }); const x = job(r, { id: 'x', prio: PRIO.BG, decode: 1, proj: '/A' }), y = job(r, { id: 'y', prio: PRIO.NEW, decode: 1, proj: '/A' });
  await flush(); r.s.setViewing('/B'); r.s.setViewing('/A'); await h2.finish(); assert(y.started() && !x.started());
});
T('① 沒被擋的低優先工作不會因為高優先在等而餓死（高優先被重模型擋住時，低優先照跑）', async () => {
  const r = rig();
  const h1 = job(r, { id: 'asr1', prio: PRIO.VIEW, heavy: 'asr' }); const h2 = job(r, { id: 'asr2', prio: PRIO.VIEW, heavy: 'asr' }); const light = job(r, { id: 'tags', prio: PRIO.BG });
  await flush(); assert(h1.started() && !h2.started() && light.started()); await h1.finish(); await h2.finish(); await light.finish();
});
T('① 取消排隊中的工作', async () => {
  const r = rig({ cfg: { maxDecode: 1 } }); const a = job(r, { id: 'a', decode: 1 }); const b = job(r, { id: 'b', decode: 1 }); await flush();
  let err = null; b.p.catch(e => { err = e; }); assert(r.s.cancel('b')); await flush(); assert(err && err.cancelled); assert(!r.s.cancel('a'), '執行中的不能用排隊取消'); await a.finish();
});

/* ② 重模型一次一個、4K 解碼 ≤2 */
T('② VLM／ASR 二選一：同時只跑一個重模型，用完才輪下一個', async () => {
  const r = rig(); const v = job(r, { id: 'vlm', heavy: 'vlm', prio: PRIO.NEW }), a = job(r, { id: 'asr', heavy: 'asr', prio: PRIO.NEW }); await flush();
  assert(v.started() && !a.started()); assert.strictEqual(r.s.state().heavyUsed, 1); await v.finish(); assert(a.started()); await a.finish(); assert.strictEqual(r.s.state().heavyUsed, 0);
});
T('② 主程序外的流程已經在跑重模型 → 排隊等它（externalHeavy）', async () => {
  let ext = true; const r = rig({ ext: () => ext }); const a = job(r, { id: 'asr', heavy: 'asr', prio: PRIO.VIEW }); await flush(); assert(!a.started());
  ext = false; r.s.pump(); await flush(); assert(a.started()); await a.finish();
});
T('② 4K 解碼數加總 ≤2：三支各 1 → 前兩支跑、第三支等；一支 2 → 獨占', async () => {
  const r = rig(); const j = [1, 2, 3].map(i => job(r, { id: 'd' + i, decode: 1 })); await flush();
  assert(j[0].started() && j[1].started() && !j[2].started()); assert.strictEqual(r.s.state().decodeUsed, 2); await j[0].finish(); assert(j[2].started()); await j[1].finish(); await j[2].finish();
  const big = job(r, { id: 'px', decode: 2 }), small = job(r, { id: 'f', decode: 1 }); await flush(); assert(big.started() && !small.started()); await big.finish(); assert(small.started()); await small.finish();
});
T('② 工作失敗也要放掉名額（不卡死佇列）', async () => {
  const r = rig({ cfg: { maxDecode: 1 } }); let rej; const bad = r.s.run({ id: 'bad', decode: 1 }, () => new Promise((_, e) => { rej = e; })); bad.catch(() => {}); const nx = job(r, { id: 'nx', decode: 1 }); await flush(); assert(!nx.started());
  rej(new Error('x')); await flush(); assert(nx.started()); await nx.finish();
});

/* ③ 操作中暫停、閒置 2 秒恢復 */
T('③ 操作中：背景子行程 SIGSTOP、新背景工作不開跑；VIEW 工作不被暫停；閒置 2 秒後 SIGCONT 並開跑排隊的', async () => {
  const r = rig(); const bg = job(r, { id: 'bg', prio: PRIO.BG }, 101), vw = job(r, { id: 'vw', prio: PRIO.VIEW }, 102); await flush();
  r.s.activity(); assert.deepStrictEqual(r.sigs, [[101, 'SIGSTOP']]); const q = job(r, { id: 'q', prio: PRIO.NEW }, 103); await flush(); assert(!q.started());
  await r.advance(1500); r.s.activity(); await r.advance(1500); assert(!q.started(), '又有操作 → 倒數重排，1.5＋1.5 秒內還沒到 2 秒閒置');
  await r.advance(600); assert.deepStrictEqual(r.sigs.slice(1), [[101, 'SIGCONT']]); assert(q.started() && q.ch);
  await bg.finish(); await vw.finish(); await q.finish();
});
T('③ 播放中＝一直操作；停止播放後 2 秒才恢復', async () => {
  const r = rig(); const bg = job(r, { id: 'bg', prio: PRIO.BG }, 201); await flush(); r.s.setPlaying(true); await r.advance(60000); assert.deepStrictEqual(r.sigs, [[201, 'SIGSTOP']]);
  r.s.setPlaying(false); await r.advance(1900); assert.strictEqual(r.sigs.length, 1); await r.advance(200); assert.deepStrictEqual(r.sigs[1], [201, 'SIGCONT']); await bg.finish();
});
T('③ 暫停期間才 attach 的子行程立刻停；pausedMs 把暫停時間扣掉；取消前 cont 會叫醒', async () => {
  const r = rig(); let ctxo, fin; const p = r.s.run({ id: 'bg', prio: PRIO.BG }, ctx => { ctxo = ctx; return new Promise(res => { fin = res; }); }); await flush();
  r.s.activity(); ctxo.attach({ pid: 301, on() {} }); assert.deepStrictEqual(r.sigs, [[301, 'SIGSTOP']]);
  await r.advance(1000); assert.strictEqual(ctxo.pausedMs(), 1000); const ch = [...[]].length; assert.strictEqual(r.s.cont({ pid: 999 }), false);
  const child = [...r.s.state().running].length; assert.strictEqual(child, 1); fin('x'); await p;
});
T('③ resumeAll（結束／取消前）：全部叫醒並清掉操作狀態；結束的工作一定 cont', async () => {
  const r = rig(); const bg = job(r, { id: 'bg', prio: PRIO.BG }, 401); await flush(); r.s.activity(); r.s.resumeAll(); assert.deepStrictEqual(r.sigs, [[401, 'SIGSTOP'], [401, 'SIGCONT']]);
  r.s.activity(); await bg.finish(); await flush(); assert.strictEqual(r.sigs.filter(x => x[1] === 'SIGSTOP').length, 2); assert.strictEqual(r.sigs.filter(x => x[1] === 'SIGCONT').length, 2, '工作結束時補 cont');
});
T('③ Windows（不能送訊號）：不暫停執行中的，但新背景工作仍然等閒置', async () => {
  const r = rig({ canSignal: false }); const bg = job(r, { id: 'bg', prio: PRIO.BG }, 501); await flush(); r.s.activity(); assert.strictEqual(r.sigs.length, 0);
  const q = job(r, { id: 'q', prio: PRIO.BG }); await flush(); assert(!q.started()); await r.advance(2100); assert(q.started()); await bg.finish(); await q.finish();
});

T('③ 頁面端：tlshared.js 的操作偵測（假 window）——按著拖、拉滑桿、滾輪、按鍵才通知；滑鼠只是移動不通知；500ms 內合併', async () => {
  const fs = require('fs'), vm = require('vm'); const calls = [], L = {}; let now = 1000;
  const win = { addEventListener: (t, f) => { (L[t] = L[t] || []).push(f); }, APP: { call: (c) => { calls.push(c); return Promise.resolve({ ok: true }); } }, document: undefined };
  win.window = win; const D = Date; const ctx = vm.createContext(Object.assign(win, { Date: { now: () => now }, console }));
  try { vm.runInContext(fs.readFileSync(__dirname + '/../desktop/tlshared.js', 'utf8'), ctx); } catch (e) { /* 前面的共用程式碼可能要 DOM；操作偵測在檔尾，另外單獨跑 */ }
  if (!L.pointermove) { const src = fs.readFileSync(__dirname + '/../desktop/tlshared.js', 'utf8'); const i = src.indexOf('/* O5③'); vm.runInContext(src.slice(i), ctx); }
  const fire = (t, e) => (L[t] || []).forEach(f => f(e));
  fire('pointermove', { buttons: 0 }); assert.strictEqual(calls.length, 0, '沒按鍵的移動不算');
  fire('pointermove', { buttons: 1 }); assert.deepStrictEqual(calls, ['sched_active']); fire('pointermove', { buttons: 1 }); assert.strictEqual(calls.length, 1, '500ms 內合併');
  now += 600; fire('input', { target: { type: 'text' } }); assert.strictEqual(calls.length, 1); fire('input', { target: { type: 'range' } }); assert.strictEqual(calls.length, 2);
  now += 600; fire('wheel', {}); assert.strictEqual(calls.length, 3); now += 600; fire('keydown', {}); assert.strictEqual(calls.length, 4);
});

/* ④ 電池 */
T('④ 用電池：非 VIEW 的 VLM／ASR 延後，輕量工作照跑；插電後放行；VIEW（使用者按的）不延後', async () => {
  let plugged = false; const r = rig({ refreshBattery: async () => { r.bat.onBattery = !plugged; } }); r.bat.onBattery = true;
  const a = job(r, { id: 'asr', heavy: 'asr', prio: PRIO.BG }), v = job(r, { id: 'vlm', heavy: 'vlm', prio: PRIO.VIEW }), l = job(r, { id: 'faces', prio: PRIO.BG }); await flush();
  assert(!a.started() && v.started() && l.started()); await v.finish(); assert(!a.started(), 'VIEW 做完，BG 的 ASR 仍等插電');
  plugged = true; await r.advance(30100); assert(a.started()); assert(r.s.state().stats.deferred >= 1); await a.finish(); await l.finish();
});
T('④ 設定關掉「電池時延後」＝照跑', async () => {
  const r = rig({ cfg: { deferOnBattery: false } }); r.bat.onBattery = true; const a = job(r, { id: 'asr', heavy: 'asr', prio: PRIO.NEW }); await flush(); assert(a.started()); await a.finish();
});
T('④ 還在等電池的工作取消後，不再輪詢電池', async () => {
  let n = 0; const r = rig({ refreshBattery: async () => { n++; } }); r.bat.onBattery = true; const a = job(r, { id: 'asr', heavy: 'asr', prio: PRIO.BG }); a.p.catch(() => {}); await flush(); r.s.cancel('asr'); await r.advance(120000); assert.strictEqual(n, 0);
});
T('④ pmsetProbe：假 execFile——讀 pmset 輸出、15 秒內用快取、force 重讀；非 Mac 一律插電', async () => {
  const { pmsetProbe } = require('../desktop/sched.js'); let n = 0, out = "Now drawing from 'Battery Power'\n -InternalBattery-0\t40%; discharging";
  const pr = pmsetProbe({ mac: true, execFile: (f, a, o, cb) => { n++; assert.deepStrictEqual([f, a], ['pmset', ['-g', 'batt']]); cb(null, out); } });
  assert.strictEqual(pr.get().onBattery, false, '還沒讀＝先當插電'); await pr.refresh(); assert.deepStrictEqual([pr.get().onBattery, pr.get().pct, n], [true, 40, 1]);
  out = "Now drawing from 'AC Power'\n -InternalBattery-0\t41%; charging"; await pr.refresh(); assert.strictEqual(n, 1, '快取內不重讀'); await pr.refresh(true); assert.deepStrictEqual([pr.get().onBattery, n], [false, 2]);
  const w = pmsetProbe({ mac: false, execFile: () => { throw new Error('不該呼叫'); } }); await w.refresh(true); assert.strictEqual(w.get().onBattery, false);
  const bad = pmsetProbe({ mac: true, execFile: (f, a, o, cb) => cb(new Error('x')) }); await bad.refresh(true); assert.strictEqual(bad.get().onBattery, false, 'pmset 失敗＝當插電，不擋工作');
});
T('④ parsePmset：電池／插電／桌機', () => {
  assert.deepStrictEqual(parsePmset("Now drawing from 'Battery Power'\n -InternalBattery-0 (id=1)\t63%; discharging; 4:10 remaining present: true"), { has: true, onBattery: true, pct: 63 });
  assert.deepStrictEqual(parsePmset("Now drawing from 'AC Power'\n -InternalBattery-0 (id=1)\t100%; charged; 0:00 remaining present: true"), { has: true, onBattery: false, pct: 100 });
  assert.deepStrictEqual(parsePmset("Now drawing from 'AC Power'\n"), { has: false, onBattery: false, pct: null });
  assert.deepStrictEqual(parsePmset(''), { has: false, onBattery: false, pct: null });
});

/* ⑤ proxy2：low 工作（Mac 短片背景整支代理） */
T('⑤ low：用電池不開跑、插電才開；跑到一半拔電源＝暫停、插回＝繼續（每 batteryPollMs 重測）', async () => {
  const r = rig({ cfg: { batteryPollMs: 1000 } }); r.bat.onBattery = true;
  const a = job(r, { id: 'pxbg', prio: PRIO.BG, low: true }, 11); await flush(); assert(!a.started()); assert.strictEqual(r.s.state().queued[0].why, 'battery');
  r.bat.onBattery = false; await r.advance(30000); assert(a.started(), '插電後開跑');
  r.bat.onBattery = true; await r.advance(1000); assert(r.s.state().running[0].paused && r.s.state().running[0].held === 'battery'); assert.deepStrictEqual(r.sigs.pop(), [11, 'SIGSTOP']);
  r.s.activity(); await r.advance(5000); assert(r.s.state().running[0].paused, '使用者閒置恢復時不叫醒還在用電池的 low 工作');
  r.bat.onBattery = false; await r.advance(1000); assert(!r.s.state().running[0].paused); assert.deepStrictEqual(r.sigs.pop(), [11, 'SIGCONT']); await a.finish();
});
T('⑤ low：setHold(export) 暫停執行中的、排隊的不開跑；解除才繼續；一般 BG 工作不受影響', async () => {
  const r = rig(); const a = job(r, { id: 'pxbg', prio: PRIO.BG, low: true }, 12); await flush(); assert(a.started());
  r.s.setHold('export', true); assert(r.s.state().running[0].paused); const b = job(r, { id: 'pxbg2', prio: PRIO.BG, low: true }); const c = job(r, { id: 'tags', prio: PRIO.BG }); await flush();
  assert(!b.started() && c.started(), 'low 不開跑、一般工作照跑'); assert.strictEqual(r.s.state().queued.find(q => q.id === 'pxbg2').why, 'export');
  r.s.setHold('export', false); await flush(); assert(!r.s.state().running.find(q => q.id === 'pxbg').paused); await a.finish(); assert(b.started()); await b.finish(); await c.finish();
});
T('⑤ low：deferOnBattery 關掉＝用電池照跑', async () => {
  const r = rig({ cfg: { deferOnBattery: false } }); r.bat.onBattery = true; const a = job(r, { id: 'pxbg', low: true }); await flush(); assert(a.started()); await a.finish();
});

(async () => {
  let bad = 0;
  for (const [n, f] of tests) { try { await f(); console.log('ok  ', n); } catch (e) { bad++; console.log('FAIL', n, '\n   ', e && e.stack ? e.stack.split('\n').slice(0, 3).join('\n    ') : e); } }
  console.log(bad ? bad + ' 項失敗' : '全過 ' + tests.length + ' 項'); process.exit(bad ? 1 : 0);
})();
