/* test_77g4_ui.js —— 77g4 介面：① 聲音已接進整串的待確認項目（joined）收起改位置的選項 ② 顯示卡驅動太舊、影片改用 CPU 編碼的提醒。
   抽 desktop/main.js、desktop/tasks.js 的原始碼跑（不開 Electron，頁面用最小的假 DOM）。用法：node tests/test_77g4_ui.js */
'use strict';
const assert = require('assert'), fs = require('fs'), os = require('os'), path = require('path');
const ROOT = path.join(__dirname, '..'), SRC = fs.readFileSync(path.join(ROOT, 'desktop', 'main.js'), 'utf8'), S = require('../desktop/setup_env');
const ZH = JSON.parse(fs.readFileSync(path.join(ROOT, 'locales', 'zh-TW.json'), 'utf8')), tr = (k, p) => { assert(ZH[k] != null, '缺字 ' + k); return String(ZH[k]).replace(/\{(\w+)\}/g, (m, n) => p && p[n] != null ? p[n] : m); };
const readJson = f => { try { return JSON.parse(fs.readFileSync(f, 'utf8')); } catch (e) { return null; } };

/* ---- 最小的假 DOM ---- */
class El {
  constructor(tag) { this.tag = tag; this.children = []; this.dataset = {}; this.attrs = {}; this.style = {}; this.className = ''; this.classList = { toggle() {}, add() {}, remove() {}, contains: () => false }; this._t = ''; }
  append(...a) { for (const x of a) this.children.push(typeof x === 'string' ? Object.assign(new El('#t'), { _t: x }) : x); } replaceChildren(...a) { this.children = []; this.append(...a); }
  setAttribute(k, v) { this.attrs[k] = v; } getAttribute(k) { return this.attrs[k]; } querySelector() { return new El('span'); } getBoundingClientRect() { return { width: 0 }; } insertBefore(a) { this.children.push(a); } addEventListener() {}
  set innerHTML(v) { this._h = v; } get innerHTML() { return this._h || ''; } set textContent(v) { this._t = String(v); this.children = []; } get textContent() { return this._t + this.children.map(c => c.textContent).join(''); }
  all(f, o = []) { if (f(this)) o.push(this); this.children.forEach(c => c.all(f, o)); return o; }
}
const LC = { t: tr, group: pre => { const o = {}; for (const k in ZH) if (k.startsWith(pre + '.')) { let q = o; const L = k.slice(pre.length + 1).split('.'); L.forEach((x, i) => { if (i === L.length - 1) q[x] = ZH[k]; else q = q[x] = typeof q[x] === 'object' ? q[x] : {}; }); } return o; } };
const CALLS = [], win = { LC, LOCALE: LC, I18N: LC, APP: { call: async (c, a) => { CALLS.push([c, a]); return {}; }, on() {} } };
const doc = { createElement: t => new El(t), createTextNode: t => Object.assign(new El('#t'), { _t: t }), getElementById: () => null, querySelector: () => null, querySelectorAll: () => [], addEventListener() {}, body: new El('body'), head: new El('head') };
Object.assign(global, { window: win, document: doc, LC, requestAnimationFrame: () => 1, MutationObserver: class { observe() {} disconnect() {} } }); win.addEventListener = () => {};
new Function('window', 'document', 'LC', 'setInterval', fs.readFileSync(path.join(ROOT, 'desktop', 'tasks.js'), 'utf8'))(win, doc, LC, () => 0);
const UI = win.TASKS_UI, modes = b => b.all(e => e.dataset.mode).map(e => e.dataset.mode);

/* ① joined */
{
  const i = SRC.indexOf('const REVIEW = {'), j = SRC.indexOf('\nfunction reviewPoll(', i), reviewItems = new Function('path', 'readJson', SRC.slice(i, j) + '; return reviewItems;')(path, readJson);
  const d = fs.mkdtempSync(path.join(os.tmpdir(), 'g4ui_')), u = x => Object.assign({ file: 'c2.mp4', level: 'low', why: 'no_overlap', by: 'name', offset_s: 12.5, confirmed: false }, x);
  fs.writeFileSync(path.join(d, 'project.json'), JSON.stringify({ podcast: { sync_unsure: { '續錄 c2.mp4': u({ joined: true, tc_offset_s: 3 }), '續錄 c3.mp4': u({ file: 'c3.mp4', tc_offset_s: 3 }) } } }));
  const it = reviewItems(d); fs.rmSync(d, { recursive: true, force: true }); assert.deepStrictEqual(it.map(x => x.joined), [true, false]);
  assert.deepStrictEqual(modes(UI.needForm({ id: 'a', items: [it[0]] })), ['accept', 'ignore'], '接進整串的只剩「位置是對的」「不使用」');
  assert.deepStrictEqual(modes(UI.needForm({ id: 'b', items: [it[1]] })), ['accept', 'tc', 'offset', 'align', 'ignore'], '其他項目照舊');
  assert(UI.needForm({ id: 'a', items: [it[0]] }).all(e => e.title === ZH['review.joinedTip']).length, '滑過名稱有原因');
  const t = { id: 'c', items: [Object.assign({}, it[0], { joined: false })] }; let f = UI.needForm(t); f.all(e => e.dataset.mode === 'offset')[0].onclick({ stopPropagation() {} });   /* 先選了手動偏移，重跑後才知道是接進整串的 */
  f = UI.needForm({ id: 'c', items: [it[0]] }); assert.strictEqual(f.all(e => e.tag === 'input').length, 0); assert.strictEqual(f.all(e => e.dataset.k === 'go')[0].disabled, true, '不會送出沒有作用的偏移');
}
console.log('ok   接進整串的待確認項目');

/* ② 驅動太舊 */
const OLD = '[h264_nvenc @ 0x1] Driver does not support the required nvenc API version. Required: 13.1 Found: 12.2\n[h264_nvenc @ 0x1] The minimum required Nvidia driver for nvenc is 612.34 or newer\n';
assert.deepStrictEqual(S.nvencOld(OLD), { min: '612.34' }); assert.deepStrictEqual(S.nvencOld(OLD.replace('612.34', '(unknown)')), { min: '610' }, 'ffmpeg 沒講版本＝用內附 ffmpeg 的需求');
for (const x of ['', null, '[h264_nvenc @ 0x1] Cannot load nvcuda.dll', '[h264_nvenc @ 0x1] OpenEncodeSessionEx failed: out of memory (10)', 'Unknown encoder']) assert.strictEqual(S.nvencOld(x), null, String(x));
(async () => {
  const i = SRC.indexOf('let ENCP = null'), j = SRC.indexOf('\napp.whenReady()', i); assert(i > 0 && j > i);
  const open = (o) => { const TASKS = new Map(), set = o.S || {}, env = Object.assign({ EDITDESK_FAKE_NVENC_ERR: o.err }, o.env); let saved = 0;
    const m = new Function('process', 'SETUP', 'TOOLS', 'S', 'TASKS', 'LOCUI', 'ASRP', 'asrProbe', 'taskUpd', 'taskPush', 'saveSettings', 'log', 'WINP', 'TEST_MODE', 'execFile', 'home', SRC.slice(i, j) + '; return { encRemind, encRemindCmd, encProbe };')({ env }, S, {}, set, TASKS, { t: tr }, { diag: { driver: '596.21' } }, async () => {}, (id, t) => TASKS.set(id, Object.assign({ id }, t)), () => {}, () => saved++, () => {}, false, true, null, x => x);
    return Object.assign(m, { TASKS, set, saved: () => saved }); };
  let A = open({ err: OLD }); await A.encRemind(); const t = A.TASKS.get('flow_enc'); assert(t && t.enc && t.state === 'notice' && t.err.includes('596.21') && t.err.includes('612.34'), JSON.stringify(t));
  A.TASKS.clear(); await A.encRemind(); assert.strictEqual(A.TASKS.size, 0, '這次開 App 只提一次');
  A = open({ err: OLD }); await A.encRemind(); A.encRemindCmd({ act: 'off' }); assert(A.set.enc_remind_off && A.saved() === 1 && !A.TASKS.size, '不再提醒：存起來、收掉');
  const B = open({ err: OLD, S: A.set }); await B.encRemind(); assert.strictEqual(B.TASKS.size, 0, '重開 App 也不再提醒'); assert(await B.encProbe(), '環境檢查照實列');
  for (const o of [{ err: '' }, { err: 'Cannot load nvcuda.dll' }, { err: OLD, env: { EDITDESK_REEL_ENC: 'cpu' } }]) { const C = open(o); await C.encRemind(); assert.strictEqual(C.TASKS.size, 0, JSON.stringify(o)); }
  assert(/sid === 'mp4'\)\) encRemind\(\)/.test(SRC) && /if \(!preview\) encRemind\(\)/.test(SRC), '訪談 MP4 與短片輸出都會問');
  /* 清單那一列：名稱與〔不再提醒〕 */
  const host = new El('div'); UI.init({ host }); UI.onList([t]); UI.toggle(true); const pop = doc.body.all(e => e.id === 'taskPop')[0], b = pop.all(e => e.dataset.k === 'enc-off')[0];
  assert(b && b.textContent === ZH['tasks.cuda.off'] && pop.textContent.includes(ZH['gpuenc.task']) && pop.textContent.includes('612.34')); b.onclick({ stopPropagation() {} }); assert(CALLS.some(c => c[0] === 'enc_remind' && c[1].act === 'off'));
  console.log('ok   驅動太舊提醒\ntest_77g4_ui OK');
})().catch(e => { console.log('FAIL', e.stack); process.exit(1); });
