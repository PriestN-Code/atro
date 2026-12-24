/* Atro MCP 端對端（真 Electron App＋真 MCP SDK client；Electron 名額用 eslot.sh；專案是空白專案複本、隔離 HOME、假 claude／codex、EDITDESK_MCPTEST 旗標）：
   連上→列工具→唯讀指令→需確認的指令（拒絕／允許）→徽章→內建 AI 鎖（雙向）→專案護欄→截圖／教學。用法：node tests/test_atromcp_e2e.js */
const fs = require('fs'), path = require('path'), os = require('os'), http = require('http'), { spawn, execFileSync, spawnSync } = require('child_process');
const { connect, txt } = require('./atromcp_client');
const ROOT = path.join(__dirname, '..'), MAIN = path.join(os.homedir(), 'Developer', 'wuling_select'), ESLOT = path.join(MAIN, '_build', 'eslot.sh'), WHO = 'atromcp-e2e';
const R = []; const ok = (n, c, x) => { R.push([n, !!c]); console.log((c ? 'PASS ' : 'FAIL ') + n + (c ? '' : '  ' + (x || ''))); };
const sleep = ms => new Promise(r => setTimeout(r, ms));
let app = null, slot = false, H = '';
function cleanup() { try { if (app) app.kill('SIGTERM'); } catch (e) {} if (slot) { try { execFileSync(ESLOT, ['put', WHO]); } catch (e) {} slot = false; } if (H) { try { fs.rmSync(H, { recursive: true, force: true }); } catch (e) {} } }
process.on('SIGINT', () => { cleanup(); process.exit(130); });
(async () => {
  const sdkOk = await connect({ EDITDESK_HOME: '/nonexistent', ATRO_MCP_LAUNCH: 'true' }).then(c => { if (c) c.close(); return !!c; });
  if (!sdkOk) { console.log('SKIP 找不到 @modelcontextprotocol/sdk'); return process.exit(0); }
  const src = path.join(MAIN, 'projects', '20261121_空白專案'); if (!fs.existsSync(src)) { console.log('SKIP 找不到空白專案複本來源 ' + src); return process.exit(0); }
  console.log('等 Electron 名額…'); execFileSync(ESLOT, ['get', WHO], { stdio: 'inherit', timeout: 3600000 }); slot = true;
  H = fs.mkdtempSync(path.join(os.tmpdir(), 'atromcp_e2e_')); const proj = path.join(H, 'proj'), bin = path.join(H, 'bin'); fs.mkdirSync(path.join(H, 'logs')); fs.mkdirSync(bin);
  fs.cpSync(src, proj, { recursive: true }); for (const n of ['claude', 'codex']) fs.writeFileSync(path.join(bin, n), '#!/bin/sh\nexit 0\n', { mode: 0o755 });
  const env = Object.assign({}, process.env, { HOME: H, CFFIXED_USER_HOME: H, EDITDESK_HOME: H, EDITDESK_ZONE: ROOT, EDITDESK_PROJECT: proj, EDITDESK_LAYOUT: 'talk', EDITDESK_MCPTEST: '1', EDITDESK_NOEXT: '1', EDITDESK_WIN: '1600x950', EDITDESK_MCP_CONFIRM: 'deny', PATH: bin + path.delimiter + process.env.PATH });
  app = spawn(path.join(ROOT, 'desktop', 'node_modules', '.bin', 'electron'), [path.join(ROOT, 'desktop')], { env, stdio: ['ignore', fs.openSync(path.join(H, 'run.out'), 'w'), 2] });
  const ready = path.join(H, 'logs', 'mcptest_ready.json'); const t0 = Date.now(); while (!fs.existsSync(ready) && Date.now() - t0 < 150000) await sleep(500);
  ok('app up with project', fs.existsSync(ready), fs.existsSync(path.join(H, 'run.out')) ? fs.readFileSync(path.join(H, 'run.out'), 'utf8').slice(-400) : '');
  if (!fs.existsSync(ready)) throw new Error('app not ready');
  await sleep(2500);
  const hook = fs.readFileSync(path.join(H, 'logs', 'ai_hooks.json'), 'utf8'), m = /127\.0\.0\.1:(\d+)\/ai\/\w+\?t=([0-9a-f]+)/.exec(hook);
  const probe = body => new Promise((res, rej) => { const d = Buffer.from(JSON.stringify(body || {})); const q = http.request({ host: '127.0.0.1', port: m[1], path: '/mcp/probe?t=' + m[2], method: 'POST', headers: { 'content-length': d.length } }, r => { let b = ''; r.on('data', x => b += x); r.on('end', () => res(JSON.parse(b))); }); q.on('error', rej); q.end(d); });
  const C = await connect({ EDITDESK_HOME: H, ATRO_MCP_LAUNCH: 'true' }), { client } = C; ok('real SDK client connected to real app (SDK ' + C.version + ')', true);
  const call = (name, args) => client.callTool({ name, arguments: args || {} });
  const st = txt(await call('atro_status')); ok('status: project open, ai idle, launched=false', st.ok && st.project && st.ai === 'idle' && st.launched === false && st.app === 'Atro', JSON.stringify(st));
  const rr = (await client.readResource({ uri: 'atro://memory/rules' })).contents[0].text; ok('real app: rules resource readable (read-only)', typeof rr === 'string' && /唯讀/.test(rr), rr.slice(0, 200));
  ok('real app: status hints to read rules, not free-edit on talk layout', /atro:\/\/memory\/rules/.test(st.hint) && st.free === false && !/自由剪輯/.test(st.hint), JSON.stringify(st));
  ok('real app: no memory write tool exposed', !(await client.listTools()).tools.some(t => /memory|rule/i.test(t.name)));
  const ls = txt(await call('atro_list_commands')); ok('list commands (>30) with risk', ls.ok && ls.count > 30 && ls.commands.every(c => c.risk) && ls.commands.find(c => c.id === 'track.delete').risk === 'danger', JSON.stringify(ls).slice(0, 200));
  const rd = txt(await call('atro_run_command', { id: 'state.get' })); ok('read-only command state.get runs in real app', rd.ok && rd.risk === 'read' && rd.result && typeof rd.result === 'object', JSON.stringify(rd).slice(0, 300));
  const bad = await call('atro_run_command', { id: 'no.such' }); ok('unknown command → error', bad.isError === true && !txt(bad).ok, JSON.stringify(txt(bad)));
  // 需確認：拒絕
  const dn = await call('atro_run_command', { id: 'track.delete', args: { track: 'V9' } }); const dnj = txt(dn); const p1 = await probe({});
  ok('danger command: user declines → denied, nothing run', dn.isError && dnj.code === 'denied' && dnj.risk === 'danger' && p1.last && p1.last.id === 'track.delete' && p1.last.allowed === false, JSON.stringify(dnj));
  // 允許＋延遲：期間量徽章、內建 AI 鎖
  await probe({ confirm: 'allow', delay: 2500 }); const pr = call('atro_run_command', { id: 'track.delete', args: { track: 'V9' } }); await sleep(900);
  const mid = await probe({ chat: 'hello' }); ok('badge visible while external AI works (editor page)', mid.ext && mid.badge.editor && mid.badge.editor.on && mid.badge.editor.text === '外部 AI 操作中' && mid.badge.editor.aria === 'status', JSON.stringify(mid.badge));
  if (process.env.ATRO_SHOT_OUT) { const s = await call('atro_screenshot'); const im = s.content.find(c => c.type === 'image'); if (im) fs.writeFileSync(process.env.ATRO_SHOT_OUT, Buffer.from(im.data, 'base64')); }   // 徽章實機截圖（人工看）
  ok('built-in AI chat blocked while external AI works', mid.chat && mid.chat.ok === false && /外部 AI/.test(mid.chat.error || ''), JSON.stringify(mid.chat));
  const al = await pr, alj = txt(al); ok('danger command: user allows → confirmed and executed (reaches the command)', alj.confirmed === true && alj.code !== 'denied' && alj.risk === 'danger', JSON.stringify(alj));
  await sleep(9500); const after = await probe({}); ok('badge and lock released after ~8s', !after.ext && after.badge.editor && !after.badge.editor.on, JSON.stringify(after));
  // 內建 AI 忙 → 外部被擋
  await probe({ ai: 'busy' }); const bz = await call('atro_run_command', { id: 'state.get' }); await probe({ ai: 'idle' }); ok('built-in AI busy → external command blocked (ai_busy)', bz.isError && txt(bz).code === 'ai_busy', JSON.stringify(txt(bz)));
  // 專案護欄
  const mm = await call('atro_run_command', { id: 'state.get', project: 'some_other_project' }); ok('project guard refuses another project', mm.isError && txt(mm).code === 'project_mismatch', JSON.stringify(txt(mm)));
  const mg = txt(await call('atro_run_command', { id: 'state.get', project: st.project })); ok('project guard accepts the open project by name', mg.ok, JSON.stringify(mg).slice(0, 200));
  // 其他工具
  const sh = await call('atro_screenshot'); const img = sh.content.find(c => c.type === 'image'); ok('screenshot returns real PNG', img && Buffer.from(img.data, 'base64').slice(1, 4).toString() === 'PNG' && img.data.length > 5000);
  const tu = txt(await call('atro_tutor')); ok('tutor returns project brief', tu.ok && tu.text, JSON.stringify(tu).slice(0, 200));
  const rs = await client.readResource({ uri: 'atro://commands' }); ok('commands resource served from live app', JSON.parse(rs.contents[0].text).count > 30);
  await C.close();
  // 沒有任何外部 AI 動作之外的副作用：專案檔沒被改壞
  ok('project.json still valid', !!JSON.parse(fs.readFileSync(path.join(proj, 'project.json'), 'utf8')));
})().catch(e => { console.error('CRASH', e); R.push(['crash', false]); }).finally(() => { cleanup(); const bad = R.filter(r => !r[1]); console.log('\n' + (R.length - bad.length) + '/' + R.length + ' passed'); process.exit(bad.length ? 1 : 0); });
