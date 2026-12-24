/* 假 Codex CLI（cdx #30 測試用，不連網、不登入、不花用量）：main.js 在 EDITDESK_UITEST／EDITDESK_REELTEST＋EDITDESK_TEST_CHAT_CODEX 時用 Electron 當 node 跑這支；chattest.js 直接用 node 跑。
   參數照 main.js codexChatArgs：exec [resume] <選項…> [<thread_id>] -　（提示從 stdin 讀）。一次一回合，印完 turn.completed 就結束（跟真的 codex exec 一樣）。
   事件格式＝codex-cli 0.169 exec --json（錄的夾具 fixtures/codex_read.jsonl、codex_edit.jsonl）。
      含「改」：說一句 → command_execution 讀 logic.json → file_change 真的改 logic.json 的 params.podcast.switch.cutaway_s（+1）→ 回報
      含「慢」：開始一個 command_execution 後停住，等 SIGINT／SIGTERM 才結束（測停止鈕）
      含「壞」：turn.failed
      其他：重播 fixtures/codex_read.jsonl
   每次呼叫在 FAKE_CODEX_LOG 記一行：new／resume <id>、帶了哪些護欄參數、提示。 */
const fs = require('fs'), path = require('path');
const argv = process.argv.slice(2), out = j => process.stdout.write(JSON.stringify(j) + '\n'), sleep = ms => new Promise(r => setTimeout(r, ms));
const logf = process.env.FAKE_CODEX_LOG; const note = s => { if (logf) try { fs.appendFileSync(logf, s + '\n'); } catch (e) {} };
const resume = argv[1] === 'resume', TID = resume ? argv[argv.length - 2] : '01a1eca2-0000-7000-8000-0000000000cd';
const has = s => argv.some(a => String(a).includes(s));
/* N2 親友版：登入狀態（$HOME/.fake_ai_state.json 的 codex 欄：ok／out／expired／plan／quota；沒有檔＝ok；plan、quota 只影響 exec），同 fake_claude.js：login status／login／互動式／exec 過期 */
const AUTHF = path.join(require('os').homedir(), '.fake_ai_state.json');
const authGet = () => { try { return JSON.parse(fs.readFileSync(AUTHF, 'utf8')).codex || 'ok'; } catch (e) { return 'ok'; } };
const authSet = v => { let o = {}; try { o = JSON.parse(fs.readFileSync(AUTHF, 'utf8')); } catch (e) {} o.codex = v; fs.writeFileSync(AUTHF, JSON.stringify(o)); };
const EXPIRED_MSG = 'unexpected status 401 Unauthorized: Your access token could not be refreshed because your refresh token was already used. Please log out and sign in again.';
if (argv[0] === '--version') console.log('codex-cli 0.999.0');
else if (argv[0] === 'login' && argv[1] === 'status') { const st = authGet(); console.log(st === 'out' ? 'Not logged in' : 'Logged in using ChatGPT'); process.exit(st === 'out' ? 1 : 0); }
else if (argv[0] === 'login') {
  process.stdout.write('Starting local login server on http://localhost:1455.\r\nIf your browser did not open, navigate to this URL to authenticate:\r\n\r\nhttps://auth.openai.com/oauth/authorize?response_type=code&client_id=fake-n2\r\n');
  let b = ''; process.stdin.setEncoding('utf8');   // 測試用：終端機輸入一行＝瀏覽器那邊登入完成（fail＝失敗）
  process.stdin.on('data', d => { b += d; const m = b.match(/^([^\r\n]*)[\r\n]/); if (!m) return; if (/^fail:/.test(m[1])) { process.stdout.write('\r\n' + m[1].slice(5) + '\r\n'); process.exit(1); }   /* aiboard：fail:<訊息>＝登入失敗並印出那段錯誤（測白話原因） */
  if (/fail/i.test(m[1])) { process.stdout.write('\r\nLogin was not completed\r\n'); process.exit(1); } authSet('ok'); process.stdout.write('\r\nSuccessfully logged in\r\n'); process.exit(0); });
  process.stdin.on('end', () => process.exit(1));
} else if (argv[0] !== 'exec') {   // 互動式（pty）
  process.stdout.write(authGet() === 'expired' ? '\x1b[31m■ ' + EXPIRED_MSG + '\x1b[0m\r\n' : '>_ fake Codex ready\r\n'); process.stdin.resume(); setInterval(() => {}, 1000);
} else {
let inp = ''; process.stdin.setEncoding('utf8'); process.stdin.on('data', d => { inp += d; });
process.stdin.on('end', () => run(inp.trim()).catch(e => { process.stderr.write(String(e)); process.exit(1); }));
}
async function run(text) {
  note((resume ? 'resume ' + TID : 'new') + ' json=' + has('--json') + ' sandbox=' + has('sandbox_mode="workspace-write"') + ' notmp=' + has('exclude_slash_tmp=true') + ' never=' + has('approval_policy="never"') + ' nouser=' + has('--ignore-user-config') + ' ctx=' + has('developer_instructions=') + ' stdin=' + (argv[argv.length - 1] === '-') + ' | ' + text);
  out({ type: 'thread.started', thread_id: TID }); out({ type: 'turn.started' });
  if (authGet() === 'expired') { out({ type: 'error', message: EXPIRED_MSG }); out({ type: 'turn.failed', error: { message: EXPIRED_MSG } }); return; }   // N2：對話回合遇到登入過期
  if (authGet() === 'slow') await sleep(3000);   // aiboard：慢 3 秒再照常回
  if (authGet() === 'plan') { const m = 'unexpected status 403 Forbidden: Your ChatGPT plan does not include Codex. Upgrade your plan to use Codex.'; out({ type: 'error', message: m }); out({ type: 'turn.failed', error: { message: m } }); process.exitCode = 1; return; }   // aiboard D4：方案不含
  if (authGet() === 'quota') { const m = "You've hit your usage limit. Upgrade to Pro (https://openai.com/chatgpt/pricing) or try again in 2 days 3 hours."; out({ type: 'error', message: m }); out({ type: 'turn.failed', error: { message: m } }); process.exitCode = 1; return; }   // aiboard D4：額度用完
  const item = (ev, it) => out({ type: 'item.' + ev, item: it });
  if (/You translate the user interface/.test(text)) {   /* aitrans 介面翻譯（提示＝系統說明＋空行＋JSON）：見 fixtures/fake_uitrans.js */
    const code = (text.match(/language code ([\w-]+)/) || [])[1] || 'xx', t = await require('./fake_uitrans').translate(text.slice(text.indexOf('\n\n{') + 2), code);
    if (t.fail) { out({ type: 'turn.failed', error: { message: t.fail } }); process.exit(1); }
    item('completed', { id: 'item_0', type: 'agent_message', text: JSON.stringify(t.out) }); out({ type: 'turn.completed', usage: { input_tokens: 1, cached_input_tokens: 0, output_tokens: 1 } }); return;
  }
  if (/慢/.test(text)) {
    item('started', { id: 'item_0', type: 'command_execution', command: '/bin/zsh -lc "python -I core/run_pipeline.py --project . --only transcript"', aggregated_output: '', exit_code: null, status: 'in_progress' });
    const stop = () => process.exit(130); process.on('SIGINT', stop); process.on('SIGTERM', stop); setInterval(() => {}, 1000); return;
  }
  if (/壞/.test(text)) { out({ type: 'error', message: 'stream disconnected' }); out({ type: 'turn.failed', error: { message: 'stream disconnected before completion' } }); return; }
  if (/改/.test(text)) {
    const f = path.join(process.cwd(), 'logic.json');
    item('completed', { id: 'item_0', type: 'agent_message', text: '好，我來把機位切換的插入長度調一下。' }); await sleep(40);
    const rd = { id: 'item_1', type: 'command_execution', command: "/bin/zsh -lc \"sed -n '1,80p' logic.json\"", aggregated_output: '', exit_code: null, status: 'in_progress' };
    item('started', rd); await sleep(40); item('completed', Object.assign({}, rd, { aggregated_output: '{}', exit_code: 0, status: 'completed' }));
    const fc = { id: 'item_2', type: 'file_change', changes: [{ path: f, kind: 'update' }], status: 'in_progress' };
    item('started', fc);
    let L = {}; try { L = JSON.parse(fs.readFileSync(f, 'utf8')); } catch (e) {} L.params = L.params || {}; L.params['podcast.switch.cutaway_s'] = (Number(L.params['podcast.switch.cutaway_s']) || 4) + 1;
    fs.writeFileSync(f, JSON.stringify(L, null, 1)); await sleep(40);
    item('completed', Object.assign({}, fc, { status: 'completed' }));
    item('completed', { id: 'item_3', type: 'agent_message', text: '改好了：\n- **插入長度** 加 1 秒\n- 其他不動' });
    out({ type: 'turn.completed', usage: { input_tokens: 1, cached_input_tokens: 0, output_tokens: 1 } }); return;
  }
  const L = fs.readFileSync(path.join(__dirname, 'codex_read.jsonl'), 'utf8').split('\n').filter(Boolean);
  for (const line of L) { const x = JSON.parse(line); if (x.type === 'thread.started' || x.type === 'turn.started') continue; process.stdout.write(line + '\n'); await sleep(15); }
}
