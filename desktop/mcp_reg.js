/* mcp_reg.js —— mcpauto（2026-12-09 作者）：安裝 Atro 時連動登記 Atro MCP 到 Claude Code／Codex。純 Node、不碰 Electron；main.js 接線，tests/test_mcpauto.js 測。
   啟動檔 <App 資料夾>/mcp/atro-mcp（Windows atro-mcp.cmd）：Atro 每次啟動重寫裡面的程式與 mcp_server.js 位置，登記只指向它（App 搬家／更新不失效）。
   只動名叫 atro 而且指向我們的那一筆：別人寫的同名項不覆蓋、不移除（回 'other'）；設定檔讀不懂就整個不動（'invalid'）。寫入前把原檔備份到 <App 資料夾>/mcp/backup。
   Claude Code：~/.claude.json（有 CLAUDE_CONFIG_DIR 就在它裡面）的 user 層 mcpServers.atro；直接改 JSON，不叫 claude 指令（沒裝在 PATH 也能用、每次啟動可重驗）。
   Codex：~/.codex/config.toml（CODEX_HOME）的 [mcp_servers.atro]；只在檔尾加／只刪自己那一段，其他行原封不動。 */
'use strict';
const fs = require('fs'), path = require('path'), os = require('os');
const { execFile } = require('child_process');
const NAME = 'atro', KEEP = 5;

function paths(o) {
  o = o || {}; const home = o.userHome || os.homedir(), env = o.env || {};
  return { claude: path.join(env.CLAUDE_CONFIG_DIR || home, '.claude.json'), claudeDir: env.CLAUDE_CONFIG_DIR || path.join(home, '.claude'),
    codex: path.join(env.CODEX_HOME || path.join(home, '.codex'), 'config.toml') };
}

/* ---------- 啟動檔 ---------- */
const launcherPath = (appHome, platform) => path.join(appHome, 'mcp', platform === 'win32' ? 'atro-mcp.cmd' : 'atro-mcp');
const shq = s => "'" + String(s).replace(/'/g, "'\\''") + "'";
function launcherText(o) {   // o：{ appHome, exe, script, appBundle, platform }
  if (o.platform === 'win32') {
    const q = s => String(s).replace(/%/g, '%%');
    return ['@echo off', 'rem Atro MCP（Atro 每次啟動會重寫這個檔）', 'chcp 65001 >nul', 'set "ELECTRON_RUN_AS_NODE=1"', 'set "ATRO_MCP_HOME=' + q(o.appHome) + '"',
      ...(o.appBundle ? ['if not defined ATRO_APP set "ATRO_APP=' + q(o.appBundle) + '"'] : []), '"' + q(o.exe) + '" "' + q(o.script) + '" %*', ''].join('\r\n');
  }
  return ['#!/bin/sh', '# Atro MCP（Atro 每次啟動會重寫這個檔）', 'EXE=' + shq(o.exe),
    '[ -x "$EXE" ] || { echo "Atro MCP: Atro was moved or removed. Open Atro once to repair." >&2; exit 1; }',
    'ATRO_MCP_HOME=' + shq(o.appHome), 'export ATRO_MCP_HOME',
    ...(o.appBundle ? ['ATRO_APP=${ATRO_APP:-' + shq(o.appBundle) + '}', 'export ATRO_APP'] : []),
    'ELECTRON_RUN_AS_NODE=1 exec "$EXE" ' + shq(o.script) + ' "$@"', ''].join('\n');
}
function writeLauncher(o) {
  const f = launcherPath(o.appHome, o.platform), s = launcherText(o);
  let old = null; try { old = fs.readFileSync(f, 'utf8'); } catch (e) {}
  if (old !== s) { fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f + '.tmp', s, { mode: 0o755 }); fs.renameSync(f + '.tmp', f); }
  try { fs.chmodSync(f, 0o755); } catch (e) {}
  return f;
}
/* 自我檢查：啟動檔跑 mcp_server.js --selftest（不連 App、不開視窗）→ 印一行 atro-mcp ok */
function check(launcher, platform, ms) {
  return new Promise(res => {
    const win = platform === 'win32';
    try { execFile(win ? 'cmd' : launcher, win ? ['/d', '/c', launcher, '--selftest'] : ['--selftest'], { timeout: ms || 20000, windowsHide: true },
      (err, out, er) => { const ok = !err && /atro-mcp ok/.test(String(out)); res({ ok, error: ok ? '' : (String(er || '').trim() || String((err && err.message) || out || 'no output')).slice(-600) }); }); }
    catch (e) { res({ ok: false, error: String(e.message || e) }); }
  });
}

/* ---------- 共用 ---------- */
const entryFor = (launcher, platform) => platform === 'win32' ? { command: 'cmd', args: ['/c', launcher] } : { command: launcher, args: [] };
const isLauncherName = p => /[\\/]mcp[\\/]atro-mcp(\.cmd)?$/i.test(p);
/* 'ours'＝指向這個啟動檔；'stale'＝指向某個已經不存在的 Atro 啟動檔（App 資料夾搬過）；'other'＝別人的 */
function whose(command, args, launcher) {
  const t = /^cmd(\.exe)?$/i.test(String(command || '')) ? String((args || [])[1] || '') : String(command || '');
  if (t === launcher) return 'ours';
  if (isLauncherName(t) && !fs.existsSync(t)) return 'stale';
  return 'other';
}
function readText(f) { try { return { text: fs.readFileSync(f, 'utf8') }; } catch (e) { return e.code === 'ENOENT' ? { text: null } : { error: String(e.message || e) }; } }
function backup(f, text, dir) {
  fs.mkdirSync(dir, { recursive: true });
  const base = path.basename(f).replace(/^\./, ''), d = new Date().toISOString().replace(/[-:]/g, '').replace('T', '-').replace('.', '').replace('Z', '');
  let to = path.join(dir, base + '.' + d + '.bak'), n = 1; while (fs.existsSync(to)) to = path.join(dir, base + '.' + d + '-' + (n++) + '.bak');
  fs.writeFileSync(to, text, { mode: 0o600 });
  const all = fs.readdirSync(dir).filter(x => x.startsWith(base + '.') && x.endsWith('.bak')).sort();
  for (const x of all.slice(0, Math.max(0, all.length - KEEP))) { try { fs.unlinkSync(path.join(dir, x)); } catch (e) {} }
}
/* 備份 → 暫存檔 → 改名；沿用原檔權限，symlink（dotfiles）寫進本尊。寫之前原檔被別的程式改過就放棄（下次啟動再來） */
function save(f, before, after, backupDir) {
  let real = f, mode = 0o600; try { real = fs.realpathSync(f); mode = fs.statSync(real).mode & 0o777; } catch (e) {}
  if (before != null) backup(f, before, backupDir);
  fs.mkdirSync(path.dirname(real), { recursive: true });
  const tmp = real + '.atro-' + process.pid + '.tmp'; fs.writeFileSync(tmp, after, { mode }); try { fs.chmodSync(tmp, mode); } catch (e) {}
  if (readText(real).text !== before) { fs.unlinkSync(tmp); throw new Error('changed while writing'); }
  fs.renameSync(tmp, real);
}

/* ---------- Claude Code ---------- */
function claudeParse(text) {
  if (text == null) return { obj: {} };
  try { const o = JSON.parse(text); const ok = x => x && typeof x === 'object' && !Array.isArray(x); return ok(o) && (o.mcpServers === undefined || ok(o.mcpServers)) ? { obj: o } : { bad: true }; } catch (e) { return { bad: true }; }
}
/* 回 st：registered（指向我們）｜none｜other｜invalid；on 給 true／false 才寫，undefined＝只看 */
function claude(file, launcher, on, backupDir, platform) {
  const r = readText(file); if (r.error) return { st: 'invalid', error: r.error };
  const p = claudeParse(r.text); if (p.bad) return { st: 'invalid' };
  const o = p.obj, cur = o.mcpServers && o.mcpServers[NAME], w = cur ? whose(cur.command, cur.args, launcher) : '';
  if (w === 'other') return { st: 'other' };
  const write = () => save(file, r.text, JSON.stringify(o, null, 2) + (r.text == null || r.text.endsWith('\n') ? '\n' : ''), backupDir);
  if (on === true && w !== 'ours') { o.mcpServers = o.mcpServers || {}; o.mcpServers[NAME] = Object.assign({ type: 'stdio' }, entryFor(launcher, platform), { env: {} }); write(); return { st: 'registered', changed: true }; }
  if (on === false && w) { delete o.mcpServers[NAME]; write(); return { st: 'none', changed: true }; }
  return { st: w === 'ours' ? 'registered' : 'none' };
}

/* ---------- Codex（TOML 只做行級處理） ---------- */
/* 每一行標記是不是「最外層的開頭」（不在多行字串、多行陣列／inline table 裡）；字串沒收尾＝讀不懂 */
function scan(lines) {
  let ml = '', depth = 0; const top = [];
  for (const line of lines) {
    top.push(!ml && depth === 0);
    for (let i = 0; i < line.length; i++) {
      if (ml) { if (ml === '"""' && line[i] === '\\') { i++; continue; } if (line.startsWith(ml, i)) { i += 2; while (line[i + 1] === ml[0]) i++; ml = ''; } continue; }
      const c = line[i];
      if (c === '#') break;
      if (line.startsWith('"""', i) || line.startsWith("'''", i)) { ml = line.slice(i, i + 3); i += 2; continue; }
      if (c === '"' || c === "'") { let j = i + 1; while (j < line.length && line[j] !== c) j += c === '"' && line[j] === '\\' ? 2 : 1; if (j >= line.length) return null; i = j; continue; }
      if (c === '[' || c === '{') depth++; else if (c === ']' || c === '}') depth--;
    }
  }
  return ml || depth !== 0 ? null : top;
}
const KEY = '(?:[A-Za-z0-9_-]+|"[^"]*"|\'[^\']*\')';
const splitKey = s => (s.match(new RegExp(KEY, 'g')) || []).map(k => k.replace(/^["']|["']$/g, ''));
const HEADER = new RegExp('^\\s*\\[\\[?\\s*(' + KEY + '(?:\\s*\\.\\s*' + KEY + ')*)\\s*\\]\\]?\\s*(?:#.*)?$');
const ASSIGN = new RegExp('^\\s*(' + KEY + '(?:\\s*\\.\\s*' + KEY + ')*)\\s*=\\s*(.*)$');
function tomlString(v) {
  let m = /^"((?:[^"\\]|\\.)*)"/.exec(v); if (m) { try { return JSON.parse('"' + m[1] + '"'); } catch (e) { return m[1]; } }
  m = /^'([^']*)'/.exec(v); return m ? m[1] : '';
}
/* → { lines, sections:[{from,to}]（我們那段與子段）, command, args, foreign（用別種寫法定義了 atro，不能再加一段） } */
function codexParse(text) {
  const lines = String(text || '').split('\n'), top = scan(lines.map(l => l.replace(/\r$/, ''))); if (!top) return null;
  const heads = []; lines.forEach((l, i) => { const m = top[i] && HEADER.exec(l.replace(/\r$/, '')); if (m) heads.push({ i, key: splitKey(m[1]) }); });
  const out = { lines, sections: [], command: '', args: [], foreign: false };
  const isOurs = k => k[0] === 'mcp_servers' && k[1] === NAME;
  heads.forEach((h, n) => {
    if (!isOurs(h.key)) return;
    let to = n + 1 < heads.length ? heads[n + 1].i : lines.length;
    while (to > h.i + 1 && /^\s*(#.*)?$/.test(lines[to - 1].replace(/\r$/, ''))) to--;   // 尾端的空行／註解是下一段的
    out.sections.push({ from: h.i, to, main: h.key.length === 2 });
  });
  let table = [];
  lines.forEach((raw, i) => {
    if (!top[i]) return; const l = raw.replace(/\r$/, ''), h = HEADER.exec(l); if (h) { table = splitKey(h[1]); return; }
    const m = ASSIGN.exec(l); if (!m) return; const full = table.concat(splitKey(m[1]));
    if (isOurs(table)) { if (table.length === 2 && m[1] === 'command') out.command = tomlString(m[2]); if (table.length === 2 && m[1] === 'args') out.args = (m[2].match(/"(?:[^"\\]|\\.)*"|'[^']*'/g) || []).map(tomlString); return; }
    if (isOurs(full) || (full.length === 1 && full[0] === 'mcp_servers')) out.foreign = true;
  });
  return out;
}
const tq = s => JSON.stringify(String(s));
function codex(file, launcher, on, backupDir, platform) {
  const r = readText(file); if (r.error) return { st: 'invalid', error: r.error };
  const p = codexParse(r.text); if (!p) return { st: 'invalid' };
  if (p.foreign) return { st: 'other' };
  const has = p.sections.length > 0, w = has ? whose(p.command, p.args, launcher) : '';
  if (w === 'other') return { st: 'other' };
  const eol = /\r\n/.test(r.text || '') ? '\r\n' : '\n';
  const strip = () => {
    const lines = p.lines.slice();
    for (const s of p.sections.slice().reverse()) {
      let from = s.from, n = s.to - s.from;
      if (from > 0 && lines[from - 1].trim() === '' && (from + n >= lines.length || lines[from + n].trim() === '')) { from--; n++; }   // 連同我們加的那行空行
      lines.splice(from, n);
    }
    let t = lines.join('\n'); if (t && !t.endsWith('\n') && (r.text || '').endsWith('\n')) t += eol; return t;
  };
  const block = () => { const e = entryFor(launcher, platform); return ['[mcp_servers.' + NAME + ']', 'command = ' + tq(e.command), ...(e.args.length ? ['args = [' + e.args.map(tq).join(', ') + ']'] : [])].join(eol) + eol; };
  if (on === true && w !== 'ours') {
    let t = has ? strip() : (r.text || '');
    if (t && !t.endsWith('\n')) t += eol;
    save(file, r.text, t + (t.trim() ? eol : '') + block(), backupDir); return { st: 'registered', changed: true };
  }
  if (on === false && has) { save(file, r.text, strip(), backupDir); return { st: 'none', changed: true }; }
  return { st: w === 'ours' ? 'registered' : 'none' };
}

/* ---------- 兩邊一起 ---------- */
/* o：{ on: true|false|undefined（只看）, userHome, env, appHome, platform, present:{claude,codex}（有沒有裝；設定檔／資料夾在也算） }
   回 { claude:{st,…}, codex:{st,…} }；st 多兩種：absent（這台沒裝）、error（寫不進去） */
function sync(o) {
  const P = paths(o), platform = o.platform || process.platform, launcher = launcherPath(o.appHome, platform), dir = path.join(o.appHome, 'mcp', 'backup');
  const here = { claude: !!(o.present && o.present.claude) || fs.existsSync(P.claude) || fs.existsSync(P.claudeDir), codex: !!(o.present && o.present.codex) || fs.existsSync(path.dirname(P.codex)) };
  const one = (id, fn) => { if (!here[id]) return { st: 'absent', file: P[id] }; try { return Object.assign({ file: P[id] }, fn(P[id], launcher, o.on, dir, platform)); } catch (e) { return { st: 'error', file: P[id], error: String(e.message || e) }; } };
  return { claude: one('claude', claude), codex: one('codex', codex) };
}

module.exports = { NAME, paths, launcherPath, launcherText, writeLauncher, check, entryFor, whose, claude, codex, codexParse, sync };
