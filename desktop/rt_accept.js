// kacha-62 即時顯示總驗收（獨立腳本，不改產品程式）。用法：EDITDESK_REELTEST=quit EDITDESK_REELTEST_JS=<本檔> 開短片面板（reel）。
// 量法：包住 S.call／S.mpv，記錄每個非 get_property 的 mpv 指令「送出→mpv 回應（＝已套用）」時間戳；每一步操作量「操作→第一個套用」延遲，
// 並以套用事件間隔算「最長間隔」「更新率」；不靠外部輪詢 mpv 屬性（排除輪詢抖動）。播放類另用 time-pos 事件。
// 合格：首次延遲 ≤100 ms、最長間隔 ≤100 ms、更新率 ≥30（播放 ≥29）。回傳 { rows, setup, notes }，由 rt_report.py 轉成 md。
(async () => {
  const R = { ok: false, rows: [], setup: {}, notes: [] }; window.__reelR = R;
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const until = async (fn, ms = 6000) => { const t = performance.now(); while (performance.now() - t < ms) { try { const v = fn(); if (v) return v; } catch (e) {} await sleep(50); } return null; };
  const key = (k, o = {}) => document.dispatchEvent(new KeyboardEvent('keydown', Object.assign({ key: k, bubbles: true, cancelable: true }, o)));
  const click = el => el && el.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, button: 0, detail: 1 }));
  try {
    const S = await until(() => window.REEL && window.REEL.store && window.REEL.store.data && window.REEL.store.data.media && window.REEL.store, 20000);
    if (!S) { R.error = '沒有載入 reel_data'; return R; }
    await sleep(1500);
    const MON = window.ReelMonitor, TLi = window.ReelTimeline.inst(), KFN = window.TLSHARED.KF, ins = document.getElementById('rInspMount'), box = document.querySelector('#rMonMount .rm-box');
    const D = S.data, F = (D.target && D.target.fps) || 30;
    /* ---------- mpv 套用事件記錄 ---------- */
    const ACK = [], POS = []; const sym = c => (c[0] === 'set_property' ? c[1] : c[0]);
    const wrap = (obj, name, getCmd) => { const o = obj[name]; obj[name] = function () { const t = performance.now(), c = getCmd.apply(null, arguments); const p = o.apply(this, arguments);
      if (c && c[0] !== 'get_property' && c[0] !== 'observe_property') { const e = { t, c: sym(c) }; Promise.resolve(p).then(() => { e.a = performance.now(); ACK.push(e); ackLog(e); }, () => {}); } return p; }; };
    wrap(S, 'call', (n, a) => (n === 'mpv' && a && a.cmd ? a.cmd : null)); wrap(S, 'mpv', function () { return [].slice.call(arguments); });
    S.onMpv((n, v) => { if (n === 'time-pos' && typeof v === 'number') POS.push(performance.now()); });
    /* kacha-63 量法補充：網頁主執行緒長任務（≥50 ms，PerformanceObserver longtask）——分辨停格是網頁忙（time-pos 事件晚處理）還是 mpv 本身；每列記錄該列期間的長任務與 mpv 指令分布 */
    const LT = []; let ltI = 0, ackI = 0; try { new PerformanceObserver(l => { for (const e of l.getEntries()) LT.push([e.startTime, e.duration]); }).observe({ entryTypes: ['longtask'] }); } catch (e) {}
    const ALL = []; const ackLog = e => ALL.push(e);
    const mpq = async k => { try { return await S.mpv('get_property', k); } catch (e) { return null; } };
    const pause = async () => { await S.mpv('set_property', 'pause', true); await sleep(300); };
    const med = a => { const s = a.slice().sort((x, y) => x - y); return s.length ? s[s.length >> 1] : null; };
    const r0 = x => (x == null ? null : Math.round(x));
    /* ---------- 專案：故事 ≥5 段 ---------- */
    const vids = D.media.filter(m => m.kind === 'video' && !m.error && m.dur > 3.2); R.setup.videos = vids.map(m => m.rel + ' ' + m.dur + 's');
    if (!vids.length) { R.error = '沒有可用影片'; return R; }
    const ids = []; S.edit('rt 建故事', st => { st.length = 0; for (let i = 0; i < 5; i++) { const m = vids[i % vids.length], id = S.newId(); ids.push(id); st.push({ id, media: m.id, in_s: 0.3, out_s: 3.1, speed: 1 }); } });
    await sleep(1200); R.setup.story = S.story.length; R.setup.fps = vids.map(m => m.fps || m.r_fps || m.avg_fps || null); R.setup.target_fps = F;
    if (MON._state().mode !== 'clip') { MON.setMode('clip'); await sleep(600); }
    if (!S.panelOpen('insp')) { S.panel('insp', true); await sleep(400); }
    const L = () => S.layoutOf(S.story); const T0 = i => L()[i].t;
    /* ---------- 量測核心 ---------- */
    const row = (item, mode, o) => { const r = Object.assign({ item, mode }, o); const lt = LT.slice(ltI); ltI = LT.length; r.longN = lt.length; r.longMax = lt.length ? Math.round(Math.max.apply(null, lt.map(x => x[1]))) : 0;
      const cm = {}; for (const e of ALL.slice(ackI)) cm[e.c] = (cm[e.c] || 0) + 1; r.slow = ALL.slice(ackI).filter(e => e.a - e.t > 100).slice(0, 6).map(e => e.c + ':' + Math.round(e.a - e.t)); ackI = ALL.length; r.cmds = cm;   /* kacha-66：送出→回應超過 100 ms 的指令（分辨 mpv／主程序慢還是網頁沒送） */ R.rows.push(r); return r; };
    const judge = r => { r.ok = r.first != null && r.first <= 100 && r.max != null && r.max <= 100 && r.hz != null && r.hz >= (r.play ? 29 : 30) && !(r.noack > 0 && r.noack >= (r.n || 1) * 0.5); return r; };
    /* 逐步操作：step(i) 同步觸發；等到有新的 mpv 套用（或 o.ackOf 計數變）；每步間隔 25 ms（≈40 次／秒的操作）。 */
    const stepRun = async (item, mode, n, step, o = {}) => {
      const lat = [], det = [], sq = []; let noack = 0;   /* kacha-66：sq＝每步延遲（-1＝800ms 內沒套用），找停格在第幾步 */ ACK.length = 0; POS.length = 0; const cnt = () => (o.ackOf ? o.ackOf() : o.pos ? POS.length : ACK.length); const T = performance.now();
      for (let i = 0; i < n; i++) { const t0 = performance.now(), c0 = cnt(); await step(i); let hit = false;
        while (performance.now() - t0 < 800) { if (cnt() !== c0) { hit = true; break; } await sleep(1); }
        const d = performance.now(); if (hit) { lat.push(d - t0); det.push(d); sq.push(Math.round(d - t0)); } else { noack++; sq.push(-1); }
        await sleep(Math.max(0, 25 - (performance.now() - t0))); }
      const tot = performance.now() - T, gaps = det.slice(1).map((x, k) => x - det[k]);
      return judge(row(item, mode, { n, noack, first: r0(lat[0]), median: r0(med(lat)), maxLat: r0(Math.max.apply(null, lat.length ? lat : [0])), max: r0(Math.max.apply(null, gaps.length ? gaps.concat(lat[0]) : [lat[0] || 9999])), hz: +(lat.length / (tot / 1000)).toFixed(1), top3: gaps.slice().sort((a, b) => b - a).slice(0, 3).map(Math.round), sq, note: o.note || '' }));
    };
    /* 開放迴圈拖播放頭：每 33 ms（30 次／秒）送一步、不等回應；量 time-pos 事件（畫面實際更新）的首次延遲、最長間隔、更新率 */
    const scrubRun = async (item, mode, n, step) => { POS.length = 0; ACK.length = 0; const t0 = performance.now(); for (let i = 0; i < n; i++) { const t = performance.now(); await step(i); await sleep(Math.max(0, 33 - (performance.now() - t))); } const t1 = performance.now(); await sleep(250);
      const ev = POS.filter(t => t >= t0), gp = ev.slice(1).map((x, k) => x - ev[k]); const hz = ev.length > 1 ? (ev.length - 1) / ((ev[ev.length - 1] - ev[0]) / 1000) : 0; const lat = ev.length ? ev[0] - t0 : null;
      return judge(row(item, mode, { n, noack: 0, first: r0(lat), median: r0(med(gp)), max: r0(Math.max.apply(null, gp.concat([0]))), hz: +hz.toFixed(1), top3: gp.slice().sort((a, b) => b - a).slice(0, 3).map(Math.round), note: '開放迴圈 30 步/秒，time-pos 事件 ' + ev.length + ' 次；實際工作時間 ' + r0(t1 - t0) + 'ms' })); };
    /* 播放：量套用事件與 time-pos 事件 */
    const playRun = async (item, mode, ms, o = {}) => {
      ACK.length = 0; POS.length = 0; const vis = e => e.c !== 'pause'; const t0 = performance.now(); MON.togglePlay(); await sleep(ms); const t1 = performance.now(); const fEnd = String(MON._state().file || ''); MON.togglePlay(); await sleep(300);
      const ev = ACK.filter(e => vis(e) && e.a >= t0 && e.a <= t1).map(e => e.a), tp = POS.filter(t => t >= t0 && t <= t1), gp = a => a.slice(1).map((x, k) => x - a[k]), rt = a => (a.length > 1 ? (a.length - 1) / ((a[a.length - 1] - a[0]) / 1000) : 0);
      const evo = ACK.filter(e => vis(e) && e.a >= t0 && e.a <= t1).sort((x, y) => x.a - y.a), gapAt = evo.slice(1).map((e, k) => [Math.round(e.a - evo[k].a), evo[k].c, e.c, Math.round(evo[k].a - t0), Math.round(e.a - e.t)]).sort((x, y) => y[0] - x[0]).slice(0, 3);   /* kacha-66：最長的套用間隔前後是哪個指令、從開始播放第幾 ms、後一個指令送出→回應多久 */
      const gE = gp(ev), gT = gp(tp), first = Math.min(ev.length ? ev[0] - t0 : 9e9, tp.length ? tp[0] - t0 : 9e9);
      const r = row(item, mode, { play: true, n: tp.length, noack: 0, first: r0(first), median: r0(med(gT)), max: r0(Math.max.apply(null, gT.concat(gE, [0]))), maxT: r0(Math.max.apply(null, gT.concat([0]))), maxE: r0(Math.max.apply(null, gE.concat([0]))), topE: gE.slice().sort((a, b) => b - a).slice(0, 5).map(Math.round), gapAt, hz: +rt(tp).toFixed(1), applyHz: +rt(ev).toFixed(1), applyN: ev.length, top3: gT.concat(gE).sort((a, b) => b - a).slice(0, 3).map(Math.round), note: (o.note || '') + ' 套用事件 ' + ev.length + ' 次（' + rt(ev).toFixed(1) + '/s）、time-pos ' + tp.length + ' 次' });
      /* kacha-66：P2a／W2 的 EDL 按播放會換成「效果已燒進去的預覽檔」（reel_preview.mp4）——這時 App 不需要送任何效果指令，套用間隔不代表停格；以畫面（time-pos）間隔判定 */
      if (/[\\/]reel_preview\.mp4$/i.test(fEnd)) { r.max = r.maxT; r.note = '播放預覽檔（效果已燒入，以畫面間隔判定；套用最長 ' + r.maxE + 'ms）' + r.note; }
      return judge(r); };
    const seekBase = async (i, dt) => { S.select('story', ids[i]); await sleep(500); await pause(); S.setTime(T0(i) + (dt || 0.3)); await sleep(500); };
    const mode = async m => { MON.setMode(m); await sleep(m === 'story' ? 1500 : 800); };
    /* 讓整支預覽過期＝強制 EDL（沒有成片預覽檔可用） */
    const makeEdl = async () => { S.edit('rt 讓預覽過期', st => { st[0].fade_in = 0.05; }); await sleep(300); await mode('story'); await until(() => MON._state().edl >= 0, 6000); R.setup.edl = MON._state().edl >= 0; return R.setup.edl; };
    const slider = async (tile, k, vals) => { const t = ins.querySelector('[data-tile="' + tile + '"]'); click(t); await sleep(300); const inp = ins.querySelector('[data-k="' + k + '"]'); if (!inp) return null; return inp; };
    const sliderItem = async (name, md, tile, k, vals, id) => {
      S.select('story', id); await sleep(500); const inp = await slider(tile, k); if (!inp) { row(name, md, { ok: false, note: '找不到滑桿 ' + tile + '/' + k, n: 0 }); return; }
      const r = await stepRun(name, md, vals.length, i => { inp.value = vals[i]; inp.dispatchEvent(new Event('input', { bubbles: true })); });
      inp.dispatchEvent(new Event('change', { bubbles: true })); await sleep(300); click(ins.querySelector('[data-panel="' + tile + '"] [data-k="pback"]')); await sleep(150); return r; };
    const seq = (a, b, n) => Array.from({ length: n }, (_, i) => +(a + (b - a) * ((i % 2 ? n - i : i) / n)).toFixed(3));
    const colorTile = () => { for (const t of ins.querySelectorAll('[data-tile]')) { click(t); if (ins.querySelector('[data-k="cobri"]')) return t.dataset.tile; } return null; };

    /* ============ A. 單項（單段 clip 模式） ============ */
    /* kacha-66：調色滑桿的值改成正負交替、不經過 0 附近（UI 在 ±0.015 內吸到 0，值沒變不送指令會被算成停格）；片段變形框拖移起點外移出置中吸附 */
    const A = ids[1]; await mode('clip'); await seekBase(1, 0.3);
    await sliderItem('構圖縮放滑桿', 'clip', 'crop', 'zoomr', seq(1.1, 2.2, 30), A);
    await sliderItem('速度滑桿', 'clip', 'speed', 'spd', seq(1.05, 2.5, 30).map(v => Math.round(v * 20) / 20), A);
    await sliderItem('音量滑桿', 'clip', 'vol', 'gain', Array.from({ length: 30 }, (_, i) => (i % 2 ? -1 : 1) * (1 + (i % 10))), A);
    S.edit('rt 動態', st => { const x = st.find(c => c.id === A); x.kb = { mode: 'right', amount: 0.12 }; }); await sleep(500);
    await sliderItem('動態強度滑桿', 'clip', 'motion', 'kbamt', Array.from({ length: 30 }, (_, i) => +(0.04 + 0.02 * (i % 15)).toFixed(2)), A);
    { S.select('story', A); await sleep(400); const ct = colorTile(); if (!ct) row('調色滑桿（亮度）', 'clip', { ok: false, n: 0, note: '找不到調色面板' }); else await sliderItem('調色滑桿（亮度）', 'clip', ct, 'cobri', Array.from({ length: 30 }, (_, i) => +((i % 2 ? 1 : -1) * (0.03 + 0.005 * i)).toFixed(3)), A); }
    /* 構圖拖動（監視器框內拖） */
    const pe = (el, t, x, y, o) => el.dispatchEvent(new PointerEvent(t, Object.assign({ pointerId: 7, button: 0, buttons: t === 'pointerup' ? 0 : 1, clientX: x, clientY: y, bubbles: true, cancelable: true, isPrimary: true, pointerType: 'mouse' }, o || {})));
    const K = () => 1920 / gz().vr.height; const gz = () => MON._gz(); const scr = p => { const vr = gz().vr; return { x: vr.left + p.x / 1080 * vr.width, y: vr.top + p.y / 1920 * vr.height }; };
    const rotP = (g, p, deg) => { const a = deg * Math.PI / 180, ox = g.px != null ? g.px : g.cx, oy = g.py != null ? g.py : g.cy, dx = p.x - ox, dy = p.y - oy; return { x: ox + dx * Math.cos(a) - dy * Math.sin(a), y: oy + dx * Math.sin(a) + dy * Math.cos(a) }; };
    /* kacha-66：0.5.83 變形框把手位置改（角把手夾在畫布內 8px、旋轉把手在框下方 24px），改用 MON._gz().hs 的實際把手；縮放沿「樞紐→把手」向外 */
    const hsOf = n => { const q = (gz().hs || {})[n]; return q ? { x: q.x, y: q.y } : null; }; const scP = (g, se, i, f) => { const ox = g.px != null ? g.px : g.cx, oy = g.py != null ? g.py : g.cy; return { x: ox + (se.x - ox) * (1 + i * f), y: oy + (se.y - oy) * (1 + i * f) }; };
    const hTo = (g, lx, ly) => rotP(g, { x: g.cx + lx, y: g.cy + ly }, g.rot);
    const tap = async p => { const a = scr(p); for (let i = 0; i < 2; i++) { pe(box, 'pointerdown', a.x, a.y); pe(window, 'pointerup', a.x, a.y); pe(box, 'pointerup', a.x, a.y); } box.dispatchEvent(new MouseEvent('dblclick', { clientX: a.x, clientY: a.y, button: 0, detail: 2, bubbles: true, cancelable: true })); await sleep(350); };
    /* 變形框／監視器拖：start→step(i) 連續 pointermove；ackOf 用內部計數器 */
    const gdrag = async (item, md, start, stepPos, ackOf, n = 30, note) => { const a = scr(start); pe(box, 'pointerdown', a.x, a.y); { const p = scr(stepPos(3)); pe(window, 'pointermove', p.x, p.y); await sleep(150); }
      const r = await stepRun(item, md, n, i => { const p = scr(stepPos(i + 4)); pe(window, 'pointermove', p.x, p.y); }, { ackOf, note }); const b = scr(stepPos(n + 3)); pe(window, 'pointerup', b.x, b.y); await sleep(400); S.undo(); await sleep(300); return r; };
    S.select('story', A); await sleep(500); await seekBase(1, 0.5); document.body.focus(); key('Escape'); await sleep(200);
    try { /* 構圖拖動：沒有變形框時在監視器上拖＝逐幀（維持）；片段構圖移動＝雙擊後變形框移動 */
      await tap({ x: 300, y: 1600 }); const g0 = gz().geom; if (!g0 || !gz().gz || gz().gz.kind !== 'clip') row('片段變形框', 'clip', { ok: false, n: 0, note: '雙擊沒出片段框 gz=' + JSON.stringify(gz().gz) });
      else {
        await gdrag('片段變形框拖移（構圖）', 'clip', { x: 300, y: 1600 }, i => ({ x: 360 + i * 8, y: 1600 })   /* kacha-66：起點往外 60 px，第一步就離開置中吸附（吸附中值不變＝不送指令） */, () => gz().cropAck || gz().ack);
        const g = gz().geom, se = hsOf('se'); await gdrag('片段變形框縮放', 'clip', se, i => scP(g, se, i, 0.02), () => gz().cropAck || gz().ack);
        const rh = hsOf('rot'); await gdrag('片段變形框旋轉', 'clip', rh, i => rotP(g, rh, i * 2), () => gz().rotAck);
      }
    } catch (e) { row('片段變形框', 'clip', { ok: false, n: 0, note: String(e && e.stack || e).slice(0, 200) }); }
    /* 字卡（變形框）／字幕 */
    S.edit('rt 字幕', st => { st[1].caption = '驗收字幕測試一二三'; }); await S.setSettings({ captions: { enabled: true, source: 'manual', style: { pos: 'under', size: 1 } } }, 'rt 字幕'); await sleep(400);
    const t1 = T0(1) + 0.5; const kc = S.addCard('title', t1 - 0.3, { x: 540, y: 700 }); await sleep(600); const kid = kc.id; S.setTime(t1); await sleep(500);
    try { document.body.focus(); key('Escape'); await sleep(200); await tap({ x: 540, y: 700 }); let g = gz().geom;
      if (!g || !gz().gz || gz().gz.kind !== 'card') row('字卡變形框', 'clip', { ok: false, n: 0, note: '雙擊沒出字卡框 gz=' + JSON.stringify(gz().gz) });
      else {
        await gdrag('字卡變形框拖移', 'clip', { x: g.cx, y: g.cy }, i => ({ x: g.cx + i * 3, y: g.cy + i * 2 }), () => gz().ack);
        g = gz().geom; const se = hsOf('se'); await gdrag('字卡變形框縮放', 'clip', se, i => scP(g, se, i, 0.02), () => gz().ack);
        g = gz().geom; const rh = hsOf('rot'); await gdrag('字卡變形框旋轉', 'clip', rh, i => rotP(g, rh, i * 2), () => gz().ack);
      }
    } catch (e) { row('字卡變形框', 'clip', { ok: false, n: 0, note: String(e && e.stack || e).slice(0, 200) }); }
    try { document.body.focus(); key('Escape'); await sleep(200); S.setTime(t1); await sleep(400); const now = MON._capNow(true), it = now && now.items[0], Lc = it ? MON._capLayout(it.text, it.st, now.zone) : null;
      if (!Lc) row('字幕變形框', 'clip', { ok: false, n: 0, note: '沒有字幕可點' });
      else { const b = Lc.box, c = { x: (b.x0 + b.x1) / 2, y: (b.y0 + b.y1) / 2 }; await tap(c); const g = gz().geom;
        if (!g || gz().gz.kind !== 'cap') row('字幕變形框', 'clip', { ok: false, n: 0, note: '雙擊沒出字幕框' });
        else { await gdrag('字幕變形框拖移', 'clip', c, i => ({ x: c.x, y: c.y - i * 4 }), () => gz().ack); const g2 = gz().geom || g, se = hsOf('se'); await gdrag('字幕變形框縮放', 'clip', se, i => scP(g2, se, i, 0.012), () => gz().ack); } }
    } catch (e) { row('字幕變形框', 'clip', { ok: false, n: 0, note: String(e && e.stack || e).slice(0, 200) }); }
    document.body.focus(); key('Escape'); await sleep(200);
    /* 拖播放頭（逐幀）：setTime 與監視器上的空白處拖 */
    await pause(); { const base = T0(1);
      await scrubRun('拖播放頭（逐幀，setTime）', 'clip', 30, i => S.setTime(base + 0.2 + i / F)); }
    { S.select(null); await sleep(300); S.setTime(T0(1) + 0.2); await sleep(500); const a = scr({ x: 900, y: 1750 }); pe(box, 'pointerdown', a.x, a.y);
      await scrubRun('拖播放頭（逐幀，監視器上拖）', 'clip', 30, i => pe(box, 'pointermove', a.x + i * 6, a.y)); pe(window, 'pointerup', a.x + 180, a.y); await sleep(300); }
    /* 時間軸修剪與滑移：監視器跟隨（量 mpv 套用） */
    try { if (window.ReelTimeline.fit) window.ReelTimeline.fit(); await sleep(300); const cv = document.querySelector('#rTlMount canvas'), vrow = (TLi.rows() || []).find(r => r.kind === 'v'), o = TLi.layout()[2];
      const cr = () => cv.getBoundingClientRect(), y = () => cr().top + vrow.y + vrow.h / 2, ev = (t, x, tgt) => (tgt || cv).dispatchEvent(new MouseEvent(t, { clientX: x, clientY: y(), button: 0, buttons: t === 'mouseup' ? 0 : 1, bubbles: true, cancelable: true }));
      S.select('story', o.id); await sleep(400); await pause();
      const xe = cr().left + TLi.X(o.t + o.d) - 2; ev('mousedown', xe); { const trimK = 0; await stepRun('時間軸修剪（拖出點）', 'clip', 24, i => ev('mousemove', xe - (i % 12) * 4 + (i >= 12 ? 0 : 0), window), { ackOf: () => ACK.length + POS.length }); } ev('mouseup', xe, window); await sleep(300); S.undo(); await sleep(300);
      const xc = () => cr().left + TLi.X(o.t + o.d / 2); ev('mousedown', xc()); ev('mouseup', xc(), window); ev('mousedown', xc()); ev('mouseup', xc(), window); cv.dispatchEvent(new MouseEvent('dblclick', { clientX: xc(), clientY: y(), button: 0, detail: 2, bubbles: true })); await sleep(300);
      if (TLi.slip && TLi.slip.state && TLi.slip.state()) { const x0 = xc(); ev('mousedown', x0); await stepRun('時間軸滑移（拖素材條）', 'clip', 24, i => ev('mousemove', x0 + (i % 12) * 3, window), { ackOf: () => ACK.length + POS.length }); ev('mouseup', x0, window); await sleep(300); key('Escape'); await sleep(300); S.undo(); await sleep(300); }
      else row('時間軸滑移（拖素材條）', 'clip', { ok: false, n: 0, note: '沒進入滑移模式' });
    } catch (e) { row('時間軸修剪／滑移', 'clip', { ok: false, n: 0, note: String(e && e.stack || e).slice(0, 200) }); }
    /* 轉場：播放頭經過接點（clip 模式即時預覽） */
    await pause(); for (const ty of ['zoomin', 'pushl', 'circle']) { S.edit('rt 轉場', st => { for (const c of st) delete c.trans_in; st[2].trans_in = { type: ty, dur: 0.6 }; }); await sleep(400); const cut = T0(2);
      await stepRun('轉場經過接點 ' + ty, 'clip', 17, i => S.setTime(cut + (i - 8) / F + 0.002), { pos: false, note: '播放頭每步 1 幀' }); }
    S.edit('rt 清轉場', st => { for (const c of st) delete c.trans_in; }); await sleep(300);
    /* ============ B. 組合：同一段 旋轉＋關鍵影格＋轉場＋2 字卡（不同字體）＋字幕＋動態 ============ */
    const C = ids[2], cutC = T0(2); R.setup.combo = {};
    S.edit('rt 組合', st => { const x = st.find(c => c.id === C); x.rot = 20; x.kb = { mode: 'right', amount: 0.1 }; x.caption = '組合字幕：一二三四五'; x.trans_in = { type: 'zoomin', dur: 0.6 }; }); await sleep(500);
    S.select('story', C); await sleep(600); window.ReelInspector.openTile('story', 'kf'); await sleep(400);
    { const rb = (p, a) => ins.querySelector('.kfr[data-p="' + p + '"] [data-kf="' + a + '"]'); const at = async ct => { S.setTime(cutC + ct); await sleep(600); };
      await at(0); for (const p of ['zoom', 'cx']) { click(rb(p, 'tog')); await sleep(300); } await at(2.4); for (const p of ['zoom', 'cx']) { click(rb(p, 'tog')); await sleep(200); }
      const zr = ins.querySelector('[data-k="zoomr"]'); if (zr) { zr.value = '1.8'; zr.dispatchEvent(new Event('change', { bubbles: true })); await sleep(400); }
      R.setup.combo.kf = ['zoom', 'cx'].map(p => KFN.list(S.clip(C), p).length).join(','); window.ReelInspector.openTile('story', null); await sleep(200); }
    const FONTS = ['gensenrounded2-tw-h', 'chiron-hei-hk-h', 'jasonhandwriting3']; const cA = S.addCard('title', cutC + 0.2, { x: 400, y: 600 }); await sleep(300); const cB = S.addCard('hand', cutC + 0.4, { x: 700, y: 1100 }); await sleep(300);
    S.editCards('rt 字卡字體', list => { const a = list.find(c => c.id === cA.id), b = list.find(c => c.id === cB.id); if (a) a.style.font = FONTS[0]; if (b) b.style.font = FONTS[2]; }); await sleep(500);
    R.setup.combo.cards = (S.data.cards || []).length; R.setup.combo.fonts = [(S.card(cA.id) || {}).style && S.card(cA.id).style.font, (S.card(cB.id) || {}).style && S.card(cB.id).style.font].join(',');
    S.edit('rt 組合時長', st => { const x = st.find(c => c.id === C); x.out_s = x.in_s + 2.8; }); await sleep(500);
    const comboBody = async md => {
      S.select('story', C); await sleep(500); await pause();
      await scrubRun('組合：拖播放頭（逐幀，經過接點）', md, 40, i => S.setTime(cutC + (i - 8) / F + 0.002));
      await scrubRun('組合：拖播放頭（逐幀，段中）', md, 30, i => S.setTime(cutC + 0.6 + i / F));
      S.setTime(cutC - 0.5); await sleep(500); await playRun('組合：播放（經過接點）', md, 2600);
      S.setTime(cutC + 0.1); await sleep(500); await playRun('組合：播放（段中）', md, 2000);
    };
    await mode('clip'); S.select('story', ids[3]); await sleep(400); await pause(); S.setTime(T0(3) + 0.1); await sleep(500); await playRun('基準：單純播放（無效果）', 'clip', 2000);
    await comboBody('clip');
    /* 組合：變形框拖（片段旋轉過的框、字卡） */
    try { S.select('story', C); await sleep(400); await pause(); S.setTime(cutC + 1.0); await sleep(600); document.body.focus(); key('Escape'); await sleep(200);
      await tap({ x: 400, y: 600 }); let g = gz().geom;
      if (g && gz().gz && gz().gz.kind === 'card') { await gdrag('組合：字卡變形框拖移', 'clip', { x: g.cx, y: g.cy }, i => ({ x: g.cx + i * 3, y: g.cy + i * 2 }), () => gz().ack); g = gz().geom; const se = hsOf('se'); await gdrag('組合：字卡變形框縮放', 'clip', se, i => scP(g, se, i, 0.02), () => gz().ack); g = gz().geom; const rh = hsOf('rot'); await gdrag('組合：字卡變形框旋轉', 'clip', rh, i => rotP(g, rh, i * 2), () => gz().ack); }
      else row('組合：字卡變形框', 'clip', { ok: false, n: 0, note: '沒出字卡框 gz=' + JSON.stringify(gz().gz) });
      document.body.focus(); key('Escape'); await sleep(200); S.select('story', C); await sleep(300); await tap({ x: 560, y: 1500 }); g = gz().geom;
      if (g && gz().gz && gz().gz.kind === 'clip') { await gdrag('組合：片段變形框拖移', 'clip', { x: 560, y: 1500 }, i => ({ x: 620 + i * 8, y: 1500 }), () => gz().cropAck || gz().ack); g = gz().geom; const rh = hsOf('rot'); await gdrag('組合：片段變形框旋轉', 'clip', rh, i => rotP(g, rh, i * 2), () => gz().rotAck); }
      else row('組合：片段變形框', 'clip', { ok: false, n: 0, note: '沒出片段框 gz=' + JSON.stringify(gz().gz) });
    } catch (e) { row('組合：變形框', 'clip', { ok: false, n: 0, note: String(e && e.stack || e).slice(0, 200) }); }
    document.body.focus(); key('Escape'); await sleep(200);
    /* ============ C. 整支預覽（EDL）模式 ============ */
    if (await makeEdl()) {
      R.notes.push('EDL 模式：MON.edl 段索引 ' + MON._state().edl);
      S.select('story', ids[3]); await sleep(400); await pause(); S.setTime(T0(3) + 0.1); await sleep(500); await playRun('基準：單純播放（無效果）', 'EDL', 2000);
      await comboBody('EDL');
      /* 單項：EDL 下的滑桿（音量／動態／構圖縮放／速度／調色）、單段變形框是否可用 */
      await sliderItem('構圖縮放滑桿', 'EDL', 'crop', 'zoomr', seq(1.1, 2.2, 30), A);
      await sliderItem('音量滑桿', 'EDL', 'vol', 'gain', Array.from({ length: 30 }, (_, i) => (i % 2 ? -1 : 1) * (1 + (i % 10))), A);
      await sliderItem('動態強度滑桿', 'EDL', 'motion', 'kbamt', Array.from({ length: 30 }, (_, i) => +(0.04 + 0.02 * (i % 15)).toFixed(2)), A);
      await sliderItem('速度滑桿', 'EDL', 'speed', 'spd', seq(1.05, 2.5, 30).map(v => Math.round(v * 20) / 20), A);
      { S.select('story', A); await sleep(400); const ct = colorTile(); if (ct) await sliderItem('調色滑桿（亮度）', 'EDL', ct, 'cobri', Array.from({ length: 30 }, (_, i) => +((i % 2 ? 1 : -1) * (0.03 + 0.005 * i)).toFixed(3)), A); }
      await pause(); S.setTime(T0(1)); await sleep(500);
      await scrubRun('拖播放頭（逐幀，setTime）', 'EDL', 30, i => S.setTime(T0(1) + 0.2 + i / F));
      await playRun('關鍵影格播放（逐格插值）', 'EDL', 2400, { note: '段 C 的 zoom／cx 關鍵影格' });
      try { S.select('story', C); await sleep(400); await pause(); S.setTime(cutC + 1.0); await sleep(600); document.body.focus(); key('Escape'); await sleep(200); await tap({ x: 400, y: 600 }); const g = gz().geom;
        if (g && gz().gz && gz().gz.kind === 'card') await gdrag('組合：字卡變形框拖移', 'EDL', { x: g.cx, y: g.cy }, i => ({ x: g.cx + i * 3, y: g.cy + i * 2 }), () => gz().ack);
        else row('組合：字卡變形框拖移', 'EDL', { ok: false, n: 0, note: 'EDL 下雙擊沒出框 gz=' + JSON.stringify(gz().gz) + ' mode=' + MON._state().mode });
      } catch (e) { row('組合：字卡變形框拖移', 'EDL', { ok: false, n: 0, note: String(e && e.stack || e).slice(0, 200) }); }
    } else R.notes.push('EDL 無法進入（預覽太快做好或沒有 EDL）');
    /* 單段：關鍵影格播放（clip） */
    await mode('clip'); S.select('story', C); await sleep(400); await pause(); S.setTime(cutC + 0.1); await sleep(500); await playRun('關鍵影格播放（逐格插值）', 'clip', 2400, { note: '段 C 的 zoom／cx 關鍵影格' });
    R.setup.mon = JSON.stringify(MON._state()).slice(0, 200);
    /* 還原故事與字卡 */
    for (let i = 0; i < 80 && S.undo; i++) { const before = JSON.stringify(S.story); S.undo(); await sleep(60); if (JSON.stringify(S.story) === before && i > 40) break; }
    R.ok = true; R.pass = R.rows.filter(r => r.ok).length; R.total = R.rows.length;
  } catch (e) { R.error = String(e && e.stack || e); }
  return R;
})();
