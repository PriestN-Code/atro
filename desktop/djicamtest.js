// djicam（2026-12-01）外接攝影機（DJI Osmo Pocket 類 UVC）錄影不卡死 Electron 實測：
// EDITDESK_REELTEST=quit EDITDESK_REELTEST_JS=desktop/djicamtest.js EDITDESK_FAKE_MIC=1 EDITDESK_LAYOUT=reel（小安 9:16 夾具 cp -Rc 複本）。
// 頁面裡換掉 navigator.mediaDevices（底層仍是 Chromium 假相機／假麥克風），多出三台假的外接攝影機：
//   dji-fmt   ＝帶解析度／幀率要求就 NotReadableError（UVC 只給特定格式）；不帶要求才開得起來 → 應自動降級、照錄
//   dji-hang  ＝getUserMedia 永遠不回（裝置卡住）→ 應逾時回閒置＋錯誤訊息，之後還能用別台錄
//   dji-black ＝開得起來但沒有任何畫面 → 應回閒置＋「沒有畫面」，不進錄影
// 另外：MediaRecorder.stop() 不回 onstop → 停止後仍要回閒置；切換攝影機＋開錄／停止 20 次不卡、舊 track 一律停掉。
(async () => {
  const R = { ok: false, t0: Date.now(), steps: [] }; window.__reelR = R; const sleep = ms => new Promise(r => setTimeout(r, ms));
  const until = async (fn, ms = 6000) => { const t = Date.now(); while (Date.now() - t < ms) { try { const v = fn(); if (v) return v; } catch (e) {} await sleep(40); } return null; };
  const $ = id => document.getElementById(id);
  try {
    const S = await until(() => window.REEL && window.REEL.store && window.REEL.store.data && window.REEL.store, 30000); if (!S) { R.error = 'store 沒載入'; return R; }
    const VO = () => window.ReelVO.state();
    if (!String(S.settings().vo_script || '').trim()) await S.setSettings({ vo_script: 'djicam 測試講稿。' }, 'djicam 測試：講稿');   /* reaction 起：沒稿＝閒置也開攝影機預覽（會多一條 live track）；這支測的是錄影流程，給一行稿＝閒置不開裝置，維持「回閒置後 0 條 live」的檢查 */
    /* ---- 假裝置 ---- */
    const md = navigator.mediaDevices, gum0 = md.getUserMedia.bind(md), enum0 = md.enumerateDevices.bind(md);
    const F = window.__fakeCam = { calls: [], streams: [] };
    const mk = (id, label) => ({ deviceId: id, groupId: 'g-' + id, kind: 'videoinput', label, toJSON() { return this; } });
    md.enumerateDevices = async () => [...(await enum0()), mk('dji-fmt', 'DJI Osmo Pocket 3 (fmt)'), mk('dji-hang', 'DJI Osmo Pocket 3 (hang)'), mk('dji-black', 'DJI Osmo Pocket 3 (black)')];
    const devOf = v => { const d = v && v.deviceId; return d && (d.exact || d.ideal || (typeof d === 'string' ? d : '')) || ''; };
    const keep = s => { F.streams.push(s); return s; };
    md.getUserMedia = async cs => {
      const v = cs && cs.video, dev = devOf(v), res = !!(v && typeof v === 'object' && (v.width || v.height || v.frameRate)); F.calls.push({ dev, res, t: Date.now() });
      if (dev === 'dji-hang') return new Promise(() => {});
      if (dev === 'dji-fmt' && res) { const e = new Error('Could not start video source'); e.name = 'NotReadableError'; throw e; }
      if (dev === 'dji-black') { const a = await gum0({ audio: cs.audio || true }); const c = document.createElement('canvas'); c.width = 64; c.height = 36; const vs = c.captureStream(0); return keep(new MediaStream([...vs.getVideoTracks(), ...a.getAudioTracks()])); }
      const c2 = Object.assign({}, cs); if (v && dev && dev.startsWith('dji-')) c2.video = res ? { width: v.width, height: v.height, frameRate: v.frameRate } : true;   /* 假外接機＝底層用 Chromium 假相機 */
      return keep(await gum0(c2));
    };
    const live = () => F.streams.reduce((n, s) => n + s.getTracks().filter(t => t.readyState === 'live').length, 0);
    /* ---- 面板 ---- */
    window.REEL.setDrawer('voice', true); await sleep(600);
    if ($('voCam').getAttribute('aria-pressed') !== 'true') { $('voCam').click(); await sleep(300); }
    { const c = $('voCount'); c.value = '0'; c.dispatchEvent(new Event('change', { bubbles: true })); }
    const pick = async dev => { await until(() => [...$('voCamSel').options].some(o => o.value === dev) || !dev, 3000); const s = $('voCamSel'); s.value = dev; s.dispatchEvent(new Event('change', { bubbles: true })); await sleep(80); };
    /* 清單要有假機：關掉再打開攝影機＝重列一次 voCams */
    $('voCam').click(); await sleep(150); $('voCam').click(); await sleep(400);
    R.list = [...$('voCamSel').options].map(o => o.value);
    const S0 = { story: S.story.length };
    const recOnce = async (dev, holdMs, label, budget = 16000) => {   /* 開錄 → 等到 rec 或回 idle → 錄 holdMs → 停 → 等回 idle；回傳每一步 */
      const o = { dev, label }; const t = Date.now(); await pick(dev); $('voRec').click();
      const r1 = await until(() => VO().st === 'rec' || (VO().st === 'idle' && Date.now() - t > 150) ? VO().st : null, budget); o.reach = r1 || VO().st; o.reachMs = Date.now() - t; o.err = VO().err;
      if (o.reach === 'rec') { await sleep(holdMs); const v = $('voCamV'); o.prev = { shown: !v.hidden, w: v.videoWidth, h: v.videoHeight }; $('voRec').click(); }
      else if (o.reach !== 'idle') { o.stuck = true; try { window.ReelVO.stop(); } catch (e) {} }
      const r2 = await until(() => VO().st === 'idle', budget); o.idle = !!r2; o.totalMs = Date.now() - t; o.err2 = VO().err; await sleep(250); o.live = live(); o.camLast = VO().camLast;
      R.steps.push(o); return o;
    };
    /* A：格式不支援 → 自動降級照錄（錄 2.5 秒、存進時間軸） */
    const A = R.A = await recOnce('dji-fmt', 2500, 'A 格式降級', 90000);
    A.retried = F.calls.filter(c => c.dev === 'dji-fmt').map(c => c.res);
    A.ok = A.reach === 'rec' && A.prev && A.prev.w > 0 && A.idle && A.live === 0 && !!A.camLast && S.story.length === S0.story + 1;
    /* B：getUserMedia 不回 → 逾時回閒置＋訊息 */
    const B = R.B = await recOnce('dji-hang', 0, 'B 裝置卡住', 20000);
    B.ok = B.reach === 'idle' && !B.stuck && B.reachMs < 15000 && !!B.err && B.live === 0;
    /* C：沒畫面 → 回閒置＋訊息，不進錄影 */
    const C = R.C = await recOnce('dji-black', 0, 'C 沒畫面', 20000);
    C.ok = C.reach === 'idle' && !C.stuck && !!C.err && C.live === 0;
    /* D：MediaRecorder.stop() 不回 onstop → 停止後仍回閒置 */
    { const st0 = MediaRecorder.prototype.stop; MediaRecorder.prototype.stop = function () { F.stopCalls = (F.stopCalls || 0) + 1; };
      const D = R.D = await recOnce('', 600, 'D 停錄不回', 30000); MediaRecorder.prototype.stop = st0;
      D.ok = D.reach === 'rec' && D.idle && D.totalMs < 25000 && D.live === 0; }
    /* E：切換 20 次（每次開錄／立刻停；混入卡住與沒畫面的機）不卡、沒有殘留 track */
    const seq = ['', 'dji-fmt', '', 'dji-black', 'dji-fmt', '', 'dji-fmt', '', 'dji-fmt', 'dji-hang', '', 'dji-fmt', '', 'dji-fmt', '', 'dji-black', 'dji-fmt', '', 'dji-fmt', ''];
    const E = R.E = { n: 0, bad: [] };
    for (let i = 0; i < seq.length; i++) { const o = await recOnce(seq[i], 120, 'E' + i, 20000); E.n++; const good = o.idle && !o.stuck && o.live === 0 && (seq[i] === 'dji-hang' || seq[i] === 'dji-black' ? o.reach === 'idle' : o.reach === 'rec'); if (!good) E.bad.push(i); }
    E.ok = E.n === 20 && !E.bad.length;
    /* F：最後用正常攝影機錄一段，確認整個口白系統還活著 */
    const Fz = R.F = await recOnce('', 2500, 'F 收尾錄一段', 90000);
    Fz.ok = Fz.reach === 'rec' && Fz.idle && !!Fz.camLast && Fz.live === 0;
    R.calls = F.calls.length;
    R.ok = !!(A.ok && B.ok && C.ok && R.D.ok && E.ok && Fz.ok);
  } catch (e) { R.error = String(e && e.stack || e); }
  R.ms = Date.now() - R.t0; delete R.t0; return R;
})();
