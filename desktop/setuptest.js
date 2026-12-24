/* 安裝精靈核心單元測試（W9 2026-11-17）：node desktop/setuptest.js
   只用假資料與假 spawn，不安裝、不刪任何東西：dry-run 步驟清單（Mac／Windows）、舊 venv 相容、選配分開、失敗重試、記錄檔、檢查清單、沒有金鑰。 */
'use strict';
const S = require('./setup_env'), fs = require('fs'), os = require('os'), path = require('path'), { EventEmitter } = require('events');
let pass = 0, fail = 0; const ok = (c, m) => { if (c) pass++; else { fail++; console.log('✗ ' + m); } };
const st = (pf, miss, extra) => Object.assign({ platform: pf, appDir: pf === 'windows' ? 'C:\\Users\\a\\AppData\\Roaming\\剪輯指令台' : '/Users/a/Library/Application Support/剪輯指令台', brew: true, items: S.ITEMS.map(i => ({ key: i.key, state: miss.includes(i.key) ? 'missing' : 'ok' })) }, extra || {});
const items = p => p.steps.map(s => s.item).join(',');
(async () => {
  // 1. Mac 全缺、沒 Homebrew：先裝 Homebrew，venv 建在 App 資料夾，必要項全列、選配不列
  let p = S.plan(st('mac', S.ITEMS.map(i => i.key), { brew: false }), { homedir: '/Users/a' });
  ok(items(p) === 'brew,python,ffmpeg,mpv,venv,venv,venv,whisper', 'mac 全缺步驟 ' + items(p));
  ok(p.venv === '/Users/a/Library/Application Support/剪輯指令台/venv', 'mac venv 位置 ' + p.venv);
  ok(p.steps[0].askpass && p.steps[0].env.NONINTERACTIVE === '1', 'Homebrew 走系統密碼視窗');
  ok(p.steps[4].show === '/opt/homebrew/bin/python3.12 -m venv "/Users/a/Library/Application Support/剪輯指令台/venv"', 'venv 指令 ' + p.steps[4].show);
  ok(p.steps[7].args.includes('mlx-whisper') && p.steps[7].file.endsWith('/venv/bin/python'), 'mac 語音辨識裝進新 venv');
  ok(!p.steps.some(s => s.item === 'llm' || s.item === 'ai'), '選配預設不裝');
  // 2. 有 Homebrew：不裝 Homebrew；Intel 的 brew 路徑照偵測
  p = S.plan(st('mac', ['ffmpeg'], { brewPath: '/usr/local/bin/brew' }));
  ok(items(p) === 'ffmpeg' && p.steps[0].file === '/usr/local/bin/brew', '只缺 ffmpeg ' + items(p));
  // winnv：Windows 全包版缺語音辨識＝用內附 Python 的 pip，裝到使用者資料夾
{ const R = String.raw, B = R`C:\App\resources\bundle`, bp = B + R`\python\python.exe`, px = R`C:\U\pyextra`, st2 = st('windows', ['whisper']);
  Object.assign(st2.items.find(i => i.key === 'venv'), { state: 'ok', venv: bp });
  const p2 = S.plan(st2, { bundle: B, pyExtra: px }), a = p2.steps[0].args;
  ok(p2.steps.length === 1 && p2.steps[0].file === bp && a[a.indexOf('--prefix') + 1] === px && p2.steps[0].env.PIP_USER === '0', '全包版 whisper 裝到 pyextra ' + p2.steps.map(x => x.show).join(' | '));
  ok(!S.plan(st2, {}).steps[0].args.includes('--prefix'), '非全包版不加 --prefix');
  const good = R`C:\good\venv\Scripts\python.exe`, bad = R`C:\bad\venv\Scripts\python.exe`, own = R`D:\Py\python.exe`, has = x => x.startsWith(R`C:\good`);
  ok(S.bundleWhisperPy('', bp, has) === bp && S.bundleWhisperPy(bad, bp, has) === bp && S.bundleWhisperPy(good, bp, has) === good && S.bundleWhisperPy(own, bp, has) === own, 'bundleWhisperPy：空／缺套件的 venv 用內附，好的 venv 與自訂照舊'); }
// 3. 舊 venv（~/venvs/editdesk）在、只缺語音辨識：裝進舊 venv，不另建
  const s3 = st('mac', ['whisper']); s3.items.find(i => i.key === 'venv').venv = '/Users/a/venvs/editdesk/bin/python';
  p = S.plan(s3);
  ok(items(p) === 'whisper' && p.steps[0].file === '/Users/a/venvs/editdesk/bin/python' && p.venv === '/Users/a/venvs/editdesk', '舊 venv 相容 ' + p.venv);
  ok(!p.steps[0].args.includes('--upgrade'), '套件不加 --upgrade（舊 venv 的版本不動）');
  // 4. 全都好：沒有步驟
  ok(S.plan(st('mac', [])).steps.length === 0, '全好沒有步驟');
  // 5. 選配：Mac 影像模型（C4-5：不再裝 Homebrew 版 llama.cpp，模型走 core/model_dl.py）、AI 終端機
  const vlm = { model_id: 'qwen3vl-8b-q4', tier: 'A', managed: true, exe_ok: true, name: '千問 Qwen3-VL 8B', gb: 6.2 };
  p = S.plan(st('mac', ['llm', 'ai'], { vlm, zone: '/Z' }), { keys: ['llm', 'ai'], homedir: '/Users/a' });
  ok(items(p) === 'llm,ai', '選配步驟 ' + items(p));
  ok(p.steps[0].args.join(' ') === '-I -X utf8 /Z/core/model_dl.py ensure qwen3vl-8b-q4' && !p.steps.some(x => /brew/.test(x.show || '')), '模型下載走 model_dl，沒有 brew install llama.cpp ' + p.steps[0].show);
  ok(p.steps[1].show.includes('https://claude.ai/install.sh'), 'Claude Code 官方安裝器');
  p = S.plan(st('mac', ['llm'], { vlm: Object.assign({}, vlm, { tier: 'C' }), zone: '/Z' }), { keys: ['llm'] }); ok(p.steps.length === 0, 'C 級電腦不下載看圖模型');
  p = S.plan(st('mac', ['llm'], { vlm: Object.assign({}, vlm, { managed: false }), zone: '/Z' }), { keys: ['llm'] }); ok(p.steps.length === 0, '自訂模型路徑不替使用者下載');
  p = S.plan(st('mac', ['llm'], { vlm: Object.assign({}, vlm, { exe_ok: false }), zone: '/Z' }), { keys: ['llm'] }); ok(p.steps[0].kind === 'manual' && !/Homebrew/.test(p.steps[0].label) , '沒有 llama-server＝只說明（不替使用者裝 Homebrew）');
  p = S.plan(st('mac', ['llm', 'venv', 'python'], { vlm, zone: '/Z' }), { keys: ['llm'] });
  ok(items(p) === 'python,venv,venv,venv,llm', '影像模型要 venv 時連帶建 ' + items(p));
  p = S.plan(st('mac', ['llm'], { vlm, zone: '/Z', brew: false }), { keys: ['llm'] }); ok(items(p) === 'llm', '只缺 llm、沒有 Homebrew：不為了 llm 裝 Homebrew ' + items(p));
  p = S.plan(st('mac', ['asr_model'], { zone: '/Z', asr_miss: ['qwen3-asr-1.7b'] }), { keys: ['asr_model'] });
  ok(items(p) === 'asr_model' && p.steps[0].args.includes('qwen3-asr-1.7b'), '逐字稿模型只下載缺的 ' + items(p));
  // 6. Windows 全缺
  p = S.plan(st('windows', S.ITEMS.map(i => i.key)));
  ok(items(p) === 'python,ffmpeg,mpv,venv,venv,venv,whisper', 'win 全缺步驟 ' + items(p));
  ok(p.venv === 'C:\\Users\\a\\AppData\\Roaming\\剪輯指令台\\venv', 'win venv 位置 ' + p.venv);
  ok(p.steps[0].file === 'winget' && p.steps[0].args.includes('Python.Python.3.12') && p.steps[0].args.includes('user'), 'win Python 用 winget（使用者範圍）');
  ok(p.steps[2].kind === 'manual', 'win mpv 手動');
  ok(p.steps[3].show.startsWith('py -3.12 -m venv'), 'win venv 用 py 啟動器 ' + p.steps[3].show);
  ok(p.steps[4].file === 'C:\\Users\\a\\AppData\\Roaming\\剪輯指令台\\venv\\Scripts\\python.exe', 'win venv python ' + p.steps[4].file);
  ok(p.steps[6].args.includes('faster-whisper==1.2.1'), 'win faster-whisper 版本');
  p = S.plan(st('windows', ['llm', 'ai']), { keys: ['llm', 'ai'] });
  ok(p.steps[0].kind === 'manual' && p.steps[1].file === 'powershell.exe', 'win 選配（沒偵測資訊＝只說明） ' + items(p));
  { const wv = { model_id: 'qwen3vl-8b-q4', tier: 'A', name: 'Qwen3-VL 8B', gb: 6, managed: true, exe_ok: true };   /* winmon：Windows 看圖模型自動下載 */
    p = S.plan(st('windows', ['llm'], { vlm: wv, zone: 'C:\Z' }), { keys: ['llm'] });
    ok(items(p) === 'llm' && p.steps[0].kind === 'run' && /model_dl\.py$/.test(p.steps[0].args[3]) && p.steps[0].args.slice(-2).join() === 'ensure,qwen3vl-8b-q4', 'win 影像模型自動下載 ' + JSON.stringify(p.steps.map(x => x.kind + ':' + x.item)));
    p = S.plan(st('windows', ['llm'], { vlm: Object.assign({}, wv, { tier: 'C' }), zone: 'C:\Z' }), { keys: ['llm'] }); ok(p.steps.length === 0, 'win C 級不下載');
    p = S.plan(st('windows', ['llm'], { vlm: Object.assign({}, wv, { exe_ok: false, managed: false }), zone: 'C:\Z' }), { keys: ['llm'] }); ok(p.steps.length === 1 && p.steps[0].kind === 'manual' && !/Homebrew|手動/.test(p.steps[0].label), 'win 沒有 llama-server＝清楚說明'); }
  S.setLocale(require('../locales/i18n.js').load(path.join(__dirname, '..', 'locales')));   // 步驟文字在語言檔（沒交＝只回鍵名）
  // 7. dry-run：不 spawn、全部列出、manual 回報
  let spawned = 0, lines = [], states = [];
  p = S.plan(st('windows', S.ITEMS.map(i => i.key)));
  let r = await S.run(p, { dryRun: true, spawn: () => { spawned++; }, onLog: l => lines.push(l), onStep: e => states.push(e.state) });
  ok(r.ok && spawned === 0 && r.manual.join() === '2', 'dry-run 不執行 ' + JSON.stringify(r));
  ok(lines.filter(l => /［\d+／7］/.test(l)).length === 7, 'dry-run 每步一行');
  ok(states.filter(x => x === 'dry').length === 6 && states.includes('manual'), 'dry-run 狀態');
  // 8. 真的跑（假 spawn）：第 2 步失敗停住、記錄檔、重試從第 2 步
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'w9setup-')), logFile = path.join(tmp, 'logs', 'setup.log');
  const fake = code => (file, args) => { const e = new EventEmitter(); e.stdout = new EventEmitter(); e.stderr = new EventEmitter(); setTimeout(() => { e.stdout.emit('data', 'hello ' + path.basename(file) + '\nworld'); e.emit('close', code(file, args)); }, 5); return e; };
  p = S.plan(st('mac', ['ffmpeg', 'mpv', 'whisper']));
  let calls = [];
  r = await S.run(p, { logFile, spawn: fake((f, a) => { calls.push(a.join(' ')); return a.includes('mpv') ? 1 : 0; }) });
  ok(!r.ok && r.failed === 1 && r.code === 1 && calls.length === 2, '失敗停在第 2 步 ' + JSON.stringify(r));
  const lg = fs.readFileSync(logFile, 'utf8');
  ok(/hello brew/.test(lg) && /world/.test(lg) && /✗ 失敗/.test(lg), '記錄檔有輸出與失敗');
  calls = []; r = await S.run(p, { from: r.failed, logFile, spawn: fake((f, a) => { calls.push(a.join(' ')); return 0; }) });
  ok(r.ok && calls.length === 2 && calls[0] === 'install mpv', '重試從失敗那步 ' + calls);
  r = await S.run(p, { spawn: () => { throw new Error('ENOENT'); } });
  ok(!r.ok && r.failed === 0, '指令不存在＝失敗');
  fs.rmSync(tmp, { recursive: true, force: true });
  // 9. detect（假環境）
  const ctx = (o) => Object.assign({ haveModel: () => true, platform: 'mac', arch: 'arm64', appDir: '/A', homedir: '/Users/a', tools: { python: '/v/bin/python', ffmpeg: '/f/ffmpeg', ffprobe: '/f/ffprobe', whisper: { python: '/v/bin/python' }, vlm: { start_cmd: '/b/llama-server -m ~/m/a.gguf --mmproj ~/m/b.gguf' } },
    exists: f => ['/v/bin/python', '/b/llama-server', '/Users/a/m/a.gguf', '/Users/a/m/b.gguf', '/opt/homebrew/bin/brew'].includes(f), which: () => '', run: async () => ({ ok: true, text: '3.12.9' }), libmpv: () => '/l/libmpv.2.dylib', cli: () => ({ claude: '/c' }) }, o || {});
  let d = await S.detect(ctx());
  ok(d.items.every(i => i.state === 'ok') && d.brew === true, '全好 ' + d.items.filter(i => i.state !== 'ok').map(i => i.key));
  ok(d.items.filter(i => i.need === 'optional').map(i => i.key).join() === 'llm,asr_model,ai', '選配分開');
  const sp = '/Users/a/Library/Application Support/剪輯指令台/models/q'; d = await S.detect(ctx({ tools: { python: '/v/bin/python', ffmpeg: '/f/ffmpeg', ffprobe: '/f/ffprobe', whisper: { python: '/v/bin/python' }, vlm: { start_cmd: '/b/llama-server -m "' + sp + '/a.gguf" --mmproj "' + sp + '/b.gguf" -ngl 99' } }, exists: f => ['/v/bin/python', '/b/llama-server', sp + '/a.gguf', sp + '/b.gguf', '/opt/homebrew/bin/brew'].includes(f) }));
  ok(d.items.find(i => i.key === 'llm').state === 'ok', 'C4-4：模型路徑有空白（Application Support）加引號也偵測得到 ' + JSON.stringify(d.items.find(i => i.key === 'llm')));
  // 9a. C4-5：我們管的千問模型沒下載＝中性 later（不是紅）；C 級說明簡化挑選；自訂路徑缺檔照舊紅；Mac 多一項逐字稿模型
  S.setLocale(require('../locales/i18n.js').load(path.join(__dirname, '..', 'locales')));
  const mdl = '/Users/a/Library/Application Support/剪輯指令台/models/qwen3vl-8b-q4/Qwen3VL-8B-Instruct-Q4_K_M.gguf', mmp = mdl.replace('Qwen3VL-8B-Instruct-Q4_K_M', 'mmproj-Qwen3VL-8B-Instruct-F16');
  const base = { zone: path.join(__dirname, '..'), memGb: 16, appDir: '/A', modelsRoot: '/nonexistent/models', homedir: '/nonexistent/home', tools: { python: '/v/bin/python', ffmpeg: '/f/ffmpeg', ffprobe: '/f/ffprobe', whisper: { python: '/v/bin/python' }, vlm: { start_cmd: '/b/llama-server -m "' + mdl + '" --mmproj "' + mmp + '" -ngl 99' } }, exists: f => ['/v/bin/python', '/b/llama-server', '/opt/homebrew/bin/brew'].includes(f) };
  d = await S.detect(ctx(base)); let it = d.items.find(i => i.key === 'llm');
  ok(it.state === 'later' && /第一次用到時下載/.test(it.note) && /千問 Qwen3-VL 8B/.test(it.note) && /預設用千問/.test(it.hint) && !/brew/.test(it.note), 'C4-5：模型沒下載＝later ' + JSON.stringify(it));
  ok(d.vlm && d.vlm.managed && d.vlm.model_id === 'qwen3vl-8b-q4' && d.vlm.exe_ok && d.zone === base.zone, 'detect 回 vlm 資訊給 plan');
  const m4 = '/Users/a/Library/Application Support/剪輯指令台/models/qwen3vl-4b-q4/Qwen3VL-4B-Instruct-Q4_K_M.gguf';   /* C 級（6 GB）時 tools 展開出來的是 4B 檔 */
  d = await S.detect(ctx(Object.assign({}, base, { memGb: 6, tools: Object.assign({}, base.tools, { vlm: { start_cmd: '/b/llama-server -m "' + m4 + '" --mmproj "' + m4.replace('Qwen3VL-4B-Instruct-Q4_K_M', 'mmproj-Qwen3VL-4B-Instruct-F16') + '"' } }) }))); it = d.items.find(i => i.key === 'llm'); ok(it.state === 'later' && /簡化挑選/.test(it.note), 'C 級電腦：簡化挑選說明 ' + it.note);
  d = await S.detect(ctx(Object.assign({}, base, { tools: Object.assign({}, base.tools, { vlm: { start_cmd: '/b/llama-server -m /x/custom.gguf --mmproj /x/cm.gguf' } }) }))); ok(d.items.find(i => i.key === 'llm').state === 'missing' && !d.vlm.managed, '自訂模型缺檔照舊紅（missing）');
  d = await S.detect(ctx(Object.assign({}, base, { exists: f => ['/v/bin/python', mdl, mmp].includes(f) }))); ok(d.items.find(i => i.key === 'llm').state === 'missing' && /llama-server/.test(d.items.find(i => i.key === 'llm').note), '沒有 llama-server 仍是紅（說明）');
  d = await S.detect(ctx(Object.assign({}, base, { exists: f => ['/v/bin/python', '/b/llama-server', mdl, mmp].includes(f) }))); ok(d.items.find(i => i.key === 'llm').state === 'ok', '模型在＝ok');
  d = await S.detect(ctx(Object.assign({}, base, { haveModel: () => false }))); const am = d.items.find(i => i.key === 'asr_model'); ok(am && am.state === 'later' && /第一次做逐字稿/.test(am.note) && d.asr_miss.length === 2, 'Mac：逐字稿模型 later ' + JSON.stringify(am));
  d = await S.detect(ctx(Object.assign({}, base, { platform: 'windows', haveModel: () => false }))); ok(!d.items.some(i => i.key === 'asr_model'), 'Windows 沒有逐字稿模型項（沒有 MLX）');
  d = await S.detect(ctx({ haveModel: () => false, tools: {}, exists: () => false, run: async () => ({ ok: false, text: '' }), libmpv: () => '', cli: () => ({}) }));
  ok(d.items.every(i => i.state === 'missing' || (i.key === 'asr_model' && i.state === 'later')) && d.brew === false, '全缺 ' + d.items.filter(i => i.state === 'ok').map(i => i.key));
  ok(d.items.find(i => i.key === 'venv').detail === '/A/venv', '缺 venv 時顯示要建的位置');
  ok(/剪輯照常/.test(d.items.find(i => i.key === 'ai').note), '沒 AI 說明剪輯照常');
  // 9b. N2 全包版：內附的 ffmpeg／libmpv／Python／語音辨識標「已內附」，不是內附的不標
  const B = '/App/Resources/bundle';
  d = await S.detect(ctx({ bundle: B, tools: { python: B + '/python/bin/python3', ffmpeg: B + '/bin/ffmpeg', ffprobe: B + '/bin/ffprobe', whisper: { python: B + '/python/bin/python3' }, vlm: {} },
    exists: f => f.startsWith(B), libmpv: () => B + '/lib/libmpv.2.dylib' }));
  const bd = k => !!(d.items.find(i => i.key === k) || {}).bundled;
  ok(['ffmpeg', 'mpv', 'venv', 'whisper', 'python'].every(bd) && !bd('llm') && !bd('ai'), '全包版已內附 ' + d.items.filter(i => i.bundled).map(i => i.key));
  d = await S.detect(ctx());
  ok(!d.items.some(i => i.bundled), '一般版不標已內附');
  // 9c. bundlefix：Mac 全包版元件被判缺少＝只給「重新下載 Atro」手動步驟；絕不 pip 進 .app、不裝 Homebrew
  { const B2 = '/Applications/Atro.app/Contents/Resources/bundle', bpy = B2 + '/python/bin/python3';
    const stB = (miss, extra) => st('mac', miss, Object.assign({ brew: false }, extra));
    let q = S.plan(stB(['whisper'], { items: stB(['whisper']).items.map(i => i.key === 'venv' ? Object.assign({}, i, { state: 'ok', venv: bpy }) : i) }), { bundle: B2, appDir: '/h' });
    ok(q.steps.length === 1 && q.steps[0].kind === 'manual' && q.steps[0].item === 'whisper' && !q.steps.some(x => /pip|brew/.test(x.show || '')), 'bundlefix：內附 Python 缺語音辨識＝手動，不 pip 進 .app ' + items(q));
    q = S.plan(stB(S.ITEMS.map(i => i.key)), { bundle: B2, appDir: '/h' });
    ok(q.steps.length && q.steps.every(x => x.kind === 'manual' || /model_dl\.py/.test(x.show)) && !q.steps.some(x => x.item === 'brew' || /brew|pip|venv/.test(x.file + ' ' + (x.args || []).join(' '))), 'bundlefix：全缺也不提議 Homebrew／pip／建 venv ' + items(q));
    ok(/Atro/.test(q.steps[0].show) && !/brew/i.test(q.steps[0].show), 'bundlefix：手動步驟文字是重新下載 Atro');
    q = S.plan(st('mac', ['ffmpeg'], { brewPath: '/opt/homebrew/bin/brew' }), { homedir: '/Users/a' });
    ok(q.steps[0].kind === 'run' && q.steps[0].args[0] === 'install', 'bundlefix：一般版（沒有 bundle）仍照舊走 Homebrew');
    const slowSt = stB(['venv', 'whisper']); slowSt.items = slowSt.items.map(i => ['venv', 'whisper'].includes(i.key) ? Object.assign({}, i, { why: 'slow' }) : i);
    ok(S.plan(slowSt, { bundle: B2, appDir: '/h' }).steps.length === 0, 'bundlefix：偵測逾時（why:slow）不排安裝步驟');
    const ds = await S.detect(ctx({ bundle: B2, tools: { python: bpy, ffmpeg: B2 + '/bin/ffmpeg', ffprobe: B2 + '/bin/ffprobe', whisper: { python: bpy }, vlm: {} }, exists: f => f.startsWith(B2), libmpv: () => B2 + '/lib/libmpv.2.dylib', run: async () => ({ ok: false, text: '', timeout: true }) }));
    ok(['venv', 'whisper', 'ffmpeg'].every(k => (ds.items.find(i => i.key === k) || {}).why === 'slow'), 'bundlefix：指令逾時標 why:slow，不當成缺少原因'); }
  // 10. 檔案裡沒有金鑰／token
  for (const f of ['setup_env.js', 'setup.html']) { const t = fs.existsSync(path.join(__dirname, f)) ? fs.readFileSync(path.join(__dirname, f), 'utf8') : ''; ok(!/sk-[A-Za-z0-9]{10}|ghp_[A-Za-z0-9]{10}|hf_[A-Za-z0-9]{10}|api[_-]?key\s*[:=]|Bearer\s+[A-Za-z0-9]/i.test(t), f + ' 不含金鑰'); }
  // 11. 按鈕文字 ≤6 字、不加括號
  const html = fs.existsSync(path.join(__dirname, 'setup.html')) ? fs.readFileSync(path.join(__dirname, 'setup.html'), 'utf8') : '';
  const btns = [...html.matchAll(/data-btn="([^"]*)"/g)].map(m => m[1]);
  ok(btns.length >= 4 && btns.every(b => [...b].length <= 6 && !/[()（）〔〕]/.test(b)), '按鈕文字 ' + btns.join('／'));
  // 12. N2 登入狀態三分（authParse／authExpired）：真 CLI 的狀態輸出與登入失效訊息
  ok(S.authParse('claude', 0, '{"loggedIn": true, "authMethod": "claude.ai"}') === 'ok', 'claude 已登入');
  ok(S.authParse('claude', 1, '{"loggedIn": false}') === 'out', 'claude 沒登入');
  ok(S.authParse('codex', 0, 'Logged in using ChatGPT') === 'ok' && S.authParse('codex', 1, 'Not logged in') === 'out', 'codex 已登入／沒登入');
  ok(S.authParse('codex', 1, 'Error: refresh token was already used') === 'expired', 'codex 狀態指令說過期');
  ok(S.authParse('claude', null, '') === null, '查不出來＝null');
  ok(S.authExpired('\x1b[31mAPI Error: 401 {"type":"error","error":{"type":"authentication_error"}} · Please run /login\x1b[0m'), 'claude 401（含控制碼）');
  ok(S.authExpired('■ unexpected status 401 Unauthorized: Your access token could not be refreshed'), 'codex 401');
  ok(S.authExpired('OAuth token has expired. Please obtain a new token'), 'OAuth token expired');
  ok(!S.authExpired('這個字幕的時間碼過期了，token 數量 401 個') && !S.authExpired('Logged in using ChatGPT') && !S.authExpired(''), '一般文字不算過期');
  // 13. aiboard（2026-12-07）：失敗白話原因（U2）、遮罩（D3）、求救提示詞（U1／D6）、登入後試一句（D4，用假 CLI 真的跑子程序）
  {
    const W = (t, st) => S.failWhy(t, st || 'install');
    const cases = [
      ['net', 'curl: (6) Could not resolve host: claude.ai'], ['net', 'Invoke-RestMethod : The remote name could not be resolved: \'claude.ai\''],
      ['proxy', 'curl: (56) Received HTTP code 407 from proxy after CONNECT'], ['cert', 'curl: (60) SSL certificate problem: unable to get local issuer certificate'],
      ['cert', 'The revocation function was unable to check revocation for the certificate.'], ['av', 'The process cannot access the file \'C:\\Users\\a\\.local\\bin\\claude.exe\' because it is being used by another process.'],
      ['arch32', 'Claude Code does not support 32-bit Windows.'], ['cmd', "'irm' is not recognized as an internal or external command,\r\noperable program or batch file."],
      ['policy', 'install.ps1 cannot be loaded because running scripts is disabled on this system.'], ['disk', 'write error: No space left on device'],
      ['keychain', 'Failed to save credentials: errSecInteractionNotAllowed (keychain locked)'], ['port', 'Error: failed to start login server: Address already in use (os error 48)'],
      ['path', "'claude' is not recognized as the name of a cmdlet"]];
    const bad = cases.filter(([k, t]) => W(t) !== k); ok(!bad.length, 'U2：常見安裝錯誤都對到原因 ' + JSON.stringify(bad.map(([k, t]) => [k, W(t)])));
    ok(W('\x1b[31mcurl: (7) Failed to connect to claude.ai port 443\x1b[0m') === 'net', 'U2：去控制碼後再比');
    ok(W('Your organization does not have access to Claude Code', 'login') === 'plan' && W("You've hit your usage limit. Upgrade to Pro or try again in 2 days", 'probe') === 'quota', 'U2：方案不含／額度用完（Codex 額度訊息含 Upgrade to Pro 仍是額度）');
    ok(W('HTTP 403 Forbidden', 'install') !== 'plan' && W('HTTP 403 Forbidden', 'login') === 'plan', 'U2：安裝時的 403 不當成方案問題');
    ok(W('Starting local login server on http://localhost:1455.\r\nIf your browser did not open, navigate to this URL\r\nLogin was not completed', 'login') === '' && W('Opening browser to sign in…\r\nPaste code here if prompted > fail\r\nLogin failed.', 'login') === '', 'U2：一般登入輸出不亂猜原因');
    ok(W('') === '' && W('random text') === '', 'U2：認不出來回空字串');
    const zh = require('../locales/i18n.js').load(path.join(__dirname, '..', 'locales'));
    const keys = [...new Set(cases.map(c => c[0]).concat(['plan', 'quota']))];
    for (const lg of ['zh-TW', 'en', 'ja']) { const miss = keys.filter(k => zh.t('side.why.' + k, null, lg) === 'side.why.' + k || zh.t('side.next.' + k, null, lg) === 'side.next.' + k); ok(!miss.length, 'U2：' + lg + ' 每個原因都有白話說明與下一步 ' + miss.join(',')); }
    // 遮罩（D3）
    const raw = 'installing to /Users/xxx/.local/bin/claude\nsigned in as xxx.tester+x@example.com\nC:\\Users\\王 小明\\AppData\\Local\\x and c:/users/Bob/y\nhello xxx!\nhttps://claude.ai/oauth/authorize?code=true&state=SECRET123 done';
    const m = S.maskPrivate(raw, { home: '/Users/xxx', user: 'xxx' });
    ok(!/xxx|xxx\.tester|example\.com|SECRET123|王 小明|Bob/.test(m) && /~\/\.local\/bin\/claude/.test(m) && /<email>/.test(m) && /C:\\Users\\<user>\\AppData/.test(m) && /hello <user>!/.test(m) && /authorize\?…/.test(m), 'D3：遮家目錄、使用者名稱、信箱、Windows 路徑、登入網址參數 ' + JSON.stringify(m));
    ok(S.maskPrivate('C:\\Users\\a\\.local\\bin c:/Users/a/x', { home: 'C:\\Users\\a', user: 'a' }) === '~\\.local\\bin ~/x', 'D3：Windows 家目錄（兩種斜線、大小寫）');
    ok(S.maskPrivate('a user and root', { user: 'user' }) === 'a user and root', 'D3：太一般的名稱（user／root）不遮，免得整段亂掉');
    ok(S.maskPrivate('zzt@ZZ-MacBook-Air proj % ssh ZZ-MacBook-Air.local', { user: 'zzt', host: 'ZZ-MacBook-Air.local' }) === '<user>@<host> proj % ssh <host>', 'D3：shell 提示列的電腦名稱（常含本名）也遮');
    // 最後 40 行
    const big = Array.from({ length: 60 }, (_, i) => 'line ' + (i + 1)).join('\r\n') + '\r\n\x1b[32m100%\x1b[0m\r\n\r\n';
    const tl = S.tailLines(big, 40).split('\n'); ok(tl.length === 40 && tl[39] === '100%' && tl[0] === 'line 22', 'U1：留最後 40 行、去控制碼 ' + tl[0] + '…' + tl[39]);
    ok(S.tailLines('Downloading 10%\rDownloading 55%\rDownloading 100%\r\nok') === 'Downloading 100%\nok', 'U1：\\r 覆寫的進度列只留最後一次');
    // 求救提示詞（U1）：三語、兩平台都代入；終端機文字裡的大括號不會被代換；Windows 順序照 D6（先裝 CLI，Git 之後才講）
    for (const lg of ['zh-TW', 'en', 'ja']) for (const pf of ['mac', 'win']) {
      const tpl = zh.t('aihelp.prompt.' + pf, null, lg), v = { cli: 'Claude Code', os: 'X', stage: 'S', acct: 'A', tail: 'err {cli} {x}', install: 'INSTALL_CMD', status: 'claude auth status', done: 'D', cmd: 'claude' };
      const t = S.helpPrompt(tpl, v);
      ok(!/\{(?:cli|os|stage|acct|install|status|done|cmd)\}/.test(t.replace('err {cli} {x}', '')) && t.includes('err {cli} {x}') && t.includes('INSTALL_CMD') && t.includes('claude auth status'), 'U1：提示詞 ' + lg + '/' + pf + ' 佔位符都代入、終端機文字原樣');
      if (pf === 'win') ok(t.indexOf('INSTALL_CMD') < t.indexOf('Git for Windows') && t.includes('git-scm.com'), 'D6：' + lg + ' Windows 先裝 CLI、之後才請它裝 Git（只給官方連結）');
      ok(!/API (?:key|金鑰|キー)[^。.\n]*(?:貼給|paste to me)/i.test(t) || /不要叫我|Never ask|求めないで/.test(t), 'U1：提示詞不要求貼密碼或金鑰');
    }
    // 登入後試一句（D4）：用假 CLI 真的跑一次子程序（暫存 HOME 放登入狀態），結果交給 probeWhy
    const cp = require('child_process'), H = fs.mkdtempSync(path.join(os.tmpdir(), 'aiboard-')), FX = path.join(__dirname, 'fixtures');
    const runFake = (cli, state) => { fs.writeFileSync(path.join(H, '.fake_ai_state.json'), JSON.stringify({ [cli]: state }));
      const args = cli === 'codex' ? [path.join(FX, 'fake_codex.js'), 'exec', '--json', '--skip-git-repo-check', '--ignore-user-config', '-c', 'sandbox_mode="read-only"', '-c', 'approval_policy="never"', '-']
        : [path.join(FX, 'fake_claude.js'), '-p', '--output-format', 'json', '--model', 'haiku', '--tools', '', '--strict-mcp-config', '--no-session-persistence', '--system-prompt', 'Reply with the single word OK.'];
      const r = cp.spawnSync(process.execPath, args, { input: 'Reply with the single word OK.', encoding: 'utf8', env: Object.assign({}, process.env, { HOME: H, USERPROFILE: H }), timeout: 20000 });
      return S.probeWhy(r.status, String(r.stdout || '') + String(r.stderr || '')); };
    try {
      for (const cli of ['claude', 'codex']) { const got = ['ok', 'plan', 'quota', 'expired'].map(x => runFake(cli, x)); ok(got.join(',') === 'ok,plan,quota,expired', 'D4：' + cli + ' 試一句 ok／方案不含／額度用完／過期 ' + got.join(',')); }
    } finally { fs.rmSync(H, { recursive: true, force: true }); }
    ok(S.maskPrivate('PS C:\\Users\\王 小明> irm x | iex', { home: 'C:\\Users\\王 小明', user: '王 小明', host: 'PC' }) === 'PS ~> irm x | iex' && S.maskPrivate('PS C:\\Users\\you>', { home: 'C:\\Users\\you', user: 'nick' }) === 'PS ~>', 'D3（rv1207）：PowerShell 提示列 PS <家目錄>> 整段遮成 ~（含空白的名字不漏姓氏）');
    ok(S.probeWhy(0, JSON.stringify({ type: 'result', is_error: false, result: 'OK', usage: { input_tokens: 3, cache_creation_input_tokens: 429 } })) === 'ok' && S.probeWhy(1, '{"type":"error","status":429}') === 'quota', 'D4（rv1207）：成功回應裡的數字 429 不是額度用完；失敗時的 429 照認');
    ok(S.probeWhy(1, 'Error: unknown option --tools') === 'fail' && S.probeWhy(0, '{"type":"result","is_error":false,"result":"OK"}') === 'ok', 'D4：認不出來的失敗＝fail（只印一行、不擋）');
  }
  // 10. C4-8 Windows：精靈那一列（本機影像模型）依顯示卡顯示、直接 exe 路徑（中文＋空白）也偵測得到、模型沒下載＝中性 later
  {
    const bw = 'C:\\Program Files\\Atro 中文\\resources\\bundle', exeW = bw + '\\llama\\vulkan\\llama-server.exe', root = 'C:\\Users\\王 小明\\AppData\\Roaming\\剪輯指令台\\models';
    const m8 = root + '\\qwen3vl-8b-q4\\Qwen3VL-8B-Instruct-Q4_K_M.gguf', p8 = root + '\\qwen3vl-8b-q4\\mmproj-Qwen3VL-8B-Instruct-F16.gguf';
    const m4 = root + '\\qwen3vl-4b-q4\\Qwen3VL-4B-Instruct-Q4_K_M.gguf', p4 = root + '\\qwen3vl-4b-q4\\mmproj-Qwen3VL-4B-Instruct-F16.gguf', cmd4 = '"' + exeW + '" -m "' + m4 + '" --mmproj "' + p4 + '" -ngl 99';
    const cmdW = '"' + exeW + '" -m "' + m8 + '" --mmproj "' + p8 + '" -ngl 99 -c 4096 --port 8089';
    const wctx = (o) => Object.assign({ haveModel: () => false, platform: 'windows', arch: 'x64', memGb: 32, appDir: 'C:\\Users\\王 小明\\AppData\\Roaming\\剪輯指令台', homedir: 'C:\\Users\\王 小明', zone: path.join(__dirname, '..'),
      tools: { python: 'C:\\v\\Scripts\\python.exe', ffmpeg: 'C:\\f\\ffmpeg.exe', ffprobe: 'C:\\f\\ffprobe.exe', whisper: { python: 'C:\\v\\Scripts\\python.exe' }, vlm: { start_cmd: cmdW } },
      exists: f => ['C:\\v\\Scripts\\python.exe', exeW].includes(f), which: () => '', run: async () => ({ ok: true, text: '3.12.9' }), libmpv: () => '', mpvExe: () => 'C:\\mpv\\mpv.exe', cli: () => ({}) }, o || {});
    const rtx = { backend: 'vulkan', vram_gb: 15.9, device: 'NVIDIA GeForce RTX 4060 Ti', integrated: false };
    S.setGpu(rtx); let dw = await S.detect(wctx()); let itw = dw.items.find(i => i.key === 'llm');
    ok(itw.state === 'later' && /第一次用到時下載/.test(itw.note) && /NVIDIA GeForce RTX 4060 Ti（15\.9 GB 顯存，用 Vulkan 加速）/.test(itw.note) && itw.detail === exeW, 'C4-8：Windows 獨顯 → 說明含顯示卡與顯存 ' + JSON.stringify(itw));
    ok(dw.vlm.backend === 'vulkan' && dw.vlm.vram_gb === 15.9 && dw.vlm.model_id === 'qwen3vl-8b-q4' && dw.vlm.tier === 'A', 'C4-8：16 GB 顯存＝千問 8B（A 級） ' + JSON.stringify(dw.vlm));
    S.setGpu({ backend: 'vulkan', vram_gb: null, device: 'Intel(R) UHD Graphics 770', integrated: true }); dw = await S.detect(wctx({ memGb: 16, tools: Object.assign({}, wctx().tools, { vlm: { start_cmd: cmd4 } }) })); itw = dw.items.find(i => i.key === 'llm');
    ok(/內建顯示卡 Intel\(R\) UHD Graphics 770（用 Vulkan，共用系統記憶體）/.test(itw.note) && dw.vlm.tier === 'B', 'C4-8：只有內顯、16 GB ＝ 4B（B 級）' + JSON.stringify(itw));
    S.setGpu({ backend: 'cpu', vram_gb: null, device: '', integrated: false }); dw = await S.detect(wctx({ tools: Object.assign({}, wctx().tools, { vlm: { start_cmd: cmd4 } }) })); itw = dw.items.find(i => i.key === 'llm');
    ok(/沒有可用的顯示卡，改用 CPU 跑/.test(itw.note) && /簡化挑選/.test(itw.note) && dw.vlm.tier === 'C', 'C4-8：純 CPU ＝ C 級（簡化挑選）＋CPU 說明 ' + JSON.stringify(itw));
    S.setGpu(Object.assign({}, rtx, { backend: 'cpu', forced: true })); dw = await S.detect(wctx()); itw = dw.items.find(i => i.key === 'llm');
    ok(/上次沒啟動成功/.test(itw.note) && dw.vlm.tier === 'A', 'C4-8：Vulkan 退 CPU 之後分級不變、說明講原因 ' + JSON.stringify(itw));
    S.setGpu(rtx); dw = await S.detect(wctx({ exists: f => ['C:\\v\\Scripts\\python.exe', exeW, m8, p8].includes(f) })); itw = dw.items.find(i => i.key === 'llm');
    ok(itw.state === 'ok' && /llama-server＋/.test(itw.note) && /RTX 4060 Ti/.test(itw.note), 'C4-8：模型在＝ok、含顯示卡 ' + JSON.stringify(itw));
    dw = await S.detect(wctx({ exists: f => f === 'C:\\v\\Scripts\\python.exe' })); itw = dw.items.find(i => i.key === 'llm'); ok(itw.state === 'missing' && /重新安裝 App/.test(itw.note) && !/brew/.test(itw.note), 'C4-8：Windows 找不到 llama-server 的說明不再講 Homebrew ' + itw.note);
    const tools = S.resolveTools({ vlm: { model: '@vlm/alias', start_cmd: '@bundle/llama/llama-server -m @vlm/model --mmproj @vlm/mmproj -ngl 99 -c 4096 --port 8089 --alias @vlm/alias' } }, { platform: 'windows', bundle: bw, appDir: 'C:\\Users\\王 小明\\AppData\\Roaming\\剪輯指令台', zone: path.join(__dirname, '..'), exists: f => f === exeW, gpu: rtx, machine: { memGb: 32 } });
    ok(tools.vlm.start_cmd.startsWith('"' + exeW + '" -m "C:\\Users\\王 小明\\AppData\\Roaming\\剪輯指令台\\models\\qwen3vl-8b-q4\\Qwen3VL-8B-Instruct-Q4_K_M.gguf" --mmproj "') && tools.vlm.model === 'qwen3-vl', 'C4-8：resolveTools 展開出可直接執行的 Windows 命令（中文＋空白路徑加引號） ' + tools.vlm.start_cmd);
    ok(S.splitCmd(tools.vlm.start_cmd)[0] === exeW && S.splitCmd(tools.vlm.start_cmd).includes('--alias') && S.splitCmd(tools.vlm.start_cmd).includes('qwen3-vl'), 'C4-8：展開後的命令能拆回 argv');
    S.setGpu(null);
  }
  // 11. C4-8b CUDA 加速選配：偵測（驅動、失敗記錄、沒下載）、退路命令、說明文字、與 Python 版同規則
  {
    const bw = 'C:\\Program Files\\Atro\\resources\\bundle', root = 'D:\\資料 夾\\models', vk = bw + '\\llama\\vulkan\\llama-server.exe', cx = root + '\\llama-cuda\\bin\\llama-server.exe';
    const VK = 'Available devices:\n  Vulkan0: NVIDIA GeForce RTX 4060 Ti (16323 MiB, 15341 MiB free)\n', CU = 'Available devices:\n  CUDA0: NVIDIA GeForce RTX 4060 Ti (16379 MiB, 15235 MiB free)\n';
    const mk = (drv, cuText) => (x, a) => x === 'nvidia-smi' ? { status: 0, stdout: drv + '\n' } : { status: 0, stdout: x === cx ? (cuText === undefined ? CU : cuText) : VK, stderr: '' };
    const P = o => S.probeLlama(Object.assign({ bundle: bw, modelsRoot: root, env: {}, exists: f => f === vk || f === cx, spawnSync: mk('596.21') }, o));
    let g = P(); ok(g.backend === 'cuda' && g.vram_gb === 16 && g.nvidia && g.driver === '596.21' && g.device === 'NVIDIA GeForce RTX 4060 Ti', 'C4-8b：裝了 CUDA 版＋驅動夠新＝cuda ' + JSON.stringify(g));
    ok(P({ spawnSync: mk('545.84') }).backend === 'vulkan', 'C4-8b：驅動太舊（545）＝用 Vulkan');
    ok(P({ spawnSync: mk('596.21', 'Available devices:\n  (none)\n') }).backend === 'vulkan', 'C4-8b：CUDA 版看不到裝置（DLL 壞）＝Vulkan');
    ok(P({ cudaFailed: Date.now() - 3600e3 }).backend === 'vulkan' && P({ cudaFailed: Date.now() - 4 * 864e5 }).backend === 'cuda', 'C4-8b：CUDA 失敗過 3 天內不用，超過再試');
    g = P({ exists: f => f === vk }); ok(g.backend === 'vulkan' && g.nvidia === true && g.driver === '596.21', 'C4-8b：沒下載＝Vulkan，但 nvidia＝true（設定頁才出現〔下載〕）');
    ok(P({ spawnSync: (x, a) => x === 'nvidia-smi' ? { status: 0, stdout: '1\n' } : { status: 0, stdout: 'Available devices:\n  Vulkan0: AMD Radeon RX 7600 (8176 MiB, 8000 MiB free)\n', stderr: '' } }).nvidia === false, 'C4-8b：非 NVIDIA＝不提供 CUDA');
    ok(P({ forceCpu: true }).backend === 'cpu' && P({ forceCpu: true }).vram_gb === 16, 'C4-8b：forceCpu 只換後端、顯存保留');
    ok(S.cudaExePath({ modelsRoot: root }) === cx && S.driverOk('596.21', '551.61') && !S.driverOk('551.60', '551.61') && !S.driverOk('', '551.61') && S.driverOk('551.61', '551.61'), 'C4-8b：路徑與驅動版本比較');
    const cmd = '"' + cx + '" -m "D:\\模型 x\\m.gguf" -ngl 99 --port 8089', f1 = S.fallbackCmd(cmd, bw), f2 = S.fallbackCmd(f1, bw);
    ok(S.usesCuda(cmd) && !S.usesCuda(f1) && f1 === '"' + vk + '" -m "D:\\模型 x\\m.gguf" -ngl 99 --port 8089' && S.usesVulkan(f1) && f2 === '"' + bw + '\\llama\\cpu\\llama-server.exe" -m "D:\\模型 x\\m.gguf" -ngl 0 --port 8089' && S.fallbackCmd(f2, bw) === null, 'C4-8b：退路 CUDA→Vulkan→CPU→沒有 ' + f1);
    const tools = bk => S.resolveTools({ vlm: { start_cmd: '@bundle/llama/llama-server -ngl 99' } }, { platform: 'windows', bundle: bw, modelsRoot: root, appDir: 'D:\\a', zone: path.join(__dirname, '..'), gpu: { backend: bk }, exists: f => f === vk || f === cx || f === bw + '\\llama\\cpu\\llama-server.exe' }).vlm.start_cmd;
    ok(tools('cuda') === '"' + cx + '" -ngl 99' && tools('vulkan') === '"' + vk + '" -ngl 99' && /llama\\cpu\\/.test(tools('cpu')), 'C4-8b：@bundle/llama/llama-server 依後端展開（cuda 在模型資料夾、其餘在內附）');
    ok(S.CUDA_ID === 'llama-cuda-win-124' && S.CUDA_MIN_DRIVER === JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'core', 'models.json'), 'utf8')).models[S.CUDA_ID].min_driver, 'C4-8b：清單 id／最低驅動與 models.json 一致');
    S.setGpu({ backend: 'cuda', vram_gb: 16, device: 'NVIDIA GeForce RTX 4060 Ti' }); ok(/用 CUDA 加速/.test(S.gpuText(S.getGpu())) && /16 GB 顯存/.test(S.gpuText(S.getGpu())), 'C4-8b：說明文字含 CUDA ' + S.gpuText(S.getGpu())); S.setGpu(null);
  }
  console.log((fail ? 'FAIL' : 'PASS') + ' setuptest ' + pass + '/' + (pass + fail));
  process.exit(fail ? 1 : 0);
})();
