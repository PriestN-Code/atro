/* 字卡 v2 渲染器（card87，0.5.87：字卡系統第一版；作者裁示 2026-11-18 第 1 點「Canvas 單一渲染器」）。
   監視器（monitor.js：mpv overlay-add 貼 BGRA）與輸出（main.js 輸出前叫 renderPlan 畫 PNG → core/reel_text.seg_cards 取用）用同一支程式，只差像素比例。
   規格：knowledge/字卡系統_設計評估_2026-11-18.md §2、§4、§8；資料：core/card_templates（樣板）、core/card_assets（形狀參數、貼圖 SVG、材質 PNG）。
   原型：內部原型檔（frames.js 形狀、fx.js 效果堆疊、v2.js 排版）——這裡照搬公式，改成「直接畫在裝置像素」（4K 輸出不糊）。
   座標：字卡中心為原點、1080 寬基準（＝cards.json 的 x／y）；k＝裝置像素／1080 基準（輸出 W/1080；監視器＝監視器像素寬/1080）× 大小 % × 進場縮放。
   API（window.CardRender）：
     load(call) → Promise（讀 main.js 'card_assets'：樣板、字串、形狀、貼圖、材質、brand.json card_palette）；ready()
     isV2(c)；tpl(key)；tpls()；cats()；str(key)；brand()
     newCard(tplKey, o)：新 v2 字卡（時間軸欄位由呼叫端補）；applyTpl(card, tplKey)：換樣板（同 key 欄位沿用、v1 文字→主標）；migrateV1(c)＝core/reel_text.migrate_v1
     text(c)／chars(c)＝reel_text.card_v2_text／card_v2_chars；fields(c)＝欄位定義（樣板的 label／max，沒有樣板＝依文字圖層）
     prep(c) → Promise（字型、貼圖解碼好）；has(c)＝同步判斷好了沒
     bbox(c) → [x0,y0,x1,y1]（1080 基準、相對字卡中心、含大小 %，不含特效外擴；監視器命中、選取框用）
     render(c, st, W, o) → {canvas, x, y, w, h}｜null：st＝[透明度, 縮放, y 位移, 打到第幾字, x, y, 大小 %, 旋轉]（＝reel_text.card_v2_frame），W＝畫布寬（1080 基準的幾倍）；
       x／y＝畫好的圖左上角在畫布上的像素（o.even＝對齊偶數，給 4:2:0 輸出）；o.full＝編輯中（空白欄位畫淡灰範例字）
     renderPlan(items) → Promise<[{key, x, y, w, h, png(base64)｜empty}]>（main.js 輸出前；items＝reel_render.py --card-plan）
     thumb(c, w, h) → canvas（字卡庫縮圖：同一支程式畫，不再用 CSS 近似） */
(function (G) {
  'use strict';
  const VER = 'cr2';   /* = core/reel_text.CARD_V2_REN（畫法改了兩邊一起換，輸出的 PNG 快取才不會沿用舊的） */
  const DB = { ok: false, tpl: {}, order: [], cats: [], str: {}, styles: {}, shapes: {}, stickers: {}, svg: {}, tex: {}, brand: [] };
  const FALLBACK = '"PingFang TC","Microsoft JhengHei","Noto Sans TC",sans-serif';
  const mk = (w, h) => { const c = document.createElement('canvas'); c.width = Math.max(1, Math.ceil(w)); c.height = Math.max(1, Math.ceil(h)); return c; };
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const clone = o => JSON.parse(JSON.stringify(o));

  /* ================= A 類參數化外框（= 內部原型檔，純函式，1080 基準） ================= */
  const r2 = s => s.replace(/-?\d+\.\d+/g, m => String(Math.round(+m * 10) / 10));
  const poly = pts => r2('M' + pts.map(p => p[0] + ',' + p[1]).join('L') + 'Z');
  const part = (d, role = 'main', extra) => Object.assign({ d: r2(d), role }, extra || {});
  const rng = seed => { let s = (seed >>> 0) || 1; return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296); };
  function roundRect(w, h, { r = 16 } = {}) { r = Math.max(0, Math.min(r, w / 2, h / 2)); return `M${r},0H${w - r}A${r},${r} 0 0 1 ${w},${r}V${h - r}A${r},${r} 0 0 1 ${w - r},${h}H${r}A${r},${r} 0 0 1 0,${h - r}V${r}A${r},${r} 0 0 1 ${r},0Z`; }
  const ellipseD = (w, h) => `M0,${h / 2}A${w / 2},${h / 2} 0 1 0 ${w},${h / 2}A${w / 2},${h / 2} 0 1 0 0,${h / 2}Z`;
  function chamferD(w, h, c) { const [a, b, d, e] = c; return poly([[a, 0], [w - b, 0], [w, b], [w, h - d], [w - d, h], [e, h], [0, h - e], [0, a]]); }
  function plaqueD(w, h, r) { return `M${r},0H${w - r}A${r},${r} 0 0 0 ${w},${r}V${h - r}A${r},${r} 0 0 0 ${w - r},${h}H${r}A${r},${r} 0 0 0 0,${h - r}V${r}A${r},${r} 0 0 0 ${r},0Z`; }
  function ellipseByArc(cx, cy, rx, ry, n, phase = 0) {
    const N = 720, acc = [0], P = [];
    for (let i = 0; i <= N; i++) { const t = (i / N) * Math.PI * 2; P.push([cx + rx * Math.cos(t), cy + ry * Math.sin(t), t]); }
    for (let i = 1; i <= N; i++) acc.push(acc[i - 1] + Math.hypot(P[i][0] - P[i - 1][0], P[i][1] - P[i - 1][1]));
    const L = acc[N], out = [];
    for (let k = 0; k < n; k++) { const want = ((k + phase) / n) * L; let j = 1; while (j < N && acc[j] < want) j++; out.push(P[j]); }
    return { pts: out, L };
  }
  const perim = (rx, ry) => Math.PI * (3 * (rx + ry) - Math.sqrt(Math.max(0, (3 * rx + ry) * (rx + 3 * ry))));
  function smoothClosed(pts, t = 1) {
    const n = pts.length; let d = `M${pts[0][0]},${pts[0][1]}`;
    for (let i = 0; i < n; i++) { const p0 = pts[(i - 1 + n) % n], p1 = pts[i], p2 = pts[(i + 1) % n], p3 = pts[(i + 2) % n];
      d += `C${p1[0] + (p2[0] - p0[0]) / 6 * t},${p1[1] + (p2[1] - p0[1]) / 6 * t} ${p2[0] - (p3[0] - p1[0]) / 6 * t},${p2[1] - (p3[1] - p1[1]) / 6 * t} ${p2[0]},${p2[1]}`; }
    return d + 'Z';
  }
  const S = {};
  S.rect = (w, h, p = {}) => [part(roundRect(w, h, p))];
  S.capsule = (w, h) => [part(roundRect(w, h, { r: h / 2 }))];
  S.ellipse = (w, h) => [part(ellipseD(w, h))];
  S.para = (w, h, { skew = 0.25 } = {}) => { const s = h * Math.abs(skew); return [part(skew >= 0 ? poly([[s, 0], [w, 0], [w - s, h], [0, h]]) : poly([[0, 0], [w - s, 0], [w, h], [s, h]]))]; };
  S.chamfer = (w, h, { c = [16, 0, 16, 0] } = {}) => [part(chamferD(w, h, c))];
  S.pixel = (w, h, { px = 8, n = 2, tail = null } = {}) => {
    const st = [[-n * px, 0]]; for (let k = 0; k < n; k++) { st.push([-(n - k) * px, (k + 1) * px]); st.push([-(n - k - 1) * px, (k + 1) * px]); }
    const pts = []; st.slice().reverse().forEach(([x, y]) => pts.push([-x, y])); st.forEach(([x, y]) => pts.push([w + x, y])); st.slice().reverse().forEach(([x, y]) => pts.push([w + x, h - y])); st.forEach(([x, y]) => pts.push([-x, h - y]));
    const out = [part(poly(pts))];
    if (tail) { const t = tail.n || 3, x = tail.pos * w, s = tail.px || px * 1.4, tp = [[x, h - 2], [x + t * s, h - 2]];
      for (let k = 1; k <= t; k++) { tp.push([x + (t - k + 1) * s, h + k * s]); if (k < t) tp.push([x + (t - k) * s, h + k * s]); }
      tp.push([x + s, h + t * s]); tp.push([x, h + t * s]); out.push(part(poly(tp))); }
    return out;
  };
  S.bubble = (w, h, { body = 'round', r = h / 2, tail = { pos: 0.22, len: 46, width: 46, bend: -24 } } = {}) => {
    const out = [part(body === 'ellipse' ? ellipseD(w, h) : roundRect(w, h, { r: r == null ? h / 2 : r }))];
    if (tail) { const x = tail.pos * w, half = tail.width / 2; let y = h - 6;
      if (body === 'ellipse') { const u = (x - w / 2) / (w / 2); y = h / 2 + (h / 2) * Math.sqrt(Math.max(0, 1 - u * u)) - 14; }
      const tx = x + tail.bend, ty = h + tail.len;
      out.push(part(`M${x - half},${y}Q${x - half * 0.3},${ty - tail.len * 0.35} ${tx},${ty}Q${x + half * 0.2},${h + tail.len * 0.25} ${x + half},${y}Z`)); }
    return out;
  };
  S.hud = (w, h, { c = 22, br = 46, gap = 9, lw = 3 } = {}) => { const g = gap; return [part(chamferD(w, h, [c, 0, c, 0])),
    part(chamferD(w + 2 * g, h + 2 * g, [c + g * 0.6, 0, c + g * 0.6, 0]), 'line', { lw: lw * 0.5, alpha: 0.55, dx: -g, dy: -g }),
    part(`M${-g * 1.8},${c + br}V${c}L${c},${-g * 1.8}H${c + br}`, 'line', { lw }), part(`M${w + g * 1.8},${h - c - br}V${h - c}L${w - c},${h + g * 1.8}H${w - c - br}`, 'line', { lw }),
    part(`M${w - br * 1.6},${-g * 1.8}H${w + g * 1.8}V${br * 0.5}`, 'line', { lw: lw * 0.7, alpha: 0.7 })]; };
  S.shield = (w, h, { top = 0.07, waist = 0.5 } = {}) => [part(`M0,${h * top}Q${w / 2},${-h * top} ${w},${h * top}V${h * waist}C${w},${h * 0.8} ${w * 0.7},${h * 0.92} ${w / 2},${h}C${w * 0.3},${h * 0.92} 0,${h * 0.8} 0,${h * waist}Z`)];
  S.arrow = (w, h, { pt = h * 0.42, ends = 'both' } = {}) => { const L = ends !== 'right', R = ends !== 'left', q = Math.abs(pt == null ? h * 0.42 : pt);
    if ((pt == null ? 1 : pt) >= 0) return [part(poly([[L ? q : 0, 0], [R ? w - q : w, 0], ...(R ? [[w, h / 2]] : []), [R ? w - q : w, h], [L ? q : 0, h], ...(L ? [[0, h / 2]] : [])]))];
    return [part(poly([[0, 0], [w, 0], ...(R ? [[w - q, h / 2]] : []), [w, h], [0, h], ...(L ? [[q, h / 2]] : [])]))]; };
  S.ribbon = (w, h, { arch = 14, tail = 92, drop = 30, notch = 26 } = {}) => { const tb = h + arch + drop, tt = tb - h * 0.82, inner = 34; return [
    part(poly([[inner, tt], [-tail, tt], [-tail + notch, (tt + tb) / 2], [-tail, tb], [inner, tb]]), 'back'), part(poly([[w - inner, tt], [w + tail, tt], [w + tail - notch, (tt + tb) / 2], [w + tail, tb], [w - inner, tb]]), 'back'),
    part(poly([[0, h + arch - 2], [inner, tb], [inner, h]]), 'shade'), part(poly([[w, h + arch - 2], [w - inner, tb], [w - inner, h]]), 'shade'),
    part(`M0,${arch}Q${w / 2},${-arch} ${w},${arch}V${h + arch}Q${w / 2},${h - arch} 0,${h + arch}Z`)]; };
  S.plaque = (w, h, { r = 20, inset = 9 } = {}) => [part(plaqueD(w, h, r)), part(plaqueD(w - 2 * inset, h - 2 * inset, Math.max(4, r - inset * 0.4)), 'line', { lw: 2, dx: inset, dy: inset, alpha: 0.6 })];
  S.burst = (w, h, { n = 12, inner = 0.74, jitter = 0.16, seed = 7 } = {}) => { const R = rng(seed), pts = [];
    for (let i = 0; i < n * 2; i++) { const a = (i / (n * 2)) * Math.PI * 2 - Math.PI / 2 + (R() - 0.5) * jitter * 0.4, k = i % 2 ? inner * (1 - jitter / 2 + R() * jitter) : 1 - R() * jitter; pts.push([w / 2 + Math.cos(a) * w / 2 * k, h / 2 + Math.sin(a) * h / 2 * k]); }
    return [part(poly(pts))]; };
  S.cloud = (w, h, { bump = 70, depth = 0.42, seed = 3 } = {}) => { const R = rng(seed), bh = bump * depth * 0.62, rx = Math.max(4, w / 2 - bh), ry = Math.max(4, h / 2 - bh), n = Math.max(6, Math.round(perim(rx, ry) / bump));
    const { pts } = ellipseByArc(w / 2, h / 2, rx, ry, n, 0.5); let d = `M${pts[0][0]},${pts[0][1]}`;
    const nrm = t => { const x = Math.cos(t) / rx, y = Math.sin(t) / ry, l = Math.hypot(x, y); return [x / l, y / l]; };
    for (let i = 0; i < n; i++) { const a = pts[i], b = pts[(i + 1) % n], seg = Math.hypot(b[0] - a[0], b[1] - a[1]), k = seg * depth * (0.85 + R() * 0.3) * 1.25, na = nrm(a[2]), nb = nrm(b[2]);
      d += `C${a[0] + na[0] * k},${a[1] + na[1] * k} ${b[0] + nb[0] * k},${b[1] + nb[1] * k} ${b[0]},${b[1]}`; }
    return [part(d + 'Z')]; };
  S.blob = (w, h, { amp = 0.13, step = 0.62, seed = 11 } = {}) => { const R = rng(seed), A = amp * h, rx = Math.max(4, w / 2 - A), ry = Math.max(4, h / 2 - A), n = Math.max(6, Math.round(perim(rx, ry) / (h * step)));
    const { pts } = ellipseByArc(w / 2, h / 2, rx, ry, n), ph = [R() * 6.28, R() * 6.28];
    return [part(smoothClosed(pts.map(([x, y, t], i) => { const nx = Math.cos(t) / rx, ny = Math.sin(t) / ry, l = Math.hypot(nx, ny), o = A * (0.55 * Math.sin(i * 1.9 + ph[0]) + 0.45 * Math.sin(i * 0.7 + ph[1])); return [x + nx / l * o, y + ny / l * o]; })))]; };
  S.leaf = (w, h, { belly = 0.5 } = {}) => [part(`M0,${h * 0.92}C${w * 0.02},${h * 0.3} ${w * 0.35},0 ${w * 0.68},${h * 0.02}C${w * (0.95 + belly * 0.1)},${h * 0.04} ${w},${h * 0.3} ${w * 0.96},${h * 0.52}C${w * 0.9},${h * 0.85} ${w * 0.5},${h * 1.04} ${w * 0.18},${h * 0.98}C${w * 0.08},${h * 0.97} ${w * 0.03},${h * 0.95} 0,${h * 0.92}Z`)];
  S.wave = (w, h, { amp = 10, len = 170, phase = 0.3, edges = 'tb' } = {}) => { const n = Math.max(1, Math.round(w / len)), L = w / n, pts = [], top = edges.includes('t'), bot = edges.includes('b');
    for (let x = 0; x <= w + 0.01; x += 6) pts.push([x, amp + (top ? amp * Math.sin((x / L + phase) * Math.PI * 2) : -amp)]);
    for (let x = w; x >= -0.01; x -= 6) pts.push([x, h - amp + (bot ? amp * Math.sin((x / L + phase + 0.35) * Math.PI * 2) : amp)]);
    return [part(poly(pts))]; };
  S.torn = (w, h, { edges = 'b', amp = 7, seg = 13, seed = 5 } = {}) => { const R = rng(seed), pts = [], j = on => on ? (R() - 0.5) * amp * 2 : 0;
    const run = (x0, y0, x1, y1, on) => { const L = Math.hypot(x1 - x0, y1 - y0), n = Math.max(1, Math.round(L / seg)); for (let i = 0; i < n; i++) { const t = i / n; pts.push([x0 + (x1 - x0) * t + (y1 !== y0 ? j(on) : 0), y0 + (y1 - y0) * t + (x1 !== x0 ? j(on) : 0)]); } };
    run(0, 0, w, 0, edges.includes('t')); run(w, 0, w, h, edges.includes('r')); run(w, h, 0, h, edges.includes('b')); run(0, h, 0, 0, edges.includes('l'));
    return [part(poly(pts))]; };
  S.fold = (w, h, { fold = 46 } = {}) => [part(poly([[0, 0], [w, 0], [w, h - fold], [w - fold, h], [0, h]])), part(poly([[w, h - fold], [w - fold, h], [w - fold * 1.08, h - fold * 1.02]]), 'shade')];
  S.speedLines = (w, h, { n = 2, gap = 9, lw = 3, x0 = 0.05, x1 = 0.75, y = -18, color } = {}) => Array.from({ length: n }, (_, i) => part(`M${w * (x0 + i * 0.04)},${y - i * gap}H${w * (x1 - i * 0.08)}`, 'line', { lw, color }));
  S.mondrian = (w, h, { split = 0.38 } = {}) => [part(poly([[0, 0], [w * 0.3, 0], [w * (split + 0.12), h], [0, h]]), 'p0'), part(poly([[w * 0.3, h * 0.22], [w * 0.87, h * 0.22], [w * 0.87, h], [w * (split + 0.12), h]]), 'p1'),
    part(poly([[w * 0.62, 0], [w * 0.87, 0], [w * 0.87, h * 0.22], [w * 0.62, h * 0.22]]), 'p0'), part(poly([[w * 0.87, 0], [w, 0], [w, h * 0.38], [w * 0.87, h * 0.38]]), 'p1'), part(poly([[w * 0.87, h * 0.38], [w, h * 0.38], [w, h], [w * 0.87, h]]), 'p2')];
  S.orbit = (w, h, { lw = 14 } = {}) => [part(ellipseD(w, h), 'line', { lw })];
  S.dualBand = (w, h, { skew = 0.22, split = 0.62 } = {}) => { const h1 = h * split, s1 = h1 * skew, s2 = (h - h1) * skew;
    return [part(poly([[s1 + s2, 0], [w, 0], [w - s1, h1], [s2, h1]])), part(poly([[s2, h1], [w - s1, h1], [w - s1 - s2, h], [0, h]]), 'panel')]; };
  /* cardb1 質感樣板用：鋸齒下緣、票券／票根、對話框（一角收小）、虛線、條碼、圖釘、太陽 */
  S.zigzag = (w, h, { amp = 12, seg = 36 } = {}) => { const n = Math.max(1, Math.round(w / Math.max(4, seg))), s = w / n, pts = [[0, 0], [w, 0], [w, h - amp]]; for (let i = n - 1; i >= 0; i--) { pts.push([(i + 0.5) * s, h]); pts.push([i * s, h - amp]); } return [part(poly(pts))]; };
  S.ticket = (w, h, { r = 28, notch = 20, at = 0.3 } = {}) => { r = Math.max(0, Math.min(r, w / 2, h / 2)); const x = Math.max(r + notch, Math.min(w - r - notch, at * w));
    return [part(`M${r},0H${x - notch}A${notch},${notch} 0 0 0 ${x + notch},0H${w - r}A${r},${r} 0 0 1 ${w},${r}V${h - r}A${r},${r} 0 0 1 ${w - r},${h}H${x + notch}A${notch},${notch} 0 0 0 ${x - notch},${h}H${r}A${r},${r} 0 0 1 0,${h - r}V${r}A${r},${r} 0 0 1 ${r},0Z`)]; };
  S.stub = (w, h, { r = 28, notch = 20 } = {}) => { r = Math.max(0, Math.min(r, w / 2, h / 2)); notch = Math.max(0, Math.min(notch, w - r, h / 2));
    return [part(`M${r},0H${w - notch}A${notch},${notch} 0 0 0 ${w},${notch}V${h - notch}A${notch},${notch} 0 0 0 ${w - notch},${h}H${r}A${r},${r} 0 0 1 0,${h - r}V${r}A${r},${r} 0 0 1 ${r},0Z`)]; };
  S.receipt = (w, h, { amp = 10, seg = 22, edges = 'tb' } = {}) => { const n = Math.max(1, Math.round(w / Math.max(6, seg))), s = w / n, T = edges.includes('t'), B = edges.includes('b'), pts = [];   /* cardb2 收據：上下緣鋸齒（edges 選 t／b） */
    if (T) for (let i = 0; i < n; i++) { pts.push([i * s, amp]); pts.push([(i + 0.5) * s, 0]); } else pts.push([0, 0]);
    pts.push([w, T ? amp : 0]);
    if (B) { pts.push([w, h - amp]); for (let i = n - 1; i >= 0; i--) { pts.push([(i + 0.5) * s, h]); pts.push([i * s, h - amp]); } } else { pts.push([w, h]); pts.push([0, h]); }
    return [part(poly(pts))]; };
  S.scallop = (w, h, { n = 22, depth = 0.05 } = {}) => { const pts = [], rx = w / 2, ry = h / 2, N = Math.max(160, n * 12);   /* cardb2 圓章邊：外緣一圈扇貝 */
    for (let i = 0; i < N; i++) { const t = i / N * Math.PI * 2, k = 1 - depth + depth * Math.abs(Math.cos(n * t / 2)); pts.push([rx + rx * k * Math.cos(t), ry + ry * k * Math.sin(t)]); }
    return [part(poly(pts))]; };
  S.chat = (w, h, { r = 44, small = 10, corner = 'bl' } = {}) => { const m = Math.min(w, h) / 2, a = Math.max(0, Math.min(r, m)), b = Math.max(0, Math.min(small, m)), bl = corner === 'br' ? a : b, br = corner === 'br' ? b : a;
    return [part(`M${a},0H${w - a}A${a},${a} 0 0 1 ${w},${a}V${h - br}A${br},${br} 0 0 1 ${w - br},${h}H${bl}A${bl},${bl} 0 0 1 0,${h - bl}V${a}A${a},${a} 0 0 1 ${a},0Z`)]; };
  S.dashes = (w, h, { dash = 12, gap = 10, lw = 3 } = {}) => { let d = ''; for (let x = 0; x < w; x += Math.max(2, dash + gap)) d += `M${x},${h / 2}H${Math.min(w, x + dash)}`; return [part(d || 'M0,0', 'line', { lw })]; };
  S.bars = (w, h, { unit = 4, seed = 9 } = {}) => { const R = rng(seed); let d = '', x = 0; while (x < w) { const b = Math.min(w - x, unit * (1 + Math.floor(R() * 3))); d += `M${x},0H${x + b}V${h}H${x}Z`; x += b + unit * (1 + Math.floor(R() * 2)); } return [part(d || 'M0,0')]; };
  S.pin = (w, h) => { const c = w / 2, r = w / 2, k = r * 0.38; return [part(`M${c},${h}C${c},${h} 0,${h * 0.64} 0,${r}C0,${r * 0.42} ${w * 0.22},0 ${c},0C${w * 0.78},0 ${w},${r * 0.42} ${w},${r}C${w},${h * 0.64} ${c},${h} ${c},${h}Z`), part(`M${c - k},${r}a${k},${k} 0 1 0 ${2 * k},0a${k},${k} 0 1 0 ${-2 * k},0Z`, 'shade')]; };
  S.sun = (w, h, { lw = 3 } = {}) => { const cx = w / 2, cy = h / 2, R = Math.min(w, h) / 2, r = R * 0.4; let d = `M${cx - r},${cy}a${r},${r} 0 1 0 ${2 * r},0a${r},${r} 0 1 0 ${-2 * r},0`;
    for (let i = 0; i < 8; i++) { const a = i * Math.PI / 4, x = Math.cos(a), y = Math.sin(a); d += `M${cx + x * R * 0.66},${cy + y * R * 0.66}L${cx + x * R},${cy + y * R}`; } return [part(d, 'line', { lw })]; };
  const shapeParts = (key, w, h, p) => { const f = S[key] || S.rect; const pp = Object.assign({}, p || {}); for (const k in pp) if (pp[k] == null) delete pp[k]; try { return f(Math.max(1, w), Math.max(1, h), pp); } catch (e) { return S.rect(Math.max(1, w), Math.max(1, h), {}); } };

  /* ================= paint／文字效果堆疊（= 內部原型檔；數值已換成裝置像素） ================= */
  function paintOf(ctx, paint, box) {
    if (!paint || typeof paint === 'string') return paint || '#fff';
    if (paint.linear) {
      const [ang, stops] = paint.linear, a = (ang - 90) * Math.PI / 180, cx = box.x + box.w / 2, cy = box.y + box.h / 2, L = Math.abs(box.w / 2 * Math.cos(a)) + Math.abs(box.h / 2 * Math.sin(a)) || 1;
      const g = ctx.createLinearGradient(cx - Math.cos(a) * L, cy - Math.sin(a) * L, cx + Math.cos(a) * L, cy + Math.sin(a) * L);
      (stops || []).forEach(([p, c]) => { try { g.addColorStop(clamp(+p || 0, 0, 1), c); } catch (e) { /* 色碼不合法：略過 */ } }); return g;
    }
    if (paint.pattern) {
      const s = Math.max(2, paint.size || 10), t = mk(s, s), c = t.getContext('2d');
      c.fillStyle = paint.bg || '#fff'; c.fillRect(0, 0, s, s); c.fillStyle = paint.fg || '#000';
      if (paint.pattern === 'dots') { c.beginPath(); c.arc(s / 2, s / 2, s * 0.22, 0, 7); c.fill(); } else { c.save(); c.translate(s / 2, s / 2); c.rotate(-Math.PI / 4); c.fillRect(-s, -s * 0.18, 2 * s, s * 0.36); c.restore(); }
      return ctx.createPattern(t, 'repeat');
    }
    return '#fff';
  }
  function tint(mask, paint, box) { const c = mk(mask.width, mask.height), x = c.getContext('2d'); x.fillStyle = paintOf(x, paint, box); x.fillRect(0, 0, c.width, c.height); x.globalCompositeOperation = 'destination-in'; x.drawImage(mask, 0, 0); return c; }
  /* 效果的空間數值 × k（描邊寬、位移、模糊、長陰影長、發光半徑、底板留白…；圖樣大小） */
  function scaleFx(fx, k) {
    return (fx || []).map(e => { const o = Object.assign({}, e); for (const n of ['w', 'dx', 'dy', 'blur', 'len', 'r', 'd']) if (o[n] != null) o[n] = +o[n] * k;
      if (Array.isArray(o.pad)) o.pad = o.pad.map(v => +v * k); if (o.paint && o.paint.pattern) o.paint = Object.assign({}, o.paint, { size: (o.paint.size || 10) * k }); return o; });
  }
  /* 一段字（裝置像素；可多行 \n）→ {canvas, cx, cy（整塊字中心在 canvas 裡）, w, h}。font＝CSS font 字串（含後備字型）；字距用 letterSpacing（最後一字後也會加，置中往右補半個字距）。
     align＝各行在整塊裡靠哪邊；lh＝行高（× 字級）；jit＝逐字傾角（度，循環取用）。單行、置中、沒有 jit＝跟 cr1 一樣的座標 */
  function renderText(text, { font, size, track = 0, align = 'center', lh = 1.25, jit = null }, fxIn) {
    const probe = mk(4, 4).getContext('2d'); probe.font = font; probe.letterSpacing = track + 'px';
    const lines = String(text).split('\n'), step = size * lh, extra = (lines.length - 1) * step, lw = lines.map(l => Math.max(0, probe.measureText(l).width - (l ? track : 0)));
    const tw = Math.max(1, ...lw), th = size + extra, on = (fxIn || []).filter(e => e.on !== false);
    const maxOut = on.filter(e => e.t === 'stroke' && (e.pos || 'outside') === 'outside').reduce((a, e) => a + e.w, 0);
    const reach = on.reduce((m, e) => Math.max(m, e.t === 'shadow' ? (e.kind === 'long' ? e.len : Math.hypot(e.dx || 0, e.dy || 0) + (e.blur || 0) * 2) : e.t === 'glow' ? e.r * 2.2 * Math.max(1, e.strength || 1) : e.t === 'plate' ? Math.max(...(e.pad || [20, 10])) + 20 * (size / 96) : e.t === 'chroma' ? Math.abs(e.dx || 0) + Math.abs(e.dy || 0) + 4 : 0), 0);
    const pad = Math.ceil(maxOut + reach + 8 + size * (jit ? 0.3 : 0.1)), W = tw + pad * 2, H = size * 1.3 + extra + pad * 2, cx = W / 2, cy = H / 2, box = { x: cx - tw / 2, y: cy - th / 2, w: tw, h: th };
    const setup = c => { c.font = font; c.letterSpacing = track + 'px'; c.textAlign = 'center'; c.textBaseline = 'middle'; c.lineJoin = 'round'; c.miterLimit = 2; };
    const rows = lines.map((t, i) => ({ t, x: cx + track / 2 + (align === 'left' ? (lw[i] - tw) / 2 : align === 'right' ? (tw - lw[i]) / 2 : 0), y: cy - extra / 2 + i * step + size * 0.04 }));
    const put = (c, op) => { let n = 0; for (const r of rows) {
      if (!jit || !jit.length) { c[op](r.t, r.x, r.y); continue; }
      const x0 = r.x - c.measureText(r.t).width / 2; let pre = '';
      for (const ch of r.t) { const a = c.measureText(pre).width, b = c.measureText(pre + ch).width; pre += ch; c.save(); c.translate(x0 + (a + b) / 2 - track / 2, r.y); c.rotate((jit[n++ % jit.length] || 0) * Math.PI / 180); c[op](ch, track / 2, 0); c.restore(); } } };
    const glyph = mk(W, H), gx = glyph.getContext('2d'); setup(gx); gx.fillStyle = '#fff'; put(gx, 'fillText');
    const dil = r => { const c = mk(W, H), x = c.getContext('2d'); x.drawImage(glyph, 0, 0); if (r > 0) { setup(x); x.lineWidth = r * 2; x.strokeStyle = '#fff'; put(x, 'strokeText'); } return c; };
    const sil = dil(maxOut);
    const inverse = (src, dx = 0, dy = 0) => { const c = mk(W, H), x = c.getContext('2d'); x.fillStyle = '#000'; x.fillRect(0, 0, W, H); x.globalCompositeOperation = 'destination-out'; x.drawImage(src, dx, dy); return c; };
    const innerLayer = (dx, dy, blur, paint, alpha = 1) => { const c = mk(W, H), x = c.getContext('2d'); x.filter = `blur(${blur}px)`; x.drawImage(inverse(glyph, dx, dy), 0, 0); x.filter = 'none';
      x.globalCompositeOperation = 'source-in'; x.fillStyle = paintOf(x, paint, box); x.fillRect(0, 0, W, H); x.globalCompositeOperation = 'destination-in'; x.drawImage(glyph, 0, 0);
      const o = mk(W, H), ox = o.getContext('2d'); ox.globalAlpha = alpha; ox.drawImage(c, 0, 0); return o; };
    const out = mk(W, H), o = out.getContext('2d'); let cum = 0;
    for (const e of on) {
      o.save(); o.globalAlpha = e.t === 'shadow' || e.t === 'plate' ? 1 : (e.alpha == null ? 1 : +e.alpha);
      if (e.t === 'fill') o.drawImage(tint(glyph, e.paint, box), 0, 0);
      else if (e.t === 'stroke') {
        const pos = e.pos || 'outside';
        if (pos === 'outside') { const ring = dil(cum + e.w), rx = ring.getContext('2d'); rx.globalCompositeOperation = 'destination-out'; rx.drawImage(dil(cum), 0, 0); cum += e.w; o.drawImage(tint(ring, e.paint, box), 0, 0); }
        else { const c = mk(W, H), x = c.getContext('2d'); setup(x); x.lineWidth = pos === 'inside' ? e.w * 2 : e.w; x.strokeStyle = '#fff'; put(x, 'strokeText'); if (pos === 'inside') { x.globalCompositeOperation = 'destination-in'; x.drawImage(glyph, 0, 0); } o.drawImage(tint(c, e.paint, box), 0, 0); }
      } else if (e.t === 'shadow') {
        const s = tint(sil, e.paint || '#000', box); o.globalAlpha = e.alpha == null ? 1 : +e.alpha;
        if (e.kind === 'long') { const a = (e.angle == null ? 45 : e.angle) * Math.PI / 180, n = Math.max(1, Math.round(e.len)); for (let i = 1; i <= n; i++) o.drawImage(s, Math.cos(a) * i, Math.sin(a) * i); }
        else { if (e.kind === 'soft') o.filter = `blur(${e.blur == null ? 8 : e.blur}px)`; o.drawImage(s, e.dx || 0, e.dy || 0); }
      } else if (e.t === 'glow') {
        if ((e.mode || 'outer') === 'outer') { const s = tint(sil, e.paint, box); o.filter = `blur(${e.r}px)`; for (let i = 0; i < (e.strength || 1); i++) o.drawImage(s, 0, 0); }
        else o.drawImage(innerLayer(0, 0, e.r, e.paint, e.strength ? Math.min(1, e.strength * 0.6) : 0.9), 0, 0);
      } else if (e.t === 'inner') o.drawImage(innerLayer(e.dx || 0, e.dy || 0, e.blur == null ? 4 : e.blur, e.paint || '#000', e.alpha == null ? 0.6 : e.alpha), 0, 0);
      else if (e.t === 'bevel') { o.drawImage(innerLayer(e.d, e.d, e.blur == null ? 2 : e.blur, e.hi || 'rgba(255,255,255,.9)', 0.9), 0, 0); o.drawImage(innerLayer(-e.d, -e.d, e.blur == null ? 2 : e.blur, e.lo || 'rgba(0,0,0,.6)', 0.8), 0, 0); }
      else if (e.t === 'chroma') { o.globalCompositeOperation = 'lighter'; o.drawImage(tint(glyph, e.a || '#00E5FF', box), -e.dx, -(e.dy || 0)); o.drawImage(tint(glyph, e.b || '#FF2BD6', box), e.dx, e.dy || 0); }
      else if (e.t === 'plate') { const [px, py] = e.pad || [18, 8], k = e.skew || 0; o.globalAlpha = e.alpha == null ? 1 : +e.alpha; o.fillStyle = paintOf(o, e.paint, box); o.translate(cx, cy); o.transform(1, 0, k, 1, 0, 0);
        o.beginPath(); o.roundRect(-tw / 2 - px - maxOut, -th / 2 - py - maxOut, tw + 2 * (px + maxOut), th + 2 * (py + maxOut), e.r == null ? 6 : e.r); o.fill(); }
      o.restore();
    }
    return { canvas: out, cx, cy, w: tw, h: th };
  }

  /* ================= 資料（main.js 'card_assets'） ================= */
  let loading = null;
  function load(call) {
    if (DB.ok) return Promise.resolve(DB); if (loading) return loading;
    loading = Promise.resolve().then(() => call('card_assets')).then(async j => {
      if (!j || j.error) throw new Error((j && j.error) || LC.t('reel.card.s.load.01'));
      DB.str = j.strings || {}; DB.brand = Array.isArray(j.brand) ? j.brand : [];
      (j.styles || []).forEach(s => { DB.styles[s.key] = s; }); (j.shapes || []).forEach(s => { DB.shapes[s.key] = s; });
      (j.stickers || []).forEach(s => { DB.stickers[s.id] = s; }); DB.svg = j.svg || {};
      DB.cats = (j.cats || []).map(c => c.cat);
      for (const c of j.cats || []) for (const t of c.templates || []) { DB.tpl[t.key] = t; DB.order.push(t.key); }
      await Promise.all((j.textures || []).map(async t => { DB.tex[t.id] = t; if (!t.data) return;
        const img = new Image(); img.src = t.data; try { await img.decode(); } catch (e) { return; }
        const c = mk(img.naturalWidth, img.naturalHeight), x = c.getContext('2d'); x.drawImage(img, 0, 0);
        if (t.kind === 'mask') { const im = x.getImageData(0, 0, c.width, c.height), d = im.data; for (let i = 0; i < d.length; i += 4) { d[i + 3] = d[i]; d[i] = d[i + 1] = d[i + 2] = 255; } x.putImageData(im, 0, 0); }
        t.img = c; delete t.data; }));
      DB.ok = true; return DB;
    }).catch(e => { loading = null; throw e; });
    return loading;
  }
  const str = k => (k && DB.str[k]) || '';
  const isV2 = c => !!c && (c.v === 2 || (Array.isArray(c.layers) && c.text == null));
  const resolve = (o, pal) => {
    if (typeof o === 'string') return /^\$p\d+$/.test(o) ? (pal[+o.slice(2)] || '#FFFFFF') : o;
    if (Array.isArray(o)) return o.map(v => resolve(v, pal));
    if (o && typeof o === 'object') { const r = {}; for (const k in o) r[k] = resolve(o[k], pal); return r; }
    return o;
  };
  const fontId = f => (f && G.TLSHARED && G.TLSHARED.fontEntry(f)) ? f : '';
  const cssFont = (fid, px) => (fid ? '400 ' : '700 ') + Math.max(1, Math.round(px * 100) / 100) + 'px ' + (G.TLSHARED ? G.TLSHARED.fontFamily(fid || null, FALLBACK) : FALLBACK);   /* fontFamily：沒中文的字體後面接後備字型（win87 缺字後備，跟輸出同一份） */

  /* ---------- 貼圖：改色後的 SVG → Image（快取；先 decode 才畫） ---------- */
  const imgCache = {}, MASK = { ctx: null, used: false };   /* MASK＝玻璃形狀的剪影（render 時才有；輸出用） */
  function stickerImg(id, colors) {
    const meta = DB.stickers[id]; if (!meta || !DB.svg[id]) return null;
    const cs = Object.assign({}, meta.colors || {}, colors || {}), key = id + JSON.stringify(cs); if (imgCache[key]) return imgCache[key];
    const doc = new DOMParser().parseFromString(DB.svg[id], 'image/svg+xml'), root = doc.documentElement;
    root.setAttribute('color', cs.c || '#FFFFFF'); root.setAttribute('width', 400); root.setAttribute('height', 400);
    for (const slot of Object.keys(cs)) { if (slot === 'c') continue; doc.querySelectorAll(`[data-fill="${slot}"]`).forEach(e => e.setAttribute('fill', cs[slot])); doc.querySelectorAll(`[data-stroke="${slot}"]`).forEach(e => e.setAttribute('stroke', cs[slot])); }
    const img = new Image(), e = { img, ok: false }; img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(new XMLSerializer().serializeToString(root));
    e.p = img.decode().then(() => { e.ok = true; return img; }, () => { e.ok = false; return null; }); imgCache[key] = e; return e;
  }
  const genCache = {};
  function texImg(src) {
    if (src === 'gen:grid') return genCache.grid || (genCache.grid = (() => { const s = 22, c = mk(s, s), x = c.getContext('2d'); x.strokeStyle = 'rgba(140,190,255,.16)'; x.lineWidth = 1; x.beginPath(); x.moveTo(s - 0.5, 0); x.lineTo(s - 0.5, s); x.moveTo(0, s - 0.5); x.lineTo(s, s - 0.5); x.stroke(); return c; })());
    if (src === 'gen:noise') return genCache.noise || (genCache.noise = (() => { const c = mk(256, 256), x = c.getContext('2d'), R = rng(9), im = x.createImageData(256, 256); for (let i = 0; i < 65536; i++) { const v = R() * 255; im.data.set([v, v, v, R() * 22], i * 4); } x.putImageData(im, 0, 0); return c; })());
    const t = DB.tex[String(src).replace(/^b:tex\//, '')]; return t && t.img;
  }
  function threeSlice(ctx, t, dx, dy, dw, dh) {   /* 三段切：head／tail 固定、mid 延伸；高度等比 */
    const img = t.img, sl = t.slice || { head: [0, img.width * 0.2], mid: [img.width * 0.2, img.width * 0.8], tail: [img.width * 0.8, img.width] }, k = dh / img.height, L = sl.head[1], R = img.width - sl.tail[0];
    const Ld = Math.min(L * k, dw / 2), Rd = Math.min(R * k, dw / 2);
    ctx.drawImage(img, 0, 0, L, img.height, dx, dy, Ld, dh); ctx.drawImage(img, L, 0, sl.mid[1] - L, img.height, dx + Ld, dy, Math.max(0, dw - Ld - Rd), dh); ctx.drawImage(img, sl.tail[0], 0, R, img.height, dx + dw - Rd, dy, Rd, dh);
  }

  /* ================= 字卡 ================= */
  const textLayers = c => (c.layers || []).filter(L => L.type === 'text' && L.on !== false);
  const fieldLayers = c => (c.layers || []).filter(L => (L.type === 'text' || L.type === 'ring') && L.on !== false);   /* cardb2：環形文字的欄位也能在右欄改；打字機字數只算 text 層 */
  function fieldKeys(c) { const out = []; for (const L of fieldLayers(c)) if (out.indexOf(L.field) < 0) out.push(L.field); return out; }
  function typeKeys(c) { const out = []; for (const L of textLayers(c)) if (out.indexOf(L.field) < 0) out.push(L.field); return out; }
  function text(c) { const f = c.fields || {}, ks = fieldKeys(c); return ks.concat(Object.keys(f).filter(k => ks.indexOf(k) < 0)).map(k => String(f[k] || '').trim()).filter(Boolean).join(' '); }   /* = reel_text.card_v2_text */
  function chars(c) { const f = c.fields || {}; let n = 0; for (const k of typeKeys(c)) n += [...String(f[k] || '').replace(/\n/g, '')].length; return n; }   /* = reel_text.card_v2_chars（Python len 算碼點，這裡用 [...] 一樣算碼點） */
  /* ---------- cardb2 分層動態＋循環（= core/reel_text.card_layer_anim／card_loop_card／_loop_vals，tests/test_cardb2.py 對拍）----------
     每個圖層一組 [id, 透明度, dx, dy, 縮放, 旋轉, 揭開比例]；只列跟「不動」不一樣的圖層。進場 rise／write／drop／stamp 依畫的順序錯開，整段超過卡長一半就等比壓縮；退場 sink 由最後一層先走；
     循環 fx.loop 只動標了 lp 的圖層（沒標＝整張卡，loopCard）。 */
  const AN_IN = { rise: [0.62, 0.09], write: [0.55, 0.16], drop: [0.7, 0.1], stamp: [0.38, 0.12] }, AN_OUT_D = 0.28, AN_OUT_STAG = 0.045, LOOP_P = { sway: 1.8, float: 2.4, breathe: 3.2, spin: 16 };
  const cl01 = (v, a = 0, b = 1) => v < a ? a : v > b ? b : v, backE = e => { const x = e - 1; return 1 + 2.70158 * x * x * x + 1.70158 * x * x; }, rd = (v, n) => { const m = Math.pow(10, n), y = v * m; return (Math.abs(y % 1) === 0.5 ? 2 * Math.round(y / 2) : Math.round(y)) / m; };   /* 跟 Python round 一樣：剛好在一半＝取偶數 */
  function loopVals(kind, u) {   /* → [dx, dy, 縮放, 旋轉度] */
    if (kind === 'sway') return [0, 0, 1, 1.6 * Math.sin(2 * Math.PI * u / LOOP_P.sway)];
    if (kind === 'float') return [0, 7 * Math.sin(2 * Math.PI * u / LOOP_P.float), 1, 0];
    if (kind === 'breathe') return [0, 0, 1 + 0.025 * Math.sin(2 * Math.PI * u / LOOP_P.breathe), 0];
    if (kind === 'spin') return [0, 0, 1, (360 * u / LOOP_P.spin) % 360];
    return [0, 0, 1, 0];
  }
  const hasLp = c => (c.layers || []).some(L => L.lp && L.on !== false);
  function loopCard(c, u) {   /* 整張卡的循環 → [dy, 縮放, 旋轉]（有圖層標 lp 就不動整張） */
    const k = c.fx && c.fx.loop; if (!k || k === 'none' || hasLp(c)) return [0, 1, 0]; const d = loopVals(k, u); return [d[1], d[2], d[3]];
  }
  function layerAnim(c, u, dur) {
    const fx = c.fx || {}, fi = fx.in || 'none', fo = fx.out || 'none', lp = fx.loop || 'none'; dur = +(dur != null ? dur : c.dur) || 3;
    const lay = (c.layers || []).filter(L => L.on !== false), useIn = !!AN_IN[fi], useOut = fo === 'sink', lt = lp !== 'none' ? lay.filter(L => L.lp) : [];
    if (!(useIn || useOut || lt.length)) return [];
    const mov = lay.filter(L => !(L.an && L.an.still)), n = mov.length, out = []; let qi = 1, qo = 1;
    if (useIn) { const [D, G] = AN_IN[fi], tot = D + Math.max(0, n - 1) * G; qi = tot > 0 ? Math.min(1, 0.5 * dur / tot) : 1; }
    if (useOut) qo = Math.min(1, 0.45 * dur / (AN_OUT_D + Math.max(0, n - 1) * AN_OUT_STAG));
    for (const L of lay) {
      let a = 1, dx = 0, dy = 0, sc = 1, rot = 0, wipe = 1; const i = mov.indexOf(L);
      if (i >= 0) {
        if (useIn) {
          const [D, G] = AN_IN[fi], d = L.an && L.an.d != null ? +L.an.d : null, d0 = (d != null ? d : i * G) * qi, e = cl01((u - d0) / (D * qi));
          if (fi === 'rise') { a = cl01(e / 0.55); dy = Math.pow(1 - e, 3) * 44; }
          else if (fi === 'write') { if (L.type === 'text' || L.type === 'ring') { a = e > 0 ? 1 : 0; wipe = 1 - Math.pow(1 - e, 2); } else { a = cl01(e / 0.6); sc = 0.94 + 0.06 * (1 - Math.pow(1 - e, 3)); } }
          else if (fi === 'drop') { a = cl01(e / 0.25); dy = 170 * (backE(e) - 1); }
          else if (fi === 'stamp') { a = cl01(e / 0.2); sc = 1 + 0.7 * Math.pow(1 - e, 3); rot = -9 * Math.pow(1 - e, 3); }
        }
        if (useOut) { const j = n - 1 - i, e = cl01((u - (dur - (AN_OUT_D + (n - 1) * AN_OUT_STAG) * qo + j * AN_OUT_STAG * qo)) / (AN_OUT_D * qo)); a *= 1 - e * e; dy += 22 * e * e; }
      }
      if (lt.indexOf(L) >= 0) { const v = loopVals(lp, u); dx += v[0]; dy += v[1]; sc *= v[2]; rot += v[3]; }
      if (a < 0.9995 || Math.abs(dx) > 0.04 || Math.abs(dy) > 0.04 || Math.abs(sc - 1) > 0.0005 || Math.abs(rot) > 0.004 || wipe < 0.9995) out.push([L.id, rd(a, 3), rd(dx, 1), rd(dy, 1), rd(sc, 3), rd(rot, 2), rd(wipe, 3)]);
    }
    return out;
  }
  function fields(c) {   /* 右欄欄位：樣板有定義就照樣板（標籤、字數上限），沒有就依文字圖層 */
    const t = c && c.tpl && DB.tpl[c.tpl], ks = fieldKeys(c || {}), out = [];
    for (const k of ks) { const d = t && (t.fields || []).find(f => f.key === k); out.push({ key: k, label: (d && str(d.label_key)) || str('card.f.' + k) || k, max: (d && d.max) || 40, sample: (d && str(d.sample_key)) || '' }); }
    return out;
  }
  const textFx = L => { if (L.fx && L.fx.length) return L.fx; const st = DB.styles[L.style]; if (!st) return [{ t: 'fill', paint: '#fff' }]; const part2 = L.field === 'sub' ? (st.sub || st.title) : st.title; return (part2 && part2.fx) || [{ t: 'fill', paint: '#fff' }]; };
  /* cardb1 文字字型串：L.wght＋可變字型＝帶範圍的別名；沒選字型（系統中文）＝直接用字重；固定字型＝照舊 */
  function textFont(fid, wght, px) {
    const p = Math.max(1, Math.round(px * 100) / 100) + 'px ', T = G.TLSHARED, v = wght && fid && T && T.fontWeightCss && T.fontWeightCss(fid, wght, FALLBACK);
    if (v) return v.weight + ' ' + p + v.family;
    return wght && !fid ? Math.round(wght) + ' ' + p + FALLBACK : cssFont(fid, px);
  }
  const takeChars = (s, n) => { let out = '', c = 0; for (const ch of s) { if (ch !== '\n') { if (c >= n) break; c++; } out += ch; } return [out.replace(/\n+$/, ''), c]; };   /* 打字機：換行不算字（＝chars） */
  /* ---------- cardb2 自動填字：字太多先換行（最多 maxl 行）、再縮字（最小 minr 倍）塞進 fitw 寬；字少＝一個字也不動 ---------- */
  const NO_START = '，。、；：！？）」』】》〕…～,.;:!?)]}%';
  const CJK_RE = /[㐀-鿿぀-ヿ가-힯]/;
  function breakInto(t, n, meas) {
    if (n <= 1) return [t];
    const cjk = CJK_RE.test(t) || !/\s/.test(t), toks = cjk ? [...t] : t.split(/\s+/).filter(Boolean), jn = cjk ? '' : ' ', target = meas(toks.join(jn)) / n, lines = []; let cur = '';
    for (const tok of toks) {
      const cand = cur ? cur + jn + tok : tok;
      if (cur && meas(cand) > target * 1.02 && lines.length < n - 1 && NO_START.indexOf(tok) < 0) { lines.push(cur); cur = tok; } else cur = cand;
    }
    lines.push(cur); return lines;
  }
  function fitText(L, t, k, fid) {   /* → {t（可能插了 \n）, size} */
    const pr = mk(4, 4).getContext('2d'), tr = (L.track || 0) * k; pr.font = textFont(fid, L.wght, L.size * k); pr.letterSpacing = tr + 'px';
    const meas = s => Math.max(0, pr.measureText(s).width - (s ? tr : 0)), maxw = L.fitw * k, maxl = Math.max(1, L.maxl || 1), minr = L.minr || 0.55, width = ls => Math.max(1, ...ls.map(meas));
    if (/\n/.test(t)) return { t, size: L.size * cl01(maxw / width(t.split('\n')), minr, 1) };
    let best = null;
    for (let n = 1; n <= maxl; n++) { const ls = breakInto(t, n, meas), q = Math.min(1, maxw / width(ls)); best = { t: ls.join('\n'), q }; if (q >= 0.8) break; }
    return { t: best.t, size: L.size * cl01(best.q, minr, 1) };
  }
  /* 欄位文字（編輯中空白＝範例字淡灰；打字機＝只畫前 kch 個字，從整塊左緣長出來）
     位置：L.x／L.y＝靠邊那一點（align：置中＝中心、left＝左緣、right＝右緣）＋第一行中線；多行往下長。L.at＝{to, x:l|c|r, y:t|m|b}：x／y 改成相對另一個圖層矩形上那一點的位移 */
  function layout(c, k, o) {
    const pal = (c.palette && c.palette.length) ? c.palette : ((DB.tpl[c.tpl] || {}).palettes || [[]])[0] || [], layers = resolve((c.layers || []).filter(L => L.on !== false), pal);
    const f = c.fields || {}, defs = fields(c), texts = {}, rects = {}; let left = o && o.kch != null ? o.kch : 1e9;
    for (const L of layers.filter(L => L.type === 'text')) {
      let t = String(f[L.field] == null ? '' : f[L.field]).replace(/\r/g, ''), ghost = false; t = L.multi ? t.replace(/\n+$/, '') : t.replace(/\n/g, ' ');
      if (!t.trim()) { if (!(o && o.full)) continue; const d = defs.find(q => q.key === L.field); t = (d && d.sample) || ''; if (!L.multi) t = t.replace(/\n/g, ' '); ghost = true; if (!t) continue; }
      if (L.upper) t = t.toUpperCase();
      const fid = fontId(L.font); let sz = L.size; if (L.fitw > 0) { const q = fitText(L, t, k, fid); t = q.t; sz = q.size; }
      let vis = t; if (!ghost) { const q = takeChars(t, Math.max(0, left)); vis = q[0]; left -= q[1]; }
      const font = textFont(fid, L.wght, sz * k), fx = ghost ? [{ t: 'fill', paint: 'rgba(154,154,154,0.9)' }] : scaleFx(textFx(L), k);
      const opt = { font, size: sz * k, track: (L.track || 0) * k, align: L.align || 'center', lh: L.lh || 1.25, jit: L.jit || null };
      const full = renderText(t, opt, fx);
      texts[L.id] = { L, t, vis, fid, font, fx, opt, r: full, w: full.w / k, h: full.h / k, sz };
    }
    const edge = (a, w) => a === 'left' ? w / 2 : a === 'right' ? -w / 2 : 0;
    const rectOf = id => { if (rects[id]) return rects[id]; const q = layers.find(L => L.id === id); return { x: (q && q.x) || 0, y: (q && q.y) || 0, w: 0, h: 0 }; };   /* 目標沒畫出來（欄位空）＝退成它的定位點 */
    const base = L => { if (!L.at) return [0, 0]; const R = rectOf(L.at.to); return [R.x + ({ c: 0.5, r: 1 }[L.at.x] || 0) * R.w, R.y + ({ m: 0.5, b: 1 }[L.at.y] || 0) * R.h]; };
    const done = id => { const T = texts[id]; rects[id] = { x: T.x - T.w / 2, y: T.y - T.h / 2, w: T.w, h: T.h }; };
    const st = c.stack, inStack = st && Array.isArray(st.items) ? st.items.filter(id => texts[id]) : [];
    if (inStack.length) {
      const H = inStack.reduce((a, id) => a + texts[id].h, 0) + (st.gap || 0) * (inStack.length - 1); let top = (st.y || 0) - H / 2;
      for (const id of inStack) { const T = texts[id]; T.x = (st.x || 0) + (T.L.x || 0) + edge(st.align, T.w); T.y = top + T.h / 2 + (T.L.y || 0); top += T.h + (st.gap || 0); done(id); }
    }
    for (const id in texts) { const T = texts[id]; if (T.x != null) continue; const [bx, by] = base(T.L); T.x = bx + (T.L.x || 0) + edge(T.L.align, T.w); T.y = by + (T.L.y || 0) + (T.h - T.sz) / 2; done(id); }
    const rings = {};   /* cardb2 環形文字（圓章）：字沿半徑 r 的圓排，字距自動撐滿 span 度（最多放寬 2.2 倍；字太多就縮字） */
    for (const L of layers.filter(L => L.type === 'ring')) {
      let t = String(f[L.field] == null ? '' : f[L.field]).replace(/\s+/g, ' ').trim(), ghost = false;
      if (!t) { if (!(o && o.full)) continue; const d = defs.find(q => q.key === L.field); t = String((d && d.sample) || '').replace(/\s+/g, ' ').trim(); ghost = true; if (!t) continue; }
      if (L.upper) t = t.toUpperCase();
      const chs = [...t], fid = fontId(L.font), pr = mk(4, 4).getContext('2d'), tr = L.track || 0, span0 = L.span || 360, span = span0 >= 359 ? span0 - 18 : span0, dir = L.dir === -1 ? -1 : 1, R0 = L.r || 200, nat = (180 / Math.PI) / R0;
      pr.font = textFont(fid, L.wght, L.size * k); let size = L.size, adv = chs.map(ch => pr.measureText(ch).width / k + tr), tot = adv.reduce((a, b) => a + b, 0);
      if (tot * nat > span) { const q = Math.max(0.5, span / (tot * nat)); size = L.size * q; adv = adv.map(v => v * q); tot *= q; }
      const g = Math.min(2.2, span / (tot * nat)), start = (span - tot * nat * g) / 2 + (span0 - span) / 2, fx = ghost ? [{ t: 'fill', paint: 'rgba(154,154,154,0.9)' }] : scaleFx(textFx(L), k), font = textFont(fid, L.wght, size * k), opt = { font, size: size * k, track: 0, align: 'center', lh: 1.25, jit: null };
      let cum = 0; const items = [];
      chs.forEach((ch, i) => { const ang = (L.a0 || 0) + dir * (start + (cum + adv[i] / 2) * nat * g); cum += adv[i]; if (ch.trim()) items.push({ ang, r: renderText(ch, opt, fx) }); });
      const [bx, by] = base(L), cx = bx + (L.x || 0), cy = by + (L.y || 0), half = R0 + size;
      rects[L.id] = { x: cx - half, y: cy - half, w: half * 2, h: half * 2 }; rings[L.id] = { L, items, cx, cy, R: R0, dir };
    }
    for (const L of layers.filter(L => L.type === 'shape')) {
      if (L.fit) {
        const rs = (L.fit.to || []).map(id => rects[id]).filter(Boolean);
        const u = rs.length ? rs.reduce((a, r) => ({ x0: Math.min(a.x0, r.x), y0: Math.min(a.y0, r.y), x1: Math.max(a.x1, r.x + r.w), y1: Math.max(a.y1, r.y + r.h) }), { x0: 1e9, y0: 1e9, x1: -1e9, y1: -1e9 }) : { x0: -100, y0: -40, x1: 100, y1: 40 };
        const [px, py] = L.fit.pad || [40, 20], [mw, mh] = L.fit.min || [0, 0], fixed = L.fit.fixed || [];
        const w = fixed[0] || Math.max(mw, u.x1 - u.x0 + 2 * px), h = fixed[1] || Math.max(mh, u.y1 - u.y0 + 2 * py), cx0 = (u.x0 + u.x1) / 2 + (L.x || 0), cy0 = (u.y0 + u.y1) / 2 + (L.y || 0);
        rects[L.id] = { x: cx0 - w / 2, y: cy0 - h / 2, w, h };
      } else if (L.box) { const B = rects[L.box.to]; if (!B) continue; const [a, b, cc, d] = L.box.rect || [0, 0, 1, 1], q = L.box.px || [0, 0, 0, 0]; rects[L.id] = { x: B.x + a * B.w + q[0], y: B.y + b * B.h + q[1], w: cc * B.w + q[2], h: d * B.h + q[3] }; }
      else { const [bx, by] = base(L), w = L.w || 200, h = L.h || 100; rects[L.id] = { x: bx + (L.x || 0) - w / 2, y: by + (L.y || 0) - h / 2, w, h }; }
    }
    return { layers, texts, rects, rings };
  }
  /* cardb1：改對齊，畫面上的位置不跳（x 是「靠邊那一點」，換邊就把差值補進 x）。堆疊裡的層＝整疊一起靠同一邊 */
  function setAlign(c, id, a) {
    const off = (al, w) => al === 'left' ? -w / 2 : al === 'right' ? w / 2 : 0, r2d = v => Math.round(v * 10) / 10;   /* 靠邊點相對整塊中心 */
    const Y = layout(c, 1, { full: true }), st = c.stack, inStack = !!(st && (st.items || []).indexOf(id) >= 0), L = (c.layers || []).find(q => q.id === id); if (!L) return;
    if (inStack) {
      const ids = st.items.filter(i => Y.texts[i]), W = Math.max(0, ...ids.map(i => Y.texts[i].w)), old = st.align || 'center';
      c.stack = Object.assign({}, st, { align: a, x: r2d((st.x || 0) + off(a, W) - off(old, W)) });
      c.layers = c.layers.map(q => ids.indexOf(q.id) >= 0 ? Object.assign({}, q, { align: a }) : q); return;
    }
    const w = Y.texts[id] ? Y.texts[id].w : 0, old = L.align || 'center';
    L.x = r2d((L.x || 0) + off(a, w) - off(old, w)); L.align = a;
  }
  function shapeP(L) { const sh = DB.shapes[L.shape], p = {}; if (sh) for (const k in sh.params || {}) { const d = sh.params[k].default; if (d != null) p[k] = clone(d); } return Object.assign(p, clone(L.p || {})); }
  /* 形狀（v2.js drawShape 改成裝置像素）：ctx 原點＝字卡中心（裝置像素）；R＝1080 基準矩形；路徑用 1080 基準＋setTransform(k) 畫，模糊／位移 × k */
  function drawShape(ctx, L, R, k) {
    const w = R.w, h = R.h, M = 170, Md = M * k, p = shapeP(L), parts = shapeParts(L.shape, w, h, p), mains = parts.filter(q => q.role === 'main').map(q => new Path2D(q.d));
    const fx = (L.fx || []).filter(e => e.on !== false), maskT = L.mask && DB.tex[String(L.mask.src).replace(/^b:tex\//, '')], mask = maskT && maskT.img ? maskT : null;
    const sumOut = fx.filter(e => e.t === 'stroke' && (e.pos || 'outside') === 'outside').reduce((a, e) => a + e.w, 0), roles = L.roles || {}, boxD = { x: Md, y: Md, w: w * k, h: h * k };
    const silhouette = r => { const c = mk((w + 2 * M) * k, (h + 2 * M) * k), x = c.getContext('2d'); x.setTransform(k, 0, 0, k, Md, Md); x.fillStyle = x.strokeStyle = '#fff';
      if (mask) threeSlice(x, mask, 0, 0, w, h); else { mains.forEach(P => x.fill(P)); if (r > 0) { x.lineWidth = r * 2; x.lineJoin = 'round'; mains.forEach(P => x.stroke(P)); } } return c; };
    ctx.save(); ctx.translate((R.x + w / 2) * k, (R.y + h / 2) * k); if (L.rot) ctx.rotate(L.rot * Math.PI / 180); ctx.translate(-w / 2 * k, -h / 2 * k); ctx.globalAlpha *= L.alpha == null ? 1 : L.alpha;
    let mainsDone = false;
    const unit = () => { ctx.scale(k, k); };   /* 之後畫路徑用 1080 基準 */
    const surface = () => {
      if ((L.tex || L.gloss) && mains.length && !mask) { ctx.save(); unit(); const clip = new Path2D(); mains.forEach(P => clip.addPath(P)); ctx.clip(clip);
        if (L.tex) { const im = texImg(L.tex.src); if (im) { ctx.globalCompositeOperation = L.tex.blend || 'multiply'; ctx.globalAlpha = L.tex.alpha == null ? 1 : L.tex.alpha; ctx.fillStyle = ctx.createPattern(im, 'repeat'); ctx.fillRect(-20, -20, w + 40, h + 40); } }
        if (L.gloss) { ctx.globalCompositeOperation = 'source-over'; ctx.globalAlpha = 1; const g = ctx.createLinearGradient(0, 0, 0, h); g.addColorStop(0, 'rgba(255,255,255,.28)'); g.addColorStop(0.5, 'rgba(255,255,255,0)'); ctx.fillStyle = g; ctx.fillRect(0, 0, w, h); }
        ctx.restore(); }
      if (L.inline) { const i = L.inline.inset, P = shapeParts(L.shape, w - 2 * i, h - 2 * i, p).filter(q => q.role === 'main'); ctx.save(); unit(); ctx.translate(i, i); ctx.strokeStyle = paintOf(ctx, L.inline.paint, { x: 0, y: 0, w, h }); ctx.lineWidth = L.inline.lw; P.forEach(q => ctx.stroke(new Path2D(q.d))); ctx.restore(); }
    };
    const drawMains = () => {
      mainsDone = true; let cum = 0; const sil = silhouette(sumOut);
      for (const e of fx) {
        ctx.save(); ctx.globalAlpha *= e.alpha == null ? 1 : e.alpha;
        if (e.t === 'shadow') { const s = tint(sil, e.paint || '#000', boxD);
          if (e.kind === 'long') { const a = (e.angle == null ? 45 : e.angle) * Math.PI / 180, n = Math.max(1, Math.round(e.len * k)); for (let i = 1; i <= n; i++) ctx.drawImage(s, Math.cos(a) * i - Md, Math.sin(a) * i - Md); }
          else { if (e.kind === 'soft') ctx.filter = `blur(${(e.blur == null ? 8 : e.blur) * k}px)`; ctx.drawImage(s, (e.dx || 0) * k - Md, (e.dy || 0) * k - Md); } }
        else if (e.t === 'glow') { const s = tint(sil, e.paint, boxD); ctx.filter = `blur(${e.r * k}px)`; for (let i = 0; i < (e.strength || 1); i++) ctx.drawImage(s, -Md, -Md); }
        else if (e.t === 'stroke' && (e.pos || 'outside') === 'outside') { const ring = silhouette(cum + e.w), rx = ring.getContext('2d'); rx.globalCompositeOperation = 'destination-out'; rx.drawImage(silhouette(cum), 0, 0); cum += e.w; ctx.drawImage(tint(ring, e.paint, boxD), -Md, -Md); }
        else if (e.t === 'stroke') { unit(); ctx.strokeStyle = paintOf(ctx, e.paint, { x: 0, y: 0, w, h }); ctx.lineJoin = 'round';
          if (e.pos === 'inside') { const clip = new Path2D(); mains.forEach(P => clip.addPath(P)); ctx.clip(clip); ctx.lineWidth = e.w * 2; } else ctx.lineWidth = e.w; mains.forEach(P => ctx.stroke(P)); }
        else if (e.t === 'fill') {
          if (mask) { const c = mk(w * k, h * k), x = c.getContext('2d'); x.setTransform(k, 0, 0, k, 0, 0); threeSlice(x, mask, 0, 0, w, h); x.globalCompositeOperation = 'source-in'; x.fillStyle = paintOf(x, e.paint, { x: 0, y: 0, w, h }); x.fillRect(0, 0, w, h); ctx.drawImage(c, 0, 0); }
          else { unit(); ctx.fillStyle = paintOf(ctx, e.paint, { x: 0, y: 0, w, h }); mains.forEach(P => ctx.fill(P)); }
          ctx.restore(); ctx.save(); surface();
        } else if (e.t === 'inner') { const c = mk(w * k, h * k), x = c.getContext('2d'); x.setTransform(k, 0, 0, k, 0, 0); x.fillStyle = '#000'; x.fillRect(-40, -40, w + 80, h + 80); x.globalCompositeOperation = 'destination-out'; x.translate(e.dx || 0, e.dy || 0); mains.forEach(P => x.fill(P));
          const o = mk(w * k, h * k), ox = o.getContext('2d'); ox.filter = `blur(${(e.blur == null ? 4 : e.blur) * k}px)`; ox.drawImage(c, 0, 0); ox.filter = 'none'; ox.globalCompositeOperation = 'source-in'; ox.fillStyle = paintOf(ox, e.paint || '#000', { x: 0, y: 0, w: w * k, h: h * k }); ox.fillRect(0, 0, w * k, h * k);
          ox.globalCompositeOperation = 'destination-in'; ox.setTransform(k, 0, 0, k, 0, 0); mains.forEach(P => ox.fill(P)); ctx.globalAlpha *= e.alpha == null ? 0.6 : 1; ctx.drawImage(o, 0, 0); }
        else if (e.t === 'glass') {   /* cardb2 霧面玻璃：染色＋上緣高光＋顆粒＋邊光；輸出時底下畫面的模糊靠 MASK（形狀剪影）由 ffmpeg 補，預覽取不到底下畫面＝只有這幾層 */
          const ga = e.alpha == null ? 1 : e.alpha, base = ga > 0 ? ctx.globalAlpha / ga : ctx.globalAlpha, clip = new Path2D(); mains.forEach(P => clip.addPath(P)); ctx.globalAlpha = base;
          ctx.drawImage(tint(sil, e.paint || 'rgba(255,255,255,0.22)', boxD), -Md, -Md);
          ctx.save(); unit(); ctx.clip(clip); const sh = e.shine == null ? 0.5 : e.shine, gr = e.grain == null ? 0.25 : e.grain;
          if (sh > 0) { const g = ctx.createLinearGradient(0, 0, 0, h); g.addColorStop(0, `rgba(255,255,255,${0.42 * sh})`); g.addColorStop(0.5, 'rgba(255,255,255,0)'); ctx.fillStyle = g; ctx.fillRect(-4, -4, w + 8, h + 8); }
          if (gr > 0) { const im = texImg('gen:noise'); if (im) { ctx.globalAlpha = base * Math.min(1, gr * 3); ctx.fillStyle = ctx.createPattern(im, 'repeat'); ctx.fillRect(-4, -4, w + 8, h + 8); } }
          ctx.restore(); ctx.save(); unit(); ctx.clip(clip); ctx.globalAlpha = base; ctx.strokeStyle = e.edge || 'rgba(255,255,255,0.4)'; ctx.lineWidth = 3; ctx.lineJoin = 'round'; mains.forEach(P => ctx.stroke(P)); ctx.restore();
          if (MASK.ctx) { const m = MASK.ctx; m.save(); m.setTransform(ctx.getTransform()); m.globalAlpha = base; m.drawImage(sil, -Md, -Md); m.restore(); MASK.used = true; }
        }
        ctx.restore();
      }
      if (!fx.some(e => e.t === 'fill')) surface();
    };
    for (const q of parts) {
      if (q.role === 'main') { if (!mainsDone) drawMains(); continue; }
      ctx.save(); unit(); if (q.dx || q.dy) ctx.translate(q.dx || 0, q.dy || 0); ctx.globalAlpha *= q.alpha == null ? 1 : q.alpha; const P = new Path2D(q.d);
      if (q.role === 'line') { ctx.strokeStyle = paintOf(ctx, q.color || roles.line || '#fff', { x: 0, y: 0, w, h }); ctx.lineWidth = q.lw || 3; ctx.lineCap = 'round'; ctx.lineJoin = 'round'; ctx.stroke(P); }
      else { ctx.fillStyle = paintOf(ctx, roles[q.role] || '#888', { x: 0, y: 0, w, h }); ctx.fill(P); }
      ctx.restore();
    }
    if (!mainsDone && mask) drawMains();
    ctx.restore();
  }
  /* 畫的範圍估計 [x0,y0,x1,y1]（裝置像素、原點＝字卡中心，含特效外擴；形狀多留 175 基準 px 給尾巴／陰影／發光；有分層動態＝再放大給位移與縮放） */
  function extent(Y, k, AN) {
    const ext = [1e9, 1e9, -1e9, -1e9], grow = (x0, y0, x1, y1) => { ext[0] = Math.min(ext[0], x0); ext[1] = Math.min(ext[1], y0); ext[2] = Math.max(ext[2], x1); ext[3] = Math.max(ext[3], y1); };
    for (const L of Y.layers) {
      if (L.type === 'shape' && Y.rects[L.id]) { const R = Y.rects[L.id], m = 175; grow((R.x - m) * k, (R.y - m) * k, (R.x + R.w + m) * k, (R.y + R.h + m) * k); }
      else if (L.type === 'text' && Y.texts[L.id]) { const T = Y.texts[L.id], r = T.r, x = T.x * k, y = T.y * k, rr = Math.hypot(r.canvas.width, r.canvas.height) / 2 + Math.abs(Math.tan((L.skew || 0) * Math.PI / 180)) * r.canvas.height / 2; grow(x - rr, y - rr, x + rr, y + rr); }
      else if (L.type === 'ring' && Y.rings[L.id]) { const q = Y.rings[L.id], rr = (q.R + L.size * 1.6) * k; grow(q.cx * k - rr, q.cy * k - rr, q.cx * k + rr, q.cy * k + rr); }
      else if (L.type === 'sticker') { const A = L.anchor || {}, B = Y.rects[A.to] || { x: 0, y: 0, w: 0, h: 0 }, at = A.at || [0.5, 0.5], d = A.d || [0, 0], sz = (L.size || 100) * k * 0.75, cx = (B.x + at[0] * B.w + d[0]) * k, cy = (B.y + at[1] * B.h + d[1]) * k; grow(cx - sz, cy - sz, cx + sz, cy + sz); }
    }
    if (ext[0] < ext[2] && AN) { const m = 0.4 * Math.max(ext[2] - ext[0], ext[3] - ext[1]) + 200 * k; ext[0] -= m; ext[1] -= m; ext[2] += m; ext[3] += m; }
    return ext[0] < ext[2] ? ext : null;
  }
  /* cardb2 圖層動態：ctx.save 之後套透明度／位移／旋轉／縮放（以圖層中心 px,py 為軸）／由左揭開；回 false＝這層現在看不到（呼叫端 restore 後略過） */
  function animOn(ctx, AN, id, px, py, k, bw, bh) {
    ctx.save(); const e = AN && AN[id]; if (!e) return true; if (e[1] <= 0.002) return false;
    ctx.globalAlpha *= e[1]; ctx.translate(px + e[2] * k, py + e[3] * k); if (e[5]) ctx.rotate(e[5] * Math.PI / 180); if (e[4] !== 1) ctx.scale(e[4], e[4]); ctx.translate(-px, -py);
    if (e[6] < 0.9995) { ctx.beginPath(); ctx.rect(px - bw / 2 - 6 * k, py - bh / 2 - 300 * k, bw * e[6] + 6 * k, bh + 600 * k); ctx.clip(); }
    return true;
  }
  /* 整張字卡畫到 ctx（原點＝字卡中心，裝置像素）；Y＝layout(c, k, o)；AN＝{圖層 id: [id, a, dx, dy, s, rot, wipe]}（st[8]） */
  function drawCard(ctx, Y, k, AN) {
    for (const L of Y.layers) {
      if (L.type === 'shape' && Y.rects[L.id]) { const R = Y.rects[L.id]; if (!animOn(ctx, AN, L.id, (R.x + R.w / 2) * k, (R.y + R.h / 2) * k, k, R.w * k, R.h * k)) { ctx.restore(); continue; } drawShape(ctx, L, R, k); ctx.restore(); }
      else if (L.type === 'text' && Y.texts[L.id]) {
        const T = Y.texts[L.id]; let r = T.r, x = T.x * k;
        let y = T.y * k; if (T.vis !== T.t) { if (!T.vis) continue; r = renderText(T.vis, T.opt, T.fx); x = x - T.r.w / 2 + r.w / 2; y = y - T.r.h / 2 + r.h / 2; }   /* 打字機：從整塊左上角長出來 */
        if (!animOn(ctx, AN, L.id, T.x * k, T.y * k, k, T.r.canvas.width, T.r.canvas.height)) { ctx.restore(); continue; }
        ctx.save(); ctx.globalAlpha *= T.L.alpha == null ? 1 : T.L.alpha; ctx.translate(x, y); if (T.L.rot) ctx.rotate(T.L.rot * Math.PI / 180); if (T.L.skew) ctx.transform(1, 0, Math.tan(T.L.skew * Math.PI / 180), 1, 0, 0);
        ctx.drawImage(r.canvas, -r.cx, -r.cy); ctx.restore(); ctx.restore();
      } else if (L.type === 'ring' && Y.rings[L.id]) {
        const q = Y.rings[L.id]; if (!animOn(ctx, AN, L.id, q.cx * k, q.cy * k, k, 2 * (q.R + L.size) * k, 2 * (q.R + L.size) * k)) { ctx.restore(); continue; }
        ctx.save(); ctx.globalAlpha *= L.alpha == null ? 1 : L.alpha; ctx.translate(q.cx * k, q.cy * k); if (L.rot) ctx.rotate(L.rot * Math.PI / 180);
        for (const it of q.items) { const th = it.ang * Math.PI / 180; ctx.save(); ctx.translate(Math.sin(th) * q.R * k, -Math.cos(th) * q.R * k); ctx.rotate(q.dir === -1 ? th + Math.PI : th); ctx.drawImage(it.r.canvas, -it.r.cx, -it.r.cy); ctx.restore(); }
        ctx.restore(); ctx.restore();
      } else if (L.type === 'sticker') {
        const A = L.anchor || {}; if (A.to && !Y.rects[A.to] && Y.layers.some(q => q.id === A.to)) continue;   /* 貼的那一層沒畫（欄位空）＝貼圖也不畫 */
        const B = Y.rects[A.to] || { x: 0, y: 0, w: 0, h: 0 }, at = A.at || [0.5, 0.5], d = A.d || [0, 0], id = String(L.src || '').replace(/^b:/, ''), meta = DB.stickers[id];
        const e = stickerImg(id, L.colors); if (!e || !e.ok) continue; const sz = (L.size || (meta && meta.size) || 100) * k, cx = (B.x + at[0] * B.w + d[0]) * k, cy = (B.y + at[1] * B.h + d[1]) * k;
        if (!animOn(ctx, AN, L.id, cx, cy, k, sz, sz)) { ctx.restore(); continue; }
        ctx.save(); ctx.globalAlpha *= L.alpha == null ? 1 : L.alpha; ctx.translate(cx, cy); ctx.rotate((L.rot || 0) * Math.PI / 180); ctx.drawImage(e.img, -sz / 2, -sz / 2, sz, sz); ctx.restore(); ctx.restore();
      }
    }
  }
  /* 透明邊裁掉（alpha 掃描）→ [x0,y0,x1,y1]（canvas 像素，含）；全透明＝null */
  function tight(cv) {
    const W = cv.width, H = cv.height, d = cv.getContext('2d').getImageData(0, 0, W, H).data; let x0 = W, y0 = H, x1 = -1, y1 = -1;
    for (let y = 0; y < H; y++) { const r = y * W * 4; let any = false; for (let x = 0; x < W; x++) if (d[r + x * 4 + 3]) { any = true; if (x < x0) x0 = x; break; } if (!any) continue; if (y < y0) y0 = y; y1 = y; for (let x = W - 1; x >= 0; x--) if (d[r + x * 4 + 3]) { if (x > x1) x1 = x; break; } }
    return x1 < 0 ? null : [x0, y0, x1 + 1, y1 + 1];
  }
  /* 版面座標畫布寬（H1：直式 1080、橫式 1920；＝overlay_gl.js canvas()；renderPlan 的項目帶 bw） */
  const landOut = () => !!(G.ReelOverlay && G.ReelOverlay.canvas && G.ReelOverlay.canvas().land);   /* cardb2：橫式輸出＝樣板的 size_l（橫式建議大小 %）、place_l（橫式建議位置） */
  const canvasW = () => (G.ReelOverlay && G.ReelOverlay.canvas ? G.ReelOverlay.canvas().w : 1080);
  /* 主入口：st＝[a, sc, dy, kch, x, y, size%, rot]（reel_text.card_v2_frame）；W＝畫布寬像素（座標畫布寬 × 倍率）。o.full＝編輯中；o.even＝左上角對齊偶數；o.bw＝座標畫布寬 */
  function render(c, st, W, o) {
    o = o || {}; const a = st[0], sc = st[1], dy = st[2], kch = st[3], x = st[4], y = st[5], size = st[6], rot = st[7] || 0;
    if (!(a > 0.004) || !(sc >= 0.02)) return null;
    const kk = W / (o.bw || canvasW()), k = kk * (size / 100) * sc; if (!(k > 0.001)) return null;
    const AN = Array.isArray(st[8]) && st[8].length && !o.full ? Object.fromEntries(st[8].map(e => [e[0], e])) : null;   /* cardb2：分層動態（編輯中不動） */
    const Y = layout(c, k, { kch: o.full ? null : kch, full: o.full }), ext = extent(Y, k, AN); if (!ext) return null;
    const ex = [Math.floor(ext[0]) - 2, Math.floor(ext[1]) - 2, Math.ceil(ext[2]) + 2, Math.ceil(ext[3]) + 2];
    const cv = mk(ex[2] - ex[0], ex[3] - ex[1]), cx = cv.getContext('2d'); cx.translate(-ex[0], -ex[1]);
    const glassy = !o.nomask && Y.layers.some(L => L.type === 'shape' && (L.fx || []).some(e => e.t === 'glass' && e.on !== false)); let mcv = null;
    if (glassy) { mcv = mk(cv.width, cv.height); mcv.getContext('2d').translate(-ex[0], -ex[1]); MASK.ctx = mcv.getContext('2d'); MASK.used = false; }
    try { drawCard(cx, Y, k, AN); } finally { MASK.ctx = null; }
    const tb = tight(cv); if (!tb) return null;
    const lx0 = ex[0] + tb[0], ly0 = ex[1] + tb[1], lx1 = ex[0] + tb[2], ly1 = ex[1] + tb[3];   /* 字卡中心為原點的裝置像素範圍 */
    const CX = x * kk, CY = (y + dy) * kk, th = rot * Math.PI / 180, cs = Math.cos(th), sn = Math.sin(th);
    const cor = [[lx0, ly0], [lx1, ly0], [lx1, ly1], [lx0, ly1]].map(([px, py]) => [CX + px * cs - py * sn, CY + px * sn + py * cs]);
    let X0 = Math.floor(Math.min(...cor.map(q => q[0]))) - (rot ? 1 : 0), Y0 = Math.floor(Math.min(...cor.map(q => q[1]))) - (rot ? 1 : 0);
    const X1 = Math.ceil(Math.max(...cor.map(q => q[0]))) + (rot ? 1 : 0), Y1 = Math.ceil(Math.max(...cor.map(q => q[1]))) + (rot ? 1 : 0);
    if (o.even) { X0 -= ((X0 % 2) + 2) % 2; Y0 -= ((Y0 % 2) + 2) % 2; }
    const out = mk(X1 - X0, Y1 - Y0), ox = out.getContext('2d'); ox.globalAlpha = clamp(a, 0, 1); ox.translate(CX - X0, CY - Y0); if (rot) ox.rotate(th);
    ox.drawImage(cv, tb[0], tb[1], tb[2] - tb[0], tb[3] - tb[1], lx0, ly0, lx1 - lx0, ly1 - ly0);
    let mask = null;   /* 玻璃剪影：跟字卡同一個位置、同一組縮放旋轉與透明度；輸出時 ffmpeg 拿它把底下畫面模糊 */
    if (mcv && MASK.used) { mask = mk(out.width, out.height); const mo = mask.getContext('2d'); mo.globalAlpha = clamp(a, 0, 1); mo.translate(CX - X0, CY - Y0); if (rot) mo.rotate(th); mo.drawImage(mcv, tb[0], tb[1], tb[2] - tb[0], tb[3] - tb[1], lx0, ly0, lx1 - lx0, ly1 - ly0); }
    return { canvas: out, x: X0, y: Y0, w: out.width, h: out.height, mask };
  }
  /* 範圍（1080 基準、相對中心、含大小 %，不含特效外擴、不含旋轉）：文字＋形狀矩形＋貼圖；快取 */
  const bbCache = new Map(), fontsGen = () => (G.TLSHARED && G.TLSHARED.fontsGen) ? G.TLSHARED.fontsGen() : 0;   /* 字型清單重讀（下載完、加字型）＝重量 */
  function bbox(c) {
    const key = JSON.stringify([c.layers, c.fields, c.palette, c.stack, (c.style || {}).size, fontsGen()]); let b = bbCache.get(key);
    if (!b) { const Y = layout(c, 1, { full: true }); b = [1e9, 1e9, -1e9, -1e9];
      for (const id in Y.rects) { const R = Y.rects[id]; b = [Math.min(b[0], R.x), Math.min(b[1], R.y), Math.max(b[2], R.x + R.w), Math.max(b[3], R.y + R.h)]; }
      if (!(b[0] < b[2])) b = [-100, -40, 100, 40]; if (bbCache.size > 200) bbCache.clear(); bbCache.set(key, b); }
    const s = ((c.style || {}).size || 100) / 100; return b.map(v => v * s);
  }
  /* 字型、貼圖都好了沒（同步）；prep＝等它們好（fontEnsure、SVG decode） */
  function needs(c) { const fs = [], ss = []; const pal = (c.palette && c.palette.length) ? c.palette : []; for (const L of (c.layers || [])) { if (L.type === 'text') { const f = fontId(L.font) || (G.TLSHARED && G.TLSHARED.fontMissing && G.TLSHARED.fontMissing(L.font) ? L.font : ''); if (f && fs.indexOf(f) < 0) fs.push(f); } else if (L.type === 'sticker') ss.push([String(L.src || '').replace(/^b:/, ''), resolve(L.colors, pal)]); } return { fs, ss }; }
  const missing = c => (c.layers || []).filter(L => L.type === 'text' && L.on !== false && G.TLSHARED && G.TLSHARED.fontMissing && G.TLSHARED.fontMissing(L.font)).map(L => L.font);
  function has(c) { if (!DB.ok) return false; const n = needs(c); return n.fs.every(f => G.TLSHARED.fontReady(f)) && n.ss.every(([id, cs]) => { const e = stickerImg(id, cs); return !e || e.ok; }); }
  function prep(c) { if (!DB.ok) return Promise.resolve(false); const n = needs(c); return Promise.all(n.fs.map(f => G.TLSHARED.fontEnsure(f)).concat(n.ss.map(([id, cs]) => { const e = stickerImg(id, cs); return e ? e.p : null; }))).then(() => true, () => false); }

  /* ---------- 樣板 → 字卡 ---------- */
  function sampleFields(t) { const f = {}; for (const d of t.fields || []) f[d.key] = str(d.sample_key) || ''; return f; }
  function newCard(key, o) {
    const t = DB.tpl[key]; if (!t) return null; o = o || {};
    const c = { v: 2, tpl: key, fields: Object.assign(sampleFields(t), o.fields || {}), palette: clone((t.palettes || [[]])[o.pal || 0] || t.palettes[0] || []), layers: clone(t.layers), style: { size: (t.size_l > 0 && landOut()) ? t.size_l : 100 }, fx: Object.assign({ in: (t.fx && t.fx.in) || 'pop', out: (t.fx && t.fx.out) || 'fade' }, t.fx && t.fx.loop && t.fx.loop !== 'none' ? { loop: t.fx.loop } : {}) };
    if (t.stack) c.stack = clone(t.stack); c.text = text(c); return c;
  }
  /* 換樣板：同 key 欄位沿用；v1 的文字→主標（多行合成一行）；欄位不在新樣板的暫存在 _keep（切回來還在，不寫進檔案） */
  function applyTpl(card, key) {
    const t = DB.tpl[key]; if (!t) return null; const old = isV2(card) ? Object.assign({}, card._keep || {}, card.fields || {}) : { title: String(card.text || '').replace(/\n+/g, ' ') };
    const n = newCard(key), keep = {}; for (const k in old) { if (k in n.fields) { if (String(old[k] || '').trim()) n.fields[k] = old[k]; } else keep[k] = old[k]; }
    const out = Object.assign({}, card, n, { style: { size: isV2(card) ? (+((card.style || {}).size) || 100) : 100 }, fx: Object.assign({}, card.fx || {}, { in: n.fx.in }) }); if (n.fx.loop) out.fx.loop = n.fx.loop; else delete out.fx.loop;   /* cardb2：循環跟著樣板走（lp 標在樣板的圖層上，換樣板不留舊的整張循環） */
    delete out.text; out.text = text(out); if (Object.keys(keep).length) Object.defineProperty(out, '_keep', { value: keep, enumerable: false, writable: true, configurable: true }); else delete out._keep;
    return out;
  }
  /* = core/reel_text.migrate_v1（layers 跟 plain.json 舊 16 組一樣） */
  function migrateV1(c) {
    const st = c.style || {}, fs = +st.size || 96, bw = +st.bw || 0, r1 = v => Math.round(v * 10) / 10, fx = [], sh = st.shadow || 'soft';
    if (sh === 'soft') { const sd = r1(Math.max(2, fs * 0.06)); fx.push({ t: 'shadow', kind: 'hard', dx: sd, dy: sd, paint: '#000000', alpha: 0.5 }); }
    else if (sh === '3d') fx.push({ t: 'shadow', kind: 'long', len: r1(Math.max(3, fs * 0.07) * 1.118), angle: 63, paint: st.bc || '#1A1A1A' });
    if (bw) fx.push({ t: 'stroke', w: bw, paint: st.bc || '#1A1A1A' });
    fx.push(st.color2 ? { t: 'fill', paint: { linear: [168, [[0, st.color || '#FFFFFF'], [0.5, st.color || '#FFFFFF'], [0.5, st.color2], [1, st.color2]]] } } : { t: 'fill', paint: st.color || '#FFFFFF' });
    const layers = [];
    if (st.box) { const ba = st.box_alpha == null ? 0.6 : +st.box_alpha; layers.push({ id: 'base', type: 'shape', shape: 'rect', p: { r: st.radius == null ? 16 : +st.radius }, fit: { to: ['title'], pad: [r1(fs * 0.35 + bw), r1(fs * 0.12 + bw)] }, fx: [Object.assign({ t: 'fill', paint: st.box_color || '#000000' }, ba < 1 ? { alpha: ba } : {})] }); }
    layers.push({ id: 'title', type: 'text', field: 'title', font: st.font || '', size: fs, track: 0, fx });
    const out = {}; for (const kk of ['id', 'start_s', 'dur', 'x', 'y', 'rot', 'opacity', 'kf']) if (c[kk] != null) out[kk] = clone(c[kk]);
    return Object.assign(out, { v: 2, tpl: '', fields: { title: String(c.text || '') }, palette: [], style: { size: 100 }, layers, fx: clone(c.fx || { in: 'none', out: 'none' }), text: String(c.text || '') });
  }
  /* 字卡庫縮圖：畫成 w×h 以內（同一支程式；樣板第 pal 組配色） */
  const thumbCache = new Map();
  function thumb(c, w, h) {
    const key = JSON.stringify([c.layers, c.fields, c.palette, c.stack, w, h, fontsGen()]); if (thumbCache.has(key)) return thumbCache.get(key);
    const b = bbox(Object.assign({}, c, { style: { size: 100 } })), bw = b[2] - b[0] + 70, bh = b[3] - b[1] + 70;   /* 範圍＋特效外擴估計 */
    const s = Math.min(w / bw, h / bh, 0.6), r = render(c, [1, 1, 0, 1e9, 540, 960, 100, 0], 1080 * s, { full: true, bw: 1080 }); if (r && thumbCache.size < 400) thumbCache.set(key, r.canvas); return r ? r.canvas : null;
  }
  /* ---------- 輸出：照 reel_render.py --card-plan 畫 PNG（輸出像素；左上角偶數） ---------- */
  async function renderPlan(items) {
    const out = [];
    for (const it of items || []) {
      const c = it.card; await prep(c); const r = render(c, it.st, it.W, { even: true, bw: it.bw || 1080 });
      if (!r) { out.push({ key: it.key, empty: true }); continue; }
      const url = r.canvas.toDataURL('image/png'), mu = r.mask ? r.mask.toDataURL('image/png') : '';
      out.push({ key: it.key, x: r.x, y: r.y, w: r.w, h: r.h, png: url.slice(url.indexOf(',') + 1), mask: mu ? mu.slice(mu.indexOf(',') + 1) : '' });
    }
    return out;
  }
  /* 監視器：premultiplied BGRA（mpv overlay-add 的格式） */
  function bgra(cv) {
    const d = cv.getContext('2d').getImageData(0, 0, cv.width, cv.height).data, o = new Uint8Array(d.length);
    for (let i = 0; i < d.length; i += 4) { const a = d[i + 3]; if (!a) continue; o[i] = (d[i + 2] * a + 127) / 255 | 0; o[i + 1] = (d[i + 1] * a + 127) / 255 | 0; o[i + 2] = (d[i] * a + 127) / 255 | 0; o[i + 3] = a; }
    return o;
  }

  G.CardRender = { VER, load, ready: () => DB.ok, isV2, tpl: k => DB.tpl[k] || null, tpls: () => DB.order.map(k => DB.tpl[k]), cats: () => DB.cats.slice(), str, brand: () => DB.brand.slice(),
    newCard, applyTpl, migrateV1, text, chars, fields, setAlign, layerAnim, loopCard, missing, prep, has, bbox, render, renderPlan, thumb, bgra, _db: DB, _S: S };
})(window);
