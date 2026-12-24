/* test_77fix5_ui.js —— 77fix5 介面：① 每則提示用自己的開頭（補段、補聽的提示不再掛「用時碼對齊（聲音對不上）」）② 要整支重聽、又有改過的字＝任務區問一次，按鈕開確認視窗；決定了就收掉 ③ 背景重算停下來按〔繼續〕也先問。
   抽 desktop/main.js、desktop/preview.html 的原始碼跑（不開 Electron）。用法：node tests/test_77fix5_ui.js */
'use strict';
const assert = require('assert'), fs = require('fs'), path = require('path'), ROOT = path.join(__dirname, '..'), rd = f => fs.readFileSync(path.join(ROOT, f), 'utf8');
const MAIN = rd('desktop/main.js'), PREV = rd('desktop/preview.html'), TASKS_SRC = rd('desktop/tasks.js');
const cut = (s, a, b) => { const i = s.indexOf(a); assert(i >= 0, '找不到 ' + a); const j = s.indexOf(b, i); assert(j > i, '找不到 ' + b); return s.slice(i, j); };
const FILL = '⚠ 總混音有 1 段沒有聲音（共 59.9 秒，在 1:00–2:00），已用講者分軌補上', TC = '⚠ 用時碼對齊（聲音對不上）：甲 相關 0.10 < 0.30';
for (const lang of ['zh-TW', 'en', 'ja']) {
  const L = JSON.parse(rd('locales/' + lang + '.json')), t = (k, p) => { assert(L[k] != null, lang + ' 缺字 ' + k); return String(L[k]).replace(/\{(\w+)\}/g, (m, n) => p && p[n] != null ? p[n] : m); };
  /* ① 任務區 */
  const code = cut(MAIN, '    { const tn = Object.entries(steps)', '   /* stop91：用時碼對齊'), run = steps => { let got = null; new Function('steps', 'proj', 'taskFlow', 'LOCUI', 'log', 'errNote', 'taskUpd', code)(steps, 'p', {}, { t }, () => {}, () => {}, (id, x) => { got = x; }); return got; };
  const one = n => run({ sync: { state: 'done', notice: n, ended: 'x' } });
  assert.strictEqual(one([FILL]).err, FILL.slice(2)); assert.strictEqual(one([FILL]).plain, true); assert(one([TC]).err.startsWith(t('tasks.tcAuto') + '：甲')); assert(one([TC, FILL]).err.includes(FILL.slice(2)));
  /* 右欄黃框 */
  const pv = cut(PREV, '  if (tcStep) {', '   /* stop91：有可信 TC'), el = () => ({ kids: [], append(...a) { this.kids.push(...a); }, setAttribute() {}, text() { return (this.textContent || '') + this.kids.map(k => k.text()).join('|'); } }), box = el();
  new Function('tcStep', 'steps', 'document', 'ico', 'LC', 'box', pv)({ id: 'sync' }, { sync: { notice: [TC, FILL] } }, { createElement: el }, () => '', { t }, box);
  assert.strictEqual(box.text(), t('prev.s.buildFlow.04') + '|' + FILL.slice(2), lang);
  /* ② 問 */
  const ask = cut(MAIN, '  { const n = Number((steps.transcript || {}).relisten_ask)', '  FLOWX.heavy = run.some'), TASKS = new Map(), tf = {}, poll = (steps, run) => new Function('steps', 'run', 'proj', 'taskFlow', 'TASKS', 'LOCUI', 'taskUpd', 'taskPush', ask)(steps, run || [], 'p', tf, TASKS, { t }, (id, x) => TASKS.set(id, x), () => {});
  const S = { transcript: { state: 'done', relisten_ask: 3, ended: '1' } };
  poll(S); assert(TASKS.get('flow_relisten').relisten && TASKS.get('flow_relisten').err.includes('3')); TASKS.clear(); poll(S); assert.strictEqual(TASKS.size, 0, '關掉就不再跳同一則'); poll({ transcript: { state: 'done', relisten_ask: 3, ended: '2' } }); assert.strictEqual(TASKS.size, 1); poll({ transcript: { state: 'done', ended: '3' } }); assert.strictEqual(TASKS.size, 0, '決定了就收掉');
  t('asr.ask.btn');
}
assert(/t\.relisten\) btn\('retry'/.test(TASKS_SRC)); assert(/\(t\.relisten \|\| t\.stepId === 'transcript'\)[^\n]*askRun\(null,'transcript'\)/.test(MAIN));
/* 排隊停在「等你決定」：不能當成做完了 */
{ const qf = new Function('path', 'LOCUI', 'log', 'taskUpd', 'sysNotify', 'asrInfo', 'txNoCudaText', 'cudaTaskField', cut(MAIN, 'function queueFinished(', 'async function flowResume(') + '; return queueFinished;'), got = [], note = [];
  qf(path, { t: k => k }, () => {}, (id, x) => got.push(x), a => note.push(a), () => ({}), () => '', () => null)('/p', { steps: { transcript: { state: 'done' } } }, { state: 'waiting', step: 'transcript', items: ['transcript', 'mp4'], steps: ['transcript', 'mp4'], left: ['mp4'], note: '等你決定' });
  assert.strictEqual(got[0].state, 'error'); assert.strictEqual(got[0].err, '等你決定'); assert.deepStrictEqual(got[0].queue.left, ['mp4']); assert.deepStrictEqual(note, ['main.queue.failTitle']); assert(/Q\.state === 'failed' \|\| Q\.state === 'waiting'/.test(MAIN)); }
/* ③ 繼續 */
(async () => {
  const i = MAIN.indexOf('\nasync function flowResume('), src = MAIN.slice(i, MAIN.indexOf('\n}', i) + 2), go = async (cancelled, edited) => { const c = []; await new Function('PROJECT', 'mwLevel', 'readJson', 'path', 'TASKS', 'AS', 'previewView', 'taskUpd', 'svc', 'fwd', 'log', 'queueStart', src + '; return flowResume();')('p', () => 0, f => /run_state/.test(f) ? { cancelled } : {}, path, new Map(), { txEdited: () => edited }, { webContents: { isDestroyed: () => false, executeJavaScript: async s => { c.push(s); return {}; } } }, () => {}, async (a, b) => { c.push(b.action + ' ' + b.step); return {}; }, x => x, () => {}, null); return c; };
  assert.deepStrictEqual(await go({ auto: true, step: 'transcript' }, 2), ["askRun(null,'transcript')"]); assert.deepStrictEqual(await go({ auto: true, step: 'transcript' }, 0), ['only transcript']); assert.deepStrictEqual(await go({ auto: true, step: 'switch' }, 2), ['only switch']);
  console.log('test_77fix5_ui OK');
})().catch(e => { console.error(e); process.exit(1); });
