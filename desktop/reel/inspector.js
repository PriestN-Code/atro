/* inspector.js — Reels 屬性面板（R7）
   window.ReelInspector = { mount(el, store) }
   選中故事片段：入出點（時間碼＋±1 幀）、長度、速度、靜音、構圖（cx/cy/zoom，跟構圖墊同讀寫 story.crop）、字幕、VLM 描述／旗標、分數、換一段、從故事移除。
   選中音樂（R5）：名稱、長度、起點、從第幾秒、音量 dB、靜音、分析節拍（APP.call('reel_beats')→ store.patchMusic 寫回）、剪輯格每 N 拍（1／2／4／8）、用這條當節拍格、依節拍重排故事（ReelTimeline.fitToBeats）、移除音樂（store.removeMusic）。
   選中字卡（kacha-44，示意圖 4）：文字、樣式（字體 34 套＋系統預設／大小／顏色／邊框粗細與顏色／底框／陰影／雙色）、特效（進場 6 種＋淡出）、刪除；位置在監視器拖、時間在時間軸字卡軌拖。
   選中素材：檔名、子資料夾、解析度、方向、旋轉、幀率、VFR、編碼、長度、大小、語音文字、VLM 窗口（點＝加到故事）。
   所有修改走 store.edit。樣式用 R3 的主題 token（--panel、--ink…），token 定義在 desktop/theme.css（暗色／接近黑）。
   面板內鍵盤：時間碼欄 ↑↓＝±1 幀、Shift+↑↓＝±1 秒、Enter＝套用、Esc＝還原；字幕 ⌘/Ctrl+Enter＝存；速度用 ←→。沒有全域快捷鍵。 */
/* O3：漏斗沒排進千問名單的窗口（decision=pending）：淡化＋「待分析」時鐘 icon（Lucide clock；字串集中在這兩個常數） */
const PEND_TXT = LC.t('reel.insp.s.PEND_TXT.01'), PEND_ICON = '<svg viewBox="0 0 24 24" width="11" height="11" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true" style="vertical-align:-1px;margin-right:2px"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>';
(function () {
  'use strict';
  var OR_TX = { label: LC.t('reel.orient.label'), v: LC.t('reel.orient.v'), h: LC.t('reel.orient.h'), tip: LC.t('reel.orient.tip') };   /* H1 畫面方向（名稱 ≤4） */
  function orIco(land) { return '<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" aria-hidden="true" style="vertical-align:-2px;margin-right:4px">' + (land ? '<rect x="1.5" y="4" width="13" height="8" rx="1.5"/>' : '<rect x="4" y="1.5" width="8" height="13" rx="1.5"/>') + '</svg>'; }
  var SPEEDS = [0.5, 0.75, 1, 1.5, 2];   /* kacha-49：5 個快選＋一條滑桿（0.25～4×） */
  var IS_MAC = /Mac/i.test(navigator.platform || navigator.userAgent || '');
  /* 介面字串表（W11a 起新增／修改的文字集中在這裡；鍵＝用途；註解＝語境／字數上限；組字用 {佔位符}；1.0 前抽成語言檔） */
  var TX = {
    setHdName: LC.t('reel.insp.tx.setHdName'),                     // 右欄標頭：從整支影片格繞進片段面板時的標題（≤6 字）
    setHdSub: LC.t('reel.insp.tx.setHdSub'),                   // 同上，標題下小字；{n}＝片段數
    capTileDesc: LC.t('reel.insp.tx.capTileDesc'),   // 整支影片「字幕」格滑過說明
    cardTileDesc: LC.t('reel.insp.tx.cardTileDesc'),      // 整支影片「字卡」格滑過說明
    asrSrcSwitched: LC.t('reel.insp.tx.asrSrcSwitched'),        // 產生語音字幕完成吐司的補充；{src}＝語音辨識／混合輸入
    asrSrcAuto: LC.t('reel.insp.tx.asrSrcAuto'), asrSrcBoth: LC.t('reel.insp.tx.asrSrcBoth'),
    asrCapOn: LC.t('reel.insp.tx.asrCapOn'),                  // 產生語音字幕完成吐司的補充：字幕總開關原本關著
    capStyleAria: LC.t('reel.insp.tx.capStyleAria'),
    capStyleTip: LC.t('reel.insp.tx.capStyleTip'),     // 字幕面板「樣式」小標滑過說明
    asrcMainTip: LC.t('reel.insp.tx.asrcMainTip'),   // 片段聲音來源「主混音」選項的滑過說明（選項字在 IN_TX.srcMain）
    capStyBtn: LC.t('reel.insp.tx.capStyBtn'), capStyBtnTip: LC.t('reel.insp.tx.capStyBtnTip'),   // 字幕面板第二個頁籤 ≤6／滑過說明
    capTabCap: LC.t('reel.insp.tx.capTabCap'), capTabCapTip: LC.t('reel.insp.tx.capTabCapTip'), capTabAria: LC.t('reel.insp.tx.capTabAria'),   // flow88 A：第一個頁籤 ≤6／滑過說明／tablist aria
    capSrcAria: LC.t('reel.insp.tx.capSrcAria'), capSrcManual: LC.t('reel.insp.tx.capSrcManual'), capSrcAuto: LC.t('reel.insp.tx.capSrcAuto'), capSrcBoth: LC.t('reel.insp.tx.capSrcBoth'),   // 來源三選一顯示字（值仍是 manual|auto|both）
    capSrcManualTip: LC.t('reel.insp.tx.capSrcManualTip'), capSrcAutoTip: LC.t('reel.insp.tx.capSrcAutoTip'), capSrcBothTip: LC.t('reel.insp.tx.capSrcBothTip'),
    capHandTip: LC.t('reel.insp.tx.capHandTip'), capHelpAria: LC.t('reel.insp.tx.capHelpAria'),   // 逐句清單鉛筆 icon 滑過說明／頁籤列小問號 aria
    capHelp: LC.t('reel.insp.tx.capHelp'),   // 小問號內文（{mod}＝⌘／Ctrl+）
    capAsrOnly: LC.t('reel.insp.tx.capAsrOnly'), capManOnly: LC.t('reel.insp.tx.capManOnly'),
    capBw: LC.t('reel.insp.tx.capBw'), capBwAria: LC.t('reel.insp.tx.capBwAria'), capBwUndo: LC.t('reel.insp.tx.capBwUndo'), capBwDef: LC.t('reel.insp.tx.capBwDef'), capBwDefTip: LC.t('reel.insp.tx.capBwDefTip'),   // fx2 #18 列標籤 ≤4／aria／復原名／按鈕 ≤4／說明
    capBc: LC.t('reel.insp.tx.capBc'), capBcUndo: LC.t('reel.insp.tx.capBcUndo'), capByStyle: LC.t('reel.insp.tx.capByStyle'), capByStyleN: LC.t('reel.insp.tx.capByStyleN'),   // fx2 #18 列標籤 ≤4／復原名／色盤第一格／寬度顯示（{n}＝樣式原本寬度）
    coverHint: LC.t('reel.insp.tx.coverHint')   // 整支影片「封面」面板說明
  };
  function tx(k, o) { return String(TX[k]).replace(/\{(\w+)\}/g, function (m, p) { return o && o[p] != null ? o[p] : m; }); }
  var MOD = IS_MAC ? '⌘' : 'Ctrl+';
  var ORIENT = { v: LC.t('reel.insp.s.top.01'), h: LC.t('reel.insp.s.top.02'), sq: LC.t('reel.insp.s.top.03') };
  var KB = [['none', LC.t('reel.insp.s.top.04'), LC.t('reel.insp.s.top.05')], ['in', LC.t('reel.insp.s.top.06'), '⤢'], ['out', LC.t('reel.insp.s.top.07'), '⤡'], ['left', LC.t('reel.insp.s.top.08'), '←'], ['right', LC.t('reel.insp.s.top.09'), '→'], ['up', LC.t('reel.insp.s.top.10'), '↑'], ['down', LC.t('reel.insp.s.top.11'), '↓']];   /* 動態（kacha-49 加上移／下移） */
  window.REEL_KB = KB;   /* mot88：時間軸拖放（timeline.js）取名稱用 */
  var uid = 0;

  var CSS = [
    '.ri{--ri-panel:var(--panel);--ri-panel2:var(--panel2);--ri-line:var(--line);--ri-line2:var(--line2);--ri-ink:var(--ink);--ri-text2:var(--text2);--ri-mute:var(--mute);--ri-accent:var(--accent);--ri-soft:var(--accent-soft);--ri-bad:var(--bad);--ri-warn:var(--warn);--ri-ok:var(--ok);--ri-r:var(--r,6px);',
    '  container-type:inline-size;height:100%;overflow:auto;box-sizing:border-box;background:var(--ri-panel);color:var(--ri-ink);font:14px/1.6 var(--sans,"Noto Sans TC",system-ui,sans-serif);padding:0 0 18px;}',
    '.ri *{box-sizing:border-box;}',
    '.ri .hd{position:sticky;top:0;z-index:var(--z-panel);background:var(--ri-panel);padding:8px 12px;border-bottom:1px solid var(--ri-line);display:flex;align-items:center;gap:8px;min-width:0;}',
    '.ri .hd .kind{flex:none;font-size:12px;color:var(--ri-accent);background:var(--ri-soft);border-radius:4px;padding:1px 7px;white-space:nowrap;}',
    '.ri .hd .nm{flex:1;min-width:0;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}',
    '.ri .hd .pos{flex:none;font-size:12px;color:var(--ri-mute);font-variant-numeric:tabular-nums;}',
    '.ri .empty{padding:18px 14px;color:var(--ri-mute);font-size:13.5px;line-height:1.8;}',
    '.ri .empty b{display:block;color:var(--ri-text2);font-weight:600;margin-bottom:4px;}',
    '.ri section{padding:10px 12px;border-bottom:1px solid var(--ri-line);}',
    '.ri h3{margin:0 0 6px;font-size:12.5px;font-weight:600;color:var(--ri-text2);letter-spacing:.06em;display:flex;align-items:center;gap:6px;}',
    '.ri h3 .sp{flex:1;}',
    '.ri .row{display:grid;grid-template-columns:3.2em minmax(0,1fr) auto auto;gap:4px;align-items:center;margin:4px 0;}',
    '.ri .row label,.ri .lab{font-size:13px;color:var(--ri-text2);white-space:nowrap;}',
    '.ri input[type=text],.ri input[type=number],.ri textarea{width:100%;min-width:0;font:14px/1.4 var(--mono,"IBM Plex Mono",Menlo,monospace);padding:4px 7px;border:1px solid var(--ri-line2);border-radius:var(--ri-r);background:var(--field);color:var(--ri-ink);min-height:36px;}',
    '.ri textarea{font-family:var(--sans,"Noto Sans TC",system-ui,sans-serif);line-height:1.6;resize:vertical;min-height:64px;}',
    '.ri input.bad{border-color:var(--ri-bad);}',
    '.ri input[type=number]{-moz-appearance:textfield;} .ri input[type=number]::-webkit-inner-spin-button,.ri input[type=number]::-webkit-outer-spin-button{-webkit-appearance:none;margin:0;}',
    '.ri .btn{white-space:nowrap;border:1px solid var(--ri-line2);background:var(--ri-panel);color:var(--ri-ink);border-radius:var(--ri-r);padding:0 8px;min-height:36px;font:13px/1 var(--sans,"Noto Sans TC",system-ui,sans-serif);cursor:pointer;}',
    '.ri .btn:hover{border-color:var(--ri-accent);}',
    '.ri .btn:disabled{opacity:.45;cursor:default;}',
    '.ri .btn.fr{min-width:34px;padding:0 4px;font-family:var(--mono,Menlo,monospace);font-size:12px;}',
    '.ri .btn.danger{color:var(--ri-bad);border-color:color-mix(in srgb,var(--ri-bad) 45%,var(--ri-line2));}',
    '.ri .btn.danger:hover{background:var(--bad-soft);color:var(--ri-bad);border-color:var(--ri-bad);}',
    '.ri :focus-visible{outline:2px solid var(--ri-accent);outline-offset:1px;}',
    '.ri input:focus,.ri textarea:focus{outline:2px solid var(--ri-accent);outline-offset:0;border-color:var(--ri-accent);}',
    '.ri .len{display:flex;flex-wrap:wrap;gap:2px 12px;font-size:13px;color:var(--ri-text2);margin-top:6px;font-variant-numeric:tabular-nums;}',
    '.ri .len b{color:var(--ri-ink);font-weight:600;font-family:var(--mono,Menlo,monospace);}',
    '.ri .seg{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:1px;background:var(--ri-line2);border:1px solid var(--ri-line2);border-radius:var(--ri-r);overflow:hidden;}',
    '.ri .seg button{min-width:0;border:0;background:var(--ri-panel);color:var(--ri-text2);min-height:34px;padding:0 2px;font:13px/1 var(--mono,Menlo,monospace);cursor:pointer;}',
    '.ri .seg button[aria-checked=true]{background:var(--act-bg);color:var(--act-fg);font-weight:600;}',
    '.ri .seg button:focus-visible{outline-offset:-2px;}',
    '.ri .chk{display:flex;align-items:center;gap:8px;margin-top:8px;font-size:13.5px;cursor:pointer;}',
    '.ri .chk input{width:16px;height:16px;accent-color:var(--ri-accent);margin:0;}',
    '.ri .chk small{color:var(--ri-mute);font-size:12px;}',
    '.ri .crop{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;}',
    '.ri .crop.fm4{grid-template-columns:repeat(4,minmax(0,1fr));margin-top:6px;}',
    /* 字卡（kacha-44）：顏色＝原生色票＋幾個常用色；字體下拉每項用該字體本身顯示（捲到才載入）；特效＝圖示格 */
    /* W3（list #12，2026-11-17 作者）：顏色選擇改 CapCut／Edits 式（字卡與字幕共用 colorPick）：一排預設色盤＋彩虹圈＝目前顏色，點開下方面板：飽和度／明度方塊、色相條、#色碼、吸管、最近用過 */
    '.ri .cpk{min-width:0;display:flex;flex-direction:column;gap:8px;}',
    '.ri .r2:has(>.cpk){align-items:start;} .ri .r2:has(>.cpk)>.lab{line-height:28px;}',   /* 展開面板時標籤留在第一行 */
    '.ri .cpk-row{display:flex;align-items:center;gap:6px;flex-wrap:wrap;min-width:0;}',
    '.ri .cpk-cur{width:28px;height:28px;min-width:0;min-height:0;box-sizing:border-box;border-radius:50%;padding:2px;border:0;background:conic-gradient(#f33,#fd0,#3d5,#2cf,#36f,#c3f,#f33);cursor:pointer;flex:none;}',
    '.ri .cpk-cur i{display:block;width:100%;height:100%;border-radius:50%;border:2px solid var(--panel,#1e1f21);box-sizing:border-box;}',
    '.ri .cpk-cur[aria-expanded=true]{box-shadow:0 0 0 2px var(--ri-accent);}',
    '.ri .cpk-sw,.ri .cpk-rec{display:flex;gap:5px;flex-wrap:wrap;align-items:center;min-width:0;}',
    '.ri .cpk-sw button,.ri .cpk-rec button{width:20px;height:20px;min-width:0;min-height:0;box-sizing:border-box;border-radius:50%;border:1px solid rgba(128,128,128,.6);padding:0;cursor:pointer;flex:none;}',
    '.ri .cpk-sw button[aria-pressed=true],.ri .cpk-rec button[aria-pressed=true]{outline:2px solid var(--ri-accent);outline-offset:2px;}',
    '.ri .cpk-sw .cpk-def{background:linear-gradient(135deg,transparent 44%,#e5484d 44%,#e5484d 56%,transparent 56%),var(--field) !important;}',
    '.ri.cpk-layer{position:fixed;z-index:var(--z-popover);width:248px;max-width:calc(100vw - 16px);height:auto;overflow:visible;padding:0;background:none;container-type:normal;font-size:14px;}',   /* cpick88：彈出式調色浮層＝掛在 body 的 .ri 殼（沿用 .ri 底下所有 cpk 樣式），不在右欄捲動容器裡 */
    '.ri .cpk-pop{border:1px solid var(--ri-line2);border-radius:10px;background:var(--panel2,var(--field));box-shadow:0 10px 28px rgba(0,0,0,.4);padding:10px;display:flex;flex-direction:column;gap:9px;}',
    '.ri .cpk-pop[hidden]{display:none;}',
    '.ri .cpk-sv{position:relative;height:118px;border-radius:6px;cursor:crosshair;touch-action:none;background-image:linear-gradient(to top,#000,rgba(0,0,0,0)),linear-gradient(to right,#fff,rgba(255,255,255,0));}',
    '.ri .cpk-hue{position:relative;height:12px;border-radius:6px;cursor:pointer;touch-action:none;margin:0 7px;background:linear-gradient(to right,#f00,#ff0,#0f0,#0ff,#00f,#f0f,#f00);}',
    '.ri .cpk-k{position:absolute;width:14px;height:14px;margin:-7px 0 0 -7px;border-radius:50%;border:2px solid #fff;box-shadow:0 0 0 1px rgba(0,0,0,.55),inset 0 0 0 1px rgba(0,0,0,.35);pointer-events:none;box-sizing:border-box;} .ri .cpk-hue .cpk-k{top:50%;width:16px;height:16px;margin:-8px 0 0 -8px;}',
    '.ri .cpk-r{display:flex;gap:6px;align-items:center;min-width:0;}',
    '.ri .cpk-prev{width:28px;height:28px;border-radius:6px;border:1px solid var(--ri-line2);flex:none;}',
    '.ri .cpk-hex{flex:1;min-height:28px;height:28px;text-transform:uppercase;}',
    '.ri .cpk-eye{width:28px;height:28px;padding:0;display:grid;place-items:center;flex:none;}',
    '.ri .cpk-rec>span{font-size:12px;color:var(--ri-mute);margin-right:2px;}',
    '.ri .kf2{display:flex;flex-direction:column;gap:4px;margin:0 0 8px} .ri .kf2 label{display:flex;justify-content:space-between;align-items:baseline;font-size:13px;color:var(--text2)} .ri .kf2n.over{color:var(--warn)} ' +   /* card87：v2 欄位 */
    '.ri .kpal{display:flex;flex-wrap:wrap;gap:6px;flex:1;min-width:0} .ri .kpal button{display:inline-flex;align-items:stretch;height:36px;min-height:36px;padding:5px;gap:0;border:1px solid var(--ri-line2);border-radius:6px;background:var(--field);cursor:pointer} .ri .kpal button i{display:block;width:14px;border-radius:2px} .ri .kpal button[aria-checked="true"]{border-color:var(--accent);box-shadow:0 0 0 1px var(--accent)} ' +   /* card87：配色組 */
    '.ri .kpos9{display:grid;grid-template-columns:repeat(3,34px);grid-template-rows:repeat(3,26px);gap:3px;padding:4px;border:1px solid var(--ri-line2);border-radius:var(--ri-r);background:var(--stage);width:max-content;}',
    '.ri .kpos9 button{border:1px solid transparent;border-radius:4px;background:rgba(128,128,128,.14);padding:0;cursor:pointer;display:grid;place-items:center;} .ri .kpos9 button i{width:12px;height:4px;border-radius:2px;background:var(--ri-mute);} .ri .kpos9 button:hover{border-color:var(--ri-accent);} .ri .kpos9 button[aria-checked=true]{background:var(--ri-accent);} .ri .kpos9 button[aria-checked=true] i{background:#fff;}',   /* W3：字卡九宮格位置 */
    '.ri .kty{margin-top:8px;padding-top:8px;border-top:1px solid var(--ri-line2)} .ri .kty select,.ri .kty input[type=number]{width:100%;min-height:36px;min-width:0} .ri .kty .fpick{flex:1} .ri .kty .seg{flex:1} .ri .kty .seg button svg{display:block;margin:0 auto}',
    '.ri .fpick{position:relative;min-width:0;}',
    '.ri .fpick .fbtn{width:100%;min-height:36px;display:flex;align-items:center;gap:6px;justify-content:space-between;font-size:15px;}',
    '.ri .fpick .fbtn span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}',
    '.ri .fpick .flist{position:absolute;z-index:var(--z-popover);left:0;right:0;top:calc(100% + 2px);max-height:320px;overflow:auto;background:var(--ri-panel);border:1px solid var(--ri-line2);border-radius:var(--ri-r);box-shadow:0 6px 18px rgba(0,0,0,.35);padding:3px 0;}',
    '.ri .fpick .fo{padding:6px 10px;font-size:17px;line-height:1.3;cursor:pointer;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:var(--ri-ink);}',
    '.ri .fpick .fo small{font:11px var(--sans,system-ui,sans-serif);color:var(--ri-mute);margin-left:6px;}',
    '.ri .fpick .fo{position:relative;} .ri .fpick .fdel{position:absolute;right:6px;top:50%;transform:translateY(-50%);width:24px;height:24px;border:0;border-radius:4px;background:transparent;color:var(--ri-mute);display:grid;place-items:center;cursor:pointer;padding:0;} .ri .fpick .fdel:hover{background:var(--bad-soft);color:var(--ri-bad);}',
    '.ri .r2 .cfrow{display:flex;gap:4px;align-items:center;min-width:0;} .ri .r2 .cfrow select{flex:1;min-width:0;} .ri .cfdel{flex:none;width:32px;min-height:32px;border:0;border-radius:var(--ri-r);background:transparent;color:var(--ri-mute);display:grid;place-items:center;cursor:pointer;padding:0;} .ri .cfdel:hover{background:var(--bad-soft);color:var(--ri-bad);} .ri .cfdel[hidden]{display:none;}',
    '.ri .fpick .fo:hover,.ri .fpick .fo:focus{background:var(--ri-soft);outline:none;}',
    '.ri .fpick .fo[aria-selected=true]{color:var(--ri-accent);}',
    '.ri .fxg{display:grid;grid-template-columns:repeat(auto-fill,var(--tile-w,80px));justify-content:start;gap:var(--tile-gap,8px);}',
    '.ri .fxg button{aspect-ratio:1/1;width:var(--tile-w,80px);min-width:0;padding:0 2px;overflow:hidden;border:1px solid var(--ri-line2);border-radius:var(--ri-r);background:var(--ri-panel);color:var(--ri-text2);display:flex;flex-direction:column;align-items:center;justify-content:center;gap:3px;font:12px/1 var(--sans,system-ui,sans-serif);cursor:pointer;}',
    '.ri .fxg button[aria-checked=true]{border-color:var(--ri-accent);color:var(--ri-ink);background:var(--ri-soft);}',
    '.ri .fxg svg{width:16px;height:16px;}',
    '.ri .crop label{display:flex;flex-direction:column;gap:2px;font-size:12px;color:var(--ri-text2);}',
    '.ri .acts{display:flex;flex-wrap:wrap;gap:6px;margin-top:6px;}',
    '.ri .hint{font-size:12px;color:var(--ri-mute);line-height:1.5;margin-top:4px;}',
    '.ri .note{font-size:13.5px;line-height:1.7;color:var(--ri-ink);white-space:pre-wrap;word-break:break-word;}',
    '.ri .chips{display:flex;flex-wrap:wrap;gap:4px;margin:4px 0 6px;}',
    '.ri .chip{font-size:12px;line-height:1.5;border-radius:10px;padding:0 8px;border:1px solid var(--ri-line2);color:var(--ri-text2);white-space:nowrap;}',
    '.ri .chip.face{color:var(--ri-accent);border-color:var(--ri-accent);background:var(--ri-soft);}',
    '.ri .chip.warn{color:var(--ri-warn);border-color:var(--ri-warn);}',
    '.ri .chip.bad{color:var(--ri-bad);border-color:var(--ri-bad);}',
    '.ri .score{justify-self:start;font-family:var(--mono,Menlo,monospace);font-weight:600;font-size:12px;border-radius:4px;padding:0 6px;background:var(--ri-panel2);color:var(--ri-ink);}',
    '.ri .score.hi{background:var(--ok-soft);color:var(--ri-ok);} .ri .score.lo{background:var(--ri-panel2);color:var(--ri-mute);}',
    '.ri dl{display:grid;grid-template-columns:auto minmax(0,1fr);gap:2px 10px;margin:0;font-size:13px;}',
    '.ri dt{color:var(--ri-text2);white-space:nowrap;}',
    '.ri dd{margin:0;min-width:0;overflow-wrap:anywhere;font-variant-numeric:tabular-nums;}',
    '.ri dd.warn{color:var(--ri-warn);}',
    '.ri .wins{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:4px;}',
    '.ri .wins button{width:100%;text-align:left;display:grid;grid-template-columns:auto auto minmax(0,1fr);gap:2px 8px;align-items:baseline;border:1px solid var(--ri-line);border-radius:var(--ri-r);background:var(--ri-panel);color:var(--ri-ink);padding:5px 8px;font:13px/1.5 var(--sans,"Noto Sans TC",system-ui,sans-serif);cursor:pointer;}',
    '.ri .wins button:hover{border-color:var(--ri-accent);}',
    '.ri .wins button[aria-current=true]{border-color:transparent;background:var(--act-bg);color:var(--act-fg);}',
    '.ri .wins .tc{font-family:var(--mono,Menlo,monospace);font-size:12px;white-space:nowrap;}',
    '.ri .wins .tag{font-size:11.5px;color:var(--ri-mute);white-space:nowrap;justify-self:end;}',
    '.ri .wins .ds{grid-column:1/-1;color:var(--ri-text2);font-size:12.5px;overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;}',
    '.ri .wins .ex .ds{text-decoration:line-through;opacity:.7;}',
    '.ri .speech{font-size:13.5px;line-height:1.8;max-height:12em;overflow:auto;white-space:pre-wrap;color:var(--ri-ink);background:var(--ri-panel2);border-radius:var(--ri-r);padding:6px 8px;}',
    '.ri .thumb{display:block;width:100%;max-height:160px;object-fit:contain;background:#000;border-radius:4px;margin-bottom:8px;}',
    '.ri .hd .kind.mus{color:#fff;background:var(--clip-sq);}',
    '.ri .hd .kind.ov{color:#fff;background:var(--clip-ov);}',
    '.ri .ovgrid{display:grid;grid-template-columns:repeat(3,28px);gap:4px;}',
    '.ri .ovgrid button{width:28px;height:28px;border-radius:5px;border:1px solid var(--line);background:var(--bg2,transparent);cursor:pointer;display:grid;place-items:center;padding:0;}',
    '.ri .ovgrid button i{width:8px;height:8px;border-radius:2px;background:var(--mute);}',
    '.ri .ovgrid button[aria-checked="true"]{border-color:var(--ri-accent);}',
    '.ri .ovgrid button[aria-checked="true"] i{background:var(--ri-accent);}',
    '.ri .shgrid{display:flex;flex-wrap:wrap;gap:4px;margin:2px 0 6px;} .ri .shgrid button{width:34px;height:34px;border-radius:6px;border:1px solid var(--line);background:var(--bg2,transparent);color:var(--ri-text2,var(--mute));cursor:pointer;display:grid;place-items:center;padding:0;} .ri .shgrid button svg{width:20px;height:20px;} .ri .shgrid button:hover{border-color:var(--ri-accent);} .ri .shgrid button[aria-checked="true"]{border-color:var(--ri-accent);color:var(--ri-accent);background:var(--ri-soft);}',
    '.ri .ovrow input[type=color]{flex:none;width:32px;height:28px;padding:0;border:1px solid var(--line);border-radius:5px;background:transparent;cursor:pointer;} .ri .ovrow .shname{flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-size:12px;color:var(--ri-mute);}',   /* pipshape */
    '.ri .ovrow{display:flex;align-items:center;gap:8px;margin:6px 0;}',
    '.ri .ovrow label{flex:none;width:64px;}',
    '.ri .ovrow input[type=range]{flex:1;min-width:0;}',
    '.ri .ovrow .v{flex:none;width:52px;text-align:right;font-family:var(--mono,Menlo,monospace);font-size:12px;}',
    '.ri .ovrow .prr-kf{flex:none;width:48px;}', '.ri .ovrow:hover .prr-kn,.ri .ovrow:focus-within .prr-kn{visibility:visible;}', '.ri .ovrow .prr-kn:disabled{opacity:.3;cursor:default;}',   /* alpha2：疊加的關鍵影格 ◆（同 propRow 的三狀態） */
    '.ri .ovrow.kf2{flex-direction:row;gap:8px;margin:6px 0;}',   /* 跟上面字卡的 .ri .kf2（直排區塊）撞名：疊加列維持橫排 */
    '.ri .ovrow.kf1 .kfdi{color:var(--text2);}', '.ri .ovrow.kf1 .v{color:var(--accent);}', '.ri .ovrow.kf2 .kfdi,.ri .ovrow.kf2 .kfdi:hover{color:var(--accent);}', '.ri .ovrow.kf2 .kfdi .kfd-f{fill:currentColor;}',
    '.ri .ovrow .ovsp{flex:1;}', '.ri .ovrow .v.ovxy{width:auto;white-space:nowrap;}', '.ri .ovseg{flex:1;min-width:0;}', '.ri .ovrow .ovq{flex:none;}', '.ri .ovnote{margin:2px 0 6px 72px;font-size:12px;color:var(--mute);}', '.ri .ovnote.ovnote0{margin-left:0;}',
    '.ri .row.mrow{grid-template-columns:3.2em 6.5em auto;justify-content:start;}',
    '.ri .row.mrow label{grid-column:auto;}',
    '.ri .unit{font-size:12.5px;color:var(--ri-mute);white-space:nowrap;}',
    '.ri .mgain{display:grid;grid-template-columns:minmax(0,1fr) 4.6em auto;gap:6px;align-items:center;}',
    '.ri .mgain input[type=range]{width:100%;accent-color:var(--ri-accent);margin:0;}',
    '.ri .mbeat{display:flex;align-items:center;gap:12px;min-height:30px;}',
    '.ri .mbeat .bpm{display:flex;align-items:baseline;gap:4px;} .ri .mbeat .bpm b{font:600 24px/1 var(--mono,Menlo,monospace);color:var(--ri-ink);} .ri .mbeat .bpm span{font-size:12px;color:var(--ri-mute);}',
    '.ri .mbeat .bn{font-size:13px;color:var(--ri-text2);line-height:1.4;} .ri .mbeat .bn b{font-family:var(--mono,Menlo,monospace);color:var(--ri-ink);} .ri .mbeat small{color:var(--ri-mute);font-size:12px;}',
    '.ri .mbeat .bx{display:flex;flex-direction:column;gap:2px;} .ri .btn.xs{min-height:22px;padding:0 6px;font:12px/1 var(--mono,Menlo,monospace);}',
    '.ri .seg.seg4{grid-template-columns:repeat(4,minmax(0,1fr));}',
    '.ri .btn.pri{background:var(--accent-fill);border-color:var(--accent-fill);color:var(--on-accent);}',
    '.ri .btn[aria-pressed=true]{background:var(--act-bg);border-color:transparent;color:var(--act-fg);}',
    '.ri .btn[data-arm="1"]{background:var(--bad-soft);color:var(--ri-bad);border-color:var(--ri-bad);}',
    '.ri .mlist{display:flex;flex-direction:column;gap:4px;} .ri .mlist .btn{justify-content:flex-start;text-align:left;display:flex;gap:8px;} .ri .mlist small{color:var(--ri-mute);margin-left:auto;}',
    '.ri .seg.segn button{font-family:var(--sans,"Noto Sans TC",system-ui,sans-serif);font-size:12.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}',
    '.ri .r2{display:grid;grid-template-columns:3.6em minmax(0,1fr);gap:4px 8px;align-items:center;margin:6px 0;} .ri .r2 .lab{font-size:13px;color:var(--ri-text2);white-space:nowrap;}',
    '.ri .mdif{grid-column:1/-1;font-style:normal;font-size:12px;color:var(--warn,var(--ri-text2));margin:-2px 0 2px;} .ri label.chk>.mdif{margin:0 0 0 8px;}',   /* fix87：多選時值不同的列＝下一行小字「各段不同」 */
    '.ri .r3{display:grid;grid-template-columns:3.6em minmax(0,1fr) 4.6em auto;gap:6px;align-items:center;margin:6px 0;} .ri .r3 input[type=range]{width:100%;accent-color:var(--ri-accent);margin:0;min-width:0;}',
    '.ri .num2{display:flex;align-items:center;gap:6px;flex-wrap:wrap;} .ri .num2 input{width:5.2em;flex:none;} .ri .num2 .unit{margin-right:8px;}',
    '.ri .crow{display:grid;grid-template-columns:auto minmax(0,1fr) auto;gap:6px;align-items:center;margin:3px 0;} .ri .crow .tc{font:11.5px/1.2 var(--mono,Menlo,monospace);color:var(--ri-mute);white-space:nowrap;} .ri .crow input[type=text]{font-family:var(--sans,"Noto Sans TC",system-ui,sans-serif);}',
    '.ri .btn.xs2{min-height:24px;padding:0 7px;font-size:12px;} .ri .sub3{font-size:12px;color:var(--ri-mute);margin:8px 0 2px;display:flex;align-items:center;gap:8px;} .ri .sub3 .sp{flex:1;}',
    '.ri .warnbox{margin-top:6px;font-size:12.5px;color:var(--ri-warn);}',
    '.ri .ld-row{display:flex;justify-content:space-between;align-items:baseline;gap:8px;margin:4px 0;font-size:13px;color:var(--ri-text2);} .ri .ld-row b{font:600 14px/1.2 var(--mono,Menlo,monospace);color:var(--ri-ink);white-space:nowrap;} .ri .ld-row small{display:block;font-size:11.5px;color:var(--ri-mute);}',
    '.ri .ld-ok{color:var(--ri-ok);font-size:12.5px;margin-top:2px;} .ri .ld-warn{color:var(--ri-warn);font-size:12.5px;margin-top:2px;} .ri .ld-stale{color:var(--ri-warn);font-size:12.5px;margin-top:6px;}',
    '.ri .row.srow{grid-template-columns:minmax(0,1fr) auto;}',
    '.ri .sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap;}',
    /* kacha-43：卡片（section＋h3）可收合；構圖墊（monitor.js 的 .rm-pad）放進「構圖」卡片 */
    '.ri section>h3.ch{cursor:pointer;} .ri .cfold{margin-left:auto;flex:none;border:0;background:transparent;color:var(--ri-mute);width:24px;height:24px;padding:0;border-radius:4px;display:grid;place-items:center;cursor:pointer;} .ri .cfold:hover{background:var(--sel);color:var(--ri-ink);} .ri .cfold svg{transition:transform .12s;}',
    '.ri section.closed>:not(h3){display:none !important;} .ri section.closed>h3{margin-bottom:0;} .ri section.closed .cfold svg{transform:rotate(-90deg);}',
    '.ri .ri-pad .rm-pad{padding:0 0 8px;background:transparent;overflow:visible;flex:none;}',
    '.ri .kfrows{display:flex;flex-direction:column;margin:0 0 4px;}',
    /* P2b：propRow（樣式在 theme.css .prr）；面板頂列＝關鍵影格數＋清除全部＋「?」說明（拿掉「即時」與 Esc 字樣） */
    '.ri .rph .sp{flex:1 1 auto;min-width:0;} .ri .rph .allb{margin-left:0;} .ri .rph .kfn{flex:none;font:12px/1 var(--mono,Menlo,monospace);color:var(--ri-text2);white-space:nowrap;} .ri .rph [hidden]{display:none !important;}',
    '.ri .rph .kfclr{flex:none;border:0;background:transparent;color:var(--ri-text2);min-height:36px;padding:0 8px;border-radius:var(--ri-r);font:12.5px var(--sans,"Noto Sans TC",system-ui,sans-serif);cursor:pointer;white-space:nowrap;} .ri .rph .kfclr:hover{background:var(--act-bg);color:var(--ri-ink);} .ri .rph .kfclr[data-arm="1"]{background:var(--bad-soft);color:var(--ri-bad);}',
    '.ri .rph .qb{flex:none;width:36px;height:36px;min-height:36px;border:0;background:transparent;color:var(--ri-text2);border-radius:var(--ri-r);display:grid;place-items:center;cursor:pointer;padding:0;} .ri .rph .qb:hover,.ri .rph .qb[aria-expanded=true]{background:var(--act-bg);color:var(--ri-ink);}',
    '.ri .rph-help{padding:8px 12px 6px;border-bottom:1px solid var(--ri-line);background:var(--ri-panel2);font-size:12.5px;line-height:1.6;color:var(--ri-text2);} .ri .rph-help[hidden]{display:none;} .ri .rph-help .hint{margin:0 0 4px;color:var(--ri-text2);} .ri .rph-help .hint:empty{display:none;}',
    '.ri .rp .acts .btn{min-height:36px;} .ri .rp .r2{grid-template-columns:64px minmax(0,1fr);column-gap:8px;}',
    /* 構圖墊縮成小地圖（120px 高；2026-11-17 作者：恢復可以拖移取景框）；色碼改 token */
    '.ri .ri-pad .rm-zoom,.ri .ri-pad .rm-acts,.ri .ri-pad .rm-num,.ri .ri-pad .rm-note{display:none;} .ri .ri-pad .rm-pad{align-items:center;padding:0 0 4px;}',
    '.ri .ri-pad .rm-stage .rm-frame{border:1.5px solid var(--accent);box-shadow:0 0 0 9999px var(--scrim);} .ri .ri-pad .rm-stage .rm-frame::before,.ri .ri-pad .rm-stage .rm-frame::after{border-color:color-mix(in srgb,var(--accent) 40%,transparent);} .ri .ri-pad .rm-stage .rm-face{border-color:var(--ok);background:color-mix(in srgb,var(--ok) 10%,transparent);} .ri .ri-pad .rm-stage .rm-face.alt{border-color:color-mix(in srgb,var(--ok) 55%,transparent);background:none;}',
    '.ri.ri-cap{height:auto;min-height:100%;overflow-x:hidden;} .ri-cap .ccl .sub3{flex-wrap:wrap;gap:4px 8px;} .ri-cap .ccl .sub3 [data-pick]{flex:1 1 8em;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;} .ri-cap .ccl .sub3 .sp{display:none;} .ri-cap .ccl .sub3 .btn{flex:none;} .ri-cap .crow input[type=text]{min-width:0;width:100%;box-sizing:border-box;}',
    /* compose（0.5.87 構圖重設計）：樣式 3×2 預設格（欄名＝擺法、每格＝成品縮圖＋變化名）、依擺法換列、選範圍面板 */
    '.ri .cmp-hd,.ri .cmp-pk .cmp-t{display:flex;align-items:baseline;gap:8px;margin:2px 0 6px;font-size:13px;color:var(--ri-text2);} .ri .cmp-hd .cmp-t{font-weight:600;color:var(--ri-text);} .ri .cmp-hd small{font-size:12.5px;color:var(--ri-mute);} .ri .cmp-hd .sp{flex:1;}',
    '.ri .cmp-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:2px 8px;margin:0 0 8px;} .ri .cmp-col{text-align:center;font-size:13px;font-weight:600;color:var(--ri-text2);padding:2px 0;} .ri .cmp-col.on{color:var(--accent);}',
    '.ri .cmp-grid button{display:flex;flex-direction:column;align-items:center;gap:2px;padding:3px 2px 4px;border:1px solid transparent;border-radius:var(--ri-r);background:transparent;color:var(--ri-text2);cursor:pointer;font:12.5px var(--sans,"Noto Sans TC",system-ui,sans-serif);min-height:36px;}',
    '.ri .cmp-grid button canvas{width:48px;height:85px;border-radius:4px;background:var(--mon,#000);outline:1px solid var(--ri-line);} body.rland .ri .cmp-grid button canvas{width:72px;height:40px;} .ri .cmp-grid button em{font-style:normal;} .ri .cmp-grid button:hover{background:var(--ri-panel2);} .ri .cmp-grid button[aria-checked=true]{border-color:var(--accent);color:var(--ri-text);} .ri .cmp-grid button[aria-checked=true] canvas{outline:2px solid var(--accent);}',
    '.ri .cmp-grid button:disabled{opacity:.45;cursor:default;} .ri .cmp-rng{margin-left:auto;align-self:center;font:12.5px var(--mono,Menlo,monospace);color:var(--ri-text2);white-space:nowrap;} .ri [data-cm][hidden],.ri .cmp-pk[hidden]{display:none !important;}',
    '.ri .cmp-pk{margin:8px 0 4px;padding:8px 10px;border:1px solid var(--accent);border-radius:var(--ri-r);background:var(--ri-panel2);} .ri .cmp-pk .chipr{flex-wrap:wrap;} .ri .cmp-pk .acts{margin:8px 0 4px;} .ri .cmp-pk .note{font-size:12.5px;color:var(--ri-text2);}',
    /* kacha-49 第④批：選到東西＝標頭＋ICON 格（3 欄）；點格子＝該功能設定面板（← 名稱／Esc／Enter 返回；底部套用範圍＋完成） */
    '.ri .thd{gap:10px;padding:8px 10px 8px 12px;} .ri .thd .tth{width:40px;height:52px;flex:none;border-radius:5px;background:var(--mon) center/cover no-repeat;outline:1px solid var(--ri-line);} .ri .thd .ttx{flex:1;min-width:0;display:flex;flex-direction:column;line-height:1.35;} .ri .thd .ttx .nm{flex:none;} .ri .thd .ttx small{font-size:12px;color:var(--ri-mute);font-weight:400;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}',
    '.ri .thd .ttr[hidden]{display:none;}',
    '.ri .thd .ttr{flex:none;width:36px;height:36px;min-height:36px;border:0;background:transparent;color:var(--ri-text2);border-radius:var(--ri-r);display:grid;place-items:center;cursor:pointer;padding:0;} .ri .thd .ttr:hover,.ri .thd .ttr[data-arm="1"]{background:var(--bad-soft);color:var(--ri-bad);} .ri .thd .ttr svg{width:16px;height:16px;}',
    '.ri .rtg{display:grid;grid-template-columns:repeat(auto-fill,var(--tile-w,80px));justify-content:start;gap:var(--tile-gap,8px);padding:12px 12px 8px;}',
    '.ri .rt[hidden]{display:none;} .ri .rt{position:relative;aspect-ratio:1/1;width:var(--tile-w,80px);min-width:0;overflow:hidden;border:1px solid var(--ri-line);border-radius:var(--ri-r);background:var(--ri-panel2);color:var(--ri-text2);display:flex;flex-direction:column;align-items:center;justify-content:center;gap:4px;font:13px/1.2 var(--sans,"Noto Sans TC",system-ui,sans-serif);cursor:pointer;padding:0 4px;}',
    '.ri .rt:hover,.ri .rt:focus-visible{border-color:var(--ri-line2);background:var(--act-bg);color:var(--act-fg);}',
    '.ri .rt svg{width:24px;height:24px;color:var(--ri-ink);flex:none;stroke-width:1.6;} .ri .rt.soon svg{margin-top:10px;}',
    '.ri .rt small{font:11.5px/1 var(--mono,Menlo,monospace);color:var(--ri-mute);max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}',
    '.ri .rt.mod::after{content:"";position:absolute;right:7px;top:7px;width:6px;height:6px;border-radius:3px;background:var(--ri-accent);}',
    '.ri .rt.dim{border-style:dashed;opacity:.8;}',
    '.ri .rt em{position:absolute;left:6px;top:5px;font-style:normal;font-size:10.5px;color:var(--ri-warn);border:1px solid var(--ri-warn);border-radius:8px;padding:0 5px;line-height:15px;}',
    '.ri .rtnote{padding:0 12px 10px;font-size:12px;color:var(--ri-mute);line-height:1.5;}',
    '.ri .rtip{position:fixed;z-index:var(--z-tooltip);pointer-events:none;background:var(--pop);border:1px solid var(--ri-line2);border-radius:6px;padding:4px 10px;font-size:13px;color:var(--ri-ink);white-space:pre-line;max-width:260px;box-shadow:0 6px 18px rgba(0,0,0,.5);}',
    '.ri:has(>.rp:not([hidden])){padding-bottom:0;}',   /* P3：sticky 底列以捲動容器扣掉 padding 為準——.ri 的 padding-bottom 18px 會讓底列下方露出 18px 內容（p2b 截圖「雙色」列跑到「完成」下方） */
    '.ri .rp{display:flex;flex-direction:column;min-height:100%;outline:none;} .ri .rp[hidden],.ri [data-r="tilebox"][hidden]{display:none;}',
    '.ri:has(>.rp:not([hidden]))>.hd{position:static;}',   /* colui：功能頁開著時片段標頭跟著捲走——它跟 .rph 都黏 top:0，.rph 比較矮，捲下去後標頭下半截（縮圖）會從頁首底下露出來 */
    '.ri .rph{position:sticky;top:0;z-index:var(--z-panel);background:var(--ri-panel);display:flex;align-items:center;gap:6px;padding:4px 10px 4px 6px;border-bottom:1px solid var(--ri-line);}',
    '.ri .rph .back{display:flex;align-items:center;gap:2px;border:0;background:transparent;color:var(--ri-ink);min-height:36px;padding:0 10px 0 4px;border-radius:var(--ri-r);font:600 14px var(--sans,"Noto Sans TC",system-ui,sans-serif);cursor:pointer;} .ri .rph .back:hover{background:var(--act-bg);} .ri .rph .back svg{width:16px;height:16px;}',
    '.ri .rph .allb{margin-left:auto;font-size:12px;font-weight:600;color:var(--warn);background:var(--warn-soft);border:1px solid var(--warn);border-radius:10px;padding:0 8px;line-height:20px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0;} .ri .rph .allb[hidden]{display:none;} .ri .rp.all .rph{box-shadow:inset 0 -2px 0 var(--warn);} .ri .rp.all .rph .live{display:none;}',
    '.ri .rph .live{margin-left:auto;font-size:11.5px;color:var(--ri-ok);display:flex;align-items:center;gap:5px;} .ri .rph .live::before{content:"";width:6px;height:6px;border-radius:3px;background:var(--ri-ok);} .ri .rph kbd{font:11.5px var(--mono,Menlo,monospace);color:var(--ri-mute);}',
    '.ri .rph .allb{font-size:11.5px;font-weight:400;color:var(--ri-text2);background:transparent;border:0;padding:0;line-height:1.3;}',   /* fx2 #35：頂端改小字（底部「套用到」保留） */
    '.ri .rph .back span{font-weight:400;color:var(--ri-text2);} .ri .rph .rpt{font:600 14px var(--sans,"Noto Sans TC",system-ui,sans-serif);color:var(--ri-ink);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0;padding-left:6px;border-left:1px solid var(--ri-line2);}',
    '.ri .rp>.rpb{flex:1;padding-bottom:var(--rpf-h,0px);} .ri .rp section{border-bottom:0;} .ri .rp section>h3{display:none;}',
    '.ri .rpf{position:sticky;bottom:0;z-index:var(--z-panel);background:var(--ri-panel);border-top:1px solid var(--ri-line);padding:8px 12px;display:flex;align-items:center;gap:10px;margin-top:auto;}',
    '.ri .rpf .scope{flex:1;display:flex;flex-direction:column;gap:2px;font-size:12.5px;color:var(--ri-text2);min-width:0;} .ri .rpf .scope div{display:flex;gap:12px;flex-wrap:wrap;}',
    '.ri .rpf .rd{display:inline-flex;align-items:center;gap:5px;border:0;background:transparent;color:var(--ri-text2);padding:0;font:13px var(--sans,"Noto Sans TC",system-ui,sans-serif);cursor:pointer;min-height:36px;} .ri .rpf .rd i{width:14px;height:14px;border-radius:7px;border:1.5px solid var(--ri-line2);display:inline-block;flex:none;} .ri .rpf .rd[aria-checked=true]{color:var(--ri-ink);} .ri .rpf .rd[aria-checked=true] i{border-color:var(--ri-accent);background:radial-gradient(var(--ri-accent) 0 38%,transparent 42%);}',
    '.ri .rpf .btn.pri{min-height:36px;padding:0 18px;}',
    /* W5 #20 變速曲線：預設格（小曲線示意）＋編輯畫布（log 刻度、1× 線、播放頭） */
    '.ri .scv-pre{display:grid;grid-template-columns:repeat(auto-fill,var(--tile-w,80px));justify-content:start;gap:var(--tile-gap,8px);margin:2px 0 8px;} .ri .scv-pre button{position:relative;aspect-ratio:1/1;width:var(--tile-w,80px);min-width:0;border:1px solid var(--ri-line2);border-radius:var(--ri-r);background:var(--ri-panel2);color:var(--ri-text2);cursor:pointer;padding:4px 2px 16px;} .ri .scv-pre button[aria-checked=true]{border-color:var(--ri-accent);box-shadow:0 0 0 1px var(--ri-accent);color:var(--ri-ink);} .ri .scv-pre svg{width:100%;height:100%;display:block;} .ri .scv-pre em{position:absolute;left:0;right:0;bottom:2px;font:11.5px var(--sans,"Noto Sans TC",system-ui,sans-serif);font-style:normal;text-align:center;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}',
    '.ri .scv{margin:0 0 8px;} .ri .scv canvas{display:block;width:100%;height:132px;border:1px solid var(--ri-line2);border-radius:var(--ri-r);background:var(--stage);cursor:crosshair;touch-action:none;} .ri .scv-bar{display:flex;align-items:center;gap:6px;margin-top:4px;font-size:12.5px;color:var(--ri-text2);font-variant-numeric:tabular-nums;} .ri .scv-bar .sp{flex:1;}',
    '.ri .soonbox{padding:16px 12px;color:var(--ri-mute);font-size:13.5px;line-height:1.7;}',
    '.ri .chipr{display:flex;gap:6px;flex-wrap:wrap;margin:2px 0 8px;} .ri .chipr button{height:36px;padding:0 11px;border:1px solid var(--ri-line2);border-radius:var(--ri-r);background:var(--ri-panel2);color:var(--ri-text2);font:13.5px var(--mono,Menlo,monospace);cursor:pointer;} .ri .chipr button[aria-checked=true]{background:var(--act-bg);color:var(--act-fg);font-weight:600;border-color:transparent;}',
    '@keyframes rkIn{from{transform:scale(1)}to{transform:scale(1.25)}} @keyframes rkOut{from{transform:scale(1.25)}to{transform:scale(1)}} @keyframes rkL{from{transform:scale(1.2) translateX(8%)}to{transform:scale(1.2) translateX(-8%)}} @keyframes rkR{from{transform:scale(1.2) translateX(-8%)}to{transform:scale(1.2) translateX(8%)}} @keyframes rkU{from{transform:scale(1.2) translateY(8%)}to{transform:scale(1.2) translateY(-8%)}} @keyframes rkD{from{transform:scale(1.2) translateY(-8%)}to{transform:scale(1.2) translateY(8%)}}',
    /* col1 調色頁：收合組（標題＝名稱＋改了幾條＋↺）、Log 還原列、風格 LUT 縮圖列、頁首開關／比對鈕、頁尾複製／貼上；關掉調色＝拉桿淡掉但看得到數值。
       colui（2026-11-29）：拉桿軌道畫漸層（顏色在 core/color_params.json 的 tracks，樣式 theme.css .prr.trk）；這一頁沒有關鍵影格＝拿掉空的 ◆ 欄，拉桿 103→171px；
       五組標題（Log 還原／基本／光線／色彩／風格）同一種：收合箭頭在名稱前、改了幾條在名稱後、整組 ↺ 在最右（跟每列 ↺ 同一欄）、每組上面一條線；
       數值沒改＝淡、改過＝亮；單位（級）不佔位（留在朗讀文字） */
    window.TLSHARED.COPAGE.css(),   /* intcol：調色頁樣式搬到 tlshared.js COPAGE.css（訪談右欄用同一份換範圍前綴） */
    '.ri details.adv{margin-top:8px;border-top:1px solid var(--ri-line);padding-top:4px;} .ri details.adv>summary{cursor:pointer;font-size:13px;color:var(--ri-text2);min-height:30px;display:flex;align-items:center;gap:6px;list-style:none;} .ri details.adv>summary::-webkit-details-marker{display:none;} .ri details.adv>summary::after{content:"";width:6px;height:6px;border-right:1.5px solid currentColor;border-bottom:1.5px solid currentColor;transform:rotate(-45deg);margin-left:4px;} .ri details.adv[open]>summary::after{transform:rotate(45deg);}',
    '.ri:has(>.rp:not([hidden]))>section{display:none;}',   /* fx2：子頁開著時，沒歸到格子的說明（整支影片「沒有選取」）不要壓在子頁上面 */
    '.ri.kpage section.kpg>h3{font-size:13px;color:var(--ri-ink);margin-bottom:8px;} .ri.kpage .kpg .fxg{flex:1;} .ri.kpage details.kfold{margin-top:0;border-top:0;padding-top:0;} .ri.kpage details.kfold>summary{font-size:13px;font-weight:600;color:var(--ri-ink);}',
    '.ri .arow{display:flex;align-items:center;gap:6px;min-height:40px;flex-wrap:wrap;} .ri .arow .chk{margin:0;} .ri .arow .sp{flex:1 1 4px;} .ri .arow .alab{font-size:13.5px;color:var(--ri-ink);} .ri .arow .alab2{font-size:13px;color:var(--ri-text2);} .ri .arow input[type=number]{width:4.4em;flex:none;text-align:right;} .ri .arow .unit{min-width:2.6em;} .ri .rp section:has(.arow){padding-top:2px;padding-bottom:2px;border-bottom:1px solid var(--ri-line);}',
    '.ri .cappg>.chk,.ri .cappg>.r2,.ri .capsty{padding-left:12px;padding-right:12px;}',   /* polish88 A12：字幕頁的標籤／勾選框與其他面板（section 12px）同左內距 */
    '.ri .captabs{display:flex;align-items:center;gap:2px;margin:0 0 8px;border-bottom:1px solid var(--ri-line);} .ri .captabs .qm{margin-left:auto;margin-right:2px;} .ri .captab{flex:none;height:30px;display:inline-flex;align-items:center;padding:0 10px;border:0;border-bottom:2px solid transparent;margin-bottom:-1px;background:transparent;color:var(--ri-mute);font:inherit;font-size:12.5px;cursor:pointer;} .ri .captab:hover{color:var(--ri-ink,var(--ink));} .ri .captab[aria-selected="true"]{color:var(--ri-ink,var(--ink));border-bottom-color:var(--accent);} .ri .captab:focus-visible{outline:2px solid var(--focus);outline-offset:-2px;} .ri .cappg[hidden]{display:none;} .ri .capgen{position:sticky;bottom:0;display:flex;flex-wrap:wrap;align-items:center;gap:8px;padding:8px 0 4px;background:var(--ri-panel);} .ri .capgen .btn[hidden]{display:none;} .ri .capgen .btn{min-height:36px;font-weight:600;} .ri .capgen .lab{margin-left:auto;} .ri .qm-t{white-space:pre-line;} .ri .thd .tbk{flex:none;width:32px;height:36px;min-height:36px;border:0;background:transparent;color:var(--ri-text2);border-radius:var(--ri-r);display:grid;place-items:center;cursor:pointer;padding:0;margin-left:-6px;} .ri .thd .tbk:hover{background:var(--ri-panel2);color:var(--ri-ink);} .ri .thd .tbk:focus-visible{outline:2px solid var(--focus);outline-offset:-2px;} .ri .thd .tbk svg{width:16px;height:16px;} .ri .ccdoc .cn svg{width:12px;height:12px;vertical-align:-2px;}',
    '.ri .capsv{display:flex;justify-content:flex-end;margin:0 0 4px;} .ri .capsv .btn.ic svg{width:16px;height:16px;}',
    '.ri .capg{display:grid;grid-template-columns:repeat(auto-fill,var(--tile-w,80px));justify-content:start;gap:var(--tile-gap,8px);margin:4px 0 8px;} .ri .capg .fc{position:relative;aspect-ratio:1/1;width:var(--tile-w,80px);min-width:0;border:1px solid var(--ri-line2);border-radius:var(--ri-r);background:var(--stage);display:flex;align-items:center;justify-content:center;overflow:hidden;cursor:pointer;padding:0 0 14px;} .ri .capg .fc[aria-checked=true]{border-color:var(--ri-accent);box-shadow:0 0 0 1px var(--ri-accent);} .ri .capg .fc:disabled{opacity:.45;cursor:default;} .ri .capg .lh-it>.fc{width:100%;} .ri .capg .fc{container-type:inline-size;} .ri .capg .fc .s{font-size:min(22px,calc((100cqw - 14px) / 3.4));line-height:1.1;white-space:nowrap;word-break:keep-all;flex:none;} .ri .capg .fc em{position:absolute;left:0;right:0;bottom:2px;text-align:center;font:11px var(--sans,"Noto Sans TC",system-ui,sans-serif);font-style:normal;color:var(--ri-mute);}',
    '.ri .ccdoc{border:1px solid var(--ri-line);border-radius:var(--ri-r);background:var(--ri-panel2);padding:4px 0;margin:4px 0 6px;} .ri .ccdoc .ccl{border:0;border-radius:0;margin:0;padding:2px 8px 4px;} .ri .ccdoc .ccl+.ccl{border-top:1px dashed var(--ri-line);} .ri .ccdoc .ccl.on{box-shadow:inset 3px 0 0 var(--ri-accent);} .ri .ccdoc .cch{display:flex;align-items:center;gap:6px;font-size:12px;color:var(--ri-mute);margin:2px 0;min-width:0;} .ri .ccdoc .cch [data-pick]{flex:1 1 auto;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;cursor:pointer;color:var(--ri-text2);} .ri .ccdoc .cch .tc{font:11.5px var(--mono,Menlo,monospace);} .ri .ccdoc .cch .btn{flex:none;} .ri .ccdoc .cln{display:grid;grid-template-columns:3.6em minmax(0,1fr) 24px 24px;gap:6px;align-items:baseline;padding:1px 0;} .ri .ccdoc .cln.m .ed{grid-column:2/-1;} .ri .ccdoc .cln .cn{font:11px var(--mono,Menlo,monospace);color:var(--ri-mute);text-align:right;user-select:none;} .ri .ccdoc .ed{display:block;min-height:1.6em;padding:1px 6px;border-radius:4px;outline:none;font-size:15px;line-height:1.6;color:var(--ri-ink);white-space:pre-wrap;word-break:break-word;cursor:text;} .ri .ccdoc .ed:hover{background:var(--ri-soft);} .ri .ccdoc .ed:focus{background:var(--ri-panel);box-shadow:0 0 0 1px var(--ri-accent);} .ri .ccdoc .ed:empty::before{content:attr(data-ph);color:var(--ri-mute);} .ri .ccdoc .cln.m .ed{color:var(--ri-text2);} .ri .ccdoc .cln.dim .ed{opacity:.5;} .ri .ccdoc .ed.saved{box-shadow:inset 0 -2px 0 var(--ri-ok);} .ri .ccdoc .cln .caeye{width:24px;min-width:0;height:22px;min-height:0;padding:0;align-self:center;opacity:0;} .ri .ccdoc .cln:hover .caeye,.ri .ccdoc .cln:focus-within .caeye,.ri .ccdoc .cln.hid .caeye{opacity:1;} .ri .ccdoc .cln.hid.cardl .ed{background:none;outline:1px dashed color-mix(in srgb,currentColor 45%,transparent);outline-offset:-1px;border-radius:3px;} .ri .ccdoc .cln.hid .ed{opacity:.6;background:repeating-linear-gradient(135deg,transparent 0 5px,color-mix(in srgb,currentColor 22%,transparent) 5px 6px);} .ri .cap1{display:flex;align-items:center;gap:8px;} .ri .cap1 .hint{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;margin:0;}',
    '.ri .ccl{border:1px solid var(--ri-line);border-radius:var(--ri-r);padding:2px 8px 8px;margin:6px 0;} .ri .ccl.on{border-color:var(--ri-accent);} .ri .ccl .sub3{margin:4px 0;} .ri .ccl textarea{min-height:40px;}',
    '.ri .r3 .rv{font:12.5px var(--mono,Menlo,monospace);color:var(--ri-text2);white-space:nowrap;}',
    '@container (max-width:300px){.ri .row{grid-template-columns:minmax(0,1fr) auto auto;} .ri .row label{grid-column:1/-1;} .ri .wins button{grid-template-columns:auto minmax(0,1fr);} .ri .wins .tag{grid-column:1/-1;justify-self:start;} .ri .seg{grid-template-columns:repeat(3,minmax(0,1fr));}}'
  ].join('\n');

  function injectCss() {
    if (document.getElementById('reel-insp-css')) return;
    var s = document.createElement('style'); s.id = 'reel-insp-css'; s.textContent = CSS;
    document.head.appendChild(s);
  }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function num(v, d) { v = Number(v); return isFinite(v) ? v : d; }
  function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }
  /* H1：版面座標畫布（overlay_gl.js；直式＝1080×1920、橫式＝1920×1080）；cy0＝新字卡預設高度 */
  function CV() { var c = window.ReelOverlay && window.ReelOverlay.canvas ? window.ReelOverlay.canvas() : { w: 1080, h: 1920, ar: 9 / 16, land: false }; c.cx = c.w / 2; c.cy = c.h / 2; c.cy0 = Math.round(c.h * 700 / 1920); return c; }
  function r3(v) { return Math.round(v * 1000) / 1000; }

  /* 時間碼：MM:SS:FF（≥1 小時 HH:MM:SS:FF） */
  function tc(t, fps) {
    fps = fps > 0 ? fps : 30; var nf = Math.max(1, Math.round(fps));
    var fr = Math.round(Math.max(0, t) * fps), f = fr % nf, s = Math.floor(fr / nf), m = Math.floor(s / 60), h = Math.floor(m / 60);
    function p(x) { return (x < 10 ? '0' : '') + x; }
    return (h ? h + ':' + p(m % 60) : p(m)) + ':' + p(s % 60) + ':' + p(f);
  }
  /* 解析：純數字＝秒；有小數點＝[時:]分:秒.小數；3 段＝分:秒:幀；4 段＝時:分:秒:幀；2 段＝分:秒 */
  function parseTc(str, fps) {
    str = String(str || '').trim().replace(/[，,；;]/g, '.').replace(/：/g, ':');
    if (!str) return NaN;
    fps = fps > 0 ? fps : 30; var nf = Math.max(1, Math.round(fps));
    var p = str.split(':');
    if (p.some(function (x) { return !/^\d*\.?\d*$/.test(x) || x === ''; })) return NaN;
    p = p.map(Number);
    if (p.length === 1) return p[0];
    if (/\./.test(str) || p.length === 2) { var s = 0; p.forEach(function (x) { s = s * 60 + x; }); return s; }
    if (p.length === 3) return p[0] * 60 + p[1] + Math.min(p[2], nf - 1) / fps;
    if (p.length === 4) return p[0] * 3600 + p[1] * 60 + p[2] + Math.min(p[3], nf - 1) / fps;
    return NaN;
  }
  function secs(t) { t = num(t, 0); return t >= 60 ? Math.floor(t / 60) + ':' + ('0' + (t % 60).toFixed(1)).slice(-4) : t.toFixed(1) + ' s'; }
  function mmss(t) { t = num(t, 0); var m = Math.floor(t / 60), s = t - m * 60; return m + ':' + (s < 10 ? '0' : '') + s.toFixed(1); }

  function flagList(f) { return String(f || '').split(/[|｜,，;；]+/).map(function (x) { return x.trim(); }).filter(Boolean); }
  function chipCls(f) { return /臉|face|自拍|selfie/i.test(f) ? 'face' : /模糊|過曝|過暗|晃|blur|dark/i.test(f) ? 'bad' : /複核|review|說話|speech/i.test(f) ? 'warn' : ''; }
  function chips(f) { var l = flagList(f); return l.length ? '<div class="chips" role="list" aria-label="' + LC.t('reel.x.insp.001') + '">' + l.map(function (x) { return '<span role="listitem" class="chip ' + chipCls(x) + '">' + esc(x) + '</span>'; }).join('') + '</div>' : ''; }
  function scoreHtml(s) { if (s == null || s === '' || !isFinite(Number(s))) return ''; s = Number(s); return '<span class="score ' + (s >= 7 ? 'hi' : s < 4 ? 'lo' : '') + '" title="' + LC.t('reel.x.insp.002') + '">' + (Math.round(s * 10) / 10) + '</span>'; }
  function baseName(rel) { rel = String(rel || ''); var i = Math.max(rel.lastIndexOf('/'), rel.lastIndexOf('\\')); return i >= 0 ? rel.slice(i + 1) : rel; }
  function dirName(rel) { rel = String(rel || ''); var i = Math.max(rel.lastIndexOf('/'), rel.lastIndexOf('\\')); return i >= 0 ? rel.slice(0, i) : ''; }
  function fileUrl(p) { if (!p) return ''; if (/^(file|https?|data):/.test(p)) return p; return 'file://' + (/^[A-Za-z]:/.test(p) ? '/' : '') + encodeURI(String(p).replace(/\\/g, '/')).replace(/#/g, '%23').replace(/\?/g, '%3F'); }

  /* 構圖範圍：zoom 1＝能塞進來源（旋轉校正後）的最大 9:16 框 */
  function boxFrac(m, zoom) {
    var W = num(m && (m.disp_w || m.w), 1080), H = num(m && (m.disp_h || m.h), 1920), a = CV().ar;
    var bw, bh; if (W / H > a) { bh = H; bw = H * a; } else { bw = W; bh = W / a; }
    zoom = Math.max(ZMIN, num(zoom, 1));
    return { w: bw / zoom / W, h: bh / zoom / H };
  }
  /* fx86：zoom 下限 0.25（<1＝縮小、露出背景）；框比來源大的那一軸上下限顛倒（畫面在框內移、不出框），中心再夾 0～1。同 monitor.js cropRect */
  var ZMAX = window.TLSHARED.ZMAX, ZMIN = 0.25, zcl = function (v, a, b) { return clamp(v, Math.min(a, b), Math.max(a, b)); };
  function clampCrop(m, c) {
    var z = clamp(num(c.zoom, 1), ZMIN, ZMAX), b = boxFrac(m, z);
    return { cx: r3(clamp(zcl(num(c.cx, 0.5), b.w / 2, 1 - b.w / 2), 0, 1)), cy: r3(clamp(zcl(num(c.cy, 0.5), b.h / 2, 1 - b.h / 2), 0, 1)), zoom: Math.round(z * 100) / 100 };
  }
  function faceCrop(m, bbox, zoom) {
    if (!bbox || bbox.length < 4) return null;
    return clampCrop(m, { cx: (bbox[0] + bbox[2]) / 2000, cy: (bbox[1] + bbox[3]) / 2000, zoom: zoom });
  }

  function mount(el, store) {
    injectCss();
    var id = 'ri' + (++uid);
    el.classList.add('ri');
    el.setAttribute('role', 'region');
    el.setAttribute('aria-label', LC.t('reel.insp.s.mount.01'));
    var key = null;        /* 目前畫的是哪個東西（kind:id），換了才重建 DOM */
    var CAT = null;        /* tb12：直式版面右半那一類（shell.js REEL_CATS）；null＝不過濾（標準版面，外觀不變） */
    var refs = {};
    /* 焦點在面板的按鈕／勾選框上時，空白鍵與 Enter 留給按鈕本身（不然外框會當成播放／加到故事並 preventDefault） */
    el.addEventListener('keydown', function (e) {
      var t = e.target;
      if ((e.key === ' ' || e.key === 'Enter') && !e.metaKey && !e.ctrlKey && !e.altKey && t && (t.tagName === 'BUTTON' || (t.tagName === 'INPUT' && t.type === 'checkbox'))) e.stopPropagation();
    });

    function media(mid) { return store.media ? store.media(mid) : ((store.data && store.data.media) || []).find(function (m) { return m.id === mid; }); }
    function story() { return store.story || []; }
    function item(sid) { return story().find(function (s) { return s.id === sid; }); }
    function fpsOf(m) { var f = num(m && m.fps, 0); return f > 0 && !(m && m.vfr) ? f : num(store.data && store.data.target && store.data.target.fps, 30); }   /* VFR／照片：用成片幀率當格 */
    function durOf(m) { if (m && m.kind === 'image') return 60; var d = num(m && m.dur, 0); return d > 0 ? d : 1e9; }   /* 照片一段最長 60 秒（同 reel_edit.py STILL_MAX） */
    function snap(t, fps) { return Math.round(t * fps) / fps; }
    function edit(label, fn, opts) { store.edit(label, fn, opts); }
    function capFontSel(k, label, withGlobal) {   /* 字幕字體下拉（2026-11-16）：第一項＝系統預設（單段另有「全域」）；只列適合字幕的內建字體（TLSHARED.fonts(true)）；資料夾沒放字體＝整列不出現 */
      var F = window.TLSHARED && window.TLSHARED.fonts(true) || [];   /* fx2 #17：沒有內建字體也出現（最後一項「加入字體…」） */
      return '<div class="r2"><span class="lab">' + LC.t('reel.x.insp.003') + '</span><div class="cfrow"><select class="btn" data-r="' + k + '" aria-label="' + label + '">' + (withGlobal ? '<option value="">' + LC.t('reel.x.insp.004') + '</option>' : '') + '<option value="' + (withGlobal ? '-' : '') + '">' + LC.t('reel.x.insp.005') + '</option>' + F.map(function (f) { return '<option value="' + esc(f.id) + '">' + esc(f.name) + '</option>'; }).join('') + '<option value="' + FONT_ADD + '">' + FA_TX.add + '</option></select>' + (withGlobal ? '' : '<button type="button" class="cfdel" data-k="' + k + '-del" hidden title="' + FA_TX.delCur + '" aria-label="' + FA_TX.delCur + '"><svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true"><path d="M4 4l8 8M12 4l-8 8"/></svg></button>') + '</div></div>';
    }
    /* fx2 #17 加入字體…（字卡與字幕的字體下拉最後一項）：選 .ttf／.otf → main.js 複製到 App 資料夾 fonts_user → 重新載入字體清單 → done(新字體 id) */
    var FONT_ADD = '__add';
    var FA_TX = {
      add: LC.t('reel.insp.fa.add'),                                 // 字體下拉最後一項 ≤6
      done: LC.t('reel.insp.fa.done'),   // 吐司 ≤30；{name}＝字體名稱
      bad: LC.t('reel.insp.fa.bad'),              // 吐司；{files}＝檔名（.ttc 一檔多字體也算）
      fail: LC.t('reel.insp.fa.fail'),                       // 吐司；{err}＝錯誤訊息
      del: LC.t('reel.insp.fa.del'),                        // 使用者字體旁 ✕ 的 aria-label／滑過說明；{name}＝字體名稱
      delCur: LC.t('reel.insp.fa.delCur'),                        // 字幕字體下拉旁 ✕ 的滑過說明 ≤10
      delDone: LC.t('reel.insp.fa.delDone'),   // 吐司（帶〔復原〕）
      delFail: LC.t('reel.insp.fa.delFail'),                      // 吐司
      undoFail: LC.t('reel.insp.fa.undoFail')                    // 吐司
    };
    function fat(k, o) { return String(FA_TX[k]).replace(/\{(\w+)\}/g, function (m, x) { return o && o[x] != null ? o[x] : m; }); }
    function fontAddFlow(done) {
      var call = store.call || (window.APP && function (c, a) { return window.APP.call(c, a); }); if (!call) return;
      Promise.resolve(call('font_add')).then(function (r) {
        if (!r || r.canceled) return;
        if (r.bad && r.bad.length && store.toast) store.toast(fat('bad', { files: r.bad.join(LC.t('reel.x.insp.127')) }));
        if (!r.ok) { if (r.error && store.toast) store.toast(fat('fail', { err: r.error })); return; }
        return window.TLSHARED.fontsLoad(call).then(function () { var e = r.added[0]; if (store.toast) store.toast(fat('done', { name: e.name })); window.TLSHARED.fontEnsure(e.id); done(e.id); });
      }).catch(function (e) { if (store.toast) store.toast(fat('fail', { err: String(e && e.message || e) })); });
    }
    /* fx2（2026-11-18 作者裁示）：刪除使用者字體＝移到垃圾桶＋吐司〔復原〕放回來；done()＝清單變了，呼叫端重建下拉 */
    function fontDelFlow(fid, done) {
      var call = store.call || (window.APP && function (c, a) { return window.APP.call(c, a); }); var e = window.TLSHARED.fontEntry(fid); if (!call || !e || !e.user) return;
      Promise.resolve(call('font_del', { id: fid })).then(function (r) {
        if (!r || !r.ok) { if (store.toast) store.toast(fat('delFail', { err: (r && r.error) || '?' })); return; }
        return window.TLSHARED.fontsLoad(call).then(function () {
          done();
          if (store.toast) store.toast(fat('delDone', { name: e.name }), { undo: 'font', ms: 5000, undoFn: function () {
            Promise.resolve(call('font_undel', { entry: r.entry })).then(function (u) { if (!u || !u.ok) { if (store.toast) store.toast(fat('undoFail', { err: (u && u.error) || '?' })); return; } return window.TLSHARED.fontsLoad(call).then(function () { window.TLSHARED.fontEnsure(fid); done(); }); });
          } });
        });
      }).catch(function (x) { if (store.toast) store.toast(fat('delFail', { err: String(x && x.message || x) })); });
    }
    function capFontSet(node, id, sys) { if (!node) return; var v = id || sys; node.value = v; if (node.value !== v) node.value = sys; }
    function capPresetOpts() { const T = window.TLSHARED && window.TLSHARED.capStyles(); return T ? T.order.map(function (k) { return [k, T.presets[k].label]; }) : [['clean', LC.t('reel.insp.s.capPresetOpts.01')]]; }   /* 字幕樣式選項＝core/caption_styles.json（跟訪談同名，2026-11-08） */
    function segH(k, opts, label) { return '<div class="seg segn" role="radiogroup" aria-label="' + label + '" data-r="' + k + '" style="grid-template-columns:repeat(' + opts.length + ',minmax(0,1fr))">' + opts.map(function (o) { return '<button type="button" role="radio" data-k="' + k + '-' + (o[0] || 'g') + '" data-v="' + o[0] + '" aria-checked="false">' + o[1] + '</button>'; }).join('') + '</div>'; }
    function segSet(node, v) { if (!node) return; var any = false; node.querySelectorAll('[data-v]').forEach(function (b) { var on = b.getAttribute('data-v') === String(v); if (on) any = true; b.setAttribute('aria-checked', on ? 'true' : 'false'); b.tabIndex = on ? 0 : -1; }); if (!any) { var f = node.querySelector('[data-v]'); if (f) f.tabIndex = 0; } }
    function segWire(node, onPick) {   /* 單選列：點／← → 選；onPick(value) */
      node.addEventListener('click', function (e) { var b = e.target.closest('[data-v]'); if (b && !b.disabled) onPick(b.getAttribute('data-v')); });
      node.addEventListener('keydown', function (e) {
        if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return; var bs = Array.prototype.slice.call(node.querySelectorAll('[data-v]')); var i = bs.indexOf(document.activeElement); if (i < 0) return;
        e.preventDefault(); e.stopPropagation(); var n = bs[(i + (e.key === 'ArrowRight' ? 1 : bs.length - 1)) % bs.length]; n.focus(); onPick(n.getAttribute('data-v'));
      });
    }
    /* 套用範圍「全部素材」開著時：這個面板的每次修改，同一個復原點裡複製到故事裡其他影像片段 */
    function editItem(label, sid, fn, opts) { edit(label, function (st) { var it = st.find(function (s) { return s.id === sid; }); if (!it) return; var on = T.all && T.kind === 'story' && FEAT[T.open], b4 = on ? snapF(it, T.open) : null; fn(it); if (on) spread(st, it, T.open, diffF(b4, snapF(it, T.open))); }, opts); }   /* audall U1：只把這次改到的欄位帶到其他段（原本整組蓋掉各段音量／靜音／淡入淡出／等化） */

    /* ── kacha-56 關鍵影格：片段（構圖 X／Y、縮放、音量）與字卡（位置 X／Y、字級、不透明度）。資料格式與補間公式在 tlshared.js 的 KF；
          每個屬性一列：上一個／下一個關鍵影格（跳播放頭）、◆＝在播放頭加／刪、目前值（補間後）、補間方式（只有播放頭正好在關鍵影格上才出現）。
          其他面板調整同一個屬性時：已有關鍵影格＝自動在播放頭新增／更新（setProps），沒有＝照舊改靜態值。 ── */
    var KFN = window.TLSHARED.KF;
    function kfObj(kind, kid) { return kind === 'card' ? cd(kid) : item(kid); }
    function kfNow(kind, kid) { return kind === 'card' ? store.kfTc(kid) : store.kfT(kid); }
    function kfBase(kind, kid) { if (kind === 'card') { var c = cd(kid); return c ? num(c.start_s, 0) : 0; } var L = store.layoutOf(store.story), i = store.story.findIndex(function (x) { return x.id === kid; }); return i >= 0 ? L[i].t : 0; }
    function kfFmt(P, v) { return P.k === 'gain_db' ? (v > 0 ? '+' : '') + v.toFixed(1) + ' dB' : P.k === 'zoom' ? v.toFixed(2) + '×' : P.k === 'opacity' ? Math.round(v * 100) + '%' : P.k === 'rot' ? v.toFixed(1) + '°' : P.max > 100 ? Math.round(v) + '' : v.toFixed(3); }
    var PR = window.TLSHARED.PROP;
    /* P2b：每個有 data-p 的屬性列畫 ◆ 三狀態（CapCut）＋頂列「N 個關鍵影格」；關鍵影格格的列＝各屬性的 propRow（拉桿轉送到構圖／音量／字卡面板的同一支拉桿，行為一致） */
    var KF_BASE = { story: { cx: 'cxr', cy: 'cyr', zoom: 'zoomr', rot: 'rotr' }, card: { x: 'k-x', y: 'k-y', size: 'k-size', opacity: 'k-op', rot: 'k-rot' } };
    function kfRowsHtml(kind, D) { return KFN.PROPS[kind].map(function (P) { var b = D[KF_BASE[kind][P.k]]; return b ? PR.row(Object.assign({}, b, { k: 'kf-' + P.k })).replace('class="prr', 'class="prr kfr') : ''; }).join(''); }
    function kfWire(kind) {   /* 關鍵影格格的拉桿 → 轉送給原本那支拉桿（同一套 live／寫入／自動打點） */
      if (!refs.kfrows) return;
      refs.kfrows.querySelectorAll('.prr[data-p]').forEach(function (row) {
        var r = row.querySelector('input[type=range]'), bk = KF_BASE[kind][row.getAttribute('data-p')], base = bk && el.querySelector('.prr[data-pr="' + bk + '"] input[type=range]'); if (!base) return;
        PR.bind(row, Object.assign({}, PR.def(base.closest('.prr')), { k: 'kf-' + row.getAttribute('data-p') }));
        ['input', 'change'].forEach(function (ev) { r.addEventListener(ev, function () { base.value = r.value; base.dispatchEvent(new Event(ev, { bubbles: true })); }); });
      });
    }
    function kfPaint() {
      var sel = store.sel || {}; if (sel.kind !== 'story' && sel.kind !== 'card') return; var o = kfObj(sel.kind, sel.id); if (!o) return; var t = kfNow(sel.kind, sel.id);
      el.querySelectorAll('.prr[data-p]').forEach(function (row) { var p = row.getAttribute('data-p'); PR.kf(row, { n: KFN.list(o, p).length, on: KFN.near(o, p, t) >= 0, prev: !!KFN.prev(o, p, t), next: !!KFN.next(o, p, t) }); });
      var n = KFN.count(o);
      el.querySelectorAll('[data-r2="kfn"]').forEach(function (x) { x.hidden = !n; x.textContent = LC.t('reel.insp.c.kfPaint.01', { n: n + '' }); });
      el.querySelectorAll('[data-k="kfclr"]').forEach(function (b) { b.hidden = !n; if (!n) b.removeAttribute('data-arm'); });
      if (refs.kfst) refs.kfst.textContent = n ? LC.t('reel.insp.c.kfPaint.02', { n: n + '' }) : '';
      tv('kf', n ? String(n) : '', !!n, n ? LC.t('reel.insp.c.kfPaint.01', { n: n + '' }) : LC.t('reel.insp.s.kfPaint.01'));
    }
    function kfFill() {
      var sel = store.sel || {}; if (sel.kind !== 'story' && sel.kind !== 'card') return; var o = kfObj(sel.kind, sel.id); if (!o) return; var t = kfNow(sel.kind, sel.id);
      if (refs.kfrows) refs.kfrows.querySelectorAll('.prr[data-p]').forEach(function (row) {
        var p = row.getAttribute('data-p'), r = row.querySelector('input[type=range]'), bk = KF_BASE[sel.kind][p], base = bk && el.querySelector('.prr[data-pr="' + bk + '"] input[type=range]');
        if (base) { if (r.min !== base.min) r.min = base.min; if (r.max !== base.max) r.max = base.max; r.disabled = base.disabled; }
        if (document.activeElement !== r) r.value = KFN.value(sel.kind, o, p, t);
      });
      kfPaint();
    }
    function kfEdit(kind, kid, label, fn) { if (kind === 'story') store.edit(label, function (st) { var x = st.find(function (k) { return k.id === kid; }); if (x) fn(x); }); else editCd(label, kid, fn); }
    function kfClick(e) {
      var b = e.target.closest('[data-kf]'); if (!b || !el.contains(b) || b.disabled) return; var row = b.closest('[data-p]'); if (!row) return;
      var p = row.getAttribute('data-p'), sel = store.sel || {}, kind = sel.kind; if (kind !== 'story' && kind !== 'card') return;
      var kid = sel.id, o = kfObj(kind, kid), act = b.getAttribute('data-kf'); if (!o) return; var t = kfNow(kind, kid);
      if (act === 'prev' || act === 'next') { var q = act === 'prev' ? KFN.prev(o, p, t) : KFN.next(o, p, t); if (q && store.setTime) store.setTime(Math.round((kfBase(kind, kid) + q.t) * 1000) / 1000); return; }
      if (act !== 'tog') return;
      var v = KFN.value(kind, o, p, t), had = KFN.near(o, p, t) >= 0;
      kfEdit(kind, kid, had ? LC.t('reel.insp.s.kfClick.01') : LC.t('reel.insp.s.kfClick.02'), function (x) { var j = KFN.near(x, p, t); if (j >= 0) KFN.remove(x, p, j); else KFN.upsert(x, p, t, v); });
    }
    el.addEventListener('click', kfClick);
    /* 右鍵 ◆（或焦點在 ◆ 上按選單鍵）＝緩動選單：線性／緩入／緩出／緩入緩出（這一點到下一點） */
    el.addEventListener('contextmenu', function (e) {
      var b = e.target.closest && e.target.closest('[data-kf="tog"]'); if (!b || !el.contains(b)) return; var row = b.closest('[data-p]'), sel = store.sel || {}, kind = sel.kind; if (!row || (kind !== 'story' && kind !== 'card')) return;
      e.preventDefault(); var p = row.getAttribute('data-p'), kid = sel.id, o = kfObj(kind, kid), t = kfNow(kind, kid), j = o ? KFN.near(o, p, t) : -1;
      if (j < 0) { if (store.toast) store.toast(LC.t('reel.insp.s.mount.02')); return; }
      var r = b.getBoundingClientRect(); PR.easeMenu(e.clientX || r.left, e.clientY || r.bottom, o.kf[p][j].ease, function (ez) { kfEdit(kind, kid, LC.t('reel.insp.c.mount.01', { v: (PR.EASE[ez][0]) + '' }), function (x) { var k = KFN.near(x, p, t); if (k >= 0) x.kf[p][k].ease = ez; }); }, LC.t('reel.insp.s.mount.03'));
    });
    /* 頂列「清除全部」：按一下變紅「確定清除？」、3 秒內再按一下才清（一個復原點） */
    el.addEventListener('click', function (e) {
      var b = e.target.closest && e.target.closest('[data-k="kfclr"]'); if (!b || !el.contains(b)) return; var sel = store.sel || {}, kind = sel.kind; if (kind !== 'story' && kind !== 'card') return;
      if (b.getAttribute('data-arm') !== '1') { b.setAttribute('data-arm', '1'); b.textContent = LC.t('reel.insp.s.mount.04'); clearTimeout(b._t); b._t = setTimeout(function () { b.removeAttribute('data-arm'); b.textContent = LC.t('reel.insp.s.mount.05'); }, 3000); return; }
      clearTimeout(b._t); b.removeAttribute('data-arm'); b.textContent = LC.t('reel.insp.s.mount.05'); var n = KFN.count(kfObj(kind, sel.id));
      kfEdit(kind, sel.id, LC.t('reel.insp.s.mount.06'), function (x) { delete x.kf; }); if (store.toast) store.toast(LC.t('reel.insp.c.mount.02', { n: n + '', MOD: MOD + '' }));
    });
    /* 快捷鍵（keymap.js kfToggle／kfPrev／kfNext，只在短片頁）：加／刪＝播放頭上有關鍵影格就刪掉這一格的全部，沒有就在播放頭加（打開的面板裡能做關鍵影格的屬性；
       沒打開或在關鍵影格格＝已經有關鍵影格的屬性；都沒有＝片段的構圖 X／Y／縮放、字卡的位置 X／Y）；上一個／下一個＝這個選取所有屬性裡最近的一點 */
    function kfKey(act) {
      var sel = store.sel || {}, kind = sel.kind; if (kind !== 'story' && kind !== 'card') { if (store.toast) store.toast(LC.t('reel.insp.s.kfKey.01')); return true; }
      var kid = sel.id, o = kfObj(kind, kid); if (!o) return false; var t = kfNow(kind, kid), ks = Object.keys(o.kf || {});
      if (act === 'prev' || act === 'next') {
        var best = null; ks.forEach(function (p) { var q = act === 'prev' ? KFN.prev(o, p, t) : KFN.next(o, p, t); if (q && (!best || (act === 'prev' ? q.t > best.t : q.t < best.t))) best = q; });
        if (best && store.setTime) store.setTime(Math.round((kfBase(kind, kid) + best.t) * 1000) / 1000); else if (store.toast) store.toast(act === 'prev' ? LC.t('reel.insp.s.kfKey.02') : LC.t('reel.insp.s.kfKey.03')); return true;
      }
      var at = ks.filter(function (p) { return KFN.near(o, p, t) >= 0; }), props = at;
      if (!at.length) {
        var pn = T.open && T.open !== 'kf' ? el.querySelector('[data-panel="' + T.open + '"]') : null;
        props = pn ? Array.prototype.map.call(pn.querySelectorAll('.prr[data-p]'), function (r) { return r.getAttribute('data-p'); }) : [];
        if (!props.length) props = ks.filter(function (p) { return KFN.has(o, p); });
        if (!props.length) props = kind === 'story' ? ['cx', 'cy', 'zoom'] : ['x', 'y'];
      }
      var vals = {}; props.forEach(function (p) { vals[p] = KFN.value(kind, o, p, t); });
      var label = at.length ? LC.t('reel.insp.s.kfClick.01') : LC.t('reel.insp.s.kfClick.02');
      kfEdit(kind, kid, label, function (x) { props.forEach(function (p) { if (at.length) { var j = KFN.near(x, p, t); if (j >= 0) KFN.remove(x, p, j); } else KFN.upsert(x, p, t, vals[p]); }); });
      if (store.toast) store.toast(LC.t('reel.insp.c.kfKey.01', { label: label + '', join: props.map(function (p) { return (KFN.prop(kind, p) || {}).name || p; }).join(LC.t('reel.x.insp.127')) + '', MOD: MOD + '' }));
      return true;
    }
    if (store.act) { store.act('kf.toggle', function () { return kfKey('tog'); }); store.act('kf.prev', function () { return kfKey('prev'); }); store.act('kf.next', function () { return kfKey('next'); }); }
    var kfLast = 0; store.on('time', function () {   /* 播放頭動：有關鍵影格的選取，面板上的目前值／◆ 跟著（約 10 次／秒，不拖慢監視器） */
      var sel = store.sel || {}; if (sel.kind !== 'story' && sel.kind !== 'card') return; var o = kfObj(sel.kind, sel.id); if (!o || !KFN.any(o)) return;
      var n = performance.now(); if (n - kfLast < 90) return; kfLast = n; fill();
    });
    var KF_HINT = '<div class="hint">' + LC.t('reel.x.insp.032') + '</div>';

    /* ── kacha-49 第④批：ICON 格 → 設定面板（片段、音樂、旁白、字卡共用同一套） ── */
    var I24 = {
      copwr: '<path d="M12 2v10"/><path d="M18.4 6.6a9 9 0 1 1-12.77.04"/>', cosplit: '<rect width="18" height="18" x="3" y="3" rx="2"/><path d="M12 3v18"/>', cowb: '<path d="m12 9-8.414 8.414A2 2 0 0 0 3 18.828v1.344a2 2 0 0 1-.586 1.414A2 2 0 0 1 3.828 21h1.344a2 2 0 0 0 1.414-.586L15 12"/><path d="m18 9 .4.4a1 1 0 1 1-3 3l-3.8-3.8a1 1 0 1 1 3-3l.4.4 3.4-3.4a1 1 0 1 1 3 3z"/><path d="m2 22 .414-.414"/>', cox: '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',   /* color2：Lucide（ISC）columns-2／pipette／x 官方 path */ cocmp: '<circle cx="12" cy="12" r="10"/><path d="M12 18a6 6 0 0 0 0-12v12z"/>', cosave: '<path d="m19 21-7-4-7 4V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v16z"/><path d="M12 7v6M15 10H9"/>', cocopy: '<rect width="14" height="14" x="8" y="8" rx="2" ry="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/>', copaste: '<path d="M15 2H9a1 1 0 0 0-1 1v2c0 .6.4 1 1 1h6c.6 0 1-.4 1-1V3c0-.6-.4-1-1-1Z"/><path d="M8 4H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2"/><path d="M16 4h2a2 2 0 0 1 2 2v2"/><path d="M11 14h10"/><path d="m17 10 4 4-4 4"/>', colut: '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/><path d="M9 15h6"/><path d="M12 18v-6"/>',   /* col1：Lucide（ISC）power／contrast／copy／clipboard-paste／file-plus 官方 path */
      tgt: '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l3 2M9 2h6"/>', cap: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M7 14h4M13 14h4M7 10h10"/>', card: '<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M8 9h8M8 13h5"/>',
      plat: '<rect x="7" y="2" width="10" height="20" rx="2"/><path d="M11 18h2"/>', asp: '<rect x="3" y="6" width="10" height="14" rx="1.5"/><rect x="15" y="3" width="6" height="8" rx="1.5"/>', duck: '<path d="M4 9v6h4l5 4V5L8 9z"/><path d="M17 12h4"/>', ln: '<path d="M3 12h2M7 8v8M11 5v14M15 8v8M19 10v4"/>', mfi: '<path d="M4 18L20 6"/><path d="M4 18h16"/>', cov: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 16l5-4 4 3 3-2 6 4"/><circle cx="9" cy="9.5" r="1"/>',
      kf: '<path d="M12 4l7 8-7 8-7-8z"/>', crop: '<path d="M6 2v14a2 2 0 002 2h14M2 6h14a2 2 0 012 2v14"/>', speed: '<path d="M4 17a8 8 0 1116 0"/><path d="M12 17l4-5"/>',
      vol: '<path d="M4 9v6h4l5 4V5L8 9z"/><path d="M16.5 9a4 4 0 010 6M19 7a7 7 0 010 10"/>', aud: '<path d="M4 9v6h4l5 4V5L8 9z"/><path d="M16.5 9a4 4 0 010 6M19 7a7 7 0 010 10"/>', color: '<path d="M12 3s6 6.5 6 11a6 6 0 01-12 0c0-4.5 6-11 6-11z"/>',
      motion: '<rect x="4" y="4" width="16" height="16" rx="2"/><path d="M9 15l6-6M10 9h5v5"/>', frame: '<rect x="3" y="4" width="18" height="16" rx="2"/><rect x="7" y="8" width="10" height="8" rx="2"/>',
      trans: '<rect x="3" y="6" width="8" height="12" rx="1.5"/><rect x="13" y="6" width="8" height="12" rx="1.5"/>', kf: '<path d="M12 3l7 9-7 9-7-9z"/>',
      beauty: '<circle cx="12" cy="12" r="8"/><path d="M9 10h.01M15 10h.01M9 15c1.5 1.5 4.5 1.5 6 0"/>', skin: '<circle cx="12" cy="12" r="8"/><path d="M9 10h.01M15 10h.01M9 15c1.5 1.5 4.5 1.5 6 0"/><path d="M17.5 3.5l1 2 2 1-2 1-1 2-1-2-2-1 2-1z"/>', inout: '<path d="M8 4H5v16h3M16 4h3v16h-3M10 12h4"/>',
      swap: '<path d="M4 8h13l-3-3M20 16H7l3 3"/>', info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.01"/>',
      text: '<path d="M5 6V4h14v2M12 4v16M9 20h6"/>', style: '<path d="M4 20l6-16h1l6 16M7 14h8"/><path d="M18 4v6"/>', fx: '<path d="M5 19L15 9M14 4l1 2 2 1-2 1-1 2-1-2-2-1 2-1z"/>',
      pos: '<path d="M3 12h18M8 7l-5 5 5 5M16 7l5 5-5 5"/>', beat: '<path d="M4 12h3l2-6 4 12 2-6h5"/>', grid: '<path d="M4 4v16M10 4v16M16 4v16M4 12h18"/>',
      pencil: '<path d="M4 20l1-4L16 5l3 3L8 19z"/><path d="M14 7l3 3"/>', back: '<path d="M15 5l-7 7 7 7"/>', trash: '<path d="M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13"/>'
    };
    /* W5 #20：預設格的小曲線（log 刻度，中線＝1×） */
    function scvMini(pts) {
      var SC = window.TLSHARED.SPEEDCURVE, W = 60, H = 26, y = function (v) { return 2 + (1 - (Math.log2(v) + 3.3219) / 6.6439) * (H - 4); }, d = '';
      if (pts) for (var i = 0; i <= 30; i++) { var u = i / 30; d += (i ? 'L' : 'M') + (u * W).toFixed(1) + ' ' + y(SC.v(pts, u)).toFixed(1); }
      return '<svg viewBox="0 0 ' + W + ' ' + H + '" aria-hidden="true" preserveAspectRatio="none"><path d="M0 ' + y(1).toFixed(1) + 'H' + W + '" stroke="currentColor" stroke-opacity=".25" stroke-dasharray="2 2" fill="none"/>' + (pts ? '<path d="' + d + '" stroke="currentColor" stroke-width="1.6" fill="none"/>' : '<path d="M22 13h16" stroke="currentColor" stroke-width="1.6"/>') + '</svg>';
    }
    function svgI(n) { return '<svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><g transform="scale(0.6667)">' + I24[n] + '</g></svg>'; }   /* P2b：viewBox 16（rules：圖示 SVG 16）；路徑沿用 24 格線、縮 2/3，16px 顯示時線寬＝1.6px */
    /* 每種選取的格子：[名稱鍵, 顯示名, 放進面板的 section（h3 id 尾碼）, 樣式（dim＝虛線不常用／soon＝即將加入）] */
    /* W10：整支影片「音訊」格的分區（依序排在面板裡）：[鍵, 標題, 放進來的 section]。之後加「自動聲音調整」＝在這裡加一列＋buildSettings 加一個 section（例：['auto', '自動調整', ['sau']]），格子與面板不用改 */
    /* 右欄介面文字（W10 新增／改動的；規則 19：集中、1.0 抽語言檔）。鍵＝用途；格子名 ≤6 字、不加括號；{n}／{fps} 是佔位符（txf 代入），不拼接 */
    /* icon88：右欄動作按鈕只留 icon，文字（label＝aria-label、tip＝title）都在這張表。ib(資料鍵, icon 名, 額外 class, 額外屬性) 產生按鈕；icon 在 shell.js 的 window.ReelIcon。 */
    var IB_TX = {
      kfclr: [LC.t('reel.insp.ib.kfclr.0'), ''], scvDel: [LC.t('reel.insp.ib.scvDel.0'), LC.t('reel.insp.ib.scvDel.1')], scvClr: [LC.t('reel.insp.ib.scvClr.0'), LC.t('reel.insp.ib.scvClr.1')], center: [LC.t('reel.insp.ib.center.0'), ''],
      face: [LC.t('reel.insp.ib.face.0'), ''], cmpick: [LC.t('reel.insp.ib.cmpick.0'), ''], cmface: [LC.t('reel.insp.ib.cmface.0'), ''], cmpcancel: [LC.t('reel.insp.ib.cmpcancel.0'), ''], skpick: [LC.t('reel.insp.ib.skpick.0'), ''], skauto: [LC.t('reel.insp.ib.skauto.0'), ''],
      addall: [LC.t('reel.insp.ib.addall.0'), LC.t('reel.insp.ib.addall.1')], addall0: [LC.t('reel.insp.ib.addall0.0'), ''], mbeat: [LC.t('reel.insp.ib.mbeat.0'), ''], mgrid: [LC.t('reel.insp.ib.mgrid.0'), ''], mfit: [LC.t('reel.insp.ib.mfit.0'), ''],
      sorig: [LC.t('reel.insp.ib.sorig.0'), ''], ldrun: [LC.t('reel.insp.ib.ldrun.0'), ''], covset: [LC.t('reel.insp.ib.covset.0'), LC.t('reel.insp.ib.covset.1')], covclr: [LC.t('reel.insp.ib.covclr.0'), LC.t('reel.insp.ib.covclr.1')],
      kfclrCard: [LC.t('reel.insp.ib.kfclrCard.0'), ''], sbwdef: [LC.t('reel.insp.ib.sbwdef.0'), ''], fill: [LC.t('reel.insp.ib.fill.0'), LC.t('reel.insp.ib.fill.1')], asr: [LC.t('reel.insp.ib.asr.0'), LC.t('reel.insp.ib.asr.1')], caadd: [LC.t('reel.insp.ib.caadd.0'), LC.t('reel.insp.ib.caadd.1')],
      restyle: [LC.t('reel.insp.ib.restyle.0'), LC.t('reel.insp.ib.restyle.1')], remove: [LC.t('reel.insp.ib.remove.0'), ''], mremove: [LC.t('reel.insp.ib.mremove.0'), ''], vremove: [LC.t('reel.insp.ib.vremove.0'), ''], done: [LC.t('reel.insp.ib.done.0'), ''] };
    function ib(tk, icon, k, cls, attr, tipOv, labOv) { var t = IB_TX[tk] || [tk, '']; var lab = labOv || t[0], tip = tipOv || t[1] || lab; return '<button type="button" class="btn ic' + (cls ? ' ' + cls : '') + '" data-k="' + k + '"' + (attr || '') + ' title="' + esc(tip) + '" aria-label="' + esc(lab) + '">' + window.ReelIcon(icon) + '</button>'; }
    function setLab(b, lab, tip) { if (!b) return; b.setAttribute('aria-label', lab); b.title = tip || lab; }
    var IN_TX = {
      aud: LC.t('reel.insp.in.aud'),                                  // 音訊格名（整支影片／片段／音樂／旁白）≤6
      audTip: LC.t('reel.insp.in.audTip'),            // 整支影片音訊格滑過說明
      musVolTip: LC.t('reel.insp.in.musVolTip'),   // 音樂的音訊格滑過說明
      secOrig: LC.t('reel.insp.in.secOrig'), secDuck: LC.t('reel.insp.in.secDuck'), secLn: LC.t('reel.insp.in.secLn'),   // 音訊格分區（AUD）名 ≤6；也用在格子 tooltip
      lnCheck: LC.t('reel.insp.in.lnCheck'),                          // 分區標題 ≤6
      origAll: LC.t('reel.insp.in.origAll'),                      // 原始聲音分區按鈕 ≤6
      origAllTip: LC.t('reel.insp.in.origAllTip'),
      duck: LC.t('reel.insp.in.duck'), duckTip: LC.t('reel.insp.in.duckTip'),   // 拉桿列名 ≤6／整列滑過說明
      duckLv: [LC.t('reel.insp.in.duckLv.0'), LC.t('reel.insp.in.duckLv.1'), LC.t('reel.insp.in.duckLv.2'), LC.t('reel.insp.in.duckLv.3'), LC.t('reel.insp.in.duckLv.4')], duckDb: [null, -6, -10, -16, -24], duckUndo: LC.t('reel.insp.in.duckUndo'),   // rv89：拉桿 5 格（0＝關）；dB 只在格子 tooltip
      lnName: LC.t('reel.insp.in.lnName'), lnUndo: LC.t('reel.insp.in.lnUndo'), lnAria: LC.t('reel.insp.in.lnAria'),   // fx2 #19：「響度標準化」改「音量標準化」（作者）；勾選 ≤6／復原名／前綴 ≤2／aria
      duckAria: LC.t('reel.insp.in.duckAria'),     // aria
      lnLv: [LC.t('reel.insp.in.lnLv.0'), LC.t('reel.insp.in.lnLv.1'), LC.t('reel.insp.in.lnLv.2'), LC.t('reel.insp.in.lnLv.3'), LC.t('reel.insp.in.lnLv.4'), LC.t('reel.insp.in.lnLv.5')], lnLu: [null, -18, -16, -14, -11, -9],   // rv89：音量標準化拉桿 6 格（0＝關）
      lnTip: [LC.t('reel.insp.in.lnTip.0'), LC.t('reel.insp.in.lnTip.1'), LC.t('reel.insp.in.lnTip.2'), LC.t('reel.insp.in.lnTip.3'), LC.t('reel.insp.in.lnTip.4'), LC.t('reel.insp.in.lnTip.5')],
      ldRun: LC.t('reel.insp.in.ldRun'), ldAgain: LC.t('reel.insp.in.ldAgain'), ldBusy: LC.t('reel.insp.in.ldBusy'), ldTip: LC.t('reel.insp.in.ldTip'),   // 量測鈕 ≤4／滑過說明
      ldNone: LC.t('reel.insp.in.ldNone'), ldNoNorm: LC.t('reel.insp.in.ldNoNorm'),               // LUFS 單位滑過說明
      stDuckOff: LC.t('reel.insp.in.stDuckOff'), stLnOff: LC.t('reel.insp.in.stLnOff'), stOff: LC.t('reel.insp.in.stOff'),   // 格下狀態（最精簡）≤4
      stDb: '{lv}', stLu: '{lv}',                 // 格下狀態 ≤6
      tipDb: LC.t('reel.insp.in.tipDb'), tipLufs: LC.t('reel.insp.in.tipLufs'),         // 格子 tooltip 裡的值
      aspMulti: LC.t('reel.insp.in.aspMulti'), aspAria: LC.t('reel.insp.in.aspAria'),   // 輸出比例標題右側淡字／aria-label
      c2On: LC.t('reel.insp.in.c2On'), c2OnTip: LC.t('reel.insp.in.c2OnTip'),     // 字卡樣式勾選 ≤6／滑過說明
      srcMain: LC.t('reel.insp.in.srcMain'),                            // 聲音來源分段鈕 ≤6
      addPhoto: LC.t('reel.insp.in.addPhoto'), addPhotoTip: LC.t('reel.insp.in.addPhotoTip'),   // 素材照片按鈕 ≤6／滑過說明
      asrAll: LC.t('reel.insp.in.asrAll'), asrAllTip: LC.t('reel.insp.in.asrAllTip'),   // 字幕面板主按鈕 ≤6／滑過說明
      stDiff: LC.t('reel.insp.in.stDiff'), stDiffTip: LC.t('reel.insp.in.stDiffTip'),   // fx2 #20 整支影片格下小字 ≤4／tooltip
      allMark: LC.t('reel.insp.in.allMark'),                       // fx2 #35「全部素材」模式子頁標題列右側小字（取代橘色標籤）≤8；{n}＝段數
      backAll: LC.t('reel.insp.in.backAll'), backTip: LC.t('reel.insp.in.backTip'),   // fx2 #14：子頁標題列左上返回鈕 ≤4／滑過說明（不用括號）
      frames: LC.t('reel.insp.in.frames'),                   // 片段長度狀態列
      photoMax: LC.t('reel.insp.in.photoMax'),                  // 片段長度狀態列（照片）
      /* 0.5.87 磨皮 BETA（decisions 2026-11-18 作者裁示 ③④）：一般＝開關＋預設組＋強度＋修瑕疵＋銳利；細／中／大／門檻／寬容度收進「進階」（預設收起） */
      kbAmt: LC.t('reel.insp.in.kbAmt'), kbAria: LC.t('reel.insp.in.kbAria'), kbLv: [LC.t('reel.insp.in.kbLv.0'), LC.t('reel.insp.in.kbLv.1'), LC.t('reel.insp.in.kbLv.2'), LC.t('reel.insp.in.kbLv.3')], kbZoomTip: LC.t('reel.insp.in.kbZoomTip'), kbPanTip: LC.t('reel.insp.in.kbPanTip'),   // rv89：動態幅度 0.02～0.5，文字等級；倍數放 tooltip
      kbTip: LC.t('reel.insp.in.kbTip'), kbHint: LC.t('reel.insp.in.kbHint'),   // mot88：動態格（同轉場格）
      skTitle: LC.t('reel.insp.in.skTitle'), skBeta: LC.t('reel.insp.in.skBeta'),               // 區塊標題＋小標
      skTile: LC.t('reel.insp.in.skTile'), skTileTip: LC.t('reel.insp.in.skTileTip'),   // 格子名 ≤6／tooltip
      skOn: LC.t('reel.insp.in.skOn'),                              // 開關 ≤6
      skAmt: LC.t('reel.insp.in.skAmt'), skSharp: LC.t('reel.insp.in.skSharp'),                // propRow 標籤 ≤4
      skBlem: LC.t('reel.insp.in.skBlem'), skBlemTip: LC.t('reel.insp.in.skBlemTip'), skHelpAria: LC.t('reel.insp.in.skHelpAria'), skBlemOff: LC.t('reel.insp.in.skBlemOff'),   // 開關 ≤4／問號 tooltip（作者裁示 ④ 痣提醒保留在這）
      skLv: [LC.t('reel.insp.in.skLv.0'), LC.t('reel.insp.in.skLv.1'), LC.t('reel.insp.in.skLv.2'), LC.t('reel.insp.in.skLv.3'), LC.t('reel.insp.in.skLv.4')],   // 強度文字等級：0／1–25／26–50／51–75／76–100
      skAdv: LC.t('reel.insp.in.skAdv'), skFine: LC.t('reel.insp.in.skFine'), skMed: LC.t('reel.insp.in.skMed'), skLarge: LC.t('reel.insp.in.skLarge'), skThr: LC.t('reel.insp.in.skThr'), skLat: LC.t('reel.insp.in.skLat'),   // 進階摺疊與四條＋寬容度 ≤4
      skAdvHint: LC.t('reel.insp.in.skAdvHint'),
      skStOff: LC.t('reel.insp.in.skStOff'), skStBusy: LC.t('reel.insp.in.skStBusy'), skStNoFace: LC.t('reel.insp.in.skStNoFace'),   // 標題右側狀態 ≤6
      skNoFace: LC.t('reel.insp.in.skNoFace'),
      skImage: LC.t('reel.insp.in.skImage'),
      skNoEngine: LC.t('reel.insp.in.skNoEngine'),
      skNoFx: LC.t('reel.insp.in.skNoFx'),
      skMoving: LC.t('reel.insp.in.skMoving'),
      skHint: LC.t('reel.insp.in.skHint'),
      skErr: LC.t('reel.insp.in.skErr'),
      skPick: LC.t('reel.insp.in.skPick'), skPickBtn: LC.t('reel.insp.in.skPickBtn'), skAuto: LC.t('reel.insp.in.skAuto'),   // 進階：膚色範圍列標籤 ≤4／按鈕 ≤4
      skPickTip: LC.t('reel.insp.in.skPickTip'), skAutoTip: LC.t('reel.insp.in.skAutoTip'),
      skPickHint: LC.t('reel.insp.in.skPickHint'),
      skPickOn: LC.t('reel.insp.in.skPickOn'), skPickBusy: LC.t('reel.insp.in.skPickBusy'), skPickFail: LC.t('reel.insp.in.skPickFail')
    };
    var kbLvTx = function (a) { a = Number(a); return IN_TX.kbLv[a <= 0.10 ? 0 : a <= 0.20 ? 1 : a <= 0.35 ? 2 : 3]; };   /* 動態幅度 → 文字等級 */
    function kbLvPaint(v, mode) {   /* 文字等級＋隨模式換的倍數 tooltip（推近／拉遠＝放大到約 1+幅度；平移＝放大後平移；無＝灰掉） */
      if (!refs.kblv) return; v = Number(v); refs.kblv.textContent = LC.t('reel.insp.c.kbLvPaint.01', { round: Math.round(v * 200) + '', kbLvTx: kbLvTx(v) + '' });
      if (!mode) { var on = refs.kbmode && refs.kbmode.querySelector('[aria-checked="true"]'); mode = on ? on.getAttribute('data-v') : 'none'; }
      var row = refs.kblv.closest('.prr'), x = (1 + v).toFixed(2); if (row) row.title = mode === 'in' || mode === 'out' ? txf('kbZoomTip', { x: x }) : mode === 'none' ? '' : txf('kbPanTip', { x: x });
    }
    var skLvTx = function (v) { v = Number(v); return IN_TX.skLv[v <= 0 ? 0 : v <= 25 ? 1 : v <= 50 ? 2 : v <= 75 ? 3 : 4]; };   /* 強度 0～100 → 文字等級（美顏面板、格子小字共用） */
    /* compose（0.5.87 構圖重設計）介面文字（規則 19：集中；按鈕 ≤6 字、滑過說明不加括號） */
    var CMP_TX = {
      title: LC.t('reel.insp.cmp.title'),                                    // 片段格子名／面板標題 ≤4
      tileTip: LC.t('reel.insp.cmp.tileTip'),   // 格子滑過說明
      head: LC.t('reel.insp.cmp.head'), tipPre: LC.t('reel.insp.cmp.tipPre'),           // 小節標題 ≤4／右側說明
      gridAria: LC.t('reel.insp.cmp.gridAria'),                             // 預設格 aria
      m: { fill: LC.t('reel.insp.cmp.m.fill'), full: LC.t('reel.insp.cmp.m.full'), card: LC.t('reel.insp.cmp.m.card') },   // 欄名＝擺法 ≤2
      v: { center: LC.t('reel.insp.cmp.v.center'), face: LC.t('reel.insp.cmp.v.face'), blur: LC.t('reel.insp.cmp.v.blur'), black: LC.t('reel.insp.cmp.v.black') },   // 格名 ≤3
      mTip: { fill: LC.t('reel.insp.cmp.mTip.fill'), full: LC.t('reel.insp.cmp.mTip.full'), card: LC.t('reel.insp.cmp.mTip.card') },   // 格子滑過說明
      tipMon: LC.t('reel.insp.cmp.tipMon'),                         // 數值小節右側說明
      r: { cw: LC.t('reel.insp.cmp.r.cw'), cy: LC.t('reel.insp.cmp.r.cy'), rad: LC.t('reel.insp.cmp.r.rad'), bg: LC.t('reel.insp.cmp.r.bg') },   // 列名 ≤4
      bgBlur: LC.t('reel.insp.cmp.bgBlur'), bgBlack: LC.t('reel.insp.cmp.bgBlack'), bgTip: LC.t('reel.insp.cmp.bgTip'),   // 背景分段鈕 ≤2／滑過說明
      b: { pick: LC.t('reel.insp.cmp.b.pick'), face: LC.t('reel.insp.cmp.b.face'), done: LC.t('reel.insp.cmp.b.done'), cancel: LC.t('reel.insp.cmp.b.cancel') },   // 按鈕 ≤6
      pickTip: LC.t('reel.insp.cmp.pickTip'), // 選範圍時右欄說明
      pickBtnTip: LC.t('reel.insp.cmp.pickBtnTip'),     // 〔選範圍〕滑過說明
      faceCardTip: LC.t('reel.insp.cmp.faceCardTip'),      // 卡片模式〔臉部置中〕滑過說明
      shape: LC.t('reel.insp.cmp.shape'), s: { free: LC.t('reel.insp.cmp.s.free'), orig: LC.t('reel.insp.cmp.s.orig') },   // 小節標題／chips ≤3（其他是 4:3 這類比例字）
      range: LC.t('reel.insp.cmp.range'),                            // 唯讀狀態（來源像素）
      undoPreset: LC.t('reel.insp.cmp.undoPreset'),                     // 復原點名稱
      undoCw: LC.t('reel.insp.cmp.undoCw'), undoCy: LC.t('reel.insp.cmp.undoCy'), undoRad: LC.t('reel.insp.cmp.undoRad'), undoBg: LC.t('reel.insp.cmp.undoBg'), undoFace: LC.t('reel.insp.cmp.undoFace'), undoReset: LC.t('reel.insp.cmp.undoReset'),   // 復原點名稱 ≤8
      tvCard: LC.t('reel.insp.cmp.tvCard'), tvFull: LC.t('reel.insp.cmp.tvFull'),                   // 格子小字 ≤4
      noFace: LC.t('reel.insp.cmp.noFace'), faceBusy: LC.t('reel.insp.cmp.faceBusy'),   // 吐司
      help: LC.t('reel.insp.cmp.help'),   // 面板「?」說明
      restore: LC.t('reel.insp.cmp.restore'), restoreYes: LC.t('reel.insp.cmp.restoreYes'), restoreNo: LC.t('reel.insp.cmp.restoreNo'), restoreDone: LC.t('reel.insp.cmp.restoreDone')   // 開舊專案吐司／按鈕 ≤4／結果
    };
    var CMP_CELLS = ['fill.center', 'full.blur', 'card.blur', 'fill.face', 'full.black', 'card.black'];   /* 預設格順序（3 欄：填滿｜完整｜卡片；2 列） */
    var CMP_RATIOS = ['free', 'orig', '4:3', '1:1', '4:5', '16:9'];
    var CARD_DEF = { x: 0.1, y: 0.1, w: 0.8, h: 0.8, width: 0.88, cy: 0.45, radius: 36 };   /* ＝monitor.js CARD_DEF＝reel_render frame_geo 預設 */
    function cardOn(x) { return !!(x && x.frame && x.frame.on && +x.frame.v >= 2); }   /* ＝monitor.js：frame.v≥2 才算（0.5.85 隱藏期間的舊值維持關） */
    function bgBlack(x) { return !!x && (x.rot_bg === 'black' || (x.rot_bg == null && cardOn(x) && x.frame.bg === 'dark')); }
    function cmf(t, o) { return String(t).replace(/\{(\w+)\}/g, function (m, x) { return o && o[x] != null ? o[x] : m; }); }
    function txf(k, o) { return String(IN_TX[k]).replace(/\{(\w+)\}/g, function (m, x) { return o && o[x] != null ? o[x] : m; }); }
    var TILES = {   /* 第 5 欄＝完整說明（tooltip）；W5 #34：名稱 ≤6 字、不加括號與補充字 */
      story: [['crop', LC.t('reel.insp.s.mount.07'), ['h3'], '', CMP_TX.tileTip], ['speed', LC.t('reel.insp.s.mount.08'), ['h2'], '', LC.t('reel.insp.s.mount.09')], ['vol', IN_TX.aud, ['h7'], '', LC.t('reel.insp.s.mount.10')], ['color', LC.t('reel.insp.s.mount.11'), ['h10'], '', LC.t('reel.insp.s.mount.12')], ['motion', LC.t('reel.insp.s.mount.13'), ['h8'], '', LC.t('reel.insp.s.mount.14')], ['trans', LC.t('reel.insp.s.mount.15'), ['h9'], '', LC.t('reel.insp.s.mount.16')],
        ['kf', LC.t('reel.insp.s.mount.17'), ['hkf'], '', LC.t('reel.insp.s.mount.18')], ['skin', IN_TX.skTile, ['hsk'], '', IN_TX.skTileTip], ['swap', LC.t('reel.insp.s.mount.19'), ['h6'], 'dim', LC.t('reel.insp.s.mount.20')], ['info', LC.t('reel.insp.s.mount.21'), ['h5'], 'dim', LC.t('reel.insp.s.mount.22')]],
      music: [['vol', IN_TX.aud, ['a2'], '', IN_TX.musVolTip], ['beat', LC.t('reel.insp.s.mount.23'), ['a3'], '', LC.t('reel.insp.s.mount.24')], ['grid', LC.t('reel.insp.s.mount.25'), ['a4'], '', LC.t('reel.insp.s.mount.26')], ['pos', LC.t('reel.insp.s.mount.27'), ['a1'], '', LC.t('reel.insp.s.mount.28')], ['info', LC.t('reel.insp.art.tile'), ['a5'], '', LC.t('reel.insp.art.tileTip')]],
      voice: [['vol', IN_TX.aud, ['v2'], '', LC.t('reel.insp.s.mount.29')], ['pos', LC.t('reel.insp.s.mount.27'), ['v1'], '', LC.t('reel.insp.s.mount.30')]],
      card: [['text', LC.t('reel.insp.s.mount.31'), ['k1'], '', LC.t('reel.insp.s.mount.32')], ['style', LC.t('reel.insp.s.mount.33'), ['k2'], '', LC.t('reel.insp.s.mount.34')], ['fx', LC.t('reel.insp.s.mount.35'), ['k3'], '', LC.t('reel.insp.s.mount.36')], ['kf', LC.t('reel.insp.s.mount.17'), ['k4'], '', LC.t('reel.insp.s.mount.37')]],
      set: [['plat', LC.t('reel.insp.s.mount.38'), ['s3'], '', LC.t('reel.insp.s.mount.39')], ['asp', LC.t('reel.insp.s.mount.40'), ['s3a'], '', LC.t('reel.insp.s.mount.41')], ['tgt', LC.t('reel.insp.s.mount.42'), null, '', LC.t('reel.insp.s.mount.43')], ['color', LC.t('reel.insp.s.mount.11'), null, '', LC.t('reel.insp.s.mount.44')], ['motion', LC.t('reel.insp.s.mount.13'), null, '', LC.t('reel.insp.s.mount.45')], ['speed', LC.t('reel.insp.s.mount.08'), null, '', LC.t('reel.insp.s.mount.46')], ['trans', LC.t('reel.insp.s.mount.15'), null, '', LC.t('reel.insp.s.mount.47')], ['cap', LC.t('reel.insp.s.mount.48'), null, '', TX.capTileDesc], ['card', LC.t('reel.insp.s.mount.49'), null, '', TX.cardTileDesc],
        ['aud', LC.t('reel.insp.s.mount.50'), null, '', IN_TX.audTip], ['cov', LC.t('reel.insp.s.mount.51'), ['s4'], '', LC.t('reel.insp.s.mount.52')]]   /* W10 作者：原始聲音／人聲閃避／響度併進「音訊」一格（分區見 AUD）；音樂淡入改在時間軸音樂片段上拖 */   /* 2026-11-17 作者：平台／比例→目標長度→…→聲音相關放一起→封面最後；kacha-57：沒選取＝整支影片 */
    };
    /* compose（0.5.87）：「畫面框」格拿掉，併入「構圖」（片段的卡片、整支影片「套用到全部素材」都在構圖頁） */
    var SOON = { beauty: LC.t('reel.insp.s.mount.53') };
    /* 「全部素材」時一起複製的欄位 */
    var FEAT = { crop: ['crop', 'rot', 'rot_bg', 'frame'], speed: ['speed'], vol: ['gain_db', 'mute', 'fade_in', 'fade_out', 'audio_fx'], color: ['color'], motion: ['kb'], frame: ['frame'], trans: ['trans_in'], skin: ['skin'] };
    var cardOpen = null;   /* 左欄加字卡後直接打開「樣式」面板（ReelInspector.openTile） */
    var T = { kind: null, open: null, all: false, last: { story: null, music: null, voice: null, card: null, set: null }, lastAt: {}, cur: null, tip: null };   /* lastAt[kind]＝last 是在哪個選取（kind:id）記的：W5 #16 換選別段＝回格子，只有同一段重建才留在原格 */
    function spread(st, src, name, delta) {   /* delta（editItem／監視器拖框給）＝只改這些路徑；沒給＝整組複製（「套用到」圓鈕） */
      var F = FEAT[name]; if (!F) return; if (delta && !delta.length) return;
      st.forEach(function (x, i) {
        if (x === src || (name === 'trans' && i === 0)) return;
        if (T.scope === 'media' && x.media !== src.media) return;   /* col1：套用到同一支素材 */
        if (delta) { var seeded = {}; delta.forEach(function (d) { var top = d[0][0];
          if (SEED[top] && d[0].length > 1 && (x[top] == null || typeof x[top] !== 'object')) { if (!seeded[top]) { seeded[top] = 1; if (src[top] === undefined) delete x[top]; else x[top] = JSON.parse(JSON.stringify(src[top])); } return; }   /* 構圖／畫面框：別段原本沒有＝沒有自己的值可保留，整個帶過去（只帶一個子欄位會變成不完整的物件） */
          if (!seeded[top]) putPath(x, d[0], d[1]); }); }
        else F.forEach(function (k) { if (src[k] === undefined) delete x[k]; else x[k] = JSON.parse(JSON.stringify(src[k])); });
        if (delta && x.audio_fx && AFX && AFX.store) { var sv = AFX.store(x.audio_fx); if (sv) x.audio_fx = sv; else delete x.audio_fx; }
        if (delta && x.color && window.TLSHARED && window.TLSHARED.colorClean) { var cv = window.TLSHARED.colorClean(x.color); if (cv) x.color = cv; else delete x.color; }
        if (name === 'crop' && x.crop) x.crop = clampCrop(media(x.media), x.crop);
      });
    }
    /* audall：改前／改後這格欄位的快照與差異。audio_fx／color／crop／frame 往下比到每個值（各段自己的等化、Log／LUT、縮放、旋轉不被一起蓋掉；2026-11-30 t6 定：調色與監視器拖框同 U1） */
    var DEEP = { audio_fx: 1, color: 1, crop: 1, frame: 1 }, SEED = { crop: 1, frame: 1 };
    function snapF(it, name) { var o = {}; (FEAT[name] || []).forEach(function (k) { o[k] = it[k] === undefined ? undefined : JSON.parse(JSON.stringify(it[k])); });
      if ('color' in o && window.TLSHARED && window.TLSHARED.colorNow) o.color = JSON.parse(JSON.stringify(window.TLSHARED.colorNow(o.color) || {}));   /* 調色先補成完整預設值再比：拉桿寫回時會把沒動的預設值（對比 1、飽和 1…）一起寫進去，不能當成「改到」 */
      return o; }
    function diffF(a, b) {
      var out = [];
      function same(p, q) { return JSON.stringify(p) === JSON.stringify(q); }
      function walk(p, q, path) {
        var po = p && typeof p === 'object' && !Array.isArray(p), qo = q && typeof q === 'object' && !Array.isArray(q);
        if (po && qo) { var ks = {}; Object.keys(p).concat(Object.keys(q)).forEach(function (k) { ks[k] = 1; }); Object.keys(ks).forEach(function (k) { walk(p[k], q[k], path.concat(k)); }); return; }
        if (!same(p, q)) out.push([path, q === undefined ? undefined : JSON.parse(JSON.stringify(q))]);
      }
      Object.keys(b).forEach(function (k) { if (DEEP[k]) walk(a[k] === undefined ? {} : a[k], b[k] === undefined ? {} : b[k], [k]); else if (!same(a[k], b[k])) out.push([[k], b[k] === undefined ? undefined : JSON.parse(JSON.stringify(b[k]))]); });
      return out;
    }
    function putPath(x, path, v) {
      var o = x; for (var i = 0; i < path.length - 1; i++) { if (!o[path[i]] || typeof o[path[i]] !== 'object' || Array.isArray(o[path[i]])) { if (v === undefined) return; o[path[i]] = {}; } o = o[path[i]]; }
      var k = path[path.length - 1]; if (v === undefined) delete o[k]; else o[k] = JSON.parse(JSON.stringify(v));
    }
    function tileName(n) { var L = TILES[T.kind] || []; for (var i = 0; i < L.length; i++) if (L[i][0] === n) return L[i][1]; return n; }
    /* 把 build 出來的 section 收進格子面板：標頭（.hd）留著，其下＝格子區（tilebox）＋每格一個面板（.rp，預設藏） */
    function tileify(kind, opts) {
      opts = opts || {}; T.kind = kind; T.open = null; T.all = false; T.scope = 'this';
      var hd = el.querySelector('.hd'); if (hd) hd.classList.add('thd');
      var box = document.createElement('div'); box.setAttribute('data-r', 'tilebox');
      box.innerHTML = '<div class="rtg" role="list" aria-label="' + LC.t('reel.insp.tilesAria') + '">' + TILES[kind].map(function (t) {
        return '<button type="button" class="rt' + (t[3] ? ' ' + t[3] : '') + '" role="listitem" data-tile="' + t[0] + '" aria-label="' + t[1] + '"' + (t[4] ? ' data-desc="' + esc(t[4]) + '"' : '') + '>' + (t[3] === 'soon' ? '<em>' + LC.t('reel.x.insp.006') + '</em>' : '') + svgI(t[0]) + '<span>' + t[1] + '</span><small data-tv="' + t[0] + '"></small></button>';
      }).join('') + '</div>';   /* P2b：格子區的說明（.rtnote）拿掉：滑過格子本來就顯示名稱 */
      var secs = {}; el.querySelectorAll('section').forEach(function (s) { var h = s.querySelector(':scope>h3[id]'); if (h) secs[h.id.slice(id.length)] = s; });
      var after = hd ? hd.nextSibling : el.firstChild; el.insertBefore(box, after);
      TILES[kind].forEach(function (t) {
        var p = document.createElement('div'); p.className = 'rp'; p.hidden = true; p.tabIndex = -1; p.setAttribute('data-panel', t[0]); p.setAttribute('role', 'group'); p.setAttribute('aria-label', t[1]);
        var scope = kind === 'story' && FEAT[t[0]];
        var kfable = kind === 'story' || kind === 'card';
        p.innerHTML = '<div class="rph"><button type="button" class="back" data-k="pback" title="' + IN_TX.backTip + '">' + svgI('back') + '<span>' + IN_TX.backAll + '</span></button><span class="rpt">' + t[1] + (t[0] === 'skin' ? ' <small class="ri-beta">' + IN_TX.skBeta + '</small>' : '') + '</span><span class="sp"></span>' + (scope ? '<span class="allb" data-r="allb" role="status" hidden></span>' : '') +
          (kfable ? '<span class="kfn" data-r2="kfn" role="status" hidden></span><button type="button" class="kfclr" data-k="kfclr" hidden title="' + LC.t(kind === 'card' ? 'reel.x.insp.033' : 'reel.x.insp.034', { undo: MOD + 'Z' }) + '" aria-label="' + IB_TX.kfclr[0] + '">' + window.ReelIcon('kfclear') + '</button>' : '') +
          (kind === 'story' && t[0] === 'color' ? '<button type="button" class="qb co-hb" data-k="coon" aria-pressed="true" aria-label="' + esc(CX('on')) + '" title="' + esc(CX('on')) + '">' + svgI('copwr') + '</button><button type="button" class="qb co-hb" data-k="cocmp" aria-pressed="false" aria-label="' + esc(CX('cmp')) + '" title="' + esc(CX('cmpTip')) + '">' + svgI('cocmp') + '</button><button type="button" class="qb co-hb" data-k="cosplit" aria-pressed="false" aria-label="' + esc(CX('split')) + '" title="' + esc(coTip('splitTip')) + '"' + coNa() + '>' + svgI('cosplit') + '</button>' : '') +   /* col1：整段調色開關、按住看原圖；color2：分割比對 */
          (t[3] === 'soon' ? '' : '<button type="button" class="qb" data-k="phelp" aria-expanded="false" aria-label="' + LC.t('reel.x.insp.007') + '" title="' + LC.t('reel.x.insp.007') + '">' + PR.svg(PR.ICON.help) + '</button>') + '</div><div class="rph-help" role="note" hidden></div><div class="rpb"></div>' +
          '<div class="rpf">' + (scope ? '<div class="scope" role="radiogroup" aria-label="' + LC.t('reel.x.insp.008') + '"><span>' + LC.t('reel.x.insp.008') + '</span><div><button type="button" class="rd" role="radio" data-k="scope-this" aria-checked="true"><i></i>' + LC.t('reel.x.insp.009') + '</button>' + (t[0] === 'color' ? '<button type="button" class="rd" role="radio" data-k="scope-media" aria-checked="false"><i></i>' + esc(CX('scopeMedia')) + '</button>' : '') + '<button type="button" class="rd" role="radio" data-k="scope-all" aria-checked="false"><i></i>' + LC.t('reel.x.insp.010') + '</button></div></div>' : '<div class="scope">' + (t[3] === 'soon' || kind === 'set' ? '' : LC.t('reel.insp.c.tileify.01', { v: (kind === 'card' ? LC.t('reel.insp.s.tileify.01') : kind === 'music' ? LC.t('reel.insp.s.tileify.03') : kind === 'voice' ? LC.t('reel.insp.s.tileify.04') : LC.t('reel.insp.s.tileify.02')) + '' })) + '</div>') +
          '<button type="button" class="btn pri" data-k="pdone" aria-label="' + IB_TX.done[0] + '">' + window.ReelIcon('check') + '<span>' + IB_TX.done[0] + '</span></button></div>';
        var b = p.querySelector('.rpb');
        (function () { var f = p.querySelector('.rpf'); if (!f || !window.ResizeObserver) return; var sync = function () { el.style.setProperty('--rpf-h', f.offsetHeight + 'px'); }; new ResizeObserver(sync).observe(f); sync(); })();   /* aud2mac：固定列（套用到／完成）高度留給捲動區底部，聲音框的旋鈕才不會被它壓住 */
        if (t[3] === 'soon') b.innerHTML = '<div class="soonbox">' + SOON[t[0]] + '</div>';
        (t[2] || []).forEach(function (n) { if (secs[n]) b.append(secs[n]); });
        /* P2b：說明文字（.hint）收進「?」；數值框／◆ 的操作說明也放這裡 */
        var hp = p.querySelector('.rph-help'); if (hp) { b.querySelectorAll('.hint').forEach(function (x) { hp.append(x); });
          if (b.querySelector('.prr')) hp.insertAdjacentHTML('beforeend', '<div class="hint">' + LC.t('reel.x.insp.035', { alt: IS_MAC ? '⌥' : 'Alt' }) + (kfable && b.querySelector('.prr[data-p]') ? LC.t('reel.insp.s.tileify.05') : '') + '</div>');
          hp.insertAdjacentHTML('beforeend', '<div class="hint">' + LC.t('reel.x.insp.036') + '</div>'); }
        el.append(p);
      });
      /* 沒歸到任何格子的 section（刪除鈕那種）：刪除鈕搬到標頭變垃圾桶，其他照舊放最後 */
      el.querySelectorAll(':scope>section').forEach(function (s) {
        var rm = s.querySelector('.btn.danger');
        if (rm && hd) { if (hd.getAttribute('data-r') === 'sethd') rm.hidden = true;   /* 整支影片繞進來：標頭不顯示「刪除第一段」（W11a #6） */
          rm.classList.remove('btn', 'danger'); rm.classList.add('ttr'); var rmL = rm.getAttribute('aria-label') || rm.textContent; rm.title = LC.t('reel.insp.c.tileify.02', { rmL: rmL + '', MOD: MOD + '' }); rm.setAttribute('aria-label', rmL); rm.innerHTML = svgI('trash'); hd.append(rm); s.remove(); }
      });
      var CA = CAT && window.REEL_CATS ? window.REEL_CATS.adj(CAT, kind === 'set' ? 'none' : kind) : null, only = Array.isArray(CA) ? CA.filter(function (n) { return box.querySelector('[data-tile="' + n + '"]'); }) : null;   /* tb12：直式右半＝只留這一類的格子；只剩一格（調色、片段聲音）＝直接打開那一頁、沒有「返回格子」（整支影片的格子是繞道，不自動開） */
      if (only && only.length) { box.querySelectorAll('[data-tile]').forEach(function (b) { b.hidden = only.indexOf(b.getAttribute('data-tile')) < 0; }); if (only.length === 1 && kind !== 'set') { el.classList.add('cat1'); opts.open = only[0]; } } else only = null;
      var want = opts.open !== undefined ? opts.open : (opts.home || T.homeNext) ? null : T.last[kind]; T.homeNext = false; if (only && want && only.indexOf(want) < 0) want = null;   /* fx2 #14（2026-11-18 作者折衷）：段→段（同類）換選留在原頁；從整支影片或別類進來＝格子首頁 */ T.lastAt[kind] = T.cur; if (want === 'kf' && store.simple && store.simple()) want = null;   /* W11a #11：簡易模式沒有關鍵影格格 */   /* 2026-11-17 作者：換選別段時停在原本那頁（CapCut 式）；繞道（整支影片點進來）不記，見 showTile 的 !T.detour */
      if (want && el.querySelector('[data-panel="' + want + '"]') && !el.querySelector('[data-panel="' + want + '"] .soonbox')) showTile(want, false); else showTile(null, false);
    }
    el.addEventListener('click', tileClick);
    function tileClick(e) {
      var b = e.target.closest('[data-tile]'); if (b && el.contains(b) && T.kind === 'set' && setAct(b.getAttribute('data-tile'))) return;
      if (b && el.contains(b)) { showTile(b.getAttribute('data-tile'), true); return; }
      var k = e.target.closest('[data-k="pback"],[data-k="pdone"]'); if (k) { showTile(null, true); return; }
      var hq = e.target.closest('[data-k="phelp"]'); if (hq && el.contains(hq)) { var hp = hq.closest('.rp').querySelector('.rph-help'); if (hp) { hp.hidden = !hp.hidden; hq.setAttribute('aria-expanded', String(!hp.hidden)); } return; }
      var s = e.target.closest('[data-k="scope-all"],[data-k="scope-this"],[data-k="scope-media"]'); if (s) setScope(s.getAttribute('data-k').slice(6));
      var co = e.target.closest('[data-k="coon"],[data-k="cocopy"],[data-k="copaste"],[data-k="cosave"],[data-k="comine"],[data-k="cosplit"],[data-k="cowb"]'); if (co && el.contains(co)) coAct(co.getAttribute('data-k'));
      var my = e.target.closest('[data-my],[data-mydel]'); if (my && el.contains(my)) coMine(my);
    }
    /* col1：調色頁頁首／頁尾的動作（啟用開關、複製／貼上調色）；按住比對＝pointer／空白鍵按住（不寫故事、只送 shader 參數） */
    function coAct(k) {
      var sel = store.sel || {}; if (sel.kind !== 'story') return; var it = item(sel.id); if (!it) return; var TL = window.TLSHARED;
      if (k === 'coon') { if (!it.color) return; var on = it.color.on === false; editItem(on ? CX('undoOn') : CX('undoOff'), sel.id, function (x) { var n = TL.colorClean(Object.assign(TL.colorNow(x.color), { on: on })); if (n) x.color = n; else delete x.color; }); return; }
      if (k === 'cosave' || k === 'comine') { var RL = window.REEL; if (RL && RL[k === 'cosave' ? 'colSave' : 'colMine']) Promise.resolve(RL[k === 'cosave' ? 'colSave' : 'colMine']()).then(coMyPaint, function () {}); return; }
      if ((k === 'cosplit' || k === 'cowb') && !coMonOk()) return;
      if (k === 'cosplit') { var RS = window.ReelMonitor; if (RS && RS.colorSplit) RS.colorSplit(RS.colorSplit() == null ? true : null); return; }
      if (k === 'cowb') { coWb(sel.id); return; }
      if (k === 'cocopy') { coClip = it.color ? JSON.parse(JSON.stringify(it.color)) : {}; store.toast(CX('copied')); return; }
      if (k === 'copaste') { if (!coClip) { store.toast(CX('pasteNone')); return; }
        var ids = (store.selected && store.selected().length > 1 ? store.selected() : [sel.id]), set = {}; ids.forEach(function (x) { set[x] = 1; }); var src = TL.colorClean(coClip);
        edit(CX('paste'), function (st) { st.forEach(function (x) { if (!set[x.id]) return; if (src) x.color = JSON.parse(JSON.stringify(src)); else delete x.color; }); });
        store.toast(CX('pasted', { n: ids.length })); }
    }
    /* color2：分割比對／吸管的按鈕狀態跟著監視器（別處關掉也同步）；離開調色頁＝兩個都收 */
    if (store.on) store.on('colorsplit', function (v) { el.querySelectorAll('[data-k="cosplit"]').forEach(function (b) { b.setAttribute('aria-pressed', String(!!(v && v.on))); }); });
    function coModesOff() { var RM = window.ReelMonitor; if (!RM) return; if (RM.colorSplit && RM.colorSplit() != null) RM.colorSplit(null); if (RM.wbPick && RM.wbPick()) RM.wbPick(null); }
    /* color2 白平衡吸管：監視器進吸管模式（顯示調色前＋十字游標）→ 點的那一塊（mpv 截圖平均）→ TLSHARED.colorWb 解色溫／色調 → 一個復原點 */
    function coWbBtn(on) { el.querySelectorAll('[data-k="cowb"]').forEach(function (x) { x.setAttribute('aria-pressed', String(!!on)); }); }
    function coWb(sid) {
      var RM = window.ReelMonitor; if (!RM || !RM.wbPick) return;
      if (RM.wbPick()) { RM.wbPick(null); return; }
      coWbBtn(true);
      RM.wbPick(function (r) {
        coWbBtn(false); if (!r) return;
        if (r.error) { store.toast(CX('wbFail', { msg: String(r.error).slice(0, 80) })); return; }
        var w = window.TLSHARED.colorWb(r.rgb); if (!w) { store.toast(CX('wbDark')); return; }
        editItem(CX('wbUndo'), sid, function (x) { var n = window.TLSHARED.colorClean(Object.assign(window.TLSHARED.colorNow(x.color), { temp: w.temp, tint: w.tint })); if (n) x.color = n; else delete x.color; });
        store.toast(w.clip ? CX('wbClip') : CX('wbDone', { t: Math.round(w.temp * 100) + '', n: Math.round(w.tint * 100) + '' }));
      });
    }
    /* color2 右欄「我的預設」：跟左欄抽屜同一份（ReelLibHead.pm，S.presets.color）；點＝套到這段（多選＝全部選取），× 按兩次刪 */
    var coMyArm = '';
    function coMyPaint() {
      var box = refs.comy, pm = window.ReelLibHead && window.ReelLibHead.pm; if (!box || !pm) return;
      if (!pm.loaded('color')) { pm.load('color', coMyPaint); return; }
      var sel = store.sel || {}, it = sel.kind === 'story' ? item(sel.id) : null, cur = it ? JSON.stringify(coMyKey(it.color)) : '', L = pm.list('color');
      box.innerHTML = L.length ? L.map(function (x) { var on = !!cur && cur === JSON.stringify(coMyKey(x.data)), arm = coMyArm === x.id;
        return '<span class="co-myi"><button type="button" class="co-myb" data-my="' + esc(x.id) + '" aria-pressed="' + on + '" title="' + esc(CX('mineApply', { name: x.name })) + '">' + esc(x.name) + '</button><button type="button" class="co-myx" data-mydel="' + esc(x.id) + '" aria-pressed="' + arm + '" title="' + esc(LC.t(arm ? 'reel.shell.lib.delArm' : 'reel.shell.lib.del', { name: x.name })) + '" aria-label="' + esc(LC.t('reel.shell.lib.del', { name: x.name })) + '">' + svgI('cox') + '</button></span>'; }).join('')
        : '';   /* 沒有自己的預設＝整列不佔位（下面就是〔存成預設〕） */
    }
    function coMyKey(c) { var n = window.TLSHARED.colorClean(c); if (n) { n = Object.assign({}, n); delete n.look; delete n.on; } return n; }   /* 預設只帶數值（不帶風格 LUT、開關）＝比對「目前是不是套了這個」也只比數值 */
    function coMine(b) {
      var pm = window.ReelLibHead && window.ReelLibHead.pm, sel = store.sel || {}; if (!pm || sel.kind !== 'story') return;
      var id = b.getAttribute('data-mydel');
      if (id) { if (coMyArm !== id) { coMyArm = id; setTimeout(function () { if (coMyArm === id) { coMyArm = ''; coMyPaint(); } }, 3000); coMyPaint(); return; }
        coMyArm = ''; Promise.resolve(pm.del('color', id)).then(coMyPaint, coMyPaint); return; }
      var x = pm.list('color').filter(function (y) { return y.id === b.getAttribute('data-my'); })[0]; if (!x) return;
      var M0 = coMyKey(x.data), ids = (store.selected && store.selected().length > 1 ? store.selected() : [sel.id]), set = {}; ids.forEach(function (z) { set[z] = 1; });
      edit(CX('mineUndo', { name: x.name }), function (st) { st.forEach(function (z) { if (!set[z.id]) return; var keep = z.color && z.color.look ? { look: z.color.look } : {}; var n = M0 ? window.TLSHARED.colorClean(Object.assign({}, M0, keep)) : (keep.look ? window.TLSHARED.colorClean(keep) : null); if (n) z.color = n; else delete z.color; }); });   /* 預設不帶風格 LUT（colorfix 🟡7）：這段原本的風格 LUT 留著 */
    }
    function coHold(on) { var RM = window.ReelMonitor; if (RM && RM.colorHold) RM.colorHold(on); el.querySelectorAll('[data-k="cocmp"]').forEach(function (b) { b.setAttribute('aria-pressed', String(!!on)); }); }
    el.addEventListener('pointerdown', function (e) { var b = e.target.closest && e.target.closest('[data-k="cocmp"]'); if (!b || e.button !== 0) return; e.preventDefault(); try { b.setPointerCapture(e.pointerId); } catch (x) {} coHold(true);
      var up = function () { coHold(false); b.removeEventListener('pointerup', up); b.removeEventListener('pointercancel', up); b.removeEventListener('lostpointercapture', up); }; b.addEventListener('pointerup', up); b.addEventListener('pointercancel', up); b.addEventListener('lostpointercapture', up); });
    el.addEventListener('keydown', function (e) { var b = e.target.closest && e.target.closest('[data-k="cocmp"]'); if (!b || (e.key !== ' ' && e.key !== 'Enter')) return; e.preventDefault(); e.stopPropagation(); if (!e.repeat) coHold(true); }, true);
    el.addEventListener('keyup', function (e) { var b = e.target.closest && e.target.closest('[data-k="cocmp"]'); if (!b || (e.key !== ' ' && e.key !== 'Enter')) return; e.preventDefault(); e.stopPropagation(); coHold(false); }, true);
    el.addEventListener('focusout', function (e) { if (e.target.closest && e.target.closest('[data-k="cocmp"]')) coHold(false); });
    /* kacha-57：整支影片的「全部片段」格＝選第一段、打開同一個片段面板、範圍設「全部素材」（只標示，不先動資料；之後每次調整一個復原點寫到所有片段）。返回時取消選取回到整支影片 */
    var ALLF = { color: 1, motion: 1, speed: 1, trans: 1, frame: 1, vol: 1 };
    var LEND = { cap: 1, card: 1 };
    if (store.on) store.on('simple', function (on) { if (on && T.open === 'kf') showTile(null, false); });
    if (store.on) store.on('paneback', function (n) { if (T.kind === 'set' && T.open === n) showTile(null, false); });   /* 左欄點開同一個面板＝搬回左欄，右欄回格子 */
    function setAct(n) {
      if (n === 'tgt') { var tb = document.getElementById('rMeterTgt'); if (tb) tb.click(); else if (store.toast) store.toast(LC.t('reel.insp.s.setAct.01')); return true; }
      if (n === 'aud') { PROJAUD.open = true; n = 'vol'; }   /* eqsel B：整支影片「音訊」＝聲音面板（範圍全部素材），最下面「整支影片」列展開 */
      if (!ALLF[n]) return false;
      var f = story()[0]; if (!f) { if (store.toast) store.toast(LC.t('reel.insp.s.setAct.02')); return true; }
      if (n === 'vol') { var fa = story().find(function (x) { var m = media(x.media) || {}; return !(m.kind === 'image' || m.has_audio === false || x.mute); }); if (fa) f = fa; }   /* audall U2：第一段是照片／沒音軌／靜音＝改開第一個有聲音的片段，都沒有才用第一段 */
      T.fromSetId = f.id; store.select('story', f.id); T.fromSetId = f.id;   /* 先設好：buildStory 看它決定標題維持「整支影片」（W11a #6） */
      var tries = 0; (function go() {
        if (T.kind === 'story' && el.querySelector('[data-panel="' + n + '"]') && key === 'story:' + f.id) { T.detour = true; showTile(n, true); T.detour = false; T.all = true; T.scope = 'all'; scopeMark(); T.fromSetId = f.id; return; }   /* 從整支影片繞進來＝不記成這類的上次格子（W5 #16） */
        if (++tries < 40) setTimeout(go, 25);
      })();
      return true;
    }
    function allVal(n) {
      var st = story(); if (n === 'trans') st = st.slice(1); if (!st.length) return ['—', false];
      var F = FEAT[n], sg = function (x) { return JSON.stringify(F.map(function (k) { return x[k] === undefined ? null : x[k]; })); }, a = sg(st[0]);
      if (!st.every(function (x) { return sg(x) === a; })) return [IN_TX.stDiff, true, IN_TX.stDiffTip];   /* fx2 #20：「不同」意思不明 → 「各段不同」 */
      var x = st[0], g = num(x.gain_db, 0);   /* 每段一樣：有改過（非預設）才顯示 */
      if (n === 'speed') return [num(x.speed, 1) + '×', num(x.speed, 1) !== 1, LC.t('reel.insp.c.allVal.01', { num: num(x.speed, 1) + '' })];
      if (n === 'vol') return [x.mute ? LC.t('reel.insp.s.allVal.01') : (g > 0 ? '+' : '') + g + 'dB', !!(x.mute || g), x.mute ? LC.t('reel.insp.s.allVal.02') : LC.t('reel.insp.c.allVal.02', { v: (g > 0 ? '+' : '') + '', g: g + '' })];
      if (n === 'trans') { var ty = (x.trans_in && x.trans_in.type) || 'cut', nm = ((window.REEL_TR || []).find(function (r) { return r[0] === ty; }) || [0, ty])[1]; return [ty === 'cut' ? '' : nm.slice(0, 4), ty !== 'cut', LC.t('reel.insp.c.allVal.03', { v: (ty === 'cut' ? LC.t('reel.insp.s.allVal.03') : nm) + '' })]; }
      if (n === 'frame') return [LC.t('reel.insp.s.allVal.04'), !!(x.frame && x.frame.on), LC.t('reel.insp.s.allVal.05')];
      return [LC.t('reel.insp.s.allVal.06'), x[F[0]] != null, LC.t('reel.insp.s.allVal.05')];
    }
    function showTile(n, user) {
      if (!n && user && T.fromSetId != null && T.kind === 'story' && store.sel && store.sel.kind === 'story' && store.sel.id === T.fromSetId) { T.fromSetId = null; store.select(null); return; }
      tipHide();
      var box = el.querySelector('[data-r="tilebox"]'); if (!box) return;
      var prev = T.open; T.open = n || null; T.all = false; T.scope = 'this'; if (prev === 'color' && T.open !== 'color') coModesOff(); if ((user !== false || n) && !T.detour) { T.last[T.kind] = T.open; T.lastAt[T.kind] = T.cur; }
      box.hidden = !!T.open;
      el.querySelectorAll('.rp').forEach(function (p) { p.hidden = p.getAttribute('data-panel') !== T.open; }); scopeMark();
      if (store.paneLend) { if (T.kind === 'set' && LEND[T.open]) store.paneLend(T.open, el.querySelector('[data-panel="' + T.open + '"] .rpb')); else if (store.paneLent()) store.paneBack(); }   /* W11a #1：字幕／字卡在右欄內開子頁（借左欄面板），不再跳去左欄 */
      el.scrollTop = 0;
      if (T.open === 'crop' && window.ReelMonitor && window.ReelMonitor.relayout) window.ReelMonitor.relayout();
      if (user) {
        if (T.open) { var p = el.querySelector('[data-panel="' + T.open + '"]'); if (p) p.focus({ preventScroll: true }); }
        else if (prev) { var tb = el.querySelector('[data-tile="' + prev + '"]'); if (tb) tb.focus({ preventScroll: true }); }
      }
      if (store.emit) store.emit('tile', { kind: T.kind, open: T.open });
    }
    /* 「全部素材」開著：面板頂列醒目標示（不改版面高度：同一列換掉「即時」） */
    function scopeMark() {
      el.querySelectorAll('.rp').forEach(function (p) {
        var on = T.all && p.getAttribute('data-panel') === T.open, md = on && T.scope === 'media'; p.classList.toggle('all', on);
        p.querySelectorAll('[data-k^="scope-"]').forEach(function (r) { var k = r.getAttribute('data-k').slice(6); r.setAttribute('aria-checked', String(on ? k === (md ? 'media' : 'all') : k === 'this')); });
        var ml = p.querySelector('[data-r="mutelab"]'); if (ml) ml.textContent = LC.t(on ? 'reel.insp.vol.muteAll' : 'reel.insp.vol.muteThis');   /* 文字包 U10：標題寫「改全部 N 段」時開關也寫全部 */
        var b = p.querySelector('[data-r="allb"]'); if (b) { b.hidden = !on; var ms = md && store.sel && item(store.sel.id); b.textContent = !on ? '' : md ? CX('scopeMediaMark', { n: ms ? story().filter(function (x) { return x.media === ms.media; }).length : 0 }) : txf('allMark', { n: story().length }); }
      });
    }
    function setScope(mode) {
      var sel = store.sel || {}, all = mode === 'all' || mode === 'media' || mode === true;
      T.all = !!all; T.scope = mode === 'media' ? 'media' : all ? 'all' : 'this';
      scopeMark();
      if (!T.all || T.kind !== 'story' || sel.kind !== 'story') return;
      var nm = T.open, src = item(sel.id); if (!src || !FEAT[nm]) return;
      var before = JSON.stringify(story().map(function (x) { return FEAT[nm].map(function (k) { return x[k]; }); }));
      edit(LC.t('reel.insp.c.setScope.01', { tileName: tileName(nm) + '' }), function (st) { var it = st.find(function (x) { return x.id === sel.id; }); if (it) spread(st, it, nm); });
      var after = JSON.stringify(story().map(function (x) { return FEAT[nm].map(function (k) { return x[k]; }); }));
      var nMed = story().filter(function (x) { return x.media === src.media; }).length;
      if (store.toast) store.toast(before === after ? LC.t('reel.insp.c.setScope.02', { tileName: tileName(nm) + '' }) : T.scope === 'media' ? CX('scopeMediaDone', { n: nMed, MOD: MOD }) : LC.t('reel.insp.c.setScope.03', { tileName: tileName(nm) + '', length: (story().length) + '', MOD: MOD + '' }));
    }
    /* 滑鼠放上格子：馬上顯示名稱（不等系統 title 延遲） */
    function tipShow(b) {
      if (!T.tip) { T.tip = document.createElement('div'); T.tip.className = 'rtip'; T.tip.setAttribute('role', 'tooltip'); }
      if (!T.tip.isConnected) el.append(T.tip);
      var v = b.getAttribute('data-full') || '', d = b.getAttribute('data-desc') || '';
      T.tip.textContent = b.getAttribute('aria-label') + (v ? LC.t('reel.x.insp.126') + v : '') + (d ? '\n' + d : '');
      var r = b.getBoundingClientRect(); T.tip.hidden = false;
      window.TLSHARED.placeFloating(T.tip, b, { prefer: 'above', center: true });   /* A0：共用定位，避開監視器與視窗邊界 */
    }
    function tipHide() { if (T.tip) T.tip.hidden = true; }
    el.addEventListener('mouseover', function (e) { var b = e.target.closest && e.target.closest('[data-tile]'); if (b && el.contains(b)) tipShow(b); else tipHide(); });
    el.addEventListener('mouseleave', tipHide);
    el.addEventListener('focusin', function (e) { var b = e.target.closest && e.target.closest('[data-tile]'); if (b && b.matches(':focus-visible')) tipShow(b); else tipHide(); });
    el.addEventListener('scroll', tipHide);
    /* 面板裡：Esc、Enter 返回格子（文字欄自己處理按鍵、不會傳上來；按鈕上的 Enter 照按鈕本身） */
    el.addEventListener('keydown', function (e) {
      if (!T.open || e.metaKey || e.ctrlKey || e.altKey || el.classList.contains('cat1')) return;
      var t = e.target, tag = t && t.tagName, typing = tag === 'TEXTAREA' || tag === 'SELECT' || (tag === 'INPUT' && t.type !== 'range' && t.type !== 'checkbox');
      if ((e.key === 'Escape' && !typing) || (e.key === 'Enter' && !typing && tag !== 'BUTTON' && !(t.closest && t.closest('[role="listbox"],summary')))) { e.preventDefault(); e.stopPropagation(); showTile(null, true); }
    });
    /* W5 #34：格下只在改過時顯示最精簡的值（1.2×、+3dB、開、暖）；完整值 full（沒給＝txt）放 tooltip */
    function tv(n, txt, mod, full) { var s = el.querySelector('[data-tv="' + n + '"]'); if (!s) return; var v = mod ? txt : ''; if (s.textContent !== v) s.textContent = v; var b = s.parentNode; b.classList.toggle('mod', !!mod); b.setAttribute('data-full', full != null ? full : txt); }

    function render() {
      var sel = store.sel || {};
      var k = sel.kind && sel.id != null ? sel.kind + ':' + sel.id : null;
      if (sel.kind === 'story' && !item(sel.id)) k = null;
      if (sel.kind === 'media' && !media(sel.id)) k = null;
      if (sel.kind === 'music' && !mus(sel.id)) k = null;
      if (sel.kind === 'voice' && !vo(sel.id)) k = null;
      if (sel.kind === 'card' && !cd(sel.id)) k = null;
      if (sel.kind === 'ov' && !(store.ovItem && store.ovItem(sel.id))) k = null;
      if (!k) k = 'none';   /* 沒選取：整支影片（kacha-43 起右欄不分頁） */
      if (k !== 'none' && (sel.kind === 'card' || sel.kind === 'voice') && mIds(sel.kind)) k += '|m:' + mIds(sel.kind).join(',');
      if (sel.kind === 'card' && cd(sel.id) && isV2(cd(sel.id))) k += '|v2:' + (cd(sel.id).tpl || '') + ':' + V2.fields(cd(sel.id)).map(function (f) { return f.key; }).join(',');   /* card87：換樣板（同 id）＝欄位不同，重建面板 */   /* fix87：多選＝另一個面板（共同屬性） */
      if (sel.kind === 'story' && (store.capSel || []).length > 1) k = 'capm:' + store.capSel.map(function (z) { return z.id + '.' + z.k; }).join(',');   /* fix87：字幕逐句多選 */
      if (CAT) { var ck = catKey(k); if (ck) k = ck; }
      if (k !== 'none' && k !== 'cap' && k === key && store.paneLent && store.paneLent()) key = null;   /* flow88 B：選著東西卻還有借來的左欄面板（字卡庫子頁）＝一定要重建成設定頁 */
      var kf = null; if (k !== key) { var ask = cardAskId(key, k); kf = build(sel, k); key = k; catCrumb(); if (ask) cardAsk(ask); }
      fill(); cap1Sync();
      if (kf) { var f = el.querySelector('[data-k="' + kf + '"]'); if (f) f.focus(); }   /* red1129：焦點在 fill 之後才還——先 focus 的話 setVal 跳過有焦點的欄位，新字卡文字欄留空，blur 時 txCommit 把空字寫進新字卡（編輯 A 字卡時點 B＝B 的字被清掉、離開後當空白卡刪掉） */
    }

    /* fx2 #9：離開（取消選取／換別的）一張還是空白的字卡＝直接刪掉＋吐司〔復原〕（2026-11-18 作者裁示；不再問）；編輯中允許空白、不塞回舊字 */
    function cardAskId(prev, next) { if (!prev || prev === next || prev.indexOf('card:') !== 0) return null; var pid = prev.slice(5).split('|')[0], pc = ((store.data && store.data.cards) || []).find(function (c) { return String(c.id) === pid; }); return pc && !String(pc.text || '').trim() ? pc.id : null; }
    function cardAsk(kid) {
      setTimeout(function () {   /* 不在 render 裡改資料（editCards 會再觸發 render） */
        var c = cd(kid); if (!c || String(c.text || '').trim() || !store.editCards) return;
        store.delCards([kid]);
      }, 0);
    }
    /* fx2 #11（0.5.85 回饋）：選了動態後監視器自動從該段開頭播一次（到段尾自己停）；播放中、改選別的、手動按播放鍵都會取消 */
    var PSO = null;
    function playSegOnce(sid) {
      var RM = window.ReelMonitor, st = store.story || [], i = st.findIndex(function (x) { return x.id === sid; }); if (!RM || !RM.seek || i < 0 || !store.layoutOf) return;
      var L = store.layoutOf(st)[i]; if (!L) return; var paused = RM._src ? RM._src().paused : true; if (!paused) return;
      PSO = { sid: sid, t1: L.t + L.d - 0.04, go: false };
      setTimeout(function () { if (!PSO || PSO.sid !== sid) return; Promise.resolve(RM.seek(L.t + 0.001)).then(function () { if (!PSO || PSO.sid !== sid) return; PSO.go = true; RM.togglePlay(); }); }, 120);
    }
    store.on('time', function () {
      if (!PSO || !PSO.go) return; var RM = window.ReelMonitor, sel = store.sel || {};
      if (sel.kind !== 'story' || sel.id !== PSO.sid) { PSO = null; return; }
      if (RM && RM._src && RM._src().paused) { if (performance.now() - (PSO.at || (PSO.at = performance.now())) > 600) PSO = null; return; }
      if (num(store.view && store.view.t, 0) >= PSO.t1) { PSO = null; if (RM && RM._src && !RM._src().paused) RM.togglePlay(); }
    });
    window.ReelInspector._pso = function () { return PSO; };
    /* tb12：右半＝某一類時的特殊頁——格式＝不管選什麼都是整支影片的格式格；字幕＝借左欄字幕面板（逐句多選照舊）；沒選取而這類沒有「沒選時」內容＝空狀態一句話 */
    function catKey(k) {
      var C = window.REEL_CATS; if (!C) return null;
      if (CAT === 'fmt') return 'fmt';
      if (CAT === 'cap') return String(k).indexOf('capm:') === 0 ? null : 'cap';
      if (k === 'none' && !C.adj(CAT, 'none')) return 'empty:' + CAT;
      return null;
    }
    function buildCatCap() { el.innerHTML = '<div class="hd"></div><div class="catlend" data-r="catlend"></div>'; if (store.paneLend) store.paneLend('cap', el.querySelector('[data-r="catlend"]')); }
    function buildCatEmpty(c) { var C = window.REEL_CATS; el.innerHTML = '<div class="hd"></div><div class="cat-empty" role="note">' + (C ? C.ico(c) : '') + '<p>' + esc(LC.t('reel.cat.empty.' + c)) + '</p></div>'; }
    function catCrumb() {   /* 計畫 R3：右半頁首「分類圖示＋分類名 › 選到的東西」 */
      var C = window.REEL_CATS, h = el.querySelector('.hd'); if (!CAT || !C || !h || h.querySelector('.catcr')) return;
      var sp = document.createElement('span'); sp.className = 'catcr'; sp.innerHTML = C.ico(CAT) + '<b>' + esc(C.name(CAT)) + '</b>' + (h.textContent.trim() ? '<i aria-hidden="true">›</i>' : ''); h.prepend(sp);
    }
    function build(sel, k) {
      el.classList.remove('kpage'); el.classList.remove('cat1');
      if (store.paneBack) store.paneBack();   /* 重建前先把借來的左欄面板還回去（不然跟著 innerHTML 一起被清掉） */
      var keepFocus = el.contains(document.activeElement) ? document.activeElement.getAttribute('data-k') : null;
      var prevKind = T.cur ? String(T.cur).split(':')[0] : null; T.homeNext = k !== 'none' && prevKind !== String(k).split(':')[0];   /* fx2 #14：回到整支影片（例：從整支影片格繞進片段再返回）照舊停在原本那頁 */
      refs = {}; T.cur = k; T.kind = null; T.open = null; T.all = false; T.scope = 'this';   /* W5 #16：素材（不用格子）時不留上一個面板的狀態（Esc／scopeSpread 會誤判） */
      if (T.fromSetId != null && k !== 'story:' + T.fromSetId) T.fromSetId = null;   /* 從整支影片繞進來後改選別段：← 回這段的格子，不再跳回整支影片 */
      if (k === 'none' || k === 'fmt') {
        buildSettings();
      } else if (k === 'cap') buildCatCap();
      else if (String(k).indexOf('empty:') === 0) buildCatEmpty(k.slice(6));
      else if (String(k).indexOf('capm:') === 0) buildCapMulti();
      else if (sel.kind === 'story') buildStory(sel.id);
      else if (sel.kind === 'music') buildMusic(sel.id);
      else if (sel.kind === 'voice') buildVoice(sel.id);
      else if (sel.kind === 'card') buildCard(sel.id);
      else if (sel.kind === 'ov') buildOv(sel.id);
      else buildMedia(sel.id);
      if (sel.kind === 'media' && k !== 'none' && !/^(fmt|cap|empty:)/.test(k)) cardify(el, sel.kind); else el.classList.toggle('has-pad', !!el.querySelector('.rm-pad'));   /* 片段／音樂／旁白／字卡＝ICON 格（tileify），不加收合鈕 */
      return keepFocus;   /* 焦點由 render 在 fill 之後還（red1129） */
    }

    /* ── P2b：片段面板的屬性列（propRow）定義：值＝存檔單位（拉桿），顯示＝統一單位（存檔格式不動） ── */
    /* col1（2026-11-29）調色頁：文字 reel.insp.color.*；參數範圍＝TLSHARED.colorParams()（core/color_params.json） */
    function CX(k, o) { return LC.t('reel.insp.color.' + k, o); }
    /* colwin：分割比對／吸管要在監視器畫面上疊線、點取樣。Windows 原生子視窗（mpv.exe）網頁疊不上去也點不到 → 停用＋小問號；
       Mac（畫面在網頁底下）與 Windows 路 A（mpvhost 畫進網頁＝window.MONTEX，之後的溶接 S3 也走這條）照常。條件只寫這一處；測試可用 window.__coMonForce（true／false）蓋掉。 */
    function coMonOk() { return COPG.monOk(); }   /* colwin：條件本體在 tlshared.js COPAGE.monOk（短片／訪談同一條） */
    function coTip(tipKey) { return coMonOk() ? CX(tipKey) : CX('monNa'); }
    function coNaSync() { COPG.monSync(el); }
    function coNa() { return coMonOk() ? '' : ' disabled aria-disabled="true" data-na="1"'; }
    function lutM(e) { e = String(e || ''); return /^[a-z_]+$/.test(e) ? CX('err.' + e) : e; }   /* colorfix 🟡8：main.js 回的錯誤代碼（not_lut／missing／no_project／busy）轉成語言檔字串；Python 端的 LutError 是中文原文，照顯示 */
    var coOverShown = false; if (store.on) store.on('colorlut', function (c) { var o = !!(c && c.over); if (o && !coOverShown) store.toast(CX('lutOver')); coOverShown = o; });   /* colorfix 🟢12：不同 LUT 超過 8 顆，監視器只顯示前 8 顆（輸出全部照套）→ 提示一次 */
    /* intcol：調色頁本體（HTML／接線／填值）搬到 tlshared.js TLSHARED.COPAGE（訪談右欄共用）；這裡只留短片自己的轉接器（coA）、頁首鈕、我的預設、吸管、分割比對 */
    var COPG = window.TLSHARED.COPAGE, CO_BASIC = COPG.CO_BASIC, CO_LIGHT = COPG.CO_LIGHT, CO_TONE = COPG.CO_TONE, coRow = COPG.coRow;
    function coA(sid) {   /* 短片的調色轉接器：調的是 story[sid].color；Log 還原存 settings.media_log[素材 id]（同一支素材的所有片段） */
      return {
        call: store.call ? function (c, a) { return store.call(c, a); } : null, toast: function (m) { store.toast(m); },
        get: function () { var it = item(sid); return it ? it.color : undefined; },
        set: function (patch, label) { editItem(label, sid, function (x) { var n = window.TLSHARED.colorClean(Object.assign(window.TLSHARED.colorNow(x.color), patch)); if (n) x.color = n; else delete x.color; }); },
        live: function (pt) { if (store.run) store.run('color.live', sid, pt); },   /* 拖的時候監視器即時跟著變，放開才寫進故事 */
        logGet: function () { var it = item(sid), S = store.settings ? store.settings() || {} : {}; return it && S.media_log && S.media_log[it.media] && S.media_log[it.media].lut ? S.media_log[it.media] : null; },
        logSet: function (v) { var it = item(sid); if (!it) return; var o = {}; o[it.media] = v ? { lut: v.lut, on: v.on !== false } : { lut: '', on: false }; store.editSettings(CX('logUndo'), { media_log: o }); },
        media: function () { var it = item(sid); return it && media(it.media) || null; },
        frame: function () { var it = item(sid); return it ? coFrame(it) : null; },
        key: function () { return sid; },
        refill: function () { if (key && key.indexOf('story:') === 0) fill(); },
        noFx: function () { var RMc = window.ReelMonitor && window.ReelMonitor._col ? window.ReelMonitor._col().col : null; return !!(RMc && RMc.noFx); },
        icon: window.ReelIcon, svg: svgI
      };
    }
    var coClip = null;   /* 複製調色的內容（這次開 App 內有效；貼上＝只蓋 color 欄位） */
    function prStory(sid) {
      function bw() { var it = item(sid); if (!it) return { w: 1, h: 1 }; return boxFrac(media(it.media), num((store.kfCrop(it) || {}).zoom, 1)); }
      var pc = function (v) { return v * 100; }, cp = function (d) { return d / 100; };
      function fmd() { var it = item(sid), m = it ? (media(it.media) || {}) : {}; return { w: num(m.disp_w || m.w, 1920) || 1920, h: num(m.disp_h || m.h, 1080) || 1080 }; }
      return Object.assign(COPG.defs(), {   /* intcol：調色拉桿定義在 COPAGE.defs() */
        spd: { k: 'spd', label: LC.t('reel.insp.s.mount.08'), min: 0.25, max: 4, step: 0.05, def: 1, unit: '×', dp: 2, dstep: 0.05, aria: LC.t('reel.insp.s.prStory.01') },
        cxr: { k: 'cxr', p: 'cx', label: LC.t('reel.insp.s.prStory.02'), min: 0, max: 1, step: 0.001, def: 0.5, zero: 0.5, unit: 'px', dp: 0, dstep: 1, sign: true, to: function (v) { return (0.5 - v) / bw().w * CV().w; }, from: function (d) { return 0.5 - d * bw().w / CV().w; }, aria: LC.t('reel.insp.s.prStory.03') },
        cyr: { k: 'cyr', p: 'cy', label: LC.t('reel.insp.s.prStory.04'), min: 0, max: 1, step: 0.001, def: 0.5, zero: 0.5, unit: 'px', dp: 0, dstep: 1, sign: true, to: function (v) { return (0.5 - v) / bw().h * CV().h; }, from: function (d) { return 0.5 - d * bw().h / CV().h; }, aria: LC.t('reel.insp.s.prStory.05') },
        zoomr: { k: 'zoomr', p: 'zoom', label: LC.t('reel.insp.s.prStory.06'), min: ZMIN, max: ZMAX, step: 0.01, def: 1, unit: '%', dp: 0, dstep: 1, to: pc, from: cp, aria: LC.t('reel.insp.s.prStory.07') },
        rotr: { k: 'rotr', p: 'rot', label: LC.t('reel.insp.s.prStory.08'), min: -180, max: 180, step: 1, def: 0, zero: 0, snap: false, unit: '°', dp: 0, dstep: 1, aria: LC.t('reel.insp.s.prStory.09') },
        gain: { k: 'gain', label: LC.t('reel.insp.s.prStory.10'), min: -24, max: 12, step: 1, def: 0, zero: 0, unit: 'dB', dp: 0, dstep: 1, sign: true, aria: LC.t('reel.insp.s.prStory.11') },
        fin: { k: 'fin', label: LC.t('reel.insp.s.prStory.12'), min: 0, max: 5, step: 0.1, def: 0, unit: 's', dp: 1, dstep: 0.1, aria: LC.t('reel.insp.s.prStory.13') },   /* W5 #30：淡入淡出改 propRow 拉桿（時間軸片段上也能拖斜坡把手） */
        fout: { k: 'fout', label: LC.t('reel.insp.s.prStory.14'), min: 0, max: 5, step: 0.1, def: 0, unit: 's', dp: 1, dstep: 0.1, aria: LC.t('reel.insp.s.prStory.15') },
        kbamt: { k: 'kbamt', label: IN_TX.kbAmt, min: 0.02, max: 0.5, step: 0.01, def: 0.2, unit: '', dp: 0, dstep: 1, to: function (v) { return v * 200; }, from: function (d) { return d / 200; }, aria: IN_TX.kbAria },   /* rv89：0.02～0.5（core 上限 0.5）、顯示文字等級 */
        skamt: { k: 'skamt', label: IN_TX.skAmt, min: 0, max: 100, step: 1, def: 65, unit: '', dp: 0, dstep: 1, aria: LC.t('reel.insp.s.prStory.16') },   /* 磨皮 BETA：存檔單位＝0～100（story skin.amount） */
        sksharp: { k: 'sksharp', label: IN_TX.skSharp, min: 0, max: 100, step: 1, def: 20, unit: '', dp: 0, dstep: 1, aria: LC.t('reel.insp.s.prStory.17') },
        skfine: { k: 'skfine', label: IN_TX.skFine, min: 0, max: 100, step: 1, def: 70, unit: '', dp: 0, dstep: 1, aria: LC.t('reel.insp.s.prStory.18') },
        skmed: { k: 'skmed', label: IN_TX.skMed, min: 0, max: 100, step: 1, def: 50, unit: '', dp: 0, dstep: 1, aria: LC.t('reel.insp.s.prStory.19') },
        sklarge: { k: 'sklarge', label: IN_TX.skLarge, min: 0, max: 100, step: 1, def: 25, unit: '', dp: 0, dstep: 1, aria: LC.t('reel.insp.s.prStory.20') },
        skthr: { k: 'skthr', label: IN_TX.skThr, min: 1, max: 100, step: 1, def: 6, unit: '', dp: 0, dstep: 1, aria: LC.t('reel.insp.s.prStory.21') },
        sklat: { k: 'sklat', label: IN_TX.skLat, min: -50, max: 200, step: 1, def: 0, zero: 0, unit: '%', dp: 0, dstep: 1, sign: true, aria: LC.t('reel.insp.s.prStory.22') },
        /* compose：卡片三列（存檔＝frame.width 比例／frame.cy 0～1／frame.radius 成片 px；上下位置顯示＝卡片中心離畫面中線幾 px） */
        cmw: { k: 'cmw', label: CMP_TX.r.cw, min: 0.5, max: 1, step: 0.01, def: 0.88, unit: '%', dp: 0, dstep: 1, to: pc, from: cp, aria: LC.t('reel.insp.s.prStory.27') },
        cmy: { k: 'cmy', label: CMP_TX.r.cy, min: 0, max: 1, step: 0.001, def: 0.45, zero: 0.5, unit: 'px', dp: 0, dstep: 1, sign: true, to: function (v) { return (v - 0.5) * CV().h; }, from: function (d) { return 0.5 + d / CV().h; }, aria: LC.t('reel.insp.s.prStory.28') },
        cmr: { k: 'cmr', label: CMP_TX.r.rad, min: 0, max: 200, step: 1, def: 36, unit: 'px', dp: 0, dstep: 1, aria: LC.t('reel.insp.s.prStory.29') }
      });
    }
    function prBindAll(D) { el.querySelectorAll('.prr[data-pr]').forEach(function (row) { var d = D[row.getAttribute('data-pr')]; if (d) PR.bind(row, d); }); }
    /* 構圖位置的拉桿範圍＝取景框能移動的範圍（跟縮放有關；框跟來源一樣寬／高＝不能移，變灰） */
    function cropLimits(it) {
      var b = boxFrac(media(it.media), num((store.kfCrop(it) || {}).zoom, 1));
      [['cxr', b.w], ['cyr', b.h]].forEach(function (d) { var r = el.querySelector('[data-k="' + d[0] + '"]'); if (!r || document.activeElement === r) return; var lo = r3(Math.min(0.5, d[1] / 2)), hi = r3(Math.max(0.5, 1 - d[1] / 2)); if (+r.min !== lo) r.min = lo; if (+r.max !== hi) r.max = hi; r.disabled = hi - lo < 0.002; });
    }

    /* ── 故事片段 ── */
    function buildStory(sid) {
      var it = item(sid), m = media(it.media) || {}, D = prStory(sid);
      var fps = fpsOf(m);
      var h = '';
      if (T.fromSetId != null && T.fromSetId === sid) h += '<div class="hd" data-r="sethd"><span class="ttx"><span class="nm">' + tx('setHdName') + '</span><small>' + tx('setHdSub', { n: story().length }) + '<span hidden><span data-r="tlen"></span><span class="pos" data-r="pos"></span></span></small></span></div>';   /* W11a #6：從整支影片格繞進來，標題維持「整支影片」 */
      else h += '<div class="hd"><span class="tth" style="' + (m.thumb ? 'background-image:url(&quot;' + esc(fileUrl(m.thumb)) + '&quot;)' : '') + '"></span><span class="ttx"><span class="nm" title="' + esc(m.rel || '') + '">' + esc(baseName(m.rel) || it.media) + '</span><small>' + (m.kind === 'image' ? LC.t('reel.insp.s.buildStory.01') : LC.t('reel.insp.s.buildStory.02')) + '・<span data-r="tlen"></span>・<span class="pos" data-r="pos"></span></small></span></div>';
      /* 速度／靜音 */
      h += '<section aria-labelledby="' + id + 'h2"><h3 id="' + id + 'h2">' + LC.t('reel.x.insp.011') + '</h3><div class="chipr" role="radiogroup" aria-labelledby="' + id + 'h2" data-r="speed">';
      SPEEDS.forEach(function (s) { h += '<button type="button" role="radio" data-k="sp' + s + '" data-speed="' + s + '" aria-checked="false">' + s + '×</button>'; });
      h += '</div>' + PR.row(D.spd) + '<div class="hint">' + LC.t('reel.x.insp.012') + '</div>';
      if (m.kind !== 'image') {   /* W5 #20：CapCut 式變速曲線（照片沒有） */
        var SCP = window.TLSHARED.SPEEDCURVE.PRESETS;
        h += '<div data-adv="1"><div class="sub3">' + LC.t('reel.x.insp.013') + '</div><div class="scv-pre" role="radiogroup" aria-label="' + LC.t('reel.x.insp.014') + '" data-r="scvpre">' + [['none', LC.t('reel.insp.s.top.04'), null], ['custom', LC.t('reel.insp.s.buildStory.03'), [[0, 1], [0.5, 1], [1, 1]]]].concat(SCP).map(function (p) { return '<button type="button" role="radio" aria-checked="false" data-scv="' + p[0] + '" title="' + p[1] + '">' + scvMini(p[2]) + '<em>' + p[1] + '</em></button>'; }).join('') + '</div>' +
          '<div class="scv" data-r="scv" hidden><canvas data-r="scvcv" tabindex="0" aria-label="' + LC.t('reel.x.insp.015') + '"></canvas>' +
          '<div class="scv-bar"><span data-r="scvinfo"></span><span class="sp"></span>' + ib('scvDel', 'kfdel', 'scv-del', 'sm', ' disabled') + ib('scvClr', 'x', 'scv-clr', 'sm') + '</div>' +
          '<div class="hint">' + LC.t('reel.x.insp.016') + '</div></div></div>';   /* W11a #11：簡易模式收起（data-adv） */
      }
      h += '<div class="len" data-r="len"></div></section>';
      /* 構圖（compose 0.5.87：畫面框併入；樣式 3×2 預設格＋依擺法換列；小地圖拿掉＝監視器本身就是） */
      h += '<section aria-labelledby="' + id + 'h3"><h3 id="' + id + 'h3">' + CMP_TX.title + '</h3>' +
        '<div class="cmp-hd" title="' + CMP_TX.tipPre + '"><span class="cmp-t">' + CMP_TX.head + '</span></div>' +
        '<div class="cmp-grid" role="radiogroup" aria-label="' + CMP_TX.gridAria + '" data-r="cmpgrid">' + ['fill', 'full', 'card'].map(function (m) { return '<span class="cmp-col" data-m="' + m + '" aria-hidden="true">' + CMP_TX.m[m] + '</span>'; }).join('') +
        CMP_CELLS.map(function (c) { var p = c.split('.'); return '<button type="button" role="radio" aria-checked="false" tabindex="-1" data-cmp="' + c + '" aria-label="' + CMP_TX.m[p[0]] + '・' + CMP_TX.v[p[1]] + '" title="' + CMP_TX.m[p[0]] + '・' + CMP_TX.v[p[1]] + LC.t('reel.x.insp.126') + CMP_TX.mTip[p[0]] + '"><canvas width="' + (CV().land ? 200 : 112) + '" height="' + (CV().land ? 112 : 200) + '" aria-hidden="true"></canvas><em>' + CMP_TX.v[p[1]] + '</em></button>'; }).join('') + '</div>' +
        PR.head(CMP_TX.title, 'crop').replace('<div class="prh"><span>', '<div class="prh"><span data-r="cmpmode">') +
        '<div data-cm="ff">' + PR.row(D.zoomr) + PR.row(D.cxr) + PR.row(D.cyr) + '</div>' +
        '<div data-cm="card" hidden>' + PR.row(D.cmw) + PR.row(D.cmy) + PR.row(D.cmr) + '</div>' +
        PR.row(D.rotr) +
        '<div class="r2" title="' + CMP_TX.bgTip + '"><span class="lab">' + CMP_TX.r.bg + '</span>' + segH('rotbg', [['blur', CMP_TX.bgBlur], ['black', CMP_TX.bgBlack]], CMP_TX.r.bg) + '</div>' +
        '<div class="acts cacts" data-cm="ff">' + ib('center', 'center', 'center') + ib('face', 'face', 'face', '', ' data-r="facebtn"') + '</div>' +
        '<div class="acts cacts" data-cm="card" hidden>' + ib('cmpick', 'pick', 'cmpick', '', ' data-r="pickbtn"', CMP_TX.pickBtnTip, CMP_TX.b.pick) + ib('cmface', 'face', 'cmface', '', '', CMP_TX.faceCardTip, CMP_TX.b.face) + '<span class="cmp-rng" data-r="cmprng" role="status"></span></div>' +
        '<div class="cmp-pk" data-r="cmppk" hidden><div class="cmp-t">' + CMP_TX.shape + '</div><div class="chipr" role="radiogroup" aria-label="' + CMP_TX.shape + '" data-r="cmpratio">' +
        CMP_RATIOS.map(function (r) { return '<button type="button" role="radio" aria-checked="false" data-ratio="' + r + '">' + (CMP_TX.s[r] || r) + '</button>'; }).join('') + '</div>' +
        '<div class="acts"><button type="button" class="btn pri" data-k="cmpdone" aria-label="' + CMP_TX.b.done + '">' + window.ReelIcon('check') + '<span>' + CMP_TX.b.done + '</span></button>' + ib('cmpcancel', 'x', 'cmpcancel', '', '', '', CMP_TX.b.cancel) + '</div><div class="note">' + CMP_TX.pickTip + '</div></div>' +
        '<div class="hint" data-r="crophint"></div><div class="hint">' + CMP_TX.help + '</div></section>';
      /* 文字（手打字幕／語音字幕／逐句）：kacha-49 起搬到左欄「字幕」面板（字幕不跟單一素材）；單段字幕樣式覆寫拿掉 */
      /* 聲音 */
      h += '<section aria-labelledby="' + id + 'h7"><h3 id="' + id + 'h7">' + LC.t('reel.x.insp.017') + '<span class="sp"></span><span class="lab" data-r="audst" style="font-weight:400"></span></h3>' +
        PR.row(D.gain) + PR.row(D.fin) + PR.row(D.fout) +
        '<label class="chk sw"><input type="checkbox" role="switch" data-k="mute"><span data-r="mutelab">' + esc(LC.t('reel.insp.vol.muteThis')) + '</span><small data-r="mutehint"></small></label>' + fxHtml() +
        '<div class="hint">' + LC.t('reel.x.insp.018') + '</div>' +
        (m.cam_offset != null ? '<details class="adv" data-r="audadv" data-adv="1"><summary>' + esc(LC.t('reel.insp.s.asrcGrp')) + '</summary>' +
        '<div data-r="asrcrow" style="margin:4px 0 6px">' + segH('asrc', [['main', IN_TX.srcMain], ['clip', LC.t('reel.insp.s.buildStory.04')]], LC.t('reel.insp.s.buildStory.05')).replace('data-v="main"', 'data-v="main" title="' + TX.asrcMainTip + '"') + '<div class="hint">' + LC.t('reel.x.insp.019', { off: Number(m.cam_offset).toFixed(2) }) + '</div></div></details>' : '') + projAudHtml() + '</section>';
      h += '<section aria-labelledby="' + id + 'hkf"><h3 id="' + id + 'hkf">' + LC.t('reel.x.insp.020') + '<span class="sp"></span><span class="lab" data-r="kfst" style="font-weight:400"></span></h3><div class="kfrows" data-r="kfrows">' + kfRowsHtml('story', D) + '</div>' + KF_HINT + '</section>';
      /* 動態 */
      h += '<section aria-labelledby="' + id + 'h8"><h3 id="' + id + 'h8">' + LC.t('reel.x.insp.021') + '<span class="sp"></span><span class="lab" data-r="kbst" style="font-weight:400"></span></h3>' +
        '<div class="dr-tiles kb" role="radiogroup" aria-label="' + LC.t('reel.x.insp.021') + '" data-r="kbmode">' + KB.map(function (k) { return '<button type="button" class="dr-tile" role="radio" draggable="true" data-k="kbmode-' + k[0] + '" data-v="' + k[0] + '" data-kb="' + k[0] + '" aria-checked="false" title="' + k[1] + LC.t('reel.x.insp.126') + IN_TX.kbTip + '"><span class="dr-tv kb-' + k[0] + '"><i></i></span><em>' + k[1] + '</em></button>'; }).join('') + '</div>' +
        PR.row(D.kbamt).replace(/<span class="prr-v">[\s\S]*?<span class="prr-u" aria-hidden="true"><\/span><\/span>/, '<span class="prr-v"><span class="prr-lv" data-r="kblv" aria-live="polite"></span></span>') +
        '<div class="hint">' + IN_TX.kbHint + '</div></section>';
      /* 調色（col1，計畫 §3.2）：Log 還原（存在素材上）→ 預設 → 基本 4 條 → 光線／色彩兩組收合 → 風格 LUT×強度；頁首〔啟用〕〔按住比對〕、頁尾〔複製／貼上調色〕在 tileify 加。
         監視器＝kgrot.glsl（shader 參數即時），輸出＝reel_text.color_filter（新欄位／LUT 烘成 cube）；story[].color 寫回一律 TLSHARED.colorClean */
      var coIsImg = m.kind === 'image'; COPG.lutLoad(coA(sid), true);   /* 換選片段＝重抓 LUT 庫清單（別處載入的 LUT 也看得到） */
      h += '<section aria-labelledby="' + id + 'h10"><h3 id="' + id + 'h10">' + LC.t('reel.x.insp.022') + '<span class="sp"></span><span class="lab" data-r="colst" style="font-weight:400"></span></h3>' +
        COPG.html({ img: coIsImg, icon: window.ReelIcon, svg: svgI, mine: true, wb: true }) + '</section>';   /* intcol：本體在 tlshared.js COPAGE.html */
      /* 磨皮 BETA（0.5.87）：story[].skin＝{on, preset, amount, blemish, sharp, adv:{fine, med, large, thr, lat}}；監視器＝mpv shader（monitor.js skin.live 即時），輸出＝core/skin.py 同公式 */
      h += '<section aria-labelledby="' + id + 'hsk"><h3 id="' + id + 'hsk">' + IN_TX.skTitle + ' <small class="ri-beta">' + IN_TX.skBeta + '</small><span class="sp"></span><span class="lab" data-r="skst" style="font-weight:400"></span></h3>' +
        '<div class="skrow"><label class="chk sw"><input type="checkbox" role="switch" data-k="skon"><span>' + IN_TX.skOn + '</span></label>' +
        '<label class="chk sw" title="' + IN_TX.skBlemTip + '"><input type="checkbox" role="switch" data-k="skblem"><span>' + IN_TX.skBlem + '</span></label>' +
        '<span class="qm" tabindex="0" role="note" aria-label="' + IN_TX.skHelpAria + LC.t('reel.x.insp.126') + IN_TX.skBlemTip + '">' + PR.svg(PR.ICON.help) + '<span class="qm-t" role="tooltip">' + IN_TX.skBlemTip + '</span></span></div>' +
        '<div data-r="skbody">' +
        PR.row(D.skamt).replace(/<span class="prr-v">[\s\S]*?<span class="prr-u" aria-hidden="true"><\/span><\/span>/, '<span class="prr-v"><span class="prr-lv" data-r="sklv" aria-live="polite"></span></span>') +
        PR.row(D.sksharp) +
        '<details class="adv" data-r="skadv" hidden><summary>' + IN_TX.skAdv + '</summary>' + PR.row(D.skfine) + PR.row(D.skmed) + PR.row(D.sklarge) + PR.row(D.skthr) + PR.row(D.sklat) +
        '<div class="r2"><span class="lab">' + IN_TX.skPick + '</span>' + ib('skpick', 'cursor', 'skpick', '', '', IN_TX.skPickTip, IN_TX.skPickBtn) + ib('skauto', 'wand', 'skauto', '', '', IN_TX.skAutoTip, IN_TX.skAuto) + '</div>' +
        '<div data-r="skpickbox" hidden><img data-r="skpickimg" alt="" draggable="false" style="max-width:100%;max-height:260px;cursor:crosshair;display:block;margin:4px 0;border-radius:4px"><div class="note">' + IN_TX.skPickHint + '</div></div>' +
        '<div class="hint">' + IN_TX.skAdvHint + '</div></details></div>' +
        '<div class="warnbox" data-r="skhint" role="status" hidden></div></section>';
      /* 轉場 */
      h += '<section aria-labelledby="' + id + 'h9"><h3 id="' + id + 'h9">' + LC.t('reel.x.insp.023') + '<span class="sp"></span><span class="lab" style="font-weight:400">' + LC.t('reel.x.insp.024') + '</span>' +
        '<span class="qm" data-r="trqm" tabindex="0" role="note" hidden aria-label="' + esc(LC.t('reel.insp.trFirstTip')) + '">' + PR.svg(PR.ICON.help) + '<span class="qm-t" role="tooltip">' + esc(LC.t('reel.insp.trFirstTip')) + '</span></span></h3>' +   /* proxy2：第一段不能轉場（前面沒有畫面可疊；輸出 reel_render 也是從第 2 段才算）——小問號說明 */
        '<div data-r="trtype" data-k="trtype" style="margin-bottom:8px">' + (window.REEL_TRTILES ? window.REEL_TRTILES(null) : '') + '</div>' +   /* W3（list #25）：跟左欄轉場面板同一套格子與 101 照片預覽（原本是下拉） */
        '<div class="r2"><span class="lab">' + LC.t('reel.x.insp.025') + '</span><div class="num2"><input type="number" data-k="trdur" min="0.1" max="2" step="0.1" aria-label="' + LC.t('reel.x.insp.026') + '"><span class="unit">' + LC.t('reel.x.insp.027') + '</span></div></div><div class="hint" data-r="trhint"></div></section>';
      /* VLM */
      h += '<section aria-labelledby="' + id + 'h5"><h3 id="' + id + 'h5">' + LC.t('reel.x.insp.028') + '<span class="sp"></span><span data-r="score"></span></h3><div data-r="flags"></div><div class="note" data-r="note"></div></section>';
      /* 換一段 */
      h += '<section aria-labelledby="' + id + 'h6"><h3 id="' + id + 'h6">' + LC.t('reel.x.insp.029') + '<span class="sp"></span><span class="lab" style="font-weight:400">' + LC.t('reel.x.insp.030') + '</span></h3><ul class="wins" data-r="wins"></ul></section>';
      h += '<section>' + ib('remove', 'trash', 'remove', 'danger') + '<div class="hint">' + LC.t('reel.x.insp.031', { undo: MOD + 'Z' }) + '</div></section>';
      el.innerHTML = h;
      el.querySelectorAll('[data-r]').forEach(function (n) { refs[n.getAttribute('data-r')] = n; });
      storyCards();
      tileify('story');
      prBindAll(D);
      wireStory(sid);
      kfWire('story');
    }
    /* 「構圖」格放 monitor.js 的構圖墊（拖框、滾輪縮放、置中／人臉置中）；kacha-49 起卡片換成 ICON 格（tileify） */
    function storyCards() {
      var M = window.ReelMonitor, P = M && M.padEl && M.padEl();
      if (P && refs.padmount) { refs.padmount.append(P); el.classList.add('has-pad'); if (M.relayout) M.relayout(); } else el.classList.remove('has-pad');
    }
    /* 卡片收合：每個 section 的 h3 加收合鈕（點標題空白處也可）；收起的卡片記在 localStorage 'reel.cards.closed'（種類:標題） */
    var CARD_CLOSED = (function () { try { return JSON.parse(localStorage.getItem('reel.cards.closed') || '{}') || {}; } catch (e) { return {}; } })();
    var CHEV = '<svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M4 6l4 4 4-4"/></svg>';
    function cardify(root, kind) {
      if (kind !== 'set' && kind !== 'cap') el.classList.toggle('has-pad', !!el.querySelector('.rm-pad'));
      if (kind === 'set') el.classList.remove('has-pad');
      root.querySelectorAll('section').forEach(function (sec) {
        var h = null; for (var i = 0; i < sec.children.length; i++) if (sec.children[i].tagName === 'H3') { h = sec.children[i]; break; }
        if (!h || h.querySelector('.cfold')) return;
        var title = String((h.firstChild && h.firstChild.textContent) || h.textContent).trim(), name = kind + ':' + title;
        var b = document.createElement('button'); b.type = 'button'; b.className = 'cfold'; b.innerHTML = CHEV;
        var set = function (closed) { sec.classList.toggle('closed', closed); b.setAttribute('aria-expanded', String(!closed)); b.setAttribute('aria-label', LC.t('reel.x.insp.130', { verb: closed ? LC.t('reel.insp.s.set.01') : LC.t('reel.insp.s.set.02'), title: title })); b.title = closed ? LC.t('reel.insp.s.set.01') : LC.t('reel.insp.s.set.02'); };
        var tog = function () { var c = !sec.classList.contains('closed'); set(c); if (c) CARD_CLOSED[name] = 1; else delete CARD_CLOSED[name]; try { localStorage.setItem('reel.cards.closed', JSON.stringify(CARD_CLOSED)); } catch (e) {} if (!c && sec.querySelector('.rm-pad') && window.ReelMonitor && window.ReelMonitor.relayout) window.ReelMonitor.relayout(); };
        set(!!CARD_CLOSED[name]);
        b.addEventListener('click', function (e) { e.stopPropagation(); tog(); });
        h.addEventListener('click', function (e) { if (e.target.closest('button,input,label,select,a,textarea')) return; tog(); });
        h.classList.add('ch'); h.append(b);
      });
    }

    /* H3 從訪談帶入字幕（已交出去的正片）：family_captions {story} → {ok, captions:{id:[{t0,t1,text}]}, ids＝訪談片段, settings, style_kept, stat}。
       訪談片段的逐句字幕整批換成訪談的（隱藏、轉成字卡的句子照 runAsr 的規則跟著新句子）；片頭、廣告等其他片段不動；字幕樣式沒改過＝換成訪談的。整批一個復原點 */
    var ftBusy = false;
    function runFromTalk(btn, sure) {
      if (ftBusy || asrBusy) { if (store.toast) store.toast(LC.t('reel.insp.s.runAsr.01')); return; }
      var pop = document.getElementById('rPop'), had = story().filter(function (x) { return (x.captions_auto || []).length; }).length;
      if (pop && had && !sure) {   /* 會換掉現有的逐句字幕：先講清楚 */
        pop.dataset.k = 'captalk'; pop.innerHTML = window.ReelAskHtml({ title: LC.t('reel.cap.ftTitle'), lead: LC.t('reel.cap.ftLead', { n: had + '' }), note: LC.t('reel.cap.ftNote', { mod: MOD + '' }), no: LC.t('reel.cap.cancel'), go: LC.t('reel.cap.ftGo') });
        if (window.ReelPopNear) window.ReelPopNear(pop, btn); else pop.hidden = false;
        document.getElementById('popNo').onclick = function () { pop.hidden = true; };
        document.getElementById('popGo').onclick = function () { pop.hidden = true; runFromTalk(btn, true); };
        return;
      }
      ftBusy = true; var first = btn && btn.textContent; if (btn) { btn.disabled = true; btn.textContent = LC.t('reel.cap.ftBusy'); }
      function done() { ftBusy = false; if (btn && btn.isConnected) { btn.disabled = false; if (first != null) btn.textContent = first; } }
      Promise.resolve().then(function () { return store.call('family_captions', { story: store.story }); }).then(function (j) {
        done(); if (!j || j.error || j.ok === false) { if (store.toast) store.toast(LC.t('reel.cap.ftFail', { v: ((j && j.error) || '') + '' })); return; }
        var caps = j.captions || {}, ids = j.ids || [], S = j.settings || {}, lab = LC.t('reel.cap.fromTalk'), hlost = 0, klost = [];
        var apply = function () { return store.batch(lab, function () {
          store.edit(lab, function (st) { st.forEach(function (x) { if (ids.indexOf(x.id) < 0) return; var m = window.TLSHARED.capCarryHide(x.captions_auto, (caps[x.id] || []).map(function (y) { return { t0: y.t0, t1: y.t1, text: y.text }; }), num(x.in_s, 0), num(x.out_s, 0)); hlost += m.lost;
            var m2 = window.TLSHARED.capCarryCard(x.captions_auto, m.list, num(x.in_s, 0), num(x.out_s, 0)); m2.lost.forEach(function (k) { if (klost.indexOf(k) < 0) klost.push(k); }); if (m2.list.length) x.captions_auto = m2.list; else delete x.captions_auto; }); });
          if (!j.style_kept && S.style) store.editCapStyle(lab, Object.assign({ color: '', bw: null, bc: null, font: '' }, S.style));   /* 設定是深合併：訪談樣式沒有的覆蓋（字色、邊框、字體）要明講清掉 */
          var c = { source: S.source || 'auto', enabled: true }; if (S.tr === true) c.tr = true; store.setSettings({ captions: c }, lab); return true;
        }); };
        if ((store.capLinkKeep ? store.capLinkKeep(apply) : apply()) === false) return;   /* AI 處理中鎖著＝沒寫進去（store 已提示） */
        if (store.capView && !store.capView()) store.capView(true);
        var n = (j.stat && j.stat.carried) || 0, cut = (j.stat && j.stat.cut) || 0;
        if (store.toast) store.toast((hlost ? LC.t('reel.cap.hidLost', { n: hlost + '' }) + LC.t('reel.x.insp.128') : '') + (klost.length ? LC.t('reel.capcard.lost', { n: klost.length + '' }) + LC.t('reel.x.insp.128') : '') + (cut ? LC.t('reel.cap.ftDoneCut', { n: n + '', cut: cut + '' }) : LC.t('reel.cap.ftDone', { n: n + '' })) + (j.notes || []).map(function (k) { return k === 'cc' ? LC.t('reel.x.insp.128') + LC.t('reel.cap.ftNoteCc') : k === 'size' ? LC.t('reel.x.insp.128') + LC.t('reel.cap.ftNoteSize') : ''; }).join(''));
      }, function (e) { done(); if (store.toast) store.toast(LC.t('reel.cap.ftFail', { v: (e && e.message || e) + '' })); });
    }
    /* 語音自動字幕（reel_asr）：{ids, story} → {ok, captions:{id:[{t0,t1,text}]}}（時間＝素材來源秒）→ store.edit 寫進 captions_auto。第一次會下載約 3 GB 模型；進度走 reel:progress kind 'asr' */
    var asrBusy = false, asrProg = null;
    if (window.APP && window.APP.on) window.APP.on('reel:progress', function (x) { if (x && x.kind === 'asr' && asrProg) asrProg(x); });
    function asrOk(set) { try { if (set) localStorage.setItem('reel.asr.ok', '1'); return localStorage.getItem('reel.asr.ok') === '1'; } catch (e) { return true; } }
    function asrBtns() { var L = Array.prototype.slice.call(el.querySelectorAll('[data-k="asr"],[data-k="asr-all"]')); if (capBox) L = L.concat(Array.prototype.slice.call(capBox.querySelectorAll('[data-k="asr-all"],[data-k="asr"]'))); return L; }
    function runAsr(ids, btn, sure) {
      if (asrBusy) { if (store.toast) store.toast(LC.t('reel.insp.s.runAsr.01')); return; }
      var pop = document.getElementById('rPop');
      if (pop && window.localStorage && !asrOk()) {   /* P0-3：第一次要下載大模型，先問一次（記住同意） */
        var r = btn && btn.getBoundingClientRect ? btn.getBoundingClientRect() : null;
        pop.dataset.k = 'asr'; pop.innerHTML = window.ReelAskHtml({ title: LC.t('reel.x.insp.037'), lead: LC.t('reel.x.insp.038'), no: LC.t('reel.x.insp.039'), go: LC.t('reel.x.insp.040') });
        if (window.ReelPopNear) window.ReelPopNear(pop, btn); else { pop.style.left = Math.max(8, Math.min(innerWidth - 310, (r ? r.left : innerWidth - 320) - 120)) + 'px'; pop.hidden = false; }   /* polish88 A15：出現在觸發按鈕附近 */
        document.getElementById('popNo').onclick = function () { pop.hidden = true; };
        document.getElementById('popGo').onclick = function () { pop.hidden = true; asrOk(true); runAsr(ids, btn); };
        return;
      }
      var had = story().filter(function (x) { return (!ids || !ids.length || ids.indexOf(x.id) >= 0) && (x.captions_auto || []).length && !x.mute; }).length;
      if (pop && had && !sure) {   /* 重新產生＝整段覆蓋：先講清楚哪些會不見、哪些留著 */
        pop.dataset.k = 'asrre'; pop.innerHTML = window.ReelAskHtml({ title: LC.t('reel.cap.reTitle'), lead: LC.t('reel.cap.reLead', { n: had + '' }), note: LC.t('reel.cap.reNote', { mod: MOD + '' }), no: LC.t('reel.cap.cancel'), go: LC.t('reel.cap.reGo') });
        if (window.ReelPopNear) window.ReelPopNear(pop, btn); else pop.hidden = false;
        document.getElementById('popNo').onclick = function () { pop.hidden = true; };
        document.getElementById('popGo').onclick = function () { pop.hidden = true; runAsr(ids, btn, true); };
        return;
      }
      asrBusy = true; asrBtns().forEach(function (b) { b.disabled = true; }); var first = btn && btn.innerHTML; if (btn) if (btn.classList.contains('ic')) btn.setAttribute('aria-busy', 'true'); else btn.textContent = LC.t('reel.insp.s.runAsr.02');
      if (store.toast) store.toast(LC.t('reel.insp.s.runAsr.03'));
      asrProg = function (x) { var t = (x.progress != null ? Math.round(x.progress * 100) + '%' + LC.t('reel.x.insp.128') : '') + (x.line || ''); if (btn && btn.isConnected) btn.textContent = LC.t('reel.insp.c.runAsr.01', { v: (x.progress != null ? Math.round(x.progress * 100) + '%' : '…') + '' }); if (store.toast && x.line) store.toast(/下載|download/i.test(x.line) ? LC.t('reel.insp.c.runAsr.02', { t: t + '' }) : LC.t('reel.insp.c.runAsr.03', { t: t + '' })); };
      function done() { asrBusy = false; asrProg = null; if (btn && btn.isConnected && first != null) { btn.innerHTML = first; btn.removeAttribute('aria-busy'); } asrBtns().forEach(function (b) { b.disabled = false; }); }
      Promise.resolve().then(function () { return store.call('reel_asr', ids && ids.length ? { ids: ids, story: store.story } : { story: store.story }); }).then(function (j) {
        done(); if (!j || j.error || j.ok === false) { if (store.toast) store.toast(LC.t('reel.insp.c.runAsr.04', { v: ((j && j.error) || LC.t('reel.insp.s.runAsr.04')) + '' })); return; }
        var caps = j.captions || {}, n = Object.keys(caps).length, hlost = 0;
        var klost = [], regen = function () { store.edit(LC.t('reel.insp.s.runAsr.05'), function (st) { st.forEach(function (x) { var c = caps[x.id]; if (!c) return; var m = window.TLSHARED.capCarryHide(x.captions_auto, c.map(function (y) { return { t0: y.t0, t1: y.t1, text: y.text }; }), num(x.in_s, 0), num(x.out_s, 0)); hlost += m.lost;
          var m2 = window.TLSHARED.capCarryCard(x.captions_auto, m.list, num(x.in_s, 0), num(x.out_s, 0)); m2.lost.forEach(function (k) { if (klost.indexOf(k) < 0) klost.push(k); }); if (m2.list.length) x.captions_auto = m2.list; else delete x.captions_auto; }); }); };
        if (n) { if (store.capLinkKeep) store.capLinkKeep(regen); else regen(); }   /* reelcard：轉成字卡的句子跟著新句子；對不到的字卡留著（變一般字卡），不跟著刪 */
        var sw = '';
        if (n && store.settings && store.setSettings) {   /* P0-1：做完自動切來源，預覽才看得到 */
          var cc = (store.settings() || {}).captions || {};
          if ((cc.source || 'manual') === 'manual') { var hand = story().some(function (x) { return x.caption; }); store.setSettings({ captions: { source: hand ? 'both' : 'auto' } }, LC.t('reel.insp.s.runAsr.06')); sw = tx('asrSrcSwitched', { src: TX[hand ? 'asrSrcBoth' : 'asrSrcAuto'] }); }
          if (cc.enabled === false) { store.setSettings({ captions: { enabled: true } }, LC.t('reel.insp.s.runAsr.07')); sw += TX.asrCapOn; }   /* W11a #2：產生完自動打開（真開關＝字幕面板「影片加字幕」） */
          if (store.capView && !store.capView()) store.capView(true);   /* 監視器 CC 也打開，才看得到 */
        }
        if (store.toast) store.toast((hlost ? LC.t('reel.cap.hidLost', { n: hlost + '' }) + LC.t('reel.x.insp.128') : '') + (klost.length ? LC.t('reel.capcard.lost', { n: klost.length + '' }) + LC.t('reel.x.insp.128') : '') + LC.t('reel.insp.c.runAsr.07', { n: n + '', sw: sw + '', v: (j.skipped && j.skipped.length ? LC.t('reel.insp.c.runAsr.05', { length: j.skipped.length + '' }) : '') + '', v2: (j.cached ? LC.t('reel.insp.c.runAsr.06', { v: (Array.isArray(j.cached) ? j.cached.length : j.cached) + '' }) : '') + '' }));
      }, function (e) { done(); if (store.toast) store.toast(LC.t('reel.insp.c.runAsr.04', { v: (e && e.message || e) + '' })); });
    }
    function kbOf(it, m) { var k = it.kb || {}; return { mode: k.mode || (m && m.kind === 'image' ? 'in' : 'none'), amount: k.amount != null ? num(k.amount, 0.2) : (it.kb || (m && m.kind === 'image') ? 0.12 : 0.2) }; }   /* 舊專案沒寫 amount＝core 預設 0.12（顯示照實）；新套用寫 0.2 */
    function curItem() { var s = store.sel || {}; return s.kind === 'story' ? item(s.id) : null; }

    /* ── W5 #20 變速曲線編輯器（畫布）：拖的時候只重畫，放開才寫入（一個復原點）；寫入時 speed＝曲線平均速度（超出 0.25～4× 整條等比縮，同 reel_edit） ── */
    var SCV = { sid: null, c: null, sel: -1, drag: null };
    function scvGeo(cv) { var w = cv.clientWidth || 280, h = cv.clientHeight || 132, P = 10; return { w: w, h: h, P: P, X: function (u) { return P + u * (w - 2 * P); }, Y: function (v) { return P + (1 - (Math.log2(v) + 3.3219) / 6.6439) * (h - 2 * P); }, U: function (x) { return clamp((x - P) / (w - 2 * P), 0, 1); }, V: function (y) { return clamp(Math.pow(2, (1 - (y - P) / (h - 2 * P)) * 6.6439 - 3.3219), 0.1, 10); } }; }
    function scvDraw() {
      var cv = refs.scvcv; if (!cv || !SCV.c) return; var SC = window.TLSHARED.SPEEDCURVE, G = scvGeo(cv), dpr = window.devicePixelRatio || 1;
      if (cv.width !== Math.round(G.w * dpr) || cv.height !== Math.round(G.h * dpr)) { cv.width = Math.round(G.w * dpr); cv.height = Math.round(G.h * dpr); }
      var g = cv.getContext('2d'); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, G.w, G.h);
      var cs = getComputedStyle(el), ink = cs.getPropertyValue('--ri-ink') || '#ddd', mute = cs.getPropertyValue('--ri-mute') || '#888', acc = cs.getPropertyValue('--ri-accent') || '#4a9ff0';
      g.font = '10.5px ' + (cs.getPropertyValue('--mono') || 'Menlo,monospace'); g.textBaseline = 'middle';
      [0.25, 0.5, 1, 2, 4, 10].forEach(function (v) { var y = Math.round(G.Y(v)) + 0.5; g.strokeStyle = mute; g.globalAlpha = v === 1 ? 0.6 : 0.2; g.setLineDash(v === 1 ? [4, 3] : []); g.beginPath(); g.moveTo(G.P, y); g.lineTo(G.w - G.P, y); g.stroke(); g.globalAlpha = 0.7; g.fillStyle = mute; if (v !== 10) g.fillText(v + '×', G.w - G.P - 26, y - 6); });
      g.setLineDash([]); g.globalAlpha = 1;
      var it = item(SCV.sid); if (it) { var a = num(it.in_s, 0), b = num(it.out_s, 0), t = store.kfT ? store.kfT(SCV.sid) : 0; if (b > a) { var u = (SC.out2src(SCV.c, a, b, t) - a) / (b - a), x = Math.round(G.X(u)) + 0.5; g.strokeStyle = '#e5484d'; g.beginPath(); g.moveTo(x, 2); g.lineTo(x, G.h - 2); g.stroke(); } }
      g.strokeStyle = acc; g.lineWidth = 2; g.beginPath(); for (var i = 0; i <= 120; i++) { var uu = i / 120, xx = G.X(uu), yy = G.Y(SC.v(SCV.c.pts, uu)); if (i) g.lineTo(xx, yy); else g.moveTo(xx, yy); } g.stroke(); g.lineWidth = 1;
      SCV.c.pts.forEach(function (p, k) { g.beginPath(); g.arc(G.X(p[0]), G.Y(p[1]), k === SCV.sel ? 6 : 4.5, 0, Math.PI * 2); g.fillStyle = k === SCV.sel ? acc : '#fff'; g.fill(); g.strokeStyle = 'rgba(0,0,0,.6)'; g.stroke(); });
      if (SCV.sel >= 0 && SCV.c.pts[SCV.sel]) { var sp0 = SCV.c.pts[SCV.sel]; g.fillStyle = ink; g.fillText(sp0[1].toFixed(2) + '×', Math.min(G.w - 44, G.X(sp0[0]) + 8), Math.max(10, G.Y(sp0[1]) - 10)); }
      scvInfo();
    }
    function scvInfo() { var it = item(SCV.sid); if (!it || !refs.scvinfo || !SCV.c) return; var SC = window.TLSHARED.SPEEDCURVE, sp = SC.speed(SCV.c), L = Math.max(0, num(it.out_s, 0) - num(it.in_s, 0)); refs.scvinfo.textContent = LC.t('reel.insp.c.scvInfo.01', { toFixed: sp.toFixed(2) + '', toFixed2: ((L / clamp(sp, 0.25, 4)).toFixed(2)) + '' }); var d = el.querySelector('[data-k="scv-del"]'); if (d) d.disabled = !(SCV.sel > 0 && SCV.sel < SCV.c.pts.length - 1); }
    function scvCommit(c, label, preset) {
      var SC = window.TLSHARED.SPEEDCURVE; c = c ? SC.clean(Object.assign({}, c, { preset: preset || c.preset })) : null;
      editItem(label, SCV.sid, function (x) {
        if (!c) { delete x.curve; x.speed = 1; return; }
        var sp = SC.speed(c); if (sp < 0.25 || sp > 4) { var k = clamp(sp, 0.25, 4) / sp; c.pts = c.pts.map(function (p) { return [p[0], Math.round(clamp(p[1] * k, 0.1, 10) * 1000) / 1000]; }); sp = clamp(SC.speed(c), 0.25, 4); }
        x.curve = c; x.speed = Math.round(sp * 1e4) / 1e4;
      });
    }
    function scvFill(it) {
      var cur = it.curve && it.curve.pts ? it.curve : null; refs.scv.hidden = !cur;
      refs.scvpre.querySelectorAll('[data-scv]').forEach(function (b) { var k = b.getAttribute('data-scv'); b.setAttribute('aria-checked', String(cur ? (k === (cur.preset || 'custom')) : k === 'none')); });
      if (!SCV.drag) { SCV.sid = it.id; SCV.c = cur ? JSON.parse(JSON.stringify(cur)) : null; if (!SCV.c || SCV.sel >= SCV.c.pts.length) SCV.sel = -1; }
      if (cur) requestAnimationFrame(scvDraw);
    }
    function scvWire(sid) {
      var cv = refs.scvcv; if (!cv) return; SCV.sid = sid; SCV.sel = -1;
      refs.scvpre.addEventListener('click', function (e) { var b = e.target.closest('[data-scv]'); if (!b) return; var k = b.getAttribute('data-scv'), P = window.TLSHARED.SPEEDCURVE.PRESETS.find(function (p) { return p[0] === k; });
        if (k === 'none') { if (item(sid) && item(sid).curve) scvCommit(null, LC.t('reel.insp.s.scvWire.01')); return; }
        SCV.sel = -1; scvCommit({ pts: k === 'custom' ? [[0, 1], [0.5, 1], [1, 1]] : P[2] }, LC.t('reel.insp.c.scvWire.01', { v: (P ? P[1] : LC.t('reel.insp.s.buildStory.03')) + '' }), k); });
      el.querySelector('[data-k="scv-clr"]').addEventListener('click', function () { scvCommit(null, LC.t('reel.insp.s.scvWire.01')); });
      el.querySelector('[data-k="scv-del"]').addEventListener('click', function () { scvDel(); });
      function scvDel() { if (!SCV.c || !(SCV.sel > 0 && SCV.sel < SCV.c.pts.length - 1)) return; var c = JSON.parse(JSON.stringify(SCV.c)); c.pts.splice(SCV.sel, 1); SCV.sel = -1; scvCommit(c, LC.t('reel.insp.s.scvDel.01'), 'custom'); }
      function near(e) { var r = cv.getBoundingClientRect(), G = scvGeo(cv), x = e.clientX - r.left, y = e.clientY - r.top, best = -1, bd = 12; (SCV.c ? SCV.c.pts : []).forEach(function (p, k) { var d = Math.hypot(G.X(p[0]) - x, G.Y(p[1]) - y); if (d < bd) { bd = d; best = k; } }); return { k: best, x: x, y: y, G: G }; }
      cv.addEventListener('pointerdown', function (e) { if (e.button !== 0 || !SCV.c) return; var n = near(e); SCV.sel = n.k; if (n.k >= 0) { SCV.drag = { k: n.k, id: e.pointerId, moved: false }; try { cv.setPointerCapture(e.pointerId); } catch (_) {} } cv.focus({ preventScroll: true }); scvDraw(); e.preventDefault(); });
      cv.addEventListener('pointermove', function (e) { var d = SCV.drag; if (!d || e.pointerId !== d.id) return; var r = cv.getBoundingClientRect(), G = scvGeo(cv), P = SCV.c.pts, k = d.k, x = e.clientX - r.left, y = e.clientY - r.top;
        var v = G.V(y); if (Math.abs(Math.log2(v)) < 0.06) v = 1; P[k][1] = Math.round(v * 1000) / 1000;
        if (k > 0 && k < P.length - 1) P[k][0] = Math.round(clamp(G.U(x), P[k - 1][0] + 0.02, P[k + 1][0] - 0.02) * 1e4) / 1e4;
        d.moved = true; scvDraw(); });
      function up(e) { var d = SCV.drag; if (!d || (e && e.pointerId !== d.id)) return; SCV.drag = null; if (d.moved) scvCommit(SCV.c, LC.t('reel.insp.s.up.01'), 'custom'); }
      cv.addEventListener('pointerup', up); cv.addEventListener('pointercancel', up);
      cv.addEventListener('dblclick', function (e) { if (!SCV.c) return; var n = near(e); if (n.k >= 0) return; if (SCV.c.pts.length >= 10) { if (store.toast) store.toast(LC.t('reel.insp.s.scvWire.02')); return; } var u = n.G.U(n.x); if (u <= 0.01 || u >= 0.99) return;
        var c = JSON.parse(JSON.stringify(SCV.c)), v = Math.round(n.G.V(n.y) * 1000) / 1000; c.pts.push([Math.round(u * 1e4) / 1e4, v]); c.pts.sort(function (a, b) { return a[0] - b[0]; }); SCV.sel = c.pts.findIndex(function (p) { return p[1] === v && Math.abs(p[0] - u) < 1e-3; }); scvCommit(c, LC.t('reel.insp.s.scvWire.03'), 'custom'); });
      cv.addEventListener('keydown', function (e) { if (!SCV.c) return; var P = SCV.c.pts;
        if (e.key === 'Delete' || e.key === 'Backspace') { e.preventDefault(); e.stopPropagation(); scvDel(); return; }
        if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { e.preventDefault(); e.stopPropagation(); SCV.sel = clamp((SCV.sel < 0 ? 0 : SCV.sel) + (e.key === 'ArrowRight' ? 1 : -1), 0, P.length - 1); scvDraw(); return; }
        if ((e.key === 'ArrowUp' || e.key === 'ArrowDown') && SCV.sel >= 0) { e.preventDefault(); e.stopPropagation(); var c = JSON.parse(JSON.stringify(SCV.c)); c.pts[SCV.sel][1] = Math.round(clamp(Math.pow(2, Math.log2(c.pts[SCV.sel][1]) + (e.key === 'ArrowUp' ? 0.1 : -0.1) * (e.shiftKey ? 5 : 1)), 0.1, 10) * 1000) / 1000; scvCommit(c, LC.t('reel.insp.s.up.01'), 'custom'); }
      });
    }
    function wireStory(sid) {
      function q(k) { return el.querySelector('[data-k="' + k + '"]'); }
      /* 速度：radiogroup，←→ 移動 */
      var seg = refs.speed;
      seg.addEventListener('click', function (e) {
        var b = e.target.closest('[data-speed]'); if (!b) return;
        var s = Number(b.getAttribute('data-speed')), it = item(sid);
        if (it && (num(it.speed, 1) !== s || it.curve)) editItem(LC.t('reel.insp.s.wireStory.01'), sid, function (x) { x.speed = s; delete x.curve; });   /* 選固定速度＝拿掉變速曲線 */
      });
      seg.addEventListener('keydown', function (e) {
        var d = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key]; if (!d && e.key !== 'Home' && e.key !== 'End') return;
        e.preventDefault(); e.stopPropagation();
        var it = item(sid); if (!it) return;
        var i = SPEEDS.indexOf(num(it.speed, 1)); if (i < 0) i = 2;
        i = e.key === 'Home' ? 0 : e.key === 'End' ? SPEEDS.length - 1 : clamp(i + d, 0, SPEEDS.length - 1);
        var s = SPEEDS[i];
        if (s !== num(it.speed, 1)) editItem(LC.t('reel.insp.s.wireStory.01'), sid, function (x) { x.speed = s; });
        var b = seg.querySelector('[data-speed="' + s + '"]'); if (b) b.focus();
      });
      var spI = q('spd');
      function spSet(v, merge) { v = Math.round(clamp(num(v, 1), 0.25, 4) * 100) / 100; var it = item(sid); if (!it || (num(it.speed, 1) === v && !it.curve)) return; editItem(LC.t('reel.insp.s.wireStory.01'), sid, function (x) { x.speed = v; delete x.curve; }, merge ? { merge: 'speed:' + sid } : undefined); }
      spI.addEventListener('input', function () { var v = Number(spI.value); if (store.run) store.run('speed.live', sid, v); });   /* 拖的時候監視器即時換速度，放開才寫進故事 */
      spI.addEventListener('change', function () { spSet(spI.value); });
      scvWire(sid);
      q('mute').addEventListener('change', function (e) { var v = e.target.checked; editItem(v ? LC.t('reel.insp.s.allVal.01') : LC.t('reel.insp.s.wireStory.02'), sid, function (x) { x.mute = v; }); });
      /* 構圖：縮放滑桿（數值欄 kacha-49 拿掉；位置在構圖墊拖） */
      var zI = q('zoomr');
      function zNow() { var it = item(sid); return it ? clampCrop(media(it.media), Object.assign({ cx: 0.5, cy: 0.5, zoom: 1 }, store.kfCrop(it) || {}, { zoom: Number(zI.value) })) : null; }
      zI.addEventListener('input', function () { var c = zNow(); if (c && store.run) store.run('crop.live', sid, c); });
      zI.addEventListener('change', function () { var c = zNow(); if (c) setCrop(sid, c, LC.t('reel.insp.s.wireStory.03')); });
      /* 旋轉（kacha-54）：拖的時候監視器即時轉（kgrot.glsl），放開才寫進故事；監視器上的旋轉把手改的也是這個值 */
      var rI = q('rotr');
      function rotSet(v, label) { v = Math.round(clamp(num(v, 0), -180, 180) * 10) / 10; var it = item(sid); if (!it) return; var cur = KFN.has(it, 'rot') ? KFN.value('story', it, 'rot', store.kfT(sid)) : num(it.rot, 0); if (Math.abs(cur - v) < 0.05) return; editItem(label || LC.t('reel.insp.s.rotSet.01'), sid, function (x) { if (KFN.has(x, 'rot')) KFN.setProps('story', x, { rot: v }, store.kfT(sid)); else if (Math.abs(v) < 0.05) delete x.rot; else x.rot = v; }); }   /* kacha-56：旋轉有關鍵影格＝在播放頭打點 */
      rI.addEventListener('input', function () { if (store.run) store.run('rot.live', sid, Number(rI.value)); });
      rI.addEventListener('change', function () { rotSet(rI.value); });
      /* 位置 X／Y（P2b）：拖的時候監視器即時（同構圖墊的 crop.live），放開寫入；有關鍵影格＝在播放頭打點 */
      [['cxr', 'cx'], ['cyr', 'cy']].forEach(function (d) {
        var inp = q(d[0]);
        function cNow() { var it = item(sid); if (!it) return null; var c = Object.assign({ cx: 0.5, cy: 0.5, zoom: 1 }, store.kfCrop(it) || {}); c[d[1]] = Number(inp.value); return clampCrop(media(it.media), c); }
        inp.addEventListener('input', function () { var c = cNow(); if (c && store.run) store.run('crop.live', sid, c); });
        inp.addEventListener('change', function () { var c = cNow(); if (c) setCrop(sid, c, LC.t('reel.insp.s.wireStory.04')); });
      });
      /* 小節「全部重設」：構圖＝置中、100%、0°（有關鍵影格的屬性在播放頭打點）；調色＝無＋三條歸零 */
      el.querySelectorAll('[data-prall]').forEach(function (b) { b.addEventListener('click', function (ev) { var w = b.getAttribute('data-prall'); if (/^co-/.test(w)) { ev.preventDefault(); ev.stopPropagation(); }   /* 收合組標題上的 ↺：不要順便開／關那組 */
        if (w === 'crop' && cardOn(item(sid))) { editItem(CMP_TX.undoReset, sid, function (x) { x.frame = Object.assign({}, x.frame, { width: CARD_DEF.width, cy: CARD_DEF.cy, radius: CARD_DEF.radius }); if (KFN.has(x, 'rot')) KFN.setProps('story', x, { rot: 0 }, store.kfT(sid)); else delete x.rot; }); return; }   /* compose：卡片＝卡片寬／位置／圓角／旋轉回預設（範圍不動） */
        if (w === 'crop') editItem(LC.t('reel.insp.s.wireStory.05'), sid, function (x) { var t = store.kfT(sid), vals = { cx: 0.5, cy: 0.5, zoom: 1 }; if (KFN.has(x, 'rot')) vals.rot = 0; else delete x.rot; KFN.setProps('story', x, vals, t); if (x.crop && x.crop.cx === 0.5 && x.crop.cy === 0.5 && x.crop.zoom === 1) delete x.crop; });
        /* 'color'／'co-light'／'co-tone'＝COPAGE.wire 自己接（intcol） */
      }); });
      segWire(refs.rotbg, function (v) { editItem(cmf(CMP_TX.undoBg, { v: v === 'black' ? CMP_TX.bgBlack : CMP_TX.bgBlur }), sid, function (x) { if (v === 'black') x.rot_bg = 'black'; else x.rot_bg = 'blur'; if (x.rot_bg === 'blur' && !(x.frame && x.frame.bg === 'dark')) delete x.rot_bg; }); });   /* compose：背景只有一個（旋轉、完整、卡片外面）；舊卡片 frame.bg dark 時選模糊要明寫 blur 才蓋得過 */   /* kacha-59：旋轉後空出的地方＝模糊背景（預設，同一格放大模糊）或黑 */
      q('center').addEventListener('click', function () { var it = item(sid); if (it) setCrop(sid, clampCrop(media(it.media), { cx: 0.5, cy: 0.5, zoom: num((store.kfCrop(it) || {}).zoom, 1) }), LC.t('reel.insp.s.wireStory.07')); });
      q('face').addEventListener('click', function () {
        if (store.run && window.ReelMonitor) { store.run('crop.face'); return; }   /* W4（#19）：跟 F 鍵同一條（monitor.js face：faces.json／沒偵測過就跑 face_detect——Mac 用 Vision；沒有才退回 VLM 框）；原本只看 VLM 框，Mac 沒有＝按不了 */
        var it = item(sid); if (!it) return; var m = media(it.media), w = winAt(m, it);
        var c = w && faceCrop(m, w.bbox, num((store.kfCrop(it) || {}).zoom, 1)); if (c) setCrop(sid, c, LC.t('reel.insp.s.wireStory.08'));
      });
      /* 聲音 */
      fxBind(); fxWire(function () { var it = item(sid); return it && it.audio_fx; }, function (label, fn) { editItem(label, sid, fn); }, eqInfoClip(sid));
      projAudWire();
      if (refs.asrc) segWire(refs.asrc, function (v) { editItem(v === 'clip' ? LC.t('reel.insp.s.wireStory.09') : LC.t('reel.insp.s.wireStory.10'), sid, function (x) { if (v === 'clip') x.audio_src = 'clip'; else delete x.audio_src; }); });   /* v0.5.21：沒有 audio_src＝自動（主混音） */
      var gI = q('gain'), fiI = q('fin'), foI = q('fout');
      gI.addEventListener('input', function () { if (store.run) store.run('gain.live', sid, Number(gI.value)); });   /* 拖的時候監視器即時換音量 */
      gI.addEventListener('change', function () { var v = Number(gI.value); editItem(LC.t('reel.insp.s.wireStory.11'), sid, function (x) { if (KFN.has(x, 'gain_db')) KFN.setProps('story', x, { gain_db: v }, store.kfT(sid)); else if (v === 0) delete x.gain_db; else x.gain_db = v; }); });
      [[fiI, 'fade_in', LC.t('reel.insp.s.wireStory.12')], [foI, 'fade_out', LC.t('reel.insp.s.wireStory.13')]].forEach(function (p) {
        p[0].addEventListener('change', function () { var v = Number(p[0].value); v = isFinite(v) ? clamp(Math.round(v * 10) / 10, 0, 5) : 0; var it = item(sid); if (it && num(it[p[1]], 0) === v) return; editItem(p[2], sid, function (x) { if (v === 0) delete x[p[1]]; else x[p[1]] = v; }); });
      });
      /* compose：樣式預設格（點一下＝一個復原點）、卡片三列（拖＝監視器即時 frame.live，放開寫入）、選範圍 */
      refs.cmpgrid.addEventListener('click', function (e) { var b = e.target.closest('[data-cmp]'); if (b && !b.disabled) cmpPreset(sid, b.getAttribute('data-cmp')); });
      refs.cmpgrid.addEventListener('keydown', function (e) {   /* radiogroup：←→ 同一列、↑↓ 換列（Space／Enter＝按鈕本身＝套用） */
        var d = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: 3, ArrowUp: -3 }[e.key]; if (!d) return; var bs = Array.prototype.slice.call(refs.cmpgrid.querySelectorAll('[data-cmp]')), i = bs.indexOf(document.activeElement); if (i < 0) return;
        e.preventDefault(); e.stopPropagation(); var n = bs[(i + d + bs.length) % bs.length]; bs.forEach(function (x) { x.tabIndex = x === n ? 0 : -1; }); n.focus();
      });
      [['cmw', 'width', CMP_TX.undoCw, 0.5, 1, 1000], ['cmy', 'cy', CMP_TX.undoCy, 0, 1, 10000], ['cmr', 'radius', CMP_TX.undoRad, 0, 200, 1]].forEach(function (d) {
        var inp = q(d[0]);
        inp.addEventListener('input', function () { var p = {}; p[d[1]] = Number(inp.value); if (store.run) store.run('frame.live', sid, p); });
        inp.addEventListener('change', function () { var v = Number(inp.value), it = item(sid); if (!it || !isFinite(v)) return; v = Math.round(clamp(v, d[3], d[4]) * d[5]) / d[5]; if (Math.abs(num((it.frame || {})[d[1]], CARD_DEF[d[1]]) - v) < 1e-6) return; editItem(d[2], sid, function (x) { var p = {}; p[d[1]] = v; x.frame = Object.assign({}, x.frame || {}, p); }); });
      });
      q('cmpick').addEventListener('click', function () { if (store.run) store.run('cmp.pick', sid); });
      q('cmpdone').addEventListener('click', function () { if (store.run) store.run('cmp.pick', sid, 'done'); });
      q('cmpcancel').addEventListener('click', function () { if (store.run) store.run('cmp.pick', sid, 'cancel'); });
      refs.cmpratio.addEventListener('click', function (e) { var b = e.target.closest('[data-ratio]'); if (b && store.run) store.run('cmp.ratio', b.getAttribute('data-ratio')); });
      q('cmface').addEventListener('click', function () { cardFace(sid); });
      var pkEl = refs.cmppk; function pkLive(e) { if (!document.contains(pkEl)) { window.removeEventListener('reel:cmppick', pkLive); return; } cmpPickUI(sid, e.detail || {}); }
      window.addEventListener('reel:cmppick', pkLive);
      /* 動態（Ken Burns） */
      function kbNow(it) { var m = media(it.media) || {}; var k = it.kb || {}; return { mode: k.mode || (m.kind === 'image' ? 'in' : 'none'), amount: k.amount != null ? num(k.amount, 0.2) : (k.mode && k.mode !== 'none' ? 0.12 : 0.2) }; }   /* 寫入用：已有動態沒寫幅度＝維持舊的 0.12，全新套用＝0.2 */
      segWire(refs.kbmode, function (v) { var it = item(sid); if (it && store.run) store.run('kb.live', sid, { mode: v, amount: kbNow(it).amount }, true); editItem(LC.t('reel.insp.s.wireStory.14'), sid, function (x) { x.kb = { mode: v, amount: kbNow(x).amount }; }); if (v !== 'none') playSegOnce(sid); });   /* fx2 #11：選了動態＝監視器從這段開頭播一次 */
      var kaI = q('kbamt');
      kaI.addEventListener('input', function () { var v = Number(kaI.value); kbLvPaint(v); var it = item(sid); if (it && store.run) store.run('kb.live', sid, { mode: kbNow(it).mode, amount: v }); });
      kaI.addEventListener('change', function () { var v = Number(kaI.value); v = isFinite(v) ? clamp(Math.round(v * 100) / 100, 0.02, 0.5) : 0.2; kaI.value = v; editItem(LC.t('reel.insp.s.wireStory.15'), sid, function (x) { x.kb = { mode: kbNow(x).mode, amount: v }; }); });
      kaI.addEventListener('keydown', function (e) { if (e.key === 'Escape') { e.preventDefault(); var it = item(sid); if (it) kaI.value = kbNow(it).amount; } e.stopPropagation(); });
      /* 調色（col1）：接線本體在 tlshared.js COPAGE.wire（訪談共用）；coA(sid)＝短片的轉接器 */
      COPG.wire(el, coA(sid));
      /* 磨皮 BETA */
      var SKP = { light: [45, 15, 0, 55, 35, 15, 6], medium: [65, 20, 0, 70, 50, 25, 6], strong: [85, 25, 0, 80, 65, 40, 8], blem: [100, 0, 1, 0, 0, 0, 6] };   /* [強度, 銳利, 修瑕疵, 細, 中, 大, 門檻]＝core/skin.py PRESETS（修瑕疵預設關，只修瑕疵＝開） */
      function skNow(x) {   /* 新片段預設＝「輕」組（45／15）；A14：拉桿關著時顯示的預設也用同一組（fillStory 的 pre） */ var k = x.skin || {}, pre = SKP[k.preset] ? k.preset : 'light', P = SKP[pre], a = k.adv || {};
        return { on: !!k.on, preset: pre, amount: num(k.amount, P[0]), sharp: num(k.sharp, P[1]), blemish: k.blemish == null ? !!P[2] : !!k.blemish, adv: { fine: num(a.fine, P[3]), med: num(a.med, P[4]), large: num(a.large, P[5]), thr: num(a.thr, P[6]), lat: num(a.lat, 0), pick: a.pick && typeof a.pick === 'object' ? a.pick : null } }; }
      function setSk(fn, label) { editItem(label, sid, function (x) { var k = skNow(x); fn(k, x); x.skin = { on: k.on, preset: k.preset, amount: Math.round(k.amount), blemish: k.blemish, sharp: Math.round(k.sharp), adv: { fine: Math.round(k.adv.fine), med: Math.round(k.adv.med), large: Math.round(k.adv.large), thr: Math.round(k.adv.thr), lat: Math.round(k.adv.lat) } }; if (k.adv.pick) x.skin.adv.pick = k.adv.pick; }); }
      function skLiveNow(patch) { var it2 = item(sid); if (!it2 || !store.run) return; var k = skNow(it2); store.run('skin.live', sid, Object.assign({ amount: k.amount / 100, sharp: k.sharp / 100, on: k.on, blem: k.blemish }, patch)); }   /* sk100：開關即時走 uniform（放開／存檔後背景產新 shader 再原地換） */
      q('skon').addEventListener('change', function () { var on = q('skon').checked; skLiveNow({ on: on }); setSk(function (k) { k.on = on; }, on ? LC.t('reel.insp.s.wireStory.16') : LC.t('reel.insp.s.wireStory.17')); });
      q('skblem').addEventListener('change', function () { var on = q('skblem').checked; skLiveNow({ blem: on }); setSk(function (k) { k.blemish = on; }, on ? LC.t('reel.insp.s.wireStory.18') : LC.t('reel.insp.s.wireStory.19')); });
      /* 強度／銳利：拖＝input（監視器即時），放開＝寫進故事。2026-11-19 Windows 實測拖到 10、story 仍 85＝放開前面板被重填（fill 把拉桿蓋回故事值），change 讀到舊值。
         修法：input 記下待寫值＋標記拖動中（fill 不蓋）；change／pointerup／blur 任一先到就提交，提交後清掉（只寫一次） */
      var skPend = {};
      [['skamt', 'amount'], ['sksharp', 'sharp']].forEach(function (p) {
        var inp = q(p[0]);
        var commit = function () { if (skPend[p[0]] == null) return; var v = skPend[p[0]]; delete skPend[p[0]]; setSk(function (k) { k[p[1]] = v; }, LC.t('reel.insp.c.commit.01', { v: (p[1] === 'amount' ? IN_TX.skAmt : IN_TX.skSharp) + '' })); };
        inp.addEventListener('input', function () { var it2 = item(sid); if (!it2) return; skPend[p[0]] = Number(inp.value); var k = skNow(it2); k[p[1]] = Number(inp.value); if (p[1] === 'amount' && refs.sklv) refs.sklv.textContent = skLvTx(inp.value); if (store.run) store.run('skin.live', sid, { amount: k.amount / 100, sharp: k.sharp / 100 }); });
        inp.addEventListener('change', function () { if (skPend[p[0]] == null) skPend[p[0]] = Number(inp.value); commit(); });
        inp.addEventListener('pointerup', commit); inp.addEventListener('keyup', commit); inp.addEventListener('blur', commit);
        inp._skPending = function () { return skPend[p[0]] != null; };
      });
      /* 進階吸管：取臉部小圖 → 點小圖取樣（core/skin.py --pick-frame／--pick-at）；「自動」＝拿掉 pick */
      var skPickT = function () { var it2 = item(sid); if (!it2) return 0; var L2 = store.layoutOf ? store.layoutOf(story()).filter(function (o) { return o.c.id === sid; })[0] : null, vt = num(store.view && store.view.t, 0);
        var off = L2 && vt >= L2.t && vt <= L2.t + L2.d ? (vt - L2.t) * num(it2.speed, 1) : (num(it2.out_s, 0) - num(it2.in_s, 0)) / 2; return Math.min(num(it2.out_s, 0) - 0.05, num(it2.in_s, 0) + off); };
      q('skpick').addEventListener('click', function () { var box = refs.skpickbox, im = refs.skpickimg; refs.skst.textContent = IN_TX.skPickBusy;
        Promise.resolve(window.APP && window.APP.call('skin_pick', { clip: sid, t: skPickT() })).then(function (r) { if (!r || !r.ok || !r.file) { if (store.toast) store.toast(IN_TX.skPickFail.replace('{e}', String((r && r.error) || '?'))); fill(); return; }
          im.src = 'file:///' + String(r.file).replace(/\\/g, '/').replace(/^\/+/, '') + '?t=' + Date.now(); box.hidden = false; fill(); }); });
      refs.skpickimg.addEventListener('click', function (e) { var r0 = refs.skpickimg.getBoundingClientRect(); if (!r0.width || !r0.height) return; var u = (e.clientX - r0.left) / r0.width, v = (e.clientY - r0.top) / r0.height;
        Promise.resolve(window.APP && window.APP.call('skin_pick', { clip: sid, at: 1, u: u, v: v })).then(function (r) { if (!r || !r.ok || !r.pick) { if (store.toast) store.toast(IN_TX.skPickFail.replace('{e}', String((r && r.error) || '?'))); return; }
          setSk(function (k) { k.adv.pick = r.pick; }, LC.t('reel.insp.s.wireStory.20')); }); });
      q('skauto').addEventListener('click', function () { refs.skpickbox.hidden = true; setSk(function (k) { k.adv.pick = null; }, LC.t('reel.insp.s.wireStory.21')); });
      [['skfine', 'fine'], ['skmed', 'med'], ['sklarge', 'large'], ['skthr', 'thr'], ['sklat', 'lat']].forEach(function (p) {
        var inp = q(p[0]); inp.addEventListener('change', function () { var v = Number(inp.value); setSk(function (k) { k.adv[p[1]] = v; }, LC.t('reel.insp.s.wireStory.22')); });
      });
      /* 轉場 */
      function setTr(type, dur, label) { editItem(label, sid, function (x) { if (type === 'cut') delete x.trans_in; else x.trans_in = { type: type, dur: dur }; }); }
      refs.trtype.addEventListener('click', function (e) { var bt = e.target.closest('[data-tr]'); if (!bt || bt.disabled) return; var v = bt.getAttribute('data-tr'), it = item(sid); if (!it || story().indexOf(it) === 0) return; var d = num(it.trans_in && it.trans_in.dur, 0.3), t = (window.REEL_TR || []).filter(function (x) { return x[0] === v; })[0]; setTr(v, d, v === 'cut' ? LC.t('reel.insp.s.wireStory.23') : LC.t('reel.insp.c.wireStory.03', { v: (t ? t[1] : v) + '' })); });
      var tdI = q('trdur');
      tdI.addEventListener('change', function () { var it = item(sid); if (!it) return; var v = Number(tdI.value); v = isFinite(v) ? clamp(Math.round(v * 10) / 10, 0.1, 2) : 0.3; tdI.value = v; var ty = (it.trans_in && it.trans_in.type) || 'cut'; if (ty === 'cut') return; setTr(ty, v, LC.t('reel.insp.s.wireStory.24')); });
      tdI.addEventListener('keydown', function (e) { if (e.key === 'Escape') { e.preventDefault(); var it = item(sid); tdI.value = num(it && it.trans_in && it.trans_in.dur, 0.3); } e.stopPropagation(); });
      /* 換一段 */
      refs.wins.addEventListener('click', function (e) {
        var b = e.target.closest('[data-wi]'); if (!b) return;
        var it = item(sid); if (!it) return; var m = media(it.media) || {}, w = (m.windows || [])[Number(b.getAttribute('data-wi'))]; if (!w) return;
        var fps = fpsOf(m), D = durOf(m), len = num(it.out_s, 0) - num(it.in_s, 0);
        var wd = num(w.dur, len) > 0 ? num(w.dur, len) : len;
        if (!(len > 0)) len = wd;
        var a = num(w.t, 0) + Math.max(0, (wd - len) / 2);
        a = snap(clamp(a, 0, Math.max(0, D - len)), fps); var bnd = r3(Math.min(D, snap(a + len, fps)));
        editItem(LC.t('reel.insp.s.mount.19'), sid, function (x) {
          x.in_s = r3(a); x.out_s = bnd;
          if (w.note != null) x.note = w.note; if (w.flags != null) x.flags = w.flags; if (w.score != null) x.score = w.score;
        });
      });
      q('remove').addEventListener('click', function () {
        var st = story(), i = st.findIndex(function (s) { return s.id === sid; }); if (i < 0) return;
        var next = st[i + 1] || st[i - 1];
        edit(LC.t('reel.insp.s.wireStory.25'), function (s) { var j = s.findIndex(function (x) { return x.id === sid; }); if (j >= 0) s.splice(j, 1); });
        if (next) store.select('story', next.id); else store.select(null, null);
      });
    }

    /* ── compose（0.5.87 構圖重設計）：擺法、預設格、卡片範圍、縮圖 ── */
    function cmpMode(it) { return cardOn(it) ? 'card' : num((store.kfCrop(it) || it.crop || {}).zoom, 1) < 0.9999 ? 'full' : 'fill'; }
    function dispOf(m) { return { w: num(m && (m.disp_w || m.w), 1920) || 1920, h: num(m && (m.disp_h || m.h), 1080) || 1080 }; }
    function fitZoom(m) { var d = dispOf(m), a = d.w / d.h, AR = CV().ar, z = a > AR ? AR / a : a / AR; return Math.max(ZMIN, Math.floor(Math.min(1, z) * 100) / 100); }   /* 完整＝整張塞進 9:16（16:9 素材約 31%） */
    function faceOf(sid) { var M = window.ReelMonitor; try { return M && M.faceInfo ? M.faceInfo(sid) : null; } catch (e) { return null; } }
    function cardRange(m, sid) {   /* 待裁示 #8：第一次點卡片＝有人臉偵測結果→以臉為中心的 4:3；沒有→來源中間 80%、原比例 */
      var f = faceOf(sid), d = dispOf(m); if (!f || !f.box) return { x: 0.1, y: 0.1, w: 0.8, h: 0.8 };
      var fh = Math.max(0.05, f.box[3] - f.box[1]), h = clamp(fh * 3.2, 0.3, 1), w = h * d.h * 4 / 3 / d.w; if (w > 1) { w = 1; h = d.w * 3 / 4 / d.h; }
      return { x: r3(clamp(f.cx - w / 2, 0, 1 - w)), y: r3(clamp(f.cy - h / 2, 0, 1 - h)), w: r3(w), h: r3(h) };
    }
    function cmpPreset(sid, key) {
      var it = item(sid); if (!it) return; var m = media(it.media) || {}, p = key.split('.'), mode = p[0], v = p[1], label = cmf(CMP_TX.undoPreset, { m: CMP_TX.m[mode], v: CMP_TX.v[v] });
      if (window.ReelMonitor && store.run && mode !== 'card') store.run('cmp.pick', sid, 'done');
      editItem(label, sid, function (x) {
        var cur = Object.assign({ cx: 0.5, cy: 0.5, zoom: 1 }, store.kfCrop(x) || x.crop || {});
        if (mode !== 'card' && x.frame && x.frame.on) x.frame = Object.assign({}, x.frame, { on: false });   /* 切擺法不刪另一種的值（範圍留著，切回卡片＝上次的樣子） */
        if (mode === 'fill') { var c = clampCrop(m, { cx: v === 'center' ? 0.5 : cur.cx, cy: v === 'center' ? 0.5 : cur.cy, zoom: Math.max(1, num(cur.zoom, 1)) }); KFN.setProps('story', x, c, store.kfT(sid)); if (x.crop && x.crop.cx === 0.5 && x.crop.cy === 0.5 && x.crop.zoom === 1 && !KFN.has(x, 'cx') && !KFN.has(x, 'cy') && !KFN.has(x, 'zoom')) delete x.crop; return; }
        if (v === 'black') x.rot_bg = 'black'; else if (x.frame && x.frame.bg === 'dark') x.rot_bg = 'blur'; else delete x.rot_bg;
        if (mode === 'full') { ['cx', 'cy', 'zoom'].forEach(function (k) { if (x.kf) delete x.kf[k]; }); x.crop = clampCrop(m, { cx: 0.5, cy: 0.5, zoom: fitZoom(m) }); return; }   /* 構圖關鍵影格的 zoom 範圍 1～ZMAX：完整＝拿掉位置／縮放關鍵影格 */
        var f = x.frame || {}, nf = Object.assign({}, f, { on: true, v: 2 }); if (f.w == null || f.h == null) Object.assign(nf, cardRange(m, sid)); x.frame = nf;
      });
      if (mode === 'fill' && v === 'face' && store.run) setTimeout(function () { store.run('crop.face'); }, 0);   /* 臉部＝現在的臉部置中（F）：沒偵測過就跑 face_detect */
    }
    function cardFace(sid) {
      var it = item(sid); if (!it) return; var f = faceOf(sid), M = window.ReelMonitor;
      if (!f || !f.box) { if (M && M.faceDetect && M.faceDetect(sid)) { if (store.toast) store.toast(CMP_TX.faceBusy); } else if (store.toast) store.toast(CMP_TX.noFace); return; }
      var r = it.frame || {}, w = num(r.w, 0.8), h = num(r.h, 0.8);
      editItem(CMP_TX.undoFace, sid, function (x) { x.frame = Object.assign({}, x.frame || {}, { x: r3(clamp(f.cx - w / 2, 0, 1 - w)), y: r3(clamp(f.cy - h / 2, 0, 1 - h)) }); });
    }
    function cmpPickUI(sid, d) {
      if (!refs.cmppk) return; var on = !!(d && d.on && d.sid === sid), was = !refs.cmppk.hidden; refs.cmppk.hidden = !on; if (on && !was) try { refs.cmppk.scrollIntoView({ block: 'nearest' }); } catch (e) {}   /* 選範圍：右欄的形狀 chips／完成捲進可視範圍 */ refs.pickbtn.setAttribute('aria-pressed', String(on));
      refs.cmpratio.querySelectorAll('[data-ratio]').forEach(function (b) { b.setAttribute('aria-checked', String(on && b.getAttribute('data-ratio') === d.ratio)); });
      if (on && d.f) { var m = media((item(sid) || {}).media) || {}, dd = dispOf(m); refs.cmprng.textContent = cmf(CMP_TX.range, { w: Math.round(d.f.w * dd.w), h: Math.round(d.f.h * dd.h) }); }
      else { var it = item(sid); if (it) cmpRange(it); }
    }
    function cmpRange(it) { var m = media(it.media) || {}, dd = dispOf(m), f = it.frame || {}; refs.cmprng.textContent = cmf(CMP_TX.range, { w: Math.round(num(f.w, CARD_DEF.w) * dd.w), h: Math.round(num(f.h, CARD_DEF.h) * dd.h) }); }
    var cmpImgs = {};
    function cmpImg(u) { if (!u) return null; var o = cmpImgs[u]; if (!o) { o = cmpImgs[u] = new Image(); o.onload = function () { var it = store.sel && store.sel.kind === 'story' ? item(store.sel.id) : null; if (it) { if (refs.cmpgrid) refs.cmpgrid._k = ''; cmpThumbs(it); } }; o.src = u; } return o.complete && o.naturalWidth ? o : null; }
    function cmpSrc(it, m) {   /* 縮圖：播放頭那一格（不在這段＝這段中間）的縮圖條；沒有＝素材縮圖 */
      var t = (num(it.in_s, 0) + num(it.out_s, 0)) / 2;
      try { var L = store.layoutOf(store.story), i = store.story.indexOf(it), vt = num(store.view && store.view.t, 0); if (i >= 0 && vt >= L[i].t && vt < L[i].t + L[i].d) t = num(it.in_s, 0) + (vt - L[i].t) * num(it.speed, 1); } catch (e) {}
      var rot = Math.abs(num(m.rotate != null ? m.rotate : m.rot, 0)) % 180;
      if (m.strip && m.kind !== 'image' && !rot) { var im = cmpImg(fileUrl(m.strip)); if (im) { var n = m.strip_n || 10, k = clamp(Math.floor(t / (num(m.dur, 1) || 1) * n), 0, n - 1), tw = im.naturalWidth / n; return { im: im, sx: k * tw, sy: 0, sw: tw, sh: im.naturalHeight, k: 's' + k }; } }
      var tb = cmpImg(fileUrl(m.thumb)); return tb ? { im: tb, sx: 0, sy: 0, sw: tb.naturalWidth, sh: tb.naturalHeight, k: 't' } : null;
    }
    function cmpThumbs(it) {   /* 6 格用跟監視器／輸出同一套幾何畫成品縮圖（56×100，畫布 2 倍） */
      if (!it || !refs.cmpgrid) return; var m = media(it.media) || {}, S = cmpSrc(it, m), fc = faceOf(it.id), fr = Object.assign({}, CARD_DEF, it.frame || {}), cr = store.kfCrop(it) || it.crop || {};
      var k = JSON.stringify([it.id, S && S.k, fr, cr.zoom, fc && [fc.cx, fc.cy]]); if (k === refs.cmpgrid._k) return; refs.cmpgrid._k = k;   /* cmp122：快取記在這組格子身上——右欄重建（換頁籤／重開）新畫布是黑的，全域快取會誤判『已畫過』而不重畫 */
      refs.cmpgrid.querySelectorAll('[data-cmp]').forEach(function (b) {
        var cv = b.querySelector('canvas'); if (!cv) return; var g = cv.getContext('2d'), W = cv.width, H = cv.height; g.save(); g.filter = 'none'; g.fillStyle = '#000'; g.fillRect(0, 0, W, H); if (!S) { g.restore(); return; }
        var p = b.getAttribute('data-cmp').split('.'), aw = S.sw, ah = S.sh, black = p[1] === 'black';
        var draw = function (x, y, w, h, dx, dy, dw, dh) { g.drawImage(S.im, S.sx + x * S.sw, S.sy + y * S.sh, Math.max(1, w * S.sw), Math.max(1, h * S.sh), dx, dy, dw, dh); };
        var cover = function (x, y, w, h) { var ra = (w * aw) / (h * ah), dw, dh; if (ra > W / H) { dh = H; dw = H * ra; } else { dw = W; dh = W / ra; } g.filter = 'blur(4px) brightness(0.4)'; draw(x, y, w, h, (W - dw) / 2, (H - dh) / 2, dw, dh); g.filter = 'none'; };
        if (p[0] === 'fill') { var bx = boxFrac(m, Math.max(1, num(cr.zoom, 1))), fx = p[1] === 'face' && fc ? fc.cx : 0.5, fy = p[1] === 'face' && fc ? fc.cy : 0.5; draw(clamp(fx - bx.w / 2, 0, 1 - bx.w), clamp(fy - bx.h / 2, 0, 1 - bx.h), bx.w, bx.h, 0, 0, W, H); }
        else if (p[0] === 'full') { if (!black) cover(0, 0, 1, 1); var ra = aw / ah, dw = W, dh = W / ra; if (dh > H) { dh = H; dw = H * ra; } draw(0, 0, 1, 1, (W - dw) / 2, (H - dh) / 2, dw, dh); }
        else { var f = it.frame && it.frame.w != null ? fr : Object.assign({}, fr, cardRange(m, it.id)); if (!black) cover(f.x, f.y, f.w, f.h);
          var asp = (f.w * aw) / (f.h * ah), cw = W * clamp(num(f.width, 0.88), 0.5, 1), ch = cw / asp; if (ch > H * 0.62) { ch = H * 0.62; cw = ch * asp; } var px = (W - cw) / 2, py = clamp(num(f.cy, 0.45) * H - ch / 2, 0, H - ch), rr = Math.min(num(f.radius, 36) * W / CV().w, cw / 2, ch / 2);
          g.save(); g.beginPath(); if (g.roundRect) g.roundRect(px, py, cw, ch, rr); else g.rect(px, py, cw, ch); g.shadowColor = 'rgba(0,0,0,.6)'; g.shadowBlur = 8; g.shadowOffsetY = 2; g.fillStyle = '#000'; g.fill(); g.shadowColor = 'transparent'; g.clip(); draw(f.x, f.y, f.w, f.h, px, py, cw, ch); g.restore(); }
        g.restore();
      });
    }
    function cmpLegacy() {   /* 待裁示 #3：0.5.85 隱藏期間設過 frame.on 的片段（沒有 v）維持關；開專案時只問一次〔恢復〕〔不用〕（settings.compose_ask） */
      if (!store.data || !store.settings || !store.setSettings) return; var S = store.settings() || {}; if (S.compose_ask) return;
      var L = story().filter(function (x) { return x.frame && x.frame.on && !(+x.frame.v >= 2); }); if (!L.length) return;
      Promise.resolve(store.setSettings({ compose_ask: 1 }, '')).catch(function () {});
      if (store.toast) store.toast(cmf(CMP_TX.restore, { n: L.length }), { ms: 15000, acts: [[CMP_TX.restoreYes, function () { var n = 0; edit(CMP_TX.restoreYes, function (st) { st.forEach(function (x) { if (x.frame && x.frame.on && !(+x.frame.v >= 2)) { x.frame = Object.assign({}, x.frame, { v: 2 }); n++; } }); }); if (store.toast) store.toast(cmf(CMP_TX.restoreDone, { n: n }), { undo: 'cmp' }); }], [CMP_TX.restoreNo, function () {}]] });
    }
    if (store.on) store.on('data', function () { setTimeout(cmpLegacy, 1200); });
    if (store.data && store.data.media) setTimeout(cmpLegacy, 1200);
    function setCrop(sid, c, label) {
      var it = item(sid); var o = (it && store.kfCrop(it)) || {};
      if (o.cx === c.cx && o.cy === c.cy && o.zoom === c.zoom) { fill(true); return; }
      editItem(label, sid, function (x) {   /* kacha-56：有關鍵影格的屬性＝在播放頭新增／更新關鍵影格，其餘照舊改靜態值 */
        var cur = store.kfCrop(x) || {}, vals = {}; ['cx', 'cy', 'zoom'].forEach(function (k) { if (!KFN.has(x, k) || Math.abs(c[k] - (cur[k] != null ? cur[k] : 0)) > 1e-4) vals[k] = c[k]; });
        KFN.setProps('story', x, vals, store.kfT(sid));
      });
    }

    /* 這段落在哪個窗口（重疊最多的） */
    function winAt(m, it) {
      var ws = (m && m.windows) || [], best = null, bo = 0, a = num(it.in_s, 0), b = num(it.out_s, a);
      ws.forEach(function (w) { var o = Math.min(b, num(w.t, 0) + num(w.dur, 0)) - Math.max(a, num(w.t, 0)); if (o > bo) { bo = o; best = w; } });
      return best;
    }

    function setVal(inp, v) { if (inp && document.activeElement !== inp && inp.value !== String(v)) inp.value = v; }

    /* col1：風格 LUT 縮圖列＋強度、Log 還原列（fillStory 呼叫） */
    function coFrame(it) {   /* 縮圖那一格：播放頭在這段裡＝那格（取整秒好快取），否則片段正中間（＝shell.js colFrame） */
      var m = media(it.media), src = m && (m.abs || m.path); if (!src || !store.layoutOf) return null; var st = story(), i = st.indexOf(it), o = store.layoutOf(st)[i], t0 = (store.view && store.view.t) || 0, i0 = +it.in_s || 0, i1 = it.out_s != null ? +it.out_s : i0;
      var tin = o && t0 >= o.t && t0 < o.t + o.d ? i0 + (t0 - o.t) * (+it.speed || 1) : (i0 + i1) / 2; return { src: src, t: Math.max(0, Math.round(Math.min(tin, Math.max(i0, i1 - 0.05)))) };
    }
    function fillStory(force) {
      var sel = store.sel, it = item(sel.id); if (!it) return;
      var m = media(it.media) || {}, fps = fpsOf(m), D = durOf(m);
      function q(k) { return el.querySelector('[data-k="' + k + '"]'); }
      var st = story(), idx = st.indexOf(it);
      refs.pos.textContent = (idx + 1) + ' / ' + st.length;
      var srcLen = Math.max(0, num(it.out_s, 0) - num(it.in_s, 0)), sp = num(it.speed, 1);
      /* 幀數一律以成片算：(out−in)／speed×target.fps；入出點 ±1 幀是「來源幀」（VFR／照片用成片幀率），兩者不同時加小字說明 */
      var tfps = num(store.data && store.data.target && store.data.target.fps, 30), rf = function (x) { return Math.round(x * 1000) / 1000; };
      refs.len.innerHTML = '<span>' + LC.t('reel.x.insp.025') + ' <b>' + srcLen.toFixed(2) + ' s</b></span>' + '<span>' + LC.t('reel.x.insp.041') + ' ' + (sp !== 1 ? '<b>' + (srcLen / sp).toFixed(2) + ' s</b>・' : '') + txf('frames', { n: Math.round(srcLen / sp * tfps), fps: rf(tfps) }) + (rf(fps) !== rf(tfps) ? '<small style="color:var(--ri-mute);font-size:11.5px">・' + LC.t('reel.x.insp.042', { fps: rf(fps) + '' }) + '</small>' : '') + '</span>' + (m.kind === 'image' ? '<span>' + IN_TX.photoMax + '</span>' : m.dur > 0 ? '<span>' + LC.t('reel.x.insp.043', { t: mmss(m.dur) }) + '</span>' : '');
      if (refs.tlen) refs.tlen.textContent = (srcLen / sp).toFixed(1) + 's';
      var spI = q('spd'); if (document.activeElement !== spI) spI.value = sp;
      refs.speed.querySelectorAll('[data-speed]').forEach(function (b) {
        var on = Number(b.getAttribute('data-speed')) === sp; b.setAttribute('aria-checked', on ? 'true' : 'false'); b.tabIndex = on ? 0 : -1;
      });
      if (SPEEDS.indexOf(sp) < 0) refs.speed.querySelector('[data-speed="1"]').tabIndex = 0;
      if (it.curve) refs.speed.querySelectorAll('[data-speed]').forEach(function (b) { b.setAttribute('aria-checked', 'false'); });
      if (refs.scv) scvFill(it);
      var mu = q('mute'); mu.checked = !!it.mute;
      refs.mutehint.textContent = m.has_audio === false ? LC.t('reel.insp.s.fillStory.01') : m.kind === 'image' ? LC.t('reel.insp.s.fillStory.02') : '';
      var c = Object.assign({ cx: 0.5, cy: 0.5, zoom: 1 }, store.kfCrop(it) || {});
      var zI = q('zoomr'); if (document.activeElement !== zI) zI.value = num(c.zoom, 1);
      cropLimits(it); [['cxr', 'cx'], ['cyr', 'cy']].forEach(function (d) { var n = q(d[0]); if (document.activeElement !== n) n.value = num(c[d[1]], 0.5); });
      var rI = q('rotr'), rotV = KFN.has(it, 'rot') ? Math.round(KFN.value('story', it, 'rot', store.kfT(it.id)) * 10) / 10 : num(it.rot, 0); if (document.activeElement !== rI) rI.value = rotV; segSet(refs.rotbg, bgBlack(it) ? 'black' : 'blur');
      var cmode = cmpMode(it); refs.rotbg.closest('.r2').style.opacity = (rotV || KFN.has(it, 'rot') || cmode !== 'fill') ? '' : '.55';   /* fx86：縮小也用這個；compose：背景＝旋轉、完整、卡片共用 */
      /* compose：擺法 → 欄名變藍、選中的格、依擺法換列、卡片三列與範圍 */
      el.querySelectorAll('[data-cm]').forEach(function (n) { n.hidden = (n.getAttribute('data-cm') === 'card') !== (cmode === 'card'); });
      refs.cmpmode.textContent = CMP_TX.m[cmode];
      refs.cmpgrid.querySelectorAll('.cmp-col').forEach(function (n) { n.classList.toggle('on', n.getAttribute('data-m') === cmode); });
      { var want = cmode === 'fill' ? (Math.abs(num(c.cx, 0.5) - 0.5) < 0.002 && Math.abs(num(c.cy, 0.5) - 0.5) < 0.002 ? 'fill.center' : '') : cmode + (bgBlack(it) ? '.black' : '.blur'), any = false;
        refs.cmpgrid.querySelectorAll('[data-cmp]').forEach(function (b) { var on = b.getAttribute('data-cmp') === want; if (on) any = true; b.setAttribute('aria-checked', String(on)); if (document.activeElement !== b) b.tabIndex = on ? 0 : -1; });
        if (!any && !refs.cmpgrid.contains(document.activeElement)) { var b0 = refs.cmpgrid.querySelector('[data-cmp^="' + cmode + '"]'); if (b0) b0.tabIndex = 0; } }
      { var fv = Object.assign({}, CARD_DEF, it.frame || {}); setVal(q('cmw'), num(fv.width, 0.88)); setVal(q('cmy'), num(fv.cy, 0.45)); setVal(q('cmr'), num(fv.radius, 36)); if (refs.cmppk.hidden) cmpRange(it); }
      cmpThumbs(it);
      var w = winAt(m, it), hasFace = !!(w && w.bbox && w.bbox.length >= 4);
      refs.facebtn.disabled = !hasFace && !window.ReelMonitor; refs.facebtn.title = window.ReelMonitor ? LC.t('reel.insp.s.fillStory.03') : hasFace ? LC.t('reel.insp.s.fillStory.04') : LC.t('reel.insp.s.fillStory.05');
      var b = boxFrac(m, c.zoom), W = num(m.disp_w || m.w, 0), H = num(m.disp_h || m.h, 0);
      refs.crophint.textContent = W && H ? LC.t('reel.x.insp.044', { w: Math.round(b.w * W) + '', h: Math.round(b.h * H) + '', sw: W + '', sh: H + '' }) + (b.w * W < CV().w * 0.75 ? LC.t('reel.insp.s.fillStory.06') : '') : '';
      /* 聲音 */
      var noAud = m.kind === 'image' || m.has_audio === false || !!it.mute;
      var gI = q('gain'), fiI = q('fin'), foI = q('fout'); [gI, fiI, foI].forEach(function (n) { n.disabled = noAud; });
      var gNow = KFN.has(it, 'gain_db') ? Math.round(KFN.value('story', it, 'gain_db', store.kfT(it.id)) * 10) / 10 : num(it.gain_db, 0); if (document.activeElement !== gI) gI.value = gNow;
      setVal(fiI, num(it.fade_in, 0)); setVal(foI, num(it.fade_out, 0));
      var useMain = m.cam_offset != null && it.audio_src !== 'clip'; if (refs.asrc) segSet(refs.asrc, useMain ? 'main' : 'clip');
      if (useMain && !it.mute) { [gI, fiI, foI].forEach(function (n) { n.disabled = false; }); }
      fxFill(it.audio_fx, noAud && !(m.cam_offset != null && it.audio_src !== 'clip' && !it.mute)); projAudFill(force);
      refs.audst.textContent = it.mute ? LC.t('reel.insp.s.fillStory.07') : useMain ? LC.t('reel.insp.s.fillStory.08') : m.kind === 'image' ? LC.t('reel.insp.s.fillStory.09') : m.has_audio === false ? LC.t('reel.insp.s.fillStory.10') : '';
      /* 動態：照片預設推近，影片預設無 */
      var kb = kbOf(it, m); segSet(refs.kbmode, kb.mode); setVal(q('kbamt'), kb.amount); q('kbamt').disabled = kb.mode === 'none'; kbLvPaint(kb.amount, kb.mode); { var kr = q('kbamt').closest('.prr'); if (kr) PR.sync(kr); }
      refs.kbst.textContent = it.kb ? '' : m.kind === 'image' ? LC.t('reel.insp.s.fillStory.11') : LC.t('reel.insp.s.fillStory.12');
      /* 調色（col1） */
      var co = it.color || {}, cpre = co.preset || 'none', cN = COPG.fill(el, coA(sel.id));   /* intcol：拉桿／組標題／風格 LUT／Log 區／提示＝COPAGE.fill */
      { var cr = el.querySelector('[data-prall="crop"]'); if (cr) cr.classList.toggle('off', !(it.crop || it.rot || KFN.has(it, 'cx') || KFN.has(it, 'cy') || KFN.has(it, 'zoom') || KFN.has(it, 'rot'))); }
      refs.colst.textContent = !it.color ? LC.t('reel.insp.s.fillStory.13') : cN.on ? '' : CX('tileOff');
      el.querySelectorAll('[data-k="coon"]').forEach(function (b) { b.setAttribute('aria-pressed', String(cN.on)); b.title = cN.on ? CX('on') : CX('offTip'); b.disabled = !it.color; });
      coMyPaint();
      coNaSync();
      { var RS = window.ReelMonitor, spOn = !!(RS && RS.colorSplit && RS.colorSplit() != null); el.querySelectorAll('[data-k="cosplit"]').forEach(function (b) { b.setAttribute('aria-pressed', String(spOn)); }); }
      { var RM = window.ReelMonitor, edr = !!(RM && RM.edr && RM.edr()); if (refs.coedr) refs.coedr.hidden = !(edr && it.color); }
      /* 磨皮 BETA：臉的狀態來自 monitor.js（store.skin.clips；沒分析過＝叫 skin.check，結果有快取） */
      { var SK = store.skin || {}, ci = (SK.clips || {})[it.id], k = it.skin || {}, isImg = m.kind === 'image';
        if (!ci && !isImg && !SK.busy && store.run && fillStory._skAsk !== it.id) { fillStory._skAsk = it.id; store.run('skin.check', it.id); }
        var noFace = !isImg && ci && !ci.faces, can = !isImg && !noFace, on = !!k.on;
        var P0 = { light: [45, 15, 0, 55, 35, 15, 6], medium: [65, 20, 0, 70, 50, 25, 6], strong: [85, 25, 0, 80, 65, 40, 8], blem: [100, 0, 1, 0, 0, 0, 6] }, pre = P0[k.preset] ? k.preset : 'light', P = P0[pre], a = k.adv || {};
        q('skon').checked = on; q('skon').disabled = !can && !on;
        [['skamt', P[0]], ['sksharp', P[1]], ['skfine', P[3]], ['skmed', P[4]], ['sklarge', P[5]], ['skthr', P[6]]].forEach(function (p) { var row = el.querySelector('.prr[data-pr="' + p[0] + '"]'), o = row && PR.def(row); if (o) o.def = p[1]; });   /* ↺＝回到這個預設組的值 */
        [['skamt', num(k.amount, P[0])], ['sksharp', num(k.sharp, P[1])], ['skfine', num(a.fine, P[3])], ['skmed', num(a.med, P[4])], ['sklarge', num(a.large, P[5])], ['skthr', num(a.thr, P[6])], ['sklat', num(a.lat, 0)]].forEach(function (p) { var n = q(p[0]); if (document.activeElement !== n && !(n._skPending && n._skPending())) n.value = p[1]; n.disabled = !on || !can; });
        q('skblem').checked = on && can ? (k.blemish == null ? !!P[2] : !!k.blemish) : false; q('skblem').disabled = !on || !can;
        { var bl = q('skblem').closest('label'); if (bl) bl.title = (!on || !can) ? IN_TX.skBlemOff : IN_TX.skBlemTip; el.querySelectorAll('.skrow .qm').forEach(function (x) { x.classList.toggle('off', !on); }); }
        { var amtN = q('skamt'), lvTx = skLvTx(amtN.value); refs.sklv.textContent = lvTx; var amRow = amtN.closest('.prr'); if (amRow) PR.sync(amRow); }
        refs.skbody.classList.toggle('off', !on || !can);
        tv('skin', on ? skLvTx(num(k.amount, P[0])) : IN_TX.skStOff, on && can);   /* 格子小字：開著＝強度等級文字 */
        refs.skst.textContent = SK.busy && !ci ? IN_TX.skStBusy : noFace ? IN_TX.skStNoFace : on ? skLvTx(num(k.amount, P[0])) : IN_TX.skStOff;
        refs.skhint.textContent = isImg ? IN_TX.skImage : noFace ? (ci.note === 'no_engine' ? IN_TX.skNoEngine : IN_TX.skNoFace) : SK.noFx ? IN_TX.skNoFx : SK.err && on ? IN_TX.skErr.replace('{e}', String(SK.err).slice(0, 60)) : a.pick && on ? IN_TX.skPickOn : ci && ci.moving && on ? IN_TX.skMoving : '';
        refs.skhint.hidden = !refs.skhint.textContent;
        q('skpick').disabled = !on || !can; q('skauto').disabled = !on || !can || !a.pick; q('skauto').setAttribute('aria-pressed', String(!a.pick));
      }
      /* 缺檔 LUT／監視器載不了 LUT 的提示（cohint）＝COPAGE.fill（intcol） */
      /* 轉場 */
      var first = idx === 0, tr = it.trans_in || { type: 'cut' }, trv = first ? 'cut' : tr.type || 'cut'; refs.trtype.querySelectorAll('[data-tr]').forEach(function (bt) { bt.setAttribute('aria-checked', String(bt.getAttribute('data-tr') === trv)); bt.disabled = first; });
      var trd = q('trdur'); trd.disabled = first || !tr.type || tr.type === 'cut'; setVal(trd, num(tr.dur, 0.3));
      var ovs = store.layoutOf ? store.layoutOf(st)[idx] : null;
      refs.trtype.title = first ? LC.t('reel.insp.s.fillStory.15') : '';
      refs.trqm.hidden = !first; refs.trqm.style.display = first ? '' : 'none';   /* .qm 有 display 樣式，hidden 屬性蓋不掉 */
      refs.trhint.textContent = first ? (it.trans_in && it.trans_in.type && it.trans_in.type !== 'cut' ? LC.t('reel.insp.trFirstOld', { name: ((window.REEL_TR || []).find(function (x) { return x[0] === it.trans_in.type; }) || [0, it.trans_in.type])[1] }) : '') : tr.type === 'dissolve' ? (ovs && ovs.ov ? LC.t('reel.insp.c.fillStory.01', { toFixed: ovs.ov.toFixed(2) + '', toFixed2: ovs.ov.toFixed(2) + '' }) : '') : (!tr.type || tr.type === 'cut') ? '' : ((window.REEL_TR || []).filter(function (x) { return x[0] === tr.type; })[0] || [0, 0, ''])[2] + LC.t('reel.x.insp.094');
      var note = it.note || (w && w.note) || '', flags = it.flags || (w && w.flags) || '', score = it.score != null ? it.score : (w && w.score);
      /* 格子下方小字＝目前值；改過的格子右上藍點 */
      var cz = num(c.zoom, 1), cmod = !!it.crop && (Math.abs(cz - 1) > 0.005 || Math.abs(num(c.cx, 0.5) - 0.5) > 0.005 || Math.abs(num(c.cy, 0.5) - 0.5) > 0.005);
      if (cmode !== 'fill') tv('crop', cmode === 'card' ? CMP_TX.tvCard : CMP_TX.tvFull, true, (cmode === 'card' ? CMP_TX.tvCard : CMP_TX.tvFull + ' ' + Math.round(cz * 100) + '%') + (it.rot ? LC.t('reel.insp.c.fillStory.02', { round: Math.round(it.rot) + '' }) : ''));   /* compose：格子小字＝擺法 */
      else tv('crop', cmod ? cz.toFixed(1) + '×' : it.rot ? Math.round(it.rot) + '°' : '', cmod || !!it.rot, (cmod ? LC.t('reel.insp.c.fillStory.03', { toFixed: cz.toFixed(2) + '' }) : LC.t('reel.insp.s.fillStory.16')) + (it.rot ? LC.t('reel.insp.c.fillStory.02', { round: Math.round(it.rot) + '' }) : ''));
      tv('speed', it.curve ? LC.t('reel.insp.s.fillStory.17') : (Math.round(sp * 100) / 100) + '×', sp !== 1 || !!it.curve, it.curve ? LC.t('reel.insp.s.fillStory.18') : (Math.round(sp * 100) / 100) + '×');
      var gdb = num(it.gain_db, 0), gtx = (gdb > 0 ? '+' : '') + gdb + 'dB';
      tv('vol', it.mute ? LC.t('reel.insp.s.allVal.01') : gdb ? gtx : (it.fade_in || it.fade_out) ? LC.t('reel.insp.s.fillStory.19') : it.audio_src ? LC.t('reel.insp.s.fillStory.20') : '', !!(it.mute || it.gain_db || it.fade_in || it.fade_out || it.audio_src), (it.mute ? LC.t('reel.insp.s.allVal.01') : gtx) + (it.fade_in ? LC.t('reel.insp.c.fillStory.04', { num: num(it.fade_in, 0) + '' }) : '') + (it.fade_out ? LC.t('reel.insp.c.fillStory.05', { num: num(it.fade_out, 0) + '' }) : ''));
      var cpl = { none: LC.t('reel.insp.s.top.04'), warm: LC.t('reel.insp.s.buildStory.06'), cool: LC.t('reel.insp.s.buildStory.07'), vivid: LC.t('reel.insp.s.buildStory.08'), bw: LC.t('reel.insp.s.buildStory.09'), film: LC.t('reel.insp.s.buildStory.10') };
      tv('color', it.color ? (it.color.on === false ? CX('tileOff') : cpre !== 'none' ? cpl[cpre] || cpre : LC.t('reel.insp.s.buildStory.03')) : LC.t('reel.insp.s.top.04'), !!it.color);
      var kbl = (KB.find(function (k) { return k[0] === kb.mode; }) || [0, kb.mode])[1]; tv('motion', kbl, !!it.kb && kb.mode !== (m.kind === 'image' ? 'in' : 'none'));
      var trn = first ? LC.t('reel.insp.s.fillStory.21') : !tr.type || tr.type === 'cut' ? LC.t('reel.insp.s.allVal.03') : ((window.REEL_TR || []).find(function (x) { return x[0] === tr.type; }) || [0, tr.type === 'fade' ? LC.t('reel.insp.s.fillStory.22') : tr.type === 'dissolve' ? LC.t('reel.insp.s.fillStory.23') : tr.type])[1];
      tv('trans', trn.length > 4 ? trn.slice(0, 2) : trn, !first && !!it.trans_in && tr.type !== 'cut', trn + (!first && it.trans_in && tr.type !== 'cut' ? ' ' + num(tr.dur, 0.3) + 's' : ''));
      tv('inout', num(it.in_s, 0).toFixed(1) + '–' + num(it.out_s, 0).toFixed(1) + 's', false);
      tv('swap', '', false, (m.windows || []).length ? LC.t('reel.insp.c.fillStory.06', { length: ((m.windows || []).length) + '' }) : LC.t('reel.insp.s.fillStory.24'));
      tv('info', '', false, score != null && score !== '' ? LC.t('reel.insp.c.fillStory.07', { score: score + '' }) : '');
      { var aiB = el.querySelector('[data-tile="info"]'); if (aiB) aiB.hidden = !((score != null && score !== '') || (flags && String(flags).length) || note); }   /* AI 選段理由：只有 AI 自動排片留下分數／標記/說明才顯示 */
      refs.score.innerHTML = scoreHtml(score);
      refs.flags.innerHTML = chips(flags);
      refs.note.textContent = note || LC.t('reel.insp.s.fillStory.25');
      refs.note.style.color = note ? '' : 'var(--ri-mute)';
      /* 窗口列表 */
      var ws = m.windows || [];
      if (!ws.length) { refs.wins.innerHTML = '<li class="hint">' + LC.t('reel.x.insp.045') + '</li>'; return; }
      var used = {}; st.forEach(function (s) { if (s.media === it.media && s !== it) { var ww = winAt(m, s); if (ww) used[ws.indexOf(ww)] = true; } });
      var cur = ws.indexOf(w);
      var focusWi = el.contains(document.activeElement) && document.activeElement.getAttribute('data-wi');
      refs.wins.innerHTML = ws.map(function (x, i) { return [x, i]; }).sort(function (a, b) { return num(a[0].t, 0) - num(b[0].t, 0); }).map(function (p) {
        var x = p[0], i = p[1];
        return '<li class="' + (x.decision === 'exclude' ? 'ex' : x.decision === 'pending' ? 'pd' : '') + '"><button type="button" data-wi="' + i + '"' + (i === cur ? ' aria-current="true"' : '') +
          ' aria-label="' + esc(LC.t('reel.x.insp.046', { t: mmss(x.t) })) + '' + (x.score != null ? LC.t('reel.insp.c.fillStory.08', { score: x.score + '' }) : '') + (i === cur ? LC.t('reel.insp.s.fillStory.26') : '') + (used[i] ? LC.t('reel.insp.s.fillStory.27') : '') + '">' +
          '<span class="tc">' + mmss(x.t) + '–' + mmss(num(x.t, 0) + num(x.dur, 0)) + '</span>' + (scoreHtml(x.score) || '<span></span>') +
          '<span class="tag">' + (i === cur ? LC.t('reel.insp.s.fillStory.28') : used[i] ? LC.t('reel.insp.s.fillStory.29') : x.decision === 'include' ? LC.t('reel.insp.s.fillStory.30') : x.decision === 'exclude' ? LC.t('reel.insp.s.fillStory.31') : x.decision === 'pending' ? PEND_ICON + PEND_TXT : '') + '</span>' +
          (x.note ? '<span class="ds">' + esc(x.note) + '</span>' : '') + '</button></li>';
      }).join('');
      if (focusWi) { var fb = refs.wins.querySelector('[data-wi="' + focusWi + '"]'); if (fb) fb.focus(); }
    }

    function speechFor(m, it) {
      /* 說話文字：優先拿 VLM note 裡「說話：…」，否則整支素材的 speech（短的才用） */
      var w = winAt(m, it), n = (it.note || (w && w.note) || ''), k = n.indexOf('說話：');
      if (k >= 0) return n.slice(k + 3).split(/[；;]/)[0].trim();
      var s = String((m && m.speech) || '').trim();
      return s && s.length <= 60 ? s : '';
    }

    /* ── 素材 ── */
    function buildMedia(mid) {
      var m = media(mid) || {};
      var h = '<div class="hd"><span class="kind">' + (m.kind === 'image' ? LC.t('reel.insp.s.buildStory.01') : LC.t('reel.insp.s.buildMedia.01')) + '</span><span class="nm" title="' + esc(m.rel || '') + '">' + esc(baseName(m.rel) || mid) + '</span><span class="pos" data-r="usedn"></span></div>';
      h += '<section>' + (m.thumb ? '<img class="thumb" alt="" src="' + esc(fileUrl(m.thumb)) + '">' : '') + '<dl data-r="info"></dl></section>';
      h += '<section aria-labelledby="' + id + 'm2"><h3 id="' + id + 'm2">' + LC.t('reel.x.insp.048') + '<span class="sp"></span><span class="lab" style="font-weight:400">' + LC.t('reel.x.insp.049') + '</span></h3><ul class="wins" data-r="mwins"></ul><div class="acts" data-r="madd"></div></section>';
      h += '<section aria-labelledby="' + id + 'm3"><h3 id="' + id + 'm3">' + LC.t('reel.x.insp.050') + '</h3><div data-r="speech"></div></section>';
      el.innerHTML = h;
      el.querySelectorAll('[data-r]').forEach(function (n) { refs[n.getAttribute('data-r')] = n; });
      var img = el.querySelector('.thumb'); if (img) img.addEventListener('error', function () { img.remove(); });
      refs.mwins.addEventListener('click', function (e) { var b = e.target.closest('[data-wi]'); if (b) addWin(mid, Number(b.getAttribute('data-wi'))); });
      refs.madd.addEventListener('click', function (e) { if (e.target.closest('[data-k="addall"]')) addWin(mid, -1); });
    }

    function newId() {
      if (store.newId) return store.newId();
      var ids = {}; story().forEach(function (s) { ids[s.id] = 1; });
      for (var n = story().length + 1; ; n++) if (!ids['s' + n]) return 's' + n;
    }

    function addWin(mid, wi) {
      var m = media(mid); if (!m) return;
      var fps = fpsOf(m), D = durOf(m), w = wi >= 0 ? (m.windows || [])[wi] : null, a, b;
      if (w) { a = snap(clamp(num(w.t, 0), 0, D), fps); b = snap(Math.min(D, num(w.t, 0) + Math.max(num(w.dur, 2), 1 / fps)), fps); }
      else if (m.kind === 'image') { a = 0; b = 3; }
      else { a = 0; b = snap(Math.min(D, 3), fps); }
      if (!(b > a)) return;
      var crop = (w && faceCrop(m, w.bbox, 1)) || { cx: 0.5, cy: 0.5, zoom: 1 };
      var sid = newId();
      var it = { id: sid, media: mid, in_s: r3(a), out_s: r3(b), speed: 1, mute: m.has_audio === false, crop: crop, caption: '', note: (w && w.note) || '', flags: (w && w.flags) || '', score: w && w.score != null ? w.score : null };
      edit(LC.t('reel.insp.s.addWin.01'), function (s) { s.push(it); });
      store.select('story', sid);
    }

    function fillMedia() {
      var m = media(store.sel.id); if (!m) return;
      var rows = [];
      function r(k, v, cls) { if (v !== '' && v != null) rows.push('<dt>' + k + '</dt><dd' + (cls ? ' class="' + cls + '"' : '') + '>' + v + '</dd>'); }
      r(LC.t('reel.insp.s.fillMedia.01'), esc(baseName(m.rel)));
      r(LC.t('reel.insp.s.fillMedia.02'), esc(dirName(m.rel) || LC.t('reel.insp.s.fillMedia.03')));
      if (m.group && m.group !== dirName(m.rel)) r(LC.t('reel.insp.s.fillMedia.04'), esc(m.group));
      if (m.w && m.h) r(LC.t('reel.insp.s.fillMedia.05'), m.w + '×' + m.h + (m.rot ? LC.t('reel.insp.c.fillMedia.01', { v: (m.disp_w || m.h) + '', v2: (m.disp_h || m.w) + '' }) : ''));
      r(LC.t('reel.insp.s.fillMedia.06'), ORIENT[m.orient] || esc(m.orient || ''));
      if (m.kind !== 'image') {
        r(LC.t('reel.insp.s.prStory.08'), (m.rot || 0) + '°' + (m.rot ? LC.t('reel.insp.s.fillMedia.07') : ''));
        if (m.fps) r(LC.t('reel.insp.s.fillMedia.08'), (Math.round(m.fps * 1000) / 1000) + ' fps');
        r('VFR', m.vfr ? LC.t('reel.insp.s.fillMedia.09') : LC.t('reel.insp.s.fillMedia.10'), m.vfr ? 'warn' : '');
        r(LC.t('reel.insp.s.fillMedia.11'), esc(m.codec || ''));
        if (m.dur) r(LC.t('reel.insp.s.fillMedia.12'), mmss(m.dur) + (m.dur >= 60 ? LC.t('reel.insp.c.fillMedia.02', { round: Math.round(m.dur) + '' }) : ''));
        r(LC.t('reel.insp.s.fillMedia.13'), m.has_audio === false ? LC.t('reel.insp.s.fillMedia.14') : m.has_audio ? LC.t('reel.insp.s.fillMedia.15') : '');
      } else r(LC.t('reel.insp.s.fillMedia.16'), esc(m.codec || ''));
      if (m.size_mb != null) r(LC.t('reel.insp.s.fillMedia.17'), (m.size_mb >= 1024 ? (m.size_mb / 1024).toFixed(2) + ' GB' : (Math.round(m.size_mb * 10) / 10) + ' MB'));
      if (m.created) r(LC.t('reel.insp.s.fillMedia.18'), esc(String(m.created).replace('T', ' ').slice(0, 16)));
      refs.info.innerHTML = rows.join('');
      var used = story().filter(function (s) { return s.media === m.id; });
      refs.usedn.textContent = used.length ? LC.t('reel.insp.c.fillMedia.03', { length: used.length + '' }) : '';
      var ws = m.windows || [];
      var usedW = {}; used.forEach(function (s) { var w = winAt(m, s); if (w) usedW[ws.indexOf(w)] = true; });
      var focusWi = el.contains(document.activeElement) && document.activeElement.getAttribute('data-wi');
      refs.mwins.innerHTML = ws.length ? ws.map(function (x, i) { return [x, i]; }).sort(function (a, b) { return num(a[0].t, 0) - num(b[0].t, 0); }).map(function (p) {
        var x = p[0], i = p[1];
        return '<li class="' + (x.decision === 'exclude' ? 'ex' : x.decision === 'pending' ? 'pd' : '') + '"><button type="button" data-wi="' + i + '" aria-label="' + esc(LC.t('reel.x.insp.047', { t: mmss(x.t) })) + '' + (x.score != null ? LC.t('reel.insp.c.fillStory.08', { score: x.score + '' }) : '') + (usedW[i] ? LC.t('reel.insp.s.fillMedia.19') : '') + '">' +
          '<span class="tc">' + mmss(x.t) + '–' + mmss(num(x.t, 0) + num(x.dur, 0)) + '</span>' + (scoreHtml(x.score) || '<span></span>') +
          '<span class="tag">' + (usedW[i] ? LC.t('reel.insp.s.fillStory.29') : x.decision === 'include' ? LC.t('reel.insp.s.fillStory.30') : x.decision === 'exclude' ? LC.t('reel.insp.s.fillStory.31') : x.decision === 'pending' ? PEND_ICON + PEND_TXT : '') + '</span>' +
          (x.note || x.flags ? '<span class="ds">' + (x.flags ? LC.t('reel.x.insp.131', { v: esc(flagList(x.flags).join('・')) }) : '') + esc(x.note || '') + '</span>' : '') + '</button></li>';
      }).join('') : '<li class="hint">' + (m.kind === 'image' ? LC.t('reel.insp.s.fillMedia.20') : LC.t('reel.insp.s.fillMedia.21')) + '</li>';
      if (focusWi) { var fb = refs.mwins.querySelector('[data-wi="' + focusWi + '"]'); if (fb) fb.focus(); }
      refs.madd.innerHTML = m.kind === 'image' ? ib('addall', 'imgplus', 'addall', '', '', IN_TX.addPhotoTip, IN_TX.addPhoto) : !ws.length ? ib('addall0', 'imgplus', 'addall') : '';
      var sp = String(m.speech || '').trim();
      refs.speech.innerHTML = sp ? '<div class="speech" tabindex="0" aria-label="' + LC.t('reel.x.insp.050') + '">' + esc(sp) + '</div>' : '<div class="hint">' + (m.has_audio === false || m.kind === 'image' ? LC.t('reel.insp.s.fillMedia.22') : LC.t('reel.insp.s.fillMedia.23')) + '</div>';
    }

    /* ── 音樂（R5 B-UI）：名稱、長度、起點、從第幾秒、音量、靜音、分析節拍、剪輯格、依節拍重排、移除 ── */
    var EVERY = [1, 2, 4, 8];
    var beatBusy = {};   /* 音樂 id → true：節拍分析中 */
    function mus(aid) { return store.music ? store.music(aid) : ((store.data && store.data.music) || []).find(function (a) { return a.id === aid; }); }
    function grid() { return (store.beatGrid ? store.beatGrid() : store.data && store.data.beat_grid) || { music: null, every: 2, offset: 0 }; }
    function editMus(label, aid, fn, merge) {
      store.editMusic(label, function (list, g) { var a = list.find(function (x) { return x.id === aid; }); if (a) fn(a, g); }, merge ? { merge: merge + ':' + aid } : undefined);
    }
    function totalS() { return store.total ? store.total() : story().reduce(function (s, c) { return s + Math.max(0, (num(c.out_s, 0) - num(c.in_s, 0)) / num(c.speed, 1)); }, 0); }
    function fmtS(v) { v = num(v, 0); return (Math.round(v * 100) / 100).toString(); }

    function buildMusic(aid) {
      var a = mus(aid) || {};
      var h = '<div class="hd"><span class="kind mus">' + (a.kind === 'sfx' ? LC.t('reel.insp.s.buildMusic.01') : LC.t('reel.insp.s.buildMusic.02')) + '</span><span class="nm" title="' + esc(a.file || a.rel || '') + '">' + esc(a.name || baseName(a.rel) || aid) + '</span><span class="pos" data-r="mdur"></span></div>';
      h += '<section aria-labelledby="' + id + 'a1"><h3 id="' + id + 'a1">' + LC.t('reel.x.insp.051') + '</h3>' +
        '<div class="row mrow"><label for="' + id + 'st">' + LC.t('reel.x.insp.052') + '</label><input type="number" id="' + id + 'st" data-k="m-start" step="0.1" min="0" inputmode="decimal" aria-describedby="' + id + 'mh"><span class="unit">' + LC.t('reel.x.insp.027') + '</span></div>' +
        '<div class="row mrow"><label for="' + id + 'in">' + LC.t('reel.x.insp.053') + '</label><input type="number" id="' + id + 'in" data-k="m-in" step="0.1" min="0" inputmode="decimal" aria-describedby="' + id + 'mh"><span class="unit">' + LC.t('reel.x.insp.027') + '</span></div>' +
        '<div class="len" data-r="mlen"></div><div class="hint" id="' + id + 'mh">' + LC.t('reel.x.insp.054') + '</div></section>';
      h += '<section aria-labelledby="' + id + 'a2"><h3 id="' + id + 'a2"><label for="' + id + 'gn">' + LC.t('reel.x.insp.055') + '</label><span class="sp"></span><span class="lab" data-r="gainv" style="font-weight:400;font-family:var(--mono,Menlo,monospace)"></span></h3>' +
        '<div class="mgain"><input type="range" id="' + id + 'gn" data-k="m-gain" min="-30" max="12" step="0.5" aria-describedby="' + id + 'gh"><input type="number" data-k="m-gainn" min="-30" max="12" step="0.5" aria-label="' + LC.t('reel.x.insp.056') + '"><span class="unit">dB</span></div>' +
        '<div class="hint" id="' + id + 'gh">' + LC.t('reel.x.insp.057') + '</div>' +
        '<label class="chk sw"><input type="checkbox" role="switch" data-k="m-mute"><span>' + LC.t('reel.x.insp.058') + '</span></label>' +
        '<button type="button" class="adv-go" data-k="m-duck" title="' + esc(IN_TX.duckTip) + '">' + svgI('duck') + '<span>' + esc(IN_TX.duck) + '</span><span class="sp"></span><small data-r="mduckv"></small><span aria-hidden="true">›</span></button></section>';   /* bridge U13：音樂片段也看得到「人聲閃避」，點了＝整支影片音訊的「整支影片的聲音」那區 */
      h += '<section aria-labelledby="' + id + 'a3"><h3 id="' + id + 'a3">' + LC.t('reel.x.insp.059') + '<span class="sp"></span><span class="lab" data-r="bst" aria-live="polite" style="font-weight:400"></span></h3>' +
        '<div class="mbeat" data-r="binfo"></div>' +
        '<div class="acts">' + ib('mbeat', 'wave', 'm-beat', 'pri', ' data-r="bbtn"') + '</div></section>';
      h += '<section aria-labelledby="' + id + 'a4"><h3 id="' + id + 'a4">' + LC.t('reel.x.insp.060') + '</h3>' +
        '<div class="lab" id="' + id + 'ev" style="margin-bottom:4px">' + LC.t('reel.x.insp.061') + '</div><div class="seg seg4" role="radiogroup" aria-labelledby="' + id + 'ev" data-r="every">' +
        EVERY.map(function (n) { return '<button type="button" role="radio" data-k="ev' + n + '" data-every="' + n + '" aria-checked="false">' + LC.t('reel.x.insp.062', { n: n + '' }) + '</button>'; }).join('') + '</div>' +
        '<div class="len" data-r="glen"></div>' +
        '<div class="acts">' + ib('mgrid', 'beat', 'm-grid', '', ' data-r="gbtn"') + ib('mfit', 'reflow', 'm-fit', '', ' data-r="fbtn"') + '</div>' +
        '<div class="hint" data-r="ghint"></div></section>';
      h += '<section aria-labelledby="' + id + 'a5"><h3 id="' + id + 'a5">' + esc(LC.t('reel.insp.art.tile')) + '</h3>' + [['title', 'artTitle'], ['artist', 'artArtist'], ['code', 'artCode'], ['url', 'artUrl']].map(function (f) {
        return '<div class="row mrow"><label for="' + id + 'l' + f[0] + '">' + esc(LC.t('reel.insp.art.' + f[1])) + '</label><input type="text" id="' + id + 'l' + f[0] + '" data-k="m-lic-' + f[0] + '" maxlength="' + (f[0] === 'url' ? 500 : 200) + '" autocomplete="off" spellcheck="false"></div>'; }).join('') +
        '<div class="hint">' + esc(LC.t('reel.insp.art.hint')) + '</div></section>';
      h += '<section>' + ib('mremove', 'trash', 'm-remove', 'danger') + '<div class="hint">' + esc(LC.t('reel.insp.mus.removeHint', { mod: MOD })) + '</div></section>';   /* 文字包 U9：原本寫死、提到已不存在的「音樂」分頁 */
      el.innerHTML = h;
      el.querySelectorAll('[data-r]').forEach(function (n) { refs[n.getAttribute('data-r')] = n; });
      tileify('music');   /* kacha-49：音量／節拍／剪輯格／位置 四格；移除＝標頭垃圾桶 */
      wireMusic(aid);
    }

    function wireMusic(aid) {
      function q(k) { return el.querySelector('[data-k="' + k + '"]'); }
      /* 起點／從第幾秒 */
      [['m-start', 'start_s', LC.t('reel.insp.s.wireMusic.01')], ['m-in', 'in_s', LC.t('reel.insp.s.wireMusic.02')]].forEach(function (p) {
        var inp = q(p[0]);
        function cur() { var a = mus(aid); return a ? num(a[p[1]], 0) : 0; }
        function lim(v) { var a = mus(aid) || {}; var d = num(a.dur, 0); return p[1] === 'in_s' ? clamp(v, 0, d > 0 ? Math.max(0, d - 0.1) : 1e9) : clamp(v, 0, 3600); }
        function apply(v) {
          if (!isFinite(v)) { inp.classList.add('bad'); return; }
          v = Math.round(lim(v) * 1000) / 1000; inp.classList.remove('bad');
          if (Math.abs(v - cur()) < 1e-6) { inp.value = fmtS(v); return; }
          editMus(p[2], aid, function (a) { a[p[1]] = v; }, p[1]);
          inp.value = fmtS(v);
        }
        inp.addEventListener('keydown', function (e) {
          e.stopPropagation();
          if (e.key === 'Enter') { e.preventDefault(); apply(parseFloat(inp.value)); }
          else if (e.key === 'Escape') { e.preventDefault(); inp.classList.remove('bad'); inp.value = fmtS(cur()); inp.blur(); }
          else if (e.key === 'ArrowUp' || e.key === 'ArrowDown') { e.preventDefault(); apply(cur() + (e.key === 'ArrowUp' ? 1 : -1) * (e.shiftKey ? 1 : 0.1)); }
        });
        inp.addEventListener('change', function () { apply(parseFloat(inp.value)); });
        inp.addEventListener('blur', function () { if (!inp.classList.contains('bad')) inp.value = fmtS(cur()); });
      });
      /* 音量 */
      var rg = q('m-gain'), gn = q('m-gainn');
      function setGain(v, merge) { v = Math.round(clamp(num(v, 0), -30, 12) * 2) / 2; var a = mus(aid); if (!a || num(a.gain_db, 0) === v) { fillMusic(); return; } editMus(LC.t('reel.insp.s.setGain.01'), aid, function (x) { x.gain_db = v; }, merge ? 'gain' : null); }
      rg.addEventListener('input', function () { setGain(rg.value, true); });
      rg.addEventListener('dblclick', function () { setGain(0); });
      rg.addEventListener('keydown', function (e) { if (/^Arrow|^Page|^Home$|^End$/.test(e.key)) e.stopPropagation(); });
      gn.addEventListener('keydown', function (e) { e.stopPropagation(); if (e.key === 'Enter') { e.preventDefault(); setGain(gn.value); } else if (e.key === 'Escape') { e.preventDefault(); fillMusic(true); gn.blur(); } });
      gn.addEventListener('change', function () { setGain(gn.value); });
      q('m-duck').addEventListener('click', function () { if (setAct('aud')) { var n = 0; (function go() { var pa = el.querySelector('[data-r="projaud"]'); if (pa && pa.open && pa.getClientRects().length) { pa.scrollIntoView({ block: 'nearest' }); var dk = pa.querySelector('[data-k="s-duck"]'); if (dk) dk.focus({ preventScroll: true }); return; } if (++n < 60) setTimeout(go, 30); })(); } });
      q('m-mute').addEventListener('change', function (e) { var v = e.target.checked; editMus(v ? LC.t('reel.insp.s.wireMusic.03') : LC.t('reel.insp.s.wireMusic.04'), aid, function (x) { x.mute = v; }); });
      /* 節拍分析 */
      q('m-beat').addEventListener('click', function () { analyze(aid); });
      /* BPM ×2／÷2（切分音、三連音多的歌偵測成一半或兩倍時手動修正；走 editMusic 可復原） */
      refs.binfo.addEventListener('click', function (e) { var b = e.target.closest('[data-k="m-x2"],[data-k="m-d2"]'); if (b) beatMul(aid, b.getAttribute('data-k') === 'm-x2' ? 2 : 0.5); });
      /* 剪輯格 */
      var ev = refs.every;
      function setEvery(n) { var g = grid(); if (num(g.every, 2) === n && g.music) return; store.editMusic(LC.t('reel.insp.c.setEvery.01', { n: n + '' }), function (list, gg) { gg.every = n; if (!gg.music) { var a = list.find(function (x) { return x.id === aid; }); if (a && (a.beats || []).length) gg.music = aid; } }); }
      ev.addEventListener('click', function (e) { var b = e.target.closest('[data-every]'); if (b) setEvery(Number(b.getAttribute('data-every'))); });
      ev.addEventListener('keydown', function (e) {
        var d = e.key === 'ArrowRight' || e.key === 'ArrowDown' ? 1 : e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? -1 : 0; if (!d) return;
        e.preventDefault(); e.stopPropagation();
        var i = EVERY.indexOf(num(grid().every, 2)); var n = EVERY[clamp((i < 0 ? 1 : i) + d, 0, EVERY.length - 1)]; setEvery(n);
        var fb = ev.querySelector('[data-every="' + n + '"]'); if (fb) fb.focus();
      });
      q('m-grid').addEventListener('click', function () {
        var on = grid().music === aid;
        store.editMusic(on ? LC.t('reel.insp.s.wireMusic.05') : LC.t('reel.insp.c.wireMusic.01', { v: ((mus(aid) || {}).name || aid) + '' }), function (list, g) { g.music = on ? null : aid; });
        store.toast(on ? LC.t('reel.insp.s.wireMusic.06') : LC.t('reel.insp.s.wireMusic.07'));
      });
      q('m-fit').addEventListener('click', function () {
        var T = window.ReelTimeline;
        if (!T || typeof T.fitToBeats !== 'function') { store.toast(LC.t('reel.insp.s.wireMusic.08')); return; }
        var r; try { r = T.fitToBeats(); } catch (err) { console.error('[inspector] fitToBeats', err); store.toast(LC.t('reel.insp.c.wireMusic.02', { v: (err && err.message || err) + '' })); return; }
        if (r === false) store.toast(LC.t('reel.insp.s.wireMusic.09'));
      });
      ['title', 'artist', 'code', 'url'].forEach(function (f) {   /* F7 授權資訊：改完離開欄位或按 Enter 存（全空＝刪掉整個 lic）；Esc 還原 */
        var inp = q('m-lic-' + f); if (!inp) return;
        function cur() { var a = mus(aid); return a && a.lic && a.lic[f] ? String(a.lic[f]) : ''; }
        function apply() { var v = inp.value.trim(); if (v === cur()) return;
          editMus(LC.t('reel.insp.art.undo'), aid, function (x) { var L = Object.assign({}, x.lic || {}); L[f] = v; if (!L.src) L.src = 'artlist'; if (!(L.title || L.artist || L.code || L.url)) delete x.lic; else x.lic = L; }); }
        inp.addEventListener('change', apply);
        inp.addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); apply(); inp.blur(); } else if (e.key === 'Escape') { inp.value = cur(); } e.stopPropagation(); });
      });
      q('m-remove').addEventListener('click', function () {
        var b = q('m-remove'); if (b.getAttribute('data-arm') !== '1') { b.setAttribute('data-arm', '1'); b.title = LC.t('reel.insp.s.wireMusic.10'); if (store.toast) store.toast(LC.t('reel.insp.c.wireMusic.03', { MOD: MOD + '' })); setTimeout(function () { if (b.isConnected) { b.removeAttribute('data-arm'); b.title = LC.t('reel.insp.s.wireMusic.11'); } }, 3000); return; }
        b.disabled = true;
        if (store.removeMusic) store.removeMusic(aid).then(function (ok) { if (!ok && b.isConnected) { b.disabled = false; b.removeAttribute('data-arm'); b.title = LC.t('reel.insp.s.wireMusic.11'); } });
      });
    }

    function mulTxt(m) { m = num(m, 1); if (!m || m === 1) return ''; return m > 1 ? '×' + Math.round(m) : '÷' + Math.round(1 / m); }
    function beatMul(aid, k) {
      var a = mus(aid); if (!a || !(a.beats || []).length || !a.bpm) return;
      var B = a.beats.slice().sort(function (x, y) { return x - y; }), D = (a.downbeats || []).slice(), nb;
      if (k === 2) {
        if (B.length < 2) return;
        nb = []; for (var i = 0; i < B.length; i++) { nb.push(B[i]); if (i + 1 < B.length) nb.push(Math.round((B[i] + B[i + 1]) / 2 * 1000) / 1000); }
      } else {
        if (B.length < 4) return;
        /* 取哪一組（偶數拍／奇數拍）：選包含最多小節第一拍的那組 */
        var dset = {}; D.forEach(function (t) { dset[Math.round(t * 1000)] = 1; });
        var hit = [0, 0]; B.forEach(function (t, i) { if (dset[Math.round(t * 1000)]) hit[i % 2]++; });
        var ph = hit[1] > hit[0] ? 1 : 0; nb = B.filter(function (_, i) { return i % 2 === ph; });
      }
      var bpm = Math.round(a.bpm * k * 100) / 100;
      store.editMusic(LC.t('reel.x.insp.132', { m: k === 2 ? '×2' : '÷2', bpm: bpm + '' }), function (list) {
        var x = list.find(function (m) { return m.id === aid; }); if (!x) return;
        x.beats = nb; x.downbeats = D; x.bpm = bpm; x.beat_src = 'user'; x.beats_user = { bpm: bpm, mul: (x.beats_user && x.beats_user.mul || 1) * k };
      });
      store.toast(LC.t('reel.insp.c.beatMul.01', { bpm: bpm + '', length: nb.length + '', MOD: MOD + '' }));
    }

    function analyze(aid) {
      var a = mus(aid); if (!a || beatBusy[aid]) return;
      var force = a.beat_state === 'done' || a.beat_state === 'failed';
      beatBusy[aid] = true; fillMusic();
      var t0 = Date.now();
      Promise.resolve().then(function () { return store.call('reel_beats', { file: a.file, force: force }); }).then(function (j) { return j; }, function (e) { return { ok: false, error: String(e && e.message || e) }; }).then(function (j) {
        beatBusy[aid] = false;
        if (!mus(aid)) return;
        if (!j || !j.ok || !Array.isArray(j.beats)) {
          var err = (j && (j.error || (Array.isArray(j.errors) && j.errors.join(LC.t('reel.x.insp.129'))))) || LC.t('reel.insp.s.analyze.01');
          store.patchMusic ? store.patchMusic(aid, { beat_state: 'failed', beat_error: err }, LC.t('reel.insp.s.analyze.02')) : null;
          store.toast(LC.t('reel.insp.c.analyze.01', { err: err + '' })); fillMusic(); return;
        }
        var patch = { beats: j.beats, downbeats: Array.isArray(j.downbeats) ? j.downbeats : [], bpm: j.bpm != null ? j.bpm : null, beat_state: 'done', beat_error: null, beat_src: 'auto', beats_user: undefined };   /* 重新分析＝回到自動結果：刪掉手動修正（後端 reel_beats force 也會清 music.json 那份） */
        if (j.dur > 0 && !(num(a.dur, 0) > 0)) patch.dur = j.dur;
        if (store.patchMusic) store.patchMusic(aid, patch, LC.t('reel.insp.s.analyze.03'));
        else { Object.assign(a, patch); store.emit('music', { label: LC.t('reel.insp.s.analyze.03'), info: true }); }
        var msg = !j.bpm || !j.beats.length ? LC.t('reel.insp.s.analyze.04') : LC.t('reel.insp.c.analyze.03', { v: (Math.round(j.bpm * 10) / 10) + '', length: j.beats.length + '', v2: (j.cached ? LC.t('reel.insp.s.analyze.05') : LC.t('reel.insp.c.analyze.02', { toFixed: (((Date.now() - t0) / 1000).toFixed(1)) + '' })) + '' });
        if (!grid().music && j.beats.length) { store.editMusic(LC.t('reel.insp.s.analyze.06'), function (list, g) { g.music = aid; }); msg += LC.t('reel.x.insp.063'); }
        store.toast(msg); fillMusic();
      });
    }

    function fillMusic(force) {
      var aid = (store.sel || {}).id, a = mus(aid); if (!a) return;
      function q(k) { return el.querySelector('[data-k="' + k + '"]'); }
      var dur = num(a.dur, 0), st = num(a.start_s, 0), ins = num(a.in_s, 0), tot = totalS();
      refs.mdur.textContent = dur > 0 ? mmss(dur) : '';
      tv('vol', a.mute ? LC.t('reel.insp.s.allVal.01') : (num(a.gain_db, 0) > 0 ? '+' : '') + num(a.gain_db, 0) + 'dB', !!(a.mute || a.gain_db));
      tv('beat', a.bpm ? String(Math.round(a.bpm)) : LC.t('reel.insp.s.fillMusic.01'), !!a.bpm || a.beat_state === 'failed', a.bpm ? Math.round(a.bpm) + ' BPM' : (a.beat_state === 'failed' ? LC.t('reel.insp.s.fillMusic.02') : LC.t('reel.insp.s.fillMusic.03')));
      tv('grid', LC.t('reel.insp.c.fillMusic.01', { num: num(grid().every, 2) + '' }), grid().music === aid, grid().music === aid ? LC.t('reel.insp.c.fillMusic.02', { num: num(grid().every, 2) + '' }) : LC.t('reel.insp.s.fillMusic.04'));
      tv('pos', fmtS(st) + 's', st > 0 || ins > 0, LC.t('reel.insp.c.fillMusic.04', { fmtS: fmtS(st) + '', v: (ins > 0 ? LC.t('reel.insp.c.fillMusic.03', { fmtS: fmtS(ins) + '' }) : '') + '' }));
      [['m-start', st], ['m-in', ins]].forEach(function (p) { var i = q(p[0]); if (force || document.activeElement !== i) { i.classList.remove('bad'); i.value = fmtS(p[1]); } });
      q('m-in').max = dur > 0 ? String(Math.max(0, dur - 0.1)) : '';
      var lc = a.lic || {}; ['title', 'artist', 'code', 'url'].forEach(function (k) { var i = q('m-lic-' + k); if (i && (force || document.activeElement !== i) && i.value !== String(lc[k] || '')) i.value = String(lc[k] || ''); });
      tv('info', lc.code ? String(lc.code).slice(0, 6) : (lc.title || lc.artist ? '✓' : ''), !!(lc.title || lc.artist || lc.code || lc.url), LC.t('reel.insp.art.tileTip'));
      var play = Math.max(0, (dur > 0 ? dur - ins : 1e9)), endAt = st + play, used = tot > 0 ? Math.max(0, Math.min(endAt, tot) - st) : 0;
      refs.mlen.innerHTML = '<span>' + LC.t('reel.x.insp.064') + ' <b>' + (dur > 0 ? fmtS(dur) + ' s' : '—') + '</b></span>' + (dur > 0 ? '<span>' + LC.t('reel.x.insp.065') + ' ' + fmtS(st) + '–' + fmtS(endAt) + ' s</span>' : '') +
        (tot > 0 ? '<span>' + LC.t('reel.x.insp.066') + ' <b>' + fmtS(used) + ' s</b>' + (dur > 0 && endAt < tot - 0.05 ? '<small style="color:var(--ri-warn)">・' + LC.t('reel.x.insp.067', { n: fmtS(tot - endAt) + '' }) + '</small>' : '') + '</span>' : '');
      var g = num(a.gain_db, 0), rg = q('m-gain'), gn = q('m-gainn');
      if (document.activeElement !== rg) rg.value = String(g);
      if (force || document.activeElement !== gn) gn.value = String(g);
      refs.gainv.textContent = (g > 0 ? '+' : '') + g + ' dB';
      q('m-mute').checked = !!a.mute; { var mdv = el.querySelector('[data-r="mduckv"]'); if (mdv) mdv.textContent = IN_TX.duckLv[duckPos(((store.settings ? store.settings() : {}).audio) || {})] || ''; }
      /* 節拍 */
      var busy = !!beatBusy[aid], bs = a.beat_state || 'none', nb = (a.beats || []).length, nd = (a.downbeats || []).length;
      refs.bst.textContent = busy ? LC.t('reel.insp.s.fillMusic.05') : bs === 'done' ? LC.t('reel.insp.s.fillMusic.06') : bs === 'failed' ? LC.t('reel.insp.s.fillMusic.02') : LC.t('reel.insp.s.fillMusic.07');
      refs.bst.style.color = bs === 'failed' && !busy ? 'var(--ri-bad)' : bs === 'done' && !busy ? 'var(--ri-ok)' : '';
      var fk = el.contains(document.activeElement) ? document.activeElement.getAttribute('data-k') : null;
      refs.binfo.innerHTML = bs === 'done' && nb && a.bpm ? '<div class="bpm"><b>' + Math.round(a.bpm * 10) / 10 + '</b><span>BPM</span></div>' +
          '<div class="bx" role="group" aria-label="' + LC.t('reel.x.insp.068') + '"><button type="button" class="btn xs" data-k="m-x2" title="' + LC.t('reel.x.insp.069', { undo: MOD + 'Z' }) + '" aria-label="' + LC.t('reel.x.insp.071') + '">×2</button><button type="button" class="btn xs" data-k="m-d2" title="' + LC.t('reel.x.insp.070', { undo: MOD + 'Z' }) + '" aria-label="' + LC.t('reel.x.insp.072') + '">÷2</button></div>' +
          '<div class="bn"><b>' + nb + '</b> ' + LC.t('reel.x.insp.073') + '・<b>' + nd + '</b> ' + LC.t('reel.x.insp.074') + '<br><small>' + LC.t('reel.x.insp.075', { s: (60 / a.bpm).toFixed(3) }) + '<br>' + LC.t('reel.x.insp.076', { v: (a.beats_user ? LC.t('reel.insp.c.fillMusic.05', { mulTxt: mulTxt(a.beats_user.mul) + '' }) : LC.t('reel.insp.s.fillMusic.08')) }) + '</small></div>'
        : bs === 'done' ? '<div class="hint" style="color:var(--ri-warn)">' + LC.t('reel.x.insp.077') + '</div>'
        : bs === 'failed' ? '<div class="hint" style="color:var(--ri-bad)">' + esc(a.beat_error || LC.t('reel.insp.s.fillMusic.09')) + '</div>'
        : '';
      if (fk === 'm-x2' || fk === 'm-d2') { var fb2 = el.querySelector('[data-k="' + fk + '"]'); if (fb2) fb2.focus(); }
      var bb = refs.bbtn; bb.disabled = busy || !a.file; setLab(bb, busy ? LC.t('reel.insp.s.fillMusic.05') : bs === 'done' ? LC.t('reel.insp.s.fillMusic.10') : bs === 'failed' ? LC.t('reel.insp.s.fillMusic.11') : LC.t('reel.insp.s.fillMusic.12'));
      bb.className = 'btn' + (bs === 'done' ? '' : ' pri'); bb.setAttribute('aria-busy', busy ? 'true' : 'false');
      /* 剪輯格 */
      var G = grid(), every = num(G.every, 2), mine = G.music === aid, other = G.music && !mine ? mus(G.music) : null;
      refs.every.querySelectorAll('[data-every]').forEach(function (b) { var on = Number(b.getAttribute('data-every')) === every; b.setAttribute('aria-checked', on ? 'true' : 'false'); b.tabIndex = on ? 0 : -1; });
      if (EVERY.indexOf(every) < 0) refs.every.querySelector('[data-every="2"]').tabIndex = 0;
      refs.glen.innerHTML = a.bpm ? '<span>' + LC.t('reel.x.insp.078') + ' <b>' + (every * 60 / a.bpm).toFixed(2) + ' s</b></span><span>' + (tot > 0 ? LC.t('reel.insp.c.fillMusic.06', { round: Math.round(tot / (every * 60 / a.bpm)) + '' }) : '') + '</span>' : '';
      setLab(refs.gbtn, mine ? LC.t('reel.insp.s.wireMusic.05') : LC.t('reel.insp.s.analyze.06'));
      refs.gbtn.disabled = !mine && !nb; refs.gbtn.setAttribute('aria-pressed', mine ? 'true' : 'false');
      var canFit = mine && nb > 0 && story().length > 0 && !!(window.ReelTimeline && window.ReelTimeline.fitToBeats);
      refs.fbtn.disabled = !canFit;
      refs.gbtn.className = 'btn' + (bs === 'done' && nb && !mine ? ' pri' : ''); refs.fbtn.className = 'btn' + (canFit ? ' pri' : '');   /* 只高亮下一步該按的 */
      refs.fbtn.title = canFit ? LC.t('reel.insp.c.fillMusic.07', { every: every + '', MOD: MOD + '' }) : '';
      refs.ghint.textContent = !nb ? LC.t('reel.insp.s.fillMusic.13') : mine ? LC.t('reel.insp.c.fillMusic.08', { MOD: MOD + '' }) : other ? LC.t('reel.insp.c.fillMusic.09', { v: (other.name || other.id) + '' }) : LC.t('reel.insp.s.fillMusic.14');
    }


    /* ── 成片設定（沒選取時）：字幕全域樣式、聲音、平台預設、封面 ── */
    var SETD = {
      duck: { k: 's-duck', label: LC.t('reel.insp.in.duckRow'), min: 0, max: 4, step: 1, def: 2, unit: '', dp: 0, dstep: 1, aria: IN_TX.duckAria },
      ln: { k: 's-ln', label: IN_TX.secLn, min: 0, max: 5, step: 1, def: 3, unit: '', dp: 0, dstep: 1, aria: IN_TX.lnAria }
    };
    function lvRow(d, lvKey) { return PR.row(d).replace(/<span class="prr-kf"><\/span>/, '').replace(/<span class="prr-v">[\s\S]*?<span class="prr-u" aria-hidden="true"><\/span><\/span>/, '<span class="prr-v"><span class="prr-lv" data-r="' + lvKey + '" aria-live="polite"></span></span>').replace('class="prr"', 'class="prr nokf"'); }
    function nearIdx(arr, v, late) { var b = 1, bd = 1e9; for (var i = 1; i < arr.length; i++) { var d = Math.abs(arr[i] - v); if (d < bd || (late && d === bd)) { bd = d; b = i; } } return b; }   /* 舊值反查最近一格（同樣近取較輕＝先出現） */
    function duckPos(au) { return au.duck === false ? 0 : nearIdx(IN_TX.duckDb, num(au.duck_db, -10)); }
    function lnPos(au) { return au.loudnorm === false ? 0 : nearIdx(IN_TX.lnLu, num(au.lufs, -14), true); }
    function platTbl() { return (store.data && store.data.platforms) || {}; }   /* exp0：平台名稱與長度提醒只在 core/reel_text.PLATFORMS（reel_data 回 platforms）；還沒載入時回 [鍵, 0] */
    function platOf(k) { var T = platTbl(); return T[k] || T.ig || [k, 0]; }
    function platKeys(ex) { var T = platTbl(), pl = Array.isArray(ex.platforms) ? ex.platforms : [ex.preset || 'ig'], o = Object.keys(T).filter(function (k) { return pl.indexOf(k) >= 0; }); return o.length ? o : [pl[0] || 'ig']; }   /* = reel_text.plat_list */
    /* eqsel B：整支影片層的聲音設定（人聲閃避、音量標準化、音量檢查）＝片段聲音面板最下面的收合列；從整支影片「音訊」格進來＝自動展開 */
    var PROJAUD = { open: false };
    function projAudHtml() {
      return '<details class="adv fxadv" data-r="projaud"' + (PROJAUD.open ? ' open' : '') + '><summary><span>' + esc(LC.t('reel.insp.in.projAudGrp')) + '</span><small data-r="projaudst"></small></summary>' +
        '<h3>' + IN_TX.secDuck + '</h3><div title="' + IN_TX.duckTip + '">' + lvRow(SETD.duck, 'ducklv') + '</div>' +
        '<h3>' + IN_TX.lnName + '</h3><div data-r="lnrow" title="' + IN_TX.lnTip[3] + '">' + lvRow(SETD.ln, 'lnlv') + '</div>' +
        '<h3>' + IN_TX.lnCheck + '</h3><div class="arow">' + ib('ldrun', 'gauge', 'ld-run', '', '', IN_TX.ldTip, IN_TX.ldRun) + '<span class="hint" data-r="ldst" style="margin:0"></span></div>' +
        '<div data-r="ldbody" role="status" aria-live="polite"></div></details>';
    }
    function projAudWire() {
      function q(k) { return el.querySelector('[data-k="' + k + '"]'); }
      var dk = q('s-duck'), ln = q('s-ln'), ad = el.querySelector('[data-r="projaud"]'); if (!dk || !ln) return;
      function set(patch, label) { if (store.editSettings) store.editSettings(label, patch); else store.setSettings(patch, label); }   /* W4（#31）：聲音設定可復原 */
      el.querySelectorAll('.prr[data-pr="s-duck"],.prr[data-pr="s-ln"]').forEach(function (row) { PR.bind(row, SETD[row.getAttribute('data-pr') === 's-duck' ? 'duck' : 'ln']); });
      dk.addEventListener('input', function () { refs.ducklv.textContent = IN_TX.duckLv[Number(dk.value)]; });
      dk.addEventListener('change', function () { var v = clamp(Math.round(Number(dk.value)), 0, 4); set({ audio: v === 0 ? { duck: false } : { duck: true, duck_db: IN_TX.duckDb[v] } }, IN_TX.duckUndo); });
      ln.addEventListener('input', function () { var v = Number(ln.value); refs.lnlv.textContent = IN_TX.lnLv[v]; refs.lnrow.title = IN_TX.lnTip[v]; });
      ln.addEventListener('change', function () { var v = clamp(Math.round(Number(ln.value)), 0, 5); set({ audio: v === 0 ? { loudnorm: false } : { loudnorm: true, lufs: IN_TX.lnLu[v] } }, IN_TX.lnUndo); });
      q('ld-run').addEventListener('click', ldRun);
      if (ad) ad.addEventListener('toggle', function () { PROJAUD.open = ad.open; });
    }
    function projAudFill(force) {
      function q(k) { return el.querySelector('[data-k="' + k + '"]'); }
      if (!q('s-duck')) return;
      var au = (store.settings ? store.settings() : {}).audio || {}, dp = duckPos(au), lp = lnPos(au), fv = function (k, v) { var n = q(k); if (force || !n.matches(':active')) n.value = v; };   /* 拉桿放開後還有焦點，⌘Z／外部改動要能刷新；只有正在拖的時候不動它 */   /* 舊值反查最近一格，只顯示、不寫回 */
      fv('s-duck', dp); fv('s-ln', lp);
      refs.ducklv.textContent = IN_TX.duckLv[Number(q('s-duck').value)]; refs.lnlv.textContent = IN_TX.lnLv[Number(q('s-ln').value)]; refs.lnrow.title = IN_TX.lnTip[Number(q('s-ln').value)];
      if (refs.projaudst) refs.projaudst.textContent = [dp === 2 ? '' : dp === 0 ? IN_TX.stDuckOff : txf('stDb', { lv: IN_TX.duckLv[dp] }), lp === 3 ? '' : lp === 0 ? IN_TX.stLnOff : txf('stLu', { lv: IN_TX.lnLv[lp].slice(0, 4) })].filter(Boolean).join('・');
      ldPaint();
    }
    function buildSettings() {
      var ml = (store.data && store.data.music) || [];
      var h = '<div class="hd"><span class="nm">' + LC.t('reel.x.insp.079') + '</span><span class="pos" data-r="spos">' + LC.t('reel.x.insp.080') + '</span></div>';
      var land = CV().land, off = land ? ' style="display:none"' : '';   /* H1：橫式沒有直式平台與多比例 */
      h += '<section aria-labelledby="' + id + 's3"><h3 id="' + id + 's3">' + LC.t('reel.x.insp.081') + '</h3>' +
        '<div class="r2"><span class="lab">' + LC.t('reel.x.insp.081') + '</span><span data-r="splat" data-k="s-plat" title="' + esc(LC.t('export.pub.roPlat')) + '"></span><span class="sp"></span><button type="button" class="btn link" data-k="go-export" title="' + esc(LC.t('export.pub.roPlat')) + '">' + esc(LC.t('export.pub.goExport')) + '</button></div>' +   /* exp12（決定 3）：平台只在輸出視窗選，這裡唯讀 */
        '<div class="warnbox" data-r="platwarn" role="status"></div></section>' +
        '<section aria-labelledby="' + id + 's3a"><h3 id="' + id + 's3a">' + LC.t('reel.x.insp.082') + '<span class="sp"></span><span class="lab" style="font-weight:400"' + off + '>' + IN_TX.aspMulti + '</span></h3>' +
        '<div class="r2"><span class="lab">' + OR_TX.label + '</span>' + segH('orient', [['v', orIco(false) + '<span>' + OR_TX.v + '</span>'], ['h', orIco(true) + '<span>' + OR_TX.h + '</span>']], OR_TX.label) + '</div><div class="hint">' + OR_TX.tip + '</div>' +
        '<div class="aspects" role="group" aria-label="' + IN_TX.aspAria + '"' + off + '>' +
        [['9:16', '9:16 Reels／Shorts'], ['1:1', LC.t('reel.insp.s.buildSettings.02')], ['4:5', LC.t('reel.insp.s.buildSettings.03')]].map(function (a) { return '<label class="chk sw" style="margin-top:4px"><input type="checkbox" role="switch" data-k="asp-' + a[0] + '"><span>' + a[1] + '</span></label>'; }).join('') +
        '</div><div class="hint"' + off + '>' + LC.t('reel.x.insp.083') + '</div></section>';
      /* eqsel B（作者 2026-11-29）：整支影片的「音訊」格跟「調色」一樣直接繞進第一段的聲音面板（範圍＝全部素材）；原本的人聲閃避／音量標準／音量檢查搬到聲音面板最下面「整支影片」一列（projAudHtml） */
      h += '<section aria-labelledby="' + id + 's4"><h3 id="' + id + 's4">' + LC.t('reel.x.insp.084') + '</h3>' +
        '<div class="row srow"><span class="lab" data-r="covt"></span><span class="acts" style="margin:0">' + ib('covset', 'playhead', 'cov-set') + ib('covclr', 'x', 'cov-clr') + '</span></div>' +
        '<div class="hint">' + TX.coverHint + '</div></section>';
      el.innerHTML = h;
      tileify('set');
      el.querySelectorAll('[data-r]').forEach(function (n) { refs[n.getAttribute('data-r')] = n; });
      if (land) { var pt = el.querySelector('[data-tile="plat"]'); if (pt) pt.hidden = true; }
      wireSettings();
    }
    function wireSettings() {
      function q(k) { return el.querySelector('[data-k="' + k + '"]'); }
      function set(patch, label) { if (patch.audio && store.editSettings) store.editSettings(label, patch); else store.setSettings(patch, label); }   /* W4（#31）：聲音設定可復原 */
      ['9:16', '1:1', '4:5'].forEach(function (a) {
        q('asp-' + a).addEventListener('change', function (e) {
          var cur = ((store.settings().export || {}).aspects || ['9:16']).slice(), i = cur.indexOf(a);
          if (e.target.checked && i < 0) cur.push(a); else if (!e.target.checked && i >= 0) cur.splice(i, 1);
          if (!cur.length) { cur = ['9:16']; if (store.toast) store.toast(LC.t('reel.insp.s.wireSettings.01')); }
          cur = ['9:16', '1:1', '4:5'].filter(function (x) { return cur.indexOf(x) >= 0; }); set({ export: { aspects: cur } }, LC.t('reel.insp.s.mount.40'));
        });
      });
      segWire(el.querySelector('[data-r="orient"]'), function (v) { if (store.setOrient) store.setOrient(v); });
      q('go-export').addEventListener('click', function () { if (window.APP) window.APP.call('open_export'); });   /* exp12：平台改到輸出視窗選 */
      q('cov-set').addEventListener('click', function () { var t = store.view && store.view.t || 0; set({ export: { cover_t: Math.round(t * 100) / 100 } }, LC.t('reel.insp.s.wireSettings.02')); });
      q('cov-clr').addEventListener('click', function () { set({ export: { cover_t: null } }, LC.t('reel.insp.s.wireSettings.03')); });
    }

    /* ── 響度量測：reel_edit op 'loudness'（只跑聲音鏈，不產影像；ebur128＝BS.1770／EBU R128）。結果存 localStorage 'reel.loud.last' 給輸出視窗顯示 ── */
    var LD = { res: null, t: 0, sig: '', busy: false, err: '' };
    function ldSig() {
      var S = store.settings ? store.settings() : {}, au = S.audio || {};
      var m = ((store.data && store.data.music) || []).map(function (a) { return [a.id, a.file || a.rel, a.start_s, a.in_s, a.gain_db, !!a.mute, a.fade_in, a.fade_out]; });
      var st = (store.story || []).map(function (c) { return [c.id, c.media, c.in_s, c.out_s, c.speed, !!c.mute, c.gain_db, c.fade_in, c.fade_out, c.trans_in, c.audio_fx]; });
      var vo_ = ((store.data && store.data.voice) || []).map(function (v) { return [v.id, v.start_s, v.in_s, v.out_s, v.gain_db, !!v.mute, v.audio_fx]; });
      return JSON.stringify([au, m, st, vo_]);
    }
    function ldSave(stale) {
      try { localStorage.setItem('reel.loud.last', JSON.stringify(LD.res ? { proj: String(store.data && store.data.proj || '').replace(/\\/g, '/'), t: LD.t, res: LD.res, stale: !!stale } : null)); } catch (e) {}
    }
    function ldMsg(j) { var e = j && (j.errors && j.errors[0] || j.error); e = String(e || LC.t('reel.insp.s.ldMsg.01')); return /找不到|不存在|ENOENT/.test(e) ? LC.t('reel.insp.c.ldMsg.01', { e: e + '' }) : e; }
    function ldRun() {
      if (LD.busy) return;
      LD.busy = true; LD.err = ''; ldPaint();
      var sg = ldSig();
      Promise.resolve().then(function () { return store.call('reel_edit', { op: 'loudness', story: store.story, music: (store.data && store.data.music) || [], voice: window.TLSHARED.AUDFX.voiceDoc((store.data && store.data.voice) || []) }); }).then(function (j) {
        LD.busy = false;
        if (!j || !j.ok || typeof j.integrated !== 'number') { LD.err = ldMsg(j); } else { LD.res = j; LD.t = Date.now(); LD.sig = sg; LD.err = ''; }
        ldPaint();
      }, function (e) { LD.busy = false; LD.err = ldMsg({ error: e && e.message || e }); ldPaint(); });
    }
    function ldTc(t) { t = Math.max(0, Math.round(num(t, 0))); return Math.floor(t / 60) + ':' + ('0' + (t % 60)).slice(-2); }
    function ldPaint() {
      try { fxMeterPaint(); } catch (e) {}
      if (!refs.ldbody) return;
      var b = el.querySelector('[data-k="ld-run"]'); if (b) { b.disabled = LD.busy; setLab(b, LD.busy ? IN_TX.ldBusy : (LD.res ? IN_TX.ldAgain : IN_TX.ldRun), IN_TX.ldTip); }
      var r = LD.res, stale = !!(r && LD.sig !== ldSig());
      if (LD.res) ldSave(stale);
      if (LD.busy) { refs.ldst.textContent = ''; refs.ldbody.innerHTML = ''; return; }
      if (LD.err) { refs.ldst.textContent = ''; refs.ldbody.innerHTML = '<div class="warnbox">' + esc(LD.err) + '</div>'; return; }
      if (!r) { refs.ldst.textContent = ''; refs.ldbody.innerHTML = '<div class="empty" style="padding:0">' + IN_TX.ldNone + '</div>'; return; }
      var d = new Date(LD.t), hm = ('0' + d.getHours()).slice(-2) + ':' + ('0' + d.getMinutes()).slice(-2), tg = num(r.target, -14);
      refs.ldst.textContent = LC.t('reel.insp.c.ldPaint.01', { hm: hm + '', toFixed: ((num(r.took_ms, 0) / 1000).toFixed(1)) + '' });
      var au = (store.settings ? store.settings() : {}).audio || {}, norm = au.loudnorm !== false;
      var f1 = function (v) { return typeof v === 'number' ? v.toFixed(1) : '—'; };
      var h = '<div class="ld-row" title="' + LC.t('reel.x.insp.085', { tg: tg + '' }) + '"><span>' + LC.t('reel.x.insp.086') + '</span><b>' + f1(r.integrated) + ' LUFS</b></div>' +
        '<div class="ld-row" title="' + LC.t('reel.x.insp.087') + '"><span>' + LC.t('reel.x.insp.088') + '</span><b>' + f1(r.true_peak) + ' dBTP</b></div>' +
        '<div class="ld-row" title="LRA"><span>' + LC.t('reel.x.insp.089') + '</span><b>' + f1(r.lra) + ' LU</b></div>' +
        '<div class="ld-row" title="' + LC.t('reel.x.insp.091') + '"><span>' + LC.t('reel.x.insp.092') + '' + (r.max_short_t != null ? '<small>' + LC.t('reel.x.insp.090', { t: ldTc(r.max_short_t) }) + '</small>' : '') + '</span><b>' + f1(r.max_short) + ' LUFS</b></div>';
      var okI = r.pass_i !== false && Math.abs(num(r.integrated, 0) - tg) <= 1.0, okP = r.pass_tp !== false;
      if (r.mode === 'final') h += '<div class="' + (r.pass ? 'ld-ok' : 'ld-warn') + '">' + (r.pass ? LC.t('reel.insp.s.ldPaint.01') : (okI ? '' : LC.t('reel.insp.c.ldPaint.02', { tg: tg + '' })) + (okP ? '' : LC.t('reel.insp.s.ldPaint.02'))) + '</div>' +
        (typeof r.pre_norm === 'number' ? '<div class="hint">' + LC.t('reel.x.insp.093', { v: f1(r.pre_norm) + '' }) + (Math.abs(r.pre_norm - tg) > 1 ? LC.t('reel.insp.c.ldPaint.03', { tg: tg + '', v: ((tg - r.pre_norm) > 0 ? '+' : '') + '', f1: f1(tg - r.pre_norm) + '' }) : '') + LC.t('reel.x.insp.094') + '</div>' : '');
      else h += '<div class="' + (okI && okP ? 'ld-ok' : 'ld-warn') + '">' + (okI && okP ? LC.t('reel.insp.s.ldPaint.03') : (okI ? '' : LC.t('reel.insp.c.ldPaint.05', { tg: tg + '', v: (norm ? LC.t('reel.insp.c.ldPaint.04', { tg: tg + '' }) : IN_TX.ldNoNorm) + '' })) + (okP ? '' : LC.t('reel.insp.s.ldPaint.04'))) + '</div>';
      if (stale) h += '<div class="ld-stale">' + LC.t('reel.x.insp.095') + '</div>';
      refs.ldbody.innerHTML = h;
    }
    function fillSettings(force) {
      if (!refs.splat) return;
      function q(k) { return el.querySelector('[data-k="' + k + '"]'); }
      var S = store.settings ? store.settings() : { captions: { style: {} }, audio: {}, export: {} }, c = S.captions || {}, cs = c.style || {}, au = S.audio || {}, ex = S.export || {};
      var dp = duckPos(au), lp = lnPos(au);
      PR.sync(el);
      var asp = ex.aspects && ex.aspects.length ? ex.aspects : ['9:16']; ['9:16', '1:1', '4:5'].forEach(function (a) { q('asp-' + a).checked = asp.indexOf(a) >= 0; });
      var pls = platKeys(ex), pl = pls[0], P = [pls.map(function (k) { return platOf(k)[0]; }).join(LC.t('reel.x.insp.127')), platOf(pl)[1]], tot = totalS();   /* exp12：複選平台（輸出視窗選）；這裡只顯示 */
      refs.splat.textContent = P[0];
      var over = pls.filter(function (k) { var L = platOf(k)[1]; return L && tot > L; });
      segSet(refs.orient, CV().land ? 'h' : 'v');
      refs.platwarn.textContent = over.length && !CV().land ? LC.t('reel.insp.c.fillSettings.02', { toFixed: tot.toFixed(1) + '', v: platOf(over[0])[0] + '', v2: platOf(over[0])[1] + '' }) : '';
      var ct = ex.cover_t; refs.covt.textContent = ct == null ? LC.t('reel.insp.s.fillSettings.02') : LC.t('reel.insp.c.fillSettings.03', { v: (Math.round(ct * 100) / 100) + '', v2: (store.fmtTC ? store.fmtTC(ct) : '') + '' }); q('cov-clr').disabled = ct == null;
      var D = store.data && store.data.target, tg = D && D.seconds;
      if (refs.spos) refs.spos.textContent = LC.t('reel.insp.c.fillSettings.05', { toFixed: tot.toFixed(1) + '', v: (tg ? LC.t('reel.insp.c.fillSettings.04', { tg: tg + '' }) : '') + '', v2: (CV().land ? OR_TX.h : P[0]) + '' });
      tv('plat', P[0], pls.join('+') !== 'ig');
      if (CV().land) tv('asp', OR_TX.h, true); else tv('asp', asp.length > 1 ? LC.t('reel.insp.c.fillSettings.06', { length: asp.length + '' }) : asp.join(''), asp.length !== 1 || asp[0] !== '9:16', asp.join(LC.t('reel.x.insp.127')));
      ['color', 'motion', 'speed', 'trans', 'frame'].forEach(function (n) { var r = allVal(n); tv(n, r[0], r[1], r[2]); });
      /* W10「音訊」格：分區有改過的才列；格下只放第一項最精簡的值，完整放 tooltip */
      var ov = allVal('vol'), A = [[IN_TX.secOrig, ov[0], ov[1], ov[2]], [IN_TX.secDuck, dp === 0 ? IN_TX.stDuckOff : txf('stDb', { lv: IN_TX.duckLv[dp] }), dp !== 2, dp === 0 ? IN_TX.stOff : txf('tipDb', { lv: IN_TX.duckLv[dp], n: IN_TX.duckDb[dp] })],
        [IN_TX.secLn, lp === 0 ? IN_TX.stLnOff : txf('stLu', { lv: IN_TX.lnLv[lp].slice(0, 4) }), lp !== 3, lp === 0 ? IN_TX.stOff : txf('tipLufs', { lv: IN_TX.lnLv[lp], n: IN_TX.lnLu[lp] })]].filter(function (x) { return x[2]; });
      var nFx = 0, nEq = 0; story().forEach(function (x) { if (AFX.on(x.audio_fx)) nFx++; if (AFX.eqOf(x.audio_fx).some(AFX.eqActive)) nEq++; });   /* eqsel B：格子 tooltip 也列人聲優化／等化幾段 */
      if (nFx) A.push(['', LC.t('reel.insp.in.fxAllSt', { n: nFx }), true, LC.t('reel.insp.in.fxAllSt', { n: nFx })]);
      if (nEq) A.push(['', LC.t('reel.insp.in.eqAllSt', { n: nEq }), true, LC.t('reel.insp.in.eqAllSt', { n: nEq })]);
      tv('aud', A.length ? A[0][1] : '', A.length > 0, A.map(function (x) { return (x[0] ? x[0] + ' ' : '') + x[3]; }).join(LC.t('reel.x.insp.127')));
      var CA = (S.captions || {}), ncd = ((store.data && store.data.cards) || []).length; tv('cap', LC.t('reel.insp.s.fillMusic.04'), CA.enabled === false, CA.enabled === false ? LC.t('reel.insp.s.fillMusic.04') : LC.t('reel.insp.s.allVal.04')); tv('card', String(ncd), ncd > 0, LC.t('reel.insp.c.fillSettings.07', { ncd: ncd + '' })); tv('tgt', tg + 's', !!tg, tg ? tg + ' s' : LC.t('reel.insp.s.fillSettings.03'));
      tv('cov', (Math.round(num(ct, 0) * 10) / 10) + 's', ct != null, ct == null ? LC.t('reel.insp.s.fillSettings.04') : (Math.round(ct * 100) / 100) + ' s');
    }

    function fill(force) { fill0(force); kfFill(); PR.sync(el); }
    function fill0(force) {
      var s = store.sel || {};
      if (!key) return;
      if (key === 'none' || key === 'fmt') { fillSettings(); return; }
      if (key === 'cap' || String(key).indexOf('empty:') === 0) return;
      if (String(key).indexOf('capm:') === 0) { fillCapMulti(); return; }
      if (s.kind === 'story') fillStory(force); else if (s.kind === 'media') fillMedia(); else if (s.kind === 'music') fillMusic(force); else if (s.kind === 'voice') fillVoice(); else if (s.kind === 'card') fillCard(force); else if (s.kind === 'ov') fillOv();
    }

    /* ── 旁白（v0.5.21 多軌）：位置、音量、靜音、移除；拖動／修剪在時間軸旁白軌 ── */
    function vo(vid) { return ((store.data && store.data.voice) || []).find(function (v) { return v.id === vid; }) || null; }
    function editVo(label, vid, fn) { var ids = mIds('voice'), g = ids && ids.indexOf(vid) >= 0 ? ids : [vid]; if (store.editVoice) store.editVoice(g.length > 1 ? MX_TX.many.replace('{label}', label).replace('{n}', g.length) : label, function (list) { list.forEach(function (v) { if (g.indexOf(v.id) >= 0) fn(v, list); }); }); }   /* fix87：多選＝改全部選到的旁白 */
    /* ── fix87 多選第二步：右欄共同屬性（旁白／字卡多選＝store.selX；字幕句多選＝store.capSel，時間軸發 'capsel'） ── */
    var MX_TX = {
      many: LC.t('reel.insp.mx.many'),                     // 復原清單名稱：多選時在原名稱後面加個數
      vo: LC.t('reel.insp.mx.vo'), card: LC.t('reel.insp.mx.card'), cap: LC.t('reel.insp.mx.cap'),   // 多選標頭 ≤10
      diff: LC.t('reel.insp.mx.diff'), diffTip: LC.t('reel.insp.mx.diffTip'),   // 值不同時的小字 ≤4／滑過說明（同 IN_TX.stDiff）
      voHint: LC.t('reel.insp.mx.voHint'),
      cardHint: LC.t('reel.insp.mx.cardHint'),
      capHint: LC.t('reel.insp.mx.capHint'),
      delVo: LC.t('reel.insp.mx.delVo'), delCard: LC.t('reel.insp.mx.delCard'), delCap: LC.t('reel.insp.mx.delCap'),   // 按鈕 ≤8
      capKind: LC.t('reel.insp.mx.capKind'), undoHint: LC.t('reel.insp.mx.undoHint')   // 字幕多選標頭類別 ≤2／刪除鈕下的說明
    };
    function buildCapMulti() {   /* fix87：字幕逐句多選＝右欄標頭「已選 N 句字幕」＋字幕樣式（借左欄「字幕」面板，跟整支影片的字幕子頁同一份）＋刪除 */
      var n = (store.capSel || []).length;
      el.innerHTML = '<div class="hd"><span class="kind">' + MX_TX.capKind + '</span><span class="nm">' + esc(MX_TX.cap.replace('{n}', n)) + '</span><span class="pos"></span></div>' +
        '<section><div class="hint">' + esc(MX_TX.capHint.replace('{mod}', MOD)) + '</div><div data-r="capmeye"></div></section><section><div data-r="capmhost"></div></section>' +
        '<section>' + ib('capmdel', 'trash', 'capm-del', 'danger', '', '', MX_TX.delCap.replace('{n}', n)) + '<div class="hint">' + esc(MX_TX.undoHint.replace('{mod}', MOD)) + '</div></section>';
      el.querySelectorAll('[data-r]').forEach(function (x) { refs[x.getAttribute('data-r')] = x; });
      if (store.paneLend) store.paneLend('cap', refs.capmhost);
      el.querySelector('[data-k="capm-del"]').addEventListener('click', function () { if (store.run) store.run('story.delete'); });
    }
    function capSelRaw() { return (store.capSel || []).map(function (z) { var it = item(z.id); return it && it.captions_auto && it.captions_auto[z.k]; }).filter(Boolean); }
    function capEyeFill(host, k) {   /* 右欄的隱藏鈕＋（reelcard）轉成字卡／轉回字幕鈕：狀態變了才重畫 */
      var L = capSelRaw(), hidden = L.length > 0 && L.every(function (c) { return c.hide === true; }), nTo = L.filter(function (c) { return !c.card; }).length, nCd = L.length - nTo, sig = hidden + '|' + nTo + '|' + nCd;
      if (!host || host._sig === sig) return; host._sig = sig; host.style.display = 'inline-flex'; host.style.gap = '2px';
      var lt = LC.t(nTo > 1 ? 'reel.capcard.toN' : 'reel.capcard.to', { n: nTo + '' }), lb = LC.t('reel.capcard.backAct');
      host.innerHTML = capEyeBtn(k, hidden, '') + (nTo ? '<button type="button" class="btn ic" data-k="' + k + '-tocard" title="' + esc(lt + LC.t('reel.x.insp.126') + LC.t('reel.capcard.toTip')) + '" aria-label="' + esc(lt) + '">' + window.ReelIcon('capcard') + '</button>' : '') +
        (nCd ? '<button type="button" class="btn ic" data-k="' + k + '-back" title="' + esc(lb + LC.t('reel.x.insp.126') + LC.t('reel.capcard.backTip')) + '" aria-label="' + esc(lb) + '">' + window.ReelIcon('capback') + '</button>' : '');
      host.firstChild.addEventListener('click', function () { if (store.run) store.run('cap.hide'); });
      var bt = host.querySelector('[data-k$="-tocard"]'), bb = host.querySelector('[data-k$="-back"]');
      if (bt) bt.addEventListener('click', function () { if (store.run) store.run('cap.toCard'); });
      if (bb) bb.addEventListener('click', function () { if (store.run) store.run('cap.fromCard'); });
    }
    function fillCapMulti() { capEyeFill(refs.capmeye, 'capm-hide'); }
    function cap1Sync() {   /* 字幕列只選一句時：片段右欄最上面一列＝隱藏鈕＋那句字幕 */
      var old = el.querySelector('[data-r="cap1"]'), L = capSelRaw(), hd = el.querySelector('.hd');
      if (!((store.sel || {}).kind === 'story' && (store.capSel || []).length === 1 && L.length === 1 && hd && String(key).indexOf('story:') === 0)) { if (old) old.remove(); return; }
      if (!old) { old = document.createElement('section'); old.setAttribute('data-r', 'cap1'); old.innerHTML = '<div class="cap1"><span data-r="cap1eye"></span><span class="hint"></span></div>'; hd.after(old); }
      old.querySelector('.hint').textContent = L[0].text; capEyeFill(old.querySelector('[data-r="cap1eye"]'), 'cap1-hide');
    }
    function mIds(kind) { var X = store.selX || {}; return X.kind === kind && X.ids && X.ids.length > 1 ? X.ids.slice() : null; }
    function mDiff(node, on) {   /* 在一列旁邊標「各段不同」 */
      if (!node) return; var m = node.querySelector(':scope > .mdif'); if (!on) { if (m) m.remove(); return; }
      if (!m) { m = document.createElement('em'); m.className = 'mdif'; m.textContent = MX_TX.diff; m.title = MX_TX.diffTip; node.appendChild(m); }
    }
    function mHead(txt) { var h = el.querySelector('.hd'); if (!h) return; var nm = h.querySelector('.nm'); if (nm) { nm.textContent = txt; nm.removeAttribute('data-r'); } var ps = h.querySelector('.pos'); if (ps) ps.textContent = ''; }
    /* A5（N1）疊加片段：精簡版屬性（D4 聲音開關＋音量、D5 位置九宮格＋大小、不透明度、淡入淡出、刪除）。完整版（構圖、旋轉、關鍵影格、子母畫面）是 V6／P1。
       監視器這一版看不到疊加（N2），改值後請用〔輸出〕看。每個拉桿一次拖曳＝一個復原點（editLayers merge）。 */
    var OVM = 40;   /* 九宮格貼邊的邊距（1080 基準 px） */
    var OV_ANC = { tl: LC.t('reel.ov.insp.anc_tl'), t: LC.t('reel.ov.insp.anc_t'), tr: LC.t('reel.ov.insp.anc_tr'), l: LC.t('reel.ov.insp.anc_l'), c: LC.t('reel.ov.insp.anc_c'), r: LC.t('reel.ov.insp.anc_r'), bl: LC.t('reel.ov.insp.anc_bl'), b: LC.t('reel.ov.insp.anc_b'), br: LC.t('reel.ov.insp.anc_br') };
    function ovAr(x) { var m = media(x.media) || {}, sw = num(m.disp_w || m.w, 1920) || 1920, sh = num(m.disp_h || m.h, 1080) || 1080, O = window.ReelOverlay, c = O.srcCrop(x.crop || {}, sw, sh); return c.w / c.h; }
    function editOv(label, oid, fn, merge) { if (!store.editLayers) return; store.editLayers(label, function (d) { var x = d.items.find(function (q) { return q.id === oid; }); if (x) { x.tf = Object.assign({ anchor: 'c', x: 0.5, y: 0.5, w: 1, rot: 0, opacity: 1 }, x.tf || {}); x.fade = Object.assign({ in: 0, out: 0 }, x.fade || {}); fn(x); } }, merge ? { merge: 'ov:' + merge + ':' + oid } : undefined); }
    function ovPlace(x, a, w) { var O = window.ReelOverlay, c = CV(), ar = ovAr(x), bw = w * c.w, bh = bw / ar, px = a.indexOf('l') >= 0 ? OVM : a.indexOf('r') >= 0 ? c.w - OVM - bw : (c.w - bw) / 2, py = a.indexOf('t') >= 0 ? OVM : a.indexOf('b') >= 0 ? c.h - OVM - bh : (c.h - bh) / 2; return Object.assign({}, x.tf, O.tfFromBox(a, px, py, bw, bh, c.w, c.h)); }
    /* alpha2：疊加關鍵影格（位置 X＋Y／大小／旋轉／不透明度；資料＝tlshared KF 'ov'，補間＝overlay_gl tfAt＝輸出 reel_layers.tf_at）。
       播放頭在片段第幾格 ÷ fps＝關鍵影格時間（跟輸出逐格同一格）；有關鍵影格的屬性被拉桿／九宮格／監視器框改＝在播放頭打點，沒有的照舊改整段。 */
    function ovKfSpan(lab) { var P = window.TLSHARED.PROP; return '<span class="prr-kf"><button type="button" class="prr-kb prr-kn" data-kf="prev" aria-label="' + esc(lab + LC.t('reel.x.insp.126') + LC.t('reel.ov.kf.prev')) + '" title="' + esc(LC.t('reel.ov.kf.prev')) + '">' + P.svg(P.ICON.prev) + '</button>' +
      '<button type="button" class="prr-kb kfdi" data-kf="tog" aria-pressed="false" aria-label="' + esc(lab) + '" title="' + esc(LC.t('reel.ov.kf.add')) + '">' + P.svg(P.ICON.kf) + '</button>' +
      '<button type="button" class="prr-kb prr-kn" data-kf="next" aria-label="' + esc(lab + LC.t('reel.x.insp.126') + LC.t('reel.ov.kf.next')) + '" title="' + esc(LC.t('reel.ov.kf.next')) + '">' + P.svg(P.ICON.next) + '</button></span>'; }
    var OV_KP = { xy: ['x', 'y'], w: ['w'], rot: ['rot'], opacity: ['opacity'] };
    function ovFps() { return num(store.data && store.data.target && store.data.target.fps, 30) || 30; }
    function ovK(x) { var O = window.ReelOverlay, f = Math.floor(num(store.view && store.view.t, 0) * ovFps() + 0.01), r = O.ovFrames(x, ovFps(), 1e9); return Math.max(0, Math.min(Math.max(0, r.nf - 1), f - r.f0)); }
    function ovU(x) { return Math.round(ovK(x) / ovFps() * 1000) / 1000; }
    function ovTfNow(x) { var b = Object.assign({ anchor: 'c', x: 0.5, y: 0.5, w: 1, rot: 0, opacity: 1 }, x.tf || {}); return x.kf ? Object.assign(b, window.ReelOverlay.tfAt(x, ovK(x), ovFps())) : b; }
    function ovSetTf(y, nt, u) { var KF = KFN, now = ovTfNow(y), vals = {}; ['x', 'y', 'w', 'rot', 'opacity'].forEach(function (p) { if (nt[p] == null) return; if (KF.has(y, p) ? Math.abs(+nt[p] - now[p]) > 1e-4 : +nt[p] !== +now[p]) vals[p] = +nt[p]; }); y.tf = Object.assign({}, y.tf, { anchor: nt.anchor || y.tf.anchor || 'c' }); KF.setProps('ov', y, vals, u); }
    function ovKfEdit(label, oid, fnTf, merge) { editOv(label, oid, function (y) { var now = ovTfNow(y); ovSetTf(y, fnTf(y, Object.assign({}, now)), ovU(y)); }, merge); }   /* 有關鍵影格的片段：從播放頭那格的值出發改 */
    el.addEventListener('click', function (e) {
      var b = e.target.closest && e.target.closest('.ovrow [data-kf]'); if (!b || !el.contains(b) || b.disabled) return; var sel = store.sel || {}; if (sel.kind !== 'ov') return;
      var row = b.closest('[data-p]'), ps = OV_KP[row && row.getAttribute('data-p')], x = store.ovItem(sel.id), act = b.getAttribute('data-kf'); if (!ps || !x) return; var u = ovU(x);
      if (act === 'prev' || act === 'next') { var best = null; ps.forEach(function (p) { var q = act === 'prev' ? KFN.prev(x, p, u) : KFN.next(x, p, u); if (q && (!best || (act === 'prev' ? q.t > best.t : q.t < best.t))) best = q; }); if (best && store.setTime) store.setTime(Math.round((num(x.start_s, 0) + best.t) * 1000) / 1000 + 0.0005); return; }
      var had = ps.some(function (p) { return KFN.near(x, p, u) >= 0; }), now = ovTfNow(x);
      editOv(had ? LC.t('reel.ov.kf.undoDel') : LC.t('reel.ov.kf.undoAdd'), sel.id, function (y) { ps.forEach(function (p) { var j = KFN.near(y, p, u); if (had) { if (j >= 0) { if (KFN.list(y, p).length === 1) y.tf[p] = KFN.list(y, p)[0].v; KFN.remove(y, p, j); } } else KFN.upsert(y, p, u, now[p]); }); });   /* 刪掉最後一點＝那個值留成整段的值（畫面不跳） */
    });
    function ovKfPaint(x) {
      var u = ovU(x); el.querySelectorAll('.ovrow[data-p]').forEach(function (row) { var ps = OV_KP[row.getAttribute('data-p')]; if (!ps) return;
        var n = 0, on = false, pv = false, nx = false; ps.forEach(function (p) { n += KFN.list(x, p).length; on = on || KFN.near(x, p, u) >= 0; pv = pv || !!KFN.prev(x, p, u); nx = nx || !!KFN.next(x, p, u); });
        window.TLSHARED.PROP.kf(row, { n: n, on: on, prev: pv, next: nx }); var b = row.querySelector('[data-kf="tog"]'); if (b) b.title = on ? LC.t('reel.ov.kf.del') : LC.t('reel.ov.kf.add'); });
    }
    var ovLast = 0; store.on('time', function () { var sel = store.sel || {}; if (sel.kind !== 'ov') return; var x = store.ovItem && store.ovItem(sel.id); if (!x || !x.kf) return; var n = performance.now(); if (n - ovLast < 90) return; ovLast = n; fillOv(); });
    var OVP = null; store.on('time', function () {   /* 預覽入場／出場：播到片段結束後 0.2 秒自己停 */
      if (!OVP || !OVP.go) return; var RM = window.ReelMonitor; if (RM && RM._src && RM._src().paused) { if (performance.now() - (OVP.at || (OVP.at = performance.now())) > 600) OVP = null; return; }
      if (num(store.view && store.view.t, 0) >= OVP.t1) { OVP = null; if (RM && RM._src && !RM._src().paused) RM.togglePlay(); }
    });
    /* pipshape：疊加形狀（資料＝item.shape，公式＝core/reel_shapes.py＝overlay_gl.js shapeSd；沒動過＝沒有 shape 欄位）。
       形狀＝icon 格；圓角／邊框／陰影＝拉桿（尺寸都是占框寬的比例）；自訂＝匯入 PNG（alpha）或 SVG → 專案檔/遮罩/（reel_edit shape_import）。 */
    var SH_K = ['rect', 'round', 'circle', 'pill', 'hex', 'star', 'heart', 'bubble'];
    function shNow(x) { var O = window.ReelOverlay; return (O && O.cleanShape(x && x.shape)) || { k: 'rect' }; }
    function editShape(label, oid, fn, merge) { editOv(label, oid, function (y) { var s0 = Object.assign({ k: 'rect' }, JSON.parse(JSON.stringify(y.shape || {}))); fn(s0); var c = window.ReelOverlay.cleanShape(s0); if (c) y.shape = c; else delete y.shape; }, merge); }
    function shSect(id) {
      var h = '<section aria-labelledby="' + id + 'osh"><h3 id="' + id + 'osh">' + esc(LC.t('reel.shape.insp.title')) + ib('ovShapeQ', 'help', 'o-shq', 'xs2 ovq', '', LC.t('reel.shape.insp.hint'), LC.t('reel.shape.insp.hint')) + '</h3>' +
        '<div class="shgrid" role="radiogroup" aria-label="' + esc(LC.t('reel.shape.insp.title')) + '">' +
        SH_K.concat(['custom']).map(function (k) { var t = LC.t('reel.shape.k.' + k); return '<button type="button" role="radio" data-k="o-shk" data-s="' + k + '" title="' + esc(t) + '" aria-label="' + esc(t) + '" aria-checked="false">' + window.ReelIcon('shp_' + k) + '</button>'; }).join('') + '</div>' +
        '<div class="ovrow" data-r="oshcu"><span class="shname" data-r="oshnm"></span>' + ib('ovShapeImp', 'folder', 'o-shimp', 'sm', '', LC.t('reel.shape.custom.import'), LC.t('reel.shape.custom.import')) + '</div>' +
        '<div class="ovrow" data-r="oshrr"><label for="' + id + 'osr">' + esc(LC.t('reel.shape.radius')) + '</label><input type="range" id="' + id + 'osr" data-k="o-sr" min="0" max="50" step="1"><span class="v" data-r="osrv"></span></div>' +
        '<div class="ovrow"><label for="' + id + 'obw">' + esc(LC.t('reel.shape.border')) + '</label><input type="range" id="' + id + 'obw" data-k="o-bw" min="0" max="15" step="0.5"><span class="v" data-r="obwv"></span><input type="color" data-k="o-bc" title="' + esc(LC.t('reel.shape.borderColor')) + '" aria-label="' + esc(LC.t('reel.shape.borderColor')) + '"></div>' +
        '<div class="ovrow"><label for="' + id + 'oso">' + esc(LC.t('reel.shape.shadow')) + '</label><input type="range" id="' + id + 'oso" data-k="o-so" min="0" max="100" step="1"><span class="v" data-r="osov"></span><input type="color" data-k="o-sc" title="' + esc(LC.t('reel.shape.shadowColor')) + '" aria-label="' + esc(LC.t('reel.shape.shadowColor')) + '"></div>' +
        '<div data-r="oshsh"><div class="ovrow"><label for="' + id + 'osb">' + esc(LC.t('reel.shape.shadowBlur')) + '</label><input type="range" id="' + id + 'osb" data-k="o-sb" min="0" max="30" step="1"><span class="v" data-r="osbv"></span></div>' +
        '<div class="ovrow"><label for="' + id + 'osx">' + esc(LC.t('reel.shape.shadowX')) + '</label><input type="range" id="' + id + 'osx" data-k="o-sx" min="-30" max="30" step="1"><span class="v" data-r="osxv"></span></div>' +
        '<div class="ovrow"><label for="' + id + 'osy">' + esc(LC.t('reel.shape.shadowY')) + '</label><input type="range" id="' + id + 'osy" data-k="o-sy" min="-30" max="30" step="1"><span class="v" data-r="osyv"></span></div></div></section>';
      return h;
    }
    function shWire(oid, q) {
      el.querySelectorAll('[data-k="o-shk"]').forEach(function (b) { b.addEventListener('click', function () { var k = b.getAttribute('data-s'), x0 = store.ovItem(oid) || {};
        if (k === 'custom') { var cur = shNow(x0); if (cur.k === 'custom') return; if (!(x0.shape && x0.shape.mask)) return shImport(oid); }   /* 自訂：已匯入過就切回去，沒有就開匯入 */
        editShape(LC.t('reel.shape.undo'), oid, function (s) { if (k === 'custom') s.k = 'custom'; else { s.k = k; } }); }); });
      q('o-shimp').addEventListener('click', function () { shImport(oid); });
      function sl(key, fn, undo) { var n = q(key); n.addEventListener('input', function () { var v = Number(n.value); editShape(LC.t(undo), oid, function (s) { fn(s, v); }, key); }); }
      sl('o-sr', function (s, v) { s.r = v / 100; }, 'reel.shape.undoRadius');
      sl('o-bw', function (s, v) { s.bd = Object.assign({ c: '#ffffff' }, s.bd, { w: v / 100 }); if (!v) delete s.bd; }, 'reel.shape.undoBorder');
      sl('o-so', function (s, v) { s.sh = Object.assign({ blur: 0.04, dx: 0, dy: 0.03, c: '#000000' }, s.sh, { op: v / 100 }); }, 'reel.shape.undoShadow');
      sl('o-sb', function (s, v) { if (s.sh) s.sh.blur = v / 100; }, 'reel.shape.undoShadow'); sl('o-sx', function (s, v) { if (s.sh) s.sh.dx = v / 100; }, 'reel.shape.undoShadow'); sl('o-sy', function (s, v) { if (s.sh) s.sh.dy = v / 100; }, 'reel.shape.undoShadow');
      q('o-bc').addEventListener('input', function (e) { var v = e.target.value; editShape(LC.t('reel.shape.undoBorder'), oid, function (s) { if (s.bd) s.bd.c = v; }, 'o-bc'); });
      q('o-sc').addEventListener('input', function (e) { var v = e.target.value; editShape(LC.t('reel.shape.undoShadow'), oid, function (s) { if (s.sh) s.sh.c = v; }, 'o-sc'); });
    }
    function shImport(oid) {
      return Promise.resolve(window.APP.call('pick', { kind: 'file', title: LC.t('reel.shape.custom.pick'), start: store.data.proj || undefined, filters: [{ name: LC.t('reel.shape.custom.filter'), extensions: ['png', 'svg'] }] })).then(function (p) {
        var f = p && (p.path || (p.paths && p.paths[0])); if (!f) return null; return window.APP.call('reel_edit', { op: 'shape_import', file: f, project: store.data.proj });
      }).then(function (r) {
        if (r == null) return; if (!r.ok) { if (window.toast) window.toast((r.errors || [])[0] || LC.t('reel.shape.custom.fail')); return; }
        if (r.warn && window.toast) window.toast(r.warn);
        editShape(LC.t('reel.shape.undo'), oid, function (s) { s.k = 'custom'; s.mask = r.mask; });
      });
    }
    function shFill(x) {
      var s = shNow(x), bd = s.bd || {}, sh = s.sh || {}; function set(k, v) { var n = el.querySelector('[data-k="' + k + '"]'); if (n && document.activeElement !== n) n.value = v; }
      el.querySelectorAll('[data-k="o-shk"]').forEach(function (b) { b.setAttribute('aria-checked', String(b.getAttribute('data-s') === s.k)); });
      if (refs.oshrr) refs.oshrr.hidden = s.k !== 'round'; if (refs.oshcu) refs.oshcu.hidden = false; if (refs.oshnm) refs.oshnm.textContent = s.k === 'custom' ? LC.t('reel.shape.custom.name', { name: s.mask }) : '';
      set('o-sr', Math.round(num(s.r, 0.2) * 100)); refs.osrv.textContent = Math.round(num(s.r, 0.2) * 100) + '%';
      set('o-bw', num(bd.w, 0) * 100); refs.obwv.textContent = (num(bd.w, 0) * 100).toFixed(1) + '%'; set('o-bc', bd.c || '#ffffff');
      set('o-so', Math.round(num(sh.op, 0) * 100)); refs.osov.textContent = Math.round(num(sh.op, 0) * 100) + '%'; set('o-sc', sh.c || '#000000');
      set('o-sb', Math.round(num(sh.blur, 0.04) * 100)); refs.osbv.textContent = Math.round(num(sh.blur, 0.04) * 100) + '%'; set('o-sx', Math.round(num(sh.dx, 0) * 100)); refs.osxv.textContent = Math.round(num(sh.dx, 0) * 100) + '%'; set('o-sy', Math.round(num(sh.dy, 0.03) * 100)); refs.osyv.textContent = Math.round(num(sh.dy, 0.03) * 100) + '%';
      if (refs.oshsh) refs.oshsh.hidden = !sh.op;
    }
    function buildOv(oid) {
      var x = store.ovItem(oid) || {}, m = media(x.media) || {}, nm = x.name || baseName(m.rel || x.source || '') || oid, A = window.ReelOverlay.ANCHORS;
      var h = '<div class="hd"><span class="kind ov">' + esc(LC.t('reel.ov.insp.kind')) + '</span><span class="nm" title="' + esc(m.rel || x.source || '') + '">' + esc(nm) + '</span><span class="pos" data-r="odur"></span></div>';
      h += '<div class="hint">' + esc(LC.t('reel.ov.insp.monHint')) + '</div>';
      { var S0 = store.settings ? store.settings() || {} : {}, L0 = S0.media_log && S0.media_log[x.media]; if (L0 && L0.lut && L0.on !== false) h += '<div class="hint" data-r="onolog">' + esc(LC.t('reel.ov.insp.noLog')) + '</div>'; }   /* fabrev B2：Log 還原綁在素材上，但疊加軌（輸出／監視器／交棒）都不套＝提示一行 */
      h += '<section aria-labelledby="' + id + 'o1"><h3 id="' + id + 'o1">' + esc(LC.t('reel.ov.insp.pos')) + '</h3><div class="ovgrid" role="radiogroup" aria-label="' + esc(LC.t('reel.ov.insp.pos')) + '">' +
        A.map(function (a) { var t = OV_ANC[a]; return '<button type="button" role="radio" data-k="o-anc" data-a="' + a + '" title="' + esc(t) + '" aria-label="' + esc(t) + '" aria-checked="false"><i></i></button>'; }).join('') + '</div>' +
        '<div class="ovrow" data-p="xy"><label>' + esc(LC.t('reel.ov.insp.posKf')) + '</label><span class="ovsp"></span><span class="v ovxy" data-r="oxyv"></span>' + ovKfSpan(LC.t('reel.ov.insp.posKf')) + '</div>' +   /* alpha2：位置關鍵影格（X＋Y 一起） */
        '<div class="ovrow" data-p="w"><label for="' + id + 'ow">' + esc(LC.t('reel.ov.insp.size')) + '</label><input type="range" id="' + id + 'ow" data-k="o-w" min="5" max="100" step="1"><span class="v" data-r="owv"></span>' + ovKfSpan(LC.t('reel.ov.insp.size')) + '</div>' +
        '<div class="ovrow" data-p="rot"><label for="' + id + 'or">' + esc(LC.t('reel.ov.insp.rot')) + '</label><input type="range" id="' + id + 'or" data-k="o-rot" min="-180" max="180" step="1"><span class="v" data-r="orv"></span>' + ib('rotReset', 'reset', 'o-rot0', 'xs2', '', LC.t('reel.ov.insp.rotReset'), LC.t('reel.ov.insp.rotReset')) + ovKfSpan(LC.t('reel.ov.insp.rot')) + '</div>' +   /* alpha1：旋轉（監視器變形框也能轉） */
        '<div class="ovrow" data-p="opacity"><label for="' + id + 'oo">' + esc(LC.t('reel.ov.insp.opacity')) + '</label><input type="range" id="' + id + 'oo" data-k="o-op" min="0" max="100" step="1"><span class="v" data-r="oov"></span>' + ovKfSpan(LC.t('reel.ov.insp.opacity')) + '</div></section>';
      /* alpha2 D7：混合模式（4 種）＋邊緣（有透明的素材才出現；預乘偵測結果寫在下面一行） */
      h += '<section aria-labelledby="' + id + 'o4"><h3 id="' + id + 'o4">' + esc(LC.t('reel.ov.insp.blend')) + '</h3>' +
        '<div class="ovrow"><span class="ovseg">' + segH('o-bl', [['', LC.t('reel.ov.blend.normal')], ['screen', LC.t('reel.ov.blend.screen')], ['multiply', LC.t('reel.ov.blend.multiply')], ['lighten', LC.t('reel.ov.blend.lighten')]], LC.t('reel.ov.insp.blend')) + '</span></div>' +
        '<div class="ovnote ovnote0" data-r="oblh" hidden>' + esc(LC.t('reel.ov.blend.monApprox')) + '</div>' +
        (m.alpha ? '<div class="ovrow"><label>' + esc(LC.t('reel.ov.insp.edge')) + '</label><span class="ovseg">' + segH('o-ed', [['auto', LC.t('reel.ov.edge.auto')], ['straight', LC.t('reel.ov.edge.straight')], ['premul', LC.t('reel.ov.edge.premul')]], LC.t('reel.ov.insp.edge')) + '</span>' +
          ib('ovEdgeQ', 'help', 'o-edq', 'xs2 ovq', '', LC.t('reel.ov.edge.hint'), LC.t('reel.ov.edge.hint')) + '</div><div class="ovnote">' + esc(m.premul ? LC.t('reel.ov.edge.detPremul') : LC.t('reel.ov.edge.detStraight')) + '</div>' : '') + '</section>';
      h += shSect(id);   /* pipshape：形狀 */
      h += '<section aria-labelledby="' + id + 'o2"><h3 id="' + id + 'o2">' + esc(LC.t('reel.ov.insp.fade')) + '</h3>' +
        '<div class="ovrow"><label for="' + id + 'ofi">' + esc(LC.t('reel.ov.insp.fadeIn')) + '</label><input type="range" id="' + id + 'ofi" data-k="o-fi" min="0" max="2" step="0.1"><span class="v" data-r="ofiv"></span></div>' +
        '<div class="ovrow"><label for="' + id + 'ofo">' + esc(LC.t('reel.ov.insp.fadeOut')) + '</label><input type="range" id="' + id + 'ofo" data-k="o-fo" min="0" max="2" step="0.1"><span class="v" data-r="ofov"></span></div></section>';
      { var AK = window.ReelOverlay.ANIM_KINDS, aOpt = '<option value="">' + esc(LC.t('reel.ov.anim.none')) + '</option>' + AK.map(function (k) { return '<option value="' + k + '">' + esc(LC.t('reel.ov.anim.' + k)) + '</option>'; }).join('');   /* alphaio：入場／出場預設（寫進 kf 點，同 alpha2 資料） */
        h += '<section aria-labelledby="' + id + 'oa"><h3 id="' + id + 'oa">' + esc(LC.t('reel.ov.insp.anim')) + ib('ovAnimQ', 'help', 'o-anq', 'xs2 ovq', '', LC.t('reel.ov.insp.animHint'), LC.t('reel.ov.insp.animHint')) + '</h3>' +
          ['in', 'out'].map(function (w) { var W2 = w === 'in' ? 'In' : 'Out'; return '<div class="ovrow"><label for="' + id + 'oa' + w + '">' + esc(LC.t('reel.ov.insp.anim' + W2)) + '</label><select class="btn ovseg" id="' + id + 'oa' + w + '" data-k="o-a' + w + '">' + aOpt + '</select></div>' +
            '<div class="ovrow"><label for="' + id + 'oad' + w + '">' + esc(LC.t('reel.ov.insp.animDur')) + '</label><input type="range" id="' + id + 'oad' + w + '" data-k="o-ad' + w + '" min="0.1" max="2" step="0.1"><span class="v" data-r="oad' + w + 'v"></span></div>'; }).join('') +
          '<div class="ovrow">' + ib('ovAnimPrev', 'play', 'o-anp', 'sm', '', LC.t('reel.ov.insp.animPrev'), LC.t('reel.ov.insp.animPrev')) + '</div></section>'; }
      h += '<section aria-labelledby="' + id + 'o3"><h3 id="' + id + 'o3">' + esc(LC.t('reel.ov.insp.sound')) + '</h3>' +
        '<label class="chk sw"><input type="checkbox" role="switch" data-k="o-snd"><span>' + esc(LC.t('reel.ov.insp.soundOn')) + '</span></label>' +
        '<div class="ovrow"><label for="' + id + 'og">' + esc(LC.t('reel.ov.insp.gain')) + '</label><input type="range" id="' + id + 'og" data-k="o-gain" min="-30" max="12" step="0.5"><span class="v" data-r="ogv"></span></div></section>';
      h += '<section>' + ib('vremove', 'trash', 'o-remove', 'danger', '', LC.t('reel.ov.insp.del'), LC.t('reel.ov.insp.del')) + '</section>';
      el.innerHTML = h;
      el.querySelectorAll('[data-r]').forEach(function (n) { refs[n.getAttribute('data-r')] = n; });
      function q(k) { return el.querySelector('[data-k="' + k + '"]'); }
      function hasKf(ps) { var x0 = store.ovItem(oid); return !!(x0 && ps.some(function (p) { return KFN.has(x0, p); })); }
      el.querySelectorAll('[data-k="o-anc"]').forEach(function (b) { b.addEventListener('click', function () { var a = b.getAttribute('data-a');
        if (hasKf(['x', 'y', 'w'])) { ovKfEdit(LC.t('reel.ov.insp.undoPos'), oid, function (y, now) { var t2 = ovPlace(Object.assign({}, y, { tf: now }), a, num(now.w, 1)), O = window.ReelOverlay, c = CV(), ar = ovAr(y), bx = O.box(t2, c.w, c.h, ar); return Object.assign(now, O.tfFromBox(now.anchor || 'c', bx.x, bx.y, bx.w, bx.h, c.w, c.h)); }); return; }   /* alpha2：有位置關鍵影格＝錨點不換，在播放頭把框放到那一格 */
        editOv(LC.t('reel.ov.insp.undoPos'), oid, function (y) { y.tf = ovPlace(y, a, num(y.tf.w, 1)); }); }); });
      segWire(el.querySelector('[data-r="o-bl"]'), function (v) { editOv(LC.t('reel.ov.insp.undoBlend'), oid, function (y) { if (v) y.blend = v; else delete y.blend; }); });
      { var EDn = el.querySelector('[data-r="o-ed"]'); if (EDn) segWire(EDn, function (v) { editOv(LC.t('reel.ov.insp.undoEdge'), oid, function (y) { y.edge = v; }); }); }
      shWire(oid, q);
      var W = q('o-w'), OP = q('o-op'), FI = q('o-fi'), FO = q('o-fo'), G = q('o-gain'), RT = q('o-rot');
      RT.addEventListener('input', function () { var v = Math.round(Number(RT.value)); if (hasKf(['rot'])) return ovKfEdit(LC.t('reel.ov.insp.undoRot'), oid, function (y, now) { now.rot = v; return now; }, 'rot'); editOv(LC.t('reel.ov.insp.undoRot'), oid, function (y) { y.tf.rot = v; }, 'rot'); });
      q('o-rot0').addEventListener('click', function () { if (hasKf(['rot'])) return ovKfEdit(LC.t('reel.ov.insp.undoRot'), oid, function (y, now) { now.rot = 0; return now; }); editOv(LC.t('reel.ov.insp.undoRot'), oid, function (y) { y.tf.rot = 0; }); });
      W.addEventListener('input', function () { var w = Number(W.value) / 100; if (hasKf(['x', 'y', 'w'])) return ovKfEdit(LC.t('reel.ov.insp.undoSize'), oid, function (y, now) { return ovPlace(Object.assign({}, y, { tf: now }), now.anchor || 'c', w); }, 'w'); editOv(LC.t('reel.ov.insp.undoSize'), oid, function (y) { y.tf = ovPlace(y, y.tf.anchor || 'c', w); }, 'w'); });   /* 大小改了，錨點那一邊的邊距不變（D5） */
      OP.addEventListener('input', function () { var v = Number(OP.value) / 100; if (hasKf(['opacity'])) return ovKfEdit(LC.t('reel.ov.insp.undoOpacity'), oid, function (y, now) { now.opacity = v; return now; }, 'op'); editOv(LC.t('reel.ov.insp.undoOpacity'), oid, function (y) { y.tf.opacity = v; }, 'op'); });
      FI.addEventListener('input', function () { var v = Number(FI.value); editOv(LC.t('reel.ov.insp.undoFade'), oid, function (y) { y.fade.in = Math.min(v, y.dur / 2); }, 'fi'); });
      FO.addEventListener('input', function () { var v = Number(FO.value); editOv(LC.t('reel.ov.insp.undoFade'), oid, function (y) { y.fade.out = Math.min(v, y.dur / 2); }, 'fo'); });
      ['in', 'out'].forEach(function (w) {   /* alphaio：預設換掉／時長改＝重烤這一邊的點（animApply），其他點不動 */
        var SE = q('o-a' + w), DU = q('o-ad' + w);
        function bake(kind, d) { editOv(LC.t('reel.ov.insp.undoAnim'), oid, function (y) { var r = window.ReelOverlay.animApply(y, w, kind, d, ovAr(y)); if (r.kf) y.kf = r.kf; else delete y.kf; if (r.anim) y.anim = r.anim; else delete y.anim; }, 'an' + w); }
        SE.addEventListener('change', function () { var x0 = store.ovItem(oid) || {}, e = (x0.anim || {})[w]; bake(SE.value, e && e.d ? e.d : 0.5); });
        DU.addEventListener('input', function () { var k = SE.value; if (k) bake(k, Number(DU.value)); });
      });
      q('o-anp').addEventListener('click', function () { var x0 = store.ovItem(oid), RM = window.ReelMonitor; if (!x0 || !RM || !RM.seek) return; OVP = { t1: num(x0.start_s, 0) + num(x0.dur, 0) + 0.2, go: false };
        Promise.resolve(RM.seek(Math.max(0, num(x0.start_s, 0) - 0.3))).then(function () { if (!OVP) return; OVP.go = true; if (RM._src && RM._src().paused) RM.togglePlay(); }); });
      G.addEventListener('input', function () { var v = Number(G.value); editOv(LC.t('reel.ov.insp.undoGain'), oid, function (y) { y.gain_db = v; }, 'g'); });
      q('o-snd').addEventListener('change', function (e) { var on = e.target.checked; editOv(on ? LC.t('reel.ov.undoUnmute') : LC.t('reel.ov.undoMute'), oid, function (y) { y.mute = !on; }); });
      q('o-remove').addEventListener('click', function () { store.editLayers(LC.t('reel.ov.undoDel'), function (d) { d.items = d.items.filter(function (y) { return y.id !== oid; }); }); store.select(null); });
    }
    function fillOv() {
      var x = store.ovItem && store.ovItem((store.sel || {}).id); if (!x || !refs.owv) return; var tf = ovTfNow(x), fd = x.fade || {}, m = media(x.media) || {};   /* alpha2：有關鍵影格＝顯示播放頭那格的補間值 */
      ovKfPaint(x); if (refs.oxyv) refs.oxyv.textContent = Math.round(num(tf.x, 0.5) * CV().w) + ', ' + Math.round(num(tf.y, 0.5) * CV().h);
      shFill(x);
      segSet(el.querySelector('[data-r="o-bl"]'), x.blend || ''); if (refs.oblh) refs.oblh.hidden = !x.blend; segSet(el.querySelector('[data-r="o-ed"]'), x.edge || 'straight');
      function set(k, v) { var n = el.querySelector('[data-k="' + k + '"]'); if (n && document.activeElement !== n) n.value = v; }
      refs.odur.textContent = num(x.dur, 0).toFixed(1) + 's';
      el.querySelectorAll('[data-k="o-anc"]').forEach(function (b) { b.setAttribute('aria-checked', String(b.getAttribute('data-a') === (tf.anchor || 'c'))); });
      set('o-w', Math.round(num(tf.w, 1) * 100)); refs.owv.textContent = Math.round(num(tf.w, 1) * 100) + '%';
      set('o-rot', Math.round(num(tf.rot, 0))); refs.orv.textContent = Math.round(num(tf.rot, 0)) + '°'; el.querySelector('[data-k="o-rot0"]').disabled = Math.abs(num(tf.rot, 0)) < 0.05;
      set('o-op', Math.round(num(tf.opacity, 1) * 100)); refs.oov.textContent = Math.round(num(tf.opacity, 1) * 100) + '%';
      set('o-fi', num(fd.in, 0)); refs.ofiv.textContent = num(fd.in, 0).toFixed(1) + 's'; set('o-fo', num(fd.out, 0)); refs.ofov.textContent = num(fd.out, 0).toFixed(1) + 's';
      var snd = el.querySelector('[data-k="o-snd"]'), canSnd = m.kind !== 'image'; snd.checked = !x.mute && canSnd; snd.disabled = !canSnd;
      ['in', 'out'].forEach(function (w) { var e = (x.anim || {})[w] || {}, SE = el.querySelector('[data-k="o-a' + w + '"]'), DU = el.querySelector('[data-k="o-ad' + w + '"]'); if (!SE) return;
        if (document.activeElement !== SE) SE.value = e.k || ''; set('o-ad' + w, e.k ? e.d : 0.5); DU.disabled = !e.k; var vn = refs['oad' + w + 'v']; if (vn) vn.textContent = (e.k ? e.d : 0.5).toFixed(1) + 's'; });
      set('o-gain', num(x.gain_db, 0)); refs.ogv.textContent = (num(x.gain_db, 0) > 0 ? '+' : '') + num(x.gain_db, 0) + ' dB'; el.querySelector('[data-k="o-gain"]').disabled = x.mute || !canSnd;
    }
    /* ── aud1 一鍵人聲優化（audio_fx）：片段（聲音格）與旁白共用。核心 core/reel_audio.fx_chain；監視器 monitor.js 用同一張表（TLSHARED.AUDFX）。
       預設只露開關＋四顆 5／3 格旋鈕＋A/B＋一行音量數字；沒動過＝沒有 audio_fx 欄位（舊專案輸出位元組不變）。旋鈕關著時停用（先開再調）。 ── */
    var AFX = window.TLSHARED.AUDFX, FXKS = ['low', 'bright', 'dyn', 'nr'];
    function fxDef(k) { return { k: 'fx-' + k, label: LC.t('reel.fx.' + k), min: 0, max: AFX.MAX[k], step: 1, def: AFX.DEF[k], unit: '', dp: 0, dstep: 1, aria: LC.t('reel.fx.' + k) + LC.t('reel.x.insp.126') + LC.t('reel.fx.' + k + '.tip') }; }
    function fxHtml() {
      return '<div class="fxb" data-r="fxbox"><div class="fxh"><button type="button" class="btn ic fxon" data-k="fx-on" role="switch" aria-checked="false" title="' + esc(LC.t('reel.fx.tip')) + '" aria-label="' + esc(LC.t('reel.fx.on')) + '">' + window.ReelIcon('wand') + '<span>' + LC.t('reel.fx.title') + '</span></button><span class="sp"></span>' +
        '<button type="button" class="btn ic fxab" data-k="fx-ab" aria-pressed="false" title="' + esc(LC.t('reel.fx.ab.tip')) + '" aria-label="' + esc(LC.t('reel.fx.ab')) + '"><span>A/B</span></button>' +
        '<span class="qm" tabindex="0" role="note" aria-label="' + esc(LC.t('reel.fx.title') + LC.t('reel.x.insp.126') + LC.t('reel.fx.tip')) + '">' + PR.svg(PR.ICON.help) + '<span class="qm-t" role="tooltip">' + esc(LC.t('reel.fx.tip')) + '</span></span></div>' +
        '<div class="fxk" data-r="fxk">' + FXKS.map(function (k) { return '<div title="' + esc(LC.t('reel.fx.' + k + '.tip')) + '">' + lvRow(fxDef(k), 'fxlv-' + k) + '</div>'; }).join('') + '</div>' +
        '<div class="fxdet" data-r="fxdet" role="status" aria-live="polite"></div>' +   /* auddet：削波／底噪／嗡聲偵測（只提醒、給建議，不改聲音） */
        '<div class="fxm"><span class="fxmt" data-r="fxmt" role="status" aria-live="polite"></span><button type="button" class="btn ic" data-k="fx-meas" title="' + esc(LC.t('reel.fx.meter.tip')) + '" aria-label="' + esc(LC.t('reel.fx.meter.run')) + '">' + window.ReelIcon('gauge') + '</button></div>' +
        /* aud2：等化（預設收合＝預設畫面不變）＝迷你曲線＋預設清單＋開大圖（時間軸上緣抽屜 reel/eq.js）。eqsel C：收合列跟調色「光線 ›」同一套 details.adv，列上顯示目前預設／段數 */
        '<details class="adv fxadv" data-r="fxadv"' + (FXADV.open ? ' open' : '') + '><summary><span>' + esc(LC.t('reel.eq.title')) + '</span><small data-r="fxeqst"></small><span class="sp"></span><canvas class="fxeqs" data-r="fxeqs" aria-hidden="true"></canvas><button type="button" class="prr-r" data-k="fx-eqopen2" title="' + esc(LC.t('reel.eq.open.tip')) + '" aria-label="' + esc(LC.t('reel.eq.open')) + '">' + window.ReelIcon('curve') + '</button></summary><div class="fxeq">' +   /* bridge U7：收合列右邊直接放曲線鈕（不展開也能開大圖） */
        '<canvas class="fxeqc" data-r="fxeqc" role="button" tabindex="0" title="' + esc(LC.t('reel.eq.open.tip')) + '" aria-label="' + esc(LC.t('reel.eq.open')) + '"></canvas><select class="btn" data-k="fx-eqpre" aria-label="' + esc(LC.t('reel.eq.pre')) + '" title="' + esc(LC.t('reel.eq.pre.tip')) + '"><option value="">' + esc(LC.t('reel.eq.pre.custom')) + '</option>' +
        Object.keys(AFX.EQ_PRESETS).map(function (k) { return '<option value="' + k + '">' + esc(LC.t('reel.eq.pre.' + k)) + '</option>'; }).join('') + '</select>' +
        '<button type="button" class="btn ic" data-k="fx-eqopen" aria-pressed="false" title="' + esc(LC.t('reel.eq.open.tip')) + '" aria-label="' + esc(LC.t('reel.eq.open')) + '">' + window.ReelIcon('curve') + '</button>' +
        '<span class="qm" tabindex="0" role="note" aria-label="' + esc(LC.t('reel.eq.title') + LC.t('reel.x.insp.126') + LC.t('reel.eq.tip')) + '">' + PR.svg(PR.ICON.help) + '<span class="qm-t" role="tooltip">' + esc(LC.t('reel.eq.tip')) + '</span></span></div></details>' +
        /* refui：參考檔匹配＋麥克風修正（預設收合＝預設畫面不變）。畫面本體是 TLSHARED.MTUI（訪談右欄「調整 › 聲音」同一份）；分析走 reel_edit op audio_match */
        '<details class="adv fxadv mtadv" data-r="mtadv"' + (MT.open ? ' open' : '') + '><summary><span>' + esc(LC.t('aud.mt.title')) + '</span><small data-r="mtst"></small><span class="sp"></span>' +
        '<span class="qm" tabindex="0" role="note" aria-label="' + esc(LC.t('aud.mt.title') + LC.t('reel.x.insp.126') + LC.t('aud.mt.tip')) + '">' + PR.svg(PR.ICON.help) + '<span class="qm-t" role="tooltip">' + esc(LC.t('aud.mt.tip')) + '</span></span></summary>' +
        '<div class="mtbox" data-r="mtbox"></div></details></div>';
    }
    var FXADV = { open: false };   /* 「進階」開合跨重建保留（同一個 session） */
    var MT = { open: false, busy: '', rep: {}, lib: null, ctx: null };   /* refui：MT.rep[片段鍵]＝最近一次分析的各頻段差（只在這個 session，不存檔）；MT.ctx＝目前這一段的 read／edit／info */
    var MTU = window.TLSHARED.MTUI, mtBn = function (p) { return String(p || '').split(/[\\/]/).pop(); };
    if (!document.getElementById('mtCss')) document.head.insertAdjacentHTML('beforeend', '<style id="mtCss">' + MTU.css('.ri') + '.ri .mtbox{display:flex;flex-direction:column;gap:6px;padding:6px 0 4px}.ri .mtadv>summary small{max-width:7em}</style>');   /* 共用元件樣式（範圍＝右欄 .ri） */
    function mtPut(label, fn) { var c = MT.ctx; if (!c) return; c.edit(label, function (x) { var f = Object.assign({}, x.audio_fx || {}); fn(f); var st = AFX.store(f); if (st) x.audio_fx = st; else delete x.audio_fx; }); }
    function mtSetMatch(label, mk) { mtPut(label, function (f) { if (mk) f.match = mk; else delete f.match; }); }
    function mtFill(f, dis) {   /* f＝audio_fx；畫整個區塊（內容沒變就不重畫，拖拉桿中不丟焦點） */
      var box = el.querySelector('[data-r="mtbox"]'), c = MT.ctx; if (!box || !c) return;
      var m = AFX.mtClean(f && f.match), isRef = !!m && m.k === 'ref', ref = isRef ? (m.ref || '') : '', key = c.info && c.info.key, rp = MT.rep[key] && MT.rep[key].ref === ref ? MT.rep[key] : null;
      var st = '', warn = false;
      if (dis) { st = LC.t('aud.mt.noaud'); warn = true; }
      else if (isRef) st = rp ? LC.t('aud.mt.ok', { name: mtBn(ref), max: rp.report.max_abs == null ? '–' : rp.report.max_abs, n: rp.n }) : LC.t('aud.mt.okOld', { name: mtBn(ref) });
      else if (m && m.k === 'mic') st = LC.t('aud.mt.mic', { name: LC.t('prev.adj.mic.' + m.mic) });
      if (MT.err) { st = LC.t('aud.mt.fail', { e: MT.err }); warn = true; }
      var o = { t: function (k, v) { return LC.t(k, v); }, ref: ref, lib: MT.lib || [], amt: m ? (m.amt == null ? 100 : m.amt) : 100, active: !!m, dis: !!dis, busy: MT.busy, status: st, warn: warn,
        reps: rp ? [{ report: rp.report }] : [], icon: { folder: window.ReelIcon('folder'), x: window.ReelIcon('x'), gauge: window.ReelIcon('gauge') } };
      var mic = MTU.micHtml({ t: o.t, mics: ['sm58_sm7b'], cur: m && m.k === 'mic' ? m.mic : '', dis: !!dis || !!MT.busy });
      var sig = JSON.stringify([o, mic]); if (box.__sig !== sig) { box.__sig = sig; box.innerHTML = '<div class="mtb"><div class="crow">' + mic + '</div></div>' + MTU.html(o); }
      var sm = el.querySelector('[data-r="mtst"]'); if (sm) sm.textContent = isRef ? mtBn(ref) : m && m.k === 'mic' ? LC.t('prev.adj.mic.' + m.mic) : '';
    }
    function mtLib() { if (MT.lib || !store.call) return; MT.lib = []; Promise.resolve(store.call('media_list')).then(function (r) { MT.lib = ((r && r.items) || []).filter(function (x) { return x.kind === 'audio' && x.path; }).map(function (x) { return { path: x.path, name: x.name }; }); if (MT.ctx) mtFill(MT.ctx.read(), false); }, function () {}); }
    function mtRun(ref) {   /* 分析（壓縮後才比、只比有聲格）→ 曲線放進 audio_fx.match（一個復原點） */
      var c = MT.ctx; if (!c || MT.busy || !ref) return; var fi = c.info && c.info.file && c.info.file(), rg = c.info && c.info.range && c.info.range();
      if (!fi) { MT.err = LC.t('aud.mt.noaud'); mtFill(c.read(), true); return; }
      MT.err = ''; MT.busy = LC.t('aud.mt.busy'); mtFill(c.read(), false); var key = c.info.key, cur = AFX.mtClean((c.read() || {}).match), amt = cur && cur.amt;
      Promise.resolve(store.call('reel_edit', { op: 'audio_match', file: fi.file, ref: ref, in_s: rg ? rg[0] : 0, out_s: rg ? rg[1] : null, shift: fi.shift || 0, fx: c.read() || null })).then(function (r) {
        MT.busy = ''; if (!r || !r.ok || !r.match) { MT.err = ((r && r.errors) || ['?'])[0]; if (MT.ctx === c) mtFill(c.read(), false); return; }
        MT.rep[key] = { ref: ref, report: r.report, n: r.frames }; var mk = Object.assign({}, r.match); if (amt != null) mk.amt = amt;
        MT.ctx = c; mtSetMatch(LC.t('aud.mt.undo'), mk); if (MT.ctx === c) mtFill(c.read(), false);
      }, function (e) { MT.busy = ''; MT.err = String(e && e.message || e).slice(0, 120); if (MT.ctx === c) mtFill(c.read(), false); });
    }
    function mtWire(read, edit, info) {
      MT.ctx = { read: read, edit: edit, info: info || null }; MT.err = ''; var box = el.querySelector('[data-r="mtbox"]'); if (!box) return;
      var ad = el.querySelector('[data-r="mtadv"]'); if (ad) ad.addEventListener('toggle', function () { MT.open = ad.open; if (ad.open) { mtLib(); fxReveal(); } }); if (MT.open) mtLib();
      var curRef = function () { var m = AFX.mtClean((read() || {}).match); return m && m.k === 'ref' ? m.ref || '' : ''; };
      MTU.wire(box, {
        pick: function () { Promise.resolve(store.call('pick_media', {})).then(function (p) { var f = p && p.paths && p.paths[0]; if (f) mtRun(f); }); },
        lib: function (path) { mtRun(path); }, run: function () { mtRun(curRef()); },
        clear: function () { MT.ctx = { read: read, edit: edit, info: info || null }; var m = AFX.mtClean((read() || {}).match); if (m && m.k === 'ref') mtSetMatch(LC.t('aud.mt.undo.clear'), null); },
        amt: function (v) { MT.ctx = { read: read, edit: edit, info: info || null }; var m = AFX.mtClean((read() || {}).match); if (m) mtSetMatch(LC.t('aud.mt.undo.amt'), Object.assign({}, m, { amt: v })); },
        mic: function (v) { MT.ctx = { read: read, edit: edit, info: info || null }; var m = AFX.mtClean((read() || {}).match); if (v) mtSetMatch(LC.t('aud.mt.undo.mic'), { k: 'mic', mic: v, amt: m && m.k === 'mic' && m.amt != null ? m.amt : undefined }); else if (m && m.k === 'mic') mtSetMatch(LC.t('aud.mt.undo.mic'), null); }
      });
    }
    function fxBind() { FXKS.forEach(function (k) { var row = el.querySelector('.prr[data-pr="fx-' + k + '"]'); if (row) PR.bind(row, fxDef(k)); }); }
    function fxWire(read, edit, info) {   /* read()＝這個片段／旁白現在的 audio_fx；edit(label, fn(物件))＝走既有復原點與（全部素材時）一起改；info＝EQ 抽屜要的（aud2：key, name, srcAt, range, file, alive） */
      function q(k) { return el.querySelector('[data-k="' + k + '"]'); }
      function put(x, f) { var st = AFX.store(f); if (st) x.audio_fx = st; else delete x.audio_fx; }
      var eqCtx = info && window.ReelEQ ? Object.assign({ store: store, read: read,
        commit: function (label, eq) { edit(label, function (x) { var f = Object.assign({}, x.audio_fx || {}); if (eq) f.eq = eq; else delete f.eq; put(x, f); }); },
        live: function (eq, solo) { if (store.run) store.run('eq.live', eq ? { id: info.key.split(':')[1], eq: eq, solo: solo || null } : null); } }, info) : null;
      var ad = el.querySelector('[data-r="fxadv"]'); if (ad) ad.addEventListener('toggle', function () { FXADV.open = ad.open; fxThumb(read()); if (ad.open) fxReveal(); });
      var eo = q('fx-eqopen'); if (eo) { if (!eqCtx) eo.disabled = true; eo.addEventListener('click', function () { if (!eqCtx) return; if (window.ReelEQ.isOpen() && window.ReelEQ.ctxKey() === eqCtx.key) window.ReelEQ.close(); else { window.ReelEQ.open(eqCtx); fxReveal(); } fxEqBtn(); }); }
      /* bridge U7：迷你曲線（點／Enter）與收合列的曲線鈕＝同一顆「開大圖」 */
      var eo2 = q('fx-eqopen2'); if (eo2) { if (!eqCtx) eo2.disabled = true; eo2.addEventListener('click', function (e) { e.preventDefault(); e.stopPropagation(); var b = q('fx-eqopen'); if (b && !b.disabled) b.click(); }); }
      var ec = el.querySelector('[data-r="fxeqc"]'); if (ec) { var ecGo = function () { var b = q('fx-eqopen'); if (b && !b.disabled) b.click(); }; ec.addEventListener('click', ecGo); ec.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); ecGo(); } }); }
      var ep = q('fx-eqpre'); if (ep) ep.addEventListener('change', function () { var k = ep.value; if (!k || !eqCtx) return; eqCtx.commit(LC.t('reel.eq.undo.pre', { name: LC.t('reel.eq.pre.' + k) }), AFX.eqClean(JSON.parse(JSON.stringify(AFX.EQ_PRESETS[k])))); });
      if (eqCtx && window.ReelEQ && window.ReelEQ.isOpen() && window.ReelEQ.ctxKey() !== eqCtx.key) window.ReelEQ.open(eqCtx);   /* 抽屜開著＝跟著選取換到這一段 */
      if (!FXADV.evt) { FXADV.evt = true; document.addEventListener('reeleq', function () { fxEqBtn(); }); }
      q('fx-on').addEventListener('click', function () { var on = AFX.on(read()); edit(LC.t(on ? 'reel.fx.undo.off' : 'reel.fx.undo.on'), function (x) { put(x, Object.assign({}, x.audio_fx || AFX.FIRST, { on: !on })); }); });   /* 第一次開＝新每軌預設 ⑥（AFX.FIRST；已有設定的不動） */
      FXKS.forEach(function (k) {
        var inp = q('fx-' + k);
        inp.addEventListener('input', function () { refs['fxlv-' + k].textContent = LC.t('reel.fx.' + k + '.lv.' + Number(inp.value)); });
        inp.addEventListener('change', function () { var v = Number(inp.value), on0 = AFX.on(read()); edit(   /* 多選時開關以主選取為準（read＝主選取）：每條同一動作同一結果 */ LC.t('reel.fx.undo.set'), function (x) { var f = Object.assign({}, x.audio_fx || {}, { on: on0 }); f[k] = v; put(x, f); }); });
      });
      var ab = q('fx-ab'), hold = function (on) { if (ab.getAttribute('aria-pressed') === String(on)) return; ab.setAttribute('aria-pressed', String(on)); if (store.run) store.run('fx.bypass', on); };   /* A/B：按住＝原始聲音（只動監視器，不寫檔、不進復原） */
      if (store.run) store.run('fx.bypass', false);   /* 右欄重建時按鈕節點被換掉、收不到 pointerup／blur → 監視器卡在原音；每次接線先放開（idempotent） */
      ab.addEventListener('pointerdown', function (e) { if (e.button === 0) { try { ab.setPointerCapture(e.pointerId); } catch (x) {} hold(true); } });
      ['pointerup', 'pointercancel', 'blur'].forEach(function (n) { ab.addEventListener(n, function () { hold(false); }); });
      ab.addEventListener('keydown', function (e) { if ((e.key === ' ' || e.key === 'Enter') && !e.repeat) { e.preventDefault(); hold(true); } });
      ab.addEventListener('keyup', function (e) { if (e.key === ' ' || e.key === 'Enter') hold(false); });
      q('fx-meas').addEventListener('click', function () { ldRun(); });
      mtWire(read, edit, info);
      fxMeterPaint();
    }
    function fxFill(f, dis) {   /* f＝audio_fx（或 undefined）；dis＝沒有聲音（照片、靜音、沒音軌） */
      var on = AFX.on(f), k = AFX.knobs(AFX.clean(Object.assign({}, f, { on: true })) || {}), b = el.querySelector('[data-k="fx-on"]'); if (!b) return;
      b.setAttribute('aria-checked', on ? 'true' : 'false'); b.classList.toggle('on', on); b.disabled = !!dis; b.title = dis ? LC.t('reel.fx.noaud') : LC.t('reel.fx.tip'); b.setAttribute('aria-label', LC.t(on ? 'reel.fx.off' : 'reel.fx.on'));
      FXKS.forEach(function (n) { var inp = el.querySelector('[data-k="fx-' + n + '"]'); if (!inp) return; if (document.activeElement !== inp) inp.value = k[n]; inp.disabled = !on || !!dis; if (refs['fxlv-' + n]) refs['fxlv-' + n].textContent = LC.t('reel.fx.' + n + '.lv.' + k[n]); });
      var kb = el.querySelector('[data-r="fxk"]'); if (kb) { PR.sync(kb); kb.classList.toggle('off', !on); }
      var ab = el.querySelector('[data-k="fx-ab"]'); if (ab) { ab.disabled = !on || !!dis; if (!on && ab.getAttribute('aria-pressed') === 'true') { ab.setAttribute('aria-pressed', 'false'); if (store.run) store.run('fx.bypass', false); } }
      var nl = el.querySelector('[data-r="fxbox"]'); if (nl) nl.classList.toggle('warn', on && k.nr === 2);
      var ep = el.querySelector('[data-k="fx-eqpre"]'); if (ep && document.activeElement !== ep) { ep.value = window.ReelEQ ? window.ReelEQ.presetOf(AFX.eqOf(f)) : ''; ep.disabled = !!dis; }
      if (refs.fxeqst) { var pk = window.ReelEQ ? window.ReelEQ.presetOf(AFX.eqOf(f)) : '', na = AFX.eqOf(f).filter(AFX.eqActive).length; refs.fxeqst.textContent = pk && pk !== 'flat' ? LC.t('reel.eq.pre.' + pk) : na ? LC.t('reel.eq.sumN', { n: na }) : ''; }
      var eo = el.querySelector('[data-k="fx-eqopen"]'); if (eo && dis) eo.disabled = true; var eo2 = el.querySelector('[data-k="fx-eqopen2"]'); if (eo2) eo2.disabled = !!(dis || (eo && eo.disabled));
      var ecv = el.querySelector('[data-r="fxeqc"]'); if (ecv) ecv.classList.toggle('dis', !!(dis || (eo && eo.disabled)));
      fxThumb(f); fxEqBtn(); fxMeterPaint(); mtFill(f, !!dis); detPaint(dis);
    }
    function fxReveal() { [60, 350].forEach(function (ms) { setTimeout(function () { var k = el.querySelector('[data-r="fxk"]') || el.querySelector('[data-r="fxbox"]'); if (!k) return; var f = el.querySelector('.rp:not([hidden]) .rpf'), hd = el.querySelector('.rp:not([hidden]) .rph'); k.scrollIntoView({ block: 'nearest' }); if (!f) return; var kr = k.getBoundingClientRect(), fr = f.getBoundingClientRect(), hr = hd ? hd.getBoundingClientRect() : { bottom: el.getBoundingClientRect().top };
          if (kr.bottom > fr.top) el.scrollTop += Math.min(kr.bottom - fr.top, Math.max(0, kr.top - hr.bottom)); }, ms);   /* 固定列蓋到旋鈕就再往下捲（最多捲到旋鈕頂貼著標題列） */ }); }   /* 開抽屜（監視器列變矮）或展開進階時，把聲音框捲進可見範圍（再扣掉固定列壓住的部分） */
    function fxThumb(f) { if (!window.ReelEQ) return; var c = el.querySelector('[data-r="fxeqc"]'); if (c && FXADV.open) window.ReelEQ.thumb(c, f); var c2 = el.querySelector('[data-r="fxeqs"]'); if (c2 && !FXADV.open) window.ReelEQ.thumb(c2, f); }   /* fb1201：收合列也畫迷你曲線（展開時換成下面那張大一點的） */
    function fxEqBtn() { var on = String(!!(window.ReelEQ && window.ReelEQ.isOpen())); ['fx-eqopen', 'fx-eqopen2'].forEach(function (k) { var eo = el.querySelector('[data-k="' + k + '"]'); if (eo) eo.setAttribute('aria-pressed', on); }); }
    function eqInfoClip(sid) {   /* aud2 EQ 抽屜：片段的聲音來源（主混音＝錄音機檔，素材秒 − cam_offset；原音＝素材檔）與時間對應 */
      var lay = function () { return (store.layoutOf ? store.layoutOf(store.story) : []).find(function (o) { return o.c.id === sid; }); };
      return { key: 'story:' + sid, name: function () { var it = item(sid), m = it && media(it.media), nm = m ? (m.name || m.rel || it.media) : sid; return T.all && T.open === 'vol' ? LC.t('reel.eq.headAll', { name: nm, n: story().length }) : nm; },   /* 文字包 U10：全部素材＝標題寫全部 N 段 */ alive: function () { return !!item(sid) && (store.sel || {}).kind === 'story'; },
        srcAt: function (t) { var it = item(sid), o = lay(); if (!it || !o || t < o.t || t >= o.t + o.d) return null; return num(it.in_s, 0) + (t - o.t) * num(it.speed, 1); },
        range: function () { var it = item(sid); return it ? [num(it.in_s, 0), num(it.out_s, 0)] : null; },
        tlAt: function (mat) { var it = item(sid), o = lay(); if (!it || !o) return null; return Math.min(o.t + Math.max(0, o.d - 0.001), Math.max(o.t, o.t + (mat - num(it.in_s, 0)) / (num(it.speed, 1) || 1))); },   /* auddet：素材秒 → 時間軸秒（偵測結果「跳到」用） */
        file: function () { var it = item(sid), m = it && media(it.media); if (!m) return null; var src = store.audioSrc ? store.audioSrc(it) : 'clip', ma = store.data && store.data.main_audio;
          if (src === 'main' && ma && ma.file) return { file: ma.file, shift: num(m.cam_offset, 0) }; if (src === 'none' || m.kind === 'image') return null; return { file: m.abs, shift: 0 }; } };
    }
    function eqInfoVoice(vid) {
      return { key: 'voice:' + vid, name: (vo(vid) || {}).name || vid, alive: function () { return !!vo(vid) && (store.sel || {}).kind === 'voice'; },
        srcAt: function (t) { var v = vo(vid); if (!v) return null; var a = num(v.in_s, 0), L = Math.max(0, num(v.out_s, v.dur) - a), t0 = num(v.start_s, 0); return t >= t0 && t < t0 + L ? a + t - t0 : null; },
        range: function () { var v = vo(vid); return v ? [num(v.in_s, 0), num(v.out_s, v.dur)] : null; },
        tlAt: function (mat) { var v = vo(vid); return v ? num(v.start_s, 0) + Math.max(0, mat - num(v.in_s, 0)) : null; }, file: function () { var v = vo(vid); return v && v.file ? { file: v.file, shift: 0 } : null; } };
    }
    /* ── auddet 偵測：reel_edit op 'detect'（core/reel_audio.det_analyze；快取在 暫存/aud_det，同一段第二次幾乎即時）。選到片段／旁白就背景跑；結果＝警示小標籤（點一下跳到時間點，再點跳下一處）＋建議一行 ── */
    var DET = { key: '', res: null, busy: false, err: '', cyc: {}, dis: false };
    var DET_WARN = '<svg class="ico" viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M8 2.5 14 13H2z"/><path d="M8 6.5v3M8 11.2v.1"/></svg>';
    function detInfo() { var s = store.sel || {}; return s.kind === 'story' ? eqInfoClip(s.id) : s.kind === 'voice' ? eqInfoVoice(s.id) : null; }
    function detItems(r) {   /* → [{k, text, ts:[檔案秒…], adv}]（只列有問題的） */
      var o = [], ev = (r.clip && r.clip.events) || [], c = ev.filter(function (e) { return e.k === 'clip'; }), v = ev.filter(function (e) { return e.k === 'over'; }), nz = r.noise || {}, h = r.hum || {};
      if (c.length) o.push({ k: 'clip', text: LC.t('det.clip', { n: String(c.length) }), ts: c.map(function (e) { return e.t; }), adv: 'clip' });
      if (v.length) o.push({ k: 'over', text: LC.t('det.over', { n: String(v.length) }), ts: v.map(function (e) { return e.t; }), adv: 'clip' });
      if (nz.level === 'warn' || nz.level === 'bad') o.push({ k: 'noise', text: LC.t('det.noise.' + nz.level, { db: String(nz.floor_db) }), ts: nz.t != null ? [nz.t] : [], adv: 'noise', bad: nz.level === 'bad' });
      if (h.hz) o.push({ k: 'hum', text: LC.t('det.hum', { hz: String(h.hz), db: String(Math.round(h.db)) }), ts: [], adv: 'hum', bad: h.level === 'bad' });
      return o;
    }
    function detPaint(dis) {
      var box = el.querySelector('[data-r="fxdet"]'); if (!box) return; DET.dis = !!dis;
      var info = dis ? null : detInfo(), fi = info && info.file(), rg = info && info.range();
      if (!fi || !fi.file || !rg) { box.innerHTML = ''; DET.key = ''; return; }
      var sh = fi.shift || 0, ss = Math.max(0, rg[0] - sh), len = Math.max(0.1, rg[1] - rg[0]), key = [fi.file, ss.toFixed(2), len.toFixed(2)].join('|');
      if (DET.key !== key) {
        DET.key = key; DET.res = null; DET.err = ''; DET.cyc = {}; DET.busy = true;
        Promise.resolve(store.call('reel_edit', { op: 'detect', file: fi.file, in_s: ss, out_s: ss + len })).then(function (j) {
          if (DET.key !== key) return; DET.busy = false; if (j && j.ok) DET.res = j; else DET.err = (j && j.errors && j.errors[0]) || '?'; detPaint(DET.dis);
        }, function (e) { if (DET.key !== key) return; DET.busy = false; DET.err = String(e); detPaint(DET.dis); });
      }
      if (DET.busy) { box.innerHTML = '<span class="fxdet-n">' + esc(LC.t('det.busy')) + '</span>'; return; }
      if (DET.err) { box.innerHTML = '<span class="fxdet-n">' + esc(LC.t('det.err', { e: DET.err })) + '</span>'; return; }
      if (!DET.res) { box.innerHTML = ''; return; }
      var its = detItems(DET.res);
      if (!its.length) { box.innerHTML = '<span class="fxdet-n">' + esc(LC.t('det.ok')) + '</span>'; return; }
      var adv = []; its.forEach(function (x) { if (adv.indexOf(x.adv) < 0) adv.push(x.adv); });
      box.innerHTML = '<div class="fxdet-c">' + its.map(function (x) { var can = x.ts.length > 0;
        return '<button type="button" class="fxchip' + (x.bad ? ' bad' : '') + '" data-k="fx-det" data-d="' + x.k + '"' + (can ? '' : ' disabled') + ' title="' + esc(LC.t('det.adv.' + x.adv) + (can ? LC.t('reel.x.insp.128') + LC.t('det.jump') : '')) + '">' + DET_WARN + '<span>' + esc(x.text) + '</span></button>'; }).join('') +
        '<span class="qm" tabindex="0" role="note" aria-label="' + esc(LC.t('det.title') + LC.t('reel.x.insp.126') + LC.t('det.tip')) + '">' + PR.svg(PR.ICON.help) + '<span class="qm-t" role="tooltip">' + esc(LC.t('det.tip')) + '</span></span></div>' +
        '<div class="fxdet-a">' + adv.map(function (a) { return esc(LC.t('det.adv.' + a)); }).join(' ') + '</div>';
      box.querySelectorAll('[data-k="fx-det"]').forEach(function (b) { b.addEventListener('click', function () {
        var x = its.filter(function (y) { return y.k === b.getAttribute('data-d'); })[0], inf = detInfo(); if (!x || !x.ts.length || !inf || !inf.tlAt || !store.setTime) return;
        var i = DET.cyc[x.k] || 0; DET.cyc[x.k] = (i + 1) % x.ts.length;
        var fi2 = inf.file(), t = inf.tlAt(x.ts[i] + ((fi2 && fi2.shift) || 0)); if (t != null) store.setTime(Math.round(t * 1000) / 1000); }); });
    }
    function fxMeterPaint() {   /* 一行音量數字：照整支影片的量測結果（響度量測同一份 LD；改動後標過期） */
      var t = el.querySelector('[data-r="fxmt"]'); if (!t) return;
      var r = LD.res, f1 = function (v) { return typeof v === 'number' ? v.toFixed(1) : '—'; };
      if (LD.busy) { t.textContent = LC.t('reel.fx.meter.busy'); t.classList.remove('stale'); return; }
      if (!r) { t.textContent = LC.t('reel.fx.meter.none'); t.classList.remove('stale'); return; }
      var stale = LD.sig !== ldSig();
      t.textContent = LC.t('reel.fx.meter.fmt', { i: f1(r.integrated), lra: f1(r.lra), tp: f1(r.true_peak) }) + (stale ? '・' + LC.t('reel.fx.meter.stale') : ''); t.classList.toggle('stale', stale);
    }
    function buildVoice(vid) {
      var v = vo(vid) || {};
      var h = '<div class="hd"><span class="kind mus">' + LC.t('reel.x.insp.096') + '</span><span class="nm" title="' + esc(v.file || '') + '">' + esc(v.name || vid) + '</span><span class="pos" data-r="vdur"></span></div>';
      h += '<section aria-labelledby="' + id + 'v1"><h3 id="' + id + 'v1">' + LC.t('reel.x.insp.051') + '</h3><div class="len" data-r="vpos"></div><div class="hint">' + LC.t('reel.x.insp.097') + '</div></section>';
      h += '<section aria-labelledby="' + id + 'v2"><h3 id="' + id + 'v2"><label for="' + id + 'vg">' + LC.t('reel.x.insp.055') + '</label><span class="sp"></span><span class="lab" data-r="vgainv" style="font-weight:400;font-family:var(--mono,Menlo,monospace)"></span></h3>' +
        '<div class="mgain"><input type="range" id="' + id + 'vg" data-k="v-gain" min="-30" max="12" step="0.5"></div>' +
        '<label class="chk sw"><input type="checkbox" role="switch" data-k="v-mute"><span>' + LC.t('reel.x.insp.098') + '</span></label>' + fxHtml() + '</section>';
      h += '<section>' + ib('vremove', 'trash', 'v-remove', 'danger') + '<div class="hint">' + LC.t('reel.x.insp.099', { undo: MOD + 'Z' }) + '</div></section>';
      el.innerHTML = h;
      el.querySelectorAll('[data-r]').forEach(function (n) { refs[n.getAttribute('data-r')] = n; });
      tileify('voice');
      function q(k) { return el.querySelector('[data-k="' + k + '"]'); }
      fxBind(); fxWire(function () { var x = vo(vid); return x && x.audio_fx; }, function (label, fn) { editVo(label, vid, fn); }, eqInfoVoice(vid));
      var g = q('v-gain');
      g.addEventListener('input', function () { refs.vgainv.textContent = (Number(g.value) > 0 ? '+' : '') + g.value + ' dB'; });
      g.addEventListener('change', function () { var x = Number(g.value); editVo(LC.t('reel.insp.s.buildVoice.01'), vid, function (v) { v.gain_db = x; }); });
      g.addEventListener('dblclick', function () { editVo(LC.t('reel.insp.s.buildVoice.02'), vid, function (v) { v.gain_db = 0; }); });
      q('v-mute').addEventListener('change', function (e) { var on = e.target.checked; editVo(on ? LC.t('reel.insp.s.buildVoice.03') : LC.t('reel.insp.s.buildVoice.04'), vid, function (v) { v.mute = on; }); });
      q('v-remove').addEventListener('click', function () { var g = mIds('voice') || [vid]; if (store.editVoice) store.editVoice(g.length > 1 ? MX_TX.delVo.replace('{n}', g.length) : LC.t('reel.insp.s.buildVoice.05'), function (list) { return list.filter(function (x) { return g.indexOf(x.id) < 0; }); }); store.select(null); });
      var M = mIds('voice'); if (M) {   /* fix87：多選＝只留音量、靜音、移除（位置各自不同，在時間軸一起拖） */
        mHead(MX_TX.vo.replace('{n}', M.length)); var ps = el.querySelector('[data-r="vpos"]'); if (ps) ps.closest('section').hidden = true; refs.vpos = null;
        q('v-remove').textContent = MX_TX.delVo.replace('{n}', M.length); var hs = document.createElement('div'); hs.className = 'hint'; hs.textContent = MX_TX.voHint; el.insertBefore(hs, el.querySelector('section'));
      }
    }
    function fillVoice() {
      var v = vo((store.sel || {}).id); if (!v) return;
      var M = mIds('voice'); if (M) {   /* fix87：多選＝值照主選取顯示，不一樣就標「各段不同」；靜音勾選框不一樣＝半勾 */
        var L0 = M.map(vo).filter(Boolean), gv = function (x) { return num(x.gain_db, 0); }, gd = L0.some(function (x) { return gv(x) !== gv(v); }), md = L0.some(function (x) { return !!x.mute !== !!v.mute; });
        fxFill(v.audio_fx, !!v.mute);
        var g0 = el.querySelector('[data-k="v-gain"]'); if (g0 && document.activeElement !== g0) g0.value = gv(v); if (refs.vgainv) refs.vgainv.textContent = gd ? MX_TX.diff : (gv(v) > 0 ? '+' : '') + gv(v) + ' dB';
        var mc = el.querySelector('[data-k="v-mute"]'); if (mc) { mc.indeterminate = md; mc.checked = !md && !!v.mute; }
        tv('vol', gd || md ? MX_TX.diff : v.mute ? LC.t('reel.insp.s.allVal.01') : (gv(v) > 0 ? '+' : '') + gv(v) + 'dB', gd || md || !!(v.mute || v.gain_db)); return; }
      if (!refs.vpos) return;
      var L = Math.max(0, num(v.out_s, v.dur) - num(v.in_s, 0));
      refs.vdur.textContent = mmss(L);
      tv('vol', v.mute ? LC.t('reel.insp.s.allVal.01') : (num(v.gain_db, 0) > 0 ? '+' : '') + num(v.gain_db, 0) + 'dB', !!(v.mute || v.gain_db));
      tv('pos', '', false, LC.t('reel.insp.c.fillVoice.01', { toFixed: num(v.start_s, 0).toFixed(1) + '' }));
      refs.vpos.innerHTML = '<span>' + LC.t('reel.x.insp.100', { a: num(v.start_s, 0).toFixed(2), b: (num(v.start_s, 0) + L).toFixed(2) }) + '</span><span>' + LC.t('reel.x.insp.101', { a: num(v.in_s, 0).toFixed(2), b: num(v.out_s, v.dur).toFixed(2) }) + '</span>';
      var g = el.querySelector('[data-k="v-gain"]'); if (document.activeElement !== g) g.value = num(v.gain_db, 0); refs.vgainv.textContent = (num(v.gain_db, 0) > 0 ? '+' : '') + num(v.gain_db, 0) + ' dB';
      el.querySelector('[data-k="v-mute"]').checked = !!v.mute;
      fxFill(v.audio_fx, !!v.mute);
    }

    /* ── 字卡（kacha-44；示意圖 4「選到字卡」）：文字／樣式／特效／刪除。改動走 store.editCards（跟音樂、旁白同一組復原點）；拖色票、拖滑桿用 merge 合成一個復原點 ── */
    function cd(kid) { return ((store.data && store.data.cards) || []).find(function (c) { return c.id === kid; }) || null; }
    function editCd(label, kid, fn, mk) { var ids = mIds('card'), g = ids && ids.indexOf(kid) >= 0 ? ids : [kid];   /* fix87：多選＝改全部選到的字卡（同一個復原點） */
      if (store.editCards) store.editCards(g.length > 1 ? MX_TX.many.replace('{label}', label).replace('{n}', g.length) : label, function (list) { list.forEach(function (c) { if (g.indexOf(c.id) < 0) return; c.style = Object.assign({}, c.style || {}); c.fx = Object.assign({ in: 'none', out: 'none' }, c.fx || {}); fn(c); }); }, mk ? { merge: 'card:' + g.join(',') + ':' + mk } : undefined); }
    /* fx2（0.5.85 回饋 #8～#10）字卡一頁面板的介面文字（規則 19：鍵＝用途；標題 ≤4 字、按鈕 ≤6 字；{佔位符} 用 txc 代入） */
    var CARD_TX = {
      kind: LC.t('reel.insp.card.kind'),                       // 標頭類別標籤 ≤2
      del: LC.t('reel.insp.card.del'), delTip: LC.t('reel.insp.card.delTip'),   // 標頭垃圾桶 aria-label ≤6／滑過說明
      secText: LC.t('reel.insp.card.secText'), secStyle: LC.t('reel.insp.card.secStyle'), secFx: LC.t('reel.insp.card.secFx'), secPos: LC.t('reel.insp.card.secPos'),   // 四段標題 ≤4（順序＝作者指定）
      ph: LC.t('reel.insp.card.ph'),                     // 文字框佔位字；監視器空白字卡的淡灰佔位也用這句 ≤8
      font: LC.t('reel.insp.card.font'), color: LC.t('reel.insp.card.color'), bc: LC.t('reel.insp.card.bc'), boxc: LC.t('reel.insp.card.boxc'), c2: LC.t('reel.insp.card.c2'), box: LC.t('reel.insp.card.box'), shadow: LC.t('reel.insp.card.shadow'),   // 樣式列標籤 ≤4
      shNone: LC.t('reel.insp.card.shNone'), shSoft: LC.t('reel.insp.card.shSoft'), sh3d: LC.t('reel.insp.card.sh3d'), fadeOut: LC.t('reel.insp.card.fadeOut'),   // 單選鈕 ≤4
      fxIn: LC.t('reel.insp.card.fxIn'), fxOut: LC.t('reel.insp.card.fxOut'), fxInAria: LC.t('reel.insp.card.fxInAria'), fxOutAria: LC.t('reel.insp.card.fxOutAria'),   // 特效列標籤 ≤4／aria
      fxHint: LC.t('reel.insp.card.fxHint'),   // 特效說明
      fxLoop: LC.t('reel.insp.card.fxLoop'), fxLoopAria: LC.t('reel.insp.card.fxLoopAria'), sinkOut: LC.t('reel.insp.card.sinkOut'), undoLoop: LC.t('reel.insp.card.undoLoop'), sense: LC.t('reel.insp.card.sense'), senseBtn: LC.t('reel.insp.card.senseBtn'), senseTip: LC.t('reel.insp.card.senseTip'), senseFail: LC.t('reel.insp.card.senseFail'), undoSense: LC.t('reel.insp.card.undoSense'),   // cardb2：循環列＋分層下沉
      grid: LC.t('reel.insp.card.grid'), gridAria: LC.t('reel.insp.card.gridAria'), fine: LC.t('reel.insp.card.fine'),   // 位置段標籤 ≤4
      posHint: LC.t('reel.insp.card.posHint'),   // 位置說明 ≤30
      kf: LC.t('reel.insp.card.kf'), kfClr: LC.t('reel.insp.card.kfClr'),     // 折疊標題 ≤4／按鈕 ≤6
      undoText: LC.t('reel.insp.card.undoText'),              // 復原點名稱 ≤8
      emptyDone: LC.t('reel.insp.card.emptyDone'),                  // 取消選取時字卡沒有字＝直接刪＋吐司〔復原〕（2026-11-18 作者裁示；flow88：三條刪除路同一句）≤10
      emptyUndo: LC.t('reel.insp.card.emptyUndo'),                    // 復原點名稱 ≤8
      backTip: LC.t('reel.insp.card.backTip'),                // flow88 B：設定頁標頭 ◀ 鈕
      /* card87 v2 字卡（第 1 層屬性：欄位、配色、大小、動畫） */
      pal: LC.t('reel.insp.card.pal'), palAria: LC.t('reel.insp.card.palAria'), palTpl: LC.t('reel.insp.card.palTpl'), palBrand: LC.t('reel.insp.card.palBrand'),   // 樣式段列標籤 ≤4／aria／配色組滑過說明
      slot: LC.t('reel.insp.card.slot'),                     // 單色調整列標籤 ≤4
      size: LC.t('reel.insp.card.size'),                         // 大小列標籤 ≤4
      over: LC.t('reel.insp.card.over'),           // 欄位字數超過樣板建議（只提醒不擋）≤12
      undoPal: LC.t('reel.insp.card.undoPal'), undoSlot: LC.t('reel.insp.card.undoSlot'), undoSize: LC.t('reel.insp.card.undoSize')   // 復原點名稱 ≤8
    };
    var V2 = window.CardRender || { fields: function () { return []; }, isV2: function () { return false; } };
    function isV2(c) { return !!(window.CardRender && window.CardRender.isV2(c)); }
    function txc(k, o) { return String(CARD_TX[k]).replace(/\{(\w+)\}/g, function (m, x) { return o && o[x] != null ? o[x] : m; }); }
    var KPOS9 = [[200, 420, LC.t('reel.insp.s.mount.54')], [540, 420, LC.t('reel.insp.s.mount.55')], [880, 420, LC.t('reel.insp.s.mount.56')], [200, 960, LC.t('reel.insp.s.mount.57')], [540, 960, LC.t('reel.insp.s.mount.58')], [880, 960, LC.t('reel.insp.s.mount.59')], [200, 1420, LC.t('reel.insp.s.mount.60')], [540, 1420, LC.t('reel.insp.s.mount.61')], [880, 1420, LC.t('reel.insp.s.mount.62')]];   /* W3：九宮格（1080×1920 成片座標；上下避開 IG／抖音介面） */
    var SVG0 = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">';
    var CARD_FX = [['none', LC.t('reel.insp.s.top.04'), '<path d="M3 8h10"/>'], ['pop', LC.t('reel.insp.s.mount.63'), '<path d="M9.5 6.5l3.5-3.5M13 6V3h-3M6.5 9.5L3 13M3 10v3h3"/>'], ['type', LC.t('reel.insp.s.mount.64'), '<path d="M2.5 12l2.6-8 2.6 8M3.4 9.4h3.4M11 3v10"/>'],
      ['fade', LC.t('reel.insp.s.prStory.12'), '<circle cx="8" cy="8" r="5.5"/><path d="M8 2.5v11" /><path d="M8 4.5a3.5 3.5 0 0 1 0 7z" fill="currentColor"/>'], ['zoom', LC.t('reel.insp.s.mount.65'), '<circle cx="8" cy="8" r="5.5"/><path d="M8 5.5v5M5.5 8h5"/>'], ['slide', LC.t('reel.insp.s.mount.66'), '<path d="M8 13V5M4.5 8.5L8 5l3.5 3.5M3 2.5h10"/>']];
    /* cardb2：新版字卡（v2）才有的分層進場；循環選項＝core/reel_text.CARD_FX_LOOP */
    var CARD_FX2 = [['rise', LC.t('reel.insp.card.fxRise'), '<path d="M3 13h10M4.5 9h7M6 5h4"/>'], ['write', LC.t('reel.insp.card.fxWrite'), '<path d="M3 13l1-3.2 6.6-6.6 2.2 2.2-6.6 6.6z"/><path d="M9 4.8l2.2 2.2"/>'],
      ['drop', LC.t('reel.insp.card.fxDrop'), '<path d="M8 2.5v7M5 7l3 3 3-3M3.5 13.5h9"/>'], ['stamp', LC.t('reel.insp.card.fxStamp'), '<circle cx="8" cy="8" r="5.5"/><circle cx="8" cy="8" r="2.4"/>']];
    var CARD_LOOP = [['none', 'shNone'], ['sway', 'loopSway'], ['spin', 'loopSpin'], ['float', 'loopFloat'], ['breathe', 'loopBreathe']];
    function colorRow(k, label) { return '<div class="r2"><span class="lab">' + label + '</span><div class="cpk" data-cp="' + k + '" data-cpl="' + esc(label) + '"></div></div>'; }
    /* W3 顏色選擇（字卡／字幕共用）：colorPick(host, label, onPick(hex, live), opt)。live＝拖方塊／色相條中（呼叫端用 merge 合成一個復原點）；放開、點色盤、打色碼＝確定（記進「最近用過」）。
       opt.def＝第一格放「預設（照樣式）」→ onPick('')。host._set(hex|'') 依資料更新；面板放在列下方（不浮在監視器上，見 gotchas「浮層不能壓到監視器」）。 */
    var CP_LS = 'reel.recentColors.v1', CP_SW = ['#FFFFFF', '#000000', '#FFDE00', '#FFA01E', '#EE3B3B', '#FF5FA2', '#A259FF', '#2F80ED', '#2BB8D6', '#27AE60'];
    var isHex = function (h) { return /^#[0-9A-F]{6}$/i.test(String(h || '')); };
    function cpRecent() { try { var a = JSON.parse(localStorage.getItem(CP_LS) || '[]'); return Array.isArray(a) ? a.filter(isHex).slice(0, 8) : []; } catch (e) { return []; } }
    function cpRemember(h) { if (!isHex(h)) return; h = h.toUpperCase(); var a = cpRecent().filter(function (x) { return x.toUpperCase() !== h; }); a.unshift(h); try { localStorage.setItem(CP_LS, JSON.stringify(a.slice(0, 8))); } catch (e) { /* 私密視窗等：不記 */ } document.querySelectorAll('.ri .cpk').forEach(function (n) { if (n._recent) n._recent(); }); }
    function hex2hsv(h) { var r = parseInt(h.substr(1, 2), 16) / 255, g = parseInt(h.substr(3, 2), 16) / 255, b = parseInt(h.substr(5, 2), 16) / 255, mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn, hh = 0;
      if (d) { hh = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4; hh *= 60; if (hh < 0) hh += 360; } return { h: hh, s: mx ? d / mx : 0, v: mx }; }
    function hsv2hex(h, sa, v) { var f = function (n) { var k = (n + h / 60) % 6, c = v - v * sa * Math.max(0, Math.min(k, 4 - k, 1)); return ('0' + Math.round(c * 255).toString(16)).slice(-2); }; return ('#' + f(5) + f(3) + f(1)).toUpperCase(); }
    function colorPick(host, label, onPick, opt) {
      opt = opt || {}; var cur = '', hsv = { h: 0, s: 0, v: 1 };
      var sw = function (c, cls, t) { return '<button type="button" ' + (cls ? 'class="' + cls + '" ' : '') + 'data-c="' + c + '" style="' + (c ? 'background:' + c : '') + '" title="' + (t || c) + '" aria-label="' + esc(label) + ' ' + (t || c) + '" aria-pressed="false"></button>'; };
      host.innerHTML = '<div class="cpk-row"><button type="button" class="cpk-cur" aria-expanded="false" aria-label="' + esc(LC.t('reel.x.insp.102', { name: label })) + '" title="' + LC.t('reel.x.insp.103') + '"><i></i></button><span class="cpk-sw">' + (opt.def ? sw('', 'cpk-def', opt.def) : '') + CP_SW.map(function (c) { return sw(c); }).join('') + '</span></div>';
      var layer = document.createElement('div'); layer.className = 'ri cpk-layer'; layer.innerHTML = '<div class="cpk-pop" role="dialog" aria-label="' + esc(LC.t('reel.x.insp.102', { name: label })) + '" hidden><div class="cpk-sv" aria-label="' + LC.t('reel.x.insp.104') + '"><b class="cpk-k"></b></div><div class="cpk-hue" role="slider" tabindex="0" aria-label="' + LC.t('reel.x.insp.105') + '" aria-valuemin="0" aria-valuemax="360"><b class="cpk-k"></b></div>' +
        '<div class="cpk-r"><span class="cpk-prev"></span><input type="text" class="cpk-hex" maxlength="7" spellcheck="false" aria-label="' + esc(LC.t('reel.x.insp.106', { name: label })) + '">' + (window.EyeDropper ? '<button type="button" class="btn cpk-eye" title="' + LC.t('reel.x.insp.107') + '" aria-label="' + LC.t('reel.x.insp.108') + '">' + SVG0.replace('<svg ', '<svg width="16" height="16" ') + '<path d="M10.5 2.5l3 3-1.6 1.6-3-3zM8.9 4.1l3 3-5.6 5.6H3.3v-3z"/></svg></button>' : '') + '</div>' +
        '<div class="cpk-rec"></div></div>';   /* cpick88：調色面板掛 body 浮層（打開才進 DOM） */
      var cpAll = function (q) { return Array.prototype.slice.call(host.querySelectorAll(q)).concat(Array.prototype.slice.call(layer.querySelectorAll(q))); };
      if (host._cpkOff) host._cpkOff();
      var curB = host.querySelector('.cpk-cur'), pop = layer.querySelector('.cpk-pop'), svN = layer.querySelector('.cpk-sv'), hueN = layer.querySelector('.cpk-hue'), hexI = layer.querySelector('.cpk-hex'), prev = layer.querySelector('.cpk-prev'), recN = layer.querySelector('.cpk-rec');
      host._pop = pop;
      function paint() {
        var hx = hsv2hex(hsv.h, hsv.s, hsv.v); svN.style.backgroundColor = 'hsl(' + Math.round(hsv.h) + ',100%,50%)';
        var k1 = svN.firstChild; k1.style.left = (hsv.s * 100) + '%'; k1.style.top = ((1 - hsv.v) * 100) + '%'; k1.style.background = hx;
        var k2 = hueN.firstChild; k2.style.left = (hsv.h / 360 * 100) + '%'; k2.style.background = 'hsl(' + Math.round(hsv.h) + ',100%,50%)'; hueN.setAttribute('aria-valuenow', String(Math.round(hsv.h)));
        prev.style.background = hx; if (document.activeElement !== hexI) hexI.value = hx; return hx;
      }
      function mark() { var u = String(cur || '').toUpperCase(); curB.firstChild.style.background = cur || 'transparent'; cpAll('[data-c]').forEach(function (b) { b.setAttribute('aria-pressed', String(b.getAttribute('data-c').toUpperCase() === u)); }); }
      host._recent = function () { var a = cpRecent(); recN.innerHTML = a.length ? '<span>' + LC.t('reel.x.insp.109') + '</span>' + a.map(function (c) { return sw(c); }).join('') : '<span>' + LC.t('reel.x.insp.110') + '</span>'; mark(); };
      host._set = function (h) { cur = isHex(h) ? h.toUpperCase() : ''; if (cur && !host._drag) { var n = hex2hsv(cur); if (n.s > 0.001 && n.v > 0.001) hsv.h = n.h; hsv.s = n.s; hsv.v = n.v; paint(); } mark(); };
      function pick(h, live) { if (!isHex(h)) return; cur = h.toUpperCase(); mark(); onPick(cur, !!live); if (!live) cpRemember(cur); }
      function place() {   /* 浮層貼在色環旁：預設下方靠左；右邊放不下翻到色環左側對齊，下面放不下翻到上方；整個夾在視窗內 */
        if (!host.isConnected || !curB.isConnected) { open(false); return; }
        var a = curB.getBoundingClientRect(); if (!a.width || !a.height) { open(false); return; }   /* 色環看不見（抽屜收起來／被捲走）＝不開，免得浮層飄到角落 */
        var W = window.innerWidth, H = window.innerHeight, w = layer.offsetWidth, h = layer.offsetHeight, G = 8, x = a.left, y = a.bottom + 6, side = 'down';
        if (x + w > W - G) x = a.right - w;
        if (y + h > H - G) { if (a.top - 6 - h >= G) { y = a.top - 6 - h; side = 'up'; } else y = H - G - h; }
        layer.style.left = Math.round(Math.max(G, Math.min(W - w - G, x))) + 'px'; layer.style.top = Math.round(Math.max(G, y)) + 'px'; layer.dataset.place = side;
      }
      function onKey(e) { if (e.key !== 'Escape' || pop.hidden) return; e.preventDefault(); e.stopPropagation(); open(false); curB.focus(); }
      function onMove(e) { if (e && e.target && e.target.nodeType === 1 && layer.contains(e.target)) return; place(); }
      function open(on) {
        if (!on === pop.hidden) { if (on) place(); return; }
        curB.setAttribute('aria-expanded', String(on));
        if (on) { host._recent(); document.body.appendChild(layer); pop.hidden = false; paint(); place();
          document.addEventListener('mousedown', outside, true); window.addEventListener('keydown', onKey, true); window.addEventListener('resize', onMove); window.addEventListener('scroll', onMove, true); }
        else { pop.hidden = true; layer.remove(); document.removeEventListener('mousedown', outside, true); window.removeEventListener('keydown', onKey, true); window.removeEventListener('resize', onMove); window.removeEventListener('scroll', onMove, true); }
      }
      function outside(e) { if (!host.contains(e.target) && !layer.contains(e.target)) open(false); }
      host._cpkOff = function () { if (!pop.hidden) open(false); else layer.remove(); };
      host._open = open;
      curB.addEventListener('click', function () { open(pop.hidden); });
      var swClick = function (e) { var b = e.target.closest('[data-c]'); if (!b || !(host.contains(b) || layer.contains(b))) return; var c = b.getAttribute('data-c'); if (!c) { cur = ''; mark(); onPick('', false); return; } host._set(c); pick(c, false); };
      host.addEventListener('click', swClick); layer.addEventListener('click', swClick);
      function drag(node, fn) {   /* 拖方塊／色相條：pointer capture；每個畫面最多送一次（rAF） */
        var raf = 0;
        node.addEventListener('pointerdown', function (e) { if (e.button) return; e.preventDefault(); try { node.setPointerCapture(e.pointerId); } catch (x) { /* 合成事件沒有真的指標 */ } host._drag = node; fn(e); paint(); raf = raf || requestAnimationFrame(function () { raf = 0; pick(hsv2hex(hsv.h, hsv.s, hsv.v), true); }); });
        node.addEventListener('pointermove', function (e) { if (host._drag !== node) return; fn(e); paint(); if (!raf) raf = requestAnimationFrame(function () { raf = 0; pick(hsv2hex(hsv.h, hsv.s, hsv.v), true); }); });
        var end = function (e) { if (host._drag !== node) return; host._drag = false; if (raf) { cancelAnimationFrame(raf); raf = 0; } try { node.releasePointerCapture(e.pointerId); } catch (x) { /* 已放開 */ } pick(paint(), false); };
        node.addEventListener('pointerup', end); node.addEventListener('pointercancel', end);
      }
      drag(svN, function (e) { var r = svN.getBoundingClientRect(); if (!r.width || !r.height) return; hsv.s = clamp((e.clientX - r.left) / r.width, 0, 1); hsv.v = 1 - clamp((e.clientY - r.top) / r.height, 0, 1); });
      drag(hueN, function (e) { var r = hueN.getBoundingClientRect(); if (!r.width) return; hsv.h = clamp((e.clientX - r.left) / r.width, 0, 1) * 359.9; });
      hueN.addEventListener('keydown', function (e) { if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return; e.preventDefault(); e.stopPropagation(); hsv.h = (hsv.h + (e.key === 'ArrowRight' ? 1 : -1) * (e.shiftKey ? 30 : 5) + 360) % 360; pick(paint(), false); });
      function hexGo() { var v = hexI.value.trim().replace(/^#?/, '#'); if (/^#[0-9a-f]{3}$/i.test(v)) v = '#' + v[1] + v[1] + v[2] + v[2] + v[3] + v[3]; if (!isHex(v)) { hexI.value = hsv2hex(hsv.h, hsv.s, hsv.v); return; } host._set(v); pick(v, false); }
      hexI.addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); hexGo(); } else if (e.key === 'Escape') { e.preventDefault(); open(false); curB.focus(); } e.stopPropagation(); });
      hexI.addEventListener('change', hexGo);
      var eye = layer.querySelector('.cpk-eye'); if (eye) eye.addEventListener('click', function () { try { new window.EyeDropper().open().then(function (r) { if (r && isHex(r.sRGBHex)) { host._set(r.sRGBHex); pick(r.sRGBHex, false); } }, function () { /* 取消 */ }); } catch (x) { /* 不支援 */ } });
      host._recent(); paint();
      return host;
    }
    /* P2b：字卡的屬性列（位置以畫面中心為 0、字級 px、不透明度 %、旋轉 °；存檔格式不動） */
    function prCard() {
      return {
        'k-x': { k: 'k-x', p: 'x', label: LC.t('reel.insp.s.prStory.02'), min: 0, max: CV().w, step: 1, def: CV().cx, zero: CV().cx, unit: 'px', dp: 0, dstep: 1, sign: true, to: function (v) { return v - CV().cx; }, from: function (d) { return d + CV().cx; }, aria: LC.t('reel.insp.s.prCard.01') },
        'k-y': { k: 'k-y', p: 'y', label: LC.t('reel.insp.s.prStory.04'), min: 0, max: CV().h, step: 1, def: CV().cy0, zero: CV().cy, unit: 'px', dp: 0, dstep: 1, sign: true, to: function (v) { return v - CV().cy; }, from: function (d) { return d + CV().cy; }, aria: LC.t('reel.insp.s.prCard.02') },
        'k-size': { k: 'k-size', p: 'size', label: LC.t('reel.insp.s.prCard.03'), min: 24, max: 400, step: 1, def: null, unit: 'px', dp: 0, dstep: 1, aria: LC.t('reel.insp.s.prCard.04') },
        'k-op': { k: 'k-op', p: 'opacity', label: LC.t('reel.insp.s.prCard.05'), min: 0, max: 1, step: 0.01, def: 1, unit: '%', dp: 0, dstep: 1, to: function (v) { return v * 100; }, from: function (d) { return d / 100; }, aria: LC.t('reel.insp.s.prCard.06') },
        'k-bw': { k: 'k-bw', label: LC.t('reel.insp.s.prCard.07'), min: 0, max: 40, step: 1, def: null, unit: 'px', dp: 0, dstep: 1, aria: LC.t('reel.insp.s.prCard.08') },
        'k-boxa': { k: 'k-boxa', label: LC.t('reel.insp.s.prCard.09'), min: 0, max: 1, step: 0.05, def: 0.6, unit: '%', dp: 0, dstep: 5, to: function (v) { return v * 100; }, from: function (d) { return d / 100; }, aria: LC.t('reel.insp.s.prCard.10') },
        'k-rad': { k: 'k-rad', label: LC.t('reel.insp.s.prCard.11'), min: 0, max: 80, step: 1, def: 16, unit: 'px', dp: 0, dstep: 1, aria: LC.t('reel.insp.s.prCard.12') },
        'k-rot': { k: 'k-rot', p: 'rot', label: LC.t('reel.insp.s.prStory.08'), min: -180, max: 180, step: 1, def: 0, zero: 0, snap: false, unit: '°', dp: 0, dstep: 1, aria: LC.t('reel.insp.s.prCard.13') }
      };
    }
    function buildCard(kid) {   /* fx2 #10（2026-11-18 作者）：字卡不用格子分頁，一頁捲動：文字 → 樣式 → 特效 → 位置，關鍵影格收最下面折疊 */
      var c = cd(kid) || {}, D = prCard(), K = CARD_TX, v2 = isV2(c), CRd = window.CardRender;
      if (v2) D['k-size'] = Object.assign({}, D['k-size'], { label: K.size, min: 20, max: 300, def: 100, unit: '%', aria: LC.t('reel.insp.s.buildCard.01') });   /* card87：v2 的 size＝大小 %（關鍵影格 size 同一個值） */
      var h = '<div class="hd thd kpg-hd"><button type="button" class="tbk" data-k="k-back" title="' + esc(K.backTip) + '" aria-label="' + esc(K.backTip) + '">' + svgI('back') + '</button><span class="kind">' + K.kind + '</span><span class="nm" data-r="knm"></span><span class="pos" data-r="kpos"></span><button type="button" class="ttr" data-k="k-remove" title="' + esc(txc('delTip', { mod: MOD })) + '" aria-label="' + K.del + '">' + svgI('trash') + '</button></div>';
      h = h.replace('<button type="button" class="ttr" data-k="k-remove"', '<button type="button" class="ttr" data-k="k-capback" hidden title="' + esc(LC.t('reel.capcard.backAct') + LC.t('reel.x.insp.126') + LC.t('reel.capcard.backTip')) + '" aria-label="' + esc(LC.t('reel.capcard.backAct')) + '">' + window.ReelIcon('capback') + '</button><button type="button" class="ttr" data-k="k-remove"');   /* reelcard：字幕轉成的字卡＝〔轉回字幕〕 */
      if (v2) {   /* card87：v2＝欄位（樣板的主標／副標…，附建議字數）＋配色組＋單色＋大小＋不透明度 */
        h += '<section class="kpg"><h3>' + K.secText + '</h3>' + V2.fields(c).map(function (f, i) { return '<div class="kf2"><label for="' + id + 'kf2' + i + '">' + esc(f.label) + '<span class="lab kf2n" data-r="kf2n-' + esc(f.key) + '"></span></label><textarea id="' + id + 'kf2' + i + '" data-k="kf2-' + esc(f.key) + '" data-max="' + f.max + '" rows="' + (i ? 1 : 2) + '" placeholder="' + esc(f.sample || K.ph) + '"></textarea></div>'; }).join('') + '</section>';
        var pals = ((CRd && CRd.tpl(c.tpl)) || {}).palettes || [], br = CRd ? CRd.brand() : [], nslot = Math.max((c.palette || []).length, pals[0] ? pals[0].length : 0);
        var chip = function (p, i, tip) { return '<button type="button" role="radio" aria-checked="false" data-pal="' + i + '" title="' + esc(tip) + '" aria-label="' + esc(tip) + '">' + p.slice(0, 4).map(function (x) { return '<i style="background:' + esc(x) + '"></i>'; }).join('') + '</button>'; };
        h += '<section class="kpg"><h3>' + K.secStyle + '</h3>' + '<div class="r2" style="align-items:start"><span class="lab" style="padding-top:8px">' + K.pal + '</span><div class="kpal" role="radiogroup" aria-label="' + K.palAria + '" data-r="kpal">' +
          pals.map(function (p, i) { return chip(p, i, txc('palTpl', { n: i + 1 })); }).join('') + (br.length && nslot ? chip(br, 'b', K.palBrand) : '') + '</div></div>' +
          Array.apply(null, Array(Math.min(nslot, 4))).map(function (_, i) { return colorRow('k-slot' + i, txc('slot', { n: i + 1 })); }).join('') + PR.row(D['k-size']) + PR.row(D['k-op']) + typoHtml(c) + '</section>';
      } else {
      h += '<section class="kpg"><h3><label for="' + id + 'ktx">' + K.secText + '</label></h3><textarea id="' + id + 'ktx" data-k="k-text" rows="3" placeholder="' + K.ph + '"></textarea></section>';
      h += '<section class="kpg"><h3>' + K.secStyle + '</h3>' +
        '<div class="r2"><span class="lab">' + K.font + '</span><div class="fpick" data-r="kfont"></div></div>' +
        colorRow('k-color', K.color) + PR.row(D['k-bw']) + colorRow('k-bc', K.bc) + PR.row(D['k-size']) + PR.row(D['k-op']) +
        '<label class="chk sw"><input type="checkbox" role="switch" data-k="k-box"><span>' + K.box + '</span></label>' +
        '<div data-r="kboxrow">' + colorRow('k-boxc', K.boxc) + PR.row(D['k-boxa']) + PR.row(D['k-rad']) + '</div>' +
        '<div class="r2"><span class="lab">' + K.shadow + '</span>' + segH('kshadow', [['none', K.shNone], ['soft', K.shSoft], ['3d', K.sh3d]], K.shadow) + '</div>' +
        '<label class="chk sw" title="' + IN_TX.c2OnTip + '"><input type="checkbox" role="switch" data-k="k-c2on"><span>' + IN_TX.c2On + '</span></label><div data-r="kc2row">' + colorRow('k-c2', K.c2) + '</div></section>';
      }
      h += '<section class="kpg"><h3>' + K.secFx + '</h3><div class="r2" style="align-items:start"><span class="lab" style="line-height:52px">' + K.fxIn + '</span><div class="fxg" role="radiogroup" aria-label="' + K.fxInAria + '" data-r="kfxin">' + CARD_FX.concat(v2 ? CARD_FX2 : []).map(function (f) { return '<button type="button" role="radio" data-v="' + f[0] + '" aria-checked="false">' + SVG0 + f[2] + '</svg>' + f[1] + '</button>'; }).join('') + '</div></div>' +
        '<div class="r2" style="margin-top:6px"><span class="lab">' + K.fxOut + '</span>' + segH('kfxout', [['none', K.shNone], ['fade', K.fadeOut]].concat(v2 ? [['sink', K.sinkOut]] : []), K.fxOutAria) + '</div>' +
        (v2 ? '<div class="r2" style="margin-top:6px"><span class="lab">' + K.fxLoop + '</span>' + segH('kfxloop', CARD_LOOP.map(function (o) { return [o[0], K[o[1]] || LC.t('reel.insp.card.' + o[1])]; }), K.fxLoopAria) + '</div>' : '') + '<div class="hint">' + K.fxHint + '</div></section>';
      h += '<section class="kpg"><h3>' + K.secPos + '</h3>' +
        '<div class="r2" style="align-items:start"><span class="lab" style="padding-top:4px">' + K.grid + '</span><div class="kpos9" role="radiogroup" aria-label="' + K.gridAria + '" data-r="kpos9">' + KPOS9.map(function (p0) { var c = CV(), p = c.land ? [Math.round(p0[0] * c.w / 1080), Math.round(p0[1] * c.h / 1920), p0[2]] : p0; return '<button type="button" role="radio" aria-checked="false" data-x="' + p[0] + '" data-y="' + p[1] + '" title="' + p[2] + '" aria-label="' + p[2] + '"><i></i></button>'; }).join('') + '</div></div>' +
        PR.head(K.fine, 'card') + PR.row(D['k-x']) + PR.row(D['k-y']) + PR.row(D['k-rot']) + (v2 ? '<div class="r2"><span class="lab">' + K.sense + '</span><button type="button" class="btn" data-r="ksense" title="' + esc(K.senseTip) + '">' + K.senseBtn + '</button></div>' : '') + '<div class="hint">' + K.posHint + '</div></section>';
      h += '<section class="kpg"><details class="adv kfold" data-r="kfold"><summary>' + K.kf + '<span class="lab" data-r="kfst" style="font-weight:400;margin-left:4px"></span></summary>' +
        '<div class="kfrows" data-r="kfrows">' + kfRowsHtml('card', D) + '</div><div class="acts">' + ib('kfclrCard', 'kfclear', 'kfclr', 'kfclr', ' hidden', '', K.kfClr) + '</div>' + KF_HINT + '</details></section>';
      el.innerHTML = h; el.classList.add('kpage');
      el.querySelectorAll('[data-r]').forEach(function (n) { refs[n.getAttribute('data-r')] = n; });
      T.kind = 'card'; T.open = null; T.all = false; cardOpen = null; prBindAll(D);
      if (refs.kfold) { try { refs.kfold.open = localStorage.getItem('reel.cardKf') === '1'; } catch (e) {} refs.kfold.addEventListener('toggle', function () { try { localStorage.setItem('reel.cardKf', refs.kfold.open ? '1' : '0'); } catch (e) {} }); }
      function q(k) { return el.querySelector('[data-k="' + k + '"]'); }
      var tx = q('k-text') || document.createElement('textarea');   /* card87：v2 沒有這格（欄位各一格），給個不掛上去的替身，下面舊程式不用改 */
      if (v2) {
        typoWire(kid);
        el.querySelectorAll('[data-k^="kf2-"]').forEach(function (ta) { var fk = ta.getAttribute('data-k').slice(4);
          ta.addEventListener('focus', function () { var c1 = cd(kid), L1 = c1 && typoLayers(c1).filter(function (L) { return L.field === fk; })[0]; if (L1 && refs.ktyLayer) { TYSEL[kid] = L1.id; if (refs.ktyLayer.value !== L1.id) { refs.ktyLayer.value = L1.id; typoFill(c1); } } });
          var put = function () { var v = ta.value.replace(/\r/g, ''), c0 = cd(kid); if (!c0 || !V2.isV2(c0) || v === String((c0.fields || {})[fk] || '')) return;   /* card87fix：⌘Z 回到 v1 時舊的 v2 欄位 blur 會把 fields 寫回 v1 字卡（多一個復原點、清掉重做、v1 多出 fields 鍵）＝卡已不是 v2 就不寫 */
            if (store.editCards) store.editCards(K.undoText, function (list) { list.forEach(function (x) { if (x.id !== kid) return; x.fields = Object.assign({}, x.fields || {}); x.fields[fk] = v; if (v.indexOf('\n') >= 0) x.layers = x.layers.map(function (L) { return L.type === 'text' && L.field === fk && !L.multi ? Object.assign({}, L, { multi: true }) : L; }); x.text = V2.text(x); }); }, { merge: 'card:' + kid + ':f' + fk }); };   /* cardb1：打了換行＝這一層可多行 */
          ta.addEventListener('input', put); ta.addEventListener('blur', put);
          ta.addEventListener('keydown', function (e) { if (e.key === 'Escape') { e.preventDefault(); var c0 = cd(kid); if (c0) ta.value = String((c0.fields || {})[fk] || ''); ta.blur(); } e.stopPropagation(); }); });
        refs.kpal.addEventListener('click', function (e) { var b = e.target.closest('[data-pal]'); if (!b) return; var i = b.getAttribute('data-pal');
          editCd(K.undoPal, kid, function (x) { if (!isV2(x)) return; var T0 = window.CardRender.tpl(x.tpl), P = i === 'b' ? window.CardRender.brand() : ((T0 && T0.palettes) || [])[+i]; if (!P) return; var n = Math.max((x.palette || []).length, P.length); x.palette = Array.apply(null, Array(n)).map(function (_, j) { return P[j] || (P[j % P.length]); }); }); });
        el.querySelectorAll('[data-cp^="k-slot"]').forEach(function (host) { var j = +host.getAttribute('data-cp').slice(6); refs['k-slot' + j] = host;
          colorPick(host, host.getAttribute('data-cpl'), function (v) { editCd(K.undoSlot, kid, function (x) { if (!isV2(x) || !v) return; x.palette = (x.palette || []).slice(); while (x.palette.length <= j) x.palette.push(x.palette[0] || '#FFFFFF'); x.palette[j] = v; }, 'slot' + j); }); });
      }
      /* fx2 #9：允許暫時空白（監視器畫淡灰佔位）；不把舊字塞回。取消選取時還是空的才問要不要刪（render 的 cardAsk） */
      function txCommit() { var v = tx.value.replace(/\r/g, '').replace(/^\n+|\n+$/g, ''); var c0 = cd(kid); if (!c0) return; if (v !== c0.text) editCd(K.undoText, kid, function (x) { x.text = v; }, 'text'); }
      tx.addEventListener('blur', txCommit);
      tx.addEventListener('input', function () { var v = tx.value.replace(/\r/g, ''), c0 = cd(kid); if (!c0 || v === c0.text) return; editCd(K.undoText, kid, function (x) { x.text = v; }, 'text'); });   /* W3：即時改字（同一串打字合成一個復原點） */
      refs.kpos9.addEventListener('click', function (e) { var b = e.target.closest('[data-x]'); if (!b) return; var nx = Number(b.getAttribute('data-x')), ny = Number(b.getAttribute('data-y'));
        editCd(LC.t('reel.insp.c.buildCard.01', { title: b.title + '' }), kid, function (x) { var vals = {}, t = store.kfTc(kid); ['x', 'y'].forEach(function (k) { var v = k === 'x' ? nx : ny; if (KFN.has(x, k)) vals[k] = v; else x[k] = v; }); if (Object.keys(vals).length) KFN.setProps('card', x, vals, t); }); });
      tx.addEventListener('keydown', function (e) { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); txCommit(); } else if (e.key === 'Escape') { e.preventDefault(); var c0 = cd(kid); if (c0) tx.value = c0.text; tx.blur(); } e.stopPropagation(); });
      if (!v2) fontPick(refs.kfont, function (fid) { editCd(LC.t('reel.insp.s.buildCard.02'), kid, function (x) { x.style.font = fid; }); });
      /* 位置／字級／不透明度／旋轉（P2b propRow）：拖的時候就寫（同一個復原點合併），有關鍵影格＝在播放頭打點；跟監視器上拖字卡、變形框同一組值 */
      [['k-x', 'x', LC.t('reel.insp.s.buildCard.03')], ['k-y', 'y', LC.t('reel.insp.s.buildCard.03')], ['k-size', 'size', LC.t('reel.insp.s.buildCard.04')], ['k-op', 'opacity', LC.t('reel.insp.s.buildCard.05')], ['k-rot', 'rot', LC.t('reel.insp.s.buildCard.06')]].forEach(function (d) {
        var inp = q(d[0]);
        function put() { var v = Number(inp.value); if (!isFinite(v)) return; editCd(d[2], kid, function (x) { var o = {}; o[d[1]] = v; if (KFN.has(x, d[1])) KFN.setProps('card', x, o, store.kfTc(kid)); else if (d[1] === 'size') x.style.size = isV2(x) ? Math.round(clamp(v, 20, 300)) : Math.round(clamp(v, 24, 400)); else if (d[1] === 'opacity') { if (v >= 1) delete x.opacity; else x.opacity = v; } else if (d[1] === 'rot') { if (v) x.rot = v; else delete x.rot; } else x[d[1]] = Math.round(v); }, d[1]); }
        inp.addEventListener('input', put); inp.addEventListener('change', put);
      });
      el.querySelectorAll('[data-prall="card"]').forEach(function (b) { b.addEventListener('click', function () { editCd(LC.t('reel.insp.s.buildCard.07'), kid, function (x) { var t = store.kfTc(kid), vals = {}; [['x', CV().cx], ['y', CV().cy0], ['opacity', 1], ['rot', 0]].forEach(function (p) { if (KFN.has(x, p[0])) vals[p[0]] = p[1]; else if (p[0] === 'opacity' || p[0] === 'rot') delete x[p[0]]; else x[p[0]] = p[1]; }); KFN.setProps('card', x, vals, t); }); }); });
      if (!v2) {
      [['k-color', 'color', LC.t('reel.insp.s.buildCard.08')], ['k-bc', 'bc', LC.t('reel.insp.s.buildCard.09')], ['k-boxc', 'box_color', LC.t('reel.insp.s.buildCard.10')], ['k-c2', 'color2', LC.t('reel.insp.s.buildCard.11')]].forEach(function (d) {   /* W3：CapCut 式顏色選擇（拖方塊／色相條＝同一個復原點） */
        var host = el.querySelector('[data-cp="' + d[0] + '"]'); refs[d[0]] = host;
        colorPick(host, host.getAttribute('data-cpl'), function (v) { editCd(d[2], kid, function (x) { x.style[d[1]] = v; }, d[1]); });
      });
      [['k-bw', 'bw', LC.t('reel.insp.s.buildCard.12'), 1], ['k-boxa', 'box_alpha', LC.t('reel.insp.s.buildCard.13'), 0.05], ['k-rad', 'radius', LC.t('reel.insp.s.buildCard.14'), 1]].forEach(function (d) {
        var inp = q(d[0]); inp.addEventListener('input', function () { var v = Math.round(Number(inp.value) / d[3]) * d[3]; v = Math.round(v * 100) / 100; editCd(d[2], kid, function (x) { x.style[d[1]] = v; }, d[1]); });
      });
      q('k-box').addEventListener('change', function (e) { var on = e.target.checked; editCd(on ? LC.t('reel.insp.s.buildCard.15') : LC.t('reel.insp.s.buildCard.16'), kid, function (x) { x.style.box = on; }); });
      q('k-c2on').addEventListener('change', function (e) { var on = e.target.checked; editCd(on ? LC.t('reel.insp.s.buildCard.17') : LC.t('reel.insp.s.buildCard.18'), kid, function (x) { x.style.color2 = on ? (x.style.color2 || '#EE5418') : ''; }); });
      segWire(refs.kshadow, function (v) { editCd(LC.t('reel.insp.s.buildCard.19'), kid, function (x) { x.style.shadow = v; }); });
      }
      segWire(refs.kfxin, function (v) { var nm = (CARD_FX.find(function (f) { return f[0] === v; }) || [0, v])[1]; editCd(LC.t('reel.insp.c.buildCard.02', { nm: nm + '' }), kid, function (x) { x.fx.in = v; }); });
      segWire(refs.kfxout, function (v) { editCd(v === 'none' ? LC.t('reel.insp.s.buildCard.21') : LC.t('reel.insp.s.buildCard.20'), kid, function (x) { x.fx.out = v; }); });
      if (refs.ksense) refs.ksense.addEventListener('click', function () {   /* cardb2：看畫面挑位置＋淺深配色（store.cardSense；一個復原點） */
        var c0 = cd(kid); if (!c0 || !store.cardSense) return; refs.ksense.disabled = true;
        var done = function (r) { refs.ksense.disabled = false; if (!r) { if (store.toast) store.toast(K.senseFail); return; } editCd(K.undoSense, kid, function (x) { if (r.x != null) { x.x = r.x; x.y = r.y; } if (r.palette) x.palette = r.palette.slice(); }); };
        store.cardSense([c0]).then(function (a) { done(a && a[0]); }, function () { done(null); }); });
      if (refs.kfxloop) segWire(refs.kfxloop, function (v) { editCd(K.undoLoop, kid, function (x) { if (v === 'none') delete x.fx.loop; else x.fx.loop = v; }); });
      kfWire('card');
      q('k-remove').addEventListener('click', function () { store.delCards(mIds('card') || [kid]); });
      if (q('k-capback')) q('k-capback').addEventListener('click', function () { if (store.capFromCard) store.capFromCard(mIds('card') || [kid]); });   /* flow88 B：三條刪除路共用 store.delCards */
      q('k-back').addEventListener('click', function () { store.select(null); var vs = window.REEL && window.REEL.vlayState && window.REEL.vlayState(); if (vs && vs.on && vs.ai && window.REEL.vlayTab) window.REEL.vlayTab('card'); });   /* audit88 A2：直式版面返回＝回字卡庫（新增模式） */
      { var vs2 = window.REEL && window.REEL.vlayState && window.REEL.vlayState(), sc = el.querySelectorAll('section.kpg')[1]; if (vs2 && vs2.on && vs2.ai && sc && window.REEL.vlayTab) { var h3 = sc.querySelector('h3'); if (h3 && !h3.querySelector('[data-k="k-restyle"]')) { h3.insertAdjacentHTML('beforeend', ' ' + ib('restyle', 'refresh', 'k-restyle', 'sm')); h3.querySelector('[data-k="k-restyle"]').addEventListener('click', function () { window.REEL.vlayTab('card'); }); } } }   /* audit88 A2：換樣式＝切到字卡庫（顯示「正在改…」） */   /* flow88 B：◀ 回清單＝取消選取（單選、多選 selX 都清；空白字卡由 render 的 cardAsk 刪） */
      var M = mIds('card'); if (M) {   /* fix87：多選＝只留樣式與特效（文字、位置、關鍵影格各張不同，要單選才改） */
        mHead(MX_TX.card.replace('{n}', M.length)); refs.knm = null; refs.kpos = null; var secs = el.querySelectorAll('section.kpg'); [0, 3, 4].forEach(function (i) { if (secs[i]) secs[i].hidden = true; });
        var rb = q('k-remove'); rb.title = rb.ariaLabel = MX_TX.delCard.replace('{n}', M.length); var hs = document.createElement('div'); hs.className = 'hint'; hs.style.margin = '0 0 8px'; hs.textContent = MX_TX.cardHint; if (secs[1]) secs[1].insertBefore(hs, secs[1].firstChild.nextSibling);
      }
    }
    /* ---------- cardb1：v2 字卡的文字版面（一次調一個文字層：字體、字重、對齊、字距、行高） ---------- */
    var TY_IC = { left: '<path d="M2.5 3.5h11M2.5 6.5h7M2.5 9.5h11M2.5 12.5h7"/>', center: '<path d="M2.5 3.5h11M4.5 6.5h7M2.5 9.5h11M4.5 12.5h7"/>', right: '<path d="M2.5 3.5h11M6.5 6.5h7M2.5 9.5h11M6.5 12.5h7"/>' };
    function TY_W() { return [LC.t('reel.insp.typo.w100'), LC.t('reel.insp.typo.w200'), LC.t('reel.insp.typo.w300'), LC.t('reel.insp.typo.w400'), LC.t('reel.insp.typo.w500'), LC.t('reel.insp.typo.w600'), LC.t('reel.insp.typo.w700'), LC.t('reel.insp.typo.w800'), LC.t('reel.insp.typo.w900')]; }
    var TYSEL = {};   /* 面板重畫後記得剛才在調哪一層（字卡 id → 層 id） */
    function typoLayers(c) { return (c.layers || []).filter(function (L) { return L.type === 'text' && L.on !== false; }); }
    function typoLayer(c) { var Ls = typoLayers(c), id = refs.ktyLayer && refs.ktyLayer.value; return Ls.filter(function (L) { return L.id === id; })[0] || Ls[0]; }
    function typoHtml(c) {
      var Ls = typoLayers(c); if (!Ls.length) return ''; var names = {}; V2.fields(c).forEach(function (d) { names[d.key] = d.label; });
      var al = ['left', 'center', 'right'].map(function (v) { return [v, SVG0.replace('<svg ', '<svg width="16" height="16" ') + TY_IC[v] + '</svg>']; });
      var seg = segH('ktyAlign', al, LC.t('reel.insp.typo.align')); ['left', 'center', 'right'].forEach(function (v) { var t = esc(LC.t('reel.insp.typo.' + v)); seg = seg.replace('data-v="' + v + '"', 'data-v="' + v + '" title="' + t + '" aria-label="' + t + '"'); });
      return '<div class="kty"><div class="r2"><span class="lab">' + esc(LC.t('reel.insp.typo.layer')) + '</span><select data-r="ktyLayer" aria-label="' + esc(LC.t('reel.insp.typo.layer')) + '">' + Ls.map(function (L) { return '<option value="' + esc(L.id) + '"' + (TYSEL[c.id] === L.id ? ' selected' : '') + '>' + esc(names[L.field] || L.field) + '</option>'; }).join('') + '</select></div>' +
        '<div class="r2"><span class="lab">' + CARD_TX.font + '</span><div class="fpick" data-r="ktyFont"></div></div>' +
        '<div class="r2"><span class="lab">' + esc(LC.t('reel.insp.typo.weight')) + '</span><select data-r="ktyW" aria-label="' + esc(LC.t('reel.insp.typo.weight')) + '"></select></div>' +
        '<div class="r2"><span class="lab">' + esc(LC.t('reel.insp.typo.align')) + '</span>' + seg + '</div>' +
        '<div class="r2"><span class="lab">' + esc(LC.t('reel.insp.typo.track')) + '</span><input type="number" data-r="ktyTrack" min="-40" max="200" step="1" aria-label="' + esc(LC.t('reel.insp.typo.track')) + '"></div>' +
        '<div class="r2" title="' + esc(LC.t('reel.insp.typo.lhTip')) + '"><span class="lab">' + esc(LC.t('reel.insp.typo.lh')) + '</span><input type="number" data-r="ktyLh" min="0.8" max="3" step="0.05" aria-label="' + esc(LC.t('reel.insp.typo.lh')) + '"></div></div>';
    }
    function typoEdit(kid, fn, mk) {   /* 只改目前選的那一層；多選＝同 id 的層一起改 */
      var c = cd(kid), L = c && typoLayer(c); if (!L) return; var id = L.id;
      editCd(LC.t('reel.insp.typo.undo'), kid, function (x) { if (!isV2(x)) return; x.layers = x.layers.map(function (q) { return q.id === id && q.type === 'text' ? Object.assign({}, q) : q; }); var q = x.layers.filter(function (q) { return q.id === id && q.type === 'text'; })[0]; if (q) fn(q, x); x.text = V2.text(x); }, mk && 'ty' + mk + id);
    }
    function typoWire(kid) {
      if (!refs.ktyLayer) return;
      refs.ktyLayer.addEventListener('change', function () { TYSEL[kid] = refs.ktyLayer.value; var c = cd(kid); if (c) typoFill(c); });
      fontPick(refs.ktyFont, function (fid) { typoEdit(kid, function (L) { L.font = fid; var e = fid && window.TLSHARED.fontEntry(fid); if (L.wght && e && !e.wght) delete L.wght; }); }, { card: true });
      refs.ktyW.addEventListener('change', function () { var v = +refs.ktyW.value; typoEdit(kid, function (L) { if (v) L.wght = v; else delete L.wght; }); });
      segWire(refs.ktyAlign, function (v) { typoEdit(kid, function (L, x) { window.CardRender.setAlign(x, L.id, v); }); });
      refs.ktyTrack.addEventListener('input', function () { var v = Number(refs.ktyTrack.value); if (refs.ktyTrack.value !== '' && isFinite(v)) typoEdit(kid, function (L) { L.track = clamp(v, -40, 200); }, 'tr'); });
      refs.ktyLh.addEventListener('input', function () { var v = Number(refs.ktyLh.value); if (v >= 0.8 && v <= 3) typoEdit(kid, function (L) { L.lh = v; }, 'lh'); });
      [refs.ktyLayer, refs.ktyW, refs.ktyTrack, refs.ktyLh].forEach(function (n) { n.addEventListener('keydown', function (e) { e.stopPropagation(); }); });
    }
    function typoFill(c) {
      if (!refs.ktyLayer) return; var L = typoLayer(c); if (!L) return; var T = window.TLSHARED, e = L.font && T.fontEntry(L.font), range = e ? e.wght : (L.font ? null : [100, 400, 900]);
      if (refs.ktyFont._set) refs.ktyFont._set(L.font || '');
      var opts = [['', LC.t(range ? 'reel.insp.typo.wDef' : 'reel.insp.typo.wFixed')]]; if (range) for (var w = 100; w <= 900; w += 100) if (w >= range[0] && w <= range[2]) opts.push([String(w), w + ' ' + TY_W()[w / 100 - 1]]);
      if (range && L.wght && !opts.some(function (o) { return o[0] === String(L.wght); })) opts.push([String(L.wght), String(L.wght)]);
      var h = opts.map(function (o) { return '<option value="' + o[0] + '">' + esc(o[1]) + '</option>'; }).join(''); if (refs.ktyW._h !== h) { refs.ktyW.innerHTML = h; refs.ktyW._h = h; }
      refs.ktyW.value = range && L.wght ? String(L.wght) : ''; refs.ktyW.disabled = !range; refs.ktyW.title = range ? '' : LC.t('reel.insp.typo.wTip');
      var inStack = c.stack && (c.stack.items || []).indexOf(L.id) >= 0; segSet(refs.ktyAlign, (inStack ? c.stack.align : L.align) || 'center');
      if (document.activeElement !== refs.ktyTrack) setVal(refs.ktyTrack, Math.round((+L.track || 0) * 10) / 10);
      if (document.activeElement !== refs.ktyLh) setVal(refs.ktyLh, +L.lh || 1.25);
    }
    /* 字體下拉（自製清單：每項用該字體本身顯示；捲進畫面才 FontFace 載入，不一次讀 34 套）；第一項＝系統預設（粗體） */
    function fontPick(box, onPick, po) {   /* po.card＝v2 字卡（多可調粗細的字型）；下載制、還沒下載的字型列在後面帶下載圖示，選了就下載 */
      var T = window.TLSHARED, F = (T && (po && po.card ? T.cardFonts() : T.fonts(false))) || [], MS = (T && T.fontsMissing && T.fontsMissing()) || [];
      var SYSF = IS_MAC ? '"PingFang TC",sans-serif' : '"Microsoft JhengHei",sans-serif';
      box.innerHTML = '<button type="button" class="btn fbtn" aria-haspopup="listbox" aria-expanded="false" aria-label="' + LC.t('reel.x.insp.111') + '"><span></span>' + SVG0.replace('<svg ', '<svg width="16" height="16" ') + '<path d="M4 6l4 4 4-4"/></svg></button><div class="flist" role="listbox" aria-label="' + LC.t('reel.x.insp.111') + '" hidden></div>';
      var btn = box.firstChild, list = box.lastChild, io = null;
      var opts = [{ id: '', name: LC.t('reel.insp.s.fontPick.01'), cat: LC.t('reel.insp.s.fontPick.02') }].concat(F).concat(MS.map(function (m) { return { id: m.id, name: m.name, cat: m.mb + ' MB', miss: true }; })).concat([{ id: FONT_ADD, name: FA_TX.add, cat: '' }]);
      list.innerHTML = opts.map(function (f) { return '<div class="fo" role="option" tabindex="-1" data-f="' + esc(f.id) + '" style="font-family:' + (f.id ? T.fontFamily(f.id, SYSF) : SYSF).replace(/"/g, '&quot;') + ';font-weight:' + (f.id ? 400 : 700) + '">' + esc(f.name) + '<small>' + (f.miss ? SVG0.replace('<svg ', '<svg width="14" height="14" style="vertical-align:-2px;margin-right:3px" ') + '<path d="M8 2.5v8M4.5 7.5L8 11l3.5-3.5M3 13.5h10"/></svg>' : '') + esc(f.cat || '') + '</small>' + (f.user ? '<button type="button" class="fdel" data-fdel="' + esc(f.id) + '" tabindex="-1" title="' + esc(fat('del', { name: f.name })) + '" aria-label="' + esc(fat('del', { name: f.name })) + '">' + SVG0.replace('<svg ', '<svg width="12" height="12" ') + '<path d="M4 4l8 8M12 4l-8 8"/></svg></button>' : '') + '</div>'; }).join('');
      function close(focus) { list.hidden = true; btn.setAttribute('aria-expanded', 'false'); if (io) { io.disconnect(); io = null; } document.removeEventListener('mousedown', out, true); if (focus) btn.focus(); }
      function out(e) { if (!box.contains(e.target)) close(false); }
      function open() {
        list.hidden = false; btn.setAttribute('aria-expanded', 'true'); document.addEventListener('mousedown', out, true);
        if (window.IntersectionObserver) { io = new IntersectionObserver(function (es) { es.forEach(function (e) { if (e.isIntersecting && e.target.dataset.f && !(T.fontMissing && T.fontMissing(e.target.dataset.f))) T.fontEnsure(e.target.dataset.f);   /* 還沒下載的字型：只列名字，捲到不跳下載提示 */ }); }, { root: list }); list.querySelectorAll('.fo').forEach(function (o) { io.observe(o); }); }
        var cur = list.querySelector('[aria-selected=true]') || list.firstChild; cur.scrollIntoView({ block: 'nearest' }); cur.focus();
      }
      btn.addEventListener('click', function () { if (list.hidden) open(); else close(true); });
      function delAt(fid) { close(true); fontDelFlow(fid, function () { key = null; render(); }); }
      list.addEventListener('contextmenu', function (e) { var o = e.target.closest('.fo'); var en = o && window.TLSHARED.fontEntry(o.dataset.f); if (!en || !en.user) return; e.preventDefault(); delAt(o.dataset.f); });   /* 右鍵使用者字體＝刪除 */
      list.addEventListener('click', function (e) { var xd = e.target.closest('[data-fdel]'); if (xd) { e.stopPropagation(); delAt(xd.getAttribute('data-fdel')); return; } var o = e.target.closest('.fo'); if (!o) return; close(true); if (o.dataset.f === FONT_ADD) { fontAddFlow(function (fid) { onPick(fid); key = null; render(); }); return; } if (T.fontMissing && T.fontMissing(o.dataset.f) && store.fontGet) store.fontGet(o.dataset.f).then(function (ok) { if (ok) { key = null; render(); } }); else if (o.dataset.f) T.fontEnsure(o.dataset.f); onPick(o.dataset.f); });
      list.addEventListener('keydown', function (e) {
        var os = Array.prototype.slice.call(list.querySelectorAll('.fo')), i = os.indexOf(document.activeElement);
        if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); var n = os[Math.max(0, Math.min(os.length - 1, i + (e.key === 'ArrowDown' ? 1 : -1)))]; if (n) n.focus(); }
        else if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); if (i >= 0) os[i].click(); }
        else if (e.key === 'Escape' || e.key === 'Tab') { e.preventDefault(); close(true); }
        e.stopPropagation();
      });
      box._set = function (fid) {
        var e = fid && T.fontEntry(fid); if (e) T.fontEnsure(fid); var mi = !e && fid && T.fontMissing && T.fontMissing(fid);
        var sp = btn.firstChild; sp.textContent = e ? e.name : mi ? mi.name + ' ↓' : LC.t('reel.insp.s._set.01'); sp.style.fontFamily = e ? T.fontFamily(fid, SYSF) : SYSF; sp.style.fontWeight = e ? 400 : 700;
        list.querySelectorAll('.fo').forEach(function (o) { o.setAttribute('aria-selected', String(o.dataset.f === (e || mi ? fid : ''))); });
      };
    }
    function fillCard() {
      var c = cd((store.sel || {}).id), M = mIds('card'); if (!c || (!refs.kpos && !M)) return; var st = c.style || {}, fx = c.fx || {};
      function q(k) { return el.querySelector('[data-k="' + k + '"]'); }
      if (refs.knm) refs.knm.textContent = String(c.text || '').split('\n')[0];
      var cbk = el.querySelector('[data-k="k-capback"]'); if (cbk) cbk.hidden = !(store.capLinked && (M || [c.id]).some(function (i) { return store.capLinked(i); }));   /* reelcard */
      if (refs.kpos) refs.kpos.textContent = num(c.start_s, 0).toFixed(1) + 's – ' + (num(c.start_s, 0) + num(c.dur, 3)).toFixed(1) + 's';
      if (isV2(c) && refs.kpal) { fillCard2(c, M); return; }
      if (M) {   /* fix87：多選＝樣式／特效每一列比對，不一樣就標「各段不同」（值照主選取顯示） */
        var L0 = M.map(cd).filter(Boolean), dif = function (g) { var a = JSON.stringify(g(c)); return L0.some(function (x) { return JSON.stringify(g(x)) !== a; }); }, S = function (k, d) { return function (x) { var v = (x.style || {})[k]; return v == null ? d : v; }; }, F = function (k) { return function (x) { return (x.fx || {})[k] || 'none'; }; };
        var row = function (k) { var n = el.querySelector('[data-k="' + k + '"]') || el.querySelector('[data-cp="' + k + '"]'); return n && (n.closest('.prr') || n.closest('.r2') || n.closest('label')); };
        mDiff(refs.kfont && refs.kfont.closest('.r2'), dif(S('font', ''))); mDiff(row('k-color'), dif(S('color', '#FFFFFF'))); mDiff(row('k-bw'), dif(S('bw', 0))); mDiff(row('k-bc'), dif(S('bc', '#1A1A1A')));
        mDiff(row('k-size'), dif(S('size', 96))); mDiff(row('k-op'), dif(function (x) { return x.opacity == null ? 1 : x.opacity; })); mDiff(row('k-box'), dif(S('box', false))); mDiff(row('k-boxc'), dif(S('box_color', '#000000')));
        mDiff(row('k-boxa'), dif(S('box_alpha', 0.6))); mDiff(row('k-rad'), dif(S('radius', 16))); mDiff(refs.kshadow && refs.kshadow.closest('.r2'), dif(S('shadow', 'soft'))); mDiff(row('k-c2on'), dif(function (x) { return !!(x.style || {}).color2; }));
        mDiff(refs.kfxin && refs.kfxin.closest('.r2'), dif(F('in'))); mDiff(refs.kfxout && refs.kfxout.closest('.r2'), dif(F('out')));
      }
      if (document.activeElement !== q('k-text')) setVal(q('k-text'), c.text || ''); if (refs.kfont._set) refs.kfont._set(st.font || '');
      { var u9 = store.kfTc(c.id), cx9 = KFN.value('card', c, 'x', u9), cy9 = KFN.value('card', c, 'y', u9); refs.kpos9.querySelectorAll('[data-x]').forEach(function (b) { b.setAttribute('aria-checked', String(Math.abs(Number(b.getAttribute('data-x')) - cx9) < 1 && Math.abs(Number(b.getAttribute('data-y')) - cy9) < 1)); }); }
      { var u = store.kfTc(c.id); setVal(q('k-size'), Math.round(KFN.has(c, 'size') ? KFN.value('card', c, 'size', u) : num(st.size, 96))); setVal(q('k-rot'), Math.round(KFN.has(c, 'rot') ? KFN.value('card', c, 'rot', u) : num(c.rot, 0)));
        setVal(q('k-x'), Math.round(KFN.value('card', c, 'x', u))); setVal(q('k-y'), Math.round(KFN.value('card', c, 'y', u))); setVal(q('k-op'), Math.round(KFN.value('card', c, 'opacity', u) * 100) / 100);
        var ca = el.querySelector('[data-prall="card"]'); if (ca) ca.classList.toggle('off', num(c.x, CV().cx) === CV().cx && num(c.y, CV().cy0) === CV().cy0 && c.opacity == null && !c.rot && !KFN.has(c, 'x') && !KFN.has(c, 'y') && !KFN.has(c, 'opacity') && !KFN.has(c, 'rot')); }
      [['k-color', st.color || '#FFFFFF'], ['k-bc', st.bc || '#1A1A1A'], ['k-boxc', st.box_color || '#000000'], ['k-c2', st.color2 || '#EE5418']].forEach(function (d) {
        if (refs[d[0]] && refs[d[0]]._set) refs[d[0]]._set(String(d[1]));
      });
      setVal(q('k-bw'), num(st.bw, 0));
      q('k-box').checked = !!st.box; refs.kboxrow.hidden = !st.box;
      setVal(q('k-boxa'), num(st.box_alpha, 0.6));
      setVal(q('k-rad'), num(st.radius, 16));
      segSet(refs.kshadow, st.shadow || 'soft');
      q('k-c2on').checked = !!st.color2; refs.kc2row.hidden = !st.color2;
      segSet(refs.kfxin, fx.in || 'none'); segSet(refs.kfxout, fx.out || 'none'); if (refs.kfxloop) segSet(refs.kfxloop, fx.loop || 'none');
      var fe = st.font && window.TLSHARED && window.TLSHARED.fontEntry(st.font);
      tv('text', '', false, String(c.text || '').split('\n')[0].slice(0, 20));
      tv('style', fe ? fe.name : '', !!fe, fe ? fe.name : LC.t('reel.insp.s.fontPick.01'));
      var fxn = (CARD_FX.find(function (f) { return f[0] === (fx.in || 'none'); }) || [0, ''])[1];
      tv('fx', (fx.in || 'none') !== 'none' ? fxn : LC.t('reel.insp.s.prStory.14'), (fx.in || 'none') !== 'none' || fx.out === 'fade', fxn + (fx.out === 'fade' ? LC.t('reel.insp.s.fillCard.01') : ''));
    }

    function fillCard2(c, M) {   /* card87：v2 字卡面板（欄位、配色、大小＋共用的特效／位置／關鍵影格） */
      var fx = c.fx || {}, f = c.fields || {}; function q(k) { return el.querySelector('[data-k="' + k + '"]'); }
      if (refs.knm) refs.knm.textContent = String(c.text || '').slice(0, 24);
      if (refs.kpos) refs.kpos.textContent = num(c.start_s, 0).toFixed(1) + 's – ' + (num(c.start_s, 0) + num(c.dur, 3)).toFixed(1) + 's';
      V2.fields(c).forEach(function (d) { var ta = q('kf2-' + d.key); if (!ta) return; var v = String(f[d.key] == null ? '' : f[d.key]); if (document.activeElement !== ta) setVal(ta, v);
        var n = refs['kf2n-' + d.key], len = Array.from(ta.value.replace(/\n/g, '')).length; if (n) { n.textContent = ' ' + len + '/' + d.max; n.classList.toggle('over', len > d.max); n.title = len > d.max ? txc('over', { max: d.max }) : ''; } });
      var T0 = window.CardRender.tpl(c.tpl), pals = (T0 && T0.palettes) || [], P = c.palette || [], same = function (a) { return a && a.length && a.slice(0, P.length).every(function (x, i) { return String(x).toUpperCase() === String(P[i] || '').toUpperCase(); }); };
      refs.kpal.querySelectorAll('[data-pal]').forEach(function (b) { var i = b.getAttribute('data-pal'); b.setAttribute('aria-checked', String(!!same(i === 'b' ? window.CardRender.brand() : pals[+i]))); });
      for (var j = 0; j < 4; j++) if (refs['k-slot' + j] && refs['k-slot' + j]._set) refs['k-slot' + j]._set(String(P[j] || ''));
      typoFill(c);
      var u = store.kfTc(c.id); setVal(q('k-size'), Math.round(KFN.has(c, 'size') ? KFN.value('card', c, 'size', u) : num((c.style || {}).size, 100))); setVal(q('k-rot'), Math.round(KFN.has(c, 'rot') ? KFN.value('card', c, 'rot', u) : num(c.rot, 0)));
      setVal(q('k-x'), Math.round(KFN.value('card', c, 'x', u))); setVal(q('k-y'), Math.round(KFN.value('card', c, 'y', u))); setVal(q('k-op'), Math.round(KFN.value('card', c, 'opacity', u) * 100) / 100);
      { var cx9 = KFN.value('card', c, 'x', u), cy9 = KFN.value('card', c, 'y', u); refs.kpos9.querySelectorAll('[data-x]').forEach(function (b) { b.setAttribute('aria-checked', String(Math.abs(Number(b.getAttribute('data-x')) - cx9) < 1 && Math.abs(Number(b.getAttribute('data-y')) - cy9) < 1)); }); }
      var ca = el.querySelector('[data-prall="card"]'); if (ca) ca.classList.toggle('off', num(c.x, CV().cx) === CV().cx && num(c.y, CV().cy0) === CV().cy0 && c.opacity == null && !c.rot && !KFN.has(c, 'x') && !KFN.has(c, 'y') && !KFN.has(c, 'opacity') && !KFN.has(c, 'rot'));
      if (M) { var L0 = M.map(cd).filter(Boolean), dif = function (g) { var a = JSON.stringify(g(c)); return L0.some(function (x) { return JSON.stringify(g(x)) !== a; }); };
        mDiff(refs.kpal.closest('.r2'), dif(function (x) { return x.palette || null; })); mDiff(refs.kfxin && refs.kfxin.closest('.r2'), dif(function (x) { return (x.fx || {}).in || 'none'; })); mDiff(refs.kfxout && refs.kfxout.closest('.r2'), dif(function (x) { return (x.fx || {}).out || 'none'; })); }
      segSet(refs.kfxin, fx.in || 'none'); segSet(refs.kfxout, fx.out || 'none'); if (refs.kfxloop) segSet(refs.kfxloop, fx.loop || 'none');
      var tn = T0 ? window.CardRender.str(T0.name_key) : '';
      tv('text', '', false, String(c.text || '').slice(0, 20)); tv('style', tn, !!tn, tn || LC.t('reel.insp.s.buildStory.03'));
      var fxn = (CARD_FX.find(function (g) { return g[0] === (fx.in || 'none'); }) || [0, ''])[1];
      tv('fx', (fx.in || 'none') !== 'none' ? fxn : LC.t('reel.insp.s.prStory.14'), (fx.in || 'none') !== 'none' || fx.out === 'fade', fxn + (fx.out === 'fade' ? LC.t('reel.insp.s.fillCard.01') : ''));
    }

    /* ── 左欄「字幕」面板（kacha-43 第②批）：全域字幕設定＋產生語音字幕，原本在右欄「整支影片」分頁；shell.js 掛載時呼叫 ReelInspector.mountCaptions(#rDrCap) ── */
    var capBox = null, CR = {};
    /* 字幕樣式預覽格（kacha-49，CapCut 式）：[名稱, preset（core/caption_styles.json）, 內建字體 id（''＝系統預設）]；用內建字體真的畫；這台沒有那套字體的格子不出現 */
    var CAP_COMBOS = [[LC.t('reel.insp.s.capPresetOpts.01'), 'clean', ''], [LC.t('reel.insp.s.fontPick.02'), 'bold', 'noto-sans-tc'], [LC.t('reel.insp.s.mount.67'), 'yellow', 'gensekigothic2-tw-b'], [LC.t('reel.insp.s.mount.68'), 'box', 'noto-sans-tc'], [LC.t('reel.insp.s.mount.69'), 'thin', 'lxgw-neo-xihei'], [LC.t('reel.insp.s.mount.70'), 'variety', 'chiron-hei-hk-h'],
      [LC.t('reel.insp.s.mount.71'), 'bold', 'gensenrounded2-tw-h'], [LC.t('reel.insp.s.mount.72'), 'clean', 'jasonhandwriting3'], [LC.t('reel.insp.s.mount.73'), 'clean', 'lxgw-wenkai-tc-bold'], [LC.t('reel.insp.s.mount.74'), 'clean', 'genryumin2-tw-h'], [LC.t('reel.insp.s.mount.75'), 'yellow', 'cubic-11'], [LC.t('reel.insp.s.mount.76'), 'bold', 'huninn']];
    var SYSF = IS_MAC ? '"PingFang TC",sans-serif' : '"Microsoft JhengHei",sans-serif';
    function capCombos() { var TS = window.TLSHARED; return CAP_COMBOS.filter(function (c) { return !c[2] || (TS && TS.fontEntry(c[2])); }); }
    function capCellCss(pk, fid) {
      var TS = window.TLSHARED, Tb = TS && TS.capStyles(), P = (Tb && Tb.presets[pk]) || {}, rgb = function (a, d) { a = Array.isArray(a) ? a : d; return 'rgb(' + a.join(',') + ')'; };
      if (fid && TS) TS.fontEnsure(fid);
      var sw = Math.max(0, Math.round(num(P.stroke, 0) * 22 / Math.max(40, num(P.fs, 64))));   /* 預覽字 22px：描邊依字級等比例 */
      var css = 'font-family:' + (fid && TS ? TS.fontFamily(fid, SYSF) : SYSF) + ';font-weight:' + (fid ? 400 : P.bold ? 800 : 600) + ';color:' + rgb(P.fill, [255, 255, 255]) + ';';
      if (sw) css += '-webkit-text-stroke:' + sw + 'px ' + rgb(P.stroke_fill, [0, 0, 0]) + ';paint-order:stroke fill;';
      if (P.box) css += 'background:rgba(0,0,0,.72);padding:1px 6px;border-radius:3px;';
      if (P.variety) css += 'text-shadow:2px 3px 0 ' + rgb(P.stroke_fill, [58, 34, 22]) + ';transform:skewX(-' + Math.round(num(P.shear, 0.14) * 45) + 'deg);';
      else if (!P.box) css += 'text-shadow:0 1px 3px rgba(0,0,0,.8);';
      return css.replace(/"/g, '&quot;');
    }
    function mountCaptions(box) {
      if (!box) return; capBox = box; CR = {};
      var capHelpT = tx('capHelp', { mod: MOD }), H = PR.svg(PR.ICON.help);
      var h = '<div class="captabs" role="tablist" aria-label="' + TX.capTabAria + '"><button type="button" class="captab" role="tab" data-k="captab-cap" data-tab="cap" aria-selected="true" id="' + id + 'tabc" aria-controls="' + id + 'pgc" title="' + TX.capTabCapTip + '">' + TX.capTabCap + '</button><button type="button" class="captab" role="tab" data-k="captab-sty" data-tab="sty" aria-selected="false" id="' + id + 'tabs" aria-controls="' + id + 'pgs" title="' + TX.capStyBtnTip + '" tabindex="-1">' + TX.capStyBtn + '</button>' +
        '<span class="qm" tabindex="0" role="note" aria-label="' + TX.capHelpAria + LC.t('reel.x.insp.126') + esc(capHelpT) + '">' + H + '<span class="qm-t" role="tooltip">' + esc(capHelpT) + '</span></span></div>' +
        '<div class="cappg" role="tabpanel" id="' + id + 'pgc" aria-labelledby="' + id + 'tabc" data-r="pgcap">' +
        '<label class="chk sw" style="margin-top:2px"><input type="checkbox" role="switch" data-k="s-cen"><span>' + LC.t('reel.x.insp.112') + '</span></label>' +
        '<div class="r2" data-adv="1"><span class="lab">' + LC.t('reel.x.insp.113') + '</span>' + segH('ssrc', [['manual', TX.capSrcManual], ['auto', TX.capSrcAuto], ['both', TX.capSrcBoth]], TX.capSrcAria).replace(/data-v="(manual|auto|both)"/g, function (m, v) { return m + ' title="' + TX['capSrc' + v.charAt(0).toUpperCase() + v.slice(1) + 'Tip'] + '"'; }) + '</div>' +
        '<section aria-labelledby="' + id + 's9"><h3 id="' + id + 's9">' + LC.t('reel.x.insp.114') + '<span class="sp"></span><span class="lab" style="font-weight:400" data-r="capst" aria-live="polite"></span></h3><div class="ccdoc" data-r="caplist"></div></section>' +
        '<div class="capgen"><button type="button" class="btn pri" data-k="cap-talk" hidden title="' + esc(LC.t('reel.cap.fromTalkTip')) + '">' + esc(LC.t('reel.cap.fromTalk')) + '</button><button type="button" class="btn pri" data-k="asr-all" title="' + IN_TX.asrAllTip + '">' + IN_TX.asrAll + '</button></div></div>' +
        '<div class="cappg" role="tabpanel" id="' + id + 'pgs" aria-labelledby="' + id + 'tabs" data-r="pgsty" hidden>' +
        '<div class="capsty" id="' + id + 'capsty" data-r="capsty">' +
        '<div class="sub3" title="' + TX.capStyleTip + '">' + LC.t('reel.x.insp.115') + '</div><div data-r="cappanel"></div>' +
        capFontSel('sfont', LC.t('reel.insp.s.mountCaptions.01'), false).replace('<div class="r2">', '<div class="r2" data-adv="1">') +
        '<div class="r2"><span class="lab">' + LC.t('reel.x.insp.051') + '</span>' + segH('spos2', [['under', LC.t('reel.insp.s.mountCaptions.02')], ['bottom', LC.t('reel.insp.s.mount.61')], ['center', LC.t('reel.insp.s.mountCaptions.03')], ['top', LC.t('reel.insp.s.mount.55')]].filter(function (o) { return !(CV().land && o[0] === 'under'); }), LC.t('reel.insp.s.mountCaptions.04')) + '</div>' +
        '<div class="hint" data-r="poswarn" role="status"></div>' +
        '<div class="r3"><span class="lab">' + LC.t('reel.x.insp.116') + '</span><input type="range" data-k="ssize" min="0.6" max="1.6" step="0.1" aria-label="' + LC.t('reel.x.insp.117') + '"><span class="unit" data-r="ssizev"></span><span></span></div>' +
        '<div class="r2"><span class="lab">' + LC.t('reel.x.insp.118') + '</span><div class="cpk" data-r="scolor"></div></div>' +
        '<div class="r3"><span class="lab">' + TX.capBw + '</span><input type="range" data-k="sbw" min="0" max="20" step="1" aria-label="' + TX.capBwAria + '"><span class="unit" data-r="sbwv"></span>' + ib('sbwdef', 'reset', 'sbw-def', 'xs2', '', TX.capBwDefTip, TX.capBwDef) + '</div>' +
        '<div class="r2"><span class="lab">' + TX.capBc + '</span><div class="cpk" data-r="sbc"></div></div></div></div>';
      box.innerHTML = '<div class="ri ri-cap" role="region" aria-label="' + LC.t('reel.x.insp.114') + '">' + h + '</div>';
      var root = box.firstChild; root.querySelectorAll('[data-r]').forEach(function (n) { CR[n.getAttribute('data-r')] = n; });
      root.addEventListener('keydown', function (e) { var t = e.target; if ((e.key === ' ' || e.key === 'Enter') && !e.metaKey && !e.ctrlKey && !e.altKey && t && (t.tagName === 'BUTTON' || (t.tagName === 'INPUT' && t.type === 'checkbox'))) e.stopPropagation(); });
      function q(k) { return root.querySelector('[data-k="' + k + '"]'); }
      function set(patch, label) { store.setSettings(patch, label); }
      q('s-cen').addEventListener('change', function (e) { set({ captions: { enabled: e.target.checked } }, LC.t('reel.insp.s.runAsr.07')); });
      q('asr-all').addEventListener('click', function () { runAsr(null, q('asr-all')); });
      q('cap-talk').addEventListener('click', function () { runFromTalk(q('cap-talk')); });   /* H3：訪談交出去的正片才有；有它＝它是主按鈕（訪談字幕校對過），語音辨識退成一般鈕 */
      Promise.resolve().then(function () { return store.call('family_captions', { info: true }); }).then(function (j) { if (!j || !j.can || !q('cap-talk')) return; q('cap-talk').hidden = false; q('asr-all').classList.remove('pri'); }, function () {});
      segWire(CR.ssrc, function (v) { set({ captions: { source: v } }, LC.t('reel.insp.s.runAsr.06')); });
      /* A5 L2：樣式格＝provider（共用庫頭 ReelLibHead.panel：搜尋＋收藏｜最近｜全部、星、空狀態）；套用＝全域字幕樣式（片段自己的 caption_style 監視器忽略，所以不做逐段套用） */
      function capCur() { var S0 = store.settings ? store.settings() : {}, c0 = S0.captions || {}, st0 = c0.style || {}; return { pk: st0.preset || 'clean', fk: st0.font && window.TLSHARED && window.TLSHARED.fontEntry(st0.font) ? st0.font : '', off: c0.enabled === false }; }
      /* G5b：「我的」字幕樣式＝把目前全域字幕樣式（preset／字體／位置／大小／顏色／描邊）存進使用者設定 S.presets.cap（跨專案）；套用＝整組寫回全域樣式 */
      var CAP_KEYS = ['preset', 'font', 'pos', 'size', 'color', 'bw', 'bc'];
      function capSnap() { var st = (((store.settings ? store.settings() : {}).captions || {}).style) || {}, o = {}; CAP_KEYS.forEach(function (k) { if (st[k] != null && st[k] !== '') o[k] = st[k]; }); if (!o.preset) o.preset = 'clean'; return o; }
      function capNorm(o) { o = o || {}; return [o.preset || 'clean', o.font || '', o.pos || 'under', o.size != null ? +o.size : 1, o.color || '', o.bw == null ? '' : +o.bw, o.bc || ''].join('|'); }
      function capSave() {
        var pm = window.ReelLibHead.pm, name = pm.nextName('cap', 'reel.shell.cap.mineName');
        Promise.resolve(pm.save('cap', name, capSnap())).then(function (j) { toast0(j ? LC.t('reel.shell.lib.saved', { name: name }) : LC.t('reel.shell.lib.saveErr')); if (j) capRender(); });
      }
      function toast0(t) { if (store.toast) store.toast(t); }
      var CAP_PROV = {
        kind: 'cap', cats: function () { return [['builtin', LC.t('reel.shell.lib.builtin')], ['mine', LC.t('reel.shell.lib.mine')]]; }, redraw: function () { capRender(); }, ph: window.ReelLibHead.TX.search.replace('{what}', window.ReelLibHead.TX.capWhat), tip: TX.capStyleTip,
        items: function () {
          var pm = window.ReelLibHead.pm; if (!pm.loaded('cap')) pm.load('cap', capRender);
          var out = capCombos().map(function (c, i) { return { key: 'b:' + c[1] + '/' + c[2], name: c[0], cat: 'builtin', kw: c[1], c: c, i: i }; });
          pm.list('cap').forEach(function (x, j) { var d = x.data || {}, fid = d.font && window.TLSHARED && window.TLSHARED.fontEntry(d.font) ? d.font : ''; out.push({ key: 'u:' + x.id, name: x.name, cat: 'mine', id: x.id, mine: d, c: [x.name, d.preset || 'clean', fid], i: 100 + j }); });
          return out;
        },
        mineOf: function (it) { return !!it.mine; },
        applied: function (it) { var cu = capCur(); if (it.mine) return capNorm(it.mine) === capNorm(capSnap()); return !it.mine && it.c[1] === cu.pk && it.c[2] === cu.fk; },
        tile: function (it, ix, on) { var c = it.c; return '<button type="button" class="fc" role="radio" aria-checked="' + on + '"' + (!it.mine && it.i >= 6 ? ' data-adv="1"' : '') + ix + (capCur().off ? ' disabled' : '') + ' data-k="capst-' + (it.mine ? 'u' + it.id : it.i) + '" data-cp="' + c[1] + '" data-cf="' + esc(c[2]) + '" title="' + esc(c[0]) + '"><span class="s" style="' + capCellCss(c[1], c[2]) + '">' + esc(window.ReelLibHead.TX.capSample) + '</span><em>' + esc(c[0]) + '</em></button>'; },
        apply: function (key, it) {
          var cu = capCur(); if (cu.off) return false;
          if (it.mine) { var d = it.mine, st = {}; CAP_KEYS.forEach(function (k) { st[k] = d[k] != null && d[k] !== '' ? d[k] : null; }); st.preset = d.preset || 'clean'; st.font = it.c[2]; set({ captions: { style: st } }, LC.t('reel.insp.c.mountCaptions.01', { title: it.name + '' })); if (st.font) window.TLSHARED.fontEnsure(st.font); return true; }
          set({ captions: { style: { preset: it.c[1], font: it.c[2] } } }, LC.t('reel.insp.c.mountCaptions.01', { title: it.c[0] + '' })); if (it.c[2]) window.TLSHARED.fontEnsure(it.c[2]); return true;
        },
        head: function () { return '<div class="capsv"><button type="button" class="btn ic" data-k="capsave" title="' + esc(LC.t('reel.shell.cap.saveTip')) + '" aria-label="' + esc(LC.t('reel.shell.cap.saveTip')) + '">' + window.ReelLibHead.ico('save') + '</button></div>'; },
        sections: function (vis, ctx) { return [{ items: vis, open: '<div class="capg" role="radiogroup" aria-label="' + esc(TX.capStyleAria) + '" data-r="capgrid">', empty: ctx.tab === 'mine' && !ctx.q ? '<div class="lh-empty">' + esc(LC.t('reel.shell.cap.emptyMine')) + '</div>' : window.ReelLibHead.empty('cap') }]; },
        bind: function (body) { var sv = body.querySelector('[data-k="capsave"]'); if (sv) sv.onclick = capSave; window.ReelLibHead.pm.bind(body, 'cap', capRender); }
      };
      function capRender() { window.ReelLibHead.panel(CR.cappanel, CAP_PROV); CR.capgrid = CR.cappanel.querySelector('[data-r="capgrid"]'); }
      capRender();
      var sfDel = q('sfont-del'); if (sfDel) sfDel.addEventListener('click', function () { var cur = (((store.settings ? store.settings() : {}).captions || {}).style || {}).font; fontDelFlow(cur, function () { mountCaptions(capBox); }); });   /* fx2：目前選的是使用者字體才出現 */
      if (CR.sfont) CR.sfont.addEventListener('change', function () { var v = CR.sfont.value; if (v === FONT_ADD) { var S0 = ((store.settings ? store.settings() : {}).captions || {}).style || {}; capFontSet(CR.sfont, S0.font, ''); fontAddFlow(function (fid) { set({ captions: { style: { font: fid } } }, LC.t('reel.insp.s.mountCaptions.01')); mountCaptions(capBox); }); return; } set({ captions: { style: { font: v } } }, LC.t('reel.insp.s.mountCaptions.01')); if (v) window.TLSHARED.fontEnsure(v); });
      segWire(CR.spos2, function (v) { set({ captions: { style: { pos: v } } }, LC.t('reel.insp.s.mountCaptions.04')); });
      var sz = q('ssize'); sz.addEventListener('input', function () { CR.ssizev.textContent = Number(sz.value).toFixed(1) + '×'; });
      sz.addEventListener('change', function () { set({ captions: { style: { size: Math.round(Number(sz.value) * 10) / 10 } } }, LC.t('reel.insp.s.mountCaptions.05')); });
      function capTab(t, keep) {   /* flow88 A：兩個頁籤（字幕｜樣式設定），記住上次停的（reel.capTab，try/catch） */
        t = t === 'sty' ? 'sty' : 'cap'; CR.pgcap.hidden = t !== 'cap'; CR.pgsty.hidden = t !== 'sty';
        root.querySelectorAll('.captab').forEach(function (b) { var on = b.getAttribute('data-tab') === t; b.setAttribute('aria-selected', String(on)); b.tabIndex = on ? 0 : -1; });
        if (!keep) try { localStorage.setItem('reel.capTab', t); } catch (e) {}
      }
      root.querySelector('.captabs').addEventListener('click', function (e) { var b = e.target.closest('.captab'); if (b) capTab(b.getAttribute('data-tab')); });
      root.querySelector('.captabs').addEventListener('keydown', function (e) { var b = e.target.closest('.captab'); if (!b || (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight')) return; var o = root.querySelector('.captab[data-tab="' + (b.getAttribute('data-tab') === 'cap' ? 'sty' : 'cap') + '"]'); capTab(o.getAttribute('data-tab')); o.focus(); e.preventDefault(); e.stopPropagation(); });
      var capTab0 = 'cap'; try { capTab0 = localStorage.getItem('reel.capTab') || 'cap'; } catch (e) {} capTab(capTab0, true);
      var bw = q('sbw'); bw.addEventListener('input', function () { CR.sbwv.textContent = bw.value + ' px'; });
      bw.addEventListener('change', function () { set({ captions: { style: { bw: Number(bw.value) } } }, TX.capBwUndo); });
      q('sbw-def').addEventListener('click', function () { set({ captions: { style: { bw: null } } }, TX.capBwUndo); });
      var capBcT = 0; colorPick(CR.sbc, TX.capBc, function (v, live) { clearTimeout(capBcT); var go = function () { set({ captions: { style: { bc: v || null } } }, TX.capBcUndo); }; if (live) capBcT = setTimeout(go, 120); else go(); }, { def: TX.capByStyle });
      var capColT = 0; colorPick(CR.scolor, LC.t('reel.insp.s.mountCaptions.06'), function (v, live) { clearTimeout(capColT); var go = function () { set({ captions: { style: { color: v } } }, v ? LC.t('reel.insp.s.mountCaptions.06') : LC.t('reel.insp.s.go.01')); }; if (live) capColT = setTimeout(go, 120); else go(); }, { def: LC.t('reel.insp.s.mountCaptions.07') });   /* 拖色盤時 120ms 存一次（設定檔寫入） */
      wireCapList(root);
      fillCap(true);
    }
    /* 逐句清單（原本在片段右欄「文字」卡片，kacha-49 搬來）：每段一塊＝手打字幕＋語音字幕逐句 */
    var capDirty = {};
    function capFlash(t) { if (!CR.capst) return; CR.capst.textContent = t; if (t === LC.t('reel.insp.s.saveEd.03')) setTimeout(function () { if (CR.capst && CR.capst.textContent === LC.t('reel.insp.s.saveEd.03')) CR.capst.textContent = ''; }, 1600); }
    /* W6（list #6）：逐段小輸入框改成「組織稿」整篇編輯（一行＝一句字幕；按鍵＝tlshared.js lineEdKey，跟訪談逐字稿改字共用）。
       行：.ed[data-m]＝這段的手打字幕 caption；.ed[data-ca=j]＝語音字幕 captions_auto[j]（Enter 斷開＝時間照字數比例分、Backspace 合併、清空＝刪） */
    function capEyeBtn(k, hidden, cls, attr) {   /* 隱藏／取消隱藏（icon＝現在的狀態：眼睛劃掉＝已隱藏） */
      var lab = LC.t(hidden ? 'reel.cap.unhide' : 'reel.cap.hide'), tip = LC.t('reel.x.insp.133', { lab: lab, key: (window.EDITKEYS ? window.EDITKEYS.label('shift+e', /Mac/.test(navigator.platform)) : '⇧E') });
      return '<button type="button" class="btn ic ' + cls + '" data-k="' + k + '"' + (attr || '') + ' data-on="' + (hidden ? 1 : 0) + '" title="' + esc(tip) + '" aria-label="' + esc(lab) + '">' + window.ReelIcon(hidden ? 'eyeoff' : 'eye') + '</button>';
    }
    function capCardBtn(c, j) {   /* reelcard：清單每句的〔轉成字卡〕／〔轉回字幕〕（滑過那一列才出現；已轉的一直顯示） */
      var b = !!c.card, lab = LC.t(b ? 'reel.capcard.backAct' : 'reel.capcard.to'), tip = lab + LC.t('reel.x.insp.126') + LC.t(b ? 'reel.capcard.backTip' : 'reel.capcard.toTip');
      return '<button type="button" class="btn ic xs2 caeye" data-k="' + (b ? 'cafrom' : 'catocard') + '" data-j="' + j + '" title="' + esc(tip) + '" aria-label="' + esc(lab) + '">' + window.ReelIcon(b ? 'capback' : 'capcard') + '</button>';
    }
    function wireCapList(root) {
      var L = CR.caplist, TS = window.TLSHARED;
      function sidOf(n) { var b = n.closest('[data-sid]'); return b ? b.getAttribute('data-sid') : null; }
      function sidV(v) { var it = story().find(function (x) { return String(x.id) === v; }); return it ? it.id : null; }
      function txt(ed) { return (ed._o || '').indexOf('\n') >= 0 ? ed.textContent.replace(/[ \t]*\n\s*/g, '\n').replace(/^\n+|\n+$/g, '') : ed.textContent.replace(/\s*\n\s*/g, ''); }   /* 就地編輯打的換行（Shift+Enter）在清單改字時保留 */
      function eds() { return [].slice.call(L.querySelectorAll('.ed')); }
      function clipT(sid) { var st = story(), lay = store.layoutOf ? store.layoutOf(st) : null, i = st.findIndex(function (x) { return x.id === sid; }); return i >= 0 && lay && lay[i] ? lay[i].t : 0; }
      function saveEd(ed) {   /* 離開一行：有改才寫（一行一個復原點） */
        if (ed._busy || !ed.isConnected) return false; var sid = sidV(sidOf(ed)), it = item(sid), v = txt(ed); if (!it || v === ed._o) return false;
        if (ed.hasAttribute('data-m')) { editItem(LC.t('reel.insp.s.saveEd.01'), sid, function (x) { x.caption = v; }); }
        else { var j = Number(ed.getAttribute('data-ca')); if (!it.captions_auto || !it.captions_auto[j]) return false;
          if (!v) { ed._busy = true; editItem(LC.t('reel.insp.s.saveEd.02'), sid, function (x) { x.captions_auto.splice(j, 1); if (!x.captions_auto.length) delete x.captions_auto; }); capFlash(LC.t('reel.insp.s.saveEd.03')); fillCapList(true); return true; }
          editItem(LC.t('reel.insp.s.saveEd.01'), sid, function (x) { x.captions_auto[j].text = v; }); }
        ed._o = v; ed.classList.add('saved'); capFlash(LC.t('reel.insp.s.saveEd.03')); return true;
      }
      function split(ed, at) {
        var sid = sidV(sidOf(ed)), it = item(sid), j = Number(ed.getAttribute('data-ca')), c = it && it.captions_auto && it.captions_auto[j], v = txt(ed);
        if (!c || at == null || at <= 0 || at >= v.length) { if (store.toast) store.toast(LC.t('reel.insp.s.split.01')); return; }
        var t = r3(num(c.t0, 0) + (num(c.t1, 0) - num(c.t0, 0)) * at / v.length); ed._busy = true;
        editItem(LC.t('reel.insp.s.split.02'), sid, function (x) { var h = Object.assign(c.hide ? { hide: true } : {}, c.card ? { card: c.card } : {}, c.card && c.card_dt ? { card_dt: c.card_dt } : {}); x.captions_auto.splice(j, 1, Object.assign({ t0: c.t0, t1: t, text: v.slice(0, at) }, h), Object.assign({ t0: t, t1: c.t1, text: v.slice(at) }, h)); });
        capFlash(LC.t('reel.insp.s.saveEd.03')); fillCapList(true, { sid: sid, ca: j + 1, off: 0 });
      }
      function join(ed) {
        var sid = sidV(sidOf(ed)), it = item(sid), j = Number(ed.getAttribute('data-ca')), A = it && it.captions_auto; if (!A || !(j > 0) || !A[j - 1] || !A[j]) return;
        var pe = ed.closest('.ccl').querySelector('.ed[data-ca="' + (j - 1) + '"]'), pv = pe ? txt(pe) : A[j - 1].text, cv = txt(ed); ed._busy = true; if (pe) pe._busy = true;
        editItem(LC.t('reel.insp.s.join.01'), sid, function (x) { x.captions_auto.splice(j - 1, 2, Object.assign({ t0: A[j - 1].t0, t1: A[j].t1, text: pv + cv }, A[j - 1].hide && A[j].hide ? { hide: true } : {}, (function (q) { return q ? Object.assign({ card: q.card }, q.card_dt ? { card_dt: q.card_dt } : {}) : {}; })(A[j - 1].card ? A[j - 1] : A[j].card ? A[j] : null))); });
        capFlash(LC.t('reel.insp.s.saveEd.03')); fillCapList(true, { sid: sid, ca: j - 1, off: pv.length });
      }
      L.addEventListener('keydown', function (e) {
        var t = e.target;
        if (t.classList && t.classList.contains('ed')) { var auto = t.hasAttribute('data-ca'); TS.lineEdKey(e, t, { all: eds, split: auto ? split : null, join: auto && Number(t.getAttribute('data-ca')) > 0 ? join : null }); }
        if (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable) e.stopPropagation();
      });
      L.addEventListener('input', function (e) { if (e.target.classList && e.target.classList.contains('ed')) { e.target.classList.remove('saved'); capDirty[sidOf(e.target)] = 1; capFlash(LC.t('reel.insp.s.wireCapList.01')); } });
      L.addEventListener('focusout', function (e) { var t = e.target; if (t.classList && t.classList.contains('ed')) { saveEd(t); delete capDirty[sidOf(t)]; if (!L.contains(e.relatedTarget)) setTimeout(function () { if (!L.contains(document.activeElement)) fillCapList(); }, 0); } });
      L.addEventListener('focusin', function (e) {   /* 點一行＝播放頭跳到那句（訪談逐字稿同） */
        var t = e.target; if (!t.classList || !t.classList.contains('ed') || L._noSeek) return; var sid = sidV(sidOf(t)), it = item(sid); if (!it) return; var a = clipT(sid);
        if (t.hasAttribute('data-ca')) { var c = (it.captions_auto || [])[Number(t.getAttribute('data-ca'))]; if (c) a += Math.max(0, (num(c.t0, 0) - num(it.in_s, 0)) / num(it.speed, 1)); }
        if (store.setTime) store.setTime(r3(a + 0.001));
      });
      L.addEventListener('click', function (e) {
        var b = e.target.closest('button,[data-pick]'); if (!b) return; var sid = sidV(sidOf(b)); if (sid == null) return; var it = item(sid);
        if (b.hasAttribute('data-pick')) { store.select('story', sid); return; }
        var k = b.getAttribute('data-k');
        if (k === 'caadd' && it) {
          var l = it.captions_auto || [], a0 = l.length ? num(l[l.length - 1].t1, it.in_s) : num(it.in_s, 0), a1 = Math.min(num(it.out_s, a0 + 2), a0 + 2);
          if (a1 - a0 < 0.2) { if (store.toast) store.toast(LC.t('reel.insp.s.wireCapList.02')); return; }
          editItem(LC.t('reel.insp.s.wireCapList.03'), sid, function (x) { x.captions_auto = (x.captions_auto || []).concat([{ t0: r3(a0), t1: r3(a1), text: '' }]); });
          fillCapList(true, { sid: sid, ca: l.length, off: 0 });
        } else if (k === 'asr') runAsr([sid], b);
        else if (k === 'catocard' || k === 'cafrom') { if (store.run) store.run(k === 'catocard' ? 'cap.toCard' : 'cap.fromCard', [{ id: sid, k: Number(b.getAttribute('data-j')) }]); fillCapList(true); }
        else if (k === 'cahide') { if (store.run) store.run('cap.hide', [{ id: sid, k: Number(b.getAttribute('data-j')) }]); fillCapList(true); }
        else if (b.hasAttribute('data-fill') && it) { var v = b.getAttribute('data-fill'); editItem(LC.t('reel.insp.s.saveEd.01'), sid, function (x) { x.caption = v; }); capFlash(LC.t('reel.insp.s.saveEd.03')); }
      });
    }
    function fillCapList(force, focus) {
      var L = CR.caplist; if (!L) return; var st = story();
      if (!st.length) { L.innerHTML = '<div class="hint" style="padding:4px 8px">' + LC.t('reel.x.insp.119') + '</div>'; return; }
      var gs = (store.settings ? store.settings() : {}).captions || {}, selId = (store.sel || {}).kind === 'story' ? store.sel.id : null, src = gs.source || 'manual';
      var sig = JSON.stringify([st.map(function (x) { return [x.id, x.media, x.in_s, x.out_s, x.speed, x.caption, x.captions_auto]; }), selId, src, gs.enabled]);
      if (!force && (L._sig === sig || L.contains(document.activeElement))) return; L._sig = sig;
      var t = 0, lay = store.layoutOf ? store.layoutOf(st) : null, dimM = src === 'auto', dimA = src === 'manual';
      L.innerHTML = st.map(function (it, i) {
        var m = media(it.media) || {}, a = lay && lay[i] ? num(lay[i].t, t) : t, d = Math.max(0, (num(it.out_s, 0) - num(it.in_s, 0)) / num(it.speed, 1)); t = a + d;
        var ca = it.captions_auto || [], sp2 = speechFor(m, it), sid = esc(String(it.id));
        return '<div class="ccl' + (it.id === selId ? ' on' : '') + '" data-sid="' + sid + '"><div class="cch"><span data-pick="1" title="' + LC.t('reel.x.insp.120') + '">' + (i + 1) + '. ' + esc(baseName(m.rel) || it.media) + '</span><span class="tc">' + mmss(a) + '–' + mmss(a + d) + '</span>' +
          (sp2 && !it.caption ? '' + ib('fill', 'speech', 'fill', 'xs2', ' data-fill="' + esc(sp2) + '"') + '' : '') +
          '' + ib('asr', 'asr', 'asr', 'xs2', asrBusy ? ' disabled' : '') + ib('caadd', 'plus', 'caadd', 'xs2') + '</div>' +
          '<div class="cln m' + (dimM ? ' dim' : '') + '"><span class="cn" title="' + TX.capHandTip + '" aria-label="' + TX.capHandTip + '">' + svgI('pencil') + '</span><span class="ed" contenteditable="plaintext-only" spellcheck="false" data-m="1" data-ph="' + LC.t('reel.x.insp.121') + '" role="textbox" aria-label="' + LC.t('reel.x.insp.122', { i: (i + 1) + '' }) + '">' + esc(it.caption || '') + '</span></div>' +
          ca.map(function (c, j) { return '<div class="cln' + (dimA ? ' dim' : '') + (c.hide || c.card ? ' hid' : '') + (c.card ? ' cardl' : '') + '"><span class="cn">' + mmss(a + Math.max(0, (num(c.t0, 0) - num(it.in_s, 0)) / num(it.speed, 1))) + '</span><span class="ed" contenteditable="plaintext-only" spellcheck="false" data-ca="' + j + '" data-ph="' + LC.t('reel.x.insp.123') + '" role="textbox" aria-label="' + LC.t('reel.x.insp.124', { i: (i + 1) + '', j: (j + 1) + '' }) + '">' + esc(c.text) + '</span>' + capEyeBtn('cahide', c.hide, 'xs2 caeye', ' data-j="' + j + '"') + capCardBtn(c, j) + '</div>'; }).join('') + '</div>';
      }).join('') + (gs.enabled === false ? '<div class="hint" style="padding:4px 8px">' + LC.t('reel.x.insp.125') + '</div>' : dimA && st.some(function (x) { return (x.captions_auto || []).length; }) ? '<div class="hint" style="padding:4px 8px">' + TX.capAsrOnly + '</div>' : dimM && st.some(function (x) { return x.caption; }) ? '<div class="hint" style="padding:4px 8px">' + TX.capManOnly + '</div>' : '');
      L.querySelectorAll('.ed').forEach(function (e) { e._o = e.textContent; });
      if (focus) { var ed = L.querySelector('.ccl[data-sid="' + esc(String(focus.sid)) + '"] .ed[data-ca="' + focus.ca + '"]'); if (ed) window.TLSHARED.edPut(ed, focus.off || 0); }
    }
    function fillCap(force) {
      if (!capBox || !CR.ssrc || !CR.ssrc.isConnected) return; var root = capBox.firstChild;
      function cq(k) { return root.querySelector('[data-k="' + k + '"]'); }
      var S = store.settings ? store.settings() : { captions: { style: {} } }, c = S.captions || {}, cs = c.style || {};
      cq('s-cen').checked = c.enabled !== false; segSet(CR.ssrc, c.source || 'manual'); segSet(CR.spos2, CV().land && (cs.pos || 'under') === 'under' ? 'bottom' : cs.pos || 'under'); capFontSet(CR.sfont, cs.font, ''); { var fdb = cq('sfont-del'), fe0 = cs.font && window.TLSHARED && window.TLSHARED.fontEntry(cs.font); if (fdb) fdb.hidden = !(fe0 && fe0.user); }
      var pk = cs.preset || 'clean', fk = cs.font && window.TLSHARED && window.TLSHARED.fontEntry(cs.font) ? cs.font : '';
      capBox.querySelectorAll('[data-r="capgrid"] [data-cp]').forEach(function (b) { b.setAttribute('aria-checked', String(b.getAttribute('data-cp') === pk && b.getAttribute('data-cf') === fk)); b.disabled = c.enabled === false; });
      if (CR.scolor && CR.scolor._set && !CR.scolor._drag) CR.scolor._set(cs.color || '');
      if (CR.sbc && CR.sbc._set && !CR.sbc._drag) CR.sbc._set(cs.bc || '');
      { var Pk = (window.TLSHARED && window.TLSHARED.capStyles() || { presets: {} }).presets[cs.preset || 'clean'] || {}, bwv = cs.bw != null && isFinite(+cs.bw) ? +cs.bw : num(Pk.stroke, 0), bwi = cq('sbw'); if (force || document.activeElement !== bwi) bwi.value = bwv; CR.sbwv.textContent = (cs.bw != null ? bwi.value + ' px' : TX.capByStyleN.replace('{n}', bwv)); cq('sbw-def').hidden = cs.bw == null; bwi.disabled = c.enabled === false; }
      var sz = cq('ssize'); if (force || document.activeElement !== sz) sz.value = cs.size || 1; CR.ssizev.textContent = Number(sz.value).toFixed(1) + '×';
      CR.ssrc.querySelectorAll('button').forEach(function (b) { b.disabled = c.enabled === false; }); CR.spos2.querySelectorAll('button').forEach(function (b) { b.disabled = c.enabled === false; }); sz.disabled = c.enabled === false;
      CR.poswarn.textContent = !CV().land && (cs.pos || 'bottom') === 'bottom' ? LC.t('reel.insp.s.fillCap.01') : '';
      fillCapList();
    }
    ['story', 'select'].forEach(function (e) { store.on(e, function () { fillCap(); }); });
    ['settings', 'data'].forEach(function (e) { store.on(e, function () { fillCap(); }); });
    window.ReelInspector.mountCaptions = mountCaptions;
    /* 給外框與測試：openTile(kind, name)＝下次（或現在）選到這類東西時打開哪一格；name null＝回格子 */
    window.ReelInspector.focusCardText = function () { [30, 150, 400].forEach(function (ms) { setTimeout(function () { var t = el.querySelector('[data-k="k-text"],[data-k^="kf2-"]'); if (t && document.activeElement !== t) { t.focus(); t.select(); } }, ms); }); };   /* 右欄可能在選取後再重建一次：多試幾次 */   /* W3：自訂字卡加入後直接打字 */
    window.ReelInspector.openAll = function (n) { return setAct(n); };   /* eqsel D：左欄調色抽屜勾「全部片段」→ 細調＝整支影片那條路（第一段、範圍全部素材） */
    window.ReelInspector.coNaSync = coNaSync;   /* colwin：測試改了 window.__coMonForce 後重套按鈕狀態 */
    window.ReelInspector.setCat = function (c, force) { c = c || null; if (c === CAT && !force) return; CAT = c; key = null; render(); };   /* tb12：直式版面右半那一類（shell.js 呼叫；null＝不過濾） */
    window.ReelInspector.cat = function () { return CAT; };
    window.ReelInspector.openTile = function (kind, name) { if (kind === 'card') cardOpen = name; T.last[kind] = name || null; T.lastAt[kind] = T.kind === kind ? T.cur : '*';
      var C = window.REEL_CATS, c = CAT && C && name !== null ? C.tileCat(kind, name) : null; if (c && store.catTo) store.catTo(c);   /* tb12 墊片：舊格子名＝直式先把右半換到那一類（setCat 重建時照 T.last 打開） */
      if (T.kind === kind && el.querySelector('[data-r="tilebox"]')) showTile(name || null, false); };
    /* 給監視器構圖墊：放開寫入時，「全部素材」開著就在同一個復原點裡一起改全部（kacha-49，作者 2026-11-16） */
    window.ReelInspector.scopeSpread = function (st, src, name, b4) { if (T.all && T.kind === 'story' && T.open === name && src) spread(st, src, name, b4 ? diffF(b4, snapF(src, name)) : undefined); };
    window.ReelInspector.scopeSnap = function (src, name) { return T.all && T.kind === 'story' && T.open === name && src ? snapF(src, name) : null; };   /* 監視器拖框：改之前先拍這格欄位，scopeSpread 只帶有變的（逐值） */
    window.ReelInspector.home = function () { Object.keys(T.last).forEach(function (k) { T.last[k] = null; }); if (T.kind && el.querySelector('[data-r="tilebox"]') && T.open) showTile(null, false); };   /* fx2 #14：從別的分頁點回「屬性」＝回格子首頁 */
    window.ReelInspector._cvReset = function () { window.TLSHARED.COPAGE.logMatReset(); };   /* intcol 後快取搬進 COPAGE */   /* winred 測試用：曲線庫被別的路徑（測試直接呼叫後端、AI）改過＝清掉比對快取（UI 存曲線本來就會清） */
    window.ReelInspector.tileState = function () { return { kind: T.kind, open: T.open, all: T.all }; };

    store.on('skin', function () { if ((store.sel || {}).kind === 'story' && key && key !== 'none') fill(); });   /* 磨皮 BETA：臉部分析／shader 狀態變了 */
    ['select', 'story', 'data', 'music', 'voice', 'settings', 'view', 'capsel'].forEach(function (e) { store.on(e, function () { if (e === 'data') key = null; if (e === 'view' && key !== 'none' && key !== 'fmt') return; render(); }); });
    render();
    return { render: render };
  }

  window.ReelInspector = { mount: mount, _tc: tc, _parseTc: parseTc, _clampCrop: clampCrop };
})();
