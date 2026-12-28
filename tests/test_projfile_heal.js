/* 專案檔完整性與當機復原，App 端（-77 打包前再檢查，2026-12-23；清單見 knowledge/檢查_projfile_2026-12-23.md）：node tests/test_projfile_heal.js
   desktop/autosave.js 的原子寫入（暫存檔名不相撞、檔被鎖住多等一下、失敗不留暫存檔）、BOM／UTF-16、開專案時壞檔自救（heal）、
   重開機前留下的分析行程紀錄（staleRun）、開專案補一份自動存檔（openSnapshot）；main.js 的設定檔保護（loadSettings）、開啟失敗訊息、直接覆寫改原子寫；回報遮罩（網路磁碟路徑）。
   Python 端同一套規則的測試在 tests/test_projfile_guard.py。每一項在修改前的程式上都會失敗。 */
const assert = require('assert'), fs = require('fs'), os = require('os'), path = require('path'), cp = require('child_process');
const ROOT = path.join(__dirname, '..'), AS = require('../desktop/autosave.js'), AR = require('../desktop/autoreport.js');
const MAIN = fs.readFileSync(path.join(ROOT, 'desktop', 'main.js'), 'utf8');
const TMP = fs.mkdtempSync(path.join(os.tmpdir(), 'pfh_')); let seq = 0;
const W = n => process.stdout.write('ok  ' + n + '\n'), FAILS = [];
const T = fn => {   // 每段各自跑：一段失敗不擋後面（在修改前的程式上可以看到每一段都失敗）；段名＝最後 return 的字串
  try { W(fn()); } catch (e) { const n = (/return '([^']+)';\s*\}$/.exec(String(fn)) || [])[1] || '?'; FAILS.push(n); process.stdout.write('FAIL ' + n + '\n     ' + String((e && e.message) || e).split('\n').slice(0, 6).join(' ¦ ').slice(0, 400) + '\n'); }
};
const END = () => { fs.rmSync(TMP, { recursive: true, force: true }); if (FAILS.length) { console.log('FAILED test_projfile_heal：' + FAILS.length + ' 段'); process.exitCode = 1; } else console.log('PASS test_projfile_heal'); };
const put = (f, d) => { fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, d); };
const rd = f => fs.readFileSync(f, 'utf8'), ls = d => { try { return fs.readdirSync(d).sort(); } catch (e) { return []; } };
const PJ = { name: '測試專案', mode: '訪談長片', podcast: { speakers: [{ name: '甲' }] } };
function proj(extra) {   // 最小的專案資料夾
  const p = path.join(TMP, 'p' + (++seq)); put(path.join(p, 'project.json'), JSON.stringify(PJ, null, 1)); put(path.join(p, 'logic.json'), JSON.stringify({ params: { 'a.b': 1 }, modules: {} }));
  for (const [r, d] of Object.entries(extra || {})) put(path.join(p, r), d); return p;
}
const snap = (p, stamp, rel, d) => put(path.join(p, '.autosave', stamp, rel), d);
const broken = (p, rel) => ls(path.dirname(path.join(p, rel))).filter(n => n.startsWith(path.basename(rel) + '.broken_'));
const fnSrc = name => { const m = new RegExp('^(?:async )?function ' + name + '\\([^)]*\\) \\{[\\s\\S]*?^\\}', 'm').exec(MAIN); assert.ok(m, 'main.js 找不到 function ' + name); return m[0]; };

/* ---- BOM／UTF-16：記事本、PowerShell 5.1（App 內的 AI 用它改檔）存出來的檔 ---- */
  T(() => {
    const p = proj(), f = path.join(p, 'project.json'), t = JSON.stringify(PJ);
    put(f, Buffer.concat([Buffer.from([0xEF, 0xBB, 0xBF]), Buffer.from(t)])); assert.deepStrictEqual(AS.readJson(f), PJ);
    put(f, Buffer.concat([Buffer.from([0xFF, 0xFE]), Buffer.from(t, 'utf16le')])); assert.deepStrictEqual(AS.readJson(f), PJ);
    const be = Buffer.from(t, 'utf16le'); be.swap16(); put(f, Buffer.concat([Buffer.from([0xFE, 0xFF]), be])); assert.deepStrictEqual(AS.readJson(f), PJ);
    assert.strictEqual(AS.probe(f).state, 'ok'); assert.deepStrictEqual(AS.heal(p).restored, [], '帶 BOM／UTF-16 的好檔不能被當成壞檔');
    const mainRead = new Function('fs', 'Buffer', (/^function readJson\(f\) .*$/m.exec(MAIN) || [''])[0] + '\nreturn readJson;')(fs, Buffer);   // main.js 自己的 readJson（抽出來單獨跑）
    for (const [n, b] of [['UTF-8 BOM', Buffer.concat([Buffer.from([0xEF, 0xBB, 0xBF]), Buffer.from(t)])], ['UTF-16LE', Buffer.concat([Buffer.from([0xFF, 0xFE]), Buffer.from(t, 'utf16le')])], ['UTF-16BE', Buffer.concat([Buffer.from([0xFE, 0xFF]), be])], ['一般', Buffer.from(t)]]) { put(f, b); assert.deepStrictEqual(mainRead(f), PJ, 'main.js 的 readJson 要認 ' + n); }
    return 'BOM／UTF-16LE／UTF-16BE 的 json 都讀得懂，不會被當成壞檔';
  });

/* ---- 原子寫入：兩個行程同時寫同一個檔（子行程真的同時寫，所以這段是非同步的；跑完才接其餘各段） ---- */
(async () => {
  const NAME = '兩個行程同時 writeAtomic 同一個檔：都成功、讀的人讀不到半個檔、不留暫存檔';
  try {
    const p = proj(), f = path.join(p, 'run_state.json'), src = path.join(TMP, 'w.js');
    put(src, "const AS=require(process.argv[2]);for(let i=0;i<300;i++)AS.writeAtomic(process.argv[3],JSON.stringify({who:process.argv[4],i,pad:'x'.repeat(4000)}));");
    const kids = ['A', 'B'].map(t => cp.spawn(process.execPath, [src, path.join(ROOT, 'desktop', 'autosave.js'), f, t], { stdio: ['ignore', 'ignore', 'pipe'], windowsHide: true }));
    let bad = 0, live = kids.length;
    const done = kids.map(k => new Promise(res => { let e = ''; k.stderr.on('data', d => e += d); k.on('close', c => { live--; res({ c, e }); }); }));
    await new Promise(res => { const tick = () => { try { JSON.parse(fs.readFileSync(f, 'utf8')); } catch (e) { if (e instanceof SyntaxError) bad++; } if (live > 0) setTimeout(tick, 1); else res(); }; tick(); });   /* 像真的讀取者一樣隔一下再讀：不停地讀在 Windows 上等於一直握著檔，換檔永遠被擋 */
    const rs = await Promise.all(done);
    assert.deepStrictEqual(rs.map(r => r.c), [0, 0], '兩個行程都要寫成功（以前共用 <檔>.tmp，後換檔的那個 ENOENT）：' + rs.map(r => r.e).join('').split('\n').filter(l => /Error/.test(l)).slice(-1)[0]);
    assert.strictEqual(bad, 0, '讀的人不能讀到半個檔'); assert.deepStrictEqual(ls(p).filter(n => /\.tmp$/.test(n)), []);
    W(NAME);
  } catch (e) { FAILS.push(NAME); process.stdout.write('FAIL ' + NAME + '\n     ' + String((e && e.message) || e).split('\n')[0].slice(0, 260) + '\n'); }
  rest(); END();
})();

function rest() {
  /* ---- 檔被鎖住（防毒、雲端同步、別的程式開著）：多等一下；真的不行＝原檔不動、不留暫存檔 ---- */
  T(() => {
    const p = proj(), f = path.join(p, 'talk', 'x.json'); AS.writeAtomic(f, '{"v":1}'); const real = fs.renameSync; let n = 0, t0 = Date.now();
    fs.renameSync = (a, b) => { if (++n <= 8) { const e = new Error('EPERM: operation not permitted, rename'); e.code = 'EPERM'; throw e; } return real(a, b); };
    try { AS.writeAtomic(f, '{"v":2}'); } finally { fs.renameSync = real; }
    assert.strictEqual(rd(f), '{"v":2}', '鎖 8 次之後放開：要寫得進去（以前試 3 次、0.36 秒就放棄）'); assert.ok(Date.now() - t0 >= 500, '中間要真的等');
    fs.renameSync = () => { const e = new Error('EBUSY'); e.code = 'EBUSY'; throw e; };
    try { assert.throws(() => AS.writeAtomic(f, '{"v":3}'), /EBUSY/); } finally { fs.renameSync = real; }
    assert.strictEqual(rd(f), '{"v":2}'); assert.deepStrictEqual(ls(path.dirname(f)), ['x.json'], '失敗不留暫存檔');
    const realW = fs.writeFileSync; fs.writeFileSync = (fd, d) => { if (typeof fd === 'number') { const e = new Error('ENOSPC: no space left on device, write'); e.code = 'ENOSPC'; throw e; } return realW(fd, d); };
    try { assert.throws(() => AS.writeAtomic(f, '{"v":4}'), /ENOSPC/); } finally { fs.writeFileSync = realW; }
    assert.strictEqual(rd(f), '{"v":2}'); assert.deepStrictEqual(ls(path.dirname(f)), ['x.json'], '磁碟滿：原檔不動、不留半個暫存檔');
    return '檔被鎖住重試夠久；一直鎖住／磁碟滿＝原檔不動、不留暫存檔';
  });

  /* ---- 開專案清暫存檔：只清舊的（一分鐘內的可能有人正在寫） ---- */
  T(() => {
    const p = proj(), old = Date.now() / 1000 - 300, names = ['project.json.tmp', 'project.json.123.4.tmp', 'run_state.json.555.777.json.tmp', 'talk/manual_cuts.json.9.1.tmp'];
    for (const n of names) put(path.join(p, n), '{');
    const fresh = ['logic.json.tmp', 'logic.json.88.1.tmp', 'run_state.json.42.43.json.tmp']; for (const n of fresh) put(path.join(p, n), '{');
    for (const n of names) fs.utimesSync(path.join(p, n), old, old);
    assert.strictEqual(AS.check(p), true); for (const n of names) assert.ok(!fs.existsSync(path.join(p, n)), '舊的暫存檔要清掉：' + n);
    for (const n of fresh) assert.ok(fs.existsSync(path.join(p, n)), '剛寫的暫存檔不能刪（可能是還在跑的分析步驟正在寫）：' + n);
    const q = proj(); put(path.join(q, 'run_state.json.42.43.json.tmp'), '{'); assert.strictEqual(AS.check(q), false, '只有剛寫的暫存檔＝不算「上次沒存完」');
    return '開專案只清一分鐘以前的暫存檔（新舊三種檔名都認得）';
  });

  /* ---- 壞檔自救 ---- */
  T(() => {
    const p = proj({ 'run_state.json': JSON.stringify({ mode: 'talk', steps: { sync: { state: 'done' } } }) }), lj = path.join(p, 'logic.json');
    snap(p, '20261201_101010', 'logic.json', JSON.stringify({ params: { 'a.b': 1 } })); snap(p, '20261202_101010_m', 'logic.json', JSON.stringify({ params: { 'a.b': 2 } }));
    snap(p, '20261203_101010', 'logic.json', '{"params": {"a.b": 3'); snap(p, '20261204_101010', 'project.json', '{}'); put(lj, '{"params": {"a.b": 9');
    const R = AS.heal(p);
    assert.deepStrictEqual(R.restored, [{ rel: 'logic.json', label: '2026-12-02 10:10' }], JSON.stringify(R)); assert.deepStrictEqual(JSON.parse(rd(lj)).params, { 'a.b': 2 }, '換回最新一份讀得懂的');
    assert.strictEqual(broken(p, 'logic.json').length, 1); assert.strictEqual(rd(path.join(p, broken(p, 'logic.json')[0])), '{"params": {"a.b": 9', '壞檔另存、內容不變');
    assert.ok(R.resetRun && !fs.existsSync(path.join(p, 'run_state.json')) && broken(p, 'run_state.json').length === 1, '設定換過＝分析進度移開、重新跑');
    const R2 = AS.heal(p); assert.ok(!R2.restored.length && !R2.lost.length && !R2.fatal && !R2.resetRun, '修好後再開：什麼都不動'); assert.strictEqual(broken(p, 'logic.json').length, 1);
    return 'logic.json 壞了：換回最新一份讀得懂的自動存檔、壞檔另存、分析進度重來';
  });
  T(() => {
    const p = proj({ 'run_state.json': '{"mode": "talk", "steps": {}}' }), f = path.join(p, 'project.json'), bak = f + '.bak';
    snap(p, '20261201_101010', 'project.json', JSON.stringify(Object.assign({}, PJ, { name: '自動存檔' }))); put(bak, JSON.stringify(Object.assign({}, PJ, { name: '重新連結前的備份' })));
    const t = new Date(2026, 11, 5, 9, 0, 0).getTime() / 1000; fs.utimesSync(bak, t, t); put(f + '.bak_out90_20261101000000', '{"name": "壞的'); put(f, rd(f).slice(0, 20));
    const R = AS.heal(p); assert.deepStrictEqual(R.restored, [{ rel: 'project.json', label: '2026-12-05 09:00' }]); assert.strictEqual(JSON.parse(rd(f)).name, '重新連結前的備份', '自動存檔與 project.json.bak* 裡挑最新的');
    assert.ok(!R.fatal && R.resetRun && R.kept.length === 1);
    return 'project.json 壞了：自動存檔與 project.json.bak* 裡挑最新一份讀得懂的換回';
  });
  T(() => {
    for (const [name, data] of [['空檔', ''], ['寫到一半', '{"name": "x", "podc'], ['全是 0', Buffer.alloc(64)], ['是清單', '[]'], ['是 null', 'null']]) {
      const p = proj(), f = path.join(p, 'project.json'); put(f, data); const before = fs.readFileSync(f), R = AS.heal(p);
      assert.strictEqual(R.fatal, 'project.json', name); assert.ok(fs.readFileSync(f).equals(before), name + '：沒有備份可換＝原檔留在原位不動'); assert.deepStrictEqual(broken(p, 'project.json'), [], name + '：不另存（每次開都會走到這裡）');
    }
    return 'project.json 壞了又沒有備份：回報 fatal、原檔不動（空檔／寫到一半／全 0／清單／null）';
  });
  T(() => {
    const p = proj({ 'run_state.json': '{"mode": "talk", "steps": {"sy', 'talk/transcript_甲.json': '[{"s": 0, "e"', 'talk/transcript_mix.json': '[{"s":0,"e":1,"t":"好"}]', 'talk/manual_cuts.json': '' });
    const R = AS.heal(p);
    assert.deepStrictEqual(R.lost.sort(), ['run_state.json', 'talk/manual_cuts.json', 'talk/transcript_甲.json'].sort(), JSON.stringify(R)); assert.ok(R.resetRun && !R.fatal && !R.restored.length);
    assert.ok(!fs.existsSync(path.join(p, 'run_state.json')) && !fs.existsSync(path.join(p, 'talk', 'transcript_甲.json')) && !fs.existsSync(path.join(p, 'talk', 'manual_cuts.json')));
    assert.strictEqual(broken(p, 'talk/transcript_甲.json').length, 1); assert.strictEqual(broken(p, 'talk/manual_cuts.json').length, 0, '空檔沒東西可留'); assert.ok(fs.existsSync(path.join(p, 'talk', 'transcript_mix.json')), '好的檔不動');
    return '沒有備份的壞檔（進度紀錄、講話者逐字稿、空的手動剪清單）：移開當成沒有、有內容的留一份';
  });
  T(() => {
    const p = proj(), lj = path.join(p, 'logic.json'), good = JSON.stringify({ params: { 'new': 1 } }); snap(p, '20261201_101010', 'logic.json', JSON.stringify({ params: { old: 1 } })); put(lj, good.slice(0, 12));
    cp.spawn(process.execPath, ['-e', 'setTimeout(()=>require("fs").writeFileSync(process.argv[1],process.argv[2]),80)', lj, good], { stdio: 'ignore', detached: true, windowsHide: true }).unref();
    const R = AS.heal(p); assert.deepStrictEqual(R.restored, [], '別的程式正寫到一半：等一下再讀就好，不能把它換成舊備份'); assert.strictEqual(rd(lj), good); assert.deepStrictEqual(broken(p, 'logic.json'), []);
    return '別的程式正寫到一半的檔：等一下就好了，不動它';
  });

  T(() => {
    /* 專案資料夾寫不進去（唯讀的外接碟／網路磁碟、磁碟滿、檔被別的程式鎖住）：什麼都不刪、不留暫存檔或壞檔複本，照實回報「寫不進去」 */
    const all = d => { const o = {}; const walk = (x, r) => { for (const n of fs.readdirSync(x)) { const f = path.join(x, n), k = r ? r + '/' + n : n; if (fs.statSync(f).isDirectory()) walk(f, k); else o[k] = fs.readFileSync(f).toString('hex'); } }; walk(d, ''); return o; };
    const locked = fn => { const rr = fs.renameSync, ru = fs.unlinkSync, deny = () => { const e = new Error('EACCES: permission denied'); e.code = 'EACCES'; throw e; };
      fs.renameSync = deny; fs.unlinkSync = f => (/\.tmp$|\.broken_/.test(String(f)) ? ru(f) : deny());   /* 換不進去、移不開、刪不掉；自己做的暫存檔與複本收得掉 */
      try { return fn(); } finally { fs.renameSync = rr; fs.unlinkSync = ru; } };
    const p = proj({ 'run_state.json': '{"mode": "talk", "steps": {"sync": {"state": "done"}}}', 'talk/transcript_甲.json': '[{"s": 0, "e"', 'talk/manual_cuts.json': '' });
    snap(p, '20261201_101010', 'logic.json', JSON.stringify({ params: { 'a.b': 2 } })); snap(p, '20261201_101010', 'project.json', JSON.stringify(PJ)); put(path.join(p, 'logic.json'), '{"params": {"a.b": 9');
    const before = all(p), R = locked(() => AS.heal(p));
    assert.deepStrictEqual(R.blocked.sort(), ['logic.json', 'talk/manual_cuts.json', 'talk/transcript_甲.json'].sort(), JSON.stringify(R));
    assert.ok(!R.restored.length && !R.lost.length && !R.kept.length && !R.resetRun && !R.fatal, '沒做成的事不能回報成做了：' + JSON.stringify(R)); assert.deepStrictEqual(all(p), before, '資料夾裡什麼都沒變（壞檔留在原位、沒有暫存檔、沒有壞檔複本、分析進度還在）');
    put(path.join(p, 'project.json'), '{"name": "x", "mo'); const b2 = all(p), R2 = locked(() => AS.heal(p));
    assert.strictEqual(R2.fatal, 'project.json'); assert.ok(R2.blocked.includes('project.json'), '備份在、只是寫不回去：要分得出來（跟「沒有備份」是兩種說法）'); assert.deepStrictEqual(all(p), b2);
    assert.ok(/hl\.blocked\.includes\(hl\.fatal\) \? 'main\.x\.heal\.fatalBlocked' : 'main\.x\.heal\.fatal'/.test(fnSrc('openProjectRun')) && /R\.blocked\.length\) parts\.push\(LOCUI\.t\('main\.x\.heal\.blocked'/.test(fnSrc('projHeal')));
    const R3 = AS.heal(p);   /* 之後寫得進去了：照常修好 */
    assert.deepStrictEqual(R3.restored.map(x => x.rel).sort(), ['logic.json', 'project.json']); assert.deepStrictEqual(R3.lost.sort(), ['talk/manual_cuts.json', 'talk/transcript_甲.json']); assert.ok(!R3.blocked.length && !R3.fatal && R3.resetRun);
    if (process.platform !== 'win32' && process.getuid() !== 0) {   /* 真的唯讀的資料夾（Windows 的資料夾唯讀屬性不擋寫入，略過） */
      const q = proj(); snap(q, '20261201_101010', 'logic.json', JSON.stringify({ params: {} })); put(path.join(q, 'logic.json'), '{"par'); const b4 = all(q);
      const dirs = [q]; for (let i = 0; i < dirs.length; i++) for (const n of fs.readdirSync(dirs[i])) { const f = path.join(dirs[i], n); if (fs.statSync(f).isDirectory()) dirs.push(f); }
      const mode = m => dirs.forEach(d => fs.chmodSync(d, m)); mode(0o555);
      let R4; try { R4 = AS.heal(q); assert.strictEqual(AS.staleRun(q), false); assert.strictEqual(AS.openSnapshot(q), null); assert.strictEqual(AS.check(q), false); } finally { mode(0o755); }
      assert.deepStrictEqual(R4.blocked, ['logic.json']); assert.ok(!R4.lost.length && !R4.restored.length && !R4.resetRun); assert.deepStrictEqual(all(q), b4);
    }
    return '專案資料夾寫不進去（唯讀、磁碟滿、被鎖住）：什麼都不刪、不留半套，回報「寫不進去」而不是「沒有備份」';
  });

  /* ---- 斷電／強制重開機後留下的行程編號 ---- */
  T(() => {
    const now = Date.now(), boot = now - 3600e3, fmt = t => { const d = new Date(t), z = n => String(n).padStart(2, '0'); return d.getFullYear() + '-' + z(d.getMonth() + 1) + '-' + z(d.getDate()) + ' ' + z(d.getHours()) + ':' + z(d.getMinutes()) + ':' + z(d.getSeconds()); };
    const mk = (lockT, stepT) => proj({ 'run.lock': JSON.stringify({ pid: process.pid, started: fmt(lockT) }), 'run_state.json': JSON.stringify({ mode: 'talk', pid: process.pid, vlm: { pid: process.pid }, steps: { setup: { state: 'done', pid: 1 }, sync: { state: 'running', pid: process.pid, started: fmt(stepT), started_at: stepT / 1000 } } }) });
    const a = mk(boot - 7200e3, boot - 7000e3); assert.strictEqual(AS.staleRun(a, boot), true);
    const rs = JSON.parse(rd(path.join(a, 'run_state.json'))); assert.ok(!fs.existsSync(path.join(a, 'run.lock')), '開機前留下的 run.lock 要刪'); assert.ok(!rs.pid && !rs.vlm && !rs.steps.sync.pid && rs.steps.sync.state === 'running', '行程編號拿掉（狀態留給原本的中斷偵測去標）：' + JSON.stringify(rs));
    const b = mk(now - 2000, now - 1000); assert.strictEqual(AS.staleRun(b, boot), false);   /* 這次開機之後、而且是在這個行程啟動之後記的＝真的可能還在跑 */ assert.ok(fs.existsSync(path.join(b, 'run.lock')) && JSON.parse(rd(path.join(b, 'run_state.json'))).steps.sync.pid === process.pid, '這次開機之後的紀錄不能動');
    const c = proj({ 'run.lock': '{"pid": 1, "started": "?"}', 'run_state.json': '[1]' }); assert.strictEqual(AS.staleRun(c, boot), false);
    assert.ok(Math.abs(AS.bootMs() - (Date.now() - os.uptime() * 1000)) < 2000);
    assert.ok(/projHeal\(proj\)/.test(fnSrc('openProjectRun')) && /AS\.staleRun\(proj\)/.test(fnSrc('projHeal')), '開專案時要先自救＋清掉開機前的行程紀錄');
    return '重開機前留下的 run.lock／執行中步驟的行程編號：開專案時清掉；這次開機之後的不動';
  });
  T(() => {
    /* 沒有重開機，但分析被強制結束（App 當掉、工作管理員結束、登出）後紀錄留著，同一個行程編號被系統給了別的程式（Windows 很快就會）：
       這裡的「別的程式」＝剛啟動的另一個行程，紀錄的時間是 10 分鐘前。以前只看「編號還在」＝永遠顯示執行中，按停止、換專案還會去結束它 */
    const other = cp.spawn(process.execPath, ['-e', 'setTimeout(()=>{},120000)'], { stdio: 'ignore', windowsHide: true });
    try {
      const now = Date.now(), boot = now - 6 * 3600e3, z = n => String(n).padStart(2, '0'), fmt = t => { const d = new Date(t); return d.getFullYear() + '-' + z(d.getMonth() + 1) + '-' + z(d.getDate()) + ' ' + z(d.getHours()) + ':' + z(d.getMinutes()) + ':' + z(d.getSeconds()); };
      for (let i = 0; i < 40 && AS.procStarts([other.pid])[other.pid] == null; i++) cp.spawnSync(process.execPath, ['-e', 'setTimeout(()=>{},50)'], { windowsHide: true });
      const st = AS.procStarts([process.pid, other.pid, 'x', 0, 999999999]); assert.ok(Math.abs(st[other.pid] - now) < 30000 && st[process.pid] <= now && Object.keys(st).length === 2, JSON.stringify(st));
      const mk = t => proj({ 'run.lock': JSON.stringify({ pid: other.pid, started: fmt(t) }), 'run_state.json': JSON.stringify({ mode: 'talk', pid: other.pid, vlm: { pid: other.pid, run_pid: 1, at: fmt(t) }, steps: { sync: { state: 'running', pid: other.pid, started: fmt(t), started_at: t / 1000 } } }) });
      const a = mk(now - 600e3); assert.strictEqual(AS.staleRun(a, boot), true);
      const rs = JSON.parse(rd(path.join(a, 'run_state.json'))); assert.ok(!fs.existsSync(path.join(a, 'run.lock')) && !rs.pid && !rs.vlm && !rs.steps.sync.pid && rs.steps.sync.state === 'running', JSON.stringify(rs));
      const b = mk(now + 1000); assert.strictEqual(AS.staleRun(b, boot), false, '紀錄在它啟動之後＝真的還在跑，不能動'); assert.ok(fs.existsSync(path.join(b, 'run.lock')) && JSON.parse(rd(path.join(b, 'run_state.json'))).steps.sync.pid === other.pid);
      const c = proj({ 'run_state.json': JSON.stringify({ mode: 'talk', pid: other.pid, vlm: { pid: other.pid }, steps: { sync: { state: 'done' } } }) }), old = (now - 600e3) / 1000; fs.utimesSync(path.join(c, 'run_state.json'), old, old);
      assert.strictEqual(AS.staleRun(c, boot), true, '紀錄自己沒寫時間＝看檔案最後寫入的時間'); const rc = JSON.parse(rd(path.join(c, 'run_state.json'))); assert.ok(!rc.pid && !rc.vlm && rc.steps.sync.state === 'done');
    } finally { other.kill(); }
    return '沒重開機但行程編號被別的程式重用：開專案時清掉那筆紀錄；真的還在跑的不動';
  });

  /* ---- 開專案補一份自動存檔 ---- */
  T(() => {
    const p = proj({ 'talk/transcript_mix.json': '[]' }); const s1 = AS.openSnapshot(p); assert.ok(s1 && fs.existsSync(path.join(p, '.autosave', s1, 'project.json')) && fs.existsSync(path.join(p, '.autosave', s1, 'talk', 'transcript_mix.json')), '還沒有任何自動存檔＝補一份');
    assert.strictEqual(AS.openSnapshot(p), null, '內容沒變＝不再多存'); put(path.join(p, 'project.json'), JSON.stringify(Object.assign({}, PJ, { sync: 1 })));
    fs.renameSync(path.join(p, '.autosave', s1), path.join(p, '.autosave', '20261201_101010')); const s2 = AS.openSnapshot(p); assert.ok(s2 && s2 !== '20261201_101010', '分析步驟改過 project.json＝補一份');
    assert.ok(/AS\.openSnapshot\(proj\)/.test(fnSrc('healTell')));
    put(path.join(p, 'project.json'), '{"na'); const R = AS.heal(p); assert.strictEqual(R.restored.length, 1, '於是從沒手動編輯過的專案，project.json 壞了也有備份可換'); assert.strictEqual(JSON.parse(rd(path.join(p, 'project.json'))).sync, 1);
    return '開專案時狀態檔跟最新一份自動存檔不同就補一份（以前第一次手動編輯之前完全沒有備份）';
  });
  T(() => {
    const p = proj(); const s1 = AS.snapshot(p, true); put(path.join(p, 'logic.json'), '{"params": {"x": 2}}'); const r = AS.restore(p, s1); assert.ok(r.ok && r.restored === 2);
    assert.deepStrictEqual(JSON.parse(rd(path.join(p, 'logic.json'))).params, { 'a.b': 1 }); assert.deepStrictEqual(ls(p).filter(n => /\.tmp$/.test(n)), []);
    return '還原自動存檔：照常運作、不留暫存檔';
  });

  /* ---- main.js：設定檔保護 ---- */
  T(() => {
    const run = (files) => { const d = path.join(TMP, 's' + (++seq)); fs.mkdirSync(d); const SETF = path.join(d, 'settings.json'); for (const [n, v] of Object.entries(files)) put(path.join(d, n), v);
      const f = new Function('fs', 'SETF', 'require', 'var SET_HEAL = "";\n' + fnSrc('loadSettings') + '\nreturn { S: loadSettings(), heal: SET_HEAL };'); const o = f(fs, SETF, n => n === './autosave' ? AS : require(n)); o.dir = d; return o; };
    const good = JSON.stringify({ recent: ['/a', '/b'], proj_dir: '/固定位置', lang: 'ja' });
    let o = run({ 'settings.json': good }); assert.deepStrictEqual(o.S.recent, ['/a', '/b']); assert.strictEqual(o.heal, ''); assert.strictEqual(rd(path.join(o.dir, 'settings.json.bak')), good, '讀得懂＝留一份 .bak');
    o = run({ 'settings.json': good.slice(0, 20), 'settings.json.bak': good }); assert.strictEqual(o.heal, 'bak'); assert.strictEqual(o.S.proj_dir, '/固定位置', '壞了＝換回上次啟動時的設定（以前：當成沒有，接著用預設值整份蓋掉）');
    assert.strictEqual(ls(o.dir).filter(n => n.startsWith('settings.json.broken_')).length, 1, '壞檔另存'); assert.strictEqual(rd(path.join(o.dir, 'settings.json.bak')), good, '.bak 不能被壞檔蓋掉');
    o = run({ 'settings.json': '' }); assert.strictEqual(o.heal, 'reset'); assert.deepStrictEqual(o.S, {});
    o = run({}); assert.strictEqual(o.heal, ''); assert.deepStrictEqual(o.S, {});
    o = run({ 'settings.json': Buffer.concat([Buffer.from([0xEF, 0xBB, 0xBF]), Buffer.from(good)]) }); assert.strictEqual(o.S.lang, 'ja', '帶 BOM 的設定檔照讀');
    assert.ok(/\}, loadSettings\(\)\);/.test(MAIN) && /SET_HEAL === 'bak' \? 'main\.x\.heal\.setBak' : 'main\.x\.heal\.setReset'/.test(MAIN));
    return 'settings.json 壞了：換回上次啟動時留的 .bak、壞檔另存；沒有備份才回預設並提示';
  });

  /* ---- main.js：開專案失敗的訊息、專案清單、直接覆寫 ---- */
  T(() => {
    const openErrText = new Function(fnSrc('openErrText') + '\nreturn openErrText;')();
    const tb = '專案設定產生失敗 Traceback (most recent call last):\n  File "C:\\x\\core\\build_logic_page.py", line 31, in <module>\n    spec = common.load_spec(PROJ)\ncommon.BadJsonError: 檔案內容不完整或格式不對（Expecting value）：C:\\p\\project.json\n';
    assert.strictEqual(openErrText(new Error(tb)), '專案設定產生失敗\n檔案內容不完整或格式不對（Expecting value）：C:\\p\\project.json'); assert.strictEqual(openErrText(new Error('不是專案資料夾')), '不是專案資料夾');
    assert.ok(!/showErrorBox\(LOCUI\.t\('main\.dlg\.openProject'\), String\(e\.message \|\| e\)\)/.test(MAIN), '開啟失敗不再把整串追蹤丟給使用者');
    const pi = fnSrc('projItem'); assert.ok(!/const pj = readJson\(path\.join\(p, 'project\.json'\)\); if \(!pj\) return null;/.test(pi) && /if \(!pj && !fs\.existsSync\(path\.join\(p, 'project\.json'\)\)\) return null;/.test(pi), 'project.json 讀不出來的專案不能從清單消失');
    assert.ok(!/fs\.writeFileSync\(lf, JSON\.stringify\(lg/.test(MAIN), 'logic.json 不能直接覆寫'); assert.ok(/if \(lgDirty\) AS\.writeAtomic\(lf,/.test(MAIN));
    assert.ok(!/fs\.writeFileSync\(f, JSON\.stringify\(L, null, 1\)\);/.test(MAIN) && /if \(!Array\.isArray\(L0\) && fs\.existsSync\(f\)\) return \{ error: LOCUI\.t\('main\.x\.heal\.capBusy'\) \};/.test(MAIN), '字幕檔讀不出來時不能當成空清單寫回去');
    assert.ok(!/fs\.renameSync\(f \+ '\.tmp', f\)/.test(MAIN) && !/const tmp = pj \+ '\.tmp'; fs\.writeFileSync\(tmp/.test(MAIN), '自己寫的「暫存檔＋改名」（沒有重試、檔名會相撞）改用 AS.writeAtomic');
    for (const t of ['上次的專案開不起來', '上次可能沒存完']) assert.ok(!MAIN.includes("'" + t), '介面文字進語言檔：' + t);
    const L = n => JSON.parse(rd(path.join(ROOT, 'locales', n + '.json')));
    for (const lang of ['zh-TW', 'en', 'ja']) for (const k of ['main.x.heal.restored', 'main.x.heal.lost', 'main.x.heal.rerun', 'main.x.heal.kept', 'main.x.heal.sep', 'main.x.heal.fatal', 'main.x.heal.unsaved', 'main.x.heal.lastFail', 'main.x.heal.capBusy', 'main.x.heal.setBak', 'main.x.heal.setReset', 'main.x.heal.blocked', 'main.x.heal.fatalBlocked', 'tasks.names.heal']) assert.ok(L(lang)[k], lang + ' 缺 ' + k);
    assert.ok(/heal: LC\.t\('tasks\.names\.heal'\)/.test(rd(path.join(ROOT, 'desktop', 'tasks.js'))));
    return 'main.js：開啟失敗訊息去掉追蹤、壞專案留在清單、logic.json／字幕檔原子寫、文字進語言檔';
  });

  /* ---- 時間平移之前的逐字稿備份（int77c） ---- */
  T(() => {
    const good = '[{"s":0,"e":1,"t":"好"}]', bad = '[{"s": 0, "e"', at = new Date(2026, 11, 1, 12, 0, 0).getTime() / 1000, N = ['talk/transcript_甲.json', 'talk/transcript_mix.json', 'talk/transcript_edits.json'];
    const mk = sig => { const p = proj({ 'talk/asr_sig.json': JSON.stringify(sig) }); for (const r of N) { put(path.join(p, r), bad); snap(p, '20261201_101010', r, good); } return p; };
    for (const sig of [{ v: 1, hist: [{ t: at, pos: {} }] }, { v: 1, at }]) {
      const p = mk(sig), R = AS.heal(p); assert.deepStrictEqual(R.restored, []); assert.deepStrictEqual(R.lost, ['talk/transcript_edits.json'], '復原紀錄沒有人換算：移開');
      for (const r of N.slice(0, 2)) assert.strictEqual(rd(path.join(p, r)), bad, '留在原位給逐字稿步驟換算：' + r);
      for (const r of N) snap(p, '20261201_130000', r, good);
      assert.deepStrictEqual(AS.heal(p).restored.map(x => x.rel).sort(), N.slice(0, 2).sort(), '平移之後存的備份照常換回');
    }
    assert.deepStrictEqual(AS.heal(mk({ v: 1 })).restored.map(x => x.rel).sort(), N.slice().sort(), '沒有平移過：照常換回');
    return '時間平移之前的逐字稿備份不直接換回';
  });

  /* ---- 回報遮罩：網路磁碟路徑 ---- */
  T(() => {   // int77c 留下的限制（-77 g3）：備份存了之後時間平移過 → 手動剪口換算到現在的位置
    const L = [{ src_a: 10, src_b: 11, tl_a: 5, tl_b: 6, action: 'remove', source: 'manual', from: 'transcript' }, { src_a: 40, src_b: 41, action: 'remove', source: 'manual' }, { src_a: 10, src_b: 11, action: 'remove', source: 'manual', from: 'timeline', exact: true }, { src_a: 10, src_b: 11, action: 'keep', source: 'manual' }];
    const at = s => new Date(2026, 11, 5, 9, s).getTime() / 1000, LOG = [{ t: at(10), origin: 9 }, { t: at(30), origin: 2 }, { t: at(31), d: [3, 5], cut: [0, 30], pre: 2 }];
    const go = (log, name) => { const p = proj({ ['talk/' + name]: '[{"src_a": 1' }); if (log) put(path.join(p, 'talk', 'cuts_shift.json'), JSON.stringify(log)); snap(p, '20261205_092000', 'talk/' + name, JSON.stringify(L)); const R = AS.heal(p); assert.deepStrictEqual(R.restored.map(x => x.rel), ['talk/' + name]); return JSON.parse(rd(path.join(p, 'talk', name))); };
    for (const n of ['manual_cuts.json', 'manual_cuts_raw.json']) assert.deepStrictEqual(go(LOG, n).map(x => [x.src_a, x.src_b]), [[13, 14], [45, 46], [12, 13], [12, 13]], '選逐字稿剪的跟逐字稿走、看畫面剪的只跟原點走；備份之前的平移不再做');
    assert.strictEqual(go(LOG, 'manual_cuts.json')[0].tl_a, 8); assert.deepStrictEqual(go(null, 'manual_cuts.json'), L, '沒有平移過：照原樣');
    return '手動剪口檔壞掉換回平移前的備份：先換算到現在的位置';
  });
  T(() => {   // 77-upchk：2026-11-06 以前的時間軸剪口沒有 exact，只有說明文字 → 只跟原點走，不跟逐字稿平移
    const cut = t => ({ src_a: 10, src_b: 11, action: 'remove', source: 'manual', text: t }), at = s => new Date(2026, 11, 5, 9, s).getTime() / 1000, p = proj({ 'talk/manual_cuts.json': '[{"src_a": 1' });
    put(path.join(p, 'talk', 'cuts_shift.json'), JSON.stringify([{ t: at(30), origin: 2 }, { t: at(31), d: [3], cut: [0], pre: 2 }])); snap(p, '20261205_092000', 'talk/manual_cuts.json', JSON.stringify([cut('時間軸片段（全景）'), cut('入出點範圍'), cut('一句話'), cut('')]));
    AS.heal(p); assert.deepStrictEqual(JSON.parse(rd(path.join(p, 'talk', 'manual_cuts.json'))).map(x => x.src_a), [12, 12, 13, 13]);
    return '舊的時間軸剪口（只有說明文字）不跟著逐字稿平移';
  });
  T(() => {   // 整組還原到平移前：平移紀錄要一起回去，不然下次會把已經是舊位置的逐字稿再移一次
    const p = proj({ 'talk/transcript_mix.json': '[]', 'talk/asr_sig.json': '{"v":1,"off":0}' }), s0 = AS.snapshot(p, true); assert.ok(AS.stateFiles(p).includes('talk/asr_sig.json'));
    const late = Date.now() / 1000 + 60, moved = JSON.stringify({ v: 1, off: -5, hist: [{ t: late, pos: {} }] });
    put(path.join(p, 'talk', 'asr_sig.json'), moved); put(path.join(p, 'talk', 'cuts_shift.json'), JSON.stringify([{ t: late, origin: 5 }]));
    assert.ok(AS.restore(p, s0).ok); assert.strictEqual(AS.readJson(path.join(p, 'talk', 'asr_sig.json')).off, 0); assert.ok(!fs.existsSync(path.join(p, 'talk', 'cuts_shift.json')));
    const q = proj({ 'talk/transcript_mix.json': '[]', 'talk/asr_sig.json': moved }); snap(q, '20261205_092000', 'talk/transcript_mix.json', '[]'); assert.ok(AS.restore(q, '20261205_092000').ok); assert.ok(!fs.existsSync(path.join(q, 'talk', 'asr_sig.json')), '舊版存的沒有這個檔：拿掉，之後以還原後的位置為準');
    return '還原自動存檔：時間平移紀錄跟著回去';
  });
  T(() => {   // 77-upchk：自動切機位的清單（speaker_switch/cutlist.json）不在自動存檔裡；備份之後時間軸原點移過（舊專案升級重跑最常見）→ 還原時要跟著移回去，不然整條機位錯開
    const CL = 'speaker_switch/cutlist.json', cl = d => ({ start_s: -18 + d, clips: [{ source: 'a.mp4', src_s: 5 + d, in_s: 0, frames: 48 }], audio_pieces: [{ src_s: 7 + d }], cuts_applied: [[8 + d, 9 + d]] }), late = new Date(2026, 11, 5, 9, 30).getTime() / 1000;
    const p = proj({ [CL]: JSON.stringify(cl(10)), 'talk/cuts_shift.json': JSON.stringify([{ t: late, origin: 4 }, { t: late + 1, d: [3], cut: [0], pre: 4 }, { t: late + 2, origin: 6 }]) }), get = () => AS.readJson(path.join(p, CL));
    snap(p, '20261205_090000', 'project.json', JSON.stringify(PJ)); const r = AS.restore(p, '20261205_090000'); assert.ok(r.ok); assert.deepStrictEqual(get(), cl(0));
    assert.ok(AS.restore(p, r.backup).ok); assert.deepStrictEqual(get(), cl(10), '再還原回新的那版：移回新的位置');
    snap(p, '20261205_100000', 'talk/cuts_shift.json', rd(path.join(p, 'talk', 'cuts_shift.json'))); assert.ok(AS.restore(p, '20261205_100000').ok); assert.deepStrictEqual(get(), cl(10), '原點沒差：一個字都不動');
    return '還原到時間軸原點平移之前的版本：機位清單跟著移回去';
  });
  T(() => {   // 77fix7：續錄接縫換過位置。單檔救援＝照紀錄重做（起點、終點各照所在的那支檔）；整組還原到之前＝標記從影音對齊重做
    const at = s => new Date(2026, 11, 5, 9, s).getTime() / 1000, op = { cut: [2, 40], end: [40, null], d: [0, 15] }, LOG = [{ t: at(30), origin: 2 }, { t: at(30), seam: op, now: 'x' }, { t: at(31), d: [2, 17], cut: [0, 38], pre: 2 }];
    const c = (a, b, o) => ({ src_a: a, src_b: b, action: 'remove', source: 'manual', ...o }), L = [c(50, 51, { from: 'transcript' }), c(50, 51, { exact: true, tl_a: 5, tl_b: 6 }), c(30, 50, { exact: true }), c(30, 38, { exact: true }), c(38, 39, { exact: true }), c(10, 11, { exact: true }), c(50, 51, { action: 'keep' })];
    const p = proj({ 'talk/manual_cuts.json': '[{"src_a": 1', 'talk/cuts_shift.json': JSON.stringify(LOG) }); snap(p, '20261205_092000', 'talk/manual_cuts.json', JSON.stringify(L)); AS.heal(p); const r = JSON.parse(rd(path.join(p, 'talk', 'manual_cuts.json')));
    assert.deepStrictEqual(r.map(x => [x.src_a, x.src_b]), [[67, 68], [67, 68], [32, 67], [32, 40], [55, 56], [12, 13], [67, 68]]); assert.deepStrictEqual([r[1].tl_a, r[1].tl_b], [22, 23]);
    put(path.join(p, 'talk', 'move_pending.json'), '{}'); snap(p, '20261205_092000', 'project.json', JSON.stringify(PJ)); assert.ok(AS.restore(p, '20261205_092000').ok); assert.strictEqual(AS.readJson(path.join(p, 'logic.json')).stale_from, 'sync'); assert.ok(!fs.existsSync(path.join(p, 'talk', 'move_pending.json')), '對齊中斷的紀錄收掉');
    const q = proj({ 'talk/manual_cuts.json': '[]', 'talk/cuts_shift.json': JSON.stringify(LOG.slice(0, 1)) }); snap(q, '20261205_092000', 'project.json', JSON.stringify(PJ)); assert.ok(AS.restore(q, '20261205_092000').ok); assert.ok(!(AS.readJson(path.join(q, 'logic.json')) || {}).stale_from, '接縫沒換過：照舊');
    const at2 = (o, l) => { const z = proj({ 'talk/manual_cuts.json': '[{"src_a": 1', 'talk/cuts_shift.json': JSON.stringify([{ t: at(30), seam: o }]) }); snap(z, '20261205_092000', 'talk/manual_cuts.json', JSON.stringify(l)); AS.heal(z); return JSON.parse(rd(path.join(z, 'talk', 'manual_cuts.json'))).map(x => [x.src_a, x.src_b]); };
    assert.deepStrictEqual(at2({ cut: [0, 45], end: [40, null], d: [0, 15] }, [c(40, 45, { exact: true }), c(42, 44, { exact: true })]), [[40, 60], [42, 44]], '剛好剪掉整個停錄空檔：終點跟著後一支；空檔中間的留在原位');
    assert.deepStrictEqual(at2({ cut: [0, 45, 110], end: [40, 100, null], d: [0, 15, 15.003] }, [c(105, 107, { exact: true })]), [[120, 122]], '前後兩支差 3 毫秒＝一樣');
    return '續錄接縫換過位置：剪口備份照紀錄逐段移、整組還原標記重新對齊';
  });
  T(() => {   // 單獨按逐字稿會整支重聽：先知道有沒有改過的字
    const g = (s, t) => ({ s, e: s + 1, t, w: [[s, s + 1, t]] }), p = proj({ 'talk/transcript_mix.json': JSON.stringify([g(1, '一'), g(2, '二'), g(3, '三')]), 'talk/transcript_甲.json': JSON.stringify([g(1, '一'), g(2, '改過')]), 'talk/transcript_edits.json': '[{"s":2}]' });
    put(path.join(p, 'project.json'), JSON.stringify({ podcast: { speakers: [{ name: '甲', audio: { file: 'a.wav' } }] } })); assert.strictEqual(AS.txEdited(p), 1);
    fs.mkdirSync(path.join(p, 'talk', '_stale')); fs.renameSync(path.join(p, 'talk', 'transcript_甲.json'), path.join(p, 'talk', '_stale', 'transcript_甲.json')); assert.strictEqual(AS.txEdited(p), 1, 'A7：剛換收音、還沒重新分字＝看 _stale 那份');
    put(path.join(p, 'talk', 'transcript_甲.json'), JSON.stringify([g(1, '一'), g(2, '二')])); assert.strictEqual(AS.txEdited(p), 0, '重聽過之後只剩舊的復原紀錄：不算');
    const q = proj({ 'talk/transcript_mix.json': JSON.stringify([g(1, '改')]), 'talk/transcript_mix.orig.json': JSON.stringify([g(1, '一')]) }); put(path.join(q, 'project.json'), '{"podcast":{}}'); assert.strictEqual(AS.txEdited(q), 1); assert.strictEqual(AS.txEdited(proj()), 0);
    const C = fs.readFileSync(path.join(ROOT, 'desktop', 'commands.js'), 'utf8'); assert.ok(/a\.step === 'transcript' && \(\(await window\.APP\.call\('tx_edited'\)/.test(C)); assert.ok(/stepId === 'transcript'[^;]*AS\.txEdited\(PROJECT\)\) return/.test(MAIN), '任務列〔重試〕也先問');
    return '有改過的字：單獨按逐字稿先問';
  });
  T(() => {
    const m = AR.mask('open failed \\\\NAS01\\news\\王小明專訪\\Atro專案\\p1\\logic.json 之後的字；讀 //nas01/news/李四 公司/p1/x.json 失敗； 還有 \'\\\\\\\\NAS02\\\\share\\\\客戶乙\\\\a.json\'', {});
    assert.ok(!/NAS01|nas01|NAS02|王小明|李四|客戶乙|news|share/.test(m), m); assert.ok(m.includes('之後的字') && m.includes('失敗'), m);
    const u = '下載 https://example.com/a/b.json 失敗；http://127.0.0.1:8765/run_state?project=x；core//common.py；a // b'; assert.strictEqual(AR.maskVolumes(u), u, '網址與程式路徑不能被當成網路磁碟');
    assert.ok(/function maskNames\(\)[\s\S]{0,400}S\.recent/.test(MAIN) && /names: maskNames\(\)/.test(MAIN) && /names: \(\) => maskNames\(\)/.test(MAIN), '手動回報與 AI 自動回報都要遮最近開過的專案名');
    return '回報遮罩：網路磁碟（\\\\伺服器\\共用…）整段收掉、網址不受影響；最近專案名也遮';
  });
}
