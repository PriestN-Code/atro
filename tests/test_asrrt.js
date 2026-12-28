/* winasr79：Windows 語音辨識元件第一次用到才下載（desktop/asrrt.js、setup_env.js 的偵測與步驟、modeldl.haveModel 的標記）。跑法：node tests/test_asrrt.js */
'use strict';
const path = require('path'), fs = require('fs'), os = require('os'), assert = require('assert');
const D = path.join(__dirname, '..', 'desktop'), A = require(path.join(D, 'asrrt.js')), S = require(path.join(D, 'setup_env.js')), M = require(path.join(D, 'modeldl.js'));
const mf = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'core', 'models.json'), 'utf8')).models;
const LOC = Object.fromEntries(['zh-TW', 'en', 'ja'].map(l => [l, JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'locales', l + '.json'), 'utf8'))]));
const T = l => (k, v) => { let s = LOC[l][k]; assert(s, l + ' 缺 ' + k); for (const x in v || {}) s = s.split('{' + x + '}').join(v[x]); return s; };
let n = 0; const t = async (name, f) => { await f(); n++; };
(async () => {
  await t('清單：版本與雜湊釘住、只從 PyPI、沒有 cuDNN 套件、不允許打進匯出包', () => {
    for (const k of [A.RT, A.CB]) { const m = mf[k]; assert(m && m.platform === 'windows' && m.redistribute === false && m.unzip.tree && m.installed_marker); for (const f of m.files) { assert(/^[0-9a-f]{64}$/.test(f.sha256) && f.size > 0); assert(f.urls.every(u => u.startsWith('https://files.pythonhosted.org/packages/') && u.endsWith('/' + f.name))); assert(!/cudnn/i.test(f.name)); } }
    assert.deepStrictEqual(mf[A.RT].files.map(f => f.name.split('-').slice(0, 2).join(' ')), ['faster_whisper 1.2.1', 'ctranslate2 4.9.1', 'av 16.1.0']);
    assert(mf[A.RT].unzip.drop.includes('cudnn*.dll')); assert(!S.WHISPER_PKGS.windows.some(p => /cudnn/.test(p)));
  });
  const B = 'C:\\Program Files\\Atro\\resources\\bundle', o = has => ({ win: true, bundle: B, python: B + '\\python\\python.exe', pyExtra: 'C:\\u\\Atro\\pylib', mf, root: 'C:\\u\\Atro\\models', exists: p => has(String(p).replace(/\//g, '\\')) });
  await t('裝好了沒：三處任一處齊了＝有；少一個套件＝沒有；不是全包版／自訂 Python＝照舊', () => {
    assert(!A.ready(o(() => false)));
    assert(A.ready(o(p => p.startsWith(B + '\\python\\Lib\\site-packages\\'))));
    assert(A.ready(o(p => p.startsWith('C:\\u\\Atro\\pylib\\Lib\\site-packages\\'))), '舊版精靈裝在 pylib 的不重抓');
    assert(A.ready(o(p => p.startsWith('C:\\u\\Atro\\models\\' + mf[A.RT].dir + '\\site\\'))));
    assert(!A.ready(o(p => p.endsWith('faster_whisper') || p.endsWith('ctranslate2'))), '少 av');
    assert(A.ready(Object.assign(o(() => false), { bundle: '' }))); assert(A.ready(Object.assign(o(() => false), { win: false })));
    assert(A.ready(Object.assign(o(() => false), { python: 'D:\\my\\venv\\Scripts\\python.exe' })));
    assert(!A.ready(Object.assign(o(() => false), { python: B.toLowerCase() + '\\python\\python.exe' })), '大小寫不同仍是內附');
  });
  await t('要不要問：會用到語音辨識的才問；逐字稿做完了不問；背景重算不問', () => {
    const y = (a, m, s) => assert(A.needs(a, m || 'talk', s), JSON.stringify(a)), no = (a, m, s) => assert(!A.needs(a, m || 'talk', s), JSON.stringify(a)), done = { transcript: { state: 'done' } };
    y({ action: 'only', step: 'transcript' }); y({ action: 'only', step: 'transcript' }, 'talk', done); y({ action: 'group', step: 'analyze' }); y({ action: 'group', step: 'full' }); y({ action: 'group', step: 'sub' }); y({ action: 'start' }); y({}); y({ action: 'queue', items: ['align', 'transcript'] }); y({ action: 'from', step: 'sync' });
    no({ action: 'group', step: 'full' }, 'talk', done); no({ action: 'group', step: 'camswitch' }); no({ action: 'queue', items: ['align', 'camswitch', 'mp4'] }); no({ action: 'only', step: 'mp4' }); no({ action: 'auto_stale' }); no({ action: 'sync_fix' }); no({ action: 'from', step: 'switch' });
    y({ action: 'start' }, 'reel'); y({ action: 'group', step: 'analyze' }, 'reel'); y({ action: 'only', step: 'speech' }, 'reel'); no({ action: 'group', step: 'arrange' }, 'reel'); no({ action: 'only', step: 'windows' }, 'reel');
  });
  await t('確認框：大小、來源、條款都在；有 NVIDIA 才列顯示卡加速；沒有＝說明走 CPU；三語沒有漏字', () => {
    const nv = { nvidia: true, device: 'cpu', reason: 'no_cublas', gpu: 'NVIDIA GeForce RTX 5070 Ti' }, no = { nvidia: false, device: 'cpu', reason: 'no_nvidia' };
    for (const l of ['zh-TW', 'en', 'ja']) for (const d of [nv, no, { nvidia: true, device: 'cuda', gpu: 'X' }, { nvidia: true, device: 'cpu', reason: 'driver_old' }, null]) {
      const q = A.askSpec({ mf, diag: d, cpuMin: '21～42', modelGb: 1.5 }, T(l)), all = JSON.stringify(q.spec); assert(!/\{\w+\}/.test(all), all); assert(all.includes('PyPI')); assert(/Intel/.test(q.spec.note) && /NVIDIA/.test(q.spec.note));
      assert.strictEqual(q.keys.length, q.spec.buttons.length); assert.strictEqual(q.keys[q.spec.buttons.findIndex(b => b.cancel)], 'later'); assert.strictEqual(q.keys[q.spec.buttons.findIndex(b => b.primary)], 'now'); assert(q.keys.includes('terms') && q.keys.includes('import'));
      assert.strictEqual(q.gpu, d === nv); assert.strictEqual(q.keys.includes('cpu'), d === nv);
    }
    const g = A.askSpec({ mf, diag: nv }, T('zh-TW')), c = A.askSpec({ mf, diag: no, cpuMin: '21～42' }, T('zh-TW'));
    assert.strictEqual(g.spec.buttons[0].label, '同意並下載（581 MB）'); assert.strictEqual(c.spec.buttons[0].label, '同意並下載（53 MB）'); assert(c.spec.list.some(x => /沒有 NVIDIA 顯示卡.*21～42 分鐘/.test(x.text)));
  });
  S.setLocale({ t: k => LOC['zh-TW'][k] || k });
  const ctx = (ready, ok) => ({ platform: 'windows', bundle: B, appDir: 'C:\\u\\Atro', zone: path.join(__dirname, '..'), homedir: 'C:\\u', env: {}, tools: { python: B + '\\python\\python.exe', whisper: { python: B + '\\python\\python.exe' } }, asrSites: ['C:\\s'], asrReady: ready, exists: () => true, run: async (f, a) => /faster_whisper/.test(a.join(' ')) ? (assert(a.includes('C:\\s')), ok ? { ok: true, text: 'faster-whisper 1.2.1' } : { ok: false, text: "ModuleNotFoundError: No module named 'faster_whisper'" }) : { ok: true, text: '3.12.8' }, mpvExe: () => 'x' });
  await t('安裝精靈：沒裝＝「第一次用時下載」不算缺；全部安裝不含它；指定才走下載器、不用 pip', async () => {
    let d = await S.detect(ctx(false, false)), w = d.items.find(i => i.key === 'whisper'); assert.strictEqual(w.state, 'later'); assert(/第一次做逐字稿時下載（約 53 MB）/.test(w.note));
    const po = { platform: 'windows', bundle: B, pyExtra: 'C:\\u\\Atro\\pylib', zone: 'C:\\z', appDir: 'C:\\u\\Atro' };
    assert(!S.plan(d, Object.assign({ keys: [] }, po)).steps.some(s => s.item === 'whisper'));
    const s = S.plan(d, Object.assign({ keys: ['whisper'] }, po)).steps; assert.strictEqual(s.length, 1); assert(/model_dl\.py$/.test(s[0].args[3]) && s[0].args.slice(-2).join() === 'ensure,' + A.RT && !s[0].args.includes('pip'));
    d = await S.detect(ctx(true, true)); assert.strictEqual(d.items.find(i => i.key === 'whisper').state, 'ok');
    d = await S.detect(ctx(true, false)); assert.strictEqual(d.items.find(i => i.key === 'whisper').state, 'missing', '檔在但載不起來＝照舊標缺');
  });
  await t('haveModel：解開後原檔刪了，看標記檔', () => {
    const r = fs.mkdtempSync(path.join(os.tmpdir(), 'asrrt-')); try { assert(!M.haveModel(A.RT, mf[A.RT], r, r, {})); const f = path.join(r, mf[A.RT].dir, ...mf[A.RT].installed_marker.split('/')); fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, ''); assert(M.haveModel(A.RT, mf[A.RT], r, r, {})); } finally { fs.rmSync(r, { recursive: true, force: true }); }
  });
  await t('打包清單：asrrt.js 有進 asar；bundle 不再釘語音辨識套件', () => {
    assert(/^ {2}- asrrt\.js/m.test(fs.readFileSync(path.join(D, 'electron-builder.yml'), 'utf8'))); const p = JSON.parse(fs.readFileSync(path.join(D, 'build', 'bundle_win.json'), 'utf8')).python.packages; assert(!p.some(x => /^(faster-whisper|ctranslate2|av)\b/.test(x))); for (const k of ['onnxruntime', 'tokenizers', 'pyyaml', 'tqdm', 'huggingface_hub', 'numpy']) assert(p.some(x => x.startsWith(k)), k);
  });
  await t('短片聽寫：等下載時換了專案，仍跑在按下去那時的專案；先不要＝不跑；背景補做不問', async () => {
    const src = fs.readFileSync(path.join(D, 'main.js'), 'utf8'), a = src.indexOf('async function reelAsr(a) {'), fn = src.slice(a, src.indexOf('\n}\n', a) + 2);
    const mk = gate => new Function('gate', 'fs', 'path', 'os', `let PROJECT = 'A', asked = 0, ran = []; const TOOLS = {}, home = x => x, LOCUI = { t: k => k }, asrReady = () => false, asrGate = async () => { asked++; PROJECT = 'B'; return gate; }, reelTool = async (k, s, e, t, p, o) => { ran.push(o.proj); return { ok: true }; };\n${fn}\nreturn { run: reelAsr, ran, asked: () => asked };`)(gate, fs, path, os);
    let m = mk(true); assert((await m.run({})).ok); assert.deepStrictEqual(m.ran, ['A']);
    m = mk(false); assert.strictEqual((await m.run({})).error, 'asr.rt.notNow'); assert.deepStrictEqual(m.ran, []);
    m = mk(true); assert((await m.run({ bg: true })).error); assert.strictEqual(m.asked(), 0);
  });
  console.log('OK test_asrrt ' + n);
})().catch(e => { console.error(e); process.exit(1); });
