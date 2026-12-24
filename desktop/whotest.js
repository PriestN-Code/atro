// 「人物對應」勾選多位講話者（2026-11-04）自動測試：EDITDESK_CAMTEST=1 時由 main.js 注入（接在換機位測試後面），結果寫進 preview.json 的 camtest.who
// 找一位沒有特寫的講話者，勾到某台特寫機（EDITDESK_WHOTEST="<攝影機檔>:<講話者>" 可指定；預設＝已有人的最後一台）→ 摘要要變「講話者2＋講話者3 特寫」
// → 按「套用」（cam_set → cam_override.py --set 新格式）→ 等重載 → 再開人物對應分頁，勾選與摘要要跟著 project.json；軌道名稱（D.cams label）也要是「講話者2＋講話者3」
(async () => {
  const R = {}; const sleep = ms => new Promise(r => setTimeout(r, ms));
  const read = () => [...document.querySelectorAll('#who .who .cam')].map(c => ({ src: c.querySelector('.fn').textContent, sum: (c.querySelector('.sum') || {}).textContent || null, on: [...c.querySelectorAll('.who-sp input')].filter(x => x.checked).map(x => x.dataset.sp) }));
  const openBin = async () => { const n0 = document.querySelectorAll('#who .who-sp').length; showTab('who'); for (let i = 0; i < 80; i++) { await sleep(500); if (document.querySelector('#who .who-sp') && document.querySelector('#who .who .acts')) break; } await sleep(300); return n0; };
  await openBin();
  R.before = read(); R.nocam_before = ($('whoNoCam') || {}).textContent;
  const spec = String(window.__WHO || ''); let src = spec.includes(':') ? spec.slice(0, spec.lastIndexOf(':')) : ''; let sp = spec.includes(':') ? spec.slice(spec.lastIndexOf(':') + 1) : '';
  const allSp = [...new Set([...document.querySelectorAll('#who .who-sp input')].map(x => x.dataset.sp))];
  if (!sp) sp = allSp.find(s => !R.before.some(c => c.on.includes(s))) || '';
  if (!src) src = (R.before.filter(c => c.sum !== null && c.on.length && !c.on.includes(sp)).pop() || {}).src || '';   /* 預設＝有人的最後一台（1101：A 機＝講話者2） */
  R.target = { src, sp };
  const card = [...document.querySelectorAll('#who .who .cam')].find(c => c.querySelector('.fn').textContent === src);
  const cb = card && [...card.querySelectorAll('.who-sp input')].find(x => x.dataset.sp === sp);
  if (!cb) { R.error = '找不到要勾的講話者／攝影機'; return R; }
  if (!cb.checked) cb.click();
  R.sum_after_click = card.querySelector('.sum').textContent; R.label_on = cb.parentNode.classList.contains('on'); R.nocam_after_click = ($('whoNoCam') || {}).textContent;
  const boots0 = window.__boots || 0, D0 = D; const ok = card.closest('.who').querySelector('.acts .btn.pri'); const st = card.closest('.who').querySelector('.acts .st');
  const mt = async () => { const p = await mpv('get_property', 'time-pos'); if (typeof p === 'number') pos = p; return tlPos(); };   /* 套用後重載：播放頭要停在原位（2026-11-04 S3） */
  await mpv('set_property', 'pause', true); await sleep(400); const tb = await mt(), rb = tlToRec(tb);
  ok.click();
  for (let i = 0; i < 120; i++) { await sleep(500); if (D !== D0 && st.textContent !== '套用中…') break; }   /* boot() 換掉 D 才算重載完（__boots 在 boot 一開始就加） */
  await sleep(1300); { const ta = await mt(), e = recToTlNear(rb); R.pos = { before: tb, after: ta, expect: e, diff: ta == null ? null : Math.round((ta - e) * 1000) / 1000 }; }
  R.apply_msg = st.textContent; R.boots = (window.__boots || 0) - boots0; R.reloaded = D !== D0;
  await sleep(500);
  R.cams_after_apply = D.cams.map(c => [c.key, c.label]);
  R.tracks_after_apply = rowsLayout().filter(r => r.kind === 'v').map(r => r.name);
  await boot(true); await openBin();                                    // 重載後再看一次（設定是從 project.json 讀回來的）
  R.after_reload = read(); R.nocam_after_reload = ($('whoNoCam') || {}).textContent;
  R.cams_after_reload = D.cams.map(c => [c.key, c.label]);
  const want = allSp.filter(s => (R.before.find(c => c.src === src) || { on: [] }).on.concat([sp]).includes(s));   /* 組合名依講話者順序（講話者1＋講話者2），不是勾選順序 */
  const got = R.after_reload.find(c => c.src === src) || {};
  { const RO = R.roles = {}; const cards = [...document.querySelectorAll('#who .who .cam')];   /* who104：每台都有用途切換；主全景標籤；特寫卡改全景＝備用全景＋設為主全景鈕；不按套用（不改專案） */
    RO.n = cards.length; RO.seg = cards.filter(c => c.querySelectorAll('.who-role .btn').length === 5).length;   /* 特寫／全景／素材（B-roll）／續錄／不用 */
    const wideC = cards.filter(c => (c.querySelector('.who-role .btn[aria-pressed="true"]') || {}).dataset?.role === 'wide'); RO.wide = wideC.length; RO.main = cards.filter(c => !c.querySelector('.role.main').hidden).length;
    const cc = cards.find(c => (c.querySelector('.who-role .btn[aria-pressed="true"]') || {}).dataset?.role === 'close');
    if (cc) { cc.querySelector('.who-role .btn[data-role="wide"]').click(); await sleep(200); RO.spare = !!cc.querySelector('.who-note .btn') && getComputedStyle(cc.querySelector('.who-sp')).display === 'none'; cc.querySelector('.who-note .btn').click(); await sleep(200); RO.promoted = !cc.querySelector('.role.main').hidden && cards.filter(c => !c.querySelector('.role.main').hidden).length === 1;
      cc.querySelector('.who-role .btn[data-role="unused"]').click(); await sleep(200); RO.off = cc.classList.contains('off'); RO.mainBack = cards.filter(c => !c.querySelector('.role.main').hidden).length === 1;
      cc.querySelector('.who-role .btn[data-role="broll"]').click(); await sleep(200); RO.broll = cc.querySelector('.who-note').textContent.includes('B-roll') && getComputedStyle(cc.querySelector('.who-sp')).display === 'none';
      cc.querySelector('.who-role .btn[data-role="more"]').click(); await sleep(200); RO.more = !!cc.querySelector('.who-note select') && cc.querySelector('.who-note select').value !== '';
      cc.querySelector('.who-role .btn[data-role="close"]').click(); await sleep(200); RO.back = getComputedStyle(cc.querySelector('.who-sp')).display !== 'none'; }
    { const bks = [...document.querySelectorAll('#who select.who-bk')], nsp = allSp.length; RO.bk = { n: bks.length, opts: bks.map(b => b.options.length) }; RO.bkOk = nsp < 2 ? bks.length === 0 : (bks.length === nsp && bks.every(b => b.options.length === nsp && b.value === '')); }   /* who104 #4：每位講話者一個「這條收音是誰」 */
    RO.ok = RO.bkOk && RO.n > 0 && RO.seg === RO.n && RO.main <= 1 && RO.main === (RO.wide ? 1 : 0) && (!cc || (RO.spare && RO.promoted && RO.off && RO.mainBack && RO.broll && RO.more && RO.back)); }
  R.pass = !!(R.roles.ok && got.on && want.every(s => got.on.includes(s)) && got.sum === want.join('＋') + ' 特寫' && R.pos.diff != null && Math.abs(R.pos.diff) <= 0.15 && R.cams_after_reload.some(([k, l]) => l === want.join('＋')) && R.cams_after_apply.some(([k, l]) => l === want.join('＋')) && R.after_reload.filter(c => c.on.includes(sp)).length === 1);
  { const cards = [...document.querySelectorAll('#who .who .cam')]; const cc = cards.filter(c => (c.querySelector('.who-role .btn[aria-pressed="true"]') || {}).dataset?.role === 'close').pop();   /* who104 截圖：一台改成備用全景（不套用）、捲到卡片 */
    if (cc) { cc.querySelector('.who-role .btn[data-role="wide"]').click(); await sleep(300); } document.documentElement.style.setProperty('--txh', '120px'); document.body.style.setProperty('--txh', '120px'); const g = document.querySelector('.tx') && document.querySelector('.tx').parentNode; if (g) g.style.setProperty('--txh', '120px'); await sleep(300); if (cards[0]) cards[0].scrollIntoView({ block: 'start' }); await sleep(300); }
  { const D_ = R.drift = {}, ask = [{ key: 'AMING', name: 'AMING', ppm: 100, min_per_frame: 6.9, total_s: 0.098, frames: 2.4, chunks: 24 }];   /* who104（作者）：漂移 ≥ 1 格的詢問（EDITDESK_TEST_TASKS 才能注入） */
    const inj = () => window.APP.call('tasks_test', { id: 'flow_drift', kind: 'flow', state: 'notice', stepId: 'sync', patch: { ask, cancel: false } });
    const r0 = await inj(); D_.injected = !!(r0 && !r0.error);
    if (D_.injected) { await sleep(500); const chip = $('taskChip'), pop = () => $('taskPop'); chip.click(); await sleep(400);
      D_.name = ((pop().querySelector('.tk-row.need .tk-nm') || {}).textContent) || ''; D_.q = ((pop().querySelector('.tk-need .tk-nl') || {}).textContent) || '';
      D_.btns = [...pop().querySelectorAll('.tk-ab button')].map(b => b.textContent); D_.rem = !!pop().querySelector('[data-k="remember"]');
      pop().querySelector('[data-k="remember"]').click(); pop().querySelector('.tk-ab [data-k="keep"]').click(); await sleep(1200);
      D_.gone = !pop().querySelector('.tk-ab'); if (pop().hidden === false) chip.click(); await sleep(200);
      D_.ok = D_.name === '影音漂移' && /AMING 攝影機每 6\.9 分鐘偏 1 格，整集最多差 0\.098 秒（約 2\.4 格）/.test(D_.q) && D_.btns.length === 2 && /切成 24 段/.test(D_.btns[0]) && /不切/.test(D_.btns[1]) && D_.rem && D_.gone;
      await inj(); await sleep(400); chip.click(); await sleep(400); } }   /* 再注入一次、清單開著給最後的截圖 */
  return R;
})()
