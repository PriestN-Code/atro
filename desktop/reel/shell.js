/* shell.js — Reels 剪輯頁外框（R3）：store、事件匯流排、復原／重做、延遲存檔、快捷鍵、主題、頂列、流程、載入／錯誤／空專案畫面、模組掛載、mock 模式。

   ■ store（傳給每個模組的 mount(el, store)）
     store.data              reel_data 整包（合約見 REEL_BRIEF）；store.data.media[i].used 由外框依故事重算
     store.story             目前故事陣列（直接讀；要改一律 store.edit）
     store.sel               { kind:'story'|'media'|null, id }
     store.view              { mode:'clip'|'story', t:0, playing:false }   t＝目前播放頭，一律是成片（故事）秒（clip、story 模式都一樣；R5／R6 照此）
     store.on(evt, fn) → 回傳取消函式；store.off(evt, fn)；store.emit(evt, x)
       事件：'data'（整包換了）'story'（故事變了，x＝{label}）'select'（x＝sel）'time'（x＝t）'view'（x＝view）'theme'（x＝dark）
             'layout'（區塊大小／收合變了）'media'（x＝{ids}：背景縮圖條做好了，這些素材的 strip／thumb 已就地更新，重畫用；不會換整包）'saved'（x＝{ok,total_s,error}）'overlay'（x＝true 讀取中／錯誤畫面蓋住、false 拿掉）
     store.select(kind, id)  kind＝null 取消選取；kind 'voice'＝旁白（v0.5.21）
     多選（v0.5.21）：store.sel 仍是「主選取」{kind,id}（屬性面板、監視器照用）；store.selIds＝選中的故事片段 id 陣列（單選時就是 [sel.id]）
       store.selectMany(ids, primary)  一次選多段（primary 省略＝最後一段）；store.selected() → 目前選中的故事片段 id（依故事順序）
       事件 'select' 的 x 多帶 ids
     store.edit(label, fn, opts) fn(story) 就地修改（也可回傳新陣列）→ 存復原點、emit('story')、400ms 後呼叫 reel_edit 存檔
                             opts.merge＝'某鍵'：同鍵、800ms 內連續的 edit 合成一個復原點（拖滑桿、拖構圖框用）
     store.undo(); store.redo(); store.canUndo(); store.canRedo()
     store.media(id)         找素材；store.clip(id) 找故事片段；store.index(id) 片段在故事中的位置
     store.total()           故事總長（秒，(out-in)/speed 加總）；store.clipDur(clip)
     store.newId()           新片段 id（'s' + 數字，不重複）
     store.call(cmd, args)   = window.APP.call；mock 模式回假資料
     store.mpv(...cmd)       = call('mpv', { cmd })；mock 模式印 console 並模擬 time-pos／pause／duration
     store.onMpv(fn)         fn(name, value)：mpv 屬性變化（time-pos、pause、duration…），回傳取消函式
     store.monitorRect(r)    R5 用這個回報監視器矩形 {x,y,w,h}（不要直接 call monitor_rect）：外框在讀取中／錯誤畫面時會擋住並送寬 0，畫面恢復後補送最後一次的矩形
     store.setView(patch)    改 view 並 emit('view')；store.setTime(t) 改 view.t 並 emit('time')
     store.act(name, fn)     註冊快捷鍵動作（名稱見 reel.html 檔頭表）；store.run(name, ...args) 執行
     store.toast(msg)        底部提示；store.fmt(s) → '0:12.10'；store.fmtTC(s) → '00:00:12:03'（依 target.fps）
     store.fileUrl(abs)      本機檔路徑 → 可放進 <img src> 的網址；store.MOD（'⌘' 或 'Ctrl+'）、store.MAC、store.mock、store.dark
     store.panel(name, open) name＝'bin'|'insp'，open 省略＝切換；store.panelOpen(name)

   ■ R5 音樂（B-UI）
     store.data.music        音樂陣列（合約見 BRIEF_R5：id、file、rel、name、dur、start_s、in_s、gain_db、mute、beats、downbeats、bpm、beat_state）；載入時保證是陣列
     store.data.beat_grid    { music:'a1'|null, every:2, offset:0 }；載入時保證有
     store.music(id)         找一條音樂；store.beatGrid() → store.data.beat_grid
     store.editMusic(label, fn, opts)  fn(music, beat_grid) 就地修改（也可回傳新的 music 陣列）→ 復原點、emit('music', {label})、400ms 後存檔（reel_edit op 'save' 帶 story＋music＋beat_grid）；opts.merge 同 edit
     store.patchMusic(id, patch, label)  patch 裡值是 undefined 的鍵會被刪掉；寫入不進復原、不存檔的資訊（節拍分析結果 beats／downbeats／bpm／beat_state），也補進所有復原點；emit('music', {label, info:true})
     store.removeMusic(id) → Promise：reel_edit music_remove 後重讀資料
     store.select('music', id)  選中音樂列（屬性面板顯示音樂）
     事件 'music'（x＝{label}）：音樂或節拍格變了（含復原／重做、重讀資料、節拍分析寫回）
     復原／重做：每個復原點同時記 story＋music＋beat_grid，一起還原；只有變了的那邊會 emit（'story' 或 'music'）
     store.setTarget(seconds) → Promise<{ok,target|error}>：送 reel_edit op 'target'，成功後更新 store.data.target、emit('target', target)、重畫長度計
       事件 'target'（x＝target）：目標長度改了（時間軸目標標線跟著重畫）
     store.addMusic(file?) → 選音訊檔並加入（同左欄「音樂」的「加入音樂檔…」）；給 file（絕對路徑）就跳過選檔視窗（拖放音訊檔、測試用）

   ■ v0.5.21 多軌（作者：短片時間軸比照訪談多軌）
     store.data.voice        旁白陣列 [{id, file, name, dur, start_s, in_s, out_s, gain_db, mute, peaks}]（reel/voice.json）；載入時保證是陣列
     store.editVoice(label, fn)  fn(voice) 就地改（或回傳新陣列）→ 跟音樂同一組復原點（snapM 含 voice）、emit('music')、存檔帶 voice
     store.addVoice(file, start_s?) → Promise：reel_edit audio_probe 拿長度 → editVoice 加一段（可復原）
     store.data.main_audio   多機訪談主混音 {file, name, dur} 或 null；media[].cam_offset＝這台攝影機對主混音的 offset（錄音機秒＝素材秒 − offset）
     store.audioSrc(clip)    'main'｜'clip'｜'none'（照片／沒聲音）：片段實際用哪個聲音
     store.tracks()          settings.tracks（orig／main／vo／music 各 {mute, solo}）；store.setTrack(k, patch)：mute 寫回 settings（成片、交棒照這個），solo 只記在記憶體（只管監視器，solob）

   ■ kacha-44 字卡（疊在畫面上的文字卡；reel/cards.json，格式見 core/reel_text.py clean_card）
     store.data.cards        [{id, start_s, dur, text, x, y（字塊中心，1080×1920）, style:{font,size,color,color2,bw,bc,box,box_color,box_alpha,radius,shadow}, fx:{in,out}}]；載入時保證是陣列
     store.editCards(label, fn, opts)  fn(cards) 就地改（或回傳新陣列）→ 跟音樂／旁白同一組復原點（snapM 含 cards）、emit('music')、存檔帶 cards
     store.addCard(presetKey, t?) → 新字卡（預設 3 秒、放在播放頭）並選到；store.card(id)；store.select('card', id)；store.CARD_PRESETS（左欄「字卡」面板的預設樣式）

   ■ A5 V2 以上疊加影像軌（reel/layers.json，格式見 core/reel_layers.py；時間／幾何公式 reel/overlay_gl.js＝window.ReelOverlay）
     store.data.layers       {version, tracks:[{id:'v2'…, hidden, locked}], items:[{id, track, kind:'media', anchor:{clip, off}, start_s, dur, media, source, in_s, speed, mute, gain_db, tf, crop, fade}]}；載入時保證有
     store.editLayers(label, fn, opts)  fn(doc) 就地改 → 跟音樂／字卡同一組復原點（snapM 含 layers）、emit('music')、存檔帶 layers
     store.ovItem(id)、store.ovTracks()（至少一條 V2）、store.ovReanchor(item, start_s)（D2：放開時重新找 anchor＝起點落在的那段 V1）、store.addOverlay(mediaId, t?, track?)
     V1 改了（afterStory）＝依 anchor 重算 start_s；anchor 的片段刪了＝改接到同一時間的那段＋吐司（reel.ov.reanchor）
*/
(function () {
  'use strict';
  const $ = id => document.getElementById(id);
  const MAC = /Mac/.test(navigator.platform), MOD = MAC ? '⌘' : 'Ctrl+';
  const Q = new URLSearchParams(location.search);
  const MOCK = !window.APP;
  const clone = x => JSON.parse(JSON.stringify(x));
  /* nx-79：短片頁讀資料、存故事、改設定都帶上這一頁的專案，換專案的空檔不會讀到／寫進另一個專案 */
  const pcall = (cmd, a) => window.APP.call(cmd, store.data && store.data.proj ? Object.assign({ project: store.data.proj }, a) : a);
  const otherProj = j => !!(j && (j.stale || (store.data && store.data.proj && j.proj && j.proj !== store.data.proj)));   /* 回來的不是這一頁的專案 */
  /* 介面字串表（W11a 起新增／修改的文字集中在這裡；鍵＝用途；註解＝語境／字數上限；組字用 {佔位符}，不拼接切碎句子；1.0 前抽成語言檔） */
  const TX = {
    capToastOn: LC.t('reel.shell.tx.capToastOn'),            // 吐司：按 CC／⇧T 打開監視器字幕（≤12 字）
    capToastOff: LC.t('reel.shell.tx.capToastOff'),           // 吐司：按 CC／⇧T 關掉監視器字幕（≤12 字）
    capBtnLabel: LC.t('reel.shell.tx.capBtnLabel'),                       // ⋯ 選單裡 CC 鈕旁的字（按鈕 ≤6 字）
    capBtnAria: LC.t('reel.shell.tx.capBtnAria'),                    // CC 鈕的無障礙名稱
    capBtnTip: LC.t('reel.shell.tx.capBtnTip'),   // CC 鈕滑過說明；{key}＝快捷鍵
    capBtnTipOff: LC.t('reel.shell.tx.capBtnTipOff'),   // 同上，字幕總開關關著時
    modeAskNote: LC.t('reel.shell.tx.modeAskNote'),
    modeAskTitle: LC.t('reel.shell.tx.modeAskTitle'),            // 第一次開專案的詢問框標題（≤10 字）
    modeAskBody: LC.t('reel.shell.tx.modeAskBody'),   // 詢問框說明（一段）
    modeFull: LC.t('reel.shell.tx.modeFull'),                          // 詢問框按鈕（≤6 字）
    modeSimple: LC.t('reel.shell.tx.modeSimple'),                        // 詢問框按鈕（≤6 字）；頂列切換鈕同字（reel.html #bSimple）
    simpleBtnTip: LC.t('reel.shell.tx.simpleBtnTip'),   // 頂列「簡單」鈕滑過說明
    simpleOnToast: LC.t('reel.shell.tx.simpleOnToast'),   // 吐司：切到簡單（≤16 字）
    simpleOffToast: LC.t('reel.shell.tx.simpleOffToast'),    // 吐司：切到完整（≤16 字）
    gotoUnknown: LC.t('reel.shell.tx.gotoUnknown'),              // reel_goto 錯誤（輸出視窗吐司）；{tile}＝格子鍵
    titleFallback: LC.t('reel.shell.tx.titleFallback'),                 // 頂列標題：專案沒名字時
  };
  const tx = (k, o) => String(TX[k]).replace(/\{(\w+)\}/g, (m, p) => (o && o[p] != null ? o[p] : m));
  const lsGet = k => { try { return localStorage.getItem('reel.' + k); } catch (e) { return null; } };
  const lsSet = (k, v) => { try { localStorage.setItem('reel.' + k, v); } catch (e) {} };

  /* ---------- mock 模式：假的 window.APP ---------- */
  const TH = '/mock/atro/projects/dbg_reel/thumbs/';
  const MOCK_DATA = { name: 'dbg_reel（mock）', proj: '/mock/atro/projects/dbg_reel', mode: 'reel',
    target: { w: 1080, h: 1920, fps: 30, seconds: 20, tolerance: 0.1 },
    media: [
      { id: 'm1', rel: 'clip1_20260821_A7S7590_t120.MP4', abs: '/mock/clip1.MP4', kind: 'video', w: 3840, h: 2160, rot: 0, disp_w: 3840, disp_h: 2160, orient: 'h', fps: 23.976, vfr: false, dur: 20, codec: 'hevc', has_audio: true, size_mb: 180, group: '（根目錄）', created: '2026-08-21T10:00:00', thumb: TH + 'cand_01.png', strip: null, proxy: null,
        windows: [{ t: 2.5, dur: 3, score: 7.5, decision: 'include', flags: '說話需複核', note: '兩人坐在桌前使用筆電，背景是招牌。', bbox: [300, 200, 700, 900] }, { t: 10.5, dur: 3, score: 8, decision: 'include', flags: '說話需複核', note: '兩人坐在桌前，背景招牌。', bbox: null }], speech: 'DNA的資料 我是就可以 針對你然後就調高', used: false },
      { id: 'm2', rel: 'clip2_20260821_FX3_A7734_t300.MP4', abs: '/mock/clip2.MP4', kind: 'video', w: 3840, h: 2160, rot: 0, disp_w: 3840, disp_h: 2160, orient: 'h', fps: 23.976, vfr: false, dur: 20, codec: 'hevc', has_audio: true, size_mb: 175, group: '（根目錄）', created: '2026-08-21T10:05:00', thumb: TH + 'cand_05.png', strip: null, proxy: null,
        windows: [{ t: 2.5, dur: 3, score: 9, decision: 'include', flags: '人臉|說話需複核', note: '女性對著麥克風說話並微笑。', bbox: [420, 120, 640, 560] }], speech: '好 所以就有這六千人', used: false },
      { id: 'm3', rel: '手機/IMG_0012.MOV', abs: '/mock/IMG_0012.MOV', kind: 'video', w: 1920, h: 1080, rot: 90, disp_w: 1080, disp_h: 1920, orient: 'v', fps: 59.94, vfr: true, dur: 14.2, codec: 'hevc', has_audio: true, size_mb: 42, group: '手機', created: '2026-08-21T12:00:00', thumb: TH + 'cand_08.png', strip: null, proxy: null, windows: [], speech: '', used: false },
      { id: 'm4', rel: '手機/IMG_0013.HEIC', abs: '/mock/IMG_0013.HEIC', kind: 'image', w: 3024, h: 3024, rot: 0, disp_w: 3024, disp_h: 3024, orient: 'sq', fps: 0, vfr: false, dur: 0, codec: 'heic', has_audio: false, size_mb: 2.1, group: '手機', created: '2026-08-21T12:01:00', thumb: TH + 'cand_10.png', strip: null, proxy: null, windows: [], speech: '', used: false }],
    story: [
      { id: 's1', media: 'm1', in_s: 2.5, out_s: 4.5, speed: 1, mute: false, crop: { cx: 0.5, cy: 0.5, zoom: 1 }, caption: '', note: '兩人坐在桌前', flags: '說話需複核', score: 7.5 },
      { id: 's2', media: 'm2', in_s: 2.5, out_s: 5.5, speed: 1, mute: false, crop: { cx: 0.53, cy: 0.5, zoom: 1.2 }, caption: '', note: '女性說話微笑', flags: '人臉|說話需複核', score: 9 },
      { id: 's3', media: 'm3', in_s: 1, out_s: 4, speed: 1, mute: false, crop: { cx: 0.5, cy: 0.5, zoom: 1 }, caption: '', note: '', flags: '', score: null },
      { id: 's4', media: 'm1', in_s: 10.5, out_s: 13, speed: 1.5, mute: true, crop: { cx: 0.4, cy: 0.5, zoom: 1 }, caption: '', note: '', flags: '', score: 8 }],
    warnings: ['（mock）IMG_0012.MOV 是 VFR，整支影片會轉成 30fps'], pipeline: { windows: true, select: true, speech: true, draft: true } };
  const MOCK_FLOW = { steps: [{ id: 'rescan', name: '重新掃描素材', kind: 'button', button: '重新掃描素材' }, { id: 'windows', name: '候選片段' }, { id: 'select', name: '亮點挑選' }, { id: 'speech', name: '說話偵測' }, { id: 'decide', name: '亮點評分' }, { id: 'pacing', name: '節奏段數' }, { id: 'framing', name: '重構圖', kind: 'setting' }, { id: 'captions', name: '自動字幕', kind: 'manual' }] };
  const mock = { data: null, mpv: { path: null, pos: 0, pause: true, speed: 1, dur: 0, timer: null, props: {} }, listeners: {}, run: { steps: { windows: { state: 'done', seconds: 12 }, select: { state: 'done', seconds: 40 } } } };
  function xhrJson(url) { return new Promise((res, rej) => { const x = new XMLHttpRequest(); x.open('GET', url); x.onload = () => { if (x.status && x.status !== 200) return rej(new Error('HTTP ' + x.status)); try { res(JSON.parse(x.responseText)); } catch (e) { rej(e); } }; x.onerror = () => rej(new Error(LC.t('reel.shell.c.onerror.01', { url: url + '' }))); x.send(); }); }
  function mockEmit(name, v) { for (const f of (mock.listeners['mpv:prop'] || [])) try { f(name, v); } catch (e) { console.error(e); } }
  function mockMpv(cmd) {
    const m = mock.mpv; const [c, ...a] = cmd; console.log('[mock mpv]', cmd.map(x => typeof x === 'string' && x.length > 80 ? x.slice(0, 80) + '…' : x).join(' '));
    const tick = () => { clearInterval(m.timer); m.timer = null; if (!m.pause && m.path) m.timer = setInterval(() => { m.pos = Math.min(m.dur, m.pos + 0.05 * m.speed); mockEmit('time-pos', m.pos); if (m.pos >= m.dur) { m.pause = true; mockEmit('pause', true); tick(); } }, 50); };
    if (c === 'loadfile') { m.path = a[0]; const opt = String(a[3] || a[2] || ''); const st = /start=([\d.]+)/.exec(opt); m.pos = st ? +st[1] : 0; if (/pause=yes/.test(opt)) m.pause = true; else if (/pause=no/.test(opt)) m.pause = false;
      const md = mock.data && mock.data.media.find(x => x.abs === m.path || x.proxy === m.path); m.dur = md && md.dur ? md.dur : (mock.data && mock.data.story ? mock.data.story.reduce((s, x) => s + (x.out_s - x.in_s) / (x.speed || 1), 0) : 20) || 20;
      setTimeout(() => { mockEmit('duration', m.dur); mockEmit('time-pos', m.pos); mockEmit('pause', m.pause); }, 30); tick(); return { ok: true }; }
    if (c === 'seek') { const v = +a[0]; m.pos = Math.max(0, Math.min(m.dur, /absolute/.test(a[1] || '') ? v : m.pos + v)); mockEmit('time-pos', m.pos); return { ok: true }; }
    if (c === 'frame-step' || c === 'frame-back-step') { m.pause = true; m.pos = Math.max(0, Math.min(m.dur, m.pos + (c === 'frame-step' ? 1 : -1) / 30)); mockEmit('pause', true); mockEmit('time-pos', m.pos); tick(); return { ok: true }; }
    if (c === 'cycle' && a[0] === 'pause') { m.pause = !m.pause; mockEmit('pause', m.pause); tick(); return { ok: true }; }
    if (c === 'set_property' || c === 'set') { const [k, v] = a; if (k === 'pause') { m.pause = v === true || v === 'yes'; mockEmit('pause', m.pause); tick(); } else if (k === 'speed') { m.speed = +v || 1; mockEmit('speed', m.speed); } else if (k === 'time-pos') { m.pos = +v; mockEmit('time-pos', m.pos); } else m.props[k] = v; return { ok: true }; }
    if (c === 'get_property') { const k = a[0]; return k === 'time-pos' ? m.pos : k === 'pause' ? m.pause : k === 'duration' ? m.dur : k === 'speed' ? m.speed : k === 'path' ? m.path : k === 'track-list' ? [] : (m.props[k] ?? null); }
    return { ok: true };
  }
  function mockValidate(story) {
    const D = mock.data; const errs = [];
    for (const s of story) { const m = D.media.find(x => x.id === s.media); if (!m) { errs.push(LC.t('reel.shell.c.mockValidate.01', { id: s.id + '', media: s.media + '' })); continue; }
      if (!(s.in_s < s.out_s)) errs.push(LC.t('reel.shell.c.mockValidate.02', { id: s.id + '' })); if (m.kind === 'video' && m.dur && s.out_s > m.dur + 1e-3) errs.push(LC.t('reel.shell.c.mockValidate.03', { id: s.id + '' }));
      const c = s.crop || {}; if (!(c.zoom >= 1) || !(c.cx >= 0 && c.cx <= 1) || !(c.cy >= 0 && c.cy <= 1)) errs.push(LC.t('reel.shell.c.mockValidate.04', { id: s.id + '' })); }
    return errs;
  }
  async function mockCall(cmd, a) {
    a = a || {};
    if (cmd === 'mpv') return mockMpv(a.cmd || []);
    if (cmd === 'monitor_rect') { console.log('[mock monitor_rect]', a.w > 0 ? Math.round(a.x) + ',' + Math.round(a.y) + ' ' + Math.round(a.w) + '×' + Math.round(a.h) : LC.t('reel.shell.s.mockCall.01')); return { ok: true }; }
    if (cmd === 'reel_data') {
      const st = Q.get('state');
      await new Promise(r => setTimeout(r, st === 'loading' ? 1e9 : 250));
      if (st === 'error') return { error: LC.t('reel.shell.s.mockCall.02') };
      if (!mock.data || (a.reload && !mock.keep)) { try { mock.data = await xhrJson(Q.get('data') || 'reel/sample_data.json'); console.log('[mock] 讀到 ' + (Q.get('data') || 'reel/sample_data.json')); } catch (e) { console.log('[mock] 讀不到 sample_data.json，用內建 MOCK_DATA：', e.message); mock.data = clone(MOCK_DATA); } }
      if (st === 'empty') return Object.assign(clone(mock.data), { media: [], story: [] });
      if (Q.get('strips') && (mock.stripCalls = (mock.stripCalls || 0) + 1) <= +Q.get('strips')) { const d = clone(mock.data); for (const m of d.media) m.strip = null; d.warnings = (d.warnings || []).concat(LC.t('reel.shell.c.mockCall.01', { length: d.media.length + '' })); return d; }   /* ?strips=N：前 N 次假裝縮圖條還在背景產生 */
      return clone(mock.data);
    }
    if (cmd === 'reel_edit' && a.op && a.op !== 'save') return mockMusicOp(a);
    if (cmd === 'reel_asr') { await new Promise(r => setTimeout(r, 900)); const ids = a.ids && a.ids.length ? a.ids : (a.story || mock.data.story).map(s => s.id); const caps = {}; for (const s of (a.story || mock.data.story)) { if (!ids.includes(s.id)) continue; const L = s.out_s - s.in_s; caps[s.id] = [{ t0: s.in_s + 0.1, t1: s.in_s + L / 2, text: LC.t('reel.shell.c.mockCall.02', { id: s.id + '' }) }, { t0: s.in_s + L / 2, t1: s.out_s - 0.1, text: LC.t('reel.shell.s.mockCall.03') }]; } return { ok: true, captions: caps, skipped: [], cached: 0, ms: 900 }; }
    if (cmd === 'reel_beats') return mockBeats(a);
    if (cmd === 'reel_bintags') {   /* W7 素材分類（mock）：照素材順序假地點兩群＋一群沒座標、人臉數輪替、場景看 VLM 描述有沒有「室內／街」 */
      await new Promise(r => setTimeout(r, 300)); const ms = (mock.data.media || []).filter(m => m.kind !== 'audio'); mock.tagNames = mock.tagNames || {};
      if (a.rename) mock.tagNames[a.rename.kind + ':' + a.rename.id] = a.rename.name;
      if (a.rename && a.rename.kind === 'custom' && mock.custom) for (const d of mock.custom.dims) if (d.id === a.rename.dim) for (const g of d.groups) if (g.id === a.rename.id && a.rename.name) g.label = a.rename.name;
      if (a.custom) { if (a.custom.clear) mock.custom = null; else window.__mockBinCustom(a.custom.dims, a.custom.active); return { ok: true }; }
      const FB = ['none', 'one', 'two', 'many'], out = {};
      ms.forEach((m, i) => { const tx = (m.windows || []).map(w => w.note || '').join(' '); out[m.id] = { date: i % 2 ? 't_pm' : 't_am', place: i % 3 === 2 ? 'nogps' : 'g' + (i % 3), people: i % 2 ? ['p1'] : [], faces: FB[i % 4], scene: !tx ? ['none'] : /街|城市/.test(tx) ? ['street'] : /室內|錄音|房/.test(tx) ? ['indoor'] : ['other'] }; });
      const cnt = (f) => Object.values(out).filter(f).length, nm = (k, id, d) => mock.tagNames[k + ':' + id] || d;
      const gr = (k, list) => list.map(([id, lab, f, x]) => Object.assign({ id, label: nm(k, id, lab), n: cnt(f) }, x || {})).filter(g => g.n);
      return { ok: true, media: out, groups: {
        person: gr('person', [['p1', LC.t('reel.shell.s.mockCall.04'), v => v.people.includes('p1')]].concat(FB.map((b, i) => ['f_' + b, [LC.t('reel.shell.s.mockCall.05'), LC.t('reel.shell.s.mockCall.06'), LC.t('reel.shell.s.mockCall.07'), LC.t('reel.shell.s.mockCall.08')][i], v => v.faces === b]))),
        scene: gr('scene', [['indoor', LC.t('reel.shell.s.mockCall.09'), v => v.scene.includes('indoor')], ['street', LC.t('reel.shell.s.mockCall.10'), v => v.scene.includes('street')], ['other', LC.t('reel.shell.s.mockCall.11'), v => v.scene.includes('other')], ['none', LC.t('reel.shell.s.mockCall.12'), v => v.scene.includes('none')]]),
        place: gr('place', [['g0', LC.t('reel.shell.s.mockCall.13'), v => v.place === 'g0', { sub: '25.0330, 121.5654' }], ['g1', LC.t('reel.shell.s.mockCall.14'), v => v.place === 'g1', { sub: '24.1477, 120.6736' }], ['nogps', LC.t('reel.shell.s.mockCall.15'), v => v.place === 'nogps', { fixed: true }]]),
        date: gr('date', [['t_am', LC.t('reel.shell.s.mockCall.16'), v => v.date === 't_am', { range: '09:10–10:40' }], ['t_pm', LC.t('reel.shell.s.mockCall.17'), v => v.date === 't_pm', { range: '14:02–16:40' }]]) }, custom: mockCustom(ms) };
    }
    if (cmd === 'bin_ai') { if (a.check) return { ok: true, avail: Q.get('noai') ? false : true, why: Q.get('noai') ? LC.t('reel.shell.s.mockCall.18') : '' }; mock.binAiAsk = (mock.binAiAsk || 0) + 1; console.log('[mock bin_ai] 幫我分類素材');
      setTimeout(() => { const ids = (mock.data.media || []).filter(m => m.kind !== 'audio').map(m => m.id), h = Math.ceil(ids.length / 2); window.__mockBinCustom([{ id: 'loc', label: LC.t('reel.shell.s.mockCall.19'), groups: [{ id: 'c1', label: LC.t('reel.shell.s.mockCall.20'), media: ids.slice(0, h) }, { id: 'c2', label: LC.t('reel.shell.s.mockCall.21'), media: ids.slice(h) }] }], 'loc'); }, 600);   /* 同假 CLI：讀摘要後寫回兩類 */
      return { ok: true }; }   /* bin 任務：〔AI分類〕 */
    if (cmd === 'preset_get' || cmd === 'preset_set' || cmd === 'preset_del') {   /* G5「我的」預設（mock：localStorage） */
      let P = {}; try { P = JSON.parse(localStorage.getItem('mock.presets') || '{}'); } catch (e) {} const k = a.kind || 'color'; P[k] = P[k] || [];
      if (cmd === 'preset_set') P[k].push({ id: Date.now().toString(36), name: a.name, data: a.data }); if (cmd === 'preset_del') P[k] = P[k].filter(x => x.id !== a.id);
      try { localStorage.setItem('mock.presets', JSON.stringify(P)); } catch (e) {} return { ok: true, presets: { [k]: P[k] } }; }
    if (cmd === 'color_thumbs') return { ok: false, error: 'mock' };
    if (cmd === 'lib_get' || cmd === 'lib_set') {   /* B-2 收藏／最近（mock：存在 localStorage，模擬跨專案的使用者設定） */
      let L = {}; try { L = JSON.parse(localStorage.getItem('mock.lib') || '{}'); } catch (e) {} L.fav = L.fav || {}; L.recent = L.recent || {};
      const k = a.kind || 'bin';
      if (cmd === 'lib_set') { if (a.fav != null) { L.fav[k] = (L.fav[k] || []).filter(x => x !== a.key); if (a.fav) L.fav[k].push(a.key); } if (a.recent) L.recent[k] = [a.key].concat((L.recent[k] || []).filter(x => x !== a.key)).slice(0, 30); try { localStorage.setItem('mock.lib', JSON.stringify(L)); } catch (e) {} }
      const it = x => ({ key: x, name: String(x).split('/').pop(), exists: true });
      return { ok: true, fav: { [k]: (L.fav[k] || []).map(it) }, recent: { [k]: (L.recent[k] || []).map(it) } };
    }
    if (cmd === 'reel_skin') { await new Promise(r => setTimeout(r, 300)); const cl = {}; for (const c of (mock.data.story || [])) cl[c.id] = { faces: 1, engine: 'mock', moving: false, note: '' }; return { ok: true, glsl: '', rows: {}, clips: cl, loaded: false, noFx: true }; }   /* 磨皮 BETA：瀏覽器預覽沒有 mpv */
    if (cmd === 'reel_faces') { await new Promise(r => setTimeout(r, 1200)); const m = (mock.data.media || []).find(x => x.id === a.media); return { ok: true, engine: 'vision', faces: m ? { [m.id]: [{ t: 0, box: [0.42, 0.25, 0.55, 0.48], score: 0.9 }] } : {} }; }   // mock：假臉（B-FACE 建議）
    if (cmd === 'pick') { const f = Q.get('pick') || LC.t('reel.shell.s.mockCall.22'); console.log('[mock pick]', a, '→', f); return { path: f }; }
    if (cmd === 'reel_edit') { await new Promise(r => setTimeout(r, Q.get('nosave') ? 0 : 120)); if (a.music) { mock.data.music = (mock.data.music || []).map(m => Object.assign(m, a.music.find(x => x.id === m.id) || {})); mock.data.beat_grid = clone(a.beat_grid); console.log('[mock reel_edit] 音樂 ' + a.music.length + ' 條、節拍格 ' + JSON.stringify(a.beat_grid)); }
      const errs = mockValidate(a.story || []); if (errs.length) return { ok: false, error: errs.join('；') };
      mock.data.story = clone(a.story); console.log('[mock reel_edit] 存了 ' + a.story.length + ' 段'); return { ok: true, story: clone(a.story), total_s: a.story.reduce((s, x) => s + (x.out_s - x.in_s) / (x.speed || 1), 0) }; }
    if (cmd === 'flow_info') return clone(MOCK_FLOW);
    if (cmd === 'run_state') return clone(mock.run);
    if (cmd === 'run_step') { console.log('[mock run_step]', a); const ids = MOCK_FLOW.steps.map(s => s.id); const from = a.action === 'from' ? ids.indexOf(a.step) : -1; const list = a.action === 'only' ? [a.step] : from >= 0 ? ids.slice(from).filter(i => !['framing', 'captions', 'rescan'].includes(i)) : [];
      let i = 0; const next = () => { if (i > 0) mock.run.steps[list[i - 1]] = { state: 'done', seconds: 2 }; if (i < list.length) { mock.run.steps[list[i]] = { state: 'running', elapsed_s: 0 }; i++; setTimeout(next, 1500); } }; next(); return { ok: true }; }
    if (cmd === 'skin_get') return Q.get('skin') === '1';
    if (cmd === 'theme_get') return Q.get('theme') || (Q.get('dark') === '1' ? 'black' : Q.get('dark') === '0' ? 'dark' : 'dark');   // ?theme=hardware|dark|black；舊 ?dark=1＝black、?dark=0＝dark，都沒帶＝hardware（預設）
    if (cmd === 'music_used') return { items: [] };
    if (cmd === 'vo_save') { mock.voN = (mock.voN || 0) + 1; return { ok: true, file: '/mock/reel/voice/vo_mock_' + mock.voN + '.wav', bytes: a && a.data ? a.data.length : 0 }; }   /* vo：mock 模式也能看錄完的樣子 */
    if (cmd === 'reel_render') { await new Promise(r => setTimeout(r, 800)); return { ok: true, file: '/mock/reel_preview.mp4', seconds: store.total() }; }
    console.log('[mock call]', cmd, a); return { ok: true, mock: true };
  }
  /* mock：reel_edit 的 target／music_add／music_remove、reel_beats（假節拍：照檔名裡的 NNNbpm，沒有就 120） */
  async function mockMusicOp(a) {
    await new Promise(r => setTimeout(r, 150)); const D = mock.data; D.music = D.music || []; mock.keep = true;   /* 改過就不要再從 sample_data.json 重讀（模擬後端已存） */
    if (a.op === 'loudness') return { ok: true, op: 'loudness', integrated: -14.1, true_peak: -2.0, lra: 3.2, max_short: -11.8, max_short_t: 12.4, target: -14, target_tp: -1.5, pass: true, pass_i: true, pass_tp: true, took_ms: 150, mode: 'final', pre_norm: -19.3, has_music: true, errors: [], warnings: [] };
    if (a.op === 'audio_probe') { const nm = String(a.file || '').split('/').pop(); return { ok: true, op: 'audio_probe', file: a.file, name: nm.replace(/\.[^.]+$/, ''), rel: nm, dur: 6.5 }; }
    if (a.op === 'target') { const v = +a.seconds; if (!(v >= 3 && v <= 180)) return { ok: false, error: LC.t('reel.shell.s.mockMusicOp.01') }; D.target = Object.assign({}, D.target, { seconds: v }); console.log('[mock reel_edit] target', v); return { ok: true, target: clone(D.target) }; }
    if (a.op === 'music_add') { if (!/\.(mp3|wav|m4a|aac|aiff?|flac|ogg|opus|caf|mp4|mov)$/i.test(a.file || '')) return { ok: false, error: LC.t('reel.shell.c.mockMusicOp.01', { file: a.file + '' }) }; let n = 1; while (D.music.some(m => m.id === 'a' + n)) n++;
      const nm = String(a.file).split('/').pop(); const m = { id: 'a' + n, file: a.file, rel: nm, name: nm.replace(/\.[^.]+$/, ''), dur: 62.4, start_s: 0, in_s: 0, gain_db: 0, mute: false, beats: [], downbeats: [], bpm: null, beat_state: 'none' }; D.music.push(m); console.log('[mock reel_edit] music_add', m.id); return { ok: true, music: clone(m) }; }
    if (a.op === 'settings') { if (!a.settings || typeof a.settings !== 'object') return { ok: false, error: LC.t('reel.shell.s.mockMusicOp.02') }; D.settings = mergeDeep(D.settings || {}, clone(a.settings)); console.log('[mock reel_edit] settings', JSON.stringify(a.settings)); return { ok: true, settings: mergeDeep(clone(SET_DEF), clone(D.settings)) }; }
    if (a.op === 'music_remove') { const i = D.music.findIndex(m => m.id === a.id); if (i < 0) return { ok: false, error: LC.t('reel.shell.c.mockMusicOp.02', { id: a.id + '' }) }; D.music.splice(i, 1); if (D.beat_grid && D.beat_grid.music === a.id) D.beat_grid.music = null; return { ok: true }; }
    return { ok: false, error: LC.t('reel.shell.c.mockMusicOp.03', { op: a.op + '' }) };
  }
  /* bin 任務 mock：AI 自訂分類（mock.custom＝bin_tags.py --custom 正規化後的樣子）；window.__mockBinCustom(dims, active)＝模擬 AI 寫回 → 推 reel:progress {kind:'tags', state:'custom'} */
  function mockCustom(ms) {
    const c = mock.custom; if (!c) return null; const ids = ms.map(m => m.id), seen = new Set(c.seen || ids);
    return { active: c.active, at: 'mock', new: ids.filter(x => !seen.has(x)), dims: c.dims.map(d => { const inn = new Set(); const gs = d.groups.map(g => { const md = g.media.filter(x => ids.includes(x)); md.forEach(x => inn.add(x)); return { id: g.id, label: g.label, n: md.length, media: md }; }).filter(g => g.n);
      const rest = ids.filter(x => !inn.has(x)); if (rest.length) gs.unshift({ id: '_new', label: LC.t('reel.shell.s.mockCall.12'), n: rest.length, media: rest, fixed: true }); return { id: d.id, label: d.label, groups: gs }; }) };
  }
  if (MOCK) window.__mockBinCustom = (dims, active, seen) => { mock.custom = dims ? { dims, active: active || dims[0].id, seen } : null; for (const f of (mock.listeners['reel:progress'] || [])) f({ kind: 'tags', state: 'custom' }); };
  async function mockBeats(a) {
    await new Promise(r => setTimeout(r, Q.get('beatfail') ? 300 : 1200));
    if (Q.get('beatfail')) return { ok: false, error: LC.t('reel.shell.s.mockBeats.01') };
    const m = (mock.data.music || []).find(x => x.file === a.file); const dur = (m && m.dur) || 60; const bm = /(\d{2,3})\s*bpm/i.exec(a.file || ''); const bpm = bm ? +bm[1] : 120;
    const beats = []; for (let t = 0.35; t < dur; t += 60 / bpm) beats.push(Math.round(t * 1000) / 1000);
    return { ok: true, bpm, beats, downbeats: beats.filter((_, i) => i % 4 === 0), dur, cached: !!(m && m.beat_state === 'done') };
  }
  if (MOCK) window.APP = { mock: true, call: mockCall, on: (ev, fn) => { (mock.listeners[ev] = mock.listeners[ev] || []).push(fn); }, pathOf: f => f && f.name };

  /* ---------- 事件匯流排 ---------- */
  const L = {};
  function on(ev, fn) { (L[ev] = L[ev] || []).push(fn); return () => off(ev, fn); }
  function off(ev, fn) { const a = L[ev]; if (a) { const i = a.indexOf(fn); if (i >= 0) a.splice(i, 1); } }
  function emit(ev, x) { for (const f of (L[ev] || []).slice()) { try { f(x); } catch (e) { console.error('[reel] 事件 ' + ev + ' 的處理出錯', e); } } }

  /* ---------- store ---------- */
  const ACTS = {};
  let AI_LOCK = false, aiLockEl = null, aiLockT = 0, aiPtr = [innerWidth / 2, innerHeight / 2];   /* A8 S8：編輯鎖（回合中）＋L9 提示 */
  function aiLockTip() {
    const TS = window.TLSHARED; if (!aiLockEl) { aiLockEl = document.createElement('div'); aiLockEl.id = 'aiLockTip'; aiLockEl.dataset.layer = 'tooltip'; aiLockEl.setAttribute('role', 'status'); aiLockEl.style.cssText = 'position:fixed;left:0;top:0;pointer-events:none;max-width:min(320px,60vw);padding:4px 10px;border-radius:12px;border:1px solid var(--line2);background:var(--pop);color:var(--ink);box-shadow:var(--shadow);font:13px/1.5 "Noto Sans TC",system-ui,sans-serif;white-space:nowrap'; document.body.append(aiLockEl); }
    aiLockEl.textContent = LC.t('aistage.lock.tip'); aiLockEl.hidden = false; aiLockEl.style.display = 'block'; if (TS && TS.placeFloating) TS.placeFloating(aiLockEl, { x: aiPtr[0] + 10, y: aiPtr[1] + 10 }, { prefer: 'below', gap: 6 });
    clearTimeout(aiLockT); aiLockT = setTimeout(() => { if (aiLockEl) aiLockEl.style.display = 'none'; }, 1800);
  }
  addEventListener('pointermove', e => { aiPtr = [e.clientX, e.clientY]; }, { passive: true, capture: true });
  const H = { undo: [], redo: [], mergeKey: null, mergeAt: 0, depth: 50 };   /* depth＝復原次數（專案設定「系統設定」1～50，S.undo_depth；window.setUndoDepth），復原與重做堆疊同一上限 */
  function capH() { while (H.undo.length > H.depth) H.undo.shift(); while (H.redo.length > H.depth) H.redo.shift(); }
  window.setUndoDepth = n => { n = Math.round(Number(n)); if (n >= 1 && n <= 50) { H.depth = n; capH(); } };
  const DEF_GRID = () => ({ music: null, every: 2, offset: 0 });
  const musicArr = () => (store.data && Array.isArray(store.data.music)) ? store.data.music : [];
  const voiceArr = () => (store.data && Array.isArray(store.data.voice)) ? store.data.voice : [];
  const cardArr = () => (store.data && Array.isArray(store.data.cards)) ? store.data.cards : [];   /* kacha-44 字卡 */
  const LAY_DEF = () => ({ version: 1, tracks: [], items: [] });
  const layDoc = () => { if (!store.data) return LAY_DEF(); const d = store.data.layers; if (!d || typeof d !== 'object' || !Array.isArray(d.items)) store.data.layers = Object.assign(LAY_DEF(), d && typeof d === 'object' ? d : {}, { items: d && Array.isArray(d.items) ? d.items : [] }); if (!Array.isArray(store.data.layers.tracks)) store.data.layers.tracks = []; return store.data.layers; };   /* A5 疊加影像軌 */
  const capSt = () => clone((((store.data && store.data.settings) || {}).captions || {}).style || {});   /* 全域字幕樣式（拖曳字幕位置可復原，2026-11-08） */
  const capTrOn = () => (((store.data && store.data.settings) || {}).captions || {}).tr === true;   /* B3：翻譯英文內容開關（settings.captions.tr） */
  const audSt = () => clone((store.data && store.settings().audio) || {});   /* W4（#31）：整支影片的聲音設定（人聲閃避、響度標準化、音樂淡入）進復原 */
  function snapM() { return { ml: clone((store.data && store.settings().media_log) || {}), music: clone(musicArr()), beat_grid: clone((store.data && store.data.beat_grid) || DEF_GRID()), voice: clone(voiceArr()), cards: clone(cardArr()), layers: clone(store.data ? layDoc() : LAY_DEF()), cap: capSt(), ctr: capTrOn(), aud: audSt(), rng: clone(store.range()), vos: String((store.data && store.settings().vo_script) || '') }; }   /* rv89：旁白講稿（vo_script）也進復原點 */
  function snapAll(label) { return Object.assign({ label, story: clone(store.story) }, snapM()); }
  /* 還原一個復原點：story／music 各自比對，有變才 emit */
  function restore(h, label, how) {
    const sChanged = JSON.stringify(h.story) !== JSON.stringify(store.story);
    const mChanged = h.music && store.data && (JSON.stringify(h.music) !== JSON.stringify(musicArr()) || JSON.stringify(h.beat_grid) !== JSON.stringify(store.data.beat_grid) || (h.voice && JSON.stringify(h.voice) !== JSON.stringify(voiceArr())) || (h.cards && JSON.stringify(h.cards) !== JSON.stringify(cardArr())) || (h.layers && JSON.stringify(h.layers) !== JSON.stringify(layDoc())));
    store.story = h.story;
    if (h.cap && store.data && JSON.stringify(h.cap) !== JSON.stringify(capSt())) { const s0 = store.data.settings = store.data.settings || {}; s0.captions = s0.captions || {}; s0.captions.style = clone(h.cap); store.setSettings({ captions: { style: clone(h.cap) } }, label); }
    if (h.ctr != null && store.data && h.ctr !== capTrOn()) store.setSettings({ captions: { tr: h.ctr } }, label);   /* B3：字幕翻譯開關也進復原 */
    if (h.aud && store.data && JSON.stringify(h.aud) !== JSON.stringify(audSt())) store.setSettings({ audio: clone(h.aud) }, label);
    if (h.rng !== undefined && store.data && JSON.stringify(h.rng) !== JSON.stringify(store.range())) store.setSettings({ range: h.rng || { in_s: null, out_s: null } }, label);   /* 輸出範圍（I／O）也進復原 */
    if (h.ml && store.data) { const cur = store.settings().media_log || {}, o = {}; for (const k of new Set(Object.keys(h.ml).concat(Object.keys(cur)))) if (JSON.stringify(h.ml[k]) !== JSON.stringify(cur[k])) o[k] = h.ml[k] || { lut: '', on: false }; if (Object.keys(o).length) store.setSettings({ media_log: o }, label); }   /* colorfix 🟡3：Log 還原也進復原（被移除的 key 補 {lut:'',on:false}） */
    if (h.vos != null && store.data && h.vos !== String(store.settings().vo_script || '')) store.setSettings({ vo_script: h.vos }, label);
    if (mChanged) { store.data.music = h.music; store.data.beat_grid = h.beat_grid; if (h.voice) store.data.voice = h.voice; if (h.cards) store.data.cards = h.cards; if (h.layers) store.data.layers = h.layers; }
    H.mergeKey = null;
    if (sChanged || !mChanged) afterStory(label, how);
    if (mChanged) afterMusic(label);
  }
  const SOLO = {};   /* solob：軌道 Solo（orig／main／vo／music → true）；只在記憶體 */
  const TRK_DEF = () => ({ orig: { mute: false, solo: false }, main: { mute: false, solo: false }, vo: { mute: false, solo: false }, music: { mute: false, solo: false } });
  const SET_DEF = { captions: { enabled: true, source: 'manual', style: { preset: 'clean', pos: 'under', size: 1 } }, audio: { duck: true, duck_db: -10, loudnorm: true, lufs: -14, music_fade_in: 0.3 }, export: { preset: 'ig', cover_t: null, aspects: ['9:16'] }, tracks: TRK_DEF() };
  const mergeDeep = (a, b) => { for (const k of Object.keys(b || {})) { if (b[k] && typeof b[k] === 'object' && !Array.isArray(b[k]) && a[k] && typeof a[k] === 'object' && !Array.isArray(a[k])) mergeDeep(a[k], b[k]); else a[k] = b[k]; } return a; };
  const SAVE = { timer: null, seq: 0, sentSeq: 0, busy: false, dirty: false, sig: undefined, conflict: null };   /* sig＝上次讀入／寫出的 story.json 內容簽章（saveguard：存檔帶 base_sig，外部改過就不覆蓋） */
  let overlayOn = true, lastRect = null, keysCover = false;
  const store = {
    data: null, story: [], sel: { kind: null, id: null }, selIds: [], selX: { kind: null, ids: [] }, view: { mode: 'story', t: 0, playing: false },   /* 2026-11-15：監視器只留成片一個畫面（clip＝內部即時畫面） */
    mock: MOCK, MAC, MOD, dark: false,
    on, off, emit,
    select(kind, id, opt) { const s = kind ? { kind, id } : { kind: null, id: null }; const ids = kind === 'story' ? [id] : []; if (s.kind === store.sel.kind && s.id === store.sel.id && store.selIds.length === ids.length && !store.selX.ids.length) { if (opt && opt.user && kind === 'media') emit('select', Object.assign({ ids: [], user: true }, s)); return; } store.sel = s; store.selIds = ids; store.selX = { kind: null, ids: [] }; emit('select', Object.assign({ ids: ids.slice() }, s)); },
    /* fx86（作者：旁白、字卡沒有多選）：旁白／字卡多選＝store.selX {kind:'voice'|'card', ids}；store.sel 仍是主選取 {kind, id}（舊的單選呼叫照用）；一個＝退回 select() */
    selectGroup(kind, ids, primary) {
      const L = kind === 'voice' ? (store.data.voice || []) : kind === 'card' ? (store.data.cards || []) : []; const want = new Set(ids || []), order = L.filter(x => want.has(x.id)).map(x => x.id);
      if (order.length <= 1) { store.select(order.length ? kind : null, order[0] || null); return; }
      const p = primary && want.has(primary) ? primary : order[order.length - 1];
      if (store.sel.kind === kind && store.sel.id === p && JSON.stringify(order) === JSON.stringify(store.selX.ids)) return;
      store.sel = { kind, id: p }; store.selIds = []; store.selX = { kind, ids: order }; emit('select', Object.assign({ ids: order.slice() }, store.sel));
    },
    groupIds(kind) { return store.selX.kind === kind ? store.selX.ids.slice() : store.sel.kind === kind && store.sel.id ? [store.sel.id] : []; },
    /* 多選故事片段（v0.5.21）：ids 依故事順序存；primary＝主選取（屬性面板顯示這段），省略＝最後一個 */
    selectMany(ids, primary) {
      const want = new Set((ids || []).filter(id => store.clip(id))); if (!want.size) { store.select(null); return; }
      const order = store.story.filter(c => want.has(c.id)).map(c => c.id); const p = primary && want.has(primary) ? primary : order[order.length - 1];
      if (order.length === 1) { store.select('story', p); return; }
      if (store.sel.kind === 'story' && store.sel.id === p && JSON.stringify(order) === JSON.stringify(store.selIds)) return;
      store.sel = { kind: 'story', id: p }; store.selIds = order;
      emit('select', Object.assign({ ids: order.slice() }, store.sel));
    },
    selected() { if (store.sel.kind !== 'story') return []; const set = new Set(store.selIds.length ? store.selIds : [store.sel.id]); return store.story.filter(c => set.has(c.id)).map(c => c.id); },
    /* 字卡（kacha-44）：跟音樂／旁白同一組復原點；改完 emit('music')（時間軸、監視器、右欄都聽這個） */
    editCards(label, fn, opts) { return store.editMusic(label, () => { if (!Array.isArray(store.data.cards)) store.data.cards = []; const r = fn(store.data.cards); if (Array.isArray(r)) store.data.cards = r; }, opts); },
    card: id => cardArr().find(c => c.id === id) || null,
    /* A5 疊加影像軌：跟音樂／字卡同一組復原點 */
    editLayers(label, fn, opts) { return store.editMusic(label, () => { const d = layDoc(); fn(d); }, opts); },
    layers: () => layDoc(),
    ovItem: id => layDoc().items.find(x => x.id === id) || null,
    ovTracks() { const d = layDoc(), have = new Set(d.tracks.map(t => t.id).concat(d.items.map(x => x.track))); have.add('v2'); const ids = window.ReelOverlay.TRACK_IDS.filter(k => have.has(k));   /* 空的 V2 一直留一條（拖東西進來才有地方放） */ return ids.map(k => Object.assign({ id: k, hidden: false, locked: false }, d.tracks.find(t => t.id === k) || {})); },
    ovReanchor(x, t) { x.start_s = Math.max(0, Math.round(t * 1e4) / 1e4); x.anchor = window.ReelOverlay.anchorAt(window.ReelOverlay.layout(store.story), x.start_s); return x; },
    ovId(ex) { const used = new Set(layDoc().items.map(x => x.id).concat(ex || [])); for (const h of H.undo.concat(H.redo)) for (const x of ((h.layers || {}).items || [])) used.add(x.id); let n = 1; while (used.has('o' + n)) n++; return 'o' + n; },
    addOverlay(mid, t, track) {
      const m = store.media(mid); if (!m || !store.data) return null; const img = m.kind === 'image', st = Math.max(0, +(t == null ? store.view.t : t) || 0);
      const dur = img ? 3 : m.anim ? Math.max(0.1, +m.dur || 1) : Math.max(0.1, Math.min(+m.dur || 3, 5)), w0 = img || m.anim ? Math.round(Math.min(0.6, Math.max(0.05, (+(m.disp_w || m.w) || 1080) / CV().w)) * 1e4) / 1e4 : 1, x = {   /* alpha1：動圖預設一輪（D5，拉長＝循環）；照片／動圖預設寬＝原尺寸÷1080、最多 0.6（LOGO 不會一進來就撐滿） */ id: store.ovId(), track: track || 'v2', kind: 'media', media: m.id, source: m.rel, name: m.name || String(m.rel || '').split('/').pop(), in_s: 0, speed: 1, dur: Math.round(dur * 1e4) / 1e4, mute: true, gain_db: 0,   /* D4：預設靜音 */
        tf: { anchor: 'c', x: 0.5, y: 0.5, w: w0, rot: 0, opacity: 1 }, crop: { cx: 0.5, cy: 0.5, zoom: 1, aspect: 'src' }, fade: { in: 0, out: 0 } };
      if (CV().land) { const mw = +(m.disp_w || m.w) || 16, mh = +(m.disp_h || m.h) || 9; x.tf.w = Math.min(x.tf.w, Math.floor(CV().h * mw / mh / CV().w * 1e4) / 1e4); }   /* H1：橫式畫布放直式素材＝預設寬度要讓整張塞得進畫面高 */
      if (m.alpha) x.edge = 'auto';   /* alpha2：新拖進來的透明素材邊緣＝自動（偵測到預乘就去黑邊）；舊片段沒這欄＝一般（舊行為） */
      store.ovReanchor(x, st); store.editLayers(LC.t('reel.ov.undoAdd'), d => { d.items.push(x); }); store.select('ov', x.id); return x.id;
    },
    cardId(ex) { const used = new Set(cardArr().map(c => c.id).concat(ex || [])); for (const h of H.undo.concat(H.redo)) for (const c of h.cards || []) used.add(c.id); let n = 1; while (used.has('k' + n)) n++; return 'k' + n; },   /* fix87：ex＝這次已經發出去的 id（一次貼多張） */
    voiceId(ex) { const used = new Set(voiceArr().map(v => v.id).concat(ex || [])); for (const h of H.undo.concat(H.redo)) for (const v of h.voice || []) used.add(v.id); let n = 1; while (used.has('v' + n)) n++; return 'v' + n; },   /* fix87：同 addVoice 的編號規則（貼上旁白用） */
    /* flow88 B：刪字卡只有這一條路（右欄垃圾桶、時間軸 Delete／右鍵、空白字卡離開自動刪都走這裡）：一個復原點＋吐司「已刪除字卡　復原」＋選取中的被刪就取消選取 */
    delCards(ids) {
      ids = [].concat(ids == null ? [] : ids).filter(id => store.card(id)); if (!ids.length) return 0; const g = new Set(ids), n = ids.length;
      store.editCards(n > 1 ? CARD_TX.delUndoN.replace('{n}', n) : CARD_TX.delUndo, list => list.filter(x => !g.has(x.id)));
      if (store.sel.kind === 'card' && g.has(store.sel.id)) store.select(null); else if (store.selX.kind === 'card' && store.selX.ids.some(i => g.has(i))) store.select(null);
      toast((n > 1 ? CARD_TX.delN.replace('{n}', n) : CARD_TX.delOne), { undo: CARD_TX.undo, ms: 4000 }); return n;
    },
    /* reelcard（字幕轉字卡，2026-12-03 作者方案 B 第 2 段）：captions_auto[].card＝字卡 id、card_dt＝字卡起點−那句起點（成片秒）。
       連結同步只在 capLinkSync（afterStory／afterMusic／開專案）；轉成＝capConvStart（左欄字卡庫進「挑樣式」模式）→ 點樣式＝capToCard；轉回＝capFromCard */
    capConv: () => CAPCONV ? CAPCONV.slice() : null,
    capConvStart(list) {
      const L = (list || []).filter(z => { const q = capQ(z); return q && !q.card && String(q.text || '').trim(); });
      if (!L.length) { toast(LC.t('reel.capcard.none')); return false; }
      CAPCONV = L; { const s0 = lhSt('card'); if (!s0.def || s0.tab === 'all') { s0.def = true; s0.tab = 'editorial'; } }   /* 預設顯示質感樣板（使用者自己切到綜藝／收藏就照他的） */
      if (VL.on || (drawer !== 'card' && lent !== 'card')) setDrawer('card', false); drawRender('card'); cardDrSync(); toast(LC.t('reel.capcard.pick', { n: L.length + '' })); return true;
    },
    capConvCancel() { if (!CAPCONV) return; CAPCONV = null; cardDrSync(); },
    capToCard(list, pk) {
      CAPCONV = null; const lay = store.layoutOf(store.story), ex = [], made = [], TR = capTrOn() && store.capTr && store.capTr.map;
      for (const z of list || []) { const c = store.clip(z.id), q = capQ(z), o = lay.find(p => p.c.id === z.id); if (!c || !q || q.card || !o) continue;
        const sp = c.speed || 1, a = Math.max(c.in_s, +q.t0 || 0), b = Math.min(c.out_s, +q.t1 || 0); if (!(b > a)) continue;
        const raw = String(q.text || '').trim(), txt = TR ? (TR[raw.replace(/\s+/g, ' ').trim()] || raw) : raw; if (!txt) continue;   /* 翻譯開著＝帶畫面上的譯文（之後切翻譯不改字卡） */
        const id = store.cardId(ex); ex.push(id); const card = capCardMake(pk, txt, id, o.t + (a - c.in_s) / sp, (b - a) / sp); if (card) made.push({ z, card }); }
      if (!made.length) { cardDrSync(); toast(LC.t('reel.capcard.none')); return null; }
      const lab = LC.t('reel.capcard.undoTo');
      store.batch(lab, () => { store.editCards(lab, L => { for (const m of made) L.push(m.card); }); store.edit(lab, s => { for (const m of made) { const c = s.find(x => x.id === m.z.id), q = c && c.captions_auto && c.captions_auto[m.z.k]; if (q) { q.card = m.card.id; delete q.card_dt; } } }); });
      const ids = made.map(m => m.card.id); if (ids.length > 1) store.selectGroup('card', ids); else store.select('card', ids[0]);
      if (store.run) store.run('cap.clearSel'); cardDrSync();
      toast(LC.t('reel.capcard.done', { n: ids.length + '', name: cardTplName(pk) + '', mod: MOD + '' }), { undo: CARD_TX.undo, ms: 5000 }); return { cards: ids };
    },
    capEdit: o => capEdOpen(o), capEditEnd: save => capEdEnd(save !== false), capEditing: () => CAPED ? { id: CAPED.id, k: CAPED.k, mode: CAPED.mode, val: CAPED.ta.value, orig: CAPED.orig } : null, capEditPlace: () => { if (CAPED) CAPED.fit(); },
    capOpenCard(id) { if (!store.card(id)) return false; store.select('card', id); if (!panelOpen('insp')) setPanel('insp', true, false); if (window.ReelInspector && window.ReelInspector.focusCardText) window.ReelInspector.focusCardText(); return true; },   /* 已轉字卡的句子雙擊＝打開那張字卡改字 */
    capCardsOf(list) { const out = []; for (const z of list || []) { const q = capQ(z); if (q && q.card && store.card(q.card) && out.indexOf(q.card) < 0) out.push(q.card); } return out; },   /* 這幾句連到的字卡 */
    capLinked: id => { for (const s of store.story) for (const q of s.captions_auto || []) if (q && q.card === id) return true; return false; },
    capFromCard(ids) {   /* 轉回字幕：刪字卡、拿掉連結（單句卡改過字＝寫回那句；合併卡不拆字，吐司說明）；一個復原點 */
      ids = [].concat(ids || []).filter(id => store.card(id) && store.capLinked(id)); if (!ids.length) { toast(LC.t('reel.capcard.noLink')); return 0; }
      const g = new Set(ids), lab = LC.t('reel.capcard.undoBack'); let multi = 0;
      CAPLINK.mute++; try { store.edit(lab, s => { for (const id of ids) { const refs = []; for (const c of s) (c.captions_auto || []).forEach(q => { if (q && q.card === id) refs.push(q); });
        const t = capCardText(store.card(id)); if (refs.length === 1) { if (t && t.replace(/\s+/g, '') !== String(refs[0].text || '').replace(/\s+/g, '')) refs[0].text = t; } else if (refs.length > 1) multi++;
        for (const q of refs) { delete q.card; delete q.card_dt; } } }); } finally { CAPLINK.mute--; }
      if (store.data && cardArr().some(c => g.has(c.id))) store.editCards(lab, L => L.filter(c => !g.has(c.id)));   /* 保險：同步沒刪到（理論上不會） */
      if ((store.sel.kind === 'card' && g.has(store.sel.id)) || (store.selX.kind === 'card' && store.selX.ids.some(i => g.has(i)))) store.select(null);
      toast(LC.t('reel.capcard.back', { n: ids.length + '', mod: MOD + '' }) + (multi ? LC.t('shared.x.sepGap') + LC.t('reel.capcard.backMulti') : ''), { undo: CARD_TX.undo, ms: 5000 }); return ids.length;
    },
    /* cardb2 看畫面挑變體：cards（v2、帶 x／y／start_s／dur）→ Promise<[{id, x, y, palette｜null}]>（reel_edit card_sense：取成片那一格量亮度與主體位置）。右欄「依畫面調整」與「自動填字」共用 */
    async cardSense(cards) {
      const CR = window.CardRender, c = CV(), items = [], meta = {};
      for (const k of cards) { const T = CR.tpl(k.tpl); if (!T) continue; await CR.prep(k); const pl = (c.land && T.places_l) || T.places || [T.place_l && c.land ? T.place_l : T.place || { x: c.w / 2, y: c.h / 2 }], bb = CR.bbox(k);
        meta[k.id] = { T, pl }; items.push({ id: k.id, t: (+k.start_s || 0) + (+k.dur || 3) / 2, w: (bb[2] - bb[0]) * (c.w / 1080), h: (bb[3] - bb[1]) * (c.w / 1080), canvas: [c.w, c.h], places: pl, tones: T.tones || [], cur: 0 }); }
      if (!items.length) return [];
      const j = await store.call('reel_edit', { op: 'card_sense', items }); const out = [];
      for (const r of (j && j.results) || []) { const m = meta[r.id]; if (!m || r.error) continue; const P = m.pl[r.place], Q = r.pal != null && (m.T.palettes || [])[r.pal]; out.push({ id: r.id, x: P ? Math.round(P.x) : null, y: P ? Math.round(P.y) : null, palette: Q ? Q.slice() : null }); }
      return out;
    },
    /* cardb2 自動填字（第 1 層，不用 AI）：素材的拍攝日期／GPS 座標／講者名 → 霧面名牌卡放在那支素材第一次出現的地方，位置與淺深依畫面挑；整批一個復原點。讀不到就不加（不猜） */
    async cardAutofill() {
      if (!store.data || store._autofill) return null; const CR = window.CardRender, pk = 'ed_glass_name'; if (!CR || !CR.tpl(pk)) return null;
      store._autofill = true; toast(CARD_TX.autoBusy);
      try {
        const j = await store.call('reel_edit', { op: 'card_facts' }); const facts = ((j && j.facts) || []).slice(0, 8); if (!facts.length) { toast(CARD_TX.autoNone); return []; }
        const total = store.layoutOf(store.story).reduce((m, o) => Math.max(m, o.t + o.d), 0), KICK = { date: 'DATE', place: 'LOCATION', name: 'GUEST' }; let end = 0; const add = [];
        for (const f of facts) { const start = Math.round(Math.max((+f.t || 0) + 0.3, end ? end + 0.2 : 0) * 1000) / 1000; if (start + 1 > total) continue;
          const c = Object.assign({ id: store.cardId(add.map(x => x.id)), start_s: start, dur: Math.round(Math.min(3, total - start) * 1000) / 1000 }, cardPlace(pk), CR.newCard(pk, { fields: { title: String(f.text), sub: '', kicker: KICK[f.kind] || '' } })); c.fields.sub = ''; c.text = CR.text(c); end = start + c.dur;
          add.push(c); }
        if (!add.length) { toast(CARD_TX.autoNone); return []; }
        let sensed = []; try { sensed = await store.cardSense(add); } catch (e) { sensed = []; }
        for (const r of sensed) { const c = add.find(x => x.id === r.id); if (!c) continue; if (r.x != null) { c.x = r.x; c.y = r.y; } if (r.palette) c.palette = r.palette; }
        store.editCards(CARD_TX.autoUndo, list => { for (const c of add) list.push(c); }); store.select('card', add[0].id);
        toast(CARD_TX.autoDone.replace('{n}', add.length) + '　' + MOD + 'Z ' + CARD_TX.undo); return add;
      } finally { store._autofill = false; }
    },
    capLinkKeep(fn) { CAPLINK.keep++; try { return fn(); } finally { CAPLINK.keep--; } },   /* 重新產生字幕：對不到新句子的字卡留著（變一般字卡），不跟著刪 */
    cardStart(t) { const v = t == null ? store.view.t : +t; return Number.isFinite(v) ? Math.max(0, Math.round(v * 1000) / 1000) : 0; },   /* card90：新字卡的起點一定是有限數字（播放頭或傳入值壞掉＝0，不會變成沒有時間的孤兒卡） */
    addCard(pk, t, extra) {
      if (!store.data) return null; const custom = pk === 'custom';
      const T2 = cardTpl2(pk); if (T2) {   /* card87：v2 樣板＝新字卡（欄位＝樣板範例字、配色＝第一組） */
        const c = Object.assign({ id: store.cardId(), start_s: store.cardStart(t), dur: 3 }, cardPlace(pk), window.CardRender.newCard(pk), extra || {});   /* cardb1：樣板有建議位置（名牌在下三分之一等）就照放 */
        store.editCards(CARD_TX.addUndo, list => { list.push(c); }); store.select('card', c.id);
        toast(CARD_TX.added.replace('{name}', cardTplName(pk)) + LC.t('shared.x.sepGap') + MOD + 'Z ' + CARD_TX.undo); if (window.ReelInspector && window.ReelInspector.focusCardText) window.ReelInspector.focusCardText(); return c;   /* flow88 B：新增後游標放文字欄 */
      } const P = custom ? CARD_CUSTOM : CARD_PRESETS.find(p => p.k === pk) || CARD_PRESETS[0]; const st = clone(P.style);   /* W3（list #11）：'custom'＝自訂字卡（打開右欄「文字」讓你直接打字） */
      if (st.font && window.TLSHARED && !window.TLSHARED.fontEntry(st.font)) st.font = '';   /* 這台沒放那套字體＝系統預設 */
      const c = Object.assign({ id: store.cardId(), start_s: store.cardStart(t), dur: 3, text: P.sample, x: CV().w / 2, y: Math.round(CV().h * 700 / 1920), style: st, fx: { in: P.fx, out: 'fade' } }, extra || {});
      /* fx2 #10：字卡右欄是一頁捲動（文字→樣式→特效→位置），加入後選到就直接看到整頁，不用再開子頁 */
      store.editCards(LC.t('reel.shell.s.addCard.01'), list => { list.push(c); }); store.select('card', c.id);
      if (custom) { if (!panelOpen('insp')) setPanel('insp', true, false);   /* 右欄收著就打開（不然看不到要打字的框）；不改記住的開關 */ if (window.ReelInspector && window.ReelInspector.focusCardText) window.ReelInspector.focusCardText(); toast(LC.t('reel.shell.c.addCard.01', { MOD: MOD + '' })); }
      else { toast(LC.t('reel.shell.c.addCard.02', { name: P.name + '', MOD: MOD + '' })); if (window.ReelInspector && window.ReelInspector.focusCardText) window.ReelInspector.focusCardText(); } return c;
    },
    /* fix87（作者回報 20261118_203759_5DB6：選著字卡點兩下樣式＝新增一堆疊在一起的字卡）：左欄字卡庫點樣式＝照 CapCut／Edits——
       有選字卡（單選或多選）＝把樣式＋進場特效套到選中的字卡（文字、位置、時間、出場、關鍵影格不動），一個復原點；沒選＝在播放頭新增一張。
       「自訂字卡」永遠是新增。連點保護：同一格 450ms 內第二下（含 dblclick 的第二個 click）不算 */
    cardPick(pk, ev) {
      if (!store.data) return null; const now = Date.now(), last = store._cardPickAt || {};
      if ((ev && ev.detail > 1) || (last.k === pk && now - last.t < 450)) return null;
      if (CAPCONV) { store._cardPickAt = { k: pk, t: now, add: true }; return store.capToCard(CAPCONV, pk); }   /* reelcard：字幕轉字卡挑樣式模式 */
      const ids = store.groupIds('card').filter(id => store.card(id));
      if ((pk === 'custom' || !ids.length) && last.add && now - last.t < 450) return null;   /* card90：450ms 內剛新增過一張＝不管點哪一格都不再新增（選取沒接上時也不會一路疊卡） */
      store._cardPickAt = { k: pk, t: now, add: pk === 'custom' || !ids.length };
      if (pk === 'custom' || !ids.length) return store.addCard(pk);
      const want = new Set(ids), T2 = cardTpl2(pk);
      if (T2) {   /* card87：v2 樣板套到選取的字卡（v1 也行：文字→主標）；時間、位置、旋轉、關鍵影格、出場不動，同 key 欄位沿用 */
        const nm = cardTplName(pk); store.editCards(CARD_TX.applyUndo.replace('{name}', nm), list => list.map(c => { if (!want.has(c.id)) return c; const t = store.capLinked(c.id) ? capCardText(c) : null, n = window.CardRender.applyTpl(c, pk); if (!n) return c; if (t) { capFill(n, pk, t); n.text = window.CardRender.text(n); capFit(n); } return n; }));   /* reelcard：字幕轉成的字卡換樣式＝字一律放新樣板的主欄位 */
        toast((ids.length > 1 ? CARD_TX.appliedN.replace('{n}', ids.length) : CARD_TX.applied1).replace('{name}', nm) + LC.t('shared.x.sepGap') + MOD + 'Z ' + CARD_TX.undo); return { applied: ids };
      }
      const P = CARD_PRESETS.find(p => p.k === pk); if (!P) return null; const st = clone(P.style);
      if (st.font && window.TLSHARED && !window.TLSHARED.fontEntry(st.font)) st.font = '';
      store.editCards(CARD_TX.applyUndo.replace('{name}', P.name), list => list.map(c => { if (!want.has(c.id)) return c; const t = store.capLinked(c.id) ? capCardText(c) : null; c = cardToV1(c); c.style = clone(st); c.fx = Object.assign({}, c.fx || {}, { in: P.fx }); if (t) capFit(capFill1(c, t)); return c; }));
      toast((ids.length > 1 ? CARD_TX.appliedN.replace('{n}', ids.length) : CARD_TX.applied1).replace('{name}', P.name) + LC.t('shared.x.sepGap') + MOD + 'Z ' + CARD_TX.undo); return { applied: ids };
    },
    /* card90：孤兒字卡（時間軸上看不到、也不會輸出的卡）——dup＝跟前面某張內容、時間、位置完全相同（連點新增疊在同一處）；off＝起點在影片結束之後或沒有時間。
       開專案時：dup 合併成一張（一個復原點＋吐司）、off 只列出（吐司＋app.log），不刪使用者可能想挪回來的卡 */
    cardOrphans() {
      const tot = store.total(), seen = new Set(), dup = [], off = [], key = c => JSON.stringify(c, (k, v) => k === 'id' ? undefined : v && typeof v === 'object' && !Array.isArray(v) ? Object.keys(v).sort().reduce((o, q) => (o[q] = v[q], o), {}) : v);
      for (const c of cardArr()) { if (!Number.isFinite(+c.start_s) || !(+c.dur > 0) || (tot > 0 && +c.start_s >= tot)) { off.push(c.id); continue; } const k = key(c); if (seen.has(k)) dup.push(c.id); else seen.add(k); }
      return { dup, off };
    },
    cardTidy() {
      if (!store.data) return null; const o = store.cardOrphans(); if (o.dup.length) { const g = new Set(o.dup); store.editCards(CARD_TX.tidyUndo, list => list.filter(x => !g.has(x.id))); }
      if (o.dup.length || o.off.length) { try { window.APP.call('diag_log', { line: 'card orphan ' + JSON.stringify(o) }).catch(() => {}); } catch (e) {}
        toast([o.dup.length ? CARD_TX.tidyDup.replace('{n}', o.dup.length) : '', o.off.length ? CARD_TX.tidyOff.replace('{n}', o.off.length) : ''].filter(Boolean).join(LC.t('shared.x.sepGap')), o.dup.length ? { undo: CARD_TX.undo, ms: 6000 } : { ms: 6000 }); }
      return o;
    },
    editVoice(label, fn, opts) { return store.editMusic(label, (mu, bg) => { if (!Array.isArray(store.data.voice)) store.data.voice = []; const r = fn(store.data.voice); if (Array.isArray(r)) store.data.voice = r; }, opts); },
    async addVoice(file, start, o) {   /* W6：o.replace＝換掉這段（重錄，同一個復原點）、o.label */
      o = o || {};
      if (!store.data || !file) return { ok: false };
      let j = o.probe; if (!j) try { j = await pcall('reel_edit', { op: 'audio_probe', file }); } catch (e) { j = { ok: false, error: String(e && e.message || e) }; }   /* reaction：o.probe＝已經 probe 過＝同步加（可放進 store.batch 同一個復原點） */
      if (!j || !j.ok) { toast(LC.t('reel.shell.c.addVoice.01', { errOf: errOf(j) + '' })); return { ok: false, error: errOf(j) }; }
      const used = new Set(voiceArr().map(v => v.id)); for (const h of H.undo.concat(H.redo)) for (const v of h.voice || []) used.add(v.id); let n = 1; while (used.has('v' + n)) n++;
      const v = { id: 'v' + n, file: j.file, name: j.name, rel: j.rel, dur: j.dur, ...(o.track ? { track: o.track } : {}), start_s: Math.max(0, Math.round((+start || 0) * 1000) / 1000), in_s: Math.max(0, Math.min(+j.dur - 0.05, +o.in_s || 0)), out_s: j.dur, gain_db: 0, mute: false }; if (j.peaks) v.peaks = j.peaks;   /* reaction：o.in_s＝頭部扣掉起播延遲 */
      store.editVoice(o.label || LC.t('reel.shell.s.addVoice.01'), list => { if (o.replace) { const k = list.findIndex(x => x.id === o.replace); if (k >= 0) { list.splice(k, 1, v); return; } } list.push(v); }); if (o.quiet) return { ok: true, voice: v }; store.select('voice', v.id); toast((o.replace ? LC.t('reel.shell.s.addVoice.02') : o.label === '錄旁白' ? LC.t('reel.shell.s.addVoice.03') : LC.t('reel.shell.s.addVoice.04')) + LC.t('reel.x.shell.001', { name: v.name + '', dur: v.dur.toFixed(1) }) + LC.t('shared.x.sepGap') + MOD + 'Z ' + CARD_TX.undo); return { ok: true, voice: v };
    },
    audioSrc(c) { const m = c && store.media(c.media); if (!m || m.kind === 'image') return 'none'; if (m.cam_offset != null && store.data && store.data.main_audio && c.audio_src !== 'clip') return 'main'; return m.has_audio === false ? 'none' : 'clip'; },
    tracks: () => { const t = store.settings().tracks || TRK_DEF(), o = {}; for (const k of Object.keys(t)) o[k] = Object.assign({}, t[k], { solo: !!SOLO[k] });
      for (const x of ((store.data && store.data.main_audio) || {}).spk || []) { const k = 'spk:' + x.id; o[k] = Object.assign({ mute: true, gain_db: 0 }, o[k] || {}, { solo: !!SOLO[k] }); }   /* H2c：講話者分軌（沒設定過＝靜音，＝reel_audio.clean_tracks） */
      return o; },   /* solob：Solo 加回來但不存專案（2026-12-02 作者）——讀記憶體 SOLO；專案檔裡舊的 solo 一律忽略（換專案＝整頁重載＝全關） */
    setTrack(k, patch) { patch = Object.assign({}, patch); if ('solo' in patch) { const v = !!patch.solo; delete patch.solo; if (!!SOLO[k] !== v) { SOLO[k] = v; if (!('mute' in patch)) emit('settings', { label: LC.t('reel.shell.c.setTrack.01', { k: k + '' }), solo: true }); } if (!Object.keys(patch).length) return Promise.resolve({ ok: true }); }   /* Solo＝只管監視器：不寫 settings、不進復原 */
      const t = clone(store.tracks()); t[k] = Object.assign({}, t[k] || {}, patch); delete t[k].solo; return store.setSettings({ tracks: { [k]: t[k] } }, LC.t('reel.shell.c.setTrack.01', { k: k + '' })); },
    edit(label, fn, opts) {
      if (AI_LOCK) { aiLockTip(); return false; }   /* A8 S8：AI 這回合還在排，使用者不能改故事（按〔停〕就換你） */
      opts = opts || {}; const now = Date.now();
      const merge = opts.merge && opts.merge === H.mergeKey && now - H.mergeAt < 800;
      const before = clone(store.story);
      let r; try { r = fn(store.story); } catch (e) { console.error('[reel] edit「' + label + '」失敗', e); store.story = before; return false; }
      if (Array.isArray(r)) store.story = r;
      if (JSON.stringify(before) === JSON.stringify(store.story)) return false;
      if (!merge && !H.batch) { H.undo.push(Object.assign({ label, story: before }, snapM())); capH(); }
      H.redo.length = 0; H.mergeKey = opts.merge || null; H.mergeAt = now;
      afterStory(label); return true;
    },
    editMusic(label, fn, opts) {
      opts = opts || {}; const now = Date.now(); if (!store.data) return false;
      if (!Array.isArray(store.data.music)) store.data.music = [];
      if (!store.data.beat_grid) store.data.beat_grid = DEF_GRID();
      const merge = opts.merge && opts.merge === H.mergeKey && now - H.mergeAt < 800;
      const before = snapM();
      let r; try { r = fn(store.data.music, store.data.beat_grid); } catch (e) { console.error('[reel] editMusic「' + label + '」失敗', e); store.data.music = before.music; store.data.beat_grid = before.beat_grid; return false; }
      if (Array.isArray(r)) store.data.music = r;
      if (JSON.stringify(before) === JSON.stringify(snapM())) return false;
      if (!merge && !H.batch) { H.undo.push(Object.assign({ label, story: clone(store.story) }, before)); capH(); }
      H.redo.length = 0; H.mergeKey = opts.merge || null; H.mergeAt = now;
      afterMusic(label); return true;
    },
    /* 不進復原的音樂資訊（節拍分析結果 beats／downbeats／bpm／beat_state、dur…）：同時補進所有復原點，之後復原不會把節拍弄丟；不觸發存檔（節拍留在快取） */
    patchMusic(id, patch, label) {
      const del = Object.keys(patch).filter(k => patch[k] === undefined);   /* patch 裡值是 undefined 的鍵＝刪掉該欄位（例：重新分析後刪 beats_user） */
      const ap = arr => { const m = (arr || []).find(x => x.id === id); if (m) { Object.assign(m, clone(patch)); for (const k of del) delete m[k]; } };
      ap(musicArr()); for (const h of H.undo.concat(H.redo)) ap(h.music);
      if (store.music(id)) emit('music', { label: label || LC.t('reel.shell.s.patchMusic.01'), info: true });
    },
    music: id => musicArr().find(m => m.id === id) || null,
    beatGrid: () => (store.data && store.data.beat_grid) || DEF_GRID(),
    setTarget: s => setTarget(s), addMusic: (f, o) => addMusic(typeof f === 'string' ? f : null, o), removeMusic: id => removeMusic(id),
    undo() { if (AI_LOCK) { aiLockTip(); return false; } const h = H.undo.pop(); if (!h) { toast(LC.t('reel.shell.s.undo.01')); return false; } H.redo.push(snapAll(h.label)); capH(); restore(h, LC.t('reel.shell.c.undo.01', { label: h.label + '' }), 'undo'); toast(LC.t('reel.shell.c.undo.02', { label: h.label + '' })); return true; },   /* emit('story', {undo:'undo'|'redo'})：時間軸閃示變動的片段 */
    redo() { if (AI_LOCK) { aiLockTip(); return false; } const h = H.redo.pop(); if (!h) { toast(LC.t('reel.shell.s.redo.01')); return false; } H.undo.push(snapAll(h.label)); capH(); restore(h, LC.t('reel.shell.c.redo.01', { label: h.label + '' }), 'redo'); toast(LC.t('reel.shell.c.redo.02', { label: h.label + '' })); return true; },
    canUndo: () => H.undo.length > 0, canRedo: () => H.redo.length > 0,
    media: id => (store.data && store.data.media || []).find(m => m.id === id) || null,
    clip: id => store.story.find(s => s.id === id) || null,
    index: id => store.story.findIndex(s => s.id === id),
    clipDur: c => Math.max(0, (c.out_s - c.in_s) / (c.speed || 1)),
    /* 版面：每段在時間軸上的起點 t／長度 d／與上一段重疊的秒數 ov／前面的空白 g（reelgap：片段的 gap_s＝這段前面留空幾秒，第一段＝開頭留空）。
       gap_s>0：起點＝上一段結尾＋gap_s、不重疊（間隙後的溶接當硬切）；gap_s=0：trans_in.type==='dissolve' 時兩段重疊 min(dur, 上一段長, 這段長)×… 秒（總長變短）；第一段忽略；其他轉場（cut／fade）不重疊。
       跟 core/reel_text.gap_of／各輸出腳本同一條規則 */
    layoutOf(list, durFn) { durFn = durFn || store.clipDur; let pt = 0, pd = 0; return (list || []).map((c, i) => { const d = durFn(c); const g = store.gapOf(c); const tr = c && c.trans_in; const ov = i && !(g > 0) && tr && tr.type === 'dissolve' ? Math.max(0, Math.min(+tr.dur > 0 ? +tr.dur : 0.3, Math.min(pd, d) * 0.5)) : 0; const t = i ? pt + pd - ov + g : g; pt = t; pd = d; return { c, t, d, ov, g }; }); },
    gapOf: c => { const g = +(c && c.gap_s) || 0; return g > 1e-6 ? g : 0; },
    /* reelgap：照「絕對起點」改故事——list＝已排序的片段（就地改 gap_s）、at(c, i)＝想要的起點；第一段 gap＝起點，其餘＝起點−上一段結尾（≤0＝貼齊，溶接照舊重疊）。回 list */
    placeAbs(list, at, durFn) { durFn = durFn || store.clipDur; let pe = 0, pd = 0; list.forEach((c, i) => { const d = durFn(c), want = Math.max(0, at(c, i)); const g = Math.round((want - (i ? pe : 0)) * 1e4) / 1e4; if (g > 1e-4) c.gap_s = g; else delete c.gap_s; const tr = c.trans_in; const ov = i && !(g > 1e-4) && tr && tr.type === 'dissolve' ? Math.max(0, Math.min(+tr.dur > 0 ? +tr.dur : 0.3, Math.min(pd, d) * 0.5)) : 0; const t = i ? pe - ov + (g > 1e-4 ? g : 0) : (g > 1e-4 ? g : 0); pe = t + d; pd = d; }); return list; },
    /* 關鍵影格（kacha-56）：kfT(片段 id)＝播放頭在這段內的秒數（夾在 0～長度）；kfTc(字卡 id)＝在字卡內的秒數；kfCrop(片段)＝套上構圖關鍵影格後的構圖（沒有 kf＝原本 crop） */
    kfT(id) { const i = store.story.findIndex(c => c.id === id); if (i < 0) return 0; const o = store.layoutOf(store.story)[i]; return Math.max(0, Math.min(o.d, (store.view.t || 0) - o.t)); },
    kfTc(id) { const c = cardArr().find(k => k.id === id); return c ? Math.max(0, Math.min(+c.dur || 3, (store.view.t || 0) - (+c.start_s || 0))) : 0; },
    kfCrop(c) { return c ? window.TLSHARED.KF.cropAt(c, store.kfT(c.id)) : c; },
    total() { const L = store.layoutOf(store.story); return L.length ? L[L.length - 1].t + L[L.length - 1].d : 0; },
    /* 專案層設定（reel/settings.json，reel_data 回 settings）：缺的欄位用預設補；setSettings(patch) 深合併、寫回 reel_edit op 'settings'、emit('settings') */
    settings: () => mergeDeep(clone(SET_DEF), (store.data && store.data.settings) || {}),
    /* 輸出範圍（I／O 入出點，時間軸秒，存 settings.range；任一邊 null＝那邊不限）。輸出視窗「只輸出範圍」讀它（core/reel_text.export_range）。設定走 editSettings＝進復原 */
    lead() { return store.story && store.story.length ? store.gapOf(store.story[0]) : 0; },   /* 開頭留空秒數（reelgap：＝第一段的 gap_s；舊 settings.lead_s 由 reel_data 讀檔時遷移過來） */
    range() { const r = store.settings().range; return r && (r.in_s != null || r.out_s != null) ? { in_s: r.in_s == null ? null : +r.in_s, out_s: r.out_s == null ? null : +r.out_s } : null; },
    setRange(a, b, label) { return store.editSettings(label || LC.t('reel.timeline.s.rng.undoSet'), { range: { in_s: a, out_s: b } }); },
    /* H2 外掛：一次回應的全部動作＝一個復原點。先存一份現狀，之後 fn 裡的 edit／editMusic／editSettings／editCapStyle 不再各自存；整批沒有變化就拿掉那個復原點 */
    batch(label, fn) {
      if (!store.data) return false; if (AI_LOCK) { aiLockTip(); return false; }
      const s0 = snapAll(label), j0 = JSON.stringify(s0); H.undo.push(s0); capH(); H.redo.length = 0; H.mergeKey = null; H.batch = (H.batch || 0) + 1;
      let r; try { r = fn(); } finally { H.batch--; }
      if (JSON.stringify(snapAll(label)) === j0 && H.undo[H.undo.length - 1] === s0) H.undo.pop();
      return r;
    },
    editSettings(label, patch) { if (!store.data) return false; if (!H.batch) { H.undo.push(snapAll(label)); capH(); } H.redo.length = 0; H.mergeKey = null; store.setSettings(patch, label); return true; },   /* W4（#31）：整支影片聲音設定改動進復原（setSettings 本身不進） */
    editCapStyle(label, patch) { if (!store.data) return false; if (!H.batch) { H.undo.push(snapAll(label)); capH(); } H.redo.length = 0; H.mergeKey = null; store.setSettings({ captions: { style: clone(patch) } }, label); return true; },   /* 全域字幕樣式改動（監視器拖曳）：進復原 */
    setSettings(patch, label) {
      if (!store.data) return Promise.resolve({ ok: false });
      store.data.settings = mergeDeep(store.data.settings || {}, clone(patch)); emit('settings', { label: label || LC.t('reel.shell.s.setSettings.01') });
      const sn = store._sqN = (store._sqN || 0) + 1;   /* col1 k：第幾次寫入；回應回來時後面還有排著的寫入＝這份完整 settings 已過時（例：改 Log 後馬上 ⌘Z，第一次的回應晚到會把 ⌘Z 蓋回去），不採用，等最後一次的回應 */
      const sq = (store._sq || Promise.resolve()).then(() => pcall('reel_edit', { op: 'settings', settings: clone(patch) })); store._sq = sq.catch(() => {});   /* colorfix 🟡3：寫入排隊——兩次連續 setSettings（例如改 Log 再 ⌘Z）各是一個 Python 行程，晚回來的舊回應會把完整 settings 蓋回舊值；排成一個接一個，回應順序＝送出順序 */
      return sq.then(j => { if (!j || !j.ok) { toast(LC.t('reel.shell.c.setSettings.01', { errOf: errOf(j) + '' })); return j || { ok: false }; } if (j.settings && sn === store._sqN) { store.data.settings = j.settings; emit('settings', { label: LC.t('reel.shell.s.setSettings.02'), fromSave: true }); } return j; }, e => { toast(LC.t('reel.shell.c.setSettings.02', { v: (e && e.message || e) + '' })); return { ok: false, error: String(e) }; });
    },
    newId() { let n = 1; const used = new Set(store.story.map(s => s.id)); for (const h of H.undo) for (const s of h.story) used.add(s.id); while (used.has('s' + n)) n++; return 's' + n; },
    call: (cmd, args) => /^reel_(data|edit)$/.test(cmd) ? pcall(cmd, args) : window.APP.call(cmd, args),
    mpv: (...cmd) => window.APP.call('mpv', { cmd }),
    onMpv(fn) { const L2 = mpvL; L2.push(fn); return () => { const i = L2.indexOf(fn); if (i >= 0) L2.splice(i, 1); }; },
    monitorRect(r) { lastRect = r && r.w > 0 && r.h > 0 ? { x: r.x, y: r.y, w: r.w, h: r.h, dpr: devicePixelRatio } : null; if (!overlayOn && !keysCover && !modeAsk) window.APP.call('monitor_rect', lastRect || { w: 0, h: 0 }).catch(() => {}); },
    setView(p) { const before = JSON.stringify(store.view); Object.assign(store.view, p); if (JSON.stringify(store.view) !== before) { syncViewBtns(); emit('view', store.view); } },
    setTime(t) { if (typeof t !== 'number' || !isFinite(t)) return; store.view.t = t; emit('time', t); },
    act(name, fn) { ACTS[name] = fn; },
    run(name, ...a) { const f = ACTS[name]; if (!f) return false; try { const r = f(...a); return r === undefined ? true : r; } catch (e) { console.error('[reel] 動作 ' + name + ' 出錯', e); return false; } },
    toast, fmt, fmtTC, fileUrl,
    panel(name, open) { setPanel(name, open === undefined ? !panelOpen(name) : !!open, true); },
    panelOpen: name => panelOpen(name),
    drawer: (name, open) => { if (name === undefined) return drawer; setDrawer(open === false || (open === undefined && drawer === name) ? null : name, true); return drawer; }   /* kacha-43：左欄滑出面板 'bin'|'music'|'card'|'cap'|'voice'|'trans'|'color'|'overlay'|'flow'；不帶參數＝目前開的那個（null＝收起） */
    ,capView(v) { if (v === undefined) return lsGet('capview') !== 'off'; lsSet('capview', v ? 'on' : 'off'); emit('capview', !!v); return !!v; }   /* W11a #2：監視器 CC＝只管監視器顯示字幕（記在這台電腦）；輸出看 settings.captions.enabled */
    ,paneLend: (n, host) => paneLend(n, host), paneBack: () => paneBack(), paneLent: () => lent   /* W11a #1：右欄「字幕／字卡」格＝把左欄面板借進右欄子頁 */
    ,catTo: c => catTo(c), catOn: () => VL.on ? VL.acat : null   /* tb12 墊片：openTile(kind, 舊格子名)＝直式先把右半換到那一類 */
  };
  const mpvL = [];
  window.APP.on('mpv:prop', (name, v) => { if (name === 'pause') store.view.playing = !v; for (const f of mpvL.slice()) { try { f(name, v); } catch (e) { console.error(e); } } });
  function fmt(s) { s = Math.max(0, s || 0); const m = Math.floor(s / 60); return m + ':' + (s - m * 60).toFixed(2).padStart(5, '0'); }
  function fmtTC(s) { return window.TLSHARED.fmtTC(s, (store.data && store.data.target && store.data.target.fps) || 30); }   /* HH:MM:SS:FF：跟訪談共用 tlshared.js */
  function fileUrl(p) { if (!p) return ''; if (/^(file|https?|data|blob):/.test(p)) return p; return location.protocol === 'file:' ? 'file://' + (/^[A-Za-z]:/.test(p) ? '/' : '') + encodeURI(String(p).replace(/\\/g, '/')).replace(/#/g, '%23').replace(/\?/g, '%3F') : encodeURI(p); }   /* Windows 磁碟路徑要 file:///S:/…（少一條斜線＝S: 變主機名、縮圖破圖，kacha-48） */
  function toast(m, o) { window.TLSHARED.toast(m, o); }   /* 吐司跟訪談共用（tlshared.js：1800ms、o.undo＝帶［復原］鈕、滑鼠移上暫停、aria-live）；短片頁只有 #rToast 一個容器 */
  { const u = store.undo, r = store.redo; store.undo = (...a) => { SELQ++; try { return u.apply(store, a); } finally { SELQ--; SELQ_T = Date.now(); } }; store.redo = (...a) => { SELQ++; try { return r.apply(store, a); } finally { SELQ--; SELQ_T = Date.now(); } }; }   /* tb12：復原／重做改到的選取不觸發跳類 */
  window.TLSHARED.toastInit($('rToast'), () => store.undo());
  /* 單按 Alt 不要彈出選單列（Windows autoHideMenuBar；Alt 是暫停吸附鍵，2026-11-07） */
  document.addEventListener('keydown', ev => { window.TLSHARED.altGuard(ev); }, true); document.addEventListener('keyup', ev => { window.TLSHARED.altGuard(ev); }, true);

  function markUsed() { const u = new Set(store.story.map(s => s.media)); for (const m of (store.data && store.data.media) || []) m.used = u.has(m.id); }
  function afterStory(label, how) {
    if (store.selIds.length > 1) { const keep = store.selIds.filter(id => store.clip(id)); if (keep.length !== store.selIds.length) { if (keep.length > 1) store.selectMany(keep, store.clip(store.sel.id) ? store.sel.id : null); else if (keep.length) store.select('story', keep[0]); else store.select(null); } }
    if (store.sel.kind === 'story' && !store.clip(store.sel.id)) store.select(null);
    markUsed(); if (store.data) store.data.story = store.story; layerSync();
    const lk = capLinkSync('story'); if (lk && lk.cCh) emit('music', { label, info: true });   /* reelcard：字卡跟著那句走 */
    emit('story', how ? { label, undo: how } : { label }); updateMeter(); updateUndo(); scheduleSave();
  }
  /* reelcard：字幕轉字卡的連結。capLinks＝字卡 id → {refs:[{id,k}], vis:{t, dt}｜null}（vis＝故事順序第一個看得到的那句在成片的起點＋card_dt；= core/reel_edit.cap_card_sync）。
     capLinkSync(mode)：'story'＝片段變了（字卡跟著那句搬；那句不見了＝字卡一起刪＋吐司）；'cards'＝字卡變了（使用者挪字卡＝更新 card_dt；字卡被刪＝句子恢復顯示）；'load'＝開專案（只對位置、清懸空連結）。
     就地改 story／cards，不開新復原點（呼叫的那一步已經記了改之前的狀態）。 */
  let CAPCONV = null; const CAPLINK = { last: new Set(), keep: 0, mute: 0 };
  const capQ = z => { const c = z && store.clip(z.id); return c && c.captions_auto && c.captions_auto[z.k] || null; };
  function capLinks(list) {
    const M = new Map();
    for (const o of store.layoutOf(list)) { const c = o.c, sp = c.speed || 1; (c.captions_auto || []).forEach((q, k) => { if (!q || !q.card) return; let e = M.get(q.card); if (!e) M.set(q.card, e = { refs: [], vis: null });
      e.refs.push({ id: c.id, k }); const a = Math.max(c.in_s, +q.t0 || 0), b = Math.min(c.out_s, +q.t1 || 0); if (b > a + 1e-6 && !e.vis) e.vis = { t: o.t + (a - c.in_s) / sp, dt: +q.card_dt || 0 }; }); }
    return M;
  }
  function capLinkSync(mode) {
    if (!store.data) return null; const M = capLinks(store.story), gone = []; let sCh = 0, cCh = 0;
    const strip = id => { for (const s of store.story) for (const q of s.captions_auto || []) if (q && q.card === id) { delete q.card; delete q.card_dt; sCh++; } };
    for (const [id, e] of M) { const c = store.card(id);
      if (!c) { strip(id); continue; }
      if (!e.vis) { if (mode === 'story' && !CAPLINK.keep) { gone.push(id); strip(id); } continue; }
      if (mode === 'cards') { const dt = Math.round(((+c.start_s || 0) - e.vis.t) * 1000) / 1000; for (const z of e.refs) { const q = capQ(z); if (q && Math.abs((+q.card_dt || 0) - dt) > 1e-3) { if (Math.abs(dt) > 1e-3) q.card_dt = dt; else delete q.card_dt; sCh++; } } }
      else { const want = Math.max(0, Math.round((e.vis.t + e.vis.dt) * 1000) / 1000); if (Math.abs((+c.start_s || 0) - want) > 1e-3) { c.start_s = want; cCh++; } } }
    if (mode === 'story' && !CAPLINK.keep) for (const id of CAPLINK.last) if (!M.has(id) && store.card(id) && gone.indexOf(id) < 0) gone.push(id);   /* 句子整個不見（刪片段、刪句子）：連著的字卡一起刪 */
    if (gone.length) { const g = new Set(gone); store.data.cards = cardArr().filter(c => !g.has(c.id)); cCh++;
      if ((store.sel.kind === 'card' && g.has(store.sel.id)) || (store.selX.kind === 'card' && store.selX.ids.some(i => g.has(i)))) store.select(null);
      if (!CAPLINK.mute) toast(LC.t('reel.capcard.gone', { n: gone.length + '', mod: MOD + '' }), { undo: CARD_TX.undo, ms: 5000 }); }
    CAPLINK.last = new Set([...M.keys()].filter(id => store.card(id)));
    return { sCh, cCh };
  }
  /* 字幕就地編輯（監視器、時間軸雙擊字幕共用；2026-12-03 作者）：一個浮在畫面上的文字框。Enter／點外面／焦點離開＝確定，Shift+Enter＝換行（輸出照字幕規則：手動換行保留、太長仍切成前後句），
     Esc＝取消。寫入 captions_auto[k].text（清空＝刪這句）或 k=-1＝整段手打字幕 caption；一次確定＝一個復原點。o＝{id, k, mode:'mon'|'tl', place(box, textarea)} */
  let CAPED = null;
  const capEdVal = (id, k) => { const c = store.clip(id); if (!c) return null; if (k < 0) return String(c.caption || ''); const q = c.captions_auto && c.captions_auto[k]; return q && !q.card ? String(q.text || '') : null; };
  const capEdNorm = v => String(v).replace(/\r/g, '').split('\n').map(x => x.trim()).filter(Boolean).join('\n');
  function capEdEnd(save) {
    const E = CAPED; if (!E) return false; CAPED = null; E.off.forEach(f => f()); const v = capEdNorm(E.ta.value), had = document.activeElement === E.ta;
    E.box.hidden = true; if (had) E.ta.blur(); setTimeout(() => E.box.remove(), 0); emit('caped', null);
    if (!save || v === capEdNorm(E.orig)) return false;
    if (capEdVal(E.id, E.k) !== E.orig) { toast(LC.t('reel.capEd.gone')); return false; }
    const del = !v && E.k >= 0; if (del && store.run) store.run('cap.clearSel');
    const done = store.edit(LC.t(del ? 'reel.insp.s.saveEd.02' : 'reel.insp.s.saveEd.01'), s => { const c = s.find(x => x.id === E.id); if (!c) return; if (E.k < 0) { c.caption = v; return; } const A = c.captions_auto; if (!A || !A[E.k]) return; if (del) { A.splice(E.k, 1); if (!A.length) delete c.captions_auto; } else A[E.k].text = v; });
    if (del && done !== false) toast(LC.t('reel.capEd.deleted', { mod: MOD + '' }));
    return true;
  }
  function capEdOpen(o) {
    if (CAPED && CAPED.id === o.id && CAPED.k === o.k) { CAPED.ta.focus(); return true; }
    capEdEnd(true); const orig = capEdVal(o.id, o.k); if (orig == null) return false;
    const c = store.clip(o.id), q = o.k >= 0 ? c.captions_auto[o.k] : null, caps = (store.settings().captions || {});
    const box = document.createElement('div'); box.id = 'rCapEd'; box.className = 'caped caped-' + o.mode; box.setAttribute('role', 'dialog'); box.setAttribute('aria-label', LC.t('reel.capEd.label')); box.dataset.layer = 'popover'; box.hidden = true;
    const ta = document.createElement('textarea'); ta.rows = 1; ta.spellcheck = false; ta.value = orig; ta.setAttribute('aria-label', LC.t('reel.capEd.label')); ta.setAttribute('aria-describedby', 'rCapEdHint');
    const hint = document.createElement('div'); hint.className = 'caped-hint'; hint.id = 'rCapEdHint';
    const notes = [LC.t('reel.capEd.keys')]; if (q && q.hide) notes.push(LC.t('reel.capEd.hidden')); if (caps.tr === true) notes.push(LC.t('reel.capEd.tr')); if (o.mode === 'mon') notes.push(LC.t('reel.capEd.box'));
    for (const t of notes) { const s = document.createElement('span'); s.textContent = t; hint.append(s); }
    box.append(ta, hint); document.body.append(box);
    const E = CAPED = { id: o.id, k: o.k, mode: o.mode, orig, box, ta, off: [] }; const done = () => { if (o.done) o.done(); };
    const fit = () => { if (CAPED !== E) return; ta.style.height = 'auto'; ta.style.height = (ta.scrollHeight + ta.offsetHeight - ta.clientHeight) + 'px'; o.place(box, ta); };
    const listen = (t, ev, f, cap) => { t.addEventListener(ev, f, cap); E.off.push(() => t.removeEventListener(ev, f, cap)); };
    E.fit = fit; const outside = ev => { if (box.contains(ev.target) || (o.keep && o.keep(ev))) return; capEdEnd(true); };   /* keep：按在變形框／把手上＝繼續改字 */
    listen(window, 'pointerdown', outside, true); listen(window, 'mousedown', outside, true); listen(window, 'wheel', ev => { if (!box.contains(ev.target)) capEdEnd(true); }, { capture: true, passive: true }); listen(window, 'resize', fit);
    ta.addEventListener('keydown', ev => {
      const mod = ev.metaKey || ev.ctrlKey; if (mod && String(ev.key).toLowerCase() === 's') return;   /* 存檔：交給外框（先 blur＝確定） */
      ev.stopPropagation(); if (ev.isComposing || ev.keyCode === 229) return;   /* 輸入法選字中的 Enter／Esc 給輸入法 */
      if (ev.key === 'Enter' && !ev.shiftKey) { ev.preventDefault(); capEdEnd(true); done(); } else if (ev.key === 'Escape') { ev.preventDefault(); capEdEnd(false); done(); } });
    ta.addEventListener('input', () => { emit('caped', { id: o.id, k: o.k }); fit(); });
    ta.addEventListener('blur', () => setTimeout(() => { if (CAPED === E && document.activeElement !== ta) capEdEnd(true); }, 0));   /* 切到別的 App 時焦點仍在框上＝不收 */
    E.off.push(store.on('story', () => { if (CAPED === E && capEdVal(E.id, E.k) !== E.orig) capEdEnd(false); }));   /* 編輯中那句被別處改掉（復原、AI、重新產生）＝收掉不覆蓋 */
    box.hidden = false; emit('caped', { id: o.id, k: o.k }); fit(); ta.focus({ preventScroll: true }); if (o.caret) { const i = o.caret(ta); ta.setSelectionRange(i, i); } else ta.select();
    return true;
  }
  /* 轉字卡：樣板 pk（v2 新樣板／舊 16 組／custom）＋字 → 一張字卡。v2＝文字放主欄位（title；沒有就照 CAP_MAIN 或第一欄），其他欄位清空；
     長句自動分行（用字幕斷行，一行不超過那欄字數；超過兩行＝每行放寬、整張縮小） */
  const CAP_MAIN = { ed_name: 'name', ed_place: 'place', ed_date: 'day', ed_quote: 'line1', ed_chat: 'msg1' };
  function capWrap(text, maxU) {
    const T = window.TLSHARED, u = T.capUnits(text); let ps = T.capSplit(text, maxU), size = 100;
    if (ps.length > 2) { const m2 = Math.ceil(u / 2) + 1; ps = T.capSplit(text, m2); size = Math.max(55, Math.round(100 * maxU / m2)); }
    return { text: (ps.length ? ps : [String(text).trim()]).join('\n'), lines: Math.max(1, ps.length), size };
  }
  function capCardMake(pk, txt, id, t, d) {
    const CR = window.CardRender, T2 = cardTpl2(pk), tm = { id, start_s: Math.max(0, Math.round(t * 1000) / 1000), dur: Math.max(0.3, Math.round(d * 1000) / 1000), x: CV().w / 2, y: Math.round(CV().h * 700 / 1920) };
    if (T2) { const base = CR.newCard(pk); if (!base) return null; capFill(base, pk, txt); const c = Object.assign(tm, cardPlace(pk), base); c.text = CR.text(c); return capFit(c); }
    const P = pk === 'custom' ? CARD_CUSTOM : CARD_PRESETS.find(p => p.k === pk) || CARD_PRESETS[0];
    return capFit(Object.assign(tm, capFill1({ style: clone(P.style) }, txt), { fx: { in: P.fx, out: 'fade' } }));
  }
  function capFill(c, pk, txt) {   /* v2：字放主欄位（自動分行），其他欄位清空；換樣式也走這裡（字才不會跑到別的欄位或被範例字取代） */
    const T2 = cardTpl2(pk), keys = Object.keys(c.fields || {}), mk = CAP_MAIN[pk] && keys.indexOf(CAP_MAIN[pk]) >= 0 ? CAP_MAIN[pk] : keys.indexOf('title') >= 0 ? 'title' : keys[0];
    const def = ((T2 && T2.fields) || []).find(f => f.key === mk) || {}, w = capWrap(txt, Math.max(4, +def.max || 10)); for (const k of keys) c.fields[k] = k === mk ? w.text : '';
    if (w.lines > 1) c.layers = (c.layers || []).map(L => L.type === 'text' && L.field === mk ? Object.assign({}, L, { multi: true }) : L);
    c.style = Object.assign({}, c.style || {}, { size: w.size }); return c;
  }
  function capFit(c) {   /* 轉出來的字卡太寬（超過畫面 ~90%）＝整張縮小（用渲染器量，跟監視器／輸出同一套版面） */
    const CR = window.CardRender; if (!CR || !CR.ready()) return c; const v2 = CR.isV2(c); let b; try { b = CR.bbox(v2 ? c : CR.migrateV1(c)); } catch (e) { return c; }
    const w = b[2] - b[0], MAXW = CV().land ? Math.round(CV().w * 0.7) : 970; if (!(w > MAXW)) return c; c.style = Object.assign({}, c.style || {});
    if (v2) c.style.size = Math.max(30, Math.floor((+c.style.size || 100) * MAXW / w)); else c.style.size = Math.max(24, Math.floor((+c.style.size || 96) * MAXW / w)); return c;
  }
  function capFill1(c, txt) {   /* v1（舊 16 組／自訂）：一行最多 12 字 */
    const st = c.style || {}, w = capWrap(txt, 12); if (st.font && window.TLSHARED && !window.TLSHARED.fontEntry(st.font)) st.font = '';
    if (w.size < 100) st.size = Math.round((+st.size || 96) * w.size / 100); c.style = st; c.text = w.text; return c;
  }
  const capCardText = c => !c ? '' : String(window.CardRender && window.CardRender.isV2(c) ? window.CardRender.text(c) : c.text || '').replace(/\s*\n\s*/g, ' ').trim();   /* 轉回字幕時比對用：去掉自動分行 */
  /* A5（D2）：V1 改了 → 疊加依 anchor 重算 start_s；anchor 的片段不在了＝改接同一時間的那段（不另開復原點：故事那一步的復原點已經記了改之前的 layers） */
  function layerSync() {
    if (!store.data || !window.ReelOverlay) return; const d = layDoc(); if (!d.items.length) return;
    const r = window.ReelOverlay.absTimes(store.story, d); if (JSON.stringify(r.doc.items) === JSON.stringify(d.items)) return;
    d.items = r.doc.items; if (r.moved.length) toast(LC.t('reel.ov.reanchor'));
    emit('music', { label: LC.t('reel.ov.sync'), info: true });
  }
  function afterMusic(label) {
    const lk = capLinkSync('cards'); if (lk && lk.sCh) { if (store.data) store.data.story = store.story; emit('story', { label, info: true }); }   /* reelcard：挪字卡＝記新的相對位置；刪字卡＝那句恢復成字幕 */
    if (store.sel.kind === 'music' && !store.music(store.sel.id)) store.select(null);
    if (store.sel.kind === 'voice' && !voiceArr().some(v => v.id === store.sel.id)) store.select(null);
    if (store.sel.kind === 'card' && !store.card(store.sel.id)) store.select(null);
    if (store.sel.kind === 'ov' && !store.ovItem(store.sel.id)) store.select(null);
    const g = store.data && store.data.beat_grid; if (g && g.music && !store.music(g.music)) g.music = null;   /* 節拍格指到被移除的音樂 → 清掉 */
    emit('music', { label }); updateUndo(); scheduleSave();
  }

  /* ---------- 延遲存檔（400ms）→ reel_edit ---------- */
  function scheduleSave() { SAVE.seq++; SAVE.dirty = true; setSave(LC.t('reel.shell.s.scheduleSave.01'), 'dirty'); clearTimeout(SAVE.timer); SAVE.timer = setTimeout(doSave, 400); }
  async function doSave() {
    if (SAVE.busy) { clearTimeout(SAVE.timer); SAVE.timer = setTimeout(doSave, 150); return; }
    SAVE.busy = true; const seq = SAVE.seq; const sent = clone(store.story); setSave(LC.t('reel.shell.s.doSave.01'), 'busy');
    const args = { op: 'save', story: sent }; if (store.data && store.data.proj) args.project = store.data.proj; if (SAVE.sig !== undefined) args.base_sig = SAVE.sig;   /* 稽核 #7：帶發出時的專案，main 不用排到時的全域 PROJECT */
    if (store.data && Array.isArray(store.data.music)) { args.music = store.data.music.map(m => Object.assign({ id: m.id, file: m.file, start_s: m.start_s || 0, in_s: m.in_s || 0, gain_db: m.gain_db || 0, mute: !!m.mute }, m.fade_in != null ? { fade_in: m.fade_in } : {}, m.fade_out != null ? { fade_out: m.fade_out } : {}, m.fade_in_curve ? { fade_in_curve: m.fade_in_curve } : {}, m.fade_out_curve ? { fade_out_curve: m.fade_out_curve } : {}, m.beats_user ? { beats_user: { mul: m.beats_user.mul, bpm: m.bpm, beats: m.beats, downbeats: m.downbeats } } : {}, m.lic ? { lic: m.lic } : {}));   /* beats_user：使用者按了 BPM ×2／÷2 的修正版節拍（後端若要保留就存起來，reel_data 讀回時覆蓋快取的 beats） */ args.beat_grid = clone(store.data.beat_grid || DEF_GRID()); }
    if (store.data && Array.isArray(store.data.voice)) args.voice = window.TLSHARED.AUDFX.voiceDoc(store.data.voice);   /* v0.5.21 旁白軌；aud1：人聲優化（沒動過不帶欄位） */
    if (store.data && Array.isArray(store.data.cards)) args.cards = clone(store.data.cards);   /* kacha-44 字卡 */
    if (store.data && store.data.layers) args.layers = clone(layDoc());   /* A5 疊加影像軌 */
    let j; try { j = await pcall('reel_edit', args); } catch (e) { j = { ok: false, error: String(e && e.message || e) }; }
    SAVE.busy = false;
    if (j && j.conflict) { await adoptExternal(j, seq, args); return; }
    if (j && j.ok && typeof j.story_sig === 'string') SAVE.sig = j.story_sig;
    if (!j || !j.ok) { console.error('[reel] 故事沒存到：' + errOf(j)); setSave(LC.t('reel.shell.c.doSave.01', { errOf: errOf(j) + '' }), 'err'); toast(LC.t('reel.shell.c.doSave.02', { errOf: errOf(j) + '' })); emit('saved', { ok: false, error: j && j.error }); return; }   /* blank：console.error＝preview console 轉記進 app.log */
    if (seq === SAVE.seq) {
      SAVE.dirty = false;
      if (Array.isArray(j.story) && JSON.stringify(j.story) !== JSON.stringify(store.story)) { store.story = stripGainKf(j.story); if (store.data) store.data.story = store.story; markUsed(); emit('story', { label: LC.t('reel.shell.s.setSettings.02'), fromSave: true }); updateMeter(); }   /* 後端校正過（例如吸到影格）就採用；期間又有新編輯則不蓋 */
      setSave(LC.t('reel.shell.c.doSave.03', { toLocaleTimeString: (new Date().toLocaleTimeString('zh-TW', { hour12: false })) + '' }), 'ok');   /* 自動存＝「已存」；Ctrl+S 手動存＝「已存檔 HH:MM」（saveNow） */
    }
    emit('saved', { ok: true, total_s: j.total_s });
  }
  /* saveguard：存檔時發現故事檔被外部改過（reel_edit 回 conflict、沒有寫入）→ 本機未存編輯已由後端另存備份；
     期間又有新編輯就再另存一份；然後採用外部版本（load(true) 會把改之前的本機版放進復原堆疊，Ctrl+Z 也找得回來）。兩邊資料都不丟。 */
  async function adoptExternal(j, seq, sentArgs) {
    console.warn('[reel] 故事檔被外部改過，沒有覆蓋；本機編輯備份：' + (j.backup_file || ''));
    let bf = j.backup_file || '';
    if (seq !== SAVE.seq) {
      const a2 = { op: 'local_backup', story: clone(store.story) }; if (sentArgs && sentArgs.project) a2.project = sentArgs.project;
      if (store.data) { a2.music = clone(musicArr()); a2.voice = clone(voiceArr()); a2.cards = clone(cardArr()); a2.layers = clone(layDoc()); a2.beat_grid = clone(store.data.beat_grid || DEF_GRID()); }   /* sgclean 🟢7：第二份備份用「現在」的各軌＋beat_grid（不是送出時的舊值） */
      else ['music', 'voice', 'cards', 'layers'].forEach(k => { if (sentArgs && sentArgs[k] !== undefined) a2[k] = sentArgs[k]; });
      try { const b = await pcall('reel_edit', a2); if (b && b.backup_file) bf = b.backup_file; } catch (e) {}
    }
    clearTimeout(SAVE.timer); SAVE.timer = null; SAVE.dirty = false; SAVE.conflict = bf;   /* sgclean 🔴1：不清 SAVE.sig——load(true) 失敗或期間又有編輯時，下一次存檔仍帶舊簽章＝再判衝突、再備份，不會無保護蓋掉外部版；load 採用磁碟版才更新簽章 */
    const name = String(bf).split(/[\\/]/).pop();
    setSave(LC.t('reel.shell.c.conflict.01', { name: name + '' }), 'warn'); toast(LC.t('reel.shell.c.conflict.02', { name: name + '' }), { ms: 8000 });
    emit('saved', { ok: false, conflict: true, backup: bf });
    { const sup = suppressLoadUndo; suppressLoadUndo = false; try { await load(true); } catch (e) {} finally { suppressLoadUndo = sup; } }   /* sgclean 🟢6：AI 邊做邊演 sync 裡碰到衝突也要把本機版推進復原堆疊 */
    if (!SAVE.dirty && !SAVE.busy) setSave(LC.t('reel.shell.c.conflict.01', { name: name + '' }), 'warn');   /* load 會把狀態字清掉；留著提醒（點開看全文） */
  }
  function setSave(t, kind) {   /* kind：dirty 未存／busy 存檔中／ok 已存／err 沒存到／warn 提醒；窄寬時只剩圖示（CSS），完整文字在 title */
    const e = $('rSave'); e.dataset.st = t ? (kind || '') : ''; e.classList.toggle('err', kind === 'err'); e.title = t; e.setAttribute('aria-label', t);
    e.innerHTML = '<i></i><span></span>'; e.lastChild.textContent = t;
    if ((kind === 'warn' || kind === 'err') && t) { e.tabIndex = 0; e.setAttribute('role', 'button'); } else { e.removeAttribute('tabindex'); e.removeAttribute('role'); }   /* blank：沒存到也可點開看全文 */   /* 有提醒＝可點開（2026-11-16 作者：點「N 個提醒」沒反應） */
  }
  /* polish88 A15：確認彈窗（#rPop）出現在觸發按鈕附近——預設在按鈕下方、左緣對齊按鈕；下面放不下就翻到上方、再放不下夾進視窗；左右也夾進視窗。
     先顯示再量大小、同一段程式碼內定位完（監視器遮擋通則的 MutationObserver 是微任務，看到的是定位後的矩形）。沒有按鈕（null）＝右上。 */
  function popNear(p, a) {
    p.style.width = ''; p.style.top = ''; p.style.left = ''; p.style.position = 'fixed'; p.hidden = false;
    const M = 8, w = p.offsetWidth, h = p.offsetHeight, r = a && a.getBoundingClientRect ? a.getBoundingClientRect() : null;
    let x, y;
    if (!r || !(r.width || r.height)) { x = innerWidth - M - w; y = 46; }
    else { x = r.left; y = r.bottom + 6; if (y + h > innerHeight - M) y = r.top - 6 - h; }
    x = Math.max(M, Math.min(innerWidth - M - w, x)); y = Math.max(M, Math.min(innerHeight - M - h, y));
    p.style.left = Math.round(x) + 'px'; p.style.top = Math.round(y) + 'px';
  }
  window.ReelPopNear = popNear;
  /* 確認小框同一版型（designall b2，同 cardask.html）：標題（動作＋對象＋？）→ 一行 lead → 灰字補充 → 右下並排〔取消〕〔主鈕〕；按鈕 id 仍是 popNo／popGo */
  window.ReelAskHtml = function (o) {
    const e = v => String(v == null ? '' : v).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
    return '<b>' + e(o.title) + '</b>' + (o.lead ? '<p class="pl">' + e(o.lead) + '</p>' : '') + (o.note ? '<p class="pn">' + e(o.note) + '</p>' : '') +
      '<div class="row"><button class="btn" id="popNo"' + (o.noAttr || '') + '>' + e(o.no) + '</button><button class="btn pri" id="popGo"' + (o.goAttr || '') + '>' + e(o.go) + '</button></div>';
  };
  /* 提醒清單：點 #rSave（狀態 warn）→ rPop 列出每一條；同一句原因（「：」後面）重複 ≥2 次合併成「原因：N 個檔」，點開看檔名。只改顯示，store.data.warnings 不動；Esc／點外面關閉 */
  const SAVE_TX = {   /* blank：存檔狀態彈出框（點頂列紅色「沒存到」） */
    errHead: LC.t('reel.shell.save.errHead'),                          // 彈出框標題（≤8 字）
    errLog: LC.t('reel.shell.save.errLog'),   // 彈出框底下說明（一句）
  };
  function groupWarns(ws) {
    const g = new Map(), out = [];
    for (const w of ws) { const i = String(w).indexOf('：'); if (i < 1) { out.push({ t: String(w) }); continue; } const r = w.slice(i + 1); if (!g.has(r)) { const o = { r, fs: [], all: [] }; g.set(r, o); out.push(o); } const o = g.get(r); o.fs.push(w.slice(0, i)); o.all.push(w); }
    return out.map(o => o.t != null ? o : o.fs.length > 1 ? o : { t: o.all[0] });
  }
  function warnPop() {
    const e = $('rSave'), p = $('rPop'); if (e.dataset.st !== 'warn' && e.dataset.st !== 'err') return;
    if (!p.hidden && p.dataset.k === 'warn') { p.hidden = true; return; }
    if (e.dataset.st === 'err') {   /* blank：「沒存到：…」窄寬只剩省略號 → 點開看完整原因（可複製） */
      p.dataset.k = 'warn'; p.style.position = ''; p.style.top = ''; p.style.width = 'min(460px, calc(100vw - 16px))'; p.innerHTML = '<b></b><div class="wl" style="max-height:50vh;overflow:auto;user-select:text;-webkit-user-select:text;white-space:pre-wrap"></div>';
      p.firstChild.textContent = SAVE_TX.errHead; p.lastChild.textContent = String(e.title || '').replace(/^沒存到：/, '') + '\n\n' + SAVE_TX.errLog;
      p.style.left = Math.max(8, Math.min(innerWidth - 8 - Math.min(460, innerWidth - 16), e.getBoundingClientRect().left)) + 'px'; p.hidden = false; return; }
    const ws = (store.data && store.data.warnings) || [], L = groupWarns(ws), esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
    p.dataset.k = 'warn'; p.style.position = ''; p.style.top = ''; p.style.width = 'min(460px, calc(100vw - 16px))';
    p.innerHTML = '<b>' + esc(LC.t('reel.x.shell.002', { n: ws.length + '' })) + '</b><div class="wl" style="max-height:50vh;overflow:auto;user-select:text;-webkit-user-select:text">' + L.map(o => o.t != null ? '<div class="wi">' + esc(o.t) + '</div>' : '<details class="wi"><summary>' + esc(LC.t('reel.x.shell.003', { r: o.r + '', n: o.fs.length + '' })) + '</summary>' + o.fs.map(f => '<div>' + esc(f) + '</div>').join('') + '</details>').join('') + '</div>';
    p.style.left = Math.max(8, Math.min(innerWidth - 8 - Math.min(460, innerWidth - 16), e.getBoundingClientRect().left)) + 'px'; p.hidden = false;
  }
  $('rSave').addEventListener('click', warnPop);
  $('rSave').addEventListener('keydown', ev => { if ((ev.key === 'Enter' || ev.key === ' ') && /^(warn|err)$/.test($('rSave').dataset.st)) { ev.preventDefault(); ev.stopPropagation(); warnPop(); } });
  document.addEventListener('mousedown', ev => { const p = $('rPop'); if (!p.hidden && p.dataset.k === 'warn' && !p.contains(ev.target) && !$('rSave').contains(ev.target)) p.hidden = true; });
  window.addEventListener('beforeunload', () => { if (SAVE.dirty) { clearTimeout(SAVE.timer); doSave(); } });
  async function flushSave() {   /* 等進行中的存檔、把未存的編輯立刻存掉；回傳錯誤字串（null＝都存好了）。saveNow、重新整理共用 */
    for (let i = 0; i < 5 && (SAVE.dirty || SAVE.busy); i++) {
      clearTimeout(SAVE.timer); SAVE.timer = null;
      for (let k = 0; k < 200 && SAVE.busy; k++) await new Promise(r => setTimeout(r, 50));
      if (SAVE.busy) break; if (!SAVE.dirty) break;
      const seq = SAVE.seq; await doSave(); if (SAVE.dirty && seq === SAVE.seq) return LC.t('reel.shell.c.flushSave.01', { replace: (($('rSave').title || '').replace(/^沒存到：/, '')) + '' });   /* 寫失敗：不再重試 */
    }
    return (SAVE.dirty || SAVE.busy) ? LC.t('reel.shell.s.flushSave.01') : null;
  }
  let saveP = null;
  function saveNow() {   /* Ctrl+S（2026-11-08，同訪談 saveNow）：輸入框先 blur（change 送出）→ 清掉延遲存檔立刻 doSave 並等完成 → autosave_manual 存一份手動版本；進行中再按＝同一次 */
    if (saveP) return saveP;
    return (saveP = (async () => {
      const a = document.activeElement; if (a && a !== document.body && (a.isContentEditable || /^(INPUT|TEXTAREA)$/.test(a.tagName))) { a.blur(); await new Promise(r => setTimeout(r, 0)); }
      SAVE.conflict = null; let j = null; const ferr = await flushSave(); if (ferr) j = { error: ferr };
      if (!j && SAVE.conflict) { const bf = SAVE.conflict; SAVE.conflict = null; window.__lastManualSave = { ok: false, conflict: true, backup: bf }; return window.__lastManualSave; }   /* sgclean 🟡3：衝突＝編輯沒存進去，不顯示「已存檔」、不蓋衝突提醒（頂列／吐司已由 adoptExternal 顯示） */
      if (!j) { try { j = await window.APP.call('autosave_manual', {}); } catch (e) { j = { error: String(e && e.message || e) }; } }
      window.__lastManualSave = j;
      if (!j || !j.ok) toast(LC.t('reel.shell.c.saveNow.01', { v: ((j && j.error) || LC.t('reel.shell.s.saveNow.01')) + '' }));
      else { const hm = new Date().toTimeString().slice(0, 5); setSave(LC.t('reel.shell.c.saveNow.02', { hm: hm + '' }), 'ok'); toast(LC.t('reel.shell.c.saveNow.02', { hm: hm + '' })); }
      return j;
    })().finally(() => { saveP = null; }));
  }
  window.saveNow = saveNow;   /* 選單「存檔」（main.js menuSave）與測試用 */
  store.flushSave = flushSave;   /* kacha-58：監視器做整支預覽前先把未存的編輯存掉（reel_render 讀磁碟上的 story.json） */

  /* ---------- 頂列：長度計、復原鈕、監視器模式 ---------- */
  function updateMeter() {
    const T = store.data && store.data.target; const el = $('rMeter');
    if (!T || !T.seconds) { el.className = 'meter empty'; $('rMeterNum').textContent = '— / —'; return; }
    const tot = store.total(), tgt = T.seconds, tol = T.tolerance != null ? T.tolerance : 0.1; const d = tot - tgt;
    const cls = !store.story.length ? 'empty' : Math.abs(d) <= tol + 1e-6 ? 'ok' : d > 0 ? 'over' : 'under';
    el.className = 'meter ' + cls;
    if (tgtEditing) return;   /* 正在輸入目標秒數：不要蓋掉輸入框 */
    $('rMeterNum').innerHTML = '<b>' + tot.toFixed(1) + '</b> / <button type="button" class="tgt" id="rMeterTgt" title="' + LC.t('reel.x.shell.004', { min: T_MIN + '', max: T_MAX + '' }) + '" aria-label="' + LC.t('reel.x.shell.005', { t: fmtSec(tgt) + '' }) + '">' + fmtSec(tgt) + ' s</button>';
    $('rMeterTgt').onclick = editTarget;
    $('rMeterFill').style.width = Math.min(100, tot / (tgt * 1.5) * 100) + '%'; $('rMeterTick').style.left = 'calc(' + (100 / 1.5) + '% - 1px)';
    $('rMeterSt').textContent = cls === 'empty' ? LC.t('reel.shell.s.updateMeter.01') : cls === 'ok' ? LC.t('reel.shell.s.updateMeter.02') : cls === 'over' ? LC.t('reel.shell.c.updateMeter.01', { toFixed: d.toFixed(1) + '' }) : LC.t('reel.shell.c.updateMeter.02', { toFixed: ((-d).toFixed(1)) + '' });
    el.title = LC.t('reel.shell.c.updateMeter.03', { toFixed: tot.toFixed(2) + '', tgt: tgt + '', tol: tol + '', length: store.story.length + '' });
  }
  function updateUndo() {
    const u = H.undo[H.undo.length - 1], r = H.redo[H.redo.length - 1];
    $('bUndo').disabled = !u; $('bRedo').disabled = !r;
    $('bUndo').title = LC.t('reel.shell.c.updateUndo.01', { v: (u ? LC.t('shared.x.quote', { s: u.label + '' }) : '') + '', MOD: MOD + '' }); $('bRedo').title = LC.t('reel.shell.c.updateUndo.02', { v: (r ? LC.t('shared.x.quote', { s: r.label + '' }) : '') + '', v2: (MAC ? '⌘⇧Z' : 'Ctrl+Shift+Z' + LC.t('shared.x.sepSlash') + 'Ctrl+Y') + '' });
  }
  function syncViewBtns() {}

  /* ---------- 目標秒數：點頂列「/ 20 s」變輸入框；Enter 送 reel_edit op 'target'、Esc 取消；3～180 ---------- */
  const T_MIN = 3, T_MAX = 180; let tgtEditing = false;
  async function setTarget(sec) {
    sec = Math.round(Number(sec) * 10) / 10;
    if (!isFinite(sec) || sec < T_MIN || sec > T_MAX) return { ok: false, error: LC.t('reel.shell.c.setTarget.01', { T_MIN: T_MIN + '', T_MAX: T_MAX + '' }) };
    let j; try { j = await pcall('reel_edit', { op: 'target', seconds: sec }); } catch (e) { j = { ok: false, error: String(e && e.message || e) }; }
    if (!j || !j.ok) return { ok: false, error: errOf(j) };
    let T = j.target;
    if (!T || !T.seconds) { try { const d = await pcall('reel_data', { reload: false, quiet: true }); T = d && d.target; } catch (e) {} }   /* 重讀 target */
    if (!T || !T.seconds) T = Object.assign({}, store.data.target, { seconds: sec });
    store.data.target = Object.assign({}, store.data.target, T);
    updateMeter(); emit('target', store.data.target); layoutChanged();
    return { ok: true, target: store.data.target };
  }
  function editTarget() {
    const T = store.data && store.data.target; if (!T || $('rTgtIn')) return;
    const box = $('rMeterTgt'); const old = T.seconds;
    const inp = document.createElement('input'); inp.id = 'rTgtIn'; inp.type = 'number'; inp.min = T_MIN; inp.max = T_MAX; inp.step = '1'; inp.value = String(+old.toFixed(1));
    inp.setAttribute('aria-label', LC.t('reel.shell.c.editTarget.01', { T_MIN: T_MIN + '', T_MAX: T_MAX + '' })); inp.title = LC.t('reel.shell.c.editTarget.02', { T_MIN: T_MIN + '', T_MAX: T_MAX + '' });
    tgtEditing = true; box.replaceChildren(inp, document.createTextNode(' s')); box.classList.add('editing'); inp.focus(); inp.select();
    let done = false;
    const close = () => { done = true; tgtEditing = false; updateMeter(); };
    inp.addEventListener('keydown', async ev => {
      ev.stopPropagation();
      if (ev.key === 'Escape') { ev.preventDefault(); close(); $('rMeterTgt').focus(); return; }
      if (ev.key !== 'Enter') return;
      ev.preventDefault(); const v = Math.round(Number(inp.value) * 10) / 10;
      if (!isFinite(v) || v < T_MIN || v > T_MAX) { inp.classList.add('bad'); toast(LC.t('reel.shell.c.setTarget.01', { T_MIN: T_MIN + '', T_MAX: T_MAX + '' })); return; }
      if (Math.abs(v - old) < 0.05) { close(); $('rMeterTgt').focus(); return; }
      done = true; inp.disabled = true; const r = await setTarget(v); tgtEditing = false; updateMeter();
      if (!r.ok) { toast(LC.t('reel.shell.c.editTarget.03', { error: r.error + '' })); } else toast(LC.t('reel.shell.c.editTarget.04', { fmtSec: fmtSec(r.target.seconds) + '' }));
      $('rMeterTgt').focus();
    });
    inp.addEventListener('input', () => inp.classList.remove('bad'));
    inp.addEventListener('blur', () => { if (!done) close(); });
  }
  const errOf = j => (j && (j.error || (Array.isArray(j.errors) && j.errors.length && j.errors.join(LC.t('shared.x.sepSemi'))))) || LC.t('reel.shell.s.errOf.01');
  const fmtSec = v => (+v).toFixed(v % 1 ? 1 : 0);

  /* W5 #10：常用音樂（跨專案，main.js S.music_used；依次數→最近）。面板最上方列出（這個專案已加的不列），點一下＝加入 */
  const musicUsedL = { items: [], at: 0, busy: false };
  async function musicUsedGet() {
    if (musicUsedL.busy || !window.APP || !window.APP.call) return; musicUsedL.busy = true; musicUsedL.at = Date.now();
    let j = null; try { j = await window.APP.call('music_used', {}); } catch (e) {} musicUsedL.busy = false;
    const L = (j && Array.isArray(j.items)) ? j.items : []; if (JSON.stringify(L) !== JSON.stringify(musicUsedL.items)) { musicUsedL.items = L; if (drawer === 'music') drawRender(); }
  }
  /* ---------- 加入音樂（左欄「音樂」面板）：選音訊檔 → reel_edit music_add → 重讀資料 ---------- */
  const AUDIO_EXT = ['mp3', 'wav', 'm4a', 'aac', 'aif', 'aiff', 'flac', 'ogg', 'opus', 'caf', 'mp4', 'mov'];
  async function addMusic(given, opt) {   /* opt（ui87 聲音庫）：{kind:'sfx'}＝音效，放在播放頭；音樂照舊從開頭 */
    if (!store.data) return; const sfx = !!(opt && opt.kind === 'sfx');
    let p = given ? { path: given } : null; if (!p) try { p = await window.APP.call('pick', { kind: 'file', title: LC.t('reel.shell.s.addMusic.01'), start: store.data.proj || undefined, filters: [{ name: LC.t('reel.shell.s.addMusic.02'), extensions: AUDIO_EXT }] }); } catch (e) { toast(LC.t('reel.shell.c.addMusic.01', { v: (e && e.message || e) + '' })); return; }
    if (p && p.error) { toast(LC.t('reel.shell.c.addMusic.02', { error: p.error + '' })); return; }
    const file = p && (p.path || (Array.isArray(p.paths) && p.paths[0])); if (!file) return;
    musicBusy = true; drawRender(); toast(sfx ? SND_TX.addingSfx : LC.t('reel.shell.s.addMusic.03'));
    let j; try { j = await pcall('reel_edit', Object.assign({ op: 'music_add', file }, sfx ? { kind: 'sfx', start_s: Math.round((store.view.t || 0) * 1000) / 1000 } : {})); } catch (e) { j = { ok: false, error: String(e && e.message || e) }; }
    musicBusy = false; drawRender();
    if (!j || !j.ok) { toast(LC.t('reel.shell.c.addMusic.03', { errOf: errOf(j) + '' })); return; }
    if (SAVE.dirty) { clearTimeout(SAVE.timer); await doSave(); }
    keepMusicUndo = true; selAfterLoad = j.music && j.music.id || null; musicUsedL.at = 0;
    await load(true);
    const nm0 = (j.music && (j.music.name || j.music.rel)) || file.split(/[\\/]/).pop();
    toast(sfx ? SND_TX.addedSfx.replace('{name}', nm0).replace('{t}', fmtSec(store.view.t || 0)) : LC.t('reel.shell.c.addMusic.04', { nm0: nm0 + '' }));
    return true;   /* A5 L1：回 true＝套用成功，由共用庫頭記進最近使用 */
  }
  /* 移除音樂（屬性面板呼叫）：reel_edit music_remove → 重讀 */
  async function removeMusic(id) {
    if (SAVE.dirty) { clearTimeout(SAVE.timer); await doSave(); }
    let j; try { j = await pcall('reel_edit', { op: 'music_remove', id }); } catch (e) { j = { ok: false, error: String(e && e.message || e) }; }
    if (!j || !j.ok) { toast(LC.t('reel.shell.c.removeMusic.01', { errOf: errOf(j) + '' })); return false; }
    if (store.sel.kind === 'music' && store.sel.id === id) store.select(null);
    keepMusicUndo = true; await load(true); toast(LC.t('reel.shell.s.removeMusic.01')); return true;
  }
  let musicBusy = false;
  $('bUndo').onclick = () => store.undo(); $('bRedo').onclick = () => store.redo();
  $('bReload').onclick = () => load(true);
  store.act('data.reload', () => { load(true); return true; });   /* 素材庫加了檔案後重讀 */
  $('bExport').onclick = async () => { let j; try { j = await window.APP.call('open_export'); } catch (e) { j = { error: String(e) }; } if (!j || j.error) toast(LC.t('reel.shell.c.onclick.01', { v: (j && j.error ? LC.t('shared.x.colonTail', { s: j.error + '' }) : '') + '' })); };
  $('bAuto').onclick = ev => askAuto(ev.currentTarget);   /* 頂列這顆不顯示（fx1）：引導卡與 AI 叫用仍點它 */
  function askAuto(anchor) {   /* 〔自動排片〕：分析流程那列的執行鈕與（隱藏的）#bAuto 共用；時間軸有片段才先確認 */
    const p = $('rPop'); if (!p.hidden && p.dataset.k === 'auto') { p.hidden = true; return; }
    const n = store.story.length; if (!n) { p.hidden = true; autoArrange(); return; }   /* 故事是空的：不用確認，直接排 */
    p.dataset.k = 'auto'; p.innerHTML = window.ReelAskHtml({ title: LC.t('reel.shell.auto.askTitle', { n: n + '' }), lead: LC.t('reel.shell.auto.askLead'), note: LC.t('reel.shell.auto.askNote', { mod: MOD }), no: LC.t('reel.shell.auto.cancel'), go: LC.t('reel.shell.auto.go') });
    popNear(p, anchor);   /* polish88 A15：出現在〔自動排片〕按鈕附近；壓到監視器時由通則（monitor.js POP_SEL）藏 mpv */
    $('popNo').onclick = () => { p.hidden = true; }; $('popGo').onclick = () => { p.hidden = true; autoArrange(); };
  }
  async function autoArrange() {
    keepForUndo = clone(store.story);
    autoLive = await liveFlag();   /* A8 S7：設定「AI 邊做邊演」開＝重排完不是整份換掉，而是一段一段飛進時間軸；關＝照舊 */
    const j = await window.APP.call('run_step', { action: 'from', step: 'windows' });
    if (j && j.error) { toast(LC.t('reel.shell.c.autoArrange.01', { error: j.error + '' })); keepForUndo = null; autoLive = false; return; }
    toast(LC.t('reel.shell.s.autoArrange.01')); setDrawer('flow'); pollFlow(true);
  }
  const liveFlag = async () => { try { const r = await window.APP.call('ai_live_get'); return !!(r && r.on); } catch (e) { return false; } };   /* 設定「AI 邊做邊演」（exp_ai_live，預設關；環境變數 EDITDESK_AI_LIVE 可蓋過） */
  /* 測試用（reeltest aistage）：不跑真的分析流程（VLM 要幾分鐘），直接把「排片後的故事」寫成 AI／流程剛寫好的檔案，再走 autoArrange 重讀的同一條路（keepForUndo → load → 比對 → 舞台） */
  window.__autoArrangeSim = async (story, o) => { keepForUndo = clone(store.story); autoLive = o && o.live != null ? !!o.live : await liveFlag(); const wr = await pcall('reel_edit', { op: 'save', story }); if (!wr || !wr.ok) { keepForUndo = null; autoLive = false; return { ok: false, error: wr && wr.error }; } await load(true); return { ok: true, live: autoLive }; };
  let keepForUndo = null, autoLive = false;
  const AUTO_CHAIN = ['windows', 'select', 'speech', 'decide', 'pacing'];   /* 〔自動排片〕從「候選片段」跑到「節奏段數」（pacing 才產生 cutlist_draft／故事） */
  let keepMusicUndo = false, selAfterLoad = null;   /* 加／移除音樂後重讀：復原堆疊保留（加音樂本身不進復原，移除可用左欄「音樂」再加） */   /* 自動排片前的故事：重新載入後放進復原堆疊，⌘Z 可回到排片前 */

  /* ---------- 左欄功能直欄＋滑出面板（kacha-43 第②批）、右欄收合 ----------
     drawer＝目前滑出的面板（null＝收起；同時只開一個）。點直欄同一顆或 Esc 收起；使用者手動開關記在 localStorage 'reel.drawer'。
     舊設定轉換：沒有 'reel.drawer' 時看舊的 'reel.panel.bin'（素材庫收合）——closed＝面板收起、open＝開「素材」；直欄永遠在，舊設定不會把版面卡住。
     body.bin-closed＝面板收起（格線那欄 0）；右欄照舊 insp-closed（34px 把手）。 */
  const stripGainKf = list => { for (const c of list || []) if (c && c.kf && c.kf.gain_db) { delete c.kf.gain_db; if (!Object.keys(c.kf).length) delete c.kf; } return list; };   /* 音量不做關鍵影格（2026-11-17 作者）：舊檔讀到就忽略 */
  const AUTO_W = { bin: 1180, insp: 1000 };
  /* 字卡預設樣式（kacha-44；示意圖 4：標題、綜藝、手寫、底框＋黃字、簡約）。font＝core/fonts.json 的內建字體 id（這台沒有＝系統預設粗體）；綜藝沿用 wt_frame「綜藝」字幕的雙色＋咖啡色粗邊＋立體陰影 */
  const CARD_PRESETS = [
    { k: 'title', name: LC.t('reel.shell.s.top.01'), sample: LC.t('reel.shell.s.top.02'), fx: 'pop', style: { font: 'gensenrounded2-tw-h', size: 110, color: '#FFFFFF', color2: '', bw: 6, bc: '#1A1A1A', box: false, box_color: '#000000', box_alpha: 0.6, radius: 16, shadow: 'soft' } },
    { k: 'variety', name: LC.t('reel.shell.s.top.03'), sample: LC.t('reel.shell.s.top.04'), fx: 'pop', style: { font: 'chiron-hei-hk-h', size: 120, color: '#FFA01E', color2: '#EE5418', bw: 12, bc: '#3A2216', box: false, box_color: '#000000', box_alpha: 0.6, radius: 16, shadow: '3d' } },
    { k: 'hand', name: LC.t('reel.shell.s.top.05'), sample: LC.t('reel.shell.s.top.06'), fx: 'type', style: { font: 'jasonhandwriting3', size: 104, color: '#FFFFFF', color2: '', bw: 0, bc: '#1A1A1A', box: false, box_color: '#000000', box_alpha: 0.6, radius: 16, shadow: 'soft' } },
    { k: 'box', name: LC.t('reel.shell.s.top.07'), sample: LC.t('reel.shell.s.top.08'), fx: 'fade', style: { font: 'gensekigothic2-tw-b', size: 88, color: '#111111', color2: '', bw: 0, bc: '#1A1A1A', box: true, box_color: '#FFFFFF', box_alpha: 1, radius: 18, shadow: 'none' } },
    { k: 'yellow', name: LC.t('reel.shell.s.top.09'), sample: LC.t('reel.shell.s.top.10'), fx: 'zoom', style: { font: 'gensekigothic2-tw-b', size: 100, color: '#FFDE00', color2: '', bw: 7, bc: '#000000', box: false, box_color: '#000000', box_alpha: 0.6, radius: 16, shadow: 'soft' } },
    { k: 'plain', name: LC.t('reel.shell.s.top.11'), sample: LC.t('reel.shell.s.top.12'), fx: 'slide', style: { font: 'lxgw-neo-xihei', size: 80, color: '#FFFFFF', color2: '', bw: 0, bc: '#1A1A1A', box: true, box_color: '#000000', box_alpha: 0.45, radius: 12, shadow: 'none' } },
    /* kacha-49 第④批：再加 10 組，共 16 格（示意圖 shot_5）；欄位同上，點進去參數照樣可調 */
    { k: 'neon', name: LC.t('reel.shell.s.top.13'), sample: LC.t('reel.shell.s.top.14'), fx: 'fade', style: { font: 'yozai-medium', size: 100, color: '#FFFFFF', color2: '', bw: 4, bc: '#2BB8D6', box: false, box_color: '#000000', box_alpha: 0.6, radius: 16, shadow: 'soft' } },
    { k: 'red', name: LC.t('reel.shell.s.top.15'), sample: LC.t('reel.shell.s.top.16'), fx: 'pop', style: { font: 'gensekigothic2-tw-b', size: 92, color: '#FFFFFF', color2: '', bw: 0, bc: '#1A1A1A', box: true, box_color: '#D9342B', box_alpha: 1, radius: 10, shadow: 'none' } },
    { k: 'blue', name: LC.t('reel.shell.s.top.17'), sample: LC.t('reel.shell.s.top.18'), fx: 'zoom', style: { font: 'chiron-hei-hk-h', size: 104, color: '#FFFFFF', color2: '', bw: 10, bc: '#2D6FD0', box: false, box_color: '#000000', box_alpha: 0.6, radius: 16, shadow: '3d' } },
    { k: 'retro', name: LC.t('reel.shell.s.top.19'), sample: LC.t('reel.shell.s.top.20'), fx: 'fade', style: { font: 'chocolate-classical-sans', size: 96, color: '#6B3B1D', color2: '', bw: 0, bc: '#1A1A1A', box: true, box_color: '#F6E3B4', box_alpha: 1, radius: 8, shadow: 'none' } },
    { k: 'sticker', name: LC.t('reel.shell.s.top.21'), sample: LC.t('reel.shell.s.top.22'), fx: 'pop', style: { font: 'lxgw-marker-gothic', size: 110, color: '#111111', color2: '', bw: 0, bc: '#1A1A1A', box: true, box_color: '#FFE14D', box_alpha: 1, radius: 14, shadow: 'soft' } },
    { k: 'grad', name: LC.t('reel.shell.s.top.23'), sample: LC.t('reel.shell.s.top.24'), fx: 'slide', style: { font: 'wdxl-lubrifont-tc', size: 112, color: '#FFD24D', color2: '#FF7A59', bw: 6, bc: '#3A2216', box: false, box_color: '#000000', box_alpha: 0.6, radius: 16, shadow: 'soft' } },
    { k: 'pixel', name: LC.t('reel.shell.s.top.25'), sample: 'LEVEL UP', fx: 'type', style: { font: 'cubic-11', size: 96, color: '#7DFFB0', color2: '', bw: 6, bc: '#0A4A2A', box: false, box_color: '#000000', box_alpha: 0.6, radius: 16, shadow: '3d' } },
    { k: 'heavy', name: LC.t('reel.shell.s.top.26'), sample: 'WOW', fx: 'zoom', style: { font: 'anton', size: 150, color: '#FFFFFF', color2: '', bw: 8, bc: '#111111', box: false, box_color: '#000000', box_alpha: 0.6, radius: 16, shadow: '3d' } },
    { k: 'bubble', name: LC.t('reel.shell.s.top.27'), sample: LC.t('reel.shell.s.top.28'), fx: 'pop', style: { font: 'gensenrounded2-tw-h', size: 84, color: '#222222', color2: '', bw: 0, bc: '#1A1A1A', box: true, box_color: '#FFFFFF', box_alpha: 1, radius: 40, shadow: 'soft' } },
    { k: 'kai', name: LC.t('reel.shell.s.top.29'), sample: LC.t('reel.shell.s.top.30'), fx: 'fade', style: { font: 'lxgw-wenkai-tc-bold', size: 100, color: '#F4E9C8', color2: '', bw: 3, bc: '#2A1C10', box: false, box_color: '#000000', box_alpha: 0.6, radius: 16, shadow: 'soft' } }
  ];
  store.CARD_PRESETS = CARD_PRESETS;
  const CARD_TX = {   /* fix87 字串表：左欄字卡庫（有選字卡＝套用樣式） */
    applyUndo: LC.t('reel.shell.card.applyUndo'),   /* 復原點名稱（頂列復原鈕滑過說明），≤12 字 */
    applied1: LC.t('reel.shell.card.applied1'),   /* 吐司 */
    appliedN: LC.t('reel.shell.card.appliedN'),   /* 吐司（多選） */
    undo: LC.t('reel.shell.card.undo'),   /* 吐司結尾「⌘Z 復原」 */
    noteAdd: LC.t('reel.shell.card.noteAdd'),   /* 面板頂端說明（沒選字卡時） */
    noteApply: LC.t('reel.shell.card.noteApply'),   /* 面板頂端說明（有選字卡時） */
    tipAdd: LC.t('reel.shell.card.tipAdd'),   /* 樣式格滑過說明（沒選字卡），不用括號 */
    tipApply: LC.t('reel.shell.card.tipApply'),   /* 樣式格滑過說明（有選字卡） */
    /* card87 字卡庫（ReelLibHead）與 v2 字卡 */
    what: LC.t('reel.shell.card.what'),   /* 搜尋框「搜尋字卡」，≤4 字 */
    addUndo: LC.t('reel.shell.card.addUndo'),   /* 復原點名稱，≤8 字 */
    added: LC.t('reel.shell.card.added'),   /* 吐司 */
    custom: LC.t('reel.shell.card.custom'),   /* 第一格名稱，≤6 字 */
    customTip: LC.t('reel.shell.card.customTip'),   /* 第一格滑過說明 */
    auto: LC.t('reel.shell.card.auto'), autoTip: LC.t('reel.shell.card.autoTip'), autoBusy: LC.t('reel.shell.card.autoBusy'), autoNone: LC.t('reel.shell.card.autoNone'), autoDone: LC.t('reel.shell.card.autoDone'), autoUndo: LC.t('reel.shell.card.autoUndo'),   /* cardb2 自動填字 */
    note: LC.t('reel.shell.card.note'),   /* 面板底部說明 */
    /* flow88 B：換樣式模式、刪除 */
    modeOne: LC.t('reel.shell.card.modeOne'), modeN: LC.t('reel.shell.card.modeN'), backTip: LC.t('reel.shell.card.backTip'),   /* 左欄頂端（有選字卡）／◀ 鈕滑過說明 */
    tidyUndo: LC.t('reel.shell.card.tidyUndo'), tidyDup: LC.t('reel.shell.card.tidyDup'), tidyOff: LC.t('reel.shell.card.tidyOff'),   /* card90：開專案整理孤兒字卡的吐司／復原點名稱 */
    delOne: LC.t('reel.shell.card.delOne'), delN: LC.t('reel.shell.card.delN'), delUndo: LC.t('reel.shell.card.delUndo'), delUndoN: LC.t('reel.shell.card.delUndoN')   /* 刪除吐司（帶〔復原〕鈕）／復原點名稱，三條刪除路共用 */
  };
  /* card87：v2 樣板（core/card_templates，非 legacy）；舊 16 組照舊走 CARD_PRESETS（v1，外觀不變） */
  const cardTpl2 = k => { const CR = window.CardRender, t = CR && CR.ready() && CR.tpl(k); return t && !t.legacy ? t : null; };
  const cardTplName = k => { const CR = window.CardRender, t = CR && CR.tpl(k); return (t && CR.str(t.name_key)) || ((CARD_PRESETS.find(p => p.k === k) || {}).name) || k; };
  function cardToV1(c) {   /* v2 → v1（套舊 16 組時）：欄位合成兩行文字，外觀換成那組樣式 */
    if (!(window.CardRender && window.CardRender.isV2(c))) return c; const f = c.fields || {}, o = Object.assign({}, c);
    o.text = window.CardRender.fields(c).map(d => String(f[d.key] || '').trim()).filter(Boolean).join('\n') || window.CardRender.text(c);
    for (const k of ['v', 'tpl', 'fields', 'palette', 'layers', 'stack']) delete o[k]; o.style = {}; return o;
  }
  const cardThumbs = {};   /* 字卡庫縮圖（data URL；同一支渲染器畫） */
  function cardThumb(k) {
    if (cardThumbs[k]) return cardThumbs[k]; const CR = window.CardRender; if (!CR || !CR.ready()) return '';
    const P = CARD_PRESETS.find(p => p.k === k), c = cardTpl2(k) ? CR.newCard(k) : P ? CR.migrateV1({ text: P.sample, style: P.style }) : null; if (!c) return '';
    if (!CR.has(c)) { CR.prep(c).then(() => { if (!cardThumbs[k] && (drawer === 'card' || lent === 'card')) { clearTimeout(cardThumb.t); cardThumb.t = setTimeout(() => drawRender('card'), 60); } }); return ''; }
    const dpr = window.devicePixelRatio || 1, cv = CR.thumb(c, 84 * dpr, 44 * dpr); return (cardThumbs[k] = cv ? cv.toDataURL('image/png') : ' ');
  }
  const CARD_CUSTOM = { k: 'custom', name: LC.t('reel.shell.s.top.31'), sample: LC.t('reel.shell.s.top.32'), fx: 'fade', style: { font: '', size: 100, color: '#FFFFFF', color2: '', bw: 6, bc: '#1A1A1A', box: false, box_color: '#000000', box_alpha: 0.6, radius: 16, shadow: 'soft' } };   /* W3：自訂字卡＝系統預設粗體白字黑邊，其餘在右欄調 */
  /* 預設樣式縮圖：CSS 近似（字體＝同一套 FontFace；邊框用 -webkit-text-stroke＋paint-order，底框＝背景）；實際樣子以監視器為準 */
  function cardTileCss(st) {
    const T = window.TLSHARED, fid = st.font && T.fontEntry(st.font) ? st.font : null; if (fid) T.fontEnsure(fid);
    const k = 0.16, sh = st.shadow === '3d' ? Math.max(1, st.size * 0.035 * k) + 'px ' + Math.max(1, st.size * 0.07 * k) + 'px 0 ' + st.bc : st.shadow === 'soft' ? '2px 2px 0 rgba(0,0,0,.5)' : 'none';
    return 'font-family:' + T.fontFamily(fid, '"Microsoft JhengHei","PingFang TC",sans-serif').replace(/"/g, "'") + ';font-weight:' + (fid ? 400 : 700) + ';font-size:' + Math.round(st.size * k) + 'px;color:' + st.color + ';' +
      (st.bw ? '-webkit-text-stroke:' + Math.max(1, st.bw * k * 2).toFixed(1) + 'px ' + st.bc + ';paint-order:stroke fill;' : '') + 'text-shadow:' + sh + ';' + (st.box ? 'background:' + hexRgba(st.box_color, st.box_alpha) + ';border-radius:' + Math.round(st.radius * k) + 'px;padding:2px 8px;' : '');
  }
  const hexRgba = (h, a) => { const m = /^#?([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(String(h || '')); return m ? 'rgba(' + parseInt(m[1], 16) + ',' + parseInt(m[2], 16) + ',' + parseInt(m[3], 16) + ',' + (a == null ? 1 : a) + ')' : 'transparent'; };
  const DRAWERS = ['bin', 'music', 'card', 'cap', 'voice', 'trans', 'color', 'overlay', 'plugin', 'flow'];
  const DR_NAME = { bin: LC.t('reel.shell.s.top.33'), music: LC.t('reel.shell.s.top.34'), card: LC.t('reel.shell.s.top.35'), cap: LC.t('reel.shell.s.top.36'), voice: LC.t('reel.shell.s.top.37'), trans: LC.t('reel.shell.s.top.38'), color: LC.t('reel.h.rail.color'), overlay: LC.t('reel.h.rail.overlay'), plugin: LC.t('plugin.title'), flow: LC.t('reel.shell.s.top.39') };
  let drawer = null, binInfo = '';
  /* tb12（計畫_工具列重整_2026-12-02 第 1 期）：分類表——七類＋外掛（素材｜畫面｜字幕｜字卡｜調色｜聲音｜格式｜外掛）＋最下面分析流程。
     lib＝左半（庫）用哪個抽屜（聲音＝音樂／旁白兩個子分頁）；adj＝右半（調整）對各種選取留哪幾格（'*'＝那種選取全部格；陣列＝只留這幾格；none＝沒選取；all＝不管選什麼都一樣）；
     clip＝沒選取時點這一類＝調播放頭那一段。舊名字（setDrawer 的抽屜名、ReelInspector.openTile 的格子名、data-dr、data-tile）照用：直式版面內部經 DR2CAT／tileCat 轉到這張表（相容墊片）；
     標準版面外觀不變（第 3 期才換）。 */
  const CATS = {
    bin: { lib: 'bin', adj: { media: '*' } },
    pic: { lib: 'trans', adj: { story: ['crop', 'speed', 'motion', 'trans', 'skin', 'kf', 'swap', 'info'], ov: '*' }, clip: 1 },
    cap: { lib: null, adj: { none: '*', story: '*', capm: '*' } },
    card: { lib: 'card', adj: { card: '*' } },
    color: { lib: 'color', adj: { story: ['color'] }, clip: 1 },
    snd: { lib: 'music', libs: ['music', 'voice'], adj: { none: ['aud'], story: ['vol'], music: '*', voice: '*', ov: '*' } },
    fmt: { lib: null, adj: { all: ['plat', 'asp', 'tgt', 'cov'] } },
    plugin: { lib: 'plugin', adj: {} },
    flow: { lib: 'flow', adj: {} }
  };
  const CAT_ORDER = Object.keys(CATS);
  const DR2CAT = { bin: 'bin', music: 'snd', voice: 'snd', card: 'card', cap: 'cap', trans: 'pic', color: 'color', overlay: 'bin', plugin: 'plugin', flow: 'flow' };   /* 舊抽屜名 → 類（localStorage 記住的舊抽屜也走這張：轉場→畫面、音樂／旁白→聲音、疊加→素材） */
  const SEL_KEEP = { story: ['pic', 'cap', 'color', 'snd', 'fmt'], card: ['card'], capm: ['cap'], music: ['snd'], voice: ['snd'], ov: ['pic', 'snd'], media: ['bin'] };   /* 計畫 2.4 R2：選到這種東西時，右半目前在這些類就不動 */
  const SEL_DEF = { story: 'pic', card: 'card', capm: 'cap', music: 'snd', voice: 'snd', ov: 'pic', media: 'bin' };   /* 否則跳到這一類 */
  function tileCat(kind, name) {   /* 舊格子名 → 類（openTile 墊片） */
    if (kind === 'set') return { plat: 'fmt', asp: 'fmt', tgt: 'fmt', cov: 'fmt', aud: 'snd', vol: 'snd', color: 'color', motion: 'pic', speed: 'pic', trans: 'pic', cap: 'cap', card: 'card' }[name] || null;
    if (kind === 'story') return !name ? null : name === 'vol' ? 'snd' : name === 'color' ? 'color' : 'pic';
    return { card: 'card', music: 'snd', voice: 'snd', ov: 'pic', media: 'bin' }[kind] || null;
  }
  const catAdj = (c, k) => { const A = (CATS[c] || {}).adj || {}; return A.all || A[k] || null; };
  const catIco = c => { const b = document.querySelector('#rRail [data-cat="' + c + '"] svg'); return b ? b.outerHTML : ''; };
  const catName = c => LC.t('reel.cat.' + c);
  window.REEL_CATS = { CATS, ORDER: CAT_ORDER, DR2CAT, SEL_KEEP, SEL_DEF, tileCat, adj: catAdj, ico: catIco, name: catName };
  /* eqsel 第三部分（作者 2026-11-29）：還沒開放的功能（外掛、Artlist）＝主程序 feat_get（desktop/expflags.js UNRELEASED 一處控制）；預設當作關，問到才打開 */
  let FEATS = { plugin: false, artlist: false };
  if (window.APP && window.APP.call) Promise.resolve(window.APP.call('feat_get')).then(f => { if (!f) return; FEATS = Object.assign({}, FEATS, f);
    const pb = document.querySelector('#rRail [data-dr="plugin"]'); if (pb) pb.hidden = !FEATS.plugin || (VL.on && !plugOn()); if (drawer === 'music') drawRender('music');
    if (FEATS.plugin) Promise.resolve(window.APP.call('plugin_list')).then(r => { PLG_ON = !!(r && (r.list || []).some(p => p.enabled && p.status === 'ok')); if (VL.on) vlTabs(); }, () => {}); }, () => {});
  /* eqsel 第三部分：音樂併入素材＝左欄「素材」抽屜頂端兩個分頁「素材｜音樂」（直欄不再有獨立的聲音鈕；內部仍是 bin／music 兩個抽屜，setDrawer('music') 照用） */
  const BIN_TABS = ['bin', 'music'], binTabOf = n => BIN_TABS.includes(n) ? 'bin' : n;
  { const esc0 = x => String(x == null ? '' : x).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c])), hd = document.querySelector('#rBin .r-hd'), t = document.createElement('div'); t.className = 'r-bintabs'; t.id = 'rBinTabs'; t.setAttribute('role', 'tablist'); t.hidden = true;
    t.innerHTML = BIN_TABS.concat('voice').map(n => '<button type="button" class="rb-tab" role="tab" data-bt="' + n + '" aria-selected="false" aria-pressed="false" title="' + esc0(n === 'bin' ? LC.t('reel.h.button03.title') : n === 'voice' ? LC.t('reel.cat.voiceTip') : LC.t('reel.shell.snd.panelTip')) + '"><b>' + esc0(n === 'bin' ? LC.t('reel.shell.s.top.33') : n === 'voice' ? LC.t('reel.shell.s.top.37') : LC.t('reel.shell.snd.panel')) + '</b></button>').join('');
    if (hd) hd.after(t); for (const b of t.querySelectorAll('[data-bt]')) b.onclick = () => { if (drawer !== b.dataset.bt) setDrawer(b.dataset.bt, true); }; }
  function panelOpen(n) { if (VL.on) return n === 'bin' ? drawer === 'bin' && !(VL.ai && VL.vt === 'insp') : !VL.ai || VL.vt === 'insp'; return n === 'bin' ? drawer === 'bin' : !document.body.classList.contains(n + '-closed'); }
  /* 監視器欄至少 MIN_MID 寬（監視器原本的最小寬）：直欄＋面板＋監視器＋右欄放不下時，先收滑出面板；使用者剛打開面板就改收右欄（面板照開）；還是不夠再收右欄（都不寫進記憶） */
  const MIN_MID = 520;
  function cssPx(v, d) { const x = parseFloat(getComputedStyle(document.documentElement).getPropertyValue(v)); return isFinite(x) ? x : d; }
  function midW(d, i) { return innerWidth - cssPx('--nav-w', 76) - (d ? cssPx('--bin-w', 300) : 0) - (i ? cssPx('--insp-w', 360) : cssPx('--rail-w', 34)); }
  const FIT_TX = { autoClose: LC.t('reel.shell.fit.autoClose') };   /* U4：自動收面板要說一聲（寬度夠才收、不是壞了） */
  let fitToastT = 0; function fitToast() { if (Date.now() - fitToastT < 4000) return; fitToastT = Date.now(); try { toast(FIT_TX.autoClose); } catch (e) {} }
  function fitPanels(keep) {
    if (VL.on) return false;   /* 直式版面：面板固定在右上，不自動收 */
    let ch = false; const iOpen = () => !document.body.classList.contains('insp-closed');
    if (drawer && keep !== 'insp' && midW(true, iOpen()) < MIN_MID) { if (keep === 'bin') { if (iOpen()) document.body.classList.add('insp-closed'); } else { applyDrawer(null); fitToast(); } ch = true; }   /* 使用者自己點開的面板不收（改收右欄）；視窗變窄／開右欄才自動收面板 */
    if (keep !== 'insp' && iOpen() && midW(!!drawer, true) < MIN_MID) { document.body.classList.add('insp-closed'); ch = true; }
    return ch;
  }
  function railPress() {   /* polish88 A13：直式版面「功能」分頁顯示中（VL.vt==='insp'）＝抽屜分頁都不亮，只留目前顯示的那個 */
    const inspOn = VL.on && VL.ai && VL.vt === 'insp';
    if (VL.on) for (const b of document.querySelectorAll('#rRail .r-ri')) {   /* tb12 R3：直式＝分類鈕；按下＝左半那一類（一塊面板＝目前這一頁），右半那一類不同＝鈕上小點（title 加一句） */
      const c = b.dataset.cat || null, dot = !!c && !VL.ai && c === VL.acat && VL.acat !== VL.cat; b.setAttribute('aria-pressed', String(!!c && c === VL.cat)); b.classList.toggle('adj', dot);
      if (c) { const t0 = b.dataset.t0 || catTip(c); b.title = dot ? t0 + '・' + LC.t('reel.cat.adjNow') : t0; }
    }
    else for (const b of document.querySelectorAll('#rRail [data-dr]')) b.setAttribute('aria-pressed', String(!inspOn && b.dataset.dr === binTabOf(drawer)));   /* 音樂分頁＝「素材」亮 */
    railReveal();
    { const t = $('rBinTabs'); if (t) { const tabs = VL.on ? CATS.snd.libs : BIN_TABS; t.hidden = !tabs.includes(drawer); for (const b of t.querySelectorAll('[data-bt]')) { const on = b.dataset.bt === drawer; b.hidden = !tabs.includes(b.dataset.bt); b.setAttribute('aria-pressed', String(on)); b.setAttribute('aria-selected', String(on)); } } }   /* tb12：直式＝聲音的庫（音樂｜旁白）；標準照舊（素材｜音樂） */
  }
  function applyDrawer(n) {
    n = DRAWERS.includes(n) && !(n === 'plugin' && !FEATS.plugin) ? n : null; const was = drawer; drawer = n;   /* eqsel：外掛還沒開放＝抽屜打不開（記住的 drawer＝plugin 也一樣） */
    document.body.classList.toggle('bin-closed', !n); $('rBin').classList.toggle('dr-vo', n === 'voice');   /* vo：旁白面板有自己的頂列（麥克風＋標題＋設定＋收起），通用頂列藏起來 */
    railPress();
    for (const p of document.querySelectorAll('#rBin [data-pane]')) p.hidden = p.dataset.pane !== n;
    if (n) { $('rDrTitle').textContent = DR_NAME[binTabOf(n)]; $('rBinInfo').textContent = n === 'bin' ? binInfo : ''; }
    if (n === 'flow' && was !== 'flow') { FLOW = null; pollFlow._sig = null; pollFlow(true); }
    if (n) drawRender();
    try { voBigApply(); } catch (e) {}   /* vofs：離開／回到口白面板＝專注版面跟著收／回（VR 還沒建好的最早期呼叫忽略） */
    if (was !== n && window.ReelVO && window.ReelVO.pv) setTimeout(window.ReelVO.pv, 0);   /* reaction：沒稿的閒置預覽／電平只在旁白面板開著時占用裝置 */
    return was !== n;
  }
  /* W11a #1：右欄整支影片的「字幕／字卡」格在右欄內開子頁＝把左欄那個面板（同一份 DOM、同一套事件）搬進右欄子頁；返回或左欄點開同一個面板時搬回來 */
  let lent = null;
  function paneLend(n, host) {
    paneBack(); const p = document.querySelector('#rBin [data-pane="' + n + '"]'); if (!p || !host) return false;
    if (drawer === n) setDrawer(null, false);
    host.append(p); p.hidden = false; lent = n; if (n === 'card') drawRender('card'); return true;
  }
  function paneBack() {
    if (!lent) return; const n = lent, p = document.querySelector('[data-pane="' + n + '"]'); lent = null;
    if (p && !$('rBin').contains(p)) { $('rBin').append(p); p.hidden = drawer !== n; }
  }
  function setDrawer(n, remember) {
    if (n !== 'music' && SND.play) sndPlay(null);   /* ui87：離開「音樂」面板＝停試聽 */
    if (VL.on) { if (!n) return; if (n === 'overlay') n = 'bin';   /* tb12：疊加鈕拿掉（說明留在時間軸 V2 空軌）；舊名字＝素材 */
      const c = DR2CAT[n]; if (c) { VL.cat = c; lsSet('vlay.cat', c); if (c === 'snd') { VL.snd = n; lsSet('vlay.snd', n); } }
      VL.face = 'lib'; VL.vt = n; lsSet('vlay.tab', n); lsSet('vlay.dr', n); document.body.classList.remove('vt-insp'); vlTabs(); }   /* 直式版面：分頁永遠有一個打開（不收起），點分頁＝切過去 */
    if (n && n === lent) { paneBack(); emit('paneback', n); } const ch = applyDrawer(n); if (remember) lsSet('drawer', drawer || 'none'); const fit = drawer && fitPanels('bin'); if (ch || fit) layoutChanged(); }
  /* setPanel／store.panel：'bin'＝「素材」面板（開＝切到素材；關＝收起面板），'insp'＝右欄 */
  function setPanel(n, open, remember) {
    if (VL.on && n === 'insp') { if (open && VL.ai && VL.vt !== 'insp') vlTab('insp'); return; }   /* 直式版面：屬性＝AI 開著時是右上一個分頁、AI 收起時固定一欄 */
    if (n === 'bin') { setDrawer(open ? 'bin' : (drawer === 'bin' ? null : drawer), remember); return; }
    const was = panelOpen(n); document.body.classList.toggle(n + '-closed', !open); if (remember) lsSet('panel.' + n, open ? 'open' : 'closed'); const fit = open && fitPanels(n); if (was !== open || fit) layoutChanged();
  }
  function autoPanels() {
    if (VL.on) { layoutChanged(); return; }
    let d = lsGet('drawer');
    if (d == null) { const old = lsGet('panel.bin'); d = old === 'closed' ? 'none' : old === 'open' ? 'bin' : null; if (d) lsSet('drawer', d); }   /* 舊「素材庫收合」偏好 → 新面板 */
    if (d == null) d = innerWidth >= AUTO_W.bin ? 'bin' : 'none';
    applyDrawer(DRAWERS.includes(d) ? d : null);
    const pref = lsGet('panel.insp'); document.body.classList.toggle('insp-closed', !(pref ? pref === 'open' : innerWidth >= AUTO_W.insp));
    stdApply(); fitPanels(null); layoutChanged();
  }
  for (const b of document.querySelectorAll('[data-fold]')) b.onclick = () => { if (b.dataset.fold === 'bin') return setDrawer(null, true); if (b.dataset.fold === 'insp' && panelOpen('insp')) lsSet('insp.userclosed', '1'); store.panel(b.dataset.fold); };
  /* W11a #7：選片段時右欄若收著，自動展開（不記成偏好）；使用者手動收過右欄（把手／收合鈕）就不再自動展開（記在這台電腦） */
  on('select', ev => { if (VL.on) { catSelEv(ev); return; }   /* tb12：直式＝選取連動（R2），見 catSel */
    if (store.sel && store.sel.kind === 'story' && !panelOpen('insp') && lsGet('insp.userclosed') !== '1') setPanel('insp', true, false); });
  for (const b of document.querySelectorAll('#rRail [data-dr], #rRail [data-cat]')) b.onclick = () => VL.on ? catPress(b.dataset.cat || DR2CAT[b.dataset.dr]) : b.dataset.dr && setDrawer(binTabOf(drawer) === b.dataset.dr ? null : b.dataset.dr, true);
  on('capsel', () => { if (VL.on && (store.capSel || []).length) catSelEv({ ids: [] }); });   /* 字幕的某一句（時間軸字幕列）＝字幕 */
  /* ---------- tb12 第 2 期：直式版面的分類（計畫 2.3 R1～R3、2.4 連動表、4.5 只有一塊面板）----------
     兩半並排（AI 關）：左半＝drawer（VL.cat 那一類的庫），右半＝檢查器（VL.acat 那一類的調整；ReelInspector.setCat 過濾格子）。
     一塊面板（AI 開）：一類一頁，VL.face＝'lib'｜'adj'（＝舊 VL.vt 'insp'），頁首〔庫｜調整〕兩顆（#rCatHd）。
     只有使用者自己點選才連動：復原／重做、AI 演出、程式重讀不觸發（selQuiet）；拖曳中不觸發（放開時沒有拖才算點選）。 */
  const catTip = c => LC.t('reel.cat.tip.' + c);
  const libOf = c => c === 'snd' ? (VL.snd || 'music') : (CATS[c] || {}).lib || null;
  let SELQ = 0, SELQ_T = 0, AIQ = 0;
  function selQuiet() { let ai = false; try { ai = AI_LOCK || !!(AIS && AIS.active && AIS.active()); } catch (e) {} return ai || SELQ > 0 || AIQ > 0 || Date.now() - SELQ_T < 300; }   /* 復原／AI 之後 0.3 秒內的選取（非同步補發）也算 */
  const selCat = () => { const s = store.sel || {}; if (!s.kind) return 'none'; if (s.kind === 'story' && (store.capSel || []).length) return 'capm'; return s.kind; };
  const PTR = { down: false, x: 0, y: 0, moved: false, pend: false };
  addEventListener('pointerdown', e => { PTR.down = true; PTR.moved = false; PTR.pend = false; PTR.x = e.clientX; PTR.y = e.clientY; }, true);
  addEventListener('pointermove', e => { if (PTR.down && !PTR.moved && Math.hypot(e.clientX - PTR.x, e.clientY - PTR.y) > 4) PTR.moved = true; }, true);
  addEventListener('pointerup', () => { if (!PTR.down) return; PTR.down = false; const p = PTR.pend; PTR.pend = false; if (p && !PTR.moved && !selQuiet()) catSel(); }, true);
  addEventListener('pointercancel', () => { PTR.down = false; PTR.pend = false; }, true);
  function catSelEv(ev) {
    if (!VL.on) return; if (!ev || !Array.isArray(ev.ids) || selQuiet()) { catHd(); return; }   /* 沒有 ids＝讀檔重發（load）；復原／AI＝不跳類 */
    if (PTR.down) { PTR.pend = true; catHd(); return; } catSel();
  }
  function catSel() {   /* R2：只動右半；右半目前那一類對新選取有內容就不動，沒有才跳到那種東西的預設類。一塊面板＝翻到調整面（素材庫裡的素材、錄口白中除外） */
    if (!VL.on) return; const k = selCat(); if (k === 'none') { catHd(); return; }
    const keep = SEL_KEEP[k] || []; if (VL.acatAuto || !keep.includes(VL.acat)) acatSet(SEL_DEF[k] || VL.acat);
    if (VL.ai && k !== 'media' && !(drawer === 'voice' && (voLive() || k === 'voice'))) faceSet('adj');   /* 旁白庫裡：錄音中、錄完自動選到新旁白、點旁白清單＝留在庫（同改前） */ else { railPress(); catHd(); }
  }
  function acatSet(c, auto) { if (!CATS[c]) return; VL.acat = c; VL.acatAuto = !!auto; lsSet('vlay.acat', c); VL.icat = VL.on ? c : null; inspCat(); }
  function inspCat(force) { const I = window.ReelInspector; if (I && I.setCat) I.setCat(VL.on ? VL.acat : null, force); }
  function catGo(c, k) {   /* 右半換成 c；沒選取時：畫面／調色＝播放頭那一段，聲音＝整支影片的聲音（同原本「整支影片 › 聲音」） */
    acatSet(c);
    if (k !== 'none') return;
    if (CATS[c].clip) { const ids = colTargets(); if (ids.length) { SELQ++; try { store.select('story', ids[0]); } finally { SELQ--; } } }
    else if (c === 'snd') { const I = window.ReelInspector; if (I && I.openAll) { SELQ++; try { I.openAll('aud'); } finally { SELQ--; } SELQ_T = Date.now(); } }
  }
  function catPress(c) {   /* R1：點分類鈕＝那一類有庫→左半換成它的庫；對目前選取有設定→右半換成它的設定；沒有的那一半維持原樣 */
    if (!VL.on || !CATS[c] || (c === 'plugin' && !plugOn())) return; const k = selCat(), lib = libOf(c), has = !!catAdj(c, k) || (k === 'none' && !!CATS[c].clip);
    if (!VL.ai) { if (lib) setDrawer(lib, true); if (has) catGo(c, k); vlApply(); }
    else if (has && (k !== 'none' || !lib)) { catGo(c, k); VL.cat = c; faceSet('adj'); }   /* 一塊面板：選著東西（或這類只有調整）＝直接到調整面；沒選＝庫 */
    else if (lib) { setDrawer(lib, true); vlApply(); }
    catHd();
  }
  function faceSet(f) {   /* 一塊面板的〔庫｜調整〕 */
    if (!VL.on) return;
    if (f === 'lib') { const L = libOf(VL.cat); if (!L) return; setDrawer(L, true); vlApply(); return; }
    VL.face = 'adj'; VL.cat = VL.acat; VL.vt = 'insp'; lsSet('vlay.tab', 'insp'); vlApply();
  }
  function catTo(c) { if (!VL.on || !CATS[c]) return false; if (VL.acat !== c || VL.acatAuto) acatSet(c); if (VL.ai) faceSet('adj'); else { railPress(); catHd(); } return true; }   /* openTile 墊片：舊格子名打開＝右半先換到那一類 */
  function selName() {   /* 頁首「分類 › 選到的東西」 */
    const s = store.sel || {}; try {
      if (s.kind === 'story') { const c = store.clip(s.id), m = c && store.media(c.media); return m ? (m.name || m.rel || '') : ''; }
      if (s.kind === 'card') { const c = store.card(s.id); return c ? String(c.text || '').split('\n')[0] : ''; }
      if (s.kind === 'media') { const m = store.media(s.id); return m ? (m.name || m.rel || '') : ''; }
      const L = s.kind === 'music' ? musicArr() : s.kind === 'voice' ? voiceArr() : []; const x = L.find(y => y.id === s.id); return x ? (x.name || x.id || '') : '';
    } catch (e) { return ''; }
  }
  let PLG_ON = false; const plugOn = () => !!FEATS.plugin && PLG_ON;   /* 計畫 3.1：沒有已啟用的外掛＝直式不顯示「外掛」 */
  function catHd() {   /* 一塊面板：頁首（分類圖示＋名稱 › 選到的東西＋〔庫｜調整〕）；放在看得到的那一面最上面 */
    let h = $('rCatHd'); if (!h) { h = document.createElement('div'); h.id = 'rCatHd'; h.className = 'r-cathd';
      h.innerHTML = '<span class="ch-ic"></span><b class="ch-n"></b><span class="ch-s"></span><span class="sp"></span><span class="ch-face" role="group"><button type="button" class="qb" data-face="lib"></button><button type="button" class="qb" data-face="adj"></button></span>';
      const fl = h.querySelector('[data-face="lib"]'), fa = h.querySelector('[data-face="adj"]');
      fl.innerHTML = SVGH + '<rect x="2" y="2.5" width="5" height="5" rx="1"/><rect x="9" y="2.5" width="5" height="5" rx="1"/><rect x="2" y="9.5" width="5" height="5" rx="1"/><rect x="9" y="9.5" width="5" height="5" rx="1"/></svg>';
      fa.innerHTML = SVGH + '<path d="M2.5 4.5h7M12.5 4.5h1M2.5 11.5h1M6.5 11.5h7"/><circle cx="11" cy="4.5" r="1.5"/><circle cx="5" cy="11.5" r="1.5"/></svg>';
      fl.title = LC.t('reel.cat.faceLibTip'); fl.setAttribute('aria-label', LC.t('reel.cat.faceLib')); fa.title = LC.t('reel.cat.faceAdjTip'); fa.setAttribute('aria-label', LC.t('reel.cat.faceAdj'));
      fl.onclick = () => faceSet('lib'); fa.onclick = () => { if (VL.cat !== VL.acat) catGo(VL.cat, selCat()); faceSet('adj'); }; }
    const on = VL.on && VL.ai; h.hidden = !on; if (!on) { if (h.parentNode) h.remove(); return; }
    const adj = VL.face === 'adj', c = VL.cat, host = adj ? $('rInsp') : $('rBin');
    if (h.parentNode !== host) host.prepend(h);
    h.querySelector('.ch-ic').innerHTML = catIco(c); h.querySelector('.ch-n').textContent = catName(c);
    const nm = adj ? selName() : ''; h.querySelector('.ch-s').textContent = nm ? '› ' + nm : '';
    const both = !!libOf(c) && (!!catAdj(c, selCat()) || !!CATS[c].clip || ['card', 'snd'].includes(c)), fc = h.querySelector('.ch-face'); fc.hidden = !both;
    for (const b of fc.querySelectorAll('[data-face]')) b.setAttribute('aria-pressed', String((b.dataset.face === 'adj') === adj));
  }
  let lt = null; function layoutChanged() { cancelAnimationFrame(lt); lt = requestAnimationFrame(() => emit('layout')); }
  let lastW = innerWidth; addEventListener('resize', () => { if (VL.on) { vlTlH(); vlMonW(); vlInspW();   /* 先算監視器欄寬再夾右欄：右欄上限＝視窗寬－監視器欄－280，順序反了會用舊欄寬夾、監視器變寬後右欄超出上限（拖分隔線回不到原位，G7） */ lastW = innerWidth; layoutChanged(); return; } if ((lastW >= AUTO_W.bin) !== (innerWidth >= AUTO_W.bin) || (lastW >= AUTO_W.insp) !== (innerWidth >= AUTO_W.insp)) autoPanels(); else { stdApply(); fitPanels(null); } lastW = innerWidth; layoutChanged(); });

  /* ---------- 滑出面板內容：音樂／旁白／轉場（字幕＝ReelInspector.mountCaptions，素材＝ReelBin，分析流程＝下面的 buildFlow） ---------- */
  const escH = x => String(x == null ? '' : x).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const SVGH = '<svg class="ico" viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">';
  const DR_ICO = { cam: '<rect x="1.8" y="4.2" width="8.6" height="7.6" rx="1.6"/><path d="M10.4 7l3.8-2v6l-3.8-2z"/>', edit: '<path d="M10.5 2.8l2.7 2.7-7.4 7.4-3.3.6.6-3.3z"/><path d="M9.3 4l2.7 2.7"/>', check: '<path d="M3 8.5l3.2 3.2L13 4.8"/>', mic: '<rect x="5.8" y="1.8" width="4.4" height="7.6" rx="2.2"/><path d="M3.5 7.6a4.5 4.5 0 009 0M8 12.1v2.1M5.8 14.2h4.4"/>',
    timeroff: '<circle cx="8" cy="9" r="5"/><path d="M6.5 1.8h3M3 14L13 4"/>', trash: '<path d="M3 4.5h10M6.5 4.5V3h3v1.5M4.5 4.5l.6 8.5h5.8l.6-8.5M7 7v4M9 7v4"/>', docx: '<path d="M4 2h5l3 3v9H4z"/><path d="M9 2v3h3M6.3 8.3l3.4 3.4M9.7 8.3l-3.4 3.4"/>', timer: '<circle cx="8" cy="9" r="5"/><path d="M6.5 1.8h3M8 6.5V9l1.6 1.2"/>', rec: '<circle cx="8" cy="8" r="4.6" fill="currentColor" stroke="none"/>', pause: '<path d="M5.5 3.5v9M10.5 3.5v9"/>', stop: '<rect x="3.5" y="3.5" width="9" height="9" rx="1.6" fill="currentColor" stroke="none"/>', play: '<path d="M5 3.4v9.2a.6.6 0 0 0 .9.5l7.2-4.6a.6.6 0 0 0 0-1L5.9 2.9a.6.6 0 0 0-.9.5z" fill="currentColor" stroke="none"/>', folder: '<path d="M1.8 4.2a1 1 0 0 1 1-1h3.3l1.5 1.6h5.6a1 1 0 0 1 1 1v6.7a1 1 0 0 1-1 1H2.8a1 1 0 0 1-1-1z"/><path d="M8 7.2v3.6M6.2 9h3.6"/>', sfx: '<path d="M2.5 6.3h2.2L8 3.6v8.8L4.7 9.7H2.5z"/><path d="M10.6 5.6a3.4 3.4 0 0 1 0 4.8M12.6 3.8a6 6 0 0 1 0 8.4"/>', plus: '<path d="M8 3v10M3 8h10"/>', music: '<path d="M6 12V3.5l7-1.5v8.5"/><circle cx="4.2" cy="12" r="1.8"/><circle cx="11.2" cy="10.5" r="1.8"/>', file: '<path d="M4 1.8h5.2L12 4.6v9.6H4zM9 1.8v3h3"/>', voice: '<rect x="6" y="1.8" width="4" height="7.6" rx="2"/><path d="M3.4 7.6a4.6 4.6 0 0 0 9.2 0M8 12.2v2"/>',
    layers: '<rect x="1.8" y="2.8" width="8.6" height="6.8" rx="1"/><rect x="5.6" y="6.4" width="8.6" height="6.8" rx="1"/>', chev: '<path d="M4.5 6.5 8 10l3.5-3.5"/>', x: '<path d="M4.2 4.2l7.6 7.6M11.8 4.2l-7.6 7.6"/>', save: '<path d="M4.5 2.5h7v11L8 11l-3.5 2.5z"/><path d="M8 5v3M6.5 6.5h3"/>', sliders: '<path d="M2.5 5h11M2.5 11h11"/><circle cx="6" cy="5" r="1.7" fill="var(--vo-cb-bg, var(--panel2))"/><circle cx="10" cy="11" r="1.7" fill="var(--vo-cb-bg, var(--panel2))"/>' };
  Object.assign(DR_ICO, { expand: '<path d="M9.5 2.5h4v4M13.5 2.5l-4.2 4.2M6.5 13.5h-4v-4M2.5 13.5l4.2-4.2"/>', shrink: '<path d="M13.5 6.5h-4v-4M9.5 6.5l4-4M2.5 9.5h4v4M6.5 9.5l-4 4"/>', pip: '<rect x="1.8" y="3" width="12.4" height="10" rx="1.4"/><circle cx="10.6" cy="9.6" r="2"/>', help: '<circle cx="8" cy="8" r="6.2"/><path d="M6.3 6.3a1.8 1.8 0 0 1 3.5.6c0 1.2-1.8 1.4-1.8 2.6M8 11.6h.01"/>' });   /* reaction：畫中畫（Reaction 鈕）、小問號 */
  const drIco = n => SVGH + DR_ICO[n] + '</svg>';
  Object.assign(DR_ICO, { remote: '<rect x="4.5" y="1.8" width="7" height="12.4" rx="2.4"/><circle cx="8" cy="5.4" r="1.5"/><path d="M6.6 9.6h2.8M6.6 11.7h2.8"/>', skipfwd: '<path d="M3.5 3.5L9.5 8l-6 4.5zM12.5 3.5v9"/>', revert: '<path d="M5.5 2.8L2.8 5.5l2.7 2.7"/><path d="M2.8 5.5h6.4a4 4 0 010 8H6"/>' });   /* vopad：控制器列 */
  const mmss = t => { t = Math.max(0, +t || 0); const m = Math.floor(t / 60), x = t - m * 60; return m + ':' + (x < 10 ? '0' : '') + x.toFixed(1); };
  /* 轉場表（kacha-50）：[type, 中文名, 說明, 是否兩段重疊]。順序＝面板格子順序；輸出（core/reel_render.py trans_fx）、監視器即時預覽（monitor.js trFrame）、右欄下拉用同一組 type 字串。
     資料格式：clip.trans_in = { type, dur(秒，0.1～2) }；type 缺或 'cut' ＝ 直接切。舊專案的 fade／dissolve 照舊。 */
  window.REEL_TR = [['cut', LC.t('reel.shell.s.top.40'), LC.t('reel.shell.s.top.41'), 0], ['fade', LC.t('reel.shell.s.top.42'), LC.t('reel.shell.s.top.43'), 0], ['dissolve', LC.t('reel.shell.s.top.44'), LC.t('reel.shell.s.top.45'), 1],
    ['flashw', LC.t('reel.shell.s.top.46'), LC.t('reel.shell.s.top.47'), 0], ['flashb', LC.t('reel.shell.s.top.48'), LC.t('reel.shell.s.top.49'), 0],
    ['pushl', LC.t('reel.shell.s.top.50'), LC.t('reel.shell.s.top.51'), 0], ['pushr', LC.t('reel.shell.s.top.52'), LC.t('reel.shell.s.top.53'), 0], ['pushu', LC.t('reel.shell.s.top.54'), LC.t('reel.shell.s.top.55'), 0], ['pushd', LC.t('reel.shell.s.top.56'), LC.t('reel.shell.s.top.57'), 0],
    ['zoomin', LC.t('reel.shell.s.top.58'), LC.t('reel.shell.s.top.59'), 0], ['zoomout', LC.t('reel.shell.s.top.60'), LC.t('reel.shell.s.top.61'), 0],
    ['wipel', LC.t('reel.shell.s.top.62'), LC.t('reel.shell.s.top.63'), 0], ['wiper', LC.t('reel.shell.s.top.64'), LC.t('reel.shell.s.top.65'), 0], ['wipeu', LC.t('reel.shell.s.top.66'), LC.t('reel.shell.s.top.67'), 0], ['wiped', LC.t('reel.shell.s.top.68'), LC.t('reel.shell.s.top.69'), 0],
    ['circle', LC.t('reel.shell.s.top.70'), LC.t('reel.shell.s.top.71'), 0], ['shake', LC.t('reel.shell.s.top.72'), LC.t('reel.shell.s.top.73'), 0]];
  const TR = window.REEL_TR;
  /* W3（list #2／#25）：轉場格子 HTML（左欄面板與右欄片段「轉場」共用；樣式在 reel.css .dr-tile／.dr-tv）。cur＝目前的 type（null＝混合／未選）；dis＝全部停用（第一段） */
  window.REEL_TRTILE = (t, on, dis, extra) => '<button type="button" class="dr-tile" role="radio" data-tr="' + t[0] + '"' + (extra || '') + ' aria-checked="' + on + '"' + (dis ? ' disabled' : ' draggable="true"') + ' title="' + LC.t('shared.x.pair', { a: t[1] + '', b: t[2] + '' }) + '"><span class="dr-tv ' + t[0] + '"><i></i><i></i></span><em>' + t[1] + '</em></button>';
  window.REEL_TRTILES = (cur, dis, only) => '<div class="dr-tiles tr" role="radiogroup" aria-label="' + escH(LC.t('reel.shell.tr.group')) + '">' + (only ? TR.filter(t => only.includes(t[0])) : TR).map(t => window.REEL_TRTILE(t, t[0] === cur, dis)).join('') + '</div>';
  let trAll = false;   /* 面板「套用到全部片段」（第一段除外） */
  /* dropnew（2026-12-04）：外部檔案拖進影片剪輯視窗＝加進目前專案（跟訪談頁一致）；拖著時底部顯示這句。素材庫與時間軸旁白／音樂軌自己處理的（已 preventDefault）不重複處理 */
  { const files = e => e.dataTransfer && Array.from(e.dataTransfer.types || []).includes('Files'); let el = null;
    const hint = on => { if (!el) { el = document.createElement('div'); el.className = 'dropmsg'; el.setAttribute('role', 'status'); el.textContent = LC.t('reel.bin.dropAdd'); document.body.append(el); } el.hidden = !on; };
    window.addEventListener('dragover', e => { if (!files(e)) return; e.preventDefault(); hint(true); });
    window.addEventListener('dragleave', e => { if (!e.relatedTarget) hint(false); });
    window.addEventListener('drop', e => { if (!files(e)) return; hint(false); if (e.defaultPrevented) return; e.preventDefault();
      const ps = Array.from(e.dataTransfer.files).map(f => (window.APP && window.APP.pathOf ? window.APP.pathOf(f) : f.path)).filter(Boolean).map(x => x.replace(/\\/g, '/')); if (!ps.length || !window.APP) return;
      toast(LC.t('reel.bin.tx.adding')); Promise.resolve(window.APP.call('cam_set', { add: ps })).then(j => { if (!j || j.error || !j.ok) { toast((j && j.error) || LC.t('reel.bin.tx.addFail')); return; } toast(j.msg || LC.t('reel.bin.tx.added')); store.run && store.run('data.reload'); }).catch(() => {}); }); }
  /* fx3 #12：轉場格可以拖到時間軸兩段之間的接縫（接收端 timeline.js TR_MIME）。資料：'application/x-kacha-trans'＝JSON {type}，另帶 'application/x-kacha-trans-<type>'（dragover 時只看得到型別名） */
  document.addEventListener('dragstart', e => { const t = e.target && e.target.closest ? e.target.closest('.dr-tile[data-tr]') : null; if (!t || t.disabled || !e.dataTransfer) return;
    e.dataTransfer.setData('application/x-kacha-trans', JSON.stringify({ type: t.dataset.tr })); e.dataTransfer.setData('application/x-kacha-trans-' + t.dataset.tr, '1'); e.dataTransfer.effectAllowed = 'copy'; });
  /* mot88：動態格（右欄「動態」，inspector.js REEL_KB）拖到時間軸片段上＝套用（接收端 timeline.js KB_MIME）。資料同轉場做法：'application/x-kacha-kb'＝JSON {mode}，另帶 'application/x-kacha-kb-<mode>' */
  document.addEventListener('dragstart', e => { const t = e.target && e.target.closest ? e.target.closest('.dr-tile[data-kb]') : null; if (!t || t.disabled || !e.dataTransfer) return;
    e.dataTransfer.setData('application/x-kacha-kb', JSON.stringify({ mode: t.dataset.kb })); e.dataTransfer.setData('application/x-kacha-kb-' + t.dataset.kb, '1'); e.dataTransfer.effectAllowed = 'copy'; });
  /* ---------- W6（list #4，knowledge/待做_旁白錄音_給Mac_2026-11-16.md）旁白：上半讀稿機、下半麥克風＋開始／暫停／停止（照 CapCut：倒數 3 秒→錄→停止後可重錄）。
     錄音＝getUserMedia → AudioWorklet 收 PCM（單聲道）→ WAV → main.js vo_save 寫進專案 reel/voice/vo_<時間>.wav → store.addVoice 放在開始錄的播放頭（一次錄音＝一個復原點）。
     錄的同時監視器從播放頭播放（預設關掉監視器聲音）、時間軸旁白軌即時畫出正在錄的那段（store.voRec，timeline.js drawVoice 畫；不進故事、不存檔）。
     讀稿機：settings.vo_script（空＝用時間軸片段的字幕，句子對到片段時間）；逐句高亮＝有片段時間跟播放頭，自己貼的稿用錄音秒數×每秒 4.5 字估 ---------- */
  const VO_CPS = 4.5;
  /* 多條旁白軌（W6 作者，照 Instagram Edits）：開始錄＝第一條在播放頭那裡有空位就錄在第一條；回到錄過的地方重錄、或錄到一半撞到舊錄音＝自動換到新的一條（不覆蓋舊的） */
  const voTk = v => Math.max(0, Math.min(7, Math.floor(+(v && v.track) || 0)));
  const voFree = (tk, a, b) => !voiceArr().some(v => voTk(v) === tk && (v.start_s || 0) < b - 1e-3 && (v.start_s || 0) + ((v.out_s != null ? v.out_s : v.dur) - (v.in_s || 0)) > a + 1e-3);
  const voPick = (a, b) => { for (let t = 0; t < 8; t++) if (voFree(t, a, b)) return t; return 7; };
  /* 旁白面板介面文字（W10／vo 2026-11-18；規則 19：集中、1.0 抽語言檔）。鍵＝用途；按鈕／標籤 ≤6 字，說明放 tooltip；組字串用 {n} 佔位 */
  const VO_TX = {
    title: LC.t('reel.shell.vo.title'),                 // 面板頂列標題 ≤6
    rec: LC.t('reel.shell.vo.rec'),               // 大圓鈕 tooltip（未錄）≤6
    recAria: LC.t('reel.shell.vo.recAria'),         // 大圓鈕 aria-label（未錄）≤6
    stop: LC.t('reel.shell.vo.stop'),              // 錄音中大圓鈕（＝停止；Esc／空白鍵也可）≤6
    stopTip: LC.t('reel.shell.vo.stopTip'),    // 錄音中大圓鈕 tooltip，一行
    count: LC.t('reel.shell.vo.count'),                 // 倒數選單 aria-label ≤6
    countTip: LC.t('reel.shell.vo.countTip'),   // 倒數選單 tooltip，一行
    countOff: LC.t('reel.shell.vo.countOff'),            // 倒數選項：關 ≤6
    countN: LC.t('reel.shell.vo.countN'),              // 倒數選項：N 秒 ≤6
    scrDel: LC.t('reel.shell.vo.scrDel'),            // rv89：頂列鈕（文件＋×）：清掉自己打的講稿、改用片段字幕 ≤6
    scrDelTip: LC.t('reel.shell.vo.scrDelTip'),   // 一行
    scrDelNone: LC.t('reel.shell.vo.scrDelNone'),     // 鈕反灰時的 tooltip
    scrDelDone: LC.t('reel.shell.vo.scrDelDone'),   // 吐司
    scrDelUndo: LC.t('reel.shell.vo.scrDelUndo'),        // 復原點名稱
    recDel: LC.t('reel.shell.vo.recDel'),        // rv89：清單每列的垃圾桶（aria／tooltip）
    recDelNone: LC.t('reel.shell.vo.recDelNone'),
    recDelTip: LC.t('reel.shell.vo.recDelTip'),   // rv89：倒數選單右下角的小垃圾桶 tooltip，一行
    delDone: LC.t('reel.shell.vo.delDone'),      // 刪除後的吐司
    delLastDone: LC.t('reel.shell.vo.delLastDone'),
    listHdTip: LC.t('reel.shell.vo.listHdTip'),   // L5：搬進「已加入」小標 tooltip
    mic: LC.t('reel.shell.vo.mic'),                 // 麥克風選單 aria-label ≤6
    micTip: LC.t('reel.shell.vo.micTip'),     // 麥克風選單 tooltip，一行
    micDef: LC.t('reel.shell.vo.micDef'),            // 麥克風選項：系統預設 ≤6
    micN: LC.t('reel.shell.vo.micN'),            // 沒有名稱的裝置 ≤6
    perm: LC.t('reel.shell.vo.perm'),            // 沒權限時出現的鈕（開系統設定）≤6
    set: LC.t('reel.shell.vo.set'),               // 設定鈕 ≤6
    close: LC.t('reel.shell.vo.close'),                 // 關閉鈕 ≤6
    closeTip: LC.t('reel.shell.vo.closeTip'),    // 關閉鈕 tooltip，一行
    gain: LC.t('reel.shell.vo.gain'),              // 設定：增益拉桿標籤 ≤6
    gainTip: LC.t('reel.shell.vo.gainTip'),   // 增益 tooltip，一行
    gainVal: '{n} dB',             // 增益數值 ≤6
    mon: LC.t('reel.shell.vo.mon'),               // 設定：錄音時監視器出聲 ≤6
    monTip: LC.t('reel.shell.vo.monTip'),   // 監聽 tooltip，一行
    fmt: LC.t('reel.shell.vo.fmt'),               // 設定：格式選單標籤 ≤6
    fmtTip: LC.t('reel.shell.vo.fmtTip'),   // 格式 tooltip，一行
    fmt16: LC.t('reel.shell.vo.fmt16'),              // 格式選項 ≤6
    fmt24: LC.t('reel.shell.vo.fmt24'),              // 格式選項 ≤6
    grip: LC.t('reel.shell.vo.grip'),              // 底部拖曳把手 aria-label ≤6
    gripTip: LC.t('reel.shell.vo.gripTip'),   // 把手 tooltip，一行
    ph: LC.t('reel.shell.vo.ph'),         // 讀稿區空白時的提示（大字）
    phHint: LC.t('reel.shell.vo.phHint'),   // 編輯中 textarea 提示，一行
    srcAuto: LC.t('reel.shell.vo.srcAuto'),    // 讀稿區來源（小字）
    srcOwn: LC.t('reel.shell.vo.srcOwn'),         // 讀稿區來源（小字）
    editTip: LC.t('reel.shell.vo.editTip'),     // 讀稿區 tooltip（未錄）
    stIdle: LC.t('reel.shell.vo.stIdle'),        // 狀態：未錄
    stCount: LC.t('reel.shell.vo.stCount'),              // 狀態：倒數中
    stRec: LC.t('reel.shell.vo.stRec'),            // 狀態：錄音中
    stRecTk: LC.t('reel.shell.vo.stRecTk'), // 狀態：錄音中（換到第 n 條）
    stPause: LC.t('reel.shell.vo.stPause'),            // 狀態：暫停
    stSave: LC.t('reel.shell.vo.stSave'),              // 狀態：存檔
    recMonTip: LC.t('reel.shell.vo.recMonTip'),   // U9：錄音開始、監視器切成整支時的提示（吐司＋狀態列 tooltip），一行
    listHd: LC.t('reel.shell.vo.listHd'),               // 下方清單小標 ≤6
    pause: LC.t('reel.shell.vo.pause'),                  // 錄音中：暫停鈕 ≤6
    pauseTip: LC.t('reel.shell.vo.pauseTip'),    // 暫停鈕 tooltip，一行
    resume: LC.t('reel.shell.vo.resume'),                 // 暫停中：繼續鈕 ≤6
    resumeTip: LC.t('reel.shell.vo.resumeTip'),   // 繼續鈕 tooltip，一行
    rows: LC.t('reel.shell.vo.rows'),               // 設定：讀稿區顯示幾排 ≤6
    rowsTip: LC.t('reel.shell.vo.rowsTip'),   // tooltip，一行
    size_tight: LC.t('reel.shell.vo.sizeTight'), size_std: LC.t('reel.shell.vo.sizeStd'), size_loose: LC.t('reel.shell.vo.sizeLoose'),   // 讀稿大小三段預設 ≤4
    fs: LC.t('reel.shell.vo.fs'), fsTip: LC.t('reel.shell.vo.fsTip'), fsVal: '{n}px', lh: LC.t('reel.shell.vo.lh'), lhTip: LC.t('reel.shell.vo.lhTip'),   // 細調字級、行距
    grpCtl: LC.t('reel.shell.vo.grpCtl'), ctlTip: LC.t('reel.shell.vo.ctlTip'),   // vopad：控制器分組
    ctlLearn: LC.t('reel.shell.vo.ctlLearn'), ctlLearnTip: LC.t('reel.shell.vo.ctlLearnTip'), ctlSkip: LC.t('reel.shell.vo.ctlSkip'), ctlSkipTip: LC.t('reel.shell.vo.ctlSkipTip'), ctlCancel: LC.t('reel.shell.vo.ctlCancel'), ctlCancelTip: LC.t('reel.shell.vo.ctlCancelTip'), ctlReset: LC.t('reel.shell.vo.ctlReset'), ctlResetTip: LC.t('reel.shell.vo.ctlResetTip'),
    ctlDef: LC.t('reel.shell.vo.ctlDef'), ctlMine: LC.t('reel.shell.vo.ctlMine'), ctlAsk: LC.t('reel.shell.vo.ctlAsk'), ctlDup: LC.t('reel.shell.vo.ctlDup'), ctlSaved: LC.t('reel.shell.vo.ctlSaved'), ctlResetDone: LC.t('reel.shell.vo.ctlResetDone'), ctlLast: LC.t('reel.shell.vo.ctlLast'), ctlHeld: LC.t('reel.shell.vo.ctlHeld'), ctlEsc: LC.t('reel.shell.vo.ctlEsc'),
    ctlActs: { voPrev: LC.t('km.vo.voPrev'), voNext: LC.t('km.vo.voNext'), voTop: LC.t('km.vo.voTop'), voHold: LC.t('km.vo.voHold'), voRecPz: LC.t('km.vo.voRecPz') },
    grpRec: LC.t('reel.shell.vo.grpRec'), grpCam: LC.t('reel.shell.vo.grpCam'), grpScr: LC.t('reel.shell.vo.grpScr'),   // 設定選單分組小標
    spd: LC.t('reel.shell.vo.spd'),                // 設定：讀稿機捲動速度 ≤6
    spdTip: LC.t('reel.shell.vo.spdTip'),   // tooltip，一行
    spdVal: '{n}×',                  // 速度數值 ≤6
    spdAuto: LC.t('reel.shell.vo.spdAuto'),   // 跟著我講時顯示量到的語速 ≤8
    bigOn: LC.t('reel.shell.vo.bigOn'),            // vofs：放大鈕 aria-label ≤8
    bigOff: LC.t('reel.shell.vo.bigOff'),          // vofs：縮小鈕 aria-label ≤8
    bigOnTip: LC.t('reel.shell.vo.bigOnTip'),      // tooltip，一行；{key}＝「・快捷鍵」或空字串
    bigOffTip: LC.t('reel.shell.vo.bigOffTip'),
    autoBig: LC.t('reel.shell.vo.autoBig'),        // 設定：按錄製時自動放大 ≤10
    autoBigTip: LC.t('reel.shell.vo.autoBigTip'),  // tooltip，一行
    fol: LC.t('reel.shell.vo.fol'),                // 設定：讀稿跟著我講（語音辨識） ≤6
    folTip: LC.t('reel.shell.vo.folTip'),   // tooltip，一行
    folNone: LC.t('reel.shell.vo.folNone'),   // 元件缺失（隨 App 內附，正常不會發生）：退回固定速度（顯眼吐司，不自動消失）
    folFail: LC.t('reel.shell.vo.folFail'),   // 辨識出問題：退回固定速度（吐司），一行
    folJa: LC.t('reel.shell.vo.folJa'), folNeedEn: LC.t('reel.shell.vo.folNeedEn'), folDl: LC.t('reel.shell.vo.folDl'), folDling: LC.t('reel.shell.vo.folDling'),   // asrlang：日文不支援／英文要下載中英模型
    folM: LC.t('reel.shell.vo.folM'), folMTip: LC.t('reel.shell.vo.folMTip'), folStd: LC.t('reel.shell.vo.folStd'), folHi: LC.t('reel.shell.vo.folHi'), folNeedHi: LC.t('reel.shell.vo.folNeedHi'),   // vopad：辨識模型 標準／高準確
    folLost: LC.t('reel.shell.vo.folLost'),   // 狀態列：講的對不上稿，讀稿停在原處等，一行
    /* G3 錄影＋錄音（口白加影像） */
    cam: LC.t('reel.shell.vo.cam'), camTip: LC.t('reel.shell.vo.camTip'), camDev: LC.t('reel.shell.vo.camDev'), camDevTip: LC.t('reel.shell.vo.camDevTip'), camDef: LC.t('reel.shell.vo.camDef'), camN: LC.t('reel.shell.vo.camN'),
    camMirror: LC.t('reel.shell.vo.camMirror'), camMirrorTip: LC.t('reel.shell.vo.camMirrorTip'), camRes: LC.t('reel.shell.vo.camRes'), camResTip: LC.t('reel.shell.vo.camResTip'),
    camPerm: LC.t('reel.shell.vo.camPerm'), camPermTip: LC.t('reel.shell.vo.camPermTip'), camNone: LC.t('reel.shell.vo.camNone'), camBusy: LC.t('reel.shell.vo.camBusy'), camNoRec: LC.t('reel.shell.vo.camNoRec'),
    camFail: LC.t('reel.shell.vo.camFail'), camTimeout: LC.t('reel.shell.vo.camTimeout'), camBlack: LC.t('reel.shell.vo.camBlack'), camLow: LC.t('reel.shell.vo.camLow'), camLost: LC.t('reel.shell.vo.camLost'), camOk: LC.t('reel.shell.vo.camOk'), camSaved: LC.t('reel.shell.vo.camSaved'), camUndo: LC.t('reel.shell.vo.camUndo'), stSaveCam: LC.t('reel.shell.vo.stSaveCam'),
    /* reaction（2026-12-01）：沒稿直接錄＋Reaction 畫中畫 */
    rx: LC.t('reel.shell.vo.rx'), rxTip: LC.t('reel.shell.vo.rxTip'), grpRx: LC.t('reel.shell.vo.grpRx'), rxHelp: LC.t('reel.shell.vo.rxHelp'), rxMon: LC.t('reel.shell.vo.rxMon'), rxMonTip: LC.t('reel.shell.vo.rxMonTip'),
    rxMonOn: LC.t('reel.shell.vo.rxMonOn'), rxMonLow: LC.t('reel.shell.vo.rxMonLow'), rxMonOff: LC.t('reel.shell.vo.rxMonOff'), rxPhones: LC.t('reel.shell.vo.rxPhones'), rxSaved: LC.t('reel.shell.vo.rxSaved'), rxUndo: LC.t('reel.shell.vo.rxUndo'),
    editScr: LC.t('reel.shell.vo.editScr'), noScr: LC.t('reel.shell.vo.noScr'), lvl: LC.t('reel.shell.vo.lvl')
  };
  const voLine = () => window.VOFOLLOW.READ_LINE;   /* 閱讀線（讀稿區高的幾成處，從上算）：數字只在 vofollow.js */
  const voF = (s, o) => String(s).replace(/\{(\w+)\}/g, (m, k) => (o && o[k] != null ? o[k] : m));
  const VO_CDS = [0, 3, 5, 10];   /* 倒數選項（秒）；舊偏好 vo.count＝'1' → 3 秒、'0' → 不倒數 */
  const voCd0 = () => { const v = lsGet('vo.count'); if (v === '0') return 0; const n = +v; return VO_CDS.includes(n) && n > 0 ? n : 3; };
  /* voui（2026-11-30）：讀稿大小＝三段預設（緊密／標準／寬鬆）＋細調字級、行距。預設＝「一次顯示幾排＋行高」；字級預設由讀稿區高度算（auto），細調字級（vo.fs，px）蓋掉它。
     舊設定（vo.rows＝3／4／5 排、行高固定 1.65）原樣換算：rows 照用、行距＝1.65、沒有細調字級＝字級與舊版一模一樣。 */
  const VO_SIZES = { tight: { rows: 5, lh: 1.45 }, std: { rows: 4, lh: 1.65 }, loose: { rows: 3, lh: 1.9 } };
  const VO_FS = [14, 64], VO_LH = [1.2, 2.4];
  const voRows0 = () => { const n = +lsGet('vo.rows'); return n >= 2 && n <= 8 ? Math.round(n) : 4; };
  const voLh0 = () => { const n = +lsGet('vo.lh'); return isFinite(n) && n >= VO_LH[0] && n <= VO_LH[1] ? Math.round(n * 100) / 100 : 1.65; };
  const voFs0 = () => { const n = +lsGet('vo.fs'); return isFinite(n) && n >= VO_FS[0] && n <= VO_FS[1] ? Math.round(n) : 0; };
  const voSpd0 = () => { const n = +lsGet('vo.spd'); return isFinite(n) && n >= 0.5 && n <= 2 ? Math.round(n * 10) / 10 : 1; };
  const voGain0 = () => { const n = +lsGet('vo.gain'); return isFinite(n) ? Math.max(-12, Math.min(12, Math.round(n))) : 0; };
  const VR = { folM: lsGet('vo.folm') === 'hi' ? 'hi' : 'std', rx: lsGet('vo.rx') === '1', rxMon: ['on', 'low', 'off'].includes(lsGet('vo.rxmon')) ? lsGet('vo.rxmon') : 'on', cam: lsGet('vo.cam') === '1' || lsGet('vo.rx') === '1', camDev: lsGet('vo.camdev') || '', camMir: lsGet('vo.cammir') !== '0', camRes: lsGet('vo.camres') === '720' ? 720 : 1080, rec: null, camChunks: [], camSeq: 0, useCam: false, st: 'idle', dev: lsGet('vo.mic') || '', cd: voCd0(), duck: lsGet('vo.duck') !== '0', gain: voGain0(), bits: lsGet('vo.bits') === '24' ? 24 : 16, rows: voRows0(), lh: voLh0(), fsMan: voFs0(), spd: voSpd0(), fol: lsGet('vo.fol') === '1', fe: null, rd: 0, rdT: 0, hold: false, jump: null, learn: null, ctl: null, ctlSeen: false, escAt: -1e9, idleAt: null, stream: null, ctx: null, node: null, chunks: [], n: 0, rate: 48000, start: 0, peaks: [], pk: 0, lvl: 0, fp: 0, last: null, raf: 0, cdT: 0, cdN: 0, edit: false, built: false, cur: -1, upd: 0, emitN: 0, err: '', meter: null, big: false, bigPre: null, busyP: false, autoBig: lsGet('vo.autobig') !== '0' };   /* vofs：big＝口白專注版面（放大）開著；bigPre＝按錄製前的狀態（錄完回去）；autoBig＝按錄製自動放大（預設開，錄製中手動縮小就關） */
  const VO_CPS_EN = 14, VO_WPS_EN = 2.5, voLatin = t => /[A-Za-z]/.test(t) && !/[\u3040-\u30ff\u3400-\u9fff]/.test(t);   /* asrlang：整份英文稿＝固定速度用英文的字元／秒；跟著我講用單字／秒 */
  const voSents = txt => String(txt || '').split(voLatin(txt) ? /\n+|(?<=[!?;])|(?<=\.)\s+/ : /\n+|(?<=[。！？!?；;])/).map(x => x.trim()).filter(Boolean);
  const voParas = (own, items) => { const out = []; let at = 0; items.forEach((x, i) => { const k = own.indexOf(x.text, at); if (k < 0) return; if (i && /\n[^\S\n]*\n/.test(own.slice(at, k))) out.push(i); at = k + x.text.length; }); return out; };   /* vofar：自己的稿用空行分段 → 每段第一句的號碼（跟著我講的遠處錨點） */
  function voScript() {   /* → { auto, items:[{text, a?, b?}] }：自己的稿沒時間；片段字幕＝每段依字數分配片段時間 */
    const own = String(store.settings().vo_script || '').trim(); if (own) { let t = 0; const cps = voLatin(own) ? VO_CPS_EN : VO_CPS; const its = voSents(own).map(x => { const d = Math.max(0.8, x.length / cps), o = { text: x, ea: t, eb: t + d }; t += d; return o; }); return { auto: false, items: its, paras: voParas(own, its) }; }
    const items = []; for (const o of store.layoutOf(store.story)) { const ss = voSents(o.c.caption); const tot = ss.reduce((a, x) => a + x.length, 0) || 1; let t = o.t; for (const x of ss) { const d = o.d * x.length / tot; items.push({ text: x, a: t, b: t + d }); t += d; } }
    { let e = 0; const cps = voLatin(items.map(o => o.text).join(' ')) ? VO_CPS_EN : VO_CPS; for (const o of items) { const d = Math.max(0.8, o.text.length / cps); o.ea = e; o.eb = e + d; e += d; } }   /* 錄音中兩種稿都用「讀稿秒數」捲（速度拉桿才有用） */
    return { auto: true, items };
  }
  function voIdx(S) {   /* 目前要讀的句子 */
    const it = S.items; if (!it.length) return -1; let k = -1;
    if (S.auto && VR.st !== 'rec' && VR.st !== 'pause' && VR.st !== 'count') { const t = VR.st === 'rec' || VR.st === 'pause' ? VR.start + VR.n / VR.rate : (store.view.t || 0); for (let i = 0; i < it.length; i++) if (t >= it[i].a - 1e-3) k = i; return Math.max(0, k); }
    if (VR.st !== 'rec' && VR.st !== 'pause' && VR.st !== 'count') return -1; const e = VR.rd; for (let i = 0; i < it.length; i++) if (e >= it[i].ea) k = i; return Math.max(0, k);   /* VR.rd＝讀稿秒數（錄音秒數×捲動速度累加；暫停時不動） */
  }
  function voPromptDraw(force) {
    const box = $('voPrompt'); if (!box || VR.edit) return; const S = voScript(), key = JSON.stringify(S.items.map(x => x.text)) + S.auto;
    if (force || box.dataset.k !== key) { box.dataset.k = key; VR.cur = -2;
      box.innerHTML = S.items.length ? '<div class="vo-in">' + S.items.map((x, i) => '<p data-i="' + i + '">' + escH(x.text) + '</p>').join('') + '</div>' : ''; VR.sub = 0; VR.geo = null;   /* vf2：.vo-in＝提詞時整塊微移半個像素以內用的（見下方「次像素」） */
      VR.noScr = !S.items.length; $('voScr').classList.toggle('vo-noscr', VR.noScr);   /* reaction：沒稿＝提詞區顯示攝影機預覽（開攝影機）或錄音電平，不擋錄音；右上鉛筆鈕才進打字 */
      $('voSrc').textContent = S.items.length ? voF(S.auto ? VO_TX.srcAuto : VO_TX.srcOwn, { n: S.items.length }) : VO_TX.noScr; }
    const k = voIdx(S), live = VR.st === 'rec' || VR.st === 'pause' || VR.st === 'count', H = box.clientHeight;
    if (live !== !!VR.liveP) { VR.liveP = live; box.style.setProperty('--vo-line', String(voLine())); box.classList.toggle('vo-live', live); VR.cur = -2; VR.geo = null; if (!live) voSub(box, 0); }
    { const fo = folOn(); if (fo !== !!VR.folP) { VR.folP = fo; box.classList.toggle('vo-fol', fo); if (!fo) { VR.man = 0; VR.manDrag = false; } } }   /* 提詞中：CSS 尺寸隔離＋上方留一個區高的空白（見 reel.css .vo-live），第一行從底部進來 */
    if (k !== VR.cur) { VR.cur = k; for (const p of box.querySelectorAll('p')) { const i = +p.dataset.i; p.classList.toggle('on', i === k); p.classList.toggle('done', k >= 0 && i < k); }
      if (!live) { const p = k >= 0 && box.querySelector('p[data-i="' + k + '"]'); if (p) box.scrollTo({ top: Math.max(0, p.offsetTop - H * voLine()), behavior: 'auto' }); } }
    if (live && S.items.length) {   /* 提詞機。固定速度：第一行從區底進來、錄音（倒數結束）立刻連續往上捲；倒數／暫停＝不動；位置由讀稿秒數×速度決定，拉桿即時生效。
                                       跟著我講（vf2）：稿子要等你開口才動，所以第一行一開始就放在閱讀線（voLine()）——從區底進來的話開錄時根本看不到第一行、沒辦法開始念 */
      const kk = Math.max(0, k), it = S.items[kk], T = voGeom(box).tops; if (T.length <= kk + 1) return;
      if (VR.man && folOn()) {   /* vf2 第三輪：使用者自己在捲（滾輪／拖捲軸）→ 這段時間不寫 scrollTop，把閱讀線上的位置當成新的跟稿起點；停手 0.7 秒後才交回自動（從那裡接著跟，不拉回去） */
        if (VR.manDrag || performance.now() < VR.man) { voSub(box, 0); folSeek(Math.max(T[0], Math.min(T[T.length - 1], box.scrollTop + voLine() * H)), false); return; } VR.man = 0; }
      const f = it.eb > it.ea ? Math.max(0, Math.min(1, (VR.rd - it.ea) / (it.eb - it.ea))) : 0, fe = VR.fe, yy = fe && fe.eng === 'on' && fe.y != null ? fe.y : T[kk] + f * (T[kk + 1] - T[kk]);   /* vf2：跟著我講＝用跟稿算好的 y（彈簧平滑過）；固定速度＝句內比例×（這句到下一句的距離，含段距→跨句不跳） */
      const P = yy - H, ramp = (1 - voLine()) * H, top = Math.max(0, fe ? P + ramp : P + ramp * Math.min(1, P / ramp)), now = performance.now();
      /* 次像素：scrollTop 只能停在實體像素上（外接一般螢幕＝一格 1px，慢速捲動看起來一抖一抖）。整數部分給 scrollTop，剩下不到一格的用 transform 微移（合成層，雙線性取樣＝真的平滑）；
         停住 0.2 秒後收回整數像素（靜止的字不要糊） */
      if (Math.abs(top - (VR.topT || 0)) > 0.01) { VR.topT = top; VR.topAt = now; } const still = now - (VR.topAt || 0) > 200, dpr = window.devicePixelRatio || 1;
      const st = still ? Math.round(top * dpr) / dpr : Math.floor(top * dpr) / dpr; if (Math.abs(box.scrollTop - st) >= 0.5 / dpr) box.scrollTop = st; voSub(box, still ? 0 : top - st); }
  }
  function voSub(box, sub) { if (Math.abs((VR.sub || 0) - sub) < 0.005) return; VR.sub = sub; const w = box.querySelector('.vo-in'); if (w) w.style.transform = sub ? 'translate3d(0,' + (-sub).toFixed(3) + 'px,0)' : ''; }
  function voGeom(box) {   /* vf2：每句上緣在讀稿區內容裡的 y（最後多一個＝稿尾）；版面沒變就用快取。用畫面矩形算（.vo-in 有 transform 時 offsetTop 的基準會變） */
    const ps = box.querySelectorAll('p[data-i]'), k = ps.length + '|' + box.clientWidth + '|' + box.clientHeight + '|' + box.scrollHeight + '|' + VR.fs + '|' + VR.lh + '|' + (box.dataset.k || '').length; if (VR.geo && VR.geo.k === k) return VR.geo;
    const o = box.getBoundingClientRect().top - box.scrollTop - (VR.sub || 0), tops = []; let r = null; for (const p of ps) { r = p.getBoundingClientRect(); tops.push(r.top - o); } if (r) tops.push(r.bottom - o + (parseFloat(getComputedStyle(ps[ps.length - 1]).marginBottom) || 0)); return (VR.geo = { k, tops });
  }
  /* 追加 1／voui：讀稿字級＝細調字級（有設才用）或「一次顯示 rows 排」由讀稿區高度算（行高 VR.lh）。錄音／倒數／暫停中讀稿區會加高（voSetH）：字級維持錄音前的大小，多出來的高度＝多顯示幾行字 */
  const voLive = () => VR.st === 'rec' || VR.st === 'pause' || VR.st === 'count';
  /* vofs（2026-12-02 作者）：口白專注版面。放大＝body.vfocus：口白面板蓋住右欄（屬性／AI CLI）與時間軸，只留左側監視器。
     做法＝純 CSS 疊在上面（reel.css body.vfocus；不搬 DOM、直式版面不動監視器那欄的格線），所以 mpv／MonVsync 不重建、不閃黑、不打斷錄音錄影；
     右欄／時間軸只用 visibility 藏（不 display:none，尺寸不歸零），AI 原生視圖由 vlReport 回報 null 讓外殼先收起。讀稿字級放大時凍結（voFit），多出來的空間＝多顯示幾行 */
  const voBigOn = () => !!VR.big && drawer === 'voice';
  function voBigApply() {
    if (VR.big && drawer !== 'voice' && !voLive()) VR.big = false;   /* 收起口白面板（×／Esc／切到別的分頁）＝回到原本版面，下次打開從縮小開始；錄製中切走不動它（切回來還是放大） */
    const on = voBigOn(), b = document.body, was = b.classList.contains('vfocus'), btn = $('voBigB');
    if (btn) { const k = VR.big ? 'shrink' : 'expand'; if (btn.dataset.k !== k) { btn.dataset.k = k; btn.innerHTML = drIco(k); } btn.setAttribute('aria-pressed', String(!!VR.big)); let kk = ''; try { kk = kOf('voFocus'); } catch (e) {} btn.title = voF(VR.big ? VO_TX.bigOffTip : VO_TX.bigOnTip, { key: kk ? '・' + kk : '' }); btn.setAttribute('aria-label', VR.big ? VO_TX.bigOff : VO_TX.bigOn); }
    const r = $('rDrVoice'); if (r) r.classList.toggle('vo-big', !!VR.big);
    if (was !== on) { b.classList.toggle('vfocus', on); layoutChanged(); if (drawer === 'voice') voSetH(+lsGet('vo.h') || 440); }
  }
  function voBigSet(v, manual) {   /* manual＝使用者按的（鈕／快捷鍵）：錄製中手動選的記成「下次錄製要不要自動放大」；程式自動放大／錄完還原不記 */
    v = !!v; if (manual && voLive()) { VR.autoBig = v; lsSet('vo.autobig', v ? '1' : '0'); voPopSync(); }
    if (v === VR.big) { voBigApply(); return v; } VR.big = v; voBigApply(); return v;
  }
  function voBigToggle() { if (drawer !== 'voice') { setDrawer('voice', true); return voBigSet(true, true); } return voBigSet(!VR.big, true); }
  function voFit() { const sc = $('voScr'); if (!sc) return; sc.style.setProperty('--vo-lh', String(VR.lh)); if ((voLive() || VR.big) && VR.fs) return; const h = sc.clientHeight - ($('voSrc').offsetHeight || 0) - 16; if (h <= 0) return; const fs = VR.fsMan || Math.max(14, Math.min(48, Math.floor(h / (VR.rows * VR.lh)))); if (VR.fs !== fs || VR.lhP !== VR.lh) { VR.fs = fs; VR.lhP = VR.lh; sc.style.setProperty('--vo-fs', fs + 'px'); VR.geo = null; } }
  const REDUCE = () => !!(window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches);
  /* 讀稿區直接打字（vo 2026-11-18）：點一下＝進編輯（片段字幕稿另外把播放頭跳到那句）；離開焦點／Esc＝存；錄音中不能改 */
  function voEditOn(at) {
    if (VR.edit || VR.st !== 'idle') return; const ta = $('voTa'), S = voScript(); VR.edit = true;
    ta.value = store.settings().vo_script || S.items.map(x => x.text).join('\n'); ta.hidden = false; $('voPrompt').hidden = true; $('voScr').classList.add('ed');
    let pos = ta.value.length; if (at != null && S.items[at]) { const lines = ta.value.split('\n'); let o = 0; for (let i = 0; i < Math.min(at, lines.length); i++) o += lines[i].length + 1; pos = Math.min(o, ta.value.length); }
    ta.focus(); try { ta.setSelectionRange(pos, pos); } catch (e) {}
    pvSync();   /* reaction：打字時先收掉沒稿預覽 */
  }
  function voEditOff() {
    if (!VR.edit) return; const ta = $('voTa'); VR.edit = false; ta.hidden = true; $('voPrompt').hidden = false; $('voScr').classList.remove('ed');
    const S = voScript(), v = ta.value.trim(), auto = S.auto && v === S.items.map(x => x.text).join('\n');
    if (!auto && v !== String(store.settings().vo_script || '').trim()) store.editSettings(LC.t('reel.shell.s.voEditOff.01'), { vo_script: v }); voPromptDraw(true);   /* rv89：進復原點（講稿也由 ⌘Z 回來） */
    pvSync();
  }
  function voDevName() { const s = $('voMic'); if (!s) return; const o = s.options[s.selectedIndex]; $('voMicName').textContent = o && o.value ? o.textContent : (VR.defName || VO_TX.micDef);   /* 系統預設：顯示實際裝置名（有權限後才拿得到） */ s.title = LC.t('shared.x.pair', { a: VO_TX.micTip, b: (o ? o.textContent : VO_TX.micDef) + '' }); }
  const voLbl = l => (l || '').replace(/\s*\([0-9a-f]{4}:[0-9a-f]{4}\)$/i, '');   /* Windows 裝置名尾巴的 USB 編號「(046d:085b)」不顯示；'communications' 偽裝置也濾掉（2026-11-18 Windows 回報） */
  async function voMics() {
    const sel = $('voMic'); if (!sel) return; let ds = []; try { ds = (await navigator.mediaDevices.enumerateDevices()).filter(d => d.kind === 'audioinput'); } catch (e) {}
    sel.innerHTML = '<option value="">' + escH(VO_TX.micDef) + '</option>' + ds.filter(d => d.deviceId && d.deviceId !== 'default' && d.deviceId !== 'communications').map((d, i) => '<option value="' + escH(d.deviceId) + '">' + escH(voLbl(d.label) || voF(VO_TX.micN, { n: i + 1 })) + '</option>').join('');
    { const d = ds.find(x => x.deviceId === 'default'); VR.defName = d && d.label ? voLbl(d.label.replace(/^(Default|預設)\s*[-–:：]\s*/i, '')) : ''; }
    sel.value = [...sel.options].some(o => o.value === VR.dev) ? VR.dev : ''; VR.mics = ds.length; voDevName(); if (VR.cam) voCams();
  }
  async function voCams() {   /* G3：攝影機清單（要有相機權限，名稱才拿得到；沒權限只有「系統預設」） */
    const sel = $('voCamSel'); if (!sel) return; let ds = []; try { ds = (await navigator.mediaDevices.enumerateDevices()).filter(d => d.kind === 'videoinput' && d.deviceId); } catch (e) {}
    sel.innerHTML = '<option value="">' + escH(VO_TX.camDef) + '</option>' + ds.map((d, i) => '<option value="' + escH(d.deviceId) + '">' + escH(d.label || voF(VO_TX.camN, { n: i + 1 })) + '</option>').join('');
    sel.value = [...sel.options].some(o => o.value === VR.camDev) ? VR.camDev : ''; VR.cams = ds.length;
  }
  function voStatTx() {
    const st = VR.st, t = mmss(VR.n / VR.rate), tk = store.voRec ? voTk(store.voRec) : 0;
    const held = VR.hold && (st === 'rec' || st === 'pause') ? '・' + VO_TX.ctlHeld : '';
    return st === 'count' ? VO_TX.stCount : st === 'rec' ? (tk ? voF(VO_TX.stRecTk, { t, n: tk + 1 }) : voF(VO_TX.stRec, { t })) + held : st === 'pause' ? voF(VO_TX.stPause, { t }) + held : st === 'save' ? (VR.useCam ? VO_TX.stSaveCam : VO_TX.stSave) : VR.err || voF(VO_TX.stIdle, { t: mmss(store.view.t || 0) });
  }
  function voUI() {
    const st = VR.st, busy = st !== 'idle', live = st === 'rec' || st === 'pause' || st === 'count'; const b = $('voRec'); if (!b) return;
    b.classList.toggle('on', live); b.setAttribute('aria-pressed', String(live)); b.setAttribute('aria-label', live ? VO_TX.stop : VO_TX.recAria); b.title = live ? VO_TX.stopTip : VO_TX.rec; b.disabled = st === 'save';
    b.classList.toggle('pz', st === 'pause'); $('rDrVoice').classList.toggle('vo-pz', st === 'pause');
    { const pz = $('voPz'), on = st === 'rec' || st === 'pause', k = st === 'pause' ? 'res' : 'pz'; pz.hidden = !on; $('voCountW').hidden = on;   /* 追加 4：錄音中右欄「倒數」換成「暫停／繼續」（就在錄音鈕旁邊，版面不跳） */
      if (pz.dataset.k !== k) { pz.dataset.k = k; pz.querySelector('.vo-dvi').innerHTML = drIco(k === 'res' ? 'rec' : 'pause'); pz.querySelector('b').textContent = k === 'res' ? VO_TX.resume : VO_TX.pause; }
      pz.title = k === 'res' ? VO_TX.resumeTip : VO_TX.pauseTip; pz.setAttribute('aria-label', k === 'res' ? VO_TX.resume : VO_TX.pause); pz.setAttribute('aria-pressed', String(st === 'pause')); }
    const c = $('voCount'); c.disabled = busy; c.value = String(VR.cd); $('voCdName').textContent = VR.cd ? voF(VO_TX.countN, { n: VR.cd }) : VO_TX.countOff;
    { const ic = $('voCountIco'), k = VR.cd ? 'on' : 'off'; if (ic.dataset.k !== k) { ic.dataset.k = k; ic.innerHTML = drIco(VR.cd ? 'timer' : 'timeroff'); } }
    { const d = $('voScrDel'), has = !!String(store.settings().vo_script || '').trim(), ok = !busy && !VR.edit && has; d.disabled = !ok; d.title = has ? voF(VO_TX.scrDelTip, { mod: MOD }) : VO_TX.scrDelNone; }   /* rv89：頂列鈕＝移除講稿（沒有自己的講稿／忙碌中＝反灰） */
    { const d = $('voDelLast'); if (d) { const ok = st === 'idle' && !!voDelTarget(); d.disabled = !ok; d.title = ok ? voF(VO_TX.recDelTip, { mod: MOD }) : VO_TX.recDelNone; } }   /* rv89：倒數選單右下角的小垃圾桶，只在剛錄完、閒置時出現 */
    { const x = $('voRx'), on = !!(VR.rx && VR.cam); x.setAttribute('aria-pressed', String(on)); x.classList.toggle('on', on); x.disabled = busy; }   /* reaction */
    { const c = $('voCam'); c.setAttribute('aria-pressed', String(!!VR.cam)); c.classList.toggle('on', !!VR.cam); c.disabled = busy; $('voCard').classList.toggle('vo-camon', !!VR.cam); const pm = $('voPerm'); pm.setAttribute('aria-label', VR.permCam ? VO_TX.camPerm : VO_TX.perm); pm.title = VR.permCam ? VO_TX.camPermTip : VO_TX.perm; pm.innerHTML = drIco(VR.permCam ? 'cam' : 'mic'); }
    $('voMic').disabled = busy; $('voSet').disabled = st === 'save'; if (st === 'save') voPop(false); voPopSync();
    if (live !== !!VR.liveH) { VR.liveH = live; $('rDrVoice').classList.toggle('vo-live', live); voSetH(+lsGet('vo.h') || 440); VR.geo = null; }
    $('rDrVoice').classList.toggle('vo-live', live); $('rDrVoice').classList.toggle('vo-busy', busy);
    const s = $('voStat'); s.title = busy ? VO_TX.recMonTip : ''; s.textContent = voStatTx(); s.classList.toggle('rec', st === 'rec'); s.classList.toggle('warn', !!VR.err && st === 'idle'); $('voPerm').hidden = !VR.perm;
    $('voPrompt').title = busy || VR.noScr ? '' : VO_TX.editTip; if (busy && VR.edit) voEditOff();
    document.body.classList.toggle('vo-rec', busy);
    if (busy !== VR.busyP) { VR.busyP = busy; if (busy) { VR.bigPre = VR.big; if (VR.autoBig && !VR.big) voBigSet(true, false); } else if (VR.bigPre != null) { const p = VR.bigPre; VR.bigPre = null; voBigSet(p, false); } }   /* vofs：按錄製（倒數開始）自動放大、回閒置（錄完／停止／倒數取消／失敗）回到按錄製前的狀態 */
    voBigApply();
    pvSync();
  }
  /* B2「跟著我講」（預設關）：講稿位置由語音辨識＋拼音模糊比對決定（reel/vofollow.js），辨識在主程序的子程序（vofollow_host.js）。
     沒裝語音元件／辨識失敗／講了 4 秒卻完全沒有辨識結果＝退回固定速度（VR.rd += dt×速度）；稿外即興＝停在原處等；跳行、念回前面會追上。
     vf2：捲動＝「照剛剛量到的語速連續往前」＋「辨識確認後修正」融合（停頓夠久才停），畫面位置由 vofollow 的彈簧算好（fe.y，像素）；
     速度拉桿＝起始語速，拖它會蓋掉目前量到的語速；中途退回固定速度時沿用量到的語速。參數都在 vofollow.js 的 DEF。 */
  const folNow = () => performance.now() / 1000;
  function folFallback(why, detail) { const f = VR.fe; if (!f || f.eng === 'fail') return; f.eng = 'fail'; folDbg({ k: 'fail', why, detail: detail || '' }); if (f.F.lastMatchT != null) f.spd = Math.max(0.5, Math.min(2, f.F.rate / f.base));   /* vf2：有量到語速就沿用它當固定速度 */ toast((detail ? LC.t('shared.x.paren', { a: why === 'none' ? VO_TX.folNone : VO_TX.folFail, b: String(detail).slice(0, 80) }) : (why === 'none' ? VO_TX.folNone : VO_TX.folFail)), { sticky: true });   /* vf1：元件隨 App，真的缺／壞才會到這裡＝顯眼（sticky，要自己關）；detail＝錯誤碼，方便回報 */ try { window.APP.call('vo_follow', { op: 'stop' }); } catch (e) {} }
  async function folBegin() {   /* 倒數開始時就載入引擎（約 0.7 秒），錄音開始前載好；載不好＝fail（固定速度） */
    folEnd(); if (!VR.fol || !window.VOFOLLOW) return; const S = voScript(); if (!S.items.length) return;
    const tk = VR.folTk = (VR.folTk || 0) + 1, sample = S.items.map(x => x.text).join('\n').slice(0, 4000), info = await folInfo(sample); if (VR.folTk !== tk || VR.st === 'idle') return;
    if (info.lang === 'ja' || (info.lang === 'en' && !info.enReady)) { toast(info.lang === 'ja' ? VO_TX.folJa : VO_TX.folNeedEn); return; }   /* asrlang：日文不支援、英文還沒下載模型＝照固定速度捲，不載引擎 */
    const en = info.lang === 'en', base = en ? VO_WPS_EN : VO_CPS;
    const hi = !en && VR.folM === 'hi' && !!info.enReady;   /* vopad：高準確＝中英雙語模型（還沒下載＝照標準模型跑） */
    const f = VR.fe = { base, hi, F: new VOFOLLOW.Follower(S.items.map(x => x.text), { rate0: base * VR.spd, lang: info.lang, hi, paras: S.paras }), items: S.items, eng: 'load', acc: 0, n: 0, ph: 0, out: [], got: false, sp: 0, dbg: [], t0: folNow(), dn: 0 }; if (VR.jump != null) folSeekSent(VR.jump);
    const r = await Promise.resolve(window.APP.call('vo_follow', { op: 'start', sample, hi })).catch(e => ({ ok: false, error: String(e && e.message || e) }));
    if (VR.fe !== f) return; if (r && r.ok) f.eng = 'on'; else folFallback(r && r.error === 'not-installed' ? 'none' : 'fail', r && r.error !== 'not-installed' ? r && r.error : '');
  }
  /* vf2 第四輪：除錯紀錄（最近 3000 筆）。vad＝開口／安靜的切換；hyp＝每次辨識更新（add＝比上一次多出來的字；整串變了才記 full。之後的位置、對不上的字數、有沒有接受、事件）；y＝每 0.5 秒的畫面位置與狀態；seek＝手動改位置。
     錄音結束時整段交給主程序寫到 logs/vofollow_last.json（含講稿與版面），只留在本機；作者回報「跟不上／亂跳」時附這個檔就能照樣重播 */
  function folInfo(sample) { if (sample === undefined) sample = voScript().items.map(x => x.text).join('\n').slice(0, 4000); return Promise.resolve(window.APP.call('vo_follow', { op: 'status', sample })).then(r => r || {}).catch(() => ({})); }
  function folNote() {   /* 設定框裡「跟著我講」下面一行：日文＝不支援（開關停用）；英文＝需要中英模型（附下載鈕） */
    if (!$('voFolNote')) return; folInfo().then(i => { const n = $('voFolNote'), tx = $('voFolTx'), b = $('voFolDl'); if (!n) return; VR.folLang = i.lang;
      const ja = i.lang === 'ja', zhHi = i.lang === 'zh' && VR.folM === 'hi', need = (i.lang === 'en' || zhHi) && !i.enReady; n.hidden = !(ja || need); b.hidden = !need || !!i.downloading; if ($('voFolMW')) $('voFolMW').hidden = i.lang !== 'zh';
      tx.textContent = ja ? VO_TX.folJa : i.downloading ? VO_TX.folDling : zhHi ? VO_TX.folNeedHi : VO_TX.folNeedEn; b.textContent = voF(VO_TX.folDl, { mb: i.mb || 128 });
      $('voFol').disabled = ja || VR.st !== 'idle'; if (ja) $('voFol').checked = false; });
  }
  function folDbg(e) { const f = VR.fe; if (!f || !f.dbg) return; e.t = +(folNow() - f.t0).toFixed(2); f.dbg.push(e); if (f.dbg.length > 3000) f.dbg.shift(); }
  function folDbgSave() { const f = VR.fe; if (!f || !f.dbg || !f.dbg.length || f.saved) return; f.saved = true; const F = f.F;
    try { Promise.resolve(window.APP.call('vo_follow', { op: 'log', d: { ver: 1, at: new Date().toISOString(), eng: f.eng, sents: f.items.map(x => x.text), tops: (VR.geo && VR.geo.tops) || null, view: f.view || null, H: ($('voPrompt') || {}).clientHeight || 0, fs: VR.fs, opt: F.o, evs: F.evs, log: f.dbg } })).catch(() => {}); } catch (e) {} }
  function folEnd() { VR.folTk = (VR.folTk || 0) + 1; if (VR.fe) { folDbgSave(); try { window.APP.call('vo_follow', { op: 'stop' }); } catch (e) {} } VR.fe = null; }
  function folPcm(d) {   /* 麥克風 PCM（VR.rate，已乘增益）→ 16 kHz Int16，每 100 毫秒送一包 */
    const f = VR.fe; if (!f || f.eng !== 'on' || VR.st !== 'rec') return; const r = VR.rate / 16000;
    for (let i = 0; i < d.length; i++) { f.acc += d[i]; f.n++; f.ph++; if (f.ph >= r) { f.ph -= r; const v = f.acc / f.n; f.out.push(v > 1 ? 32767 : v < -1 ? -32768 : Math.round(v * 32767)); f.acc = 0; f.n = 0; } }
    if (f.out.length >= 1600) { const pk = Int16Array.from(f.out); f.out = []; try { Promise.resolve(window.APP.call('vo_follow', { op: 'pcm', d: pk })).catch(() => {}); } catch (e) {} }
  }
  /* vf2 第三輪：手動改「現在要念的位置」（跟著我講開著、引擎正常時）。y＝讀稿區內容座標；animate＝用彈簧滑過去（點行、上下鍵；暫停中沒有畫面迴圈就直接到位） */
  function folOn() { return !!(VR.fe && VR.fe.eng === 'on' && (VR.st === 'rec' || VR.st === 'pause')); }   /* function 宣告（會提升）：voPromptDraw 在前面就用到 */
  function folSeek(y, animate) {
    const f = VR.fe; if (!folOn()) return false; folGeom(f);
    const anim = !!animate && VR.st === 'rec'; f.F.seek(y, folNow(), anim); if (anim || !f.dbgS || folNow() - f.dbgS > 0.5) { f.dbgS = folNow(); folDbg({ k: 'seek', y: +y.toFixed(1), pos: f.F.pos, anim: anim ? 1 : 0 }); } if (!anim) { f.y = f.gk ? f.F.y : null; const w = f.F._inv(f.F.y), it = f.items[w.i]; if (it) VR.rd = it.ea + w.f * (it.eb - it.ea); } return true;
  }
  function folGeom(f) {   /* 版面變了就把每句的 y、行高、每行字數／看得到幾行（vopad：停推字數跟字級連動）交給跟稿引擎 */
    const box = $('voPrompt'), G = box && voGeom(box); if (!G || G.tops.length !== f.items.length + 1 || f.gk === G.k) return; f.gk = G.k;
    const lh = parseFloat(getComputedStyle(box).lineHeight) || (VR.fs || 19) * 1.65, p = box.querySelector('p[data-i]'), fs = p ? parseFloat(getComputedStyle(p).fontSize) || VR.fs || 19 : VR.fs || 19;
    f.view = p && box.clientHeight ? { cols: +(p.clientWidth / fs * (f.F.en ? 0.4 : 1)).toFixed(1), rows: +(box.clientHeight / lh).toFixed(2) } : null; f.F.setGeom(G.tops, lh, f.view);   /* 英文以單字為單位：一行約等於中文字數的 0.4 倍 */
  }
  function folSeekSent(i) { const f = VR.fe; if (!f || f.eng === 'fail' || !f.F.S.sent[i]) return; folGeom(f); const u = f.F.S.sent[i].a; f.F.seek(f.F._Y(u), folNow(), false); f.F.pos = u; f.F.off = 0; if (f.gk) f.F.y = f.F.yF = Math.max(f.F.y, f.F.tops[i]);   /* 畫面放在那句的上緣（前後取平均過的 y 在段距旁會略高，會亮成上一句） */ f.y = f.gk ? f.F.y : null; folDbg({ k: 'seek', y: +f.F.y.toFixed(1), pos: u, via: 'ctl' }); }
  /* ---------- vopad（2026-12-02 作者）：控制器一鍵跳段。訊號與預設對應在 keymap.js 的 VOCTL；只在口白面板「讀稿」（放大的口白區或焦點在讀稿區）與「倒數／錄製／暫停」時作用，其他時候一律不攔。
     跳段＝直接把讀稿位置搬過去（跟著我講：seek，之前辨識到的字不算，之後照常跟；固定速度：改讀稿秒數），不用彈簧；不碰收音與錄影。
     段＝自己的稿用空行分的段；沒有空行（或片段字幕稿）＝一句一段。上一段：已經念進這段一截＝回這段開頭（重講），還在段首＝再往前一段 ---- */
  const voReading = () => drawer === 'voice' && voLive();
  const voIdleNav = () => { const box = $('voPrompt'); return drawer === 'voice' && VR.st === 'idle' && !VR.edit && !VR.noScr && !!box && (VR.big || box.contains(document.activeElement)); };
  const voSegs = S => (S.paras && S.paras.length ? [0].concat(S.paras.filter(i => i > 0)) : S.items.map((x, i) => i));
  const voCtlLoad = () => { if (VR.ctl) return VR.ctl; let v = null; try { v = JSON.parse(lsGet('vo.ctl') || 'null'); } catch (e) {} return (VR.ctl = window.EDITKEYS ? window.EDITKEYS.voClean(v) : {}); };
  const voCtlSave = v => { VR.ctl = v; lsSet('vo.ctl', JSON.stringify(v)); };
  function voSegTarget(segs, cur, startOf, dir, near) {   /* cur＝現在位置、startOf(段號)＝那段開頭（同一種單位）；near＝離段首多近算「還在段首」→ 回要跳去的段號，沒有下一段＝-1 */
    if (dir === 0) return 0; let k = 0; for (let j = 0; j < segs.length; j++) if (startOf(j) <= cur + 1e-6 + (near > 1 ? 0.5 : 0.05)) k = j;
    if (dir < 0) return cur - startOf(k) <= near && k > 0 ? k - 1 : k; return k + 1 < segs.length ? k + 1 : -1;
  }
  function voJump(dir) {
    const S = voScript(), box = $('voPrompt'); if (!S.items.length || !box) return false; const segs = voSegs(S);
    if (!voLive()) {   /* 讀稿（沒在錄）：捲讀稿區，不動播放頭 */
      const T = voGeom(box).tops, H = box.clientHeight, lh = parseFloat(getComputedStyle(box).lineHeight) || 30, at = VR.idleAt && Math.abs(VR.idleAt.top - box.scrollTop) < 2 && VR.idleAt.i < S.items.length ? VR.idleAt.i : null;
      const k = voSegTarget(segs, at != null ? T[at] : box.scrollTop < 2 ? T[0] : box.scrollTop + voLine() * H, j => T[segs[j]], dir, lh * 0.8); if (k < 0) return true; const i = segs[k];
      box.scrollTo({ top: Math.max(0, T[i] - voLine() * H), behavior: 'auto' }); VR.idleAt = { i, top: box.scrollTop }; for (const p of box.querySelectorAll('p')) p.classList.toggle('on', +p.dataset.i === i); VR.cur = i; return true;
    }
    const f = VR.fe && VR.fe.eng !== 'fail' ? VR.fe : null; let k;
    if (f && f.eng === 'on') { folGeom(f); k = voSegTarget(segs, f.F.pos + f.F.off, j => f.F.S.sent[segs[j]].a, dir, 6); }
    else k = voSegTarget(segs, VR.rd, j => S.items[segs[j]].ea, dir, 1.5);
    if (k < 0) return true; const i = segs[k]; VR.man = 0; VR.manDrag = false; VR.jump = i; VR.rd = S.items[i].ea; if (f) folSeekSent(i); voPromptDraw(); return true;
  }
  function voHoldSet(on) {   /* 停住／繼續「跟著」：停住時讀稿不動（辨識到什麼都不跟、固定速度不走），錄音照錄 */
    if (VR.hold === !!on) return; VR.hold = !!on; const f = VR.fe; if (!on && f && f.eng === 'on') { f.F.seek(f.F.y, folNow(), false); f.sp = 0; }   /* 繼續：從停住的地方接著跟，停住期間講的不算 */
    folDbg({ k: 'hold', on: on ? 1 : 0 }); voUI();
  }
  function voCtlRun(act) {
    if (act === 'voPrev') return voJump(-1); if (act === 'voNext') return voJump(1); if (act === 'voTop') return voJump(0);
    if (act === 'voHold') { if (VR.st === 'rec' || VR.st === 'pause') voHoldSet(!VR.hold); return true; }
    if (act === 'voRecPz') { voPause(); return true; }
    return false;
  }
  const voNavAct = a => a === 'voPrev' || a === 'voNext' || a === 'voTop';
  function voCtlSignal(sig) {   /* 手把（鍵盤走 voCtlKey） */
    voCtlLast(sig); if (VR.learn) return voLearnPut(sig);
    const K = window.EDITKEYS, act = K && K.voAction(voCtlLoad(), sig); if (!act) return;
    if (voReading()) { VR.ctlSeen = true; voCtlRun(act); } else if (voIdleNav() && voNavAct(act)) voCtlRun(act);
  }
  const CTL_EAT = new Set();   /* keydown 吃掉的鍵，keyup 也要吃（焦點在按鈕上時，空白鍵是放開才按下去） */
  const ctlEat = ev => { ev.preventDefault(); ev.stopPropagation(); CTL_EAT.add(ev.code || ev.key); };
  function voCtlKey(ev) {
    const K = window.EDITKEYS; if (!K) return;
    if (VR.learn) {
      ctlEat(ev); if (ev.repeat) return; if (ev.key === 'Escape') return voLearnEnd(false);
      if (/^(Shift|Control|Alt|Meta)$/.test(ev.key)) { VR.learn.mod = ev.code || ev.key; return; }   /* 單獨一顆修飾鍵（有些腳踏板）：放開時才收，中間按了別的鍵就是組合鍵 */
      VR.learn.mod = ''; const sg = K.voSig(ev); if (sg) { voCtlLast(sg); voLearnPut(sg); } return;
    }
    const reading = voReading(), idle = !reading && voIdleNav(), pop = $('voPop'), popOn = !!pop && !pop.hidden, sig = K.voSig(ev);
    if (popOn && sig) voCtlLast(sig);
    if (!sig || (!reading && !idle)) return;
    const t = ev.target; if (t && (t.isContentEditable || t.tagName === 'TEXTAREA' || (t.tagName === 'INPUT' && !/^(range|checkbox|radio|button)$/.test(t.type)) || (idle && /^(INPUT|SELECT)$/.test(t.tagName)))) return;
    if (idle && (popOn || ($('keysPop') && !$('keysPop').hidden))) return;
    const learned = voCtlLoad(), act = K.voAction(learned, sig), mine = K.VOCTL.ACTS.some(a => (learned[a] || []).indexOf(sig) >= 0);
    if (!act && sig === 'escape' && reading && VR.ctlSeen && !popOn) { const now = performance.now(); if (now - VR.escAt > 2000 || ev.repeat) { ctlEat(ev); if (!ev.repeat) { VR.escAt = now; toast(VO_TX.ctlEsc); } } return; }
    if (reading) { const guard = K.VOCTL.GUARD.indexOf(sig) >= 0; if (!act && !guard) return; ctlEat(ev); if (mine || K.VOCTL.PRESENTER.indexOf(sig) >= 0) VR.ctlSeen = true; if (act && !ev.repeat) voCtlRun(act); return; }
    if (act && voNavAct(act)) { ctlEat(ev); if (!ev.repeat) voCtlRun(act); }
  }
  function voCtlKeyUp(ev) {
    if (VR.learn && VR.learn.mod && VR.learn.mod === (ev.code || ev.key)) { const sg = 'key:' + VR.learn.mod; VR.learn.mod = ''; voCtlLast(sg); voLearnPut(sg); }
    if (CTL_EAT.delete(ev.code || ev.key)) { ev.preventDefault(); ev.stopPropagation(); }
  }
  /* 遊戲手把（Gamepad API）：口白面板開著（或正在學習）時每 40 毫秒看一次，剛按下／剛推過去的才算一次 */
  const PAD = new Map();
  function voPadPoll() {
    if (drawer !== 'voice') { if (VR.learn) voLearnEnd(false); PAD.clear(); return; }
    const L = navigator.getGamepads ? navigator.getGamepads() : []; for (const g of L) { if (!g) continue; const was = PAD.get(g.index), now = new Set();
      g.buttons.forEach((b, i) => { if (b.pressed) now.add('pad:b' + i); });
      g.axes.forEach((v, i) => { if (i > 1) return; for (const [s, k] of [['-', -v], ['+', v]]) { const id = 'pad:a' + i + s; if (k > 0.6 || (k > 0.35 && was && was.has(id))) now.add(id); } });
      PAD.set(g.index, now); for (const id of now) if (was ? !was.has(id) : /^pad:b/.test(id)) voCtlSignal(id); }   /* 第一次看到這支手把：瀏覽器要按一下才回報，那一下也算；軸只記基準（有些裝置的軸停在端點） */
  }
  /* 學習模式（設定框〔設定控制器〕）：依序按裝置上要用的鍵 → 記下（跨專案的使用者設定）。可略過某一步；Esc／×＝取消不改 */
  function voLearnStart() { if (VR.st !== 'idle') return; VR.learn = { step: 0, got: {}, at: -1e9, mod: '', note: '' }; voCtlUI(); }
  function voLearnPut(sig) {
    const L = VR.learn, K = window.EDITKEYS; if (!L || !sig) return; const now = performance.now(); if (now - L.at < 350) return; L.at = now;   /* 一按送兩個訊號的遙控器：只收第一個 */
    const dup = K.VOCTL.ACTS.find(a => (L.got[a] || []).indexOf(sig) >= 0); if (dup) { L.note = voF(VO_TX.ctlDup, { key: K.voLabel(sig, MAC), name: VO_TX.ctlActs[dup] }); return voCtlUI(); }
    L.got[K.VOCTL.ACTS[L.step]] = [sig]; L.note = ''; L.step++; if (L.step >= K.VOCTL.ACTS.length) voLearnEnd(true); else voCtlUI();
  }
  function voLearnSkip() { const L = VR.learn; if (!L) return; L.step++; L.note = ''; if (L.step >= window.EDITKEYS.VOCTL.ACTS.length) voLearnEnd(true); else voCtlUI(); }
  function voLearnEnd(keep) { const L = VR.learn; if (!L) return; VR.learn = null; if (keep && Object.keys(L.got).length) { voCtlSave(L.got); toast(VO_TX.ctlSaved); } voCtlUI(); }
  function voCtlReset() { VR.learn = null; voCtlSave({}); voCtlUI(); toast(VO_TX.ctlResetDone); }
  function voCtlLast(sig) { const e = $('voCtlLast'); if (!e || !window.EDITKEYS) return; VR.lastSig = sig; e.textContent = voF(VO_TX.ctlLast, { key: window.EDITKEYS.voLabel(sig, MAC) }); e.hidden = false; }
  const voCtlKeys = a => { const K = window.EDITKEYS, l = voCtlLoad(), own = l[a] || []; return (own.length ? own : K.voKeysOf(l, a).filter(k => !/^pad:/.test(k))).map(k => K.voLabel(k, MAC)).join(' ') || '—'; };
  function voCtlUI() {
    const box = $('voCtlMap'), K = window.EDITKEYS; if (!box || !K) return; const L = VR.learn, learned = voCtlLoad();
    box.innerHTML = K.VOCTL.ACTS.map((a, i) => '<span class="vo-ck' + (L && L.step === i ? ' now' : '') + '">' + escH(VO_TX.ctlActs[a]) + '</span><b class="' + (L && L.step === i ? 'now' : '') + (!L && learned[a] ? ' own' : '') + '">' + escH(L ? (L.got[a] ? K.voLabel(L.got[a][0], MAC) : L.step === i ? '…' : '—') : voCtlKeys(a)) + '</b>').join('');
    const tx = $('voCtlTx'); tx.textContent = L ? L.note || voF(VO_TX.ctlAsk, { name: VO_TX.ctlActs[K.VOCTL.ACTS[L.step]] }) : Object.keys(learned).length ? VO_TX.ctlMine : VO_TX.ctlDef;
    $('voCtlLearn').hidden = !!L; $('voCtlLearn').disabled = VR.st !== 'idle'; $('voCtlSkip').hidden = !L; $('voCtlX').hidden = !L; $('voCtlReset').hidden = !!L; $('voCtlReset').disabled = VR.st !== 'idle' || !Object.keys(learned).length;
  }
  function folStep(dt) {   /* 錄音中每個畫面：回傳 true＝已由辨識決定讀稿位置；false＝呼叫端走固定速度 */
    const f = VR.fe; if (!f || f.eng === 'fail') return false; if (f.eng !== 'on' || VR.hold) return true;   /* 載入中、控制器按了「停住」（vopad）：先不動 */
    const t = folNow(); f.F.level(VR.fpl || 0, t);   /* 用原始峰值：VR.lvl 是給畫面看的衰減值，講完還要 0.3 秒才掉到門檻下，會讓「安靜了」晚 0.3 秒（句尾多推一點） */ folGeom(f); const r = f.F.tick(t);
    if (!f.got) { f.sp = r.state === 'follow' || r.state === 'lost' ? f.sp + dt : 0; if (f.sp > 4) { folFallback('fail'); return false; } }
    { const sp = f.F.speaking(t); if (sp !== f.dbgSp) { f.dbgSp = sp; folDbg({ k: 'vad', on: sp ? 1 : 0 }); } }
    const it = f.items[r.i]; if (it) VR.rd = it.ea + r.f * (it.eb - it.ea); f.y = f.gk ? r.y : null; f.state = r.state; f.rate = r.rate; if (t - (f.dbgT || 0) >= 0.5) { f.dbgT = t; folDbg({ k: 'y', y: +r.y.toFixed(1), i: r.i, at: r.at, st: r.state, g: +r.g.toFixed(2), rate: +r.rate.toFixed(2), lv: +VR.lvl.toFixed(3) }); } return true;
  }
  /* 音量錶：跟 W11b 時間軸同一個元件（TLSHARED.levelMeter，綠／黃／紅、峰值紅點），橫放（.lvmeter.h）；餵的是麥克風每個畫面的峰值（已乘輸入增益） */
  function voMeterFeed() { VR.fpl = VR.fp;   /* vf2：這一格的原始峰值（沒衰減），給跟著我講判斷開口／安靜 */ if (!VR.meter) { VR.fp = 0; return; } const db = VR.fp > 0 ? 20 * Math.log10(VR.fp) : -Infinity; VR.fp = 0; VR.meter.feed({ 'lavfi.astats.1.Peak_level': String(db) }); }
  function voLoop() {   /* 錄音中每個畫面：時間軸那段長度＋波形、音量表、讀稿機高亮、秒數（≥30 次／秒） */
    VR.raf = requestAnimationFrame(voLoop); VR.lvl *= 0.85; voMeterFeed();
    { const now = performance.now(), dt = VR.lt ? Math.min(0.1, (now - VR.lt) / 1000) : 0; VR.lt = now; if (VR.st === 'rec' && !folStep(dt) && !VR.hold) VR.rd += dt * ((VR.fe && VR.fe.spd) || VR.spd); }   /* 讀稿秒數：只有真的在錄才走（倒數、暫停不走）；拖速度拉桿下一格就生效 */
    if (store.voRec) { const len = VR.n / VR.rate; if (store.voRec.dur !== len) { store.voRec.out_s = store.voRec.dur = len; if (!voFree(store.voRec.track, VR.start, VR.start + len)) { store.voRec.track = voPick(VR.start, VR.start + len); VR.moved = (VR.moved || 0) + 1; voUI(); } store.voRec.peaks = VR.peaks; VR.upd++; if (!store.view.playing) emit('time', store.view.t); } }   /* 播放中監視器每格送 time 時間軸就會重畫；停住（播到結尾）時自己踢 */
    if (VR.st === 'rec' && VR.useRx && !VR.pauses && store.view.playing) { const el = (performance.now() - VR.t0) / 1000, mv = (store.view.t || 0) - VR.start; if (mv > 0.02 && el < 3) { const lag = el - mv; if (VR.lagS && VR.lagS.length < 200) VR.lagS.push([+el.toFixed(3), +lag.toFixed(4)]); if (lag >= 0 && lag < 1.5 && (VR.lag == null || lag < VR.lag)) VR.lag = lag; } }   /* reaction：開錄到時間軸真的開始走的延遲（取最小＝最接近真實；只量開頭 3 秒、沒暫停過） */
    if (VR.noScr) voBigMt();
    voPromptDraw(); { const fe = VR.fe, v = $('voSpdV'); if (fe && fe.eng === 'on' && fe.rate && v && !$('voPop').hidden) { const tx = voF(VO_TX.spdAuto, { n: (fe.rate / fe.base).toFixed(1) }); if (v.textContent !== tx) v.textContent = tx; } }   /* vf2：設定框開著時，速度顯示目前量到的語速 */
    if (VR.st === 'rec' || VR.st === 'pause') { const e = $('voStat'), txt = voStatTx(); if (VR.fe && VR.fe.state === 'lost' && VR.st === 'rec') { /* 稿外即興：狀態列提示（下面一般文字被覆蓋） */ const lt = VO_TX.folLost; if (e.textContent !== lt) e.textContent = lt; } else if (e.textContent !== txt) e.textContent = txt; }
  }
  const VO_WORKLET = "class R extends AudioWorkletProcessor{constructor(){super();this.on=false;this.b=new Float32Array(1024);this.k=0;this.port.onmessage=e=>{this.on=!!e.data};}process(inp){const c=inp[0]&&inp[0][0];if(!c)return true;for(let i=0;i<c.length;i++){this.b[this.k++]=c[i];if(this.k===1024){this.port.postMessage({on:this.on,d:this.b},[this.b.buffer]);this.b=new Float32Array(1024);this.k=0;}}return true;}}registerProcessor('vorec',R);";
  /* djicam（2026-12-01，作者外接 DJI Osmo Pocket：選得到、錄不出畫面，切幾次整個口白卡死）：
     ① getUserMedia 加逾時（UVC 裝置卡住時 Promise 永遠不回 → 狀態機停在倒數）；逾時後才回來的串流立刻停掉，不佔著裝置
     ② 開得起來還要真的有畫面（DJI 不在網路攝影機模式／格式談不攏＝黑畫面）；沒畫面＝停掉換下一種要求
     ③ 降級：先照畫質要求（ideal），開不起來／沒畫面就不帶解析度與幀率再試一次（裝置自己挑格式）；成功的那一級記住，下次直接用
     ④ 每次開新的之前先停掉舊的（含試開中的），VR.camSeq 讓晚到的結果自己收掉 */
  const CAM_TMO = 8000, CAM_FRAME_TMO = 4000, CAM_STOP_TMO = 5000;
  const voStopS = s => { try { s && s.getTracks().forEach(t => t.stop()); } catch (e) {} };
  function voGum(cs, ms) {
    return new Promise((res, rej) => { let fin = false; const tm = setTimeout(() => { fin = true; const e = new Error('getUserMedia timeout'); e.name = 'TimeoutError'; rej(e); }, ms);
      Promise.resolve().then(() => navigator.mediaDevices.getUserMedia(cs)).then(s => { if (fin) return voStopS(s); fin = true; clearTimeout(tm); res(s); }, e => { if (fin) return; fin = true; clearTimeout(tm); rej(e); }); });
  }
  function voFrames(stream, ms) {   /* 等第一格畫面；回 {w,h} 或 null（沒畫面） */
    const tr = stream && stream.getVideoTracks()[0]; if (!tr) return Promise.resolve(null);
    return new Promise(res => { const v = document.createElement('video'); v.muted = true; v.playsInline = true; v.srcObject = new MediaStream([tr]); let fin = false;
      const end = r => { if (fin) return; fin = true; clearTimeout(tm); try { v.pause(); } catch (e) {} v.srcObject = null; res(r); };
      const ok = () => { if (v.videoWidth > 0) end({ w: v.videoWidth, h: v.videoHeight }); };
      const tm = setTimeout(() => end(null), ms);
      if (v.requestVideoFrameCallback) v.requestVideoFrameCallback(ok); else v.addEventListener('loadeddata', ok);
      v.play().catch(() => {}); });
  }
  const camLvl = {};   /* 裝置 → 成功的降級級數（0＝照畫質要求、1＝不帶解析度） */
  async function voCamOpen(audio, my) {   /* 回 { stream, size, lvl } 或 { err:{name,message} }；my＝VR.camSeq，被新的一次取代就收掉回 { stale } */
    const base = VR.camDev ? { deviceId: { exact: VR.camDev } } : {}, key = VR.camDev || '';
    const lv = [Object.assign({}, base, { width: { ideal: VR.camRes === 720 ? 1280 : 1920 }, height: { ideal: VR.camRes === 720 ? 720 : 1080 }, frameRate: { ideal: 30 } }), Object.keys(base).length ? base : true];
    let err = null;
    for (let i = camLvl[key] || 0; i < lv.length; i++) {
      let s = null; try { s = await voGum(audio ? { audio, video: lv[i] } : { video: lv[i] }, CAM_TMO); }
      catch (e) { err = e; if (my !== VR.camSeq) return { stale: true }; const nm = e && e.name; if (nm === 'NotAllowedError' || nm === 'NotFoundError' || nm === 'TimeoutError' || nm === 'SecurityError') break; continue; }   /* 權限／找不到／卡住：降級也沒用 */
      if (my !== VR.camSeq) { voStopS(s); return { stale: true }; }
      const size = await voFrames(s, CAM_FRAME_TMO);
      if (my !== VR.camSeq) { voStopS(s); return { stale: true }; }
      if (!size) { voStopS(s); err = { name: 'NoFrames', message: 'no frames' }; continue; }
      camLvl[key] = i; return { stream: s, size, lvl: i };
    }
    return { err: err || { name: 'Error', message: '' } };
  }
  function voCamErr(e) { const nm = e && e.name; return nm === 'NotAllowedError' ? LC.t('reel.shell.vo.camDenied', { v: ((window.APP&&window.APP.name)||'Atro') + '' }) : nm === 'TimeoutError' ? voF(VO_TX.camTimeout, { n: CAM_TMO / 1000 }) : nm === 'NoFrames' ? VO_TX.camBlack : nm === 'NotReadableError' || nm === 'AbortError' ? VO_TX.camBusy : nm === 'NotFoundError' || nm === 'OverconstrainedError' ? VO_TX.camNone : LC.t('reel.shell.c.voOpen.03', { v: (e && e.message || e) + '' }); }
  async function voCamProbe() {   /* 選攝影機時先試開一下（只開影像、不開麥克風）：可用＝顯示實際畫面大小；不行＝狀態列紅字＋吐司，不必等到按錄影才知道 */
    if (VR.st !== 'idle' || !VR.cam || !navigator.mediaDevices) return; const my = ++VR.camSeq;
    VR.err = ''; voUI(); const r = await voCamOpen(null, my); if (r.stale) return;
    if (r.stream) { voStopS(r.stream); const o = $('voCamSel').selectedOptions[0]; toast(voF(VO_TX.camOk, { name: (o && o.value ? o.textContent : VO_TX.camDef), w: r.size.w, h: r.size.h })); }
    else { VR.err = voCamErr(r.err); toast(VR.err); }
    if (VR.st === 'idle') voUI();
  }

  /* reaction（2026-12-01，作者：沒放稿子也能直接錄；沒稿子就在提詞區顯示錄影畫面）：
     沒稿（自己的講稿空＋片段也沒字幕）＋旁白面板開著＋閒置＝先把裝置打開給你看：開攝影機＝即時預覽（只開影像），沒開＝麥克風電平（只開聲音）。
     開始錄、收面板、改成有稿、換裝置＝先停掉（裝置不重複占用）；開不起來＝狀態列紅字，同一組設定不再重試（換裝置／關開攝影機才再試）。 */
  const PV = { kind: '', key: '', stream: null, ctx: null, an: null, buf: null, raf: 0, seq: 0, busy: false, failKey: '' };
  function pvWant() {
    if (!VR.built || drawer !== 'voice' || VR.st !== 'idle' || VR.edit || document.hidden || !store.data || !navigator.mediaDevices) return '';
    VR.noScr = !voScript().items.length; { const sc = $('voScr'); if (sc && sc.classList.contains('vo-noscr') !== VR.noScr) voPromptDraw(true); }
    return VR.noScr ? (VR.cam ? 'cam' : 'mic') : '';
  }
  function pvStop() {
    PV.seq++; PV.busy = false; cancelAnimationFrame(PV.raf); PV.raf = 0; voStopS(PV.stream); PV.stream = null; try { PV.ctx && PV.ctx.close(); } catch (e) {} PV.ctx = PV.an = null;
    if (PV.kind === 'cam' && VR.st === 'idle') { const v = $('voCamV'); if (v) { try { v.pause(); } catch (e) {} v.srcObject = null; v.hidden = true; } }
    if (PV.kind === 'mic' && VR.st === 'idle') { VR.lvl = 0; VR.fp = 0; voBigMt(); if (VR.meter) VR.meter.prop('pause', true); }
    PV.kind = ''; PV.key = '';
  }
  function voBigMt() {   /* 大電平（沒稿沒攝影機）：VR.lvl＝峰值（已乘增益），−60～0 dB */
    const i = $('voBigI'); if (!i) return; const db = VR.lvl > 1e-5 ? 20 * Math.log10(VR.lvl) : -Infinity, w = isFinite(db) ? Math.max(0, Math.min(1, (db + 60) / 60)) : 0;
    i.style.transform = 'scaleX(' + w.toFixed(3) + ')'; i.classList.toggle('hot', db > -3); const now = performance.now();
    if (now - (VR.bigT || 0) > 120) { VR.bigT = now; const tx = isFinite(db) && db > -60 ? Math.round(db) + ' dB' : '−∞'; const v = $('voBigV'); if (v.textContent !== tx) v.textContent = tx; }
  }
  async function pvSync() {
    const want = pvWant(), key = want ? want + '|' + (want === 'cam' ? VR.camDev + '|' + VR.camRes : VR.dev) : '';
    if (!want) { if (PV.kind) pvStop(); return; }
    if (PV.key === key || PV.failKey === key) return;
    pvStop(); PV.key = key; PV.kind = want; PV.busy = true; const my = PV.seq;
    const pa = await Promise.resolve(window.APP.call(want === 'cam' ? 'cam_access' : 'mic_access', {})).catch(() => null);
    if (my !== PV.seq) return;
    if (!pa || !pa.ok) { PV.busy = false; PV.failKey = key; VR.perm = true; VR.permCam = want === 'cam' && pa && pa.kind !== 'microphone'; return voUI(); }
    if (want === 'cam') {
      const r = await voCamOpen(null, ++VR.camSeq); if (my !== PV.seq) { if (r.stream) voStopS(r.stream); return; }
      PV.busy = false; if (r.stale) { PV.key = ''; return setTimeout(pvSync, 200); }   /* 被試開／開錄取代：等一下再看要不要開 */
      if (!r.stream) { PV.failKey = key; VR.err = voCamErr(r.err); return voUI(); }
      PV.stream = r.stream; if (VR.err) { VR.err = ''; voUI(); } const v = $('voCamV'); v.srcObject = r.stream; v.classList.toggle('mir', VR.camMir); v.hidden = false; v.play().catch(() => {}); return;
    }
    let st = null; try { st = await voGum({ audio: { deviceId: VR.dev ? { exact: VR.dev } : undefined, echoCancellation: false, noiseSuppression: false, autoGainControl: false, channelCount: 1 } }, CAM_TMO); }
    catch (e) { if (my !== PV.seq) return; PV.busy = false; PV.failKey = key; VR.err = e && e.name === 'NotAllowedError' ? LC.t('reel.shell.s.voOpen.01') : LC.t('reel.shell.c.voOpen.03', { v: (e && e.message || e) + '' }); return voUI(); }
    if (my !== PV.seq) { voStopS(st); return; }
    PV.busy = false; PV.stream = st; try { PV.ctx = new AudioContext(); const an = PV.an = PV.ctx.createAnalyser(); an.fftSize = 2048; PV.buf = new Float32Array(an.fftSize); PV.ctx.createMediaStreamSource(st).connect(an); } catch (e) { return; }
    if (VR.meter) VR.meter.prop('pause', false); voMics();
    const g = () => Math.pow(10, VR.gain / 20);
    const loop = () => { if (my !== PV.seq || !PV.an) return; PV.raf = requestAnimationFrame(loop); PV.an.getFloatTimeDomainData(PV.buf); let pk = 0; for (let i = 0; i < PV.buf.length; i++) { const a = Math.abs(PV.buf[i]); if (a > pk) pk = a; } pk *= g(); VR.lvl = Math.max(VR.lvl * 0.85, pk); if (pk > VR.fp) VR.fp = pk; voMeterFeed(); voBigMt(); };
    loop();
  }
  document.addEventListener('visibilitychange', () => { if (VR.built) pvSync(); });
  async function voOpen() {
    VR.perm = false; VR.err = '';
    pvStop(); VR.useCam = !!VR.cam; VR.useRx = VR.useCam && !!VR.rx; VR.permCam = false; const my = ++VR.camSeq; voStopS(VR.stream); VR.stream = null;   /* 舊的（試開中、上一輪沒收乾淨）一律先停 */
    if (VR.useCam && !window.MediaRecorder) { VR.err = VO_TX.camNoRec; VR.useCam = false; return false; }
    const pa = await Promise.resolve(window.APP.call(VR.useCam ? 'cam_access' : 'mic_access', {})).catch(e => ({ ok: false, error: String(e && e.message || e) }));
    if (my !== VR.camSeq) return null;   /* djicam：null＝被新的一次取代（倒數中按停止又再按錄），呼叫端什麼都不要動 */
    if (!pa || !pa.ok) { VR.perm = true; VR.permCam = VR.useCam && pa && pa.kind !== 'microphone'; VR.err = pa && pa.status === 'denied' ? (VR.useCam && pa.kind === 'camera' ? LC.t('reel.shell.vo.camDenied', { v: ((window.APP&&window.APP.name)||'Atro') + '' }) : null) ||  LC.t('reel.shell.c.voOpen.01', { v: ((window.APP&&window.APP.name)||'Atro') + '' }) : LC.t('reel.shell.c.voOpen.02', { v: (pa && pa.error ? LC.t('shared.x.colonTail', { s: pa.error + '' }) : '') + '' }); return false; }
    try { const au = { deviceId: VR.dev ? { exact: VR.dev } : undefined, echoCancellation: false, noiseSuppression: false, autoGainControl: false, channelCount: 1 };
      if (VR.useCam) { const r = await voCamOpen(au, my); if (r.stale) return null; if (r.err) { if (r.err.name === 'NotAllowedError') { VR.perm = true; VR.permCam = true; } VR.err = voCamErr(r.err); return false; }
        VR.stream = r.stream; VR.camSize = r.size; if (r.lvl > 0) toast(voF(VO_TX.camLow, { w: r.size.w, h: r.size.h })); }   /* 降級成功：照錄，告訴使用者實際大小 */
      else { VR.stream = await voGum({ audio: au }, CAM_TMO); if (my !== VR.camSeq) { voStopS(VR.stream); VR.stream = null; return null; } } }
    catch (e) { const nm = e && e.name; if (nm === 'NotAllowedError') { VR.perm = true; VR.permCam = VR.useCam; } VR.err = nm === 'NotAllowedError' ? (VR.useCam ? LC.t('reel.shell.vo.camDenied', { v: ((window.APP&&window.APP.name)||'Atro') + '' }) : LC.t('reel.shell.s.voOpen.01')) : nm === 'NotReadableError' && VR.useCam ? VO_TX.camBusy : (nm === 'NotFoundError' || nm === 'OverconstrainedError') && VR.useCam ? VO_TX.camNone : nm === 'NotFoundError' || nm === 'OverconstrainedError' ? LC.t('reel.shell.s.voOpen.02') : LC.t('reel.shell.c.voOpen.03', { v: (e && e.message || e) + '' }); return false; }
    voMics();   /* 有權限後裝置名稱才拿得到 */
    if (VR.useCam) { const v = $('voCamV'); if (v) { v.srcObject = new MediaStream(VR.stream.getVideoTracks()); v.classList.toggle('mir', VR.camMir); v.hidden = false; v.play().catch(() => {}); } }   /* G3：預覽（倒數中就看得到自己） */
    const ctx = VR.ctx = new AudioContext({ sampleRate: 48000 }); VR.rate = VR.ctx.sampleRate;
    const url = URL.createObjectURL(new Blob([VO_WORKLET], { type: 'text/javascript' })); try { await VR.ctx.audioWorklet.addModule(url); } finally { URL.revokeObjectURL(url); }
    if (my !== VR.camSeq) { try { ctx.close(); } catch (e) {} return null; }
    VR.node = new AudioWorkletNode(VR.ctx, 'vorec'); VR.ctx.createMediaStreamSource(VR.stream).connect(VR.node);
    const g = Math.pow(10, VR.gain / 20);   /* 輸入增益：錄進檔案、波形、音量錶都是乘過的 */
    VR.node.port.onmessage = e => { const d = e.data.d; let pk = 0; for (let i = 0; i < d.length; i++) { if (g !== 1) d[i] *= g; const a = d[i] < 0 ? -d[i] : d[i]; if (a > pk) pk = a; } if (pk > VR.lvl) VR.lvl = pk; if (pk > VR.fp) VR.fp = pk;
      if (!e.data.on || VR.st !== 'rec') return; folPcm(d); VR.chunks.push(d); VR.n += d.length; VR.pk = Math.max(VR.pk, pk); VR.pkN = (VR.pkN || 0) + d.length; if (VR.pkN >= VR.rate * 0.05) { VR.peaks.push(Math.min(1, VR.pk * 1.4)); VR.pk = 0; VR.pkN = 0; } };   /* 波形：每 0.05 秒一個峰值 */
    if (VR.meter) VR.meter.prop('pause', false);
    return true;
  }
  function voClose() { VR.camSeq++;   /* djicam：還在開的（倒數中按停止）回來時自己收掉 */ { const v = $('voCamV'); if (v) { try { v.pause(); } catch (e) {} v.srcObject = null; v.hidden = true; } } VR.rec = null; try { VR.node && VR.node.disconnect(); } catch (e) {} try { VR.ctx && VR.ctx.close(); } catch (e) {} try { VR.stream && VR.stream.getTracks().forEach(t => t.stop()); } catch (e) {} VR.node = VR.ctx = VR.stream = null; folEnd(); VR.lvl = 0; VR.fp = 0; if (VR.meter) VR.meter.prop('pause', true); }
  const MON = () => window.ReelMonitor || {};
  async function voStart() {
    if (VR.st !== 'idle' || !store.data) return; VR.moved = 0; voLearnEnd(false); voEditOff(); voPop(false);
    if (MON().recSnap) MON().recSnap();   /* B2：先拍下錄音前的模式／素材預覽／位置，結束時還原（倒數取消也一樣） */
    if (MON().srcOn && MON().srcOn()) MON().srcExit();   /* 素材預覽中：先回整支影片 */
    if (store.view.playing) store.run('play.toggle');
    VR.st = 'count'; voUI(); let op = false; try { op = await voOpen(); } catch (e) { VR.err = LC.t('reel.shell.c.voOpen.03', { v: (e && e.message || e) + '' }); }   /* djicam：開裝置任何一步出錯都回閒置（以前 AudioContext／worklet 丟例外＝卡在倒數） */
    if (op === null) return;
    if (!op) { if (VR.st === 'count') { VR.st = 'idle'; voClose(); voUI(); if (VR.err) toast(VR.err); } return; }
    if (VR.st !== 'count') { voClose(); return; }   /* 倒數前就按了停止 */
    if (MON().recMode) { await MON().recMode(true); if (VR.st !== 'count') { MON().recMode(false); voClose(); return; } }   /* U9：監視器已切成整支，說明一次（吐司）*/ if (MON().recMode) toast(VO_TX.recMonTip);   /* A1：錄製中監視器一律整支（story）連續播、忽略循環／片段模式；載好再倒數／開錄，結束時 voStop 還原 */
    VR.chunks = []; VR.n = 0; VR.peaks = []; VR.pk = 0; VR.pkN = 0; VR.upd = 0; VR.rd = 0; VR.lt = 0; VR.pauses = 0; VR.hold = false; VR.jump = null; VR.ctlSeen = false; VR.escAt = -1e9; folBegin(); cancelAnimationFrame(VR.raf); VR.raf = requestAnimationFrame(voLoop);
    const go = () => { if (VR.st !== 'count') return; $('voCd').hidden = true; VR.start = Math.max(0, store.view.t || 0); VR.st = 'rec'; VR.t0 = performance.now();
      store.voRec = { id: '__rec', name: LC.t('reel.shell.s.go.01'), file: '', track: voPick(VR.start, VR.start + 0.3), start_s: VR.start, in_s: 0, out_s: 0, dur: 0, gain_db: 0, mute: false, peaks: VR.peaks };
      if (VR.useCam && VR.stream) { VR.camChunks = []; try { const mt = [...(window.__camWebm ? [] : ['video/mp4;codecs=avc1.640028,mp4a.40.2', 'video/mp4;codecs=avc1,mp4a.40.2']), 'video/webm;codecs=vp9,opus', 'video/webm;codecs=vp8,opus', 'video/webm'].find(m => MediaRecorder.isTypeSupported(m)); VR.rec = new MediaRecorder(VR.stream, { mimeType: mt, videoBitsPerSecond: VR.camRes === 720 ? 5e6 : 10e6, audioBitsPerSecond: 192000, videoKeyFrameIntervalDuration: 1000 }); VR.rec.ondataavailable = e => { if (e.data && e.data.size) VR.camChunks.push(e.data); }; VR.camOn = 0; VR.rec.onstart = () => { VR.camOn = performance.now(); }; VR.rec.start(1000); } catch (e) { VR.rec = null; VR.useCam = false; toast(VO_TX.camNoRec); }
        { const vt = VR.stream.getVideoTracks()[0]; if (vt) vt.onended = () => { if (VR.st === 'rec' || VR.st === 'pause') { toast(VO_TX.camLost); voStop(); } }; } }   /* djicam：錄到一半攝影機斷線／換模式（track ended）＝自動停、存下已錄的部分 */   /* G3：影像＋聲音一起錄，跟 PCM 同一刻開始。cam2：優先 MP4（H.264＋AAC，系統硬體編碼）＝停錄後主程序只重新封裝、不轉檔；不支援才退 webm（主程序轉檔）。關鍵影格每秒一格（拖動順）；聲音 192k（Chromium AAC 預設只有 ~80k）。window.__camWebm＝測試強制走 webm 退路 */
      VR.lag = null; VR.lagS = []; VR.node.port.postMessage(true);
      if (VR.useRx) { if (MON().recMute) MON().recMute(VR.rxMon === 'off'); if (MON().recDb) MON().recDb(VR.rxMon === 'low' ? -12 : 0); if (VR.rxMon !== 'off' && !VR.rxWarned) { VR.rxWarned = true; toast(VO_TX.rxPhones); } }   /* reaction：原片聲音照「原片聲音」設定（預設出聲，第一次提醒戴耳機） */
      else if (MON().recMute) MON().recMute(VR.duck); if (!store.view.playing) store.run('play.toggle'); voUI(); };
    if (!VR.cd) return go();
    VR.cdN = VR.cd; const cd = $('voCd'); const tick = () => { if (VR.st !== 'count') return; if (VR.cdN <= 0) return go(); cd.hidden = false; cd.textContent = VR.cdN; try { store.mpv('show-text', '${osd-ass-cc/0}{\\fs120\\b1}' + VR.cdN, 900); } catch (e) {} VR.cdN--; VR.cdT = setTimeout(tick, 1000); }; tick();
  }
  function voPause() {
    if (VR.st === 'rec') { VR.st = 'pause'; VR.pauses = (VR.pauses || 0) + 1; VR.node.port.postMessage(false); try { VR.rec && VR.rec.state === 'recording' && VR.rec.pause(); } catch (e) {} if (store.view.playing) store.run('play.toggle'); }   /* 追加 4：暫停＝不收音、播放頭停、讀稿停 */
    else if (VR.st === 'pause') { const t = VR.start + VR.n / VR.rate; if (Math.abs((store.view.t || 0) - t) > 0.02) store.setTime(t);   /* 繼續＝播放頭回到這段錄音的尾巴（暫停中被拖走也一樣），接著錄進同一段 → 時間軸不留空隙 */
      VR.st = 'rec'; VR.lt = 0; try { VR.rec && VR.rec.state === 'paused' && VR.rec.resume(); } catch (e) {} VR.node.port.postMessage(true); if (!store.view.playing) store.run('play.toggle'); }
    else return;
    voUI();
  }
  function voWav(chunks, n, rate, bits) {   /* PCM WAV（單聲道 16／24 位元） */
    const B = bits === 24 ? 3 : 2, wav = new Uint8Array(44 + n * B), dv = new DataView(wav.buffer), w = (o, t) => { for (let i = 0; i < t.length; i++) wav[o + i] = t.charCodeAt(i); };
    w(0, 'RIFF'); dv.setUint32(4, 36 + n * B, true); w(8, 'WAVEfmt '); dv.setUint32(16, 16, true); dv.setUint16(20, 1, true); dv.setUint16(22, 1, true); dv.setUint32(24, rate, true); dv.setUint32(28, rate * B, true); dv.setUint16(32, B, true); dv.setUint16(34, B * 8, true); w(36, 'data'); dv.setUint32(40, n * B, true);
    let o = 44; for (const c of chunks) for (let i = 0; i < c.length; i++) { const v = Math.max(-1, Math.min(1, c[i]));
      if (B === 2) { dv.setInt16(o, v < 0 ? v * 0x8000 : v * 0x7fff, true); o += 2; } else { let x = Math.round(v < 0 ? v * 0x800000 : v * 0x7fffff); if (x < 0) x += 0x1000000; wav[o] = x & 255; wav[o + 1] = (x >> 8) & 255; wav[o + 2] = (x >> 16) & 255; o += 3; } }
    return wav;
  }
  function voCamStop() {   /* G3：停 MediaRecorder → Blob（ondataavailable 會在 onstop 前把最後一段送進 camChunks） */
    const r = VR.rec; return new Promise(res => { const blob = () => new Blob(VR.camChunks, { type: (r && r.mimeType) || 'video/webm' }); if (!r || r.state === 'inactive') return res(blob());
      let fin = false; const end = () => { if (fin) return; fin = true; clearTimeout(tm); res(blob()); }; const tm = setTimeout(end, CAM_STOP_TMO);   /* djicam：onstop 一直不來（裝置沒送畫面）＝最多等 5 秒，用已收到的段 */
      r.onstop = end; try { r.stop(); } catch (e) { end(); } }); }
  async function voCamSave(blob) {   /* reaction：存檔（主程序轉 mp4、登記進素材庫）＋重讀素材＋找到那支（voCamFinish／voRxFinish 共用）；回 { m, dur, bn, tm } 或 null */
    const ab = new Uint8Array(await blob.arrayBuffer()); const tm = VR.camTm = { stop: Math.round(performance.now() - VR.camT0), mime: blob.type, mb: +(ab.length / 1048576).toFixed(1) };   /* cam2：停錄→可在時間軸使用的分段時間（測試讀 state().camTm） */
    const sv = await Promise.resolve(window.APP.call('cam_save', { project: store.data.proj, data: ab, mime: blob.type })).catch(e => ({ ok: false, error: String(e && e.message || e) }));
    if (!sv || !sv.ok) { toast(voF(VO_TX.camFail, { v: (sv && sv.error) || '' })); return null; }
    tm.save = Math.round(performance.now() - VR.camT0); tm.mode = sv.mode; tm.ff = sv.ms;
    await load(true, { stripsBg: true });   /* cam2 (a)：縮圖條丟背景，片段先上時間軸、縮圖條做好再補 */
    const nf = x => String(x || '').replace(/\\/g, '/').toLowerCase(), want = nf(sv.file), bn = want.split('/').pop();
    const m = (store.data.media || []).find(x => nf(x.abs) === want) || (store.data.media || []).find(x => nf(x.abs).split('/').pop() === bn);
    const dur = m ? Math.floor((+m.dur || 0) * 1000) / 1000 : 0;
    if (!m || dur < 0.2) { toast(voF(VO_TX.camFail, { v: (m && m.error) || bn })); return null; }
    return { m, dur, bn, tm };
  }
  async function voCamFinish(blob, start) {   /* G3：存檔（主程序轉 mp4、登記進素材庫）→ 重讀素材 → 放進時間軸（故事）播放頭位置，一個復原點 */
    const cs = await voCamSave(blob); if (!cs) return false; const { m, dur, bn, tm } = cs;
    let idx = 0; for (const o of store.layoutOf(store.story)) if (o.t + o.d / 2 < start) idx++;
    let id = ''; store.edit(VO_TX.camUndo, story => { let mx = 0; for (const c of story) { const k = /^s(\d+)$/.exec(c.id || ''); if (k) mx = Math.max(mx, +k[1]); } id = 's' + (mx + 1); while (story.some(c => c.id === id)) id = 's' + (++mx + 1);
      story.splice(Math.min(idx, story.length), 0, { id, media: m.id, in_s: 0, out_s: dur, speed: 1, mute: false, crop: { cx: 0.5, cy: 0.5, zoom: 1 }, caption: '', note: '', flags: '', score: null }); });
    store.select('story', id); VR.camLast = id; tm.total = Math.round(performance.now() - VR.camT0);
    toast(voF(VO_TX.camSaved, { name: m.name || bn, n: dur.toFixed(1), mod: MOD }));
    await new Promise(r => setTimeout(r, 350));   /* 監視器重載新故事後才設播放頭，不然會被重設回 0 */
    const o = store.layoutOf(store.story).find(x => x.c.id === id); if (o && store.setTime) store.setTime(o.t + o.d);   /* 錄完播放頭停在這段尾端（同旁白） */
    return true;
  }
  /* reaction：錄完＝影片放成 V2 疊加（畫中畫，靜音）＋聲音放旁白軌，兩個都從「開始錄的播放頭」（對齊到格）開始，一個復原點。
     聲音：第 0 個取樣＝開錄（t0），那時時間軸還沒走＝頭部扣掉 lag（開錄→時間軸真的開始走；voLoop 量）。
     影片：MediaRecorder 晚 camOff（camOn−t0）才有第一格＝影片第 0 秒對到時間軸 start＋(camOff−lag)；>0＝片段起點往後挪到下一格、in_s 補格內的差（精準對齊，不受格線影響），<0＝扣 in_s。
     預設畫中畫（待作者決定）：1:1 裁切、圓形（pipshape circle）、寬 30%、右下（離右 40、離底 320，1080×1920 基準，避開 IG 底部按鈕區）。 */
  const RX_PIP = { w: 0.3, mx: 40, mb: 320, shape: 'circle', aspect: '1:1' };
  const r4 = v => Math.round(v * 1e4) / 1e4;
  function rxTrack(a, b) { const O = window.ReelOverlay, T = store.ovTracks(), items = store.layers().items || [];
    for (const id of O.TRACK_IDS) { const t = T.find(x => x.id === id); if (t && t.locked) continue; if (!items.some(x => x.track === id && (+x.start_s || 0) < b - 1e-3 && (+x.start_s || 0) + (+x.dur || 0) > a + 1e-3)) return id; }
    return 'v2'; }
  function rxTf() { const c = CV(), bw = RX_PIP.w * 1080, bh = bw, px = c.w - RX_PIP.mx - bw, py = c.h - (c.land ? RX_PIP.mx : RX_PIP.mb) - bh; return Object.assign({ rot: 0, opacity: 1 }, window.ReelOverlay.tfFromBox('br', px, py, bw, bh, c.w, c.h)); }   /* 橫式沒有 IG 底部按鈕區，離底＝離右 */
  async function voRxFinish(blob, chunks, n, rate) {
    const f = (store.data && store.data.target && store.data.target.fps) || 30, start = Math.round(Math.round(VR.start * f) / f * 1000) / 1000;
    const lag = Math.max(0, Math.min(1.5, VR.lag || 0)), camOff = VR.camOn ? Math.max(0, Math.min(1, (VR.camOn - VR.t0) / 1000)) : 0, d = camOff - lag;
    const k = d > 0 ? Math.ceil(d * f - 1e-6) : 0, ost = Math.round((start + k / f) * 1e4) / 1e4, cin = Math.max(0, k / f - d);   /* ost＝疊加起點（在格上）、cin＝影片頭要扣的秒數 */
    const wav = voWav(chunks, n, rate, VR.bits);
    const sv = await Promise.resolve(window.APP.call('vo_save', { project: store.data.proj, data: wav })).catch(e => ({ ok: false, error: String(e && e.message || e) }));
    if (!sv || !sv.ok) { toast(LC.t('reel.shell.c.voStop.01', { v: ((sv && sv.error) || LC.t('reel.shell.s.saveNow.01')) + '' })); return false; }
    const cs = await voCamSave(blob); if (!cs) return false;
    let j; try { j = await pcall('reel_edit', { op: 'audio_probe', file: sv.file }); } catch (e) { j = { ok: false, error: String(e && e.message || e) }; }
    if (!j || !j.ok) { toast(LC.t('reel.shell.c.addVoice.01', { errOf: errOf(j) + '' })); return false; }
    const vdur = r4(Math.max(0.1, cs.dur - cin)), adur = Math.max(0.1, (+j.dur || 0) - lag);
    let oid = null, vp = null;
    store.batch(VO_TX.rxUndo, () => {
      vp = store.addVoice(sv.file, start, { probe: j, quiet: true, in_s: r4(lag), track: voPick(start, start + adur) });   /* 有 probe＝同步加進去（在這個復原點裡） */
      oid = store.addOverlay(cs.m.id, ost, rxTrack(ost, ost + vdur));
      if (oid) store.editLayers(VO_TX.rxUndo, d => { const x = d.items.find(q => q.id === oid); if (!x) return; x.in_s = r4(cin); x.dur = vdur; x.mute = true; x.crop = { cx: 0.5, cy: 0.5, zoom: 1, aspect: RX_PIP.aspect }; x.shape = { k: RX_PIP.shape }; x.tf = rxTf(); x.name = cs.m.name || x.name; });
    });
    const vr = vp ? await vp : null; if (!oid) { toast(voF(VO_TX.camFail, { v: cs.bn })); return false; }
    VR.rxLast = { ov: oid, voice: vr && vr.voice ? vr.voice.id : null, start, ost, lag: r4(lag), camOff: r4(camOff), cin: r4(cin), vin: r4(lag), fps: f }; VR.camTm = cs.tm; cs.tm.total = Math.round(performance.now() - VR.camT0);
    store.select('ov', oid); toast(voF(VO_TX.rxSaved, { n: vdur.toFixed(1), mod: MOD }));
    await new Promise(r => setTimeout(r, 350)); if (store.setTime) store.setTime(Math.round(Math.round((ost + vdur) * f) / f * 1000) / 1000);   /* 錄完播放頭停在這段尾端（同旁白） */
    return true;
  }
  async function voStop() {   /* djicam：存檔任何一步丟例外都回閒置（以前卡在「存檔中」，錄音鈕永遠反灰） */
    if (VR.st === 'rec' || VR.st === 'pause') { try { return await voStop1(); } catch (e) { toast(voF(VO_TX.camFail, { v: String(e && e.message || e) })); } finally { if (MON().recDb) MON().recDb(0); if (VR.st === 'save') { voClose(); store.voRec = null; emit('time', store.view.t); VR.st = 'idle'; voUI(); } } return; }
    return voStop1();
  }
  async function voStop1() {
    if (VR.st === 'count') { clearTimeout(VR.cdT); $('voCd').hidden = true; VR.st = 'idle'; voClose(); cancelAnimationFrame(VR.raf); if (MON().recMode) MON().recMode(false); voUI(); return; }
    if (VR.st !== 'rec' && VR.st !== 'pause') return;
    VR.node.port.postMessage(false); VR.st = 'save'; if (store.view.playing) store.run('play.toggle'); if (MON().recMute) MON().recMute(false); if (MON().recDb) MON().recDb(0); if (MON().recMode) MON().recMode(false); cancelAnimationFrame(VR.raf); voUI();
    VR.camT0 = performance.now(); const camBlob = VR.rec ? await voCamStop() : null;   /* G3：先收影像檔（recorder 停了才拿得到最後一段） */
    await new Promise(r => setTimeout(r, 60)); const n = VR.n, rate = VR.rate, chunks = VR.chunks; VR.chunks = []; voClose();
    const done = () => { store.voRec = null; emit('time', store.view.t); VR.st = 'idle'; voUI(); };
    if (n < rate * 0.2) { done(); toast(LC.t('reel.shell.s.voStop.01')); return; }
    if (camBlob && VR.useRx) { await voRxFinish(camBlob, chunks, n, rate); done(); return; }   /* reaction：影片＝V2 畫中畫、聲音＝旁白軌 */
    if (camBlob) { await voCamFinish(camBlob, VR.start); done(); return; }
    const wav = voWav(chunks, n, rate, VR.bits);
    const sv = await Promise.resolve(window.APP.call('vo_save', { project: store.data.proj, data: wav })).catch(e => ({ ok: false, error: String(e && e.message || e) }));
    if (!sv || !sv.ok) { done(); toast(LC.t('reel.shell.c.voStop.01', { v: ((sv && sv.error) || LC.t('reel.shell.s.saveNow.01')) + '' })); return; }
    const tk = store.voRec ? voPick(VR.start, VR.start + n / rate) : 0; const r = await store.addVoice(sv.file, VR.start, { label: LC.t('reel.shell.s.voStop.02'), track: tk });   /* 存的那一刻再挑一次軌（錄的時候旁邊可能被改過） */
    if (r && r.ok) VR.last = { id: r.voice.id, start: VR.start, track: tk }; done();
    if (r && r.ok) { const f = (store.data && store.data.target && store.data.target.fps) || 30, end = Math.round(Math.round((VR.start + (+r.voice.dur || n / rate)) * f) / f * 1000) / 1000;   /* 對齊到格（監視器停在那一格；差 ≤ 半格） */ VR.endT = end; if (store.setTime) store.setTime(end); }   /* fx86（作者：停在錄音結束的前一格很怪）：照 Logic／Premiere／FCP，錄完播放頭停在錄音結束點（旁白片段尾端），可以直接接著錄下一段 */
  }
  function voDelTarget() {   /* 倒數選單右下角垃圾桶的對象：只有剛錄的那段（還在）；選到的旁白用清單列上的垃圾桶刪 */
    if (VR.last && voiceArr().some(v => v.id === VR.last.id)) return { id: VR.last.id, recent: true };
    return null; }
  function voDel() {   /* 刪掉剛錄的那段（可復原） */
    const T = voDelTarget(); if (VR.st !== 'idle' || !T) return; store.editVoice(LC.t('reel.shell.s.voDel.01'), list => list.filter(v => v.id !== T.id)); VR.last = null; toast(voF(VO_TX.delLastDone, { mod: MOD })); voUI();
  }
  function voRowDel(id) {   /* 清單列的垃圾桶：刪那一段（可復原；不刪 wav 檔，跟以前一樣） */
    if (VR.st !== 'idle' || !voiceArr().some(v => v.id === id)) return; store.editVoice(LC.t('reel.shell.s.voDel.01'), list => list.filter(v => v.id !== id)); if (VR.last && VR.last.id === id) VR.last = null; toast(voF(VO_TX.delDone, { mod: MOD })); voUI();
  }
  function voScrDel() {   /* 頂列鈕：只清自己打的講稿（來源改回片段字幕），不動錄音 */
    if (VR.st !== 'idle' || VR.edit || !String(store.settings().vo_script || '').trim()) return;
    store.editSettings(VO_TX.scrDelUndo, { vo_script: '' }); toast(voF(VO_TX.scrDelDone, { mod: MOD })); voPromptDraw(true); voUI();
  }
  /* 設定彈出框：輸入增益／監聽影片／錄音格式（原本散在面板上的次要選項收進來）；Esc、點外面＝關 */
  function voPop(open) {
    const p = $('voPop'), b = $('voSet'); if (!p) return; open = open === undefined ? p.hidden : !!open; if (p.hidden === !open) return;
    p.hidden = !open; b.setAttribute('aria-expanded', String(open)); if (!open) voLearnEnd(false); else { VR.lastSig = ''; if ($('voCtlLast')) $('voCtlLast').hidden = true; }
    if (open) { $('voGain').value = VR.gain; voGainTx(); $('voMon').checked = !VR.duck; $('voBits').value = String(VR.bits); voPopSync(); folNote(); if (VR.popKbd) setTimeout(() => $('voGain').focus(), 0); }
  }
  function voPopSync() {   /* 設定框：錄音中只能調讀稿大小／捲動速度（增益、監聽、格式要下一段才生效，反灰） */
    if (!$('voPop')) return; voCtlUI(); const busy = VR.st !== 'idle', auto = voScript().auto;
    for (const id of ['voGain', 'voMon', 'voBits', 'voFol', 'voFolM', 'voCamSel', 'voCamRes']) $(id).disabled = busy;
    { const on = !!(VR.rx && VR.cam); $('voRxGh').hidden = !on; $('voRxMonW').hidden = !on; $('voRxMon').value = VR.rxMon; $('voRxMon').disabled = busy; }   /* reaction：只在 Reaction 開著時出現 */
    $('voCamRes').value = String(VR.camRes); $('voCamMir').checked = !!VR.camMir; for (const id of ['voCamSel', 'voCamRes', 'voCamMir']) $(id).closest('.vo-pr').hidden = !VR.cam; $('voCamGh').hidden = !VR.cam;   /* 攝影機相關設定只在開攝影機時出現 */
    $('voFolM').value = VR.folM; $('voFol').checked = !!VR.fol && VR.folLang !== 'ja'; if (VR.folLang === 'ja') $('voFol').disabled = true; $('voAutoBig').checked = !!VR.autoBig;
    for (const x of $('voRows').querySelectorAll('[data-size]')) { const z = VO_SIZES[x.dataset.size]; x.setAttribute('aria-checked', String(!VR.fsMan && z.rows === VR.rows && Math.abs(z.lh - VR.lh) < 0.005)); }   /* 預設只在「沒細調字級、排數與行距剛好等於這一段」時亮 */
    $('voFs').value = VR.fs || VR.fsMan || 19; $('voFsV').textContent = voF(VO_TX.fsVal, { n: VR.fsMan || VR.fs || 19 }); $('voLh').value = VR.lh; $('voLhV').textContent = VR.lh.toFixed(2).replace(/0$/, '');
    const sp = $('voSpd'); sp.value = VR.spd; sp.disabled = false; $('voSpdW').title = VO_TX.spdTip; $('voSpdW').classList.remove('off'); $('voSpdV').textContent = voF(VO_TX.spdVal, { n: VR.spd.toFixed(1) });
  }
  function voGainTx() { $('voGainV').textContent = voF(VO_TX.gainVal, { n: (VR.gain > 0 ? '+' : VR.gain < 0 ? '−' : '') + Math.abs(VR.gain) }); }
  const VO_HMIN = 300;
  const VO_HLO = 240;   /* fx3 #29：面板很矮（直式版面右上）時錄音卡最矮可以縮到這裡，好讓「已加入」列表露出來 */
  function voListRes() {   /* 「已加入」小標＋第一列（或「還沒有旁白」）要留的高度 */
    const body = $('rDrVoice'), sub = body.querySelector('.dr-sub'), L = $('voList'), it = L && (L.querySelector('.dr-item') || L.firstElementChild), gap = parseFloat(getComputedStyle(body).rowGap) || 10;
    return (sub ? sub.offsetHeight : 18) + (it ? it.offsetHeight : 52) + gap * 2 + 2; }
  function voSetH(h, save) {   /* fx3 #29：錄音卡最高＝面板高扣掉「已加入」至少一列（作者：刪除鈕／列表被擠掉看不到） */
    const card = $('voCard'), body = $('rDrVoice'); if (!card) return; const avail = (body.clientHeight || 900) - (parseFloat(getComputedStyle(body).paddingTop) || 0) - voListRes();
    const lo = Math.max(VO_HLO, Math.min(VO_HMIN, avail)), max = Math.max(lo, avail); card.style.minHeight = lo + 'px';
    if ((voLive() || voBigOn()) && !save) { const full = Math.round(Math.max(lo, (body.clientHeight || 900) - (parseFloat(getComputedStyle(body).paddingTop) || 0) - (parseFloat(getComputedStyle(body).paddingBottom) || 0))); card.style.height = full + 'px'; voFit(); return; }   /* voui：錄音／倒數／暫停＝錄音卡撐滿整個面板（清單先藏起來），結束回使用者設的高度；字級不變＝多顯示幾行 */
    h = Math.round(Math.max(lo, Math.min(max, +h || 0))); card.style.height = h + 'px'; { const g = $('voGrip'); g.setAttribute('aria-valuemin', String(lo)); g.setAttribute('aria-valuemax', String(max)); g.setAttribute('aria-valuenow', String(h)); } if (save) lsSet('vo.h', String(h)); voFit();
  }
  function voBuild() {
    const el = $('rDrVoice'); if (VR.built && el.querySelector('#voPrompt')) return; VR.built = true;
    const sel = (id, lab, tip, ico, nameId, opts) => '<label class="vo-dv" id="' + id + 'W" title="' + escH(tip) + '"><span class="vo-dvi" id="' + id + 'Ico">' + drIco(ico) + '</span><span class="vo-dvn"><b id="' + nameId + '"></b>' + drIco('chev') + '</span><select id="' + id + '" aria-label="' + lab + '">' + (opts || '') + '</select></label>';
    el.innerHTML = '<section class="vo-card" id="voCard" aria-label="' + VO_TX.title + '">' +
      '<header class="vo-top"><span class="vo-ttl">' + drIco('mic') + '<b>' + VO_TX.title + '</b></span><span class="sp"></span>' +
        '<button type="button" class="vo-cb" id="voBigB" aria-pressed="false" aria-label="' + escH(VO_TX.bigOn) + '" title="' + escH(voF(VO_TX.bigOnTip, { key: '' })) + '">' + drIco('expand') + '</button>' +
        '<button type="button" class="vo-cb" id="voCam" aria-pressed="' + VR.cam + '" aria-label="' + VO_TX.cam + '" title="' + escH(VO_TX.camTip) + '">' + drIco('cam') + '</button>' +
        '<button type="button" class="vo-cb" id="voRx" aria-pressed="false" aria-label="' + escH(VO_TX.rx) + '" title="' + escH(VO_TX.rxTip) + '">' + drIco('pip') + '</button>' +
        '<button type="button" class="vo-cb" id="voScrDel" disabled aria-label="' + VO_TX.scrDel + '" title="' + escH(VO_TX.scrDelNone) + '">' + drIco('docx') + '</button>' +
        '<button type="button" class="vo-cb warn" id="voPerm" hidden aria-label="' + VO_TX.perm + '" title="' + VO_TX.perm + '">' + drIco('mic') + '</button>' +
        '<button type="button" class="vo-cb" id="voSet" aria-haspopup="dialog" aria-expanded="false" aria-controls="voPop" aria-label="' + VO_TX.set + '" title="' + VO_TX.set + '">' + drIco('sliders') + '</button>' +
        '<button type="button" class="vo-cb" id="voClose" aria-label="' + VO_TX.close + '" title="' + VO_TX.closeTip + '">' + drIco('x') + '</button></header>' +
      '<div class="vo-pop" id="voPop" role="dialog" aria-label="' + VO_TX.set + '" hidden>' +
        '<div class="vo-gh">' + VO_TX.grpRec + '</div>' +
        '<label class="vo-pr" title="' + escH(VO_TX.gainTip) + '"><span class="vo-pl">' + VO_TX.gain + '</span><span class="vo-ctl"><input type="range" id="voGain" min="-12" max="12" step="1" aria-label="' + VO_TX.gain + '"><b id="voGainV"></b></span></label>' +
        '<label class="vo-pr sw" title="' + escH(VO_TX.monTip) + '"><span class="vo-pl">' + VO_TX.mon + '</span><span class="vo-ctl"><input type="checkbox" role="switch" id="voMon"></span></label>' +
        '<label class="vo-pr" title="' + escH(VO_TX.fmtTip) + '"><span class="vo-pl">' + VO_TX.fmt + '</span><span class="vo-ctl"><select id="voBits" aria-label="' + VO_TX.fmt + '"><option value="16">' + VO_TX.fmt16 + '</option><option value="24">' + VO_TX.fmt24 + '</option></select></span></label>' +
        '<label class="vo-pr sw" title="' + escH(VO_TX.autoBigTip) + '"><span class="vo-pl">' + VO_TX.autoBig + '</span><span class="vo-ctl"><input type="checkbox" role="switch" id="voAutoBig"></span></label>' +
        '<div class="vo-gh" id="voCamGh">' + VO_TX.grpCam + '</div>' +
        '<label class="vo-pr" title="' + escH(VO_TX.camDevTip) + '"><span class="vo-pl">' + VO_TX.camDev + '</span><span class="vo-ctl"><select id="voCamSel" aria-label="' + VO_TX.camDev + '"></select></span></label>' +
        '<label class="vo-pr" title="' + escH(VO_TX.camResTip) + '"><span class="vo-pl">' + VO_TX.camRes + '</span><span class="vo-ctl"><select id="voCamRes" aria-label="' + VO_TX.camRes + '"><option value="1080">1080p</option><option value="720">720p</option></select></span></label>' +
        '<label class="vo-pr sw" title="' + escH(VO_TX.camMirrorTip) + '"><span class="vo-pl">' + VO_TX.camMirror + '</span><span class="vo-ctl"><input type="checkbox" role="switch" id="voCamMir"></span></label>' +
        '<div class="vo-gh" id="voRxGh">' + escH(VO_TX.grpRx) + ' <span class="vo-q" tabindex="0" role="img" aria-label="' + escH(VO_TX.rxHelp) + '" title="' + escH(VO_TX.rxHelp) + '">' + drIco('help') + '</span></div>' +
        '<label class="vo-pr" id="voRxMonW" title="' + escH(VO_TX.rxMonTip) + '"><span class="vo-pl">' + VO_TX.rxMon + '</span><span class="vo-ctl"><select id="voRxMon" aria-label="' + escH(VO_TX.rxMon) + '"><option value="on">' + VO_TX.rxMonOn + '</option><option value="low">' + VO_TX.rxMonLow + '</option><option value="off">' + VO_TX.rxMonOff + '</option></select></span></label>' +
        '<div class="vo-gh">' + VO_TX.grpScr + '</div>' +
        '<div class="vo-pr" title="' + escH(VO_TX.rowsTip) + '"><span class="vo-pl" id="voRowsL">' + VO_TX.rows + '</span><span class="vo-ctl"><span class="vo-seg" id="voRows" role="radiogroup" aria-labelledby="voRowsL">' + Object.keys(VO_SIZES).map(k => '<button type="button" role="radio" data-size="' + k + '" aria-checked="false">' + VO_TX['size_' + k] + '</button>').join('') + '</span></span></div>' +
        '<label class="vo-pr" title="' + escH(VO_TX.fsTip) + '"><span class="vo-pl">' + VO_TX.fs + '</span><span class="vo-ctl"><input type="range" id="voFs" min="' + VO_FS[0] + '" max="' + VO_FS[1] + '" step="1" aria-label="' + VO_TX.fs + '"><b id="voFsV"></b></span></label>' +
        '<label class="vo-pr" title="' + escH(VO_TX.lhTip) + '"><span class="vo-pl">' + VO_TX.lh + '</span><span class="vo-ctl"><input type="range" id="voLh" min="' + VO_LH[0] + '" max="' + VO_LH[1] + '" step="0.05" aria-label="' + VO_TX.lh + '"><b id="voLhV"></b></span></label>' +
        '<label class="vo-pr" id="voSpdW" title="' + escH(VO_TX.spdTip) + '"><span class="vo-pl">' + VO_TX.spd + '</span><span class="vo-ctl"><input type="range" id="voSpd" min="0.5" max="2" step="0.1" aria-label="' + VO_TX.spd + '"><b id="voSpdV"></b></span></label>' +
        '<label class="vo-pr sw" id="voFolW" title="' + escH(VO_TX.folTip) + '"><span class="vo-pl">' + VO_TX.fol + '</span><span class="vo-ctl"><input type="checkbox" role="switch" id="voFol"></span></label><label class="vo-pr" id="voFolMW" title="' + escH(VO_TX.folMTip) + '"><span class="vo-pl">' + escH(VO_TX.folM) + '</span><span class="vo-ctl"><select id="voFolM" aria-label="' + escH(VO_TX.folM) + '"><option value="std">' + escH(VO_TX.folStd) + '</option><option value="hi">' + escH(VO_TX.folHi) + '</option></select></span></label><div class="vo-folnote" id="voFolNote" hidden><span id="voFolTx" role="status"></span><button type="button" class="vo-cb" id="voFolDl" hidden></button></div>' +
        '<div class="vo-gh vo-ctlgh" title="' + escH(VO_TX.ctlTip) + '">' + VO_TX.grpCtl + '</div>' +
        '<div class="vo-ctlbar"><span id="voCtlTx" role="status"></span>' + [['voCtlLearn', 'remote', 'ctlLearn'], ['voCtlSkip', 'skipfwd', 'ctlSkip'], ['voCtlX', 'x', 'ctlCancel'], ['voCtlReset', 'revert', 'ctlReset']].map(([id, ic, k]) => '<button type="button" class="vo-cb" id="' + id + '" aria-label="' + escH(VO_TX[k]) + '" title="' + escH(VO_TX[k + 'Tip']) + '">' + drIco(ic) + '</button>').join('') + '</div>' +
        '<div class="vo-ctlmap" id="voCtlMap"></div><div class="vo-ctllast" id="voCtlLast" hidden></div></div>' +
      '<div class="vo-scr" id="voScr"><video class="vo-camv" id="voCamV" muted playsinline hidden></video><span class="vo-src" id="voSrc"></span>' +
        '<button type="button" class="vo-cb vo-edb" id="voEdB" aria-label="' + escH(VO_TX.editScr) + '" title="' + escH(VO_TX.editScr) + '">' + drIco('edit') + '</button>' +
        '<div class="vo-bigmt" id="voBig" role="meter" aria-label="' + escH(VO_TX.lvl) + '" aria-valuemin="-60" aria-valuemax="0"><div class="vo-bigbar"><i id="voBigI"></i></div><b id="voBigV">−∞</b></div>' +
        '<div class="vo-prompt" id="voPrompt" tabindex="0" role="button" aria-live="off"></div>' +
        '<textarea class="vo-ta" id="voTa" hidden aria-label="' + VO_TX.ph + '" placeholder="' + escH(VO_TX.ph) + '" title="' + escH(VO_TX.phHint) + '"></textarea><div class="vo-cd" id="voCd" hidden aria-live="assertive"></div></div>' +
      '<div class="vo-deck">' + sel('voMic', VO_TX.mic, VO_TX.micTip, 'mic', 'voMicName') +
        '<button type="button" class="vo-big" id="voRec" data-tut="vo.rec" aria-pressed="false" aria-label="' + VO_TX.recAria + '"><i aria-hidden="true"></i></button>' +
        '<button type="button" class="vo-dv vo-pzb" id="voPz" hidden aria-pressed="false" aria-label="' + VO_TX.pause + '"><span class="vo-dvi">' + drIco('pause') + '</span><span class="vo-dvn"><b>' + VO_TX.pause + '</b></span></button>' +
        '<span class="vo-cdw">' + sel('voCount', VO_TX.count, VO_TX.countTip, 'timer', 'voCdName', VO_CDS.map(n => '<option value="' + n + '">' + (n ? voF(VO_TX.countN, { n }) : VO_TX.countOff) + '</option>').join('')) +
          '</span></div>' +
      '<div class="vo-statrow"><div class="vo-stat" id="voStat" role="status"></div>' + '<button type="button" class="vo-cb vo-cdx" id="voDelLast" disabled aria-label="' + VO_TX.recDel + '" title="' + escH(voF(VO_TX.recDelTip, { mod: MOD })) + '">' + drIco('trash') + '</button></div><div class="vo-mt" id="voMt"></div>' +   /* 作者 2026-11-22：垃圾桶移到狀態列同一高度、貼齊面板右邊 */
      '<div class="vo-grip" id="voGrip" role="separator" aria-orientation="horizontal" tabindex="0" aria-valuemin="' + VO_HMIN + '" aria-label="' + VO_TX.grip + '" title="' + escH(VO_TX.gripTip) + '"><i></i></div></section>' +
      '<div class="dr-sub" title="' + escH(VO_TX.listHdTip) + '">' + VO_TX.listHd + '</div><div id="voList"></div>';
    VR.meter = window.TLSHARED.levelMeter(); VR.meter.el.classList.add('h'); $('voMt').append(VR.meter.el);
    $('voCount').onchange = e => { VR.cd = +e.target.value || 0; lsSet('vo.count', String(VR.cd)); voUI(); };
    $('voMic').onchange = e => { VR.dev = e.target.value; lsSet('vo.mic', VR.dev); voDevName(); PV.failKey = ''; pvSync(); };
    $('voRec').onclick = () => { if (VR.st === 'idle') voStart(); else voStop(); }; $('voScrDel').onclick = voScrDel; $('voDelLast').onclick = voDel;
    $('voPerm').onclick = () => window.APP.call(VR.permCam ? 'cam_settings' : 'mic_settings', {});
    $('voCam').onclick = () => { if (VR.st !== 'idle') return; VR.cam = !VR.cam; lsSet('vo.cam', VR.cam ? '1' : '0'); if (!VR.cam && VR.rx) { VR.rx = false; lsSet('vo.rx', '0'); } VR.err = ''; VR.perm = false; PV.failKey = ''; voUI(); if (VR.cam) voCams(); };   /* reaction：關攝影機＝Reaction 一起關 */
    $('voRx').onclick = () => { if (VR.st !== 'idle') return; VR.rx = !(VR.rx && VR.cam); lsSet('vo.rx', VR.rx ? '1' : '0'); if (VR.rx && !VR.cam) { VR.cam = true; lsSet('vo.cam', '1'); voCams(); } VR.err = ''; VR.perm = false; PV.failKey = ''; voUI(); };   /* reaction：開 Reaction＝自動開攝影機 */
    $('voRxMon').onchange = e => { VR.rxMon = ['on', 'low', 'off'].includes(e.target.value) ? e.target.value : 'on'; lsSet('vo.rxmon', VR.rxMon); };
    $('voEdB').onclick = e => { e.stopPropagation(); if (VR.st === 'idle') voEditOn(); };   /* reaction：沒稿時要寫稿從這裡進（整塊預覽／電平點了不會進打字） */
    $('voCamSel').onchange = e => { VR.camDev = e.target.value; lsSet('vo.camdev', VR.camDev); VR.err = ''; PV.failKey = ''; if (pvWant() === 'cam') pvSync(); else voCamProbe(); };   /* reaction：沒稿預覽中＝預覽本身就是試開 */   /* djicam：選了就先試開，能不能用當下就知道 */
    $('voCamRes').onchange = e => { VR.camRes = e.target.value === '720' ? 720 : 1080; lsSet('vo.camres', String(VR.camRes)); pvSync(); };
    $('voCamMir').onchange = e => { VR.camMir = !!e.target.checked; lsSet('vo.cammir', VR.camMir ? '1' : '0'); const v = $('voCamV'); if (v) v.classList.toggle('mir', VR.camMir); };
    $('voClose').onclick = () => setDrawer(null, true);
    $('voSet').onclick = e => { e.stopPropagation(); VR.popKbd = e.detail === 0; voPop(); };   /* 鍵盤打開才把焦點移進去（滑鼠打開不出現焦點框） */
    $('voGain').oninput = e => { VR.gain = Math.max(-12, Math.min(12, Math.round(+e.target.value || 0))); lsSet('vo.gain', String(VR.gain)); voGainTx(); };
    $('voMon').onchange = e => { VR.duck = !e.target.checked; lsSet('vo.duck', VR.duck ? '1' : '0'); };
    $('voPz').onclick = voPause;
    for (const x of $('voRows').querySelectorAll('[data-size]')) x.onclick = () => { const z = VO_SIZES[x.dataset.size]; VR.rows = z.rows; VR.lh = z.lh; VR.fsMan = 0; lsSet('vo.rows', String(VR.rows)); lsSet('vo.lh', String(VR.lh)); lsSet('vo.fs', '0'); voFit(); voPopSync(); voPromptDraw(true); };   /* 一鍵：排數＋行距，並放掉細調字級 */
    $('voFs').oninput = e => { VR.fsMan = Math.max(VO_FS[0], Math.min(VO_FS[1], Math.round(+e.target.value) || 19)); lsSet('vo.fs', String(VR.fsMan)); voFit(); voPopSync(); voPromptDraw(true); };
    $('voLh').oninput = e => { VR.lh = Math.max(VO_LH[0], Math.min(VO_LH[1], Math.round(+e.target.value * 20) / 20 || 1.65)); lsSet('vo.lh', String(VR.lh)); voFit(); voPopSync(); voPromptDraw(true); };
    $('voFol').onchange = e => { VR.fol = !!e.target.checked; lsSet('vo.fol', VR.fol ? '1' : '0'); if (VR.fol) folNote(); };
    $('voFolM').onchange = e => { VR.folM = e.target.value === 'hi' ? 'hi' : 'std'; lsSet('vo.folm', VR.folM); folNote(); };
    $('voFolDl').onclick = e => { e.stopPropagation(); $('voFolDl').hidden = true; $('voFolTx').textContent = VO_TX.folDling; Promise.resolve(window.APP.call('vo_follow', { op: 'download' })).then(folNote).catch(folNote); };
    window.APP.on('vo_follow:hyp', text => { const f = VR.fe; if (f && f.eng === 'on' && VR.st === 'rec') { f.got = true; const n0 = f.F.evs.length, ok = f.F.hyp(text, folNow()), ev = f.F.evs[f.F.evs.length - 1]; { const tx = String(text), p0 = f.lastTx || ''; f.lastTx = tx; folDbg(Object.assign(tx.startsWith(p0) ? { k: 'hyp', add: tx.slice(p0.length) } : { k: 'hyp', full: tx }, { pos: f.F.pos, un: f.F.un, ok: ok ? 1 : 0, ev: f.F.evs.length > n0 && ev ? ev.kind + (ev.via ? ':' + ev.via : '') + ' ' + ev.from + '>' + ev.to : '', cand: f.F.cand ? f.F.cand.end + 'x' + f.F.cand.n : '' })); } } });
    window.APP.on('vo_follow:dead', () => { if (VR.fe && VR.st !== 'idle') folFallback('fail'); });
    $('voSpd').oninput = e => { VR.spd = Math.max(0.5, Math.min(2, Math.round(+e.target.value * 10) / 10 || 1)); lsSet('vo.spd', String(VR.spd)); if (VR.fe && VR.fe.eng === 'on') VR.fe.F.rate = VR.fe.base * VR.spd;   /* vf2：跟著我講中拖速度＝蓋掉量到的語速，之後再自己調 */ voPopSync(); };
    if (window.ResizeObserver) new ResizeObserver(() => voFit()).observe($('voScr'));
    $('voBigB').onclick = () => voBigSet(!VR.big, true);
    $('voAutoBig').onchange = e => { VR.autoBig = !!e.target.checked; lsSet('vo.autobig', VR.autoBig ? '1' : '0'); };
    $('voBits').onchange = e => { VR.bits = e.target.value === '24' ? 24 : 16; lsSet('vo.bits', String(VR.bits)); };
    $('voPop').addEventListener('keydown', e => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); voPop(false); $('voSet').focus(); } });
    document.addEventListener('pointerdown', e => { const p = $('voPop'); if (p && !p.hidden && !p.contains(e.target) && !$('voSet').contains(e.target)) voPop(false); }, true);
    { const box = $('voPrompt');   /* vf2 第三輪：跟著我講時可以自己捲（滾輪、拖捲軸）、點某一行、按上下鍵來改現在要念的位置 */
      box.addEventListener('wheel', () => { if (folOn()) VR.man = performance.now() + 700; }, { passive: true });
      box.addEventListener('pointerdown', e => { if (folOn() && e.offsetX >= box.clientWidth) { VR.manDrag = true; VR.man = performance.now() + 700; } });   /* 按在捲軸上 */
      addEventListener('pointerup', () => { if (VR.manDrag) { VR.manDrag = false; VR.man = performance.now() + 300; } }, true);
      box.addEventListener('click', e => { if (!folOn()) return; const p = e.target.closest('p[data-i]'); if (!p) return; const T = voGeom(box).tops, i = +p.dataset.i, lh = parseFloat(getComputedStyle(box).lineHeight) || 30;
        const yc = e.clientY - box.getBoundingClientRect().top + box.scrollTop + (VR.sub || 0), row = Math.max(0, Math.floor((yc - T[i]) / lh)); VR.man = 0; folSeek(Math.min(T[i + 1] - 1, T[i] + row * lh), true); });   /* 點哪一行（折行後的那一排）就從那一排開始 */ }
    $('voCtlLearn').onclick = voLearnStart; $('voCtlSkip').onclick = voLearnSkip; $('voCtlX').onclick = () => voLearnEnd(false); $('voCtlReset').onclick = voCtlReset;
    addEventListener('keydown', voCtlKey, true); addEventListener('keyup', voCtlKeyUp, true); setInterval(voPadPoll, 40);   /* vopad：window 捕獲階段＝比整頁快捷鍵、焦點按鈕都先拿到 */
    $('voPrompt').addEventListener('click', e => { if (VR.st !== 'idle' || VR.noScr) return; const p = e.target.closest('p[data-i]'), S = voScript(), i = p ? +p.dataset.i : null; const it = i != null && S.items[i]; if (it && it.a != null) store.setTime(it.a + 0.001); voEditOn(i); });   /* 點一句＝（片段字幕稿）播放頭跳到那句＋進編輯 */
    $('voPrompt').addEventListener('keydown', e => { if ((e.key === 'Enter' || e.key === ' ') && VR.st === 'idle') { e.preventDefault(); e.stopPropagation(); voEditOn(); } });
    $('voTa').addEventListener('blur', voEditOff);
    { const g = $('voGrip'); let y0 = 0, h0 = 0;
      g.addEventListener('pointerdown', e => { if (e.button !== 0) return; e.preventDefault(); g.setPointerCapture(e.pointerId); y0 = e.clientY; h0 = $('voCard').offsetHeight; g.classList.add('drag'); });
      g.addEventListener('pointermove', e => { if (g.classList.contains('drag')) voSetH(h0 + e.clientY - y0); });
      const end = e => { if (!g.classList.contains('drag')) return; g.classList.remove('drag'); try { g.releasePointerCapture(e.pointerId); } catch (x) {} voSetH($('voCard').offsetHeight, true); };
      g.addEventListener('pointerup', end); g.addEventListener('pointercancel', end);
      g.addEventListener('keydown', e => { const d = e.key === 'ArrowUp' ? -16 : e.key === 'ArrowDown' ? 16 : 0; if (!d) return; e.preventDefault(); e.stopPropagation(); voSetH($('voCard').offsetHeight + d, true); }); }
    voSetH(+lsGet('vo.h') || 440); addEventListener('resize', () => { if (drawer === 'voice') voSetH(+lsGet('vo.h') || 440); });
    if (window.ResizeObserver) new ResizeObserver(() => { if (drawer === 'voice' && $('rDrVoice').clientHeight) voSetH(+lsGet('vo.h') || 440); }).observe($('rDrVoice'));   /* fx3 #29：直式版面拖分隔線改高度（視窗沒變）也重算；用使用者設的高度，不會越縮越矮 */
    voMics(); if (navigator.mediaDevices && navigator.mediaDevices.addEventListener) navigator.mediaDevices.addEventListener('devicechange', voMics);
    on('time', () => { if (drawer === 'voice' && VR.st === 'idle') { voPromptDraw(); voUI(); } }); on('settings', () => { if (drawer === 'voice') { voPromptDraw(); voUI(); } });
  }
  window.ReelVO = { pv: () => { PV.failKey = ''; pvSync(); }, pvState: () => ({ kind: PV.kind, live: !!(PV.stream && PV.stream.getTracks().some(t => t.readyState === 'live')), busy: PV.busy, noScr: !!VR.noScr, big: !!($('voBig') && $('voBig').offsetParent), camShown: !!($('voCamV') && !$('voCamV').hidden) }), prefs: () => ({ rows: voRows0(), lh: voLh0(), fsMan: voFs0() }), del: voDel, scrDel: voScrDel, rowDel: voRowDel, testLast: id => { VR.last = id ? { id } : null; voUI(); }, state: () => ({ camTm: VR.camTm, track: store.voRec ? voTk(store.voRec) : null, moved: VR.moved || 0, st: VR.st, n: VR.n, rate: VR.rate, start: VR.start, upd: VR.upd, last: VR.last, err: VR.err, perm: VR.perm, mics: VR.mics, cur: VR.cur, count: VR.cd > 0, cd: VR.cd, rows: VR.rows, lh: VR.lh, fsMan: VR.fsMan, fs: VR.fs, spd: VR.spd, rd: VR.rd, lvl: VR.lvl, fol: VR.fe ? { eng: VR.fe.eng, st: VR.fe.state || '', at: VR.fe.F.pos, got: VR.fe.got, y: VR.fe.y, rate: VR.fe.rate, spd: VR.fe.spd || 0, evs: VR.fe.F.evs.length, seeks: VR.fe.F.evs.filter(e => e.kind === 'seek').length, i: VR.fe.F._inv(VR.fe.F.y).i } : null, cam: VR.cam, useCam: VR.useCam, camLast: VR.camLast || null, rx: VR.rx, useRx: !!VR.useRx, rxMon: VR.rxMon, rxLast: VR.rxLast || null, lagNow: VR.lag, lagS: VR.lagS || null, cams: VR.cams, pauses: VR.pauses || 0, scroll: ($('voPrompt') || {}).scrollTop, gain: VR.gain, bits: VR.bits, duck: VR.duck, edit: VR.edit, rec: store.voRec ? { out: store.voRec.out_s, peaks: store.voRec.peaks.length } : null }), start: voStart, pause: voPause, stop: voStop, ctl: () => ({ hold: VR.hold, jump: VR.jump, seen: VR.ctlSeen, learned: JSON.parse(JSON.stringify(voCtlLoad())), learn: VR.learn ? { step: VR.learn.step, got: VR.learn.got, note: VR.learn.note } : null, last: VR.lastSig || '' }), ctlReset: voCtlReset, big: () => ({ big: !!VR.big, on: voBigOn(), auto: !!VR.autoBig, pre: VR.bigPre }), bigSet: v => voBigSet(v, true), bigToggle: voBigToggle, autoBigSet: v => { VR.autoBig = !!v; lsSet('vo.autobig', v ? '1' : '0'); voPopSync(); } };   /* 測試用 */
  /* ---------- B-2 共用庫頭 ReelLibHead（bin 任務 2026-11-18，回饋 #16）：面板頂端＝搜尋框＋分頁「收藏｜最近｜全部｜各分類」。
     收藏／最近存使用者設定（main.js lib_get／lib_set，跨專案，不存專案檔）。庫頭只建一次（打字不掉焦點），內容畫在 .lh-body。
     目前接：音樂、轉場；素材庫用自己的版本（bin.js，同樣式）；字卡／字幕樣式等 fx2 合併後再接（同一個 API）。
     API：window.ReelLibHead = { mount(host, kind, cats, ph, redraw) → body 元素, pass(kind, key, name, cat), has(kind, w, key), fav(kind, key), recent(kind, key), order(kind), state(kind) } ---------- */
  const LH_TX = {   /* 規則 19：鍵＝用途；分頁 ≤6 字 */
    fav: LC.t('reel.shell.lh.fav'), recent: LC.t('reel.shell.lh.recent'), all: LC.t('reel.shell.lh.all'), favTip: LC.t('reel.shell.lh.favTip'), recentTip: LC.t('reel.shell.lh.recentTip'),
    star: LC.t('reel.shell.lh.star'), unstar: LC.t('reel.shell.lh.unstar'), search: LC.t('reel.shell.lh.search'),
    emptyFav: LC.t('reel.shell.lh.emptyFav'), emptyRecent: LC.t('reel.shell.lh.emptyRecent'), emptyQ: LC.t('reel.shell.lh.emptyQ'),
    musAdded: LC.t('reel.shell.lh.musAdded'), musUsed: LC.t('reel.shell.lh.musUsed'), musWhat: LC.t('reel.shell.lh.musWhat'), trWhat: LC.t('reel.shell.lh.trWhat'),
    capWhat: LC.t('reel.shell.lh.capWhat'), capSample: LC.t('reel.shell.lh.capSample'), colorWhat: LC.t('reel.shell.lh.colorWhat'),
    recentMark: LC.t('reel.shell.lh.recentMark'), gone: LC.t('reel.shell.lh.gone'), goneRm: LC.t('reel.shell.lh.goneRm'),
    trBasic: LC.t('reel.shell.lh.trBasic'), trMove: LC.t('reel.shell.lh.trMove'), trWipe: LC.t('reel.shell.lh.trWipe'), trFx: LC.t('reel.shell.lh.trFx'),
  };
  const LH_CSS = `
.lh{flex:none;display:flex;flex-direction:column;gap:6px;margin:0 0 8px}
.lh-qw{position:relative;display:flex}
.lh-qw svg{position:absolute;left:8px;top:6px;width:16px;height:16px;color:var(--mute);pointer-events:none}
.lh-q{flex:1;min-width:0;height:28px;padding:0 8px 0 29px;border:1px solid var(--line2);border-radius:var(--r,6px);background:var(--field);color:var(--ink);font:inherit;font-size:12.5px}
.lh-q:focus{outline:2px solid var(--accent);outline-offset:-1px}
.lh-tabs{display:flex;gap:2px;overflow-x:auto;scrollbar-width:none;border-bottom:1px solid var(--line)}
.lh-tabs::-webkit-scrollbar{display:none}
.lh-tab{flex:none;height:30px;display:inline-flex;align-items:center;gap:5px;padding:0 6px;border:0;border-bottom:2px solid transparent;background:transparent;color:var(--text2);font:inherit;font-size:12.5px;white-space:nowrap;cursor:pointer}
.lh-tab svg{width:16px;height:16px}
.lh-tab:hover{color:var(--ink)}
.lh-tab[aria-pressed="true"]{color:var(--act-fg);border-bottom-color:var(--ink);font-weight:600}
.lh-tab.ico{padding:0 7px}
.lh-sep{flex:none;width:1px;height:16px;background:var(--line);margin:7px 3px}
.lh-body{display:flex;flex-direction:column;gap:8px;min-width:0}
.lh-empty{color:var(--mute);font-size:var(--fs-xs,12px);line-height:1.6;padding:8px 2px}
.lh-it{position:relative;min-width:0}
.lh-it>.dr-tile{width:100%}
.lh-it>.dr-item{width:100%;padding-right:34px}
.lh-star{position:absolute;right:4px;top:4px;z-index:var(--z-panel-float);width:24px;height:24px;padding:0;border:0;border-radius:5px;background:rgba(20,21,22,.78);color:#e8e7e2;display:inline-flex;align-items:center;justify-content:center;cursor:pointer;opacity:0}
.lh-it>.dr-item+.lh-star{top:50%;margin-top:-12px;background:transparent;color:var(--text2)}
.lh-star svg{width:14px;height:14px}
.lh-it:hover .lh-star,.lh-star:focus-visible,.lh-star[aria-pressed="true"]{opacity:1}
.lh-star[aria-pressed="true"] svg{fill:var(--tl-sel);stroke:var(--tl-sel)}
.lh-rc{position:absolute;right:29px;top:8px;width:14px;height:14px;color:var(--mute);pointer-events:none;display:inline-flex}
.lh-rc svg{width:14px;height:14px}
.lh-it>.dr-item~.lh-rc{top:50%;margin-top:-7px}
.lh-it.lh-rcd>.dr-item{padding-right:52px}
.lh-pm{position:absolute;left:4px;top:4px;z-index:var(--z-panel-float);width:22px;height:22px;padding:0;border:0;border-radius:5px;background:rgba(20,21,22,.78);color:#e8e7e2;display:inline-flex;align-items:center;justify-content:center;cursor:pointer;opacity:0}
.lh-pm svg{width:12px;height:12px}
.lh-pm.lh-ren{left:30px}
.lh-it:hover .lh-pm,.lh-pm:focus-visible,.lh-pm[aria-pressed="true"]{opacity:1}
.lh-pm[aria-pressed="true"]{background:var(--bad,#c0392b)}
.lh-rename{position:absolute;left:4px;right:4px;bottom:3px;z-index:var(--z-panel-float);height:22px;min-width:0;padding:0 6px;border:1px solid var(--accent);border-radius:5px;background:var(--field);color:var(--ink);font:inherit;font-size:12px}
.lh-rename:focus{outline:none}
`;
  const LH = { st: {}, lib: {}, loaded: {} };
  const lhSvg = d => '<svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">' + d + '</svg>';
  const LH_IC = { search: lhSvg('<circle cx="7" cy="7" r="4.5"/><path d="M10.5 10.5 14 14"/>'), bm: lhSvg('<path d="M4.5 2.5h7v11L8 11l-3.5 2.5z"/>'), clock: lhSvg('<circle cx="8" cy="8" r="5.5"/><path d="M8 5v3l2 1.5"/>') };
  const lhSt = kind => LH.st[kind] || (LH.st[kind] = { q: '', tab: 'all', redraw: null });
  const lhLib = kind => LH.lib[kind] || (LH.lib[kind] = { fav: [], recent: [] });
  const lhKey = k => String(k == null ? '' : k).replace(/\\/g, '/');
  function lhTake(kind, j) { if (j && j.ok) LH.lib[kind] = { fav: ((j.fav || {})[kind] || []).map(x => lhKey(x.key)), recent: ((j.recent || {})[kind] || []).map(x => lhKey(x.key)).slice(0, 12) }; }
  async function lhLoad(kind) { if (!window.APP || !window.APP.call) return; let j = null; try { j = await window.APP.call('lib_get', { kind }); } catch (e) {} LH.loaded[kind] = true; lhTake(kind, j); const s = lhSt(kind); if (s.redraw) s.redraw(); }
  async function lhSet(kind, key, o) { let j = null; try { j = await window.APP.call('lib_set', Object.assign({ kind, key }, o)); } catch (e) {} lhTake(kind, j); const s = lhSt(kind); if (s.redraw) s.redraw(); }
  const lhHas = (kind, w, key) => lhLib(kind)[w].includes(lhKey(key));
  function lhFav(kind, key) { const L = lhLib(kind), k = lhKey(key), on = L.fav.includes(k); L.fav = on ? L.fav.filter(x => x !== k) : L.fav.concat([k]); const s = lhSt(kind); if (s.redraw) s.redraw(); lhSet(kind, key, { fav: !on }); }
  function lhRecent(kind, key) { const L = lhLib(kind), k = lhKey(key); L.recent = [k].concat(L.recent.filter(x => x !== k)).slice(0, 12); lhSet(kind, key, { recent: true }); }
  function lhPass(kind, key, name, cat) {   /* 這一項在目前的搜尋＋分頁下要不要顯示 */
    const s = lhSt(kind), q = s.q.trim().toLowerCase();
    if (q && !String(name || '').toLowerCase().includes(q)) return false;
    if (s.tab === 'fav') return lhHas(kind, 'fav', key); if (s.tab === 'recent') return lhHas(kind, 'recent', key);
    return s.tab === 'all' || s.tab === cat;
  }
  const lhOrder = kind => { const r = lhLib(kind).recent; return key => { const i = r.indexOf(lhKey(key)); return i < 0 ? 1e6 : i; }; };
  function lhEmpty(kind) { const s = lhSt(kind); return '<div class="lh-empty">' + escH(s.q.trim() ? LH_TX.emptyQ.replace('{q}', s.q.trim()) : s.tab === 'fav' ? LH_TX.emptyFav : s.tab === 'recent' ? LH_TX.emptyRecent : '') + '</div>'; }
  const lhStar = (kind, key) => { const on = lhHas(kind, 'fav', key); return '<button type="button" class="lh-star" data-lhk="' + kind + '" data-lhfav="' + escH(lhKey(key)) + '" aria-pressed="' + on + '" title="' + (on ? LH_TX.unstar : LH_TX.star) + '" aria-label="' + (on ? LH_TX.unstar : LH_TX.star) + '">' + LH_IC.bm + '</button>'; };
  function lhMount(host, kind, cats, ph, redraw, tip) {
    if (!document.getElementById('reel-lh-css')) { const c = document.createElement('style'); c.id = 'reel-lh-css'; c.textContent = LH_CSS; document.head.appendChild(c); }
    const s = lhSt(kind); s.redraw = redraw; if (!LH.loaded[kind]) { LH.loaded[kind] = true; lhLoad(kind); }
    let head = host.querySelector(':scope>.lh'), body = host.querySelector(':scope>.lh-body');
    if (!head || !body) {
      host.innerHTML = '<div class="lh" data-lh="' + kind + '"><span class="lh-qw">' + LH_IC.search + '<input class="lh-q" type="search" placeholder="' + escH(ph) + '" aria-label="' + escH(ph) + '"></span><div class="lh-tabs" role="toolbar"></div></div><div class="lh-body"></div>';
      head = host.querySelector('.lh'); body = host.querySelector('.lh-body');
      const qi = head.querySelector('.lh-q'); qi.value = s.q; let t = 0;
      qi.addEventListener('input', () => { clearTimeout(t); t = setTimeout(() => { s.q = qi.value; if (s.redraw) s.redraw(); }, 100); });
      qi.addEventListener('keydown', e => { if (e.key === 'Escape' && qi.value) { qi.value = ''; s.q = ''; if (s.redraw) s.redraw(); e.stopPropagation(); } });
      head.querySelector('.lh-tabs').addEventListener('click', e => { const b = e.target.closest('.lh-tab'); if (!b) return; const v = b.dataset.tab; s.tab = (v === 'fav' || v === 'recent') && s.tab === v ? 'all' : v; if (s.redraw) s.redraw(); });
      host.addEventListener('click', e => { const b = e.target.closest('.lh-star'); if (!b) return; e.stopPropagation(); lhFav(b.dataset.lhk || kind, b.dataset.lhfav); }, true);   /* ui87：同一個面板可放兩種（聲音＝music＋sfx） */
    }
    head.title = tip || '';   /* rv89 L1／L3：說明句收進庫頭 tooltip */
    if (s.tab !== 'all' && s.tab !== 'fav' && s.tab !== 'recent' && !cats.some(c => c[0] === s.tab)) s.tab = 'all';
    const tb = (v, inner, tip, ico) => '<button type="button" class="lh-tab' + (ico ? ' ico' : '') + '" data-tab="' + v + '" aria-pressed="' + (s.tab === v) + '"' + (tip ? ' title="' + escH(tip) + '"' + (ico ? ' aria-label="' + escH(tip) + '"' : '') : '') + '>' + inner + '</button>';
    const html = tb('fav', LH_IC.bm, LH_TX.favTip, 1) + tb('recent', LH_IC.clock, LH_TX.recentTip, 1) + '<span class="lh-sep"></span>' + tb('all', LH_TX.all) + cats.map(c => tb(c[0], escH(c[1]))).join('');
    const tabs = head.querySelector('.lh-tabs'); if (tabs.innerHTML !== html) tabs.innerHTML = html;
    return body;
  }
  /* ---------- A5 L1：provider 契約（設計稿 §2-1 路 A）——面板只交出項目清單，搜尋／分頁／收藏星／最近排序／空狀態／「已刪除」／套用後記最近，全部由這裡處理。
     provider = { kind, cats() → [[key,名稱]…], ph（搜尋框提示）, tip（庫頭說明）, redraw（重畫面板）,
       items(ctx) → [{ key, name, cat, lk（收藏／最近歸屬的庫，預設 kind；聲音面板＝music／sfx）, rx（「最近」分頁額外顯示）, norecent（套用不記最近）, nostar, cls, attr }],
       tile(item, ix, on) → 項目 HTML（可套用的那顆按鈕要帶 ix，＝ data-lhi）, apply(key, item, ev) → 套用成功回 true（可回 Promise）＝共用元件記進最近, applied(item) → 是否為目前套用中,
       gone(key) → 這個收藏的 key 是不是「使用者項目被刪」（收藏分頁顯示「已刪除」灰格＋移出收藏）, favOrder（收藏分頁照收藏順序；預設照項目順序）, lks（favOrder 時庫的先後）,
       head(ctx), foot(ctx), sections(vis, ctx) → [{ head, items, open, close, empty, always }]（沒給＝單一區塊）, bind(body, ctx) }
     最近使用只在 apply 成功時記（不是點開、不是試看）；面板不用自己呼叫 recent。 */
  function lhRun(kind, key, fn) {
    const done = v => { if (v) lhRecent(kind, key); return v; };
    const r = fn(); return r && typeof r.then === 'function' ? r.then(done) : done(r);
  }
  function lhView(P, all, st) {   /* 純函式：目前的搜尋＋分頁下要顯示哪些項目（已排序）、哪些收藏已刪除 */
    const q = String(st.q || '').trim().toLowerCase(), tab = st.tab, seen = new Set(), vis = [], lkOf = it => it.lk || P.kind;
    for (const it of all) {
      if (q && !String(it.name || '').toLowerCase().includes(q) && !String(it.kw || '').toLowerCase().includes(q)) continue;
      const lk = lkOf(it), k = lhKey(it.key);
      if (tab === 'fav') { if (!lhHas(lk, 'fav', k)) continue; }
      else if (tab === 'recent') { if (!lhHas(lk, 'recent', k) && !it.rx) continue; }
      else if (tab !== 'all' && tab !== it.cat && !(q && P.qAll)) continue;
      if (tab === 'fav' || tab === 'recent') { const sk = lk + '\n' + k; if (seen.has(sk)) continue; seen.add(sk); }
      vis.push(it);
    }
    if (tab === 'recent') { const idx = it => { const i = lhLib(lkOf(it)).recent.indexOf(lhKey(it.key)); return i < 0 ? 1e6 : i; }; const lks = P.lks || [P.kind];
      vis.sort((a, b) => (idx(a) - idx(b)) || (lks.indexOf(lkOf(a)) - lks.indexOf(lkOf(b)))); }
    else if (tab === 'fav' && P.favOrder) { const lks = P.lks || [P.kind], rk = it => lks.indexOf(lkOf(it)) * 1e4 + lhLib(lkOf(it)).fav.indexOf(lhKey(it.key)); vis.sort((a, b) => rk(a) - rk(b)); }
    const gone = [];
    if (tab === 'fav' && !q && P.gone) { const have = new Set(all.map(it => lkOf(it) + '\n' + lhKey(it.key))); for (const k of lhLib(P.kind).fav) if (!have.has(P.kind + '\n' + k) && P.gone(k)) gone.push(k); }
    return { vis, gone };
  }
  const lhGoneTile = (kind, key) => '<div class="lh-it lh-gone" role="listitem"><div class="dr-item" aria-disabled="true"><span class="dr-tx"><b>' + escH(key.replace(/^[^:]*:/, '')) + '</b><small>' + escH(LH_TX.gone) + '</small></span></div><button type="button" class="btn sm lh-gonerm" data-lhgone="' + escH(key) + '" data-lhk="' + kind + '" title="' + escH(LH_TX.goneRm) + '">' + escH(LH_TX.goneRm) + '</button></div>';
  function lhPanel(host, P) {
    const cats = typeof P.cats === 'function' ? P.cats() : (P.cats || []);
    { const s0 = lhSt(P.kind); if (P.defTab && !s0.def && cats.some(c => c[0] === P.defTab)) { s0.def = true; if (s0.tab === 'all') s0.tab = P.defTab; } }   /* 預設分頁（第一次看到那一類時） */
    const body = lhMount(host, P.kind, cats, P.ph, P.redraw, P.tip), s = lhSt(P.kind), ctx = { tab: s.tab, q: s.q.trim(), kind: P.kind };
    const all = P.items(ctx) || [], V = lhView(P, all, s), vis = V.vis;
    host._lh = { P, vis };
    if (!host._lhClick) { host._lhClick = true;
      host.addEventListener('click', e => {
        const g = e.target.closest('.lh-gonerm'); if (g && host.contains(g)) { e.stopPropagation(); lhFav(g.dataset.lhk, g.dataset.lhgone); return; }
        const b = e.target.closest('[data-lhi]'); if (!b || !host.contains(b) || !host._lh) return; const { P: Q, vis: v } = host._lh, it = v[+b.dataset.lhi]; if (!it) return;
        e.stopPropagation(); return it.norecent ? Q.apply(it.key, it, e) : lhRun(it.lk || Q.kind, it.key, () => Q.apply(it.key, it, e)); }); }
    const tile = (it, i) => { const lk = it.lk || P.kind, rc = !it.nostar && !it.norecent && s.tab !== 'recent' && lhHas(lk, 'recent', it.key);   /* G5b：最近用過的專用小標記（時鐘 icon；收藏＝星） */
      return '<div class="lh-it' + (it.cls ? ' ' + it.cls : '') + (rc ? ' lh-rcd' : '') + '"' + (it.attr || '') + '>' + P.tile(it, ' data-lhi="' + i + '"', P.applied ? !!P.applied(it) : false) + (it.nostar ? '' : lhStar(lk, it.key)) + (rc ? '<span class="lh-rc" data-lhrc="1" title="' + escH(LH_TX.recentMark) + '">' + LH_IC.clock + '</span>' : '') + (P.mineOf && P.mineOf(it) ? pmTools(P.kind, it) : '') + '</div>'; };
    const gone = V.gone.map(k => lhGoneTile(P.kind, k)).join('');
    let secs = P.sections ? P.sections(vis, ctx) : [{ items: vis, open: '<div class="dr-list">', close: '</div>' }], h = P.head ? P.head(ctx) : '';
    for (const c of secs) {
      const open = c.open != null ? c.open : '<div class="dr-list">', close = c.close != null ? c.close : '</div>';
      if (c.items.length || c.always || (c === secs[0] && gone)) h += (c.head || '') + open + c.items.map(it => tile(it, vis.indexOf(it))).join('') + (c === secs[0] ? gone : '') + close;
      else if (c.empty != null) h += (c.head || '') + c.empty;
      else if (c === secs[0] && !P.sections) h += lhEmpty(P.kind);
    }
    body.innerHTML = h + (P.foot ? P.foot(ctx) : '');
    if (P.bind) P.bind(body, ctx);
    return { body, vis, all };
  }
  /* ---------- G5b 「我的」預設共用（color／cap；設計稿 A5 §2-2）：資料在使用者設定 S.presets[kind]（main.js preset_get／preset_set／preset_del），這裡管清單快取、存、改名、刪（按兩次）與格子上的小工具鈕；
     面板的 provider 交出 mineOf(item)＝是不是「我的」項目（item 要有 id、name）就由 lhPanel 畫鈕，bind 時呼叫 ReelLibHead.pm.bind(body, kind, redraw)。 ---------- */
  const PM = { d: {}, arm: {}, ed: {} };
  const pmSt = k => PM.d[k] || (PM.d[k] = { list: [], loaded: false });
  const pmTake = (k, j) => { if (j && j.ok) pmSt(k).list = (j.presets && j.presets[k]) || pmSt(k).list; return j && j.ok ? j : null; };
  async function pmLoad(kind, redraw) { const st = pmSt(kind); st.loaded = true; let j = null; try { j = await window.APP.call('preset_get', { kind }); } catch (e) {} if (pmTake(kind, j) && redraw) redraw(); }
  async function pmCall(kind, cmd, a) { let j = null; try { j = await window.APP.call(cmd, Object.assign({ kind }, a)); } catch (e) {} return pmTake(kind, j); }
  const pmSave = (kind, name, data) => pmCall(kind, 'preset_set', { name, data });
  function pmNextName(kind, key) { const used = new Set(pmSt(kind).list.map(x => x.name)); let n = pmSt(kind).list.length + 1, name; do { name = LC.t(key, { n: n + '' }); n++; } while (used.has(name)); return name; }
  function pmTools(kind, it) {
    const ed = PM.ed[kind];
    if (ed && ed.id === it.id) return '<input class="lh-rename" type="text" maxlength="40" data-prin="' + escH(it.id) + '" value="' + escH(ed.v) + '" aria-label="' + escH(LC.t('reel.shell.lib.renamePh')) + '" placeholder="' + escH(LC.t('reel.shell.lib.renamePh')) + '">';
    const arm = PM.arm[kind] === it.id;
    return '<button type="button" class="lh-pm" data-prdel="' + escH(it.id) + '" aria-pressed="' + arm + '" title="' + escH(LC.t(arm ? 'reel.shell.lib.delArm' : 'reel.shell.lib.del', { name: it.name })) + '" aria-label="' + escH(LC.t('reel.shell.lib.del', { name: it.name })) + '">' + drIco('x') + '</button>'
      + '<button type="button" class="lh-pm lh-ren" data-prren="' + escH(it.id) + '" title="' + escH(LC.t('reel.shell.lib.ren', { name: it.name })) + '" aria-label="' + escH(LC.t('reel.shell.lib.ren', { name: it.name })) + '">' + drIco('edit') + '</button>';
  }
  function pmBind(body, kind, redraw) {
    const st = pmSt(kind);
    for (const b of body.querySelectorAll('[data-prdel]')) b.onclick = async e => {
      e.stopPropagation(); const id = b.dataset.prdel;
      if (PM.arm[kind] !== id) { PM.arm[kind] = id; setTimeout(() => { if (PM.arm[kind] === id) { PM.arm[kind] = ''; redraw(); } }, 3000); redraw(); return; }
      PM.arm[kind] = ''; if (pmTake(kind, await pmCall(kind, 'preset_del', { id }))) redraw(); };
    for (const b of body.querySelectorAll('[data-prren]')) b.onclick = e => { e.stopPropagation(); const it = st.list.find(x => x.id === b.dataset.prren); if (!it) return; PM.ed[kind] = { id: it.id, v: it.name, fresh: true }; redraw(); };
    const inp = body.querySelector('[data-prin]');
    if (inp) {
      const ed = PM.ed[kind], done = async save => { const cur = PM.ed[kind]; if (!cur || cur.id !== inp.dataset.prin) return; PM.ed[kind] = null; const it = st.list.find(x => x.id === cur.id), v = cur.v.trim();
        if (save && it && v && v !== it.name) await pmCall(kind, 'preset_set', { id: it.id, name: v, data: it.data }); redraw(); };
      inp.oninput = () => { ed.v = inp.value; };
      inp.onkeydown = e => { e.stopPropagation(); if (e.key === 'Enter') { e.preventDefault(); done(true); } else if (e.key === 'Escape') { e.preventDefault(); done(false); } };
      inp.onblur = () => { if (inp.isConnected) done(true); };
      inp.onclick = e => e.stopPropagation();
      if (ed.fresh) { ed.fresh = false; inp.focus(); inp.select(); }
    }
  }
  window.ReelLibHead = { ico: drIco, mount: lhMount, pass: lhPass, has: lhHas, fav: lhFav, recent: lhRecent, order: lhOrder, state: lhSt, star: lhStar, empty: lhEmpty, load: lhLoad, TX: LH_TX, panel: lhPanel, view: lhView, run: lhRun, pm: { list: k => pmSt(k).list, loaded: k => pmSt(k).loaded, load: pmLoad, save: pmSave, del: (kind, id) => pmCall(kind, 'preset_del', { id }), nextName: pmNextName, bind: pmBind } };   /* color2：del＝右欄調色頁的「我的預設」刪除（自己畫兩步確認） */
  /* ---------- ui87 聲音庫（App 層級，main.js snd_lib）：清單、加入檔案／資料夾、試聽、移除 ---------- */
  const SND_TX = {   /* 規則 19：鍵＝用途；分頁／標題 ≤6 字、按鈕 ≤6 字 */
    panel: LC.t('reel.shell.snd.panel'), panelTip: LC.t('reel.shell.snd.panelTip'), what: LC.t('reel.shell.snd.what'),
    music: LC.t('reel.shell.snd.music'), sfx: LC.t('reel.shell.snd.sfx'), inProj: LC.t('reel.shell.snd.inProj'), noProj: LC.t('reel.shell.snd.noProj'),
    addFile: LC.t('reel.shell.snd.addFile'), addDir: LC.t('reel.shell.snd.addDir'), addFileMusTip: LC.t('reel.shell.snd.addFileMusTip'), addFileSfxTip: LC.t('reel.shell.snd.addFileSfxTip'),
    addDirTip: LC.t('reel.shell.snd.addDirTip'),
    addMusTip: LC.t('reel.shell.snd.addMusTip'), addSfxTip: LC.t('reel.shell.snd.addSfxTip'),
    listen: LC.t('reel.shell.snd.listen'), stop: LC.t('reel.shell.snd.stop'), rm: LC.t('reel.shell.snd.rm'),
    emptyMus: LC.t('reel.shell.snd.emptyMus'), emptySfx: LC.t('reel.shell.snd.emptySfx'),
    projAud: LC.t('reel.shell.snd.projAud'), projAudTip: LC.t('reel.shell.snd.projAudTip'), projAudSfxTip: LC.t('reel.shell.snd.projAudSfxTip'), projAudNone: LC.t('reel.shell.snd.projAudNone'), loading: LC.t('reel.shell.snd.loading'),
    added: LC.t('reel.shell.snd.added'), addedSkip: LC.t('reel.shell.snd.addedSkip'), addNone: LC.t('reel.shell.snd.addNone'), rmDone: LC.t('reel.shell.snd.rmDone'),
    rmArm: LC.t('reel.shell.snd.rmArm'), addingSfx: LC.t('reel.shell.snd.addingSfx'), addedSfx: LC.t('reel.shell.snd.addedSfx'),
    note: LC.t('reel.shell.snd.note'),
  };
  const SND = { music: [], sfx: [], proj: [], at: 0, busy: false, loaded: false, play: null, au: null };
  async function sndGet() { if (!window.APP || !window.APP.call) return; SND.at = Date.now(); if (!LH.loaded.sfx) { LH.loaded.sfx = true; lhSt('sfx').redraw = () => { if (drawer === 'music') drawRender('music'); }; lhLoad('sfx'); } let j = null; try { j = await window.APP.call('snd_lib', { op: 'list' }); } catch (e) {} sndTake(j);
    try { const r = await window.APP.call('media_list'); const pa = ((r && r.items) || []).filter(x => x.kind === 'audio' && x.path).map(x => ({ file: x.path, name: x.name, mb: x.size_mb || 0 })); if (JSON.stringify(pa) !== JSON.stringify(SND.proj)) { SND.proj = pa; if (drawer === 'music') drawRender('music'); } } catch (e) {} }   /* final88 A19：專案素材裡的音訊（media_list kind=audio） */
  function sndTake(j) { if (!j || !j.ok) return; const b = JSON.stringify([SND.music, SND.sfx]); SND.music = j.music || []; SND.sfx = j.sfx || []; const was = SND.loaded; SND.loaded = true; if ((b !== JSON.stringify([SND.music, SND.sfx]) || !was) && drawer === 'music') drawRender('music'); }
  async function sndAdd(k, folder, files) {
    if (SND.busy) return; SND.busy = true; drawRender('music'); let j = null;
    try { j = await window.APP.call('snd_lib', Object.assign({ op: 'add', kind: k }, folder ? { folder: true } : {}, files ? { files } : {})); } catch (e) { j = { ok: false, error: String(e && e.message || e) }; }
    SND.busy = false; if (j && j.canceled) { drawRender('music'); return j; }
    sndTake(j); drawRender('music');
    if (!j || !j.ok) toast(errOf(j)); else { const n = (j.added || []).length, m = (j.skipped || []).length; toast(!n && !m ? SND_TX.addNone : m ? SND_TX.addedSkip.replace('{n}', n).replace('{m}', m) : SND_TX.added.replace('{n}', n).replace('{what}', k === 'sfx' ? SND_TX.sfx : SND_TX.music)); }
    return j; }
  async function sndRm(k, file, btn) {   /* ui87b：先問主程序有沒有專案在用；有＝原生確認對話框列出專案（主程序 snd_lib remove ask），沒有＝照舊兩段確認 */
    const x = (SND[k] || []).find(y => y.file === file), nm = x ? x.name : file.split(/[\\/]/).pop();
    let used = []; if (!btn || btn.dataset.arm !== '1') { try { const u = await window.APP.call('snd_lib', { op: 'uses', file }); used = (u && u.projects) || []; } catch (e) {} }
    if (used.length) {
      if (SND.play === file) sndPlay(null);
      let j = null; try { j = await window.APP.call('snd_lib', { op: 'remove', kind: k, file, ask: true, testAnswer: window.__sndAnswer || '' }); } catch (e) { j = { ok: false, error: String(e) }; }
      if (j && j.canceled) return j; if (!j || !j.ok) { toast(errOf(j)); return j; } sndTake(j); toast(SND_TX.rmDone.replace('{name}', nm)); return j; }
    if (btn && btn.dataset.arm !== '1') { btn.dataset.arm = '1'; btn.classList.add('arm'); toast(SND_TX.rmArm.replace('{name}', nm)); setTimeout(() => { if (btn.isConnected) { btn.dataset.arm = ''; btn.classList.remove('arm'); } }, 3000); return; }
    if (SND.play === file) sndPlay(null);
    let j = null; try { j = await window.APP.call('snd_lib', { op: 'remove', kind: k, file }); } catch (e) { j = { ok: false, error: String(e) }; }
    if (!j || !j.ok) { toast(errOf(j)); return; } sndTake(j); toast(SND_TX.rmDone.replace('{name}', nm)); }
  function sndPlay(file) {   /* 試聽：同時只放一條；再按同一條＝停；放完自動復原圖示 */
    const stop = () => { if (SND.au) { try { SND.au.pause(); } catch (e) {} SND.au = null; } SND.play = null; };
    const same = file && SND.play === file; stop();
    if (file && !same) { const au = new Audio(fileUrl(file)); SND.au = au; SND.play = file; au.onended = () => { if (SND.au === au) { SND.play = null; SND.au = null; if (drawer === 'music') drawRender('music'); } }; au.play().catch(() => {}); }
    if (drawer === 'music') drawRender('music'); }
  { const b = document.querySelector('.r-ri[data-dr="music"]'); if (b) { const sp = b.querySelector('span'); if (sp) sp.textContent = SND_TX.panel; b.title = SND_TX.panelTip; } }
  window.ReelSnd = { state: () => ({ music: SND.music.map(x => x.name), sfx: SND.sfx.map(x => x.name), proj: SND.proj.map(x => x.name), busy: SND.busy, loaded: SND.loaded, play: SND.play, paused: SND.au ? SND.au.paused : null }), get: sndGet, add: sndAdd, rm: sndRm, play: sndPlay, TX: SND_TX };   /* 測試用 */
  /* F7 Artlist 試點：聲音面板頂端一列 4 顆 icon 鈕（AI 連 Artlist／自動加入下載／從下載加入／改監看資料夾）；主程序 artlist 指令、artlist:added 事件。文字全在語言檔 reel.shell.art.* */
  const ART = { st: null, at: 0 };
  const AR_TX = { tip: LC.t('reel.shell.art.tip'), mcp: LC.t('reel.shell.art.mcp'), mcpTip: LC.t('reel.shell.art.mcpTip'), watch: LC.t('reel.shell.art.watch'), watchTip: LC.t('reel.shell.art.watchTip'), from: LC.t('reel.shell.art.from'), fromTip: LC.t('reel.shell.art.fromTip'), dir: LC.t('reel.shell.art.dir'), dirTip: LC.t('reel.shell.art.dirTip'),
    mcpOn: LC.t('reel.shell.art.mcpOn'), mcpOff: LC.t('reel.shell.art.mcpOff'), watchOn: LC.t('reel.shell.art.watchOn'), watchOff: LC.t('reel.shell.art.watchOff'), pickTitle: LC.t('reel.shell.art.pickTitle'), added: LC.t('reel.shell.art.added'), addedLic: LC.t('reel.shell.art.addedLic'), fail: LC.t('reel.shell.art.fail'), noProj: LC.t('reel.shell.art.noProj') };
  async function artGet(force) {
    if (!FEATS.artlist) return;   /* eqsel：Artlist 還沒開放 */
    if (!window.APP || !window.APP.call || (!force && ART.st && Date.now() - ART.at < 5000)) return; ART.at = Date.now();
    let j = null; try { j = await window.APP.call('artlist', { op: 'state' }); } catch (e) {} if (!j || !j.ok) return;
    const ch = JSON.stringify(j) !== JSON.stringify(ART.st); ART.st = j; if (ch && drawer === 'music') drawRender('music'); }
  async function artSet(o, msg) { try { await window.APP.call('artlist', Object.assign({ op: 'set' }, o)); } catch (e) {} await artGet(true); if (msg) toast(msg); }
  const artHead = () => { const s = ART.st || {}, b = (k, ico, on, lab, tip) => '<button type="button" class="btn sm snd-add" data-art="' + k + '" ' + (on == null ? '' : 'aria-pressed="' + !!on + '" ') + 'title="' + escH(tip.replace('{dir}', s.dirNow || '')) + '" aria-label="' + escH(lab) + '">' + drIco(ico) + '</button>';
    return '<div class="snd-hd" data-sec="art" title="' + escH(AR_TX.tip) + '"><b>Artlist</b><span class="snd-sp"></span>' + b('mcp', 'layers', s.mcp, AR_TX.mcp, AR_TX.mcpTip) + b('watch', 'folder', s.watch, AR_TX.watch, AR_TX.watchTip) + b('from', 'file', null, AR_TX.from, AR_TX.fromTip) + b('dir', 'sliders', null, AR_TX.dir, AR_TX.dirTip) + '</div>'; };
  function artBind(body) {
    for (const x of body.querySelectorAll('[data-art]')) x.onclick = async () => { const k = x.dataset.art, s = ART.st || {};
      if (k === 'mcp') return artSet({ mcp: !s.mcp }, !s.mcp ? AR_TX.mcpOn : AR_TX.mcpOff);
      if (k === 'watch') return artSet({ watch: !s.watch }, !s.watch ? AR_TX.watchOn : AR_TX.watchOff);
      if (k === 'dir') { try { await window.APP.call('artlist', { op: 'pickdir' }); } catch (e) {} return artGet(true); }
      if (k === 'from') { let p = null; try { p = await window.APP.call('pick', { kind: 'file', title: AR_TX.pickTitle, start: s.dirNow || undefined, filters: [{ name: LC.t('reel.shell.s.addMusic.02'), extensions: AUDIO_EXT }] }); } catch (e) { return; }
        const f = p && (p.path || (Array.isArray(p.paths) && p.paths[0])); if (f) try { await window.APP.call('artlist', { op: 'take', file: f }); } catch (e) { toast(AR_TX.fail.replace('{error}', String(e && e.message || e))); } } }; }
  if (window.APP && window.APP.on) window.APP.on('artlist:added', async r => {
    if (!r) return; if (!r.ok) { if (r.error !== 'noproject' && r.error !== 'notaudio') toast(AR_TX.fail.replace('{error}', r.error || '')); return; }
    SND.at = 0; musicUsedL.at = 0; if (SAVE.dirty) { clearTimeout(SAVE.timer); await doSave(); } keepMusicUndo = true; await load(true);
    toast((r.lic ? AR_TX.addedLic : AR_TX.added).replace('{name}', r.name || '')); });
  /* 轉場分類（B-2 分頁） */
  const trCat = ty => /^push|^zoom/.test(ty) ? 'move' : /^wipe/.test(ty) ? 'wipe' : /^(circle|shake)$/.test(ty) ? 'fx' : 'basic';
  /* ---------- A5 L1：聲音／字卡／轉場三個 provider（共用元件 lhPanel 處理搜尋、分頁、星、最近、空狀態；這裡只交項目＋畫法＋套用） ---------- */
  const MUS = { sel: null, ml: [], inProj: new Map() };
  const musAbs = a => { const f = String(a.file || ''); return /^([A-Za-z]:)?[\\/]/.test(f) || !(store.data && store.data.proj) ? f : String(store.data.proj).replace(/[\\/]$/, '') + '/' + f; };
  const nmOf = a => a.name || String(a.rel || a.id).split(/[\\/]/).pop();
  const sndPl = x => { const on = SND.play === x.file; return '<button type="button" class="snd-pl" data-sndpl="' + escH(x.file) + '" aria-pressed="' + on + '" title="' + escH(on ? SND_TX.stop : SND_TX.listen) + '" aria-label="' + escH(LC.t('shared.x.pair', { a: on ? SND_TX.stop : SND_TX.listen, b: x.name + '' })) + '">' + drIco(on ? 'stop' : 'play') + '</button>'; };
  const secHead = (k, n) => '<div class="snd-hd" data-sec="' + k + '"><b>' + escH(k === 'sfx' ? SND_TX.sfx : SND_TX.music) + '</b><small>' + (n || '') + '</small><span class="snd-sp"></span>' +
    '<button type="button" class="btn sm snd-add" data-sndadd="' + k + '" id="' + (k === 'music' ? 'drAddMusic' : 'drAddSfx') + '"' + (SND.busy ? ' disabled' : '') + ' title="' + escH(k === 'sfx' ? SND_TX.addFileSfxTip : SND_TX.addFileMusTip) + '">' + drIco('plus') + '<span>' + escH(SND_TX.addFile) + '</span></button>' +
    '<button type="button" class="btn sm snd-add" data-sndadd="' + k + '" data-folder="1"' + (SND.busy ? ' disabled' : '') + ' title="' + escH(SND_TX.addDirTip) + '" aria-label="' + escH(SND_TX.addDir) + '">' + drIco('folder') + '</button></div>';
  const MUS_PROV = {   /* 「音樂」面板：音樂庫＋音效庫（收藏／最近分開存 music／sfx）＋本專案已加入＋其他專案用過的＋專案素材裡的音訊 */
    kind: 'music', lks: ['music', 'sfx'], favOrder: true, redraw: () => drawRender('music'),
    ph: LH_TX.search.replace('{what}', SND_TX.what), tip: SND_TX.note,
    cats: () => [['music', SND_TX.music], ['sfx', SND_TX.sfx], ['added', LH_TX.musAdded]],
    items(ctx) {
      const ml = MUS.ml = musicArr(), items = []; MUS.sel = store.sel.kind === 'music' ? store.sel.id : null; MUS.inProj = new Map(ml.map(a => [lhKey(musAbs(a)), a]));
      for (const k of ['music', 'sfx']) for (const x of SND[k] || []) items.push({ key: x.file, name: x.name, cat: k, lk: k, sec: k, t: 'lib', k, x, cls: 'snd-it' });
      for (const a of ml) items.push({ key: musAbs(a), name: nmOf(a), cat: 'added', lk: 'music', sec: 'added', t: 'proj', a });
      const fr = ctx.tab === 'fav' || ctx.tab === 'recent', lim = ctx.tab === 'music' ? 30 : 8, top12 = new Set(musicUsedL.items.slice().sort((x, y) => (y.t > x.t ? 1 : y.t < x.t ? -1 : 0)).slice(0, 12).map(x => lhKey(x.file))); let shown = 0;
      for (const u of musicUsedL.items) { const k = lhKey(u.file); if (MUS.inProj.has(k)) continue;   /* 其他專案用過的（這個專案已加的、聲音庫已有的不重複列；收藏／最近分頁照舊都找得到） */
        const inLib = (SND.music || []).some(y => lhKey(y.file) === k);
        if (fr) items.push({ key: k, name: u.name, cat: 'music', lk: 'music', sec: 'used', t: 'used', n: u.n, rx: top12.has(k) }); else if (!inLib && shown < lim) { shown++; items.push({ key: k, name: u.name, cat: 'music', lk: 'music', sec: 'used', t: 'used', n: u.n }); } }
      if (ctx.tab === 'all') for (const x of SND.proj || []) items.push({ key: x.file, name: x.name, cat: 'paud', lk: 'music', sec: 'paud', t: 'paud', x, nostar: true, norecent: true, cls: 'snd-it' });   /* final88 A19：專案素材裡的音訊（可試聽、加到時間軸） */
      return items;
    },
    applied: it => it.t === 'proj' && it.a.id === MUS.sel,
    tile(it, ix, on) {
      if (it.t === 'proj') { const a = it.a; return '<button type="button" class="dr-item" data-mid="' + escH(a.id) + '"' + ix + ' aria-pressed="' + on + '"><span class="dr-ic' + (a.kind === 'sfx' ? ' sfx' : '') + '">' + drIco(a.kind === 'sfx' ? 'sfx' : 'music') + '</span><span class="dr-tx"><b>' + escH(nmOf(a)) + '</b><small>' + (a.kind === 'sfx' ? LC.t('reel.shell.c.projRow.01', { sfx: SND_TX.sfx + '', fmtSec: fmtSec(a.start_s || 0) + '' }) : '') + mmss(a.dur) + (a.bpm ? LC.t('reel.shell.c.projRow.02', { round: Math.round(a.bpm) + '' }) : '') + (a.mute ? LC.t('reel.shell.s.projRow.01') : '') + '</small></span></button>'; }
      if (it.t === 'used') return '<button type="button" class="dr-item" data-mfav="' + escH(it.key) + '"' + ix + (musicBusy ? ' disabled' : '') + ' title="' + escH(LC.t('reel.x.shell.007', { name: it.name + '' })) + (it.n ? LC.t('reel.shell.c.fileRow.01', { n: it.n + '' }) : '') + '\n' + escH(it.key) + '"><span class="dr-ic">' + drIco('music') + '</span><span class="dr-tx"><b>' + escH(it.name) + '</b>' + (it.n ? '<small>' + escH(LC.t('reel.x.shell.008', { n: it.n + '' })) + '</small>' : '') + '</span></button>';
      if (it.t === 'lib') { const x = it.x; return sndPl(x) + '<button type="button" class="dr-item" data-snd="' + escH(x.file) + '" data-sk="' + it.k + '"' + ix + (musicBusy ? ' disabled' : '') + ' title="' + escH((it.k === 'sfx' ? SND_TX.addSfxTip : SND_TX.addMusTip).replace('{name}', x.name)) + '"><span class="dr-tx"><b>' + escH(x.name) + '</b><small>' + (x.dur ? mmss(x.dur) : '—') + '</small></span></button>' +
        '<button type="button" class="snd-rm" data-sndrm="' + escH(x.file) + '" data-sk="' + it.k + '" title="' + escH(SND_TX.rm) + '" aria-label="' + escH(LC.t('shared.x.pair', { a: SND_TX.rm, b: x.name + '' })) + '">' + drIco('trash') + '</button>'; }
      const x = it.x; return sndPl(x) + '<button type="button" class="dr-item" data-snd="' + escH(x.file) + '" data-sk="music" data-proj="1"' + ix + (musicBusy ? ' disabled' : '') + ' title="' + escH(SND_TX.addMusTip.replace('{name}', x.name)) + '"><span class="dr-tx"><b>' + escH(x.name) + '</b><small>' + (x.mb ? x.mb + ' MB' : '—') + '</small></span></button>' +
        '<button type="button" class="snd-rm snd-ad" data-snd="' + escH(x.file) + '" data-sk="sfx" data-proj="1" title="' + escH(SND_TX.projAudSfxTip.replace('{name}', x.name)) + '" aria-label="' + escH(SND_TX.projAudSfxTip.replace('{name}', x.name)) + '"' + (musicBusy ? ' disabled' : '') + '>' + drIco('sfx') + '</button>';
    },
    apply(key, it) {
      if (it.t === 'proj') { store.select('music', it.a.id); return false; }   /* 選取本專案已加入的＝不是「套用」，不記最近 */
      if (it.t === 'used') return addMusic(it.key);
      if (it.t === 'lib') return addMusic(it.x.file, { kind: it.k, lib: true });
      return addMusic(it.x.file, { kind: 'music', proj: true });
    },
    sections(vis, ctx) {
      const tab = ctx.tab, q = ctx.q, by = sec => vis.filter(it => it.sec === sec), rec = lk => { const o = lhOrder(lk); return (a, b) => o(a.key) - o(b.key); };
      if (tab === 'fav' || tab === 'recent') return [{ items: vis, empty: lhEmpty('music') }];   /* 收藏／最近：音樂與音效合在一起（聲音庫的、本專案的、其他專案用過的） */
      const out = [], ml = MUS.ml;
      if (FEATS.artlist && (tab === 'all' || tab === 'music')) out.push({ head: artHead(), items: [], empty: '' });   /* eqsel：Artlist 列還沒開放＝不顯示 */
      if (tab === 'all' || tab === 'added') out.push({ head: '<div class="dr-sub">' + escH(SND_TX.inProj) + '</div>', items: by('added'), empty: ml.length ? lhEmpty('music') : (() => { const sp = /^([\s\S]*?[。.])\s*([\s\S]*)$/.exec(SND_TX.noProj) || [0, SND_TX.noProj, '']; return '<div class="dr-note" title="' + escH(sp[2]) + '">' + escH(sp[1]) + '</div>'; })() });
      if (tab === 'all') out.push({ head: '<div class="snd-hd" data-sec="proj" id="sndProjHd" title="' + escH(SND_TX.projAudTip) + '"><b>' + escH(SND_TX.projAud) + '</b><small>' + ((SND.proj || []).length || '') + '</small></div>', items: by('paud'), open: '<div class="dr-list" data-r="snd-proj">', empty: '<div class="dr-note">' + escH(q ? LH_TX.emptyQ.replace('{q}', q) : SND_TX.projAudNone) + '</div>' });
      for (const k of ['music', 'sfx']) { if (tab !== 'all' && tab !== k) continue;
        out.push({ head: secHead(k, (SND[k] || []).length ? String((SND[k] || []).length) : ''), items: by(k).sort(rec(k)), open: '<div class="dr-list" data-r="snd-' + k + '">', empty: '<div class="dr-note">' + escH(q ? LH_TX.emptyQ.replace('{q}', q) : SND.loaded ? (k === 'sfx' ? SND_TX.emptySfx : SND_TX.emptyMus) : SND_TX.loading) + '</div>' });
        if (k === 'music') out.push({ head: '<div class="dr-sub">' + escH(LH_TX.musUsed) + '</div>', items: by('used'), open: '<div class="dr-list" data-r="musfav">' }); }
      return out;
    },
    bind(body) {
      artBind(body);
      for (const b of body.querySelectorAll('[data-sndpl]')) b.onclick = e => { e.stopPropagation(); sndPlay(b.dataset.sndpl); };
      for (const b of body.querySelectorAll('[data-sndadd]')) b.onclick = () => sndAdd(b.dataset.sndadd, !!b.dataset.folder);
      for (const b of body.querySelectorAll('[data-sndrm]')) b.onclick = e => { e.stopPropagation(); sndRm(b.dataset.sk, b.dataset.sndrm, b); };
      for (const b of body.querySelectorAll('.snd-ad[data-snd]')) b.onclick = e => { e.stopPropagation(); addMusic(b.dataset.snd, { kind: b.dataset.sk, proj: true }); };   /* 專案素材裡的音訊：另一顆＝當音效加在播放頭 */
    },
  };
  function cardApply(pk, ev) {   /* fix87：有選字卡＝套樣式、沒選＝新增（store.cardPick 內處理）；audit88 A2：換樣式套完回設定頁 */
    const swap = store.groupIds('card').length > 0, r = store.cardPick(pk, ev); if (swap && VL.on && VL.ai && VL.vt === 'card') vlTab('insp'); return r;
  }
  const CARD_PROV = {   /* 「字卡」面板：5 類（收藏｜最近｜全部｜各類）；v1 舊 16 組在字卡內容沒載到時照樣能用 */
    kind: 'card', redraw: () => drawRender('card'), ph: LH_TX.search.replace('{what}', CARD_TX.what), tip: CARD_TX.note,
    cats() { const CR = window.CardRender; return CR && CR.ready() ? [['editorial', LC.t('reel.shell.card.catNew')], ['variety', LC.t('reel.shell.card.catVariety')]] : []; },   /* cardb1（作者 2026-12-03）：新樣板＝質感（預設分頁）、舊綜藝樣板併成一類；搜尋跨分頁 */
    defTab: 'editorial', qAll: true,
    items() {
      const CR = window.CardRender, items = (CR && CR.ready() ? CR.tpls() : []).map(t => ({ k: t.key, key: 'b:' + t.key, name: CR.str(t.name_key) || t.key, cat: t.cat === 'editorial' ? 'editorial' : 'variety', legacy: !!t.legacy })).filter(t => !t.legacy || CARD_PRESETS.some(p => p.k === t.k));
      for (const P of CARD_PRESETS) if (!items.some(t => t.k === P.k)) items.push({ k: P.k, key: 'b:' + P.k, name: P.name, cat: 'variety', legacy: true });   /* 字卡內容沒載到：舊 16 組照樣能用 */
      CARD_PROV.n = items.length; return items;
    },
    tile(t, ix) { const u = cardThumb(t.k), tip = CAPCONV ? LC.t('reel.capcard.tipConv', { name: t.name + '' }) : (store.groupIds('card').length ? CARD_TX.tipApply : CARD_TX.tipAdd).replace('{name}', t.name);
      return '<button type="button" class="dr-card' + (t.legacy ? ' v1' : '') + '" data-card="' + escH(t.k) + '"' + ix + ' title="' + escH(tip) + '" aria-label="' + escH(t.name) + '"><span class="dr-cv">' + (u && u !== ' ' ? '<img alt="" src="' + u + '">' : escH(t.name)) + '</span><em>' + escH(t.name) + '</em></button>'; },
    apply: (key, t, e) => cardApply(t.k, e),
    head: () => { const ckN = store.groupIds('card').length; return '<div class="dr-note' + (ckN || CAPCONV ? ' dr-mode' : '') + '" id="drCardNote" style="margin:0 0 8px">' + cardNoteHtml(ckN, CARD_PROV.n) + '</div>'; },
    sections(vis, ctx) { const cust = (ctx.tab === 'all' || ctx.tab === 'editorial') && !ctx.q ? '<button type="button" class="dr-card dr-cust" role="listitem" data-card="custom" title="' + escH(CARD_TX.customTip) + '"><span class="dr-cv">＋</span><em>' + escH(CARD_TX.custom) + '</em></button><button type="button" class="dr-card dr-auto" role="listitem" data-cardauto="1" title="' + escH(CARD_TX.autoTip) + '"><span class="dr-cv">' + window.ReelIcon('capcard') + '</span><em>' + escH(CARD_TX.auto) + '</em></button>' : '';
      return [{ items: vis, open: '<div class="dr-cards" role="list">' + cust, always: !!cust, empty: lhEmpty('card') }]; },
    bind(body) { for (const b of body.querySelectorAll('.dr-cust')) b.onclick = e => cardApply('custom', e); for (const b of body.querySelectorAll('.dr-auto')) b.onclick = () => store.cardAutofill().catch(() => toast(CARD_TX.autoNone)); },
  };
  CARD_PROV.n = 0;
  let TRC = null;   /* 轉場面板這一輪的選取狀況 */
  const trCtx = () => { const ids = store.selected(), first = store.story[0] && store.story[0].id, cs = ids.map(id => store.clip(id)).filter(c => c && c.id !== first), types = new Set(cs.map(c => (c.trans_in && c.trans_in.type) || 'cut')); return { ids, first, cs, cur: types.size === 1 ? [...types][0] : null }; };
  /* A5 L3：「調色」面板＝color provider。套用對象＝時間軸選取的片段；沒選＝播放頭所在的那一段；勾「全部片段」＝每一段。
     只換調色預設（亮度／對比／飽和照舊保留；回到「無」且三項都在中性＝拿掉 color），跟右欄屬性的調色同一個寫法（inspector setCo）。
     預覽格：這一版不畫示意縮圖——設計稿 §2-3 要的是「用輸出公式在目前畫面算出來的縮圖」（ffmpeg，非同步快取），CSS filter 近似會說謊所以不用；縮圖等 ffmpeg 版（待辦）。 */
  const COLOR_PRE = [['none', LC.t('reel.insp.s.top.04')], ['warm', LC.t('reel.insp.s.buildStory.06')], ['cool', LC.t('reel.insp.s.buildStory.07')], ['vivid', LC.t('reel.insp.s.buildStory.08')], ['bw', LC.t('reel.insp.s.buildStory.09')], ['film', LC.t('reel.insp.s.buildStory.10')]];
  let colAll = false, COC = null;
  const colTargets = () => { if (colAll) return store.story.map(c => c.id); const ids = store.selected(); if (ids.length) return ids; const t = store.view.t || 0, L = store.layoutOf(store.story), i = L.findIndex(o => t >= o.t && t < o.t + o.d); const k = i >= 0 ? i : (L.length && t >= L[L.length - 1].t ? L.length - 1 : -1); return k >= 0 ? [store.story[k].id] : []; };
  /* G5：「我的」調色預設（使用者設定 S.presets.color，main.js preset_get／preset_set／preset_del，跨專案）＋縮圖（main.js color_thumbs＝輸出公式對目前畫面算；沒算出來退回圖示，不用 CSS 近似） */
  const CTH = { sig: '', urls: {} };
  /* col1：寫回規則＝TLSHARED.colorClean（新欄位、on、風格 LUT 一起留著；以前只留四欄會把右欄新拉桿的值吃掉） */
  const colNeutral = o => !TLSHARED.colorClean(o);
  const colNorm = o => TLSHARED.colorClean(o) || { preset: 'none', brightness: 0, contrast: 1, saturation: 1 };
  const colSame = (a, b) => JSON.stringify(colNorm(a)) === JSON.stringify(colNorm(b));
  function colFrame(ids) {   /* 縮圖用的那一格：第一個目標片段；播放頭在它裡面＝播放頭那格（取整秒，快取好用），否則取片段正中間 */
    const c = store.clip(ids[0]); if (!c) return null; const m = store.media && store.media(c.media), src = m && (m.abs || m.path); if (!src) return null;
    const i = store.story.findIndex(x => x.id === c.id), o = store.layoutOf(store.story)[i], t0 = store.view.t || 0, i0 = +c.in_s || 0, i1 = c.out_s != null ? +c.out_s : i0;
    const tin = o && t0 >= o.t && t0 < o.t + o.d ? i0 + (t0 - o.t) * (+c.speed || 1) : (i0 + i1) / 2;
    return { src, t: Math.max(0, Math.round(Math.min(tin, Math.max(i0, i1 - 0.05)))), c };
  }
  function colThumbReq(items, ids) {
    if (!window.APP || !window.APP.call || !ids.length) return; const f = colFrame(ids); if (!f) return;
    const base = colNorm(f.c.color), req = items.map(it => ({ key: it.key, color: it.mine ? colNorm(it.mine) : Object.assign({}, base, { preset: it.p }) })), sig = f.src + '|' + f.t + '|' + JSON.stringify(req);
    if (sig === CTH.sig) return; CTH.sig = sig;
    window.APP.call('color_thumbs', { src: f.src, t: f.t, items: req }).then(j => { if (CTH.sig !== sig || !j || !j.ok) return; CTH.urls = j.urls || {}; if (drawer === 'color') drawRender('color'); }).catch(() => {});
  }
  function colFine() {   /* eqsel D：勾「全部片段」＝跟整支影片「調色」格同一條路（第一段、範圍全部素材）；否則選取（沒選＝播放頭那段）→ 右欄調色格 */
    const I = window.ReelInspector; if (!I) return; setPanel('insp', true, false);
    if (colAll) { if (I.openAll) I.openAll('color'); return; }
    const ids = colTargets(); if (!ids.length) { toast(LC.t('reel.shell.col.none')); return; }
    if (!store.selected().length) store.select('story', ids[0]);
    if (I.openTile) I.openTile('story', 'color');
  }
  async function colSave() {
    const ids = colTargets(), c = ids.length ? store.clip(ids[0]) : null; if (!c || colNeutral(c.color)) { toast(LC.t('reel.shell.col.saveNone')); return; }
    const pm = window.ReelLibHead.pm, name = pm.nextName('color', 'reel.shell.col.mineName'), j = await pm.save('color', name, (function (o) { o = Object.assign({}, o); delete o.on; delete o.look; return o; })(colNorm(c.color)));   /* colorfix 🟡7：預設只帶數值（風格 LUT 檔在別的專案不存在；關閉狀態不跟著走） */
    if (j) { toast(LC.t('reel.shell.lib.saved', { name })); drawRender('color'); } else toast(LC.t('reel.shell.lib.saveErr'));
  }
  const COLOR_PROV = {
    kind: 'color', cats: () => [['builtin', LC.t('reel.shell.lib.builtin')], ['mine', LC.t('reel.shell.lib.mine')]], redraw: () => drawRender('color'), ph: LH_TX.search.replace('{what}', LH_TX.colorWhat), tip: LC.t('reel.shell.col.note'),
    items() { const pm = window.ReelLibHead.pm; if (!pm.loaded('color')) pm.load('color', () => { if (drawer === 'color') drawRender('color'); }); const ids = colTargets(), cs = ids.map(id => store.clip(id) || {}), ps = new Set(cs.map(c => (c.color || {}).preset || 'none')); COC = { ids, cur: ps.size === 1 ? [...ps][0] : null, one: cs.length === 1 ? (cs[0].color || {}) : undefined };
      const out = COLOR_PRE.map(c => ({ key: 'b:' + c[0], name: c[1], cat: 'builtin', p: c[0] })).concat(pm.list('color').map(x => ({ key: 'u:' + x.id, name: x.name, cat: 'mine', id: x.id, mine: x.data })));
      colThumbReq(out, ids); return out; },
    mineOf: it => !!it.mine,
    applied: it => it.mine ? (COC.one !== undefined && colSame(COC.one, it.mine)) : COC.cur === it.p,
    tile: (it, ix, on) => '<button type="button" class="dr-card dr-col" data-col="' + escH(it.mine ? it.key : it.p) + '"' + ix + ' aria-pressed="' + on + '" title="' + escH(LC.t('reel.shell.col.tileTip', { name: it.name })) + '" aria-label="' + escH(it.name) + '"><span class="dr-cv">' + (CTH.urls[it.key] ? '<img alt="" src="' + CTH.urls[it.key] + '">' : drIco('sliders')) + '</span><em>' + escH(it.name) + '</em></button>',
    apply(key, it) {
      const ids = colTargets(); if (!ids.length) { toast(LC.t('reel.shell.col.none')); return false; }
      const set = new Set(ids), v = it.p, M = it.mine ? colNorm(it.mine) : null;
      store.edit(LC.t('reel.shell.col.undo', { name: it.name }), st => { for (const x of st) if (set.has(x.id)) {
        if (M) { if (colNeutral(M)) delete x.color; else x.color = Object.assign({}, M); continue; }
        const n = TLSHARED.colorClean(Object.assign(TLSHARED.colorNow(x.color), { preset: v })); if (n) x.color = n; else delete x.color; } });
      return true;
    },
    head: () => '<div class="dr-colhd"><label class="dr-all" title="' + escH(LC.t('reel.shell.col.allTip')) + '"><input type="checkbox" id="drColAll"' + (colAll ? ' checked' : '') + '><span>' + escH(LC.t('reel.shell.col.all')) + '</span></label><button type="button" class="btn sm ico dr-save" id="drColSave" title="' + escH(LC.t('reel.shell.col.saveTip')) + '" aria-label="' + escH(LC.t('reel.shell.col.saveTip')) + '">' + drIco('save') + '</button></div>',
    sections: (vis, ctx) => [{ items: vis, open: '<div class="dr-cards" role="list">', empty: ctx.tab === 'mine' && !ctx.q ? '<div class="lh-empty">' + escH(LC.t('reel.shell.col.emptyMine')) + '</div>' : lhEmpty('color') }],
    foot() { const n = COC.ids.length, ft = LC.t(colAll ? 'reel.shell.col.fineAllTip' : 'reel.shell.col.fineTip');   /* eqsel D（作者 2026-11-29）：抽屜只有預設 → 「細調」通到右欄調色面板（跟右欄格子、右鍵「調色…」同一個面板） */
      return '<div class="dr-colft"><div class="dr-note">' + escH(colAll ? LC.t('reel.shell.col.noteAll') : store.selected().length ? LC.t('reel.shell.col.noteSel', { n: n + '' }) : n ? LC.t('reel.shell.col.noteHead') : LC.t('reel.shell.col.none')) + '</div>' +
        '<button type="button" class="btn sm dr-fine" id="drColFine"' + (n ? '' : ' disabled') + ' title="' + escH(ft) + '" aria-label="' + escH(LC.t('shared.x.pair', { a: LC.t('reel.shell.col.fine'), b: ft + '' })) + '">' + drIco('sliders') + '<span>' + escH(LC.t('reel.shell.col.fine')) + '</span></button></div>'; },
    bind(body) { body.querySelector('#drColAll').onchange = e => { colAll = e.target.checked; drawRender('color'); }; body.querySelector('#drColSave').onclick = colSave; { const fb = body.querySelector('#drColFine'); if (fb) fb.onclick = colFine; } window.ReelLibHead.pm.bind(body, 'color', () => drawRender('color')); },
  };
  function trFine() {   /* bridge U11：勾「全部片段」＝整支影片「轉場」格那條路；否則選取裡第一段有轉場的 → 右欄轉場格 */
    const I = window.ReelInspector; if (!I) return; setPanel('insp', true, false);
    if (trAll) { if (I.openAll) I.openAll('trans'); return; }
    const X = trCtx(); if (!X.cs.length) return;
    if (store.selected().length !== 1 || store.selected()[0] !== X.cs[0].id) store.select('story', X.cs[0].id);
    if (I.openTile) I.openTile('story', 'trans');
  }
  const TRANS_PROV = {
    kind: 'trans', redraw: () => drawRender('trans'), ph: LH_TX.search.replace('{what}', LH_TX.trWhat),
    cats: () => [['basic', LH_TX.trBasic], ['move', LH_TX.trMove], ['wipe', LH_TX.trWipe], ['fx', LH_TX.trFx]],
    items() { TRC = trCtx(); return TR.map(t => ({ key: t[0], name: t[1], cat: trCat(t[0]), t })); },
    applied: it => it.key === TRC.cur,
    tile: (it, ix, on) => window.REEL_TRTILE(it.t, on, false, ix),
    apply(ty) {
      const X = trCtx(), set = new Set(trAll ? store.story.filter(c => c.id !== X.first).map(c => c.id) : X.cs.map(c => c.id));
      if (!set.size) { toast(X.ids.length ? LC.t('reel.shell.s.onclick.01') : LC.t('reel.shell.s.onclick.02')); return false; }
      const nm = TR.find(t => t[0] === ty)[1];
      store.edit(ty === 'cut' ? LC.t('reel.shell.s.onclick.03') : LC.t('reel.shell.c.onclick.02', { nm: nm + '', v: (trAll ? LC.t('reel.shell.s.onclick.04') : '') + '' }), st => { for (const c of st) if (set.has(c.id)) { if (ty === 'cut') delete c.trans_in; else c.trans_in = { type: ty, dur: (c.trans_in && +c.trans_in.dur) || 0.3 }; } });
      return true;
    },
    head: () => '<label class="dr-all" title="' + escH(LC.t('reel.shell.tr.allTip')) + '"><input type="checkbox" id="drTrAll"' + (trAll ? ' checked' : '') + '><span>' + escH(LC.t('reel.shell.tr.all')) + '</span></label>',
    sections: vis => [{ items: vis, open: '<div class="dr-tiles tr" role="radiogroup" aria-label="' + escH(LC.t('reel.shell.tr.group')) + '">', empty: lhEmpty('trans') }],
    foot() { const X = trCtx(), ids = X.ids, cs = X.cs, ok = trAll || cs.length, ft = LC.t('reel.shell.tr.fineTip');   /* bridge U11：跟調色抽屜同一顆「細調」→ 右欄轉場格（長度） */
      return '<div class="dr-colft"><div class="dr-note">' + (trAll ? LC.t('reel.shell.s.drawRender.01') : !ids.length ? LC.t('reel.shell.s.drawRender.02') : !cs.length ? LC.t('reel.shell.s.drawRender.03') : LC.t('reel.shell.c.drawRender.01', { length: cs.length + '', v: (ids.length > cs.length ? LC.t('reel.shell.s.drawRender.04') : '') + '' })) + '</div>' +
        '<button type="button" class="btn sm dr-fine" id="drTrFine"' + (ok ? '' : ' disabled') + ' title="' + escH(ft) + '" aria-label="' + escH(LC.t('shared.x.pair', { a: LC.t('reel.shell.col.fine'), b: ft + '' })) + '">' + drIco('sliders') + '<span>' + escH(LC.t('reel.shell.col.fine')) + '</span></button></div>'; },
    bind(body) { body.querySelector('#drTrAll').onchange = e => { trAll = e.target.checked; drawRender(); }; { const fb = body.querySelector('#drTrFine'); if (fb) fb.onclick = trFine; } },
  };
  /* H2 外掛（reel.features）：面板在 plugin_panel.js；這裡只接 store、字串表、進度事件。選取／故事／設定變了只更新數值，不重畫 */
  let plugCtl = null, plugBusy = false; const plugProg = new Set();
  function plugMount() {
    if (!window.PluginPanel || !window.APP || store.mock) return;
    if (plugCtl) { plugCtl.refresh(); return; } if (plugBusy) return; plugBusy = true;
    window.APP.on('plugin:progress', d => plugProg.forEach(f => f(d)));
    window.APP.call('plugin_list').then(r => {
      plugBusy = false; if (!r || !r.params) return;
      plugCtl = window.PluginPanel.mount({ el: $('rDrPlugin'), api: (c, a) => window.APP.call(c, a), P: r.params, host: window.PluginPanel.reelHost(store, r.params, { t: (k, p) => LC.t(k, p) }), t: (k, p) => LC.t(k, p), toast: m => store.toast(m),
        onProgress: (id, cb) => { const f = d => { if (d && d.id === id) cb(d); }; plugProg.add(f); return () => plugProg.delete(f); } });
    }, () => { plugBusy = false; });
  }
  for (const ev of ['select', 'story', 'settings', 'data']) on(ev, () => { if (drawer === 'plugin' && plugCtl) plugCtl.update(); });
  function drawRender(nn) {
    const n = nn || drawer; if (!n || !store.data) return;
    if (n === 'music') {   /* ui87「音樂」：庫頭（搜尋＋收藏｜最近｜全部｜音樂｜音效｜已加入）＋App 層級聲音庫（main.js snd_lib，<HOME>/sounds）＋這個專案已加入的音樂／音效；
                              B-2 的常用音樂（W5 S.music_used，別的專案用過的）列在「音樂」區下方。音樂＝加在開頭、音效＝放在播放頭；▶ 試聽 */
      if (!musicUsedL.at || Date.now() - musicUsedL.at > 3000) musicUsedGet();
      if (!SND.at || Date.now() - SND.at > 5000) sndGet();
      artGet();
      lhPanel($('rDrMusic'), MUS_PROV);
    } else if (n === 'card') {
      lhPanel($('rDrCard'), CARD_PROV);
    } else if (n === 'voice') {   /* W6（#4）：拿掉「加入旁白檔…」；上半讀稿機、下半錄音（voBuild 只建一次，錄音中重畫清單不影響錄音） */
      voBuild(); const vl = voiceArr(), sel = store.sel.kind === 'voice' ? store.sel.id : null;
      $('voList').innerHTML = (vl.length ? '<div class="dr-list">' + vl.map(v => '<div class="lh-it snd-it vo-it"><button type="button" class="dr-item" data-vid="' + escH(v.id) + '" aria-pressed="' + (v.id === sel) + '"><span class="dr-ic vo">' + drIco('voice') + '</span><span class="dr-tx"><b>' + escH(v.name || v.id) + '</b><small>' + escH(LC.t('reel.x.shell.009', { a: mmss(v.start_s) + '', b: mmss((v.out_s != null ? v.out_s : v.dur) - (v.in_s || 0)) + '' })) + (v.mute ? LC.t('reel.shell.s.projRow.01') : '') + '</small></span></button><button type="button" class="snd-rm vo-rm" data-vdel="' + escH(v.id) + '" aria-label="' + VO_TX.recDel + '" title="' + VO_TX.recDel + '"' + (VR.st !== 'idle' ? ' disabled' : '') + '>' + drIco('trash') + '</button></div>').join('') + '</div>' : '<div class="dr-note">' + escH(LC.t('reel.x.shell.010')) + '</div>');
      for (const b of $('voList').querySelectorAll('[data-vid]')) b.onclick = () => store.select('voice', b.dataset.vid);
      for (const b of $('voList').querySelectorAll('[data-vdel]')) b.onclick = e => { e.stopPropagation(); voRowDel(b.dataset.vdel); };
      voPromptDraw(); voUI(); requestAnimationFrame(() => voSetH(+lsGet('vo.h') || 440));
    } else if (n === 'trans') {
      lhPanel($('rDrTrans'), TRANS_PROV);
    } else if (n === 'color') {
      lhPanel($('rDrColor'), COLOR_PROV);
    } else if (n === 'plugin') {
      plugMount();
    } else if (n === 'overlay') {   /* A5 D7：疊加（V2）面板＝說明現況＋「開素材」（ovtext U3：疊加軌已能用，原本寫「準備中」） */
      $('rDrOverlay').innerHTML = '<div class="dr-ov" role="note"><span class="dr-ov-ic">' + drIco('layers') + '</span><b>' + escH(LC.t('reel.shell.ov.title')) + '</b><p>' + escH(LC.t('reel.shell.ov.body')) + '</p><p class="dr-ov-s">' + escH(LC.t('reel.shell.ov.how')) + '</p>' +
        '<button type="button" class="btn sm dr-fine" id="drOvBin" title="' + escH(LC.t('reel.shell.ov.open')) + '">' + drIco('folder') + '<span>' + escH(LC.t('reel.shell.ov.open')) + '</span></button></div>';
      $('drOvBin').onclick = () => setDrawer('bin', true);
    }
  }
  for (const ev of ['select', 'story', 'music', 'data']) on(ev, () => { if (drawer === 'music' || drawer === 'voice' || drawer === 'trans' || drawer === 'color') drawRender(); });
  let colSig = '';
  on('time', () => { if (drawer !== 'color' || store.selected().length || colAll) return; const g = colTargets().join(); if (g !== colSig) { colSig = g; drawRender('color'); } });   /* 沒選片段時目標＝播放頭那一段，播放頭換段就更新「套用中」
  /* flow88 B：左欄字卡庫有選字卡＝「換樣式」模式：頂端「正在改「甲」：點樣式＝換樣式」＋◀ 回清單（＝取消選取） */
  function cardNoteHtml(ckN, nItems) {
    if (CAPCONV) return '<span class="dr-mode-t">' + escH(LC.t('reel.capcard.modeConv', { n: CAPCONV.length + '' })) + '</span><button type="button" class="btn ic dr-mode-back" data-k="capconv-x" title="' + escH(LC.t('reel.capcard.cancel')) + '" aria-label="' + escH(LC.t('reel.capcard.cancel')) + '"><svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 4l8 8M12 4l-8 8"/></svg></button>';   /* reelcard：挑樣式模式 */
    if (!ckN) return escH(CARD_TX.noteAdd.replace('{n}', nItems));
    const ids = store.groupIds('card'), c = ids.length === 1 && store.card(ids[0]), nm = c ? (String((window.CardRender && window.CardRender.isV2(c) ? window.CardRender.text(c) : c.text) || '').replace(/\s+/g, ' ').trim().slice(0, 8) || c.id) : '';
    return '<span class="dr-mode-t">' + escH(c ? CARD_TX.modeOne.replace('{name}', nm) : CARD_TX.modeN.replace('{n}', ckN)) + '</span><button type="button" class="btn ic dr-mode-back" data-k="card-back" title="' + escH(CARD_TX.backTip) + '" aria-label="' + escH(CARD_TX.backTip) + '"><svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10 3.5L5.5 8l4.5 4.5"/></svg></button>';
  }
  function cardDrSync() {   /* fix87：選取變了只換字卡庫頂端說明與樣式格滑過說明（不重畫格子） */
    const host = $('rDrCard'), note = host && host.querySelector('#drCardNote'); if (!note) return; const ckN = CAPCONV ? 0 : store.groupIds('card').length;
    note.classList.toggle('dr-mode', !!ckN || !!CAPCONV); note.innerHTML = cardNoteHtml(ckN, host.querySelectorAll('[data-card]:not([data-card="custom"])').length || CARD_PRESETS.length);
    for (const b of host.querySelectorAll('[data-card]')) { if (b.dataset.card === 'custom') continue; const t = CAPCONV ? LC.t('reel.capcard.tipConv', { name: cardTplName(b.dataset.card) + '' }) : (ckN ? CARD_TX.tipApply : CARD_TX.tipAdd).replace('{name}', cardTplName(b.dataset.card)); if (b.dataset.tip != null) b.dataset.tip = t; else b.title = t; }
  }
  for (const ev of ['select', 'music', 'data']) on(ev, cardDrSync);
  on('select', () => { if (VL.on && VL.ai && VL.vt === 'card' && store.groupIds('card').length && !selQuiet()) vlTab('insp'); });   /* audit88 A2：直式版面在字卡庫選到／新增字卡＝切到設定頁（切分頁不改選取，不會觸發空白字卡自動刪） */
  $('rDrCard').addEventListener('click', e => { if (e.target.closest('[data-k="card-back"]')) store.select(null); if (e.target.closest('[data-k="capconv-x"]')) store.capConvCancel(); });
  on('select', () => { if (CAPCONV && !(store.sel && store.sel.kind === 'story')) store.capConvCancel(); });   /* reelcard：改選別的東西＝取消挑樣式 */
  on('capsel', () => { if (CAPCONV && !(store.capSel || []).length) store.capConvCancel(); });
  document.addEventListener('keydown', e => { if (CAPCONV && e.key === 'Escape') store.capConvCancel(); }, true);   /* 挑樣式模式 Esc＝取消（不攔截，Esc 原本的作用照走） */   /* flow88 B：◀ 清單＝取消選取（空白字卡自動刪保護照走 inspector render） */
  window.TLSHARED.fontsLoad && on('data', () => { if (drawer === 'card' || lent === 'card') drawRender('card'); });
  /* cardb1 下載制字型：畫面上要用到但這台還沒有 → 吐司問一次（先用系統字型畫），按〔下載〕＝任務列看進度，好了就地換上 */
  function fontGet(id) {
    const T = window.TLSHARED, m = T.fontMissing(id); if (!m) return Promise.resolve(true); toast(LC.t('reel.shell.font.getting', { name: m.name }));
    return T.fontDownload(m.id, (c, a) => window.APP.call(c, a)).then(r => {
      if (!r || !r.ok) { if (r && r.state !== 'paused') toast(LC.t('reel.shell.font.fail', { name: m.name, err: (r && r.error) || '' }), { ms: 8000 }); return false; }
      for (const k in cardThumbs) delete cardThumbs[k]; T.fontEnsure(m.id).then(() => { emit('fonts'); if (drawer === 'card' || lent === 'card') drawRender('card'); }); toast(LC.t('reel.shell.font.done', { name: m.name })); return true;
    });
  }
  store.fontGet = fontGet;
  window.TLSHARED.onFontMissing && window.TLSHARED.onFontMissing(m => toast(LC.t('reel.shell.font.need', { name: m.name, mb: m.mb }), { ms: 12000, acts: [[LC.t('reel.shell.font.get'), () => fontGet(m.id)]] }));

  /* ---------- 主題 ---------- */
  function setTheme(d) { const n = typeof d === 'string' && /^(dark|black|bluegray)$/.test(d) ? d : d === true ? 'black' : 'dark'; store.dark = n === 'black'; store.theme = n; document.documentElement.dataset.theme = n; emit('theme', n); }   // 橋接 payload＝主題名稱（hardware／dark／black）；舊布林 true＝black
  window.APP.on('theme', d => setTheme(d));
  window.APP.on('skin', v => { document.documentElement.dataset.skin = v ? 'winamp' : ''; });   // 隱藏版 Winamp 風格

  /* ---------- 快捷鍵（2026-11-07 作者：跟訪談共用 desktop/keymap.js 同一份鍵位表，專案設定切 Premiere／Final Cut 兩頁一起換；一個軟體只記一套鍵）----------
     REEL_FN＝動作名稱（keymap.js 的 INFO：共用動作＋區域 r 短片特有）→ 這頁的函式（多半是 store.run 模組註冊的動作）；回傳 false＝沒處理（不 preventDefault）。
     這裡不寫任何鍵：鍵在 keymap.js 的 KEYMAPS；只有 Esc 關彈出框／離開輸入框、焦點在按鈕時的 Enter／空白是純 UI 處理 */
  const EK = window.EDITKEYS || null;
  let keymap = 'pr';
  function selStep(d) { const n = store.story.length; if (!n) return; let i = store.sel.kind === 'story' ? store.index(store.sel.id) : -1; i = i < 0 ? (d > 0 ? 0 : n - 1) : Math.max(0, Math.min(n - 1, i + d)); store.select('story', store.story[i].id); }
  const binSearch = () => { if (!panelOpen('bin')) setPanel('bin', true, false); store.run('bin.search'); };
  const semiKey = ev => { const d = ev && EK ? EK.keyDesc(ev) : ''; return d === ';' || d === "'"; };
  const REEL_FN = {
    play: () => { const vs = window.ReelVO && window.ReelVO.state().st; if (vs === 'count') { window.ReelVO.stop(); return; } if (vs === 'rec' || vs === 'pause') { window.ReelVO.pause(); return; } store.run('play.toggle'); },   /* 追加 4：錄旁白中空白鍵＝暫停／繼續（倒數中＝取消）；Esc＝停止 */ jklRev: () => store.run('play.rev'), jklFwd: () => store.run('play.fwd'),
    jklStop: () => store.run('play.stop'),   /* K＝停並歸 1×（同訪談 jkl(0)） */
    frameBack: (ev, sec) => store.run('gz.nudge', sec ? -10 : -1, 0) || store.run('frame.prev', sec ? 'sec' : 'frame'), frameFwd: (ev, sec) => store.run('gz.nudge', sec ? 10 : 1, 0) || store.run('frame.next', sec ? 'sec' : 'frame'),   /* Shift＝1 秒（短片保留）；kacha-54：監視器有變形框時＝微移 1px、Shift 10px */
    prevEdit: ev => (!semiKey(ev) && store.run('gz.nudge', 0, ev && ev.shiftKey ? -10 : -1)) || store.run('mon.prev'), nextEdit: ev => (!semiKey(ev) && store.run('gz.nudge', 0, ev && ev.shiftKey ? 10 : 1)) || store.run('mon.next'),   /* #9-A：; ' 跳接點不微移（FCP 鍵位的 ; ' 也綁 prevEdit／nextEdit） */
    home: () => store.run('seek.start'), end: () => store.run('seek.end'), markIn: () => store.run('rng.in'), markOut: () => store.run('rng.out'), clearIO: () => store.run('rng.clear'),   /* 入點／出點＝輸出範圍（同訪談 I／O；以前是修剪選取片段，那個由 Q／W 做） */
    split: () => store.run('story.split'), del: () => store.run('story.delete'), rippleDel: () => store.run('story.rippleDelete'),   /* reelgap：Delete＝留下空白、Shift+Delete＝波紋（Premiere） */
    selectAll: () => store.run('story.selectAll'), deselect: () => { store.run('tl.tool.select'); store.select(null); },
    undo: () => store.undo(), redo: () => store.redo(),
    zoomIn: () => store.run('tl.zoomIn'), zoomOut: () => store.run('tl.zoomOut'), zoomFit: () => store.run('tl.fit'),
    toolSel: () => store.run('tl.tool.select'), toolRazor: () => store.run('tl.tool.blade'), selPlayhead: () => store.run('story.selPlayhead'),
    find: () => binSearch(), reload: () => load(true), trimMode: () => store.run('tl.trimMode'), hide: () => store.run('tl.hide'), magnet: () => { window.TLSHARED.toggleMagnet(); return true; }, tlBig: () => { if (VL.on) return false; TLSHARED.tlBigToggle('reel'); return true; }, help: () => keysToggle(),
    nudgeL: () => store.run('story.nudgeLeft'), nudgeR: () => store.run('story.nudgeRight'), prevClip: () => selStep(-1), nextClip: () => selStep(1),
    append: () => store.run('bin.append'),   /* 片段／成片切換與 1、2 快捷鍵已拿掉（2026-11-15 作者） */
    cropCenter: () => store.run('crop.center'), cropFace: () => store.run('crop.face'), platform: () => store.run('mon.sim'),
    duplicate: () => store.run('story.duplicate'),
    copy: () => (window.getSelection && String(window.getSelection()).length) ? false : store.run('story.copy'),   /* 有選取文字＝照常拷貝文字 */
    cut: () => (window.getSelection && String(window.getSelection()).length) ? false : store.run('story.cut'),
    paste: () => store.run('story.paste'), pasteAttrs: () => store.run('story.pasteAttrs'),
    kfToggle: () => store.run('kf.toggle'), kfPrev: () => store.run('kf.prev'), kfNext: () => store.run('kf.next'),   /* P2b：關鍵影格快捷鍵（動作在 reel/inspector.js） */
    exportReel: () => $('bExport').click(),
    capHide: () => store.run('cap.hide'),   /* ⇧E：字幕列選取的句子 隱藏／取消隱藏（動作在 reel/timeline.js） */
    voFocus: () => { voBigToggle(); return true; },   /* vofs：口白專注版面 放大／縮小（錄製中也能按；Esc 不搶，錄製中 Esc 仍是停止） */
    layStd: () => vlChoose('std'), layVert: () => vlChoose('vert'),   /* vlayout：⌘⌥1 標準／⌘⌥2 直式剪輯（同全域列「版面」選單） */
    cutHead: () => store.run('story.cutHead'), cutTail: () => store.run('story.cutTail'), seamExtend: () => store.run('story.seamExtend'),   /* #9-A（W11b）：Q／W／E 同訪談 */
    edgePrev: () => store.run('mon.prev'), edgeNext: () => store.run('mon.next'),   /* ; '：不先問 gz.nudge（變形框微移只給 ↑↓） */
    solo: () => store.run('trk.solo'), mute: () => store.run('trk.mute'),   /* solob：Solo（S／FCP ⌥S）加回來 */
    famPrev: ev => famKey(ev, -1), famNext: ev => famKey(ev, 1), famTalk: ev => famKey(ev, 0),   /* famnav */
    gotoClip: ev => { const n = Number((EK ? EK.keyDesc(ev) : '').slice(-1)) || 1; store.run('mon.srcExit'); return ((store.data || {}).cams || []).length >= 2 ? store.run('story.cam', n - 1) : store.run('story.goto', n); },   /* vmulti：多機位正片＝換機位（跟訪談同鍵同義，數字＝V 編號）；其他專案照舊跳到第 N 段 */   /* 2026-11-18 作者（fx1 ②）：素材預覽中按 1～9＝先離開素材預覽，再跳到那一段 */
    save: () => { saveNow(); },
    captions: () => { const on = store.capView(); store.capView(!on); toast(tx(on ? 'capToastOff' : 'capToastOn')); return true; }   /* 顯示字幕（2026-11-08，訪談同鍵）；W11a #2：只管監視器顯示，輸出看字幕面板「影片加字幕」 */
  };
  const kl = d => EK ? EK.label(d, MAC) : d;
  const kOf = a => EK ? EK.labels(keymap, a, MAC) : '';
  const k1 = a => { const k = ((EK && EK.KEYMAPS[keymap][a]) || [])[0]; return k ? kl(k) : ''; };
  /* 快捷鍵總覽「?」面板（2026-11-07 作者：跟訪談同一個元件 tlshared.js keysPanel；鈕放在監視器播控列音量右邊，同訪談）：
     內容＝共用動作＋區域 r（短片特有）＋短片的滑鼠說明，依目前鍵位產生（不手寫鍵）；換鍵位時重建 */
  const SH = MAC ? '⇧' : 'Shift+', AL = MAC ? '⌥' : 'Alt+';
  let KPR = null, menuAccels = [];
  const reelDesc = a => { let d = LC.has('km.reel.' + a) ? LC.t('km.reel.' + a) : String(EK.INFO[a][0]); if (a === 'frameBack' || a === 'frameFwd') d += LC.t('km.shift1s'); return MAC ? d.replace(/Shift\+/g, '⇧') : d; };   /* i18nfix：短片的說法（原本從「；短片＝」切）放 km.reel.*，跟著介面語言 */
  const REEL_MOUSE = () => [[LC.t('reel.shell.s.REEL_MOUSE.01'), LC.t('reel.shell.s.REEL_MOUSE.02'), 'p'], [LC.t('reel.shell.c.REEL_MOUSE.01', { MOD: MOD + '' }), LC.t('reel.shell.s.REEL_MOUSE.03'), 'p'], [LC.t('reel.shell.c.REEL_MOUSE.02', { AL: AL + '' }), LC.t('reel.shell.s.REEL_MOUSE.04'), 'p'], [LC.t('reel.shell.c.REEL_MOUSE.03', { SH: SH + '' }), LC.t('reel.shell.s.REEL_MOUSE.05'), 'p'],
    ...(MAC ? [[LC.t('reel.shell.s.REEL_MOUSE.06'), LC.t('reel.shell.s.REEL_MOUSE.07'), 'p'], [LC.t('reel.shell.s.REEL_MOUSE.08'), LC.t('reel.shell.s.REEL_MOUSE.09'), 'p'], [LC.t('reel.shell.c.REEL_MOUSE.12', { AL: AL + '' }), LC.t('reel.shell.s.REEL_MOUSE.04'), 'p']] : []), [LC.t('reel.shell.c.REEL_MOUSE.04', { AL: AL + '' }), LC.t('reel.shell.s.REEL_MOUSE.10'), 'p'], [LC.t('reel.shell.s.REEL_MOUSE.11'), LC.t('reel.shell.s.REEL_MOUSE.12'), 'p'],
    [LC.t('reel.shell.c.REEL_MOUSE.05', { SH: SH + '' }), LC.t('reel.shell.c.REEL_MOUSE.06', { MOD: MOD + '' }), 'c'], [LC.t('reel.shell.s.REEL_MOUSE.13'), LC.t('reel.shell.s.REEL_MOUSE.14'), 'c'], [LC.t('reel.shell.c.REEL_MOUSE.07', { SH: SH + '' }), LC.t('reel.shell.s.REEL_MOUSE.15'), 'c'], [LC.t('reel.shell.s.REEL_MOUSE.16'), LC.t('reel.shell.c.REEL_MOUSE.08', { MOD: MOD + '', v: (k1('trimMode') || 'Tab') + '' }), 'c'],
    [LC.t('reel.shell.c.REEL_MOUSE.09', { AL: AL + '' }), LC.t('reel.shell.s.REEL_MOUSE.17'), 'c'], [LC.t('reel.shell.s.REEL_MOUSE.18'), LC.t('reel.shell.s.REEL_MOUSE.19'), 'c'], [LC.t('reel.shell.s.REEL_MOUSE.20'), LC.t('reel.shell.s.REEL_MOUSE.21'), 'c'],
    [LC.t('reel.shell.s.REEL_MOUSE.22'), LC.t('reel.shell.c.REEL_MOUSE.10', { SH: SH + '' }), 'r'], [LC.t('reel.capEd.mouse'), LC.t('reel.capEd.mouseDo'), 'p'],
    [LC.t('reel.shell.s.REEL_MOUSE.23'), LC.t('reel.shell.c.REEL_MOUSE.11', { AL: AL + '' }), 'r'], [LC.t('reel.shell.s.REEL_MOUSE.24'), LC.t('reel.shell.s.REEL_MOUSE.25'), 'r'], [LC.t('reel.shell.s.REEL_MOUSE.26'), LC.t('reel.shell.s.REEL_MOUSE.27'), 'r'], [LC.t('reel.shell.s.REEL_MOUSE.28'), LC.t('reel.shell.s.REEL_MOUSE.29'), 'r']];
  const reelRows = () => EK ? Object.keys(EK.INFO).filter(a => EK.inReel(a) && REEL_FN[a] && kOf(a)).map(a => [kOf(a), reelDesc(a), EK.INFO[a][1] === 't' ? 'r' : EK.INFO[a][1], a]).concat(EK.VOCTL.ACTS.filter(a => EK.VOCTL.KEYS[a].length).map(a => [EK.VOCTL.KEYS[a].map(k => EK.label(k, MAC)).join(LC.t('shared.x.sepSlash')), LC.t('km.vo.' + a), 'r']), REEL_MOUSE()) : REEL_MOUSE();   /* 第 4 欄＝動作：鍵盤圖打亮／錄鍵 */
  function keysCtl() {
    if (KPR || !window.TLSHARED || !window.TLSHARED.keysPanel) return KPR;
    let b = $('keysHint'); if (!b) { b = document.createElement('button'); b.type = 'button'; b.className = 'btn keyshint'; b.id = 'keysHint'; b.innerHTML = window.ReelIcon ? window.ReelIcon('kbd') : SH_TX.kbdBtn; b.setAttribute('aria-label', SH_TX.kbdBtn); b.dataset.ml = SH_TX.kbdBtn; }   /* ui88：只留 icon */   /* #20（W11b）：鍵盤 icon＝系統設定說明裡的同一個 */
    const mb = $('rmMenuBtns'); if (mb && b.parentNode !== mb) mb.append(b);   /* W11a #12：放進監視器播控列的「⋯」選單（播控列固定一列） */
    KPR = window.TLSHARED.keysPanel({ btn: b, id: 'keysPop', title: () => LC.t('reel.shell.c.title.01', { v: (EK ? EK.title(keymap) : keymap) + '' }), infoAreas: [['p', LC.t('reel.shell.s.keysCtl.01')], ['c', LC.t('reel.shell.s.keysCtl.02')], ['r', LC.t('reel.shell.s.keysCtl.03')]],
      rows: reelRows, conflicts: () => { try { return EK ? EK.keyConflicts(keymap, MAC ? 'darwin' : 'win32', menuAccels) : []; } catch (e) { return []; } },
      settings: () => { try { window.APP.call('open_settings', {}); } catch (e) {} },
      kbd: { page: 'reel', mac: MAC, name: () => keymap, desc: a => reelDesc(a), accels: () => menuAccels, toast: m => toast(m), has: a => !!REEL_FN[a] },   /* 線稿鍵盤圖＋改鍵（2026-11-08，跟訪談同一個 tlshared.js kbSection） */
      cover: on => { keysCover = !!on; if (on) window.APP.call('monitor_rect', { w: 0, h: 0 }).catch(() => {}); else if (!overlayOn && lastRect) window.APP.call('monitor_rect', lastRect).catch(() => {}); } });
  window.__reelCover = on => { keysCover = !!on; if (on) window.APP.call('monitor_rect', { w: 0, h: 0 }).catch(() => {}); else if (!overlayOn && lastRect) window.APP.call('monitor_rect', lastRect).catch(() => {}); };   /* ux90：頂列任務清單（tasks.js）展開時同樣藏／還原監視器 */   /* 全畫面總覽（2026-11-11）：開時藏 mpv 監視器、關時還原（讀取／錯誤畫面蓋著時不還原） */
    return KPR;
  }
  function keysToggle(on) { const k = keysCtl(); if (k) k.toggle(on); return true; }
  /* 顯示字幕鈕（2026-11-08 作者；rules 16／18）：跟訪談 #capShow 同位置（監視器播控列、音量左邊）、同圖示、同鍵；動作＝REEL_FN.captions（settings.captions.enabled） */
  const CAP_SVG = '<svg class="ico" viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><rect x="1.5" y="3" width="13" height="10" rx="2.2"/><path stroke-width="1.3" d="M7.1 6.7a2 2 0 1 0 0 2.6M12.1 6.7a2 2 0 1 0 0 2.6"/></svg>';
  function capBtnSync() { const b = $('capShow'); if (!b) return; const off = (((store.settings ? store.settings() : {}) || {}).captions || {}).enabled === false; b.setAttribute('aria-pressed', String(store.capView() && !off)); b.title = tx(off ? 'capBtnTipOff' : 'capBtnTip', { key: kOf('captions') || 'Shift+T' }); }
  function monPopCtl() {   /* A2 監視器獨立視窗：〔彈出／放回〕鈕放進監視器播控列（同 capShow，塞不下 fitBar 收進 ⋯）；控制列／快捷鍵轉送走 REEL_FN */
    const mb = $('rmMenuBtns'); if (!mb || !window.TLSHARED || !TLSHARED.monPopBtn) return;
    let b = $('monPopBtn'); if (!b) { b = TLSHARED.monPopBtn('btn sm'); TLSHARED.monOutInit({ host: $('rMon'), tc: document.querySelector('#rMon .rm-tc'), fn: (n, ev, d) => { const f = REEL_FN[n]; return f ? f(ev, false) : false; } }); }
    let h = $('monHdrBtn'); if (!h && TLSHARED.monHdrBtn) h = TLSHARED.monHdrBtn('btn sm');   /* hdr1：HDR 以色調映射顯示（只在 HDR 片出現），放彈出鈕左邊 */
    if (h && h.parentNode !== mb) mb.append(h);
    let t = $('tlBigBtn'); if (!t && TLSHARED.tlBigBtn) t = TLSHARED.tlBigBtn('reel', 'btn sm');   /* tlbig：時間軸放大鈕（監視器與時間軸之間的播控列）；直式版面不適用＝藏 */
    if (t && t.parentNode !== mb) mb.append(t);
    if (b.parentNode !== mb) mb.append(b);
    if (t && !t.dataset.vl) { t.dataset.vl = '1'; const hide = () => { t.hidden = VL.on; }; hide(); on('layout', hide); }
  }
  function capBtnCtl() {
    const mb = $('rmMenuBtns'); if (!mb) return null;
    let b = $('capShow'); if (!b) { b = document.createElement('button'); b.type = 'button'; b.className = 'btn sm'; b.id = 'capShow'; b.innerHTML = CAP_SVG; b.dataset.ml = tx('capBtnLabel'); b.setAttribute('aria-label', tx('capBtnAria'));   /* ui88：只留 icon */
 b.onclick = () => { REEL_FN.captions(); capBtnSync(); }; b.addEventListener('contextmenu', ev => { ev.preventDefault(); ev.stopPropagation(); capTrMenu(ev.clientX, ev.clientY); }); }
    const spd = $('spd'); if (b.parentNode !== mb) mb.insertBefore(b, spd && spd.parentNode === mb ? spd.nextSibling : null);   /* 先放進 #rmMenuBtns；0.5.85 起 monitor.js fitBar 排回播控列（速度右邊），塞不下才留在 ⋯（速度鈕不一定在選單裡，參照點要確認是子元素） */
    capBtnSync(); return b;
  }
  store.on('settings', capBtnSync); on('capview', capBtnSync);
  /* B3 字幕翻譯（作者 2026-11-25）：右鍵 CC 鈕 › 字幕語言 › 翻譯英文內容。開關＝settings.captions.tr（可復原）；翻譯／快取／批次／進度＝跟訪談同一套（main.js cap_tr kind:'reel'、captions/captions_tr.json、Claude CLI）。
     譯文對照表 store.capTr＝{total, done, map:{原文: 譯文}} 給監視器（monitor.js capItems）用；燒字幕與交棒字幕圖在 core/reel_text.py 讀同一份快取。沒接 AI／登入過期＝選單項目反灰＋N2 三態原因（status.why）。 */
  let trBusy = false, trMenu = null;
  const TRS = k => LC.t('prev.str.capTr.' + k);
  async function capTrRefresh() {   /* 問後端目前字幕有幾句要翻、幾句有譯文、對照表 */
    if (!store.data) { store.capTr = null; return null; }
    const r = await window.APP.call('cap_tr', { op: 'info', kind: 'reel' }).catch(() => null);
    store.capTr = r && r.ok ? { total: r.total, done: r.done, map: r.map || {} } : null; emit('captr'); return store.capTr;
  }
  store.capTrRefresh = capTrRefresh;
  let trSeen = false;
  const capTrSync = () => { const on = capTrOn(); if (on === trSeen) return; trSeen = on; if (on) capTrRefresh(); else { store.capTr = null; emit('captr'); } };
  store.on('settings', capTrSync); store.on('data', () => { trSeen = false; store.capTr = null; capTrSync(); });   /* 開專案／重載：開關開著就重問對照表 */
  async function capTrToggle(on, more) {
    if (!store.data || trBusy) return false;
    if (!on) { store.editSettings(TRS('what'), { captions: { tr: false } }); toast(LC.t('prev.c.capTrToggle.01', { off: TRS('off') + '', kbd1: kOf('undo') + '' })); return true; }
    trBusy = true;
    try {
      const info = await capTrRefresh(); if (!info) { toast(TRS('err').replace('{e}', LC.t('prev.s.capRebuild.01'))); return false; }
      if (info.total === 0) { toast(TRS('none')); return false; }
      let failed = 0;
      if (info.total - info.done > 0) {
        const fe = await store.flushSave(); if (fe) { toast(TRS('err').replace('{e}', fe)); return false; }   /* 後端讀磁碟上的 story.json：先把還沒存的字幕改動存掉 */
        const r = await window.APP.call('cap_tr', { op: 'start', kind: 'reel' }).catch(e => ({ error: String(e) })); if (!r || r.error) { toast(TRS('err').replace('{e}', (r && r.error) || LC.t('prev.s.capRebuild.01'))); return false; }
        let st = null;
        for (;;) { await new Promise(q => setTimeout(q, 400)); const q = await window.APP.call('cap_tr', { op: 'status' }).catch(() => null); st = q && q.job; if (!st || st.state !== 'run') break;
          toast(window.TLSHARED.fmt(TRS('run'), { done: st.done + st.failed, total: st.total }), { ms: 2500, acts: [[TRS('cancel'), () => window.APP.call('cap_tr', { op: 'cancel' })]] }); }
        await capTrRefresh();
        if (st && st.state === 'cancel') { toast(TRS('canceled')); return false; }
        if (!st || st.state === 'err') { toast(TRS('err').replace('{e}', (st && st.msg) || LC.t('prev.s.capRebuild.01'))); return false; }
        failed = st.failed;
      }
      if (!capTrOn()) store.editSettings(TRS('what'), { captions: { tr: true } });
      else emit('captr');
      toast(failed ? window.TLSHARED.fmt(TRS('fail'), { n: failed }) : LC.t('prev.c.capTrToggle.02', { on: TRS('on') + '', kbd1: kOf('undo') + '' }));
      return true;
    } finally { trBusy = false; }
  }
  let trClose = null;   /* 目前開著（或正在準備）的字幕翻譯選單的關閉函式 */
  async function capTrMenu(x, y) {
    const T = window.TLSHARED; if (!trMenu) { trMenu = document.createElement('div'); trMenu.className = 'ctx'; trMenu.id = 'capTrMenu'; trMenu.setAttribute('role', 'menu'); trMenu.hidden = true; document.body.append(trMenu); }
    const m = trMenu; if (trClose) trClose();   /* 重開＝先收掉上一個（舊的監聽不能留著） */
    /* Esc／點外面的監聽先掛、再等狀態：選單內容要等 cap_tr status 才畫，這段時間按 Esc 或點空白＝取消，等回來不能再跳出來（Esc 沒關的根因） */
    let dead = false; const close = () => { dead = true; m.hidden = true; document.removeEventListener('pointerdown', out, true); document.removeEventListener('keydown', esc, true); if (trClose === close) trClose = null; };
    const out = ev => { if (!m.contains(ev.target)) close(); }, esc = ev => { if (ev.key === 'Escape') { ev.stopPropagation(); close(); } };
    document.addEventListener('pointerdown', out, true); document.addEventListener('keydown', esc, true); trClose = close;
    const [st, info] = await Promise.all([window.APP.call('cap_tr', { op: 'status' }).catch(() => null), capTrRefresh()]);
    if (dead) return;
    const on = capTrOn(), run = !!(st && st.job && st.job.state === 'run'), ready = !st || st.ready, has = !!info && info.total > 0, pend = info ? info.total - info.done : 0;
    const items = [{ head: LC.t('prev.s.capShowMenu.03') },
      { label: run ? T.fmt(TRS('running'), { done: st.job.done + st.job.failed, total: st.job.total }) : TRS('item'), act: 'cap.tr', checked: on || run, disabled: !run && !on && (!has || !ready),
        title: !has && !on ? (info ? TRS('none') : TRS('noCap')) : !ready && !run ? (st.why || TRS('noCli')) : on ? TRS('tipOn') : TRS('tipOff'),
        run: () => run ? window.APP.call('cap_tr', { op: 'cancel' }) : capTrToggle(!on) }];
    if (on && pend > 0 && !run) items.push({ label: T.fmt(TRS('more'), { n: pend }), act: 'cap.trMore', disabled: !ready, title: ready ? T.fmt(TRS('moreTip'), { n: pend }) : (st.why || TRS('noCli')), run: () => capTrToggle(true, true) });
    T.menuItems(m, items, close); T.placeMenu(m, x, y);
    const f = m.querySelector('button:not(:disabled)'); if (f) f.focus({ preventScroll: true });
  }
  window.REEL_CAPTR = { toggle: capTrToggle, menu: capTrMenu, refresh: capTrRefresh, on: capTrOn };   /* 測試（reeltest.js）與 console 用 */
  store.on('story', () => syncGuide());   /* 時間軸有片段→三步引導消失；清空（復原／刪光）→ 回到第 2 步 */
  window.keysPanel = keysToggle;   /* 測試與專案設定用（同訪談 keysPanel） */
  function applyKeymapUI() {   /* 「?」面板與 title 由鍵位表產生（不手寫鍵） */
    const b = $('keysHint'); if (b) b.title = LC.t('reel.shell.c.applyKeymapUI.01', { v: kOf('help') || LC.t('reel.shell.s.applyKeymapUI.01') + '', v2: (EK ? EK.title(keymap) : keymap) + '' });
    const p = $('keysPop'); if (p) { const open = !p.hidden; p.remove(); if (open) keysToggle(true); }
    capBtnSync(); $('bExport').title = LC.t('reel.shell.c.applyKeymapUI.02', { kOf: kOf('exportReel') + '' }); $('bReload').title = LC.t('reel.shell.c.applyKeymapUI.03', { kOf: kOf('reload') + '' });
  }
  window.setKeymapCustom = def => { if (!EK) return false; EK.setCustom(def); if (keymap === 'custom' && !EK.KEYMAPS.custom) window.setKeymap((def && def.base) || 'pr'); return true; };   /* 「我的」鍵位（2026-11-08，同訪談） */
  window.setKeymap = name => { if (!EK || !EK.KEYMAPS[name]) return false; keymap = name; window.__keymap = name; applyKeymapUI(); if (window.__tlToolTitles) window.__tlToolTitles(); return true; };   /* main.js keymap_set 切換後呼叫（同訪談） */
  applyKeymapUI(); updateUndo();
  Promise.resolve().then(() => window.APP.call('keymap_get', {})).then(j => { if (j && Array.isArray(j.menu_accels)) menuAccels = j.menu_accels; if (j && EK && 'custom' in j) EK.setCustom(j.custom); if (j && j.current) window.setKeymap(j.current); if (j && j.undo_depth) window.setUndoDepth(j.undo_depth); }).catch(() => {});
  document.addEventListener('keydown', ev => {
    const t = ev.target; const typing = t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName)) && !(t.tagName === 'INPUT' && /^(range|checkbox|radio|button)$/.test(t.type));
    if (ev.key === 'Escape') { if (!$('rPop').hidden) { $('rPop').hidden = true; return; } if (typing) { t.blur(); return; }   /* 純 UI：關彈出框／離開輸入框 */
      if (window.ReelVO && /^(rec|pause|count)$/.test(window.ReelVO.state().st)) { ev.preventDefault(); window.ReelVO.stop(); return; }   /* vo：錄旁白中 Esc＝停止（優先於收面板） */
      if (!ev.defaultPrevented && store.run('mon.srcExit') === 'exit') { ev.preventDefault(); return; }   /* W6（#36）：素材預覽中 Esc＝回整支影片（優先於收左欄） */
      const kp = $('keysPop'); if (drawer && !VL.on && !ev.defaultPrevented && (!kp || kp.hidden) && !(t && t.closest && t.closest('#rTl'))) { setDrawer(null, true); return; } }   /* kacha-43：Esc 收起左欄滑出面板（再按一次才是取消選取） */
    if (typing && EK) { const d0 = EK.keyDesc(ev); if (d0 && EK.actionOf(keymap, d0, 'reel') === 'save') { ev.preventDefault(); saveNow(); return; } }   /* 存檔：輸入框裡也接（先 blur 送出） */
    if (typing || ev.defaultPrevented || !EK) return;   /* 模組自己處理掉的鍵（例：素材庫有焦點時的 ← →）就不再當快捷鍵 */
    if (ev.key === ' ' && !ev.metaKey && !ev.ctrlKey && !ev.altKey && window.ReelVO && /^(rec|pause)$/.test(window.ReelVO.state().st)) { ev.preventDefault(); window.ReelVO.pause(); return; }   /* 錄音中焦點在錄音鈕上時，空白鍵也是暫停（不要變成按下＝停止） */
    if ((ev.key === 'Enter' || ev.key === ' ') && t && t.tagName === 'BUTTON' && !ev.metaKey && !ev.ctrlKey && !ev.altKey) return;   /* 焦點在按鈕（頂列目標秒數、＋ 音樂…）：Enter／空白給按鈕本身 */
    const d = EK.keyDesc(ev); if (!d) return; let act = EK.actionOf(keymap, d, 'reel'), sec = false;
    if (!act && d.startsWith('shift+')) { const a2 = EK.actionOf(keymap, d.slice(6), 'reel'); if (a2 === 'frameBack' || a2 === 'frameFwd') { act = a2; sec = true; } else if ((a2 === 'prevEdit' || a2 === 'nextEdit') && window.ReelMonitor && window.ReelMonitor._gz && window.ReelMonitor._gz().geom) act = a2; }   /* Shift＋逐幀鍵＝1 秒；kacha-54：有變形框時 Shift＋↑↓＝微移 10px */
    const f = act && REEL_FN[act]; if (!f) return;
    if (f(ev, sec) !== false) ev.preventDefault();
  });

  /* ---------- 模組掛載 ---------- */
  const MODS = [['ReelBin', 'rBinMount', 'reel/bin.js', LC.t('reel.shell.s.top.74')], ['ReelMonitor', 'rMonMount', 'reel/monitor.js', LC.t('reel.shell.s.top.75')], ['ReelTimeline', 'rTlMount', 'reel/timeline.js', LC.t('reel.shell.s.top.76')], ['ReelInspector', 'rInspMount', 'reel/inspector.js', LC.t('reel.shell.s.top.77')]];
  const mounted = {};
  function mountAll() {
    for (const [g, el, file, who] of MODS) {
      const box = $(el); const M = window[g];
      if (!M || typeof M.mount !== 'function') { box.innerHTML = '<div class="ph"><b>' + who + '</b>' + LC.t('reel.x.shell.011') + ' <code>' + file + '</code><br>' + LC.t('reel.x.shell.012', { g: g + '' }) + '</div>'; mounted[g] = false; continue; }
      try { box.replaceChildren(); M.mount(box, store); mounted[g] = true; }
      catch (e) { console.error('[reel] ' + g + '.mount 失敗', e); box.innerHTML = '<div class="ph err"><b>' + LC.t('reel.x.shell.013', { who: who + '' }) + '</b><code></code></div>'; box.querySelector('code').textContent = String(e && e.message || e); mounted[g] = false; }
    }
    if (!mounted.ReelMonitor) lastRect = null;
    if (mounted.ReelInspector && typeof window.ReelInspector.mountCaptions === 'function') { try { window.ReelInspector.mountCaptions($('rDrCap')); } catch (e) { console.error('[reel] 字幕面板掛載失敗', e); } }   /* kacha-43：左欄「字幕」＝全域字幕設定（原本在右欄「整支影片」分頁） */
    keysCtl(); capBtnCtl(); monPopCtl(); applyKeymapUI();   /* 「Shortcut」鈕、顯示字幕鈕放進監視器播控列（監視器掛好之後） */
  }

  /* ---------- 三步引導（kacha-38）：0 素材與「有素材、時間軸空」共用同一套字；目前在哪步標亮、做完的打勾；時間軸有片段就自動消失 ---------- */
  const GUIDE_STEPS = [LC.t('reel.shell.s.top.78'), LC.t('reel.shell.s.top.79'), LC.t('reel.shell.s.top.80')];
  const GUIDE_TX = {   /* 三步引導第 2 步（時間軸空）的字串表；HTML（<br> 換行） */
    title: LC.t('reel.shell.guide.title'),                                                     // 引導標題（≤14 字）
    body: LC.t('reel.shell.guide.body'),          // 標準版面：素材在左欄
    bodyVert: LC.t('reel.shell.guide.bodyVert'),  // 直式剪輯版面：素材在右上分頁、引導只蓋左邊監視器欄
  };
  const guideSteps = n => '<ol class="gsteps">' + GUIDE_STEPS.map((t, i) => '<li class="' + (i < n ? 'done' : i === n ? 'on' : '') + '"' + (i === n ? ' aria-current="step"' : '') + '><span class="gn">' + (i < n ? '✓' : i + 1) + '</span>' + t + '</li>').join('') + '</ol>';
  function syncGuide() {
    const d = store.data; if (!d || !Array.isArray(d.media) || !d.media.length) return;   /* 0 素材由 load() 的覆蓋引導處理 */
    const mine = document.body.classList.contains('guide-on');
    if (!$('rMsg').hidden && !mine) return;   /* 讀取中／錯誤訊息在顯示：不蓋掉 */
    if (store.story.length) { if (mine) overlay(null); return; }
    if (!lsGet('drawer') && !drawer) setDrawer('bin');   /* 時間軸空：「素材」面板自動展開（不記住；使用者手動開關過就照他的） */
    if (VL.on && VL.ai && VL.vt === 'insp') vlTab('bin');   /* blank：直式＋AI 開著時右上停在「屬性」分頁（全刪前選著片段）→ 切回「素材」，引導說的＋才看得到 */
    overlay('guide', GUIDE_TX.title, guideSteps(1) + (VL.on ? GUIDE_TX.bodyVert : GUIDE_TX.body));
  }
  /* ---------- 讀取中／錯誤／空專案 ---------- */
  let guideRO = null;
  function guideTr() { const t = document.querySelector('#rMon .rm-tr'); document.body.style.setProperty('--rm-tr-h', (t ? t.offsetHeight : 0) + 'px'); }   /* B4：引導只蓋監視器畫面區，播控列的高度讓出來 */
  function obOff() { if (window.__obEmpty) { window.__obEmpty.destroy(); window.__obEmpty = null; } }
  function obMount(m) {
    const call = (c, a) => window.APP.call(c, a || {});
    obOff(); m.innerHTML = ''; m.style.position = 'relative'; m.style.padding = '0'; const host = document.createElement('div'); m.append(host);
    window.__obEmpty = window.OnboardEmpty.mount(host, { call, t: (k, p) => LC.t(k, p), mac: /Mac/.test(navigator.platform), mode: 'reel',
      pick: async () => { const r = await call('pick_media', { video: 'reel' }); return (r && r.paths) || []; },
      add: async paths => { const j = await call('cam_set', { add: paths }); if (!j || j.error || !j.ok) return { error: (j && j.error) || TX_ADD_FAIL() }; store.run && store.run('data.reload'); return { ok: true }; } });
    m.hidden = false; call('monitor_rect', { w: 0, h: 0 }).catch(() => {}); if (!overlayOn) { overlayOn = true; emit('overlay', true); }
  }
  const TX_ADD_FAIL = () => LC.t('onboard.empty.fail', { msg: '' });
  function overlay(kind, title, html, detail, pick) {
    const m = $('rMsg');
    if (kind !== 'onboard') { obOff(); m.style.position = ''; m.style.padding = ''; }
    if (kind === 'onboard') { document.body.classList.remove('guide-on'); railGuide(false); obMount(m); return; }
    if (!kind) { document.body.classList.remove('guide-on'); railGuide(false); m.hidden = true; if (document.body.classList.contains('msg-side')) { document.body.classList.remove('msg-side'); layoutChanged(); } if (overlayOn) { overlayOn = false; emit('overlay', false); if (lastRect) window.APP.call('monitor_rect', lastRect).catch(() => {}); } return; }
    const icon = kind === 'loading' ? '<div class="spin"></div>' : kind === 'empty' ? '<div class="phone"></div>' : '';
    document.body.classList.toggle('guide-on', kind === 'guide'); if (kind === 'guide') { m.style.gridColumn = ''; guideTr(); if (!guideRO && window.ResizeObserver && $('rMon')) { guideRO = new ResizeObserver(guideTr); guideRO.observe($('rMon')); const t = document.querySelector('#rMon .rm-tr'); if (t) guideRO.observe(t); } } railGuide(kind === 'guide' || kind === 'empty');   /* guide：只蓋監視器那一格，素材庫、右欄、時間軸照常能用 */
    m.innerHTML = '<div class="box">' + icon + '<h2></h2><div class="txt"></div>' + (detail ? (kind === 'error' ? '<details class="detw"><summary></summary><div class="det"></div><div class="detc"></div></details>' : '<div class="det"></div>') : '') + '<div class="acts"></div></div>';
    m.querySelector('h2').textContent = title; m.querySelector('.txt').innerHTML = html || ''; if (detail) { m.querySelector('.det').textContent = detail; if (kind === 'error') { m.querySelector('summary').textContent = LC.t('reel.shell.lerr.detail'); const cb = document.createElement('button'); cb.className = 'btn'; cb.textContent = LC.t('reel.shell.lerr.copy'); cb.onclick = () => { Promise.resolve(window.APP.call('setup_copy', { text: detail })).then(() => { cb.textContent = LC.t('reel.shell.lerr.copied'); }).catch(() => {}); }; m.querySelector('.detc').append(cb); } }
    const acts = m.querySelector('.acts');
    if (kind === 'guide') { const b = document.createElement('button'); b.className = 'btn'; b.dataset.tut = 'auto'; b.textContent = LC.t('reel.shell.s.overlay.01'); b.title = $('bAuto').title; b.onclick = () => $('bAuto').click(); acts.append(b); }
    else if (kind !== 'loading') { const b = document.createElement('button'); b.className = 'btn'; b.textContent = LC.t('reel.shell.s.overlay.02'); b.onclick = () => load(true); acts.append(b); }
    if (kind === 'error' && pick) { const b = document.createElement('button'); b.className = 'btn'; b.textContent = LC.t('reel.shell.s.overlay.03'); b.onclick = () => { const o = document.querySelector('.rb-open[data-dir]'); if (o) o.click(); }; acts.append(b); }
    if (kind === 'empty') { const b = document.createElement('button'); b.className = 'btn'; b.textContent = LC.t('reel.shell.s.overlay.03'); b.onclick = () => { const o = document.querySelector('.rb-open[data-dir]'); if (o) o.click(); }; acts.prepend(b); }
    if (kind === 'error' || kind === 'empty') { const b = document.createElement('button'); b.className = 'btn'; b.textContent = LC.t('reel.shell.s.overlay.04'); b.onclick = () => setDrawer('flow'); acts.append(b); }
    { const f0 = acts.querySelector('.btn'); if (f0) f0.classList.add('pri'); }   /* 實心藍只給第一個動作，其餘無框（designall b2） */
    m.hidden = false; window.APP.call('monitor_rect', { w: 0, h: 0 }).catch(() => {});   /* 寬 0＝主程序把 mpv 監視器藏起來，訊息才看得到 */
    if (!overlayOn) { overlayOn = true; emit('overlay', true); }
  }
  /* 錯誤／空專案時右欄（流程）仍要能用：把訊息框縮到素材庫＋中間 */
  function overlaySpan(full) { $('rMsg').style.gridColumn = full ? '1 / -1' : '3 / -1'; document.body.classList.toggle('msg-side', !full); layoutChanged(); }   /* msg-side：訊息蓋監視器＋右欄，左欄（直欄＋面板）拉長到時間軸那一列、時間軸先藏 */
  function railGuide(on) { const b = document.querySelector('#rRail [data-dr="bin"]'); if (b) b.classList.toggle('guide', !!on); }   /* 引導第 1、2 步：直欄「素材」打亮 */

  /* ---------- 載入 ---------- */
  let loadSeq = 0, started = false, suppressLoadUndo = false;
  /* famnav（切子專案停在同一時間點）：famMoment＝main 切走前來問播放頭（錄音機秒）；載入時領要停的那一刻（tlshared.js FAMT） */
  function famKey(ev, dir) { if (!(ev && ev.repeat)) window.APP.call('family_step', { dir }).catch(() => {}); }
  const famSegs = () => window.TLSHARED.FAMT.reel(store.layoutOf(store.story), store.media);
  window.famMoment = () => { if (!store.data || !started) return null; const t = store.view.t || 0, r = window.TLSHARED.FAMT.toRec(famSegs(), t); return r ? { proj: store.data.proj, tl: t, rec: r.rec, exact: r.exact } : null; };
  async function famArrive(proj) {
    const a = await Promise.resolve(window.APP.call('family_at', { proj })).catch(() => null); if (!a || !isFinite(a.rec)) return null;
    const r = window.TLSHARED.FAMT.toTl(famSegs(), a.rec, (store.data.target && store.data.target.fps) || 30); return r ? { proj, tl: r.t, exact: r.exact && a.exact } : null;
  }
  function famLand(f) {
    store.setTime(f.tl); window.APP.call('family_landed', { proj: f.proj, tl: f.tl, exact: f.exact }).catch(() => {}); if (!f.exact) toast(LC.t('family.nearest'), { ms: 4000 });
  }
  /* lerr：素材讀取失敗 → 白話說明（只顯示檔名＋可能原因＋下一步）；完整路徑與技術訊息收進「詳細資料」 */
  function loadErrInfo(msg) {
    const esc = v => String(v).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
    let f = ''; const re = /(?:\/|[A-Za-z]:[\\/]|\\\\)[^'"“”「」\n]*?\.([A-Za-z0-9]{2,5})(?![A-Za-z0-9])/g; let m;
    while ((m = re.exec(msg))) { if (!/^(py|js|json|dylib|so|dll|exe|pyc)$/i.test(m[1])) { f = m[0].split(/[\\/]/).pop(); break; } }
    const vol = /\/Volumes\/|^\\\\|[\s'"][D-Z]:[\\/]/.test(msg);
    let k = 'generic', pick = false;
    if (/逾時|timed? ?out/i.test(msg)) k = 'timeout';
    else if (/無法啟動|spawn /i.test(msg)) k = 'generic';
    else if (/Operation not permitted|Permission denied|EACCES|EPERM|沒有權限/i.test(msg)) { k = 'perm'; pick = true; }
    else if (/moov atom|Invalid data|truncated|損毀|讀不到影像軌/i.test(msg)) { k = 'broken'; pick = true; }
    else if (/No such file|ENOENT|FileNotFound|找不到|不存在|not found|Could not open/i.test(msg)) { k = vol ? 'volume' : 'missing'; pick = true; }
    return { html: esc(LC.t('reel.shell.lerr.' + k, { f: f || LC.t('reel.shell.lerr.some') })), pick };
  }
  /* mon82b：監視器退到備援播放器＝整頁重讀。先存檔、記下播放頭；重讀後第一次載入取回（只用一次，專案不同就不用） */
  async function monBack() { try { sessionStorage.setItem('monBack', JSON.stringify({ proj: (store.data || {}).proj || '', t: store.view.t || 0 })); } catch (e) {} await flushSave(); return true; }
  function monBackT(proj) { try { const s = sessionStorage.getItem('monBack'); sessionStorage.removeItem('monBack'); const x = s && JSON.parse(s); return x && x.proj === (proj || '') && x.t > 0 ? +x.t : null; } catch (e) { return null; } }
  async function load(reload, o) {   /* o.stripsBg：縮圖條一律背景做（cam2 錄影存完；做好由 stripWatch 每 15 秒就地補上） */
    const my = ++loadSeq; overlaySpan(true);
    await window.TLSHARED.colorParamsLoad(c => window.APP.call(c));   /* col1：調色參數表（右欄拉桿範圍、監視器新段係數） */
    await window.TLSHARED.capStylesLoad(c => window.APP.call(c)); await window.TLSHARED.fontsLoad(c => window.APP.call(c)); if (window.CardRender) await window.CardRender.load(c => window.APP.call(c)).catch(e => console.warn('字卡內容', e));   /* card87：字卡 v2 樣板／貼圖／材質（字卡庫、監視器、右欄都要） */   /* 內建字體清單（字體選單用）＋字幕樣式表（core/caption_styles.json，訪談共用）：屬性欄的樣式選項要用，掛模組前先載 */
    if (!store.data) overlay('loading', LC.t('reel.shell.s.load.01'), LC.t('reel.shell.s.load.02'));
    else setSave(LC.t('reel.shell.s.load.03'), 'busy');
    /* 稽核 #6：先把未存的編輯存進磁碟再讀（以前是讀完才存，再用讀到的舊故事蓋掉記憶體）；讀的期間又有編輯（seq 變了）→ 再存再讀，
       最多 3 次；存檔失敗或一直在編 → 故事／音樂／旁白保留記憶體版本（未存標記還在，之後照常存檔） */
    let j, keepMem = false;
    for (let k = 0; k < 3; k++) {
      const ferr = await flushSave(); const seq0 = SAVE.seq;
      try { j = await pcall('reel_data', { reload: !!reload, strips_bg: !!(o && o.stripsBg) }); } catch (e) { j = { error: String(e && e.message || e) }; }
      if (my !== loadSeq) return;
      if (otherProj(j)) {   /* 換專案的空檔讀到別的專案：丟掉。已有資料＝畫面、故事、未存標記都不動（這頁馬上會整頁重載）；第一次載入＝稍後再讀 */
        if (store.data) setSave(SAVE.dirty ? LC.t('reel.shell.s.scheduleSave.01') : '', SAVE.dirty ? 'dirty' : ''); else setTimeout(() => { if (my === loadSeq) load(reload, o); }, 500);
        return; }
      if (!j || j.error) break;
      keepMem = !!store.data && (!!ferr || SAVE.dirty || SAVE.busy || SAVE.seq !== seq0);
      if (!keepMem || ferr) break;
    }
    if (!j || j.error) { const msg = String((j && j.error) || LC.t('reel.shell.s.load.04'));
      $('rTitle').firstChild.textContent = (j && j.name) || tx('titleFallback'); overlaySpan(false); setDrawer('flow');
      const fe = loadErrInfo(msg); overlay('error', LC.t('reel.shell.s.load.05'), fe.html, msg.trim(), fe.pick); return; }
    if (keepMem) { j.story = store.story; j.music = musicArr(); j.beat_grid = store.data.beat_grid; j.voice = voiceArr(); j.cards = cardArr(); j.layers = layDoc(); }
    const prevSel = store.sel; const prevStory = store.story; const prevM = store.data ? JSON.stringify(snapM()) : null; const prevSnap = store.data ? snapAll(LC.t('reel.shell.s.load.06')) : null;
    if (!keepMem && typeof j.story_sig === 'string') SAVE.sig = j.story_sig;   /* saveguard：採用磁碟版故事才更新簽章；保留記憶體版（流程中又有編輯）時不動，下次存檔照比對 */
    store.data = j; setCanvas(j.target); j.story = Array.isArray(j.story) ? j.story : []; j.media = Array.isArray(j.media) ? j.media : [];
    j.music = Array.isArray(j.music) ? j.music : []; j.beat_grid = Object.assign(DEF_GRID(), j.beat_grid || {}); j.voice = Array.isArray(j.voice) ? j.voice : []; j.cards = Array.isArray(j.cards) ? j.cards : []; layDoc();
    store.story = stripGainKf(j.story); markUsed(); capLinkSync('load');   /* reelcard：AI／外部改過 story＝字卡依 card_dt 對一次位置 */
    let stageBefore = null;
    if (keepForUndo && JSON.stringify(keepForUndo) !== JSON.stringify(store.story)) { stageBefore = autoLive ? clone(keepForUndo) : null; autoLive = false; H.undo.push({ label: LC.t('reel.shell.s.overlay.01'), story: keepForUndo }); H.redo.length = 0; capH(); keepForUndo = null; }
    else if (!reload) { H.undo.length = 0; H.redo.length = 0; }
    else if (!suppressLoadUndo && (JSON.stringify(prevStory) !== JSON.stringify(store.story) || (!keepMusicUndo && prevM !== JSON.stringify(snapM())))) { if (prevSnap) { H.undo.push(prevSnap); capH(); } H.redo.length = 0; }   /* A8 S8：AI 邊做邊演的即時重讀不進復原堆疊（整回合復原＝回合開始的快照，頂列「AI 改了 N 處・復原」） */
    if (autoLive && !stageBefore && !flowRunning.length) { autoLive = false; if (window.REEL && window.REEL.aiStage) window.REEL.aiStage.think(null); }   /* 排片沒產生新故事（失敗／取消）：收起右欄階段字 */
    keepMusicUndo = false;   /* 外部改了故事（流程重跑）：復原堆疊不清空（稽核 #6），多一個「重新整理前」復原點可退回；換專案是整頁重載（!reload）才清 */
    $('rTitle').firstChild.textContent = j.name || tx('titleFallback');
    const T = j.target || {}; $('rSub').textContent = (T.w && T.h ? T.w + '×' + T.h : '') + (T.fps ? ' · ' + T.fps + 'fps' : '') + ' · ' + LC.t('reel.x.shell.018', { n: j.media.length + '' });
    binInfo = j.media.length ? LC.t('reel.shell.c.load.01', { length: j.media.length + '' }) : ''; if (drawer === 'bin') $('rBinInfo').textContent = binInfo;
    updateMeter(); updateUndo(); setSave(j.warnings && j.warnings.length ? LC.t('reel.shell.c.load.02', { length: j.warnings.length + '' }) : '', 'warn'); if (j.warnings && j.warnings.length) $('rSave').title = j.warnings.join('\n');
    $('rTitle').title = (j.name || '') + (($('rSub').textContent) ? LC.t('shared.x.sepGap') + $('rSub').textContent : '');
    stripWatch(j); xmpNotice(j);
    const fam = j.media.length ? await famArrive(j.proj) : null; if (my !== loadSeq) return; if (fam) store.view.t = fam.tl; else if (!started) { const t = monBackT(j.proj); if (t != null) store.view.t = t; }   /* mon82b：退到備援播放器時整頁重讀，回到原來的播放頭 */   /* famnav：監視器掛上去之前先放好播放頭，整支影片才會從這裡載 */
    if (!started) { started = true; mountAll(); }
    if (prevSel.kind && (prevSel.kind === 'story' ? store.clip(prevSel.id) : prevSel.kind === 'music' ? store.music(prevSel.id) : prevSel.kind === 'voice' ? j.voice.some(v => v.id === prevSel.id) : prevSel.kind === 'card' ? j.cards.some(c => c.id === prevSel.id) : prevSel.kind === 'ov' ? !!store.ovItem(prevSel.id) : store.media(prevSel.id))) store.sel = prevSel; else store.sel = { kind: null, id: null };
    store.selIds = store.sel.kind === 'story' ? (store.selIds.filter(id => store.clip(id)).length > 1 ? store.selIds.filter(id => store.clip(id)) : [store.sel.id]) : [];
    if (!j.media.length && !j.story.length) { overlaySpan(true); setDrawer('bin');   /* 故事有片段但素材全離線（搬走／外接碟拔掉）＝不是新專案：不顯示新手空白頁，照常進編輯畫面，頂列〔重新連結…〕膠囊處理（relink2） */
      overlay('onboard');   /* onb2：空白專案＝整個編輯區換成「最近的影片」頁（desktop/onboard_empty.js，訪談共用） */
      emit('data', j); emit('story', { label: LC.t('reel.shell.s.load.08') }); emit('music', { label: LC.t('reel.shell.s.load.08') }); emit('select', store.sel); return; }
    overlay(null);
    emit('data', j); emit('story', { label: LC.t('reel.shell.s.load.08') }); emit('music', { label: LC.t('reel.shell.s.load.08') }); emit('select', store.sel); layoutChanged();
    if (!reload) store.cardTidy();   /* card90：開專案時整理孤兒字卡 */
    if (selAfterLoad && store.music(selAfterLoad)) store.select('music', selAfterLoad); selAfterLoad = null;
    syncGuide();
    if (fam) famLand(fam);
    if (stageBefore) autoStage(stageBefore);   /* A8 S7：重讀完（store.story 已是最終故事、檔案已寫好）→ 比對排片前後 → op → 舞台一段一段演出來 */
  }
  function autoStage(before) {
    const R = window.AIReplay; if (!R || !window.REEL || !window.REEL.aiStage) return;
    try { const ops = R.storyDiff(before, store.story, { src: 'auto', turn: 'auto-' + Date.now(), from: 'bin' }); window.REEL.aiStage.think(null); if (ops.length) window.REEL.aiStage.feed(ops, { before }); } catch (e) { console.warn('autoStage', e); }   /* 例外＝不演（畫面本來就是最終狀態） */
  }

  /* ---------- 背景縮圖條：warnings 有「縮圖條背景產生中」就每 15 秒安靜地重讀 reel_data，只把素材的 strip／thumb／proxy 就地更新
     （不換 store.data、不動故事／選取／復原，不 emit 'data'；改 emit('media', {ids}) 再 emit('layout') 讓時間軸重畫） ---------- */
  /* 0.5.87 素材旁邊的 .xmp 分析紀錄：素材資料夾不能寫（NAS 唯讀等）→ core 改寫在專案資料夾（reel/xmp/），reel_data 只回一次 xmp.notice → 吐司一次 */
  const XMP_TX = { ro: LC.t('reel.shell.xmp.ro') };   /* 吐司（≤60 字） */
  function xmpNotice(j) { const n = j && j.xmp && j.xmp.notice; if (n && Array.isArray(n.dirs) && n.dirs.length) { toast(XMP_TX.ro); window.__xmpNoticeShown = (window.__xmpNoticeShown || 0) + 1; } }
  store.xmpNotice = xmpNotice;
  /* H1（橫式）：版面座標畫布跟專案輸出規格（overlay_gl.js setTarget；直式／方形＝1080×1920、橫式＝1920×1080）。body.rland＝橫式（監視器、右欄依此藏直式專用控制） */
  const CV = () => (window.ReelOverlay && window.ReelOverlay.canvas ? window.ReelOverlay.canvas() : { w: 1080, h: 1920, ar: 9 / 16, land: false });
  function setCanvas(T) { if (!window.ReelOverlay || !window.ReelOverlay.setTarget) return; const c = window.ReelOverlay.setTarget(T && T.w, T && T.h); document.body.classList.toggle('rland', c.land); document.documentElement.style.setProperty('--rout-ar', String(c.ar)); }
  /* 新字卡的位置：樣板建議位置（以 1080×1920 寫）按畫布比例換算；沒有建議＝水平置中、高度 700/1920 */
  function cardPlace(pk) {
    const c = CV(), sx = c.w / 1080, sy = c.h / 1920, T = window.CardRender && window.CardRender.tpl(pk), p = Object.assign({}, T ? T.place || {} : {});
    if (c.land && T && T.place_l) return Object.assign({ x: c.w / 2, y: Math.round(c.h * 700 / 1920) }, T.place_l);   /* cardb2：橫式有自己的建議位置（座標已是橫式畫布） */
    if (c.land) { if (p.x != null) p.x = Math.round(p.x * sx); if (p.y != null) p.y = Math.round(p.y * sy); }
    return Object.assign({ x: c.w / 2, y: Math.round(c.h * 700 / 1920) }, p);
  }
  /* H1 切直式／橫式：先把沒存的編輯寫完 → reel_edit op 'orient'（改 project.json 輸出尺寸、字卡與字幕位置按比例換算）→ 重讀（復原紀錄清掉：舊紀錄是另一個畫布的座標） */
  let orientBusy = false;
  store.setOrient = async to => {
    const T = store.data && store.data.target; if (!T || orientBusy || (T.w > T.h) === (to === 'h')) return { ok: true };
    orientBusy = true;
    try {
      const ferr = await flushSave(); if (ferr) { toast(LC.t('reel.orient.fail', { e: ferr + '' })); emit('target', T); return { ok: false, error: ferr }; }
      await (store._sq || Promise.resolve());
      let j; try { j = await pcall('reel_edit', { op: 'orient', orient: to }); } catch (e) { j = { ok: false, error: String(e && e.message || e) }; }
      if (!j || !j.ok) { toast(LC.t('reel.orient.fail', { e: errOf(j) + '' })); emit('target', T); return j || { ok: false }; }
      store.data.target = Object.assign({}, T, j.target); await load(false);
      toast(LC.t('reel.orient.done', { name: LC.t(to === 'h' ? 'reel.orient.h' : 'reel.orient.v') })); return j;
    } finally { orientBusy = false; }
  };
  const STRIP_RE = /縮圖條.*(背景|產生中)/; let stripT = null, stripN = 0;
  function stripWatch(j) { clearTimeout(stripT); const w = (j && j.warnings) || []; if (!w.some(x => STRIP_RE.test(String(x)))) { stripN = 0; return; } if (++stripN > 40) return; stripT = setTimeout(stripRefresh, +(Q.get('stripms') || 15000)); }
  async function stripRefresh() {
    if (!store.data) return; const my = loadSeq;
    let j; try { j = await pcall('reel_data', { reload: false, quiet: true }); } catch (e) { j = null; }
    if (my !== loadSeq || !j || j.error || otherProj(j) || !Array.isArray(j.media)) { stripWatch(store.data); return; }   /* 期間有人按重新整理就交給那邊 */
    const ids = [];
    for (const nm of j.media) { const m = store.media(nm.id); if (!m) continue; let ch = false; for (const k of ['strip', 'thumb', 'proxy']) if (nm[k] && nm[k] !== m[k]) { m[k] = nm[k]; ch = true; } if (nm.proxy_audio !== undefined && nm.proxy_audio !== m.proxy_audio) { m.proxy_audio = nm.proxy_audio; ch = true; }   /* kacha-48：背景才做好的代理一併更新「代理有沒有聲音」 */ if (ch) ids.push(m.id); }
    store.data.warnings = j.warnings || [];
    if (!SAVE.dirty && !SAVE.busy) setSave(store.data.warnings.length ? LC.t('reel.shell.c.load.02', { length: store.data.warnings.length + '' }) : '', 'warn');
    if (store.data.warnings.length) $('rSave').title = store.data.warnings.join('\n');
    if (ids.length) { emit('media', { ids }); layoutChanged(); console.log('[reel] 縮圖條更新 ' + ids.length + ' 支'); }
    xmpNotice(j); stripWatch(store.data);
  }

  /* ---------- 背景代理（2026-11-18 作者 #7）：main.js 背景佇列推 proxy:progress {kind:'reel', ids, pct, doneId, done, error}。
     store.px＝{ ids: Set（還在做的素材）, pct }，素材庫縮圖角落顯示；每做好一支就安靜重讀 reel_data（同縮圖條背景更新：只就地換 proxy，不換 store.data、不動故事／選取／復原，
     不重載頁面）。監視器下次載入那支就用代理；正在顯示那支原檔（沒在播）就當場換。 ---------- */
  store.px = { ids: new Set(), pct: 0 }; let pxT = null;
  const pxEmit = () => emit('proxy', store.px);
  if (window.APP && window.APP.on) window.APP.on('proxy:progress', x => {
    if (x && x.kind === 'reelbg') { if (x.doneId || x.done) { clearTimeout(pxT); pxT = setTimeout(pxRefresh, 600); } return; }   /* proxy2：背景整支（旁路代理）：不在素材縮圖上標進度（任務列有），做好一支就安靜換上 */
    if (!x || x.kind !== 'reel') return; const P = store.px; (P.log = P.log || []).push(x.error ? 'err' : x.done ? 'done' : x.doneId ? 'id' : Math.round(x.pct || 0)); if (P.log.length > 200) P.log.shift();   /* 給 reeltest proxy 驗證用 */
    if (Array.isArray(x.ids) && x.running) for (const id of x.ids) if (!P.done || !P.done.has(id)) P.ids.add(id);
    P.pct = Math.max(0, Math.min(100, Math.round(x.pct || 0)));
    if (x.doneId) { P.ids.delete(x.doneId); (P.done = P.done || new Set()).add(x.doneId); }
    if (x.done || x.error) { P.ids.clear(); P.err = x.error || ''; }
    pxEmit();
    if (x.doneId || x.done) { clearTimeout(pxT); pxT = setTimeout(pxRefresh, 600); }
  });
  async function pxRefresh() {
    if (!store.data) return; const my = loadSeq;
    let j; try { j = await pcall('reel_data', { reload: false, quiet: true }); } catch (e) { j = null; }
    if (my !== loadSeq || !j || j.error || otherProj(j) || !Array.isArray(j.media)) return;
    const ids = [];
    for (const nm of j.media) { const m = store.media(nm.id); if (!m || !nm.proxy || nm.proxy === m.proxy) continue; m.proxy = nm.proxy; if (nm.proxy_audio !== undefined) m.proxy_audio = nm.proxy_audio; ids.push(m.id); }
    const sids = [];   /* proxy2：旁路代理（sproxy 整支／pseg 片段）有變（做好、清除）＝就地換；監視器 'proxySide' 重建 EDL（溶接第二路、拖動代理軌） */
    for (const nm of j.media) { const m = store.media(nm.id); if (!m) continue; const a = JSON.stringify([m.sproxy || null, m.pseg || null]), b = JSON.stringify([nm.sproxy || null, nm.pseg || null]); if (a === b) continue; m.sproxy = nm.sproxy || null; m.pseg = nm.pseg || null; sids.push(m.id); }
    if (ids.length) { emit('media', { ids }); emit('proxySwap', { ids }); layoutChanged(); console.log('[reel] 代理檔改用 ' + ids.length + ' 支'); }
    if (sids.length) { emit('proxySide', { ids: sids }); console.log('[reel] 旁路代理更新 ' + sids.length + ' 支'); }
  }

  /* ---------- 流程（右欄分頁） ---------- */
  let FLOW = null, flowT = null;
  /* 圖示一律 SVG 16px stroke 1.6（knowledge/rules.md；與 preview.html 的 ICON 同一套）。window.ReelIcon(n) 給其他模組用（monitor.js 播控） */
  /* 字串表（W11b 起，作者 2026-11-17：新增／修改的介面文字集中，鍵＝用途，組句用 {佔位符}） */
  const SH_TX = { rerunFrom: LC.t('reel.shell.sh.rerunFrom'), railInsp: LC.t('reel.shell.sh.railInsp'), kbdBtn: LC.t('reel.shell.sh.kbdBtn'),   /* 播控列快捷鍵鈕文字（鍵盤 icon 右邊），≤6 字（#20） */
    grpStep: '{n} {name}', grpSep: LC.t('reel.shell.sh.grpSep') };   /* 分析流程群組列下的小步驟：「1 候選片段・2 亮點挑選」（#5） */
  const ICON = {"kbd": "<rect x=\"1.5\" y=\"4\" width=\"13\" height=\"8\" rx=\"1.5\"/><path d=\"M4.2 6.6h.01M6.7 6.6h.01M9.3 6.6h.01M11.8 6.6h.01M5 9.4h6\"/>", "play": "<path d=\"M5 3.3v9.4a.6.6 0 0 0 .9.5l7.2-4.7a.6.6 0 0 0 0-1L5.9 2.8a.6.6 0 0 0-.9.5z\"/>", "pause": "<path d=\"M5.5 3.2v9.6M10.5 3.2v9.6\"/>", "home": "<path d=\"M3.5 3.5v9M12.5 4 6.5 8l6 4z\"/>", "end": "<path d=\"M12.5 3.5v9M3.5 4l6 4-6 4z\"/>", "left": "<path d=\"M10 3.5 5.5 8l4.5 4.5\"/>", "right": "<path d=\"M6 3.5 10.5 8 6 12.5\"/>", "busy": "<circle cx=\"8\" cy=\"8\" r=\"5.8\"/><path d=\"M8 4.8v3.4l2.2 1.4\"/>"};
  /* icon88：全介面 icon 化——新 icon 都加在這裡（16 格、stroke 1.6、currentColor，兩種主題都吃色），其他檔用 window.ReelIcon(名稱)。名稱的文字（title／aria-label）一律放各檔的字串表，不寫在這。 */
  Object.assign(ICON, {   /* pipshape：疊加形狀（16 格、stroke 1.6） */
    shp_rect: '<rect x="2.5" y="3.5" width="11" height="9"/>', shp_round: '<rect x="2.5" y="3.5" width="11" height="9" rx="3.2"/>', shp_circle: '<circle cx="8" cy="8" r="5.6"/>', shp_pill: '<rect x="1.8" y="5" width="12.4" height="6" rx="3"/>',
    shp_hex: '<path d="M5 3h6l3 5-3 5H5L2 8z"/>', shp_star: '<path d="M8 2l1.8 3.7 4 .5-3 2.8.8 4L8 11l-3.6 2 .8-4-3-2.8 4-.5z"/>', shp_heart: '<path d="M8 13.6S2.4 10.2 2.4 6.4A3 3 0 0 1 8 5a3 3 0 0 1 5.6 1.4C13.6 10.2 8 13.6 8 13.6z"/>',
    shp_bubble: '<path d="M3.5 2.8h9a1.2 1.2 0 0 1 1.2 1.2v5.6a1.2 1.2 0 0 1-1.2 1.2H8.2L5.2 13.6v-2.8H3.5A1.2 1.2 0 0 1 2.3 9.6V4A1.2 1.2 0 0 1 3.5 2.8z"/>', shp_custom: '<path d="M8 10.8V3M5 5.8L8 3l3 2.8M3 12.8h10"/>'
  });
  Object.assign(ICON, {
    curve: '<path d="M2.5 2.5v11h11M4.8 11.2C6.4 6.8 9 5.2 12.6 4.6"/>', edit: '<path d="M3 13l.7-3L11 2.7a1.4 1.4 0 0 1 2 2L5.7 12 3 13zM9.6 4.2l2 2"/>', cam: '<rect x="1.8" y="4.6" width="8.8" height="6.8" rx="1.2"/><path d="M10.6 7.2l3.6-1.8v5.2l-3.6-1.8"/>',
    lite: '<rect x="4" y="4" width="8" height="8" rx="1.2"/><path d="M6.5 1.8V4M9.5 1.8V4M6.5 12v2.2M9.5 12v2.2M1.8 6.5H4M1.8 9.5H4M12 6.5h2.2M12 9.5h2.2"/>',   /* R2：簡化分析（晶片）：流程頁步驟標記 */
    asr: '<path d="M1.6 8v0M3.4 6.2v3.6M5.2 4.2v7.6M7 6.2v3.6"/><path d="M9.6 4.8h4.8M9.6 8h4.8M9.6 11.2h3"/>',   /* polish88：語音轉文字（波形→文字行）；字幕每段〔產生〕鈕 */
    trash: '<path d="M3 4.5h10M6.5 4.5V3h3v1.5M4.5 4.5l.6 8.5h5.8l.6-8.5M7 7v4M9 7v4"/>', check: '<path d="M3 8.5l3.2 3.2L13 4.8"/>', x: '<path d="M4.2 4.2l7.6 7.6M11.8 4.2l-7.6 7.6"/>', plus: '<path d="M8 3v10M3 8h10"/>',
    mic: '<rect x="5.8" y="1.8" width="4.4" height="7.6" rx="2.2"/><path d="M3.5 7.6a4.5 4.5 0 009 0M8 12.1v2.1M5.8 14.2h4.4"/>', sfx: '<path d="M2.5 6.3h2.2L8 3.6v8.8L4.7 9.7H2.5z"/><path d="M10.6 5.6a3.4 3.4 0 0 1 0 4.8M12.6 3.8a6 6 0 0 1 0 8.4"/>',
    folder: '<path d="M1.8 4.2a1 1 0 0 1 1-1h3.3l1.5 1.6h5.6a1 1 0 0 1 1 1v6.7a1 1 0 0 1-1 1H2.8a1 1 0 0 1-1-1z"/>', file: '<path d="M4 1.8h5.2L12 4.6v9.6H4zM9 1.8v3h3"/>', chev: '<path d="M4.5 6.5 8 10l3.5-3.5"/>',
    refresh: '<path d="M13 8a5 5 0 1 1-1.6-3.7"/><path d="M13 2.6v2.8h-2.8"/>', reset: '<path d="M3 8a5 5 0 1 0 1.6-3.7"/><path d="M3 2.6v2.8h2.8"/>',
    face: '<path d="M2.5 5.5v-2h2M11.5 3.5h2v2M13.5 10.5v2h-2M4.5 12.5h-2v-2"/><path d="M6.2 9.3c.5.8 1.1 1.1 1.8 1.1s1.3-.3 1.8-1.1M6.3 6.6h.01M9.7 6.6h.01"/>',
    pick: '<rect x="2.5" y="2.5" width="8.5" height="8.5" rx="1" stroke-dasharray="2 2"/><path d="M8.8 8.8l4.6 1.7-2 .9-.9 2z"/>', cursor: '<path d="M4 2.5l8 4.2-3.4 1.1-1.1 3.4z"/>',
    wand: '<path d="M2.8 13.2l7-7M9.6 2.6v2M8.6 3.6h2M12.4 7v2M11.4 8h2"/>', center: '<circle cx="8" cy="8" r="2"/><path d="M8 1.8v2.6M8 11.6v2.6M1.8 8h2.6M11.6 8h2.6"/>',
    imgplus: '<rect x="1.8" y="4" width="9.4" height="8.4" rx="1.3"/><circle cx="4.8" cy="7" r="1"/><path d="M2 11.4l2.8-2.4 2.2 1.8 1.6-1.2 2.4 1.8M13 1.8v3.6M11.2 3.6h3.6"/>',
    wave: '<path d="M1.8 8h1.6l1.4-4 2 8 2-10 1.6 6h3.8"/>', beat: '<path d="M5.2 14h5.6L9.6 3.6H6.4z"/><path d="M8 11.4l3-7.6"/>', reflow: '<path d="M2.5 5h9l-2-2M13.5 11h-9l2 2"/>',
    gauge: '<path d="M2.5 11.5a5.5 5.5 0 1 1 11 0"/><path d="M8 11.5l2.6-3.6"/>', playhead: '<path d="M4.5 2.5h7l-3.5 4z"/><path d="M8 6.5V14"/>',
    kfdel: '<path d="M8 2.3L13.7 8 8 13.7 2.3 8z"/><path d="M6.3 6.3l3.4 3.4M9.7 6.3l-3.4 3.4"/>', kfclear: '<path d="M8 2.3L13.7 8 8 13.7 2.3 8z"/><path d="M2 14L14 2"/>',
    speech: '<path d="M2.5 3.5h11v7h-6l-3 2.5v-2.5h-2z"/><path d="M5 6h6M5 8h3.5"/>', panel: '<rect x="2" y="3" width="12" height="10" rx="1.5"/><path d="M10 3v10"/>', stop: '<rect x="4" y="4" width="8" height="8" rx="1.4"/>' });
  ICON.eye = '<path d="M1.5 8S4 3.5 8 3.5 14.500 8 14.500 8 12 12.500 8 12.500 1.5 8 1.500 8z"/><circle cx="8" cy="8" r="2"/>';
  ICON.eyeoff = '<path d="M6.400 3.700A6 6 0 018 3.500c4 0 6.500 4.500 6.500 4.500a12 12 0 01-1.900 2.400M4.300 4.700A11.500 11.500 0 001.500 8S4 12.500 8 12.500a6.300 6.300 0 002.900-.7M6.600 6.600a2 2 0 002.800 2.800M2.500 2.500l11 11"/>';
  ICON.capcard = '<rect x="2" y="3.5" width="12" height="9" rx="2"/><path d="M5 7h6M6.500 9.500h3"/>';   /* reelcard：轉成字卡 */
  ICON.capback = '<path d="M5.500 3.500L2.500 6.500l3 3"/><path d="M2.500 6.500H10a3 3 0 010 6H7"/>';   /* reelcard：轉回字幕 */
  const ico = n => '<svg class="ico" viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">' + (ICON[n] || '') + '</svg>'; window.ReelIcon = ico;
  const icoEl = n => { const t = document.createElement('template'); t.innerHTML = ico(n); return t.content.firstChild; };
  /* 執行中「執行中 0:42／上次 2:09」（2026-11-04，同編輯器）：started_at＝epoch 秒；舊資料用 elapsed_s＋拿到資料後經過的時間；上次＝last_seconds */
  const fmtMS = s => { s = Math.max(0, Math.round(s || 0)); return (s >= 3600 ? Math.floor(s / 3600) + ':' + String(Math.floor(s / 60) % 60).padStart(2, '0') : Math.floor(s / 60)) + ':' + String(s % 60).padStart(2, '0'); };
  const runElapsed = r => r.started_at ? Math.max(0, Date.now() / 1000 - Number(r.started_at)) : (r.elapsed_s || 0) + (Date.now() - (r._at || Date.now())) / 1000;
  const runText = r => { const last = r.last_seconds != null ? r.last_seconds : r.seconds; return LC.t('reel.shell.c.runText.02', { fmtMS: fmtMS(runElapsed(r)) + '', v: (last ? LC.t('reel.shell.c.runText.01', { fmtMS: fmtMS(last) + '' }) : '') + '' }); };
  let flowRunning = [];
  const flowChip = running => { const chip = document.querySelector('#rRail [data-dr="flow"]'); if (!chip) return; chip.classList.toggle('busy', !!running.length); chip.title = running.length ? LC.t('reel.shell.c.flowChip.01', { stepName: stepName(running[0][0]) + '', fmtMS: fmtMS(runElapsed(running[0][1])) + '' }) : LC.t('reel.shell.s.flowChip.01'); };   /* 頂列「分析流程」鈕拿掉（kacha-43）：跑步驟時直欄那顆變忙碌色、title 寫哪一步 */
  setInterval(() => { document.querySelectorAll('#rFlow .fstep.running .fst, #rFlow .fgrp.running .fst').forEach(e => { if (e._run) e.textContent = (e._pre || '') + runText(e._run); }); if (flowRunning.length) flowChip(flowRunning); }, 1000);
  const STATE_TXT = (state, r) => state === 'done' ? LC.t('reel.shell.c.STATE_TXT.02', { v: (r.seconds ? LC.t('reel.shell.c.STATE_TXT.01', { round: Math.round(r.seconds) + '' }) : '') + '' }) : state === 'running' ? runText(r) : state === 'failed' ? LC.t('reel.shell.c.STATE_TXT.03', { v: (r.note ? LC.t('shared.x.colonTail', { s: String(r.note).slice(0, 50) }) : '') + '' }) : state === 'waiting' ? LC.t('reel.shell.s.STATE_TXT.01') : state === 'need_user' ? LC.t('reel.shell.s.STATE_TXT.02') : state === 'skipped' ? LC.t('reel.shell.s.STATE_TXT.03') : state === 'cancelled' ? LC.t('reel.shell.s.STATE_TXT.04') : state === 'setting' ? LC.t('reel.shell.s.STATE_TXT.05') : state === 'manual' || state === 'button' ? '' : LC.t('reel.shell.s.STATE_TXT.06');
  function stepName(id) { const s = FLOW && FLOW.steps && FLOW.steps.find(x => x.id === id); return (s && s.name) || id; }
  const liteEl = () => { const e = document.createElement('span'); e.className = 'flite'; e.append(icoEl('lite')); e.title = LC.t('tasks.simpleTip'); e.setAttribute('role', 'img'); e.setAttribute('aria-label', LC.t('tasks.simpleTip')); return e; };   /* R2：這步改用簡化分析（run_state 步驟有 simple，C4-9）＝名稱旁一顆小晶片 icon；說明放 tooltip，不佔格線 */
  async function buildFlow(rs) {
    const box = $('rFlow'); if (!FLOW) { try { FLOW = await window.APP.call('flow_info'); } catch (e) { FLOW = { error: String(e) }; } }
    if (!FLOW || FLOW.error || !Array.isArray(FLOW.steps)) { box.innerHTML = '<div class="note warn"></div>'; box.firstChild.textContent = (FLOW && FLOW.error) || LC.t('reel.shell.s.buildFlow.01'); FLOW = null; return; }
    const steps = (rs && rs.steps) || {}; const frag = document.createDocumentFragment();
    const head = document.createElement('div'); head.className = 'acts';
    /* #25（2026-11-11 作者）：平常只看群組列，逐步 ▶ 收進「進階」。autobtn（2026-12-02）：頂列〔自動排片〕在 fx1 拿掉後，「自動排片」那列自己給執行鈕（全流程分頁只有這一顆） */
    if (rs && rs.waiting) { const c = document.createElement('button'); c.className = 'btn sm'; c.textContent = LC.t('reel.shell.s.buildFlow.02'); c.title = rs.waiting.title || ''; c.onclick = () => runStep('continue', null, LC.t('reel.shell.s.buildFlow.02')); head.append(c); }
    frag.append(head);
    const nt = document.createElement('div'); nt.className = 'note'; nt.id = 'rFlowNote'; frag.append(nt);
    const G = FLOW.groups || []; const busy = Object.values(steps).some(r => r.state === 'running');
    const staleG = rs && rs.stale_from ? [...G].reverse().find(g => g.steps.includes(rs.stale_from)) : null;
    G.forEach((g, gi) => { const info = grpInfo(g, steps, rs && rs.group); const stale = staleG === g && info.state !== 'running';
      const row = document.createElement('div'); row.className = 'fgrp ' + info.state + (stale ? ' stale' : ''); row.dataset.group = g.id;
      const n = document.createElement('span'); n.className = 'fno'; n.textContent = '①②③④⑤'[gi] || String(gi + 1);
      const nm = document.createElement('span'); nm.className = 'fnm'; nm.textContent = g.name; nm.title = LC.t('reel.shell.c.buildFlow.01', { v: (g.help || '') + '', join: g.steps.map(stepName).join(LC.t('shared.x.sepList')) + '' });
      if (g.steps.some(id => (steps[id] || {}).simple)) nm.append(liteEl());
      const ss = document.createElement('span'); ss.className = 'fst'; ss.textContent = stale ? LC.t('reel.shell.s.buildFlow.03') : info.text; if (info.run) { ss._run = info.run; ss._pre = info.pre; }
      row.append(n, nm, ss);
      if (g.id === 'arrange') { row.dataset.tut = 'flow.arrange'; const b = document.createElement('button'); b.className = 'btn sm fauto'; b.dataset.tut = 'auto'; b.append(icoEl('play')); b.setAttribute('aria-label', LC.t('reel.shell.c.buildFlow.02', { name: g.name + '' })); b.title = $('bAuto').title + (busy ? LC.t('reel.shell.s.buildFlow.06') : ''); b.disabled = busy; b.onclick = () => askAuto(b); row.append(b); }   /* 走〔自動排片〕那條路（從「候選片段」重跑、有片段先確認、可復原），不是只跑這一群 */
      else { const b = document.createElement('button'); b.className = 'btn sm'; b.dataset.tut = 'flow.' + g.id; b.append(icoEl('play')); b.setAttribute('aria-label', LC.t('reel.shell.c.buildFlow.02', { name: g.name + '' })); b.title = (g.help || g.name) + (busy ? LC.t('reel.shell.s.buildFlow.06') : ''); b.disabled = busy; b.onclick = () => runStep('group', g.id, g.name); row.append(b); }
      { const auto = FLOW.steps.filter(s => !s.hidden && s.kind !== 'button'); const sub = document.createElement('span'); sub.className = 'fsub';   /* #5（W11b）：群組標出包含哪幾個小步驟；編號＋名稱跟專案設定進度條同一份 */
        sub.textContent = g.steps.map(id => { const i = auto.findIndex(s => s.id === id); return i < 0 ? '' : window.TLSHARED.fmt(SH_TX.grpStep, { n: i + 1, name: auto[i].name }); }).filter(Boolean).join(SH_TX.grpSep); sub.title = sub.textContent; row.append(sub); }
      frag.append(row); });
    const adv = document.createElement('details'); adv.className = 'fadv'; adv.id = 'rFlowAdv'; adv.open = !G.length || flowAdvOpen;
    const fail = FLOW.steps.find(s => (steps[s.id] || {}).state === 'failed'); const fsig = fail ? fail.id + (steps[fail.id].ended || '') : '';
    const newFail = fsig && fsig !== buildFlow._fail; buildFlow._fail = fsig; if (newFail) adv.open = flowAdvOpen = true;   /* 群組失敗：展開進階看是哪一步、可單獨重跑 */
    adv.ontoggle = () => { if (G.length) flowAdvOpen = adv.open; };
    const sm = document.createElement('summary'); sm.textContent = LC.t('reel.shell.s.buildFlow.07'); adv.append(sm); frag.append(adv);
    if (rs && rs.stale_from) { const w = document.createElement('div'); w.className = 'note warn'; w.textContent = LC.t('reel.shell.c.buildFlow.03', { stepName: stepName(rs.stale_from) + '' }); const b = document.createElement('button'); b.className = 'btn sm ic'; b.innerHTML = ico('refresh'); b.setAttribute('aria-label', SH_TX.rerunFrom); b.title = SH_TX.rerunFrom; b.onclick = () => runStep('from', rs.stale_from, LC.t('reel.shell.s.onclick.05')); w.append(b); adv.append(w); }
    let no = 0;
    for (const s of FLOW.steps) { const r = steps[s.id] || {}; const state = r.state || (s.kind === 'button' ? 'button' : s.kind === 'setting' ? 'setting' : s.kind === 'manual' ? 'manual' : 'pending');
      const row = document.createElement('div'); row.className = 'fstep ' + state;
      const n = document.createElement('span'); n.className = 'fno'; if (s.kind === 'button') n.append(icoEl('play')); else n.textContent = String(++no);
      const nm = document.createElement('span'); nm.className = 'fnm'; nm.textContent = s.name; nm.title = s.help || s.name; if (r.simple) nm.append(liteEl());
      const ss = document.createElement('span'); ss.className = 'fst'; ss.textContent = STATE_TXT(state, r); if (state === 'running') ss._run = r;
      row.append(n, nm, ss);
      if (s.kind !== 'setting' && s.kind !== 'manual') { const b = document.createElement('button'); b.className = 'btn sm' + (s.kind === 'button' ? ' pri' : ''); if (s.kind === 'button') b.textContent = s.button || s.name; else { b.append(icoEl('play')); b.setAttribute('aria-label', LC.t('reel.shell.c.buildFlow.04', { name: s.name + '' })); } b.title = s.locked || (s.kind === 'button' ? (s.help || '') : LC.t('reel.shell.s.buildFlow.08')); b.disabled = state === 'running' || !!s.locked; if (s.locked) { b.classList.remove('pri'); b.textContent = LC.t('reel.x.shell.019', { name: b.textContent }); } b.onclick = () => { if (s.locked) { toast(s.locked); return; } runStep('only', s.id, s.name); }; row.append(b); } else row.append(document.createElement('span'));
      adv.append(row); }
    box.replaceChildren(frag);
    if (newFail) { const e = box.querySelector('.fstep.failed'); if (e) e.scrollIntoView({ block: 'nearest' }); }
  }
  let flowAdvOpen = false;
  const RUNK = s => !['setting', 'manual', 'gap', 'check', 'button'].includes(s.kind || 'run');
  function grpInfo(g, steps, cur) {   /* 群組狀態（同編輯器 preview.html grpInfo）：執行中「1/3：亮點挑選 執行中 0:12」、失敗「失敗在：亮點挑選」、完成「完成 N 秒」 */
    const ss = g.steps.map(id => FLOW.steps.find(s => s.id === id)).filter(s => s && RUNK(s)); const n = ss.length; const R = ss.map(s => steps[s.id] || {});
    const ri = R.findIndex(r => r.state === 'running'); if (ri >= 0 && (!cur || cur === g.id)) { const pre = LC.t('reel.x.shell.020', { i: (ri + 1) + '', n: n + '', name: ss[ri].name + '' }) + ' '; return { state: 'running', run: R[ri], pre, text: pre + runText(R[ri]) }; }
    const fi = R.findIndex(r => r.state === 'failed'); if (fi >= 0) return { state: 'failed', text: LC.t('reel.shell.c.grpInfo.01', { name: (ss[fi].name) + '' }) };
    if (R.some(r => r.state === 'waiting')) return { state: 'waiting', text: LC.t('reel.shell.s.STATE_TXT.01') };
    const dn = R.filter(r => r.state === 'done' || r.state === 'skipped').length;
    if (n && dn === n) { const sec = R.reduce((a, r) => a + (Number(r.seconds) || 0), 0); return { state: 'done', text: LC.t('reel.shell.c.STATE_TXT.02', { v: (sec ? LC.t('reel.shell.c.grpInfo.02', { v: (sec < 10 ? sec.toFixed(1) : Math.round(sec)) + '' }) : '') + '' }) }; }
    return { state: 'pending', text: dn ? LC.t('reel.shell.c.grpInfo.03', { dn: dn + '', n: n + '' }) : LC.t('reel.shell.s.STATE_TXT.06') };
  }
  async function runStep(action, step, label) { let j; let est = ''; try { if (action === 'group' && window.TASKS_UI) est = await window.TASKS_UI.estimateText(step); } catch (e) {}   /* C2：按〔AI分析〕前預估總時間（一起寫在「已開始」吐司裡） */ try { j = await window.APP.call('run_step', { action, step }); } catch (e) { j = { error: String(e) }; } if (j && j.error) { toast(LC.t('shared.x.pair', { a: label + '', b: j.error + '' })); return; } toast(LC.t('reel.shell.c.runStep.01', { label: label + '', v: (est ? LC.t('reel.x.shell.021', { est: est + '' }) : '') + '' }), est ? { ms: 6000 } : undefined); pollFlow(true); }
  async function pollFlow(force) {
    clearTimeout(flowT); let rs; try { rs = await window.APP.call('run_state'); } catch (e) { rs = null; }
    const steps = (rs && rs.steps) || {}; const running = Object.entries(steps).filter(([, r]) => r.state === 'running'); const at = Date.now(); Object.values(steps).forEach(r => { if (r && typeof r === 'object') r._at = at; }); flowRunning = running;
    flowChip(running);
    $('bAuto').disabled = !!running.length; document.querySelectorAll('#rFlow .fauto').forEach(b => { b.disabled = !!running.length; });
    if (autoLive && window.REEL && window.REEL.aiStage) { if (running.length) { const id = running[0][0], k = AUTO_CHAIN.indexOf(id); window.REEL.aiStage.think({ step: stepName(id), i: k >= 0 ? k + 1 : AUTO_CHAIN.filter(x => (steps[x] || {}).state === 'done').length + 1, n: AUTO_CHAIN.length }); } else if (!keepForUndo) window.REEL.aiStage.think(null); }   /* A8 S7：分析中右欄卡片顯示「步驟名 i／n」（時間軸不動） */
    const sig = JSON.stringify(Object.entries(steps).map(([k, r]) => k + r.state + (r.started || '') + (r.seconds || '')));
    if (!$('rFlowPane').hidden && (force || sig !== pollFlow._sig)) { try { await buildFlow(rs); } catch (e) { console.warn('buildFlow', e); } }
    const note = $('rFlowNote'); if (note) note.textContent = running.length ? (running[0][1].tail ? String(running[0][1].tail).split('｜').pop().trim().slice(0, 60) : '') : rs && rs.waiting ? LC.t('reel.shell.c.pollFlow.01', { title: rs.waiting.title + '' }) : '';
    if (pollFlow._sig && sig !== pollFlow._sig && !running.length) {   /* 有一步失敗：提示寫失敗，不說「跑完」（跟訪談 pollFlow 一致，#23 走查 2026-11-13） */
      let fmsg = '', stopped = false; try { const prev = JSON.parse(pollFlow._sig); stopped = JSON.parse(sig).some(x => !prev.includes(x) && /cancelled/.test(x)); const failed = JSON.parse(sig).filter(x => !prev.includes(x) && /failed/.test(x)); if (failed.length) fmsg = LC.t('reel.shell.c.pollFlow.02', { join: failed.map(x => stepName(x.replace(/failed.*$/, ''))).join(LC.t('shared.x.sepList')) + '' }); } catch (e) {}
      pollFlow._sig = sig; if (!stopped) { toast(fmsg || LC.t('reel.shell.s.pollFlow.01'), fmsg ? { ms: 4000 } : undefined); await load(true); } }   /* C1：取消／暫停＝不是跑完，不要吐司也不要重載（正在剪的東西不能被重整掉） */
    pollFlow._sig = sig;
    flowT = setTimeout(() => pollFlow(false), running.length ? 2000 : 5000);
  }

  /* ---------- 啟動 ---------- */
  /* ---------- W11a #11 簡易模式：body.simple 收起進階項（字幕來源、字體只留 6 個樣式、變速曲線、關鍵影格、進階：聲音來源；畫面框照留）。
     跟專案設定「?」選單的簡易模式同一個 localStorage 'kiri-simple'；第一次開專案問一次（'kiri-simple-asked'），沒問過＝完整（測試環境不問）。頂列「簡單」鈕隨時切換 ---------- */
  const rawGet = k => { try { return localStorage.getItem(k); } catch (e) { return null; } }, rawSet = (k, v) => { try { localStorage.setItem(k, v); } catch (e) {} };
  const SIMPLE_RETIRED = true;   /* 0.5.85（2026-11-18 作者）：拿掉頂列「簡單」——簡易模式退役：body.simple 不再收合、第一次開也不再問；localStorage 'kiri-simple*' 保留不刪 */
  const simpleOn = () => !SIMPLE_RETIRED && rawGet('kiri-simple-asked') === '1' && rawGet('kiri-simple') !== '0';
  let modeAsk = false;
  function applySimple() { const on = simpleOn(); document.body.classList.toggle('simple', on); const b = $('bSimple'); if (b) b.setAttribute('aria-pressed', String(on)); emit('simple', on); }
  function setSimple(on) { rawSet('kiri-simple-asked', '1'); rawSet('kiri-simple', on ? '1' : '0'); applySimple(); }
  store.simple = () => simpleOn(); store.setSimple = on => setSimple(on);
  addEventListener('storage', e => { if (e.key === 'kiri-simple' || e.key === 'kiri-simple-asked') applySimple(); });   /* 專案設定那邊切了，這裡跟著 */
  async function askMode() {
    if (SIMPLE_RETIRED || rawGet('kiri-simple-asked') === '1' || MOCK) return; let test = false; try { test = !!(await window.APP.call('env_test')).test; } catch (e) {} if (test) return;
    const d = document.createElement('div'); d.className = 'pop modeask'; d.setAttribute('role', 'dialog'); d.setAttribute('aria-modal', 'true'); d.setAttribute('aria-labelledby', 'maT');
    d.innerHTML = window.ReelAskHtml({ title: tx('modeAskTitle'), lead: tx('modeAskBody'), note: tx('modeAskNote'), no: tx('modeFull'), go: tx('modeSimple'), noAttr: ' data-m="full"', goAttr: ' data-m="simple"' }); d.querySelector('b').id = 'maT';
    document.body.append(d); modeAsk = true; window.APP.call('monitor_rect', { w: 0, h: 0 }).catch(() => {});   /* mpv 永遠在網頁之上：問的時候先藏監視器 */
    const done = on => { setSimple(on); d.remove(); modeAsk = false; if (!overlayOn && !keysCover && lastRect) window.APP.call('monitor_rect', lastRect).catch(() => {}); };
    for (const b of d.querySelectorAll('[data-m]')) b.onclick = () => done(b.dataset.m === 'simple');
    d.addEventListener('keydown', e => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); done(false); } });
    d.querySelector('.pri').focus();
  }
  async function start() {
    applySimple(); { const b = $('bSimple'); if (b) { b.textContent = tx('modeSimple'); b.title = tx('simpleBtnTip'); } if (b) b.onclick = () => { setSimple(!simpleOn()); toast(tx(simpleOn() ? 'simpleOnToast' : 'simpleOffToast')); }; }
    if (MOCK) { $('rHint').hidden = false; document.documentElement.style.setProperty('--hint-h', '24px'); $('rMock').hidden = false; $('rMock').title = LC.t('reel.shell.s.start.01'); }
    autoPanels();
    try { const v = MOCK ? { pref: /[?&]vlay=1/.test(location.search) ? 'vert' : /[?&]vlay=0/.test(location.search) ? 'std' : '', ai: /[?&]vai=1/.test(location.search), aiW: 420 } : await window.APP.call('vlay_get', {}); if (v && !v.error) vlSet(v); } catch (e) {}   /* vlayout：這個專案記住的版面、AI 開著沒、AI 寬、頂列合併 */
    try { setTheme(await window.APP.call('theme_get')); } catch (e) { setTheme('dark'); }
    try { document.documentElement.dataset.skin = (await window.APP.call('skin_get')) ? 'winamp' : ''; } catch (e) {}
    await load(false);
    pollFlow(false); askMode();
  }
  /* AI 回合重播（2026-11-05，desktop/ai_replay.js）：片段選起來（時間軸點亮＋屬性面板顯示）、播放頭移到片段開頭；步驟類切到流程分頁 */
  window.__aiAct = async (a, ms) => {
    const L = a.items || [a];
    if (a.kind === 'reel') { const ids = L.map(x => x.id).filter(id => id != null && store.clip(id)); if (!ids.length) return { miss: true }; const id = ids[0]; let t = 0; for (const c of store.story) { if (c.id === id) break; t += Math.max(0, ((Number(c.out_s) || 0) - (Number(c.in_s) || 0)) / (Number(c.speed) || 1)); } store.select('story', id); store.setTime(t); return { ok: true, t }; }
    if (a.kind === 'step') { setDrawer('flow'); return { ok: true }; }
    if (a.kind === 'note' && a.reel) { store.select(null); return { ok: true }; }   /* 短片設定（整支影片）：右欄沒選取＝整支影片卡片 */
    return { skip: true };
  };
  /* 演出模式（2026-11-07 作者：重播像回歸測試在操作軟體；跟訪談共用 tlshared.js 的假游標）：reel.select＝游標滑到故事時間軸上那一段、按下，再照 __aiAct 選起來；
     reel.slip（只有 in_s／out_s 同步變動）＝游標雙擊片段→ghost 出現→左右滑一下→回原位→Esc（沒動不寫紀錄）；
     其他（focus：移除的片段、短片設定）照舊 __aiAct。頁面已是最終狀態，不寫檔 */
  window.__aiDemo = async (it, ms) => {
    ms = Math.max(400, Number(ms) || 1200); it = it || {}; const TS = window.TLSHARED, TL = window.ReelTimeline, inst = TL && TL.inst ? TL.inst() : null;
    if ((it.cmd !== 'reel.select' && it.cmd !== 'reel.slip') || !TS || !TS.fakeCursor || !inst) return window.__aiAct(it, ms);
    const id = (it.args || {}).id, o = (inst.layout() || []).find(x => x.id === id), cv = inst.el && inst.el.querySelector('canvas'), row = (inst.rows() || []).find(r => r.kind === 'v');
    if (!o || !cv || !row) return window.__aiAct(it, ms);
    const b = cv.getBoundingClientRect(), x = Math.max(b.left + inst.HEAD_W + 8, Math.min(b.right - 8, b.left + inst.X(o.t + Math.min(o.d / 2, 1)))), y = b.top + row.y + row.h / 2;
    const g = TS.demoGen(), cur = TS.fakeCursor(); await cur.glideTo(x, y, ms * 0.4); if (!TS.demoLive(g)) return { skip: true };
    if (it.cmd === 'reel.slip' && inst.slip) {
      await cur.press(); await cur.press(); const r = await window.__aiAct(it, ms); if (!TS.demoLive(g)) return { skip: true };
      if (!inst.slip.enter(id)) return Object.assign({ demo: true }, r); TS.demoOnEnd(() => inst.slip.end(true));
      const st0 = inst.slip.state(), fr = (store.data && store.data.target && store.data.target.fps) || 30, k = Math.max(3, Math.round(fr / 2)), dx = Math.min(60, Math.max(20, k / fr * inst.view.z));   /* 往右滑＝素材條往右（入點往前），再回原位：最終狀態不變 */
      await TS.demoSleep(ms * 0.1, g); await cur.glideTo(x + dx, y, ms * 0.15); if (TS.demoLive(g)) inst.slip.step(-k); await cur.glideTo(x, y, ms * 0.15); if (TS.demoLive(g) && st0) inst.slip.set(st0.cur.in_s);
      await TS.demoSleep(ms * 0.1, g); inst.slip.end(); return Object.assign({ demo: true, slip: true }, r);
    }
    await cur.press(); const r = await window.__aiAct(it, ms); await TS.demoSleep(ms * 0.2, g); return Object.assign({ demo: true }, r);
  };
  { const a0 = window.__aiAct; window.__aiAct = async (...x) => { AIQ++; try { return await a0(...x); } finally { AIQ--; SELQ_T = Date.now(); } }; }   /* tb12：AI 重播演出的選取不觸發跳類 */
  window.__aiEnd = () => { if (window.TLSHARED && window.TLSHARED.demoEnd) window.TLSHARED.demoEnd(); store.run('trim.peek', null, null); };
  /* 教學指向（tutor，tlshared.js TUTOR）：`clip:<n>`（第 n 段，1 起算）／`clip:<片段 id>`＝故事時間軸 V1 上那一段的畫面矩形（只算看得到的部分）；`clip:count`＝段數 */
  window.__tutFind = t => {
    const m = /^clip:(.+)$/.exec(String(t || '')); if (!m) return null; const TL = window.ReelTimeline, inst = TL && TL.inst ? TL.inst() : null; if (!inst) return null;
    const L = inst.layout() || []; if (m[1] === 'count') return L.length;
    const o = /^\d+$/.test(m[1]) ? L[Number(m[1]) - 1] : L.find(x => x.id === m[1]), cv = inst.el && inst.el.querySelector('canvas'), row = (inst.rows() || []).find(r => r.kind === 'v'); if (!o || !cv || !row) return null;
    const b = cv.getBoundingClientRect(), x0 = Math.max(b.left + inst.HEAD_W, b.left + inst.X(o.t)), x1 = Math.min(b.right, b.left + inst.X(o.t + o.d));
    return { rect: { x: x0, y: b.top + row.y, w: Math.max(4, x1 - x0), h: row.h, visible: x1 > x0 && b.width > 0 } };
  };   /* rules.md：重播不留 peek（演出 slip 由 demoEnd 收） */

  /* ---------- A8 S5：AI 邊做邊演的舞台控制器（knowledge/設計_AI排片動畫_A8.md §2、§4.1、§5） ----------
     資料先落地、動畫後畫：呼叫 feed(ops, { before }) 時 store.story 已經是最終故事（檔案也已寫好），舞台只拿 op 一步步把「before → 最終」畫出來。
     時間軸改畫 stage 的故事（timeline.js stageOv）：每一步落地那一格重畫本體一次，飛行／讓位／閃框畫在覆蓋層。skip／stop／例外 → 全部直接到位，資料不動。
     feed 回 false＝沒演（減少動畫、頁面看不到、時間軸／舞台不可用）：呼叫端什麼都不用做（畫面本來就是最終狀態）。 */
  const AIS = (() => {
    const TLI = () => { const T = window.ReelTimeline; return T && T.inst ? T.inst() : null; }, TSH = () => window.TLSHARED, AIR = () => window.AIReplay;
    let list = null, on = false, gen = 0, lastSeek = 0, fin = null, wired = false, curP = null;
    const LIVE = { syncs: 0, ops: 0, played: 0, error: '' };   /* 一回合（lock(true)～lock(false)）的累計：主程序 aiLiveEnd 用它判斷要不要退回事後重播 */
    const ST = { on: false, phase: 'doing', i: 0, n: 0, why: '', speed: 1 }; let emT = 0, clrT = 0;   /* 右欄「正在做」卡片的狀態（主程序轉給 side.html；沒有橋接＝靜默） */
    const emitNow = () => { clearTimeout(emT); emT = 0; try { const B = window.APP; if (B && B.call) { const p = B.call('ai_stage_state', Object.assign({}, ST)); if (p && p.catch) p.catch(() => {}); } } catch (e) {} };
    const emit = () => { if (!emT) emT = setTimeout(emitNow, 60); };   /* 大批 settle 時合併成一次 */
    const setSt = o => { if (o.phase || o.on) clearTimeout(clrT); Object.assign(ST, o); emit(); };   /* 新階段才取消「3 秒後收起」；只改速度／計數不動它 */
    const reduced = () => !!(window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches) || document.hidden;
    const why = (op, l) => { const R = AIR(); return R ? R.whyText(op, (k, a) => LC.t(k, a), { story: l || store.story }) : ''; };
    function seekTo(op, c) {   // 監視器跳到這段（節流：兩次至少 400ms，2× 時 600ms；追趕模式不 seek；使用者正在播放時完全不 seek）
      const TS = TSH(), MON = window.ReelMonitor, TL = TLI(); if (!MON || !MON.seek || !TL || (store.view && store.view.playing) || (c && c.n > 6)) return;
      const now = performance.now(), gap = TS.STAGE.speed() >= 2 ? 600 : 400; if (now - lastSeek < gap) return;
      const t = TL.stage.time(op.id, store.story); if (t == null) return; lastSeek = now; try { MON.seek(t); } catch (e) {}
    }
    const setL = (TL, l, hide) => { const t0 = performance.now(); TL.stage.set(l, hide); try { TSH().STAGE.noteDraw(performance.now() - t0); } catch (e) {} };   /* 落地那一格：時間軸本體重畫一次，量時間 */
    const HND = {
      settle(op) { const TL = TLI(); if (!TL || list == null) return; list = AIR().applyOps(list, [op]); setL(TL, list, []); ST.i = Math.min(ST.n, ST.i + 1); emit(); },
      cancel() { gen++; },
      async play(op, c) {
        const TL = TLI(), TS = TSH(), my = gen; if (!TL || list == null) return;
        const before = list, after = AIR().applyOps(before, [op]); list = after; const STG = TL.stage;
        setL(TL, after, op.op === 'add' || op.op === 'move' ? [op.id] : []);
        const t = STG.time(op.id, after); if (t != null) STG.follow(t);
        const cur = TS.fakeCursor(), o = { from: null };
        if (op.op === 'add' && op.from !== null) { const mid = op.after && op.after.clip && op.after.clip.media, bin = mid != null && document.querySelector('.rb-c[data-id="' + mid + '"], .rb-l[data-id="' + mid + '"]'), cvb = TL.el.querySelector('canvas').getBoundingClientRect();
          if (bin) { const b = bin.getBoundingClientRect(); if (b.width > 0 && b.right > 0 && b.left < innerWidth) o.from = [b.left + b.width / 2 - cvb.left, b.top + b.height / 2 - cvb.top]; } }
        setSt({ phase: 'doing', i: Math.min(ST.n, ST.i + 1), why: why(op, after), speed: TS.STAGE.speed() });
        const r0 = STG.rect(op.id, after); if (r0) { const p0 = STG.client(o.from ? o.from[0] : r0.x + 10, o.from ? o.from[1] : r0.y - 38); cur.say(why(op, after), p0[0], p0[1]); }
        let px = null, py = null; const dur = c && c.ms || 500;
        await TS.STAGE.tween(dur, u => { if (my !== gen) return; STG.drawOp(op, before, after, u, o); if (o.pos) { const q = STG.client(o.pos[0], o.pos[1]); if (px == null) { px = cur.pos.x; py = cur.pos.y; } const k = u >= 1 ? 1 : 0.4; px += (q[0] - px) * k; py += (q[1] - py) * k; cur.moveTo(px, py); } }, { alive: () => my === gen });
        if (my !== gen) return; setL(TL, after, []); STG.clear(); seekTo(op, c);
      },
      async fail(op, c) { const TS = TSH(), cur = TS.fakeCursor(); setSt({ phase: 'failed', why: String(op.failed || '') }); cur.say(LC.t('aistage.card.failed', { why: String(op.failed || '') }), cur.pos.x, cur.pos.y); await new Promise(r => setTimeout(r, Math.min(1500, c && c.ms * 2 || 900))); },
      drain() { end(); },
    };
    function end() {
      const TL = TLI(), TS = TSH(); const was = on; on = false; list = null; gen++;
      try { if (TL && TL.stage) TL.stage.end(); } catch (e) {} try { if (TS) { const c = TS.fakeCursor(); c.say(''); c.hide(); } } catch (e) {}
      if (was) { let rep = null; try { rep = TS.STAGE.flush(); if (rep && rep.error) LIVE.error = String(rep.error); if (rep) LIVE.ops += rep.ops || 0; } catch (e) {} setSt({ on: true, phase: ST.phase === 'failed' ? 'failed' : 'done', i: ST.n, why: '' }); emitNow(); clrT = setTimeout(() => { Object.assign(ST, { on: false }); emitNow(); }, 3000); const f = fin; fin = null; if (f) f(rep || true); }
    }
    function wire() { if (wired) return; wired = true; const H = TSH().STAGE.handlers; Object.assign(H, HND); }
    document.addEventListener('keydown', e => { if (on && e.key === 'Escape' && !e.defaultPrevented && !document.querySelector('.ctx:not([hidden]), .pop:not([hidden])')) { const t = e.target; if (t && /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName) || (t && t.isContentEditable)) return; e.preventDefault(); skip(); } }, true);
    function skip() { if (!on) return false; TSH().STAGE.skip(); return true; }
    function feed(ops, o) {
      o = o || {}; const TL = TLI(), TS = TSH(), R = AIR(); if (!TL || !TL.stage || !TS || !TS.STAGE || !R || !ops || !ops.length) return false;
      if (reduced() || !(TL.el.querySelector('canvas').clientWidth > 0)) return false;
      wire(); if (!on) { if (!o.before) return false; list = clone(o.before); on = true; gen++; TL.stage.begin(list); TS.STAGE.beginTurn(); if (o.speed) TS.STAGE.setSpeed(o.speed); setSt({ on: true, phase: 'doing', i: 0, n: 0, why: '', speed: TS.STAGE.speed() }); }
      setSt({ n: ST.n + ops.length });
      const p = new Promise(res => { const f0 = fin; fin = v => { if (f0) f0(v); res(v); }; });
      TS.STAGE.pushBatch(ops.map(x => Object.assign({}, x))); return p;
    }
    /* 沒有 op 可演的時候（AI 在想、自動排片分析中）：卡片顯示「想一下…＋最後一句」或「步驟名 i／n」；text＝null 收起 */
    function think(o) { o = o || {}; if (!o.text && !o.step) { if (!on && ST.on && (ST.phase === 'think' || ST.phase === 'phase')) { Object.assign(ST, { on: false }); emitNow(); } return; } setSt(o.step ? { on: true, phase: 'phase', step: o.step, i: o.i || 0, n: o.n || 0, text: '' } : { on: true, phase: 'think', text: String(o.text || '').slice(0, 60), i: 0, n: 0 }); }
    document.addEventListener('keydown', e => { if (!(ST.on || on) || !(MAC ? e.metaKey : e.ctrlKey) || e.key !== '.') return; e.preventDefault(); try { window.APP.call('ai_stage_ctl', { act: 'stop' }); } catch (x) {} }, true);   /* ⌘.（Win：Ctrl+.）＝停 */
    /* ---- 主程序（aiTool／aiStart／aiLiveEnd）呼叫 ---- */
    async function sync(o) {   // AI 剛存檔：重讀檔案（資料先落地）→ 比對前後故事 → op 串流演出；不等演完才回（hook 不能等）
      o = o || {}; const R = AIR(); if (!R) return { error: 'AIReplay 沒載入' }; LIVE.syncs++;
      const before = clone(store.story); suppressLoadUndo = true; try { await load(true); } catch (e) { LIVE.error = String(e && e.message || e); return { error: LIVE.error }; } finally { suppressLoadUndo = false; }
      let ops; try { ops = R.storyDiff(before, store.story, { src: 'ai', turn: o.turn || null, why: o.why || '', from: 'bin' }); } catch (e) { LIVE.error = String(e && e.message || e); return { error: LIVE.error }; }
      if (!ops.length) return { ok: true, ops: 0, played: 0 };
      let played = 0; try { const p = feed(ops, { before }); if (p) { played = ops.length; p.catch && p.catch(() => {}); } } catch (e) { LIVE.error = String(e && e.message || e); return { error: LIVE.error }; }
      LIVE.played += played; return { ok: true, ops: ops.length, played };
    }
    /* aianim（2026-12-03 作者：AI 回合結束的操作動畫「像跑回歸測試」）：主程序 aiAnim 呼叫。o.stories＝回合中每次存檔後的故事（主程序快照串；可沒有），o.whys＝每段一句話。
       先把時間軸凍在「回合開始的故事」（TL.stage.begin，畫面不會閃到最終結果）→ 重讀檔案（資料＝AI 的最終結果，照舊進復原堆疊）→ animScript 排成逐步腳本（多段存檔依序、新片段先粗剪落下再修剪）→ pace 排時長 → 舞台演；
       o.wait＝演完才回（回 { ok, ops, played, total }）。跳過／停止／例外＝全部直接到位；時間軸最後一定回到 store.story（= 檔案）。 */
    async function replay(o) {
      o = o || {}; const R = AIR(), TL = TLI(); if (!R) return { error: 'AIReplay 沒載入' };
      for (let i = 0; i < 40 && document.hidden; i++) await new Promise(r => setTimeout(r, 50));   /* 剛從專案設定切回來：等頁面真的看得到（看不到＝舞台直接到位） */
      const before = clone(store.story); let froze = false; if (TL && TL.stage && !on && !reduced()) { try { TL.stage.begin(before); froze = true; } catch (e) {} }
      try { await load(true); } catch (e) { if (froze) TL.stage.end(); return { error: String(e && e.message || e) }; }
      const mids = (o.stories || []).map(x => x && x.story ? x.story : x).filter(Array.isArray), fin = clone(store.story);   /* 中間的存檔：跟前一段一樣、或已經等於最終的不另成一段 */
      const chain = [before]; for (const m of mids) { const last = chain[chain.length - 1]; if (!R.deq(last, m) && !R.deq(m, fin)) chain.push(m); } chain.push(fin);
      let ops = []; try { ops = R.animScript(chain, { src: 'ai', turn: o.turn || null, whys: o.whys, why: o.why || '' }); } catch (e) { if (froze) TL.stage.end(); return { error: String(e && e.message || e) }; }
      if (!ops.length) { if (froze) TL.stage.end(); return { ok: true, ops: 0, played: 0 }; }
      const pc = R.pace(ops, { min: o.min, max: o.max });
      let p = null; try { p = feed(pc.ops, { before, speed: o.speed }); } catch (e) { LIVE.error = String(e && e.message || e); }
      if (!p) { if (froze) TL.stage.end(); return { ok: true, ops: ops.length, played: 0 }; }
      LIVE.played += ops.length; if (o.wait) { try { await p; } catch (e) {} } return { ok: true, ops: ops.length, played: pc.shown, total: pc.total };
    }
    function fail(text) {   // 這一步沒做成（reel_edit 驗證失敗）：不落地、右欄卡片＋游標旁紅字一行，後面照常
      const op = { seq: 0, src: 'ai', op: 'add', id: '*', failed: String(text || '') };
      if (on) { TSH().STAGE.push(op); return true; } const TL = TLI(); if (!TL || !TL.stage) return false;
      const p = feed([op], { before: clone(store.story) }); if (p && p.catch) p.catch(() => {}); return !!p;
    }
    function lock(v) { AI_LOCK = !!v; document.body.classList.toggle('ai-live-lock', AI_LOCK); if (AI_LOCK) { LIVE.syncs = 0; LIVE.ops = 0; LIVE.played = 0; LIVE.error = ''; } else if (aiLockEl) aiLockEl.style.display = 'none'; return AI_LOCK; }
    function liveReport() { let rep = null; try { rep = TSH().STAGE.report(); } catch (e) {} return { error: LIVE.error || (rep && rep.error) || '', syncs: LIVE.syncs, ops: LIVE.ops, played: LIVE.played, active: on, locked: AI_LOCK }; }
    return { feed, think, sync, replay, fail, lock, liveReport, skip, locked: () => AI_LOCK, lockTip: () => aiLockTip(), stop: () => { if (!on) return false; TSH().STAGE.stop(); return true; }, active: () => on, speed: v => { const r = TSH().STAGE.setSpeed(v); if (ST.on) setSt({ speed: r }); else ST.speed = r; return r; }, report: () => TSH().STAGE.report(), state: () => Object.assign({}, ST) };
  })();
  /* ---------- 直式剪輯版面（vlayout，2026-11-18 作者；示意圖 _build/ref/mock）：body.vlay＝監視器最左整高、右上分頁面板（＋AI 開著時右邊縮小的 AI）、右下時間軸。
     VL.pref＝這個專案記住的選擇（'std'｜'vert'｜''＝沒選過：比例 9:16 就用直式）；外殼（main.js）記在 S.vlay，vlay_get／vlay_set 讀寫。
     AI 開著時右上最右一塊（#rAiSlot）留空，外殼把 AI 右欄（termView）放到這塊的位置（vlay_state 回報矩形）；寬度＝外殼 S.side_w（兩個版面同一個值，拖分隔線 side_w 改）。
     VL.merged＝頂列併進專案設定的全域列（外殼 REEL.vlay({merged:true})）：#rBar 藏起來，內容鏡像給全域列（reel_bar），點擊回傳 REEL.barClick ---------- */
  const VL_TX = {
    tabInsp: LC.t('reel.shell.vl.tabInsp'),                             // 直式版面右上分頁「功能」（≤6 字）
    inspHead: LC.t('reel.shell.vl.inspHead'),                            // AI 收起時右邊那欄的標題（≤6 字）
    splitW: LC.t('reel.shell.vl.splitW'),          // 分隔線（左右）滑過說明
    splitH: LC.t('reel.shell.vl.splitH'),          // 分隔線（上下）滑過說明
    toStd: LC.t('reel.shell.vl.toStd'),                         // 吐司：切到標準版面（≤12 字）
    toVert: LC.t('reel.shell.vl.toVert'),                    // 吐司：切到直式剪輯（≤12 字）
  };
  const VL = { pref: '', on: false, ai: false, aiW: 420, vt: 'bin', merged: false, key: '' };
  const vlTall = () => { const T = store.data && store.data.target; return !!(T && T.w > 0 && T.h > 0 && T.h / T.w > 1.5); };   /* 9:16（h/w 1.78）；4:5、1:1、16:9 不算 */
  const vlLand = () => { const T = store.data && store.data.target; return !!(T && T.w > T.h); };   /* H1：橫式成片沒有直式版面（監視器滿高度那套是給 9:16 的） */
  const vlEff = () => !vlLand() && (VL.pref === 'vert' || (VL.pref !== 'std' && vlTall()));
  const cssSet = (k, v) => document.documentElement.style.setProperty(k, v);
  function vlTabs() {   /* tb12：直式分頁列＝分類鈕（拿掉「功能」分頁；名稱與滑過說明換成分類表的，標準版面還原） */
    const rail = $('rRail');
    for (const b of rail.querySelectorAll('.r-ri[data-cat]')) { const sp = b.querySelector('span'); if (!sp) continue; if (b.dataset.n0 == null) { b.dataset.n0 = sp.textContent; b.dataset.tt0 = b.title || ''; }
      const c = b.dataset.cat; if (VL.on) { sp.textContent = catName(c); b.dataset.t0 = catTip(c); b.setAttribute('aria-label', catName(c)); } else { sp.textContent = b.dataset.n0; b.title = b.dataset.tt0; if (b.dataset.n0) b.setAttribute('aria-label', b.dataset.n0); } }
    { const pb = rail.querySelector('[data-dr="plugin"]'); if (pb) pb.hidden = !(VL.on ? plugOn() : FEATS.plugin); }
    railPress(); catHd();
  }
  function vlTab(n) { if (!VL.on) return; if (n === 'insp') { faceSet('adj'); return; } if (CATS[n] && !DRAWERS.includes(n)) { catPress(n); return; } setDrawer(n, true); vlApply(); }   /* tb12 墊片：舊分頁名照用 */
  const vlMonMin = () => Math.max(240, (window.ReelMonitor && window.ReelMonitor.minW ? window.ReelMonitor.minW() : 0) || 0);   /* 2026-11-18 作者回報：監視器欄最窄＝播控列最少要的寬度與 240 取大，拖不到更窄 */
  const vlAiEff = () => Math.max(280, Math.min(VL.aiW, innerWidth - Math.max(vlMonMin(), cssPx('--vmon-w', 400)) - 340));   /* narrow0：AI 欄寬上限＝視窗寬 − 監視器欄 − 340（中間欄至少留 340；選單的 760／900 在筆電上實際變窄一點，記住的值 VL.aiW 不改） */
  const vlMonMax = () => Math.max(vlMonMin(), innerWidth - (VL.ai ? vlAiEff() + 300 : 520));   /* A4：監視器欄上限要扣掉 AI 欄寬（AI 開著時中間欄至少留 300，跟 AI 分隔線的上限同一個算法）；原本只扣 520 → AI 開 600 時拉到最大，中間欄＝負數，分隔線拉回不到原位、AI 分隔線被擠到 280 動不了 */
  function vlMonW() {   /* 監視器欄寬：沒拖過＝9:16 用滿高度（量監視器區塊與畫面框外的高度差：片段標籤＋播控列） */
    if (!VL.on) return; const u = +lsGet('vlay.monw'); let w;
    if (u > 0) w = u; else { const mon = $('rMon'), wrap = mon.querySelector('.rm-monwrap'), hh = mon.clientHeight, extra = wrap && wrap.clientHeight > 40 ? hh - wrap.clientHeight : 80; w = Math.round((hh - extra - 38) * 9 / 16) + 24; }
    w = Math.max(vlMonMin(), Math.min(w, vlMonMax())); const was = cssPx('--vmon-w', 0); cssSet('--vmon-w', w + 'px'); return Math.abs(was - w) > 0.5;
  }
  function vlTlH() { const u = +lsGet('vlay.tlh'); cssSet('--vtl-h', Math.max(140, Math.min(u > 0 ? u : Math.round(innerHeight * 0.42), innerHeight - 220)) + 'px'); }
  function vlInspW() { const u = +lsGet('vlay.inspw'); cssSet('--vinsp-w', (u > 0 ? Math.max(280, Math.min(u, innerWidth - cssPx('--vmon-w', 400) - 280)) + 'px' : 'minmax(0, 1fr)')); }
  function vlApply() {
    const on = vlEff(), ch = on !== VL.on, b = document.body; VL.on = on;
    if (on && VL.ai && VL.face === 'adj') { VL.vt = 'insp'; VL.cat = VL.acat; } else if (on) { if (VL.ai) VL.face = 'lib'; if (VL.vt === 'insp') VL.vt = drawer || 'bin'; if (drawer && DR2CAT[drawer]) VL.cat = DR2CAT[drawer]; }   /* tb12：AI 開關切換＝左半的庫、右半的類都留著 */
    b.classList.toggle('vlay', on); b.classList.toggle('vai', on && VL.ai); b.classList.toggle('vt-insp', on && VL.ai && VL.vt === 'insp');
    cssSet('--vai-w', (on && VL.ai ? vlAiEff() : 0) + 'px');
    if (on) { b.classList.remove('insp-closed'); vlTabs(); if (!drawer || drawer === 'overlay') { const d0 = VL.vt === 'overlay' || lsGet('vlay.dr') === 'overlay' ? 'bin' : null; applyDrawer(d0 || (DRAWERS.includes(VL.vt) ? VL.vt : (DRAWERS.includes(lsGet('vlay.dr')) ? lsGet('vlay.dr') : 'bin'))); if (DR2CAT[drawer] && VL.face !== 'adj') VL.cat = DR2CAT[drawer]; } vlTlH(); vlMonW(); vlInspW();   /* 先算監視器欄寬再夾右欄：右欄上限＝視窗寬－監視器欄－280，順序反了會用舊欄寬夾、監視器變寬後右欄超出上限（拖分隔線回不到原位，G7） */ requestAnimationFrame(() => { if (vlMonW()) layoutChanged(); }); }
    else { vlTabs(); if (ch) autoPanels(); }
    if (ch || VL.icat !== (on ? VL.acat : null)) { VL.icat = on ? VL.acat : null; inspCat(); }   /* 直式＝檢查器照右半那一類過濾；標準＝不過濾（外觀不變） */
    if (on) catNote();
    layoutChanged(); vlReport(); vlRailFit();
  }
  let vrT = 0;
  function vlRailFit() {   /* audit88 A4：分頁列放不下（AI 欄擠窄）＝沒選中的分頁只留 icon（title／aria-label 保留）；量測延後一幀（避免 ResizeObserver loop 警告） */
    if (vrT) return; vrT = requestAnimationFrame(() => { vrT = 0; const r = $('rRail'), b = document.body; if (!r) return;
      for (const x of r.querySelectorAll('.r-ri')) if (!x.getAttribute('aria-label')) { const n = (x.textContent || '').trim(); if (n) x.setAttribute('aria-label', n); }
      b.classList.remove('vrail-ico'); if (VL.on && r.scrollWidth > r.clientWidth + 1) b.classList.add('vrail-ico'); railEdge(); railReveal(); });
  }
  /* narrow0（計畫_窄欄版面 第 0 期）：放不下也不能無聲消失——邊緣淡出提示「還有」（data-edge＝s 前面／e 後面／se 兩邊）、選中的鈕自動捲進畫面、滑鼠滾輪直式＝橫向捲 */
  function railEdge() {
    const r = $('rRail'); if (!r) return; const h = VL.on, pos = h ? r.scrollLeft : r.scrollTop, max = (h ? r.scrollWidth - r.clientWidth : r.scrollHeight - r.clientHeight);
    const e = max > 1 ? (pos > 1 ? 's' : '') + (pos < max - 1 ? 'e' : '') : ''; if (e) r.dataset.edge = e; else delete r.dataset.edge;
  }
  function railReveal() {   /* 只動直欄自己的捲動，不用 scrollIntoView（會連外層一起捲） */
    const r = $('rRail'), b = r && r.querySelector('.r-ri[aria-pressed="true"]'); if (!b || !b.offsetWidth) return; const h = VL.on, m = 22;
    const a = h ? b.offsetLeft : b.offsetTop, z = a + (h ? b.offsetWidth : b.offsetHeight), v = h ? r.clientWidth : r.clientHeight, p = h ? r.scrollLeft : r.scrollTop;
    const to = a - m < p ? a - m : z + m > p + v ? z + m - v : p; if (Math.abs(to - p) < 1) return; if (h) r.scrollLeft = Math.max(0, to); else r.scrollTop = Math.max(0, to);
  }
  { const r = $('rRail'); if (r) { r.addEventListener('scroll', railEdge, { passive: true });
    r.addEventListener('wheel', ev => { if (!VL.on || r.scrollWidth <= r.clientWidth + 1 || Math.abs(ev.deltaY) <= Math.abs(ev.deltaX)) return; ev.preventDefault(); r.scrollLeft += ev.deltaY; }, { passive: false }); } }
  window.addEventListener('resize', vlRailFit);
  function vlReport() {   /* 告訴外殼：直式開沒開、AI 那塊的矩形（頁面座標）；沒變不送 */
    const s = $('rAiSlot'); let r = null;
    if (VL.on && VL.ai && s && !document.body.classList.contains('vfocus')) { const q = s.getBoundingClientRect(); if (q.width > 20 && q.height > 20) r = { x: Math.round(q.left), y: Math.round(q.top), w: Math.round(q.width), h: Math.round(q.height) }; }
    const a = { on: VL.on, ai: r }, k = JSON.stringify(a); if (k === VL.key) return; VL.key = k;
    if (window.APP && !MOCK) Promise.resolve(window.APP.call('vlay_state', a)).catch(() => {});
  }
  function vlSet(o) {   /* 外殼推送：{pref, ai, aiW, merged}（只帶有變的鍵） */
    o = o || {}; if ('pref' in o) VL.pref = o.pref === 'vert' || o.pref === 'std' ? o.pref : ''; if ('ai' in o) VL.ai = !!o.ai; if (o.aiW > 0) VL.aiW = Math.round(o.aiW);
    if ('merged' in o) barMerge(!!o.merged);
    vlApply(); return { on: VL.on, pref: VL.pref, ai: VL.ai, aiW: VL.aiW, merged: VL.merged };
  }
  function vlChoose(m) {   /* 版面選單／⌘⌥1／⌘⌥2：記住這個專案的選擇（外殼存） */
    if (m === 'vert' && vlLand()) { toast(LC.t('reel.orient.noVert')); return false; }
    VL.pref = m === 'vert' ? 'vert' : 'std'; vlApply(); toast(VL.pref === 'vert' ? VL_TX.toVert : VL_TX.toStd);
    if (window.APP && !MOCK) Promise.resolve(window.APP.call('vlay_set', { mode: VL.pref })).catch(() => {});
    return true;
  }
  /* 分隔線：拖曳＝改寬／高（記在這台電腦；AI 寬度交給外殼記 S.side_w），雙擊回預設 */
  function vlSplit(id, dir, area, get, set, reset, cls) {
    const e = document.createElement('div'); e.id = id; e.className = 'r-vsp ' + dir + (cls ? ' ' + cls : ''); e.title = dir === 'h' ? VL_TX.splitW : VL_TX.splitH; e.style.gridArea = area; $('rWrap').append(e);
    let s = null;
    e.addEventListener('pointerdown', ev => { if (ev.button !== 0) return; ev.preventDefault(); e.setPointerCapture(ev.pointerId); s = { x: ev.clientX, y: ev.clientY, v: get() }; e.classList.add('on'); });
    e.addEventListener('pointermove', ev => { if (!s) return; set(s.v, ev.clientX - s.x, ev.clientY - s.y, false); });
    const up = ev => { if (!s) return; set(s.v, ev.clientX - s.x, ev.clientY - s.y, true); s = null; e.classList.remove('on'); };
    e.addEventListener('pointerup', up); e.addEventListener('pointercancel', up);
    e.addEventListener('dblclick', () => { reset(); layoutChanged(); });
  }
  vlSplit('rVsMon', 'h', '2 / 1 / -1 / 2', () => cssPx('--vmon-w', 400), (v, dx, dy, fin) => { const w = Math.max(vlMonMin(), Math.min(v + dx, vlMonMax())); cssSet('--vmon-w', w + 'px'); if (fin) lsSet('vlay.monw', String(Math.round(w))); layoutChanged(); }, () => { try { localStorage.removeItem('reel.vlay.monw'); } catch (e) {} vlMonW(); });
  vlSplit('rVsTl', 'v', '4 / 2 / 5 / -1', () => cssPx('--vtl-h', 300), (v, dx, dy, fin) => { const hh = Math.max(140, Math.min(v - dy, innerHeight - 220)); cssSet('--vtl-h', hh + 'px'); if (fin) lsSet('vlay.tlh', String(Math.round(hh))); layoutChanged(); }, () => { try { localStorage.removeItem('reel.vlay.tlh'); } catch (e) {} vlTlH(); });
  vlSplit('rVsIn', 'h', '3 / 3 / 4 / 4', () => $('rInsp').getBoundingClientRect().width, (v, dx, dy, fin) => { const w = Math.max(280, Math.min(v - dx, innerWidth - cssPx('--vmon-w', 400) - 280)); cssSet('--vinsp-w', w + 'px'); if (fin) lsSet('vlay.inspw', String(Math.round(w))); layoutChanged(); }, () => { try { localStorage.removeItem('reel.vlay.inspw'); } catch (e) {} vlInspW(); });
  vlSplit('rVsAi', 'h', '2 / 2 / 4 / 4', () => vlAiEff(), (v, dx, dy, fin) => { const w = Math.max(280, Math.min(v - dx, innerWidth - cssPx('--vmon-w', 400) - 340)); VL.aiW = Math.round(w); cssSet('--vai-w', VL.aiW + 'px'); layoutChanged();
    if (window.APP && !MOCK) Promise.resolve(window.APP.call('side_w', { w: VL.aiW, save: fin })).catch(() => {}); }, () => { if (window.APP && !MOCK) Promise.resolve(window.APP.call('side_w', { reset: true })).then(j => { if (j && j.w) { VL.aiW = j.w; vlApply(); } }).catch(() => {}); });
  /* 標準版面的分隔線（N4②，行為同直式：拖曳＝改寬／高、有極限、記在這台電腦、雙擊回預設）：素材面板｜監視器、監視器｜右欄、監視器／時間軸 */
  const stdRm = k => { try { localStorage.removeItem('reel.' + k); } catch (e) {} };
  const stdOpen = n => !document.body.classList.contains(n + '-closed');
  const stdBinMax = () => Math.max(240, innerWidth - cssPx('--nav-w', 76) - (stdOpen('insp') ? cssPx('--insp-w', 360) : cssPx('--rail-w', 34)) - MIN_MID);   /* 監視器欄至少 MIN_MID（同 fitPanels） */
  const stdInspMax = () => Math.max(280, innerWidth - cssPx('--nav-w', 76) - (drawer ? cssPx('--bin-w', 300) : 0) - MIN_MID);
  const stdTlMax = () => Math.max(140, innerHeight - cssPx('--bar-h', 44) - cssPx('--hint-h', 0) - 380);   /* 監視器那列至少 380（畫面框≈133 高；再矮監視器小到看不清） */
  function stdApply() {   /* 套用記住的寬高；沒拖過＝不寫行內樣式（維持 CSS 預設與矮螢幕的 media query） */
    if (VL.on) return; const st = document.documentElement.style, b = +lsGet('std.binw'), i = +lsGet('std.inspw'), t = +lsGet('std.tlh');
    if (b > 0) cssSet('--bin-w', Math.max(240, Math.min(b, stdBinMax())) + 'px'); else st.removeProperty('--bin-w');
    if (i > 0) cssSet('--insp-w', Math.max(280, Math.min(i, stdInspMax())) + 'px'); else st.removeProperty('--insp-w');
    if (tlBigOn()) cssSet('--tl-h', stdTlBig() + 'px'); else if (t > 0) cssSet('--tl-h', Math.max(140, Math.min(t, stdTlMax())) + 'px'); else st.removeProperty('--tl-h');
  }
  /* tlbig（2026-12-14）：「時間軸放大」（tlshared.js 兩面板共用的鈕／狀態／鍵）。標準版面＝時間軸那一列長到「監視器列至少 TLBIG_MON_MIN」為止，記住的拖曳高度（std.tlh）不動，收回就還原；直式版面監視器本來就最左整高，不適用（鈕藏起來） */
  const TLBIG_MON_MIN = 300;
  const tlBigOn = () => !!(window.TLSHARED && TLSHARED.tlBigGet('reel')) && !VL.on;
  const stdTlBig = () => Math.max(140, innerHeight - cssPx('--bar-h', 44) - cssPx('--hint-h', 0) - TLBIG_MON_MIN);
  addEventListener('tlbig', e => { if (e.detail && e.detail.scope === 'reel') { stdApply(); layoutChanged(); } });
  vlSplit('rSsBin', 'h', '2 / 2 / 3 / 3', () => cssPx('--bin-w', 300), (v, dx, dy, fin) => { const w = Math.max(240, Math.min(v + dx, stdBinMax())); cssSet('--bin-w', w + 'px'); if (fin) lsSet('std.binw', String(Math.round(w))); layoutChanged(); }, () => { stdRm('std.binw'); stdApply(); }, 'std');
  vlSplit('rSsIn', 'h', '2 / 4 / 3 / 5', () => cssPx('--insp-w', 360), (v, dx, dy, fin) => { const w = Math.max(280, Math.min(v - dx, stdInspMax())); cssSet('--insp-w', w + 'px'); if (fin) lsSet('std.inspw', String(Math.round(w))); layoutChanged(); }, () => { stdRm('std.inspw'); stdApply(); }, 'std');
  vlSplit('rSsTl', 'v', '3 / 1 / 4 / -1', () => cssPx('--tl-h', 284), (v, dx, dy, fin) => { const hh = Math.max(140, Math.min(v - dy, stdTlMax())); cssSet('--tl-h', hh + 'px'); if (fin) { lsSet('std.tlh', String(Math.round(hh))); if (window.TLSHARED && TLSHARED.tlBigGet('reel')) TLSHARED.tlBigSet('reel', false); } layoutChanged(); }, () => { stdRm('std.tlh'); stdApply(); }, 'std');
  { const s = document.createElement('div'); s.id = 'rAiSlot'; s.className = 'r-aislot'; $('rWrap').append(s); if (window.ResizeObserver) new ResizeObserver(() => vlReport()).observe(s); }
  on('layout', () => { vlReport(); vlRailFit(); }); on('data', () => vlApply());
  VL.vt = lsGet('vlay.tab') || 'bin'; if (VL.vt === 'overlay') VL.vt = 'bin';
  { const a = lsGet('vlay.acat'), c = lsGet('vlay.cat'), d = lsGet('vlay.dr'), sn = lsGet('vlay.snd');   /* tb12：舊版只記抽屜（vlay.dr／vlay.tab）＝轉場→畫面、旁白→聲音、疊加→素材；右半沒記過＝格式（4.1）且選到東西時照預設類跳（acatAuto） */
    VL.face = VL.vt === 'insp' ? 'adj' : 'lib'; VL.acat = CATS[a] ? a : 'fmt'; VL.acatAuto = !CATS[a]; VL.cat = CATS[c] ? c : DR2CAT[d] || DR2CAT[VL.vt] || 'bin';
    VL.snd = sn === 'voice' || sn === 'music' ? sn : d === 'voice' ? 'voice' : 'music'; if (VL.cat === 'plugin' && !plugOn()) VL.cat = 'bin'; }
  function catNote() {   /* 計畫 5.3「習慣改變」：第一次開新版的直式版面＝一張引導卡（三個搬家的東西）；關掉就不再出現（記在這台電腦）；自動測試不出現 */
    if (lsGet('cat.note') === '1' || $('rCatNote') || catNote.ask) return; catNote.ask = true;
    Promise.resolve(window.APP && !MOCK ? window.APP.call('env_test') : { test: true }).then(r => { if (r && r.test) return; if (lsGet('cat.note') === '1' || !VL.on) return;
      const n = document.createElement('div'); n.id = 'rCatNote'; n.className = 'r-catnote'; n.setAttribute('role', 'note');
      n.innerHTML = '<b></b><ul><li data-l="1"></li><li data-l="2"></li><li data-l="3"></li></ul><button type="button" class="qb" data-k="x">' + SVGH + '<path d="M4.2 4.2l7.6 7.6M11.8 4.2l-7.6 7.6"/></svg></button>';
      n.querySelector('b').textContent = LC.t('reel.cat.note.title'); [LC.t('reel.cat.note.l1'), LC.t('reel.cat.note.l2'), LC.t('reel.cat.note.l3')].forEach((t, i) => { n.querySelector('[data-l="' + (i + 1) + '"]').textContent = t; });
      const x = n.querySelector('[data-k="x"]'); x.title = LC.t('reel.cat.note.close'); x.setAttribute('aria-label', LC.t('reel.cat.note.close')); x.onclick = () => { lsSet('cat.note', '1'); n.remove(); };
      $('rWrap').append(n); }, () => {});
  }

  /* 頂列併進全域列（vlayout #1）：#rBar 的內容鏡像給外殼（reel_bar，外殼轉給專案設定頁 CONSOLE_API.reelBar）；全域列上的點擊回到 REEL.barClick(id) 點真的按鈕 */
  let barMo = null, barT = 0, barSig = '';
  function barSend() { barT = 0; if (!VL.merged) return; const h = $('rBar').innerHTML; if (h === barSig) return; barSig = h; if (window.APP && !MOCK) Promise.resolve(window.APP.call('reel_bar', { html: h })).catch(() => {}); }
  function barMerge(on) {
    if (on === VL.merged) { if (on) { barSig = ''; barSend(); } return; } VL.merged = on; document.body.classList.toggle('barmerged', on);
    if (on) { if (!barMo) barMo = new MutationObserver(() => { if (!barT) barT = setTimeout(barSend, 40); }); barMo.observe($('rBar'), { subtree: true, childList: true, attributes: true, characterData: true }); barSig = ''; barSend(); }
    else if (barMo) barMo.disconnect();
    layoutChanged();
  }
  async function barClick(id, val) {
    if (id === 'rMeterTgt' && val != null) { const r = await setTarget(val); toast(r.ok ? LC.t('reel.shell.c.editTarget.04', { fmtSec: fmtSec(r.target.seconds) + '' }) : LC.t('reel.shell.c.editTarget.03', { error: r.error + '' })); return r; }
    if (id === 'rSave') { warnPop(); return { ok: true }; }
    const e = $(id); if (!e || !$('rBar').contains(e) || e.disabled) return { ok: false }; e.click(); return { ok: true };
  }

  function gotoTile(n) {   /* W11a #8：輸出視窗「去改」：取消選取（右欄＝整支影片）、打開右欄、開那一格 */
    if (!['plat', 'asp', 'cov'].includes(n)) return { error: tx('gotoUnknown', { tile: n }) };
    store.select(null); setPanel('insp', true, false); if (window.ReelInspector && window.ReelInspector.openTile) window.ReelInspector.openTile('set', n); return { ok: true };
  }
  function recPrep() {   /* N4③：時間軸工具列的麥克風鈕＝打開旁白面板、把焦點放在錄音鈕上，不自動開錄（麥克風權限／倒數照原本按下錄音才開始） */
    setDrawer('voice', true); const b = $('voRec'); if (b && !b.disabled) { try { b.focus({ preventScroll: true }); } catch (e) { b.focus(); } } return { ok: true, st: VR && VR.st };
  }
  window.__aiStage = AIS; window.REEL = { store, aiStage: AIS, colSave: () => colSave(), colMine: () => { lhSt('color').tab = 'mine'; setDrawer('color', true); drawRender('color'); }, start, gotoTile, vlay: vlSet, vlayTab: vlTab, catPress: c => catPress(c), catFace: f => faceSet(f), catState: () => ({ on: VL.on, ai: VL.ai, cat: VL.cat, acat: VL.acat, auto: !!VL.acatAuto, face: VL.face, drawer, snd: VL.snd, icat: VL.icat, sel: selCat() }), vlayChoose: vlChoose, vlayState: () => ({ on: VL.on, pref: VL.pref, ai: VL.ai, aiW: VL.aiW, vt: VL.vt, merged: VL.merged, tall: vlTall(), cat: VL.cat, acat: VL.acat, face: VL.face }), barClick, mock: MOCK ? mock : null, load, monBack, autoPanels, recPrep, setDrawer: (n, r) => setDrawer(n, r), saveNow, flushSave, setSave, saveState: () => ({ dirty: SAVE.dirty, busy: SAVE.busy, seq: SAVE.seq, timer: !!SAVE.timer, sig: SAVE.sig }) };
})();
