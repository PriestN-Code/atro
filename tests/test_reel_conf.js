// edl2fix（2026-11-29）：main.js reelConf（短片監視器變速段的「對時檔」）——抽原始碼原樣跑
// 跑法：node tests/test_reel_conf.js（要 ffmpeg；路徑照 tools.json 的 mac／win profile，找不到用 PATH）
//   R1：重用的舊檔（mtime 20 分鐘前）跟另一個新做的檔同一輪並行送（keep 都是空的）→ 舊檔不能被清理刪掉
//   G1：超過 10 分鐘的 conf_*.part.wav 殘檔要清；沒過 10 分鐘的不動
//   Y2：8 段曲線（256 塊）做得出來、命令列長度跟塊數無關（Windows 上限 32767 字元）；
//       內容＝逐塊各自 -ss/-t/-i 讀的做法（改前）每 50 ms RMS 相同（wav 來源＝逐樣本可比）；
//       AAC（mp4）來源：ffmpeg 輸入端 -ss 會偏「1024 −（位置 mod 1024）」樣本（0～21 ms）。改前每塊各 -ss＝每個塊界各抖一次；
//       改後同來源只 -ss 一次＝塊與塊接得起來（r＝1 的塊接起來＝從同一點連續解碼，逐樣本相同）
//   G2／G3／G4（reel/monitor.js confMake／confWait／xfChk 抽原始碼跑）：keep 只送目前要用的檔、其他的忘掉；做不出來過一段時間或 edlSig 變了才重試；第二路狀態變了 sig 不同才重建
const fs = require('fs'), path = require('path'), os = require('os'), cp = require('child_process');
const ROOT = path.dirname(__dirname);
let bad = 0, nok = 0; const ok = (c, m) => { if (c) { nok++; console.log('PASS ' + m); } else { bad++; console.log('FAIL ' + m); } };
const FF = (() => { try { const T = JSON.parse(fs.readFileSync(path.join(ROOT, 'tools.json'), 'utf8')), pr = (T.profiles || {})[process.platform === 'win32' ? 'win' : 'mac'] || {}, f = String(pr.ffmpeg || '').replace(/^~(?=\/|\\)/, os.homedir()); if (f && fs.existsSync(f)) return f; } catch (e) {} return 'ffmpeg'; })();
const ms = fs.readFileSync(path.join(ROOT, 'desktop', 'main.js'), 'utf8'), i = ms.indexOf('let confQ = Promise.resolve();'); let d = 0, j = ms.indexOf('{', ms.indexOf('function reelConf(a)', i)); for (; j < ms.length; j++) { if (ms[j] === '{') d++; else if (ms[j] === '}' && --d === 0) break; }
const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'reelconf-')), spawned = [];
const spawn = (f, a, o) => { spawned.push([f].concat(a)); return cp.spawn(f, a, o); };
const reelConf = new Function('fs', 'path', 'spawn', 'PROJECT', 'rp', 'home', 'TOOLS', 'log', 'LOCUI', ms.slice(i, j + 1) + '\nreturn reelConf;')(fs, path, spawn, 'x', () => dir, x => x, { ffmpeg: FF }, () => {}, { t: k => k });   /* i18n2：reelConf 的訊息走 LOCUI.t，這裡不比對字 */
const ff = (...a) => cp.execFileSync(FF, ['-v', 'error', '-y', ...a]);
const MONO = 'aformat=sample_fmts=fltp:channel_layouts=stereo,pan=mono|c0=0.5*c0+0.5*c1';   // 量法統一（-ac 1 的降混係數不同）
const pcm = f => { const b = cp.execFileSync(FF, ['-v', 'error', '-i', f, '-af', MONO, '-f', 'f32le', '-'], { maxBuffer: 1 << 28 }); return new Float32Array(b.buffer, b.byteOffset, b.length >> 2); };
const rms = (a, w) => { const o = []; for (let k = 0; k + w <= a.length; k += w) { let s = 0; for (let x = k; x < k + w; x++) s += a[x] * a[x]; o.push(10 * Math.log10(Math.max(s / w, 1e-12))); } return o; };
const ago = (f, min) => { const t = (Date.now() - min * 60e3) / 1000; fs.utimesSync(f, t, t); };
const tempo = r => { const p = []; while (r > 2) { p.push(2); r /= 2; } while (r < 0.5) { p.push(0.5); r /= 0.5; } p.push(r); return p.filter(x => Math.abs(x - 1) > 1e-9).map(x => 'atempo=' + x.toFixed(6)).join(','); };
const ref = (P, rate) => {   // 改前的做法：每塊自己一個 -ss/-t/-i，接起來
  const parts = P.map((q, k) => { const o = path.join(dir, 'ref' + k + '.raw'), tp = q.tempo ? tempo(q.r) : '';
    ff('-ss', Math.max(0, q.p).toFixed(6), '-t', (q.n + 0.25).toFixed(6), '-i', q.f, '-af', 'aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,asetpts=PTS-STARTPTS' + (tp ? ',' + tp : '') + ',asetrate=' + Math.max(1000, Math.round(48000 / q.r)) + ',aresample=' + rate + ',apad,atrim=end_sample=' + Math.round(q.ns) + ',' + MONO, '-f', 'f32le', o);
    const b = fs.readFileSync(o); fs.unlinkSync(o); return new Float32Array(b.buffer.slice(b.byteOffset, b.byteOffset + b.length)); });
  const n = parts.reduce((x, a) => x + a.length, 0), out = new Float32Array(n); let at = 0; for (const a of parts) { out.set(a, at); at += a.length; } return out;
};
(async () => {
  try {
    const wav = path.join(dir, 'mus.wav'), mp4 = path.join(dir, 'clip.mp4'), cw = path.join(dir, 'clip.wav');
    ff('-f', 'lavfi', '-i', 'aevalsrc=0.4*sin(2*PI*(220+60*t)*t)|0.3*sin(2*PI*(330+40*t)*t):s=48000:d=40', wav);
    ff('-f', 'lavfi', '-i', 'anoisesrc=d=40:c=pink:r=48000:a=0.3', '-c:a', 'aac', '-b:a', '192k', mp4); ff('-i', mp4, cw);
    // ---------- R1 ----------
    const pc = [{ f: wav, p: 0, n: 1, r: 2, tempo: 1, ns: 48000 }];
    const old = path.join(dir, 'conf_aaaaaaaaaaaaaaaa.wav'); fs.copyFileSync(wav, old); ago(old, 20);
    const A = reelConf({ key: 'aaaaaaaaaaaaaaaa', rate: 48000, pieces: pc, keep: [] }), B = reelConf({ key: 'bbbbbbbbbbbbbbbb', rate: 48000, pieces: [{ ...pc[0], p: 0.5 }], keep: [] });
    const ra = await A, rb = await B;
    ok(ra.ok && rb.ok && fs.existsSync(ra.file) && fs.existsSync(rb.file), 'R1 重用的舊檔（20 分鐘前）跟並行新做的檔同一輪：清理後兩個都在');
    ok(Date.now() - fs.statSync(ra.file).mtimeMs < 60e3, 'R1 重用＝更新 mtime（剛用過）');
    // ---------- G1 ----------
    const pOld = path.join(dir, 'conf_cccccccccccccccc.part.wav'), pNew = path.join(dir, 'conf_eeeeeeeeeeeeeeee.part.wav'), wOld = path.join(dir, 'conf_ffffffffffffffff.wav');
    for (const f of [pOld, pNew, wOld]) fs.writeFileSync(f, 'x'); ago(pOld, 20); ago(wOld, 20);
    const rk = await reelConf({ key: 'dddddddddddddddd', rate: 48000, pieces: pc, keep: [wOld] });
    ok(rk.ok && !fs.existsSync(pOld) && fs.existsSync(pNew), 'G1 超過 10 分鐘的 .part.wav 殘檔清掉、剛寫的 .part.wav 不動');
    ok(fs.existsSync(wOld), 'keep 裡的舊檔不刪');
    ok(!fs.readdirSync(dir).some(f => /\.part\.txt$/.test(f)), 'filter 暫存檔做完就刪');
    // ---------- Y2：8 段曲線＝256 塊（原音先 atempo＋音樂），內容對改前逐塊做法 ----------
    const mk = (nseg, per) => { const P = []; let at = 0;
      for (let s = 0; s < nseg; s++) for (let k = 0; k < per; k++) { const r = 0.5 + 2.5 * Math.abs(Math.sin((s * per + k) * 0.37)), len = 0.04, n = len * r, src = k % 2 ? wav : cw;
        P.push({ f: src, p: 0.3 + s * 4 + k * 0.11, n, r, tempo: src === cw ? 1 : 0, at, len }); at += len; }
      for (const q of P) q.ns = Math.round((q.at + q.len) * 96000) - Math.round(q.at * 96000); return P; };
    const P8 = mk(8, 32); spawned.length = 0; let t0 = Date.now();
    const r8 = await reelConf({ key: '8888888888888888', rate: 96000, pieces: P8, keep: [] });
    const cl = spawned.length ? spawned[0].reduce((x, a) => x + String(a).length + 3, 0) : 0;
    ok(r8.ok && fs.existsSync(r8.file), 'Y2 8 段曲線 256 塊做得出來（以前 >240 塊直接拒絕）：' + (r8.error || (Date.now() - t0) + ' ms'));
    ok(spawned.length === 1 && cl < 2000 && spawned[0].filter(a => a === '-i').length === 2, 'Y2 命令列 ' + cl + ' 字元（同來源一個 -i，2 個來源；filter 走 -/filter_complex 檔）');
    if (r8.ok) {
      const a = pcm(r8.file), b = ref(P8, 96000), ns = P8.reduce((x, q) => x + q.ns, 0), w = 4800, n = Math.min(ns, b.length);
      ok(b.length === ns && a.length >= ns, 'Y2 長度：對時檔 ' + a.length + ' 樣本 ≥ 塊數總和 ' + ns + '（改前做法 ' + b.length + '）');
      const x = rms(a.subarray(0, n), w), y = rms(b.subarray(0, n), w), df = x.map((v, k) => Math.abs(v - y[k])).filter((v, k) => y[k] > -50).sort((p, q) => p - q);
      let mx = 0; for (let k = 0; k < n; k++) mx = Math.max(mx, Math.abs(a[k] - b[k]));
      ok(df.length > 20 && df[df.length - 1] < 0.05, 'Y2 每 50 ms RMS 跟改前逐塊做法一樣：最大差 ' + (df.length ? df[df.length - 1].toFixed(4) : '?') + ' dB（' + df.length + ' 格）；樣本最大差 ' + mx.toExponential(2));
    }
    { // AAC 來源、一段曲線 32 塊在來源上連續（r＝1 的恆等塊）：接起來要＝從第一塊起點連續解碼
      const P = []; let at = 0, p = 1.234; for (let k = 0; k < 32; k++) { const len = 0.05 + 0.01 * (k % 5); P.push({ f: mp4, p, n: len, r: 1, tempo: 0, at, len }); p += len; at += len; }
      for (const q of P) q.ns = Math.round((q.at + q.len) * 48000) - Math.round(q.at * 48000);
      const ra = await reelConf({ key: 'acacacacacacacac', rate: 48000, pieces: P, keep: [] }), a = pcm(ra.file), ns = P.reduce((x, q) => x + q.ns, 0);
      const o = path.join(dir, 'cont.raw'); ff('-ss', '1.234000', '-t', (at + 0.5).toFixed(6), '-i', mp4, '-af', 'aresample=48000,' + MONO, '-f', 'f32le', o); const bb = fs.readFileSync(o), b = new Float32Array(bb.buffer.slice(bb.byteOffset, bb.byteOffset + bb.length));
      const old = ref(P, 48000); let m1 = 0, m0 = 0; for (let k = 0; k < ns; k++) { m1 = Math.max(m1, Math.abs(a[k] - b[k])); m0 = Math.max(m0, Math.abs(old[k] - b[k])); }
      ok(ra.ok && m1 < 1e-4, 'Y2 AAC 來源 32 塊：塊界連續（＝同一點連續解碼，樣本最大差 ' + m1.toExponential(2) + '；改前逐塊 -ss 的做法差 ' + m0.toExponential(2) + '）');
    }
    const P16 = mk(16, 32); spawned.length = 0; const r16 = await reelConf({ key: '1616161616161616', rate: 96000, pieces: P16, keep: [] });
    const c16 = spawned.length ? spawned[0].reduce((x, a) => x + String(a).length + 3, 0) : 0;
    ok(r16.ok && Math.abs(c16 - cl) < 40, 'Y2 16 段曲線 512 塊也做得出來、命令列長度不跟塊數變（' + c16 + ' 字元）');
    // ---------- G2／G3／G4：monitor.js ----------
    const mon = fs.readFileSync(path.join(ROOT, 'desktop', 'reel', 'monitor.js'), 'utf8'), seg = (x, y) => { const p = mon.indexOf(x), q = mon.indexOf(y, p); if (p < 0 || q < 0) throw new Error('找不到 ' + x); return mon.slice(p, q); };
    const calls = []; let reply = () => ({ ok: true, file: '/p/conf_new.wav', dur: 3 }), sigNow = 'S1', want = [], refreshed = 0, now = 1e6;
    const M = { store: { call: (cmd, a) => { calls.push(a); return Promise.resolve(reply(a)); } }, edl: { sig: 'S1' } };
    const DateS = { now: () => now };
    const F = new Function('M', 'edlSig', 'edlOk', 'edlBuild', 'inEdl', 'edlRefresh', 'Date', seg('  const CONF_RETRY = ', '  function edlSegAt(') + seg('  function xfChk() {', '\n') + '\nreturn { confMake, confWait, xfChk };')(M, () => sigNow, () => true, () => ({ confWant: want }), () => true, () => { refreshed++; }, DateS);
    M.conf = { kOld: { file: '/p/conf_old.wav', dur: 3 }, kErr: { err: 'x', at: now, sig: 'S1' }, kRun: { p: new Promise(() => {}) }, kUse: { file: '/p/conf_use.wav', dur: 3 } };
    const cN = { key: 'kNew', rate: 48000, pieces: [{ f: '/a.wav', p: 0, n: 1, r: 2, tempo: 0, ns: 1 }] }, cU = { key: 'kUse' };
    await F.confMake(cN, [cN, cU]);
    ok(JSON.stringify(calls[0].keep) === JSON.stringify(['/p/conf_use.wav']), 'G2 keep 只送目前 confWant 的檔：' + JSON.stringify(calls[0].keep));
    ok(!M.conf.kOld && !M.conf.kErr && M.conf.kRun && M.conf.kUse && M.conf.kNew.file, 'G2 不在 confWant 的已完成／失敗條目忘掉（再用到＝再問主程序）、做到一半的留著');
    calls.length = 0; reply = () => ({ error: '對時檔來源不對' }); const cE = { key: 'kE', rate: 48000, pieces: cN.pieces };
    await F.confMake(cE, [cE]); await F.confMake(cE, [cE]);
    ok(calls.length === 1 && M.conf.kE.err && M.conf.kE.at === now && M.conf.kE.sig === 'S1', 'G3 做不出來：記 err＋時間＋edlSig，馬上再叫不重送');
    now += 16000; await F.confMake(cE, [cE]); ok(calls.length === 2, 'G3 過 15 秒再叫＝重試');
    sigNow = 'S2'; await F.confMake(cE, [cE]); ok(calls.length === 3, 'G3 故事變了（edlSig 不同）＝馬上重試');
    reply = () => ({ ok: true, file: '/p/conf_e.wav', dur: 3 }); now += 16000; want = [cE]; await F.confWait(1000);
    ok(calls.length === 4 && M.conf.kE.file === '/p/conf_e.wav', 'G3 confWait 也會把過期的失敗條目送去重做（來源接回來就好了）');
    M.edl.sig = 'S2'; sigNow = 'S2'; F.xfChk(); const r0 = refreshed; sigNow = 'S3'; F.xfChk();
    ok(r0 === 0 && refreshed === 1, 'G4 xfChk：edlSig 沒變不重建、變了（第二路狀態改變＝溶接切點換）才 edlRefresh');
    ok(/addEventListener\('monout', \(\) => xfChk\(\)\)/.test(mon) && /M\.ovC = null; ovOff\(\); xfChk\(\);/.test(mon) && /else xfChk\(\); return M\.ovC;/.test(mon), 'G4 彈出／放回（monout）、合成器開不了、中途失敗都會叫 xfChk');
    ok((await reelConf({ key: '9999999999999999', rate: 48000, pieces: [{ f: path.join(dir, 'nope.wav'), p: 0, n: 1, r: 1, tempo: 0, ns: 48000 }], keep: [] })).error, '來源不在＝回錯誤');
  } catch (e) { bad++; console.log('FAIL 例外：' + (e && e.stack || e)); }
  fs.rmSync(dir, { recursive: true, force: true });
  console.log(nok + ' 項通過，' + bad + ' 項失敗'); process.exit(bad ? 1 : 0);
})();
