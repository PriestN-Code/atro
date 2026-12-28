/* test_svc_revive.js —— 77g4：背景服務（core/pick_server.py）中途死掉，下一個按鈕送出時自動重開並重送一次；重開失敗才講白話。
   抽 desktop/main.js 的原始碼跑（不開 Electron），服務是真的 pick_server.py（放在暫存工作區，runner 換成只留記號的小程式）。用法：node tests/test_svc_revive.js（約 5 秒；Mac／Windows 都能跑） */
'use strict';
const assert = require('assert'), fs = require('fs'), os = require('os'), path = require('path'), cp = require('child_process'), net = require('net');
const ROOT = path.join(__dirname, '..'), SRC = fs.readFileSync(path.join(ROOT, 'desktop', 'main.js'), 'utf8'), SETUP = require('../desktop/setup_env');
const PYS = [process.env.EDITDESK_PY, path.join(os.homedir(), 'venvs', 'editdesk', 'bin', 'python'), 'python3', 'python'].filter(Boolean), PY = PYS.find(p => { try { return cp.spawnSync(p, ['-c', 'print(1)'], { windowsHide: true }).status === 0; } catch (e) { return false; } });
const ZH = JSON.parse(fs.readFileSync(path.join(ROOT, 'locales', 'zh-TW.json'), 'utf8')), sleep = ms => new Promise(r => setTimeout(r, ms));
const zone = fs.mkdtempSync(path.join(os.tmpdir(), 'svcrevive_')), mark = path.join(zone, 'ran.txt'); fs.mkdirSync(path.join(zone, 'core'));
fs.copyFileSync(path.join(ROOT, 'core', 'pick_server.py'), path.join(zone, 'core', 'pick_server.py')); fs.writeFileSync(path.join(zone, 'core', 'mark.py'), 'import sys\nopen(sys.argv[1], "a").write("x")\n');
fs.writeFileSync(path.join(zone, 'core', 'bridge_config.json'), JSON.stringify({ port: 8791, runner: ['python', path.join(zone, 'core', 'mark.py'), mark], request_dir: '_bridge' }));
const cut = (a, b) => { const i = SRC.indexOf(a), j = SRC.indexOf(b, i); assert(i >= 0 && j > i, a); return SRC.slice(i, j); }, LOGS = [];
const CODE = ['let asrOk = true; const asrGateRun = async () => asrOk;', 'let PORT = 20000 + process.pid % 20000; const PYTHON = PY0; let quitting = false;', cut('let svcProc = null;', 'const PIDS_F = '), 'const pidsWrite = () => {}, pidsDrop = () => {}, pidsStaleSvc = async () => {};', cut('async function startService() {', '\nfunction py('),
  'return { gate: v => { asrOk = v; }, svc, startService, proc: () => svcProc, gen: () => typeof svcGen === "undefined" ? 0 : svcGen };'].join('\n');
const M = new Function('require', 'process', 'net', 'path', 'spawn', 'SETUP', 'ZONE', 'PY0', 'MAC', 'LOCUI', 'APP_NAME', 'log', 'errNote', CODE)(require, process, net, path, cp.spawn, SETUP, zone, PY, process.platform === 'darwin', { t: (k, p) => { assert(ZH[k], '缺字 ' + k); return ZH[k].replace(/\{(\w+)\}/g, (m, n) => p && p[n] != null ? p[n] : m); } }, 'Atro', (...a) => LOGS.push(a.join(' ')), () => {});
const kill = async () => { const p = M.proc(); p.kill('SIGKILL'); for (let i = 0; i < 50 && p.exitCode == null && p.signalCode == null; i++) await sleep(20); };
const run = () => M.svc('run', { project: 'x', action: 'only', step: 'mp4' }, true), marks = () => { try { return fs.readFileSync(mark, 'utf8').length; } catch (e) { return 0; } }, until = async f => { for (let i = 0; i < 100 && !f(); i++) await sleep(50); return f(); };

(async () => {
  assert(PY, '找不到 python'); let rc = 0;
  try {
    await M.startService(); const p0 = M.proc().pid; assert((await run()).ok); assert(await until(() => marks() === 1));
    await kill(); const r = await run(); assert(r.ok && r.job, '死掉之後按按鈕：要自動重開並送成'); assert.notStrictEqual(M.proc().pid, p0); assert(await until(() => marks() === 2)); await sleep(300); assert.strictEqual(marks(), 2, '只重送一次');
    console.log('ok   死掉後按按鈕：重開、重送一次');
    M.gate(false); assert((await run()).error); assert.strictEqual((await M.svc('run_state', { project: zone })).error, 'not a project', '不是開始跑的要求照舊送'); await sleep(300); assert.strictEqual(marks(), 2, '沒同意下載語音元件＝不送出'); M.gate(true);
    console.log('ok   語音元件還沒裝、先不要：不送出');
    M.proc().kill('SIGKILL'); const g = M.gen(), rs = await Promise.all([run(), run(), M.svc('run_state', { project: zone })]);   /* 剛死、結束事件還沒到；三個同時送 */
    assert(rs[0].ok && rs[1].ok && rs[2].error === 'not a project'); assert.strictEqual(M.gen(), g + 1, '同時失敗的要求共用同一次重開');
    console.log('ok   同時好幾個要求：只重開一次');
    const bad = await M.svc('open', { project: zone }); assert(bad.error && M.gen() === g + 1, '服務自己回的錯誤照舊交回去，不重開');
    await kill(); fs.writeFileSync(path.join(zone, 'core', 'pick_server.py'), 'raise SystemExit(3)\n');
    await assert.rejects(run(), e => /背景服務停掉了/.test(e.message) && !/fetch failed|Python/.test(e.message), '重開不了：白話');
    const n = LOGS.filter(x => /restarting/.test(x)).length; await assert.rejects(M.svc('run_state', { project: zone }), /背景服務停掉了/); assert.strictEqual(LOGS.filter(x => /restarting/.test(x)).length, n, '剛失敗過，背景輪詢不一直重開');
    fs.copyFileSync(path.join(ROOT, 'core', 'pick_server.py'), path.join(zone, 'core', 'pick_server.py')); assert((await run()).ok, '使用者再按一次：照樣再試，這次開得起來');
    console.log('ok   重開不了講白話；輪詢不洗版；再按一次會再試');
    console.log('test_svc_revive OK');
  } catch (e) { rc = 1; console.log('FAIL', e && e.stack || e, '\n' + LOGS.slice(-8).join('\n')); }
  try { M.proc() && M.proc().kill('SIGKILL'); } catch (e) {} fs.rmSync(zone, { recursive: true, force: true }); process.exit(rc);
})();
