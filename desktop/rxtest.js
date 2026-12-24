// reaction（2026-12-01）沒稿直接錄＋Reaction 畫中畫 Electron 實測：
// EDITDESK_REELTEST=1 EDITDESK_REELTEST_JS=desktop/rxtest.js EDITDESK_FAKE_MIC=1 EDITDESK_LAYOUT=reel（小安 9:16 夾具複本；片段沒字幕＝沒稿）。
// 假相機／假麥克風＝Chromium use-fake-device-for-media-stream。回傳寫進 EDITDESK_HOME/logs/reeltest.json 的 reeltest 欄。
// A 沒稿＋沒攝影機：提詞區＝大電平（麥克風開著、會動）、點提詞區不進打字、鉛筆鈕進打字；直接錄 → 旁白 +1
// B 沒稿＋攝影機：提詞區＝攝影機即時預覽（不透明）；收面板＝裝置停掉
// C 有稿：不開裝置、顯示讀稿、點一句進打字（照舊）
// D Reaction：從播放頭錄 3 秒 → 停 → V2 疊加（圓形、1:1、右下、靜音）＋旁白，起點＝開始錄的播放頭（≤1 格），影片與聲音頭部扣同一個延遲（≤1 格），故事不變
// E ⌘Z 一次＝兩個都拿掉；重做＝兩個都回來
(async () => {
  const R = { ok: false, t0: Date.now() }; window.__reelR = R; const sleep = ms => new Promise(r => setTimeout(r, ms));
  const until = async (fn, ms = 6000) => { const t = Date.now(); while (Date.now() - t < ms) { try { const v = fn(); if (v) return v; } catch (e) {} await sleep(40); } return null; };
  const $ = id => document.getElementById(id);
  const shot = async n => { try { return await window.APP.call('test_shot', { name: n }); } catch (e) { return String(e); } };
  try {
    const S = await until(() => window.REEL && window.REEL.store && window.REEL.store.data && window.REEL.store, 30000); if (!S) { R.error = 'store 沒載入'; return R; }
    const VO = () => window.ReelVO.state(), PVS = () => window.ReelVO.pvState();
    const fps = (S.data.target && S.data.target.fps) || 30, F1 = 1 / fps + 1e-6;
    if (String(S.settings().vo_script || '').trim()) await S.setSettings({ vo_script: '' }, 'rx 測試：清講稿');
    if (S.story.some(c => String(c.caption || '').trim())) S.edit('rx 測試：清字幕', st => { for (const c of st) c.caption = ''; });
    const setCam = async on => { if (($('voCam').getAttribute('aria-pressed') === 'true') !== on) { $('voCam').click(); await sleep(300); } };
    const setRx = async on => { if (($('voRx').getAttribute('aria-pressed') === 'true') !== on) { $('voRx').click(); await sleep(300); } };
    window.REEL.setDrawer('voice', true); await sleep(800);
    { const c = $('voCount'); c.value = '0'; c.dispatchEvent(new Event('change', { bubbles: true })); }
    await setRx(false); await setCam(false);
    /* ---- A 沒稿、沒攝影機 ---- */
    const A = R.A = {};
    A.pv = await until(() => { const p = PVS(); return p.kind === 'mic' && p.live ? p : null; }, 8000) || PVS();
    A.noScrTx = $('voSrc').textContent; A.big = PVS().big; A.edB = !!$('voEdB').offsetParent; A.recEnabled = !$('voRec').disabled;
    { const lv = []; for (let i = 0; i < 10; i++) { await sleep(100); lv.push($('voBigV').textContent); } A.lvMoves = new Set(lv).size > 1; A.lvSample = lv.slice(0, 4); }   /* 假麥克風是嗶聲：電平要會動 */
    R.shotA = await shot('rx_a_noscr_mic');
    $('voPrompt').click(); await sleep(150); A.clickNoEdit = !VO().edit;
    $('voEdB').click(); await sleep(200); A.edBEdits = VO().edit && !$('voTa').hidden; A.pvOffInEdit = await until(() => !PVS().kind, 2000) ? true : false;
    $('voTa').value = ''; $('voTa').blur(); await sleep(300); A.backPv = !!(await until(() => PVS().kind === 'mic' && PVS().live, 6000));
    const nV0 = (S.data.voice || []).length;
    $('voRec').click(); A.rec = !!(await until(() => VO().st === 'rec', 15000)); A.pvStopped = !PVS().kind; await sleep(1500); A.bigRec = PVS().big; $('voRec').click();
    A.idle = !!(await until(() => VO().st === 'idle', 30000)); await sleep(400); A.voiceAdded = (S.data.voice || []).length === nV0 + 1;
    A.ok = A.pv.kind === 'mic' && A.pv.live && !!A.noScrTx && A.big && A.edB && A.recEnabled && A.lvMoves && A.clickNoEdit && A.edBEdits && A.pvOffInEdit && A.backPv && A.rec && A.pvStopped && A.bigRec && A.idle && A.voiceAdded;
    /* ---- B 沒稿、攝影機 ---- */
    const B = R.B = {};
    await setCam(true);
    B.pv = await until(() => { const p = PVS(); return p.kind === 'cam' && p.live && p.camShown ? p : null; }, 12000) || PVS();
    { const v = $('voCamV'); B.op = getComputedStyle(v).opacity; B.w = v.videoWidth; B.bigHidden = !PVS().big; }
    R.shotB = await shot('rx_b_noscr_cam');
    window.REEL.setDrawer(null, true); await sleep(400); B.closedStops = !PVS().kind && $('voCamV').hidden;
    window.REEL.setDrawer('voice', true); await sleep(300); B.reopen = !!(await until(() => PVS().kind === 'cam' && PVS().live, 12000));
    B.ok = B.pv.kind === 'cam' && B.pv.live && B.pv.camShown && +B.op === 1 && B.w > 0 && B.bigHidden && B.closedStops && B.reopen;
    /* ---- C 有稿：照舊 ---- */
    const C = R.C = {};
    await S.setSettings({ vo_script: '第一句測試。\n第二句測試。' }, 'rx 測試：講稿'); await sleep(500); window.ReelVO.pv(); await sleep(300);
    C.noPv = !PVS().kind && !PVS().noScr; C.ps = document.querySelectorAll('#voPrompt p[data-i]').length; C.src = $('voSrc').textContent; C.edBHidden = !$('voEdB').offsetParent; C.bigHidden = !PVS().big;
    $('voPrompt').querySelector('p[data-i="0"]').click(); await sleep(200); C.clickEdits = VO().edit; $('voTa').blur(); await sleep(300);
    C.ok = C.noPv && C.ps === 2 && /2/.test(C.src) && C.edBHidden && C.bigHidden && C.clickEdits;
    await S.setSettings({ vo_script: '' }, 'rx 測試：清講稿'); await sleep(500);
    /* ---- D Reaction ---- */
    const D = R.D = {};
    await setRx(true); D.camAuto = $('voCam').getAttribute('aria-pressed') === 'true';
    $('voSet').click(); await sleep(200); D.rowShown = !$('voRxMonW').hidden && !$('voRxGh').hidden && !!$('voRxGh').querySelector('.vo-q'); { const s = $('voRxMon'); s.value = 'low'; s.dispatchEvent(new Event('change', { bubbles: true })); } $('voSet').click();
    const L = S.layoutOf(S.story), T0 = +(L[0].t + Math.min(1, L[0].d * 0.3)).toFixed(3); S.setTime(T0); await sleep(500);
    const nS = S.story.length, nO = S.layers().items.length, nV = (S.data.voice || []).length, nU = null;
    $('voRec').click(); D.rec = !!(await until(() => VO().st === 'rec', 15000)); D.useRx = VO().useRx; D.start = VO().start;
    await sleep(1200); D.playing = S.view.playing; D.tAdv = +(S.view.t - D.start).toFixed(3); R.shotD = await shot('rx_d_rec');
    await sleep(1800); $('voRec').click();
    D.idle = !!(await until(() => VO().st === 'idle' && VO().rxLast, 90000)); await sleep(500);
    const X = VO().rxLast || {}; D.rxLast = X; D.lagS = VO().lagS;
    const ov = S.ovItem(X.ov), vo = (S.data.voice || []).find(v => v.id === X.voice);
    D.ov = ov && { track: ov.track, start: ov.start_s, in: ov.in_s, dur: ov.dur, mute: ov.mute, shape: ov.shape, crop: ov.crop, tf: ov.tf };
    D.vo = vo && { start: vo.start_s, in: vo.in_s, out: vo.out_s, track: vo.track };
    D.startSnap = Math.round(D.start * fps) / fps;
    D.alignStart = !!vo && Math.abs(vo.start_s - D.startSnap) <= 1e-3 && Math.abs(vo.start_s - D.start) <= F1;   /* 旁白起點＝開始錄的播放頭（對齊到格） */
    D.headErr = !!(ov && vo) ? +Math.abs((ov.start_s - ov.in_s) - (vo.start_s - vo.in_s + X.camOff)).toFixed(4) : null;   /* 影片第 0 秒在時間軸的位置 vs 聲音第 0 個取樣＋攝影機晚開的那點 */
    D.alignHead = D.headErr != null && D.headErr <= F1 && ov.start_s >= vo.start_s - 1e-3 && ov.start_s - vo.start_s <= Math.max(0, X.camOff - X.lag) + F1;
    D.lagOk = X.lag > 0 && X.lag < 1.5;
    D.pip = !!ov && ov.mute === true && ov.shape && ov.shape.k === 'circle' && ov.crop && ov.crop.aspect === '1:1' && ov.tf && ov.tf.anchor === 'br' && Math.abs(ov.tf.w - 0.3) < 1e-3 && /^v[2-5]$/.test(ov.track);
    D.counts = { story: S.story.length === nS, ov: S.layers().items.length === nO + 1, voice: (S.data.voice || []).length === nV + 1 };
    D.sel = S.sel.kind === 'ov' && S.sel.id === X.ov;
    await sleep(400); R.shotD2 = await shot('rx_d_done');
    D.ok = D.camAuto && D.rowShown && D.rec && D.useRx && D.playing && D.tAdv > 0.5 && D.idle && D.alignStart && D.alignHead && D.lagOk && D.pip && D.counts.story && D.counts.ov && D.counts.voice && D.sel;
    /* ---- E 復原／重做 ---- */
    const E = R.E = {};
    S.undo(); await sleep(500); E.goneOv = !S.ovItem(X.ov); E.goneVo = !(S.data.voice || []).some(v => v.id === X.voice); E.story = S.story.length === nS;
    S.redo(); await sleep(500); E.backOv = !!S.ovItem(X.ov); E.backVo = (S.data.voice || []).some(v => v.id === X.voice);
    E.ok = E.goneOv && E.goneVo && E.story && E.backOv && E.backVo;
    await setRx(false); await setCam(false);
    R.ok = !!(A.ok && B.ok && C.ok && D.ok && E.ok);
  } catch (e) { R.error = String(e && e.stack || e); }
  R.ms = Date.now() - R.t0; delete R.t0; return R;
})();
