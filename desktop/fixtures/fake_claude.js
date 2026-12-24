/* 假 Claude Code CLI（W12 測試用，不連網、不登入、不花用量）：main.js 在 EDITDESK_UITEST／EDITDESK_REELTEST＋EDITDESK_TEST_CHAT_CLI 時用 Electron 當 node 跑這支。
   ① --output-format json（AI 建議）：讀 stdin 提示，回固定 3 個建議；每呼叫一次在 FAKE_CLAUDE_LOG 記一行 suggest（測「狀態沒變不重問」）
   ② stream-json 對話：init → 依使用者訊息
      含「改」：說一句 → Edit logic.json → 權限詢問（control_request can_use_tool）→ 允許才真的改 logic.json 的 params.podcast.switch.cutaway_s（+1）→ 回報
      含「慢」：開始跑一個工具後停住，等 interrupt 才結束（測停止鈕）
      含「找素材」（aifetch）：WebSearch／WebFetch 照 --allowedTools 決定問不問、curl 照 --disallowedTools 擋、抓素材走 cli.js fetch
      含「剪成短片／怎麼用」（tutor）：cli.js tutor → 依素材講 → cli.js point 逐步指（auto 用 --wait 等使用者按）
      含「分類素材」（bin 任務）：跑 core/bin_tags.py --brief 取素材 id → 分兩類用 --custom - 寫回（KACHA_PY 指定 python，預設 python3）
      其他：照錄好的 fixtures/chat_echo.jsonl 重播（真 CLI 2.1.326 錄的，含 partial 串流）
   夾具格式＝Claude Code 的 stream-json（--verbose --include-partial-messages --permission-prompt-tool stdio）。 */
const fs = require('fs'), path = require('path');
const argv = process.argv.slice(2), out = j => process.stdout.write(JSON.stringify(j) + '\n'), sleep = ms => new Promise(r => setTimeout(r, ms));
const logf = process.env.FAKE_CLAUDE_LOG; const note = s => { if (logf) try { fs.appendFileSync(logf, s + '\n'); } catch (e) {} };
const SID = '00000000-0000-4000-8000-0000000000fa';
/* N2 親友版：登入狀態（$HOME/.fake_ai_state.json 的 claude 欄：ok／out／expired／plan／quota；沒有檔＝ok；plan、quota 只影響 --output-format json 的呼叫＝登入後試一句）。由暫存 HOME 的 ~/.local/bin/claude 包裝呼叫（desktop/fixtures/fake_cli_wrap.sh 假安裝器寫的）
   auth status：out＝loggedIn false（結束碼 1）；expired＝照樣說已登入（最壞情況：只有用的時候才知道過期）
   auth login：印登入網址＋「Paste code」，等終端機輸入一行（＝貼代碼）→ 改成 ok、結束碼 0；輸入 fail＝結束碼 1
   沒帶 --output-format＝互動式（右欄終端機）：expired 印真 CLI 的 401 訊息；其他印一行後待命 */
const AUTHF = path.join(require('os').homedir(), '.fake_ai_state.json');
const authGet = () => { try { return JSON.parse(fs.readFileSync(AUTHF, 'utf8')).claude || 'ok'; } catch (e) { return 'ok'; } };
const authSet = v => { let o = {}; try { o = JSON.parse(fs.readFileSync(AUTHF, 'utf8')); } catch (e) {} o.claude = v; fs.writeFileSync(AUTHF, JSON.stringify(o)); };
const EXPIRED_MSG = 'API Error: 401 {"type":"error","error":{"type":"authentication_error","message":"OAuth token has expired. Please obtain a new token or refresh your existing token."}} · Please run /login';
const AUTH_CMD = argv[0] === 'auth' || argv[0] === '--version' || !argv.includes('--output-format');
if (argv[0] === '--version') console.log('2.1.999 (Claude Code)');
else if (argv[0] === 'auth' && argv[1] === 'status') { const st = authGet(); process.stdout.write(JSON.stringify({ loggedIn: st !== 'out', authMethod: st !== 'out' ? 'claude.ai' : 'none', apiProvider: 'firstParty' }, null, 2) + '\n'); process.exit(st === 'out' ? 1 : 0); }
else if (argv[0] === 'auth' && argv[1] === 'login') {
  process.stdout.write('Opening browser to sign in…\r\nIf the browser didn\'t open, visit: https://claude.ai/oauth/authorize?code=true&client_id=fake-n2\r\nPaste code here if prompted > ');
  let b = ''; process.stdin.setEncoding('utf8'); try { process.stdin.setRawMode && process.stdin.setRawMode(false); } catch (e) {}
  process.stdin.on('data', d => { b += d; const m = b.match(/^([^\r\n]*)[\r\n]/); if (!m) return; if (/^fail:/.test(m[1])) { process.stdout.write('\r\n' + m[1].slice(5) + '\r\n'); process.exit(1); }   /* aiboard：fail:<訊息>＝登入失敗並印出那段錯誤（測白話原因） */
  if (/fail/i.test(m[1]) || !m[1].trim()) { process.stdout.write('\r\nLogin failed.\r\n'); process.exit(1); } authSet('ok'); process.stdout.write('\r\nLogin successful.\r\n'); process.exit(0); });
  process.stdin.on('end', () => process.exit(1));
} else if (AUTH_CMD) {   // 互動式（pty）
  process.stdout.write(authGet() === 'expired' ? '\x1b[31m' + EXPIRED_MSG + '\x1b[0m\r\n' : '✻ fake Claude Code ready\r\n'); process.stdin.resume(); setInterval(() => {}, 1000);
} else if (argv[argv.indexOf('--output-format') + 1] === 'json') {
  let inp = ''; process.stdin.on('data', d => { inp += d; }); process.stdin.on('end', async () => {
    const st0 = authGet(); note('json ' + st0 + (/Reply with the single word OK/.test(argv.join(' ')) ? ' probe' : ''));   /* aiboard D4：登入後試一句（plan＝方案不含 Claude Code、quota＝額度用完；auth status 照樣說已登入） */
    if (st0 === 'slow') await sleep(3000);   /* aiboard：慢 3 秒再照常回（截「正在確認帳號」） */
    if (st0 === 'expired') { out({ type: 'result', subtype: 'success', is_error: true, result: 'Failed to authenticate. ' + EXPIRED_MSG, total_cost_usd: 0, session_id: SID }); process.exit(1); }
    if (st0 === 'plan') { out({ type: 'result', subtype: 'success', is_error: true, result: 'Your organization does not have access to Claude Code. Upgrade to Claude Pro or Max to use Claude Code.', total_cost_usd: 0, session_id: SID }); process.exit(1); }
    if (st0 === 'quota') { out({ type: 'result', subtype: 'success', is_error: true, result: 'Claude AI usage limit reached. Your limit will reset at 3pm.', total_cost_usd: 0, session_id: SID }); process.exit(1); }
    const sp = argv[argv.indexOf('--system-prompt') + 1] || '';
    if (/You translate the user interface/.test(sp)) {   /* aitrans 介面翻譯：見 fixtures/fake_uitrans.js */
      const code = (sp.match(/language code ([\w-]+)/) || [])[1] || 'xx', t = await require('./fake_uitrans').translate(inp, code);
      if (t.fail) { process.stderr.write(t.fail + '\n'); process.exit(1); }
      out({ type: 'result', subtype: 'success', is_error: false, result: '```json\n' + JSON.stringify(t.out) + '\n```', total_cost_usd: 0, session_id: SID }); return; }
    if (/字幕翻譯員/.test(sp)) {   /* C4 字幕翻譯：輸入 {"1":"原文",…} → 輸出 {"1":"【譯】原文",…}；原文含 FAIL＝那條不回（測部分失敗＋重試）、含 SLOW＝這批等 4 秒（測取消）；每次呼叫記一行 translate <條數>｜<原文…> */
      let o = {}; try { o = JSON.parse(inp); } catch (e) {}
      const ks = Object.keys(o); note('translate ' + ks.length + '｜' + ks.map(k => o[k]).join('｜'));
      if (ks.some(k => /SLOW/.test(o[k]))) await sleep(4000);
      const r = {}; for (const k of ks) if (!/FAIL/.test(o[k])) r[k] = '【譯】' + o[k];
      out({ type: 'result', subtype: 'success', is_error: false, result: JSON.stringify(r), total_cost_usd: 0, session_id: SID }); return; }
    note('suggest ' + inp.split('\n').length);
    out({ type: 'result', subtype: 'success', is_error: false, result: '["幫我上字幕", "排成 30 秒", "把廢話剪掉"]', total_cost_usd: 0, session_id: SID }); });
} else {
  note('chat ' + (argv.includes('--resume') ? 'resume' : 'new') + (argv.includes('--append-system-prompt') ? ' ctx' : '') + (argv.includes('--disallowedTools') ? ' deny' : '') + (argv.includes('stdio') ? ' stdio' : ''));
  { const si = argv.indexOf('--append-system-prompt'), sp = si >= 0 ? String(argv[si + 1] || '') : '', i = sp.indexOf('使用者的規則（');   /* aimem1：記下系統提示裡的規則段（測試檢查有沒有帶進來） */
    note('memctx ' + (i >= 0 ? sp.slice(i, i + 900).replace(/\n/g, '⏎') : sp.includes('還沒有任何規則') ? 'none' : sp.includes('總開關關了') ? 'off' : 'absent')); }
  out({ type: 'system', subtype: 'init', session_id: SID, model: argv[argv.indexOf('--model') + 1] || '', cwd: process.cwd(), permissionMode: 'manual', apiKeySource: 'none' });
  let buf = '', n = 0; const waits = {};
  const wait = rid => new Promise(r => { waits[rid] = r; });
  process.stdin.setEncoding('utf8');
  process.stdin.on('data', d => { buf += d; let k; while ((k = buf.indexOf('\n')) >= 0) { const line = buf.slice(0, k); buf = buf.slice(k + 1); let j; try { j = JSON.parse(line); } catch (e) { continue; } handle(j); } });
  process.stdin.on('end', () => process.exit(0));
  const msg = (id, blocks) => out({ type: 'assistant', message: { id, type: 'message', role: 'assistant', model: 'fake', content: blocks }, parent_tool_use_id: null, session_id: SID });
  const say = async (id, parts) => { out({ type: 'stream_event', event: { type: 'message_start', message: { id, type: 'message', role: 'assistant', content: [] } }, session_id: SID });
    for (const p of parts) { out({ type: 'stream_event', event: { type: 'content_block_delta', index: 0, delta: { type: 'text_delta', text: p } }, session_id: SID }); await sleep(60); }
    msg(id, [{ type: 'text', text: parts.join('') }]); };
  const result = (ok, text, sub) => out({ type: 'result', subtype: sub || (ok ? 'success' : 'error_during_execution'), is_error: !ok, result: text || '', total_cost_usd: 0, duration_ms: 10, session_id: SID });
  async function handle(j) {
    if (j.type === 'control_response') { const r = j.response || {}; const f = waits[r.request_id]; if (f) { delete waits[r.request_id]; f(r.response || {}); } return; }
    if (j.type === 'control_request' && j.request && j.request.subtype === 'interrupt') { out({ type: 'control_response', response: { subtype: 'success', request_id: j.request_id } }); const f = waits.__int; if (f) { delete waits.__int; f(); } return; }
    if (j.type !== 'user') return;
    const text = String((j.message || {}).content || ''); n++; note('user ' + text);
    if (authGet() === 'expired') { result(false, 'Failed to authenticate. ' + EXPIRED_MSG); return; }   // N2：對話回合遇到登入過期
    if (/MEMTEST記住/.test(text)) {   /* aimem1：照 AI 操作指南「我的規則」：用 cli.js memory add 寫入，看到 ok 才說「我會記住」（記一行 mem <結束碼>｜<回應摘要>）；訊息含 MEMTEST記住：<句子>｜<範圍>｜<主題> */
      const m = /MEMTEST記住：([^｜\n]+)(?:｜(\w+))?(?:｜(\w+))?/.exec(text) || [], cp = require('child_process'), cli = path.join(__dirname, '..', 'cli.js').replace(/\\/g, '/'), args = ['memory', 'add', '--text', m[1] || '', '--scope', m[2] || 'reel', '--topic', m[3] || 'hook', '--src', 'taught'];
      msg('msg_m' + n, [{ type: 'tool_use', id: 'toolu_m' + n, name: 'Bash', input: { command: 'node ' + cli + ' memory add --text …', description: '記住這個做法' } }]);
      const r = cp.spawnSync(process.execPath, [cli].concat(args), { encoding: 'utf8', env: Object.assign({}, process.env, { ELECTRON_RUN_AS_NODE: '1' }), timeout: 60000 }); let j = {}; try { j = JSON.parse(r.stdout); } catch (e) {}
      note('mem ' + r.status + '｜' + (j.ok ? 'ok ' + ((j.rule || {}).id || '') : (j.code || j.error || String(r.stderr || '').slice(0, 100))));
      out({ type: 'user', message: { role: 'user', content: [{ type: 'tool_result', tool_use_id: 'toolu_m' + n, is_error: r.status !== 0, content: String(r.stdout || r.stderr || '').slice(0, 800) }] }, session_id: SID });
      await say('msg_m' + n + 'b', [j.ok ? '我會記住：' + (m[1] || '') : '這次沒有記到：' + (j.error || '')]); result(true, 'ok'); return;
    }
    if (/剪成短片|怎麼用/.test(text)) {   /* tutor：新手問「怎麼把這集剪成短片？」——照 knowledge/AI教學卡.md 的帶法（先 cli.js tutor 看素材 → 用數字講 → 逐步指；要使用者按的用 --wait）。
       每個指令記一行「tutor <參數>｜<結束碼>｜<結果摘要>」到 FAKE_CLAUDE_LOG（測試檢查序列）；cli.js 用 Electron 當 node 跑，EDITDESK_HOME 來自 App 環境 */
      const cp = require('child_process'), cli = path.join(__dirname, '..', 'cli.js').replace(/\\/g, '/'), env = Object.assign({}, process.env, { ELECTRON_RUN_AS_NODE: '1' });
      const run = (key, args, desc) => { msg('msg_t' + n + key, [{ type: 'tool_use', id: 'toolu_t' + n + key, name: 'Bash', input: { command: 'node ' + cli + ' ' + args.map(a => /\s/.test(a) ? JSON.stringify(a) : a).join(' '), description: desc } }]);
        const r = cp.spawnSync(process.execPath, [cli].concat(args), { encoding: 'utf8', env, timeout: 125000 }); let j = null; try { j = JSON.parse(r.stdout); } catch (e) {}
        note('tutor ' + args.slice(0, 2).join(' ') + (args.includes('--wait') ? ' --wait' : '') + '｜' + r.status + '｜' + (j ? (j.result || (j.facts ? 'facts:' + j.facts.layout : '') || j.error || '') : String(r.stderr || '').slice(0, 120)));
        out({ type: 'user', message: { role: 'user', content: [{ type: 'tool_result', tool_use_id: 'toolu_t' + n + key, is_error: r.status !== 0, content: String(r.stdout || r.stderr || '').slice(0, 2000) }] }, session_id: SID }); return j || {}; };
      const st = run('a', ['tutor'], '看這次專案的素材'), F = st.facts || {};
      if (F.layout !== 'reel') {
        await say('msg_t' + n + 'b', ['這是訪談專案（' + (F.cameras || 0) + ' 台機、約 ' + Math.round((F.dur_s || 0) / 60) + ' 分鐘）。', '剪短片要先把版面換成〔影片剪輯〕，素材不用重新匯入。']);
        run('c', ['point', 'layout', '--say', '版面改成〔影片剪輯〕', '--wait', '--step', '1/5', '--timeout', '60'], '指出版面下拉');
        await say('msg_t' + n + 'd', ['換好之後再問我一次，我依短片的素材接著帶你。']); result(true, 'ok'); return;
      }
      await say('msg_t' + n + 'b', ['你有 ' + ((F.media || {}).video || 0) + ' 支影片、時間軸 ' + (F.clips || 0) + ' 段共 ' + (F.total_s || 0) + ' 秒（目標 ' + (F.target_s || '?') + ' 秒），', F.analyzed ? 'AI 分析已經做過，可以直接自動排片。' : '建議先跑 AI 分析再排。']);
      const w = run('c', ['point', 'cat:flow', '--say', '換你按〔分析流程〕，挑亮點、排片都在這裡', '--wait', '--step', '1/4', '--timeout', '60'], '請使用者打開分析流程');
      if (w.result !== 'clicked') { await say('msg_t' + n + 'e', ['沒關係，這步先跳過。']); }
      else run('d', ['point', 'flow.arrange', '--say', '這顆〔自動排片〕會重排整支；要排的時候按它', '--step', '2/4', '--hold', '2'], '指出自動排片');
      run('f', ['point', 'clip:1', '--say', '排好的第一段在這裡，點它可以調整', '--step', '3/4', '--hold', '2'], '指出第一段');
      run('g', ['point', 'export', '--say', '剪好從這裡輸出成片', '--step', '4/4', '--hold', '2'], '指出輸出');
      await say('msg_t' + n + 'h', ['以上就是把素材剪成短片的四步。', '要我幫你排，或想先調長度？']); result(true, 'ok');
      return;
    }
    if (/分類素材/.test(text)) {   /* bin 任務：素材庫〔AI分類〕。照真 AI 的做法：讀 --brief 文字摘要 → 提方案 → 寫回 --custom（測試不另跳權限卡片，權限流程由「改」那條測） */
      const cp = require('child_process'), py = process.env.KACHA_PY || (process.platform === 'win32' ? 'python' : 'python3'), bt = path.join(__dirname, '..', '..', 'core', 'bin_tags.py');
      await say('msg_f' + n + 'a', ['我先讀素材摘要', '（只讀文字）。']);
      msg('msg_f' + n + 'b', [{ type: 'tool_use', id: 'toolu_b' + n, name: 'Bash', input: { command: 'python -I core/bin_tags.py --project . --brief', description: '讀素材摘要' } }]);
      const br = cp.spawnSync(py, ['-I', '-X', 'utf8', bt, '--project', process.cwd(), '--brief'], { encoding: 'utf8', timeout: 120000 });
      const ids = String(br.stdout || '').split('\n').map(l => (/^＊?(m[0-9a-f]+)｜/.exec(l) || [])[1]).filter(Boolean);
      note('bin brief ' + ids.length);
      if (!ids.length) { await say('msg_f' + n + 'c', ['讀不到素材摘要：' + String(br.stderr || br.error || '').slice(0, 200)]); result(false, ''); return; }
      const h = Math.ceil(ids.length / 2), obj = { dims: [{ id: 'loc', label: '測試地點', groups: [{ label: '測試地 A', media: ids.slice(0, h) }].concat(ids.length > 1 ? [{ label: '測試地 B', media: ids.slice(h) }] : []) }], active: 'loc', by: 'fake' };
      const wr = cp.spawnSync(py, ['-I', '-X', 'utf8', bt, '--project', process.cwd(), '--custom', '-'], { input: JSON.stringify(obj), encoding: 'utf8', timeout: 120000 });
      note('bin custom ' + String(wr.stdout || '').trim().split('\n').pop().slice(0, 200));
      await say('msg_f' + n + 'c', ['已寫回：\n- 測試地 A ' + h + ' 支\n- 測試地 B ' + (ids.length - h) + ' 支']); result(true, '已寫回');
      return;
    }
    if (/找素材/.test(text)) {   /* aifetch：上網找素材。照真 CLI 的權限規則：--allowedTools 有列的工具（WebSearch、WebFetch(domain:<主機>)）不問，沒列的送 can_use_tool 等回覆；
       下載走 App 的抓素材指令（node desktop/cli.js fetch <FAKE_ASSET_URL> …，EDITDESK_HOME 指到測試的 ai_hooks.json）。每步記一行到 FAKE_CLAUDE_LOG */
      const allow = new Set(); { const i = argv.indexOf('--allowedTools'); if (i >= 0) for (let k = i + 1; k < argv.length && !/^--/.test(argv[k]); k++) allow.add(argv[k]); }
      const deny = new Set(); { const i = argv.indexOf('--disallowedTools'); if (i >= 0) for (let k = i + 1; k < argv.length && !/^--/.test(argv[k]); k++) deny.add(argv[k]); }
      const use = async (name, input, key) => { const tid = 'toolu_w' + n + key, rid = 'req_w' + n + key; msg('msg_w' + n + key, [{ type: 'tool_use', id: tid, name, input }]);
        const h = name === 'WebFetch' ? (() => { try { return new URL(input.url).hostname; } catch (e) { return ''; } })() : '';
        if (name === 'Bash' && [...deny].some(d => { const m = /^Bash\((\w+):\*\)$/.exec(d); return m && String(input.command).trim().startsWith(m[1] + ' '); })) { note('web ' + key + ' denied'); out({ type: 'user', message: { role: 'user', content: [{ type: 'tool_result', tool_use_id: tid, is_error: true, content: 'Permission denied' }] }, session_id: SID }); return false; }
        let okk = allow.has(name) || (h && allow.has('WebFetch(domain:' + h + ')')) || (name === 'Bash' && [...allow].some(a => { const m = /^Bash\((.+?)(:\*|\*)\)$/.exec(a); return m && String(input.command).startsWith(m[1].replace(/:$/, '')); }));
        note('web ' + key + ' ' + (okk ? 'noask' : 'ask'));
        if (!okk) { out({ type: 'control_request', request_id: rid, request: { subtype: 'can_use_tool', tool_name: name, input, tool_use_id: tid } }); const r = await wait(rid); okk = r.behavior === 'allow'; note('web ' + key + ' answered ' + (okk ? 'allow' : 'deny')); }
        out({ type: 'user', message: { role: 'user', content: [{ type: 'tool_result', tool_use_id: tid, is_error: !okk, content: okk ? 'ok' : 'denied' }] }, session_id: SID }); return okk; };
      await say('msg_w' + n + 'a', ['我上免費素材站找找看。']);
      await use('WebSearch', { query: 'ocean free stock photo' }, 's');
      await use('WebFetch', { url: 'https://images.unsplash.com/photo-1', prompt: 'license?' }, 'u');
      await use('WebFetch', { url: 'https://www.example.com/page', prompt: 'license?' }, 'e');
      await use('Bash', { command: 'curl -sO https://images.unsplash.com/photo-1.jpg', description: '下載' }, 'c');
      const cli = path.join(__dirname, '..', 'cli.js').replace(/\\/g, '/'), url = process.env.FAKE_ASSET_URL || '';
      const cmd = 'node ' + cli + ' fetch ' + url + ' --license CC0 --author Tester --page https://unsplash.com/photos/x';
      if (await use('Bash', { command: cmd, description: '抓素材' }, 'f')) {
        const r = require('child_process').spawnSync(process.execPath, [cli, 'fetch', url, '--license', 'CC0', '--author', 'Tester', '--page', 'https://unsplash.com/photos/x'], { encoding: 'utf8', env: Object.assign({}, process.env, { ELECTRON_RUN_AS_NODE: '1' }), timeout: 60000 });
        note('web fetch ' + r.status + ' ' + String(r.stdout || r.stderr || '').replace(/\s+/g, ' ').slice(0, 300));
        const r2 = require('child_process').spawnSync(process.execPath, [cli, 'fetch', url + '?2', '--author', 'Tester'], { encoding: 'utf8', env: Object.assign({}, process.env, { ELECTRON_RUN_AS_NODE: '1' }), timeout: 60000 });
        note('web nolicense ' + r2.status + ' ' + String(r2.stdout || r2.stderr || '').replace(/\s+/g, ' ').slice(0, 300));
      }
      await say('msg_w' + n + 'b', ['抓了一張海邊照片（CC0，不用標示），在素材庫「待確認」。']); result(true, 'ok');
      return;
    }
    if (/計畫/.test(text)) {   /* ai101 步3：先說計畫（【計畫】清單）→ 專案內寫檔（計畫範圍內）→ curl（危險，要照問）。每個詢問都記一行到 FAKE_CLAUDE_LOG（answered allow／deny） */
      await sleep(500); await say('msg_f' + n + 'a', ['【計畫】\n', '1. 在專案裡建一個檔｜修改\n', '2. 看一個網站｜執行\n']);
      const asks = [{ name: 'Write', input: { file_path: path.join(process.cwd(), 'plan_a.txt'), content: 'a' } }, { name: 'Bash', input: { command: 'curl -s https://example.com', description: 'fetch' } }];
      for (let k = 0; k < asks.length; k++) { const a = asks[k], tid = 'toolu_p' + n + k, rid = 'req_p' + n + k;
        msg('msg_f' + n + 'b' + k, [{ type: 'tool_use', id: tid, name: a.name, input: a.input }]);
        out({ type: 'control_request', request_id: rid, request: { subtype: 'can_use_tool', tool_name: a.name, input: a.input, tool_use_id: tid } });
        const r = await wait(rid); note('plan ask ' + a.name + ' ' + r.behavior);
        out({ type: 'user', message: { role: 'user', content: [{ type: 'tool_result', tool_use_id: tid, content: r.behavior === 'allow' ? 'ok' : 'denied', is_error: r.behavior !== 'allow' }] }, session_id: SID }); }
      await say('msg_f' + n + 'c', ['計畫做完。']); result(true, 'done'); return;
    }
    if (/重新分析/.test(text)) {   /* ai101：Bash 權限詢問（白話標題＋收起的「詳細」）；不真的執行 */
      await say('msg_f' + n + 'a', ['好，我先重新分析素材。']);
      const tid = 'toolu_f' + n, input = { command: 'python -I -X utf8 /ws/core/run_pipeline.py --project . --only rescan', description: 'Re-scan media' };
      msg('msg_f' + n + 'b', [{ type: 'tool_use', id: tid, name: 'Bash', input }]);
      out({ type: 'control_request', request_id: 'req_f' + n, request: { subtype: 'can_use_tool', tool_name: 'Bash', input, tool_use_id: tid } });
      const a = await wait('req_f' + n);
      out({ type: 'user', message: { role: 'user', content: [{ type: 'tool_result', tool_use_id: tid, content: a.behavior === 'allow' ? 'ok' : (a.message || 'denied'), is_error: a.behavior !== 'allow' }] }, session_id: SID });
      await say('msg_f' + n + 'c', [a.behavior === 'allow' ? '分析好了。' : '好，不分析。']); result(true, 'done');
      return;
    }
    if (/改/.test(text)) {
      await say('msg_f' + n + 'a', ['好，我來把', '機位切換的插入長度調一下。']);
      const tid = 'toolu_f' + n, f = path.join(process.cwd(), 'logic.json'), input = { file_path: f, old_string: 'x', new_string: 'y' };
      msg('msg_f' + n + 'b', [{ type: 'tool_use', id: tid, name: 'Edit', input }]);
      out({ type: 'control_request', request_id: 'req_f' + n, request: { subtype: 'can_use_tool', tool_name: 'Edit', input, tool_use_id: tid } });
      const a = await wait('req_f' + n);
      if (a.behavior === 'allow') {
        let L = {}; try { L = JSON.parse(fs.readFileSync(f, 'utf8')); } catch (e) {} L.params = L.params || {}; L.params['podcast.switch.cutaway_s'] = (Number(L.params['podcast.switch.cutaway_s']) || 4) + 1;
        fs.writeFileSync(f, JSON.stringify(L, null, 1));
        out({ type: 'user', message: { role: 'user', content: [{ type: 'tool_result', tool_use_id: tid, content: 'ok' }] }, session_id: SID });
        await say('msg_f' + n + 'c', ['改好了：\n- **插入長度** 加 1 秒\n- 其他不動']); result(true, '改好了');
      } else {
        out({ type: 'user', message: { role: 'user', content: [{ type: 'tool_result', tool_use_id: tid, content: a.message || 'denied', is_error: true }] }, session_id: SID });
        await say('msg_f' + n + 'c', ['好，不改。']); result(true, '好，不改。');
      }
      return;
    }
    if (/慢/.test(text)) {
      msg('msg_f' + n, [{ type: 'tool_use', id: 'toolu_s' + n, name: 'Bash', input: { command: 'python -I core/run_pipeline.py --only transcript', description: '重跑逐字稿' } }]);
      await new Promise(r => { waits.__int = r; }); result(false, '', 'error_during_execution'); return;
    }
    const L = fs.readFileSync(path.join(__dirname, 'chat_echo.jsonl'), 'utf8').split('\n').filter(Boolean);
    for (const line of L) { const x = JSON.parse(line); if (x.type === 'system') continue; process.stdout.write(line + '\n'); await sleep(15); }
  }
}
