/* test_reeldata_proj.js —— nx-79：短片專案 A 還在讀時就換到 B，B 不能拿到 A 的素材與故事
   ① main.js reelData：同專案共用、不同專案各讀各的、讀完已換專案＝stale、舊的結束不清掉新的狀態
   ② main.js reelEdit：帶專案的設定寫進那個專案，不是目前開著的
   ③ reel/shell.js：讀資料、存故事、改設定都帶專案；load() 收到別的專案就丟掉（畫面、故事、未存標記不動）
   抽原始碼跑（不開 Electron）。用法：node tests/test_reeldata_proj.js；REELDATA_ROOT=<別份程式> 可拿舊程式跑（該紅） */
'use strict';
const assert = require('assert'), fs = require('fs'), os = require('os'), path = require('path'), ROOT = process.env.REELDATA_ROOT || path.join(__dirname, '..'), rd = f => fs.readFileSync(path.join(ROOT, f), 'utf8');
const MAIN = rd('desktop/main.js'), SHELL = rd('desktop/reel/shell.js');
const cut = (s, a, b) => { const i = s.indexOf(a); assert(i >= 0, '找不到 ' + a); const j = s.indexOf(b, i); assert(j > i, '找不到 ' + b); return s.slice(i, j); };
const wait = ms => new Promise(r => setTimeout(r, ms)), T = fs.mkdtempSync(path.join(os.tmpdir(), 'reeldata-')), A = path.join(T, 'A'), B = path.join(T, 'B');
const until = async f => { for (let i = 0; i < 300 && !f(); i++) await wait(20); assert(f(), '等太久'); };
/* 假的 reel_data.py：記下開始，等 <專案>/go 出現才回自己的專案名（順序由測試控制，不靠時間） */
fs.mkdirSync(path.join(T, 'core')); for (const p of [A, B]) { fs.mkdirSync(p); fs.writeFileSync(path.join(p, 'project.json'), '{}'); }
fs.writeFileSync(path.join(T, 'core', 'reel_data.js'), `const fs=require('fs'),p=process.argv[process.argv.indexOf('--project')+1];fs.appendFileSync(p+'/runs','x');const t=setInterval(()=>{if(fs.existsSync(p+'/go')){clearInterval(t);console.log(JSON.stringify({proj:p,media:[{rel:require('path').basename(p)+'.mp4'}],story:[]}))}},10);`);
const runs = p => { try { return fs.readFileSync(path.join(p, 'runs'), 'utf8').length; } catch (e) { return 0; } }, go = p => fs.writeFileSync(path.join(p, 'go'), ''), reset = () => { for (const p of [A, B]) for (const f of ['go', 'runs']) fs.rmSync(path.join(p, f), { force: true }); };
const same = (a, b) => String(a) === String(b), edits = [];
const src = cut(MAIN, 'let reelDataJob = null', 'let reelSaveQ').replace("['-I', '-X', 'utf8', path.join(ZONE, 'core', 'reel_data.py'),", "[path.join(ZONE, 'core', 'reel_data.js'),") + '\nlet reelSaveQ = Promise.resolve();\n' + cut(MAIN, 'function reelEdit(a) {', '\n}\n') + '\n}\n';
const M = new Function('require', 'path', 'fs', 'os', 'spawn', 'process', 'LOCUI', 'SCHED', 'log', 'readJson', 'MAC', 'ZONE', 'PYTHON', 'samePath', 'isRecentProj', 'pyJson',
  'let PROJECT = "";' + src + '\nreturn { reelData, reelEdit, open: p => { PROJECT = p; }, st: () => ({ job: reelDataJob, ch: reelDataCh }) };')(require, path, fs, os, require('child_process').spawn, process, { t: k => k }, { cont() {} }, () => {}, () => null, process.platform !== 'win32', T, process.execPath, same, p => [A, B].includes(p),
  async (s, args, proj) => { edits.push([path.basename(proj), JSON.parse(fs.readFileSync(args[1], 'utf8'))]); return { ok: true }; });
const names = j => (j.media || []).map(m => m.rel);
const tests = {
  async '同一個專案同時要兩次＝共用同一次'() { M.open(A); const a = M.reelData({}), b = M.reelData({}); go(A); assert.deepStrictEqual([names(await a), names(await b)], [['A.mp4'], ['A.mp4']]); assert.strictEqual(runs(A), 1); assert.deepStrictEqual(M.st(), { job: null, ch: null }); },
  async 'A 還在讀就換到 B：B 拿到自己的，A 的丟掉'() { M.open(A); const a = M.reelData({}); await until(() => runs(A)); M.open(B); const b = M.reelData({}); go(A); go(B); assert.deepStrictEqual(names(await b), ['B.mp4']); const r = await a; assert.strictEqual(r.stale, true); assert.deepStrictEqual(names(r), []); },
  async '舊的先結束：不清掉新的，之後再要仍共用新的那次'() { M.open(A); const a = M.reelData({}); await until(() => runs(A)); M.open(B); const b = M.reelData({}); await until(() => runs(B)); const ch = M.st().ch; go(A); await a; assert.strictEqual(M.st().ch, ch); assert(M.st().job); const b2 = M.reelData({}); go(B); assert.deepStrictEqual([names(await b), names(await b2)], [['B.mp4'], ['B.mp4']]); assert.strictEqual(runs(B), 1); assert.deepStrictEqual(M.st(), { job: null, ch: null }); },
  async 'A→B→A：A 只讀一次、資料是 A'() { M.open(A); const a = M.reelData({}); await until(() => runs(A)); M.open(B); const b = M.reelData({}); M.open(A); const a2 = M.reelData({}); go(A); go(B); assert.deepStrictEqual([names(await a), names(await a2)], [['A.mp4'], ['A.mp4']]); assert.strictEqual((await b).stale, true); assert.strictEqual(runs(A), 1); },
  async '頁面帶的專案不是目前開著的＝不給資料、不開行程'() { M.open(B); go(B); assert.strictEqual((await M.reelData({ project: A })).stale, true); assert.strictEqual(runs(A) + runs(B), 0); assert.deepStrictEqual(names(await M.reelData({ project: B })), ['B.mp4']); },
  async '帶專案的設定寫進那個專案'() { M.open(B); edits.length = 0; await M.reelEdit({ op: 'settings', settings: { x: 1 }, project: A }); assert.deepStrictEqual(edits, [['A', { op: 'settings', settings: { x: 1 } }]]); },
  async '短片頁：讀資料、存故事、改設定、其他模組都帶專案'() {
    assert(!/window\.APP\.call\('reel_(data|edit)'/.test(SHELL), '短片頁還有直接叫 reel_data／reel_edit、沒帶專案的地方');
    const c = [], store = { data: { proj: A } }, P = new Function('store', 'window', cut(SHELL, '  const pcall =', '\n') + '\n' + cut(SHELL, '  const otherProj =', '\n') + '\nconst o = {' + cut(SHELL, '    call: (cmd, args) =>', '\n') + '};return { pcall, otherProj, call: o.call };')(store, { APP: { call: async (k, a) => { c.push([k, a]); } } });
    await P.pcall('reel_edit', { op: 'settings' }); await P.call('reel_edit', { op: 'detect' }); await P.call('reel_data'); await P.call('mpv', { cmd: [] }); await P.pcall('reel_edit', { op: 'x', project: B });
    assert.deepStrictEqual(c, [['reel_edit', { project: A, op: 'settings' }], ['reel_edit', { project: A, op: 'detect' }], ['reel_data', { project: A }], ['mpv', { cmd: [] }], ['reel_edit', { project: B, op: 'x' }]]);
    assert.deepStrictEqual([{ stale: true }, { proj: B }, { proj: A }, { error: 'x' }, null].map(P.otherProj), [true, true, false, false, false]); store.data = null; assert.strictEqual(P.otherProj({ proj: B }), false); },
  async 'load() 收到別的專案：畫面、故事、未存標記都不動；第一次載入＝稍後再讀'() {
    const body = cut(SHELL, '  async function load(reload, o) {', '\n    const prevSel = store.sel;') + '\n    used.push(j.proj); store.data = j; }';
    const run = async (data, replies, dirty) => { const used = [], bad = [], SAVE = { seq: 0, dirty, busy: false }, store = { data, story: ['原本'] }; let n = 0; const nop = () => {}, el = { firstChild: {} };
      const load = new Function('store', 'SAVE', 'pcall', 'otherProj', 'used', 'window', 'overlaySpan', 'overlay', 'setSave', 'flushSave', 'LC', '$', 'tx', 'setDrawer', 'loadErrInfo', 'musicArr', 'voiceArr', 'cardArr', 'layDoc', 'let loadSeq = 0;' + body + '\nreturn load;')(store, SAVE, async () => replies[Math.min(n++, replies.length - 1)], new Function('store', cut(SHELL, '  const otherProj =', '\n') + 'return otherProj;')(store), used,
        { APP: { call: nop }, TLSHARED: { colorParamsLoad: async () => {}, capStylesLoad: async () => {}, fontsLoad: async () => {} } }, nop, k => { if (k === 'error') bad.push(k); }, nop, async () => null, { t: k => k }, () => el, nop, nop, () => ({}), nop, nop, nop, nop);
      await load(true); await wait(700); return { used, bad, n, store, SAVE }; };
    const d = { proj: A }, x = await run(d, [{ proj: B, story: ['別的'] }], true); assert.strictEqual(x.store.data, d); assert.deepStrictEqual([x.used, x.bad, x.store.story, x.SAVE.dirty], [[], [], ['原本'], true]);
    const y = await run(null, [{ error: 'e', stale: true }, { proj: B }], false); assert.deepStrictEqual([y.used, y.bad, y.n], [[B], [], 2]);
    const z = await run(d, [{ proj: A }], false); assert.deepStrictEqual(z.used, [A]); },
};
(async () => {
  let bad = 0; const only = process.argv[2];
  for (const [k, f] of Object.entries(tests)) { if (only && !k.includes(only)) continue; reset(); try { await Promise.race([f(), wait(15000).then(() => { throw new Error('逾時'); })]); console.log('✓ ' + k); } catch (e) { bad++; console.log('✗ ' + k + '\n    ' + String(e && e.message || e).split('\n').slice(0, 3).join(' | ')); } go(A); go(B); await wait(80); }
  await wait(100); fs.rmSync(T, { recursive: true, force: true }); console.log(bad ? '✗ ' + bad + ' 項沒過' : '✓ 全過'); process.exit(bad ? 1 : 0);
})();
