#!/usr/bin/env node
/* Atro MCP 伺服器（2026-12-05）：把編輯器的指令登錄表（desktop/commands.js）經本機 ai hook server（<HOME>/logs/ai_hooks.json：127.0.0.1＋token，同 desktop/cli.js）
   包成 stdio MCP，外部終端 AI（Claude Code／Codex／Cursor）可直接操作開著的 Atro。沒有相依套件：MCP 的 stdio 傳輸＝每行一個 JSON-RPC 2.0 訊息，自己實作。
   工具：atro_status／atro_list_commands／atro_run_command／atro_screenshot／atro_tutor／atro_point。資源：atro://guide/operation、atro://guide/tutor-cards、atro://commands、atro://memory/rules（唯讀的「我的規則」；外部 AI 不能寫規則，沒有寫入工具）。
   沒開先開、有開就連（ai_hooks.json 可能是舊的 → 一定 ping 驗證）；只動開著的專案（沒有開／切／刪專案的工具）；破壞性指令由 App 跳確認視窗（政策在 App 端：main.js /mcp/run）。
   安裝（Claude Code）：claude mcp add atro -- node <Atro 資料夾>/desktop/mcp_server.js；打包版見 README「Atro MCP」。環境變數：EDITDESK_HOME（同 cli.js）、ATRO_APP（App 路徑）、ATRO_MCP_LAUNCH（自訂啟動指令，測試用）。 */
const fs = require('fs'), path = require('path'), os = require('os'), http = require('http'), { spawn } = require('child_process');
const POL = require('./mcp_policy'), MEM = require('./memory');
const VERSION = '1.0.0', PROTOS = ['2025-06-18', '2025-03-26', '2024-11-05'];
const home = () => process.env.EDITDESK_HOME || process.env.ATRO_MCP_HOME || require('./home_migrate').defaultDir({ base: process.platform === 'darwin' ? path.join(os.homedir(), 'Library', 'Application Support') : (process.env.APPDATA || path.join(os.homedir(), 'AppData', 'Roaming')) });
const sleep = ms => new Promise(r => setTimeout(r, ms));
function endpoint() {
  let s = ''; try { s = fs.readFileSync(path.join(home(), 'logs', 'ai_hooks.json'), 'utf8'); } catch (e) { return null; }
  const m = /127\.0\.0\.1:(\d+)\/ai\/\w+\?t=([0-9a-f]+)/.exec(s); return m ? { port: Number(m[1]), tok: m[2] } : null;
}
function call(ep, p, body, ms) {
  return new Promise((res, rej) => {
    const data = Buffer.from(JSON.stringify(body || {}), 'utf8');
    const rq = http.request({ host: '127.0.0.1', port: ep.port, path: p + '?t=' + ep.tok, method: 'POST', headers: { 'content-type': 'application/json', 'content-length': data.length }, timeout: ms || 130000 }, rs => {
      let b = ''; rs.setEncoding('utf8'); rs.on('data', d => { b += d; }); rs.on('end', () => { try { res(JSON.parse(b)); } catch (e) { rej(new Error('App 回應不是 JSON：' + b.slice(0, 200))); } });
    });
    rq.on('timeout', () => rq.destroy(new Error('逾時'))); rq.on('error', rej); rq.end(data);
  });
}
const ping = async ep => { try { const r = await call(ep, '/mcp/ping', {}, 4000); return r && r.ok ? r : null; } catch (e) { return null; } };
function launchApp() {
  const sh = process.env.ATRO_MCP_LAUNCH; let cmd, args;
  if (sh) { cmd = process.platform === 'win32' ? 'cmd' : '/bin/sh'; args = process.platform === 'win32' ? ['/c', sh] : ['-c', sh]; }
  else if (process.env.ATRO_APP) { if (process.platform === 'darwin' && /\.app\/?$/.test(process.env.ATRO_APP)) { cmd = 'open'; args = ['-a', process.env.ATRO_APP]; } else { cmd = process.env.ATRO_APP; args = []; } }
  else if (process.platform === 'darwin') { cmd = 'open'; args = ['-a', 'Atro']; }
  else if (process.platform === 'win32') { const exe = path.join(process.env.LOCALAPPDATA || '', 'Programs', 'Atro', 'Atro.exe'); if (!fs.existsSync(exe)) return false; cmd = exe; args = []; }
  else return false;
  const env = Object.assign({}, process.env); delete env.ELECTRON_RUN_AS_NODE; delete env.ATRO_MCP_HOME;   // 啟動檔用 ELECTRON_RUN_AS_NODE 跑這支；帶下去叫起來的 App 會變成 node、開不了視窗
  try { const c = spawn(cmd, args, { detached: true, stdio: 'ignore', env }); c.on('error', () => {}); c.unref(); return true; } catch (e) { return false; }
}
/* 連線：有開就連；沒開就開，等到 hook server 通為止（最多 waitMs） */
async function ensureApp(waitMs) {
  waitMs = waitMs || Number(process.env.ATRO_WAIT_MS) || 90000;
  let ep = endpoint(), st = ep && await ping(ep); if (st) return { ep, st, launched: false };
  if (!launchApp()) return { error: 'no_app', message: '找不到 Atro，也無法自動啟動。請先安裝並打開 Atro（或設環境變數 ATRO_APP 指到程式）。' };
  const t0 = Date.now();
  while (Date.now() - t0 < waitMs) { await sleep(700); ep = endpoint(); st = ep && await ping(ep); if (st) return { ep, st, launched: true }; }
  return { error: 'no_app', message: 'Atro 已嘗試啟動，但 ' + Math.round(waitMs / 1000) + ' 秒內沒有就緒。請確認 Atro 能正常開啟後再試。' };
}
/* ---------- 資源（AI 操作指南、教學卡） ---------- */
function knowDir() {
  for (const d of [path.join(__dirname, '..', 'knowledge'), path.join(__dirname, '..', 'workspace', 'knowledge'), path.join(__dirname, '..', '..', 'workspace', 'knowledge')]) if (fs.existsSync(path.join(d, 'AI操作指南.md'))) return d;
  return '';
}
const readGuide = f => { const d = knowDir(); if (!d) return null; try { return fs.readFileSync(path.join(d, f), 'utf8').replace(/\{app\}/g, 'Atro'); } catch (e) { return null; } };
const RESOURCES = [
  { uri: 'atro://guide/operation', name: 'AI 操作指南', description: '操作 Atro 的流程、規則與注意事項（先讀這份）', mimeType: 'text/markdown', read: () => readGuide('AI操作指南.md') },
  { uri: 'atro://guide/tutor-cards', name: 'AI 教學卡', description: '畫面目標 id（atro_point 用）與常見問題的步驟卡', mimeType: 'text/markdown', read: () => readGuide('AI教學卡.md') },
  { uri: 'atro://memory/rules', name: '我的規則（唯讀）', description: '使用者教過 AI 的做法偏好；動手前先讀，照著做。只能讀，外部 AI 不能寫', mimeType: 'text/markdown', read: rulesText },
  { uri: 'atro://commands', name: '指令清單', description: '目前可用的指令（含風險等級 read／edit／danger／appConfirm）；需要 Atro 開著', mimeType: 'application/json', read: async () => { const r = await listCommands(); return JSON.stringify(r, null, 1); } },
];
/* 我的規則（唯讀）：同內建 AI 的規則段（memory.promptSection：範圍符合目前版面、≤2,500 字）；不為了讀規則去開 App，沒開就只帶範圍 all */
async function rulesText() {
  const st = MEM.store(path.join(home(), 'memory')).load(); if (!st.on) return '使用者把「我的規則」總開關關了：不要照規則做，也不要記錄。（外部 AI 不能寫規則；要記住做法，請使用者在 Atro 右欄「AI 記得的事」面板自己新增。）';
  let layout = ''; const ep = endpoint(), p = ep && await ping(ep); if (p && p.project) layout = p.freeEdit ? 'reel' : (p.layout === 'reel' ? 'reel' : 'talk');
  const sec = MEM.promptSection(st, layout);
  return (sec || '使用者還沒有任何規則（沒有教過 AI 的做法）。') + '\n\n（唯讀：外部 AI 不能寫入規則；使用者要你記住某個做法時，請他到 Atro 右欄「AI 記得的事」面板自己新增。）';
}
const FREE_NOTE = '目前是影片剪輯版面（正片／Reel／子專案）：外部 AI 在這裡只能看狀態（atro_status／atro_tutor）、截圖（atro_screenshot）、在畫面上指位置（atro_point）；不能下剪輯指令（atro_list_commands／atro_run_command 會被拒絕）。要改剪輯請使用者自己操作，或請他切到訪談版面。';
/* ---------- 工具 ---------- */
const J = (o, isError) => ({ content: [{ type: 'text', text: JSON.stringify(o, null, 1) }], isError: !!isError });
async function listCommands(group) {
  const c = await ensureApp(); if (c.error) return { ok: false, code: c.error, error: c.message };
  const r = await call(c.ep, '/cmd/list', {}); if (!r || !Array.isArray(r.list)) return { ok: false, code: 'no_editor', error: (r && r.error) || '編輯器還沒開（請在 Atro 開一個專案）' };
  const list = POL.annotate(r.list).filter(x => !group || x.group === group);
  return { ok: true, count: list.length, commands: list.map(x => ({ id: x.id, group: x.group, label: x.label, desc: x.desc, params: x.params, enabled: x.enabled, risk: x.risk })) };
}
const idSchema = { type: 'string', description: '指令 id（atro_list_commands 查）' };
const TOOLS = [
  { name: 'atro_status', description: '看 Atro 現在的狀態：有沒有開、開著哪個專案、內建 AI 忙不忙。Atro 沒開會先把它打開。第一步先叫這個。', inputSchema: { type: 'object', properties: {} }, annotations: { readOnlyHint: true, openWorldHint: false },
    run: async () => { const c = await ensureApp(); if (c.error) return J({ ok: false, code: c.error, error: c.message }, true); return J({ ok: true, launched: c.launched, app: c.st.app, project: c.st.project, layout: c.st.layout, ai: c.st.ai, externalLock: c.st.ext, free: !!c.st.freeEdit, hint: c.st.project ? (c.st.freeEdit ? FREE_NOTE : '可以用 atro_list_commands 看有哪些指令；操作前先讀資源 atro://guide/operation。') + ' 先讀資源 atro://memory/rules（使用者的規則，動手前照做）。' : '還沒開專案：請使用者在 Atro 開一個專案（這個 MCP 不開／切／刪專案）。' }); } },
  { name: 'atro_list_commands', description: '列出編輯器現在可用的指令（id、參數、是否可執行、風險等級 risk：read／edit／danger／appConfirm）。danger 會跳確認視窗給使用者按。', inputSchema: { type: 'object', properties: { group: { type: 'string', description: '只看某個群組，例如 clip、track、flow' } } }, annotations: { readOnlyHint: true, openWorldHint: false },
    run: async a => { const r = await listCommands(a && a.group); return J(r, !r.ok); } },
  { name: 'atro_run_command', description: '執行一個編輯器指令（一次一個）。只動 Atro 現在開著的專案。破壞性指令（risk＝danger）會在 Atro 跳視窗請使用者確認，拒絕會回 code＝denied；流程類（flow.*）會在 Atro 開確認視窗等使用者按開始。內建 AI 忙時會被擋（code＝ai_busy）。', inputSchema: { type: 'object', properties: { id: idSchema, args: { type: 'object', description: '指令參數（依 atro_list_commands 的 params）', additionalProperties: true }, project: { type: 'string', description: '選填護欄：預期的專案資料夾名稱或路徑；與目前開著的不同就拒絕' } }, required: ['id'] }, annotations: { readOnlyHint: false, destructiveHint: true, idempotentHint: false, openWorldHint: false },
    run: async a => { a = a || {}; if (!a.id || typeof a.id !== 'string') return J({ ok: false, code: 'bad_args', error: '缺 id' }, true);
      const c = await ensureApp(); if (c.error) return J({ ok: false, code: c.error, error: c.message }, true);
      let r; try { r = await call(c.ep, '/mcp/run', { id: a.id, args: a.args && typeof a.args === 'object' ? a.args : {}, project: a.project || '' }, 150000); } catch (e) { return J({ ok: false, code: 'no_app', error: 'Atro 沒有回應：' + String(e.message || e) }, true); }
      return J(r, !(r && r.ok)); } },
  { name: 'atro_screenshot', description: '截 Atro 編輯器現在的畫面（PNG）。', inputSchema: { type: 'object', properties: {} }, annotations: { readOnlyHint: true, openWorldHint: false },
    run: async () => { const c = await ensureApp(); if (c.error) return J({ ok: false, code: c.error, error: c.message }, true);
      const f = path.join(os.tmpdir(), 'atro_mcp_shot_' + process.pid + '.png'); const r = await call(c.ep, '/cmd/shot', { path: f });
      if (!r || !r.ok) return J({ ok: false, code: 'no_editor', error: (r && r.error) || '截圖失敗' }, true);
      try { const b = fs.readFileSync(f); fs.unlinkSync(f); return { content: [{ type: 'image', data: b.toString('base64'), mimeType: 'image/png' }, { type: 'text', text: JSON.stringify({ ok: true, page: r.page }) }] }; } catch (e) { return J({ ok: false, error: String(e.message || e) }, true); } } },
  { name: 'atro_tutor', description: '白話看目前專案做到哪（版面、機位、長度、流程進度、下一步建議）。', inputSchema: { type: 'object', properties: {} }, annotations: { readOnlyHint: true, openWorldHint: false },
    run: async () => { const c = await ensureApp(); if (c.error) return J({ ok: false, code: c.error, error: c.message }, true); const r = await call(c.ep, '/cmd/tutor', {}); return J(r, !(r && r.ok)); } },
  { name: 'atro_point', description: '在畫面上用假游標指給使用者看某個按鈕（教學用，不改任何東西）。目標 id 見資源 atro://guide/tutor-cards；target 填 "--list" 看現在找得到哪些。', inputSchema: { type: 'object', properties: { target: { type: 'string', description: '目標 id，例如 export、cat:cap；"--list" 列出、"--clear" 收掉' }, say: { type: 'string', description: '說明泡泡的文字' }, hold: { type: 'number', description: '停留秒數' } }, required: ['target'] }, annotations: { readOnlyHint: true, openWorldHint: false },
    run: async a => { a = a || {}; const c = await ensureApp(); if (c.error) return J({ ok: false, code: c.error, error: c.message }, true); const o = {}; if (a.target === '--list') o.list = true; else if (a.target === '--clear') o.clear = true; else o.target = String(a.target || ''); if (a.say) o.say = String(a.say); if (Number(a.hold) > 0) o.hold = Number(a.hold) * 1000; const r = await call(c.ep, '/cmd/point', o); return J(r, !(r && r.ok)); } },
];
/* ---------- 修復模式（aifirst 2026-12-08）：`mcp_server.js --repair <session.json>`＝只給 Atro 內建「AI 幫我修」回合用的五個唯讀工具（desktop/repair.js），
   不連編輯器、沒有資源、沒有任何會改東西的工具；session.json 由 Atro 主程序寫（診斷資料、可讀記錄、固定自我檢查、可測網域）。AI 只能挑 id。 */
const REPAIR_FILE = (() => { const i = process.argv.indexOf('--repair'); return i > 0 ? String(process.argv[i + 1] || '') : ''; })();
const REPAIR_TOOLS = REPAIR_FILE ? require('./repair').REPAIR_TOOLS.map(t => ({ name: t.name, description: t.description, inputSchema: t.inputSchema, annotations: { readOnlyHint: true, openWorldHint: false },
  run: async a => { const R = require('./repair'), r = await R.runTool(R.readSession(REPAIR_FILE), t.name, a); return J(r, !(r && r.ok)); } })) : null;
/* ---------- JSON-RPC ---------- */
const out = o => process.stdout.write(JSON.stringify(o) + '\n');
async function handle(m) {
  const { id, method, params } = m; const isReq = id !== undefined && id !== null;
  const ok = result => { if (isReq) out({ jsonrpc: '2.0', id, result }); }, bad = (code, message) => { if (isReq) out({ jsonrpc: '2.0', id, error: { code, message } }); };
  try {
    if (method === 'initialize') { const want = params && params.protocolVersion; return ok({ protocolVersion: PROTOS.includes(want) ? want : PROTOS[0], capabilities: { tools: { listChanged: false }, resources: { listChanged: false, subscribe: false } }, serverInfo: { name: 'atro', title: 'Atro', version: VERSION }, instructions: 'Atro 影片剪輯 App。先叫 atro_status（沒開會自動開），再讀資源 atro://memory/rules（使用者的規則）與 atro://guide/operation，用 atro_list_commands 找指令、atro_run_command 執行。只能動使用者在 Atro 開著的專案；破壞性指令會請使用者在 Atro 按確認。' }); }
    if (method === 'ping') return ok({});
    if (method === 'tools/list') return ok({ tools: (REPAIR_TOOLS || TOOLS).map(t => ({ name: t.name, description: t.description, inputSchema: t.inputSchema, annotations: t.annotations })) });
    if (method === 'tools/call') { const t = (REPAIR_TOOLS || TOOLS).find(x => x.name === (params || {}).name); if (!t) return bad(-32602, '沒有這個工具：' + (params || {}).name); let r; try { r = await t.run((params || {}).arguments || {}); } catch (e) { r = J({ ok: false, error: String((e && e.message) || e) }, true); } return ok(r); }
    if (method === 'resources/list') return ok({ resources: REPAIR_TOOLS ? [] : RESOURCES.map(r => ({ uri: r.uri, name: r.name, description: r.description, mimeType: r.mimeType })) });
    if (method === 'resources/templates/list') return ok({ resourceTemplates: [] });
    if (method === 'resources/read') { const r = !REPAIR_TOOLS && RESOURCES.find(x => x.uri === (params || {}).uri); if (!r) return bad(-32002, '沒有這個資源：' + (params || {}).uri); const text = await r.read(); if (text == null) return bad(-32002, '讀不到資源（找不到 knowledge 資料夾）：' + r.uri); return ok({ contents: [{ uri: r.uri, mimeType: r.mimeType, text }] }); }
    if (method === 'prompts/list') return ok({ prompts: [] });
    if (/^notifications\//.test(method || '')) return;
    return bad(-32601, '不支援的方法：' + method);
  } catch (e) { bad(-32603, String((e && e.message) || e)); }
}
function main() {
  let buf = ''; process.stdin.setEncoding('utf8');
  process.stdin.on('data', d => { buf += d; let i; while ((i = buf.indexOf('\n')) >= 0) { const line = buf.slice(0, i).trim(); buf = buf.slice(i + 1); if (!line) continue; let m; try { m = JSON.parse(line); } catch (e) { out({ jsonrpc: '2.0', id: null, error: { code: -32700, message: 'Parse error' } }); continue; } if (Array.isArray(m)) m.forEach(handle); else handle(m); } });
  process.stdin.on('end', () => setTimeout(() => process.exit(0), 200));
}
/* --selftest：啟動檔的自我檢查（環境檢查 MCP 列、AI 幫我修）；模組都載得到就印一行，不連 App */
if (require.main === module) { if (process.argv.includes('--selftest')) console.log('atro-mcp ok ' + VERSION + ' tools=' + TOOLS.length); else main(); }
module.exports = { handle, TOOLS, RESOURCES, endpoint, ensureApp, knowDir };
