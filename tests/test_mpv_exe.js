/* test_mpv_exe.js —— 0.7.0-81：Windows 備援播放器 mpv.exe 改跟 mon_vsync 的 DLL 放一起（同一次自編，不含 libdvdcss）。
   抽 main.js 的 mpvExe 跑假檔案系統；再對打包設定（不再帶舊的 mpv\mpv.exe、ffmpeg 用 essentials、閘門會擋 dvdcss）。用法：node tests/test_mpv_exe.js */
const assert = require('assert'), fs = require('fs'), path = require('path').win32, P = require('path');
const rd = f => fs.readFileSync(P.join(__dirname, '..', f), 'utf8'), src = rd('desktop/main.js');
const i = src.indexOf('function mpvExe()'), j = src.indexOf('\n}\n', i) + 2;
const RES = 'C:\\Atro\\resources', ZONE = 'D:\\zone';
const run = (have, o) => new Function('MAC', 'home', 'TOOLS', 'path', 'process', 'ZONE', 'fs', src.slice(i, j) + '\nreturn mpvExe();')(!!(o && o.mac), x => x || '', { mpv: '' }, path, { resourcesPath: o && 'res' in o ? o.res : RES }, ZONE, { existsSync: f => have.includes(f) });
let bad = 0; const T = (n, f) => { try { f(); console.log('ok  ', n); } catch (e) { bad++; console.log('FAIL', n, e.message); } };
const NEW = RES + '\\mon_vsync\\mpv.exe', OLD = RES + '\\mpv\\mpv.exe', DEV = ZONE + '\\runtime\\mon_vsync\\mpv.exe', DEVOLD = ZONE + '\\runtime\\mpv\\mpv.exe';
T('安裝版：用 mon_vsync 裡的 mpv.exe', () => assert.strictEqual(run([NEW]), NEW));
T('安裝版：新舊都在（舊版殘留）也用新的，不會跑到含 dvdcss 的舊檔', () => assert.strictEqual(run([OLD, NEW, DEVOLD]), NEW));
T('開發環境：沒有安裝檔時用工作區 runtime，新的優先', () => { assert.strictEqual(run([DEV, DEVOLD], { res: '' }), DEV); assert.strictEqual(run([DEVOLD], { res: '' }), DEVOLD); });
T('都沒有＝空字串', () => assert.strictEqual(run([]), ''));
T('Mac 不受影響：不會去找 mpv.exe', () => assert.strictEqual(run([NEW, OLD, DEV], { mac: true }), ''));
T('打包設定：不再帶 runtime/mpv，mon_vsync 整夾帶（mpv.exe 在裡面）', () => { const y = rd('desktop/electron-builder.yml'); assert(!/^\s*- \{ from: \.\.\/runtime\/mpv,/m.test(y)); assert(/^\s*- \{ from: \.\.\/runtime\/mon_vsync, to: mon_vsync \}.*Windows/m.test(y)); });
T('ffmpeg：官方 9.1 essentials，釘 sha256', () => { const f = JSON.parse(rd('desktop/build/bundle_win.json')).ffmpeg; assert.strictEqual(f.asset, 'ffmpeg-9.1-essentials_build.zip'); assert(f.url.endsWith('/9.1/' + f.asset)); assert.strictEqual(f.sha256, 'b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd'); });
if (fs.existsSync(P.join(__dirname, '..', 'tools', 'release', 'pubpack_win.ps1'))) T('打包腳本與閘門：材料要有 mon_vsync\\mpv.exe，成品有 dvdcss／dvdread 就擋', () => { const p = rd('tools/release/pubpack_win.ps1'), k = rd('tools/release/k2_check_win.py'); assert(!/foreach \(\$d in [^)]*'mpv'/.test(p)); assert(p.includes("mon_vsync\\mpv.exe")); assert(/dvdcss/.test(k) && /dvdread/.test(k)); });
if (fs.existsSync(P.join(__dirname, '..', 'tools', 'public_export', 'names.json'))) {   // 實跑閘門（公開樹沒有 names.json，跑不起來＝略過）
  const os = require('os'), cp = require('child_process'), NEED = ['mon_vsync/mpvhost.exe', 'mon_vsync/libmpv-2.dll', 'mon_vsync/mpv.exe', 'bundle/bin/ffmpeg.exe', 'bundle/bin/ffprobe.exe'];
  const gate = (skip, extra) => { const d = fs.mkdtempSync(P.join(os.tmpdir(), 'k2win_')); try {
    const w = (f, t) => { const q = P.join(d, 'resources', f); fs.mkdirSync(P.dirname(q), { recursive: true }); fs.writeFileSync(q, t); };
    for (const f of NEED) if (f !== skip) w(f, 'MZ -Ddvdnav=disabled -Ddvda=disabled'); for (const f in extra || {}) w(f, extra[f]);
    const r = cp.spawnSync(process.env.PY || (process.platform === 'win32' ? 'python' : 'python3'), ['-X', 'utf8', P.join(__dirname, '..', 'tools', 'release', 'k2_check_win.py'), d], { encoding: 'utf8' }); assert(/結果：通過/.test(r.stdout), r.stdout + r.stderr); return { bad: r.stdout.split('\n').filter(l => l.includes('✗')).join('\n'), rc: r.status };
  } finally { fs.rmSync(d, { recursive: true, force: true }); } };
  const W = f => 'resources\\' + f.replace(/\//g, '\\');
  T('閘門實跑：五個檔都在、只有 -Ddvdnav=disabled 字串＝不誤擋', () => { const r = gate(); assert(!/libdvd/.test(r.bad), r.bad); for (const f of NEED) assert(!r.bad.includes(W(f)), r.bad); });
  for (const s of ['libdvdnav', 'libdvdread', 'libdvdcss']) T('閘門實跑：改了檔名、內容有 ' + s + '＝擋', () => { const r = gate('', { 'x/foo.dll': 'MZ..' + s + '..' }); assert(r.rc === 1 && /libdvd.*foo\.dll/.test(r.bad), r.bad); });
  for (const f of NEED) T('閘門實跑：缺 ' + f + '＝擋', () => { const r = gate(f); assert(r.rc === 1 && r.bad.includes('缺 ' + W(f)), r.bad); });
}
T('備料腳本：最後的必要檔清單不再要 mpv\\mpv.exe', () => { const l = rd('desktop/scripts/build_bundle_win.ps1').split('\n').find(x => x.startsWith('$need = ')); assert(l && !l.includes("'mpv\\mpv.exe'") && l.includes("'bundle\\bin\\ffmpeg.exe'")); });
console.log(bad ? '失敗 ' + bad : '全過'); process.exit(bad ? 1 : 0);
