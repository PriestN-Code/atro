// 驗證 desktop/main.js 的打包版工作區升級（W8／盤點 2.4，gotchas 2026-11-04「安裝版 core 沒升級」）。
// node tests/test_ws_upgrade.js
// 從 main.js 取出 wsSig＋ensureWorkspace（不啟動 Electron），在暫存資料夾模擬 resources/workspace → HOME/workspace：
//   1. 第一次安裝：複製 core、寫 version.json（含 version、sig）
//   2. 同版本、內容沒變：不覆蓋（使用者在 HOME/workspace 的改動保留）
//   3. 同版本號但 core 改了（重打包／測試版）：覆蓋 ← 以前只看版本號，這裡不會升級
//   4. 版本號變了：覆蓋；tools.json 與 projects 一律保留
const fs = require('fs'), path = require('path'), os = require('os'), assert = require('assert');
const src = fs.readFileSync(path.join(__dirname, '..', 'desktop', 'main.js'), 'utf8');
const grab = name => { const i = src.indexOf('function ' + name + '('); assert(i >= 0, name); let d = 0, j = src.indexOf('{', i); for (; j < src.length; j++) { if (src[j] === '{') d++; else if (src[j] === '}' && --d === 0) break; } return src.slice(i, j + 1); };
const T = fs.mkdtempSync(path.join(os.tmpdir(), 'w8_ws_'));
const RES = path.join(T, 'res'), HOME = path.join(T, 'home'), W = path.join(RES, 'workspace');
const ctx = { app: { isPackaged: true, getVersion: () => ctx.ver }, ver: '1.0.0', S: {}, DEV: false, HOME, log: () => {} };
const readJson = f => { try { return JSON.parse(fs.readFileSync(f, 'utf8')); } catch (e) { return null; } };
const run = new Function('require', 'fs', 'path', 'process', 'app', 'S', 'DEV', 'HOME', 'log', 'readJson', 'HM', grab('wsSig') + '\n' + grab('ensureWorkspace') + '\nreturn ensureWorkspace();');
const go = () => run(require, fs, path, { env: {}, resourcesPath: RES }, ctx.app, ctx.S, ctx.DEV, HOME, ctx.log, readJson, require('../desktop/home_migrate'));
const put = (f, s) => { fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, s); };
let pass = 0;
const ok = (c, m) => { assert(c, m); pass++; console.log('PASS ' + m); };
try {
  put(path.join(W, 'core', 'a.py'), 'v1'); put(path.join(W, 'tools.json'), '{}'); put(path.join(W, 'version.json'), '{"version":"0.0.1","built":"2026-11-01"}');
  const dst = go();
  ok(fs.readFileSync(path.join(dst, 'core', 'a.py'), 'utf8') === 'v1', '第一次安裝複製 core');
  const vj = readJson(path.join(dst, 'version.json'));
  ok(vj.version === '1.0.0' && /^[0-9a-f]{16}$/.test(vj.sig), 'version.json 自動寫入 App 版本＋內容指紋（不看 build/version.json 的手填版本）');
  put(path.join(dst, 'core', 'a.py'), 'user'); put(path.join(dst, 'tools.json'), '{"mine":1}'); put(path.join(dst, 'projects', 'p', 'project.json'), '{}');
  go();
  ok(fs.readFileSync(path.join(dst, 'core', 'a.py'), 'utf8') === 'user', '同版本、內容沒變：不覆蓋');
  put(path.join(W, 'core', 'a.py'), 'v2'); put(path.join(W, 'core', '__pycache__', 'x.pyc'), 'junk');
  go();
  ok(fs.readFileSync(path.join(dst, 'core', 'a.py'), 'utf8') === 'v2', '同版本號但 core 內容變了：覆蓋（升級生效）');
  const s2 = readJson(path.join(dst, 'version.json')).sig;
  put(path.join(W, 'core', '__pycache__', 'x.pyc'), 'junk2');
  go();
  ok(readJson(path.join(dst, 'version.json')).sig === s2, '__pycache__ 不算進指紋');
  ctx.ver = '1.0.1'; put(path.join(dst, 'core', 'a.py'), 'user2');
  go();
  ok(fs.readFileSync(path.join(dst, 'core', 'a.py'), 'utf8') === 'v2' && readJson(path.join(dst, 'version.json')).version === '1.0.1', '版本號變了：覆蓋');
  ok(readJson(path.join(dst, 'tools.json')).mine === 1 && fs.existsSync(path.join(dst, 'projects', 'p', 'project.json')), 'tools.json 與 projects 保留');
  console.log('全部通過 %d 項', pass);
} finally { fs.rmSync(T, { recursive: true, force: true }); }
