/* 外掛載入與執行（H2 第一期，2026-11-28）。規格：knowledge/設計_外掛_H2.md（§8-答為準）、knowledge/外掛開發說明.md。
   純 Node（不依賴 Electron）：main.js 建一個 manager，經 ipc 給頁面用；tests/test_plugins.js 直接 require。
   界線：這支＋plugin_params.json＋plugin_sdk 都是開源部分，**不 import 任何 core/ 保密模組**；外掛行程也拿不到 core/。
   外掛 ＝ <HOME>/plugins/<id>/ 一個資料夾：plugin.json（必要）＋panel.json（L0／L1）＋main.py／main.js（L1）。
   狀態 <HOME>/plugins/_state.json：{ id: { enabled, hash, granted:[權限], installed_at, source, fails } }。
   L0 面板只有 JSON；L1 指令走 execFile＋stdin／stdout JSON，只回「要做的動作」(ops)，由頁面驗證後套用。 */
'use strict';
const fs = require('fs'), path = require('path'), crypto = require('crypto'), cp = require('child_process');
const PARAMS = require('./plugin_params.json');
const L = PARAMS.limits, ID_RE = /^[a-z0-9][a-z0-9.-]{0,62}[a-z0-9]$/, LANGS = ['zh-TW', 'en', 'ja'];
const MAC = process.platform === 'darwin';
const CTRL = ['slider', 'toggle', 'select', 'button', 'group'];
const VERB_RE = /^[a-z][a-z0-9_]{0,30}$/;
const PARAM_BY_PATH = new Map(PARAMS.params.map(p => [p.path, p]));

/* 語言檔取字（main.js 啟動時 setT 交進來）；沒交＝用寫在這裡的繁中（tests/test_plugins.js 單獨跑就是這樣） */
let TR = null; const setT = fn => { TR = typeof fn === 'function' ? fn : null; };
const tx = (k, zh, p) => { if (TR) { try { const v = TR('plugin.x.' + k, p); if (v && v !== 'plugin.x.' + k) return v; } catch (e) {} } return zh.replace(/\{(\w+)\}/g, (m, x) => p && p[x] != null ? String(p[x]) : m); };

/* ---------- 小工具 ---------- */
const isObj = v => !!v && typeof v === 'object' && !Array.isArray(v);
/* 三語文字：字串或 {語言: 文字}；只有一種語言時其他語言退回它 */
function pickText(v, lang) {
  if (typeof v === 'string') return v; if (!isObj(v)) return '';
  return v[lang] || v['zh-TW'] || v.en || Object.values(v).find(x => typeof x === 'string') || '';
}
function readJson(f) { return JSON.parse(fs.readFileSync(f, 'utf8').replace(/^﻿/, '')); }
function writeAtomic(f, s) { const t = f + '.tmp'; fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(t, s, 'utf8'); fs.renameSync(t, f); }
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
/* 資料夾雜湊：相對路徑＋內容，略過 work／.DS_Store；符號連結不跟（當成內容字串，掃描時另擋） */
function hashDir(dir) {
  const h = crypto.createHash('sha256'); const files = [];
  (function walk(d, rel) {
    for (const n of fs.readdirSync(d).sort()) {
      if (n === '.DS_Store' || (rel === '' && n === 'work')) continue;
      const p = path.join(d, n), r = rel ? rel + '/' + n : n, st = fs.lstatSync(p);
      if (st.isDirectory()) walk(p, r); else files.push([r, p, st.isSymbolicLink()]);
    }
  })(dir, '');
  for (const [r, p, link] of files) { h.update(r + '\0'); h.update(link ? 'link:' + fs.readlinkSync(p) : fs.readFileSync(p)); h.update('\0'); }
  return h.digest('hex');
}

/* ---------- plugin.json 驗證 ---------- */
function validateManifest(m, dirName) {
  const errors = [], warnings = [];
  if (!isObj(m)) return { errors: ['plugin.json 不是物件'], warnings };
  const known = ['schema', 'id', 'name', 'version', 'app', 'level', 'slot', 'icon', 'panel', 'command', 'permissions', 'author', 'license', 'homepage', 'description'];
  for (const k of Object.keys(m)) if (!known.includes(k)) warnings.push('未知欄位：' + k);
  if (m.schema !== 1) errors.push('schema 要是 1');
  if (typeof m.id !== 'string' || !ID_RE.test(m.id)) errors.push('id 要是小寫英數＋點＋減號（2～64 字）');
  else if (dirName && m.id !== dirName) errors.push('id（' + m.id + '）要跟資料夾名稱（' + dirName + '）一樣');
  if (!(typeof m.name === 'string' && m.name) && !(isObj(m.name) && Object.values(m.name).some(x => typeof x === 'string' && x))) errors.push('缺 name（字串或三語物件）');
  if (typeof m.version !== 'string' || !/^\d+\.\d+\.\d+/.test(m.version)) errors.push('version 要像 0.1.0');
  if (!PARAMS.levels.includes(m.level)) errors.push('level 只能是 ' + PARAMS.levels.join('／') + '（第二期才有 2）');
  if (!PARAMS.slots[m.slot]) errors.push('slot 只能是 ' + Object.keys(PARAMS.slots).join('／'));
  if (m.icon != null && !PARAMS.icons.includes(m.icon)) warnings.push('icon「' + m.icon + '」不在內建圖示庫，改用 sliders');
  if (m.permissions != null && !Array.isArray(m.permissions)) errors.push('permissions 要是陣列');
  else for (const p of m.permissions || []) { if (!PARAMS.permissions[p]) errors.push('未知權限：' + p); else if (PARAMS.permissions[p].ask === 'never') errors.push('權限 ' + p + '：' + (PARAMS.permissions[p].note || '不開放')); }
  if (m.panel != null && (typeof m.panel !== 'string' || /[\\/]|^\./.test(m.panel))) errors.push('panel 要是外掛資料夾內的檔名');
  if (m.level === 0 && m.command) errors.push('level 0 不能有 command');
  if (m.level === 0 && !m.panel) errors.push('level 0 要有 panel');
  if (m.level === 1) {
    const c = m.command;
    if (!isObj(c)) errors.push('level 1 要有 command');
    else {
      if (typeof c.run !== 'string' || /[\\/]|^\./.test(c.run)) errors.push('command.run 要是外掛資料夾內的檔名');
      if (!PARAMS.runtimes.includes(c.runtime)) errors.push('command.runtime 只能是 ' + PARAMS.runtimes.join('／'));
      if (!Array.isArray(c.verbs) || !c.verbs.length) errors.push('command.verbs 要列出動詞');
      else for (const v of c.verbs) if (typeof v !== 'string' || !VERB_RE.test(v)) errors.push('動詞「' + v + '」要是小寫英數底線');
      if (c.timeout_s != null && !(typeof c.timeout_s === 'number' && c.timeout_s > 0 && c.timeout_s <= L.timeout_max_s)) errors.push('command.timeout_s 要在 1～' + L.timeout_max_s);
    }
  }
  return { errors, warnings };
}

/* ---------- panel.json 驗證：bind 只能是白名單、min／max 夾進登記範圍 ---------- */
function validatePanel(panel, manifest) {
  const errors = [], warnings = [], layout = (PARAMS.slots[manifest.slot] || {}).layout;
  if (!isObj(panel) || !Array.isArray(panel.controls)) return { errors: ['panel.json 要有 controls 陣列'], warnings, panel: null };
  const verbs = new Set(((manifest.command || {}).verbs) || []);
  let n = 0;
  const walk = (list, depth) => list.map((c, i) => {
    const at = 'controls[' + i + ']'; n++;
    if (n > 200) { errors.push('控制項太多（上限 200）'); return null; }
    if (!isObj(c) || !CTRL.includes(c.type)) { errors.push(at + '：type 只能是 ' + CTRL.join('／')); return null; }
    const out = { type: c.type, label: c.label == null ? '' : c.label };
    if (c.help != null) out.help = c.help;
    if (c.type === 'group') {
      if (depth >= 2) { errors.push(at + '：group 最多兩層'); return null; }
      out.collapsed = c.collapsed !== false; out.controls = walk(Array.isArray(c.controls) ? c.controls : [], depth + 1).filter(Boolean); return out;
    }
    if (c.type === 'button') {
      const a = c.action; if (!isObj(a) || typeof a.cmd !== 'string') { errors.push(at + '：button 要有 action.cmd'); return null; }
      if (a.cmd.startsWith('@self:')) { const v = a.cmd.slice(6); if (!verbs.has(v)) { errors.push(at + '：' + a.cmd + ' 不在 command.verbs'); return null; } }
      else if (!cmdAllowed(a.cmd, layout)) { errors.push(at + '：指令 ' + a.cmd + ' 不開放給外掛'); return null; }
      out.action = { cmd: a.cmd, args: isObj(a.args) ? a.args : {} }; if (c.icon && PARAMS.icons.includes(c.icon)) out.icon = c.icon; return out;
    }
    const P = typeof c.bind === 'string' ? PARAM_BY_PATH.get(c.bind) : null;
    if (!P) { errors.push(at + '：bind「' + c.bind + '」不在參數白名單'); return null; }
    if (P.layout !== layout) { errors.push(at + '：' + c.bind + ' 是' + (P.layout === 'reel' ? '影片剪輯' : '訪談') + '參數，這個格子是' + (layout === 'reel' ? '影片剪輯' : '訪談')); return null; }
    out.bind = c.bind; out.live = !!P.live; out.undo = P.undo;
    const sc = c.scope; if (sc != null) { if (!(P.scope || []).includes(sc)) { errors.push(at + '：' + c.bind + ' 的 scope 只能是 ' + (P.scope || ['（不用寫）']).join('／')); return null; } out.scope = sc; } else if (P.scope) out.scope = 'selected';
    if (c.type === 'slider') {
      if (P.type !== 'number') { errors.push(at + '：' + c.bind + ' 不是數字，不能用 slider'); return null; }
      let [lo, hi] = P.range, mn = typeof c.min === 'number' ? c.min : lo, mx = typeof c.max === 'number' ? c.max : hi;
      if (mn < lo || mx > hi) warnings.push(at + '：' + c.bind + ' 範圍 ' + mn + '～' + mx + ' 超出 ' + lo + '～' + hi + '，已夾回');
      mn = clamp(mn, lo, hi); mx = clamp(mx, lo, hi); if (mn >= mx) { errors.push(at + '：min 要小於 max'); return null; }
      let st = typeof c.step === 'number' && c.step > 0 ? c.step : (mx - mn) / 100; if (st > mx - mn) st = mx - mn;
      const df = typeof c.default === 'number' ? clamp(c.default, mn, mx) : clamp(P.default, mn, mx);
      Object.assign(out, { min: mn, max: mx, step: st, default: df });
    } else if (c.type === 'toggle') {
      if (P.type !== 'boolean') { errors.push(at + '：' + c.bind + ' 不是開關'); return null; }
      out.default = typeof c.default === 'boolean' ? c.default : P.default;
    } else if (c.type === 'select') {
      if (P.type !== 'enum') { errors.push(at + '：' + c.bind + ' 不是選項'); return null; }
      let opts = PARAMS.lists[P.list];
      if (Array.isArray(c.options)) { const bad = c.options.filter(o => !opts.includes(typeof o === 'string' ? o : o && o.value)); if (bad.length) warnings.push(at + '：選項 ' + JSON.stringify(bad) + ' 不合法，已略過'); opts = c.options.map(o => typeof o === 'string' ? o : o && o.value).filter(o => opts.includes(o)); }
      else if (typeof c.options === 'string' && c.options !== '@' + P.list) { errors.push(at + '：options 只能是 "@' + P.list + '" 或選項陣列'); return null; }
      const labels = {}; if (Array.isArray(c.options)) for (const o of c.options) if (isObj(o) && o.value && o.label != null) labels[o.value] = o.label;
      out.options = opts; if (Object.keys(labels).length) out.optionLabels = labels; out.default = opts.includes(c.default) ? c.default : (opts.includes(P.default) ? P.default : opts[0]);
    }
    return out;
  });
  const controls = walk(panel.controls, 0).filter(Boolean);
  return { errors, warnings, panel: { controls } };
}
function cmdAllowed(cmd, layout) {
  if (layout === 'reel') return Object.prototype.hasOwnProperty.call(PARAMS.cmds.reel, cmd);
  return PARAMS.cmds.talk.includes(cmd);
}

/* ---------- 安裝時掃描（便宜的護欄，擋不住有心人；見設計 §3） ----------
   掃 .py／.js／.mjs／.cjs：①保密模組名稱出現在 import／from／require／路徑字串 ②出現 core/ 路徑 ③sys.path／PYTHONPATH 動手腳。 */
function scanDir(dir) {
  const hits = [], names = PARAMS.secret_modules;
  const nameRe = names.map(n => n.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|');
  const ctx = new RegExp('(?:\\b(?:import|from|require|importlib|import_module|__import__|runpy|spawn|exec\\w*|path\\.\\w+|open|load)\\b[^\\n]*?|[\'"`/\\\\])(?<![A-Za-z0-9_])(' + nameRe + ')(?![A-Za-z0-9_])');
  const fileRe = new RegExp('(?<![A-Za-z0-9_])(' + nameRe + ')\\.(?:py|pyc|pyd|so|js|node)\\b');
  (function walk(d, rel) {
    for (const n of fs.readdirSync(d)) {
      if (n === 'work' && rel === '') continue;
      const p = path.join(d, n), r = rel ? rel + '/' + n : n, st = fs.lstatSync(p);
      if (st.isSymbolicLink()) { hits.push({ file: r, reason: '符號連結不允許' }); continue; }
      if (st.isDirectory()) { walk(p, r); continue; }
      if (!/\.(py|js|mjs|cjs|sh|command)$/i.test(n) || st.size > 2e6) continue;
      const lines = fs.readFileSync(p, 'utf8').split(/\r?\n/);
      lines.forEach((ln, i) => {
        const code = ln.replace(/^\s*(#|\/\/).*$/, '');
        let m;
        if ((m = fileRe.exec(code)) || (m = ctx.exec(code))) hits.push({ file: r, line: i + 1, reason: '提到保密模組「' + m[1] + '」' });
        else if (/(?:^|[^A-Za-z0-9_])core[\\/]/.test(code) || /['"`]core['"`]/.test(code)) hits.push({ file: r, line: i + 1, reason: '提到 App 的 core/ 資料夾' });
        else if (/\bsys\.path\.(?:insert|append|extend)\b|\bPYTHONPATH\b|\bNODE_PATH\b/.test(code)) hits.push({ file: r, line: i + 1, reason: '修改模組搜尋路徑' });
      });
    }
  })(dir, '');
  return hits;
}

/* ---------- manager ---------- */
function createManager(opt) {
  opt = opt || {};
  const home = opt.home, builtinDir = opt.builtinDir || null, root = path.join(home, 'plugins');
  const logErr = typeof opt.logErr === 'function' ? opt.logErr : () => {};
  const platform = opt.platform || process.platform, lang = opt.lang || 'zh-TW', appVersion = opt.appVersion || '';
  const safeMode = !!opt.safeMode;
  const stateFile = path.join(root, '_state.json');
  let REC = [], state = {}, loaded = false; const reported = new Set();
  const stats = {};   /* id → { runs:[{ms, ok, at}], fails, consecutive } */
  const running = new Map();   /* id → { ch, killed, queue:[] } */

  function loadState() { try { const s = readJson(stateFile); state = isObj(s) ? s : {}; } catch (e) { state = {}; } }
  function saveState() { try { writeAtomic(stateFile, JSON.stringify(state, null, 1)); } catch (e) { logErr('plugin:_state', '寫 _state.json 失敗：' + e.message); } }

  function loadOne(dir, builtin) {
    const name = path.basename(dir), rec = { id: name, dir, builtin: !!builtin, manifest: null, panel: null, errors: [], warnings: [], status: 'invalid', hash: '', granted: [], scan: [], enabled: false };
    let m;
    try { m = readJson(path.join(dir, 'plugin.json')); } catch (e) { rec.errors.push(tx('001', '讀不到 plugin.json：{e}', { e: e.message })); return rec; }
    const v = validateManifest(m, name); rec.errors.push(...v.errors); rec.warnings.push(...v.warnings);
    if (isObj(m) && typeof m.id === 'string') rec.id = m.id;
    if (v.errors.length) return rec;
    rec.manifest = m;
    if (m.app) { /* app 欄位：>=0.7 這種；只擋最小版本 */ const mm = /^>=\s*(\d+(?:\.\d+)*)/.exec(String(m.app)); if (mm && appVersion && cmpVer(appVersion, mm[1]) < 0) { rec.errors.push(tx('002', '需要 App {app}（目前 {cur}）', { app: m.app, cur: appVersion })); return rec; } }
    if (m.panel) {
      let pj; try { pj = readJson(path.join(dir, m.panel)); } catch (e) { rec.errors.push(tx('003', '讀不到 {f}：{e}', { f: m.panel, e: e.message })); return rec; }
      const pv = validatePanel(pj, m); rec.warnings.push(...pv.warnings);
      if (pv.errors.length) { rec.errors.push(...pv.errors); return rec; }
      rec.panel = pv.panel;
    }
    try { rec.hash = hashDir(dir); } catch (e) { rec.errors.push(tx('004', '算雜湊失敗：{e}', { e: e.message })); return rec; }
    if (m.level === 1) { rec.scan = scanDir(dir); if (rec.scan.length) { rec.status = 'blocked'; rec.errors.push(tx('005', '掃描擋下：{list}', { list: rec.scan.slice(0, 3).map(h => h.file + (h.line ? ':' + h.line : '') + ' ' + h.reason).join('；') })); return rec; } }
    const s = state[rec.id] || {};
    rec.granted = Array.isArray(s.granted) ? s.granted : [];
    if (builtin) { rec.granted = (m.permissions || []).slice(); rec.enabled = s.enabled !== false; rec.status = rec.enabled ? 'ok' : 'disabled'; return rec; }   /* 官方內建：跟 App 一起出貨、唯讀，不用同意 */
    if (!s.hash) { rec.status = 'needs_consent'; return rec; }
    if (s.hash !== rec.hash) { rec.status = 'changed'; rec.warnings.push(tx('006', '檔案跟同意時不一樣，需要重新允許')); return rec; }
    rec.enabled = !!s.enabled; rec.status = s.auto_disabled ? 'auto_disabled' : rec.enabled ? 'ok' : 'disabled';
    return rec;
  }
  function cmpVer(a, b) { const x = String(a).split('.').map(Number), y = String(b).split('.').map(Number); for (let i = 0; i < Math.max(x.length, y.length); i++) { const d = (x[i] || 0) - (y[i] || 0); if (d) return d < 0 ? -1 : 1; } return 0; }

  function scan() {
    loadState(); REC = []; loaded = true;
    const seen = new Set();
    const add = (dir, builtin) => {
      let ents = []; try { ents = fs.readdirSync(dir, { withFileTypes: true }); } catch (e) { return; }
      for (const d of ents) {
        if (!d.isDirectory() || d.name.startsWith('_') || d.name.startsWith('.')) continue;
        if (!builtin && safeMode) continue;
        const r = loadOne(path.join(dir, d.name), builtin);
        if (seen.has(r.id) && !r.errors.length) { r.errors.push(tx('007', 'id 重複：{id}', { id: r.id })); r.status = 'invalid'; }
        if (r.errors.length) { const k = r.id + '|' + r.hash + '|' + r.errors.join('；'); if (!reported.has(k)) { reported.add(k); logErr('plugin:' + r.id, r.errors.join('；')); } }   /* 同一個問題一次執行只記一次（面板每次打開都會重掃，不洗掉 errors.jsonl 的 20 筆） */
        seen.add(r.id); REC.push(r);
      }
    };
    if (builtinDir) add(builtinDir, true);
    add(root, false);
    return REC;
  }
  const get = id => { if (!loaded) scan(); return REC.find(r => r.id === id) || null; };
  const pub = r => ({ id: r.id, builtin: r.builtin, status: r.status, enabled: r.enabled, name: r.manifest ? r.manifest.name : r.id, version: r.manifest && r.manifest.version, level: r.manifest && r.manifest.level, slot: r.manifest && r.manifest.slot,
    icon: r.manifest && PARAMS.icons.includes(r.manifest.icon) ? r.manifest.icon : 'sliders', author: r.manifest && r.manifest.author, license: r.manifest && r.manifest.license, description: r.manifest && r.manifest.description,
    permissions: (r.manifest && r.manifest.permissions) || [], granted: r.granted, hasCode: !!(r.manifest && r.manifest.level >= 1), timeout_s: r.manifest && r.manifest.command ? r.manifest.command.timeout_s || L.timeout_default_s : null,
    verbs: r.manifest && r.manifest.command ? r.manifest.command.verbs : [], errors: r.errors, warnings: r.warnings, scan: r.scan, stats: statsOf(r.id) });
  function list() { if (!loaded) scan(); return REC.map(pub); }
  function panels(slot) { if (!loaded) scan(); return REC.filter(r => r.enabled && r.status === 'ok' && r.manifest.slot === slot && r.panel).map(r => Object.assign(pub(r), { panel: r.panel })); }

  /* ---------- 同意／啟用 ---------- */
  function consent(id, granted) {
    const r = get(id); if (!r) return { ok: false, error: tx('008', '找不到外掛 {id}', { id }) };
    if (r.errors.length || !r.manifest) return { ok: false, error: tx('009', '外掛有問題，不能啟用：{list}', { list: r.errors.join('；') }) };
    const want = r.manifest.permissions || []; granted = Array.isArray(granted) ? granted : want;
    for (const g of granted) if (!want.includes(g)) return { ok: false, error: tx('010', '權限 {g} 不在 plugin.json 宣告裡', { g }) };
    if (want.some(p => !granted.includes(p))) return { ok: false, error: tx('011', '要全部允許才能啟用（缺：{list}）', { list: want.filter(p => !granted.includes(p)).join('、') }) };
    state[r.id] = { enabled: true, hash: r.hash, granted, installed_at: new Date().toISOString(), source: r.builtin ? 'builtin' : 'local', fails: 0 };
    saveState(); scan(); return { ok: true };
  }
  function setEnabled(id, on) {
    const r = get(id); if (!r) return { ok: false, error: tx('008', '找不到外掛 {id}', { id }) };
    if (on && !r.builtin && (r.status === 'needs_consent' || r.status === 'changed')) return { ok: false, error: tx('012', '需要先同意（consent）'), need: 'consent' };
    if (on && r.errors.length) return { ok: false, error: r.errors.join('；') };
    const s = state[r.id] = Object.assign({}, state[r.id] || {}, { enabled: !!on }); if (on) { delete s.auto_disabled; s.fails = 0; if (stats[r.id]) stats[r.id].consecutive = 0; }
    saveState(); scan(); return { ok: true };
  }
  function remove(id) {
    const r = get(id); if (!r) return { ok: false, error: tx('008', '找不到外掛 {id}', { id }) }; if (r.builtin) return { ok: false, error: tx('013', '內建外掛不能刪（可以停用）') };
    stop(id); const real = fs.realpathSync(r.dir); if (path.dirname(real) !== fs.realpathSync(root)) return { ok: false, error: tx('014', '路徑不在 plugins/ 裡') };
    fs.rmSync(real, { recursive: true, force: true }); delete state[r.id]; saveState(); scan(); return { ok: true };
  }

  /* ---------- 匯入別人的外掛（資料夾或 .atroplugin＝zip）：先進 _draft 驗證，使用者按〔加入〕才搬到正式位置 ---------- */
  function importFrom(src) {
    try {
      const draftRoot = path.join(root, '_draft'); fs.mkdirSync(draftRoot, { recursive: true });
      let dir = src, tmp = null;
      if (fs.statSync(src).isFile()) {
        if (!src.endsWith(PARAMS.ids.archive_ext) && !src.endsWith('.zip')) return { ok: false, error: tx('015', '只收資料夾或 {ext}', { ext: PARAMS.ids.archive_ext }) };
        tmp = fs.mkdtempSync(path.join(draftRoot, '.x-')); dir = tmp;
        const r = platform === 'win32' ? cp.spawnSync(path.join(process.env.SystemRoot || 'C:\\Windows', 'System32', 'tar.exe'), ['-xf', src, '-C', tmp], { windowsHide: true }) : cp.spawnSync('unzip', ['-q', '-o', src, '-d', tmp]);
        if (r.status !== 0) { fs.rmSync(tmp, { recursive: true, force: true }); return { ok: false, error: tx('016', '解壓縮失敗') }; }
        const ents = fs.readdirSync(tmp).filter(n => n !== '__MACOSX'); if (ents.length === 1 && fs.statSync(path.join(tmp, ents[0])).isDirectory() && !fs.existsSync(path.join(tmp, 'plugin.json'))) dir = path.join(tmp, ents[0]);
      }
      let m; try { m = readJson(path.join(dir, 'plugin.json')); } catch (e) { if (tmp) fs.rmSync(tmp, { recursive: true, force: true }); return { ok: false, error: tx('017', '沒有 plugin.json') }; }
      if (!m || typeof m.id !== 'string' || !ID_RE.test(m.id)) { if (tmp) fs.rmSync(tmp, { recursive: true, force: true }); return { ok: false, error: tx('018', 'plugin.json 的 id 不合法') }; }
      const dst = path.join(draftRoot, m.id); fs.rmSync(dst, { recursive: true, force: true }); fs.cpSync(dir, dst, { recursive: true, verbatimSymlinks: true }); if (tmp) fs.rmSync(tmp, { recursive: true, force: true });
      const r = loadOne(dst, false); r.draft = true;
      return { ok: !r.errors.length, id: m.id, draft: pub(r), error: r.errors.join('；') || undefined };
    } catch (e) { return { ok: false, error: String(e.message || e) }; }
  }
  function draftAccept(id) {   /* 〔加入〕：_draft → 正式位置（不自動啟用，要再同意） */
    if (!ID_RE.test(id)) return tx('019', 'id 不合法');
    const src = path.join(root, '_draft', id), dst = path.join(root, id); if (!fs.existsSync(src)) return { ok: false, error: tx('020', '沒有這個草稿') };
    const r = loadOne(src, false); if (r.errors.length) return { ok: false, error: r.errors.join('；') };
    if (fs.existsSync(dst)) return { ok: false, error: tx('021', '已經有同 id 的外掛（先移除再加入）') };
    fs.renameSync(src, dst); scan(); return { ok: true, id };
  }
  function draftDiscard(id) { if (!ID_RE.test(id)) return { ok: false }; fs.rmSync(path.join(root, '_draft', id), { recursive: true, force: true }); return { ok: true }; }
  function drafts() {
    const out = []; let ents = []; try { ents = fs.readdirSync(path.join(root, '_draft'), { withFileTypes: true }); } catch (e) { return out; }
    for (const d of ents) if (d.isDirectory() && !d.name.startsWith('.')) { const r = loadOne(path.join(root, '_draft', d.name), false); out.push(Object.assign(pub(r), { panel: r.panel, draft: true })); }
    return out;
  }

  /* ---------- L1 執行器 ---------- */
  function statsOf(id) { const s = stats[id]; if (!s) return { runs: 0, last: [], max_ms: 0, fails: 0 }; return { runs: s.runs.length, last: s.runs.slice(-L.history), max_ms: Math.max(0, ...s.runs.map(r => r.ms)), fails: s.runs.filter(r => !r.ok).length }; }
  function note(id, ms, ok) { const s = stats[id] || (stats[id] = { runs: [], consecutive: 0 }); s.runs.push({ ms, ok, at: Date.now() }); if (s.runs.length > 50) s.runs.shift(); s.consecutive = ok ? 0 : s.consecutive + 1; return s.consecutive; }
  function killTree(ch) { try { if (platform === 'win32') cp.spawnSync('taskkill', ['/T', '/F', '/PID', String(ch.pid)], { windowsHide: true }); else process.kill(-ch.pid, 'SIGKILL'); } catch (e) { try { ch.kill('SIGKILL'); } catch (e2) {} } }
  function stop(id) { const q = running.get(id); if (!q) return { ok: true, running: false }; q.queue.splice(0).forEach(j => j.done({ ok: false, error: 'stopped', stopped: true })); if (q.cur) { q.cur.stopped = true; killTree(q.cur.ch); } return { ok: true, running: !!q.cur }; }
  function stopAll() { for (const id of [...running.keys()]) stop(id); }

  function cleanEnv(rec, extra) {
    const env = { PATH: process.env.PATH || '', HOME: process.env.HOME || process.env.USERPROFILE || '' };
    for (const k of ['LANG', 'LC_ALL', 'LC_CTYPE', 'TMPDIR', 'TEMP', 'TMP', 'SystemRoot', 'USERPROFILE', 'APPDATA', 'LOCALAPPDATA', 'COMSPEC', 'PATHEXT']) if (process.env[k]) env[k] = process.env[k];
    env.PYTHONUTF8 = '1'; env.PYTHONDONTWRITEBYTECODE = '1'; env.EDITDESK_PLUGIN_ID = rec.id;
    return Object.assign(env, extra || {});   /* 其餘（token、AI 金鑰、EDITDESK_*、PYTHONPATH）全部不給 */
  }
  /* 組出要執行的指令列：python 一律 -I（不讀使用者 site、不把目前目錄放進 sys.path）＋-X utf8；PYTHONPATH 清空；只額外放 plugin_sdk/ */
  function buildCmd(rec, verb) {
    const c = rec.manifest.command, file = path.join(rec.dir, c.run), sdk = opt.sdkDir || path.join(__dirname, '..', 'plugin_sdk');
    if (c.runtime === 'python') {   /* -I：不讀使用者 site／PYTHONPATH、不把目前目錄放進 sys.path；只由這段 bootstrap 額外放 plugin_sdk/（裡面只有 plugin_sdk.py）。core/ 不在路徑上 */
      const boot = 'import sys,runpy;sys.path.insert(0,sys.argv[1]);f=sys.argv[2];sys.argv=[f]+sys.argv[3:];runpy.run_path(f,run_name="__main__")';
      return { cmd: (typeof opt.python === 'function' ? opt.python() : opt.python) || (platform === 'win32' ? 'python' : 'python3'), args: ['-I', '-X', 'utf8', '-c', boot, sdk, file, verb], env: { EDITDESK_PLUGIN_SDK: sdk } };
    }
    return { cmd: opt.node || process.execPath, args: [file, verb], env: Object.assign({ EDITDESK_PLUGIN_SDK: sdk }, opt.node ? {} : { ELECTRON_RUN_AS_NODE: '1' }) };
  }
  function request(rec, verb, args, ctx) {
    ctx = ctx || {}; const perms = rec.granted, wd = workDir(rec, ctx.fingerprint);
    const req = { protocol: 1, verb, args: isObj(args) ? args : {}, app: { version: appVersion, lang: ctx.lang || lang, platform }, selection: ctx.selection || { clips: [], t: 0 }, work_dir: wd };
    if (perms.includes('project.read')) req.project = { kind: ctx.kind || null, dir: ctx.projectDir || null, snapshot: ctx.snapshot || null };
    if (perms.includes('media.read') && ctx.ffmpeg) req.tools = { ffmpeg: ctx.ffmpeg };
    return req;
  }
  function workDir(rec, fp) { const d = path.join(rec.dir, 'work', String(fp || 'default').replace(/[^A-Za-z0-9_.-]/g, '_').slice(0, 64)); return d; }

  function runNow(rec, verb, args, ctx, onProgress) {
    return new Promise(res => {
      const t0 = Date.now(), b = buildCmd(rec, verb), req = request(rec, verb, args, ctx), tmo = ((rec.manifest.command.timeout_s) || L.timeout_default_s) * 1000;
      try { fs.mkdirSync(req.work_dir, { recursive: true }); } catch (e) {}
      let ch; try { ch = cp.spawn(b.cmd, b.args, { cwd: rec.dir, env: cleanEnv(rec, b.env), stdio: ['pipe', 'pipe', 'pipe'], detached: platform !== 'win32', windowsHide: true }); }
      catch (e) { return res({ ok: false, error: tx('022', '啟動失敗：{e}', { e: e.message }), ms: 0 }); }
      const job = { ch, stopped: false }, q = running.get(rec.id); q.cur = job;
      let out = '', outBytes = 0, errLog = '', errBytes = 0, over = false, timedOut = false, fin = false, errBuf = '';
      const finish = r => { if (fin) return; fin = true; clearTimeout(tm); q.cur = null; r.ms = Date.now() - t0; r.log = errLog.slice(0, 4096); res(r); };
      const tm = setTimeout(() => { if (over) return; timedOut = true; killTree(ch); }, tmo);   /* winred：Windows taskkill（spawnSync）要 1 秒多，超量已在收＝不要再改判逾時 */
      ch.stdout.on('data', d => { outBytes += d.length; if (outBytes > L.stdout_max) { if (!over) { over = true; killTree(ch); } return; } out += d.toString('utf8'); });
      ch.stderr.on('data', d => { const s = d.toString('utf8'); errBuf += s; let i; while ((i = errBuf.indexOf('\n')) >= 0) { const ln = errBuf.slice(0, i); errBuf = errBuf.slice(i + 1); let pj = null; if (ln[0] === '{') { try { pj = JSON.parse(ln); } catch (e) {} } if (pj && typeof pj.progress === 'number') { try { onProgress && onProgress({ progress: clamp(pj.progress, 0, 1), text: typeof pj.text === 'string' ? pj.text.slice(0, 200) : '' }); } catch (e) {} } else if (errBytes < L.stderr_log_max) { errBytes += ln.length + 1; errLog += ln + '\n'; } } });
      ch.on('error', e => finish({ ok: false, error: tx('023', '執行失敗：{e}', { e: e.message }) }));
      ch.on('close', (code, sig) => {
        if (job.stopped) return finish({ ok: false, stopped: true, error: 'stopped' });
        if (timedOut) return finish({ ok: false, timeout: true, error: tx('024', '逾時（{s} 秒）', { s: tmo / 1000 }) });
        if (over) return finish({ ok: false, error: tx('025', '輸出超過 {mb} MB', { mb: L.stdout_max / 1048576 }) });
        let j; try { j = JSON.parse(out); } catch (e) { return finish({ ok: false, error: code ? tx('026', '外掛結束碼 {code}', { code: code + (sig ? '（' + sig + '）' : '') }) : tx('027', '外掛輸出不是 JSON') }); }
        if (!isObj(j)) return finish({ ok: false, error: tx('028', '外掛輸出要是 JSON 物件') });
        finish({ ok: j.ok !== false && !code, error: j.ok === false ? String(j.error || (j.errors && j.errors[0]) || tx('029', '外掛回報失敗')) : (code ? tx('026', '外掛結束碼 {code}', { code }) : undefined), message: j.message, ops: j.ops, items: j.items, errors: j.errors, warnings: j.warnings });
      });
      ch.stdin.on('error', () => {}); try { ch.stdin.end(JSON.stringify(req)); } catch (e) {}
    });
  }
  /* ops 驗證：只收 allowlist 指令＋參數型別；檔案參數必須在 work_dir 裡 */
  function checkOps(rec, ops, ctx) {
    const layout = (PARAMS.slots[rec.manifest.slot] || {}).layout, bad = [], good = [], wd = workDir(rec, (ctx || {}).fingerprint);
    for (const [i, o] of (Array.isArray(ops) ? ops : []).entries()) {
      if (!isObj(o) || typeof o.cmd !== 'string') { bad.push('ops[' + i + '] 格式錯'); continue; }
      if (!cmdAllowed(o.cmd, layout)) { bad.push('ops[' + i + ']：指令 ' + o.cmd + ' 不開放給外掛'); continue; }
      const a = isObj(o.args) ? o.args : {}, spec = layout === 'reel' ? PARAMS.cmds.reel[o.cmd].args : null;
      if (spec) {
        let msg = null;
        for (const k of Object.keys(a)) if (!(k in spec)) msg = '未知參數 ' + k;
        for (const [k, s] of Object.entries(spec)) {
          const v = a[k]; if (v === undefined) { if (s.required) msg = '缺參數 ' + k; continue; }
          if (s.type === 'number' && !(typeof v === 'number' && isFinite(v))) msg = k + ' 要是數字';
          else if (s.type === 'string' && typeof v !== 'string') msg = k + ' 要是字串';
          else if (s.type === 'array' && !Array.isArray(v)) msg = k + ' 要是陣列';
          else if (s.range && (v < s.range[0] || v > s.range[1])) msg = k + ' 超出 ' + s.range.join('～');
          else if (s.inside === 'work_dir' && !insideDir(v, wd)) msg = k + ' 必須在外掛的 work_dir 裡';
        }
        if (o.cmd === 'reel.set_param') { const P = PARAM_BY_PATH.get(a.path); if (!P || P.layout !== 'reel') msg = 'path 不在參數白名單'; }
        if (msg) { bad.push('ops[' + i + '] ' + o.cmd + '：' + msg); continue; }
      }
      good.push({ cmd: o.cmd, args: a });
    }
    return { ops: good, errors: bad };
  }
  function insideDir(file, dir) { try { const f = path.resolve(file), d = path.resolve(dir); if (!(f === d || f.startsWith(d + path.sep))) return false; const ex = (() => { try { fs.lstatSync(f); return true; } catch (e) { return false; } })(); const rf = ex ? fs.realpathSync(f) : f;   /* win1129e：懸空符號連結（目標不存在）lstat 看得到、existsSync 看不到＝以前當一般路徑放行；改成 realpath 失敗＝拒絕 */ return rf === d || rf.startsWith((fs.existsSync(d) ? fs.realpathSync(d) : d) + path.sep); } catch (e) { return false; } }

  function run(id, verb, args, ctx, onProgress) {
    const rec = get(id);
    if (!rec || !rec.manifest) return Promise.resolve({ ok: false, error: tx('008', '找不到外掛 {id}', { id }) });
    if (rec.status !== 'ok') return Promise.resolve({ ok: false, error: tx('030', '外掛目前不能用（{status}）', { status: rec.status }), status: rec.status });
    if (rec.manifest.level < 1) return Promise.resolve({ ok: false, error: tx('031', '這個外掛沒有指令') });
    if (!rec.manifest.command.verbs.includes(verb)) return Promise.resolve({ ok: false, error: tx('032', '沒有這個動詞：{verb}', { verb }) });
    if (!running.has(id)) running.set(id, { queue: [], cur: null });
    const q = running.get(id);
    return new Promise(done => {
      const job = { done, go: async () => {
        const r = await runNow(rec, verb, args, ctx, onProgress);
        if (!r.stopped) {
          const consec = note(id, r.ms, r.ok);
          if (!r.ok) { logErr('plugin:' + id, verb + '：' + r.error + (r.log ? '｜' + r.log.split('\n')[0].slice(0, 160) : '')); }
          if (!r.ok && consec >= L.auto_disable_after) { const s = state[id] = Object.assign({}, state[id] || {}, { enabled: false, auto_disabled: r.timeout ? 'timeout' : 'fail' }); saveState(); scan(); r.auto_disabled = true; logErr('plugin:' + id, '連續 ' + consec + ' 次失敗，已自動停用'); }
        }
        if (r.ok) { const ck = checkOps(rec, r.ops, ctx); r.ops = ck.ops; if (ck.errors.length) { r.warnings = (r.warnings || []).concat(ck.errors); logErr('plugin:' + id, '回的 ops 被擋：' + ck.errors.join('；')); } } else r.ops = [];
        done(r); next();
      } };
      const next = () => { if (q.cur) return; const j = q.queue.shift(); if (j) j.go(); };
      q.queue.push(job); next();
    });
  }

  return { scan, list, panels, get, consent, setEnabled, remove, importFrom, draftAccept, draftDiscard, drafts, run, stop, stopAll, checkOps, workDir: (id, fp) => { const r = get(id); return r ? workDir(r, fp) : null; }, root, safeMode,
    params: () => PARAMS, pickText: v => pickText(v, lang) };
}
module.exports = { setT, createManager, validateManifest, validatePanel, scanDir, hashDir, pickText, PARAMS, cmdAllowed };
