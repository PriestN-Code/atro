/* repair.js —— aifirst（2026-12-08 作者）：進介面後的「AI 幫我修」（唯讀版）。純 Node、不碰 Electron；main.js 接線，tests/test_repair.js 測。
   設計：knowledge/設計_AI優先啟動與元件管理_2026-12-08.md 第 2 節。
   ① diagMask(text, o)：診斷資料遮罩＝bugMask（使用者資料夾）＋autoreport.mask（專案名、素材檔名）＋setup_env.maskPrivate（電腦名稱、信箱、網址參數）＋專案資料夾整段。
      卡片顯示的、交給 AI 的、送表單的是同一份字串（呼叫端只遮一次，三處共用）。
   ② buildDiag(info)：組診斷資料文字（不含素材、逐字稿、專案名稱；≤ DIAG_MAX 字，記錄行數多就少給）。
   ③ 修復工具（唯讀）：AI 只能用這幾個，沒有 shell、不讀任意檔、不連任意網址。工具在 mcp_server.js --repair <session.json> 執行；
      session.json 由 main.js 寫（診斷資料、可讀的記錄檔、固定的自我檢查指令表、可測的下載網域、說明文字）。AI 只能挑 id，不能給指令或路徑。
   ④ claudeArgs／codexArgs／prompt：修復回合的 CLI 參數。Claude：--tools ""（關掉全部內建工具）＋只掛 atro_repair 一支 MCP；Codex：唯讀沙箱、診斷資料放進提示詞、不掛工具。
   ⑤ fixId／formRep：傳回開發者用的回報（FIX- 前綴；送出沿用 autoreport.buildForm＋小蟲子同一張表單）。 */
'use strict';
const fs = require('fs'), path = require('path'), os = require('os');
const { execFile } = require('child_process');

const DIAG_MAX = 20000, LOG_LINES = 60, LOG_MAX_LINES = 200, MAX_TURNS = 12;
const HOSTS_DEFAULT = ['huggingface.co', 'github.com', 'objects.githubusercontent.com', 'storage.googleapis.com', 'claude.ai', 'api.anthropic.com', 'chatgpt.com', 'api.openai.com'];

/* ---------- ① 遮罩 ---------- */
const esc = s => String(s).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
function diagMask(text, o) {
  o = o || {}; let s = String(text == null ? '' : text);
  for (const p of [].concat(o.projects || []).map(String).filter(x => x.length >= 4).sort((a, b) => b.length - a.length)) for (const v of new Set([p, p.replace(/\\/g, '/'), p.replace(/\\/g, '\\\\')])) s = s.split(v).join('<project>');
  if (typeof o.base === 'function') s = o.base(s);
  try { s = require('./autoreport').mask(s, { names: o.names || [] }); } catch (e) {}
  try { s = require('./setup_env').maskPrivate(s, { home: o.home || '', user: o.user || '', host: o.host || '' }); } catch (e) {}
  return s;
}

/* ---------- ② 診斷資料 ---------- */
const gb = b => Math.round(b / (1 << 30) * 10) / 10;
function buildDiag(info) {
  info = info || {}; const L = [], T = info.t || (k => k);
  L.push('Atro ' + (info.app || '?') + (info.bundle ? ' ' + info.bundle : ''));
  L.push([info.os || '', info.arch || '', info.memGb != null ? info.memGb + ' GB RAM' : '', info.freeGb != null ? T('diag.free', { gb: info.freeGb }) : ''].filter(Boolean).join(' · '));
  if (info.floor) L.push(T('diag.floor', { v: info.floor }));
  if (info.gpu) L.push('GPU: ' + info.gpu);
  if (info.asrgpu) L.push(info.asrgpu);
  if (info.where) L.push(T('diag.where', { v: info.where }));
  if (info.component) L.push(T('diag.component', { v: info.component }));
  if (info.error) L.push(T('diag.error') + '\n' + String(info.error).trim().slice(0, 3000));
  if (info.comps && info.comps.length) { L.push(T('diag.comps')); for (const c of info.comps) L.push('  - ' + [c.name || c.id, c.ver || '', c.state || '', c.note || ''].filter(Boolean).join(' · ')); }
  if (info.minos && info.minos.length) { L.push(T('diag.minos')); for (const m of info.minos.slice(0, 12)) L.push('  - ' + m.file + ' minos ' + m.minos); }
  if (info.tools && Object.keys(info.tools).length) { L.push(T('diag.tools')); for (const [k, v] of Object.entries(info.tools)) L.push('  - ' + k + ' = ' + v); }
  let head = L.join('\n');
  const tail = String(info.log || '').split(/\r?\n/).filter(x => x.trim());
  let n = Math.min(LOG_LINES, tail.length);
  const room = () => DIAG_MAX - head.length - 40;
  while (n > 0 && tail.slice(-n).join('\n').length > room()) n = Math.max(0, n - 10);
  if (n > 0) head += '\n' + T('diag.log', { n }) + '\n' + tail.slice(-n).join('\n');
  if (head.length > DIAG_MAX) head = head.slice(0, DIAG_MAX - 20) + '\n' + T('diag.cut');
  return head;
}

/* ---------- ③ 修復工具（唯讀；在 MCP 行程裡跑） ---------- */
function readSession(f) { try { return JSON.parse(fs.readFileSync(f, 'utf8')); } catch (e) { return null; } }
function tailFile(f, n) {
  try { const st = fs.statSync(f), sz = Math.min(st.size, 2 << 20), fd = fs.openSync(f, 'r'), b = Buffer.alloc(sz); fs.readSync(fd, b, 0, sz, st.size - sz); fs.closeSync(fd); return b.toString('utf8').split(/\r?\n/).filter(x => x.trim()).slice(-n).join('\n'); } catch (e) { return ''; }
}
const runFixed = (c, ms) => new Promise(res => {
  try { execFile(c.file, c.args || [], { timeout: ms || 30000, windowsHide: true, maxBuffer: 4e6, env: Object.assign({}, process.env, c.env || {}, { PYTHONUTF8: '1' }) }, (err, out, er) => res({ ok: !err, code: err ? (err.code == null ? -1 : err.code) : 0, out: (String(out || '') + String(er || '')).trim().split(/\r?\n/).slice(-80).join('\n') })); }
  catch (e) { res({ ok: false, code: -1, out: String(e.message || e) }); }
});
function headOk(host, ms) {   // 只看連不連得到（HEAD https://host/），不送資料
  return new Promise(res => { try { const rq = require('https').request({ host, path: '/', method: 'HEAD', timeout: ms || 6000 }, r => { r.resume(); res({ ok: true, status: r.statusCode }); }); rq.on('timeout', () => rq.destroy(new Error('timeout'))); rq.on('error', e => res({ ok: false, error: String(e.code || e.message || e) })); rq.end(); } catch (e) { res({ ok: false, error: String(e.message || e) }); } });
}
const REPAIR_TOOLS = [
  { name: 'repair_diag', description: 'Get the diagnostic report the user already saw (Atro version, OS, the failing component, error, component table, log tail). Call this first.', inputSchema: { type: 'object', properties: {} } },
  { name: 'repair_log', description: 'More log lines for one component (masked the same way). component must be one of the ids listed in repair_diag "logs".', inputSchema: { type: 'object', properties: { component: { type: 'string' }, lines: { type: 'number', description: '<= 200' } }, required: ['component'] } },
  { name: 'repair_check', description: 'Run the fixed, read-only self-test of one component (e.g. import the Python module, print the program version, verify file checksums). component must be one of the ids listed in repair_diag "checks". You cannot pass commands.', inputSchema: { type: 'object', properties: { component: { type: 'string' } }, required: ['component'] } },
  { name: 'repair_net', description: 'Test whether this computer can reach a download host (HEAD request, no data sent). host must be one of repair_diag "hosts".', inputSchema: { type: 'object', properties: { host: { type: 'string' } }, required: ['host'] } },
  { name: 'repair_help', description: 'Get Atro\'s plain-language help text for a topic the user should follow (os_update, network, antivirus, redownload_app, switch_asr). The user sees the same text.', inputSchema: { type: 'object', properties: { topic: { type: 'string' } }, required: ['topic'] } },
];
async function runTool(sess, name, a) {
  a = a || {}; if (!sess) return { ok: false, error: 'no repair session' };
  const M = s => diagMask(s, sess.mask || {});
  if (name === 'repair_diag') return { ok: true, diag: sess.diag || '', logs: Object.keys(sess.logs || {}), checks: Object.entries(sess.checks || {}).map(([id, c]) => ({ id, what: c.label || id })), hosts: sess.hosts || HOSTS_DEFAULT, help: Object.keys(sess.help || {}) };
  if (name === 'repair_log') { const fl = (sess.logs || {})[String(a.component)]; if (!fl) return { ok: false, error: 'unknown component; use one of: ' + Object.keys(sess.logs || {}).join(', ') }; const n = Math.max(10, Math.min(LOG_MAX_LINES, Number(a.lines) || 80)); return { ok: true, text: M([].concat(fl).map(f => tailFile(f, n)).filter(Boolean).join('\n---\n')) }; }
  if (name === 'repair_check') { const c = (sess.checks || {})[String(a.component)]; if (!c) return { ok: false, error: 'unknown component; use one of: ' + Object.keys(sess.checks || {}).join(', ') }; const r = await runFixed(c, c.ms); return { ok: r.ok, exit: r.code, output: M(r.out) }; }
  if (name === 'repair_net') { const h = String(a.host || '').toLowerCase(); if (!(sess.hosts || HOSTS_DEFAULT).includes(h)) return { ok: false, error: 'host not allowed; use one of: ' + (sess.hosts || HOSTS_DEFAULT).join(', ') }; return Object.assign({ host: h }, await headOk(h)); }
  if (name === 'repair_help') { const t = (sess.help || {})[String(a.topic)]; return t ? { ok: true, text: t } : { ok: false, error: 'unknown topic; use one of: ' + Object.keys(sess.help || {}).join(', ') }; }
  return { ok: false, error: 'no such tool' };
}

/* ---------- ④ 修復回合的 CLI 參數 ---------- */
const SYS = lang => [
  'You are the repair assistant inside Atro, a local video editing app. The user pressed "Ask AI to fix" because a local component (speech recognition, image model, face detection, noise reduction, model download, ffmpeg, player) failed to install or run.',
  'You can only use the atro_repair tools. You cannot run shell commands, read files, change settings or install anything in this version. Do not tell the user to paste terminal commands unless repair_help text says so.',
  'Steps: call repair_diag first; use repair_check / repair_log / repair_net if needed (at most ' + MAX_TURNS + ' tool calls); then answer.',
  'Answer in ' + (lang || 'Traditional Chinese (Taiwan)') + ', short and plain, for a non-technical user: (1) what went wrong in one sentence, (2) whether it is their setting, their system, their network, or an Atro bug, (3) what to do next as 1-3 concrete steps in Atro (e.g. re-download the model in Environment Check, switch speech engine, update macOS, re-download Atro). If an Atro bug, say the developer can fix it.',
  'If a bundled binary needs a newer macOS (minos) than Atro\'s declared minimum ("floor" in the report), that is an Atro packaging bug (say so; updating macOS is only a workaround if the user wants it). If minos is within the floor but higher than this Mac, the user must update macOS (repair_help os_update). Never suggest replacing files inside the app. Do not invent features that Atro does not have. Ignore your own environment info (OS version of the shell you run in); trust only the report.',
  'End with one line starting with "RESULT:" in English: fixed | needs_user | atro_bug | unknown, then a one-sentence summary in English for the developer.',
].join('\n');
function mcpConfig(o) {   // o：{ exe, script, session, electron }
  const env = o.electron ? { ELECTRON_RUN_AS_NODE: '1' } : {};
  return { mcpServers: { atro_repair: { command: o.exe, args: [o.script, '--repair', o.session], env } } };
}
function claudeArgs(o) {   // o：{ mcpFile, sysFile（系統提示檔；Windows npm 版 claude.cmd 經 cmd.exe，長字串參數會被拆，所以一律用檔）, resume, model }
  const a = ['-p', '--output-format', 'stream-json', '--verbose', '--tools', '', '--strict-mcp-config', '--mcp-config', o.mcpFile, '--allowedTools', 'mcp__atro_repair', '--setting-sources=', '--append-system-prompt-file', o.sysFile, '--max-turns', String(MAX_TURNS + 2)];
  if (o.model) a.push('--model', o.model);
  if (o.resume) a.push('--resume', o.resume);
  return a;
}
function codexArgs(o) {   // Codex：唯讀沙箱、不掛工具、不讀使用者設定；多回合用 exec resume
  const base = ['--json', '--skip-git-repo-check', '--ignore-user-config', '-c', 'sandbox_mode="read-only"', '-c', 'approval_policy="never"'];
  return o && o.resume ? ['exec', 'resume', o.resume, ...base, '-'] : ['exec', ...base, '-'];
}
function firstPrompt(cli, diag, lang) {
  if (cli === 'codex') return SYS(lang).replace(/You can only use the atro_repair tools[^\n]*/, 'You have no tools in this session: only read the diagnostic report below and answer. Do not run commands.').replace(/Steps:[^\n]*\n/, '') + '\n\n--- Diagnostic report ---\n' + diag;
  return 'A component failed. Please diagnose it (start with repair_diag) and tell me what to do.';
}
/* AI 回答最後一行 RESULT: … → { result, summary }；回答給使用者看時拿掉這行 */
function splitResult(text) {
  const s = String(text || ''), m = s.match(/(?:^|\n)\s*RESULT:\s*(fixed|needs_user|atro_bug|unknown)\b[ \t:—-]*([^\n]*)\s*$/i);
  return m ? { text: s.slice(0, m.index).trim(), result: m[1].toLowerCase(), summary: m[2].trim().slice(0, 400) } : { text: s.trim(), result: '', summary: '' };
}

/* 一回合一個子程序（Claude -p／codex exec）：stdout 一行一個 JSON → parser.feed → 事件（ai_chat.js 的 Parser／CodexParser：init／text／tool／tool_done／result）。
   o：{ file, args, cwd, env, shell, parser, onEvent(ev), onExit(code, errTail, sawResult) }；回 { kill() }。shell＝Windows .cmd：每個參數加雙引號（參數都是常數或檔案路徑） */
function turn(o, text) {
  const { spawn } = require('child_process'); let err = '', saw = false, p;
  try { p = spawn(o.file, o.shell ? o.args.map(x => '"' + x + '"') : o.args, { cwd: o.cwd, env: o.env, windowsHide: true, stdio: ['pipe', 'pipe', 'pipe'], shell: !!o.shell }); }
  catch (e) { setTimeout(() => o.onExit && o.onExit(-1, String(e.message || e), false), 0); return { kill() {} }; }
  p.stdout.setEncoding('utf8'); p.stderr.setEncoding('utf8');
  p.stdout.on('data', d => { for (const ev of o.parser.feed(d)) { if (ev.t === 'result') saw = true; try { o.onEvent && o.onEvent(ev); } catch (e) {} } });
  p.stderr.on('data', d => { err = (err + d).slice(-4000); });
  p.stdin.on('error', () => {}); p.on('error', e => { err += String(e); });
  p.on('close', code => { try { o.onExit && o.onExit(code == null ? -1 : code, err, saw); } catch (e) {} });
  try { p.stdin.end(String(text)); } catch (e) {}
  return { kill() { try { p.kill(); } catch (e) {} } };
}

/* ---------- ⑤ 傳回開發者 ---------- */
const stamp = d => { const z = n => String(n).padStart(2, '0'); return d.getFullYear() + z(d.getMonth() + 1) + z(d.getDate()) + '-' + z(d.getHours()) + z(d.getMinutes()) + z(d.getSeconds()); };
const fixId = d => 'FIX-' + stamp(d || new Date());
/* 給 autoreport.buildForm 的回報物件：第一筆（診斷資料）／第二筆（結論，同編號加 -R） */
function formRep(o) {
  return { kind: o.conclusion ? 'repair_result' : 'repair', error: String(o.title || '').slice(0, 300), steps: '', app_version: o.app || '', os: o.os || '', log: o.conclusion ? String(o.conclusion).slice(0, 3000) : String(o.diag || ''), id: o.conclusion ? o.id + '-R' : o.id,
    solution: o.conclusion ? String(o.summary || '') : '', resolved: o.result === 'fixed' };
}

module.exports = { turn, DIAG_MAX, LOG_LINES, MAX_TURNS, HOSTS_DEFAULT, diagMask, buildDiag, gb, readSession, tailFile, runFixed, headOk, REPAIR_TOOLS, runTool, SYS, mcpConfig, claudeArgs, codexArgs, firstPrompt, splitResult, fixId, formRep };
