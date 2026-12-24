/* aifirst「AI 幫我修」：node tests/test_repair.js
   遮罩（專案路徑、素材檔名、email、家目錄）、診斷資料長度上限、修復工具白名單、RESULT 行解析、Claude 參數只開 MCP 修復工具、
   表單編號（FIX-／-R）、離線字句不算登入過期、MCP 修復模式只列 5 個工具。不連外網、不開 Electron。 */
const assert = require('assert'), fs = require('fs'), os = require('os'), path = require('path'), { spawn } = require('child_process');
const R = require('../desktop/repair.js'), SETUP = require('../desktop/setup_env.js'), ROOT = path.join(__dirname, '..');
const W = n => process.stdout.write('ok  ' + n + '\n');

(async () => {
  /* ---- 遮罩 ---- */
  const home = os.homedir(), proj = path.join('/Volumes/SSD', '小安專訪');
  const m = R.diagMask('讀不到 ' + proj + '/A機/C0001.MP4；寄給 someone@example.com；記錄在 ' + home + '/Library/Logs/x.log；專案「小安」', { projects: [proj], names: ['小安'], home, user: os.userInfo().username });
  assert.ok(!m.includes(proj) && !m.includes('小安') && !m.includes('C0001') && !m.includes('someone@example.com') && !m.includes(home), m);
  assert.ok(m.includes('<project>'), m); W('遮罩：專案路徑、素材檔名、專案名、email、家目錄');

  /* ---- 診斷資料 ---- */
  const big = Array.from({ length: 500 }, (_, i) => 'line ' + i + ' ' + 'x'.repeat(200)).join('\n');
  const d = R.buildDiag({ app: '0.7.0', os: 'macOS 15.3', arch: 'arm64', memGb: 16, freeGb: 80, error: 'E'.repeat(9000), log: big, t: k => k });
  assert.ok(d.length <= R.DIAG_MAX, d.length); assert.ok(d.startsWith('Atro 0.7.0')); assert.ok(d.includes('diag.error'));
  assert.ok(!d.includes('E'.repeat(3001)), '錯誤訊息截在 3000 字');
  W('診斷資料：上限 ' + R.DIAG_MAX + ' 字、錯誤截斷');

  /* ---- 工具白名單 ---- */
  const sess = { diag: 'D', logs: {}, checks: { python: { file: process.execPath, args: ['-e', 'console.log("ok")'] } }, hosts: ['example.invalid'], help: { network: 'N' } };
  assert.strictEqual((await R.runTool(sess, 'repair_diag')).diag, 'D');
  assert.ok(!(await R.runTool(sess, 'repair_check', { component: 'rm -rf /' })).ok);
  assert.ok(!(await R.runTool(sess, 'repair_log', { component: '../../etc/passwd' })).ok);
  assert.ok(!(await R.runTool(sess, 'repair_net', { host: 'evil.com' })).ok);
  assert.ok(!(await R.runTool(sess, 'Bash', { command: 'ls' })).ok);
  assert.ok(!(await R.runTool(null, 'repair_diag')).ok);
  const ck = await R.runTool(sess, 'repair_check', { component: 'python' }); assert.ok(ck.ok, JSON.stringify(ck));
  assert.strictEqual((await R.runTool(sess, 'repair_help', { topic: 'network' })).text, 'N');
  W('修復工具：只跑固定的檢查、主機與記錄白名單、沒有其他工具');

  /* ---- RESULT 行 ---- */
  let s = R.splitResult('這版 mlx 需要 macOS 26。\n\nRESULT: atro_bug — bundled libmlx minos 26 > floor 15');
  assert.deepStrictEqual([s.text, s.result], ['這版 mlx 需要 macOS 26。', 'atro_bug']); assert.ok(s.summary.startsWith('bundled libmlx'));
  s = R.splitResult('沒有結論'); assert.strictEqual(s.result, ''); assert.strictEqual(s.text, '沒有結論');
  W('RESULT 行：拆出結論，給使用者看的文字拿掉這行');

  /* ---- CLI 參數 ---- */
  const a = R.claudeArgs({ mcpFile: '/m.json', sysFile: '/s.txt', resume: 'abc' });
  const ti = a.indexOf('--tools'); assert.ok(ti >= 0 && a[ti + 1] === '', '內建工具全關');
  assert.strictEqual(a[a.indexOf('--allowedTools') + 1], 'mcp__atro_repair'); assert.ok(a.includes('--strict-mcp-config'));
  assert.ok(!a.includes('--dangerously-skip-permissions') && !a.includes('acceptEdits'));
  assert.ok(a.join(' ').includes('--resume abc'));
  const c = R.codexArgs({}).join(' '); assert.ok(c.includes('sandbox_mode="read-only"') && c.includes('--ignore-user-config'));
  assert.ok(R.codexArgs({ resume: 'r1' }).join(' ').startsWith('exec resume r1'));
  W('CLI 參數：Claude 只開 MCP 修復工具；Codex 唯讀沙箱');

  /* ---- 表單編號 ---- */
  const id = R.fixId(new Date(2026, 11, 8, 9, 31, 5)); assert.strictEqual(id, 'FIX-20261208-093105');
  const f1 = R.formRep({ id, diag: 'D', title: 'T' }), f2 = R.formRep({ id, conclusion: 'C', summary: 'S', result: 'fixed' });
  assert.strictEqual(f1.id, id); assert.strictEqual(f2.id, id + '-R'); assert.strictEqual(f2.kind, 'repair_result'); assert.ok(f2.resolved && !f1.resolved);
  W('表單：FIX- 編號，結論同編號加 -R');

  /* ---- 離線不是登入過期 ---- */
  for (const e of ['getaddrinfo ENOTFOUND api.anthropic.com', 'TypeError: fetch failed', 'Unable to connect to API (ConnectionRefused)']) assert.strictEqual(SETUP.authExpired(e), false, e);
  W('離線字句不會被當成登入過期');

  /* ---- MCP 修復模式 ---- */
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'atro-repair-')), sf = path.join(tmp, 'session.json');
  fs.writeFileSync(sf, JSON.stringify(sess));
  const p = spawn(process.execPath, [path.join(ROOT, 'desktop', 'mcp_server.js'), '--repair', sf], { stdio: ['pipe', 'pipe', 'pipe'], env: Object.assign({}, process.env, { ELECTRON_RUN_AS_NODE: '1' }) });
  let buf = ''; const waits = {};
  p.stdout.on('data', x => { buf += x; let i; while ((i = buf.indexOf('\n')) >= 0) { const l = buf.slice(0, i); buf = buf.slice(i + 1); try { const j = JSON.parse(l); if (waits[j.id]) waits[j.id](j); } catch (e) {} } });
  const rpc = (id, method, params) => new Promise((res, rej) => { waits[id] = res; p.stdin.write(JSON.stringify({ jsonrpc: '2.0', id, method, params: params || {} }) + '\n'); setTimeout(() => rej(new Error('timeout ' + method)), 8000); });
  await rpc(1, 'initialize', { protocolVersion: '2024-11-05', capabilities: {}, clientInfo: { name: 't', version: '1' } });
  const tl = await rpc(2, 'tools/list'); const names = tl.result.tools.map(t => t.name).sort();
  assert.deepStrictEqual(names, ['repair_check', 'repair_diag', 'repair_help', 'repair_log', 'repair_net']);
  const call = await rpc(3, 'tools/call', { name: 'repair_diag', arguments: {} }); assert.ok(JSON.stringify(call.result).includes('"D'), JSON.stringify(call.result));
  const bad = await rpc(4, 'tools/call', { name: 'atro_cmd', arguments: { cmd: 'project_open' } }); assert.ok(JSON.stringify(bad).match(/no such tool|error|isError/i), JSON.stringify(bad));
  p.kill(); fs.rmSync(tmp, { recursive: true, force: true });
  W('MCP 修復模式：只列 5 個修復工具、一般 Atro 指令叫不到');

  /* ---- 接線與字串 ---- */
  const zh = JSON.parse(fs.readFileSync(path.join(ROOT, 'locales', 'zh-TW.json'), 'utf8'));
  for (const k of ['repair.fix', 'repair.fixTip', 'repair.askQ', 'repair.copyPrompt', 'comp.title', 'diag.log', 'side.gOffline', 'setup.goEdit']) assert.ok(zh[k], k);
  const yml = fs.readFileSync(path.join(ROOT, 'desktop', 'electron-builder.yml'), 'utf8'); assert.ok(/- repair\.js/.test(yml) && /- repair\.html/.test(yml), '打包清單');
  W('接線：語言檔鍵、打包清單');
  console.log('全部通過');
})().catch(e => { console.error('FAIL', e && e.stack || e); process.exit(1); });
