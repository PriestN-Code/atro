/* perf77：續錄檔代理排在主檔代理後面（desktop/main.js 的 PXQ 佇列）。抽出 main.js 那一段，用假的子程序跑。
   node tests/test_perf77_queue.js */
const fs = require('fs'), os = require('os'), path = require('path'), vm = require('vm'), assert = require('assert'), { EventEmitter } = require('events');
const src = fs.readFileSync(path.join(__dirname, '..', 'desktop', 'main.js'), 'utf8');
const cut = (a, b) => { const i = src.indexOf(a), j = src.indexOf(b, i); assert(i >= 0 && j > i, '找不到 ' + a); return src.slice(i, j); };
const code = cut('const PXQ = {', 'const bgPxOn') + cut('const PX_VER = ', 'async function pxRecut(');
const wait = ms => new Promise(r => setTimeout(r, ms));

async function run({ more = [], cameras, px0 = null, exit = {} }) {
  const proj = fs.mkdtempSync(path.join(os.tmpdir(), 'perf77q_')); fs.mkdirSync(path.join(proj, 'proxy'));
  const pj = path.join(proj, 'proxy', 'proxies.json'), W = (f, o) => fs.writeFileSync(f, JSON.stringify(o));
  W(path.join(proj, 'project.json'), { media: { dir: 'x' }, podcast: { wide: { camera: 'A1' }, speakers: [{ camera: 'B1' }], cameras } }); if (px0) W(pj, px0);
  const ran = [], sent = [];
  const spawn = (_, args) => {
    const kind = args.includes('--more') ? 'more' : 'main', ch = new EventEmitter(); ch.stdout = new EventEmitter(); ch.stderr = new EventEmitter(); ch.pid = 1; ran.push(kind);
    setTimeout(() => { ch.stdout.emit('data', Buffer.from('代理檔 960×540，1 支\n進度 50%\n')); const rc = exit[kind] || 0;
      if (!rc) { const ver = Number(src.length && ctx.PX_VER_); if (kind === 'main') W(pj, { spec: ver, cams: [] }); else W(pj, { spec: ver, cams: [], more }); }
      ch.emit('close', rc); }, 5); return ch;
  };
  const ctx = { fs, path, process: { env: {}, kill() {} }, Buffer, setTimeout, clearTimeout, console, PROJECT: proj, LAYOUT: 'talk', ZONE: path.join(__dirname, '..'), PYTHON: 'python', MAC: false, S: {}, DECODE_MAX: 2, SCHED_SPEC: {}, SCHED_P: {}, TASKS: new Map(), PX_TX: { fail: 'x' },
    readJson: f => { try { return JSON.parse(fs.readFileSync(f, 'utf8')); } catch (e) { return null; } }, log() {}, pxOff: () => false, bgPxOn: () => false, pxSettle: async () => {}, afterFrame: f => setTimeout(f, 0), fwd: x => x, svc: async () => ({ steps: {} }),
    taskPush() {}, taskUpd() {}, pxSend: x => sent.push(x), pxRecut() {}, spawnSync() {}, spawn, SCHED: { cancel() {}, cont() {}, state: () => ({ queued: [] }), run: (o, f) => Promise.resolve(f({ attach() {} })) } };
  vm.createContext(ctx); vm.runInContext(code + '\nthis.PX_VER_ = PX_VER; this.pxKick = pxKick;', ctx);
  ctx.pxKick(proj, 'talk'); await wait(900); const first = ran.slice(); ctx.pxKick(proj, 'talk'); await wait(500);   /* 第二次＝重新載入預覽頁 */
  fs.rmSync(proj, { recursive: true, force: true }); return { first, all: ran, sent, ver: ctx.PX_VER_ };
}

(async () => {
  const M = [{ file: 'A2', of: 'A1', role: 'more', offset_s: -8 }], row = [{ source: 'A2', proxy: 'proxy/a2.mp4' }];
  let r = await run({ cameras: M, more: row });
  assert.deepStrictEqual(r.first, ['main', 'more'], '主檔做完接著做續錄檔'); assert.deepStrictEqual(r.all, ['main', 'more'], '都有了＝不重做');
  assert(r.sent.some(x => x.done && x.more), '做完要通知頁面換上續錄檔代理');
  r = await run({ cameras: M, more: [{ source: 'A2', proxy: null, error: 'x' }], px0: { spec: r.ver, cams: [] } });
  assert.deepStrictEqual(r.all, ['more'], '主檔已有的舊專案只補續錄檔；做不出來的不重排');
  r = await run({ cameras: [{ file: 'A2', of: 'A1', role: 'more', offset_s: null }] });
  assert.deepStrictEqual(r.all, ['main'], '還沒對上位置／沒有續錄檔＝不排');
  r = await run({ cameras: M, exit: { more: 1 } });
  assert.deepStrictEqual(r.all, ['main', 'more'], '第二階段失敗＝這次開著期間不一直重排'); assert(r.sent.some(x => x.error), '失敗要顯示');
  assert(/x\.redo \|\| x\.more\)\) boot\(true\)/.test(fs.readFileSync(path.join(__dirname, '..', 'desktop', 'preview.html'), 'utf8')), '預覽頁收到 more 要重載');
  assert(src.includes("talk: /^talk/.test(MW.pxResume)"), '記憶體不足停掉後，續錄檔也要能接著做');
  console.log('OK');
})().catch(e => { console.error(e); process.exit(1); });
