/* test_seam_note.js —— 接縫空檔的提示（project.json podcast.seam_note）會出現在任務區：套用素材對應、重新掃描、建專案都寫同一個地方；
   只有按〔重跑影音對齊〕才排重算，關掉只是收起來。抽 desktop/main.js、desktop/tasks.js 的原始碼跑（不開 Electron，頁面用最小的假 DOM）。用法：node tests/test_seam_note.js */
'use strict';
const assert = require('assert'), fs = require('fs'), os = require('os'), path = require('path');
const ROOT = path.join(__dirname, '..'), SRC = fs.readFileSync(path.join(ROOT, 'desktop', 'main.js'), 'utf8');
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
const UI = win.TASKS_UI, i = SRC.indexOf('const SEAMN = {'), j = SRC.indexOf('\n/* C1 #7', i); assert(i > 0 && j > i);
const open = () => { const TASKS = new Map(); return Object.assign(new Function('path', 'readJson', 'TASKS', 'taskPush', 'taskUpd', 'AS', SRC.slice(i, j) + '; return { seamPoll, seamAnswer };')(path, readJson, TASKS, () => {}, (id, t) => TASKS.set(id, Object.assign({ id }, t)), { writeAtomic: (f, s) => fs.writeFileSync(f, s) }), { TASKS }); };
const d = fs.mkdtempSync(path.join(os.tmpdir(), 'seamnote_')), f = path.join(d, 'project.json'), lj = path.join(d, 'logic.json'), put = n => fs.writeFileSync(f, JSON.stringify({ name: 'x', podcast: { wide: { camera: 'c.mp4', offset_s: -12 }, seam_note: n } })), pc = () => readJson(f).podcast;
try {
  let A = open(); for (const n of [undefined, null, 'x', 3, {}, { say: [], redo: '' }]) { put(n); A.seamPoll(d); assert.strictEqual(A.TASKS.size, 0, JSON.stringify(n)); }
  put({ say: ['沿用一', '沿用二'] }); A.seamPoll(d); let t = A.TASKS.get('seam_note'); assert(t.state === 'notice' && !t.redo && t.err === '沿用一\n沿用二'); assert(!fs.existsSync(lj), '只提示，不排重算');
  const chip = L => { const host = new El('div'); UI.init({ host }); UI.onList(L); const c = host.all(e => e.dataset.mode)[0]; return [c.dataset.mode, c.title, c.innerHTML.includes('tk-t')]; };
  const show = t => { const host = new El('div'); doc.body.children = []; UI.init({ host }); UI.onList([t]); UI.toggle(true); return doc.body.all(e => e.id === 'taskPop').pop(); };
  let pop = show(t); assert(pop.textContent.includes(ZH['tasks.names.seam']) && pop.textContent.includes('沿用二')); assert.strictEqual(pop.all(e => e.dataset.k === 'seam-redo').length, 0, '沒有要重跑就沒有按鈕');
  put({ say: ['沿用一'], redo: '請重跑' }); A.seamPoll(d); t = A.TASKS.get('seam_note'); assert(t.redo && t.err.startsWith('請重跑')); assert(!fs.existsSync(lj), '沒按之前不排重算'); assert.strictEqual(pc().wide.offset_s, -12);
  UI.onList([t]); pop = doc.body.all(e => e.id === 'taskPop').pop(); const b = pop.all(e => e.dataset.k === 'seam-redo')[0]; assert(b && b.textContent === ZH['tasks.seamRedo']); b.onclick({ stopPropagation() {} }); assert(CALLS.some(c => c[0] === 'seam_redo'));
  A.seamAnswer(d, false); assert(pc().seam_note.hidden && !A.TASKS.size && !fs.existsSync(lj), '關掉：收起來、不重算'); A = open(); A.seamPoll(d); assert.strictEqual(A.TASKS.size, 0, '重開 App 也不再跳');
  put({ redo: '請重跑' }); A.seamPoll(d); A.seamAnswer(d, true); assert.strictEqual(readJson(lj).stale_from, 'sync'); assert(!A.TASKS.size);
  fs.writeFileSync(lj, JSON.stringify({ stale_from: 'rescan', params: { a: 1 } })); put({ redo: '請重跑' }); A.seamAnswer(d, true); assert.deepStrictEqual(readJson(lj), { stale_from: 'rescan', params: { a: 1 } }, '已經排了更前面的步驟：不往後改');
  assert(/try \{ seamPoll\(proj\); \}/.test(SRC) && /t\.kind === 'seam' && PROJECT\) seamAnswer\(PROJECT, false\)/.test(SRC) && /cmd === 'seam_redo'\) return PROJECT \? seamAnswer\(PROJECT, true\)/.test(SRC));
  /* 頂列：有接縫提示就不能是打勾「全部完成」 */
  const N = { id: 'seam_note', kind: 'seam', state: 'notice', plain: true, err: 'x' }, done = { id: 'flow', kind: 'flow', state: 'done' };
  for (const L of [[N], [done, N], [N, done]]) { const [m, title] = chip(L); assert.strictEqual(m, 'cuda', JSON.stringify(L.map(x => x.kind))); assert(title.includes(ZH['tasks.names.seam']) && !title.includes(ZH['tasks.chipTipDone'] || '全部完成'), title); }
  assert.strictEqual(chip([done])[0], 'ok', '沒有提示照舊打勾');
  /* 三個輸出入口之前再講一次 */
  (async () => {
    const gate = (proj, answer, cur) => { const asked = [], said = []; return Object.assign(new Function('path', 'readJson', 'TASKS', 'taskPush', 'taskUpd', 'AS', 'LOCUI', 'askCard', 'asToast', 'log', 'PROJECT', 'samePath', SRC.slice(i, j) + '; return { seamGate };')(path, readJson, new Map(), () => {}, () => {}, { writeAtomic: (f, s) => fs.writeFileSync(f, s) }, { t: tr }, async (spec, par) => { asked.push([spec, par]); return { response: answer }; }, m => said.push(m), () => {}, cur || proj, (a, b) => a === b), { asked, said }); };
    const e = fs.mkdtempSync(path.join(os.tmpdir(), 'seamgate_')), pf = path.join(e, 'project.json'), lf = path.join(e, 'logic.json'), set = n => fs.writeFileSync(pf, JSON.stringify({ podcast: { seam_note: n } }));
    try {
      for (const hidden of [false, true]) for (const steps of [['project'], ['mp4'], null, ['align', 'mp4']]) {
        fs.rmSync(lf, { force: true }); set({ redo: '請重跑', hidden }); let g = gate(e, 1); assert.strictEqual(await g.seamGate(e, steps, 'W'), null, '照樣輸出'); const sp = g.asked[0][0]; assert(sp.lead === '請重跑' && g.asked[0][1] === 'W'); assert.deepStrictEqual(sp.buttons.map(b => b.label), [ZH['main.seam.redo'], ZH['main.seam.go'], ZH['main.seam.cancel']]); assert(!fs.existsSync(lf), '照樣輸出不排重算');
        g = gate(e, 2); assert.deepStrictEqual(await g.seamGate(e, steps), { canceled: true, redo: false }); assert(!fs.existsSync(lf));
        g = gate(e, 0); assert.deepStrictEqual(await g.seamGate(e, steps), { canceled: true, redo: true }); assert.strictEqual(readJson(lf).stale_from, 'sync'); assert.deepStrictEqual(g.said, [ZH['main.seam.sent']]);
      }
      let g = gate(e, 1); assert.strictEqual(await g.seamGate(e, ['mp4'], null, true), null); assert.strictEqual(g.asked.length, 0, '排隊執行會一起重跑影音對齊：不問'); await g.seamGate(e, ['mp4']); assert.strictEqual(g.asked.length, 1, '單獨輸出還是要問');
      g = gate(e, 1, '/別的專案'); assert((await g.seamGate(e, ['mp4'])).canceled, '問的時候換了專案');
      for (const [n, steps] of [[{ say: ['沿用'] }, ['mp4']], [undefined, ['mp4']], [{ redo: 'x' }, ['transcript']], [{ redo: 'x' }, [undefined]]]) { set(n); g = gate(e, 2); assert.strictEqual(await g.seamGate(e, steps), null); assert.strictEqual(g.asked.length, 0); }
    } finally { fs.rmSync(e, { recursive: true, force: true }); }
    const cmd = c => { const k = SRC.indexOf("if (cmd === '" + c + "')"); assert(k > 0, c); return SRC.slice(k, SRC.indexOf('\n', k)); }, before = (t, a, b) => assert(t.indexOf(a) >= 0 && t.indexOf(a) < t.indexOf(b), a + ' → ' + b);
    before(cmd('export_run'), 'seamGate(PROJECT, [a.step], exportWin)', "svc('run'"); before(cmd('run_step'), 'seamGate(PROJECT, [a.step])', "svc('run'"); before(SRC.slice(SRC.indexOf('async function familyHandoff(')), 'seamGate(root, null', "'--family-handoff'"); before(SRC.slice(SRC.indexOf('async function queueStart(')), 'seamGate(proj, L, null, true)', "svc('run'"); before(SRC.slice(SRC.indexOf('async function flowResume(')), 'seamGate(proj, [only])', "svc('run'");
    before(cmd('tasks_retry'), 'seamGate(PROJECT, [t.stepId])', "action: 'only', step: t.stepId"); { const k = SRC.lastIndexOf("if (cmd === 'run')"), l = SRC.slice(k, SRC.indexOf('\n', k)); before(l, 'seamGate(PROJECT, [a.step])', "svc('run'"); }
    /* 每個出口真的執行一次（假的 svc／py）：〔取消〕〔重跑影音對齊〕都不可以送出，〔照樣輸出〕和沒有提示才送出 */
    const fn = n => { const k = SRC.indexOf('async function ' + n + '('); assert(k > 0, n); return SRC.slice(k, SRC.indexOf('\n}\n', k) + 2); }, line = (c, last) => { const q = "if (cmd === '" + c + "')", k = last ? SRC.lastIndexOf(q) : SRC.indexOf(q); assert(k > 0, c); return SRC.slice(k, SRC.indexOf('\n', k)).replace(/\/\*[^]*?\*\//g, ''); };
    const BODY = SRC.slice(i, j) + '\n' + ['queueStart', 'flowResume', 'familyHandoff'].map(fn).join('\n') + '\nasync function H(cmd, a) {\n' + ['run_step', 'export_run', 'export_hand_run'].map(c => line(c)).join('\n') + '\n' + line('tasks_retry') + '\n}' + '\n' + line('run', true) + '\n}\nreturn { H, queueStart, flowResume };';
    const b = fs.mkdtempSync(path.join(os.tmpdir(), 'seamrun_')), J = (n, v) => fs.writeFileSync(path.join(b, n), JSON.stringify(v));
    const leave = async (go, answer, note, cancelled) => {
      const sent = [], asked = [], TASKS = new Map([['q', { id: 'q', kind: 'flow', state: 'error', queue: { items: ['mp4'] } }], ['o', { id: 'o', kind: 'flow', state: 'error', stepId: 'mp4' }]]); fs.rmSync(path.join(b, 'logic.json'), { force: true }); J('project.json', { mode: 'talk', podcast: note ? { seam_note: note } : {} }); J('run_state.json', cancelled || {});
      const env = { path, fs, readJson, TASKS, taskPush() {}, taskUpd() {}, AS: { writeAtomic: (f, s) => fs.writeFileSync(f, s), txEdited: () => false }, LOCUI: { t: k => k }, askCard: async () => { asked.push(1); return { response: answer }; }, asToast() {}, log() {}, PROJECT: b, samePath: (x, y) => x === y, svc: async (c, a) => { sent.push(c + ' ' + a.action + ' ' + (a.step || a.items || '')); return { ok: true }; }, fwd: x => x, mwLevel: () => 0, MW_TX: {}, exportWin: null, win: null, previewView: null, startVlm: async () => {}, reelRender: async () => { sent.push('reel'); }, EXPSTEP: null, queueClean: x => x, asrGateRun: async () => true, cudaCheck: async () => {}, FLOWX: {}, autoStale: {}, PROJ_TX: {}, familyRoot: x => x, isMember: () => false, ZONE: '', dialog: { showErrorBox() {}, showMessageBox() {} }, flowRunningNow: () => false, modelStart() {},
        py: async a => { const info = a.includes('--info'); if (!info) sent.push('handoff'); return { out: JSON.stringify(info ? { ready: true, targets: [] } : { ok: true, project: b }) }; } };
      const F = new Function(...Object.keys(env), BODY)(...Object.values(env)); let r = null, err = ''; try { r = await go(F); } catch (e) { err = String(e.message || e); } return { sent, asked: asked.length, r, err, stale: (readJson(path.join(b, 'logic.json')) || {}).stale_from || '' };
    };
    try {
      const GO = { 匯出專案檔: [F => F.H('export_run', { step: 'project' })], 輸出MP4: [F => F.H('export_run', { step: 'mp4' })], 交給影片剪輯: [F => F.H('export_hand_run')], 單步執行: [F => F.H('run_step', { action: 'only', step: 'mp4' })], 指令台: [F => F.H('run', { action: 'only', step: 'mp4' })], 排隊: [F => F.queueStart(b, ['mp4'])], 繼續單步: [F => F.flowResume(), { cancelled: { only: 'mp4' } }], 繼續排隊: [F => F.flowResume(), { queue: { items: ['mp4'] }, cancelled: { group: 'queue' } }], 重試單步: [F => F.H('tasks_retry', { id: 'o' })], 重試排隊: [F => F.H('tasks_retry', { id: 'q' })] }, N = { redo: '請重跑', hidden: true };
      for (const [k, [go, rs]] of Object.entries(GO)) {
        let o = await leave(go, 2, N, rs); assert.deepStrictEqual([o.asked, o.sent, o.stale, o.err, !!(o.r && o.r.canceled)], [1, [], '', '', true], k + '：按〔取消〕不可以送出');
        o = await leave(go, 0, N, rs); assert.deepStrictEqual([o.asked, o.sent, o.stale, o.err, !!(o.r && o.r.canceled)], [1, [], 'sync', '', true], k + '：按〔重跑影音對齊〕不可以送出，只排重算');
        o = await leave(go, 1, N, rs); assert.deepStrictEqual([o.asked, o.sent.length, o.stale], [1, 1, ''], k + '：〔照樣輸出〕 ' + JSON.stringify(o));
        for (const n of [null, { say: ['沿用'] }]) { o = await leave(go, 2, n, rs); assert.deepStrictEqual([o.asked, o.sent.length], [0, 1], k + '：不用重跑就不問 ' + JSON.stringify(o)); }
      }
    } finally { fs.rmSync(b, { recursive: true, force: true }); }
    const X = fs.readFileSync(path.join(ROOT, 'desktop', 'export.html'), 'utf8'); assert(/if \(j && j\.canceled\) \{ BUSY = null;/.test(X) && /if \(j && j\.redo\) toast/.test(X), '輸出視窗：這次不輸出就回到可以按的樣子'); assert.strictEqual((fs.readFileSync(path.join(ROOT, 'desktop', 'preview.html'), 'utf8').match(/call\('(run_step|queue_run)', \{ (action, step|items: ids) \}\); if \(j && j\.canceled\) return;/g) || []).length, 2);
    const EN = JSON.parse(fs.readFileSync(path.join(ROOT, 'locales', 'en.json'), 'utf8')); for (const k of ['cm.108', 'cm.109', 'cm.110', 'cm.111', 'cm.112', 'cm.113', 'cm.114', 'tasks.names.seam', 'tasks.seamRedo', 'main.seam.title', 'main.seam.redo', 'main.seam.go', 'main.seam.cancel', 'main.seam.sent']) assert(ZH[k] && EN[k] && EN[k] !== ZH[k], '中英都要有 ' + k);
    assert(/重新匯出/.test(ZH['cm.110']) && /export/i.test(EN['cm.110']), '空檔變了：先前匯出的交棒檔也要重新匯出');
    console.log('test_seam_note OK');
  })().catch(e => { console.log('FAIL', e.stack); process.exit(1); });
} finally { fs.rmSync(d, { recursive: true, force: true }); }
