/* N6 實驗功能開關：node tests/test_exp_features.js
   開關寫檔／讀回、預設關（機位切換例外＝預設開）、環境變數覆蓋、監視器放法（Mac under／Windows 挖洞）、需重開判斷、main.js 接線、locales 字串齊全、Python 讀同一份設定檔 */
const assert = require('assert'), fs = require('fs'), os = require('os'), path = require('path');
const X = require('../desktop/expflags.js'), ROOT = path.join(__dirname, '..');
const W = n => { process.stdout.write('ok  ' + n + '\n'); };
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'exp6-')), F = path.join(tmp, 'settings.json');

{ const S = {};
  assert.deepStrictEqual(X.monMode({}, S, true), { mode: 'under', src: 'default' }, 'A2 步 1：Mac 預設 under');
  assert.deepStrictEqual(X.monMode({}, S, false), { mode: 'off', src: 'default' });
  assert.deepStrictEqual(X.switchEngine({}, S), { engine: 'content', src: 'default' });
  const st = X.state({}, S, false, { mon: 'off' }); assert.strictEqual(st.mon.on, false); assert.strictEqual(st.sw.on, true); assert.strictEqual(st.mon.restart, false);
  W('預設（機位切換開、其餘關）'); }

{ /* eqsel 第三部分：還沒開放的功能（外掛、Artlist）＝一處常數，預設關；EDITDESK_UNRELEASED 給測試打開 */
  assert.deepStrictEqual(X.UNRELEASED, { plugin: false, artlist: false }, '外掛／Artlist 還沒開放＝常數都關（開放時改 expflags.js 這裡）');
  assert.deepStrictEqual(X.feat({}), { plugin: false, artlist: false });
  assert.deepStrictEqual(X.feat({ EDITDESK_UNRELEASED: 'plugin' }), { plugin: true, artlist: false });
  assert.deepStrictEqual(X.feat({ EDITDESK_UNRELEASED: 'artlist, plugin' }), { plugin: true, artlist: true });
  assert.deepStrictEqual(X.feat({ EDITDESK_UNRELEASED: 'all' }), { plugin: true, artlist: true });
  const M = fs.readFileSync(path.join(ROOT, 'desktop', 'main.js'), 'utf8');
  assert.ok(/function artS\(\)[^\n]*!FEAT\.artlist/.test(M), 'Artlist 設定（MCP／監看／系統提示）都經過 artS()，開關關＝全關');
  assert.ok(/cmd === 'feat_get'/.test(M), '頁面用 feat_get 問');
  W('還沒開放的功能：集中開關'); }

{ const S = { skin: 'x', last_project: 'p' };
  assert.strictEqual(X.setFlag(S, 'mon', true), true); assert.strictEqual(X.setFlag(S, 'sw', true), true); assert.strictEqual(X.setFlag(S, 'zzz', true), false);
  fs.writeFileSync(F, JSON.stringify(S, null, 1));
  const R = JSON.parse(fs.readFileSync(F, 'utf8'));
  assert.strictEqual(R.exp_monembed, true); assert.strictEqual(R.exp_switch_content, true); assert.strictEqual(R.skin, 'x');
  assert.strictEqual(X.state({}, R, true, { mon: 'off' }).mon.on, true);
  X.setFlag(R, 'mon', false); X.setFlag(R, 'sw', false);
  assert.ok(!('exp_monembed' in R) && !('exp_switch_content' in R), '關＝刪鍵，回到預設');
  W('開關寫檔／讀回／關掉刪鍵'); }

{ const S = { exp_monembed: true };
  /* Mac（A2 步 1）：一律 under；挖洞版不存在（'1' 也是 under）；只有 off＝緊急退路 */
  assert.deepStrictEqual(X.monMode({}, S, true), { mode: 'under', src: 'default' });
  assert.deepStrictEqual(X.monMode({ EDITDESK_MONEMBED: '1' }, {}, true), { mode: 'under', src: 'default' }, 'Mac 沒有挖洞版');
  assert.deepStrictEqual(X.monMode({ EDITDESK_MONEMBED: 'under' }, {}, true), { mode: 'under', src: 'default' });
  assert.deepStrictEqual(X.monMode({ EDITDESK_MONEMBED: '0' }, S, true), { mode: 'under', src: 'default' }, 'Mac 只認 off');
  assert.deepStrictEqual(X.monMode({ EDITDESK_MONEMBED: 'off' }, S, true), { mode: 'off', src: 'env' }, 'Mac 緊急退路');
  /* Windows：行為不變 */
  assert.deepStrictEqual(X.monMode({}, S, false), { mode: 'hole', src: 'setting' });
  assert.deepStrictEqual(X.monMode({ EDITDESK_MONEMBED: '1' }, {}, false), { mode: 'hole', src: 'env' });
  assert.deepStrictEqual(X.monMode({ EDITDESK_MONEMBED: 'under' }, {}, false), { mode: 'hole', src: 'env' }, 'Windows 沒有 under 實作＝挖洞版（跟舊行為相同）');
  assert.deepStrictEqual(X.monMode({ EDITDESK_MONEMBED: '0' }, S, false), { mode: 'off', src: 'env' }, '環境變數 0 蓋過設定開');
  assert.deepStrictEqual(X.monMode({ EDITDESK_MONEMBED: '' }, S, false), { mode: 'hole', src: 'setting' }, '空字串＝沒設');
  assert.deepStrictEqual(X.monMode({}, {}, false), { mode: 'off', src: 'default' });
  W('監視器放法與環境變數覆蓋（Mac 固定 under）'); }

{ assert.deepStrictEqual(X.aiLive({}, {}), { on: false, src: 'default' }, 'AI 邊做邊演預設關');
  assert.deepStrictEqual(X.aiLive({}, { exp_ai_live: true }), { on: true, src: 'setting' });
  assert.deepStrictEqual(X.aiLive({ EDITDESK_AI_LIVE: '0' }, { exp_ai_live: true }), { on: false, src: 'env' }, '環境變數 0 蓋過設定開');
  assert.deepStrictEqual(X.aiLive({ EDITDESK_AI_LIVE: '1' }, {}), { on: true, src: 'env' });
  const S = {}; assert.strictEqual(X.setFlag(S, 'ai', true), true); assert.strictEqual(S.exp_ai_live, true); assert.strictEqual(X.state({}, S, true).ai.on, true); X.setFlag(S, 'ai', false); assert.ok(!('exp_ai_live' in S), '關＝刪掉鍵');
  assert.strictEqual(X.state({}, {}, true).ai.on, false); W('AI 邊做邊演開關：預設關、設定、環境變數覆蓋'); }

{ /* swift2：監視器 vsync 送格（exp_mon_vsync，Mac 限定，啟動時決定＝要重開） */
  assert.deepStrictEqual(X.monVsync({}, {}, true), { on: true, src: 'default' }, 'D1：預設開');
  assert.deepStrictEqual(X.monVsync({}, { exp_mon_vsync: false }, true), { on: false, src: 'setting' }, '使用者關＝存 false');
  assert.deepStrictEqual(X.monVsync({}, { exp_mon_vsync: true }, true), { on: true, src: 'setting' });
  assert.deepStrictEqual(X.monVsync({}, { exp_mon_vsync: true }, false), { on: true, src: 'setting' }, 'Windows：同一個開關＝路 A（wa1）');
  assert.deepStrictEqual(X.monVsync({}, {}, false), { on: true, src: 'default' }, 'Windows 預設開（找不到 mpvhost.exe 自動退舊路）');
  assert.deepStrictEqual(X.monVsync({ EDITDESK_MON_VSYNC: '0' }, { exp_mon_vsync: true }, true), { on: false, src: 'env' }, '環境變數 0 蓋過設定開');
  assert.deepStrictEqual(X.monVsync({ EDITDESK_MON_VSYNC: '1' }, {}, true), { on: true, src: 'env' });
  /* fix52 Y5：-51 預設關、開＝存 true、關＝刪鍵（從沒存過 false）；所以舊設定檔裡不會有「使用者明確關過」的值。-52 新預設開；只要設定檔有 false 一律尊重（關） */
  assert.deepStrictEqual(X.monVsync({}, { exp_mon_vsync: false, other: 1 }, true).on, false, '舊值 false 一律尊重');
  assert.deepStrictEqual(X.monVsync({}, { exp_mon_vsync: false }, false).on, false, 'Windows 同樣尊重 false');
  { const S = { exp_mon_vsync: true }; X.setFlag(S, 'vs', false); assert.strictEqual(S.exp_mon_vsync, false, '-52 設定頁關＝存 false（不再是刪鍵）'); X.setFlag(S, 'vs', true); assert.ok(!('exp_mon_vsync' in S)); }
  const S = {}; assert.strictEqual(X.setFlag(S, 'vs', false), true); assert.strictEqual(S.exp_mon_vsync, false, '關＝存 false');
  const st = X.state({}, S, true, { mon: 'under', vs: true }); assert.strictEqual(st.vs.on, false); assert.strictEqual(st.vs.restart, true, '改了要重開'); X.setFlag(S, 'vs', true); assert.ok(!('exp_mon_vsync' in S), '開＝刪鍵回預設');
  S.exp_mon_vsync = true; { const st = X.state({}, S, true, { mon: 'under', vs: false }); assert.strictEqual(st.vs.on, true); assert.strictEqual(st.vs.active, false, '這次執行沒開'); assert.strictEqual(st.vs.restart, true); }
  assert.strictEqual(X.state({}, {}, true, { mon: 'under', vs: true }).vs.restart, false);
  const m = fs.readFileSync(path.join(ROOT, 'desktop/main.js'), 'utf8'), t = fs.readFileSync(path.join(ROOT, 'core/logic_console.v3.template.html'), 'utf8');
  assert.ok(/const MONVS_START = EXPF\.monVsync\(process\.env, S, MAC\)\.on/.test(m)); assert.ok(/opt\.vo = 'libmpv'; opt\['force-window'\] = 'no'/.test(m), 'render context 建好才打開 force-window');
  assert.ok(/if \(MONVS\) monVsHdr\(want\); else mpvCmd\(\['set_property', 'target-colorspace-hint'/.test(m), 'HDR：vsync 路自己切圖層');
  assert.ok(/j\.mac && X\.vs \? row\('vs'/.test(t), 'Mac 設定頁有開關');
  const L = JSON.parse(fs.readFileSync(path.join(ROOT, 'locales/zh-TW.json'), 'utf8'));
  for (const k of ['title', 'note', 'help', 'connOn', 'connOff']) for (const lg of ['zh-TW', 'en', 'ja']) assert.ok(JSON.parse(fs.readFileSync(path.join(ROOT, 'locales/' + lg + '.json'), 'utf8'))['settings.exp.vs.' + k], lg + ' 缺 settings.exp.vs.' + k);
  W('監視器 vsync 開關：預設關、只有 Mac、環境變數、要重開、接線、字串'); }

{ /* mvfix（2026-12-01）：mon_vsync 的自編 libmpv 載不起來（舊版寫死 /opt/homebrew、朋友的 Mac 沒 Homebrew）→ 退回一般 libmpv、這次不走 B、設定頁顯示原因 */
  const MV = '/x/mon_vsync', HB = '/opt/homebrew/lib/libmpv.2.dylib', BUN = '/App/Resources/bundle/lib/libmpv.2.dylib', loads = [];
  const bad = p => { loads.push(p); throw new Error('Failed to load shared library: dlopen(' + p + ', 0x0001): Library not loaded: /opt/homebrew/opt/libass/lib/libass.9.dylib\n  Referenced from: <x> ' + p + '\n  Reason: tried: \'/opt/homebrew/opt/libass/lib/libass.9.dylib\' (no such file)'); };
  const ok = p => { loads.push(p); }, has = set => p => set.includes(p);
  let r = X.monVsLib({ want: true, dir: MV, load: bad, exists: has([BUN]), others: [BUN, HB] });
  assert.strictEqual(r.path, BUN, '載入失敗＝退回全包版 bundle 的 libmpv'); assert.strictEqual(r.vs, false, '這次不走 mon_vsync（W 路）');
  assert.ok(/libass\.9\.dylib/.test(r.fail) && /\/opt\/homebrew/.test(r.fail), '原因短句帶缺的庫：' + r.fail); assert.ok(/Library not loaded/.test(r.err), '完整錯誤給 log');
  r = X.monVsLib({ want: true, dir: MV, load: bad, exists: has([HB]), others: [BUN, HB] }); assert.strictEqual(r.path, HB, '一般版：退回 Homebrew');
  r = X.monVsLib({ want: true, dir: MV, load: bad, exists: has([]), others: [BUN, HB] }); assert.strictEqual(r.path, ''); assert.ok(r.fail, '都沒有＝空路徑（mpvStart 報「找不到 libmpv」）但原因仍在');
  loads.length = 0; r = X.monVsLib({ want: true, dir: MV, load: ok, exists: has([HB]), others: [HB] }); assert.deepStrictEqual([r.path, r.vs, r.fail], [MV + '/libmpv.2.dylib', true, '']); assert.deepStrictEqual(loads, [MV + '/libmpv.2.dylib']);
  loads.length = 0; r = X.monVsLib({ want: true, dir: MV, fail: '先前失敗', load: ok, exists: has([HB]), others: [HB] }); assert.deepStrictEqual([r.path, r.fail, loads.length], [HB, '先前失敗', 0], '同一次執行失敗過就不再試');
  loads.length = 0; r = X.monVsLib({ want: false, dir: MV, load: ok, exists: has([HB]), others: [HB] }); assert.deepStrictEqual([r.path, r.vs, loads.length], [HB, false, 0], '開關關＝不碰 mon_vsync');
  r = X.monVsLib({ want: true, dir: '', load: ok, exists: has([HB]), others: [HB] }); assert.deepStrictEqual([r.path, r.fail], [HB, ''], '沒有 mon_vsync 資料夾＝照舊、不算失敗');
  r = X.monVsLib({ want: true, dir: MV, load: () => { throw new Error('dlopen: slice is not valid mach-o file'); }, exists: has([HB]), others: [HB] }); assert.ok(/mach-o/.test(r.fail), '非相依錯誤＝第一行');
  assert.strictEqual(X.state({}, {}, true, { mon: 'under', vs: true, vsFail: '缺少相依函式庫 libass.9.dylib' }).vs.fail, '缺少相依函式庫 libass.9.dylib'); assert.strictEqual(X.state({}, {}, true, { mon: 'under', vs: true }).vs.fail, '');
  const m = fs.readFileSync(path.join(ROOT, 'desktop/main.js'), 'utf8'), t = fs.readFileSync(path.join(ROOT, 'core/logic_console.v3.template.html'), 'utf8');
  assert.ok(/function libmpvPath\(\)[^]{0,400}EXPF\.monVsLib\(/.test(m), 'libmpvPath 走 monVsLib（先試載）'); assert.ok(/vsFail: MAC \? MONVS_FAIL : ''/.test(m), '設定頁拿得到原因');
  assert.ok(/if \(vsDir && path\.dirname\(exe\) === vsDir\) \{ opt\.vo = 'libmpv'/.test(m), '退回一般 libmpv＝exe 不在 mon_vsync＝不切 vo=libmpv（W 路）');
  assert.ok(/'data-exp-fail': which/.test(t), '設定頁有失敗原因那行');
  for (const lg of ['zh-TW', 'en', 'ja']) assert.ok(JSON.parse(fs.readFileSync(path.join(ROOT, 'locales/' + lg + '.json'), 'utf8'))['settings.exp.vs.fail'], lg + ' 缺 settings.exp.vs.fail');
  W('mvfix：mon_vsync libmpv 載入失敗→退回一般 libmpv、不走 B、設定頁原因'); }

{ /* mvfix：真的 dylib（Mac＋有 mon_vsync＋有一般 libmpv 才跑）：把 mon_vsync 的 libmpv 複製一份、把 libass 改指到不存在的路徑（＝沒裝 Homebrew 的樣子），
     子程序用 koffi 走 monVsLib → 應退回一般 libmpv，且那支 libmpv 能 mpv_create／mpv_initialize（vo=null、不開視窗） */
  const { spawnSync } = require('child_process');
  const vs = [process.env.MONVS_DIR, path.join(ROOT, 'runtime/mon_vsync')].find(d => d && fs.existsSync(path.join(d, 'libmpv.2.dylib')));
  const others = [path.join(ROOT, 'runtime/bundle/lib/libmpv.2.dylib'), '/opt/homebrew/lib/libmpv.2.dylib', '/usr/local/lib/libmpv.2.dylib'];
  if (process.platform !== 'darwin' || !vs || !others.some(p => fs.existsSync(p))) W('mvfix 真 dylib：跳過（不是 Mac／沒有 runtime/mon_vsync／沒有一般 libmpv）');
  else {
    const d = fs.mkdtempSync(path.join(os.tmpdir(), 'mvfix-')); for (const f of fs.readdirSync(vs)) if (/\.dylib$/.test(f)) fs.copyFileSync(path.join(vs, f), path.join(d, f));
    const lib = path.join(d, 'libmpv.2.dylib'), deps = spawnSync('otool', ['-L', lib], { encoding: 'utf8' }).stdout.split('\n').slice(1).map(l => l.trim().split(' (')[0]).filter(Boolean);
    const victim = deps.find(x => /libass/.test(x)) || deps.find(x => !/^\/(usr\/lib|System)\//.test(x) && !/libmpv\.2/.test(x));
    assert.ok(victim, '找不到可以弄壞的相依'); const gone = '/nonexistent_mvfix/' + victim.split('/').pop();
    assert.strictEqual(spawnSync('install_name_tool', ['-change', victim, gone, lib]).status, 0); spawnSync('codesign', ['-f', '-s', '-', lib]);
    const js = `const X = require(${JSON.stringify(path.join(ROOT, 'desktop/expflags.js'))}), koffi = require(${JSON.stringify(path.join(ROOT, 'desktop/node_modules/koffi'))}), fs = require('fs');
      const r = X.monVsLib({ want: true, dir: ${JSON.stringify(d)}, load: p => koffi.load(p), exists: p => fs.existsSync(p), others: ${JSON.stringify(others)} });
      const L = koffi.load(r.path), create = L.func('void* mpv_create()'), set = L.func('int mpv_set_option_string(void*, str, str)'), init = L.func('int mpv_initialize(void*)'), ver = L.func('unsigned long mpv_client_api_version()'), term = L.func('void mpv_terminate_destroy(void*)'), getp = L.func('str mpv_get_property_string(void*, str)');
      const h = create(); for (const [k, v] of [['vo', 'null'], ['ao', 'null'], ['idle', 'yes'], ['config', 'no'], ['terminal', 'no']]) set(h, k, v); const rc = init(h); const pv = getp(h, 'mpv-version'); term(h);
      console.log(JSON.stringify({ path: r.path, vs: r.vs, fail: r.fail, rc, api: Number(ver()), pv }));`;
    const o = spawnSync(process.execPath, ['-e', js], { encoding: 'utf8', timeout: 60000 });
    fs.rmSync(d, { recursive: true, force: true });
    assert.strictEqual(o.status, 0, 'child 失敗：' + o.stderr); const j = JSON.parse(o.stdout.trim().split('\n').pop());
    assert.ok(others.includes(j.path), '退回一般 libmpv：' + j.path); assert.strictEqual(j.vs, false); assert.ok(j.fail.includes(gone.split('/').pop()), '原因帶缺的庫：' + j.fail);
    assert.strictEqual(j.rc, 0, '一般 libmpv 能初始化'); assert.ok(j.api > 0 && /mpv/.test(j.pv || ''), 'mpv 可用：' + j.pv);
    W('mvfix 真 dylib：弄壞 ' + victim.split('/').pop() + ' → 退回 ' + j.path + '（' + j.pv + '）'); }
}

{ const started = { mon: 'off' };
  assert.strictEqual(X.state({}, { exp_monembed: true }, false, started).mon.restart, true);
  assert.strictEqual(X.state({}, {}, false, started).mon.restart, false);
  assert.strictEqual(X.state({}, { exp_monembed: true }, false, { mon: 'hole' }).mon.restart, false);
  assert.strictEqual(X.state({ EDITDESK_MONEMBED: '1' }, { exp_monembed: true }, false, { mon: 'hole' }).mon.env, true);
  assert.strictEqual(X.state({}, {}, true, { mon: 'under' }).mon.restart, false, 'Mac 固定 under＝不用重開');
  W('需重開判斷'); }

{ assert.deepStrictEqual(X.switchEngine({}, { exp_switch_content: true }), { engine: 'content', src: 'setting' });
  assert.deepStrictEqual(X.switchEngine({ EDITDESK_SWITCH_ENGINE: 'rules' }, { exp_switch_content: true }), { engine: 'rules', src: 'env' });
  assert.deepStrictEqual(X.switchEngine({ EDITDESK_SWITCH_ENGINE: 'content' }, {}), { engine: 'content', src: 'env' });
  assert.deepStrictEqual(X.switchEngine({ EDITDESK_SWITCH_ENGINE: 'bogus' }, {}), { engine: 'content', src: 'default' });
  assert.deepStrictEqual(X.switchEngine({}, { exp_switch_content: false }), { engine: 'rules', src: 'setting' });
  W('機位引擎與環境變數覆蓋'); }

{ const m = fs.readFileSync(path.join(ROOT, 'desktop/main.js'), 'utf8'), t = fs.readFileSync(path.join(ROOT, 'core/logic_console.v3.template.html'), 'utf8');
  assert.ok(/const MONSTART = EXPF\.monMode\(process\.env, S, MAC\)\.mode/.test(m)); assert.ok(/const MONEMBED = MONSTART === 'hole'/.test(m)); assert.ok(!/function monMaskMac|function monApplyHolesMac/.test(m), 'Mac 挖洞版已拆'); assert.ok(/const MONUNDER = MONSTART === 'under'/.test(m));
  assert.ok(/cmd === 'exp_set'\) return expSet\(a\)/.test(m)); assert.ok(/exp: expState\(\)/.test(m));
  assert.ok(/Bridge\.call\('exp_set'/.test(t)); assert.ok(/'bat', 'exp'[,\]]/.test(t));   /* 群組清單後來多了 'upd'（舊斷言寫死結尾，A2 前就紅） */ assert.ok(!/I18N\[l\]\[g\] = o/.test(t), 'settings.exp 群組不可直接灌進 I18N.exp（會蓋掉頂列「輸出」字串，畫面變 [object Object]）'); assert.ok(/I18N\[l\]\[g === 'exp' \? 'expf' : g\] = o/.test(t));
  const L = JSON.parse(fs.readFileSync(path.join(ROOT, 'locales/zh-TW.json'), 'utf8'));
  assert.ok(/j\.mac \? null : row\('mon'/.test(t), 'Mac 設定頁不顯示監視器開關');
  for (const k of ['title', 'help', 'off', 'on', 'envNote', 'restart', 'saveFail', 'mon.titleWin', 'mon.noteWin', 'mon.help', 'mon.connOn', 'mon.connOff', 'sw.title', 'sw.note', 'sw.help', 'ai.title', 'ai.note', 'ai.help', 'ai.connOn', 'ai.connOff', 'sw.connOn', 'sw.connOff']) assert.ok(L['settings.exp.' + k], '缺字串 settings.exp.' + k);
  W('接線與字串表'); }

{ const { spawnSync } = require('child_process'), PY = process.env.PY || (process.platform === 'win32' ? 'python' : path.join(os.homedir(), 'venvs/editdesk/bin/python'));
  const run = (S, env) => { fs.writeFileSync(F, JSON.stringify(S)); const r = spawnSync(PY, ['-I', '-c', 'import sys; sys.path.insert(0, sys.argv[1]); import common; print(common.exp_switch_engine())', path.join(ROOT, 'core')], { env: Object.assign({ PATH: process.env.PATH, EDITDESK_APPDIR: tmp }, env || {}), encoding: 'utf8' }); assert.strictEqual(r.status, 0, r.stderr); return r.stdout.trim(); };
  assert.strictEqual(run({}), 'content'); assert.strictEqual(run({ exp_switch_content: false }), 'rules'); assert.strictEqual(run({ exp_switch_content: true }), 'content');
  assert.strictEqual(run({ exp_switch_content: true }, { EDITDESK_SWITCH_ENGINE: 'rules' }), 'rules');
  W('Python 讀同一份設定檔'); }
fs.rmSync(tmp, { recursive: true, force: true });
console.log('test_exp_features: PASS');
