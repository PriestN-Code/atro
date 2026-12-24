/* rename14：App 資料夾（HOME）從舊名「剪輯指令台」改名 Atro，首次啟動自動搬移（2026-12-01 作者指定）。
   純函式＋可注入 fs，測試用暫存資料夾（desktop/hometest.js）；main.js 在 app.setPath('userData') 之前呼叫 resolveHome。
   規則（不弄丟使用者設定、專案、模型、LUT、曲線庫、外掛、自動存檔）：
   ① EDITDESK_HOME 有設 → 照用，不搬（測試與進階用）。
   ② 舊資料夾不存在 → 用 Atro（新裝或早已搬過）。
   ③ 只有舊的 → 整個資料夾 rename 成 Atro（同一層同一磁碟，瞬間完成）；成功後
      a. 把 settings.json 內「舊路徑」字串換成新路徑（最近專案清單等寫死的絕對路徑；專案檔內的絕對路徑靠 b.）；
      b. 在舊位置留一個連結（Windows junction／Mac symlink）指向新資料夾，舊路徑的舊專案檔、舊版 App 照樣讀得到；連結建失敗只記錄、不影響。
      rename 失敗（被別的程式占用、權限）→ 沿用舊路徑，記錄原因，下次啟動再試。
      fix52 Y3：rename 前先在舊資料夾放標記 .home_migrating（跟著 rename 搬過去）；a、b 都做完才刪。搬完到做完之間當機／連結沒建成 → 下次啟動看到標記就補做（改寫與連結都可重複執行）。
   ④ 兩邊都有 → 絕不覆蓋：舊的是連結（已搬過）→ 用新；新的有使用者資料 → 用新、舊的原封不動；
      新的只有 Electron 暫存／空 → 先把新的改名成「Atro.空殼-時間」（不刪），再搬舊的過來。
      fix52 Y1：「有使用者資料」＝新資料夾裡有 settings.json 或 workspace／models／luts／plugins／autosave 這幾個資料夾；Chromium 自己長的其他項目一律當空殼。
      兩邊都有資料（kept_both）時在新資料夾寫 legacy_found.json（舊資料夾位置），設定頁顯示「偵測到舊資料夾」，使用者可自己搬。 */
'use strict';
const nodeFs = require('fs'), nodePath = require('path');

const NEW_NAME = 'Atro', OLD_NAME = '剪輯指令台';
/* Electron／Chromium 自己會長出來、不算使用者資料的項目（新資料夾裡只有這些＝空殼） */
const TRIVIAL = new Set(['logs', 'session', 'Crashpad', 'Cache', 'GPUCache', 'Code Cache', 'DawnCache', 'DawnGraphiteCache', 'DawnWebGPUCache', 'GrShaderCache', 'ShaderCache', 'GPUPersistentCache', 'blob_storage', 'Network', 'Shared Dictionary', 'DIPS', 'Local State', 'Preferences', 'Extension State', 'Session Storage', 'Local Storage', 'declarative_performance_observer.db', 'declarative_performance_observer.db-journal', '.DS_Store', 'SingletonLock', 'SingletonCookie', 'SingletonSocket']);

function kind(fs, p) {   /* 'none'｜'dir'｜'link'｜'file' */
  try { const st = fs.lstatSync(p); if (st.isSymbolicLink()) return 'link'; return st.isDirectory() ? 'dir' : 'file'; } catch (e) { return 'none'; }
}
const DATA_MARK = ['settings.json', 'workspace', 'models', 'luts', 'plugins', 'autosave', 'mcp_allow.json'];   /* fix52 Y1：真正的使用者資料；其他（Chromium 的 Dictionaries／Partitions／IndexedDB…）都當空殼 */
function hasUserData(fs, p) {
  try { const l = fs.readdirSync(p); return DATA_MARK.some(n => l.includes(n)); } catch (e) { return false; }
}
const MARK = '.home_migrating', FOUND = 'legacy_found.json';
function isEmpty(fs, p) { try { return fs.readdirSync(p).length === 0; } catch (e) { return false; } }

/* 原子寫入（fix52 Y2）：寫同目錄暫存檔 → fsync → rename；中途失敗不會留下半個 settings.json */
function writeAtomic(fs, f, data) {
  const tmp = f + '.tmp';
  try {
    const fd = fs.openSync(tmp, 'w'); try { fs.writeFileSync(fd, data); if (fs.fsyncSync) fs.fsyncSync(fd); } finally { fs.closeSync(fd); }
    fs.renameSync(tmp, f);
  } catch (e) { try { fs.unlinkSync(tmp); } catch (e2) {} throw e; }
}

/* 把 settings.json 裡的舊路徑換成新路徑（原文取代，保留格式；JSON 轉義的反斜線與正斜線兩種寫法都換） */
function rewriteSettings(fs, home, from, to, log) {
  const f = nodePath.join(home, 'settings.json');
  try {
    let t = fs.readFileSync(f, 'utf8'), n = t;
    const esc = s => JSON.stringify(s).slice(1, -1), fw = s => s.replace(/\\/g, '/');
    for (const [a, b] of [[esc(from), esc(to)], [esc(fw(from)), esc(fw(to))]]) if (a !== b) n = n.split(a).join(b);
    if (n !== t) { JSON.parse(n); writeAtomic(fs, f, n); log('settings.json 內的舊路徑已改成新路徑'); }
  } catch (e) { log('settings.json 路徑改寫略過：' + (e && e.message)); }
}

/* fix52 Y3：搬完但沒做完（標記還在）→ 補改寫 settings、補建連結；兩件都完成才刪標記。可重複執行 */
function finishMigration(fs, o, plat, oldP, newP, log) {
  const mk = nodePath.join(newP, MARK); if (kind(fs, mk) !== 'file') return false;
  log('偵測到上次搬移沒做完，補做改寫設定與連結');
  rewriteSettings(fs, newP, oldP, newP, log);
  let linked = kind(fs, oldP) === 'link';
  if (kind(fs, oldP) === 'none') {
    try { (o.symlink || fs.symlinkSync)(newP, oldP, plat === 'win32' ? 'junction' : 'dir'); log('舊位置補建連結指向新資料夾'); linked = true; }
    catch (e) { log('舊位置連結建立失敗（不影響使用，下次啟動再試）：' + (e && e.message)); }
  }
  if (linked) { try { fs.unlinkSync(mk); } catch (e) {} }
  return true;
}

/* 回 { home, legacy, status, notes[] }
   fix52b：o.dry＝只預估（回 pending＝還沒搬、先用舊資料夾）；o.busy(dir)→行程號＝舊資料夾有別人在用就不搬（status＝legacy_busy）。
   status：env｜fresh（新裝）｜already（早已是 Atro）｜linked（舊的是連結，用新）｜migrated（這次搬成功）｜
           migrated_shell（新的是空殼，改名後搬成功）｜kept_both（兩邊都有資料，用新、舊的沒動）｜legacy_failed（搬不了，沿用舊路徑）｜legacy_shell（空殼改名失敗，沿用舊路徑） */
/* fix52b：舊資料夾有別的行程正在用嗎？Chromium 的 SingletonLock（Mac／Linux）是符號連結「主機名-行程號」，行程還活著＝舊版 App（或別的 bundle）開著。
   自己（process.pid）不算：main.js 在 requestSingleInstanceLock 拿到鎖之後才搬，那時舊資料夾若是 userData，鎖就是自己的。Windows 的 lockfile 是獨占開啟，拿鎖失敗時 main.js 已提示，這裡不另外探測。回行程號或 0 */
function legacyBusy(dir, o) {
  o = o || {}; const fs = o.fs || nodeFs, plat = o.platform || process.platform, alive = o.alive || (pid => { try { process.kill(pid, 0); return true; } catch (e) { return !!(e && e.code === 'EPERM'); } });
  if (plat === 'win32') return 0;
  try { const m = /-(\d+)$/.exec(fs.readlinkSync(nodePath.join(dir, 'SingletonLock'))); const pid = m ? +m[1] : 0; return pid && pid !== (o.self || process.pid) && alive(pid) ? pid : 0; } catch (e) { return 0; }
}

function resolveHome(o) {
  o = o || {}; const fs = o.fs || nodeFs, env = o.env || process.env, plat = o.platform || process.platform;
  const notes = [], log = m => notes.push(m);
  if (env.EDITDESK_HOME) return { home: env.EDITDESK_HOME, legacy: '', status: 'env', notes };
  const base = o.appData, newP = nodePath.join(base, NEW_NAME), oldP = nodePath.join(base, OLD_NAME);
  const ko = kind(fs, oldP), kn = kind(fs, newP);
  const out = (home, status) => ({ home, legacy: oldP, status, notes });
  if (kn === 'dir' && ko !== 'dir' && !o.dry) finishMigration(fs, o, plat, oldP, newP, log);   /* fix52 Y3 */
  if (ko === 'none') return out(newP, kn === 'none' ? 'fresh' : 'already');
  if (ko === 'file') { log('舊位置是檔案不是資料夾，略過：' + oldP); return out(newP, kn === 'none' ? 'fresh' : 'already'); }
  if (ko === 'link') return out(kn === 'none' ? oldP : newP, kn === 'none' ? 'legacy_failed' : 'linked');   /* 舊位置是連結：已搬過；連結指向不明（新的不在）就繼續用它，不動 */

  /* 舊的是真資料夾 */
  let shelled = false, aside = '';
  if (kn === 'file') { log('新位置被檔案占用，沿用舊資料夾：' + newP); return out(oldP, 'legacy_failed'); }
  const busyOut = () => { const pid = (o.busy || legacyBusy)(oldP); if (!pid) return null; log('舊資料夾正被別的行程使用（行程 ' + pid + '，多半是舊版 App 還開著），這次不搬'); return Object.assign(out(oldP, 'legacy_busy'), { busyPid: pid }); };
  if (o.dry && kn !== 'dir') return out(oldP, 'pending');
  if (kn !== 'dir') { const r = busyOut(); if (r) return r; }   /* fix52b：dry＝只算「這次會用哪個資料夾」，什麼都不動；要搬的先回舊資料夾（拿單一實例鎖用），拿到鎖才真搬 */
  if (kn === 'dir') {
    if (hasUserData(fs, newP)) {
      log('新舊資料夾都有資料：用新的，舊的原封不動（' + oldP + '）；設定頁會提示舊資料夾位置');
      if (!o.dry) try { fs.writeFileSync(nodePath.join(newP, FOUND), JSON.stringify({ path: oldP, at: new Date((o.now || Date.now())).toISOString() })); } catch (e) {}
      return out(newP, 'kept_both');
    }
    /* 新的只有空殼：改名保留（不刪），再搬舊的過來 */
    if (o.dry) return out(oldP, 'pending');
    { const r = busyOut(); if (r) return r; }
    const stamp = new Date((o.now || Date.now())).toISOString().replace(/\D/g, '').slice(0, 14);
    aside = newP + '.空殼-' + stamp;
    try { (o.rename || fs.renameSync)(newP, aside); shelled = true; log('新資料夾只有暫存檔，已改名保留：' + aside); }
    catch (e) { log('新資料夾空殼改名失敗，沿用舊資料夾：' + (e && e.message)); return out(oldP, 'legacy_shell'); }
  }
  try { fs.writeFileSync(nodePath.join(oldP, MARK), 'migrating'); } catch (e) {}   /* fix52 Y3：標記跟著 rename 搬過去 */
  try { (o.rename || fs.renameSync)(oldP, newP); }
  catch (e) {
    try { fs.unlinkSync(nodePath.join(oldP, MARK)); } catch (e3) {}
    if (shelled) { try { fs.renameSync(aside, newP); } catch (e2) {} }   /* 搬失敗就把空殼還原回去 */
    /* 同時啟動第二個 App 時對方可能剛搬完：重看一次 */
    if (kind(fs, newP) === 'dir' && kind(fs, oldP) !== 'dir') { log('資料夾剛被另一個程序搬好，改用新的'); return out(newP, 'linked'); }
    log('搬移失敗，沿用舊資料夾（下次啟動再試）：' + (e && e.code ? e.code + ' ' : '') + (e && e.message));
    return out(oldP, 'legacy_failed');
  }
  log('已把 ' + oldP + ' 搬到 ' + newP);
  rewriteSettings(fs, newP, oldP, newP, log);
  let linked = false;
  try { (o.symlink || fs.symlinkSync)(newP, oldP, plat === 'win32' ? 'junction' : 'dir'); log('舊位置留了連結指向新資料夾（舊專案檔裡的絕對路徑照樣讀得到）'); linked = true; }
  catch (e) { log('舊位置連結建立失敗（不影響使用，下次啟動再試；舊專案檔內寫死的舊路徑暫時讀不到）：' + (e && e.message)); }
  if (linked) { try { fs.unlinkSync(nodePath.join(newP, MARK)); } catch (e) {} }
  return out(newP, shelled ? 'migrated_shell' : 'migrated');
}

/* 沒有 Electron 的環境（Python／cli）用：預設資料夾＝Atro；只有舊的存在時沿用舊的 */
function defaultDir(o) {
  o = o || {}; const fs = o.fs || nodeFs, P = o.path || nodePath, base = o.base;
  const n = P.join(base, NEW_NAME), l = P.join(base, OLD_NAME);
  return kind(fs, n) === 'none' && kind(fs, l) !== 'none' ? l : n;
}

/* 記錄寫進 <home>/logs/home_migrate.log（只增不改） */
function record(home, res, fs) {
  fs = fs || nodeFs; if (!res || !res.notes || !res.notes.length) return;
  try { fs.mkdirSync(nodePath.join(home, 'logs'), { recursive: true }); const t = new Date().toISOString(); fs.appendFileSync(nodePath.join(home, 'logs', 'home_migrate.log'), res.notes.map(n => t + ' [' + res.status + '] ' + n).join('\n') + '\n'); } catch (e) {}
}

/* 設定頁用：偵測到的舊資料夾（kept_both 時 resolveHome 寫的 legacy_found.json；舊資料夾已不是資料夾就不顯示） */
function legacyFound(home, fs) {
  fs = fs || nodeFs;
  try { const j = JSON.parse(fs.readFileSync(nodePath.join(home, FOUND), 'utf8')); return j && j.path && kind(fs, j.path) === 'dir' ? { path: j.path, at: j.at || '' } : null; } catch (e) { return null; }
}

/* wininst（2026-12-23）：把安裝包內附的工作區覆蓋到 <HOME>/workspace（main.js ensureWorkspace：第一次啟動／升級後第一次啟動）。
   o＝{ src, dst, dirs, files, version（寫進 version.json 的物件）, fs?, tries?, delay?, sleep? }。
   刪舊資料夾時檔案被暫時佔用（防毒、索引、同步程式；Windows 上剛刪的檔還沒放開時刪資料夾會 ENOTEMPTY／EPERM）→ 重試（預設 10 次、間隔遞增，最久約 8 秒）。
   任何一步失敗＝丟 Error：.code＝WS_BUSY（被佔用／沒權限）｜WS_FULL（磁碟滿）｜WS_FAIL（其他），.cause＝原始錯誤。
   version.json 最後才寫 → 中途失敗下次啟動一定重做，不會留下「版本對了、內容缺一半」的工作區；使用者的 tools.json、projects 不動。 */
const FS_RETRY = new Set(['EBUSY', 'EPERM', 'EACCES', 'ENOTEMPTY', 'EMFILE', 'ENFILE']);
function fsWhy(e) {
  const c = String((e && e.code) || '');
  if (c === 'ENOSPC' || c === 'EDQUOT') return 'WS_FULL';
  return FS_RETRY.has(c) || c === 'EROFS' || c === 'EEXIST' ? 'WS_BUSY' : 'WS_FAIL';
}
/* 升級時把留在使用者工作區的 tools.json 舊預設 large-v3 改成 large-v3-turbo（短片字幕讀這一格；訪談專案由 common.migrate_asr_model 改）。
   只改「整段 windows.whisper 跟以前出貨的一模一樣」的：段落裡有任何一格被改過＝使用者自己設定的，不動；tools.local.json 永遠不碰。
   改過或看過就記 _whisper_migrated（新出貨的 tools.json 也有）→ 之後使用者自己填回 large-v3 不會再被改。回 true＝有改模型。讀不懂、寫不進去＝照舊，不影響啟動。 */
const OLD_WHISPER = { python: ['@app/venv/Scripts/python.exe', ''], dll_dir: [''], default_engine: ['whisper'] };
function migrateTools(fs, f) {
  try {
    const j = JSON.parse(fs.readFileSync(f, 'utf8').replace(/^\uFEFF/, '')); if (!j || typeof j !== 'object' || Array.isArray(j) || j._whisper_migrated) return false;
    const w = ((j.profiles || {}).windows || {}).whisper, ks = w && typeof w === 'object' ? Object.keys(w) : [];
    const hit = !!w && w.model === 'large-v3' && ks.length === 4 && ks.every(k => k === 'model' || (OLD_WHISPER[k] || []).includes(w[k]));
    if (hit) w.model = 'large-v3-turbo';
    writeAtomic(fs, f, JSON.stringify(Object.assign({ _whisper_migrated: true }, j), null, 2) + '\n'); return hit;
  } catch (e) { return false; }
}
function installWorkspace(o) {
  const fs = o.fs || nodeFs, J = nodePath.join, src = o.src, dst = o.dst, tries = o.tries == null ? 10 : o.tries, delay = o.delay == null ? 150 : o.delay;
  const sleep = o.sleep || (ms => { try { Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms); } catch (e) {} });
  const rm = d => { for (let k = 0; ; k++) { try { fs.rmSync(d, { recursive: true, force: true }); return; } catch (e) { if (k >= tries || !FS_RETRY.has(e && e.code)) throw e; sleep(delay * (k + 1)); } } };
  try {
    fs.mkdirSync(dst, { recursive: true });
    for (const d of o.dirs || []) { if (!fs.existsSync(J(src, d))) continue; rm(J(dst, d)); fs.cpSync(J(src, d), J(dst, d), { recursive: true }); }
    for (const f of o.files || []) if (fs.existsSync(J(src, f))) fs.copyFileSync(J(src, f), J(dst, f));
    if (!fs.existsSync(J(dst, 'tools.json')) && fs.existsSync(J(src, 'tools.json'))) fs.copyFileSync(J(src, 'tools.json'), J(dst, 'tools.json'));
    else migrateTools(fs, J(dst, 'tools.json'));
    fs.mkdirSync(J(dst, 'projects'), { recursive: true }); fs.mkdirSync(J(dst, '_bridge'), { recursive: true });
    fs.writeFileSync(J(dst, 'version.json'), JSON.stringify(o.version || {}));
  } catch (e) { throw Object.assign(new Error('workspace install failed: ' + String((e && e.message) || e)), { code: fsWhy(e), cause: e }); }
}

module.exports = { legacyBusy, legacyFound, writeAtomic, NEW_NAME, OLD_NAME, resolveHome, defaultDir, record, rewriteSettings, hasUserData, kind, installWorkspace, fsWhy, migrateTools };
