/* aitrans：AI 翻譯介面的非 App 測試（node desktop/uitranstest.js；不開 Electron、不連網、不登入）
   ① 代碼檢查（內建三語、RTL、格式）② 來源（英文優先、缺的用繁中）③ 單條驗證（佔位符／標籤／快捷鍵／換行／長度）④ CLI 輸出解析（claude／codex）⑤ 切批
   ⑥ 假 Claude CLI 實跑：寫出使用者語言檔、佔位符被弄壞＝重試一次→仍壞就留空（退回英文）、第一次壞第二次好＝收、漏回的鍵、每批立刻存
   ⑦ 載入順序（使用者語言 → 英文 → 繁中；內建日文仍直接退繁中）⑧ 中斷續翻 ⑨ 增量（原文改過／新鍵）⑩ 假 Codex ⑪ CLI 失敗連兩批就停 ⑫ 匯出／匯入 ⑬ main.js 靜態 */
const fs = require('fs'), path = require('path'), os = require('os');
const UT = require('./uitrans'), I18N = require('../locales/i18n.js');
const R = []; const ok = (name, cond, info) => { R.push({ name, ok: !!cond }); console.log((cond ? '✓ ' : '✗ ') + name + (cond || info === undefined ? '' : '  ' + JSON.stringify(info).slice(0, 400))); };
const TMP = fs.mkdtempSync(path.join(os.tmpdir(), 'uitrans-')), FX = path.join(__dirname, 'fixtures');
const LOGF = path.join(TMP, 'fake.log'); process.env.FAKE_UITR_LOG = LOGF;
const calls = () => { try { return fs.readFileSync(LOGF, 'utf8').split('\n').filter(Boolean); } catch (e) { return []; } };
const resetLog = () => { try { fs.unlinkSync(LOGF); } catch (e) {} };

(async () => {
  /* ① 代碼 */
  ok('代碼：ko 可以', UT.codeCheck('ko').ok && UT.codeCheck('ko').code === 'ko');
  ok('代碼：pt_br → pt-BR、zh-hans → zh-Hans', UT.codeCheck('pt_br').code === 'pt-BR' && UT.codeCheck('zh-hans').code === 'zh-Hans');
  ok('代碼：內建三語（含別名）擋掉', ['zh-TW', 'zh', 'zh-Hant', 'en', 'en-US', 'ja', 'ja-JP'].every(c => UT.codeCheck(c).why === 'builtin'), ['zh-TW', 'zh', 'zh-Hant', 'en', 'en-US', 'ja'].map(c => UT.codeCheck(c)));
  ok('代碼：阿拉伯、希伯來、波斯＝RTL 不支援', ['ar', 'he', 'fa', 'ar-EG'].every(c => UT.codeCheck(c).why === 'rtl'));
  ok('代碼：亂填＝看不懂', ['', 'x', 'korean language', '../x', 'ko/..'].every(c => UT.codeCheck(c).why === 'code'));

  /* ② 來源 */
  const zh = { 'a.ok': '好', 'a.n': '共 {n} 個', 'a.zhonly': '只有中文 {app}', 'a.tag': '按 <b>{k}</b>', 'b.key': '按 ⌘Z 或 Ctrl+Z 復原', 'b.nl': '第一行\n第二行', 'c.break': '壞 {n}', 'c.flaky': '晃 {n}', 'c.drop': '漏', 'c.long': '長', 'd.zh2': '純中文', 'd.e': '空英文', 'd.fail': 'UTDROP 中文' };
  const en = { 'a.ok': 'OK', 'a.n': '{n} items', 'a.tag': 'Press <b>{k}</b>', 'b.key': 'Press ⌘Z or Ctrl+Z to undo', 'b.nl': 'Line one\nLine two', 'c.break': 'UTBREAK {n} things', 'c.flaky': 'UTFLAKY {n} things', 'c.drop': 'UTDROP me', 'c.long': 'Long', 'd.e': '' };
  const src = UT.source(zh, en);
  ok('來源：英文優先、缺的（或空的）用繁中', src['a.ok'].t === 'OK' && src['a.ok'].from === 'en' && src['a.zhonly'].from === 'zh-TW' && src['d.e'].t === '空英文' && Object.keys(src).length === 13, src);
  ok('來源雜湊：原文變了雜湊就變', UT.hash('en', 'OK') !== UT.hash('en', 'OK!') && UT.hash('en', 'x') !== UT.hash('zh-TW', 'x'));

  /* ③ 驗證 */
  const C = (s, o) => UT.checkOne('k.x', s, o);
  ok('驗證：正常', C('{n} items', '{n} 개') === '' && C('Press <b>{k}</b>', '<b>{k}</b> 누르기') === '' && C('Press ⌘Z or Ctrl+Z to undo', '⌘Z 또는 Ctrl+Z로 실행 취소') === '');
  ok('驗證：佔位符少了／改名／多了', C('{n} items', 'n 개') === 'placeholder' && C('{n} items', '{m} 개') === 'placeholder' && C('{n} items', '{n}{n} 개') === 'placeholder');
  ok('驗證：HTML 標籤', C('Press <b>{k}</b>', 'Press {k}') === 'tag');
  ok('驗證：快捷鍵符號、組合鍵', C('Press ⌘Z', 'Press Z') === 'keysym' && C('Ctrl+Z to undo', 'Strg+Z rückgängig') === 'shortcut' && C('Ctrl + Shift + S', 'Ctrl+Shift+S 저장') === '');
  ok('驗證：換行數、空值、沒回、回鍵名', C('a\nb', 'a b') === 'newline' && C('x', '  ') === 'empty' && C('x', undefined) === 'missing' && C('Save', 'k.x') === 'key');
  ok('驗證：長度（太長、長句變太短）', C('OK', 'x'.repeat(41)) === 'long' && C('OK', 'x'.repeat(40)) === '' && C('This is a reasonably long sentence here', 'x') === 'short' && C('Settings', '설정') === '');

  /* ④ 解析 */
  ok('解析：claude（result 字串、包 ```json）', JSON.stringify(UT.parseOut(JSON.stringify({ type: 'result', result: '```json\n{"a":"가"}\n```' }), 'claude')) === '{"a":"가"}');
  ok('解析：回 {strings:{…}} 也收', JSON.stringify(UT.parseOut(JSON.stringify({ result: '{"strings":{"a":"가"}}' }), 'claude')) === '{"a":"가"}');
  const cx = [{ type: 'thread.started' }, { type: 'item.completed', item: { type: 'agent_message', text: 'thinking' } }, { type: 'item.completed', item: { type: 'agent_message', text: 'here: {"a":"나"}' } }, { type: 'turn.completed' }].map(x => JSON.stringify(x)).join('\n');
  ok('解析：codex JSONL 取最後一則 agent_message', JSON.stringify(UT.parseOut(cx, 'codex')) === '{"a":"나"}');
  ok('解析：讀不懂＝null', UT.parseOut('nope', 'claude') === null && UT.parseOut('{"result":"[1,2]"}', 'claude') === null);

  /* ⑤ 切批 */
  const items = Array.from({ length: 10 }, (_, i) => ({ k: 'k' + i, t: 'x'.repeat(i === 5 ? 100 : 5) }));
  ok('切批：每批最多 n 鍵', UT.batches(items, 4, 1e6).map(b => b.length).join() === '4,4,2');
  ok('切批：字數上限也切', UT.batches(items, 100, 60).length >= 3 && UT.batches(items, 100, 60).every(b => b.length));
  ok('CLI 參數：claude 不開工具、不載 MCP、不存對話；codex 唯讀沙箱', (() => { const a = UT.claudeArgs('SYS', 'm', true); const c = UT.codexArgs(); return a[a.indexOf('--tools') + 1] === '' && a.includes('--strict-mcp-config') && a.includes('--no-session-persistence') && a.includes('--safe-mode') && c.includes('sandbox_mode="read-only"') && c.includes('--ignore-user-config') && c[c.length - 1] === '-'; })());

  /* ⑥ 假 Claude 實跑 */
  const UD = path.join(TMP, 'home', 'locales'), exe = [process.execPath, [path.join(FX, 'fake_claude.js')]];
  const base = { dir: UD, zh, en, exe, cli: 'claude', app: 'Atro', env: Object.assign({}, process.env), cwd: TMP, batch: 4, timeoutMs: 20000 };
  resetLog();
  let job = { code: 'ko', name: '한국어', state: 'run' };
  await UT.run(job, base);
  let u = UT.readUser(UD, 'ko');
  ok('實跑：寫出 <App 資料夾>/locales/ko.json（自稱名、by、updated）', u && u.name === '한국어' && u.by === 'claude' && u.updated && fs.existsSync(path.join(UD, 'ko.json')), u && { name: u.name, by: u.by });
  ok('實跑：正常的鍵收下、佔位符完整', u.strings['a.n'] === '〔ko〕{n} items' && u.strings['a.tag'] === '〔ko〕Press <b>{k}</b>' && u.strings['a.zhonly'] === '〔ko〕只有中文 {app}', u.strings);
  ok('實跑：佔位符每次都壞＝留空（不收、列 failed）', !('c.break' in u.strings) && u.failed.includes('c.break'), u.failed);
  ok('實跑：第一次壞、重送一次就好＝收', u.strings['c.flaky'] === '〔ko〕UTFLAKY {n} things');
  ok('實跑：漏回的鍵重送仍漏＝留空', !('c.drop' in u.strings) && u.failed.includes('c.drop'));
  ok('實跑：job 統計', job.state === 'done' && job.total === 13 && job.ok === 10 && job.failed === 3 && job.done === 10 && job.batches === 4, job);
  const L1 = calls();
  ok('實跑：只重送不合格的那幾個鍵（4 批＋3 次重送：2 鍵、1 鍵、1 鍵）', L1.map(l => l.split(' ')[2] + l.split(' ')[3]).join() === '4a.ok,4b.key,2c.break,4c.drop,1c.drop,1d.fail,1d.fail', L1);
  ok('實跑：每條記來源雜湊', Object.keys(u.strings).every(k => u.src[k] === src[k].h));

  /* ⑦ 載入順序 */
  const BD = path.join(TMP, 'builtin'); fs.mkdirSync(BD, { recursive: true });
  fs.writeFileSync(path.join(BD, 'zh-TW.json'), JSON.stringify(zh)); fs.writeFileSync(path.join(BD, 'en.json'), JSON.stringify(en)); fs.writeFileSync(path.join(BD, 'ja.json'), JSON.stringify({ 'a.ok': 'はい' }));
  fs.writeFileSync(path.join(UD, 'ja.json'), JSON.stringify({ lang: 'ja', strings: { 'a.ok': '偽' } }));   // 使用者資料夾放內建代碼：不收
  const LL = I18N.load(BD, fs, path, UD);
  ok('載入：使用者語言有譯文就用', LL.t('a.n', { n: 3 }, 'ko') === '〔ko〕3 items');
  ok('載入：使用者語言沒譯文（翻壞的）→ 英文', LL.t('c.break', { n: 2 }, 'ko') === 'UTBREAK 2 things');
  ok('載入：英文也沒有 → 繁中', LL.t('d.fail', null, 'ko') === 'UTDROP 中文' && LL.t('d.zh2', null, 'ko') === '〔ko〕純中文');
  ok('載入：內建日文缺字仍直接退繁中（不經英文）', LL.t('a.n', { n: 1 }, 'ja') === '共 1 個' && LL.t('a.ok', null, 'ja') === 'はい');
  ok('載入：使用者資料夾放內建代碼不覆蓋安裝包', LL.t('a.ok', null, 'ja') === 'はい' && !LL.user.includes('ja'));
  ok('載入：語言清單＋自稱名、supports', LL.user.join() === 'ko' && LL.names.ko === '한국어' && LL.supports('ko') && !LL.supports('fr'));
  ok('載入：group 也照順序', (() => { const g = LL.group('c', 'ko'); return g.flaky === '〔ko〕UTFLAKY {n} things' && g.break === 'UTBREAK {n} things' && g.long === '〔ko〕Long'; })());
  fs.unlinkSync(path.join(UD, 'ja.json'));

  /* ⑧ 中斷續翻 */
  const zh2 = {}, en2 = {}; for (let i = 0; i < 12; i++) { zh2['r.k' + i] = '字 ' + i; en2['r.k' + i] = (i === 5 ? 'UTSLOW ' : '') + 'Word ' + i; }
  resetLog();
  job = { code: 'fr', name: 'Français', state: 'run' };
  const p = UT.run(job, Object.assign({}, base, { zh: zh2, en: en2 }));
  await new Promise(r => { const t = setInterval(() => { if (job.batch >= 2 && job.ch) { clearInterval(t); r(); } }, 20); });
  job.cancelled = true; try { job.ch.kill(); } catch (e) {}
  await p;
  u = UT.readUser(UD, 'fr');
  ok('中斷：狀態 cancel、第一批已存、第二批沒收、不列 failed', job.state === 'cancel' && Object.keys(u.strings).length === 4 && u.failed.length === 0, { st: job.state, n: Object.keys(u.strings).length, f: u.failed });
  ok('中斷：待翻 8 條', UT.todoKeys(UT.source(zh2, en2), u).length === 8);
  resetLog();
  job = { code: 'fr', state: 'run' };
  await UT.run(job, Object.assign({}, base, { zh: zh2, en: en2 }));
  u = UT.readUser(UD, 'fr');
  ok('續翻：只送剩下的 8 條（2 批），自稱名沿用', job.state === 'done' && calls().length === 2 && /^uitrans fr 4 r\.k4 /.test(calls()[0]) && Object.keys(u.strings).length === 12 && u.name === 'Français', calls());

  /* ⑨ 增量 */
  const en3 = Object.assign({}, en2, { 'r.k1': 'Word one (changed)' }), zh3 = Object.assign({}, zh2, { 'r.new': '新字' });
  const st3 = UT.stat(UT.source(zh3, en3), u);
  ok('增量：原文改過 1＋新鍵 1＝待翻 2', st3.pending === 2 && st3.total === 13, st3);
  resetLog(); job = { code: 'fr', state: 'run' };
  await UT.run(job, Object.assign({}, base, { zh: zh3, en: en3 }));
  u = UT.readUser(UD, 'fr');
  ok('增量：只送那 2 條', calls().length === 1 && / 2 r\.k1 /.test(calls()[0]) && u.strings['r.k1'] === '〔fr〕Word one (changed)' && u.strings['r.new'] === '〔fr〕新字', calls());
  const zh4 = Object.assign({}, zh3); delete zh4['r.k0'];
  resetLog(); job = { code: 'fr', state: 'run' }; await UT.run(job, Object.assign({}, base, { zh: zh4, en: en3 }));
  u = UT.readUser(UD, 'fr');
  ok('增量：新版刪掉的鍵從語言檔移除、沒東西要翻就不叫 CLI', !('r.k0' in u.strings) && !('r.k0' in u.src) && calls().length === 0 && job.state === 'done');

  /* ⑩ 假 Codex */
  resetLog(); job = { code: 'de', name: 'Deutsch', state: 'run' };
  await UT.run(job, Object.assign({}, base, { zh: zh2, en: Object.assign({}, en2, { 'r.k5': 'Word 5' }), cli: 'codex', exe: [process.execPath, [path.join(FX, 'fake_codex.js')]] }));
  u = UT.readUser(UD, 'de');
  ok('Codex：同一套流程翻完', job.state === 'done' && Object.keys(u.strings).length === 12 && u.strings['r.k3'] === '〔de〕Word 3' && u.by === 'codex', { st: job.state, msg: job.msg, n: u && Object.keys(u.strings).length });

  /* ⑪ CLI 失敗 */
  resetLog(); job = { code: 'it', name: 'Italiano', state: 'run' };
  await UT.run(job, Object.assign({}, base, { zh: zh2, en: en2, env: Object.assign({}, process.env, { FAKE_UITR_FAIL: '1' }) }));
  ok('CLI 失敗（沒登入）：連兩批失敗就停、帶錯誤訊息、不白叫剩下的批', job.state === 'err' && /login/.test(job.msg) && calls().length <= 6 && job.batch === 2, { st: job.state, msg: job.msg, n: calls().length, b: job.batch });
  ok('CLI 失敗：沒譯文、沒有內容的語言檔不算數（listUser 仍列但待翻＝全部）', UT.stat(UT.source(zh2, en2), UT.readUser(UD, 'it') || UT.empty('it')).pending === 12);
  fs.unlinkSync(path.join(UD, 'it.json'));

  /* ⑫ 匯出／匯入 */
  const EF = path.join(TMP, 'share', 'Atro_ko.json');
  const ex = UT.exportTo(UD, 'ko', EF);
  ok('匯出：寫出檔案', ex.ok && fs.existsSync(EF) && JSON.parse(fs.readFileSync(EF, 'utf8')).lang === 'ko');
  const sh = JSON.parse(fs.readFileSync(EF, 'utf8')); sh.strings['a.n'] = '{m} 개'; sh.strings['zz.nokey'] = 'x'; fs.writeFileSync(EF, JSON.stringify(sh));
  const UD2 = path.join(TMP, 'home2', 'locales');
  const im = UT.importFrom(UD2, EF, zh, en);
  ok('匯入：收合格的、佔位符壞的不收、不存在的鍵略過', im.ok && im.code === 'ko' && im.name === '한국어' && im.bad === 1 && im.n === 9 && !UT.readUser(UD2, 'ko').strings['a.n'], im);
  ok('匯入：待翻譯＝沒收的＋原本就沒翻的', im.pending === 4, im);
  const bad1 = path.join(TMP, 'share', 'en.json'); fs.writeFileSync(bad1, JSON.stringify({ lang: 'en', strings: { 'a.ok': 'x' } }));
  const bad2 = path.join(TMP, 'share', 'ar.json'); fs.writeFileSync(bad2, JSON.stringify({ lang: 'ar', strings: { 'a.ok': 'x' } }));
  const bad3 = path.join(TMP, 'share', 'junk.json'); fs.writeFileSync(bad3, '[1,2]');
  ok('匯入：內建代碼、RTL、格式不對都擋', UT.importFrom(UD2, bad1, zh, en).error === 'builtin' && UT.importFrom(UD2, bad2, zh, en).error === 'rtl' && UT.importFrom(UD2, bad3, zh, en).error === 'format' && UT.importFrom(UD2, path.join(TMP, 'nope.json'), zh, en).error === 'read');
  ok('清單：listUser 列出 de／fr／ko（不收壞檔名）', (() => { fs.writeFileSync(path.join(UD, 'bad name.json'), '{}'); fs.writeFileSync(path.join(UD, '_x.json'), '{}'); const l = UT.listUser(UD).map(x => x.lang).sort().join(); return l === 'de,fr,ko'; })(), UT.listUser(UD).map(x => x.lang));

  /* ⑭ M5（2026-12-10）：譯文不能夾帶 HTML 屬性、跳出屬性的雙引號、新標籤；shell 字元不進腳本 */
  ok('M5：標籤加事件屬性擋掉', C('Press <b>{k}</b>', '<b onpointerenter="x()">{k}</b>') !== '' && C('a <b>x</b>', '<b class=x>x</b>') !== '');
  ok('M5：沒有標籤的字串不准帶雙引號、<、>', C('Save', 'Save" onmouseover="x()') !== '' && C('Save', '<img src=x onerror=x()>') !== '' && C('Save', 'a > b') !== '' && C('Save', '"') !== '');
  ok('M5：原文本來有的雙引號／尖括號／連結標籤照過', C('Say "hi" <b>{n}</b>', '말해 "hi" <b>{n}</b>') === '' && C('Go <a href="x">here</a>', '<a href="x">여기</a> 가기') === '' && C('Go <a href="x">here</a>', '<a href="y">여기</a>') !== '');
  ok('M5：單引號、&、括號等一般文字照過', C('Open', "l'ouverture & co (1)") === '');
  { const L = path.join(TMP, 'm5', 'locales'); fs.mkdirSync(L, { recursive: true });
    fs.writeFileSync(path.join(L, 'zh-TW.json'), JSON.stringify({ 'm.a': '儲存', 'm.b': '按 <b>{k}</b>', 'm.c': '好' })); fs.writeFileSync(path.join(L, 'en.json'), JSON.stringify({ 'm.a': 'Save', 'm.b': 'Press <b>{k}</b>', 'm.c': 'OK' }));
    const U = path.join(TMP, 'm5', 'user'); fs.mkdirSync(U);
    fs.writeFileSync(path.join(U, 'ko.json'), JSON.stringify({ v: 1, lang: 'ko', name: '한국어', strings: { 'm.a': '저장" onmouseover="x()', 'm.b': '<b onpointerenter="x()">{k}</b>', 'm.c': '확인', 'm.zz': '없는 키', 'm.n': 5 } }));
    const loaded = I18N.load(L, fs, path, U, (k, s2, v) => UT.checkOne(k, s2, v));
    ok('M5：讀使用者語言檔也驗——壞條目丟掉退回英文、好的留下', loaded.data.ko['m.c'] === '확인' && !('m.a' in loaded.data.ko) && !('m.b' in loaded.data.ko) && !('m.zz' in loaded.data.ko) && loaded.t('m.a', null, 'ko') === 'Save' && loaded.t('m.b', { k: 'K' }, 'ko') === 'Press <b>K</b>', loaded.data.ko);
    const loose = I18N.load(L, fs, path, U); ok('M5：沒給 check 時載入器行為不變（相容）', loose.data.ko['m.a'] === '저장" onmouseover="x()'); }
  { const SE = fs.readFileSync(path.join(__dirname, 'setup_env.js'), 'utf8'), m = SE.slice(SE.indexOf('function askpassScript'), SE.indexOf('function askpassScript') + 1400);
    ok('M5：askpass 腳本走 osascript 參數（argv），語言字串不拼進 AppleScript', /on run argv/.test(m) && /item 1 of argv/.test(m) && !/display dialog "'\s*\+/.test(m)); }
  if (process.platform === 'win32') console.log('－ M5：askpass 實跑略過（askpass 只在 macOS 用，要 /bin/sh）');   /* win71 12/11：Windows 沒 /bin/sh，反斜線路徑拼進 new Function 會 SyntaxError，整支測試中斷 */
  else { /* 實跑：把惡意字串（單引號、雙引號、$()、反引號）放進腳本，假 osascript 只印收到的參數，確認每個都原樣收到、沒有執行 */
    const cp = require('child_process'), bin = path.join(TMP, 'm5bin'); fs.mkdirSync(bin);
    const evil = "x'; touch " + path.join(TMP, 'PWNED') + "; echo '\"$(touch " + path.join(TMP, 'PWNED2') + ")`touch " + path.join(TMP, 'PWNED3') + "`";
    const SE = fs.readFileSync(path.join(__dirname, 'setup_env.js'), 'utf8'), i0 = SE.indexOf('function askpassScript'), body = SE.slice(i0, SE.indexOf('\n}\n', i0) + 3);
    const fnSrc = body.replace(/\/usr\/bin\/osascript/g, () => JSON.stringify(path.join(bin, 'osascript')).slice(1, -1));   /* 路徑會進 JS 原始碼：先跳脫 */
    fs.writeFileSync(path.join(bin, 'osascript'), '#!/bin/sh\nfor a in "$@"; do printf "[%s]\\n" "$a"; done\n', { mode: 0o755 });
    const f = new Function('fs', 'path', 'TXT', 'process', fnSrc + '\nreturn askpassScript;')(fs, path, () => evil, process)(path.join(TMP, 'm5app'));
    const out = cp.execFileSync('/bin/sh', [f], { encoding: 'utf8' });
    ok('M5：askpass 實跑——惡意語言字串原樣當參數、沒有執行任何指令', out.includes('[' + evil + ']') && !fs.existsSync(path.join(TMP, 'PWNED')) && !fs.existsSync(path.join(TMP, 'PWNED2')) && !fs.existsSync(path.join(TMP, 'PWNED3')), out.slice(0, 300)); }

  /* ⑮ S1／S2／S3 靜態（2026-12-10）：每頁有 CSP、不准行內事件屬性、導覽與開窗統一擋 */
  { const D = __dirname, pages = fs.readdirSync(D).filter(f => /\.html$/.test(f)).map(f => path.join(D, f)).concat(path.join(D, '..', 'core', 'logic_console.v3.template.html'));
    const noCsp = [], noOrder = [], weak = [];
    for (const f of pages) { const h = fs.readFileSync(f, 'utf8'), i = h.indexOf('http-equiv="Content-Security-Policy"'); if (i < 0) { noCsp.push(path.basename(f)); continue; }
      const j = h.indexOf('<script'); if (j >= 0 && j < i) noOrder.push(path.basename(f));
      const c = (h.slice(i, i + 900).match(/content="([^"]*)"/) || [])[1] || ''; if (!/script-src-attr 'none'/.test(c) || !/object-src 'none'/.test(c) || !/base-uri 'none'/.test(c) || !/script-src 'self'/.test(c)) weak.push(path.basename(f)); }
    ok('CSP：每一頁（14 頁＋指令台模板）都有，而且在第一個 <script> 之前', pages.length >= 15 && !noCsp.length && !noOrder.length, { noCsp, noOrder });
    ok("CSP：每頁都有 script-src-attr 'none'、object-src 'none'、base-uri 'none'、script-src 'self'", !weak.length, weak);
    const EV = /\son(?:click|change|input|pointer\w*|mouse\w*|key\w*|load|error|focus|blur|submit|dblclick|contextmenu|drag\w*|drop|wheel)\s*=\s*["']/, files = pages.concat(fs.readdirSync(path.join(D, 'reel')).filter(f => /\.js$/.test(f)).map(f => path.join(D, 'reel', f)), ['tlshared.js', 'keymap.js', 'tasks.js', 'commands.js', 'onboard_empty.js', 'plugin_panel.js', 'ai_replay.js'].map(f => path.join(D, f)));
    const hit = files.filter(f => EV.test(fs.readFileSync(f, 'utf8'))).map(f => path.basename(f)); ok('CSP：頁面與共用腳本沒有行內事件屬性（script-src-attr 擋掉也不會壞功能）', !hit.length, hit); }
  { const P = fs.readFileSync(path.join(__dirname, 'preview.html'), 'utf8'), M = fs.readFileSync(path.join(__dirname, 'main.js'), 'utf8');
    ok('S2：preview 錯誤訊息（j.error）進 innerHTML 前跳脫 & < > 引號', /String\(j\.error\)\.replace\(\/\^預覽資料產生失敗[^\n]*\.replace\(\/\[&<>"'\]\/g/.test(P) && !/\+ j\.error\.replace\(/.test(P));
    const w = M.slice(M.indexOf("app.on('web-contents-created', (_e, wc) => {"), M.indexOf("app.on('web-contents-created', (_e, wc) => {") + 900);
    ok('S3：所有 webContents 統一擋 will-navigate、開新視窗只走 openExt（https）', /wc\.on\('will-navigate'/.test(w) && /wc\.setWindowOpenHandler\(\(\{ url \}\) => \{ openExt\(url\)/.test(w));
    ok('S3：專案設定頁／終端機開外部連結改走 openExt（不再放 http）', !/setWindowOpenHandler\(\(\{ url \}\) => \{ if \(\/\^https\?:/.test(M) && !/shell\.openExternal\(url\); return \{ action: 'deny' \}/.test(M)); }

  /* ⑬ main.js 靜態 */
  const M = fs.readFileSync(path.join(__dirname, 'main.js'), 'utf8');
  ok('main：bridge 與 app 兩條通道都有 uitrans', (M.match(/cmd === 'uitrans'\) return utCmd\(a\)/g) || []).length === 2);
  ok('main：使用者語言檔在 HOME/locales，載入時一起讀', /USER_LOC_DIR = path\.join\(HOME, 'locales'\)/.test(M) && /load\(LOCALES_DIR, fs, path, USER_LOC_DIR, /.test(M));
  ok('main：翻譯走 SCHED', /SCHED\.run\(\{ id: 'uitrans'/.test(M));
  ok('main：選單語言清單接使用者語言＋AI 翻譯入口', /LOC\.user \|\| \[\]\)\.map\(c => \[c, \(LOC\.names/.test(M) && /menu\.langAi/.test(M));

  fs.rmSync(TMP, { recursive: true, force: true });
  const bad = R.filter(r => !r.ok);
  console.log((bad.length ? '✗ ' : '✓ ') + 'uitranstest ' + (R.length - bad.length) + '/' + R.length);
  process.exit(bad.length ? 1 : 0);
})().catch(e => { console.error(e); try { fs.rmSync(TMP, { recursive: true, force: true }); } catch (x) {} process.exit(1); });
