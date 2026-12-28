/* test_win_notify.js —— Windows 系統通知與開始功能表捷徑。
   Electron 45.5.0 在 Windows 只要問 Notification.isSupported() 就會檢查捷徑，代號或 CLSID 不符就改寫（windows_toast_activator.cc 的 EnsureShortcut）：
   打包版要設跟安裝程式一樣的代號、固定的 CLSID；從原始碼跑不能設（會建一個指到 electron.exe 的捷徑，還把已安裝 Atro 的通知登錄改成 electron.exe）；測試模式完全不碰 Notification。用法：node tests/test_win_notify.js */
const assert = require('assert'), fs = require('fs'), P = require('path');
const rd = f => fs.readFileSync(P.join(__dirname, '..', f), 'utf8'), src = rd('desktop/main.js');
let bad = 0; const T = (n, f) => { try { f(); console.log('ok  ', n); } catch (e) { bad++; console.log('FAIL', n, e.message); } };
const line = src.split('\n').find(l => l.includes('setAppUserModelId(')) || '';
const boot = (plat, packed = true) => { const c = []; new Function('process', 'app', line)({ platform: plat }, { isPackaged: packed, setAppUserModelId: x => c.push(['id', x]), setToastActivatorCLSID: x => c.push(['clsid', x]) }); return c; };
T('Windows 打包版：代號跟安裝程式寫進捷徑的 appId 相同，CLSID 固定且格式正確', () => {
  const c = Object.fromEntries(boot('win32')); assert.strictEqual(c.id, /^appId: (\S+)/m.exec(rd('desktop/electron-builder.yml'))[1]);
  assert(/^\{[0-9A-F]{8}(-[0-9A-F]{4}){3}-[0-9A-F]{12}\}$/.test(c.clsid || ''), c.clsid); assert.deepStrictEqual(boot('win32'), boot('win32')); });
T('Mac 不呼叫', () => { assert(line); assert.deepStrictEqual(boot('darwin'), []); });
T('從原始碼跑（沒打包）不設代號和 CLSID', () => { assert(line); assert.deepStrictEqual(boot('win32', false), []); });
T('在 App 準備好、第一次用到通知之前就設好', () => { const i = src.indexOf('setAppUserModelId('); assert(i > 0 && i < src.indexOf('app.requestSingleInstanceLock()') && i < src.indexOf('app.whenReady()')); });
T('只有 sysToast 一處碰 Notification', () => { const n = src.split('\n').filter(l => /\bNotification\b/.test(l.replace(/\/\*.*?\*\/|\/\/.*$/g, ''))); assert.strictEqual(n.length, 1, n.length + ' 處'); assert(n[0].startsWith('function sysToast('), n[0].slice(0, 60)); });
const fn = src.split('\n').find(l => l.startsWith('function sysToast(')) || 'function sysToast() {}';
const run = (errT, testM) => { const c = []; class N { constructor(o) { c.push(['new', o.title, o.body]); } show() { c.push(['show']); } static isSupported() { c.push(['ask']); return true; } }
  new Function('ERR_TEST', 'TEST_MODE', 'require', fn + '\nsysToast("標題", "內文");')(errT, testM, () => ({ Notification: N })); return c; };
T('平常：照樣跳通知', () => assert.deepStrictEqual(run(false, false), [['ask'], ['new', '標題', '內文'], ['show']]));
T('測試模式：連 isSupported 都不問', () => { assert(/ERR_TEST/.test(fn)); assert.deepStrictEqual(run(true, false), []); assert.deepStrictEqual(run(false, true), []); });
T('頁面的 notify 和排隊做完的通知都走 sysToast', () => { const l = src.split('\n').find(x => x.includes("if (cmd === 'notify')")); assert(l && l.includes('sysToast(')); const i = src.indexOf('function sysNotify('); assert(src.slice(i, src.indexOf('\n}\n', i)).includes('sysToast(title, body)')); });
console.log(bad ? bad + ' 項沒過' : '全部通過'); process.exit(bad ? 1 : 0);
