/* monitor.js — Reels 直式監視器＋重新構圖（R5）
   window.ReelMonitor = { mount(el, store) }
   - 監視器框固定 9:16、依可用高度縮放；用 monitor_rect 讓 mpv 貼上（mpv 是原生視窗、永遠在網頁之上，所以構圖墊放在監視器「旁邊」，不疊上去）。
   - 片段模式：播單段來源（有 proxy 用 proxy），start=in_s、end=out_s（或 A-B 循環），用 mpv 的 video-crop 屬性即時套 9:16 構圖。
       video-crop 是 VO 層的裁切：改了不重建濾鏡鏈、硬體解碼（videotoolbox）照用，拖構圖框時每秒改幾十次也順。
       video-crop 的座標是「存檔的畫面」（旋轉前）；構圖資料是「旋轉校正後」的座標 → 依 mpv 的 video-params/rotate 換算（rotate＝順時針度數，mpv 自己讀旋轉中繼資料）。
       不用 vf crop：每次改都要重建濾鏡鏈（畫面會頓），而且硬體解碼要退成 copy-back。
   - 成片模式：整支故事一條 mpv EDL（④ 2026-11-28 起唯一的來源；不再換成 reel_render --preview 燒好的預覽檔），效果用 mpv 屬性／shader／osd／lavfi-complex 即時套，播放頭跟 store.view.t 同步。
   - 構圖墊：來源縮圖＋可拖的 9:16 框＋縮放滑桿＋置中／人臉置中；放開滑鼠才 store.edit 寫回 crop{cx,cy,zoom}。 */
(function () {
  'use strict';
  /* 介面字串表（W11a 起新增／修改的文字；鍵＝用途；註解＝語境／字數上限；1.0 前抽成語言檔） */
  /* compose（0.5.87 構圖重設計，knowledge/構圖重設計_提案_2026-11-18.md）：原「畫面框」併入「構圖」。擺法由資料推得：卡片（frame.on 且 frame.v≥2）＞完整（crop.zoom <1）＞填滿。
     frame.v：新介面開卡片才寫 2；0.5.85 隱藏期間存下的 frame.on（沒有 v）＝維持關（＝那時的輸出），開專案時吐司問要不要恢復（shell.js）。
     背景只有一個 rot_bg（模糊／黑）：舊卡片 frame.bg=='dark' 且沒有 rot_bg＝黑（讀的時候換算，不改檔）。reel_render.py card_on／bg_black、inspector.js 同一套 */
  const cardOn = s => !!(s && s.frame && s.frame.on && +s.frame.v >= 2);
  const bgBlack = s => !!s && (s.rot_bg === 'black' || (s.rot_bg == null && cardOn(s) && s.frame.bg === 'dark'));
  const TX = {
    moreTip: LC.t('reel.mon.tx.moreTip'),   // 播控列「⋯」滑過說明（0.5.85：只有塞不下時才出現）
  };
  const MAC = /Mac/.test(navigator.platform);
  const VOL_ON = '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M11 5 6 9H2v6h4l5 4z"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/></svg>', VOL_OFF = '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M11 5 6 9H2v6h4l5 4z"/><path d="m22 9-6 6M16 9l6 6"/></svg>';   // 音量圖示：簡單喇叭線條（跟訪談預覽頁同一組）
  /* H1：版面座標畫布（overlay_gl.js canvas()）：直式＝1080×1920、AR 9/16（跟以前一樣）；橫式＝1920×1080。以下所有「畫布 px」都用 BW×BH */
  let AR = 9 / 16, BW = 1080, BH = 1920, LAND = false;
  const cvSet = c => { AR = c.ar; BW = c.w; BH = c.h; LAND = c.land; };
  if (typeof window !== 'undefined' && window.ReelOverlay && window.ReelOverlay.onCanvas) { cvSet(window.ReelOverlay.canvas()); window.ReelOverlay.onCanvas(c => { if (c.w === BW && c.h === BH) return; cvSet(c); canvasChanged(); }); }
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  /* fx86：縮放下限 ZMIN（<1＝9:16 框比來源大＝畫面縮小、露出背景：模糊／黑，同片段的 rot_bg）。zcl＝上下限可能顛倒的夾（框比來源大的那一軸，畫面在框內移、不出框）；
     中心先夾 0～1（存檔範圍），再夾到不出框。reel_render.py zoom_small、reel_xml.py geom、inspector.js clampCrop 同一套 */
  const ZMAX = window.TLSHARED.ZMAX, ZMIN = 0.25, zcl = (v, a, b) => clamp(v, Math.min(a, b), Math.max(a, b));
  const fileUrl0 = p => p ? 'file://' + (/^[A-Za-z]:/.test(p) ? '/' : '') + encodeURI(String(p).replace(/\\/g, '/')).replace(/#/g, '%23').replace(/\?/g, '%3F') : '';
  const h = (tag, cls, txt) => { const e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; };

  /* 構圖：crop{cx,cy,zoom} → 來源（旋轉校正後）裡 9:16 框的正規化矩形 {x,y,w,h}（0~1）。zoom 1＝塞得進來源的最大 9:16 框 */
  function cropRect(dw, dh, crop) {
    const c = crop || {}; const z = clamp(Number(c.zoom) || 1, ZMIN, ZMAX);
    dw = dw || 1080; dh = dh || 1920;
    let bw, bh; if (dw / dh > AR) { bh = dh; bw = dh * AR; } else { bw = dw; bh = dw / AR; }
    bw /= z; bh /= z;
    const cx = clamp(c.cx == null ? 0.5 : Number(c.cx), 0, 1) * dw, cy = clamp(c.cy == null ? 0.5 : Number(c.cy), 0, 1) * dh;
    const x = zcl(cx - bw / 2, 0, dw - bw), y = zcl(cy - bh / 2, 0, dh - bh);   /* zoom <1：w／h 可能 >1、x／y 可能 <0 */
    return { x: x / dw, y: y / dh, w: bw / dw, h: bh / dh };
  }
  /* 正規化矩形：顯示座標（旋轉後）→ 存檔座標（旋轉前）。rot＝mpv video-params 的 rotate（順時針） */
  function toStored(r, rot) {
    rot = ((Number(rot) || 0) % 360 + 360) % 360;
    if (rot === 90) return { x: r.y, y: 1 - r.x - r.w, w: r.h, h: r.w };
    if (rot === 180) return { x: 1 - r.x - r.w, y: 1 - r.y - r.h, w: r.w, h: r.h };
    if (rot === 270) return { x: 1 - r.y - r.h, y: r.x, w: r.h, h: r.w };
    return r;
  }
  /* ---------- 平台介面模擬（R4 F-SIM）：關／IG Reels／抖音 ----------
     同一份示意幾何（1080×1920 座標）畫兩次：mpv osd-overlay（ass-events，蓋在原生監視器上）＋構圖墊 9:16 框裡的 SVG。
     osd-overlay 的 res_x×res_y 是「整個 mpv 視窗」，不是影片：視窗跟 9:16 差一點時 mpv 會把影片置中留黑邊，
     所以依監視器框（＝mpv 視窗）比例放大 res 的一邊、把 1080×1920 置中（等於 letterbox 偏移）。video-crop 後影片＝9:16 畫面，剛好對齊。
     只是預覽疊圖：reel_render（ffmpeg）不經過 mpv，成片輸出不會帶到。離開 reel 頁（換版面、重新整理）時清掉（id＝SIM_ID）。 */
  const SIM_ID = 7801, SIM_LS = 'reel.sim', SIM_NAMES = { off: LC.t('reel.mon.s.top.01'), ig: 'IG Reels', dy: LC.t('reel.mon.s.top.02') }, SIM_ORDER = ['off', 'ig', 'dy'];
  const W = '#ffffff';
  function heartPts(cx, cy, s) { const p = []; for (let i = 0; i < 40; i++) { const t = i / 40 * Math.PI * 2; p.push([cx + s * 16 * Math.pow(Math.sin(t), 3) / 17, cy - s * (13 * Math.cos(t) - 5 * Math.cos(2 * t) - 2 * Math.cos(3 * t) - Math.cos(4 * t)) / 17 - s * 0.1]); } return p; }
  function starPts(cx, cy, R) { const p = []; for (let i = 0; i < 10; i++) { const a = -Math.PI / 2 + i * Math.PI / 5, r = i % 2 ? R * 0.45 : R; p.push([cx + r * Math.cos(a), cy + r * Math.sin(a)]); } return p; }
  /* tr98（作者：介面預覽疊層顏色太濃、很難剪片）：平台 UI 示意改成單色淡線稿——墨色＝--fx-box（霧灰，跟變形框同一個 token，不用平台原色），文字約 60%、icon 線稿約 55%、安全區只有 5% 的淡填色＋細白框（外圈 25% 黑邊，亮畫面也看得見）；
     不再有紅色遮罩、黃框、實心黑底導覽列、灰頭像、平台紅；icon 一律重畫成簡化線稿（不復刻官方圖樣）、線寬同 Kacha icon 系統（約 icon 邊長的 10%）。 */
  /* Lucide（ISC，https://lucide.dev）的 SVG path 攤平成折線：疊層的留言／分享／愛心 icon 直接用 Lucide 官方圖形（message-circle、send、message-circle-more 的泡泡、forward、heart；lucide-static 1.77.0），
     縮放到疊層座標、線寬／不透明度／暗邊跟其他線稿一致。授權記在 knowledge/侵權風險盤點_2026-11-06.md 附註。回傳 [[ [x,y], … ], …]（每個子路徑一條折線，viewBox 24×24） */
  function svgSubs(d) {
    const T = d.match(/[a-zA-Z]|-?\d*\.?\d+(?:e[-+]?\d+)?/g) || [], subs = []; let i = 0, cmd = '', x = 0, y = 0, sx = 0, sy = 0, cur = null, lcx = 0, lcy = 0;
    const num = () => parseFloat(T[i++]);
    const arc = (x1, y1, rx, ry, fa, fs, x2, y2, out) => {   /* W3C F.6.5（phi＝0） */
      if (!rx || !ry) { out.push([x2, y2]); return; } rx = Math.abs(rx); ry = Math.abs(ry);
      const dx = (x1 - x2) / 2, dy = (y1 - y2) / 2, lam = dx * dx / (rx * rx) + dy * dy / (ry * ry); if (lam > 1) { const k = Math.sqrt(lam); rx *= k; ry *= k; }
      const sg = fa === fs ? -1 : 1, num2 = rx * rx * ry * ry - rx * rx * dy * dy - ry * ry * dx * dx, den = rx * rx * dy * dy + ry * ry * dx * dx, co = sg * Math.sqrt(Math.max(0, num2 / den)), cxp = co * rx * dy / ry, cyp = -co * ry * dx / rx, cx = cxp + (x1 + x2) / 2, cy = cyp + (y1 + y2) / 2;
      const ang = (ux, uy, vx, vy) => { const a = Math.atan2(ux * vy - uy * vx, ux * vx + uy * vy); return a; };
      const t1 = ang(1, 0, (dx - cxp) / rx, (dy - cyp) / ry); let dt = ang((dx - cxp) / rx, (dy - cyp) / ry, (-dx - cxp) / rx, (-dy - cyp) / ry);
      if (!fs && dt > 0) dt -= 2 * Math.PI; else if (fs && dt < 0) dt += 2 * Math.PI;
      const n = Math.max(6, Math.ceil(Math.abs(dt) / (Math.PI / 18))); for (let k = 1; k <= n; k++) { const a = t1 + dt * k / n; out.push([cx + rx * Math.cos(a), cy + ry * Math.sin(a)]); } };
    const cub = (x0, y0, x1, y1, x2, y2, x3, y3, out) => { for (let k = 1; k <= 12; k++) { const t = k / 12, u = 1 - t; out.push([u * u * u * x0 + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t * t * t * x3, u * u * u * y0 + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t * t * t * y3]); } };
    while (i < T.length) {
      if (/[a-zA-Z]/.test(T[i])) cmd = T[i++]; const rel = cmd === cmd.toLowerCase(), C = cmd.toUpperCase();
      if (C === 'Z') { if (cur) { cur.push([sx, sy]); x = sx; y = sy; } continue; }
      if (C === 'M') { x = num() + (rel ? x : 0); y = num() + (rel ? y : 0); sx = x; sy = y; cur = [[x, y]]; subs.push(cur); cmd = rel ? 'l' : 'L'; continue; }
      if (!cur) { cur = [[x, y]]; subs.push(cur); }
      if (C === 'L') { x = num() + (rel ? x : 0); y = num() + (rel ? y : 0); cur.push([x, y]); }
      else if (C === 'H') { x = num() + (rel ? x : 0); cur.push([x, y]); }
      else if (C === 'V') { y = num() + (rel ? y : 0); cur.push([x, y]); }
      else if (C === 'A') { const rx = num(), ry = num(); num(); const fa = num(), fs = num(); let x2 = num(), y2 = num(); if (rel) { x2 += x; y2 += y; } arc(x, y, rx, ry, fa, fs, x2, y2, cur); x = x2; y = y2; }
      else if (C === 'C') { let a = num(), b = num(), c = num(), dd = num(), e = num(), f = num(); if (rel) { a += x; b += y; c += x; dd += y; e += x; f += y; } cub(x, y, a, b, c, dd, e, f, cur); lcx = c; lcy = dd; x = e; y = f; }
      else if (C === 'S') { let c = num(), dd = num(), e = num(), f = num(); if (rel) { c += x; dd += y; e += x; f += y; } cub(x, y, 2 * x - lcx, 2 * y - lcy, c, dd, e, f, cur); lcx = c; lcy = dd; x = e; y = f; }
      else break;
    }
    return subs;
  }
  const LUCIDE = {   /* lucide-static 1.77.0 icons/*.svg 的 path（ISC） */
    'message-circle': ['M2.992 16.342a2 2 0 0 1 .094 1.167l-1.065 3.29a1 1 0 0 0 1.236 1.168l3.413-.998a2 2 0 0 1 1.099.092 10 10 0 1 0-4.777-4.719'],
    'send': ['M14.536 21.686a.5.5 0 0 0 .937-.024l6.5-19a.496.496 0 0 0-.635-.635l-19 6.5a.5.5 0 0 0-.024.937l7.93 3.18a2 2 0 0 1 1.112 1.11z', 'm21.854 2.147-10.94 10.939'],
    'forward': ['m15 17 5-5-5-5', 'M4 18v-2a4 4 0 0 1 4-4h12'],
    'heart': ['M2 9.5a5.5 5.5 0 0 1 9.591-3.676.56.56 0 0 0 .818 0A5.49 5.49 0 0 1 22 9.5c0 2.29-1.5 4-3 5.5l-5.492 5.313a2 2 0 0 1-3 .019L5 15c-1.5-1.5-3-3.2-3-5.5'],
  };
  function simInk() { try { const v = getComputedStyle(document.documentElement).getPropertyValue('--fx-box').trim(); if (/^#[0-9a-f]{6}$/i.test(v)) return v; } catch (e) {} return '#e3e8ee'; }
  function simShapes(kind) {
    const I = simInk(), TA = 0.88, LA = 0.8, S = [], put = e => { if (e.stroke && e.stroke !== '#000000') { e.sw = e.sw * 1.2; S.push(Object.assign({}, e, { stroke: '#000000', sw: e.sw + 4, a: 0.28 })); } S.push(e); return e; }, tx = (x, y, t, s, o) => S.push(Object.assign({ k: 'text', x, y, t, s, an: 'l', fill: I, a: TA }, o || {}, o && o.a != null ? { a: Math.min(1, o.a * 1.4) } : {}));   /* 第二版：文字 88%（次要 ×1.4）、線稿 80%、線寬 ×1.2、暗邊 28% */
    const rect = (x, y, w, hh, o) => put(Object.assign({ k: 'rect', x, y, w, h: hh, r: 0, fill: I, a: LA }, o || {}));
    const circ = (cx, cy, r, o) => put(Object.assign({ k: 'circ', cx, cy, r, fill: I, a: LA }, o || {}));
    const poly = (pts, o) => put(Object.assign({ k: 'poly', pts, fill: I, a: LA }, o || {}));
    const ln = (o) => Object.assign({ fill: null, stroke: I, sw: 6 }, o || {});   /* 線稿：只有描邊 */
    /* 安全區：被介面蓋住的區域只給 5% 淡填色，安全框＝細線（參考兩家 2025 直式版面的常見建議值，示意用） */
    const Z = capZone(kind === 'ig' ? 'ig' : 'tiktok');   /* exp12：數字在 core/export_presets.json（抖音＝TikTok，決定 6） */
    const GRAD = window.__simGrad !== false;   /* V2（預設）＝上下邊緣很淡的粉紅漸層（原本紅遮罩的色相 #e03030，最濃 ≈25%（作者：第二版 20%→再明顯一點到 25%）、往內漸淡到 0）；V1＝無漸層、只有 5% 中性淡填色。測試／比較用：window.__simGrad＝false 切回 V1 */
    if (GRAD) { const N = 64, RED = '#e03030';   /* N＝64：最濃 0.25×255≈64 階，每段約差一階（原 14 段 → 每段差 ≈0.02，看得到斷階）；段邊界取整數、相鄰段剛好接上（不重疊、不留縫） */ const seg = (a, b, f) => { const y0 = Math.round(a), y1 = Math.round(b); if (y1 > y0) rect(0, y0, 1080, y1 - y0, { fill: RED, a: f }); }; for (let i = 0; i < N; i++) { const f = Math.pow(1 - i / N, 1.3) * 0.25; seg(Z.top * i / N, Z.top * (i + 1) / N, f); seg(1920 - (1920 - Z.bot) * (i + 1) / N, 1920 - (1920 - Z.bot) * i / N, f); } }
    else { const sh = { fill: I, a: 0.05 };
      rect(0, 0, 1080, Z.top, sh); rect(0, Z.bot, 1080, 1920 - Z.bot, sh);
      rect(0, Z.top, Z.l, Z.bot - Z.top, sh); rect(Z.r, Z.top, 1080 - Z.r, Z.rcTop - Z.top, sh); rect(Z.rc, Z.rcTop, 1080 - Z.rc, Z.bot - Z.rcTop, sh); }
    const box = [[Z.l, Z.top], [Z.r, Z.top], [Z.r, Z.rcTop], [Z.rc, Z.rcTop], [Z.rc, Z.bot], [Z.l, Z.bot]];
    poly(box, { fill: null, stroke: '#000000', sw: 8, a: 0.3 }); poly(box, ln({ sw: 3.5, a: 0.85 }));   /* 先一圈暗邊再一圈細亮線 */
    tx(Z.l + 14, Z.top + 30, LC.t('reel.mon.s.simShapes.01'), 28, { a: 0.6 });
    const lines = (pts, o) => poly(pts, ln(o));
    const lu = (name, cx, cy, sc, o) => { for (const d of LUCIDE[name]) for (const sub of svgSubs(d)) { const P = sub.map(q => [cx + (q[0] - 12) * sc, cy + (q[1] - 12) * sc]), cl = Math.hypot(sub[0][0] - sub[sub.length - 1][0], sub[0][1] - sub[sub.length - 1][1]) < 0.05; poly(cl || P.length < 3 ? P : P.concat(P.slice(0, -1).reverse()), ln(o || { sw: 5.5 })); } };   /* libass 的描邊會把開放路徑自動封口（人字箭頭變三角形、彎箭頭多一條斜線）：開放折線改成「去程＋回程」＝封口線剛好疊在自己身上 */   /* Lucide 圖形（ISC）：中心 (cx,cy)、sc＝viewBox 24 的縮放 */
    if (kind === 'ig') {
      tx(48, 150, 'Reels', 60);
      rect(966, 124, 84, 60, ln({ r: 16 })); circ(1008, 154, 17, ln()); lines([[994, 116], [1022, 116]], { sw: 6 });   // 相機
      const X = 1005;
      lu('heart', X, 1192, 3.3); tx(X, 1250, LC.t('reel.mon.s.simShapes.02'), 30, { an: 'm' });   /* Lucide heart／message-circle／send（ISC） */
      lu('message-circle', X, 1322, 2.9); tx(X, 1390, '386', 30, { an: 'm' });   // 留言氣泡（Lucide message-circle）
      lu('send', X, 1462, 3); tx(X, 1530, '1,024', 30, { an: 'm' });   // 分享（Lucide send 紙飛機）
      poly([[X - 24, 1566], [X + 24, 1566], [X + 24, 1626], [X, 1608], [X - 24, 1626]], ln({ sw: 5 }));   // 收藏
      for (const dx of [-18, 0, 18]) circ(X + dx, 1672, 4.5);   // 更多
      rect(X - 28, 1708, 56, 56, ln({ r: 10, sw: 5 }));   // 音訊縮圖
      circ(80, 1540, 36, ln({ sw: 5 })); tx(132, 1540, LC.t('reel.mon.s.simShapes.03'), 36); rect(304, 1512, 112, 56, ln({ r: 12, sw: 4 })); tx(360, 1540, LC.t('reel.mon.s.simShapes.04'), 30, { an: 'm' });
      tx(48, 1616, LC.t('reel.mon.s.simShapes.05'), 36); tx(48, 1668, LC.t('reel.mon.s.simShapes.06'), 36, { a: 0.5 });
      tx(48, 1728, LC.t('reel.mon.s.simShapes.07'), 30, { a: 0.55 });
      lines([[0, 1780], [1080, 1780]], { sw: 3, a: 0.4 });   // 底部導覽列：只留一條細分隔線（不蓋黑底）
      poly([[78, 1852], [108, 1824], [138, 1852], [138, 1882], [78, 1882]], ln({ sw: 5 }));   // 首頁
      rect(296, 1824, 56, 56, ln({ r: 12, sw: 5 })); poly([[318, 1838], [338, 1852], [318, 1866]], ln({ sw: 5 }));   // Reels
      poly([[512, 1840], [568, 1826], [544, 1882], [536, 1856]], ln({ sw: 5 }));   // 訊息
      circ(752, 1848, 22, ln({ sw: 5 })); lines([[768, 1864], [790, 1884]], { sw: 5 });   // 搜尋
      circ(972, 1852, 26, ln({ sw: 5 }));   // 個人
    } else {
      for (const y of [136, 150, 164]) lines([[42, y], [88, y]], { sw: 6 });   // 選單
      tx(440, 150, LC.t('reel.mon.s.simShapes.08'), 42, { an: 'm', a: 0.45 }); tx(640, 150, LC.t('reel.mon.s.simShapes.09'), 46, { an: 'm' }); lines([[612, 192], [668, 192]], { sw: 6 });
      circ(1010, 146, 22, ln({ sw: 5 })); lines([[1026, 162], [1048, 182]], { sw: 5 });   // 搜尋
      const X = 995;
      circ(X, 1010, 52, ln({ sw: 5 })); circ(X, 1064, 20, ln({ sw: 4 })); lines([[X - 9, 1064], [X + 9, 1064]], { sw: 4 }); lines([[X, 1055], [X, 1073]], { sw: 4 });   // 頭像＋關注
      lu('heart', X, 1196, 3.5); tx(X, 1252, LC.t('reel.mon.s.simShapes.10'), 30, { an: 'm' });   /* Lucide heart */
      lu('message-circle', X, 1320, 3.3); for (const dx of [-4, 0, 4]) circ(X + dx * 3.3, 1320, 4);   /* 三點位置照 Lucide（x＝8／12／16） */ tx(X, 1388, '2,345', 30, { an: 'm' });   // 留言（Lucide message-circle-more：泡泡＋三點）
      poly(starPts(X, 1458, 42), ln({ sw: 5 })); tx(X, 1526, '5,678', 30, { an: 'm' });   // 收藏
      lu('forward', X, 1604, 4.4); tx(X, 1682, LC.t('reel.mon.s.simShapes.11'), 30, { an: 'm' });   // 分享（Lucide forward 彎箭頭）
      circ(X, 1752, 46, ln({ sw: 5 })); circ(X, 1752, 18, ln({ sw: 4 }));   // 音樂唱片
      tx(40, 1556, LC.t('reel.mon.s.simShapes.12'), 40);
      tx(40, 1622, LC.t('reel.mon.s.simShapes.05'), 36); tx(40, 1674, LC.t('reel.mon.s.simShapes.13'), 36, { a: 0.5 });
      tx(40, 1734, LC.t('reel.mon.s.simShapes.14'), 30, { a: 0.55 });
      lines([[0, 1800], [1080, 1800]], { sw: 3, a: 0.4 });   // 底部導覽列：只留一條細分隔線
      tx(108, 1860, LC.t('reel.mon.s.simShapes.15'), 34, { an: 'm' }); tx(324, 1860, LC.t('reel.mon.s.simShapes.16'), 34, { an: 'm', a: 0.45 }); tx(756, 1860, LC.t('reel.mon.s.simShapes.17'), 34, { an: 'm', a: 0.45 }); tx(972, 1860, LC.t('reel.mon.s.simShapes.18'), 34, { an: 'm', a: 0.45 });
      rect(490, 1830, 100, 60, ln({ r: 14, sw: 5 })); lines([[520, 1860], [560, 1860]], { sw: 5 }); lines([[540, 1842], [540, 1878]], { sw: 5 });   // ＋
    }
    return S;
  }
  /* ASS：顏色 &HBBGGRR&、透明度 &H00＝不透明 */
  const assC = c => { c = String(c || '#ffffff').replace('#', ''); return '&H' + c.slice(4, 6) + c.slice(2, 4) + c.slice(0, 2) + '&'; };
  const assA = a => '&H' + Math.round(255 * (1 - clamp(a == null ? 1 : a, 0, 1))).toString(16).padStart(2, '0').toUpperCase() + '&';
  const n1 = v => (Math.round(v * 10) / 10);
  function pathRect(x, y, w, hh, r) {
    r = Math.min(r || 0, w / 2, hh / 2); if (!r) return `m ${n1(x)} ${n1(y)} l ${n1(x + w)} ${n1(y)} ${n1(x + w)} ${n1(y + hh)} ${n1(x)} ${n1(y + hh)}`;
    const k = r * 0.4477;
    return `m ${n1(x + r)} ${n1(y)} l ${n1(x + w - r)} ${n1(y)} b ${n1(x + w - k)} ${n1(y)} ${n1(x + w)} ${n1(y + k)} ${n1(x + w)} ${n1(y + r)} l ${n1(x + w)} ${n1(y + hh - r)} b ${n1(x + w)} ${n1(y + hh - k)} ${n1(x + w - k)} ${n1(y + hh)} ${n1(x + w - r)} ${n1(y + hh)} l ${n1(x + r)} ${n1(y + hh)} b ${n1(x + k)} ${n1(y + hh)} ${n1(x)} ${n1(y + hh - k)} ${n1(x)} ${n1(y + hh - r)} l ${n1(x)} ${n1(y + r)} b ${n1(x)} ${n1(y + k)} ${n1(x + k)} ${n1(y)} ${n1(x + r)} ${n1(y)}`;
  }
  function pathEll(cx, cy, rx, ry) { const kx = rx * 0.5523, ky = ry * 0.5523; return `m ${n1(cx)} ${n1(cy - ry)} b ${n1(cx + kx)} ${n1(cy - ry)} ${n1(cx + rx)} ${n1(cy - ky)} ${n1(cx + rx)} ${n1(cy)} b ${n1(cx + rx)} ${n1(cy + ky)} ${n1(cx + kx)} ${n1(cy + ry)} ${n1(cx)} ${n1(cy + ry)} b ${n1(cx - kx)} ${n1(cy + ry)} ${n1(cx - rx)} ${n1(cy + ky)} ${n1(cx - rx)} ${n1(cy)} b ${n1(cx - rx)} ${n1(cy - ky)} ${n1(cx - kx)} ${n1(cy - ry)} ${n1(cx)} ${n1(cy - ry)}`; }
  function simAss(kind, ox, oy) {
    const out = [], FN = MAC ? 'PingFang TC' : 'Microsoft JhengHei';
    for (const e of simShapes(kind)) {
      if (e.k === 'text') {
        const an = e.an === 'm' ? 5 : e.an === 'r' ? 6 : 4;
        out.push(`{\\an${an}\\pos(${n1(e.x + ox)},${n1(e.y + oy)})\\fn${FN}\\fs${Math.round(e.s * 1.22)}\\b${e.b ? 1 : 0}\\bord0\\shad1.6\\4c&H000000&\\4a&H80&\\1c${assC(e.fill)}\\1a${assA(e.a)}}${String(e.t).replace(/[{}\\]/g, '')}`);
        continue;
      }
      let p;
      if (e.k === 'rect') p = pathRect(e.x + ox, e.y + oy, e.w, e.h, e.r);
      else if (e.k === 'circ') p = pathEll(e.cx + ox, e.cy + oy, e.r, e.r);
      else if (e.k === 'ell') p = pathEll(e.cx + ox, e.cy + oy, e.rx, e.ry);
      else p = 'm ' + e.pts.map((q, i) => (i === 1 ? 'l ' : '') + n1(q[0] + ox) + ' ' + n1(q[1] + oy)).join(' ');
      const st = e.stroke ? `\\1a&HFF&\\bord${n1(e.sw / 2)}\\3c${assC(e.stroke)}\\3a${assA(e.a)}` : `\\bord0\\1c${assC(e.fill)}\\1a${assA(e.a)}`;
      out.push(`{\\an7\\pos(0,0)\\shad0\\blur0.6${st}\\p1}${p}{\\p0}`);
    }
    return out.join('\n');
  }
  /* SVG（構圖墊）：框太小時文字畫成灰條（看位置就好） */
  function simSvg(kind, small) {
    const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
    const paint = e => e.stroke ? `fill="none" stroke="${e.stroke}" stroke-width="${e.sw}" stroke-opacity="${e.a}" stroke-linejoin="round"` : `fill="${e.fill}" fill-opacity="${e.a}"`;
    const tw = e => [...String(e.t)].reduce((a, c) => a + (c.charCodeAt(0) > 0x2e80 ? 1 : 0.56), 0) * e.s;
    let o = '';
    for (const e of simShapes(kind)) {
      if (e.k === 'text') {
        if (small) { const w = tw(e), x = e.an === 'm' ? e.x - w / 2 : e.an === 'r' ? e.x - w : e.x; o += `<rect x="${n1(x)}" y="${n1(e.y - e.s * 0.32)}" width="${n1(w)}" height="${n1(e.s * 0.64)}" rx="${n1(e.s * 0.3)}" fill="${e.fill}" fill-opacity="${e.a * 0.8}"/>`; }
        else o += `<text x="${n1(e.x)}" y="${n1(e.y)}" font-size="${e.s}" font-weight="${e.b ? 700 : 400}" fill="${e.fill}" fill-opacity="${e.a}" text-anchor="${e.an === 'm' ? 'middle' : e.an === 'r' ? 'end' : 'start'}" dominant-baseline="central">${esc(e.t)}</text>`;
      } else if (e.k === 'rect') o += `<rect x="${e.x}" y="${e.y}" width="${e.w}" height="${e.h}" rx="${e.r || 0}" ${paint(e)}/>`;
      else if (e.k === 'circ') o += `<circle cx="${e.cx}" cy="${e.cy}" r="${e.r}" ${paint(e)}/>`;
      else if (e.k === 'ell') o += `<ellipse cx="${e.cx}" cy="${e.cy}" rx="${e.rx}" ry="${e.ry}" ${paint(e)}/>`;
      else o += `<${e.stroke ? 'polyline' : 'polygon'} points="${e.pts.map(q => n1(q[0]) + ',' + n1(q[1])).join(' ')}" ${paint(e)}/>`;
    }
    return `<svg viewBox="0 0 1080 1920" preserveAspectRatio="none" aria-hidden="true" font-family="-apple-system,'PingFang TC','Microsoft JhengHei',sans-serif">${o}</svg>`;
  }

  function fmtTC(t, fps) { return window.TLSHARED.fmtTC(t, fps || 30); }   /* HH:MM:SS:FF：跟訪談共用 tlshared.js（2026-11-07） */

  const CSS = `
.rm { flex: 1; min-width: 0; min-height: 0; display: grid; grid-template-rows: minmax(0, 1fr) auto auto; grid-template-columns: minmax(0, 1fr); background: var(--stage); }   /* 2026-11-18 作者回報：沒有欄寬定義時隱含欄是 auto，播控列（時間控制那排）的最小寬度會把整欄撐寬 → .rm-monwrap 跟著寬、監視器框與 mpv 超出監視器欄壓到右邊面板；欄寬固定成容器寬 */
.rm > * { min-width: 0; }
.rm-src { display: flex; align-items: center; gap: 10px; padding: 6px 12px; border-top: 1px solid var(--line); background: var(--panel); font-size: 12px; color: var(--text2); min-width: 0; }
.rm-src[hidden] { display: none; }
.rm-src .rm-srctag { flex: none; color: var(--accent); background: var(--accent-soft); border-radius: 4px; padding: 1px 6px; font-weight: 600; }
.rm-src .rm-srcbar { position: relative; flex: 1 1 auto; min-width: 60px; height: 22px; cursor: pointer; touch-action: none; }
.rm-src .rm-srcbar::before { content: ''; position: absolute; left: 0; right: 0; top: 9px; height: 4px; border-radius: 2px; background: var(--line2); }
.rm-src .rm-srcbar i { position: absolute; left: 0; top: 9px; height: 4px; border-radius: 2px; background: var(--accent); pointer-events: none; }
.rm-src .rm-srcbar b { position: absolute; top: 3px; width: 2px; height: 16px; margin-left: -1px; border-radius: 1px; background: var(--ink); pointer-events: none; }
.rm-src .rm-srctc { flex: none; font-family: var(--mono, monospace); font-variant-numeric: tabular-nums; color: var(--ink); }
.rm-src .btn { flex: none; }
.rm-top { min-height: 0; display: flex; gap: 1px; justify-content: center; align-items: stretch; background: var(--line); }
.rm-monwrap { flex: 1 1 auto; min-width: 0; display: grid; place-items: center; background: var(--stage); padding: 28px 10px 10px; position: relative; }
.rm-box { position: relative; background: var(--mon); border-radius: 4px; overflow: hidden; }
.rm-box .rm-msg { position: absolute; inset: 0; display: grid; place-items: center; padding: 14px; text-align: center; color: var(--tl-text); font-size: 13px; line-height: 1.7; }
.rm-box .rm-msg:empty { display: none; }
.rm-box .rm-xfn { position: absolute; left: 8px; top: 8px; z-index: var(--z-monitor-overlay); display: inline-flex; align-items: center; gap: 3px; padding: 3px 5px; border-radius: 6px; background: rgba(0,0,0,.62); color: #fff; cursor: help; outline: none; }   /* xfmac：溶接在監視器簡化成硬切（影片上方，固定深底白字＝不跟主題） */
.rm-box .rm-xfn[hidden] { display: none; }
.rm-box .rm-xfn:focus-visible { box-shadow: 0 0 0 2px var(--accent); }
.rm-box .rm-xfn .qm-t { display: none; position: absolute; left: 0; top: calc(100% + 6px); width: 230px; max-width: calc(100vw - 40px); padding: 6px 8px; border: 1px solid var(--line2); border-radius: 6px; background: var(--pop, var(--panel)); color: var(--ink); font-size: 12.5px; line-height: 1.5; box-shadow: 0 4px 14px rgba(0,0,0,.35); pointer-events: none; }
.rm-box .rm-xfn .qm-t b { display: block; margin-bottom: 2px; }
.rm-box .rm-xfn:hover .qm-t, .rm-box .rm-xfn:focus-visible .qm-t { display: block; }
.rm-box .rm-ovgl { position: absolute; pointer-events: none; }   /* N2：V2 疊加合成器（L2，data-layer=monitor；位置＝影片矩形，overlay_gl.js 畫） */
.rm-box .rm-l4 { position: absolute; left: 0; top: 0; width: 100%; height: 100%; pointer-events: none; }
.rm-box .rm-split { position: absolute; width: 24px; margin-left: -12px; cursor: ew-resize; touch-action: none; z-index: var(--z-monitor-overlay); outline: none; }   /* color2 分割比對：線＋把手（位置＝影片矩形；監視器 shader 參數 kc_sp／kv_sc） */
.rm-box .rm-split::before { content: ""; position: absolute; left: 11px; top: 0; bottom: 0; width: 2px; background: var(--on-accent, #fff); box-shadow: 0 0 0 1px rgba(0,0,0,.45); }
.rm-box .rm-split i { position: absolute; left: 2px; top: 50%; width: 20px; height: 20px; margin-top: -10px; border-radius: 50%; background: var(--on-accent, #fff); box-shadow: 0 1px 4px rgba(0,0,0,.5); }
.rm-box .rm-split:focus-visible i { box-shadow: 0 0 0 2px var(--accent, #4a8cff); }
.rm-box .rm-split span { position: absolute; top: 8px; padding: 1px 6px; border-radius: 3px; background: rgba(0,0,0,.55); color: #fff; font: 11.5px/1.5 var(--sans, system-ui, sans-serif); white-space: nowrap; pointer-events: none; }
.rm-box .rm-split .sl { right: 18px; } .rm-box .rm-split .sr { left: 18px; }
.rm-box .rm-wbpick { position: absolute; inset: 0; cursor: crosshair; z-index: var(--z-monitor-overlay); }   /* color2 白平衡吸管：鋪滿 .rm-box（＝mpv 視窗），點＝取樣 */
.rm-box .rm-wbpick span { position: absolute; left: 50%; top: 10px; transform: translateX(-50%); padding: 3px 10px; border-radius: 999px; background: rgba(0,0,0,.6); color: #fff; font: 12.5px/1.5 var(--sans, system-ui, sans-serif); white-space: nowrap; pointer-events: none; }   /* L4 編輯輔助（選取框、參考線、變形框、介面預覽、選範圍提示列；data-layer=monitor，DOM 在合成器之後＝在 V2／字幕／字卡之上；鋪滿 .rm-box＝mpv 視窗） */
.rm-lbl { position: absolute; left: 10px; top: 5px; line-height: 18px; font-size: 12px; color: var(--mute); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: calc(100% - 20px); pointer-events: none; }
.rm-pad { flex: 0 0 var(--rm-pad-w, 236px); min-width: 0; display: flex; flex-direction: column; gap: 8px; padding: 10px 12px; background: var(--panel); overflow: auto; font-size: 13px; color: var(--text2); }
.rm-pad .rm-hd { display: flex; align-items: center; gap: 6px; font-size: 13px; }
.rm-pad .rm-hd b { color: var(--ink); font-weight: 600; font-size: 14px; }
.rm-pad .rm-fold { flex: none; width: 20px; height: 22px; padding: 0; border: 0; border-radius: 4px; background: none; color: var(--text2); font-size: 16px; line-height: 20px; cursor: pointer; }
.rm-pad .rm-fold:hover { background: var(--accent-soft); color: var(--ink); }
.rm-pad.fold { padding: 10px 4px; overflow: hidden; align-items: center; }
.rm-pad.fold > :not(.rm-hd), .rm-pad.fold .rm-tag { display: none; }
.rm-pad.fold .rm-hd { flex-direction: column-reverse; gap: 8px; }
.rm-pad.fold .rm-hd b { writing-mode: vertical-rl; font-size: 13px; letter-spacing: 2px; }
.rm-pad .rm-hd .rm-tag { margin-left: auto; font-size: 11.5px; color: var(--accent); background: var(--accent-soft); border-radius: 4px; padding: 0 6px; }
.rm-stage { position: relative; align-self: center; background: var(--stage); border-radius: 4px; overflow: hidden; touch-action: none; user-select: none; cursor: crosshair; }
.rm-stage img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: fill; display: block; pointer-events: none; }
.rm-stage .rm-shade { position: absolute; inset: 0; pointer-events: none; }
.rm-stage .rm-frame { position: absolute; border: 2px solid var(--fx-pad, #f4c542); border-radius: 2px; box-shadow: 0 0 0 9999px rgba(0,0,0,.55); cursor: grab; }
.rm-stage .rm-frame::before, .rm-stage .rm-frame::after { content: ''; position: absolute; background: color-mix(in srgb, var(--fx-pad, #f4c542) 45%, transparent); pointer-events: none; }
.rm-stage .rm-frame::before { left: 33.33%; right: 33.33%; top: 0; bottom: 0; border-left: 1px solid color-mix(in srgb, var(--fx-pad, #f4c542) 45%, transparent); border-right: 1px solid color-mix(in srgb, var(--fx-pad, #f4c542) 45%, transparent); background: transparent; }
.rm-stage .rm-frame::after { top: 33.33%; bottom: 33.33%; left: 0; right: 0; border-top: 1px solid color-mix(in srgb, var(--fx-pad, #f4c542) 45%, transparent); border-bottom: 1px solid color-mix(in srgb, var(--fx-pad, #f4c542) 45%, transparent); background: transparent; }
.rm-stage.drag .rm-frame { cursor: grabbing; }
.rm-stage .rm-face { position: absolute; border: 1.5px dashed #8fd18f; border-radius: 3px; pointer-events: none; background: rgba(143,209,143,.10); }
.rm-stage .rm-face.alt { border-style: dotted; border-color: rgba(143,209,143,.55); background: none; }
.rm-stage.off { cursor: default; } .rm-stage.off .rm-frame { display: none; }
.rm-stage.off::after { content: attr(data-offmsg); position: absolute; left: 50%; top: 50%; transform: translate(-50%, -50%); max-width: 90%; text-align: center; background: rgba(0,0,0,.62); color: #fff; font: 13px/1.5 var(--sans, system-ui, sans-serif); padding: 6px 12px; border-radius: 999px; pointer-events: none; }   /* kacha-38：沒選片段時，灰框上直接寫該做什麼 */
.rm-zoom { display: flex; align-items: center; gap: 8px; }
.rm-zoom input { flex: 1; min-width: 0; accent-color: var(--accent); }
.rm-zoom .rm-zv { font-family: var(--mono, monospace); font-size: 12.5px; min-width: 3.4em; text-align: right; color: var(--ink); font-variant-numeric: tabular-nums; }
.rm-acts { display: flex; flex-wrap: wrap; gap: 6px; }
.rm-acts .btn { flex: 1 1 auto; }
.rm-num { font-family: var(--mono, monospace); font-size: 12px; color: var(--mute); line-height: 1.5; }
.rm-note { font-size: 12px; color: var(--mute); line-height: 1.6; }
.rm-tr { --px: 10px; display: grid; grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr); align-items: center; gap: 6px; padding: 6px calc(var(--px) + var(--cx-pr, 0px)) 6px calc(var(--px) + var(--cx-pl, 0px)); border-top: 1px solid var(--line); background: var(--panel); min-width: 0; overflow: hidden; container-type: inline-size; }
.rm-tr .rm-tc { font-family: var(--mono, monospace); font-size: 16px; letter-spacing: .03em; white-space: nowrap; flex: none; font-variant-numeric: tabular-nums; }
.rm-tr .rm-tc small { color: var(--mute); font-size: 12px; margin-left: 4px; }
.rm-tr .rm-st { color: var(--text2); font-size: 12.5px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 0; flex: 1 1 0; }
.rm-tr .rm-st.warn { color: var(--warn); }
.rm-tr .rm-st.retry { cursor: pointer; text-decoration: underline; }
.rm-tr .rm-vol { display: flex; align-items: center; gap: 4px; flex: none; }
.rm-tr .rm-vol { position: relative; } .rm-tr .rm-vol input { width: 110px; accent-color: var(--accent); }
.rm-tr .rm-vol .vpop { position: absolute; right: 0; bottom: calc(100% + 6px); z-index: var(--z-popover); display: flex; align-items: center; padding: 4px 10px; background: var(--pop); border: 1px solid var(--line, #444); border-radius: 8px; box-shadow: 0 4px 14px rgba(0,0,0,.35); } .rm-tr .rm-vol .vpop[hidden] { display: none; }   /* U1：喇叭圖示＋長按拉桿 */
.rm-menu .rm-vol .vpop, .rm-menu .rm-vol .vpop[hidden] { display: flex; flex: 1; position: static; padding: 0; border: 0; box-shadow: none; background: none; }   /* 收進 ⋯：拉桿直接攤開 */
.rm-tr .btn { padding: 0 9px; }
.rm-tr .btn[hidden], .rm-pad .btn[hidden] { display: none; }
.rm-stage.empty { background: var(--line); }
/* 0.5.85：播控列兩群＝時間控制（.rm-tra）＋功能（.rm-trb：速度、字幕、音量、循環、介面預覽、快捷鍵、狀態字、⋯）。塞不下才把放不下的收進 ⋯（monitor.js fitBar）；
   直式剪輯（body.vlay，監視器整高、播控列寬度只有監視器欄）兩排：上＝時間、下＝功能 */
.rm-tr { flex-wrap: nowrap; }
/* tr98（作者）：播放鈕永遠在監視器畫面的水平中線正下方——標準版面＝三欄（左群｜上一段 播放 下一段｜右群），左右欄等寬所以中間組在播控列內容區正中，fitBar 再依「畫面中線 − 播控列中線」用 --cx-pl／--cx-pr 內距把內容區中線對齊畫面中線；直式＝同一組在第一列 grid 正中 */
.rm-tra { display: flex; align-items: center; justify-content: flex-end; gap: 6px; min-width: 0; overflow: hidden; }
.rm-trc { display: flex; align-items: center; justify-content: center; gap: 6px; flex: none; min-width: 0; }
.rm-trb { display: flex; align-items: center; gap: 6px; flex: 1 1 auto; min-width: 0; overflow: hidden; }
.rm-trb > * { flex: none; }
.rm-trb .rm-st { flex: 1 1 0; min-width: 0; }
.rm-tr .rm-more { display: inline-flex; flex: none; margin-left: auto; }
.rm-tr .rm-more[hidden] { display: none; }
body.vlay .rm-tr { display: flex; flex-direction: column; align-items: stretch; gap: 4px; }
/* fx86 直式兩列：第一列＝播放（速度靠左、上一段／播放／下一段／時間碼置中、音量靠右），第二列＝檢視工具（字幕、循環、介面預覽、快捷鍵、狀態、⋯ 靠右），中間一條細線分層 */
body.vlay .rm-tra { width: 100%; overflow: hidden; justify-content: normal; display: grid; grid-template-columns: minmax(var(--rm-side, max-content), 1fr) max-content minmax(var(--rm-side, max-content), 1fr); column-gap: 6px; }
body.vlay .rm-tra > .rm-vl { grid-column: 1; }
body.vlay .rm-trc { grid-column: 2; }
body.vlay .rm-tra > #rmVol { grid-column: 3; justify-self: end; min-width: max-content; }
body.vlay .rm-tra > #rmVol input { flex: none; }
body.vlay .rm-trc, body.vlay .rm-trc > * { min-width: max-content; }
body.vlay .rm-trb { flex: none; width: 100%; border-top: 1px solid var(--line); padding-top: 4px; display: grid; grid-template-columns: minmax(var(--rm-side2, max-content), 1fr) max-content minmax(var(--rm-side2, max-content), 1fr); column-gap: 12px; align-items: center; }
/* mon110（作者）：直式兩列、都以監視器中線置中——第 1 列〔1×〕〔循環〕｜上一段 播放 下一段｜〔音量〕，第 2 列〔快捷鍵〕｜時間碼｜〔字幕〕〔介面預覽〕〔⋯〕；兩側群組寬度取兩邊較大者（--rm-side／--rm-side2），中間欄正中＝監視器中線 */
.rm-vl, .rm-vr { display: flex; align-items: center; gap: 6px; min-width: 0; } .rm-vl { justify-self: start; } .rm-vr { justify-self: end; }
body.vlay .rm-trb > .rm-tc { grid-column: 2; justify-self: center; } body.vlay .rm-trb .rm-vl .rm-st { flex: 0 1 auto; max-width: 88px; }
body.vlay .rm-tr .rm-more { margin-left: 0; }
/* round88（作者 2026-11-20）：播控列每顆按鈕＝正圓（寬＝高、50%）。尺寸用變數：--rm-b 一般鈕、--rm-bp 主播放鈕（上一段／下一段維持 --rm-b）；觸控目標 ≥32px。
   用 :root 前綴壓過 theme.css hardware 的 999px／.btn.spd 的 28px 高；[hidden] 的鈕不設 display。直式、標準版面、三主題共用同一組 */
.rm-tr { --rm-b: 32px; --rm-bp: 40px; }
:root .rm-tr .btn:not([hidden]) { box-sizing: border-box; display: inline-flex; align-items: center; justify-content: center; flex: none; width: var(--rm-b); height: var(--rm-b); min-width: var(--rm-b); min-height: var(--rm-b); padding: 0; border-radius: 50%; letter-spacing: 0; line-height: 1; }
:root .rm-tr .btn.rm-play:not([hidden]) { width: var(--rm-bp); height: var(--rm-bp); min-width: var(--rm-bp); min-height: var(--rm-bp); }
:root .rm-tr .btn:not([hidden]):not(.on):not([aria-pressed="true"]) { background: transparent; box-shadow: none; border-color: transparent; }   /* mon109（作者）：播控列按鈕拿掉圓形外框，平常只留 icon（命中區 32／40px 不變）；四主題共用（含 hardware） */
:root .rm-tr .btn:not([hidden]):not(.on):not([aria-pressed="true"]):hover { background: var(--act-bg); }   /* 滑過／鍵盤聚焦／按下＝淡底色回饋 */
:root .rm-tr .btn:not([hidden]):not(.on):not([aria-pressed="true"]):focus-visible { background: var(--act-bg); }
:root .rm-tr .btn:not([hidden]):not(.on):not([aria-pressed="true"]):active { background: var(--act-bg); filter: brightness(.92); }
:root .rm-tr .btn:not([hidden]).on, :root .rm-tr .btn:not([hidden])[aria-pressed="true"] { background: transparent; box-shadow: none; border-color: transparent; color: var(--accent); }   /* mon110（作者）：開啟狀態也不畫圓底，只把 icon 變成強調色 */
:root .rm-tr .btn:not([hidden]).on:hover, :root .rm-tr .btn:not([hidden])[aria-pressed="true"]:hover { background: var(--act-bg); }
:root .rm-tr .btn.spd { font-size: 14px; font-weight: 600; letter-spacing: -.02em; font-variant-numeric: tabular-nums; font-feature-settings: "tnum"; }   /* mon111（作者：倍速字太小）：與循環鈕同一組——同 32px 圓、同 20px icon 的光學重量（字級 14px／字重 600 ≈ 線寬 1.75 的 icon）；「1.5×」「0.5×」四個字元縮成 13px 才放得進圓內 */
:root .rm-tr .btn.spd[data-long] { font-size: 13px; letter-spacing: -.03em; }
:root .rm-tr .btn.rm-sim:not(.on) { color: var(--mute); }   /* mon111：介面預覽「關」＝灰（開＝強調色） */
:root .rm-tr .btn.rm-sim:not(.on):hover, :root .rm-tr .btn.rm-sim:not(.on):focus-visible { color: var(--ink); }
.rm-tr .rm-vol input, .rm-menu .rm-vol input { height: 24px; margin: 0; cursor: pointer; }   /* mon111（作者）：音量滑桿命中區高 24px（原生把手約 16px 不變，點整條高度都抓得到） */
:root[data-theme] .rm-tr .rm-vol input[type="range"][aria-label], :root[data-theme] .rm-menu .rm-vol input[type="range"][aria-label] { height: 24px; }
body.vlay .rm-tra > #rmVol input { width: 110px; }   /* 直式第 1 列右側：盡量長（≤120px），至少 80px；放不下由 fitBar 收進 ⋯ */
:root .rm-tr .btn.rm-sim svg { width: 20px; height: 20px; }
:root .rm-tr .btn.rm-sim { position: relative; }
:root .rm-tr .btn.rm-sim[data-name]::after { content: attr(data-name); position: absolute; right: -2px; bottom: -3px; padding: 0 3px; font-size: 9px; line-height: 12px; font-weight: 700; letter-spacing: 0; border-radius: 6px; color: var(--on-accent); background: var(--accent-fill); pointer-events: none; }   /* U12：平台小字角標（不是 z-index，同按鈕內） */   /* tr98：介面預覽鈕＝小視窗＋平台 icon（20px 才看得清楚鏡頭／音符） */
:root .rm-tr .btn.rm-more { font-size: 16px; }
:root .rm-tr .btn svg { width: 20px; height: 20px; stroke-width: 1.75px; }   /* mon110（作者：icon 大小不一）：播控列所有 icon 同一個 20px 框、線寬 1.75px（不論 viewBox 16／24 都用非縮放線寬，有效線寬一致）；時間碼、速度「1×」是文字另算 */
:root .rm-tr .btn svg :is(path, rect, circle, line, polyline, polygon):not(.k) { vector-effect: non-scaling-stroke; }
@container (max-width: 470px) { .rm-tr { gap: 4px; --px: 6px; } .rm-tr .rm-tc { font-size: 14px; letter-spacing: 0; } .rm-tr .rm-tc small { display: none; } }
.rm-menu .rm-vol { display: flex; align-items: center; gap: 6px; } .rm-menu .rm-vol input { flex: 1; min-width: 0; accent-color: var(--accent); }
.rm-menu .rm-mbtns { display: flex; flex-direction: column; align-items: stretch; gap: 6px; } .rm-menu .rm-mbtns:empty { display: none; }
.rm-menu .rm-mbtns > * { flex: none; } .rm-menu .rm-mbtns .btn { justify-content: flex-start; }
.rm-menu .rm-mbtns [data-ml]::before { content: attr(data-ml); color: var(--text2); margin-right: 8px; }   /* 收進 ⋯ 時：速度「速度 1×」、音量列前面加名稱 */
.rm-simw { flex: none; display: inline-flex; align-items: center; gap: 4px; } .rm-simplat { display: none; }
.rm-menu .rm-mbtns .rm-simw { display: flex; } .rm-menu .rm-mbtns .rm-simplat { display: inline-flex; margin-left: auto; }   /* 收進 ⋯：開關＋「選平台」子選單 */
body.rland .rm-simw, body.rland .rm-menu .rm-mbtns .rm-simw { display: none; }   /* H1：橫式沒有 IG／抖音介面模擬 */
.rm-simmenu { z-index:calc(var(--z-popover) + 1); }
.rm-menu { position: fixed; z-index:var(--z-popover); min-width: 200px; padding: 8px 10px; display: flex; flex-direction: column; gap: 8px; background: var(--pop); color: var(--ink); border: 1px solid var(--line2); border-radius: 8px; box-shadow: var(--shadow); font-size: 13px; }
.rm-menu[hidden] { display: none; }
.rm-menu .rm-mrow { display: flex; align-items: center; gap: 8px; }
.rm-menu input[type=range] { flex: 1; min-width: 0; accent-color: var(--accent); }
.rm-menu .rm-mst { color: var(--mute); font-size: 12px; line-height: 1.5; }
.rm-padhint { position: absolute; left: 10px; right: 10px; bottom: 4px; text-align: center; font-size: 12px; line-height: 18px; color: var(--mute); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; pointer-events: none; }
.rm-padhint[hidden] { display: none; }
.rm-sim { flex: none; white-space: nowrap; }
.rm-sim.on { border-color: transparent; color: var(--act-fg); background: var(--act-bg); font-weight: 600; }
.rm-stage .rm-simsvg { position: absolute; inset: 0; pointer-events: none; }
.rm-stage .rm-simsvg svg { width: 100%; height: 100%; display: block; }
.rm-stage .rm-simsvg[hidden] { display: none; }
`;

  const M = {
    store: null, el: null, mode: 'story', liveEdit: false, srcPos: 0, cur: null, curMedia: null, file: '', vp: null, pos: 0, paused: true, dur: 0,
    loop: false, vol: 100, muted: false, lastEmit: null, pendingSeek: null, live: null, drag: null,
    kcOk: true, shCo: '', rectKey: '', loadSeq: 0, hidden: false, msg: '', sim: 'off', simKey: '', faceBusy: null, edl: null, vpc: {}, stills: {}, stillWait: 0, hwSeen: new Set(), sk: { rows: {}, clips: {}, glsl: '', loaded: false, noFx: false, sig: null, busy: false, err: '' }, skLive: null, shSk: '', l4: {}, l4C: {}
  };
  let E = {};   // DOM
  const mpv = (...cmd) => M.store.call('mpv', { cmd });

  /* ---------- 故事時間換算 ---------- */
  const clipLen = s => Math.max(0, (s.out_s - s.in_s) / (s.speed || 1));
  const LO = () => (M.store.layoutOf ? M.store.layoutOf(M.store.story || []) : (() => { let t = 0; return (M.store.story || []).map(c => { const d = clipLen(c); const o = { c, t, d, ov: 0 }; t += d; return o; }); })());   // 溶接轉場讓兩段重疊：起點用 store.layoutOf（shell.js）
  function storyStart(id) { const o = LO().find(o => o.c.id === id); return o ? o.t : 0; }
  function visStart(id) { const L = LO(), i = L.findIndex(o => o.c.id === id); return i < 0 ? 0 : xfT(L, i); }   /* ④：監視器上這段第一格出現的成片秒（溶接在重疊中點硬切；跳到某段＝跳到這裡，不然看到的是前一段） */
  function storyTotal() { const L = LO(); return L.length ? L[L.length - 1].t + L[L.length - 1].d : 0; }
  function clipAt(t) { const L = LO(); for (let i = L.length - 1; i >= 0; i--) if (t >= L[i].t - 1e-6) return { s: L[i].c, a: L[i].t }; return L.length ? { s: L[0].c, a: 0 } : null; }
  const curClip = () => (M.store.story || []).find(s => s.id === M.cur) || null;
  /* storySig()＝故事裡影響畫面聲音的東西（字幕、字卡、音量關鍵影格不算）；④ 起只給 F9 storyKey 用（預覽檔拿掉了）。 */
  const noGainKf = kf => { if (!kf || kf.gain_db == null) return kf; const o = Object.assign({}, kf); delete o.gain_db; return o; };
  function storySig() {
    const S = M.store.settings ? Object.assign({}, M.store.settings() || {}) : null, D = M.store.data || {}; if (S) { delete S.captions; delete S.export; delete S.vo_script; }   /* W6：讀稿機的稿子不影響畫面聲音 */
    return JSON.stringify([(M.store.story || []).map(s => [s.media, s.in_s, s.out_s, s.speed, s.mute, s.crop, noGainKf(s.kf), s.fade_in, s.fade_out, s.fade_in_curve, s.fade_out_curve, s.kb, s.trans_in, s.audio_src, s.frame, s.rot, s.rot_bg, s.color, s.curve]), S,
      (D.voice || []).map(v => [v.file, v.start_s, v.in_s, v.out_s, v.gain_db, v.mute]), (D.music || []).map(m => [m.file, m.start_s, m.in_s, m.out_s, m.gain_db, m.mute, m.fade_in, m.fade_out, m.fade_in_curve, m.fade_out_curve]), ovAud()]);   /* v0.5.21：旁白、聲音來源改了也要重做；P2a：音樂也算（原本漏了） */
  }
  /* fx1 ③（2026-11-18 作者：鮮豔的對比也要預覽＝輸出）：調色整段交給 kgrot.glsl kacha color——RGB 段（colorbalance／curves）＋ ffmpeg vf_eq 定點算法的 eq（預設一段、使用者一段），
     參數照 core/reel_text.py（算式在 tlshared.js TLSHARED.KC）；對拍見 內部開發報告、tests/test_color_grade.py */
  /* intcol：純函式搬到 tlshared.js（TLSHARED.KC，訪談監視器共用）；這裡留同名別名，呼叫端不改 */
  const KC = window.TLSHARED.KC, KC_OFF = KC.OFF, kcNorm = KC.norm, knVals = KC.knVals, kcFor = KC.forColor;
  /* col1（W14）Log 還原：settings.media_log[素材 id]＝{lut, on}；LUT 貼圖在 main.js 產生的 shader（M.col）。回 LUT 檔名或 '' */
  function mediaLog(mid) { const S = M.store.settings ? M.store.settings() || {} : {}, L = S.media_log && S.media_log[mid]; return L && L.lut && L.on !== false ? String(L.lut) : ''; }
  function kcStr(color, mid) { return kcFor(color, mid ? mediaLog(mid) : '', { hold: !!M.cmpHold, col: M.col || {}, hx: M.shPq || 0 }); }
  /* col1：專案用到的 LUT（Log 還原＋風格）→ main.js 產生 shader（貼圖）→ 載好才在 kcStr 用（沒載好＝LUT 段先不畫，其餘照常） */
  function colSig() { const S = M.store.settings ? M.store.settings() || {} : {}, ml = S.media_log || {}, log = [], look = [];
    for (const k of Object.keys(ml).sort()) { const L = ml[k]; if (L && L.lut && L.on !== false && !log.includes(L.lut)) log.push(String(L.lut)); }
    for (const s of M.store.story || []) { const lk = s.color && s.color.look; if (lk && lk.lut && !look.includes(lk.lut)) look.push(String(lk.lut)); }
    return { log: log.slice(0, 8), look: look.slice(0, 8), over: log.length > 8 || look.length > 8 }; }   /* over＝超過 8 顆（shader 貼圖上限）→ 右欄提示（colorfix 🟢12） */
  function colSync() {
    if (!M.store || !M.store.call) return; const w = colSig(), k = JSON.stringify(w); M.col = M.col || { log: [], look: [], loaded: false, key: '' };
    if (k === M.col.key || k === M.col.want) return; M.col.want = k;
    if (!w.log.length && !w.look.length) { M.col = { log: [], look: [], loaded: false, key: k }; Promise.resolve(M.store.call('color_lut', { op: 'glsl', log: [], look: [] })).catch(() => {}); M.shCo = ''; colorUpdate(); return; }
    Promise.resolve(M.store.call('color_lut', Object.assign({ op: 'glsl' }, w))).then(r => {
      if (!r || r.superseded || M.col.want !== k) return; var mi = r.missing || {}, nm = function (L, a) { return L.map(function (n, i) { return a && a[i] ? '' : n; }); }; M.col = { log: nm(w.log, mi.log), look: nm(w.look, mi.look), over: !!w.over, loaded: !!(r.ok && r.loaded), key: k, noFx: !!(r && r.noFx), err: r.ok ? '' : String(r.error || '') };
      M.shCo = ''; colorUpdate(); if (M.store.emit) M.store.emit('colorlut', M.col);
    }, () => { M.col.want = ''; });
  }
  function fps() { const d = M.store.data || {}; return (d.target && d.target.fps) || 30; }

  /* ---------- 監視器矩形 ---------- */
  function canvasChanged() {   /* 直式⇄橫式：快取鍵全部作廢，下一輪照新畫布重算重送 */
    requestAnimationFrame(() => { if (!E.root) return; M.lastCrop = ''; M.capKey = ''; M.cardKey = ''; M.gzKey = ''; M.simKey = ''; M.ovl = []; M.zr = null; layout(); if (M.file) { cardUpdate(); capUpdate(); gzDraw(); } });
  }
  function layout() {
    if (!E.root) return;
    const wrap = E.monwrap, W = M.el.clientWidth;
    const narrow = false; E.padHint.hidden = true; void W;   /* kacha-43：構圖墊搬到右欄「構圖」卡片，監視器欄整欄給監視器 */
    const aw = Math.max(0, Math.min(wrap.clientWidth, M.el.clientWidth || wrap.clientWidth) - 20),   /* 保險：不超過監視器欄（掛載點）寬 */ ah = Math.max(0, wrap.clientHeight - (narrow ? 54 : 38));   /* 上 28px 留給片段標籤（mpv 蓋在監視器矩形上，標籤不能進框內） */
    let bh = ah, bw = Math.round(bh * AR); if (bw > aw) { bw = aw; bh = Math.round(bw / AR); }
    E.box.style.width = bw + 'px'; E.box.style.height = bh + 'px';
    drawPad(); reportRect(); simUpdate(); splitDraw();
  }
  /* ---------- color2 分割比對（右欄調色頁〔分割〕）：M.cmpSplit＝畫布上的位置 0～1（null＝關），只改 shader 參數（shOpts 的 splitStr），不換檔、不寫故事 ---------- */
  function splitSet(v) {
    v = v == null || v === false ? null : v === true ? (M.cmpSplit != null ? M.cmpSplit : 0.5) : Math.min(0.98, Math.max(0.02, +v || 0.5));
    if (v === M.cmpSplit) return; M.cmpSplit = v; splitDraw(); shSend(); if (M.store && M.store.emit) M.store.emit('colorsplit', { on: v != null, x: v });
  }
  /* ---------- color2 白平衡吸管：吸管模式＝監視器顯示調色前（同按住比對：只留 Log 還原）＋十字游標；點一下＝main.js mon_pick 取那一塊平均（mpv window 截圖）→ cb({rgb}｜{error})；Esc／再按一次＝cb(null) ---------- */
  function wbPick(cb) {
    if (cb === undefined) return !!M.wb;
    const end = r => { const w = M.wb; if (!w) return; M.wb = null; if (E.wb) { E.wb.remove(); E.wb = null; } document.removeEventListener('keydown', w.key, true); M.cmpHold = false; colorUpdate(); try { w.cb(r); } catch (e) {} };
    if (cb === null) { end(null); return false; }
    if (M.wb) end(null);
    const o = E.wb = h('div', 'rm-wbpick'); o.append(h('span', '', LC.t('reel.insp.color.wbHint'))); o.setAttribute('role', 'button'); o.setAttribute('aria-label', LC.t('reel.insp.color.wbHint'));
    const key = e => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); end(null); } };
    M.wb = { cb, key }; document.addEventListener('keydown', key, true); E.box.append(o); M.cmpHold = true; colorUpdate();
    o.addEventListener('pointerdown', async e => {
      e.preventDefault(); e.stopPropagation(); const r = E.box.getBoundingClientRect(); if (r.width < 2) return;
      const x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height; let j = null;
      await new Promise(res => setTimeout(res, 60));   /* 調色前的畫面（kc_on=0）上屏 */
      try { j = M.store && M.store.call ? await M.store.call('mon_pick', { x, y }) : null; } catch (er) { j = { error: String(er && er.message || er) }; }
      M.wbLast = { x, y, r: j }; end(j && j.ok ? { rgb: j.rgb, x, y } : { error: (j && j.error) || 'no_call' });
    });
    return true;
  }
  function splitDraw() {
    if (!E.box) return; let el = E.split;
    if (M.cmpSplit == null) { if (el) el.hidden = true; return; }
    if (!el) {
      el = E.split = h('div', 'rm-split'); el.setAttribute('role', 'slider'); el.tabIndex = 0; el.setAttribute('aria-valuemin', '0'); el.setAttribute('aria-valuemax', '100'); el.setAttribute('aria-label', LC.t('reel.insp.color.splitLine'));
      el.append(h('span', 'sl', LC.t('reel.insp.color.splitL')), h('i'), h('span', 'sr', LC.t('reel.insp.color.splitR'))); E.box.append(el);
      const at = e => { const r = capVidRect(); return r.width > 1 ? (e.clientX - r.left) / r.width : 0.5; };
      el.addEventListener('pointerdown', e => { e.preventDefault(); e.stopPropagation(); el.setPointerCapture(e.pointerId); el.focus(); splitSet(at(e)); });
      el.addEventListener('pointermove', e => { if (el.hasPointerCapture(e.pointerId)) splitSet(at(e)); });
      el.addEventListener('keydown', e => { const d = e.key === 'ArrowLeft' ? -1 : e.key === 'ArrowRight' ? 1 : 0; if (d) { e.preventDefault(); e.stopPropagation(); splitSet(M.cmpSplit + d * (e.shiftKey ? 0.1 : 0.02)); } else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); splitSet(null); } });
    }
    const br = E.box.getBoundingClientRect(), vr = capVidRect(), x = M.cmpSplit;
    Object.assign(el.style, { left: (vr.left - br.left + x * vr.width) + 'px', top: (vr.top - br.top) + 'px', height: vr.height + 'px' }); el.hidden = false;
    el.setAttribute('aria-valuenow', String(Math.round(x * 100))); el.title = rotNow() ? LC.t('reel.insp.color.splitRot') : LC.t('reel.insp.color.splitTip');
  }
  function reportRect() {
    if (!E.box || !M.store) return;
    const r = E.box.getBoundingClientRect(); l4Kick();
    const off = M.hidden || M.popCover || !!M.msg || r.width < 8 || r.height < 8 || !M.el.isConnected || M.el.offsetParent === null || document.visibilityState === 'hidden';
    window.__monRect = off ? null : { left: r.left, top: r.top, right: r.right, bottom: r.bottom };   /* A0：給 TLSHARED.placeFloating 避開（mpv 原生視窗在網頁之上） */
    const a = off ? { x: 0, y: 0, w: 0, h: 0, dpr: devicePixelRatio } : { x: Math.round(r.left), y: Math.round(r.top), w: Math.round(r.width), h: Math.round(r.height), dpr: devicePixelRatio };
    const k = [a.x, a.y, a.w, a.h, a.dpr].join(','); if (k === M.rectKey) return; M.rectKey = k;
    simResize(a);   /* B7（F1）：監視器大小變了，介面預覽疊層要照新大小重送（mpv 視窗由主程序晚一步才改大小，疊層不重送就沿用舊大小的位置，切直式後偏一截） */
    if (M.st) { const c = curClip(); if (c) applyCrop(M.live || M.store.kfCrop(c)); } if (M.pk) pkHint();   /* compose：拉伸的 scale 與 kz 跟監視器比例有關 */
    if (M.store.monitorRect) M.store.monitorRect(a);   // 外框在讀取中／錯誤畫面時會擋住，恢復後補送
    else Promise.resolve(M.store.call('monitor_rect', a)).catch(() => {});
  }
  function setMsg(t) { M.msg = t || ''; E.msg.textContent = M.msg; M.rectKey = ''; reportRect(); }

  /* ---------- 載入 ---------- */
  async function waitVP(seq, m, file) {
    for (let i = 0; i < 40; i++) {
      if (seq !== M.loadSeq) return null;
      let vp = null; try { vp = await mpv('get_property', 'video-params'); } catch (e) { vp = null; }
      if (vpFull(vp)) return vp;
      if (vp === undefined || (M.store.mock && i > 2)) break;   // mock／拿不到屬性：改用素材中繼資料
      await new Promise(r => setTimeout(r, 75));
    }
    /* 備援：用 reel_data 的 w／h／rot（rot 跟 mpv video-params/rotate 同為順時針度數；只在播原檔時可信，proxy 解析度可能不同） */
    if (seq === M.loadSeq && m && file === m.abs && m.w > 0 && m.h > 0) return { w: m.w, h: m.h, rotate: m.rot || 0, fallback: true };
    return null;
  }
  /* fx86：mpv 還沒解出第一格時 video-params 可能只有 {w, h}（沒有 rotate、pixelformat）——收下來會把直拍（rotate 90／270）當橫的裁（監視器變成中間一條橫帶）。要等完整的 */
  function vpFull(vp) { return !!(vp && typeof vp === 'object' && vp.w > 0 && (vp.pixelformat || vp.rotate != null)); }
  function vpAsp(m, file) { return vpGuess(m, file) || (m && (m.disp_w || m.w) > 0 ? { w: +(m.disp_w || m.w), h: +(m.disp_h || m.h), rotate: 0, fallback: true, asp: true } : null); }   /* compose：沒播過的代理檔＝只知道顯示比例（代理是轉正的）；zoom／pan／拉伸只要比例 */
  function vpGuess(m, file) { return M.vpc[file] || (m && file === m.abs && m.w > 0 && m.h > 0 ? { w: m.w, h: m.h, rotate: m.rot || 0, fallback: true } : null); }   /* 載入前先猜尺寸：播過的檔用快取，原檔用 reel_data 的 w／h／rot（同 waitVP 備援）；proxy 沒播過＝不知道 */
  async function loadClip(s, keepPos) {
    const m = M.store.media(s.media); if (!m) { setMsg(LC.t('reel.mon.c.loadClip.01', { media: s.media + '' })); return; }
    const seq = ++M.loadSeq; const file = m.proxy || m.abs;
    M.cur = s.id; M.curMedia = m; M.vp = null; M.lastCrop = ''; M.curIn = [s.in_s, s.out_s, s.speed || 1, srcOf(s)]; setMsg('');
    const start = keepPos != null ? clamp(keepPos, s.in_s, Math.max(s.in_s, s.out_s - 0.02)) : s.in_s; M.srcPos = start;
    const play = M.autoplay; M.autoplay = false;   // 片段模式播到結尾自動接下一段：這段直接播
    const o = ['start=' + start.toFixed(3), 'pause=' + (M.paused && !play ? 'yes' : 'no'), 'speed=' + (s.speed || 1) * (M.speedNow || 1)];
    if (m.kind === 'image') o.push('image-display-duration=inf');
    else if (M.loop) o.push('ab-loop-a=' + s.in_s.toFixed(3), 'ab-loop-b=' + s.out_s.toFixed(3), 'end=none');
    else o.push('end=' + s.out_s.toFixed(3), 'ab-loop-a=no', 'ab-loop-b=no');
    const ao = srcOf(s) === 'main' ? mainOpt(m, file) : audioOpt(m); M.aDelay = Number((ao.match(/,audio-delay=(-?[\d.]+)$/) || [])[1]) || 0;   /* 主混音 audio-delay＞0：mpv 的 end 要等延後的聲音也播到才停（畫面停在最後一格、聲音多播 offset 秒，onProp 自己在出點停） */
    const vp0 = vpGuess(m, file), c0 = M.live || M.store.kfCrop(s); M.st = null; M.stZ = null; const sg0 = vp0 && stOk() ? stGeo(s, c0, vp0) : null;
    if (sg0) { M.st = sg0; M.stZ = stZP(sg0.tex, vp0); M.lastCrop = ''; o.push('video-crop=', 'video-zoom=0', 'video-pan-x=' + M.stZ[1].toFixed(5), 'video-pan-y=' + M.stZ[2].toFixed(5), 'video-scale-x=' + M.stZ[5].toFixed(5), 'video-scale-y=' + M.stZ[6].toFixed(5)); }   /* compose：卡片／完整＝不裁切、拉伸（per-file：第一格就對、換檔自動還原） */
    else { if (M.scOk) o.push('video-scale-x=1', 'video-scale-y=1'); M.lastCrop = vp0 ? cropStr(c0, vp0) : ''; o.push('video-crop=' + M.lastCrop); }
    M.crSmall = !sg0 && vp0 && cropSmall(c0) && M.kcOk ? smallAR(vp0, M.lastCrop) : false;   /* win87：shader 沒載入＝不撐（撐了沒人縮回＝變形），mpv 自己縮、留邊黑 */ if (M.crSmall) { M.zr = zbgRect(c0, vp0); o.push('video-aspect-override=' + M.crSmall); }   /* fx86：zoom <1＝撐成 9:16（per-file，換檔自己還原） */   /* 構圖跟著 loadfile 當 per-file 選項：第一格就裁好（先清空再載入＝換段閃一格全畫面，#17）；檔案結束 mpv 自己還原成全域的空值 */
    setAf(''); ksmOff(); setFx(fxc(s.audio_fx, s.id)); if (M.xfKey) { M.xfKey = ''; M.store.call('mon_xf', {}); }   /* xf2s2：離開 EDL＝主機混色關 */ await mpv('loadfile', file, 'replace', 0, o.join(',') + ao);
    if (/,audio-files=/.test(ao)) { let tl = null; try { tl = await mpv('get_property', 'track-list'); } catch (e) {}   /* st105：外部主混音的 aid 不能寫死 2／1（iPhone 檔有 aac＋apac 兩軌時外部音軌是第 3 軌，aid=2＝apac→狂噴解碼失敗）：看 track-list，選外部那條 */
      if (seq === M.loadSeq && Array.isArray(tl)) { if (tl.some(x => x && x.type === 'audio' && NO_DEC_A.includes(x.codec))) M.noDecSeen = true; const ex = tl.filter(x => x && x.type === 'audio' && x.external); if (ex.length && M.noDecSeen) mpv('set_property', 'aid', ex[ex.length - 1].id); } }
    if (seq !== M.loadSeq) return;   /* winsolo：等 loadfile／track-list 時已經換載別的（例如整支 EDL）→ 不能再把 M.file 蓋回這支（蓋回去＝mpv 在 EDL、App 以為在單檔：拖動不關聲音、S／M 不跟） */
    M.file = file; applyMute(); updLabel(); drawPad(); simUpdate(); M.capKey = ''; M.cardKey = ''; capUpdate(); M.kbKey = ''; M.zpV = null; M.rotKey = ''; lvApply(); applyGain(); kbUpdate();
    M.vp = await waitVP(seq, m, file); if (seq !== M.loadSeq) return; if (M.vp) M.vpc[file] = M.vp; shSend();
    applyCrop(M.live || M.store.kfCrop(s));   /* 即時調整中（構圖墊正在拖）：用拖到的位置，不跳回存檔值 */
    drawPad(); hwCheck(seq, m, file);
  }
  /* 硬解檢查（2026-11-18 作者 #6：Mac 短片預設直接播原檔）：播原檔（還沒代理）時看 libmpv 的 hwdec-current；不是 videotoolbox＝這支硬解沒吃到
     → 通知主程序記下並在背景補做代理（reel_proxy_nohw；每支只報一次）。window.__pxHwFake＝測試假裝 hwdec-current 的值 */
  async function hwCheck(seq, m, file) {
    if (!MAC || !m || m.kind !== 'video' || file !== m.abs || m.proxy || M.hwSeen.has(m.id)) return;
    await new Promise(r => setTimeout(r, 300)); if (seq !== M.loadSeq) return;
    let hw = null; try { hw = await mpv('get_property', 'hwdec-current'); } catch (e) {}
    if (window.__pxHwFake != null) hw = String(window.__pxHwFake);
    if (typeof hw !== 'string' || seq !== M.loadSeq) return;
    M.hwSeen.add(m.id); M.hwLast = { id: m.id, hw };
    if (!/videotoolbox/.test(hw)) Promise.resolve(M.store.call('reel_proxy_nohw', { id: m.id, rel: m.rel, abs: m.abs, hwdec: hw })).catch(() => {});
  }
  function pxSide() { clearTimeout(M.pxSideTm); M.pxSideTm = 0; if (!inEdl()) return; if (!M.paused || M.drag || M.pxOn || M.edlPend) { M.pxSideTm = setTimeout(pxSide, 1500); return; } xfChk(); ovKick(); }
  /* 背景代理做好（shell.js pxRefresh 發 proxySwap）：監視器正停在那支的原檔（暫停、沒在即時調整）→ 當場換代理，位置不變；播放中就等下次載入 */
  function proxySwap(o) {
    const m = M.curMedia; if (!m || !o || !(o.ids || []).includes(m.id) || !m.proxy || M.file !== m.abs || !M.paused || M.live) return;   /* 整支影片（EDL）上 M.file 是 edl://，不會進來 */
    if (M.cur) { const s = (M.store.story || []).find(x => x.id === M.cur); if (s) loadClip(s, M.srcPos); }
    else { const pos = M.pos || 0; loadMedia(m).then(() => { if (pos > 0) mpv('seek', pos, 'absolute+exact'); }).catch(() => {}); }
  }
  function audioOpt(m) {   /* 代理檔只有畫面（訪談流程的 proxy，2026-11-05 作者：短片沒聲音）→ 另外掛原始檔的聲音；mpv 選項值用 %位元組數% 跳脫（路徑可能有逗號、中文） */
    if (!m || !m.proxy || !m.abs || m.proxy_audio === true || m.has_audio === false || m.kind === 'image') return '';   /* kacha-48：proxy_audio 沒值（代理是背景才做好的）也當作代理沒聲音 → 掛原始檔聲音 */
    return ',audio-files=%' + new TextEncoder().encode(m.abs).length + '%' + m.abs;
  }
  /* v0.5.21 多機訪談：片段用「對齊過的主混音」→ 掛主混音當外部音軌、audio-delay＝offset（錄音機秒＝影片秒 − offset，主混音要晚 offset 秒播）、aid 選它
     （檔案自己有聲音時外部音軌是第 2 軌，沒有是第 1 軌）。片段模式聽到的就是成片會用的聲音。 */
  const srcOf = s => (M.store.audioSrc ? M.store.audioSrc(s) : 'clip');
  function mainOpt(m, file) {
    const ma = M.store.data && M.store.data.main_audio; if (!ma || !ma.file || m.cam_offset == null) return audioOpt(m);
    const own = file === m.abs ? m.has_audio !== false : m.proxy_audio === true;
    return ',audio-files=%' + new TextEncoder().encode(ma.file).length + '%' + ma.file + ',aid=' + (M.noDecSeen ? 'no' : own ? 2 : 1) + ',audio-delay=' + Number(m.cam_offset).toFixed(4);
  }
  function trackHeard(k) { const T = M.store.tracks ? M.store.tracks() : null; if (!T) return true; const so = Object.keys(T).some(x => T[x] && T[x].solo); return so ? !!(T[k] && T[k].solo) : !(T[k] && T[k].mute); }   /* solob：Solo 加回來（只管監視器、不存專案；shell 記在記憶體）——有任何 S 亮＝只聽 S 亮的（Solo 優先於 M，同訪談頁）；沒有 S＝看 M。k＝'ov'（疊加片段聲音，沒有自己的 S／M）：有 S 亮就聽不到 */
  async function loadMedia(m) {
    const seq = ++M.loadSeq; M.cur = null; M.curMedia = m; M.vp = null; M.lastCrop = ''; M.aDelay = 0; setMsg(''); smallOff(); if (M.zr) { M.zr = null; shSend(); }
    const want = M.srcWant === m.id && m.kind !== 'image'; if (want) M.paused = false;   /* W6：雙擊＝直接用 pause=no 載入（不等載好再補） */
    setAf(''); ksmOff(); setFx(''); if (M.xfKey) { M.xfKey = ''; M.store.call('mon_xf', {}); } await mpv('loadfile', m.proxy || m.abs, 'replace', 0, 'video-crop=,start=0,pause=' + (M.paused ? 'yes' : 'no') + ',speed=' + (M.speedNow || 1) + ',end=none,ab-loop-a=no,ab-loop-b=no' + (m.kind === 'image' ? ',image-display-duration=inf' : '') + audioOpt(m));
    M.file = m.proxy || m.abs; applyMute(); updLabel(); drawPad(); simUpdate(); M.zpV = null; kbUpdate();   /* P4：同 openRender（EDL 的 zoom／pan 換檔還原） */
    M.srcDur = m.kind === 'image' ? 0 : (m.dur || 0); M.pos = 0; srcUI();
    if ((want || M.srcWant === m.id) && seq === M.loadSeq) { M.srcWant = null; if (m.kind !== 'image') mpv('set_property', 'pause', false); }   /* W6：雙擊＝載好就播（loadfile 送出時還不知道要播） */
    M.vp = await waitVP(seq, m, M.file); drawPad(); hwCheck(seq, m, M.file);
  }
  /* ---------- W6（list #36）素材預覽模式：點／雙擊素材庫＝監視器換成那支素材（liveEdit＝'media'），雙擊另外直接播；監視器下方顯示素材自己的時間軸可拖曳；
     Esc、點主時間軸任意處、「回整支影片」＝退出回整支影片。只換監視器畫面，不改故事 ---------- */
  const srcOn = () => M.liveEdit === 'media' && !!M.curMedia && M.cur == null;
  function srcUI() {
    if (!E.src) return; const on = srcOn(), vid = on && M.curMedia.kind !== 'image';
    if (E.src.hidden !== !on) { E.src.hidden = !on; M.rectKey = ''; layout(); }
    if (!on) return; E.srcBar.style.visibility = vid ? '' : 'hidden';
    const d = M.srcDur || M.dur || 0, x = vid ? clamp(M.srcDrag != null ? M.srcDrag : M.pos || 0, 0, d || 0) : 0, f = d > 0 ? x / d : 0;
    E.srcBar.firstChild.style.width = (f * 100).toFixed(3) + '%'; E.srcBar.lastChild.style.left = (f * 100).toFixed(3) + '%'; E.srcBar.setAttribute('aria-valuenow', x.toFixed(2)); E.srcBar.setAttribute('aria-valuemax', d.toFixed(2));
    E.srcTc.textContent = vid ? fmtTC(x, fps()) + LC.t('reel.x.mon.002') + fmtTC(d, fps()) : LC.t('reel.mon.s.srcUI.01');
  }
  function srcPlay(id) {   /* 雙擊素材庫：進素材預覽並播放（已經在看這支＝從目前位置播；播到尾＝從頭） */
    const m = M.store.media(id); if (!m || M.rec) return false;
    if ((M.store.sel || {}).kind !== 'media' || M.store.sel.id !== id || !srcOn() || M.curMedia.id !== id) { M.srcWant = id; if ((M.store.sel || {}).kind === 'media' && M.store.sel.id === id) onSelect(); else M.store.select('media', id); return true; }
    if (m.kind === 'image') return true;
    if (M.file !== (m.proxy || m.abs)) { M.srcWant = id; loadMedia(m); return true; }   /* 單擊的 loadfile 還在路上：重送一次 pause=no 的 loadfile（之後補 set pause 會被那個檔的 per-file pause=yes 蓋掉） */
    if (M.paused) { if (M.srcDur && M.pos >= M.srcDur - 0.05) seekTo(0); mpv('set_property', 'pause', false); }
    return true;
  }
  function srcExit() { if (!srcOn()) return false; M.srcWant = null; M.srcDrag = null; if (!M.paused) { mpv('set_property', 'pause', true); M.paused = true; if (M.store.setView) M.store.setView({ playing: false }); } setMode('story'); return 'exit'; }   /* flaky1129：暫停要當場記下——pause 事件還沒回來時 setMode('story') 會用舊的 M.paused＝false 載整支（pause=no）→ 退出素材預覽後整支接著播 */
  function srcSeekAt(clientX, done) {
    const r = E.srcBar.getBoundingClientRect(), d = M.srcDur || M.dur || 0; if (!(d > 0) || r.width < 2) return; const x = clamp((clientX - r.left) / r.width, 0, 1) * d;
    M.srcDrag = done ? null : x; if (done) M.pos = x; srcUI(); M.srcSeekN = (M.srcSeekN || 0) + 1;
    if (done) { coFlush(); mpv('seek', x.toFixed(3), 'absolute+exact'); } else co('srcseek', () => mpv('seek', x.toFixed(3), 'absolute+keyframes'));   /* 拖的時候關鍵格（快）、放手對到那一格 */
  }
  /* ---------- 連續播放（v0.5.36，2026-11-08 作者：片段模式跨段有明顯頓點）：按播放＝整條故事用 mpv EDL 一次載入（每段 檔,start＝入點,length＝長度），
     聲音另開 !new_stream：自己收音的段落用素材音軌、主混音段落用主混音檔對應區段（主混音秒＝素材秒 − cam_offset，同 reel_audio.main_mix；起點為負／超出檔尾、
     片段靜音、軌道靜音／獨奏、素材沒聲音 → 補靜音段）。影像與聲音在同一條時間軸上：跨段不重開檔，也沒有 audio-delay 造成的「開頭幾秒沒主混音」。
     暫停時選段、拖邊緣 peek、循環仍用單段載入；故事有照片時退回逐段播。速度≠1 的段落：EDL 用素材長度，進段時改 mpv speed ---------- */
  const edlEsc = p => '%' + new TextEncoder().encode(p).length + '%' + p;
  let SIL = '';
  function silence() {   // 1 秒靜音 WAV（1 kHz 8-bit 單聲道，hex:// 記憶體來源，不寫檔）
    if (SIL) return SIL; const n = 1000, b = new Uint8Array(44 + n), dv = new DataView(b.buffer), w = (o, t) => { for (let i = 0; i < t.length; i++) b[o + i] = t.charCodeAt(i); };
    w(0, 'RIFF'); dv.setUint32(4, 36 + n, true); w(8, 'WAVEfmt '); dv.setUint32(16, 16, true); dv.setUint16(20, 1, true); dv.setUint16(22, 1, true); dv.setUint32(24, 1000, true); dv.setUint32(28, 1000, true); dv.setUint16(32, 1, true); dv.setUint16(34, 8, true); w(36, 'data'); dv.setUint32(40, n, true); b.fill(128, 44);
    return (SIL = 'hex://' + Array.from(b, x => x.toString(16).padStart(2, '0')).join(''));
  }
  const inEdl = () => !!(M.edl && M.file && M.file === M.edl.file);
  /* W2（2026-11-17 作者：加素材到時間軸要等預覽）：照片在 EDL 裡用替身（main.js reelStill：同一張照片做成 30fps 靜態影片，約 0.6 秒）。
     以前故事有照片＝edlOk false＝整支不能用 EDL，每改一次都等 reel_render 做完預覽檔（監視器蓋「產生整支預覽中…」1～12 秒）。
     替身還沒好（stillPrep 背景在做）：畫面先不動、狀態列「準備照片…」，做好就換成 EDL；做不出來＝顯示原始片段（liveFallback；④ 前是整支預覽檔） */
  const stillOk = (m, s) => { const x = M.stills[m.id]; return !!(x && x.file && x.dur >= s.out_s + 0.05); };
  const stillPend = m => { const x = M.stills[m.id]; return !(x && x.err) && !!m.abs; };
  const edlFile = m => m.kind === 'gap' ? (M.black || {}).file : m.kind === 'image' ? (M.stills[m.id] || {}).file : (m.proxy || m.abs);
  /* reelgap：時間軸間隙（片段 gap_s）在 EDL 裡＝一段黑畫面替身（main.js reel_still black，成片比例）＋無聲；旁白／音樂照常跨過去 */
  const GAP_M = { id: '__gap', kind: 'gap', has_audio: false };
  const gapNeed = () => (M.store.story || []).reduce((a, c) => Math.max(a, +c.gap_s || 0), 0);
  const blackOk = () => { const n = gapNeed(); return !(n > 0) || !!(M.black && M.black.file && M.black.dur >= n + 0.05); };
  function blackPrep() {
    const n = gapNeed(); if (!(n > 0) || blackOk() || (M.black && (M.black.err || M.black.busy >= n))) return !blackOk() && !(M.black && M.black.err);
    const cv = window.ReelOverlay && window.ReelOverlay.canvas ? window.ReelOverlay.canvas() : { w: 1080, h: 1920 }, k = Math.min(1, 960 / Math.max(cv.w || 1080, cv.h || 1920));
    M.black = Object.assign({}, M.black || {}, { busy: n });
    Promise.resolve(M.store.call('reel_still', { black: true, need: n, w: Math.round((cv.w || 1080) * k), h: Math.round((cv.h || 1920) * k) })).catch(e => ({ error: String(e && e.message || e) })).then(j => {
      const y = Object.assign({}, M.black); delete y.busy; if (j && j.ok && j.file) { y.file = j.file; y.dur = +j.dur || 0; delete y.err; } else y.err = (j && j.error) || 'black'; M.black = y; stillDone(); });
    return true;
  }
  function stillPrep() {
    const st = M.store.story || []; let n = 0;
    for (const s of st) {
      const m = M.store.media(s.media); if (!m || m.kind !== 'image' || !m.abs || stillOk(m, s)) continue;
      const x = M.stills[m.id] || {}; if (x.err) continue; n++;
      const need = Math.max(...st.filter(c => c.media === m.id).map(c => +c.out_s || 0)); if (x.busy >= need) continue;
      M.stills[m.id] = Object.assign({}, x, { busy: need });
      Promise.resolve(M.store.call('reel_still', { id: m.id, abs: m.abs, need, rot: m.rot || 0, alpha: !!m.alpha })).catch(e => ({ error: String(e && e.message || e) })).then(j => {
        const y = Object.assign({}, M.stills[m.id]); delete y.busy;
        if (j && j.ok && j.file) { y.file = j.file; y.dur = +j.dur || 0; delete y.err; } else y.err = (j && j.error) || LC.t('reel.mon.s.stillPrep.01');
        M.stills[m.id] = y; stillDone();
      });
    }
    if (blackPrep()) n++;   /* reelgap：間隙的黑畫面替身也算在「準備中」 */
    if (n !== M.stillWait) { M.stillWait = n; updStatus(); }
    return n;
  }
  function stillDone() {   /* 替身全部好了（或有的失敗）：照新狀態重整畫面——成片＝換成 EDL（loadStory），片段模式下次按播放就用 EDL */
    if (stillPrep()) return;
    if (M.mode === 'story' && !M.drag && !M.capLive && !M.gzLive && !M.peek) loadStory(false, false); else updStatus();
  }
  function edlOk(pend) { const st = M.store.story || []; return (!M.loop || M.mode === 'story') && st.length > 0 && (blackOk() || (pend && !(M.black && M.black.err))) && st.every(s => { const m = M.store.media(s.media); return m && (m.kind === 'video' ? (m.proxy || m.abs) : m.kind === 'image' && (stillOk(m, s) || (pend && stillPend(m)))) && s.out_s - s.in_s > 0.04; }); }
  function edlSig() { const ma = (M.store.data && M.store.data.main_audio) || {}; return JSON.stringify([edlSegsOf().map(x => [x.s.id, x.file, x.in_s, x.len, x.sp, !!x.s.mute, srcOf(x.s), x.m.cam_offset, x.t, x.cv ? x.s.curve : 0]), ma.file, ma.dur, (ma.spk || []).map(x => [x.id, x.file, x.dur, x.shift]), audItems().map(v => [v.role, v.id, v.f, v.t0, v.a0, v.n]), Object.keys(M.conf || {}).filter(k => M.conf[k].file).sort().join(), pxSig()]); }   /* ④：聲音軌的位置也算（音量、淡入淡出不算：audSync 就地換 lavfi-complex，不 loadfile）；solob：軌道 S／M 不算（EDL 永遠帶所有軌，S／M 在混音圖裡乘 0＝audSync） */
  /* proxy2（2026-11-30 作者：Mac 短片代理全做）：旁路代理——主路停格照播原檔（edlFile 不變），溶接第二路（W 的 <video>、B 的 M2）與拖動代理軌用它。
     整支（m.proxy 主路代理、m.sproxy 背景做的）優先，其次片段代理 m.pseg（{f, a＝片段第 0 秒對應的原檔秒, b}，要整段蓋住 [a, b] 原檔秒才算）。回 {file, off}（off＝片段檔 0 秒的原檔秒） */
  function sidePx(m, a, b) { if (!m || m.kind !== 'video') return null; const w = m.proxy || m.sproxy; if (w) return { file: w, off: 0 }; for (const x of m.pseg || []) if (+x.a <= a + 0.02 && +x.b >= b - 0.02) return { file: x.f, off: +x.a || 0 }; return null; }
  const pxSig = () => (M.store.story || []).map(c => { const m = M.store.media(c.media) || {}; return m.sproxy || (m.pseg || []).map(x => x.f).join('+') || ''; }).join('|');   /* 旁路代理變了（做好／清除）＝EDL 要重建（代理軌、溶接第二路） */
  /* solob：fx86 的 voOnly（只聽得到旁白＝EDL 聲音軌直接排旁白）收掉——EDL 永遠帶所有軌，切 S／M＝換 @ksm 各組音量（ksmSync） */
  const NO_DEC_A = ['apple_apac'];   /* mpv／ffmpeg 解不了的聲音編碼（iPhone 空間音訊 APAC）；EDL 選聲音軌時跳過 */
  /* 入點對齊來源格線（cm1 §3.1）：不在格線上時 mpv 取前一格、輸出（ffmpeg -ss）取後一格，差 1 格。與 core/reel_render.py snap_in 同算法；兩邊起點都取「格線 −1/4 格」（避開浮點邊界；實測 mpv EDL start 在格線前 0.5 格～格線都取第 N 格、+0.25 格就跳 N+1，ffmpeg -ss 取 ≥ 的第一格，只有 −1/4 格兩邊都是第 N 格） */
  const gridFps = m => m && m.kind === 'video' && !m.vfr ? (+m.r_fps || +m.fps || 0) : 0;
  const gridPad = (s, m) => window.ReelOverlay.snapPad(gridFps(m));   /* 唯一實作在 overlay_gl.js snapIn／snapPad（對 core/common.py snap_in／snap_ss） */
  /* ---------- ④（研究_監視器 難題 3-C／路線圖第 4 階段④，2026-11-28 edl）：短片監視器只剩 EDL 一種來源。以前 EDL 畫不出來的（音樂、旁白音量、片段淡入淡出、變速曲線、溶接）
     要換成背景燒好的 reel_preview.mp4（換檔＝loadfile＝停格，bugs_待修 11-17 第 4、5 項），現在全部在 EDL 上即時做，不再做／不再換預覽檔：
     ・變速曲線：EDL 一段＝整個片段（素材秒），播放中照 TLSHARED.SPEEDCURVE.pieces（＝core/reel_text.curve_pieces，輸出 setpts／atempo 同一份）逐小段改 mpv speed（cvRate）；
       不切成 32 個 EDL 小段——mpv 每個 EDL 段界都要 seek，小段會卡。
     ・溶接：有網頁合成器時疊第二路（edl2 ①，見下面 xfOn／xfItems：EDL 在重疊後第一格切、後一段以 k/n 疊上）；做不了第二路＝重疊的 ov 秒在中點硬切（前段播到 t+d−ov/2、後段從 t+ov/2 開始）。兩種都是故事秒＝EDL 秒。
     ・聲音：EDL 自己的聲音軌（原音／主混音）＋旁白／音樂／音效每道一條 !new_stream（solob：軌道 S／M 聽不到的也照放，聽不聽由後面 af @ksm 的各組音量決定），lavfi-complex 照 core/reel_audio.build 混（audGraph）：
       片段 gain＋淡入淡出（成片秒區間＝reel_audio.seg_bounds）、旁白 gain（頭尾 20 ms）、音樂／音效 gain＋淡入淡出（曲線＝afade）、人聲閃避（同一組 sidechaincompress）。
       響度標準化不做（輸出量測兩次才定增益；監視器＝標準化前的音量）。變速／曲線段上旁白／音樂那幾條由對時檔放（edl2 ②，confPlan；對時檔還沒好＝那幾段先靜音）。
       只有一條聲音軌時不開 lavfi-complex：淡入淡出的包絡放 af 鏈（edl2 ③，setAf）。 */
  const SCV = () => window.TLSHARED.SPEEDCURVE;
  const fxc = (x, id) => { if (M.fxBypass) return ''; const lv = M.eqLive && M.eqLive.id === id && x, f = window.TLSHARED.AUDFX.chain(lv ? Object.assign({}, x, { eq: null }) : x);
    if (!lv) return f; const g = f.replace(LIM_RE, ''); if (g !== f) M.eqLive.lim = f.match(LIM_RE)[0]; return g; };   /* eqlive（fabrev B4）：拖動中這一軌的限幅器從鏈尾拿掉、改接在 @keq 後面（eqLiveAf）＝跟放開後「EQ 在限幅之前」同順序、同響度 */
  const LIM_RE = /,alimiter=[^,]*$/;   /* aud1：人聲優化的濾鏡串；A/B 按住＝M.fxBypass＝全部當沒開（只動監視器，不寫檔）。aud2：EQ 抽屜拖動中（M.eqLive）這一軌的 EQ 改走 af @keq（eqLiveAf），圖裡先拿掉 */
  /* edl2 ①：溶接。mpv 一條 EDL 只有一路畫面 → 有網頁合成器（Mac under／Windows 路 A、沒彈出）時由它疊第二路：EDL 在重疊的「終點」才切（前一段播完整段重疊），
     後一段用 <video> 以 k/n 疊上去（xfItems＋overlay_gl xfAlpha）；聲音＝後一段在重疊那段的原音多放一道，兩道各乘 1−p／p（＝輸出 acrossfade tri）。
     做不了第二路的（Windows 原生子視窗、彈出視窗、沒 WebGL2），或兩段任一段是卡片／縮小／旋轉／變速（第二路只會照「填滿構圖＋動態」畫；調色、磨皮不套）＝照舊在中點硬切。 */
  const xfSimple = s => { const c = (s && s.crop) || {}; return !!(s && !cardOn(s) && !cropSmall(c) && !(+c.rot) && (s.speed || 1) === 1 && !(s.curve && s.curve.pts) && ovSrc({ media: s.media, in_s: s.in_s, out_s: s.out_s })); };
  const xfW = (L, i) => ovCan() && M.ovC !== null && xfSimple(L[i].c) && xfSimple(L[i - 1].c);
  /* xf2s2（方案 B）：MonVsync 開著且 M2 好了（M.xf2）＝溶接由主機混色（M2 解後一段、同一套繪圖器：調色／磨皮／HDR／卡片／縮小／旋轉／變速／曲線都套、彈出也有）；
     無代理的 4K 原檔（任一段）退回 W（S0：M2 解原檔 +217～267 MB）。不然照舊 W／中點硬切。 */
  /* proxy2：有旁路代理（整支或蓋住這段的片段）＝M2 解代理（xfPlan 換檔），不算大 */
  const xfBig = (m, s) => !!m && m.kind === 'video' && edlFile(m) === m.abs && !(s && sidePx(m, s.in_s, s.out_s)) && (+m.disp_w || 0) * (+m.disp_h || 0) > 2560 * 1440;
  const xfBOk = (L, i) => !!M.xf2 && !xfBig(M.store.media(L[i].c.media), L[i].c) && !xfBig(M.store.media(L[i - 1].c.media), L[i - 1].c);
  const xfMode = (L, i) => !(i > 0 && (L[i].ov || 0) > 0) ? '' : xfBOk(L, i) ? 'B' : xfW(L, i) ? 'W' : '';
  const xfOn = (L, i) => !!xfMode(L, i);
  /* xfmac（2026-11-30 作者：Mac 上選溶接直接跳過去）：B、W 都做不了＝在重疊中點硬切的溶接，為什麼（監視器角落標示 xfNote＋狀態列說明；測試讀 _xfWhy）。
     ''＝不是溶接，或有第二路；pop＝不是 under／監視器彈出；gl＝合成器開不了；其餘＝'A:原因'（前段）／'B:原因'（後段），原因＝card｜small｜rot（片段旋轉）｜speed｜curve｜
     srcRot（原檔有旋轉中繼資料、沒代理檔＝<video> 不用）｜src（網頁播不了的格式、沒代理檔）。B 沒開（MonVsync 預設關）不算原因：它是「另一條路」，不是這個溶接的毛病 */
  const xfClipWhy = s => { const c = (s && s.crop) || {}, m = s && M.store.media(s.media); return !s ? 'src' : cardOn(s) ? 'card' : cropSmall(c) ? 'small' : +c.rot ? 'rot' : (s.speed || 1) !== 1 ? 'speed' : s.curve && s.curve.pts ? 'curve' : ovSrc({ media: s.media, in_s: s.in_s, out_s: s.out_s }) ? '' : m && +m.rot ? 'srcRot' : 'src'; };
  const xfWhy = (L, i) => { if (!xfE(L, i) || xfMode(L, i)) return ''; if (!ovCan()) return 'pop'; if (M.ovC === null) return 'gl'; const a = xfClipWhy(L[i - 1].c), b = xfClipWhy(L[i].c); return [a && 'A:' + a, b && 'B:' + b].filter(Boolean).join(',') || '?'; };
  const xfN = o => { const fp = fps(), O = window.ReelOverlay, f0 = O.pyRound(o.t * fp); return [f0, Math.max(1, O.pyRound((o.t + o.ov) * fp) - f0)]; };   /* 重疊的第一格、格數（成片格線；xfItems 與切點用同一組） */
  const xfT = (L, i) => { const o = L[i]; if (!i || !(o.ov > 0)) return o.t; if (!xfOn(L, i)) return o.t + o.ov / 2; const q = xfN(o); return (q[0] + q[1]) / fps(); };   /* EDL 在哪個成片秒切到這一段：有第二路＝重疊後第一格（對齊格線）；沒有＝重疊中點 */
  function xfItems(t, playing) {   /* 這一格要疊的溶接第二路（給合成器的臨時項目，畫在 V2 之下）；構圖＝後一段現在的構圖（關鍵影格＋動態） */
    if (!inEdl()) return []; const L = LO(), fp = fps(), out = [], O = window.ReelOverlay;
    L.forEach((o, i) => { if (xfMode(L, i) !== 'W') return; const s = o.c, q = xfN(o), f0 = q[0], n = q[1], tail = playing ? 3 : 0; if (t < o.t - 2.2 || t > o.t + o.ov + 1.2) return;
      const c = Object.assign({ cx: 0.5, cy: 0.5, zoom: 1 }, window.TLSHARED.KF.cropAt(s, clamp(t - o.t, 0, o.d)) || {}), k = kbOf(s);
      if (k && k.mode !== 'none') { const v = kbVals(k, clamp((t - o.t) / Math.max(0.001, o.d), 0, 1)), m = M.store.media(s.media) || {}, r = cropRect(m.disp_w, m.disp_h, c); c.zoom = (+c.zoom || 1) * Math.pow(2, v[0]); c.cx = r.x + r.w / 2 - v[1] * r.w; c.cy = r.y + r.h / 2 - v[2] * r.h; }   /* xfcrop：動態的平移是「裁切後畫面」的比例（同 zpSend／segZP 乘框寬高）＋以夾過的框中心為準（同 cropZP）；以前直接減在來源比例上，動態 right 0.11＋zoom 1.25 偏約 60px */
      out.push({ id: 'xf:' + s.id, track: 'xf', media: s.media, start_s: f0 / fp, dur: (n + tail) / fp, in_s: s.in_s, speed: 1, tf: { anchor: 'c', x: 0.5, y: 0.5, w: 1, rot: 0, opacity: 1 }, crop: { cx: c.cx, cy: c.cy, zoom: c.zoom, aspect: 'out' }, xf: { n, tail } }); });
    return out;
  }
  /* xf2s1：「早切」變體（溶接第二路 M2 載的那條）：每個溶接（i>0、ov>0）在重疊第一格（成片格線 f0）就切到後一段，後一段從對齊後的入點 snapIn(in_s) 起播；
     同一個成片秒 t：主路畫前一段 A、M2 畫後一段 B 的第 k 格＝xfade 的兩個輸入（設計 xf2design 2-1）。不受 xfSimple／ovCan 限制（卡片／縮小／旋轉／變速都放行）。 */
  const xfE = (L, i) => i > 0 && (L[i].ov || 0) > 0;
  const xfTE = (L, i) => xfE(L, i) ? xfN(L[i])[0] / fps() : L[i].t;
  function edlSegsOf(early) {   /* 每個片段在 EDL 上的那一塊：{s, m, file, in_s, len（素材秒）, t, d（成片秒）, sp, cv}；early＝早切變體 */
    const L = LO(), out = [], T = early ? xfTE : xfT;
    L.forEach((o, i) => {
      const s = o.c, m = M.store.media(s.media) || {}, nx = L[i + 1], sp = s.speed || 1;
      if (o.g > 0) out.push({ s: { id: '__gap_' + s.id, media: '__gap', in_s: 0, out_s: o.g, speed: 1, gap: 1 }, m: GAP_M, file: edlFile(GAP_M), in_s: 0, len: o.g, t: o.t - o.g, d: o.g, sp: 1, cv: null });   /* reelgap：這段前面的空白（第一段＝開頭留空，EDL 從時間軸 0 起） */
      const r0 = T(L, i), r1 = nx ? (nx.g > 0 ? o.t + o.d : T(L, i + 1)) : o.t + o.d, xf = i > 0 && xfOn(L, i);   /* 溶接：中點硬切，或（有第二路）重疊後第一格 */
      const cu = s.curve && s.curve.pts && m.kind === 'video' ? SCV().clean(s.curve) : null, cv = cu ? { c: cu, a: s.in_s, b: s.out_s, t0: o.t, P: SCV().pieces(cu, s.in_s, s.out_s) } : null;
      let a = cv ? cvSrc(cv, r0 - o.t) : s.in_s + (r0 - o.t) * sp, b = cv ? cvSrc(cv, r1 - o.t) : s.in_s + (r1 - o.t) * sp;
      if (early) { if (xfE(L, i)) a = window.ReelOverlay.snapIn(s.in_s, gridFps(m)); }   /* 早切：B 的第 0 格＝對齊後的入點（第 k 格＝起播後第 k 格，跟主路切過去接第 n 格同一條格線） */
      else if (xf) a = window.ReelOverlay.snapIn(s.in_s, gridFps(m)) + xfN(o)[1] / fps();   /* 第二路的第 k 格＝這段入點（對齊來源格線）起第 k 格；切過去要接第 n 格（s.in_s＋重疊秒 再取整可能差一格，實測輸出對拍會早一格） */
      b = Math.min(b, s.out_s); a = Math.max(s.in_s, Math.min(a, b));
      out.push({ s, m, file: edlFile(m), in_s: a, len: b - a, t: r0, d: r1 - r0, sp, cv });
    });
    return out;
  }
  const edlVSeg = x => { const gi = window.ReelOverlay.snapIn(x.in_s, gridFps(x.m)), pad = gridPad(x.s, x.m), L = x.m && x.m.anim ? +x.m.dur || 0 : 0;
    if (!(L > 0) || gi + x.len <= L + 1e-4) return edlEsc(x.file) + ',start=' + Math.max(0, gi - pad - (+x.off || 0)).toFixed(4) + ',length=' + x.len.toFixed(4);   /* EDL 影像一段（主路 edlBuild 與 M2 同一個式子）；proxy2：x.off＝片段代理檔 0 秒的原檔秒 */
    const out = []; let p = gi % L, n = x.len; if (L - p < 1e-6) p = 0;   /* alphafix Y2：動圖放 V1 比一輪長＝循環（一輪一段接起來；＝core/reel_render.loop_in 入點 mod 一輪） */
    while (n > 1e-4) { const k = Math.min(n, L - p); out.push(edlEsc(x.file) + ',start=' + Math.max(0, p - pad).toFixed(4) + ',length=' + k.toFixed(4)); n -= k; p = 0; }
    return out.join(';'); };
  function edlSegsA(X) { let a = 0; return X.map(x => { const g = { id: x.s.id, a, len: x.len, in_s: x.in_s, sp: x.sp, t: x.t, d: x.d, file: x.file, orig: x.file === x.m.abs && x.m.kind === 'video', cv: x.cv }; a += x.len; return g; }); }
  /* xf2s1：M2（溶接第二路）的 EDL＋段表。M2 只要影像（沒聲音、系統時鐘）。plan＝每個溶接一列：
     {i, id（後段 B）, prev（前段 A）, f0, n（重疊第一格、格數；成片格線）, t0／t1（成片秒）, w（現在的 W 網頁第二路接得了＝xfOn）, cut（主路在哪個成片秒切到 B）,
      a（M2 EDL 上 B 的起點）, sp, cv（變速／曲線：M2 照 segRate 換 speed）, fr［k］＝[k/n, 主路這格的 EDL 秒, M2 這格的 EDL 秒]（主機拿「主路上屏那格的 pts」查 α，S0 坑 1）, sh（B 的 shader 參數，shFn 給才算）}。
     主路行為不受影響（只讀）。 */
  function xfPlan(shFn) {
    const L = LO(), XE = edlSegsOf(true).map(x => { const p = x.m && x.m.kind === 'video' && x.file === x.m.abs ? sidePx(x.m, x.s.in_s, x.s.out_s) : null; return p ? Object.assign({}, x, { file: p.file, off: p.off }) : x; });   /* proxy2：M2 有旁路代理就解代理（4K 原檔不進 M2） */
    const GE = edlSegsA(XE), GM = edlSegsA(edlSegsOf()), fp = fps(), plan = [];
    const byId = (G, id) => G.find(g => g.id === id);   /* reelgap：段表裡有間隙段，不能用索引對 */
    L.forEach((o, i) => { if (!xfE(L, i)) return; const q = xfN(o), gB = byId(GE, o.c.id), gA = byId(GM, L[i - 1].c.id), gM = byId(GM, o.c.id), xe = XE.find(x => x.s.id === o.c.id), fr = [];
      for (let k = 0; k < q[1]; k++) { const ts = (q[0] + k) / fp, gm = ts < xfT(L, i) - 1e-9 ? gA : gM; fr.push([k / q[1], +edlAtStory(gm, ts).toFixed(6), +edlAtStory(gB, ts).toFixed(6)]); }
      plan.push({ i, id: o.c.id, prev: L[i - 1].c.id, f0: q[0], n: q[1], t0: q[0] / fp, t1: (q[0] + q[1]) / fp, w: xfOn(L, i), mode: xfMode(L, i), cut: xfT(L, i), a: gB.a, sp: gB.sp, cv: !!gB.cv, fr, sh: shFn ? shFn(o.c, xe) : undefined }); });
    return { file: 'edl://' + XE.map(edlVSeg).join(';'), segs: GE, plan };
  }
  function cvOut(cv, x) { for (const [s0, s1, t0, t1] of cv.P) if (x <= s1 || s1 >= cv.b - 1e-9) return s1 > s0 ? t0 + (Math.min(Math.max(x, s0), s1) - s0) / (s1 - s0) * (t1 - t0) : t0; return 0; }   /* 素材秒 → 片段內成片秒（＝SPEEDCURVE.src2out，用快取的 pieces） */
  function cvSrc(cv, t) { for (const [s0, s1, t0, t1] of cv.P) if (t <= t1) return t1 > t0 ? s0 + (Math.max(t, t0) - t0) / (t1 - t0) * (s1 - s0) : s0; return cv.b; }
  function cvRate(cv, x) { for (const [s0, s1, t0, t1] of cv.P) if (x < s1 - 1e-9) return t1 > t0 ? (s1 - s0) / (t1 - t0) : 1; const p = cv.P[cv.P.length - 1]; return p && p[3] > p[2] ? (p[1] - p[0]) / (p[3] - p[2]) : 1; }
  const segRate = (g, src) => g.cv ? cvRate(g.cv, src) : g.sp;
  const edlStoryAt = (g, v) => g.cv ? clamp(g.cv.t0 + cvOut(g.cv, g.in_s + clamp(v - g.a, 0, g.len)), g.t, g.t + g.d) : g.t + clamp((v - g.a) / g.sp, 0, g.d);   /* EDL 秒 → 成片秒 */
  const edlAtStory = (g, x) => g.a + clamp((g.cv ? cvSrc(g.cv, x - g.cv.t0) - g.in_s : (x - g.t) * g.sp), 0, Math.max(0, g.len - 0.001));
  function musFades(m) { const au = (M.store.settings && M.store.settings() || {}).audio || {}; return [Math.max(0, m.fade_in != null ? +m.fade_in || 0 : au.music_fade_in != null ? +au.music_fade_in || 0 : 0.3), Math.max(0, m.fade_out != null ? +m.fade_out || 0 : 0.5)]; }   /* ＝reel_audio.music_fades（timeline.js musFade） */
  function audItems() {   /* 要混的旁白／音樂／音效（成片秒；取捨同 reel_audio.build：靜音、超出片尾、沒聲音的不放）。solob：軌道 S／M 聽不到的也放（EDL 永遠帶所有軌），由 @ksm 調音量（ksmSync） */
    const D = M.store.data || {}, tot = storyTotal(), F = fps(), out = [], cl = (v, a, b) => Math.min(b, Math.max(a, +v || 0));
    for (const v of D.voice || []) {
      if (!v || v.mute || !v.file) continue; const a0 = Math.max(0, +v.in_s || 0), vd = +v.dur || 0; let a1 = v.out_s != null ? +v.out_s : vd; if (vd && a1 > vd) a1 = vd; if (!(a1 > a0)) a1 = vd;
      const t0 = Math.max(0, +v.start_s || 0), n = Math.min(tot - t0, a1 - a0); if (t0 >= tot - 1 / F || !(n > 0.02)) continue; const e = Math.min(0.02, n / 4);
      out.push({ role: 'vo', id: v.id, f: v.file, fd: vd, t0, a0, n, g: cl(v.gain_db, -60, 24), fi: e, fo: e, fx: fxc(v.audio_fx, v.id) });
    }
    for (const m of D.music || []) {
      if (!m || m.mute || !m.file || m.error) continue; const t0 = Math.max(0, +m.start_s || 0), a0 = Math.max(0, +m.in_s || 0); if (t0 >= tot - 1 / F) continue;
      let n = tot - t0; if (+m.dur) n = Math.min(n, Math.max(0, +m.dur - a0)); if (!(n > 0.02)) continue; const fd = musFades(m);
      out.push({ role: m.kind === 'sfx' ? 'sfx' : 'mus', id: m.id, f: m.file, fd: +m.dur || 0, t0, a0, n, g: cl(m.gain_db, -60, 24), fi: Math.min(fd[0], n), fo: Math.min(fd[1], n), ci: m.fade_in_curve, co: m.fade_out_curve });
    }
    for (const o of ovAud()) {   /* ovaud：打開聲音的疊加片段＝人聲那組、參與閃避；變速的（輸出用 atempo）EDL 放不了＝略過 */
      if (!o.file || Math.abs((o.speed || 1) - 1) > 1e-6) continue; const n = Math.min(+o.dur || 0, tot - o.start_s); if (!(n > 0.02)) continue; const e = x => Math.min(n / 2, Math.max(0.02, +x || 0));
      out.push({ role: 'ov', id: o.id, f: o.file, fd: +o.fdur || 0, t0: o.start_s, a0: +o.in_s || 0, n, g: cl(o.gain_db, -60, 24), fi: e(o.fade_in), fo: e(o.fade_out) }); }
    return out;
  }
  /* 混音的 EDL 聲音軌裡不能換格式：mpv lavfi-complex 的輸入一換取樣率／聲道就整個 graph 重建，多路 amix 每換一次多出約 48 ms（實測 mpv 0.41，tests/test_edl_only.py；
     同格式的段界是逐樣本準的）→ 每道只放「同一個檔」的項目（同檔不重疊的排一道），空白也用這個檔補（audGraph 的音量式在項目外是 0，聽不到）。 */
  /* Fable 難題 5（ovaud）：打開聲音的疊加片段（D4 預設靜音）＝reel_layers.ov_audio 同一份清單（輸出 reel_audio.build(ov=…) 用的）；④ 起監視器一律走 EDL 的聲音軌（audItems role 'ov'）。<video> 一律 muted。 */
  function ovAud() { const RO = window.ReelOverlay, d = M.store.layers ? M.store.layers() : null; return RO && RO.ovAudio && d && (d.items || []).length ? RO.ovAudio(d, M.store.story || [], fps(), o => M.store.media(o.media)) : []; }
  function audLanes() {
    const I = audItems(), out = [];
    for (const role of ['vo', 'ov', 'mus', 'sfx']) for (const f of [...new Set(I.filter(x => x.role === role).map(x => x.f))]) { const ls = [], end = [];
      for (const it of I.filter(x => x.role === role && x.f === f).sort((x, y) => x.t0 - y.t0 || String(x.id).localeCompare(String(y.id)))) { let k = end.findIndex(e => e <= it.t0 + 1e-6); if (k < 0) { k = ls.length; ls.push({ role, ids: [], items: [], ref: { f, dur: it.fd } }); end.push(0); } ls[k].items.push(it); ls[k].ids.push(it.id); end[k] = it.t0 + it.n; }
      out.push(...ls); }
    return out;
  }
  function fillTo(out, n, ref) {   /* 補 n 秒空白：ref＝同一條軌的內容檔（{f, dur}；音量式把它乘成 0）；沒有＝1 kHz 靜音（不進混音的單一聲音軌才用） */
    const ok = ref && ref.f && ref.dur > 0.15, p0 = ok && ref.dur > 1.5 ? 0.5 : 0, step = ok ? ref.dur - p0 - 0.05 : 1, f = ok ? ref.f : silence();   /* 夠長的從 0.5 秒起：AAC 從 0 開始的段會少掉 priming 那 1024 樣本（實測短 21 ms；ovaud 量到起點 <0.1 秒整段晚 21～33 ms） */
    while (n > 1e-3) { const x = Math.min(step, n); out.push(edlEsc(f) + ',start=' + p0.toFixed(4) + ',length=' + x.toFixed(4)); n -= x; }
  }
  function laneTrack(segs, items, total, ref) {   /* 成片秒 → EDL 秒的一條聲音軌（只放等速段；變速／曲線段＝靜音）；沒有任何一塊＝'' */
    const P = [], out = [];
    for (const g of segs) { if (g.sp !== 1 || g.cv) continue; for (const v of items) { const s0 = Math.max(g.t, v.t0), s1 = Math.min(g.t + g.d, v.t0 + v.n); if (s1 - s0 > 1e-3) P.push({ at: g.a + s0 - g.t, f: v.f, p: v.a0 + s0 - v.t0, n: s1 - s0 }); } }
    if (!P.length) return '';
    const sil = n => fillTo(out, n, ref);
    P.sort((x, y) => x.at - y.at); let t = 0;
    for (const q of P) { const skip = Math.max(0, t - q.at), n = Math.min(q.n - skip, total - q.at - skip); if (n <= 1e-3) continue; sil(q.at + skip - t); out.push(edlEsc(q.f) + ',start=' + (q.p + skip).toFixed(4) + ',length=' + n.toFixed(4)); t = q.at + skip + n; }
    sil(total - t); return out.join(';');
  }
  const f5 = v => (+v).toFixed(5);
  const MICRO = 0.008, MICRO_N = 48, isDis = s => !!(s && s.trans_in && s.trans_in.type === 'dissolve');   /* audcut1：＝reel_audio.MICRO_S／is_dissolve */
  const AFC = { log: 'clip(1+0.2*log(max(X,1e-9))/log(10),0,1)', exp: 'exp(-11.512925464970227*(1-X))', hsin: '(1-cos(X*PI))/2', qsin: 'sin(X*PI/2)' };   /* ffmpeg afade 的曲線（timeline.js fadeK 同一組）；tri（預設）＝X */
  const afc = (cv, x) => '(' + (AFC[cv] || 'X').split('X').join(x) + ')';
  function envOf(items, force) {   /* 項目 [{s0, s1, g(dB), fi, fo, ci, co}]（成片秒）→ ffmpeg 式（u＝ld(0)；項目外＝0）；全部 0 dB 沒淡入淡出又不 force＝null */
    let need = !!force; const T = [];
    for (const x of items) { if (!(x.s1 - x.s0 > 1e-4)) continue; if (x.fi > 0.025 || x.fo > 0.025) need = true;   /* 只有音量（沒淡入淡出、只有一條聲音軌）＝不開 lavfi-complex：主音量照片段音量乘就一樣準；開了 graph 每次 seek 都要重建（kf56 實測拖動延遲 41→150～220 ms） */
      let e = 'gte(ld(0),' + f5(x.s0) + ')*lt(ld(0),' + f5(x.s1) + ')'; if (Math.abs(x.g) > 1e-4) e += '*' + Math.pow(10, x.g / 20).toFixed(6);
      if (x.fi > 1e-4) e += '*if(lt(ld(0)-' + f5(x.s0) + ',' + f5(x.fi) + '),' + afc(x.ci, '(ld(0)-' + f5(x.s0) + ')/' + f5(x.fi)) + ',1)';
      if (x.fo > 1e-4) e += '*if(lt(' + f5(x.s1) + '-ld(0),' + f5(x.fo) + '),' + afc(x.co, '(' + f5(x.s1) + '-ld(0))/' + f5(x.fo)) + ',1)';
      T.push(e); }
    return need ? (T.join('+') || '0') : null;
  }
  function microEnv(X) {   /* audcut1：原音那道各段頭尾的微淡化包絡（成片秒；等功率 qsin；沒有微淡化＝null） */
    return X.some(x => x.mi > 0 || x.mo > 0) ? envOf(X.map(x => ({ s0: x.s0, s1: x.s1, g: 0, fi: x.mi, fo: x.mo, ci: 'qsin', co: 'qsin' })), true) : null;
  }
  function uExpr(segs) {   /* volume 的 t（＝EDL 秒；實測 mpv lavfi-complex 的時間戳就是 EDL 時間軸，start／seek 後也是）→ 成片秒 */
    const lin = g => { if (!g.cv) return f5(g.t) + '+(t-' + f5(g.a) + ')/' + g.sp; const S = '(' + f5(g.in_s) + '+t-' + f5(g.a) + ')', P = g.cv.P.filter(p => p[1] > g.in_s - 1e-6 && p[0] < g.in_s + g.len + 1e-6); let e = '';
      for (let k = P.length - 1; k >= 0; k--) { const [s0, s1, t0, t1] = P[k], y = f5(g.cv.t0 + t0) + '+(' + S + '-' + f5(s0) + ')*' + ((t1 - t0) / Math.max(1e-9, s1 - s0)).toFixed(8); e = e ? 'if(lt(' + S + ',' + f5(s1) + '),' + y + ',' + e + ')' : y; } return e || f5(g.t); };
    let e = ''; for (let i = segs.length - 1; i >= 0; i--) e = e ? 'if(lt(t,' + f5(segs[i + 1].a) + '),' + lin(segs[i]) + ',' + e + ')' : lin(segs[i]); return e || '0';
  }
  /* solob（做法丙，2026-12-02 t6／作者：根本解，不做暫時的乙）：混音圖只算「每一軌的聲音」、不管聽不聽——六組（KS：原始聲音／主混音／旁白／疊加片段／音樂／音效）各佔一對聲道（12 聲道），
     後面的 af @ksm 每組一顆 volume@k<j>，再混回立體聲＋閃避；S／M 只改那幾顆音量（換 @ksm 字串；混音圖不重建、不 loadfile、位置不動；評估_多軌混音 §2.1）。
     原始聲音和主混音共用原音那道：那道照段分成兩支（各乘「屬於這一軌的段」的區間式，跟 S／M 無關），分別進兩組。
     單條聲音軌（沒有混音圖）＝ @ksm 一顆 volume@ks，音量式＝這條裡聽得到的段；改 S／M 一樣只換 @ksm。
     拖 EQ「單獨聽這一軌」（M.eqLive）中＝各組全開（EQ 單獨聽蓋過 Solo／Mute；放開回到 S／M 的狀態）。 */
  const trkOf = s => { const ma = M.store.data && M.store.data.main_audio, m = (s && M.store.media(s.media)) || {}; return s && srcOf(s) === 'main' && ma && ma.file && m.cam_offset != null ? 'main' : 'orig'; };   /* 這段的聲音屬於哪一軌（＝edlBuild 的 main 判斷） */
  const audJoin = (p, s) => {   /* H2：前一段 p 接 s 的主混音是同一段接著放（交棒過來的機位切換）＝不加微淡化（＝reel_audio.aud_join，改一邊要改另一邊） */
    if (!p || !s || trkOf(p) !== 'main' || trkOf(s) !== 'main' || p.mute || s.mute || p.curve || s.curve) return false;
    if (Math.abs((+p.speed || 1) - 1) > 1e-9 || Math.abs((+s.speed || 1) - 1) > 1e-9 || (s.trans_in && s.trans_in.type && s.trans_in.type !== 'cut')) return false;
    if ((+p.fade_out || 0) > 0 || (+s.fade_in || 0) > 0 || Math.abs((+p.gain_db || 0) - (+s.gain_db || 0)) > 1e-6 || fxc(p.audio_fx, p.id) !== fxc(s.audio_fx, s.id)) return false;
    const mp = M.store.media(p.media) || {}, ms = M.store.media(s.media) || {};
    return Math.abs((+p.out_s - Number(mp.cam_offset)) - (+s.in_s - Number(ms.cam_offset))) <= 0.001;
  };
  const KS = ['orig', 'main', 'vo', 'ov', 'mus', 'sfx'];
  const CH7 = ['FL', 'FR', 'FC', 'LFE', 'BL', 'BR', 'SL', 'SR', 'TFL', 'TFR', 'TBL', 'TBR'];   /* 7.1.4 的聲道名（MonVsync 內嵌的 libmpv 不吃 pan 的 c0= 寫法，用名字兩邊都行） */
  const CHX = ['DL', 'DR', 'WL', 'WR', 'SDL', 'SDR', 'LFE2', 'TSL', 'TSR', 'BFC', 'BFL', 'BFR'];   /* H2c：講話者分軌每人一個單聲道，接在 12 聲道後面。要選標準順序排在 TBR 後面的聲道名（FLC／BC 這種會被 pan 照標準順序插到中間＝讀錯聲道，ffmpeg 9 實測） */
  const spkOf = EX => ((EX && EX.lanes) || []).filter(l => l.role === 'spk').map(l => 'spk:' + l.sid);
  const ksOf = EX => KS.concat(spkOf(EX));   /* 這張圖的組：六組＋每位講話者一組 */
  const ksLay = EX => { const n = spkOf(EX).length; return n ? CH7.concat(CHX.slice(0, n)).join('+') : '7.1.4'; };   /* 沒有分軌＝跟以前一字不差 */
  const spkCal = k => { const ma = M.store.data && M.store.data.main_audio, x = ((ma && ma.spk) || []).find(q => 'spk:' + q.id === k); return (x && x.cal) || {}; };   /* 母專案講話者的聲音校正（±dB／反相／延遲） */
  const ksVol = EX => ['orig', 'main', 'vo', 'ov', 'music', 'music'].map(k => (M.eqLive || trackHeard(k)) ? 1 : 0).concat(spkOf(EX).map(k => { if (!(M.eqLive || trackHeard(k))) return 0; const T = M.store.tracks ? M.store.tracks() : {}, g = (+((T && T[k]) || {}).gain_db || 0) + (+spkCal(k).trim || 0); return +Math.pow(10, g / 20).toFixed(6); }));
  const spkOn = EX => spkOf(EX).some(trackHeard);   /* S2：有任何分軌聽得到＝主混音段改放分軌（取代，不疊加；＝reel_audio.spk_mix） */
  const spkSeg = (s, EX) => trkOf(s) === 'main' && !s.mute && (s.speed || 1) === 1 && !(s.curve && s.curve.pts) && !!(EX.aud && EX.aud[s.id]);   /* 分軌跟得上的段（主混音、等速） */
  function laneParts(ln, EX) {   /* 原音那道（orig／origc／xfa）→ {orig: 區間式, main: 區間式}；整道只屬於一軌＝{那一軌: null} */
    const S = M.store.story || [], tk = id => trkOf(S.find(c => c.id === id));
    const iv = ln.role === 'xfa' ? (ln.xf || []).map(x => [x.s0, x.s1, tk(x.id)]) : (EX.segs || []).map(g => [g.t, g.t + g.d, tk(g.id)]);
    if (!iv.some(q => q[2] === 'main')) return { orig: null }; if (!iv.some(q => q[2] === 'orig')) return { main: null };
    const ex = k => '(' + iv.filter(q => q[2] === k).map(q => 'gte(ld(0),' + f5(q[0]) + ')*lt(ld(0),' + f5(q[1]) + ')').join('+') + ')';
    return { orig: ex('orig'), main: ex('main') };
  }
  function spkReplace(ln, EX, P) {   /* S2：分軌開著＝原音那道的主混音部分在分軌跟得上的段（成片秒）歸零；沒開＝P 原樣（字串跟以前一字不差） */
    if (!('main' in P) || !spkOn(EX)) return P;
    const L = LO(), iv = L.map((o, i) => [o, i]).filter(([o]) => spkSeg(o.c, EX)).map(([o, i]) => [o.t, L[i + 1] ? L[i + 1].t : o.t + o.d]); if (!iv.length) return P;
    const cut = '(1-(' + iv.map(q => 'gte(ld(0),' + f5(q[0]) + ')*lt(ld(0),' + f5(q[1]) + ')').join('+') + '))';
    return Object.assign({}, P, { main: P.main == null ? cut : '(' + P.main + ')*' + cut });
  }
  function ksAf(EX) {   /* @ksm 的濾鏡（%Vj%／%E% 換成目前音量）；只跟道數與閃避設定有關 */
    if (EX.lanes.length < 2) return "lavfi=[asetnsamples=n=" + ENV_N + ":p=0,volume@ks=eval=frame:volume='%E%']";
    const st = (M.store.settings && M.store.settings() || {}).audio || {}, red = Math.abs(Math.min(0, Math.max(-30, st.duck_db != null ? +st.duck_db : -10))), mx = (A, o) => A.join('') + 'amix=inputs=' + A.length + ':normalize=0:dropout_transition=0' + o;
    const KX = ksOf(EX), R = KX.map((k, j) => '[r' + j + ']'), cha = j => j < 6 ? [CH7[2 * j], CH7[2 * j + 1]] : [CHX[j - 6], CHX[j - 6]], head = 'aformat=channel_layouts=' + ksLay(EX) + ',asplit=' + KX.length + KX.map((k, j) => '[q' + j + ']').join('') + ';' + KX.map((k, j) => '[q' + j + ']pan=stereo|FL=' + cha(j)[0] + '|FR=' + cha(j)[1] + ',volume@k' + j + '=volume=%V' + j + '%' + R[j]).join(';');
    const VR = R.slice(0, 4).concat(R.slice(6));   /* 人聲那幾組（原音、主混音、旁白、疊加＋各講話者）：一起壓音樂 */   /* aformat：混音圖掛上前 mpv 先放原音那道（立體聲）＝補成 12 聲道、進原始聲音那組 */
    if (st.duck === false || red <= 0.05) return 'lavfi=[' + head + ';' + mx(R, '') + ']';
    const thr = Math.max(0.000976563, Math.min(1, Math.pow(10, -(red / (1 - 1 / 20)) / 20)));   /* ＝reel_audio.build 的閃避（DUCK_RATIO 20）：人聲那幾組（聽得到的）壓音樂 */
    return 'lavfi=[' + head + ';' + mx(VR, ',asplit=2[vo][vsc]') + ';[vsc]volume=30dB,asoftclip=type=hard[sc];' + R[4] + '[sc]sidechaincompress=threshold=' + thr.toFixed(6) + ':ratio=20:attack=30:release=400:knee=1:makeup=1:level_sc=1[md];' + mx(['[vo]', '[md]', R[5]], '') + ']';
  }
  function ksOne(EX) {   /* 單條聲音軌的音量式 */
    const P = laneParts(EX.lanes[0], EX), V = ksVol(), on = Object.keys(P).filter(k => V[KS.indexOf(k)]);
    return on.length === Object.keys(P).length ? '1' : !on.length ? '0' : '0*st(0,' + uExpr(EX.segs) + ')+' + P[on[0]];
  }
  function ksmOff() { if (M.ksmF) mpv('af', 'remove', '@ksm'); M.ksmF = ''; M.ksmV = null; M.ksmE = ''; }
  function ksmSync(X) {   /* 讓 @ksm 跟上目前的 S／M；X＝要載入的 EDL（loadfile 前先換好）。
       不用 af-command：mpv 每次 seek 都照 af 字串重建濾鏡圖，af-command 改的值會回到字串裡的（實測）→ 直接換 @ksm 的字串（同標籤原地換；實測位置不動、輸出波形不斷、seek 後照樣對） */
    if (!X && !((inEdl() || M.edlPend) && M.edl && M.edl.lanes)) { ksmOff(); return false; }   /* edlPend＝EDL 載入中（M.edl 已是新的）：照樣換，不等載完 */ const EX = X || M.edl, V = ksVol(EX), one = EX.lanes.length < 2, E = one ? ksOne(EX) : '';
    const F = ksAf(EX).replace(/%V(\d+)%/g, (_, j) => V[j]).replace('%E%', E); if (F === M.ksmF) return false;
    M.ksmF = F; M.ksmV = one ? null : V; M.ksmE = E; mpv('af', 'pre', '@ksm:' + F); return true;
  }
  function audGraph(EX, ids) {   /* EX.lanes（跟 ids＝mpv 聲音軌 id 同順序）→ { f: lavfi-complex 字串（不需要＝''）, bake: {片段 id: 烤進去的 dB}（gainDb 只乘差值） } */
    const L = LO(), items = audItems(), bake = {}, env = [], ENT = [], MIC = [], mixed = EX.lanes.length > 1, AFX = window.TLSHARED.AUDFX;   /* ENT＝每一道裡各項目的人聲優化（aud1） */
    for (const ln of EX.lanes) {
      if (ln.role === 'orig' || ln.role === 'origc' || ln.role === 'xfa') { const want = ln.role === 'origc' ? 2 : 1, X = [], xa = ln.role === 'xfa'; L.forEach((o, i) => { const s = o.c, R0 = o.t, R1 = L[i + 1] ? L[i + 1].t : o.t + o.d, n = Math.max(0, R1 - R0), g = Math.min(20, Math.max(-40, +s.gain_db || 0)); bake[s.id] = g; if (!xa && EX.aud && EX.aud[s.id] !== want && !(want === 1 && (ln.xfAll || []).some(x => Math.abs(x.s0 - R0) < 1e-6))) return;   /* 沒聲音的段（靜音、軌道 M、照片）＝0：空白補的是別段的原音 */
          const fi = Math.min(Math.max(0, +s.fade_in || 0), n), fo = Math.min(Math.max(0, +s.fade_out || 0), n), mi = Math.min(MICRO, n / 2);   /* audcut1：硬接接點兩邊 8 ms 等功率微淡化（＝reel_audio._voice_chain；溶接、手動淡入淡出已有的那邊不加）；mi／mo＝這段頭／尾的微淡化秒數（0＝沒有），另成一條包絡（microEnv）、1 ms 一格，不跟 5 ms 一格的主包絡混在一起 */
          X.push({ s0: R0, s1: R1, g, fi, fo, ci: s.fade_in_curve, co: s.fade_out_curve, mi: fi <= 0 && i > 0 && !isDis(s) && !audJoin(L[i - 1].c, s) ? mi : 0, mo: fo <= 0 && i < L.length - 1 && !isDis(L[i + 1].c) && !audJoin(s, L[i + 1].c) ? mi : 0, fx: fxc(s.audio_fx, s.id) }); }); const tri = A => envOf(A.map(x => ({ s0: x.s0, s1: x.s1, g: 0, fi: x.s1 - x.s0, fo: 0 })), true);   /* 溶接的 p：重疊那段從 0 線性到 1（＝acrossfade tri） */
          ENT.push(X); MIC.push(xa ? null : microEnv(X));
          if (xa) { env.push('(' + tri(ln.xf) + ')*(' + envOf(X, true) + ')'); continue; }   /* 後一段在重疊那段的原音：×p，再照成片秒的片段音量／淡入淡出（輸出也是先交叉淡化再套） */
          if (ln.xfAll && ln.xfAll.length) { env.push('(1-(' + tri(ln.xfAll) + '))*(' + envOf(mixed ? X : X.map(x => Object.assign({}, x, { g: 0 })), true) + ')'); continue; }   /* edl2fix Y1：後一段沒聲音（靜音、照片、軌道關掉）也一樣——重疊那段是前一段的原音×(1−p)、再照後一段的區間套音量淡入淡出（上面 X 會收進這段）＝輸出 acrossfade（後段是靜音）再 _voice_chain；只有原音一條時也乘在 af 包絡 */
          env.push(mixed ? envOf(X, true) : envOf(X.map(x => Object.assign({}, x, { g: 0 })), false)); continue; }   /* edl2：只有原音一條＝不開 lavfi-complex；淡入淡出的包絡放 af 鏈（下面 af；片段音量照舊走主音量 gainDb，所以這裡 g＝0） */   /* ＝reel_audio._voice_chain（每段區間到下一段起點） */
      if (ln.role === 'spk') { const X = []; L.forEach((o, i) => { const s = o.c; if (!spkSeg(s, EX)) return;   /* H2c 分軌：主混音段（等速）＝跟原音那道同一套片段音量、淡入淡出、微淡化、人聲優化（＝reel_audio.spk_mix 疊進原音再處理） */
          const R0 = o.t, R1 = L[i + 1] ? L[i + 1].t : o.t + o.d, n = Math.max(0, R1 - R0), fi = Math.min(Math.max(0, +s.fade_in || 0), n), fo = Math.min(Math.max(0, +s.fade_out || 0), n), mi = Math.min(MICRO, n / 2);
          X.push({ s0: R0, s1: R1, g: Math.min(20, Math.max(-40, +s.gain_db || 0)), fi, fo, ci: s.fade_in_curve, co: s.fade_out_curve, mi: fi <= 0 && i > 0 && !isDis(s) && !audJoin(L[i - 1].c, s) ? mi : 0, mo: fo <= 0 && i < L.length - 1 && !isDis(L[i + 1].c) && !audJoin(s, L[i + 1].c) ? mi : 0, fx: fxc(s.audio_fx, s.id) }); });
        ENT.push(X); MIC.push(microEnv(X)); env.push(envOf(X, true)); continue; }
      MIC.push(null); ENT.push(items.filter(x => x.role === ln.role && ln.ids.indexOf(x.id) >= 0).map(x => ({ s0: x.t0, s1: x.t0 + x.n, fx: x.fx || '' })));
      env.push(envOf(items.filter(x => x.role === ln.role && ln.ids.indexOf(x.id) >= 0).map(x => ({ s0: x.t0, s1: x.t0 + x.n, g: x.g, fi: x.fi, fo: x.fo, ci: x.ci, co: x.co })), mixed)); }
    if (spkOf(EX).length) EX.rep = spkOn(EX);   /* 之後 S／M 讓「有沒有分軌開著」翻面＝要重產這張圖 */
    const U = uExpr(EX.segs), ch = [], OUT = [], micS = i => MIC[i] ? 'asetnsamples=n=' + MICRO_N + ':p=0,volume=eval=frame:volume=\'0*st(0,' + U + ')+(' + MIC[i] + ')\'' : '';   /* 微淡化的音量（1 ms 一格，只這兩個濾鏡吃小框），後面接回 ENV_N 的框 */
    if (!mixed) return { fx: fxAf(ENT[0] || [], U), f: '', af: env[0] != null || MIC[0] ? 'lavfi=[' + (MIC[0] ? micS(0) + ',' : '') + 'asetnsamples=n=' + ENV_N + ':p=0' + (env[0] != null ? ",volume=eval=frame:volume='0*st(0," + U + ')+(' + env[0] + ")'" : '') + ']' : '', bake: null };   /* edl2：單條聲音軌的包絡走 af 鏈（t＝EDL 秒，變速在 af 之後才套；實測拖動更新率跟不掛濾鏡一樣，lavfi-complex 會掉約三分之一） */
    if (ids.length !== EX.lanes.length) return { f: '', af: '', fx: '', bake: null };
    const FPS_ = EX.lanes.map((ln, i) => fxPlan(ENT[i] || [], U, 'l' + i + '_')), LG = Math.max(0, ...FPS_.map(P => P ? P.lag : 0));   /* intaud2：各道延遲（去噪／匹配）不同＝短的補 adelay、全部再挪回 LG（amix 照樣本順序加）；沒有延遲＝字串跟以前一字不差 */
    const lagFix = l => (LG - l > 1e-9 ? ',adelay=delays=' + Math.round((LG - l) * 1000) + ':all=1' : '') + (LG > 0 ? ',asetpts=PTS-' + AFX.num(LG, 3) + '/TB' : '');
    EX.lanes.forEach((ln, i) => { const lab = '[l' + i + ']';   /* asetnsamples ENV_N（240）＝每 5 ms 算一次音量（winperf 前是 48＝1 ms；volume eval=frame 一格一個值；實測對 afade 最大差 0.13 dB、相鄰 1 ms 階梯 0.21 dB＝afade 自己的斜率） */
      const gt = ln.gate ? '(' + (ln.gate.map(q => 'gte(t,' + f5(q[0]) + ')*lt(t,' + f5(q[1]) + ')').join('+') || '0') + ')*' : '';   /* edl2 ②：這一道只在這些 EDL 秒出聲（本來的道＝等速段；對時檔的道＝它自己的那幾塊） */
      const head = '[aid' + ids[i] + ']aresample=' + (EX.rate || 48000) + ',aformat=sample_fmts=fltp:channel_layouts=stereo' + (ln.role === 'spk' && spkCal('spk:' + ln.sid).inv ? ',volume=-1' : ''), tail = (MIC[i] ? ',' + micS(i) : '') + (env[i] != null ? ',asetnsamples=n=' + ENV_N + ":p=0,volume=eval=frame:volume='0*st(0," + U + ')+' + gt + '(' + env[i] + ")'" : (MIC[i] ? ',asetnsamples=n=' + ENV_N + ':p=0' : '')), FP = FPS_[i], lf = lagFix(FP ? FP.lag : 0);   /* aud1：人聲優化在音量／淡入淡出之前；沒有 fx＝字串跟改版前一字不差 */
      if (M.eqLive && !eqLaneHas(ln)) ch.push(head + lagFix(0) + ',volume=0' + lab); else   /* aud2：EQ 抽屜拖動中＝單獨聽這一軌（其他道乘 0；放開 250 ms 後烤回） */
      if (!FP) ch.push(head + lf + tail + lab); else if (FP.plain != null) ch.push(head + (FP.plain ? ',' + FP.plain : '') + lf + tail + lab); else { ch.push(head + FP.head); FP.body.forEach(b => ch.push(b)); ch.push(FP.mix + lf + tail + lab); }
      const P = ln.role === 'orig' || ln.role === 'origc' || ln.role === 'xfa' ? spkReplace(ln, EX, laneParts(ln, EX)) : ln.role === 'spk' ? { ['spk:' + ln.sid]: null } : { [KS.indexOf(ln.role) >= 0 ? ln.role : 'vo']: null };
      Object.keys(P).forEach(k => OUT.push({ lab, k, e: P[k] })); });   /* solob 丙：這一道進哪一組（原音那道兩軌都有＝分兩支） */
    const KX = ksOf(EX); KX.forEach(k => { if (!OUT.some(o => o.k === k)) OUT.push({ lab: '[l0]', k, e: '0' }); });   /* 沒有東西的組＝第 0 道乘 0（聲道數固定 12，@ksm 不用跟著換） */
    const KG = KX.map(() => []), mix = (A, o) => A.length > 1 ? A.join('') + 'amix=inputs=' + A.length + ':normalize=0:dropout_transition=0[' + o + ']' : A[0] + 'anull[' + o + ']';
    [...new Set(OUT.map(o => o.lab))].forEach(lab => { const A = OUT.filter(o => o.lab === lab), b = lab.slice(1, -1), outs = A.length > 1 ? A.map((o, n) => '[' + b + 's' + n + ']') : [lab];
      if (A.length > 1) ch.push(lab + 'asplit=' + A.length + outs.join(''));
      A.forEach((o, n) => { if (o.e == null) { KG[KX.indexOf(o.k)].push(outs[n]); return; } const z = '[' + b + 'k' + n + ']'; ch.push(outs[n] + (o.e === '0' ? 'volume=0' : "volume=eval=frame:volume='0*st(0," + U + ')+' + o.e + "'") + z); KG[KX.indexOf(o.k)].push(z); }); });
    KG.forEach((A, j) => { if (j < 6) ch.push(mix(A, 'k' + j)); else { ch.push(mix(A, 'kx' + j)); ch.push('[kx' + j + ']pan=mono|FC=FL[k' + j + ']'); } });   /* H2c：講話者組＝單聲道（兩邊一樣，取左） */
    { const nC = 12 + (KX.length - 6); ch.push(KX.map((k, j) => '[k' + j + ']').join('') + 'amerge=inputs=' + KX.length + ',channelmap=map=' + Array.from({ length: nC }, (_, i) => i).join('|') + ':channel_layout=' + ksLay(EX) + '[ao]'); }   /* 閃避搬到 @ksm（要看「聽得到的」人聲）。winsolo：照位置貼 7.1.4——amerge 自己挑的 12 聲道配置看 ffmpeg 版本（Windows＝5.1.6），不貼的話 @ksm 的 aformat 會照聲道名重混，各組串到別顆音量（S 旁白＝旁白沒聲音） */
    return { f: ch.join(';'), af: '', fx: '', bake: EX.lanes[0].role === 'orig' && env[0] != null ? bake : null };
  }
  const ENV_N = 240;   /* 音量式每幾個樣本算一次（48 kHz 下 5 ms；96 kHz 2.5 ms）。winperf：原本 48（1 ms）——小框流過整張圖（aresample／amix／閃避）每次 seek 重填聲音要 50 ms 以上（Windows mpv 離線 A/B：48＝p50 51 ms、240＝20～21、480＝17～19、不開聲音 16～18；跟包絡式長短無關，換成常數 1 一樣慢） */
  /* ---------- aud2 弧線 EQ 即時（計畫 §4.3；實測 內部開發報告）：mpv af 鏈 lavfi=[equalizer@q1…] 濾鏡帶名字＝af-command <標籤> <參數> <值> <濾鏡名> 就地改，
     不重建圖；lavfi-complex 裡的濾鏡收不到指令，所以拖動中這一軌的 EQ 從圖裡拿掉（fxc）、改掛 af @keq（混音時其他道乘 0＝單獨聽這一軌），放開 250 ms 後 eq.live(null) 烤回原本的圖。
     段的型態／有沒有（hp／lp 開關、獨奏）變了＝換一次 af；只有 f／g／q 變＝af-command。停用的鐘形／擱架照掛、g＝0（拖的時候打開不必換 af）。 ---------- */
  const eqLaneHas = ln => { const id = M.eqLive && M.eqLive.id; if (!id) return true; if (ln.role === 'orig' || ln.role === 'origc' || ln.role === 'xfa' || ln.role === 'spk') return (M.store.story || []).some(s => s.id === id); return !!(ln.ids && ln.ids.indexOf(id) >= 0); };
  function eqLiveBands(eq, solo) {   /* → [{n: 濾鏡名, k: 濾鏡, p: {參數: 字串}}] */
    const A = window.TLSHARED.AUDFX; if (solo) return [{ n: 'bandpass@qs', k: 'bandpass', p: { f: String(Math.round(solo.f)), t: 'q', w: A.num(solo.q, 2) } }];
    return eq.map((o, i) => { const k = A.EQ_FILT[o.t], n = k + '@q' + (i + 1), w = A.num(o.q, 2);
      if (o.t === 'hp' || o.t === 'lp') return o.on === false ? null : { n, k, p: { f: String(o.f), poles: '2', t: 'q', w } };
      return { n, k, p: { f: String(o.f), t: 'q', w, g: A.num(o.on === false ? 0 : o.g, 1) } }; }).filter(Boolean);
  }
  const eqLiveStr = B => B.map(b => b.n + '=' + Object.keys(b.p).map(k => k + '=' + b.p[k]).join(':')).join(',');
  function eqLiveAf(eq, solo) {
    const B = eqLiveBands(eq, solo), lim = !!(M.eqLive && M.eqLive.lim), sig = B.map(b => b.n).join(',') + (lim ? '|lim' : ''), prev = M.eqAfB;
    if (prev && sig === M.eqAfSig) { B.forEach((b, i) => { for (const k of ['f', 'w', 'g']) if (b.p[k] != null && b.p[k] !== prev[i].p[k]) mpv('af-command', 'keq', k, b.p[k], b.n); }); M.eqAfB = B; return; }
    if (M.eqAfOn) mpv('af', 'remove', '@keq'); M.eqAfOn = false; M.eqAfSig = sig; M.eqAfB = B;
    if (B.length) { mpv('af', 'add', '@keq:lavfi=[' + eqLiveStr(B) + (lim ? M.eqLive.lim : '') + ']'); M.eqAfOn = true; }   /* eqlive：這一軌原本有限幅（開了人聲優化）＝補在 EQ 後面 */
  }
  function eqRefresh() { if (inEdl()) audSync(); else { const s = curClip(); if (M.file && s && !srcOn()) setFx(fxc(s.audio_fx, s.id)); } }
  /* aud1 一鍵人聲優化（audio_fx；核心 core/reel_audio.fx_chain，這裡的字串來自 TLSHARED.AUDFX.chain，同一張表）：
     一道裡所有項目的設定一樣＝鏈直接串在那道（單條聲音軌＝mpv af 標籤 kfx，排在淡入淡出 kfade 前面；混音＝lavfi-complex 那道的音量式之前）。
     各項目不一樣（有的有、有的沒有、旋鈕不同）＝每種設定一支：asplit 成 K 支、各自用「這種項目的區間」乘 1／0 的閘門（volume，t＝EDL 秒→U 轉成片秒），
     各自過自己的鏈，再 amix 回來（壓縮不支援 enable 時間線，所以用閘門；閘門外是 0，壓縮器吃 0 也出 0）。輸出（reel_audio）是每段各自過鏈，段界壓縮器狀態重置，這裡閘門外的 0 是等價的近似。 */
  const fxGate = L => '(' + (L.map(q => 'gte(ld(0),' + f5(q.s0) + ')*lt(ld(0),' + f5(q.s1) + ')').join('+') || '0') + ')';
  function fxPlan(ents, U, pre) {   /* ents＝[{s0,s1,fx}]（成片秒）→ null（沒有任何 fx）｜{plain}｜{head（接在 aformat 後面）, body［各支的語句］, mix（amix，後面接 tail 與輸出標籤）} */
    const keys = ents.map(e => e.fx || ''), uniq = [...new Set(keys.filter(Boolean))];
    if (!uniq.length) return null;
    const SP = window.TLSHARED.AUDFX.monSplit, sp = {}; uniq.forEach(k => { sp[k] = SP(k); });   /* intaud2：去噪／匹配 FIR 的延遲補償（atrim＋PTS-STARTPTS）在 mpv 每次 seek 重建圖會把時間戳歸零＝seek 卡住；監視器拿掉、回報延遲（lag），由道／af 統一挪回 */
    if (uniq.length === 1 && keys.every(k => k === uniq[0])) return { plain: sp[uniq[0]][0], lag: sp[uniq[0]][1] };
    const K = uniq.length + 1, xs = [], ys = []; for (let i = 0; i < K; i++) { xs.push('[' + pre + 'x' + i + ']'); ys.push('[' + pre + 'y' + i + ']'); }
    const Lm = Math.max(...uniq.map(k => sp[k][1])), dl = l => Lm - l > 1e-9 ? ',adelay=delays=' + Math.round((Lm - l) * 1000) + ':all=1' : '';   /* amix 照樣本順序加：延遲短的支補到一樣長 */
    const vol = e => "volume=eval=frame:volume='0*st(0," + U + ')+' + e + "'", body = uniq.map((k, i) => xs[i] + vol(fxGate(ents.filter(e => e.fx === k))) + (sp[k][0] ? ',' + sp[k][0] : '') + dl(sp[k][1]) + ys[i]);
    body.push(xs[K - 1] + vol('(1-' + fxGate(ents.filter(e => e.fx)) + ')') + dl(0) + ys[K - 1]);
    return { head: ',asetnsamples=n=' + ENV_N + ':p=0,asplit=' + K + xs.join(''), body, mix: ys.join('') + 'amix=inputs=' + K + ':normalize=0:dropout_transition=0', lag: Lm };
  }
  function fxAf(ents, U) {   /* 單條聲音軌的 mpv af 字串（沒有＝''） */
    const P = fxPlan(ents, U, 'f'); if (!P) return ''; const sh = P.lag > 0 ? ',asetpts=PTS-' + window.TLSHARED.AUDFX.num(P.lag, 3) + '/TB' : '';   /* intaud2：單條串流＝尾巴把時間戳挪回 */
    return P.plain != null ? 'lavfi=[' + (P.plain ? P.plain + sh : sh.slice(1) || 'anull') + ']' : 'lavfi=[' + P.head.slice(1) + ';' + P.body.join(';') + ';' + P.mix + sh + ']';
  }
  function setFx(f) {   /* 單條聲音軌的人聲優化（標籤 kfx；pre＝排最前面，淡入淡出 kfade、音量表 kmeter 都在它後面）。跟 setAf 一樣不是 file-local */
    f = f || ''; if (f && !/^lavfi=/.test(f)) { const g = window.TLSHARED.AUDFX.liveAf(f); if (g !== f) f = 'lavfi=[' + g + ']'; }   /* intaud2：單一片段的鏈有延遲補償＝改成時間戳挪回（seek 不卡） */
    if (f === (M.fxKey || '')) return; M.fxKey = f; if (f) mpv('af', 'pre', '@kfx:' + f); else mpv('af', 'remove', '@kfx');
  }
  function setAf(f) {   /* edl2：單條聲音軌的包絡濾鏡（標籤 kfade；pre＝排在音量表 kmeter 前面，表看到的是淡過的）。不是 file-local：離開 EDL（loadClip 等）要自己清 */
    f = f || ''; if (f === (M.afKey || '')) return; M.afKey = f; if (f) mpv('af', 'pre', '@kfade:' + f); else mpv('af', 'remove', '@kfade');
  }
  function audSync() {   /* 只改音量／淡入淡出／閃避（聲音軌位置沒變）：就地換 lavfi-complex（不 loadfile）；gainDb 依新的 bake 乘差值 */
    if (!inEdl() || !M.edl.auIds) return; const G = audGraph(M.edl, M.edl.auIds); M.edl.bake = G.bake; M.edl.af = G.af; M.edl.fx = G.fx || ''; setAf(G.af); setFx(G.fx);
    ksmSync();   /* solob 丙：閃避設定、道數、S／M 變了＝換 @ksm 字串 */
    if (G.f !== (M.edl.lavfi || '') && saSt && saSt.file === M.file && saSt.lav) { M.edl.lavfi = G.f; M.volKey = ''; applyGain(); return; }   /* solob：拖動中（scrubmute 把 lavfi-complex 拿掉了）只記新圖，放開時 scrubAud 還原這張（S／M 在 @ksm，拖動不動它） */
    if (G.f !== (M.edl.lavfi || '')) { M.edl.lavfi = G.f; mpv('set_property', 'file-local-options/lavfi-complex', G.f); if (!G.f) { M.edl.aid = M.edl.auIds[0]; mpv('set_property', 'aid', 'no'); mpv('set_property', 'aid', M.edl.aid); } }   /* edl2：清掉 lavfi-complex 後直接設同一個 aid＝mpv 當成沒變、聲音軌不會選回來（實測讀回 no）；先設 no 再設回來 */
    M.volKey = ''; applyGain();
  }
  function edlBuild() {
    const ma = M.store.data && M.store.data.main_audio, V = [], A = [], segs = []; let a = 0, own = false;
    const sil = n => { while (n > 1e-3) { const x = Math.min(1, n); A.push(edlEsc(silence()) + ',start=0,length=' + x.toFixed(4)); n -= x; } };
    const seg = (f, p, n) => A.push(edlEsc(f) + ',start=' + p.toFixed(4) + ',length=' + n.toFixed(4));
    const SPK = ((ma && ma.file && ma.spk) || []).filter(x => x && x.file && +x.dur > 0.15).slice(0, 12);   /* H2c：講話者分軌（每人一道，跟著主混音段） */
    const LN = audLanes(), mix = LN.length > 0 || SPK.length > 0, AP = [], aud = {};   /* mix＝EDL 自己那條也進 amix：空白補別段的原音（同格式，音量式乘 0），不用 1 kHz 靜音 */
    let vEnd = 0;
    const PV = []; let pxN = 0;   /* proxy2：旁路代理軌（拖動時切過去）——同一組段、同 EDL 秒；這段有旁路代理就放代理，沒有＝放主路同一段 */
    for (const x of edlSegsOf()) {
      const s = x.s, m = x.m, file = x.file, len = x.len, gi = window.ReelOverlay.snapIn(x.in_s, gridFps(m));
      V.push(edlVSeg(x)); vEnd += len;
      { const p = m.kind === 'video' && file === m.abs ? sidePx(m, x.in_s - 0.05, x.in_s + len + 0.05) : null; PV.push(p ? edlVSeg(Object.assign({}, x, { file: p.file, off: p.off })) : V[V.length - 1]); if (p) pxN++; }
      if (file === m.abs ? m.has_audio !== false : m.proxy_audio === true) own = true;   // 影像那條自己也帶聲音軌 → 我們的聲音是第 2 軌
      segs.push({ id: s.id, a, len, in_s: x.in_s, sp: x.sp, t: x.t, d: x.d, file, orig: file === m.abs && m.kind === 'video', cv: x.cv }); a += len;
      const main = srcOf(s) === 'main' && ma && ma.file && m.cam_offset != null;
      const G = segs[segs.length - 1];   /* edl2 ②：原音的每一塊記下它在哪一段、離段頭多遠（x，EDL 秒）——變速段的對時檔要用 */
      if (s.mute) AP.push({ gap: len });   /* solob：軌道 S／M 不在這裡拿掉（@ksm 調音量）；片段自己的靜音照舊不放 */
      else if (main) { let p = x.in_s - Number(m.cam_offset), n = len, z = 0; if (p < 0) { z = Math.min(n, -p); AP.push({ gap: z }); n -= z; p = 0; } const k = ma.dur > 0 ? Math.max(0, Math.min(n, ma.dur - p)) : n; if (k > 1e-3) { AP.push({ f: ma.file, p, n: k, dur: +ma.dur || 0, g: G, x: z }); aud[s.id] = 1; } AP.push({ gap: n - k }); }
      else { const af = m.kind === 'image' ? '' : file === m.abs ? (m.has_audio !== false ? m.abs : '') : (m.proxy_audio === true ? m.proxy : (m.has_audio !== false ? m.abs : '')); if (af) { AP.push({ f: af, p: gi, n: len, dur: +m.dur || 0, g: G, x: 0 }); aud[s.id] = 1; } else AP.push({ gap: len }); }
    }
    { let ref = mix ? AP.find(q => q.f) : null; for (const q of AP) { if (q.f) { seg(q.f, q.p, q.n); if (mix) ref = q; } else if (q.gap > 1e-3) { if (ref) fillTo(A, q.gap, ref); else sil(q.gap); } } }   /* 前面還沒有原音的空白＝用第一段有原音的補 */
    const lanes = [{ role: 'orig' }], T = [];
    for (const ln of LN) { const tr = laneTrack(segs, ln.items, vEnd, ln.ref); if (tr) { T.push(tr); lanes.push({ role: ln.role, ids: ln.ids }); } }
    for (const x of SPK) { const out = [], iv = [], ref = { f: x.file, dur: +x.dur }, late = (+((x.cal || {}).delay) || 0) / 48000; let t = 0;   /* H2c：主混音那幾塊換成這位講話者的分軌（分軌秒＝主混音秒＋shift）；其他＝同檔填空、閘門關掉。S2：校正延遲＝往前挪讀取點 */
      for (const q of AP) { const n = Math.max(0, (q.f ? q.n : q.gap) || 0), p = q.f === ma.file && q.g && q.g.sp === 1 && !q.g.cv ? q.p + (+x.shift || 0) - late : -1;
        if (p >= 0 && n > 1e-4) { out.push(edlEsc(x.file) + ',start=' + p.toFixed(4) + ',length=' + n.toFixed(4)); iv.push([t, t + n]); } else fillTo(out, n, ref); t += n; }
      if (iv.length) { fillTo(out, vEnd - t, ref); T.push(out.join(';')); lanes.push({ role: 'spk', sid: x.id, gate: confMerge(iv) }); } }   /* fix87 旁白那條（原本只有旁白一條＋VOMIX_F）推廣成每個檔一道 */
    /* edl2 ②：變速／曲線段上的旁白、音樂、音效、疊加聲音（＋那幾段的原音）改由「對時檔」放（confPlan）；全部做好才用，沒好＝照舊那幾段聽不到 */
    const CP = confPlan(segs, AP, LN), cOn = CP.length > 0 && CP.every(c => (M.conf || {})[c.key] && M.conf[c.key].file), slow = segs.filter(g => g.sp !== 1 || g.cv), norm = confMerge(segs.filter(g => g.sp === 1 && !g.cv).map(g => [g.a, g.a + g.len]));
    /* edl2 ①：溶接（第二路）的聲音——後一段在重疊那段的原音多放一道（每個檔一道、同檔填空），audGraph 給它乘 p、給原本那條乘 1−p */
    const XF = [], Lx = LO(), xfAud = (L, i) => [L[i].c, L[i - 1].c].every(c => (c.speed || 1) === 1 && !(c.curve && c.curve.pts));   /* xf2s2：B 放行變速／曲線段的畫面；聲音疊化只做等速兩段（變速段多放一道原音會被主路 speed 一起拉＝錯）——那種溶接聲音在重疊終點切 */
    Lx.forEach((o, i) => { if (!xfOn(Lx, i) || !xfAud(Lx, i)) return; XF.push({ s0: o.t, s1: o.t + o.ov, id: o.c.id }); const s = o.c, m = M.store.media(s.media) || {}, gA = segs.find(g => g.id === Lx[i - 1].c.id); if (!gA || s.mute) return;
      const main = srcOf(s) === 'main' && ma && ma.file && m.cam_offset != null;   /* solob：軌道 S／M 由 @ksm 調音量，這裡照樣放 */
      const f = main ? ma.file : (m.kind === 'image' ? '' : (edlFile(m) === m.abs ? (m.has_audio !== false ? m.abs : '') : (m.proxy_audio === true ? m.proxy : (m.has_audio !== false ? m.abs : '')))), p = main ? s.in_s - Number(m.cam_offset) : window.ReelOverlay.snapIn(s.in_s, gridFps(m)); if (!f || p < 0) return;
      XF[XF.length - 1].f = f; XF[XF.length - 1].p = p; XF[XF.length - 1].at = gA.a + (o.t - gA.t); XF[XF.length - 1].dur = main ? +ma.dur || 0 : +m.dur || 0; });
    for (const f of [...new Set(XF.filter(x => x.f).map(x => x.f))]) { const its = XF.filter(x => x.f === f), out = [], ref = { f, dur: its[0].dur }; let t = 0;
      for (const x of its) { if (x.at < t - 1e-4) continue; fillTo(out, x.at - t, ref); out.push(edlEsc(f) + ',start=' + x.p.toFixed(4) + ',length=' + (x.s1 - x.s0).toFixed(4)); t = x.at + x.s1 - x.s0; }
      fillTo(out, vEnd - t, ref); T.push(out.join(';')); lanes.push({ role: 'xfa', ids: [], xf: its.map(x => ({ s0: x.s0, s1: x.s1, id: x.id })) }); }
    if (lanes.length > 1) { let t = 0; const iv = []; for (const q of AP) { const n = q.f ? q.n : q.gap; if (q.f) iv.push([t, t + n]); t += Math.max(0, n || 0); } lanes[0].gate = confMerge(iv); }
    if (XF.length) lanes[0].xfAll = XF.map(x => ({ s0: x.s0, s1: x.s1 }));   /* edl2fix Y1：只有原音一條（後一段沒聲音＝沒有 xfa 道）也要知道溶接區間 */   /* 原音那條只在真的有原音的 EDL 秒出聲（空白是別段的原音填的；音量式是成片秒，溶接時段界跟 EDL 切點不同＝會漏） */
    if (slow.length && lanes.length > 1) lanes.forEach((l, i) => { if (l.role === 'xfa') return; if (i > 0) l.gate = norm; else if (cOn) l.gate = confMerge(l.gate.map(q => norm.map(z => [Math.max(q[0], z[0]), Math.min(q[1], z[1])])).reduce((x, y) => x.concat(y), [])); });   /* 本來的道在變速段上是填空的內容：用 EDL 秒的閘門關掉（音量式是成片秒，分不出來）。原音那條只有在對時檔接手時才關（沒接手＝照舊 mpv 自己變速） */
    if (cOn) for (const c of CP) { const cf = M.conf[c.key]; T.push(confTrack(c, cf, vEnd)); lanes.push({ role: c.role, ids: c.ids, gate: confMerge(c.pieces.map(q => [q.at, q.at + q.len])) }); if (c.role === 'origc') for (const g of slow) if (aud[g.id]) aud[g.id] = 2; }
    if (lanes.length > 1) { const fs = [...new Set(AP.filter(q => q.f).map(q => q.f))];   /* winstall：原音那條也進 amix 時不能換格式（見上面「混音的 EDL 聲音軌裡不能換格式」）——主混音 WAV 與各機自己的 AAC 排在同一條＝換檔那刻 mpv 重建 lavfi-complex、重建後那一路不再出聲＝聲音時鐘停、整個播放停住（Windows 路 A 長播卡在第 3 個接點，內部開發報告）。→ 原音每個檔一道（同檔填空），閘門＝原本的閘門 ∩ 這個檔的那幾塊；開頭的空白也用同檔補，不用 1 kHz 靜音 */
      if (fs.length > 1 || (fs.length && !mix)) { const g0 = lanes[0].gate || [], cut = (I, J) => confMerge(I.map(q => J.map(z => [Math.max(q[0], z[0]), Math.min(q[1], z[1])])).reduce((x, y) => x.concat(y), []));
        fs.forEach((F, k) => { const out = [], iv = [], ref = AP.find(q => q.f === F); let t = 0;
          for (const q of AP) { const n = Math.max(0, (q.f ? q.n : q.gap) || 0); if (q.f === F) { out.push(edlEsc(F) + ',start=' + q.p.toFixed(4) + ',length=' + q.n.toFixed(4)); iv.push([t, t + n]); } else fillTo(out, n, ref); t += n; }
          const gate = cut(g0, iv); if (!k) { A.length = 0; A.push(...out); lanes[0].gate = gate; } else if (gate.length) { T.push(out.join(';')); lanes.push({ role: 'orig', gate, xfAll: lanes[0].xfAll }); } }); } }   /* 閘門空＝這個檔只在變速段（對時檔接手）：不多開一道 */
    const PX = pxN && !M.noPxSwap ? ';!new_stream;!track_meta,title=pxside;' + PV.join(';') : '';   /* 代理軌放在影像那條後面、聲音之前（它若帶聲音軌，「我們的聲音＝最後 nl 條」不受影響；載入後照 track-list 找 pxside 的 id） */
    const pxA = !!PX && (() => { const x = edlSegsOf()[0], m = x && x.m, p = m && m.kind === 'video' && x.file === m.abs ? sidePx(m, x.in_s - 0.05, x.in_s + x.len + 0.05) : null; return p ? false : m && (x.file === m.abs ? m.has_audio !== false : m.proxy_audio === true); })();   /* 代理軌第一段帶聲音＝多一條聲音軌在我們的前面 */
    return { file: 'edl://' + V.join(';') + PX + ';!new_stream;' + A.join(';') + T.map(x => ';!new_stream;' + x).join(''), segs, total: a, sig: edlSig(), aid: (own ? 2 : 1) + (pxA ? 1 : 0), px: pxN, vx: lanes.some((l, i) => i > 0 && l.role === 'vo'), lanes, aud, conf: cOn, confWant: CP, rate: cOn ? CP[0].rate : 48000 };
  }
  /* ---------- edl2 ②：對時檔（變速段上聽得到旁白／音樂）----------
     mpv 的 speed 是整條聲音一起變、EDL 沒有單段速度：音樂直接放進變速段會被拉快。做法＝把那段該聽到的內容先「拉長 r 倍」做成音檔（main.js reel_conf，ffmpeg 重取樣 asetrate），
     排在 EDL 秒上；mpv 用重取樣變速（audio-pitch-correction=no）播回來＝原速原調（實測往返時間差 0、包絡相關 ≥0.997）。那幾段的原音也改放對時檔：先 atempo（＝輸出 reel_render.aspeed）再拉長，
     播回來＝輸出的 atempo 結果（以前是 mpv scaletempo2，跟輸出不同演算法）。每條聲音一個檔、自己一道（同檔填空＋閘門，同「④」的規則）。 */
  function strHash(t) { let a = 0x811c9dc5, b = 0x9e3779b9; for (let i = 0; i < t.length; i++) { const c = t.charCodeAt(i); a = Math.imul(a ^ c, 0x01000193); b = Math.imul(b ^ (c + i), 0x85ebca6b); b = (b << 13) | (b >>> 19); } return (a >>> 0).toString(16).padStart(8, '0') + (b >>> 0).toString(16).padStart(8, '0'); }
  function confMerge(I) { const out = []; for (const [a, b] of I.filter(x => x[1] - x[0] > 1e-4).sort((x, y) => x[0] - y[0])) { if (out.length && a - out[out.length - 1][1] < 1e-4) out[out.length - 1][1] = Math.max(out[out.length - 1][1], b); else out.push([a, b]); } return out; }
  function confSplit(g, x0, x1) {   /* 一段裡 [x0, x1]（離段頭的 EDL 秒＝素材秒）照速度切：[[xa, xb, r]]（r＝素材秒／成片秒） */
    if (!g.cv) return x1 - x0 > 1e-4 ? [[x0, x1, g.sp]] : []; const out = [];
    for (const [s0, s1, t0, t1] of g.cv.P) { const a = Math.max(x0, s0 - g.in_s), b = Math.min(x1, s1 - g.in_s); if (b - a > 1e-4 && t1 > t0) out.push([a, b, (s1 - s0) / (t1 - t0)]); }
    return out;
  }
  function confPlan(segs, AP, LN) {   /* 要做的對時檔：[{role, ids, f（來源檔，只當鍵）, rate, key, pieces: [{f, p（來源秒）, n（讀幾秒）, r, tempo, at（EDL 秒）, len, ns（樣本數）}]}]；沒有旁白／音樂落在變速段＝[]（只有原音＝照舊 mpv 自己變速） */
    const slow = segs.filter(g => g.sp !== 1 || g.cv); if (!slow.length) return [];
    const x2u = (g, x) => g.cv ? g.cv.t0 + cvOut(g.cv, g.in_s + x) : g.t + x / g.sp, u2x = (g, u) => clamp(g.cv ? cvSrc(g.cv, u - g.cv.t0) - g.in_s : (u - g.t) * g.sp, 0, g.len), out = [];
    for (const ln of LN) { const P = [];
      for (const g of slow) for (const v of ln.items) { const u0 = Math.max(g.t, v.t0), u1 = Math.min(g.t + g.d, v.t0 + v.n); if (!(u1 - u0 > 1e-3)) continue;
        for (const [xa, xb, r] of confSplit(g, u2x(g, u0), u2x(g, u1))) P.push({ f: v.f, p: v.a0 + x2u(g, xa) - v.t0, n: (xb - xa) / r, r, tempo: 0, at: g.a + xa, len: xb - xa }); }
      if (P.length) out.push({ role: ln.role, ids: ln.ids, f: ln.ref.f, pieces: P }); }
    if (!out.length) return [];
    { const P = []; for (const q of AP) if (q.f && q.g && (q.g.sp !== 1 || q.g.cv)) for (const [xa, xb, r] of confSplit(q.g, q.x, q.x + q.n)) P.push({ f: q.f, p: q.p + xa - q.x, n: xb - xa, r, tempo: 1, at: q.g.a + xa, len: xb - xa });
      if (P.length) out.unshift({ role: 'origc', ids: [], f: '', pieces: P }); }
    const rate = out.some(c => c.pieces.some(q => q.r < 0.999)) ? 96000 : 48000;   /* 慢動作段：內容被壓短放進檔裡，48 kHz 會少掉高頻（實測 0.5 倍頻譜距離 7 dB）→ 整張混音圖用 96 kHz */
    for (const c of out) { c.rate = rate; c.pieces.sort((x, y) => x.at - y.at); let end = 0; c.pieces = c.pieces.filter(q => { if (q.at < end - 1e-4) return false; end = q.at + q.len; return true; });   /* 同一道的項目本來就不重疊；保險 */
      for (const q of c.pieces) q.ns = Math.round((q.at + q.len) * rate) - Math.round(q.at * rate);
      c.key = strHash(JSON.stringify([2, rate, c.pieces.map(q => [q.f, q.p.toFixed(4), q.n.toFixed(5), q.r.toFixed(6), q.tempo, q.ns])])); }
    return out;
  }
  function confTrack(c, cf, total) {   /* 對時檔那一道的 EDL 聲音軌：每塊放在自己的 EDL 秒，空白用同一個檔填（閘門關掉） */
    const out = [], ref = { f: cf.file, dur: cf.dur }; let t = 0, off = 0;
    for (const q of c.pieces) { const a = Math.round(q.at * c.rate) / c.rate; fillTo(out, a - t, ref); out.push(edlEsc(cf.file) + ',start=' + (off / c.rate).toFixed(6) + ',length=' + (q.ns / c.rate).toFixed(6)); off += q.ns; t = a + q.ns / c.rate; }
    fillTo(out, total - t, ref); return out.join(';');
  }
  const CONF_RETRY = 15000;   /* edl2fix G3：做不出來（來源暫時不在、外接碟沒接）＝過這麼久或故事變了（edlSig）再試 */
  const confStale = x => !!(x && x.err && (Date.now() - (x.at || 0) > CONF_RETRY || x.sig !== edlSig()));
  function confMake(c, want) {   /* 做一個對時檔（做過＝直接回；做不出來記 err，confStale 才重試）。want＝目前 EDL 要用的全部（confWant） */
    M.conf = M.conf || {}; const x = M.conf[c.key]; if (x && (x.file || (x.err && !confStale(x)))) return Promise.resolve(x); if (x && x.p) return x.p;
    const W = new Set((want || [c]).map(q => q.key)); for (const k of Object.keys(M.conf)) if (!W.has(k) && !M.conf[k].p) delete M.conf[k];   /* edl2fix G2：keep 只送目前要用的檔（其他的讓主程序 10 分鐘清掉，不會越積越多）；不送的就忘掉，再用到＝再問一次（檔還在＝直接重用） */
    const keep = Object.keys(M.conf).filter(k => M.conf[k].file).map(k => M.conf[k].file), sig = edlSig();
    const p = Promise.resolve(M.store.call('reel_conf', { key: c.key, rate: c.rate, pieces: c.pieces.map(q => ({ f: q.f, p: q.p, n: q.n, r: q.r, tempo: q.tempo, ns: q.ns })), keep })).catch(e => ({ error: String(e && e.message || e) })).then(j => {
      M.conf[c.key] = j && j.ok && j.file ? { file: j.file, dur: +j.dur || 0 } : { err: (j && j.error) || '?', at: Date.now(), sig }; return M.conf[c.key]; });
    M.conf[c.key] = { p }; return p;
  }
  async function confWait(ms) {   /* 載入 EDL 前：要用的對時檔還沒好＝先做（純聲音，通常 0.1～0.3 秒），最多等 ms；逾時＝先照舊載入，好了再換（confLate） */
    if (!edlOk()) return; let W = [], CW = []; try { CW = edlBuild().confWant; W = CW.filter(c => !(M.conf || {})[c.key] || M.conf[c.key].p || confStale(M.conf[c.key])); } catch (e) { return; } if (!W.length) return;
    const all = Promise.all(W.map(c => confMake(c, CW))); let late = false; await Promise.race([all, new Promise(r => setTimeout(() => { late = true; r(); }, ms))]);
    if (late) all.then(() => { if (inEdl() && !M.edlPend && M.edl.sig !== edlSig() && !M.drag) edlRefresh(); });
  }
  function edlSegAt(p) { const G = M.edl.segs; let k = 0; while (k + 1 < G.length && p >= G[k + 1].a - 1e-4) k++; return G[k]; }
  function edlPos(x) {   // 監視器位置（片段模式＝目前片段的素材秒；成片模式＝故事秒）→ EDL 秒
    const G = M.edl.segs; let g;
    if (M.mode === 'story') { g = G[0]; for (const q of G) if (x >= q.t - 1e-6) g = q; return edlAtStory(g, x); }   /* ④：照每塊自己的成片區間找（溶接中點切開後，重疊那段的前半屬於前一段） */
    g = G.find(q => q.id === M.cur) || G[0]; return g.a + clamp(x - g.in_s, 0, g.len - 0.001);
  }
  /* kacha-63（kacha-66 移植）：seek 合併。拖播放頭（時間軸 setTime／監視器）每秒 30 步：上一個 seek 還沒回來就只留最新目標（不排隊、不送過期的）；回傳的 promise＝佇列清空 */
  let skQ = null, skRun = null, skFast = false, skKf = false, skLast = 0, skTm = 0, skDrag = false, skDragTm = 0;
  const skDragArm = () => { clearTimeout(skDragTm); if (skDrag) skDragTm = setTimeout(() => { skDrag = false; seekSettle(); }, 1500); };   /* scrubj：放開事件掉了（或沒聲音軌＝saTouch 不跑）時，停 1.5 秒沒有 seek 就自動清拖動旗標，免得之後單次 seek 一直走關鍵影格 */
  /* R2b：播原檔（沒代理）時拖動連續 seek＝中間的跳關鍵影格（absolute+keyframes，不解到那一格、約快 2 倍），停手 120ms／放開再精準 seek 一次到最後目標。判斷「連續」＝拖動中（skDrag：時間軸拖播放頭／監視器左右拖，scrubAud(true) 設、scrubAud(false) 清）或上一個還沒回來（skRun）；單次 seek（點一下、按鍵）照舊精準。scrubj（2026-11-30）：原本只看 skRun，但 mpv 的 seek 指令排進佇列就回覆、不等畫面，下一步到時條件多半不成立（App 內 748 次只有 3 次走關鍵影格），加看拖動狀態。有代理檔（onOrig 假）行為不變。
     proxy2：拖動中切到旁路代理軌（M.pxOn）＝onOrig 假＝照代理（GOP 3）精準 seek；沒代理軌＝照 scrubj 走關鍵影格 */
  const onOrig = () => M.pxOn ? false : inEdl() ? M.edl.segs.some(g => g.orig) : !!(M.curMedia && M.file === M.curMedia.abs && M.curMedia.kind === 'video');
  function seekTo(x, ex) {
    if ((ex === 'kf' || ((skDrag || skRun) && !ex)) && onOrig()) skFast = true;
    skQ = x; skLast = x; clearTimeout(skTm); saTouch(); skDragArm(); pxTouch();   /* scrubmute：每次 seek 重設「停 1.5 秒」還原計時；proxy2：代理軌同一套 */
    if (!skRun) skRun = (async () => { try { while (skQ != null) { const q = skQ; skQ = null; const f = skFast; skFast = false; skKf = f; await seekOne(q, f); } } catch (e) {} finally { skRun = null; if (skKf) skTm = setTimeout(() => { if (skKf && !skRun) { skKf = false; seekTo(skLast, true); } }, 120); } })();
    return skRun;
  }
  function seekSettle() { clearTimeout(skTm); if (skKf && !skRun) { skKf = false; seekTo(skLast, true); } }
  /* scrubmute（2026-11-29 作者）：拖動（時間軸播放頭／監視器左右拖）中先關聲音軌，放開還原。實測有聲音軌時連續 seek 35～39 次／秒、關掉 56～58（edl2 報告第四節 5）。
     只動 aid（單條聲音＋af 包絡的 af 留著不動）；掛了 lavfi-complex（混音／淡入淡出）＝graph 自己選軌、aid 管不到 → 暫停中清掉 lavfi-complex＋aid=no，放開時設回並 seek 回原位。
     還原不信 set 回報（edl2 ③：清掉 lavfi 後 set aid 同值＝沒生效）：先設 no 再設回來，讀回 aid 驗證；序列化（on／off 排隊）；停 1.5 秒沒有 seek＝放開事件掉了，自動還原 */
  let saQ = Promise.resolve(), saSt = null, saTm = 0;
  const saGet = async k => { try { return await mpv('get_property', k); } catch (e) { return null; } };
  const SA_IDLE = 1500;
  function saTouch() { if (!saSt) return; clearTimeout(saTm); saTm = setTimeout(() => { if (saSt) scrubAud(false); }, SA_IDLE); }   /* 最後一次 seek 後停 SA_IDLE 才還原；拖動中不會中途回聲 */
  /* proxy2（scrubplan 策略 B／vidswap）：拖動（時間軸播放頭／監視器左右拖）開始＝EDL 影像切到旁路代理軌（edlBuild 的 pxside，同一組段、同 EDL 秒），每格 25～33 ms；
     放開（或停 1.5 秒沒有 seek）＝切回原檔軌並精準 seek 一次（停格＝原檔畫質）。沒代理軌（舊專案、代理還沒做好、主路本來就是代理）＝行為不變。 */
  let pxQ = Promise.resolve(), pxTm = 0;
  function pxTouch() { if (!M.pxOn) return; clearTimeout(pxTm); pxTm = setTimeout(() => { if (M.pxOn) pxSwap(false); }, SA_IDLE); }
  function pxSwap(on) {
    pxQ = pxQ.then(async () => {
      if (on) { if (M.pxOn || !inEdl() || !M.edl || !M.edl.pxVid || M.noPxSwap || M.pxSwapOff) return; M.pxOn = { file: M.file, vid: M.edl.pxVid }; M.pxN = (M.pxN || 0) + 1; await mpv('set_property', 'file-local-options/vid', M.edl.pxVid); pxTouch(); return; }
      const P = M.pxOn; if (!P) return; M.pxOn = null; clearTimeout(pxTm); if (P.file !== M.file) return;   /* 拖動中換了檔＝loadfile 自己回到第 1 軌 */
      await mpv('set_property', 'file-local-options/vid', 1); try { await mpv('seek', (inEdl() ? edlPos(M.store.view.t || 0) : M.pos).toFixed(3), 'absolute+exact'); } catch (e) {}
    }).catch(() => {});
    return pxQ;
  }
  function scrubAud(on) {
    skDrag = !!on; skDragArm(); if (!on) seekSettle();   /* scrubj：拖動旗標同步設／清（不等 saQ）；放開時若最後一次是 kf 就補精準（seek 還在跑時 seekSettle 不動，由 seekTo 的 finally 排 120ms 補） */
    pxSwap(on);   /* proxy2：有代理軌＝拖動中切過去、放開切回原檔＋精準 seek */
    saQ = saQ.then(async () => {
      if (on) {
        if (saSt || !M.file) return;
        const lav = inEdl() && M.edl && M.edl.lavfi ? M.edl.lavfi : '', aid = await saGet('aid');
        if (!lav && typeof aid !== 'number') return;   /* 本來就沒聲音軌（或 aid=no）：沒東西可關 */
        saSt = { lav, aid: typeof aid === 'number' ? aid : (inEdl() && M.edl ? M.edl.aid : null), file: M.file };
        if (lav) mpv('set_property', 'file-local-options/lavfi-complex', ''); mpv('set_property', 'file-local-options/aid', 'no');   /* file-local：拖動中換檔自動還原，不留全域 aid=no（loadClip／loadMedia 沒帶 aid） */
        saTouch();
      } else {
        const S0 = saSt; if (!S0) return; saSt = null; clearTimeout(saTm); M.scrubAudN = (M.scrubAudN || 0) + 1;
        if (S0.file !== M.file) return;   /* 拖動中換了檔＝loadfile 帶自己的 aid／lavfi，不用還原 */
        if (S0.lav) { const L = M.edl && M.edl.lavfi != null ? M.edl.lavfi : S0.lav; mpv('set_property', 'file-local-options/lavfi-complex', L); mpv('set_property', 'file-local-options/aid', 'no'); if (S0.aid != null) mpv('set_property', 'file-local-options/aid', S0.aid); try { await mpv('seek', (inEdl() ? edlPos(M.store.view.t || 0) : M.pos).toFixed(3), 'absolute+exact'); } catch (e) {} M.volKey = ''; applyGain(); return; }
        for (let i = 0; i < 3; i++) { const cur = await saGet('aid'); if (typeof cur === 'number' && cur === S0.aid) break; if (S0.aid == null) break; await mpv('set_property', 'file-local-options/aid', 'no'); await mpv('set_property', 'file-local-options/aid', S0.aid); }
      }
    }).catch(() => {});
    return saQ;
  }
  function seekOne(x, fast) { return mpv('seek', (inEdl() ? edlPos(x) : x).toFixed(3), fast ? 'absolute+keyframes' : 'absolute+exact'); }
  async function edlPlay(o) {   // 從目前位置用整條 EDL 播（成片模式＝唯一的畫面；片段模式按播放）
    o = o || {}; await confWait(1500);
    const EX = !o.rebuild && M.edl && M.edl.sig === edlSig() ? M.edl : edlBuild(), G = EX.segs; if (!G.length) return;
    let pendDone; const pend = { sig: EX.sig, p: new Promise(r => { pendDone = r; }) }; M.edlPend = pend;
    try { return await edlPlayIn(o, EX, G); } finally { pendDone(); if (M.edlPend === pend) M.edlPend = null; }
  }
  async function edlPlayIn(o, EX, G) {
    let p;
    if (M.mode === 'story') { M.edl = EX; p = edlPos(clamp(M.store.view.t || 0, 0, Math.max(0, storyTotal() - 0.05))); }
    else {
      const s = curClip() || selClip() || (clipAt(M.store.view.t || 0) || {}).s, g = (s && G.find(q => q.id === s.id)) || G[0];
      let src = M.cur === g.id && M.file ? M.pos : g.in_s;
      if (src >= g.in_s + g.len - 0.05) src = g === G[G.length - 1] ? g.in_s : g.in_s + g.len;   // 停在段尾：最後一段從頭播（同原本），其他段接下一段
      M.edl = EX; p = g.a + clamp(src - g.in_s, 0, g.len);
    }
    p = clamp(p, 0, Math.max(0, EX.total - 0.03));
    const g = edlSegAt(p), s = (M.store.story || []).find(c => c.id === g.id), sp0 = segRate(g, g.in_s + (p - g.a)); M.cvSp = g.cv ? sp0 : null;
    const seq = ++M.loadSeq; M.cur = g.id; M.curMedia = s ? M.store.media(s.media) : null; M.curIn = null; M.aDelay = 0; M.vp = vpGuess(M.curMedia, g.file); M.lastCrop = M.vp && s ? cropStr(window.TLSHARED.KF.cropAt(s, 0), M.vp) : ''; M.crZ = M.vp && s ? cropZP(window.TLSHARED.KF.cropAt(s, 0), M.vp) : null; M.crKey = ''; setMsg('');   /* kacha-56：進段第一格就用關鍵影格 t=0 的構圖（沒有關鍵影格＝原本 crop） */
    const opt = ['start=' + p.toFixed(3), 'pause=' + (o.pause ? 'yes' : 'no'), 'speed=' + sp0 * (M.speedNow || 1), 'end=none', 'ab-loop-a=no', 'ab-loop-b=no', 'aid=' + (M.noDecSeen ? 'no' : EX.aid), 'audio-samplerate=48000', 'audio-channels=stereo', 'audio-pitch-correction=' + pcOf(EX)];   /* 輸出格式固定：段落之間取樣率／聲道不同時不重開聲音裝置 */
    { const sg = M.vp && s && stOk() ? stGeo(s, window.TLSHARED.KF.cropAt(s, 0), M.vp) : null; M.st = sg; M.stZ = sg ? stZP(sg.tex, M.vp) : null; if (sg) { M.crZ = null; M.lastCrop = ''; }   /* compose：第一段是卡片／完整＝拉伸 */
      const z = M.stZ || M.crZ || [0, 0, 0, 1, 1, 1, 1]; M.zpV = [z[0], z[1], z[2], M.stZ ? z[5] : 1, M.stZ ? z[6] : 1].map(x => +x.toFixed(4)); opt.push('video-crop=', 'video-zoom=' + M.zpV[0], 'video-pan-x=' + M.zpV[1], 'video-pan-y=' + M.zpV[2]); if (M.scOk) opt.push('video-scale-x=' + M.zpV[3], 'video-scale-y=' + M.zpV[4]); }   /* per-file（同 loadClip）：先 set_property 會在舊檔結束時被 mpv 還原蓋掉；P4：EDL 的構圖走 video-zoom／pan（cropZP），video-crop 清空 */
    { const G0 = EX.lanes.length === 1 ? audGraph(EX, [0]) : null; EX.af = G0 ? G0.af : ''; EX.fx = G0 ? G0.fx : ''; setAf(EX.af); setFx(EX.fx); ksmSync(EX);
      const V = ksVol(EX); EX.hold = !G0 && !!V[0] && !V[1] && 'main' in laneParts(EX.lanes[0], EX); applyMute(); }   /* solob 丙：@ksm 載入前就換好；多道＝掛上混音圖前 mpv 先放原音那道（進原始聲音那組）→ 裡面有聽不到的主混音段就先 mute，掛好再放開 */   /* edl2：單條聲音軌的包絡不用等聲音軌 id，載入前就換好（新檔第一個樣本就是對的） */
    const lf = await mpv('loadfile', EX.file, 'replace', 0, opt.join(',')); M.pid = lf && lf.playlist_entry_id;   /* 段表標上這個 entry（#26：edlcrop.lua 換檔清段表，段表常比 start-file 先到） */
    if (seq !== M.loadSeq) return;
    M.file = EX.file; applyMute(); updLabel(); drawPad(); simUpdate(); storyLoop(); M.capKey = ''; M.cardKey = ''; capUpdate(); colorUpdate(); await edlLua();   /* mon82b：暫停中載入時，位置通知常比 M.file 先到、被略過，調色要等動播放頭才套上 → 這裡補一次（沒變就不送） */
    if (M.mode === 'clip' && s && (M.store.sel || {}).id !== g.id && !((M.store.sel || {}).kind && M.store.sel.kind !== 'story')) M.store.select('story', g.id);   /* redrest：選著字卡／字幕等別的東西時不搶選取（clip 模式 seek 跨段曾把字卡選取換成片段） */
    await edlVP(seq, g, null);
    if (seq !== M.loadSeq) return;
    let tl = null; for (let i = 0; i < 100 && seq === M.loadSeq; i++) { let pa = null; try { pa = await mpv('get_property', 'path'); tl = await mpv('get_property', 'track-list'); } catch (e) {}   /* solob：edlVP 可能拿舊檔的 video-params 就回來（old＝null），這時 track-list 還是舊檔的、混音圖會掛到舊檔上（新檔沒聲音，負載高時遇到）→ 等 path 換成這個 EDL、聲音軌數到齊 */
      if (pa === EX.file && Array.isArray(tl) && tl.filter(x => x && x.type === 'audio').length >= EX.lanes.length) break; await new Promise(r => setTimeout(r, 20)); }
    if (seq !== M.loadSeq) return;
    EX.pxVid = Array.isArray(tl) ? ((tl.find(x => x && x.type === 'video' && x.title === 'pxside') || {}).id || 0) : 0;   /* proxy2：拖動代理軌的 id */
    if (Array.isArray(tl) && tl.some(x => x && x.type === 'audio' && NO_DEC_A.includes(x.codec))) M.noDecSeen = true;   /* st105：這個工作階段見過 apac 軌＝之後載入先 aid=no、等 track-list 選到 aac 再開聲音（預設 aid=2 在 aac＋apac 的 iPhone 檔上就是 apac，每次載入／拖動都狂噴 apple_apac 解碼失敗） */
    const au = Array.isArray(tl) ? tl.filter(x => x && x.type === 'audio' && !NO_DEC_A.includes(x.codec)) : [], id = au.length ? au[au.length - 1].id : null;   // !new_stream 的聲音軌排在最後；跳過 mpv 解不了的軌（iPhone 空間音訊 apple_apac：原檔有 aac＋apac 兩軌，挑到 apac＝沒聲音，2026-11-18）
    const nl = EX.lanes.length;   /* ④：我們的聲音軌＝最後 nl 條（EDL 自己那條＋旁白／音樂／音效每道一條）；要混／要套音量淡入淡出＝lavfi-complex（audGraph） */
    if (au.length >= nl && seq === M.loadSeq) { const ids = au.slice(-nl).map(x => x.id), GR = audGraph(EX, ids); EX.auIds = ids; EX.bake = GR.bake; EX.lavfi = GR.f; if (nl === 1) audSync(); else ksmSync();   /* solob：等 loadfile 時可能切過 S／M，照現在的狀態再對一次 */
      if (GR.f) { EX.aid = ids[0]; mpv('set_property', 'file-local-options/lavfi-complex', GR.f); M.volKey = ''; applyGain(); if (EX.hold) { EX.hold = false; applyMute(); } return; } }
    if (EX.hold && seq === M.loadSeq) { EX.hold = false; applyMute(); }   /* 混音圖掛不上（聲音軌數不對）：原音那道只進原始聲音那組（邊界：主混音段跟著原始聲音的 S／M） */
    if (id != null && (id !== EX.aid || M.noDecSeen) && seq === M.loadSeq) { EX.aid = id; mpv('set_property', 'aid', id); }
  }
  /* P2a：故事改了、EDL 段表要更新：EDL 檔案字串沒變（只改速度、構圖、音量…＝段落時間對應變了）＝就地換段表，不 loadfile；檔案變了（入出點、靜音、換素材）才重載（保留位置與暫停） */
  async function edlRefresh() {
    if (!inEdl()) return; if (!edlOk()) { stillPrep(); return; }   /* W2：剛加的照片替身還沒好（或故事不能用 EDL）：先留著目前的 EDL，stillDone／staleRefresh 再換（不載入缺檔的 EDL） */
    await confWait(1500); if (!inEdl() || !edlOk()) return;
    const EX = edlBuild();
    if (EX.file === M.edl.file) { EX.aid = M.edl.aid; EX.pxVid = M.edl.pxVid; EX.auIds = M.edl.auIds; EX.lavfi = M.edl.lavfi; EX.af = M.edl.af; EX.fx = M.edl.fx; EX.bake = M.edl.bake; M.edl = EX; const g = EX.segs.find(q => q.id === M.cur); M.cvSp = null; if (g && !g.cv) mpv('set_property', 'speed', g.sp * (M.speedNow || 1)); audSync(); edlLua(); storyLoop(); return; }   /* 曲線段：下一個 time-pos 照位置改 speed */
    if (M.mode === 'story' || (!M.paused && edlOk())) return edlPlay({ rebuild: true, pause: M.paused });
  }
  /* P2a：整支影片在 EDL 上、要調的片段不在播放頭（暫停中）：EDL 裡跳到那段開頭（seek，不換檔），目前片段馬上換過去（不等 time-pos） */
  function edlGo(s) {
    if (!inEdl() || M.cur === s.id || !M.paused) return; const g = M.edl.segs.find(q => q.id === s.id); if (!g) return;
    const t = visStart(s.id) + 0.5 / fps(); M.lastEmit = t; if (M.store.setTime) M.store.setTime(t); else M.store.view.t = t;
    mpv('seek', edlPos(t).toFixed(3), 'absolute+exact'); edlEnter(g);
  }
  /* P2a：EDL 還沒載好時開始即時調整：載同一格的 EDL（只有第一下換一次）；調的片段不在播放頭就換到那段開頭（④ 前也用在「預覽檔上換回 EDL」） */
  function edlSwapLive(s) {
    if (M.liveLoad) return M.liveLoad;
    const c = clipAt(M.store.view.t || 0), t0 = M.store.view.t || 0; if (s && (!c || c.s.id !== s.id || t0 < visStart(s.id))) { const t = visStart(s.id) + 0.5 / fps(); M.lastEmit = t; if (M.store.setTime) M.store.setTime(t); else M.store.view.t = t; }
    const p = edlPlay({ pause: M.paused }).then(() => { lvApply(); const q = curClip(); if (q) applyCrop(M.live || M.store.kfCrop(q)); colorUpdate(); rotUpdate(); M.capKey = ''; M.cardKey = ''; capUpdate(); });
    M.liveLoad = p; const done = () => { if (M.liveLoad === p) M.liveLoad = null; }; p.then(done, done); return p;
  }
  async function edlVP(seq, g, old) {   // 等 mpv 換好這段的 video-params 再套構圖（old＝上一段的；尺寸一樣的話 300ms 後照收）
    for (let i = 0; i < 16; i++) {
      await new Promise(r => setTimeout(r, i ? 50 : 20)); if (seq !== M.loadSeq || M.cur !== g.id) return;
      if (M.pxOn) return;   /* proxy2：拖動中在代理軌上＝video-params 是代理的（尺寸、沒有 rotate），不能記成原檔的；放開切回後再量 */
      let vp = null; try { vp = await mpv('get_property', 'video-params'); } catch (e) {}
      if (vpFull(vp) && (!old || i >= 6 || vp.w !== old.w || vp.h !== old.h || (vp.rotate || 0) !== (old.rotate || 0))) { const nw = !M.vpc[g.file]; M.vpc[g.file] = vp; M.vp = vp; const s = curClip(); if (s) applyCrop(M.live || M.store.kfCrop(s)); drawPad(); shSend(); if (nw) edlLua(); return; }
    }
  }
  /* 段界換構圖交給 mpv 裡的 reel/edlcrop.lua（#17）：App 收 time-pos 才換＝新段第一格還是舊裁切（不同尺寸＝閃全畫面）。
     送每段的 EDL 起點＋裁切（尺寸不知道＝null，那段照舊由 edlEnter／edlVP 換）；mpv 沒載到腳本（Mac libmpv 沒 Lua 等）＝M.lua false，維持事件換。 */
  async function edlLua() {
    if (M.lua == null) { let r = null; try { r = await mpv('get_property', 'user-data/edlcrop/ready'); } catch (e) {} M.lua = r === 'yes'; }
    if (!M.lua || !inEdl()) return;
    const L = luaSegsOf(M.edl.segs);
    mpv('script-message-to', 'edlcrop', 'segs', JSON.stringify(L), String(M.pid == null ? '' : M.pid));
    xfSync();
  }
  /* xf2s2：B 的溶接表交給主機（main.js mon_xf → MonVsync am_xf_plan）。EDL 載好／段表換了／shader 參數變了（拖調色、構圖、旋轉）都重送；內容沒變不送。
     不在 EDL 上（片段模式、素材預覽）＝關（主機用主路 pts 查表，換檔後 pts 不是 EDL 秒）。 */
  function xfSync() {
    clearTimeout(M.xfTm); M.xfTm = 0;
    let P = null;
    if (M.xf2 && inEdl()) { const X = xfPlan((c, x) => shSegFor(c, 0, vpAsp(x.m, x.file))), rows = X.plan.filter(r => r.mode === 'B');
      const LU = rows.length ? luaSegsOf(X.segs.map(g => Object.assign({}, g))) : null;
      if (LU) X.segs.forEach((g, k) => { const s = (M.store.story || []).find(c => c.id === g.id); if (s && xfZP(s, 0)) LU[k].c = null; });   /* 構圖（含動態、關鍵影格、拉伸的 scale）由 xfTick 照時間送，Lua 段界不蓋（Lua 只換卡片 shader 參數 f／磨皮列 k；M2 只有 B 那幾段會被看到） */
      if (rows.length) P = { file: X.file, lua: LU, fps: fps(), plan: rows.map(r => ({ n: r.n, fr: r.fr, sh: r.sh, id: r.id, sd: 1 / (gridFps(M.store.media((M.store.story || []).find(c => c.id === r.id).media)) || fps()) })) }; }
    const key = P ? JSON.stringify(P) : '';
    if (key === (M.xfKey || '')) return; M.xfKey = key; M.xfZk = '';
    Promise.resolve(M.store.call('mon_xf', P || {})).then(r => { M.xfAck = r; if (r && r.ready === false && M.xf2) { M.xf2 = false; M.xfKey = ''; edlRefresh(); } }, () => {});
  }
  /* xf2s2：B 那段在 M2 上的 video-zoom／pan／scale＝主路 zpSend 同一個式子（填滿段 cropZP、拉伸段 stZP；＋動態 kbVals×框寬高），時間＝這段的片段秒 x。 */
  function xfZP(s, x) {
    const m = M.store.media(s.media), px = m && m.kind === 'video' && edlFile(m) === m.abs ? sidePx(m, s.in_s, s.out_s) : null, vp = m && vpAsp(m, px ? px.file : edlFile(m)); if (!vp) return null;   /* proxy2：M2 解的是旁路代理＝照代理的尺寸（轉正過）算 */
    const crop = window.TLSHARED.KF.cropAt(s, x), sg = stOk() ? stGeo(s, crop, vp) : null;
    const c = sg ? stZP(sg.tex, vp) : cropZP(crop, vp), k = kbOf(s); let a = [0, 0, 0];
    if (k && k.mode !== 'none') { const L = Math.max(0.001, s.out_s - s.in_s); a = kbVals(k, clamp(x * (s.speed || 1) / L, 0, 1)); }
    return [0, 1, 2].map(i => +(c[i] + a[i] * (i ? c[i + 2] : 1)).toFixed(4)).concat(sg ? [+c[5].toFixed(5), +c[6].toFixed(5)] : [1, 1]);   /* 拉伸段（卡片／縮小）＝stZP＋動態＋scale-x／y（同 zpSend 的 M.stZ 路） */
  }
  function xfTick(t) {   /* 主路每個 time-pos：在 B 溶接附近就把 B 現在的構圖送 M2（播放中一路跟、暫停／拖動送一次） */
    if (!M.xfKey || !M.xf2) return; const L = LO();
    for (let i = 1; i < L.length; i++) { const o = L[i]; if (xfMode(L, i) !== 'B' || t < o.t - 1.2 || t > o.t + o.ov + 0.15) continue;
      const v = xfZP(o.c, clamp(t - o.t, 0, o.d)); if (!v) return; const key = o.c.id + ':' + v.join(','); if (key !== M.xfZk) { M.xfZk = key; M.store.call('mon_xf_zp', { v }); } return; }
  }
  function xfSoon() { if (M.xf2 && inEdl() && !M.xfTm) M.xfTm = setTimeout(xfSync, 40); }
  function luaSegsOf(segs) {   /* xf2s1：edlcrop.lua 的段表（主路 M.edl.segs；M2 給 xfPlan().segs）——g.crop／g.cstr 記在段上 */
    const st = M.store.story || [];
    const anySt = stOk() && st.some(c => cardOn(c) || cropSmall(c.crop));   /* compose：有拉伸段＝每段都帶 shader 參數 f（填滿段＝預設值），段界一起換 */
    return segs.map(g => { const s = st.find(c => c.id === g.id), m = s && M.store.media(s.media), vp = m && vpAsp(m, g.file), c0 = s && window.TLSHARED.KF.cropAt(s, 0), sg = vp && anySt ? stGeo(s, c0, vp) : null; g.crop = vp ? (sg ? segZPst(s, stZP(sg.tex, vp)) : segZP(s, cropZP(c0, vp))) : null; g.cstr = vp && !vp.asp ? (sg ? '' : cropStr(c0, vp)) : null; return { a: g.a, c: g.crop, f: anySt ? stObj(sg) : undefined, k: M.sk.loaded ? (M.sk.rows[g.id] != null ? M.sk.rows[g.id] : -1) : undefined }; });   /* 磨皮 BETA：k＝這段的 sk_row（shader 沒載＝不送） */   /* kacha-56：Lua 進段時套的構圖＝關鍵影格 t=0 的值；P4：值是 video-zoom,pan-x,pan-y（含動態 p＝0） */
  }
  function edlEnter(g) {   // EDL 播進下一段：目前片段、構圖、速度、選取跟著換（不重載）
    const G = M.edl.segs, prev = G.find(q => q.id === M.cur), s = (M.store.story || []).find(c => c.id === g.id);
    M.cur = g.id; M.curMedia = s ? M.store.media(s.media) : null;
    if (g.cv) { M.cvSp = cvRate(g.cv, g.in_s); mpv('set_property', 'speed', M.cvSp * (M.speedNow || 1)); } else if (!prev || prev.sp !== g.sp || prev.cv || M.cvSp != null) { M.cvSp = null; mpv('set_property', 'speed', g.sp * (M.speedNow || 1)); }   /* ④ 變速曲線：進段先用第一小段的速度，之後 time-pos 照位置換（cvTick） */
    if (!prev || prev.file !== g.file) { const old = M.vp; if (M.vpc[g.file]) M.vp = M.vpc[g.file]; else { M.vp = vpAsp(M.curMedia, g.file); if (!M.vp) { M.lastCrop = ''; M.crZ = null; M.crKey = ''; M.st = null; M.stZ = null; shSend(); zpSend(); } edlVP(M.loadSeq, g, old); } }   /* 不同檔、沒播過：原檔先用中繼資料尺寸裁（不閃全畫面），edlVP 拿到真的再校正；完全不知道尺寸才先不裁（舊尺寸的裁切框可能超出新畫面） */
    if (M.lua && g.crop && M.vp) M.zpV = g.crop.split(',').map(Number);   /* edlcrop.lua 已在段界寫好 video-zoom／pan（P4）：記成目前值，下面 applyCrop／kbUpdate 只補差的 */
    if (s) applyCrop(M.store.kfCrop(s));
    shSend();   /* fx86：換段＝可能換了旋轉中繼資料（kg_fx／kg_fy） */
    if (M.mode === 'clip' && s && (M.store.sel || {}).id !== g.id && !((M.store.sel || {}).kind && M.store.sel.kind !== 'story')) M.store.select('story', g.id);
    updLabel(); drawPad(); storyLoop();
  }
  /* 構圖即時套到 mpv：video-crop＝存檔座標的像素矩形 */
  function applyCrop(crop, kf) {
    if ((M.mode !== 'clip' && !inEdl()) || !M.vp || !M.curMedia || M.cur == null) return;
    { const s = curClip(), sg = s && stOk() ? stGeo(s, crop, M.vp) : null; if (sg) return stApply(s, sg, kf); if (M.st) stOff();   /* compose：卡片／完整＝拉伸路徑 */
      if (s && cardOn(s) && !stOk() && !inEdl()) { const f = cardVals(s), rot = M.vp.rotate || 0, r = toStored({ x: f.x, y: f.y, w: f.w, h: f.h }, rot), ev = v => Math.max(0, Math.floor(v / 2) * 2), w = Math.max(2, ev(r.w * M.vp.w)), hh = Math.max(2, ev(r.h * M.vp.h)), v = w + 'x' + hh + '+' + ev(clamp(r.x * M.vp.w, 0, M.vp.w - w)) + '+' + ev(clamp(r.y * M.vp.h, 0, M.vp.h - hh));
        smallOff(); if (v !== M.lastCrop) { M.lastCrop = v; mpv('set_property', 'video-crop', v); } return; } }   /* 沒有 shader／video-scale（win87 退回 gpu）：片段畫面只顯示卡片範圍（mpv 自己留黑邊、不變形）；④ 整支影片也一樣（沒有預覽檔了） */
    const v = cropStr(crop, M.vp);
    if (inEdl()) {   /* P4：EDL 上用 video-zoom／pan 擺構圖（不碰 video-crop＝不 reconfig、不停格）；M.lastCrop 照樣記裁切字串（狀態／測試看） */
      const zp = cropZP(crop, M.vp), k = zp.map(x => x.toFixed(5)).join();  smallOff(); if (M.zr) { M.zr = null; shSend(); }   /* fx86：EDL 上縮小＝mpv 縮、留邊黑（④ 起整支影片也是這樣：沒有 shader／video-scale 時就是近似畫面） */ if (v === M.lastCrop && k === M.crKey) return; M.lastCrop = v; M.crKey = k; M.crZ = zp;
      if (kf) { (M.kfLog = M.kfLog || []).push(performance.now()); if (M.kfLog.length > 800) M.kfLog.shift(); }
      Promise.resolve(kbUpdate()).then(() => { M.cropAck = performance.now(); }, () => {});   /* kbUpdate＝這段的動態一起算（段界剛換段時 M.kbZ 還是上一段的）再 zpSend */
      if (M.lua && !kf) { const k2 = M.edl.segs.findIndex(q => q.id === M.cur), s = curClip(); if (k2 >= 0 && s) { const c = segZP(s, zp); M.edl.segs[k2].crop = c; M.edl.segs[k2].cstr = v; mpv('script-message-to', 'edlcrop', 'crop', String(k2), c); } }   /* 播放中改構圖：段表跟著改（下次播到這段用新的） */
      return;
    }
    if (cropSmall(crop) && M.kcOk) {   /* win87：shader 沒載入＝走下面一般裁切（不撐，免得變形）。fx86：zoom <1（框比來源大）＝video-crop 只裁看得到的那塊、video-aspect-override 撐成 9:16 蓋滿監視器（OUTPUT 貼圖＝整個畫布），
                               kgrot.glsl 再把它縮回 kz 範圍、範圍外畫背景（mpv 自己縮的話留邊是 mpv 塗黑，shader 碰不到） */
      M.zr = zbgRect(crop, M.vp); shSend();
      { const a = smallAR(M.vp, v); if (M.crSmall !== a) { M.crSmall = a; mpv('set_property', 'video-aspect-override', a); } }
      if (v === M.lastCrop) return; M.lastCrop = v;
      Promise.resolve(mpv('set_property', 'video-crop', v)).then(() => { M.cropAck = performance.now(); }, () => {}); return;
    }
    if (M.crSmall) { smallOff(); M.lastCrop = ''; }
    if (M.zr) { M.zr = null; shSend(); }
    if (v === M.lastCrop) return; M.lastCrop = v; if (kf) { (M.kfLog = M.kfLog || []).push(performance.now()); if (M.kfLog.length > 800) M.kfLog.shift(); }   /* 測試量更新率用 */
    Promise.resolve(mpv('set_property', 'video-crop', v)).then(() => { M.cropAck = performance.now(); }, () => {});
  }
  /* fx86：zoom <1？以及來源（旋轉校正後）在 9:16 畫布上的範圍（畫布比例 x0,y0,x1,y1）給 kgrot.glsl 畫背景（kz_*）。動態（Ken Burns）／轉場的縮放不算進來 */
  /* video-aspect-override＝整張（轉正前）的顯示比例，裁切後保留像素比例 → 要讓裁出來那塊（cs＝video-crop 字串 WxH+x+y）顯示成 9:16：
     整張比例＝目標 ×（裁高／裁寬）×（整張寬／高）；直拍（rotate 90／270）轉正前的目標是 16:9 */
  function smallAR(vp, cs) { const m = /^(\d+)x(\d+)/.exec(cs || '') || [0, vp.w, vp.h], t = ((Number(vp && vp.rotate) || 0) % 180) ? 1 / AR : AR; return (t * (+m[2] / +m[1]) * (vp.w / vp.h)).toFixed(6); }
  function smallOff() { if (M.crSmall) { M.crSmall = false; mpv('set_property', 'video-aspect-override', '-1'); } }
  function cropSmall(crop) { return (Number((crop || {}).zoom) || 1) < 0.9999; }
  /* ---------- compose 拉伸路徑（卡片、完整共用）----------
     mpv 不裁切（video-crop 空＝不 reconfig）：video-scale-x／y＋video-pan 把「要擺的那塊」tex（來源顯示座標的比例 x,y,w,h）拉滿整個監視器視窗，
     kgrot.glsl 再把它縮回畫布上的 kz 範圍（視窗比例），範圍外畫背景（那塊放大蓋滿、模糊＋壓暗＝輸出同公式）＋卡片圓角／陰影。
     全部是 VO 選項＋glsl-shader-opts：拖動中每格送一次，不換檔、不 reconfig。「選範圍」時 tex＝整張來源、ks＝範圍（框外露出 kf_gh）。
     stOk()＝kgrot.glsl 有載入（gpu-next）且 mpv 有 video-scale-x；不行＝監視器近似（④ 前是整支預覽檔）。 */
  const stOk = () => !!(M.kcOk && M.scOk);
  const fmNum = (v, d) => (isFinite(+v) && v !== '' && v != null ? +v : d);
  function cardVals(s) {   /* 卡片數值（存檔＋拖動中的覆寫 M.fmLive） */
    const f = (s && s.frame) || {}, L = M.fmLive && s && M.fmLive.sid === s.id ? M.fmLive : {}, g = k => fmNum(L[k] != null ? L[k] : f[k], CARD_DEF[k]);
    return { x: g('x'), y: g('y'), w: g('w'), h: g('h'), width: g('width'), cy: g('cy'), radius: g('radius') };
  }
  const CARD_DEF = { x: 0.1, y: 0.1, w: 0.8, h: 0.8, width: 0.88, cy: 0.45, radius: 36 };
  function dispWH(s, vp) { const m = (s && M.store.media(s.media)) || {}; if (vp && vp.w) { const r = ((Number(vp.rotate) || 0) % 360 + 360) % 360; return r % 180 ? [vp.h, vp.w] : [vp.w, vp.h]; } return [+(m.disp_w || m.w) || 1920, +(m.disp_h || m.h) || 1080]; }
  function cardGeo(s, f, vp) {   /* ＝reel_render.frame_geo（畫布 1080×1920）：範圍等比縮到卡片寬 width×1080（高上限 62%），水平置中、中心 y＝cy */
    const [dw, dh] = dispWH(s, vp), fx = clamp(f.x, 0, 0.98), fy = clamp(f.y, 0, 0.98), fw = Math.min(1 - fx, Math.max(0.02, f.w)), fh = Math.min(1 - fy, Math.max(0.02, f.h));
    const asp = (dw * fw) / Math.max(1, dh * fh); let cw = BW * clamp(f.width, 0.5, 1), ch = cw / asp; if (ch > BH * 0.62) { ch = BH * 0.62; cw = ch * asp; }
    cw = Math.max(2, Math.floor(cw / 2) * 2); ch = Math.max(2, Math.floor(ch / 2) * 2);
    const px = Math.floor((BW - cw) / 2 / 2) * 2, py = Math.floor(Math.min(BH - ch, Math.max(0, clamp(f.cy, 0, 1) * BH - ch / 2)) / 2) * 2;
    return { fx, fy, fw, fh, cw, ch, px, py, dw, dh, rad: Math.min(clamp(f.radius, 0, 200), cw / 2, ch / 2) };
  }
  function pickLay(s, f, vp) {   /* 選範圍：整張來源在畫布上的位置（範圍剛好落在卡片上）；拖的期間固定（M.pk.lay），放手才重排 */
    const g = cardGeo(s, f, vp), sw = g.cw / g.fw, sh = g.ch / g.fh; return { L: g.px - g.fx * sw, T: g.py - g.fy * sh, W: sw, H: sh, g };
  }
  function stGeo(s, crop, vp) {   /* 回 null（填滿）或 {tex, kz（視窗比例）, ks, r, sh, gh, kind, cv（畫布 px 範圍，給變形框）} */
    if (!s) return null; const gg = simGeom(), W = c => [(c[0] + gg.ox) / gg.rx, (c[1] + gg.oy) / gg.ry, (c[2] + gg.ox) / gg.rx, (c[3] + gg.oy) / gg.ry].map(x => +x.toFixed(5));
    const pk = M.pk && M.pk.sid === s.id ? M.pk : null;
    if (cardOn(s) || pk) {
      if (pk) { const f = pk.f, lay = pk.lay || pickLay(s, Object.assign({}, cardVals(s), f), vp), cv = [lay.L + f.x * lay.W, lay.T + f.y * lay.H, lay.L + (f.x + f.w) * lay.W, lay.T + (f.y + f.h) * lay.H], g = lay.g;
        return { kind: 'pick', tex: [0, 0, 1, 1], kz: W(cv), ks: [f.x, f.y, f.x + f.w, f.y + f.h].map(x => +x.toFixed(5)), r: +(g.rad / gg.ry).toFixed(5), sh: 1, gh: 0.34, cv }; }
      const g = cardGeo(s, cardVals(s), vp), cv = [g.px, g.py, g.px + g.cw, g.py + g.ch];
      return { kind: 'card', tex: [g.fx, g.fy, g.fw, g.fh], kz: W(cv), ks: [0, 0, 1, 1], r: +(g.rad / gg.ry).toFixed(5), sh: 1, gh: 0, cv };
    }
    if (!cropSmall(crop)) return null;
    const [dw, dh] = dispWH(s, vp), r = cropRect(dw, dh, crop), vx0 = Math.max(0, r.x), vy0 = Math.max(0, r.y), vx1 = Math.min(1, r.x + r.w), vy1 = Math.min(1, r.y + r.h);   /* ＝reel_render.zoom_small：vis＝看得到的來源、fg＝它在畫布上的位置 */
    const cv = [(vx0 - r.x) / r.w * BW, (vy0 - r.y) / r.h * BH, (vx1 - r.x) / r.w * BW, (vy1 - r.y) / r.h * BH];
    return { kind: 'full', tex: [vx0, vy0, vx1 - vx0, vy1 - vy0], kz: W(cv), ks: [0, 0, 1, 1], r: 0, sh: 0, gh: 0, cv };
  }
  function stZP(tex, vp) {   /* tex 拉滿視窗的 [zoom, pan-x, pan-y, 寬比, 高比, scale-x, scale-y]（mpv aspect.c：顯示大小＝fit×2^zoom×scale；pan 單位＝放大後整張） */
    const gg = simGeom(), A = gg.rx / gg.ry, rot = ((Number(vp && vp.rotate) || 0) % 360 + 360) % 360, dw = vp ? (rot % 180 ? vp.h : vp.w) : 16, dh = vp ? (rot % 180 ? vp.w : vp.h) : 9, a = dw / dh;
    const fw = a > A ? 1 : a / A, fh = a > A ? A / a : 1, w = Math.max(0.005, tex[2]), hh = Math.max(0.005, tex[3]);
    return [0, 0.5 - (tex[0] + w / 2), 0.5 - (tex[1] + hh / 2), w, hh, 1 / (w * fw), 1 / (hh * fh)];
  }
  function stObj(sg) {   /* shader 參數（卡片段給 edlcrop.lua；沒有＝預設值） */
    const kz = sg ? sg.kz : [0, 0, 1, 1], ks = sg ? sg.ks : [0, 0, 1, 1];
    return { kz_x0: kz[0], kz_y0: kz[1], kz_x1: kz[2], kz_y1: kz[3], ks_x0: ks[0], ks_y0: ks[1], ks_x1: ks[2], ks_y1: ks[3], kf_r: sg ? sg.r : 0, kf_sh: sg ? sg.sh : 0, kf_gh: sg ? sg.gh : 0 };
  }
  function stApply(s, sg, kf) {
    smallOff(); M.zr = null; M.crZ = null; M.crKey = '';
    if (!inEdl() && M.lastCrop !== '') { M.lastCrop = ''; mpv('set_property', 'video-crop', ''); }   /* 片段畫面從填滿換過來：拿掉裁切（只有換擺法這一次 reconfig） */
    if (inEdl()) M.lastCrop = '';
    M.st = sg; M.stZ = stZP(sg.tex, M.vp); shSend();
    if (kf) { (M.kfLog = M.kfLog || []).push(performance.now()); if (M.kfLog.length > 800) M.kfLog.shift(); }
    Promise.resolve(kbUpdate()).then(() => { M.cropAck = performance.now(); }, () => {});
    if (M.lua && !kf && inEdl() && M.edl) { const k2 = M.edl.segs.findIndex(q => q.id === M.cur); if (k2 >= 0) { const c = segZPst(s, M.stZ); M.edl.segs[k2].crop = c; M.edl.segs[k2].cstr = ''; mpv('script-message-to', 'edlcrop', 'crop', String(k2), c, JSON.stringify(stObj(sg))); } }   /* 播放中改：段表跟著改 */
  }
  function stOff() { M.st = null; M.stZ = null; shSend(); zpSend(); }
  function zbgRect(crop, vp) {
    const rot = ((Number(vp.rotate) || 0) % 360 + 360) % 360, dw = rot % 180 ? vp.h : vp.w, dh = rot % 180 ? vp.w : vp.h, r = cropRect(dw, dh, crop);
    return [-r.x / r.w, -r.y / r.h, (1 - r.x) / r.w, (1 - r.y) / r.h].map(x => +clamp(x, 0, 1).toFixed(5));
  }
  function cropStr(crop, vp) {
    const rot = vp.rotate || 0;
    const dw = rot % 180 ? vp.h : vp.w, dh = rot % 180 ? vp.w : vp.h;   // 旋轉後的畫面大小（用實際載入的檔：proxy 解析度可能不同）
    const r0 = cropRect(dw, dh, crop), x0 = Math.max(0, r0.x), y0 = Math.max(0, r0.y);   /* fx86：zoom <1＝只裁看得到的那塊 */
    const r = toStored({ x: x0, y: y0, w: Math.min(1, r0.x + r0.w) - x0, h: Math.min(1, r0.y + r0.h) - y0 }, rot);
    /* 起點與寬高取偶數：奇數 x 在 4:2:0 畫面上 mpv 的 mp_image_crop 會 assert 讓整個 App 閃退（screenshot-to-file 時重現，R4 F-SIM） */
    const ev = v => Math.max(0, Math.floor(v / 2) * 2);
    const w = Math.max(2, ev(Math.round(r.w * vp.w))), hh = Math.max(2, ev(Math.round(r.h * vp.h)));
    const x = ev(clamp(Math.round(r.x * vp.w), 0, vp.w - w)), y = ev(clamp(Math.round(r.y * vp.h), 0, vp.h - hh));
    return w + 'x' + hh + '+' + x + '+' + y;
  }
  /* P4：EDL 播放的構圖改用 video-zoom／video-pan，不用 video-crop。video-crop 是畫面參數（mpv options.c UPDATE_IMGPAR）：每改一次，
     video.c 的 mp_image_params_static_equal 就不相等 → 等目前這格播完、整個 VO reconfig（重建貼圖）＝停格一格以上（鎖屏下每次 100～170ms）。
     段界換構圖（edlcrop.lua）、關鍵影格逐格縮放都會踩到。video-zoom／pan 只是 VO 選項（aspect.c src_dst_split_scaling），改了不 reconfig。
     換算：整張來源（旋轉後）先 fit 進 9:16 視窗，再放大 2^z 讓裁切框剛好填滿；平移＝0.5－裁切框中心（單位是放大後的整張畫面，跟 z 無關）。
     回傳 [z, pan-x, pan-y, 框寬比, 框高比]（後兩個給動態／轉場的平移換單位：它們原本是「裁切後畫面」的比例） */
  function cropZP(crop, vp) {
    const rot = ((Number(vp.rotate) || 0) % 360 + 360) % 360, dw = rot % 180 ? vp.h : vp.w, dh = rot % 180 ? vp.w : vp.h;
    const r = cropRect(dw, dh, crop), k = Math.min(AR * dh / dw, 1);
    return [Math.log2(1 / (r.h * k)), 0.5 - (r.x + r.w / 2), 0.5 - (r.y + r.h / 2), r.w, r.h];
  }
  /* 段表給 edlcrop.lua 的值＝進段第一格的 video-zoom,pan-x,pan-y（構圖＋動態 p＝0；Lua 在段界直接寫，App 收到 time-pos 再接手） */
  function segZP(s, zp) { const k = kbVals(kbOf(s), 0); return [zp[0] + k[0], zp[1] + k[1] * zp[3], zp[2] + k[2] * zp[4], 1, 1].map(x => +x.toFixed(4)).join(','); }
  function segZPst(s, z) { const k = kbVals(kbOf(s), 0); return [z[0] + k[0], z[1] + k[1] * z[3], z[2] + k[2] * z[4], z[5], z[6]].map(x => +x.toFixed(5)).join(','); }   /* compose：拉伸段＝zoom,pan-x,pan-y,scale-x,scale-y */
  let cropTimer = 0, cropPending = null;
  function liveCrop(crop) { cropPending = crop; co('crop', () => applyCrop(cropPending)); }   /* 2026-11-15 作者：拖構圖不順——原本 33ms 計時器實測每秒只更新約 20 次；改成每個畫面一次（mpv 往返 <1ms）；P2a：第一下不等 rAF（co） */   /* 2026-11-15 作者：拖構圖不順——原本 33ms 計時器實測每秒只更新約 20 次；改成每個畫面一次（mpv 往返 <1ms） */

  /* ④：整支影片只有 EDL 一種畫面（不再做／換 reel_preview.mp4）。enter＝剛進整支影片（換模式、重載、開頁）；force＝重建 EDL（「更新」鈕）。
     EDL 不能用：照片替身還在做＝等（stillDone 好了再載）；素材缺檔等＝先顯示原始片段（liveFallback，狀態列可重試）。 */
  async function loadStory(force, enter) {
    if (edlOk()) {
      if (!force && !inEdl() && M.edlPend && M.edlPend.sig === edlSig()) { await M.edlPend.p; updStatus(); return; }   /* 同一條 EDL 正在載：等它，不再送一次 loadfile（mpv 忙時一直重送＝loadSeq 一直被搶、M.file 永遠設不上、無限重載） */
      if (!inEdl() || force) await edlPlay({ pause: M.paused, rebuild: !!force });
      else if (M.edl.sig !== edlSig()) await edlRefresh();
      else { audSync(); updLabel(); drawPad(); }
      updStatus(); return;
    }
    if (stillPrep() && edlOk(true)) { if (!M.file) setMsg(LC.t('reel.mon.s.loadStory.01')); updStatus(); return; }   /* W2：只差照片替身（背景在做，約 0.6 秒）：不蓋畫面，stillDone 做好就換成 EDL */
    if (!(M.store.story || []).length) { showEmpty(); return; }
    if (M.mode === 'story') return liveFallback();
  }
  /* 成片的「循環」＝循環目前這段（故事秒換成檔案秒：預覽檔＝故事秒、EDL＝edlPos）；loadfile 的 per-file ab-loop 會還原，換檔後要重設 */
  function storyLoop() {
    if (M.mode !== 'story' || !M.file) return;
    const o = M.loop ? LO().find(x => x.c.id === M.cur) : null;
    if (!o) { mpv('set_property', 'ab-loop-a', 'no'); mpv('set_property', 'ab-loop-b', 'no'); return; }
    if (inEdl()) {   /* 用這段自己的 EDL 區間（g.a～g.a+g.len）：溶接轉場讓 o.t+o.d 落進下一段，edlPos(clipAt) 會把出點換到下一段（第一段循環播過頭就是這個） */
      const g = M.edl.segs.find(q => q.id === M.cur); if (!g) return;
      mpv('set_property', 'ab-loop-a', g.a.toFixed(3)); mpv('set_property', 'ab-loop-b', (g.a + Math.max(0.05, g.len - 0.02 * (g.cv ? cvRate(g.cv, g.in_s + g.len - 0.001) : g.sp))).toFixed(3)); return;   /* ④：溶接在中點切開後 g.len 就是這段實際播的那塊 */
    }
    const f = x => x.toFixed(3);
    mpv('set_property', 'ab-loop-a', f(o.t)); mpv('set_property', 'ab-loop-b', f(o.t + Math.max(0.05, o.d - 0.02)));
  }
  /* ---------- 即時畫面（2026-11-15 作者：只留一個畫面，在成片裡直接調字幕與構圖、調完自動重算）：
     使用者只看成片。拖構圖／縮放／置中／對臉、在監視器拖字幕、時間軸拖邊緣時，播的是燒好字幕的預覽檔（拖了畫面不會動）→
     暫時換成「即時畫面」＝內部的 clip 路徑（單段素材＋video-crop＋字幕疊圖），停手 0.8 秒自動回成片（重做預覽）。
     M.liveEdit：true＝調整中（停手自動回）；'media'＝看素材庫的素材（選時間軸片段／點時間軸／故事改了才回）；'fail'＝預覽失敗先看原始片段（改了東西再試，或按「更新成片」）。
     成片正用 EDL 墊著（預覽還在做）時不用換：EDL 本來就是原始素材，構圖與字幕直接即時套 ---------- */
  let liveT = 0;
  function viewMode(mode) { if (M.store.setView) M.store.setView({ mode }); else if (M.store.view.mode !== mode) { M.store.view.mode = mode; M.store.emit('view', M.store.view); } }
  function liveEnter(s, src, kind) {
    if (M.mode !== 'story' || !s) return null;
    clearTimeout(liveT); M.liveEdit = kind || true; M.mode = 'clip'; M.file = ''; viewMode('clip');   /* M.file 先清：舊檔（EDL）還在送的 time-pos 不能再換段／改選取 */
    const p = loadClip(s, src == null ? null : src); M.liveLoad = p; const done = () => { if (M.liveLoad === p) M.liveLoad = null; }; p.then(done, done); return p;
  }
  function liveIdle(ms) {
    clearTimeout(liveT); if (!M.liveEdit || M.liveEdit === 'media') return;
    liveT = setTimeout(() => {
      if (!M.liveEdit || M.liveEdit === 'media' || M.mode !== 'clip') return;
      if (M.drag || M.capLive || M.peek || M.peekLoad || M.liveLoad) return liveIdle(400);
      if (!edlOk() && stillPrep() && edlOk(true)) return liveIdle(400);   /* W2：照片替身還在做：等它 */
      if (!edlOk()) { M.liveEdit = 'fail'; updStatus(); return; }   /* ④：EDL 不能用（素材缺檔等）＝留在原始片段，狀態列可重試 */
      setMode('story');
    }, ms || 800);
  }
  function edlMiss() { return (M.store.story || []).map(s => M.store.media(s.media)).filter(m => !m || !(m.kind === 'video' ? (m.proxy || m.abs) : m.kind === 'image' && M.stills[m.id] && M.stills[m.id].file)).map(m => (m && (m.name || m.rel || m.id)) || '?').filter((x, i, a) => a.indexOf(x) === i).slice(0, 3).join(LC.t('reel.x.mon.003')); }   /* EDL 放不了的素材（狀態列提示） */
  function liveFallback() {
    const t = M.store.view.t || 0, c = clipAt(t); if (!c) return;
    liveEnter(c.s, c.s.in_s + (t - c.a) * (c.s.speed || 1), 'fail'); updStatus();
  }

  /* ---------- 模式／選取 ---------- */
  function setMode(mode) {
    mode = mode === 'story' || M.rec ? 'story' : 'clip';   /* A1：錄製中一律整支（story） */
    const v = M.store.view; const changed = M.mode !== mode; M.mode = mode; M.liveEdit = false; clearTimeout(liveT); if (mode === 'story') { M.lv = null; kbUpdate(); applyGain(); }   /* 外部指定模式（測試、AI 回合）＝不是即時畫面，不自動切回 */
    if (v.mode !== mode) viewMode(mode); srcUI();
    if (!changed && M.file) return;
    if (mode === 'story') return loadStory(false, true);
    else { const s = curClip() || selClip() || (clipAt(v.t || 0) || {}).s; if (s) loadClip(s, M.pos && M.cur === s.id ? M.pos : null); else showEmpty(); }
  }
  function selClip() { const sel = M.store.sel || {}; return sel.kind === 'story' ? (M.store.story || []).find(s => s.id === sel.id) : null; }
  function showEmpty() { M.cur = null; M.curMedia = null; M.file = ''; ++M.loadSeq; mpv('stop'); simUpdate(); setMsg((M.store.story || []).length ? LC.t('reel.mon.s.showEmpty.01') : LC.t('reel.mon.s.renderStory.01')); updLabel(); drawPad(); }
  const storyKey = () => JSON.stringify([(M.store.story || []).map(s => s.id), storySig()]);   /* F9：進素材預覽那一刻的故事內容；晚到的重載（按＋後背景存檔回來）內容沒變就不踢回整支 */
  function onSelect() {
    const sel = M.store.sel || {};
    if (sel.kind === 'story') {
      const s = (M.store.story || []).find(x => x.id === sel.id); if (!s) return;
      if (M.liveEdit === 'media') { const t = visStart(s.id) + 0.5 / fps(); M.lastEmit = t; if (M.store.setTime) M.store.setTime(t); else M.store.view.t = t; M.selWant = { t, id: s.id, until: performance.now() + 2000 }; setMode('story'); M.cur = s.id; updLabel(); drawPad(); return; }   /* 看素材中點時間軸片段：回成片、跳到這段開頭 */
      if (M.mode === 'story') { const t = visStart(s.id) + 0.5 / fps(); M.lastEmit = t; if (M.store.setTime) M.store.setTime(t); else M.store.view.t = t; M.selWant = { t, id: s.id, until: performance.now() + 2000 }; seekStory(t); M.cur = s.id; updLabel(); drawPad(); storyLoop(); return; }   // 成片模式：跳到這段開頭，構圖墊跟著換；kacha-58：播放頭（view.t）也一起設好——故事剛改（預覽過期、800ms 後重載 EDL）時重載是從 view.t 開始，只 seek mpv 會被重載蓋回原位，監視器／構圖墊停在別段
      const ps = M.pendingSeek; M.pendingSeek = null;
      if (M.cur === s.id && M.file) { drawPad(); return; }
      if (inEdl() && !M.paused) { const g = M.edl.segs.find(q => q.id === s.id); if (g) { mpv('seek', (g.a + clamp((ps != null ? ps : s.in_s) - g.in_s, 0, g.len - 0.001)).toFixed(3), 'absolute+exact'); return; } }   /* 連續播放中點別段：同一條 EDL 裡跳過去，不重載 */
      loadClip(s, ps);
    } else if (sel.kind === 'media') {
      const m = M.store.media(sel.id); if (!m || M.rec) return;   /* A1：錄製中不進素材預覽 */
      clearTimeout(liveT); M.liveEdit = 'media'; M.srcKey = storyKey(); if (M.mode === 'story') { M.mode = 'clip'; viewMode('clip'); }   /* W6：片段畫面下點素材也一樣進素材預覽（退出一律回整支影片） */   /* 點素材庫＝看那支素材（只有一個畫面：暫時換成素材，選回時間軸就回成片） */
      loadMedia(m);
    }
  }
  /* 成片模式下改了故事／旁白／音樂（2026-11-15 作者：旁白移走後聲音還在原本的時間）：停手 0.8 秒照新故事更新 EDL（聲音軌位置變了才 loadfile，只改音量＝audSync）。拖曳構圖中不做 */
  let staleT = 0;
  function staleRefresh() { clearTimeout(staleT); staleT = setTimeout(() => {
    if (M.mode !== 'story' || M.drag || M.capLive || M.gzLive || M.peek) return;
    loadStory(false, false);
  }, 800); }
  function afterEdit() { if (M.mode === 'story') staleRefresh(); else liveIdle(); }
  function onStory() {
    stillPrep();   /* W2：新加的照片先在背景做 EDL 替身 */
    M.lv = null; if (!M.drag && !M.gzLive) M.live = null;   /* kacha-54：故事改了（含復原）＝即時構圖作廢，下面照存檔值重送 */   /* 放開寫進故事了：右欄拖滑桿的即時覆寫值不用了 */
    if (M.mode === 'story') { if (inEdl()) { if (M.edl.sig !== edlSig()) edlRefresh(); else audSync(); applyGain(); kbUpdate(); colorUpdate(); kfUpdate(); const s = curClip(); if (s && !M.drag && !M.gzLive) applyCrop(M.store.kfCrop(s)); } updStatus(); drawPad(); staleRefresh(); return; }   /* P2a：EDL 上直接照新故事套（不換檔） */   // 成片過期：狀態列提示；停手 0.8 秒後自動重做（「更新成片」鈕仍可手動）
    if (M.liveEdit === 'media' && !(M.recBack > performance.now())) { if (M.srcKey != null && M.srcKey === storyKey()) { updStatus(); return; } setMode('story'); return; }   /* 看素材時故事「內容真的變了」（例如拖進時間軸、復原）：回成片；F9：晚到的重載內容沒變（含剛按＋加的那段）＝只更新狀態列，不切模式 */
    if (M.liveEdit) liveIdle();
    if (inEdl()) {   /* 連續播放中故事改了：播放中照新故事重建 EDL（保留位置），暫停中回單段載入 */
      const s = curClip();
      if (M.edl.sig !== edlSig()) { if (!M.paused && edlOk()) { edlPlay({ rebuild: true }); return; } if (s) loadClip(s, M.pos); else showEmpty(); return; }
      audSync(); if (s && !M.drag) applyCrop(M.store.kfCrop(s)); drawPad(); updLabel(); return;
    }
    const s = curClip();
    if (!s) { if (M.cur != null) showEmpty(); return; }
    if (M.curMedia && s.media !== M.curMedia.id) { loadClip(s); return; }
    const p = M.curIn;
    M.lv = null;   /* 放開寫進故事了：即時覆寫值不用了 */
    if (p && p[0] === s.in_s && p[1] === s.out_s && p[3] === srcOf(s) && p[2] !== (s.speed || 1)) { p[2] = s.speed || 1; mpv('set_property', 'speed', p[2] * (M.speedNow || 1)); }   // kacha-49：只改速度＝直接換播放速度，不重載（即時）
    else if (p && (p[0] !== s.in_s || p[1] !== s.out_s || p[2] !== (s.speed || 1) || p[3] !== srcOf(s))) { loadClip(s, M.pos); return; }   // 入出點／聲音來源改了：重載（保留位置）
    applyMute(); applyGain(); kbUpdate(); if (!M.drag) applyCrop(M.store.kfCrop(s)); drawPad(); updLabel();
  }

  /* ---------- 播放 ---------- */
  function seekStory(t) {
    t = clamp(t, 0, Math.max(0, storyTotal() - 0.02));
    if (M.mode === 'story') { if (M.file) seekTo(t); return; }
    const c = clipAt(t); if (!c) return;
    const src = c.s.in_s + (t - c.a) * (c.s.speed || 1);
    if (c.s.id === M.cur) seekTo(src);
    else if ((M.store.sel || {}).kind && M.store.sel.kind !== 'story') loadClip(c.s, src);   /* redrest：選著字卡等別的東西＝直接換段，不把選取換成片段 */
    else { M.pendingSeek = src; M.store.select('story', c.s.id); }
  }
  async function togglePlay() {
    if (srcOn()) { if (!M.file) return; if (M.paused && M.srcDur && M.pos >= M.srcDur - 0.05) await seekTo(0); mpv('set_property', 'pause', !M.paused); return; }   /* W6：素材預覽中只播這支素材（不接故事 EDL） */
    if (!M.file) { if (M.mode === 'story') return loadStory(false, true); const s = selClip() || (M.store.story || [])[0]; if (s) { M.store.select('story', s.id); } return; }
    if (M.paused && !M.loop && !M.peek && (M.mode === 'clip' || inEdl()) && edlOk() && (!inEdl() || M.edl.sig !== edlSig())) return edlPlay({});   /* 按播放＝整條故事從目前位置連續播（EDL） */
    if (M.paused && M.mode === 'clip' && !M.loop) { const s = curClip(), G = inEdl() ? M.edl.segs : null; if (s && M.pos >= s.out_s - 0.05 && (!G || G[G.length - 1].id === s.id)) await seekTo(s.in_s); }
    if (M.paused && M.mode === 'story') { const R = rngNow(), p = M.store.view.t || 0; if (R && (p < R.a - 1e-3 || p >= R.b - 0.05)) await seekTo(R.a); else if (!R && M.pos >= storyTotal() - 0.05) await seekTo(M.store.lead ? M.store.lead() : 0); }   /* reelgap：有輸出範圍＝從入點播到出點；沒有＝播完從第一段開頭重來 */
    mpv('set_property', 'pause', !M.paused);
  }
  function step(dir) {
    const st = M.store.story || []; if (!st.length) return;
    if (M.mode === 'clip') {
      let i = st.findIndex(s => s.id === M.cur);
      if (dir < 0 && i >= 0 && M.pos - st[i].in_s > 0.5) { seekTo(st[i].in_s); return; }   // 上一段：先回本段開頭（同 NLE 習慣）
      i = clamp((i < 0 ? 0 : i + dir), 0, st.length - 1); M.store.select('story', st[i].id);
    } else {
      const t = M.store.view.t || 0; const starts = LO().map(o => o.t);
      let k = starts.findIndex((x, i) => t >= x - 1e-3 && (i === starts.length - 1 || t < starts[i + 1] - 1e-3)); if (k < 0) k = 0;
      if (dir < 0) k = (t - starts[k] > 0.5) ? k : k - 1; else k = k + 1;
      k = clamp(k, 0, st.length - 1); if ((M.store.sel || {}).id === st[k].id) seekStory(starts[k] + 0.001); else M.store.select('story', st[k].id);   /* 選取會觸發 onSelect 跳到段首，不重複 seek */
    }
  }
  function clipBounds() { if (M.mode === 'story') return [0, Math.max(0, storyTotal() - 0.02)]; const s = curClip(); return s ? [s.in_s, Math.max(s.in_s, s.out_s - 0.02)] : [0, M.dur || 0]; }
  function frame(dir, unit) {
    if (!M.file) return; mpv('set_property', 'pause', true);
    if (unit === 'sec') { const [a, b] = clipBounds(); seekTo(clamp(M.pos + dir, a, b)); return; }
    if (dir > 0) { const [, b] = clipBounds(); if (M.pos < b) mpv('frame-step'); } else { const [a] = clipBounds(); if (M.pos > a + 0.001) mpv('frame-back-step'); }
  }
  /* 播放倍速（2026-11-07 作者：跟訪談同一套）：M.speedNow＝播放倍速（乘在片段本身的速度上）；速度鈕選單與 J K L 都改它，暫停不會歸 1（同訪談），K 才歸 1 */
  const spdBase = () => inEdl() ? (M.cvSp != null ? M.cvSp : (M.edl.segs.find(q => q.id === M.cur) || {}).sp || 1) : M.mode === 'clip' ? ((curClip() || {}).speed || 1) : 1;
  function cvTick(g) { const r = cvRate(g.cv, M.srcPos + (M.paused ? 0 : 0.5 / Math.max(1, fps()) * (M.cvSp || 1))); if (r !== M.cvSp) { M.cvSp = r; mpv('set_property', 'speed', r * (M.speedNow || 1)); } }   /* ④ 變速曲線：播到下一小段就換 mpv speed（提早半格：time-pos 到時那格已經在畫） */
  const pcOf = EX => EX && EX.conf && (M.speedNow || 1) === 1 ? 'no' : 'yes';   /* edl2 ②：有對時檔＝mpv 用重取樣變速（不保音高）才還原得回來；J／K／L 快轉（播放倍速≠1）切回保音高，那時變速段上的音樂會走音 */
  function setSpeed(v) { M.speedNow = v > 0 ? v : 1; mpv('set_property', 'speed', spdBase() * M.speedNow); if (inEdl() && M.edl.conf) mpv('set_property', 'file-local-options/audio-pitch-correction', pcOf(M.edl)); if (M.spd) M.spd.sync(); }
  function jkl(dir) {   // L：1×→2×→4×→8×；J：mpv 不能順暢倒播，改逐幀回退＋吐司；K（dir 0）＝停並歸 1×（tlshared.js jklNext，同訪談）
    if (!M.file) return;
    if (dir === 0) { setSpeed(1); mpv('set_property', 'pause', true); return; }
    const T = window.TLSHARED, ns = T.jklNext(M.paused ? 0 : (M.speedNow || 1), dir);
    if (ns < 0) { if (M.store.toast) M.store.toast(T.JKL_REV); mpv('set_property', 'pause', true); mpv('frame-back-step'); return; }
    setSpeed(ns); if (M.paused) togglePlay();
  }
  function seekEdge(end) { const [a, b] = clipBounds(); if (M.file) seekTo(end ? b : a); }
  function setVol(v) { M.vol = clamp(Math.round(v), 0, 130); E.vol.value = M.vol; if (E.vol2) E.vol2.value = M.vol; volTip(); M.volKey = ''; applyGain(); }
  function volTip() { if (E && E.volPop) E.volPop.tip(LC.t('reel.mon.s.volTip', { vol: M.vol + '' })); }   /* U1：音量數字收進喇叭鈕／拉桿的提示 */
  /* kacha-49：即時畫面（單段素材）時把這段的音量 dB 乘上去（成片預覽檔已經混好，不再乘）；拖右欄音量滑桿時用 M.lv.gain（還沒寫進故事） */
  const VOL_MAX = 400;   /* P2a：片段音量最多 +12 dB（100×10^(12/20)≈398）；mpv 預設 volume-max 130＝+2.3 dB 以上監視器聽不出差別（mount 時調高） */
  function gainDb() { if (M.mode !== 'clip' && !inEdl()) return 0; const s = curClip(), g = gainNow(s), b = inEdl() && M.edl.bake && s ? M.edl.bake[s.id] : null; return b == null ? g : g - b; }   /* ④：EDL 的 lavfi-complex 已烤進片段音量（audGraph bake）→ 只乘「現在－烤進去的」差值（拖音量、關鍵影格不必換 graph） */
  function gainNow(s) {   /* 這段現在的音量 dB：單段即時畫面、EDL 直接套；EDL 有 lavfi-complex 時由 gainDb 扣掉烤進去的值 */ if (!s) return 0; if (M.lv && M.lv.sid === s.id && M.lv.gain != null) return M.lv.gain; const KF = window.TLSHARED.KF; return KF.has(s, 'gain_db') ? KF.value('story', s, 'gain_db', kfClipT(s)) : (+s.gain_db || 0); }   /* kacha-56：音量關鍵影格（片段內秒數補間） */
  function kfClipT(s) { return Math.max(0, ((M.srcPos != null ? M.srcPos : s.in_s) - s.in_s) / (s.speed || 1)); }   /* 目前播放位置在片段內的秒數（時間軸秒，已除速度） */
  function kfUpdate() {   /* 構圖關鍵影格（kacha-56）：cx／cy／zoom 有關鍵影格就逐格補間套 video-crop（跟靜態同一條 applyCrop 路徑；M.lastCrop 一樣就不送指令） */
    if ((M.mode !== 'clip' && !inEdl()) || M.live || M.peek) return; const s = curClip(); if (!s || !s.kf) return; const KF = window.TLSHARED.KF;
    if (!(KF.has(s, 'cx') || KF.has(s, 'cy') || KF.has(s, 'zoom'))) return; const t = kfClipT(s), c = Object.assign({ cx: 0.5, cy: 0.5, zoom: 1 }, s.crop || {});
    applyCrop({ cx: KF.value('story', s, 'cx', t), cy: KF.value('story', s, 'cy', t), zoom: KF.value('story', s, 'zoom', t) }, true);
  }
  const FADE_K = { log: x => x <= 0 ? 0 : clamp(1 + 0.2 * Math.log10(x), 0, 1), exp: x => Math.exp(-11.512925464970227 * (1 - x)), hsin: x => (1 - Math.cos(x * Math.PI)) / 2, qsin: x => Math.sin(x * Math.PI / 2) };   /* ＝afade 曲線（audGraph AFC、timeline.js fadeK） */
  function fadeNow() {   /* 退路：EDL 沒開 lavfi、af 包絡也沒掛上時，片段淡入淡出用主音量乘（每個 time-pos 一階）。edl2 起正常路徑是 af 鏈（audGraph 的 af），這裡回 1 */
    if (!inEdl() || M.edl.lavfi || M.edl.af || M.tNow == null) return 1; const L = LO(), i = L.findIndex(o => o.c.id === M.cur); if (i < 0) return 1;
    const s = L[i].c, R0 = L[i].t, R1 = L[i + 1] ? L[i + 1].t : L[i].t + L[i].d, n = Math.max(0, R1 - R0), fi = Math.min(Math.max(0, +s.fade_in || 0), n), fo = Math.min(Math.max(0, +s.fade_out || 0), n), u = M.tNow;
    const k = (cv, x) => (FADE_K[cv] || (y => y))(clamp(x, 0, 1)); let f = 1;
    if (fi > 0 && u - R0 < fi) f *= k(s.fade_in_curve, (u - R0) / fi); if (fo > 0 && R1 - u < fo) f *= k(s.fade_out_curve, (R1 - u) / fo); return f;
  }
  function applyGain() { const v = clamp(Math.round(M.vol * Math.pow(10, (gainDb() + (M.recDb || 0)) / 20) * fadeNow() * 10) / 10, 0, VOL_MAX);   /* reaction：M.recDb＝錄 Reaction 時原片「小聲」（shell recDb） */ if (String(v) === M.volKey) return; M.volKey = String(v); mpv('set_property', 'volume', v); }
  /* 動態（Ken Burns）即時畫面：mpv video-zoom／video-pan 照進度 p 算（同 reel_render.geom：推近 z 1→1+A、拉遠反過來、左右上下移 z＝1+A 平移）；成片預覽檔已經做好動態＝歸零 */
  function kbOf(s) { if (!s) return null; const lv = M.lv && M.lv.sid === s.id && M.lv.kb; const k = lv || s.kb || {}; const mm = M.store.media(s.media) || M.curMedia, img = mm && mm.kind === 'image'; return { mode: k.mode || (img && !lv ? 'in' : 'none'), amount: k.amount != null ? +k.amount : 0.12 }; }
  function kbVals(k, p) {
    if (!k || k.mode === 'none') return [0, 0, 0]; const A = clamp(k.amount, 0, 1); let z = 1 + A, px = 0, py = 0;
    if (k.mode === 'in') z = 1 + A * p; else if (k.mode === 'out') z = 1 + A - A * p;
    else { const d = (z - 1) * (p - 0.5) / z; if (k.mode === 'left') px = d; else if (k.mode === 'right') px = -d; else if (k.mode === 'up') py = d; else if (k.mode === 'down') py = -d; }
    return [Math.log2(z), px, py];
  }
  function kbUpdate() {
    rotUpdate();
    let v = [0, 0, 0];
    if ((M.mode === 'clip' || inEdl()) && M.file) { const s = curClip(), k = kbOf(s);   /* EDL（整支連續播放）也照這段的進度即時做動態 */
      if (k && k.mode !== 'none') { let p;
        if (M.kbDemo && performance.now() < M.kbDemo.until && M.paused) { const ph = ((performance.now() - M.kbDemo.t0) / 1600) % 2; p = ph < 1 ? ph : 2 - ph; }   /* 暫停中選動態／拖強度：在這一格上來回示範 */
        else { const L = Math.max(0.001, s.out_s - s.in_s); p = clamp(((M.srcPos != null ? M.srcPos : s.in_s) - s.in_s) / L, 0, 1); }
        v = kbVals(k, p); } }
    try { kbDiag(); } catch (e) {}
    M.kbZ = v; return zpSend();
  }
  /* final88 診斷（作者實機遇過「動態沒作用」、測試重現不出）：整支影片播到有動態（kb）的段時，app.log 寫一行 `diag kb {…}`；每段（id＋mode＋amount）最多一次。
     欄位：sid、kb、fv＝frame.v、edl、lua、kbZ＝App 算的目標、zp0／zp1＝mpv video-zoom／pan-x／pan-y 前後兩次取樣（相隔 0.7 秒；播放中應該有變）。
     看 log 判斷哪一層：kb 沒寫進（kb.mode none）／mpv 屬性真的沒動（zp0＝zp1）。 */
  const kbDiagSeen = new Set();
  function kbDiag() {
    if (M.paused || M.mode !== 'story' || !M.file) return;
    const s = curClip(); if (!s) return; const k = kbOf(s); if (!k || k.mode === 'none') return;
    const key = s.id + '|' + k.mode + '|' + k.amount; if (kbDiagSeen.has(key)) return; kbDiagSeen.add(key); if (kbDiagSeen.size > 300) { kbDiagSeen.clear(); kbDiagSeen.add(key); }
    const snap = () => Promise.all(['video-zoom', 'video-pan-x', 'video-pan-y'].map(n => Promise.resolve(mpv('get_property', n)).then(v => v == null || typeof v === 'object' ? null : +(+v).toFixed(4), () => null)));
    const L = Math.max(0.001, s.out_s - s.in_s), o = { sid: s.id, kb: k, fv: s.frame && s.frame.v != null ? s.frame.v : null, edl: inEdl(), lua: !!M.lua, p: +clamp(((M.srcPos != null ? M.srcPos : s.in_s) - s.in_s) / L, 0, 1).toFixed(3), kbZ: (M.kbZ || []).map(x => +x.toFixed(4)), seq0: M.loadSeq };
    snap().then(a => setTimeout(() => snap().then(b => { o.zp0 = a; o.zp1 = b; const c1 = curClip() || {}; o.sid1 = c1.id; o.file1 = String(M.file || '').split(/[\\/]/).pop(); o.seq1 = M.loadSeq; o.p1 = c1.id === s.id ? +clamp(((M.srcPos != null ? M.srcPos : s.in_s) - s.in_s) / L, 0, 1).toFixed(3) : null; o.paused = !!M.paused; M.store.call('diag_log', { line: 'kb ' + JSON.stringify(o) }); }, () => {}), 700), () => {});
  }
  /* P2a：動態（kbUpdate）和轉場模擬（trUpdate）的 video-zoom／pan 合成一次寫（縮放 log2 相加＝相乘、位移相加），每個屬性只在值變了才送，不再兩邊互搶 */
  function zpSend() {
    const a = M.kbZ || [0, 0, 0], b = M.trZ || [0, 0, 0], c = M.stZ ? M.stZ : M.crZ && inEdl() ? M.crZ : [0, 0, 0, 1, 1], o = M.zpV || (M.zpV = [null, null, null, null, null]), P = [];   /* compose：拉伸段（卡片／完整，片段畫面與 EDL 都是）＝M.stZ，多送 video-scale-x／y */   /* W4：畫面框編輯中＝拖的時候整張來源（0）、沒在拖＝卡片成品（fmCard 的 zoom／pan） */   /* P4：EDL 上再加構圖（cropZP）；動態／轉場的平移是「裁切後畫面」的比例 → 乘框寬高比 */
    ['video-zoom', 'video-pan-x', 'video-pan-y'].forEach((n, i) => { const v = +(c[i] + (a[i] + b[i]) * (i ? c[i + 2] : 1)).toFixed(4); if (o[i] !== v) { o[i] = v; P.push(mpv('set_property', n, v)); } });
    if (M.scOk || (o[3] != null && o[3] !== 1) || (o[4] != null && o[4] !== 1)) [['video-scale-x', 5], ['video-scale-y', 6]].forEach(([n, j], i) => { const v = +(c.length > j && c === M.stZ ? c[j] : 1).toFixed(5); if (o[3 + i] !== v) { o[3 + i] = v; P.push(mpv('set_property', n, v)); } });
    return Promise.all(P);
  }
  function kbDemoRun() { if (M.kbRaf) return; const step = () => { M.kbRaf = 0; kbUpdate(); if (M.kbDemo && performance.now() < M.kbDemo.until) M.kbRaf = requestAnimationFrame(step); else { M.kbDemo = null; kbUpdate(); } }; M.kbRaf = requestAnimationFrame(step); }
  /* 右欄面板拖滑桿＝即時預覽（kacha-49）：成片預覽檔上先換成即時畫面（同一格），再套 M.lv；放開寫進故事後 onStory 清掉 M.lv */
  /* P2a（uxspec 2-3）：即時調整就地套——整支影片在 EDL 上＝完全不換檔（要調的片段不在播放頭：暫停中 EDL 裡跳過去）；
     EDL 還沒載好＝載同一格的 EDL（第一下換一次）；EDL 不能用（素材缺檔）才退回單段即時畫面（舊做法）。④：沒有預覽檔這條了 */
  function liveFor(sid) {
    const s = (M.store.story || []).find(x => x.id === sid); if (!s) return null;
    if (M.mode === 'story') {
      if (inEdl()) edlGo(s);
      else if (edlOk()) edlSwapLive(s);   /* EDL 還沒載好（剛開頁、重載中）：載同一格的 EDL；④ 沒有預覽檔了，EDL 上一律就地套 */
      else liveEnter(s, M.cur === s.id ? M.srcPos : null);
    }
    else if (M.mode === 'clip' && !inEdl() && M.cur !== s.id) loadClip(s);
    else if (M.liveEdit === true) clearTimeout(liveT);   /* 即時畫面中繼續調：先別回成片 */
    if (!M.lv || M.lv.sid !== sid) M.lv = { sid };
    return s;
  }
  function lvApply() {   /* 換到即時畫面／EDL 載好後，把還在拖的值套上去 */
    const s = curClip(); if (!s || !M.lv || M.lv.sid !== s.id) return;
    if (M.lv.speed != null) mpv('set_property', 'speed', M.lv.speed * (M.speedNow || 1));
    applyGain(); kbUpdate(); colorUpdate();
  }
  /* P2a：拖動合併——每種指令每個畫面（~15ms）最多送一次。距上次送已過一格＝立刻送（不加延遲、不等 rAF 對齊）；太密＝只留最新的值，到一格時再送。
     用時間而不用 rAF 切格：rAF 相位跟滑鼠事件不同步時，第二下會被拖到下一格（實測 p95 多 15～20ms）；背景節流時 rAF 也可能停 */
  const CO_MS = 15, coQ = new Map(), coLast = new Map(), coT = new Map();
  function co(key, fn) {
    const now = performance.now(), wait = (coLast.get(key) || -1e9) + CO_MS - now;
    if (wait <= 0 && !coT.has(key)) { coLast.set(key, now); fn(); return; }
    coQ.set(key, fn); if (!coT.has(key)) coT.set(key, setTimeout(() => coRun(key), Math.max(0, wait)));
  }
  function coRun(key) { clearTimeout(coT.get(key)); coT.delete(key); const f = coQ.get(key); coQ.delete(key); if (f) { coLast.set(key, performance.now()); try { f(); } catch (e) { console.error(e); } } }
  function coFlush() { for (const k of [...coQ.keys()]) coRun(k); }
  let padRaf = 0; const padLater = () => { if (!padRaf) padRaf = requestAnimationFrame(() => { padRaf = 0; drawPad(); }); };   /* 構圖墊（網頁畫面）下一格再畫：mpv 指令先送、不被版面重排耽擱 */
  function applyMute() { const s = M.mode === 'clip' && !inEdl() ? curClip() : null; const trk = s && !M.eqLive ? !trackHeard(srcOf(s) === 'main' ? 'main' : 'orig') : false; mpv('set_property', 'mute', !!(M.muted || M.recMute || (s && s.mute) || trk || (inEdl() && M.edl.hold)));   /* solob：混音圖還沒掛上、原音那道有聽不到的段（hold） */ E.bMute.innerHTML = M.muted ? VOL_OFF : VOL_ON; E.bMute.setAttribute('aria-pressed', M.muted); }
  function toggleMute() { M.muted = !M.muted; applyMute(); }
  /* A1（作者 2026-11-23）：錄旁白（任何「錄製中」）以錄音時間為準——監視器一律整支（story）從錄音起點連續播，單素材循環、片段模式、素材預覽、自動接下一段全部讓位；
     集中在 M.rec：開始時記下原本的模式／循環並覆寫，結束（停止／取消／錯誤）一律還原。其他地方只看 M.rec，不各自散加 if。回傳 Promise（整支載好再開始錄） */
  /* B2（fix1124）：錄音前的樣子（模式、循環、素材預覽看哪支＋位置、播放頭）要在 voStart 動手前拍下（recSnap；shell 一進 voStart 就呼叫，那時素材預覽還沒被退出）；
     倒數中取消（M.rec 還沒開）也靠 recPre 還原。結束一律還原：模式／循環／素材預覽（同一支、同一個位置）／播放頭。 */
  function recSnap() { if (M.rec) return M.rec; M.recPre = { mode: M.mode, loop: M.loop, src: srcOn() ? { id: M.curMedia.id, pos: M.pos || 0 } : null, t: (M.store.view && M.store.view.t) || 0 }; return M.recPre; }
  async function recMode(on) {
    if (on) {
      if (M.rec) return; M.rec = Object.assign({ mode: M.mode, loop: M.loop, src: null, t: (M.store.view && M.store.view.t) || 0 }, M.recPre || {}); M.recPre = null;
      if (srcOn()) srcExit();
      M.loop = false; E.bLoop.setAttribute('aria-pressed', 'false'); E.bLoop.disabled = true;
      if (M.mode !== 'story') await setMode('story'); else { storyLoop(); }
      return;
    }
    const r = M.rec || M.recPre; M.rec = null; M.recPre = null; if (!r) return; E.bLoop.disabled = false;
    M.loop = r.loop; E.bLoop.setAttribute('aria-pressed', String(M.loop));
    const putBack = t => { if (typeof t !== 'number') return; if (M.store.setTime) M.store.setTime(t); else M.store.view.t = t; };   /* 播放頭回錄音前（onTime 會跟著 seek） */
    if (r.src && M.store.media(r.src.id)) {   /* 錄音前在看素材：回同一支、同一個位置（暫停） */
      const id = r.src.id, pos = r.src.pos, t0 = performance.now(); if (M.mode !== 'story') M.mode = 'story';
      if ((M.store.sel || {}).kind === 'media' && M.store.sel.id === id) onSelect(); else M.store.select('media', id);
      const go = () => { const m = M.store.media(id); if (m && M.curMedia && M.curMedia.id === id && M.cur == null && M.file === (m.proxy || m.abs)) { if (pos > 0) mpv('seek', pos, 'absolute+exact'); } else if (performance.now() - t0 < 4000) setTimeout(go, 100); };
      setTimeout(go, 150); updStatus();
      M.recBack = performance.now() + 6000;   /* 存檔會改故事／時間軸（新增旁白）：這 6 秒內 onStory／onTime 不把素材預覽踢回整支 */
      return;
    }
    if (r.mode === 'clip') setMode('clip'); else storyLoop();
    putBack(r.t); updStatus();
  }
  function toggleLoop() { if (M.rec) return; M.loop = !M.loop; E.bLoop.setAttribute('aria-pressed', M.loop); const s = curClip(); if (M.mode === 'clip' && s) loadClip(s, M.pos); else storyLoop(); updStatus(); }

  /* kacha-58：成片模式選段＝跳到那段開頭；故事剛改（EDL／預覽檔正在重載）時，那次 seek 會被新檔從舊位置開播蓋掉 →
     選段後 2 秒內，回報的位置不在那段就補 seek（不把錯的位置寫回播放頭、監視器／構圖墊不會停在別段） */
  function selHold(t) {
    const w = M.selWant; if (!w) return false; if (performance.now() > w.until) { M.selWant = null; return false; }
    const q = clipAt(t); if (Math.abs(t - w.t) < 0.25 && q && q.s.id === w.id) { M.selWant = null; return false; }   /* 預覽檔對到格：段頭那一格要真的落在這段（+半格，不會被量化成上一段最後一格） */
    if (performance.now() - (w.last || 0) > 150) { w.last = performance.now(); seekStory(w.t); }
    return true;
  }
  /* reelgap（2026-12-05 作者）：設了輸出範圍（I／O）＝監視器播放就是那段——在範圍外按播放從入點開始、播到出點停 */
  const rngNow = () => { const R = M.store.range ? M.store.range() : null; if (!R || (R.in_s == null && R.out_s == null)) return null; const a = R.in_s == null ? 0 : R.in_s, b = R.out_s == null ? storyTotal() : R.out_s; return b > a + 0.05 ? { a, b } : null; };
  function rngStop(t) { if (M.paused || M.mode !== 'story' || M.loop || M.peek) return false; const R = rngNow(); if (!R || t < R.b - 0.5 / fps()) return false; mpv('set_property', 'pause', true); M.lastEmit = R.b; if (M.store.setTime) M.store.setTime(R.b); updTC(R.b, R.b); seekTo(R.b); return true; }
  function onProp(name, v) {
    if (name === 'xf2-ready') { if (!M.xf2) { M.xf2 = true; edlRefresh(); } return; }
    if (name === 'mon-hung') { M.hung = v === 'auto' ? 'auto' : !!v; updStatus(); return; }   /* proxy2：mpv 連續 20 秒沒回應（main.js mpvHangWatch）＝狀態列說明；恢復就清掉 */   /* xf2s2：M2 好了＝之後的溶接走 B */
    if (name === 'skin-fail') { if (M.sk.loaded || !M.sk.noFx) { M.sk.loaded = false; M.sk.noFx = true; edlLua(); skinUpdate(); skinPub(); if (M.store.toast) M.store.toast(MON_TX.skinFx); } return; }   /* fix871 */
    if (name === 'time-pos' && typeof v === 'number') {
      if (inEdl()) {   /* EDL：EDL 秒 → 第幾段 → 故事秒／素材秒（片段／軌道靜音已做成靜音段，applyMute 只管總靜音） */
        const g = edlSegAt(v); if (g.id !== M.cur) edlEnter(g);
        const t = edlStoryAt(g, v); if (rngStop(t)) return; M.tNow = t; M.srcPos = g.in_s + clamp(v - g.a, 0, g.len); if (g.cv) cvTick(g); M.pos = M.mode === 'story' ? t : M.srcPos; capUpdate(); colorUpdate(); kbUpdate(); kfUpdate(); applyGain(); xfTick(t);
        if (M.peek) { updTC(M.pos); return; }
        if (selHold(t)) return;
        M.lastEmit = t; if (M.store.setTime) M.store.setTime(t); else { M.store.view.t = t; M.store.emit('time', t); } updTC(M.pos, t); return;
      }
      if (M.mode === 'clip' && M.aDelay > 0 && !M.paused && !M.loop && !M.peek) {   /* 主混音延後：畫面播到出點（或 time-pos 跳回聲音時鐘）就停，pause 事件接下一段；影像與聲音同步跨段 */
        const s = curClip(); if (s && (v >= s.out_s - 0.08 || (v < M.pos - 0.25 && M.pos >= s.out_s - 0.3))) { if (v > M.pos) M.pos = v; mpv('set_property', 'pause', true); return; } }
      M.pos = v; let t; if (M.mode === 'story') { const c = clipAt(v); M.srcPos = c ? c.s.in_s + Math.max(0, v - c.a) * (c.s.speed || 1) : 0; } else M.srcPos = v;   /* 來源秒：字幕命中（成片預覽檔上拖字幕）用 */
      capUpdate(); colorUpdate(); kbUpdate(); kfUpdate(); applyGain();
      if (M.mode === 'story') { t = v; if (selHold(t)) return; }
      else { const s = curClip(); if (!s) { updTC(v); if (srcOn() && M.srcDrag == null) srcUI(); return; } t = storyStart(s.id) + clamp((v - s.in_s) / (s.speed || 1), 0, clipLen(s)); }
      if (M.peek) { updTC(v); return; }
      M.lastEmit = t; if (M.store.setTime) M.store.setTime(t); else { M.store.view.t = t; M.store.emit('time', t); } updTC(v, t);
      if (M.mode === 'story') { const c = clipAt(t); if (c && c.s.id !== M.cur) { M.cur = c.s.id; M.curMedia = M.store.media(c.s.media); drawPad(); updLabel(); storyLoop(); } }
    } else if (name === 'pause') {
      const wasPlaying = !M.paused; M.paused = !!v; if (!M.paused && M.pk) pkEnd(true);   /* compose：按播放＝選範圍照目前的值完成 */
      if ((M.store.sel || {}).kind === 'card') setTimeout(cardUpdate, 0);   /* fx2 #8：選到字卡時暫停＝完整顯示、播放＝照特效，切換時重畫 */
      if (M.paused && wasPlaying && M.mode === 'clip' && !M.loop && !M.peek && !inEdl()) {   /* 片段模式播到出點（mpv end＋keep-open 會自己暫停）→ 接著播下一段，一路播到最後（2026-11-05 作者：每段播完就停住） */
        const s = curClip(), st = M.store.story || [], i = s ? st.findIndex(x => x.id === s.id) : -1;
        if (s && i >= 0 && i + 1 < st.length && M.pos >= s.out_s - 0.12) { M.autoplay = true; M.store.select('story', st[i + 1].id); return; }
      }
      if (window.ReelIcon) E.bPlay.innerHTML = window.ReelIcon(M.paused ? 'play' : 'pause'); else E.bPlay.textContent = M.paused ? '▶' : '❚❚';   /* 圖示＝shell.js 的 ReelIcon（SVG）；單獨測模組沒有外框時退回字元 */ E.bPlay.setAttribute('aria-label', M.paused ? LC.t('reel.mon.s.onProp.01') : LC.t('reel.mon.s.onProp.02'));
      if (M.store.setView) M.store.setView({ playing: !M.paused }); else if (M.store.view.playing !== !M.paused) { M.store.view.playing = !M.paused; M.store.emit('view', M.store.view); }
    } else if (name === 'duration') M.dur = v || 0;
  }
  function onTime(x) {
    const t = typeof x === 'number' ? x : M.store.view.t;
    if (typeof t !== 'number' || t === M.lastEmit) return;   // 自己發的
    M.lastEmit = t; if (M.liveEdit === 'media') { if (M.recBack > performance.now()) return; setMode('story'); return; }   /* 看素材中點時間軸：回成片（loadStory 從 view.t 開始） */
    seekStory(t);
  }

  /* ---------- 顯示 ---------- */
  function peekTC(sid, src) {   // peek 當下（還沒寫進故事）：整支位置＝這段在時間軸的起點（邊緣 peek 在出點側時用 view.t），來源＝素材秒
    const t = M.store.view ? M.store.view.t || 0 : 0; E.tc.firstChild.textContent = fmtTC(t, fps()); E.tcs.textContent = LC.t('reel.mon.c.peekTC.01', { fmtTC: fmtTC(storyTotal(), fps()) + '', fmtTC2: fmtTC(src, fps()) + '' });
  }
  function updTC(src, t) {
    const show = M.mode === 'story' ? (t != null ? t : src) : (t != null ? t : src);
    E.tc.firstChild.textContent = fmtTC(show, fps()); ovKick();
    E.tcs.textContent = M.mode === 'clip' && M.cur != null ? LC.t('reel.mon.c.peekTC.01', { fmtTC: fmtTC(storyTotal(), fps()) + '', fmtTC2: fmtTC(src, fps()) + '' }) : LC.t('reel.x.mon.002') + fmtTC(storyTotal(), fps());
  }
  /* ---------- N2：V2 疊加合成器（overlay_gl.js createGL；Mac under＝影片在網頁底下，canvas 直接疊在影片矩形上）----------
     時間＝store.view.t（mpv time-pos 換算的成片秒；播放中依 speedNow 外推最多 2 格）；格＝floor(t×fps)。幾何以輸出寬高（target，非 9:16 時用 1080×1920）算再縮到 canvas。
     不畫的情況：不是 under（Windows 原生視窗蓋在網頁上）、監視器彈出、看素材（srcOn）、拖邊緣 peek、訊息畫面、沒有 WebGL2 → 狀態列說明（reel.ov.monNote）。 */
  const OV_PLAY = new Set(['h264', 'hevc', 'vp8', 'vp9', 'av1']);   /* Chromium <video> 解得了的；其他（ProRes、DNxHD…）要疊加代理檔（make_proxies --reel 做 <id>.ov.webm） */
  function ovSrc(o) {
    const m = M.store.media(o.media); if (!m) return null; const fu = fileUrl0;
    if (m.kind === 'image') return /\.(heic|heif)$/i.test(m.abs || '') ? null : { url: fu(m.abs), kind: 'image', sw: m.disp_w || m.w || 2, sh: m.disp_h || m.h || 2, fps: 0, premul: !!m.premul };   /* premul＝alpha2 預乘偵測（邊緣「自動」用） */
    const codec = String(m.codec || '').split(' ')[0].toLowerCase(), alphaLike = m.alpha != null ? !!m.alpha : /4444|qtrle|png|rle|vp[89]/.test(String(m.codec || '').toLowerCase()) && !/\.(mp4|m4v)$/i.test(m.abs || '');   /* alpha1：透明看 reel_data 的 alpha 欄位（HEVC alpha 以前猜不到＝用了一般代理、變不透明）；舊資料沒欄位才猜 */
    let off = 0, seg = '';   /* proxy2：整支旁路代理（sproxy）同一般代理；都沒有＝看片段代理蓋不蓋得住這段（o.in_s～o.out_s／o.dur 換算），蓋得住就用它＋off */
    if (!m.ovproxy && !alphaLike && !m.anim && !m.proxy && !m.sproxy && m.pseg && o.in_s != null) { const a = +o.in_s || 0, b = o.out_s != null ? +o.out_s : a + (+o.dur || 0) * (+o.speed || 1) + 1 / 30, p = sidePx(m, a, b); if (p) { seg = p.file; off = p.off; } }
    const urls = [m.ovproxy, alphaLike || m.anim ? '' : m.proxy, alphaLike || m.anim ? '' : m.sproxy, seg, OV_PLAY.has(codec) && !m.rot && !seg ? m.abs : ''].filter(Boolean).map(fu);   /* 代理檔優先（監視器解析度夠、轉正過、4K 原檔不搶解碼）；原檔有旋轉中繼資料不用（<video> 貼圖不保證照旋轉）；帶 alpha 的不用一般代理（沒 alpha） */
    if (!urls.length && m.anim && !/\.webp$/i.test(m.abs || '')) return { url: fu(m.abs), kind: 'image', sw: m.disp_w || m.w || 2, sh: m.disp_h || m.h || 2, fps: 0, premul: !!m.premul };   /* 動圖代理還沒好：先畫第一格（<img>） */
    return urls.length ? { urls, url: urls[0], kind: 'video', sw: m.disp_w || 2, sh: m.disp_h || 2, fps: m.vfr ? 0 : (+m.r_fps || +m.fps || 0), loop: m.anim ? +m.dur || 0 : 0, premul: !!m.premul, off } : null;   /* loop＝動圖一輪秒數（片段比一輪長＝循環，D5） */
  }
  function ovMask(o) {   /* pipshape：自訂形狀的遮罩圖＋距離圖（專案檔/遮罩/，reel_shapes.import_mask 產的） */
    const O = window.ReelOverlay, sp = O && O.cleanShape(o.shape), pj = M.store.data && M.store.data.proj; if (!sp || sp.k !== 'custom' || !pj) return null;
    const dir = String(pj).replace(/[\\/]$/, '') + '/專案檔/遮罩/'; return { url: fileUrl0(dir + sp.mask), sdf: fileUrl0(dir + sp.mask.replace(/\.png$/i, '.sdf.png')) };
  }
  function ovWH() { const T = (M.store.data || {}).target || {}, w = +T.w || 1080, hh = +T.h || 1920; return Math.abs(w / hh - AR) < 0.01 ? [w, hh] : [BW, BH]; }
  function ovCan() { const TL = window.TLSHARED; return (MAC || !!window.MONTEX) && !!(TL && TL.monUnder && TL.monUnder() && !(TL.monOutIs && TL.monOutIs())); }   /* wa1：Windows 只有路 A（監視器是頁面 canvas，window.MONTEX）才疊；舊路徑（mpv 原生子視窗）維持狀態列說明 */
  function ovGlInit() { if (M.ovC !== undefined) return M.ovC; ovLostHook(); try { M.ovC = window.ReelOverlay && window.ReelOverlay.createGL(E.ovc); } catch (e) { M.ovC = null; console.log('[reel] 疊加合成器開不了：' + e); } if (M.ovC) M.ovC.onKick(ovKick); else xfChk(); return M.ovC; }
  /* lockmon（W 路）：GPU 行程重開（鎖屏／螢幕睡眠回來、外接螢幕插拔、顯示卡切換都可能）＝網頁所有 WebGL context lost；以前沒接這兩個事件＝合成器的 gl 呼叫全部變空操作，
     溶接第二路、V2、字幕、字卡從此不畫（監視器看起來停在沒有疊層的畫面）。lost＝preventDefault（才會 restored）；restored＝舊合成器的貼圖／程式都失效 → 丟掉重建，2D 快取（字幕字卡貼圖）一起重畫 */
  function ovLostHook() { const c = E.ovc; if (!c || c.__lmHook) return; c.__lmHook = true;
    c.addEventListener('webglcontextlost', e => { e.preventDefault(); M.ovLost = (M.ovLost || 0) + 1; console.log('[reel] 疊加合成器 WebGL context lost'); });
    c.addEventListener('webglcontextrestored', () => { const old = M.ovC; M.ovC = undefined; try { if (old) old.idle(); } catch (e) {} if (M.tx) M.tx.painted = null; M.l4C = {}; M.ovRestored = (M.ovRestored || 0) + 1; console.log('[reel] 疊加合成器 WebGL 恢復，重建'); ovKick(); }); }
  function xfChk() { if (inEdl() && !M.edlPend && !M.drag && M.edl.sig !== edlSig()) edlRefresh(); }   /* edl2fix G4：第二路能不能用（ovCan 彈出／放回、合成器開不了或中途失敗）變了＝溶接切點跟著換（重疊終點／中點）；edlSig 不同才重建 */
  function ovKick() { if (M.ovRaf) return; const run = () => { if (!M.ovRaf) return; cancelAnimationFrame(M.ovRafId); clearTimeout(M.ovTo); M.ovRaf = 0; ovFrame(); }; M.ovRaf = 1; M.ovRafId = requestAnimationFrame(run); M.ovTo = setTimeout(run, 50); }   /* CAP：rAF＋50ms 備援（視窗被別的視窗整個蓋住時 Chromium 停 rAF，合成器會卡在舊的一張；同 gotchas A8 STAGE） */
  function ovOff() { if (E.ovc && !E.ovc.hidden) E.ovc.hidden = true; if (M.ovC) M.ovC.idle(); M.ovGl = { on: false }; }
  function ovFrame() {
    M.ovRaf = 0; const d = M.store && M.store.layers ? M.store.layers() : null, O = window.ReelOverlay, tx = txHas(); let items = O && d && (d.items || []).length ? O.active(d) : [];
    if (M.gzLive && M.gzLive.kind === 'ov') items = items.map(x => x.id === M.gzLive.id ? Object.assign({}, x, { tf: M.gzLive.tf, kf: undefined }) : x);   /* alpha1：變形框拖曳中＝即時值（alpha2：關鍵影格先不看） */
    if (M.gz && M.gz.kind === 'ov') gzDraw();
    const xfAny = !!O && inEdl() && LO().some((o, i, L) => xfMode(L, i) === 'W');   /* edl2 ①：有溶接要疊第二路 */
    if (!O || (!items.length && !tx && !xfAny)) { ovOff(); return ovSync(); }   /* CAP：沒有疊加但有字幕／字卡也要畫 */
    const show = ovCan() && !M.msg && !M.hidden && !M.popCover && !srcOn() && !M.peek && E.box && E.box.clientWidth > 8;
    if (!show || !ovGlInit()) { ovOff(); return ovSync(); }
    const br = E.box.getBoundingClientRect(), vr = capVidRect(), dpr = devicePixelRatio || 1, cw = Math.max(2, Math.round(vr.width * dpr)), ch = Math.max(2, Math.round(vr.height * dpr));
    const c = E.ovc; Object.assign(c.style, { left: (vr.left - br.left) + 'px', top: (vr.top - br.top) + 'px', width: vr.width + 'px', height: vr.height + 'px' }); if (c.width !== cw) c.width = cw; if (c.height !== ch) c.height = ch; c.hidden = false;
    const fp = fps(), rate = M.speedNow || 1, playing = !M.paused && rate > 0, T0 = M.ovT || { t: (M.store.view && M.store.view.t) || 0, at: performance.now() };
    const t = playing ? T0.t + Math.min(2 / fp, (performance.now() - T0.at) / 1000 * rate) : T0.t, WH = ovWH();
    let top = null; if (tx) { const key = M.tx.ver + '|' + cw + 'x' + ch; if (M.tx.painted !== key) { txPaint(cw, ch); M.tx.painted = key; } top = { canvas: M.txc, key }; }
    if (xfAny) items = xfItems(t, playing).concat(items);   /* 溶接第二路畫在最底下（V1 的一部分），V2、字幕、字卡照舊在上面 */
    let r; try { r = M.ovC.frame({ items, t, playing, rate, fps: fp, W: WH[0], H: WH[1], total: O.totalFrames(M.store.story || [], fp), src: ovSrc, mask: ovMask, top }); } catch (e) { console.log('[reel] 疊加合成失敗：' + e); M.ovC = null; ovOff(); xfChk(); return ovSync(); }
    M.ovGl = r; if (r.pending || (playing && (items.length || xfAny))) ovKick(); ovSync();
  }
  function ovNoteKey() { const g = M.ovGl; if (g && g.on) return g.missing ? 'reel.ov.monSrc' : ''; return 'reel.ov.monNote'; }
  function ovSync() { const k = ovNow() ? ovNoteKey() : ''; if (k !== M.ovKey) { M.ovKey = k; updStatus(); } xfNoteSync(); }
  /* xfmac：播放頭在「中點硬切」的溶接附近（重疊前後 0.3 秒）＝監視器左上角標示＋狀態列說明「監視器簡化顯示，輸出才有疊化」（不然看起來像溶接沒生效） */
  function xfNoteNow() { if (M.mode !== 'story' || !inEdl() || M.msg || srcOn()) return ''; const L = LO(), t = (M.store.view && M.store.view.t) || 0;
    for (let i = 1; i < L.length; i++) { const o = L[i]; if (!(o.ov > 0) || t < o.t - 0.3 || t > o.t + o.ov + 0.3) continue; const w = xfWhy(L, i); if (w) return o.c.id + '|' + w; } return ''; }
  function xfNoteSync() { const k = xfNoteNow(); if (k === (M.xfNote || '')) return; M.xfNote = k; if (E.xfn) E.xfn.hidden = !k; updStatus(); }   /* 播放頭進出疊加片段＝狀態列說明跟著換（合成器有畫就不說明；畫不了才說）；其他狀態優先 */
  function ovNow() { const O = window.ReelOverlay, d = M.store.layers ? M.store.layers() : null; if (!O || !d || !(d.items || []).length) return false; const t = (M.store.view && M.store.view.t) || 0; return O.active(d).some(x => t >= x.start_s - 1e-6 && t < x.start_s + x.dur); }
  function updLabel() {
    const st = M.store.story || []; const i = st.findIndex(s => s.id === M.cur); const m = M.curMedia;
    const nm = m ? String(m.rel || m.abs || '').split('/').pop() : '';
    E.lbl.textContent = M.mode === 'story' ? LC.t('reel.mon.c.updLabel.02', { v: (i >= 0 ? LC.t('reel.mon.c.updLabel.01', { v: (i + 1) + '', length: st.length + '' }) : '') + '' })
      : i >= 0 ? LC.t('reel.mon.c.updLabel.03', { v: (i + 1) + '', length: st.length + '', nm: nm + '' }) : m ? LC.t('reel.mon.c.updLabel.04', { nm: nm + '' }) : '';
    updStatus(); srcUI();
  }
  /* ui88：頂列「提醒」右邊的小進度條；tip＝空字串＝藏起來；pct 未知＝來回跑的不定長條 */
  function updStatus() {
    let t = '', warn = false, retry = false, tip = '';
    if (M.mode === 'story') {
      if (M.stillWait && !inEdl()) t = LC.t('reel.mon.c.updStatus.01', { stillWait: M.stillWait + '' });   /* W2 */
      else t = '';   /* 0.5.85：平常不顯示模式名（拿掉「整支影片」）；循環看循環鈕的按下狀態；④ 沒有預覽檔了（不再有「背景更新預覽」「已過期」） */
      E.bRender.hidden = true;
    } else {
      const s = curClip(); E.bRender.hidden = M.liveEdit !== 'fail';
      if (M.liveEdit === 'fail') { t = LC.t('reel.mon.s.updStatus.01'); retry = true; warn = true; tip = LC.t('reel.mon.c.updStatus.03', { v: edlMiss() }); }
      else if (M.liveEdit === true && s) t = LC.t('reel.mon.s.updStatus.02');
      else if (s) t = '';   /* 0.5.85：片段模式也不顯示模式名（速度、靜音在時間軸與右欄看得到） */
      else if (M.curMedia) t = srcOn() ? LC.t('reel.mon.s.updStatus.03') : '';
    }
    if (!t && ovNow()) { const k = ovNoteKey(); if (k) { t = LC.t(k); tip = LC.t(k === 'reel.ov.monSrc' ? 'reel.ov.monSrcTip' : 'reel.ov.monTip'); } }   /* N2：合成器畫不了（非 under／彈出／素材讀不了）才說明 */
    if (!t && M.xfNote && M.mode === 'story') { t = LC.t('reel.mon.xf.simple'); tip = LC.t('reel.mon.xf.simpleTip'); }   /* xfmac：溶接在中點硬切 */
    if (M.hung === 'auto') { t = LC.t('reel.mon.hungAuto'); tip = LC.t('reel.mon.hungAutoTip'); warn = true; retry = false; }   /* mpvsafe：Windows 已自動收掉重開 */
    else if (M.hung) { t = LC.t('reel.mon.hung'); tip = LC.t('reel.mon.hungTip'); warn = true; retry = true; }   /* mpvsafe：點狀態列＝確認後重開 App */   /* proxy2：監視器沒有回應優先 */
    E.st.textContent = t; E.st.classList.toggle('warn', warn); E.st.classList.toggle('retry', retry); E.st.title = tip || t;   /* 版面不因狀態增減元素（kacha-48）：重試＝點這段文字 */
  }

  /* ---------- 構圖墊 ---------- */
  function padState() {   // 構圖墊現在對應哪一段／哪個素材
    const s = M.cur != null ? curClip() : null;
    const m = s ? M.store.media(s.media) : M.curMedia;
    return { s, m };
  }
  /* 人臉（R5 B-FACE）：media.faces＝[{t, box:[x1,y1,x2,y2]（0～1 顯示座標）, score}]（core/face_detect.py；缺欄位＝還沒偵測）。
     取片段入出點範圍內的取樣（範圍內沒有就放寬 ±1 秒）；同一時間多張臉取「面積大、離畫面中心近」的那張；
     中心＝各取樣時間加權平均（每個取樣代表到相鄰取樣中點的那段時間）；zoom 建議讓臉約佔 9:16 框高 1/3（不小於 1、不大於 4）。
     回 { cx, cy, zoom, box（平均臉框）, all（範圍中段那一刻偵測到的全部臉框）, n } 或 null；沒 faces 欄位但有 VLM windows.bbox 就退回舊資料。 */
  function faceOf(s, m) {
    if (!m) return null;
    if (Array.isArray(m.faces)) return faceFromList(s, m);
    const ws = (m.windows || []).filter(w => Array.isArray(w.bbox) && w.bbox.length === 4); if (!ws.length) return null;
    const a = s ? s.in_s : 0, b = s ? s.out_s : (m.dur || 1e9);
    const ov = w => Math.max(0, Math.min(b, w.t + (w.dur || 0)) - Math.max(a, w.t));
    ws.sort((p, q) => (ov(q) - ov(p)) || ((q.score || 0) - (p.score || 0)));
    const f = ws[0].bbox.map(v => v / 1000);
    return { cx: (f[0] + f[2]) / 2, cy: (f[1] + f[3]) / 2, zoom: null, box: f, all: [], n: 1, src: 'vlm' };
  }
  function faceFromList(s, m) {
    const L = m.faces.filter(f => f && Array.isArray(f.box) && f.box.length === 4); if (!L.length) return null;
    const still = m.kind === 'image' || m.still;
    let a = s && !still ? Number(s.in_s) || 0 : -1e9, b = s && !still ? Number(s.out_s) || 0 : 1e9;
    let sel = L.filter(f => f.t >= a - 1e-3 && f.t <= b + 1e-3);
    if (!sel.length) { sel = L.filter(f => f.t >= a - 1 && f.t <= b + 1); if (!sel.length) return null; a -= 1; b += 1; }
    const byT = new Map(); for (const f of sel) { const k = Number(f.t) || 0; if (!byT.has(k)) byT.set(k, []); byT.get(k).push(f); }
    const ts = [...byT.keys()].sort((x, y) => x - y);
    const rank = f => { const w = f.box[2] - f.box[0], hh = f.box[3] - f.box[1]; const dx = (f.box[0] + f.box[2]) / 2 - 0.5, dy = (f.box[1] + f.box[3]) / 2 - 0.5; return w * hh * (1 - Math.min(0.9, Math.hypot(dx, dy))) * (0.5 + 0.5 * (f.score == null ? 1 : f.score)); };
    /* 先把臉依位置分群（同一個人＝中心距離 < 0.12），取「總分」最高的那一群，避免兩人鏡頭每個取樣挑到不同人、平均落在兩人中間 */
    const ctr = f => [(f.box[0] + f.box[2]) / 2, (f.box[1] + f.box[3]) / 2];
    const groups = [];
    for (const f of sel.slice().sort((p, q) => rank(q) - rank(p))) {
      const c = ctr(f); let g = groups.find(g => f.pid && g.pid ? g.pid === f.pid : Math.hypot(g.c[0] - c[0], g.c[1] - c[1]) < 0.12);   /* 有人物 id（faces.json 的 pid，SFace 特徵分群）就照人分，沒有才用位置 */
      if (!g) { g = { c, sum: 0, items: [], pid: f.pid || '' }; groups.push(g); }
      g.items.push(f); g.sum += rank(f);
    }
    groups.sort((p, q) => q.sum - p.sum); const mine = new Set(groups[0].items);
    const tsel = ts.filter(t => byT.get(t).some(f => mine.has(f)));
    let W = 0; const acc = [0, 0, 0, 0];
    tsel.forEach((t, i) => {
      const best = byT.get(t).filter(f => mine.has(f)).sort((p, q) => rank(q) - rank(p))[0];
      const lo = i ? (tsel[i - 1] + t) / 2 : Math.max(a, t - 0.25), hi = i < tsel.length - 1 ? (t + tsel[i + 1]) / 2 : Math.min(b, t + 0.25);
      const w = Math.max(0.05, hi - lo); W += w; for (let k = 0; k < 4; k++) acc[k] += best.box[k] * w;
    });
    const box = acc.map(v => v / W);
    const mid = (Math.max(a, ts[0]) + Math.min(b, ts[ts.length - 1])) / 2; let tm = ts[0]; for (const t of ts) if (Math.abs(t - mid) < Math.abs(tm - mid)) tm = t;
    const dw = m.disp_w || m.w || 1920, dh = m.disp_h || m.h || 1080;
    const fh = Math.max(0.01, box[3] - box[1]); const bh0 = dw / dh > AR ? 1 : (dw / AR) / dh;   // zoom 1 時 9:16 框佔來源高度的比例
    const zoom = +clamp(bh0 / (3 * fh), 1, 4).toFixed(3);
    return { cx: (box[0] + box[2]) / 2, cy: (box[1] + box[3]) / 2, zoom, box, all: byT.get(tm).map(f => f.box), n: tsel.length, faces: groups.length, src: 'faces' };
  }
  function drawPad() {
    if (!E.pad || !E.pad.isConnected) return;   /* 構圖墊在右欄卡片裡：沒選片段（卡片不在）就不畫 */
    const { s, m } = padState();
    const dw = m ? (m.disp_w || m.w || 1920) : 1080, dh = m ? (m.disp_h || m.h || 1080) : 1920;
    const pw = Math.max(80, E.pad.clientWidth - 4), maxH = E.pad.closest('.ri-pad') ? 120 : 240;   /* P2b：右欄構圖面板裡＝小地圖（120px 高，可拖） */
    let sw = pw, sh = sw * dh / dw; if (sh > maxH) { sh = maxH; sw = sh * dw / dh; }
    E.stage.style.width = Math.round(sw) + 'px'; E.stage.style.height = Math.round(sh) + 'px';
    const src = m ? (M.store.fileUrl ? M.store.fileUrl(m.thumb) : fileUrl0(m.thumb)) : ''; if (E.img.dataset.src !== src) { E.img.dataset.src = src; if (src) E.img.src = src; else E.img.removeAttribute('src'); }
    E.img.style.visibility = src ? '' : 'hidden'; E.stage.classList.toggle('empty', !m);
    const on = !!s; E.stage.classList.toggle('off', !on);
    for (const b of [E.zoom, E.bCenter, E.bFace]) b.disabled = !on;
    E.tag.textContent = s ? (s.id) : m ? LC.t('reel.mon.s.drawPad.01') : '';
    const face = m ? faceOf(s, m) : null;
    drawFaces(face);
    const pending = m && M.faceBusy === m.id, unknown = m && !Array.isArray(m.faces) && !face;
    E.bFace.setAttribute('aria-label', pending ? MON_TX.faceBusy : MON_TX.face); E.bFace.setAttribute('aria-busy', String(!!pending));
    simPad(); E.bFace.disabled = !on || pending || (!face && !unknown);
    E.bFace.title = pending ? LC.t('reel.mon.s.drawPad.02') : face ? (face.src === 'faces' ? LC.t('reel.mon.c.drawPad.01', { n: face.n + '' }) : LC.t('reel.mon.s.drawPad.03')) : unknown ? LC.t('reel.mon.s.drawPad.04') : LC.t('reel.mon.s.drawPad.05');
    if (!on) { simPad(); E.num.textContent = m ? (dw + '×' + dh + (m.rot ? LC.t('reel.mon.c.drawPad.02', { rot: m.rot + '' }) : '')) : ''; E.note.textContent = m ? LC.t('reel.mon.s.drawPad.06') : LC.t('reel.mon.s.drawPad.07'); return; }
    const c = M.live || M.store.kfCrop(s) || { cx: 0.5, cy: 0.5, zoom: 1 };
    const r = cropRect(dw, dh, c);
    Object.assign(E.frame.style, { left: r.x * 100 + '%', top: r.y * 100 + '%', width: r.w * 100 + '%', height: r.h * 100 + '%' });
    const z = Number(c.zoom) || 1; if (document.activeElement !== E.zoom) E.zoom.value = z; E.zv.textContent = z.toFixed(2) + '×';
    E.num.textContent = 'cx ' + (r.x + r.w / 2).toFixed(3) + '　cy ' + (r.y + r.h / 2).toFixed(3) + '　' + dw + '×' + dh;
    E.note.textContent = M.faceBusy && m && M.faceBusy === m.id ? MON_TX.faceBusy : LC.t('reel.mon.s.drawPad.08'); simPad();
  }
  function curCropNorm(c) {   // 夾住後的真實中心（存回去的值跟畫面一致）
    const { m } = padState(); const dw = m.disp_w || m.w || 1920, dh = m.disp_h || m.h || 1080; const r = cropRect(dw, dh, c);
    return { cx: +(r.x + r.w / 2).toFixed(4), cy: +(r.y + r.h / 2).toFixed(4), zoom: +clamp(Number(c.zoom) || 1, 1, ZMAX).toFixed(3) };
  }
  function setLive(c) {
    M.live = curCropNorm(c);
    if (M.mode === 'story') { const s = curClip(); if (s) liveFor(s.id); }   /* P2a：EDL 上就地套；預覽檔上換成同一格的 EDL */
    liveCrop(M.live); padLater();
  }
  function commit(label) {
    const c = M.live; M.live = null; const id = M.cur; if (!c || id == null) { afterEdit(); return; }
    M.store.edit(label || LC.t('reel.mon.s.commit.01'), st => { const s = st.find(x => x.id === id), b4 = s && window.ReelInspector && window.ReelInspector.scopeSnap ? window.ReelInspector.scopeSnap(s, 'crop') : null; if (s) { const KF = window.TLSHARED.KF, cur = M.store.kfCrop(s) || {}, vals = {}; for (const k of ['cx', 'cy', 'zoom']) if (!KF.has(s, k) || Math.abs(c[k] - (cur[k] != null ? cur[k] : 0)) > 1e-4) vals[k] = c[k]; KF.setProps('story', s, vals, M.store.kfT(id)); } if (s && window.ReelInspector && window.ReelInspector.scopeSpread) window.ReelInspector.scopeSpread(st, s, 'crop', b4); }, { merge: 'crop:' + id });   /* 右欄「構圖」選了全部素材：一起改 */
    afterEdit();
  }
  function bindPad() {
    const st = E.stage;
    st.addEventListener('pointerdown', ev => {
      const { s } = padState(); if (!s || ev.button !== 0) return;
      const R = st.getBoundingClientRect(); const c0 = Object.assign({ cx: 0.5, cy: 0.5, zoom: 1 }, M.store.kfCrop(s) || {});
      const onFrame = ev.target === E.frame;
      if (!onFrame) { c0.cx = (ev.clientX - R.left) / R.width; c0.cy = (ev.clientY - R.top) / R.height; setLive(c0); }   // 點框外＝框中心移到那裡
      const base = Object.assign({}, M.live || curCropNorm(c0));
      M.drag = { x: ev.clientX, y: ev.clientY, base, R }; st.classList.add('drag'); st.setPointerCapture(ev.pointerId); ev.preventDefault();
    });
    st.addEventListener('pointermove', ev => { const d = M.drag; if (!d) return; setLive({ cx: d.base.cx + (ev.clientX - d.x) / d.R.width, cy: d.base.cy + (ev.clientY - d.y) / d.R.height, zoom: d.base.zoom }); });
    const end = () => { if (!M.drag) return; M.drag = null; st.classList.remove('drag'); commit(LC.t('reel.mon.s.end.01')); };
    st.addEventListener('pointerup', end); st.addEventListener('pointercancel', end);
    st.addEventListener('dblclick', () => center());
    let wheelT = 0;
    st.addEventListener('wheel', ev => { const { s } = padState(); if (!s) return; ev.preventDefault(); const c = Object.assign({ cx: 0.5, cy: 0.5, zoom: 1 }, M.live || M.store.kfCrop(s) || {}); c.zoom = clamp((Number(c.zoom) || 1) * Math.exp(-ev.deltaY * 0.002), ZMIN, ZMAX); setLive(c); clearTimeout(wheelT); wheelT = setTimeout(() => commit(LC.t('reel.mon.s.bindPad.01')), 350); }, { passive: false });
    E.zoom.addEventListener('input', () => { const { s } = padState(); if (!s) return; const c = Object.assign({ cx: 0.5, cy: 0.5 }, M.live || M.store.kfCrop(s) || {}); c.zoom = Number(E.zoom.value); setLive(c); });
    E.zoom.addEventListener('change', () => commit(LC.t('reel.mon.s.bindPad.01')));
    E.bCenter.onclick = center;
    E.bFace.onclick = face;
  }
  function drawFaces(face) {   // 構圖墊上的臉框：主臉（時間平均）＝淡綠虛線；同一刻其他臉＝更淡
    const pct = b => ({ left: b[0] * 100 + '%', top: b[1] * 100 + '%', width: (b[2] - b[0]) * 100 + '%', height: (b[3] - b[1]) * 100 + '%' });
    if (face) { E.face.hidden = false; Object.assign(E.face.style, pct(face.box)); } else E.face.hidden = true;
    const others = face ? face.all.filter(b => Math.abs((b[0] + b[2]) / 2 - face.cx) + Math.abs((b[1] + b[3]) / 2 - face.cy) > 0.03) : [];
    E.faces = E.faces || [];
    while (E.faces.length < others.length) { const d = h('div', 'rm-face alt'); d.hidden = true; E.stage.insertBefore(d, E.frame); E.faces.push(d); }
    E.faces.forEach((d, i) => { if (i < others.length) { d.hidden = false; Object.assign(d.style, pct(others[i])); } else d.hidden = true; });
  }
  function face() {
    const { s, m } = padState(); if (!s || !m) return false;
    const toast = t => { if (M.store.toast) M.store.toast(t); };
    const f = faceOf(s, m);
    if (!f) {
      if (Array.isArray(m.faces)) { toast(m.faces.length ? LC.t('reel.mon.s.face.01') : LC.t('reel.mon.s.face.02')); return false; }
      detectFaces(m, s.id); return true;
    }
    const c = Object.assign({ zoom: 1 }, M.store.kfCrop(s) || {}); c.cx = f.cx; c.cy = f.cy; if (f.zoom) c.zoom = f.zoom;
    setLive(c); commit(LC.t('reel.mon.s.face.03')); return true;
  }
  function detectFaces(m, sid, only) {   /* only＝只偵測、不改構圖（compose：卡片的臉部置中由右欄自己算） */   // 還沒偵測過：叫外殼跑 face_detect.py（幾秒），回來後同一段再置中一次
    if (M.faceBusy) return; const call = window.APP && window.APP.call;
    if (!call) { if (M.store.toast) M.store.toast(LC.t('reel.mon.s.detectFaces.01')); return; }
    M.faceBusy = m.id; drawPad(); if (E.note) E.note.textContent = MON_TX.faceBusy; if (M.store.toast) M.store.toast(MON_TX.faceToast);   /* W4：右欄看不到構圖墊的說明列 */
    Promise.resolve(call('reel_faces', { media: m.id })).then(r => {
      M.faceBusy = null;
      if (!r || r.error || r.ok === false) { if (M.store.toast) M.store.toast(LC.t('reel.mon.c.detectFaces.01', { v: ((r && r.error) || LC.t('reel.mon.s.detectFaces.02')) + '' })); drawPad(); return; }
      if (r.engine === 'none') { if (M.store.toast) M.store.toast(r.note || LC.t('reel.mon.s.detectFaces.03')); drawPad(); return; }
      const all = r.faces || {};
      for (const id in all) { const mm = M.store.media(id); if (mm) mm.faces = all[id]; }
      if (!Array.isArray(m.faces)) m.faces = all[m.id] || [];
      const { s } = padState(); drawPad();
      if (s && s.id === sid && !only) face();
    }, e => { M.faceBusy = null; if (M.store.toast) M.store.toast(LC.t('reel.mon.c.detectFaces.01', { v: (e && e.message || e) + '' })); drawPad(); });
  }
  function center() { const { s } = padState(); if (!s) return false; setLive(Object.assign({}, M.store.kfCrop(s) || { zoom: 1 }, { cx: 0.5, cy: 0.5 })); commit(LC.t('reel.mon.s.center.01')); }

  /* ---------- 平台介面模擬：開關與 overlay 更新 ---------- */
  /* ig1：疊層（介面預覽／字幕／字卡／轉場／變形框）座標的基準＝「mpv 視窗」的實際大小。主畫面＝#monbox；彈出成獨立視窗後 mpv 視窗是獨立視窗的整個內容區（任意比例、全螢幕），#monbox 被收起（0 或舊比例）→ 改用主程序推來的大小（TLSHARED.monOutSize）；否則疊層被當成 9:16 拉成整個視窗 */
  /* 字卡 v2（overlay-add）的座標是 mpv 視窗的「實際像素」：獨立視窗剛彈出／改大小後 mpv 的像素密度不一定跟主程序算的一致（實測 setContentSize 後 osd-dimensions 是 1×、最大化後才變 2×），所以像素寬取 mpv 自己的 osd-dimensions（M.outOsd，輪詢更新）；比例相符才採用 */
  function monWin() { const TL = window.TLSHARED, o = TL && TL.monOutSize && TL.monOutSize(); if (o) { const q = M.outOsd; return { w: o.pw, h: o.ph, px: q && Math.abs(q.w / q.h / (o.pw / o.ph) - 1) < 0.02 ? q.w : o.pw }; } const bw = E.box ? E.box.clientWidth : 0, bh = E.box ? E.box.clientHeight : 0; return { w: bw, h: bh, px: bw * (window.devicePixelRatio || 1) }; }
  function simGeom() {   // 監視器框（＝mpv 視窗）比例 → res 與 1080×1920 的置中偏移
    const mw = monWin(), bw = mw.w, bh = mw.h; const a = bw > 0 && bh > 0 ? bw / bh : AR;
    if (a > AR) { const rx = Math.round(BH * a); return { rx, ry: BH, ox: (rx - BW) / 2, oy: 0 }; }
    const ry = Math.round(BW / a); return { rx: BW, ry, ox: 0, oy: (ry - BH) / 2 };
  }
  function simClear() { if (M.simKey === 'none') return; M.simKey = 'none'; return l4Osd(SIM_ID, ''); }
  function simResize(a) {   // 監視器框的寬高有變（切直式／拉分隔線／換版面）→ 疊層強制重送一次，並在主程序把 mpv 視窗改好大小之後（300ms）再送一次；寬高 0＝藏起來，不處理
    if (!a || !(a.w > 0 && a.h > 0)) return; const z = a.w + 'x' + a.h; if (z === M.simSz) return; M.simSz = z;
    M.simKey = ''; simUpdate(); clearTimeout(M.simT); M.simT = setTimeout(() => { M.simKey = ''; simUpdate(); }, 300);
  }
  function simUpdate() {
    if (!M.store) return;
    if (M.sim === 'off' || !M.file || LAND) { simClear(); return; }   /* 橫式沒有 IG／抖音介面可模擬 */
    const g = simGeom(); const k = [M.sim, g.rx, g.ry].join(','); if (k === M.simKey) return; M.simKey = k;
    l4Osd(SIM_ID, simAss(M.sim, g.ox, g.oy), g.rx, g.ry);
  }
  /* ---------- 字幕預覽（osd-overlay id 7802，跟平台介面模擬 7801 同一套 1080×1920 座標換算）：
     版面與數值逐項照 core/reel_text.py（W-TEXT）：字級 preset.fs×size（libass \fs＝×1.40）、描邊 preset.stroke×size（ASS \bord＝×0.75）、
     安全區（IG／TikTok）、bottom＝字塊底邊在安全區底線上 24px、top＝頂邊在頂線下 24px、center＝y 960；字塊伸進右側按鈕欄高度就改用窄寬重排；字型 Mac PingFang TC Medium／Semibold、Windows 微軟正黑體；
     自動換行／避頭點／平衡行長與 reel_text._wrap／layout 相同（文字寬用 canvas measureText，字型同一支，所以與 PIL getlength 一致）。
     只在「片段」模式單段預覽時疊——成片模式播的是 reel_render 預覽檔，字幕已燒在裡面，不再疊。
     來源依 settings.captions.source：manual＝這段 caption 整段；auto＝語音字幕當下那一句；both＝有語音字幕的段，手打 caption 當標題（pos 是 top 放 center，其他放 top）、語音字幕照樣式位置；沒有語音字幕就手打照樣式位置 ---------- */
  const CAP_ID = 7802;
  /* 樣式表（preset 字級／描邊／顏色、行距、底框、ASS 字級倍率、安全框下方帶）＝core/caption_styles.json（tlshared.js capStyles，跟訪談長片、reel_text.py 同一份；2026-11-08）。
     位置 under（預設）：安全框底線外側、帳號列之上（IG 中心 y 1340、字塊 1262～1480；抖音 1452～1528），橫向在左緣～右側按鈕欄之間置中；custom＝監視器拖曳的 x／y。
     一行為主：capItems 依 capMaxU（版面寬÷字級）用 TLSHARED.capSplitTimed 把太長的句子切成連續幾句（= reel_text.caption_items） */
  const CAPT = () => (window.TLSHARED && window.TLSHARED.capStyles()) || null;
  /* exp12：安全框與「安全框下方」帶＝core/export_presets.json（reel_data 回 presets）；多平台（'ig+tiktok'）＝交集／共同可見帶，跟 reel_text.zone_rect／under_band 同一算法。資料還沒載入時＝四邊留 6%、沒有帳號列帶（不在這裡另抄一份平台數字） */
  const CAP_FALLBACK = { safe: { top: 115, bot: 1805, l: 65, r: 1015, rc: 1015, rcTop: 1920 }, under: null };
  const capTg = () => { const d = M.store && M.store.data, P = d && d.presets; return (P && P.targets) || null; };
  const capKs = z => { const T = capTg(); const ks = String(z || '').split('+').filter(k => T && T[k] && T[k].safe); return ks.length ? ks.map(k => T[k]) : [CAP_FALLBACK]; };
  const landZone = () => ({ top: Math.round(BH * 0.06), bot: Math.round(BH * 0.94), l: Math.round(BW * 0.06), r: Math.round(BW * 0.94), rc: Math.round(BW * 0.94), rcTop: BH, w: BW, h: BH });   /* H1 橫式：沒有平台介面，四邊 6%（= reel_text.zone_for） */
  const capZone = z => { if (LAND) return landZone(); const Z = capKs(z).map(t => t.safe), mx = k => Math.max(...Z.map(x => x[k])), mn = k => Math.min(...Z.map(x => x[k])); return { top: mx('top'), bot: mn('bot'), l: mx('l'), r: mn('r'), rc: mn('rc'), rcTop: mn('rcTop') }; };
  const capUnder = z => { if (LAND) return null; const U = capKs(z).map(t => t.under).filter(Boolean); if (!U.length) return null; const top = Math.min(...U.map(u => u.top)), bot = Math.min(...U.map(u => u.bot)); return { top, bot, cy: Math.min(Math.max(Math.min(...U.map(u => u.cy)), top), bot) }; };
  const capZoneKey = S => { const ex = (S && S.export) || {}, T = capTg(), order = (M.store && M.store.data && M.store.data.presets && M.store.data.presets.reel) || ['ig', 'tiktok', 'shorts', 'fb']; const pl = Array.isArray(ex.platforms) ? ex.platforms : [ex.preset]; const ks = order.filter(k => pl.indexOf(k) >= 0 && (!T || T[k])); return ks.length ? ks.join('+') : 'ig'; };   /* = reel_text.zone_key */
  const CAP_MARGIN = 24, CAP_POS = ['under', 'bottom', 'center', 'top', 'custom'];
  const pyRound = v => { const f = Math.floor(v), d = v - f; return d < 0.5 ? f : d > 0.5 ? f + 1 : (f % 2 === 0 ? f : f + 1); };   // Python round（銀行家捨入），跟 reel_text.py 同
  /* 字體（2026-11-16 任務 40a）：style.font＝內建字體 id（core/fonts.json；TLSHARED.fonts／fontFamily）；沒選＝系統預設（跟以前一樣）。字體還沒載好前不量字寬：capLayout 回 null、載好後重畫 */
  let capCtx = null; const capFamily = fid => window.TLSHARED.fontFamily(fid, MAC ? '"PingFang TC","Hiragino Sans GB",sans-serif' : '"Microsoft JhengHei","Microsoft YaHei",sans-serif');
  const capFN = fid => window.TLSHARED.fontAssName(fid);   /* win87：使用者字體用 family（web 是網頁別名 kacha-user-…，libass 找不到＝監視器退回系統字型，輸出卻有）；內建照舊 web→family */
  function capFont(fs, bold, fid) { if (!capCtx) capCtx = document.createElement('canvas').getContext('2d'); capCtx.font = (bold ? 600 : 500) + ' ' + fs + 'px ' + capFamily(fid); return capCtx; }
  function capWrap(text, g, maxw, stroke) {
    const lines = []; const re = /[A-Za-z0-9_\-'.,!?%#@&+/:]+\s*|\s+|[\s\S]/g;
    for (let para of String(text).replace(/\r/g, '').split('\n')) {
      para = para.trim(); if (!para) continue; let cur = '';
      for (const tk of para.match(re) || []) {
        const trial = cur + tk;
        if (cur && g.measureText(trial.trimEnd()).width + 2 * stroke > maxw) {
          if (tk.trim() && '，。、！？：；」』）,.!?:;)》…'.includes(tk[0]) && cur.length > 1) { lines.push(cur.slice(0, -1).trimEnd()); cur = cur.slice(-1) + tk.trimStart(); }
          else { lines.push(cur.trimEnd()); cur = tk.trimStart(); }
        } else cur = trial;
      }
      if (cur.trim()) lines.push(cur.trimEnd());
    }
    return lines;
  }
  function capLayout(text, st, zoneName) {   // = reel_text.layout（1080×1920 基準）
    const T = CAPT(); if (!T) return null; const fid = window.TLSHARED.fontEntry(st.font) ? st.font : null; if (!fid && st.font) window.TLSHARED.fontNotify(st.font);   /* cardb1：下載制字型還沒下載 */
    if (fid && !window.TLSHARED.fontReady(fid)) { window.TLSHARED.fontEnsure(fid).then(() => { M.capKey = ''; M.cardKey = ''; capUpdate(); }); return null; }   // 字體還沒載好：先不量字寬，載好重畫
    const P = T.presets[st.preset] || T.presets.clean, Z = capZone(zoneName), size = clamp(+st.size || 1, 0.6, 1.6);
    const fs = pyRound(P.fs * size), stroke = pyRound((st.bw != null && isFinite(+st.bw) ? clamp(+st.bw, 0, 20) : P.stroke) * size), g = capFont(fs, P.bold, fid);   /* fx2 #18：邊框寬度覆蓋（= reel_text.layout） */
    const padx = P.box ? T.box_pad[0] * size : 0, pady = P.box ? T.box_pad[1] * size : 0;
    const MID = Z.w ? Z.w / 2 : 540; let wide = Math.min(MID - Z.l, Z.r - MID) * 2 - 2 * CAP_MARGIN, narrow = Math.min(MID - Z.l, Z.rc - MID) * 2 - 2 * CAP_MARGIN;
    if (Z.w) wide = narrow = Math.min(wide, 0.7 * Z.w);   /* 橫式一行最寬佔畫面 70%（= reel_text.LAND_CAP_W） */
    const m = g.measureText(LC.t('reel.mon.s.capLayout.01')); const asc = pyRound(m.fontBoundingBoxAscent), desc = pyRound(m.fontBoundingBoxDescent), lh = asc + desc, gap = pyRound(fs * T.line_gap);
    const U = capUnder(zoneName), pos = st.pos === 'under' && !U ? 'bottom' : st.pos, std = pos === 'bottom' || pos === 'center' || pos === 'top'; let cx0 = MID, maxw;
    if (pos === 'under') { cx0 = (Z.l + Z.rc) / 2; wide = (Z.rc - Z.l) - 2 * CAP_MARGIN; } else if (pos === 'custom') cx0 = +st.x;
    const build = maxw => {
      let ls = capWrap(text, g, maxw - 2 * padx, stroke);
      if (ls.length > 1) { let lo = 0.4 * maxw, hi = maxw; for (let k = 0; k < 12; k++) { const mid = (lo + hi) / 2; if (capWrap(text, g, mid - 2 * padx, stroke).length <= ls.length) hi = mid; else lo = mid; } ls = capWrap(text, g, hi - 2 * padx, stroke); }
      return [ls, ls.length * lh + (ls.length - 1) * gap + 2 * stroke + 2 * pady];
    };
    maxw = wide; let [ls, hh] = build(wide); if (!ls.length) return null;
    const place = h => pos === 'top' ? Z.top + CAP_MARGIN : pos === 'center' ? BH / 2 - h / 2 : pos === 'under' ? Math.min(Math.max(U.cy - h / 2, U.top), U.bot - h) : pos === 'custom' ? +st.y - h / 2 : Z.bot - CAP_MARGIN - h;
    let y0 = place(hh);
    if (std && y0 + hh > Z.rcTop) { maxw = narrow; [ls, hh] = build(narrow); y0 = place(hh); if (pos === 'center' && y0 + hh > Z.rcTop) y0 = Math.max(Z.top + CAP_MARGIN, Z.rcTop - hh); }
    y0 = std ? Math.max(Z.top + CAP_MARGIN, y0) : Math.min(Math.max(0, y0), BH - hh);
    const lines = []; let y = y0 + stroke + pady;
    for (const t of ls) { lines.push({ text: t, cx: cx0, cy: y + lh / 2, w: g.measureText(t).width, top: y }); y += lh + gap; }
    const bw = Math.max(...lines.map(l => l.w)) + 2 * stroke + 2 * padx;
    return { lines, fs, stroke, lh, P, padx, pady, maxw, font: fid, box: { x0: cx0 - bw / 2, y0, x1: cx0 + bw / 2, y1: y0 + hh } };
  }
  function capMaxU(st, zone) { const L = capLayout(LC.t('reel.mon.s.capLayout.01'), st, zone); return L ? Math.max(4, Math.floor((L.maxw - 2 * L.stroke - 2 * L.padx) / L.fs)) : 12; }   // = reel_text.max_units
  let csWarned = false;   /* kacha-49：片段自己的 caption_style（舊專案單段覆寫）讀到就忽略，console 記一次（資料不刪） */
  const capStyle = (s, S) => { const c = (S.captions || {}).style || {}, o = {}; if (!csWarned && s.caption_style && Object.keys(s.caption_style).length) { csWarned = true; console.log('[reel] 片段 ' + s.id + ' 有舊的單段字幕樣式（caption_style），已忽略、改用整支影片字幕樣式（資料保留）'); } const m = Object.assign({ preset: 'clean', pos: 'under', size: 1 }, c, o); const T = CAPT(); if (T && !T.presets[m.preset]) m.preset = 'clean'; if (!CAP_POS.includes(m.pos)) m.pos = 'under'; if (m.pos === 'custom' && !(isFinite(+m.x) && isFinite(+m.y))) m.pos = 'under'; m.size = clamp(+m.size || 1, 0.6, 1.6); if (!m.font || !window.TLSHARED.fontEntry(m.font)) delete m.font; if (M.capLive && M.capLive.sid === s.id) Object.assign(m, { pos: 'custom', x: M.capLive.x, y: M.capLive.y }, M.capLive.size != null ? { size: M.capLive.size } : {}); return m; };
  function capItems(s, S, pos, zone) {   // = reel_text.caption_items，只留「現在這一刻」要顯示的（pos＝來源秒）；一行為主：太長切成連續幾句（時間依字寬比例）
    const C = S.captions || {}; if (C.enabled === false || (M.store.capView && !M.store.capView())) return [];   /* W11a #2：CC 鈕關＝只有監視器不疊字幕 */ const src = ['manual', 'auto', 'both'].includes(C.source) ? C.source : 'manual'; const st = capStyle(s, S), out = [];
    const mu = capMaxU(st, zone), TS = window.TLSHARED; let nAuto = 0;
    const TR = C.tr === true && M.store.capTr && M.store.capTr.map, trx = t => TR ? (TR[t.replace(/\s+/g, ' ').trim()] || t) : t;   /* B3：翻譯英文內容開＝有譯文的句子換成譯文（= reel_text.tr_one；對照表鍵＝正規化原文） */
    const ED = capEd(), edk = ED && ED.id === s.id ? ED.k : null, edIt = (st, k) => ({ text: String(ED.val).split('\n').map(x => x.trim()).filter(Boolean).join('\n') || ED.orig, st, k, edit: true, hid: capEmb() });   /* 監視器上正在改的那句：整句照打字內容排版（變形框跟著它）；嵌入模式字由文字框畫（hid＝不疊） */
    if (src === 'auto' || src === 'both') (s.captions_auto || []).forEach((c, k) => { const txt = trx(String(c.text || '').trim()); if (k === edk) { nAuto++; out.push(edIt(st, k)); } else if (txt) { nAuto++; if (!c.hide && !c.card && pos >= c.t0 - 1e-3 && pos < c.t1) for (const q of TS.capSplitTimed(txt, c.t0, c.t1, mu)) if (pos >= q.t0 - 1e-3 && pos < q.t1) out.push({ text: q.text, st, k }); } });
    const man = trx(String(s.caption || '').trim());
    if ((man || edk === -1) && (src === 'manual' || src === 'both')) { const mst = Object.assign({}, st); if (src === 'both' && nAuto) { mst.pos = st.pos === 'top' ? 'center' : 'top'; out.push(edk === -1 ? edIt(mst, -1) : { text: man, st: mst, k: -1 }); }
      else if (edk === -1) out.push(edIt(mst, -1));
      else { const a = +s.in_s || 0, b = +s.out_s || a; const ps = TS.capSplitTimed(man, a, b, mu); const q = ps.find(q => pos >= q.t0 - 1e-3 && pos < q.t1) || (pos >= b ? ps[ps.length - 1] : ps[0]); out.push({ text: q.text, st: mst, k: -1 }); } }
    return out;
  }
  const capHex = h => /^#[0-9a-fA-F]{6}$/.test(h || '') ? [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16)) : null;   // W6：字幕面板自訂顏色 captions.style.color（#RRGGBB）優先，沒有才用樣式原色（= reel_text.py）
  const capC = rgb => '&H' + [rgb[2], rgb[1], rgb[0]].map(v => v.toString(16).toUpperCase().padStart(2, '0')).join('') + '&';
  function capAssOne(text, st, ox, oy, zone) {   // = reel_text.ass_for
    const L = capLayout(text, st, zone); if (!L) return ''; const P = L.P, out = [], FN = capFN(L.font), T = CAPT(), CAP_BOXA = T.box_alpha, CAP_ASSFS = T.ass_fs;
    if (P.box) for (const ln of L.lines) { const x0 = ln.cx - ln.w / 2 - L.padx + ox, x1 = ln.cx + ln.w / 2 + L.padx + ox, y0 = ln.top - L.pady + oy, y1 = ln.top + L.lh + L.pady + oy; out.push(`{\\an7\\pos(0,0)\\shad0\\bord0\\1c&H000000&\\1a&H${Math.round(255 * (1 - CAP_BOXA)).toString(16).toUpperCase().padStart(2, '0')}&\\p1}m ${n1(x0)} ${n1(y0)} l ${n1(x1)} ${n1(y0)} ${n1(x1)} ${n1(y1)} ${n1(x0)} ${n1(y1)}{\\p0}`); }
    for (const ln of L.lines) { const t = window.TLSHARED.fbAss(ln.text.replace(/\\/g, '＼').replace(/\{/g, '｛').replace(/\}/g, '｝'), L.font); out.push(`{\\an5\\pos(${n1(ln.cx + ox)},${n1(ln.cy + oy)})\\fn${FN}\\fs${Math.round(L.fs * CAP_ASSFS)}\\b${P.bold ? 1 : 0}\\bord${n1(L.stroke * 0.75)}\\3c${capC(capHex(st.bc) || P.stroke_fill || [0, 0, 0])}\\shad${L.stroke ? 2 : 0}\\4c&H000000&\\4a&HA0&\\1c${capC(capHex(st.color) || P.fill)}\\1a&H00&}${t}`); }
    return out.join('\n');
  }
  function capNow(hit) {   /* hit＝拖曳命中用（預覽檔上也算位置）；否則只在播原始素材（片段／EDL）時疊，預覽檔不重複疊 */
    if (!M.store.settings || !M.file) return null;   /* P2a：整支預覽檔不燒字幕（輸出才燒）→ 預覽檔上也一律 osd 疊 */
    const s = curClip(); if (!s || !CAPT()) return null; const S = M.store.settings(), zone = capZoneKey(S); const items = capItems(s, S, M.srcPos, zone);
    return items.length ? { items, zone, sid: s.id } : null;
  }
  /* ---------- 調色預覽（mpv 屬性）：story[].color → brightness／contrast／saturation／gamma（-100～100）。
     換算同 core/reel_text.py mpv_eq：brightness＝round((b＋preset 亮度)×100)、contrast＝round((c×preset 對比−1)×100)、saturation＝round((s×preset 飽和−1)×100)、gamma＝preset（底片 +6）。
     暖／冷／底片的冷暖色偏 mpv 屬性做不到（colorbalance）→ 監視器看不到，成片才有。只在「片段」模式套（成片模式播的預覽檔已經調過色）；換片段、離開 Reels 頁歸零 ---------- */
  const CO_PRE = { none: [1, 1, 0, 0], warm: [1, 1.08, 0, 0], cool: [1, 1, 0, 0], vivid: [1.08, 1.25, 0, 0], bw: [1, 0, 0, 0], film: [1, 0.85, 0, 6] };   // [對比乘數, 飽和乘數, 亮度加值, gamma]
  function coEq(c) {
    const o = c || {}, pre = CO_PRE[o.preset] ? o.preset : 'none', P = CO_PRE[pre];
    let b = Number(o.brightness) || 0, ct = o.contrast == null ? 1 : Number(o.contrast), sa = o.saturation == null ? 1 : Number(o.saturation);
    if (!isFinite(ct)) ct = 1; if (!isFinite(sa)) sa = 1;
    const cl = v => Math.max(-100, Math.min(100, Math.round(v)));
    if (M.kcOk) return { brightness: 0, contrast: 0, saturation: 0, gamma: 0 };   /* fx1 ③：shader 畫整段調色（＝輸出），mpv 的 eq 屬性歸零 */
    return { brightness: cl((b + P[2]) * 100), contrast: cl((ct * P[0] - 1) * 100), saturation: cl((sa * P[1] - 1) * 100), gamma: cl(P[3]) };   /* shader 沒載入才用 mpv 屬性近似 */
  }
  function coApply(c, mid) {   /* P2a：只送變了的那個屬性（拖亮度＝每格 1 個指令） */
    const e = coEq(c), o = M.coV || (M.coV = {});
    for (const n of ['brightness', 'contrast', 'saturation', 'gamma']) if (o[n] !== e[n]) { o[n] = e[n]; mpv('set_property', n, e[n]); }
    const k = M.kcOk ? kcStr(c, mid) : KC_OFF; if (k !== (M.shCo || KC_OFF)) { M.shCo = k; shSend(); }   /* #34／fx1 ③：整段調色＝shader 參數（跟旋轉同一次 glsl-shader-opts）；col1：mid＝素材（Log 還原） */
  }
  function colorUpdate() { if (!M.store) return; const s = M.mode === 'clip' || inEdl() ? curClip() : null; let c = s && s.color; if (s && M.lv && M.lv.sid === s.id && M.lv.color) c = Object.assign({}, c || {}, M.lv.color); coApply(s && M.file ? c : null, s && M.file ? s.media : null); skinUpdate(); }   /* 拖調色滑桿中（M.lv.color）播放頭動了也不跳回存檔值 */
  /* ---------- 磨皮 BETA（0.5.87，decisions 2026-11-18）：core/skin.py 依有開磨皮的片段產一份 shader（main.js reel_skin 載進 mpv，MAIN 階段、排在調色前）。
     mpv 的 hook 拿不到 PTS → 一個片段一組臉資料（整段軌跡的聯集），換片段＝glsl-shader-opts 的 sk_row（EDL 段界由 edlcrop.lua 提早換，這裡跟著 time-pos 再對一次）。
     播成片預覽檔（已經燒進去）＝sk_row -1。右欄拖強度／銳利＝sk_lr／sk_la／sk_ls 即時覆寫，放開寫進故事後重產 shader，新 shader 載好才拿掉覆寫（不閃回舊值）。
     store.skin＝{clips:{片段id:{faces, moving, note}}, busy, noFx, loaded, err}；變了 emit('skin')。 ---------- */
  function skinSig() { return JSON.stringify((M.store.story || []).filter(s => s.skin && s.skin.on).map(s => [s.id, s.media, s.in_s, s.out_s, s.skin])); }
  function skinStr() { return skinStrFor((M.mode === 'clip' || inEdl()) && M.file ? curClip() : null); }
  function skinStrFor(s) {   /* xf2s1：任一片段的磨皮參數（第二路用；主路 skinStr＝目前片段） */
    if (!M.sk.loaded) return '';
    const r = s && M.sk.rows[s.id] != null ? M.sk.rows[s.id] : -1;
    const L = M.skLive, lr = L && M.sk.rows[L.sid] != null ? M.sk.rows[L.sid] : -1;
    const on = !L || L.on !== false;   /* sk100：開關即時＝強度／銳利歸零（沒有任何磨皮，shader 不重載） */
    return 'sk_row=' + r + ',sk_lr=' + lr + ',sk_la=' + (L && on ? (+L.amount || 0).toFixed(4) : '0') + ',sk_ls=' + (L && on ? (+L.sharp || 0).toFixed(4) : '0') + ',sk_lb=' + (L && L.blem != null ? (L.blem ? '1.0' : '0.0') : '-1.0');
  }
  function skinUpdate() { const k = skinStr(); if (k !== (M.shSk || '')) { M.shSk = k; shSend(); } }
  function skinPub() { M.store.skin = { clips: M.sk.clips, busy: M.sk.busy, noFx: M.sk.noFx, loaded: M.sk.loaded, err: M.sk.err }; if (M.store.emit) M.store.emit('skin', M.store.skin); }
  let skinT = 0;
  function skinSync(clip) { clearTimeout(skinT); skinT = setTimeout(() => skinRun(clip), clip ? 0 : 350); }
  async function skinRun(clip) {
    const sig = skinSig(); if (!clip && sig === M.sk.sig) return;
    if (!clip && M.sk.sig == null && sig === '[]') { M.sk.sig = sig; skinPub(); return; }   /* 開專案：沒有片段開磨皮＝不必跑 skin.py */
    const call = window.APP && window.APP.call; if (!call) return;
    M.sk.busy = true; skinPub();
    try { if (M.store.flushSave) await M.store.flushSave(); } catch (e) {}   /* skin.py 讀磁碟上的 story.json：先把還沒存的編輯存掉（store 改完 400ms 才存） */
    let r = null; try { r = await call('reel_skin', clip ? { clip } : {}); } catch (e) { r = { error: String(e && e.message || e) }; }
    if (r && r.superseded) return;
    M.sk.busy = false;
    if (!r || r.error) { M.sk.err = String((r && r.error) || LC.t('reel.mon.s.skinRun.01')); if (M.store.toast) M.store.toast(MON_TX.skinErr.replace('{e}', M.sk.err.slice(0, 80))); skinPub(); return; }
    M.sk.err = ''; M.sk.rows = r.rows || {}; M.sk.glsl = r.glsl || ''; M.sk.loaded = !!r.loaded; M.sk.noFx = !!r.noFx;
    Object.assign(M.sk.clips, r.clips || {}); if (!clip) M.sk.sig = sig;
    if (M.skLive && sig === skinSig()) M.skLive = null;   /* 新 shader 已含放開時寫進去的值 */
    edlLua(); skinUpdate(); skinPub();
    if (sig !== skinSig()) skinSync();   /* 跑的期間又改了 */
  }

  function colorReset() { M.coV = null; coApply(null); }
  /* 監視器上拖曳字幕（2026-11-08 作者，跟訪談共用 tlshared.js capDragStart／capGuideAss）：只在片段模式（成片模式播的預覽檔字幕已燒進去）。
     命中＝目前顯示那句的字塊；拖曳中 M.capLive 讓這段改用 custom 位置即時重畫、osd-overlay 7805 畫參考線（安全框、置中線、字塊框）；
     放開寫入：這段有自己的位置（caption_style.pos）→ 改這段（store.edit）；否則改全域（store.editCapStyle，兩者都可復原）；吐司「已移動字幕」 */
  const CAP_GUIDE = 7805;
  function capVidRect() { const r = E.box.getBoundingClientRect(), g = simGeom(); return { left: r.left + g.ox / g.rx * r.width, top: r.top + g.oy / g.ry * r.height, width: BW / g.rx * r.width, height: BH / g.ry * r.height }; }
  /* 雙擊監視器上的字幕＝出變形框，同時就地改字（store.capEdit；作者 2026-12-03）。框照原本規則：拖角＝縮放、框內空白＝移動（字幕沒有旋轉把手）；
     點字上＝移游標／選字；把手跟文字框重疊時把手優先。Enter 確定、Esc 取消（兩者都一起收框）。
     雙擊的兩下單擊裡第一下照舊切播放，第二下不再切；記第一下按下時指的那句與時間（播放中雙擊時畫面可能已經往前），開框時暫停並跳回那裡 */
  const capEd = () => { const e = M.store && M.store.capEditing && M.store.capEditing(); return e && e.mode === 'mon' ? e : null; };
  const capEmb = () => !!(window.TLSHARED.monEmbed && window.TLSHARED.monEmbed());   /* 網頁畫得到影片上（Mac 墊底／Windows 挖洞）。沒有嵌入＝mpv 蓋在網頁上：文字框放監視器外、字照樣由 mpv 即時疊 */
  function capHitAt(ev) {
    const c = capNow(true); if (!c) return null; const vr = capVidRect(), x = (ev.clientX - vr.left) / vr.width * BW, y = (ev.clientY - vr.top) / vr.height * BH;
    for (const it of c.items) { const L = capLayout(it.text, it.st, c.zone); if (!L) continue; const b = L.box; if (x >= b.x0 - 12 && x <= b.x1 + 12 && y >= b.y0 - 12 && y <= b.y1 + 12) return { sid: c.sid, k: it.k, text: it.text, st: it.st, zone: c.zone }; }
    return null;
  }
  function capNote(ev) {
    if (ev.button !== 0) return; const h = capHitAt(ev), p = M.capDown, now = performance.now();
    if (p && now - p.last < 600 && Math.hypot(ev.clientX - p.x, ev.clientY - p.y) < 8) { p.n++; p.last = now; return; }
    M.capDown = h ? Object.assign(h, { n: 1, last: now, x: ev.clientX, y: ev.clientY, t: M.store.view.t || 0 }) : null;
  }
  function capDblEdit(ev) {
    if (M.pk || !M.store.capEdit) return false;
    const p = M.capDown, h = p && performance.now() - p.last < 1500 && Math.hypot(ev.clientX - p.x, ev.clientY - p.y) < 8 ? p : capHitAt(ev); if (!h) return false;
    { const top = gzHits(gzPt(ev))[0]; if (top && top.kind === 'card') return false; }   /* 字卡蓋在字幕上＝照舊出字卡的框 */
    M.capDown = null; const locked = M.store.capLocked && M.store.capLocked(); gzSelect({ kind: 'cap', id: 'cap' });
    if (locked) return true;   /* V1 鎖著＝只出框（字幕樣式不屬於片段，照舊可調），不改字 */
    const t = h.t != null ? h.t : M.store.view.t || 0, tg = M.tgP; M.tgP = null;
    const stop = () => { mpv('set_property', 'pause', true); M.paused = true; }; stop();
    const at = { x: ev.clientX, y: ev.clientY };
    M.store.capEdit({ id: h.sid, k: h.k, mode: 'mon', place: (box, ta) => capEdPlace(box, ta, h), keep: capEdKeep, done: () => gzSelect(null),
      caret: ta => { const c = document.caretPositionFromPoint && document.caretPositionFromPoint(at.x, at.y); return c && c.offsetNode === ta ? c.offset : ta.value.length; } });
    gzDraw();
    Promise.resolve(tg).catch(() => {}).then(async () => { stop(); if (Math.abs((M.store.view.t || 0) - t) > 0.05) await seekStory(t); M.capKey = ''; capUpdate(); gzDraw(); });
    return true;
  }
  function capEdNow() { const c = capNow(true), it = c && c.items.find(q => q.edit); return it ? { it, zone: c.zone, L: capLayout(it.text, it.st, c.zone) } : null; }
  const capEdGap = L => (L.lines.length > 1 ? L.lines[1].top - L.lines[0].top - L.lh : L.fs * CAPT().line_gap);
  function capOnText(p) { const n = capEdNow(); if (!n || !n.L) return false; const L = n.L, g = capEdGap(L) / 2, x = 3 * gzK(); return L.lines.some(l => Math.abs(p.x - l.cx) <= l.w / 2 + x && p.y >= l.top - g && p.y <= l.top + L.lh + g); }
  function capEdKeep(ev) {   /* 改字中按在監視器畫面上：框／把手上＝不收（交給變形框的拖曳）；框外＝確定，這一下照舊 */
    if (!(ev.target.closest && ev.target.closest('.rm-box'))) return false; const g = M.gz && gzGeom(M.gz); return !!(g && gzHit(g, gzPt(ev)));
  }
  function capEdWire(ta) {   /* 文字框蓋在框上面：把手（優先）與字旁空白轉給變形框，字上留給文字框移游標／選字 */
    if (ta.__capWired) return; ta.__capWired = true;
    const at = ev => { const g = capEmb() && M.gz && gzGeom(M.gz); if (!g) return null; const p = gzPt(ev), h = gzHit(g, p); return h && (h !== 'move' || !capOnText(p)) ? h : null; };
    ta.addEventListener('pointerdown', ev => { if (ev.button === 0 && at(ev)) gzDown(ev); });
    ta.addEventListener('pointermove', ev => { const h = at(ev); ta.style.cursor = !h ? '' : h === 'move' ? 'move' : h === 'ne' || h === 'sw' ? 'nesw-resize' : 'nwse-resize'; });
  }
  function capEdPlace(box, ta, h) {   /* 嵌入模式：透明文字框疊在字幕上，字型／字級／行高／顏色／描邊照成品；沒嵌入：放監視器下方（上方）的一般文字框 */
    const hint = box.querySelector('.caped-hint'), emb = capEmb(); box.classList.toggle('caped-mon', emb); box.classList.toggle('caped-tl', !emb);
    if (!emb) { const r = M.el.getBoundingClientRect(), w = Math.round(Math.min(innerWidth - 16, Math.max(320, r.width))); box.style.width = w + 'px'; ta.style.height = 'auto'; ta.style.height = (ta.scrollHeight + ta.offsetHeight - ta.clientHeight) + 'px';
      const H = box.offsetHeight, top = r.bottom + 4 + H <= innerHeight - 8 ? r.bottom + 4 : r.top - H - 4;
      box.style.left = Math.round(Math.max(8, Math.min(innerWidth - w - 8, r.left + r.width / 2 - w / 2))) + 'px'; box.style.top = Math.round(Math.max(8, Math.min(innerHeight - H - 8, top))) + 'px'; return; }
    capEdWire(ta); hint.dataset.layer = 'popover';
    const n = capEdNow(), zone = n ? n.zone : h.zone, st = n ? n.it.st : h.st, L = n ? n.L : capLayout(h.text, h.st, zone); if (!L) return;
    const vr = capVidRect(), k = vr.width / BW, P = L.P, gap = capEdGap(L);
    const rgb = (a, d) => 'rgb(' + (Array.isArray(a) ? a : d).join(',') + ')', fill = /^#[0-9a-fA-F]{6}$/.test(st.color || '') ? st.color : rgb(P.fill, [255, 255, 255]), sc = /^#[0-9a-fA-F]{6}$/.test(st.bc || '') ? st.bc : rgb(P.stroke_fill, [0, 0, 0]);
    const sw = L.stroke ? Math.max(1, L.stroke * k) : 0, sh = []; if (sw) for (let i = 0; i < 16; i++) { const a = i * Math.PI / 8; sh.push((Math.cos(a) * sw).toFixed(2) + 'px ' + (Math.sin(a) * sw).toFixed(2) + 'px 0 ' + sc); }
    Object.assign(ta.style, { fontFamily: capFamily(L.font), fontWeight: P.bold ? '600' : '500', fontSize: (L.fs * k).toFixed(2) + 'px', lineHeight: ((L.lh + gap) * k).toFixed(2) + 'px', color: fill, textShadow: sh.join(','), background: P.box ? 'rgba(0,0,0,' + CAPT().box_alpha + ')' : 'transparent' });
    const w = Math.ceil(Math.max(...L.lines.map(l => l.w)) * k) + 4; box.style.width = w + 'px';
    ta.style.height = 'auto'; ta.style.height = ta.scrollHeight + 'px';
    const cx = (L.box.x0 + L.box.x1) / 2, top = vr.top + (L.lines[0].top - gap / 2) * k;
    box.style.left = (vr.left + cx * k - w / 2).toFixed(1) + 'px'; box.style.top = top.toFixed(1) + 'px';
    box.style.setProperty('--caped-hint', Math.round(Math.max(0, vr.top + (L.box.y1 + 8) * k + 30 - top - ta.offsetHeight)) + 'px');   /* 說明列讓開框與下角把手 */
  }
  function capTryDrag(ev) {
    const c = capNow(true); if (!c) return false; const s = curClip(); let hit = null, entered = false;
    const vr = capVidRect();
    for (const it of c.items) { const L = capLayout(it.text, it.st, c.zone); if (!L) continue; const b = L.box; const x = (ev.clientX - vr.left) / vr.width * BW, y = (ev.clientY - vr.top) / vr.height * BH; if (x >= b.x0 - 12 && x <= b.x1 + 12 && y >= b.y0 - 12 && y <= b.y1 + 12) { hit = { it, L }; break; } }
    if (!hit) return false; const b = hit.L.box, Z = capZone(c.zone);
    const safe = { x0: Z.l / BW, y0: Z.top / BH, x1: Z.r / BW, y1: Z.bot / BH };
    const d = window.TLSHARED.capDragStart(ev, { rect: capVidRect, box: { cx: (b.x0 + b.x1) / 2 / BW, cy: (b.y0 + b.y1) / 2 / BH, w: (b.x1 - b.x0) / BW, h: (b.y1 - b.y0) / BH }, safe,
      onMove: d => { if (!M.paused) { mpv('set_property', 'pause', true); M.paused = true; }
        entered = true;   /* P2a：字幕一律 osd 疊（預覽檔不燒）→ 拖字幕不換畫面 */
        M.capLive = { sid: s.id, x: Math.round(d.cx * BW), y: Math.round(d.cy * BH) }; const q = { cx: d.cx, cy: d.cy, w: d.w, h: d.h, snapX: d.snapX, snapY: d.snapY };
        co('cap', () => { M.capKey = ''; capUpdate(); const g = simGeom(); l4Osd(CAP_GUIDE, window.TLSHARED.capGuideAss({ RX: g.rx, RY: g.ry, vx: g.ox, vy: g.oy, w: BW, h: BH, safe, box: { cx: q.cx, cy: q.cy, w: q.w, h: q.h }, snapX: q.snapX, snapY: q.snapY }), g.rx, g.ry); }); },
      onEnd: d => {
        const live = M.capLive; M.capLive = null; l4Osd(CAP_GUIDE, ''); M.capKey = '';
        if (!d.moved || d.cancel || !live) { capUpdate(); if (entered) afterEdit(); if (!d.moved && !d.cancel && !(M.capDown && M.capDown.n > 1)) M.tgP = togglePlay(); return; }
        const own = false, patch = { pos: 'custom', x: live.x, y: live.y };
        if (own) M.store.edit(LC.t('reel.mon.s.onEnd.01'), st => { const x = st.find(q => q.id === s.id); if (x) x.caption_style = Object.assign({}, x.caption_style || {}, patch); });
        else if (M.store.editCapStyle) M.store.editCapStyle(LC.t('reel.mon.s.onEnd.01'), patch);
        capUpdate(); afterEdit(); if (M.store.toast) M.store.toast(LC.t('reel.mon.c.onEnd.01', { v: (own ? LC.t('reel.mon.s.onEnd.02') : LC.t('reel.mon.s.onEnd.03')) + '' }));
      } });
    return !!d;
  }
  function capClear() { if (M.capKey === 'none') return; M.capKey = 'none'; return mpv('osd-overlay', CAP_ID, 'none', '', 0, 0, 0, 'no', 'no'); }
  function capUpdate() {
    cardUpdate();   /* kacha-44：字卡跟著同一批時機重畫（換檔、改設定、選取…；播放中另外聽 'time'） */
    if (!M.store) return; const web = txMode(), c0 = capNow(), shown = c0 ? c0.items.filter(q => !q.hid) : [], c = shown.length ? Object.assign({}, c0, { items: shown }) : null;
    if (web) {   /* CAP：網頁合成器畫（mpv 的 7802 在切換時已清掉） */
      const k = c ? JSON.stringify(c) : 'none'; if (k === M.txCapK) return; M.txCapK = k; M.capKey = k;
      const ff = []; if (c) c.items.forEach(it => { const f = it.st && it.st.font; if (f && window.TLSHARED.fontEntry(f) && ff.indexOf(f) < 0) ff.push(f); }); M.capFF = ff;
      M.tx.cap = c; txDirty(); return;
    }
    if (!c) { capClear(); return; }
    const g = simGeom(); const k = [JSON.stringify(c), g.rx, g.ry].join('|'); if (k === M.capKey) return; M.capKey = k;
    const ff = []; c.items.forEach(it => { const f = it.st && it.st.font; if (f && window.TLSHARED.fontEntry(f) && ff.indexOf(f) < 0) ff.push(f); }); M.capFF = ff; fontSync();   /* 內建字體：同畫面每句各用自己的字體（字卡用到的一起算，fontSync）；main.js 把用到的幾套複製進 fonts_active 再給 mpv（libass 只讀這幾套） */
    const live = M.capLive; Promise.resolve(mpv('osd-overlay', CAP_ID, 'ass-events', c.items.map(it => capAssOne(it.text, it.st, g.ox, g.oy, c.zone)).join('\n'), g.rx, g.ry, 0, 'no', 'no')).then(() => { if (live) M.capAck = performance.now(); }, () => {});   /* kacha-63（kacha-66 移植）：字幕拖曳／變形框重畫套用到 mpv 的時間（量即時用） */
  }
  /* ---------- 字卡（kacha-44）：osd-overlay 7806（字卡）＋7807（選到時的框／拖曳參考線）。版面與特效公式＝core/reel_text.py card_layout／card_state：
     行高＝字級×1.25、每行以 (x, 行中心) 置中；ASS 字級＝px×該字體 (winAscent+winDescent)/unitsPerEm（core/fonts.json asr；libass 依 OS/2 win 量字高，Pillow 依 em，這樣同字級同大小）；
     特效不用 \t：每次時間更新照 card_state 算當下的透明度／縮放／位移／打到第幾字重畫（輸出逐格畫同一公式）。整支影片預覽檔字卡已燒進去 → 不疊，只畫選取框 ---------- */
  const CARD_ID = 7806, CARD_SEL = 7807, CARD_IN = 0.4, CARD_OUT = 0.3, CARD_LH = 1.25, CARD_BF = 1;   /* CARD_BF：Pillow stroke_width＝libass \bord（ffmpeg ass 濾鏡實測 1.0 等寬；字幕的 0.75 是另一組校正） */
  const cardList = () => (M.store.data && Array.isArray(M.store.data.cards)) ? M.store.data.cards : [];
  const ease3 = e => 1 - Math.pow(1 - e, 3), r3 = v => Math.round(v * 1000) / 1000;
  function cardState(u, dur, fx, n) {   // = reel_text.card_state
    const fi = (fx && fx.in) || 'none', fo = (fx && fx.out) || 'none'; let a = 1, sc = 1, dy = 0, k = n; const e = clamp(u / CARD_IN, 0, 1);
    if (fi === 'type') { const T = Math.min(1.5, Math.max(0.3, 0.08 * n)); k = Math.min(n, Math.max(1, Math.ceil(n * u / T - 1e-9))); }
    else if (fi === 'fade') a = e;
    else if (fi === 'zoom') { a = e; sc = 0.6 + 0.4 * ease3(e); }
    else if (fi === 'slide') { a = e; dy = (1 - ease3(e)) * 120; }
    else if (fi === 'pop') { a = clamp(u / 0.12, 0, 1); sc = e < 0.6 ? 1.15 * ease3(e / 0.6) : 1.15 - 0.15 * (e - 0.6) / 0.4; }
    if (fo === 'fade') a *= clamp((dur - u) / CARD_OUT, 0, 1);
    return [r3(a), r3(sc), Math.round(dy * 10) / 10, k];
  }
  let cardCtx = null;
  const cardFid = st => (st && st.font && window.TLSHARED.fontEntry(st.font)) ? st.font : null;
  function cardLayout(c, sc, dy, k) {   // = reel_text.card_layout（1080×1920 基準）
    if (CRv2(c)) { const CR = window.CardRender; if (!CR.ready()) return null; const b = CR.bbox(c), s = sc == null ? 1 : sc, cy = +c.y + (dy || 0);   /* card87：v2 字卡只要範圍（命中、選取框、變形框） */
      return { lines: [], fs: 0, bw: 0, lh: 0, box: null, fid: null, v2: true, bb: [+c.x + b[0] * s, cy + b[1] * s, +c.x + b[2] * s, cy + b[3] * s] }; }
    const st = c.style || {}, fid = cardFid(st); if (!fid && st.font) window.TLSHARED.fontNotify(st.font);
    if (fid && !window.TLSHARED.fontReady(fid)) { window.TLSHARED.fontEnsure(fid).then(() => { M.cardKey = ''; cardUpdate(); }); return null; }
    const fs = (+st.size || 96) * sc, bw = (st.bw == null || !isFinite(+st.bw) ? 4 : clamp(+st.bw, 0, 40)) * sc;   /* CAP：沒寫邊框寬＝4（= reel_text.card_style 預設；以前當 0，監視器少畫描邊、底框小一圈） */
    if (!cardCtx) cardCtx = document.createElement('canvas').getContext('2d');
    cardCtx.font = (fid ? 400 : 600) + ' ' + Math.max(1, Math.round(fs)) + 'px ' + capFamily(fid);   /* CAP：粗體＝600（輸出 Pillow 用 PingFang TC Semibold；700 在 Chromium 會再假粗一次＝監視器字比輸出粗，寬度不變） */
    const raw = String(c.text || '').split('\n'), n = raw.length, lh = fs * CARD_LH, y0 = (+c.y) + dy - n * lh / 2; let left = k == null ? 1e9 : k;
    const lines = raw.map((t, i) => { const vis = t.slice(0, Math.max(0, left)); left -= t.length; const w = t ? cardCtx.measureText(t).width : 0, wv = vis ? cardCtx.measureText(vis).width : 0; return { text: vis, cx: +c.x - w / 2 + wv / 2, fx0: +c.x - w / 2, cy: y0 + lh * (i + 0.5), w }; });   /* 打字機：已打出的字從整行左緣開始 */
    const mw = Math.max(0, ...lines.map(l => l.w)), padx = fs * 0.35 + bw, pady = fs * 0.12 + bw;
    const box = st.box ? [c.x - mw / 2 - padx, y0 - pady, +c.x + mw / 2 + padx, y0 + n * lh + pady] : null;
    const bb = box || [c.x - mw / 2, y0, +c.x + mw / 2, y0 + n * lh];
    return { lines, fs, bw, lh, box, fid, bb };
  }
  const cardAsr = fid => { const e = fid && window.TLSHARED.fontEntry(fid); return (e && +e.asr) || (MAC ? 1.40 : 1.33); };
  const cardEsc = t => t.replace(/\\/g, '＼').replace(/\{/g, '｛').replace(/\}/g, '｝');
  const CARD_TX = { ph: LC.t('reel.mon.card.ph') };   /* fx2 #9 字串表：空白字卡（編輯中）在監視器的淡灰佔位字（≤8 字；跟右欄文字框佔位字同一句） */
  function cardEff(c0, u, full) {   /* v1 字卡在 u 秒的實際樣子（= reel_text.seg_cards 那一格：關鍵影格補間、特效狀態、不透明度）→ {c, s, a, sc}；ASS（mpv）與網頁合成器（CAP）共用 */
    const KF = window.TLSHARED.KF; let c = c0; if (KF.any(c)) c = Object.assign({}, c, { x: KF.value('card', c, 'x', u), y: KF.value('card', c, 'y', u), rot: KF.value('card', c, 'rot', u), style: Object.assign({}, c.style || {}, { size: KF.value('card', c, 'size', u) }) });   /* kacha-56 */
    if (full && !String(c.text || '').trim()) c = Object.assign({}, c, { text: CARD_TX.ph, style: Object.assign({}, c.style || {}, { color: '#9A9A9A', color2: '', box: false, bw: 0, shadow: 'none' }) });   /* fx2 #9：允許暫時空白 → 淡灰佔位 */
    const n = String(c.text || '').replace(/\n/g, '').length, s = full ? [1, 1, 0, n] : cardState(u, +c.dur || 3, c.fx || {}, n), a = s[0] * (KF.any(c0) || c.opacity != null ? Math.max(0, Math.min(1, KF.value('card', c0, 'opacity', u))) : 1);
    return { c, s, a, sc: s[1] };
  }
  function cardAss(c, u, ox, oy, full) {   // 一張字卡在 u 秒（字卡開始後）的 ASS 事件（1080×1920 座標＋偏移）；full＝編輯中（fx2 #8：忽略進出場特效、完整顯示，只影響預覽）
    const E1 = cardEff(c, u, full), s = E1.s, a = E1.a, sc = E1.sc; c = E1.c;
    if (a <= 0.004 || sc < 0.02) return '';
    const L = cardLayout(c, sc, s[2], s[3]); if (!L) return ''; const st = c.style || {}, out = [];
    const FE = L.fid && window.TLSHARED.fontEntry(L.fid), ady = (FE && +FE.ady) || 0, FN = capFN(L.fid), fsA = Math.round(L.fs * cardAsr(L.fid) * 10) / 10, bold = L.fid ? 0 : 1, fsFb = Math.round(L.fs * ((window.TLSHARED.fontFb() || {}).asr || (MAC ? 1.40 : 1.33)) * 10) / 10, sd = Math.max(2, L.fs * 0.06), dep = Math.max(3, L.fs * 0.07);
    if (L.box) out.push(`{\\an7\\pos(0,0)\\shad0\\bord0\\1c${assC(st.box_color || '#000000')}\\1a${assA((st.box_alpha == null ? 0.6 : +st.box_alpha) * a)}\\p1}${pathRect(L.box[0] + ox, L.box[1] + oy, L.box[2] - L.box[0], L.box[3] - L.box[1], (+st.radius || 0) * sc)}{\\p0}`);
    const sh = st.shadow === '3d' ? `\\xshad${n1(dep * 0.5)}\\yshad${n1(dep)}\\4c${assC(st.bc || '#1A1A1A')}\\4a${assA(a)}` : st.shadow === 'none' ? '\\shad0' : `\\shad${n1(sd)}\\4c&H000000&\\4a${assA(0.5 * a)}`;
    for (const ln of L.lines) {
      if (!ln.text) continue; const t = window.TLSHARED.fbAss(cardEsc(ln.text), L.fid, fsA, fsFb), x = n1(ln.cx + ox), y = n1(ln.cy + oy + ady * L.fs);
      out.push(`{\\an5\\pos(${x},${y})\\fn${FN}\\fs${fsA}\\b${bold}\\bord${n1(L.bw * CARD_BF)}\\3c${assC(st.bc || '#1A1A1A')}\\3a${assA(a)}${sh}\\1c${assC(st.color || '#FFFFFF')}\\1a${assA(a)}}${t}`);
      if (st.color2) { const gx0 = ln.fx0 + ox, gy0 = ln.cy - L.lh / 2 + oy, gx1 = gx0 + ln.w, gy1 = gy0 + L.lh;
        out.push(`{\\an5\\pos(${x},${y})\\fn${FN}\\fs${fsA}\\b${bold}\\bord0\\shad0\\1c${assC(st.color2)}\\1a${assA(a)}\\clip(m ${n1(gx0)} ${n1(gy0 + L.lh * 0.62)} l ${n1(gx1)} ${n1(gy0 + L.lh * 0.30)} ${n1(gx1)} ${n1(gy1)} ${n1(gx0)} ${n1(gy1)})}${t}`); }
    }
    const rot = +c.rot || 0;   /* kacha-54：字卡旋轉＝以字卡中心順時針（ASS \frz 逆時針為正 → 取負） */
    if (Math.abs(rot) >= 0.05) { const org = '\\org(' + n1(+c.x + ox) + ',' + n1(+c.y + s[2] + oy) + ')\\frz' + n1(-rot); return out.map(e => '{' + org + e.slice(1)).join('\n'); }
    return out.join('\n');
  }
  function fontSync() {   /* 預覽 mpv 的字體資料夾＝字幕＋字卡用到的內建字體聯集（main.js fontsActiveSync）；沒變不送 */
    const u = []; for (const f of (M.capFF || []).concat(M.cardFF || [])) if (u.indexOf(f) < 0) u.push(f);
    const k = u.join(','); if (k === M.ffKey) return; M.ffKey = k;
    Promise.resolve(mpv.apply(null, ['font'].concat(u))).then(() => { if (M.ffKey !== k) return;   /* mpv 每個 osd-overlay 有自己的 libass，建立時才讀 osd-fonts-dir：字體資料夾換好後先移除（'none'＝銷毀）再重建，新字體才會生效 */
      mpv('osd-overlay', CARD_ID, 'none', '', 0, 0, 0, 'no', 'no'); mpv('osd-overlay', CAP_ID, 'none', '', 0, 0, 0, 'no', 'no'); M.cardOn = false; M.cardKey = ''; M.capKey = ''; cardUpdate(); capUpdate(); }, () => {});
  }
  const cardVis = (L, t) => L.filter(c => t >= (+c.start_s || 0) - 1e-3 && t < (+c.start_s || 0) + (+c.dur || 3));
  /* ---------- card87 字卡 v2：desktop/reel/card_render.js 畫成監視器像素的點陣 → mpv overlay-add（main.js cardOvl；id 0～31＝看得到的 v2 字卡依序）。
     狀態＝reel_text.card_v2_frame（cardState＋關鍵影格 x／y／大小 %／旋轉／不透明度），跟輸出同一支畫法、同一組數字；只差像素比例（監視器像素寬／1080）。
     同狀態不重送（M.ovl[i]＝上次送的鍵）；字型或貼圖還沒好＝先不畫、好了再畫。overlay 在所有 ASS 疊圖上面（mpv 規則），選取框／變形框畫在字卡外圍所以看得到。 */
  const CRv2 = c => !!(window.CardRender && window.CardRender.isV2(c));
  const OVL_MAX = 32;
  const cardBody = c => JSON.stringify([c.layers, c.fields, c.palette, c.stack]);   /* 不能用物件當快取鍵：右欄改字是就地改同一個物件 */
  function cardV2State(c, u, full) {   /* = reel_text.card_v2_frame */
    const KF = window.TLSHARED.KF, CR = window.CardRender, s = full ? [1, 1, 0, 1e9] : cardState(u, +c.dur || 3, c.fx || {}, CR.chars(c)), any = KF.any(c);
    const op = any || c.opacity != null ? clamp(KF.value('card', c, 'opacity', u), 0, 1) : 1;
    let sc = s[1], dy = s[2], rot = any ? KF.value('card', c, 'rot', u) : +c.rot || 0;
    if (!full && c.fx && c.fx.loop) { const l = CR.loopCard(c, u); sc = r3(sc * l[1]); dy = Math.round((dy + l[0]) * 10) / 10; rot += l[2]; }   /* cardb2：整張循環（沒有圖層標 lp）；分層的放第 9 格 */
    const out = [r3(s[0] * op), sc, dy, s[3], Math.round((any ? KF.value('card', c, 'x', u) : +c.x) * 10) / 10, Math.round((any ? KF.value('card', c, 'y', u) : +c.y) * 10) / 10,
      Math.round((any ? KF.value('card', c, 'size', u) : +((c.style || {}).size) || 100) * 10) / 10, Math.round(rot * 100) / 100];
    if (!full) { const ly = CR.layerAnim(c, u, +c.dur || 3); if (ly.length) out.push(ly); }
    return out;
  }
  /* cardb2 霧面玻璃預覽（＝輸出 reel_render glass_parts 的底下畫面模糊）：影片像素只有 mpv 看得到（字卡點陣在 mpv 之上或網頁合成器），
     所以模糊在 kgrot.glsl 的 "kacha glass" pass 做：這裡從字卡玻璃遮罩（CardRender.render 的 mask，輸出同一張）量出範圍／圓角／強度（＝字卡當下不透明度），
     以 glsl-shader-opts 的 kgl1_／kgl2_ 送（最多 2 張）。形狀＝圓角矩形近似；夾在影片與網頁字卡之間的 V2 疊加影像不會被模糊（輸出會）。 */
  const GL_MAX = 2;
  function glassBlur(c) { let b = 0; for (const L of c.layers || []) if (L.type === 'shape' && L.on !== false) for (const e of L.fx || []) if (e.t === 'glass' && e.on !== false) b = Math.max(b, e.blur == null ? 22 : +e.blur || 0); return b; }
  function glassOf(c, r, s, g) {   /* r＝CardRender.render 的結果；s＝每 1080 單位幾個像素；g＝simGeom（視窗＝rx×ry 單位）→ {x0,y0,x1,y1,r,s,a}（視窗比例）｜null */
    const bl = glassBlur(c); if (!r || !r.mask || !(bl > 0) || !(s > 0) || !g || !(g.rx > 0 && g.ry > 0)) return null;
    const m = r.mask, q = Math.min(1, 256 / Math.max(m.width, m.height)), w = Math.max(1, Math.round(m.width * q)), h = Math.max(1, Math.round(m.height * q));
    const t = M.glC || (M.glC = document.createElement('canvas')); t.width = w; t.height = h; const x = t.getContext('2d', { willReadFrequently: true }); x.clearRect(0, 0, w, h); x.drawImage(m, 0, 0, w, h);
    const d = x.getImageData(0, 0, w, h).data; let x0 = w, y0 = h, x1 = -1, y1 = -1, mx = 0;
    for (let j = 0; j < h; j++) for (let i = 0; i < w; i++) { const a = d[(j * w + i) * 4 + 3]; if (a > mx) mx = a; if (a > 100) { if (i < x0) x0 = i; if (i > x1) x1 = i; if (j < y0) y0 = j; if (j > y1) y1 = j; } }
    if (x1 < x0 || mx < 6) return null;
    let k = 0; while (k < Math.min(x1 - x0, y1 - y0) / 2 && d[((y0 + k) * w + x0 + k) * 4 + 3] <= 128) k++;   /* 圓角：左上角沿對角線到第一個實心點＝r(1−1/√2) */
    const rad = Math.min(k / 0.2929, (x1 - x0 + 1) / 2, (y1 - y0 + 1) / 2), u = v => v / q / s;   /* 遮罩像素 → 1080 單位 */
    return { x0: (u(x0) + r.x / s + g.ox) / g.rx, y0: (u(y0) + r.y / s + g.oy) / g.ry, x1: (u(x1 + 1) + r.x / s + g.ox) / g.rx, y1: (u(y1 + 1) + r.y / s + g.oy) / g.ry, r: u(rad) / g.rx, s: bl / g.rx, a: mx / 255 };
  }
  function glassApply(list) {   /* 送給 shader；沒玻璃＝全 0（pass 直接放行） */
    const a = M.kcOk ? list.filter(Boolean).slice(0, GL_MAX) : []; let o = '';
    for (let i = 0; i < GL_MAX; i++) { const e = a[i], n = 'kgl' + (i + 1) + '_'; o += e ? ',' + n + 'x0=' + e.x0.toFixed(4) + ',' + n + 'y0=' + e.y0.toFixed(4) + ',' + n + 'x1=' + e.x1.toFixed(4) + ',' + n + 'y1=' + e.y1.toFixed(4) + ',' + n + 'r=' + e.r.toFixed(4) + ',' + n + 's=' + e.s.toFixed(5) + ',' + n + 'a=' + e.a.toFixed(3) : ',' + n + 'a=0'; }
    if (o !== (M.shGl || '')) { M.shGl = o; shSend(); }
  }
  function cardOvlSync(list, t, g, ed) {
    const CR = window.CardRender; M.ovl = M.ovl || []; M.glS = M.glS || []; const ops = [], mw = monWin();
    const f = mw.px > 0 ? mw.px / g.rx : 0, W = BW * f, ox = g.ox * f, oy = g.oy * f; let n = 0;
    if (f > 0 && CR && CR.ready()) for (const c of list) {
      if (n >= OVL_MAX) break; const i = n++, full = c.id === ed;
      if (!CR.has(c)) { M.glS[i] = null; CR.prep(c).then(() => { M.ovl = []; cardUpdate(); }); continue; }
      const st = cardV2State(c, t - (+c.start_s || 0), full), key = [cardBody(c), st.join(','), Math.round(W * 10), Math.round(ox), Math.round(oy), full ? 1 : 0].join('|');
      if (M.ovl[i] === key) continue; M.ovl[i] = key;
      const r = CR.render(c, st, W, { full }); if (!r) { M.glS[i] = null; ops.push({ id: i, off: true }); continue; }
      M.glS[i] = glassOf(c, r, f, g);
      ops.push({ id: i, x: Math.round(r.x + ox), y: Math.round(r.y + oy), w: r.w, h: r.h, data: CR.bgra(r.canvas) });
    }
    for (let i = n; i < OVL_MAX; i++) { M.glS[i] = null; if (M.ovl[i]) { M.ovl[i] = ''; ops.push({ id: i, off: true }); } }
    glassApply(M.glS.slice(0, n));
    if (ops.length) { M.ovlSent = (M.ovlSent || 0) + ops.length; const t0 = performance.now(); Promise.resolve(M.store.call('card_ovl', { ops })).then(r => { M.ovlLat = performance.now() - t0; M.ovlRes = r;
      const bad = r && Array.isArray(r.res) && r.res.find(x => x.error || (x.r && x.r.error)); if (bad && !M.ovlWarned) { M.ovlWarned = true; console.warn('card_ovl', JSON.stringify(bad)); if (M.store.toast) M.store.toast(MON_TX.cardOvl); } }, () => {}); }   /* 這台 mpv 不吃 overlay-add 檔案（Windows 待驗）＝吐司一次，輸出不受影響 */
  }
  /* ---------- CAP：字幕＋字卡畫進網頁合成器（Mac under；內部開發報告）----------
     層序＝輸出 stage2：mpv（V1）< 合成器 V2…Vn < 字幕 < 字卡（cards.json 順序，v1／v2 混排，後面的在上）。
     字幕／v1 字卡＝照 core/reel_text.py render_png／card_png 的畫法用 canvas 2D 畫（版面沿用 capLayout／cardLayout＝layout／card_layout）；v2＝CardRender.render（輸出同一支）。
     畫在離屏 canvas（M.txc，大小＝合成器 canvas＝影片矩形×DPR，1080×1920 基準乘 k），ovFrame 把它當最上層貼圖疊（overlay_gl frame top）。
     走網頁＝ovCan()（Mac under、沒彈出）且 WebGL2 開得起來——不論有沒有 V2（不然 V2 進出時字幕在 libass／canvas 兩種畫法間跳）；其他情況照舊 mpv OSD。
     編輯輔助（選取框、拖曳參考線、變形框、平台介面模擬）仍是 mpv OSD（設計 §二 L4）。 */
  function txMode() {
    const on = !!(ovCan() && E.ovc && ovGlInit());
    if (on !== !!M.txOn) {
      M.txOn = on; M.capKey = ''; M.cardKey = ''; M.txCapK = M.txCardK = null; M.tx = { ver: (M.tx && M.tx.ver || 0) + 1, cap: null, cards: [] };
      if (on) { mpv('osd-overlay', CAP_ID, 'none', '', 0, 0, 0, 'no', 'no'); mpv('osd-overlay', CARD_ID, 'none', '', 0, 0, 0, 'no', 'no'); M.cardOn = false; if (M.ovl && M.ovl.some(Boolean)) cardOvlSync([], 0, simGeom(), null); }
      ovKick();
    }
    return on;
  }
  const txHas = () => !!(M.txOn && M.tx && (M.tx.cap || (M.tx.cards && M.tx.cards.length)));
  function txDirty() { M.tx.ver++; ovKick(); }
  function txCards(list, t, ed) {   /* 這一刻看得到的字卡 → M.tx.cards（[{v2, c, st|s, a, L}]，清單順序＝層序）；內容沒變不重畫 */
    const CR = window.CardRender, out = [], keys = [];
    for (const c of list) {
      const u = t - (+c.start_s || 0), full = c.id === ed;
      if (CRv2(c)) { if (!CR || !CR.ready()) continue; for (const f of CR.missing(c)) window.TLSHARED.fontNotify(f); if (!CR.has(c)) { CR.prep(c).then(() => { M.cardKey = ''; M.txCardK = null; cardUpdate(); }); continue; }
        const st = cardV2State(c, u, full); out.push({ v2: true, c, st, full }); keys.push('2|' + c.id + '|' + cardBody(c) + '|' + st.join(',') + '|' + (full ? 1 : 0)); continue; }
      const e = cardEff(c, u, full); if (e.a <= 0.004 || e.sc < 0.02) continue;
      const L = cardLayout(e.c, e.sc, e.s[2], e.s[3]); if (!L) continue;
      out.push({ c: e.c, s: e.s, a: r3(e.a), L }); keys.push('1|' + JSON.stringify([e.c.text, e.c.x, e.c.y, e.c.rot, e.c.style, e.s, r3(e.a)]));
    }
    const k = keys.join('\n'); if (k === M.txCardK) return; M.txCardK = k; M.tx.cards = out; if (!out.some(q => q.v2)) glassApply([]); txDirty();   /* 沒有 v2 字卡＝不會再 txPaint，玻璃模糊要在這裡清掉 */
  }
  const txRgb = (c, a) => 'rgba(' + c[0] + ',' + c[1] + ',' + c[2] + ',' + (a == null ? 1 : a) + ')';
  const txHex = (h, d) => capHex(h) || d;
  function txCan(w, h, n) { let c = M[n]; if (!c) c = M[n] = document.createElement('canvas'); if (c.width !== w) c.width = w; if (c.height !== h) c.height = h; return c; }
  /* 一段字（字＋描邊）畫成不透明的單色，再整塊以 alpha 疊上（= Pillow 一次 draw：描邊與字身同色時不重複加深） */
  function txInk(x, tmp, text, bx, by, col, a, sw) {
    const q = tmp.getContext('2d'); q.setTransform(1, 0, 0, 1, 0, 0); q.clearRect(0, 0, tmp.width, tmp.height); q.setTransform(x.getTransform()); q.font = x.font; q.textAlign = 'center'; q.textBaseline = 'alphabetic';
    q.fillStyle = q.strokeStyle = txRgb(col); if (sw > 0) { q.lineJoin = 'round'; q.lineWidth = 2 * sw; q.strokeText(text, bx, by); } q.fillText(text, bx, by);
    x.save(); x.setTransform(1, 0, 0, 1, 0, 0); x.globalAlpha = a; x.drawImage(tmp, 0, 0); x.restore();
  }
  function txBase(x) { const m = x.measureText(LC.t('reel.mon.s.capLayout.01')); return (m.fontBoundingBoxAscent - m.fontBoundingBoxDescent) / 2; }   /* Pillow anchor mm 的垂直中心＝ascender／descender 中點 → 基線＝cy＋(asc−desc)/2 */
  function txVariety(text, fs, stroke, P, font) {   /* = reel_text.variety_sprite（1080 基準像素）：立體層、雙色斜切、字身右斜；回裁到內容的 canvas */
    const sw = Math.max(2, stroke), dep = Math.max(3, Math.floor(fs * 0.07)), pad = sw + dep + 10, dark = P.stroke_fill || [58, 34, 22], c1 = P.fill, c2 = P.fill2 || c1, sh = +P.shear || 0.14;
    const g0 = document.createElement('canvas').getContext('2d'); g0.font = font; const m = g0.measureText(text);
    const l = -m.actualBoundingBoxLeft, t = -m.actualBoundingBoxAscent, r = m.actualBoundingBoxRight, b = m.actualBoundingBoxDescent;
    const w = Math.ceil(r - l + pad * 2 + Math.floor(fs * 0.3)), h = Math.ceil(b - t + pad * 2), ox = pad - l, oy = pad - t;
    const mkc = () => { const c = document.createElement('canvas'); c.width = w; c.height = h; const q = c.getContext('2d'); q.font = font; q.textBaseline = 'alphabetic'; q.textAlign = 'left'; return [c, q]; };
    const [oc, o] = mkc(); o.lineJoin = 'round'; o.lineWidth = 2 * sw; o.fillStyle = o.strokeStyle = txRgb(dark);
    for (let k = dep; k >= 1; k--) { o.strokeText(text, ox + Math.floor(k * 0.5), oy + k); o.fillText(text, ox + Math.floor(k * 0.5), oy + k); }
    o.strokeText(text, ox, oy); o.fillText(text, ox, oy);
    const [fc, f] = mkc(); f.fillStyle = '#fff'; f.fillText(text, ox, oy); f.globalCompositeOperation = 'source-in'; f.fillStyle = txRgb(c1); f.fillRect(0, 0, w, h);
    f.fillStyle = txRgb(c2); f.beginPath(); f.moveTo(0, h * 0.62); f.lineTo(w, h * 0.30); f.lineTo(w, h); f.lineTo(0, h); f.closePath(); f.fill(); o.drawImage(fc, 0, 0);
    const W2 = w + Math.floor(h * sh), sc = document.createElement('canvas'); sc.width = W2; sc.height = h; const s2 = sc.getContext('2d', { willReadFrequently: true }); s2.setTransform(1, 0, -sh, 1, h * sh, 0); s2.drawImage(oc, 0, 0);
    const d = s2.getImageData(0, 0, W2, h).data; let x0 = W2, y0 = h, x1 = -1, y1 = -1;
    for (let y = 0; y < h; y++) for (let x = 0; x < W2; x++) if (d[(y * W2 + x) * 4 + 3]) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; }
    if (x1 < 0) return null; const cc = document.createElement('canvas'); cc.width = x1 - x0 + 1; cc.height = y1 - y0 + 1; cc.getContext('2d').drawImage(sc, -x0, -y0); return cc;
  }
  function txCap(x, tmp, L, st) {   /* = reel_text.render_png（1080 基準座標；x 已設好 k 倍縮放） */
    const P = L.P, T = CAPT(), fill = txHex(st.color, P.fill), edge = txHex(st.bc, [0, 0, 0]), size = clamp(+st.size || 1, 0.6, 1.6);
    x.font = capFont(L.fs, P.bold, L.font).font; x.textAlign = 'center'; x.textBaseline = 'alphabetic';
    if (P.box) { const r = pyRound(14 * size); x.beginPath(); for (const ln of L.lines) x.roundRect(ln.cx - ln.w / 2 - L.padx, ln.top - L.pady, ln.w + 2 * L.padx, L.lh + 2 * L.pady, r); x.fillStyle = txRgb([0, 0, 0], Math.floor(255 * T.box_alpha) / 255); x.fill(); }   /* 一條路徑一次填＝行與行的底框重疊處不加深（Pillow 直接寫像素） */
    const bo = txBase(x);
    for (const ln of L.lines) {
      if (P.variety) { const sp = txVariety(ln.text, L.fs, L.stroke, P, x.font); if (sp) x.drawImage(sp, pyRound(ln.cx - sp.width / 2), pyRound(ln.cy - sp.height / 2)); continue; }
      if (L.stroke) txInk(x, tmp, ln.text, ln.cx + 3, ln.cy + 4 + bo, [0, 0, 0], 90 / 255, L.stroke);   /* 淡陰影（+2k+1, +3k+1） */
      if (L.stroke) { x.lineJoin = 'round'; x.lineWidth = 2 * L.stroke; x.strokeStyle = txRgb(edge); x.strokeText(ln.text, ln.cx, ln.cy + bo); }
      x.fillStyle = txRgb(fill); x.fillText(ln.text, ln.cx, ln.cy + bo);
    }
  }
  function txCard1(x, tmp, lay, it, k) {   /* = reel_text.card_png：先畫到 lay（不透明度 1），再整張乘 a、以 (x, y＋dy) 順時針轉 rot 疊上 */
    const c = it.c, st = c.style || {}, L = it.L, sc = it.s[1], dy = it.s[2], q = lay.getContext('2d');
    q.setTransform(1, 0, 0, 1, 0, 0); q.clearRect(0, 0, lay.width, lay.height); q.setTransform(x.getTransform());
    if (L.box) { const bc = txHex(st.box_color, [0, 0, 0]), ba = st.box_alpha == null ? 0.6 : clamp(+st.box_alpha, 0, 1); q.beginPath(); q.roundRect(L.box[0], L.box[1], L.box[2] - L.box[0], L.box[3] - L.box[1], (st.radius == null ? 16 : +st.radius || 0) * sc); q.fillStyle = txRgb(bc, Math.round(255 * ba) / 255); q.fill(); }
    const fill = txHex(st.color, [255, 255, 255]), edge = txHex(st.bc, [26, 26, 26]), f2 = capHex(st.color2), bw = L.bw, sd = Math.max(2, L.fs * 0.06), dep = Math.max(3, L.fs * 0.07), shadow = ['none', 'soft', '3d'].includes(st.shadow) ? st.shadow : 'soft';
    q.font = (L.fid ? 400 : 600) + ' ' + Math.max(1, Math.round(L.fs)) + 'px ' + capFamily(L.fid); q.textAlign = 'center'; q.textBaseline = 'alphabetic'; q.lineJoin = 'round'; const bo = txBase(q);
    for (const ln of L.lines) {
      if (!ln.text) continue; const by = ln.cy + bo;
      if (shadow === 'soft') txInk(q, tmp, ln.text, ln.cx + sd, by + sd, [0, 0, 0], 128 / 255, bw);
      else if (shadow === '3d') for (let j = 4; j >= 1; j--) txInk(q, tmp, ln.text, ln.cx + dep * j / 4 * 0.5, by + dep * j / 4, edge, 1, bw);
      if (bw > 0) { q.lineWidth = 2 * bw; q.strokeStyle = txRgb(edge); q.strokeText(ln.text, ln.cx, by); }
      q.fillStyle = txRgb(fill); q.fillText(ln.text, ln.cx, by);
      if (f2) { const gx0 = ln.fx0, gy0 = ln.cy - L.lh / 2, lw = ln.w, lh = L.lh; q.save(); q.beginPath(); q.moveTo(gx0, gy0 + lh * 0.62); q.lineTo(gx0 + lw, gy0 + lh * 0.30); q.lineTo(gx0 + lw, gy0 + lh); q.lineTo(gx0, gy0 + lh); q.closePath(); q.clip(); q.fillStyle = txRgb(f2); q.fillText(ln.text, ln.cx, by); q.restore(); }
    }
    const rot = +c.rot || 0; x.save(); x.setTransform(1, 0, 0, 1, 0, 0); x.globalAlpha = it.a;
    if (Math.abs(rot) >= 0.05) { const px = +c.x * k, py = (+c.y + dy) * k; x.translate(px, py); x.rotate(rot * Math.PI / 180); x.translate(-px, -py); }
    x.drawImage(lay, 0, 0); x.restore();
  }
  function txPaint(cw0, ch0) {   /* 整張重畫：字幕 → 字卡（清單順序）。至少用輸出解析度（1080 寬）畫再縮到合成器大小：
       監視器常只有兩三百像素寬，直接用 20 幾 px 的字畫，macOS 的字形平滑會把小字畫粗（實測 v1 字卡 MAE 16.7）；先照輸出大小畫＝「輸出縮小來看」 */
    const up = Math.max(1, BW / cw0), cw = Math.round(cw0 * up), ch = Math.round(ch0 * up);
    const cv = txCan(cw, ch, up > 1 ? 'txHi' : 'txc'), tmp = txCan(cw, ch, 'txTmp'), x = cv.getContext('2d'), k = cw / BW;
    x.setTransform(1, 0, 0, 1, 0, 0); x.clearRect(0, 0, cw, ch); x.globalAlpha = 1; x.setTransform(k, 0, 0, ch / BH, 0, 0);
    const T = M.tx, n = { cap: 0, card1: 0, card2: 0 }, gls = [], gg = simGeom();
    if (T.cap) for (const it of T.cap.items) { const L = capLayout(it.text, it.st, T.cap.zone); if (L) { txCap(x, tmp, L, it.st); n.cap++; } }
    for (const it of T.cards || []) {
      if (it.v2) { const r = window.CardRender.render(it.c, it.st, cw, { full: it.full }); if (r) { x.save(); x.setTransform(1, 0, 0, 1, 0, 0); x.drawImage(r.canvas, r.x, r.y); x.restore(); n.card2++; gls.push(glassOf(it.c, r, k, gg)); } continue; }
      txCard1(x, tmp, txCan(cw, ch, 'txLay'), it, k); n.card1++;
    }
    glassApply(gls); M.txN = n; if (M.capLive) M.capAck = performance.now();
    if (up > 1) { const lo = txCan(cw0, ch0, 'txc'), y = lo.getContext('2d'); y.setTransform(1, 0, 0, 1, 0, 0); y.clearRect(0, 0, cw0, ch0); y.imageSmoothingEnabled = true; y.imageSmoothingQuality = 'high'; y.drawImage(cv, 0, 0, cw0, ch0); return lo; }
    return cv;
  }
  function cardBoxAss(b, g, col) { const n = v => Math.round(v * 10) / 10, out = [], x = b[0] + g.ox, y = b[1] + g.oy, w = b[2] - b[0], h = b[3] - b[1];
    const rect = (x0, y0, w0, h0) => out.push('{\\an7\\pos(0,0)\\bord0\\shad0\\1c' + col + '\\1a&H00&\\p1}m ' + n(x0) + ' ' + n(y0) + ' l ' + n(x0 + w0) + ' ' + n(y0) + ' ' + n(x0 + w0) + ' ' + n(y0 + h0) + ' ' + n(x0) + ' ' + n(y0 + h0) + '{\\p0}');
    rect(x, y, w, 2); rect(x, y + h - 2, w, 2); rect(x, y, 2, h); rect(x + w - 2, y, 2, h); return out.join('\n'); }
  /* ---------- L4 編輯輔助搬進網頁層（研究_監視器與即時預覽架構 第 4 階段②＝cap 設計 §二 L4，2026-11-28 web）----------
     平台介面模擬 7801、拖曳參考線 7805、字卡選取框 7807、變形框 7809、選範圍提示列 7813：ASS 照舊由原本的函式產生（樣式、座標、key、送出時機一行不改），只換「誰畫」：
     Mac under（沒彈出＝ovCan）→ 畫在 .rm-box 裡的 2D canvas（E.l4c，鋪滿 .rm-box＝mpv 視窗；DOM 排在合成器 canvas 後面＝在 V2…／字幕／字卡之上，不再被 V2 蓋住）；
     其他（Windows、彈出、EDITDESK_MONEMBED=off）照舊送 mpv osd-overlay。不看 WebGL2：2D canvas 一定開得起來，兩種情況層序都自洽（網頁層本來就在 mpv 之上）。
     M.l4＝每個 id 目前的 {ass, rx, ry}（兩種模式都記）：換模式時另一邊清掉、照記的內容重畫（之後 outRe 等照舊依新大小重送）。
     座標：osd-overlay 的 res（rx×ry）＝整個 mpv 視窗 → canvas 像素＝rx×ry 線性縮放（＝libass 把 PlayRes 縮到視窗，邊框／陰影一起縮）。
     assPaint 只認我們自己產生的 ASS 子集（\an \pos \clip(矩形) \fn \fs \b \bord \shad \blur \c \1c～\4c \alpha \1a～\4a \p1 的 m／n／l／b），照 libass 的規則：
     繪圖每個子路徑自動封閉、nonzero 填色（反向內圈＝挖空）；有邊框且填色不是完全不透明＝邊框只留外側（libass fix_outline）；字級 px＝\fs÷asr（同 cardAsr 預設）。 */
  const l4Ids = () => [SIM_ID, CAP_GUIDE, CARD_SEL, GZ_ID, PK_ID];   /* 畫的順序＝id 小的在下（mpv 同 z 依 id） */
  function l4Mode() {
    const on = M.l4Force != null ? !!M.l4Force : ovCan();
    if (on === M.l4On) return on; const was = M.l4On; M.l4On = on;
    if (on) { for (const id of l4Ids()) mpv('osd-overlay', id, 'none', '', 0, 0, 0, 'no', 'no'); }
    else if (was) { for (const id of l4Ids()) { const e = M.l4[id]; if (e) mpv('osd-overlay', id, 'ass-events', e.ass, e.rx, e.ry, 0, 'no', 'no'); } }
    l4Kick(); return on;
  }
  function l4Osd(id, ass, rx, ry) {
    if (ass) M.l4[id] = { ass, rx, ry }; else delete M.l4[id];
    if (!l4Mode()) return ass ? mpv('osd-overlay', id, 'ass-events', ass, rx, ry, 0, 'no', 'no') : mpv('osd-overlay', id, 'none', '', 0, 0, 0, 'no', 'no');
    M.l4Sent = (M.l4Sent || 0) + 1; l4Kick();
    if (M.l4Tap) try { M.l4Tap(ass ? ['osd-overlay', id, 'ass-events', ass, rx, ry, 0, 'no', 'no'] : ['osd-overlay', id, 'none', '', 0, 0, 0, 'no', 'no']); } catch (e) {}   /* 測試：網頁層畫了什麼（跟 mpv 指令同格式，reeltest 的 LOG 照舊比對 ASS 內容） */
    return Promise.resolve(true);
  }
  function l4Kick() { if (M.l4Q) return; M.l4Q = true; Promise.resolve().then(l4Paint); }   /* 同一輪的多次更新（cardUpdate→選取框＋變形框）合成一次畫 */
  function l4Tmp(w, h) { let c = M.l4T; if (!c) c = M.l4T = document.createElement('canvas'); if (c.width !== w) c.width = w; if (c.height !== h) c.height = h; return c; }
  function l4Paint() {
    M.l4Q = false; const c = E.l4c; if (!c || !E.box) return;
    const ids = l4Ids().filter(id => M.l4[id]), bw = E.box.clientWidth, bh = E.box.clientHeight;
    if (!M.l4On || !ids.length || M.hidden || M.msg || bw < 8 || bh < 8) { if (!c.hidden) c.hidden = true; M.l4Vis = ''; return; }   /* 跟 mpv 視窗同進退：藏起來／訊息畫面時 mpv 的 osd 也看不到 */
    const dpr = devicePixelRatio || 1, cw = Math.max(2, Math.round(bw * dpr)), ch = Math.max(2, Math.round(bh * dpr)); if (c.width !== cw) c.width = cw; if (c.height !== ch) c.height = ch; c.hidden = false;
    const x = c.getContext('2d'); x.setTransform(1, 0, 0, 1, 0, 0); x.clearRect(0, 0, cw, ch);
    for (const id of ids) { const e = M.l4[id], k = e.ass + '|' + e.rx + 'x' + e.ry + '|' + cw + 'x' + ch; let L = M.l4C[id];   /* 每個 id 一張快取（拖變形框時介面預覽不重畫） */
      if (!L || L.k !== k) { L = M.l4C[id] = { k, c: L ? L.c : document.createElement('canvas') }; L.c.width = cw; L.c.height = ch; assPaint(L.c.getContext('2d'), e.ass, cw / e.rx, ch / e.ry); M.l4Paints = (M.l4Paints || 0) + 1; }
      x.drawImage(L.c, 0, 0); }
    for (const id in M.l4C) if (!M.l4[id]) delete M.l4C[id];
    M.l4Vis = ids.join(','); M.l4N = (M.l4N || 0) + 1; M.l4At = performance.now();
  }
  const ASS_ASR = MAC ? 1.40 : 1.33, ASS_FN = '-apple-system,"PingFang TC","Microsoft JhengHei",sans-serif';
  const assRGB = (v, d) => { const m = /&H([0-9a-f]+)&?/i.exec(v || ''); if (!m) return d; const h = m[1].padStart(6, '0').slice(-6); return [parseInt(h.slice(4, 6), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(0, 2), 16)]; };   /* &HBBGGRR& */
  const assAl = (v, d) => { const m = /&H([0-9a-f]+)&?/i.exec(v || ''); return m ? 1 - (parseInt(m[1], 16) & 255) / 255 : d; };   /* &H00&＝不透明 */
  const assCss = (c, a) => 'rgba(' + c[0] + ',' + c[1] + ',' + c[2] + ',' + (+a.toFixed(4)) + ')';
  function assTags(S, t) {
    const re = /\\(an|pos|clip|fn|fs|bord|shad|blur|b|p|[1-4]c|c|[1-4]a|alpha)(\([^)]*\)|[^\\]*)/g; let m;
    while ((m = re.exec(t))) { const k = m[1], v = m[2].trim(), nums = () => v.replace(/[()]/g, '').split(',').map(Number);
      if (k === 'an') S.an = +v || 7; else if (k === 'pos') { const q = nums(); S.px = q[0] || 0; S.py = q[1] || 0; } else if (k === 'clip') { const q = nums(); if (q.length === 4 && q.every(Number.isFinite)) S.clip = q; }
      else if (k === 'fn') S.fn = v; else if (k === 'fs') S.fs = +v || S.fs; else if (k === 'bord') S.bord = Math.max(0, +v || 0); else if (k === 'shad') S.shad = Math.max(0, +v || 0); else if (k === 'blur') S.blur = Math.max(0, +v || 0);
      else if (k === 'b') S.b = +v ? 1 : 0; else if (k === 'p') S.p = +v || 0;
      else if (k === 'c') S.c[0] = assRGB(v, S.c[0]); else if (k === 'alpha') { const a = assAl(v, 1); S.a = [a, a, a, a]; }
      else if (k[1] === 'c') S.c[+k[0] - 1] = assRGB(v, S.c[+k[0] - 1]); else S.a[+k[0] - 1] = assAl(v, S.a[+k[0] - 1]); }
  }
  function assPath(d, ox, oy, sx, sy) {   /* ASS 繪圖 → Path2D（m／n＝新子路徑，l＝直線，b＝三次貝茲；m 後面接的點當 l；每個子路徑封閉） */
    const T = String(d).trim().split(/\s+/), P = new Path2D(); let cmd = '', i = 0, open = false; const X = v => (v + ox) * sx, Y = v => (v + oy) * sy, num = () => parseFloat(T[i++]);
    while (i < T.length) { const t = T[i];
      if (/^[a-z]$/i.test(t)) { cmd = t.toLowerCase(); i++; if (cmd === 'c' && open) { P.closePath(); open = false; } continue; }
      if (cmd === 'm' || cmd === 'n') { if (open) P.closePath(); const a = num(), b = num(); P.moveTo(X(a), Y(b)); open = true; cmd = 'l'; }
      else if (cmd === 'l') { const a = num(), b = num(); if (Number.isFinite(b)) P.lineTo(X(a), Y(b)); }
      else if (cmd === 'b') { const q = [num(), num(), num(), num(), num(), num()]; if (q.every(Number.isFinite)) P.bezierCurveTo(X(q[0]), Y(q[1]), X(q[2]), Y(q[3]), X(q[4]), Y(q[5])); }
      else i++; }
    if (open) P.closePath(); return P;
  }
  function assDraw(x, S, d, sx, sy) {
    const P = assPath(d, S.px, S.py, sx, sy), lw = 2 * S.bord * sy;
    if (S.shad > 0 && S.a[3] > 0) { x.save(); x.translate(S.shad * sx, S.shad * sy); x.fillStyle = assCss(S.c[3], S.a[3]); x.fill(P); x.restore(); }
    if (S.bord > 0 && S.a[2] > 0) {
      if (S.a[0] >= 0.999) { x.lineJoin = 'round'; x.lineWidth = lw; x.strokeStyle = assCss(S.c[2], S.a[2]); x.stroke(P); }   /* 不透明填色會蓋住內側那半 */
      else { const t = l4Tmp(x.canvas.width, x.canvas.height), tx = t.getContext('2d'); tx.setTransform(1, 0, 0, 1, 0, 0); tx.globalCompositeOperation = 'source-over'; tx.clearRect(0, 0, t.width, t.height);
        tx.lineJoin = 'round'; tx.lineWidth = lw; tx.strokeStyle = assCss(S.c[2], S.a[2]); tx.stroke(P); tx.globalCompositeOperation = 'destination-out'; tx.fillStyle = '#000'; tx.fill(P); tx.globalCompositeOperation = 'source-over'; x.drawImage(t, 0, 0); } }   /* libass fix_outline：邊框減掉字身＝只留外側 */
    if (S.a[0] > 0) { x.fillStyle = assCss(S.c[0], S.a[0]); x.fill(P); }
  }
  function assText(x, S, t, sx, sy) {
    t = t.replace(/\\[Nn]/g, ' ').replace(/\\h/g, ' '); if (!t.trim()) return;
    const px = S.fs * sy / ASS_ASR; x.font = (S.b ? 'bold ' : '') + px.toFixed(2) + 'px ' + (S.fn ? '"' + S.fn + '",' : '') + ASS_FN;
    const ha = (S.an - 1) % 3, va = S.an >= 7 ? 0 : S.an >= 4 ? 1 : 2; x.textAlign = ha === 0 ? 'left' : ha === 1 ? 'center' : 'right'; x.textBaseline = 'alphabetic';
    const mm = x.measureText(t), fa = mm.fontBoundingBoxAscent || px * 0.8, fd = mm.fontBoundingBoxDescent || px * 0.2, Lh = S.fs * sy, X0 = S.px * sx, Y0 = S.py * sy;   /* libass 行高＝\fs（win 字高）；字身置中在行框裡 */
    const by = va === 0 ? Y0 + (Lh - fa - fd) / 2 + fa : va === 1 ? Y0 + (fa - fd) / 2 : Y0 - (Lh - fa - fd) / 2 - fd;
    x.lineJoin = 'round'; x.lineWidth = 2 * S.bord * sy;
    if (S.shad > 0 && S.a[3] > 0) { x.fillStyle = x.strokeStyle = assCss(S.c[3], S.a[3]); if (S.bord > 0) x.strokeText(t, X0 + S.shad * sx, by + S.shad * sy); x.fillText(t, X0 + S.shad * sx, by + S.shad * sy); }
    if (S.bord > 0 && S.a[2] > 0) { x.strokeStyle = assCss(S.c[2], S.a[2]); x.strokeText(t, X0, by); }
    if (S.a[0] > 0) { x.fillStyle = assCss(S.c[0], S.a[0]); x.fillText(t, X0, by); }
  }
  function assPaint(x, ass, sx, sy) {   /* 一份 ASS（多行事件）畫到 2D context；sx／sy＝canvas 像素／PlayRes */
    for (const line of String(ass || '').split('\n')) {
      const S = { an: 7, px: 0, py: 0, clip: null, fn: '', fs: 18, b: 0, bord: 0, shad: 0, blur: 0, p: 0, c: [[255, 255, 255], [255, 255, 255], [0, 0, 0], [0, 0, 0]], a: [1, 1, 1, 1] }, re = /\{([^}]*)\}|([^{]+)/g; let m;
      while ((m = re.exec(line))) {
        if (m[1] != null) { assTags(S, m[1]); continue; } const body = m[2]; if (!body) continue;
        x.save(); if (S.clip) { x.beginPath(); x.rect(S.clip[0] * sx, S.clip[1] * sy, (S.clip[2] - S.clip[0]) * sx, (S.clip[3] - S.clip[1]) * sy); x.clip(); }
        if (S.blur > 0) x.filter = 'blur(' + (S.blur * sy * 0.5).toFixed(2) + 'px)';   /* libass \blur 是高斯，σ 約 blur÷2 */
        if (S.p > 0) assDraw(x, S, body, sx, sy); else assText(x, S, body, sx, sy);
        x.restore(); }
    }
  }
  /* ---------- 轉場即時預覽（kacha-50，osd-overlay 7808＋mpv video-zoom／video-pan）：播放頭（store.view.t）進到「接點置中轉場」的窗口就依 core/reel_render.py trans_fx 的同一組公式畫：
     強度 E＝1-|k|/h（k＝離接點的格數：接點後第 0 格…、接點前第 -1 格…；h＝每側格數 min(df/2 或 flash 的 df/4, 較短段的一半)）。
     淡入淡出／閃白／閃黑／擦除／圓形＝黑（白）色 ASS 疊圖；推／縮放／震動＝mpv 的 video-pan／video-zoom（VO 層、不重建濾鏡鏈，拖動也即時）。
     溶接（兩段重疊）不在這裡：mpv 只有一路畫面，④ 起 EDL 在重疊中點硬切（edlSegsOf）。 */
  const TR_ID = 7808, TR_DIPS = ['fade', 'flashw', 'flashb', 'pushl', 'pushr', 'pushu', 'pushd', 'zoomin', 'zoomout', 'wipel', 'wiper', 'wipeu', 'wiped', 'circle', 'shake'];
  function trFrame(t) {
    const L = LO(), F = fps(); let j = -1;
    for (let i = L.length - 1; i >= 0; i--) if (L[i].t <= t + 0.5) { j = i; break; }
    for (let q = Math.max(1, j - 1); q <= Math.min(L.length - 1, j + 1); q++) {   // 離播放頭最近的接點（只看前後各一段）
      const o = L[q], p = L[q - 1], tr = o.c && o.c.trans_in, ty = tr && tr.type; if (!ty || TR_DIPS.indexOf(ty) < 0) continue;
      const df = Math.round(Math.max(0, Math.min(3, +tr.dur > 0 ? +tr.dur : 0.3)) * F), nf = Math.round(o.d * F), np = Math.round(p.d * F);
      const hh = Math.max(1, Math.floor(df / (ty === 'flashw' || ty === 'flashb' ? 4 : 2))), fi = Math.min(hh, Math.floor(nf / 2)), fo = Math.min(hh, Math.floor(np / 2));
      const k = Math.floor((t - o.t) * F + 1e-6);
      if (k >= 0 && k < fi) return { ty, k, E: 1 - k / fi, side: 'in' };
      if (k < 0 && k >= -fo) return { ty, k, E: 1 + k / fo, side: 'out' };
    }
    return null;
  }
  function trCirc(cx, cy, r) { const q = 0.5523 * r, n = v => Math.round(v * 10) / 10; return 'm ' + n(cx + r) + ' ' + n(cy) + ' b ' + n(cx + r) + ' ' + n(cy - q) + ' ' + n(cx + q) + ' ' + n(cy - r) + ' ' + n(cx) + ' ' + n(cy - r) + ' ' + n(cx - q) + ' ' + n(cy - r) + ' ' + n(cx - r) + ' ' + n(cy - q) + ' ' + n(cx - r) + ' ' + n(cy) + ' ' + n(cx - r) + ' ' + n(cy + q) + ' ' + n(cx - q) + ' ' + n(cy + r) + ' ' + n(cx) + ' ' + n(cy + r) + ' ' + n(cx + q) + ' ' + n(cy + r) + ' ' + n(cx + r) + ' ' + n(cy + q) + ' ' + n(cx + r) + ' ' + n(cy); }
  function trDraw(f, g) {   // → { ass, zoom, px, py }
    const E = f.E, ty = f.ty, k = f.k, out = f.side === 'out', R = { ass: '', zoom: 0, px: 0, py: 0 }, W = BW, H = BH, n = v => Math.round(v * 10) / 10;
    const box = (x0, y0, x1, y1, col, a) => '{\\an7\\pos(0,0)\\bord0\\shad0\\1c' + col + '\\1a' + a + '\\p1}m ' + n(x0 + g.ox) + ' ' + n(y0 + g.oy) + ' l ' + n(x1 + g.ox) + ' ' + n(y0 + g.oy) + ' ' + n(x1 + g.ox) + ' ' + n(y1 + g.oy) + ' ' + n(x0 + g.ox) + ' ' + n(y1 + g.oy) + '{\\p0}';
    const hex = v => '&H' + Math.max(0, Math.min(255, Math.round(v))).toString(16).toUpperCase().padStart(2, '0') + '&';
    if (ty === 'fade' || ty === 'flashb') R.ass = box(-2000, -2000, 4000, 4000, '&H000000&', hex(255 * (1 - E)));
    else if (ty === 'flashw') R.ass = box(-2000, -2000, 4000, 4000, '&HFFFFFF&', hex(255 * (1 - E)));
    else if (ty === 'pushl' || ty === 'pushr') R.px = E * ((ty === 'pushl') === out ? -1 : 1);
    else if (ty === 'pushu' || ty === 'pushd') R.py = E * ((ty === 'pushu') === out ? -1 : 1);
    else if (ty === 'zoomin') R.zoom = Math.log2(1 + 0.5 * E);
    else if (ty === 'zoomout') R.zoom = Math.log2(1 - 0.35 * E);
    else if (ty === 'shake') { R.zoom = Math.log2(1 + 0.12 * E); R.px = -0.03 * E * Math.sin(k * 1.9); R.py = -0.03 * E * Math.cos(k * 2.3) * (W / H); }
    else if (ty === 'wipel' || ty === 'wiper') { const lead = (ty === 'wiper') === out; R.ass = lead ? box(0, 0, E * W, H, '&H000000&', '&H00&') : box((1 - E) * W, 0, W, H, '&H000000&', '&H00&'); }
    else if (ty === 'wipeu' || ty === 'wiped') { const lead = (ty === 'wiped') === out; R.ass = lead ? box(0, 0, W, E * H, '&H000000&', '&H00&') : box(0, (1 - E) * H, W, H, '&H000000&', '&H00&'); }
    else if (ty === 'circle') { const r = Math.hypot(W / 2, H / 2) * (1 - E); R.ass = r < 1 ? box(0, 0, W, H, '&H000000&', '&H00&') : '{\\an7\\pos(0,0)\\bord0\\shad0\\1c&H000000&\\1a&H00&\\p1}m ' + n(g.ox) + ' ' + n(g.oy) + ' l ' + n(W + g.ox) + ' ' + n(g.oy) + ' ' + n(W + g.ox) + ' ' + n(H + g.oy) + ' ' + n(g.ox) + ' ' + n(H + g.oy) + ' ' + trCirc(W / 2 + g.ox, H / 2 + g.oy, r) + '{\\p0}'; }
    return R;
  }
  /* kgrot.glsl 參數一次送（kacha-59）：旋轉角度、空白填法（模糊／黑）、旋轉片段的轉場縮放／位移（在旋轉之後套，＝輸出順序） */
  /* fx86：Mac libmpv 預設 vo＝gpu-next，OUTPUT 階段帶旋轉中繼資料的貼圖是鏡像的（實測 rotate 90＝左右反、270＝上下反、180＝都反）→ kgrot.glsl 的 kg_fx／kg_fy。
     win87：Windows 改 gpu-next 後同一張表（flipTab）。current-vo 要等 VO 建好才拿得到：拿不到下次再問。 */
  /* win87：Windows 也改 gpu-next（main.js MPV_WIN_VO），Windows 實測 90°→[-1,1]、270°→[1,-1]＝跟 Mac 同一張表 → 只看 current-vo，不分平台。退回 gpu 時 kgrot.glsl 不載（這個值用不到）＝1,1 */
  function flipTab(vo, rot) {
    const r = ((Number(rot) || 0) % 360 + 360) % 360; if (!r || vo !== 'gpu-next') return [1, 1];
    return r === 90 ? [-1, 1] : r === 180 ? [-1, -1] : r === 270 ? [1, -1] : [1, 1];
  }
  function shFlip() {
    const r = ((Number(M.vp && M.vp.rotate) || 0) % 360 + 360) % 360; if (!r) return [1, 1];
    if (M.vo == null) { if (!M.voAsk) { M.voAsk = true; Promise.resolve(mpv('get_property', 'current-vo')).then(v => { M.voAsk = false; if (v && typeof v === 'string') { M.vo = v; shSend(); } }, () => { M.voAsk = false; }); } return [1, 1]; }
    return flipTab(M.vo, r);
  }
  function zbgStr(st, zr) { st = st || null; const z = st ? st.kz : zr ? zr : [0, 0, 1, 1], o = stObj(st); o.kz_x0 = z[0]; o.kz_y0 = z[1]; o.kz_x1 = z[2]; o.kz_y1 = z[3]; return Object.keys(o).map(k => k + '=' + o[k]).join(','); }   /* fx86 縮小舊路徑（zr）＋compose 拉伸（st） */
  function zbgOpt() { return zbgStr(M.st, M.zr); }
  if (window.APP && window.APP.on) window.APP.on('monitor:hdr', st => { const v = st && st.edr ? 1 : 0; M.edr = !!(st && st.edr); M.hdrProg = !!(st && st.hdr); if (v !== (M.shPq || 0)) { M.shPq = v; M.shCo = ''; colorUpdate(); shSend(); } if (M.store && M.store.emit) M.store.emit('monhdr', { edr: M.edr }); });   /* col1：EDR 也影響調色（kc_hx）；右欄調色頁顯示「以成片為準」 */   /* hdr1：HDR 節目走 EDR＝kgrot 的 OUTPUT 在 PQ 空間，壓暗改在線性光算（kg_pq） */
  /* xf2s1（溶接第二路 S1）：glsl-shader-opts＝純函式 shOpts(p)。p＝{rot（度）, bg, tr（{z,x,y}｜null）, flip, pq, st, zr, co（調色片段字串）, sk（磨皮片段字串）}。
     主路＝shCur()（目前片段的單例狀態 M.shRot／shTr／shCo／shSk…，行為不變）；第二路（M2）＝shSegFor(任一片段, 片段內秒, 那個檔的 vp)。 */
  function shOpts(p) {
    const T = p.tr || { z: 1, x: 0, y: 0 }, F = p.flip || [1, 1];
    return 'kg_rot=' + ((p.rot || 0) * Math.PI / 180).toFixed(6) + ',kg_bg=' + (p.bg == null ? 1 : p.bg) + ',kg_tz=' + (+T.z).toFixed(5) + ',kg_tx=' + (+T.x).toFixed(5) + ',kg_ty=' + (+T.y).toFixed(5) + ',kg_fx=' + F[0] + ',kg_fy=' + F[1] + ',kg_pq=' + (p.pq || 0) + ',' + zbgStr(p.st, p.zr) + ',' + (p.co || KC_OFF) + (p.sk ? ',' + p.sk : '') + splitStr(p.sp, p.st, p.zr, F) + (p.gl || '');
  }
  /* color2 分割比對：sp＝分割線在畫布上的位置（0～1，左＝原圖、右＝調色；null＝關）。調色 pass 在旋轉前、拿的是貼圖 → 換成貼圖 x（卡片／縮小＝kz→ks 線性、鏡像＝kg_fx）；
     暈影在旋轉 pass（畫布座標）直接用 kv_sc。旋轉片段的線在「轉之前」的畫面上（已知近似）。 */
  function splitStr(sp, st, zr, F) {
    if (sp == null || !(sp >= 0 && sp <= 1)) return '';
    const kz = st ? st.kz : zr ? zr : [0, 0, 1, 1], ks = st ? st.ks : [0, 0, 1, 1], fx = (F && F[0]) || 1;
    const t = ks[0] + (sp - kz[0]) / Math.max(1e-4, kz[2] - kz[0]) * (ks[2] - ks[0]), tx = (t - 0.5) * fx + 0.5;
    return ',kc_sp=' + tx.toFixed(5) + ',kc_sd=' + fx + ',kv_sc=' + (+sp).toFixed(5);
  }
  function shCur() { return { rot: M.shRot, bg: M.shBg, tr: M.shTr, flip: shFlip(), pq: M.shPq, st: M.st, zr: M.zr, co: M.shCo, sk: M.shSk, sp: M.cmpSplit, gl: M.shGl }; }
  function shSegP(s, x, vp) {   /* 任一片段 s 在片段內 x 秒（時間軸秒，已除速度）、播的檔尺寸 vp 時的 shader 參數（EDL 上：縮小／卡片走 st，不走 zr；轉場縮放 tr 不算——溶接本身沒有） */
    if (!s) return { pq: M.shPq, co: KC_OFF, sk: skinStrFor(null) };
    const G = M.gzLive, crop = G && G.kind === 'clip' && G.id === s.id && G.crop ? G.crop : M.live && M.cur === s.id ? M.live : window.TLSHARED.KF.cropAt(s, x), sg = vp && stOk() ? stGeo(s, crop, vp) : null;   /* xf2s2（rev_xf2s1 🟢）：拖動中的構圖（gzLive／M.live）跟調色、旋轉一樣即時吃，M2 不落後 */
    let c = s.color; if (M.lv && M.lv.sid === s.id && M.lv.color) c = Object.assign({}, c || {}, M.lv.color);
    return { rot: rotOf(s, x), bg: bgBlack(s) ? 0 : 1, tr: null, flip: flipTab(M.vo, vp && vp.rotate), pq: M.shPq, st: sg, zr: null, co: M.kcOk ? kcStr(c, s.media) : KC_OFF, sk: skinStrFor(s), sp: M.cmpSplit };
  }
  function shSegFor(s, x, vp) { return shOpts(shSegP(s, x, vp)); }
  function shSend() {
    xfSoon();   /* xf2s2：主路 shader 參數變了，B 的那串可能也變了（調色、旋轉、拖構圖） */
    const o = shOpts(shCur());
    if (o === M.shKey) return; M.shKey = o; const t0 = performance.now();
    Promise.resolve(mpv('set_property', 'glsl-shader-opts', o)).then(() => { M.rotAck = performance.now(); M.rotLat = M.rotAck - t0; }, () => {});
  }
  function trUpdate() {
    if (!M.store || !M.store.data) return;
    const f = M.file ? trFrame(M.store.view.t || 0) : null;
    if (!f) { if (M.trKey) { M.trKey = ''; mpv('osd-overlay', TR_ID, 'none', '', 0, 0, 0, 'no', 'no'); M.trZ = null; zpSend(); if (M.shTr) { M.shTr = null; shSend(); } } return; }
    const g = simGeom(), r = trDraw(f, g), key = [f.ty, f.side, f.k, g.rx, g.ry].join(','); if (key === M.trKey) return;
    const had = M.trKey; M.trKey = key; M.trAt = performance.now();
    if (r.ass) mpv('osd-overlay', TR_ID, 'ass-events', r.ass, g.rx, g.ry, 0, 'no', 'no'); else if (had && M.trAss) mpv('osd-overlay', TR_ID, 'none', '', 0, 0, 0, 'no', 'no'); M.trAss = !!r.ass;
    if (rotNow()) { M.shTr = { z: Math.pow(2, r.zoom), x: r.px, y: r.py }; shSend(); M.trZ = null; zpSend(); }   /* kacha-59：旋轉片段的推／縮放轉場在旋轉之後套（著色器裡），＝輸出 rotate→trans_fx 的順序 */
    else { if (M.shTr) { M.shTr = null; shSend(); } M.trZ = [r.zoom, r.px, r.py]; zpSend(); }   /* P2a：跟動態合成一次寫 */
  }
  function cardUpdate() {
    if (!M.store || !M.store.data) return; trUpdate(); const g = simGeom(), t = M.store.view.t || 0, sel = M.store.sel || {}, live = M.cardLive;
    const L = cardList().map(c => live && live.id === c.id ? Object.assign({}, c, { x: live.x, y: live.y }, live.size != null ? { rot: live.rot, style: Object.assign({}, c.style || {}, { size: live.size }) } : {}) : c), vis = cardVis(L, t);
    const ff = []; L.forEach(c => { const f = cardFid(c.style); if (f && ff.indexOf(f) < 0) ff.push(f); }); M.cardFF = ff; fontSync();   /* kacha-63（kacha-66 移植）：字體＝所有字卡用到的（不是只有看得到的）——播到新字卡進場不用換字體資料夾、重建全部疊圖（會停格） */
    const ed = sel.kind === 'card' && M.paused ? sel.id : null;   /* fx2 #8：選到（編輯中）且暫停＝完整顯示；播放時照特效 */
    const web = txMode();   /* CAP：Mac under＝字卡畫進網頁合成器（清單順序＝層序）；否則照舊 mpv（v1 ASS、v2 overlay-add） */
    const ev = M.file && !web ? vis.filter(c => !CRv2(c)).map(c => cardAss(c, t - (+c.start_s || 0), g.ox, g.oy, c.id === ed)).filter(Boolean).join('\n') : '';   /* P2a：整支預覽檔不燒字卡 → 一律 osd 疊 */
    if (web) txCards(M.file ? vis : [], t, ed); else cardOvlSync(M.file ? vis.filter(CRv2) : [], t, g, ed);   /* card87：v2 字卡走 overlay-add（v1 照舊 ASS，外觀不變） */
    const sc = sel.kind === 'card' && !live ? vis.find(c => c.id === sel.id) : null, Lb = sc ? cardLayout(String(sc.text || '').trim() ? sc : Object.assign({}, sc, { text: CARD_TX.ph }), 1, 0, null) : null;
    const box = M.file && Lb && !(M.gz && M.gz.kind === 'card' && sc && M.gz.id === sc.id) ? cardBoxAss([Lb.bb[0] - 10, Lb.bb[1] - 10, Lb.bb[2] + 10, Lb.bb[3] + 10], g, assTok('--fx-card', '&H42C5F4&')) : '';   /* 選到的字卡：黃框（示意圖 4）；雙擊出變形框時改畫變形框（gzDraw） */
    const k = [ev, box, g.rx, g.ry, web ? M.txCardK : ''].join('|'); if (k === M.cardKey) return; M.cardKey = k;
    if (ev) mpv('osd-overlay', CARD_ID, 'ass-events', ev, g.rx, g.ry, 0, 'no', 'no'); else if (M.cardOn !== false) mpv('osd-overlay', CARD_ID, 'none', '', 0, 0, 0, 'no', 'no'); M.cardOn = !!ev;
    if (box) l4Osd(CARD_SEL, box, g.rx, g.ry); else if (M.cardSelOn !== false) l4Osd(CARD_SEL, ''); M.cardSelOn = !!box;
    gzDraw();
  }
  /* 監視器上拖字卡（跟拖字幕同一套手勢：TLSHARED.capDragStart／capGuideAss，置中與安全框吸附、Alt 不吸）：命中＝播放頭這一刻看得到的字卡（後加的在上面）；
     按下就選到；拖曳中預覽檔（字卡已燒進去）換成即時畫面；放開寫入 x／y（store.editCards，可復原）。沒拖＝只選取 */
  function cardTryDrag(ev) {
    if (!M.file || !M.store.data) return false; const t = M.store.view.t || 0, vr = capVidRect();
    const x = (ev.clientX - vr.left) / vr.width * BW, y = (ev.clientY - vr.top) / vr.height * BH; let hit = null;
    for (const c of cardVis(cardList(), t).reverse()) { const L = cardLayout(c, 1, 0, null); if (!L) continue; const b = L.bb; if (x >= b[0] - 12 && x <= b[2] + 12 && y >= b[1] - 12 && y <= b[3] + 12) { hit = { c, b }; break; } }
    if (!hit) return false; const c = hit.c, b = hit.b, sel = M.store.sel || {};
    if (!(sel.kind === 'card' && sel.id === c.id)) M.store.select('card', c.id);
    const Z = capZone('ig'), safe = { x0: Z.l / BW, y0: Z.top / BH, x1: Z.r / BW, y1: Z.bot / BH }, bx = (b[0] + b[2]) / 2, by = (b[1] + b[3]) / 2; let entered = false;
    const d = window.TLSHARED.capDragStart(ev, { rect: capVidRect, box: { cx: bx / BW, cy: by / BH, w: (b[2] - b[0]) / BW, h: (b[3] - b[1]) / BH }, safe,
      onMove: d => { if (!M.paused) { mpv('set_property', 'pause', true); M.paused = true; }
        entered = true;   /* P2a：字卡一律 osd 疊（預覽檔不燒，進場特效 cardState 每格算）→ 拖字卡不換畫面 */
        M.cardLive = { id: c.id, x: Math.round(+c.x + d.cx * BW - bx), y: Math.round(+c.y + d.cy * BH - by) }; const q = { cx: d.cx, cy: d.cy, w: d.w, h: d.h, snapX: d.snapX, snapY: d.snapY };
        co('card', () => { cardUpdate(); const g = simGeom(); l4Osd(CAP_GUIDE, window.TLSHARED.capGuideAss({ RX: g.rx, RY: g.ry, vx: g.ox, vy: g.oy, w: BW, h: BH, safe, box: { cx: q.cx, cy: q.cy, w: q.w, h: q.h }, snapX: q.snapX, snapY: q.snapY }), g.rx, g.ry); }); },
      onEnd: d => {
        const live = M.cardLive; M.cardLive = null; l4Osd(CAP_GUIDE, ''); M.cardKey = '';
        if (!d.moved || d.cancel || !live) { cardUpdate(); if (entered) afterEdit(); return; }
        M.store.editCards(LC.t('reel.mon.s.onEnd.04'), list => { const k = list.find(q => q.id === c.id); if (k) window.TLSHARED.KF.setProps('card', k, { x: live.x, y: live.y }, M.store.kfTc(c.id)); });
        cardUpdate(); afterEdit(); if (M.store.toast) M.store.toast(LC.t('reel.mon.s.onEnd.05'));
      } });
    return !!d;
  }

  /* ---------- 變形框（kacha-54，作者 2026-11-16「在監視器內調字卡、字幕、影片的大小／位置／旋轉，加錨點跟外框」）----------
     mpv 是蓋在網頁上方的原生視窗（不吃滑鼠），網頁層畫的東西會被它擋住 → 外框／錨點用 mpv osd-overlay 7809 畫（OSD，不燒進影片、不跟著片段旋轉），
     座標＝1080×1920 畫布＋simGeom 偏移（跟字幕／字卡同一套，視窗縮放、DPI 1.25／1.5 都對齊）；滑鼠事件照舊落在 .rm-box（網頁層）算命中。
     物件：字卡（拖＝移動、角／邊錨點＝等比縮放字級、把手＝旋轉 rot）／字幕（全域：拖＝位置、錨點＝大小；不旋轉）／片段（外框＝9:16 畫面：拖＝移動構圖中心、錨點＝構圖 zoom、把手＝旋轉 rot）。
     手勢（作者 2026-11-16「點兩下啟動拖移」）：平常照舊——拖畫面＝逐幀移播放頭、按住字幕／字卡拖＝移位置（舊手勢不變）；
     在字卡／字幕／片段畫面上「雙擊」＝出變形框，之後框內拖＝移動、錨點＝縮放、把手＝旋轉；同一點再雙擊＝換下一層；Esc、點框外、在框外拖＝收框（框外拖照舊逐幀）。
     拖的期間即時（字卡／字幕重畫疊圖、構圖 video-crop、旋轉 kgrot.glsl 參數）；放開才寫入（一次拖曳＝一個復原點）。 */
  /* P3（uxspec 4-1 外觀照 Edits）：白線 1.5px＋外圍 1px 40% 黑（任何畫面都看得到）、角與旋轉把手的造型改見 gzHandleAss（2026-11-19 D 隱形；命中 20×20 不變）、舊：角＝白色圓角方塊 10px＋1px 黑邊、
     旋轉把手＝白圓 12px＋旋轉箭頭，框外下方 24px（貼畫布邊時放框內）、1px 白線連到框；把手夾在畫布內 8px；尺寸都是螢幕 px（×gzK＝畫布 px） */
  const GZ_ID = 7809, GZ_HS = 5, GZ_HIT = 10, GZ_RD = 24, GZ_RR = 6, GZ_IN = 8;
  /* 主題 token → ASS 色碼（&HBBGGRR&）：取當前主題計算後的值（不寫死）；換主題自動換 */
  const assTokC = {};
  function assTok(name, fb) {
    const th = (document.documentElement.dataset.theme || '') + '|' + name; if (assTokC[th]) return assTokC[th];
    let s = ''; try { s = getComputedStyle(document.documentElement).getPropertyValue(name).trim(); } catch (e) {}
    let rgb = null; const hx = h => { if (h.length === 3 || h.length === 4) h = h.slice(0, 3).split('').map(x => x + x).join(''); return [0, 2, 4].map(i => parseInt(h.slice(i, i + 2), 16)); };
    let m = /^#([0-9a-f]{3,8})$/i.exec(s); if (m) rgb = hx(m[1]);
    else if (s) { try { const c = document.createElement('canvas').getContext('2d'); c.fillStyle = '#000'; c.fillStyle = s; const v = String(c.fillStyle); m = /^#([0-9a-f]{6})$/i.exec(v); if (m) rgb = hx(m[1]); else { const q = /rgba?\(([^)]+)\)/.exec(v); if (q) rgb = q[1].split(',').slice(0, 3).map(x => Math.round(+x)); } } catch (e) {} }
    const H2 = v => ('0' + Math.max(0, Math.min(255, v | 0)).toString(16).toUpperCase()).slice(-2);
    return (assTokC[th] = rgb ? '&H' + H2(rgb[2]) + H2(rgb[1]) + H2(rgb[0]) + '&' : fb);
  }
  const nrm = d => { d = ((+d || 0) + 180) % 360; if (d < 0) d += 360; return Math.round((d - 180) * 100) / 100; };
  function gzK() { const vr = capVidRect(); return vr.height > 0 ? BH / vr.height : 1; }   // 畫布像素／螢幕像素
  function gzPt(ev) { const vr = capVidRect(); return { x: (ev.clientX - vr.left) / vr.width * BW, y: (ev.clientY - vr.top) / vr.height * BH }; }
  const gzStory = id => { const s = (M.store.story || []).find(x => x.id === id) || null, KF = window.TLSHARED.KF; if (!s || !KF.any(s)) return s; return Object.assign({}, s, { crop: M.store.kfCrop(s), rot: KF.has(s, 'rot') ? KF.value('story', s, 'rot', M.store.kfT(s.id)) : s.rot }); };   /* kacha-56：關鍵影格播放頭上的值 */
  function gzCard(id) { let c = cardList().find(q => q.id === id); if (!c) return null; { const KF = window.TLSHARED.KF; if (KF.any(c)) { const u = M.store.kfTc(c.id); c = Object.assign({}, c, { x: KF.value('card', c, 'x', u), y: KF.value('card', c, 'y', u), rot: KF.value('card', c, 'rot', u), style: Object.assign({}, c.style || {}, { size: KF.value('card', c, 'size', u) }) }); } } const L = M.gzLive && M.gzLive.kind === 'card' && M.gzLive.id === id ? M.gzLive : null;
    return L ? Object.assign({}, c, { x: L.x, y: L.y, rot: L.rot, style: Object.assign({}, c.style || {}, { size: L.size }) }) : c; }
  /* alpha1：疊加片段的變形框（計畫 §4-3 第 3 項）。座標＝1080×1920 畫布（同字卡）；框＝frameGeom 的 bw×bh、中心、rot（＝輸出 ov_geom）。
     拖曳中 M.gzLive＝{kind:'ov', id, tf}，合成器（ovFrame）用它即時畫；放開＝editLayers 一個復原點。 */
  function ovItemLive(id) { const d = M.store.layers ? M.store.layers() : null, x = d && (d.items || []).find(q => q.id === id); if (!x) return null; const L = M.gzLive && M.gzLive.kind === 'ov' && M.gzLive.id === id ? M.gzLive : null; return L ? Object.assign({}, x, { tf: L.tf, kf: undefined }) : x; }   /* 拖曳中＝這一格的即時值（關鍵影格先不看，L.tf 是從播放頭那格的補間值開始拖的） */
  /* alpha2：疊加片段的關鍵影格時間＝播放頭在片段裡第幾格 ÷ fps（跟輸出逐格同一格；合成器 frame() 也是 floor(t×fps+0.01)） */
  function ovK(x) { const O = window.ReelOverlay, f = Math.floor(((M.store.view && M.store.view.t) || 0) * fps() + 0.01); return Math.max(0, f - O.ovFrames(x, fps(), 1e9).f0); }
  function ovU(x) { return Math.min(+x.dur || 0, Math.round(ovK(x) / fps() * 1000) / 1000); }
  function ovTfNow(x) { const O = window.ReelOverlay; return x && x.kf ? O.tfAt(x, ovK(x), fps()) : Object.assign({ anchor: 'c', x: 0.5, y: 0.5, w: 1, rot: 0, opacity: 1 }, (x && x.tf) || {}); }
  function ovSetTf(x, tf, u) { const KF = window.TLSHARED.KF, now = ovTfNow(x), vals = {}; for (const p of ['x', 'y', 'w', 'rot', 'opacity']) if (tf[p] != null && (KF.has(x, p) ? Math.abs(+tf[p] - now[p]) > 1e-4 : +tf[p] !== +now[p])) vals[p] = +tf[p]; x.tf = Object.assign({}, x.tf || {}, { anchor: tf.anchor || (x.tf || {}).anchor || 'c' }); KF.setProps('ov', x, vals, u); }   /* alpha2：有關鍵影格的屬性＝在播放頭打點，沒有的＝改整段（同字卡 KF.setProps） */
  function ovBox(id) {
    const O = window.ReelOverlay, d = M.store.layers ? M.store.layers() : null; if (!O || !d) return null; const t = (M.store.view && M.store.view.t) || 0;
    const x = O.active(d).find(q => q.id === id); if (!x || t < x.start_s - 1e-6 || t >= x.start_s + x.dur) return null;
    const o = ovItemLive(id), m = M.store.media(o.media) || {}, sw = +(m.disp_w || m.w) || 2, sh = +(m.disp_h || m.h) || 2, g = O.frameGeomAt(o, ovK(x), BW, BH, sw, sh, fps());
    const cx = g.x + g.rw / 2, cy = g.y + g.rh / 2; return { cx, cy, w: g.bw, h: g.bh, rot: g.rot, px: cx, py: cy, ov: true };
  }
  function ovTfBox(tf, cx, cy, bw, bh) { const O = window.ReelOverlay; return Object.assign({}, tf, O.tfFromBox(tf.anchor || 'c', cx - bw / 2, cy - bh / 2, bw, bh, BW, BH)); }   /* 框中心＋大小 → tf（錨點那一邊照舊算邊距） */
  function gzGeom(g) {
    if (!g || !M.file) return null;
    if (g.kind === 'clip') { const s = gzStory(g.id), q = clipAt(M.store.view.t || 0); if (!s || !(M.cur === s.id || (q && q.s.id === s.id))) return null; if ((cardOn(s) || pkTarget(s)) && stOk() && M.vp && M.cur === s.id) return cardBox(s); const L = M.gzLive && M.gzLive.kind === 'clip' && M.gzLive.id === s.id ? M.gzLive : null; return gzClipBox(s, L ? L.crop : (s.crop || {}), L && L.rot != null ? L.rot : (+s.rot || 0)); }   /* P3：片段框＝片段畫面實際在畫布上的範圍（含縮放／旋轉；超出畫布的部分畫邊緣小三角） */
    if (g.kind === 'card') { const c = gzCard(g.id); if (!c || !cardVis([c], M.store.view.t || 0).length) return null; const L = cardLayout(c, 1, 0, null); if (!L) return null; const b = L.bb, p = 14; return { cx: (b[0] + b[2]) / 2, cy: (b[1] + b[3]) / 2, w: b[2] - b[0] + 2 * p, h: b[3] - b[1] + 2 * p, rot: +c.rot || 0, px: (b[0] + b[2]) / 2, py: (b[1] + b[3]) / 2 }; }
    if (g.kind === 'ov') return ovBox(g.id);   /* alpha1：疊加片段（V2…）＝畫框＝輸出的外框（frameGeom 同一份） */
    if (g.kind === 'cap') { const c = capNow(true); if (!c || !c.items.length) return null; const it = c.items.find(q => q.edit) || c.items[0], L = capLayout(it.text, it.st, c.zone); if (!L) return null; const b = L.box, pad = it.hid ? 24 * gzK() : 0;   /* 改字中：字旁多留 12 螢幕 px 的空白可以拖著移動 */ return { cx: (b.x0 + b.x1) / 2, cy: (b.y0 + b.y1) / 2, w: b.x1 - b.x0 + 16 + pad, h: b.y1 - b.y0 + 16 + pad, rot: 0, noRot: true, size: it.st.size || 1, px: (b.x0 + b.x1) / 2, py: (b.y0 + b.y1) / 2 }; }
    return null;
  }
  const gzTo = (g, lx, ly) => { const a = g.rot * Math.PI / 180, c = Math.cos(a), s = Math.sin(a); return { x: g.cx + lx * c - ly * s, y: g.cy + lx * s + ly * c }; };   // 框內座標 → 畫布（順時針為正）
  const gzFrom = (g, p) => { const a = -g.rot * Math.PI / 180, c = Math.cos(a), s = Math.sin(a), dx = p.x - g.cx, dy = p.y - g.cy; return { x: dx * c - dy * s, y: dx * s + dy * c }; };
  /* P3：片段來源畫面在畫布上的外框（旋轉前：來源中心相對畫布中心的位移＋來源大小×縮放比；再繞畫布中心轉 rot＝kgrot.glsl） */
  function gzClipBox(s, crop, rot) {
    const m = M.store.media(s.media) || {}, dw = +(m.disp_w || m.w) || 1920, dh = +(m.disp_h || m.h) || 1080, c = Object.assign({ cx: 0.5, cy: 0.5, zoom: 1 }, crop || {}), z = clamp(+c.zoom || 1, ZMIN, ZMAX);
    const bw = (dw / dh >= AR ? dh * AR : dw) / z, bh = (dw / dh >= AR ? dh : dw / AR) / z, sc = BW / bw;
    const cx = zcl(clamp(+c.cx, 0, 1) * dw, bw / 2, dw - bw / 2), cy = zcl(clamp(+c.cy, 0, 1) * dh, bh / 2, dh - bh / 2), ox = (dw / 2 - cx) * sc, oy = (dh / 2 - cy) * sc, a = rot * Math.PI / 180;
    return { cx: (BW / 2) + ox * Math.cos(a) - oy * Math.sin(a), cy: (BH / 2) + ox * Math.sin(a) + oy * Math.cos(a), w: dw * sc, h: dh * sc, rot, px: (BW / 2), py: (BH / 2), clip: true, vx: (cx / dw - 0.5) * dw * sc, vy: (cy / dh - 0.5) * dh * sc, zoom: z, mx: Math.abs(dw - bw) > 1, my: Math.abs(dh - bh) > 1 };   /* mx／my：這個方向能不能移 */
  }
  /* 把手（畫布座標）：四角（夾在畫布內 8px）＋旋轉（框外下方 24px；放不下＝框內，往中心移 24px）；邊中點不畫——字卡／字幕／片段都只做等比縮放 */
  function gzHandles(g, k) {
    const w = g.w / 2, h = g.h / 2, I = GZ_IN * k, cl = q => ({ x: clamp(q.x, I, BW - I), y: clamp(q.y, I, BH - I) }), inC = q => q.x >= I && q.x <= BW - I && q.y >= I && q.y <= BH - I, H = [];
    for (const [n, lx, ly] of [['nw', -w, -h], ['ne', w, -h], ['se', w, h], ['sw', -w, h]].concat(g.pick ? [['n', 0, -h], ['e', w, 0], ['s', 0, h], ['w', -w, 0]] : [])) { const q = cl(gzTo(g, lx, ly)); H.push({ n, x: q.x, y: q.y }); }   /* compose：選範圍多四邊把手（改形狀） */
    if (!g.noRot) { const D = GZ_RD * k, out = gzTo(g, 0, h + D); let an, r;
      if (inC(out)) { an = gzTo(g, 0, h); r = out; }
      else { an = cl(gzTo(g, 0, h)); const dx = g.px - an.x, dy = g.py - an.y, L = Math.hypot(dx, dy) || 1; r = { x: an.x + dx / L * D, y: an.y + dy / L * D }; }
      H.push({ n: 'rot', x: r.x, y: r.y, ax: an.x, ay: an.y }); }
    return H;
  }
  function gzHit(g, p) {   /* 把手／框內 → 'rot'|'nw'|'ne'|'se'|'sw'|'move'|null（命中 20×20 螢幕 px；片段＝畫布內都算框內） */
    const k = gzK(), r = GZ_HIT * k;
    for (const q of gzHandles(g, k).reverse()) if (Math.abs(p.x - q.x) <= r && Math.abs(p.y - q.y) <= r) return q.n;
    if (g.clip) return p.x >= 0 && p.x <= BW && p.y >= 0 && p.y <= BH ? 'move' : null;
    const q = gzFrom(g, p); return Math.abs(q.x) <= g.w / 2 && Math.abs(q.y) <= g.h / 2 ? 'move' : null;
  }
  function gzHits(p) {   /* 這一點上的物件（上層在前）：字卡（後加的在上）→ 字幕 → 片段 */
    const out = [], t = M.store.view.t || 0;
    for (const c of cardVis(cardList(), t).slice().reverse()) { const g = gzGeom({ kind: 'card', id: c.id }); if (g && gzFrom(g, p) && Math.abs(gzFrom(g, p).x) <= g.w / 2 && Math.abs(gzFrom(g, p).y) <= g.h / 2) out.push({ kind: 'card', id: c.id }); }
    { const g = gzGeom({ kind: 'cap' }); if (g && Math.abs(p.x - g.cx) <= g.w / 2 && Math.abs(p.y - g.cy) <= g.h / 2) out.push({ kind: 'cap', id: 'cap' }); }
    { const O = window.ReelOverlay, d = M.store.layers ? M.store.layers() : null; if (O && d) for (const x of O.active(d).slice().reverse()) { const g = ovBox(x.id); if (!g) continue; const q = gzFrom(g, p); if (Math.abs(q.x) <= g.w / 2 && Math.abs(q.y) <= g.h / 2) out.push({ kind: 'ov', id: x.id }); } }   /* alpha1：疊加（V5 在上） */
    const s = curClip() || (clipAt(t) || {}).s; if (s && p.x >= 0 && p.x <= BW && p.y >= 0 && p.y <= BH) out.push({ kind: 'clip', id: s.id });
    return out;
  }
  const gzSame = (a, b) => !!a && !!b && a.kind === b.kind && a.id === b.id;
  function gzSelect(t) {
    if (!(t && t.kind === 'cap') && capEd()) M.store.capEditEnd(true);   /* 框換掉／收掉＝改到一半的字先確定 */
    M.gz = t || null; M.gzKey = '';
    if (t && t.kind === 'card') { const sel = M.store.sel || {}; if (!(sel.kind === 'card' && sel.id === t.id)) { M.gzSelf = true; M.store.select('card', t.id); M.gzSelf = false; } }
    else if (t && t.kind === 'clip') { const sel = M.store.sel || {}; if (!(sel.kind === 'story' && sel.id === t.id)) { M.gzSelf = true; M.store.select('story', t.id); M.gzSelf = false; } }
    else if (t && t.kind === 'ov') { const sel = M.store.sel || {}; if (!(sel.kind === 'ov' && sel.id === t.id)) { M.gzSelf = true; M.store.select('ov', t.id); M.gzSelf = false; } }
    M.cardKey = ''; cardUpdate(); gzDraw();
  }
  function gzOnSelect() {   /* 外部（時間軸、右欄、Esc）改選取：選到別的東西或取消選取＝收框（出框只靠在監視器上雙擊）；alpha1：選到疊加片段＝直接出框 */
    if (M.gzSelf) return; const sel = M.store.sel || {}, z = M.gz;
    if (sel.kind === 'ov' && sel.id && !(z && z.kind === 'ov' && z.id === sel.id)) { if (M.pk) pkEnd(true); M.gz = { kind: 'ov', id: sel.id }; M.gzKey = ''; gzDraw(); return; }
    if (!z) return;
    if ((z.kind === 'card' && !(sel.kind === 'card' && sel.id === z.id)) || (z.kind === 'clip' && !(sel.kind === 'story' && sel.id === z.id)) || (z.kind === 'ov' && !(sel.kind === 'ov' && sel.id === z.id)) || (z.kind === 'cap' && !sel.kind)) { M.gz = null; M.gzKey = ''; M.cardKey = ''; cardUpdate(); gzDraw(); }
  }
  /* ---- P3 繪製：全部組成一個 ASS（框＋把手＋拖曳中的三分線／吸附線＋數值提示），每畫面最多送一次 osd-overlay 7809（gzApply 走 co('gz')） ---- */
  const gzN = v => Math.round(v * 10) / 10;
  const gzTxtW = (() => { let c = null; return (t, px) => { try { if (!c) c = document.createElement('canvas').getContext('2d'); c.font = '600 ' + px + 'px -apple-system,"PingFang TC","Microsoft JhengHei",sans-serif'; return c.measureText(t).width; } catch (e) { return t.length * px * 0.62; } }; })();
  function gzLabel(d) {   /* 拖曳中右上角的數值：縮放＝%（字卡＝字級 px）、移動＝X／Y（成片 px，畫面中心＝0；片段＝抓著畫面移動，正值＝內容往右／往下）、旋轉＝° */
    const L = d && d.live; if (!L) return ''; if (L.cmp) return L.lab || '';
    const sg = v => (v < 0 ? '−' : '') + Math.abs(Math.round(v)), deg = v => { const r = Math.round(v * 10) / 10; return (r < 0 ? '−' : '') + Math.abs(r) + '°'; };
    if (d.op === 'rot') return deg(L.rot || 0);
    if (L.kind === 'ov') { const g = ovBox(L.id); if (!g) return ''; return d.op === 'rot' ? deg(L.tf.rot || 0) : d.op === 'move' ? 'X ' + sg(g.cx - (BW / 2)) + '  Y ' + sg(g.cy - (BH / 2)) : Math.round((L.tf.w || 1) * 100) + '%'; }   /* alpha1 */
    if (d.op === 'move') { if (L.kind === 'clip') { const s = gzStory(L.id), b = s && gzClipBox(s, L.crop, 0); return b ? 'X ' + sg(-b.vx) + '  Y ' + sg(-b.vy) : ''; } return 'X ' + sg(L.x - (BW / 2)) + '  Y ' + sg(L.y - (BH / 2)); }
    if (L.kind === 'clip') return Math.round((L.crop.zoom || 1) * 100) + '%';
    if (L.kind === 'cap') return Math.round(L.size * 100) + '%';
    return Math.round(L.size) + ' px';
  }
  /* 控制點（2026-11-19 作者定案「D 隱形」）：平常只是 2.4px 小點（白＋暗邊），滑鼠停在把手上才長成圓角方塊（角）／旋轉環＋箭頭（旋轉），
     拖曳中填 --tl-sel（霧藍）。尺寸是螢幕 px（×k＝畫布 px）；命中區仍是 GZ_HIT（20×20），圖形變小也一樣好抓。st＝''／'hov'／'drag' */
  const gzHState = (n, d) => d && d.op === n ? 'drag' : (!d && M.gzHov === n ? 'hov' : '');
  /* tr98（作者：「控制點看起來很廉價」→ 方案 A 玻璃）：把手半透明——半透明白填＋細白邊＋淡黑暈（亮底也看得見）；滑過＝圓角方塊＋中心 --tl-sel 點、拖曳＝--tl-sel 半透明填＋實色邊。命中區不變（GZ_HIT 20×20 螢幕 px，只改畫法）。alpha：&H00&＝不透明、&HFF&＝全透明 */
  function gzHandleAss(q, k, st, T) {
    const { W, BK, ACC, circ, rrect, poly, ring, rring } = T, drag = st === 'drag';
    if (q.n === 'rot') {
      ring(q, 8 * k, 3 * k, BK, '&HC0&'); ring(q, 8 * k, 1.3 * k, drag ? ACC : W, drag ? '&H00&' : '&H26&'); circ(q, 2.2 * k, drag ? ACC : W, drag ? '&H00&' : '&H59&');
      const t = -0.6, tip = { x: q.x + Math.cos(t) * 8 * k, y: q.y + Math.sin(t) * 8 * k }, tx = -Math.sin(t), ty = Math.cos(t);   /* 環上的小箭頭（順時針） */
      poly([{ x: tip.x + Math.cos(t) * 2.6 * k, y: tip.y + Math.sin(t) * 2.6 * k }, { x: tip.x - Math.cos(t) * 2.6 * k, y: tip.y - Math.sin(t) * 2.6 * k }, { x: tip.x - tx * 3.2 * k, y: tip.y - ty * 3.2 * k }], drag ? ACC : W, '&H26&');
      return; }
    if (!st) { circ(q, 4.6 * k, BK, '&HC4&'); circ(q, 3.1 * k, W, '&H85&'); ring(q, 3.1 * k, 1.1 * k, W, '&H2E&'); return; }   /* 角把手平常：小圓點（隱形控制點） */
    if (drag) { rrect(q, 6.6 * k, 2.6 * k, BK, '&HCC&'); rrect(q, 5 * k, 1.8 * k, ACC, '&H40&'); rring(q, 5 * k, 1.8 * k, 1.2 * k, ACC); return; }
    rrect(q, 6.8 * k, 2.6 * k, BK, '&HCC&'); rrect(q, 5 * k, 1.8 * k, W, '&H8C&'); rring(q, 5 * k, 1.8 * k, 1.2 * k, W, '&H1F&'); circ(q, 1.5 * k, ACC);   /* 滑過 */
  }
  function gzAss(g, gg, k, d) {
    const W = assTok('--fx-box', '&HFFFFFF&'), BK = assTok('--fx-box-edge', '&H000000&'), out = [], ox = gg.ox, oy = gg.oy;
    const CL = '\\clip(' + gzN(ox) + ',' + gzN(oy) + ',' + gzN(ox + BW) + ',' + gzN(oy + BH) + ')';   /* 只畫在畫布內（框超出畫布的部分不畫） */
    const tag = (col, al) => '{\\an7\\pos(0,0)\\bord0\\shad0' + CL + '\\1c' + col + '\\1a' + (al || '&H00&') + '\\p1}';
    const P = q => gzN(q.x + ox) + ' ' + gzN(q.y + oy);
    const poly = (pts, col, al) => out.push(tag(col, al) + 'm ' + pts.map(P).join(' l ') + '{\\p0}');
    const lrect = (x0, y0, x1, y1, col, al) => poly([gzTo(g, x0, y0), gzTo(g, x1, y0), gzTo(g, x1, y1), gzTo(g, x0, y1)], col, al);   /* 框內座標的長方形（跟著框旋轉） */
    const crect = (x0, y0, x1, y1, col, al) => poly([{ x: x0, y: y0 }, { x: x1, y: y0 }, { x: x1, y: y1 }, { x: x0, y: y1 }], col, al);   /* 畫布座標 */
    const seg = (a, b, lw, col, al) => { const dx = b.x - a.x, dy = b.y - a.y, L = Math.hypot(dx, dy) || 1, nx = -dy / L * lw / 2, ny = dx / L * lw / 2; poly([{ x: a.x - nx, y: a.y - ny }, { x: b.x - nx, y: b.y - ny }, { x: b.x + nx, y: b.y + ny }, { x: a.x + nx, y: a.y + ny }], col, al); };
    const circ = (c, r, col, al) => out.push(tag(col, al) + trCirc(c.x + ox, c.y + oy, r) + '{\\p0}');
    const rrect = (c, hs, r, col, al) => { const x0 = c.x - hs + ox, x1 = c.x + hs + ox, y0 = c.y - hs + oy, y1 = c.y + hs + oy, q = r * 0.4477, n = gzN;
      out.push(tag(col, al) + 'm ' + n(x0 + r) + ' ' + n(y0) + ' l ' + n(x1 - r) + ' ' + n(y0) + ' b ' + n(x1 - q) + ' ' + n(y0) + ' ' + n(x1) + ' ' + n(y0 + q) + ' ' + n(x1) + ' ' + n(y0 + r) +
        ' l ' + n(x1) + ' ' + n(y1 - r) + ' b ' + n(x1) + ' ' + n(y1 - q) + ' ' + n(x1 - q) + ' ' + n(y1) + ' ' + n(x1 - r) + ' ' + n(y1) + ' l ' + n(x0 + r) + ' ' + n(y1) + ' b ' + n(x0 + q) + ' ' + n(y1) + ' ' + n(x0) + ' ' + n(y1 - q) + ' ' + n(x0) + ' ' + n(y1 - r) +
        ' l ' + n(x0) + ' ' + n(y0 + r) + ' b ' + n(x0) + ' ' + n(y0 + q) + ' ' + n(x0 + q) + ' ' + n(y0) + ' ' + n(x0 + r) + ' ' + n(y0) + '{\\p0}'); };
    const rrp = (c, hs, r, rev) => { const x0 = c.x - hs + ox, x1 = c.x + hs + ox, y0 = c.y - hs + oy, y1 = c.y + hs + oy, q = r * 0.4477, n = gzN;
      return rev ? 'm ' + n(x0 + r) + ' ' + n(y0) + ' b ' + n(x0 + q) + ' ' + n(y0) + ' ' + n(x0) + ' ' + n(y0 + q) + ' ' + n(x0) + ' ' + n(y0 + r) + ' l ' + n(x0) + ' ' + n(y1 - r) + ' b ' + n(x0) + ' ' + n(y1 - q) + ' ' + n(x0 + q) + ' ' + n(y1) + ' ' + n(x0 + r) + ' ' + n(y1) + ' l ' + n(x1 - r) + ' ' + n(y1) + ' b ' + n(x1 - q) + ' ' + n(y1) + ' ' + n(x1) + ' ' + n(y1 - q) + ' ' + n(x1) + ' ' + n(y1 - r) + ' l ' + n(x1) + ' ' + n(y0 + r) + ' b ' + n(x1) + ' ' + n(y0 + q) + ' ' + n(x1 - q) + ' ' + n(y0) + ' ' + n(x1 - r) + ' ' + n(y0)
        : 'm ' + n(x0 + r) + ' ' + n(y0) + ' l ' + n(x1 - r) + ' ' + n(y0) + ' b ' + n(x1 - q) + ' ' + n(y0) + ' ' + n(x1) + ' ' + n(y0 + q) + ' ' + n(x1) + ' ' + n(y0 + r) + ' l ' + n(x1) + ' ' + n(y1 - r) + ' b ' + n(x1) + ' ' + n(y1 - q) + ' ' + n(x1 - q) + ' ' + n(y1) + ' ' + n(x1 - r) + ' ' + n(y1) + ' l ' + n(x0 + r) + ' ' + n(y1) + ' b ' + n(x0 + q) + ' ' + n(y1) + ' ' + n(x0) + ' ' + n(y1 - q) + ' ' + n(x0) + ' ' + n(y1 - r) + ' l ' + n(x0) + ' ' + n(y0 + r) + ' b ' + n(x0) + ' ' + n(y0 + q) + ' ' + n(x0 + q) + ' ' + n(y0) + ' ' + n(x0 + r) + ' ' + n(y0); };
    const rring = (c, hs, r, lw, col, al) => out.push(tag(col, al) + rrp(c, hs, r, false) + ' ' + rrp(c, hs - lw, Math.max(0.5, r - lw), true) + '{\\p0}');   /* 圓角方環：外框順向＋內框反向＝挖空 */
    /* 拖曳中：三分線（1px 白 25%）＋吸附到的參考線（1px --tl-snap 通長線：畫面中線、IG 安全範圍上下緣） */
    if (d) { const t = 1 * k, A = '&HBF&'; for (const x of [BW / 3, BW * 2 / 3]) crect(x - t / 2, 0, x + t / 2, BH, W, A); for (const y of [BH / 3, BH * 2 / 3]) crect(0, y - t / 2, BW, y + t / 2, W, A);
      const sn = d.snap || {}, SC = assTok('--tl-snap', '&H4DFFC6&'), Z = capZone('ig');
      if (sn.sx === 'center') crect((BW / 2) - t / 2, 0, (BW / 2) + t / 2, BH, SC);
      const hy = sn.sy === 'center' ? (BH / 2) : sn.sy === 'safeTop' ? Z.top : sn.sy === 'safeBot' ? Z.bot : null; if (hy != null) crect(0, hy - t / 2, BW, hy + t / 2, SC);
      if (d.rotSnap) { const c = { x: g.px, y: g.py }; seg({ x: c.x - 2000, y: c.y }, { x: c.x + 2000, y: c.y }, t, SC); } }
    /* 選取框：外圍 40% 黑（每邊 1px）＋白線 1.5px；四邊各畫一段不重疊（轉角不疊兩次黑） */
    const w = g.w / 2, h = g.h / 2, band = (b, col, al) => { lrect(-w - b, -h - b, w + b, -h + b, col, al); lrect(-w - b, h - b, w + b, h + b, col, al); lrect(-w - b, -h + b, -w + b, h - b, col, al); lrect(w - b, -h + b, w + b, h - b, col, al); };
    band(1.75 * k, BK, '&H99&'); band(0.75 * k, W);
    /* 超出畫布：在畫布邊緣內側畫小三角指出延伸方向 */
    { const cs = [gzTo(g, -w, -h), gzTo(g, w, -h), gzTo(g, w, h), gzTo(g, -w, h)], xs = cs.map(q => q.x), ys = cs.map(q => q.y), e = 1, a = 3 * k, L = 7 * k, S = 6 * k;
      const tri = (tip, dx, dy) => { const bx = tip.x - dx * L, by = tip.y - dy * L, px = -dy * S, py = dx * S, pts = [tip, { x: bx + px, y: by + py }, { x: bx - px, y: by - py }];
        const grow = 1.2 * k, cx = (pts[0].x + pts[1].x + pts[2].x) / 3, cy = (pts[0].y + pts[1].y + pts[2].y) / 3, gp = pts.map(q => { const vx = q.x - cx, vy = q.y - cy, l = Math.hypot(vx, vy) || 1; return { x: q.x + vx / l * grow * 1.6, y: q.y + vy / l * grow * 1.6 }; });
        poly(gp, BK, '&H66&'); poly(pts, W); };
      if (Math.min(...xs) < -e) tri({ x: a, y: (BH / 2) }, -1, 0); if (Math.max(...xs) > BW + e) tri({ x: BW - a, y: (BH / 2) }, 1, 0);
      if (Math.min(...ys) < -e) tri({ x: (BW / 2), y: a }, 0, -1); if (Math.max(...ys) > BH + e) tri({ x: (BW / 2), y: BH - a }, 0, 1); }
    const HT = { W, BK, ACC: assTok('--tl-sel', '&HE4D0BC&'), circ, rrect, rring, poly,
      ring: (c, r, lw, col, al) => { const N = 28, O = [], I = []; for (let i = 0; i < N; i++) { const t = i / N * Math.PI * 2; O.push(P({ x: c.x + Math.cos(t) * (r + lw / 2), y: c.y + Math.sin(t) * (r + lw / 2) })); I.push(P({ x: c.x + Math.cos(-t) * (r - lw / 2), y: c.y + Math.sin(-t) * (r - lw / 2) })); } out.push(tag(col, al) + 'm ' + O.join(' l ') + ' m ' + I.join(' l ') + '{\\p0}'); } };   /* 圓環：外圈＋反向內圈＝挖空 */
    for (const q of gzHandles(g, k)) gzHandleAss(q, k, gzHState(q.n, d), HT);   /* 旋轉把手不再畫連線（D 隱形） */
    /* 拖曳中右上角數值（12px 白字、60% 黑底） */
    const lab = d ? gzLabel(d) : ''; if (lab) { const fs = 12 * k, tw = gzTxtW(lab, 12) * k, pad = 6 * k, x1 = BW - 8 * k, y0 = 8 * k, x0 = x1 - tw - 2 * pad, y1 = y0 + 20 * k;
      crect(x0, y0, x1, y1, BK, '&H66&'); out.push('{\\an9\\pos(' + gzN(x1 - pad + ox) + ',' + gzN(y0 + 3 * k + oy) + ')\\fs' + gzN(fs * 1.15) + '\\b1\\bord0\\shad0' + CL + '\\1c' + W + '\\1a&H00&}' + lab); }
    return out.join('\n');
  }
  function gzDraw() {
    if (!M.store) return; if (capEd()) M.store.capEditPlace(); const g = gzGeom(M.gz), gg = simGeom();
    if (!g) { if (M.gzKey !== 'none') { M.gzKey = 'none'; l4Osd(GZ_ID, ''); } return; }
    const ass = gzAss(g, gg, gzK(), M.gzDrag || null), key = ass + '|' + gg.rx + ',' + gg.ry; if (key === M.gzKey) return; M.gzKey = key;
    M.gzSent = (M.gzSent || 0) + 1; const t0 = performance.now(); Promise.resolve(l4Osd(GZ_ID, ass, gg.rx, gg.ry)).then(() => { M.gzAck = performance.now(); M.gzLat = M.gzAck - t0; }, () => {});
  }
  /* 片段旋轉即時預覽：kgrot.glsl 的 kg_rot（弧度）。即時畫面／EDL 才轉；整支預覽檔已經轉好＝0 */
  function rotNow() { if (!M.file || !(M.mode === 'clip' || inEdl())) return 0; const s = curClip(); if (!s) return 0; return rotOf(s, kfClipT(s)); }
  function rotOf(s, x) { if (M.gzLive && M.gzLive.kind === 'clip' && M.gzLive.id === s.id && M.gzLive.rot != null) return M.gzLive.rot; return window.TLSHARED.KF.has(s, 'rot') ? window.TLSHARED.KF.value('story', s, 'rot', x) : (+s.rot || 0); }   /* xf2s1：任一片段在片段內 x 秒的旋轉（第二路用；主路 rotNow＝目前片段） */
  function rotUpdate() { const r = rotNow(), s = curClip(), k = r.toFixed(2) + (bgBlack(s) ? 'k' : 'b'); if (k === M.rotKey) return; M.rotKey = k; M.shRot = r; M.shBg = bgBlack(s) ? 0 : 1; shSend(); }
  /* 片段：拖動＝移動畫面（構圖中心反向移動）；錨點＝zoom；旋轉後拖動方向照畫面上的方向 */
  function gzClipCrop(s, base, dx, dy, zoom) {
    const m = M.store.media(s.media) || {}, dw = +(m.disp_w || m.w) || 1920, dh = +(m.disp_h || m.h) || 1080, z = clamp(zoom, ZMIN, ZMAX);
    const bw0 = dw / dh >= AR ? dh * AR : dw, bh0 = dw / dh >= AR ? dh : dw / AR, bw = bw0 / z, bh = bh0 / z, sc = BW / bw;
    const a = -(+base.rot || 0) * Math.PI / 180, ux = dx * Math.cos(a) - dy * Math.sin(a), uy = dx * Math.sin(a) + dy * Math.cos(a);
    const cx = clamp(zcl(base.cx - ux / sc / dw, bw / 2 / dw, 1 - bw / 2 / dw), 0, 1), cy = clamp(zcl(base.cy - uy / sc / dh, bh / 2 / dh, 1 - bh / 2 / dh), 0, 1);
    return { cx: Math.round(cx * 10000) / 10000, cy: Math.round(cy * 10000) / 10000, zoom: Math.round(z * 1000) / 1000 };
  }
  function gzSnap(ev, g, cx, cy) {   /* 中心靠近畫面中線、框邊靠近安全範圍邊界：吸過去（TLSHARED.snapOk：磁鐵開、沒按 Alt） */
    const k = gzK(), T = 8 * k, Z = capZone('ig'); let sx = null, sy = null;
    if (!window.TLSHARED.snapOk(ev)) return { cx, cy, sx, sy };
    if (Math.abs(cx - (BW / 2)) < T) { cx = (BW / 2); sx = 'center'; }
    if (Math.abs(cy - (BH / 2)) < T) { cy = (BH / 2); sy = 'center'; }
    else if (Math.abs(cy + g.h / 2 - Z.bot) < T) { cy = Z.bot - g.h / 2; sy = 'safeBot'; }
    else if (Math.abs(cy - g.h / 2 - Z.top) < T) { cy = Z.top + g.h / 2; sy = 'safeTop'; }
    return { cx, cy, sx, sy };
  }
  function gzLiveEnter(t) {   /* 拖的期間：預覽檔（字卡／字幕／構圖都燒進去了）換成即時畫面同一格 */
    if (!M.paused) { mpv('set_property', 'pause', true); M.paused = true; }
    if (M.mode === 'story') { if (t.kind === 'clip') liveFor(t.id); }   /* P2a：片段＝EDL 就地套（預覽檔上換成同一格 EDL）；字卡／字幕一律 osd，不換畫面 */
    else if (M.liveEdit === true) clearTimeout(liveT);
  }
  window.addEventListener('pointermove', ev => {   /* 控制點 D：滑鼠停在把手上＝滑過狀態（換了才重畫） */
    if (M.gzDrag) return; const g = M.gz && gzGeom(M.gz); let h = null; if (g && M.file) { h = gzHit(g, gzPt(ev)); if (h === 'move') h = null; }
    if (h !== (M.gzHov || null)) { M.gzHov = h; gzDraw(); } }, true);
  function gzDown(ev) {
    if (!M.file || ev.button !== 0 || !M.store.data) return false; const p = gzPt(ev);
    const g = M.gz && gzGeom(M.gz); if (!g) return false;   /* 沒有變形框＝舊手勢（按住字幕／字卡拖、其他地方逐幀） */
    if (M.pk && M.pkBtn) { const b = M.pkBtn; if (p.x >= b[0] && p.x <= b[2] && p.y >= b[1] && p.y <= b[3]) { pkEnd(true); ev.preventDefault(); ev.stopPropagation(); return true; } }   /* compose：選範圍頂部〔完成〕 */
    const h = gzHit(g, p); if (!h) { if (M.pk) { pkEnd(true); ev.preventDefault(); ev.stopPropagation(); return true; } gzSelect(null); return false; }   /* 框外按下＝收框，這一下照舊（逐幀／拖字卡字幕）；選範圍中＝完成 */
    const tgt = M.gz, op = h, fresh = false;
    const g0 = gzGeom(tgt); if (!g0) return false;
    const base = tgt.kind === 'ov' ? { tf: ovTfNow(ovItemLive(tgt.id)), rot: g0.rot }
      : tgt.kind === 'card' ? (c => ({ x: +c.x, y: +c.y, size: +((c.style || {}).size) || 96, rot: +c.rot || 0 }))(gzCard(tgt.id))
      : tgt.kind === 'cap' ? { x: g0.cx, y: g0.cy, size: g0.size || 1 } : (s => Object.assign({ cx: 0.5, cy: 0.5, zoom: 1 }, s.crop || {}, { rot: +s.rot || 0, fr: g0.card ? cardVals(s) : null, pf: g0.pick && M.pk ? Object.assign({}, M.pk.f) : null }))(gzStory(tgt.id));
    if (g0.pick && M.pk) { const s0 = gzStory(tgt.id); M.pk.lay = pickLay(s0, Object.assign({}, cardVals(s0), M.pk.f), M.vp); }   /* 選範圍：拖的期間來源位置／比例固定 */
    const d = { id: ev.pointerId, sx: ev.clientX, sy: ev.clientY, p0: p, g0, base, tgt, op, moved: false, fresh, lay0: g0.pick && M.pk ? M.pk.lay : null };
    const move = e => {
      if (e.pointerId != null && d.id != null && e.pointerId !== d.id) return;
      if (!d.moved && Math.hypot(e.clientX - d.sx, e.clientY - d.sy) < 3) return;
      if (!d.moved) { d.moved = true; M.gzDrag = d; gzLiveEnter(tgt); }   /* P3：M.gzDrag＝拖曳中（畫三分線、吸附線、數值提示） */
      const p = gzPt(e), q = { shiftKey: e.shiftKey, altKey: e.altKey, ctrlKey: e.ctrlKey, metaKey: e.metaKey }; co('gz', () => gzApply(d, p, q));   /* P2a：每畫面最多算＋送一次 */
    };
    const end = e => {
      if (e && e.pointerId != null && d.id != null && e.pointerId !== d.id) return;
      window.removeEventListener('pointermove', move, true); window.removeEventListener('pointerup', end, true); window.removeEventListener('pointercancel', end, true);
      if (!d.moved) return;   /* 框內單擊＝不動作（換層用雙擊） */
      coFlush(); M.gzDrag = null;   /* P3：參考線、數值提示畫在 7809 同一個疊圖裡（不再另送 7805），放開時 gzCommit 的 gzDraw 一起收掉 */   /* P2a：最後一下還在合併佇列裡＝先套上，放開寫入的才是最後的位置 */
      gzCommit(d, e && e.type === 'pointercancel');
    };
    window.addEventListener('pointermove', move, true); window.addEventListener('pointerup', end, true); window.addEventListener('pointercancel', end, true);
    ev.preventDefault(); ev.stopPropagation(); return true;
  }
  function gzApply(d, p, e) {
    const g0 = d.g0, b = d.base, t = d.tgt; let L = null, snap = null;
    if (g0.card) return cmpApply(d, p, e);
    if (t.kind === 'ov') {   /* alpha1：疊加——拖＝移動（吸畫面中線／安全範圍）、角＝等比縮放（以中心）、把手＝旋轉（Shift 15°） */
      let tf = Object.assign({}, b.tf);
      if (d.op === 'move') { snap = gzSnap(e, g0, g0.cx + p.x - d.p0.x, g0.cy + p.y - d.p0.y); tf = ovTfBox(tf, snap.cx, snap.cy, g0.w, g0.h); }
      else if (d.op === 'rot') { const a0 = Math.atan2(d.p0.y - g0.py, d.p0.x - g0.px), a1 = Math.atan2(p.y - g0.py, p.x - g0.px); let r = nrm(b.rot + (a1 - a0) * 180 / Math.PI); d.rotSnap = false;
        if (e.shiftKey) r = nrm(Math.round(r / 15) * 15); else if (window.TLSHARED.snapOk(e) && Math.abs(r) < 2) { r = 0; d.rotSnap = true; } tf.rot = r; }
      else { const r = Math.max(0.05, Math.hypot(p.x - g0.px, p.y - g0.py) / Math.max(1, Math.hypot(d.p0.x - g0.px, d.p0.y - g0.py))), w = Math.min(4, Math.max(0.02, (+b.tf.w || 1) * r)), k = w / (+b.tf.w || 1); tf = ovTfBox(Object.assign(tf, { w }), g0.cx, g0.cy, g0.w * k, g0.h * k); }
      L = { kind: 'ov', id: t.id, tf, rot: +tf.rot || 0 }; d.live = L; M.gzLive = L; d.snap = snap; ovKick(); gzDraw(); return;
    }
    if (d.op === 'move') {
      const dx = p.x - d.p0.x, dy = p.y - d.p0.y;
      if (t.kind === 'clip') { const s = gzStory(t.id); let c = gzClipCrop(s, b, dx, dy, b.zoom); snap = { sx: null, sy: null };   /* P3：片段中心靠近畫面中線（8px）＝吸過去（Alt／磁鐵關＝不吸） */
        if (window.TLSHARED.snapOk(e)) { const bx = gzClipBox(s, c, 0), T = 8 * gzK(); if (bx.mx && Math.abs(bx.vx) < T) { c = Object.assign({}, c, { cx: 0.5 }); snap.sx = 'center'; } if (bx.my && Math.abs(bx.vy) < T) { c = Object.assign({}, c, { cy: 0.5 }); snap.sy = 'center'; } }
        L = { kind: 'clip', id: t.id, crop: c, rot: b.rot }; }
      else { snap = gzSnap(e, g0, g0.cx + dx, g0.cy + dy); const ox = snap.cx - g0.cx, oy = snap.cy - g0.cy;
        L = t.kind === 'card' ? { kind: 'card', id: t.id, x: Math.round(b.x + ox), y: Math.round(b.y + oy), size: b.size, rot: b.rot } : { kind: 'cap', x: Math.round(b.x + ox), y: Math.round(b.y + oy), size: b.size }; }
    } else if (d.op === 'rot') {
      const a0 = Math.atan2(d.p0.y - g0.py, d.p0.x - g0.px), a1 = Math.atan2(p.y - g0.py, p.x - g0.px); let r = nrm(b.rot + (a1 - a0) * 180 / Math.PI); d.rotSnap = false;   /* P3：繞樞紐轉（片段＝畫布中心，＝kgrot.glsl） */
      if (e.shiftKey) r = nrm(Math.round(r / 15) * 15); else if (window.TLSHARED.snapOk(e) && Math.abs(r) < 2) { r = 0; d.rotSnap = true; }   /* Shift＝15° 一格；靠近 0° 吸回正（畫一條水平吸附線） */
      L = t.kind === 'card' ? { kind: 'card', id: t.id, x: b.x, y: b.y, size: b.size, rot: r } : { kind: 'clip', id: t.id, crop: { cx: b.cx, cy: b.cy, zoom: b.zoom }, rot: r };
    } else {   /* 角／邊錨點：等比縮放（字卡沒有寬度的概念、字幕寬度是平台安全範圍，邊錨點也等比） */
      const r = Math.max(0.05, Math.hypot(p.x - g0.px, p.y - g0.py) / Math.max(1, Math.hypot(d.p0.x - g0.px, d.p0.y - g0.py)));
      if (t.kind === 'card') L = { kind: 'card', id: t.id, x: b.x, y: b.y, size: Math.round(clamp(b.size * r, 24, 400)), rot: b.rot };
      else if (t.kind === 'cap') L = { kind: 'cap', x: b.x, y: b.y, size: Math.round(clamp(b.size * r, 0.6, 1.6) * 100) / 100 };
      else L = { kind: 'clip', id: t.id, crop: gzClipCrop(gzStory(t.id), b, 0, 0, b.zoom * r), rot: b.rot };
    }
    d.live = L; M.gzLive = L; d.snap = snap;
    if (L.kind === 'card') { M.cardLive = { id: L.id, x: L.x, y: L.y, size: L.size, rot: L.rot }; cardUpdate(); }
    else if (L.kind === 'cap') { const s = curClip(); if (s) { M.capLive = { sid: s.id, x: L.x, y: L.y, size: L.size }; M.capKey = ''; capUpdate(); } }
    else { M.live = L.crop; applyCrop(L.crop); rotUpdate(); padLater(); }
    gzDraw();   /* P3：框＋三分線＋吸附線＋數值提示＝一個 osd-overlay（每畫面一次） */
  }
  function gzCommit(d, cancel) {
    if (d.g0 && d.g0.card) return cmpCommit(d, cancel);
    M.gzDrag = null; const L = d.live, t = d.tgt; M.gzLive = null; M.cardLive = null; M.capLive = null; M.live = null; M.cardKey = ''; M.capKey = ''; M.gzKey = '';
    if (cancel || !L) { cardUpdate(); capUpdate(); rotUpdate(); const s = curClip(); if (s) applyCrop(s.crop); ovKick(); gzDraw(); afterEdit(); return; }
    if (L.kind === 'ov') { if (M.store.editLayers) M.store.editLayers(d.op === 'rot' ? LC.t('reel.ov.insp.undoRot') : d.op === 'move' ? LC.t('reel.ov.insp.undoPos') : LC.t('reel.ov.insp.undoSize'), doc => { const x = doc.items.find(q => q.id === L.id); if (x) ovSetTf(x, L.tf, ovU(x)); }); ovKick(); gzDraw(); return; }   /* alpha1：一次拖曳＝一個復原點（alpha2：有關鍵影格＝在播放頭打點） */
    if (L.kind === 'card') M.store.editCards(d.op === 'move' ? LC.t('reel.mon.s.onEnd.04') : d.op === 'rot' ? LC.t('reel.mon.s.gzCommit.01') : LC.t('reel.mon.s.gzCommit.02'), list => { const k = list.find(q => q.id === L.id); if (k) { const KF = window.TLSHARED.KF, u = M.store.kfTc(L.id), cur = gzCard(L.id) || {}, vals = {}; const want = { x: L.x, y: L.y, size: L.size, rot: L.rot }, have = { x: +cur.x, y: +cur.y, size: +((cur.style || {}).size), rot: +cur.rot || 0 }; for (const p in want) if (!KF.has(k, p) || Math.abs(want[p] - have[p]) > (p === 'rot' ? 0.05 : 0.5)) vals[p] = want[p]; k.style = Object.assign({}, k.style || {}); if (vals.size != null && !KF.has(k, 'size')) { k.style.size = vals.size; delete vals.size; } KF.setProps('card', k, vals, u); } });
    else if (L.kind === 'cap') { if (M.store.editCapStyle) M.store.editCapStyle(d.op === 'move' ? LC.t('reel.mon.s.onEnd.01') : LC.t('reel.mon.s.gzCommit.03'), { pos: 'custom', x: L.x, y: L.y, size: L.size }); }
    else M.store.edit(d.op === 'move' ? LC.t('reel.mon.s.gzCommit.04') : d.op === 'rot' ? LC.t('reel.mon.s.gzCommit.05') : LC.t('reel.mon.s.gzCommit.06'), st => { const s = st.find(x => x.id === L.id); if (!s) return; const b4 = window.ReelInspector && window.ReelInspector.scopeSnap ? window.ReelInspector.scopeSnap(s, 'crop') : null; { const KF = window.TLSHARED.KF, t0 = M.store.kfT(L.id), cur = M.store.kfCrop(s) || {}, vals = {}; for (const k of ['cx', 'cy', 'zoom']) if (!KF.has(s, k) || Math.abs(L.crop[k] - (cur[k] != null ? cur[k] : 0)) > 1e-4) vals[k] = L.crop[k]; if (KF.has(s, 'rot')) { if (Math.abs(L.rot - KF.value('story', s, 'rot', t0)) > 0.05) vals.rot = L.rot; } else if (Math.abs(L.rot) >= 0.05) s.rot = L.rot; else delete s.rot; KF.setProps('story', s, vals, t0); } if (window.ReelInspector && window.ReelInspector.scopeSpread) window.ReelInspector.scopeSpread(st, s, 'crop', b4); });
    { const s = curClip(); if (s) { M.lastCrop = ''; applyCrop(s.crop); } }   /* 放開：照存檔值重送構圖（拖的期間送的是即時值） */
    cardUpdate(); capUpdate(); rotUpdate(); gzDraw(); afterEdit();
    if (M.store.toast) M.store.toast({ card: { move: LC.t('reel.mon.s.onEnd.05'), rot: LC.t('reel.mon.s.gzCommit.07') }, cap: { move: LC.t('reel.mon.s.gzCommit.08') }, clip: { move: LC.t('reel.mon.s.gzCommit.09'), rot: LC.t('reel.mon.s.gzCommit.10') } }[L.kind][d.op] || ({ card: LC.t('reel.mon.s.gzCommit.11'), cap: LC.t('reel.mon.s.gzCommit.12'), clip: LC.t('reel.mon.s.gzCommit.13') })[L.kind]);
  }
  /* compose：卡片框／選範圍的拖曳（畫布座標；旋轉中的片段：先轉回卡片自己的方向） */
  function cmpApply(d, p, e) {
    const g0 = d.g0, b = d.base, t = d.tgt, s = gzStory(t.id); if (!s) return; const a = -(g0.rot || 0) * Math.PI / 180, dx0 = p.x - d.p0.x, dy0 = p.y - d.p0.y, lx = dx0 * Math.cos(a) - dy0 * Math.sin(a), ly = dx0 * Math.sin(a) + dy0 * Math.cos(a);
    const [dw, dh] = dispWH(s, M.vp), MIN = 0.05; let lab = '', snap = null;
    if (g0.pick && M.pk && b.pf) {   /* 選範圍 */
      const lay = M.pk.lay || pickLay(s, Object.assign({}, cardVals(s), b.pf), M.vp), du = lx / lay.W, dv = ly / lay.H, f0 = b.pf; let L = f0.x, T = f0.y, R = f0.x + f0.w, B = f0.y + f0.h;
      if (d.op === 'move') { L = clamp(f0.x - du, 0, 1 - f0.w); T = clamp(f0.y - dv, 0, 1 - f0.h); R = L + f0.w; B = T + f0.h; if (d.lay0) M.pk.lay = Object.assign({}, d.lay0, { L: d.lay0.L + (f0.x - L) * d.lay0.W, T: d.lay0.T + (f0.y - T) * d.lay0.H }); }   /* 拖畫面＝素材在卡片後面滑動（跟手同方向）：卡片不動、來源跟著手移 */
      else { const o = d.op; if (o.includes('w')) L = clamp(f0.x + du, 0, R - MIN); if (o.includes('e')) R = clamp(f0.x + f0.w + du, L + MIN, 1); if (o.includes('n')) T = clamp(f0.y + dv, 0, B - MIN); if (o.includes('s')) B = clamp(f0.y + f0.h + dv, T + MIN, 1);
        const rr = PK_RATIO[M.pk.ratio], want = rr < 0 ? dw / dh : rr;
        if (want > 0 && !e.shiftKey) {   /* 比例鎖住：角＝以對角為錨點等比；邊＝另一邊以中心等比（Shift 暫時解鎖） */
          let w = R - L, h = B - T; const cur = (w * dw) / (h * dh);
          if (o.length === 2) { if (cur > want) w = h * dh * want / dw; else h = w * dw / want / dh; if (o.includes('w')) L = R - w; else R = L + w; if (o.includes('n')) T = B - h; else B = T + h; }
          else if (o === 'e' || o === 'w') { h = w * dw / want / dh; const c = (f0.y + f0.h / 2); T = c - h / 2; B = c + h / 2; }
          else { w = h * dh * want / dw; const c = (f0.x + f0.w / 2); L = c - w / 2; R = c + w / 2; }
          if (L < 0 || T < 0 || R > 1 || B > 1 || R - L < MIN || B - T < MIN) { L = M.pk.f.x; T = M.pk.f.y; R = L + M.pk.f.w; B = T + M.pk.f.h; } } }   /* 超出來源＝停在上一個合法值 */
      M.pk.f = { x: L, y: T, w: R - L, h: B - T }; lab = Math.round((R - L) * dw) + ' × ' + Math.round((B - T) * dh); cmpEmit();
    } else if (d.op === 'move') {   /* 卡片上下移：卡片中心靠近畫面中線、上下緣靠近 IG 安全範圍＝吸過去 */
      const ch = g0.h, cyPx = clamp(b.fr.cy * BH + ly, ch / 2, BH - ch / 2), Z = capZone('ig'), T = 8 * gzK(); let y = cyPx; snap = { sx: null, sy: null };
      if (window.TLSHARED.snapOk(e)) { if (Math.abs(y - (BH / 2)) < T) { y = (BH / 2); snap.sy = 'center'; } else if (Math.abs(y - ch / 2 - Z.top) < T) { y = Z.top + ch / 2; snap.sy = 'safeTop'; } else if (Math.abs(y + ch / 2 - Z.bot) < T) { y = Z.bot - ch / 2; snap.sy = 'safeBot'; } }
      M.fmLive = { sid: s.id, cy: Math.round(y / BH * 10000) / 10000 }; const v = Math.round(y - (BH / 2)); lab = 'Y ' + (v < 0 ? '−' : '') + Math.abs(v);
    } else {   /* 卡片寬：拉角＝等比（中心距離比例） */
      const r = Math.max(0.05, Math.hypot(p.x - g0.cx, p.y - g0.cy) / Math.max(1, Math.hypot(d.p0.x - g0.cx, d.p0.y - g0.cy))), wd = clamp(b.fr.width * r, 0.5, 1);
      M.fmLive = { sid: s.id, width: Math.round(wd * 1000) / 1000 }; lab = Math.round(wd * 100) + '%';
    }
    d.live = { kind: 'clip', id: s.id, cmp: true, lab }; d.snap = snap; M.gzLive = null;
    applyCrop(M.live || M.store.kfCrop(s)); gzDraw();
  }
  function cmpCommit(d, cancel) {
    M.gzDrag = null; M.gzKey = ''; const t = d.tgt, s = gzStory(t.id), L = M.fmLive && s && M.fmLive.sid === s.id ? Object.assign({}, M.fmLive) : null; M.fmLive = null;
    if (d.g0.pick) { if (M.pk) { if (cancel && d.base.pf) M.pk.f = d.base.pf; M.pk.lay = null; pkRe(); cmpEmit(); } return; }   /* 選範圍：放手只重排（寫入在〔完成〕） */
    if (cancel || !L || !s) { if (s) applyCrop(M.live || M.store.kfCrop(s)); gzDraw(); afterEdit(); return; }
    delete L.sid; M.store.edit(d.op === 'move' ? MON_TX.undoCardMove : MON_TX.undoCardSize, st => { const x = st.find(q => q.id === t.id); if (!x) return; const b4 = window.ReelInspector && window.ReelInspector.scopeSnap ? window.ReelInspector.scopeSnap(x, 'crop') : null; x.frame = Object.assign({}, x.frame || {}, L); if (window.ReelInspector && window.ReelInspector.scopeSpread) window.ReelInspector.scopeSpread(st, x, 'crop', b4); });   /* 全部素材：只帶這次改到的值（2026-11-30 t6） */
    { const c = curClip(); if (c) applyCrop(M.live || M.store.kfCrop(c)); } gzDraw(); afterEdit();
    if (M.store.toast) M.store.toast(d.op === 'move' ? MON_TX.cardMoved : MON_TX.cardSized);
  }
  function gzDbl(ev) {   /* 雙擊：字幕＝變形框＋就地改字（capDblEdit）；其他＝這一點最上層的物件出變形框；已經是框的那個在這一點上＝換下一層；什麼都沒有＝收框 */
    if (!M.file || !M.store.data) return; if (capEd()) M.store.capEditEnd(true); else if (capDblEdit(ev)) { ev.preventDefault(); return; } const p0 = gzPt(ev);   /* 改字中在字旁空白再雙擊＝確定並照舊換下一層 */
    { const g = M.gz && M.gz.kind === 'clip' && gzGeom(M.gz); if (g && g.card && gzHit(g, p0) === 'move') { if (M.pk) pkEnd(true); else pkEnter(M.gz.id); ev.preventDefault(); return; } }   /* compose：雙擊卡片＝選範圍（再雙擊＝完成） */
    const hs = gzHits(p0); if (!hs.length) { if (M.gz) gzSelect(null); return; }
    const i = hs.findIndex(h => gzSame(h, M.gz)); gzSelect(hs[(i + 1) % hs.length]); ev.preventDefault();
  }
  /* 方向鍵微移（keymap.js 的上一幀／下一幀／上下接點鍵；監視器有變形框時改成微移 1px、Shift 10px；沒有框＝照原本）：每按一次就寫入，連按合成一個復原點 */
  function gzNudge(dx, dy) {
    const t = M.gz, g = gzGeom(t); if (!g) return false;
    if (g.card) { const s = gzStory(t.id); if (!s) return false; const [dw, dh] = dispWH(s, M.vp);
      if (M.pk) { const f = M.pk.f; M.pk.f = Object.assign({}, f, { x: clamp(f.x + dx / dw, 0, 1 - f.w), y: clamp(f.y + dy / dh, 0, 1 - f.h) }); M.pk.lay = null; pkRe(); cmpEmit(); return true; }   /* 選範圍：方向鍵移範圍（來源 1px／Shift 10px） */
      if (!dy) return true; const cy = clamp(cardVals(s).cy + dy / BH, 0, 1); M.store.edit(MON_TX.undoCardMove, st => { const x = st.find(q => q.id === t.id); if (x) x.frame = Object.assign({}, x.frame || {}, { cy: Math.round(cy * 10000) / 10000 }); }, { merge: 'gznudge:' + t.id }); gzDraw(); return true; }   /* 卡片：↑↓ 上下移 */
    if (t.kind === 'ov') { if (M.store.editLayers) M.store.editLayers(LC.t('reel.ov.insp.undoPos'), doc => { const x = doc.items.find(q => q.id === t.id); if (x) ovSetTf(x, ovTfBox(ovTfNow(x), g.cx + dx, g.cy + dy, g.w, g.h), ovU(x)); }, { merge: 'gznudge:' + t.id }); ovKick(); gzDraw(); return true; }   /* alpha1（alpha2：關鍵影格自動打點） */
    if (t.kind === 'card') { const c = gzCard(t.id); if (!c) return false; M.store.editCards(LC.t('reel.mon.s.gzNudge.01'), list => { const k = list.find(q => q.id === t.id); if (k) window.TLSHARED.KF.setProps('card', k, { x: clamp(Math.round(+c.x + dx), 0, BW), y: clamp(Math.round(+c.y + dy), 0, BH) }, M.store.kfTc(t.id)); }, { merge: 'gznudge:' + t.id }); }
    else if (t.kind === 'cap') { if (M.store.editCapStyle) M.store.editCapStyle(LC.t('reel.mon.s.gzNudge.02'), { pos: 'custom', x: Math.round(g.cx + dx), y: Math.round(g.cy + dy) }); }
    else { const s = gzStory(t.id); if (!s) return false; const c = gzClipCrop(s, Object.assign({ cx: 0.5, cy: 0.5, zoom: 1 }, s.crop || {}, { rot: +s.rot || 0 }), dx, dy, (s.crop && s.crop.zoom) || 1); M.store.edit(LC.t('reel.mon.s.gzNudge.03'), st => { const x = st.find(q => q.id === t.id); if (x) { const KF = window.TLSHARED.KF, cur = M.store.kfCrop(x) || {}, vals = {}; for (const k of ['cx', 'cy', 'zoom']) if (!KF.has(x, k) || Math.abs(c[k] - (cur[k] != null ? cur[k] : 0)) > 1e-4) vals[k] = c[k]; KF.setProps('story', x, vals, M.store.kfT(t.id)); } }, { merge: 'gznudge:' + t.id }); }
    M.cardKey = ''; M.capKey = ''; cardUpdate(); capUpdate(); gzDraw(); return true;
  }
  /* 監視器介面文字（W10 新增／改動的；規則 19：集中、1.0 抽語言檔）。鍵＝用途 */
  const LOOP1_SVG = '<svg class="ico" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><defs><mask id="lp1a" maskUnits="userSpaceOnUse" x="0" y="0" width="24" height="24"><rect class="k" width="24" height="24" fill="#fff" stroke="none"/><circle class="k" cx="18" cy="18" r="7" fill="#000" stroke="none"/></mask><mask id="lp1b" maskUnits="userSpaceOnUse" x="0" y="0" width="24" height="24"><circle class="k" cx="18" cy="18" r="5.6" fill="#fff" stroke="none"/><path class="k" d="M16.1 16.5 18.4 15.2V21" stroke="#000" stroke-width="2.1" fill="none"/></mask></defs><g mask="url(#lp1a)"><path d="m17 2 4 4-4 4"/><path d="M3 11v-1a4 4 0 0 1 4-4h14"/><path d="m7 22-4-4 4-4"/><path d="M21 13v1"/><path d="M17 18H3"/></g><circle cx="18" cy="18" r="5.6" fill="currentColor" stroke="none" mask="url(#lp1b)"/></svg>';   /* mon110（作者：1 看不清楚）：Lucide repeat 外加右下實心徽章，1 以 mask 鏤空（粗體）；20px 框、線寬 1.75px 與其他播控 icon 一致。方案比較見 _build/mon110_shots/loop_compare */
  const XF_ICON = '<rect x="1.8" y="2.8" width="8" height="8" rx="1.4"/><rect x="6.2" y="5.2" width="8" height="8" rx="1.4" stroke-dasharray="1.7 1.5"/>';   /* xfmac：溶接（兩格疊、後一格虛線） */
  const MON_TX = {
    center: LC.t('reel.mon.mon.center'), face: LC.t('reel.mon.mon.face'), faceBusy: LC.t('reel.mon.mon.faceBusy'), render: LC.t('reel.mon.mon.render'), srcX: LC.t('reel.mon.mon.srcX'),   /* icon88：只留 icon 的按鈕，文字進 title／aria-label */
    cardOvl: LC.t('reel.mon.mon.cardOvl'),   /* card87：mpv overlay-add 失敗，吐司一次 ≤24 */
    loop: LC.t('reel.mon.mon.loop'),                                      // 播控列鈕 ≤6
    loopTip: LC.t('reel.mon.mon.loopTip'),                     // 循環鈕滑過說明
    volMl: LC.t('reel.mon.mon.volMl'),                                     // 音量拉桿名稱（收進 ⋯ 時當列名）≤4
    spdTip: LC.t('reel.mon.mon.spdTip'),   // 倍速鈕滑過說明＋aria-label（{v}目前、{n}下一檔）
    spdAria: LC.t('reel.mon.mon.spdAria'),
    spdMl: LC.t('reel.mon.mon.spdMl'),                                     // 速度鈕收進 ⋯ 時的列名 ≤4
    faceBusy: LC.t('reel.mon.mon.faceBusy'),                           // 構圖墊下方狀態 ≤8
    faceToast: LC.t('reel.mon.mon.faceToast'),   // 開始偵測時的吐司，一行內
    noFx: LC.t('reel.mon.mon.noFx'),
    pickTip: LC.t('reel.mon.mon.pickTip'),          // compose：選範圍頂部提示列（監視器上），一行 ≤16
    pickDone: LC.t('reel.mon.mon.pickDone'),                                  // 選範圍頂部按鈕 ≤4
    pickSaved: LC.t('reel.mon.mon.pickSaved'),                           // 選範圍完成的吐司 ≤8
    undoPick: LC.t('reel.mon.mon.undoPick'),                                // 復原點名稱 ≤6
    undoCardMove: LC.t('reel.mon.mon.undoCardMove'), undoCardSize: LC.t('reel.mon.mon.undoCardSize'),  // 復原點名稱 ≤6
    cardMoved: LC.t('reel.mon.mon.cardMoved'), cardSized: LC.t('reel.mon.mon.cardSized'), // 吐司 ≤8
    skinFx: LC.t('reel.mon.mon.skinFx'),   // fix871：mpv 回報 shader hook 失敗（main.js skinFail）時吐司一次
    skinErr: LC.t('reel.mon.mon.skinErr')                       // 磨皮 BETA：skin.py 失敗吐司（{e}＝原因，截 80 字）   // win87：kgrot.glsl 沒載入（Windows mpv 退回 --vo=gpu）時吐司一次（每次開 App 一次），一行內 ≤48 字
  };
  /* blank（0.5.86 作者）：介面預覽＝單一按鈕（左鍵開關、右鍵選平台）；原本的下拉一打開就被播控列重排收掉 */
  const SIM_TX = {
    btn: { ig: 'IG', dy: LC.t('reel.mon.sim.btn.dy') },                       // 播控列按鈕的平台名（tr98 起按鈕只畫 icon，名稱進 data-plat／tooltip）≤2
    tip: LC.t('reel.mon.sim.tip'),         // 按鈕滑過說明，一行
    head: LC.t('reel.mon.sim.head'),                              // 右鍵選單標題 ≤8
    plat: { ig: LC.t('reel.mon.sim.plat.ig'), dy: LC.t('reel.mon.sim.plat.dy') },              // 選單項目（選了＝換平台並打開預覽）
    off: LC.t('reel.mon.sim.off'),                               // 選單項目：關掉 ≤8
    tipS: { off: LC.t('reel.mon.sim.tipS.off'), ig: LC.t('reel.mon.sim.tipS.ig'), dy: LC.t('reel.mon.sim.tipS.dy') },   // 單點循環：關→IG→抖音→關，依狀態換
    more: LC.t('reel.mon.sim.more'),                                    // 收進 ⋯ 時按鈕旁的子選單鈕 ≤4
    ml: LC.t('reel.mon.sim.ml'),                                    // 收進 ⋯ 時的列名 ≤4
  };
  const SIM_PLAT_LS = 'reel.simPlat';
  /* ---------- compose 監視器操作（0.5.87）：右欄「構圖」頁打開＝選到的片段直接出變形框（不用雙擊）；
     卡片：框＝卡片，拖＝上下移（吸畫面中線、IG 安全範圍上下緣）、拉角＝卡片寬（等比）；雙擊卡片／Enter／右欄〔選範圍〕＝「選範圍」子狀態：
     卡片原地不動、框外露出同一支素材（shader kf_gh）、拖＝素材在卡片後面滑動、拉邊／角＝改範圍形狀（比例鎖住＝等比，Shift 暫時解鎖；拖的期間來源不縮放，放手重排成卡片寬）；
     Enter／〔完成〕／點框外＝寫入（一個復原點），Esc＝取消。全部即時（拉伸路徑），不重算預覽。 ---------- */
  const PK_ID = 7813;   /* 選範圍頂部提示列（osd） */
  const PK_RATIO = { free: 0, orig: -1, '4:3': 4 / 3, '1:1': 1, '4:5': 0.8, '16:9': 16 / 9 };
  function cmpEmit() { try { window.dispatchEvent(new CustomEvent('reel:cmppick', { detail: M.pk ? { sid: M.pk.sid, on: true, ratio: M.pk.ratio, f: Object.assign({}, M.pk.f) } : { on: false } })); } catch (e) {} }
  function pkTarget(s) { return !!(M.pk && s && M.pk.sid === s.id); }
  function pkEnter(sid) {
    const s = (M.store.story || []).find(x => x.id === sid); if (!s || !cardOn(s) || !stOk()) return false;
    if (M.pk) pkEnd(true);
    liveFor(sid); if (!M.paused) { mpv('set_property', 'pause', true); M.paused = true; }
    const f = cardVals(s); M.pk = { sid, f: { x: f.x, y: f.y, w: f.w, h: f.h }, f0: { x: f.x, y: f.y, w: f.w, h: f.h }, ratio: 'free', lay: null };
    M.gz = { kind: 'clip', id: sid }; M.gzKey = ''; pkRe(); cmpEmit(); return true;
  }
  function pkRe() { const s = curClip(); if (s) applyCrop(M.live || M.store.kfCrop(s)); pkHint(); gzDraw(); }
  function pkEnd(commit) {
    const P = M.pk; if (!P) return false; M.pk = null; M.gzKey = ''; pkHint(); cmpEmit();
    const r4 = v => Math.round(v * 10000) / 10000, f = { x: r4(P.f.x), y: r4(P.f.y), w: r4(P.f.w), h: r4(P.f.h) }, ch = ['x', 'y', 'w', 'h'].some(k => Math.abs(f[k] - P.f0[k]) > 1e-4);
    if (commit && ch) { M.store.edit(MON_TX.undoPick, st => { const x = st.find(q => q.id === P.sid); if (!x) return; const b4 = window.ReelInspector && window.ReelInspector.scopeSnap ? window.ReelInspector.scopeSnap(x, 'crop') : null; x.frame = Object.assign({}, x.frame || {}, f); if (window.ReelInspector && window.ReelInspector.scopeSpread) window.ReelInspector.scopeSpread(st, x, 'crop', b4); }); if (M.store.toast) M.store.toast(MON_TX.pickSaved); }
    { const s = curClip(); if (s) applyCrop(M.live || M.store.kfCrop(s)); } gzDraw(); afterEdit(); return true;
  }
  function pkRatio(r) {   /* 範圍形狀 chips：套比例（中心不動、塞進來源）並鎖住；free＝解鎖 */
    const P = M.pk; if (!P || !(r in PK_RATIO)) return; P.ratio = r; const s = curClip(); if (!s) return;
    const [dw, dh] = dispWH(s, M.vp), want = PK_RATIO[r] < 0 ? dw / dh : PK_RATIO[r];
    if (want > 0) { const f = P.f, cx = f.x + f.w / 2, cy = f.y + f.h / 2, area = f.w * dw * f.h * dh; let pw = Math.sqrt(area * want), ph = pw / want;
      const k = Math.min(1, dw / pw, dh / ph); pw *= k; ph *= k; const w = pw / dw, h = ph / dh; P.f = { x: clamp(cx - w / 2, 0, 1 - w), y: clamp(cy - h / 2, 0, 1 - h), w, h }; }
    P.lay = null; pkRe(); cmpEmit();
  }
  function pkHint() {   /* 頂部提示列＋〔完成〕（osd；點擊照畫布座標判斷 M.pkBtn） */
    if (!M.pk || !M.file) { M.pkBtn = null; if (M.pkOn) { M.pkOn = false; l4Osd(PK_ID, ''); } return; }
    const gg = simGeom(), k = gzK(), W = assTok('--fx-box', '&HFFFFFF&'), BK = assTok('--fx-box-edge', '&H000000&'), ACC = assTok('--accent-fill', '&HCC7A2F&'), n = gzN, ox = gg.ox, oy = gg.oy;
    const pad = 10 * k, h = 34 * k, lab = MON_TX.pickDone, bw = gzTxtW(lab, 13) * k + 2 * pad, x1 = BW - 8 * k, y0 = 8 * k, bx0 = x1 - bw, room = bx0 - 8 * k - 2 * pad, fs = Math.min(13 * k, 13 * k * room / Math.max(1, gzTxtW(MON_TX.pickTip, 13) * k * 0.92));   /* 提示字放不下（窄監視器）＝縮小字，不壓到〔完成〕 */
    const box = (x0, y0, x1, y1, col, al) => '{\\an7\\pos(0,0)\\bord0\\shad0\\1c' + col + '\\1a' + (al || '&H00&') + '\\p1}m ' + n(x0 + ox) + ' ' + n(y0 + oy) + ' l ' + n(x1 + ox) + ' ' + n(y0 + oy) + ' ' + n(x1 + ox) + ' ' + n(y1 + oy) + ' ' + n(x0 + ox) + ' ' + n(y1 + oy) + '{\\p0}';
    const out = [box(8 * k, y0, x1, y0 + h, BK, '&H4D&'), box(bx0 + 3 * k, y0 + 4 * k, x1 - 3 * k, y0 + h - 4 * k, ACC),
      '{\\an4\\pos(' + n(8 * k + pad + ox) + ',' + n(y0 + h / 2 + oy) + ')\\fs' + n(fs * 1.15) + '\\bord0\\shad0\\1c' + W + '}' + MON_TX.pickTip,
      '{\\an5\\pos(' + n((bx0 + x1) / 2 + ox) + ',' + n(y0 + h / 2 + oy) + ')\\fs' + n(13 * k * 1.15) + '\\b1\\bord0\\shad0\\1c&HFFFFFF&}' + lab];
    M.pkBtn = [bx0, y0, x1, y0 + h]; M.pkOn = true; l4Osd(PK_ID, out.join('\n'), gg.rx, gg.ry);
  }
  function cardBox(s) {   /* 卡片變形框（畫布 px）：卡片範圍繞畫布中心轉 rot（＝kgrot.glsl：旋轉在構圖之後） */
    const sg = stGeo(s, s.crop, M.vp); if (!sg || !sg.cv) return null; const c = sg.cv, rot = M.gzLive && M.gzLive.kind === 'clip' && M.gzLive.id === s.id && M.gzLive.rot != null ? M.gzLive.rot : (+s.rot || 0), a = rot * Math.PI / 180;
    const ox = (c[0] + c[2]) / 2 - (BW / 2), oy = (c[1] + c[3]) / 2 - (BH / 2);
    return { cx: (BW / 2) + ox * Math.cos(a) - oy * Math.sin(a), cy: (BH / 2) + ox * Math.sin(a) + oy * Math.cos(a), w: c[2] - c[0], h: c[3] - c[1], rot, px: (BW / 2), py: (BH / 2), card: true, pick: pkTarget(s), noRot: true };
  }
  function cmpTile(o) {   /* 右欄構圖頁開／關：開＝選到的片段出變形框（這段不在播放頭＝暫停中跳過去）；關＝收框、選範圍照目前的值寫入 */
    const on = !!(o && o.kind === 'story' && o.open === 'crop'); M.cmpOpen = on;
    if (!on) { if (M.pk) pkEnd(true); if (M.gz && M.gz.kind === 'clip' && M.gzAuto) { M.gzAuto = false; gzSelect(null); } return; }
    const s = selClip(); if (!s) return; if (M.pk && M.pk.sid !== s.id) pkEnd(true);
    if (M.paused && M.cur !== s.id) liveFor(s.id);
    if (!(M.gz && M.gz.kind === 'clip' && M.gz.id === s.id)) { M.gzAuto = true; M.gzSelf = true; M.gz = { kind: 'clip', id: s.id }; M.gzSelf = false; M.gzKey = ''; setTimeout(gzDraw, 0); }
  }
  function simPad() {
    if (!E.simSvg) return; const on = M.sim !== 'off' && !LAND && !E.stage.classList.contains('off');
    E.simSvg.hidden = !on; if (!on) return;
    const small = (E.frame.clientWidth || 0) < 160; const k = M.sim + (small ? 's' : 'b'); if (E.simSvg.dataset.k !== k) { E.simSvg.dataset.k = k; E.simSvg.innerHTML = simSvg(M.sim, small); }
  }
  function setSim(v) {
    M.sim = SIM_ORDER.includes(v) ? v : 'off'; try { localStorage.setItem(SIM_LS, M.sim); } catch (e) {}
    if (M.sim !== 'off') { M.simPlat = M.sim; try { localStorage.setItem(SIM_PLAT_LS, M.sim); } catch (e) {} }   /* 記住上次的平台：左鍵開時用它 */
    simBtnSync();
    simUpdate(); simPad();
  }
  function simPlat() { if (!M.simPlat) { try { M.simPlat = localStorage.getItem(SIM_PLAT_LS); } catch (e) {} if (M.simPlat !== 'ig' && M.simPlat !== 'dy') M.simPlat = M.sim !== 'off' && M.sim ? M.sim : 'ig'; } return M.simPlat; }
  /* tr98（作者）：介面預覽鈕改 icon——簡化重繪的示意（不用官方 logo）：外層＝小視窗框（圓角框＋標題列細線，表示「切成這個版面來看」），裡面 IG＝圓角方框＋圓形鏡頭＋右上小點、TikTok＝單一音符線稿；currentColor 單色、圓端點圓接角。作者選定方案 C（直角小圓角窗＋標題列粗線） */
  const SIM_WIN = '<rect x="2.5" y="2.5" width="19" height="19" rx="2.2"/><path d="M2.5 8h19"/>';
  const SIM_ICON = { off: SIM_WIN, ig: SIM_WIN + '<rect x="7.5" y="10.4" width="9" height="9" rx="2.8"/><circle cx="12" cy="14.9" r="2.1"/><path d="M14.7 12.3h.01"/>', dy: SIM_WIN + '<path d="M13.6 17V10.6"/><circle cx="10.8" cy="17" r="2.8"/><path d="M13.6 10.6c.5 1.9 2 3 4.2 3.2"/>' };
  const simIcon = k => '<svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">' + SIM_ICON[k] + '</svg>';
  function simBtnSync() { const b = E && E.sim; if (!b) return; const on = M.sim !== 'off'; const pk = M.sim; if (b.dataset.plat !== pk) { b.dataset.plat = pk; b.innerHTML = simIcon(pk); } if (on) b.dataset.name = SIM_TX.btn[pk] || ''; else delete b.dataset.name;   /* U12：開著時 icon 角落顯示平台小字（IG／抖音），連點不會搞不清楚落在哪一態 */ b.setAttribute('aria-pressed', String(on)); b.classList.toggle('on', on); const tp = SIM_TX.tipS[pk] || SIM_TX.tip; b.title = tp; b.setAttribute('aria-label', tp); }
  function toggleSim() { if (LAND) return; setSim(M.sim === 'off' ? simPlat() : 'off'); }
  function cycleSim() { if (LAND) return; setSim(SIM_ORDER[(SIM_ORDER.indexOf(M.sim) + 1) % SIM_ORDER.length]); if (M.store.toast) M.store.toast(LC.t('reel.mon.c.cycleSim.01', { v: (SIM_NAMES[M.sim]) + '' })); }

  /* ---------- 掛載 ---------- */
  function build(el) {
    const st = document.createElement('style'); st.textContent = CSS; document.head.append(st);
    const root = h('div', 'rm'); const top = h('div', 'rm-top'); const monwrap = h('div', 'rm-monwrap');
    const lbl = h('div', 'rm-lbl'); const box = h('div', 'rm-box'); const msg = h('div', 'rm-msg'); const ovc = h('canvas', 'rm-ovgl'); ovc.setAttribute('data-layer', 'monitor'); ovc.setAttribute('aria-hidden', 'true'); ovc.hidden = true; const l4c = h('canvas', 'rm-l4'); l4c.setAttribute('data-layer', 'monitor'); l4c.setAttribute('aria-hidden', 'true'); l4c.hidden = true; box.append(ovc, l4c, msg); const xfn = h('span', 'rm-xfn'); xfn.setAttribute('data-layer', 'monitor-overlay'); xfn.setAttribute('role', 'note'); xfn.tabIndex = 0; xfn.hidden = true; { const PR = window.TLSHARED && window.TLSHARED.PROP, sv = PR ? PR.svg : (d => d), a = LC.t('reel.mon.xf.simple'), b = LC.t('reel.mon.xf.simpleTip'); xfn.setAttribute('aria-label', a + LC.t('reel.x.mon.004') + b); xfn.innerHTML = sv(XF_ICON) + (PR ? sv(PR.ICON.help) : '?') + '<span class="qm-t" role="tooltip"><b></b><span></span></span>'; xfn.querySelector('.qm-t b').textContent = a; xfn.querySelector('.qm-t span').textContent = b; } box.append(xfn);   /* xfmac：溶接在中點硬切時的標示（icon＋小問號；滑過／focus 出說明） */ const padHint = h('div', 'rm-padhint', LC.t('reel.mon.s.build.01')); padHint.hidden = true; monwrap.append(lbl, box, padHint);
    const pad = h('div', 'rm-pad');
    const hd = h('div', 'rm-hd'); hd.append(h('b', '', LC.t('reel.mon.s.commit.01'))); const tag = h('span', 'rm-tag'); hd.append(tag);
    /* 2026-11-15 作者：構圖面板可以往旁邊收成一條（再按展開；記在這台電腦） */
    const bFold = h('button', 'rm-fold'); bFold.type = 'button'; const foldUI = () => { bFold.innerHTML = window.ReelIcon(M.padFold ? 'right' : 'left'); bFold.title = M.padFold ? LC.t('reel.mon.s.foldUI.01') : LC.t('reel.mon.s.foldUI.02'); bFold.setAttribute('aria-label', bFold.title); bFold.setAttribute('aria-expanded', M.padFold ? 'false' : 'true'); };
    M.padFold = false;   /* 收合改由右欄卡片標題負責（舊的 reel.padFold 不再讀） */ foldUI(); bFold.onclick = () => { M.padFold = !M.padFold; try { localStorage.setItem('reel.padFold', M.padFold ? '1' : '0'); } catch (e) {} foldUI(); layout(); }; hd.append(bFold);
    const stage = h('div', 'rm-stage off'); stage.setAttribute('data-offmsg', LC.t('reel.x.mon.001')); const img = h('img'); img.alt = ''; img.draggable = false; const face = h('div', 'rm-face'); face.hidden = true; const frame = h('div', 'rm-frame'); const simSvgEl = h('div', 'rm-simsvg'); simSvgEl.hidden = true; frame.append(simSvgEl); stage.append(img, face, frame);
    const zr = h('label', 'rm-zoom'); zr.append(h('span', '', LC.t('reel.mon.s.build.02'))); const zoom = h('input'); zoom.type = 'range'; zoom.min = ZMIN; zoom.max = ZMAX; zoom.step = 0.01; zoom.value = 1; zoom.title = LC.t('reel.mon.s.build.03'); const zv = h('span', 'rm-zv', '1.00×'); zr.append(zoom, zv);
    const acts = h('div', 'rm-acts'); const bCenter = h('button', 'btn sm ic'); bCenter.innerHTML = window.ReelIcon('center'); bCenter.title = LC.t('reel.mon.s.build.04'); bCenter.setAttribute('aria-label', MON_TX.center); const bFace = h('button', 'btn sm ic'); bFace.innerHTML = window.ReelIcon('face'); bFace.setAttribute('aria-label', MON_TX.face);   /* icon88：只留 icon */ acts.append(bCenter, bFace);
    const num = h('div', 'rm-num'); const note = h('div', 'rm-note');
    pad.append(stage, zr, acts, num, note);   /* kacha-43：構圖墊搬到右欄「構圖」卡片（inspector.js 用 ReelMonitor.padEl() 放進去；卡片自己有標題與收合） */
    top.append(monwrap);
    const tr = h('div', 'rm-tr');
    const bPrev = h('button', 'btn ic', window.ReelIcon ? null : '⏮'); if (window.ReelIcon) bPrev.innerHTML = window.ReelIcon('home'); bPrev.title = LC.t('reel.mon.s.build.05'); bPrev.setAttribute('aria-label', LC.t('reel.mon.s.build.05'));
    const bPlay = h('button', 'btn ic rm-play', window.ReelIcon ? null : '▶'); if (window.ReelIcon) bPlay.innerHTML = window.ReelIcon('play'); bPlay.title = LC.t('reel.mon.s.build.06'); bPlay.setAttribute('aria-label', LC.t('reel.mon.s.onProp.01'));
    const bNext = h('button', 'btn ic', window.ReelIcon ? null : '⏭'); if (window.ReelIcon) bNext.innerHTML = window.ReelIcon('end'); bNext.title = LC.t('reel.mon.s.build.07'); bNext.setAttribute('aria-label', LC.t('reel.mon.s.build.07'));
    const tc = h('span', 'rm-tc', '00:00:00:00'); const tcs = h('small'); tc.append(tcs);
    /* 2026-11-15 作者：拿掉「片段／成片」切換，只留一個畫面（成片）；調構圖／字幕時自動換即時畫面，停手自動更新成片 */
    const bLoop = h('button', 'btn sm rm-loop'); bLoop.type = 'button'; bLoop.id = 'rmLoop'; bLoop.title = MON_TX.loopTip; bLoop.setAttribute('aria-label', MON_TX.loop); bLoop.dataset.ml = MON_TX.loop; bLoop.setAttribute('aria-pressed', 'false'); bLoop.innerHTML = LOOP1_SVG;   /* ui88：只留 icon（單曲循環），字進 tooltip／aria-label／⋯ 選單列名 */
    const bRender = h('button', 'btn sm ic warn'); bRender.innerHTML = window.ReelIcon('refresh'); bRender.setAttribute('aria-label', MON_TX.render); bRender.hidden = true; bRender.title = LC.t('reel.mon.s.build.08');
    /* blank：介面預覽＝一顆按鈕（左鍵開關、右鍵平台選單）；#rmSim 是外框（fitBar 搬它），收進 ⋯ 時多一顆「選平台」開同一個選單 */
    const simSel = h('span', 'rm-simw'); simSel.id = 'rmSim'; simSel.dataset.ml = SIM_TX.ml;
    const bSim = h('button', 'btn sm rm-sim'); bSim.type = 'button'; bSim.title = SIM_TX.tip; bSim.setAttribute('aria-label', SIM_TX.ml); bSim.setAttribute('aria-haspopup', 'menu');
    const bSimPlat = h('button', 'btn sm ic rm-simplat'); bSimPlat.innerHTML = window.ReelIcon('chev'); bSimPlat.title = SIM_TX.more; bSimPlat.setAttribute('aria-label', SIM_TX.more); bSimPlat.type = 'button'; bSimPlat.setAttribute('aria-haspopup', 'menu'); simSel.append(bSim);   /* mon111：⌄ 拿掉，單點循環；選平台只剩右鍵 */
    const simMenu = h('div', 'ctx rm-simmenu'); simMenu.id = 'rmSimMenu'; simMenu.setAttribute('role', 'menu'); simMenu.setAttribute('aria-label', SIM_TX.head); simMenu.hidden = true;
    /* 0.5.85（decisions 2026-11-18）：取消「畫面框」開關（畫面框功能隱藏中）；W11a #12 收進 ⋯ 的速度、音量、字幕、循環、介面預覽、快捷鍵全部攤回播控列，寬度塞不下才把放不下的收進 ⋯（fitBar） */
    const stx = h('span', 'rm-st');
    const vol = h('span', 'rm-vol'); vol.id = 'rmVol'; vol.dataset.ml = MON_TX.volMl; const bMute = h('button', 'btn sm'); bMute.innerHTML = VOL_ON; bMute.setAttribute('aria-label', LC.t('reel.mon.s.build.09')); bMute.title = LC.t('reel.mon.s.build.09'); bMute.setAttribute('aria-pressed', 'false'); const vr = h('input'); vr.type = 'range'; vr.min = 0; vr.max = 130; vr.value = 100; vr.setAttribute('aria-label', MON_TX.volMl); vol.append(bMute);
    const bSpd = h('button', 'btn spd', '1×'); bSpd.type = 'button'; bSpd.id = 'spd'; bSpd.title = LC.t('reel.mon.s.build.10'); bSpd.dataset.ml = MON_TX.spdMl;   /* 2026-11-07：跟訪談 #spd 同一個元件（tlshared.js speedMenu） */
    const spdMenu = h('div', 'ctx'); spdMenu.id = 'spdMenu'; spdMenu.setAttribute('aria-label', LC.t('reel.mon.s.build.11')); spdMenu.hidden = true;
    const bMore = h('button', 'btn sm rm-more', '⋯'); bMore.type = 'button'; bMore.title = TX.moreTip; bMore.setAttribute('aria-label', LC.t('reel.mon.s.build.12')); bMore.setAttribute('aria-haspopup', 'true'); bMore.hidden = true;
    /* #26：兩群——時間控制（上一段／播放／下一段／時間碼）＋功能（速度、字幕、音量、循環、介面預覽、快捷鍵、狀態字、⋯）。標準版面同一列；直式剪輯（body.vlay）兩排：上＝時間、下＝功能 */
    /* fx86（作者：直式第一列太空）：直式兩列＝第一列「播放」（速度｜上一段 播放 下一段 時間碼｜音量）、第二列「檢視」（字幕、循環、介面預覽、快捷鍵、狀態字、⋯）；
       trC＝上一段／播放／下一段／時間碼那組（永遠在第一列中間）；速度、音量由 fitBar 依版面擺（直式＝第一列兩端、標準＝功能群） */
    const trA = h('div', 'rm-tra'), trC = h('div', 'rm-trc'), fn = h('div', 'rm-trb'); fn.id = 'rmFn'; const vL1 = h('div', 'rm-vl'), vL2 = h('div', 'rm-vl'), vR2 = h('div', 'rm-vr');
    trC.append(bPrev, bPlay, bNext); trA.append(tc); fn.append(bSpd, bLoop, vol, simSel, stx, bMore); tr.append(trA, trC, fn);   /* tr98：時間碼離開中間組（中間組＝只有上一段／播放／下一段，播放鈕才在正中）；fitBar 依版面把 trC／時間碼擺到對的位置 */
    const menu = h('div', 'rm-menu'); menu.hidden = true; menu.setAttribute('role', 'menu');
    const mBtns = h('div', 'rm-mbtns'); mBtns.id = 'rmMenuBtns';   /* 放不下的項目搬進這裡（同一個元素，不另做一份）；shell.js 的「顯示字幕」「快捷鍵」先放進這裡，fitBar 再排回播控列 */
    const mSt = h('div', 'rm-mst');
    menu.id = 'rmMenu'; menu.append(mBtns, mSt);
    /* W6（#36）：素材預覽模式——監視器下方顯示這支素材自己的時間軸（可拖曳），Esc／點主時間軸／按「回整支影片」退出；不改故事 */
    const src = h('div', 'rm-src'); src.hidden = true; const srcTag = h('span', 'rm-srctag', LC.t('reel.mon.s.build.13')); const srcBar = h('div', 'rm-srcbar'); srcBar.setAttribute('role', 'slider'); srcBar.setAttribute('aria-label', LC.t('reel.mon.s.build.14')); srcBar.tabIndex = -1; srcBar.append(h('i'), h('b'));
    const srcTc = h('span', 'rm-srctc'); const bSrcX = h('button', 'btn sm ic'); bSrcX.innerHTML = window.ReelIcon('x'); bSrcX.setAttribute('aria-label', MON_TX.srcX); bSrcX.type = 'button'; bSrcX.title = LC.t('reel.x.mon.005', { label: MON_TX.srcX }); src.append(srcTag, srcBar, srcTc, bSrcX);
    root.append(top, src, tr); el.append(root); document.body.append(menu, spdMenu, simMenu);
    /* 塞不下才收：照顯示順序全部排回播控列，量功能列；超出就顯示 ⋯，照 FIT_DROP 順序（最少用的先）搬進選單直到放得下 */
    const FIT_ORDER = ['spd', 'rmLoop', 'capShow', 'rmVol', 'rmSim', 'monHdrBtn', 'tlBigBtn', 'monPopBtn', 'keysHint'], FIT_DROP = ['keysHint', 'monHdrBtn', 'tlBigBtn', 'monPopBtn', 'rmSim', 'rmLoop', 'capShow', 'rmVol', 'spd'];
    const V_ROW1 = ['spd', 'rmVol'], V_DROP = ['keysHint', 'monHdrBtn', 'monPopBtn', 'rmSim', 'rmLoop', 'capShow', 'spd', 'rmVol'];   /* fx86 直式：第二列先收、再收第一列的速度、音量 */
    let fitBusy = false;
    const fitBar = () => { if (fitBusy || !fn.isConnected) return; fitBusy = true;
      try { const V = document.body.classList.contains('vlay'), g = id => document.getElementById(id);
        if (V) { if (trC.parentNode !== trA) trA.append(trC); if (vL1.parentNode !== trA) trA.insertBefore(vL1, trC); if (vL2.parentNode !== fn) fn.append(vL2); if (vR2.parentNode !== fn) fn.append(vR2); if (tc.parentNode !== fn) fn.insertBefore(tc, vR2); if (bMore.parentNode !== vR2) vR2.append(bMore); if (stx.parentNode !== vL2) vL2.append(stx); }
        else { if (trC.parentNode !== tr) tr.insertBefore(trC, fn); if (tc.parentNode !== trA) trA.insertBefore(tc, trA.firstChild); if (stx.parentNode !== fn) fn.append(stx); if (bMore.parentNode !== fn) fn.append(bMore); }   /* tr98：標準＝三欄（trA 左群｜trC｜fn 右群），時間碼在左群最外側；mon110 直式＝第 1 列 vL1（速度、循環）｜trC｜音量，第 2 列 vL2（快捷鍵、狀態字）｜時間碼｜vR2（字幕、介面預覽、⋯），全部對齊監視器中線 */
        for (const id of FIT_ORDER) { const it = g(id); if (!it) continue; if (V && (id === 'spd' || id === 'rmLoop')) vL1.append(it); else if (V && id === 'rmVol') trA.append(it); else if (V && id === 'keysHint') vL2.insertBefore(it, stx); else if (V && (id === 'capShow' || id === 'rmSim' || id === 'monHdrBtn' || id === 'tlBigBtn' || id === 'monPopBtn')) vR2.insertBefore(it, bMore); else if (!V && (id === 'spd' || id === 'rmLoop')) trA.append(it); else fn.insertBefore(it, stx); }   /* 標準：速度、循環在左群（緊貼上一段），字幕、音量、介面預覽、快捷鍵在右群（緊貼下一段）；左右各 2～3 顆對稱 */
        if (!V) for (const w of [vL1, vL2, vR2]) w.remove();   /* 標準版面：重排完（按鈕都搬出來了）才拆包裝，getElementById 找不到已脫離 DOM 的子孫 */
        { const b = E.box.getBoundingClientRect(), r = tr.getBoundingClientRect(); const d = b.width > 8 && r.width > 0 ? (b.left + b.width / 2) - (r.left + r.width / 2) : 0; tr.style.setProperty('--cx-pl', Math.max(0, Math.min(160, 2 * d)).toFixed(2) + 'px'); tr.style.setProperty('--cx-pr', Math.max(0, Math.min(160, -2 * d)).toFixed(2) + 'px'); }   /* tr98：播放鈕對齊「監視器畫面」中線（不是播控列中線）：內容區中線 − 畫面中線的差，用一側內距補掉 */   /* 直式：循環鈕留第 2 列（第 1 列是 速度｜播放組｜音量 三欄 grid，塞進去會另起一行；ui88 起的回歸） */
        bMore.hidden = true; const setSide = () => { const w = e => e && e.parentNode ? e.getBoundingClientRect().width : 0; trA.style.removeProperty('--rm-side'); fn.style.removeProperty('--rm-side2'); if (V) { trA.style.setProperty('--rm-side', Math.max(w(vL1), w(g('rmVol'))) + 'px'); fn.style.setProperty('--rm-side2', Math.max(w(vL2), w(vR2)) + 'px'); } else { trA.style.removeProperty('--rm-side'); fn.style.removeProperty('--rm-side2'); } }; setSide();   /* tr98：兩側欄寬永遠相等＝播放組正中（取兩側現有項目的最大寬） */   /* 直式：速度格欄寬跟音量一樣寬＝播放組正中間（round88：速度鈕是正圓，不能拿 min-width 撐，改用欄寬變數 --rm-side） */
        const overB = () => fn.scrollWidth > fn.clientWidth + 1, overA = () => trA.scrollWidth > trA.clientWidth + 1, over = () => overA() || overB();
        if (fn.clientWidth > 0 && over()) { bMore.hidden = false;
          for (const id of (V ? V_DROP : FIT_DROP)) { if (!over()) break; const it = g(id); if (!it || !(fn.contains(it) || trA.contains(it))) continue; if (trA.contains(it) ? !overA() : !overB()) continue;   /* 直式：哪一列超出才收那一列的 */
            const nx = FIT_ORDER.slice(FIT_ORDER.indexOf(id) + 1).map(x => g(x)).find(x => x && x.parentNode === mBtns); mBtns.insertBefore(it, nx || null); setSide(); } }
        setSide();
        tr.dataset.fold = String(mBtns.children.length); if (!mBtns.children.length && !menu.hidden) closeMenu();
      } finally { fitBusy = false; } };
    let fitBus = 0; const fitSoon = () => { if (!fitBus) fitBus = requestAnimationFrame(() => { fitBus = 0; fitBar(); }); };
    new MutationObserver(() => { if (!fitBusy) fitSoon(); }).observe(mBtns, { childList: true });
    new ResizeObserver(fitSoon).observe(tr); new ResizeObserver(fitSoon).observe(box);
    new MutationObserver(fitSoon).observe(document.body, { attributes: true, attributeFilter: ['class'] });   /* 直式版面切換（body.vlay）＝重排 */
    /* 彈出層位置（#26）：標準版面下面是時間軸＝往下開；直式版面播控列在視窗底＝往上長、放在監視器欄旁邊（mpv 永遠在網頁之上，不疊到監視器矩形）；
       兩邊都放不下才開在播控列上方，那時先把監視器藏起來（同快捷鍵總覽），關掉還原。一律夾在視窗內 */
    const popPlace = (m, a) => { const ar = a.getBoundingClientRect(), trr = tr.getBoundingClientRect(), col = M.el.getBoundingClientRect(), w = m.offsetWidth, hh = m.offsetHeight, W = innerWidth, H = innerHeight;
      let x, y, cover = false;
      if (trr.bottom + 4 + hh <= H - 4) { y = trr.bottom + 4; x = ar.right - w; }
      else if (col.right + 4 + w <= W - 4) { x = col.right + 4; y = trr.bottom - hh; }
      else if (col.left - 4 - w >= 4) { x = col.left - 4 - w; y = trr.bottom - hh; }
      else { x = ar.right - w; y = trr.top - hh - 4; cover = true; }
      m.style.left = Math.round(Math.max(4, Math.min(W - w - 4, x))) + 'px'; m.style.top = Math.round(Math.max(4, Math.min(H - hh - 4, y))) + 'px';
      m.dataset.place = cover ? 'up' : y >= trr.bottom ? 'down' : 'side'; popCover(m, cover); };
    const covers = new Set();
    const popCover = (m, on) => { if (on && window.TLSHARED && TLSHARED.monEmbed && TLSHARED.monEmbed()) on = false;   /* A0b：嵌入模式彈窗直接畫在畫面上（浮層挖洞），不藏 mpv */ const was = covers.size > 0; if (on) covers.add(m); else covers.delete(m); if (was !== covers.size > 0) { M.popCover = covers.size > 0; M.rectKey = ''; reportRect(); } };
    new MutationObserver(() => { if (!spdMenu.hidden) popPlace(spdMenu, bSpd); else popCover(spdMenu, false); }).observe(spdMenu, { attributes: true, attributeFilter: ['hidden'] });
    /* 通則（fix872 Q14）：App 內任何彈窗／確認窗（#rPop：產生語音字幕？／提醒清單／自動…；voPop；素材庫 rb-pop；role=dialog）一打開，只要矩形跟監視器重疊，監視器（mpv 原生視窗永遠在網頁之上）就先藏起來，關掉還原。
       統一在這裡看 hidden 屬性，各處彈窗不必各自處理；加新彈窗只要用 hidden 開關＋以下 selector 之一 */
    { const POP_SEL = '#rPop, .vo-pop, .rb-pop, [role="dialog"], [role="alertdialog"]';
      const overMon = el => { const mr = M.el.getBoundingClientRect(), r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 && !(r.right <= mr.left || r.left >= mr.right || r.bottom <= mr.top || r.top >= mr.bottom); };
      const prune = () => { for (const c of [...covers]) if (!c.isConnected) popCover(c, false); };   /* 彈窗連同 DOM 被移除（innerHTML 重畫）＝不會再收到 hidden 變化，這裡補清，免得監視器一直藏著 */
      const sync = el => { if (el === menu || el === spdMenu || el === simMenu) return; popCover(el, !el.hidden && el.isConnected && overMon(el)); };
      new MutationObserver(list => { for (const m of list) { const el = m.target; if (el.nodeType === 1 && el.matches && el.matches(POP_SEL)) sync(el); } prune(); }).observe(document.body, { attributes: true, attributeFilter: ['hidden'], subtree: true });
      window.addEventListener('resize', () => { prune(); document.querySelectorAll(POP_SEL).forEach(el => { if (el.hidden || covers.has(el)) sync(el); }); }); }
    /* 介面預覽平台選單（右鍵／⋯ 裡「選平台」）：同 ⋯ 的 popPlace（在視窗內；放不下才開在播控列上方並暫藏 mpv）；fitBar 重排不關它（不跟著元素走） */
    const closeSimMenu = () => { if (simMenu.hidden) return; simMenu.hidden = true; popCover(simMenu, false); };
    const openSimMenu = anchor => { const cur = M.sim === 'off' ? '' : M.sim;
      window.TLSHARED.menuItems(simMenu, [{ head: SIM_TX.head }].concat(['ig', 'dy'].map(k => ({ label: SIM_TX.plat[k], act: 'sim-' + k, checked: cur === k, run: () => setSim(k) })), ['sep', { label: SIM_TX.off, act: 'sim-off', disabled: !cur, run: () => setSim('off') }]), () => { closeSimMenu(); closeMenu(); });
      simMenu.hidden = false; popPlace(simMenu, anchor.isConnected && anchor.offsetWidth ? anchor : bMore); const f = simMenu.querySelector('button:not(:disabled)'); if (f) f.focus({ preventScroll: true }); };
    bSim.onclick = ev => { ev.stopPropagation(); closeSimMenu(); setSim(SIM_ORDER[(SIM_ORDER.indexOf(M.sim) + 1) % SIM_ORDER.length]); bSim.blur(); };   /* mon111：關→IG→抖音→關 */
    bSim.addEventListener('contextmenu', ev => { ev.preventDefault(); ev.stopPropagation(); openSimMenu(bSim); });
    bSimPlat.onclick = ev => { ev.stopPropagation(); if (!simMenu.hidden) return closeSimMenu(); openSimMenu(bSimPlat); };
    document.addEventListener('pointerdown', ev => { if (!simMenu.hidden && !simMenu.contains(ev.target) && ev.target !== bSimPlat) closeSimMenu(); }, true);
    document.addEventListener('keydown', ev => { if (ev.key === 'Escape' && !simMenu.hidden) { ev.stopPropagation(); closeSimMenu(); } }, true);
    window.addEventListener('resize', closeSimMenu);   /* speedMenu 自己先定位，這裡再依版面改放 */
    const syncMenu = () => { mSt.textContent = stx.textContent; mSt.hidden = !stx.textContent; };
    const closeMenu = () => { menu.hidden = true; bMore.setAttribute('aria-expanded', 'false'); popCover(menu, false); };
    bMore.onclick = ev => { ev.stopPropagation(); if (!menu.hidden) return closeMenu(); syncMenu(); menu.hidden = false; bMore.setAttribute('aria-expanded', 'true'); popPlace(menu, bMore); };
    document.addEventListener('pointerdown', ev => { if (!menu.hidden && !menu.contains(ev.target) && ev.target !== bMore && !spdMenu.contains(ev.target) && !simMenu.contains(ev.target) && !(ev.target.closest && ev.target.closest('#keysPop'))) closeMenu(); }, true);
    document.addEventListener('keydown', ev => { if (ev.key === 'Escape' && !menu.hidden) closeMenu(); }, true);
    window.addEventListener('resize', closeMenu);
    E = { ovc, l4c, xfn, tra: trA, trc: trC, src, srcBar, srcTc, bSrcX, menu, bMore, padHint, root, top, monwrap, lbl, box, msg, pad, tag, stage, img, face, frame, zoom, zv, bCenter, bFace, num, note, tr, fn, bPrev, bPlay, bNext, tc, tcs, bLoop, bRender, st: stx, bMute, vol: vr, sim: bSim, simWrap: simSel, simMenu, openSimMenu, simSvg: simSvgEl, fitBar };
    bPrev.onclick = () => step(-1); bNext.onclick = () => step(1); bPlay.onclick = togglePlay;
    bLoop.onclick = toggleLoop; stx.onclick = () => { if (M.hung === true) { try { APP.call('mon_hung_restart'); } catch (e) {} return; } if (stx.classList.contains('retry')) bRender.onclick(); }; bRender.onclick = () => { if (M.mode === 'story') loadStory(true); else setMode('story'); };   /* 預覽失敗先看原始片段時：回成片重做 */
    vr.oninput = () => setVol(vr.value);
    M.spd = window.TLSHARED && window.TLSHARED.speedMenu ? window.TLSHARED.speedMenu({ btn: bSpd, menu: spdMenu, get: () => M.speedNow || 1, set: v => setSpeed(v), down: true }) : null;
    if (M.spd) { const sp0 = M.spd.sync, CY = [1, 1.5, 2, 0.5], nx = v => { const i = CY.indexOf(v); return CY[i < 0 ? 0 : (i + 1) % CY.length]; };   /* mon111：單點循環 1→1.5→2→0.5→1（4、8 用 L 或右鍵）；右鍵＝原本完整選單 */
      M.spd.sync = () => { sp0(); const v = M.speedNow || 1, n = nx(v); bSpd.dataset.long = String(v).length > 1 ? '1' : ''; if (!bSpd.dataset.long) delete bSpd.dataset.long; bSpd.title = MON_TX.spdTip.replace('{v}', v).replace('{n}', n); bSpd.setAttribute('aria-label', MON_TX.spdAria.replace('{v}', v).replace('{n}', n)); };
      bSpd.removeAttribute('aria-expanded'); bSpd.onclick = ev => { ev.stopPropagation(); M.spd.hide(); setSpeed(nx(M.speedNow || 1)); };
      bSpd.addEventListener('contextmenu', ev => { ev.preventDefault(); ev.stopPropagation(); M.spd.show(); }); M.spd.sync(); }   /* 開速度選單不先關 ⋯（速度鈕可能在 ⋯ 裡）；位置由上面 popPlace 依版面再放 */
    bindPad();
    /* mpv 視窗不吃滑鼠：事件落在 .rm-box。按在字幕上＝拖曳字幕（2026-11-08）；否則左右拖＝逐幀拖播放頭（2026-11-10，狀態機＝tlshared.js monScrub，同訪談）。
       構圖框（.rm-stage 構圖墊）是另一個元素、自己的拖曳，跟這裡不會重疊，不需要判模式。片段＝在入出點內逐幀；成片＝整條成片；拖動開始先暫停（EDL 連播也一樣），放開停在暫停，4px 內放開＝單擊不動作 */
    let sc0 = 0, scQ = null, scBusy = false;
    const scSeek = async t => { scQ = t; if (scBusy) return; scBusy = true; try { while (scQ != null) { const q = scQ; scQ = null; await seekTo(q, 'kf'); } } catch (e) {} finally { scBusy = false; } };
    window.TLSHARED.monScrub(box, { fps: () => fps(),
      accept: ev => { if (!M.file) return false; capNote(ev); return !gzDown(ev) && !cardTryDrag(ev) && !capTryDrag(ev); },   /* kacha-54：有變形框＝框內拖變形（框外按下收框）；其餘照舊：按住字卡／字幕拖、其他地方左右拖＝逐幀 */
      onStart: () => { sc0 = M.pos; if (!M.paused) mpv('set_property', 'pause', true); scrubAud(true); },
      step: (f, fp) => { const [a, b] = clipBounds(); scSeek(clamp(sc0 + f / (fp || 30), a, b)); },
      onEnd: active => { if (active) { const w = skRun || Promise.resolve(); w.then(seekSettle).then(() => scrubAud(false)); } else scrubAud(false); } });
    box.addEventListener('dblclick', gzDbl);   /* kacha-54：雙擊＝出變形框（作者 2026-11-16「點兩下啟動拖移」） */
    E.volPop = window.TLSHARED.volPop(vol, bMute, vr, { get: () => M.vol, set: setVol, onToggle: toggleMute }); volTip();   /* 滾輪調音量：靜音鈕／拉桿，窄版「⋯」面板裡的靜音列與音量列也一樣（2026-11-10，同訪談 volWheel） */
  }

  function mount(el, store) {
    M.store = store; M.el = el; build(el);
    M.mode = store.view && store.view.mode === 'clip' ? 'clip' : 'story';
    const ro = new ResizeObserver(() => layout()); ro.observe(el); ro.observe(E.monwrap); ro.observe(E.pad);
    let raf = 0; const kick = () => { if (!raf) raf = requestAnimationFrame(() => { raf = 0; M.rectKey = ''; reportRect(); }); };
    window.addEventListener('resize', kick); document.addEventListener('visibilitychange', kick);
    /* ig1：彈出／放回、獨立視窗改大小（拖邊、全螢幕、最大化）＝mpv 視窗大小變了 → 所有疊層（介面預覽、字幕、字卡、轉場、變形框）依新大小重送；mpv 視窗晚一步才到新大小，300ms 後再送一次（同 simResize） */
    const outRe = () => { l4Mode(); M.simKey = ''; M.capKey = ''; M.cardKey = ''; M.trKey = ''; M.gzKey = ''; M.ovl = []; M.rectKey = ''; if (!M.store || !M.store.data) return; try { simUpdate(); capUpdate(); gzDraw(); if (M.st) { const c = curClip(); if (c) applyCrop(M.live || M.store.kfCrop(c)); } reportRect(); } catch (e) {} };
    let outT = 0; const outKick = () => { outRe(); clearTimeout(outT); outT = setTimeout(outRe, 300); };
    const outPoll = () => { const TL = window.TLSHARED; if (!(TL && TL.monOutSize && TL.monOutSize() && M.file)) { M.outOsd = null; return; }
      Promise.resolve(mpv('get_property', 'osd-dimensions')).then(od => { const q = M.outOsd; if (od && od.w > 0 && od.h > 0 && !(q && q.w === od.w && q.h === od.h)) { M.outOsd = { w: od.w, h: od.h }; outRe(); } }, () => {}); };
    setInterval(outPoll, 600);
    window.addEventListener('monoutsize', outKick); window.addEventListener('monout', outKick); window.addEventListener('monout', () => xfChk());
    new IntersectionObserver(kick).observe(el);
    if (store.onMpv) store.onMpv(onProp); else if (window.APP && window.APP.on) window.APP.on('mpv:prop', onProp);
    Promise.resolve(store.call('mon_xf_state')).then(r => { if (r && r.ready && !M.xf2) { M.xf2 = true; edlRefresh(); } }, () => {});   /* xf2s2 */
    if (store.act) { const A = { 'play.toggle': togglePlay, 'play.fwd': () => jkl(1), 'play.rev': () => jkl(-1), 'play.stop': () => jkl(0), 'play.speed': v => setSpeed(v), 'frame.prev': u => frame(-1, u), 'frame.next': u => frame(1, u), 'seek.start': () => seekEdge(false), 'seek.end': () => seekEdge(true), 'crop.center': center, 'crop.face': face, 'mon.prev': () => step(-1), 'mon.next': () => step(1), 'mon.mute': toggleMute, 'mon.loop': toggleLoop }; for (const k in A) store.act(k, A[k]); }
    store.on('layout', () => { M.rectKey = ''; layout(); });
    store.on('overlay', on => { if (!on) { M.rectKey = ''; layout(); } });
    store.on('select', ev => { const s = M.store.sel || {}, key = s.kind + ':' + s.id, same = key === M.selKey; M.selKey = key; if (same && s.kind === 'media' && M.mode === 'story' && M.liveEdit !== 'media' && !(ev && ev.user)) return; onSelect(); });   /* B1（b1win）：資料重載（shell.js loadData 尾端 emit('select', store.sel)）會重發同一個素材選取；整支預覽中不可因此跳成素材預覽（按＋後素材庫仍選著那支，背景分析／存檔一回來就跳）。使用者真的點素材走 store.select（選取有變才發），點同一支走 srcPlay 直接呼叫 onSelect，都不受影響 */
    store.on('proxySwap', proxySwap);   /* 背景代理做好就地換（#7） */
    store.on('proxySide', pxSide);   /* proxy2：旁路代理做好／清除＝重建 EDL（代理軌、溶接第二路）；播放中／拖動中先等，停下來再換（loadfile 會頓一下） */
    store.on('story', onStory);
    store.on('time', onTime);
    store.on('view', v => { v = v || store.view; if (v && v.mode && v.mode !== M.mode) setMode(v.mode); });
    store.on('fonts', () => { M.cardKey = ''; M.capKey = ''; M.txCardK = null; cardUpdate(); capUpdate(); });   /* cardb1：字型下載好＝重畫字卡／字幕 */
    store.on('data', () => {
    if (M.liveEdit) { M.liveEdit = false; clearTimeout(liveT); M.mode = 'story'; viewMode('story'); }   /* 重載（AI 回合等）時在即時畫面：回成片正常播放（rules.md 第 17 條） */
    const keep = M.mode === 'story' && edlOk() && inEdl() && M.edl.sig === edlSig();   /* ④：資料重載（存磨皮、AI 回合…）但 EDL 一樣＝留著目前這條（就地套效果、音量），不重開 4K 原檔停格 */
    if (!keep) { M.cur = null; M.file = ''; } layout(); if (M.mode === 'story') { if (keep) onStory(); else loadStory(false, true); } else { const s = selClip(); if (s) loadClip(s); else showEmpty(); } skinSync(); });   /* 磨皮 BETA：重載（換專案／AI 回合）＝依新故事重產 shader（skin.py 有快取，沒變很快） */
    store.on('theme', () => { drawPad(); for (const k in assTokC) delete assTokC[k]; M.gzKey = ''; gzDraw(); pkHint(); });   /* P3：疊圖色取當前主題 token */
    store.on('capview', () => capUpdate());
    store.on('caped', () => { M.capKey = ''; capUpdate(); gzDraw(); });
    store.on('captr', () => { M.capKey = ''; capUpdate(); });   /* B3：字幕譯文對照表更新（翻好、開關切換）→ 監視器字幕重畫 */
    store.on('settings', () => { colSync(); M.rectKey = ''; capUpdate();   /* colorfix 🟡4：Log 還原（media_log）只改 settings 也要重產 LUT shader */ const tk = JSON.stringify(M.store.tracks ? M.store.tracks() : null), trk = tk !== M.trkKey; M.trkKey = tk;
      if (trk) { if (inEdl() && M.edl.rep != null && spkOn(M.edl) !== M.edl.rep) audSync();   /* S2：分軌開／關翻面＝主混音要拿掉／放回（混音圖換一次） */
        if ((inEdl() || M.edlPend) && ksmSync() && inEdl() && M.paused && !saSt) Promise.resolve(mpv('get_property', 'time-pos')).then(t => { if (typeof t === 'number' && M.paused) mpv('seek', t.toFixed(4), 'absolute+exact'); }, () => {}); applyMute(); }   /* 暫停中：聲音裝置緩衝裡還是舊的音量（按播放先漏出一小段）→ 原地精準 seek 清掉（畫面、位置不變） */   /* solob（做法丙）：切 S／M＝換 @ksm 的各組音量（混音圖不動、不 loadfile、位置不動）；不在 EDL（片段、素材預覽）＝mpv mute */
      if (M.mode === 'clip') { if (inEdl()) onStory(); else applyMute(); liveIdle(); } else { updStatus(); staleRefresh(); } });   /* 成片設定（字幕樣式等）改了：同樣停手自動重做（EDL 指紋沒變＝不重載） */
    store.on('music', () => { M.cardKey = ''; cardUpdate(); if (inEdl() && M.edl.sig === edlSig()) audSync(); if (M.mode === 'story') { updStatus(); staleRefresh(); } });   /* ④：只改音量／淡入淡出（聲音軌位置沒變）＝立刻換 lavfi-complex，不等 0.8 秒 */
    store.on('time', t => { M.ovT = { t: typeof t === 'number' ? t : (store.view.t || 0), at: performance.now() }; ovKick(); });   /* N2：疊加合成器跟播放頭（狀態列說明在 ovFrame 尾端 ovSync） */ for (const ev of ['music', 'story', 'data', 'view', 'layout', 'overlay']) store.on(ev, () => ovKick()); store.on('time', () => cardUpdate()); store.on('story', () => { capUpdate(); colSync(); colorUpdate(); skinSync(); }); store.on('settings', () => { colSync(); M.shCo = ''; colorUpdate(); }); store.on('select', () => setTimeout(() => { capUpdate(); colorUpdate(); }, 150)); store.on('select', gzOnSelect);
    store.on('tile', cmpTile);
    document.addEventListener('keydown', ev => {   /* compose：選範圍中 Enter＝完成、Esc＝取消；卡片框出現時 Enter＝選範圍（只在監視器有卡片框時攔，平常 Enter 照 keymap） */
      const t = ev.target; if ((t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) || ev.metaKey || ev.ctrlKey || ev.altKey) return;
      if (M.pk && (ev.key === 'Escape' || ev.key === 'Enter')) { ev.preventDefault(); ev.stopPropagation(); pkEnd(ev.key === 'Enter'); return; }
      if (ev.key === 'Enter' && M.gz && M.gz.kind === 'clip' && !(t && t.tagName === 'BUTTON')) { const g = gzGeom(M.gz); if (g && g.card) { ev.preventDefault(); ev.stopPropagation(); pkEnter(M.gz.id); } }
    }, true);   /* compose：右欄構圖頁打開＝監視器直接出變形框 */
    store.on('story', () => { if (!M.gzDrag) M.fmLive = null; M.gzKey = ''; setTimeout(gzDraw, 0); if (M.pk && !(M.store.story || []).some(x => x.id === M.pk.sid && cardOn(x))) { M.pk = null; pkHint(); cmpEmit(); } });   /* compose：寫進故事＝卡片覆寫值作廢；那段不再是卡片（復原）＝離開選範圍 */ store.on('view', () => { capUpdate(); colorUpdate(); });
    store.act('trim.peek', (sid, src) => {   /* 時間軸拖片段邊緣（2026-11-05 作者）：監視器直接顯示素材那一格（還沒寫進故事）；src＝null 結束。peek 中不回報 time-pos（播放頭由時間軸放在邊緣上） */
      if (src == null) { const was = M.peek; M.peek = false; if (M.mode === 'story' && inEdl()) { if (was) staleRefresh(); return; } const s = curClip(); if (s && M.mode === 'clip' && M.file && !M.loop && !(M.curMedia && M.curMedia.kind === 'image')) mpv('set_property', 'end', s.out_s.toFixed(3)); if (was) liveIdle(); return; }   // 還原出點停止位置（peek 時拿掉了）；即時畫面停手自動回成片
      peekTC(sid, src);   /* kacha-48：拖的期間監視器時間碼＝整支位置＋來源時間（雙擊滑移、拖邊緣都顯示） */
      if (M.mode === 'story') {   /* 成片下拖邊緣 */
        const s = (M.store.story || []).find(x => x.id === sid); if (!s) return;
        const g = inEdl() ? M.edl.segs.find(q => q.id === sid) : null, inR = x => x >= s.in_s - 1e-3 && x <= s.out_s + 1e-3;
        if ((g && src >= g.in_s - 1e-3 && src <= g.in_s + g.len + 1e-3) || (!inEdl() && edlOk() && inR(src))) {   /* P2a：那一格在 EDL 這段裡（往內修剪）＝EDL 裡 seek，不換檔；往外拉（入點前／出點後）EDL 裡沒有 → 下面退回單段 */
          M.peek = true; M.peekSrc = src; if (!M.paused) mpv('set_property', 'pause', true); M.paused = true;
          const go = () => { const G = M.edl && M.edl.segs.find(q => q.id === sid); if (G && inEdl() && M.peek) mpv('seek', (G.a + clamp(M.peekSrc - G.in_s, 0, G.len - 0.001)).toFixed(3), 'absolute+exact'); };
          if (!inEdl()) { if (!M.peekLoad) { M.peekLoad = true; const done = () => { M.peekLoad = false; go(); }; edlSwapLive(s).then(done, done); } return; }
          co('peek', go); return;
        }
        /* 成片下拖邊緣（EDL 沒有那一格）：換成即時畫面（這段素材），載好再 peek */
        M.peek = true; M.peekSrc = src; M.peekLoad = true; if (!M.paused) mpv('set_property', 'pause', true); M.paused = true;
        const p = liveEnter(s, src); if (!p) { M.peekLoad = false; M.peek = false; return; }   /* 直接從邊緣那一格載入（不用等載完再 seek） */
        p.then(() => { M.peekLoad = false; if (M.peek) { mpv('set_property', 'end', 'none'); mpv('seek', Math.max(0, M.peekSrc).toFixed(3), 'absolute+exact'); } else liveIdle(); }, () => { M.peekLoad = false; liveIdle(); });
        return;
      }
      if (M.mode !== 'clip' || (!M.file && !M.peekLoad) || sid !== M.cur) return;
      if (inEdl() || M.peekLoad) {   /* 連續播放（EDL）中拖邊緣：先回單段載入，再照原本 peek */
        M.peek = true; M.peekSrc = src; if (M.peekLoad) return; const s = curClip(); if (!s) return;
        M.peekLoad = true; if (!M.paused) mpv('set_property', 'pause', true); M.paused = true;
        loadClip(s, null).then(() => { M.peekLoad = false; if (M.peek) { mpv('set_property', 'end', 'none'); mpv('seek', Math.max(0, M.peekSrc).toFixed(3), 'absolute+exact'); } }, () => { M.peekLoad = false; });
        return;
      }
      M.peek = true; M.peekSrc = src; if (!M.paused) mpv('set_property', 'pause', true); mpv('set_property', 'end', 'none'); mpv('seek', Math.max(0, src).toFixed(3), 'absolute+exact');   /* W6：記下目前 peek 的來源秒（測試／之後的分支都讀它） */
    });
    /* kacha-49：右欄面板的即時預覽（拖的時候監視器立刻變；放開才寫進故事）。mpv OSD 顯示目前值 */
    /* kacha-54：變形框微移（shell.js 方向鍵先問這個，沒框＝false＝照原本逐幀／接點）、右欄旋轉滑桿即時預覽 */
    store.act('gz.nudge', (dx, dy) => gzNudge(dx, dy));
    store.act('frame.live', (sid, f) => { const s = liveFor(sid); if (!s) return; M.fmLive = Object.assign({ sid }, M.fmLive && M.fmLive.sid === sid ? M.fmLive : {}, f || {});   /* compose：右欄拖卡片寬／上下位置／圓角＝監視器同一格即時 */
      co('crop', () => { if (M.cur === sid && M.file && !M.liveLoad) applyCrop(M.live || M.store.kfCrop(s)); gzDraw(); }); clearTimeout(M.fmLiveT); M.fmLiveT = setTimeout(() => { if (!M.gzDrag) { M.fmLive = null; } }, 700); });
    store.act('cmp.pick', (sid, how) => how === 'done' ? pkEnd(true) : how === 'cancel' ? pkEnd(false) : (M.pk && M.pk.sid === sid ? pkEnd(true) : pkEnter(sid)));   /* 右欄〔選範圍〕／〔完成〕／〔取消〕 */
    store.act('cmp.ratio', r => pkRatio(r));
    store.act('rot.live', (sid, deg) => { const s = liveFor(sid); if (!s) return; M.gzLive = { kind: 'clip', id: sid, rot: deg, crop: Object.assign({ cx: 0.5, cy: 0.5, zoom: 1 }, s.crop || {}) }; co('rot', () => { if (M.cur === sid && M.file && !M.liveLoad) rotUpdate(); gzDraw(); }); clearTimeout(M.rotLiveT); M.rotLiveT = setTimeout(() => { if (M.gzLive && M.gzLive.kind === 'clip' && !M.drag) { M.gzLive = null; } }, 700); });
    store.act('speed.live', (sid, v) => { const s = liveFor(sid); if (!s) return; M.lv.speed = v; co('speed', () => { if (M.cur === sid && M.file && !M.liveLoad) mpv('set_property', 'speed', v * (M.speedNow || 1)); }); co('osdt', () => mpv('show-text', LC.t('reel.mon.c.mount.01', { toFixed: ((+v).toFixed(2)) + '' }), 900)); });
    store.act('fx.bypass', on => { on = !!on; if (!!M.fxBypass === on) return; M.fxBypass = on;   /* aud1 A/B：按住＝聽原始聲音；EDL＝就地換 af／lavfi-complex（混音時會重建一次圖，有一小段空檔，同旁白／音樂改音量），單段＝換 af */
      if (inEdl()) audSync(); else { const s = curClip(); if (M.file && s && !srcOn()) setFx(fxc(s.audio_fx, s.id)); } });
    store.act('eq.live', p => {   /* aud2：EQ 抽屜拖動中（p＝{id, eq, solo}）／放開（null）。只動監視器，不寫檔 */
      if (!p) { if (!M.eqLive) return; M.eqLive = null; if (M.eqAfOn) mpv('af', 'remove', '@keq'); M.eqAfOn = false; M.eqAfSig = ''; M.eqAfB = null; eqRefresh(); ksmSync(); applyMute(); return; }
      const A = window.TLSHARED.AUDFX, eq = (p.eq || []).map(A.eqBand).filter(Boolean), start = !M.eqLive || M.eqLive.id !== p.id;
      if (start) M.eqLive = { id: p.id }; if (start) { if (M.eqAfOn) mpv('af', 'remove', '@keq'); M.eqAfOn = false; M.eqAfSig = ''; M.eqAfB = null; eqRefresh(); ksmSync(); applyMute(); }   /* solob：EQ 單獨聽蓋過 S／M（片段模式的軌道 mute 也先放開） */
      if (!inEdl() && M.cur !== p.id) return;   /* 片段模式放的是別段＝聽不到這一軌，不掛 */
      eqLiveAf(eq, p.solo); });
    store.act('eq.lowlat', on => { on = !!on; if (!!M.lowLat === on) return; M.lowLat = on;   /* aud2：EQ 抽屜開著＝audio-buffer 降到 30 ms（實測拖動到聽見中位 295→125 ms、沒有斷音），關抽屜還原 */
      if (on) Promise.resolve(mpv('get_property', 'audio-buffer')).then(v => { if (!M.lowLat) return; M.abPrev = typeof v === 'number' && v > 0 ? v : 0.2; mpv('set_property', 'audio-buffer', 0.03); mpv('ao-reload'); }, () => {});
      else if (M.abPrev) { mpv('set_property', 'audio-buffer', M.abPrev); mpv('ao-reload'); } });
    store.act('gain.live', (sid, db) => { const s = liveFor(sid); if (!s) return; M.lv.gain = db; co('gain', () => { if (M.cur === sid && M.file && !M.liveLoad) applyGain(); }); co('osdt', () => mpv('show-text', LC.t('reel.mon.c.mount.02', { v: (db > 0 ? '+' : '') + '', db: db + '' }), 900)); });   /* P2a：音量不進即時畫面（預覽檔上乘差值，gainDb） */
    store.act('kb.live', (sid, kb, demo) => { const s = liveFor(sid); if (!s) return; M.lv.kb = { mode: kb.mode, amount: +kb.amount }; if (M.paused) { M.kbDemo = { t0: M.kbDemo && !demo ? M.kbDemo.t0 : performance.now(), until: performance.now() + 3200 }; co('kb', kbUpdate); kbDemoRun(); } else co('kb', kbUpdate); });   /* W2：暫停中也先立刻送一次（只靠 rAF＝新值等到下一格才送，B 多 0～17ms），示範動畫照跑 */
    store.act('crop.live', (sid, c) => { const s = liveFor(sid); if (!s) return; M.live = c; co('crop', () => { if (M.cur === sid && M.file && !M.liveLoad && M.live) applyCrop(M.live); }); padLater(); clearTimeout(M.cropLiveT); M.cropLiveT = setTimeout(() => { if (!M.drag) M.live = null; }, 600); });
    store.act('skin.live', (sid, v) => { const s = liveFor(sid); if (!s) return; M.skLive = Object.assign({ sid }, v || {}); co('skin', skinUpdate); });   /* 磨皮 BETA：拖強度／銳利即時（v＝{amount, sharp} 0～1） */
    store.act('skin.check', sid => skinSync(sid));   /* 磨皮 BETA：右欄選到片段＝分析這段有沒有臉（快取） */
    store.act('color.live', (sid, patch) => { const s = liveFor(sid); if (!s) return; M.lv.color = Object.assign({}, M.lv.color || {}, patch); co('color', () => { if (M.cur === sid && M.file && !M.liveLoad) colorUpdate(); }); });   // 拖調色滑桿時即時預覽（還沒寫進故事）；P2a：補 liveFor——整支影片畫面上也即時（原本在預覽檔上直接 return）
    /* 平台介面模擬：先清掉上一頁留下的 overlay（重新整理），再照記住的設定開；離開頁面時清掉（外框 loadPreviewPage 另有保險） */
    window.TLSHARED.capStylesLoad(store.call || (c => window.APP.call(c))).then(() => window.TLSHARED.fontsLoad(store.call || (c => window.APP.call(c)))).then(() => { M.capKey = ''; M.cardKey = ''; capUpdate(); });   /* 字幕樣式表（core/caption_styles.json，跟訪談共用） */
    M.simKey = ''; simClear(); M.capKey = ''; capClear(); M.coV = null; try { M.sim = SIM_ORDER.includes(localStorage.getItem(SIM_LS)) ? localStorage.getItem(SIM_LS) : 'off'; } catch (e) { M.sim = 'off'; } simBtnSync();
    window.addEventListener('pagehide', () => { l4Osd(PK_ID, ''); l4Osd(GZ_ID, ''); M.simKey = ''; simClear(); M.capKey = ''; capClear(); colorReset(); });
    if (store.act) store.act('mon.sim', cycleSim);
    if (store.act) { store.act('src.play', srcPlay); store.act('mon.srcExit', srcExit); }   /* W6：素材庫雙擊、Esc（shell.js） */
    E.bSrcX.onclick = () => srcExit();
    E.srcBar.addEventListener('pointerdown', ev => { if (ev.button !== 0) return; ev.preventDefault(); try { E.srcBar.setPointerCapture(ev.pointerId); } catch (e) {} M.srcPtr = ev.pointerId; srcSeekAt(ev.clientX, false); });
    E.srcBar.addEventListener('pointermove', ev => { if (M.srcPtr === ev.pointerId) srcSeekAt(ev.clientX, false); });
    const srcUp = ev => { if (M.srcPtr !== ev.pointerId) return; M.srcPtr = null; srcSeekAt(ev.clientX, true); }; E.srcBar.addEventListener('pointerup', srcUp); E.srcBar.addEventListener('pointercancel', srcUp);
    { const tlm = document.getElementById('rTlMount'); if (tlm) tlm.addEventListener('pointerdown', () => { if (srcOn()) srcExit(); }, true); }   /* 點主時間軸任意處＝退出（再照原本處理那一下：選段／移播放頭） */
    /* 平台介面模擬的快捷鍵（keymap.js platform）由 reel/shell.js 的鍵位表呼叫 mon.sim（2026-11-07：不在模組裡寫死鍵） */
    mpv('set_property', 'volume-max', VOL_MAX); window.addEventListener('pagehide', () => { mpv('set_property', 'volume-max', 130); });   /* P2a：離開短片頁還原（訪談頁共用同一個 mpv） */
    { const kcCheck = n => Promise.resolve(mpv('get_property', 'glsl-shaders')).then(L => { if (Array.isArray(L)) { const ok = L.some(p => /kgrot\.glsl$/.test(String(p))); if (ok !== M.kcOk) { M.kcOk = ok; M.coV = null; colorUpdate(); if (M.mode === 'story') staleRefresh(); } if (!ok && !window.__kgNoFxSaid) { window.__kgNoFxSaid = true; let said = false; try { said = !!sessionStorage.getItem('kgNoFx'); sessionStorage.setItem('kgNoFx', '1'); } catch (e) {} if (!said && M.store.toast) M.store.toast(MON_TX.noFx); } } else if (n > 0) setTimeout(() => kcCheck(n - 1), 1500); }, () => { if (n > 0) setTimeout(() => kcCheck(n - 1), 1500); }); kcCheck(5);
      const scCheck = n => Promise.resolve(mpv('get_property', 'video-scale-x')).then(v => { const ok = v != null && typeof v !== 'object' && isFinite(+v); if (ok !== !!M.scOk) { M.scOk = ok; if (M.mode === 'story') staleRefresh(); else { const s = curClip(); if (s && M.file) loadClip(s, M.pos); } } else if (!ok && n > 0) setTimeout(() => scCheck(n - 1), 1500); }, () => { if (n > 0) setTimeout(() => scCheck(n - 1), 1500); }); scCheck(5); }   /* compose：mpv 有沒有 video-scale-x（拉伸路徑）；#34：調色 shader 有沒有載入（main.js 開 mpv 時 append kgrot.glsl）；沒有＝冷暖／底片退回整支重算 */
    layout(); setVol(M.vol); setSim(M.sim);
    if (M.mode === 'story') loadStory(false, true); else { const s = selClip(); if (s) loadClip(s); else showEmpty(); }
    skinSync(); colSync();
    updTC(0, 0);
  }

  /* mon82b：播放器換了一支（Windows mpvhost 意外結束後自動重開，main.js monTex onExit）。新的是空的，這頁卻記著「送過了」：EDL 沒變就不載入（下面 'data' 的 keep）＝全黑；
     字幕、字卡、調色、構圖、音量也會以為不用送。這裡把送過的記錄全部作廢（只清記錄、不送指令），接著照一般的重讀專案（REEL.load）重新送。播放頭、選取、復原紀錄不動。
     新加「內容沒變不送」的鍵時，這裡也要加（tests/test_mon_reopen.js 會掃）。 */
  const SENT = { file: '', edl: null, edlPend: null, pid: null, cur: null, lua: null, lastCrop: '', crZ: null, crKey: '', zr: null, zpV: null, kbKey: '', rotKey: '', shKey: '', shCo: '', coV: null, trKey: '', trAss: false,
    capKey: '', cardKey: '', cardOn: undefined, cardSelOn: undefined, gzKey: '', simKey: '', ffKey: '', afKey: '', fxKey: '', volKey: '', ksmF: '', ksmV: null, ksmE: '', eqAfOn: false, eqAfSig: '', eqAfB: null, xfKey: '', xfZk: '', pxOn: null, l4On: undefined };
  function fresh() {
    if (!M.store) return; M.loadSeq++; Object.assign(M, SENT); M.ovl = []; M.paused = true;   /* 新的播放器一開始是暫停的：回到原位停著，不自己播起來 */
    mpv('set_property', 'volume-max', VOL_MAX);
  }

  window.ReelMonitor = {
    mount, fresh,
    /* 給外框（R3）的快捷鍵與測試用 */
    recMode, recSnap, isRec: () => !!M.rec,   /* A1：錄製中覆寫播放模式（shell.js voStart／voStop） */
    recMute: on => { M.recMute = !!on; applyMute(); },
    recDb: db => { M.recDb = +db || 0; applyGain(); },   /* reaction：錄 Reaction 時原片音量（0＝照舊、−12＝小聲；結束一定回 0） */   /* W6（#4）：錄旁白時把監視器聲音關掉（不動使用者的靜音鈕） */
    togglePlay, step, setMode, toggleMute, toggleLoop, center, setVol: v => setVol(v), volUp: () => setVol(M.vol + 5), volDown: () => setVol(M.vol - 5),
    padEl: () => E.pad,   /* kacha-43：右欄「構圖」卡片把構圖墊放進來；放好後呼叫 relayout() 重畫 */
    scrubAud, _scrubAud: () => ({ on: !!saSt, n: M.scrubAudN || 0 }),   /* scrubmute：時間軸拖播放頭 timeline.js 也呼叫 */
    setSim, cycleSim, seek: t => seekStory(t), hide: on => { M.hidden = !!on; M.rectKey = ''; reportRect(); }, relayout: () => { M.rectKey = ''; layout(); },
    _gz: () => ({ gz: M.gz, geom: gzGeom(M.gz), hs: (g => g ? gzHandles(g, gzK()).reduce((o, q) => (o[q.n] = q, o), {}) : {})(gzGeom(M.gz)), sent: M.gzSent || 0, drag: !!M.gzDrag, live: M.gzLive, key: M.gzKey, ack: M.gz && M.gz.kind === 'cap' ? Math.max(M.gzAck || 0, M.capAck || 0) : (M.gzAck || 0), capAck: M.capAck || 0, lat: M.gzLat, rotAck: M.rotAck || 0, cropAck: M.cropAck || 0, rotLat: M.rotLat, rot: rotNow(), vr: capVidRect() }),
    _kfLog: () => M.kfLog || [], _edlCrops: () => (M.edl ? M.edl.segs.map(g => g.cstr) : null), _edlZP: () => (M.edl ? M.edl.segs.map(g => g.crop) : null), _cmp: () => ({ st: M.st ? { kind: M.st.kind, kz: M.st.kz, ks: M.st.ks, r: M.st.r, gh: M.st.gh, cv: M.st.cv } : null, stZ: M.stZ, zp: M.zpV ? M.zpV.slice() : null, stOk: stOk(), scOk: !!M.scOk, pk: M.pk ? { sid: M.pk.sid, f: Object.assign({}, M.pk.f), ratio: M.pk.ratio } : null, pkBtn: M.pkBtn, live: M.fmLive, open: !!M.cmpOpen, gz: M.gz, shKey: M.shKey }),   /* compose 測試用 */
    faceInfo: sid => { const s = (M.store.story || []).find(x => x.id === sid), m = s && M.store.media(s.media); if (!s || !m) return null; try { return faceOf(s, m); } catch (e) { return null; } },   /* compose：右欄卡片範圍要以臉為中心 */
    faceDetect: sid => { const s = (M.store.story || []).find(x => x.id === sid), m = s && M.store.media(s.media); if (!m || Array.isArray(m.faces) || M.faceBusy) return false; detectFaces(m, sid, true); return true; },
    _cmpForce: on => { if (on === false) { if (M.scOkReal == null) M.scOkReal = !!M.scOk; M.scOk = false; } else if (M.scOkReal != null) { M.scOk = M.scOkReal; M.scOkReal = null; } M.lastCrop = 'x'; const s = curClip(); if (s && M.file) applyCrop(M.live || M.store.kfCrop(s)); },   /* compose 測試：模擬沒有 video-scale（gpu 退回路徑） */
    frameHidden: true,   /* 測試用：「畫面框」獨立格已拿掉（compose：併入構圖），舊測試照「沒有畫面框格」的預期 */
    composeV: 1,
    minW: () => {   /* 監視器欄最少要多寬（2026-11-18）：時間控制那排（上一段／播放／下一段／時間碼）＋播控列左右內距；功能那排塞不下會收進 ⋯，只要留得下 ⋯ */
      if (!E.trc || !E.tr) return 0; const kids = [...E.trc.children].filter(k => getComputedStyle(k).display !== 'none'), cs = getComputedStyle(E.tr), ga = parseFloat(getComputedStyle(E.trc).columnGap) || 0;   /* fx86：只算中間那組（直式第一列兩端的速度、音量塞不下會收進 ⋯） */
      const a = kids.reduce((w, k) => w + k.getBoundingClientRect().width, 0) + ga * Math.max(0, kids.length - 1), pad = (parseFloat(cs.paddingLeft) || 0) + (parseFloat(cs.paddingRight) || 0) + 2;
      return Math.ceil(Math.max(a, E.bMore ? 120 : 0) + pad); },
    _fit: () => { if (E.fitBar) E.fitBar(); const tr = E.tr; return tr ? +tr.dataset.fold || 0 : -1; },   /* 自測：重排播控列，回傳收進 ⋯ 的項目數 */
    _px: () => ({ vid: (M.edl && M.edl.pxVid) || 0, segs: (M.edl && M.edl.px) || 0, on: !!M.pxOn, n: M.pxN || 0, off: !!M.pxSwapOff }), _pxSwapOff: v => { M.pxSwapOff = !!v; },   /* proxy2 測試：代理軌狀態；同輪 A/B 對照時暫時不切代理軌 */
    _xfWhy: () => { const L = LO(); return L.map((o, i) => ({ id: o.c.id, ov: +o.ov.toFixed(3), mode: xfMode(L, i), why: xfWhy(L, i) })); },   /* xfmac：每個溶接走哪條路（B／W／''＝中點硬切）與硬切原因 */
    _xfNote: () => ({ key: M.xfNote || '', shown: !!(E.xfn && !E.xfn.hidden), status: E.st ? E.st.textContent : '', tip: E.st ? E.st.title : '' }),
    _xfB: () => { let ids = []; try { ids = M.xfKey ? JSON.parse(M.xfKey).plan.map(r => r.id) : []; } catch (e) {} return { on: !!M.xf2, ids, ack: M.xfAck || null }; },
    _xf2: () => { const X = xfPlan((c, x) => shSegFor(c, 0, vpAsp(x.m, x.file))); X.lua = luaSegsOf(X.segs.map(g => Object.assign({}, g))); X.main = shOpts(shCur()); X.mainKey = M.shKey || ''; X.cur = M.cur; X.curSh = (() => { const s = curClip(); return s && M.vp ? shSegFor(s, kfClipT(s), M.vp) + (M.shGl || '') : ''; })(); return X; },   /* xf2s1：溶接第二路 M2 的 EDL＋段表（S2 主機端接）；curSh＝用純函式算目前片段（應＝主路 shKey，測試比對） */
    colorOpts: (s, ctx) => kcFor(s && s.color, s ? mediaLog(s.media) : '', Object.assign({ hold: !!M.cmpHold, col: M.col || {}, hx: M.shPq || 0 }, ctx || {})),   /* col1：任一片段的調色 shader 參數（溶接第二路等用；同 kcFor） */
    colorHold: on => { on = !!on; if (on === !!M.cmpHold) return; M.cmpHold = on; colorUpdate(); },   /* col1：按住看原圖（右欄〔比對〕、鍵盤按住）＝只送 shader 參數，不換檔、不寫故事 */
    colorSplit: v => { if (v !== undefined) splitSet(v); return M.cmpSplit; },
    wbPick: cb => wbPick(cb),   /* color2：白平衡吸管（cb(結果)；null＝取消；不帶參數＝問是不是在吸管模式） */ _wbLast: () => M.wbLast || null,   /* color2：分割比對（true＝開在上次位置／0.5、數字＝位置、null／false＝關）；回目前位置 */
    _shKey: () => M.shKey || '',   /* color2 測試：主路目前送出的 glsl-shader-opts */
    edr: () => !!M.edr,
    _col: () => ({ col: M.col || null, kc: M.shCo || KC_OFF, hold: !!M.cmpHold, kn: knVals(kcNorm((curClip() || {}).color)) }),
    _skin: () => ({ rows: M.sk.rows, loaded: M.sk.loaded, glsl: M.sk.glsl, noFx: M.sk.noFx, busy: M.sk.busy, err: M.sk.err, clips: M.sk.clips, shSk: M.shSk, live: M.skLive }),   /* 磨皮 BETA 測試用（reeltest skin） */
    _state: () => ({ kc: M.shCo || KC_OFF, kcOk: M.kcOk, popCover: !!M.popCover, fmOsd: true, fmShow: false, mode: M.mode, live: M.liveEdit, ld: !!(M.liveLoad || M.peekLoad), src: M.srcPos, cur: M.cur, file: M.file, edl: inEdl() ? M.edl.segs.findIndex(q => q.id === M.cur) : -1, vp: M.vp, crop: M.lastCrop, zp: inEdl() ? M.crZ : null, pos: M.pos, paused: M.paused, loop: M.loop, rect: M.rectKey, msg: M.msg, vx: !!(inEdl() && M.edl.vx), lanes: inEdl() ? M.edl.lanes.map(l => l.role) : null, ox: inEdl() ? M.edl.lanes.filter(l => l.role === 'ov').length : 0, ovAud: audItems().filter(x => x.role === 'ov').map(x => ({ id: x.id, start_s: x.t0, dur: x.n, file: x.f })), lavfi: inEdl() ? M.edl.lavfi || '' : '', ksm: M.ksmF ? (M.ksmV ? M.ksmV.join('') : M.ksmE) : null, ahold: !!(inEdl() && M.edl.hold), af: inEdl() ? M.edl.af || '' : '', af: M.afKey || '', conf: inEdl() ? { on: !!M.edl.conf, want: (M.edl.confWant || []).map(c => [c.role, c.key, c.pieces.length, (M.conf || {})[c.key] ? (M.conf[c.key].file ? 'ok' : M.conf[c.key].err ? 'err:' + M.conf[c.key].err : 'busy') : 'none']), rate: M.edl.rate } : null, auIds: inEdl() ? M.edl.auIds || null : null, bake: inEdl() ? M.edl.bake : null, cvSp: M.cvSp, sim: M.sim, simKey: M.simKey, edlIds: inEdl() ? M.edl.segs.map(q => q.id) : null, stillWait: M.stillWait, peek: !!M.peek, peekSrc: M.peekSrc, loadSeq: M.loadSeq, status: E.st ? E.st.textContent : '' }),
    _cropRect: cropRect, _toStored: toStored, _faceOf: faceOf, _simAss: simAss, _simSvg: simSvg,
    _ovLost: () => ({ lost: M.ovLost || 0, restored: M.ovRestored || 0, on: !!M.ovC }),
    _ovNote: () => ({ on: ovNow(), text: E.st.textContent }), _ovCan: () => ovCan(), _gzNudge: (dx, dy) => gzNudge(dx, dy), _ovGl: () => Object.assign({ canvas: E.ovc && !E.ovc.hidden ? { w: E.ovc.width, h: E.ovc.height, css: E.ovc.getBoundingClientRect().toJSON() } : null, src: M.ovC ? M.ovC.sources() : [] }, M.ovGl || { on: false }), _ovSnap: () => (M.ovC && E.ovc && !E.ovc.hidden ? M.ovC.snapshot() : null), _ovWH: ovWH, _capLayout: capLayout, _capAssOne: capAssOne, _capMaxU: capMaxU, _capNow: hit => capNow(hit), _capVidRect: () => capVidRect(), _capKey: () => M.capKey, _src: () => ({ on: srcOn(), id: M.curMedia && M.curMedia.id, file: M.file, pos: M.pos, dur: M.srcDur, paused: M.paused, bar: !!E.src && !E.src.hidden, seekN: M.srcSeekN || 0, label: E.lbl.textContent, status: E.st.textContent }), srcExit: () => srcExit(), srcOn: () => srcOn(), _capAss: () => { const c = capNow(), g = simGeom(); return c ? c.items.map(it => capAssOne(it.text, it.st, g.ox, g.oy, c.zone)).join('\n') : ''; },   /* W6：字幕顏色（測試用） */
    _cardLayout: cardLayout, _cardState: cardState, _cardAss: cardAss, _cardV2State: cardV2State, _ovl: () => ({ keys: (M.ovl || []).slice(), sent: M.ovlSent || 0, lat: M.ovlLat, res: M.ovlRes }), _simGeom: () => simGeom(), _cardKey: () => M.cardKey, _fontKey: () => M.ffKey, _tx: () => ({ on: !!M.txOn, has: txHas(), ver: M.tx ? M.tx.ver : 0, painted: M.tx ? M.tx.painted : null, n: M.txN || null, cap: !!(M.tx && M.tx.cap), cards: M.tx && M.tx.cards ? M.tx.cards.map(it => ({ id: it.c.id, v2: !!it.v2 })) : [], top: M.ovGl ? M.ovGl.top : null, topUp: M.ovGl ? M.ovGl.topUp : 0 }),   /* CAP：字幕／字卡網頁層（測試用） */   /* kacha-44 字卡（測試用） */
    _l4: () => ({ on: !!M.l4On, ids: l4Ids().filter(id => M.l4[id]), vis: M.l4Vis || '', n: M.l4N || 0, paints: M.l4Paints || 0, sent: M.l4Sent || 0, after: !!(E.l4c && E.ovc && (E.ovc.compareDocumentPosition(E.l4c) & 4)), canvas: E.l4c && !E.l4c.hidden ? { w: E.l4c.width, h: E.l4c.height } : null }), _l4Ass: id => (M.l4[id] || {}).ass || '', _l4Tap: fn => { M.l4Tap = fn || null; }, _l4Force: v => { M.l4Force = v == null ? null : !!v; l4Mode(); }, _l4Snap: () => (E.l4c && !E.l4c.hidden ? E.l4c.getContext('2d').getImageData(0, 0, E.l4c.width, E.l4c.height) : null), _assPaint: assPaint,   /* L4 網頁層（測試用） */
    _trFrame: trFrame, _trDraw: (f) => trDraw(f, simGeom()), _trKey: () => M.trKey, _trUpdate: trUpdate   /* kacha-50 轉場即時預覽（測試用） */
  };
})();
