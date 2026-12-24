/* 外掛（H2 第一期）：node tests/test_plugins.js
   載入／壞 plugin.json／白名單夾範圍／掃描擋保密模組／L1 逾時、停止、排隊、自動停用／ops 白名單與 work_dir／環境與路徑隔離／官方示範外掛／面板參數管線與復原點 */
const assert = require('assert'), fs = require('fs'), os = require('os'), path = require('path'), cp = require('child_process');
const ROOT = path.join(__dirname, '..'), P = require('../desktop/plugins.js'), PARAMS = P.PARAMS;
const W = n => { process.stdout.write('ok  ' + n + '\n'); };
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'plug-')), PY = process.env.PLUGIN_TEST_PYTHON || (process.platform === 'win32' ? 'python' : 'python3');
let seq = 0;
const J = (f, o) => { fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, typeof o === 'string' ? o : JSON.stringify(o, null, 1)); };
function mk(over, files) {   /* 在新家目錄建一個使用者外掛 */
  const home = fs.mkdtempSync(path.join(tmp, 'h' + (++seq) + '-')), id = (over && over.id) || 'u.t' + seq, dir = path.join(home, 'plugins', id);
  J(path.join(dir, 'plugin.json'), Object.assign({ schema: 1, id, name: 'T', version: '0.1.0', level: 1, slot: 'reel.features', command: { run: 'main.py', runtime: 'python', verbs: ['go'], timeout_s: 5 }, permissions: ['project.read'] }, over || {}));
  for (const [n, s] of Object.entries(files || {})) J(path.join(dir, n), s);
  const errs = [], m = P.createManager({ home, builtinDir: null, python: PY, logErr: (src, msg) => errs.push({ src, msg }), appVersion: '0.7.0' });
  return { home, id, dir, errs, m };
}
const SDK = 'import plugin_sdk as sdk\n';
const OKPLUG = SDK + '@sdk.verb("go")\ndef go(r):\n    return sdk.result(message="hi", ops=[{"cmd":"reel.seek","args":{"t":1.5}}])\nsdk.main()\n';
const alive = pid => { try { process.kill(pid, 0); return true; } catch (e) { return false; } };
const sleep = ms => new Promise(r => setTimeout(r, ms));

(async () => {
  /* ---- 白名單檔本身 ---- */
  { const seen = new Set();
    for (const p of PARAMS.params) {
      assert.ok(!seen.has(p.path), '路徑重複 ' + p.path); seen.add(p.path);
      assert.ok(['reel', 'talk'].includes(p.layout) && typeof p.live === 'boolean' && p.apply, p.path);
      if (p.type === 'number') { assert.ok(p.range[0] < p.range[1] && p.default >= p.range[0] && p.default <= p.range[1], p.path + ' 預設不在範圍'); }
      if (p.type === 'enum') assert.ok(PARAMS.lists[p.list].includes(p.default), p.path);
    }
    /* 範圍跟現有程式一致（reel_audio.RANGES／GAIN_RANGE） */
    const ra = fs.readFileSync(path.join(ROOT, 'core', 'reel_audio.py'), 'utf8'), g = p => PARAMS.params.find(x => x.path === p).range;
    assert.deepStrictEqual(g('settings.audio.duck_db'), [-30, 0]); assert.ok(/'duck_db': \(-30\.0, 0\.0\)/.test(ra)); assert.ok(/'lufs': \(-30\.0, -5\.0\)/.test(ra)); assert.deepStrictEqual(g('settings.audio.lufs'), [-30, -5]);
    assert.ok(/'music_fade_in': \(0\.0, 5\.0\)/.test(ra)); assert.deepStrictEqual(g('settings.audio.music_fade_in'), [0, 5]); assert.ok(/GAIN_RANGE = \(-40\.0, 20\.0\)/.test(ra)); assert.deepStrictEqual(g('clip.gain'), [-40, 20]);
    /* 不收保密模組的參數 */
    for (const p of PARAMS.params) assert.ok(!/speaker|switch|funnel|rank|smile|habit|decay|cutlist/i.test(p.path), p.path);
    W('參數白名單：路徑唯一、預設在範圍、範圍同 reel_audio、不含保密參數'); }

  /* ---- commands.js 的 plugin:true 跟 JSON 一致，且不開放危險指令 ---- */
  { const src = fs.readFileSync(path.join(ROOT, 'desktop', 'commands.js'), 'utf8');
    const flagged = new Set([...src.matchAll(/register\(\{ id: '([^']+)', plugin: true,/g)].map(m => m[1]));
    for (const m of src.matchAll(/for \(const \[id, el, l\] of \[((?:\['[^\]]+'\](?:, )?)+)\]\)\s*\n\s*register\(\{ id, plugin: true/g)) for (const x of m[1].matchAll(/\['([^']+)'/g)) flagged.add(x[1]);
    assert.deepStrictEqual([...flagged].sort(), [...PARAMS.cmds.talk].sort(), 'commands.js plugin:true 要等於 plugin_params.json cmds.talk');
    for (const bad of ['flow.runAll', 'flow.group', 'flow.step', 'flow.export', 'flow.continue', 'tx.cut', 'tx.keep', 'tx.edit', 'clip.cut', 'bin.remove', 'bin.loadDir', 'bin.addFile', 'track.delete', 'clip.removeSource', 'tx.captions']) assert.ok(!flagged.has(bad), bad + ' 不能開放');
    W('commands.js plugin:true ＝ 白名單 ' + flagged.size + ' 個，危險指令都沒開'); }

  /* ---- plugin.json 驗證 ---- */
  { const ok = { schema: 1, id: 'a.b', name: { en: 'x' }, version: '1.0.0', level: 0, slot: 'reel.features', panel: 'panel.json' };
    assert.deepStrictEqual(P.validateManifest(ok, 'a.b').errors, []);
    const bad = (o, re) => { const e = P.validateManifest(Object.assign({}, ok, o), 'a.b').errors.join('|'); assert.ok(re.test(e), JSON.stringify(o) + ' → ' + e); };
    bad({ id: 'A.B' }, /id/); bad({ id: 'x.y' }, /資料夾/); bad({ schema: 2 }, /schema/); bad({ level: 2 }, /level/); bad({ slot: 'x' }, /slot/); bad({ version: 'a' }, /version/); bad({ name: null }, /name/);
    bad({ permissions: ['files.outside'] }, /files\.outside/); bad({ permissions: ['root'] }, /未知權限/); bad({ panel: '../x.json' }, /panel/); bad({ level: 1, panel: undefined }, /command/);
    bad({ level: 1, command: { run: 'main.py', runtime: 'ruby', verbs: ['a'] } }, /runtime/); bad({ level: 1, command: { run: 'main.py', runtime: 'python', verbs: ['A b'] } }, /動詞/); bad({ level: 1, command: { run: 'main.py', runtime: 'python', verbs: ['a'], timeout_s: 9999 } }, /timeout/);
    assert.ok(P.validateManifest(Object.assign({}, ok, { extra: 1 }), 'a.b').warnings.some(w => /extra/.test(w)), '未知欄位＝警告不擋');
    W('plugin.json 驗證'); }

  /* ---- 壞 plugin.json／缺檔／id 重複：不載入、錯誤進 errors（src plugin:<id>）、其他外掛不受影響 ---- */
  { const a = mk({ id: 'u.good', level: 0, command: undefined, permissions: [], panel: 'panel.json' }, { 'panel.json': { controls: [{ type: 'toggle', label: 'x', bind: 'settings.audio.duck' }] } });
    const bd = path.join(a.home, 'plugins', 'u.broken'); J(path.join(bd, 'plugin.json'), '{ not json'); J(path.join(a.home, 'plugins', 'u.nopanel', 'plugin.json'), { schema: 1, id: 'u.nopanel', name: 'n', version: '1.0.0', level: 0, slot: 'reel.features', panel: 'panel.json' });
    const L = a.m.scan(), by = Object.fromEntries(L.map(r => [r.id, r]));
    assert.strictEqual(by['u.broken'].status, 'invalid'); assert.strictEqual(by['u.nopanel'].status, 'invalid'); assert.strictEqual(by['u.good'].status, 'needs_consent');
    assert.ok(a.errs.some(e => e.src === 'plugin:u.broken') && a.errs.some(e => e.src === 'plugin:u.nopanel'), JSON.stringify(a.errs));
    assert.deepStrictEqual(a.m.panels('reel.features'), [], '沒同意的外掛不出面板');
    assert.ok(a.m.consent('u.good').ok); assert.strictEqual(a.m.panels('reel.features').length, 1);
    W('壞 plugin.json／缺 panel：不載入、進 errors、好的照常'); }

  /* ---- panel.json：bind 白名單、夾範圍、格子對應 ---- */
  { const man = { slot: 'reel.features', level: 0 }, v = c => P.validatePanel({ controls: c }, man);
    let r = v([{ type: 'slider', label: 'l', bind: 'settings.audio.lufs', min: -30, max: 0, default: 0 }]);
    assert.deepStrictEqual(r.errors, []); const s = r.panel.controls[0]; assert.strictEqual(s.max, -5, 'lufs max 0 → 夾回 -5'); assert.strictEqual(s.default, -5); assert.ok(r.warnings.some(w => /超出/.test(w)));
    r = v([{ type: 'slider', label: 'l', bind: 'clip.color.brightness', min: -5, max: 5 }]); assert.strictEqual(r.panel.controls[0].min, -0.3); assert.strictEqual(r.panel.controls[0].max, 0.3);   /* col1：範圍＝core/color_params.json（窄範圍） */
    assert.ok(v([{ type: 'slider', label: 'l', bind: 'logic.cut.threshold' }]).errors.some(e => /白名單/.test(e)), '白名單以外的路徑被拒');
    assert.ok(v([{ type: 'slider', label: 'l', bind: 'talk.audio.volume' }]).errors.some(e => /訪談/.test(e)), '訪談參數不能放短片格子');
    assert.ok(v([{ type: 'toggle', label: 'l', bind: 'clip.gain' }]).errors.length, '型別不合');
    assert.ok(v([{ type: 'slider', label: 'l', bind: 'settings.audio.duck_db', scope: 'all' }]).errors.length, '專案層參數不能有 scope');
    assert.ok(v([{ type: 'button', label: 'b', action: { cmd: 'flow.runAll' } }]).errors.length, '不開放的指令');
    assert.ok(v([{ type: 'button', label: 'b', action: { cmd: 'reel.seek', args: { t: 1 } } }]).errors.length === 0);
    assert.ok(v([{ type: 'button', label: 'b', action: { cmd: '@self:nope' } }]).errors.length, '@self 動詞要在 verbs');
    r = v([{ type: 'select', label: 's', bind: 'clip.color.preset', options: '@color.presets' }]); assert.deepStrictEqual(r.panel.controls[0].options, PARAMS.lists['color.presets']);
    r = v([{ type: 'select', label: 's', bind: 'clip.color.preset', options: ['warm', 'evil'] }]); assert.deepStrictEqual(r.panel.controls[0].options, ['warm']); assert.ok(r.warnings.length);
    r = v([{ type: 'group', label: 'g', controls: [{ type: 'toggle', label: 't', bind: 'settings.audio.duck' }] }]); assert.strictEqual(r.panel.controls[0].controls.length, 1);
    const talk = { slot: 'talk.features', level: 0 };
    assert.deepStrictEqual(P.validatePanel({ controls: [{ type: 'select', label: 's', bind: 'talk.captions.preset' }] }, talk).errors, []);
    assert.ok(P.validatePanel({ controls: [{ type: 'toggle', label: 's', bind: 'settings.audio.duck' }] }, talk).errors.length, '短片參數不能放訪談格子');
    assert.ok(P.validatePanel({ controls: [{ type: 'button', label: 'b', action: { cmd: 'tl.seek', args: { t: 1 } } }] }, talk).errors.length === 0);
    assert.ok(P.validatePanel({ controls: [{ type: 'button', label: 'b', action: { cmd: 'tx.cut' } }] }, talk).errors.length, '訪談也不能剪字');
    assert.ok(P.validatePanel({ nope: 1 }, man).errors.length);
    W('panel.json：bind 白名單、夾範圍、格子對應（短片／訪談）、指令白名單'); }

  /* ---- 安裝時掃描 ---- */
  { const bads = { 'a.py': 'import speaker_switch\n', 'b.py': 'from funnel import rank\n', 'c.js': "const x = require('../core/common.js')\n", 'd.py': "p = 'core/reel_edit.py'\n", 'e.py': "import sys\nsys.path.insert(0, '/x')\n", 'f.py': "import importlib\nimportlib.import_module('decide')\n", 'g.py': 'x = open("habits_learn.py")\n', 'h.py': "import os\nos.path.join(root, 'core')\n", 'i.py': 'from common import x\n', 'j.js': "spawn('python', ['automix.py'])\n" };
    for (const [f, s] of Object.entries(bads)) { const a = mk({ id: 'u.scan' + f.replace('.', '') }, { 'main.py': OKPLUG, [f]: s }); const r = a.m.scan().find(x => x.id === a.id); assert.strictEqual(r.status, 'blocked', f + ' 應被擋'); assert.ok(!a.m.consent(a.id).ok, '擋下的不能同意'); }
    const ok = mk({ id: 'u.scanok' }, { 'main.py': OKPLUG + '# decide what to do: we decided\nencore = 1\nscore = decide_text("x") if False else 0\n', 'helper.py': 'import json, os, re\nx = "the core idea"\n' });
    assert.strictEqual(ok.m.scan().find(x => x.id === ok.id).status, 'needs_consent', JSON.stringify(ok.m.scan()[0].errors));
    const lnk = mk({ id: 'u.lnk' }, { 'main.py': OKPLUG }); fs.symlinkSync('/etc/hosts', path.join(lnk.dir, 'x.txt')); assert.strictEqual(lnk.m.scan().find(x => x.id === lnk.id).status, 'blocked', '符號連結擋掉');
    W('掃描：保密模組名／core/ 路徑／sys.path／符號連結被擋，一般用字不誤殺'); }

  /* ---- 同意、雜湊、改檔重新同意、安全模式、停用 ---- */
  { const a = mk({ id: 'u.hash' }, { 'main.py': OKPLUG });
    assert.strictEqual(a.m.scan()[0].status, 'needs_consent');
    assert.ok(!a.m.consent(a.id, []).ok, '少允許權限不能啟用'); assert.ok(!a.m.consent(a.id, ['net']).ok);
    assert.ok(a.m.consent(a.id, ['project.read']).ok); assert.strictEqual(a.m.get(a.id).status, 'ok');
    const st = JSON.parse(fs.readFileSync(path.join(a.home, 'plugins', '_state.json'), 'utf8')); assert.strictEqual(st[a.id].hash.length, 64); assert.deepStrictEqual(st[a.id].granted, ['project.read']);
    assert.ok(a.m.setEnabled(a.id, false).ok); assert.strictEqual(a.m.get(a.id).status, 'disabled'); assert.ok(a.m.setEnabled(a.id, true).ok);
    fs.appendFileSync(path.join(a.dir, 'main.py'), '# tampered\n'); a.m.scan(); assert.strictEqual(a.m.get(a.id).status, 'changed'); assert.ok(!a.m.setEnabled(a.id, true).ok, '改過要重新同意'); assert.ok(a.m.consent(a.id).ok); assert.strictEqual(a.m.get(a.id).status, 'ok');
    fs.mkdirSync(path.join(a.dir, 'work', 'x'), { recursive: true }); fs.writeFileSync(path.join(a.dir, 'work', 'x', 'o.txt'), '1'); a.m.scan(); assert.strictEqual(a.m.get(a.id).status, 'ok', 'work/ 不算改檔');
    const safe = P.createManager({ home: a.home, builtinDir: path.join(ROOT, 'desktop', 'plugins'), safeMode: true, python: PY, logErr() {} }).scan();
    assert.ok(!safe.some(r => r.id === a.id), '安全模式不載使用者外掛'); assert.ok(safe.some(r => r.id === 'atro.precheck'), '官方內建照載');
    assert.ok(a.m.remove(a.id).ok && !fs.existsSync(a.dir));
    W('同意／雜湊／改檔重新同意／work 不算／安全模式／停用／移除'); }

  /* ---- 官方示範外掛能載入 ---- */
  { const m = P.createManager({ home: fs.mkdtempSync(path.join(tmp, 'b-')), builtinDir: path.join(ROOT, 'desktop', 'plugins'), python: PY, logErr: (s, e) => assert.fail(s + ' ' + e) }), L = m.scan();
    assert.deepStrictEqual(L.map(r => r.id).sort(), ['atro.precheck', 'atro.quick-grade']); assert.ok(L.every(r => r.status === 'ok' && !r.errors.length && !r.warnings.length), JSON.stringify(L.map(r => [r.id, r.status, r.errors, r.warnings])));
    const qg = m.panels('reel.features').find(p => p.id === 'atro.quick-grade'); assert.ok(qg && qg.panel.controls.length >= 7);
    assert.deepStrictEqual(qg.panel.controls.find(c => c.bind === 'clip.color.brightness').live, true);
    W('官方示範外掛（快速調色＋音量、輸出前檢查）載入無警告'); }

  /* ---- L1：precheck 官方外掛實跑 ---- */
  { const m = P.createManager({ home: fs.mkdtempSync(path.join(tmp, 'b-')), builtinDir: path.join(ROOT, 'desktop', 'plugins'), python: PY, sdkDir: path.join(ROOT, 'plugin_sdk'), logErr: (s, e) => { if (!/沒有收到專案資料/.test(e)) assert.fail(s + ' ' + e); } }); m.scan();
    const snap = { format: 1, kind: 'reel', total_s: 12, clips: [{ id: 's1', start_s: 0, dur_s: 0.3 }, { id: 's2', start_s: 0.3, dur_s: 5 }, { id: 's3', start_s: 5.8, dur_s: 4 }], music: [{ id: 'a1', start_s: 0, in_s: 0, dur_s: 7 }], settings: { audio: { loudnorm: true, lufs: -9 }, captions: { enabled: true, style: { pos: 'custom', x: 0.5, y: 0.97 } }, export: { preset: 'ig' } }, targets: { ig: { name: 'IG Reels', safe: { top: 250, bot: 1250, l: 60, r: 1020 } } } };   /* exp12：安全框由 App 帶 */
    const prog = []; const r = await m.run('atro.precheck', 'check', {}, { kind: 'reel', snapshot: snap, projectDir: '/p', lang: 'en' }, p => prog.push(p));
    assert.ok(r.ok, JSON.stringify(r)); assert.ok(r.items.length === 5, JSON.stringify(r.items)); assert.ok(r.items.some(i => /too short/.test(i.text)) && r.items.some(i => /gap/.test(i.text)) && r.items.some(i => /Music/.test(i.text)) && r.items.some(i => /safe frame/.test(i.text)) && r.items.some(i => /Loudness target/.test(i.text)));
    assert.ok(prog.length >= 2 && prog.every(p => p.progress >= 0 && p.progress <= 1), '進度從 stderr 收到'); assert.ok(r.items.every((i, k, a) => !k || a[k - 1].t <= i.t), '依時間排序');
    const z = await m.run('atro.precheck', 'check', {}, { kind: 'reel', snapshot: { clips: [{ id: 's', start_s: 0, dur_s: 3 }], total_s: 3, music: [], settings: {} } }); assert.ok(z.ok && z.items.length === 0 && /沒有發現/.test(z.message));
    const ns = await m.run('atro.precheck', 'check', {}, {}); assert.ok(!ns.ok);
    W('L1 示範外掛 precheck：5 類問題、進度、排序、無問題、缺資料'); }

  /* ---- L1 協定：請求內容、權限過濾、環境與路徑隔離 ---- */
  { const a = mk({ id: 'u.env', permissions: [] }, { 'main.py': SDK + 'import os, sys, json\n@sdk.verb("go")\ndef go(r):\n    try:\n        import core\n        c = "core-importable"\n    except Exception:\n        c = "no-core"\n    try:\n        import helper\n        h = "cwd-importable"\n    except Exception:\n        h = "no-cwd"\n    return sdk.result(message={"env": sorted(k for k in os.environ if k.startswith("EDITDESK") or k in ("PYTHON" + "PATH", "NODE" + "_PATH")), "corep": c, "cwd": h, "has_project": "project" in r, "work": r["work_dir"], "flags": sys.flags.isolated, "path0": sys.path[0]})\nsdk.main()\n', 'helper.py': 'X = 1\n' });
    a.m.scan(); a.m.consent(a.id, []); process.env.EDITDESK_AI_TOKEN = 'secret'; process.env.PYTHONPATH = ROOT;
    const r = await a.m.run(a.id, 'go', {}, { kind: 'reel', snapshot: { x: 1 }, projectDir: '/p', fingerprint: 'abc' }); delete process.env.EDITDESK_AI_TOKEN; delete process.env.PYTHONPATH;
    assert.ok(r.ok, JSON.stringify(r) + JSON.stringify(a.m.get(a.id).errors)); const o = r.message; assert.deepStrictEqual(o.env, ['EDITDESK_PLUGIN_ID', 'EDITDESK_PLUGIN_SDK'], '只剩外掛自己的兩個變數，token／PYTHONPATH 都沒有'); assert.strictEqual(o.corep, 'no-core'); assert.strictEqual(o.cwd, 'no-cwd', '-I：目前目錄不在 sys.path'); assert.strictEqual(o.has_project, false, '沒 project.read 就沒有專案資料'); assert.strictEqual(o.flags, 1);
    assert.ok(o.work.startsWith(path.join(a.dir, 'work')) && fs.existsSync(o.work), 'work_dir 在外掛資料夾下並已建立');
    const b = mk({ id: 'u.env2' }, { 'main.py': SDK + '@sdk.verb("go")\ndef go(r):\n    return sdk.result(message={"p": r["project"]})\nsdk.main()\n' }); b.m.scan(); b.m.consent(b.id);
    assert.deepStrictEqual((await b.m.run(b.id, 'go', {}, { kind: 'reel', snapshot: { x: 1 }, projectDir: '/p' })).message.p, { kind: 'reel', dir: '/p', snapshot: { x: 1 } });
    W('L1 協定：-I、core/ 與 cwd 不在路徑、環境清乾淨、權限決定給不給 project、work_dir'); }

  /* ---- L1：逾時、錯誤、輸出上限、自動停用 ---- */
  { const a = mk({ id: 'u.slow', command: { run: 'main.py', runtime: 'python', verbs: ['go', 'bad', 'junk', 'big'], timeout_s: 1 } }, { 'main.py': SDK + 'import time, sys\n@sdk.verb("go")\ndef go(r):\n    time.sleep(40)\n@sdk.verb("bad")\ndef bad(r):\n    raise RuntimeError("boom")\n@sdk.verb("junk")\ndef junk(r):\n    sys.stdout.write("not json"); sys.stdout.flush(); sys.exit(3)\n@sdk.verb("big")\ndef big(r):\n    sys.stdout.write("x" * 9000000); sys.stdout.flush(); time.sleep(5)\nsdk.main()\n' });
    a.m.scan(); a.m.consent(a.id);
    let t0 = Date.now(), r = await a.m.run(a.id, 'go', {}, {}); assert.ok(!r.ok && r.timeout && Date.now() - t0 < 4000, JSON.stringify(r) + ' ' + (Date.now() - t0));
    assert.ok(a.errs.some(e => e.src === 'plugin:' + a.id && /逾時/.test(e.msg)), 'errors 有逾時記錄');
    r = await a.m.run(a.id, 'bad', {}, {}); assert.ok(!r.ok && /boom/.test(r.error), JSON.stringify(r));
    r = await a.m.run(a.id, 'junk', {}, {}); assert.ok(!r.ok && /結束碼 3/.test(r.error));
    assert.strictEqual(a.m.get(a.id).status, 'auto_disabled', '連續 3 次失敗自動停用'); assert.ok(a.errs.some(e => /自動停用/.test(e.msg)));
    assert.ok(!(await a.m.run(a.id, 'bad', {}, {})).ok, '停用後不能跑'); assert.ok(a.m.setEnabled(a.id, true).ok, '〔重新啟用〕可以'); assert.strictEqual(a.m.get(a.id).status, 'ok');
    r = await a.m.run(a.id, 'big', {}, {}); assert.ok(!r.ok && /8 MB/.test(r.error), JSON.stringify(r).slice(0, 200));
    const s = a.m.list().find(x => x.id === a.id).stats; assert.ok(s.runs >= 4 && s.max_ms >= 900 && s.fails >= 4 && s.last.length <= 10, JSON.stringify(s));
    r = await a.m.run(a.id, 'nope', {}, {}); assert.ok(!r.ok && /沒有這個動詞/.test(r.error));
    W('L1：逾時 1 秒收掉、例外／亂輸出／超量、連續 3 次自動停用、可重新啟用、耗時統計'); }

  /* ---- L1：停止＝收整個行程樹；同外掛排隊 ---- */
  { const a = mk({ id: 'u.stop', command: { run: 'main.py', runtime: 'python', verbs: ['go', 'quick'], timeout_s: 30 } }, { 'main.py': SDK + 'import os, subprocess, sys, time\n@sdk.verb("go")\ndef go(r):\n    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])\n    open(os.path.join(r["work_dir"], "pids.txt"), "w").write("%d %d" % (os.getpid(), p.pid))\n    time.sleep(60)\n@sdk.verb("quick")\ndef quick(r):\n    return sdk.result(message="q")\nsdk.main()\n' });
    a.m.scan(); a.m.consent(a.id);
    const p1 = a.m.run(a.id, 'go', {}, { fingerprint: 'k' }), p2 = a.m.run(a.id, 'quick', {}, { fingerprint: 'k' });
    const pf = path.join(a.dir, 'work', 'k', 'pids.txt'); for (let i = 0; i < 60 && !fs.existsSync(pf); i++) await sleep(100);
    const [pa, pb] = fs.readFileSync(pf, 'utf8').split(' ').map(Number); assert.ok(alive(pa) && alive(pb), '外掛與它的子行程都在跑');
    await sleep(200); a.m.stop(a.id); const r1 = await p1, r2 = await p2;
    assert.ok(r1.stopped && !r1.ok, JSON.stringify(r1)); assert.ok(r2.stopped, '排隊中的一起取消'); await sleep(300);
    assert.ok(!alive(pa) && !alive(pb), '整個行程樹都收掉（含孫行程）');
    assert.strictEqual(a.m.list().find(x => x.id === a.id).stats.fails, 0, '使用者按停止不算失敗');
    const q = [a.m.run(a.id, 'quick', {}, {}), a.m.run(a.id, 'quick', {}, {}), a.m.run(a.id, 'quick', {}, {})]; const rs = await Promise.all(q); assert.ok(rs.every(x => x.ok && x.message === 'q'), '排隊依序都跑完');
    W('L1：停止收整個行程樹（含孫行程）、排隊中的取消、停止不算失敗、同外掛排隊'); }

  /* ---- ops：只收白名單指令、參數型別、檔案要在 work_dir ---- */
  { const a = mk({ id: 'u.ops' }, { 'main.py': OKPLUG }); a.m.scan(); a.m.consent(a.id); const wd = a.m.workDir(a.id, 'fp'); fs.mkdirSync(wd, { recursive: true }); fs.writeFileSync(path.join(wd, 'a.wav'), 'x');
    const ck = a.m.checkOps(a.m.get(a.id), [{ cmd: 'reel.seek', args: { t: 1 } }, { cmd: 'reel.seek', args: { t: 'x' } }, { cmd: 'reel.seek', args: { t: 1, z: 1 } }, { cmd: 'flow.runAll' }, { cmd: 'reel.export' }, { cmd: 'reel.music_add', args: { file: path.join(wd, 'a.wav') } }, { cmd: 'reel.music_add', args: { file: '/etc/hosts' } },
      { cmd: 'reel.music_add', args: { file: path.join(wd, '..', '..', 'plugin.json') } }, { cmd: 'reel.set_param', args: { path: 'clip.gain', value: 3 } }, { cmd: 'reel.set_param', args: { path: 'logic.x', value: 3 } }, { cmd: 'reel.target', args: { seconds: 999 } }, { cmd: 'reel.target', args: { seconds: 30 } }, 'x'], { fingerprint: 'fp' });
    assert.deepStrictEqual(ck.ops.map(o => o.cmd + ':' + JSON.stringify(o.args)), ['reel.seek:{"t":1}', 'reel.music_add:' + JSON.stringify({ file: path.join(wd, 'a.wav') }), 'reel.set_param:{"path":"clip.gain","value":3}', 'reel.target:{"seconds":30}'], JSON.stringify(ck));
    assert.strictEqual(ck.errors.length, 9);
    const r = await a.m.run(a.id, 'go', {}, {}); assert.deepStrictEqual(r.ops, [{ cmd: 'reel.seek', args: { t: 1.5 } }]);
    const sl = mk({ id: 'u.opslink' }, { 'main.py': OKPLUG }); sl.m.scan(); sl.m.consent(sl.id); const w2 = sl.m.workDir(sl.id, 'fp'); fs.mkdirSync(w2, { recursive: true }); fs.symlinkSync('/etc/hosts', path.join(w2, 'ln.wav'));
    assert.strictEqual(sl.m.checkOps(sl.m.get(sl.id), [{ cmd: 'reel.music_add', args: { file: path.join(w2, 'ln.wav') } }], { fingerprint: 'fp' }).ops.length, 0, '指到 work_dir 外的符號連結不收');
    W('ops：白名單指令、參數型別／範圍、檔案限 work_dir（含 .. 與符號連結）、回應過濾'); }

  /* ---- 匯入別人的外掛（資料夾／.atroplugin）→ _draft → 〔加入〕 ---- */
  { const a = mk({ id: 'u.imp' }, { 'main.py': OKPLUG }); const src = path.join(tmp, 'srcplug', 'u.exch'); J(path.join(src, 'plugin.json'), { schema: 1, id: 'u.exch', name: 'x', version: '1.0.0', level: 0, slot: 'reel.features', panel: 'panel.json' }); J(path.join(src, 'panel.json'), { controls: [{ type: 'toggle', label: 't', bind: 'settings.audio.duck' }] });
    let r = a.m.importFrom(src); assert.ok(r.ok && r.id === 'u.exch', JSON.stringify(r)); assert.ok(fs.existsSync(path.join(a.home, 'plugins', '_draft', 'u.exch', 'plugin.json'))); assert.strictEqual(a.m.drafts().length, 1);
    assert.ok(!a.m.scan().some(x => x.id === 'u.exch'), '草稿不算已安裝'); assert.ok(a.m.draftAccept('u.exch').ok); assert.strictEqual(a.m.get('u.exch').status, 'needs_consent', '加入後仍要同意才啟用');
    const z = path.join(tmp, 'u.exch2.atroplugin'); const src2 = path.join(tmp, 'srcplug', 'u.exch2'); fs.cpSync(src, src2, { recursive: true }); J(path.join(src2, 'plugin.json'), { schema: 1, id: 'u.exch2', name: 'x', version: '1.0.0', level: 0, slot: 'reel.features', panel: 'panel.json' });
    cp.execFileSync(PY, ['-c', 'import zipfile,os,sys\nz=zipfile.ZipFile(sys.argv[1],"w")\nfor d,_,fs in os.walk(sys.argv[2]):\n    for f in fs: p=os.path.join(d,f); z.write(p, os.path.join("u.exch2", os.path.relpath(p,sys.argv[2])))\nz.close()', z, src2]);
    r = a.m.importFrom(z); assert.ok(r.ok && r.id === 'u.exch2', JSON.stringify(r));
    assert.ok(!a.m.importFrom(path.join(tmp, 'nothing')).ok); const bad = path.join(tmp, 'srcplug', 'bad'); J(path.join(bad, 'plugin.json'), { id: 'bad' }); const rb = a.m.importFrom(bad); assert.ok(!rb.ok, '格式錯的不能加入'); assert.ok(!a.m.draftAccept('u.bad').ok);
    a.m.draftDiscard('u.exch2'); assert.ok(!fs.existsSync(path.join(a.home, 'plugins', '_draft', 'u.exch2')));
    W('匯入：資料夾／.atroplugin → 草稿 → 加入（仍要同意）、壞的擋下、丟掉'); }

  /* ---- node runtime ---- */
  { const a = mk({ id: 'u.node', command: { run: 'main.js', runtime: 'node', verbs: ['go'], timeout_s: 5 } }, { 'main.js': "let s='';process.stdin.on('data',d=>s+=d).on('end',()=>{const r=JSON.parse(s);process.stdout.write(JSON.stringify({ok:true,message:'node '+r.verb,ops:[]}))})\n" });
    const m = P.createManager({ home: a.home, builtinDir: null, python: PY, node: process.execPath, logErr() {} }); m.scan(); m.consent(a.id); const r = await m.run(a.id, 'go', {}, {}); assert.ok(r.ok && r.message === 'node go', JSON.stringify(r));
    W('node runtime'); }

  /* ---- 面板參數管線＋ops 復原點（plugin_panel.js 的純邏輯，假 host） ---- */
  if (fs.existsSync(path.join(ROOT, 'desktop', 'plugin_panel.js'))) await require('./test_plugins_panel.js')({ assert, W, ROOT, PARAMS });

  fs.rmSync(tmp, { recursive: true, force: true });
  process.stdout.write('\nPASS test_plugins\n');
})().catch(e => { console.error(e); process.exit(1); });
