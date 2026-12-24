/* test_memwd.js —— 記憶體 Watchdog（desktop/memwd.js）：假數值、假計時器、假動作。純 Node，不開 Electron。
   涵蓋：等級判斷（百分比＋壓力等級＋絕對底線）、遲滯（升級連續 N 次、降級撐過 holdMs 且一次一級）、控制器三級動作（enter／exit 順序、冪等）、
   假資料注入（EDITDESK_FAKE_AVAIL_GB／EDITDESK_MEMWD_FAKE 檔）、ps／Electron RSS 解析、sched.setMem 暫停／恢復。
   用法：node tests/test_memwd.js */
const assert = require('assert'), fs = require('fs'), os = require('os'), path = require('path');
const M = require('../desktop/memwd.js'), { createScheduler } = require('../desktop/sched.js');
const tests = []; const T = (n, f) => tests.push([n, f]);
const mac = (pct, pressure, gb) => ({ win: false, freePct: pct, pressure: pressure == null ? 1 : pressure, availGb: gb == null ? pct / 100 * 16 : gb, totalGb: 16 });
const win = pct => ({ win: true, freePct: pct, pressure: null, availGb: pct / 100 * 16, totalGb: 16 });

T('rawLevel：Mac 百分比門檻（22／14／7）', () => {
  assert.equal(M.rawLevel(mac(40)), 0); assert.equal(M.rawLevel(mac(22)), 0); assert.equal(M.rawLevel(mac(21.9)), 1);
  assert.equal(M.rawLevel(mac(14)), 1); assert.equal(M.rawLevel(mac(13.9)), 2); assert.equal(M.rawLevel(mac(7)), 2); assert.equal(M.rawLevel(mac(6.9)), 3);
});
T('rawLevel：系統壓力等級＝4 直接危急；2 不單獨算（實測空閒 28～43% 就會跳 2），百分比照算', () => {
  assert.equal(M.rawLevel(mac(50, 2)), 0); assert.equal(M.rawLevel(mac(30, 2)), 0); assert.equal(M.rawLevel(mac(50, 4)), 3); assert.equal(M.rawLevel(mac(10, 2)), 2); assert.equal(M.rawLevel(mac(10, 4)), 3); assert.equal(M.rawLevel(mac(30, 1)), 0);
});
T('rawLevel：可用 < 1 GB 一律危急（大記憶體機器的底線）', () => { assert.equal(M.rawLevel({ win: false, freePct: 50, pressure: 1, availGb: 0.9, totalGb: 64 }), 3); });
T('rawLevel：Windows 用自己的門檻（15／9／5）', () => { assert.equal(M.rawLevel(win(16)), 0); assert.equal(M.rawLevel(win(14)), 1); assert.equal(M.rawLevel(win(8)), 2); assert.equal(M.rawLevel(win(4)), 3); });
T('rawLevel：換出速率（MB/s）24／100／320；空閒％正常也照算（提早的訊號），但最多到警告', () => {
  const sw = v => Object.assign(mac(60), { swapMBs: v }); assert.equal(M.rawLevel(sw(0)), 0); assert.equal(M.rawLevel(sw(23)), 0); assert.equal(M.rawLevel(sw(24)), 1); assert.equal(M.rawLevel(sw(99)), 1); assert.equal(M.rawLevel(sw(100)), 2); assert.equal(M.rawLevel(sw(320)), 2, '空閒充足＝最多警告'); assert.equal(M.rawLevel(Object.assign(mac(18), { swapMBs: 320 })), 3, '空閒低於注意門檻＝換出可到危急');
  assert.equal(M.rawLevel(Object.assign(mac(10), { swapMBs: 30 })), 2, '兩個訊號取較嚴重者'); assert.equal(M.rawLevel(sw(11), M.CFG, 4), 0, '降級判斷：掉到門檻一半（12）以下才算回落'); assert.equal(M.rawLevel(sw(13), M.CFG, 4), 1);
});
T('rawLevel：32 GB 空閒 32%、高換出＝最多警告；門檻 ×2；壓力 4／可用 <1 GB 照舊危急', () => {
  const m32 = (pct, v, pr, gb) => ({ win: false, freePct: pct, pressure: pr || 2, availGb: gb == null ? pct / 100 * 32 : gb, totalGb: 32, swapMBs: v });
  assert.equal(M.rawLevel(m32(32, 47)), 0); assert.equal(M.rawLevel(m32(32, 48)), 1); assert.equal(M.rawLevel(m32(32, 199)), 1); assert.equal(M.rawLevel(m32(32, 400)), 2); assert.equal(M.rawLevel(m32(32, 1000)), 2);
  assert.equal(M.rawLevel(m32(18, 400)), 2, '640 以下不到危急'); assert.equal(M.rawLevel(m32(18, 640)), 3); assert.equal(M.rawLevel(m32(32, 1000, 4)), 3); assert.equal(M.rawLevel(m32(32, 0, 2, 0.9)), 3);
  assert.equal(M.rawLevel(Object.assign(mac(60), { totalGb: 8, availGb: 4.8, swapMBs: 23 })), 0, '小於 16 GB 用原值'); assert.equal(M.rawLevel(Object.assign(mac(60), { totalGb: 8, availGb: 4.8, swapMBs: 24 })), 1);
  const s = M.createStepper(); let t = 0; for (let i = 0; i < 10; i++) s.feed(m32(32, 1000), (t += 2000)); assert.equal(s.level, 2);
});
T('取樣器：換出計數器倒退／不合理跳增＝swapMBs null，旗標只給一次，之後重新起算', () => {
  let now = 0, cnt = 100000; const koffi = { load: () => ({ func: sig => (name, out) => { if (/uint64/.test(sig)) { out[0] = BigInt(cnt); return 0; } out[0] = /pagesize/.test(name) ? 16384 : /pressure/.test(name) ? 1 : 60; return 0; } }) };
  const smp = M.createSampler({ env: {}, mac: true, koffi, now: () => now, os: { totalmem: () => 32 * 2 ** 30 } }); const f = d => { now += 2000; cnt += d; return smp(); };
  f(0); assert.equal(f(6400).swapMBs, 50);
  let r = f(-50000); assert.equal(r.swapMBs, null, '倒退'); assert.equal(r.swapBad.why, 'backwards'); assert.equal(f(6400).swapMBs, 50, '從新基準重算');
  r = f(2000000); assert.equal(r.swapMBs, null, '31 GB／2 秒'); assert.ok(!r.swapBad, '只記一次'); assert.equal(f(0).swapMBs, 0);
  now += 10; cnt += 6400; assert.ok(smp().swapMBs != null, '兩次取樣很近不誤判');
});
T('控制器：swapBad 寫一筆 swap_bad 紀錄', async () => { const r = rig(); r.set(Object.assign(mac(60), { swapMBs: null, swapBad: { why: 'jump' } }), mac(60)); await r.tick(5); assert.deepEqual(r.logs.map(l => l.ev), ['swap_bad']); });
T('遲滯：換出速率訊號同樣要連續 2 次、降級撐 30 秒', () => {
  const s = M.createStepper(); let t = 0; const sw = v => Object.assign(mac(60), { swapMBs: v }); const f = x => s.feed(x, (t += 2000));
  f(sw(100)); assert.equal(s.level, 0); f(sw(100)); assert.equal(s.level, 2); for (let i = 0; i < 15; i++) f(sw(0)); assert.equal(s.level, 2, '28 秒還不降'); f(sw(0)); assert.equal(s.level, 1, '30 秒降一級');
});
T('取樣器：換出速率＝計數器差×頁大小÷時間（近 swapWinMs 平均）', () => {
  let now = 0, cnt = 1000, lvl = 60; const koffi = { load: () => ({ func: sig => (name, out, len) => { if (/uint64/.test(sig)) { out[0] = BigInt(cnt); return 0; } out[0] = /pagesize/.test(name) ? 16384 : /pressure/.test(name) ? 1 : lvl; return 0; } }) };
  /* memwdtest（2026-12-08）：總記憶體固定注入 16 GB（換出門檻依記憶體縮放，不注入時結果隨測試機器記憶體大小變） */
  const smp = M.createSampler({ env: {}, mac: true, koffi, now: () => now, swapWinMs: 10000, os: { totalmem: () => 16 * 2 ** 30 } });
  let r = smp(); assert.equal(r.swapMBs, null, '第一次沒有速率'); now += 2000; cnt += 6400; r = smp(); assert.equal(r.swapMBs, 50, '6400 頁×16KB＝100MB／2 秒＝50 MB/s'); assert.equal(M.rawLevel(r), 1);
  now += 2000; cnt += 0; r = smp(); assert.equal(Math.round(r.swapMBs), 25, '近 4 秒平均'); now += 12000; r = smp(); assert.equal(r.swapMBs, 0, '視窗滑過去後歸零');
});
T('取樣器：同樣 50 MB/s 換出，16 GB＝注意、64 GB＝正常（門檻依總記憶體縮放）', () => {
  const run = gb => { let now = 0, cnt = 1000; const koffi = { load: () => ({ func: sig => (name, out) => { if (/uint64/.test(sig)) { out[0] = BigInt(cnt); return 0; } out[0] = /pagesize/.test(name) ? 16384 : /pressure/.test(name) ? 1 : 60; return 0; } }) };
    const smp = M.createSampler({ env: {}, mac: true, koffi, now: () => now, swapWinMs: 10000, os: { totalmem: () => gb * 2 ** 30 } }); smp(); now += 2000; cnt += 6400; const r = smp();
    assert.equal(r.swapMBs, 50); assert.equal(r.totalGb, gb); return M.rawLevel(r); };
  assert.equal(run(16), 1, '16 GB：50 ≥ 24'); assert.equal(run(64), 0, '64 GB：門檻 ×4＝96，50 不到');
});
T('rawLevel：量不到（null）＝0', () => { assert.equal(M.rawLevel({ win: false, freePct: null, pressure: null, availGb: null }), 0); });

T('遲滯：升級要連續 upN 次；單次抖動不動', () => {
  const s = M.createStepper(); let t = 0; const f = x => s.feed(x, (t += 2000));
  assert.equal(f(mac(10)).level, 0); assert.equal(f(mac(40)).level, 0);   // 一次低、一次回來＝不升
  assert.equal(f(mac(10)).level, 0); const r = f(mac(10)); assert.equal(r.level, 2); assert.ok(r.changed && r.prev === 0, '可以直接跳到警告');
});
T('遲滯：降級要撐過 holdMs、而且要比進入門檻多出 margin；一次一級', () => {
  const s = M.createStepper(); let t = 0; const f = x => s.feed(x, t);
  for (let i = 0; i < 2; i++) { t += 2000; f(mac(5)); } assert.equal(s.level, 3);
  t += 2000; f(mac(50)); assert.equal(s.level, 3, '剛回落不降');
  t += 29000; f(mac(50)); assert.equal(s.level, 3, '29 秒還不降'); t += 2000; assert.equal(f(mac(50)).level, 2, '30 秒降一級');
  t += 2000; f(mac(50)); assert.equal(s.level, 2, '下一級要再等 holdMs'); t += 30000; assert.equal(f(mac(50)).level, 1); t += 30000; assert.equal(f(mac(50)).level, 0);
});
T('遲滯：回落到門檻上方但不到 margin 內（21%）＝不算回落', () => {
  const s = M.createStepper(); let t = 0; const f = x => s.feed(x, t);
  for (let i = 0; i < 2; i++) { t += 2000; f(mac(18)); } assert.equal(s.level, 1);
  for (let i = 0; i < 40; i++) { t += 2000; f(mac(24)); } assert.equal(s.level, 1, '24% 在 22＋4 內＝遲滯帶，不降');
  for (let i = 0; i < 20; i++) { t += 2000; f(mac(27)); } assert.equal(s.level, 0, '27%＝出了遲滯帶，撐 30 秒才降');
});
T('遲滯：回落途中又壓下來＝重新計時（不來回跳）', () => {
  const s = M.createStepper(); let t = 0; const f = x => s.feed(x, t);
  for (let i = 0; i < 2; i++) { t += 2000; f(mac(10)); } assert.equal(s.level, 2);
  t += 2000; f(mac(50)); t += 25000; f(mac(50)); t += 2000; f(mac(12)); t += 20000; f(mac(50)); assert.equal(s.level, 2, '中途壓下來後重新計時'); t += 12000; assert.equal(f(mac(50)).level, 2, '才 12 秒不降'); t += 20000; assert.equal(f(mac(50)).level, 1);
});

function rig(o) {
  o = o || {}; let t = 1e6; const logs = [], acts = [], samples = []; let en = true; const timers = [];
  const deps = {
    now: () => t, sample: () => samples.length > 1 ? samples.shift() : samples[0], snapshot: () => ({ electron: { main: 300 }, children: { 'llama-server': 5900 } }), enabled: () => en, log: e => logs.push(e),
    enter: { 1: i => acts.push(['enter1', i.name]), 2: i => acts.push(['enter2', i.name]), 3: i => acts.push(['enter3', i.name]) }, exit: { 1: i => acts.push(['exit1', i.name]), 2: i => acts.push(['exit2', i.name]), 3: i => acts.push(['exit3', i.name]) },
  };
  const w = M.createMemwd(deps);
  return { w, logs, acts, set: (...s) => { samples.length = 0; samples.push(...s); }, tick: async (n, ms) => { for (let i = 0; i < (n || 1); i++) { t += ms == null ? 2000 : ms; await w.tick(); } }, off: () => { en = false; }, on: () => { en = true; } };
}
T('控制器：正常＝不動作也不寫紀錄', async () => { const r = rig(); r.set(mac(60)); await r.tick(10); assert.deepEqual(r.acts, []); assert.equal(r.logs.length, 0); assert.equal(r.w.level, 0); });
T('控制器：升到危急＝enter1→2→3 依序、各一次；紀錄含 RSS 快照與最近取樣', async () => {
  const r = rig(); r.set(mac(5)); await r.tick(2);
  assert.deepEqual(r.acts.map(a => a[0]), ['enter1', 'enter2', 'enter3']); assert.equal(r.w.name, 'crit');
  const up = r.logs.find(l => l.ev === 'up'); assert.equal(up.from, 'ok'); assert.equal(up.to, 'crit'); assert.ok(up.rss.children['llama-server'] === 5900 && up.recent.length >= 1);
  await r.tick(5); assert.equal(r.acts.length, 3, '同級不重複動作');
});
T('控制器：逐級升（注意→警告）只補差的那一級', async () => {
  const r = rig(); r.set(mac(18)); await r.tick(2); assert.deepEqual(r.acts.map(a => a[0]), ['enter1']);
  r.set(mac(10)); await r.tick(2); assert.deepEqual(r.acts.map(a => a[0]), ['enter1', 'enter2']);
});
T('控制器：解除＝撐過 holdMs 後反向 exit（3→2→1），最後回 ok', async () => {
  const r = rig(); r.set(mac(5)); await r.tick(2); r.acts.length = 0; r.set(mac(60));
  await r.tick(14); assert.deepEqual(r.acts, [], '28 秒內不解除'); await r.tick(2); assert.deepEqual(r.acts.map(a => a[0]), ['exit3']);
  await r.tick(15, 2000); await r.tick(1); assert.deepEqual(r.acts.map(a => a[0]), ['exit3', 'exit2']); await r.tick(16); assert.deepEqual(r.acts.map(a => a[0]), ['exit3', 'exit2', 'exit1']); assert.equal(r.w.name, 'ok');
  assert.equal(r.logs.filter(l => l.ev === 'down').length, 3);
});
T('控制器：關掉設定＝所有已啟動的級別反向恢復一次', async () => {
  const r = rig(); r.set(mac(10)); await r.tick(2); r.acts.length = 0; r.off(); await r.tick(1);
  assert.deepEqual(r.acts.map(a => a[0]), ['exit2', 'exit1']); assert.equal(r.w.level, 0); assert.ok(r.logs.some(l => l.ev === 'off')); await r.tick(3); assert.equal(r.acts.length, 2);
});
T('控制器：非 ok 期間每 snapMs 記一次 hold 快照（不是每次取樣）', async () => {
  const r = rig(); r.set(mac(10)); await r.tick(2); const n0 = r.logs.length; await r.tick(10, 2000); const h = r.logs.filter(l => l.ev === 'hold').length; assert.ok(h >= 1 && h <= 3, 'hold 筆數 ' + h); assert.ok(r.logs.length - n0 === h);
});
T('控制器：動作丟例外＝記 action_error、不影響其他級', async () => {
  const r = rig(); let ran = false; const deps = { now: () => 1, sample: () => mac(5), snapshot: () => ({}), log: e => r.logs.push(e), enter: { 1: () => { throw new Error('boom'); }, 2: () => { ran = true; } }, exit: {} };
  const w = M.createMemwd(deps); await w.tick(); await w.tick(); assert.ok(ran); assert.ok(r.logs.some(l => l.ev === 'action_error' && l.lvl === 1));
});
T('取樣器：EDITDESK_FAKE_AVAIL_GB 與 EDITDESK_MEMWD_FAKE 檔（可中途改）', () => {
  const f = path.join(os.tmpdir(), 'memwd_fake_' + process.pid + '.txt'); const env = { EDITDESK_MEMWD_FAKE: f };
  const smp = M.createSampler({ env, mac: true, koffi: { load: () => { throw new Error('no'); } }, execFile: () => {} });
  fs.writeFileSync(f, '0.8'); let s = smp(); assert.equal(s.src, 'fake'); assert.equal(s.availGb, 0.8); assert.equal(M.rawLevel(s), 3);
  fs.writeFileSync(f, '{"gb":12,"pressure":4}'); s = smp(); assert.equal(s.pressure, 4); assert.equal(M.rawLevel(s), 3); fs.rmSync(f);
  const s2 = M.createSampler({ env: { EDITDESK_FAKE_AVAIL_GB: '4' }, mac: true, koffi: { load: () => { throw new Error('no'); } } })(); assert.equal(s2.availGb, 4); assert.equal(s2.src, 'fake');
});
T('取樣器：真的 sysctl（Mac）讀得到％與壓力等級；不 spawn', () => {
  if (process.platform !== 'darwin') return; let koffi; try { koffi = require('../desktop/node_modules/koffi'); } catch (e) { return; }
  const s = M.createSampler({ env: {}, koffi })(); assert.equal(s.src, 'sysctl'); assert.ok(s.freePct > 0 && s.freePct <= 100, 'pct ' + s.freePct); assert.ok([1, 2, 4].includes(s.pressure), 'pressure ' + s.pressure);
});
T('ps／Electron RSS 解析與歸類', () => {
  const ps = M.parsePs(['  100     1  900000 /Applications/Atro.app/Contents/MacOS/Atro', '  101   100  120000 python -X utf8 core/pick_server.py --port 8792', '  102   101   80000 python core/run_pipeline.py --project x',
    '  103   102  500000 ffmpeg -i a.mov', '  104   102 6200000 /opt/homebrew/bin/llama-server -m q.gguf', '  105   100   70000 /Atro Helper --type=renderer', '  200     1  999999 other-app'].join('\n'));
  const c = M.childRss(ps, 100); assert.equal(c['pick_server'], 117.2); assert.equal(c['ffmpeg'], 488.3); assert.ok(c['llama-server'] > 6000); assert.ok(!c['other-app'] && !('other' in c && c.other > 900), '不含別人的行程');
  const e = M.electronRss([{ type: 'Browser', memory: { workingSetSize: 204800 } }, { type: 'Tab', memory: { workingSetSize: 102400 } }, { type: 'GPU', memory: { workingSetSize: 51200 } }]); assert.deepEqual(e, { main: 200, renderer: 100, gpu: 50, other: 0 });
  const w = M.parseWinProcs(JSON.stringify([{ ProcessId: 5, ParentProcessId: 1, WorkingSetSize: 104857600, CommandLine: 'python pick_server.py' }])); assert.equal(w[0].rssKb, 102400); assert.equal(M.labelOf(w[0].cmd), 'pick_server');
});
T('sched.setMem：暫停非 VIEW 的執行中工作、不開新工作；解除後恢復並繼續排隊（idle 計時器不誤放）', async () => {
  let t = 0, id = 0; const timers = new Map(), sigs = [];
  const s = createScheduler({ now: () => t, setTimeout: (f, ms) => { const k = ++id; timers.set(k, { at: t + ms, f }); return k; }, clearTimeout: k => timers.delete(k), signal: (p, sg) => { sigs.push([p, sg]); return true; }, canSignal: true, cfg: () => ({}) });
  const adv = ms => { const end = t + ms; for (;;) { const nx = [...timers.entries()].filter(([, v]) => v.at <= end).sort((a, b) => a[1].at - b[1].at)[0]; if (!nx) break; t = nx[1].at; timers.delete(nx[0]); nx[1].f(); } t = end; };
  let fin; const started = []; const ch = { pid: 77, on() {} };
  s.run({ id: 'proxy', prio: 1, proj: '' }, ctx => { started.push('a'); ctx.attach(ch); return new Promise(r => { fin = r; }); }); await new Promise(r => setImmediate(r)); assert.deepEqual(started, ['a']);
  s.setMem(true); assert.deepEqual(sigs, [[77, 'SIGSTOP']]); s.run({ id: 'b', prio: 1, proj: '' }, () => { started.push('b'); return Promise.resolve(); }); await new Promise(r => setImmediate(r)); assert.deepEqual(started, ['a'], '新工作不開跑');
  s.activity(); adv(5000); assert.equal(sigs.length, 1, '使用者閒置後也不能把記憶體暫停的放掉');
  s.setMem(false); assert.deepEqual(sigs[1], [77, 'SIGCONT']); fin(); await new Promise(r => setImmediate(r)); await new Promise(r => setImmediate(r)); assert.deepEqual(started, ['a', 'b'], '解除後排隊的開跑');
});

(async () => {
  let bad = 0;
  for (const [n, f] of tests) { try { await f(); console.log('ok  ', n); } catch (e) { bad++; console.log('FAIL', n, '\n   ', e && e.stack ? e.stack.split('\n').slice(0, 4).join('\n    ') : e); } }
  console.log(bad ? bad + ' 項失敗' : '全過 ' + tests.length + ' 項'); process.exit(bad ? 1 : 0);
})();
