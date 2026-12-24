/* AI 記憶第 1 期端對端（真 Electron App＋假 Claude CLI；Electron 名額用 eslot.sh；空白專案複本、隔離 HOME、EDITDESK_MEMTEST 旗標，不連真 AI）：
   面板（開／空狀態／新增／就地改／範圍／刪除／復原／總開關／清除兩段確認）→ AI 用 cli.js memory add 寫入 → App 出「已記住」小卡（首次告知、撤銷、修改）
   → 規則帶進系統提示 → 面板改了規則下一句補「［我的規則有更新］」→ 總開關關＝AI 寫入被擋＋提示說明 → 窄欄不撐版 → 截圖。
   用法：node tests/test_aimem_e2e.js；截圖放 AIMEM_SHOTS（預設 _build/aimem1_shots）。 */
const fs = require('fs'), path = require('path'), os = require('os'), http = require('http'), { spawn, execFileSync } = require('child_process');
const ROOT = path.join(__dirname, '..'), MAIN = path.join(os.homedir(), 'Developer', 'wuling_select'), ESLOT = path.join(MAIN, '_build', 'eslot.sh'), WHO = 'aimem1-e2e';
const SHOTS = process.env.AIMEM_SHOTS || path.join(ROOT, '_build', 'aimem1_shots'); fs.mkdirSync(SHOTS, { recursive: true });
const R = []; const ok = (n, c, x) => { R.push([n, !!c]); console.log((c ? 'PASS ' : 'FAIL ') + n + (c ? '' : '  ' + String(typeof x === 'string' ? x : JSON.stringify(x)).slice(0, 400))); };
const sleep = ms => new Promise(r => setTimeout(r, ms));
let app = null, slot = false, H = '';
function cleanup() { try { if (app) app.kill('SIGTERM'); } catch (e) {} if (slot) { try { execFileSync(ESLOT, ['put', WHO]); } catch (e) {} slot = false; } if (H) { try { fs.rmSync(H, { recursive: true, force: true }); } catch (e) {} } }
process.on('SIGINT', () => { cleanup(); process.exit(130); });
(async () => {
  const src = path.join(MAIN, 'projects', '20261121_空白專案'); if (!fs.existsSync(src)) { console.log('SKIP 找不到空白專案複本來源 ' + src); return process.exit(0); }
  console.log('等 Electron 名額…'); execFileSync(ESLOT, ['get', WHO], { stdio: 'inherit', timeout: 3600000 }); slot = true;
  H = fs.mkdtempSync(path.join(os.tmpdir(), 'aimem_e2e_')); const proj = path.join(H, 'proj'), bin = path.join(H, 'bin'); fs.mkdirSync(path.join(H, 'logs')); fs.mkdirSync(bin);
  fs.cpSync(src, proj, { recursive: true }); for (const n of ['claude', 'codex']) fs.writeFileSync(path.join(bin, n), '#!/bin/sh\nexit 0\n', { mode: 0o755 });
  const flog = path.join(H, 'fake.log'), rules = path.join(H, 'memory', 'rules.json');
  const env = Object.assign({}, process.env, { HOME: H, CFFIXED_USER_HOME: H, EDITDESK_HOME: H, EDITDESK_ZONE: ROOT, EDITDESK_PROJECT: proj, EDITDESK_LAYOUT: process.env.AIMEM_LAYOUT || 'talk', EDITDESK_MEMTEST: '1', EDITDESK_NOEXT: '1', EDITDESK_NOEXT_: '1', EDITDESK_WIN: '1600x950',
    EDITDESK_TEST_CHAT_CLI: path.join(ROOT, 'desktop', 'fixtures', 'fake_claude.js'), FAKE_CLAUDE_LOG: flog, PATH: bin + path.delimiter + process.env.PATH });
  app = spawn(path.join(ROOT, 'desktop', 'node_modules', '.bin', 'electron'), [path.join(ROOT, 'desktop')], { env, stdio: ['ignore', fs.openSync(path.join(H, 'run.out'), 'w'), 2] });
  const ready = path.join(H, 'logs', 'memtest_ready.json'); const t0 = Date.now(); while (!fs.existsSync(ready) && Date.now() - t0 < 150000) await sleep(500);
  ok('app up with project', fs.existsSync(ready), fs.existsSync(path.join(H, 'run.out')) ? fs.readFileSync(path.join(H, 'run.out'), 'utf8').slice(-400) : '');
  if (!fs.existsSync(ready)) throw new Error('app not ready');
  await sleep(2500);
  const hook = fs.readFileSync(path.join(H, 'logs', 'ai_hooks.json'), 'utf8'), m = /127\.0\.0\.1:(\d+)\/ai\/\w+\?t=([0-9a-f]+)/.exec(hook);
  const post = (p, body) => new Promise((res, rej) => { const d = Buffer.from(JSON.stringify(body || {})); const q = http.request({ host: '127.0.0.1', port: m[1], path: p + '?t=' + m[2], method: 'POST', headers: { 'content-length': d.length } }, r => { let b = ''; r.on('data', x => b += x); r.on('end', () => { try { res(JSON.parse(b)); } catch (e) { rej(new Error(b.slice(0, 200))); } }); }); q.on('error', rej); q.end(d); });
  const P = body => post('/cmd/memtest', body), js = async code => { const r = await P({ js: code }); if (!r.ok) throw new Error(r.error); return r.v; };
  const R_ = () => { try { return JSON.parse(fs.readFileSync(rules, 'utf8')); } catch (e) { return null; } }, flogT = () => { try { return fs.readFileSync(flog, 'utf8'); } catch (e) { return ''; } };
  const waitFor = async (fn, ms) => { const t = Date.now(); while (Date.now() - t < (ms || 20000)) { const v = await fn(); if (v) return v; await sleep(250); } return null; };
  const shot = async n => { await sleep(350); const r = await P({ shot: path.join(SHOTS, n) }); return r.ok; };
  const click = sel => js(`(()=>{const e=document.querySelector(${JSON.stringify(sel)}); if(!e) return false; e.click(); return true})()`);
  const setVal = (sel, v) => js(`(()=>{const e=document.querySelector(${JSON.stringify(sel)}); e.value=${JSON.stringify(v)}; e.dispatchEvent(new Event('input',{bubbles:true})); return true})()`);
  const key = (sel, k) => js(`(()=>{const e=document.querySelector(${JSON.stringify(sel)}); e.dispatchEvent(new KeyboardEvent('keydown',{key:${JSON.stringify(k)},bubbles:true,cancelable:true})); return true})()`);
  const mem = () => js('window.__mem()');

  /* 面板 */
  const view = await js('window.__chatView && window.__chatView()'); ok('右欄對話模式開著', view && view.chatOn, view);
  const bk = await js(`(()=>{const b=document.getElementById('memBtn'); if(!b) return null; const r=b.getBoundingClientRect(); return {label:b.getAttribute('aria-label'), want:LC.t('mem.title'), pressed:b.getAttribute('aria-pressed'), w:r.width, h:r.height, hidden:b.offsetParent===null}})()`);
  ok('頂列有書籤鈕（aria-label、未按下、命中區夠大）', bk && bk.label === bk.want && bk.pressed === 'false' && bk.w >= 24 && bk.h >= 24 && !bk.hidden, bk);
  await click('#memBtn'); await waitFor(async () => (await mem()).open, 3000);
  let s0 = await mem(); ok('面板開：空狀態、計數 0／40', s0.open && s0.rows === 0 && /^0.40/.test(s0.count) && await js(`!!document.querySelector('#memList .mempty')`), s0);
  ok('面板：說明收在小問號（預設收起、點開才顯示）', await js(`document.getElementById('memNote').hidden===true`) && (await click('#memHelp'), await js(`document.getElementById('memNote').hidden===false && document.getElementById('memHelp').getAttribute('aria-expanded')==='true'`)));
  await shot('aimem_panel_help_zh.png'); await click('#memHelp');
  await setVal('#memIn', '字幕一律放在畫面上方'); await js(`document.getElementById('memScope').value='reel'`); await click('#memAddBtn');
  await waitFor(async () => (await mem()).rows === 1, 4000); const f1 = R_();
  ok('面板新增：列出、檔案寫入（manual、範圍 reel）', f1 && f1.rules.length === 1 && f1.rules[0].src === 'manual' && f1.rules[0].scope === 'reel' && f1.rules[0].text === '字幕一律放在畫面上方', f1);
  await setVal('#memIn', '配樂進來之前先留一秒安靜'); await js(`document.getElementById('memScope').value='all'`); await click('#memAddBtn'); await waitFor(async () => (await mem()).rows === 2, 4000);
  ok('面板：兩條、依主題分組（都是「其他」一組）', (m2 => m2.rows === 2 && m2.groups.length === 1)(await mem()), await mem());
  /* 就地改 */
  await click('#memList .mr .tx'); await sleep(300); ok('點字就地改（出現輸入框且有焦點）', await js(`(()=>{const i=document.querySelector('#memList input.ed');return !!i && document.activeElement===i})()`));
  await js(`(()=>{const i=document.querySelector('#memList input.ed'); i.value='字幕一律放在畫面上方三分之一處'; return true})()`); await key('#memList input.ed', 'Enter'); await waitFor(() => (R_().rules.some(r => /三分之一/.test(r.text))), 4000);
  ok('就地改：Enter 存檔', R_().rules.some(r => r.text === '字幕一律放在畫面上方三分之一處'));
  await click('#memList .mr .tx'); await sleep(200); await key('#memList input.ed', 'Escape'); await sleep(300); ok('就地改：Esc 取消、面板仍開著', (await mem()).open && !(await js(`!!document.querySelector('#memList input.ed')`)));
  /* 範圍鈕 */
  const before = R_().rules.find(r => /三分之一/.test(r.text)).scope; await click('#memList .mr .chip'); await sleep(500); const after = R_().rules.find(r => /三分之一/.test(r.text)).scope;
  ok('範圍鈕輪替 reel → talk', before === 'reel' && after === 'talk', [before, after]); await click('#memList .mr .chip'); await click('#memList .mr .chip'); await sleep(500); ok('範圍鈕再兩下回 reel', R_().rules.find(r => /三分之一/.test(r.text)).scope === 'reel');
  /* 開關／刪除／復原 */
  await click('#memList .mr .sw'); await sleep(500); ok('單條開關關掉', R_().rules.filter(r => !r.on).length === 1); await click('#memList .mr .sw'); await sleep(400);
  const nDel = R_().rules.length; await click('#memList .mr .ib'); await sleep(500); ok('刪除一條', R_().rules.length === nDel - 1);
  ok('復原鈕可按', await js(`!document.getElementById('memUndo').disabled`)); await click('#memUndo'); await sleep(500); ok('復原：刪掉的回來', R_().rules.length === nDel);
  await shot('aimem_panel_rules_zh.png');

  /* AI 寫入 → 小卡（先把面板關掉） */
  await js(`document.getElementById('memClose').click()`); await sleep(300); ok('關閉面板、焦點回書籤鈕', !(await mem()).open && await js(`document.activeElement===document.getElementById('memBtn')`));
  const sent = await P({ send: 'MEMTEST記住：鉤子剪到三秒內，問句講完就切｜reel｜hook' }); ok('送出對話（假 CLI）', sent.send && sent.send.ok, sent);
  const card1 = await waitFor(() => js(`!!document.querySelector('.memc')`), 25000); ok('AI 寫入成功後 App 出「已記住」小卡', card1);
  await waitFor(async () => !(await P({})).busy, 15000);
  const cardTxt = await js(`document.querySelector('.memc .bd').innerText`); ok('小卡文字＝已記住：…，首次附「只存在這台電腦」告知', /^已記住：鉤子剪到三秒內，問句講完就切/.test(cardTxt) && /只存在這台電腦/.test(cardTxt), cardTxt);
  const fa = R_(); const ai1 = fa.rules.find(r => /鉤子剪到三秒/.test(r.text)); ok('檔案：來源 taught、範圍 reel、主題 hook；told=true', ai1 && ai1.src === 'taught' && ai1.scope === 'reel' && ai1.topic === 'hook' && fa.told === true, fa);
  ok('假 CLI 記到 mem 0｜ok；AI 的話在寫入成功之後', /mem 0｜ok r_/.test(flogT()) && (await js(`[...document.querySelectorAll('.bub.ai')].some(b=>/我會記住：鉤子剪到三秒內/.test(b.innerText))`)));
  ok('系統提示：第一次開對話時已帶規則段（面板先前手動新增的）', /memctx 使用者的規則（\d+ 條）/.test(flogT()) && /配樂進來之前先留一秒安靜/.test(flogT()), flogT().split('\n').filter(l => /memctx/.test(l)));
  ok('系統提示：範圍＝目前版面（talk 版面不帶 reel 規則）', !/memctx[^\n]*字幕一律放在畫面上方/.test(flogT()) || process.env.AIMEM_LAYOUT === 'reel');
  await shot('aimem_card_zh.png');
  /* 撤銷 */
  await click('.memc .ab button:first-child'); await sleep(700); ok('小卡〔撤銷〕：規則從檔案刪掉', !R_().rules.some(r => /鉤子剪到三秒/.test(r.text)));
  ok('小卡撤銷後顯示「已撤銷」、按鈕消失', await js(`(()=>{const c=document.querySelector('.memc');return /^已撤銷：/.test(c.querySelector('.bd').innerText) && c.querySelectorAll('.ab button').length===0 && c.classList.contains('gone')})()`));
  await shot('aimem_card_undone_zh.png');
  /* 第二次記＋修改 */
  await P({ send: 'MEMTEST記住：每次字卡停留不超過兩秒｜all｜card' }); await waitFor(() => js(`document.querySelectorAll('.memc').length===2`), 25000); await waitFor(async () => !(await P({})).busy, 15000);
  ok('第二張小卡不再重複告知（只有第一次）', await js(`document.querySelectorAll('.memc')[1].querySelector('small')===null`));
  await js(`(()=>{const all=[...document.querySelectorAll('.memc')]; const c=all[1]; c.querySelectorAll('.ab button')[1].click(); return true})()`); await sleep(400);
  ok('小卡〔修改〕：就地輸入框、有焦點', await js(`(()=>{const i=document.querySelectorAll('.memc')[1].querySelector('input');return !!i && document.activeElement===i})()`));
  await js(`(()=>{const i=document.querySelectorAll('.memc')[1].querySelector('input'); i.value='字卡停留一秒半就好'; return true})()`); await js(`(()=>{const i=document.querySelectorAll('.memc')[1].querySelector('input'); i.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true})); return true})()`);
  await waitFor(() => R_().rules.some(r => r.text === '字卡停留一秒半就好'), 4000); await sleep(400);
  ok('小卡修改：檔案更新、卡片顯示「已改成」', R_().rules.some(r => r.text === '字卡停留一秒半就好') && await js(`/^已改成：字卡停留一秒半就好/.test(document.querySelectorAll('.memc')[1].querySelector('.bd').innerText)`));
  /* 規則更新前綴 */
  await click('#memBtn'); await sleep(500); await click('#memList .mr .sw'); await sleep(500); await js(`document.getElementById('memClose').click()`); const logN = flogT().split('\n').length;
  await P({ send: '你好' }); await waitFor(async () => !(await P({})).busy && /user ［我的規則有更新/.test(flogT()), 20000); const tail = flogT().split('\n').slice(logN - 1).join('\n');
  ok('面板改了規則 → 下一句前面補「［我的規則有更新…］」並附全部規則', /user ［我的規則有更新，以下是現在的全部規則/.test(tail) && /使用者的規則（\d+ 條）/.test(tail), tail.slice(0, 300));
  await P({ send: '再問一句' }); await waitFor(async () => !(await P({})).busy, 15000); await sleep(500);
  ok('沒再改就不重複補', !/user ［我的規則有更新[^\n]*⏎?[\s\S]*再問一句/.test(flogT().split('\n').filter(l => /^user /.test(l)).slice(-1)[0] || '') && !/^user ［我的規則有更新/.test(flogT().split('\n').filter(l => /^user /.test(l)).slice(-1)[0] || ''));
  /* 總開關 */
  await click('#memBtn'); await sleep(400); await click('#memOn'); await sleep(600); const fo = R_();
  ok('總開關關：檔案 on=false、面板提示「已關閉」、清單變淡', fo.on === false && await js(`!document.getElementById('memOff').hidden && document.getElementById('mem').classList.contains('off') && document.getElementById('memOn').getAttribute('aria-checked')==='false'`), fo.on);
  await shot('aimem_panel_off_zh.png');
  const cliAdd = await post('/cmd/memory', { op: 'add', text: '關著時 AI 想記', scope: 'all', topic: 'other', src: 'said' }); ok('總開關關：AI 新增被擋（code off），檔案沒變', cliAdd.ok === false && cliAdd.code === 'off' && !R_().rules.some(r => /關著時/.test(r.text)), cliAdd);
  await js(`document.getElementById('memClose').click()`); await P({ send: '關著時的一句' }); await waitFor(async () => !(await P({})).busy && /user ［我的規則有更新：總開關已關/.test(flogT()), 20000);
  ok('總開關關：下一句前綴告知不要記、不要問', /user ［我的規則有更新：總開關已關/.test(flogT()));
  await click('#memBtn'); await sleep(300); await click('#memOn'); await sleep(600); ok('總開關再打開', R_().on === true);
  /* 清除兩段確認 */
  await click('#memClear'); await sleep(300); ok('清除全部：第一下只改成「再按一次清除」，檔案不動', R_().rules.length > 0 && await js(`document.getElementById('memClear').textContent===LC.t('mem.clear_sure')`));
  await click('#memClear'); await sleep(600); ok('清除全部：第二下才清空', R_().rules.length === 0 && (await mem()).rows === 0);
  /* 太長 */
  await setVal('#memIn', '甲'.repeat(80)); await click('#memAddBtn'); await sleep(500); ok('面板：80 字剛好可以', R_().rules.length === 1);
  const longR = await post('/cmd/memory', { op: 'add', text: '乙'.repeat(81) }); ok('AI 寫 81 字被擋（long）並說明', !longR.ok && longR.code === 'long' && /80 字/.test(longR.error), longR);
  /* 版面：窄欄不撐版（面板與小卡） */
  await js(`window.APP.call('side_w',{w:340})`); await sleep(800);
  const ov = await js(`(()=>{const b=document.getElementById('mem'), l=document.getElementById('memList'); const bad=[...b.querySelectorAll('*')].filter(e=>{const r=e.getBoundingClientRect(); return r.width>0 && (r.right>b.getBoundingClientRect().right+1 || r.left<b.getBoundingClientRect().left-1)}).map(e=>e.className||e.tagName); return {sw:l.scrollWidth,cw:l.clientWidth,bad,w:innerWidth}})()`);
  ok('窄欄（約 340px）面板沒有橫向溢出', ov.sw <= ov.cw + 1 && ov.bad.length === 0, ov); await shot('aimem_panel_narrow_zh.png');
  await js(`document.getElementById('memClose').click()`); await sleep(300); await shot('aimem_chat_narrow_zh.png');
  const cov = await js(`(()=>{const m=document.getElementById('msgs'); return {sw:m.scrollWidth,cw:m.clientWidth}})()`); ok('窄欄對話區（含小卡）沒有橫向溢出', cov.sw <= cov.cw + 1, cov);
  await js(`window.APP.call('side_w',{w:600})`); await sleep(500);
  /* 英文介面：字串較長，量一次溢出（換 LC 語言＝直接用 en 文字覆蓋面板字串，不重載） */
  /* 英文／日文介面：字串較長，窄欄量溢出、截圖（lang_set 會重載右欄；AI 寫入的小卡由主程序的對話紀錄重播） */
  for (const [txt, sc, tp] of [['Hook under three seconds, cut as soon as the question ends', 'reel', 'hook'], ['Leave one second of silence before the music comes in', 'all', 'music']]) await post('/cmd/memory', { op: 'add', text: txt, scope: sc, topic: tp, src: 'said' });
  for (const lang of ['en', 'ja']) {
    await js(`window.APP.call('lang_set',{lang:${JSON.stringify(lang)}})`); const up = await waitFor(async () => { try { return await js(`document.documentElement.lang===${JSON.stringify(lang)} && !!window.__mem && document.querySelectorAll('.memc').length>=0`); } catch (e) { return false; } }, 20000); await sleep(1500);
    ok(lang + '：右欄重載後換成該語言', up);
    await js(`window.APP.call('side_w',{w:340})`); await sleep(700);
    await click('#memBtn'); await sleep(600); await click('#memHelp'); await sleep(300);
    const o2 = await js(`(()=>{const b=document.getElementById('mem'), br=b.getBoundingClientRect(), l=document.getElementById('memList'); const bad=[...b.querySelectorAll('*')].filter(e=>{const r=e.getBoundingClientRect(); return r.width>0 && !e.hidden && (r.right>br.right+1 || r.left<br.left-1)}).map(e=>(e.id||e.className||e.tagName)+':'+e.textContent.slice(0,20)); return {sw:l.scrollWidth,cw:l.clientWidth,bad,title:b.querySelector('.mh b').textContent,foot:document.getElementById('memCnt').textContent,mw:b.scrollWidth,bw:b.clientWidth}})()`);
    ok(lang + '：窄欄面板沒有溢出、標題與計數是該語言', o2.sw <= o2.cw + 1 && o2.bad.length === 0 && o2.mw <= o2.bw + 1 && (lang === 'en' ? /remembers/.test(o2.title) && /of 40/.test(o2.foot) : /覚えて/.test(o2.title) && /件/.test(o2.foot)), o2);
    await shot('aimem_panel_help_' + lang + '.png'); await click('#memClear'); await sleep(300); await shot('aimem_panel_clear_' + lang + '.png');
    const o3 = await js(`(()=>{const f=document.querySelector('#mem .mfoot'); return {sw:f.scrollWidth,cw:f.clientWidth,h:f.getBoundingClientRect().height}})()`); ok(lang + '：「再按一次清除」時頁尾不溢出', o3.sw <= o3.cw + 1, o3);
    await js(`document.getElementById('memClose').click()`); await sleep(400); await shot('aimem_chat_card_' + lang + '.png');
    const o4 = await js(`(()=>{const m=document.getElementById('msgs'); const c=[...document.querySelectorAll('.memc')].pop(); return {sw:m.scrollWidth,cw:m.clientWidth,card:c?c.innerText.slice(0,80):null}})()`); ok(lang + '：對話小卡不溢出且是該語言', o4.sw <= o4.cw + 1 && o4.card && (lang === 'en' ? /^Remembered:/.test(o4.card) : /^覚えました：/.test(o4.card)), o4);
    await js(`window.APP.call('side_w',{w:600})`); await sleep(400);
  }
  await js(`window.APP.call('lang_set',{lang:'zh'})`); await sleep(1500);
  ok('專案檔沒被動到：project.json 仍可解析', !!JSON.parse(fs.readFileSync(path.join(proj, 'project.json'), 'utf8')));
  ok('規則檔 schema', R_().schema === 'atro.memory/1');
})().catch(e => { console.error('CRASH', e); R.push(['crash', false]); }).finally(() => { cleanup(); const bad = R.filter(r => !r[1]); console.log('\n' + (R.length - bad.length) + '/' + R.length + ' passed'); process.exit(bad.length ? 1 : 0); });
