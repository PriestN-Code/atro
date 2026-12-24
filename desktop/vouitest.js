// voui（2026-11-30）旁白錄音視窗／設定選單／講稿大小 Electron 實測：
// EDITDESK_REELTEST=1 EDITDESK_REELTEST_JS=desktop/vouitest.js EDITDESK_FAKE_MIC=1 EDITDESK_LAYOUT=reel （小安夾具複本）。回傳 JSON 寫進 HOME/logs/reeltest.json 的 reeltest 欄。
// 檢查：① 設定選單沒有直排（每個標籤寬度≥文字、單行、標籤與控制項同一列、攝影機那列也是）② 三段預設切換後行高變化（緊密<標準<寬鬆）、細調字級／行距、舊設定換算
// ③ 錄音／倒數中提詞區加高（字級不變＝多顯示字）、不擋錄音控制、結束回原尺寸。截圖（HOME/logs/reel_*.png）：voui_idle／voui_set／voui_set_cam／voui_rec。
(async () => {
  const R = { ok: false, t0: Date.now() }; window.__reelR = R; const sleep = ms => new Promise(r => setTimeout(r, ms));
  const until = async (fn, ms = 6000) => { const t = Date.now(); while (Date.now() - t < ms) { try { const v = fn(); if (v) return v; } catch (e) {} await sleep(40); } return null; };
  const $ = id => document.getElementById(id), VO = () => window.ReelVO.state();
  const shot = async name => { try { return await window.APP.call('test_shot', { name }); } catch (e) { return String(e); } };
  try {
    const S = await until(() => window.REEL && window.REEL.store && window.REEL.store.data && window.REEL.store, 30000); if (!S) { R.error = 'store 沒載入'; return R; }
    if (!S.story.length && S.data.media.length) { const m = S.data.media.find(x => x.kind === 'video') || S.data.media[0]; S.edit('測試放一段', st => { st.push({ id: 's1', media: m.id, in_s: 0, out_s: Math.min(3, Math.floor(m.dur * 100) / 100), speed: 1, mute: false, crop: { cx: 0.5, cy: 0.5, zoom: 1 }, caption: '測試稿。', note: '', transition: 'cut' }); }); await sleep(300); }
    const lines = []; for (let i = 1; i <= 24; i++) lines.push('第' + i + '句測試講稿，這一句稍微長一點，讓它在面板裡有機會折成兩行來看看。');
    await S.setSettings({ vo_script: lines.join('\n') }, 'voui 測試：講稿'); await sleep(300);
    window.REEL.setDrawer('voice', true); await sleep(700);
    if ($('voCam').getAttribute('aria-pressed') === 'true') { $('voCam').click(); await sleep(200); }
    const lhRatio = () => { const p = $('voPrompt').querySelector('p'), c = getComputedStyle(p); return parseFloat(c.lineHeight) / parseFloat(c.fontSize); };
    const std = () => $('voRows').querySelector('[data-size="std"]'), pick = k => { $('voRows').querySelector('[data-size="' + k + '"]').click(); return sleep(150); };
    await pick('std'); R.shotIdle = await shot('voui_idle');
    /* ① 設定選單（含攝影機列）沒有直排 */
    const pop = {}; R.pop = pop;
    $('voCam').click(); await sleep(300); $('voSet').click(); await sleep(300);
    { const cs = $('voCamSel'); if (cs.options.length < 2) { const o = document.createElement('option'); o.value = 'x'; o.textContent = 'FaceTime HD Camera（內建）— 長名字測試 Logitech BRIO Ultra HD Webcam'; cs.append(o); cs.value = 'x'; } }
    await sleep(100);
    const labs = [...document.querySelectorAll('#voPop .vo-pl')].filter(l => l.offsetParent), rows = [];
    for (const l of labs) { const r = l.getBoundingClientRect(), ctl = l.nextElementSibling.getBoundingClientRect(), lh = parseFloat(getComputedStyle(l).lineHeight) || 18; rows.push({ t: l.textContent, w: Math.round(r.width), sw: l.scrollWidth, h: Math.round(r.height), sameRow: Math.abs((r.top + r.bottom) / 2 - (ctl.top + ctl.bottom) / 2) < 8, oneLine: r.height < lh * 1.6, fits: l.scrollWidth <= l.clientWidth + 1 && r.width >= l.scrollWidth - 1, ctlW: Math.round(ctl.width) }); }
    pop.rows = rows; pop.n = rows.length; pop.camRow = rows.find(x => x.t === $('voCamSel').closest('.vo-pr').querySelector('.vo-pl').textContent);
    pop.popW = Math.round($('voPop').getBoundingClientRect().width); pop.cardW = Math.round($('voCard').getBoundingClientRect().width);
    pop.ok = rows.length >= 10 && rows.every(x => x.fits && x.oneLine && x.sameRow && x.ctlW >= 60) && !!pop.camRow;
    R.shotSetCam = await shot('voui_set_cam');
    /* ② 三段預設：行高變化 */
    const Z = R.size = {};
    await pick('tight'); Z.tight = { lh: lhRatio(), fs: VO().fs, rows: VO().rows, on: $('voRows').querySelector('[data-size="tight"]').getAttribute('aria-checked') };
    await pick('std'); Z.std = { lh: lhRatio(), fs: VO().fs, rows: VO().rows };
    await pick('loose'); Z.loose = { lh: lhRatio(), fs: VO().fs, rows: VO().rows }; R.shotSet = await shot('voui_set');
    Z.lhOrder = Z.tight.lh < Z.std.lh && Z.std.lh < Z.loose.lh; Z.fsOrder = Z.tight.fs < Z.std.fs && Z.std.fs < Z.loose.fs;
    await pick('std');
    { const sl = $('voLh'); sl.value = '2.2'; sl.dispatchEvent(new Event('input')); await sleep(100); Z.lhFine = lhRatio(); Z.stdOffAfterLh = $('voRows').querySelector('[data-size="std"]').getAttribute('aria-checked') === 'false'; }
    { const sf = $('voFs'); sf.value = '30'; sf.dispatchEvent(new Event('input')); await sleep(100); Z.fsFine = VO().fs; Z.fsFineMan = VO().fsMan; }
    await pick('std'); Z.back = { fs: VO().fs, lh: lhRatio(), man: VO().fsMan, on: $('voRows').querySelector('[data-size="std"]').getAttribute('aria-checked') };
    /* 舊設定換算：vo.rows＝3／5 排、沒有 vo.lh／vo.fs → 排數照用、行距 1.65、不細調字級；vo.rows＝4 同標準 */
    { const keep = ['vo.rows', 'vo.lh', 'vo.fs'].map(k => [k, localStorage.getItem('reel.' + k)]); const L = Z.legacy = {};
      for (const n of [3, 4, 5]) { localStorage.setItem('reel.vo.rows', String(n)); localStorage.removeItem('reel.vo.lh'); localStorage.removeItem('reel.vo.fs'); L[n] = window.ReelVO.prefs(); }
      for (const [k, v] of keep) { if (v == null) localStorage.removeItem('reel.' + k); else localStorage.setItem('reel.' + k, v); }
      L.ok = [3, 4, 5].every(n => L[n].rows === n && L[n].lh === 1.65 && L[n].fsMan === 0); }
    Z.ok = Z.lhOrder && Z.fsOrder && Z.tight.on === 'true' && Math.abs(Z.lhFine - 2.2) < 0.02 && Z.stdOffAfterLh && Z.fsFine === 30 && Z.fsFineMan === 30 && Z.back.man === 0 && Z.back.on === 'true' && Math.abs(Z.back.lh - 1.65) < 0.02 && Z.legacy.ok;
    $('voSet').click(); await sleep(150); $('voCam').click(); await sleep(200);
    /* ③ 錄音中提詞區加高 */
    const A = R.rec = {}; const c = $('voCount'); c.value = '0'; c.dispatchEvent(new Event('change', { bubbles: true }));
    S.setTime(0.5); await sleep(300);
    const geo = () => ({ card: $('voCard').offsetHeight, prompt: $('voPrompt').clientHeight, fs: VO().fs, drawer: $('rDrVoice').clientHeight });
    A.idle = geo();
    if (!window.__fakeMic) { A.skip = '沒有 EDITDESK_FAKE_MIC，不錄音'; }
    else {
      $('voRec').click(); const rec = await until(() => VO().st === 'rec', 15000); if (!rec) { R.error = '沒進入錄音：' + VO().err; return R; }
      await sleep(700); A.rec = geo(); A.vis = {}; const dr = $('rDrVoice').getBoundingClientRect();
      for (const id of ['voRec', 'voStat', 'voPz', 'voMt']) { const r = $(id).getBoundingClientRect(); A.vis[id] = r.width > 0 && r.height > 0 && r.top >= dr.top - 1 && r.bottom <= dr.bottom + 1; }
      A.listHidden = !$('voList').offsetParent; R.shotRec = await shot('voui_rec');
      $('voRec').click(); await until(() => VO().st === 'idle', 15000); await sleep(500); A.after = geo();
      A.ok = A.rec.prompt > A.idle.prompt * 1.15 && A.rec.card > A.idle.card && A.rec.fs === A.idle.fs && Object.values(A.vis).every(Boolean) && A.listHidden && A.after.card < A.rec.card && !!$('voList').offsetParent;
    }
    if (A.skip) A.ok = true;
    R.ok = !!(pop.ok && Z.ok && A.ok);
  } catch (e) { R.error = String(e && e.stack || e); }
  return R;
})();
