/* test_mon_reopen.js —— mon82b：播放器意外結束、自動重開後，短片頁把「送過了」的記錄作廢再重讀（影片、字幕、字卡、調色、播放頭都要回來）。
   只看邏輯與有沒有漏；真的畫面比對用 tests/montex_app_check.mjs 的 restart／fallback。用法：node tests/test_mon_reopen.js */
const assert = require('assert'), fs = require('fs'), path = require('path');
const D = process.env.MONTEX_DIR || path.join(__dirname, '..', 'desktop'), rd = n => fs.readFileSync(path.join(D, n), 'utf8');
const MON = rd('reel/monitor.js'), SH = rd('reel/shell.js'), MAIN = rd('main.js');
let bad = 0; const TS = [], T = (n, f) => TS.push([n, f]);
const sent = () => { const m = /const SENT = (\{[\s\S]*?\});\n/.exec(MON); assert(m, '沒有 SENT（送過的記錄）'); return new Function('return ' + m[1])(); };
/* 不是「送給播放器的東西」：監視器矩形、選取、頁面自己畫的圖層與計數 */
const OTHER = { rectKey: '監視器矩形送主程序', selKey: '選取', srcKey: '素材預覽', trkKey: '軌道開關（變了才重建）', ovKey: '網頁疊加圖層', txOn: '字幕字卡畫在網頁（Mac）', pkOn: '選範圍', kcOk: '著色器在不在（重開時主程序會再載）', scOk: '播放器有沒有這個屬性', noDecSeen: '這台不能硬解' };
T('monitor.js 裡每個「沒變就不送」的鍵，重開時都會作廢（或列在不相關清單）', () => {
  const S = sent(), miss = new Set(); for (const m of MON.matchAll(/\bM\.([A-Za-z0-9_]*(?:Key|Sig|On|Ok|Seen))\b\s*=[^=]/g)) if (!(m[1] in S) && !(m[1] in OTHER)) miss.add(m[1]);
  for (const k of ['ffKey', 'coV', 'zpV', 'ksmF', 'ksmV', 'ksmE', 'edl', 'edlPend', 'file', 'pid', 'cur', 'lua', 'lastCrop', 'crZ', 'zr', 'shCo', 'trAss', 'eqAfB', 'xfZk']) if (!(k in S)) miss.add(k); assert.deepStrictEqual([...miss], []); });
T('作廢之後：時間軸不算「還載著」、字卡點陣也清掉、停在原位不自己播', () => {
  const m = /function fresh\(\) \{[\s\S]*?\n  \}\n/.exec(MON); assert(m, '沒有 fresh()'); const cmds = [], M = { store: {}, loadSeq: 5, file: 'edl://x', edl: { sig: 'a' }, capKey: 'c', cardKey: 'k', ovl: ['1'], paused: false, vol: 80 };
  new Function('M', 'SENT', 'mpv', 'VOL_MAX', m[0] + ';fresh()')(M, sent(), (...c) => cmds.push(c.join(' ')), 400);
  assert.strictEqual(M.edl, null); assert.strictEqual(M.file, ''); assert.strictEqual(M.capKey, ''); assert.strictEqual(M.cardKey, ''); assert.deepStrictEqual(M.ovl, []); assert.strictEqual(M.paused, true); assert.strictEqual(M.loadSeq, 6); assert.strictEqual(M.vol, 80); assert.deepStrictEqual(cmds, ['set_property volume-max 400']); });
T('時間軸載入後自己補送調色（暫停中不必等動播放頭）', () => { const m = /async function edlPlayIn[\s\S]*?await edlLua\(\)/.exec(MON); assert(m); const i = m[0].lastIndexOf('M.file = EX.file'), j = m[0].lastIndexOf('colorUpdate()'); assert(i > 0 && j > i); });
T('主程序：短片頁先作廢再重讀；訪談那句一字不變', () => {
  const m = /executeJavaScript\(previewPage === 'reel' \? '([^']*)' : '([^']*)'\)/.exec(MAIN); assert(m); const i = m[1].indexOf('ReelMonitor.fresh()'), j = m[1].indexOf('REEL.load(true)'); assert(i > 0 && i < j, m[1]);
  assert.strictEqual(m[2], '(async()=>{ if (typeof boot === "function") await boot(true, { back: true }) })()'); });
T('退到備援：只有短片頁先存檔、記播放頭；取回只用一次、換了專案不用', async () => {
  const a = /async function monBack\(\)[^\n]*\n/.exec(SH), b = /function monBackT\(proj\)[^\n]*\n/.exec(SH); assert(a && b, '沒有 monBack'); assert(/if \(previewPage === 'reel'\) pvJs\('window\.REEL && REEL\.monBack/.test(MAIN));
  const S = {}, ss = { setItem: (k, v) => { S[k] = v; }, getItem: k => k in S ? S[k] : null, removeItem: k => { delete S[k]; } }; const f = new Function('sessionStorage', 'store', 'flushSave', a[0] + b[0] + 'return { monBack, monBackT }')(ss, { data: { proj: 'P' }, view: { t: 4.2 } }, async () => { S.saved = 'monBack' in S; return null; });
  await f.monBack(); assert.strictEqual(S.saved, true, '要等存檔'); assert.strictEqual(f.monBackT('Q'), null); await f.monBack(); assert.strictEqual(f.monBackT('P'), 4.2); assert.strictEqual(f.monBackT('P'), null); });
T('接線：兩支函式有匯出、開專案時有取回播放頭、等存完才重讀', () => {
  assert(/window\.ReelMonitor = \{\s*mount, fresh,/.test(MON)); assert(/window\.REEL = \{[^\n]*\bmonBack\b/.test(SH)); assert(/const t = monBackT\(j\.proj\); if \(t != null\) store\.view\.t = t;/.test(SH)); assert(/'monBack'\)\.then\(go, go\)/.test(MAIN)); });
(async () => { for (const [n, f] of TS) try { await f(); console.log('ok  ', n); } catch (e) { bad++; console.log('FAIL', n, '｜', String(e.message).split('\n')[0]); } console.log(bad ? bad + ' 項失敗' : '全過 ' + TS.length + ' 項'); process.exit(bad ? 1 : 0); })();
