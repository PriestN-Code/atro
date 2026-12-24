/* test_macos_floor.js —— macfloor（2026-12-08）：Mac 地板單一來源＋打包閘門（desktop/scripts/macos_floor.js、after_pack.js）＋安裝精靈的系統版本／載入失敗原因（desktop/setup_env.js）。
   純 Node，不開 Electron、不打包：合成 Mach-O（LC_BUILD_VERSION／LC_VERSION_MIN_MACOSX、thin／fat、大小端）、本機 /bin/ls 對 vtool、假 .app 跑 afterPack。
   用法：node tests/test_macos_floor.js */
const assert = require('assert'), fs = require('fs'), os = require('os'), path = require('path'), { spawnSync } = require('child_process');
const F = require('../desktop/scripts/macos_floor.js'), AP = require('../desktop/scripts/after_pack.js'), S = require('../desktop/setup_env.js');
const tests = []; const T = (n, f) => tests.push([n, f]);
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'macfloor-'));
const enc = v => { const [a, b, c] = v.split('.').map(Number); return (a << 16) | ((b || 0) << 8) | (c || 0); };
/* 合成 64 位元 thin Mach-O：一個版本指令（build＝LC_BUILD_VERSION，min＝LC_VERSION_MIN_MACOSX，none＝只有別的指令） */
function thin(minos, kind = 'build', cpu = 0x0100000c, platform = 1) {
  const cmds = [];
  const other = Buffer.alloc(16); other.writeUInt32LE(0x1b, 0); other.writeUInt32LE(16, 4); cmds.push(other);   // LC_UUID 佔位
  if (kind === 'build') { const c = Buffer.alloc(24); c.writeUInt32LE(0x32, 0); c.writeUInt32LE(24, 4); c.writeUInt32LE(platform, 8); c.writeUInt32LE(enc(minos), 12); c.writeUInt32LE(enc(minos), 16); cmds.push(c); }
  if (kind === 'min') { const c = Buffer.alloc(16); c.writeUInt32LE(0x24, 0); c.writeUInt32LE(16, 4); c.writeUInt32LE(enc(minos), 8); c.writeUInt32LE(enc(minos), 12); cmds.push(c); }
  const body = Buffer.concat(cmds), h = Buffer.alloc(32);
  h.writeUInt32LE(0xfeedfacf, 0); h.writeUInt32LE(cpu, 4); h.writeUInt32LE(0, 8); h.writeUInt32LE(6, 12); h.writeUInt32LE(cmds.length, 16); h.writeUInt32LE(body.length, 20);
  return Buffer.concat([h, body, Buffer.alloc(64)]);
}
function fat(slices) {
  const hdr = Buffer.alloc(8 + 20 * slices.length); hdr.writeUInt32BE(0xcafebabe, 0); hdr.writeUInt32BE(slices.length, 4);
  let off = 4096; const parts = [];
  slices.forEach((s, i) => { hdr.writeUInt32BE(s.readUInt32LE(4), 8 + i * 20); hdr.writeUInt32BE(0, 12 + i * 20); hdr.writeUInt32BE(off, 16 + i * 20); hdr.writeUInt32BE(s.length, 20 + i * 20); hdr.writeUInt32BE(12, 24 + i * 20); parts.push([off, s]); off += 4096 * Math.ceil(s.length / 4096); });
  const out = Buffer.alloc(off); hdr.copy(out, 0); for (const [o, s] of parts) s.copy(out, o); return out;
}
const put = (rel, buf) => { const p = path.join(tmp, rel); fs.mkdirSync(path.dirname(p), { recursive: true }); fs.writeFileSync(p, buf); return p; };

T('地板值：package.json macosFloor＝15.0（單一來源；格式錯就丟錯）', () => {
  assert.strictEqual(F.floorValue(), '15.0');
  const bad = put('pkg_bad.json', '{"macosFloor":"fifteen"}'); assert.throws(() => F.floorValue(bad), /macosFloor/);
  assert.throws(() => F.floorValue(put('pkg_none.json', '{}')), /macosFloor/);
});
T('版本編碼／比較', () => {
  assert.strictEqual(F.verStr(enc('26.2')), '26.2'); assert.strictEqual(F.verStr(enc('10.14')), '10.14'); assert.strictEqual(F.verStr(enc('13.3.1')), '13.3.1');
  assert.strictEqual(F.verCmp('15.0', '15'), 0); assert.strictEqual(F.verCmp('26.2', '26.0'), 1); assert.strictEqual(F.verCmp('14.9', '15.0'), -1); assert.strictEqual(F.verCmp('15.0.1', '15.0'), 1);
});
T('machoInfo：LC_BUILD_VERSION／LC_VERSION_MIN_MACOSX／沒有版本指令／不是 Mach-O／Java class', () => {
  assert.deepStrictEqual(F.machoInfo(put('a/b1', thin('26.2'))).map(x => [x.arch, x.minos]), [['arm64', '26.2']]);
  assert.deepStrictEqual(F.machoInfo(put('a/b2', thin('10.13', 'min', 0x01000007))).map(x => [x.arch, x.minos]), [['x86_64', '10.13']]);
  assert.strictEqual(F.machoInfo(put('a/b3', thin('', 'none')))[0].minos, null);
  assert.strictEqual(F.machoInfo(put('a/t.txt', 'hello world, not a binary')), null);
  const cls = Buffer.alloc(16); cls.writeUInt32BE(0xcafebabe, 0); cls.writeUInt32BE(0x00000041, 4); assert.strictEqual(F.machoInfo(put('a/X.class', cls)), null, 'Java class 不當 fat');
  assert.strictEqual(F.machoInfo(put('a/empty', '')), null);
});
T('machoInfo：fat 檔每個切片；scanTree 取各切片最大值', () => {
  const p = put('f/uni', fat([thin('10.14', 'build', 0x01000007), thin('11.0')]));
  assert.deepStrictEqual(F.machoInfo(p).map(x => [x.arch, x.minos]), [['x86_64', '10.14'], ['arm64', '11.0']]);
  assert.strictEqual(F.scanTree(path.join(tmp, 'f'))[0].minos, '11.0');
});
T('machoInfo：非 macOS 平台（iOS）的 LC_BUILD_VERSION 不算 macOS 地板', () => {
  const r = F.scanTree(path.dirname(put('ios/x', thin('17.0', 'build', 0x0100000c, 2))));
  assert.strictEqual(r.length, 1); assert.strictEqual(r[0].minos, null);
});
T('本機真檔：/bin/ls 的 minos 與 vtool 一致', () => {
  const v = spawnSync('vtool', ['-show-build', '/bin/ls'], { encoding: 'utf8' });
  if (v.status !== 0) return console.log('  （略過：沒有 vtool）');
  const want = [...v.stdout.matchAll(/minos ([\d.]+)/g)].map(m => m[1]);
  assert.deepStrictEqual(F.machoInfo('/bin/ls').map(x => x.minos), want);
});
T('gate：全部 ≤ 地板＝通過；任何一個 > 地板＝失敗並列出（不跟符號連結）', () => {
  const app = path.join(tmp, 'Good.app', 'Contents');
  put('Good.app/Contents/MacOS/Atro', thin('13.0')); put('Good.app/Contents/Resources/bundle/bin/ffmpeg', thin('15.0')); put('Good.app/Contents/Resources/bundle/lib/libx.dylib', thin('14.0', 'min'));
  put('Good.app/Contents/Resources/app.asar', 'not macho');
  fs.symlinkSync('/bin/ls', path.join(app, 'Resources', 'ls_link'));
  let r = F.gate(path.join(tmp, 'Good.app'), '15.0');
  assert.ok(r.ok, F.gateText(r)); assert.strictEqual(r.total, 3); assert.strictEqual(r.max, '15.0'); assert.match(F.gateText(r), /通過：3 個 Mach-O，最高 minos 15.0/);
  put('Good.app/Contents/Resources/bundle/python/lib/mlx/libmlx.dylib', thin('26.2')); put('Good.app/Contents/Resources/mon_vsync/libavcodec.63.dylib', fat([thin('26.0')]));
  r = F.gate(path.join(tmp, 'Good.app'), '15.0');
  assert.ok(!r.ok); assert.deepStrictEqual(r.over.map(x => x.minos + ' ' + x.rel.split(path.sep).join('/')).sort(), ['26.0 Contents/Resources/mon_vsync/libavcodec.63.dylib', '26.2 Contents/Resources/bundle/python/lib/mlx/libmlx.dylib']);
  assert.match(F.gateText(r), /失敗：2 個/); assert.match(F.gateText(r), /libmlx\.dylib/);
  assert.ok(F.gate(path.join(tmp, 'Good.app'), '26.2').ok, '地板 26.2 時同一批都過');
});
T('CLI：超標結束碼 1、通過 0', () => {
  const cli = path.join(__dirname, '..', 'desktop', 'scripts', 'macos_floor.js');
  assert.strictEqual(spawnSync(process.execPath, [cli, path.join(tmp, 'Good.app'), '15.0']).status, 1);
  assert.strictEqual(spawnSync(process.execPath, [cli, path.join(tmp, 'Good.app'), '27.0']).status, 0);
});
const plistXml = min => '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n<plist version="1.0">\n<dict>\n    <key>CFBundleName</key>\n    <string>Atro</string>\n' + (min ? '    <key>LSMinimumSystemVersion</key>\n    <string>' + min + '</string>\n' : '') + '</dict>\n</plist>\n';
T('Info.plist：有就改、沒有就加；不是 XML 就丟錯', () => {
  const a = put('pl/a.plist', plistXml('13.0')); assert.strictEqual(F.setPlistMin(a, '15.0'), '15.0'); assert.strictEqual((fs.readFileSync(a, 'utf8').match(/LSMinimumSystemVersion/g) || []).length, 1);
  const b = put('pl/b.plist', plistXml(null)); assert.strictEqual(F.setPlistMin(b, '15.0'), '15.0'); assert.match(fs.readFileSync(b, 'utf8'), /<key>CFBundleName<\/key>/);
  if (spawnSync('plutil', ['-lint', b]).status != null) assert.strictEqual(spawnSync('plutil', ['-lint', b]).status, 0, 'plutil 認得');
  assert.throws(() => F.setPlistMin(put('pl/c.plist', Buffer.from('bplist00....')), '15.0'), /XML/);
});
async function afterPackOn(name, files, env) {
  const out = path.join(tmp, name); for (const [rel, buf] of files) put(name + '/Atro.app/' + rel, buf);
  put(name + '/Atro.app/Contents/Info.plist', plistXml('13.0'));
  const old = process.env.ATRO_SKIP_FLOOR_GATE; if (env) process.env.ATRO_SKIP_FLOOR_GATE = env; else delete process.env.ATRO_SKIP_FLOOR_GATE;
  const log = console.log, err = console.error, warn = console.warn; console.log = console.error = console.warn = () => {};
  try { await AP.default({ electronPlatformName: 'darwin', appOutDir: out }); return { ok: true, plist: F.plistMin(path.join(out, 'Atro.app/Contents/Info.plist')) }; }
  catch (e) { return { ok: false, e: String(e.message), plist: F.plistMin(path.join(out, 'Atro.app/Contents/Info.plist')) }; }
  finally { console.log = log; console.error = err; console.warn = warn; if (old == null) delete process.env.ATRO_SKIP_FLOOR_GATE; else process.env.ATRO_SKIP_FLOOR_GATE = old; }
}
T('afterPack：寫 Info.plist＝地板；全部 ≤ 地板＝通過', async () => {
  const r = await afterPackOn('ap1', [['Contents/MacOS/Atro', thin('13.0')], ['Contents/Resources/bundle/bin/ffmpeg', thin('15.0')]]);
  assert.ok(r.ok, r.e); assert.strictEqual(r.plist, '15.0');
});
T('afterPack：有 26 的檔＝丟錯中止（訊息列檔名）；ATRO_SKIP_FLOOR_GATE=1 只警告', async () => {
  const files = [['Contents/MacOS/Atro', thin('13.0')], ['Contents/Resources/bundle/lib/libavcodec.63.dylib', thin('26.0')]];
  let r = await afterPackOn('ap2', files); assert.ok(!r.ok); assert.match(r.e, /地板閘門失敗：1 個/); assert.strictEqual(r.plist, '15.0', '先寫 plist 再擋');
  r = await afterPackOn('ap3', files, '1'); assert.ok(r.ok);
});
T('afterPack：Windows 不做事', async () => { await AP.default({ electronPlatformName: 'win32', appOutDir: '/nonexistent' }); });

/* ---- 安裝精靈 ---- */
const LOC = require('../locales/i18n.js').create({ 'zh-TW': JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'locales', 'zh-TW.json'), 'utf8')) });
S.setLocale(LOC);
T('macosInfo：版本比較、EDITDESK_FAKE_MACOS 模擬、非 Mac／沒資料＝null', () => {
  assert.deepStrictEqual(S.macosInfo({ platform: 'darwin', osVersion: '26.5', macosFloor: '15.0', env: {} }), { ver: '26.5', floor: '15.0', ok: true });
  assert.deepStrictEqual(S.macosInfo({ platform: 'darwin', osVersion: '15.0', macosFloor: '15.0', env: {} }).ok, true);
  assert.deepStrictEqual(S.macosInfo({ platform: 'darwin', osVersion: '26.5', macosFloor: '15.0', env: { EDITDESK_FAKE_MACOS: '14.7.2' } }), { ver: '14.7.2', floor: '15.0', ok: false });
  assert.strictEqual(S.macosInfo({ platform: 'win32', osVersion: '10.0', macosFloor: '15.0', env: {} }), null);
  assert.strictEqual(S.macosInfo({ platform: 'darwin', osVersion: '', macosFloor: '15.0', env: {} }), null);
});
const DYLD = 'Traceback (most recent call last):\n  File "<string>", line 1, in <module>\n  File "/A/site-packages/mlx_whisper/__init__.py", line 3, in <module>\n    import mlx.core as mx\nImportError: dlopen(/A/site-packages/mlx/core.cpython-312-darwin.so, 0x0002): Library not loaded: @rpath/libmlx.dylib\n  Referenced from: <X> /A/site-packages/mlx/core.cpython-312-darwin.so\n  Reason: tried: \'/A/site-packages/mlx/lib/libmlx.dylib\' (built for macOS 26.2 which is newer than running OS)';
T('loadWhy：dyld「built for macOS 26.2」＝系統太舊；缺模組；少 dylib；其他＝最後一行', () => {
  let w = S.loadWhy(DYLD); assert.strictEqual(w.why, 'os'); assert.match(w.note, /系統太舊.*macOS 26\.2 以上/); assert.match(w.hint, /newer than running OS/);
  w = S.loadWhy("Traceback...\nModuleNotFoundError: No module named 'mlx.core'"); assert.strictEqual(w.why, 'module'); assert.match(w.note, /mlx/);
  w = S.loadWhy('dyld[123]: Library not loaded: @executable_path/../lib/libavcodec.63.dylib\n  Referenced from: /x/ffmpeg\n  Reason: no such file'); assert.strictEqual(w.why, 'lib'); assert.match(w.note, /libavcodec\.63\.dylib/);
  w = S.loadWhy('Traceback (most recent call last):\n  File "x", line 1\nRuntimeError: [metal::Device] Unable to load kernel'); assert.strictEqual(w.why, 'other'); assert.match(w.note, /RuntimeError: \[metal::Device\]/);
  assert.strictEqual(S.loadWhy(''), null);
});
function ctx(over) {
  const runs = over.runs || {};
  return Object.assign({ platform: 'darwin', osVersion: '26.5', macosFloor: '15.0', env: {}, appDir: '/A', zone: '/Z', homedir: '/Users/a', bundle: '/App/Resources/bundle',
    tools: { python: '/App/Resources/bundle/python/bin/python3', ffmpeg: '/App/Resources/bundle/bin/ffmpeg', ffprobe: '/App/Resources/bundle/bin/ffprobe', whisper: {}, vlm: {} },
    exists: f => /bundle/.test(f), which: () => '', libmpv: () => '/App/Resources/bundle/lib/libmpv.2.dylib', cli: () => ({}), haveModel: () => true,
    run: async (f, a) => { const k = Object.keys(runs).find(x => (f + ' ' + a.join(' ')).includes(x)); return k ? runs[k] : { ok: true, text: f.endsWith('ffmpeg') || f.endsWith('ffprobe') ? 'ffmpeg version 9.0.2 Copyright' : '3.12.13' }; } }, over);
}
T('detect：回 os（低於地板 ok:false）；mlx 載入失敗＝語音辨識列講真正原因＋「?」原文，不給〔安裝〕的依據 why＝os', async () => {
  const d = await S.detect(ctx({ env: { EDITDESK_FAKE_MACOS: '14.6' }, runs: { mlx_whisper: { ok: false, text: DYLD } } }));
  assert.deepStrictEqual(d.os, { ver: '14.6', floor: '15.0', ok: false });
  const w = d.items.find(i => i.key === 'whisper'); assert.strictEqual(w.state, 'missing'); assert.strictEqual(w.why, 'os'); assert.match(w.note, /系統太舊/); assert.doesNotMatch(w.note, /缺 mlx-whisper/); assert.match(w.hint, /built for macOS 26\.2/);
});
T('detect：真的沒裝 mlx_whisper＝照舊「缺 mlx-whisper」；正常＝ok、os.ok', async () => {
  let d = await S.detect(ctx({ runs: { mlx_whisper: { ok: false, text: "ModuleNotFoundError: No module named 'mlx_whisper'" } } }));
  let w = d.items.find(i => i.key === 'whisper'); assert.strictEqual(w.note, '缺 mlx-whisper'); assert.ok(!w.why); assert.ok(d.os.ok);
  d = await S.detect(ctx({ runs: { mlx_whisper: { ok: true, text: 'mlx-whisper 0.4.3' } } })); w = d.items.find(i => i.key === 'whisper'); assert.strictEqual(w.state, 'ok');
});
T('detect：ffmpeg 在但跑不起來＝講原因；找不到＝照舊', async () => {
  let d = await S.detect(ctx({ runs: { '-version': { ok: false, text: "dyld[9]: Library not loaded: @executable_path/../lib/libavcodec.63.dylib\n  Reason: tried: '/x' (built for macOS 26.0 which is newer than running OS)" } } }));
  let f = d.items.find(i => i.key === 'ffmpeg'); assert.strictEqual(f.why, 'os'); assert.match(f.note, /macOS 26 以上/);
  d = await S.detect(ctx({ runs: { '-version': { ok: false, text: 'Error: spawn /x/ffmpeg ENOENT' } } })); f = d.items.find(i => i.key === 'ffmpeg'); assert.strictEqual(f.note, '找不到 ffmpeg'); assert.ok(!f.why);
});
T('detect：Python 環境缺 numpy＝照舊說法；其他載入錯誤＝原因', async () => {
  let d = await S.detect(ctx({ runs: { 'import sys,numpy': { ok: false, text: "ModuleNotFoundError: No module named 'numpy'" } } }));
  assert.strictEqual(d.items.find(i => i.key === 'venv').note, '環境在，但缺套件（numpy、Pillow）');
  d = await S.detect(ctx({ runs: { 'import sys,numpy': { ok: false, text: DYLD } } })); assert.strictEqual(d.items.find(i => i.key === 'venv').why, 'os');
});
T('setup.html：有系統太舊那一行、「?」說明、〔軟體更新〕；語言檔鍵都在', () => {
  const h = fs.readFileSync(path.join(__dirname, '..', 'desktop', 'setup.html'), 'utf8');
  for (const k of ['id="osold"', "LC.t('setup.os.old'", "LC.t('setup.os.tip'", "'os_update_open'", "i.why === 'os'", "setup.why.paren"]) assert.ok(h.includes(k), k);
  assert.match(LOC.t('setup.os.old').split('{ver}').join('14.6').split('{floor}').join('15'), /這台 Mac 是 macOS 14\.6，Atro 需要 15 以上，請到系統設定 → 一般 → 軟體更新/);
  const m = fs.readFileSync(path.join(__dirname, '..', 'desktop', 'main.js'), 'utf8'); assert.ok(m.includes("cmd === 'os_update_open'") && m.includes('macosFloor: MACOS_FLOOR'));
  const y = fs.readFileSync(path.join(__dirname, '..', 'desktop', 'electron-builder.yml'), 'utf8'); assert.ok(/^afterPack: scripts\/after_pack\.js/m.test(y)); assert.ok(!/^\s*LSMinimumSystemVersion:/m.test(y), 'yml 不再寫死地板');
});

(async () => {
  let pass = 0, fail = 0;
  for (const [n, f] of tests) { try { await f(); pass++; } catch (e) { fail++; console.log('✗ ' + n + '\n   ' + (e && e.message)); } }
  fs.rmSync(tmp, { recursive: true, force: true });
  console.log((fail ? '✗' : '✓') + ' test_macos_floor：' + pass + '/' + tests.length + ' 通過');
  process.exit(fail ? 1 : 0);
})();
