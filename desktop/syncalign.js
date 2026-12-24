/* 對齊工具的純計算（頁面 syncalign.html 與 tests/test_syncalign.js 共用；不碰 DOM、不碰 Electron）。
   符號同專案設定：攝影機時間＝錄音機時間＋偏移（offset_s）。偏移為正＝攝影機比錄音機早開。 */
(function (root) {
  /* 波形包絡：每 binS 秒取最大絕對值（0..1），畫面與找拍手聲都用它 */
  function envelope(samples, rate, binS) {
    const k = Math.max(1, Math.round(rate * (binS || 0.005))), n = Math.floor(samples.length / k), out = new Float32Array(n);
    for (let b = 0; b < n; b++) { let m = 0; for (let i = b * k, e = i + k; i < e; i++) { const v = samples[i] < 0 ? -samples[i] : samples[i]; if (v > m) m = v; } out[b] = m / 32768; }
    return out;
  }
  /* 候選拍手聲：局部最大、明顯高於前面 0.6 秒的背景。回 [{t（秒，相對這段資料開頭）, amp, ratio, score}]，分數高的在前 */
  function findClaps(env, binS, opt) {
    opt = opt || {}; const n = env.length, back = Math.round(0.6 / binS), gap = Math.round(0.05 / binS), near = Math.round(0.05 / binS), top = opt.top || 8;
    if (n < back + 4) return [];
    const pre = new Float64Array(n + 1); for (let i = 0; i < n; i++) pre[i + 1] = pre[i] + env[i];
    let gmax = 0; for (let i = 0; i < n; i++) if (env[i] > gmax) gmax = env[i];
    const floor = Math.max(opt.minAmp || 0.04, gmax * 0.12), c = [];
    for (let i = back; i < n; i++) {
      const a = env[i]; if (a < floor) continue;
      let isMax = true; for (let j = Math.max(0, i - near); j <= Math.min(n - 1, i + near); j++) if (env[j] > a || (env[j] === a && j < i)) { isMax = false; break; }
      if (!isMax) continue;
      const lo = Math.max(0, i - back), hi = Math.max(lo + 1, i - gap), bg = (pre[hi] - pre[lo]) / (hi - lo), ratio = a / (bg + 0.003);
      if (ratio < (opt.minRatio || 3)) continue;
      let tail = 0; for (let j = i + Math.round(0.03 / binS); j <= Math.min(n - 1, i + Math.round(0.06 / binS)); j++) if (env[j] > tail) tail = env[j];
      c.push({ t: i * binS, i, amp: a, ratio, decay: tail / a, score: a * Math.min(ratio, 40) });   /* decay＝峰後 30～60 毫秒還剩多少：拍手很快就沒了，講話的起頭會延續 */
    }
    c.sort((x, y) => y.score - x.score); return c.slice(0, top);
  }
  /* 兩段包絡在各自峰值附近 ±half 秒的相似度（0..1，各自除以自己的最大值再算相關） */
  function shapeCorr(envA, ia, envB, ib, binS, half) {
    const h = Math.round((half || 0.3) / binS); let sa = 0, sb = 0, saa = 0, sbb = 0, sab = 0, n = 0, ma = 0, mb = 0;
    for (let k = -h; k <= h; k++) { const x = envA[ia + k], y = envB[ib + k]; if (x === undefined || y === undefined) continue; if (x > ma) ma = x; if (y > mb) mb = y; }
    if (!ma || !mb) return 0;
    for (let k = -h; k <= h; k++) { const x = envA[ia + k], y = envB[ib + k]; if (x === undefined || y === undefined) continue; const u = x / ma, v = y / mb; sa += u; sb += v; saa += u * u; sbb += v * v; sab += u * v; n++; }
    if (n < 3) return 0; const cov = sab - sa * sb / n, va = saa - sa * sa / n, vb = sbb - sb * sb / n; return va > 1e-9 && vb > 1e-9 ? Math.max(0, cov / Math.sqrt(va * vb)) : 0;
  }
  /* 峰值的精準時間：在 t 附近 ±win 秒的原始取樣找最大絕對值的那一點 */
  function peakTime(samples, rate, t, win) {
    const c = Math.round(t * rate), w = Math.round((win || 0.01) * rate); let bi = Math.max(0, Math.min(samples.length - 1, c)), bm = -1;
    for (let i = Math.max(0, c - w); i <= Math.min(samples.length - 1, c + w); i++) { const v = Math.abs(samples[i]); if (v > bm) { bm = v; bi = i; } }
    return bi / rate;
  }
  /* 整段音量起伏的對位：兩邊的音量包絡（每 4 格取最大、取對數、標準化）逐格滑動相關，找最像的位置（同 av_sync 的做法，只是在瀏覽器裡對一小段）。
     回 { lag（格，含拋物線內插）, corr, second }；lag＝攝影機格序號－錄音機格序號。 */
  function decimate(env, k) { const n = Math.floor(env.length / k), o = new Float32Array(n); for (let i = 0; i < n; i++) { let m = 0; for (let j = 0; j < k; j++) { const v = env[i * k + j]; if (v > m) m = v; } o[i] = Math.log(m + 0.003); } return o; }
  function standardize(a) { let m = 0; for (let i = 0; i < a.length; i++) m += a[i]; m /= a.length || 1; let v = 0; for (let i = 0; i < a.length; i++) v += (a[i] - m) * (a[i] - m); const sd = Math.sqrt(v / (a.length || 1)); const o = new Float32Array(a.length); if (sd > 1e-6) for (let i = 0; i < a.length; i++) o[i] = (a[i] - m) / sd; return { z: o, sd }; }
  function globalLag(da, db, st, opt) {
    const A = standardize(da), B = standardize(db), na = da.length, nb = db.length; if (A.sd < 0.05 || B.sd < 0.05) return null;
    const minOv = Math.max(10, Math.min(Math.round(na * 0.4), Math.round(15 / st))), lo = -(na - minOv), hi = nb - minOv, c = new Float32Array(hi - lo + 1);
    let bi = -1, bv = -2;
    for (let lag = lo; lag <= hi; lag++) {
      const i0 = Math.max(0, -lag), i1 = Math.min(na, nb - lag), ov = i1 - i0; if (ov < minOv) continue;
      let d = 0; for (let i = i0; i < i1; i++) d += A.z[i] * B.z[i + lag]; const v = d / ov; c[lag - lo] = v; if (v > bv) { bv = v; bi = lag; }
    }
    if (bi < -1e8 || bv < -1) return null; let sec = -2; const gap = Math.round(0.5 / st);
    for (let lag = lo; lag <= hi; lag++) if (Math.abs(lag - bi) > gap && c[lag - lo] > sec) sec = c[lag - lo];
    const y0 = c[bi - lo - 1], y1 = c[bi - lo], y2 = c[bi - lo + 1]; let frac = 0; if (y0 !== undefined && y2 !== undefined) { const dn = y0 - 2 * y1 + y2; if (dn < -1e-9) frac = Math.max(-0.5, Math.min(0.5, 0.5 * (y0 - y2) / dn)); }
    return { lag: bi + frac, corr: bv, second: sec };
  }
  /* 細修：用 5 毫秒的包絡在大概偏移前後 ±40 毫秒內再找一次最像的位置（整段重疊區），回修正後的偏移（秒） */
  function fineOffset(ref, cam, binS, off0) {
    const la = new Float32Array(ref.env.length), lb = new Float32Array(cam.env.length); for (let i = 0; i < la.length; i++) la[i] = Math.log(ref.env[i] + 0.003); for (let i = 0; i < lb.length; i++) lb[i] = Math.log(cam.env[i] + 0.003);
    const A = standardize(la), B = standardize(lb), base = Math.round((off0 - (cam.from - ref.from)) / binS), R = 8, v = [];
    for (let d = -R; d <= R; d++) { const lag = base + d, i0 = Math.max(0, -lag), i1 = Math.min(A.z.length, B.z.length - lag), ov = i1 - i0; if (ov < 200) { v.push(-2); continue; } let s2 = 0; for (let i = i0; i < i1; i++) s2 += A.z[i] * B.z[i + lag]; v.push(s2 / ov); }
    let bi = 0; for (let k = 1; k < v.length; k++) if (v[k] > v[bi]) bi = k; if (v[bi] < -1) return off0;
    let frac = 0; if (bi > 0 && bi < v.length - 1) { const dn = v[bi - 1] - 2 * v[bi] + v[bi + 1]; if (dn < -1e-9) frac = Math.max(-0.5, Math.min(0.5, 0.5 * (v[bi - 1] - v[bi + 1]) / dn)); }
    return cam.from - ref.from + (base + bi - R + frac) * binS;
  }
  /* 找拍手聲（找不到拍手就用講話的起伏）：先整段對位找出大概的偏移，再在這個偏移附近 0.06 秒內找兩邊都是尖峰的一對，用原始取樣把峰值修到一個取樣點；沒有拍手就用整段起伏對出來的偏移（5 毫秒細修）。
     ref／cam＝{ env, samples, rate, from（這段資料第一個取樣的時間）}。回 { ok, how:'clap'｜'speech', offset_s, refT, camT, corr } 或 { ok:false, why:'ref'｜'cam'｜'pair', corr }。offset＝攝影機時間－錄音機時間。
     實測教訓（小安預錄沒有拍手聲，三台機位）：只挑最響的兩個尖峰配對，會把兩個不同瞬間的講話起頭配成一對（偏移錯 49 秒，相似度 0.83），所以一定要先過整段起伏這關。 */
  function snapClap(ref, cam, binS, opt) {
    opt = opt || {}; const K = 4, st = binS * K;
    const mx = e => { let m = 0; for (let i = 0; i < e.length; i++) if (e[i] > m) m = e[i]; return m; };
    if (mx(ref.env) < 0.01) return { ok: false, why: 'ref' }; if (mx(cam.env) < 0.01) return { ok: false, why: 'cam' };
    const G = globalLag(decimate(ref.env, K), decimate(cam.env, K), st, opt); if (!G) return { ok: false, why: 'pair', corr: 0 };
    const amb = G.corr < 0.6 && G.second > G.corr - 0.04;   /* 第二名幾乎一樣好又不夠像＝分不出來，寧可不吸附 */
    if (G.corr < (opt.minCorr || 0.4) || amb) return { ok: false, why: 'pair', corr: Math.round(Math.max(0, G.corr) * 100) / 100 };
    const off0 = fineOffset(ref, cam, binS, cam.from - ref.from + G.lag * st);
    if (opt.range && Math.abs(off0 - (opt.center || 0)) > opt.range) return { ok: false, why: 'pair', corr: Math.round(Math.min(1, G.corr) * 100) / 100 };
    const rc = findClaps(ref.env, binS, { top: 40 }), cc = findClaps(cam.env, binS, { top: 40 }); let best = null;
    for (const r of rc) for (const c of cc) { if (r.decay > 0.35 || c.decay > 0.35 || r.ratio < 8 || c.ratio < 8) continue; const off = (cam.from + c.t) - (ref.from + r.t); if (Math.abs(off - off0) > 0.06) continue; const w = Math.min(r.score, c.score); if (!best || w > best.w) best = { w, r, c }; }
    if (best) { const rt = ref.from + peakTime(ref.samples, ref.rate, best.r.t, 0.012), ct = cam.from + peakTime(cam.samples, cam.rate, best.c.t, 0.012); return { ok: true, how: 'clap', offset_s: Math.round((ct - rt) * 1000) / 1000, corr: Math.round(Math.min(1, G.corr) * 100) / 100, refT: rt, camT: ct }; }
    const mid = ref.from + ref.env.length * binS * 0.5; return { ok: true, how: 'speech', offset_s: Math.round(off0 * 1000) / 1000, corr: Math.round(Math.min(1, G.corr) * 100) / 100, refT: mid, camT: mid + off0 };
  }
  /* 說人話：偏移 → 攝影機比錄音機早開／晚開多久 */
  function describe(off) { const a = Math.abs(off); return { dir: off > 0.0005 ? 'early' : off < -0.0005 ? 'late' : 'same', s: a }; }
  const api = { envelope, findClaps, shapeCorr, peakTime, snapClap, describe };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.SYNCALIGN = api;
})(typeof window !== 'undefined' ? window : this);
