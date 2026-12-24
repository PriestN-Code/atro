'use strict';
/* wininst（2026-12-23）：Windows 安裝／首次啟動／環境差異的防護。執行：node tests/test_wininst.js
   ① 升級後覆蓋工作區：檔案被暫時佔用會重試、失敗有原因代碼、version.json 最後才寫（中途失敗下次重做）、使用者的 tools.json 不動
   ② 背景服務：行程還活著就多等、行程死了立刻回報
   ③ 有工作在跑時擋住系統睡眠、做完放行
   ④ 結束 App 時暫停所有模型下載
   ⑤ main.js 的接線：啟動失敗且還沒開到專案＝說明後結束（不留沒有視窗的行程）；專案固定位置寫不進去＝這次改放工作區 */
const assert = require('assert'), fs = require('fs'), os = require('os'), path = require('path');
const HM = require('../desktop/home_migrate'), S = require('../desktop/setup_env'), MDL = require('../desktop/modeldl');
const T = fs.mkdtempSync(path.join(os.tmpdir(), 'wininst-'));
const w = (p, t) => { fs.mkdirSync(path.dirname(p), { recursive: true }); fs.writeFileSync(p, t); };
const rd = p => fs.readFileSync(p, 'utf8');
let n = 0; const ok = (c, m) => { assert.ok(c, m); n++; };

(async () => {
  /* ---------- ① installWorkspace ---------- */
  /* 使用者名稱含中文的路徑：App 實際用的是 Electron 內建的 Node（實測 24.22.3 正常）；有些版本的系統 node 在 Windows 上 fs.cpSync 遇到非 ASCII 路徑會整個當掉（0xC0000409），那種環境改用英數路徑跑 */
  const cjkOk = process.platform !== 'win32' || !!process.versions.electron || process.env.WININST_CJK === '1';
  const src = path.join(T, 'res', 'workspace'), dst = path.join(T, cjkOk ? '使用者 王小明' : 'user', 'Atro', 'workspace');
  for (const f of ['core/a.py', 'core/sub/b.py', 'modules/m.py', 'knowledge/rules.md', 'runtime/pylib/x.py', 'locales/zh-TW.json', 'brand.json', 'README.md', 'tools.json']) w(path.join(src, f), 'new:' + f);
  w(path.join(dst, 'core', 'old_only.py'), 'old'); w(path.join(dst, 'core', 'a.py'), 'old'); w(path.join(dst, 'tools.json'), 'USER TOOLS'); w(path.join(dst, 'projects', 'P1', 'project.json'), '{}');
  w(path.join(dst, 'version.json'), JSON.stringify({ version: '0.7.0-68', sig: 'old' }));
  const opt = { src, dst, dirs: ['core', 'modules', 'knowledge', 'runtime', 'locales', 'nope'], files: ['brand.json', 'README.md'], version: { version: '0.7.0-77', sig: 'new' } };
  HM.installWorkspace(opt);
  ok(rd(path.join(dst, 'core', 'a.py')) === 'new:core/a.py' && rd(path.join(dst, 'core', 'sub', 'b.py')) === 'new:core/sub/b.py', '新檔蓋過去');
  ok(!fs.existsSync(path.join(dst, 'core', 'old_only.py')), '舊版多出來的檔清掉');
  ok(rd(path.join(dst, 'tools.json')) === 'USER TOOLS' && fs.existsSync(path.join(dst, 'projects', 'P1', 'project.json')), '使用者的 tools.json 與專案不動');
  ok(JSON.parse(rd(path.join(dst, 'version.json'))).version === '0.7.0-77' && fs.existsSync(path.join(dst, '_bridge')), '版本寫入、_bridge 建好');
  /* ---------- ①b tools.json 舊預設 large-v3 → turbo（只改沒被動過的） ---------- */
  { const W0 = { python: '@app/venv/Scripts/python.exe', model: 'large-v3', dll_dir: '', default_engine: 'whisper' }, tj = path.join(dst, 'tools.json');
    const go = (win, top) => { w(tj, JSON.stringify(Object.assign({ _comment: '註', profiles: { windows: { ffmpeg: 'ffmpeg', whisper: win }, mac: { whisper: { model: 'large-v3', engine: 'mlx' } } } }, top || {}))); w(path.join(dst, 'tools.local.json'), '{"whisper":{"model":"large-v3"}}'); HM.installWorkspace(opt); return JSON.parse(rd(tj)); };
    let j = go(W0); ok(j.profiles.windows.whisper.model === 'large-v3-turbo' && j._whisper_migrated === true && j._comment === '註' && j.profiles.windows.ffmpeg === 'ffmpeg', '出貨原樣的舊預設：改成 turbo，其他欄位不動');
    ok(j.profiles.mac.whisper.model === 'large-v3' && rd(path.join(dst, 'tools.local.json')) === '{"whisper":{"model":"large-v3"}}', 'Mac 段與 tools.local.json 不動');
    j.profiles.windows.whisper.model = 'large-v3'; w(tj, JSON.stringify(j)); HM.installWorkspace(opt); ok(JSON.parse(rd(tj)).profiles.windows.whisper.model === 'large-v3', '改過一次之後使用者自己填回 large-v3：不再改');
    ok(go(Object.assign({}, W0, { model: 'medium' })).profiles.windows.whisper.model === 'medium', '使用者選別的模型：不動');
    for (const x of [{ dll_dir: 'S:/cuda' }, { python: 'C:/py/python.exe' }, { default_engine: 'breeze' }, { compute: 'int8' }]) ok(go(Object.assign({}, W0, x)).profiles.windows.whisper.model === 'large-v3', '那一段被使用者改過：不動 ' + JSON.stringify(x));
    w(tj, '{壞掉'); HM.installWorkspace(opt); ok(rd(tj) === '{壞掉', '讀不懂的 tools.json：原樣留著、不影響啟動');
    ok(JSON.parse(rd(path.join(__dirname, '..', 'tools.json')))._whisper_migrated === true, '新出貨的 tools.json 有記號：新使用者自己改成 large-v3，下次升級不會被改回'); }
  { const d2 = path.join(T, 'fresh', 'workspace'); HM.installWorkspace(Object.assign({}, opt, { dst: d2 })); ok(rd(path.join(d2, 'tools.json')) === 'new:tools.json' && fs.existsSync(path.join(d2, 'projects')), '全新安裝：tools.json 複製、projects 建好'); }

  /* 檔案被暫時佔用：前 3 次刪 core 丟 EBUSY／ENOTEMPTY／EPERM，第 4 次成功 */
  const flaky = (codes, o) => { let k = 0; const slept = []; const f = Object.assign({}, fs, { rmSync: (p, x) => { if (path.basename(p) === 'core' && k < codes.length) throw Object.assign(new Error('locked ' + codes[k]), { code: codes[k++] }); return fs.rmSync(p, x); } }); return Object.assign({ fs: f, sleep: ms => slept.push(ms), slept, tries: () => k }, o); };
  w(path.join(dst, 'version.json'), JSON.stringify({ version: '0.7.0-68', sig: 'old' })); w(path.join(dst, 'core', 'old_only.py'), 'old');
  let fk = flaky(['EBUSY', 'ENOTEMPTY', 'EPERM']);
  HM.installWorkspace(Object.assign({}, opt, { fs: fk.fs, sleep: fk.sleep }));
  ok(fk.tries() === 3 && fk.slept.length === 3 && fk.slept[0] < fk.slept[2], '被佔用：重試 3 次、等待時間遞增');
  ok(!fs.existsSync(path.join(dst, 'core', 'old_only.py')) && JSON.parse(rd(path.join(dst, 'version.json'))).version === '0.7.0-77', '重試後完成');

  /* 一直被佔用：丟 WS_BUSY；version.json 維持舊的（下次啟動會重做） */
  w(path.join(dst, 'version.json'), JSON.stringify({ version: '0.7.0-68', sig: 'old' }));
  fk = flaky(new Array(50).fill('EBUSY'));
  let err = null; try { HM.installWorkspace(Object.assign({}, opt, { fs: fk.fs, sleep: fk.sleep, tries: 4 })); } catch (e) { err = e; }
  ok(err && err.code === 'WS_BUSY' && err.cause && err.cause.code === 'EBUSY' && fk.tries() === 5, '一直被佔用：丟 WS_BUSY（試 1＋4 次）');
  ok(JSON.parse(rd(path.join(dst, 'version.json'))).version === '0.7.0-68', '失敗時 version.json 不變＝下次啟動重做');

  /* 磁碟滿：複製到一半丟 ENOSPC → WS_FULL，version.json 不變 */
  const full = Object.assign({}, fs, { cpSync: (a, b, x) => { if (path.basename(a) === 'modules') throw Object.assign(new Error('no space'), { code: 'ENOSPC' }); return fs.cpSync(a, b, x); } });
  err = null; try { HM.installWorkspace(Object.assign({}, opt, { fs: full })); } catch (e) { err = e; }
  ok(err && err.code === 'WS_FULL' && JSON.parse(rd(path.join(dst, 'version.json'))).version === '0.7.0-68', '磁碟滿：WS_FULL、版本不變');
  ok(HM.fsWhy({ code: 'EACCES' }) === 'WS_BUSY' && HM.fsWhy({ code: 'EIO' }) === 'WS_FAIL' && HM.fsWhy(null) === 'WS_FAIL', '錯誤分類');
  /* 不能重試的錯誤不重試 */
  fk = flaky(['EIO']); err = null; try { HM.installWorkspace(Object.assign({}, opt, { fs: fk.fs, sleep: fk.sleep })); } catch (e) { err = e; }
  ok(err && err.code === 'WS_FAIL' && fk.slept.length === 0, '其他錯誤：不重試、WS_FAIL');

  /* ---------- ② waitService ---------- */
  const clock = () => { let t = 0; return { now: () => t, sleep: async ms => { t += ms; } }; };
  let c = clock(), pings = 0;
  ok(await S.waitService({ ping: async () => ++pings >= 3, alive: () => true, now: c.now, sleep: c.sleep }) === 'up' && pings === 3, '服務第 3 次回應＝up');
  c = clock(); pings = 0;   /* 啟動要 40 秒（防毒掃描）：以前 10 秒就放棄 */
  ok(await S.waitService({ ping: async () => { pings++; return c.now() >= 40000; }, alive: () => true, now: c.now, sleep: c.sleep }) === 'up' && c.now() >= 40000, '慢啟動 40 秒：繼續等到 up');
  c = clock(); pings = 0;
  ok(await S.waitService({ ping: async () => { pings++; throw new Error('ECONNREFUSED'); }, alive: () => pings < 5, now: c.now, sleep: c.sleep }) === 'dead' && c.now() === 1000, '行程死了：立刻回 dead（不等滿）');
  c = clock(); const waits = [];
  ok(await S.waitService({ ping: async () => false, alive: () => true, now: c.now, sleep: c.sleep, maxMs: 5000, onWait: ms => waits.push(ms) }) === 'slow' && c.now() === 5000 && waits.length > 10, '一直沒回應但行程還在：到上限回 slow');

  /* ---------- ③ 擋睡眠 ---------- */
  ok(S.wantAwake([{ state: 'done' }, { state: 'running' }]) && !S.wantAwake([{ state: 'done' }, { state: 'stopped' }, { state: 'notice' }, { state: 'error' }, { state: 'need_user' }, { state: 'queued' }]) && !S.wantAwake([]) && !S.wantAwake(null), '只有 running 才算有工作');
  ok(S.wantAwake(new Map([['a', { state: 'running' }]]).values()), '可以直接餵 Map.values()');
  const calls = [], blocker = { start: k => { calls.push('start:' + k); return 7; }, stop: id => calls.push('stop:' + id) };
  const A = new S.Awake(() => blocker);
  ok(A.sync(true) === true && A.sync(true) === true && A.sync(false) === false && A.sync(false) === false && A.sync(true) === true, '開關狀態');
  assert.deepStrictEqual(calls, ['start:prevent-app-suspension', 'stop:7', 'start:prevent-app-suspension']); n++;   /* 重複呼叫不重複擋；螢幕可以關（不是 prevent-display-sleep） */
  ok(new S.Awake(() => { throw new Error('no electron'); }).sync(true) === false && new S.Awake(null).sync(true) === false, '拿不到 powerSaveBlocker 不丟錯');

  /* ---------- ④ 結束時暫停下載 ---------- */
  const st = []; const jobs = new Map([['a', { stop: r => st.push(['a', r]) }], ['b', { stop: () => { throw new Error('x'); } }], ['c', { stop: r => st.push(['c', r]) }], ['d', null]]);
  ok(MDL.stopAll(jobs.values()) === 2 && MDL.stopAll(null) === 0, 'stopAll 回暫停了幾個、壞的不擋別的');
  assert.deepStrictEqual(st, [['a', false], ['c', false]]); n++;   /* false＝暫停（留 .part），不是取消 */

  /* ---------- ⑤ main.js 接線 ---------- */
  const M = rd(path.join(__dirname, '..', 'desktop', 'main.js'));
  const seg = (a, len) => { const i = M.indexOf(a); assert.ok(i >= 0, '找不到 ' + a); return M.slice(i, i + (len || 900)); };
  ok(/startFailText\(e\)[\s\S]{0,200}if \(!PROJECT\) \{[\s\S]{0,160}quitApp\('startup-failed'\)/.test(seg("log('startup failed'", 700)), '啟動失敗且沒開到專案＝結束 App');
  ok(/HM\.installWorkspace\(/.test(seg('function ensureWorkspace()', 2200)) && !/fs\.rmSync\(path\.join\(dst, d\)/.test(seg('function ensureWorkspace()', 2200)), '工作區覆蓋走 installWorkspace');
  ok(/try \{ fs\.mkdirSync\(path\.join\(HOME, 'logs'\)[^\n]*catch \(e\) \{ HOME_ERR = e; \}/.test(M) && /if \(HOME_ERR\) throw[^\n]*HOME_FAIL/.test(M), 'App 資料夾建不了：不在最上層丟例外');
  ok(/SETUP\.waitService\(/.test(seg('async function startService()', 2600)) && !/for \(let i = 0; i < 50; i\+\+\)/.test(seg('async function startService()', 2600)), '服務啟動用 waitService');
  ok(/MDL\.stopAll\(MJOBS\.values\(\)\)/.test(seg("app.on('before-quit', e => { if (quitting) {", 2000)), '結束 App 時暫停下載');
  /* ⑥ 測試模式絕不跑真的安裝器（2026-12-23 在 Windows 跑排隊測試真的裝了 Codex、改到使用者 PATH） */
  { const p = seg('function ptyStart(cwd, o)', 9000), iBlock = p.indexOf("(mode === 'login' || mode === 'install') && TEST_BLOCK_CLI && !CLI_TEST_WRAP) { [file, args] = TEST_NOOP()"), iSpawn = p.indexOf('ptyLib.spawn('), iSet = p.indexOf('CLI_INSTALL[cli]()');
    ok(iSet > 0 && iBlock > iSet && iSpawn > iBlock, '安裝／登入指令在啟動前被換成假的');
    const noop = new Function('MAC', 'return (' + (/const TEST_NOOP = (.*);\n/.exec(M) || [])[1] + ')()'); ok(!/irm|curl|install/.test(JSON.stringify([noop(true), noop(false)])), '假指令不碰網路');
    ok(/TEST_BLOCK_CLI && !CLI_TEST_WRAP && p\.steps\.some\(s => s\.item === 'ai'\)/.test(seg('async function setupRun(', 3500)), '安裝精靈也擋');
    ok(/TEST_BLOCK_CLI && !CLI_TEST_WRAP && !whichCli\('codex'\) && !whichCli\('claude'\)\) return/.test(seg('async function sideCliTest(', 3000)), '介面測試沒有假安裝器＝略過安裝那段');
    ok((M.match(/CLI_INSTALL\[/g) || []).length === 1, '安裝指令只有 ptyStart 一個出口'); }
  ok(/function taskPush\(\) \{ awakeSync\(\);/.test(M) && /new SETUP\.Awake\(/.test(M), '任務狀態變動時同步擋睡眠');
  ok(/projDirGuard\(\); setTimeout\(setupFirstRun/.test(M) && /process\.env\.EDITDESK_PROJECTS = fb/.test(seg('function projDirGuard()', 900)) && /dirWritable\(d, 1\)/.test(seg('function projDirGuard()', 900)), '專案固定位置寫不進去＝這次改放工作區');
  for (const k of ['wsBusy', 'wsFull', 'wsFail', 'homeFail', 'svcDead', 'svcSlow', 'closing']) for (const L of ['zh-TW', 'en', 'ja']) ok(JSON.parse(rd(path.join(__dirname, '..', 'locales', L + '.json')))['main.start.' + k], L + ' 有 main.start.' + k);
  for (const L of ['zh-TW', 'en', 'ja']) ok(/\{dir\}[\s\S]*\{fb\}/.test(JSON.parse(rd(path.join(__dirname, '..', 'locales', L + '.json')))['proj.noFixedBoot'] || ''), L + ' 有 proj.noFixedBoot');

  fs.rmSync(T, { recursive: true, force: true });
  console.log('test_wininst.js OK ' + n + ' checks');
})().catch(e => { try { fs.rmSync(T, { recursive: true, force: true }); } catch (x) {} console.error('✗ ' + (e && e.stack || e)); process.exit(1); });
