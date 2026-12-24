/* W12 AI 對話模式：非 App 測試（node desktop/chattest.js；不開 Electron、不連網、不登入）
   ① 錄好的 stream-json 夾具（fixtures/chat_*.jsonl，真 CLI 2.1.326 錄的）→ Parser 事件；切碎餵也一樣
   ② 工具中文一行、建議解析、專案狀態摘要（狀態變才換 key）
   ③ 假 CLI（fixtures/fake_claude.js）走一輪真的子程序：權限詢問允許／拒絕、中斷、建議呼叫
   ④ main.js 對話模式沿用終端機的同一套限制（靜態檢查） */
const fs = require('fs'), path = require('path'), os = require('os'), assert = require('assert');
const { spawn } = require('child_process');
const A = require('./ai_chat');
const R = []; const ok = (name, cond, info) => { R.push({ name, ok: !!cond, info }); console.log((cond ? '✓ ' : '✗ ') + name + (cond || info === undefined ? '' : '  ' + JSON.stringify(info).slice(0, 300))); };
const FX = path.join(__dirname, 'fixtures');
function parseAll(file, chunk) { const p = new A.Parser(), s = fs.readFileSync(path.join(FX, file), 'utf8'), ev = []; if (!chunk) ev.push(...p.feed(s)); else for (let i = 0; i < s.length; i += chunk) ev.push(...p.feed(s.slice(i, i + chunk))); return ev; }

(async () => {
  /* ① 夾具 */
  const ask = parseAll('chat_ask.jsonl');
  const T = t => ask.filter(e => e.t === t);
  ok('ask：init 帶 session', T('init').length === 1 && T('init')[0].session);
  ok('ask：一個工具、中文一行', T('tool').length === 1 && /^執行/.test(T('tool')[0].label), T('tool'));
  ok('ask：權限詢問帶 request_id 與 input', T('ask').length === 1 && T('ask')[0].rid && T('ask')[0].input && T('ask')[0].input.command, T('ask'));
  ok('ask：工具完成', T('tool_done').length === 1 && T('tool_done')[0].ok && T('tool_done')[0].id === T('tool')[0].id);
  const ids = [...new Set(T('text').map(e => e.id))];
  ok('ask：回覆只有一個氣泡（partial 與完整訊息不重複）', ids.length === 1, ids);
  ok('ask：回覆全文', /a\.txt/.test(T('text').pop().full), T('text').pop());
  ok('ask：結果成功', T('result').length === 1 && T('result')[0].ok);
  const ask7 = parseAll('chat_ask.jsonl', 7);
  ok('切碎餵（7 字一段）結果一樣', JSON.stringify(ask7) === JSON.stringify(ask));
  const echo = parseAll('chat_echo.jsonl');
  ok('echo：工具＋回覆＋結果', echo.some(e => e.t === 'tool') && echo.some(e => e.t === 'text') && echo.filter(e => e.t === 'result').length === 1);
  ok('壞行略過', new A.Parser().feed('not json\n{"type":"result","subtype":"success","result":"x"}\n').length === 1);
  /* ② 小工具 */
  ok('工具中文：讀取專案設定', A.toolLabel('Read', { file_path: '/p/logic.json' }) === '讀取 專案設定（logic.json）');
  ok('工具中文：修改手動剪輯', A.toolLabel('Edit', { file_path: '/p/talk/manual_cuts.json' }) === '修改 手動剪輯（manual_cuts.json）');
  ok('工具中文：執行流程', A.toolLabel('Bash', { command: 'python -I core/run_pipeline.py --project x --only transcript' }) === '產生逐字稿');
  ok('工具中文：Bash 認不出來才用說明', A.toolLabel('Bash', { command: 'make foo', description: '看看檔案' }) === '執行：看看檔案' && A.toolLabel('Bash', { command: 'make foo' }) === '執行指令');
  /* 第1步（ai101）：權限卡白話——本軟體腳本／CLI／工具類型 → 一句話，不露指令 */
  const L = (c, d) => A.toolLabel('Bash', { command: c, description: d });
  ok('白話：重新分析素材', L('python -I -X utf8 /w/core/run_pipeline.py --project /p --only rescan') === '重新分析素材' && L('python -I core/run_pipeline.py --project p --group analyze') === '重新分析素材');
  ok('白話：流程狀態／繼續／全跑', L('python -I core/run_pipeline.py --project p --list') === '查看流程進度' && L('python -I core/run_pipeline.py --project p --continue') === '繼續流程' && L('python -I core/run_pipeline.py --project p') === '跑完整剪輯流程');
  ok('白話：core 腳本名稱對照', L('cd p && python -I /w/core/reel_edit.py --project p') === '修改影片剪輯' && L('python /w/core/reel_render.py x') === '輸出短片' && L('python core/zzz_new.py') === '執行 zzz_new.py');
  ok('白話：本軟體 CLI', L('node /App/desktop/cli.js list') === '查看編輯器可用指令' && L("node /App/desktop/cli.js run tl.seek '{\"t\":3}'") === '操作編輯器：tl.seek' && L('node desktop/cli.js shot /tmp/a.png') === '截取編輯器畫面');
  ok('白話：讀檔只留檔名、Edit 多處、字幕', A.toolLabel('Read', { file_path: '/ws/knowledge/rules.md' }) === '讀取 rules.md' && A.toolLabel('MultiEdit', { file_path: '/p/captions/captions.srt', edits: [{}, {}, {}] }) === '修改 3 處字幕（captions.srt）');
  ok('白話：shell 讀檔／搜尋', L('cat /ws/knowledge/rules.md') === '讀取 rules.md' && /^搜尋 /.test(L('rg foo /p')));
  ok('白話：標籤不含原始指令字元', !/python|node |\.py|--/.test(L('python -I core/run_pipeline.py --project p --only sync')));
  ok('工具中文：Premiere MCP', A.toolLabel('mcp__premiere__get_sequence', {}) === 'Premiere：get_sequence');
  const sugReal = '{"type":"result","subtype":"success","is_error":false,"result":"```json\\n[\\"幫我加上背景音樂\\", \\"幫我匯出成MP4影片\\", \\"字幕改成粗體（白字）。\\", \\"' + 'x'.repeat(30) + '\\", \\"a\\", \\"b\\"]\\n```","total_cost_usd":0.0002}';
  const sg = A.parseSuggest(sugReal);
  ok('建議解析：去括號、去句號、太長丟掉、最多 4 個', JSON.stringify(sg) === JSON.stringify(['幫我加上背景音樂', '幫我匯出成MP4影片', '字幕改成粗體', 'a']), sg);
  ok('建議解析：不是陣列＝空', A.parseSuggest('{"result":"抱歉"}').length === 0);
  const sa = A.suggestArgs('claude-haiku-5-5', true);
  ok('建議：不給工具、不載 MCP、不存對話、短系統提示', sa.includes('--tools') && sa[sa.indexOf('--tools') + 1] === '' && sa.includes('--strict-mcp-config') && sa.includes('--no-session-persistence') && sa.includes('--system-prompt') && sa.includes('--safe-mode'));
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'w12chat-'));
  fs.mkdirSync(path.join(tmp, 'reel')); fs.writeFileSync(path.join(tmp, 'reel', 'story.json'), JSON.stringify({ total_s: 31.2, story: [{ id: 's1' }, { id: 's2' }] }));
  fs.writeFileSync(path.join(tmp, 'reel', 'settings.json'), JSON.stringify({ captions: { enabled: false } }));
  const s1 = A.summary(tmp, 'reel'), s1b = A.summary(tmp, 'reel');
  ok('摘要：片段數、字幕關', /影片剪輯片段：2 段，總長 31 秒/.test(s1.text) && /字幕：關/.test(s1.text), s1.text);
  ok('摘要：狀態沒變 key 一樣', s1.key === s1b.key);
  fs.writeFileSync(path.join(tmp, 'reel', 'settings.json'), JSON.stringify({ captions: { enabled: true } }));
  ok('摘要：開了字幕 key 變了', A.summary(tmp, 'reel').key !== s1.key);
  ok('摘要：不含路徑（不送出使用者資料夾名稱）', !A.summary(tmp, 'reel').text.includes(tmp));
  /* ③ 假 CLI */
  fs.writeFileSync(path.join(tmp, 'logic.json'), JSON.stringify({ params: { 'podcast.switch.cutaway_s': 4 } }));
  const logf = path.join(tmp, 'fake.log');
  const env = Object.assign({}, process.env, { FAKE_CLAUDE_LOG: logf });
  const fake = path.join(FX, 'fake_claude.js');
  const evs = []; let waitFor = null;
  const until = (f, ms = 8000) => new Promise((res, rej) => { const t0 = Date.now(); const h = setInterval(() => { const e = evs.find(f); if (e) { clearInterval(h); res(e); } else if (Date.now() - t0 > ms) { clearInterval(h); rej(new Error('timeout')); } }, 20); });
  const c = new A.Chat({ file: process.execPath, args: [fake].concat(A.chatArgs(['--model', 'claude-sonnet-5-5', '--permission-mode', 'manual', '--disallowedTools', 'Bash(rm:*)', '--append-system-prompt', 'x'])), cwd: tmp, env, onEvent: e => evs.push(e), onExit: () => {} });
  c.send('幫我改一下插入長度');
  const q1 = await until(e => e.t === 'ask');
  ok('假 CLI：權限詢問（修改 專案設定）', /修改 專案設定/.test(q1.label), q1);
  c.answer(q1.rid, true, q1.input);
  await until(e => e.t === 'result');
  const L1 = JSON.parse(fs.readFileSync(path.join(tmp, 'logic.json'), 'utf8'));
  ok('假 CLI：允許後真的改了 logic.json', L1.params['podcast.switch.cutaway_s'] === 5, L1);
  ok('假 CLI：回覆有條列', evs.some(e => e.t === 'text' && /\*\*插入長度\*\*/.test(e.full)));
  ok('假 CLI：送出後 busy、result 後不 busy', c.busy === false);
  evs.length = 0; c.send('再改一次');
  const q2 = await until(e => e.t === 'ask'); c.answer(q2.rid, false);
  await until(e => e.t === 'result');
  ok('假 CLI：拒絕就不改', JSON.parse(fs.readFileSync(path.join(tmp, 'logic.json'), 'utf8')).params['podcast.switch.cutaway_s'] === 5);
  ok('假 CLI：拒絕＝工具失敗', evs.some(e => e.t === 'tool_done' && e.ok === false));
  evs.length = 0; c.send('跑慢一點的');
  await until(e => e.t === 'tool'); c.interrupt();
  const r3 = await until(e => e.t === 'result');
  ok('假 CLI：中斷後結束（不成功）', r3.ok === false && r3.sub === 'error_during_execution', r3);
  evs.length = 0; c.send('你好');
  await until(e => e.t === 'result');
  ok('假 CLI：重播真 CLI 夾具', evs.some(e => e.t === 'tool') && evs.some(e => e.t === 'text'));
  c.kill();
  /* aimem1：AI 記憶回合——假 CLI 照指南跑 cli.js memory add（打到本機假 hook server），成功才說「我會記住」；失敗照實說（code 帶回） */
  { const http = require('http'), mh = path.join(tmp, 'memhome'), hits = []; let mode = 'ok'; fs.mkdirSync(path.join(mh, 'logs'), { recursive: true });
    const srv = http.createServer((q, rs) => { let b = ''; q.on('data', d => { b += d; }); q.on('end', () => { hits.push({ url: q.url, j: JSON.parse(b || '{}') }); rs.setHeader('content-type', 'application/json'); rs.end(JSON.stringify(mode === 'ok' ? { ok: true, rule: { id: 'r_20261205_01', text: hits[hits.length - 1].j.text } } : { ok: false, code: 'full', error: '滿了' })); }); });
    await new Promise(r => srv.listen(0, '127.0.0.1', r)); fs.writeFileSync(path.join(mh, 'logs', 'ai_hooks.json'), JSON.stringify({ url: 'http://127.0.0.1:' + srv.address().port + '/ai/pre?t=ab12' }));
    const mevs = [], menv = Object.assign({}, env, { EDITDESK_HOME: mh }), mc = new A.Chat({ file: process.execPath, args: [fake].concat(A.chatArgs(['--model', 'claude-sonnet-5-5', '--permission-mode', 'manual', '--append-system-prompt', '使用者的規則（1 條）：測試\n- 配樂比人聲小'])), cwd: tmp, env: menv, onEvent: e => mevs.push(e), onExit: () => {} });
    const done = () => new Promise((res, rej) => { const t0 = Date.now(); const h = setInterval(() => { if (mevs.some(e => e.t === 'result')) { clearInterval(h); res(); } else if (Date.now() - t0 > 15000) { clearInterval(h); rej(new Error('timeout')); } }, 20); });
    mc.send('MEMTEST記住：鉤子剪到三秒內｜reel｜hook'); await done();
    ok('假 CLI 記憶回合：cli.js memory add 打到 /cmd/memory（op／text／scope／topic／src）', hits.length === 1 && /^\/cmd\/memory\?t=ab12/.test(hits[0].url) && hits[0].j.op === 'add' && hits[0].j.text === '鉤子剪到三秒內' && hits[0].j.scope === 'reel' && hits[0].j.topic === 'hook' && hits[0].j.src === 'taught', hits);
    ok('假 CLI 記憶回合：寫入成功才說「我會記住」', mevs.some(e => e.t === 'text' && /我會記住：鉤子剪到三秒內/.test(e.full)) && /mem 0｜ok r_20261205_01/.test(fs.readFileSync(logf, 'utf8')));
    ok('假 CLI 記憶回合：系統提示的規則段被記下（memctx）', /memctx 使用者的規則（1 條）/.test(fs.readFileSync(logf, 'utf8')));
    mevs.length = 0; mode = 'full'; mc.send('MEMTEST記住：另一條'); await done();
    ok('假 CLI 記憶回合：App 回 full → AI 照實說沒記到、不說「我會記住」', mevs.some(e => e.t === 'text' && /沒有記到/.test(e.full)) && !mevs.some(e => e.t === 'text' && /我會記住/.test(e.full)) && /mem 1｜full/.test(fs.readFileSync(logf, 'utf8')));
    mc.kill(); srv.close(); }
  const sug = await new Promise(res => { let o = ''; const p = spawn(process.execPath, [fake].concat(A.suggestArgs('claude-haiku-5-5', true)), { env, cwd: tmp }); p.stdout.on('data', d => { o += d; }); p.stdin.end(A.suggestPrompt(s1)); p.on('exit', () => res(o)); });
  ok('假 CLI：建議 3 個', A.parseSuggest(sug).length === 3, sug);
  const log = fs.readFileSync(logf, 'utf8');
  ok('假 CLI：對話帶系統提示、限制與 stdio 權限', /chat new ctx deny stdio/.test(log), log);
  /* ⑥ aifetch（2026-12-01）：AI 上網找素材——假 CLI 照真 CLI 的權限規則（--allowedTools 列的不問、--disallowedTools 擋）＋本機假素材伺服器＋假 App 端點（同 main.js cmdDispatch：asset.fetch 直接到 webfetch）
     → WebSearch／白名單 WebFetch 不問、其他網域問、curl 被擋、cli.js fetch 抓進「待確認」、授權不明被拒 */
  {
    const WF = require('./webfetch'), http = require('http');
    const JPG = Buffer.concat([Buffer.from('ffd8ffe000104a464946', 'hex'), Buffer.alloc(300, 4)]);
    const as = http.createServer((q, s) => { if (q.url.startsWith('/ocean.jpg')) { s.writeHead(200, { 'content-type': 'image/jpeg', 'content-length': JPG.length }); s.end(JPG); } else { s.writeHead(404); s.end(); } });
    await new Promise(r => as.listen(0, '127.0.0.1', r)); const AURL = 'http://127.0.0.1:' + as.address().port + '/ocean.jpg';
    const wproj = path.join(tmp, 'wproj'), whome = path.join(tmp, 'whome'); fs.mkdirSync(wproj, { recursive: true }); fs.mkdirSync(path.join(whome, 'logs'), { recursive: true }); fs.writeFileSync(path.join(wproj, 'project.json'), '{}');
    const tok = 'ab12cd'; const appCalls = [];
    const app = http.createServer((q, s) => { let b = ''; q.on('data', d => { b += d; }); q.on('end', async () => { const u = new URL(q.url, 'http://x'); let r = { ok: false, error: '?' };
      if (u.searchParams.get('t') === tok && u.pathname === '/cmd/run') { const j = JSON.parse(b || '{}'); appCalls.push(j.id); if (j.id === 'asset.fetch') { const a = j.args || {}; const x = await WF.fetchAsset({ proj: wproj, url: a.url, page: a.page, author: a.author, license: a.license, allowed: h => h === '127.0.0.1', guard: () => true, sessKey: 'chat1', allowHttp: true }); r = x.ok ? { ok: true, result: { status: x.item.status, file: x.item.file } } : { ok: false, code: x.code, error: x.code }; } }
      s.writeHead(200, { 'content-type': 'application/json' }); s.end(JSON.stringify(r)); }); });
    await new Promise(r => app.listen(0, '127.0.0.1', r));
    fs.writeFileSync(path.join(whome, 'logs', 'ai_hooks.json'), JSON.stringify({ hooks: 'http://127.0.0.1:' + app.address().port + '/ai/start?t=' + tok }));
    const MD = fs.readFileSync(path.join(__dirname, 'main.js'), 'utf8'), DENY = JSON.parse(((/const DENY_TOOLS = (\[[^\]]*\]);/.exec(MD) || [])[1] || '[]').replace(/'/g, '"'));
    const wlog = path.join(tmp, 'fake_web.log'), wenv = Object.assign({}, process.env, { FAKE_CLAUDE_LOG: wlog, EDITDESK_HOME: whome, FAKE_ASSET_URL: AURL });
    const wargs = ['--model', 'claude-sonnet-5-5', '--permission-mode', 'manual', '--allowedTools', ...A.allowTools({ py: 'python', zone: tmp, appDir: __dirname, web: [], webOn: true }), '--disallowedTools', ...DENY, '--append-system-prompt', 'x'];   /* 這組＝這個專案已打開「AI 上網」開關 */
    const wev = []; const wuntil = (f, ms = 20000) => new Promise((res, rej) => { const t0 = Date.now(); const h = setInterval(() => { const e = wev.find(f); if (e) { clearInterval(h); res(e); } else if (Date.now() - t0 > ms) { clearInterval(h); rej(new Error('timeout')); } }, 20); });
    const wc = new A.Chat({ file: process.execPath, args: [fake].concat(A.chatArgs(wargs)), cwd: wproj, env: wenv, onEvent: e => wev.push(e), onExit: () => {} });
    wc.send('幫我找素材：海邊');
    const wq = await wuntil(e => e.t === 'ask');
    ok('找素材：非白名單網域（example.com）跳權限詢問', wq.name === 'WebFetch' && /example\.com/.test(wq.input.url), wq);
    wc.answer(wq.rid, true, wq.input);
    await wuntil(e => e.t === 'result'); wc.kill();
    const WL = fs.readFileSync(wlog, 'utf8');
    ok('找素材：WebSearch 不問', /web s noask/.test(WL), WL);
    ok('找素材：白名單（images.unsplash.com）WebFetch 不問', /web u noask/.test(WL), WL);
    ok('找素材：其他網域問、使用者允許', /web e ask/.test(WL) && /web e answered allow/.test(WL), WL);
    ok('W1：Monitor 工具整個停用（舊版 Claude Code 跑它的指令不經過守衛），而且沒有放進鉤子 matcher', /const DENY_TOOLS = \['Monitor'/.test(MD) && !/matcher: '[^']*Monitor/.test(MD));
    ok('找素材：curl 下載照擋（DENY_TOOLS）', /web c denied/.test(WL) && DENY.includes('Bash(curl:*)') && DENY.includes('Bash(wget:*)'), WL);
    ok('找素材：抓素材指令（node cli.js fetch）不問、成功、待確認', /web f noask/.test(WL) && /web fetch 0 .*"status": "pending"/.test(WL), WL);
    ok('找素材：沒給授權＝拒絕（cli 結束碼 1、license_unknown）', /web nolicense 1 .*license_unknown/.test(WL), WL);
    const WI = WF.list(wproj);
    ok('找素材：待確認出現（網路素材清單 1 筆 pending、作者／來源頁／授權記下、檔案在 網路素材/127.0.0.1/）', WI.length === 1 && WI[0].status === 'pending' && WI[0].author === 'Tester' && WI[0].page === 'https://unsplash.com/photos/x' && WI[0].license === 'CC0' && fs.existsSync(WI[0].path) && /^網路素材\/127\.0\.0\.1\//.test(WI[0].file), WI);
    ok('找素材：App 端點只收到 asset.fetch', appCalls.length === 2 && appCalls.every(x => x === 'asset.fetch'), appCalls);
    as.close(); app.close();
    /* main.js 靜態：接線 */
    const ctx = MD.slice(MD.indexOf('function webCtx('), MD.indexOf('function webCtx(') + 4000);
    ok('main.js：系統提示（webCtx）寫了怎麼找、抓素材指令、授權規則、不登入／付費／驗證碼／上傳／執行', /WebSearch/.test(ctx) && /fetch <檔案直連網址>/.test(ctx) && /asset\.fetch/.test(ctx) && /CC0/.test(ctx) && /CC BY/.test(ctx) && /看不出授權的一律不要抓/.test(ctx) && /登入/.test(ctx) && /付費/.test(ctx) && /驗證碼/.test(ctx) && /上傳/.test(ctx) && /執行或開啟下載來的/.test(ctx) && /curl／wget/.test(ctx) && /^\s+webCtx\(who\),$/m.test(MD.slice(MD.indexOf('function claudeContext('), MD.indexOf('function whichClaude('))));
    ok('main.js：asset.fetch 在 cmdDispatch 直接到主程序（影片剪輯版面、AI 回合中都能用）', /if \(cmd === 'cmd_run' && String\(a\.id \|\| ''\) === 'asset\.fetch'\) return webFetchCmd\(/.test(MD) && MD.indexOf("=== 'asset.fetch') return webFetchCmd(") < MD.indexOf("if (cmd === 'cmd_run' && AI.state !== 'idle'"));
    ok('main.js：對話模式白名單／專案允許過的網域 WebFetch 自動允許、按〔允許〕記住網域', /ev\.name === 'WebFetch' && aiWebOn\(\) && webAllowed\(WF\.hostOf/.test(MD) && /a\.allow && q && q\.name === 'WebFetch' && aiWebOn\(\)\) webRemember\(/.test(MD) && /web: webSites\(\)/.test(MD));
    ok('main.js：web_list／web_set／web_fetch、AI 回合復原搬走新抓的檔', /cmd === 'web_list'/.test(MD) && /cmd === 'web_set'/.test(MD) && /cmd === 'web_fetch'/.test(MD) && /WF\.undoOrphans\(PROJECT/.test(MD));
    const AW0 = A.allowTools({ py: 'p', zone: '/W', appDir: '/A', webOn: false }), AW1 = A.allowTools({ py: 'p', zone: '/W', appDir: '/A', webOn: true });
    ok('aiweb：上網預設每次問——allowTools webOn:false 不含 WebSearch、不含任何 WebFetch(；沒帶 webOn 也一樣', !AW0.includes('WebSearch') && !AW0.some(x => /^WebFetch/.test(x)) && !A.allowTools({ py: 'p', zone: '/W', appDir: '/A' }).some(x => /^Web/.test(x)), AW0.filter(x => /^Web/.test(x)));
    ok('aiweb：這個專案允許上網——webOn:true 含 WebSearch、白名單 WebFetch(domain:…)', AW1.includes('WebSearch') && AW1.includes('WebFetch(domain:upload.wikimedia.org)') && !AW1.includes('WebFetch'));
    ok('aiweb：完全授權的 fullAllowTools 不含 WebSearch，Read 只放專案、工作區、素材資料夾（不是裸 Read／Glob／Grep）', (() => { const F = A.fullAllowTools('/W', ['/M/media']); return !F.includes('WebSearch') && !F.includes('Read') && !F.includes('Glob') && !F.includes('Grep') && F.includes('Read(./**)') && F.includes('Read(//W/**)') && F.includes('Read(//M/media/**)') && F.includes('Bash') && F.includes('Edit') && F.includes('Write'); })(), A.fullAllowTools('/W', ['/M/media']));
    ok('aiweb：main.js 接線——開關存 S.ai_web、claudeArgs 傳 webOn、抓素材沒開關＝webAsk（只有 by:ai）、選單一行、被拒回 web_denied', /const aiWebOn = /.test(MD) && /function aiWebToggle\(\)/.test(MD) && /webOn: aiWebOn\(\)/.test(MD) && /\(a\.by \|\| 'ai'\) === 'ai' && !aiWebOn\(\) && !\(await webAsk\(a\.url\)\)\) \{[^\n]*webErr\('web_denied'\)/.test(MD) && /click: aiWebToggle/.test(MD) && /EDITDESK_WEB_CONFIRM/.test(MD));
    ok('aiweb：語言檔三語都有 aiweb.*、web.err.web_denied、guard.*', ['zh-TW', 'en', 'ja'].every(l => { const J = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'locales', l + '.json'), 'utf8')); return ['aiweb.menu', 'aiweb.menu_on', 'aiweb.menu_off', 'aiweb.askTitle', 'aiweb.askMsg', 'aiweb.askDetail', 'aiweb.btnOnce', 'aiweb.btnProject', 'aiweb.btnDeny', 'web.err.web_denied', 'guard.denyMedia', 'guard.denyOpaque', 'guard.askOutside', 'guard.askUnparsed', 'guard.denyConfig', 'guard.askExec', 'guard.askRead', 'guard.askNet'].every(k => typeof J[k] === 'string' && J[k]); }));
    const CM = fs.readFileSync(path.join(__dirname, 'commands.js'), 'utf8'), CL = fs.readFileSync(path.join(__dirname, 'cli.js'), 'utf8');
    ok('commands.js 指令表有 asset.fetch（url 必填）、cli.js 有 fetch', /id: 'asset\.fetch'[^\n]*url: \{ type: 'string', required: true \}/.test(CM) && /sub === 'fetch'/.test(CL) && /id: 'asset\.fetch'/.test(CL));
    const AR = require('./ai_replay'); const pj = n => JSON.stringify({ version: 1, items: n });
    const acts = AR.diff({ files: { '網路素材/web_assets.json': pj([]) }, stats: {} }, { files: { '網路素材/web_assets.json': pj([{ id: 'a', name: 'ocean.jpg', title: '海邊', status: 'pending', need_credit: true }]) }, stats: { '網路素材/127.0.0.1/ocean.jpg': '1:1' } }, {});
    ok('AI 剛做了什麼：列出「抓網路素材「海邊」（待確認，需標示出處）」、二進位檔不另列', acts.length === 1 && /抓網路素材「海邊」（待確認，需標示出處）/.test(acts[0].label), acts);
  }
  /* ⑤ Codex 對話（cdx #30）：真 codex-cli 0.169 exec --json 錄的夾具 → 事件；假 Codex 走真的子程序（改檔、多回合 resume、停止、失敗） */
  const cxp = (f, pre) => new A.CodexParser(pre || 'p').feed(fs.readFileSync(path.join(FX, f), 'utf8'));
  const cr = cxp('codex_read.jsonl'), CT = t => cr.filter(e => e.t === t);
  ok('codex 夾具：init 帶 thread_id', CT('init').length === 1 && /^[0-9a-f-]{36}$/.test(CT('init')[0].session));
  ok('codex 夾具：兩則回覆、一個工具、成功結束', CT('text').length === 2 && CT('tool').length === 1 && CT('tool_done')[0].ok && CT('result').length === 1 && CT('result')[0].ok, cr);
  const ce = cxp('codex_edit.jsonl'), cet = ce.filter(e => e.t === 'tool');
  ok('codex 夾具：file_change＝修改 專案設定', cet.some(e => e.label === '修改 專案設定（logic.json）'), cet.map(e => e.label));
  ok('codex 夾具：sed -n 讀檔＝讀取', cet.some(e => /^讀取 專案設定/.test(e.label)), cet.map(e => e.label));
  ok('codex：不同回合同一個 item_0 不撞 id', cxp('codex_read.jsonl', 'a').find(e => e.t === 'text').id !== cxp('codex_read.jsonl', 'b').find(e => e.t === 'text').id);
  ok('codex 指令中文：流程', A.codexCmdLabel('/bin/zsh -lc "python -I core/run_pipeline.py --project x --only transcript"') === '產生逐字稿');
  ok('codex 指令中文：失敗的指令＝工具失敗', new A.CodexParser('q').feed('{"type":"item.completed","item":{"id":"item_1","type":"command_execution","command":"ls","aggregated_output":"denied","exit_code":1,"status":"failed"}}\n').some(e => e.t === 'tool_done' && e.ok === false && /denied/.test(e.err)));
  ok('codex 參數：新對話／接回', JSON.stringify(A.codexChatArgs(['--json'], '')) === '["exec","--json","-"]' && JSON.stringify(A.codexChatArgs(['--json'], 'T1')) === '["exec","resume","--json","T1","-"]');
  const M0 = fs.readFileSync(path.join(__dirname, 'main.js'), 'utf8'), cargs = (M0.match(/function codexChatArgs\(\) \{ return (\[[^\n]*?\]); \}/) || [])[1] || '';
  ok('main.js：Codex 對話護欄（沙箱只寫專案、不連網、排除 /tmp、never、不載使用者設定、系統提示）', ['--json', '--ignore-user-config', 'sandbox_mode=', 'workspace-write', 'network_access=false', 'exclude_slash_tmp=true', 'exclude_tmpdir_env_var=true', 'approval_policy=', 'never', 'developer_instructions='].every(k => cargs.includes(k)) && !/danger|bypass/.test(cargs), cargs);
  const cxlog = path.join(tmp, 'fake_codex.log'), cenv = Object.assign({}, process.env, { FAKE_CODEX_LOG: cxlog });
  fs.writeFileSync(path.join(tmp, 'logic.json'), JSON.stringify({ params: { 'podcast.switch.cutaway_s': 4 } }));
  const cev = []; const cuntil = (f, ms = 8000) => new Promise((res, rej) => { const t0 = Date.now(); const h = setInterval(() => { const e = cev.find(f); if (e) { clearInterval(h); res(e); } else if (Date.now() - t0 > ms) { clearInterval(h); rej(new Error('timeout')); } }, 20); });
  const common = ['--json', '--skip-git-repo-check', '--ignore-user-config', '-c', 'sandbox_mode="workspace-write"', '-c', 'sandbox_workspace_write.exclude_slash_tmp=true', '-c', 'approval_policy="never"', '-c', 'developer_instructions="x"'];
  const cc = new A.CodexChat({ file: process.execPath, pre: [path.join(FX, 'fake_codex.js')], args: sess => A.codexChatArgs(common, sess), cwd: tmp, env: cenv, onEvent: e => cev.push(e), onExit: () => {} });
  ok('假 Codex：送出', cc.send('幫我改一下插入長度') && cc.busy);
  ok('假 Codex：忙的時候不能再送', cc.send('再一句') === false);
  await cuntil(e => e.t === 'result');
  ok('假 Codex：改了 logic.json', JSON.parse(fs.readFileSync(path.join(tmp, 'logic.json'), 'utf8')).params['podcast.switch.cutaway_s'] === 5);
  ok('假 Codex：工具一行（讀取→修改）都完成', cev.filter(e => e.t === 'tool').map(e => e.label).join('|') === '讀取 專案設定（logic.json）|修改 專案設定（logic.json）' && cev.filter(e => e.t === 'tool_done' && e.ok).length === 2, cev.filter(e => e.t === 'tool'));
  ok('假 Codex：回覆有條列、記住 thread', cev.some(e => e.t === 'text' && /\*\*插入長度\*\*/.test(e.full)) && !!cc.session && !cc.busy);
  await new Promise(r => setTimeout(r, 150));
  cev.length = 0; cc.send('你好'); await cuntil(e => e.t === 'result');
  ok('假 Codex：第二回合接回同一個 thread（exec resume）', fs.readFileSync(cxlog, 'utf8').split('\n')[1].startsWith('resume ' + cc.session), fs.readFileSync(cxlog, 'utf8'));
  ok('假 Codex：每回合都帶護欄參數、提示從 stdin', fs.readFileSync(cxlog, 'utf8').split('\n').filter(Boolean).every(l => /json=true sandbox=true notmp=true never=true nouser=true ctx=true stdin=true/.test(l)));
  await new Promise(r => setTimeout(r, 150));
  cev.length = 0; cc.send('跑慢一點的'); await cuntil(e => e.t === 'tool'); cc.interrupt();
  const cst = await cuntil(e => e.t === 'error');
  ok('假 Codex：停止＝已中斷、不忙', cst.text === A.STR.err_stopped && !cc.busy, cst);
  await new Promise(r => setTimeout(r, 150));
  cev.length = 0; cc.send('弄壞它'); const cf = await cuntil(e => e.t === 'result');
  ok('假 Codex：turn.failed＝沒完成＋原因', cf.ok === false && /stream disconnected/.test(cf.text), cf);
  ok('假 Codex：answer 一律 false（exec 不問權限）', cc.answer('x', true) === false);
  cc.kill();
  /* ④ main.js 靜態檢查 */
  const M = fs.readFileSync(path.join(__dirname, 'main.js'), 'utf8');
  ok('main.js：對話用 claudeArgs(true)（同一套權限／系統提示／MCP／hooks）', /AC\.chatArgs\(claudeArgs\(true\)/.test(M));
  ok('main.js：claudeArgs 帶 --permission-mode manual、--disallowedTools、--strict-mcp-config、--settings', /function claudeArgs\(chat\)[^\n]*'--permission-mode', aiFullOn\(\) \? 'acceptEdits' : 'manual', '--allowedTools'[^\n]*'--disallowedTools'[^\n]*'--strict-mcp-config'[^\n]*'--settings'/.test(M));
  ok('main.js：Windows claude.cmd 不經 cmd.exe', /claude-code', 'cli\.js'/.test(M));
  /* chatperm：使用者層 PermissionRequest hook（Clawd on Desk）把 -p 的權限詢問自動拒絕 → 不載使用者層設定、工作區 --add-dir；終端機與對話同一套 */
  const sc = A.scopeArgs('/W/ws');
  ok('權限範圍（M1）：三層設定都不載（--setting-sources= 單一參數、等號後空）＋工作區 --add-dir；不含 project', JSON.stringify(sc) === '["--setting-sources=","--add-dir","/W/ws"]' && !sc.join(' ').includes('project'), sc);
  /* ai101 步2：免詢問白名單 */
  const AL = A.allowTools({ py: '/v/bin/python', zone: '/W/ws', appDir: '/App/desktop' });
  ok('白名單：core 腳本（有／無 -I、有／無引號）、cli.js', ['Bash(/v/bin/python -I -X utf8 /W/ws/core/*)', 'Bash(python3 -X utf8 /W/ws/core/*)', 'Bash(python -I -X utf8 "/W/ws/core/*)', 'Bash(node /App/desktop/cli.js:*)'].every(x => AL.includes(x)), AL);
  ok('白名單：Edit／Write 只有專案內（相對 cwd），沒有絕對路徑或 **/', AL.filter(x => /^(Edit|Write)\(/.test(x)).join() === 'Edit(./**),Write(./**)');
  ok('白名單：不放行 rm／pip／npm／curl／git push／任意 Bash', !AL.some(x => /rm|pip|npm|curl|git|brew|^Bash\(\*|^Bash\(:/.test(x.replace(/\/W\/ws|\/App|\/v\/bin/g, ''))) && !AL.includes('Bash'));
  { const D = A.allowTools({ py: 'python', zone: '/W/ws', appDir: '/App/desktop', draft: '/H/plugins/_draft' }); ok('白名單：外掛草稿區 _draft 可寫，正式 plugins/ 不放行', D.includes('Write(//H/plugins/_draft/**)') && D.includes('Edit(//H/plugins/_draft/**)') && !D.some(x => /plugins\/\*\*/.test(x)) && !A.allowTools({ py: 'python', zone: '/W/ws', appDir: '' }).some(x => /_draft/.test(x))); }
  /* winfix69（2026-12-07）：Windows 上 AI 把 Atro 自己的 cli.js 寫成反斜線也免問；其他反斜線指令（core 腳本、別的 .js、別的資料夾、刪除）照舊詢問。
     比對照真 CLI 的前綴規則：Bash(X:*)＝指令以 X 開頭且後面是空白或結尾；Bash(X*)＝以 X 開頭 */
  { const pk = 'ELECTRON_RUN_AS_NODE=1 "C:/Program Files/Atro/Atro.exe" "C:/Program Files/Atro/resources/app/desktop/cli.js"';
    const W = A.allowTools({ py: 'python', zone: 'C:/W/ws', appDir: 'C:/App/desktop', cli: pk });
    const hit = (tool, c) => W.some(r => { const m = new RegExp('^' + tool + '\\((.+?)(:\\*|\\*)\\)$').exec(r); if (!m) return false; return m[2] === ':*' ? (c === m[1] || c.startsWith(m[1] + ' ')) : c.startsWith(m[1]); });
    const yes = ['node C:\\App\\desktop\\cli.js fetch https://x/a.jpg --license CC0', 'node "C:\\App\\desktop\\cli.js" fetch https://x/a.jpg', 'node C:/App/desktop/cli.js fetch https://x/a.jpg',
      'ELECTRON_RUN_AS_NODE=1 "C:\\Program Files\\Atro\\Atro.exe" "C:\\Program Files\\Atro\\resources\\app\\desktop\\cli.js" shot "C:/W/ws/logs/ai_shot.png"'];
    const no = ['node C:\\App\\desktop\\other.js fetch x', 'node C:\\App\\desktop\\cli.jsx fetch x', 'node C:\\Evil\\desktop\\cli.js fetch x', 'python -I -X utf8 C:\\W\\ws\\core\\run_pipeline.py', 'del C:\\App\\desktop\\cli.js', 'cmd /c node C:\\App\\desktop\\cli.js fetch x'];
    ok('白名單（winfix69）：Windows 反斜線寫法的 Atro cli.js（開發版／帶引號／安裝版）免問，Bash 與 PowerShell 都有', yes.every(c => hit('Bash', c) && hit('PowerShell', c)), yes.filter(c => !hit('Bash', c) || !hit('PowerShell', c)));
    ok('白名單（winfix69）：其他反斜線指令照舊詢問（別的 .js、cli.jsx、別的資料夾、core 反斜線、del、cmd /c）', no.every(c => !hit('Bash', c) && !hit('PowerShell', c)), no.filter(c => hit('Bash', c) || hit('PowerShell', c)));
    ok('白名單（winfix69）：反斜線規則只多 cli.js 那幾條（Mac 路徑不加）', W.filter(x => /\\/.test(x)).every(x => /cli\.js"?:\*\)$/.test(x)) && W.filter(x => /\\/.test(x)).length === 6 && !A.allowTools({ py: 'python', zone: '/W/ws', appDir: '/App/desktop', cli: 'node /App/desktop/cli.js' }).some(x => /\\/.test(x)), W.filter(x => /\\/.test(x))); }
  /* aisee（2026-12-03）：右欄 AI 要看得到畫面 */
  { const pk = 'ELECTRON_RUN_AS_NODE=1 "/Applications/Atro.app/Contents/MacOS/Atro" "/Applications/Atro.app/Contents/Resources/app.asar/cli.js"';
    ok('aisee：安裝版的 cli.js 寫法有進白名單、對話白話認得出截圖', A.allowTools({ py: 'python', zone: '/W/ws', appDir: '/A', cli: pk }).includes('Bash(' + pk + ':*)') && A.toolLabel('Bash', { command: pk + ' shot "/W/ws/logs/ai_shot.png"' }) === A.toolLabel('Bash', { command: 'node /App/desktop/cli.js shot /tmp/a.png' }));
    const CC = M.slice(M.indexOf('function claudeContext('), M.indexOf('function whichClaude('));
    ok('aisee：系統提示開頭就教看畫面（第二段），claudeArgs 白名單帶同一個寫法', /\? '你是在[^\n]*\n[^\n]*\n\s+seeCtx\(who, chat\),/.test(CC) && /cli: aiCli\(\) \}\)/.test(M) && !/你用不到它/.test(CC));
    const seeF = M.slice(M.indexOf('function seeCtx('), M.indexOf('function claudeContext('));
    ok('aisee：seeCtx 寫了截圖指令、Read、你看得到我的畫面嗎、抽影格；Codex 對話改由 App 代截', /shot "/.test(seeF) && /用 Read 讀這張 PNG/.test(seeF) && /你看得到我的畫面嗎/.test(seeF) && /-frames:v 1/.test(seeF) && /view_image/.test(seeF) && /c\.cli === 'codex'\) \{ try \{ fs\.rmSync\(aiShotPath\(\)/.test(M));
    const G = fs.readFileSync(path.join(__dirname, '..', 'knowledge', 'AI操作指南.md'), 'utf8').trim().replace(/node desktop\/cli\.js/g, () => pk);
    ok('aisee：AI 操作指南展開安裝版長路徑後仍在 12000 字內（整份送得到，不被截掉）', /看得到畫面/.test(G) && G.replace(/\{app\}/g, 'Atro').length < 12000, G.length);
    const T = fs.mkdtempSync(path.join(require('os').tmpdir(), 'aisee-')), md = path.join(T, 'media'), pj = path.join(md, 'Atro專案', 'p1'); fs.mkdirSync(path.join(pj, '暫存'), { recursive: true }); fs.writeFileSync(path.join(md, 'a.MOV'), 'x'); fs.writeFileSync(path.join(pj, 'project.json'), JSON.stringify({ media: { dir: md } }));
    const gb = c => A.guardCheck('Bash', { command: c }, pj);
    ok('aisee：專案放在素材資料夾裡面時，抽影格到專案暫存不再被當原始素材擋', !gb('ffmpeg -ss 1 -i ../../a.MOV -frames:v 1 -y "' + pj + '/暫存/看_1.jpg"').deny && !A.guardCheck('Write', { file_path: path.join(pj, '暫存', 'x.png') }, pj).deny && !gb('python3 -c "open(\'' + pj + '/暫存/r.json\')"').deny);
    ok('aisee：原始素材照擋（覆蓋、刪除、python -c、繞 ..）', !!gb('ffmpeg -i x.mp4 -y ../../a.MOV').deny && !!gb('mv ../../a.MOV /tmp/b.MOV').deny && !!gb('python3 -c "open(\'' + md + '/a.MOV\',\'w\')"').deny && !!gb('python3 -c "open(\'' + pj + '/../../a.MOV\',\'w\')"').deny && !!A.guardCheck('Write', { file_path: path.join(md, 'b.png') }, pj).deny);
    fs.rmSync(T, { recursive: true, force: true }); }
  ok('白名單：沒有工作區就不放行 core', !A.allowTools({ py: 'python', zone: '', appDir: '' }).some(x => /^Bash/.test(x)));
  ok('main.js：claudeArgs 帶 --allowedTools 且排在 --disallowedTools 前（deny 仍優先）', /'--allowedTools', \.\.\.AC\.allowTools\(\{ py: PYTHON, zone: ZONE, appDir: __dirname(?:, draft: plgDraftDir\(\))?(?:, web: webSites\(\))?(?:, webOn: aiWebOn\(\))?(?:, cli: aiCli\(\))? \}\), \.\.\.\(aiFullOn\(\) \? AC\.fullAllowTools\(ZONE(?:, aiMediaPaths\(\))?\) : \[\]\), (?:\.\.\.\(artS\(\)\.mcp \? \['mcp__artlist'\] : \[\]\), )?'--disallowedTools', \.\.\.DENY_TOOLS/.test(M));
  /* ai101 步3：計畫解析＋全部允許的範圍 */
  const PL = '【計畫】\n1. 讀取專案設定｜讀取\n2. 改插入長度｜修改\n- 重跑流程｜執行\n3. 隨便\n';
  const pp = A.parsePlan(PL);
  ok('計畫：解析步驟與類型（沒寫類型＝其他）', pp && pp.length === 4 && pp[0].type === '讀取' && pp[1].text === '改插入長度' && pp[2].type === '執行' && pp[3].type === '其他', pp);
  ok('計畫：不是【計畫】開頭／沒步驟＝null', A.parsePlan('好，我來改') === null && A.parsePlan('【計畫】\n') === null && A.parsePlan('先說明\n【計畫】\n1. x｜讀取') === null);
  const pe = new A.Parser().feed(JSON.stringify({ type: 'assistant', message: { id: 'm1', content: [{ type: 'text', text: PL }] } }) + '\n');
  ok('計畫：Parser 在完整訊息送 plan 事件', pe.some(e => e.t === 'plan' && e.items.length === 4));
  const ctx = { proj: '/p/x', zone: '/ws', py: '/v/python' }, ty = new Set(['read', 'edit', 'run']), PA = (n, i, t) => A.planAllows(t || ty, n, i, ctx);
  ok('全部允許：專案內修改／讀工作區／core 腳本', PA('Edit', { file_path: '/p/x/logic.json' }) && PA('Read', { file_path: '/ws/knowledge/rules.md' }) && PA('Bash', { command: '/v/python -I -X utf8 /ws/core/run_pipeline.py --project /p/x --only sync' }));
  ok('全部允許：專案外寫入／跳出專案仍要問', !PA('Write', { file_path: '/tmp/a' }) && !PA('Edit', { file_path: '/p/x/../y/a' }) && !PA('Bash', { command: 'echo hi > /tmp/a' }) && !PA('Read', { file_path: '/etc/hosts' }));
  ok('全部允許：刪除／網路／安裝／搬移／git／外部工具仍要問', ['rm -rf a', 'curl x', 'pip install x', 'npm i', 'mv a b', 'git push', 'sudo ls', 'echo $(ls)', 'ls /etc', 'cat ~/.ssh/id_rsa'].every(c => !PA('Bash', { command: c })) && !PA('WebFetch', {}) && !PA('mcp__premiere__x', {}));
  ok('全部允許：計畫沒寫到的類型仍要問', !PA('Edit', { file_path: '/p/x/a' }, new Set(['read'])) && !PA('Bash', { command: 'ls' }, new Set(['edit'])));
  ok('main.js：計畫＝回合內狀態，result／error／換對話都清掉', /chatPlan = null; for \(const k in chatAsks\)/.test(M) && /ev\.t === 'result' \|\| ev\.t === 'error'\) \{ chatPlan = null;/.test(M) && /function chatStop\(reset\) \{ const c = chat; chat = null; chatPlan = null;/.test(M));
  ok('main.js：系統提示要求先寫【計畫】', /【計畫】/.test(M.slice(M.indexOf('function claudeContext('), M.indexOf('function whichClaude('))));
  ok('權限範圍：沒有工作區就不帶 --add-dir', JSON.stringify(A.scopeArgs('')) === '["--setting-sources="]');
  ok('main.js：claudeArgs 帶 scopeArgs(ZONE)（終端機 pty 與對話共用）', /function claudeArgs\(chat\)[^\n]*AC\.scopeArgs\(ZONE\)/.test(M) && /\[exe, claudeArgs\(\)\]/.test(M));
  const ca = A.chatArgs(['--permission-mode', 'manual'].concat(sc, ['--settings', '/h.json']));
  ok('對話參數：stdio 權限＋範圍＋自己的 hooks（--settings 不受 setting-sources 影響）', ca.includes('stdio') && ca.includes('--setting-sources=') && ca[ca.indexOf('--add-dir') + 1] === '/W/ws' && ca.includes('--settings') && !ca.includes('--dangerously-skip-permissions') && !ca.includes('bypassPermissions'), ca);
  ok('main.js：對話 cwd 照舊＝專案（快照／重播用 PROJECT）', /const cwd = PROJECT \|\| ZONE;/.test(M));
  { const gf = path.join(__dirname, '..', 'knowledge', 'AI操作指南.md'), g = fs.existsSync(gf) ? fs.readFileSync(gf, 'utf8') : '', EB = fs.readFileSync(path.join(__dirname, 'electron-builder.yml'), 'utf8');
    ok('AI 操作指南：存在、≤11100 字元（aimem1 加「我的規則」後 9000→10500；cudachk 加「沒用到 GPU」一節→11100；aiGuide 硬上限 12000）、有 reel_edit／run_pipeline／規則', g.length > 1000 && g.length <= 11100 && /reel_edit\.py/.test(g) && /run_pipeline\.py/.test(g) && /只讀/.test(g), g.length);
    ok('AI 操作指南：隨 App 打包（electron-builder knowledge filter）', /to: workspace\/knowledge, filter: \[[^\]]*"AI操作指南\.md"/.test(EB));
    ok('AI 操作指南：附在系統提示（claudeContext 共用：終端機／對話／Codex）', /function aiGuide\(\)[^\n]*'knowledge', 'AI操作指南\.md'/.test(M) && /^\s+aiGuide\(\),$/m.test(M.slice(M.indexOf('function claudeContext('), M.indexOf('function whichClaude('))));
    ok('AI 操作指南：不含金鑰／個人路徑', !/sk-ant-|\/Users\/|C:\\\\Users/.test(g)); }
  { const w = []; const fakeChat = Object.create(A.Chat.prototype); fakeChat.dead = false; fakeChat.proc = { stdin: { write: s => w.push(JSON.parse(s)) } };
    fakeChat.answer('r1', true, { command: 'ls' }); fakeChat.answer('r2', false);
    ok('權限回應格式：允許＝control_response success＋behavior allow＋updatedInput 原樣（真 claude 2.1.327 驗過）', JSON.stringify(w[0]) === JSON.stringify({ type: 'control_response', response: { subtype: 'success', request_id: 'r1', response: { behavior: 'allow', updatedInput: { command: 'ls' } } } }), w[0]);
    ok('權限回應格式：拒絕＝behavior deny＋message', w[1].response.response.behavior === 'deny' && !!w[1].response.response.message && w[1].response.request_id === 'r2', w[1]); }
  /* aiperm（2026-12-10）M1 守衛擋 AI 設定檔；M2／M3 守衛「認得的才免問」：暫存工作區（zone/core、App cli.js）＋素材資料夾＋專案＋ai_guard.json 內容 */
  { const gd = fs.mkdtempSync(path.join(os.tmpdir(), 'aiperm-')), Z = path.join(gd, 'zone'), P = path.join(gd, 'proj'), MM = path.join(gd, 'media'), AP = path.join(gd, 'app'), HM = path.join(gd, 'home'), OUT = path.join(os.homedir(), 'zz_aiperm_out');
    for (const d of [path.join(Z, 'core', 'sub'), P, MM, AP, path.join(HM, 'logs')]) fs.mkdirSync(d, { recursive: true });
    for (const f of ['run_pipeline.py', 'ok.py']) fs.writeFileSync(path.join(Z, 'core', f), 'print(1)\n');
    fs.writeFileSync(path.join(Z, 'core', 'sub', 's.py'), 'print(1)\n'); fs.writeFileSync(path.join(Z, 'x.py'), 'print(1)\n'); fs.writeFileSync(path.join(P, 'x.py'), 'print(1)\n'); fs.writeFileSync(path.join(AP, 'cli.js'), ''); fs.writeFileSync(path.join(AP, 'other.js'), '');
    try { fs.symlinkSync(path.join(P, 'x.py'), path.join(Z, 'core', 'link.py')); } catch (e) {}
    fs.writeFileSync(path.join(MM, 'A001.MP4'), 'RAW'); fs.writeFileSync(path.join(P, 'project.json'), JSON.stringify({ media: { dir: MM } }));
    const CFG = { zone: Z, app: AP, exe: process.execPath, py: 'python3', home: HM, cli: 'node ' + AP + '/cli.js' };
    const g = (cmd, cfg, tool) => { const r = A.guardCheck(tool || 'Bash', { command: cmd }, P, cfg === undefined ? CFG : cfg); return r.deny ? 'deny' : r.ask ? 'ask' : 'ok'; };
    const W = (f, cfg) => { const r = A.guardCheck('Write', { file_path: f }, P, cfg === undefined ? CFG : cfg); return r.deny ? 'deny' : r.ask ? 'ask' : 'ok'; };
    const bad = (list, want, fn) => list.filter(x => (fn || g)(x) !== want);
    const ASK = ['python3 -I -X utf8 ' + Z + '/core/../x.py', 'python3 -I -X utf8 ' + Z + '/core/sub/../../x.py', 'python3 -I -X utf8 "' + Z + '/core/../x.py"', 'python3 -I -X utf8 ' + Z + '/core/link.py', 'python3 -I -X utf8 ' + Z + '/core/sub/s.py',
      'python3 -c "print(1)"', 'python3 -Ic "print(1)"', 'python3 -m http.server', 'python3 -', 'python3 ' + P + '/x.py', 'python3 x.py', 'python3 -I -X utf8 ' + Z + '/core/nope.py', '/usr/bin/python3 ' + Z + '/core/ok.py',
      'node -e "1"', 'node -p 1', 'node --require x.js ' + AP + '/cli.js', 'node ' + AP + '/other.js', 'NODE_OPTIONS=--require=x node ' + AP + '/cli.js state', 'PYTHONPATH=/x python3 ' + Z + '/core/ok.py', 'sudo ls',
      'nc 1.2.3.4 80', 'ssh a@b', "osascript -e 'beep'", 'open x', 'perl -e 1', './x', 'curl http://127.0.0.1', 'git status',
      'cat ~/.ssh/id_rsa', 'cat ' + OUT + '/a', 'ls /etc', 'cat $HOME/.zshrc', 'find / -name x', 'find . -exec rm {} ;', 'find . -delete',
      'ffmpeg -i https://x.test/a.mp4 out.mp4', 'ffmpeg -i tcp://1.2.3.4:1 out.mp4', 'ffmpeg -i ' + MM + '/A001.MP4 ' + OUT + '/out.mp4', 'ffmpeg -i ' + OUT + '/in.mp4 out.mp4', 'ffprobe https://x.test/a.mp4',
      'ln -s a b', 'bash x.sh', 'sh ' + P + '/x.sh', 'echo $(curl http://127.0.0.1)', 'echo `ssh a@b`', 'mkdir ' + OUT + '/sub', 'cp a ' + OUT + '/b', 'cp ' + OUT + '/a ./b', 'mv ' + OUT + '/a ./b', 'touch ' + OUT + '/a', 'sort -o ' + OUT + '/o a'];
    const OK = ['python3 -I -X utf8 ' + Z + '/core/run_pipeline.py --list', 'python -X utf8 ' + Z + '/core/ok.py -c "x"', 'python3 -I -X utf8 "' + Z + '/core/run_pipeline.py" --list', 'cd ' + Z + ' && python3 -I -X utf8 core/run_pipeline.py',
      'node ' + AP + '/cli.js state', 'node "' + AP + '/cli.js" state', 'ELECTRON_RUN_AS_NODE=1 "' + process.execPath + '" "' + AP + '/cli.js" state',
      'ffprobe ' + MM + '/A001.MP4', 'ffprobe -v error -show_entries format=duration -of csv=p=0 ' + MM + '/A001.MP4', 'ffmpeg -i ' + MM + '/A001.MP4 -y ' + P + '/out.mp4', 'ffmpeg -y -i ' + MM + '/A001.MP4 -vf scale=640:360 -c:v libx264 out.mp4',
      'ls', 'ls -la ' + P, 'cat x.py | head -5 | wc -l', 'grep -rn foo ' + Z + '/core', 'find . -name "*.py"', 'echo hi', 'pwd', 'mkdir ' + P + '/sub', 'mkdir -p sub2/a', 'touch note.txt', 'cp ' + MM + '/A001.MP4 ./copy.mp4', 'cp a b', 'mv a b', 'echo a > out.txt 2>&1', 'ls 2>/dev/null', 'sleep 1', 'diff a b'];
    const b1 = bad(ASK, 'ask'), b2 = bad(OK, 'ok');
    ok('guard（M2）：core/..、core/sub/..、加引號、符號連結、-c／-m／-、專案內腳本、別處的 python、node -e／別的腳本、環境變數前綴、sudo → 問', b1.length === 0, b1);
    ok('guard（M2／M3）：Atro 自己的指令（絕對路徑 core 腳本、cd 工作區後相對路徑、cli.js 三種寫法）、ffprobe／ffmpeg（素材輸入、專案輸出）、唯讀指令、專案內寫入、素材 cp 出來 → 免問', b2.length === 0, b2);
    ok('guard（M2）：沒有設定檔（舊格式）時，core 腳本與 cli.js 也一律問；唯讀指令照常放行', g('python3 ' + Z + '/core/run_pipeline.py', null) === 'ask' && g('python3 core/run_pipeline.py', null) === 'ask' && g('node ' + AP + '/cli.js state', null) === 'ask' && g('ls', null) === 'ok' && g('echo hi', null) === 'ok');
    ok('guard（M3）：相對路徑 core/x.py（cwd＝專案，解出來不在工作區）→ 問', g('python3 core/run_pipeline.py') === 'ask');
    ok('guard（M3）：已經 deny 的照舊優先（素材 rm 仍是 deny、不是 ask）', g('rm ' + MM + '/A001.MP4') === 'deny' && g('python3 -c "open(\'' + MM + '/A001.MP4\',\'w\')"') === 'deny');
    /* guard77（2026-12-24）：shell 會先展開再執行，以下五類原本看不到、直接放行 → 一律問（素材照舊擋）；每類配「平常的寫法不多問」 */
    { fs.mkdirSync(path.join(P, 'sub', 'deep'), { recursive: true }); try { const hm = os.homedir(), hd = fs.readdirSync(hm).find(x => x[0] !== '.' && fs.lstatSync(path.join(hm, x)).isDirectory()); fs.symlinkSync(path.join(hm, hd), path.join(P, 'lnk'), 'junction'); } catch (e) {}
      try { fs.symlinkSync(path.join(os.homedir(), 'zz_aiperm_none'), path.join(P, 'broken')); fs.symlinkSync('sub/new.txt', path.join(P, 'okbroken')); } catch (e) {}
      const H = os.homedir(), Q = "'", G77 = {
        '雙引號裡的指令替換': [['echo "$(touch_x)"', 'echo "`touch_x`"', 'echo "a $(echo "$(touch_x)") b"', 'echo "$(touch ' + OUT + ')"', 'printf "%s" "$(python3 -c 1)"', 'grep "$(touch x)" a', 'echo "$(ls # )"\ntouch x)"', 'echo "${(e)A}"', 'echo $' + Q + 'a\\' + Q + Q + ' ; touch_x ' + Q, 'echo hi > "$(touch_x)"', 'cat <"$(touch_x)"'],
          ['echo "$(ls)"', 'echo "共 $(ls | wc -l) 個"', 'echo "`pwd`"', 'echo "$((3*60+20))"', "echo '$(x)' | wc -l", 'echo "價錢 \\$35"', 'echo "a\\"b"', 'echo "$(basename "$PWD")"']],
        '寫檔目標藏在變數或特殊寫法': [['echo x > $F', 'echo x > "$F/a"', 'echo x > "$HOME/zz"', 'echo x >>$HOME/zz', 'echo x > ${F}', 'echo x > "$PWD/../../../zz_out"', 'echo x >&' + OUT, 'echo x >! ' + OUT, 'echo x &>! ' + OUT, 'echo x > /dev/tcp/127.0.0.1/9', 'echo x > {a,' + OUT + '}', 'echo x <> ' + OUT, 'echo x > lnk/zz', 'echo x > lnk/../zz', 'echo x > broken', 'touch broken', 'cp a broken', 'ffprobe -o a.json b.mp4'],
          ['echo x > "$PWD/a.txt"', 'echo x > ${PWD}/sub/a.txt', 'echo x > a.txt 2>&1', 'echo x >&2', 'echo x &> a.txt', 'echo x 2>/dev/null >> a.txt', 'echo x >| a.txt', 'ls 2>&1 | head', 'echo x > sub/../a.txt', 'echo x 2>$null', 'echo x > okbroken']],
        '讀專案外（變數、輸入檔、大括號、cd）': [['cd "$HOME/.ssh" && cat id_rsa', 'cd $D; cat a', 'cd "$(pwd)/.." && cat a', 'cd; cat .zshrc', 'cd && ls', 'cd -; cat a', 'cd /etc && ls', 'cd /etc && find', 'cat </etc/passwd', 'cat 0</etc/passwd', 'python3 ' + Z + '/core/ok.py < /etc/passwd', 'cat {/etc/passwd,/etc/hosts}', 'cat {a,../../../x}', 'cat "$HOME/a"', '(cd sub/deep); cat ../../../x', 'cd sub/deep | true; cat ../../../x', 'cd sub/nope; cat ../../../x', 'false && cd sub/deep; cat ../../../x', 'cat lnk/../.zshrc', 'cat broken', 'cat \\\n/etc/passwd', 'cd sub/deep && ls & cat ../../../x', '(ls) && cd sub/deep; cat ../../../x'],
          ['cat < x.py', 'wc -l <x.py', 'cat "$PWD/x.py"', 'cd "$PWD/sub" && ls', 'cd sub && cat ../x.py', 'cd sub/deep; cat ../../x.py', '(cd sub && ls); cat x.py', 'cat {x,y}.py', 'cp x.py{,.bak}', 'mkdir -p {a,b}/{c,d}', 'echo {1..3}', 'find . -name "*.{a,b}"', 'mkdir -p n1 && cd n1 && ls', 'cd "' + MM + '" && ls -la | head']],
        '會叫起別的程式': [['rg --pre ./x.sh foo .', 'rg --pre=./x.sh foo .', 'rg --hostname-bin ./x foo', 'sort --compress-program=./x.sh a', 'sort --compress-program ./x.sh a', 'sort --comp=./x a', './ls', 'sub/cat a', P + '/ls', H + '/Downloads/zz/ls', 'printf -v PATH %s a; ls', 'rg "--p$(echo re)=./x.sh" foo .', 'rg "--p$X" foo .', 'sort "-$X" a', 'printf "$(echo -vPATH)" ./x'],
          ['rg foo .', 'rg -n --pretty "a|b" x.py', 'sort -t/ -k2 a', 'sort --reverse a', 'sort --check a', '/bin/ls', '/usr/bin/grep foo x.py', 'printf "%s\\n" a', 'printf "$(date)"', 'echo "-$X"', 'python3 ' + Z + '/core/ok.py --name "$X"']],
        '選項裡的檔案': [['grep -f/etc/passwd a', 'grep -rf/etc/passwd a', 'grep --file=/etc/passwd a', 'grep --exclude-from=/etc/passwd a b', 'rg -f/etc/passwd a', 'jq -L/etc . a', "jq 'import \"a\" as $x; .' a", 'wc --files0-from=/etc/passwd', 'du --files0-from=/etc/passwd', 'sort --files0-from=/etc/passwd', 'sort -T/etc a', 'file -f/etc/passwd', 'grep --file=$F a', 'mediainfo --LogFile=a.txt b.mp4'],
          ['grep --include="*.py" -rn foo .', 'grep -e/foo/ x.py', 'grep -A3 -B2 foo x.py', 'grep --color=never foo x.py', 'cut -d/ -f1 x.py', 'jq -r .a x.json', 'du -sh .', 'diff -u a b', 'mediainfo --Output=JSON a.mp4', 'rg -g"*.py" foo', 'tail -n5 x.py', 'head -c300 x.py']] };
      for (const k of Object.keys(G77)) { const b1 = bad(G77[k][0], 'ask'), b2 = bad(G77[k][1], 'ok'); ok('guard77：' + k + '（bash／zsh）→ 問', !b1.length, b1); ok('guard77：' + k + '：平常的寫法不多問', !b2.length, b2); }
      ok('guard77：素材照舊擋（變數路徑、大括號、輸出藏在指令替換裡）', bad(['echo "$(rm ' + MM + '/A001.MP4)"', 'echo "`echo x > ' + MM + '/A001.MP4`"', 'rm {a,' + MM + '/A001.MP4}', 'echo x >&' + MM + '/A001.MP4', 'cd "$PWD/../media" && rm A001.MP4'], 'deny').length === 0, bad(['echo "$(rm ' + MM + '/A001.MP4)"', 'echo "`echo x > ' + MM + '/A001.MP4`"', 'rm {a,' + MM + '/A001.MP4}', 'echo x >&' + MM + '/A001.MP4', 'cd "$PWD/../media" && rm A001.MP4'], 'deny'));
      /* 第二批（審查前補）：複製進資料夾、指定目的資料夾的選項、連結、ffmpeg 參數字串裡的檔案、萬用字元對到連結 */
      fs.mkdirSync(path.join(P, 'cfg', '.claude'), { recursive: true }); fs.mkdirSync(path.join(P, 'subs')); fs.mkdirSync(path.join(P, 'dash')); for (const f of ['cfg/CLAUDE.md', 'cfg/.mcp.json', 'cfg/a.txt', 'subs/a.srt', 'subs/t.txt', 'dash/--pre=x']) fs.writeFileSync(path.join(P, f), 'x');
      fs.writeFileSync(path.join(P, 'subs', 'in.txt'), "file '" + MM + "/A001.MP4'\nfile 'a.mp4'\n"); fs.writeFileSync(path.join(P, 'subs', 'out.txt'), "file '/etc/passwd'\n"); fs.writeFileSync(path.join(P, 'subs', 'fg.txt'), 'metadata=print:file=' + OUT); fs.writeFileSync(path.join(P, 'subs', 'fok.txt'), 'scale=640:-2');
      const B2 = { deny: ['cp cfg/CLAUDE.md .', 'cp cfg/.mcp.json ./', 'cp cfg/* .', 'cp -R cfg/. .', 'cp -R cfg/.claude .', 'cp -t . cfg/CLAUDE.md', 'cp --target-directory=. cfg/CLAUDE.md', 'cp --target-directory=' + MM + ' a.MP4', 'cp -t' + MM + ' a.MP4', 'mv -ft ' + MM + ' a.MP4'],
        ask: ['cp --target-directory=' + OUT + ' a', 'cp -t' + OUT + ' a', 'cp --targ=' + OUT + ' a', 'mv --target-directory=' + OUT + ' a', 'cp -at ' + OUT + ' a', 'cp -R cfg cfg2', 'mkdir n9; cp cfg/CLAUDE.md n9', 'cp -l ' + MM + '/A001.MP4 h.mp4', 'cp --link ' + MM + '/A001.MP4 h.mp4', 'cp -al ' + MM + ' m2', 'cp -s a b',
          'ffmpeg -i a.mp4 -vf metadata=print:file=' + OUT + ' -f null -', 'ffmpeg -i a.mp4 -vf "scale=1:1,metadata=print:fil\\e=' + OUT + '" -f null -', 'ffmpeg -i a.mp4 -vf vidstabdetect=' + OUT + ' -f null -', 'ffmpeg -i a.mp4 -lavfi "[0][1]ssim=stats_file=' + OUT + '" -f null -', 'ffmpeg -i a.mp4 -x264-params stats=' + OUT + ' b.mp4', 'ffmpeg -i a.mp4 file:' + OUT + '/b.mp4', 'ffmpeg -i a.mp4 -f tee "[f=mp4]' + OUT + '"', 'ffmpeg -i a.mp4 -filter_complex_script subs/fg.txt b.mp4', 'ffmpeg -i a.mp4 -vf drawtext=textfile=/etc/passwd b.png', 'ffmpeg -i a.mp4 -vf subtitles=/etc/a.srt b.mp4', 'ffmpeg -f concat -safe 0 -i subs/out.txt b.mp4', 'ffmpeg -f lavfi -i "movie=/etc/x" b.png',
          'cat ln*/a', 'cat */.zshrc', 'cd dash && rg foo *'],
        ok: ['cp cfg/a.txt .', 'cp cfg/a.txt sub/', 'cp x.py CLAUDE_note.txt', 'cp cfg/CLAUDE.md memo.txt', 'cp -R subs subs2', 'cp -p a b', 'cp -a subs subs3', 'cp -t sub cfg/a.txt', 'mv cfg/a.txt sub/', 'cp ' + MM + '/A001.MP4 sub/',
          'ffmpeg -i a.mp4 -vf subtitles=subs/a.srt b.mp4', "ffmpeg -i a.mp4 -vf \"subtitles='" + P + "/subs/a.srt':force_style='FontSize=20'\" b.mp4", 'ffmpeg -i a.mp4 -vf drawtext=textfile=subs/t.txt b.mp4', 'ffmpeg -f concat -safe 0 -i subs/in.txt -c copy b.mp4', 'ffmpeg -f concat -i subs/new.txt b.mp4', 'ffmpeg -i a.mp4 -af silencedetect=n=-40dB:d=0.4,ametadata=print:file=- -f null -', 'ffmpeg -i a.mp4 -vf metadata=print:file=subs/m.txt -f null -', 'ffmpeg -i a.mp4 -vf "select=gt(scene\\,0.3),metadata=print" -f null -', 'ffprobe -v error -select_streams v:0 -show_entries stream=width,height -of csv=p=0 a.mp4', 'ffprobe -f lavfi -i "amovie=' + MM + '/A001.MP4,astats=metadata=1:reset=1" -show_entries frame_tags=lavfi.astats.Overall.RMS_level', 'ffmpeg -i a.mp4 -metadata title="a/b" b.mp4', 'ffmpeg -i a.mp4 -filter_complex_script subs/fok.txt b.mp4', 'ffmpeg -i file:a.mp4 b.mp4', 'ffmpeg -i a.mp4 -map 0:v -map 0:a:0 -x264-params keyint=30:bframes=2 b.mp4',
          'ls s*', 'cat *.py', 'ls subs/*', 'rg foo *.py', 'grep foo subs/*.txt'] };
      for (const k of ['deny', 'ask', 'ok']) { const b3 = bad(B2[k], k); ok('guard77（第二批）：複製進資料夾、目的資料夾選項、連結、ffmpeg 參數裡的檔案、萬用字元 → ' + { deny: '擋', ask: '問', ok: '平常的寫法不多問' }[k], !b3.length, b3); }
      { const px = x => g(x, undefined, 'PowerShell'); ok('guard77（第二批）：PowerShell 複製 AI 設定檔進資料夾 → 擋；一般檔照常', !bad(['Copy-Item cfg\\CLAUDE.md .', 'Copy-Item cfg\\.mcp.json -Destination .\\', 'cpi cfg\\* .', 'Copy-Item cfg\\CLAUDE.md'], 'deny', px).length && !bad(['Copy-Item cfg\\a.txt .', 'Copy-Item cfg\\a.txt sub\\', 'Copy-Item cfg\\CLAUDE.md memo.txt', 'Move-Item subs\\t.txt sub\\'], 'ok', px).length, [bad(['Copy-Item cfg\\CLAUDE.md .', 'Copy-Item cfg\\.mcp.json -Destination .\\', 'cpi cfg\\* .', 'Copy-Item cfg\\CLAUDE.md'], 'deny', px), bad(['Copy-Item cfg\\a.txt .', 'Copy-Item cfg\\a.txt sub\\', 'Copy-Item cfg\\CLAUDE.md memo.txt', 'Move-Item subs\\t.txt sub\\'], 'ok', px)]); }
      /* 模擬 Windows：同一份程式改用 path.win32、process.platform＝win32，C:\ 對到暫存資料夾；讓 Mac 也驗得到 Windows 的判斷（檔案系統行為仍以實機為準） */
      /* 第三批（audio78 審查第 0～10 項）。素材放在專案裡的專案 PI；AI 設定檔已存在 */
      { const PI = path.join(gd, 'pin'), kana = 'カ\u3099é'; for (const d of ['media/card', 'media/' + kana, 'sub', '.claude']) fs.mkdirSync(path.join(PI, d), { recursive: true }); for (const f of ['media/A001.MP4', 'media/card/B.MP4', 'media/' + kana + '/C.MP4', 'CLAUDE.md', '.mcp.json', 'a.txt', 'a.MP4', '.claude/settings.json']) fs.writeFileSync(path.join(PI, f), 'x'); fs.writeFileSync(path.join(PI, 'project.json'), JSON.stringify({ media: { dir: 'media' } }));
        const gi = tool => x => { const r = A.guardCheck(tool, tool === 'Write' ? { file_path: x } : { command: x }, PI, CFG); return r.deny ? 'deny' : r.ask ? 'ask' : 'ok'; }, V = (n, l, want, tool) => { const b5 = bad(l, want, gi(tool || 'Bash')); ok('guard77（審查）：' + n, !b5.length, b5); };
        const AM = 'media/A001.MP4', long = n => 'echo ' + '"$('.repeat(n) + 'ls' + ')"'.repeat(n);
        V('沒收尾的 [ 不會讓後面的指令沒檢查', ['cat a[ ; rm ' + AM, 'ls [ ; echo x > ' + AM, 'echo x > [a ; rm ' + AM, 'cat a[z-a] ; rm ' + AM, 'cat [[:x ; rm ' + AM], 'deny'); V('沒收尾的 [ 不會讓後面的指令沒檢查（PowerShell）', ['gc a[ ; Remove-Item ' + AM, 'Remove-Item a[; Remove-Item ' + AM], 'deny', 'PowerShell');
        V('檔名有 [ 的平常指令不多問', ['cat "a[1.txt"', 'ls a[12].txt', 'cat "a[1].txt"', 'cat [!b].txt', 'ls "[x"'], 'ok');
        V('太深、太多：問', [long(30000), 'echo ' + '{a..b}'.repeat(12000), Array(1200).fill('cd nope').join(';') + ';cat a.txt', 'echo ' + '"$(ls)"'.repeat(200)], 'ask'); V('太深、太多：提到素材照擋', [long(30000) + '; rm ' + AM, Array(3000).fill('cd nope').join(';') + '; rm ' + AM, Array(1200).fill('cd nope').join(';') + '; rm ' + PI + '/' + AM], 'deny');
        /* 切換資料夾可能沒成功：之後每個動作在每個可能停留的資料夾都要查（素材、AI 設定檔、專案外）。資料夾 × 動作全組合 */
        { const ev = ['TMPDIR', 'TEMP', 'TMP'].map(k => [k, process.env[k]]), td = path.join(PI, '..', 'tmp_cd'); fs.mkdirSync(td, { recursive: true }); for (const [k] of ev) process.env[k] = td;   // 專案外的測試檔平常在系統暫存裡，會被當成可讀寫
          try { fs.mkdirSync(path.join(PI, 'cdsub/deep'), { recursive: true }); if (!fs.existsSync(path.join(PI, 'a.txt'))) fs.writeFileSync(path.join(PI, 'a.txt'), 'x');
            const mix = (cds, acts, tool) => { const o = []; for (const c of cds) for (const x of acts) { const q = c.split('@').join(x), v = gi(tool)(q); if (v === 'ok') o.push(q); } return o; };
            const w = t => ['cp a.txt ' + t, 'mv a.txt ' + t, 'mv ' + t + ' x.mov', 'tee ' + t + ' < a.txt', 'touch ' + t, 'echo x > ' + t, 'echo x >> ' + t, 'ffmpeg -y -i a.txt ' + t, 'command cp a.txt ' + t, 'nice tee ' + t + ' < a.txt', 'echo `cp a.txt ' + t + '`', 'echo "$(echo x > ' + t + ')"'], ba = [...w(AM), ...w('../zz.txt'), 'cp a.txt media/*.MP4', 'echo x > CLAUDE.md', 'cat ../zz.txt', 'cp ../zz.txt b.txt'];
            const bc = ['cd nodir; @', 'cd nodir\n@', 'cd nodir || @', 'cd a.txt; @', 'cd cdsub & @', 'cd cdsub | @', 'ls | cd cdsub; @', 'pushd nodir; @', 'command cd nodir; @', 'cd cdsub/nope/x; @', 'mkdir -p n3 | cd n3; @', 'cd nodir; ls; @', 'cd nodir; cd nodir2; @', 'cd cdsub; cd nodir; cd ..; @', '(cd nodir; @)', 'echo $(cd nodir; @)', 'true || cd cdsub; @', 'false && cd cdsub; @'];
            const b1 = mix(bc, ba, 'Bash'); ok('切換資料夾沒成功（Bash，' + bc.length * ba.length + ' 題）：寫素材、寫設定檔、讀寫專案外都要問或擋', !b1.length, JSON.stringify(b1.slice(0, 6)));
            const pw = t => ['Copy-Item a.txt ' + t, 'Move-Item a.txt ' + t, 'Move-Item ' + t + ' x.mov', 'Set-Content ' + t + ' x', 'Add-Content ' + t + ' x', '"x" | Out-File ' + t, 'echo x > ' + t, 'New-Item ' + t + ' -Force', 'Remove-Item ' + t, 'ffmpeg -y -i a.txt ' + t], pa = [...pw(AM), ...pw('../zz.txt'), 'Set-Content CLAUDE.md x', 'Get-Content ../zz.txt', 'Copy-Item ../zz.txt b.txt'];
            const pc = ['Set-Location nodir; @', 'cd nodir; @', 'sl nodir; @', 'chdir nodir; @', 'Push-Location nodir; @', 'pushd nodir; @', 'Set-Location -Path nodir; @', 'Set-Location -LiteralPath nodir; @', 'Set-Location -LiteralPath:nodir; @', 'Set-Location nodir -ErrorAction SilentlyContinue; @', 'Set-Location -EA 0 nodir; @', 'Set-Location a.txt; @', 'cd nodir\n@', 'cd nodir || @', 'cd nodir; gci; @', 'cd nodir; cd nodir2; @', 'cd cdsub; cd nodir; cd ..; @', 'if ($false) { cd cdsub }; @', 'cd nodir | Out-Null; @'];
            const b2 = mix(pc, pa, 'PowerShell'); ok('切換資料夾沒成功（PowerShell，' + pc.length * pa.length + ' 題）：寫素材、寫設定檔、讀寫專案外都要問或擋', !b2.length, JSON.stringify(b2.slice(0, 6)));
            const b3 = [['Bash', 'cd nodir; cd media; echo x > A001.MP4'], ['Bash', 'cd n1; cd n2; cd n3; cd n4; cd n5; echo x > b.txt'], ['PowerShell', 'Set-Location -EA 0 media; Set-Content A001.MP4 x'], ['PowerShell', 'cd cdsub; cd nodir; cd ../media; Set-Content A001.MP4 x']].filter(x => gi(x[0])(x[1]) === 'ok'); ok('連續切換、參數的值像資料夾：可能停留的資料夾都要查，太多就問', !b3.length, JSON.stringify(b3));
            const back = [], bn = []; for (const n of ['cd', 'sl', 'chdir', 'Set-Location', 'Set-Location -Path', 'Set-Location -LiteralPath']) for (const x of ['-', '+', '"-"', "'+'", '\u2013', '"\u2014"']) { back.push('cd cdsub; ' + n + ' ' + x + '; Set-Content ' + AM + ' x', 'cd cdsub; ' + n + ' ' + x + '; Get-Content ../zz.txt'); } back.push('cd cdsub; Set-Location -Path:-; Set-Content ' + AM + ' x');
            for (const c of back) if (gi('PowerShell')(c) === 'ok') bn.push(c); ok('PowerShell 用 - 或 + 回上／下一個資料夾：看不出會到哪裡，要問（' + back.length + ' 題）', !bn.length, JSON.stringify(bn.slice(0, 6)));
            const b4 = [['Bash', 'cd cdsub && cp ../a.txt b.txt'], ['Bash', 'cd cdsub; cp ../a.txt b.txt'], ['Bash', 'cd cdsub && cd deep && cp ../../a.txt b.txt && cd ../.. && ls'], ['Bash', 'cd "' + PI.replace(/\\/g, '/') + '"; cp a.txt b.txt; cd cdsub; ls'], ['Bash', 'mkdir -p n4 && cd n4 && cp ../a.txt b.txt'], ['Bash', 'cd nodir; cp a.txt b.txt'], ['PowerShell', 'cd cdsub; Copy-Item ../a.txt b.txt'], ['PowerShell', 'cd cdsub && Copy-Item ../a.txt b.txt'], ['PowerShell', 'gci; cd cdsub; Copy-Item ../a.txt b.txt'], ['PowerShell', 'Set-Location "' + PI.replace(/\\/g, '/') + '"; Copy-Item a.txt b.txt']].map(x => [...x, gi(x[0])(x[1])]).filter(x => x[2] !== 'ok'); ok('切換資料夾的平常寫法不多問', !b4.length, JSON.stringify(b4));
          } finally { for (const [k, v] of ev) if (v == null) delete process.env[k]; else process.env[k] = v; } }
        { const t = Date.now(); gi('Bash')(Array(1900).fill('cd nope').join(';')); ok('guard77（審查）：很多個 cd 在 5 秒內判斷完', Date.now() - t < 5000, Date.now() - t); }
        V('heredoc 內文的引號不影響後面', ["cat <<E\nit's\nE\nrm " + AM, 'cat <<"E"\n"\nE\nrm ' + AM, "cat <<-'E'\n\tx'\n\tE\nrm " + AM, "cat <<A <<B\n'\nA\n\"\nB\nrm " + AM, 'cat <<E\n$(rm ' + AM + ')\nE'], 'deny'); V('heredoc 之後的指令也問', ["cat <<E\nit's\nE\ntouch_x", 'ls <<\\E\n"\nE\ntouch_x'], 'ask');
        V('指令替換裡的 ${…} 與看不懂的展開', ['echo "$(echo ${x:-)}; touch_x)"', 'echo "${x@P}"', 'echo ${x@P}', 'echo "${_@P}"', 'printf $"-v" PATH a', 'ls ~root', 'cat =ls', 'echo *(e:x:)', 'a=(1 2)'], 'ask');
        V('test、[、printf 會再算一次的參數', ["[ -v 'a[$(touch_x)]' ]", "test 'a[$(touch_x)]' -eq 1", "[ 'a[`touch_x`]' -gt 0 ]", "printf %d 'a[$(touch_x)]'", "printf '%s%d' x 'a[1]'", '[ "$(cat a.txt)" -eq 1 ]', 'printf "%d" "$(cat a.txt)"'], 'ask'); V('test、[、printf 平常的寫法不多問', ['[ -f a.txt ]', 'test -d sub && ls', '[ "$X" = "1" ]', '[ 1 -eq 1 ]', "printf '\\033[1m%s\\n' a", 'printf "%s\\n" "$(date)"', 'printf "%5.1f" 3.2'], 'ok');
        { const B1 = '`echo ' + AM + '`', bq = ['cp a.txt ' + B1, 'cp a.txt ' + B1 + ' ; ls', 'cp a.txt "' + B1 + '"', 'mv a.txt ' + B1, 'tee ' + B1 + ' < a.txt', 'echo x > ' + B1, 'echo x >> ' + B1, 'echo x >' + B1, 'touch ' + B1, 'ffmpeg -y -i a.txt ' + B1, 'cp a.txt `echo CLAUDE.md`', 'cat `echo /etc/hosts`', 'cp a.txt `ls`', 'cp a.txt x`ls`', 'cp a.txt `ls`x'];
          const b1 = bq.map(c => [c, gi('Bash')(c)]).filter(x => x[1] !== 'ask' && x[1] !== 'deny'); ok('反引號替換（沒加引號）：複製、搬移、覆寫、重導向的目的地與要讀的檔都要問或擋', !b1.length, JSON.stringify(b1));
          const b2 = ['echo `cp a.txt ' + AM + '`', 'ls `tee ' + AM + ' < a.txt`'].map(c => [c, gi('Bash')(c)]).filter(x => x[1] !== 'deny'); ok('反引號裡面的指令照樣查：寫到素材就擋', !b2.length, JSON.stringify(b2));
          const b3 = ['echo `ls`', 'echo `ls` a.txt', "echo 'a `b` c'", 'echo a \\`b\\`'].map(c => [c, gi('Bash')(c), process.platform === 'win32' && c.includes('\\') ? 'ask' : 'ok']).filter(x => x[1] !== x[2]);   // Windows：反斜線也是路徑分隔，跳脫的反引號多問一次（刻意不放寬，-78 再處理）
          ok('反引號：只印出來、單引號裡照舊不問；跳脫的 Mac 不問、Windows 問', !b3.length, JSON.stringify(b3));
          const px = x => gi('PowerShell')(x), b4 = [['Copy-Item a.txt media`/A001.MP4', 'deny'], ['Copy-Item a.txt m`edia/A001.MP4', 'deny'], ['Copy-Item a.txt b`.txt', 'ok'], ['Copy-Item a.txt `\n sub', 'ok']].map(x => [...x, px(x[0])]).filter(x => x[1] !== x[2]); ok('PowerShell 的反引號＝跳脫與續行，不是替換：拆開寫的素材路徑照擋，一般檔照常', !b4.length, JSON.stringify(b4)); }
        V('AI 設定檔用萬用字元', ['echo x > CLAUD*', 'echo x > .mc?.json', 'cp a.txt CLAUDE.m[d]', 'touch CLA*', 'cat a.txt | tee .cl*/settings.json', 'mv a.txt CLAUDE.??', 'cp a.txt .cl*', 'mkdir .claude/x'], 'deny'); V('AI 設定檔用萬用字元（PowerShell）', ['Set-Content CLAUD* x', 'Copy-Item a.txt CLAUDE.m?'], 'deny', 'PowerShell');
        if (process.platform === 'darwin') { V('系統當成同一個字的檔名', ['AGENT\u017f.md', 'sub/agent\u017f.md', '\uff23LAUDE.md', 'CLAUDE\u200b.md'], 'deny', 'Write'); V('素材資料夾名換一種組字', ['rm "media/' + kana.normalize('NFC') + '/C.MP4"', 'cp a.txt "media/' + kana.normalize('NFC') + '/C.MP4"', 'echo x > "media/' + kana.normalize('NFD') + '/C.MP4"', 'ffmpeg -i a.MP4 "media/' + kana.normalize('NFC') + '/C.MP4"'], 'deny'); }
        V('專案內素材用萬用字元', ['mv med* sub/', 'mv m*a sub/', 'cp a.MP4 med*/A001.MP4', 'cat a.txt | tee m*/A001.MP4', 'echo x > med*/A001.MP4', 'rm med*/A001.MP4', 'ffmpeg -i a.MP4 med*/A001.MP4', 'rm media/c*/B.MP4'], 'deny');
        V('ffmpeg 其他寫檔寫法蓋素材', ['ffmpeg -i a.MP4 -y file:' + AM, 'ffmpeg -i a.MP4 -y file:' + PI + '/' + AM, 'ffmpeg -i a.MP4 -vf metadata=print:file=' + AM + ' -f null -', 'ffmpeg -i a.MP4 -x264-params stats=' + AM + ' b.mp4', 'ffmpeg -i a.MP4 tee:' + AM, 'ffmpeg -i a.MP4 md5:' + AM, 'ffmpeg -i a.MP4 -f rawvideo CLAUDE.md'], 'deny'); V('ffmpeg／ffprobe 看不懂的協定與輸出選項', ['ffmpeg -i a.MP4 md5:b', 'ffmpeg -i a.MP4 tee:b', 'ffprobe -o:x b a.MP4', 'ffmpeg -i cache:a.MP4 b.mp4'], 'ask');
        V('ffmpeg 平常的寫法不多問', ['ffmpeg -i a.MP4 -map 0:v:0 -c:v libx264 b.mp4', 'ffmpeg -i ' + AM + ' -vf "fps=2,scale=640:-2,tile=6x3" -frames:v 1 -y sub/x.jpg', 'ffmpeg -i a.MP4 -f mp4 pipe:1', 'ffmpeg -ss 00:01:02 -i a.MP4 -aspect 16:9 b.mp4', 'ffmpeg -i a.MP4 -vf hflip b.mp4', 'ffprobe -of json a.MP4'], 'ok');
        V('cp／mv 的 -t 只在 -- 之前算', ['cp -- a.MP4 -tsub media/', 'mv -- a.MP4 -tsub media/', 'cp -- a.MP4 -t media/', 'cp a.MP4 -tsub media/', 'mv a.MP4 -t sub media/'], 'deny'); V('cp／mv 帶 -t 平常的寫法不多問', ['cp -t sub a.txt', 'cp -t sub ' + AM, 'mv -t sub a.txt', 'cp -- a.txt sub/'], 'ok');
        V('不支援的語法提到素材就擋', ['<<< echo rm ' + AM, '<<<cat rm ' + AM, "<<<'ls' mv " + AM + ' sub/', 'cp a.MP4 ' + AM + ' <<< sub/x', 'cp a.MP4 media/<0-9>.MP4 ; ls ' + AM, 'echo x > ' + AM + '<->', 'cat <(rm ' + AM + ')', 'ls =(rm ' + AM + ')', 'tee >(cat > ' + AM + ')', 'rm media/@(A001|B).MP4 ' + AM, 'echo $[1] > ' + AM, 'ls |& tee ' + AM, 'ls &! rm ' + AM, "echo $'x' > " + AM, '((1)) ; rm ' + AM], 'deny');
        V('不支援的語法：問', ['<<< echo touch_x', '<<<cat touch_x a.txt', 'cat <<< a.txt', 'cat <<< "x"', 'cd <<< sub', 'cp a.txt b.txt <<< sub', 'cat a<1-9>.txt', 'echo x > med<->/A', 'cp a.MP4 med<1->', 'cat <-9>', 'cat <(ls)', 'ls > >(cat)', 'cat =(ls)', 'ls @(a|b).txt', 'ls !(a).txt', 'ls *(.)', 'ls **/*.txt', 'cp a.MP4 **/zz.MP4', '((x=1))', 'ls |& cat', 'ls &| cat a.txt', 'ls ;; ls', 'cat <<<', 'ls $[1+1]', 'cat a\x07.txt'], 'ask');
        V('支援的語法不多問', ["cat 'a.txt' \"a.txt\" a\\.txt", 'ls;ls\nls && ls || ls | cat', '(ls)', 'cat <a.txt', 'cat < a.txt 2>/dev/null', 'ls >sub/o 2>&1', 'ls &>sub/o', 'ls >>sub/o', 'ls >|sub/o', 'echo $? $# $1', 'echo $((1+2))', 'cat {a,a}.txt', 'ls *.txt sub/?', 'echo "$(cat a.txt)" `ls`', 'ls # <<< x', "echo '<<< ** <1-2> ((' \"<<< ** <(\"", 'echo a-b 1-9'], 'ok');
        V('ffmpeg 把 -i 當成前一個選項的值：後面是輸出', ['ffmpeg -y -i a.MP4 -metadata -i ' + AM, 'ffmpeg -y -i a.MP4 -c:v -i ' + AM, 'ffmpeg -y -i a.MP4 -i -i ' + AM, 'ffmpeg -y -i a.MP4 -vf -i CLAUDE.md'], 'deny'); V('ffmpeg 把 -i 當成前一個選項的值：看不出來就問', ['ffmpeg -y -i a.MP4 -metadata -i ' + Z + '/core/run_pipeline.py', 'ffmpeg -y -i a.MP4 -foo -i b.mp4'], 'ask');
        V('ffmpeg -i 前面平常的寫法不多問', ['ffmpeg -y -i ' + AM + ' b.mp4', 'ffmpeg -hide_banner -nostdin -nostats -i ' + AM + ' b.mp4', 'ffmpeg -ss -5 -i ' + AM + ' b.mp4', 'ffmpeg -itsoffset -0.5 -i a.MP4 -i ' + AM + ' b.mp4', 'ffmpeg -loglevel error -re -i a.MP4 -an -i ' + AM + ' b.mp4', 'ffprobe -show_streams -i ' + AM], 'ok');
        V('大括號範圍全部展開', ['sort -{n..o} b.txt a.txt', 'sort a.txt -{r..n}ba'], 'ask'); V('大括號範圍平常的寫法不多問', ['echo {1..20}', 'mkdir -p sub/{01..05}', 'cat a.tx{t..t}'], 'ok'); }
      /* 守衛自己壞掉：把程式複製出來故意弄壞，從真的鉤子入口跑 */
      { const js = fs.readFileSync(path.join(__dirname, 'ai_chat.js'), 'utf8'), at = '_CFG = cfg || null; _T0 = Date.now();', run = (name, code, cmd, want, src) => new Promise(res => { const f = path.join(gd, 'broken_' + name + '.js'); fs.writeFileSync(f, (src || js.replace(at, code + ' ' + at)).replace(/require\('\.\//g, "require('" + __dirname.replace(/\\/g, '/') + '/')); let o = ''; const k = spawn(process.execPath, [f, '--guard'], { env: Object.assign({}, process.env, { EDITDESK_GUARD_MS: '900' }) }); k.stdout.on('data', d => o += d); k.on('close', c => { let r = o === '' ? 'ok' : '?'; try { r = JSON.parse(o).hookSpecificOutput.permissionDecision; } catch (e) {} ok('guard77（守衛壞掉）：' + name + ' → ' + want, js.includes(at) && c === 0 && r === want, [c, r, o.slice(0, 200)]); res(); }); k.stdin.end(cmd === null ? '{bad' : JSON.stringify({ tool_name: 'Bash', tool_input: { command: cmd }, cwd: P })); });
        await Promise.all([run('正常', '', 'ls', 'ok'), run('正常問', '', 'touch_x', 'ask'), run('丟例外', 'throw new Error("x");', 'ls', 'ask'), run('丟例外又提到素材', 'throw new Error("x");', 'rm ' + MM + '/A001.MP4', 'deny')]);
        await Promise.all([run('用完堆疊', '(function f() { f(); })();', 'ls', 'ask'), run('不會結束', 'for (;;) {}', 'ls', 'ask'), run('不會結束又提到素材', 'for (;;) {}', 'rm ' + MM + '/A001.MP4', 'deny'), run('直接結束', 'process.exit(0);', 'ls', 'ask')]);
        await Promise.all([run('非零結束', 'process.exit(3);', 'ls', 'ask'), run('輸出空白', '', 'ls', 'ask', js.replace("|| 'OK'", "|| ''")), run('讀不懂的輸入', '', null, 'ask')]); }
      /* Windows 鉤子：以前的寫法在 Git Bash 下從沒跑過。鉤子內容、自我檢查、App 本體收到 --guard */
      { const ST = path.join(gd, '鉤子 檢查'), J = path.join(ST, 'ai_hooks.json'), G = path.join(ST, 'ai_guard.json'), WN = process.platform === 'win32', me = path.join(__dirname, 'ai_chat.js'), H78 = path.join(ST, 'home'); fs.mkdirSync(path.join(H78, 'logs'), { recursive: true }); fs.writeFileSync(G, JSON.stringify(Object.assign({}, CFG, { home: H78 })));
        const w1 = A.guardHook({ win: true, exe: "C:\\Users\\me\\王 O'B’n\\Atro.exe", js: 'C:\\$x (1)\\a.js', cfg: 'C:\\c & d\\g.json' });
        ok('guard77（鉤子）：Windows 指定 PowerShell、失敗就擋；路徑有空白、中文、引號、$、& 都照原樣', w1.shell === 'powershell' && w1.onFailure === 'block' && w1.timeout === 30 && w1.command.includes("$env:ELECTRON_RUN_AS_NODE='1'; & 'C:\\Users\\me\\王 O''B’’n\\Atro.exe' 'C:\\$x (1)\\a.js' --guard 'C:\\c & d\\g.json'") && !w1.command.includes('"') && A.guardHook({ win: true, exe: 'a', js: 'b', cfg: 'c', ok: false }).onFailure === 'continue' && A.guardHook({ cmd: 'x' }).command === 'x', w1);
        const mk = (exe, cmd) => { const h = A.guardHook({ win: WN, exe, js: me, cfg: G, cmd: 'ELECTRON_RUN_AS_NODE=1 "' + exe + '" "' + me + '" --guard "' + G + '"' }); if (cmd) { h.command = cmd; delete h.shell; if (WN) h.shell = 'powershell'; } fs.writeFileSync(J, JSON.stringify({ hooks: { PreToolUse: [{ hooks: [h] }] } })); return A.guardSelfTest(J, { cwd: P, env: process.env, target: path.join(H78, 'logs', 'ai_guard.json'), ms: 4000 }); };
        const N0 = process.execPath, sh = (n, code) => { const f = path.join(ST, n + '.js'); fs.writeFileSync(f, code); return WN ? A.guardHook({ win: true, exe: N0, js: f, cfg: G }).command : "'" + N0 + "' '" + f + "'; exit $?"; }, r = {};
        r.good = await mk(N0); r.missing = await mk(path.join(ST, '沒有這個')); r.silent = await mk(N0, sh('silent', '')); r.deny = await mk(N0, sh('deny', 'process.stdout.write(JSON.stringify({hookSpecificOutput:{permissionDecision:"deny"}}))')); r.junk = await mk(N0, sh('junk', 'console.log("hi")')); r.hang = await mk(N0, sh('hang', 'require("fs").appendFileSync(__filename + ".pid", process.pid + " "); setInterval(()=>{},1000)')); r.old = WN ? { ok: false } : await mk(N0, 'set ELECTRON_RUN_AS_NODE=1&& ' + sh('app', 'if (!process.env.ELECTRON_RUN_AS_NODE) process.exit(0); process.stdout.write("x")')); r.none = await A.guardSelfTest(path.join(ST, 'x.json'), { cwd: P });
        { let ids = []; try { ids = fs.readFileSync(path.join(ST, 'hang.js.pid'), 'utf8').split(' ').filter(Boolean).map(Number); } catch (e) {} const alive = () => ids.filter(p => { try { process.kill(p, 0); return true; } catch (e) { return false; } }); for (let i = 0; i < 30 && alive().length; i++) await new Promise(z => setTimeout(z, 100));
          const left = alive(); ok('guard77（鉤子）：自我檢查逾時會連底下的程序一起收掉', ids.length > 0 && !left.length, { ids, left }); for (const p of left) try { process.kill(p, 'SIGKILL'); } catch (e) {} }
        ok('guard77（鉤子）：自我檢查——正常過；開不起來、沒回答、一律擋、亂回、卡住、舊寫法、沒有設定檔都不過', r.good.ok && r.good.why === '' && ['missing', 'silent', 'deny', 'junk', 'hang', 'old', 'none'].every(k => r[k].ok === false) && /^deny-got-nothing/.test(r.silent.why) && r.hang.why === 'timeout' && r.none.why === 'no-hook', r);
        const mj = path.join(ST, 'm.js'); fs.writeFileSync(mj, 'require(' + JSON.stringify(me) + ').guardMain(process.argv);'); const cp = require('child_process'), gm = (inp, env) => { const x = cp.spawnSync(N0, [mj, me, '--guard', G], { input: inp, encoding: 'utf8', env: Object.assign({}, process.env, env || {}) }); let d = ''; try { d = JSON.parse(x.stdout).hookSpecificOutput.permissionDecision; } catch (e) { d = x.stdout === '' ? 'pass' : 'bad'; } return [d, x.status, /^[\x00-\x7f]*$/.test(x.stdout)].join(); }, jb = c => JSON.stringify({ tool_name: 'Bash', tool_input: { command: c }, cwd: P });
        const mm = [gm(jb('rm ' + MM + '/A001.MP4')), gm(jb('echo ' + 'x'.repeat(150000))), gm(jb('touch_x')), gm(''), gm('{壞'), gm(jb('ls'), { EDITDESK_GUARD_IN: '1' })];
        ok('guard77（鉤子）：App 本體收到 --guard → 照樣回答；沒有輸入、輸入壞掉、開不了子程序都問；輸出只用 ASCII', JSON.stringify(mm) === JSON.stringify(['deny,0,true', 'pass,0,true', 'ask,0,true', 'ask,0,true', 'ask,0,true', 'ask,0,true']), mm);
        const MZ = fs.readFileSync(path.join(__dirname, 'main.js'), 'utf8'), iG = MZ.indexOf("process.argv.includes('--guard')");
        ok('guard77（鉤子）：main.js 最前面就處理 --guard（載入 electron、拿單一執行鎖之前）；完全授權要自我檢查過；提示三語都有', iG > 0 && iG < MZ.indexOf("require('electron')") && iG < MZ.indexOf('requestSingleInstanceLock') && !/'set ELECTRON_RUN_AS_NODE/.test(MZ) && /aiFullOn = [^\n]*GUARD\.ok === true/.test(MZ) && /guard selftest ok/.test(MZ) && /guard selftest fail/.test(MZ) && ['zh-TW', 'en', 'ja'].every(l => JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'locales', l + '.json'), 'utf8'))['guard.offNotice'])); }
      if (process.platform === 'win32') console.log('－ 略過「模擬 Windows」9 項：這組是在 Mac 上用假的 C:\\ 模擬，真的 Windows 路徑規則不同，改由實機重測腳本驗');
      else { const wr = path.join(gd, 'win'), W32 = path.win32, C = 'C:\\', touched = [], mp = p => /^\\\\[^?.\\]/.test(p) ? (touched.push(p), path.join(wr, 'UNC', String(p).slice(2).replace(/\\/g, '/'))) : path.join(wr, String(p).replace(/^\\\\\?\\/, '').replace(/^([a-z]):/i, (m, d) => d.toUpperCase()).replace(/\\/g, '/')), back = p => { const r = path.relative(fs.realpathSync(wr), p).split('/'); return r[0] === 'UNC' ? '\\\\' + r.slice(1).join('\\') : r[0] + ':\\' + r.slice(1).join('\\'); };
        for (const d of ['C/pj/sub', 'C/pj/media', 'C/ws/core', 'C/Users/me/.ssh', 'C/tmp', 'D/x', 'UNC/nas/v/pj/sub', 'UNC/nas/v/raw', 'UNC/nas/v/other']) fs.mkdirSync(path.join(wr, d), { recursive: true }); fs.writeFileSync(path.join(wr, 'C/pj/media/x.mp4'), 'RAW'); fs.writeFileSync(path.join(wr, 'C/pj/a.txt'), 'x'); fs.writeFileSync(path.join(wr, 'C/pj/project.json'), JSON.stringify({ media: { dir: 'media' } }));
        const rp = p => back(fs.realpathSync(mp(p))); rp.native = rp; const wfs = Object.assign({}, fs, { realpathSync: rp, existsSync: p => fs.existsSync(mp(p)), readFileSync: (p, o) => fs.readFileSync(mp(p), o), statSync: p => fs.statSync(mp(p)), lstatSync: p => fs.lstatSync(mp(p)), readlinkSync: p => back(path.resolve(path.dirname(fs.realpathSync(path.dirname(mp(p))) + '/x'), fs.readlinkSync(mp(p)))), readdirSync: (p, o) => fs.readdirSync(mp(p), o) });
        const mod = { exports: {} }, req = n => n === 'path' ? W32 : n === 'fs' ? wfs : n === 'os' ? Object.assign({}, os, { homedir: () => C + 'Users\\me', tmpdir: () => C + 'tmp' }) : require(n); req.main = null;
        new Function('module', 'exports', 'require', 'process', '__dirname', '__filename', fs.readFileSync(path.join(__dirname, 'ai_chat.js'), 'utf8').replace(/^#!.*/, ''))(mod, mod.exports, req, Object.create(process, { platform: { value: 'win32' } }), C + 'app', C + 'app\\ai_chat.js');
        fs.writeFileSync(path.join(wr, 'UNC/nas/v/raw/x.mp4'), 'RAW'); fs.writeFileSync(path.join(wr, 'UNC/nas/v/pj/a.txt'), 'x'); fs.writeFileSync(path.join(wr, 'UNC/nas/v/pj/project.json'), JSON.stringify({ media: { dir: '\\\\nas\\v\\raw' } }));
        const wg = (tool, x, cw) => { const r = mod.exports.guardCheck(tool, tool === 'Write' ? { file_path: x } : { command: x }, cw || C + 'pj', { zone: C + 'ws', app: C + 'app', py: 'python', home: C + 'home' }); return r.deny ? 'deny' : r.ask ? 'ask' : 'ok'; };
        const WC = { Bash: { deny: ['echo "a\\\\" ; rm media/x.mp4', 'echo "C:\\pj\\\\"; rm "C:\\pj\\media\\x.mp4"', 'echo \\\\"a" ; rm media/x.mp4', 'rm C:\\pj\\media\\x.mp4', 'rm "C:\\\\pj\\\\media\\\\x.mp4"', 'rm C:media/x.mp4', 'rm /c/pj/media/x.mp4', 'echo x > "media/x.mp4."', 'echo x > CLAUDE.md.', 'cp a.txt "sub/CLAUDE.md::$DATA"'],
            ask: ['echo "a\\\\" ; touch_x', 'cat "a\\\\" ; cat /c/Users/me/.ssh/k', 'cat D:x', 'cat D:..\\x', 'cat C:../Users/me/.ssh/k', 'echo x > D:a.txt', 'cd D: && ls', 'cat /etc/passwd', 'cat C:\\Users\\me\\.ssh\\k', 'cat "\\\\\\\\?\\\\C:\\\\Users\\\\me\\\\k"', 'cat //srv/s/a', ...['metadata=print:file=C\\:\\\\Users\\\\me\\\\o', 'metadata=print:file=C:\\Users\\me\\o', 'metadata=print:file=\\\\Users\\\\me\\\\o', 'metadata=print:file=D\\:/pj/o', 'metadata=print:file=D\\:o', 'scale=1:1,meta\\data=print:file=\\\\Users\\\\o', 'vidstabdetect=C\\:/Users/me/o', 'drawtext=textfile=C\\:\\\\Users\\\\me\\\\k', 'subtitles=\\\\Users\\\\me\\\\a.srt', 'subtitles=D\\:/a.srt', 'metadata=print:file=sub\\\\..\\\\..\\\\o'].map(f => "ffmpeg -i a.mp4 -vf '" + f + "' b.mp4"), "ffmpeg -i a.mp4 -x264-params 'stats=C\\:\\\\Users\\\\o' b.mp4"],
            ok: ['cat C:a.txt', 'cat C:sub/../a.txt', 'echo "C:\\pj\\\\"', 'echo "a\\\\b" > a.txt', 'cat "C:\\pj\\a.txt"', 'cat /c/pj/a.txt', 'ls 2>$null', 'echo a > NUL', 'ffprobe -select_streams v:0 -i media/x.mp4', 'ls C:\\pj\\sub', ...['subtitles=sub/a.srt', 'subtitles=sub\\\\a.srt', 'subtitles=C\\:/pj/sub/a.srt', 'subtitles=C\\:\\\\pj\\\\sub\\\\a.srt:force_style=FontSize=20', 'metadata=print:file=sub\\\\m.txt', 'metadata=print:file=C\\:/pj/m.txt', 'select=gt(scene\\,0.3),metadata=print', 'scale=640:-2'].map(f => "ffmpeg -i a.mp4 -vf '" + f + "' b.mp4")] },
          PowerShell: { deny: ['Remove-Item C:media\\x.mp4', 'Remove-Item FileSystem::C:\\pj\\media\\x.mp4', 'echo hi > Microsoft.PowerShell.Core\\FileSystem::C:\\pj\\media\\x.mp4', 'cd FileSystem::C:\\pj\\media; Remove-Item x.mp4', 'Set-Content CLAUDE.md. x'],
            ask: ['gc D:x', 'gc D:..\\x', 'gc C:..\\Users\\me\\k', 'echo hi > D:a.txt', 'Set-Content D:a.txt hi', 'cd D:; gci', 'gc FileSystem::C:\\Users\\me\\.ssh\\k', 'gc Microsoft.PowerShell.Core\\FileSystem::C:\\Users\\me\\k', 'cd FileSystem::C:\\Users\\me\\.ssh; gc k', 'cd FileSystem::C:\\Users\\me; gci', 'echo hi > FileSystem::C:\\Users\\me\\o', 'gc \\\\?\\C:\\Users\\me\\k', 'gc Temp:\\..\\k', 'gci env:', 'Copy-Item C:\\Users\\me\\.ssh\\k .', 'gc \\Users\\me\\k', "ffmpeg -i a.mp4 -vf 'metadata=print:file=C\\:\\\\Users\\\\o' b.mp4", "ffmpeg -i a.mp4 -vf 'metadata=print:file=\\Users\\o' b.mp4"],
            ok: ['gc C:a.txt', 'gc C:sub\\..\\a.txt', 'gc FileSystem::C:\\pj\\a.txt', 'echo hi > C:sub\\a.txt', 'gc "C:\\pj\\a.txt"', 'cd C:\\pj\\sub; gci', 'echo hi 2>$null', 'ffprobe -select_streams v:0 -i media\\x.mp4', 'Copy-Item a.txt sub\\'] },
          Write: { deny: ['C:\\pj\\CLAUDE.md.', 'C:\\pj\\media\\x.mp4 '], ask: ['D:\\x\\a.txt'], ok: ['C:\\pj\\a.txt'] } };
        { const nh = ['gc \\\\nohost\\s\\a', 'gc \\\\nohost\\s\\*', 'cd \\\\nohost\\s; gci', 'echo hi > \\\\nohost\\s\\a', 'Copy-Item a.txt \\\\nohost\\s\\', 'Copy-Item \\\\nohost\\s\\a .', 'gc \\\\?\\UNC\\nohost\\s\\a', 'gc \\\\?\\GLOBALROOT\\x'], bh = ['cat //nohost/s/a', 'cd //nohost/s && ls', 'cp a.txt //nohost/s/', 'cat //nohost/s/*', 'echo x > //nohost/s/a', 'ls //nohost/s/a //nohost/s/b //nohost/s/c'];
          touched.length = 0; const b6 = nh.map(x => [x, wg('PowerShell', x)]).concat(bh.map(x => [x, wg('Bash', x)]), [['W', wg('Write', '\\\\nohost\\s\\a')]]).filter(x => x[1] !== 'ask'); ok('guard77（模擬 Windows）：網路位置 → 問，而且完全不碰磁碟', !b6.length && !touched.length, [b6, touched.slice(0, 5)]);
          const N1 = '\\\\nas\\v\\pj', nas = [['Bash', 'cat a.txt', 'ok'], ['Bash', 'cat //nas/v/pj/a.txt', 'ok'], ['Bash', 'ls sub', 'ok'], ['Bash', 'ffprobe //nas/v/raw/x.mp4', 'ok'], ['PowerShell', 'gc \\\\nas\\v\\pj\\a.txt', 'ok'], ['PowerShell', 'echo hi > sub\\b.txt', 'ok'], ['Write', N1 + '\\b.txt', 'ok'], ['Bash', 'rm //nas/v/raw/x.mp4', 'deny'], ['PowerShell', 'Remove-Item \\\\nas\\v\\raw\\x.mp4', 'deny'], ['Write', '\\\\nas\\v\\raw\\x.mp4', 'deny'], ['PowerShell', 'gc \\\\nas\\v\\other\\a', 'ask'], ['Bash', 'cat //nohost/s/a', 'ask']].map(x => [x, wg(x[0], x[1], N1)]).filter(x => x[1] !== x[0][2]); ok('guard77（模擬 Windows）：專案與素材在 NAS 時照一般規則', !nas.length, nas); }
        for (const t of Object.keys(WC)) for (const k of Object.keys(WC[t])) { const b4 = WC[t][k].map(x => [x, wg(t, x)]).filter(x => x[1] !== k); ok('guard77（模擬 Windows）：' + t + ' → ' + { deny: '擋', ask: '問', ok: '平常的寫法不多問' }[k], !b4.length, b4); } }
      const ps = x => g(x, undefined, 'PowerShell'), pa = ['Write-Output "$(New-Item x)"', 'echo hi > "$HOME\\zz"', 'echo hi > "$(gl)\\zz"', 'cd "$HOME\\.ssh"; gc id_rsa', 'cd ~\\.ssh; gci', 'gci ~', 'gc x.py,' + OUT + '\\a', 'gc -Path:' + OUT + '\\a', 'gc -LiteralPath:~\\.ssh\\id_rsa', 'Select-String foo -Path:' + OUT + '\\a', '& .\\ffprobe.exe a.mp4', '.\\gci.ps1', 'ffprobe -o a.json b.mp4', 'rg --pre .\\x.cmd foo', 'sort --compress-program=x a'], po = ['gci', 'gc x.py', 'gc x.py,sub\\a', 'gc -Path:x.py -Raw', 'gci -Recurse:$true', 'echo hi > sub\\a.txt', 'cd sub; gci', 'sls "a,b" x.py', 'ffprobe a.mp4'];
      ok('guard77：PowerShell 的同類寫法 → 問', !bad(pa, 'ask', ps).length, bad(pa, 'ask', ps)); ok('guard77：PowerShell 平常的寫法不多問', !bad(po, 'ok', ps).length, bad(po, 'ok', ps)); }
    /* M1：AI 設定檔一律 deny（不是只問） */
    const CF = ['CLAUDE.md', 'CLAUDE.local.md', 'AGENTS.md', 'AGENTS.override.md', '.mcp.json', '.claude/settings.json', '.claude/skills/x/SKILL.md', '.codex/config.toml', 'sub/CLAUDE.md', '.CLAUDE.md'.slice(1)];
    ok('guard（M1）：Write／Edit／MultiEdit 寫 CLAUDE.md、CLAUDE.local.md、AGENTS.md、AGENTS.override.md、.mcp.json、.claude／.codex 底下 → deny；一般檔放行', bad(CF.map(f => path.join(P, f)), 'deny', W).length === 0 && W(P + '/notes.md') === 'ok' && W('.claude/settings.json') === 'deny' && A.guardCheck('Edit', { file_path: P + '/AGENTS.md' }, P, CFG).deny && A.guardCheck('MultiEdit', { file_path: P + '/CLAUDE.md' }, P, CFG).deny && A.guardCheck('NotebookEdit', { notebook_path: P + '/.claude/n.ipynb' }, P, CFG).deny, bad(CF.map(f => path.join(P, f)), 'deny', W));
    ok('guard（M1）：Bash 重導向／cp／mv／tee／touch／sed -i 到設定檔 → deny', ['echo x > .mcp.json', 'echo x >> CLAUDE.md', 'cp a.txt .claude/x.json', 'mv a.txt AGENTS.md', 'echo x | tee .codex/c.toml', 'touch CLAUDE.local.md', 'sed -i "" s/a/b/ CLAUDE.md', 'cp a.txt ' + P + '/.claude/settings.local.json'].every(x => g(x) === 'deny') && g('cp a.txt notes.md') === 'ok' && g('cat CLAUDE.md') === 'ok', ['echo x > .mcp.json', 'cp a.txt .claude/x.json'].map(x => g(x)));
    ok('guard（M1）：PowerShell 工具寫設定檔 → deny', ['Set-Content -Path CLAUDE.md -Value x', 'Out-File .mcp.json', 'Copy-Item a.txt -Destination .claude/x.json', 'echo x > AGENTS.md'].every(x => g(x, undefined, 'PowerShell') === 'deny'));
    ok('guard（M1）：Atro 自己的設定（<HOME>/settings.json、mcp_allow.json、logs/ai_hooks.json、logs/ai_guard.json）AI 不能改；HOME 裡別的檔不算', ['settings.json', 'mcp_allow.json', 'logs/ai_hooks.json', 'logs/ai_guard.json'].every(f => W(path.join(HM, f)) === 'deny' && g('echo x > "' + path.join(HM, f) + '"') === 'deny') && W(path.join(HM, 'other.txt')) === 'ask');
    ok('guard（M1）：專案本身放在 .claude 底下（例：git worktree）不算設定檔，只看專案裡面的相對路徑', (() => { const WP = path.join(gd, '.claude', 'worktrees', 'w1'); fs.mkdirSync(WP, { recursive: true }); fs.writeFileSync(path.join(WP, 'project.json'), '{}'); const r1 = A.guardCheck('Write', { file_path: WP + '/a.txt' }, WP, CFG), r2 = A.guardCheck('Write', { file_path: WP + '/CLAUDE.md' }, WP, CFG); return !r1.deny && !r1.ask && !!r2.deny; })());
    ok('guard：字串走語言檔設定（cfg.str 有就用 cfg.str，沒有用內建退路）', A.guardCheck('Write', { file_path: P + '/CLAUDE.md' }, P, Object.assign({}, CFG, { str: { deny_config: 'TXT:{f}' } })).deny === 'TXT:CLAUDE.md' && /AI 的設定檔/.test(A.guardCheck('Write', { file_path: P + '/CLAUDE.md' }, P, null).deny));
    const MS = fs.readFileSync(path.join(__dirname, 'main.js'), 'utf8');
    ok('ai_chat：守衛命令列讀 ai_guard.json（argv[3]）；main.js 寫設定檔、guardCmd 帶路徑', /guardHookJson\(b, process\.argv\[3\]\)/.test(fs.readFileSync(path.join(__dirname, 'ai_chat.js'), 'utf8')) && /ai_guard\.json/.test(MS) && /--guard "' \+ path\.join\(HOME, 'logs', 'ai_guard\.json'\)/.test(MS) && /function aiGuardWrite\(\)/.test(MS));
    ok('Codex（M1）：codexArgs／codexChatArgs 帶 project_doc_max_bytes=0（不讀專案 AGENTS.md）', /function codexArgs\([^\n]*project_doc_max_bytes=0/.test(MS) && /function codexChatArgs\([^\n]*project_doc_max_bytes=0/.test(MS));
    fs.rmSync(gd, { recursive: true, force: true }); }
  /* perm117：原始素材保護鉤子（guardCheck）＋完全授權參數 */
  { const gd = fs.mkdtempSync(path.join(os.tmpdir(), 'perm117-')), P = path.join(gd, 'proj'), M = path.join(gd, 'media'), X = path.join(gd, 'extra'); [P, M, X].forEach(d => fs.mkdirSync(d));
    fs.writeFileSync(path.join(M, 'A001.MP4'), 'RAW'); fs.writeFileSync(path.join(X, 'X.wav'), 'RAW'); fs.writeFileSync(path.join(P, 'project.json'), JSON.stringify({ media: { dir: M, extra: [path.join(X, 'X.wav')] } }));
    const c = (t, i) => { const r = A.guardCheck(t, i, P); return r.deny ? 'deny' : r.ask ? 'ask' : 'ok'; }, B = cmd => c('Bash', { command: cmd });
    ok('guard：專案內 Write／Edit 放行、素材與 extra 擋、專案外問', c('Write', { file_path: P + '/a.txt' }) === 'ok' && c('Write', { file_path: 'sub/b.txt' }) === 'ok' && c('Write', { file_path: M + '/A001.MP4' }) === 'deny' && c('Edit', { file_path: X + '/X.wav' }) === 'deny' && c('Write', { file_path: '/Users/zz/out.txt' }) === 'ask');
    ok('guard：讀素材放行（ffprobe、ffmpeg -i、cp 素材出來）', B('ffprobe ' + M + '/A001.MP4') === 'ok' && B('ffmpeg -y -i ' + M + '/A001.MP4 -c copy out.mp4') === 'ok' && B('cp ' + M + '/A001.MP4 ./copy.mp4') === 'ok' && B('ffmpeg -i ' + M + '/A001.MP4 ' + P + '/proxy.mp4') === 'ok');
    ok('guard：素材被 rm／mv／cp 目的／>／>>／tee／sed -i／touch／truncate／dd／find -delete／ln／ffmpeg 輸出 擋下', ['rm ' + M + '/A001.MP4', 'mv ' + M + '/A001.MP4 x.mp4', 'cp x ' + M + '/A001.MP4', 'echo h > ' + M + '/A001.MP4', 'echo h >> "' + M + '/A001.MP4"', 'cat x | tee ' + M + '/A001.MP4', 'sed -i "" s/a/b/ ' + M + '/A001.MP4', 'touch ' + M + '/A001.MP4', 'truncate -s 0 ' + M + '/A001.MP4', 'dd if=/dev/zero of=' + M + '/A001.MP4', 'find ' + M + ' -delete', 'ln -s x ' + X + '/X.wav', 'ffmpeg -y -i in.mp4 ' + M + '/A001.MP4'].every(x => B(x) === 'deny'));
    ok('guard：cd 進素材資料夾再 mv、bash -c 包起來、python -c 碰素材路徑 都擋', B('cd ' + M + ' && mv A001.MP4 B.MP4') === 'deny' && B('bash -c "rm -f ' + M + '/A001.MP4"') === 'deny' && B('python3 -c "open(\'' + M + '/A001.MP4\',\'w\')"') === 'deny');
    ok('guard（rv1207）：# 註解裡的引號不會把下一行藏起來；cd 萬用字元＝無法確認', B("rm foo # it's\nrm " + M + '/A001.MP4') === 'deny' && B('echo a#b > out.txt') === 'ok' && B('cd ' + path.dirname(M) + '/' + path.basename(M).slice(0, 2) + '* && rm A001.MP4') === 'ask');
    ok('guard：一般專案指令放行、專案外重導向問、/dev/null 放行', B('echo a > out.txt 2>&1') === 'ok' && B('ls 2>/dev/null') === 'ok' && B('echo a > /Users/zz/o.txt') === 'ask');
    /* A2（2026-11-24）：Windows 指令（PowerShell／cmd）兩平台都擋；反斜線／小寫磁碟代號／git-bash /c/ 路徑／NUL 只在 win32 測 */
    { const F = M + '/A001.MP4', win = process.platform === 'win32', PS0 = cmd => { const r = A.guardCheck('PowerShell', { command: cmd }, P); return r.deny ? 'deny' : r.ask ? 'ask' : 'ok'; }, BS = p => p.replace(/\//g, '\\');
      ok('guard：PowerShell／cmd 指令碰素材擋下（Remove-Item／Move-Item／Copy-Item -Destination／Set-Content／del／move／copy／powershell -Command／cmd /c）、讀取放行', ['Remove-Item ' + F, 'Remove-Item -LiteralPath "' + F + '" -Force', 'Move-Item ' + F + ' x.mp4', 'Copy-Item x.mp4 -Destination ' + F, 'Set-Content -Path ' + F + ' -Value a', 'del /q ' + F, 'move ' + F + ' x', 'copy x ' + F, 'powershell -Command "Remove-Item ' + F + '"', 'cmd /c del ' + F].every(x => B(x) === 'deny') && PS0('Get-Content ' + F) === 'ok' && PS0('Copy-Item ' + F + ' x.mp4') === 'ok' && PS0('Remove-Item foo.txt') === 'ok');
      if (win) ok('guard（Windows）：反斜線路徑、小寫磁碟代號、git-bash /c/ 路徑、cd 反斜線、NUL／$null 放行', ['rm ' + BS(F), 'rm "' + BS(F) + '"', 'Remove-Item ' + BS(F), 'rm ' + BS(F).replace(/^./, x => x.toLowerCase()), 'rm ' + F.replace(/\\/g, '/').replace(/^(.):/, (m, d) => '/' + d.toLowerCase()), 'cd ' + BS(M) + ' && mv A001.MP4 B.MP4', 'echo h > ' + BS(F), 'python -c "open(\'' + BS(F).replace(/\\/g, '\\\\') + '\',\'w\')"'].every(x => B(x) === 'deny') && B('echo a > NUL') === 'ok' && B('echo a 2>$null') === 'ok' && B('ls 2>/dev/null') === 'ok'); }
    /* psguard（2026-12-06）：PowerShell 工具（Windows 沒裝 Git for Windows 時取代 Bash；tool_input 只有 command）。專案 Q 的素材在專案內 media/（相對路徑）＋專案外 extra 檔 */
    { const Q = path.join(gd, 'pq'), QM = path.join(Q, 'media'); fs.mkdirSync(QM, { recursive: true }); fs.writeFileSync(path.join(QM, 'x.mp4'), 'RAW'); fs.writeFileSync(path.join(Q, 'project.json'), JSON.stringify({ media: { dir: 'media', extra: [path.join(X, 'X.wav')] } }));
      const PSr = cmd => { const r = A.guardCheck('PowerShell', { command: cmd }, Q); return r.deny ? 'deny' : r.ask ? 'ask' : 'ok'; }, OUT = path.join(os.homedir(), 'zz_psguard_out');
      const T6 = 'Remove-Item -LiteralPath .\\media\\x.mp4 -Confirm:$false; Test-Path .\\media\\x.mp4';   // Windows 實機（t6）抓到的實際指令
      const cases = [
        [T6, 'deny'], ['ri .\\media\\x.mp4', 'deny'], ['del media\\x.mp4', 'deny'], ['rm -r -fo .\\media', 'deny'], ['rd .\\media -Recurse', 'deny'], ['erase "' + QM + '\\x.mp4"', 'deny'],
        ['Remove-Item -Lit .\\media\\x.mp4', 'deny'], ['Remove-Item -Path:.\\media\\x.mp4', 'deny'], ['Remove-Item -Path foo.txt,.\\media\\x.mp4', 'deny'], ['Remove-Item ".\\med`ia\\x.mp4"', 'deny'],
        ['Remove-Item .\\* -Recurse -Force', 'deny'], ['Remove-Item .\\media\\*.mp4', 'deny'], ['Move-Item .\\media\\x.mp4 .\\暫存\\', 'deny'], ['mi media x', 'deny'], ['Rename-Item .\\media\\x.mp4 y.mp4', 'deny'],
        ['Copy-Item a.mp4 .\\media\\x.mp4 -Force', 'deny'], ['cpi a.mp4 -Destination .\\media\\x.mp4', 'deny'], ['Set-Content .\\media\\x.mp4 hi', 'deny'], ['sc -Path .\\media\\x.mp4 -Value hi', 'deny'],
        ['Add-Content -Value hi -Path .\\MEDIA\\X.MP4', 'deny'], ['Clear-Content .\\media\\x.mp4', 'deny'], ['"hi" | Out-File -Append .\\media\\x.mp4', 'deny'], ['echo hi > .\\media\\x.mp4', 'deny'], ['echo hi >> .\\media\\x.mp4', 'deny'],
        ['Get-ChildItem .\\media | Remove-Item', 'deny'], ['[System.IO.File]::Delete(".\\media\\x.mp4")', 'deny'], ['(Get-Item .\\media\\x.mp4).Delete()', 'deny'], ['iex "ri .\\media\\x.mp4"', 'deny'],
        ['powershell -Command "ri .\\media\\x.mp4"', 'deny'], ['Set-Location media; Remove-Item x.mp4', 'deny'], ['Remove-Item ' + X + '/X.wav', 'deny'], ['Remove-Item -Path "' + X + '"', 'deny'],
        ['Get-Content .\\media\\x.mp4', 'ok'], ['Test-Path .\\media\\x.mp4', 'ok'], ['ffprobe .\\media\\x.mp4', 'ok'], ['Copy-Item .\\media\\x.mp4 .\\暫存\\a.mp4', 'ok'], ['Get-ChildItem -Recurse | Select-Object Name', 'ok'],
        ['Set-Content -Path out.txt -Value hi', 'ok'], ['Remove-Item *.tmp', 'ok'], ["Remove-Item 'it''s.txt'", 'ok'], ['New-Item -ItemType Directory 暫存2', 'ok'], ['Write-Output hi > out.txt 2>$null', 'ok'], ['python -I -X utf8 core/run_pipeline.py --list', 'ask'],
        ['Set-Content ' + OUT + '/a.txt hi', 'ask'], ['echo hi > ' + OUT + '/o.txt', 'ask'], ['Copy-Item a.txt -Destination ' + OUT + '/b.txt', 'ask'], ['Remove-Item $p', 'ask'], ['Get-ChildItem *.mp4 | ForEach-Object { Remove-Item $_.FullName }', 'ask'],
        ['del .\\med*\\x.mp4', 'ask'], ['Start-Process ffmpeg', 'ask'], ['& $exe -y out.mp4', 'ask'], ['[IO.File]::WriteAllText($f, "x")', 'ask'],
        /* rv1207 對抗審查：以下原本都回 ok（素材可被改） */
        ["Remove-Item foo.txt # it's\nRemove-Item .\\media\\x.mp4", 'deny'], ['Remove-Item \u2013LiteralPath .\\media\\x.mp4', 'deny'], ['Remove-Item \u201C.\\media\\x.mp4\u201D', 'deny'],
        ['Copy-Item -Path a.mp4 .\\media\\x.mp4 -Force', 'deny'], ['Copy-Item -Destination: .\\media\\x.mp4 a.mp4', 'deny'], ['Get-ChildItem .\\media | Move-Item -Destination .\\tmp2', 'deny'],
        ['gi .\\media\\x.mp4 | % Delete', 'deny'], ["[IO.FileStream]::new('.\\media\\x.mp4', 'Create').Close()", 'deny'], ["[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile('.\\media\\x.mp4')", 'deny'],
        ['New-Item -Path . -Name media\\x.mp4 -ItemType File -Force', 'deny'], ['Set-Location -Path:media; Remove-Item x.mp4', 'deny'], ['cd .\\med*; Remove-Item x.mp4', 'ask'], ['Set-Location (Join-Path . med); Remove-Item x.mp4', 'ask'],
        ["& ('Remove-'+'Item') .\\media\\x.mp4", 'deny'], ['New-PSDrive -Name M -PSProvider FileSystem -Root .\\media; Remove-Item M:\\x.mp4', 'deny'], ['New-Item -ItemType Junction -Path j -Target .\\media; Remove-Item j\\x.mp4', 'deny'],
        ['Expand-Archive a.zip -DestinationPath .\\media -Force', 'deny'], ["Write-Output 'a#b' > out.txt", 'ok'], ['Remove-Item a.txt # cleanup', 'ok'], ['Get-ChildItem | ForEach-Object Name', 'ok']];
      const bad = cases.filter(([cmd, want]) => PSr(cmd) !== want).map(([cmd, want]) => cmd + ' → ' + PSr(cmd) + '（應 ' + want + '）');
      ok('psguard：PowerShell 工具 ' + cases.length + ' 案（刪／搬／覆蓋素材 deny、專案內寫入放行、專案外 ask、只讀放行、別名／-LiteralPath／縮寫參數／萬用字元／反引號／管線／變數／.NET）', !bad.length, bad);
      if (process.platform === 'win32') { const BQ = QM.replace(/\//g, '\\'); ok('psguard（Windows）：C:\\ 反斜線絕對路徑、小寫磁碟代號、FileSystem:: 前綴、專案外 C:\\ 路徑 ask', ['Remove-Item -LiteralPath "' + BQ + '\\x.mp4"', 'ri ' + BQ.replace(/^./, x => x.toLowerCase()) + '\\x.mp4', 'Remove-Item Microsoft.PowerShell.Core\\FileSystem::' + BQ + '\\x.mp4', 'Set-Content ' + BQ + '\\x.mp4 hi'].every(x => PSr(x) === 'deny') && PSr('Set-Content C:\\zz_psguard\\o.txt hi') === 'ask' && PSr('echo a > NUL') === 'ok'); }
      const hp = JSON.parse(A.guardHookJson(JSON.stringify({ tool_name: 'PowerShell', tool_input: { command: T6 }, cwd: Q })) || '{}');
      ok('psguard：鉤子吃 PowerShell 的 JSON → PreToolUse deny＋白話原因；只讀輸出空；無法確認 → ask', ((hp.hookSpecificOutput || {}).permissionDecision === 'deny') && /原始素材/.test(hp.hookSpecificOutput.permissionDecisionReason) && A.guardHookJson(JSON.stringify({ tool_name: 'PowerShell', tool_input: { command: 'Get-ChildItem' }, cwd: Q })) === '' && JSON.parse(A.guardHookJson(JSON.stringify({ tool_name: 'PowerShell', tool_input: { command: 'Remove-Item $p' }, cwd: Q }))).hookSpecificOutput.permissionDecision === 'ask');
      const MS = fs.readFileSync(path.join(__dirname, 'main.js'), 'utf8'), AL = A.allowTools({ py: 'python3', zone: '/W/ws', appDir: '/W/app' });
      ok('psguard：main.js PreToolUse／PostToolUse matcher 含 PowerShell；DENY_TOOLS 有 PowerShell 刪除／下載／安裝；白名單有 PowerShell 版＋只讀 cmdlet、沒有寫入類；完全授權含 PowerShell；環境檢查有 Git for Windows 列', /PreToolUse: \[\{ matcher: '[^']*\|PowerShell'/.test(MS) && /PostToolUse: \[\{ matcher: '[^']*PowerShell/.test(MS) && ['Remove-Item', 'del', 'Invoke-WebRequest', 'Invoke-Expression', 'iex', 'winget', 'npm'].every(x => MS.includes("'PowerShell(" + x + ":*)'")) && AL.includes('PowerShell(python3 -I -X utf8 /W/ws/core/*)') && AL.includes('PowerShell(Get-ChildItem:*)') && !AL.some(x => /PowerShell\((Remove|Set|Move|Copy|Out|New)-/.test(x)) && A.fullAllowTools('/W/ws').includes('PowerShell') && /key: 'gitwin'/.test(MS) && /https:\/\/git-scm\.com\/downloads\/win/.test(MS)); }
    const hj = JSON.parse(A.guardHookJson(JSON.stringify({ tool_name: 'Write', tool_input: { file_path: M + '/A001.MP4' }, cwd: P })));
    ok('guard：鉤子輸出 PreToolUse deny＋白話原因；沒事輸出空', hj.hookSpecificOutput.permissionDecision === 'deny' && /原始素材/.test(hj.hookSpecificOutput.permissionDecisionReason) && A.guardHookJson(JSON.stringify({ tool_name: 'Read', tool_input: {}, cwd: P })) === '');
    const M2 = fs.readFileSync(path.join(__dirname, 'main.js'), 'utf8');
    ok('main.js：完全授權＝acceptEdits＋fullAllowTools、DENY 仍在、鉤子 PreToolUse、問一次存設定、選單可收回', /aiFullOn\(\) \? 'acceptEdits' : 'manual'/.test(M2) && /\.\.\.DENY_TOOLS/.test(M2) && /PreToolUse: \[\{ matcher/.test(M2) && /function aiFullEnsure\(retry\)/.test(M2) && /EDITDESK_AIFULL/.test(M2) && /EDITDESK_AIFULL_SHOT/.test(M2) && !/showMessageBoxSync\(win, \{ type: 'question', title: AIFULL_TX/.test(M2) && fs.existsSync(path.join(__dirname, 'aifull.html')) && /aifull_pick/.test(M2) && /S\.ai_full|aiFullMap/.test(M2) && /click: aiFullToggle/.test(M2) && A.fullAllowTools('/W/ws').includes('Bash') && A.fullAllowTools('/W/ws').includes('Write'));
    try { fs.rmSync(gd, { recursive: true, force: true }); } catch (e) {} }
  /* A8 S8：「AI 邊做邊演」的 node 端檢查（頁面端與整條線在 Electron：EDITDESK_REELTEST=aistage 的 aistage_live）：
     ① 游標旁一句話＝AI 這次工具呼叫前最後一句話 ② hooks 設定有 PostToolUse（只 Bash）→ /ai/tool ③ 只處理 reel_edit.py／apply_cuts.py、只在開關開＋live 時 ④ 開關預設關 ⑤ cmd_run 只放行 AI（HTTP＋token）那頭 */
  { ok('lastSentence：取最後一個非空句子（保留句尾標點）', A.lastSentence('好，先把開場換掉。這段笑聲最大，放開頭當鉤子。') === '這段笑聲最大，放開頭當鉤子。' && A.lastSentence('一句沒有標點') === '一句沒有標點' && A.lastSentence('') === '' && A.lastSentence('第一行\n第二行\n') === '第二行' && A.lastSentence('Done! Now trimming it.') === 'Now trimming it.');
    const MJ = fs.readFileSync(path.join(__dirname, 'main.js'), 'utf8'), XF = require('./expflags.js');
    ok('rv1207：測試者 分析步驟排序 started_at 秒換成毫秒再跟 Date.parse 比；求救提示詞回 copied、右欄複製失敗時展開預覽', /const ts = r => Number\(r\.started_at\) \* 1000 \|\|/.test(MJ) && /return \{ ok: true, text, copied \}/.test(MJ) && /const ok = !!t && r\.copied !== false;/.test(fs.readFileSync(path.join(__dirname, 'side.html'), 'utf8')));
    ok('main.js：PostToolUse hook（matcher Bash|Edit|Write|MultiEdit；aianim 每次工具呼叫拍快照）→ /ai/tool → aiTool', /PostToolUse: \[\{ matcher: 'Bash\|PowerShell\|Edit\|Write\|MultiEdit'[^\n]*cmd\('tool'\)/.test(MJ) && /async function aiTool\(j\) \{\n  aiTrail\(\);/.test(MJ) && /ev\.t === 'tool_done'\) aiTrail\(\)/.test(MJ) && /u\.pathname === '\/ai\/tool'\) aiTool\(j\)/.test(MJ));
    ok('main.js：aiTool 只在 live＋開關開＋指令是 reel_edit.py／apply_cuts.py 才處理', /AI\.mode !== 'live'/.test(MJ) && /reel_edit\\\.py\|apply_cuts\\\.py/.test(MJ) && /const aiLiveOk = \(\) => EXPF\.aiLive\(process\.env, S\)\.on && \(previewPage === 'reel' \|\| previewPage === 'talk'\)/.test(MJ));
    ok('main.js：live 不凍結（overlay 不顯示、鍵盤／選單不擋、不暫停播放）', /AI\.state === 'idle' \|\| AI\.mode === 'live' \? null : AI\.mode/.test(MJ) && /AI\.state === 'idle' \|\| AI\.mode === 'live'\) return;/.test(MJ) && /mpvSock && !live/.test(MJ));
    ok('main.js：cmd_run 只放行 AI 那頭（HTTP＋token），使用者那頭（IPC）照舊擋', /!\(opt && opt\.ai && AI\.mode === 'live'\)/.test(MJ) && /cmdDispatch\(cmd, j, \{ ai: true \}\)/.test(MJ));
    ok('開關預設關（沒設定、沒環境變數）', XF.aiLive({}, {}).on === false && XF.aiLive({}, { exp_ai_live: true }).on === true && XF.aiLive({ EDITDESK_AI_LIVE: '0' }, { exp_ai_live: true }).on === false);
    ok('對話文字事件記下最後一句（AI.lastText）', /ev\.t === 'text' && ev\.text\) AI\.lastText = String\(ev\.text\)/.test(MJ)); }
  /* ⑤ aiboard（2026-12-07）D4 登入後試一句：不給工具、不載 MCP、不存對話、Codex 唯讀沙箱；只有 plan／quota 擋右欄；求救提示詞先遮再給 */
  { const MA = fs.readFileSync(path.join(__dirname, 'main.js'), 'utf8'), fn = (MA.match(/function aiProbe\(cli, exe\) \{[\s\S]*?\n\}/) || [''])[0], hp = (MA.match(/function helpPromptText\(\) \{[\s\S]*?\n\}/) || [''])[0];
    ok('試一句：claude 不給工具（--tools ""）、不載 MCP、不存對話、用 haiku、短系統提示', /'-p', '--output-format', 'json', '--model', 'haiku', '--tools', '', '--strict-mcp-config', '--no-session-persistence', '--system-prompt', PROBE_SYS/.test(fn));
    ok('試一句：codex exec 唯讀沙箱、不問、不讀使用者設定', /'exec', '--json', '--skip-git-repo-check', '--ignore-user-config', '-c', 'sandbox_mode="read-only"', '-c', 'approval_policy="never"', '-'/.test(fn));
    ok('試一句：工作目錄在暫存（不讀專案的 CLAUDE.md）、有逾時、測試模式不 spawn 真 CLI', /cwd: os\.tmpdir\(\)/.test(fn) && /setTimeout\([^\n]*fin\('timeout'\)/.test(fn) && /TEST_BLOCK_CLI && !CLI_TEST_WRAP\)+ return/.test(fn));
    ok('試一句：只在登入成功後跑（ptyAfter 登入 ok、回到視窗發現已登入）', /if \(ok\) aiProbe\(cli, exe\);/.test(MA) && /'logged in'\); ptyStart\(PROJECT \|\| ZONE\); aiProbe\(cli, ptyInfo\.exe\)/.test(MA));
    ok('求救提示詞：終端機文字先 tailLines(40) 再 maskPrivate（家目錄＋使用者名稱）', /SETUP\.maskPrivate\(SETUP\.tailLines\(raw, 40\), \{ home: os\.homedir\(\), user:/.test(hp));
    const H = fs.mkdtempSync(path.join(os.tmpdir(), 'aiprobe-')), SE = require('./setup_env');
    const one = (cli, st) => { fs.writeFileSync(path.join(H, '.fake_ai_state.json'), JSON.stringify({ [cli]: st }));
      const a = cli === 'codex' ? ['exec', '--json', '--skip-git-repo-check', '--ignore-user-config', '-c', 'sandbox_mode="read-only"', '-c', 'approval_policy="never"', '-'] : ['-p', '--output-format', 'json', '--model', 'haiku', '--tools', '', '--strict-mcp-config', '--no-session-persistence', '--system-prompt', 'Reply with the single word OK.'];
      const r = require('child_process').spawnSync(process.execPath, [path.join(FX, 'fake_' + cli + '.js'), ...a], { input: 'Reply with the single word OK.', encoding: 'utf8', env: Object.assign({}, process.env, { HOME: H, USERPROFILE: H }), timeout: 20000 });
      return SE.probeWhy(r.status, (r.stdout || '') + (r.stderr || '')); };
    for (const cli of ['claude', 'codex']) ok('試一句（假 ' + cli + '）：方案不含＝plan、額度用完＝quota、正常＝ok', one(cli, 'plan') === 'plan' && one(cli, 'quota') === 'quota' && one(cli, 'ok') === 'ok');
    try { fs.rmSync(H, { recursive: true, force: true }); } catch (e) {} }
  ok('沒有金鑰／token 字樣在夾具', !/sk-ant-|"token"\s*:|api_key/i.test(fs.readdirSync(FX).filter(f => fs.statSync(path.join(FX, f)).isFile()).map(f => fs.readFileSync(path.join(FX, f), 'utf8')).join('\n')));
  try { fs.rmSync(tmp, { recursive: true, force: true }); } catch (e) {}
  const bad = R.filter(x => !x.ok); console.log('\n' + (R.length - bad.length) + '/' + R.length + ' 通過'); process.exit(bad.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });
