/* Reels 故事時間軸（多軌，v0.5.21；原 R6 單軌）
   window.ReelTimeline = { mount(el, store) }
   視覺照 preview.html 的 FCP 深色時間軸：左邊軌頭（V1／A1…＋S／M 鈕，--tl-* token）、圓角色塊、1px 縫、白播放頭；影像軌色塊上鋪直式（9:16）縮圖。
   軌道（由上到下，超出高度時 Shift＋滾輪上下捲）：
     A5（D3 甲，N1）：字卡、字幕、V5…V2 疊加影像軌（reel/layers.json；每條一列，空的 V2 一直留一條）、V1、聲音——上→下＝輸出疊放順序（同 Premiere）。
       疊加片段（kind 'ov'）：拖移／拖邊緣修剪（入點改 in_s）／上下拖換軌（拖到字幕列＝開新的一條，最多 V5）／Delete／右鍵（聲音開關、刪除、跳到開頭）；
       放開時重新找 anchor（D2：起點落在的那段 V1）；選到時畫一條接線到它接的 V1 片段（同 FCP connection point）。軌頭：眼睛（隱藏＝不進輸出）、鎖頭。
       素材庫拖到 V 列＝放在那個時間、那一條（D4 預設靜音）。
     V1 影像（故事）、字幕（唯讀）、A1 原始聲音（每段片段自己的聲音，跟 V1 連動）、A2 主混音（多機訪談專案才有：對齊過的主混音，跟 V1 連動）、
     A 旁白（reel/voice.json：可從素材庫拖影片／從 Finder 拖音檔進來、移動、修剪）、A 音樂（每條 store.data.music 一列；沒有音樂時是空列，可拖音檔進來）、
     節拍（有音樂才有：剪輯格那條音樂、沒設就第一條有拍點的音樂）。
   軌頭：聲音軌有 S（獨奏，耳機圖示）＋M（靜音，喇叭斜線圖示）鈕＝store.setTrack。M 存 settings.tracks（成片／交棒照做，跟 Premiere 一樣）；S 只管監視器、不存專案、不進輸出（solob，2026-12-02 作者）；
   有任何 S 亮＝只聽 S 亮的（Solo 優先於 M，同訪談頁）。右鍵軌頭＝獨奏／取消全部獨奏／靜音／鎖定（鎖定存 localStorage reel.lock.<專案>）。
   片段長度＝(out_s - in_s) / speed；所有修改都走 store.edit（旁白 store.editVoice、音樂 store.editMusic）。
   選取（v0.5.21 比照訪談）：點片段＝選取；Shift／⌘（Ctrl）點＝加選／取消；拖軌道空白處＝框選（Shift＝加選）、點空白處＝取消選取並移動播放頭；⌘拖空白處＝拖播放頭；
     ⌘A 全選；多選後 Delete＝整批移除、⌘D＝整批複製、⌘C／⌘V＝複製／貼上片段（貼在播放頭所在的接點）、⌥⌘V（Ctrl+Alt+V）＝把複製的第一段的屬性貼到選取的片段；
     拖多選中的片段＝整批移動順序。A1／A2 上的聲音色塊＝同一個故事片段（點了選的是片段）。
   修剪（比照訪談）：拖兩段之間的接點＝調整接點（roll：前段出點、後段入點一起動，總長不變）；⌘（Ctrl）＋拖邊緣＝剪除／加回（ripple：只改這一段，後面跟著移）；
     故事頭尾的邊緣只有 ripple。系統設定「拖片段邊緣」對調時兩者互換（window.setTrimSwap，main.js trim_swap 會呼叫；開啟時讀 keymap_get.trim_swap）。
     拖曳中播放頭黏在接點、監視器顯示那一格（store.run('trim.peek')）；剪輯格啟用時接點吸附拍點（Alt 暫停）。
     拖邊緣時邊緣靠近「開始拖之前的播放頭」8px 內吸附（Alt 暫停），放開就剪到那裡。
   滾輪（比照訪談 0.5.17）：無修飾＝左右捲動、Alt＝以游標為中心縮放、Shift＝上下捲軌道（沒超出時當左右捲）、⌘（Ctrl）＝逐幀；Mac 觸控板：兩指上下＝上下捲軌道（沒超出不動）、左右＝捲動、⌥＋上下或捏合＝縮放。
   快捷鍵：有 store.act（R3 外框）時只註冊動作：story.split（S）、story.delete（Delete）、story.duplicate、story.nudgeLeft／Right（, .）、mark.in／mark.out（I O）、
     story.selectAll（⌘A）、story.copy（⌘C）、story.paste（⌘V）、story.pasteAttrs（⌥⌘V）、tl.zoomIn／tl.zoomOut（⌘= ⌘-）、tl.fit（\）。⌘D 這裡自己綁。
   磁鐵吸附（2026-11-07，tlshared.js 共用開關，工具列磁鐵鈕／N）：拖播放頭、剃刀、拖邊緣、移動片段、拖旁白／音樂靠近 片段接點／播放頭／旁白音樂頭尾／故事頭尾 8px 就吸；Alt 暫停；關掉＝全部不吸（含節拍）。
   工具列（左側直立）：選取（V）、剃刀（C；B 別名）——剃刀點片段＝在滑鼠位置切開（吸附播放頭 8px、節拍 6px）；Esc 或 V 回選取。
   右鍵：片段（切開、剪掉、復原、重做、複製、貼上、貼上屬性、靜音、聲音來源、全選；通用項順序跟訪談一致，2026-11-07）、旁白（靜音、移除）、軌頭（靜音、隱藏聽不到的音軌、鎖定）。
   隱藏聽不到的音軌（2026-11-07 作者，同訪談 H）：工具列眼睛鈕／H／軌頭右鍵；靜音的音軌（原始聲音、主混音、旁白、音樂）收起來，再按一次全部顯示；只影響顯示，不改 M。選單只放在時間軸範圍內（不壓監視器）。
   滑鼠停在片段上＝原生提示框（素材、入出點、說明、聲音來源）。
   音樂（R5）：音樂列左端喇叭鈕＝這條靜音；點選＝store.select('music', id)；左右拖＝改 start_s（吸附 0、片段接點、故事結尾；Alt 不吸附）。拍點畫在音樂列、節拍列與尺規下緣。
   節拍剪輯格（data.beat_grid.music 指到有 beats 的音樂才啟用）：格起點＝那條音樂第 offset、offset+every… 拍；影像軌上畫淡青格線。
     (a) 素材拖進來＝放在最近的格起點、長度一格；(b) 修剪吸附拍點；(c) 剃刀與 S 切開吸附拍點；(d) ReelTimeline.fitToBeats() 依節拍重排。
     ReelTimeline.beatGrid() → { music, every, beats:[故事秒], starts:[格起點故事秒] } 或 null。 */
(function () {
  'use strict';
  /* 介面字串表（W11a 起新增／修改的文字；鍵＝用途；註解＝語境／字數上限；組字用 {佔位符}；1.0 前抽成語言檔） */
  const TX = {
    trkSound: LC.t('reel.timeline.tx.trkSound'),                          // 單機短片唯一一條聲音軌的軌頭名（≤4 字）
    trkOrig: LC.t('reel.timeline.tx.trkOrig'),                       // 多機（有主混音）時 A1 軌頭名（≤4 字）
    tipUseMain: LC.t('reel.timeline.tx.tipUseMain'),   // 片段滑過說明的「聲音：」後半；{s}＝攝影機 offset 秒
    headOrigMulti: LC.t('reel.timeline.tx.headOrigMulti'),   // A1 軌頭滑過說明補充
  };
  const tx = (k, o) => String(TX[k]).replace(/\{(\w+)\}/g, (m, p) => (o && o[p] != null ? o[p] : m));
  const RULER_H = 24, HEAD_W = 146, GAP = 1, PAD = 10, NAV_H = 18, HDR_H = 15, EDGE = 6, MIN_S = 0.3, SNAP_PX = (window.TLSHARED && window.TLSHARED.SNAP_PX) || 8, BLADE_SNAP = 6;   /* SNAP_PX 跟訪談共用（tlshared.js）；BLADE_SNAP＝剃刀吸節拍 */
  const OV_H = 34, CARD_LANE = 18, CAP_H = 20, AU_H = 28, AU_MUTE_H = 18, BEAT_H = 16, ROW_GAP = 2, V_MIN = 44, V_MAX = 96, LANE_MIN = 34, LANE_MAX = 60, LANE_GAP = 1;   /* AU_MUTE_H：靜音的音軌縮高（18＝S／M 鈕剛好放得下，2026-11-11 #23-2，同訪談） */
  let FX = {};   /* kacha-69 功能色 token（每次重畫讀一次） */
  let BEAT_COL = '#5ad1e6', MUS_COL = '#3f8f6b', VO_COL = '#8a6bb8', ORIG_COL = '#4f7aa8', MAIN_COL = '#58b885';
  let ORIENT_COL = { v: '#45699a', h: '#3f7656', sq: '#675796', img: '#856638' };   // 每次 draw 從 theme.css 的 --clip-*／--tl-* 重讀（換主題即時生效）
  const MAC = /Mac/.test(navigator.platform), MOD = MAC ? '⌘' : 'Ctrl+';
  const CSS = `
.rtl { position: relative; display: flex; height: 100%; min-height: 120px; background: var(--tl-bg); border-top: 1px solid var(--tl-edge); overflow: hidden; user-select: none; }   /* --tl-* 在 desktop/theme.css */
.rtl canvas { display: block; flex: 1 1 0; min-width: 0; width: 0; height: 100%; cursor: default; outline: none; }
.rtl canvas.blade { cursor: crosshair; }
.rtl .stagefollow { position: absolute; top: 28px; display: none; align-items: center; gap: 4px; min-height: 28px; padding: 0 10px; border: 1px solid var(--accent); border-radius: 14px; background: var(--pop); color: var(--ink); font: 13px "Noto Sans TC", system-ui, sans-serif; cursor: pointer; pointer-events: auto; box-shadow: var(--shadow); } .rtl .stagefollow.on { display: inline-flex; } .rtl .stagefollow svg { width: 14px; height: 14px; }   /* A8 S6：使用者自己捲過／縮放過後，AI 在畫面外動作時時間軸邊緣的小箭頭（可點＝恢復跟隨） */
body.ai-live-lock .rtl canvas:not(.stageov) { cursor: not-allowed !important; }   /* A8 S8：AI 回合中使用者不能改故事 */
.rtl canvas.stageov { position: absolute; flex: none; display: none; pointer-events: none; cursor: default; }   /* A8 S5：AI 邊做邊演的覆蓋層（L4 panel-float，data-layer 宣告；z 由 theme.css [data-layer] 給） */
.rtl .tools { flex: 0 0 36px; display: flex; flex-direction: column; align-items: center; gap: 4px; padding-top: 6px; overflow: hidden auto; scrollbar-width: none; background: var(--tl-head); border-right: 1px solid var(--tl-edge); }
.rtl .tools button { width: 28px; height: 28px; padding: 0; display: grid; place-items: center; border: 0; border-radius: 5px; background: transparent; color: var(--tl-text); cursor: pointer; }
.rtl .tools button:hover { background: rgba(255,255,255,.07); }
.rtl .tools button[aria-pressed="true"] { background: var(--tl-tool-soft); color: var(--tl-tool); }
.rtl .tools button:focus-visible { outline: 2px solid var(--focus); outline-offset: 1px; }
.rtl .tools svg { width: 18px; height: 18px; display: block; }
.rtl canvas.trim { cursor: col-resize; } .rtl canvas.vres { cursor: ns-resize; } .rtl canvas.grab { cursor: grabbing; } .rtl canvas.scrub { cursor: text; } .rtl canvas.pan { cursor: grab; } .rtl canvas.locked { cursor: not-allowed; }
.rtl .slipbar { position: absolute; left: 50%; top: 6px; transform: translateX(-50%); z-index:var(--z-panel-float); background: var(--accent-fill, #1e6fcc); color: var(--on-accent, #fff); font: 12.5px/1.4 var(--sans, system-ui, sans-serif); padding: 4px 12px; border-radius: 999px; pointer-events: none; white-space: nowrap; max-width: calc(100% - 24px); overflow: hidden; text-overflow: ellipsis; }   /* kacha-38：滑移中常駐提示 */
.rtl .tip { position: absolute; display: none; background: #000c; color: #fff; font: 12px/1.4 "IBM Plex Mono", Consolas, monospace; padding: 3px 8px; border-radius: 4px; pointer-events: none; white-space: nowrap; z-index:var(--z-tooltip); }
/* 軌頭 S／M 鈕（同 preview.html #tlbtns：視覺 20×18、命中區 23×28） */
.rtl .tbtns { position: absolute; left: 36px; top: 0; pointer-events: none; }
.rtl .tbtns button { position: absolute; pointer-events: auto; width: 20px; height: 18px; border-radius: 5px; border: 1px solid var(--tl-btnline); background: var(--tl-btn); color: var(--tl-text); font: 600 11px/1 var(--sans, "Noto Sans TC", system-ui, sans-serif); cursor: pointer; padding: 0; }
.rtl .tbtns button::after { content: ''; position: absolute; inset: -5px -1.5px; }
.rtl .tbtns button.s { background: linear-gradient(180deg, var(--tl-s-idle), color-mix(in srgb, var(--tl-s-idle) 60%, transparent)), var(--tl-btn); border-color: var(--tl-s-idleline); }
.rtl .tbtns button.m { background: linear-gradient(180deg, var(--tl-m-idle), color-mix(in srgb, var(--tl-m-idle) 60%, transparent)), var(--tl-btn); border-color: var(--tl-m-idleline); }
.rtl .tbtns button.on.s { background: linear-gradient(180deg, var(--tl-s-a), var(--tl-s-b)); border-color: var(--tl-s-b); color: var(--tl-s-ink); box-shadow: inset 0 1px 0 rgba(255,255,255,.28); }
.rtl .tbtns button.on.m { background: linear-gradient(180deg, var(--tl-m-a), var(--tl-m-b)); border-color: var(--tl-m-b); color: var(--tl-m-ink); box-shadow: inset 0 1px 0 rgba(255,255,255,.28); }
.rtl .tbtns button.ov { display: grid; place-items: center; color: var(--tl-mute); }
.rtl .tbtns button.ov svg { width: 12px; height: 12px; }
.rtl .tbtns button.s, .rtl .tbtns button.m { display: grid; place-items: center; }
.rtl .tbtns button.s svg, .rtl .tbtns button.m svg { width: 12px; height: 12px; }
.rtl .tbtns button.ov.on { color: var(--tl-text); background: var(--tl-m-a); border-color: var(--tl-m-b); }
.rtl .tbtns button:focus-visible { outline: 2px solid var(--focus); outline-offset: 1px; }
/* 右鍵選單（同 preview.html .ctx；只放在時間軸範圍內，超出就捲動，不壓到監視器） */
.rtl .ctx { position: absolute; z-index:var(--z-popover); background: var(--panel); border: 1px solid var(--line2); border-radius: 8px; padding: 4px; min-width: 200px; box-sizing: border-box; box-shadow: var(--shadow); overflow-y: auto; }
.rtl .ctx[hidden] { display: none; }
.rtl .ctx button { display: flex; align-items: center; justify-content: space-between; gap: 18px; width: 100%; min-height: 36px; padding: 0 12px; border: 0; border-radius: 5px; background: transparent; color: var(--ink); font: 14px/1 var(--sans, "Noto Sans TC", system-ui, sans-serif); text-align: left; cursor: pointer; }
.rtl .ctx button:hover:not(:disabled), .rtl .ctx button:focus-visible { background: var(--sel); }
.rtl .ctx button:focus-visible { outline-offset: -2px; }
.rtl .ctx button:disabled { color: var(--mute); opacity: .5; cursor: default; }
.rtl .ctx kbd { font: 12.5px/1 var(--mono, Menlo, monospace); color: var(--mute); }
.rtl .ctx .sep { height: 1px; background: var(--line); margin: 4px 6px; }
.rtl .ctx .mh { padding: 6px 12px 4px; font-size: 12.5px; color: var(--mute); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 280px; }`;

  function rrect(g, x, y, w, h, r) { r = Math.max(0, Math.min(r, h / 2, w / 2)); g.beginPath(); g.moveTo(x + r, y); g.arcTo(x + w, y, x + w, y + h, r); g.arcTo(x + w, y + h, x, y + h, r); g.arcTo(x, y + h, x, y, r); g.arcTo(x, y, x + w, y, r); g.closePath(); }
  function hexA(hex, a) { hex = String(hex || '#888888').trim(); if (/^rgba?\(/.test(hex)) return hex; const n = parseInt(hex.replace('#', ''), 16); return 'rgba(' + (n >> 16 & 255) + ',' + (n >> 8 & 255) + ',' + (n & 255) + ',' + a + ')'; }
  const r4 = v => Math.round(v * 10000) / 10000;
  const base = p => String(p || '').split(/[\\/]/).pop();
  const clone = x => JSON.parse(JSON.stringify(x));
  function fileURL(p) { if (!p) return null; if (/^(https?|file|data|blob):/.test(p)) return p; if (/^[A-Za-z]:[\\/]/.test(p)) return 'file:///' + encodeURI(p.replace(/\\/g, '/')); if (p[0] === '/') return 'file://' + encodeURI(p); return p; }
  const AUDIO_RE = /\.(mp3|wav|m4a|aac|aiff?|flac|ogg|opus|caf|wma)$/i;
  const ATTRS = ['crop', 'rot', 'rot_bg', 'speed', 'color', 'kb', 'trans_in', 'gain_db', 'fade_in', 'fade_out', 'fade_in_curve', 'fade_out_curve', 'caption_style', 'mute', 'audio_src'];   /* 貼上屬性帶哪些欄位（沒有的欄位＝預設，貼上時一併清掉） */
  /* fx3 #24 淡入淡出曲線（參考錄音軟體的 fade shape）：值＝ffmpeg afade curve= 的名字，成片（core/reel_audio.py）直接帶進 afade，監視器播的預覽檔也是同一條 → 跟輸出一致。
     存在片段／音樂的 fade_in_curve／fade_out_curve；沒有＝線性（tri，舊專案照舊）。fadeK(cv, x)：x＝淡入已經過的比例（淡出＝剩下的比例），回 0～1 的音量倍率（公式同 ffmpeg af_afade.c fade_gain） */
  const FADE_CV = ['tri', 'log', 'exp', 'hsin', 'qsin'];
  function fadeK(cv, x) { x = Math.max(0, Math.min(1, x));
    switch (cv) { case 'log': return x <= 0 ? 0 : Math.max(0, Math.min(1, 1 + 0.2 * Math.log10(x))); case 'exp': return Math.exp(-11.512925464970227 * (1 - x));
      case 'hsin': return (1 - Math.cos(x * Math.PI)) / 2; case 'qsin': return Math.sin(x * Math.PI / 2); default: return x; } }

  const API = { keys: true };
  let inst = null;                                                     // 目前掛載的實例（同時只有一條時間軸）
  let clipboard = null;                                                // ⌘C 複製的片段（跨重新掛載保留）
  let xClip = null, lastCopy = 'clip';                                 // kacha-44：⌘C 選著字卡＝複製字卡；⌘V 貼最後複製的那種；fix87：xClip＝{kind:'card'|'voice'|'cap', items}（多選一起複製，貼上保持相對位置）

  API.mount = function (el, store) {
    if (!document.getElementById('rtl-css')) { const st = document.createElement('style'); st.id = 'rtl-css'; st.textContent = CSS; document.head.appendChild(st); }
    else document.getElementById('rtl-css').textContent = CSS;
    el.innerHTML = '';
    const root = document.createElement('div'); root.className = 'rtl';
    const cv = document.createElement('canvas'); cv.tabIndex = 0; cv.setAttribute('aria-label', LC.t('reel.timeline.s.mount.01'));
    const tip = document.createElement('div'); tip.className = 'tip';
    const slipBar = document.createElement('div'); slipBar.className = 'slipbar'; slipBar.hidden = true; slipBar.textContent = LC.t('reel.timeline.s.mount.02'); slipBar.setAttribute('role', 'status');
    let hoverTipOn = false;   /* kacha-38：停在邊緣／接點時游標旁的修剪白話說明（共用文字 TLSHARED.trimHint；跟拖曳中的數字提示共用同一個 tip 元素） */
    function hoverTip(txt, px, py) { if (!txt) { if (hoverTipOn) { hoverTipOn = false; if (!drag && !slip) tip.style.display = 'none'; } return; } hoverTipOn = true; const r = cv.getBoundingClientRect(); tip.textContent = txt; tip.style.display = 'block'; tip.style.left = (cv.offsetLeft + Math.max(0, Math.min(px + 14, r.width - 520))) + 'px'; tip.style.top = Math.max(0, py - 30) + 'px'; }
    const tbtns = document.createElement('div'); tbtns.className = 'tbtns';
    const menu = document.createElement('div'); menu.className = 'ctx'; menu.setAttribute('role', 'menu'); menu.hidden = true;
    const ICON = { select: '<svg viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path d="M5 2.8v11.4l3-2.9 2 4.4 2-.9-2-4.3h4.2z"/></svg>',
      blade: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M20 4 8.12 15.88M14.47 14.48 20 20M8.12 8.12 12 12"/></svg>',
      hide: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><g class="ey"><path d="M2.062 12.348a1 1 0 0 1 0-.696 10.75 10.75 0 0 1 19.876 0 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0"/><circle cx="12" cy="12" r="3"/></g></svg><span class="badge" hidden></span>' };
    const bar = document.createElement('div'); bar.className = 'tools'; bar.setAttribute('role', 'toolbar'); bar.setAttribute('aria-orientation', 'vertical'); bar.setAttribute('aria-label', LC.t('reel.timeline.s.mount.03'));
    const TB = {}; const toolLb = k => { const EK = window.EDITKEYS, ks = EK ? EK.labels(window.__keymap || 'pr', k === 'blade' ? 'toolRazor' : 'toolSel', MAC) : ''; return (k === 'blade' ? LC.t('reel.timeline.s.toolLb.01') : LC.t('reel.timeline.s.toolLb.02')) + (ks ? LC.t('reel.x.tl.001', { k: ks }) : '') + (k === 'blade' ? LC.t('reel.timeline.s.toolLb.03') : ''); };   /* 鍵名由 keymap.js 產生（rules 16） */
    window.__tlToolTitles = () => { for (const k in TB) { const lb = toolLb(k); TB[k].title = lb; TB[k].setAttribute('aria-label', lb); } try { updHideBtn(); } catch (e) {} try { if (magBtn) magBtn.sync(); } catch (e) {} };
    [['select'], ['blade']].forEach(([k]) => { const lb = toolLb(k); const b = document.createElement('button'); b.type = 'button'; b.dataset.tool = k; b.title = lb; b.setAttribute('aria-label', lb); b.setAttribute('aria-pressed', String(k === 'select')); b.innerHTML = ICON[k]; b.addEventListener('click', () => { setTool(k); cv.focus(); }); bar.appendChild(b); TB[k] = b; });
    const bHide = document.createElement('button'); bHide.type = 'button'; bHide.dataset.tool = 'hide'; bHide.setAttribute('aria-pressed', 'false'); bHide.innerHTML = ICON.hide; bHide.addEventListener('click', () => { toggleHide(); cv.focus(); }); bar.insertBefore(bHide, TB.blade);
    const bMag = document.createElement('button'); bar.appendChild(bMag);   /* 磁鐵吸附（2026-11-07，tlshared.js magnetBtn：開關跟訪談共用同一個 localStorage） */
    const magBtn = window.TLSHARED.magnetBtn(bMag, { title: () => { const EK = window.EDITKEYS, ks = EK ? EK.labels(window.__keymap || 'pr', 'magnet', MAC) : ''; return LC.t('reel.timeline.c.title.01', { v: (ks ? LC.t('reel.x.tl.001', { k: ks }) : '') + '' }); }, hint: LC.t('reel.timeline.s.mount.04'), change: () => req(), after: () => cv.focus() });
    const bRec = document.createElement('button'); bRec.type = 'button'; bRec.dataset.tool = 'rec'; const recLb = LC.t('reel.timeline.s.recBtn.tip'); bRec.title = recLb; bRec.setAttribute('aria-label', recLb);   /* N4③：錄口白捷徑＝開旁白面板、準備好錄（不自動開錄）；Lucide mic */
    bRec.innerHTML = '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 19v3"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><rect x="9" y="2" width="6" height="13" rx="3"/></svg>';
    bRec.addEventListener('click', () => { if (window.REEL && window.REEL.recPrep) window.REEL.recPrep(); }); bar.appendChild(bRec);
    root.append(bar, cv, tbtns, tip, slipBar, menu); el.appendChild(root); window.TLSHARED.instantTips(bar, 'button');   /* 左側工具鈕：移上去 ≤150ms 立即顯示名稱＋快捷鍵 */

    const view = { x0: 0, z: 0, y0: 0 };                               // x0＝最左邊的秒數；z＝每秒幾 px；y0＝軌道區往下捲了幾 px
    let dropGrid = null, dropVo = null, dropTr = null, dropKb = null;                 /* dropTr（fx3 #12）＝拖轉場時的落點 {i：接縫後那段的序號｜null, ty} */                                // 剪輯格模式下拖素材進來的落點（故事秒）；拖到旁白軌的落點（故事秒）
    const scrubAud = on => { const M = window.ReelMonitor; if (M && M.scrubAud) { if (on) M.scrubAud(true); else setTimeout(() => M.scrubAud(false), 150); } };   /* scrubmute */
    let selRow = null, selTrk = null, drag = null, hover = null, dropAt = null, raf = 0, fitted = false, flashF = null, lastLay = null, tool = 'select', bladeX = null, plainRipple = true;   /* 短片拖邊緣預設＝剪除／加回（2026-11-06 作者改回），⌘拖＝調整接點；系統設定「短片：拖片段邊緣」另存 S.reel_drag_ripple，跟訪談分開 */
    function setTool(k) { k = k === 'blade' ? 'blade' : 'select'; const ch = k !== tool; if (ch && slip) slipEnd(); tool = k; bladeX = null; for (const n in TB) TB[n].setAttribute('aria-pressed', String(n === tool)); cv.classList.toggle('blade', tool === 'blade'); if (ch) toast(tool === 'blade' ? LC.t('reel.timeline.s.setTool.01') : LC.t('reel.timeline.s.toolLb.02')); req(); return true; }
    /* 滑移編輯（slip，2026-11-07 作者）：雙擊影像片段（或右鍵「滑移」）進入；片段長度與在時間軸的位置不變、其他片段不動，in_s／out_s 同步滑動（夾在 0～素材長度）；
       左右畫出素材其餘部分（ghost，蓋在鄰居上面）；拖片段／ghost＝素材條跟著滑鼠（往右拖＝換用更前面的段落，同 Premiere）、← →＝入點前／後 1 幀（Shift＝1 秒）；
       Esc／點別處／雙擊別段／切工具／Tab／右鍵＝結束並寫入一筆復原（沒動不寫）。訪談不做（機位與錄音機對時，屬內容特化） */
    let slip = null;
    const slipMdur = c => { const m = c && media(c.media); return m && m.kind !== 'image' && m.dur > 0 ? m.dur : null; };
    function slipGeo() { if (!slip) return null; const c = story().find(k => k.id === slip.id); const o = c && layout(liveList()).find(o => o.c.id === slip.id); if (!o) return null;
      const sp = c.speed || 1, a = X(o.t), b = X(o.t + o.d); return { c, o, sp, a, b, la: a - slip.cur.in_s / sp * view.z, rb: b + Math.max(0, slip.mdur - slip.cur.out_s) / sp * view.z }; }
    function inSlip(px, py) { const s = slipGeo(); if (!s) return false; const r = geo().R.v; return py >= r.y - 2 && py <= r.y + r.h + 2 && px >= Math.max(HEAD_W, s.la) && px <= s.rb; }
    function slipTip(px, py) { const s = slipGeo(); if (!s) { tip.style.display = 'none'; return; } const cur = slip.cur, f = fps(), N = Math.round((cur.in_s - slip.orig.in_s) / s.sp * f), r = cv.getBoundingClientRect(), vR = geo().R.v;
      if (px == null) { px = Math.max(HEAD_W, Math.min(r.width - 40, (s.a + s.b) / 2)); py = vR.y; }
      tip.style.display = 'block'; tip.style.left = (cv.offsetLeft + Math.max(0, Math.min(px + 14, r.width - 520))) + 'px'; tip.style.top = Math.max(0, py - 30) + 'px';
      tip.textContent = LC.t('reel.x.tl.002', { n: (N >= 0 ? '+' : '') + N, a: cur.in_s.toFixed(2), b: cur.out_s.toFixed(2) }) + (cur.in_s <= 1e-6 ? LC.t('reel.timeline.s.slipTip.01') : '') + (cur.out_s >= slip.mdur - 1e-6 ? LC.t('reel.timeline.s.slipTip.02') : '') + LC.t('reel.x.tl.003', { a: fmtTC(cur.in_s), b: fmtTC(s.o.t) }); }
    function slipEnter(id) {
      if (slip && slip.id === id) return true; if (slip) slipEnd();
      const c = story().find(k => k.id === id); if (!c) return false; if (locked('v')) { lockMsg('v'); return false; }
      const md = slipMdur(c); if (!md) { toast(LC.t('reel.timeline.s.slipEnter.01')); return false; }
      if (tool !== 'select') setTool('select'); drag = null; hover = null;
      slip = { id, mdur: md, sp: c.speed || 1, orig: { in_s: c.in_s, out_s: c.out_s }, cur: { in_s: c.in_s, out_s: c.out_s } };
      if (!(store.sel && store.sel.kind === 'story' && store.sel.id === id && selIds().length === 1)) store.select('story', id);
      slipBar.hidden = false; hoverTip(null); trimPeek(c, 'in', c.in_s, c.out_s); slipTip(); toast(LC.t('reel.timeline.s.slipEnter.02')); req(); return true;
    }
    function slipSet(nIn, px, py) { if (!slip) return; const c = story().find(k => k.id === slip.id); if (!c) { slipEnd(true); return; }
      const len = slip.orig.out_s - slip.orig.in_s; nIn = Math.max(0, Math.min(slip.mdur - len, nIn)); const d = nIn - slip.orig.in_s;
      slip.cur = { in_s: r4(slip.orig.in_s + d), out_s: r4(slip.orig.out_s + d) }; trimPeek(c, 'in', slip.cur.in_s, slip.cur.out_s); slipTip(px, py); req(); }
    function slipStep(df) { if (!slip) return false; const f = fps(); slipSet(slip.cur.in_s + df / f * slip.sp); return true; }
    function slipEnd(cancel) { const s = slip; if (!s) return false; slip = null; if (drag && drag.kind === 'slip') drag = null; tip.style.display = 'none'; slipBar.hidden = true; if (cv.className === 'pan' || cv.className === 'grab') cv.className = '';
      const c = story().find(k => k.id === s.id); if (store.run) store.run('trim.peek', s.id, null);
      if (!cancel && c && (s.cur.in_s !== s.orig.in_s || s.cur.out_s !== s.orig.out_s)) { const N = Math.round((s.cur.in_s - s.orig.in_s) / s.sp * fps()), m = media(c.media), nm = LC.t('reel.timeline.c.slipEnd.01', { v: (m ? base(m.rel) : LC.t('reel.timeline.s.slipEnd.01')) + '', v2: (N >= 0 ? '+' : '') + '', N: N + '' }), v = s.cur;
        store.edit(LC.t('reel.timeline.c.slipEnd.02', { nm: nm + '' }), st => { const k = st.find(x => x.id === s.id); if (k) { k.in_s = v.in_s; k.out_s = v.out_s; } }); toast(LC.t('reel.timeline.c.slipEnd.03', { nm: nm + '', MOD: MOD + '' })); }
      req(); return true; }
    window.addEventListener('keydown', ev => {   /* 滑移中：Esc 結束、← → 逐幀（Shift＝1 秒）；其他鍵（Tab、切工具、復原…）先結束滑移再照常（capture：比 shell.js 的鍵位表先看到） */
      if (!slip || API.keys === false || inst !== me) return; const tg = ev.target; if (tg && (/^(INPUT|TEXTAREA|SELECT)$/.test(tg.tagName) || tg.isContentEditable)) return;
      if (/^(Shift|Control|Alt|Meta|OS)$/.test(ev.key)) return;
      if (ev.key === 'Escape') { ev.preventDefault(); ev.stopImmediatePropagation(); slipEnd(); return; }
      if ((ev.key === 'ArrowLeft' || ev.key === 'ArrowRight') && !ev.ctrlKey && !ev.metaKey && !ev.altKey) { ev.preventDefault(); ev.stopImmediatePropagation(); slipStep((ev.key === 'ArrowRight' ? 1 : -1) * (ev.shiftKey ? Math.round(fps()) : 1)); return; }
      slipEnd();
    }, true);
    const imgs = new Map();

    const D = () => store.data || {};
    const T = () => D().target || {};
    const fps = () => T().fps || 30;
    let stageOv = null, stageHide = null;   /* A8 S5：舞台期間時間軸畫的是「一步一步長出來」的故事（stageOv），不是 store.story；stageHide＝這一步正在飛的片段（本體先不畫） */
    const story = () => stageOv || store.story || [];
    const media = id => (store.media ? store.media(id) : (D().media || []).find(m => m.id === id)) || null;
    const lenOf = c => Math.max(0, (c.out_s - c.in_s) / (c.speed || 1));
    const fmtTC = s => window.TLSHARED.fmtTC(s, fps());   /* HH:MM:SS:FF：跟訪談共用 tlshared.js（2026-11-07 不再省略「時」） */
    const C = k => (getComputedStyle(root).getPropertyValue(k) || '').trim();
    function toast(msg, o) { if (store.toast) store.toast(msg, o); }   /* 吐司只有一套：store.toast → tlshared.js（跟訪談同一份；短片頁只有 #rToast 一個容器，2026-11-07） */
    const kb1 = a => { const EK = window.EDITKEYS; const k = EK && ((EK.KEYMAPS[window.__keymap || 'pr'] || {})[a] || []).filter(q => (EK.HIDE || []).indexOf(q) < 0)[0]; return k ? EK.label(k, MAC) : ''; };   /* 選單的鍵位提示（鍵位表第一個鍵） */
    function img(p) { const u = fileURL(p); if (!u) return null; let o = imgs.get(u); if (!o) { o = new Image(); o.onload = () => req(); o.onerror = () => { o.bad = true; }; o.src = u; imgs.set(u, o); } return o.complete && !o.bad && o.naturalWidth ? o : null; }
    function req() { if (slip || (drag && drag.cur && (drag.kind === 'trim' || drag.kind === 'roll'))) lfPoke(); if (!raf) raf = requestAnimationFrame(() => { raf = 0; draw(); }); }
    function lfPoke() { try { const ids = slip ? [slip.id] : drag.kind === 'roll' ? [drag.a, drag.b] : [drag.id]; for (const c of liveList()) if (ids.includes(c.id)) { const m = media(c.media), le = liveEdges(c); if (m && le) for (const e of le) liveFrame(m, e.t); } } catch (e) { /* 只是預先要影格 */ } }   /* W3：拖曳時直接要影格，不等 rAF（視窗在背景時 rAF 會停） */

    /* ---------- 選取（多選） ---------- */
    const selIds = () => store.selected ? store.selected() : (store.sel && store.sel.kind === 'story' ? [store.sel.id] : []);
    const isSel = id => selIds().includes(id);
    function selectClips(ids, primary) { if (store.selectMany) store.selectMany(ids, primary); else if (ids.length) store.select('story', primary || ids[ids.length - 1]); else store.select(null); }
    function toggleSel(id) { const cur = selIds(); const has = cur.includes(id); const next = has ? cur.filter(x => x !== id) : cur.concat(id); if (!next.length) store.select(null); else selectClips(next, has ? (store.sel.id === id ? next[next.length - 1] : store.sel.id) : id); }
    function selectAll() { if (selCues.length) { const A = allCues().map(z => ({ id: z.id, k: z.k })); setCues(A, A[0] || null); toast(txf('grpAll', { n: A.length, what: TL_TX.whatCap })); return true; }   /* fix87：選著字幕句時 ⌘A＝全部字幕句 */
      { const gk = store.sel && (store.sel.kind === 'card' || store.sel.kind === 'voice') ? store.sel.kind : null; if (gk && store.selectGroup) { const L = gk === 'card' ? cards() : vos().filter(v => vtr(v) === vtr(vos().find(x => x.id === store.sel.id) || {})); store.selectGroup(gk, L.map(x => x.id), store.sel.id); toast(txf('grpAll', { n: L.length, what: TL_TX[gk === 'card' ? 'whatCard' : 'whatVo'] })); req(); return true; } }   /* fx86：選著字卡／旁白時 ⌘A＝全選那一軌 */
      if (!story().length) { toast(LC.t('reel.timeline.s.selectAll.01')); return true; } selectClips(story().map(c => c.id), store.sel && store.sel.kind === 'story' ? store.sel.id : story()[0].id); toast(LC.t('reel.timeline.c.selectAll.01', { length: (story().length) + '', MOD: MOD + '' })); return true; }

    /* ---------- 鎖定（localStorage reel.lock.<專案>；V1／旁白／音樂可鎖） ---------- */
    const lockKey = () => 'reel.lock.' + (D().proj || D().name || '');
    let locks = new Set();
    function lockLoad() { locks = new Set(); try { for (const k of JSON.parse(localStorage.getItem(lockKey()) || '[]') || []) locks.add(k); } catch (e) {} }
    function lockSave() { try { localStorage.setItem(lockKey(), JSON.stringify([...locks])); } catch (e) {} }
    const locked = k => locks.has(k);
    function lockMsg(k) { toast(LC.t('reel.timeline.c.lockMsg.01', { v: (k === 'v' ? LC.t('reel.timeline.s.lockMsg.01') : k === 'vo' ? LC.t('reel.timeline.s.lockMsg.02') : LC.t('reel.timeline.s.lockMsg.03')) + '' })); }
    function toggleLock(k) { if (locks.has(k)) locks.delete(k); else locks.add(k); lockSave(); toast((locks.has(k) ? LC.t('reel.timeline.s.toggleLock.01') : LC.t('reel.timeline.s.toggleLock.02')) + ({ v: LC.t('reel.timeline.s.lockMsg.01'), vo: LC.t('reel.timeline.s.lockMsg.02'), music: LC.t('reel.timeline.s.lockMsg.03') }[k] || k)); req(); }

    /* ---------- 隱藏聽不到的音軌（同訪談 hideAu.auto；只影響顯示，記在 localStorage） ---------- */
    const hideKey = () => 'reel.hideAu.' + (D().proj || D().name || '');
    let hideAuto = false;
    function hideLoad() { hideAuto = false; try { const j = JSON.parse(localStorage.getItem(hideKey()) || 'null'); hideAuto = !!(j && j.auto); } catch (e) {} }
    function hideSave() { try { localStorage.setItem(hideKey(), JSON.stringify({ auto: hideAuto })); } catch (e) {} }
    const auHidden = k => hideAuto && !!k && !heard(k);
    const auKeys = () => ['orig'].concat(hasMain() ? ['main'] : [], spkL().map(x => 'spk:' + x.id), ['vo'], mus().length ? mus().map(() => 'music') : ['music']);
    function hideCount() { return hideAuto ? auKeys().filter(auHidden).length : 0; }
    let hideSig = '';
    function updHideBtn() { const n = hideCount(), hk = kb1('hide'), sg = n + '|' + hideAuto + '|' + hk; if (sg === hideSig) return; hideSig = sg; bHide.setAttribute('aria-pressed', String(n > 0 || hideAuto)); { const ey = bHide.querySelector('.ey'), off = n > 0 || hideAuto; if (ey) ey.innerHTML = off ? '<path d="M10.733 5.076a10.744 10.744 0 0 1 11.205 6.575 1 1 0 0 1 0 .696 10.747 10.747 0 0 1-1.444 2.49"/><path d="M14.084 14.158a3 3 0 0 1-4.242-4.242"/><path d="M17.479 17.499a10.75 10.75 0 0 1-15.417-5.151 1 1 0 0 1 0-.696 10.75 10.75 0 0 1 4.446-5.143"/><path d="m2 2 20 20"/>' : '<path d="M2.062 12.348a1 1 0 0 1 0-.696 10.75 10.75 0 0 1 19.876 0 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0"/><circle cx="12" cy="12" r="3"/>'; }   /* mon110：Lucide eye（顯示中）／eye-off（有隱藏） */ const c = bHide.querySelector('.badge'); c.hidden = !n; c.textContent = n || '';
      const lb = n ? LC.t('reel.timeline.c.updHideBtn.01', { n: n + '', hk: hk + '' }) : LC.t('reel.timeline.c.updHideBtn.02', { hk: hk + '' }); bHide.title = lb; bHide.setAttribute('aria-label', LC.t('reel.timeline.c.updHideBtn.03', { hk: hk + '' })); }
    function toggleHide() {
      if (hideAuto) { hideAuto = false; toast(LC.t('reel.timeline.s.toggleHide.01')); }
      else { hideAuto = true; const n = hideCount(); toast(n ? LC.t('reel.timeline.c.toggleHide.01', { n: n + '' }) : LC.t('reel.timeline.s.toggleHide.02')); }
      hideSave(); buildBtns(); req(); return true;
    }

    /* ---------- 軌道狀態（S／M：settings.tracks） ---------- */
    const TRK = () => (store.tracks ? store.tracks() : {}) || {};
    const anySolo = () => Object.values(TRK()).some(t => t && t.solo);
    const heard = k => { const t = TRK(); return anySolo() ? !!(t[k] && t[k].solo) : !(t[k] && t[k].mute); };   /* solob：有任何 S 亮＝只聽 S 亮的（＝monitor.js trackHeard） */
    const trkName = k => /^spk:/.test(k) ? spkNm(k) : ({ orig: origName(), main: LC.t('reel.timeline.s.setTrack.01'), vo: LC.t('reel.timeline.s.setTrack.02'), music: LC.t('reel.timeline.s.setTrack.03') }[k]);
    const spkGain = (k, d) => { const t = TRK()[k] || {}, g = d == null ? 0 : Math.max(-40, Math.min(20, Math.round(((+t.gain_db || 0) + d) * 2) / 2)); if (store.setTrack) store.setTrack(k, { gain_db: g });   /* H2c：分軌音量（±1 dB；d＝null 歸零），成片與監視器都照這個 */
      toast(LC.t('reel.timeline.spk.gainSet', { nm: spkNm(k), db: (g > 0 ? '+' : '') + g })); buildBtns(); req(); };
    const dbTxt = g => (g > 0 ? '+' : '') + g + ' dB';
    function setTrack(k, which) { const t = TRK()[k] || {}; const v = !t[which]; if (store.setTrack) store.setTrack(k, { [which]: v });
      toast(trkName(k) + (which === 'solo' ? (v ? LC.t('reel.timeline.s.solo.03') : LC.t('reel.timeline.s.solo.04')) : (v ? LC.t('reel.timeline.s.setTrack.04') : LC.t('reel.timeline.s.setTrack.05')) + LC.t('reel.x.tl.004')) + (/^spk:/.test(k) && heard(k) ? '　' + LC.t('reel.timeline.spk.replace') : '')); buildBtns(); req(); }
    function soloClear() { const T = TRK(); for (const k of Object.keys(T)) if (T[k] && T[k].solo && store.setTrack) store.setTrack(k, { solo: false }); toast(LC.t('reel.timeline.s.solo.08')); buildBtns(); req(); }

    // 版面：每段在故事上的起點／長度（拖曳中用暫時的順序與長度）
    /* W5 #20：片段內輸出秒 → 素材秒（有變速曲線照曲線；逐段表快取，免得每畫一格重算） */
    const SCC = new Map();
    function srcAt(c, tRel) { const cu = c.curve && c.curve.pts ? c.curve : null; if (!cu) return c.in_s + tRel * (c.speed || 1);
      const k = JSON.stringify(cu.pts) + '|' + c.in_s + '|' + c.out_s; let P = SCC.get(k); if (!P) { const SC = window.TLSHARED.SPEEDCURVE; P = SC.pieces(cu, c.in_s, c.out_s); if (SCC.size > 64) SCC.clear(); SCC.set(k, P); }
      const t = tRel * P[P.length - 1][3] * (c.speed || 1) / Math.max(1e-9, c.out_s - c.in_s);   /* 畫出來的長度＝(出−入)／speed；曲線總長通常相同（speed 夾過範圍時等比） */
      for (const [s0, s1, t0, t1] of P) if (t <= t1) return t1 > t0 ? s0 + (Math.max(t, t0) - t0) / (t1 - t0) * (s1 - s0) : s0; return c.out_s; }
    let holdDrawn = null;   /* W5 #29：左緣修剪拖曳中畫出來的位置（測試用） */
    function layout(list) { return store.layoutOf ? store.layoutOf(list, lenOf) : (() => { let t = 0; return list.map(c => { const d = lenOf(c); const o = { c, t, d, ov: 0 }; t += d; return o; }); })(); }
    function liveList() {
      let list = story().slice();
      if (slip) list = list.map(c => c.id === slip.id ? Object.assign({}, c, slip.cur) : c);
      if (drag && drag.kind === 'trim' && drag.cur) list = gapKeep(list.map(c => c.id === drag.id ? Object.assign({}, c, drag.cur) : c), drag);
      if (drag && (drag.kind === 'gain' || drag.kind === 'fade') && drag.cur) list = list.map(c => c.id === drag.id ? Object.assign({}, c, drag.cur) : c);   /* W5 #30：拖音量線／淡入淡出把手 */
      if (drag && drag.kind === 'trdur' && drag.cur) list = list.map(c => c.id === drag.id ? Object.assign({}, c, { trans_in: drag.cur }) : c);   /* fx86：拖轉場塊邊緣 */
      if (drag && drag.kind === 'roll' && drag.cur) list = list.map(c => c.id === drag.a ? Object.assign({}, c, drag.cur.a) : c.id === drag.b ? Object.assign({}, c, drag.cur.b) : c);
      if (drag && drag.kind === 'move' && drag.moving && drag.T != null) list = placeClips(clone(list), drag.group, drag.T, drag.mode);   /* reelgap：拖曳中就畫放開後的結果（覆寫／插入） */
      return list;
    }
    const lead = () => (store.lead ? store.lead() : 0);
    const total = () => { const L = layout(story()); return L.length ? L[L.length - 1].t + L[L.length - 1].d : 0; };
    const span = () => Math.max(total(), T().seconds || 0, 1);


    /* ---------- A8 S5：AI 邊做邊演的舞台（knowledge/設計_AI排片動畫_A8.md §4.1、§7） ----------
       覆蓋 canvas（同尺寸、pointer-events:none、L4）畫飛行中的片段卡／讓位格／落地閃框；時間軸本體只在每一步「落地」那一格同步重畫一次（set）。
       STG.begin(list)＝開始（時間軸改畫 list，通常是排片前的故事）；set(list, hideIds)＝這一步落地後的故事；end()＝結束、回到 store.story；
       drawOp(op, before, after, u, o)＝畫這一步（u 0～1）；rect(id, list)＝那段在畫布上的矩形（CSS px）；follow(t)＝時間軸捲到看得到 t 秒；
       op 的演法：add 卡片沿弧線飛進讓出的空位（0～23% 游標先到、23～86% 飛行、86～100% 落地閃框）、del 縮到 0 寬淡出、move 抬起橫移落下、
       trim 邊緣從舊位置滑到新位置、speed 浮出「1×→1.5×」標籤、其他（trans／mod／card／music）閃一下。 */
    const ov = document.createElement('canvas'); ov.className = 'stageov'; ov.dataset.layer = 'panel-float'; ov.setAttribute('aria-hidden', 'true'); root.appendChild(ov);
    let ovG = null, ovW = 0, ovH = 0, ovD = 1;
    function ovSync() { const w = cv.clientWidth, h = cv.clientHeight, d = devicePixelRatio || 1; if (!w || !h) return null;
      if (!ovG || ovW !== w || ovH !== h || ovD !== d) { ov.width = Math.round(w * d); ov.height = Math.round(h * d); ovW = w; ovH = h; ovD = d; ovG = ov.getContext('2d'); }
      if (ov.style.left !== cv.offsetLeft + 'px') ov.style.left = cv.offsetLeft + 'px'; if (ov.style.top !== cv.offsetTop + 'px') ov.style.top = cv.offsetTop + 'px'; ov.style.width = w + 'px'; ov.style.height = h + 'px';
      ovG.setTransform(d, 0, 0, d, 0, 0); return ovG; }
    const eo = u => 1 - Math.pow(1 - u, 3), eob = u => { const c1 = 1.4, c3 = c1 + 1; return 1 + c3 * Math.pow(u - 1, 3) + c1 * Math.pow(u - 1, 2); };   /* 緩出、緩出＋回彈（≤4px 由幅度控制） */
    const lerp = (a, b, k) => a + (b - a) * k, cl01 = u => Math.max(0, Math.min(1, u));
    function stRect(id, list) { const o = layout(list || story()).find(q => q.c.id === id), r = geo().R.v; if (!o || !r) return null; const x = X(o.t) + GAP / 2, q = vRect(r, o.c); return { x, y: q.y, w: Math.max(1, X(o.t + o.d) - X(o.t) - GAP), h: q.h, c: o.c, t: o.t, d: o.d }; }
    function stCard(g, r, c, o) {   // 片段卡（縮圖＋檔名），像時間軸上的片段；o.alpha／o.lift（抬起陰影）
      o = o || {}; const m = media(c.media), col = ORIENT_COL[m && m.kind === 'image' ? 'img' : (m && m.orient) || 'h'] || ORIENT_COL.h; if (!(r.w > 0.5)) return;
      g.save(); g.globalAlpha = o.alpha == null ? 1 : o.alpha; if (o.lift) { g.shadowColor = 'rgba(0,0,0,.55)'; g.shadowBlur = 14; g.shadowOffsetY = 6; }
      rrect(g, r.x, r.y, r.w, r.h, 3); g.fillStyle = hexA(col, .95); g.fill(); g.shadowColor = 'transparent';
      if (r.w > 6) { g.save(); rrect(g, r.x + 1, r.y + HDR_H, r.w - 2, r.h - HDR_H - 1, 2); g.clip(); const sh = r.h - HDR_H - 1, tw = Math.max(8, sh * oAr()); g.fillStyle = C('--stage'); g.fillRect(r.x + 1, r.y + HDR_H, r.w - 2, sh);
        let s = null; try { tileK = -1; s = tileSrc(m, c, c.in_s); } catch (e) {} if (s) for (let px = r.x + 1; px < r.x + r.w; px += tw) g.drawImage(s[0], s[1], s[2], s[3], s[4], px, r.y + HDR_H, tw, sh); g.restore(); }
      if (r.w > 30) { g.font = '600 10px "Noto Sans TC", system-ui, sans-serif'; g.textBaseline = 'middle'; g.fillStyle = '#fff'; g.save(); g.beginPath(); g.rect(r.x + 4, r.y, r.w - 8, HDR_H); g.clip(); g.fillText(String(c.caption || c.source || c.id).replace(/^.*[\\/]/, ''), r.x + 5, r.y + HDR_H / 2 + 0.5); g.restore(); }
      g.restore(); }
    function stFrame(g, r, a) { if (!r || a <= 0) return; g.save(); g.globalAlpha = a; g.strokeStyle = C('--accent') || '#8ab4ff'; g.lineWidth = 2; rrect(g, r.x - 1, r.y - 1, r.w + 2, r.h + 2, 4); g.stroke(); g.restore(); }
    let navT = 0, stFollowT = null;   /* navT＝使用者最後一次自己捲／縮放／拖捲軸的時間 */
    const stFol = document.createElement('button'); stFol.type = 'button'; stFol.className = 'stagefollow'; stFol.dataset.layer = 'panel-float'; stFol.innerHTML = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 8h10M9 4l4 4-4 4"/></svg><span></span>';
    { const tx = LC.t('aistage.follow'); stFol.title = tx; stFol.setAttribute('aria-label', tx); stFol.querySelector('span').textContent = tx; } root.appendChild(stFol);
    function stArrow(side) { if (!side) { stFol.classList.remove('on'); delete stFol.dataset.side; return; } stFol.dataset.side = side; stFol.classList.add('on'); stFol.style.left = side === 'l' ? (cv.offsetLeft + HEAD_W + 8) + 'px' : ''; stFol.style.right = side === 'r' ? (root.clientWidth - cv.offsetLeft - cv.clientWidth + 12) + 'px' : ''; stFol.style.flexDirection = side === 'l' ? 'row-reverse' : 'row'; stFol.querySelector('svg').style.transform = side === 'l' ? 'scaleX(-1)' : ''; }
    stFol.addEventListener('click', e => { e.stopPropagation(); STG.resumeFollow(); });
    cv.addEventListener('wheel', () => { navT = performance.now(); }, { capture: true, passive: true });
    cv.addEventListener('pointerdown', e => { if (e.button === 1 || e.altKey || e.offsetY > cv.clientHeight - NAV_H - 4) navT = performance.now(); }, true);
    const STG = {
      active: () => !!stageOv,
      begin(list) { stageOv = list.slice(); stageHide = null; ovSync(); draw(); },
      set(list, hide) { stageOv = list; stageHide = hide && hide.length ? new Set(hide) : null; draw(); },   // 落地那一格：本體同步重畫一次（不排 rAF）
      end() { stageOv = null; stageHide = null; stFollowT = null; stArrow(null); STG.clear(); draw(); },
      clear() { const g = ovSync(); if (g) g.clearRect(0, 0, ovW, ovH); ov.style.display = 'none'; },
      rect: stRect,
      client(x, y) { const b = cv.getBoundingClientRect(); return [b.left + x, b.top + y]; },
      follow(t, ms) {   // 時間軸跟著 AI（不改縮放）；使用者最近 3 秒自己捲過／縮放過就不搶畫面，改在邊緣出現「AI 在這」小箭頭（點了恢復跟隨）
        const vis = visW() / view.z, inV = t >= view.x0 && t <= view.x0 + vis * 0.9; stFollowT = t; if (inV) { stArrow(null); return false; }
        if (performance.now() - navT < 3000) { stArrow(t < view.x0 ? 'l' : 'r'); return false; }
        stArrow(null); view.x0 = Math.max(0, t - vis * 0.2); clampView(); return true; },
      resumeFollow() { navT = 0; if (stFollowT != null) STG.follow(stFollowT); req(); },
      arrow: () => stFol.classList.contains('on') ? stFol.dataset.side : null,
      nav() { navT = performance.now(); },
      time(id, list) { const o = layout(list || story()).find(q => q.c.id === id); return o ? o.t : null; },
      drawOp(op, before, after, u, o) {
        o = o || {}; const g = ovSync(); if (!g) return; ov.style.display = 'block'; g.clearRect(0, 0, ovW, ovH); u = cl01(u);
        const id = op.id, rA = stRect(id, after), rB = stRect(id, before), acc = C('--accent') || '#8ab4ff', r = geo().R.v; if (!r) return;
        g.save(); g.beginPath(); g.rect(HEAD_W, 0, ovW - HEAD_W, ovH); g.clip();
        if (op.op === 'add' && rA) {
          const a = 0.23, b = 0.86;
          if (u < b) { g.save(); g.setLineDash([5, 4]); g.strokeStyle = hexA(acc, .8); g.fillStyle = hexA(acc, .12); rrect(g, rA.x, rA.y, rA.w, rA.h, 3); g.fill(); g.stroke(); g.restore(); }   // 讓出的空位
          if (u >= a && u < b) { const p = (u - a) / (b - a), e = eob(p), sx = o.from ? o.from[0] : rA.x, sy = o.from ? o.from[1] : rA.y - 46, w0 = Math.min(rA.w, 64), arc = Math.sin(Math.PI * p) * Math.min(60, Math.abs(sy - rA.y) * 0.4 + 24);
            const cr = { x: lerp(sx, rA.x, e), y: lerp(sy, rA.y, e) - arc, w: lerp(w0, rA.w, e), h: lerp(Math.min(r.h, 52), rA.h, e) }; stCard(g, cr, rA.c, { lift: p < 0.9 }); o.pos = [cr.x + 10, cr.y + 8]; }
          if (u >= b) { stCard(g, rA, rA.c); stFrame(g, rA, 1 - (u - b) / (1 - b)); o.pos = [rA.x + 10, rA.y + 8]; }
          if (u < a) o.pos = o.from ? o.from : [rA.x + 10, rA.y - 38];
        } else if (op.op === 'del' && rB) {
          const e = eo(u), w = rB.w * (1 - e); stCard(g, { x: rB.x, y: rB.y, w, h: rB.h }, rB.c, { alpha: 1 - e * 0.9 }); o.pos = [rB.x + Math.min(10, w), rB.y + 8];
        } else if (op.op === 'move' && rA && rB) {
          const a = 0.18, b = 0.82; let k = u < a ? 0 : u > b ? 1 : eo((u - a) / (b - a)); const x = lerp(rB.x, rA.x, k), lift = u > 0.05 && u < 0.95;
          g.save(); g.setLineDash([4, 4]); g.strokeStyle = hexA(acc, .6); rrect(g, rA.x, rA.y, rA.w, rA.h, 3); g.stroke(); g.restore();
          stCard(g, { x, y: rB.y - (lift ? 6 : 0), w: lerp(rB.w, rA.w, k), h: rA.h }, rA.c, { lift, alpha: .96 }); if (u > b) stFrame(g, rA, 1 - (u - b) / (1 - b)); o.pos = [x + 10, rB.y + 2];
        } else if (op.op === 'trim' && rA && rB) {
          const out = op.after && op.after.out_s !== undefined && !(op.after.in_s !== undefined && op.before && op.before.in_s !== op.after.in_s && op.before.out_s === op.after.out_s), e0 = out ? rB.x + rB.w : rB.x, e1 = out ? rA.x + rA.w : rA.x, k = eo(u), ex = lerp(e0, e1, k);
          g.save(); g.fillStyle = hexA(acc, .22); g.fillRect(Math.min(e0, e1), rA.y, Math.abs(e1 - e0), rA.h); g.fillStyle = acc; g.fillRect(ex - 1.5, rA.y - 2, 3, rA.h + 4);
          g.fillRect(ex - 5, rA.y - 2, 10, 3); g.fillRect(ex - 5, rA.y + rA.h - 1, 10, 3); g.restore(); stFrame(g, rA, u > .8 ? 1 - (u - .8) / .2 : 0); o.pos = [ex, rA.y + rA.h / 2];
        } else if (op.op === 'speed' && rA) {
          const ob = rB && rB.c && rB.c.speed || 1, nw = rA.c.speed || 1, txt = ob + '×→' + nw + '×', k = u < .15 ? eo(u / .15) : 1, al = u > .8 ? 1 - (u - .8) / .2 : 1;
          g.save(); g.globalAlpha = al; g.font = '700 12px "IBM Plex Mono", monospace'; const tw = g.measureText(txt).width + 14, bx = rA.x + Math.max(0, (rA.w - tw) / 2), by = rA.y - 6 - 4 * k; g.translate(bx + tw / 2, by); g.scale(0.6 + 0.4 * k, 0.6 + 0.4 * k);
          rrect(g, -tw / 2, -18, tw, 18, 9); g.fillStyle = acc; g.fill(); g.fillStyle = C('--bg') || '#111'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(txt, 0, -8.5); g.restore(); o.pos = [rA.x + rA.w / 2, rA.y + 6];
        } else if (rA) { stFrame(g, rA, u < .3 ? u / .3 : 1 - (u - .3) / .7); o.pos = [rA.x + 10, rA.y + 8]; }
        g.restore();
      },
    };

    /* ---------- 軌道列 ---------- */
    const mus = () => D().music || [];
    const vos = () => D().voice || [];
    const vtr = v => Math.max(0, Math.min(7, Math.floor(+(v && v.track) || 0)));   /* W6：第幾條旁白軌（0＝A 旁白；錄音撞到舊錄音／回頭重錄會開新的一條） */
    const voN = () => 1 + Math.max(0, ...vos().map(vtr), store.voRec ? vtr(store.voRec) : 0);
    const hasMain = () => !!(D().main_audio && D().main_audio.file);
    const spkL = () => hasMain() ? (D().main_audio.spk || []).filter(x => x && x.file) : [];   /* H2c：講話者分軌（跟著主混音段走；reel_data main_audio.spk） */
    const spkNm = k => { const x = spkL().find(q => 'spk:' + q.id === k); return x ? x.name : k; };
    const origName = () => TX[hasMain() ? 'trkOrig' : 'trkSound'];
    const beatSrc = () => { const gi = gridInfo(); if (gi) return mus().find(m => m.id === gi.music); return mus().find(m => (m.beats || []).length) || null; };
    /* fx3 #21→tr98（作者 2026-11-21）：選到片段＝只有「點的那一軌」×1.5，其他影像／聲音軌 ×0.8（靜音軌 18、字卡、字幕、節拍列不變）；
       點 V1 片段＝只有 V1 放大（連動選取的聲音列不放大）；點 A1／A2 片段＝只有那條聲音軌；選旁白／音樂＝那一列；沒選東西＝全部原高。
       超過可視高＝既有垂直捲動＋growShow。（取代 flow88 C 的絕對高度 72／32／112）
       動畫：時間常數 55ms（約 220ms 到位；減少動態＝直接跳）、進入不延遲、回原高（取消選取）延遲 120ms（滑鼠快速在兩軌間點選時不抖）；軌頭／空白處右鍵「選取軌加高」可關（localStorage reel.trkGrow）。
       GROW.cur／tgt＝各列目前／目標高度（px）；沒有的鍵＝原高。 */
    const GROW = { on: (() => { try { return localStorage.getItem('reel.trkGrow') !== '0'; } catch (e) { return true; } })(), cur: {}, tgt: {}, raf: 0, t: 0, leave: 0, UP: 1.5, DN: 0.8, TAU: 55, LEAVE_MS: 120, H: { V_SEL: 112, V_AUD: 32, A_SEL: 72, A_CLIP: 48, A_OTHER: 20 }, SHORT_AV: 130 };
    const growK = k => k === 'v' || k === 'orig' || k === 'main' || /^vo\d*$/.test(k) || /^mus:/.test(k);
    const gh = (k, nat) => GROW.cur[k] != null ? GROW.cur[k] : nat;
    function availNow() { const H = cv.clientHeight, top = RULER_H + 4, bot = H - NAV_H - 2 - 4; return Math.max(20, bot - top); }
    function natH() {   // 各列原高（沒加高／變矮時的高度）：V1＝可視高扣掉其他列（V_MIN～V_MAX）；聲音軌＝AU_H（靜音＝AU_MUTE_H）
      const fl = rowsNat(0, true), o = { v: Math.max(vMin(), Math.min(vMax(), availNow() - fl.total)) }; for (const r of fl.rows) if (growK(r.k) && r.k !== 'v') o[r.k] = r.h; return o; }
    function growTargets() {
      const t = {}; if (!GROW.on) return t; const sel = store.sel || {}, up = [];
      if (sel.kind === 'voice') { const v = vos().find(x => x.id === sel.id); if (v) { up.push(vtr(v) ? 'vo' + vtr(v) : 'vo'); } }
      else if (sel.kind === 'music') { up.push('mus:' + sel.id); }
      else { const ids = selIds(); if (!ids.length) selRow = null; if (ids.length) up.push(selRow && ids.includes(selRow.id) ? selRow.k : 'v'); }   /* 取消選取就忘掉點的是哪一軌 */   /* tr98（作者）：只有「點的那一軌」放大——點 V1 片段＝只有 V1；點 A1／A2 的片段＝只有那條聲音軌（不再連動 V1＋出聲列）。非點選的選取（鍵盤／右欄）＝V1 */
      if (!up.length) return t; const nat = natH();
      for (const k of Object.keys(nat)) {
        if (k !== 'v' && nat[k] !== AU_H) continue;   // 靜音（18）的聲音軌不動
        t[k] = Math.round(nat[k] * (up.includes(k) ? GROW.UP : GROW.DN));   /* tr98：選到的那一軌 ×1.5、其他軌 ×0.8（取代 flow88 C 的絕對高度 72／32／112） */
      }
      return t; }
    function growSync(force) {
      let tg = growTargets();
      if (!Object.keys(tg).length && Object.keys(GROW.tgt).length && !force && !(window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches) && API.growAnim !== false) {   // 回原高（取消選取）延遲 120ms；這段時間內又選了東西＝取消、直接換目標
        if (!GROW.leave) GROW.leave = setTimeout(() => { GROW.leave = 0; growSync(true); }, GROW.LEAVE_MS); return; }
      if (GROW.leave) { clearTimeout(GROW.leave); GROW.leave = 0; }
      GROW.tgt = tg; const nat = natH(), keys = new Set(Object.keys(GROW.cur).concat(Object.keys(GROW.tgt)));
      if ([...keys].every(k => Math.abs(gh(k, nat[k]) - (GROW.tgt[k] != null ? GROW.tgt[k] : nat[k])) < 0.5)) { for (const k of keys) if (!(k in GROW.tgt)) delete GROW.cur[k]; return; }
      const rm = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
      if (rm || API.growAnim === false) { GROW.cur = Object.assign({}, GROW.tgt); btnSig = ''; req(); return; }
      for (const k of keys) if (GROW.cur[k] == null && nat[k] != null) GROW.cur[k] = nat[k];   // 從原高開始動
      if (!GROW.raf) { GROW.t = performance.now(); GROW.raf = requestAnimationFrame(growStep); } }
    function growStep(now) {
      const dt = Math.min(64, now - GROW.t); GROW.t = now; const a = 1 - Math.exp(-dt / GROW.TAU); let busy = false; const nat = natH(), keys = new Set(Object.keys(GROW.cur).concat(Object.keys(GROW.tgt)));
      for (const k of keys) { const tg = GROW.tgt[k] != null ? GROW.tgt[k] : nat[k]; if (tg == null) { delete GROW.cur[k]; continue; } let c = gh(k, nat[k]); c += (tg - c) * a; if (Math.abs(tg - c) < 0.5) c = tg; else busy = true; if (!(k in GROW.tgt) && c === tg) delete GROW.cur[k]; else GROW.cur[k] = c; }
      draw(); GROW.raf = busy ? requestAnimationFrame(growStep) : 0; if (!busy) growShow(); }
    function growShow() {   /* 動畫完：選到的那列被擠出可視範圍就捲過去 */
      const G = geo(), k = Object.keys(GROW.tgt).filter(q => q !== 'v').sort((x, y) => GROW.tgt[y] - GROW.tgt[x])[0] || (GROW.tgt.v ? 'v' : null), r = k && G.R[k]; if (!r) return;
      if (r.y + r.h > G.bot) { view.y0 += r.y + r.h - G.bot; req(); } else if (r.y < G.top) { view.y0 -= G.top - r.y; req(); } }
    function toggleGrow() { GROW.on = !GROW.on; try { localStorage.setItem('reel.trkGrow', GROW.on ? '1' : '0'); } catch (e) {} growSync(true); }
    /* vmulti（2026-12-04 作者）：正片影像多軌。D().cams（core/reel_data.cam_tracks，順序＝訪談數字鍵順序）≥2 台時，影像列拆成 N 道疊放（V1 在最下面）：
       每段畫在目前用的那台那一道，其他有畫面的機位在同一段位置畫暗色備用塊；命中判定仍看整列的橫向位置（修剪／拖曳／滑移／刀片照舊）。沒有 cams＝跟以前一樣一列。 */
    const camsL = () => D().cams || [], camN = () => { const n = camsL().length; return n >= 2 ? n : 0; }, CAMS = () => window.TLSHARED.CAMS;
    const camIdx = c => { const i = c ? CAMS().of(camsL(), c.media) : -1; return i < 0 ? 0 : i; };   /* 不是攝影機的片段（片頭、插入的素材）畫在 V1 */
    const camNm = i => { const c = camsL()[i]; return c ? (c.key === 'wide' ? LC.t('reel.cam.wide') : c.name || c.key) : ''; };
    const camLb = i => 'V' + (i + 1) + ' ' + camNm(i);
    const vMin = () => camN() ? camN() * LANE_MIN + (camN() - 1) * LANE_GAP : V_MIN, vMax = () => camN() ? camN() * LANE_MAX + (camN() - 1) * LANE_GAP : V_MAX;
    function laneOf(vR, i) { const n = camN(); if (!n || !vR) return vR; const lh = (vR.h - (n - 1) * LANE_GAP) / n, y0 = vR.y + (n - 1 - i) * (lh + LANE_GAP), y = Math.round(y0); return { kind: 'v', k: 'v', lane: i, y, h: Math.round(y0 + lh) - y }; }
    const vRect = (vR, c) => camN() && vR && vR.lane == null ? laneOf(vR, camIdx(c)) : vR;
    const laneAt = (vR, py) => { const n = camN(); return !n || !vR ? -1 : Math.max(0, Math.min(n - 1, n - 1 - Math.floor((py - vR.y) / (vR.h / n)))); };
    const camAvC = new Map(); let ghov = null, ghovK = null;   /* ghov＝滑鼠停在哪一塊備用塊 { id, lane, sw: 在換機位圖示上 } */
    function camAvail(c) { const k = c.media + '|' + c.in_s + '|' + c.out_s + '|' + (c.curve && c.curve.pts ? 1 : 0), L = camsL(), h = camAvC.get(c.id); if (h && h.k === k && h.L === L) return h.a; if (camAvC.size > 6000) camAvC.clear(); const a = CAMS().avail(c, L, media); camAvC.set(c.id, { k, L, a }); return a; }
    function camSwitch(to, ids) {   /* 選到的片段（沒選＝播放頭所在那段）換成第 to 台（0 起）在同一刻的畫面；不自動合併相鄰同機位的段落；一次＝一步復原 */
      const CL = camsL(); if (!camN()) return false;
      if (!CL[to]) { toast(LC.t('reel.cam.bad', { n: (to + 1) + '' })); return true; }
      if (locked('v')) { lockMsg('v'); return true; }
      if (!ids || !ids.length) ids = selIds();
      if (!ids.length) { const pt = store.view ? store.view.t || 0 : 0, o = layout(story()).find(q => pt >= q.t - 1e-6 && pt < q.t + q.d - 1e-6); if (o) ids = [o.c.id]; }
      if (!ids.length) { toast(LC.t('reel.cam.pick')); return true; }
      const nm = camLb(to), set = new Set(ids), why = {}; let done = 0;
      store.edit(LC.t('reel.cam.undo', { name: nm }), s => { for (let i = 0; i < s.length; i++) { if (!set.has(s[i].id)) continue; const r = CAMS().switch(s[i], CL, media, to); if (r.clip) { s[i] = r.clip; done++; } else why[r.why] = (why[r.why] || 0) + 1; } });
      const miss = ids.length - done - (why.same || 0), wk = why.none ? 'none' : why.curve ? 'curve' : why.nocam ? 'nocam' : why.same ? 'same' : '';   /* 本來就在那台的段不算「沒換」 */
      if (done && miss) toast(LC.t('reel.cam.part', { n: done + '', name: nm, m: miss + '' }));
      else if (done) toast(done > 1 ? LC.t('reel.cam.doneN', { n: done + '', name: nm }) : LC.t('reel.cam.done', { name: nm }));
      else if (wk) toast(LC.t('reel.cam.' + wk, { name: nm }));
      req(); return true;
    }
    const ovLabel = t => { const n = camN(), m = /^v(\d+)$/i.exec(t.id); return n && m ? 'V' + (+m[1] - 1 + n) : t.id.toUpperCase(); };   /* 疊加軌的顯示編號排在攝影機軌上面（資料的軌 id 不變） */
    function rowsNat(vH, flat) {                                       // y＝相對軌道區頂（未捲動）；flat＝不套 #21 的加高／變矮
      const out = []; let y = 0; let na = 0; const add = (r, h) => { if (r.trk && auHidden(r.trk)) return; if (r.trk && h === AU_H && (TRK()[r.trk] || {}).mute) h = AU_MUTE_H; else if (!flat && h === AU_H) h = Math.round(gh(r.k, AU_H)); r.y = y; r.h = h; out.push(r); y += h + ROW_GAP; };   /* 隱藏的音軌不畫列（編號照原本） */
      add({ k: 'card', kind: 'card', label: '', name: LC.t('reel.timeline.s.rowsNat.02') }, CARD_LANE * Math.max(1, cardLanes().n) + 4);   /* kacha-44：重疊的字卡上下並排；fix87：道數不設上限（舊版最多 3 道、再多疊在第 3 道看不到），列跟著長高、軌道區可上下捲 */
      add({ k: 'cap', kind: 'cap', label: '', name: LC.t('reel.timeline.s.rowsNat.03') }, CAP_H);
      for (const t of ovTrk().slice().reverse()) add({ k: 'ov:' + t.id, kind: 'ov', tid: t.id, label: ovLabel(t), name: LC.t('reel.ov.rowName') }, OV_H);   /* A5（D3 甲）：疊加軌在字幕下、V1 上，上面的軌疊在上面 */
      add({ k: 'v', kind: 'v', label: camN() ? '' : 'V1', name: LC.t('reel.timeline.s.rowsNat.01'), lock: 'v' }, vH);
      add({ k: 'orig', kind: 'orig', label: 'A' + (++na), name: origName(), trk: 'orig' }, AU_H);   /* W11a #15：單機短片只有一條「聲音」；多機（有主混音）才拆 A1 原始聲音／A2 主混音 */
      if (hasMain()) add({ k: 'main', kind: 'main', label: 'A' + (++na), name: LC.t('reel.timeline.s.setTrack.01'), trk: 'main' }, AU_H);
      for (const x of spkL()) { const g = +(TRK()['spk:' + x.id] || {}).gain_db || 0; add({ k: 'spk:' + x.id, kind: 'spk', sid: x.id, label: 'A' + (++na), name: x.name + (g ? ' ' + dbTxt(g) : ''), trk: 'spk:' + x.id }, AU_H); }   /* H2c：每位講話者一列（預設靜音） */
      for (let i = 0; i < voN(); i++) add({ k: i ? 'vo' + i : 'vo', kind: 'vo', vt: i, label: 'A' + (++na), name: i ? LC.t('reel.timeline.c.rowsNat.01', { v: (i + 1) + '' }) : LC.t('reel.timeline.s.setTrack.02'), trk: 'vo', lock: 'vo' }, AU_H);   /* W6：每條旁白軌一列（靜音／鎖定共用） */
      const M = mus(); if (!M.length) add({ k: 'mus:', kind: 'mus', id: null, label: 'A' + (++na), name: LC.t('reel.timeline.s.setTrack.03'), trk: 'music', lock: 'music', i: -1 }, AU_H);
      { const nM = M.filter(x => x.kind !== 'sfx').length, nS = M.length - nM; let iM = 0, iS = 0; M.forEach((a, i) => { const sfx = a.kind === 'sfx', nm = sfx ? (nS > 1 ? LC.t('reel.timeline.c.rowsNat.02', { v: (++iS) + '' }) : LC.t('reel.timeline.s.rowsNat.04')) : (nM > 1 ? LC.t('reel.timeline.c.rowsNat.03', { v: (++iM) + '' }) : LC.t('reel.timeline.s.setTrack.03')); add({ k: 'mus:' + a.id, kind: 'mus', id: a.id, i, label: 'A' + (++na), name: nm, trk: 'music', lock: 'music' }, AU_H); }); }   /* ui87：聲音庫的音效列名「音效」 */
      if (M.length) add({ k: 'beat', kind: 'beat', label: '', name: LC.t('reel.timeline.s.rowsNat.05') }, BEAT_H);
      return { rows: out, total: Math.max(0, y - ROW_GAP) };
    }
    function geo() {
      const W = cv.clientWidth, H = cv.clientHeight; const top = RULER_H + 4, navY = H - NAV_H - 2, bot = navY - 4; const avail = Math.max(20, bot - top);
      const fixed = rowsNat(0, true).total;                            // V 軌高 0 時其他列的總高（原高）
      const vH = Math.round(gh('v', Math.max(vMin(), Math.min(vMax(), avail - fixed))));   /* fx3 #21／flow88 C：V1 目前高度（沒加高／變矮＝V_MIN～V_MAX 之間的原高） */
      const { rows, total: th } = rowsNat(vH); const maxY = Math.max(0, Math.ceil(th - avail)); view.y0 = Math.max(0, Math.min(maxY, Math.round(view.y0 || 0)));
      for (const r of rows) r.y += top - view.y0;
      const R = {}; for (const r of rows) R[r.k] = r;
      return { W, H, top, bot, navY, rows, R, maxY, vRow: R.v };
    }
    const rowAt = (G, py) => py >= G.top && py < G.bot ? G.rows.find(r => py >= r.y && py < r.y + r.h + ROW_GAP) || null : null;

    /* ---------- 音樂與節拍 ---------- */
    const musLen = a => Math.max(0.1, (a.dur || ((a.beats || []).length ? a.beats[a.beats.length - 1] + 1 : 30)) - (a.in_s || 0));
    const voLen = v => Math.max(0.05, (v.out_s != null ? v.out_s : v.dur || 1) - (v.in_s || 0));
    function beatsOf(a) {                                              // [{t:故事秒, i:原拍序, down}]；in_s 之前、dur 之後的拍不算
      const bs = a.beats || [], ds = (a.downbeats || []).slice().sort((x, y) => x - y), out = []; const in0 = a.in_s || 0, st = a.start_s || 0, end = a.dur || Infinity; let j = 0;
      for (let i = 0; i < bs.length; i++) { const b = bs[i]; while (j < ds.length && ds[j] < b - 0.02) j++; const down = j < ds.length && Math.abs(ds[j] - b) <= 0.02;
        if (b < in0 - 1e-6 || b > end + 1e-6) continue; out.push({ t: st + b - in0, i, down }); }
      return out;
    }
    let giKey = '', giVal = null;
    function gridInfo() {                                              // 剪輯格；沒設定或那條音樂沒拍點＝null
      const bg = D().beat_grid; if (!bg || !bg.music) return null; const a = mus().find(m => m.id === bg.music); if (!a || !(a.beats || []).length) return null;
      const key = [a.id, a.start_s, a.in_s, a.dur, a.beats.length, a.beats[0], (a.downbeats || []).length, bg.every, bg.offset].join('|'); if (key === giKey) return giVal;
      const B = beatsOf(a), every = Math.max(1, Math.round(bg.every) || 2), off = Math.max(0, Math.round(bg.offset) || 0);
      const starts = B.filter(b => b.i >= off && (b.i - off) % every === 0).map(b => b.t); let beats = B.map(b => b.t);
      if (starts.length && starts[0] > 1e-6) { const ds = []; for (let k = 1; k < starts.length; k++) ds.push(starts[k] - starts[k - 1]); ds.sort((x, y) => x - y);
        const cell = ds.length ? ds[ds.length >> 1] : Infinity, f0 = starts[0];
        if (f0 < cell / 2) { starts[0] = 0; beats = beats.map(t => Math.abs(t - f0) < 1e-9 ? 0 : t); } else { starts.unshift(0); beats.unshift(0); } }
      giKey = key; giVal = { music: a.id, every, offset: off, B, beats, starts }; return giVal;
    }
    function snapBeat(t, px) { const gi = gridInfo(); if (!gi) return null; let best = null, bd = px / view.z + 1e-9; for (const b of gi.beats) { const d = Math.abs(b - t); if (d <= bd) { bd = d; best = b; } } return best; }
    function nearestStart(t) { const gi = gridInfo(); if (!gi || !gi.starts.length) return null; let best = null, bd = Infinity; for (const s of gi.starts) { const d = Math.abs(s - t); if (d < bd) { bd = d; best = s; } } return best; }
    function nextStart(t) { const gi = gridInfo(); if (!gi) return null; for (const s of gi.starts) if (s >= t + MIN_S - 1e-6) return s; return null; }
    function editMusic(label, fn) {                                    // 外框有 store.editMusic 就走它（復原點＋存檔）；沒有就就地改（mock／舊外框）
      if (store.editMusic) return store.editMusic(label, fn);
      const d = D(); d.music = d.music || []; d.beat_grid = d.beat_grid || { music: null, every: 2, offset: 0 };
      const before = JSON.stringify([d.music, d.beat_grid]); try { fn(d.music, d.beat_grid); } catch (e) { console.error('[timeline] editMusic「' + label + '」失敗', e); return false; }
      if (JSON.stringify([d.music, d.beat_grid]) === before) return false; store.emit('music', { label }); req(); return true;
    }
    function editVoice(label, fn) { if (store.editVoice) return store.editVoice(label, fn); const d = D(); d.voice = d.voice || []; const r = fn(d.voice); if (Array.isArray(r)) d.voice = r; store.emit('music', { label }); req(); return true; }
    function fitLen(c, m, d, shift) {
      const sp = c.speed || 1, need = d * sp; if (!m || m.kind === 'image' || !m.dur) { c.out_s = r4(c.in_s + need); return true; }
      if (c.in_s + need <= m.dur + 1e-4) { c.out_s = r4(Math.min(m.dur, c.in_s + need)); return true; }
      if (shift && m.dur >= need - 1e-4) { c.in_s = r4(Math.max(0, m.dur - need)); c.out_s = r4(m.dur); return true; }
      if (shift) { c.in_s = 0; c.out_s = r4(m.dur); } return false;
    }
    const L0 = HEAD_W + PAD;
    const X = t => L0 + (t - view.x0) * view.z, tOf = px => view.x0 + (px - L0) / view.z;
    const visW = () => Math.max(1, cv.clientWidth - L0 - PAD);

    function fit() { const W = cv.clientWidth; if (!W) return; view.z = visW() / (span() * 1.06); view.x0 = 0; clampView(); }
    function clampView() { const vis0 = visW(); window.TLSHARED.clampView(view, { vis0, zmin: vis0 / (span() * 2), zmax: fps() * 16, z0: vis0 / (span() * 1.06), end: span() * 1.1 }); }   /* 縮放上限 fps×16 px/s（訪談另給 400） */

    const oAr = () => (window.ReelOverlay && window.ReelOverlay.canvas ? window.ReelOverlay.canvas().ar : 9 / 16);   /* H1：成片比例（直式 9:16、橫式 16:9） */
    // 縮圖條取某秒的格子；裁成成片比例（照 crop.cx/cy/zoom）
    let tileK = -1, firstK = -1;   // 測試用：最近一次畫的片段本體第一格對應的 strip 格索引
    function tileSrc(m, c, srcT) {
      const st = m && m.kind !== 'image' ? fixRot(img(m.strip), m, m.strip_n || 10) : null;
      if (st) { const n = m.strip_n || 10; const tw = st.width / n, th = st.height; const k = Math.max(0, Math.min(n - 1, Math.floor((srcT / (m.dur || 1)) * n))); tileK = k; return crop916(st, k * tw, 0, tw, th, c.crop); }
      const tb = m ? fixRot(img(m.thumb), m, 1) : null; if (tb) return crop916(tb, 0, 0, tb.width, tb.height, c.crop);
      return null;
    }
    const rotC = new Map();
    function fixRot(im, m, n) {
      if (!im) return null; const W0 = im.naturalWidth, H0 = im.naturalHeight; const r = ((m.rot || 0) % 360 + 360) % 360;
      const tw = W0 / n, th = H0; const want = (m.disp_w || 0) >= (m.disp_h || 0), have = tw >= th;
      if (!(r === 90 || r === 270) || want === have || !m.disp_w || !m.disp_h) return { im, width: W0, height: H0, raw: true };
      const key = im.src + '|' + r + '|' + n; let cvs = rotC.get(key);
      if (!cvs) { cvs = document.createElement('canvas'); cvs.width = Math.round(th * n); cvs.height = Math.round(tw); const g = cvs.getContext('2d');
        for (let k = 0; k < n; k++) { g.save(); g.translate(k * th + th / 2, tw / 2); g.rotate(r * Math.PI / 180); g.drawImage(im, k * tw, 0, tw, th, -tw / 2, -th / 2, tw, th); g.restore(); }
        rotC.set(key, cvs); }
      return { im: cvs, width: cvs.width, height: cvs.height };
    }
    function crop916(im, sx, sy, sw, sh, cr) {
      cr = cr || {}; const zoom = Math.max(1, cr.zoom || 1), cx = cr.cx == null ? 0.5 : cr.cx, cy = cr.cy == null ? 0.5 : cr.cy; let w, h;
      const A = oAr(); if (sw / sh > A) { h = sh; w = sh * A; } else { w = sw; h = sw / A; }
      w /= zoom; h /= zoom; let x = sx + cx * sw - w / 2, y = sy + cy * sh - h / 2; x = Math.max(sx, Math.min(sx + sw - w, x)); y = Math.max(sy, Math.min(sy + sh - h, y));
      return [im.im || im, x, y, w, h];
    }
    /* W3（list #28，2026-11-17 作者）：滑移／修剪拖曳中，被拖的那一側縮圖顯示「那一格」的真實畫面（縮圖條約每秒一格，小幅拖動看不出變化）。
       來源＝代理檔（沒有才用原檔），一個隱藏 <video> 依序 seek：同時只解一格、拖動中只留「最新要的那格」（中間的直接丟掉），解好畫進小 canvas 快取（最多 LF_MAX 格），
       然後 req()（rAF 合併，每個畫面最多重畫一次）。還沒解好先用最近一格／縮圖條，不等待、不擋拖曳。解不了（例如 4:2:2 10-bit）的素材記下來，之後只用縮圖條。 */
    const LF = { v: null, src: null, mid: null, want: null, busy: false, cache: new Map(), bad: new Set(), last: null, wd: 0, n: 0 }, LF_MAX = 90, LF_H = 120;
    const lfKey = (mid, t) => mid + '@' + Math.round(t * 50);
    function liveFrame(m, t) {
      if (!m || m.kind === 'image' || !m.dur || LF.bad.has(m.id) || !(m.proxy || m.abs)) return null;
      t = Math.max(0, Math.min(m.dur - 0.02, t)); const k = lfKey(m.id, t), hit = LF.cache.get(k);
      if (hit) { LF.cache.delete(k); LF.cache.set(k, hit); return hit; }
      LF.want = { m, t, k }; lfPump();
      return LF.last && LF.last.mid === m.id ? LF.last.cv : null;
    }
    function lfDone(ok) { clearTimeout(LF.wd); LF.busy = false; if (ok) req(); if (LF.want) setTimeout(lfPump, 0); }
    function lfPump() {
      if (LF.busy || !LF.want) return; const w = LF.want; LF.want = null; if (LF.cache.has(w.k) || LF.bad.has(w.m.id)) return;
      const src = fileURL(w.m.proxy || w.m.abs); if (!src) return;
      let v = LF.v; if (!v) { v = LF.v = document.createElement('video'); v.muted = true; v.preload = 'auto'; v.playsInline = true; v.disablePictureInPicture = true; }
      LF.busy = true; LF.wd = setTimeout(() => { LF.src = null; lfDone(false); }, 2500);   /* 卡住保險：2.5 秒沒回就放掉（下次重新載入） */
      const grab = () => { try {
          const vw = v.videoWidth, vh = v.videoHeight; if (!vw || !vh) { lfDone(false); return; }
          const r = ((w.m.rot || 0) % 360 + 360) % 360, wantP = (w.m.disp_w || vw) < (w.m.disp_h || vh), haveP = vw < vh, turn = (r === 90 || r === 270) && wantP !== haveP;   /* 播放器沒套旋轉才自己轉（同 fixRot） */
          const sw = Math.max(2, Math.round(LF_H * vw / vh)), cv0 = document.createElement('canvas'); cv0.width = turn ? LF_H : sw; cv0.height = turn ? sw : LF_H; const g = cv0.getContext('2d');
          if (turn) { g.translate(cv0.width / 2, cv0.height / 2); g.rotate(r * Math.PI / 180); g.drawImage(v, -sw / 2, -LF_H / 2, sw, LF_H); } else g.drawImage(v, 0, 0, sw, LF_H);
          LF.cache.set(w.k, cv0); while (LF.cache.size > LF_MAX) LF.cache.delete(LF.cache.keys().next().value); LF.last = { mid: w.m.id, cv: cv0, t: w.t }; LF.n++; lfDone(true);
        } catch (e) { LF.bad.add(w.m.id); lfDone(false); } };
      const go = () => { v.onseeked = grab; const tt = Math.max(0, Math.min(w.t, (v.duration || w.t + 1) - 0.01)); if (Math.abs(v.currentTime - tt) < 1e-3 && v.readyState >= 2) grab(); else v.currentTime = tt; };
      if (LF.src !== src) { LF.src = src; LF.mid = w.m.id; v.onloadeddata = () => { v.onloadeddata = null; go(); }; v.onerror = () => { LF.bad.add(w.m.id); LF.src = null; lfDone(false); }; v.src = src; v.load(); }
      else go();
    }
    /* 拖曳中的片段：哪一側要用即時影格（in＝開頭那格、out＝結尾那格）。回 [{side, t}]（素材秒） */
    function liveEdges(c) {
      if (slip && slip.id === c.id) return [{ side: 'in', t: slip.cur.in_s }];
      if (!drag || !drag.cur) return null; const f = fps(), sp = c.speed || 1;
      if (drag.kind === 'trim' && drag.id === c.id) return [drag.side === 'in' ? { side: 'in', t: c.in_s } : { side: 'out', t: c.out_s - sp / f }];
      if (drag.kind === 'roll' && drag.a === c.id) return [{ side: 'out', t: c.out_s - sp / f }];
      if (drag.kind === 'roll' && drag.b === c.id) return [{ side: 'in', t: c.in_s }];
      return null;
    }
    function speechFor(c, m) {                                       // 字幕優先；沒有就找這段時間的語音（窗口 note 的「說話：…」），再沒有就整支素材的 speech
      if (c.caption) return { text: c.caption, cap: true };
      if (m && m.windows) { let best = null, ov = 0; for (const w of m.windows) { const o = Math.min(c.out_s, w.t + w.dur) - Math.max(c.in_s, w.t); if (o > ov && /說話[:：]/.test(w.note || '')) { ov = o; best = w; } } if (best) return { text: best.note.split(/說話[:：]/).pop().split(/[；;]/)[0].trim(), cap: false }; }
      return { text: (m && m.speech) || '', cap: false };
    }
    const srcOf = c => (store.audioSrc ? store.audioSrc(c) : (media(c.media) && media(c.media).has_audio !== false ? 'clip' : 'none'));
    /* 字幕列資料（#23-1）：這段的字幕 → [{t0, t1, text}] 故事秒。captions_auto（素材秒）照入點／速度換算；手動 c.caption＝整段一句。之後字幕來源改了只換這個函式 */
    function capCues(c, o) { const sp = c.speed || 1, out = [];
      if (Array.isArray(c.captions_auto) && c.captions_auto.length) { const live = drag && drag.cur ? (drag.kind === 'cap' && drag.id === c.id ? drag.cur : drag.kind === 'capg' ? drag.cur[c.id] || null : null) : null; c.captions_auto.forEach((q0, k) => { const q = live && live[k] ? live[k] : q0; const a = Math.max(c.in_s, +q.t0 || 0), b = Math.min(c.out_s, +q.t1 || 0); if (b > a && q0.text) out.push({ t0: o.t + (a - c.in_s) / sp, t1: o.t + (b - c.in_s) / sp, text: String(q0.text), k, tm: Array.isArray(q0.o), hide: q0.hide === true, card: q0.card || null }); }); }
      else if (c.caption) out.push({ t0: o.t, t1: o.t + o.d, text: String(c.caption), k: -1 });
      return out; }
    /* 字幕列可編輯（2026-11-11 作者，同訪談）：逐句字幕（captions_auto）點＝選取＋跳到那句；拖左右邊緣＝調起訖（碰到鄰句推著走，各至少 0.2 秒、不超出這段）；拖中間＝移動（不越過鄰句）；
       雙擊＝原地改字（capInline）；Delete／右鍵＝刪這句。直接改 story[].captions_auto（素材秒），store.edit 可復原。手打的整段字幕（caption）沒有時間可調，照舊。 */
    let selCues = [], cueAnchor = null; const CAP_MIN = 0.2;   /* fix87：字幕逐句多選（跟字卡一致）：[{id, k}]；⌘點加減、Shift 範圍、從字幕列空白處框選、⌘A 全選、一起拖／刪／複製；store.capSel＋'capsel' 事件給右欄 */
    const cueSel = (id, k) => selCues.some(z => z.id === id && z.k === k);
    function setCues(L, anchor) { selCues = L || []; if (anchor !== undefined) cueAnchor = anchor; store.capSel = selCues.slice(); store.emit('capsel', store.capSel); req(); }
    function allCues() { const out = []; for (const o of layout(story())) for (const q of capCues(o.c, o)) if (q.k >= 0) out.push({ id: o.c.id, k: q.k, t0: q.t0, t1: q.t1 }); return out; }
    function capHit(o, t) { const px = 5 / view.z; let best = null;
      for (const q of capCues(o.c, o)) { if (t < q.t0 - px || t > q.t1 + px) continue; const dl = Math.abs(t - q.t0), dr = Math.abs(t - q.t1), wide = (q.t1 - q.t0) * view.z >= 16 && q.k >= 0 && !q.card, inside = t >= q.t0 && t < q.t1;
        const part = wide && dl <= px && dl <= dr ? 'l' : wide && dr <= px ? 'r' : inside ? 'm' : null; if (!part) continue; const sc = part === 'm' ? px * 2 : Math.min(dl, dr); if (!best || sc < best.sc) best = { q, part, sc }; }
      return best; }
    /* 隱藏字幕（監視器與輸出不畫、時間軸變淡加斜線、句子留著）：list＝[{id,k}]（沒給＝字幕列選取的）；hide 沒給＝全都藏著才取消，否則全藏。一個復原點 */
    const capRaw = z => { const c = story().find(x => x.id === z.id); return c && c.captions_auto && c.captions_auto[z.k]; };
    const capAllHidden = L => L.length > 0 && L.every(z => (capRaw(z) || {}).hide === true);
    function capSetHidden(list, hide) {
      const L = (list || selCues).filter(capRaw); if (!L.length) { toast(LC.t('reel.cap.pickFirst')); return true; } if (locked('v')) { lockMsg('v'); return true; }
      if (hide == null) hide = !capAllHidden(L); const ch = L.filter(z => (capRaw(z).hide === true) !== !!hide); if (!ch.length) return true;
      store.edit(LC.t(hide ? 'reel.cap.undoHide' : 'reel.cap.undoUnhide'), s => { for (const z of ch) { const c = s.find(x => x.id === z.id), q = c && c.captions_auto && c.captions_auto[z.k]; if (!q) continue; if (hide) q.hide = true; else delete q.hide; } });
      toast(LC.t(hide ? 'reel.cap.hidDone' : 'reel.cap.shownDone', { n: ch.length + '', mod: MOD + '' })); req(); return true; }
    /* reelcard：右鍵「轉成字卡…」（左欄字卡庫挑樣式）／「轉回字幕」／「選取字卡」；L＝[{id,k}] */
    function capCardItems(L, pre) {
      const to = L.filter(z => { const q = capRaw(z); return q && !q.card; }), ks = store.capCardsOf ? store.capCardsOf(L) : [], out = [];
      out.push({ label: to.length > 1 ? LC.t('reel.capcard.toN', { n: to.length + '' }) : LC.t('reel.capcard.to'), title: LC.t('reel.capcard.toTip'), act: 'capq.tocard', disabled: !to.length || locked('v'), run: () => { if (pre) pre(); store.capConvStart(to); } });
      if (ks.length) out.push({ label: LC.t('reel.capcard.backAct'), title: LC.t('reel.capcard.backTip'), act: 'capq.back', disabled: locked('v'), run: () => store.capFromCard(ks) },
        { label: LC.t('reel.capcard.selCard'), act: 'capq.selcard', run: () => { if (ks.length > 1) store.selectGroup('card', ks); else store.select('card', ks[0]); } });
      return out; }
    function capClipItems(cs) {   /* 片段右鍵：這段（這幾段）的字幕一次隱藏／取消 */
      const L = []; for (const c of cs) (c.captions_auto || []).forEach((q, k) => L.push({ id: c.id, k })); if (!L.length) return [];
      const all = capAllHidden(L); return [{ label: LC.t(all ? 'reel.cap.clipUnhide' : 'reel.cap.clipHide'), title: LC.t('reel.cap.hideTip'), act: 'cap.hideclip', disabled: locked('v'), run: () => capSetHidden(L, !all) }, '-']; }
    function capReset(id, k) {   /* 還原時間：回到第一次調整前的起訖（o）；k＝null＝這段全部。鄰句沒還原、會撞到時收在鄰句邊上（還留著記號，可再還原） */
      const c0 = story().find(x => x.id === id), L0 = c0 && c0.captions_auto || [], ks = (k == null ? L0.map((z, i) => i) : [k]).filter(i => L0[i] && Array.isArray(L0[i].o));
      if (!ks.length) { toast(k == null ? LC.t('reel.timeline.s.capReset.01') : LC.t('reel.timeline.s.capReset.02')); return false; } if (locked('v')) { lockMsg('v'); return false; }
      store.edit(k == null ? LC.t('reel.timeline.s.capReset.03') : LC.t('reel.timeline.s.capReset.04'), s => { const c = s.find(x => x.id === id); if (!c || !c.captions_auto) return; const A = c.captions_auto, all = k == null;
        for (const i of ks) { const z = A[i]; if (!z || !Array.isArray(z.o)) continue; const pv = A[i - 1], nx = A[i + 1], pE = pv ? (all && Array.isArray(pv.o) ? pv.o[1] : pv.t1) : -Infinity, nS = nx ? (all && Array.isArray(nx.o) ? nx.o[0] : nx.t0) : Infinity;
          const a = Math.max(z.o[0], pE), b = Math.min(z.o[1], nS); if (b - a < CAP_MIN) continue; z.t0 = r4(a); z.t1 = r4(b); if (Math.abs(z.o[0] - z.t0) < 1e-3 && Math.abs(z.o[1] - z.t1) < 1e-3) delete z.o; } });
      toast(LC.t('reel.timeline.c.capReset.02', { v: (k == null ? LC.t('reel.timeline.c.capReset.01', { length: ks.length + '' }) : LC.t('reel.timeline.s.capReset.05')) + '', MOD: MOD + '' })); req(); return true; }
    function capEditText(id, k) { store.select('story', id); if (store.drawer && store.drawer() !== 'cap') store.drawer('cap', true); setTimeout(() => { const e = document.querySelector('#rDrCap [data-sid="' + String(id).replace(/"/g, '') + '"] [data-ca="' + k + '"]'); if (e) { e.scrollIntoView({ block: 'center' }); e.focus(); if (e.select) e.select(); } else toast(LC.t('reel.timeline.s.capEditText.01')); }, 150); }   /* kacha-49：逐句字幕搬到左欄「字幕」面板 */
    /* 雙擊字幕條＝就地編輯（框在條的下方，放不下改上方；長句整句看得到）；已轉字卡的句子＝打開那張字卡改字 */
    store.capLocked = () => { if (!locked('v')) return false; lockMsg('v'); return true; };
    function capInline(id, k) {
      const c = story().find(x => x.id === id), q = c && k >= 0 && c.captions_auto && c.captions_auto[k];
      if (q && q.card && store.capOpenCard(q.card)) return;
      if (locked('v')) { lockMsg('v'); return; }
      store.select('story', id); if (k >= 0) setCues([{ id, k }], { id, k });
      store.capEdit({ id, k, mode: 'tl', place: (box, ta) => { const o = layout(story()).find(p => p.c.id === id), cu = o && capCues(o.c, o).find(z => z.k === k), r = geo().R.cap, cr = cv.getBoundingClientRect(); if (!cu || !r) return;
        const x0 = cr.left + Math.max(HEAD_W, X(cu.t0)), x1 = cr.left + X(cu.t1), w = Math.round(Math.min(innerWidth - 16, Math.max(320, Math.min(560, x1 - x0))));
        box.style.width = w + 'px'; box.style.left = Math.round(Math.max(8, Math.min(innerWidth - w - 8, x0))) + 'px'; ta.style.height = 'auto'; ta.style.height = (ta.scrollHeight + ta.offsetHeight - ta.clientHeight) + 'px';
        const h = box.offsetHeight, below = cr.top + r.y + r.h + 4; box.style.top = Math.round(Math.max(8, below + h <= innerHeight - 8 ? below : cr.top + r.y - h - 4)) + 'px'; } });
    }
    /* 素材自帶聲音的波形（#23-3）：reel_edit audio_probe 回的 peaks（整支 600 點、0～1，reel/peaks/ 快取）；第一次用到才背景要，一次一支 */
    const PK = new Map(); let pkBusy = false;
    function peaksOf(m) { if (!m || !m.abs || m.kind === 'image' || m.has_audio === false) return null; const v = PK.get(m.abs); if (v !== undefined) return v; if (!pkBusy && window.APP && window.APP.call) { pkBusy = true; PK.set(m.abs, 0);
        window.APP.call('reel_edit', { op: 'audio_probe', file: m.abs }).then(j => { PK.set(m.abs, j && j.ok && Array.isArray(j.peaks) && j.peaks.length > 1 ? { pk: j.peaks, dur: j.dur || m.dur } : null); }, () => PK.set(m.abs, null)).finally(() => { pkBusy = false; req(); }); }
      return null; }
    function clipWave(g, c, m, o, x0, w, yb, hh, col) { const P = peaksOf(m); if (!P || !P.pk || !(P.dur > 0) || w < 4) return; const n = P.pk.length, sp = c.speed || 1, ev = volEnv(c, o); g.fillStyle = col;
      for (let px = Math.max(x0, HEAD_W); px < x0 + w && px < cv.clientWidth; px += 2) { const srcT = srcAt(c, tOf(px) - o.t); const k = Math.max(0, Math.min(n - 1, Math.floor(srcT / P.dur * n))); const v = Math.max(0, Math.min(1, (+P.pk[k] || 0) * ev(tOf(px)))); if (v > 0.01) g.fillRect(px, yb + hh - v * hh, 1.5, v * hh); } }

    function hatch(g, x, y, w, h) {   /* 隱藏的字幕：淡化＋斜線 */
      g.save(); rrect(g, x, y, w, h, 3); g.clip(); g.globalAlpha = 0.28; g.strokeStyle = C('--tl-text'); g.lineWidth = 1; g.beginPath(); const x1 = Math.min(x + w, cv.clientWidth);
      for (let p = x + Math.max(0, Math.floor((HEAD_W - x - h) / 6)) * 6 - h; p < x1; p += 6) { g.moveTo(p, y + h); g.lineTo(p + h, y); } g.stroke(); g.restore(); }
    function draw() {
      const G = geo(); const { W, H, top, bot, navY, R } = G; if (!W || !H) return;
      const dpr = devicePixelRatio || 1; if (cv.width !== Math.round(W * dpr) || cv.height !== Math.round(H * dpr)) { cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); }
      if (!fitted && story().length) { fit(); fitted = true; } if (!(view.z > 0)) fit();
      const g = cv.getContext('2d'); g.setTransform(dpr, 0, 0, dpr, 0, 0);
      const mono = '"IBM Plex Mono", Consolas, monospace', sans = '"Noto Sans TC", "Microsoft JhengHei", system-ui, sans-serif';
      g.fillStyle = C('--tl-bg') || '#1b1b1b'; g.fillRect(0, 0, W, H);
      FX = { vol: C('--fx-vol') || '#ffffff', volEdge: C('--fx-vol-edge') || 'rgba(0,0,0,.55)', fade: C('--fx-fade') || '#ffffff', hint: C('--fx-hint') || '#f4c542', trBg: C('--fx-tr-bg') || 'rgba(24,24,26,.88)', trBgOn: C('--fx-tr-bg-on') || 'rgba(40,40,44,.95)', trLine: C('--fx-tr-line') || 'rgba(227,232,238,.34)', trSel: C('--fx-tr-sel') || C('--tl-sel'), trEdge: C('--fx-tr-edge') || 'rgba(0,0,0,.4)', trInk: C('--fx-tr-ink') || 'rgba(227,232,238,.7)', trFill: C('--fx-tr-fill') || 'rgba(227,232,238,.09)', trFillMid: C('--fx-tr-fill-mid') || 'rgba(227,232,238,.15)' };
      BEAT_COL = C('--tl-beat') || BEAT_COL; MUS_COL = C('--tl-music') || MUS_COL; MAIN_COL = C('--tl-master-line') || MAIN_COL; ORIG_COL = C('--clip-v') || ORIG_COL; VO_COL = C('--clip-sq') || VO_COL;
      ORIENT_COL = { v: C('--clip-v') || ORIENT_COL.v, h: C('--clip-h') || ORIENT_COL.h, sq: C('--clip-sq') || ORIENT_COL.sq, img: C('--clip-img') || ORIENT_COL.img };
      const tgt = T().seconds || 0, tol = T().tolerance == null ? 0.1 : T().tolerance, tot = total() - lead();   /* 目標長度比的是片段本身的長度，不含開頭留空 */
      const xt = X(tgt + lead()), tEnd = tOf(W);
      const vR = R.v, capR = R.cap;
      // ---- 尺規（內容區） ----
      g.save(); g.beginPath(); g.rect(HEAD_W, 0, W - HEAD_W, H); g.clip();
      g.fillStyle = C('--tl-head'); g.fillRect(HEAD_W, 0, W - HEAD_W, RULER_H);
      if (tgt > 0 && xt < W) { g.fillStyle = hexA(C('--tl-over'), .16); g.fillRect(Math.max(HEAD_W, xt), 0, W - Math.max(HEAD_W, xt), RULER_H); }
      if (tgt > 0 && tol > 0) { const a = X(tgt - tol + lead()), b = X(tgt + tol + lead()); g.fillStyle = hexA(C('--tl-ok'), .35); g.fillRect(a, RULER_H - 5, Math.max(2, b - a), 4); }
      g.fillStyle = C('--tl-line'); g.fillRect(HEAD_W, RULER_H - 1, W - HEAD_W, 1);
      const step = [1 / fps(), 5 / fps(), 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300].find(s => s * view.z >= 90) || 600;   /* 90px：HH:MM:SS:FF 的寬度放得下 */ const sub = step >= 1 ? step / 5 : step / 2;
      g.font = '11px ' + mono; g.textBaseline = 'alphabetic';
      if (sub * view.z >= 5) { g.fillStyle = C('--tl-line'); for (let t = Math.max(0, Math.ceil(view.x0 / sub) * sub); t <= tEnd; t += sub) g.fillRect(Math.round(X(t)), RULER_H - 6, 1, 5); }
      let tgtBox = null;
      if (tgt > 0 && xt >= HEAD_W && xt <= W) { g.font = '600 11px ' + mono; const lw = g.measureText(LC.t('reel.timeline.c.draw.01', { tgt: tgt + '' })).width; const lx = xt + lw + 14 > W ? xt - lw - 9 : xt + 3; tgtBox = { a: lx - 8, b: lx + lw + 14 }; g.font = '11px ' + mono; }
      const ppx = X(store.view ? store.view.t || 0 : 0), playBox = { a: ppx - 9, b: ppx + 9 };
      const clear = (b, x, w) => !b || x + w < b.a || x > b.b;
      for (let t = Math.max(0, Math.ceil(view.x0 / step - 1e-6) * step); t <= tEnd; t += step) { const px = Math.round(X(t)); g.fillStyle = C('--tl-mute'); g.fillRect(px, RULER_H - 11, 1, 10); const tx = fmtTC(t); const tw = g.measureText(tx).width; if (px + 4 + tw <= W && clear(tgtBox, px + 4, tw) && clear(playBox, px + 4, tw)) g.fillText(tx, px + 4, 13); }
      const gi = gridInfo(); const bsrc = beatSrc(); const rb = bsrc ? beatsOf(bsrc) : [];
      if (rb.length) { const dense = rb.length > 1 && (rb[rb.length - 1].t - rb[0].t) / (rb.length - 1) * view.z < 4;
        for (const b of rb) { if (dense && !b.down) continue; const px = X(b.t); if (px < HEAD_W - 2 || px > W + 2) continue; g.fillStyle = hexA(BEAT_COL, b.down ? .9 : .5); g.fillRect(Math.round(px) - (b.down ? 1 : 0), RULER_H - (b.down ? 9 : 5), b.down ? 2 : 1, b.down ? 8 : 4); } }
      g.restore();
      // ---- 軌道區（內容） ----
      g.save(); g.beginPath(); g.rect(HEAD_W, top - 2, W - HEAD_W, bot - top + 4); g.clip();
      for (const r of G.rows) { g.fillStyle = r.kind === 'cap' || r.kind === 'beat' || r.kind === 'card' ? C('--tl-row2') : C('--tl-row'); g.fillRect(HEAD_W, r.y, W - HEAD_W, r.h); }
      const list = liveList(); let L = layout(list); const sel = store.sel || {}; const SEL = new Set(selIds());
      const pt = store.view ? store.view.t || 0 : 0;
      /* W5 #29：拖片段左緣（ripple）時，片段結尾釘在原位、左緣跟著滑鼠：往左＝往前延伸蓋住上一段，往右＝縮短（原本那塊淡化標示「會剪掉」，前面不留空白）；
         後面的片段不即時推移，放手才 ripple 彈回（寫入照舊） */
      const hold = drag && drag.kind === 'trim' && drag.side === 'in' && drag.cur ? drag.id : null; let holdCut = null;
      if (hold) { const L0 = layout(story()), i = L0.findIndex(o => o.c.id === hold), c2 = list.find(c => c.id === hold); if (i >= 0 && c2) { const o0 = L0[i], nd = lenOf(c2), t2 = o0.t + lenOf(o0.c) - nd; L = L0.slice(); L[i] = Object.assign({}, o0, { c: c2, t: t2, d: nd }); if (t2 > o0.t) holdCut = [o0.t, t2]; } }
      const order = hold ? L.filter(o => o.c.id !== hold).concat(L.filter(o => o.c.id === hold)) : L; holdDrawn = hold ? L.map(o => ({ id: o.c.id, t: r4(o.t), d: r4(o.d) })) : null;
      if (holdCut) { const xa = Math.max(HEAD_W, X(holdCut[0])), xb = X(holdCut[1]); if (xb > xa) { g.save(); rrect(g, xa + GAP / 2, vR.y, xb - xa, vR.h, 3); g.fillStyle = 'rgba(0,0,0,.45)'; g.fill(); g.strokeStyle = 'rgba(255,255,255,.35)'; g.setLineDash([4, 3]); g.lineWidth = 1; g.stroke(); g.setLineDash([]); g.restore(); } }
      if (camN() && vR) { g.fillStyle = hexA(C('--tl-line'), .6); for (let li = 1; li < camN(); li++) { const q = laneOf(vR, li); g.fillRect(HEAD_W, q.y + q.h, W - HEAD_W, LANE_GAP); } }   /* vmulti：機位軌之間的分隔線 */
      for (const o of order) {
        const c = o.c, m = media(c.media); const a = X(o.t), b = X(o.t + o.d); if (b < HEAD_W || a > W) continue;
        if (stageHide && stageHide.has(c.id)) continue;
        const col = ORIENT_COL[m && m.kind === 'image' ? 'img' : (m && m.orient) || 'h'] || ORIENT_COL.h;
        const LR = vRect(vR, c), x0 = a + GAP / 2, w = Math.max(1, b - a - GAP), y0 = LR.y, h = LR.h;
        if (camN()) { const av = camAvail(c); if (av) for (let li = 0; li < av.length; li++) { if (!av[li].ok) continue; const q = laneOf(vR, li), hv = !!ghov && ghov.id === c.id && ghov.lane === li; g.fillStyle = hexA(col, hv ? .36 : .16); if (w < 8) g.fillRect(x0, q.y, w, q.h); else { rrect(g, x0, q.y, w, q.h, 3); g.fill(); } if (hv && w >= 26) { g.save(); window.TLSHARED.drawTrackIcon(g, 'swap', x0 + 12, q.y + q.h / 2, hexA('#ffffff', ghov.sw ? 1 : .7), C('--tl-head')); g.restore(); } } }   /* vmulti：其他有畫面的機位＝備用塊（同色降透明度；滑過才出現換機位圖示） */
        const isS = SEL.has(c.id), isMed = sel.kind === 'media' && sel.id === c.media;
        const lifted = drag && drag.kind === 'move' && drag.moving && drag.group.includes(c.id);
        const on = pt >= o.t && pt < o.t + o.d;
        g.save(); g.globalAlpha = lifted ? .35 : 1;
        rrect(g, x0, y0, w, h, 3); g.fillStyle = hexA(col, on ? .95 : .72); g.fill();
        if (document.documentElement.dataset.theme === 'hardware') { g.save(); g.strokeStyle = 'rgba(4,5,9,.9)'; g.lineWidth = 1; rrect(g, x0 - .5, y0 - .5, w + 1, h + 1, 3.5); g.stroke(); g.fillStyle = 'rgba(255,255,255,.26)'; g.fillRect(x0 + 2, y0 + .5, Math.max(0, w - 4), 1); g.restore(); }   /* hardware 主題（2026-11-20）：片段只用 2 層無模糊邊（外暗溝＋上內緣亮線），數量多不加落影 */
        if (w > 6) {
          g.save(); rrect(g, x0 + 1, y0 + HDR_H, w - 2, h - HDR_H - 1, 2); g.clip();
          const sh = h - HDR_H - 1, tw = Math.max(8, sh * oAr());
          g.fillStyle = C('--stage'); g.fillRect(x0 + 1, y0 + HDR_H, w - 2, sh);
          const first = Math.max(0, Math.floor((HEAD_W - x0) / tw));
          for (let n = first, px = x0 + 1 + first * tw; px < x0 + w && px < W; n++, px += tw) {
            const sl = slip && slip.id === c.id ? slip.cur : c; const srcT = srcAt(sl === c ? c : Object.assign({}, c, sl), n * tw / view.z); tileK = -1; const s = tileSrc(m, c, Math.max(sl.in_s, Math.min(srcT, sl.out_s - 1e-3)));   /* 格子左緣＝該格開頭的畫面；滑移中用還沒寫入的 slip.cur */
            if (n === 0 && sl !== c) firstK = tileK;
            if (s) g.drawImage(s[0], s[1], s[2], s[3], s[4], px, y0 + HDR_H, tw, sh);
            g.fillStyle = 'rgba(0,0,0,.35)'; g.fillRect(px + tw - 1, y0 + HDR_H, 1, sh);
          }
          const le = liveEdges(c); if (le && m) for (const e of le) {   /* W3：拖曳中的那一側蓋上即時影格（左＝第一格、右＝貼齊結尾的一格），細框標示 */
            const fr = liveFrame(m, e.t); if (!fr) continue; const s = crop916(fr, 0, 0, fr.width, fr.height, c.crop), px = e.side === 'in' ? x0 + 1 : x0 + w - 1 - tw, ww = tw;   /* 片段比一格窄時靠外層 clip 裁掉 */
            g.drawImage(s[0], s[1], s[2], s[3], s[4], px, y0 + HDR_H, ww, sh); g.strokeStyle = 'rgba(255,255,255,.85)'; g.lineWidth = 1.5; g.strokeRect(px + 0.75, y0 + HDR_H + 0.75, ww - 1.5, sh - 1.5);
          }
          clipWave(g, c, m, o, x0 + 1, w - 2, y0 + HDR_H + sh * 0.55, sh * 0.45 - 1, 'rgba(255,255,255,.28)');   /* 影像軌畫素材自帶聲音的波形（下半部、淡色，#23-3） */
          g.restore();
          drawVol(g, c, o, x0 + 1, w - 2, bandRect(vR, c), isS, fhovIs('story', c.id));
          g.fillStyle = hexA('#ffffff', on ? .18 : .08); g.fillRect(x0, y0, w, 2);
        }
        if (w > 30) {
          g.save(); g.beginPath(); g.rect(x0 + 2, y0, w - 4, HDR_H); g.clip(); g.fillStyle = '#fff'; g.font = '11.5px ' + sans; g.textBaseline = 'middle';
          let tx = x0 + 6; const badges = [];   /* B-3（G5）：標記照優先順序排（速度＞轉場＞調色＞動態＞字／語），太窄時從最不重要的開始收，不是整串收掉 */
          if (c.curve && c.curve.pts) badges.push(LC.t('reel.timeline.s.draw.01')); else if ((c.speed || 1) !== 1) badges.push((c.speed || 1) + '×');
          if (c.trans_in && c.trans_in.type && c.trans_in.type !== 'cut' && (story()[0] || {}).id === c.id) badges.push(LC.t('reel.timeline.badge.trFirst'));   /* proxy2：舊專案第一段設了轉場＝沒效果（監視器、輸出都沒有），標成「無效」 */
          else if (c.trans_in && c.trans_in.type === 'dissolve') badges.push(LC.t('reel.timeline.s.draw.02')); else if (c.trans_in && c.trans_in.type === 'fade') badges.push(LC.t('reel.timeline.s.draw.03')); else if (c.trans_in && c.trans_in.type && c.trans_in.type !== 'cut') badges.push(LC.t('reel.timeline.badge.trans'));
          if (c.color && c.color.preset && c.color.preset !== 'none' || c.color && (Math.abs(c.color.brightness || 0) > 0.004 || Math.abs((c.color.contrast == null ? 1 : c.color.contrast) - 1) > 0.004 || Math.abs((c.color.saturation == null ? 1 : c.color.saturation) - 1) > 0.004 || (window.TLSHARED.COLOR_NEW || []).some(k => Math.abs(+c.color[k] || 0) >= 0.0005))) badges.push(LC.t('reel.timeline.s.draw.04'));   /* color2：新拉桿（含暈影）也算「色」 */
          { const ML = (store.settings && store.settings() || {}).media_log, L = ML && ML[c.media]; if (L && L.lut && L.on !== false && m && m.kind !== 'image') badges.push(LC.t('reel.timeline.badge.log')); if (c.color && c.color.look && c.color.look.lut && c.color.on !== false) badges.push(LC.t('reel.timeline.badge.lut')); }   /* color2：Log 還原／風格 LUT 小標（11/18 裁示） */
          if (c.kb && c.kb.mode && c.kb.mode !== 'none' && c.kb.mode !== 'off') badges.push(LC.t('reel.timeline.badge.kb'));
          if (c.caption) badges.push(LC.t('reel.timeline.s.draw.05')); if ((c.captions_auto || []).length) badges.push(LC.t('reel.timeline.s.draw.06'));
          const lbl = (m ? base(m.rel) : LC.t('reel.timeline.c.draw.02', { media: c.media + '' }));
          const avail = w - 12; g.font = '11px ' + mono; let nb = badges.length, ds = ''; for (; nb >= 0; nb--) { ds = o.d.toFixed(1) + 's' + (nb ? '  ' + badges.slice(0, nb).join(' ') : ''); if (g.measureText(ds).width <= avail) break; } if (nb < 0) ds = o.d.toFixed(1) + 's';
          const dsW = g.measureText(ds).width;
          if (dsW <= avail) {
            g.font = '11.5px ' + sans; let nm = lbl, room = avail - dsW - 8;
            if (g.measureText(nm).width > room) { let k = nm.length; while (k > 1 && g.measureText(nm.slice(0, k) + '…').width > room) k--; nm = k > 3 ? nm.slice(0, k) + '…' : ''; }
            if (nm) { g.fillText(nm, tx, y0 + HDR_H / 2 + 1); tx += g.measureText(nm).width + 8; }
            g.fillStyle = 'rgba(255,255,255,.7)'; g.font = '11px ' + mono; g.fillText(ds, tx, y0 + HDR_H / 2 + 1);
          }
          g.restore();
        }
        /* fx86：轉場改畫成跨接縫的轉場塊（drawTrBlocks，片段都畫完才畫，蓋在兩段上） */
        if (isS || isMed) { rrect(g, x0 + 0.5, y0 + 0.5, w - 1, h - 1, 3); g.strokeStyle = isS ? C('--tl-sel') : hexA(FX.hint, .55); g.lineWidth = isS ? 2 : 1; g.setLineDash(isS ? [] : [3, 3]); g.stroke(); g.setLineDash([]); }
        g.restore();
        // 字幕列：有逐句字幕（captions_auto）就一句一塊（文字縮略、播到的那句亮），否則整段一塊（手動字幕／語音提示，唯讀）；點區塊跳到那句（#23-1）
        if (w > 14 && capR) {
          const cq = capCues(c, o), sp = cq.length ? null : speechFor(c, m); g.save(); g.beginPath(); g.rect(x0, capR.y, w, capR.h - 2); g.clip(); g.textBaseline = 'middle';
          if (cq.length) { rrect(g, x0, capR.y, w, capR.h - 2, 3); g.fillStyle = 'rgba(255,255,255,.04)'; g.fill(); g.font = '12px ' + sans;
            for (const q of cq) { const qa = Math.max(x0, X(q.t0)), qb = Math.min(x0 + w, X(q.t1)); if (qb - qa < 1) continue; const qon = pt >= q.t0 && pt < q.t1; rrect(g, qa + 0.5, capR.y + 1, Math.max(1, qb - qa - 1), capR.h - 4, 3); g.fillStyle = q.card ? (qon ? 'rgba(232,231,226,.10)' : 'rgba(232,231,226,.03)') : q.hide ? (qon ? 'rgba(232,231,226,.14)' : 'rgba(232,231,226,.05)') : qon ? 'rgba(232,231,226,.42)' : 'rgba(232,231,226,.16)'; g.fill();
              if (q.card) { g.save(); rrect(g, qa + 1, capR.y + 1.5, Math.max(1, qb - qa - 2), capR.h - 5, 3); g.setLineDash([4, 3]); g.lineWidth = 1; g.globalAlpha = 0.7; g.strokeStyle = C('--tl-text'); g.stroke(); g.restore(); }   /* reelcard：已轉成字卡＝虛線框＋字卡小圖示（字幕本身不顯示） */
              if (qb - qa > 18) { const ic = q.card && qb - qa > 30, cy = capR.y + (capR.h - 2) / 2; g.save(); g.beginPath(); g.rect(qa + 2, capR.y, qb - qa - 4, capR.h); g.clip(); if (q.hide || q.card) g.globalAlpha = 0.6; g.fillStyle = C('--tl-text');
                if (ic) { g.strokeStyle = C('--tl-text'); g.lineWidth = 1.2; rrect(g, qa + 5.5, cy - 4, 10, 8, 1.5); g.stroke(); g.fillRect(qa + 8, cy - 1, 5, 1.2); g.fillRect(qa + 8, cy + 1.4, 3, 1.2); }
                g.fillText(q.text, qa + (ic ? 20 : 5), cy + 1); g.restore(); }
              if (q.hide) hatch(g, qa + 0.5, capR.y + 1, Math.max(1, qb - qa - 1), capR.h - 4);
              if (q.tm && qb - qa > 8) { g.fillStyle = C('--accent') || '#4a9ff0'; g.fillRect(qa + 3, capR.y + capR.h - 6, Math.min(qb - qa - 6, 10), 2); }   /* 調過時間的字幕：左下角一小段記號（同訪談） */
              if (cueSel(c.id, q.k)) { rrect(g, qa + 0.5, capR.y + 1, Math.max(1, qb - qa - 1), capR.h - 4, 3); g.strokeStyle = C('--tl-sel'); g.lineWidth = 2; g.stroke(); } } }
          else { rrect(g, x0, capR.y, w, capR.h - 2, 3); g.fillStyle = sp.cap ? 'rgba(232,231,226,.16)' : 'rgba(255,255,255,.05)'; g.fill();
            if (sp.text && w > 24) { g.font = (sp.cap ? '12px ' : 'italic 12px ') + sans; g.fillStyle = sp.cap ? C('--tl-text') : C('--tl-mute'); g.fillText(sp.cap ? sp.text : LC.t('reel.x.tl.005', { t: sp.text }), x0 + 6, capR.y + (capR.h - 2) / 2 + 1); } }
          g.restore();
        }
        // A1 原始聲音／A2 主混音：跟片段連動（同一個故事片段）
        const src = srcOf(c);
        drawAudioClip(g, R.orig, x0, w, src === 'clip' && !c.mute, isS, lifted, src === 'main' ? '' : src === 'none' ? (m && m.kind === 'image' ? LC.t('reel.timeline.s.draw.07') : LC.t('reel.timeline.badge.kb')) : c.mute ? LC.t('reel.timeline.s.draw.09') : (c.gain_db ? (c.gain_db > 0 ? '+' : '') + c.gain_db + ' dB' : ''), ORIG_COL, heard('orig'), mono, c, o);
        if (src === 'main' && (c.speed || 1) === 1 && !(c.curve && c.curve.pts)) for (const x of spkL()) { const k = 'spk:' + x.id; if (R[k]) drawAudioClip(g, R[k], x0, w, !c.mute, isS, lifted, '', MAIN_COL, heard(k), mono, null, o); }   /* H2c：分軌跟著主混音段（變速段沒有） */
        if (R.main && src === 'main') drawAudioClip(g, R.main, x0, w, !c.mute, isS, lifted, LC.t('reel.timeline.c.draw.03', { v: (c.mute ? LC.t('reel.timeline.s.draw.10') : '') + '', toFixed: Number(m.cam_offset || 0).toFixed(2) + '', v2: (c.gain_db ? LC.t('reel.x.tl.006') + (c.gain_db > 0 ? '+' : '') + c.gain_db + ' dB' : '') + '' }), MAIN_COL, heard('main'), mono, c, o);
      }
      if (slip) { const s = slipGeo(); if (s) { const m = media(s.c.media), cur = slip.cur, c2 = Object.assign({}, s.c, cur), LS = vRect(vR, s.c), y0 = LS.y, h = LS.h, x0 = s.a + GAP / 2, w = Math.max(1, s.b - s.a - GAP), sh = h - HDR_H - 1, tw = Math.max(8, sh * oAr()), acc = C('--accent') || '#4a9ff0';
        for (const [ga, gb] of [[s.la, s.a], [s.b, s.rb]]) { const L2 = Math.max(HEAD_W, ga), R2 = Math.min(W, gb); if (R2 - L2 < 1) continue;   /* 滑移 ghost：素材其餘部分（左＝0～入點、右＝出點～素材結尾），超出畫面裁切 */
          g.save(); g.beginPath(); g.rect(L2, y0, R2 - L2, h); g.clip(); g.fillStyle = hexA(C('--tl-row') || '#222222', .85); g.fillRect(L2, y0, R2 - L2, h); g.globalAlpha = .35;
          for (let n = Math.floor((L2 - x0 - 1) / tw), n1 = Math.ceil((R2 - x0) / tw); n <= n1; n++) { const px = x0 + 1 + n * tw, srcT = Math.max(0, Math.min(slip.mdur, cur.in_s + (n * tw / view.z) * s.sp)); const t = tileSrc(m, c2, srcT); if (t) g.drawImage(t[0], t[1], t[2], t[3], t[4], px, y0 + HDR_H, tw, sh); }
          g.globalAlpha = 1; g.strokeStyle = hexA(acc, .7); g.lineWidth = 1; g.strokeRect(Math.round(ga) + .5, y0 + .5, Math.max(0, Math.round(gb - ga) - 1), h - 1); g.restore(); }
        rrect(g, x0 + 1, y0 + 1, w - 2, h - 2, 3); g.strokeStyle = acc; g.lineWidth = 2; g.stroke(); } }
      drawTrBlocks(g, L, vR, W, sans);
      if (!list.length) { g.fillStyle = C('--tl-mute'); g.font = '13px ' + sans; g.textBaseline = 'middle'; g.fillText(LC.t('reel.timeline.s.draw.11'), L0 + 8, vR.y + vR.h / 2); }
      if (gi && gi.starts.length > 1 && (gi.starts[1] - gi.starts[0]) * view.z >= 5) { for (const st of gi.starts) { const px = X(st); if (px < HEAD_W || px > W) continue; g.fillStyle = hexA(BEAT_COL, .38); g.fillRect(Math.round(px), vR.y - 3, 1, 3); g.fillRect(Math.round(px), vR.y + vR.h, 1, 3); g.fillStyle = hexA(BEAT_COL, .16); g.fillRect(Math.round(px), vR.y, 1, vR.h); } }
      // 字卡（kacha-44）
      if (R.card) drawCards(g, R.card, W, sel, sans);
      for (const r of G.rows) if (r.kind === 'ov') drawOv(g, r, W, sans, mono);   /* A5 疊加軌 */
      ovLink(g, G);
      drawKfDots(g);   /* kacha-56 */
      // 旁白
      for (const v of vos().concat(store.voRec ? [store.voRec] : [])) { const r = R[vtr(v) ? 'vo' + vtr(v) : 'vo']; if (r) drawVoice(g, v, r, W, sel, mono, sans); }   /* W6：store.voRec＝正在錄的旁白（即時畫） */   /* 旁白軌被隱藏（靜音＋H）時沒有這一列 */
      if (R.vo && !vos().length && !store.voRec && R.vo.y + R.vo.h > top) { g.fillStyle = C('--tl-mute'); g.font = '12px ' + sans; g.textBaseline = 'middle'; g.fillText(LC.t('reel.timeline.s.draw.12'), L0 + 8, R.vo.y + R.vo.h / 2 + 1); }
      // 音樂
      mus().forEach((a, i) => { const r = R['mus:' + a.id]; if (r) drawMusic(g, a, i, r.y, r.h, W, sel, gi, mono, sans); });
      if (!mus().length && R['mus:']) { const r = R['mus:']; g.fillStyle = C('--tl-mute'); g.font = '12px ' + sans; g.textBaseline = 'middle'; g.fillText(LC.t('reel.timeline.s.draw.13'), L0 + 8, r.y + r.h / 2 + 1); }
      // 節拍列（有音樂才有）
      if (R.beat) { const r = R.beat; const B = bsrc ? beatsOf(bsrc) : [];
        if (!B.length) { g.fillStyle = C('--tl-mute'); g.font = '11px ' + sans; g.textBaseline = 'middle'; g.fillText(bsrc ? '' : LC.t('reel.timeline.s.draw.14'), L0 + 8, r.y + r.h / 2 + 1); }
        else { const dense = B.length > 1 && (B[B.length - 1].t - B[0].t) / (B.length - 1) * view.z < 4; const stS = new Set(gi ? gi.starts.map(x => Math.round(x * 1000)) : []);
          for (const b of B) { if (dense && !b.down) continue; const px = X(b.t); if (px < HEAD_W - 2 || px > W + 2) continue; const st = stS.has(Math.round(b.t * 1000)); g.fillStyle = hexA(BEAT_COL, st ? 1 : b.down ? .85 : .45); g.fillRect(Math.round(px) - (b.down || st ? 1 : 0), r.y + (b.down || st ? 1 : 4), b.down || st ? 2 : 1, r.h - (b.down || st ? 2 : 8)); } } }
      // 超出目標
      if (tgt > 0 && tot > tgt) { const a = Math.max(HEAD_W, xt), b = Math.min(W, X(tot + lead())); if (b > a) { g.fillStyle = hexA(C('--tl-over'), .32); g.fillRect(a, vR.y, b - a, vR.h); g.fillStyle = C('--tl-over'); g.fillRect(a, vR.y - 3, b - a, 2); } }
      g.restore();
      // ---- 線條類（尺規＋軌道，最上層） ----
      g.save(); g.beginPath(); g.rect(HEAD_W, 0, W - HEAD_W, bot + 2); g.clip();
      if (tgt > 0 && xt >= HEAD_W && xt <= W) { g.fillStyle = C('--tl-target'); g.fillRect(Math.round(xt) - 1, 0, 2, Math.min(bot, Math.max(capR.y + capR.h, vR.y + vR.h))); g.font = '600 11px ' + mono; g.textBaseline = 'alphabetic'; const lb = LC.t('reel.timeline.c.draw.01', { tgt: tgt + '' }); const lw = g.measureText(lb).width; const lx = xt + lw + 14 > W ? xt - lw - 9 : xt + 3; rrect(g, lx, 3, lw + 8, RULER_H - 8, 3); g.fillStyle = C('--tl-target'); g.fill(); g.fillStyle = '#1a1b1d'; g.fillText(lb, lx + 4, 15); }
      const ins = dropAt != null ? dropAt : null;
      if (ins != null) { const Lr = layout(story()); const t = ins >= Lr.length ? total() : Lr[ins].t; const px = X(t); g.fillStyle = C('--tl-sel'); g.fillRect(px - 1.5, vR.y - 4, 3, vR.h + 8); g.beginPath(); g.moveTo(px - 6, vR.y - 6); g.lineTo(px + 6, vR.y - 6); g.lineTo(px, vR.y); g.closePath(); g.fill(); }
      if (dropGrid != null) { const px = X(dropGrid), e = nextStart(dropGrid); const w = e != null ? (e - dropGrid) * view.z : 40; rrect(g, px, vR.y - 2, Math.max(4, w), vR.h + 4, 3); g.fillStyle = hexA(BEAT_COL, .16); g.fill(); g.strokeStyle = BEAT_COL; g.lineWidth = 1.5; g.setLineDash([4, 3]); g.stroke(); g.setLineDash([]);
        g.fillStyle = BEAT_COL; g.fillRect(px - 1.5, vR.y - 4, 3, vR.h + 8); g.beginPath(); g.moveTo(px - 6, vR.y - 6); g.lineTo(px + 6, vR.y - 6); g.lineTo(px, vR.y); g.closePath(); g.fill(); }
      if (dropVo != null && R.vo) { const px = X(dropVo); g.fillStyle = C('--tl-sel'); g.fillRect(px - 1.5, R.vo.y - 2, 3, R.vo.h + 4); }
      if (dropOv && R['ov:' + dropOv.tid]) { const r = R['ov:' + dropOv.tid], px = X(dropOv.t); g.fillStyle = C('--tl-sel'); g.fillRect(px - 1.5, r.y - 2, 3, r.h + 4); }
      if (dropTr && dropTr.i != null) { const Lr = layout(story()), o = Lr[dropTr.i]; if (o) { const px = X(o.t), ac = C('--accent') || '#4a9ff0', yb = Math.min(bot, (R.orig || vR).y + (R.orig || vR).h);   /* fx3 #12：接縫高亮（V1 到 A1） */
        rrect(g, px - 7, vR.y - 4, 14, yb - vR.y + 8, 4); g.fillStyle = hexA(ac, .28); g.fill(); g.strokeStyle = ac; g.lineWidth = 1.5; g.stroke(); g.fillStyle = ac; g.fillRect(px - 1, vR.y - 4, 2, yb - vR.y + 8); } }
      if (dropKb && dropKb.i != null) { const Lr = layout(story()), o = Lr[dropKb.i]; if (o) { const x0 = X(o.t), x1 = X(o.t + o.d), ac = C('--accent') || '#4a9ff0'; rrect(g, x0, vR.y - 2, Math.max(4, x1 - x0), vR.h + 4, 4); g.fillStyle = hexA(ac, .22); g.fill(); g.strokeStyle = ac; g.lineWidth = 2; g.stroke(); } }   /* mot88：拖動態格到片段上＝整段高亮 */
      if (drag && drag.kind === 'trim' && drag.ph0 != null && drag.snapT == null) { const px = Math.round(X(drag.ph0)); g.fillStyle = hexA(C('--tl-play'), .35); g.fillRect(px, 0, 1, bot); }   // 拖邊緣：原播放頭導引線
      if (drag && drag.snapT != null && drag.snapK === 'mag') window.TLSHARED.drawSnap(g, X(drag.snapT), 0, bot, C('--tl-snap'));   /* 磁鐵吸附亮線（tlshared.js） */
      else if (drag && drag.snapT != null) { const px = Math.round(X(drag.snapT)); g.fillStyle = BEAT_COL; g.fillRect(px - 0.5, 0, 1.5, bot); g.beginPath(); g.moveTo(px - 4, 0); g.lineTo(px + 4, 0); g.lineTo(px, 6); g.closePath(); g.fill(); }
      if (gapSel && !drag) { const o = L.find(q => q.c.id === gapSel); if (o && o.g > 0) { const x0 = X(o.t - o.g), x1 = X(o.t); rrect(g, x0 + 1, vR.y + 1, Math.max(2, x1 - x0 - 2), vR.h - 2, 3); g.fillStyle = hexA(C('--tl-sel'), .16); g.fill(); g.strokeStyle = C('--tl-sel'); g.lineWidth = 2; g.stroke(); } else gapSel = null; }   /* reelgap：選取的間隙 */
      if (drag && drag.kind === 'move' && drag.moving) { const w = drag.span * view.z; const gx = drag.px - drag.grab; rrect(g, gx, vR.y - 2, w, vR.h + 4, 3); g.fillStyle = hexA(FX.hint, .18); g.fill(); g.strokeStyle = C('--tl-sel'); g.lineWidth = 2; g.stroke(); }
      if (drag && (drag.kind === 'trim' || drag.kind === 'roll')) { const id = drag.kind === 'trim' ? drag.id : drag.a; const o = L.find(o => o.c.id === id); if (o) { const px = X(drag.kind === 'trim' && drag.side === 'in' ? o.t : o.t + o.d); g.fillStyle = drag.kind === 'roll' ? C('--tl-tool') : C('--tl-sel'); g.fillRect(px - 1, vR.y - 3, 2, vR.h + 6); } }
      else if (hover && hover.edge) { const o = layout(story()).find(o => o.c.id === hover.id); if (o) { const px = X(hover.edge === 'in' ? o.t : o.t + o.d); g.fillStyle = hover.roll ? hexA(C('--tl-tool'), .85) : hexA(FX.hint, .7); g.fillRect(px - 1, vR.y, 2, vR.h); } }
      if (tool === 'blade' && bladeX != null && !drag) { const bh = hit(bladeX, vR.y + 1); if (bh.zone === 'clip') { const bt = bladeT(tOf(bladeX)); const bx = X(bt.t); if (bt.mag) window.TLSHARED.drawSnap(g, bx, 0, bot, C('--tl-snap')); g.fillStyle = bt.snap ? BEAT_COL : C('--tl-blade'); g.fillRect(Math.round(bx), RULER_H, bt.snap ? 2 : 1.5, bot - RULER_H); } }
      if (drag && drag.kind === 'marq' && drag.active) { const xa = Math.max(HEAD_W, Math.min(X(drag.t0), X(drag.t1))), xb = Math.min(W, Math.max(X(drag.t0), X(drag.t1))), ya = Math.min(drag.y0, drag.y1), yb = Math.max(drag.y0, drag.y1);
        if (xb > xa) { g.fillStyle = hexA(C('--accent-soft') || '#4a9ff0', .5); g.fillRect(xa, ya, xb - xa, yb - ya); g.strokeStyle = C('--accent') || '#4a9ff0'; g.lineWidth = 1; g.strokeRect(Math.round(xa) + .5, Math.round(ya) + .5, Math.max(0, Math.round(xb - xa) - 1), Math.max(0, Math.round(yb - ya) - 1)); } }
      if (flashF) window.TLSHARED.drawFlash(g, flashF, Math.max(HEAD_W, X(flashF.t0)), Math.min(W, Math.max(X(flashF.t1), X(flashF.t0) + 3)), RULER_H, bot - RULER_H);   // 復原／重做閃示（跟訪談同一份）
      { const E = rngEnds();   /* 輸出範圍：範圍內淡淡染色、尺規下緣一條色帶、兩端把手（跟訪談入出點同一個提示色 --fx-hint） */
        if (E) { const xa = E.a == null ? HEAD_W : Math.max(HEAD_W, X(E.a)), xb = E.b == null ? W : Math.min(W, X(E.b));
          g.save(); g.beginPath(); g.rect(HEAD_W, 0, W - HEAD_W, bot); g.clip();
          if (xb > xa) { g.fillStyle = hexA(FX.hint, .10); g.fillRect(xa, RULER_H, xb - xa, bot - RULER_H); g.fillStyle = hexA(FX.hint, .55); g.fillRect(xa, RULER_H - 5, xb - xa, 4); }
          for (const sd of ['in', 'out']) { const v = sd === 'in' ? E.a : E.b; if (v == null) continue; const hx = Math.round(X(v)), dir = sd === 'in' ? 1 : -1, act = drag && drag.kind === 'rng' && drag.side === sd;
            g.fillStyle = hexA(FX.hint, act ? 1 : .9); g.fillRect(hx - (sd === 'in' ? 0 : 1), 0, 2, bot);
            g.beginPath(); g.moveTo(hx, 0); g.lineTo(hx + dir * 9, 0); g.lineTo(hx + dir * 9, 5); g.lineTo(hx, 12); g.closePath(); g.fill(); }
          g.restore(); } }
      const pp = X(pt); if (pp >= HEAD_W - 1 && pp <= W + 1) { g.save(); g.fillStyle = C('--tl-play'); if (document.documentElement.dataset.theme === 'hardware') { g.shadowColor = 'rgba(255,255,255,.6)'; g.shadowBlur = 6; } g.fillRect(pp - 0.5, 0, 1.5, bot); g.beginPath(); g.moveTo(pp - 6, 0); g.lineTo(pp + 6, 0); g.lineTo(pp, 9); g.closePath(); g.fill(); g.restore(); }
      g.restore();
      // ---- 軌頭 ----
      g.fillStyle = C('--tl-head'); g.fillRect(0, 0, HEAD_W, H);
      g.fillStyle = C('--tl-mute'); g.font = '11px ' + mono; g.textBaseline = 'middle'; g.fillText(fmtTC(pt), 10, RULER_H / 2 + 1);
      g.save(); g.beginPath(); g.rect(0, top - 2, HEAD_W, bot - top + 4); g.clip();
      for (const r of G.rows) {
        const au = r.trk; const on = au ? heard(au) : true;
        g.fillStyle = C('--tl-head'); g.fillRect(0, r.y, HEAD_W, r.h); if (au && on) { g.fillStyle = C('--tl-au-on'); g.fillRect(0, r.y, HEAD_W, r.h); }
        g.fillStyle = C('--tl-line'); g.fillRect(0, r.y + r.h + ROW_GAP / 2, HEAD_W, 1);
        if (r.kind === 'v' && camN()) { g.textBaseline = 'middle';   /* vmulti：每台攝影機一道，各自的編號（＝數字鍵）與名字 */
          for (let li = 0; li < camN(); li++) { const q = laneOf(r, li), cy2 = q.y + q.h / 2 + 1; if (li) { g.fillStyle = hexA(C('--tl-line'), .6); g.fillRect(0, q.y + q.h, HEAD_W, LANE_GAP); } g.font = '600 11px ' + mono; g.fillStyle = C('--tl-mute'); g.fillText('V' + (li + 1), 10, cy2); g.font = '12px ' + sans; g.fillStyle = C('--tl-text'); const room = HEAD_W - 34 - (locked('v') ? 24 : 8); let nm = camNm(li); while (nm.length > 1 && g.measureText(nm).width > room) nm = nm.slice(0, -1); g.fillText(nm, 34, cy2); }
          if (locked('v')) window.TLSHARED.drawTrackIcon(g, 'lock', HEAD_W - 14, r.y + 14, C('--tl-mute'), C('--tl-head')); continue; }
        g.textBaseline = 'middle'; const cy = r.y + Math.min(r.h, 28) / 2 + (r.kind === 'v' ? 2 : 0);
        let tx = 10; if (r.label) { g.font = '600 11px ' + mono; g.fillStyle = C('--tl-mute'); g.fillText(r.label, tx, cy); tx += 24; }
        g.font = (r.kind === 'cap' || r.kind === 'beat' || r.kind === 'card' ? '11px ' : '12px ') + sans; g.fillStyle = au && !on ? C('--tl-mute') : C('--tl-text');
        const room = HEAD_W - tx - (au ? 52 : r.kind === 'ov' ? 52 : 8) - (r.lock && locked(r.lock) ? 16 : 0); let nm = r.name; while (nm.length > 1 && g.measureText(nm).width > room) nm = nm.slice(0, -1); g.fillText(nm, tx, cy);
        if (r.lock && locked(r.lock)) window.TLSHARED.drawTrackIcon(g, 'lock', HEAD_W - (au ? 60 : 14), cy, C('--tl-mute'), C('--tl-head'));   /* 軌頭圖示跟訪談同一份（tlshared.js） */
        if (r.kind === 'main' && r.h >= 26) { /* 主混音：綠色 Master 小標（同訪談 --tl-master-*） */ }
      }
      g.restore();
      g.fillStyle = C('--tl-edge'); g.fillRect(HEAD_W - 1, 0, 1, H);
      // 垂直捲動條（軌道超出時）
      if (G.maxY > 0) { const th = bot - top, all = th + G.maxY, bh = Math.max(16, th * th / all), by = top + (th - bh) * (view.y0 / G.maxY); g.fillStyle = C('--tl-thumb'); rrect(g, W - 5, by, 4, bh, 2); g.fill(); }
      // ---- 最下面一列：左邊長度狀態，右邊捲動列 ----
      const ng = navGeo(W);
      if (tgt > 0) {
        const diff = tot - tgt; const ok = Math.abs(diff) <= tol + 1e-6; const msg = LC.t('reel.timeline.c.draw.06', { toFixed: tot.toFixed(1) + '', tgt: tgt + '', v: (ok ? LC.t('reel.timeline.s.draw.15') : diff > 0 ? LC.t('reel.timeline.c.draw.04', { toFixed: diff.toFixed(1) + '' }) : LC.t('reel.timeline.c.draw.05', { toFixed: ((-diff).toFixed(1)) + '' })) + '' });
        g.save(); g.beginPath(); g.rect(PAD, navY - 2, ng.nx - PAD - 8, NAV_H + 2); g.clip(); g.font = '12px ' + sans; g.textBaseline = 'middle';
        g.fillStyle = ok ? C('--tl-ok') : diff > 0 ? C('--tl-over') : C('--tl-target'); g.fillRect(PAD, navY + NAV_H / 2 - 4, 8, 8); g.fillText(msg + (SEL.size > 1 ? LC.t('reel.timeline.c.draw.07', { size: SEL.size + '' }) : ''), PAD + 14, navY + NAV_H / 2); g.restore();
      }
      rrect(g, ng.nx, navY + 3, ng.nw, NAV_H - 6, 6); g.fillStyle = C('--tl-nav'); g.fill();
      const { thx, thw } = navThumb(W, ng); rrect(g, thx, navY + 3, thw, NAV_H - 6, 6); g.fillStyle = drag && drag.kind === 'nav' ? C('--tl-thumbhover') : C('--tl-thumb'); g.fill();
      placeBtns(G);
    }
    /* W5 #30 音量線：dB −24～+12 對應音量帶高度（0 dB 在 2/3 高），淡入淡出照曲線畫（fx3 #24）。
       fx3 #25（作者：黃線白點很醜，參考 Premiere）：細白線，平時淡、選到才亮；不畫圓點；淡入／淡出把手＝音量帶上緣兩角的小方塊（選到或滑鼠停在片段上才出現，可直接拖）。
       音量帶：V1＝縮圖下半（波形區）、A1／A2＝這段實際出聲的那一列。波形依音量與淡入淡出縮放（看得出大小） */
    const VOL_COL = '#ffffff', HND = 8, VDB = [-24, 12], FSQ = 7;   /* FSQ＝淡入淡出方塊邊長（px） */
    let fhov = null;   /* 滑鼠停在哪一段（{k:'story'|'music', id}）：沒選到也畫淡入淡出方塊、可直接拖 */
    const fhovIs = (k, id) => !!fhov && fhov.k === k && fhov.id === id;
    const volY = (db, y, h) => y + h - 3 - (Math.max(VDB[0], Math.min(VDB[1], db)) - VDB[0]) / (VDB[1] - VDB[0]) * (h - 6);
    function volEnv(c, o) { const g = c.mute ? -60 : +c.gain_db || 0, gm = Math.pow(10, g / 20), fi = Math.min(+c.fade_in || 0, o.d), fo = Math.min(+c.fade_out || 0, o.d);
      return t => { let k = 1; const a = t - o.t, b = o.t + o.d - t; if (fi > 0 && a < fi) k = fadeK(c.fade_in_curve, a / fi); if (fo > 0 && b < fo) k = Math.min(k, fadeK(c.fade_out_curve, b / fo)); return k * gm; }; }
    function bandRect(r, c) {   /* 這一列這段的音量帶 {y, h}；不出聲的列＝null */
      if (!r || !c) return null; const src = srcOf(c); if (src === 'none') return null;
      if (r.kind === 'v') { r = vRect(r, c); const sh = r.h - HDR_H - 1; return { y: r.y + HDR_H + sh * 0.45, h: sh * 0.55 - 1 }; }
      if ((r.kind === 'orig' && src === 'clip') || (r.kind === 'main' && src === 'main')) return { y: r.y + 2, h: r.h - 4 };
      return null; }
    function volGeo(c, o, x0, w, B) { const db = c.mute ? VDB[0] : (+c.gain_db || 0), z = view.z; const fi = Math.min(+c.fade_in || 0, o.d) * z, fo = Math.min(+c.fade_out || 0, o.d) * z;
      return { yl: volY(db, B.y, B.h), yb: B.y + B.h - 2, fi, fo, hi: x0 + Math.min(Math.max(HND, fi), w / 2), ho: x0 + w - Math.min(Math.max(HND, fo), w / 2), hy: B.y + 1 + FSQ / 2 }; }   /* hy＝方塊中心（音量帶上緣） */
    /* 淡入淡出把手（2026-11-19 作者定案「D 隱形」）：平常 2px 小點，滑鼠停上去長成 9px 圓角方塊＋霧藍中心，拖曳中整塊 --tl-sel；命中區 sqHit 17×17 */
    let fsqHov = null;
    function fadeSt(c, side) { if (drag && (drag.kind === 'fade' || drag.kind === 'mfade') && drag.id === c.id && drag.side === side) return 'drag'; return fsqHov === c.id + '|' + side ? 'hov' : ''; }
    function drawFadeHandle(g, x, y, st) {   /* tr98：半透明玻璃（作者選定方案 A，同監視器把手 gzHandleAss）；命中區 sqHit 不變 */
      const W = FX.fade || '#ffffff', A = C('--tl-sel') || '#bcd0e4', drag = st === 'drag', hov = st === 'hov', al = v => hexA(W, v);
      if (!st) { g.beginPath(); g.arc(x, y, 3.6, 0, Math.PI * 2); g.fillStyle = 'rgba(0,0,0,.14)'; g.fill(); g.beginPath(); g.arc(x, y, 2.7, 0, Math.PI * 2); g.fillStyle = al(.5); g.fill(); g.lineWidth = 1; g.strokeStyle = al(.85); g.stroke(); return; }
      const sq = (r, hs) => rrect(g, x - hs, y - hs, hs * 2, hs * 2, r);
      if (drag) { sq(2.5, 5.5); g.fillStyle = 'rgba(0,0,0,.3)'; g.fill(); sq(2, 4.5); g.fillStyle = hexA(A, .75); g.fill(); g.lineWidth = 1.1; g.strokeStyle = A; g.stroke(); return; }
      sq(2.5, 5.5); g.fillStyle = 'rgba(0,0,0,.14)'; g.fill(); sq(2, 4.5); g.fillStyle = al(.55); g.fill(); g.lineWidth = 1.1; g.strokeStyle = al(.9); g.stroke();
      if (hov) { g.fillStyle = A; g.fillRect(x - 1.5, y - 1.5, 3, 3); }
    }
    function drawVol(g, c, o, x0, w, B, isS, hov) {
      if (!B || w < 6) return; const V = volGeo(c, o, x0, w, B), N = 18;
      const gdb = +c.gain_db || 0, VC = document.documentElement.dataset.theme === 'hardware' && gdb > 0 ? (C(gdb > 4 ? '--bad' : '--warn') || FX.vol) : FX.vol;   /* hardware 主題：>0 dB 琥珀、>+4 dB 紅（token --warn／--bad） */
      g.save(); g.beginPath(); g.rect(x0, B.y - 5, w, B.h + 7); g.clip();
      if (B.h >= 56) { g.save(); g.lineWidth = 1; g.setLineDash([2, 3]); g.strokeStyle = FX.vol; g.globalAlpha = isS ? .3 : .16; for (const db of [0, VDB[0]]) { const yy = Math.round(volY(db, B.y, B.h)) + .5; g.beginPath(); g.moveTo(x0, yy); g.lineTo(x0 + w, yy); g.stroke(); } g.restore(); }   /* flow88 C：聲音軌 ≥56px 多畫 0 dB／−24 dB 淡刻度線 */
      g.strokeStyle = VC; g.globalAlpha = isS ? .95 : .38; g.lineWidth = isS ? 1.25 : 1; g.beginPath();
      const yk = k => V.yb + (V.yl - V.yb) * k;   /* 淡入淡出段：在「底」與音量線之間照曲線（看得出線性／對數／S 形） */
      if (V.fi > 0) { g.moveTo(x0, V.yb); for (let n = 1; n <= N; n++) g.lineTo(x0 + V.fi * n / N, yk(fadeK(c.fade_in_curve, n / N))); } else g.moveTo(x0, V.yl);
      g.lineTo(x0 + w - V.fo, V.yl);
      if (V.fo > 0) for (let n = 1; n <= N; n++) g.lineTo(x0 + w - V.fo + V.fo * n / N, yk(fadeK(c.fade_out_curve, 1 - n / N))); else g.lineTo(x0 + w, V.yl);
      { const a0 = g.globalAlpha, w0 = g.lineWidth; g.strokeStyle = FX.volEdge; g.globalAlpha = isS ? .8 : .45; g.lineWidth = w0 + 2; g.stroke(); g.strokeStyle = VC; g.globalAlpha = a0; g.lineWidth = w0; }   /* 底下一道暗邊：白線疊在亮的縮圖上也看得見 */
      g.stroke();
      if ((isS || hov) && w > 24) { g.globalAlpha = isS ? 1 : .7; for (const [hx, sd] of [[V.hi, 'in'], [V.ho, 'out']]) drawFadeHandle(g, Math.round(hx) + .5, Math.round(V.hy) + .5, fadeSt(c, sd)); }
      g.restore(); }
    const sqHit = (V, px, py) => Math.abs(py - V.hy) <= 8 ? (Math.abs(px - V.hi) <= 8 ? 'in' : Math.abs(px - V.ho) <= 8 ? 'out' : null) : null;   /* 命中區 17×17（圖形只有 4～9px，靠命中區好抓） */
    function volHit(r, px, py) {   /* 方塊把手＝淡入／淡出長度（選到或滑鼠停著的片段）、音量線＝音量（只有選到的） */
      if (!r || !['v', 'orig', 'main'].includes(r.kind)) return null; const L = layout(story());
      for (let i = 0; i < L.length; i++) { const o = L[i], c = o.c; const sel = isSel(c.id); if (!sel && !fhovIs('story', c.id)) continue; const B = bandRect(r, c); if (!B) continue; const a = X(o.t), b = X(o.t + o.d), x0 = a + GAP / 2, w = Math.max(1, b - a - GAP); if (px < x0 - 5 || px > x0 + w + 5 || w < 24) continue;
        const V = volGeo(c, o, x0, w, B);
        { const sq = px >= a + 6 && px <= b - 6 ? sqHit(V, px, py) : null; if (sq) return { zone: 'vol', part: sq, id: c.id, row: r, i, x0, w, B, o }; } if (!sel) continue;   /* tr98：頭尾 6px 讓給修剪 */
        if (Math.abs(py - V.yl) <= 3 && px > x0 + V.fi + 2 && px < x0 + w - V.fo - 2 && px > x0 + EDGE && px < x0 + w - EDGE) return { zone: 'vol', part: 'line', id: c.id, row: r, i, x0, w, B, o }; }
      return null; }
    /* 時間軸介面文字（W10 新增／改動的；規則 19：集中、1.0 抽語言檔）。鍵＝用途；{n}／{who} 是佔位符（txf 代入），不拼接 */
    const TL_TX = {
      ovLocked: LC.t('reel.ov.locked'), ovEmpty: LC.t('reel.ov.empty'), ovWhat: LC.t('reel.ov.what'), ovTip: LC.t('reel.ov.tip'), ovMuted: LC.t('reel.ov.muted'), ovSound: LC.t('reel.ov.sound'), ovUndoDel: LC.t('reel.ov.undoDel'), ovDeleted: LC.t('reel.ov.deleted'), ovUndoUnmute: LC.t('reel.ov.undoUnmute'), ovUndoMute: LC.t('reel.ov.undoMute'), ovEyeTip: LC.t('reel.ov.eyeTip'), ovLockTip: LC.t('reel.ov.lockTip'), ovUndoEye: LC.t('reel.ov.undoEye'), ovUndoLock: LC.t('reel.ov.undoLock'), ovUndoTrim: LC.t('reel.ov.undoTrim'), ovUndoTrack: LC.t('reel.ov.undoTrack'), ovUndoMove: LC.t('reel.ov.undoMove'), ovHeadTip: LC.t('reel.ov.headTip'), ovUnmute: LC.t('reel.ov.unmute'), ovMute: LC.t('reel.ov.mute'), ovDel: LC.t('reel.ov.del'), ovHead: LC.t('reel.ov.head'), ovAutoV2: LC.t('reel.ov.autoV2'), ovAutoV2Undo: LC.t('reel.ov.autoV2Undo'), ovUndoToMain: LC.t('reel.ov.undoToMain'),   // A5 疊加影像軌（reel.ov.*）
      volLine: LC.t('reel.timeline.tl.volLine'),   // 游標停在音量線上的滑過說明
      whoClip: LC.t('reel.timeline.tl.whoClip'), whoMus: LC.t('reel.timeline.tl.whoMus'),                    // volLine 的 {who}
      fadeIn: LC.t('reel.timeline.tl.fadeIn'), fadeOut: LC.t('reel.timeline.tl.fadeOut'),          // 停在淡入／淡出把手上的滑過說明
      undoMusGain: LC.t('reel.timeline.tl.undoMusGain'), undoMusIn: LC.t('reel.timeline.tl.undoMusIn'), undoMusOut: LC.t('reel.timeline.tl.undoMusOut'),   // 復原清單名稱 ≤8
      noOpts: LC.t('reel.timeline.tl.noOpts'),                                  // 右鍵選單：空列 ≤8
      paste: LC.t('reel.timeline.tl.paste'),                                           // 右鍵選單 ≤6
      pasteAtHead: LC.t('reel.timeline.tl.pasteAtHead'),                               // 字卡「貼上」滑過說明
      pasteAtCut: LC.t('reel.timeline.tl.pasteAtCut'),                          // 片段「貼上」滑過說明
      slip: LC.t('reel.timeline.tl.slip'),                                            // 右鍵選單 ≤6
      slipTip: LC.t('reel.timeline.tl.slipTip'),
      pasteAttrs: LC.t('reel.timeline.tl.pasteAttrs'), pasteAttrsN: LC.t('reel.timeline.tl.pasteAttrsN'),   // 右鍵選單；多選時 {n}＝段數
      pasteAttrsTip: LC.t('reel.timeline.tl.pasteAttrsTip'),
      useClip: LC.t('reel.timeline.tl.useClip'), useMain: LC.t('reel.timeline.tl.useMain'),            // 右鍵選單：聲音來源 ≤6
      /* W11b #9-A 短片補鍵（Q／W／E、1～9、S／M）的吐司與復原名稱 */
      notMid: LC.t('reel.timeline.tl.notMid'),                                  /* Q／W：播放頭不在任何片段裡 */
      keepMin: LC.t('reel.timeline.tl.keepMin'),                                /* Q／W：剪完太短 */
      undoHead: LC.t('reel.timeline.tl.undoHead'), undoTail: LC.t('reel.timeline.tl.undoTail'),                        /* 復原清單名稱，≤6 字 */
      cutHead: LC.t('reel.timeline.tl.cutHead'), cutTail: LC.t('reel.timeline.tl.cutTail'),
      needTwo: LC.t('reel.timeline.tl.needTwo'), atSeam: LC.t('reel.timeline.tl.atSeam'), seamStuck: LC.t('reel.timeline.tl.seamStuck'),   /* E */
      undoSeam: LC.t('reel.timeline.tl.undoSeam'),                                    /* 復原清單名稱，≤8 字 */
      seamMoved: LC.t('reel.timeline.tl.seamMoved'), seamEnd: LC.t('reel.timeline.tl.seamEnd'),
      noClip: LC.t('reel.timeline.tl.noClip'),                                       /* 1～9 */
      pickTrack: LC.t('reel.timeline.tl.pickTrack'),                 /* S／M 沒選音軌 */
      /* fx3 #24 右鍵淡入淡出：父項 ≤6 字、子選單標題、曲線名 ≤6 字（tooltip 一行、不用括號）、復原清單名稱 ≤8 字 */
      mFadeIn: LC.t('reel.timeline.tl.mFadeIn'), mFadeOut: LC.t('reel.timeline.tl.mFadeOut'),                              /* 片段／音樂右鍵的父項（後面接 ▸ 子選單） */
      mFadeTipIn: LC.t('reel.timeline.tl.mFadeTipIn'), mFadeTipOut: LC.t('reel.timeline.tl.mFadeTipOut'),
      fadeHdIn: LC.t('reel.timeline.tl.fadeHdIn'), fadeHdOut: LC.t('reel.timeline.tl.fadeHdOut'),                     /* 子選單標題 */
      cv_tri: LC.t('reel.timeline.tl.cv_tri'), cv_log: LC.t('reel.timeline.tl.cv_log'), cv_exp: LC.t('reel.timeline.tl.cv_exp'), cv_hsin: LC.t('reel.timeline.tl.cv_hsin'), cv_qsin: LC.t('reel.timeline.tl.cv_qsin'),
      cvTip_tri: LC.t('reel.timeline.tl.cvTip_tri'), cvTip_log: LC.t('reel.timeline.tl.cvTip_log'), cvTip_exp: LC.t('reel.timeline.tl.cvTip_exp'), cvTip_hsin: LC.t('reel.timeline.tl.cvTip_hsin'), cvTip_qsin: LC.t('reel.timeline.tl.cvTip_qsin'),
      fadeRmIn: LC.t('reel.timeline.tl.fadeRmIn'), fadeRmOut: LC.t('reel.timeline.tl.fadeRmOut'),                     /* 子選單最後一項 ≤6 */
      undoFadeIn: LC.t('reel.timeline.tl.undoFadeIn'), undoFadeOut: LC.t('reel.timeline.tl.undoFadeOut'), undoCvIn: LC.t('reel.timeline.tl.undoCvIn'), undoCvOut: LC.t('reel.timeline.tl.undoCvOut'),   /* 復原清單名稱 ≤8 */
      /* fx3 #21 選到的軌道加高（軌頭／空白處右鍵的開關；存這台電腦 localStorage reel.trkGrow） */
      trkGrow: LC.t('reel.timeline.tl.trkGrow'), trkGrowTip: LC.t('reel.timeline.tl.trkGrowTip'),
      /* fx3 #12 轉場縮圖拖到接縫：拖曳中提示、放開後吐司、復原清單名稱（{name}＝轉場名、{mod}＝⌘ 或 Ctrl+） */
      trDrop: LC.t('reel.timeline.tl.trDrop'), trNoSeam: LC.t('reel.timeline.tl.trNoSeam'), kbDrop: LC.t('reel.timeline.tl.kbDrop'), kbNoSeg: LC.t('reel.timeline.tl.kbNoSeg'), undoKb: LC.t('reel.timeline.tl.undoKb'), kbDone: LC.t('reel.timeline.tl.kbDone'),
      trDone: LC.t('reel.timeline.tl.trDone'), trCut: LC.t('reel.timeline.tl.trCut'),
      undoTr: LC.t('reel.timeline.tl.undoTr'), undoTrCut: LC.t('reel.timeline.tl.undoTrCut'),
      /* fx86 轉場塊（接縫上跨兩段的小方塊） */
      trBlk: LC.t('reel.timeline.tl.trBlk'),   // 滑過說明
      trBlkEdge: LC.t('reel.timeline.tl.trBlkEdge'),                   // 停在轉場塊邊緣
      trDurTip: LC.t('reel.timeline.tl.trDurTip'),             // 拖邊緣時的提示
      undoTrDur: LC.t('reel.timeline.tl.undoTrDur'), undoTrDel: LC.t('reel.timeline.tl.undoTrDel'),          // 復原清單名稱 ≤8
      trDel: LC.t('reel.timeline.tl.trDel'), trSet: LC.t('reel.timeline.tl.trSet'),                   // 右鍵選單 ≤6
      trDelDone: LC.t('reel.timeline.tl.trDelDone'),
      /* fx86 旁白／字卡多選 */
      undoMoveCards: LC.t('reel.timeline.tl.undoMoveCards'), undoMoveVos: LC.t('reel.timeline.tl.undoMoveVos'), undoDelCards: LC.t('reel.timeline.tl.undoDelCards'), undoDelVos: LC.t('reel.timeline.tl.undoDelVos'),   // 復原清單名稱 ≤8
      grpDeleted: LC.t('reel.timeline.tl.grpDeleted'), grpAll: LC.t('reel.timeline.tl.grpAll'), whatCard: LC.t('reel.timeline.tl.whatCard'), whatVo: LC.t('reel.timeline.tl.whatVo'),
      grpSel: LC.t('reel.timeline.tl.grpSel'),
      /* fix87 多選第二步（複製貼上、字幕逐句多選）；{what}＝whatCard／whatVo／whatCap、{mod}＝⌘ 或 Ctrl+ */
      whatCap: LC.t('reel.timeline.tl.whatCap'),                                          // 吐司裡的種類名 ≤2
      copy: LC.t('reel.timeline.tl.copy'),                                             // 右鍵選單 ≤6
      copiedX: LC.t('reel.timeline.tl.copiedX'), cutX: LC.t('reel.timeline.tl.cutX'), pastedX: LC.t('reel.timeline.tl.pastedX'),
      undoPasteX: LC.t('reel.timeline.tl.undoPasteX'), undoCutX: LC.t('reel.timeline.tl.undoCutX'),   // 復原清單名稱 ≤8
      undoDelCaps: LC.t('reel.timeline.tl.undoDelCaps'), undoCutClips: LC.t('reel.timeline.tl.undoCutClips'), cutClips: LC.t('reel.timeline.tl.cutClips'), undoMoveCaps: LC.t('reel.timeline.tl.undoMoveCaps'),   // 復原清單名稱 ≤8
      capSkip: LC.t('reel.timeline.tl.capSkip'), capNoPaste: LC.t('reel.timeline.tl.capNoPaste'),
      capgTip: LC.t('reel.timeline.tl.capgTip'), capgDone: LC.t('reel.timeline.tl.capgDone'),
      delCapsN: LC.t('reel.timeline.tl.delCapsN'), delCardsN: LC.t('reel.timeline.tl.delCardsN'), delVosN: LC.t('reel.timeline.tl.delVosN'),   // 右鍵選單（多選）≤6
      grpHead: LC.t('reel.timeline.tl.grpHead'),                              // 右鍵選單標題（多選）
      gapUndo: LC.t('reel.timeline.gap.undo'), moveUndo: LC.t('reel.timeline.gap.moveUndo'), insUndo: LC.t('reel.timeline.gap.insUndo'), liftUndo: LC.t('reel.timeline.gap.liftUndo'), rippleUndo: LC.t('reel.timeline.gap.rippleUndo'),   // reelgap 復原清單名稱 ≤8
      gapDeleted: LC.t('reel.timeline.gap.deleted'), gapDel: LC.t('reel.timeline.gap.del'), gapHead: LC.t('reel.timeline.gap.head'), rippleDel: LC.t('reel.timeline.gap.rippleDel'),   // 吐司／右鍵選單
      tipOver: LC.t('reel.timeline.gap.tipOver'), tipIns: LC.t('reel.timeline.gap.tipIns'), lifted: LC.t('reel.timeline.gap.lifted'), rippled: LC.t('reel.timeline.gap.rippled')   // 拖曳提示／刪除吐司
    };
    const txf = (k, o) => String(TL_TX[k]).replace(/\{(\w+)\}/g, (m, x) => o && o[x] != null ? o[x] : m);
    /* W10：音樂片段也有音量線＋淡入淡出把手（取代右欄「音樂淡入」鈕）。fade_in／fade_out 存在每條音樂上；沒設＝舊專案的 settings.audio.music_fade_in（預設 0.3 秒）與淡出 0.5 秒，照樣畫出來 */
    function musFade(a) { const au = (store.settings && store.settings() || {}).audio || {}; return { fi: a.fade_in != null ? +a.fade_in || 0 : au.music_fade_in != null ? +au.music_fade_in || 0 : 0.3, fo: a.fade_out != null ? +a.fade_out || 0 : 0.5 }; }
    function musLive(a) { return drag && (drag.kind === 'mgain' || drag.kind === 'mfade') && drag.id === a.id && drag.cur ? Object.assign({}, a, drag.cur) : a; }
    function musVol(a, st, y, h) {   /* 這條音樂的音量線幾何（成片裡實際放的長度＝到整支結尾為止，跟輸出一樣在那裡淡出） */
      const L = musLen(a), T = total() - st, d = T > 0.1 ? Math.min(L, T) : L, F = musFade(a), x0 = X(st), w = Math.max(1, X(st + d) - x0);
      const c = { gain_db: +a.gain_db || 0, mute: a.mute, fade_in: F.fi, fade_out: F.fo, fade_in_curve: a.fade_in_curve, fade_out_curve: a.fade_out_curve }, o = { t: st, d }, B = { y, h }; return { c, o, x0, w, B, V: volGeo(c, o, x0, w, B) }; }
    function musVolHit(a, r, px, py) {
      const sel = !!(store.sel && store.sel.kind === 'music' && store.sel.id === a.id); if (!sel && !fhovIs('music', a.id)) return null; const q = musVol(a, a.start_s || 0, r.y + 2, r.h - 4), V = q.V; if (q.w < 24) return null;
      { const sq = sqHit(V, px, py); if (sq) return Object.assign({ zone: 'mvol', part: sq, id: a.id, row: r }, q); } if (!sel) return null;
      if (Math.abs(py - V.yl) <= 3 && px > q.x0 + V.fi + 2 && px < q.x0 + q.w - V.fo - 2) return Object.assign({ zone: 'mvol', part: 'line', id: a.id, row: r }, q);
      return null; }
    function drawAudioClip(g, r, x0, w, active, isS, lifted, label, col, trkOn, mono, c, o) {
      if (!r || r.y + r.h < 0) return; const y = r.y + 2, h = r.h - 4;
      g.save(); g.globalAlpha = lifted ? .35 : 1; rrect(g, x0, y, w, h, 3); g.fillStyle = hexA(col, active && trkOn ? .55 : .16); g.fill();
      const P = active && r.kind === 'orig' ? peaksOf(media(c.media)) : null;   /* 原始聲音：有素材的真波形就畫真的（#23-3），還沒算好先畫示意 */
      if (P && P.pk && w > 4) { g.save(); g.clip(); const n = P.pk.length, sp = c.speed || 1, mid = y + h / 2; g.fillStyle = hexA('#ffffff', trkOn ? .45 : .18); const ev = volEnv(c, o); for (let px = Math.max(x0 + 1, HEAD_W); px < x0 + w - 1; px += 2) { const srcT = srcAt(c, tOf(px) - o.t); const k = Math.max(0, Math.min(n - 1, Math.floor(srcT / P.dur * n))); const v = Math.max(0.04, Math.min(1, (+P.pk[k] || 0) * ev(tOf(px)))) * (h / 2 - 1); g.fillRect(px, mid - v, 1.5, v * 2); } g.restore(); }
      else if (active && w > 4) { g.save(); g.clip(); g.strokeStyle = hexA('#ffffff', trkOn ? .35 : .15); g.lineWidth = 1; g.beginPath(); const mid = y + h / 2; for (let px = x0 + 2; px < x0 + w - 2; px += 3) { const k = Math.abs(Math.sin((px - x0) * 0.37 + (o.t * 7))) * 0.6 + 0.2; g.moveTo(px, mid - k * h / 2.6); g.lineTo(px, mid + k * h / 2.6); } g.stroke(); g.restore(); }
      else if (!active && w > 6) { g.save(); g.clip(); g.strokeStyle = hexA('#ffffff', .08); g.lineWidth = 1; g.beginPath(); for (let k = -h; k < w; k += 6) { g.moveTo(x0 + k, y + h); g.lineTo(x0 + k + h, y); } g.stroke(); g.restore(); }
      g.font = '11px ' + mono; if (label && g.measureText(label).width <= w - 12) { g.save(); g.beginPath(); g.rect(x0 + 3, y, w - 6, h); g.clip(); g.font = '11px ' + mono;   /* W11a #22：寬度放不下整個標籤就只畫色塊（滑過看） */ g.textBaseline = 'middle'; g.fillStyle = active && trkOn ? 'rgba(255,255,255,.85)' : 'rgba(255,255,255,.45)'; g.fillText(label, x0 + 6, y + h / 2 + 1); g.restore(); }
      if (active && c && o) drawVol(g, c, o, x0, w, { y, h }, isS, fhovIs('story', c.id));
      if (isS) { rrect(g, x0 + 0.5, y + 0.5, w - 1, h - 1, 3); g.strokeStyle = C('--tl-sel'); g.lineWidth = active ? 1.5 : 1; g.stroke(); }
      g.restore();
    }
    /* ---------- 字卡軌（kacha-44）：拖中間＝移動、拖兩端＝改起點／長度（吸附同其他軌：接點、播放頭、旁白音樂頭尾、其他字卡頭尾；Alt 不吸）；重疊的字卡分道上下並排 ---------- */
    const cards = () => D().cards || [];
    /* ---------- A5 疊加影像軌（V2…V5；資料 store.layers()，時間／幾何 window.ReelOverlay） ---------- */
    const ovDoc = () => (store.layers ? store.layers() : (D().layers || { tracks: [], items: [] }));
    const ovItems = () => ovDoc().items || [];
    const ovTrk = () => (store.ovTracks ? store.ovTracks() : [{ id: 'v2', hidden: false, locked: false }]);
    const ovT = tid => ovTrk().find(t => t.id === tid) || { id: tid, hidden: false, locked: false };
    let dropOv = null;                                                  /* 素材拖到疊加列的落點 {t, tid} */
    function ovLive(x) { return drag && drag.kind === 'ov' && drag.id === x.id && drag.cur ? Object.assign({}, x, drag.cur) : x; }
    function ovName(x) { const m = media(x.media); return x.name || (m ? base(m.rel) : String(x.source || x.media || '')); }
    function ovLockMsg() { toast(TL_TX.ovLocked); }
    function ovSetTrack(tid, patch, label) { store.editLayers(label, d => { let t = d.tracks.find(q => q.id === tid); if (!t) { t = { id: tid, hidden: false, locked: false }; d.tracks.push(t); d.tracks.sort((a, b) => window.ReelOverlay.TRACK_IDS.indexOf(a.id) - window.ReelOverlay.TRACK_IDS.indexOf(b.id)); } Object.assign(t, patch); }); btnSig = ''; req(); }
    function ovNewTrack() { const ids = window.ReelOverlay.TRACK_IDS, have = ovTrk().map(t => t.id), top = Math.max(...have.map(k => ids.indexOf(k))); return top + 1 < ids.length ? ids[top + 1] : null; }
    function drawOv(g, r, W, sans, mono) {
      const T = ovT(r.tid), col = C('--clip-ov') || '#2f8a86', pt = store.view ? store.view.t || 0 : 0, its = ovItems().map(ovLive).filter(x => x.track === r.tid);
      if (!its.length && r.y + r.h > 0) { g.fillStyle = C('--tl-mute'); g.font = '11px ' + sans; g.textBaseline = 'middle'; g.fillText(TL_TX.ovEmpty, L0 + 8, r.y + r.h / 2 + 1); }
      for (const x of its) { const a = X(x.start_s), b = X(x.start_s + x.dur); if (b < HEAD_W || a > W) continue; const x0 = a + GAP / 2, w = Math.max(2, b - a - GAP), y0 = r.y + 2, h = r.h - 4, on = pt >= x.start_s && pt < x.start_s + x.dur, isS = store.sel && store.sel.kind === 'ov' && store.sel.id === x.id;
        g.save(); g.globalAlpha = T.hidden ? 0.35 : 1; rrect(g, x0, y0, w, h, 3); g.fillStyle = hexA(col, on ? .95 : .72); g.fill(); g.fillStyle = hexA('#ffffff', on ? .18 : .08); g.fillRect(x0, y0, w, 2);
        if (w > 30) { g.beginPath(); g.rect(x0 + 2, y0, w - 4, h); g.clip(); g.fillStyle = '#fff'; g.textBaseline = 'middle'; let tx = x0 + 6;
          if (!x.mute) { g.save(); g.strokeStyle = '#fff'; g.fillStyle = '#fff'; g.lineWidth = 1.2; const cy = y0 + h / 2; g.beginPath(); g.moveTo(tx, cy - 2); g.lineTo(tx + 3, cy - 2); g.lineTo(tx + 6, cy - 5); g.lineTo(tx + 6, cy + 5); g.lineTo(tx + 3, cy + 2); g.lineTo(tx, cy + 2); g.closePath(); g.fill(); g.beginPath(); g.arc(tx + 6, cy, 4, -0.8, 0.8); g.stroke(); g.restore(); tx += 14; }   /* D4：打開聲音的疊加片段＝喇叭 icon（預設靜音不畫） */
          g.font = '11.5px ' + sans; const ds = (+x.dur).toFixed(1) + 's'; g.fillText(ovName(x), tx, y0 + h / 2 + 1); g.font = '11px ' + mono; g.fillStyle = 'rgba(255,255,255,.7)'; const dw = g.measureText(ds).width; if (w > dw + 60) g.fillText(ds, x0 + w - dw - 6, y0 + h / 2 + 1); }
        g.restore();
        if (isS) { rrect(g, x0 + 0.5, y0 + 0.5, w - 1, h - 1, 3); g.strokeStyle = C('--tl-sel'); g.lineWidth = 2; g.stroke(); } }
    }
    function ovLink(g, G) {   /* 選到的疊加片段：從它的開頭畫一條細線＋小點到它接的那段 V1（D2：跟著那段走） */
      const sel = store.sel || {}; if (sel.kind !== 'ov' || !G.R.v) return; const x0 = ovItems().find(x => x.id === sel.id); if (!x0) return; const x = ovLive(x0), r = G.R['ov:' + x.track]; if (!r) return;
      const o = layout(story()).find(q => q.c.id === (x.anchor || {}).clip), px = Math.round(X(x.start_s)) + 0.5, vy = G.R.v.y + 3, acc = C('--tl-sel');
      g.save(); g.strokeStyle = acc; g.fillStyle = acc; g.lineWidth = 1; g.beginPath(); g.moveTo(px, r.y + r.h - 2); g.lineTo(px, vy); g.stroke(); g.beginPath(); g.arc(px, vy, 2.5, 0, Math.PI * 2); g.fill();
      if (o) { const a = X(o.t); g.globalAlpha = .6; g.fillRect(Math.max(HEAD_W, Math.min(a, px)), vy - 0.5, Math.abs(px - a), 1); } g.restore();
    }
    function ovTip(id) { const x = ovItems().find(q => q.id === id); if (!x) return ''; const i = story().findIndex(c => c.id === (x.anchor || {}).clip); return txf('ovTip', { name: ovName(x), tc: fmtTC(x.start_s), dur: (+x.dur).toFixed(2), n: i + 1, snd: x.mute ? TL_TX.ovMuted : TL_TX.ovSound }); }
    function ovRemove(ids) { ids = ids.filter(id => ovItems().some(x => x.id === id)); if (!ids.length) return false; if (ids.some(id => ovT((ovItems().find(x => x.id === id) || {}).track).locked)) { ovLockMsg(); return true; } const g2 = new Set(ids); store.editLayers(TL_TX.ovUndoDel, d => { d.items = d.items.filter(x => !g2.has(x.id)); }); if (store.sel && store.sel.kind === 'ov' && g2.has(store.sel.id)) store.select(null); toast(txf('ovDeleted', { mod: MOD })); req(); return true; }
    function ovMute(id) { const x = ovItems().find(q => q.id === id); if (!x) return; if (ovT(x.track).locked) { ovLockMsg(); return; } store.editLayers(x.mute ? TL_TX.ovUndoUnmute : TL_TX.ovUndoMute, d => { const y = d.items.find(q => q.id === id); if (y) y.mute = !y.mute; }); req(); }
    function ovDrop(ids, t, tid) { if (ovT(tid).locked) { ovLockMsg(); return; } let st = Math.max(0, t); for (const id of ids) { const nid = store.addOverlay ? store.addOverlay(id, st, tid) : null; const x = nid && ovItems().find(q => q.id === nid); if (x) st = x.start_s + x.dur; } req(); }
    function cardLive(c) { if (drag && drag.group && drag.gk === 'card' && c.id !== drag.id) return gShift('card', c); return drag && drag.kind === 'card' && drag.id === c.id && drag.cur ? Object.assign({}, c, drag.cur) : c; }
    function cardLanes() {   /* 依開始時間排，放進第一條不重疊的道 → {lane:{id:道}, n:道數} */
      const L = cards().map(cardLive).slice().sort((a, b) => (a.start_s - b.start_s) || String(a.id).localeCompare(String(b.id))), ends = [], lane = {};
      for (const c of L) { let k = ends.findIndex(e => e <= c.start_s + 1e-6); if (k < 0) { k = ends.length; ends.push(0); } ends[k] = c.start_s + c.dur; lane[c.id] = k; }
      return { lane, n: ends.length };
    }
    function cardRect(r, c, CL) { const k = CL.lane[c.id] || 0, n = Math.max(1, CL.n), lh = (r.h - 4) / n; return { x0: X(c.start_s), x1: X(c.start_s + c.dur), y: r.y + 2 + k * lh, h: lh - 1 }; }
    function drawCards(g, r, W, sel, sans) {
      const CL = cardLanes(), col = C('--clip-card') || '#b0457f';
      if (!cards().length && r.y + r.h > 0) { g.fillStyle = C('--tl-mute'); g.font = '11px ' + sans; g.textBaseline = 'middle'; g.fillText(LC.t('reel.timeline.s.drawCards.01'), L0 + 8, r.y + r.h / 2 + 1); return; }
      for (const c0 of cards()) { const c = cardLive(c0), q = cardRect(r, c, CL); if (q.x1 < HEAD_W || q.x0 > W) continue; const isS = gSel('card', c.id);
        g.save(); rrect(g, q.x0 + 0.5, q.y, Math.max(2, q.x1 - q.x0 - 1), q.h, 3); g.fillStyle = hexA(col, .85); g.fill(); g.clip();
        const tx = Math.max(q.x0, HEAD_W) + 6; if (Math.min(q.x1, W) - tx > 14) { g.font = '11px ' + sans; g.textBaseline = 'middle'; g.fillStyle = '#fff'; g.fillText(String(c.text || '').replace(/\n/g, ' '), tx, q.y + q.h / 2 + 1); }
        g.restore();
        if (isS) { rrect(g, q.x0 + 1, q.y + 0.5, Math.max(2, q.x1 - q.x0 - 2), q.h - 1, 3); g.strokeStyle = C('--tl-sel'); g.lineWidth = 2; g.stroke(); } }
    }
    /* ---------- 關鍵影格 ◆（kacha-56）：選到的片段（畫在影像條下緣）或字卡（畫在字卡條中間）；點＝播放頭跳過去、拖＝改時間（同一時間的各屬性一起動）、右鍵＝刪除／跳到 ---------- */
    function kfDots() {
      const sel = store.sel || {}, G = geo(), out = []; if (sel.kind !== 'story' && sel.kind !== 'card') return out; let c, base, len, y;
      if (sel.kind === 'story') { c = story().find(k => k.id === sel.id); const o = c && layout(liveList()).find(o => o.c.id === c.id), r = vRect(G.R.v, c); if (!o || !r) return out; base = o.t; len = o.d; y = r.y + r.h - 8; }
      else { c = cards().find(k => k.id === sel.id); const r = G.R.card; if (!c || !r) return out; base = +c.start_s || 0; len = +c.dur || 3; const q = cardRect(r, cardLive(c), cardLanes()); y = q.y + q.h / 2; }   /* fix87：◆ 畫在那張字卡自己的道上 */
      if (!c || !c.kf) return out; const ts = [];
      for (const k in c.kf) for (const p of c.kf[k] || []) { let q = ts.find(z => Math.abs(z.t - p.t) < 0.04); if (!q) { q = { t: p.t, props: [] }; ts.push(q); } q.props.push(k); }
      for (const q of ts) { const kt = drag && drag.kind === 'kf' && drag.id === c.id && drag.cur != null && Math.abs(q.t - drag.orig) < 0.04 ? drag.cur : q.t; out.push({ kind: sel.kind, id: c.id, t: q.t, kt, props: q.props, base, len, x: X(base + kt), y }); }
      return out;
    }
    /* P2b（uxspec 3-3）：7×7 菱形、--tl-text 填色＋1px --tl-edge 描邊；播放頭正好在上面＝--tl-sel 填色；點過（選取）的＝9×9＋--tl-sel 描邊。只畫選取中的片段／字卡 */
    let kfPick = null;   /* { id, t }：最後點／拖的那個 ◆ */
    function drawKfDots(g) {
      const ph = store.view ? store.view.t || 0 : 0, tx = C('--tl-text') || '#c8c8c8', ed = C('--tl-edge') || '#121212', sl = C('--tl-sel') || '#f2c94c';
      for (const d of kfDots()) { if (d.x < HEAD_W - 6 || d.x > cv.clientWidth + 6) continue;
        const on = Math.abs(d.base + d.t - ph) < 0.04 && !(drag && drag.kind === 'kf'), pk = kfPick && kfPick.id === d.id && Math.abs(kfPick.t - d.kt) < 0.04, r = pk ? 4.5 : 3.5;
        g.save(); g.translate(Math.round(d.x) + 0.5, Math.round(d.y) + 0.5); g.beginPath(); g.moveTo(0, -r); g.lineTo(r, 0); g.lineTo(0, r); g.lineTo(-r, 0); g.closePath();
        g.fillStyle = on ? sl : hexA(tx, .55); g.fill(); g.lineWidth = 1; g.strokeStyle = on || pk ? sl : hexA(tx, .9); g.stroke(); g.restore(); }   /* tr98：◆ 半透明（方案 A 玻璃＝半透明填＋細邊；播放頭在上／點選＝--tl-sel） */
    }
    function kfTip(d) { const KFN = window.TLSHARED.KF; return LC.t('reel.timeline.c.kfTip.01', { join: d.props.map(k => (KFN.prop(d.kind, k) || {}).name || k).join(LC.t('reel.x.tl.007')) + '', fmtTC: fmtTC(d.base + d.t) + '' }); }
    function kfEase(d, ez) { const set = x => { for (const k of Object.keys(x.kf || {})) { const i = window.TLSHARED.KF.near(x, k, d.t); if (i >= 0) x.kf[k][i].ease = ez; } }, nm = LC.t('reel.timeline.c.kfEase.01', { v: (window.TLSHARED.PROP.EASE[ez][0]) + '' });
      if (d.kind === 'story') store.edit(nm, st => { const x = st.find(k => k.id === d.id); if (x) set(x); }); else editCards(nm, list => { const x = list.find(k => k.id === d.id); if (x) set(x); }); }
    function kfEaseOf(d) { const c = d.kind === 'story' ? story().find(k => k.id === d.id) : cards().find(k => k.id === d.id); if (!c || !c.kf) return 'inout'; for (const k of d.props) { const L = c.kf[k] || [], p = L.find(q => Math.abs(q.t - d.t) < 0.04); if (p) return p.ease || 'inout'; } return 'inout'; }
    function kfDelete(d) { if (d.kind === 'story' && locked('v')) { lockMsg('v'); return true; } kfPick = null; const del = x => { for (const k of Object.keys(x.kf || {})) { const i = window.TLSHARED.KF.near(x, k, d.t); if (i >= 0) window.TLSHARED.KF.remove(x, k, i); } };
      if (d.kind === 'story') store.edit(LC.t('reel.timeline.s.kfDelete.01'), st => { const x = st.find(k => k.id === d.id); if (x) del(x); }); else editCards(LC.t('reel.timeline.s.kfDelete.01'), list => { const x = list.find(k => k.id === d.id); if (x) del(x); }); toast(LC.t('reel.timeline.c.kfDelete.01', { MOD: MOD + '' })); req(); return true; }
    function cardTip(id) { const c = cards().find(k => k.id === id); return c ? LC.t('reel.timeline.c.cardTip.01', { replace: String(c.text || '').replace(/\n/g, ' ') + '', fmtTC: fmtTC(c.start_s) + '', toFixed: ((+c.dur).toFixed(1)) + '' }) : ''; }
    function editCards(label, fn) { if (store.editCards) return store.editCards(label, fn); }
    /* fx86 旁白／字卡多選（store.selX）：gIds＝這種東西目前選到的 id（多選或單選）；拖的時候整組一起移（drag.group＋drag.gd 位移） */
    const gIds = kind => store.groupIds ? store.groupIds(kind) : (store.sel && store.sel.kind === kind ? [store.sel.id] : []);
    const gSel = (kind, id) => gIds(kind).includes(id);
    function gToggle(kind, id, range) {
      const L = kind === 'voice' ? vos() : cards(), cur = gIds(kind); let ids;
      if (range && store.sel && store.sel.kind === kind) { const a = L.find(x => x.id === store.sel.id), b = L.find(x => x.id === id); const t0 = Math.min(+a.start_s || 0, +b.start_s || 0), t1 = Math.max(+a.start_s || 0, +b.start_s || 0);
        ids = [...new Set(cur.concat(L.filter(x => (+x.start_s || 0) >= t0 - 1e-6 && (+x.start_s || 0) <= t1 + 1e-6 && (kind !== 'voice' || vtr(x) === vtr(b) || vtr(x) === vtr(a))).map(x => x.id)))]; }   /* Shift＝範圍（照起點；旁白限兩端所在的軌） */
      else ids = cur.includes(id) ? cur.filter(x => x !== id) : cur.concat([id]);   /* ⌘／Ctrl＝加減 */
      store.selectGroup ? store.selectGroup(kind, ids, ids.includes(id) ? id : null) : store.select(kind, id); req(); }
    function gShift(kind, x) { return drag && drag.group && drag.gk === kind && drag.gd != null && drag.group.includes(x.id) && x.id !== drag.id ? Object.assign({}, x, { start_s: r4((+x.start_s || 0) + drag.gd) }) : x; }
    function voLive(v) { if (drag && drag.group && drag.gk === 'voice') return gShift('voice', v.id === drag.id && drag.cur ? Object.assign({}, v, drag.cur) : v); if (!drag || drag.kind !== 'vo') return v; if (drag.id === v.id) return drag.cur ? Object.assign({}, v, drag.cur) : v; const p = drag.push && drag.push.find(x => x.id === v.id); return p ? Object.assign({}, v, p) : v; }
    /* 旁白拖到相鄰旁白上（2026-11-15 作者）：先吸附（磁鐵），繼續拖＝把相鄰那段往內壓（修剪它的頭或尾，最短留 0.1 秒，拖的這段停在那裡）；Alt＝不吸附、可重疊（原本的行為）。
       左右以拖之前的中心點分；回傳要一起改的相鄰旁白 [{id,start_s,in_s,out_s}]，cur 就地夾住 */
    function voPush(id, o, cur, edge) {
      const MIN = 0.1, oc = o.start_s + (o.out_s - o.in_s) / 2, R = [], Lf = [];
      const tk = vtr(vos().find(x => x.id === id));
      for (const v of vos()) { if (v.id === id || vtr(v) !== tk) continue; const s = v.start_s || 0, i = v.in_s || 0, ou = v.out_s != null ? v.out_s : v.dur;   /* W6：只推同一條旁白軌 */ if (!(ou - i > 0)) continue; const q = { id: v.id, s, e: s + (ou - i), i, ou }; ((q.s + q.e) / 2 >= oc ? R : Lf).push(q); }
      const hi = Math.min.apply(null, [Infinity].concat(R.map(q => q.e - MIN))), lo = Math.max.apply(null, [-Infinity].concat(Lf.map(q => q.s + MIN)));
      let a = cur.start_s, b = a + (cur.out_s - cur.in_s);
      if (edge !== 'in' && b > hi) { const d = b - hi; if (edge === 'out') cur.out_s -= d; else cur.start_s -= d; }
      a = cur.start_s; if (edge !== 'out' && a < lo) { const d = lo - a; cur.start_s += d; if (edge === 'in') cur.in_s += d; }
      a = cur.start_s; b = a + (cur.out_s - cur.in_s); const out = [];
      for (const q of R) if (q.s < b - 1e-4) out.push({ id: q.id, start_s: r4(b), in_s: r4(q.i + (b - q.s)), out_s: q.ou });
      for (const q of Lf) if (q.e > a + 1e-4) out.push({ id: q.id, start_s: q.s, in_s: q.i, out_s: r4(q.ou - (q.e - a)) });
      return out;
    }
    function drawVoice(g, v0, r, W, sel, mono, sans) {
      const v = voLive(v0); const L = voLen(v); const x0 = X(v.start_s || 0), x1 = X((v.start_s || 0) + L); if (x1 < HEAD_W || x0 > W) return;
      const y = r.y + 2, h = r.h - 4; const isS = gSel('voice', v.id); const on = heard('vo') && !v.mute;
      g.save(); rrect(g, x0 + 0.5, y, Math.max(2, x1 - x0 - 1), h, 3); g.fillStyle = hexA(VO_COL, on ? .6 : .2); g.fill(); g.clip();
      const mid = y + h / 2, cx0 = Math.max(x0, HEAD_W), cx1 = Math.min(x1, W);
      if (Array.isArray(v.peaks) && v.peaks.length > 1 && v.dur) { const n = v.peaks.length; g.fillStyle = hexA('#ffffff', on ? .5 : .22);
        for (let px = cx0; px < cx1; px += 2) { const srcT = (v.in_s || 0) + (tOf(px) - (v.start_s || 0)); const k = Math.max(0, Math.min(n - 1, Math.floor(srcT / v.dur * n))); const hh = Math.max(0.04, Math.min(1, +v.peaks[k] || 0)) * (h - 6); g.fillRect(px, mid - hh / 2, 1.5, hh); } }
      else { g.fillStyle = hexA('#ffffff', on ? .18 : .08); g.fillRect(cx0, mid - h * 0.2, cx1 - cx0, h * 0.4); }
      const tx = Math.max(x0, HEAD_W) + 6, room = Math.min(x1, W) - tx - 6;
      if (room > 24) { g.font = '11.5px ' + sans; g.textBaseline = 'middle'; const nm = LC.t('reel.timeline.c.drawVoice.01', { v: (v.name || base(v.file)) + '', v2: (v.mute ? LC.t('reel.timeline.s.drawVoice.01') : '') + '', v3: (v.gain_db ? '  ' + (v.gain_db > 0 ? '+' : '') + v.gain_db + ' dB' : '') + '' }); const nw = Math.min(room, g.measureText(nm).width + 8); rrect(g, tx - 4, y + 3, nw, h - 6, 3); g.fillStyle = 'rgba(20,22,24,.6)'; g.fill(); g.fillStyle = on ? '#fff' : 'rgba(255,255,255,.55)'; g.fillText(nm, tx, mid + 1); }
      g.restore();
      if (isS) { rrect(g, x0 + 1, y + 0.5, Math.max(2, x1 - x0 - 2), h - 1, 3); g.strokeStyle = C('--tl-sel'); g.lineWidth = 2; g.stroke(); }
    }
    function drawMusic(g, a, i, y, rh, W, sel, gi, mono, sans) {
      a = musLive(a); const st = drag && drag.kind === 'music' && drag.id === a.id && drag.cur != null ? drag.cur : (a.start_s || 0);
      const live = Object.assign({}, a, { start_s: st }); const x0 = X(st), x1 = X(st + musLen(a)); const h = rh - 4; y += 2;
      if (x1 < HEAD_W || x0 > W) return;
      const isS = sel.kind === 'music' && sel.id === a.id, isGrid = gi && gi.music === a.id; const on = !a.mute && heard('music'); const col = on ? MUS_COL : C('--tl-btnline');
      g.save(); rrect(g, x0 + 0.5, y, Math.max(2, x1 - x0 - 1), h, 3); g.fillStyle = hexA(col, .55); g.fill(); g.clip();
      const mid = y + h / 2, cx0 = Math.max(x0, HEAD_W), cx1 = Math.min(x1, W);
      if (Array.isArray(a.peaks) && a.peaks.length > 1) {
        const n = a.peaks.length, src0 = a.in_s || 0, dur = a.dur || musLen(a) + src0; g.fillStyle = hexA('#ffffff', on ? .45 : .25);
        for (let px = cx0; px < cx1; px += 2) { const srcT = src0 + (tOf(px) - st); const k = Math.max(0, Math.min(n - 1, Math.floor(srcT / dur * n))); const v = Math.max(0.04, Math.min(1, +a.peaks[k] || 0)); const hh = v * (h - 6); g.fillRect(px, mid - hh / 2, 1.5, hh); }
      } else { g.fillStyle = hexA('#ffffff', on ? .18 : .1); g.fillRect(cx0, mid - h * 0.2, cx1 - cx0, h * 0.4); }
      const B = beatsOf(live); const dense = B.length > 1 && (B[B.length - 1].t - B[0].t) / (B.length - 1) * view.z < 4;
      for (const b of B) { if (dense && !b.down) continue; const px = X(b.t); if (px < cx0 - 2 || px > cx1 + 2) continue; g.fillStyle = hexA(isGrid ? BEAT_COL : '#ffffff', b.down ? .85 : .4); g.fillRect(Math.round(px) - (b.down ? 1 : 0), y + (b.down ? 1 : 5), b.down ? 2 : 1, h - (b.down ? 2 : 10)); }
      g.restore();
      const r = muteRect(a, y, h); g.save(); rrect(g, r.x, r.y, r.w, r.h, 3); g.fillStyle = a.mute ? C('--tl-over') : 'rgba(0,0,0,.45)'; g.fill();
      g.strokeStyle = '#fff'; g.fillStyle = '#fff'; g.lineWidth = 1.3; const sx = r.x + 4, sy = r.y + r.h / 2;
      g.beginPath(); g.moveTo(sx, sy - 2); g.lineTo(sx + 2.5, sy - 2); g.lineTo(sx + 5.5, sy - 5); g.lineTo(sx + 5.5, sy + 5); g.lineTo(sx + 2.5, sy + 2); g.lineTo(sx, sy + 2); g.closePath(); g.fill();
      g.beginPath(); if (a.mute) { g.moveTo(sx + 8, sy - 3); g.lineTo(sx + 12, sy + 3); g.moveTo(sx + 12, sy - 3); g.lineTo(sx + 8, sy + 3); } else { g.arc(sx + 6, sy, 4, -0.9, 0.9); g.moveTo(sx + 9.5, sy - 5.5); g.arc(sx + 6, sy, 6.5, -0.9, 0.9); } g.stroke(); g.restore();
      const tx = r.x + r.w + 6, room = Math.min(x1, W) - tx - 6;
      if (room > 20) { g.save(); g.beginPath(); g.rect(tx, y, room, h); g.clip(); g.textBaseline = 'middle'; g.font = '11.5px ' + sans;
        const nm = '♪ ' + (a.name || base(a.rel || a.file) || a.id); const nmW = g.measureText(nm).width;
        const info = [a.bpm ? Math.round(a.bpm) + ' BPM' : a.beat_state === 'failed' ? LC.t('reel.timeline.s.drawMusic.01') : (a.beats || []).length ? '' : LC.t('reel.timeline.s.drawMusic.02'), isGrid ? LC.t('reel.timeline.c.drawMusic.01', { every: gi.every + '' }) : '', a.gain_db ? (a.gain_db > 0 ? '+' : '') + a.gain_db + ' dB' : '', a.mute ? LC.t('reel.timeline.s.drawMusic.03') : ''].filter(Boolean).join('  ');
        g.font = '11px ' + mono; const infoW = info ? g.measureText(info).width + 8 : 0; rrect(g, tx - 4, y + 3, nmW + infoW + 10, h - 6, 3); g.fillStyle = 'rgba(20,22,24,.72)'; g.fill();
        g.font = '11.5px ' + sans; g.fillStyle = a.mute ? 'rgba(255,255,255,.55)' : '#fff'; g.fillText(nm, tx, mid + 1);
        g.font = '11px ' + mono; g.fillStyle = 'rgba(255,255,255,.65)'; if (info) g.fillText(info, tx + nmW + 8, mid + 1); g.restore(); }
      { const q = musVol(a, st, y, h); drawVol(g, q.c, q.o, q.x0, q.w, q.B, isS, fhovIs('music', a.id)); }   /* W10：音量線＋淡入淡出（選到或滑鼠停著才有方塊把手） */
      if (isS) { rrect(g, x0 + 1, y + 0.5, Math.max(2, x1 - x0 - 2), h - 1, 3); g.strokeStyle = C('--tl-sel'); g.lineWidth = 2; g.stroke(); }
    }
    function muteRect(a, y, h) { const st = drag && drag.kind === 'music' && drag.id === a.id && drag.cur != null ? drag.cur : (a.start_s || 0); const x0 = X(st); return { x: Math.max(x0, HEAD_W + 2) + 4, y: y + 3, w: 22, h: h - 6 }; }
    /* 磁鐵吸附（2026-11-07 作者，照 Premiere Snap；開關／距離／亮線在 tlshared.js，跟訪談共用）：目標＝片段接點、播放頭、旁白／音樂頭尾、故事開頭與結尾（節拍另走 snapBeat，不重複）。
       關掉＝什麼都不吸（原本的剃刀吸播放頭、拖邊緣吸原播放頭、節拍吸附、音樂／旁白吸附也一起關）；按住 Alt＝暫停。o＝{ story:false 不含片段接點, end:false 不含結尾, skip:[片段 id], ph: 播放頭秒, skipVo, skipMus } */
    let altNow = false;   /* 剃刀游標畫線時（沒有滑鼠事件）用最後一次滑鼠事件的 Alt */
    function magCands(o) { o = o || {}; const c = [{ t: 0, k: LC.t('reel.timeline.s.magCands.01') }], ex = new Set(o.skip || []);
      if (o.story !== false) for (const q of layout(story())) { if (ex.has(q.c.id)) continue; c.push({ t: q.t, k: LC.t('reel.timeline.s.magCands.02') }, { t: q.t + q.d, k: LC.t('reel.timeline.s.magCands.02') }); }
      if (o.end !== false) c.push({ t: total(), k: LC.t('reel.timeline.s.magCands.03') });
      if (o.ph != null) c.push({ t: o.ph, k: LC.t('reel.timeline.s.magCands.04') });
      { const R = store.range ? store.range() : null; if (R && !(drag && drag.kind === 'rng')) { if (R.in_s != null) c.push({ t: R.in_s, k: LC.t('reel.timeline.s.rng.in') }); if (R.out_s != null) c.push({ t: R.out_s, k: LC.t('reel.timeline.s.rng.out') }); } }
      for (const v of vos()) { if (v.id === o.skipVo) continue; const st = v.start_s || 0, e = st + ((v.out_s != null ? v.out_s : v.dur) - (v.in_s || 0)); c.push({ t: st, k: LC.t('reel.timeline.s.setTrack.02') }, { t: e, k: LC.t('reel.timeline.s.setTrack.02') }); }
      for (const a of mus()) { if (a.id === o.skipMus) continue; const st = a.start_s || 0; c.push({ t: st, k: LC.t('reel.timeline.s.setTrack.03') }, { t: st + musLen(a), k: LC.t('reel.timeline.s.setTrack.03') }); }
      return c; }
    function magPick(t, ev, o) { if (!window.TLSHARED.snapOk(ev)) return null; return window.TLSHARED.snapNear(t, magCands(o), view.z); }
    function magScrub(t, ev) { const h = magPick(t, ev); if (drag) { drag.snapT = h ? h.t : null; drag.snapK = h ? 'mag' : ''; } return h ? h.t : t; }   /* 拖播放頭：不吸播放頭自己 */
    const curPh = () => store.view && typeof store.view.t === 'number' && isFinite(store.view.t) ? store.view.t : null;
    function bladeT(t) { const on = window.TLSHARED.snapOk({ altKey: altNow }), ph = store.view ? store.view.t : null; if (on && typeof ph === 'number' && isFinite(ph) && Math.abs(ph - t) * view.z <= SNAP_PX) return { t: Math.round(ph * fps()) / fps(), snap: true };
      const b = on ? snapBeat(t, BLADE_SNAP) : null; if (b != null) return { t: b, snap: true };
      const h = on ? window.TLSHARED.snapNear(t, magCands({ story: false, end: false }), view.z) : null; if (h) return { t: h.t, snap: true, mag: true };   /* 剃刀吸旁白／音樂頭尾（切在片段接點上沒意義，不吸） */
      return { t: Math.round(t * fps()) / fps(), snap: false }; }

    function navGeo(W) { const sw = Math.min(260, Math.max(150, W * 0.3)); return { nx: PAD + sw, nw: Math.max(40, W - PAD - (PAD + sw)) }; }
    function navThumb(W, ng) { const sp = span() * 1.1, vis = visW() / view.z; const thw = Math.max(18, Math.min(ng.nw, vis / sp * ng.nw)); const thx = Math.max(ng.nx, Math.min(ng.nx + (view.x0 / sp) * ng.nw, ng.nx + ng.nw - thw)); return { sp, vis, thx, thw }; }

    /* ---------- 軌頭 S／M 鈕（DOM，疊在畫布上；跟著垂直捲動） ---------- */
    let btnSig = '';
    const IC_SOLO = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M2.8 10.5V8.2a5.2 5.2 0 0 1 10.4 0v2.3" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/><rect x="2" y="9.4" width="3.4" height="5" rx="1.2" fill="currentColor"/><rect x="10.6" y="9.4" width="3.4" height="5" rx="1.2" fill="currentColor"/></svg>',   /* solob：耳機（獨奏） */
      IC_MUTE = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M2.2 6h2.6L8.4 3v10L4.8 10H2.2z" fill="currentColor"/><path d="M10.6 5.6a3.4 3.4 0 0 1 0 4.8" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/><path d="M1.8 1.8l12.4 12.4" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg>';   /* 喇叭斜線（靜音） */
    function buildBtns() { btnSig = ''; try { if (cv.clientWidth) placeBtns(geo()); } catch (e) {} req(); }   /* 立刻重建（不等 requestAnimationFrame：視窗在背景時 rAF 會停） */
    function placeBtns(G) {
      updHideBtn(); const T0 = TRK(); const rows = G.rows.filter(r => r.trk && (r.kind !== 'mus' || r.i <= 0)), ovr = G.rows.filter(r => r.kind === 'ov');
      const sig = rows.map(r => r.k + r.y + (T0[r.trk] || {}).solo + (T0[r.trk] || {}).mute).join('|') + '|' + ovr.map(r => r.k + r.y + JSON.stringify(ovT(r.tid))).join('|') + G.top + G.bot;
      if (sig === btnSig) return; btnSig = sig; tbtns.replaceChildren();
      for (const r of ovr) {   /* A5：疊加軌頭＝眼睛（隱藏＝監視器、輸出、交棒都不放）＋鎖頭；16px icon＋title＋aria-label */
        if (!(r.y >= G.top - 1 && r.y + r.h <= G.bot + 1)) continue; const t = ovT(r.tid), y = r.y + (r.h - 18) / 2;
        for (const [k, x, ic] of [['hidden', HEAD_W - 47, '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M1 8s2.6-5 7-5 7 5 7 5-2.6 5-7 5-7-5-7-5z" fill="none" stroke="currentColor" stroke-width="1.4"/><circle cx="8" cy="8" r="2.2" fill="currentColor"/>' + (t.hidden ? '<path d="M2 14L14 2" stroke="currentColor" stroke-width="1.6"/>' : '') + '</svg>'], ['locked', HEAD_W - 25, '<svg viewBox="0 0 16 16" aria-hidden="true"><rect x="3" y="7" width="10" height="7" rx="1.5" fill="currentColor"/><path d="M5 7V5a3 3 0 0 1 6 0' + (t.locked ? 'v2' : '') + '" fill="none" stroke="currentColor" stroke-width="1.6"/></svg>']]) {
          const b = document.createElement('button'); b.type = 'button'; b.className = 'ov' + (t[k] ? ' on' : ''); b.innerHTML = ic; b.title = txf(k === 'hidden' ? 'ovEyeTip' : 'ovLockTip', { trk: r.label }); b.setAttribute('aria-label', b.title); b.setAttribute('aria-pressed', String(!!t[k]));
          b.style.left = x + 'px'; b.style.top = y + 'px'; b.dataset.ov = r.tid + ':' + k; b.onclick = () => ovSetTrack(r.tid, { [k]: !t[k] }, txf(k === 'hidden' ? 'ovUndoEye' : 'ovUndoLock', { trk: r.label })); tbtns.append(b); } }
      for (const r of rows) {
        const vis = r.y >= G.top - 1 && r.y + r.h <= G.bot + 1; if (!vis) continue; const y = r.y + (Math.min(r.h, 28) - 18) / 2; const t = T0[r.trk] || {};
        const nm = trkName(r.trk);
        /* solob：S（耳機）在 M 左邊（疊加軌眼睛那一欄）、M 換喇叭斜線；icon 優先，說明收 tooltip，aria-label 短（獨奏／靜音） */
        const bs = document.createElement('button'); bs.type = 'button'; bs.className = 's' + (t.solo ? ' on' : ''); bs.innerHTML = IC_SOLO; bs.title = LC.t('reel.timeline.c.solo.01', { nm: nm + '' }); bs.setAttribute('aria-label', LC.t('reel.timeline.s.solo.01')); bs.setAttribute('aria-pressed', String(!!t.solo)); bs.style.left = (HEAD_W - 47) + 'px'; bs.style.top = y + 'px'; bs.onclick = () => setTrack(r.trk, 'solo');
        const bm = document.createElement('button'); bm.type = 'button'; bm.className = 'm' + (t.mute ? ' on' : ''); bm.innerHTML = IC_MUTE; bm.title = LC.t('reel.timeline.c.placeBtns.01', { nm: nm + '' }); bm.setAttribute('aria-label', LC.t('reel.timeline.s.solo.02')); bm.setAttribute('aria-pressed', String(!!t.mute)); bm.style.left = (HEAD_W - 25) + 'px'; bm.style.top = y + 'px'; bm.onclick = () => setTrack(r.trk, 'mute');
        bs.dataset.trk = bm.dataset.trk = r.trk; tbtns.append(bs, bm);
      }
    }

    // 命中測試
    /* fx86 轉場塊（比照 Premiere／FCP／CapCut）：套了轉場的接縫上畫一個跨兩段的小方塊——寬＝轉場長度（接點置中的轉場以接縫為中心；溶接＝兩段重疊那塊），
       放在影像列上半（下半是音量線／淡入淡出方塊、接縫上下仍可拖修剪）。點＝選取（右欄開「轉場」）、雙擊同；拖左右邊＝長度（對稱、吸附到格、夾在兩段可用長度內），
       放開一個復原點；選取後 Delete／Backspace 或右鍵「刪除轉場」＝回直接切。trSel＝選到的轉場（那一段的 id；store.sel 同時選那一段） */
    let trSel = null;
    function trSpan(L, i) { const o = L[i], tr = o && o.c.trans_in; if (i < 1 || !tr || !tr.type || tr.type === 'cut') return null; const d = +tr.dur || 0.3; return tr.type === 'dissolve' ? { a: o.t, b: o.t + (o.ov || 0), d, ty: tr.type } : { a: o.t - d / 2, b: o.t + d / 2, d, ty: tr.type }; }
    const trMax = (L, i) => Math.max(0.1, Math.min(2, story()[i - 1] ? lenOf(story()[i - 1]) : 2, story()[i] ? lenOf(story()[i]) : 2));
    /* tric88：轉場疊層——半透明蓋在兩段縮圖上（寬＝轉場長度，隨長度左右伸縮；最窄 24px）。畫的範圍＝可抓的範圍＝軌高 50% 置中（rv89；fy／fh 同 y／h）。
       邊緣命中區 12px（左右各向內 6px，QA Q29）。icon＝兩個交疊的畫面框（A、B），框距隨疊層寬度拉開、中間出現交接箭頭；窄到放不下就退回交疊的最小版本 */
    const TR_MINW = 24, TR_EDGE = 6;
    function trRect(sp, r) { let x0 = X(sp.a), x1 = X(sp.b); if (x1 - x0 < TR_MINW) { const m = (x0 + x1) / 2; x0 = m - TR_MINW / 2; x1 = m + TR_MINW / 2; } const fh = r.h < 32 ? r.h - 4 : Math.max(16, Math.round(r.h * 0.5)), fy = r.y + Math.round((r.h - fh) / 2); return { x0, x1, y: fy, h: fh, fy, fh }; }   /* rv89：畫的範圍＝可抓的範圍＝軌高 50% 置中（矮軌 r.h−4） */
    function trBlockAt(r, px, py) {
      if (!r || r.kind !== 'v') return null; const L = layout(liveList());
      for (let i = 1; i < L.length; i++) { const sp = trSpan(L, i); if (!sp) continue; const q = trRect(sp, r); if (px < q.x0 - 5 || px > q.x1 + 5 || py < q.y - 1 || py > q.y + q.h + 1) continue;
        const w = q.x1 - q.x0, eg = Math.min(TR_EDGE, w * 0.4), edge = px - q.x0 <= eg ? 'in' : q.x1 - px <= eg ? 'out' : null;   /* 邊緣：內 6px＋外 5px＝共 11px */
        return { zone: 'trblk', id: L[i].c.id, i, edge, row: r, sp }; }
      return null;
    }
    let trHov = null;
    function trIcon(g, mx, my, w, h, ink) {
      const s = Math.max(7, Math.min(13, Math.round(h * 0.42))), half = w / 2 - TR_EDGE - 3;
      let d = Math.max(s * 0.28, Math.min((w - 26) / 3.4, half - s / 2));   /* 兩框中心離中線的距離：疊層越寬、框距越開 */
      g.save(); g.lineJoin = 'round'; g.lineCap = 'round';
      const A = { x: mx - d - s / 2, y: my - s / 2 }, B = { x: mx + d - s / 2, y: my - s / 2 };
      const gap = B.x - (A.x + s);   /* >0＝兩框分開 */
      if (gap >= 10) {   /* 夠寬：兩框＋中間的交接箭頭 */
        g.lineWidth = 1.4; g.strokeStyle = ink; rrect(g, A.x, A.y, s, s, 2); g.stroke(); g.fillStyle = hexA(ink, .5); g.fill(); rrect(g, B.x, B.y, s, s, 2); g.stroke();
        const ax0 = A.x + s + 3, ax1 = B.x - 3; g.beginPath(); g.moveTo(ax0, my); g.lineTo(ax1, my); g.moveTo(ax1 - 3.5, my - 3); g.lineTo(ax1, my); g.lineTo(ax1 - 3.5, my + 3); g.lineWidth = 1.3; g.stroke();
      } else {   /* 窄：兩框交疊，重疊處加深＝兩段畫面疊在一起漸變 */
        g.lineWidth = 1.5; g.strokeStyle = ink; g.fillStyle = hexA(ink, .28); rrect(g, A.x, A.y, s, s, 2); g.fill(); g.stroke(); rrect(g, B.x, B.y, s, s, 2); g.fill(); g.stroke();
        const ox = B.x, ow = A.x + s - B.x; if (ow > 1.5) { g.fillStyle = hexA(ink, .5); g.fillRect(ox + .75, A.y + .75, ow - 1.5, s - 1.5); }
      }
      g.restore();
    }
    function drawTrBlocks(g, L, vR, W, sans) {
      if (!vR) return; const sid = trSel && store.sel && store.sel.kind === 'story' && store.sel.id === trSel ? trSel : null;
      for (let i = 1; i < L.length; i++) { const sp = trSpan(L, i); if (!sp) continue; const q = trRect(sp, vR); if (q.x1 < HEAD_W || q.x0 > W) continue; const id = L[i].c.id, on = sid === id, hv = trHov === id || (drag && drag.kind === 'trdur' && drag.id === id), w = q.x1 - q.x0;
        g.save(); g.beginPath(); g.rect(HEAD_W, 0, W - HEAD_W, 1e5); g.clip();
        /* 疊層：中性半透明框（tr98：不畫 icon；滑過＝底略亮，選取＝--tl-sel 邊 2px） */
        const gr = g.createLinearGradient(q.x0, 0, q.x1, 0), fl = hv || on ? (FX.trFillMid || 'rgba(227,232,238,.15)') : (FX.trFill || 'rgba(227,232,238,.09)');
        gr.addColorStop(0, fl); gr.addColorStop(.5, FX.trFillMid || 'rgba(227,232,238,.15)'); gr.addColorStop(1, fl);
        g.globalAlpha = 1; rrect(g, q.x0 + .5, q.fy + .5, w - 1, q.fh - 1, 4); g.fillStyle = gr; g.fill();
        g.setLineDash([]); rrect(g, q.x0 - .5, q.fy - .5, w + 1, q.fh + 1, 4.5); g.strokeStyle = FX.trEdge; g.lineWidth = 1; g.stroke();   /* 外圈細暗邊：淺色縮圖上淡框才看得到 */
        rrect(g, q.x0 + .5, q.fy + .5, w - 1, q.fh - 1, 4); g.strokeStyle = on ? FX.trSel : FX.trLine; g.lineWidth = on ? 2 : 1; g.stroke();
        /* 可抓的左右邊：只在滑過／選取時畫細握把（命中區不變） */
        if (on || hv) { g.fillStyle = FX.trInk; rrect(g, q.x0 + 2, q.y + 3, 2, q.h - 6, 1); g.fill(); rrect(g, q.x1 - 4, q.y + 3, 2, q.h - 6, 1); g.fill(); }
        const icy = q.fy + q.fh / 2;
        if (drag && drag.kind === 'trdur' && drag.id === id && drag.cur && w >= 44) { const tx = (+drag.cur.dur).toFixed(2) + ' s'; g.font = '600 10px ' + sans; g.textAlign = 'center'; g.textBaseline = 'alphabetic'; g.fillStyle = FX.trInk; g.fillText(tx, q.x0 + w / 2, icy + 24); }   /* 拖曳中：長度（秒）顯示在疊層上 */
        g.restore(); }
    }
    function inspOpen(kind, n) { const I = window.ReelInspector; if (I && I.openTile) I.openTile(kind, n); if (store.panel && store.panelOpen && !store.panelOpen('insp')) store.panel('insp', true); }   /* eqsel E（作者 2026-11-29）：右鍵「聲音…」「調色…」＝打開右欄同一個面板（同 trOpen） */
    function ovAudOpen() {   /* ctxmenu U14：疊加片段右鍵「聲音…」＝打開右欄、捲到疊加設定頁的「聲音」那一節 */
      if (store.panel && store.panelOpen && !store.panelOpen('insp')) store.panel('insp', true);
      let n = 0; const go = () => { const b = document.querySelector('#rInspMount [data-k="o-snd"]'); if (b && b.getClientRects().length) { const sec = b.closest('section') || b; sec.scrollIntoView({ block: 'nearest' }); b.focus({ preventScroll: true }); return; } if (++n < 40) setTimeout(go, 25); }; setTimeout(go, 30);   /* 晚一拍：選單關閉時會把焦點還給時間軸 */
    }
    const inspAud = kind => ({ label: LC.t('reel.timeline.ctx.aud'), title: LC.t('reel.timeline.ctx.audTip'), act: 'inspvol', run: () => inspOpen(kind, 'vol') });
    function trOpen(id) { trSel = id; if (!(store.sel && store.sel.kind === 'story' && store.sel.id === id && selIds().length <= 1)) store.select('story', id); const I = window.ReelInspector; if (I && I.openTile) I.openTile('story', 'trans'); if (store.panel && store.panelOpen && !store.panelOpen('insp')) store.panel('insp', true); req(); }
    function trDelete(id) { const c = story().find(k => k.id === id); if (!c || !c.trans_in) return false; if (locked('v')) { lockMsg('v'); return true; } store.edit(TL_TX.undoTrDel, st => { const x = st.find(k => k.id === id); if (x) delete x.trans_in; }); trSel = null; toast(txf('trDelDone', { mod: MOD })); req(); return true; }
    function hit(px, py) {
      const G = geo(); const { navY } = G;
      if (py >= navY - 2) return { zone: 'nav' };
      if (px < HEAD_W) { const r = py >= RULER_H ? rowAt(G, py) : null; return { zone: 'head', row: r }; }
      if (py < RULER_H) { const E = rngEnds(); if (E) for (const sd of ['in', 'out']) { const v = sd === 'in' ? E.a : E.b; if (v != null && Math.abs(px - X(v)) <= 6) return { zone: 'rng', side: sd }; } return { zone: 'ruler' }; }
      const r = rowAt(G, py); if (!r) { const D = kfDots().find(d => Math.abs(px - d.x) <= 6 && Math.abs(py - d.y) <= 7); return D ? { zone: 'kf', dot: D, row: null } : { zone: 'empty' }; }   /* kfdel2：軌道往下捲、字卡道半截在上緣時 ◆ 還畫得到＝也要點得到（原本落到框選＝取消選取） */
      const t = tOf(px);
      { const tb = trBlockAt(r, px, py); if (tb) return tb; }   /* trsel122：轉場塊優先於關鍵影格點等所有「選取後才出現」的把手——不管選了什麼都點得到、拖得動 */
      { const D = kfDots().find(d => Math.abs(px - d.x) <= 6 && Math.abs(py - d.y) <= 7); if (D) return { zone: 'kf', dot: D, row: r }; }
      if (r.kind === 'mus') {
        const a = r.id && mus().find(m => m.id === r.id); if (!a) return { zone: 'empty', row: r };
        const st = a.start_s || 0; if (px < X(st) || px > X(st + musLen(a))) return { zone: 'empty', row: r };
        const mr = muteRect(a, r.y + 2, r.h - 4), inBtn = px >= mr.x && px <= mr.x + mr.w && py >= mr.y && py <= mr.y + mr.h; { const vh = musVolHit(a, r, px, py); if (vh && (!inBtn || vh.part !== 'line')) return vh; }   /* 淡入淡出把手優先於靜音鈕（淡入短時把手就在鈕上） */
        return { zone: 'music', id: a.id, row: r, btn: px >= mr.x && px <= mr.x + mr.w && py >= mr.y && py <= mr.y + mr.h };
      }
      if (r.kind === 'card') { const CL = cardLanes();
        for (const c0 of cards().slice().reverse()) { const c = cardLive(c0), q = cardRect(r, c, CL); if (px < q.x0 - 1 || px > q.x1 + 1 || py < q.y - 1 || py > q.y + q.h + 1) continue;
          const edge = q.x1 - q.x0 >= 14 ? (px - q.x0 <= EDGE ? 'in' : q.x1 - px <= EDGE ? 'out' : null) : null; return { zone: 'card', id: c.id, edge, row: r }; }
        return { zone: 'empty', row: r };
      }
      if (r.kind === 'ov') {
        for (const x0 of ovItems().slice().reverse()) { const x = ovLive(x0); if (x.track !== r.tid) continue; const a = X(x.start_s), b = X(x.start_s + x.dur); if (px < a - 1 || px > b + 1 || py < r.y || py > r.y + r.h) continue;
          const edge = b - a >= 14 ? (px - a <= EDGE ? 'in' : b - px <= EDGE ? 'out' : null) : null; return { zone: 'ov', id: x.id, edge, row: r }; }
        return { zone: 'empty', row: r };
      }
      if (r.kind === 'vo') {
        for (const v0 of vos().slice().reverse()) { if (vtr(v0) !== (r.vt || 0)) continue; const v = voLive(v0); const a = X(v.start_s || 0), b = X((v.start_s || 0) + voLen(v)); if (px < a - 1 || px > b + 1) continue;
          const edge = b - a >= 14 ? (px - a <= EDGE ? 'in' : b - px <= EDGE ? 'out' : null) : null; return { zone: 'vo', id: v.id, edge, row: r }; }
        return { zone: 'empty', row: r };
      }
      if (r.kind === 'beat') return { zone: 'empty', row: r };
      { const tb = trBlockAt(r, px, py); if (tb) return tb; }   /* fx86：轉場塊在影像列最上層 */
      { const vh = volHit(r, px, py); if (vh) return vh; }
      const L = layout(story());
      for (let i = 0; i < L.length; i++) { const o = L[i]; const a = X(o.t), b = X(o.t + o.d);
        if (r.kind === 'v') {                                          // 邊緣：游標在接點左邊＝前一段的出點，右邊＝後一段的入點
          if (Math.abs(px - b) <= EDGE && px <= b && b - a >= 10) return { zone: 'clip', id: o.c.id, edge: 'out', row: r, i };
          if (Math.abs(px - a) <= EDGE && px >= a && b - a >= 10) return { zone: 'clip', id: o.c.id, edge: 'in', row: r, i };
        }
        if (t >= o.t && t < o.t + o.d) { if ((r.kind === 'main' || r.kind === 'spk') && srcOf(o.c) !== 'main') return { zone: 'empty', row: r };
          if (r.kind === 'v' && camN()) { const ln = laneAt(r, py), av = ln !== camIdx(o.c) ? camAvail(o.c) : null; if (av && av[ln] && av[ln].ok) { const q = laneOf(r, ln), xa = a + GAP / 2; return { zone: 'clip', id: o.c.id, edge: null, t0: o.t, row: r, i, ghost: ln, sw: b - a - GAP >= 26 && px >= xa + 1 && px <= xa + 23 && Math.abs(py - (q.y + q.h / 2)) <= 11 }; } }   /* vmulti：點在備用塊上＝同一段（ghost＝哪一台；sw＝在換機位圖示上） */
          return { zone: 'clip', id: o.c.id, edge: null, t0: o.t, row: r, i }; }
      }
      return { zone: 'empty', row: r };
    }
    const isRipple = ev => (MAC ? ev.metaKey : ev.ctrlKey) ? !plainRipple : plainRipple;
    /* 拖邊緣（2026-11-05 作者）：播放頭黏在拖動的邊緣、監視器顯示素材那一格 */
    function trimPeek(c, side, in_s, out_s) {
      const o = layout(story()).find(o => o.c.id === c.id); if (!o) return; const sp = c.speed || 1, f = fps();
      const t = side === 'in' ? o.t : o.t + Math.max(0, (out_s - in_s) / sp - 1 / f), src = side === 'in' ? in_s : Math.max(in_s, out_s - sp / f);
      if (store.view) store.view.t = Math.round(t * f) / f; if (store.run) store.run('trim.peek', c.id, src); req();
    }
    function seek(t) { t = Math.max(0, Math.min(total(), t)); t = Math.round(t * fps()) / fps(); if (store.setTime) store.setTime(t); else { if (store.view) store.view.t = t; store.emit('time', t); } req(); }
    function insIndexAt(t, excludeIds) { const ex = new Set([].concat(excludeIds || [])); const L = layout(story().filter(c => !ex.has(c.id))); let i = 0; for (const o of L) { if (o.t + o.d / 2 < t) i++; } return i; }
    const evXY = ev => { const r = cv.getBoundingClientRect(); return [ev.clientX - r.left, ev.clientY - r.top]; };   // 不用 offsetX（合成事件會算錯）

    cv.addEventListener('mousedown', ev => {
      closeMenu(); if (gapSel && ev.button === 0) { gapSel = null; req(); } const cues0 = selCues; if (selCues.length && ev.button === 0) setCues([]);   /* fix87：右鍵不清（右鍵選單要知道是不是點在已選的一組裡） */ if (trSel && ev.button === 0) { trSel = null; req(); }
      const [mx, my] = evXY(ev); altNow = !!ev.altKey;
      { const p = window.TLSHARED.panStart(ev, view); if (p) { drag = Object.assign({ kind: 'pan' }, p); cv.className = 'pan'; return; } }   /* 中鍵或 Alt 拖＝平移（tlshared.js，跟訪談共用） */
      if (ev.button !== 0) return; cv.focus();
      if (slip) { if (inSlip(mx, my)) { drag = { kind: 'slip', x: ev.clientX, in0: slip.cur.in_s }; cv.className = 'grab'; req(); return; } slipEnd(); }
      const h = hit(mx, my); if (kfPick && h.zone !== 'kf') { kfPick = null; req(); }   /* kfdel：點到 ◆ 以外＝◆ 的選取清掉 */
      if (h.zone === 'nav') { const { W } = geo(); const ng = navGeo(W); if (mx < ng.nx) return; const { sp, vis, thx, thw } = navThumb(W, ng); if (mx < thx || mx > thx + thw) { view.x0 = (mx - ng.nx) / ng.nw * sp - vis / 2; clampView(); } drag = { kind: 'nav', x: ev.clientX, x0: view.x0, k: sp / ng.nw }; req(); return; }
      if (h.zone === 'clip' && h.sw && tool !== 'blade') { camSwitch(h.ghost, [h.id]); return; }   /* vmulti：點備用塊上的圖示＝這一段換到那台 */
      if (h.zone === 'trblk' && tool !== 'blade') {   /* fx86：轉場塊——邊緣＝拖長度、中間＝選取（開右欄轉場設定） */
        const c = story().find(k => k.id === h.id); if (!c) return; trOpen(h.id);
        if (h.edge) { if (locked('v')) { lockMsg('v'); return; } drag = { kind: 'trdur', id: h.id, i: h.i, side: h.edge, x: ev.clientX, ty: c.trans_in.type, d0: +c.trans_in.dur || 0.3, max: trMax(null, h.i), cur: null }; cv.className = 'trim'; }
        req(); return; }
      if (h.zone === 'head') { selTrk = h.row && h.row.trk ? h.row.trk : null; return; }   /* #9-A（W11b）：點軌頭＝選音軌（S／M 鍵作用在這軌） */
      if (h.zone === 'music') {
        if (h.btn) { editMusic(LC.t('reel.timeline.s.mount.05'), mu => { const a = mu.find(x => x.id === h.id); if (a) a.mute = !a.mute; }); req(); return; }
        if (!(store.sel && store.sel.kind === 'music' && store.sel.id === h.id)) store.select('music', h.id);
        if (locked('music')) { lockMsg('music'); return; }
        const a = mus().find(x => x.id === h.id); drag = { kind: 'music', id: h.id, x: ev.clientX, orig: a ? a.start_s || 0 : 0, cur: null, snapT: null }; cv.className = 'pan'; req(); return;
      }
      if (h.zone === 'mvol') {   /* W10：音樂的音量線／淡入淡出把手（同片段的手勢；放開一個復原點） */
        if (locked('music')) { lockMsg('music'); return; } const a = mus().find(x => x.id === h.id); if (!a) return; if (!(store.sel && store.sel.kind === 'music' && store.sel.id === a.id)) store.select('music', a.id);
        drag = h.part === 'line' ? { kind: 'mgain', id: a.id, B: h.B, y: ev.clientY, g0: +a.gain_db || 0, orig: { gain_db: +a.gain_db || 0 }, cur: null } : { kind: 'mfade', id: a.id, side: h.part, x0: h.x0, w: h.w, d: h.o.d, orig: { fade_in: h.c.fade_in, fade_out: h.c.fade_out }, cur: null };
        cv.className = h.part === 'line' ? 'vres' : 'trim'; req(); return; }
      if (h.zone === 'kf') { const D = h.dot; kfPick = { id: D.id, t: D.t }; drag = { kind: 'kf', id: D.id, ckind: D.kind, x: ev.clientX, orig: D.t, base: D.base, len: D.len, cur: null }; cv.className = 'pan'; req(); return; }
      if (h.zone === 'card') {   /* 字卡：選到＋拖（同旁白的手勢） */
        if (!h.edge && (ev.shiftKey || (MAC ? ev.metaKey : ev.ctrlKey))) { gToggle('card', h.id, ev.shiftKey); return; }   /* fx86：⌘／Ctrl＝加減選、Shift＝範圍 */
        const grp = !h.edge && gIds('card').length > 1 && gSel('card', h.id) ? gIds('card') : null;
        if (!grp && !(store.sel && store.sel.kind === 'card' && store.sel.id === h.id)) store.select('card', h.id);
        const c = cards().find(x => x.id === h.id); if (!c) return;
        drag = { kind: 'card', id: h.id, edge: h.edge, x: ev.clientX, orig: { start_s: +c.start_s || 0, dur: +c.dur || 3 }, cur: null, snapT: null, group: grp, gk: 'card', gMin: grp ? Math.min(...cards().filter(k => grp.includes(k.id)).map(k => +k.start_s || 0)) : 0 }; cv.className = h.edge ? 'trim' : 'pan'; req(); return;
      }
      if (h.zone === 'ov') {   /* A5 疊加片段：選到＋拖（移動／上下換軌／修剪） */
        if (!(store.sel && store.sel.kind === 'ov' && store.sel.id === h.id)) store.select('ov', h.id);
        const x = ovItems().find(q => q.id === h.id); if (!x) return; if (ovT(x.track).locked) { ovLockMsg(); req(); return; }
        const m = media(x.media); drag = { kind: 'ov', id: h.id, edge: h.edge, x: ev.clientX, y: ev.clientY, orig: { start_s: +x.start_s || 0, dur: +x.dur || 1, in_s: +x.in_s || 0, track: x.track }, sp: +x.speed || 1, mdur: m && m.kind !== 'image' && !m.anim && +m.dur > 0 ? +m.dur : Infinity, cur: null, snapT: null };
        cv.className = h.edge ? 'trim' : 'pan'; req(); return;
      }
      if (h.zone === 'vo') {
        if (!h.edge && (ev.shiftKey || (MAC ? ev.metaKey : ev.ctrlKey))) { gToggle('voice', h.id, ev.shiftKey); return; }   /* fx86：⌘／Ctrl＝加減選、Shift＝範圍 */
        const grp = !h.edge && gIds('voice').length > 1 && gSel('voice', h.id) ? gIds('voice') : null;
        if (!grp && !(store.sel && store.sel.kind === 'voice' && store.sel.id === h.id)) store.select('voice', h.id);
        if (locked('vo')) { lockMsg('vo'); return; }
        const v = vos().find(x => x.id === h.id); if (!v) return;
        drag = { kind: 'vo', id: h.id, edge: h.edge, x: ev.clientX, orig: { start_s: v.start_s || 0, in_s: v.in_s || 0, out_s: v.out_s != null ? v.out_s : v.dur }, dur: v.dur || Infinity, cur: null, snapT: null, group: grp, gk: 'voice', gMin: grp ? Math.min(...vos().filter(k => grp.includes(k.id)).map(k => +k.start_s || 0)) : 0 }; cv.className = h.edge ? 'trim' : 'pan'; req(); return;
      }
      if (h.zone === 'rng') { const R = store.range() || { in_s: null, out_s: null }; drag = { kind: 'rng', side: h.side, cur: { in_s: R.in_s, out_s: R.out_s }, moved: false }; cv.className = 'trim'; return; }
      if (h.zone === 'ruler') { drag = { kind: 'scrub' }; cv.className = 'scrub'; scrubAud(true); seek(magScrub(tOf(mx), ev)); return; }
      if (h.zone === 'empty') {
        if (MAC ? ev.metaKey : ev.ctrlKey) { drag = { kind: 'scrub' }; cv.className = 'scrub'; scrubAud(true); seek(magScrub(tOf(mx), ev)); return; }   /* ⌘拖空白處＝拖播放頭（訪談的舊習慣） */
        const base = new Set(selIds()); const sk = magPick(tOf(mx), ev); drag = { kind: 'marq', t0: tOf(mx), seekT: sk ? sk.t : null, t1: tOf(mx), y0: my, y1: my, px: mx, py: my, add: ev.shiftKey, base, active: false, rk: h.row && (h.row.kind === 'card' || h.row.kind === 'vo') ? h.row.kind : null, vrow: !!(h.row && h.row.kind === 'v') }; return;
      }
      if (h.zone === 'clip' && h.row && h.row.kind === 'cap' && tool !== 'blade') {   /* fix87 字幕逐句多選（跟字卡一致） */
        const o = layout(story())[h.i], hc = o && capHit(o, tOf(mx)), q = hc && hc.q, mod = ev.shiftKey || (MAC ? ev.metaKey : ev.ctrlKey);
        if (o && mod && q && q.k >= 0) {   /* ⌘／Ctrl＝加減選、Shift＝從上次點的那句到這句 */
          const me = { id: o.c.id, k: q.k }, has = cues0.some(z => z.id === me.id && z.k === me.k); let next = null;
          if (ev.shiftKey && cueAnchor) { const A = allCues(), i0 = A.findIndex(z => z.id === cueAnchor.id && z.k === cueAnchor.k), i1 = A.findIndex(z => z.id === me.id && z.k === me.k);
            if (i0 >= 0 && i1 >= 0) { next = cues0.slice(); for (const z of A.slice(Math.min(i0, i1), Math.max(i0, i1) + 1)) if (!next.some(y => y.id === z.id && y.k === z.k)) next.push({ id: z.id, k: z.k }); } }
          if (!next) next = has ? cues0.filter(z => !(z.id === me.id && z.k === me.k)) : cues0.concat([me]);
          if (!(store.sel && store.sel.kind === 'story' && store.sel.id === o.c.id)) store.select('story', o.c.id);
          setCues(next, ev.shiftKey && cueAnchor ? cueAnchor : me); if (next.length > 1) toast(txf('grpSel', { n: next.length, what: TL_TX.whatCap })); return; }
        if (o && !mod && q && q.k >= 0 && !q.card && hc.part === 'm' && cues0.length > 1 && cues0.some(z => z.id === o.c.id && z.k === q.k) && !cues0.some(z => (capRaw(z) || {}).card) && !locked('v')) {   /* 點在已選的一組裡＝一起拖 */
          setCues(cues0); let dmin = -Infinity, dmax = Infinity; const orig = {};
          for (const z of cues0) { const c = story().find(x => x.id === z.id), A = c && c.captions_auto, it = A && A[z.k]; if (!it) continue; const sp = c.speed || 1, sel = j => cues0.some(y => y.id === z.id && y.k === j);
            if (!orig[z.id]) orig[z.id] = A.map(w => ({ t0: +w.t0 || 0, t1: +w.t1 || 0 }));
            const lo = z.k > 0 && sel(z.k - 1) ? -Infinity : Math.max(c.in_s, z.k > 0 ? +A[z.k - 1].t1 || 0 : c.in_s), hi = z.k < A.length - 1 && sel(z.k + 1) ? Infinity : Math.min(c.out_s, z.k < A.length - 1 ? +A[z.k + 1].t0 || 0 : c.out_s);
            if (lo > -Infinity) dmin = Math.max(dmin, Math.min(0, (lo - (+it.t0 || 0)) / sp)); if (hi < Infinity) dmax = Math.min(dmax, Math.max(0, (hi - (+it.t1 || 0)) / sp)); }
          drag = { kind: 'capg', x: ev.clientX, sel: cues0.slice(), me: { id: o.c.id, k: q.k }, orig, dmin, dmax, cur: null, seekT: q.t0 }; cv.className = 'pan'; req(); return; }
        if (o && !mod && (!q || q.k < 0) && (o.c.captions_auto || []).length) {   /* 字幕列的空白處（這段有逐句字幕）＝框選字幕；沒拖＝照舊選這段、跳到段頭 */
          drag = { kind: 'marq', rk: 'cap', t0: tOf(mx), t1: tOf(mx), y0: my, y1: my, px: mx, py: my, add: false, base: new Set(), active: false, seekT: null, capClick: { id: o.c.id, t: q ? q.t0 : o.t } }; return; }
      }
      if (h.zone === 'clip' && h.row && h.row.kind === 'cap' && tool !== 'blade' && !ev.shiftKey && !(MAC ? ev.metaKey : ev.ctrlKey)) {   /* 點字幕列：跳到那一句開頭（沒有逐句字幕＝這段開頭），並選取這段（#23-1） */
        const L = layout(story()), o = L[h.i]; if (!o) return; const hc = capHit(o, tOf(mx)), q = hc && hc.q, fresh = !(store.sel && store.sel.kind === 'story' && store.sel.id === o.c.id);
        if (q && q.card && store.card && store.card(q.card)) { store.select('card', q.card); seek(q.t0); req(); return; }   /* reelcard：已轉成字卡的句子＝點一下選到那張字卡（右欄改字、字卡庫換樣式）；時間改字卡 */
        store.select('story', o.c.id);
        if (q && q.k >= 0 && !locked('v')) { setCues([{ id: o.c.id, k: q.k }], { id: o.c.id, k: q.k }); drag = { kind: 'cap', id: o.c.id, k: q.k, part: hc.part, x: ev.clientX, sp: o.c.speed || 1, orig: o.c.captions_auto.map(z => ({ t0: +z.t0 || 0, t1: +z.t1 || 0 })), cur: null, lo: o.c.in_s, hi: o.c.out_s, seekT: q.t0, fresh, ot: o.t, in0: o.c.in_s, snapT: null, snapK: '', snapN: '',
            cands: magCands({ ph: curPh() }).concat(...L.map(p => capCues(p.c, p).filter(z => !(p.c.id === o.c.id && z.k === q.k)).reduce((a, z) => a.concat([{ t: z.t0, k: LC.t('reel.timeline.s.rowsNat.03') }, { t: z.t1, k: LC.t('reel.timeline.s.rowsNat.03') }]), []))) };   /* 磁鐵：接點／播放頭／旁白／音樂／其他字幕的頭尾 */ cv.className = hc.part === 'm' ? '' : 'trim'; req(); return; }
        seek(q ? q.t0 : o.t); req(); return; }
      if (h.zone === 'vol' && tool !== 'blade') {   /* W5 #30：拖音量線＝音量（Alt 不吸 0 dB）、拖圓點＝淡入／淡出長度；放開一個復原點 */
        if (locked('v')) { lockMsg('v'); return; } const c = story().find(k => k.id === h.id); if (!c) return; if (!isSel(c.id)) store.select('story', c.id);   /* fx3：沒選到的片段也能直接拖方塊（順便選起來） */
        drag = h.part === 'line' ? { kind: 'gain', id: c.id, B: h.B, y: ev.clientY, g0: +c.gain_db || 0, orig: { gain_db: +c.gain_db || 0 }, cur: null } : { kind: 'fade', id: c.id, side: h.part, x0: h.x0, w: h.w, d: h.o.d, orig: { fade_in: +c.fade_in || 0, fade_out: +c.fade_out || 0 }, cur: null };
        cv.className = h.part === 'line' ? 'vres' : 'trim'; req(); return; }
      if (h.zone === 'clip' && tool === 'blade') { if (locked('v')) { lockMsg('v'); return; } split(tOf(mx), true); req(); return; }
      if (h.zone === 'clip') {
        const c = story().find(k => k.id === h.id); if (!c) return;
        selRow = { id: c.id, k: h.row && (h.row.kind === 'orig' || h.row.kind === 'main') ? h.row.kind : 'v' };   /* tr98：記下點的是哪一軌（選取放大只放大這一軌） */
        if (!h.edge && (ev.shiftKey || (MAC ? ev.metaKey : ev.ctrlKey))) { toggleSel(c.id); req(); return; }   /* Shift／⌘＋點＝加選／取消（不動播放頭） */
        const keepMulti = selIds().length > 1 && selIds().includes(c.id);
        if (!keepMulti) { if (!(store.sel && store.sel.kind === 'story' && store.sel.id === c.id && selIds().length === 1)) store.select('story', c.id); }
        else if (store.selectMany) store.selectMany(selIds(), c.id);
        if (h.edge) {
          if (locked('v')) { lockMsg('v'); return; }
          const L = layout(story()); const i = h.i; const nb = h.edge === 'out' ? L[i + 1] : L[i - 1], gapEdge = h.edge === 'out' ? !!(nb && nb.g > 0) : L[i].g > 0;   /* reelgap：邊緣旁邊是空白＝沒有接點可 roll */
          if (nb && !gapEdge && !isRipple(ev)) {                                   // 調整接點（roll）：前段出點＋後段入點一起動
            const A = h.edge === 'out' ? c : nb.c, B = h.edge === 'out' ? nb.c : c;
            drag = { kind: 'roll', a: A.id, b: B.id, id: c.id, side: h.edge, ph0: store.view ? store.view.t : null, ev, x: ev.clientX, orig: { a: { in_s: A.in_s, out_s: A.out_s }, b: { in_s: B.in_s, out_s: B.out_s } }, cur: null, df: 0 }; cv.className = 'trim';
            setTimeout(() => { if (drag && drag.kind === 'roll' && !drag.cur) trimPeek(A, 'out', A.in_s, A.out_s); }, 250); req(); return;
          }
          drag = { kind: 'trim', id: c.id, side: h.edge, ev, x: ev.clientX, orig: { in_s: c.in_s, out_s: c.out_s }, cur: null, ph0: store.view ? store.view.t : null, gk: gapEdge && !isRipple(ev) };   /* gk：旁邊是空白且不是剪除模式＝拖邊緣吃／吐空白，其他片段不動（同 Premiere 選取工具） */ cv.className = 'trim'; setTimeout(() => { if (drag && drag.kind === 'trim' && drag.id === c.id && !drag.cur) trimPeek(c, h.edge, c.in_s, c.out_s); }, 250); req(); return;
        }
        const group = keepMulti ? selIds() : [c.id];
        const L = layout(story()); const g0 = L.find(o => o.c.id === group[0]); const grab = mx - X(g0 ? g0.t : h.t0);
        const gL = L.filter(o => group.includes(o.c.id)), span = gL.length ? gL[gL.length - 1].t + gL[gL.length - 1].d - gL[0].t : 0;
        drag = { kind: 'move', id: c.id, group, keepMulti, x: ev.clientX, px: mx, grab, moving: false, T: null, mode: 'over', span }; req();
      }
    });
    window.addEventListener('mousemove', onMove);
    cv.addEventListener('mouseleave', () => hoverTip(null));
    function onMove(ev) {
      if (drag && (drag.kind === 'trim' || drag.kind === 'roll')) drag.ev = ev;   /* Tab 翻轉時用最後一次的滑鼠事件重算 */
      const [px, py] = evXY(ev); const r = cv.getBoundingClientRect(); if (altNow !== !!ev.altKey) { altNow = !!ev.altKey; if (tool === 'blade') req(); }
      if (!drag && tool === 'blade') { const G = geo(); const nb = ev.target === cv && py >= RULER_H && py < G.navY - 2 && px >= HEAD_W ? px : null; if (nb !== bladeX) { bladeX = nb; req(); } if (ev.target === cv) cv.className = 'blade' + (py < RULER_H ? ' scrub' : ''); if (hover) { hover = null; req(); } return; }
      if (!drag) {
        if (ev.target !== cv) { hoverTip(null); if (hover) { hover = null; req(); } return; }
        if (slip && inSlip(px, py)) { hoverTip(null); if (hover) { hover = null; req(); } cv.className = 'pan'; const tp = LC.t('reel.timeline.s.onMove.01'); if (cv.title !== tp) cv.title = tp; return; }
        const h = hit(px, py); let nh = null, edgeSeam = false;
        { const gk = h.zone === 'clip' && h.ghost != null ? h.id + '|' + h.ghost + '|' + (h.sw ? 1 : 0) : null; if (gk !== ghovK) { ghovK = gk; ghov = gk ? { id: h.id, lane: h.ghost, sw: !!h.sw } : null; req(); } }
        { const fh = (h.zone === 'clip' && h.row && ['v', 'orig', 'main'].includes(h.row.kind)) || h.zone === 'vol' ? { k: 'story', id: h.id } : h.zone === 'music' || h.zone === 'mvol' ? { k: 'music', id: h.id } : null;   /* fx3 #25：滑鼠停著的片段畫出淡入淡出方塊 */
          if (JSON.stringify(fh) !== JSON.stringify(fhov)) { fhov = fh; req(); }
          const fq = (h.zone === 'vol' || h.zone === 'mvol') && (h.part === 'in' || h.part === 'out') ? h.id + '|' + h.part : null; if (fq !== fsqHov) { fsqHov = fq; req(); } }   /* 停在淡入淡出把手上＝滑過狀態 */
        if (h.zone === 'clip' && h.row && h.row.kind === 'cap') { hoverTip(null); const o = layout(story())[h.i], hc = o && capHit(o, tOf(px)); if (hover) { hover = null; req(); } cv.className = hc && hc.part !== 'm' && !locked('v') ? 'trim' : ''; const tp = hc ? hc.q.text + (hc.q.k >= 0 ? LC.t('reel.timeline.s.onMove.02') : LC.t('reel.timeline.s.onMove.03')) : ''; if (cv.title !== tp) cv.title = tp; return; }
        if (h.zone === 'clip' && h.edge) { const L = layout(story()); const nb = h.edge === 'out' ? L[h.i + 1] : L[h.i - 1]; edgeSeam = !!nb; nh = { id: h.id, edge: h.edge, roll: !!nb && !isRipple(ev) }; }
        if (JSON.stringify(nh) !== JSON.stringify(hover)) { hover = nh; req(); }
        const lk = (h.zone === 'clip' && h.edge && locked('v')) || (h.zone === 'vo' && locked('vo'));
        if (nh && !lk) hoverTip(window.TLSHARED.trimHint({ seam: edgeSeam, ripple: plainRipple, mod: MAC ? '⌘' : 'Ctrl' }), px, py); else hoverTip(null);
        { const th = h.zone === 'trblk' ? h.id : null; if (th !== trHov) { trHov = th; req(); } }
        if (h.zone === 'trblk') { hoverTip(null); cv.className = h.edge ? (locked('v') ? 'locked' : 'trim') : ''; const tp = txf(h.edge ? 'trBlkEdge' : 'trBlk', { name: trName(h.sp.ty), dur: (+h.sp.d).toFixed(2) }); if (cv.title !== tp) cv.title = tp; return; }
        cv.className = lk ? 'locked' : h.zone === 'vol' || h.zone === 'mvol' ? (h.part === 'line' ? 'vres' : 'trim') : nh || ((h.zone === 'vo' || h.zone === 'card' || h.zone === 'ov') && h.edge) ? 'trim' : h.zone === 'rng' ? 'trim' : h.zone === 'ruler' ? 'scrub' : (h.zone === 'music' && !h.btn) || h.zone === 'vo' || h.zone === 'card' || h.zone === 'ov' || h.zone === 'kf' ? 'pan' : '';
        const tp = h.zone === 'vol' || h.zone === 'mvol' ? (h.part === 'line' ? txf('volLine', { who: TL_TX[h.zone === 'mvol' ? 'whoMus' : 'whoClip'] }) : TL_TX[h.part === 'in' ? 'fadeIn' : 'fadeOut']) : h.zone === 'clip' && h.sw ? LC.t('reel.cam.swTip', { name: camLb(h.ghost) }) : h.zone === 'clip' && !h.edge ? clipTip(h.id) : h.zone === 'vo' ? voTip(h.id) : h.zone === 'kf' ? kfTip(h.dot) : h.zone === 'card' ? cardTip(h.id) : h.zone === 'ov' ? ovTip(h.id) : h.zone === 'head' && h.row ? headTip(h.row) : ''; if (cv.title !== tp) cv.title = tp;
        return;
      }
      if (drag.kind === 'pan' || drag.kind === 'nav') fol.touch = performance.now();
      if (drag.kind === 'pan') { window.TLSHARED.panMove(drag, ev, view); clampView(); req(); return; }
      if (drag.kind === 'nav') { view.x0 = drag.x0 + (ev.clientX - drag.x) * drag.k; clampView(); req(); return; }
      if (drag.kind === 'rng') { const t = r4(Math.max(0, Math.min(total(), magScrub(tOf(px), ev)))), c = drag.cur, fr = 1 / fps(); drag.moved = true;
        if (drag.side === 'in') c.in_s = c.out_s != null ? Math.min(t, c.out_s - fr) : t; else c.out_s = c.in_s != null ? Math.max(t, c.in_s + fr) : t;
        tip.textContent = LC.t(drag.side === 'in' ? 'reel.timeline.c.rng.setIn' : 'reel.timeline.c.rng.setOut', { tc: fmtTC(drag.side === 'in' ? c.in_s : c.out_s) + '' }); tip.style.display = 'block'; tip.style.left = (cv.offsetLeft + Math.max(0, Math.min(px + 14, cv.clientWidth - 160))) + 'px'; tip.style.top = (RULER_H + 4) + 'px'; autoEdge(px); req(); return; }
      if (drag.kind === 'scrub') { seek(magScrub(tOf(px), ev)); autoEdge(px); return; }
      if (drag.kind === 'marq') { const m = drag; if (!m.active && Math.hypot(px - m.px, py - m.py) > 4) m.active = true;
        if (m.active) { autoEdge(px); const G = geo(); m.t1 = tOf(Math.max(HEAD_W, Math.min(r.width, px))); m.y1 = Math.max(G.top, Math.min(G.bot, py)); marqApply(m); req(); } return; }
      if (drag.kind === 'slip') { if (!slip) { drag = null; return; } const df = Math.round((ev.clientX - drag.x) / view.z * fps()); slipSet(drag.in0 - df / fps() * slip.sp, px, py); return; }   /* 素材條跟著滑鼠：往右拖＝入點往前 */
      if (drag.kind === 'gain' || drag.kind === 'mgain') { const B = drag.B; let db = drag.g0 - (ev.clientY - drag.y) * (VDB[1] - VDB[0]) / Math.max(B.h - 6, 120);   /* 音量帶很矮（V1 下半）：每 px 最多 0.3 dB，免得一拖就跳到頭 */
        db = Math.round(Math.max(VDB[0], Math.min(VDB[1], db)) * 2) / 2; if (!ev.altKey && Math.abs(db) <= 0.75) db = 0; if (!drag.cur || drag.cur.gain_db !== db) { drag.cur = { gain_db: db }; if (store.run && drag.kind === 'gain') store.run('gain.live', drag.id, db); }
        tip.style.display = 'block'; tip.style.left = (cv.offsetLeft + Math.min(px + 14, r.width - 200)) + 'px'; tip.style.top = Math.max(0, py - 30) + 'px'; tip.textContent = LC.t('reel.timeline.c.onMove.01', { v: (db > 0 ? '+' : '') + '', db: db + '' }); req(); return; }
      if (drag.kind === 'trdur') {   /* fx86：對稱改長度——接點置中的轉場＝邊緣移 1 等於長度變 2；溶接＝重疊那塊、邊緣移多少長度變多少。吸附到格 */
        const k = drag.ty === 'dissolve' ? 1 : 2, f = fps(); let v = drag.d0 + k * (ev.clientX - drag.x) / view.z * (drag.side === 'out' ? 1 : -1);
        v = Math.max(0.1, Math.min(drag.max, v)); v = drag.ty === 'dissolve' ? Math.round(v * f) / f : Math.round(v * f / 2) * 2 / f; v = Math.max(0.1, Math.min(drag.max, Math.round(v * 1000) / 1000));
        drag.cur = { type: drag.ty, dur: v }; tip.style.display = 'block'; tip.style.left = (cv.offsetLeft + Math.min(px + 14, r.width - 200)) + 'px'; tip.style.top = Math.max(0, py - 30) + 'px'; tip.textContent = txf('trDurTip', { dur: v.toFixed(2), max: drag.max.toFixed(2) }); req(); return; }
      if (drag.kind === 'fade' || drag.kind === 'mfade') { const z = view.z, other = drag.side === 'in' ? drag.orig.fade_out : drag.orig.fade_in; let v = drag.side === 'in' ? (px - drag.x0) / z : (drag.x0 + drag.w - px) / z;
        v = Math.round(Math.max(0, Math.min(drag.kind === 'mfade' ? 10 : 5, drag.d - other, v)) * 10) / 10; if (v * z < HND - 2) v = 0; drag.cur = drag.side === 'in' ? { fade_in: v } : { fade_out: v };
        tip.style.display = 'block'; tip.style.left = (cv.offsetLeft + Math.min(px + 14, r.width - 200)) + 'px'; tip.style.top = Math.max(0, py - 30) + 'px'; tip.textContent = (drag.side === 'in' ? LC.t('reel.timeline.s.onMove.04') : LC.t('reel.timeline.s.onMove.05')) + LC.t('reel.x.tl.010', { v: v.toFixed(1) }); req(); return; }
      if (drag.kind === 'trim') {
        const c = story().find(k => k.id === drag.id); const m = c && media(c.media); if (!c) return;
        const sp = c.speed || 1, f = fps(); const df = Math.round((ev.clientX - drag.x) / view.z * f); const dS = df / f * sp;
        const mdur = m && m.kind !== 'image' && m.dur ? m.dur : Infinity; let { in_s, out_s } = drag.orig;
        if (drag.side === 'out') { out_s = drag.orig.out_s + dS; out_s = Math.min(out_s, mdur === Infinity ? in_s + 60 : mdur); out_s = Math.max(out_s, in_s + MIN_S * sp); }
        else { in_s = drag.orig.in_s - dS; in_s = Math.max(0, in_s); in_s = Math.min(in_s, out_s - MIN_S * sp); }   /* ripple 入點：往右拖＝剪掉開頭（入點往後）、往左拖＝加回（片段開頭固定在原位，後面跟著移） */
        if (drag.side === 'in') in_s = drag.orig.in_s + Math.max(-drag.orig.in_s, Math.min(drag.orig.out_s - drag.orig.in_s - MIN_S * sp, dS));
        drag.snapT = null; drag.snapK = ''; const snapOn = window.TLSHARED.snapOk(ev);
        if (snapOn && drag.ph0 != null) { const o = layout(story()).find(o => o.c.id === c.id);   /* 吸附開始拖之前的播放頭（8px，Alt 暫停） */
          if (o && drag.side === 'out') { const nd = (drag.ph0 - o.t) * sp; if (nd >= MIN_S * sp && in_s + nd <= mdur + 1e-6 && Math.abs(out_s - (in_s + nd)) / sp * view.z <= SNAP_PX) { out_s = in_s + nd; drag.snapT = drag.ph0; } }
          else if (o && drag.side === 'in') { const ti = drag.orig.in_s + (drag.ph0 - o.t) * sp; if (ti >= 0 && ti <= out_s - MIN_S * sp && Math.abs(in_s - ti) / sp * view.z <= SNAP_PX) { in_s = ti; drag.snapT = drag.ph0; } } }
        if (drag.snapT == null && snapOn && gridInfo()) {
          const o = layout(story()).find(o => o.c.id === c.id); const b = o && snapBeat(o.t + (out_s - in_s) / sp, SNAP_PX);
          if (b != null && b - o.t >= MIN_S - 1e-6) { const nd = (b - o.t) * sp;
            if (drag.side === 'out' && in_s + nd <= mdur + 1e-6) { out_s = in_s + nd; drag.snapT = b; }
            else if (drag.side === 'in' && out_s - nd >= -1e-6) { in_s = Math.max(0, out_s - nd); drag.snapT = b; } }
        }
        if (drag.snapT == null && snapOn) { const o = layout(story()).find(o => o.c.id === c.id); const cands = magCands({ story: false, end: false });   /* 磁鐵：旁白／音樂頭尾（後面的片段會跟著移，不算；原播放頭上面已吸） */
          if (o && drag.side === 'out') { const h = window.TLSHARED.snapNear(o.t + (out_s - in_s) / sp, cands, view.z); if (h) { const nd = (h.t - o.t) * sp; if (nd >= MIN_S * sp - 1e-9 && in_s + nd <= mdur + 1e-6) { out_s = in_s + nd; drag.snapT = h.t; drag.snapK = 'mag'; drag.snapN = h.k; } } }
          else if (o && drag.side === 'in') { const h = window.TLSHARED.snapNear(o.t + (in_s - drag.orig.in_s) / sp, cands, view.z); if (h) { const ti = drag.orig.in_s + (h.t - o.t) * sp; if (ti >= 0 && ti <= out_s - MIN_S * sp + 1e-9) { in_s = ti; drag.snapT = h.t; drag.snapK = 'mag'; drag.snapN = h.k; } } } }
        drag.cur = { in_s: r4(in_s), out_s: r4(out_s) }; trimPeek(c, drag.side, in_s, out_s);
        const realF = Math.round(((drag.side === 'out' ? out_s - drag.orig.out_s : in_s - drag.orig.in_s) / sp) * f);
        const cutF = drag.side === 'out' ? -realF : realF;
        tip.style.display = 'block'; tip.style.left = (cv.offsetLeft + Math.min(px + 14, r.width - 260)) + 'px'; tip.style.top = Math.max(0, py - 30) + 'px';
        tip.textContent = LC.t('reel.timeline.c.onMove.08', { v: (cutF > 0 ? LC.t('reel.timeline.c.onMove.02', { cutF: cutF + '' }) : cutF < 0 ? LC.t('reel.timeline.c.onMove.03', { v: (-cutF) + '' }) : (drag.side === 'in' ? LC.t('reel.timeline.s.onMove.06') : LC.t('reel.timeline.s.onMove.07'))) + '', v2: (drag.side === 'in' ? LC.t('reel.timeline.c.onMove.04', { toFixed: in_s.toFixed(2) + '' }) : LC.t('reel.timeline.c.onMove.05', { toFixed: out_s.toFixed(2) + '' })) + '', toFixed: (((out_s - in_s) / sp).toFixed(2)) + '', v3: ((drag.side === 'out' && out_s >= mdur - 1e-6) ? LC.t('reel.timeline.s.onMove.08') : (drag.side === 'in' && in_s <= 1e-6) ? LC.t('reel.timeline.s.onMove.09') : ((out_s - in_s) / sp <= MIN_S + 1e-6) ? LC.t('reel.timeline.c.onMove.06', { MIN_S: MIN_S + '' }) : '') + '', v4: (drag.snapT != null ? (drag.snapK === 'mag' ? LC.t('reel.timeline.c.onMove.07', { snapN: drag.snapN + '' }) : drag.snapT === drag.ph0 ? LC.t('reel.timeline.s.onMove.10') : LC.t('reel.timeline.s.onMove.11')) : '') + '' });
        req(); return;
      }
      if (drag.kind === 'roll') {
        const A = story().find(k => k.id === drag.a), B = story().find(k => k.id === drag.b); if (!A || !B) return; const mA = media(A.media);
        const f = fps(), spA = A.speed || 1, spB = B.speed || 1, oa = drag.orig.a, ob = drag.orig.b;
        const mdurA = mA && mA.kind !== 'image' && mA.dur ? mA.dur : oa.out_s + 60;
        const hi = Math.floor(Math.min((mdurA - oa.out_s) / spA, (ob.out_s - ob.in_s) / spB - MIN_S) * f + 1e-6), lo = -Math.floor(Math.min((oa.out_s - oa.in_s) / spA - MIN_S, ob.in_s / spB) * f + 1e-6);
        let df = Math.round((ev.clientX - drag.x) / view.z * f); drag.snapT = null; drag.snapK = '';
        if (window.TLSHARED.snapOk(ev) && gridInfo()) { const o = layout(story()).find(o => o.c.id === A.id); const seam = o.t + (oa.out_s - oa.in_s) / spA + df / f; const b = snapBeat(seam, SNAP_PX); if (b != null) { const d2 = Math.round((b - (o.t + (oa.out_s - oa.in_s) / spA)) * f); if (d2 >= lo && d2 <= hi) { df = d2; drag.snapT = b; } } }
        if (drag.snapT == null && window.TLSHARED.snapOk(ev)) { const o = layout(story()).find(o => o.c.id === A.id); const base = o ? o.t + (oa.out_s - oa.in_s) / spA : null;   /* 磁鐵：原播放頭、旁白／音樂頭尾 */
          const h = base != null ? window.TLSHARED.snapNear(base + df / f, magCands({ story: false, end: false, ph: drag.ph0 }), view.z) : null;
          if (h) { const d2 = Math.round((h.t - base) * f); if (d2 >= lo && d2 <= hi && Math.abs(base + d2 / f - h.t) <= 0.5 / f) { df = d2; drag.snapT = h.t; drag.snapK = 'mag'; drag.snapN = h.k; } } }
        df = Math.max(lo, Math.min(hi, df)); drag.df = df;
        drag.cur = { a: { in_s: oa.in_s, out_s: r4(oa.out_s + df / f * spA) }, b: { in_s: r4(ob.in_s + df / f * spB), out_s: ob.out_s } };
        trimPeek(Object.assign({}, A), 'out', drag.cur.a.in_s, drag.cur.a.out_s);
        tip.style.display = 'block'; tip.style.left = (cv.offsetLeft + Math.min(px + 14, r.width - 230)) + 'px'; tip.style.top = Math.max(0, py - 30) + 'px';
        tip.textContent = LC.t('reel.x.tl.011', { n: (df >= 0 ? '+' : '') + df, tc: fmtTC((layout(story()).find(o => o.c.id === A.id) || { t: 0 }).t + (drag.cur.a.out_s - oa.in_s) / spA) }) + (df === hi || df === lo ? LC.t('reel.timeline.s.onMove.12') : '') + (drag.snapT != null ? (drag.snapK === 'mag' ? LC.t('reel.timeline.c.onMove.09', { snapN: drag.snapN + '' }) : LC.t('reel.timeline.s.onMove.13')) : '') + LC.t('reel.x.tl.012', { mod: MOD });
        req(); return;
      }
      if (drag.kind === 'music') {
        let ns = Math.max(0, drag.orig + (ev.clientX - drag.x) / view.z); drag.snapT = null; drag.snapK = ''; drag.snapN = '';
        if (window.TLSHARED.snapOk(ev)) { const a = mus().find(x => x.id === drag.id), len = a ? musLen(a) : 0;   /* 磁鐵（原本只吸起點對 0／片段開頭／結尾）：起點或尾巴吸 接點／播放頭／旁白／其他音樂／頭尾 */
          const h = window.TLSHARED.snapSpan(len > 0 ? [ns, ns + len] : [ns], magCands({ skipMus: drag.id, ph: curPh() }), view.z); if (h && ns + h.dt >= -1e-9) { ns = Math.max(0, ns + h.dt); drag.snapT = h.t; drag.snapK = 'mag'; drag.snapN = h.k; } }
        drag.cur = r4(ns); tip.style.display = 'block'; tip.style.left = (cv.offsetLeft + Math.min(px + 14, r.width - 200)) + 'px'; tip.style.top = Math.max(0, py - 30) + 'px';
        tip.textContent = LC.t('reel.timeline.c.onMove.11', { fmtTC: fmtTC(ns) + '', toFixed: ns.toFixed(2) + '', v: (drag.snapT != null ? LC.t('reel.timeline.c.onMove.10', { v: (drag.snapN || '') + '' }) : '') + '' }); autoEdge(px); req(); return;
      }
      if (drag.kind === 'capg') { const dx = ev.clientX - drag.x; if (!drag.cur && Math.abs(dx) < 3) return;   /* fix87：多句字幕一起拖（同一個位移；不越過沒選的鄰句、不超出各自那段） */
        const d = Math.max(drag.dmin, Math.min(drag.dmax, dx / view.z)), cur = {}; drag.d = d;
        for (const id in drag.orig) { const c = story().find(x => x.id === id), sp = (c && c.speed) || 1; cur[id] = drag.orig[id].map((z, j) => drag.sel.some(y => y.id === id && y.k === j) ? { t0: z.t0 + d * sp, t1: z.t1 + d * sp } : z); }
        drag.cur = cur; hoverTip(txf('capgTip', { n: drag.sel.length, d: (d >= 0 ? '+' : '') + d.toFixed(2) }), px, py); req(); return; }
      if (drag.kind === 'cap') { const dx = ev.clientX - drag.x; if (!drag.cur && Math.abs(dx) < 3) return; const dS = dx / view.z * drag.sp, O = drag.orig, k = drag.k, cur = O.map(z => ({ t0: z.t0, t1: z.t1 })), me = cur[k], pv = cur[k - 1], nx = cur[k + 1];
        const snapOn = window.TLSHARED.snapOk(ev), toT = v => drag.ot + (v - drag.in0) / drag.sp, toS = t => drag.in0 + (t - drag.ot) * drag.sp; drag.snapT = null; drag.snapK = ''; drag.snapN = '';
        const sn = v => { const h = snapOn ? window.TLSHARED.snapNear(toT(v), drag.cands, view.z) : null; if (!h) return v; drag.snapT = h.t; drag.snapK = 'mag'; drag.snapN = h.k; return toS(h.t); }, chk = (got, want) => { if (Math.abs(got - want) > 1e-6) { drag.snapT = null; drag.snapK = ''; drag.snapN = ''; } };   /* 吸到的位置被上下限擋掉＝不算吸附 */
        if (drag.part === 'l') { const w = sn(O[k].t0 + dS); me.t0 = Math.min(me.t1 - CAP_MIN, Math.max(drag.lo, pv ? pv.t0 + CAP_MIN : drag.lo, w)); chk(me.t0, w); if (pv && pv.t1 > me.t0) pv.t1 = me.t0; }   /* 真的重疊才推；剛好貼齊（吸到鄰句邊）不動鄰句 */
        else if (drag.part === 'r') { const w = sn(O[k].t1 + dS); me.t1 = Math.max(me.t0 + CAP_MIN, Math.min(drag.hi, nx ? nx.t1 - CAP_MIN : drag.hi, w)); chk(me.t1, w); if (nx && nx.t0 < me.t1) nx.t0 = me.t1; }
        else { let w = dS; const h = snapOn ? window.TLSHARED.snapSpan([toT(O[k].t0 + dS), toT(O[k].t1 + dS)], drag.cands, view.z) : null; if (h) { w = dS + h.dt * drag.sp; drag.snapT = h.t; drag.snapK = 'mag'; drag.snapN = h.k; }
          const d = Math.max(Math.min(0, Math.max(drag.lo, pv ? pv.t1 : drag.lo) - O[k].t0), Math.min(Math.max(0, Math.min(drag.hi, nx ? nx.t0 : drag.hi) - O[k].t1), w)); chk(d, w); me.t0 = O[k].t0 + d; me.t1 = O[k].t1 + d; }
        cur.forEach(z => { z.t0 = r4(z.t0); z.t1 = r4(z.t1); }); drag.cur = cur; const dd = drag.part === 'r' ? me.t1 - O[k].t1 : me.t0 - O[k].t0;
        tip.style.display = 'block'; tip.style.left = (cv.offsetLeft + Math.min(px + 14, r.width - 230)) + 'px'; tip.style.top = Math.max(0, py - 30) + 'px';
        tip.textContent = (drag.part === 'm' ? LC.t('reel.timeline.s.onMove.14') : drag.part === 'l' ? LC.t('reel.timeline.s.onMove.15') : LC.t('reel.timeline.s.onMove.16')) + (dd >= 0 ? '+' : '') + LC.t('reel.x.tl.013', { v: (dd / drag.sp).toFixed(2), len: ((me.t1 - me.t0) / drag.sp).toFixed(2) }) + (drag.snapT != null ? LC.t('reel.timeline.c.onMove.10', { v: (drag.snapN || '') + '' }) : '') + LC.t('reel.x.tl.014'); req(); return; }
      if (drag.kind === 'kf') {
        if (drag.cur == null && Math.abs(ev.clientX - drag.x) < 3) return; let nt = Math.max(0, Math.min(drag.len, drag.orig + (ev.clientX - drag.x) / view.z)); drag.snapT = null;
        const ph = (store.view ? store.view.t || 0 : 0) - drag.base; if (window.TLSHARED.snapOk(ev) && ph >= 0 && ph <= drag.len && Math.abs(nt - ph) * view.z <= SNAP_PX) { nt = ph; drag.snapT = drag.base + ph; }
        drag.cur = r4(nt); tip.style.display = 'block'; tip.style.left = (cv.offsetLeft + Math.min(px + 14, r.width - 230)) + 'px'; tip.style.top = Math.max(0, py - 30) + 'px';
        tip.textContent = LC.t('reel.timeline.c.onMove.12', { fmtTC: fmtTC(drag.base + drag.cur) + '', toFixed: drag.cur.toFixed(2) + '', v: (drag.snapT != null ? LC.t('reel.timeline.s.onMove.17') : '') + '' }); req(); return; }
      if (drag.kind === 'ov') {
        const o = drag.orig, dT = (ev.clientX - drag.x) / view.z; if (!drag.cur && Math.abs(ev.clientX - drag.x) < 3 && Math.abs(ev.clientY - drag.y) < 3) return;   /* 純上下拖（換軌）也要算 */ let a = o.start_s, b = o.start_s + o.dur, ins = o.in_s, trk = o.track; drag.snapT = null; drag.snapK = ''; drag.snapN = '';
        const snapOn = window.TLSHARED.snapOk(ev), cand = snapOn ? magCands({ ph: curPh() }).concat(...ovItems().filter(k => k.id !== drag.id).map(k => [{ t: k.start_s, k: TL_TX.ovWhat }, { t: k.start_s + k.dur, k: TL_TX.ovWhat }])) : [];
        const snap = t => { const h = snapOn ? window.TLSHARED.snapNear(t, cand, view.z) : null; if (h) { drag.snapT = h.t; drag.snapK = 'mag'; drag.snapN = h.k; return h.t; } return t; };
        if (!drag.edge) { const s0 = o.start_s + dT, h = snapOn ? window.TLSHARED.snapSpan([s0, s0 + o.dur], cand, view.z) : null; const d = h && s0 + h.dt >= -1e-9 ? h.dt : 0; if (d) { drag.snapT = h.t; drag.snapK = 'mag'; drag.snapN = h.k; } a = Math.max(0, s0 + d); b = a + o.dur;
          const rr = rowAt(geo(), py); if (rr && rr.kind === 'ov' && !ovT(rr.tid).locked) trk = rr.tid; else if (rr && (rr.kind === 'cap' || rr.kind === 'card')) { const nt = ovNewTrack(); if (nt) trk = nt; }   /* 上下拖＝換軌；拖到字幕／字卡列＝開新的一條 */
          if (trk !== o.track) drag.vmove = true; }
        else if (drag.edge === 'out') b = Math.max(a + 0.1, Math.min(a + (drag.mdur - o.in_s) / drag.sp, snap(b + dT)));
        else { a = Math.max(0, o.start_s - (drag.mdur === Infinity ? Infinity : o.in_s / drag.sp), Math.min(b - 0.1, snap(a + dT))); if (drag.mdur !== Infinity) ins = Math.max(0, o.in_s + (a - o.start_s) * drag.sp); }   /* 拖左緣＝入點跟著動（照片沒有入點） */
        drag.cur = { start_s: r4(a), dur: r4(b - a), in_s: r4(ins), track: trk };
        tip.style.display = 'block'; tip.style.left = (cv.offsetLeft + Math.min(px + 14, r.width - 230)) + 'px'; tip.style.top = Math.max(0, py - 30) + 'px';
        tip.textContent = (drag.edge ? LC.t('reel.timeline.c.onMove.13', { toFixed: drag.cur.dur.toFixed(2) + '' }) : LC.t('reel.timeline.c.onMove.14', { fmtTC: fmtTC(drag.cur.start_s) + '' }) + (trk !== o.track ? LC.t('reel.x.tl.006') + trk.toUpperCase() : '')) + (drag.snapT != null ? LC.t('reel.timeline.c.onMove.10', { v: (drag.snapN || '') + '' }) : ''); autoEdge(px); req(); return;
      }
      if (drag.kind === 'card') {
        const o = drag.orig, dT = (ev.clientX - drag.x) / view.z; if (!drag.cur && Math.abs(ev.clientX - drag.x) < 3) return; let a = o.start_s, b = o.start_s + o.dur; drag.snapT = null; drag.snapK = ''; drag.snapN = '';
        const snapOn = window.TLSHARED.snapOk(ev), cand = snapOn ? magCands({ ph: curPh() }).concat(...cards().filter(k => k.id !== drag.id).map(k => [{ t: k.start_s, k: LC.t('reel.timeline.s.rowsNat.02') }, { t: k.start_s + k.dur, k: LC.t('reel.timeline.s.rowsNat.02') }])) : [];
        const snap = t => { const h = snapOn ? window.TLSHARED.snapNear(t, cand, view.z) : null; if (h) { drag.snapT = h.t; drag.snapK = 'mag'; drag.snapN = h.k; return h.t; } return t; };
        if (!drag.edge) { const s0 = o.start_s + dT, h = snapOn ? window.TLSHARED.snapSpan([s0, s0 + o.dur], cand, view.z) : null; const d = h && s0 + h.dt >= -1e-9 ? h.dt : 0; if (d) { drag.snapT = h.t; drag.snapK = 'mag'; drag.snapN = h.k; } a = Math.max(0, s0 + d); b = a + o.dur; }
        else if (drag.edge === 'out') b = Math.max(a + 0.2, snap(b + dT));
        else { a = Math.max(0, Math.min(b - 0.2, snap(a + dT))); }
        if (drag.group) { a = Math.max(o.start_s - drag.gMin, a); b = a + o.dur; drag.gd = r4(a - o.start_s); }   /* fx86：整組一起移（最早的那個不能早於 0） */
        drag.cur = { start_s: r4(a), dur: r4(b - a) };
        tip.style.display = 'block'; tip.style.left = (cv.offsetLeft + Math.min(px + 14, r.width - 230)) + 'px'; tip.style.top = Math.max(0, py - 30) + 'px';
        tip.textContent = (drag.edge ? LC.t('reel.timeline.c.onMove.13', { toFixed: drag.cur.dur.toFixed(2) + '' }) : LC.t('reel.timeline.c.onMove.14', { fmtTC: fmtTC(drag.cur.start_s) + '' })) + (drag.snapT != null ? LC.t('reel.timeline.c.onMove.10', { v: (drag.snapN || '') + '' }) : '') + LC.t('reel.x.tl.014'); autoEdge(px); req(); return;
      }
      if (drag.kind === 'vo') {
        const o = drag.orig, dT = (ev.clientX - drag.x) / view.z; let cur = Object.assign({}, o); drag.snapT = null; drag.snapK = ''; drag.snapN = '';
        const snapOn = window.TLSHARED.snapOk(ev), cand = snapOn ? magCands({ skipVo: drag.id, ph: curPh() }) : [];   /* 磁鐵（原本吸 0／結尾／播放頭／片段頭尾，再加音樂與其他旁白頭尾） */
        const snap = t => { const h = snapOn ? window.TLSHARED.snapNear(t, cand, view.z) : null; if (h) { drag.snapT = h.t; drag.snapK = 'mag'; drag.snapN = h.k; return h.t; } return t; };
        if (!drag.edge) { const s0 = o.start_s + dT, h = snapOn ? window.TLSHARED.snapSpan([s0, s0 + (o.out_s - o.in_s)], cand, view.z) : null; if (h && s0 + h.dt >= -1e-9) { drag.snapT = h.t; drag.snapK = 'mag'; drag.snapN = h.k; } cur.start_s = Math.max(0, s0 + (h && s0 + h.dt >= -1e-9 ? h.dt : 0)); }   /* 整段移：頭或尾吸 */
        else if (drag.edge === 'out') { const e = snap(o.start_s + (o.out_s - o.in_s) + dT); cur.out_s = Math.max(o.in_s + 0.1, Math.min(drag.dur, o.in_s + (e - o.start_s))); }
        else { const s0 = snap(o.start_s + dT); let d = s0 - o.start_s; d = Math.max(-o.in_s, Math.min(o.out_s - o.in_s - 0.1, d)); if (o.start_s + d < 0) d = -o.start_s; cur.start_s = o.start_s + d; cur.in_s = o.in_s + d; }
        if (drag.group) { cur.start_s = Math.max(o.start_s - drag.gMin, cur.start_s); drag.gd = r4(cur.start_s - o.start_s); }   /* fx86：整組一起移（不壓縮相鄰旁白） */
        drag.push = snapOn && !drag.group ? voPush(drag.id, o, cur, drag.edge) : [];
        drag.cur = { start_s: r4(cur.start_s), in_s: r4(cur.in_s), out_s: r4(cur.out_s) };
        tip.style.display = 'block'; tip.style.left = (cv.offsetLeft + Math.min(px + 14, r.width - 230)) + 'px'; tip.style.top = Math.max(0, py - 30) + 'px';
        tip.textContent = (drag.edge ? LC.t('reel.timeline.c.onMove.15', { toFixed: drag.cur.in_s.toFixed(2) + '', toFixed2: drag.cur.out_s.toFixed(2) + '' }) : LC.t('reel.timeline.c.onMove.16', { fmtTC: fmtTC(drag.cur.start_s) + '' })) + (drag.snapT != null ? LC.t('reel.timeline.c.onMove.10', { v: (drag.snapN || '') + '' }) : '') + (drag.push.length ? LC.t('reel.timeline.s.onMove.18') : '') + LC.t('reel.x.tl.015'); autoEdge(px); req(); return;
      }
      if (drag.kind === 'move') {
        if (!drag.moving && Math.abs(ev.clientX - drag.x) < 4) return;
        if (!drag.moving && locked('v')) { drag = null; lockMsg('v'); return; }
        drag.moving = true; cv.className = 'grab'; drag.px = px;
        const w = drag.span;
        let left = tOf(px - drag.grab), snapped = false; drag.snapT = null; drag.snapK = '';
        if (window.TLSHARED.snapOk(ev)) { const h = window.TLSHARED.snapSpan([left, left + w], magCands({ skip: drag.group, ph: curPh() }), view.z); if (h) { left += h.dt; drag.px = X(left) + drag.grab; drag.snapT = h.t; drag.snapK = 'mag'; snapped = true; } }   /* 磁鐵：拖的片段頭或尾吸 接點／播放頭／範圍入出點／旁白音樂頭尾 */
        left = Math.max(0, snapped ? left : Math.round(left * fps()) / fps()); drag.T = r4(left); drag.mode = (MAC ? ev.metaKey : ev.ctrlKey) ? 'insert' : 'over';   /* reelgap：放哪就在哪（覆寫）；⌘／Ctrl＝插入推擠（同 Premiere） */
        tip.style.display = 'block'; tip.style.left = (cv.offsetLeft + Math.min(px + 14, cv.getBoundingClientRect().width - 230)) + 'px'; tip.style.top = Math.max(0, py - 30) + 'px';
        tip.textContent = txf(drag.mode === 'insert' ? 'tipIns' : 'tipOver', { tc: fmtTC(drag.T), mod: MOD }); autoEdge(px); req();
      }
    }
    const trimBtn = window.TLSHARED.trimModeBtn({ ripple: () => plainRipple, toggle: () => trimMode(), key: () => { const EK = window.EDITKEYS; return EK ? EK.labels(window.__keymap || 'pr', 'trimMode', MAC).split('／')[0] : 'Tab'; } });   /* #9-B（W11b）：時間軸頭左上角拖邊緣模式鈕，點一下＝Tab */
    bar.insertBefore(trimBtn, bRec);   /* 拖邊緣模式鈕放左側工具列（磁鐵之後、錄音之前）；bRec 此時已建立 */
    const LVM = window.TLSHARED.levelMeter(); root.append(LVM.el); if (store.onMpv) store.onMpv((n, v) => LVM.prop(n, v)); window.__reelMeter = LVM;   /* W11b 音量錶：時間軸尾端（flex 最右），訊號同訪談 */
    function trimMode() {   /* Tab（2026-11-07 作者，同訪談）：拖到一半＝剪除／加回↔調整接點當場翻轉；沒在拖＝切換系統設定「短片：拖片段邊緣」 */
      if (drag && (drag.kind === 'trim' || drag.kind === 'roll')) {
        const d = drag, c = story().find(k => k.id === d.id); if (!c) return true;
        if (d.kind === 'trim') { const L = layout(story()); const i = L.findIndex(o => o.c.id === c.id); const nb = d.side === 'out' ? L[i + 1] : L[i - 1];
          if (!nb) { toast(LC.t('reel.timeline.s.trimMode.01')); return true; }
          const A = d.side === 'out' ? c : nb.c, B = d.side === 'out' ? nb.c : c;
          drag = { kind: 'roll', a: A.id, b: B.id, id: c.id, side: d.side, ph0: d.ph0, ev: d.ev, x: d.x, orig: { a: { in_s: A.in_s, out_s: A.out_s }, b: { in_s: B.in_s, out_s: B.out_s } }, cur: null, df: 0 };
          if (store.run) store.run('trim.peek', c.id, null); }
        else { if (store.run) store.run('trim.peek', d.a, null); drag = { kind: 'trim', id: c.id, side: d.side, ev: d.ev, x: d.x, orig: { in_s: c.in_s, out_s: c.out_s }, cur: null, ph0: d.ph0 }; }
        if (drag.ev) onMove(drag.ev); else if (drag.kind === 'roll') { const A = story().find(k => k.id === drag.a); if (A) trimPeek(A, 'out', A.in_s, A.out_s); } else trimPeek(c, drag.side, c.in_s, c.out_s);
        req(); return true;
      }
      const on = !plainRipple; plainRipple = on; trimBtn.sync(); req(); if (store.call) Promise.resolve(store.call('reel_drag_set', { on })).catch(() => {});
      toast(on ? LC.t('reel.timeline.c.trimMode.01', { MOD: MOD + '' }) : LC.t('reel.timeline.c.trimMode.02', { MOD: MOD + '' })); return true;
    }
    function selPlayhead() { const t = store.view ? store.view.t || 0 : 0; const o = layout(story()).find(o => t >= o.t - 1e-6 && t < o.t + o.d); if (!o) { toast(LC.t('reel.timeline.s.selPlayhead.01')); return true; } store.select('story', o.c.id); req(); return true; }
    window.addEventListener('mouseup', () => {
      const d = drag; if (!d) return; drag = null; tip.style.display = 'none'; cv.className = tool === 'blade' ? 'blade' : '';
      if (d.kind === 'rng') { if (d.moved) store.setRange(d.cur.in_s, d.cur.out_s); req(); return; }
      if (d.kind === 'scrub') scrubAud(false);   /* scrubmute：放開還原聲音軌（等最後一次精準 seek 回來） */
      if (d.kind === 'slip') { if (slip) { cv.className = 'pan'; slipTip(); } req(); return; }
      if (d.kind === 'marq') { if (!d.active) { if (d.capClick) { store.select('story', d.capClick.id); seek(d.capClick.t); } else { if (!d.add) store.select(null); const go = d.vrow && !d.add ? gapAt(d.t0) : null; seek(d.seekT != null ? d.seekT : d.t0); if (go) gapSel = go.c.id; } }   /* reelgap：點 V1 的空白＝選那段間隙（Delete 刪掉） */ else { marqApply(d); const n = d.rk ? 0 : selIds().length; if (n) toast(LC.t('reel.timeline.c.mount.02', { n: n + '', v: (n > 1 ? LC.t('reel.timeline.c.mount.01', { MOD: MOD + '' }) : '') + '' })); } req(); return; }
      if (d.kind === 'music') { if (d.cur != null && Math.abs(d.cur - d.orig) > 1e-4) { const v = d.cur; editMusic(LC.t('reel.timeline.s.mount.06'), mu => { const a = mu.find(x => x.id === d.id); if (a) a.start_s = v; }); } }
      else if (d.kind === 'capg') { hoverTip(null); if (!d.cur) { setCues([d.me], d.me); seek(d.seekT); }   /* 沒拖＝收成單選（同字卡） */ else if (Math.abs(d.d || 0) > 1e-4) { const v = d.cur;
          store.edit(txf('undoMoveCaps', { n: d.sel.length }), s => { for (const c of s) { const w = v[c.id]; if (!w || !Array.isArray(c.captions_auto) || c.captions_auto.length !== w.length) continue; c.captions_auto.forEach((z, i) => { if (Math.abs(z.t0 - w[i].t0) < 1e-9 && Math.abs(z.t1 - w[i].t1) < 1e-9) return; if (!Array.isArray(z.o)) z.o = [z.t0, z.t1]; z.t0 = r4(w[i].t0); z.t1 = r4(w[i].t1); if (Math.abs(z.o[0] - z.t0) < 1e-3 && Math.abs(z.o[1] - z.t1) < 1e-3) delete z.o; }); } });
          setCues(d.sel); toast(txf('capgDone', { n: d.sel.length, mod: MOD })); } }
      else if (d.kind === 'cap') { if (!d.cur) { seek(d.seekT); if (d.fresh) setTimeout(() => { if (!drag && store.sel && store.sel.id === d.id) seek(d.seekT); }, 350); }   /* 剛選到這段：片段模式的監視器換段後會回到段頭，等它換完再跳一次 */ else if (JSON.stringify(d.cur) !== JSON.stringify(d.orig)) { const v = d.cur, what = d.part === 'm' ? LC.t('reel.timeline.s.mount.07') : LC.t('reel.timeline.s.mount.08');
          store.edit(what, s => { const c = s.find(k => k.id === d.id); if (c && Array.isArray(c.captions_auto) && c.captions_auto.length === v.length) c.captions_auto.forEach((z, i) => { if (z.t0 === v[i].t0 && z.t1 === v[i].t1) return; if (!Array.isArray(z.o)) z.o = [z.t0, z.t1]; z.t0 = v[i].t0; z.t1 = v[i].t1; if (Math.abs(z.o[0] - z.t0) < 1e-3 && Math.abs(z.o[1] - z.t1) < 1e-3) delete z.o; }); }); toast(LC.t('reel.timeline.c.mount.03', { what: what + '', MOD: MOD + '' })); } }
      else if (d.kind === 'kf') {
        if (d.cur == null) { seek(d.base + d.orig); }   /* 沒拖＝把播放頭放到這個關鍵影格 */
        else if (Math.abs(d.cur - d.orig) > 1e-3) { const nt = d.cur, ot = d.orig, mv = x => { for (const k in (x.kf || {})) { const L = x.kf[k], i = L.findIndex(p => Math.abs(p.t - ot) < 0.04); if (i < 0) continue; const q = L.splice(i, 1)[0], j = L.findIndex(p => Math.abs(p.t - nt) < 0.04); if (j >= 0) L.splice(j, 1); q.t = nt; L.push(q); L.sort((a, b) => a.t - b.t); } };
          if (kfPick && kfPick.id === d.id) kfPick.t = nt;
          if (d.ckind === 'story') store.edit(LC.t('reel.timeline.s.mount.09'), st => { const x = st.find(k => k.id === d.id); if (x) mv(x); }); else editCards(LC.t('reel.timeline.s.mount.09'), list => { const x = list.find(k => k.id === d.id); if (x) mv(x); }); } }
      else if ((d.kind === 'card' || d.kind === 'vo') && d.group) {   /* fx86：多選一起移＝一個復原點；沒拖＝收成單選 */
        if (d.gd) { const g = new Set(d.group), dd = d.gd, n = d.group.length; (d.kind === 'card' ? editCards : editVoice)(txf(d.kind === 'card' ? 'undoMoveCards' : 'undoMoveVos', { n }), list => { for (const x of list) if (g.has(x.id)) x.start_s = r4(Math.max(0, (+x.start_s || 0) + dd)); }); }
        else if (!d.cur) store.select(d.gk, d.id); }
      else if (d.kind === 'ov') { if (d.cur && JSON.stringify(d.cur) !== JSON.stringify(d.orig)) { const v = d.cur; store.editLayers(d.edge ? TL_TX.ovUndoTrim : v.track !== d.orig.track ? txf('ovUndoTrack', { trk: v.track.toUpperCase() }) : TL_TX.ovUndoMove, L2 => { const x = L2.items.find(k => k.id === d.id); if (!x) return; Object.assign(x, v); if (d.edge && x.anim && x.anim.out && window.ReelOverlay && window.ReelOverlay.animRetime) { const m = media(x.media) || {}, c = window.ReelOverlay.srcCrop(x.crop || {}, +(m.disp_w || m.w) || 1920, +(m.disp_h || m.h) || 1080), r = window.ReelOverlay.animRetime(Object.assign({}, x, { dur: d.orig.dur }), v.dur, c.w / c.h); if (r.kf) x.kf = r.kf; else delete x.kf; if (r.anim) x.anim = r.anim; else delete x.anim; } if (store.ovReanchor) store.ovReanchor(x, v.start_s); }); } }   /* D2：放開時重新找 anchor；fix52 Y4：拉長／縮短片段時出場預設跟著片段尾端 */
      else if (d.kind === 'card') { if (d.cur && JSON.stringify(d.cur) !== JSON.stringify(d.orig)) { const v = d.cur; editCards(d.edge ? LC.t('reel.timeline.s.mount.10') : LC.t('reel.timeline.s.mount.11'), list => { const x = list.find(k => k.id === d.id); if (x) Object.assign(x, v); }); } }
      else if (d.kind === 'vo') { if (d.cur && JSON.stringify(d.cur) !== JSON.stringify(d.orig)) { const v = d.cur, P = d.push || []; editVoice(d.edge ? LC.t('reel.timeline.s.mount.12') : LC.t('reel.timeline.s.mount.13'), list => { const x = list.find(k => k.id === d.id); if (x) Object.assign(x, v); for (const p of P) { const y = list.find(k => k.id === p.id); if (y) { y.start_s = p.start_s; y.in_s = p.in_s; y.out_s = p.out_s; } } }); } }
      else if (d.kind === 'trdur') { if (d.cur && Math.abs(d.cur.dur - d.d0) > 1e-4) { const v = d.cur.dur; store.edit(TL_TX.undoTrDur, st => { const x = st.find(k => k.id === d.id); if (x && x.trans_in) x.trans_in.dur = v; }); } }
      else if (d.kind === 'gain') { const v = d.cur && d.cur.gain_db; if (v != null && v !== d.orig.gain_db) store.edit(LC.t('reel.timeline.s.mount.14'), s => { const c = s.find(k => k.id === d.id); if (c) { if (v === 0) delete c.gain_db; else c.gain_db = v; } }); else if (d.cur && store.run) store.run('gain.live', d.id, d.orig.gain_db); }
      else if (d.kind === 'mgain') { const v = d.cur && d.cur.gain_db; if (v != null && v !== d.orig.gain_db) editMusic(TL_TX.undoMusGain, mu => { const a = mu.find(x => x.id === d.id); if (a) a.gain_db = v; }); }
      else if (d.kind === 'mfade') { const k = d.side === 'in' ? 'fade_in' : 'fade_out', v = d.cur && d.cur[k]; if (v != null && v !== d.orig[k]) editMusic(TL_TX[d.side === 'in' ? 'undoMusIn' : 'undoMusOut'], mu => { const a = mu.find(x => x.id === d.id); if (a) a[k] = v; }); }
      else if (d.kind === 'fade') { const k = d.side === 'in' ? 'fade_in' : 'fade_out', v = d.cur && d.cur[k]; if (v != null && v !== d.orig[k]) store.edit(d.side === 'in' ? LC.t('reel.timeline.s.mount.15') : LC.t('reel.timeline.s.mount.16'), s => { const c = s.find(x => x.id === d.id); if (c) { if (v === 0) { delete c[k]; delete c[k + '_curve']; } else c[k] = v; } }); }
      else if (d.kind === 'trim' && d.cur && (d.cur.in_s !== d.orig.in_s || d.cur.out_s !== d.orig.out_s)) {
        const v = d.cur; const cutting = d.side === 'out' ? v.out_s < d.orig.out_s : v.in_s > d.orig.in_s;
        store.edit(cutting ? LC.t('reel.timeline.s.mount.17') : LC.t('reel.timeline.s.mount.18'), s => { const c = s.find(k => k.id === d.id); if (c) { c.in_s = v.in_s; c.out_s = v.out_s; } return gapKeep(s, d); });
        if (store.run) store.run('trim.peek', d.id, null);
      } else if (d.kind === 'trim' && store.run) store.run('trim.peek', d.id, null);
      else if (d.kind === 'roll') {
        if (d.cur && d.df) { const v = d.cur; store.edit(LC.t('reel.timeline.s.mount.19'), s => { const a = s.find(k => k.id === d.a), b = s.find(k => k.id === d.b); if (a) Object.assign(a, v.a); if (b) Object.assign(b, v.b); }); toast(LC.t('reel.timeline.c.mount.04', { v: (d.df > 0 ? '+' : '') + '', df: d.df + '', MOD: MOD + '' })); }
        if (store.run) store.run('trim.peek', d.a, null);
      } else if (d.kind === 'move' && d.moving) {
        const ids = d.group; if (d.T != null) store.edit(d.mode === 'insert' ? TL_TX.insUndo : TL_TX.moveUndo, s => placeClips(s, ids, d.T, d.mode));   /* reelgap：覆寫／插入（沒動＝placeClips 原樣回傳＝不存復原點） */
      } else if (d.kind === 'move' && !d.moving && d.keepMulti) { store.select('story', d.id); }   /* 按在多選裡的片段但沒拖：收成單選（同訪談） */
      req();
    });
    function marqHits(m) { const G = geo(); const ta = Math.min(m.t0, m.t1), tb = Math.max(m.t0, m.t1), ya = Math.min(m.y0, m.y1), yb = Math.max(m.y0, m.y1);   /* 框到 V1／字幕／A1／A2 列裡的片段都算 */
      const rows = ['v', 'cap', 'orig', 'main'].map(k => G.R[k]).filter(r => r && r.y + r.h > ya && r.y < yb); if (!rows.length) return [];
      return layout(story()).filter(o => o.t + o.d > ta && o.t < tb && rows.some(r => r.kind !== 'main' || srcOf(o.c) === 'main')).map(o => o.c.id); }
    function marqApply(m) {
      if (m.rk === 'cap') { const ta = Math.min(m.t0, m.t1), tb = Math.max(m.t0, m.t1), hits = allCues().filter(z => z.t0 < tb && z.t1 > ta).map(z => ({ id: z.id, k: z.k }));   /* fix87：從字幕列框＝框字幕句 */
        if (hits.length) { if (!(store.sel && store.sel.kind === 'story' && store.sel.id === hits[0].id)) store.select('story', hits[0].id); setCues(hits, hits[0]); if (hits.length > 1) toast(txf('grpSel', { n: hits.length, what: TL_TX.whatCap })); } else setCues([]); return; }
      if (m.rk && store.selectGroup) {   /* fx86：從字卡列／旁白列開始框＝框那種東西（旁白可跨旁白軌）；Shift＝加選 */
        const G = geo(), ta = Math.min(m.t0, m.t1), tb = Math.max(m.t0, m.t1), ya = Math.min(m.y0, m.y1), yb = Math.max(m.y0, m.y1), rows = G.rows.filter(r => r.kind === m.rk && r.y + r.h > ya && r.y < yb), kind = m.rk === 'card' ? 'card' : 'voice';
        const hits = m.rk === 'card' ? (rows.length ? cards().filter(c => (+c.start_s || 0) < tb && (+c.start_s || 0) + (+c.dur || 3) > ta).map(c => c.id) : [])
          : vos().filter(v => rows.some(r => (r.vt || 0) === vtr(v)) && (+v.start_s || 0) < tb && (+v.start_s || 0) + voLen(v) > ta).map(v => v.id);
        const ids = m.add ? [...new Set(gIds(kind).concat(hits))] : hits; if (ids.length) { store.selectGroup(kind, ids, hits[0]); if (ids.length > 1) toast(txf('grpSel', { n: ids.length, what: TL_TX[kind === 'card' ? 'whatCard' : 'whatVo'] })); } else if (!m.add) store.select(null); return; }
      const hits = marqHits(m); const ids = m.add ? [...new Set([...m.base, ...hits])] : hits; if (ids.length) selectClips(ids, hits[0] || null); else if (!m.add) store.select(null); }
    function autoEdge(px) { const W = cv.clientWidth; if (px > W - 20) { view.x0 += 12 / view.z; clampView(); } else if (px < HEAD_W + 20 && view.x0 > 0) { view.x0 -= 12 / view.z; clampView(); } }
    cv.addEventListener('mouseleave', () => { if (trHov) { trHov = null; req(); } if (bladeX != null) { bladeX = null; req(); } if (!drag && hover) { hover = null; req(); } if (!drag && fhov) { fhov = null; req(); } if (ghov) { ghov = null; ghovK = null; req(); } });
    cv.addEventListener('dblclick', ev => { const [mx, my] = evXY(ev); if (slip && inSlip(mx, my)) return; const h = hit(mx, my); if (h.zone === 'rng') { rngClear(h.side); return; } if (h.zone === 'trblk') { trOpen(h.id); return; }   /* fx86：雙擊轉場塊＝同點選 */ if (h.zone === 'clip' && h.row && h.row.kind === 'cap') { const o = layout(story())[h.i], hc = o && capHit(o, tOf(mx)); if (hc) capInline(o.c.id, hc.q.k); else if (o) seek(o.t); return; }   /* 雙擊字幕＝原地改這一句（右鍵〔改字〕仍到左欄清單） */
      if (h.zone === 'ruler') { fit(); req(); } else if (h.zone === 'clip' && !h.edge) { if (h.row && h.row.kind === 'v' && tool === 'select') slipEnter(h.id); else seek(h.t0); }   /* 雙擊影像片段＝滑移（2026-11-07，取代 seek；字幕／聲音列照舊 seek） */ else if (h.zone === 'vo') { const v = vos().find(x => x.id === h.id); if (v) seek(v.start_s || 0); } else if (h.zone === 'card') { const c = cards().find(x => x.id === h.id); if (c) seek(c.start_s || 0); } });

    /* 滑鼠提示（原生 title） */
    function clipTip(id) { const c = story().find(k => k.id === id); if (!c) return ''; const m = media(c.media); const src = srcOf(c); const o = layout(story()).find(o => o.c.id === id);
      return [LC.t('reel.x.tl.016', { name: (m ? base(m.rel) : c.media) + '', a: c.in_s.toFixed(2), b: c.out_s.toFixed(2) }) + ((c.speed || 1) !== 1 ? LC.t('reel.x.tl.017', { v: c.speed + '' }) : ''), o ? LC.t('reel.timeline.c.clipTip.01', { fmtTC: fmtTC(o.t) + '', toFixed: o.d.toFixed(2) + '' }) : '', c.note ? LC.t('reel.timeline.c.clipTip.02', { note: c.note + '' }) : '', c.flags ? LC.t('reel.timeline.c.clipTip.03', { flags: c.flags + '' }) : '', c.score != null ? LC.t('reel.timeline.c.clipTip.04', { score: c.score + '' }) : '',
        LC.t('reel.timeline.c.clipTip.05', { v: (c.mute ? LC.t('reel.timeline.s.draw.09') : src === 'main' ? tx('tipUseMain', { s: Number((m && m.cam_offset) || 0).toFixed(2) }) : src === 'clip' ? LC.t('reel.timeline.s.clipTip.01') : LC.t('reel.timeline.s.clipTip.02')) + '' }), selIds().length > 1 ? LC.t('reel.timeline.c.clipTip.06', { length: (selIds().length) + '', MOD: MOD + '' }) : LC.t('reel.timeline.c.clipTip.07', { MOD: MOD + '' })].filter(Boolean).join('\n'); }
    function voTip(id) { const v = vos().find(x => x.id === id); if (!v) return ''; return LC.t('reel.timeline.c.voTip.01', { v: (v.name || base(v.file)) + '', fmtTC: fmtTC(v.start_s || 0) + '', toFixed: voLen(v).toFixed(2) + '' }); }
    function headTip(r) { return r.kind === 'orig' ? LC.t('reel.timeline.c.headTip.01', { origName: origName() + '', v: (hasMain() ? TX.headOrigMulti : '') + '' }) : r.kind === 'main' ? LC.t('reel.timeline.c.headTip.02', { v: (D().main_audio.name || '') + '' }) : r.kind === 'vo' ? LC.t('reel.timeline.s.headTip.01') : r.kind === 'mus' ? LC.t('reel.timeline.s.headTip.02') : r.kind === 'beat' ? LC.t('reel.timeline.s.headTip.03') : r.kind === 'v' ? LC.t('reel.timeline.s.headTip.04') : r.kind === 'ov' ? txf('ovHeadTip', { trk: r.label }) : LC.t('reel.timeline.s.headTip.05'); }

    /* 滾輪（tlshared.js wheelNav，跟訪談同一份）：無修飾＝水平捲、Alt＝縮放、Shift＝垂直捲軌道（沒超出當水平捲）、⌘（Ctrl）＝逐幀；Mac 觸控板：兩指上下＝垂直捲軌道（沒超出不動）、左右＝水平、⌥＋上下或捏合＝縮放 */
    const WHEEL = { anchor: null, padUntil: 0, frameAcc: 0 };
    cv.addEventListener('wheel', ev => {
      fol.touch = performance.now(); closeMenu();
      const r = window.TLSHARED.wheelNav(ev, { view, left: L0, el: cv, st: WHEEL, clamp: clampView, frame: up => { if (store.run) store.run(up ? 'frame.next' : 'frame.prev', 'frame'); },
        vscroll: v => { const G = geo(); if (G.maxY <= 0) return false; view.y0 = Math.max(0, Math.min(G.maxY, view.y0 + v)); return true; } });
      if (r !== 'frame') req();
    }, { passive: false });

    /* ---------- 拖進來：素材庫的素材（影像軌＝插入、旁白軌＝當旁白）、Finder 的音檔（旁白軌／音樂軌） ---------- */
    const isMediaDrag = ev => ev.dataTransfer && Array.from(ev.dataTransfer.types || []).includes('application/x-reel-media');
    const isFileDrag = ev => ev.dataTransfer && Array.from(ev.dataTransfer.types || []).includes('Files');
    const dx = ev => ev.clientX - cv.getBoundingClientRect().left, dy = ev => ev.clientY - cv.getBoundingClientRect().top;
    const rowKindAt = py => { const r = rowAt(geo(), py); return r ? r.kind : null; };
    const gridDrop = px => { if (!gridInfo()) return null; const t = tOf(px); const s = nearestStart(t); return s != null && Math.abs(s - t) * view.z < 400 ? s : null; };
    function dragOverAt(px, py) {
      const rk = rowKindAt(py);
      if (rk === 'ov') { const rr = rowAt(geo(), py), t = Math.max(0, tOf(px)); dropOv = { t, tid: rr.tid }; dropAt = null; dropGrid = null; dropVo = null; req(); return; }
      if (dropOv) { dropOv = null; req(); }
      if (rk === 'vo') { const t = Math.max(0, tOf(px)); if (dropVo !== t || dropAt != null || dropGrid != null) { dropVo = t; dropAt = null; dropGrid = null; req(); } return; }
      if (dropVo != null) { dropVo = null; req(); }
      const gs = gridDrop(px); if (gs != null) { if (gs !== dropGrid || dropAt != null) { dropGrid = gs; dropAt = null; req(); } } else { const i = insIndexAt(tOf(px)); if (i !== dropAt || dropGrid != null) { dropAt = i; dropGrid = null; req(); } }
    }
    function clearDrop() { if (dropTr || dropKb) { dropTr = null; dropKb = null; hoverTip(null); req(); } if (dropAt != null || dropGrid != null || dropVo != null || dropOv) { dropAt = null; dropGrid = null; dropVo = null; dropOv = null; req(); } }
    /* fx3 #12 轉場縮圖拖到兩段之間的接縫＝套用（轉場格在 shell.js REEL_TRTILES，左欄面板與右欄共用）。
       拖曳資料：'application/x-kacha-trans'＝JSON {type}，另帶一個 'application/x-kacha-trans-<type>' 型別（dragover 讀不到內容，靠型別名知道是哪種）。
       落點＝離滑鼠最近的接縫（28px 內，任何一列都算）；接縫高亮＋滑過說明；放開＝那一段的 trans_in（type＋原本的長度，沒有＝0.3 秒），cut＝取消；一個復原點 */
    const TR_MIME = 'application/x-kacha-trans', TR_SNAP = 28;
    const isTrDrag = ev => ev.dataTransfer && Array.from(ev.dataTransfer.types || []).includes(TR_MIME);
    const trTypeOf = ev => { const t = Array.from(ev.dataTransfer.types || []).find(x => x.indexOf(TR_MIME + '-') === 0); return t ? t.slice(TR_MIME.length + 1) : null; };
    const trName = ty => { const r = (window.REEL_TR || []).find(x => x[0] === ty); return r ? r[1] : ty; };
    function seamNear(px) { const L = layout(story()); let best = null, bd = TR_SNAP + 1; for (let i = 1; i < L.length; i++) { const d = Math.abs(X(L[i].t) - px); if (d < bd) { bd = d; best = i; } } return best; }
    function trOver(px, py, ty) { const i = seamNear(px), nt = { i, ty }; if (!dropTr || dropTr.i !== nt.i || dropTr.ty !== nt.ty) { dropTr = nt; req(); } hoverTip(i != null ? txf('trDrop', { name: trName(ty) }) : TL_TX.trNoSeam, px, py); return i; }
    function trApply(i, ty) {
      const L = layout(story()), o = L[i]; if (!o || i < 1 || !ty) return false; if (locked('v')) { lockMsg('v'); return false; }
      const cut = ty === 'cut', id = o.c.id, nm = trName(ty);
      store.edit(cut ? TL_TX.undoTrCut : txf('undoTr', { name: nm }), st => { const c = st.find(k => k.id === id); if (!c) return; if (cut) delete c.trans_in; else c.trans_in = { type: ty, dur: (c.trans_in && +c.trans_in.dur) || 0.3 }; });
      store.select('story', id); toast(cut ? txf('trCut', { mod: MOD }) : txf('trDone', { name: nm, mod: MOD })); return true; }
    /* mot88：動態格（inspector 的 REEL_KBTILES）拖到片段上＝該段 kb.mode（強度沿用原本，沒有＝0.12）；MIME 做法同轉場 */
    const KB_MIME = 'application/x-kacha-kb';
    const isKbDrag = ev => ev.dataTransfer && Array.from(ev.dataTransfer.types || []).includes(KB_MIME);
    const kbModeOf = ev => { const t = Array.from(ev.dataTransfer.types || []).find(x => x.indexOf(KB_MIME + '-') === 0); return t ? t.slice(KB_MIME.length + 1) : null; };
    const kbName = m => { const r = (window.REEL_KB || []).find(x => x[0] === m); return r ? r[1] : m; };
    function segAtPx(px) { const L = layout(story()); for (let i = 0; i < L.length; i++) if (px >= X(L[i].t) && px < X(L[i].t + L[i].d)) return i; return null; }
    function kbOver(px, py, m) { const i = segAtPx(px), nt = { i, m }; if (!dropKb || dropKb.i !== nt.i || dropKb.m !== nt.m) { dropKb = nt; req(); } hoverTip(i != null ? txf('kbDrop', { name: kbName(m) }) : TL_TX.kbNoSeg, px, py); return i; }
    function kbApply(i, m) {
      const L = layout(story()), o = L[i]; if (!o || !m) return false; if (locked('v')) { lockMsg('v'); return false; }
      const id = o.c.id, nm = kbName(m);
      store.edit(txf('undoKb', { name: nm }), st => { const c = st.find(k => k.id === id); if (!c) return; const a = c.kb && c.kb.amount != null ? +c.kb.amount : (c.kb && c.kb.mode && c.kb.mode !== 'none' ? 0.12 : 0.2); c.kb = { mode: m, amount: a }; });
      store.select('story', id); toast(txf('kbDone', { name: nm, mod: MOD })); return true; }
    function dropMediaAt(ids, px, py) {
      const rk = rowKindAt(py), orow = rk === 'ov' ? rowAt(geo(), py) : null; clearDrop();
      if (orow) { ovDrop(ids, tOf(px), orow.tid); return; }   /* A5：素材拖到 V2… 列＝疊加片段 */
      if (rk === 'vo') { if (locked('vo')) { lockMsg('vo'); return; } voiceFromMedia(ids, Math.max(0, tOf(px))); return; }
      if (locked('v')) { lockMsg('v'); return; }
      const al = ids.filter(id => { const m = media(id); return !!(m && m.alpha); });   /* alpha1（D1 甲）：有透明的素材拖到主軌＝自動放 V2（透明素材放主軌幾乎都是誤操作）；吐司〔改放主軌〕一鍵改回 */
      if (al.length && !ovT('v2').locked) { const rest = ids.filter(id => !al.includes(id)), t = Math.max(0, tOf(px));
        if (rest.length) { const gs = gridDrop(px); if (gs != null) insertAtGrid(rest, gs); else insertMedia(rest, insIndexAt(t)); }
        const before = new Set(ovItems().map(x => x.id)); ovDrop(al, t, 'v2'); const added = ovItems().filter(x => !before.has(x.id)).map(x => x.id);
        if (added.length) toast(TL_TX.ovAutoV2, { acts: [[TL_TX.ovAutoV2Undo, () => ovToMain(added, al, t)]], ms: 6000 }); return; }
      const gs = gridDrop(px), at = insIndexAt(tOf(px)); if (gs != null) insertAtGrid(ids, gs); else insertMedia(ids, at);
    }
    function ovToMain(oids, mids, t) {   /* alpha1：〔改放主軌〕＝拿掉剛放的疊加片段、照原本的放開位置插進 V1（一個復原點） */
      const g2 = new Set(oids), go = () => { store.editLayers(TL_TX.ovUndoToMain, d => { d.items = d.items.filter(x => !g2.has(x.id)); }); insertMedia(mids, insIndexAt(t)); };
      if (store.batch) store.batch(TL_TX.ovUndoToMain, go); else go(); req();
    }
    cv.addEventListener('dragover', ev => {
      if (isTrDrag(ev)) { ev.preventDefault(); const i = trOver(dx(ev), dy(ev), trTypeOf(ev)); ev.dataTransfer.dropEffect = i != null ? 'copy' : 'none'; autoEdge(dx(ev)); return; }
      if (isKbDrag(ev)) { ev.preventDefault(); const i = kbOver(dx(ev), dy(ev), kbModeOf(ev)); ev.dataTransfer.dropEffect = i != null ? 'copy' : 'none'; autoEdge(dx(ev)); return; }
      if (isMediaDrag(ev)) { ev.preventDefault(); ev.dataTransfer.dropEffect = 'copy'; dragOverAt(dx(ev), dy(ev)); autoEdge(dx(ev)); return; }
      if (isFileDrag(ev)) { const rk = rowKindAt(dy(ev)); if (rk === 'vo' || rk === 'mus') { ev.preventDefault(); ev.stopPropagation(); ev.dataTransfer.dropEffect = 'copy'; if (rk === 'vo') dragOverAt(dx(ev), dy(ev)); else clearDrop(); } }
    });
    cv.addEventListener('dragleave', clearDrop);
    window.addEventListener('dragend', clearDrop);
    cv.addEventListener('drop', ev => {
      if (isTrDrag(ev)) { ev.preventDefault(); let ty = trTypeOf(ev); try { const j = JSON.parse(ev.dataTransfer.getData(TR_MIME) || '{}'); if (j && j.type) ty = j.type; } catch (e) {} const i = seamNear(dx(ev)); clearDrop(); if (i != null) trApply(i, ty); req(); return; }
      if (isKbDrag(ev)) { ev.preventDefault(); let m = kbModeOf(ev); try { const j = JSON.parse(ev.dataTransfer.getData(KB_MIME) || '{}'); if (j && j.mode) m = j.mode; } catch (e) {} const i = segAtPx(dx(ev)); clearDrop(); if (i != null) kbApply(i, m); req(); return; }
      if (isMediaDrag(ev)) { ev.preventDefault(); const ids = parseIds(ev.dataTransfer.getData('application/x-reel-media')); dropMediaAt(ids, dx(ev), dy(ev)); req(); return; }
      if (isFileDrag(ev)) { const rk = rowKindAt(dy(ev)); if (rk !== 'vo' && rk !== 'mus') return; ev.preventDefault(); ev.stopPropagation(); const t = Math.max(0, tOf(dx(ev))); clearDrop();
        const ps = Array.from(ev.dataTransfer.files || []).map(f => (window.APP && window.APP.pathOf ? window.APP.pathOf(f) : f.path)).filter(Boolean);
        const aud = ps.filter(p => AUDIO_RE.test(p) || /\.(mp4|mov|m4v)$/i.test(p)); if (!aud.length) { toast(LC.t('reel.timeline.c.mount.06', { join: ps.map(base).join(LC.t('reel.x.tl.007')) + '' })); return; }
        if (rk === 'vo') { if (locked('vo')) { lockMsg('vo'); return; } (async () => { let st = t; for (const p of aud) { const r = store.addVoice ? await store.addVoice(p, st) : null; if (r && r.voice) st += voLen(r.voice); } })(); }
        else { if (locked('music')) { lockMsg('music'); return; } if (store.addMusic) store.addMusic(aud[0]); }
      }
    });
    /* 指標拖曳（素材庫 bin.js 用，Windows 多 WebContentsView 下系統層拖放不通）：store.run('tl.ptr', 'over'|'drop'|'clear', clientX, clientY, ids) */
    function ptrAt(cx, cy) { const b = cv.getBoundingClientRect(); return cx >= b.left && cx < b.right && cy >= b.top && cy < b.bottom ? [cx - b.left, cy - b.top] : null; }
    function ptrDrag(kind, cx, cy, ids) {
      const p = kind === 'clear' ? null : ptrAt(cx, cy);
      if (!p) { clearDrop(); return false; }
      if (kind === 'over') { dragOverAt(p[0], p[1]); autoEdge(p[0]); return true; }
      dropMediaAt(ids, p[0], p[1]); req(); return true;
    }
    if (store.act) store.act('tl.ptr', ptrDrag);
    function parseIds(raw) { if (!raw) return []; try { const j = JSON.parse(raw); if (Array.isArray(j)) return j.map(x => typeof x === 'object' ? x.id : x).filter(Boolean); if (j && typeof j === 'object') return j.ids || (j.id ? [j.id] : []); if (typeof j === 'string') return [j]; } catch (e) { /* 不是 JSON：當成 id */ } return String(raw).split(/[,\s]+/).filter(Boolean); }
    function newId(s, taken) {
      if (store.newId) { const u = new Set(s.map(c => c.id).concat(taken)); let n = +(/^s(\d+)$/.exec(store.newId() || '') || [0, 1])[1] || 1; while (u.has('s' + n)) n++; return 's' + n; }
      let n = 0; for (const c of s) { const k = /^s(\d+)$/.exec(c.id || ''); if (k) n = Math.max(n, +k[1]); } for (const t of taken) { const k = /^s(\d+)$/.exec(t); if (k) n = Math.max(n, +k[1]); } return 's' + (n + 1); }
    function clipFor(m) {
      let in_s = 0, out_s;
      if (m.kind === 'image') out_s = 3;
      else { const ws = (m.windows || []).filter(w => w.decision !== 'exclude'); ws.sort((a, b) => ((b.decision === 'include') - (a.decision === 'include')) || ((b.score || 0) - (a.score || 0))); const w = ws[0];
        if (w) { in_s = Math.max(0, w.t); out_s = Math.min(m.dur || w.t + w.dur, w.t + (w.dur || 3)); } else out_s = Math.min(m.dur || 3, 3);
        if (out_s - in_s < MIN_S) { in_s = 0; out_s = Math.min(m.dur || 3, 3); } }
      return { media: m.id, in_s: r4(in_s), out_s: r4(out_s), speed: 1, mute: false, crop: { cx: 0.5, cy: 0.5, zoom: 1 }, caption: '', note: '', flags: '', score: null };
    }
    function insertMedia(ids, at) {
      const ms = ids.map(media).filter(Boolean); if (!ms.length) { if (ids.length) toast(LC.t('reel.timeline.s.insertMedia.01')); return; }
      const made = [];
      store.edit(ms.length > 1 ? LC.t('reel.timeline.c.insertMedia.01', { length: ms.length + '' }) : LC.t('reel.timeline.s.insertMedia.02'), s => { const pos = Math.min(at == null ? s.length : at, s.length); ms.forEach((m, k) => { const b = store.run && store.run('bin.clipFor', m.id); const c = (b && typeof b === 'object') ? b : clipFor(m); c.id = newId(s, made); made.push(c.id); s.splice(pos + k, 0, c); }); });
      if (made.length) store.select('story', made[made.length - 1]);
    }
    /* 素材庫的影片拖到旁白軌：用那支影片的聲音當旁白（範圍＝素材庫給的入出點，同拖到影像軌） */
    function voiceFromMedia(ids, t) {
      const ms = ids.map(media).filter(m => m && m.kind === 'video'); if (!ms.length) { toast(LC.t('reel.timeline.s.voiceFromMedia.01')); return; }
      const used = new Set(vos().map(v => v.id)); let st = t; const made = [];
      editVoice(ms.length > 1 ? LC.t('reel.timeline.c.voiceFromMedia.01', { length: ms.length + '' }) : LC.t('reel.timeline.s.voiceFromMedia.02'), list => { for (const m of ms) { if (m.has_audio === false) continue; const b = store.run && store.run('bin.clipFor', m.id); const c = (b && typeof b === 'object') ? b : clipFor(m); let n = 1; while (used.has('v' + n)) n++; used.add('v' + n);
        const v = { id: 'v' + n, file: m.abs, name: base(m.rel).replace(/\.[^.]+$/, ''), rel: base(m.rel), dur: m.dur, start_s: r4(st), in_s: c.in_s, out_s: c.out_s, gain_db: 0, mute: false }; list.push(v); made.push(v.id); st += c.out_s - c.in_s; } });
      if (made.length) { store.select('voice', made[made.length - 1]); toast(LC.t('reel.timeline.c.voiceFromMedia.02', { length: made.length + '', MOD: MOD + '' })); } else toast(LC.t('reel.timeline.s.voiceFromMedia.03'));
    }

    function insertAtGrid(ids, Tg) {
      const ms = ids.map(media).filter(Boolean); if (!ms.length) { if (ids.length) toast(LC.t('reel.timeline.s.insertMedia.01')); return null; }
      const made = [], short = []; let t0 = Tg;
      store.edit(ms.length > 1 ? LC.t('reel.timeline.c.insertAtGrid.01', { length: ms.length + '' }) : LC.t('reel.timeline.s.insertAtGrid.01'), s => {
        const L = layout(s), tot = L.length ? L[L.length - 1].t + L[L.length - 1].d : 0; let pos;
        if (Tg >= tot - 1e-3) { pos = s.length; t0 = tot; }
        else { const o = L.find(o => Tg > o.t + 1e-3 && Tg < o.t + o.d - 1e-3); const i = o ? s.indexOf(o.c) : -1;
          if (!o) { pos = L.filter(o => o.t + o.d <= Tg + 1e-3).length; t0 = pos < L.length ? L[pos].t : tot; }
          else { const off = Tg - o.t; if (off < MIN_S) { pos = i; t0 = o.t; } else if (o.d - off < MIN_S) { pos = i + 1; t0 = o.t + o.d; }
            else { const a = s[i], b = clone(a); const cut = r4(a.in_s + off * (a.speed || 1)); b.id = newId(s, made); b.in_s = cut; a.out_s = cut; s.splice(i + 1, 0, b); pos = i + 1; t0 = Tg; } } }
        let t = t0;
        ms.forEach((m, k) => { const bc = store.run && store.run('bin.clipFor', m.id); const c = (bc && typeof bc === 'object') ? clone(bc) : clipFor(m); c.id = newId(s, made); made.push(c.id);
          const e = nextStart(t); if (e != null && !fitLen(c, m, e - t, true)) short.push(base(m.rel)); s.splice(pos + k, 0, c); t += lenOf(c); });
      });
      const insd = made; if (insd.length) store.select('story', insd[insd.length - 1]);
      toast((Math.abs(t0 - Tg) > 1e-3 ? LC.t('reel.timeline.s.insertAtGrid.02') : LC.t('reel.timeline.s.insertAtGrid.03')) + t0.toFixed(2) + 's' + (short.length ? LC.t('reel.timeline.c.insertAtGrid.02', { join: short.join(LC.t('reel.x.tl.007')) + '' }) : ''));
      return { at: t0, ids: insd };
    }
    function fitToBeats() {
      const gi = gridInfo(); if (!gi) { toast(LC.t('reel.timeline.s.fitToBeats.01')); return { ok: false, error: 'no grid' }; }
      if (!story().length) { toast(LC.t('reel.timeline.s.selectAll.01')); return { ok: false, error: 'empty' }; }
      if (locked('v')) { lockMsg('v'); return { ok: false, error: 'locked' }; }
      const kept = [], over = []; let changed = 0;
      store.edit(LC.t('reel.timeline.s.fitToBeats.02'), s => { let t = 0; s.forEach((c, i) => { const m = media(c.media); const e = nextStart(t);
        if (e == null) { over.push(i + 1); } else { const was = JSON.stringify([c.in_s, c.out_s]); const ok = fitLen(c, m, e - t, false); if (!ok) kept.push(LC.t('reel.x.tl.009', { n: (i + 1) + '', name: base(m && m.rel) })); if (JSON.stringify([c.in_s, c.out_s]) !== was) changed++; }
        t += lenOf(c); }); });
      const msg = [LC.t('reel.timeline.c.fitToBeats.01', { changed: changed + '' })];
      if (kept.length) msg.push(LC.t('reel.timeline.c.fitToBeats.02', { join: kept.join(LC.t('reel.x.tl.007')) + '' })); if (over.length) msg.push(LC.t('reel.timeline.c.fitToBeats.03', { v: (over[0]) + '', v2: (over.length > 1 ? LC.t('reel.x.tl.019', { n: over[over.length - 1] + '' }) : '') + '' }));
      toast(msg.join(LC.t('reel.x.tl.008')));
      return { ok: true, changed, kept, over };
    }

    // 編輯動作（快捷鍵與外部呼叫共用）
    function selClip() { const s = store.sel || {}; return s.kind === 'story' ? story().find(c => c.id === s.id) : null; }
    function split(at) {
      if (locked('v')) { lockMsg('v'); return false; }
      const t0 = typeof at === 'number' && isFinite(at) ? at : (store.view ? store.view.t || 0 : 0); const bt = bladeT(t0), t = bt.snap ? bt.t : t0; const o = layout(story()).find(o => t > o.t && t < o.t + o.d); if (!o) { toast(typeof at === 'number' ? LC.t('reel.timeline.s.split.01') : LC.t('reel.timeline.s.split.02')); return false; }
      const c = o.c, f = fps(), sp = c.speed || 1; const off = bt.snap ? t - o.t : Math.round((t - o.t) * f) / f; if (off < MIN_S - 1e-6 || o.d - off < MIN_S - 1e-6) { toast(LC.t('reel.timeline.c.split.01', { MIN_S: MIN_S + '' })); return false; }
      const cut = r4(c.in_s + off * sp); let nid = null;
      store.edit(LC.t('reel.timeline.s.split.03'), s => { const i = s.findIndex(k => k.id === c.id); if (i < 0) return; const a = s[i]; const b = clone(a); delete b.gap_s; b.id = nid = newId(s, []); b.in_s = cut; a.out_s = cut; delete b.trans_in; delete b.fade_in; delete a.fade_out; delete b.fade_in_curve; delete a.fade_out_curve; if (a.captions_auto) { const ca = a.captions_auto; a.captions_auto = ca.filter(q => q.t0 < cut).map(q => Object.assign({}, q, { t1: Math.min(q.t1, cut) })); b.captions_auto = ca.filter(q => q.t1 > cut).map(q => Object.assign({}, q, { t0: Math.max(q.t0, cut) })); if (!a.captions_auto.length) delete a.captions_auto; if (!b.captions_auto.length) delete b.captions_auto; } s.splice(i + 1, 0, b); });
      if (nid) store.select('story', nid); toast(LC.t('reel.timeline.c.split.02', { fmtTC: fmtTC(t) + '', v: (bt.snap ? LC.t('reel.timeline.s.split.04') : '') + '', MOD: MOD + '' })); return true;
    }
    /* #9-A（W11b，2026-11-17 作者）：短片補鍵，跟訪談同一套——Q 剪前段（這段開頭～播放頭，後面補位）、W 剪後段（播放頭～這段結尾）、E 最近接點移到播放頭（調整接點，總長不變）、1～9 跳到第 N 段、M 選取音軌靜音（fix87 拿掉 S 獨奏） */
    function cutAt(side) {
      if (locked('v')) { lockMsg('v'); return true; }
      const t = store.view ? store.view.t || 0 : 0, f = fps(); const L = layout(story()); const o = L.find(o => t > o.t + 1e-6 && t < o.t + o.d - 1e-6); if (!o) { toast(TL_TX.notMid); return true; }
      const c = o.c, sp = c.speed || 1, off = Math.round((t - o.t) * f) / f; const keep = side === 'head' ? o.d - off : off; if (keep < MIN_S - 1e-6) { toast(txf('keepMin', { s: MIN_S })); return true; }
      const cut = r4(c.in_s + off * sp);
      if (side === 'head') seek(o.t);   /* 先移播放頭再改：監視器在 story 事件時記下位置重載，順序反了會跳回原位 */
      store.edit(side === 'head' ? TL_TX.undoHead : TL_TX.undoTail, s => { const a = s.find(k => k.id === c.id); if (!a) return; if (side === 'head') { a.in_s = cut; delete a.trans_in; delete a.fade_in; delete a.fade_in_curve; } else { a.out_s = cut; delete a.fade_out; delete a.fade_out_curve; }
        if (a.captions_auto) { const ca = a.captions_auto.filter(q => side === 'head' ? q.t1 > cut : q.t0 < cut).map(q => Object.assign({}, q, side === 'head' ? { t0: Math.max(q.t0, cut) } : { t1: Math.min(q.t1, cut) })); if (ca.length) a.captions_auto = ca; else delete a.captions_auto; } });
      toast(txf(side === 'head' ? 'cutHead' : 'cutTail', { tc: fmtTC(side === 'head' ? off : o.d - off), mod: MOD })); return true;
    }
    function seamToPlayhead() {
      if (locked('v')) { lockMsg('v'); return true; }
      const t = store.view ? store.view.t || 0 : 0, f = fps(), L = layout(story()); if (L.length < 2) { toast(TL_TX.needTwo); return true; }
      let k = 1; for (let i = 2; i < L.length; i++) if (Math.abs(L[i].t - t) < Math.abs(L[k].t - t)) k = i;
      const oa = L[k - 1], ob = L[k], A = oa.c, B = ob.c, spA = A.speed || 1, spB = B.speed || 1; const mA = media(A.media), mdurA = mA && mA.kind !== 'image' && mA.dur ? mA.dur : A.out_s + 60;
      let df = Math.round((t - ob.t) * f); if (!df) { toast(TL_TX.atSeam); return true; }
      const hi = Math.floor(Math.min((mdurA - A.out_s) / spA, ob.d - MIN_S) * f + 1e-6), lo = -Math.floor(Math.min(oa.d - MIN_S, B.in_s / spB) * f + 1e-6); const want = df; df = Math.max(lo, Math.min(hi, df)); if (!df) { toast(TL_TX.seamStuck); return true; }
      store.edit(TL_TX.undoSeam, s => { const a = s.find(x => x.id === A.id), b = s.find(x => x.id === B.id); if (a) a.out_s = r4(A.out_s + df / f * spA); if (b) b.in_s = r4(B.in_s + df / f * spB); });
      toast(txf('seamMoved', { sign: df > 0 ? '+' : '', n: df, end: df !== want ? TL_TX.seamEnd : '', mod: MOD })); return true;
    }
    function gotoClip(n) { const L = layout(story()); const o = L[n - 1]; if (!o) { toast(txf('noClip', { n })); return true; } store.select('story', o.c.id); seek(o.t); return true; }
    function selAudioTrk() { if (selTrk) return selTrk; const k = store.sel && store.sel.kind; return k === 'voice' ? 'vo' : k === 'music' ? 'music' : null; }
    function trkKey(which) { const k = selAudioTrk(); if (!k) { toast(TL_TX.pickTrack); return true; } setTrack(k, which); req(); return true; }
    function remove(id, ripple) {
      if (!id && gapSel && !(store.sel && store.sel.kind)) return gapDelete(gapSel);   /* reelgap：選著間隙按 Delete／Shift+Delete＝刪間隙（後面往前補） */
      if (!id && kfPick && store.sel && store.sel.id === kfPick.id && (store.sel.kind === 'card' ? gIds('card').length : selIds().length) <= 1) { const D = kfDots().find(d => Math.abs(d.t - kfPick.t) < 0.04); kfPick = null; return D ? kfDelete(D) : true; }   /* kfdel：點過 ◆ 按 Delete／Shift+Delete＝只刪這個關鍵影格（同轉場、字幕句：子物件優先於整段） */
      if (!id && trSel && store.sel && store.sel.kind === 'story' && store.sel.id === trSel && selIds().length <= 1) return trDelete(trSel);   /* fx86：選著轉場塊按 Delete＝刪轉場（不是剪掉那段） */
      if (!id && selCues.length > 1 && selIds().length <= 1) { if (locked('v')) { lockMsg('v'); return true; } const L = selCues.slice(); setCues([]);   /* fix87：多句字幕一起刪（一個復原點） */
        store.edit(txf('undoDelCaps', { n: L.length }), s => { for (const c of s) { if (!Array.isArray(c.captions_auto)) continue; const ks = L.filter(z => z.id === c.id).map(z => z.k).sort((a, b) => b - a); for (const k of ks) if (c.captions_auto[k]) c.captions_auto.splice(k, 1); if (!c.captions_auto.length) delete c.captions_auto; } });
        toast(txf('grpDeleted', { n: L.length, mod: MOD })); req(); return true; }
      if (!id && selCues.length === 1) { const sc = selCues[0]; setCues([]); const c0 = story().find(k => k.id === sc.id);   /* 選著一句字幕按 Delete＝刪這句（不是剪掉整段） */
        if (c0 && c0.captions_auto && c0.captions_auto[sc.k] && selIds().length <= 1) { if (locked('v')) { lockMsg('v'); return true; } store.edit(LC.t('reel.timeline.s.remove.01'), s => { const x = s.find(k => k.id === sc.id); if (x && x.captions_auto) { x.captions_auto.splice(sc.k, 1); if (!x.captions_auto.length) delete x.captions_auto; } }); toast(LC.t('reel.timeline.c.remove.01', { MOD: MOD + '' })); req(); return true; } }
      { const gk = store.sel && (store.sel.kind === 'card' || store.sel.kind === 'voice') ? store.sel.kind : null, G = gk ? gIds(gk) : [];   /* fx86：旁白／字卡多選一起刪（一個復原點） */
        if (!id && G.length > 1) { if (gk === 'voice' && locked('vo')) { lockMsg('vo'); return true; } if (gk === 'card') { store.delCards(G); return true; } const g = new Set(G); editVoice(txf('undoDelVos', { n: G.length }), list => list.filter(x => !g.has(x.id))); store.select(null); toast(txf('grpDeleted', { n: G.length, mod: MOD })); return true; } }
      if (!id && store.sel && store.sel.kind === 'card') { store.delCards([store.sel.id]); return true; }   /* flow88 B：刪除三條路共用 */
      if (!id && store.sel && store.sel.kind === 'ov') return ovRemove([store.sel.id]);   /* A5 疊加片段 */
      if (!id && store.sel && store.sel.kind === 'voice') { const vid = store.sel.id; if (locked('vo')) { lockMsg('vo'); return true; } editVoice(LC.t('reel.timeline.s.remove.02'), list => list.filter(v => v.id !== vid)); store.select(null); toast(LC.t('reel.timeline.c.remove.02', { MOD: MOD + '' })); return true; }
      const ids = id ? [id] : selIds(); if (!ids.length) return false;
      if (locked('v')) { lockMsg('v'); return true; }
      const first = story().findIndex(c => ids.includes(c.id));
      store.edit(ripple ? TL_TX.rippleUndo : TL_TX.liftUndo, s => ripple ? rippleClips(s, ids) : liftClips(s, ids));   /* reelgap：Delete＝留下空白（後面不動）、Shift+Delete＝波紋（往前補；Premiere 預設） */
      const nx = story()[Math.min(first, story().length - 1)]; store.select(nx ? 'story' : null, nx ? nx.id : null); toast(txf(ripple ? 'rippled' : 'lifted', { n: ids.length, mod: MOD })); return true;
    }
    const capUnlink = c => { for (const q of c.captions_auto || []) { delete q.card; delete q.card_dt; } delete c.gap_s; return c; };   /* reelgap：複製／貼上／切開出來的片段不帶原本前面的空白 */   /* reelcard：複製出來的片段不共用那張字卡（字幕照常顯示） */
    function duplicate(id) {
      const ids = id ? [id] : selIds(); if (!ids.length) return false; if (locked('v')) { lockMsg('v'); return true; } const made = [];
      store.edit(ids.length > 1 ? LC.t('reel.timeline.c.duplicate.01', { length: ids.length + '' }) : LC.t('reel.timeline.s.duplicate.01'), s => { const src = s.filter(c => ids.includes(c.id)); const last = Math.max(...src.map(c => s.indexOf(c))); const cp = src.map(c => { const b = capUnlink(clone(c)); b.id = newId(s, made); made.push(b.id); return b; }); s.splice(last + 1, 0, ...cp); });
      if (made.length) selectClips(made); return true;
    }
    /* fix87 多選第二步：字卡／旁白／字幕句複製貼上——多選一起複製、⌘V 貼在播放頭、彼此相對位置不變（最早那個對齊播放頭）；一個復原點。
       字幕句貼到播放頭所在的片段（換成那段的素材秒）；跨到沒有片段的地方、或跟那段原有字幕重疊的句子不貼（吐司說幾句沒貼）。 */
    const playT = () => store.view ? store.view.t || 0 : 0;
    function xCopy(kind, cut) {
      let items;
      if (kind === 'cap') { const L = layout(story()); items = [];
        for (const z of selCues) { const o = L.find(p => p.c.id === z.id), q = o && capCues(o.c, o).find(w => w.k === z.k), raw = o && (o.c.captions_auto || [])[z.k]; if (!q || !raw) continue; const b = clone(raw); delete b.o; delete b.card; delete b.card_dt; items.push({ t0: q.t0, d: q.t1 - q.t0, raw: b }); }
        items.sort((a, b) => a.t0 - b.t0); }
      else { const ids = gIds(kind); items = (kind === 'card' ? cards() : vos()).filter(x => ids.includes(x.id)).map(clone); }
      if (!items.length) return false; const n = items.length, what = TL_TX[kind === 'card' ? 'whatCard' : kind === 'voice' ? 'whatVo' : 'whatCap'];
      xClip = { kind, items }; lastCopy = kind;
      if (cut) {
        if (kind === 'cap') { if (locked('v')) { lockMsg('v'); return true; } remove(); }
        else { if (kind === 'voice' && locked('vo')) { lockMsg('vo'); return true; } const g = new Set(items.map(x => x.id)); (kind === 'card' ? editCards : editVoice)(txf('undoCutX', { n, what }), list => list.filter(x => !g.has(x.id))); store.select(null); }
        toast(txf('cutX', { n, what, mod: MOD })); } else toast(txf('copiedX', { n, what, mod: MOD }));
      return true;
    }
    function xPaste() {
      if (!xClip) return false; const K0 = xClip.kind, t = playT(), what = TL_TX[K0 === 'card' ? 'whatCard' : K0 === 'voice' ? 'whatVo' : 'whatCap'];
      if (K0 === 'cap') return capPaste(t);
      if (K0 === 'voice' && locked('vo')) { lockMsg('vo'); return true; }
      const its = xClip.items, base = Math.min(...its.map(x => +x.start_s || 0)), made = [];
      for (let i = 0; i < its.length; i++) made.push(K0 === 'card' ? store.cardId(made) : store.voiceId ? store.voiceId(made) : 'v' + Date.now() + i);
      const nb = its.map((x, i) => { const b = clone(x); b.id = made[i]; b.start_s = r4(Math.max(0, t + (+x.start_s || 0) - base)); return b; });
      if (K0 === 'voice') {   /* 旁白：整組找一條（往下數）放得下、不蓋到原有旁白的軌；都放不下＝照原軌 */
        const busy = (tr, a, b) => vos().some(v => vtr(v) === tr && (+v.start_s || 0) < b - 1e-6 && (+v.start_s || 0) + voLen(v) > a + 1e-6);
        let sh = 0; for (let k = 0; k <= 7; k++) { if (nb.every(b => vtr(b) + k <= 7 && !busy(vtr(b) + k, b.start_s, b.start_s + voLen(b)))) { sh = k; break; } }
        for (const b of nb) { const tr = vtr(b) + sh; if (tr) b.track = tr; else delete b.track; }
        editVoice(txf('undoPasteX', { n: nb.length, what }), list => { list.push(...nb); });
      } else editCards(txf('undoPasteX', { n: nb.length, what }), list => { list.push(...nb); });
      const kind = K0 === 'card' ? 'card' : 'voice'; if (store.selectGroup) store.selectGroup(kind, made, made[0]); else store.select(kind, made[0]);
      toast(txf('pastedX', { n: nb.length, what, mod: MOD })); req(); return true;
    }
    function capPaste(t) {
      if (locked('v')) { lockMsg('v'); return true; } const its = xClip.items, base = its[0].t0, L = layout(story()), plan = []; let skip = 0;
      for (const it of its) { const T = t + it.t0 - base, o = L.find(p => T >= p.t - 1e-6 && T < p.t + p.d - 1e-6); if (!o || (o.c.caption && !(o.c.captions_auto || []).length)) { skip++; continue; }
        const sp = o.c.speed || 1, a = r4(o.c.in_s + (T - o.t) * sp), b = r4(Math.min(o.c.out_s, o.c.in_s + (T + it.d - o.t) * sp)); if (b - a < CAP_MIN - 1e-6) { skip++; continue; }
        const mine = plan.filter(z => z.id === o.c.id); if ((o.c.captions_auto || []).concat(mine.map(z => z.raw)).some(w => (+w.t0 || 0) < b - 1e-6 && (+w.t1 || 0) > a + 1e-6)) { skip++; continue; }
        plan.push({ id: o.c.id, raw: Object.assign(clone(it.raw), { t0: a, t1: b }) }); }
      if (!plan.length) { toast(txf('capNoPaste', { n: its.length })); return true; }
      store.edit(txf('undoPasteX', { n: plan.length, what: TL_TX.whatCap }), s => { for (const c of s) { const add = plan.filter(z => z.id === c.id).map(z => clone(z.raw)); if (!add.length) continue; c.captions_auto = (c.captions_auto || []).concat(add).sort((x, y) => (+x.t0 || 0) - (+y.t0 || 0)); } });
      const sel = []; for (const z of plan) { const c = story().find(x => x.id === z.id), k = c && (c.captions_auto || []).findIndex(w => Math.abs((+w.t0 || 0) - z.raw.t0) < 1e-6 && w.text === z.raw.text); if (k >= 0) sel.push({ id: z.id, k }); }
      if (sel.length && !(store.sel && store.sel.kind === 'story' && store.sel.id === sel[0].id)) store.select('story', sel[0].id); setCues(sel, sel[0] || null);
      toast(txf('pastedX', { n: plan.length, what: TL_TX.whatCap, mod: MOD }) + (skip ? txf('capSkip', { n: skip }) : '')); return true;
    }
    function copy() { if (selCues.length && selIds().length <= 1) return xCopy('cap', false); if (store.sel && (store.sel.kind === 'card' || store.sel.kind === 'voice')) return xCopy(store.sel.kind, false);   /* fix87：字幕句／字卡／旁白（含多選） */ const ids = selIds(); if (!ids.length) return false; lastCopy = 'clip'; clipboard = story().filter(c => ids.includes(c.id)).map(clone); toast(LC.t('reel.timeline.c.copy.01', { length: clipboard.length + '', MOD: MOD + '', v: (MAC ? '⌥⌘V' : 'Ctrl+Alt+V') + '' })); return true; }
    function cut() {   /* ⌘X 剪下片段＝拷貝到片段剪貼簿＋刪除（一個復原點；跟 ⌘C／⌘V 同一剪貼簿） */
      if (selCues.length || (store.sel && (store.sel.kind === 'card' || store.sel.kind === 'voice')) || (trSel && store.sel && store.sel.kind === 'story' && store.sel.id === trSel)) { if (!copy()) return false; return remove(); }
      const ids = selIds(); if (!ids.length) return false; if (locked('v')) { lockMsg('v'); return true; }
      lastCopy = 'clip'; clipboard = story().filter(c => ids.includes(c.id)).map(clone);
      const first = story().findIndex(c => ids.includes(c.id));
      store.edit(txf('undoCutClips', { n: ids.length }), s => liftClips(s, ids));   /* reelgap：⌘X＝拷貝＋刪除留空（同 Premiere） */
      const nx = story()[Math.min(first, story().length - 1)]; store.select(nx ? 'story' : null, nx ? nx.id : null);
      toast(txf('cutClips', { n: ids.length, mod: MOD })); return true;
    }
    function paste() {
      if (xClip && (lastCopy === xClip.kind || !clipboard)) return xPaste();
      if (!clipboard || !clipboard.length) { toast(LC.t('reel.timeline.c.paste.01', { MOD: MOD + '' })); return true; } if (locked('v')) { lockMsg('v'); return true; }
      const at = insIndexAt(store.view ? store.view.t || 0 : 0); const made = [];
      store.edit(LC.t('reel.timeline.c.paste.02', { length: clipboard.length + '' }), s => { const cp = clipboard.map(c => { const b = capUnlink(clone(c)); b.id = newId(s, made); made.push(b.id); return b; }); s.splice(Math.min(at, s.length), 0, ...cp); });
      selectClips(made); toast(LC.t('reel.timeline.c.paste.03', { length: made.length + '', MOD: MOD + '' })); return true;
    }
    function pasteAttrs() {
      if (!clipboard || !clipboard.length) { toast(LC.t('reel.timeline.c.pasteAttrs.01', { MOD: MOD + '' })); return true; } const ids = selIds(); if (!ids.length) { toast(LC.t('reel.timeline.s.pasteAttrs.01')); return true; } if (locked('v')) { lockMsg('v'); return true; }
      const src = clipboard[0];
      store.edit(LC.t('reel.timeline.c.pasteAttrs.02', { length: ids.length + '' }), s => { for (const c of s) { if (!ids.includes(c.id)) continue; for (const k of ATTRS) { if (src[k] === undefined) delete c[k]; else c[k] = clone(src[k]); } if (!c.speed) c.speed = 1; } });
      toast(LC.t('reel.timeline.c.pasteAttrs.03', { length: ids.length + '', MOD: MOD + '' })); return true;
    }
    function setMute(v) { const ids = selIds(); if (!ids.length) return; if (locked('v')) { lockMsg('v'); return; } store.edit(v ? LC.t('reel.timeline.c.setMute.01', { length: ids.length + '' }) : LC.t('reel.timeline.c.setMute.02', { length: ids.length + '' }), s => { for (const c of s) if (ids.includes(c.id)) c.mute = v; }); }
    function setSrc(v) { const ids = selIds().filter(id => { const c = story().find(k => k.id === id); const m = c && media(c.media); return m && m.cam_offset != null; }); if (!ids.length) return; store.edit(v === 'clip' ? LC.t('reel.timeline.c.setSrc.01', { length: ids.length + '' }) : LC.t('reel.timeline.c.setSrc.02', { length: ids.length + '' }), s => { for (const c of s) if (ids.includes(c.id)) { if (v === 'clip') c.audio_src = 'clip'; else delete c.audio_src; } }); }
    /* fx3 #24 右鍵「淡入 ▸／淡出 ▸」：選一種曲線＝沒有淡入（淡出）就加一段 FADE_DEF 秒、有就只換曲線；最後一項移除。對象＝選到的片段（多選整批）或一條音樂；一次一個復原點 */
    const FADE_DEF = 0.5;
    function fadeTargets(tg) { return tg.k === 'music' ? mus().filter(a => a.id === tg.id) : story().filter(c => tg.ids.includes(c.id)); }
    function fadeCur(tg, x, side) {   /* → {len, cv}：這段目前的淡入（淡出）長度與曲線（音樂沒設＝舊預設，照樣算有） */
      const k = side === 'in' ? 'fade_in' : 'fade_out', len = tg.k === 'music' ? musFade(x)[side === 'in' ? 'fi' : 'fo'] : +x[k] || 0; return { len, cv: FADE_CV.includes(x[k + '_curve']) ? x[k + '_curve'] : 'tri' }; }
    function fadeApply(tg, side, cv) {   /* cv＝null：移除 */
      const k = side === 'in' ? 'fade_in' : 'fade_out', ko = side === 'in' ? 'fade_out' : 'fade_in', xs = fadeTargets(tg); if (!xs.length) return;
      const add = cv && xs.some(x => !(fadeCur(tg, x, side).len > 0)), lab = !cv ? TL_TX[side === 'in' ? 'fadeRmIn' : 'fadeRmOut'] : add ? TL_TX[side === 'in' ? 'undoFadeIn' : 'undoFadeOut'] : TL_TX[side === 'in' ? 'undoCvIn' : 'undoCvOut'];
      const fix = (y, d, other) => { if (!cv) { if (tg.k === 'music') y[k] = 0; else delete y[k]; delete y[k + '_curve']; return; }
        if (!(fadeCur(tg, y, side).len > 0)) y[k] = Math.max(0.1, Math.round(Math.min(FADE_DEF, d / 2, Math.max(0.1, d - other)) * 10) / 10);
        else if (tg.k === 'music' && y[k] == null) y[k] = fadeCur(tg, y, side).len;   /* 音樂沒存過＝把舊預設寫實，換曲線時長度不變 */
        if (cv === 'tri') delete y[k + '_curve']; else y[k + '_curve'] = cv; };
      if (tg.k === 'music') { const a = xs[0], d = musLen(a); editMusic(lab, mu => { const y = mu.find(q => q.id === a.id); if (y) fix(y, d, fadeCur(tg, y, side === 'in' ? 'out' : 'in').len); }); }
      else { if (locked('v')) { lockMsg('v'); return; } const ids = new Set(xs.map(x => x.id)); store.edit(lab, st => { for (const y of st) if (ids.has(y.id)) fix(y, lenOf(y), +y[ko] || 0); }); }
      req(); }
    function fadeMenu(mx, my, tg, side, back) {
      const xs = fadeTargets(tg), cur = xs.map(x => fadeCur(tg, x, side)), has = cur.some(q => q.len > 0), one = has && cur.every(q => q.len > 0 && q.cv === cur[0].cv) ? cur[0].cv : null;
      const items = FADE_CV.map(cv => ({ label: TL_TX['cv_' + cv], title: TL_TX['cvTip_' + cv], icon: fadeIco(cv, side), checked: one === cv, act: 'fade.' + side + '.' + cv, disabled: tg.k !== 'music' && locked('v'), run: () => fadeApply(tg, side, cv) }));
      items.push('-', { label: TL_TX[side === 'in' ? 'fadeRmIn' : 'fadeRmOut'], act: 'fade.' + side + '.off', disabled: !has || (tg.k !== 'music' && locked('v')), run: () => fadeApply(tg, side, null) });
      openMenu(mx, my, items, TL_TX[side === 'in' ? 'fadeHdIn' : 'fadeHdOut'], back);
    }
    function fadeIco(cv, side) {   /* 子選單前面的小曲線（16px SVG，跟緩動選單同樣式） */
      const P = []; for (let n = 0; n <= 12; n++) { const x = n / 12, k = fadeK(cv, side === 'in' ? x : 1 - x); P.push((2 + x * 12).toFixed(1) + ' ' + (13.5 - k * 11).toFixed(1)); }
      return '<svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M' + P.join(' L') + '"/></svg>'; }
    const fadeItems = (mx, my, tg, back, dis) => [{ label: TL_TX.mFadeIn, kbd: '▸', title: TL_TX.mFadeTipIn, act: 'fadein', sub: 1, disabled: dis, run: () => fadeMenu(mx, my, tg, 'in', back) }, { label: TL_TX.mFadeOut, kbd: '▸', title: TL_TX.mFadeTipOut, act: 'fadeout', sub: 1, disabled: dis, run: () => fadeMenu(mx, my, tg, 'out', back) }];
    function mark(side) {
      const c = selClip(); if (!c) { toast(LC.t('reel.timeline.s.mark.01')); return false; } if (locked('v')) { lockMsg('v'); return false; }
      const t = store.view ? store.view.t || 0 : 0; const o = layout(story()).find(o => o.c.id === c.id); if (!o) return false;
      if (t < o.t - 1e-6 || t > o.t + o.d + 1e-6) { toast(LC.t('reel.timeline.s.mark.02')); return false; }
      const sp = c.speed || 1, f = fps(); const src = r4(c.in_s + Math.round((t - o.t) * f) / f * sp);
      if (side === 'in' ? (c.out_s - src) / sp < MIN_S - 1e-6 : (src - c.in_s) / sp < MIN_S - 1e-6) { toast(LC.t('reel.timeline.c.mark.01', { MIN_S: MIN_S + '' })); return false; }
      store.edit(side === 'in' ? LC.t('reel.timeline.s.mark.03') : LC.t('reel.timeline.s.mark.04'), s => { const k = s.find(x => x.id === c.id); if (k) k[side === 'in' ? 'in_s' : 'out_s'] = src; });
      if (side === 'in') seek(o.t); return true;
    }
    /* ---- 輸出範圍（入點／出點，I／O）：Premiere 的入出點。範圍外的不輸出；尺規上看得到、兩端可拖、雙擊端點或 清除入出點鍵 清掉 ---- */
    const rngCur = () => drag && drag.kind === 'rng' && drag.cur ? drag.cur : (store.range ? store.range() : null);
    const rngEnds = () => { const R = rngCur(); if (!R) return null; const tt = total(), cl = v => v == null ? null : Math.max(0, Math.min(tt, v)); return { a: cl(R.in_s), b: cl(R.out_s) }; };
    function rngSet(side) {
      const t = r4(Math.max(0, Math.min(total(), store.view ? store.view.t || 0 : 0))), R = store.range() || { in_s: null, out_s: null };
      let a = R.in_s, b = R.out_s; if (side === 'in') { a = t; if (b != null && b <= a) b = null; } else { b = t; if (a != null && a >= b) a = null; }   /* 設到另一邊的另一側＝丟掉另一邊（同 Premiere） */
      store.setRange(a, b); toast(LC.t(side === 'in' ? 'reel.timeline.c.rng.setIn' : 'reel.timeline.c.rng.setOut', { tc: fmtTC(t) + '' })); req(); return true;
    }
    /* ---- reelgap（2026-12-05 作者，照 Premiere）：片段前面可以留空（gap_s；第一段＝開頭留空）。拖片段＝覆寫（蓋掉落點底下、不推擠，原位置留空）、
       ⌘（Ctrl）＋拖＝插入（落點之後往後推、落在片段中間先切開）、Delete＝留空、Shift+Delete＝波紋、點 V1 空白＝選間隙 → Delete 刪間隙（後面往前補）。
       編輯都在絕對時間上做（store.layoutOf 算起點 → 改 → store.placeAbs 換回 gap_s），沒動到的片段不會移位 ---- */
    let gapSel = null;   /* 選取的間隙＝它後面那段的 id */
    function gapKeep(list, d) {   /* 拖邊緣（旁邊是空白）：長度變多少，那段空白就反向變多少（最少 0，超過才推後面），其他片段不動 */
      if (!d || !d.gk || !d.cur) return list; const sp = (list.find(c => c.id === d.id) || {}).speed || 1, i = list.findIndex(c => c.id === d.id); if (i < 0) return list;
      const dl = d.side === 'out' ? (d.cur.out_s - d.orig.out_s) / sp : (d.orig.in_s - d.cur.in_s) / sp, j = d.side === 'out' ? i + 1 : i; const g = list[j]; if (!g) return list;
      const ng = r4(Math.max(0, store.gapOf(g) - dl)); const out = list.slice(); out[j] = Object.assign({}, g); if (ng > 1e-4) out[j].gap_s = ng; else delete out[j].gap_s; return out;
    }
    function gapAt(t) { for (const o of layout(story())) if (o.g > 0 && t >= o.t - o.g - 1e-6 && t < o.t) return o; return null; }
    function placeClips(s, ids, T, mode) {
      const L = store.layoutOf(s, lenOf), f = fps(), mv = L.filter(o => ids.includes(o.c.id)); if (!mv.length) return s;
      const base = mv[0].t, span = mv[mv.length - 1].t + mv[mv.length - 1].d - base, taken = []; T = Math.max(0, r4(T));
      if (mode !== 'insert' && Math.abs(T - base) < 1e-6) return s;
      const piece = (o, a, b, fresh) => {   /* o 只留 [a, b)（時間軸秒）；fresh＝另做一份（新 id；切成兩段的後半） */
        if (b - a < 1 / f - 1e-6) return null;
        const sp = o.src.speed || 1, c = fresh ? capUnlink(clone(o.src)) : o.c, hd = a - o.t, tl = o.t + o.d - b;
        if (fresh) { c.id = newId(s, taken); taken.push(c.id); }
        if (hd > 1e-6) { c.in_s = r4(o.src.in_s + hd * sp); delete c.trans_in; delete c.fade_in; delete c.fade_in_curve; }
        if (tl > 1e-6) { c.out_s = r4(o.src.out_s - tl * sp); delete c.fade_out; delete c.fade_out_curve; }
        if (Array.isArray(c.captions_auto)) { const ca = c.captions_auto.filter(q => q.t1 > c.in_s && q.t0 < c.out_s).map(q => Object.assign({}, q, { t0: Math.max(q.t0, c.in_s), t1: Math.min(q.t1, c.out_s) })); if (ca.length) c.captions_auto = ca; else delete c.captions_auto; }
        return { c, src: clone(c), t: a, d: b - a };
      };
      let rest = L.filter(o => !ids.includes(o.c.id)).map(o => ({ c: o.c, src: clone(o.c), t: o.t, d: o.d }));
      if (mode === 'insert') {
        const out = []; for (const o of rest) { const e = o.t + o.d; if (o.t < T - 1e-6 && e > T + 1e-6) { const p1 = piece(o, o.t, T, false), p2 = piece(o, T, e, !!p1); out.push(p1, p2); } else out.push(o); }
        rest = out.filter(Boolean).map(o => o.t >= T - 1e-6 ? Object.assign(o, { t: o.t + span }) : o);
      } else for (const m of mv) {
        const a = T + (m.t - base), b = a + m.d, out = [];
        for (const o of rest) { const e = o.t + o.d; if (e <= a + 1e-6 || o.t >= b - 1e-6) { out.push(o); continue; }
          const p1 = o.t < a - 1e-6 ? piece(o, o.t, a, false) : null, p2 = e > b + 1e-6 ? piece(o, b, e, !!p1) : null; out.push(p1, p2); }
        rest = out.filter(Boolean);
      }
      for (const m of mv) { delete m.c.trans_in; }   /* 搬走的片段原本的接點不在了（同 Premiere：轉場留在原處＝刪掉） */
      const all = rest.concat(mv.map(m => ({ c: m.c, t: T + (m.t - base), mv: 1 }))); all.sort((x, y) => x.t - y.t || (x.mv || 0) - (y.mv || 0));
      return store.placeAbs(all.map(x => x.c), (c, i) => all[i].t, lenOf);
    }
    function liftClips(s, ids) { const keep = store.layoutOf(s, lenOf).filter(o => !ids.includes(o.c.id)); return store.placeAbs(keep.map(o => o.c), (c, i) => keep[i].t, lenOf); }   /* 刪除＝留下空白：其他片段起點不變 */
    function rippleClips(s, ids) { const out = []; let carry = 0; for (const c of s) { if (ids.includes(c.id)) { carry += store.gapOf(c); continue; } if (carry) { c.gap_s = r4(store.gapOf(c) + carry); carry = 0; } out.push(c); } return out; }   /* 波紋刪除：只收掉片段本身的長度，前面的空白留著（同 Premiere） */
    function gapDelete(id) {
      if (locked('v')) { lockMsg('v'); return true; } const o = layout(story()).find(q => q.c.id === id); gapSel = null; if (!o || !(o.g > 0)) { req(); return false; }
      store.edit(TL_TX.gapUndo, s => { const c = s.find(k => k.id === id); if (c) delete c.gap_s; }); toast(txf('gapDeleted', { tc: fmtTC(o.g), mod: MOD })); req(); return true;
    }
    function rngClear(side) {
      const R = store.range(); if (!R) { toast(LC.t('reel.timeline.s.rng.none')); return true; }
      if (side) store.setRange(side === 'in' ? null : R.in_s, side === 'out' ? null : R.out_s, LC.t('reel.timeline.s.rng.undoClear')); else store.setRange(null, null, LC.t('reel.timeline.s.rng.undoClear'));
      toast(LC.t('reel.timeline.s.rng.cleared')); req(); return true;
    }
    function nudge(d) {
      const c = selClip(); if (!c) return false; if (locked('v')) { lockMsg('v'); return false; } const i = story().indexOf(c), j = i + d; if (j < 0 || j >= story().length) return false;
      store.edit(d < 0 ? LC.t('reel.timeline.s.nudge.01') : LC.t('reel.timeline.s.nudge.02'), s => { const a = s.findIndex(x => x.id === c.id); if (a < 0) return; const [x] = s.splice(a, 1); s.splice(Math.max(0, Math.min(s.length, a + d)), 0, x); }); return true;
    }
    function zoom(k) { navT = performance.now(); window.TLSHARED.zoomAround(view, k, { t: store.view ? store.view.t || 0 : 0, left: L0, right: cv.clientWidth - PAD, clamp: clampView }); req(); }   /* 以播放頭為中心（跟訪談 zoomKey 同一份：播放頭不在畫面內就移到中間） */

    /* ---------- 右鍵選單 ---------- */
    function closeMenu() { if (!menu.hidden) { menu.hidden = true; menu.replaceChildren(); } }
    let menuBack = null;   /* fx3：子選單（淡入 ▸／淡出 ▸）按 ← 回上一層 */
    function openMenu(px, py, items, head, back) {   /* 選單元件跟訪談共用（tlshared.js menuItems／placeMenu）；只放在時間軸範圍內；back＝子選單的上一層（← 回去） */
      menuBack = back || null;
      const list = (head ? [{ head }] : []).concat(items.map(it => it === '-' ? 'sep' : it));
      window.TLSHARED.menuItems(menu, list, closeMenu, () => { req(); if (menu.hidden) cv.focus(); });   /* 子選單：點了父項會再開一層，焦點留在選單裡 */
      const cr = cv.getBoundingClientRect(); window.TLSHARED.placeMenu(menu, cr.left + px, cr.top + py, { within: root.getBoundingClientRect() });
      const f = menu.querySelector('button:not(:disabled)'); if (f) f.focus();
    }
    menu.addEventListener('keydown', ev => { const bs = [...menu.querySelectorAll('button:not(:disabled)')]; const i = bs.indexOf(document.activeElement);
      if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); closeMenu(); cv.focus(); }
      else if (ev.key === 'ArrowRight' && document.activeElement && /^(fadein|fadeout)$/.test(document.activeElement.dataset.act || '')) { ev.preventDefault(); ev.stopPropagation(); document.activeElement.click(); }
      else if (ev.key === 'ArrowLeft' && menuBack) { ev.preventDefault(); ev.stopPropagation(); menuBack(); } else if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') { ev.preventDefault(); ev.stopPropagation(); const n = bs[(i + (ev.key === 'ArrowDown' ? 1 : -1) + bs.length) % bs.length]; if (n) n.focus(); } else ev.stopPropagation(); });
    document.addEventListener('mousedown', ev => { if (!menu.hidden && !menu.contains(ev.target)) closeMenu(); }, true);
    cv.addEventListener('contextmenu', ev => {
      ev.preventDefault(); if (slip) slipEnd(); const [mx, my] = evXY(ev); const h = hit(mx, my); const K = MOD;
      if (h.zone === 'trblk') { trOpen(h.id); openMenu(mx, my, [{ label: TL_TX.trSet, act: 'trset', run: () => trOpen(h.id) }, '-', { label: TL_TX.trDel, kbd: 'Delete', act: 'trdel', disabled: locked('v'), run: () => trDelete(h.id) }], txf('undoTr', { name: trName(h.sp.ty) })); return; }   /* fx86 */
      if (h.zone === 'head' && h.row) { const r = h.row; const items = [];
        if (r.trk) { const t = TRK()[r.trk] || {}; items.push({ label: t.solo ? LC.t('reel.timeline.s.solo.06') : LC.t('reel.timeline.s.solo.05'), kbd: kb1('solo'), act: 'solo', title: LC.t('reel.timeline.c.solo.01', { nm: trkName(r.trk) + '' }), run: () => setTrack(r.trk, 'solo') }, { label: LC.t('reel.timeline.s.solo.07'), act: 'soloclr', disabled: !anySolo(), run: () => soloClear() },
          { label: t.mute ? LC.t('reel.timeline.s.mount.21') : LC.t('reel.timeline.s.mount.22'), act: 'mute', run: () => setTrack(r.trk, 'mute') },
          { label: hideAuto ? LC.t('reel.timeline.s.toggleHide.01') : LC.t('reel.timeline.s.mount.23'), kbd: kb1('hide'), act: 'hide', title: LC.t('reel.timeline.s.mount.24'), run: () => toggleHide() }); }
        if (r.kind === 'spk') { const k = r.trk, g = +(TRK()[k] || {}).gain_db || 0; items.push('-', { head: LC.t('reel.timeline.spk.gainHead', { db: dbTxt(g) }) }, { label: LC.t('reel.timeline.spk.up'), act: 'spkup', run: () => spkGain(k, 1) }, { label: LC.t('reel.timeline.spk.down'), act: 'spkdown', run: () => spkGain(k, -1) }, { label: LC.t('reel.timeline.spk.zero'), act: 'spkzero', disabled: !g, run: () => spkGain(k, null) }); }   /* H2c：分軌音量 */
        if (r.lock) items.push({ label: locked(r.lock) ? LC.t('reel.timeline.s.mount.25') : LC.t('reel.timeline.s.mount.26'), act: 'lock', run: () => toggleLock(r.lock) });
        if (r.kind === 'vo') items.push('-', { label: LC.t('reel.timeline.s.mount.27'), act: 'recvo', run: () => { if (window.REEL && window.REEL.setDrawer) window.REEL.setDrawer('voice', true); } });   /* W6（#4）：旁白不再「加入檔案」，改開左欄旁白錄音（拖音檔到旁白軌照舊可以） */
        if (r.kind === 'mus') items.push('-', { label: LC.t('reel.timeline.s.mount.28'), act: 'addmus', run: () => store.addMusic && store.addMusic() });
        items.push('-', { label: TL_TX.trkGrow, title: TL_TX.trkGrowTip, checked: GROW.on, act: 'trkgrow', run: () => toggleGrow() });   /* fx3 #21 開關 */
        openMenu(mx, my, items, (r.label ? r.label + ' ' : '') + r.name); return; }
      if (h.zone === 'clip' && h.row && h.row.kind === 'cap') { const o = layout(story())[h.i], hc = o && capHit(o, tOf(mx)), q = hc && hc.q;
        if (q && q.k >= 0) { const inG = selCues.length > 1 && selCues.some(z => z.id === o.c.id && z.k === q.k); if (!inG) { store.select('story', o.c.id); setCues([{ id: o.c.id, k: q.k }], { id: o.c.id, k: q.k }); } else setCues(selCues.slice());   /* fix87：右鍵點在已選的一組裡＝保留多選 */
          const hL = inG ? selCues.slice() : [{ id: o.c.id, k: q.k }], hAll = capAllHidden(hL);
          openMenu(mx, my, [{ label: hL.length > 1 ? LC.t(hAll ? 'reel.cap.unhideN' : 'reel.cap.hideN', { n: hL.length + '' }) : LC.t(hAll ? 'reel.cap.unhide' : 'reel.cap.hide'), kbd: kb1('capHide'), act: 'capq.hide', title: LC.t('reel.cap.hideTip'), disabled: locked('v'), run: () => { if (!inG) setCues(hL, hL[0]); capSetHidden(hL, !hAll); } }, ...capCardItems(hL, () => { if (!inG) setCues(hL, hL[0]); }), '-', { label: LC.t('reel.timeline.s.mount.29'), act: 'capq.text', title: LC.t('reel.timeline.s.mount.30'), run: () => capEditText(o.c.id, q.k) }, { label: TL_TX.copy, kbd: K + 'C', act: 'capq.copy', run: () => { if (!inG) setCues([{ id: o.c.id, k: q.k }]); xCopy('cap', false); } }, { label: TL_TX.paste, title: TL_TX.pasteAtHead, kbd: K + 'V', act: 'capq.paste', disabled: !xClip || xClip.kind !== 'cap' || locked('v'), run: () => xPaste() }, '-', { label: inG ? txf('delCapsN', { n: selCues.length }) : LC.t('reel.timeline.s.mount.31'), kbd: 'Delete', act: 'capq.del', disabled: locked('v'), run: () => { if (!inG) setCues([{ id: o.c.id, k: q.k }]); remove(); } }, '-',
            { label: LC.t('reel.timeline.s.mount.32'), act: 'capq.reset1', title: q.tm ? LC.t('reel.timeline.s.mount.33') : LC.t('reel.timeline.s.capReset.02'), disabled: !q.tm || locked('v'), run: () => capReset(o.c.id, q.k) },
            { label: LC.t('reel.timeline.s.mount.34'), act: 'capq.resetAll', disabled: !(o.c.captions_auto || []).some(z => Array.isArray(z.o)) || locked('v'), run: () => capReset(o.c.id, null) }], LC.t('reel.timeline.c.mount.07', { v: (q.text.length > 14 ? q.text.slice(0, 14) + '…' : q.text) + '' })); return; } }
      if (h.zone === 'kf') { const D = h.dot; kfPick = { id: D.id, t: D.t }; req(); const ez = kfEaseOf(D);
        openMenu(mx, my, [{ head: LC.t('reel.timeline.s.mount.35') }, ...window.TLSHARED.PROP.easeItems(ez, e => kfEase(D, e)), '-', { label: LC.t('reel.timeline.s.mount.36'), act: 'kfseek', run: () => seek(D.base + D.t) }, { label: LC.t('reel.timeline.s.kfDelete.01'), act: 'kfdel', run: () => kfDelete(D) }], LC.t('reel.timeline.c.mount.08', { join: D.props.map(k => (window.TLSHARED.KF.prop(D.kind, k) || {}).name || k).join(LC.t('reel.x.tl.007')) + '' })); return; }
      if (h.zone === 'card') { const gN = gSel('card', h.id) ? gIds('card').length : 1; if (gN <= 1) store.select('card', h.id); const c = cards().find(x => x.id === h.id);   /* fix87：右鍵點在已選的一組裡＝保留多選 */
        openMenu(mx, my, [{ label: LC.t('reel.timeline.s.mount.37'), act: 'cardcut', run: () => xCopy('card', true) }, { label: LC.t('reel.timeline.s.mount.38'), kbd: K + 'C', act: 'cardcopy', run: () => xCopy('card', false) }, { label: TL_TX.paste, title: TL_TX.pasteAtHead, kbd: K + 'V', act: 'cardpaste', disabled: !xClip || xClip.kind !== 'card', run: () => xPaste() }, '-',
          { label: LC.t('reel.timeline.s.mount.39'), act: 'cardseek', run: () => seek(c ? c.start_s || 0 : 0) }, ...((gN > 1 ? gIds('card') : [h.id]).some(id => store.capLinked && store.capLinked(id)) ? [{ label: LC.t('reel.capcard.backAct'), title: LC.t('reel.capcard.backTip'), act: 'cardback', run: () => store.capFromCard(gN > 1 ? gIds('card') : [h.id]) }] : []), { label: gN > 1 ? txf('delCardsN', { n: gN }) : LC.t('reel.timeline.s.mount.40'), kbd: 'Delete', act: 'carddel', run: () => remove() }], gN > 1 ? txf('grpHead', { n: gN, what: TL_TX.whatCard }) : LC.t('reel.timeline.c.mount.09', { v: (c ? String(c.text || '').replace(/\n/g, ' ').slice(0, 14) : '') + '' })); return; }
      if (h.zone === 'ov') { store.select('ov', h.id); const x = ovItems().find(q => q.id === h.id); if (!x) return; const lk = ovT(x.track).locked;
        openMenu(mx, my, [{ label: LC.t('reel.timeline.ctx.aud'), title: LC.t('reel.timeline.ctx.audTip'), act: 'inspvol', run: () => ovAudOpen() }, '-', { label: x.mute ? TL_TX.ovUnmute : TL_TX.ovMute, act: 'ovmute', disabled: lk, run: () => ovMute(h.id) }, { label: LC.t('reel.timeline.s.mount.39'), act: 'ovseek', run: () => seek(x.start_s || 0) }, '-', { label: TL_TX.ovDel, kbd: 'Delete', act: 'ovdel', disabled: lk, run: () => ovRemove([h.id]) }], txf('ovHead', { name: ovName(x) })); return; }
      if (h.zone === 'vo') { const gN = gSel('voice', h.id) ? gIds('voice').length : 1; if (gN <= 1) store.select('voice', h.id); const v = vos().find(x => x.id === h.id);   /* fix87：右鍵點在已選的一組裡＝保留多選；加剪下／複製／貼上 */
        openMenu(mx, my, [{ label: LC.t('reel.timeline.s.mount.37'), act: 'vocut', disabled: locked('vo'), run: () => xCopy('voice', true) }, { label: LC.t('reel.timeline.s.mount.38'), kbd: K + 'C', act: 'vocopy', run: () => xCopy('voice', false) }, { label: TL_TX.paste, title: TL_TX.pasteAtHead, kbd: K + 'V', act: 'vopaste', disabled: !xClip || xClip.kind !== 'voice' || locked('vo'), run: () => xPaste() }, '-', inspAud('voice'), '-', { label: v && v.mute ? LC.t('reel.timeline.s.mount.21') : LC.t('reel.timeline.s.mount.41'), act: 'vomute', run: () => editVoice(LC.t('reel.timeline.s.run.01'), list => { const x = list.find(k => k.id === h.id); if (x) x.mute = !x.mute; }) },
          { label: LC.t('reel.timeline.s.mount.39'), act: 'voseek', run: () => seek(v.start_s || 0) }, '-', { label: gN > 1 ? txf('delVosN', { n: gN }) : LC.t('reel.timeline.s.remove.02'), kbd: 'Delete', act: 'vodel', disabled: locked('vo'), run: () => remove() }], gN > 1 ? txf('grpHead', { n: gN, what: TL_TX.whatVo }) : LC.t('reel.timeline.c.mount.10', { v: (v ? v.name : '') + '' })); return; }
      if (h.zone === 'music') { store.select('music', h.id); const a = mus().find(x => x.id === h.id);
        const mItems = () => [inspAud('music'), '-', { label: a && a.mute ? LC.t('reel.timeline.s.mount.21') : LC.t('reel.timeline.s.mItems.01'), act: 'musmute', run: () => editMusic(LC.t('reel.timeline.s.mount.05'), mu => { const x = mu.find(k => k.id === h.id); if (x) x.mute = !x.mute; }) }, '-', ...fadeItems(mx, my, { k: 'music', id: h.id }, mBack, locked('music')), '-', { label: LC.t('reel.timeline.s.mItems.02'), act: 'fit', run: () => fitToBeats() }];
        const mBack = () => openMenu(mx, my, mItems(), LC.t('reel.timeline.c.mBack.01', { v: (a ? a.name : '') + '' })); mBack(); return; }
      if (h.zone === 'clip') {
        if (!selIds().includes(h.id)) store.select('story', h.id);
        const ids = selIds(), n = ids.length; const cs = story().filter(c => ids.includes(c.id)); const allMute = cs.every(c => c.mute); const cam = cs.some(c => { const m = media(c.media); return m && m.cam_offset != null; }); const useMain = cs.some(c => srcOf(c) === 'main');
        /* 右鍵選單順序（2026-11-07 作者，兩個面板一致）：通用項（切開→剪掉→復原→重做）→ 內容特化項 → 全選（最後） */
        const pt = store.view ? store.view.t || 0 : 0, oc = layout(story()).find(o => o.c.id === h.id), inClip = !!oc && pt > oc.t + 0.5 / fps() && pt < oc.t + oc.d - 0.5 / fps();
        const items = [
          { label: inClip ? LC.t('reel.timeline.s.mount.42') : LC.t('reel.timeline.s.mount.43'), kbd: kb1('toolRazor') + LC.t('reel.x.tl.018') + kb1('split'), act: 'split', disabled: n > 1 || locked('v'), title: inClip ? LC.t('reel.timeline.s.mount.44') : LC.t('reel.timeline.s.mount.45'), run: () => split(inClip ? pt : tOf(mx)) },
          { label: n > 1 ? LC.t('reel.timeline.c.mount.11', { n: n + '' }) : LC.t('reel.timeline.s.mount.46'), kbd: kb1('del'), act: 'delete', disabled: locked('v'), run: () => remove() },
          { label: LC.t('reel.timeline.s.mount.47'), kbd: kb1('undo'), act: 'undo', disabled: !(store.canUndo && store.canUndo()), run: () => store.undo() },
          { label: LC.t('reel.timeline.s.mount.48'), kbd: kb1('redo'), act: 'redo', disabled: !(store.canRedo && store.canRedo()), run: () => store.redo() }, { label: TL_TX.rippleDel, kbd: kb1('rippleDel'), act: 'rippledel', disabled: locked('v'), run: () => remove(null, true) }, '-',
          inspAud('story'), { label: LC.t('reel.timeline.ctx.col'), title: LC.t('reel.timeline.ctx.colTip'), act: 'inspcol', run: () => inspOpen('story', 'color') }, '-', ...capClipItems(cs),   /* ctxmenu U4：放在重做後面＝選單被時間軸高度限制時也看得到（原本在倒數第 2、3 項要捲） */
          { label: TL_TX.slip, kbd: LC.t('reel.timeline.s.mount.49'), act: 'slip', disabled: n > 1 || locked('v') || !slipMdur(cs[0]), title: TL_TX.slipTip, run: () => slipEnter(h.id) },
          { label: n > 1 ? LC.t('reel.timeline.c.mount.12', { n: n + '' }) : LC.t('reel.timeline.s.mount.50'), kbd: K + 'D', act: 'dup', disabled: locked('v'), run: () => duplicate() }, '-',
          { label: LC.t('reel.timeline.s.mount.51'), kbd: K + 'C', act: 'copy', run: () => copy() },
          { label: TL_TX.paste, title: TL_TX.pasteAtCut, kbd: K + 'V', act: 'paste', disabled: !clipboard || locked('v'), run: () => paste() },
          { label: n > 1 ? txf('pasteAttrsN', { n }) : TL_TX.pasteAttrs, kbd: MAC ? '⌥⌘V' : 'Ctrl+Alt+V', act: 'pasteattrs', disabled: !clipboard || locked('v'), title: TL_TX.pasteAttrsTip, run: () => pasteAttrs() }, '-',
          { label: allMute ? LC.t('reel.timeline.s.mount.21') : LC.t('reel.timeline.s.drawMusic.03'), act: 'mute', disabled: locked('v'), run: () => setMute(!allMute) }];
        if (cam && hasMain()) items.push({ label: useMain ? TL_TX.useClip : TL_TX.useMain, act: 'asrc', disabled: locked('v'), run: () => setSrc(useMain ? 'clip' : 'main') });
        const cHead = n > 1 ? LC.t('reel.timeline.c.mount.13', { n: n + '' }) : (media(cs[0] && cs[0].media) ? base(media(cs[0].media).rel) : LC.t('reel.timeline.s.slipEnd.01')), cBack = () => openMenu(mx, my, items, cHead);
        items.push(...fadeItems(mx, my, { k: 'story', ids }, cBack, locked('v')));   /* fx3 #24：淡入 ▸／淡出 ▸（V1、A1、A2 上按右鍵都有） */
        if (camN()) { const av = cs.map(c => camAvail(c));   /* vmulti：換機位 ▸（那台沒畫面＝反灰；數字鍵同） */
          items.push({ label: LC.t('reel.cam.menu'), kbd: '▸', act: 'cam', sub: 1, title: LC.t('reel.cam.menuTip'), disabled: locked('v') || !av.some(Boolean), run: () => openMenu(mx, my, camsL().map((q, ci) => ({ label: camLb(ci), kbd: (ci + 1) + '', act: 'cam.' + ci, checked: av.every(a => a && a[ci].cur), disabled: !av.some(a => a && a[ci].ok), run: () => camSwitch(ci, ids) })), LC.t('reel.cam.menu'), cBack) }); }
        items.push('-', { label: LC.t('reel.timeline.s.mount.52'), kbd: K + 'A', act: 'selall', run: () => selectAll() });
        cBack(); return; }
      { const go = h.row && h.row.kind === 'v' ? gapAt(tOf(mx)) : null;   /* reelgap：V1 空白處右鍵＝選那段間隙＋「刪除間隙」 */
        if (go) { store.select(null); gapSel = go.c.id; req(); openMenu(mx, my, [{ label: TL_TX.gapDel, kbd: kb1('del'), act: 'gapdel', disabled: locked('v'), run: () => gapDelete(go.c.id) }, '-', { label: LC.t('reel.timeline.s.mount.47'), kbd: kb1('undo'), act: 'undo', disabled: !(store.canUndo && store.canUndo()), run: () => store.undo() }], txf('gapHead', { tc: fmtTC(go.g) })); return; } }
      openMenu(mx, my, [{ label: LC.t('reel.timeline.s.mount.47'), kbd: kb1('undo'), act: 'undo', disabled: !(store.canUndo && store.canUndo()), run: () => store.undo() }, { label: LC.t('reel.timeline.s.mount.48'), kbd: kb1('redo'), act: 'redo', disabled: !(store.canRedo && store.canRedo()), run: () => store.redo() }, '-',
        { label: TL_TX.paste, title: TL_TX.pasteAtCut, kbd: K + 'V', act: 'paste', disabled: !clipboard, run: () => paste() }, { label: LC.t('reel.timeline.s.mount.53'), kbd: '\\', act: 'fit', run: () => { fit(); req(); } }, { label: TL_TX.trkGrow, title: TL_TX.trkGrowTip, checked: GROW.on, act: 'trkgrow', run: () => toggleGrow() }, '-', { label: LC.t('reel.timeline.s.mount.52'), kbd: K + 'A', act: 'selall', run: () => selectAll() }]);
    });
    async function pickVoice(t) {
      let p; try { p = await store.call('pick', { kind: 'file', title: LC.t('reel.timeline.s.pickVoice.01'), start: D().proj || undefined, filters: [{ name: LC.t('reel.timeline.s.pickVoice.02'), extensions: ['mp3', 'wav', 'm4a', 'aac', 'aif', 'aiff', 'flac', 'ogg', 'opus', 'caf', 'mp4', 'mov'] }] }); } catch (e) { toast(LC.t('reel.timeline.c.pickVoice.01', { v: (e && e.message || e) + '' })); return; }
      if (p && p.error) { toast(LC.t('reel.timeline.c.pickVoice.02', { error: p.error + '' })); return; }
      const f = p && (p.path || (Array.isArray(p.paths) && p.paths[0])); if (f && store.addVoice) store.addVoice(f, t);
    }

    function onKey(ev) {
      if (API.keys === false || inst !== me) return; const tg = ev.target; if (tg && (/^(INPUT|TEXTAREA|SELECT)$/.test(tg.tagName) || tg.isContentEditable)) return;
      if (ev.key === 'Escape' && !menu.hidden) closeMenu();   /* 純 UI 鍵；其他快捷鍵（含 Esc 取消選取＋回選取工具）一律走 keymap.js 鍵位表（reel/shell.js，2026-11-07 作者） */
    }
    window.addEventListener('keydown', onKey);

    /* 播放頭跟隨（2026-11-04 作者，照 Premiere 翻頁） */
    const fol = { t: null, playing: false, touch: 0 };
    function follow(t) {
      const pl = !!(store.view && store.view.playing), kick = pl && !fol.playing, prev = fol.t; fol.playing = pl; fol.t = t;
      if (!pl || drag || performance.now() - fol.touch < 800) return; const W = cv.clientWidth, edge = W - PAD - 20; if (!(W > L0 + PAD)) return;
      const inV = q => q >= L0 && q <= edge, px = X(t);
      if ((px > edge && prev != null && inV(X(prev))) || (kick && !inV(px))) { view.x0 = t - (visW() / view.z) * 0.1; clampView(); }
    }
    if (store.act) { const A = { 'story.split': split, 'story.delete': () => remove(), 'story.duplicate': () => duplicate(), 'story.nudgeLeft': () => nudge(-1), 'story.nudgeRight': () => nudge(1), 'mark.in': () => mark('in'), 'mark.out': () => mark('out'), 'rng.in': () => rngSet('in'), 'rng.out': () => rngSet('out'), 'rng.clear': () => rngClear(), 'story.rippleDelete': () => remove(null, true), 'gap.delete': id => gapDelete(id || gapSel), 'gap.select': t => { const o = gapAt(t); store.select(null); gapSel = o ? o.c.id : null; req(); return !!o; }, 'story.place': (ids, T, mode) => { if (locked('v')) return false; return store.edit(TL_TX.moveUndo, s => placeClips(s, ids, T, mode)); },
      'cap.hide': (list, on) => capSetHidden(list, on), 'cap.toCard': list => store.capConvStart(list || selCues), 'cap.fromCard': list => store.capFromCard(store.capCardsOf(list || selCues)), 'cap.clearSel': () => { if (selCues.length) setCues([]); }, 'story.selectAll': () => selectAll(), 'story.copy': () => copy(), 'story.cut': () => cut(), 'story.paste': () => paste(), 'story.pasteAttrs': () => pasteAttrs(),
      'tl.zoomIn': () => zoom(1.5), 'tl.zoomOut': () => zoom(1 / 1.5), 'tl.fit': () => { fit(); req(); }, 'tl.tool.select': () => setTool('select'), 'tl.tool.blade': () => setTool('blade'), 'tl.trimMode': trimMode, 'tl.hide': toggleHide, 'story.selPlayhead': selPlayhead, 'story.cutHead': () => cutAt('head'), 'story.cutTail': () => cutAt('tail'), 'story.seamExtend': seamToPlayhead, 'story.goto': n => gotoClip(n), 'story.cam': n => camSwitch(n), 'trk.solo': () => trkKey('solo'), 'trk.mute': () => trkKey('mute'), 'voice.add': () => { pickVoice((store.view && store.view.t) || 0); return true; } }; for (const k in A) store.act(k, A[k]); }   /* voice.add：左欄「旁白」面板的「加入旁白檔…」（kacha-43，同旁白軌右鍵） */
    /* 系統設定「短片：拖片段邊緣」（main.js reelDragSet 會呼叫 window.setReelDrag；開頁讀 keymap_get.reel_drag_ripple）；訪談的 setTrimSwap 在這頁不作用 */
    window.setReelDrag = v => { plainRipple = !!v; trimBtn.sync(); req(); }; window.setTrimSwap = () => {};
    Promise.resolve().then(() => store.call && store.call('keymap_get')).then(j => { if (j && typeof j.reel_drag_ripple === 'boolean') { plainRipple = j.reel_drag_ripple; trimBtn.sync(); } }).catch(() => {});
    store.on('layout', () => { clampView(); req(); }); store.on('settings', () => req());   /* 輸出範圍、開頭留空改了就重畫 */
    /* 復原／重做看得見（2026-11-07，跟訪談 runFlash 同一份）：store.undo／redo emit('story', {undo})，比對前後片段列表，閃示變動的範圍；不在畫面裡就捲過去 */
    const layKey = () => layout(story()).map(o => [o.t, o.d, o.c.id]);
    store.on('story', e => { const now = layKey(); const r = e && e.undo && lastLay ? window.TLSHARED.diffRange(lastLay, now) : null; lastLay = now; if (!r) return;
      const vis = visW() / view.z; if (r.t0 < view.x0 || r.t0 > view.x0 + vis * 0.9) { view.x0 = Math.max(0, r.t0 - vis * 0.3); clampView(); }
      window.TLSHARED.flash(r.t0, r.t1, f => { flashF = f; req(); }); });
    store.on('story', () => { if (!slip) return; const c = story().find(k => k.id === slip.id); if (!c || c.in_s !== slip.orig.in_s || c.out_s !== slip.orig.out_s || (c.speed || 1) !== slip.sp) slipEnd(true); });
    store.on('select', () => { if (gapSel && store.sel && store.sel.kind) gapSel = null; if (kfPick && !(store.sel && store.sel.id === kfPick.id)) kfPick = null; });   /* kfdel：選了別的東西＝◆ 的選取清掉 */   /* reelgap：選了別的東西＝間隙的選取清掉 */
    store.on('select', () => { if (selCues.length && !(store.sel && store.sel.kind === 'story' && selCues.some(z => z.id === store.sel.id))) setCues([]); });   /* fix87：選了別的東西＝字幕句的選取清掉 */
    store.on('story', () => { if (!selCues.length) return; const ok = selCues.filter(z => { const c = story().find(x => x.id === z.id); return c && Array.isArray(c.captions_auto) && c.captions_auto[z.k]; }); if (ok.length !== selCues.length) setCues(ok); });
    store.on('story', req); store.on('music', req); store.on('target', req); store.on('select', req); store.on('view', req); store.on('theme', () => { buildBtns(); req(); });
    store.on('settings', () => { buildBtns(); req(); });
    for (const e of ['select', 'story', 'voice', 'music', 'data']) store.on(e, () => growSync());   /* fx3 #21：選取變了（或那段換聲音來源、被刪掉）就重算軌道高 */
    store.on('time', t => { follow(t != null && typeof t === 'number' ? t : (store.view ? store.view.t : 0)); req(); });
    store.on('data', () => { slip = null; fitted = false; imgs.clear(); rotC.clear(); LF.cache.clear(); LF.bad.clear(); LF.last = null; lockLoad(); hideLoad(); buildBtns(); req(); });
    new ResizeObserver(() => { clampView(); btnSig = ''; draw(); if (stageOv) ovSync(); }).observe(root);
    lockLoad(); hideLoad();

    const me = { el, store, gapSel: () => gapSel, placeClips: (ids, T, mode) => placeClips(clone(story()), ids, T, mode),   /* reelgap 測試用 */
      split, fitToBeats, insertAtGrid, beatGrid: () => { const gi = gridInfo(); return gi ? { music: gi.music, every: gi.every, offset: gi.offset, beats: gi.beats.slice(), starts: gi.starts.slice() } : null; }, remove, tool: k => (k ? setTool(k) : tool), duplicate, mark, nudge, zoom, fit: () => { fit(); req(); }, draw,
      layout: () => layout(story()).map(o => ({ id: o.c.id, t: o.t, d: o.d })), clipAt: t => { const o = layout(story()).find(o => t >= o.t && t < o.t + o.d); return o ? { id: o.c.id, t: o.t, d: o.d, src: o.c.in_s + (t - o.t) * (o.c.speed || 1) } : null; }, view,
      kfDots, rows: () => geo().rows.map(r => ({ k: r.k, kind: r.kind, y: r.y, h: r.h, label: r.label, name: r.name })), X, tOf, HEAD_W, RULER_H, selectAll, copy, paste, pasteAttrs, toggleLock, locked, holdDrawn: () => holdDrawn, musVolAt: id => { const r = geo().rows.find(q => q.kind === 'mus' && q.id === id), a = mus().find(m => m.id === id); if (!r || !a) return null; const q = musVol(a, a.start_s || 0, r.y + 2, r.h - 4); return { hi: q.V.hi, ho: q.V.ho, yl: q.V.yl, hy: q.V.hy, w: q.w, fi: q.c.fade_in, fo: q.c.fade_out }; }, volAt: (id, rk) => { const G = geo(), r = G.R[rk || 'v'], o = layout(story()).find(x => x.c.id === id); if (!r || !o) return null; const B = bandRect(r, o.c); if (!B) return null; const a = X(o.t), b = X(o.t + o.d), x0 = a + GAP / 2, w = Math.max(1, b - a - GAP); return Object.assign(volGeo(o.c, o, x0, w, B), { x0, w }); }, trimSwap: () => !plainRipple, plainRipple: () => plainRipple,
      /* fix87 測試用：字卡各道矩形、字幕句（故事秒）、目前選到的字幕句 */ ovRects: () => { const G = geo(); return ovItems().map(x => { const r = G.R['ov:' + x.track]; return r ? { id: x.id, track: x.track, x0: X(x.start_s), x1: X(x.start_s + x.dur), y: r.y, h: r.h } : null; }).filter(Boolean); }, ovRows: () => geo().rows.filter(r => r.kind === 'ov').map(r => ({ tid: r.tid, y: r.y, h: r.h })), zoomZ: () => view.z, scrollY: v => { if (v != null) { view.y0 = Math.max(0, +v || 0); req(); } return view.y0 || 0; }, rowOrder: () => geo().rows.map(r => r.k), cardRects: () => { const r = geo().R.card, CL = cardLanes(); return r ? cards().map(c => Object.assign({ id: c.id, lane: CL.lane[c.id] }, cardRect(r, c, CL))) : []; }, cues: () => allCues(), selCues: () => selCues.slice(), xClipKind: () => xClip && xClip.kind,
      /* fx86 測試用：轉場塊 */ trBlocks: () => { const r = geo().rows.find(q => q.kind === 'v'), L = layout(liveList()), out = []; for (let i = 1; i < L.length; i++) { const sp = trSpan(L, i); if (sp && r) out.push(Object.assign({ id: L[i].c.id, i, d: sp.d, ty: sp.ty }, trRect(sp, r))); } return out; }, trSel: () => trSel, /* fx3 測試用：淡入淡出曲線、軌道加高、轉場拖到接縫 */ fadeApply, fadeK, seamNear, trApply, toggleGrow, grow: () => ({ on: GROW.on, cur: Object.assign({}, GROW.cur), tgt: Object.assign({}, GROW.tgt), busy: !!GROW.raf || !!GROW.leave, avail: availNow(), H: GROW.H }), fhov: v => { if (v !== undefined) { fhov = v; req(); } return fhov; }, trimMode, dragKind: () => (drag ? drag.kind : null), snapState: () => (drag ? { kind: drag.kind, t: drag.snapT != null ? drag.snapT : null, k: drag.snapK || '', n: drag.snapN || '' } : null),   /* 測試用：拖曳中吸到哪 */ slip: { firstK: () => { draw(); return firstK; }, enter: slipEnter, step: slipStep, end: slipEnd, set: v => slipSet(v), state: () => { const s = slipGeo(); return slip ? { id: slip.id, mdur: slip.mdur, orig: Object.assign({}, slip.orig), cur: Object.assign({}, slip.cur), ghost: s ? { left: s.a - s.la, right: s.rb - s.b, a: s.a, b: s.b } : null, tip: tip.style.display !== 'none' ? tip.textContent : '' } : null; } }, liveFrames: () => ({ n: LF.n, cache: LF.cache.size, bad: [...LF.bad], busy: LF.busy, src: LF.src, last: LF.last ? { mid: LF.last.mid, t: LF.last.t, w: LF.last.cv.width, h: LF.last.cv.height } : null }),   /* W3 測試用：拖曳即時影格 */ openMenuAt: (px, py) => cv.dispatchEvent(new MouseEvent('contextmenu', { clientX: cv.getBoundingClientRect().left + px, clientY: cv.getBoundingClientRect().top + py, bubbles: true, cancelable: true })) };
    me.stage = STG; inst = me; req(); return me;
  };
  ['split', 'fitToBeats', 'insertAtGrid', 'beatGrid', 'remove', 'duplicate', 'mark', 'nudge', 'zoom', 'fit', 'layout', 'clipAt', 'tool', 'rows', 'selectAll', 'copy', 'cut', 'paste', 'pasteAttrs'].forEach(k => { API[k] = (...a) => inst ? inst[k](...a) : undefined; });
  API.inst = () => inst;
  window.ReelTimeline = API;
})();
