/* langpick 測試：第一次啟動選語言（desktop/boot.html langPick＋main.js LANG_NEED）。node desktop/langpicktest.js [截圖資料夾]
   每個情境開一次真的 Electron（EDITDESK_BOOTTEST=lang）；CFFIXED_USER_HOME＋EDITDESK_HOME 都指向暫存資料夾，不碰真實 ~/Library。 */
'use strict';
const fs = require('fs'), os = require('os'), path = require('path'), { spawnSync } = require('child_process');
const shots = process.argv[2] ? path.resolve(process.argv[2]) : '';
const EL = path.join(__dirname, 'node_modules', '.bin', 'electron');
let fail = 0; const ok = (c, m) => { if (!c) fail++; console.log((c ? '✓ ' : '✗ ') + m); };
const wsProj = path.join(__dirname, '..', 'projects'), projBefore = new Set(fs.existsSync(wsProj) ? fs.readdirSync(wsProj) : []);   /* 測試會自動開空白專案，結束時把這次新長出來的刪掉 */
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'langpick-'));
function run(name, o) {   /* o: { home(EDITDESK_HOME；沒給＝用 CFFIXED 的 appData)、fixed(CFFIXED_USER_HOME)、act、sys、pick(EDITDESK_LANGPICK)、shot } */
  const fixed = o.fixed || path.join(tmp, name + '_fx'); fs.mkdirSync(fixed, { recursive: true });
  const env = Object.assign({}, process.env, { CFFIXED_USER_HOME: fixed, EDITDESK_BOOT: 'show', EDITDESK_BOOTTEST: 'lang', EDITDESK_LANGACT: o.act || 'none', EDITDESK_SYSLANG: o.sys || '', EDITDESK_BOOT_SECS: '60' });
  env.EDITDESK_PROJECTS = path.join(tmp, 'projects');   /* 測試會自動開空白專案，放暫存、不要建在工作區 */
  delete env.EDITDESK_LAYOUT; delete env.EDITDESK_PROJECT; delete env.EDITDESK_PROJECTS;
  if (o.home) env.EDITDESK_HOME = o.home; else delete env.EDITDESK_HOME;
  if (o.pick) env.EDITDESK_LANGPICK = '1'; else delete env.EDITDESK_LANGPICK;
  if (o.shot && shots) { env.EDITDESK_BOOT_SHOTS = shots; env.EDITDESK_LANGSHOT = o.shot; }
  spawnSync(EL, [__dirname], { env, stdio: 'ignore', timeout: 120000 });
  const home = o.home || path.join(fixed, 'Library', 'Application Support', 'Atro');
  try { return JSON.parse(fs.readFileSync(path.join(home, 'logs', 'langtest.json'), 'utf8')); } catch (e) { return { error: 'no result ' + home }; }
}
const realAtro = path.join(os.homedir(), 'Library', 'Application Support', 'Atro'); const realBefore = fs.existsSync(realAtro) ? fs.statSync(realAtro).mtimeMs : 0;

{ /* ①② 全新 HOME：出現、依系統語言預選日文、三語各用自己的字、AI 翻譯提示＋小問號；選英文→記住、起始畫面英文；第二次不出現 */
  const h = path.join(tmp, 'h1'), r = run('a1', { home: h, pick: true, sys: 'ja', act: 'pick:en', shot: 'langpick_en' });
  ok(!r.error, '① 執行無錯 ' + (r.error || '')); const L = r.lang0 || {};
  ok(r.first && r.first.picker, '① 第一次啟動出現選語言');
  ok((L.cards || []).map(c => c.name).join('|') === '繁體中文|English|日本語', '① 三個語言各用自己的語言寫');
  ok(L.cur === 'ja' && (L.cards || []).find(c => c.on).l === 'ja' && (L.cards || []).find(c => c.sys).l === 'ja', '① 依系統語言（ja）預先選好並標示');
  ok(L.aiVisible && /Claude Code/.test(L.ai || '') && /Codex/.test(L.ai || ''), '① 提示：登入 AI CLI 後可請 AI 翻譯介面（日文）');
  ok(/今後のバージョン/.test(L.help || '') && L.helpAria, '① 小問號說明與無障礙名稱');
  ok(/他の言語/.test(L.other || ''), '① 「其他語言（用 AI 翻譯）」入口');
  ok(r.afterPick && !r.afterPick.picker && r.afterPick.ls === 'en', '① 按一下就套用：選完進模式選擇、localStorage 記住 en');
  ok(r.afterPick && /interface/i.test(r.afterPick.title), '① 選英文後起始畫面是英文：' + (r.afterPick || {}).title);
  ok((r.settings || {}).lang === 'en', '① settings.json 記住 lang=en');
  const r2 = run('a2', { home: h, pick: true, sys: 'ja' });
  ok(r2.first && !r2.first.picker && /interface/i.test(r2.first.title) && r2.first.ls === 'en', '② 第二次啟動不再出現，且仍是英文');
}
{ /* ③ 舊使用者（已有 settings.json、沒有 lang）不跳 */
  const h = path.join(tmp, 'h3'); fs.mkdirSync(h, { recursive: true }); fs.writeFileSync(path.join(h, 'settings.json'), JSON.stringify({ recent: [], theme: 'dark' }));
  const r = run('a3', { home: h, pick: true });
  ok(r.first && !r.first.picker && /要進入哪個介面/.test(r.first.title), '③ 已有 settings.json 的舊使用者不跳、維持中文');
}
{ /* ④ 從「剪輯指令台」搬過來的舊使用者不跳（真走 home_migrate，CFFIXED 指到暫存） */
  const fx = path.join(tmp, 'fx4'), old = path.join(fx, 'Library', 'Application Support', '剪輯指令台'); fs.mkdirSync(old, { recursive: true }); fs.writeFileSync(path.join(old, 'settings.json'), '{}');
  const r = run('a4', { fixed: fx });
  ok(!r.error && r.need === false && r.first && !r.first.picker, '④ 舊「剪輯指令台」搬移後不跳');
}
{ /* ⑤ 真新裝（沒有任何資料夾、不靠 EDITDESK_HOME）會跳 */
  const r = run('a5', { fixed: path.join(tmp, 'fx5'), sys: 'zh' });
  ok(!r.error && r.need === true && r.first && r.first.picker, '⑤ 真新裝（status＝fresh）會跳選語言');
}
{ /* ⑥ 「其他語言」按了：套用目前選的語言、進入後開系統設定 */
  const h = path.join(tmp, 'h6'), r = run('a6', { home: h, pick: true, sys: 'zh', act: 'other:zh' });
  ok(r.afterPick && !r.afterPick.picker && (r.settings || {}).lang === 'zh' && r.otherOpened === true, '⑥ 其他語言：先記住目前語言、進入後帶去系統設定');
}
{ /* ⑦ 三語截圖（選語言＋選完後的起始畫面） */
  for (const l of ['zh', 'en', 'ja']) { const r = run('s' + l, { home: path.join(tmp, 'hs' + l), pick: true, sys: l, act: 'pick:' + l, shot: 'langpick_' + l }); ok(!r.error && r.afterPick && !r.afterPick.picker, '⑦ ' + l + ' 截圖：' + ((r.afterPick || {}).title || r.error)); }
}
ok((fs.existsSync(realAtro) ? fs.statSync(realAtro).mtimeMs : 0) === realBefore, '真實 ~/Library/Application Support/Atro 沒被動到');
fs.rmSync(tmp, { recursive: true, force: true });
try { for (const n of fs.readdirSync(wsProj)) if (!projBefore.has(n)) fs.rmSync(path.join(wsProj, n), { recursive: true, force: true }); if (!projBefore.size && !fs.readdirSync(wsProj).length) fs.rmdirSync(wsProj); } catch (e) {}
console.log(fail ? '失敗 ' + fail + ' 項' : '全部通過'); process.exit(fail ? 1 : 0);
