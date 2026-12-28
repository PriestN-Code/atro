/* C1 有新版通知：node tests/test_updatecheck.js
   版本比較規則（0.5.87-NN）、倉庫網址解析、摘要、假 GitHub 伺服器（新版／同版／舊版／網路失敗／私人 404／壞回應／逾時）、一天一次與略過此版、接線與字串表 */
const assert = require('assert'), http = require('http'), fs = require('fs'), path = require('path');
const U = require('../desktop/updatecheck.js'), ROOT = path.join(__dirname, '..');
const W = n => process.stdout.write('ok  ' + n + '\n');

/* ---- 版本比較 ---- */
const lt = (a, b) => { assert.strictEqual(U.cmpVer(a, b), -1, a + ' < ' + b); assert.strictEqual(U.cmpVer(b, a), 1, b + ' > ' + a); };
lt('0.5.87-41', '0.5.87-42'); lt('0.5.87-9', '0.5.87-10');   // 建置號按數字比，不是字串（9 < 10）
lt('0.5.87-99', '0.5.88'); lt('0.5.88', '0.6.0'); lt('0.9.9', '1.0.0'); lt('0.5.87', '0.5.87-1'); lt('0.5.9', '0.5.10');
assert.strictEqual(U.cmpVer('v0.5.87-41', '0.5.87-41'), 0); assert.strictEqual(U.cmpVer('0.5.87', '0.5.87-0'), 0);
for (const bad of ['', null, undefined, 'latest', '1.0', '1.0.0-beta', '0.5.87-41-rc1', '2026-11-25', 'x.y.z']) assert.strictEqual(U.cmpVer(bad, '0.5.87-41'), null, String(bad));
W('版本比較：建置號按數字、v 開頭、缺建置號＝0、其他寫法＝不能比');

/* ---- 倉庫網址 ---- */
for (const u of ['https://github.com/example-owner/example-repo', 'https://github.com/example-owner/example-repo/', 'github.com/example-owner/example-repo.git', 'example-owner/example-repo'])
  assert.deepStrictEqual(U.parseRepo(u), { owner: 'example-owner', repo: 'example-repo', html: 'https://github.com/example-owner/example-repo' }, u);
for (const u of ['', null, 'example-repo', 'https://example.com', 'a/b/c']) assert.strictEqual(U.parseRepo(u), null, String(u));
W('倉庫網址解析');

/* ---- 摘要 ---- */
assert.deepStrictEqual(U.summarize('## 這版新增\r\n\r\n- **轉場**加強\n- 修 [BUG](http://x) 一個\n`code` 行\n'), ['這版新增', '・轉場加強', '・修 BUG 一個', 'code 行']);
assert.strictEqual(U.summarize('a\nb\nc\nd\ne\nf\ng\nh').length, 6); assert.deepStrictEqual(U.summarize(''), []); assert.deepStrictEqual(U.summarize(null), []);
assert.ok(U.summarize('x'.repeat(300))[0].length <= 100);
assert.strictEqual(U.safeUrl('javascript:alert(1)'), ''); assert.strictEqual(U.safeUrl('file:///etc/passwd'), ''); assert.strictEqual(U.safeUrl('https://github.com/x'), 'https://github.com/x');
W('摘要前幾行、去 markdown、下載網址只接受 http(s)');

/* ---- 一天一次／略過此版 ---- */
const NOW = Date.UTC(2026, 10, 25, 12);
assert.strictEqual(U.dueNow({}, NOW), true); assert.strictEqual(U.dueNow({ update_last: NOW - 3600e3 }, NOW), false);
assert.strictEqual(U.dueNow({ update_last: NOW - 24 * 3600e3 }, NOW), true); assert.strictEqual(U.dueNow({ update_last: NOW + 5e6 }, NOW), true);
assert.strictEqual(U.dueNow({ update_check: false }, NOW), false); assert.strictEqual(U.dueNow({ update_check: true, update_last: 0 }, NOW), true);
assert.strictEqual(U.skipped({ update_skip: '0.5.88' }, '0.5.88'), true); assert.strictEqual(U.skipped({ update_skip: '0.5.88' }, '0.5.89'), false); assert.strictEqual(U.skipped({}, '0.5.88'), false);
W('一天最多一次、設定可關、略過此版只擋那一版');

/* ---- 假伺服器 ---- */
const hits = []; let mode = 'new';
const srv = http.createServer((req, res) => {
  hits.push(req.url + '|' + req.headers['user-agent']);
  const J = (c, o) => { res.writeHead(c, { 'Content-Type': 'application/json' }); res.end(typeof o === 'string' ? o : JSON.stringify(o)); };
  if (mode === 'hang') return;   // 不回應
  const go = (c, to) => { res.writeHead(c, to ? { Location: to } : {}); res.end('{}'); };
  if (mode.startsWith('mv') && req.url.startsWith('/repos/')) return go(Number(mode.slice(2)), 'http://' + req.headers.host + '/repositories/42/releases/latest');   // 改過名：GitHub 回倉庫編號的網址
  if (mode === 'rel') { if (req.url.startsWith('/repos/')) return go(301, '/repositories/42/releases/latest'); }
  if (mode === 'loop') return go(301, req.url);
  if (mode === 'noloc') return go(301, '');
  if (mode === 'port') return go(301, 'http://127.0.0.1:1/repositories/42/releases/latest');
  if (mode === 'tls') return go(301, 'https://' + req.headers.host + '/repositories/42/releases/latest');
  if (mode === 'away') return go(301, 'http://localhost:' + srv.address().port + '/repositories/42/releases/latest');   // 同一台機器、不同主機名＝別處
  if (mode === '404') return J(404, { message: 'Not Found' });
  if (mode === '500') return J(500, {});
  if (mode === 'bad') return J(200, '{壞掉');
  if (mode === 'big') { res.writeHead(200); return res.end('x'.repeat(600 * 1024)); }
  const tag = { new: 'v0.5.87-42', newminor: 'v0.5.88', same: 'v0.5.87-41', old: 'v0.5.86-99', weird: 'nightly' }[mode] || 'v0.5.87-42';
  J(200, { tag_name: tag, name: 'Atro ' + tag, html_url: 'https://github.com/example-owner/example-repo/releases/tag/' + tag, body: '## 更新\n- 轉場加強\n- 修正匯出', draft: false, prerelease: false });
});
(async () => {
  await new Promise(r => srv.listen(0, '127.0.0.1', r));
  const api = 'http://127.0.0.1:' + srv.address().port, base = { repo: 'example-owner/example-repo', current: '0.5.87-41', api, timeout: 1500 };
  let r = await U.check(base);
  assert.strictEqual(r.update, true); assert.strictEqual(r.latest, '0.5.87-42'); assert.deepStrictEqual(r.notes, ['更新', '・轉場加強', '・修正匯出']); assert.ok(/releases\/tag\/v0\.5\.87-42$/.test(r.url));
  assert.ok(hits[0].startsWith('/repos/example-owner/example-repo/releases/latest|Atro-update-check'), hits[0]);
  W('新版：有通知、版本／摘要／下載連結對、請求打在 releases/latest');
  mode = 'newminor'; r = await U.check(base); assert.strictEqual(r.update, true); assert.strictEqual(r.latest, '0.5.88');
  mode = 'same'; r = await U.check(base); assert.deepStrictEqual([r.update, r.why], [false, 'same']); W('同版：不通知');
  mode = 'old'; r = await U.check(base); assert.deepStrictEqual([r.update, r.why], [false, 'older']); W('舊版（倉庫比本機舊）：不通知');
  mode = 'weird'; r = await U.check(base); assert.deepStrictEqual([r.update, r.why], [false, 'unparsable']); W('版本號格式看不懂：不通知（不誤報）');
  mode = '404'; r = await U.check(base); assert.deepStrictEqual([r.update, r.why], [false, 'http404']); W('私人倉庫／沒有 Release（404）：安靜略過');
  mode = '500'; r = await U.check(base); assert.deepStrictEqual([r.update, r.why], [false, 'http500']);
  mode = 'bad'; r = await U.check(base); assert.deepStrictEqual([r.update, r.why], [false, 'badjson']);
  mode = 'big'; r = await U.check(base); assert.strictEqual(r.update, false);
  W('伺服器錯誤／壞 JSON／過大回應：略過');
  for (const m of ['mv301', 'mv302', 'mv307', 'mv308', 'rel']) { mode = m; const k = hits.length; r = await U.check(base); assert.deepStrictEqual([r.update, r.latest, hits.length - k], [true, '0.5.87-42', 2], m); assert.ok(hits[k + 1].startsWith('/repositories/42/releases/latest|Atro-update-check'), m); }
  W('倉庫改名（轉址）：跟到新位置、照樣通知');
  mode = 'loop'; let k0 = hits.length; r = await U.check(base); assert.deepStrictEqual([r.update, r.why, hits.length - k0], [false, 'redirect', 4]);
  for (const m of ['away', 'port', 'tls']) { mode = m; k0 = hits.length; r = await U.check(base); assert.deepStrictEqual([r.update, r.why, hits.length - k0], [false, 'redirect', 1], m); }
  mode = 'noloc'; r = await U.check(base); assert.deepStrictEqual([r.update, r.why], [false, 'redirect']);
  W('轉址繞圈、指到別台、沒寫位置：略過，不會一直跟');
  mode = 'hang'; const t0 = Date.now(); r = await U.check(Object.assign({}, base, { timeout: 400 })); assert.deepStrictEqual([r.update, r.why], [false, 'timeout']); assert.ok(Date.now() - t0 < 3000); W('逾時：略過、不卡住');
  r = await U.check(Object.assign({}, base, { api: 'http://127.0.0.1:1' })); assert.deepStrictEqual([r.update, r.why], [false, 'neterr']); W('網路失敗（連不上）：略過');
  r = await U.check(Object.assign({}, base, { repo: '' })); assert.deepStrictEqual([r.update, r.why], [false, 'norepo']);
  const n = hits.length; r = await U.check(Object.assign({}, base, { repo: 'not a repo' })); assert.strictEqual(hits.length, n); W('沒設倉庫：不發請求');
  srv.close();

  /* ---- 接線 ---- */
  const brand = JSON.parse(fs.readFileSync(path.join(ROOT, 'brand.json'), 'utf8')); assert.ok(brand.public_repo && !('update_repo' in brand), 'brand.json 只留 public_repo 一個倉庫欄位');
  /* 公開倉庫還沒建：占位值（OWNER_TODO）→ 不查新版、不給回報網址；換成真值後兩者都通 */
  assert.ok(U.isPlaceholder(brand.public_repo) === /OWNER_TODO/.test(brand.public_repo), 'public_repo 占位判斷');
  assert.strictEqual(U.isPlaceholder('https://github.com/OWNER_TODO/atro'), true); assert.strictEqual(U.isPlaceholder(''), true); assert.strictEqual(U.isPlaceholder('x y'), true);
  assert.strictEqual(U.isPlaceholder('https://github.com/someone/atro'), false);
  r = await U.check({ repo: 'https://github.com/OWNER_TODO/atro', current: '0.7.0' }); assert.deepStrictEqual([r.update, r.why], [false, 'norepo']); W('占位倉庫：不發請求');
  assert.strictEqual(U.issueUrl('https://github.com/OWNER_TODO/atro', 't', 'b'), '');
  const iu = U.issueUrl('https://github.com/someone/atro', '標題 A&B', '### 問題\n內容 # 100%');
  assert.ok(iu.startsWith('https://github.com/someone/atro/issues/new?title=') && new URL(iu).searchParams.get('title') === '標題 A&B' && new URL(iu).searchParams.get('body') === '### 問題\n內容 # 100%', iu);
  assert.ok(U.issueUrl('someone/atro', 't', 'x'.repeat(20000)).length <= 6000, '長內文要被砍到網址 6000 字內'); W('回報網址：編碼正確、超長會砍、占位回空');
  assert.ok(/UPD\.issueUrl\(UPD_REPO/.test(fs.readFileSync(path.join(ROOT, 'desktop/main.js'), 'utf8')) && /cmd === 'bug_issue'/.test(fs.readFileSync(path.join(ROOT, 'desktop/main.js'), 'utf8')), '回報鈕接線');
  const main = fs.readFileSync(path.join(ROOT, 'desktop/main.js'), 'utf8');
  for (const k of ["require('./updatecheck')", "LOC.t('menu.checkUpdate')", "cmd === 'update_set'", 'updateAuto();', 'afterFrame(() => { updateCheck(false)', 'upd: updState()', 'UPD.dueNow(S)', 'UPD.skipped(S']) assert.ok(main.includes(k), 'main.js 缺：' + k);
  assert.ok((main.match(/cmd === 'update_set'/g) || []).length === 2, '兩條指令路徑都要有 update_set');
  assert.ok(/shell\.openExternal\(r\.url\)/.test(main) && !/autoUpdater|quitAndInstall/.test(main), '只開瀏覽器，不自動安裝');
  assert.strictEqual(JSON.parse(fs.readFileSync(path.join(ROOT, 'desktop/package.json'), 'utf8')).version, JSON.parse(fs.readFileSync(path.join(ROOT, 'desktop/build/version.json'), 'utf8')).version);
  const tpl = fs.readFileSync(path.join(ROOT, 'core/logic_console.v3.template.html'), 'utf8'); assert.ok(tpl.includes("Bridge.call('update_set'") && tpl.includes('updSeg(j)'));
  for (const l of ['zh-TW', 'en', 'ja']) { const d = JSON.parse(fs.readFileSync(path.join(ROOT, 'locales', l + '.json'), 'utf8'));
    for (const k of ['menu.checkUpdate', 'update.title', 'update.ok', 'update.latest', 'update.fail', 'update.failDetail', 'update.download', 'update.skip', 'update.later', 'update.found', 'update.cur', 'settings.upd.title', 'settings.upd.off', 'settings.upd.on', 'settings.upd.note', 'settings.upd.connOn', 'settings.upd.connOff'])
      assert.ok(typeof d[k] === 'string' && d[k], l + ' 缺 ' + k); }
  W('接線：brand.json 欄位、選單、啟動（第一格之後）、設定開關、字串表三語');
})().catch(e => { console.error(e); process.exit(1); });
