/* rename14 測試：App 資料夾「剪輯指令台」→ Atro 自動搬移（desktop/home_migrate.js）。
   用暫存資料夾，不碰真實 %APPDATA%／~/Library。執行：node desktop/hometest.js */
'use strict';
const fs = require('fs'), os = require('os'), path = require('path'), M = require('./home_migrate'), S = require('./setup_env');
let fail = 0; const ok = (c, m) => { if (!c) { fail++; console.log('✗ ' + m); } else console.log('✓ ' + m); };
const mk = () => fs.mkdtempSync(path.join(os.tmpdir(), 'rn14-'));
const w = (p, t) => { fs.mkdirSync(path.dirname(p), { recursive: true }); fs.writeFileSync(p, t); };
const rd = p => fs.readFileSync(p, 'utf8');
const seed = (old) => {   /* 模擬使用者資料：設定、專案、模型、LUT、曲線庫、外掛、自動存檔 */
  w(path.join(old, 'settings.json'), JSON.stringify({ recent: [path.join(old, 'workspace', 'projects', 'P1')], theme: 'dark' }, null, 1));
  for (const f of ['workspace/projects/P1/project.json', 'models/qwen/m.gguf', 'luts/a.cube', 'luts/curves.json', 'plugins/p1/main.py', 'autosave/P1.json', 'mcp_allow.json']) w(path.join(old, f), 'data:' + f);
};
const files = d => { const o = []; const walk = p => { for (const n of fs.readdirSync(p)) { const f = path.join(p, n); fs.lstatSync(f).isDirectory() ? walk(f) : o.push(path.relative(d, f).split(path.sep).join('/')); } }; walk(d); return o.sort(); };

{ /* ① 全新：沒有任何資料夾 → Atro，不建舊的 */
  const b = mk(), r = M.resolveHome({ appData: b, env: {} });
  ok(r.status === 'fresh' && r.home === path.join(b, 'Atro'), '全新安裝用 Atro'); ok(!fs.existsSync(path.join(b, M.OLD_NAME)), '不建舊資料夾');
}
{ /* ② 只有舊的 → 整個搬過去，內容一個不少、設定路徑改寫、舊位置留連結 */
  const b = mk(), old = path.join(b, M.OLD_NAME), nw = path.join(b, 'Atro'); seed(old); const before = files(old);
  const r = M.resolveHome({ appData: b, env: {} });
  ok(r.status === 'migrated' && r.home === nw, '搬移成功 status=' + r.status);
  ok(JSON.stringify(files(nw)) === JSON.stringify(before), '搬移後檔案清單與搬移前完全相同（' + before.length + ' 個）');
  ok(rd(path.join(nw, 'models/qwen/m.gguf')) === 'data:models/qwen/m.gguf' && rd(path.join(nw, 'luts/curves.json')) === 'data:luts/curves.json', '模型／曲線庫內容不變');
  const st = JSON.parse(rd(path.join(nw, 'settings.json')));
  ok(st.recent[0] === path.join(nw, 'workspace', 'projects', 'P1') && st.theme === 'dark', 'settings.json 最近專案路徑改成新資料夾、其他設定不變');
  ok(M.kind(fs, old) === 'link', '舊位置是連結'); ok(rd(path.join(old, 'workspace/projects/P1/project.json')) === 'data:workspace/projects/P1/project.json', '經舊路徑仍讀得到專案檔');
  M.record(nw, r); ok(/已把/.test(rd(path.join(nw, 'logs', 'home_migrate.log'))), '記錄寫進 logs/home_migrate.log');
  const r2 = M.resolveHome({ appData: b, env: {} }); ok(r2.status === 'linked' && r2.home === nw, '第二次啟動：舊的是連結 → 直接用新的，不重搬');
}
{ /* ③ 兩邊都有資料 → 不覆蓋，用新的，舊的原封不動 */
  const b = mk(), old = path.join(b, M.OLD_NAME), nw = path.join(b, 'Atro'); seed(old); w(path.join(nw, 'settings.json'), '{"mine":1}'); const before = files(old);
  const r = M.resolveHome({ appData: b, env: {} });
  ok(r.status === 'kept_both' && r.home === nw, '兩邊都有資料 → 用新的'); ok(rd(path.join(nw, 'settings.json')) === '{"mine":1}', '新的設定沒被覆蓋');
  ok(JSON.stringify(files(old)) === JSON.stringify(before) && M.kind(fs, old) === 'dir', '舊的原封不動');
}
{ /* ④ 新的只有 Electron 暫存（空殼）→ 空殼改名保留（不刪），舊的搬過來 */
  const b = mk(), old = path.join(b, M.OLD_NAME), nw = path.join(b, 'Atro'); seed(old); w(path.join(nw, 'logs', 'x.log'), 'x'); w(path.join(nw, 'Crashpad', 'a'), 'a');
  const r = M.resolveHome({ appData: b, env: {}, now: Date.UTC(2026, 11, 1, 8, 0, 0) });
  ok(r.status === 'migrated_shell' && fs.existsSync(path.join(nw, 'settings.json')), '空殼被改名、舊資料搬進 Atro');
  const aside = fs.readdirSync(b).find(n => n.startsWith('Atro.空殼-')); ok(!!aside && fs.existsSync(path.join(b, aside, 'logs', 'x.log')), '空殼只是改名保留，沒被刪');
}
{ /* ⑤ 搬移失敗（rename 丟錯）→ 沿用舊路徑、資料沒動 */
  const b = mk(), old = path.join(b, M.OLD_NAME); seed(old); const before = files(old);
  const r = M.resolveHome({ appData: b, env: {}, rename: () => { const e = new Error('resource busy'); e.code = 'EBUSY'; throw e; } });
  ok(r.status === 'legacy_failed' && r.home === old, '搬失敗 → 沿用舊路徑'); ok(JSON.stringify(files(old)) === JSON.stringify(before), '舊資料沒動');
  ok(!fs.existsSync(path.join(b, 'Atro')), '沒留下半成品的 Atro'); ok(r.notes.some(n => /EBUSY/.test(n)), '失敗原因有記錄');
  M.record(old, r); ok(/EBUSY/.test(rd(path.join(old, 'logs', 'home_migrate.log'))), '失敗記錄寫進舊資料夾 logs');
}
{ /* ⑤b 有空殼＋搬失敗 → 空殼還原（新位置回到原狀） */
  const b = mk(), old = path.join(b, M.OLD_NAME), nw = path.join(b, 'Atro'); seed(old); w(path.join(nw, 'logs', 'x.log'), 'x'); let n = 0;
  const r = M.resolveHome({ appData: b, env: {}, rename: (a, c) => { if (++n === 1) return fs.renameSync(a, c); const e = new Error('denied'); e.code = 'EPERM'; throw e; } });
  ok(r.status === 'legacy_failed' && r.home === old && fs.existsSync(path.join(nw, 'logs', 'x.log')), '空殼改名後搬失敗 → 空殼還原、沿用舊的');
}
{ /* fix52 Y1：新資料夾只有 Chromium 自己長的東西（Dictionaries／Partitions／IndexedDB…）＝空殼，不能判成有資料而放棄搬移 */
  const b = mk(), old = path.join(b, M.OLD_NAME), nw = path.join(b, 'Atro'); seed(old);
  for (const n of ['Dictionaries', 'Partitions', 'IndexedDB', 'WebStorage', 'Service Worker', 'Cookies', 'Trust Tokens', 'shared_proto_db']) w(path.join(nw, n, 'x'), 'x');
  const r = M.resolveHome({ appData: b, env: {}, now: Date.UTC(2026, 11, 1, 8, 0, 0) });
  ok(r.status === 'migrated_shell' && fs.existsSync(path.join(nw, 'workspace/projects/P1/project.json')), 'Y1：Chromium 雜項＝空殼，舊資料照搬');
  ok(fs.readdirSync(b).some(n => n.startsWith('Atro.空殼-')), 'Y1：空殼改名保留不刪');
}
{ /* fix52 Y1：兩邊都有資料 → 記錄舊資料夾位置，設定頁讀得到 */
  const b = mk(), old = path.join(b, M.OLD_NAME), nw = path.join(b, 'Atro'); seed(old); w(path.join(nw, 'settings.json'), '{"mine":1}');
  const r = M.resolveHome({ appData: b, env: {} }); ok(r.status === 'kept_both', 'Y1：有 settings.json＝有資料');
  const lf = M.legacyFound(nw); ok(lf && lf.path === old, 'Y1：legacyFound 回舊資料夾位置（設定頁顯示）');
  fs.rmSync(old, { recursive: true }); ok(M.legacyFound(nw) === null, 'Y1：舊資料夾不在了就不再提示');
  ok(M.legacyFound(path.join(b, 'nope')) === null, 'Y1：沒有記錄＝不提示');
}
{ /* fix52 Y2：settings.json 改寫是原子的——寫到一半失敗，原檔不壞、不留暫存檔 */
  const b = mk(), old = path.join(b, M.OLD_NAME); seed(old); const f0 = path.join(old, 'settings.json'), orig = rd(f0);
  const bad = Object.create(fs); bad.writeFileSync = (fd, d) => { if (typeof fd === 'number') { fs.writeFileSync(fd, d.slice(0, 5)); const e = new Error('no space'); e.code = 'ENOSPC'; throw e; } return fs.writeFileSync(fd, d); };
  const notes = []; M.rewriteSettings(bad, old, old, path.join(b, 'Atro'), m => notes.push(m));
  ok(rd(f0) === orig && JSON.parse(rd(f0)).theme === 'dark', 'Y2：磁碟滿時 settings.json 原封不動（沒被截斷）'); ok(!fs.existsSync(f0 + '.tmp'), 'Y2：暫存檔已清掉'); ok(notes.some(n => /ENOSPC|no space/.test(n)) || notes.length, 'Y2：有記錄');
}
{ /* fix52 Y3：rename 完成後當機（settings 沒改、連結沒建）→ 下次啟動補做 */
  const b = mk(), old = path.join(b, M.OLD_NAME), nw = path.join(b, 'Atro'); seed(old);
  fs.writeFileSync(path.join(old, '.home_migrating'), 'migrating'); fs.renameSync(old, nw);      /* 模擬：標記已跟著搬過去、之後當機 */
  ok(M.kind(fs, old) === 'none' && rd(path.join(nw, 'settings.json')).includes(M.OLD_NAME), 'Y3 前置：舊位置不見、設定還指向舊路徑');
  const r = M.resolveHome({ appData: b, env: {} });
  ok(r.home === nw && !rd(path.join(nw, 'settings.json')).includes(M.OLD_NAME), 'Y3：補改寫 settings.json 的舊路徑');
  ok(M.kind(fs, old) === 'link' && rd(path.join(old, 'workspace/projects/P1/project.json')) === 'data:workspace/projects/P1/project.json', 'Y3：補建連結，舊路徑讀得到專案');
  ok(!fs.existsSync(path.join(nw, '.home_migrating')), 'Y3：做完刪標記');
  const n0 = r.notes.length, r2 = M.resolveHome({ appData: b, env: {} }); ok(r2.notes.length === 0 && n0 > 0, 'Y3：第三次啟動不再補做');
}
{ /* fix52 Y3：第一次連結沒建成 → 標記留著，下次啟動再試 */
  const b = mk(), old = path.join(b, M.OLD_NAME), nw = path.join(b, 'Atro'); seed(old);
  const r = M.resolveHome({ appData: b, env: {}, symlink: () => { throw new Error('no perm'); } });
  ok(r.status === 'migrated' && M.kind(fs, old) === 'none' && fs.existsSync(path.join(nw, '.home_migrating')), 'Y3：連結失敗 → 標記保留');
  M.resolveHome({ appData: b, env: {} }); ok(M.kind(fs, old) === 'link' && !fs.existsSync(path.join(nw, '.home_migrating')), 'Y3：下次啟動補建連結');
}
{ /* fix52 Y3：全新使用者（從沒有舊資料夾）不會被補建任何連結 */
  const b = mk(), nw = path.join(b, 'Atro'); w(path.join(nw, 'settings.json'), '{}');
  M.resolveHome({ appData: b, env: {} }); ok(M.kind(fs, path.join(b, M.OLD_NAME)) === 'none', 'Y3：沒有標記＝不亂建連結');
}
{ /* fix52 搬失敗不留標記在舊資料夾 */
  const b = mk(), old = path.join(b, M.OLD_NAME); seed(old);
  M.resolveHome({ appData: b, env: {}, rename: () => { const e = new Error('busy'); e.code = 'EBUSY'; throw e; } }); ok(!fs.existsSync(path.join(old, '.home_migrating')), '搬失敗：舊資料夾沒被留下標記');
}
{ /* ⑥ 連結建不起來 → 仍算搬移成功 */
  const b = mk(), old = path.join(b, M.OLD_NAME); seed(old);
  const r = M.resolveHome({ appData: b, env: {}, symlink: () => { throw new Error('no perm'); } });
  ok(r.status === 'migrated' && r.notes.some(n => /連結建立失敗/.test(n)), '連結失敗不影響搬移');
}
{ /* ⑦ EDITDESK_HOME 有設 → 不搬 */
  const b = mk(), old = path.join(b, M.OLD_NAME); seed(old); const r = M.resolveHome({ appData: b, env: { EDITDESK_HOME: path.join(b, 'T') } });
  ok(r.status === 'env' && r.home === path.join(b, 'T') && M.kind(fs, old) === 'dir', 'EDITDESK_HOME 優先、不動舊資料夾');
}
{ /* ⑧ 無 Electron 場景（cli／setup_env／預設）：Atro 優先，只有舊名時沿用舊的 */
  const b = mk(); ok(M.defaultDir({ base: b }) === path.join(b, 'Atro'), '都沒有 → Atro'); fs.mkdirSync(path.join(b, M.OLD_NAME));
  ok(M.defaultDir({ base: b }) === path.join(b, M.OLD_NAME), '只有舊的 → 沿用舊的'); fs.mkdirSync(path.join(b, 'Atro'));
  ok(M.defaultDir({ base: b }) === path.join(b, 'Atro'), '兩邊都有 → Atro');
  const BS = String.fromCharCode(92), R = 'C:' + BS + 'R';
  const e = (ex) => S.appDir({ platform: 'windows', env: { APPDATA: R }, homedir: 'C:' + BS + 'U', exists: ex });
  ok(e(() => false) === R + BS + 'Atro', 'setup_env.appDir 預設 Atro'); ok(e(p => p.endsWith(M.OLD_NAME)) === R + BS + M.OLD_NAME, 'setup_env.appDir 只有舊名時沿用');
  ok(S.appDir({ platform: 'mac', env: {}, homedir: '/h', exists: () => false }) === '/h/Library/Application Support/Atro', 'Mac 預設路徑');
}
{ /* fix52b：dry 只預估不動；舊版 App 開著（SingletonLock 行程還活著）→ 不搬；自己的鎖不算；兩邊都有資料時不受影響；main.js 搬移在拿鎖之後 */
  const { spawn } = require('child_process');
  const b = mk(), old = path.join(b, M.OLD_NAME), nw = path.join(b, 'Atro'); seed(old); const before = files(old);
  const d = M.resolveHome({ appData: b, env: {}, dry: true });
  ok(d.status === 'pending' && d.home === old && M.kind(fs, old) === 'dir' && M.kind(fs, nw) === 'none' && JSON.stringify(files(old)) === JSON.stringify(before), 'dry：只預估（先用舊資料夾），一個檔都沒動');
  if (process.platform !== 'win32') {   // Windows 沒有 SingletonLock 符號連結（legacyBusy 固定回 0；舊版開著時由單一實例鎖與搬移失敗的退路處理）
  const kid = spawn(process.execPath, ['-e', 'setTimeout(()=>{},30000)'], { stdio: 'ignore' });
  try {
    fs.symlinkSync('fakehost-' + kid.pid, path.join(old, 'SingletonLock'));
    ok(M.legacyBusy(old) === kid.pid, 'legacyBusy：SingletonLock 的行程還活著 → 回行程號');
    const r = M.resolveHome({ appData: b, env: {} });
    ok(r.status === 'legacy_busy' && r.home === old && r.busyPid === kid.pid && M.kind(fs, old) === 'dir' && M.kind(fs, nw) === 'none' && JSON.stringify(files(old).filter(f => f !== 'SingletonLock')) === JSON.stringify(before), '舊版開著：不搬、舊資料夾原封不動（沒有 .home_migrating 標記）');
    ok(!fs.existsSync(path.join(old, '.home_migrating')), '沒留搬移標記');
    fs.unlinkSync(path.join(old, 'SingletonLock')); fs.symlinkSync('fakehost-' + process.pid, path.join(old, 'SingletonLock'));
    ok(M.legacyBusy(old) === 0, '鎖是自己的行程（拿到單一實例鎖後的 userData）不算忙');
    const r2 = M.resolveHome({ appData: b, env: {} }); ok(r2.status === 'migrated' && r2.home === nw && fs.existsSync(path.join(nw, 'settings.json')), '自己的鎖：照常搬');
  } finally { kid.kill(); }
  }
  const b2 = mk(), old2 = path.join(b2, M.OLD_NAME), nw2 = path.join(b2, 'Atro'); seed(old2); w(path.join(nw2, 'settings.json'), '{"mine":1}');
  ok(M.resolveHome({ appData: b2, env: {}, busy: () => 4242 }).status === 'kept_both', '兩邊都有資料（本來就不搬）不因舊版開著而改變');
  const b3 = mk(), old3 = path.join(b3, M.OLD_NAME), nw3 = path.join(b3, 'Atro'); seed(old3); w(path.join(nw3, 'Crashpad', 'a'), 'a');
  const r3 = M.resolveHome({ appData: b3, env: {}, busy: () => 4242 }); ok(r3.status === 'legacy_busy' && M.kind(fs, nw3) === 'dir' && fs.existsSync(path.join(nw3, 'Crashpad', 'a')) && !fs.readdirSync(b3).some(n => /空殼/.test(n)), '新的只有空殼＋舊版開著：空殼也不改名');
  const d4 = M.resolveHome({ appData: b3, env: {}, dry: true }); ok(d4.status === 'pending' && d4.home === old3, 'dry（有空殼）：pending、不改名');
  /* main.js 接線：預估→拿鎖→才真搬 */
  const src = rd(path.join(__dirname, 'main.js')), iDry = src.indexOf('dry: true'), iLock = src.indexOf('app.requestSingleInstanceLock()'), iReal = src.indexOf("HM.resolveHome({ appData: app.getPath('appData') })");
  ok(iDry > 0 && iLock > iDry && iReal > iLock, 'main.js：dry 預估 → requestSingleInstanceLock → 才呼叫真正搬移的 resolveHome');
  ok(!/require\('\.\/home_migrate'\)\.resolveHome\(/.test(src) && /legacy_busy/.test(src) && /home\.oldRunning/.test(src), 'main.js：沒有拿鎖前的直接搬移；舊版開著會提示');
  for (const lg of ['zh-TW', 'en', 'ja']) { const J = JSON.parse(rd(path.join(__dirname, '..', 'locales', lg + '.json'))); ok(J['home.oldRunning.title'] && /\{app\}/.test(J['home.oldRunning.detail']), lg + ' 有「請先關閉舊版」字串'); }
}
console.log(fail ? '失敗 ' + fail + ' 項' : '全部通過'); process.exit(fail ? 1 : 0);
