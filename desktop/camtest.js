// G3 錄影＋錄音（口白加影像）Electron 實測（EDITDESK_REELTEST=1 EDITDESK_REELTEST_JS=desktop/camtest.js EDITDESK_FAKE_MIC=1 EDITDESK_LAYOUT=reel；
// 假相機／假麥克風＝Chromium use-fake-device-for-media-stream）。回傳 JSON 寫進 HOME/logs/reeltest.json 的 reeltest 欄。
// 檢查：旁白面板有攝影機鈕與設定列 → 開啟後預覽出現 → 錄一小段 → 停止 → 存成 mp4（MP4 直錄＝重新封裝；webm＝轉檔）存進 素材/自錄、登記素材庫、放進時間軸（故事）→ 一次復原／重做。
(async () => {
  const R = { ok: false, t0: Date.now(), steps: [] }; window.__reelR = R; const sleep = ms => new Promise(r => setTimeout(r, ms));
  const until = async (fn, ms = 6000) => { const t = Date.now(); while (Date.now() - t < ms) { try { const v = fn(); if (v) return v; } catch (e) {} await sleep(40); } return null; };
  const $ = id => document.getElementById(id);
  try {
    const S = await until(() => window.REEL && window.REEL.store && window.REEL.store.data && window.REEL.store, 30000); if (!S) { R.error = 'store 沒載入'; return R; }
    const VO = () => window.ReelVO.state();
    if (!S.story.length && S.data.media.length) { const m = S.data.media.find(x => x.kind === 'video') || S.data.media[0]; S.edit('測試放一段', st => { st.push({ id: 's1', media: m.id, in_s: 0, out_s: Math.min(3, Math.floor(m.dur * 100) / 100), speed: 1, mute: false, crop: { cx: 0.5, cy: 0.5, zoom: 1 }, caption: '測試稿第一句。', note: '', flags: '', score: null }); }); await sleep(500); }
    R.story0 = S.story.length; R.media0 = S.data.media.length;
    window.REEL.setDrawer('voice', true); await sleep(600);
    if ($('voCam').getAttribute('aria-pressed') === 'true') { $('voCam').click(); await sleep(200); }   /* 偏好存在 localStorage：先回到關閉 */
    const P = R.panel = { camBtn: !!$('voCam'), off: $('voCam') && $('voCam').getAttribute('aria-pressed'), rowsHidden: $('voCamSel').closest('.vo-pr').hidden, camVHidden: $('voCamV').hidden };
    $('voCam').click(); await sleep(300);
    P.on = $('voCam').getAttribute('aria-pressed'); P.cardClass = $('voCard').classList.contains('vo-camon'); P.vo = VO().cam;
    $('voSet').click(); await sleep(200); P.rowsShown = !$('voCamSel').closest('.vo-pr').hidden && !$('voCamRes').closest('.vo-pr').hidden && !$('voCamMir').closest('.vo-pr').hidden; $('voSet').click();
    P.ok = P.camBtn && P.off === 'false' && P.rowsHidden && P.camVHidden && P.on === 'true' && P.cardClass && P.vo === true && P.rowsShown;
    const c = $('voCount'); c.value = '0'; c.dispatchEvent(new Event('change', { bubbles: true }));
    const t0 = 0.5; S.setTime(t0); await sleep(400);
    const nMedia = S.data.media.length, nStory = S.story.length;
    $('voRec').click();
    const rec = await until(() => VO().st === 'rec', 15000); R.recState = VO().st; R.err = VO().err;
    if (!rec) { R.error = '沒進入錄影：' + VO().err; return R; }
    await sleep(1500);
    const v = $('voCamV'); R.preview = { shown: !v.hidden, w: v.videoWidth, h: v.videoHeight, mir: v.classList.contains('mir'), useCam: VO().useCam };
    try { R.shot = await window.APP.call('test_shot', { name: 'g3cam_rec' }); } catch (e) { R.shot = String(e); }
    await sleep(1500 + Math.max(0, (window.__camSec || 0) * 1000 - 4400));   /* cam2：window.__camSec＝錄幾秒（量停錄到可用的時間；預設約 4 秒） */
    R.paused = null; $('voPz').click(); await sleep(600); R.paused = VO().st; $('voPz').click(); await sleep(800);
    $('voRec').click();
    const done = await until(() => VO().st === 'idle' && VO().camLast, 90000);
    if (!done) { R.error = '停止後沒有放進時間軸：st=' + VO().st + ' err=' + VO().err; return R; }
    await sleep(500);
    const id = VO().camLast, clip = S.story.find(x => x.id === id), m = clip && S.data.media.find(x => x.id === clip.media);
    const A = R.result = { storyN: S.story.length, mediaN: S.data.media.length, clip: clip && { in_s: clip.in_s, out_s: clip.out_s }, abs: m && String(m.abs).replace(/^.*[\/\\]素材[\/\\]/, '素材/'), dur: m && m.dur, hasAudio: m && m.has_audio, kind: m && m.kind, size: m && [m.w, m.h], sel: S.sel && S.sel.id, head: +(S.view.t || 0).toFixed(2) };
    A.ok = !!clip && A.storyN === nStory + 1 && A.mediaN === nMedia + 1 && /^素材\/自錄\/cam_\d{8}_\d{6}\.mp4$/.test(A.abs || '') && A.kind === 'video' && A.hasAudio && A.dur > 2.5 && Math.abs((clip.out_s - clip.in_s) - Math.floor(A.dur * 1000) / 1000) < 0.01 && A.sel === id;
    R.strip = { atPlace: !!(m && m.strip) };   /* cam2 (a)：上時間軸時縮圖條還在背景做（不擋）；稍後 stripWatch 就地補上 */
    const T = R.tm = VO().camTm || {}; T.ok = window.__camWebm ? /^transcode/.test(T.mode || '') : T.mode === 'remux';   /* cam2：MP4 直錄＝只重新封裝；__camWebm＝測退路 */
    A.dropNoWav = !(S.data.voice || []).length;   /* 影像模式不另外存 WAV 旁白（聲音就在影像檔裡） */
    S.undo(); await sleep(500); const U = R.undo = { storyN: S.story.length, gone: !S.story.some(x => x.id === id) }; S.redo(); await sleep(500); U.back = S.story.some(x => x.id === id); U.ok = U.gone && U.storyN === nStory && U.back;
    { const t1 = Date.now(); const got = await until(() => { const mm = S.data.media.find(x => x.id === (clip && clip.media)); return mm && mm.strip; }, 120000); R.strip.later = !!got; R.strip.ms = Date.now() - t1; R.strip.ok = !R.strip.atPlace && R.strip.later; }
    R.ok = !!(P.ok && R.preview.shown && R.preview.w > 0 && R.paused === 'pause' && A.ok && A.dropNoWav && U.ok && R.tm.ok && R.strip.ok);
  } catch (e) { R.error = String(e && e.stack || e); }
  R.ms = Date.now() - R.t0; delete R.t0; return R;
})();
