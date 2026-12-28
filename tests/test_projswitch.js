/* test_projswitch.js —— nx-79：等待途中換專案（A→B），結果一定算在 A 頭上，不寫進 B
   pyRun／pyJson（atro-alg 退回 Python）、reelBeats（節拍記錄）、trCmd（字幕翻譯）、proofCmd（外包校對）、webFetchCmd／webAsk（抓素材、上網權限）
   抽 desktop/main.js 原始碼跑（不開 Electron、不連網、不跑 Python）；「等待」由測試控制，不靠時間。用法：node tests/test_projswitch.js；PROJSWITCH_ROOT=<別份程式> 可拿舊程式跑（該紅） */
'use strict';
const assert = require('assert'), fs = require('fs'), os = require('os'), path = require('path'), ROOT = process.env.PROJSWITCH_ROOT || path.join(__dirname, '..');
const MAIN = fs.readFileSync(path.join(ROOT, 'desktop/main.js'), 'utf8');
const fn = head => { const i = MAIN.indexOf(head); assert(i >= 0, '找不到 ' + head); const j = MAIN.indexOf('\n}\n', i); assert(j > i, '找不到結尾 ' + head); return MAIN.slice(i, j + 3); };
const T = fs.mkdtempSync(path.join(os.tmpdir(), 'projswitch-')), A = path.join(T, 'A'), B = path.join(T, 'B'), J = (f, o) => { fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, JSON.stringify(o)); }, R = f => { try { return JSON.parse(fs.readFileSync(f, 'utf8')); } catch (e) { return null; } };
const reset = () => { for (const p of [A, B]) { fs.rmSync(p, { recursive: true, force: true }); fs.mkdirSync(p, { recursive: true }); } };
/* 做一份：heads＝要抽的函式，dep＝假的相依；回 { 函式…, open(p), cur() } */
const make = (heads, dep) => { const names = heads.map(h => /function (\w+)/.exec(h)[1]), base = Object.assign({ require, path, fs, os, process, log() {}, LOCUI: { t: k => k }, LOC: { t: k => k }, readJson: R, fwd: p => String(p).replace(/\\/g, '/'), projHere: () => true }, dep);
  return new Function(...Object.keys(base), 'let PROJECT = "";' + heads.map(fn).join('\n') + '\nreturn { ' + names.join(', ') + ', open: p => { PROJECT = p; }, cur: () => PROJECT };')(...Object.values(base)); };
const projArg = a => path.basename(a[a.indexOf('--project') + 1]);
const pyMake = (heads, out, dep) => { const seen = []; let M; const cp = { execFile: (exe, args, o, cb) => { seen.push(['py', path.basename(args[3]), projArg(args)]); setImmediate(() => cb(null, out, '')); } };
  M = make(heads, Object.assign({ require: n => n === 'child_process' ? cp : require(n), PYTHON: 'py', ZONE: T, pyMissing: () => false, needAlgErr: s => ({ error: s }), algDirect: async (s, p) => { seen.push(['alg', s, path.basename(p)]); M.open(B); return null; } }, dep)); return { M, seen }; };
const tests = {
  async 'pyRun：atro-alg 沒跑成、退回 Python 時已換專案＝還是算原專案'() { const { M, seen } = pyMake(['async function pyRun('], 'ok\n'); M.open(A); assert.strictEqual((await M.pyRun('apply_cuts.py', [])).ok, true); assert.deepStrictEqual(seen, [['alg', 'apply_cuts.py', 'A'], ['py', 'apply_cuts.py', 'A']]); },
  async 'pyJson：沒指定專案時同上；有指定就用指定的'() { const { M, seen } = pyMake(['async function pyJson('], '{"ok":true}\n'); M.open(A); assert.strictEqual((await M.pyJson('x.py', [])).ok, true); M.open(A); await M.pyJson('x.py', [], B); assert.deepStrictEqual(seen.map(x => x[2]), ['A', 'A', 'B', 'B']); },
  async 'reelBeats：分析途中換專案，節拍記到原專案、手動修正也只清原專案的'() {
    const song = path.join(T, 'song.wav'); fs.writeFileSync(song, 'x'); for (const p of [A, B]) J(path.join(p, 'reel', 'music.json'), { music: [{ id: 'm1', file: song, beats_user: { mul: 2 } }] });
    const M = make(['async function reelBeats('], { rp: (p, n) => path.join(p, 'reel', n), reelTool: async () => { M.open(B); return { ok: true, bpm: 120, beats: [1], dur: 9 }; } }); M.open(A);
    const r = await M.reelBeats({ id: 'm1', force: true }); assert.strictEqual(r.bpm, 120); assert.strictEqual(r.beats_user_cleared, 1);
    assert.strictEqual((R(path.join(A, 'reel', 'beats_index.json')) || {})[song].bpm, 120); assert.strictEqual(R(path.join(B, 'reel', 'beats_index.json')), null);
    assert.strictEqual(R(path.join(A, 'reel', 'music.json')).music[0].beats_user, undefined); assert.deepStrictEqual(R(path.join(B, 'reel', 'music.json')).music[0].beats_user, { mul: 2 }); },
  async 'reelBeats：專案裡的相對路徑音樂（沒換專案）照舊'() {
    fs.writeFileSync(path.join(A, 's.wav'), 'x'); J(path.join(A, 'reel', 'music.json'), { music: [{ id: 'm1', file: 's.wav', beats_user: 1 }] }); const M = make(['async function reelBeats('], { rp: (p, n) => path.join(p, 'reel', n), reelTool: async () => ({ ok: true, bpm: 90 }) }); M.open(A);
    const r = await M.reelBeats({ force: true }); assert.strictEqual(r.file, path.join(A, 's.wav')); assert.strictEqual(r.beats_user_cleared, 1); assert.strictEqual(R(path.join(A, 'reel', 'beats_index.json'))[r.file].bpm, 90); },
  async '翻譯字幕：列待翻清單時換專案，工作與譯文都算原專案（訪談、短片）'() {
    for (const kind of ['', 'reel']) { const TR = { job: null }, ran = []; let M; M = make(['async function trCmd('], { TR, trReady: () => ({ ok: true }), trRun: (job, todo) => ran.push([path.basename(job.proj), todo.length]), pyJson: async (s, a, p) => { const proj = p || M.cur(); await null; M.open(B); return { ok: true, todo: proj === A ? [{ h: 'a' }, { h: 'b' }] : [{ h: 'z' }] }; } });
      M.open(A); assert.deepStrictEqual(await M.trCmd({ op: 'start', kind }), { ok: true, running: true, total: 2 }); assert.deepStrictEqual(ran, [['A', 2]]); assert.strictEqual((await M.trCmd({})).job.proj, false); M.open(A); assert.strictEqual((await M.trCmd({})).job.proj, true); } },
  async '外包匯出：產字幕／匯出途中換專案，附檔的內容與檔名都是原專案'() {
    for (const at of ['caption_build.py', 'caption_proof.py']) { const calls = []; let M; const step = (s, p) => { calls.push([s, path.basename(p)]); if (s === at) M.open(B); };
      const cp = { execFile: (exe, args, o, cb) => { step(path.basename(args[3]), args[args.indexOf('--project') + 1]); setImmediate(() => cb(null, 'SRT 3 條 → /x/captions.srt', '')); } };
      M = make(['function captionsBuild(', 'async function proofCmd('], { require: n => n === 'child_process' ? cp : require(n), PYTHON: 'py', ZONE: T, subSpec: () => false, shell: {}, dialog: {}, win: null, pyJson: async (s, a, p) => { step(s, p || M.cur()); return s === 'sub_reuse.py' ? { ok: true, out: a[1] } : { ok: true, dir: path.join(T, 'give') }; } });
      M.open(A); const r = await M.proofCmd('proof_export', {}); assert.deepStrictEqual(calls, [['caption_build.py', 'A'], ['caption_proof.py', 'A'], ['sub_reuse.py', 'A']], at); assert.strictEqual(path.basename(r.atrosub), 'A.atrosub'); } },
  async '外包匯入：選檔或產字幕途中換專案，字幕與比對是同一個（原）專案'() {
    for (const at of ['pick', 'build']) { const calls = []; let M; const cp = { execFile: (exe, args, o, cb) => { calls.push(['build', projArg(args)]); if (at === 'build') M.open(B); setImmediate(() => cb(null, 'SRT 3 條 → /x/captions.srt', '')); } };
      M = make(['function captionsBuild(', 'async function proofCmd('], { require: n => n === 'child_process' ? cp : require(n), PYTHON: 'py', ZONE: T, subSpec: () => false, shell: {}, win: null, dialog: { showOpenDialog: async () => { if (at === 'pick') M.open(B); return { canceled: false, filePaths: ['/x/back.docx'] }; } }, pyJson: async (s, a, p) => { calls.push([a[0], path.basename(p || M.cur())]); return { ok: true }; } });
      M.open(A); await M.proofCmd('proof_import', {}); assert.deepStrictEqual(calls, [['build', 'A'], ['--analyze', 'A']], at); } },
  async '抓素材：確認卡開著時換專案＝不下載，回 project_mismatch'() { const w = web({ ask: M => { M.open(B); return true; } }); w.M.open(A); const r = await w.M.webFetchCmd({ url: 'https://x.test/a.mp4' }); assert.deepStrictEqual([r.ok, r.code, w.got], [false, 'project_mismatch', []]); },
  async '抓素材：下載途中換專案，素材記在原專案'() { const w = web({ ask: () => true, mid: M => M.open(B) }); w.M.open(A); const r = await w.M.webFetchCmd({ url: 'https://x.test/a.mp4' }); assert.strictEqual(r.ok, true); assert.deepStrictEqual(w.got, [['fetch', 'A'], ['extra', 'A', path.join(A, 'w/a.mp4')], ['px', 'A']]); assert.strictEqual(r.result.path, path.join(A, 'w/a.mp4').replace(/\\/g, '/')); },
  async '抓素材：沒換專案照舊下載；不同意照舊擋'() { let w = web({ ask: () => true }); w.M.open(A); assert.strictEqual((await w.M.webFetchCmd({ url: 'https://x.test/a.mp4' })).ok, true); assert.strictEqual(w.got[0][1], 'A'); w = web({ ask: () => false }); w.M.open(A); assert.strictEqual((await w.M.webFetchCmd({ url: 'https://x.test/a.mp4' })).code, 'web_denied'); assert.deepStrictEqual(w.got, []); },
  async '上網確認選「這個專案都允許」：權限只給問的那個專案，不給後來開的'() {
    for (const [resp, want] of [[1, [A]], [0, []], [2, []]]) { const S = {}; let M; M = make(['async function webAsk('], { TEST_MODE: false, WF: { hostOf: () => 'x.test' }, win: null, webMap: k => S[k] || (S[k] = {}), saveSettings() {}, buildMenu() {}, dialog: { showMessageBox: async () => { M.open(B); return { response: resp }; } } }); M.open(A);
      assert.strictEqual(await M.webAsk('https://x.test/a'), resp !== 2); assert.deepStrictEqual(Object.keys(S.ai_web || {}), want.map(p => path.resolve(p))); } },
};
function web(o) { const got = [], n = p => path.basename(p); const M = make(['async function webFetchCmd('], { webErr: c => ({ ok: false, code: c }), aiWebOn: () => false, webAsk: async () => o.ask(M), famName: n, mediaGuard() {}, webAllowed: () => true, sideCli: () => 'c', webSessN: 1, webDirectOn: () => true, TEST_MODE: false, webPush() {}, pxKick: p => got.push(['px', n(p)]),
  WF: { hostOf: () => 'x.test', fetchAsset: async q => { got.push(['fetch', n(q.proj)]); if (o.mid) o.mid(M); return { ok: true, item: { file: 'w/a.mp4', status: 'kept', kind: 'video', name: 'a' } }; }, mediaExtra: (p, f) => got.push(['extra', n(p), f]) } }); return { M, got }; }
(async () => {
  let bad = 0; const only = process.argv[2];
  for (const [k, f] of Object.entries(tests)) { if (only && !k.includes(only)) continue; reset(); let tm; try { await Promise.race([f(), new Promise((_, no) => { tm = setTimeout(() => no(new Error('逾時')), 10000); })]); console.log('✓ ' + k); } catch (e) { bad++; console.log('✗ ' + k + '\n    ' + String(e && e.message || e).replace(/\s+/g, ' ').slice(0, 260)); } clearTimeout(tm); }
  fs.rmSync(T, { recursive: true, force: true }); console.log(bad ? '✗ ' + bad + ' 項沒過' : '✓ 全過'); process.exit(bad ? 1 : 0);
})();
