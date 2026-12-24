/* main.js 直接叫 atro-alg（desktop/alg_direct.js）測試：引擎判斷、找執行檔、退回 Python 的每一條路（假執行檔，不用真的 Rust）。
   另外若 rust/target/release/atro-alg 存在，驗證「輸入清單沒有／過期＝結束碼 3＝退回」這條真實路徑。 */
const fs = require('fs'), path = require('path'), os = require('os'), cp = require('child_process');
const A = require('../desktop/alg_direct');
const R = []; const ok = (n, c, x) => { R.push([n, !!c]); console.log((c ? 'PASS ' : 'FAIL ') + n + (c ? '' : '  ' + (x || ''))); };
const T = fs.mkdtempSync(path.join(os.tmpdir(), 'algdirect_')); const w = (p, o) => { fs.mkdirSync(path.dirname(p), { recursive: true }); fs.writeFileSync(p, typeof o === 'string' ? o : JSON.stringify(o)); };
const fake = (name, body) => { const p = path.join(T, name); fs.writeFileSync(p, '#!/bin/sh\n' + body + '\n', { mode: 0o755 }); return p; };
const okP = process.platform === 'win32' ? n => console.log('SKIP ' + n + '（Windows：假執行檔是 #!/bin/sh 腳本跑不起來；Windows 目前沒有 atro-alg.exe，一律走 Python）') : ok;   /* win07 */
const proj = (name, logic, pj) => { const d = path.join(T, name); fs.mkdirSync(d, { recursive: true }); if (logic) w(path.join(d, 'logic.json'), logic); if (pj) w(path.join(d, 'project.json'), pj); return d; };
(async () => {
  // 引擎判斷
  const p0 = proj('p0'), p1 = proj('p1', { params: { 'alg.engine.join_smooth': 'rust' } }, {}), p2 = proj('p2', { params: {} }, { alg: { engine: { join_smooth: 'both', decide: 'rust' } } });
  ok('engine 預設 rust（2026-12-06）', A.engine(p0, 'join_smooth', {}) === 'rust' && A.DEFAULT_ENGINE === 'rust');
  ok('engine logic.json 參數', A.engine(proj('p1b', { params: { 'alg.engine.join_smooth': 'py' } }, {}), 'join_smooth', {}) === 'py' && A.engine(p1, 'decide', {}) === 'rust');
  ok('engine project.json', A.engine(p2, 'join_smooth', {}) === 'both' && A.engine(p2, 'decide', {}) === 'rust');
  ok('engine 環境變數優先且不分大小寫', A.engine(p1, 'join_smooth', { ATRO_ALG: ' PY ' }) === 'py' && A.engine(p0, 'decide', { ATRO_ALG: 'Rust' }) === 'rust');
  ok('engine 亂寫＝預設 rust', A.engine(proj('p3', { params: { 'alg.engine.decide': 'fast' } }), 'decide', { ATRO_ALG: 'x' }) === 'rust');
  // 找執行檔
  const good = fake('alg_ok', 'echo "ARGS: $@"; echo errline >&2'), rustProj = proj('pr', { params: { 'alg.engine.join_smooth': 'rust', 'alg.engine.decide': 'rust', 'alg.engine.cut_refine': 'rust' } });
  ok('binPath 環境變數優先', A.binPath({ env: { EDITDESK_ALG_BIN: good }, tools: { alg: '/nope' }, zone: T }) === good);
  ok('binPath tools.json', A.binPath({ env: {}, tools: { alg: good }, zone: T }) === good);
  ok('binPath 找不到＝空字串', A.binPath({ env: { EDITDESK_ALG_BIN: '/nope' }, tools: { alg: '@bundle/bin/atro-alg' }, zone: T }) === '');
  const env = Object.assign({}, process.env, { EDITDESK_ALG_BIN: good }); delete env.ATRO_ALG;
  const base = { env, zone: T, tools: {} };
  if (process.platform === 'win32') base.execFileImpl = (exe, args, opt, cb) => cp.execFile('sh', [exe, ...args], opt, cb);    /* Windows 跑不了假的 sh 執行檔：用 Git 的 sh 代跑（要在 Git Bash 裡跑這支測試） */
  // 缺輸入清單（3）＋有 prepare 回呼：補寫後重叫一次（公開版沒有 Python 薄殼，前處理在開源的 core/alg_prepare.py）
  { const flag = path.join(T, 'prepared.flag'); const seq = fake('alg_prep', 'if [ -f "' + flag + '" ]; then echo "ARGS: $@"; else exit 3; fi');
    const calls = []; const pre = async (mod, pr, ex) => { calls.push([mod, pr, ex]); fs.writeFileSync(flag, 'x'); return true; };
    const e2 = { ...env, EDITDESK_ALG_BIN: seq };
    const r1 = await A.run({ ...base, env: e2, mod: 'decide.py', proj: rustProj, prepare: pre });
    ok('缺清單(3)＋prepare＝補寫後重叫成功', r1 && r1.ok && r1.out.trim() === 'ARGS: decide --project ' + rustProj && calls.length === 1 && calls[0][0] === 'decide', JSON.stringify([r1, calls.length]));
    fs.rmSync(flag, { force: true });
    ok('prepare 失敗＝null（退回）', await A.run({ ...base, env: e2, mod: 'cut_refine', proj: rustProj, prepare: async () => false }) === null);
    ok('prepare 後仍缺(3)＝null（不無限重試）', await A.run({ ...base, env: e2, mod: 'join_smooth', proj: rustProj, prepare: async () => true }) === null);
    ok('沒有 prepare＝照舊退回', await A.run({ ...base, env: e2, mod: 'decide', proj: rustProj }) === null);
    const hc = fake('alg_h3', 'exit 3'); calls.length = 0;
    ok('habits_learn 不需要輸入清單＝不呼叫 prepare', await A.run({ ...base, env: { ...env, EDITDESK_ALG_BIN: hc }, mod: 'habits_learn', proj: hp0(), extra: ['--learn'], prepare: pre }) === null && calls.length === 0);
    function hp0() { return proj('ph0', { params: { 'alg.engine.habits_learn': 'rust' } }, {}); } }
  // 不適用＝null（照舊跑 Python）
  ok('沒有 Rust 版的模組＝null', await A.run({ ...base, mod: 'funnel.py', proj: rustProj }) === null);
  // habits_learn：只有 --learn／--apply／--skip／--revert 走 Rust；--record（拆法 D，開源）與沒帶參數＝null
  const hp = proj('ph', { params: { 'alg.engine.habits_learn': 'rust' } }, {});
  ok('habits_learn --record＝null（開源 Python 處理）', await A.run({ ...base, mod: 'habits_learn.py', proj: hp, extra: ['--record', '{}'] }) === null);
  ok('habits_learn 沒帶參數＝null', await A.run({ ...base, mod: 'habits_learn.py', proj: hp, extra: [] }) === null);
  for (const f of ['--learn', '--skip', '--revert']) { const hr = await A.run({ ...base, mod: 'habits_learn.py', proj: hp, extra: [f] }); ok('habits_learn ' + f + '＝直接叫 atro-alg', hr && hr.ok && hr.out.trim() === 'ARGS: habits_learn --project ' + hp + ' ' + f, JSON.stringify(hr)); }
  const ha = await A.run({ ...base, mod: 'habits_learn.py', proj: hp, extra: ['--apply', '--ids', 'a,b'] });
  ok('habits_learn --apply --ids 參數原樣傳', ha && ha.out.trim() === 'ARGS: habits_learn --project ' + hp + ' --apply --ids a,b', ha && ha.out);
  ok('habits_learn 引擎 py＝null', await A.run({ ...base, mod: 'habits_learn.py', proj: proj('ppy', { params: { 'alg.engine.habits_learn': 'py' } }, {}), extra: ['--learn'] }) === null);
  const pyOnly = proj('ppy2', { params: { 'alg.engine.join_smooth': 'py' } }, {});
  ok('引擎 py＝null', await A.run({ ...base, mod: 'join_smooth.py', proj: pyOnly }) === null);
  ok('引擎 py（使用者自己選）不算退回＝不寫 alg_fallback', !fs.existsSync(path.join(pyOnly, 'logs', 'alg_fallback.jsonl')));
  // 預設 rust 的退回紀錄：<專案>/logs/alg_fallback.jsonl
  { const fp = proj('pfb'), fl = path.join(fp, 'logs', 'alg_fallback.jsonl'), seen = [];
    const rd = () => fs.existsSync(fl) ? fs.readFileSync(fl, 'utf8').split('\n').filter(Boolean).map(x => JSON.parse(x)) : [];
    await A.run({ ...base, env: { ...env, EDITDESK_ALG_BIN: '/nope' }, tools: {}, mod: 'join_smooth.py', proj: fp, onFallback: (m, w) => seen.push([m, w]) });
    let L = rd(); ok('預設 rust＋找不到執行檔→寫 alg_fallback（時間、模組、原因）', L.length === 1 && L[0].module === 'join_smooth' && L[0].reason === 'no_binary' && /^\d{4}-\d\d-\d\dT/.test(L[0].at), JSON.stringify(L));
    ok('onFallback 回呼收到模組與原因', seen.length === 1 && seen[0][0] === 'join_smooth' && seen[0][1] === 'no_binary');
    const e5 = fake('alg_e5', 'exit 5'); await A.run({ ...base, env: { ...env, EDITDESK_ALG_BIN: e5 }, mod: 'decide.py', proj: fp });
    L = rd(); ok('版本不合（結束碼 5）→ 記 exit_5', L.length === 2 && L[1].module === 'decide' && L[1].reason === 'exit_5', JSON.stringify(L));
    const okb = fake('alg_ok2', 'echo hi'); await A.run({ ...base, env: { ...env, EDITDESK_ALG_BIN: okb }, mod: 'decide.py', proj: fp });
    ok('走 Rust 成功→不新增紀錄', rd().length === 2);
    await A.run({ ...base, env: { ...env, EDITDESK_ALG_BIN: '/nope' }, tools: {}, mod: 'funnel.py', proj: fp });
    ok('沒有 Rust 版的模組不算退回', rd().length === 2); }
  ok('引擎 both＝null（要兩版都跑，只有薄殼會做）', await A.run({ ...base, mod: 'join_smooth', proj: p2 }) === null);
  ok('找不到執行檔＝null', await A.run({ env: {}, zone: T, tools: {}, mod: 'join_smooth', proj: rustProj }) === null);
  ok('沒有專案＝null', await A.run({ ...base, mod: 'join_smooth', proj: '' }) === null);
  // 成功：參數順序、stdout／stderr
  const r = await A.run({ ...base, mod: 'join_smooth.py', proj: rustProj, extra: ['--no-demo'] });
  okP('成功：ok＋rc 0', r && r.ok && r.rc === 0 && r.via === 'rust', JSON.stringify(r));
  okP('成功：參數＝模組 --project 專案 其餘', r && r.out.trim() === 'ARGS: join_smooth --project ' + rustProj + ' --no-demo', r && r.out);
  okP('成功：stderr 另外留著', r && r.err.trim() === 'errline');
  // 結束碼：3／4／5＝退回；其他＝真的錯誤
  for (const code of [3, 4, 5]) okP('結束碼 ' + code + '＝退回 Python', await A.run({ ...base, env: { ...env, EDITDESK_ALG_BIN: fake('alg_' + code, 'echo x; exit ' + code) }, mod: 'decide', proj: rustProj }) === null);
  const bad = await A.run({ ...base, env: { ...env, EDITDESK_ALG_BIN: fake('alg_1', 'echo boom >&2; exit 1') }, mod: 'cut_refine', proj: rustProj });
  okP('結束碼 1＝真的錯誤，不重跑 Python', bad && !bad.ok && bad.rc === 1 && /boom/.test(bad.err), JSON.stringify(bad));
  const bad2 = await A.run({ ...base, env: { ...env, EDITDESK_ALG_BIN: fake('alg_2', 'exit 2') }, mod: 'cut_refine', proj: rustProj });
  okP('結束碼 2＝真的錯誤', bad2 && !bad2.ok && bad2.rc === 2);
  // 執行檔用不了（沒有執行權限、不是可執行檔）＝退回
  const noexec = path.join(T, 'alg_noexec'); fs.writeFileSync(noexec, '#!/bin/sh\necho hi\n', { mode: 0o644 });
  okP('沒有執行權限＝退回 Python', await A.run({ ...base, env: { ...env, EDITDESK_ALG_BIN: noexec }, mod: 'decide', proj: rustProj }) === null);
  const hang = await A.run({ ...base, env: { ...env, EDITDESK_ALG_BIN: fake('alg_hang', 'sleep 5') }, mod: 'decide', proj: rustProj, ms: 300 });
  okP('逾時被殺＝退回 Python', hang === null);
  // force（公開版沒有 .py）：不看引擎設定（預設 py 也直接叫 atro-alg）；沒有 Rust 版的模組／缺旗標仍回 null（由 main.js 轉白話錯誤）
  const fok = fake('alg_force', "echo '{\"ok\":true}'");
  const pyProj = proj('pyforce', null, { mode: 'TALK' });
  okP('force：引擎 py 也直接叫 atro-alg', (await A.run({ ...base, env: { ...env, EDITDESK_ALG_BIN: fok }, mod: 'habits_learn', proj: pyProj, extra: ['--learn'], force: true }) || {}).ok === true);
  okP('不 force：引擎 py＝null', await A.run({ ...base, env: { ...env, EDITDESK_ALG_BIN: fok, ATRO_ALG: 'py' }, mod: 'habits_learn', proj: pyProj, extra: ['--learn'] }) === null);
  okP('force：沒有 Rust 版的模組＝null', await A.run({ ...base, env: { ...env, EDITDESK_ALG_BIN: fok }, mod: 'speaker_switch', proj: pyProj, force: true }) === null);
  okP('force：--record 仍不走 Rust', await A.run({ ...base, env: { ...env, EDITDESK_ALG_BIN: fok }, mod: 'habits_learn', proj: pyProj, extra: ['--record', '{}'], force: true }) === null);
  ok('force：找不到執行檔＝null', await A.run({ ...base, env: { ...env, EDITDESK_ALG_BIN: path.join(T, 'nope') }, mod: 'habits_learn', proj: pyProj, extra: ['--learn'], force: true, zone: T }) === null);
  // 真的 atro-alg：沒有輸入清單＝結束碼 3＝null；清單過期＝3
  const real = path.join(__dirname, '..', 'rust', 'target', 'release', process.platform === 'win32' ? 'atro-alg.exe' : 'atro-alg');
  if (fs.existsSync(real)) {
    const renv = Object.assign({}, process.env, { EDITDESK_ALG_BIN: real }); delete renv.ATRO_ALG;
    ok('真執行檔：沒有輸入清單＝退回', await A.run({ env: renv, zone: T, tools: {}, mod: 'join_smooth', proj: rustProj }) === null);
    w(path.join(rustProj, 'project.json'), {}); w(path.join(rustProj, 'talk', 'cleanup_plan.json'), { removals: [] });
    const bst = f => { const s = fs.statSync(f, { bigint: true }); return [String(s.size), '#' + String(s.mtimeNs)]; };    /* 修改時間 ns ＞ 2^53，Number 會失真：先寫成字串，輸出 JSON 時再拿掉引號（Python 寫的清單本來就是精確整數） */
    const cpf = path.join(rustProj, 'talk', 'cleanup_plan.json'), pjf = path.join(rustProj, 'project.json'), lgf = path.join(rustProj, 'logic.json');
    const wj = (p, o) => w(p, JSON.stringify(o).replace(/"(\d+)"/g, '$1').replace(/"#(\d+)"/g, '$1'));
    wj(path.join(rustProj, '.alg', 'join_smooth.in.json'), { proto: 1, module: 'join_smooth', args: [], paths: { cleanup_plan: cpf }, levels: {}, extra: { ffmpeg: 'ffmpeg-not-used', main_audio: '' }, deps: { [pjf]: bst(pjf), [lgf]: bst(lgf), [cpf]: bst(cpf) } });
    const okr = await A.run({ env: renv, zone: T, tools: {}, mod: 'join_smooth', proj: rustProj, extra: ['--no-demo'] });
    ok('真執行檔：清單新鮮＝直接跑（沒有刪除點→寫出空的 join_plan）', okr && okr.ok && fs.existsSync(path.join(rustProj, 'talk', 'join_plan.json')), JSON.stringify(okr));
    fs.appendFileSync(cpf, ' ');
    ok('真執行檔：依據的檔案變了＝清單過期＝退回', await A.run({ env: renv, zone: T, tools: {}, mod: 'join_smooth', proj: rustProj, extra: ['--no-demo'] }) === null);
    // habits_learn：不靠輸入清單，直接讀專案資料夾 → 印一行 JSON（沒有事件也是 ok）；--record 一律不走 Rust
    const hproj = proj('phr', { params: { 'alg.engine.habits_learn': 'rust' } }, { mode: 'TALK', output: { fps_num: 30, fps_den: 1 } });
    const henv = Object.assign({}, renv, { EDITDESK_HABITS_DIR: path.join(T, 'habhome') });
    const hl = await A.run({ env: henv, zone: T, tools: {}, mod: 'habits_learn.py', proj: hproj, extra: ['--learn'] });
    let hj = null; try { hj = JSON.parse(hl.out.trim().split('\n').pop()); } catch (e) {}
    ok('真執行檔：habits_learn --learn 直接跑（不需輸入清單）', hl && hl.ok && hj && hj.ok === true && hj.mode === 'talk' && hj.events === 0 && fs.existsSync(path.join(hproj, 'habits', 'report.json')), JSON.stringify(hl));
    const hs = await A.run({ env: henv, zone: T, tools: {}, mod: 'habits_learn.py', proj: hproj, extra: ['--apply', '--ids', 'x'] });
    ok('真執行檔：沒報告時 apply 回 ok:false 文字（結束碼仍 0）', hs && hs.ok && /"ok": false/.test(hs.out), JSON.stringify(hs));
  } else console.log('SKIP 真執行檔（rust/target/release/atro-alg 不在）');
  fs.rmSync(T, { recursive: true, force: true });
  const bad3 = R.filter(x => !x[1]); console.log('\n' + (R.length - bad3.length) + '/' + R.length + ' 通過'); process.exit(bad3.length ? 1 : 0);
})().catch(e => { console.log('FAIL 例外', e); process.exit(1); });
