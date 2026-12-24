/* test_dropfix_ui.js —— dropfix（0.7.0-77 起）：把素材拖進各頁
   ① 空白訪談頁：資料夾／影片＋錄音 → import_drop（先確認素材對應）；只有影片照舊；按取消回到清單
   ② 專案設定頁：放開 → bridge 的 import_drop 真的接到 importDrop；開不成要顯示原因，取消不顯示
   ③ 靜態檢查：專案設定頁叫的每個指令，bridge 都要有接（這次就是漏接）
   ④ 起始畫面：拖檔案＝提示先選訪談，停止自動進入
   抽原始碼跑（不開 Electron）。用法：node tests/test_dropfix_ui.js */
'use strict';
const assert = require('assert'), fs = require('fs'), path = require('path'), ROOT = path.join(__dirname, '..'), rd = f => fs.readFileSync(path.join(ROOT, f), 'utf8');
const MAIN = rd('desktop/main.js'), PREV = rd('desktop/preview.html'), ONB = rd('desktop/onboard_empty.js'), CON = rd('core/logic_console.v3.template.html'), BOOT = rd('desktop/boot.html');
const cut = (s, a, b) => { const i = s.indexOf(a); assert(i >= 0, '找不到 ' + a); const j = s.indexOf(b, i); assert(j > i, '找不到 ' + b); return s.slice(i, j); };
const V1 = '/s/CAM_1.mp4', V2 = '/s/CAM_2.MOV', WAV = '/s/MIX.wav', DIR = '/s/一場訪談';
const handler = cut(MAIN, "ipcMain.handle('bridge',", '\nasync function pickDialog(');
const fakeWin = () => { const L = {}; return { L, addEventListener: (t, f) => { (L[t] = L[t] || []).push(f); }, fire: (t, e) => L[t].forEach(f => f(e)) }; };
const dragEv = paths => ({ prevented: false, preventDefault() { this.prevented = true; }, dataTransfer: { types: ['Files'], files: paths.map(p => ({ p })), dropEffect: '' } });
const tick = () => new Promise(r => setTimeout(r, 0));

(async () => {
  /* ① obStart */
  const kinds = PREV.match(/^const (AUD_RE|VID_RE)\b.*$/gm) || []; const kind = cut(PREV, 'const kindOfPath =', '\n');
  const src = kinds.filter(x => !x.includes('kindOfPath')).join('\n') + '\n' + kind + '\n' + cut(PREV, 'async function obStart(', '\nasync function addMedia(');
  const start = async (paths, ret) => { const c = []; const window = { APP: { call: async (cmd, a) => { c.push([cmd, a]); return cmd === 'import_drop' ? ret : { ok: true }; } } };
    const r = await new Function('window', 'LC', 'toast', 'loadSlots', 'boot', 'buildBin', src + '\nreturn obStart;')(window, { t: k => k }, () => {}, async () => {}, async () => {}, async () => {})(paths); return { r, c }; };
  for (const ps of [[DIR], [V1, V2, WAV], [WAV], [DIR, V1]]) { const o = await start(ps, { ok: true }); assert.deepStrictEqual(o.c, [['import_drop', { paths: ps }]], ps.join()); assert.strictEqual(o.r.ok, true); }
  { const o = await start([V1, V2]); assert(!o.c.some(x => x[0] === 'import_drop'), '只有影片＝照舊加進目前專案'); assert.deepStrictEqual(o.c[0], ['cam_set', { add: [V1, V2] }]); assert.strictEqual(o.r.ok, true); }
  assert.deepStrictEqual((await start([DIR], { canceled: true })).r, { canceled: true }); assert.strictEqual((await start([DIR], { error: '沒有影音檔' })).r.error, '沒有影音檔');
  /* go()：取消／忙碌＝回到清單；失敗＝說原因 */
  const go = async ret => { const st = { busy: false, err: '', warn: null }; let n = 0; await new Function('st', 'o', 'render', 't', cut(ONB, '    async function go(paths) {', '    async function load(') + '\nreturn go;')(st, { add: async () => ret }, () => n++, (k, p) => k + ':' + p.msg)([DIR]); return Object.assign(st, { n }); };
  for (const r of [{ canceled: true }, { busy: true }]) { const st = await go(r); assert.strictEqual(st.busy, false, '取消後不能停在「加入中」'); assert.strictEqual(st.err, ''); assert.strictEqual(st.n, 2); }
  { const st = await go({ error: 'X' }); assert.strictEqual(st.busy, false); assert.strictEqual(st.err, 'onboard.empty.fail:X'); }

  /* ② 專案設定頁 → bridge → importDrop */
  let fn = null; const got = []; let ret = { ok: true };
  new Function('ipcMain', 'AI', 'AI_BLOCK', 'TUT', 'LOCUI', 'expBlock', 'aiSkip', 'cmdDispatch', 'importDrop', 'log', handler)({ handle: (n, f) => { if (n === 'bridge') fn = f; } }, { state: 'idle' }, new Set(), {}, { t: k => k }, () => null, () => {}, () => {}, async p => { got.push(p); return ret; }, () => {});
  const page = async paths => { const w = fakeWin(), cls = new Set(), el = { className: '', textContent: '', setAttribute() {} }, timers = [];
    w.WULING_BRIDGE = { pathOf: f => f.p, call: (c, a) => fn(null, c, a) };
    const document = { createElement: () => el, head: { append() {} }, body: { append() {}, classList: { add: x => cls.add(x), remove: x => cls.delete(x) } } };
    new Function('window', 'document', 'T', 'Bridge', 'setTimeout', 'clearTimeout', cut(CON, "    if (!window.WULING_BRIDGE || !window.WULING_BRIDGE.pathOf) return;", '\n  })();'))(w, document, () => ({ dropNew: '放開就開新專案' }), { call: (c, a) => w.WULING_BRIDGE.call(c, a) }, f => timers.push(f), () => {});
    const e = dragEv(paths); w.fire('dragover', e); assert(cls.has('dropnew-on') && el.textContent === '放開就開新專案'); w.fire('drop', e); assert(e.prevented); await tick(); return { on: cls.has('dropnew-on'), text: el.textContent, timers, cls }; };
  for (const ps of [[DIR], [V1, V2, WAV]]) { got.length = 0; const p = await page(ps); assert.deepStrictEqual(got, [ps]); assert.strictEqual(p.on, false); }
  ret = { canceled: true }; assert.strictEqual((await page([DIR])).on, false, '取消不算錯');
  ret = { error: '沒有影音檔' }; { const p = await page([DIR]); assert(p.on && p.text === '沒有影音檔'); p.timers.forEach(f => f()); assert(!p.cls.has('dropnew-on'), '過一會兒收掉'); }

  /* ③ 頁面叫的指令 bridge 都有接 */
  const calls = [...new Set([...CON.matchAll(/(?:Bridge|WULING_BRIDGE)\.call\(\s*'([a-z_0-9]+)'/g)].map(m => m[1]))], res = [...handler.matchAll(/\/(\^[^/\n]+)\/\.test\(cmd\)/g)].map(m => new RegExp(m[1]));
  const known = c => handler.includes("cmd === '" + c + "'") || res.some(r => r.test(c)), miss = calls.filter(c => !known(c));
  assert(calls.length > 20 && calls.includes('import_drop'), '抓到的指令太少：' + calls.length); assert.deepStrictEqual(miss, [], 'bridge 沒接：' + miss.join('、')); assert(!known('no_such_cmd'));

  /* ④ 起始畫面 */
  { const w = fakeWin(); let painted = 0; const S = new Function('window', 'paint', 'let LP = null, done = false, dropAsk = false, keyPaused = false;\n' + cut(BOOT, "for (const t of ['dragover', 'drop'])", "\ndocument.addEventListener('pointermove'") + '\nreturn { get: () => ({ dropAsk, keyPaused }), done: () => { done = true; dropAsk = false; } };')(w, () => painted++);
    const txt = { dataTransfer: { types: ['text/plain'] }, preventDefault() { throw new Error('不該擋'); } }; w.fire('dragover', txt); assert.strictEqual(S.get().dropAsk, false);
    const e = dragEv([DIR]); w.fire('dragover', e); w.fire('dragover', e); assert(e.prevented && e.dataTransfer.dropEffect === 'none'); assert.deepStrictEqual(S.get(), { dropAsk: true, keyPaused: true }); assert.strictEqual(painted, 1); S.done(); w.fire('drop', dragEv([DIR])); assert.strictEqual(S.get().dropAsk, false); }
  assert(/dropAsk \? TX\.dropPick/.test(BOOT));
  for (const l of ['zh-TW', 'en', 'ja']) { const L = JSON.parse(rd('locales/' + l + '.json')); assert(L['bootpage.dropPick'].includes(L['bootpage.talk.nm']), l + '：提示要用卡片上的名稱'); }
  console.log('test_dropfix_ui OK（專案設定頁 ' + calls.length + ' 個指令都有接）');
})().catch(e => { console.error(e); process.exit(1); });
