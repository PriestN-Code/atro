/* Atro MCP 伺服器測試（假 hook server＋真 MCP SDK client；不開真的 Atro）：
   連上→列工具／資源→讀指南→唯讀指令（state.get）→需確認的指令（track.delete：拒絕與允許）→專案護欄→App 沒開時自動啟動→App 回報錯誤時的訊息。 */
const fs = require('fs'), path = require('path'), os = require('os'), http = require('http'), assert = require('assert');
const POL = require('../desktop/mcp_policy'), { connect, txt } = require('./atromcp_client');
const R = []; const ok = (n, c, x) => { R.push([n, !!c]); console.log((c ? 'PASS ' : 'FAIL ') + n + (c ? '' : '  ' + (x || ''))); };
(async () => {
  // 政策
  ok('policy read', POL.classify('state.get') === 'read'); ok('policy danger', ['track.delete', 'bin.remove', 'clip.removeSource', 'flow.export'].every(i => POL.classify(i) === 'danger'));
  ok('policy appConfirm', ['flow.group', 'flow.runAll', 'flow.step', 'flow.continue'].every(i => POL.classify(i) === 'appConfirm')); ok('policy edit', POL.classify('clip.cut') === 'edit' && POL.classify('tl.seek') === 'edit');
  const H = fs.mkdtempSync(path.join(os.tmpdir(), 'atromcp_')); fs.mkdirSync(path.join(H, 'logs'));
  const TOK = 'abcdef0123456789', calls = []; let allow = false, up = true, free = false;
  const LIST = [{ id: 'state.get', group: 'state', label: '狀態', params: {}, enabled: true }, { id: 'track.delete', group: 'track', label: '刪軌', params: { track: { type: 'string', required: true } }, enabled: true }, { id: 'clip.cut', group: 'clip', label: '剪', params: {}, enabled: true }];
  const srv = http.createServer((q, s) => { let b = ''; q.on('data', d => b += d); q.on('end', () => {
    const u = new URL(q.url, 'http://x'), j = b ? JSON.parse(b) : {}, send = o => { s.writeHead(200, { 'content-type': 'application/json' }); s.end(JSON.stringify(o)); };
    if (u.searchParams.get('t') !== TOK) { s.writeHead(403); return s.end('{"ok":false}'); } calls.push([u.pathname, j]);
    if (u.pathname === '/mcp/ping') return send({ ok: true, app: 'Atro', project: 'demo', layout: free ? 'reel' : 'talk', freeEdit: free, ai: 'idle', ext: false });
    if (u.pathname === '/cmd/list') return send({ ok: true, list: LIST });
    if (u.pathname === '/cmd/shot') { fs.writeFileSync(j.path, Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==', 'base64')); return send({ ok: true, path: j.path, page: 'editor' }); }
    if (u.pathname === '/mcp/run') { if (j.project && j.project !== 'demo') return send({ ok: false, code: 'project_mismatch', error: '專案不符' }); if (j.id === 'track.delete') return send(allow ? { ok: true, result: { deleted: j.args.track }, confirmed: true } : { ok: false, code: 'denied', error: '使用者拒絕' }); return send({ ok: true, result: { id: j.id, echo: j.args } }); }
    send({ ok: false, error: 'no' }); }); });
  await new Promise(r => srv.listen(0, '127.0.0.1', r)); const port = srv.address().port;
  const writeHook = () => fs.writeFileSync(path.join(H, 'logs', 'ai_hooks.json'), JSON.stringify({ hooks: { x: [{ hooks: [{ command: 'curl http://127.0.0.1:' + port + '/ai/start?t=' + TOK }] }] } }));
  writeHook();
  const env = { EDITDESK_HOME: H, ATRO_MCP_LAUNCH: 'true' };   // 啟動指令固定成 true：絕不開真的 Atro
  const C = await connect(env);
  if (!C) { console.log('SKIP 找不到 @modelcontextprotocol/sdk（設 ATRO_MCP_SDK）'); process.exit(0); }
  ok('real SDK client connected (v' + C.version + ')', true);
  const { client } = C, info = client.getServerVersion(); ok('server info', info && info.name === 'atro', JSON.stringify(info));
  const tools = (await client.listTools()).tools, names = tools.map(t => t.name).sort();
  ok('tools listed', ['atro_list_commands', 'atro_point', 'atro_run_command', 'atro_screenshot', 'atro_status', 'atro_tutor'].every(n => names.includes(n)), names.join());
  ok('tools have schema+annotations', tools.every(t => t.inputSchema && t.inputSchema.type === 'object' && t.annotations));
  const res = (await client.listResources()).resources.map(r => r.uri); ok('resources listed', ['atro://guide/operation', 'atro://guide/tutor-cards', 'atro://commands'].every(u => res.includes(u)), res.join());
  const g = await client.readResource({ uri: 'atro://guide/operation' }); ok('guide readable, {app} replaced', g.contents[0].text.length > 1000 && !/\{app\}/.test(g.contents[0].text) && /Atro/.test(g.contents[0].text));
  const tc = await client.readResource({ uri: 'atro://guide/tutor-cards' }); ok('tutor cards readable', tc.contents[0].text.length > 500);
  const st = txt(await client.callTool({ name: 'atro_status', arguments: {} })); ok('status connects to running app', st.ok && st.project === 'demo' && st.launched === false, JSON.stringify(st));
  // N6：唯讀規則資源；N7：自由剪輯版面先說明
  ok('rules resource listed, no write tool', res.includes('atro://memory/rules') && !names.some(n => /memory|rule/i.test(n)), names.join());
  const rl0 = (await client.readResource({ uri: 'atro://memory/rules' })).contents[0].text; ok('rules resource: empty state says no rules + read-only', /還沒有任何規則/.test(rl0) && /唯讀/.test(rl0), rl0);
  const MEM = require('../desktop/memory'), ms = MEM.store(path.join(H, 'memory')); ms.run({ op: 'add', text: '開頭先放最有力的一句', scope: 'all', topic: 'hook', src: 'said' }); ms.run({ op: 'add', text: '短片字幕每行不超過十字', scope: 'reel', topic: 'caption', src: 'said' }); ms.run({ op: 'add', text: '訪談保留自然停頓', scope: 'talk', topic: 'pace', src: 'said' });
  const rl1 = (await client.readResource({ uri: 'atro://memory/rules' })).contents[0].text; ok('rules resource: layout talk shows all+talk, hides reel', /開頭先放最有力/.test(rl1) && /訪談保留/.test(rl1) && !/短片字幕/.test(rl1) && /（2 條）/.test(rl1), rl1);
  ok('status hints to read rules first', /atro:\/\/memory\/rules/.test(txt(await client.callTool({ name: 'atro_status', arguments: {} })).hint));
  ms.run({ op: 'setOn', on: false }); const rl2 = (await client.readResource({ uri: 'atro://memory/rules' })).contents[0].text; ok('rules resource: master switch off → not applied', /總開關關了/.test(rl2) && !/開頭先放/.test(rl2), rl2); ms.run({ op: 'setOn', on: true });
  free = true; const rl3 = (await client.readResource({ uri: 'atro://memory/rules' })).contents[0].text; ok('rules resource: free-edit layout (reel) shows reel rule', /短片字幕/.test(rl3) && !/訪談保留/.test(rl3), rl3);
  const sf = txt(await client.callTool({ name: 'atro_status', arguments: {} })); ok('free-edit status explains view-only before any command', sf.ok && sf.free === true && /影片剪輯/.test(sf.hint) && /不能下剪輯指令/.test(sf.hint) && /atro:\/\/memory\/rules/.test(sf.hint), JSON.stringify(sf)); free = false;
  const ls = txt(await client.callTool({ name: 'atro_list_commands', arguments: {} })); ok('list commands with risk', ls.ok && ls.count === 3 && ls.commands.find(c => c.id === 'track.delete').risk === 'danger' && ls.commands.find(c => c.id === 'state.get').risk === 'read', JSON.stringify(ls).slice(0, 300));
  const lg = txt(await client.callTool({ name: 'atro_list_commands', arguments: { group: 'clip' } })); ok('list filter by group', lg.count === 1);
  const rd = txt(await client.callTool({ name: 'atro_run_command', arguments: { id: 'state.get' } })); ok('read-only command runs', rd.ok && rd.result.id === 'state.get', JSON.stringify(rd));
  const dn = await client.callTool({ name: 'atro_run_command', arguments: { id: 'track.delete', args: { track: 'V2' } } }); ok('danger command denied → isError + code=denied', dn.isError === true && txt(dn).code === 'denied', JSON.stringify(txt(dn)));
  allow = true; const al = txt(await client.callTool({ name: 'atro_run_command', arguments: { id: 'track.delete', args: { track: 'V2' } } })); ok('danger command allowed after user confirms', al.ok && al.confirmed && al.result.deleted === 'V2', JSON.stringify(al));
  const pm = await client.callTool({ name: 'atro_run_command', arguments: { id: 'clip.cut', project: 'other' } }); ok('project guard refuses other project', pm.isError && txt(pm).code === 'project_mismatch');
  const nb = await client.callTool({ name: 'atro_run_command', arguments: {} }); ok('missing id → bad_args', nb.isError && txt(nb).code === 'bad_args');
  const sh = await client.callTool({ name: 'atro_screenshot', arguments: {} }); ok('screenshot returns image', sh.content.some(c => c.type === 'image' && c.data.length > 20));
  const uk = await client.callTool({ name: 'nope', arguments: {} }).then(() => 'noerr', e => String(e.message)); ok('unknown tool errors', /沒有這個工具|nope/.test(uk), uk);
  ok('requests carry token to local server only', calls.length > 5 && calls.every(c => typeof c[0] === 'string'));
  await C.close();
  // App 沒開（hook 檔不存在、啟動指令什麼都不做）→ 明確錯誤；啟動指令寫出 hook 檔＋伺服器恢復 → 自動連上
  fs.unlinkSync(path.join(H, 'logs', 'ai_hooks.json'));
  const L = path.join(H, 'launch.sh'); fs.writeFileSync(L, '#!/bin/sh\nsleep 1\nprintf \'%s\' \'{"hooks":{"x":[{"hooks":[{"command":"curl http://127.0.0.1:' + port + '/ai/start?t=' + TOK + '"}]}]}}\' > "' + path.join(H, 'logs', 'ai_hooks.json') + '"\n', { mode: 0o755 });
  const C2 = await connect({ EDITDESK_HOME: H, ATRO_MCP_LAUNCH: L }); const s2 = txt(await C2.client.callTool({ name: 'atro_status', arguments: {} })); ok('app not running → launched then connected', s2.ok && s2.launched === true, JSON.stringify(s2)); await C2.close();
  fs.unlinkSync(path.join(H, 'logs', 'ai_hooks.json')); const C3 = await connect({ EDITDESK_HOME: H, ATRO_MCP_LAUNCH: 'true', ATRO_WAIT_MS: '1500' });
  const s3 = await C3.client.callTool({ name: 'atro_status', arguments: {} }); ok('app cannot start → no_app message', s3.isError && txt(s3).code === 'no_app', JSON.stringify(txt(s3))); await C3.close();
  srv.close(); fs.rmSync(H, { recursive: true, force: true });
  const bad = R.filter(r => !r[1]); console.log('\n' + (R.length - bad.length) + '/' + R.length + ' passed'); process.exit(bad.length ? 1 : 0);
})().catch(e => { console.error('CRASH', e); process.exit(1); });
