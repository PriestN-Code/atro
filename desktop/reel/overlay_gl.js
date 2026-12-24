/* overlay_gl.js —— V2 以上疊加影像軌（A5 ②，D6 新檔）。
   N1：純函式（時間＋幾何），瀏覽器與 node 共用——跟 core/reel_layers.py 是同一份公式（tests/test_reel_layers.py 對拍）。
   N2：監視器 WebGL 疊加合成器 createGL（D1 路 A；畫在 .rm-box 裡 data-layer="monitor" 的 canvas，L2，Mac under＝影片在網頁底下、canvas 直接疊在影片上）。
       每一格的參數（frameGeom／frameAlpha／frameOf）跟輸出 reel_render.ov_chain 用的 reel_layers.ov_geom／ov_alpha 是同一組整數化規則（Python round＝四捨六入五成雙，這裡 pyRound 照做）：
       來源整數裁切 → 偶數寬高 → 旋轉外框（偶數）→ 外框左上角整數 → 不透明度×ffmpeg fade（65536//n）。shader 只做「取裁切那塊、轉、乘 alpha、premultiplied 疊」。
   window.ReelOverlay = { layout, anchorAt, absTimes, active, box, tfFromBox, srcCrop, rotBox, totalFrames, ovFrames, frameGeom, frameAlpha, frameOf, srcTime, snapIn, snapPad, createGL, TRACK_IDS, ANCHORS }
   - layout(story)：[{id, t, d}]——跟 store.layoutOf 一樣（片段長＝(out−in)/speed；dissolve 重疊 min(dur 或 0.3, 較短者×0.5)）
   - absTimes(story, doc)：{doc, moved:[id…]}；items 的 start_s 依 anchor 重算，anchor 的片段不在了＝用舊 start_s 改接到那時間的那段（moved 記下來給吐司）
   - box(tf, W, H, ar)：畫框在 W×H 畫面的 {x, y, w, h}（D5 錨點＋邊距；基準 1080×1920，大小以畫面寬為基準）
   - totalFrames(story, fps)／ovFrames(o, fps, total)：成片總格數、疊加片段的 {f0, nf}（reel_render 同算法）
   - frameOf(o, f, ctx)：成片第 f 格這個疊加片段要畫什麼（不在範圍＝null）：{k, ts（來源秒）, g（frameGeom）, alpha}
   - ovAudio(doc, story, fps, media)＝reel_layers.ov_audio：要混的疊加片段聲音；edlPieces／edlTrack／edlFill／edlGate／gateF／ovLanes：成片時間 → 監視器 EDL 聲音軌＋lavfi 閘門（Fable 難題 5）
   - createGL(canvas)：合成器；.frame({items, t, playing, fps, W, H, total, src(o)→{url, kind, sw, sh, fps}|null, top:{canvas, key}|null}) 畫一格（top＝字幕＋字卡，畫在所有疊加之上），回 {on, drawn, pending, missing}；.snapshot() 讀回；.idle() 停影片 */
(function (root) {
  'use strict';
  const TRACK_IDS = ['v2', 'v3', 'v4', 'v5'], ANCHORS = ['tl', 't', 'tr', 'l', 'c', 'r', 'bl', 'b', 'br'];
  /* H1（橫式）：版面座標畫布依輸出規格，全部 reel 模組讀這裡（canvas()）。直式／方形＝1080×1920（舊專案不變）、橫式＝短邊 1080（16:9＝1920×1080）。
     公式＝core/reel_text.py canvas_for（改一邊要改另一邊）。ar＝座標畫布寬高比（直式／方形一律 9/16，行為跟以前一字不差）。 */
  let BW = 1080, BH = 1920, AR = 9 / 16;
  const SUBS = [];
  function canvasFor(W, H) { return W > H ? [Math.floor(1080 * W / H + 0.5), 1080] : [1080, 1920]; }
  function setTarget(W, H) {
    W = +W > 0 ? +W : 1080; H = +H > 0 ? +H : 1920; const c = canvasFor(W, H); BW = c[0]; BH = c[1];
    AR = BW / BH; const cv = canvas(); for (const fn of SUBS) { try { fn(cv); } catch (e) {} } return cv;
  }
  function onCanvas(fn) { SUBS.push(fn); }
  function canvas() { return { w: BW, h: BH, ar: AR, land: BW > BH }; }
  const CROP_AR = { '1:1': 1, '9:16': 9 / 16, '16:9': 16 / 9, '4:5': 0.8 };   /* 'out'＝成片比例（監視器溶接第二路用，不存檔） */
  const r4 = v => Math.round(v * 1e4) / 1e4;
  const num = (v, d) => { const x = Number(v); return Number.isFinite(x) ? x : d; };
  const gapOf = c => { const g = num(c && c.gap_s, 0); return g > 1e-6 ? g : 0; };
  const clipDur = c => { const sp = num(c && c.speed, 1) || 1; return Math.max(0, (num(c && c.out_s, 0) - num(c && c.in_s, 0)) / sp); };
  function layout(story) {
    let pt = 0, pd = 0; return (story || []).map((c, i) => { const d = clipDur(c), tr = c && c.trans_in, g = gapOf(c); let ov = 0;   /* reelgap：gap_s＝這段前面的空白（第一段＝開頭留空）；有空白＝不溶接重疊（＝store.layoutOf） */
      if (i && !g && tr && tr.type === 'dissolve') { let td = num(tr.dur, 0.3); if (!(td > 0)) td = 0.3; ov = Math.max(0, Math.min(td, Math.min(pd, d) * 0.5)); }
      const t = i ? pt + pd - ov + g : g; pt = t; pd = d; return { id: String(c.id), t, d }; });
  }
  function anchorAt(L, t) {
    if (!L.length) return { clip: '', off: r4(t) }; let k = 0;
    for (let j = 0; j < L.length; j++) if (t + 1e-9 >= L[j].t) k = j;
    return { clip: L[k].id, off: r4(t - L[k].t) };
  }
  function absTimes(story, doc) {
    const L = layout(story), pos = {}; for (const o of L) pos[o.id] = o.t; const moved = [];
    const items = ((doc && doc.items) || []).map(x => { const y = Object.assign({}, x), a = Object.assign({}, y.anchor || {});
      if (Object.prototype.hasOwnProperty.call(pos, a.clip)) { y.start_s = r4(Math.max(0, pos[a.clip] + num(a.off, 0))); y.anchor = a; }
      else { if (a.clip) moved.push(y.id); y.anchor = anchorAt(L, num(y.start_s, 0)); }
      return y; });
    return { doc: Object.assign({}, doc || {}, { items }), moved };
  }
  function active(doc) {
    const hid = new Set(((doc && doc.tracks) || []).filter(t => t.hidden).map(t => t.id));
    return ((doc && doc.items) || []).filter(x => !hid.has(x.track) && x.dur > 0).sort((a, b) => (TRACK_IDS.indexOf(a.track) - TRACK_IDS.indexOf(b.track)) || (a.start_s - b.start_s) || String(a.id).localeCompare(String(b.id)));
  }
  function srcCrop(crop, sw, sh) {
    const c = crop || {}, asp = c.aspect === 'out' || (c.aspect && CROP_AR[c.aspect]) ? c.aspect : 'src', ar = asp === 'src' ? sw / sh : asp === 'out' ? AR : CROP_AR[asp], z = Math.min(8, Math.max(1, num(c.zoom, 1)));
    let w, h; if (sw / sh > ar) { h = sh; w = h * ar; } else { w = sw; h = w / ar; } w /= z; h /= z;
    const cx = Math.min(1, Math.max(0, num(c.cx, 0.5))), cy = Math.min(1, Math.max(0, num(c.cy, 0.5)));
    return { x: Math.min(Math.max(0, cx * sw - w / 2), sw - w), y: Math.min(Math.max(0, cy * sh - h / 2), sh - h), w, h };
  }
  function box(tf, W, H, ar) {
    tf = tf || {}; const a = ANCHORS.includes(tf.anchor) ? tf.anchor : 'c', s = W / BW, bw = num(tf.w, 1) * BW * s, bh = bw / Math.max(1e-6, ar), ax = num(tf.x, 0.5) * BW, ay = num(tf.y, 0.5) * BH;
    const x = a.includes('l') ? ax * s : a.includes('r') ? W - (BW - ax) * s - bw : W / 2 + (ax - BW / 2) * s - bw / 2;
    const y = a.includes('t') ? ay * s : a.includes('b') ? H - (BH - ay) * s - bh : H / 2 + (ay - BH / 2) * s - bh / 2;
    return { x, y, w: bw, h: bh };
  }
  function tfFromBox(anchor, x, y, bw, bh, W, H) {
    W = W || BW; H = H || BH; const s = W / BW, a = ANCHORS.includes(anchor) ? anchor : 'c';
    const ax = a.includes('l') ? x / s : a.includes('r') ? BW - (W - x - bw) / s : (x + bw / 2 - W / 2) / s + BW / 2;
    const ay = a.includes('t') ? y / s : a.includes('b') ? BH - (H - y - bh) / s : (y + bh / 2 - H / 2) / s + BH / 2;
    return { anchor: a, x: r4(ax / BW), y: r4(ay / BH), w: r4(bw / s / BW) };
  }
  function rotBox(w, h, deg) { const r = deg * Math.PI / 180, c = Math.abs(Math.cos(r)), s = Math.abs(Math.sin(r)); return { w: w * c + h * s, h: w * s + h * c }; }

  /* ---------- N2：一格的合成參數（reel_layers.ov_geom／ov_alpha 同一份；Python round 是五成雙） ---------- */
  function pyRound(v) { const f = Math.floor(v), d = v - f; if (d === 0.5) return f % 2 === 0 ? f : f + 1; return d < 0.5 ? f : f + 1; }
  function totalFrames(story, fps) {
    const segs = []; let cum = 0;
    for (const it of story || []) {   /* reelgap：時間軸秒（含開頭與中間空白；空白＝一段黑、後面那段的溶接當硬切），＝reel_layers.total_frames */
      const sp = Math.min(4, Math.max(0.25, num(it && it.speed, 1) || 1)), a = Number(it && it.in_s), b = Number(it && it.out_s); if (!Number.isFinite(a) || !Number.isFinite(b) || b <= a) continue;
      const g = gapOf(it); if (g) { const gf = pyRound((cum + g) * fps) - pyRound(cum * fps); cum += g; if (gf >= 1) segs.push({ nfr: gf, sec: g, tt: 'cut', tdur: 0 }); }
      const nfr = pyRound((cum + (b - a) / sp) * fps) - pyRound(cum * fps); cum += (b - a) / sp; if (nfr < 1) continue;
      const tr = it.trans_in && typeof it.trans_in === 'object' ? it.trans_in : {}; segs.push({ nfr, sec: (b - a) / sp, tt: g ? 'cut' : tr.type, tdur: Math.min(3, Math.max(0, num(tr.dur, 0.3))) });
    }
    let tot = 0; segs.forEach((s, j) => { let xf = 0; if (j && s.tt === 'dissolve') { const p = segs[j - 1]; let x = pyRound(Math.min(s.tdur, Number((Math.min(s.sec, p.sec) * 0.5).toFixed(3))) * fps); x = Math.min(x, s.nfr - 1, p.nfr - 1); if (x >= 1) xf = x; } tot += s.nfr - xf; });
    return tot;
  }
  function ovFrames(o, fps, total) { const st = num(o.start_s, 0), f0 = pyRound(st * fps), nf = pyRound((st + num(o.dur, 0)) * fps) - f0; return { f0, nf: Math.min(nf, total - f0) }; }
  const clampN = (v, d, lo, hi) => Math.min(hi, Math.max(lo, num(v, d)));

  /* ---------- pipshape：疊加形狀（= core/reel_shapes.py；有號距離場，框中心為原點、右／下為正、單位＝輸出像素；tests/test_shapes.py 對拍） ----------
     item.shape＝{k, r, bd:{w,c}, sh:{blur,dx,dy,op,c}, mask}（沒寫＝矩形）；尺寸都是「占框寬／框短邊的比例」。 */
  const SHAPES = ['rect', 'round', 'circle', 'pill', 'hex', 'star', 'heart', 'bubble', 'custom'];
  const hyp = Math.hypot, clamp01 = v => Math.min(1, Math.max(0, v)), sgn = v => v > 0 ? 1 : v < 0 ? -1 : 0;
  const colOk = (c, d) => typeof c === 'string' && /^#[0-9a-fA-F]{6}$/.test(c) ? c.toLowerCase() : d;
  function cleanShape(s) {
    if (!s || typeof s !== 'object' || Array.isArray(s)) return null;
    let k = SHAPES.includes(s.k) ? s.k : 'rect'; const mask = k === 'custom' ? String(s.mask || '').split(/[\\/]/).pop() : ''; if (k === 'custom' && !mask) k = 'rect';
    const out = { k }; if (k === 'round') out.r = Math.round(clampN(s.r, 0.2, 0, 0.5) * 1e3) / 1e3; if (mask) out.mask = mask;
    const bd = s.bd && typeof s.bd === 'object' ? s.bd : {}, bw = Math.round(clampN(bd.w, 0, 0, 0.15) * 1e4) / 1e4; if (bw > 0) out.bd = { w: bw, c: colOk(bd.c, '#ffffff') };
    const sh = s.sh && typeof s.sh === 'object' ? s.sh : {}, op = Math.round(clampN(sh.op, 0, 0, 1) * 1e3) / 1e3;
    if (op > 0) out.sh = { blur: Math.round(clampN(sh.blur, 0.04, 0, 0.3) * 1e4) / 1e4, dx: Math.round(clampN(sh.dx, 0, -0.3, 0.3) * 1e4) / 1e4, dy: Math.round(clampN(sh.dy, 0.03, -0.3, 0.3) * 1e4) / 1e4, op, c: colOk(sh.c, '#000000') };
    if (k === 'rect' && !out.bd && !out.sh) return null; return out;
  }
  const hasShape = s => !!s && ((s.k || 'rect') !== 'rect' || !!s.bd || !!s.sh);
  function shapePad(s, bw) { const sh = s && s.sh; if (!sh) return 0; return Math.ceil(((sh.blur + Math.max(Math.abs(sh.dx), Math.abs(sh.dy))) * bw) / 2 + 1) * 2; }
  const sdBox = (x, y, hx, hy) => { const qx = Math.abs(x) - hx, qy = Math.abs(y) - hy; return hyp(Math.max(qx, 0), Math.max(qy, 0)) + Math.min(Math.max(qx, qy), 0); };
  const sdRound = (x, y, hx, hy, rr) => { const qx = Math.abs(x) - (hx - rr), qy = Math.abs(y) - (hy - rr); return hyp(Math.max(qx, 0), Math.max(qy, 0)) + Math.min(Math.max(qx, qy), 0) - rr; };
  function sdTri(px, py, a, b, c) {
    const E = [[b[0] - a[0], b[1] - a[1]], [c[0] - b[0], c[1] - b[1]], [a[0] - c[0], a[1] - c[1]]], P = [a, b, c], sg = sgn(E[0][0] * E[2][1] - E[0][1] * E[2][0]); let bd = null, bs = 0;
    for (let i = 0; i < 3; i++) {
      const e = E[i], vx = px - P[i][0], vy = py - P[i][1], t = Math.min(1, Math.max(0, (vx * e[0] + vy * e[1]) / (e[0] * e[0] + e[1] * e[1]))), qx = vx - e[0] * t, qy = vy - e[1] * t, d = qx * qx + qy * qy, s = sg * (vx * e[1] - vy * e[0]);
      if (bd === null) { bd = d; bs = s; } else { bs = Math.min(bs, s); bd = Math.min(bd, d); }
    }
    return -Math.sqrt(bd) * sgn(bs);
  }
  function sdStar(x, y, r, rf) {
    const k1x = 0.809016994375, k1y = -0.587785252292, k2x = -k1x, k2y = k1y; x = Math.abs(x);
    let d = Math.max(k1x * x + k1y * y, 0) * 2; x -= d * k1x; y -= d * k1y; d = Math.max(k2x * x + k2y * y, 0) * 2; x -= d * k2x; y -= d * k2y; x = Math.abs(x); y -= r;
    const bax = rf * (-k1y), bay = rf * k1x - 1, h = Math.min(r, Math.max(0, (x * bax + y * bay) / (bax * bax + bay * bay)));
    return hyp(x - bax * h, y - bay * h) * sgn(y * bax - x * bay);
  }
  function sdHex(x, y, r) {
    const kx = -0.866025404, ky = 0.5, kz = 0.577350269; x = Math.abs(x); y = Math.abs(y); const d = Math.min(kx * x + ky * y, 0) * 2; x -= d * kx; y -= d * ky;
    x -= Math.min(kz * r, Math.max(-kz * r, x)); y -= r; return hyp(x, y) * sgn(y);
  }
  function sdHeart(x, y) {
    x = Math.abs(x); if (y + x > 1) return Math.sqrt((x - 0.25) * (x - 0.25) + (y - 0.75) * (y - 0.75)) - Math.SQRT2 / 4;
    const t = 0.5 * Math.max(x + y, 0), d1 = x * x + (y - 1) * (y - 1), d2 = (x - t) * (x - t) + (y - t) * (y - t); return Math.sqrt(Math.min(d1, d2)) * sgn(x - y);
  }
  /* 內建形狀 sd：w、h＝框寬高（像素）；x、y＝相對框中心的像素座標 */
  function shapeSd(s, w, h, x, y) {
    const k = (s && s.k) || 'rect', m = Math.min(w, h);
    if (k === 'round') return sdRound(x, y, w / 2, h / 2, Math.min(num(s.r, 0.2) * m, m / 2));
    if (k === 'pill') return sdRound(x, y, w / 2, h / 2, m / 2);
    if (k === 'circle') return hyp(x, y) - m / 2;
    if (k === 'hex') return sdHex(x, -y, 0.433 * m);
    if (k === 'star') { const r = 0.525 * m; return sdStar(x, -y + 0.0955 * r, r, 0.5); }
    if (k === 'heart') { const sc = m / 1.22; return sdHeart(x / sc, 0.5517 - y / sc) * sc; }
    if (k === 'bubble') { const hb = 0.8 * h, body = sdRound(x, y + 0.1 * h, w / 2, hb / 2, 0.18 * Math.min(w, hb)), yb = -h / 2 + hb - 0.02 * h; return Math.min(body, sdTri(x, y, [-0.30 * w, yb], [-0.12 * w, yb], [-0.34 * w, h / 2])); }
    return sdBox(x, y, w / 2, h / 2);
  }
  function cleanTf(tf) { tf = tf || {}; const r2 = v => Math.round(v * 100) / 100; return { anchor: ANCHORS.includes(tf.anchor) ? tf.anchor : 'c', x: r4(clampN(tf.x, 0.5, -1, 2)), y: r4(clampN(tf.y, 0.5, -1, 2)), w: r4(clampN(tf.w, 1, 0.02, 4)), rot: r2((((clampN(tf.rot, 0, -3600, 3600) + 180) % 360) + 360) % 360 - 180), opacity: Math.round(clampN(tf.opacity, 1, 0, 1) * 1000) / 1000 }; }   /* = reel_layers.clean_tf（輸出讀的是存檔清過的值；監視器讀記憶體裡的值，先清一樣的） */
  function cleanCrop(c) { c = c || {}; return { cx: r4(clampN(c.cx, 0.5, 0, 1)), cy: r4(clampN(c.cy, 0.5, 0, 1)), zoom: r4(clampN(c.zoom, 1, 1, 8)), aspect: c.aspect && (CROP_AR[c.aspect] || c.aspect === 'src') ? c.aspect : 'src' }; }
  function frameGeom(o0, W, H, sw, sh, FPS_ARG) {
    const o = Object.assign({}, o0, { tf: cleanTf(o0.tf), crop: cleanCrop(o0.crop) });
    const c = srcCrop(o.crop, sw, sh); let cw = Math.max(2, pyRound(c.w)), ch = Math.max(2, pyRound(c.h)); const cx = Math.min(Math.max(0, pyRound(c.x)), sw - cw), cy = Math.min(Math.max(0, pyRound(c.y)), sh - ch);
    const b = box(o.tf, W, H, cw / ch), bw = Math.max(2, pyRound(b.w / 2) * 2), bh = Math.max(2, pyRound(b.h / 2) * 2);
    const tf = o.tf, fd = o.fade || {}, op0 = tf.opacity, pad = shapePad(cleanShape(o.shape), bw); let rot = num(tf.rot, 0), rw = bw + 2 * pad, rh = bh + 2 * pad;   /* pipshape：陰影外擴（沒陰影＝0） */
    if (Math.abs(rot) >= 0.01) { const r = rotBox(rw, rh, rot); rw = Math.ceil(r.w / 2) * 2; rh = Math.ceil(r.h / 2) * 2; } else rot = 0;
    return { crop: [cx, cy, cw, ch], bw, bh, pad, rw, rh, x: pyRound(b.x + b.w / 2 - rw / 2), y: pyRound(b.y + b.h / 2 - rh / 2), rot, op: op0 < 0.999 ? op0 : 1, fi: pyRound(num(fd.in, 0) * FPS_ARG), fo: pyRound(num(fd.out, 0) * FPS_ARG) };
  }
  /* alpha2：疊加關鍵影格（= reel_layers.KF_OV／tf_at；補間＝reel_text.kf_eval＝tlshared KF.eval，這裡抄一份讓 node 也能單獨 require） */
  const KF_Q = { x: 1e4, y: 1e4, w: 1e4, rot: 100, opacity: 1000 };
  const KF_OV = { x: [-1, 2], y: [-1, 2], w: [0.02, 4], rot: [-720, 720], opacity: [0, 1] };
  function kfEase(e, u) { return e === 'linear' ? u : e === 'in' ? u * u : e === 'out' ? u * (2 - u) : u * u * (3 - 2 * u); }
  function kfEval(L, t, fb) {
    if (!L || !L.length) return fb; if (t <= L[0].t) return +L[0].v; const n = L.length; if (t >= L[n - 1].t) return +L[n - 1].v;
    let i = 0; while (i < n - 2 && t >= L[i + 1].t) i++; const a = L[i], b = L[i + 1], d = b.t - a.t; if (!(d > 1e-9)) return +b.v;
    return +a.v + (+b.v - +a.v) * kfEase(a.ease, (t - a.t) / d);
  }
  function tfAt(o, k, fps) {   /* 第 k 格的 tf（= reel_layers.tf_at：補間 → 夾範圍 → cleanTf） */
    const tf = cleanTf(o.tf), kf = o.kf; if (!kf) return tf; const u = k / fps;
    for (const p in KF_OV) if (kf[p] && kf[p].length) { const m = KF_Q[p]; tf[p] = Math.floor(Math.min(KF_OV[p][1], Math.max(KF_OV[p][0], kfEval(kf[p], u, tf[p]))) * m + 0.5) / m; }   /* 先量化（= Python 同式），cleanTf 再捨才不會在 .5 兩邊捨法不同 */
    return cleanTf(tf);
  }
  function frameGeomAt(o, k, W, H, sw, sh, fps) { return o.kf ? frameGeom(Object.assign({}, o, { tf: tfAt(o, k, fps) }), W, H, sw, sh, fps) : frameGeom(o, W, H, sw, sh, fps); }   /* = reel_layers.ov_geom_at */
  /* alpha2：邊緣（= reel_layers.edge_premul）與混合模式（D7；沒寫＝正常） */
  const BLENDS = ['screen', 'multiply', 'lighten'];
  function edgePremul(o, mediaPremul) { return o.edge === 'premul' || (o.edge === 'auto' && !!mediaPremul); }
  const FADE_ONE = 65536;
  function frameAlpha(g, k, nf) {   /* = reel_layers.ov_alpha：不透明度×ffmpeg fade（alpha=1）係數（fade_per_frame＝65536//n） */
    let a = g.op; if (g.fi > 0 && k < g.fi) a *= Math.min(FADE_ONE - 1, k * Math.floor(FADE_ONE / g.fi)) / FADE_ONE;
    const s = Math.max(0, nf - g.fo); if (g.fo > 0 && k >= s) a *= (FADE_ONE - 1 - Math.min(FADE_ONE - 1, (k - s) * Math.floor(FADE_ONE / g.fo))) / FADE_ONE; return a;
  }
  /* 時間軸時間 → 來源格線上的入點（唯一的 JS 實作；跟 core/common.py snap_in 同算法〔Python round＝銀行家捨入〕，tests/test_snap_in.py 對拍）。監視器 EDL（monitor.js gridIn）、疊加 srcTime 都呼叫它 */
  function snapIn(a, fps) { return fps > 0 ? pyRound(a * fps) / fps : a; }
  function snapPad(fps) { return fps > 0 ? 0.25 / fps : 0; }   /* EDL／ffmpeg -ss 起點取「對齊入點 −1/4 格」（同 common.snap_ss） */
  /* 第 k 格要的來源秒：輸出是 -ss 對齊後入點−1/4 格（解到那之後第一格＝第 N 格當 0）→ setpts/speed → fps（取最近的格）。
     <video> 顯示「pts ≤ currentTime 的最後一格」→ 要的格＝第一格 p0 + k×speed/fps，再加半個來源格（取最近）。來源格率未知／VFR＝用 in_s 當 p0（±1 來源格） */
  function srcTime(o, k, fps, srcFps) {
    const sp = num(o.speed, 1) || 1, a = num(o.in_s, 0), sf = srcFps > 1 ? srcFps : 0, p0 = snapIn(a, sf);
    return p0 + k * sp / fps + (sf ? 0.5 / sf : 0.5 * sp / fps) - 1e-4;
  }
  /* ---------- Fable 難題 5：疊加片段的聲音交給 mpv 混（監視器 EDL 多帶聲音軌、lavfi-complex amix；主時鐘仍只有 mpv）----------
     ovAudio＝reel_layers.ov_audio（輸出 reel_render.ov_audio 用的同一份規則：起點／長度整格、D4 沒打開＝靜音、不是有聲音的影片＝略過；tests/test_reel_ov_audio.py 對拍）。
     media(o)→素材（{kind, has_audio, abs}）；不給＝不查素材（對拍用）。 */
  function ovAudio(doc, story, fps, media) {
    const tot = totalFrames(story, fps), out = [];
    for (const o of active(absTimes(story, doc).doc)) {
      if (o.mute !== false) continue; const m = media ? media(o) : null; if (media && !(m && m.kind === 'video' && m.has_audio !== false && m.abs)) continue;
      const r = ovFrames(o, fps, tot); if (r.f0 >= tot || r.nf < 1) continue; const fd = o.fade || {};
      const a = { id: o.id, start_s: r.f0 / fps, dur: r.nf / fps, in_s: num(o.in_s, 0) || 0, speed: num(o.speed, 1) || 1, gain_db: num(o.gain_db, 0) || 0, fade_in: num(fd.in, 0) || 0, fade_out: num(fd.out, 0) || 0 };
      if (m) { a.file = m.abs; a.fdur = +m.dur || 0; } out.push(a);
    }
    return out;
  }
  /* 成片時間 → EDL 時間：segs＝EDL 段表 [{a（EDL 秒）, len, t（成片秒）, sp, cv（變速曲線）}]，list＝[{f, t0（成片秒）, a0（來源秒）, n}] → [{at（EDL 秒）, f, p（來源秒）, n}]。
     只放等速段（變速／曲線段 mpv 整條一起變速＝聲音會被拉長 → 留靜音，預覽檔做好再換）；溶接重疊的那一小段會重複一點點（同 fix87 旁白墊檔）。 */
  function edlPieces(segs, list) {
    const P = [];
    for (const g of segs || []) { if (g.sp !== 1 || g.cv) continue; for (const v of list || []) { const s0 = Math.max(g.t, v.t0), s1 = Math.min(g.t + g.len, v.t0 + v.n); if (s1 - s0 > 1e-3) P.push({ at: g.a + s0 - g.t, f: v.f, p: v.a0 + s0 - v.t0, n: s1 - s0 }); } }
    return P.sort((x, y) => x.at - y.at);
  }
  /* 一條連續的 EDL 聲音軌（總長 total）：[{f, p, n} | {sil}]；後一段蓋到前一段＝從蓋到處開始 */
  function edlTrack(P, total) {
    const out = []; let t = 0;
    for (const q of P || []) { const skip = Math.max(0, t - q.at), n = Math.min(q.n - skip, total - q.at - skip); if (n <= 1e-3) continue; if (q.at + skip - t > 1e-3) out.push({ sil: q.at + skip - t }); out.push({ f: q.f, p: q.p + skip, n }); t = q.at + skip + n; }
    if (total - t > 1e-3) out.push({ sil: total - t }); return out;
  }
  /* 空白不放靜音檔，改用同一道的素材自己填、再由 lavfi-complex 的閘門（gateF）歸零（ovaud 實測：靜音段跟素材的取樣格式／聲道／取樣率任何一項不同，
     mpv 每到「靜音↔素材」交界就把整張 lavfi-complex 重建，所有混在一起的聲音（含 V1 原音）一起偏 10～20 ms、甚至整段消失；同檔＝同格式＝不重建）。
     f／fdur＝填空用的檔與它的長度（每塊取 0.5 秒起、不超過檔尾前 0.1 秒：AAC mp4 的段起點 <0.1 秒 mpv 會整段晚 1024 樣本以上、之後同檔的段也一直帶著，gotchas ovaud）；
     不知道長度（或太短）＝照舊留 {sil}。回 [{f, p, n, fill?} | {sil}] */
  function edlFill(T, f, fdur) {
    const P0 = 0.5, k = (+fdur || 0) - P0 - 0.1; if (!f || !(k > 0.2)) return T;
    const out = []; for (const x of T || []) { if (!x.sil) { out.push(x); continue; } let n = x.sil; while (n > 1e-3) { const q = Math.min(k, n); out.push({ f, p: P0, n: q, fill: true }); n -= q; } }
    return out;
  }
  /* 閘門：一條 EDL 聲音軌（edlTrack／edlFill 的結果）裡「真的要聽」的 EDL 秒區間（相鄰的併起來）→ [[a, b]] */
  function edlGate(T) {
    const G = []; let t = 0;
    for (const x of T || []) { const n = x.sil != null ? x.sil : x.n; if (!x.sil && !x.fill) { if (G.length && t - G[G.length - 1][1] < 1e-6) G[G.length - 1][1] = t + n; else G.push([t, t + n]); } t += n; }
    return G;
  }
  /* 閘門濾鏡（lavfi-complex 一條輸入）：aeval 逐樣本乘 0／1（t＝播放時間軸秒＝EDL 秒，拖動後照樣對；volume enable 是逐「聲音格」約 21 ms，不夠準） */
  const gateF = G => (G || []).length ? "aeval='val(ch)*(" + G.map(g => 'gte(t,' + g[0].toFixed(4) + ')*lt(t,' + g[1].toFixed(4) + ')').join('+') + ")':c=same" : 'volume=0';
  /* 疊加片段分道（同一道不重疊、同一個檔＝空白用它自己填；成片時間先到先排）：每道＝一條 EDL 聲音軌。變速的疊加（speed≠1）EDL 放不了 → 不放（預覽檔照輸出 atempo） */
  function ovLanes(list) {
    const L = [], end = [], fl = [];
    for (const o of (list || []).filter(x => x.speed === 1).sort((x, y) => x.start_s - y.start_s || String(x.id).localeCompare(String(y.id)))) {
      let k = end.findIndex((e, i) => e <= o.start_s + 1e-6 && fl[i] === o.file); if (k < 0) { k = L.length; L.push([]); end.push(0); fl.push(o.file); }
      L[k].push({ f: o.file, t0: o.start_s, a0: o.in_s, n: o.dur, id: o.id, fdur: o.fdur }); end[k] = o.start_s + o.dur;
    }
    return L;
  }
  /* edl2 ①：溶接的第二路（monitor.js xfItems 做的臨時項目，xf＝{n: 重疊格數, tail}）。輸出 xfade=fade 的重疊第 k 格＝A×(1−k/n)＋B×(k/n)（編碼值線性，實測亮度差 ≤1～2 階）
     → 後一段以不透明度 k/n 疊在 mpv（還在播前一段）上；重疊結束後 mpv 才切到後一段，這層再用 tail 格淡掉（播放中 <video> 跟 mpv 差 1～2 格，硬收會閃一格前一段） */
  function xfAlpha(xf, k) { return k < xf.n ? k / xf.n : 1 - (k - xf.n + 1) / ((xf.tail || 0) + 1); }
  function loopT(ts, len) { return len > 0 ? ((ts % len) + len) % len : ts; }   /* alpha1：動圖循環的來源秒 */
  function frameOf(o, f, ctx) {   /* ctx：{fps, W, H, total, sw, sh, srcFps} */
    const fr = ovFrames(o, ctx.fps, ctx.total), k = f - fr.f0; if (fr.nf < 1 || k < 0 || k >= fr.nf) return null;
    const g = frameGeomAt(o, k, ctx.W, ctx.H, ctx.sw, ctx.sh, ctx.fps); return { k, f0: fr.f0, nf: fr.nf, ts: srcTime(o, k, ctx.fps, ctx.srcFps), g, alpha: o.xf ? xfAlpha(o.xf, k) : frameAlpha(g, k, fr.nf) };
  }

  /* ---------- N2：WebGL2 合成器（只在瀏覽器） ----------
     一個疊加片段＝一個四邊形：中心 (x+rw/2, y+rh/2)、大小 bw×bh、順時針轉 rot 度（ffmpeg rotate 同向）、取來源裁切那塊（線性取樣，夾在裁切內不滲邊）。
     邊緣覆蓋率在 shader 裡算（像素中心到框邊的距離＋0.5，夾 0～1）：沒旋轉時框邊是整數＝跟輸出一樣硬邊；旋轉時近似 ffmpeg rotate 的雙線性邊。
     輸出 premultiplied（canvas 預設），層與層 ONE／ONE_MINUS_SRC_ALPHA 疊＝ffmpeg overlay 的 normal（YUV 與 RGB 是仿射關係，混色結果相同；差別只在 4:2:0 色度）。
     影片來源：每個片段一個 muted <video>（代理檔優先）；暫停＝跳到要的那格（seeked 後再畫、pending）；播放＝跟著播（playbackRate＝speed），偏差 >3 格才重新對位。 */
  const VS = `#version 300 es
in vec2 a; uniform vec2 uC, uQ, uV; uniform float uR, uP; out vec2 vL;
void main(){ vec2 l = a * (uQ + 2.0 * uP); float c = cos(uR), s = sin(uR); vec2 p = vec2(l.x * c - l.y * s, l.x * s + l.y * c) + uC; vL = l; gl_Position = vec4(p.x / uV.x * 2.0 - 1.0, 1.0 - p.y / uV.y * 2.0, 0.0, 1.0); }`;
  /* pipshape：uSk＝形狀（0 無＝舊的矩形硬邊；1 矩形 2 圓角 3 圓 4 膠囊 5 六角 6 星 7 愛心 8 對話框 9 自訂）；sd 公式＝shapeSd／reel_shapes.sd_builtin（單位＝輸出像素，uSc＝畫布像素／輸出像素）；
     uBd＝(邊框寬占框寬, 色 rgb)；uSh＝(模糊, dx, dy, op)（占框寬）＋uShC 色；自訂＝uMk（遮罩）／uSd（距離圖）貼圖 */
  const FS = `#version 300 es
precision highp float; in vec2 vL; uniform sampler2D uT, uMk, uSd; uniform vec4 uK, uBd, uSh; uniform vec2 uS, uH; uniform vec3 uShC; uniform float uA, uM, uSc, uSr; uniform int uB, uSk; out vec4 o;
float sdBox(vec2 p, vec2 b){ vec2 q = abs(p) - b; return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0); }
float sdRound(vec2 p, vec2 b, float r){ vec2 q = abs(p) - (b - r); return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r; }
float sdTri(vec2 p, vec2 a, vec2 b, vec2 c){ vec2 e0 = b - a, e1 = c - b, e2 = a - c, v0 = p - a, v1 = p - b, v2 = p - c;
  vec2 q0 = v0 - e0 * clamp(dot(v0, e0) / dot(e0, e0), 0.0, 1.0), q1 = v1 - e1 * clamp(dot(v1, e1) / dot(e1, e1), 0.0, 1.0), q2 = v2 - e2 * clamp(dot(v2, e2) / dot(e2, e2), 0.0, 1.0);
  float s = sign(e0.x * e2.y - e0.y * e2.x);
  vec2 d = min(min(vec2(dot(q0, q0), s * (v0.x * e0.y - v0.y * e0.x)), vec2(dot(q1, q1), s * (v1.x * e1.y - v1.y * e1.x))), vec2(dot(q2, q2), s * (v2.x * e2.y - v2.y * e2.x))); return -sqrt(d.x) * sign(d.y); }
float sdStar(vec2 p, float r, float rf){ const vec2 k1 = vec2(0.809016994375, -0.587785252292); vec2 k2 = vec2(-k1.x, k1.y); p.x = abs(p.x); p -= 2.0 * max(dot(k1, p), 0.0) * k1; p -= 2.0 * max(dot(k2, p), 0.0) * k2; p.x = abs(p.x); p.y -= r;
  vec2 ba = rf * vec2(-k1.y, k1.x) - vec2(0.0, 1.0); float h = clamp(dot(p, ba) / dot(ba, ba), 0.0, r); return length(p - ba * h) * sign(p.y * ba.x - p.x * ba.y); }
float sdHex(vec2 p, float r){ const vec3 k = vec3(-0.866025404, 0.5, 0.577350269); p = abs(p); p -= 2.0 * min(dot(k.xy, p), 0.0) * k.xy; p -= vec2(clamp(p.x, -k.z * r, k.z * r), r); return length(p) * sign(p.y); }
float sdHeart(vec2 p){ p.x = abs(p.x); if (p.y + p.x > 1.0) return sqrt(dot(p - vec2(0.25, 0.75), p - vec2(0.25, 0.75))) - 0.35355339059;
  float t = 0.5 * max(p.x + p.y, 0.0); vec2 u = p - vec2(0.0, 1.0), v = p - vec2(t); return sqrt(min(dot(u, u), dot(v, v))) * sign(p.x - p.y); }
float sdShape(vec2 p, vec2 wh){ float m = min(wh.x, wh.y);
  if (uSk == 2) return sdRound(p, wh * 0.5, min(uSr * m, m * 0.5)); if (uSk == 4) return sdRound(p, wh * 0.5, m * 0.5); if (uSk == 3) return length(p) - m * 0.5;
  if (uSk == 5) return sdHex(vec2(p.x, -p.y), 0.433 * m); if (uSk == 6){ float r = 0.525 * m; return sdStar(vec2(p.x, -p.y + 0.0955 * r), r, 0.5); }
  if (uSk == 7){ float sc = m / 1.22; return sdHeart(vec2(p.x / sc, 0.5517 - p.y / sc)) * sc; }
  if (uSk == 8){ float hb = 0.8 * wh.y, yb = -wh.y * 0.5 + hb - 0.02 * wh.y; float body = sdRound(vec2(p.x, p.y + 0.1 * wh.y), vec2(wh.x * 0.5, hb * 0.5), 0.18 * min(wh.x, hb));
    return min(body, sdTri(p, vec2(-0.30 * wh.x, yb), vec2(-0.12 * wh.x, yb), vec2(-0.34 * wh.x, wh.y * 0.5))); }
  return sdBox(p, wh * 0.5); }
float sdAt(vec2 p, vec2 wh){ if (uSk != 9) return sdShape(p, wh); vec2 cp = clamp(p, -wh * 0.5, wh * 0.5); float n = texture(uSd, (cp + wh * 0.5) / wh).r; return (n - 0.5) * 2.0 * 0.25 * sqrt(wh.x * wh.y) + length(p - cp); }
void main(){ vec2 uv = vL / uS + 0.5; vec2 tc = clamp(uK.xy + uv * uK.zw, uK.xy + uH, uK.xy + uK.zw - uH); vec4 c = texture(uT, tc);
  if (uM > 0.5) c.rgb = c.a > 0.0 ? min(c.rgb / c.a, vec3(1.0)) : vec3(0.0);
  float lu = dot(c.rgb, vec3(0.2126, 0.7152, 0.0722)); vec3 rgb = c.rgb; float ca = c.a;
  if (uSk == 0){ vec2 d = uS * 0.5 - abs(vL); float cov = clamp(min(d.x, d.y) + 0.5, 0.0, 1.0); float al = ca * uA * cov;
    if (uB == 1) al *= lu; else if (uB == 2) { al *= 1.0 - lu; rgb = vec3(0.0); }
    o = vec4(rgb * al, al); return; }
  vec2 wh = uS / uSc, p = vL / uSc; float sd = sdAt(p, wh);
  float cov = uSk == 9 ? clamp(texture(uMk, uv).r, 0.0, 1.0) : clamp(0.5 - sd * uSc, 0.0, 1.0);
  if (uB == 1) ca *= lu; else if (uB == 2) { ca *= 1.0 - lu; rgb = vec3(0.0); }
  float ia = ca * cov; vec4 acc = vec4(0.0);
  if (uSh.w > 0.0){ float t = max(uSh.x * wh.x, 0.5); float e = clamp((sdAt(p - uSh.yz * wh.x, wh) + t) / (2.0 * t), 0.0, 1.0); float sa = uSh.w * (1.0 - e * e * (3.0 - 2.0 * e)); acc = vec4(uShC * sa, sa); }
  acc = vec4(rgb * ia, ia) + acc * (1.0 - ia);
  if (uBd.x > 0.0){ float ra = cov * clamp(sd + uBd.x * wh.x + 0.5, 0.0, 1.0); acc = vec4(uBd.yzw * ra, ra) + acc * (1.0 - ra); }
  o = acc * uA; }`;
  /* alpha2：uM＝預乘素材（先除 alpha 還原 straight＝輸出 geq）；uB＝混合模式近似（D3 甲：WebGL 讀不到 mpv 的畫面，只能改自己的顏色／alpha）——
     1＝濾色／變亮：顏色照放、alpha×亮度（灰階素材的濾色完全正確）；2＝色彩增值：黑、alpha×(1−亮度)（灰階素材完全正確）；彩色素材是近似，右欄標「監視器為近似，輸出準確」 */
  const BLEND_GL = { screen: 1, lighten: 1, multiply: 2 };
  function createGL(canvas) {
    const gl = canvas && canvas.getContext && canvas.getContext('webgl2', { alpha: true, premultipliedAlpha: true, antialias: false, depth: false, stencil: false, preserveDrawingBuffer: false });
    if (!gl) return null;
    const sh = (t, src) => { const x = gl.createShader(t); gl.shaderSource(x, src); gl.compileShader(x); if (!gl.getShaderParameter(x, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(x)); return x; };
    const pg = gl.createProgram(); gl.attachShader(pg, sh(gl.VERTEX_SHADER, VS)); gl.attachShader(pg, sh(gl.FRAGMENT_SHADER, FS)); gl.linkProgram(pg); if (!gl.getProgramParameter(pg, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(pg));
    const U = {}; for (const n of ['uC', 'uS', 'uQ', 'uV', 'uR', 'uP', 'uT', 'uK', 'uH', 'uA', 'uM', 'uB', 'uMk', 'uSd', 'uBd', 'uSh', 'uShC', 'uSc', 'uSr', 'uSk']) U[n] = gl.getUniformLocation(pg, n);
    const vb = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, vb); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-0.5, -0.5, 0.5, -0.5, -0.5, 0.5, 0.5, 0.5]), gl.STATIC_DRAW);
    const vao = gl.createVertexArray(); gl.bindVertexArray(vao); const al = gl.getAttribLocation(pg, 'a'); gl.enableVertexAttribArray(al); gl.vertexAttribPointer(al, 2, gl.FLOAT, false, 0, 0);
    const S = new Map();   /* 片段 id → {url, kind, el, tex, w, h, ok, err, up（已上傳的格）} */
    let kickFn = null, last = null; const TT = {};   /* TT＝最上層文字貼圖（CAP） */
    function srcFor(o, info) {
      const urls = info.urls || [info.url]; let x = S.get(o.id); if (x && x.key !== urls.join('\n')) { drop(o.id); x = null; } if (x) return x;
      x = { key: urls.join('\n'), urls, ui: 0, url: urls[0], kind: info.kind, el: null, tex: gl.createTexture(), w: 0, h: 0, ok: false, err: false, up: null }; S.set(o.id, x);
      gl.bindTexture(gl.TEXTURE_2D, x.tex); for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
      const kick = () => { if (kickFn) kickFn(); };
      if (info.kind === 'image') { const im = new Image(); im.decoding = 'async'; im.onload = () => { x.ok = true; x.w = im.naturalWidth; x.h = im.naturalHeight; x.up = null; kick(); }; im.onerror = () => { x.err = true; kick(); }; im.src = x.url; x.el = im; }
      else { const v = document.createElement('video'); v.muted = true; v.defaultMuted = true; v.playsInline = true; v.preload = 'auto'; v.disablePictureInPicture = true; v.loop = !!info.loop;
        v.addEventListener('loadeddata', () => { x.ok = true; x.w = v.videoWidth; x.h = v.videoHeight; kick(); }); v.addEventListener('seeked', kick); v.addEventListener('error', () => { if (x.ui + 1 < x.urls.length) { x.ui++; x.url = x.urls[x.ui]; x.ok = false; v.src = x.url; return; } x.err = true; kick(); }); v.src = x.url; x.el = v; }   /* 解不了＝換下一個（疊加代理 → 一般代理 → 原檔） */
      return x;
    }
    /* pipshape：自訂遮罩貼圖（遮罩圖＋距離圖，檔在 專案檔/遮罩/；a.mask(o)→{url, sdf}） */
    const MT = new Map();
    const dum = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, dum); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array([255, 255, 255, 255]));
    function maskFor(info) {
      const key = info.url + '\n' + info.sdf; let m = MT.get(key); if (m) return m;
      m = { ok: 0, err: false, mk: gl.createTexture(), sd: gl.createTexture() }; MT.set(key, m);
      const ld = (url, tex) => { const im = new Image(); im.decoding = 'async'; im.onload = () => { gl.bindTexture(gl.TEXTURE_2D, tex); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false); gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, im);
          for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v); m.ok++; if (kickFn) kickFn(); }; im.onerror = () => { m.err = true; if (kickFn) kickFn(); }; im.src = url; };
      ld(info.url, m.mk); ld(info.sdf, m.sd); return m;
    }
    function drop(id) { const x = S.get(id); if (!x) return; try { if (x.kind !== 'image') { x.el.pause(); x.el.removeAttribute('src'); x.el.load(); } } catch (e) {} gl.deleteTexture(x.tex); S.delete(id); }
    function upload(x, key) { if (x.up === key) return; gl.bindTexture(gl.TEXTURE_2D, x.tex); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false); gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, x.el); x.up = key; if (x.kind !== 'image') { x.w = x.el.videoWidth || x.w; x.h = x.el.videoHeight || x.h; } }
    /* 影片跟時間：回 true＝這格可以畫（已在要的那格／播放中） */
    function syncVideo(x, want, playing, rate, fps) {
      const v = x.el; if (!x.ok || v.readyState < 2) { if (v.readyState >= 1 && !v.seeking && Math.abs(v.currentTime - want) > 1e-3) v.currentTime = want; return false; }
      if (playing) { v.playbackRate = Math.max(0.0625, Math.min(16, rate)); if (v.paused) { v.currentTime = want; v.play().catch(e => { x.perr = String(e && e.name || e); }); } else if (Math.abs(v.currentTime - want) > Math.max(0.12, 3 / fps) && !v.seeking) v.currentTime = want; return !v.seeking; }
      if (!v.paused) v.pause(); if (v.seeking) return false;
      if (Math.abs(v.currentTime - want) > 1e-3) { v.currentTime = want; return false; } return true;
    }
    function frame(a) {
      const W = a.W, H = a.H, f = Math.floor(a.t * a.fps + 0.01), cw = canvas.width, ch = canvas.height, sc = cw / W; const drawn = [], seen = new Set(); let pending = false, missing = 0;
      const list = [];
      for (const o of a.items) {
        const ff = ovFrames(o, a.fps, a.total); if (f < ff.f0 - 2 * a.fps || f >= ff.f0 + ff.nf + a.fps) continue;   /* 只留播放頭附近的來源（前 2 秒先載、後 1 秒才收），長片不會開一堆 <video> */
        const info = a.src(o); seen.add(o.id); if (!info) { if (frameOf(o, f, { fps: a.fps, W, H, total: a.total, sw: 2, sh: 2 })) missing++; continue; }
        const fr = frameOf(o, f, { fps: a.fps, W, H, total: a.total, sw: info.sw, sh: info.sh, srcFps: info.fps });
        if (fr && info.loop > 0) fr.ts = loopT(fr.ts, info.loop);   /* alpha1：動圖循環（＝輸出 -stream_loop） */
        if (fr && info.off) fr.ts = Math.max(0, fr.ts - info.off);   /* proxy2：片段代理檔的 0 秒＝原檔 off 秒 */
        const x = srcFor(o, info);
        if (!fr) { if (x.kind !== 'image' && x.el && !x.el.paused) x.el.pause(); const ff = ovFrames(o, a.fps, a.total); if (x.kind !== 'image' && x.ok && f < ff.f0 && ff.f0 - f < a.fps && !x.el.seeking) { const w0 = Math.max(0, srcTime(o, 0, a.fps, info.fps) - (info.off || 0)); if (Math.abs(x.el.currentTime - w0) > 1e-3) x.el.currentTime = w0; } continue; }   /* 快到了：先跳到第一格等著（不黑一格） */
        if (x.err) { missing++; continue; }
        let ready = x.ok; if (x.kind !== 'image') ready = syncVideo(x, fr.ts, a.playing, (num(o.speed, 1) || 1) * (a.rate || 1), a.fps) && ready;
        if (!ready) { pending = true; if (x.up == null) continue; } else upload(x, x.kind === 'image' ? 'img' : (a.playing ? 'p' + performance.now() : 't' + fr.ts.toFixed(4)));
        list.push({ o, fr, x });
      }
      for (const id of [...S.keys()]) if (!seen.has(id)) drop(id);
      gl.viewport(0, 0, cw, ch); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT);
      const top = a.top && a.top.canvas && a.top.canvas.width === cw && a.top.canvas.height === ch ? a.top : null;
      if (list.length || top) { gl.useProgram(pg); gl.bindVertexArray(vao); gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); gl.uniform2f(U.uV, cw, ch); gl.uniform1i(U.uT, 0); gl.activeTexture(gl.TEXTURE0); }
      if (list.length) { gl.uniform1i(U.uMk, 1); gl.uniform1i(U.uSd, 2); for (const u of [1, 2]) { gl.activeTexture(gl.TEXTURE0 + u); gl.bindTexture(gl.TEXTURE_2D, dum); } gl.activeTexture(gl.TEXTURE0); }
      for (const { o, fr, x } of list) {
        const g = fr.g, iw = x.w || 1, ih = x.h || 1, sw = a.src(o).sw, shh = a.src(o).sh;   /* 裁切以「轉正後來源 sw×sh」算 → 換成貼圖正規化座標（代理檔解析度不同也對） */
        const SP = cleanShape(o.shape), SK = SP ? SHAPES.indexOf(SP.k) + 1 : 0; let mt = null;   /* pipshape：uSk 0＝無形狀（舊路徑）；1～9＝SHAPES 順序 */
        if (SP && SP.k === 'custom') { const mi = a.mask ? a.mask(o) : null; mt = mi ? maskFor(mi) : null; if (!mt || mt.err) { missing++; continue; } if (mt.ok < 2) { pending = true; continue; } }
        gl.bindTexture(gl.TEXTURE_2D, x.tex); gl.uniform2f(U.uC, (g.x + g.rw / 2) * sc, (g.y + g.rh / 2) * sc); gl.uniform2f(U.uS, g.bw * sc, g.bh * sc); gl.uniform2f(U.uQ, (g.bw + 2 * (g.pad || 0)) * sc, (g.bh + 2 * (g.pad || 0)) * sc); gl.uniform1f(U.uR, g.rot * Math.PI / 180); gl.uniform1f(U.uP, 1.5);
        gl.uniform1i(U.uSk, SK); gl.uniform1f(U.uSc, sc);
        if (SK) {
          gl.uniform1f(U.uSr, SP.r != null ? SP.r : 0.2); const bd = SP.bd, sh = SP.sh, hx = c => [1, 3, 5].map(i => parseInt(c.slice(i, i + 2), 16) / 255);
          gl.uniform4f(U.uBd, bd ? bd.w : 0, ...(bd ? hx(bd.c) : [0, 0, 0])); gl.uniform4f(U.uSh, sh ? sh.blur : 0, sh ? sh.dx : 0, sh ? sh.dy : 0, sh ? sh.op : 0); gl.uniform3f(U.uShC, ...(sh ? hx(sh.c) : [0, 0, 0]));
          if (mt) { gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, mt.mk); gl.activeTexture(gl.TEXTURE2); gl.bindTexture(gl.TEXTURE_2D, mt.sd); gl.activeTexture(gl.TEXTURE0); }
        }
        gl.uniform4f(U.uK, g.crop[0] / sw, g.crop[1] / shh, g.crop[2] / sw, g.crop[3] / shh); gl.uniform2f(U.uH, 0.5 / iw, 0.5 / ih); gl.uniform1f(U.uA, fr.alpha);
        const pm = edgePremul(o, a.src(o).premul), bm = o.xf ? 0 : (BLEND_GL[o.blend] || 0); gl.uniform1f(U.uM, pm ? 1 : 0); gl.uniform1i(U.uB, bm);
        gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
        drawn.push({ id: o.id, k: fr.k, f, ts: +fr.ts.toFixed(4), alpha: +fr.alpha.toFixed(4), x: g.x, y: g.y, rw: g.rw, rh: g.rh, bw: g.bw, bh: g.bh, rot: g.rot, pad: g.pad || 0, shape: SP ? SP.k : null, crop: g.crop, live: x.kind === 'image' || !x.el.seeking, blend: bm, premul: pm });
      }
      if (top) {   /* CAP：字幕＋字卡（monitor.js 畫好的 2D canvas，跟合成器同大小）＝最上層一張滿版貼圖（＝輸出 stage2：V2… → 字幕 → 字卡）；內容沒變（同 key）不重傳 */
        if (!TT.tex) { TT.tex = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, TT.tex); for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.NEAREST], [gl.TEXTURE_MAG_FILTER, gl.NEAREST], [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v); }
        gl.bindTexture(gl.TEXTURE_2D, TT.tex);
        if (TT.key !== top.key || TT.w !== cw || TT.h !== ch) { gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false); gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, top.canvas); TT.key = top.key; TT.w = cw; TT.h = ch; TT.up = (TT.up || 0) + 1; }
        gl.uniform2f(U.uC, cw / 2, ch / 2); gl.uniform2f(U.uS, cw, ch); gl.uniform2f(U.uQ, cw, ch); gl.uniform1i(U.uSk, 0); gl.uniform1f(U.uR, 0); gl.uniform1f(U.uP, 0); gl.uniform4f(U.uK, 0, 0, 1, 1); gl.uniform2f(U.uH, 0.5 / cw, 0.5 / ch); gl.uniform1f(U.uA, 1); gl.uniform1f(U.uM, 0); gl.uniform1i(U.uB, 0);
        gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      }
      last = { a, drawn, pending, missing, f }; return { on: true, playing: !!a.playing, t: a.t, drawn, pending, missing, f, top: top ? top.key : null, topUp: TT.up || 0 };
    }
    function snapshot() { if (last) frame(last.a); const w = canvas.width, h = canvas.height, px = new Uint8Array(w * h * 4); gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, px); const out = new Uint8ClampedArray(w * h * 4), row = w * 4; for (let y = 0; y < h; y++) out.set(px.subarray((h - 1 - y) * row, (h - y) * row), y * row); return { w, h, data: out }; }   /* 讀回（上下翻正；premultiplied） */
    function idle() { for (const x of S.values()) if (x.kind !== 'image' && x.el && !x.el.paused) x.el.pause(); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT); last = null; }
    function destroy() { for (const id of [...S.keys()]) drop(id); for (const m of MT.values()) { gl.deleteTexture(m.mk); gl.deleteTexture(m.sd); } MT.clear(); if (TT.tex) { gl.deleteTexture(TT.tex); TT.tex = null; TT.key = null; } }
    return { frame, snapshot, idle, destroy, onKick(fn) { kickFn = fn; }, sources: () => [...S.entries()].map(([id, x]) => ({ id, url: x.url, kind: x.kind, ok: x.ok, err: x.err, w: x.w, h: x.h, t: x.el && x.kind !== 'image' ? x.el.currentTime : null, paused: x.el && x.kind !== 'image' ? x.el.paused : null, rs: x.el && x.kind !== 'image' ? x.el.readyState : null, perr: x.perr || null })) };
  }

  /* alphaio：入場／出場預設（= reel_layers.anim_apply；產生的就是 kf 點，anim＝選擇記錄 {in|out:{k,d}}）。 */
  const ANIM_KINDS = ['fade', 'slide_l', 'slide_r', 'slide_t', 'slide_b', 'pop', 'zoom', 'spin'];
  const ANIM_PROPS = { fade: ['opacity'], slide_l: ['x'], slide_r: ['x'], slide_t: ['y'], slide_b: ['y'], pop: ['w', 'opacity'], zoom: ['w', 'opacity'], spin: ['rot', 'w', 'opacity'] };
  const ANIM_D = [0.1, 2], ANIM_D0 = 0.5, ANIM_SWAP = { in: 'out', out: 'in' };
  const animCap = dur => Math.max(ANIM_D[0], Math.min(ANIM_D[1], Math.floor(dur * 500) / 1000));
  const animDc = (d, dur) => Math.round(Math.min(animCap(dur), Math.max(ANIM_D[0], num(d, ANIM_D0))) * 1000) / 1000;
  function animEntry(rest, ar, kind, d) {
    const a = rest.anchor, w0 = rest.w, P = {};
    if (kind === 'fade') P.opacity = [[0, 0, 'out'], [d, rest.opacity, 'inout']];
    else if (kind === 'slide_l' || kind === 'slide_r') {
      const L = a.includes('l') ? rest.x : a.includes('r') ? rest.x - w0 : rest.x - w0 / 2, sh = kind === 'slide_l' ? -(L + w0 + 0.02) : 1 - L + 0.02;
      P.x = [[0, rest.x + sh, 'out'], [d, rest.x, 'inout']];
    } else if (kind === 'slide_t' || kind === 'slide_b') {
      const h = w0 * BW / Math.max(1e-6, ar) / BH, T = a.includes('t') ? rest.y : a.includes('b') ? rest.y - h : rest.y - h / 2, sh = kind === 'slide_t' ? -(T + h + 0.02) : 1 - T + 0.02;
      P.y = [[0, rest.y + sh, 'out'], [d, rest.y, 'inout']];
    } else if (kind === 'pop') { P.w = [[0, w0 * 0.2, 'out'], [d * 0.6, w0 * 1.1, 'inout'], [d, w0, 'inout']]; P.opacity = [[0, 0, 'linear'], [d * 0.4, rest.opacity, 'inout']]; }
    else if (kind === 'zoom') { P.w = [[0, w0 * 0.5, 'out'], [d, w0, 'inout']]; P.opacity = [[0, 0, 'linear'], [d, rest.opacity, 'inout']]; }
    else if (kind === 'spin') { P.rot = [[0, rest.rot - 90, 'out'], [d, rest.rot, 'inout']]; P.w = [[0, w0 * 0.5, 'out'], [d, w0, 'inout']]; P.opacity = [[0, 0, 'linear'], [d, rest.opacity, 'inout']]; }
    return P;
  }
  function animMirror(L, dur) { const n = L.length, out = []; for (let i = 0; i < n; i++) { const q = L[n - 1 - i], e = i < n - 1 ? L[n - 2 - i][2] : 'inout'; out.push([dur - q[0], q[1], ANIM_SWAP[e] || e]); } return out; }
  /* 回新的 item（不改原物件）：kind 空＝清掉這一邊；只動這個預設自己的點，視窗外使用者的點保留 */
  function animApply(o, which, kind, d, ar) {
    o = JSON.parse(JSON.stringify(o)); const dur = num(o.dur, 0), tf = cleanTf(o.tf), kf = {}, an = {}, eps = 1e-6;
    for (const p in (o.kf || {})) if (o.kf[p] && o.kf[p].length) kf[p] = o.kf[p].map(q => Object.assign({}, q));
    for (const w in (o.anim || {})) if (o.anim[w] && typeof o.anim[w] === 'object') an[w] = Object.assign({}, o.anim[w]);
    const win = (w, dd) => w === 'in' ? [-1, dd + eps] : [dur - dd - eps, dur + 1];
    const strip = (w, e) => { const [lo, hi] = win(w, e.d); for (const p of ANIM_PROPS[e.k] || []) if (kf[p]) kf[p] = kf[p].filter(q => !(q.t >= lo && q.t <= hi)); };
    if (an[which]) { strip(which, an[which]); delete an[which]; }
    if (ANIM_KINDS.includes(kind)) {
      d = animDc(d, dur); const [lo, hi] = win(which, d);
      for (const p of ANIM_PROPS[kind]) if (kf[p]) kf[p] = kf[p].filter(q => !(q.t >= lo && q.t <= hi));
      const tE = which === 'in' ? d : dur - d, rest = Object.assign({}, tf);
      for (const p in KF_OV) if (kf[p] && kf[p].length) rest[p] = kfEval(kf[p].slice().sort((a, b) => a.t - b.t), tE, tf[p]);
      const P = animEntry(rest, ar, kind, d);
      for (const p in P) { const L = which === 'in' ? P[p] : animMirror(P[p], dur); (kf[p] = kf[p] || []).push(...L.map(q => ({ t: q[0], v: q[1], ease: q[2] }))); }
      an[which] = { k: kind, d };
    }
    const kk = {}; for (const p in kf) if (kf[p].length) kk[p] = kf[p].sort((a, b) => a.t - b.t).map(q => ({ t: Math.round(q.t * 1000) / 1000, v: Math.round(Math.min(KF_OV[p][1], Math.max(KF_OV[p][0], q.v)) * 1e4) / 1e4, ease: q.ease }));
    if (Object.keys(kk).length) o.kf = kk; else delete o.kf;
    if (Object.keys(an).length) o.anim = an; else delete o.anim;
    return o;
  }

  /* fix52 Y4：片段長度改了（拖邊緣）→ 出場的點跟著新的片段尾端走（= reel_layers.anim_retime）。 */
  function animRetime(o, newDur, ar) {
    const out = o.anim && o.anim.out;
    if (!out || !ANIM_KINDS.includes(out.k)) return Object.assign(JSON.parse(JSON.stringify(o)), { dur: newDur });
    const y = animApply(o, 'out', '', 0, ar); y.dur = newDur;
    return animApply(y, 'out', out.k, out.d, ar);
  }

  const API = { canvas, canvasFor, setTarget, onCanvas, animApply, animRetime, ANIM_KINDS, ANIM_PROPS, layout, anchorAt, absTimes, active, box, tfFromBox, srcCrop, rotBox, pyRound, shapeSd, shapePad, cleanShape, hasShape, SHAPES, totalFrames, ovFrames, frameGeom, frameGeomAt, tfAt, kfEval, KF_OV, BLENDS, edgePremul, frameAlpha, srcTime, frameOf, snapIn, snapPad, loopT, ovAudio, edlPieces, edlTrack, edlFill, edlGate, gateF, ovLanes, xfAlpha, createGL, TRACK_IDS, ANCHORS, get BW() { return BW; }, get BH() { return BH; } };
  if (typeof module !== 'undefined' && module.exports) module.exports = API; else root.ReelOverlay = API;
})(typeof self !== 'undefined' ? self : globalThis);
