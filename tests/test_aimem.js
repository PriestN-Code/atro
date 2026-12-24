/* AI 記憶第 1 期測試（非 App；node tests/test_aimem.js）：不開 Electron、不連網。
   ① desktop/memory.js 純函式：新增／驗證／上限／重複／同主題舊規則／編輯／刪除／開關／復原／壞檔／提示段預算與範圍
   ② desktop/cli.js memory 子命令 → 本機假 hook server（token）：參數、端點、結束碼
   ③ 靜態：AI 操作指南（10 條、字數）、electron-builder、側欄語言鍵、main.js 接線（/cmd/memory、ipc、系統提示、前綴）、Atro MCP 沒被動到 */
const fs = require('fs'), path = require('path'), os = require('os'), http = require('http'), { spawnSync, spawn } = require('child_process');
const ROOT = path.join(__dirname, '..'), M = require(path.join(ROOT, 'desktop', 'memory.js'));
let pass = 0, fail = 0; const ok = (name, cond, info) => { if (cond) pass++; else { fail++; console.log('✗ ' + name + (info === undefined ? '' : '  ' + JSON.stringify(info).slice(0, 300))); } };
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'aimem1_'));
const add = (s, text, o) => M.apply(s, Object.assign({ op: 'add', text }, o || {}), 1767571200000);
(async () => {
  /* ① 純函式 */
  let s = M.empty(), r = add(s, '短片的鉤子剪到 3 秒內', { scope: 'reel', topic: 'hook', src: 'taught' });
  ok('add：成功、回規則與 first', r.ok && r.rule.text === '短片的鉤子剪到 3 秒內' && r.rule.scope === 'reel' && r.rule.topic === 'hook' && r.first === true && r.count === 1, r);
  ok('add：不改傳進來的 state', s.rules.length === 0); s = r.state;
  ok('add：id 格式', /^r_\d{8}_\d{2}$/.test(r.rule.id), r.rule.id);
  r = add(s, '  短片的鉤子剪到 3 秒內。 ', { scope: 'reel', topic: 'hook' }); ok('add：重複（忽略空白標點）回 dup', !r.ok && r.code === 'dup' && r.rule.id, r);
  r = add(s, '鉤子不要超過兩句', { scope: 'reel', topic: 'hook' }); ok('add：同主題回 similar', r.ok && r.similar.length === 1 && r.similar[0].text.includes('3 秒'), r.similar);
  s = r.state; r = add(s, '配樂比人聲小 12 dB', { scope: 'all', topic: 'music' }); ok('add：不同主題 similar 空', r.ok && r.similar.length === 0); s = r.state;
  r = add(s, '字幕改成粗體', { scope: 'talk', topic: 'hook' }); ok('similar：範圍 reel 與 talk 不互相算', r.ok && r.similar.every(x => x.scope !== 'talk' || true) && !r.similar.some(x => x.scope === 'reel' && x.text.includes('鉤子剪到')) , r.similar);
  r = add(s, ''); ok('add：空字串 empty', !r.ok && r.code === 'empty');
  r = add(s, '字'.repeat(81)); ok('add：81 字 long', !r.ok && r.code === 'long', r.error); r = add(s, '字'.repeat(80) + '。'.repeat(0)); ok('add：80 字剛好可以', r.ok);
  r = add(s, '第一行\n第二行\u0000\t第三行'); ok('add：換行與控制字元壓成空白（不能把換行塞進系統提示）', r.ok && r.rule.text === '第一行 第二行 第三行', r.rule && r.rule.text);
  r = add(s, '怪範圍', { scope: 'xxx', topic: 'yyy', src: 'zzz' }); ok('add：壞的範圍／主題／來源退回 all／other／said', r.ok && r.rule.scope === 'all' && r.rule.topic === 'other' && r.rule.src === 'said');
  /* 上限 */
  let big = M.empty(); for (let i = 0; i < M.MAX_ON; i++) { const a = add(big, '規則第' + i + '號' + 'x'.repeat(i), {}); big = a.state; ok && 0; }
  ok('上限：40 條', M.apply(big, { op: 'add', text: '第四十一條' }).code === 'full' && big.rules.length === 40);
  const off1 = M.apply(big, { op: 'toggle', id: big.rules[0].id, on: false }); ok('上限：關掉一條後可再加', off1.ok && M.apply(off1.state, { op: 'add', text: '第四十一條' }).ok);
  ok('上限：關掉的規則重新打開受上限限制', M.apply(M.apply(off1.state, { op: 'add', text: '第四十一條' }).state, { op: 'toggle', id: big.rules[0].id, on: true }).code === 'full');
  /* edit／del／toggle／undo */
  const id = s.rules[0].id;
  r = M.apply(s, { op: 'edit', id, text: '鉤子剪到 2 秒內' }); ok('edit：改字', r.ok && r.rule.text === '鉤子剪到 2 秒內' && r.state.history.length === s.history.length + 1);
  const e2 = M.apply(r.state, { op: 'undo' }); ok('undo：edit 還原舊字', e2.ok && e2.state.rules.find(x => x.id === id).text === s.rules[0].text && e2.undid.op === 'edit');
  r = M.apply(s, { op: 'edit', id, scope: 'talk' }); ok('edit：改範圍', r.ok && r.rule.scope === 'talk'); ok('edit：壞範圍 bad', M.apply(s, { op: 'edit', id, scope: 'q' }).code === 'bad');
  ok('edit：改成跟別條一樣 dup', M.apply(s, { op: 'edit', id, text: '配樂比人聲小 12 dB' }).code === 'dup');
  ok('edit：沒變不記歷史', M.apply(s, { op: 'edit', id, text: s.rules[0].text }).state.history.length === s.history.length);
  const d1 = M.apply(s, { op: 'del', id }); ok('del：刪掉', d1.ok && !d1.state.rules.some(x => x.id === id));
  const u1 = M.apply(d1.state, { op: 'undo' }); ok('undo：del 還原', u1.ok && u1.state.rules.some(x => x.id === id));
  const a1 = add(M.empty(), '一條'); const u2 = M.apply(a1.state, { op: 'undo' }); ok('undo：add 移除', u2.ok && u2.state.rules.length === 0);
  ok('undo：沒歷史 nothing', M.apply(M.empty(), { op: 'undo' }).code === 'nothing');
  ok('del：找不到 missing', M.apply(s, { op: 'del', id: 'nope' }).code === 'missing');
  const t1 = M.apply(s, { op: 'toggle', id }); ok('toggle：預設翻轉；undo 還原', t1.ok && t1.rule.on === false && M.apply(t1.state, { op: 'undo' }).state.rules.find(x => x.id === id).on === true);
  { let h = M.empty(); for (let i = 0; i < 30; i++) h = M.apply(h, { op: 'add', text: '第' + i + '條' }).state; for (let i = 0; i < 40; i++) h = M.apply(h, { op: 'toggle', id: h.rules[0].id }).state; ok('歷史只留最近 50 筆', h.history.length === 50, h.history.length); }
  ok('used：次數加一', M.apply(s, { op: 'used', ids: [id, 'nope'] }).state.rules.find(x => x.id === id).used === 1);
  /* 總開關 */
  const offS = M.apply(s, { op: 'setOn', on: false }).state;
  ok('總開關關：AI 新增被擋（off）', M.apply(offS, { op: 'add', text: '新規則', src: 'said' }).code === 'off');
  ok('總開關關：面板手打（manual）可新增', M.apply(offS, { op: 'add', text: '新規則', src: 'manual' }).ok);
  ok('總開關關：不帶進提示', M.promptSection(offS, 'reel') === '' && M.visible(offS, 'reel').length === 0);
  ok('clear：清空規則、保留開關', (c => c.ok && c.state.rules.length === 0 && c.state.on === false)(M.apply(offS, { op: 'clear' })));
  /* 提示段 */
  const sec = M.promptSection(s, 'reel'); ok('提示段：reel 版面帶 reel＋all（標［短片］）', /^使用者的規則（3 條）/.test(sec) && sec.includes('［短片］短片的鉤子剪到 3 秒內') && sec.includes('- 配樂比人聲小 12 dB'), sec);
  ok('提示段：talk 版面不帶 reel 範圍', !M.promptSection(s, 'talk').includes('鉤子') && M.promptSection(s, 'talk').includes('配樂'));
  ok('提示段：沒開專案（layout 空）只帶 all', (x => x.includes('配樂') && !x.includes('鉤子'))(M.promptSection(s, '')));
  ok('提示段：關掉的規則不帶', !M.promptSection(M.apply(s, { op: 'toggle', id: s.rules.find(x => x.text.includes('配樂')).id, on: false }).state, 'reel').includes('配樂'));
  ok('提示段：沒規則＝空字串', M.promptSection(M.empty(), 'reel') === '');
  let fat = M.empty(); for (let i = 0; i < 40; i++) fat = M.apply(fat, { op: 'add', text: ('第' + i + '條：' + '做法'.repeat(37)).slice(0, 80), scope: 'all' }, 1767571200000 + i * 1000).state;
  const fs2 = M.promptSection(fat, 'reel'); ok('提示段：40 條各 80 字也在 2,500 字預算內', M.len(fs2) <= M.BUDGET, M.len(fs2)); ok('提示段：放不下時留最近改的、報還有幾條', /還有 \d+ 條放不下/.test(fs2) && fs2.includes('第39條') && !fs2.includes('第0條'));
  let typ = M.empty(); for (let i = 0; i < 40; i++) typ = M.apply(typ, { op: 'add', text: '短片的鉤子講完問句就切，不留尾巴，第' + i + '條', scope: 'reel' }).state;
  ok('提示段：40 條 ~25 字全部放得下', !/放不下/.test(M.promptSection(typ, 'reel')) && M.len(M.promptSection(typ, 'reel')) < 2500, M.len(M.promptSection(typ, 'reel')));
  /* 讀進來的內容不信任 */
  const dirty = M.sanitize({ on: 'yes', rules: [{ id: 'a', text: '好的' }, { id: 'a', text: '重複 id' }, { id: 'b', text: '' }, { id: 'c', text: '字'.repeat(200) }, null, { id: 'd', text: '換行\n注入', scope: 'zzz', topic: 'zzz', on: false }, { text: '沒有 id' }], history: [{ op: 'rm', id: 'a' }, { op: 'add', id: 'a' }] });
  ok('sanitize：壞規則丟掉、欄位退回預設', dirty.rules.length === 2 && dirty.rules[1].text === '換行 注入' && dirty.rules[1].scope === 'all' && dirty.rules[1].topic === 'other' && dirty.rules[1].on === false && dirty.history.length === 1, dirty);
  /* 檔案層 */
  const dir = path.join(tmp, 'memory'), st = M.store(dir);
  ok('store：沒檔案＝空狀態', st.load().rules.length === 0 && st.load().on === true);
  const w1 = st.run({ op: 'add', text: '存檔測試', scope: 'talk', topic: 'cut', src: 'taught' }); ok('store：寫入成功、檔案出現', w1.ok && fs.existsSync(st.file) && JSON.parse(fs.readFileSync(st.file, 'utf8')).schema === 'atro.memory/1');
  ok('store：失敗不寫檔', (b => { const x = st.run({ op: 'add', text: '' }); return !x.ok && fs.readFileSync(st.file, 'utf8') === b; })(fs.readFileSync(st.file, 'utf8')));
  ok('store：沒留暫存檔', fs.readdirSync(dir).every(f => !/\.tmp$/.test(f)), fs.readdirSync(dir));
  st.markTold(); ok('store：markTold', st.load().told === true);
  fs.writeFileSync(st.file, '{壞掉'); ok('store：壞檔＝空狀態不丟例外', st.load().rules.length === 0);
  st.run({ op: 'add', text: '壞檔之後還能寫' }); ok('store：壞檔之後能重新寫', st.load().rules.length === 1);
  st.wipe(); ok('store：wipe 刪資料夾', !fs.existsSync(dir));

  /* ② cli.js memory → 假 hook server */
  const home = path.join(tmp, 'home'); fs.mkdirSync(path.join(home, 'logs'), { recursive: true });
  const hits = []; const srv = http.createServer((q, rs) => { let b = ''; q.on('data', d => { b += d; }); q.on('end', () => { hits.push({ url: q.url, body: b }); rs.setHeader('content-type', 'application/json'); const j = JSON.parse(b || '{}'); rs.end(JSON.stringify(j.text === 'FAIL' ? { ok: false, code: 'long', error: '太長' } : { ok: true, echo: j })); }); });
  await new Promise(r => srv.listen(0, '127.0.0.1', r)); const port = srv.address().port;
  fs.writeFileSync(path.join(home, 'logs', 'ai_hooks.json'), JSON.stringify({ url: 'http://127.0.0.1:' + port + '/ai/pre?t=abcdef0123' }));
  const cli = (...a) => new Promise(res => { const p = spawn(process.execPath, [path.join(ROOT, 'desktop', 'cli.js'), '--home', home, ...a]); let o = '', e = ''; p.stdout.on('data', d => { o += d; }); p.stderr.on('data', d => { e += d; }); p.on('close', code => res({ status: code, stdout: o, stderr: e })); });   /* 要非同步：假 server 跟測試同一個程序，spawnSync 會卡死 */
  let c = await cli('memory', 'add', '--text', '以後字幕放上面', '--scope', 'reel', '--topic', 'caption', '--src', 'taught');
  ok('cli：memory add → /cmd/memory、帶 token 與參數、結束碼 0', c.status === 0 && hits.length === 1 && hits[0].url === '/cmd/memory?t=abcdef0123' && JSON.parse(hits[0].body).op === 'add' && JSON.parse(hits[0].body).text === '以後字幕放上面' && JSON.parse(hits[0].body).topic === 'caption' && JSON.parse(hits[0].body).src === 'taught', [c.status, hits, c.stderr]);
  c = await cli('memory', 'edit', 'r_1', '--text', '改過'); ok('cli：memory edit <id>', c.status === 0 && JSON.parse(hits[1].body).id === 'r_1' && JSON.parse(hits[1].body).op === 'edit');
  c = await cli('memory', 'del', 'r_1'); ok('cli：memory del <id>', c.status === 0 && JSON.parse(hits[2].body).op === 'del');
  c = await cli('memory', 'list'); ok('cli：memory list', c.status === 0 && JSON.parse(hits[3].body).op === 'list');
  c = await cli('memory', 'undo'); ok('cli：memory undo', c.status === 0 && JSON.parse(hits[4].body).op === 'undo');
  c = await cli('memory', 'used', 'r_1,r_2'); ok('cli：memory used 拆成陣列', c.status === 0 && JSON.stringify(JSON.parse(hits[5].body).ids) === '["r_1","r_2"]');
  c = await cli('memory', 'add', '--text', 'FAIL'); ok('cli：App 回失敗＝結束碼 1、輸出有 code', c.status === 1 && /"code": "long"/.test(c.stdout), [c.status, c.stdout]);
  const n0 = hits.length;
  c = await cli('memory'); ok('cli：沒有子動作＝結束碼 2、有用法', c.status === 2 && /用法/.test(c.stderr));
  c = await cli('memory', 'del'); ok('cli：del 缺 id＝結束碼 2', c.status === 2 && /缺規則 id/.test(c.stderr));
  c = await cli('memory', 'add', '--bogus', 'x'); ok('cli：未知參數＝結束碼 2', c.status === 2 && /未知參數/.test(c.stderr)); ok('cli：錯誤用法沒有打到 App', hits.length === n0);
  c = await cli('memory', 'add', '--text', '有\n換行的"引號"'); ok('cli：特殊字元原樣送出', c.status === 0 && JSON.parse(hits[hits.length - 1].body).text === '有\n換行的"引號"');
  srv.close();
  fs.writeFileSync(path.join(home, 'logs', 'ai_hooks.json'), ''); c = await cli('memory', 'list'); ok('cli：程式沒開＝結束碼 2', c.status === 2);

  /* ③ 靜態 */
  const rd = f => fs.readFileSync(path.join(ROOT, f), 'utf8'), guide = rd('knowledge/AI操作指南.md'), main = rd('desktop/main.js'), side = rd('desktop/side.html'), zh = JSON.parse(rd('locales/zh-TW.json'));
  const gsec = (guide.match(/## ★ 我的規則[\s\S]*?(?=\n## )/) || [''])[0];
  ok('指南：有「我的規則」段、10 條', /memory add/.test(gsec) && (gsec.match(/^\d+\. /gm) || []).length === 10, (gsec.match(/^\d+\. /gm) || []).length);
  ok('指南：全文仍在 12,000 字上限內（aiGuide 會截斷）', Array.from(guide).length < 12000, Array.from(guide).length);
  ok('指南：寫了先寫入才說「我會記住」、一回合最多一條、總開關', /ok:true.*我會記住/.test(gsec) && /一回合最多記一條/.test(gsec) && /總開關/.test(gsec) && /不用先問/.test(gsec));
  ok('electron-builder：memory.js 在 files', /^\s*- memory\.js\b/m.test(rd('desktop/electron-builder.yml')));
  const keys = [...new Set([...side.matchAll(/LC\.t\('(mem\.[\w.]+)'\)/g)].map(m => m[1]).concat([...side.matchAll(/data-i18n(?:-\w+)*="(mem\.[\w.]+)"/g)].map(m => m[1])))];
  ok('側欄：用到的 mem.* 語言鍵都在 zh-TW', keys.length > 40 && keys.every(k => zh[k]), keys.filter(k => !zh[k]));
  ok('主程序：/cmd/memory 端點＋ipc memory＋系統提示＋更新前綴', /u\.pathname === '\/cmd\/memory'/.test(main) && /cmd === 'memory'\) return memCmd\(a, 'user'\)/.test(main) && /memCtx\(who\),\n\s+aiGuide\(\)/.test(main) && /const mp = memPrefix\(\);/.test(main));
  ok('主程序：AI 寫入成功才發小卡事件（t:mem）', /if \(ai && \(a\.op === 'add' \|\| a\.op === 'edit'\) && r\.rule\) chatEmit\(\{ t: 'mem'/.test(main));
  ok('Atro MCP 沒被動到：/mcp/ping、/mcp/run、mcp_server.js 仍在', /u\.pathname === '\/mcp\/run'/.test(main) && fs.existsSync(path.join(ROOT, 'desktop/mcp_server.js')));
  ok('cli.js：沒有動到 commands.js（指令登錄表不變）', !/memory/.test(rd('desktop/commands.js')));
  fs.rmSync(tmp, { recursive: true, force: true });
  console.log('\n' + (fail ? '✗ ' + fail + ' 項失敗，' : '✓ ') + pass + ' 項通過'); process.exit(fail ? 1 : 0);
})().catch(e => { console.error(e); try { fs.rmSync(tmp, { recursive: true, force: true }); } catch (x) {} process.exit(1); });
