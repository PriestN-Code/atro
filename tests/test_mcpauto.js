/* mcpauto：desktop/mcp_reg.js（登記／重複／他人同名／移除／TOML 保留其他內容／啟動檔）。全部在暫存資料夾，不碰真的 ~/.claude.json、~/.codex。跑法：node tests/test_mcpauto.js */
'use strict';
const fs = require('fs'), path = require('path'), os = require('os'), { spawnSync } = require('child_process');
const R = require('../desktop/mcp_reg');
let n = 0, bad = 0;
const ok = (c, m) => { n++; if (!c) { bad++; console.log('✗ ' + m); } };
const root = fs.mkdtempSync(path.join(os.tmpdir(), 'mcpauto-'));
let seq = 0;
function fx(claudeText, codexText) {
  const u = path.join(root, 'u' + (++seq)), appHome = path.join(u, 'Library', 'Application Support', "Atro 測試's");
  fs.mkdirSync(path.join(u, '.codex'), { recursive: true }); fs.mkdirSync(appHome, { recursive: true });
  const c = path.join(u, '.claude.json'), x = path.join(u, '.codex', 'config.toml');
  if (claudeText != null) fs.writeFileSync(c, claudeText, { mode: 0o600 }); if (codexText != null) fs.writeFileSync(x, codexText);
  const L = R.launcherPath(appHome, 'darwin');
  return { u, c, x, appHome, L, run: (on, extra) => R.sync(Object.assign({ on, userHome: u, env: {}, appHome, platform: 'darwin', present: {} }, extra)), cj: () => JSON.parse(fs.readFileSync(c, 'utf8')), ct: () => fs.readFileSync(x, 'utf8'),
    backups: () => { try { return fs.readdirSync(path.join(appHome, 'mcp', 'backup')); } catch (e) { return []; } } };
}
const CJ = JSON.stringify({ numStartups: 3, mcpServers: { premiere: { command: 'p', args: ['a'] } }, projects: { '/x': { mcpServers: {} } } }, null, 2);
const TOML = ['# my codex', 'model = "gpt"  # keep', '', '[mcp_servers.other]', 'command = "o"', 'args = [', '  "[mcp_servers.atro]",', ']', '', 'notes = """', '[mcp_servers.atro]', '"""', '', '# about profiles', '[profiles.a]', 'model = "x"', ''].join('\n');

{ // 登記、重複不動、移除
  const f = fx(CJ, TOML);
  let r = f.run(); ok(r.claude.st === 'none' && r.codex.st === 'none', '只看不寫'); ok(fs.readFileSync(f.c, 'utf8') === CJ && f.ct() === TOML, '只看不改檔');
  r = f.run(true); ok(r.claude.st === 'registered' && r.codex.st === 'registered' && r.claude.changed, '登記');
  const j = f.cj(); ok(j.mcpServers.atro.command === f.L && j.mcpServers.atro.type === 'stdio', 'claude 指向啟動檔');
  ok(j.mcpServers.premiere.command === 'p' && j.numStartups === 3 && j.projects['/x'], 'claude 其他設定保留');
  ok(process.platform === 'win32' || (fs.statSync(f.c).mode & 0o777) === 0o600, 'claude 檔案權限不變');
  ok(f.ct().startsWith(TOML) && f.ct().includes('\n[mcp_servers.atro]\ncommand = ' + JSON.stringify(f.L) + '\n'), 'toml 原內容一字不動、只在檔尾加');
  ok(f.backups().length === 2 && f.backups().some(b => b.startsWith('claude.json.')) && f.backups().some(b => b.startsWith('config.toml.')), '寫入前備份兩份');
  ok(fs.readFileSync(path.join(f.appHome, 'mcp', 'backup', f.backups().find(b => b.startsWith('config'))), 'utf8') === TOML, '備份是原內容');
  const a = fs.readFileSync(f.c, 'utf8'), b = f.ct(); r = f.run(true); ok(!r.claude.changed && !r.codex.changed && fs.readFileSync(f.c, 'utf8') === a && f.ct() === b && f.backups().length === 2, '重複登記不動');
  r = f.run(false); ok(r.claude.st === 'none' && r.codex.st === 'none', '移除'); ok(!f.cj().mcpServers.atro && f.cj().mcpServers.premiere, 'claude 只移除 atro'); ok(f.ct() === TOML, 'toml 移除後跟原本一樣');
  for (let i = 0; i < 9; i++) f.run(i % 2 === 0); ok(f.backups().filter(x => x.startsWith('config')).length === 5, '備份每個檔最多 5 份');
}
{ // 別人的同名項：不覆蓋、不移除
  const cj = JSON.stringify({ mcpServers: { atro: { command: 'node', args: ['/me/atro/desktop/mcp_server.js'] } } }), t = '[mcp_servers.atro]\ncommand = "node"\nargs = ["/me/mcp_server.js"]\n';
  const f = fx(cj, t); for (const on of [true, false]) { const r = f.run(on); ok(r.claude.st === 'other' && r.codex.st === 'other', '他人同名 ' + on); ok(fs.readFileSync(f.c, 'utf8') === cj && f.ct() === t, '他人同名不動 ' + on); }
  ok(!f.backups().length, '沒寫就不備份');
}
for (const t of ['mcp_servers = { other = { command = "o" } }\n', '[mcp_servers]\natro = { command = "mine" }\n', 'mcp_servers.atro.command = "mine"\n']) {
  const f = fx(null, t); const r = f.run(true); ok(r.codex.st === 'other' && f.ct() === t, '別種寫法的 atro 不再加一段：' + t.trim());
}
{ // 舊 App 資料夾留下的啟動檔（已不存在）＝更新；子段一起移除；下一段的註解留著
  const stale = '/gone/剪輯指令台/mcp/atro-mcp';
  const f = fx(JSON.stringify({ mcpServers: { atro: { command: stale } } }), '[mcp_servers.atro]\ncommand = "' + stale + '"\n\n[mcp_servers.atro.env]\nA = "1"\n\n# keep\n[z]\nk = 1\n');
  let r = f.run(true); ok(r.claude.changed && f.cj().mcpServers.atro.command === f.L, 'claude 舊啟動檔更新'); ok(r.codex.changed && f.ct().includes(JSON.stringify(f.L)) && !f.ct().includes(stale) && f.ct().includes('# keep\n[z]\nk = 1'), 'codex 舊啟動檔更新');
  f.run(false); ok(!f.ct().includes('atro]') && f.ct().includes('# keep\n[z]'), 'codex 移除乾淨');
}
{ // 讀不懂就不動
  const f = fx('{ broken', 'x = """\nnever closed\n'); const r = f.run(true); ok(r.claude.st === 'invalid' && r.codex.st === 'invalid', '讀不懂');
  ok(fs.readFileSync(f.c, 'utf8') === '{ broken' && f.ct() === 'x = """\nnever closed\n', '讀不懂不動');
}
{ // 沒裝＝不建檔；裝了但沒設定檔＝建
  const u = path.join(root, 'empty'), appHome = path.join(u, 'app'); fs.mkdirSync(appHome, { recursive: true });
  let r = R.sync({ on: true, userHome: u, env: {}, appHome, platform: 'darwin', present: {} }); ok(r.claude.st === 'absent' && r.codex.st === 'absent' && !fs.existsSync(path.join(u, '.claude.json')) && !fs.existsSync(path.join(u, '.codex')), '沒裝不建檔');
  r = R.sync({ on: true, userHome: u, env: {}, appHome, platform: 'darwin', present: { claude: true, codex: true } }); ok(r.claude.st === 'registered' && r.codex.st === 'registered', '裝了沒設定檔＝建');
  ok(fs.readFileSync(path.join(u, '.codex', 'config.toml'), 'utf8').startsWith('[mcp_servers.atro]'), '新檔開頭沒有空行');
}
{ // CRLF、CLAUDE_CONFIG_DIR／CODEX_HOME、symlink
  const f = fx(null, 'a = 1\r\n'); f.run(true); ok(f.ct().includes('a = 1\r\n\r\n[mcp_servers.atro]\r\ncommand = ') && !/[^\r]\n/.test(f.ct()), 'CRLF 保留'); f.run(false); ok(f.ct() === 'a = 1\r\n', 'CRLF 移除還原');
  const P = R.paths({ userHome: '/u', env: { CLAUDE_CONFIG_DIR: '/c', CODEX_HOME: '/x' } }); ok(P.claude === path.join('/c', '.claude.json') && P.codex === path.join('/x', 'config.toml'), '環境變數指定位置');
  const g = fx(null, null), real = path.join(g.u, 'dot.json'); fs.writeFileSync(real, '{}\n'); fs.symlinkSync(real, g.c); g.run(true); ok(fs.lstatSync(g.c).isSymbolicLink() && JSON.parse(fs.readFileSync(real, 'utf8')).mcpServers.atro, 'symlink 寫進本尊');
}
{ // Windows 寫法
  const f = fx('{}', ''); f.run(true, { platform: 'win32' }); const e = f.cj().mcpServers.atro; ok(e.command === 'cmd' && e.args[0] === '/c' && /atro-mcp\.cmd$/.test(e.args[1]), 'win claude'); ok(/command = "cmd"\nargs = \["\/c", /.test(f.ct()), 'win codex');
  ok(!f.run(true, { platform: 'win32' }).codex.changed, 'win 重複不動');
  const s = R.launcherText({ platform: 'win32', appHome: 'C:\\a%b', exe: 'C:\\Atro.exe', script: 'C:\\r\\app.asar\\mcp_server.js' }); ok(s.includes('C:\\a%%b') && s.includes('ELECTRON_RUN_AS_NODE=1') && s.includes('%*'), 'win 啟動檔');
}
(async () => {
  if (process.platform !== 'win32') {   // 啟動檔實跑（用 node 當 EXE；路徑含空白、中文、單引號）；App 搬家＝重寫
    const f = fx(null, null), script = path.join(__dirname, '..', 'desktop', 'mcp_server.js');
    const L = R.writeLauncher({ appHome: f.appHome, exe: process.execPath, script, appBundle: '/Applications/Atro.app', platform: 'darwin' });
    let c = await R.check(L, 'darwin'); ok(c.ok, '啟動檔自我檢查 ' + c.error);
    const p = spawnSync(L, [], { input: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'initialize', params: {} }) + '\n' + JSON.stringify({ jsonrpc: '2.0', id: 2, method: 'tools/list' }) + '\n', encoding: 'utf8', timeout: 20000 });
    const out = String(p.stdout).trim().split('\n').map(x => JSON.parse(x)); ok(out.length === 2 && out[0].result.serverInfo.name === 'atro' && out[1].result.tools.length === 6, '啟動檔 initialize＋tools/list');
    R.writeLauncher({ appHome: f.appHome, exe: '/gone/Atro', script, platform: 'darwin' }); c = await R.check(L, 'darwin'); ok(!c.ok && /moved or removed/.test(c.error), '程式不見＝連不上');
  }
  const py = [path.join(os.homedir(), 'venvs', 'editdesk', 'bin', 'python'), 'python3'].find(x => spawnSync(x, ['-c', 'import tomllib']).status === 0);
  if (py) { const f = fx(null, TOML.replace('notes = """\n[mcp_servers.atro]\n"""\n', 'notes = """\n[x]\n"""\n')); f.run(true); const p = spawnSync(py, ['-c', 'import tomllib,sys,json;print(json.dumps(tomllib.load(open(sys.argv[1],"rb"))))', f.x], { encoding: 'utf8' }); ok(p.status === 0 && JSON.parse(p.stdout).mcp_servers.atro.command === f.L, 'tomllib 讀得懂 ' + p.stderr); }
  else console.log('（沒有 tomllib，略過 TOML 驗證）');
  fs.rmSync(root, { recursive: true, force: true });
  console.log((bad ? '✗ ' : '✓ ') + 'mcpauto ' + (n - bad) + '/' + n); process.exit(bad ? 1 : 0);
})();
