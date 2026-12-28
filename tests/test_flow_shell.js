/* test_flow_shell.js —— flow77：外殼（desktop/main.js）的流程狀態處理。抽 main.js 的原始碼跑（不開 Electron），行程用真的（node 睡眠行程）。
   用法：node tests/test_flow_shell.js        （約 20 秒；Mac／Windows 都能跑，需要 desktop/node_modules/koffi）
   涵蓋：行程身分（PID＋開始時間，跟 core/run_pipeline.py 的 proc_born 對得上）、鎖檔／步驟的 PID 被別的程式重用、分析中途當掉（工作階段中偵測）、
   停止時不殺到無關的程式、〔繼續〕接回同一個範圍（單一步驟／輸出／背景重算／排隊）、背景重算不砍使用者自己按的流程、流程紀錄檔壞掉。 */
'use strict';
const assert = require('assert'), fs = require('fs'), os = require('os'), path = require('path'), cp = require('child_process');
const ROOT = path.join(__dirname, '..'), SRC = fs.readFileSync(path.join(ROOT, 'desktop', 'main.js'), 'utf8');
const lineOf = key => { const i = SRC.indexOf('\n' + key); assert(i >= 0, '找不到 ' + key); return SRC.slice(i + 1, SRC.indexOf('\n', i + 1)); };
const fnOf = name => {   /* 一行寫完的函式＝取那一行；多行的＝取到下一個頂格的 } */
  let i = SRC.indexOf('\nasync function ' + name + '('); if (i < 0) i = SRC.indexOf('\nfunction ' + name + '('); assert(i >= 0, '找不到函式 ' + name);
  const e1 = SRC.indexOf('\n', i + 1); if (!/^ {2}/.test(SRC.slice(e1 + 1, e1 + 3))) return SRC.slice(i + 1, e1);
  return SRC.slice(i + 1, SRC.indexOf('\n}', e1) + 2);
};
let koffi = null; for (const d of [path.join(ROOT, 'desktop', 'node_modules', 'koffi'), 'koffi']) { try { koffi = require(d); break; } catch (e) {} }
const DEF = { steps: ['setup', 'sync', 'cam_check', 'transcript', 'captions', 'switch', 'apply_cuts'].map(id => ({ id })), groups: [{ id: 'video', steps: ['setup', 'sync', 'cam_check', 'switch', 'apply_cuts'] }] };
const CODE = [
  "const MAC = process.platform === 'darwin', TASKS = new Map(), LOGS = [], CALLS = [], MW = { lv: 0 };",
  'let PROJECT = "";',
  "const LOCUI = { t: k => k }, MW_TX = { refuseRun: 'refuse' }, mwLevel = () => MW.lv, fwd = p => p, samePath = (a, b) => path.resolve(a) === path.resolve(b), log = (...a) => { LOGS.push(a.join(' ')); }, taskPush = () => {}, errNote = () => {};",
  "const taskUpd = (id, p) => { const t = Object.assign(TASKS.get(id) || { id }, p); TASKS.set(id, t); return t; }, flowDef = async () => DEF, svc = async (cmd, a) => { CALLS.push(Object.assign({ cmd }, a)); return { ok: true }; };",
  "const queueStart = async (proj, items) => { CALLS.push({ cmd: 'queue', items }); return { ok: true, items }; };",
  lineOf('function readJson('), lineOf('const pidAlive = '), lineOf('let PROCB = '), fnOf('procBorn'), fnOf('pidOurs'), fnOf('lockAlive'), fnOf('flowAliveNow'), fnOf('flowStateBad'),
  lineOf('function localStamp('), lineOf('const FLOWX = '), lineOf('const FLOW_DONE_ST = '), fnOf('flowIds'), fnOf('flowDoneN'), fnOf('flowWriteState'), fnOf('flowKillVlm'), fnOf('flowStop'), lineOf('const SEAM_STEPS = '), fnOf('seamGate'), fnOf('flowResume'), fnOf('flowCrashCheck'),
  lineOf('const autoStale = '), lineOf('const AUTO_DELAY_MS = '), fnOf('autoStaleKill'), fnOf('autoStaleTick'),
  'return { TASKS, LOGS, CALLS, MW, FLOWX, autoStale, procBorn, pidOurs, pidAlive, lockAlive, flowAliveNow, flowStateBad, flowStop, flowResume, flowCrashCheck, autoStaleKill, autoStaleTick, setProject: p => { PROJECT = p; } };',
].join('\n');
const M = new Function('require', 'process', 'fs', 'path', 'spawnSync', 'spawn', 'DEF', 'Buffer', CODE)(n => n === 'koffi' ? (koffi || (() => { throw new Error('no koffi'); })()) : require(n), process, fs, path, cp.spawnSync, cp.spawn, DEF, Buffer);

const kids = [], dirs = [], sleep = ms => new Promise(r => setTimeout(r, ms));
const sleeper = async () => { const ch = cp.spawn(process.execPath, ['-e', 'setTimeout(()=>{},600000)'], { stdio: 'ignore', windowsHide: true }); kids.push(ch); await sleep(350); return ch; };
const deadPid = async () => { const ch = await sleeper(); ch.kill('SIGKILL'); for (let i = 0; i < 40 && M.pidAlive(ch.pid); i++) await sleep(100); return ch.pid; };
const W = (f, o) => fs.writeFileSync(f, typeof o === 'string' ? o : JSON.stringify(o), 'utf8'), R = f => JSON.parse(fs.readFileSync(f, 'utf8'));
const proj = (state, extra) => {   /* 新的暫存專案：run_state.json＋可選 run.lock／logic.json；任務區、紀錄歸零 */
  const d = fs.mkdtempSync(path.join(os.tmpdir(), 'flowshell_')); dirs.push(d); W(path.join(d, 'run_state.json'), state);
  for (const [k, v] of Object.entries(extra || {})) W(path.join(d, k), v);
  M.setProject(d); M.TASKS.clear(); M.CALLS.length = 0; M.LOGS.length = 0; M.MW.lv = 0; Object.assign(M.FLOWX, { ghost: null, stopAt: 0, crashProj: d }); Object.assign(M.autoStale, { sig: null, t: 0, tried: null, run: null, busy: false, cancelT: 0, died: null, ghostT: 0 });
  return d;
};
const rs = d => R(path.join(d, 'run_state.json')), run = d => Object.entries(rs(d).steps || {}).filter(([, r]) => r && r.state === 'running');
const born = pid => M.procBorn(pid);
const stamp = t => { const d = new Date(t), z = n => String(n).padStart(2, '0'); return d.getFullYear() + '-' + z(d.getMonth() + 1) + '-' + z(d.getDate()) + ' ' + z(d.getHours()) + ':' + z(d.getMinutes()) + ':' + z(d.getSeconds()); };
const tick = async d => { await M.autoStaleTick(); M.autoStale.t = Date.now() - 5000; await M.autoStaleTick(); };   /* 第一次＝記下這次改動、開始計時；把計時撥過去再跑一次＝該不該啟動 */

const T = []; const test = (name, fn) => T.push([name, fn]);

test('行程開始時間：自己、已結束的、跟 run_pipeline.py 算的一致', async () => {
  const b = born(process.pid); assert(b > 0, 'procBorn(自己)=' + b); assert(Math.abs(b - (Date.now() / 1000 - process.uptime())) < 3, '跟啟動時間差太多');
  assert.strictEqual(born(await deadPid()), 0); assert.strictEqual(born(0), 0); assert.strictEqual(born('x'), 0);
  const ch = await sleeper(), py = [process.env.EDITDESK_PY, path.join(os.homedir(), 'venvs', 'editdesk', 'bin', 'python'), 'python3', 'python'].filter(Boolean).find(p => { try { return cp.spawnSync(p, ['-c', 'print(1)'], { windowsHide: true }).status === 0; } catch (e) { return false; } });
  if (!py) { console.log('     （找不到 python，略過跟 run_pipeline.py 的比對）'); return; }
  const out = cp.spawnSync(py, ['-I', '-X', 'utf8', '-c', "import os,sys,time,subprocess\ns=open(sys.argv[1],encoding='utf-8').read()\nns={'os':os,'sys':sys,'time':time,'subprocess':subprocess}\nexec(s[s.index('def proc_born'):s.index('def pid_ours')],ns)\nprint(ns['proc_born'](int(sys.argv[2])))", path.join(ROOT, 'core', 'run_pipeline.py'), String(ch.pid)], { encoding: 'utf8', windowsHide: true });
  const pb = parseFloat(out.stdout); assert(pb > 0, 'python proc_born：' + out.stdout + out.stderr); assert(Math.abs(pb - born(ch.pid)) < 1, 'python ' + pb + ' vs js ' + born(ch.pid));
});

test('PID 被別的程式重用：開始時間對不上＝不是原來那個行程', async () => {
  const ch = await sleeper(), b = born(ch.pid);
  assert.strictEqual(M.pidOurs(ch.pid, b), true); assert.strictEqual(M.pidOurs(ch.pid), true, '沒有記開始時間＝照舊只看活著');
  assert.strictEqual(M.pidOurs(ch.pid, b - 3600), false, '一小時前記的 PID，現在這個是別的行程'); assert.strictEqual(M.pidOurs(await deadPid(), b), false);
  const d = proj({ steps: {} });
  W(path.join(d, 'run.lock'), { pid: ch.pid, started: stamp(Date.now()), born: b }); assert.strictEqual(M.lockAlive(d), true);
  W(path.join(d, 'run.lock'), { pid: ch.pid, started: stamp(Date.now() - 3600e3), born: b - 3600 }); assert.strictEqual(M.lockAlive(d), false, '鎖檔的 PID 被重用');
  W(path.join(d, 'run.lock'), { pid: ch.pid, started: stamp(Date.now() - 3600e3) }); assert.strictEqual(M.lockAlive(d), false, '舊版鎖檔（只有 started）：行程比鎖檔晚開始＝被重用');
  W(path.join(d, 'run.lock'), { pid: ch.pid, started: stamp(Date.now()) }); assert.strictEqual(M.lockAlive(d), true, '舊版鎖檔：行程比鎖檔早開始＝就是它');
  W(path.join(d, 'run.lock'), '{"pid": 12'); assert.strictEqual(M.lockAlive(d), false); fs.rmSync(path.join(d, 'run.lock')); assert.strictEqual(M.lockAlive(d), false);
});

test('分析中途當掉（不是剛開專案）：連續幾次都沒有行程 → 標成中斷、任務區可繼續', async () => {
  const pid = await deadPid(), d = proj({ mode: 'talk', group: 'video', pid, steps: { setup: { state: 'setting' }, sync: { state: 'running', pid, started_at: 1 } } });
  M.TASKS.set('flow', { id: 'flow', kind: 'flow', state: 'running', stepId: 'sync' });
  assert.strictEqual(await M.flowCrashCheck(d, rs(d), run(d), false), false); assert.strictEqual(await M.flowCrashCheck(d, rs(d), run(d), false), false);
  assert.strictEqual(rs(d).steps.sync.state, 'running', '還在數，不能太早認定'); M.FLOWX.ghost.t -= 6000;
  assert.strictEqual(await M.flowCrashCheck(d, rs(d), run(d), false), true);
  const s = rs(d), t = M.TASKS.get('flow'); assert.deepStrictEqual([s.steps.sync.state, s.steps.sync.note, s.cancelled.why, s.cancelled.step, s.cancelled.group, s.pid], ['cancelled', '上次中斷，可繼續', 'crash', 'sync', 'video', undefined]);
  assert.deepStrictEqual([t.state, t.why, t.stepId, t.step, t.steps], ['stopped', 'crash', 'sync', 2, 5]);
  await M.flowResume(); assert.deepStrictEqual([M.CALLS[0].action, M.CALLS[0].step], ['group', 'video']);
});

test('行程還在跑：不會被當成中斷；剛取消背景重算的 15 秒內也不算', async () => {
  const ch = await sleeper(), d = proj({ mode: 'talk', pid: ch.pid, pid_born: born(ch.pid), steps: { sync: { state: 'running', pid: null } } });   /* 步驟的子行程還沒開出來，run_pipeline 活著 */
  for (let i = 0; i < 4; i++) { assert.strictEqual(await M.flowCrashCheck(d, rs(d), run(d), i === 0), false); if (M.FLOWX.ghost) M.FLOWX.ghost.t -= 6000; }
  assert.strictEqual(rs(d).steps.sync.state, 'running'); assert.strictEqual(M.FLOWX.ghost, null);
  const d2 = proj({ mode: 'talk', steps: { sync: { state: 'running', pid: await deadPid() } } }); M.autoStale.cancelT = Date.now() - 3000;
  assert.strictEqual(await M.flowCrashCheck(d2, rs(d2), run(d2), true), false); assert.strictEqual(rs(d2).steps.sync.state, 'running');
});

test('殘留的紀錄，PID 已經是別的程式：算中斷，而且停止時不去殺它', async () => {
  const other = await sleeper(), b = born(other.pid), d = proj({ mode: 'talk', pid: other.pid, pid_born: b - 7200, steps: { sync: { state: 'running', pid: other.pid, pid_born: b - 7200 } } }, { 'run.lock': { pid: other.pid, started: stamp(Date.now() - 7200e3), born: b - 7200 } });
  assert.strictEqual(M.flowAliveNow(d, rs(d)), false); assert.deepStrictEqual(M.autoStaleKill(rs(d), d), []);
  const r = await M.flowStop('cancel'); assert.strictEqual(r.ok, true); await sleep(400); assert.strictEqual(M.pidAlive(other.pid), true, '無關的程式被殺掉了');
  assert.strictEqual(rs(d).steps.sync.state, 'cancelled');
  const d2 = proj({ mode: 'talk', pid: other.pid, pid_born: b - 7200, steps: { sync: { state: 'running', pid: other.pid, pid_born: b - 7200 } } });
  assert.strictEqual(await M.flowCrashCheck(d2, rs(d2), run(d2), true), true); assert.strictEqual(rs(d2).cancelled.why, 'crash'); assert.strictEqual(M.pidAlive(other.pid), true);
});

test('停止：步驟的子行程還沒開出來時，也停得到 run_pipeline（鎖檔記的）', async () => {
  const rp = await sleeper(), d = proj({ mode: 'talk', group: 'video', steps: { sync: { state: 'running', pid: null } } }, { 'run.lock': { pid: rp.pid, started: stamp(Date.now()), born: born(rp.pid) } });
  const r = await M.flowStop('cancel'); assert.strictEqual(r.ok, true); for (let i = 0; i < 30 && M.pidAlive(rp.pid); i++) await sleep(100);
  assert.strictEqual(M.pidAlive(rp.pid), false, 'run_pipeline 沒被停掉（之後會繼續把步驟跑完）'); assert.strictEqual(rs(d).steps.sync.state, 'cancelled'); assert.strictEqual(rs(d).cancelled.group, 'video');
});

test('〔繼續〕接回同一個範圍：單一步驟、輸出（含等降噪）、整條流程', async () => {
  let ch = await sleeper(), d = proj({ mode: 'talk', group: null, only: 'sync', auto: null, pid: ch.pid, pid_born: born(ch.pid), steps: { setup: { state: 'setting' }, sync: { state: 'running', pid: ch.pid, pid_born: born(ch.pid) } } });
  await M.flowStop('pause'); let c = rs(d).cancelled; assert.deepStrictEqual([c.why, c.step, c.only, c.auto, rs(d).only, rs(d).pid], ['pause', 'sync', 'sync', undefined, undefined, undefined]);
  await M.flowResume(); assert.deepStrictEqual([M.CALLS[0].action, M.CALLS[0].step, M.CALLS[0].wait_dn], ['only', 'sync', undefined], '停的是單一步驟，繼續不能變成全部執行');
  ch = await sleeper(); d = proj({ mode: 'talk', only: 'mp4', wait_dn: true, pid: ch.pid, pid_born: born(ch.pid), steps: { sync: { state: 'done' }, mp4: { state: 'running', pid: ch.pid, pid_born: born(ch.pid) } } });
  await M.flowStop('cancel'); c = rs(d).cancelled; assert.deepStrictEqual([c.only, c.wait_dn], ['mp4', true]);
  await M.flowResume(); assert.deepStrictEqual([M.CALLS[0].action, M.CALLS[0].step, M.CALLS[0].wait_dn], ['only', 'mp4', true], '輸出 MP4 停掉後按繼續要再輸出');
  ch = await sleeper(); d = proj({ mode: 'talk', only: null, auto: null, pid: ch.pid, pid_born: born(ch.pid), steps: { sync: { state: 'running', pid: ch.pid, pid_born: born(ch.pid) } } });
  await M.flowStop('cancel'); await M.flowResume(); assert.deepStrictEqual([M.CALLS[0].action, M.CALLS[0].step], ['start', null]);
  const pid = await deadPid(); d = proj({ mode: 'talk', only: 'project', pid, steps: { project: { state: 'running', pid } } });   /* 輸出途中當掉 */
  assert.strictEqual(await M.flowCrashCheck(d, rs(d), run(d), true), true); assert.strictEqual(rs(d).cancelled.only, 'project'); await M.flowResume(); assert.deepStrictEqual([M.CALLS[0].action, M.CALLS[0].step], ['only', 'project']);
});

test('背景重算被停／中斷：步驟標回「做過、等重算」，繼續＝再重算；不會無聲無息、也不會無限重試', async () => {
  const ch = await sleeper(), st = pid => ({ mode: 'talk', group: null, only: null, auto: true, pid, pid_born: born(pid) || undefined, steps: { sync: { state: 'running', pid, pid_born: born(pid) || undefined }, switch: { state: 'done' } } });
  let d = proj(st(ch.pid), { 'logic.json': { stale_from: 'sync' } });
  await M.flowStop('pause'); let s = rs(d); assert.deepStrictEqual([s.steps.sync.state, s.steps.sync.note, s.cancelled.auto, s.cancelled.why, s.auto], ['done', '已取消，等重新計算', true, 'pause', undefined]);
  assert.strictEqual(M.TASKS.get('flow').state, 'stopped'); await M.flowResume(); assert.deepStrictEqual([M.CALLS[0].action, M.CALLS[0].step], ['auto_stale', null]);
  W(path.join(d, 'logic.json'), {}); M.CALLS.length = 0; await M.flowResume(); assert.deepStrictEqual([M.CALLS[0].action, M.CALLS[0].step], ['only', 'sync'], '標記已經不在：只補那一步');
  const pid = await deadPid(); d = proj(st(pid), { 'logic.json': { stale_from: 'sync' } }); M.TASKS.set('flow', { id: 'flow', kind: 'flow', state: 'running', auto: true });
  M.autoStale.tried = d + '|sync|' + fs.statSync(path.join(d, 'logic.json')).mtimeMs;
  assert.strictEqual(await M.flowCrashCheck(d, rs(d), run(d), true), true); s = rs(d);
  assert.deepStrictEqual([s.steps.sync.state, s.steps.sync.note, s.cancelled, M.TASKS.has('flow'), M.autoStale.tried], ['done', '已取消，等重新計算', undefined, false, null], '第一次：自己再算一次，不列出來');
  W(path.join(d, 'run_state.json'), st(pid)); assert.strictEqual(await M.flowCrashCheck(d, rs(d), run(d), true), true); s = rs(d);
  assert.deepStrictEqual([s.steps.sync.state, s.cancelled.why, s.cancelled.auto, M.TASKS.get('flow').state, M.TASKS.get('flow').why], ['done', 'crash', true, 'stopped', 'crash'], '又斷一次：列出來問');
});

test('排隊執行在兩步之間斷掉：不當成做完，列成中斷、繼續＝同一份排隊', async () => {
  const pid = await deadPid(), d = proj({ mode: 'talk', group: 'queue', pid, queue: { items: ['align', 'camswitch'], steps: ['setup', 'sync', 'cam_check', 'switch', 'apply_cuts'], state: 'running', started: 'x' }, steps: { setup: { state: 'setting' }, sync: { state: 'done' } } });
  assert.strictEqual(await M.flowCrashCheck(d, rs(d), run(d), false), true, '還在數的時候要擋住「完成」'); assert.strictEqual(rs(d).queue.state, 'running'); M.FLOWX.ghost.n = 2; M.FLOWX.ghost.t -= 6000;
  assert.strictEqual(await M.flowCrashCheck(d, rs(d), run(d), false), true); const s = rs(d);
  assert.deepStrictEqual([s.queue.state, s.queue.step, s.cancelled.why, s.cancelled.group, s.cancelled.step, M.TASKS.get('flow').state], ['cancelled', 'cam_check', 'crash', 'queue', 'cam_check', 'stopped']);
  await M.flowResume(); assert.deepStrictEqual(M.CALLS[0], { cmd: 'queue', items: ['align', 'camswitch'] });
});

test('開專案時：上次取消／暫停的紀錄照舊列出來；關掉過的不再問', async () => {
  let d = proj({ mode: 'talk', steps: { sync: { state: 'cancelled' } }, cancelled: { why: 'pause', step: 'sync', group: 'video' } });
  assert.strictEqual(await M.flowCrashCheck(d, rs(d), run(d), true), true); assert.deepStrictEqual([M.TASKS.get('flow').state, M.TASKS.get('flow').why, M.TASKS.get('flow').group], ['stopped', 'pause', 'video']);
  d = proj({ mode: 'talk', steps: { sync: { state: 'cancelled' } }, cancelled: { why: 'pause', step: 'sync', dismissed: true } });
  assert.strictEqual(await M.flowCrashCheck(d, rs(d), run(d), true), false); assert.strictEqual(M.TASKS.has('flow'), false);
  d = proj({ mode: 'talk', steps: { sync: { state: 'cancelled' } }, cancelled: { why: 'pause', step: 'sync' } });
  assert.strictEqual(await M.flowCrashCheck(d, rs(d), run(d), false), false, '不是第一次輪詢就不再列');
  M.TASKS.set('flow', { id: 'flow', kind: 'flow', state: 'queued', resumeAt: Date.now() - 300 });   /* 剛按了〔繼續〕，run_pipeline 還沒啟動 */
  assert.strictEqual(await M.flowCrashCheck(d, rs(d), run(d), true), false); assert.strictEqual(M.TASKS.get('flow').state, 'queued', '剛按繼續又被翻回已停止');
});

test('背景重算：不砍使用者自己按的流程；只剩紀錄的中斷步驟不會讓它永遠不啟動；記憶體危急不啟動', async () => {
  const ch = await sleeper(), b = born(ch.pid), lg = { stale_from: 'sync', params: { a: 1 } };
  let d = proj({ mode: 'talk', group: 'video', only: null, auto: null, pid: ch.pid, pid_born: b, steps: { sync: { state: 'running', pid: ch.pid, pid_born: b }, switch: { state: 'done' } } }, { 'logic.json': lg, 'project.json': { mode: '訪談長片' } });
  M.autoStale.run = { proj: d, sf: 'sync', sig: 'old' }; M.autoStale.sig = 'old';   /* 上一次背景重算失敗後留下的紀錄 */
  await M.autoStaleTick(); await sleep(400); assert.strictEqual(M.pidAlive(ch.pid), true, '使用者按的「對齊＋切機位」被當成背景重算砍掉了'); assert.strictEqual(M.CALLS.length, 0);
  d = proj({ mode: 'talk', group: null, only: null, auto: true, pid: ch.pid, pid_born: b, steps: { sync: { state: 'running', pid: ch.pid, pid_born: b }, switch: { state: 'done' } } }, { 'logic.json': lg, 'project.json': { mode: '訪談長片' } });
  M.autoStale.run = { proj: d, sf: 'sync', sig: 'old' }; M.autoStale.sig = 'old';
  await M.autoStaleTick(); for (let i = 0; i < 30 && M.pidAlive(ch.pid); i++) await sleep(100); assert.strictEqual(M.pidAlive(ch.pid), false, '設定又改了：正在跑的背景重算要取消');
  d = proj({ mode: 'talk', auto: true, steps: { sync: { state: 'running', pid: null }, switch: { state: 'done' } } }, { 'logic.json': lg, 'project.json': { mode: '訪談長片' } });
  await tick(d); assert.deepStrictEqual(M.CALLS.map(c => c.action), ['auto_stale'], '還沒記到 PID 就中斷的背景重算：要能再啟動');
  d = proj({ mode: 'talk', auto: null, steps: { sync: { state: 'running', pid: null }, switch: { state: 'done' } } }, { 'logic.json': lg, 'project.json': { mode: '訪談長片' } });
  await tick(d); assert.strictEqual(M.CALLS.length, 0, '使用者流程的中斷：先等任務區標成中斷'); M.autoStale.ghostT = Date.now() - 21000; M.autoStale.t = Date.now() - 5000; await M.autoStaleTick();
  assert.deepStrictEqual(M.CALLS.map(c => c.action), ['auto_stale'], '等超過 20 秒就不再擋');
  d = proj({ mode: 'talk', steps: { sync: { state: 'done' }, switch: { state: 'done' } } }, { 'logic.json': lg, 'project.json': { mode: '訪談長片' } }); M.MW.lv = 3;
  await tick(d); assert.strictEqual(M.CALLS.length, 0, '記憶體危急時不啟動'); M.MW.lv = 0; M.autoStale.t = Date.now() - 5000; await M.autoStaleTick(); assert.deepStrictEqual(M.CALLS.map(c => c.action), ['auto_stale']);
  const other = await sleeper(); d = proj({ mode: 'talk', steps: { sync: { state: 'done' } } }, { 'logic.json': lg, 'project.json': { mode: '訪談長片' }, 'run.lock': { pid: other.pid, started: stamp(Date.now() - 7200e3), born: born(other.pid) - 7200 } });
  await tick(d); assert.deepStrictEqual(M.CALLS.map(c => c.action), ['auto_stale'], '殘留的鎖檔（PID 被重用）不能讓背景重算永遠等下去');
});

test('流程紀錄檔壞掉認得出來（讀不到、不存在不算）', async () => {
  const d = proj('{"mode": "talk", "steps": {"sy'); assert.strictEqual(M.flowStateBad(d), true);
  for (const [txt, bad] of [['', true], ['[]', true], ['"x"', true], ['null', true], ['{}', false], ['{"steps":{}}', false]]) { W(path.join(d, 'run_state.json'), txt); assert.strictEqual(M.flowStateBad(d), bad, JSON.stringify(txt)); }
  fs.rmSync(path.join(d, 'run_state.json')); assert.strictEqual(M.flowStateBad(d), false);
});

(async () => {
  let bad = 0;
  if (!koffi) { console.log('FAIL 找不到 koffi（desktop/node_modules）：行程身分查不了'); bad++; }
  for (const [name, fn] of T) { try { await fn(); console.log('ok  ', name); } catch (e) { bad++; console.log('FAIL', name, '\n     ' + String(e && e.message || e).split('\n').slice(0, 6).join('\n     ')); } }
  for (const ch of kids) { try { ch.kill('SIGKILL'); } catch (e) {} } for (const d of dirs) { try { fs.rmSync(d, { recursive: true, force: true }); } catch (e) {} }
  console.log(bad ? bad + ' 項失敗' : '全過 ' + T.length + ' 項'); process.exit(bad ? 1 : 0);
})();
