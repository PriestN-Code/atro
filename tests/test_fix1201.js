/* test_fix1201.js —— rev1201 Y2：輸出進行中，〔調整 › 聲音〕會寫檔的操作（set／analyze／match／ab／export）要被擋；state 只讀照放。
   抽 main.js 的 EXP_BLOCK／EXP_TALK_OPS／expBlock 原始碼跑。用法：node tests/test_fix1201.js */
const assert = require('assert'), fs = require('fs'), path = require('path');
const src = fs.readFileSync(path.join(__dirname, '..', 'desktop', 'main.js'), 'utf8');
const NL = String.fromCharCode(10);
const line = k => { const x = src.indexOf(k); assert(x >= 0, '找不到 ' + k); return src.slice(x, src.indexOf(NL, x)); };
const code = [line('const EXP_BLOCK'), line('const EXP_TALK_OPS'), line('const expBlock')].join(NL);
const mk = busy => new Function('exportBusy', 'EXP_TX', code + NL + 'return expBlock;')(() => busy, { busy: '輸出中 {n}' });
let bad = 0; const T = (n, fn) => { try { fn(); console.log('ok  ', n); } catch (e) { bad++; console.log('FAIL', n, e.message); } };
T('輸出中：talk_audio 的 set／analyze／match／ab／export 被擋', () => {
  const eb = mk(1); for (const op of ['set', 'analyze', 'match', 'ab', 'export']) { const r = eb('talk_audio', { op }); assert(r && r.exporting, op); }
});
T('輸出中：talk_audio state 照放；原本會擋的照擋；其他指令照放', () => {
  const eb = mk(1); assert.strictEqual(eb('talk_audio', { op: 'state' }), null); assert.strictEqual(eb('talk_audio', {}), null); assert.strictEqual(eb('talk_audio'), null);
  assert(eb('cam_color', {}).exporting); assert.strictEqual(eb('say', {}), null);
});
T('沒在輸出：全部放行', () => { const eb = mk(0); assert.strictEqual(eb('talk_audio', { op: 'analyze' }), null); assert.strictEqual(eb('cam_color', {}), null); });
console.log(bad ? bad + ' 項失敗' : '全過 3 項'); process.exit(bad ? 1 : 0);
