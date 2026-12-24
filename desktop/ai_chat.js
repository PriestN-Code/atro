/* AI 對話模式（W12，2026-11-17 作者 #1／#4）：右欄改成聊天 App 式對話框，背後用 Claude Code 的非互動串流模式驅動
   claude -p --input-format stream-json --output-format stream-json --verbose --include-partial-messages --permission-prompt-tool stdio
   ＋跟終端機模式同一套 --permission-mode／--disallowedTools／--append-system-prompt／--mcp-config／--settings（hooks）。
   這個檔在主程序跑（main.js require）：
     Parser       把一行行 stream-json 轉成 UI 事件（text／tool／tool_done／ask／result／init／error），工具名稱翻成中文一行
     Chat         一個長駐的 claude 子程序：send 送使用者訊息、answer 回權限詢問（control_request can_use_tool）、interrupt、kill
     summary／suggestPrompt／parseSuggest  AI 主動建議：本機算專案狀態摘要（不花用量）→ 狀態變了才用短提示問一次 → 2～4 個中文建議
   評估：knowledge/AI對話框評估_2026-11-17.md。測試：desktop/chattest.js（夾具 desktop/fixtures/chat_*.jsonl、假 CLI desktop/fixtures/fake_claude.js）。 */
const fs = require('fs'), path = require('path'), os = require('os'), crypto = require('crypto');
const { spawn } = require('child_process');
const { rp } = require('./autosave');   // proj89 #7：短片專案檔新舊位置

/* ---------- 介面字串表（W12；1.0 前抽成單一語言檔）：鍵＝用途；{x}＝佔位符；註解＝顯示在哪、字數上限 ---------- */
const STR = {
  /* 右欄對話框「工具一行」（.tools li，單行截斷，建議 ≤30 字） */
  tool_read: '讀取 {f}', tool_edit: '修改 {f}', tool_write: '寫入 {f}', tool_search: '搜尋 {q}',
  tool_run_desc: '執行：{d}', tool_run: '執行指令', tool_edit_multi: '修改 {n} 處{f}',
  /* 白話動作（asked 卡片標題「AI 想要：{what}」與工具一行共用，≤16 字）：流程步驟／本軟體腳本／編輯器指令 */
  step_rescan: '重新分析素材', step_analyze: '重新分析素材', step_arrange: '自動排片', step_sync: '對齊素材', step_cam_check: '檢查機位', step_transcript: '產生逐字稿', step_cleanup: '清掉贅字', step_cuts: '找停頓剪點', step_switch: '切換機位', step_apply_cuts: '套用剪輯', step_project: '匯出剪輯軟體檔', step_mp4: '輸出 MP4',
  step_other: '執行流程步驟「{step}」', pipe_all: '跑完整剪輯流程', pipe_list: '查看流程進度', pipe_continue: '繼續流程',
  py_run_pipeline: '執行剪輯流程', py_apply_cuts: '套用剪輯', py_reel_edit: '修改影片剪輯', py_reel_render: '輸出短片', py_reel_data: '重新讀取素材資料', py_reel_asr: '辨識影片剪輯字幕', py_reel_xml: '匯出影片剪輯專案檔', py_reel_text: '修改影片剪輯文字', py_reel_audio: '處理影片剪輯聲音',
  py_cam_assign: '指定素材機位', py_cam_override: '手動換機位', py_face_detect: '偵測人臉', py_beat_detect: '偵測音樂節拍', py_transcript_edit: '修改逐字稿', py_rename_speaker: '改講話者名稱', py_timeline_edit: '修改時間軸',
  py_new_project: '建立新專案', py_export_fcpxml: '匯出剪輯軟體檔', py_export_pr_stack: '匯出剪輯軟體檔', py_export_otio: '匯出剪輯軟體檔', py_export_handoff: '匯出剪輯軟體檔', py_export_mp4: '輸出 MP4', py_export_video: '輸出 MP4', py_gen_captions: '產生字幕', py_caption_build: '產生字幕', py_make_proxies: '製作預覽檔', py_build_logic_page: '產生指令台網頁', py_talk_transcribe_mix: '產生逐字稿', py_other: '執行 {script}',
  cli_list: '查看編輯器可用指令', cli_shot: '截取編輯器畫面', cli_run: '操作編輯器：{id}', cli_other: '操作編輯器',
  tool_todo: '整理待辦', tool_web: '查資料', tool_agent: '分派子任務', tool_premiere: 'Premiere：{name}', tool_mcp: '外部工具：{name}', tool_any: '工具',
  file_named: '{name}（{file}）',   // 工具一行裡的檔名：中文名＋檔名
  /* 專案檔的中文名（工具一行用，≤6 字） */
  file_logic: '專案設定', file_project: '專案資料', file_manual_cuts: '手動剪輯', file_cutlist: '剪輯清單', file_story: '影片剪輯故事', file_reel_settings: '影片剪輯設定', file_music: '音樂', file_srt: '字幕', file_cap_style: '字幕樣式', file_tx_edits: '逐字稿修改',
  /* 主程序送到右欄的狀態／錯誤（.sys 單行，≤24 字） */
  err_busy: 'AI 還在回覆', err_send: '送不出去，再試一次', err_exit: 'AI 中途結束了', err_exit_why: 'AI 中途結束了：{why}', err_stopped: '已中斷',
  deny_msg: '使用者拒絕了這個動作',   // 回給 AI 的拒絕理由（不顯示）
  /* 頂列「AI 改了 N 處・復原」的錯誤（頂列狀態，≤16 字） */
  undo_busy: 'AI 處理中', undo_none: '沒有可復原的 AI 改動',
  /* cdx #30：Codex 對話（工具一行／狀態） */
  tool_run_cmd: '執行：{c}',             // Codex 執行的指令（沒有說明，顯示指令前段；≤30 字）
  err_turn: 'AI 這次沒有完成：{why}',     // Codex 回合失敗（.sys，≤40 字）
};
let TR = null;   /* 語言檔取字函式（主程序 setT(LOCUI.t) 交進來；沒交＝用下面的繁中 STR，單獨跑測試就是這樣） */
const setT = fn => { TR = typeof fn === 'function' ? fn : null; };
const str = k => { if (TR && STR[k] != null) { try { const v = TR('chat.x.' + k); if (v && v !== 'chat.x.' + k) return v; } catch (e) {} } return STR[k] == null ? k : STR[k]; };
const fmt = (k, o) => String(str(k)).replace(/\{(\w+)\}/g, (m, x) => o && o[x] != null ? String(o[x]) : m);
/* ---------- 工具 → 中文一行 ---------- */
const base = p => { const s = String(p || ''); const m = s.split(/[\\/]/).filter(Boolean); return m.slice(-1).join('/') || s; };
const FILE_KEY = { 'logic.json': 'file_logic', 'project.json': 'file_project', 'manual_cuts.json': 'file_manual_cuts', 'cutlist_final.json': 'file_cutlist', 'story.json': 'file_story', 'settings.json': 'file_reel_settings', 'music.json': 'file_music', 'captions.srt': 'file_srt', 'style.json': 'file_cap_style', 'transcript_edits.json': 'file_tx_edits' };
const fileLabel = p => { const b = String(p || '').split(/[\\/]/).pop(); return FILE_KEY[b] ? fmt('file_named', { name: str(FILE_KEY[b]), file: b }) : base(p); };
/* Bash 指令 → 白話：先認 本軟體自己的腳本（core/*.py）與編輯器 CLI（desktop/cli.js），再認讀檔／搜尋，認不出來才用 AI 寫的說明，最後「執行指令」。真正的指令放『詳細』 */
const unwrapSh = c => { const m = String(c || '').match(/^\S*\b(?:sh|bash|zsh)\s+-l?c\s+(['"])([\s\S]*)\1\s*$/); return m ? m[2].replace(/\\"/g, '"') : String(c || ''); };
function shellLabel(command, desc) {
  const inner = unwrapSh(command).trim(), d = String(desc || '').trim();
  const cli = inner.match(/(?:desktop|app\.asar)[\\/]cli\.js['"]?\s+(list|run|shot)\b(?:\s+['"]?([\w.:-]+))?/);
  if (cli) return cli[1] === 'list' ? fmt('cli_list') : cli[1] === 'shot' ? fmt('cli_shot') : cli[2] ? fmt('cli_run', { id: cli[2] }) : fmt('cli_other');
  const sc = inner.match(/core[\\/]([\w]+)\.py/);
  if (sc) {
    if (sc[1] === 'run_pipeline') {
      const m = inner.match(/--(?:only|group)\s+(\w+)/);
      if (m) return STR['step_' + m[1]] ? fmt('step_' + m[1]) : fmt('step_other', { step: m[1] });
      if (/--list\b/.test(inner)) return fmt('pipe_list'); if (/--continue\b/.test(inner)) return fmt('pipe_continue');
      const f = inner.match(/--from\s+(\w+)/); if (f) return STR['step_' + f[1]] ? fmt('step_' + f[1]) : fmt('step_other', { step: f[1] });
      return fmt('pipe_all');
    }
    return STR['py_' + sc[1]] ? fmt('py_' + sc[1]) : fmt('py_other', { script: sc[1] + '.py' });
  }
  const first = inner.split(/\s*(?:&&|\|\||;|\|)\s*/)[0] || inner;
  const rd = first.match(/^(?:cat|head|tail|nl|less|sed\s+-n\s+\S+)\s+(?:-\S+\s+)*(\S+\.\w+)['"]?\s*$/); if (rd) return fmt('tool_read', { f: fileLabel(rd[1].replace(/^['"]/, '')) });
  const sr = first.match(/^(?:rg|grep|find|ls|fd)\b(.*)$/); if (sr) { const q = (sr[1].match(/(?:^|\s)(?!-)(['"]?)([^\s'"]+)\1/) || [])[2] || ''; return fmt('tool_search', { q: q.slice(0, 40) }); }
  return d ? fmt('tool_run_desc', { d: d.slice(0, 60) }) : fmt('tool_run');
}
function toolLabel(name, input) {
  const i = input || {}, n = String(name || '');
  if (n === 'Read') return fmt('tool_read', { f: fileLabel(i.file_path) });
  if (n === 'Edit' || n === 'NotebookEdit') return fmt('tool_edit', { f: fileLabel(i.file_path || i.notebook_path) });
  if (n === 'MultiEdit') { const k = Array.isArray(i.edits) ? i.edits.length : 0; return k > 1 ? fmt('tool_edit_multi', { n: k, f: fileLabel(i.file_path) }) : fmt('tool_edit', { f: fileLabel(i.file_path) }); }
  if (n === 'Write') return fmt('tool_write', { f: fileLabel(i.file_path) });
  if (n === 'Glob' || n === 'Grep') return fmt('tool_search', { q: String(i.pattern || '').slice(0, 40) });
  if (n === 'Bash' || n === 'PowerShell') return shellLabel(i.command, i.description);
  if (n === 'TodoWrite') return fmt('tool_todo');
  if (n === 'WebFetch' || n === 'WebSearch') return fmt('tool_web');
  if (n === 'Task' || n === 'Agent') return fmt('tool_agent');
  if (/^mcp__premiere__/.test(n)) return fmt('tool_premiere', { name: n.replace(/^mcp__premiere__/, '') });
  if (/^mcp__/.test(n)) return fmt('tool_mcp', { name: n.replace(/^mcp__/, '').replace(/__/g, ' ') });
  return n || fmt('tool_any');
}
const toolDetail = (name, input) => { const i = input || {}; if (i.command) return String(i.command).slice(0, 400); if (i.file_path) return String(i.file_path); if (i.pattern) return String(i.pattern); try { return JSON.stringify(i).slice(0, 400); } catch (e) { return ''; } };


/* ---------- 一次說完一次允許（ai101 步3）----------
   系統提示要求 AI 每個回合動手前先輸出：第一行「【計畫】」、接著每步一行「N. 白話動作｜類型」（類型＝讀取／修改／執行／其他，最多 8 步）。
   Parser 在完整訊息出現時送 {t:'plan', items:[{text,type}]}；卡片按〔全部允許〕＝這一回合內「類型在計畫裡、而且不危險」的詢問自動允許。
   危險／計畫外（專案外寫入、刪除搬移、網路、安裝、外部工具…）一律照舊跳卡片。回合結束（result／error）恢復逐項問。 */
const PLAN_TYPE_KEY = { '讀取': 'read', '修改': 'edit', '執行': 'run', '其他': 'other' };
function parsePlan(text) {
  const m = String(text || '').match(/^\s*【計畫】[ \t]*\n([\s\S]*)$/); if (!m) return null;
  const items = []; for (const l of m[1].split('\n')) { const x = l.match(/^\s*(?:\d+[.、)）]|[-*•])\s*(.+?)\s*(?:[｜|]\s*(讀取|修改|執行|其他))?\s*$/); if (x && x[1]) items.push({ text: x[1].trim().slice(0, 60), type: x[2] || '其他' }); if (items.length >= 8) break; }
  return items.length ? items : null;
}
const toolPlanType = n => /^(Read|Glob|Grep)$/.test(n) ? 'read' : /^(Edit|MultiEdit|Write|NotebookEdit)$/.test(n) ? 'edit' : /^(Bash|PowerShell)$/.test(n) ? 'run' : '';
const inside = (p, d) => { if (!d) return false; const a = path.resolve(d, String(p || '')), b = path.resolve(d), r = path.relative(b, a); return r === '' || (!r.startsWith('..') && !path.isAbsolute(r)); };
const DANGER_CMD = /(^|[\s;&|(`])(rm|rmdir|unlink|del|erase|rd|shred|truncate|dd|mkfs|mv|chmod|chown|sudo|su|curl|wget|ssh|scp|rsync|nc|ncat|ftp|pip3?|npm|npx|yarn|pnpm|brew|winget|choco|git|kill|killall|pkill|osascript|open|launchctl|defaults|diskutil|shutdown|reboot|format|reg|iex|irm|Invoke-WebRequest|Remove-Item|Set-Content|Out-File)(\s|$)|\$\(|`|\beval\b/;
/* 這個詢問在「全部允許」範圍內嗎：類型在計畫裡＋不危險。ctx＝{proj, zone, py} */
function planAllows(types, name, input, ctx) {
  const t = toolPlanType(name), i = input || {}, c = ctx || {}; if (!t || !types || !types.has(t)) return false;
  if (t === 'edit') return inside(i.file_path || i.notebook_path, c.proj);
  if (t === 'read') { const f = i.file_path || i.path; return !f || inside(f, c.proj) || inside(f, c.zone); }
  const cmd = String(i.command || ''); if (!cmd.trim() || DANGER_CMD.test(cmd)) return false;
  if (/>{1,2}\s*(?!\/dev\/null|&)(\S+)/.test(cmd)) { for (const m of cmd.matchAll(/>{1,2}\s*(?!\/dev\/null|&)(['"]?)(\S+?)\1(?=\s|$)/g)) if (!inside(m[2], c.proj)) return false; }
  for (const m of cmd.matchAll(/(?:^|[\s='"])((?:\/|~\/|[A-Za-z]:[\\/])[^\s'";|&<>]*)/g)) { const f = m[1].replace(/\\/g, '/'); if (/^~/.test(f)) return false; if (f === '/dev/null' || f === c.py || f === '/usr/bin/env') continue; if (!inside(f, c.proj) && !inside(f, c.zone)) return false; }
  return true;
}

/* ---------- stream-json → UI 事件 ----------
   事件：{t:'init', session, model} {t:'text', id, text, full}（full＝這則訊息目前全文；partial 串流時一段段長） {t:'tool', id, name, label, detail}
        {t:'tool_done', id, ok, err} {t:'ask', rid, name, label, detail}（權限詢問，要 answer） {t:'result', ok, text, cost, ms} {t:'error', text}
   同一則 assistant 訊息：有 partial（stream_event）就照 delta 長，最後的完整 assistant 訊息只用來校正全文（不重複送）。 */
class Parser {
  constructor() { this.buf = ''; this.cur = {}; this.tools = {}; this.streamed = new Set(); }
  feed(chunk) { this.buf += chunk; const out = []; let k; while ((k = this.buf.indexOf('\n')) >= 0) { const line = this.buf.slice(0, k).trim(); this.buf = this.buf.slice(k + 1); if (line) out.push(...this.line(line)); } return out; }
  line(s) { let j; try { j = JSON.parse(s); } catch (e) { return []; } return this.msg(j); }
  msg(j) {
    const ev = [];
    if (!j || typeof j !== 'object') return ev;
    if (j.type === 'system' && j.subtype === 'init') ev.push({ t: 'init', session: j.session_id || '', model: j.model || '' });
    else if (j.type === 'stream_event' && j.event) {
      const e = j.event;
      if (e.type === 'message_start') { this.cur = { id: (e.message && e.message.id) || 'm' + Date.now(), text: {} }; }
      else if (e.type === 'content_block_delta' && e.delta && e.delta.type === 'text_delta') { const c = this.cur.id ? this.cur : (this.cur = { id: 'm' + Date.now(), text: {} }); const k = c.id + ':' + e.index; c.text[k] = (c.text[k] || '') + e.delta.text; this.streamed.add(c.id); ev.push({ t: 'text', id: k, full: c.text[k] }); }
    } else if (j.type === 'assistant' && j.message) {
      const m = j.message, id = m.id || 'm' + Date.now(); (m.content || []).forEach((b, i) => {
        if (b.type === 'text' && b.text) { const pl = parsePlan(b.text); if (pl) ev.push({ t: 'plan', id: id + ':p' + i, items: pl }); if (this.streamed.has(id)) return; ev.push({ t: 'text', id: id + ':a' + i, full: b.text }); }   // 有 partial 串流過的訊息：全文已經一段段送了（Claude Code 一個區塊發一次 assistant，index 跟串流的對不上，不能拿來校正）
        else if (b.type === 'tool_use') { if (this.tools[b.id]) return; this.tools[b.id] = b.name; ev.push({ t: 'tool', id: b.id, name: b.name, label: toolLabel(b.name, b.input), detail: toolDetail(b.name, b.input) }); }
      });
    } else if (j.type === 'user' && j.message && Array.isArray(j.message.content)) {
      for (const b of j.message.content) if (b && b.type === 'tool_result') { const txt = Array.isArray(b.content) ? b.content.map(x => x.text || '').join('') : String(b.content || ''); ev.push({ t: 'tool_done', id: b.tool_use_id, ok: !b.is_error, err: b.is_error ? txt.slice(0, 300) : '' }); }
    } else if (j.type === 'control_request' && j.request && j.request.subtype === 'can_use_tool') {
      const r = j.request; ev.push({ t: 'ask', rid: j.request_id, name: r.tool_name, input: r.input || {}, label: toolLabel(r.tool_name, r.input), detail: toolDetail(r.tool_name, r.input) });
    } else if (j.type === 'result') {
      ev.push({ t: 'result', ok: !j.is_error && j.subtype === 'success', text: String(j.result || ''), cost: Number(j.total_cost_usd) || 0, ms: Number(j.duration_ms) || 0, sub: j.subtype || '' });
    }
    return ev;
  }
}

/* ---------- Codex 對話（cdx #30，2026-11-18 作者）：codex exec --json 一回合一個子程序，多回合用 exec resume <thread_id>
   事件（codex-cli 0.169 實錄 desktop/fixtures/codex_*.jsonl）：thread.started{thread_id}／turn.started／item.started|item.updated|item.completed{item:{id,type,…}}／turn.completed{usage}／turn.failed{error}／error{message}
   item.type：agent_message{text}（只有完成時一整段，沒有逐字串流）、reasoning（不顯示）、command_execution{command,aggregated_output,exit_code,status}、file_change{changes:[{path,kind}],status}、mcp_tool_call{server,tool,status}、web_search{query}、todo_list、error（警告，不顯示）
   item.id 每回合從 item_0 重來 → 加回合前綴，免得新回合的字蓋到上一回合的氣泡。exec 沒有權限詢問（沒有人能按允許）：只能靠沙箱，見 main.js codexChatArgs。 */
const codexCmdLabel = command => shellLabel(command, '');
class CodexParser {
  constructor(pre) { this.buf = ''; this.pre = pre || ('t' + Date.now()); this.started = {}; this.done = false; this.lastErr = ''; }
  feed(chunk) { return Parser.prototype.feed.call(this, chunk); }
  line(s) { let j; try { j = JSON.parse(s); } catch (e) { return []; } return this.msg(j); }
  tool(it) {
    const t = it.type;
    if (t === 'command_execution') return { label: codexCmdLabel(it.command), detail: String(it.command || '').slice(0, 400) };
    if (t === 'file_change') { const ch = Array.isArray(it.changes) ? it.changes : [], f = fileLabel((ch[0] || {}).path); return { label: ch.length > 1 ? fmt('tool_edit_multi', { f, n: ch.length }) : fmt(ch[0] && ch[0].kind === 'add' ? 'tool_write' : 'tool_edit', { f }), detail: ch.map(c => (c.kind || '') + ' ' + c.path).join('\n').slice(0, 400) }; }
    if (t === 'mcp_tool_call') return { label: it.server === 'premiere' ? fmt('tool_premiere', { name: it.tool || '' }) : fmt('tool_mcp', { name: [it.server, it.tool].filter(Boolean).join(' ') }), detail: '' };
    if (t === 'web_search') return { label: fmt('tool_web'), detail: String(it.query || '') };
    if (t === 'todo_list') return { label: fmt('tool_todo'), detail: '' };
    return null;
  }
  msg(j) {
    const ev = []; if (!j || typeof j !== 'object') return ev;
    if (j.type === 'thread.started') ev.push({ t: 'init', session: j.thread_id || '', model: '' });
    else if (j.type === 'item.started' || j.type === 'item.updated' || j.type === 'item.completed') {
      const it = j.item || {}, id = this.pre + ':' + (it.id || ''), fin = j.type === 'item.completed';
      if (it.type === 'agent_message') { if (fin && it.text) ev.push({ t: 'text', id, full: String(it.text) }); }
      else { const tl = this.tool(it); if (tl) {
        if (!this.started[id]) { this.started[id] = 1; ev.push({ t: 'tool', id, name: it.type, label: tl.label, detail: tl.detail }); }
        if (fin) { const bad = it.status === 'failed' || it.status === 'declined' || (it.type === 'command_execution' && it.exit_code != null && it.exit_code !== 0);
          ev.push({ t: 'tool_done', id, ok: !bad, err: bad ? String(it.aggregated_output || it.status || '').slice(-300) : '' }); } } }
    } else if (j.type === 'turn.completed') { this.done = true; ev.push({ t: 'result', ok: true, text: '', cost: 0, ms: 0, sub: 'success' }); }
    else if (j.type === 'turn.failed') { this.done = true; const m = String((j.error && j.error.message) || this.lastErr || ''); ev.push({ t: 'result', ok: false, text: m ? fmt('err_turn', { why: m.slice(0, 160) }) : '', cost: 0, ms: 0, sub: 'error' }); }
    else if (j.type === 'error') this.lastErr = String(j.message || '');   // 多半是重連中的暫時訊息；真的失敗會接 turn.failed 或程序結束
    return ev;
  }
}
/* o：{ file, pre（前置參數，Windows 的 codex.js）, args(session)＝exec 參數, cwd, env, onEvent(ev), onExit(code, err) }；介面跟 Chat 一樣（send／answer／interrupt／kill／busy／session／dead） */
class CodexChat {
  constructor(o) { this.o = o; this.session = ''; this.busy = false; this.dead = false; this.proc = null; this.turn = 0; this.stopped = false; }
  emit(ev) { if (ev.t === 'init' && ev.session) this.session = ev.session; if (ev.t === 'result') this.busy = false; try { this.o.onEvent && this.o.onEvent(ev); } catch (e) {} }
  send(text) {
    if (this.dead || this.busy) return false;
    const o = this.o, ps = new CodexParser('c' + (++this.turn) + '_' + Date.now().toString(36)); let err = '';
    let p; try { p = this.proc = spawn(o.file, (o.pre || []).concat(o.args(this.session)), { cwd: o.cwd, env: o.env, windowsHide: true, stdio: ['pipe', 'pipe', 'pipe'], shell: !!o.shell }); } catch (e) { return false; }
    this.busy = true; this.stopped = false;
    p.stdout.setEncoding('utf8'); p.stderr.setEncoding('utf8');
    p.stdout.on('data', d => { for (const ev of ps.feed(d)) this.emit(ev); });
    p.stderr.on('data', d => { if (err.length < 4000) err += d; });
    p.stdin.on('error', () => {}); p.on('error', e => { err += String(e); });
    p.on('exit', code => { if (this.proc === p) this.proc = null; const was = this.busy; this.busy = false;
      if (was && !ps.done) { const why = (ps.lastErr || err.trim().split('\n').filter(x => !/^Reading (additional )?(prompt|input) from stdin/i.test(x)).slice(-3).join('\n')).slice(0, 160);
        this.emit({ t: 'error', text: this.stopped ? str('err_stopped') : why ? fmt('err_exit_why', { why }) : fmt('err_exit') }); }
      try { o.onExit && o.onExit(code, err, was); } catch (e) {} });
    try { p.stdin.end(String(text)); } catch (e) {}
    return true;
  }
  answer() { return false; }   // codex exec 不會問（見上面說明）
  interrupt() { const p = this.proc; if (!p) return false; this.stopped = true; try { p.kill('SIGINT'); } catch (e) {} setTimeout(() => { if (this.proc === p) { try { p.kill(); } catch (e) {} } }, 3000); return true; }
  kill() { this.dead = true; const p = this.proc; this.proc = null; if (p) { this.stopped = true; try { p.kill(); } catch (e) {} } }
}
/* 參數：all＝每回合都帶（沙箱、指示）；resume 有 session 就接回同一段。prompt 一律從 stdin 讀（'-'），不放命令列 */
function codexChatArgs(common, session) { return session ? ['exec', 'resume', ...common, String(session), '-'] : ['exec', ...common, '-']; }

/* ---------- 權限範圍（chatperm，2026-11-18；aiperm M1，2026-12-10）：終端機與對話共用（main.js claudeArgs）----------
   --setting-sources=（單一參數、等號後面空的）：三層設定（使用者／專案／專案本機）一律不載。
     M1 根因：專案資料夾裡的 .claude/settings.json、settings.local.json 的 hooks 會在 -p 模式不經信任確認直接以使用者身分執行，
     專案的 CLAUDE.md、skill、agent 也會進 AI 的系統提示——別人給的專案，使用者對 AI 說第一句話就中招。
     使用者層原本就不載：使用者自己裝的 PermissionRequest hook（例：Clawd on Desk）看到 claude -p 就回 deny，比使用者按〔允許〕還快。
     Atro 自己的設定全走 --settings（hooks）、--mcp-config、--append-system-prompt，旗標來源不受影響；權限規則本來就全由參數給。
     實測（_build/aiperm，CLI 2.1.341／2.1.332）：空值單一參數＝hooks 不執行、CLAUDE.md／skill／agent 不載入、--settings 守衛有效；
     不用 --setting-sources ""（兩個參數，Windows 經 shell／pty 空字串會被吃掉）、--setting-sources none（報錯）、--safe-mode（守衛失效）、--bare（不讀登入）。
   --add-dir <工作區>：工作區（core／knowledge／其他專案）讀取不用每次問；寫入、執行照 --permission-mode manual 逐項問，--disallowedTools 照擋。 */
function scopeArgs(zone) { return ['--setting-sources='].concat(zone ? ['--add-dir', String(zone)] : []); }


/* ---------- 免詢問白名單（ai101 步2）：--allowedTools，本軟體自己的安全操作不再跳卡片 ----------
   放行：① 工作區 core/ 的腳本（<python> [-I] -X utf8 <工作區>/core/…，讀寫專案用）② 編輯器 CLI（node <App>/desktop/cli.js …）
        ③ Read／Glob／Grep 工作區與專案 ④ Edit／Write 只限專案資料夾（相對 cwd；cwd＝專案，../ 跳出去不算）
   ⑤ WebSearch、白名單網域的 WebFetch（aifetch）
   仍要問：rm 類（DENY_TOOLS 直接擋）、專案外寫入、其他網域的 WebFetch、安裝（pip／npm／brew…也在 DENY_TOOLS）；curl／wget 照擋（下載只走 App 的抓素材指令）。deny 規則優先於 allow。
   路徑可能被 AI 加引號，兩種都放。 */
const PS_READONLY = ['Get-ChildItem', 'Get-Content', 'Get-Item', 'Test-Path', 'Get-Location', 'Resolve-Path', 'Select-String', 'Split-Path', 'Join-Path', 'ffprobe'];   // psguard：PowerShell 只讀指令免問（官方：別名 gci／ls／dir 等會正規化）
function allowTools(o) {
  const zone = String(o.zone || '').replace(/\\/g, '/').replace(/\/$/, ''), dir = String(o.appDir || '').replace(/\\/g, '/').replace(/\/$/, '');
  const pys = Array.from(new Set([o.py, 'python', 'python3'].filter(Boolean))), out = [];
  const pre = (cmd, p) => { out.push('Bash(' + cmd + ' ' + p + '*)'); out.push('Bash(' + cmd + ' "' + p + '*)'); };   /* 路徑結尾不是詞界，用 * 萬用字元（不是 :*，:* 要詞界才算前綴，實測 core/ 後面接檔名會被當不符） */
  if (zone) for (const py of pys) for (const fl of ['-I -X utf8', '-X utf8']) pre(py + ' ' + fl, zone + '/core/');
  if (dir) { out.push('Bash(node ' + dir + '/cli.js:*)', 'Bash(node "' + dir + '/cli.js":*)'); }
  if (o.cli) out.push('Bash(' + o.cli + ':*)');   /* aisee：系統提示裡實際教 AI 的那個寫法（安裝版＝ELECTRON_RUN_AS_NODE=1 "App" "…/cli.js"） */
  /* winfix69（2026-12-07 t6 裁示）：Windows 上 AI 有時自己把路徑寫成反斜線（node C:\…\desktop\cli.js fetch …）→ 只對「Atro 自己的 cli.js」補反斜線同義寫法；
     只在磁碟機代號路徑（C:/…）才加，core/ 腳本與其他指令不放寬。PowerShell 版由下一行一併補上 */
  const bs = x => x.replace(/\//g, '\\');
  if (/^[A-Za-z]:\//.test(dir)) out.push('Bash(node ' + bs(dir) + '\\cli.js:*)', 'Bash(node "' + bs(dir) + '\\cli.js":*)');
  if (o.cli && /[A-Za-z]:\/[^"]*\/cli\.js/.test(o.cli)) out.push('Bash(' + o.cli.replace(/[A-Za-z]:\/[^"]*/g, bs) + ':*)');
  /* psguard（2026-12-06）：Windows 沒裝 Git for Windows 時 Claude Code 改用 PowerShell 工具 → 上面的 Bash(…) 各補一條 PowerShell(…)（帶引號的程式路徑在 PowerShell 要加 & ）；
     另放行只讀 cmdlet（列目錄、讀檔、測路徑、搜尋文字、ffprobe）。寫入類照問；素材由 PreToolUse 鉤子擋（matcher 含 PowerShell） */
  for (const r of out.slice()) if (/^Bash\(/.test(r)) { const b = r.slice(5, -1); out.push('PowerShell(' + b + ')'); if (b[0] === '"') out.push('PowerShell(& ' + b + ')'); }
  out.push(...PS_READONLY.map(c => 'PowerShell(' + c + ':*)'));
  if (zone) out.push('Read(//' + zone.replace(/^\//, '') + '/**)', 'Read(//' + zone.replace(/^\//, '') + ')');
  out.push('Read(./**)', 'Edit(./**)', 'Write(./**)');
  if (o.webOn) out.push(...require('./webfetch').allowRules(o.web));   /* aiweb（2026-12-10）：上網預設每次都問；只有這個專案打開「AI 上網」開關才放行 WebSearch＋白名單／記住的網域的 WebFetch */
  //   /* aifetch（2026-12-01 作者）：WebSearch＋免費素材站白名單（web_sources.json）與這個專案允許過的網域的 WebFetch；其他網域照問 */
  { const dr = String(o.draft || '').replace(/\\/g, '/').replace(/\/$/, ''); if (dr) out.push('Edit(//' + dr.replace(/^\//, '') + '/**)', 'Write(//' + dr.replace(/^\//, '') + '/**)', 'Read(//' + dr.replace(/^\//, '') + '/**)'); }   /* H2 外掛：AI 只能寫 <HOME>/plugins/_draft/（正式 plugins/ 不放行，使用者按〔加入〕才搬過去） */
  return out;
}

/* ---------- 專案完全授權＋原始素材保護（perm117，2026-11-22）----------
   使用者第一次對某專案按〔允許〕（S.ai_full[專案]＝'allow'）→ claudeArgs 改 acceptEdits＋Bash／Edit／Write／Read 全放行（DENY_TOOLS 仍優先擋）；
   唯一保護＝PreToolUse 鉤子（--settings hooks，命令＝`<App node> ai_chat.js --guard`，stdin 是 Claude 的工具呼叫 JSON）：
   寫入／刪除／搬移／覆蓋「原始素材」（專案 project.json 的 media.dir 底下的影音／照片，與 media.extra 列的檔）→ 拒絕並回白話原因；讀取（ffprobe、ffmpeg 輸入）放行；
   專案外的寫入（Edit／Write／重導向／cp／mv／touch／mkdir／tee 的目標）→ ask（走原本詢問）。不改 .xmp 等旁檔的限制。 */
const MEDIA_EXT = /\.(mp4|mov|m4v|mxf|avi|mkv|mts|m2ts|wmv|webm|braw|r3d|crm|wav|aif|aiff|mp3|m4a|flac|aac|jpe?g|png|heic|heif|dng|arw|cr2|cr3|nef|tiff?|raw|gif|webp)$/i;
const GUARD_STR = {
  deny_media: '這是原始素材（{f}），為了安全 AI 不能修改、刪除、搬移或覆蓋它。讀取（ffprobe、ffmpeg 輸入）可以；要輸出請寫到專案資料夾內的其他檔名。',
  deny_opaque: '這個指令用 {c} 處理到原始素材的路徑（{f}），無法確認是唯讀，已擋下。請改用 ffprobe／ffmpeg 讀取，輸出寫到專案資料夾。',
  ask_outside: '要寫到專案資料夾以外（{f}），需要你確認。',
  ask_unparsed: '這個 PowerShell 指令（{c}）會寫入、搬移或刪除檔案，但無法確認目標路徑，需要你確認。',
  /* aiperm（2026-12-10）：以下是讀不到 ai_guard.json 時的退路；平常字串由 main.js 從 locales 的 guard.* 翻好放進設定檔（cfg.str） */
  deny_config: '這是 AI 的設定檔（{f}），為了安全 AI 不能建立或修改它。',
  ask_exec: 'AI 想執行 {c}，Atro 無法確認它只動專案資料夾，需要你確認。',
  ask_read: '要讀取專案以外的檔案（{f}），需要你確認。',
  ask_net: '這個指令會連網（{f}），需要你確認。',
};
let _CFG = null;   /* aiperm：守衛設定檔（ai_guard.json）的內容；guardCheck 每次呼叫時設定。null＝舊格式／讀不到 */
const gfmt = (k, o) => String((_CFG && _CFG.str && typeof _CFG.str[k] === 'string' && _CFG.str[k]) || GUARD_STR[k]).replace(/\{(\w+)\}/g, (m, x) => o && o[x] != null ? String(o[x]) : m);
const WIN = process.platform === 'win32', _ci = process.platform === 'darwin' || WIN;
const _fold = s => _ci ? s.normalize('NFD').toUpperCase().toLowerCase().normalize('NFC') : s;   // guard77：Mac／Windows 的檔案系統把大小寫、組合字寫法不同的檔名當同一個
const _norm = p => _fold(String(p).replace(/\\/g, '/').replace(/\/+$/, ''));
const _name = s => s.normalize('NFKC').replace(/[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufe00-\ufe0f\ufeff]/g, '').toUpperCase().toLowerCase();   // 比對 AI 設定檔名用：全形、看不見的字元也拿掉
/* guard77：Windows 的網路位置（\\\\主機\\共用）。連不到的主機每碰一次卡兩秒多 → 不碰磁碟，直接當專案外；專案、素材、工作區本身放在那個共用（NAS）時照一般規則 */
let _NETOK = new Set(), _RC = new Map(), _GC = new Map();
const _share = p => { const m = WIN && /^[\\/]{2}(?![?.][\\/])([^\\/]+)[\\/]+([^\\/]+)/.exec(String(p)); return m ? _fold(m[1] + '/' + m[2]) : ''; };
const _far = p => { if (!WIN || !/^[\\/]{2}/.test(String(p))) return false; const k = _share(p); return !k || !_NETOK.has(k); };
function _real(p) { const k = String(p); let r = _RC.get(k); if (r === undefined) { r = _real0(p); _RC.set(k, r); } return r; }   // 同一次判斷裡重複用（guardLoad 會清掉）
function _real0(p) {   // 路徑（可能還不存在）→ 解 symlink 後的絕對路徑
  if (WIN) p = String(p).replace(/^[\\/]{2}[?.][\\/](?=[A-Za-z]:)/, '');
  let q = path.resolve(p), rest = [];
  if (WIN) q = q.slice(0, 2) + q.slice(2).replace(/:[^\\/]*$/, '').replace(/[. ]+(?=[\\/]|$)/g, '');   // guard77：Windows 會忽略檔名結尾的點與空白，檔名:名稱 是同一個檔
  if (_far(q)) return q;
  for (let i = 0; i < 64; i++) { try { q = WIN ? fs.realpathSync.native(q) : fs.realpathSync(q); break; } catch (e) { try { if (fs.lstatSync(q).isSymbolicLink()) { q = path.resolve(_real(path.dirname(q)), fs.readlinkSync(q)); continue; } } catch (e2) {} /* guard77：斷掉的連結也要看它指到哪（寫下去會在那裡建檔） */ const d = path.dirname(q); if (d === q) break; rest.unshift(path.basename(q)); q = d; } }
  return path.join(q, ...rest);
}
const _under = (p, d) => { const a = _norm(p), b = _norm(d); return a === b || a.startsWith(b + '/'); };
/* aiperm M1：AI 的設定檔（Atro 不讀了，但使用者自己的 Claude Code／Codex 會讀；被騙的 AI 也可能想改 Atro 自己的守衛設定）。用 deny 不用 ask：被騙的 AI 會講得很合理，使用者容易按允許 */
const CFG_BASES = new Set(['claude.md', 'claude.local.md', 'agents.md', 'agents.override.md', '.mcp.json']);
function isAiConfig(p, g) {   // p＝絕對路徑（可以還不存在）
  const rp = _real(p);
  for (const q0 of new Set([path.resolve(p), rp])) { const segs = _norm(q0).split('/'); if (CFG_BASES.has(_name(segs[segs.length - 1]))) return true; }   /* 檔名（連同符號連結解開前後） */
  { const n = _norm(rp); let rel = n; if (g && g.proj && _under(rp, g.proj)) rel = n.slice(_norm(g.proj).length);   /* 專案本身放在 .claude／.codex 底下（例：git worktree）不算，只看專案裡面的相對路徑；專案外的路徑看全部 */
    if (rel.split('/').some(x => /^\.(claude|codex)$/.test(_name(x)))) return true;
    const h = _CFG && _CFG.home; if (h) { const hh = _real(h); for (const f of ['settings.json', 'mcp_allow.json', 'logs/ai_hooks.json', 'logs/ai_guard.json']) if (n === _norm(path.join(hh, f))) return true; } }
  return false;
}
function guardCfgLoad(f) { try { const j = JSON.parse(fs.readFileSync(f, 'utf8')); return j && typeof j === 'object' ? j : null; } catch (e) { return null; } }
function guardLoad(cwd) {
  _RC = new Map(); _GC = new Map(); _NETOK = new Set([cwd, _CFG && _CFG.zone, _CFG && _CFG.home, _CFG && _CFG.app].filter(Boolean).map(_share).filter(Boolean));
  let d = path.resolve(cwd || '.'), pj = null, proj = d;
  for (let i = 0; i < 4; i++) { const f = path.join(d, 'project.json'); if (fs.existsSync(f)) { try { pj = JSON.parse(fs.readFileSync(f, 'utf8')); proj = d; } catch (e) {} break; } const u = path.dirname(d); if (u === d) break; d = u; }
  const m = (pj && pj.media) || {}, dirs = [], files = [];
  const raw = []; const add = (arr, v) => { if (typeof v === 'string' && v && !/[{}]/.test(v)) { const a = path.isAbsolute(v) ? v : path.join(proj, v); if (_share(a)) _NETOK.add(_share(a)); raw.push(a); arr.push(_real(a)); } };
  add(dirs, m.dir); for (const e of Array.isArray(m.extra) ? m.extra : []) add(files, e);
  return { proj: _real(proj), dirs, files, raw };
}
function guardProtected(p, g, anc) {   // p 是原始素材？anc＝連「包住素材的上層資料夾」也算（rm／mv 整個資料夾）
  const q = _real(p), glob = /[*?[]/.test(path.basename(p));
  const inProj = _under(q, g.proj);
  for (const d of g.dirs) { if (inProj && _norm(g.proj) !== _norm(d) && _under(g.proj, d)) continue;   /* aisee：專案資料夾放在素材資料夾裡面時，專案自己的檔（暫存影格、輸出）不是原始素材；extra 列的檔照擋 */
    if (_under(q, d) && (glob || MEDIA_EXT.test(q) || MEDIA_EXT.test(_name(path.basename(q))) || _norm(q) === _norm(d))) return true; if (anc && _under(d, q)) return true; }
  for (const f of g.files) { if (_under(q, f)) return true; if (anc && _under(f, q)) return true; }
  return false;
}
/* guard77（2026-12-24）：bash／zsh 會先展開再執行，分詞時要看得到——雙引號裡的指令替換另外收進 subs 逐條檢查；$PWD／$HOME 代入固定值，其他變數標成看不出來；
   大括號列舉展開成多個字；< 的輸入檔收進 ri；>&檔、>!檔也算寫檔；pre／dep／low＝前面的連接符號與括號層數（判斷 cd 有沒有真的生效） */
const _B = '\x02', _C = '\x03', _E = '\x04', _P = '\x01';   // 未加引號的 { , } 與 $PWD 的記號
function _parenEnd(s, i, lv) { if ((lv || 0) > 12) return -1;   // i＝$( 之後第一個字；回對應的 ) 位置，看不清楚回 -1（註解、heredoc、case 的括號數不準）
  const odd = k => s[k] === '$' && /^\$(\{(?!\w+\})|\[|['"])/.test(s.slice(k, k + 60));   // ${…} 裡可以有右括號，不數了
  for (let d = 0, st = i; i < s.length; i++) {
    const c = s[i]; if (odd(i)) return -1;
    if (c === '\\') { i++; continue; }
    if (c === "'") { i = s.indexOf("'", i + 1); if (i < 0) return -1; continue; }
    if (c === '"') { for (i++; i < s.length && s[i] !== '"'; i++) { if (s[i] === '\\') i++; else if (odd(i)) return -1; else if (s[i] === '$' && s[i + 1] === '(') { i = _parenEnd(s, i + 2, (lv || 0) + 1); if (i < 0) return -1; } else if (s[i] === '`') return -1; } if (i >= s.length) return -1; continue; }
    if (c === '`' || (c === '<' && s[i + 1] === '<') || (c === '#' && (i === st || /[\s;|&(]/.test(s[i - 1]))) || (c === '$' && s[i + 1] === "'") || (/[\s;|&(]/.test(s[i - 1] || ' ') && /^case\s/.test(s.slice(i, i + 5)))) return -1;
    if (c === '(') d++; else if (c === ')') { if (!d) return i; d--; }
  }
  return -1;
}
function _braces(t) {   // 含記號的字 → 展開後的字；看不出來（範圍含變數、太多）回 null
  if (t.split(_B).length > 12) return null;
  let a = -1, z = -1, d = 0, cm = [];
  for (let i = 0; i < t.length && z < 0; i++) { if (t[i] !== _B) continue; d = 0; cm = []; for (let k = i; k < t.length; k++) { if (t[k] === _B) d++; else if (t[k] === _C && d === 1) cm.push(k); else if (t[k] === _E && --d === 0) { if (cm.length || /\.\./.test(t.slice(i, k))) { a = i; z = k; } break; } } }
  const lit = x => x.split(_B).join('{').split(_C).join(',').split(_E).join('}');
  if (z < 0) return [lit(t)];
  const pre = t.slice(0, a), post = t.slice(z + 1), alts = []; if (cm.length) { let p = a + 1; for (const k of cm.concat(z)) { alts.push(t.slice(p, k)); p = k + 1; } } else {   // 範圍：全部展開（最多 100 個），其他看不出來
    const m = /^(?:(-?\d+)\.\.(-?\d+)|([A-Za-z])\.\.([A-Za-z]))(?:\.\.(-?\d+))?$/.exec(t.slice(a + 1, z)); if (!m) return null; const num = m[1] != null, x = num ? +m[1] : m[3].charCodeAt(0), y = num ? +m[2] : m[4].charCodeAt(0), st = Math.max(1, Math.abs(+(m[5] || 1)) || 1); if (Math.abs(x - y) / st > 100) return null;
    const wd = num && /^-?0\d/.test(m[1] + ' ' + m[2]) ? Math.max(m[1].length, m[2].length) : 0; for (let v = x; x <= y ? v <= y : v >= y; v += x <= y ? st : -st) alts.push(num ? (wd ? String(v).padStart(wd, '0') : String(v)) : String.fromCharCode(v)); }
  const out = []; for (const x of alts) { const r = _braces(pre + x + post); if (!r) return null; out.push(...r); if (out.length > 200) return null; }
  return out;
}
/* guard77：守衛看得懂的 shell 語法（白名單，2026-12-24 定）。清單以外的一律記在 seg.bad：完全授權模式問使用者，整行提到素材就擋。要多認一種寫法，先加測試再加進這裡：
   1. 一般的字、'單引號'、"雙引號"、反斜線跳脫（含行尾續行）、# 註解
   2. 分隔：; 換行 && || | &；指令開頭的 ( … ) 與 { …; }
   3. 變數：$名稱、${名稱}、$1 $? $# $$ $! $- $@ $*（內容當成不知道，只有 PWD／HOME 會代入）；$( … )、裡面沒有反斜線的 ` … `（加不加雙引號都一樣，當成不知道的字、裡面另外查；PowerShell 的 ` 是跳脫字元，不是替換）、只有數字的 $(( … ))
   4. 重導向：[數字]> >> >| < <> &> &>> 數字>&數字 <&數字 >&檔名；heredoc（<<、<<-：內文另外掃，照樣問）
   5. 萬用字元 * ? [ … ]（不含 **）、大括號 {a,b} 與 {1..9}、開頭的 ~ 與 ~/、指令前的 名稱=值
   不支援（例）：<<<、<數字-數字>、<( )、>( )、=( )、字後面接括號（陣列、函式、擴充萬用字元、萬用字元旗標）、(( ))、**、~名稱、=指令、|&、&|、&!、;;、>!、${名稱以外}、$[ ]、$' '、$" "、控制字元 */
function guardScan(cmd, ps) {   // 簡易 shell 分詞：回 [{w:[字詞], r:[重導向目標], d／rd:[含變數？]}]；( ) ` 當分隔
  /* psguard（2026-12-06）：ps＝PowerShell 語法——反斜線一律是路徑字元、反引號是跳脫字元（不是分隔）、引號內連兩個同樣引號＝一個引號、{ } 腳本區塊當分隔；
     引號外或雙引號內的 $ 標成「含變數」（d／rd）：目標路徑含變數＝無法確認 */
  const mk = () => ({ w: [], r: [], d: [], rd: [], ri: [], id: [], subs: [], bad: '', here: false, pre: '', dep: 0, low: 0 });
  const segs = []; let cur = mk(), tok = '', has = false, redir = false, dyn = false, last = '', dep = 0, low = 0, hd = [];
  const flush = () => { if (has && !ps && tok.includes(_B)) {   // 大括號列舉
      const x = _braces(tok); if (!x) { dyn = true; tok = tok.split(_B).join('{').split(_C).join(',').split(_E).join('}'); if (!redir) cur.bad = cur.bad || tok; } else { const [W, D] = redir === 'here' ? [[], []] : redir === 'in' ? [cur.ri, cur.id] : redir ? [cur.r, cur.rd] : [cur.w, cur.d]; for (const y of x) { W.push(y); D.push(dyn); } redir = false; tok = ''; has = false; dyn = false; return; } }
    if (!ps && tok.includes(_C)) tok = tok.split(_C).join(','); if (!ps && tok.includes(_E)) tok = tok.split(_E).join('}');
    if (has) { if (redir === 'here') redir = false; else if (redir === 'in') { cur.ri.push(tok); cur.id.push(dyn); redir = false; } else if (redir) { cur.r.push(tok); cur.rd.push(dyn); redir = false; } else { cur.w.push(tok); cur.d.push(dyn); } } tok = ''; has = false; dyn = false; };
  const cut = (op) => { flush(); if (redir) cur.bad = cur.bad || '>'; const full = cur.w.length || cur.r.length || cur.ri.length || cur.subs.length || cur.bad || cur.here; if (full) { cur.pre = last; cur.dep = dep; cur.low = low; low = dep; segs.push(cur); last = op || ''; } else if (op) last = op === '\n' && /[|&]/.test(last) ? last : last + op; cur = mk(); redir = false; };
  const sub = q2 => {   // sh：s[i] 是 $ 或反引號（不在單引號裡）；處理掉回 true
    const c = s[i], n = s[i + 1];
    if (c === '`') { let k = i + 1, t = ''; for (; k < s.length && s[k] !== '`'; k++) { if (s[k] === '\\') { cur.bad = cur.bad || '`…`'; if (/[\\`$"]/.test(s[k + 1] || '')) k++; } t += s[k]; } if (k >= s.length) cur.bad = cur.bad || '`'; cur.subs.push(t); tok += '$(…)'; has = true; dyn = true; i = k; return true; }
    if (n === '(' && q2) { const e = _parenEnd(s, i + 2); has = true; dyn = true; tok += '$(…)'; if (e < 0) { cur.bad = cur.bad || '$(…)'; i++; return true; } const t = s.slice(i + 2, e); i = e; if (!/^\([\d\s+\-*\/%()]*\)$/.test(t)) cur.subs.push(t); return true; }
    if (n === '(' && !q2) { const m = /^\$\(\([\d\s+\-*\/%]*\)\)/.exec(s.slice(i, i + 80)); if (m) { tok += '$(…)'; has = true; dyn = true; i += m[0].length - 1; return true; } }
    if ((q2 && n === '[') || (n === '{' && !/^\$\{(\w+|[?#@*$!-])\}/.test(s.slice(i, i + 60))) || (!q2 && (n === '"' || n === "'"))) cur.bad = cur.bad || s.slice(i, i + 20);   // $[…]、${名稱以外的寫法}、$'…'：展開結果看不出來 → 問
    if (!q2 && n === "'") { let k = i + 2; for (; k < s.length && s[k] !== "'"; k++) if (s[k] === '\\') k++; tok += s.slice(i, k + 1); has = true; dyn = true; i = k; return true; }   // $'…'：裡面的 \' 不是結尾
    const m = /^\$(?:\{(PWD|HOME)\}|(PWD|HOME)(?![\w:[\u0080-\uffff]))/.exec(s.slice(i, i + 8)); if (m && !(m[2] && s[i + m[0].length] && /[\w:[\u0080-\uffff]/.test(s[i + m[0].length]))) { tok += (m[1] || m[2]) === 'PWD' ? _P : os.homedir(); has = true; i += m[0].length - 1; return true; }
    if (n && /[\w{(*@#?$!~=^+:-]/.test(n)) dyn = true;
    return false;
  };
  let s = String(cmd); let q = '';
  if (ps) s = s.replace(/[\u2018\u2019\u201A\u201B]/g, "'").replace(/[\u201C\u201D\u201E]/g, '"').replace(/(^|[\s;|(){}])[\u2013\u2014\u2015]/g, '$1-');   // rv1207：PowerShell 把彎引號當引號、en／em dash 當參數的 -（否則 ri –LiteralPath／ri “…” 整個認不出來）
  const esc = n => !ps && (!WIN || n === '"' || n === "'" || n === '\\');   // Windows：反斜線是路徑分隔，只有接引號或另一個反斜線才當跳脫（guard77："a\\\\" 的結尾引號是真的結束；其他照留，否則 C:\a\b 被吃成 C:ab，素材路徑比對全失效）
  let i = 0; if (!ps && /[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/.test(s)) { s = s.replace(/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/g, ''); cur.bad = '\\x01'; }
  for (i = 0; i < s.length; i++) {
    const c = s[i];
    if (!ps && c === '\\' && q !== "'" && /^\r?\n/.test(s.slice(i + 1, i + 3))) { i += s[i + 1] === '\r' ? 2 : 1; continue; }   // 行尾反斜線＝續行
    if (!ps && q !== "'" && (c === '$' || c === '`') && sub(q === '"')) continue;
    if (ps && c === '`' && q !== "'") { const n = s[++i]; if (n != null && n !== '\n' && n !== '\r') { tok += n; has = true; } continue; }   // 反引號跳脫（行尾＝續行）
    if (ps && q && c === q && s[i + 1] === q) { tok += c; i++; has = true; continue; }
    if (ps && c === '$' && q !== "'") dyn = true;
    if (ps && !q && (c === '{' || c === '}')) { cut(); continue; }
    if (ps && !q && c === '<' && s[i + 1] === '#') { const e = s.indexOf('#>', i + 2); i = e < 0 ? s.length : e + 1; flush(); continue; }   // rv1207：<# 區塊註解 #>
    if (!q && !has && c === '#') { while (i + 1 < s.length && s[i + 1] !== '\n') i++; continue; }   // rv1207：字首的 # 到行尾是註解（註解裡的 ' 曾讓下一行整段被當成引號內、rm 素材沒被看到）
    if (q) { if (c === q) q = ''; else if (c === '\\' && q === '"' && i + 1 < s.length && esc(s[i + 1])) { tok += s[++i]; } else tok += c; has = true; continue; }
    if (c === '"' || c === "'") { q = c; has = true; continue; }
    if (c === '\\' && i + 1 < s.length && esc(s[i + 1])) { tok += s[++i]; has = true; continue; }
    if (!ps && c === '<' && s[i + 1] === '<' && s[i + 2] === '<') { flush(); i += 2; cur.bad = cur.bad || '<<<'; redir = 'here'; continue; }   // <<< 字：那個字收走，不是參數也不是指令名
    if (!ps && c === '<' && /^<\d*-\d*>/.test(s.slice(i, i + 40))) { cur.bad = cur.bad || '<->'; tok += c; has = true; while (s[i + 1] !== '>') tok += s[++i]; tok += s[++i]; continue; }   // zsh 的數字範圍
    if (!ps && ((c === '*' && s[i + 1] === '*') || (c === '(' && s[i + 1] === '(') || (c === '&' && /[|!]/.test(s[i + 1] || '')) || (c === ';' && /[;&|]/.test(s[i + 1] || '')) || (c === '|' && s[i + 1] === '&'))) cur.bad = cur.bad || s.slice(i, i + 2);
    if (!ps && c === '<' && s[i + 1] === '<') {   // guard77：heredoc 內文的引號不能影響後面的指令。內文另外掃（只為了擋素材），整句一律問
      flush(); cur.here = true; const m = /^<<(-?)[ \t]*((?:[^\s'"\\;|&<>()]|'[^'\n]*'|"[^"\n]*"|\\.)+)/.exec(s.slice(i, i + 300));
      if (m) { hd.push({ tab: !!m[1], lim: m[2].replace(/['"\\]/g, '') }); i += m[0].length - 1; } else { cur.bad = cur.bad || '<<'; i++; } continue; }
    if (!ps && c === '\n' && hd.length) {
      let at = i + 1; for (const h of hd) { let body = '', ok = false; while (at < s.length) { let e = s.indexOf('\n', at); if (e < 0) e = s.length; const ln = s.slice(at, e); at = e + 1; if ((h.tab ? ln.replace(/^\t+/, '') : ln).replace(/\r$/, '') === h.lim) { ok = true; break; } body += ln + '\n'; } if (!ok) at = Math.min(at, s.length); cur.subs.push(body); }
      hd = []; cut('\n'); i = at - 2; if (i < 0 || at >= s.length) i = Math.min(at - 1, s.length); continue; }
    if (!ps && !has && ((c === '~' && !/^~([\/\s;|&)]|$)/.test(s.slice(i, i + 2))) || (c === '=' && !/^=+(\s|$)/.test(s.slice(i, i + 9))))) cur.bad = cur.bad || s.slice(i, i + 20);   // ~名稱、zsh 的 =指令
    if (!ps && c === '(' && (has || cur.w.length || redir) && !/[$]$/.test(tok)) cur.bad = cur.bad || '(…)';   // 陣列、函式、zsh 萬用字元旗標、<(…)
    if (!ps && c === '{') { tok += _B; has = true; continue; }
    if (!ps && c === '}' && tok.includes(_B)) { tok += _E; continue; }
    if (!ps && c === ',' && tok.includes(_B)) { tok += _C; continue; }
    if (!ps && c === '<' && s[i + 1] !== '<' && s[i + 1] !== '(' && s[i - 1] !== '<') {   // < 檔：讀；<> 檔：可寫；<&3：接既有的
      if (has && /^\d+$/.test(tok)) { tok = ''; has = false; } else flush();
      if (s[i + 1] === '>') { i++; redir = true; } else if (s[i + 1] === '&') { i++; while (/[\d-]/.test(s[i + 1] || '')) i++; } else redir = 'in'; continue; }
    if (c === '\n' || c === ';' || c === '|' || c === '(' || c === ')' || c === '`') { cut(c); if (c === '(') dep++; else if (c === ')') { dep = Math.max(0, dep - 1); low = Math.min(low, dep); } continue; }
    if (c === '&') { if (s[i + 1] === '>') { flush(); i += s[i + 2] === '>' ? 2 : 1; redir = true; if (!ps && /[!|&]/.test(s[i + 1] || '')) cur.bad = cur.bad || '&>' + s[i + 1]; continue; } cut(c); continue; }
    if (c === '>') { if (has && /^\d+$/.test(tok)) { tok = ''; has = false; } else flush(); let n = i + 1; if (s[n] === '>') n++; if (!ps && (s[n] === '!' || (s[n] === '&' && s[n - 1] === '>' && s[n - 2] === '>'))) { cur.bad = cur.bad || '>' + s[n]; i = n; redir = true; continue; } if (!ps && s[n] === '&' && !/^(\d+|-|\d+-)(?=[\s;|&)<>]|$)/.test(s.slice(n + 1))) { i = n; redir = true; continue; } if (s[n] === '&') { i = n; while (s[i + 1] && /[\d-]/.test(s[i + 1])) i++; continue; } if (s[n] === '|') n++; i = n - 1; redir = true; continue; }
    if (c === ' ' || c === '\t') { flush(); continue; }
    tok += c; has = true;
  }
  cut(); return segs;
}
const W_ANY = new Set(['rm', 'unlink', 'rmdir', 'shred', 'srm', 'touch', 'truncate', 'tee', 'chmod', 'chown', 'chflags', 'mv',
  /* Windows／PowerShell（指令名一律小寫比對，兩平台都擋）*/ 'remove-item', 'ri', 'del', 'erase', 'rd', 'move-item', 'mi', 'move', 'ren', 'rename', 'rename-item', 'rni', 'clear-content', 'clc',
  'set-content', 'add-content', 'out-file', 'new-item', 'ni', 'set-itemproperty', 'attrib', 'takeown', 'icacls', 'cipher']);
const W_DEST = new Set(['cp', 'rsync', 'install', 'ln', 'scp', 'copy-item', 'cpi', 'copy', 'xcopy', 'robocopy']);
const W_CMD = new Set(['del', 'erase', 'rd', 'rmdir', 'move', 'ren', 'rename', 'copy', 'xcopy', 'robocopy', 'attrib', 'icacls', 'takeown', 'cipher']);   // cmd 的 /Y /S /E 開關不是路徑
const W_PS = new Set(['remove-item', 'ri', 'move-item', 'mi', 'rename-item', 'rni', 'clear-content', 'clc', 'set-content', 'add-content', 'out-file', 'new-item', 'ni', 'set-itemproperty', 'copy-item', 'cpi', 'rm', 'mv', 'cp']);   // PowerShell 可用逗號列多個路徑
const _SW = /^\/[\w?]{1,2}(:\S*)?$/;
const DEVNULL = t => /^(\/dev\/(null|zero|stdout|stderr|tty)|\$null)$/i.test(t) || (WIN && /^(nul|con|prn|aux):?$/i.test(t));
const _flat = p => { const s = String(p).replace(/[\\/]+/g, '/'); return _fold(s); };   // 反斜線／雙反斜線／大小寫不同的寫法也比得到
const WRAP = new Set(['sudo', 'env', 'command', 'nohup', 'time', 'exec', 'xargs', 'nice', 'caffeinate']);
/* psguard（2026-12-06）：PowerShell 工具（Windows 沒裝 Git for Windows 時 Claude Code 用它取代 Bash；tool_input 只有 command）的寫入類 cmdlet。
   別名先轉正式名；具名參數（可縮寫、-Path:值）與位置參數分開；只有「會被寫入／刪除／搬移」的路徑拿來比對；目標含變數／從管線來／目錄有萬用字元＝無法確認 → ask（碰到素材路徑字樣 → deny） */
const PS_ALIAS = { ri: 'remove-item', rm: 'remove-item', rmdir: 'remove-item', del: 'remove-item', erase: 'remove-item', rd: 'remove-item',
  mi: 'move-item', mv: 'move-item', move: 'move-item', cpi: 'copy-item', cp: 'copy-item', copy: 'copy-item', rni: 'rename-item', ren: 'rename-item',
  sc: 'set-content', ac: 'add-content', clc: 'clear-content', cli: 'clear-item', si: 'set-item', sp: 'set-itemproperty', ni: 'new-item', mkdir: 'new-item', md: 'new-item',
  tee: 'tee-object', epcsv: 'export-csv', ndr: 'new-psdrive', mount: 'new-psdrive', iex: 'invoke-expression', icm: 'invoke-command', saps: 'start-process', start: 'start-process', sajb: 'start-job', ii: 'invoke-item' };
const PS_SPEC = {   // pos＝位置參數依序的意思；w＝會被寫的參數；anc＝連包住素材的上層資料夾也算；dest＝沒寫目的地＝目前資料夾
  'remove-item': { pos: ['path'], w: ['path'], anc: true }, 'move-item': { pos: ['path', 'destination'], w: ['path', 'destination'], anc: true, dest: true },
  'rename-item': { pos: ['path', 'newname'], w: ['path'], anc: true }, 'copy-item': { pos: ['path', 'destination'], w: ['destination'], dest: true },
  'set-content': { pos: ['path', 'value'], w: ['path'] }, 'add-content': { pos: ['path', 'value'], w: ['path'] }, 'clear-content': { pos: ['path'], w: ['path'] },
  'clear-item': { pos: ['path'], w: ['path'] }, 'set-item': { pos: ['path', 'value'], w: ['path'] }, 'set-itemproperty': { pos: ['path', 'name', 'value'], w: ['path'] },
  'new-item': { pos: ['path'], w: ['path'] }, 'out-file': { pos: ['filepath', 'encoding'], w: ['filepath'] }, 'tee-object': { pos: ['filepath'], w: ['filepath'] },
  'export-csv': { pos: ['path'], w: ['path'] }, 'export-clixml': { pos: ['path'], w: ['path'] }, 'set-acl': { pos: ['path'], w: ['path'] },
  'expand-archive': { pos: ['path', 'destinationpath'], w: ['destinationpath'], dest: true }, 'compress-archive': { pos: ['path', 'destinationpath'], w: ['destinationpath'] } };   // rv1207：解壓縮 -Force 會覆蓋目的地的同名檔
const PS_OPAQUE = new Set(['invoke-expression', 'invoke-command', 'start-process', 'start-job', 'invoke-item', 'new-psdrive', 'subst']);   // rv1207：New-PSDrive／subst 把素材資料夾掛成別的磁碟代號   // 內容是字串／另一個程序，看不出會寫什麼
const PS_PATHP = ['path', 'literalpath', 'pspath', 'filepath', 'destination'];
const PS_SWITCH = ['force', 'recurse', 'whatif', 'confirm', 'append', 'nonewline', 'passthru', 'noclobber', 'container', 'verbose', 'debug', 'file', 'directory', 'hidden', 'readonly', 'system', 'asbytestream', 'notypeinformation', 'includetypeinformation', 'raw', 'wait', 'nonewwindow'];
const PS_NET = /\[(system\.)?io\.\w+\]\s*::\s*(delete|move|copy|replace|write\w*|append\w*|create\w*|open\w*|setattributes|encrypt|decrypt|new)\b|new-object\s+(-typename\s+)?(system\.)?io\.(filestream|streamwriter)|\.(delete|moveto|copyto|replace|encrypt|create|createtext|appendtext|openwrite)\s*\(|::\s*(delete|move|copy|rename|writeall)\w*\s*\(|(^|[\s|;{(])(foreach-object|foreach|%)\s+(-m\w*\s+)?['"]?(delete|moveto|copyto|replace|encrypt|decrypt|create\w*|appendtext|openwrite)\b|(^|[^\w)\]`])[&.]\s*\(/i;   // rv1207：補 [IO.FileStream]::new、VisualBasic 的 ::DeleteFile、ForEach-Object Delete（成員名稱）、& (…) 動態指令名
function psParam(n) {   // '-lit' → literalpath；'-Confirm:$false' → 開關；回 { name, sw, val }
  let x = n.slice(1).toLowerCase(), val = null; const ci = x.indexOf(':'); if (ci > 0) { val = n.slice(ci + 2); x = x.slice(0, ci); }
  if (x === 'lp' || x === 'fullname') x = 'literalpath'; else if (x === 'p') x = 'path';
  const pp = PS_PATHP.find(p => p === x) || PS_PATHP.find(p => x.length >= 2 && p.startsWith(x)); if (pp) return { name: pp, sw: false, val };
  const sw = PS_SWITCH.find(p => p === x) || (x.length >= 2 && PS_SWITCH.find(p => p.startsWith(x))); return { name: sw || x, sw: !!sw, val };
}
function psTargets(c, w, d) {   // → [{ t, dyn, lit, role }]
  const sp = PS_SPEC[c], out = []; let pi = 0;
  const named = new Set(); for (let i = 0; i < w.length; i++) if (/^-[a-z]/i.test(w[i])) { const p = psParam(w[i]); if (!p.sw) { named.add(p.name === 'literalpath' || p.name === 'pspath' ? 'path' : p.name); if (p.val == null || p.val === '') i++; } }
  const pos = sp.pos.filter(r => !named.has(r));   // rv1207：位置參數只填「還沒用名稱指定」的參數（Copy-Item -Path a .\media\x.mp4 的第二個字＝Destination）
  const push = (role, t, dyn, lit) => { for (const x of String(t).split(',')) if (x !== '') out.push({ t: x, dyn, lit, role: role === 'literalpath' || role === 'pspath' ? 'path' : role }); };
  for (let i = 0; i < w.length; i++) {
    const x = w[i];
    if (/^-[a-z]/i.test(x)) { const p = psParam(x); if (p.sw) continue; if (p.val != null && p.val !== '') { push(p.name, p.val, d[i], p.name === 'literalpath'); continue; } if (i + 1 < w.length) { push(p.name, w[i + 1], d[i + 1], p.name === 'literalpath'); i++; } continue; }
    push(pos[pi] || 'extra', x, d[i], false); pi++;
  }
  return out;
}
const _reEsc = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
function guardMention(cmd, g, cwd) {   // 指令文字裡有沒有素材路徑（絕對，或相對 cwd）；專案在素材資料夾裡面時先拿掉專案路徑本身
  let nc = _flat(cmd); if (g.dirs.some(d => _norm(g.proj) !== _norm(d) && _under(g.proj, d))) for (const pj of new Set([g.proj, path.resolve(cwd)])) if (_under(_real(pj), g.proj) && !nc.includes(_flat(pj) + '/..')) nc = nc.split(_flat(pj)).join(' ');
  const all = guardLoadText(g), hit = all.find(p => nc.includes(_flat(p))); if (hit) return hit;
  for (const p of all) { const r = _flat(path.relative(cwd, p)); if (!r || r.startsWith('..') || path.isAbsolute(r)) continue; if (new RegExp('(^|[\\s\'"=,(/])(\\./)?' + _reEsc(r) + '(/|$|[\\s\'",);])').test(nc)) return p; }
  return '';
}
function _globRe(b) {   // 萬用字元 → 正規式。guard77：沒收尾的 [ 是普通字元；[! 是「不是」；組不起來＝當成什麼都對得到（寧可多問）
  let o = ''; for (let i = 0; i < b.length; i++) { const c = b[i]; if (c === '*') o += '.*'; else if (c === '?') o += '.'; else if (c === '[') { let k = i + 1; if (/[!^]/.test(b[k] || '')) k++; if (b[k] === ']') k++; while (k < b.length && b[k] !== ']') k++; if (k >= b.length) { o += '\\['; continue; } const x = b.slice(i + 1, k); if (/\[/.test(x)) { o += '.+'; i = Math.max(k, b.lastIndexOf(']')); continue; } o += '[' + x.replace(/^[!^]/, '^').replace(/^(\^?)\]/, '$1\\]').replace(/\\(?!\])/g, '\\\\') + ']'; i = k; } else o += c.replace(/[.+^${}()|\\\]]/g, '\\$&'); }
  try { return new RegExp('^' + o + '$', _ci ? 'is' : 's'); } catch (e) { return /^/; }
}
function guardPS(c, w, d, g, abs, vcwd, outside, cmd) {   // PowerShell 寫入類 cmdlet → { deny } | { ask } | {}
  const opq = () => { const m = guardMention(cmd, g, vcwd); return m ? { deny: gfmt('deny_opaque', { c, f: path.basename(m) }) } : { ask: gfmt('ask_unparsed', { c }) }; };
  if (PS_OPAQUE.has(c)) return opq();
  if (c === 'new-item' && /^(symboliclink|junction|hardlink)$/i.test(w.join(' ').match(/-(?:itemtype|type|it?)\s*:?\s*['"]?(\w+)/i)?.[1] || '')) return opq();   // rv1207：建連結到素材資料夾，之後經由連結刪＝看不出來
  const sp = PS_SPEC[c], ts = psTargets(c, w, d); let unparsed = false, ask = '';
  if (c === 'new-item') { const nm = ts.filter(o => /^n(a(me?)?)?$/.test(o.role)); if (nm.length) { const ps0 = ts.filter(o => o.role === 'path'); for (const n of nm) for (const b of ps0.length ? ps0 : [{ t: '.', dyn: false, lit: true }]) ts.push({ t: b.t.replace(/[\\/]+$/, '') + '/' + n.t, dyn: b.dyn || n.dyn, lit: true, role: 'path' }); ts.splice(0, ts.length, ...ts.filter(o => !(o.role === 'path' && ps0.includes(o)))); } }   // rv1207：New-Item -Path . -Name media\x.mp4 -Force＝覆蓋 media\x.mp4
  if (sp.w.includes('path') && !ts.some(o => o.role === 'path')) unparsed = true;   // rv1207：沒寫來源＝從管線來（gci .\media | Move-Item -Destination x）
  const wt = ts.filter(o => sp.w.includes(o.role));
  if (c === 'copy-item' || c === 'move-item') {   /* guard77：目的地是資料夾時，要看實際會寫成哪個檔 */
    const ds = ts.filter(o => o.role === 'destination' && !o.dyn), fx = x => x.replace(/\\/g, '/'), r = copyInto(ts.filter(o => o.role === 'path' && !o.dyn).map(o => fx(o.t)), ds.length ? fx(ds[0].t) : '.', abs, true);
    if (!ts.some(o => o.role === 'destination' && o.dyn)) for (const f of r.out) { if (guardProtected(f, g, false)) return { deny: gfmt('deny_media', { f: path.basename(f) }) }; if (isAiConfig(f, g)) return { deny: gfmt('deny_config', { f: path.basename(f) }) }; }
    if (c === 'copy-item' && r.deep.length) ask = gfmt('ask_exec', { c: 'Copy-Item ' + r.deep[0] }); }
  if (!wt.length) { if (sp.dest && ts.some(o => o.role === 'path')) wt.push({ t: '.', dyn: false, lit: true, role: sp.w[sp.w.length - 1] }); else unparsed = true; }   // 沒寫目的地＝目前資料夾；連路徑都沒有＝從管線來
  for (const o of wt) {
    if (o.dyn) { if (!DEVNULL(o.t)) unparsed = true; continue; }
    let t = o.t.replace(/^[\w.\\/]*filesystem::/i, ''); if (/^[a-z]{2,}:/i.test(t)) continue;   // env:／HKCU: 等非檔案磁碟機
    t = t.replace(/\\/g, '/'); const p = abs(t), anc = !!sp.anc && o.role !== 'destination';
    const wild = !o.lit && /[*?[]/.test(t);
    if (wild) for (const f of _globHits(p, true).paths) { if (!/[*?[]/.test(path.dirname(t)) && guardProtected(f, g, anc)) return { deny: gfmt('deny_media', { f: path.basename(f) }) }; if (isAiConfig(f, g)) return { deny: gfmt('deny_config', { f: path.basename(f) }) }; }   // guard77（資料夾也用萬用字元的素材照原本走 ask）
    if (wild && /[*?[]/.test(path.dirname(t))) { const pre = p.slice(0, p.search(/[*?[]/)).replace(/[^/\\]*$/, ''); if (pre && guardProtected(pre, g, false)) return { deny: gfmt('deny_media', { f: t }) }; unparsed = true; continue; }
    if (guardProtected(p, g, anc)) return { deny: gfmt('deny_media', { f: path.basename(t) }) };
    if (isAiConfig(p, g)) return { deny: gfmt('deny_config', { f: path.basename(t) }) };
    if (wild && anc) { const dir = _real(path.dirname(p)), re = _globRe(path.basename(p));   // 萬用字元刪上層：Remove-Item .\* -Recurse 會連素材資料夾一起刪
      for (const x of g.dirs.concat(g.files)) if (_under(x, dir) && _norm(x) !== _norm(dir) && !_under(g.proj, x)) { const nx = path.relative(dir, x).replace(/\\/g, '/').split('/')[0]; if (re.test(nx)) return { deny: gfmt('deny_media', { f: path.basename(x) }) }; } }
    if (!ask && outside(p)) ask = gfmt('ask_outside', { f: o.t });
  }
  if (unparsed) return opq();
  return ask ? { ask } : {};
}
/* ---------- aiperm M2／M3：「認得的才免問」----------
   守衛原本是黑名單（擋素材、專案外寫入要問），其他指令一律放行（python -c、node -e、curl 以外的上網、讀專案外的檔都漏）。
   改成：Atro 認得、而且看得出只動專案內的指令才放行，其他全部 ask。回傳 '' ＝認得；否則是要問使用者的原因。
   沒有 ai_guard.json（舊格式）時，要靠工作區／App 路徑才能認的（core 腳本、cli.js）一律問。 */
const SAFE_READ = new Set('ls cat head tail wc grep rg find sort uniq cut tr echo printf pwd test [ stat file du df which date basename dirname realpath jq diff cmp md5 shasum sleep true false ffprobe mediainfo'.split(' '));
const NOPATH_ARGS = new Set(['echo', 'printf', 'pwd', 'test', '[', 'date', 'basename', 'dirname', 'sleep', 'true', 'false', 'which']);   // 參數不是路徑，不比對範圍
const PS_SAFE = new Set(PS_READONLY.map(x => x.toLowerCase()).concat(['gci', 'ls', 'dir', 'gc', 'cat', 'type', 'gi', 'gl', 'pwd', 'rvpa', 'sls', 'echo', 'write-output', 'write-host', 'measure-object', 'sort-object', 'select-object', 'format-table', 'format-list', 'out-string', 'get-date', 'foreach-object', 'where-object', '%', '?']));
const FF_PROTO = /^(tcp|udp|rtp|rtmp|rtmps|rtsp|http|https|ftp|ftps|srt|sftp|concat|tls|ssh|rist|icecast|mmsh|mmst):/i;
/* guard77：選項裡黏著的檔案路徑（-f檔、--file=檔）也要比對範圍；會叫起別的程式、或把結果寫到指定檔的選項一律問 */
const OPT_PATH = { grep: ['f', 'ABCDdme'], rg: ['f', 'ABCEMTdegjmrt'], jq: ['L', ''], file: ['fm', 'FeP'], du: ['X', 'BdIt'], diff: ['X', 'FIUWxcCSL'], find: ['f', ''], sort: ['T', 'tkS'] };
const OPT_TEXT = /^--(include|exclude|include-dir|exclude-dir|regexp|glob|iglob|replace|type|type-not|type-add|colou?r|colors|label|field-separator|key|output|inform)=/i;   // 值不是路徑
function optRisk(c, a) {   // → { run: true } | { p: [路徑] }
  const end = a.indexOf('--'), o = (end < 0 ? a : a.slice(0, end)).filter(x => x[0] === '-' && x.length > 1), p = [];
  if (c === 'rg' && o.some(x => /^--(pre|hostname-bin)(=|$)/.test(x))) return { run: true };
  if (c === 'sort' && o.some(x => /^--(c(?!heck)|o|t|f(?!ield|ilter))/.test(x))) return { run: true };
  if (c === 'ffprobe' && o.some(x => /^-o(utput\w*)?(:|$)/.test(x))) return { run: true };
  if (c === 'mediainfo' && o.some(x => /^--logfile/i.test(x) || /^--(output|inform)=.*(file:|[\\/])/i.test(x))) return { run: true };
  if (c === 'printf' && o[0] && /^-v/.test(o[0]) && a[0] === o[0]) return { run: true };   // 改變數（可以是 PATH）
  if (/^(test|\[|printf)$/.test(c)) {   // 這幾個內建指令會把某些參數再算一次（陣列註標、數字）
    const lit = a.map(x => x.split('$(…)').join('')), dy = a.some((x, i) => (a.dyn && a.dyn[i]) || x.includes('$(…)'));
    if (lit.some(x => /`|\$[({[]|\w\[.*[$\]]/.test(x))) return { run: true };
    if (c === 'printf' ? dy && (/\$/.test(a[0] || '') ? a.length > 1 : /%[^%sb]/.test(String(a[0]).replace(/%%/g, ''))) : dy && a.some(x => /^-(eq|ne|lt|le|gt|ge|v|R|t)$/.test(x))) return { run: true }; }
  if (c === 'jq' && a.some(x => /\b(import|include)\b/.test(x))) return { run: true };
  if (NOPATH_ARGS.has(c) || c === 'cut' || c === 'tr') return { p };
  const [PL, VL] = OPT_PATH[c] || ['', ''];
  for (const x of o) {
    if (/^--/.test(x)) { const i = x.indexOf('='); if (i > 0 && !OPT_TEXT.test(x)) { const v = x.slice(i + 1); if (/[\\/~$]|^\.\.|file|from/.test(c === 'wc' ? x : v) || /file|from|path|dir/i.test(x.slice(0, i))) p.push(v); } continue; }
    for (let i = 1; i < x.length; i++) { if (PL.includes(x[i])) { if (x.slice(i + 1)) p.push(x.slice(i + 1)); break; } if (VL.includes(x[i])) break; }
  }
  return { p };
}
const _DD = /(^|[\\/])\.\.([\\/]|$)/;
function _phys(p) { let q = path.parse(p).root || '/'; for (const x of p.slice(q.length).split(/[\\/]/)) { if (!x || x === '.') continue; if (x === '..') { q = path.dirname(q); continue; } q = _real(path.join(q, x)); } return q; }   // 連結/.. 是「連結目的地」的上一層，不是字面的上一層
/* guard77：萬用字元實際對到什麼。回 { links: [對到的符號連結與它底下], dash: 有檔名是 - 開頭, names: [最後一層檔名], over: 太多看不完 } */
function _globHits(p, dot) { const k = (dot ? '1' : '0') + p; let r = _GC.get(k); if (!r) { r = _globHits0(p, dot); _GC.set(k, r); } return r; }
function _globHits0(p, dot) {
  const root = path.parse(p).root || '/', seg = p.slice(root.length).split(/[\\/]/).filter(Boolean), out = { links: [], dash: false, names: [], paths: [], over: false }, t0 = Date.now(); if (_far(p)) { out.over = true; return out; } let dirs = [root], n = 0;
  for (let i = 0; i < seg.length && dirs.length; i++) {
    const x = seg[i], end = i === seg.length - 1;
    if (!/[*?[]/.test(x)) { dirs = dirs.map(d => path.join(d, x)); if (end) for (const d of dirs) if (i && fs.existsSync(d)) { out.links.push(d); out.paths.push(d); } continue; }
    const deep = /^\*\*+$/.test(x), re = _globRe(x), next = deep ? dirs.slice() : [];
    for (let k = 0; k < dirs.length; k++) { if (++n > 400 || Date.now() - t0 > 400) { out.over = true; return out; } let es = []; try { es = fs.readdirSync(dirs[k], { withFileTypes: true }); } catch (e) { continue; }
      if (es.length > 5000) { out.over = true; return out; }
      for (const e of es) { if (!re.test(e.name) || (e.name[0] === '.' && x[0] !== '.' && !dot)) continue; const f = path.join(dirs[k], e.name), ln = e.isSymbolicLink(); if (ln) out.links.push(f);
        if (end) { out.names.push(e.name); out.paths.push(f); if (e.name[0] === '-') out.dash = true; } if (e.isDirectory() || ln) { next.push(f); if (deep && !ln) dirs.push(f); } } }
    dirs = next;
  }
  return out;
}
/* guard77：ffmpeg 參數字串裡的檔案。w＝濾鏡／編碼參數會寫的檔，r＝會讀的檔；專案內、素材的照常 */
const FF_WRITE = /^(?:\[[^\]]*\])*\s*(a?metadata|ssim\w*|x?psnr|identity|msad|corr|vmafmotion|libvmaf\w*|vidstabdetect|signature|deshake)(@\w+)?=/;
/* guard77（R2）：a[i] 是不是真的輸入檔。-i 前面是要帶值的選項時，ffmpeg 會把 -i 當成那個選項的值，再下一個字其實是輸出 → 不算輸入。清單＝實測過不帶值的選項；負數（-ss -5）是值不是選項 */
const FF_FLAG = /^-(no)?(accurate_seek|an|auto_conversion_filters|autorotate|autoscale|benchmark|bitexact|copy_unknown|copyinkf|copyts|debug_ts|dn|find_stream_info|fix_sub_duration|hide_banner|ignore_unknown|n|re|recast_media|seek_timestamp|shortest|sn|start_at_zero|stats|stdin|vn|xerror|y)(:\S+)?$/;
const ffIn = (a, i) => a[i - 1] === '-i' && (i < 2 || !/^-./.test(a[i - 2]) || FF_FLAG.test(a[i - 2]) || (/^-[\d.:]+$/.test(a[i - 2]) && /^-/.test(a[i - 3] || '')));
function ffFiles(t, prev) {   // Windows 再用「反斜線＝路徑」看一次：C\\:、雙反斜線、\\ 開頭都換成一般寫法，磁碟代號的冒號先用記號留著
  const one = _ffFiles(String(t).replace(/[\\']/g, ''), prev, false); if (!WIN || !/\\|[a-z]:/i.test(t)) return one;
  const y = String(t).replace(/'/g, '').replace(/(^|[^A-Za-z0-9])([A-Za-z])(?:\\+:|:(?=[\\/]))/g, '$1$2\x06').replace(/\\+:/g, ':').replace(/\\+/g, '/');
  const two = _ffFiles(y, prev, _ffFiles(String(t).replace(/[\\']/g, ''), prev, false).hit), fix = l => l.map(v => v.replace(/\x06/g, ':'));
  return { w: (/[A-Za-z]:/.test(t) ? [] : one.w).concat(fix(two.w)), r: (/[A-Za-z]:/.test(t) ? [] : one.r).concat(fix(two.r)), odd: one.odd || two.odd };
}
function _ffFiles(x, prev, all) {
  const out = { w: [], r: [], odd: false, hit: false }; if (!x.includes('=')) return out;
  const parts = /(params|opts)$/.test(prev || '') ? [x] : x.split(/[,;]/).filter(f => FF_WRITE.test(f));
  out.hit = parts.length > 0; if (all && !parts.length) parts.push(x);
  for (const f of parts) for (const v of f.split(/[:=\[\]|]/)) if (/[\/\x06]/.test(v) || v === '..') out.w.push(v);
  if (parts.length && /\.\./.test(x)) out.odd = true;
  for (const m of x.matchAll(/\b(?:textfile|filename|a?movie|subtitles|ass)=(?:filename=|f=)?([^:,;[\]]+)/g)) if (/[\/\x06]|\.\./.test(m[1]) && !out.w.includes(m[1])) out.r.push(m[1]);
  return out;
}
/* guard77：cp／mv 到「資料夾」時真正會寫的檔。回 [路徑]；整個資料夾一起複製時把裡面的 AI 設定檔也列出（deep） */
/* cp／mv 的目的地。-t 只在 -- 之前算；-t 寫在檔名後面時，Mac 版把它當檔名、最後一個才是目的地 → 兩個都看 */
function destsOf(a, args) { const e = a.indexOf('--'), i = (e < 0 ? a : a.slice(0, e)).findIndex(x => x === '-t' || x === '--target-directory' || /^-destination$/i.test(x)), last = args[args.length - 1]; if (i < 0) return last == null ? [] : [last]; const o = a[i + 1] == null ? [] : [a[i + 1]]; return a.slice(0, i).some(x => x[0] !== '-') && last != null && last !== o[0] ? o.concat(last) : o; }
function copyInto(srcs, dest, abs, dot) {
  if (/[*?[]/.test(dest)) { const all = { out: [], deep: [], dir: false }; for (const p of _globHits(abs(dest), dot).paths) { const r = copyInto(srcs, p, abs, dot); all.out.push(...r.out); all.deep.push(...r.deep); all.dir = all.dir || r.dir; } return all; }
  const d = abs(dest); let dir = /[\\/]$/.test(dest); if (_far(d)) return { out: [], deep: [], dir }; try { dir = dir || fs.statSync(d).isDirectory(); } catch (e) {} const out = [], deep = [];
  for (const s of srcs) {
    const p = abs(s), one = /[*?[]/.test(path.basename(p)) ? _globHits(p, dot).names.map(n => path.join(path.dirname(p), n)) : [p];
    for (const q of one) { let isD = false; if (!_far(q)) try { isD = fs.statSync(q).isDirectory(); } catch (e) {} const inside = isD && /[\\/]\.?$/.test(s);
      if (dir && !inside) out.push(path.join(d, path.basename(q)));
      if (isD) { const todo = [['', 0]]; let n = 0; while (todo.length && n < 3000) { const [r, l] = todo.pop(); let es = []; try { es = fs.readdirSync(path.join(q, r), { withFileTypes: true }); } catch (e) {} for (const e of es) { n++; const rr = path.join(r, e.name); if (CFG_BASES.has(e.name.toLowerCase()) || /^\.(claude|codex)$/i.test(e.name)) deep.push(rr); if (inside && !l) out.push(path.join(d, e.name)); if (e.isDirectory() && l < 6) todo.push([rr, l + 1]); } } } }
  }
  return { out, deep, dir };
}
function guardRecog(c, w, a, args, abs, g, ps, outside) {
  if (!c) return '';
  const cfg = _CFG, cmdTxt = String(w.join(' ')).slice(0, 80), askX = f => gfmt('ask_exec', { c: f || cmdTxt });
  const rt = _real(os.tmpdir()), zone = cfg && cfg.zone ? _real(cfg.zone) : '';
  const readable = p => { if (_DD.test(p) && !_can(_phys(p))) return false; return _can(_real(p)); };
  const _can = q => { return _under(q, g.proj) || _under(q, rt) || (zone && _under(q, zone)) || g.dirs.some(d => _under(q, d)) || g.files.some(f => _under(q, f)); };
  const globBad = (t, can) => { if (!/[*?[]/.test(t)) return false; const h = _globHits(abs(t), ps); return h.over || (h.dash && !/[\\/]/.test(t)) || h.links.some(f => !can(_real(f))); };   // 萬用字元對到指向外面的連結、或檔名長得像選項
  const readChk = list => { for (const t of list) { if (/^\d+$/.test(t) || DEVNULL(t)) continue; if (globBad(t, _can)) return gfmt('ask_read', { f: t }); if (/\$/.test(t) || !readable(abs(t, true))) return gfmt('ask_read', { f: t }); } return ''; };
  const outChk = list => { for (const t of list) { if (DEVNULL(t)) continue; if (globBad(t, q => !outside(q))) return gfmt('ask_outside', { f: t }); if (/\$/.test(t) || outside(abs(t, true))) return gfmt('ask_outside', { f: t }); } return ''; };
  const rel = t => !!t && !/\.\./.test(t);
  const sameReal = (x, y) => !!x && !!y && _norm(_real(x)) === _norm(_real(y));
  if (/^(python[\d.]*|py)$/.test(c)) {   // 只認「工作區 core/ 直接底下、存在的 .py」；-c／-m／-／別處的腳本／含 .. 都問（M2：.. 引號 符號連結都被 _real 解掉）
    if (!zone) return askX();
    if (/[\\/]/.test(w[0]) && !sameReal(w[0], cfg.py)) return askX();
    let i = 0;
    for (; i < a.length; i++) { const t = a[i]; if (t === '-') return askX(); if (t[0] !== '-') break; if (/^-[XW]/.test(t)) { if (t.length === 2) i++; continue; } if (/^-[IBEsSuOqvbd]+$/.test(t)) continue; return askX(); }
    const sc = a[i]; if (!sc || !rel(sc) || !/\.py$/i.test(sc)) return askX();
    const rp = _real(abs(sc)); if (_norm(path.dirname(rp)) !== _norm(path.join(zone, 'core')) || !fs.existsSync(rp)) return askX();
    return '';
  }
  const isExe = !!(cfg && cfg.exe && /[\\/]/.test(w[0]) && sameReal(w[0], cfg.exe));
  if (c === 'node' || isExe) {   // 只認 <App>/cli.js；-e／-p／--eval／--require／其他腳本都問
    if (!cfg || !cfg.app) return askX();
    const sc = a[0]; if (!sc || sc[0] === '-' || !rel(sc) || !sameReal(abs(sc), path.join(cfg.app, 'cli.js'))) return askX();
    return '';
  }
  if (c === 'ffmpeg' || c === 'ffprobe') {   // 認得；連網（://、tcp: 等）問；輸入要在可讀範圍、輸出要在專案內
    if (a.some(t => /:\/\//.test(t) || FF_PROTO.test(t))) return gfmt('ask_net', { f: cmdTxt });
    if (optRisk(c, a).run) return askX();
    /* guard77：file: 開頭也是檔案；其他包一層的協定、一次寫多個檔（tee）看不出來＝問；濾鏡字串與濾鏡腳本裡的檔案也比對；concat 清單讀得到就逐行看 */
    a = a.map(t => t.replace(/^file:(\/\/)?/i, '')); if (a.some((t, i) => (/^(?!(pipe|fd):)[a-z][a-z\d+.-]+[:,]/i.test(t) && (/^-i$/.test(a[i - 1] || '') || !/^-/.test(a[i - 1] || '') || /^(crypto|async|cache|subfile|unix|gophers?|ipfs|ipns|hls|tee|md5|data|bluray|dvd|libsmbclient|smb|amqps?|zmq|prompeg|ffrtmp\w*|rtmp\w*|srtp|icecast)[+,:]/i.test(t))) || (t === 'tee' && a[i - 1] === '-f'))) return askX();
    for (let i = 0; i < a.length; i++) {
      let t = a[i]; const pv = a[i - 1] || ''; if (/^-(\/|filter\w*_script)/.test(pv)) { const r = readChk([t]); if (r) return r; try { t = '=' + fs.readFileSync(abs(t), 'utf8').slice(0, 1e6).replace(/\s+/g, ''); t = t.replace(/^=/, ''); } catch (e) { return askX(); } }
      const ff = ffFiles(t, pv), r = (ff.odd ? askX() : '') || outChk(ff.w) || readChk(ff.r); if (r) return r;
    }
    if (c === 'ffmpeg' && a.some((t, i) => a[i - 1] === '-i' && !ffIn(a, i))) return askX();
    if (a.includes('concat') && a.some((t, i) => t === '0' && a[i - 1] === '-safe')) for (let i = 1; i < a.length; i++) if (a[i - 1] === '-i') { let x = ''; try { if (fs.statSync(abs(a[i])).size < 1e6) x = fs.readFileSync(abs(a[i]), 'utf8'); } catch (e) {} const base = path.dirname(abs(a[i])), fl = Array.from(x.matchAll(/^\s*file\s+(.+?)\s*$/gm)).map(m => WIN ? m[1].replace(/'/g, '').replace(/\\+/g, '/') : m[1].replace(/['\\]/g, '')).filter(f => !/^\w[\w+.-]+:/.test(f) || WIN).map(f => path.isAbsolute(f) ? f : path.join(base, f)); const r = readChk(fl); if (r) return r; }
    const ins = [], outs = []; for (let i = 0; i < a.length; i++) { const t = a[i]; if (t[0] === '-' && t !== '-') continue; if (/^[a-z]:\d+$/i.test(t) && /^-(select_streams|map)$/.test(a[i - 1] || '')) continue; (a[i - 1] === '-i' || c === 'ffprobe' ? ins : outs).push(t); }
    return readChk(ins) || outChk(outs);
  }
  if (!ps && SAFE_READ.has(c)) {   // 看得懂的唯讀指令：路徑參數要在專案、工作區、素材資料夾、系統暫存之內
    if (c === 'find' && a.some(x => /^-(exec|execdir|ok|okdir|delete|fprint\w*|fls)$/.test(x))) return askX();
    if (c === 'sort' && a.some(x => /^-\w*o|^--output/.test(x))) return askX();
    if (c === 'uniq' && args.length > 1) return askX();
    const or = optRisk(c, a); if (or.run) return askX(); { const r = readChk(or.p); if (r) return r; }
    if (c === 'tr' || NOPATH_ARGS.has(c)) return '';
    if ((/^(ls|du)$/.test(c) && !args.length) || (/^(find|rg|grep)$/.test(c) && args.length <= 1)) { const r = readChk(['.']); if (r) return r; }   // 沒寫路徑＝讀目前資料夾
    if (c === 'mediainfo' && a.some(t => /:\/\//.test(t))) return gfmt('ask_net', { f: cmdTxt });
    return readChk(args);
  }
  if (!ps && c === 'ln') return askX();   // 可以拿來做符號連結繞路
  if (!ps && c === 'cp' && a.some(x => /^--(l|sy)/.test(x) || /^-[^-tS]*[ls]/.test(x))) return askX();   // guard77：建連結（硬連結到素材＝改那份就改到素材）
  if (!ps && /^(mkdir|touch|tee|cp|mv)$/.test(c)) {   // 看得懂的寫入指令：目標在專案外問；cp 的來源要在可讀範圍
    if (c === 'cp') { const d = destsOf(a, args); return readChk(args.filter(x => !d.includes(x))) || outChk(d); }
    return outChk(args);
  }
  if (ps && PS_SAFE.has(c)) {   // guard77：逗號列多個路徑、-參數:路徑 也要比對；沒寫路徑＝目前資料夾
    if (/^(get-childitem|gci|ls|dir)$/.test(c) && !args.length) { const r = readChk(['.']); if (r) return r; }
    return readChk([].concat(...args.filter(x => !/^-/.test(x)).map(x => x.split(',')), ...a.map(x => /^-[a-z]+:(.+)$/i.exec(x)).filter(m => m && !/^\$(true|false|null)$/i.test(m[1])).map(m => m[1].split(','))).filter(Boolean)); }
  return askX();
}
let _T0 = 0;   // guard77：這次判斷開始的時間；超過 3 秒就不再細看
function guardBash(cmd, g, cwd, depth, ps, segs0) {   // segs0＝只重判這幾段（換一個資料夾再查一次）
  let vcwd = cwd; const res = { deny: '', ask: '' };
  if (ps && PS_NET.test(cmd)) { const m = guardMention(cmd, g, cwd); if (m) return { deny: gfmt('deny_opaque', { c: '.NET', f: path.basename(m) }) }; res.ask = gfmt('ask_unparsed', { c: '.NET' }); }
  const abs = (t, raw) => {   // raw＝保留 ..（讓 _phys 看得到連結）
    if (DEVNULL(t)) return '/dev/null';
    if (ps) t = t.replace(/\\/g, '/');
    if (ps) { t = t.replace(/^[\w.\/]*filesystem::/i, ''); if (/^(env|function|variable|alias|cert|temp|wsman|hkcu|hklm):/i.test(t)) return path.join(path.parse(path.resolve(vcwd)).root, '?' + t.replace(/\W+/g, '_')); }   // guard77：FileSystem:: 只是前綴；其他磁碟機不是專案裡的檔
    if (WIN) { t = t.replace(/^[\\/]{2}[?.][\\/]UNC[\\/]/i, '\\\\'); if (/^[\\/]{2}[?.][\\/](?![A-Za-z]:)/.test(t)) return path.join(path.parse(path.resolve(vcwd)).root, '?' + t.replace(/\W+/g, '_')); t = t.replace(/^[\\/]{2}[?.][\\/]/, ''); const m = /^\/(?:cygdrive\/)?([a-zA-Z])(?:\/(.*))?$/.exec(t); if (m) t = m[1].toUpperCase() + ':/' + (m[2] || '');
      const dv = path.resolve(vcwd).slice(0, 2), r = /^([a-zA-Z]:)(?![\\/])(.*)$/.exec(t); if (r) { if (r[1].toUpperCase() !== dv.toUpperCase()) return r[1] + '\\?' + r[2].replace(/\W+/g, '_'); t = r[2] || '.'; }   /* guard77：C:檔名＝那顆磁碟「目前的資料夾」：同一顆就照目前資料夾算，別顆看不出來 */
      if (/^[\\/](?![\\/]|dev\/)/.test(t)) t = dv + t; }   // \\?\ 前綴去掉；git-bash 的 /c/... → C:/...
    return path.isAbsolute(t) ? t : (t[0] === '~' ? path.join(os.homedir(), t.slice(1)) : raw && !ps && _DD.test(t) ? vcwd + '/' + t : path.join(vcwd, t));
  };
  const outside = p => { if (/^\/dev\/(null|fd\/\d+)$/.test(String(p).replace(/\\/g, '/'))) return false; const o = q => !_under(q, g.proj) && !_under(q, _real(os.tmpdir())); return o(_real(p)) || (_DD.test(p) && o(_phys(p))); };   /* guard77：/dev/tcp 會連網、/dev/disk 是磁碟，只有 null 與 fd 不算寫檔 */
  /* guard77：一個參數實際會碰到的檔（萬用字元展開後逐一看），全部回傳；太多看不完＝問 */
  const each = t => { const p = abs(t); if (ps || !/[*?[]/.test(t)) return [p]; const h = _globHits(p, false); if (h.over) ask(gfmt('ask_unparsed', { c: t })); return [p].concat(h.paths); };
  const inner = (s, extra) => { const r = guardBash(s, g, vcwd, depth + 1); return r; };
  const ask = x => { if (!res.ask) res.ask = x; }, stack = [], addAlt = l => { alts = [...new Set(alts.concat(l))]; if (alts.length > 8) { ask(gfmt('ask_unparsed', { c: 'cd' })); alts.length = 8; } }; let alts = [], pend = [], sureCd = true, nSub = 0;   /* guard77：alts＝cd 可能沒生效時，指令其實會在哪些資料夾跑 */
  const segs = segs0 || guardScan(cmd, ps), bgList = i => { for (let k = i + 1; k < segs.length; k++) { const p = segs[k].pre; if (/^&(?!&)/.test(p)) return true; if (!/^(&&|\|\|?)/.test(p)) return false; } return false; };   // 這一串指令最後是 &＝在背景的子程序跑
  for (let si = 0; si < segs.length; si++) { const sg = segs[si];
    if (cmd.length > 200000 || segs.length > 2000 || nSub > 60 || (_T0 && Date.now() - _T0 > 3000)) { const m = guardMention(cmd, g, vcwd); if (m) return { deny: gfmt('deny_opaque', { c: '…', f: path.basename(m) }) }; ask(gfmt('ask_unparsed', { c: cmd.slice(0, 40) })); break; }   // 太長、太多、太久：提到素材就擋，其他問
    if (!ps) {
      while (stack.length > sg.low) vcwd = stack.pop(); while (stack.length < sg.dep) stack.push(vcwd);   // ( … ) 裡的 cd 出來就還原
      if (sg.pre !== '&&') { addAlt(pend); pend = []; sureCd = true; }
    }
    for (const d of alts) if (d !== vcwd) { const r = guardBash(cmd, g, d, depth + 1, ps, [Object.assign({}, sg, { pre: '', dep: 0, low: 0 })]); if (r.deny || r.ask) ask(r.deny || r.ask); }   /* cd 可能沒成功：這段指令在每個可能停留的資料夾各查一次（素材、AI 設定檔、專案外都算），碰到就問 */
    if (!ps) {
      if (sg.bad) { const m = guardMention(cmd, g, vcwd); if (m) return { deny: gfmt('deny_opaque', { c: sg.bad, f: path.basename(m) }) }; ask(gfmt('ask_exec', { c: sg.bad })); }   // 不支援的語法
      if (sg.here) ask(gfmt('ask_exec', { c: '<<' }));
      for (const x of sg.subs) { if (++nSub > 60 || depth > 5) { const m = guardMention(x, g, vcwd); if (m) return { deny: gfmt('deny_opaque', { c: '$(…)', f: path.basename(m) }) }; ask(gfmt('ask_exec', { c: x.slice(0, 80) })); continue; } const r = guardBash(x, g, vcwd, depth + 1); if (r.deny) return r; if (r.ask) ask(r.ask); }
      const orig = sg, fill = d => Object.assign({}, orig, { w: orig.w.map(x => x.split(_P).join(d)), r: orig.r.map(x => x.split(_P).join(d)), ri: orig.ri.map(x => x.split(_P).join(d)) });
      const io = o => { for (let k = 0; k < o.r.length; k++) if (!DEVNULL(o.r[k]) && (o.rd[k] || outside(abs(o.r[k], true)))) ask(gfmt('ask_outside', { f: o.r[k] })); if (o.ri.length) { const r = guardRecog('cat', ['cat'].concat(o.ri), o.ri, o.ri, abs, g, ps, outside); if (r) ask(r); } };
      if (/\s\/|[*?[]/.test(vcwd)) orig.w.forEach((x, k) => { if (x.includes(_P)) orig.d[k] = true; });   // 資料夾名稱結尾是空白：沒加引號會被拆成兩個路徑
      Object.assign(sg, fill(orig.w.some((x, k) => orig.d[k] && x.includes(_P)) && /\s\/|[*?[]/.test(vcwd) ? '$PWD' : vcwd)); io(sg);
    }
    let w = sg.w.slice(), wd = sg.d.slice(), envBad = '', wrapBad = '';
    while (w.length && (/^[A-Za-z_]\w*=/.test(w[0]) || WRAP.has(w[0]))) {   /* aiperm M3：除了 ELECTRON_RUN_AS_NODE=1，環境變數前綴（NODE_OPTIONS／PYTHONPATH…）可以偷塞程式 → 問；sudo／xargs 包的指令看不出來 → 問 */
      if (/^[A-Za-z_]\w*=/.test(w[0])) { if (w[0] !== 'ELECTRON_RUN_AS_NODE=1') envBad = envBad || w[0].split('=')[0] + '=…'; } else if (w[0] === 'sudo' || w[0] === 'xargs') wrapBad = wrapBad || w[0];
      w.shift(); wd.shift(); }
    if ((envBad || wrapBad) && !res.ask) res.ask = gfmt('ask_exec', { c: envBad || wrapBad });
    if (ps && w[0] === '.') { w.shift(); wd.shift(); }   // . 'x.ps1'（點來源）
    const c0 = w.length ? path.basename(ps ? w[0].replace(/\\/g, '/') : w[0]).toLowerCase().replace(/\.(exe|cmd|bat|com|ps1)$/, '') : '';
    const c = ps ? (PS_ALIAS[c0] || c0) : c0;
    if (w.length && /[\\/]/.test(ps ? w[0] : w[0].replace(/\\/g, WIN ? '/' : '')) && !/^(python[\d.]*|py)$/.test(c) && !(_CFG && _CFG.exe && _norm(_real(abs(w[0]))) === _norm(_real(_CFG.exe)))) {   /* guard77：檔名叫 ls／cat 不代表就是系統的 ls；放在專案、素材、暫存、下載等資料夾裡的程式一律問 */
      const q = _real(abs(w[0])), hd = ['Downloads', 'Desktop', 'Documents'].map(x => _real(path.join(os.homedir(), x)));
      if (!path.isAbsolute(w[0]) || !outside(q) || g.dirs.concat(g.files, hd).some(d => _under(q, d))) ask(gfmt('ask_exec', { c: w[0] })); }
    if (!ps && ((!NOPATH_ARGS.has(c) && !/^(node|python[\d.]*|py)$/.test(c) && w.some((x, k) => k && wd[k] && x[0] === '-')) || (c === 'printf' && wd[1] && w[1][0] === '$' && w.length > 2))) ask(gfmt('ask_exec', { c: w.join(' ').slice(0, 80) }));   /* guard77：選項是變數或指令替換拼出來的＝不知道是哪個選項 */
    if (ps) {   // psguard：重導向目標含變數／萬用字元＝無法確認；寫入類 cmdlet 走 guardPS；要執行的程式本身是變數（& $exe）＝無法確認
      for (let k = 0; k < sg.r.length; k++) { const t = sg.r[k]; if (DEVNULL(t) || !(sg.rd[k] || /[*?[]/.test(t))) continue; const m = guardMention(cmd, g, vcwd); if (m) return { deny: gfmt('deny_opaque', { c: '>', f: path.basename(m) }) }; if (!res.ask) res.ask = gfmt('ask_unparsed', { c: '>' }); }
      if (PS_SPEC[c] || PS_OPAQUE.has(c)) {
        for (const t of sg.r) { const p = abs(t); if (guardProtected(p, g, false)) return { deny: gfmt('deny_media', { f: path.basename(t) }) }; if (isAiConfig(p, g)) return { deny: gfmt('deny_config', { f: path.basename(t) }) }; if (outside(p) && !res.ask) res.ask = gfmt('ask_outside', { f: t }); }
        const r = guardPS(c, w.slice(1), wd.slice(1), g, abs, vcwd, outside, cmd); if (r.deny) return r; if (r.ask && !res.ask) res.ask = r.ask;
        if (/^(copy-item|expand-archive|compress-archive)$/.test(c)) { const src = psTargets(c, w.slice(1), wd.slice(1)).filter(o => o.role === 'path').map(o => o.t), r2 = guardRecog('gc', ['gc'].concat(src), src, src, abs, g, ps, outside); if (r2) ask(r2); }   // guard77：來源也要在可讀範圍（跟 cp 一樣）
        continue; }
      if (w.length && wd[0]) { const m = guardMention(cmd, g, vcwd); if (m) return { deny: gfmt('deny_opaque', { c: w[0], f: path.basename(m) }) }; if (!res.ask) res.ask = gfmt('ask_unparsed', { c: w[0] }); continue; }
    }
    let a = w.slice(1);
    if (W_PS.has(c) || W_CMD.has(c)) a = a.reduce((o, x) => o.concat(x[0] === '-' || _SW.test(x) ? [x] : x.split(',')), []);
    for (const t of sg.r) for (const p of each(t)) { if (guardProtected(p, g, false)) return { deny: gfmt('deny_media', { f: path.basename(t) }) }; if (isAiConfig(p, g)) return { deny: gfmt('deny_config', { f: path.basename(t) }) }; if (outside(p) && !res.ask) res.ask = gfmt('ask_outside', { f: t }); }
    if (c === 'cd' || c === 'chdir' || c === 'set-location' || c === 'sl' || c === 'pushd' || c === 'push-location') {
      const cdTo = t => { const l = alts.map(d => { const k = vcwd; vcwd = d; const p = path.resolve(abs(t)); vcwd = k; return p; }); return l; };   // 原本就不確定在哪時，每個可能的資料夾都再往下切一次
      if (!ps) {   /* guard77：沒寫目的地＝家目錄；變數、cd -、兩個目的地看不出來＝問；不確定有沒有生效的 cd，之後新舊兩個資料夾都要檢查 */
        const v = a.filter(x => x[0] !== '-' || x === '-'), k = v.length ? a.indexOf(v[0]) : -1;
        if (v.length > 1 || (v[0] && (v[0] === '-' || /^\+\d+$/.test(v[0]) || wd[k + 1])) || (!v.length && c !== 'cd')) { ask(gfmt('ask_unparsed', { c })); }
        else { const nx = (segs[si + 1] || {}).pre || '', pipe = /^\|(?!\|)/.test(nx) || bgList(si) || /(^|[^|])\|$/.test(sg.pre), to = v.length ? abs(v[0]) : os.homedir();
          let there = false; if (!_far(to)) try { there = fs.statSync(to).isDirectory(); fs.accessSync(to, fs.constants.X_OK); } catch (e) { there = false; }
          if (a.some(x => x[0] === '-' && x !== '--' && x !== '-L') || (process.env.CDPATH && v.length && !path.isAbsolute(v[0]))) ask(gfmt('ask_unparsed', { c }));
          if (sg.r.concat(sg.ri).some(t => !DEVNULL(t)) || segs.slice(0, si).some(x => x.w[0] && !SAFE_READ.has(x.w[0]) && !/^(cd|chdir)$/.test(x.w[0]))) there = false;   // 重導向失敗就不會切；前面的指令可能把資料夾搬走
          const sure = there && !pipe && /^([;\n()&]*|&&)$/.test(sg.pre) && (!/&&/.test(sg.pre) || (sg.pre === '&&' && sureCd)); if (!sure) (pipe || /\|\|/.test(sg.pre) ? [addAlt] : [l => pend.push(...l)])[0]([vcwd]); sureCd = sure; if (sure && v.length && path.isAbsolute(v[0]) && !sg.dep && !stack.length) { alts = []; pend = []; } else if (v.length && !/[*?[]/.test(v[0])) addAlt(cdTo(v[0]));
          if (!v.length) { vcwd = to; continue; } } } 
      if (ps && a.some(x => /^(-\w+:)?[-+\u2013-\u2015]$/.test(x))) ask(gfmt('ask_unparsed', { c }));   // PowerShell 6.2 起 cd - ／ cd +＝回上／下一個資料夾：看不出會到哪裡，跟 Pop-Location 一樣問
      let ti = a.findIndex(x => x[0] !== '-' || x === '-'), t = ti >= 0 ? a[ti] : undefined; if (ps) { const pv = a.map(x => /^-(p\w*|lp|literalpath|pspath):(.+)$/i.exec(x)).find(Boolean); if (pv) { t = pv[2]; ti = -1; } }
      if (t && !(ps && ti >= 0 && wd[ti + 1]) && !(ps && !/^-[a-z]/i.test(t) && /[*?[]/.test(t)) && !(!ps && /[*?[]/.test(t))) {
        if (ps) { const to = path.resolve(abs(t)); let there = false; if (!_far(to)) try { there = fs.statSync(to).isDirectory(); } catch (e) {}   // PowerShell：資料夾不存在、在管線或背景、寫在 { } 裡、|| && 後面、前面跑過別的指令 → 不確定有沒有切成功
          if (!there || /[{}]/.test(cmd) || !/^[;\n]*$/.test(sg.pre) || /^(\|(?!\|)|&(?!&))/.test((segs[si + 1] || {}).pre || '') || segs.slice(0, si).some(x => x.w[0] && !/^(cd|chdir|sl|set-location|get-(childitem|content|item|location)|gci|gc|gi|gl|dir|type|test-path|write-(output|host))$/i.test(x.w[0]) && !SAFE_READ.has(x.w[0].toLowerCase()))) addAlt([vcwd].concat(cdTo(t))); else if (path.isAbsolute(t)) alts = []; else addAlt(cdTo(t));
          for (const x of a) if (x[0] !== '-' && x !== t) { if (/[$*?[(]/.test(x)) ask(gfmt('ask_unparsed', { c })); else addAlt([path.resolve(abs(x))].concat(cdTo(x))); } }   // -ErrorAction 之類的值分不出是不是目的地：每個字都當成可能切過去的資料夾
        vcwd = path.resolve(abs(t)); continue; }
      if (t || ps) { const m = guardMention(cmd, g, vcwd); if (m) return { deny: gfmt('deny_opaque', { c, f: path.basename(m) }) }; if (!res.ask) res.ask = gfmt('ask_unparsed', { c }); }   // rv1207：切到看不出來的資料夾（萬用字元、變數、(…)）＝之後的相對路徑都無法確認
      continue; }
    sureCd = false;
    if (!ps && (c === 'cp' || c === 'mv')) { const e = a.indexOf('--'), hd = e < 0 ? a : a.slice(0, e); a = [].concat(...hd.map(x => { const m = /^--t[a-z-]*=(.*)$/.exec(x) || /^-[^-tS]*t(.+)$/.exec(x); return m ? ['-t', m[1]] : /^--t[a-z-]*$/.test(x) || /^-[^-tS]+t$/.test(x) ? ['-t'] : [x]; }), e < 0 ? [] : a.slice(e)); }   // guard77：--target-directory=夾、-t夾 → -t 夾
    if (c === 'ffmpeg' || c === 'ffprobe') a = a.map(t => t.replace(/^file:(\/\/)?/i, ''));   // guard77：file: 開頭也是檔案
    const args = a.filter(x => (x[0] !== '-' || x === '-') && !(W_CMD.has(c) && _SW.test(x)));
    if (/^(powershell|pwsh)$/.test(c) && depth < 3) {   // powershell -Command "…"／-EncodedCommand（base64 UTF-16LE）→ 內層再掃
      const i = a.findIndex(x => /^-(c|command|encodedcommand|ec)$/i.test(x));
      if (i >= 0 && a[i + 1]) { let s = a.slice(i + 1).join(' '); if (/^-(encodedcommand|ec)$/i.test(a[i])) { try { s = Buffer.from(a[i + 1], 'base64').toString('utf16le'); } catch (e) {} } const r = guardBash(s, g, vcwd, depth + 1, true); if (r.deny) return r; if (r.ask && !res.ask) res.ask = r.ask; continue; } }
    if (c === 'cmd' && depth < 3) { const i = a.findIndex(x => /^\/[ck]$/i.test(x)); if (i >= 0 && a[i + 1]) { const r = inner(a.slice(i + 1).join(' ')); if (r.deny) return r; if (r.ask && !res.ask) res.ask = r.ask; continue; } }
    if ((/^(ba|z|da|k)?sh$/.test(c)) && depth < 3) { const i = a.indexOf('-c'); if (i >= 0 && a[i + 1]) { const r = guardBash(a[i + 1], g, vcwd, depth + 1); if (r.deny) return r; if (r.ask && !res.ask) res.ask = r.ask; continue; } }
    const hit = list => list.find(t => each(t).some(p => guardProtected(p, g, true)));
    if (/^(eval|python[\d.]*|py|node|perl|ruby|osascript|php|lua|awk)$/.test(c) && a.some(x => /^-(c|e|E|pe|pi|i)$/.test(x) || c === 'eval' || c === 'osascript')) {
      const all = guardLoadText(g); let c2 = String(cmd), nc = _flat(cmd); if (g.dirs.some(d => _norm(g.proj) !== _norm(d) && _under(g.proj, d))) for (const pj of new Set([g.proj, path.resolve(cwd)])) if (_under(_real(pj), g.proj) && !nc.includes(_flat(pj) + '/..')) { c2 = c2.split(pj).join(' '); nc = nc.split(_flat(pj)).join(' '); }   /* 專案路徑本身含素材資料夾路徑：先拿掉再比 */
      const t = all.find(p => c2.includes(p) || nc.includes(_flat(p))); if (t) return { deny: gfmt('deny_opaque', { c, f: path.basename(t) }) };
    }
    let bad = '';
    if (W_ANY.has(c)) bad = hit(args);
    else if (W_DEST.has(c)) { bad = ((c === 'xcopy' || c === 'robocopy') ? args.slice(1, 2) : destsOf(a, args)).find(d => each(d).some(p => guardProtected(p, g, false))) || ''; }
    else if (c === 'sed' && a.some(x => /^-[a-zA-Z]*i|^--in-place/.test(x))) bad = hit(args);
    else if (c === 'perl' && a.some(x => /^-\w*i/.test(x))) bad = hit(args);
    else if (c === 'dd') { const o = a.find(x => /^of=/.test(x)); bad = o && guardProtected(abs(o.slice(3)), g, false) ? o.slice(3) : ''; }
    else if (c === 'find' && a.some(x => /^(-delete|-exec|-execdir|-ok)$/.test(x))) bad = hit(args);
    else if (c === 'ffmpeg') { for (let i = 0; i < a.length; i++) { const t = a[i]; if (ffFiles(t, a[i - 1]).w.some(f => guardProtected(abs(f), g, false))) { bad = t; break; } if (t[0] === '-' || ffIn(a, i)) continue; { const u = t.replace(/^(?:[a-z][a-z\d+.-]+[:,])+(\/\/)?/i, ''); if (u !== t && guardProtected(abs(u), g, false)) { bad = u; break; } } if (each(t).some(p => guardProtected(p, g, false))) { bad = t; break; } } }
    if (bad) return { deny: gfmt('deny_media', { f: path.basename(bad) }) };
    if (!ps && (c === 'cp' || c === 'mv') && args.length > 1) {   /* guard77：目的地是資料夾時，要看實際會寫成哪個檔 */
      const ds = destsOf(a, args); for (const d of ds) { const r = copyInto(args.filter(x => x !== d), d, abs, false);
      for (const f of r.out) { if (guardProtected(f, g, false)) return { deny: gfmt('deny_media', { f: path.basename(f) }) }; if (isAiConfig(f, g)) return { deny: gfmt('deny_config', { f: path.basename(f) }) }; }
      if (c === 'cp' && r.deep.length) ask(gfmt('ask_exec', { c: 'cp ' + r.deep[0] }));
      if (!r.dir && segs.slice(0, si).some(x => x.w[0] === 'mkdir') && args.some(x => x !== d && isAiConfig(path.join(abs('.'), path.basename(x)), g))) ask(gfmt('ask_exec', { c: w.join(' ').slice(0, 80) })); } }
    { let cf = '';   /* aiperm M1：寫到 AI 設定檔（CLAUDE.md、AGENTS.md、.mcp.json、.claude／.codex 底下、Atro 自己的設定）一律擋 */
      if (W_ANY.has(c) || (c === 'sed' && a.some(x => /^-[a-zA-Z]*i|^--in-place/.test(x)))) cf = args.find(t => each(t).some(p => isAiConfig(p, g))) || '';
      else if (c === 'mkdir') cf = args.find(t => isAiConfig(abs(t), g)) || '';
      else if (c === 'ffmpeg') cf = a.find((t, i) => (t[0] !== '-' && !ffIn(a, i) && isAiConfig(abs(t), g)) || ffFiles(t, a[i - 1]).w.some(f => isAiConfig(abs(f), g))) || '';
      else if (W_DEST.has(c)) { cf = destsOf(a, args).find(d => each(d).some(p => isAiConfig(p, g))) || ''; }
      if (cf) return { deny: gfmt('deny_config', { f: path.basename(cf) }) }; }
    if (!res.ask) { const r0 = guardRecog(c, w, a, args, abs, g, ps, outside); if (r0) res.ask = r0; }   /* aiperm M3：認得而且看得出只動專案內的才免問，其餘一律問 */
  }
  return res;
}
const guardLoadText = g => g.dirs.concat(g.files, g.raw);
function guardCheck(tool, input, cwd, cfg) {   // → { deny: '原因' } | { ask: '原因' } | {}；cfg＝ai_guard.json 的內容（沒有＝舊格式）
  _CFG = cfg || null; _T0 = Date.now(); const g = guardLoad(cwd); input = input || {};
  if (/^(Edit|Write|MultiEdit|NotebookEdit)$/.test(tool)) {
    const f = input.file_path || input.notebook_path; if (!f) return {};
    const p = path.isAbsolute(f) ? f : path.join(cwd, f);
    if (guardProtected(p, g, false)) return { deny: gfmt('deny_media', { f: path.basename(f) }) };
    if (isAiConfig(p, g)) return { deny: gfmt('deny_config', { f: path.basename(f) }) };
    if (!_under(_real(p), g.proj)) return { ask: gfmt('ask_outside', { f: f }) };
    return {};
  }
  if ((tool === 'Bash' || tool === 'PowerShell') && input.command) { const r = guardBash(String(input.command), g, path.resolve(cwd), 0, tool === 'PowerShell'); return r.deny ? { deny: r.deny } : r.ask ? { ask: r.ask } : {}; }
  return {};
}
/* guard77：守衛自己出錯、太久、沒有回答時的輸出＝問（Claude 把鉤子出錯與逾時當成沒意見，會照放行） */
function guardFail(what, media) { if (media) return JSON.stringify({ hookSpecificOutput: { hookEventName: 'PreToolUse', permissionDecision: 'deny', permissionDecisionReason: gfmt('deny_opaque', { c: String(what || '?').slice(0, 40), f: path.basename(media) }) } });
  return JSON.stringify({ hookSpecificOutput: { hookEventName: 'PreToolUse', permissionDecision: 'ask', permissionDecisionReason: gfmt('ask_exec', { c: String(what || '?').slice(0, 80) }) } }); }
function guardPre(raw) { try { const j = JSON.parse(raw), c = String((j.tool_input || {}).command || (j.tool_input || {}).file_path || ''), cwd = path.resolve(j.cwd || process.cwd()); return guardMention(c, guardLoad(cwd), cwd); } catch (e) { return ''; } }   // 判斷失敗時的退路：提到素材就擋，不降成問
function guardHookJson(raw, cfgFile) {   // 鉤子 stdin → stdout 的 JSON（沒事回空字串）；cfgFile＝ai_guard.json 路徑（讀不到＝舊格式）
  let j = null; try { j = JSON.parse(raw); } catch (e) {} if (!j || typeof j !== 'object' || !j.tool_name) return guardFail('');
  let r = {}; try { r = guardCheck(j.tool_name, j.tool_input, j.cwd || process.cwd(), cfgFile ? guardCfgLoad(cfgFile) : null); } catch (e) { return guardFail(String((j.tool_input || {}).command || (j.tool_input || {}).file_path || j.tool_name), guardPre(raw)); }
  const d = r.deny ? 'deny' : r.ask ? 'ask' : ''; if (!d) return '';
  return JSON.stringify({ hookSpecificOutput: { hookEventName: 'PreToolUse', permissionDecision: d, permissionDecisionReason: r.deny || r.ask } });
}
/* 完全授權模式的參數：acceptEdits＋放行 Bash／PowerShell（psguard）／Edit／Write／NotebookEdit／Read／Glob／Grep（deny 規則優先；素材由鉤子擋） */
function fullAllowTools(zone, media) {   // aiperm M3：Read／Glob／Grep 不再全放行，只放專案（./）、工作區、素材資料夾（Read 規則會一併套到 Glob／Grep）；WebSearch 由上網開關管（allowTools 的 webOn）
  const f = x => String(x || '').replace(/\\/g, '/').replace(/\/$/, ''), r = x => 'Read(//' + x.replace(/^\//, '');
  const z = f(zone), md = (Array.isArray(media) ? media : []).map(f).filter(Boolean);
  return ['Bash', 'PowerShell', 'Edit', 'Write', 'MultiEdit', 'NotebookEdit', 'Read(./**)'].concat(z ? [r(z) + '/**)'] : []).concat(...md.map(x => [r(x) + ')', r(x) + '/**)']));
}
/* 鉤子入口：外層收 stdin、開一個子程序判斷，最多等 GUARD_MS；子程序沒說 OK 也沒回 JSON（當掉、逾時、空白）＝問。main.js 的鉤子時限 10 秒，要比它短 */
const GUARD_MS = 5000;
const _ascii = t => String(t).replace(/[\u0080-\uffff]/g, c => '\\u' + c.charCodeAt(0).toString(16).padStart(4, '0'));   // 鉤子輸出只用 ASCII：Windows 的 PowerShell 會用系統編碼轉一次，中文會壞
/* 寫進 ai_hooks.json 的守衛鉤子（2026-12-24）。Windows 指定 shell: powershell：Claude Code 不管有沒有 Git Bash 都用 PowerShell 跑它（以前寫 cmd 的 set …&&，Git Bash 不會設環境變數，守衛從沒跑過）。
   onFailure: block（CLI 2.1.295 起）＝鉤子開不起來、逾時就擋；自我檢查沒過時改 continue，不然每個動作都會被擋死 */
function guardHook(o) {   // o：{ win, cmd（Mac 整條指令）, exe, js, cfg, ok }
  const q = x => "'" + String(x).replace(/['\u2018-\u201b]/g, m => m + m) + "'";
  const h = { type: 'command', command: o.win ? "$ErrorActionPreference='Stop'; $env:ELECTRON_RUN_AS_NODE='1'; & " + q(o.exe) + ' ' + q(o.js) + ' --guard ' + q(o.cfg) + ' | ForEach-Object { $_ }; if ($null -eq $LASTEXITCODE) { exit 1 }; exit $LASTEXITCODE' : o.cmd, timeout: 30, onFailure: o.ok === false ? 'continue' : 'block' };
  if (o.win) h.shell = 'powershell'; return h;
}
/* 逾時時收掉自己開的那個程序和它底下的（kill 只收得到最外層：Windows 的 PowerShell、Mac 的 sh 底下那個會留著）。Mac 要開的時候 detached: true（自己一組） */
function killTree(k) { if (!k || !k.pid || k.exitCode !== null || k.signalCode) return; try { if (WIN) { require('child_process').spawnSync(path.join(process.env.SystemRoot || 'C:\\Windows', 'System32', 'taskkill.exe'), ['/T', '/F', '/PID', String(k.pid)], { windowsHide: true, stdio: 'ignore', timeout: 5000 }); } else process.kill(-k.pid, 'SIGKILL'); } catch (e) {} try { k.kill('SIGKILL'); } catch (e) {} }
/* 自我檢查：照 Claude Code 的跑法跑「真正寫進設定檔的那條」，送一個該擋的（改守衛自己的設定）和一個不該擋的。回 { ok, why, ms } */
function guardSelfTest(file, o) {   // o：{ cwd, env, target（該擋的檔）, ps（PowerShell 執行檔）, ms }
  const t0 = Date.now(), done = why => ({ ok: !why, why: why || '', ms: Date.now() - t0 }); let h = null;
  try { h = JSON.parse(fs.readFileSync(file, 'utf8')).hooks.PreToolUse[0].hooks[0]; if (!h.command) throw 0; } catch (e) { return Promise.resolve(done('no-hook')); }
  const one = (tool, input, want) => new Promise(res => { let out = '', fin = false, k = null; const end = w => { if (fin) return; fin = true; clearTimeout(tm); res(w); };
    const tm = setTimeout(() => { killTree(k); end('timeout'); }, o.ms || 15000);
    const f = h.shell === 'powershell' ? [o.ps || 'powershell.exe', ['-NoProfile', '-NonInteractive', '-Command', h.command]] : ['/bin/sh', ['-c', h.command]];
    try { k = spawn(f[0], f[1], { cwd: o.cwd, env: o.env, windowsHide: true, detached: !WIN, stdio: ['pipe', 'pipe', 'ignore'] }); } catch (e) { return end('spawn'); }
    k.stdout.setEncoding('utf8'); k.stdout.on('data', d => out += d); k.stdin.on('error', () => {}); k.on('error', () => end('spawn'));
    k.on('exit', c => setTimeout(() => { let r = ''; try { r = out.trim() ? JSON.parse(out).hookSpecificOutput.permissionDecision : ''; } catch (e) { r = 'bad-output'; } end(c !== 0 ? 'exit-' + c : r === want ? '' : (want || 'pass') + '-got-' + (r || 'nothing')); }, 100));   // 看的是程式結束那一刻有沒有回答，Claude Code 也是
    k.stdin.end(JSON.stringify({ hook_event_name: 'PreToolUse', tool_name: tool, tool_input: input, cwd: o.cwd })); });
  return Promise.all([one('Write', { file_path: o.target, content: '' }, 'deny'), one('Bash', { command: 'echo ok' }, '')]).then(r => done(r.find(Boolean)));
}
/* App 本體（不是當 node 跑）收到 --guard：main.js 第一行就轉到這裡。不能開視窗、不能沒回答就結束：讀不到輸入、開不了子程序都回「問」，連輸出都寫不出去就用結束碼 2（擋） */
function guardMain(argv) {
  const f = argv[argv.indexOf('--guard') + 1]; let raw = '', out = null;
  try { if (!require('tty').isatty(0)) { const b = Buffer.alloc(65536), l = []; for (let n = 0, w = 0; w < 300;) { try { n = fs.readSync(0, b, 0, b.length, null); } catch (e) { if (e.code !== 'EAGAIN') break; w++; Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 10); continue; } if (!n) break; l.push(Buffer.from(b.subarray(0, n))); } raw = Buffer.concat(l).toString('utf8'); } } catch (e) {}
  if (raw && !process.env.EDITDESK_GUARD_IN) try { const r = require('child_process').spawnSync(process.execPath, [__filename, '--guard'].concat(f ? [f] : []), { input: raw, env: Object.assign({}, process.env, { ELECTRON_RUN_AS_NODE: '1', EDITDESK_GUARD_IN: '1' }), timeout: 8000, windowsHide: true, encoding: 'utf8' }); if (r.status === 0) out = r.stdout; } catch (e) {}
  if (out === null) { try { _CFG = f ? guardCfgLoad(f) : null; } catch (e) {} out = _ascii(guardFail('?', raw ? guardPre(raw) : '')); }
  try { for (let b = Buffer.from(out), i = 0; i < b.length;) i += fs.writeSync(1, b, i); } catch (e) { process.exit(2); }
  process.exit(0);
}
if (require.main === module && process.argv[2] === '--guard-run') { let b = ''; process.stdin.setEncoding('utf8'); process.stdin.on('data', d => b += d); process.stdin.on('end', () => { process.stdout.write('PRE ' + JSON.stringify(guardPre(b)) + '\n'); process.stdout.write(guardHookJson(b, process.argv[3]) || 'OK'); }); }
if (require.main === module && process.argv[2] === '--guard') { const f = process.argv[3]; let b = '', done = false; process.stdin.setEncoding('utf8'); process.stdin.on('data', d => b += d); process.stdin.on('end', () => {
  let what = ''; const cp = require('child_process');
  const fin = o => { if (done) return; done = true; let r = String(o || '').trim(), media = ''; const m = /^PRE (.*)(?:\n|$)/.exec(r); if (m) { r = r.slice(m[0].length).trim(); try { media = JSON.parse(m[1]); } catch (e) {} } if (r === 'OK') r = ''; else { try { if (!JSON.parse(r).hookSpecificOutput) throw 0; } catch (e) { try { _CFG = f ? guardCfgLoad(f) : null; } catch (e2) {} try { const i = JSON.parse(b).tool_input || {}; what = i.command || i.file_path || ''; } catch (e2) {} r = guardFail(what, media); } } process.stdout.write(_ascii(r), () => process.exit(0)); };
  try { const k = cp.spawn(process.execPath, [__filename, '--guard-run'].concat(f ? [f] : []), { stdio: ['pipe', 'pipe', 'ignore'], windowsHide: true, env: Object.assign({}, process.env, { ELECTRON_RUN_AS_NODE: '1' }) }); let o = ''; k.stdout.setEncoding('utf8'); k.stdout.on('data', d => o += d); k.on('error', () => fin('')); k.stdin.on('error', () => {}); k.on('close', c => fin(c === 0 ? o : (/^PRE .*\n/.exec(o) || [''])[0])); setTimeout(() => { try { k.kill('SIGKILL'); } catch (e) {} fin((/^PRE .*\n/.exec(o) || [''])[0]); }, Math.min(+process.env.EDITDESK_GUARD_MS || GUARD_MS, GUARD_MS)); k.stdin.end(b); } catch (e) { fin(''); } }); }

/* ---------- 長駐對話程序 ---------- */
function chatArgs(common, o) {   // common＝終端機模式同一套（--model …、--permission-mode、--disallowedTools、--append-system-prompt、--strict-mcp-config、--mcp-config、--settings）
  const a = ['-p', '--input-format', 'stream-json', '--output-format', 'stream-json', '--verbose', '--include-partial-messages', '--permission-prompt-tool', 'stdio'].concat(common || []);
  if (o && o.resume) a.push('--resume', String(o.resume));
  return a;
}
class Chat {
  /* o：{ file, args, cwd, env, shell, onEvent(ev), onExit(code, err) } */
  constructor(o) {
    this.o = o; this.p = new Parser(); this.err = ''; this.session = ''; this.busy = false; this.seq = 0; this.dead = false;
    const p = this.proc = spawn(o.file, o.args, { cwd: o.cwd, env: o.env, windowsHide: true, stdio: ['pipe', 'pipe', 'pipe'], shell: !!o.shell });
    p.stdout.setEncoding('utf8'); p.stderr.setEncoding('utf8');
    p.stdout.on('data', d => { for (const ev of this.p.feed(d)) this.emit(ev); });
    p.stderr.on('data', d => { if (this.err.length < 4000) this.err += d; });
    p.stdin.on('error', () => {});
    p.on('error', e => { this.err += String(e); });
    p.on('exit', code => { this.dead = true; const was = this.busy; this.busy = false; try { o.onExit && o.onExit(code, this.err.trim().split('\n').slice(-3).join('\n'), was); } catch (e) {} });
  }
  emit(ev) { if (ev.t === 'init') this.session = ev.session; if (ev.t === 'result') this.busy = false; try { this.o.onEvent && this.o.onEvent(ev); } catch (e) {} }
  write(j) { if (this.dead) return false; try { this.proc.stdin.write(JSON.stringify(j) + '\n'); return true; } catch (e) { return false; } }
  send(text) { const ok = this.write({ type: 'user', message: { role: 'user', content: String(text) }, parent_tool_use_id: null, session_id: this.session || '' }); if (ok) this.busy = true; return ok; }
  answer(rid, allow, input, msg) { return this.write({ type: 'control_response', response: { subtype: 'success', request_id: rid, response: allow ? { behavior: 'allow', updatedInput: input || {} } : { behavior: 'deny', message: msg || STR.deny_msg } } }); }
  interrupt() { return this.write({ type: 'control_request', request_id: 'int_' + (++this.seq), request: { subtype: 'interrupt' } }); }
  kill() { this.dead = true; try { this.proc.stdin.end(); } catch (e) {} try { this.proc.kill(); } catch (e) {} }
}

/* ---------- AI 主動建議（#4） ----------
   註：summary／SUGGEST_SYS 是送給 AI 的提示（不是介面文字），不進字串表。
   summary：本機讀專案檔算出幾行狀態（不花用量）；key＝摘要的雜湊，狀態沒變就不再問。
   問法：短系統提示＋摘要，--tools "" 不給工具、--safe-mode 不載使用者的 CLAUDE.md／hooks／MCP，用最便宜的模型；回 JSON 陣列。 */
const rj = f => { try { return JSON.parse(fs.readFileSync(f, 'utf8')); } catch (e) { return null; } };
const ex = f => { try { return fs.statSync(f).isFile(); } catch (e) { return false; } };
const STEP_NAME = { sync: '對齊', cam_check: '機位檢查', transcript: '逐字稿', cleanup: '贅字', cuts: '停頓', switch: '機位切換', apply_cuts: '套用剪輯', project: '匯出剪輯軟體', mp4: '輸出MP4' };
function summary(proj, layout) {
  const L = [], reel = layout === 'reel';
  L.push('版面：' + (reel ? '影片剪輯（直式 REEL）' : '訪談'));
  const rs = rj(path.join(proj, 'run_state.json')); const st = (rs && rs.steps) || {};
  const done = Object.keys(STEP_NAME).filter(k => st[k] && st[k].state === 'done').map(k => STEP_NAME[k]), todo = Object.keys(STEP_NAME).filter(k => !(st[k] && st[k].state === 'done') && !/^(project|mp4)$/.test(k)).map(k => STEP_NAME[k]);
  L.push('流程已完成：' + (done.join('、') || '無') + '；未完成：' + (todo.join('、') || '無') + (rs && rs.waiting ? '；停在檢查點等確認' : ''));
  let tx = false; try { tx = fs.readdirSync(path.join(proj, 'talk')).some(f => /^transcript_[^.]+\.json$/.test(f) && f !== 'transcript_edits.json'); } catch (e) {}
  L.push('逐字稿：' + (tx ? '有' : '沒有'));
  const mc = rj(path.join(proj, 'talk', 'manual_cuts.json')); const nCut = Array.isArray(mc) ? mc.length : mc && Array.isArray(mc.remove) ? mc.remove.length : 0;
  if (!reel) L.push('手動剪輯：' + nCut + ' 處');
  if (reel) {
    const s = rj(rp(proj, 'story.json')); const story = (s && s.story) || [];
    L.push('影片剪輯片段：' + story.length + ' 段' + (s && s.total_s ? '，總長 ' + Math.round(s.total_s) + ' 秒' : ''));
    const m = rj(rp(proj, 'music.json')); L.push('音樂：' + (m && Array.isArray(m.music) && m.music.length ? '有' : '沒有'));
    const se = rj(rp(proj, 'settings.json')); L.push('字幕：' + (se && se.captions && se.captions.enabled ? '開' : '關'));
  } else L.push('字幕檔：' + (ex(path.join(proj, 'captions', 'captions.srt')) ? '有' : '沒有'));
  let exp = []; try { exp = fs.readdirSync(path.join(proj, 'exports')).filter(f => /\.(mp4|fcpxml|xml)$/i.test(f)); } catch (e) {}
  const outs = [exp.some(f => /\.mp4$/i.test(f)) ? 'MP4' : '', exp.some(f => /\.(fcpxml|xml)$/i.test(f)) ? '剪輯軟體檔' : ''].filter(Boolean);
  L.push('已輸出：' + (outs.join('、') || '無'));
  const text = L.join('\n');
  return { text, key: crypto.createHash('sha1').update(text).digest('hex').slice(0, 12) };
}
/* ---------- 教學（tutor，2026-12-02）：給右欄 AI 的「當次素材」狀態（node desktop/cli.js tutor）----------
   註：跟 summary 一樣是送給 AI 的資料，不是介面文字，不進字串表。本機讀專案檔，不跑分析、不花用量。
   回 { text（幾行白話）, facts（數字：版面、機位、講者／分軌、主混音、長度、流程、逐字稿、字幕、短片段數…）, next（照規則的下一步提示，給 AI 參考，AI 自己用白話講） } */
function tutorBrief(proj, layout, o) {
  o = o || {}; const reel = layout === 'reel', sub = !!o.sub, F = { layout: reel ? 'reel' : sub ? 'sub' : 'talk' };
  const pj = rj(path.join(proj, 'project.json')) || {}, rs = rj(path.join(proj, 'run_state.json')) || {}, st = rs.steps || {};
  F.project = pj.name || path.basename(proj);
  F.steps_done = Object.keys(st).filter(k => st[k] && st[k].state === 'done'); F.steps_running = Object.keys(st).filter(k => st[k] && st[k].state === 'running'); F.waiting = !!rs.waiting;
  const durs = rj(path.join(proj, 'cache_durations.json')) || {}, dmax = Object.values(durs).reduce((m, v) => Math.max(m, Number(v) || 0), 0);
  let tx = false; try { tx = fs.readdirSync(path.join(proj, 'talk')).some(f => /^transcript_[^.]+\.json$/.test(f) && f !== 'transcript_edits.json'); } catch (e) {}
  let exp = []; try { exp = fs.readdirSync(path.join(proj, 'exports')).filter(f => /\.(mp4|fcpxml|xml|srt|vtt)$/i.test(f)); } catch (e) {}
  F.exports = { mp4: exp.filter(f => /\.mp4$/i.test(f)).length, edit: exp.filter(f => /\.(fcpxml|xml)$/i.test(f)).length, subs: exp.filter(f => /\.(srt|vtt)$/i.test(f)).length };
  F.transcript = tx; const L = [], next = [], mm = s => s >= 60 ? Math.round(s / 60) + ' 分鐘' : Math.round(s) + ' 秒';
  if (reel) {
    const s = rj(rp(proj, 'story.json')) || {}, story = s.story || [], media = s.media || [];
    F.media = { video: media.filter(m => m.kind === 'video').length, image: media.filter(m => m.kind === 'image').length };
    F.clips = story.length; F.total_s = Math.round((Number(s.total_s) || 0) * 10) / 10; F.target_s = (pj.output || {}).target_seconds || null;
    const m = rj(rp(proj, 'music.json')) || {}, se = rj(rp(proj, 'settings.json')) || {}, vo = rj(rp(proj, 'voice.json')) || {}, cards = rj(rp(proj, 'cards.json')) || {};
    F.music = Array.isArray(m.music) ? m.music.filter(x => x.kind !== 'sfx').length : 0; F.captions = !!(se.captions && se.captions.enabled);
    F.voice = Array.isArray(vo.voice) ? vo.voice.length : Array.isArray(vo) ? vo.length : 0; F.cards = Array.isArray(cards.cards) ? cards.cards.length : Array.isArray(cards) ? cards.length : 0;
    F.analyzed = ['windows', 'select'].every(k => F.steps_done.includes(k)); F.auto_captions = story.some(c => Array.isArray(c.captions_auto) && c.captions_auto.length);
    L.push('版面：影片剪輯（直式 1080×1920）');
    L.push('素材：影片 ' + F.media.video + ' 支、照片 ' + F.media.image + ' 張');
    L.push('時間軸：' + F.clips + ' 段' + (F.clips ? '，總長 ' + F.total_s + ' 秒' : '') + (F.target_s ? '（目標 ' + F.target_s + ' 秒）' : ''));
    L.push('AI 分析（候選片段＋挑亮點）：' + (F.analyzed ? '做過' : '沒做'));
    L.push('音樂 ' + F.music + ' 條、口白 ' + F.voice + ' 段、字卡 ' + F.cards + ' 張、字幕 ' + (F.captions ? '開' : '關') + (F.auto_captions ? '（有語音字幕）' : ''));
    if (!F.media.video && !F.media.image) next.push('add_media'); else if (!F.clips) next.push(F.analyzed ? 'auto_arrange' : 'analyze_then_arrange');
    else { if (!F.captions) next.push('captions'); if (!F.music) next.push('music'); next.push('export'); }
  } else {
    const pc = pj.podcast || {}, sp = Array.isArray(pc.speakers) ? pc.speakers : [];
    const cams = new Set(sp.map(x => x && x.camera).filter(Boolean)); if (pc.wide && pc.wide.camera) cams.add(pc.wide.camera);
    F.cameras = cams.size; F.speakers = sp.map(x => x && x.name).filter(Boolean); F.tracks = sp.filter(x => x && x.audio && x.audio.file).length;
    F.mix = !!(pc.main_audio && pc.main_audio.file); F.wide = !!(pc.wide && pc.wide.camera); F.dur_s = Math.round(dmax);
    F.captions = ex(path.join(proj, 'captions', 'captions.srt'));
    const mc = rj(path.join(proj, 'talk', 'manual_cuts.json')); F.manual_cuts = Array.isArray(mc) ? mc.length : 0;
    L.push('版面：' + (sub ? '字幕（單支成片聽寫）' : '訪談'));
    if (!sub) L.push('機位 ' + F.cameras + ' 台' + (F.wide ? '（含全景）' : '') + '、講者 ' + F.speakers.length + ' 位' + (F.speakers.length ? '（' + F.speakers.join('、') + '）' : '') + '、分軌錄音 ' + F.tracks + ' 軌、主混音 ' + (F.mix ? '有' : '沒有'));
    L.push('長度：' + (F.dur_s ? '約 ' + mm(F.dur_s) : '還不知道（素材還沒掃）'));
    L.push('流程完成：' + (F.steps_done.map(k => STEP_NAME[k] || k).join('、') || '還沒跑') + (F.steps_running.length ? '；正在跑：' + F.steps_running.join('、') : '') + (F.waiting ? '；停在檢查點等確認' : ''));
    L.push('逐字稿 ' + (tx ? '有' : '沒有') + '、字幕檔 ' + (F.captions ? '有' : '沒有') + (sub ? '' : '、手動剪 ' + F.manual_cuts + ' 處'));
    if (!F.dur_s && !sp.length) next.push('add_media'); else if (!tx) next.push(sub ? 'sub_run' : 'run_pipeline'); else if (!F.captions) next.push('captions'); else next.push(sub ? 'sub_export' : 'export');
  }
  L.push('已輸出：MP4 ' + F.exports.mp4 + '、剪輯軟體檔 ' + F.exports.edit + (F.exports.subs ? '、字幕檔 ' + F.exports.subs : ''));
  if (o.tutor) F.last_point = o.tutor;
  return { text: L.join('\n'), facts: F, next };
}
const SUGGEST_SYS = '你是剪輯軟體 ' + (process.env.EDITDESK_APP_NAME || 'Atro') + ' 裡的助理。根據使用者專案的狀態，提出 2 到 4 個「使用者下一步可以請你做的事」。每個是使用者會直接送給你的一句繁體中文請求，12 字以內、祈使句、不加括號或標點結尾，依急迫程度排序；已完成的事不要再提。只輸出 JSON 字串陣列，不要其他文字。';
const suggestPrompt = sum => '專案狀態：\n' + sum.text;
function suggestArgs(model, safe) { return ['-p', '--output-format', 'json', '--model', model, '--tools', '', '--strict-mcp-config', '--no-session-persistence', '--system-prompt', SUGGEST_SYS].concat(safe ? ['--safe-mode'] : []); }
function parseSuggest(out) {
  let r = String(out || ''); try { const j = JSON.parse(r); if (j && typeof j.result === 'string') r = j.result; } catch (e) {}
  const m = r.match(/\[[\s\S]*\]/); if (!m) return [];
  let a = []; try { a = JSON.parse(m[0]); } catch (e) { return []; }
  return (Array.isArray(a) ? a : []).map(x => String(x || '').replace(/[（(].*?[）)]/g, '').replace(/[。．.！!]+$/, '').trim()).filter(x => x && x.length <= 20).slice(0, 4);
}

/* 字幕「翻譯英文內容」（C4，2026-11-24 作者）：跟「AI 建議」同一條一次性 claude -p 通道（不開工具、不載 MCP、不存對話）；一批最多 TR_BATCH 條，輸入 {"1":"原文",…}，輸出 {"1":"譯文",…} */
const TR_BATCH = 20;
const TR_SYS = '你是影片字幕翻譯員。使用者給你一個 JSON 物件，鍵是編號、值是一條字幕的原文（英文為主，可能夾中文）。把每條翻成自然口語的台灣繁體中文字幕：一條字幕一句、簡短、不加註解；人名、品牌、產品與程式名稱、縮寫保留原文；原文已是中文的原樣照抄。只輸出一個 JSON 物件，鍵與輸入相同，值是譯文，不要其他文字、不要 markdown。';
const translatePrompt = items => JSON.stringify(Object.fromEntries(items.map((x, i) => [String(i + 1), x.t])));
function translateArgs(model, safe) { return ['-p', '--output-format', 'json', '--model', model, '--tools', '', '--strict-mcp-config', '--no-session-persistence', '--system-prompt', TR_SYS].concat(safe ? ['--safe-mode'] : []); }
function parseTranslate(out, n) {                          // → 長度 n 的陣列（缺的／空的＝''）；整批讀不懂＝全空
  let r = String(out || ''); try { const j = JSON.parse(r); if (j && typeof j.result === 'string') r = j.result; } catch (e) {}
  const m = r.match(/\{[\s\S]*\}/); let o = {}; try { o = JSON.parse(m ? m[0] : '{}'); } catch (e) { o = {}; }
  return Array.from({ length: n }, (_, i) => { const v = o && typeof o === 'object' ? o[String(i + 1)] : ''; return typeof v === 'string' ? v.replace(/\s+/g, ' ').trim() : ''; });
}

/* A8 S8：AI 這次工具呼叫前說的最後一句話（游標旁「一句話」的來源）：依句號／驚嘆號／問號／換行切句，取最後一個非空的句子（保留句尾標點；游標旁再截 24 字） */
function lastSentence(text) { const L = String(text || '').split(/(?<=[。！？!?\n])/).map(x => x.replace(/\s+/g, ' ').trim()).filter(Boolean); return L.length ? L[L.length - 1] : ''; }

module.exports = { setT, tutorBrief, lastSentence, PLAN_TYPE_KEY, parsePlan, planAllows, toolPlanType, STR, fmt, Parser, Chat, chatArgs, scopeArgs, allowTools, guardCheck, guardLoad, guardCfgLoad, guardHookJson, guardHook, guardSelfTest, guardMain, fullAllowTools, GUARD_STR, toolLabel, CodexParser, CodexChat, codexChatArgs, codexCmdLabel, summary, suggestArgs, suggestPrompt, parseSuggest, TR_BATCH, TR_SYS, translatePrompt, translateArgs, parseTranslate, SUGGEST_SYS };
