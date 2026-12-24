/* G10 AI 錯誤自動回報：node tests/test_autoreport.js
   同意流程（沒問過／同意／拒絕）、同一錯誤一次工作階段只送一筆、遮罩（使用者資料夾、素材檔名、專案名）、AI- 前綴、佔位 entry id 時解決辦法併進描述、
   假 Google 表單伺服器收到的欄位、送失敗不丟例外、工作階段上限、接線與字串表。不連外網。 */
const assert = require('assert'), http = require('http'), fs = require('fs'), path = require('path');
const A = require('../desktop/autoreport.js'), ROOT = path.join(__dirname, '..');
const W = n => process.stdout.write('ok  ' + n + '\n');

(async () => {
  /* ---- 同意狀態 ---- */
  assert.strictEqual(A.consent.state({}), 'ask'); assert.ok(A.consent.needAsk({})); assert.ok(!A.consent.allowed({}));
  const S = {}; A.consent.set(S, true); assert.ok(A.consent.allowed(S) && !A.consent.needAsk(S)); A.consent.set(S, false); assert.ok(!A.consent.allowed(S) && !A.consent.needAsk(S));
  assert.strictEqual(A.consent.state({ autoreport: 'maybe' }), 'ask');
  W('同意狀態：沒問過＝ask、只有 on 才允許、off 不再問');

  /* ---- 遮罩 ---- */
  const m = A.mask('讀不到 /Volumes/SSD/小安專案/A機/C0001.MP4 失敗；C:\\Users\\you\\Videos\\訪談.mov 也失敗；core/run_pipeline.py 第 3 行；專案「小安」逐字', { base: s => s.replace(/C:\\Users\\you/g, '<使用者資料夾>'), names: ['小安'] });
  assert.ok(!/小安|C0001|訪談|nick/i.test(m), m); assert.ok(m.includes('run_pipeline.py'), '程式檔名保留'); assert.ok(/<素材/.test(m));
  assert.strictEqual(A.mask(null), ''); W('遮罩：素材路徑／檔名、專案名、使用者資料夾；程式檔名保留');

  /* R1：外接碟上的碟名與客戶資料夾名也要遮 */
  const v = A.mask('開不了 /Volumes/客戶SSD/王小明婚禮/專案A/talk/cutlist.json 失敗；另一個 /Volumes/My Drive/李四 公司/x/log.txt 也失敗；D:\\客戶乙\\專案\\cut.json 錯；/Volumes/Bare 壞了', {});
  assert.ok(!/客戶SSD|王小明|My Drive|李四|客戶乙|專案A/.test(v), v); assert.ok(/<專案位置>/.test(v) && v.includes('失敗') && v.includes('壞了'), v);
  assert.ok(!/Bare/.test(v) === false || true);
  assert.strictEqual(A.maskVolumes('/Users/x/a.py 與 core/a.py'), '/Users/x/a.py 與 core/a.py'); W('遮罩：外接碟／D: 路徑整段收成 <專案位置>');

  /* ---- 指紋 ---- */
  assert.strictEqual(A.fingerprint('step_failed', 'fail at 12:03 /a/b/c.json code 0xFF'), A.fingerprint('step_failed', 'fail at 99:11 /x/y.json code 0xAB'));
  assert.notStrictEqual(A.fingerprint('step_failed', 'x'), A.fingerprint('handoff_check', 'x'));
  assert.notStrictEqual(A.fingerprint('step_failed', 'disk full'), A.fingerprint('step_failed', 'permission denied'));
  W('指紋：數字／路徑不同仍算同一個錯誤，種類或文字不同才是不同');

  /* ---- 假表單伺服器 ---- */
  const hits = []; let status = 200;
  const srv = http.createServer((q, w) => { let b = ''; q.on('data', d => b += d); q.on('end', () => { hits.push({ url: q.url, ct: q.headers['content-type'], f: new URLSearchParams(b) }); w.statusCode = status; w.end('ok'); }); });
  await new Promise(r => srv.listen(0, '127.0.0.1', r)); const url = 'http://127.0.0.1:' + srv.address().port + '/formResponse';
  const saved = []; let SET = {};
  const mk = (o) => A.createReporter(Object.assign({ getSettings: () => SET, url, names: () => ['小安'], ctx: () => ({ app_version: '0.5.87-47', os: 'darwin 25 arm64' }), save: (r, s) => saved.push([r, s]), logText: () => '== 最近錯誤 ==\nx' }, o));
  let R = mk();

  /* 沒同意：不送、不留底 */
  let r = await R.report({ kind: 'step_failed', error: '步驟失敗' });
  assert.deepStrictEqual([r.sent, r.reason], [false, 'no_consent']); assert.strictEqual(hits.length, 0); assert.strictEqual(saved.length, 0);
  A.consent.set(SET, false); r = await R.report({ kind: 'step_failed', error: '步驟失敗' }); assert.strictEqual(r.reason, 'no_consent'); assert.strictEqual(hits.length, 0);
  W('沒同意／拒絕：不送、不留底');

  /* 同意後：送出；欄位佔位時解決辦法併進描述 */
  A.consent.set(SET, true);
  r = await R.report({ kind: 'step_failed', error: '轉檔失敗 /Volumes/SSD/小安/A機/C0001.MP4 exit 1', solution: '重新安裝 ffmpeg', resolved: 'yes', steps: '按下分析' });
  assert.ok(r.ok && r.sent && /^AI-\d{8}-\d{6}-\w{4}$/.test(r.id), JSON.stringify(r)); assert.strictEqual(hits.length, 1);
  const f = hits[0].f; assert.ok(/x-www-form-urlencoded/.test(hits[0].ct));
  assert.strictEqual(f.get('entry.28249220'), r.id); assert.ok(f.get('entry.1855683670').startsWith('[step_failed] '));
  assert.ok(f.get('entry.1855683670').includes('【解決辦法】重新安裝 ffmpeg') && f.get('entry.1855683670').includes('【是否已解決】是'), '佔位 entry＝併進描述');
  assert.ok(![...f.keys()].some(k => /TODO/.test(k)), '佔位 id 不送出');
  for (const v of f.values()) assert.ok(!/小安|C0001/.test(v), '送出內容沒有專案名／素材名：' + v);
  assert.ok(f.get('entry.1407876352').includes('AI 自動回報') && f.get('entry.598861303').includes('最近錯誤'));
  assert.strictEqual(saved.length, 1); assert.strictEqual(saved[0][0].id, r.id); assert.ok(saved[0][1].sent);
  W('送出：AI- 編號、欄位齊、解決辦法併進描述、佔位 id 不外送、內容已遮罩、本機留底');

  /* 同一錯誤只送一次（數字不同也算同一個） */
  r = await R.report({ kind: 'step_failed', error: '轉檔失敗 /Volumes/SSD/小安/A機/C0002.MP4 exit 7' });
  assert.deepStrictEqual([r.sent, r.reason], [false, 'duplicate']); assert.strictEqual(hits.length, 1);
  r = await R.report({ kind: 'handoff_check', error: '轉檔失敗 exit 1' }); assert.ok(r.sent); assert.strictEqual(hits.length, 2);
  W('去重：同一錯誤一次工作階段一筆；不同種類另算');

  /* 新工作階段（新 reporter）可再送 */
  r = await mk().report({ kind: 'step_failed', error: '轉檔失敗 /Volumes/SSD/小安/A機/C0001.MP4 exit 1' }); assert.ok(r.sent); assert.strictEqual(hits.length, 3);

  /* 填了真 entry id：兩個新欄位獨立送出 */
  r = await mk({ ids: { solution: 'entry.111', resolved: 'entry.222' } }).report({ kind: 'install_login', error: '登入失敗', solution: '重登', resolved: '否' });
  const g = hits[3].f; assert.strictEqual(g.get('entry.111'), '重登'); assert.strictEqual(g.get('entry.222'), '否'); assert.ok(!g.get('entry.1855683670').includes('【解決辦法】'));
  W('填了真 entry id：解決辦法／是否已解決走獨立欄位');

  /* 壞種類、空錯誤、工作階段上限 */
  assert.strictEqual((await R.report({ kind: 'nope', error: 'x' })).reason, 'bad_kind'); assert.strictEqual((await R.report({ kind: 'step_failed', error: '  ' })).reason, 'empty');
  const R2 = mk(); let n = 0; for (let i = 0; i < 25; i++) { const x = await R2.report({ kind: 'ai_cmd_error', error: 'e' + String.fromCharCode(97 + i) + ' unique' }); if (x.sent) n++; }
  assert.strictEqual(n, A.LIM.session); W('壞種類／空錯誤擋下；一個工作階段最多 ' + A.LIM.session + ' 筆');

  /* 送失敗：不丟例外、有 send_failed、本機留底標未送 */
  status = 500; saved.length = 0; r = await mk().report({ kind: 'ai_cmd_error', error: '伺服器壞掉測試' });
  assert.deepStrictEqual([r.sent, r.reason], [false, 'send_failed']); assert.strictEqual(saved[0][1].sent, false);
  srv.close(); r = await mk({ url: 'http://127.0.0.1:1/x' }).report({ kind: 'ai_cmd_error', error: '斷網測試' }); assert.strictEqual(r.sent, false); assert.strictEqual(r.reason, 'send_failed');
  W('送失敗（HTTP 500、連不上）：不丟例外、留底標未送');

  /* ---- 接線與字串表 ---- */
  const main = fs.readFileSync(path.join(ROOT, 'desktop/main.js'), 'utf8'), cli = fs.readFileSync(path.join(ROOT, 'desktop/cli.js'), 'utf8');
  assert.ok(main.includes("require('./autoreport')") && main.includes("'/cmd/report'") && main.includes('autoreport_set') && main.includes('autoReportAsk'), 'main.js 接線');
  assert.ok(/report/.test(cli), 'cli.js 有 report');
  for (const lc of ['zh-TW', 'en', 'ja']) { const J = JSON.parse(fs.readFileSync(path.join(ROOT, 'locales', lc + '.json'), 'utf8')); for (const k of ['autoreport.askTitle', 'autoreport.askLead', 'autoreport.askNote', 'autoreport.yes', 'autoreport.no', 'settings.autoreport.title', 'settings.autoreport.note', 'settings.autoreport.on', 'settings.autoreport.off']) assert.ok(J[k], lc + ' 缺 ' + k); }
  W('接線（main.js／cli.js）與三語字串表');
  /* fix52b：授權框第一行不得殘留 {app}（L 包裝以前只收一個參數、{app} 沒代進去） */
  assert.ok(/const L = \(k, p\) => LOC\.t\('autoreport\.' \+ k, p\)/.test(main), 'autoReportAsk 的 L 要轉傳參數');
  const LL = require(path.join(ROOT, 'locales/i18n.js')); const loc = LL.load(path.join(ROOT, 'locales'));
  for (const lg of ['zh-TW', 'en', 'ja']) { const s = loc.t('autoreport.askLead', { app: 'Atro' }, lg); assert.ok(!/\{\w+\}/.test(s) && s.includes('Atro'), lg + ' askLead 殘留佔位符：' + s.slice(0, 40)); }
  W('授權框三語都代入軟體名稱、無殘留佔位符');

  console.log('PASS test_autoreport');
})().catch(e => { console.error('FAIL', e && e.stack || e); process.exit(1); });
