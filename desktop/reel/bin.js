/* Reels 素材庫（R4）：window.ReelBin = { mount(el, store) }
   專為「素材雜亂」設計：直／橫／方混雜、VFR、旋轉中繼、照片、子資料夾、長短不一。
   - 縮圖格／清單兩種檢視（虛擬清單：只建可見範圍的 DOM，圖片延遲載入）
   - 篩選：方向、有人聲、已用／未用、照片／影片、群組、最低分數；排序：分數、時間、長度、名稱；搜尋：檔名＋VLM 描述＋語音文字
   - 滑過縮圖用 strip（背景產生的橫向縮圖條，約每秒一格、10～120 格，快取在 reel/）掃片；格狀與清單檢視都可以，離開還原
   - 點選＝store.select('media', id)；雙擊＝監視器素材預覽（W6）；Enter／＋＝加到故事尾端；拖曳 dataTransfer 'application/x-reel-media'＝media id
   - 分類（W7，list #9）：頁籤 全部／人物／場景／地點；選了頁籤＝依該類分組顯示，點下方分類＝只顯示那一類；雙擊或右鍵分類＝改名。
     資料＝core/bin_tags.py（reel/bin_tags.json，背景跑，APP.call('reel_bintags')；進度 reel:progress kind 'tags'；臉部偵測做完自動重算）
   - bin 任務（2026-11-18，回饋 #27／#16）：庫頭＝搜尋｜格清單｜⋯（篩選、排序、顯示收進彈出層，等寬分段鈕）｜加入素材｜依▾（分類方式）｜〔AI分類〕；
     寬 ≥440px（直式版面右上）收成一列。分頁列＝收藏｜最近｜全部｜該維度各分類（B-2）。格子常駐只留縮圖・長度・已用・收藏・檔名，其他滑過 0.5 秒出資訊卡。
     AI 分類＝bin_tags.json 的 custom（AI 用 bin_tags.py --custom 寫回，main.js 輪詢推 reel:progress {kind:'tags', state:'custom'}）；收藏／最近＝main.js lib_get／lib_set（使用者設定，跨專案）。
   - 模組內鍵（焦點在素材庫時）：↑↓←→ 移動選取、Enter 加到故事、/ 跳到搜尋、Esc 清搜尋 */
(function () {
  'use strict';
  const DND = 'application/x-reel-media';
  const LS = 'reelbin.v1';
  const ORI = { v: LC.t('reel.bin.s.top.01'), h: LC.t('reel.bin.s.top.02'), sq: LC.t('reel.bin.s.top.03') };
  const ORI_T = { v: LC.t('reel.bin.s.top.04'), h: LC.t('reel.bin.s.top.05'), sq: LC.t('reel.bin.s.top.06') };
  /* 字串表（rules 19：介面文字集中在這裡；鍵＝用途；按鈕 ≤6 字、不加括號；組句用 {佔位符}） */
  const TX = {
    aria: LC.t('reel.bin.tx.aria'),
    q: LC.t('reel.bin.tx.q'),                     /* 搜尋框提示（數量放這裡，直式版面沒有面板標題） */
    qAria: LC.t('reel.bin.tx.qAria'),
    by: LC.t('reel.bin.tx.by'), dimTip: LC.t('reel.bin.tx.dimTip'), none: LC.t('reel.bin.tx.none'),
    gKind: LC.t('reel.bin.tx.gKind'), gUsed: LC.t('reel.bin.tx.gUsed'), gDate: LC.t('reel.bin.tx.gDate'), gOri: LC.t('reel.bin.tx.gOri'), gFolder: LC.t('reel.bin.tx.gFolder'), gDevice: LC.t('reel.bin.tx.gDevice'), secCat: LC.t('reel.bin.tx.secCat'),
    treeTip: LC.t('reel.bin.tx.treeTip'), treeRoot: LC.t('reel.bin.tx.treeRoot'), treeFold: LC.t('reel.bin.tx.treeFold'),
    gImage: LC.t('reel.bin.tx.gImage'), devNone: LC.t('reel.bin.tx.devNone'), devBusy: LC.t('reel.bin.tx.devBusy'), fold: LC.t('reel.bin.tx.fold'),
    grid: LC.t('reel.bin.tx.grid'), list: LC.t('reel.bin.tx.list'), more: LC.t('reel.bin.tx.more'), add: LC.t('reel.bin.tx.add'),
    openDir: LC.t('reel.bin.tx.openDir'), openFile: LC.t('reel.bin.tx.openFile'),
    openDirTip: LC.t('reel.bin.tx.openDirTip'),
    openFileTip: LC.t('reel.bin.tx.openFileTip'),
    ai: LC.t('reel.bin.tx.ai'),                              /* ≤6 字 */
    aiTip: LC.t('reel.bin.tx.aiTip'),
    aiOff: LC.t('reel.bin.tx.aiOff'),
    tabsAria: LC.t('reel.bin.tx.tabsAria'), fav: LC.t('reel.bin.tx.fav'), recent: LC.t('reel.bin.tx.recent'), all: LC.t('reel.bin.tx.all'),
    favTip: LC.t('reel.bin.tx.favTip'), recentTip: LC.t('reel.bin.tx.recentTip'),
    secAi: LC.t('reel.bin.tx.secAi'),
    dimPerson: LC.t('reel.bin.tx.dimPerson'), dimScene: LC.t('reel.bin.tx.dimScene'), dimPlace: LC.t('reel.bin.tx.dimPlace'),
    hintPerson: LC.t('reel.bin.tx.hintPerson'), hintScene: LC.t('reel.bin.tx.hintScene'), hintPlace: LC.t('reel.bin.tx.hintPlace'), hintN: LC.t('reel.bin.tx.hintN'),
    filt: LC.t('reel.bin.tx.filt'), ori: LC.t('reel.bin.tx.ori'), usedL: LC.t('reel.bin.tx.usedL'), unused: LC.t('reel.bin.tx.unused'), used: LC.t('reel.bin.tx.used'), kindL: LC.t('reel.bin.tx.kindL'), video: LC.t('reel.bin.tx.video'), photo: LC.t('reel.bin.tx.photo'),
    voiceL: LC.t('reel.bin.tx.voiceL'), voiceOnly: LC.t('reel.bin.tx.voiceOnly'), groupL: LC.t('reel.bin.tx.groupL'), allGroups: LC.t('reel.bin.tx.allGroups'), minL: LC.t('reel.bin.tx.minL'), minTip: LC.t('reel.bin.tx.minTip'),
    sortT: LC.t('reel.bin.tx.sortT'), sortL: LC.t('reel.bin.tx.sortL'), sTime: LC.t('reel.bin.tx.sTime'), sScore: LC.t('reel.bin.tx.sScore'), sDur: LC.t('reel.bin.tx.sDur'), sName: LC.t('reel.bin.tx.sName'), dirL: LC.t('reel.bin.tx.dirL'),
    dirTxt: { score: [LC.t('reel.bin.tx.dirTxt.score.0'), LC.t('reel.bin.tx.dirTxt.score.1')], time: [LC.t('reel.bin.tx.dirTxt.time.0'), LC.t('reel.bin.tx.dirTxt.time.1')], dur: [LC.t('reel.bin.tx.dirTxt.dur.0'), LC.t('reel.bin.tx.dirTxt.dur.1')], name: ['A→Z', 'Z→A'] },
    showT: LC.t('reel.bin.tx.showT'), sizeL: LC.t('reel.bin.tx.sizeL'), clear: LC.t('reel.bin.tx.clear'),
    count: LC.t('reel.bin.tx.count'), gn: LC.t('reel.bin.tx.gn'),
    tagBusy: LC.t('reel.bin.tx.tagBusy'), tagProg: LC.t('reel.bin.tx.tagProg'), tagErr: LC.t('reel.bin.tx.tagErr'), tagErrTip: LC.t('reel.bin.tx.tagErrTip'), tagNone: LC.t('reel.bin.tx.tagNone'), sceneNeedAi: LC.t('reel.bin.tx.sceneNeedAi'), updated: LC.t('reel.bin.tx.updated'),
    newGroup: LC.t('reel.bin.tx.newGroup'), noTime: LC.t('reel.bin.tx.noTime'), noArea: LC.t('reel.bin.tx.noArea'),
    newBannerA: LC.t('reel.x.bin.001'), newBannerB: LC.t('reel.x.bin.002'),
    star: LC.t('reel.bin.tx.star'), unstar: LC.t('reel.bin.tx.unstar'), plus: LC.t('reel.bin.tx.plus'),
    renameAria: LC.t('reel.bin.tx.renameAria'), renameTip: LC.t('reel.bin.tx.renameTip'), renameFail: LC.t('reel.bin.tx.renameFail'),
    used1: LC.t('reel.bin.tx.used1'), usedN: LC.t('reel.bin.tx.usedN'), photoB: LC.t('reel.bin.tx.photoB'),
    vfr: LC.t('reel.bin.tx.vfr'), rot: LC.t('reel.bin.tx.rot'),
    hcShot: LC.t('reel.bin.tx.hcShot'), hcDevice: LC.t('reel.bin.tx.hcDevice'), hcSpec: LC.t('reel.bin.tx.hcSpec'), hcPlace: LC.t('reel.bin.tx.hcPlace'), hcPeople: LC.t('reel.bin.tx.hcPeople'), hcScene: LC.t('reel.bin.tx.hcScene'), hcScore: LC.t('reel.bin.tx.hcScore'), hcVoice: LC.t('reel.bin.tx.hcVoice'), hcMute: LC.t('reel.bin.tx.hcMute'),
    hcFoot: LC.t('reel.bin.tx.hcFoot'),
    empty: LC.t('reel.bin.tx.empty'), emptyLib: { fav: LC.t('reel.bin.tx.emptyLib.fav'), recent: LC.t('reel.bin.tx.emptyLib.recent') },
    noMedia: LC.t('reel.bin.tx.noMedia'),
    other: LC.t('reel.bin.tx.other'), otherAdd: LC.t('reel.bin.tx.otherAdd'), otherGone: LC.t('reel.bin.tx.otherGone'),
    oriV: LC.t('reel.bin.tx.oriV'), oriH: LC.t('reel.bin.tx.oriH'), oriSq: LC.t('reel.bin.tx.oriSq'), szS: LC.t('reel.bin.tx.szS'), szM: LC.t('reel.bin.tx.szM'), szL: LC.t('reel.bin.tx.szL'), dirUp: LC.t('reel.bin.tx.dirUp'), dirDown: LC.t('reel.bin.tx.dirDown'),   /* icon88：篩選面板分段鈕只留 icon，字進 title＋aria-label */
    adding: LC.t('reel.bin.tx.adding'), addFail: LC.t('reel.bin.tx.addFail'), added: LC.t('reel.bin.tx.added'),
  };
  const fmt = (s, o) => String(s).replace(/\{(\w+)\}/g, (_, k) => (o && o[k] != null ? o[k] : ''));
  /* icon：內嵌 SVG 16px、viewBox 16、stroke 1.6（rules） */
  const svg = (d, cls) => '<svg class="i' + (cls ? ' ' + cls : '') + '" viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">' + d + '</svg>';
  const IC = {
    search: svg('<circle cx="7" cy="7" r="4.5"/><path d="M10.5 10.5 14 14"/>'),
    grid: svg('<rect x="2.5" y="2.5" width="4.5" height="4.5" rx="1"/><rect x="9" y="2.5" width="4.5" height="4.5" rx="1"/><rect x="2.5" y="9" width="4.5" height="4.5" rx="1"/><rect x="9" y="9" width="4.5" height="4.5" rx="1"/>'),
    list: svg('<path d="M5.5 4h8M5.5 8h8M5.5 12h8M2.5 4h.01M2.5 8h.01M2.5 12h.01"/>'),
    more: svg('<path d="M3.5 8h.01M8 8h.01M12.5 8h.01" stroke-width="2.4"/>'),
    imp: svg('<path d="M2.5 5V3.5h4l1.5 1.5h5.5v8h-11z"/><path d="M8 7.5v4M6 9.5h4"/>'),
    spark: svg('<path d="M8 2.5 9.3 6.7 13.5 8 9.3 9.3 8 13.5 6.7 9.3 2.5 8 6.7 6.7z"/>'),
    down: svg('<path d="m4.5 6.5 3.5 3.5 3.5-3.5"/>'),
    bm: svg('<path d="M4.5 2.5h7v11L8 11l-3.5 2.5z"/>'),
    clock: svg('<circle cx="8" cy="8" r="5.5"/><path d="M8 5v3l2 1.5"/>'),
    plus: svg('<path d="M8 3.5v9M3.5 8h9"/>'),
    warn: svg('<path d="M8 2.5 14 13H2z"/><path d="M8 6.5v3M8 11.2v.1"/>'),
    alpha: svg('<rect x="2.5" y="2.5" width="11" height="11" rx="1.3"/><path d="M2.5 8h11M8 2.5v11"/><path d="M2.8 2.8h5v5h-5zM8.2 8.2h5v5h-5z" fill="currentColor" stroke="none" opacity=".55"/>'),   /* alpha1：有透明背景（棋盤格） */
    anim: svg('<circle cx="8" cy="8" r="5.5"/><path d="M6.7 5.8 10.3 8l-3.6 2.2z" fill="currentColor"/>'),   /* alpha1：動態圖（GIF／APNG／動態 WebP） */
    check: svg('<path d="m3.5 8.5 3 3 6-7"/>'),
    all: svg('<path d="M3.5 4h.01M8 4h.01M12.5 4h.01M3.5 8h.01M8 8h.01M12.5 8h.01M3.5 12h.01M8 12h.01M12.5 12h.01" stroke-width="2.4"/>'),
    portrait: svg('<rect x="4.5" y="2" width="7" height="12" rx="1.3"/>'),
    landscape: svg('<rect x="2" y="4.5" width="12" height="7" rx="1.3"/>'),
    square: svg('<rect x="3.5" y="3.5" width="9" height="9" rx="1.3"/>'),
    unused: svg('<circle cx="8" cy="8" r="5.5"/>'),
    used: svg('<circle cx="8" cy="8" r="5.5"/><path d="m5.6 8.2 1.8 1.8 3-3.6"/>'),
    video: svg('<rect x="2" y="4" width="8" height="8" rx="1.3"/><path d="m10 7 4-2v6l-4-2z"/>'),
    photo: svg('<rect x="2" y="3" width="12" height="10" rx="1.3"/><circle cx="5.7" cy="6.5" r="1"/><path d="m2.5 12 3.8-3.5 2.7 2.3 2-1.8 3 3"/>'),
    voice: svg('<rect x="5.8" y="1.8" width="4.4" height="7.6" rx="2.2"/><path d="M3.5 7.6a4.5 4.5 0 009 0M8 12.1v2.1"/>'),
    star: svg('<path d="m8 2.3 1.7 3.5 3.8.5-2.8 2.7.7 3.8L8 11l-3.4 1.8.7-3.8L2.5 6.3l3.8-.5z"/>'),
    dur: svg('<circle cx="8" cy="9" r="5"/><path d="M8 9V6.3M6.5 2h3"/>'),
    az: svg('<path d="M2 12.5 4.5 4l2.5 8.5M3 10h3M9.5 4.5h4l-4 7h4"/>'),
    up: svg('<path d="M8 13V3M4 7l4-4 4 4"/>'),
    dn: svg('<path d="M8 3v10M4 9l4 4 4-4"/>'),
    sizeS: svg('<rect x="5.5" y="5.5" width="5" height="5" rx="1"/>'),
    sizeM: svg('<rect x="4" y="4" width="8" height="8" rx="1.2"/>'),
    sizeL: svg('<rect x="2.5" y="2.5" width="11" height="11" rx="1.3"/>'),
    folder: svg('<path d="M1.8 4.2a1 1 0 0 1 1-1h3.3l1.5 1.6h5.6a1 1 0 0 1 1 1v6.7a1 1 0 0 1-1 1H2.8a1 1 0 0 1-1-1z"/>'),
    tree: svg('<path d="M2 3h4l1 1.2h3.5v2H2z"/><path d="M4 6.2v5.3h3M4 8.7h3"/><rect x="7" y="7.7" width="7" height="2.2" rx=".6"/><rect x="7" y="10.4" width="7" height="2.2" rx=".6"/>'),
    file: svg('<path d="M4 1.8h5l3 3v9.4H4z"/><path d="M9 1.8v3h3"/>'),
    x: svg('<path d="m4 4 8 8M12 4l-8 8"/>'),
  };

  const CSS = `
.rb{display:flex;flex-direction:column;height:100%;min-height:0;min-width:0;background:var(--panel);color:var(--ink);font:13px/1.35 var(--sans,system-ui,sans-serif);outline:none;position:relative}
.rb *{box-sizing:border-box}
.rb svg.i{width:16px;height:16px;flex:none}
/* ---- 庫頭（bin 任務：窄＝兩列、寬 ≥440px＝一列；分頁列 B-2 共用樣式見 shell.js ReelLibHead） ---- */
.rb-bar{flex:none;display:flex;flex-direction:column;gap:6px;padding:8px 8px 0;border-bottom:1px solid var(--line)}
.rb-top{display:flex;flex-wrap:wrap;align-items:center;gap:6px 4px;min-width:0}
.rb-brk{flex-basis:100%;height:0}
.rb.wide .rb-brk{display:none}
.rb-qw{order:1}.rb-vseg{order:2}.rb-fbtn{order:3}.rb-addb{order:4}.rb-brk{order:5}.rb-dimb{order:6}.rb-sp{order:7}.rb-ai{order:8}
.rb.wide .rb-qw{order:1}.rb.wide .rb-dimb{order:2}.rb.wide .rb-vseg{order:3}.rb.wide .rb-fbtn{order:4}.rb.wide .rb-addb{order:5}.rb.wide .rb-sp{order:6}.rb.wide .rb-ai{order:7}
.rb-trow{display:flex;align-items:center;gap:6px;min-width:0;margin:0 -8px 0 0}
.rb-trow .rb-tabs{flex:1;min-width:0;margin-right:0}
.rb-trow .rb-count,.rb-trow .rb-tst{flex:none;padding-right:8px}
.rb-trow .rb-tst{padding-left:0}
.rb-qw{flex:1 1 120px;min-width:0;position:relative;display:flex}
.rb-qw svg{position:absolute;left:8px;top:6px;color:var(--mute);pointer-events:none}
.rb-q{flex:1;min-width:0;height:28px;padding:0 8px 0 29px;border:1px solid var(--line2);border-radius:var(--r,6px);background:var(--field);color:inherit;font:inherit;font-size:12.5px}
.rb-q:focus{outline:2px solid var(--accent);outline-offset:-1px}
.rb-seg{display:inline-flex;border:1px solid var(--line2);border-radius:var(--r,6px);overflow:hidden;flex:none}
.rb-seg button{border:0;border-right:1px solid var(--line2);background:transparent;color:var(--text2);font:inherit;font-size:12px;height:26px;min-width:28px;padding:0 7px;cursor:pointer;white-space:nowrap;display:inline-flex;align-items:center;justify-content:center}
.rb-seg button:last-child{border-right:0}
.rb-seg button[aria-pressed="true"]{background:var(--act-bg);color:var(--act-fg);font-weight:600}
.rb-seg.eq{display:grid;grid-auto-flow:column;grid-auto-columns:1fr}
.rb-seg.eq button{padding:0 4px}
.rb-ib{border:0;border-radius:var(--r,6px);background:transparent;color:var(--text2);height:28px;width:28px;padding:0;cursor:pointer;font:inherit;display:inline-flex;align-items:center;justify-content:center;position:relative;flex:none}
.rb-ib:hover,.rb-ib[aria-expanded="true"]{background:var(--panel2);color:var(--ink)}
.rb-ib .dot{position:absolute;right:3px;top:3px;width:7px;height:7px;border-radius:4px;background:var(--accent)}
.rb-dimb{height:28px;display:inline-flex;align-items:center;gap:4px;padding:0 6px 0 8px;border:1px solid var(--line2);border-radius:var(--r,6px);background:transparent;color:var(--text2);font:inherit;font-size:12.5px;cursor:pointer;white-space:nowrap;flex:none;max-width:150px}
.rb-tree{order:6}.rb.wide .rb-tree{order:2}
.rb-tree[aria-pressed="true"]{background:var(--act-bg);color:var(--act-fg)}
.rb-gh.t{display:flex;align-items:center;gap:0}.rb-gh.t b{overflow:hidden;text-overflow:ellipsis}.rb-gh.t span{flex:none}
.rb-dimb em{font-style:normal;color:var(--mute)}
.rb-dimb b{color:var(--ink);font-weight:600;overflow:hidden;text-overflow:ellipsis}
.rb-dimb svg{width:12px;height:12px}
.rb-sp{flex:1}
.rb-ai{height:28px;display:inline-flex;align-items:center;gap:5px;padding:0 9px;border-radius:var(--r,6px);border:1px solid var(--line2);background:transparent;color:var(--ink);font:inherit;font-size:12.5px;white-space:nowrap;flex:none;cursor:pointer}
.rb-ai svg{color:var(--accent)}
.rb-ai:hover{border-color:var(--accent)}
.rb-ai[aria-disabled="true"]{color:var(--mute);border-style:dashed;cursor:default}
.rb-ai[aria-disabled="true"] svg{color:var(--mute)}
.rb-ai[aria-disabled="true"]:hover{border-color:var(--line2)}
.rb-count{font-size:12px;color:var(--mute);white-space:nowrap}
.rb-count:empty{display:none}
.rb-tst{font-size:11.5px;color:var(--mute);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0;max-width:110px}
.rb-tst:empty{display:none}
.rb-tst.err{color:var(--warn);cursor:pointer}
.rb-clear{border:0;background:none;color:var(--accent);cursor:pointer;font:inherit;font-size:12px;padding:0;display:inline-flex;align-items:center;justify-content:center;min-width:24px;min-height:24px}
/* 分頁列：收藏／最近（icon）｜全部｜各分類；底線文字分頁，跟外層圓角分頁區分層級 */
.rb-tabs{display:flex;gap:2px;overflow-x:auto;overflow-y:hidden;margin:0 -8px;padding:0 8px;scrollbar-width:none}
.rb-tabs::-webkit-scrollbar{display:none}
.rb-tab{flex:none;height:30px;display:inline-flex;align-items:center;gap:5px;padding:0 8px;border:0;border-bottom:2px solid transparent;background:transparent;color:var(--text2);font:inherit;font-size:12.5px;white-space:nowrap;cursor:pointer;max-width:180px}
.rb-tab b{font-weight:inherit;overflow:hidden;text-overflow:ellipsis;min-width:0}
.rb-tab i{font-style:normal;color:var(--mute);font-size:11px}
.rb-tab:hover{color:var(--ink)}
.rb-tab[aria-pressed="true"]{color:var(--act-fg);border-bottom-color:var(--ink);font-weight:600}
.rb-tab.ico{padding:0 7px}
.rb-tab.ai::before{content:"";width:6px;height:6px;border-radius:3px;background:var(--accent);flex:none}
.rb-tab img{width:16px;height:16px;border-radius:8px;object-fit:cover}
.rb-tab input{width:9em;height:22px;border:0;background:var(--field);color:var(--ink);font:inherit;font-size:12px;padding:0 4px;border-radius:4px;outline:none}
.rb-tsep{flex:none;width:1px;height:16px;background:var(--line);margin:7px 3px}
.rb-nb{flex:none;margin:6px 8px 0;border:1px solid var(--line2);border-radius:var(--r,6px);padding:5px 8px;font-size:12px;color:var(--text2);display:flex;align-items:center;gap:6px}
.rb-nb[hidden]{display:none}
.rb-nb b{color:var(--ink);font-weight:600}
.rb-nb button{margin-left:auto;border:0;background:none;color:var(--accent);font:inherit;font-size:12px;cursor:pointer;white-space:nowrap;padding:0}
/* 彈出層（⋯ 篩選排序、依▾、加入素材） */
.rb-pop{position:absolute;z-index:var(--z-popover);overflow-y:auto;background:var(--pop);border:1px solid var(--line2);border-radius:8px;box-shadow:var(--shadow);padding:6px;font-size:12.5px;min-width:200px;max-width:calc(100% - 12px)}
.rb-pop[hidden]{display:none}
.rb-pt{color:var(--mute);font-size:11px;padding:6px 8px 3px}
.rb-pg{display:grid;grid-template-columns:5.5em 1fr;gap:5px 8px;align-items:center;padding:2px 8px 6px}
.rb-pg>span{color:var(--text2);font-size:12px;white-space:nowrap}
.rb-pg select{height:26px;border:1px solid var(--line2);border-radius:var(--r,6px);background:var(--field);color:inherit;font:inherit;font-size:12px;padding:0 4px;min-width:0;width:100%}
.rb-pg input[type=range]{width:100%;accent-color:var(--accent)}
.rb-pg .rb-score{display:flex;align-items:center;gap:6px;min-width:0}
.rb-pg [hidden]{display:none!important}
.rb-pg .rb-score b{font-weight:400;color:var(--text2);min-width:22px;text-align:right;font-size:12px}
.rb-pop hr{border:0;border-top:1px solid var(--line);margin:4px 2px}
.rb-mi{display:flex;align-items:center;gap:8px;width:100%;border:0;background:transparent;color:var(--ink);font:inherit;font-size:12.5px;padding:5px 8px;border-radius:5px;cursor:pointer;text-align:left;white-space:nowrap}
.rb-mi:hover,.rb-mi:focus-visible{background:var(--panel2)}
.rb-mi .ck{width:14px;flex:none;color:var(--ink)}
.rb-mi em{font-style:normal;color:var(--mute);margin-left:auto;font-size:11.5px;padding-left:12px}
.rb-mi[aria-checked="true"]{background:var(--act-bg)}
.rb-pf{display:flex;justify-content:flex-end;padding:4px 8px 2px}
/* ---- 內容 ---- */
.rb-scroll{flex:1;min-height:0;overflow-y:auto;overflow-x:hidden;position:relative}
.rb-sizer{position:relative;width:100%}
.rb-empty{padding:24px 12px;color:var(--mute);text-align:center}
.rb-empty .rb-eopen{margin:10px 4px 0;border:1px solid var(--line2);background:transparent;color:var(--ink);border-radius:var(--r,6px);min-height:34px;padding:0 12px;font:inherit;cursor:pointer}
.rb-empty .rb-eopen:first-of-type{background:var(--accent-fill);border-color:var(--accent-fill);color:var(--on-accent)}
.rb.dropfile .rb-scroll{outline:2px dashed var(--accent);outline-offset:-3px}
.rb-foot{flex:none;max-height:34%;overflow-y:auto;border-top:1px solid var(--line)}
.rb-web{flex:none;max-height:30%;overflow-y:auto;padding:0 6px}
.rb-foot[hidden]{display:none}
.rb-fh{display:flex;align-items:center;gap:6px;min-height:30px;padding:0 10px;color:var(--text2);font-size:12px;cursor:pointer;user-select:none;position:sticky;top:0;background:var(--panel)}
.rb-fh span{margin-left:auto;color:var(--mute)}
.rb-fi{display:flex;gap:8px;align-items:center;min-height:28px;padding:2px 10px;font-size:12.5px;cursor:default}
.rb-fi.cand{cursor:pointer}.rb-fi.cand:hover{background:var(--accent-soft)}
.rb-fi em{font-style:normal;color:var(--mute);margin-left:auto;white-space:nowrap}
.rb-fi b{font-weight:400;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}
.rb-fi.gone b{color:var(--mute)}
.rb-fi button{border:1px solid var(--line2);background:transparent;color:var(--ink);border-radius:5px;font:inherit;font-size:12px;height:22px;padding:0 8px;cursor:pointer;flex:none;display:inline-flex;align-items:center}
.rb-ghost{position:fixed;z-index:var(--z-panel-float);pointer-events:none;width:40px;height:40px;border-radius:7px;background:var(--panel) center/cover no-repeat;border:1.5px solid var(--accent);box-shadow:0 4px 14px rgba(0,0,0,.45);opacity:.95}
.rb-ghost i{position:absolute;right:-6px;bottom:-6px;width:20px;height:20px;border-radius:10px;background:var(--accent-fill,var(--accent));color:#fff;display:flex;align-items:center;justify-content:center}
.rb-ghost i svg{width:12px;height:12px}
.rb-ghost b{position:absolute;left:-6px;top:-6px;min-width:16px;height:16px;padding:0 4px;border-radius:8px;background:var(--ink);color:var(--panel);font:600 10.5px/16px var(--mono,monospace);text-align:center}
.rb-ghost.bad{border-color:var(--bad,#d55)}
body.rb-ptr,body.rb-ptr *{cursor:grabbing !important}
.rb-c{position:absolute;border-radius:var(--r,6px);cursor:pointer;user-select:none;padding:3px;border:1px solid transparent}
.rb-c:hover{background:var(--panel2)}
.rb-c.sel{background:var(--act-bg);border-color:transparent}
.rb-th{position:relative;width:100%;border-radius:4px;overflow:hidden;background:var(--stage);display:flex;align-items:center;justify-content:center}
.rb-th img{max-width:100%;max-height:100%;object-fit:contain;display:block;pointer-events:none}
.rb-th .rb-ph{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:var(--mute);font-size:20px}
.rb-frame{position:absolute;inset:0;margin:auto;pointer-events:none}
.rb-scrub{position:absolute;inset:0;margin:auto;background-repeat:no-repeat;background-size:1000% 100%;display:none;pointer-events:none}
.rb-c.scrub .rb-scrub,.rb-l.scrub .rb-scrub{display:block}
.rb-c.scrub img,.rb-l.scrub img{visibility:hidden}
.rb-sbar{position:absolute;left:0;bottom:0;height:2px;background:var(--tl-play);display:none;pointer-events:none}
.rb-c.scrub .rb-sbar,.rb-l.scrub .rb-sbar{display:block}
/* 滑過才出現的鈕：＋（加到時間軸結尾）、收藏 */
.rb-plus{position:absolute;right:4px;top:50%;margin-top:-13px;width:26px;height:26px;padding:0;display:inline-flex;align-items:center;justify-content:center;border:0;border-radius:6px;background:rgba(20,21,22,.82);color:#e8e7e2;cursor:pointer;z-index:var(--z-panel-float);opacity:0}
.rb-c:hover .rb-plus,.rb-c.sel .rb-plus,.rb-l:hover .rb-plus,.rb-l.sel .rb-plus,.rb-plus:focus-visible{opacity:1}
.rb-plus:hover{background:var(--accent-fill);color:var(--on-accent)}
.rb-star{position:absolute;right:3px;top:3px;width:22px;height:22px;padding:0;border:0;border-radius:5px;background:rgba(20,21,22,.78);color:#e8e7e2;display:inline-flex;align-items:center;justify-content:center;cursor:pointer;z-index:var(--z-panel-float);opacity:0}
.rb-star svg{width:13px;height:13px}
.rb-c:hover .rb-star,.rb-star:focus-visible{opacity:1}
.rb-star[aria-pressed="true"] svg{fill:var(--tl-sel);stroke:var(--tl-sel)}
.rb-c:hover .rb-fv{visibility:hidden}
.rb-l .rb-plus{position:static;margin:0;flex:none;background:var(--panel2);color:var(--text2)}
.rb-l .rb-plus:hover{background:var(--accent-fill);color:var(--on-accent)}
.rb-l .rb-star{position:static;flex:none;background:transparent;color:var(--text2)}
.rb-bd{position:absolute;display:flex;gap:2px;pointer-events:none;flex-wrap:nowrap;overflow:hidden;align-items:center}
.rb-bd.tl{left:3px;top:3px;right:30px}.rb-bd.tr{right:3px;top:3px}.rb-bd.bl{left:3px;bottom:3px;right:44px}.rb-bd.br{right:3px;bottom:3px}
.rb-c.scrub .rb-bd.bl{visibility:hidden}
.rb-b{font-size:10.5px;line-height:15px;height:15px;padding:0 4px;border-radius:3px;background:rgba(20,21,22,.78);color:#e8e7e2;white-space:nowrap;font-family:var(--mono,monospace)}
.rb-b.u{background:var(--tl-sel);color:#1a1a1a;font-family:var(--sans,sans-serif);font-weight:600}
.rb-b.px{font-family:var(--sans,sans-serif)}
.rb-b.pho{font-family:var(--sans,sans-serif)}
.rb-fv{display:inline-flex;color:var(--tl-sel)}
.rb-fv svg{width:14px;height:14px;fill:var(--tl-sel);stroke:var(--tl-sel)}
.rb-wn{display:inline-flex;color:var(--warn);background:rgba(20,21,22,.78);border-radius:3px;padding:1px}
.rb-wn svg{width:13px;height:13px}
.rb-wn.rb-al{color:#e6e6e8}
.rb-nm{margin-top:3px;font-size:12px;white-space:nowrap;overflow:hidden;display:flex}
.rb-n1{min-width:0;overflow:hidden;text-overflow:ellipsis}.rb-n2{flex:none}   /* F9：檔名太長＝中間省略、保留尾巴＋副檔名（完整檔名在 title） */
.rb.sz-s .rb-c .rb-nm{display:none}
.rb-sub{font-size:11.5px;color:var(--mute);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.rb-c.dim{opacity:.55}
.rb-c.flash,.rb-l.flash{animation:rbflash .9s}
@keyframes rbflash{0%{box-shadow:0 0 0 2px var(--tl-sel)}100%{box-shadow:0 0 0 2px transparent}}
@media (prefers-reduced-motion:reduce){.rb-c.flash,.rb-l.flash{animation:none;box-shadow:0 0 0 2px var(--tl-sel)}}
/* 清單：每列兩行（檔名／長度・拍攝時間・解析度；搜尋時第二行＝命中片段） */
.rb-l{position:absolute;left:0;right:0;display:flex;align-items:center;gap:8px;padding:0 8px;cursor:pointer;user-select:none;border-radius:5px}
.rb-l:hover{background:var(--panel2)}
.rb-l.sel{background:var(--act-bg)}
.rb-l .rb-th{flex:none;width:64px;height:40px}
.rb-l .rb-mid{flex:1;min-width:0}
.rb-l .rb-nm{margin-top:0;font-size:12.5px}
.rb-l .rb-rt{flex:none;display:flex;align-items:center;gap:4px}
.rb-l .rb-rt .rb-b{position:static}
.rb-l:hover .rb-rt .rb-b.u,.rb-l:hover .rb-rt .rb-fv{display:none}
.rb-l .rb-plus,.rb-l .rb-star{display:none}
.rb-l:hover .rb-plus,.rb-l.sel .rb-plus,.rb-l:hover .rb-star{display:inline-flex;opacity:1}
.rb-hit{background:rgba(242,201,76,.32);border-radius:2px}
.rb-gh{position:absolute;left:0;right:0;padding:7px 8px 2px;font-size:12px;font-weight:600;color:var(--text2);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.rb-gh span{color:var(--mute);font-weight:400;margin-left:6px}
.rb-gh{cursor:pointer;user-select:none}.rb-gh:hover{color:var(--ink)}
.rb-gh svg{width:12px;height:12px;vertical-align:-2px;margin-right:3px;transition:transform .12s}.rb-gh.folded svg{transform:rotate(-90deg)}
/* 滑過資訊卡 */
.rb-hc{position:fixed;z-index:var(--z-tooltip);width:260px;background:var(--pop);border:1px solid var(--line2);border-radius:8px;box-shadow:var(--shadow);padding:9px 11px;font-size:12px;line-height:1.55;pointer-events:none;color:var(--ink)}
.rb-hc[hidden]{display:none}
.rb-hc b{display:block;font-size:12.5px;margin-bottom:3px;word-break:break-all}
.rb-hc dl{display:grid;grid-template-columns:auto 1fr;gap:1px 10px;margin:0}
.rb-hc dt{color:var(--mute)}.rb-hc dd{color:var(--text2);margin:0;min-width:0;overflow-wrap:anywhere}
.rb-hc p{margin:5px 0 0;color:var(--text2)}
.rb-hc .ft{margin-top:6px;padding-top:5px;border-top:1px solid var(--line);color:var(--mute);font-size:11.5px}
`;

  function injectCss() {
    if (document.getElementById('reelbin-css')) return;
    const s = document.createElement('style'); s.id = 'reelbin-css'; s.textContent = CSS; document.head.appendChild(s);
  }
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  function fileUrl(p) {
    if (!p) return '';
    if (/^(https?:|file:|data:|blob:)/.test(p)) return p;
    const norm = String(p).replace(/\\/g, '/');
    const lead = /^[A-Za-z]:/.test(norm) ? '/' : '';
    return 'file://' + lead + norm.split('/').map((seg, i) => (i === 0 && /^[A-Za-z]:$/.test(seg)) ? seg : encodeURIComponent(seg)).join('/');
  }
  function fmtDur(s) {
    if (!(s > 0)) return '';
    if (s < 10) return s.toFixed(1) + 's';
    s = Math.round(s); const m = Math.floor(s / 60), h = Math.floor(m / 60);
    return h ? h + ':' + String(m % 60).padStart(2, '0') + ':' + String(s % 60).padStart(2, '0') : m + ':' + String(s % 60).padStart(2, '0');
  }
  const base = rel => String(rel || '').split(/[\\/]/).pop();
  function fpsTxt(f) { if (!f) return ''; const r = Math.round(f * 1000) / 1000; return (Math.abs(r - Math.round(r)) < 0.01 ? Math.round(r) : r.toFixed(2)) + 'p'; }

  /* ---- 每支素材的衍生欄位（分數、窗口統計、搜尋字串） ---- */
  function derive(m) {
    const ws = Array.isArray(m.windows) ? m.windows : [];
    let best = null, inc = 0, exc = 0, bestInc = null;
    for (const w of ws) {
      const sc = typeof w.score === 'number' ? w.score : null;
      if (w.decision === 'include') { inc++; if (sc != null && (!bestInc || sc > bestInc.score)) bestInc = w; else if (!bestInc) bestInc = w; }
      else if (w.decision === 'exclude') exc++;
      if (sc != null && (best == null || sc > best)) best = sc;
    }
    const incScore = bestInc && typeof bestInc.score === 'number' ? bestInc.score : null;
    const score = incScore != null ? incScore : best;
    const notes = ws.map(w => [w.note, w.flags].filter(Boolean).join(' ')).filter(Boolean).join(LC.t('reel.x.bin.006'));
    const orient = m.orient || ((m.disp_w || m.w) && (m.disp_h || m.h) ? (Math.abs((m.disp_w || m.w) / (m.disp_h || m.h) - 1) < 0.08 ? 'sq' : ((m.disp_w || m.w) > (m.disp_h || m.h) ? 'h' : 'v')) : 'h');
    const tms = m.created ? Date.parse(m.created) : NaN;
    return {
      score, inc, exc, bestInc, notes, orient,
      name: base(m.rel || m.abs || m.id),
      group: m.group || (String(m.rel || '').includes('/') ? String(m.rel).split('/').slice(0, -1).join('/') : LC.t('reel.bin.s.derive.01')),
      voice: !!(m.speech && String(m.speech).trim()),
      t: isNaN(tms) ? 0 : tms,
      hay: [m.rel, notes, m.speech].filter(Boolean).join('\n').toLowerCase(),
    };
  }

  function mount(el, store) {
    injectCss();
    let saved = {};
    try { saved = JSON.parse(localStorage.getItem(LS) || '{}') || {}; } catch (e) { saved = {}; }
    /* 只記檢視偏好（格／清單、大小、排序、分組、分類維度）；篩選條件、分頁不記，換專案才不會一打開就「少了素材」 */
    const KEEP = ['view', 'size', 'sort', 'dir', 'gby', 'tree', 'topen'];
    const FILT0 = { ori: '', voice: false, used: '', kind: '', group: '', min: 0 };
    const st = Object.assign({ view: 'grid', size: 'm', sort: 'score', dir: -1, q: '', gby: undefined, tree: false, topen: undefined, cat: '', cg: '', lib: '' }, FILT0);   /* gby＝分組（kind｜used｜date｜orient｜folder｜device｜person｜scene｜place｜c:<AI 維度 id>｜''＝不分組；undefined＝使用者還沒選過→預設 kind）；cat＝gby 是分類維度時的同值（走 catGrouping／分頁 chips），否則 ''；cg＝分頁選的分類 id；lib＝'fav'｜'recent'｜'' */
    for (const k of KEEP) if (saved[k] !== undefined) st[k] = saved[k];
    if (saved.gby === undefined) { if (saved.cat) st.gby = saved.cat; else if (saved.bygroup) st.gby = 'folder'; }   /* 舊存檔遷移：cat 有值→同值（舊 date 維度＝本機拍攝日期，同名）；bygroup 開→資料夾 */
    const GBYS = ['kind', 'used', 'date', 'orient', 'folder', 'device'], CATS = ['person', 'scene', 'place'];
    if (st.gby !== undefined && st.gby !== '' && !GBYS.includes(st.gby) && !CATS.includes(st.gby) && !/^c:/.test(st.gby)) st.gby = undefined;   /* 不認得的值（舊版別的字）→預設 */
    st.tree = st.tree === true; if (!Array.isArray(st.topen)) st.topen = undefined;   /* tree＝依原始資料夾分層；topen＝展開的資料夾路徑（沒存過＝第一層展開） */
    const tOpen = new Set(st.topen || []);
    const treeOn = () => st.tree;
    const gb = () => st.gby === undefined ? 'kind' : st.gby;
    const syncCat = () => { const g = gb(); st.cat = CATS.includes(g) || /^c:/.test(g) ? g : ''; };
    let tOpenTouched = !!saved.topen;
    let gbyAuto = false;   /* AI 剛寫回而自動切到它的維度（使用者沒手選過）：不存檔，下次開還是預設類型 */
    syncCat();
    const persist = () => { try { st.topen = st.topen === undefined && !tOpenTouched ? undefined : [...tOpen]; const o = {}; for (const k of KEEP) o[k] = st[k]; if (gbyAuto) o.gby = undefined; localStorage.setItem(LS, JSON.stringify(o)); } catch (e) { /* 私密視窗等 */ } };
    const fold = new Set();   /* 折疊的分組（'<分組方式>|<組 id>'；只在這次開著時記） */
    const nFilt = () => (st.ori ? 1 : 0) + (st.voice ? 1 : 0) + (st.used ? 1 : 0) + (st.kind ? 1 : 0) + (st.group ? 1 : 0) + (st.min > 0 ? 1 : 0);

    el.innerHTML = '';
    const root = document.createElement('div'); root.className = 'rb'; root.tabIndex = 0; root.setAttribute('aria-label', TX.aria);
    const cap = (k, ic, n) => '<button type="button" data-v="' + k + '" title="' + n + '" aria-label="' + n + '">' + IC[ic] + '</button>';   /* icon88：只留 icon */
    root.innerHTML = `
<div class="rb-bar">
  <div class="rb-top">
    <span class="rb-qw">${IC.search}<input class="rb-q" type="search" placeholder="${TX.q}" aria-label="${TX.qAria}"></span>
    <button type="button" class="rb-dimb" aria-haspopup="menu" aria-expanded="false" title="${TX.dimTip}"><em>${TX.by}</em><b></b>${IC.down}</button>
    <button type="button" class="rb-ib rb-tree" aria-pressed="false" title="${TX.treeTip}" aria-label="${TX.treeTip}">${IC.tree}</button>
    <span class="rb-seg rb-vseg" data-k="view"><button type="button" data-v="grid" title="${TX.grid}" aria-label="${TX.grid}">${IC.grid}</button><button type="button" data-v="list" title="${TX.list}" aria-label="${TX.list}">${IC.list}</button></span>
    <button type="button" class="rb-ib rb-fbtn" aria-haspopup="dialog" aria-expanded="false" title="${TX.more}" aria-label="${TX.more}">${IC.more}</button>
    <button type="button" class="rb-ib rb-addb" aria-haspopup="menu" aria-expanded="false" title="${TX.add}" aria-label="${TX.add}">${IC.imp}</button>
    <span class="rb-brk"></span>
    <span class="rb-sp"></span>
    <button type="button" class="rb-ai" title="${TX.aiTip}">${IC.spark}<span>${TX.ai}</span></button>
  </div>
  <div class="rb-trow"><div class="rb-tabs rb-chips" role="toolbar" aria-label="${TX.tabsAria}"></div><span class="rb-count" aria-live="polite"></span><span class="rb-tst" aria-live="polite"></span></div>
</div>
<div class="rb-nb" hidden><span></span><button type="button">${TX.ai}</button></div>
<div class="rb-pop rb-fpop" role="dialog" aria-label="${TX.more}" hidden>
  <div class="rb-pt">${TX.filt}</div>
  <div class="rb-pg">
    <span>${TX.ori}</span><span class="rb-seg eq" data-k="ori">${cap('', 'all', TX.all)}${cap('v', 'portrait', TX.oriV)}${cap('h', 'landscape', TX.oriH)}${cap('sq', 'square', TX.oriSq)}</span>
    <span>${TX.usedL}</span><span class="rb-seg eq" data-k="used">${cap('', 'all', TX.all)}${cap('no', 'unused', TX.unused)}${cap('yes', 'used', TX.used)}</span>
    <span>${TX.kindL}</span><span class="rb-seg eq" data-k="kind">${cap('', 'all', TX.all)}${cap('video', 'video', TX.video)}${cap('image', 'photo', TX.photo)}</span>
    <span>${TX.voiceL}</span><span class="rb-seg eq" data-k="voice">${cap('', 'all', TX.all)}${cap('1', 'voice', TX.voiceOnly)}</span>
    <span>${TX.groupL}</span><select data-k="group" aria-label="${TX.groupL}"></select>
    <span>${TX.minL}</span><label class="rb-score" title="${TX.minTip}"><input type="range" min="0" max="10" step="0.5" data-k="min" aria-label="${TX.minL}"><b class="rb-minv"></b></label>
  </div>
  <hr><div class="rb-pt">${TX.sortT}</div>
  <div class="rb-pg">
    <span>${TX.sortL}</span><span class="rb-seg eq" data-k="sort">${cap('time', 'clock', TX.sTime)}${cap('score', 'star', TX.sScore)}${cap('dur', 'dur', TX.sDur)}${cap('name', 'az', TX.sName)}</span>
    <span>${TX.dirL}</span><span class="rb-seg eq" data-k="dir">${cap('-1', 'dn', '')}${cap('1', 'up', '')}</span>
  </div>
  <hr><div class="rb-pt">${TX.showT}</div>
  <div class="rb-pg">
    <span>${TX.sizeL}</span><span class="rb-seg eq rb-size" data-k="size">${cap('s', 'sizeS', TX.szS)}${cap('m', 'sizeM', TX.szM)}${cap('l', 'sizeL', TX.szL)}</span>
  </div>
  <div class="rb-pf"><button type="button" class="rb-clear rb-fclr" title="${TX.clear}" aria-label="${TX.clear}">${IC.x}</button></div>
</div>
<div class="rb-pop rb-dimpop" role="menu" aria-label="${TX.dimTip}" hidden></div>
<div class="rb-pop rb-addpop" role="menu" aria-label="${TX.add}" hidden>
  <button type="button" class="rb-mi rb-open" role="menuitem" data-dir="1" title="${TX.openDirTip}">${TX.openDir}</button>
  <button type="button" class="rb-mi rb-open" role="menuitem" title="${TX.openFileTip}">${TX.openFile}</button>
</div>
<div class="rb-scroll"><div class="rb-sizer"></div></div>
<div class="rb-foot" hidden></div>
<div class="rb-hc" hidden></div>`;
    el.appendChild(root);
    const $ = s => root.querySelector(s);
    const qIn = $('.rb-q'), scroller = $('.rb-scroll'), sizer = $('.rb-sizer'), countEl = $('.rb-count');

    /* ---- 資料 ---- */
    let media = [], info = new Map(), usedCount = new Map(), list = [], rows = [], groups = [];
    function rebuildData() {
      media = (store.data && Array.isArray(store.data.media)) ? store.data.media : [];
      info = new Map(media.map(m => [m.id, derive(m)]));
      const gc = new Map(); for (const m of media) { const g = info.get(m.id).group; gc.set(g, (gc.get(g) || 0) + 1); }
      groups = [...gc.entries()].sort((a, b) => a[0].localeCompare(b[0], 'zh-Hant'));
      const gs = $('[data-k="group"]');
      gs.innerHTML = '<option value="">' + esc(fmt(TX.allGroups, { n: media.length })) + '</option>' + groups.map(([g, n]) => '<option value="' + esc(g) + '">' + esc(LC.t('reel.x.bin.007', { name: g, n: n + '' })) + '</option>').join('');
      if (st.group && !gc.has(st.group)) st.group = '';
      /* VLM 分數尺度不一定是 0～10（實測有 10.5）：滑桿上限跟著資料走 */
      let mx = 10; for (const d of info.values()) if (d.score != null && d.score > mx) mx = d.score;
      $('input[data-k="min"]').max = String(Math.ceil(mx));
      gs.value = st.group;
      qIn.placeholder = fmt(TX.q, { n: media.length });
      rebuildUsed();
    }
    function rebuildUsed() {
      usedCount = new Map();
      for (const c of (store.story || [])) usedCount.set(c.media, (usedCount.get(c.media) || 0) + 1);
    }
    const isUsed = m => usedCount.has(m.id) || (!store.story && !!m.used);

    function applyFilter() {
      const terms = st.q.toLowerCase().split(/\s+/).filter(Boolean);
      const out = [];
      for (const m of media) {
        const d = info.get(m.id);
        if (st.ori && d.orient !== st.ori) continue;
        if (st.voice && !d.voice) continue;
        if (st.used === 'yes' && !isUsed(m)) continue;
        if (st.used === 'no' && isUsed(m)) continue;
        if (st.kind && (m.kind || 'video') !== st.kind) continue;
        if (st.group && d.group !== st.group) continue;
        if (st.cat && st.cg && !inCat(m.id, st.cat, st.cg)) continue;
        if (st.lib && !libHas(st.lib, m)) continue;
        if (st.min > 0 && !(d.score != null && d.score >= st.min)) continue;
        if (terms.length && !terms.every(t => d.hay.includes(t))) continue;
        out.push(m);
      }
      const k = st.sort, dir = st.dir;
      const key = m => { const d = info.get(m.id); return k === 'score' ? (d.score == null ? -1 : d.score) : k === 'time' ? d.t : k === 'dur' ? (m.dur || 0) : d.name; };
      const rec = st.lib === 'recent' ? libOrder() : null;
      gmap = grouping() ? new Map(out.map(m => [m.id, groupOf(m)])) : null;
      out.sort((a, b) => {
        if (rec) { const g = rec(a) - rec(b); if (g) return g; }
        if (gmap) { const g = gcmp(gmap.get(a.id), gmap.get(b.id)); if (g) return g; }
        const x = key(a), y = key(b);
        const c = k === 'name' ? String(x).localeCompare(String(y), 'zh-Hant', { numeric: true }) : (x - y);
        return c ? c * dir : info.get(a.id).name.localeCompare(info.get(b.id).name, 'zh-Hant', { numeric: true });
      });
      list = devBusy ? [] : out;
      countEl.textContent = out.length === media.length ? '' : fmt(TX.count, { a: out.length, b: media.length });   /* 沒篩選＝不顯示（數量在搜尋框提示字） */
      layout(true);
    }

    /* ---- 分組（st.gby）：類型／使用狀態／拍攝日期／方向／資料夾／拍攝裝置＝本機即時算；人物／場景／地點／AI 維度＝走 catGrouping（分頁 chips 照舊）。
       每組＝{id, label, sub, r（0＝一般、1＝未知排最後；分類維度＝清單順位）, o（同 r 內的排序字串）}；組內沿用 sort／dir ---- */
    let gmap = null;
    const localMode = () => GBYS.includes(gb());
    const grouping = () => !st.tree && !st.lib && (localMode() || catGrouping());
    const p2 = v => String(v).padStart(2, '0');
    function groupOf(m) {
      if (catGrouping()) { const g = catOf(m.id); return { id: 'c:' + g, label: catName(g), sub: catSub(g), r: catIdx(m.id), o: '' }; }
      const d = info.get(m.id), mode = gb();
      if (mode === 'kind') return (m.kind || 'video') === 'image' ? { id: 'image', label: TX.gImage, r: 1, o: '' } : { id: 'video', label: TX.video, r: 0, o: '' };
      if (mode === 'used') return isUsed(m) ? { id: 'y', label: TX.used, r: 1, o: '' } : { id: 'n', label: TX.unused, r: 0, o: '' };
      if (mode === 'orient') return { id: d.orient, label: ORI_T[d.orient] || d.orient, r: { v: 0, h: 1, sq: 2 }[d.orient] || 3, o: '' };
      if (mode === 'folder') return { id: d.group, label: d.group, r: 0, o: d.group };
      if (mode === 'date') { if (!d.t) return { id: '_', label: TX.noTime, r: 1, o: '' }; const t = new Date(d.t), k = t.getFullYear() + '-' + p2(t.getMonth() + 1) + '-' + p2(t.getDate()); return { id: k, label: k, r: 0, o: k }; }
      if (mode === 'device') return m.device ? { id: 'd:' + m.device, label: m.device, r: 0, o: m.device } : { id: '_', label: TX.devNone, r: 1, o: '' };
      return { id: '', label: '', r: 0, o: '' };
    }
    const gcmp = (x, y) => (x.r - y.r) || String(x.o).localeCompare(String(y.o), 'zh-Hant', { numeric: true });

    /* ---- 拍攝裝置：舊專案的快取沒有 make／model → 選了「拍攝裝置」才背景補掃（reel_devices＝reel_data.py --devices-only，只補缺的欄位）；補掃中顯示「正在讀取裝置資訊」 ---- */
    let devBusy = false, devTried = false;
    const devPending = () => gb() === 'device' && media.some(m => m.kind !== 'audio' && m.device == null);
    async function ensureDevices() {
      if (devBusy || !devPending()) return;
      devBusy = true; applyFilter();
      let j; try { j = await call('reel_devices', {}); } catch (e) { j = null; }
      devBusy = false;
      const dv = j && j.ok && j.devices ? j.devices : {};
      for (const m of media) if (m.device == null) { const x = dv[m.id]; m.make = x ? x.make : ''; m.model = x ? x.model : ''; m.device = x ? x.device : ''; }   /* 補掃沒回（失敗／模擬）＝當讀不到，歸「未知裝置」，不重複掃 */
      applyFilter();
    }

    /* ---- 版面（虛擬清單：rows = [{type:'g'|'r', y, h, items:[idx…]}]） ---- */
    let cols = 1, cellW = 120, cellH = 160, thH = 120, rowH = 52;
    const GH = 26;
    function layout(resetNodes) {
      if (gmap) gmap = new Map(list.map(m => [m.id, groupOf(m)]));   /* 改名等只重排版面時，組名跟著最新 */
      const W = scroller.clientWidth || el.clientWidth || 300;
      const grid = st.view === 'grid';
      root.classList.toggle('wide', (root.clientWidth || W) >= 440);   /* 寬（直式版面右上）：庫頭收成一列 */
      root.classList.toggle('sz-s', grid && st.size === 's');
      if (grid) {
        const minW = { s: 84, m: 108, l: 160 }[st.size] || 128;
        cols = Math.max(1, Math.floor((W - 6) / minW));
        cellW = Math.floor((W - 6) / cols);
        thH = Math.round((cellW - 8) * (st.size === 's' ? 1 : 0.95));
        cellH = thH + 8 + (st.size === 's' ? 0 : 20);   /* 檔名一行；「小」不顯示檔名 */
      } else { cols = 1; cellW = W; rowH = 50; }
      rows = []; let y = 4, lastG = null, cur = null;
      if (treeOn()) { y = layoutTree(y, grid); sizer.style.height = (y + 6) + 'px'; if (resetNodes) { for (const n of nodes.values()) n.remove(); nodes.clear(); } render(); return; }
      const gn = new Map(); if (gmap) for (const m of list) { const g = gmap.get(m.id); if (g) gn.set(g.id, (gn.get(g.id) || 0) + 1); }
      list.forEach((m, i) => {
        const G = gmap && gmap.get(m.id);
        if (G && G.id !== lastG) {
          const fk = gb() + '|' + G.id;
          rows.push({ type: 'g', y, h: GH, g: G.id, label: G.label, sub: G.sub || '', n: gn.get(G.id) || 0, fk, folded: fold.has(fk) }); y += GH + 2; lastG = G.id; cur = null;
        }
        if (G && fold.has(gb() + '|' + G.id)) return;
        if (!cur || cur.items.length >= cols) { cur = { type: 'r', y, h: grid ? cellH : rowH, items: [] }; rows.push(cur); y += cur.h; }
        cur.items.push(i);
      });
      sizer.style.height = (y + 6) + 'px';
      if (resetNodes) { for (const n of nodes.values()) n.remove(); nodes.clear(); }
      render();
    }

    /* ---- 資料夾樹（st.tree）：素材相對路徑逐層巢狀；只產生「展開的層」的列（虛擬清單照舊只畫可見列）。
       略過 Kacha專案／ .xmp；有搜尋／篩選時只留有命中的分支並自動展開（不動記住的展開狀態） ---- */
    const treePath = m => { const r = String(m.rel || '').replace(/\\/g, '/'); return r.split('/').slice(0, -1).filter(Boolean); };
    const treeSkip = m => { const r = String(m.rel || ''); return /\.xmp$/i.test(r) || r.split('/').some(x => /^(Kacha|Atro)專案$/.test(x) || x === ((window.APP && window.APP.name) || '') + '專案'); };
    const searching = () => !!(st.q.trim() || nFilt() || (st.cat && st.cg) || st.lib);
    function buildTree(items) {
      const root = { name: '', path: '', depth: 0, kids: new Map(), items: [], n: 0 };
      items.forEach((m, i) => {
        if (treeSkip(m)) return;
        let nd = root; root.n++;
        let p = '';
        for (const seg of treePath(m)) { p = p ? p + '/' + seg : seg; let k = nd.kids.get(seg); if (!k) { k = { name: seg, path: p, depth: nd.depth + 1, kids: new Map(), items: [], n: 0 }; nd.kids.set(seg, k); } nd = k; nd.n++; }
        nd.items.push(i);
      });
      return root;
    }
    function layoutTree(y0, grid) {
      let y = y0; const tr = buildTree(list), force = searching();
      if (st.topen === undefined && !tOpenTouched) for (const k of tr.kids.values()) tOpen.add(k.path);   /* 預設：第一層展開、更深的收起 */
      const emitItems = idxs => {
        let cur = null;
        for (const i of idxs) { if (!cur || cur.items.length >= cols) { cur = { type: 'r', y, h: grid ? cellH : rowH, items: [] }; rows.push(cur); y += cur.h; } cur.items.push(i); }
      };
      const walk = nd => {
        const open = force || !nd.path || tOpen.has(nd.path);
        if (nd.path) { rows.push({ type: 'g', tree: true, depth: nd.depth - 1, y, h: GH, g: 't:' + nd.path, label: nd.name, sub: '', n: nd.n, fk: 'tree|' + nd.path, folded: !open }); y += GH + 2; }
        if (!open) return;
        const ks = [...nd.kids.values()].sort((a, b) => a.name.localeCompare(b.name, 'zh-Hant', { numeric: true }));
        for (const k of ks) walk(k);   /* 子資料夾在前、本層的檔案在後（像 Finder） */
        if (nd.items.length) {
          if (!nd.path && ks.length) { rows.push({ type: 'g', tree: true, depth: 0, y, h: GH, g: 't:/', label: TX.treeRoot, sub: '', n: nd.items.length, fk: 'tree|/', folded: false, plain: true }); y += GH + 2; }
          emitItems(nd.items);
        }
      };
      walk(tr);
      return y;
    }
    const nodes = new Map(); // key -> element
    let rafPending = false;
    function schedule() { if (!rafPending) { rafPending = true; requestAnimationFrame(() => { rafPending = false; render(); }); } }
    function render() {
      const top = scroller.scrollTop, H = scroller.clientHeight || 600, pad = H;
      const lo = top - pad, hi = top + H + pad;
      const want = new Set();
      // 二分找第一個可見列
      let a = 0, b = rows.length;
      while (a < b) { const mid = (a + b) >> 1; if (rows[mid].y + rows[mid].h < lo) a = mid + 1; else b = mid; }
      for (let r = a; r < rows.length && rows[r].y < hi; r++) {
        const row = rows[r];
        if (row.type === 'g') {
          const key = 'g:' + row.g; want.add(key);
          let n = nodes.get(key);
          if (!n) { n = document.createElement('div'); n.className = 'rb-gh'; n.setAttribute('role', 'button'); n.title = TX.fold; sizer.appendChild(n); nodes.set(key, n); }
          const sg = row.fk + '|' + row.folded + '|' + row.n + '|' + row.label + '|' + (row.depth || 0);
          if (n.dataset.sig !== sg) {   /* 內容變了才重畫 */
            n.dataset.sig = sg; n.classList.toggle('t', !!row.tree); n.style.paddingLeft = row.tree ? (8 + (row.depth || 0) * 14) + 'px' : ''; n.title = row.tree ? TX.treeFold : TX.fold; n.dataset.fk = row.fk; n.setAttribute('aria-expanded', String(!row.folded)); n.classList.toggle('folded', !!row.folded);
            n.innerHTML = IC.down + '<b>' + esc(row.label || row.g) + '</b><span>' + esc(fmt(TX.gn, { n: row.n }) + (row.sub ? LC.t('reel.bin.c.render.01', { sub: row.sub + '' }) : '')) + '</span>';
          }
          n.style.top = row.y + 'px';
          continue;
        }
        row.items.forEach((idx, j) => {
          const m = list[idx]; const key = m.id; want.add(key);
          let n = nodes.get(key);
          if (!n) { n = st.view === 'grid' ? makeCell(m) : makeRow(m); sizer.appendChild(n); nodes.set(key, n); }
          if (st.view === 'grid') { n.style.left = (3 + j * cellW) + 'px'; n.style.top = row.y + 'px'; n.style.width = (cellW - 4) + 'px'; n.style.height = (cellH - 4) + 'px'; }
          else { n.style.top = row.y + 'px'; n.style.height = rowH + 'px'; }
        });
      }
      for (const [k, n] of nodes) if (!want.has(k)) { n.remove(); nodes.delete(k); }
      if (!list.length) {
        if (!sizer.querySelector('.rb-empty')) { const e = document.createElement('div'); e.className = 'rb-empty'; sizer.appendChild(e); }
        const e = sizer.querySelector('.rb-empty');
        const k = (media.length ? (devBusy ? 'dev' : st.lib && !st.q && !nFilt() ? 'l:' + st.lib : 'f') : 'e');
        if (e.dataset.k !== k) { e.dataset.k = k;   /* 內容沒變不重畫（按鈕焦點不掉） */
          e.innerHTML = k === 'e' ? esc(TX.noMedia) + '<br><button type="button" class="rb-eopen" data-dir="1">' + TX.openDir + '</button><button type="button" class="rb-eopen">' + TX.openFile + '</button>'
            : k === 'dev' ? esc(TX.devBusy) : k === 'f' ? esc(TX.empty) + '<br><button type="button" class="rb-clear" title="' + TX.clear + '" aria-label="' + TX.clear + '">' + IC.x + '</button>' : esc(TX.emptyLib[st.lib] || ''); }
      } else { const e = sizer.querySelector('.rb-empty'); if (e) e.remove(); }
    }

    /* ---- 單格（bin 任務：常駐只留 縮圖・長度・已用・收藏・檔名；方向看縮圖形狀；其他資訊進滑過資訊卡） ---- */
    /* 字串表（2026-11-18 #7 背景代理；鍵＝用途，組句用 {佔位符}） */
    const PX_TX = { badge: LC.t('reel.bin.px.badge'),   /* 縮圖角落：這支正在背景做預覽代理檔（≤6 字） */
      tip: LC.t('reel.bin.px.tip') };   /* 同上滑過說明 */
    const isVid = m => (m.kind || 'video') === 'video';
    function badges(m, d) {
      const used = usedCount.get(m.id) || (isUsed(m) ? 1 : 0);
      const u = used ? '<span class="rb-b u" title="' + esc(fmt(TX.usedN, { n: used })) + '">' + esc(used > 1 ? fmt(TX.usedN, { n: used }) : TX.used1) + '</span>' : '';
      const fv = libHas('fav', m) ? '<span class="rb-fv" title="' + esc(TX.fav) + '">' + IC.bm + '</span>' : '';
      const wt = [m.vfr ? TX.vfr : '', m.rot ? fmt(TX.rot, { r: m.rot }) : ''].filter(Boolean).join('\n');
      const wn = wt ? '<span class="rb-wn" title="' + esc(wt) + '">' + IC.warn + '</span>' : '';
      const px = store.px && store.px.ids && store.px.ids.has(m.id) ? '<span class="rb-b px" title="' + esc(PX_TX.tip.replace('{pct}', store.px.pct || 0)) + '">' + PX_TX.badge + '</span>' : '';
      const br = isVid(m) ? '<span class="rb-b">' + fmtDur(m.dur) + '</span>' : '<span class="rb-b pho">' + TX.photoB + '</span>';
      const ab = (m.alpha ? '<span class="rb-wn rb-al" title="' + esc(LC.t('reel.ov.badgeAlpha')) + '" aria-label="' + esc(LC.t('reel.ov.badgeAlpha')) + '">' + IC.alpha + '</span>' : '') + (m.anim ? '<span class="rb-wn rb-al" title="' + esc(LC.t('reel.ov.badgeAnim')) + '" aria-label="' + esc(LC.t('reel.ov.badgeAnim')) + '">' + IC.anim + '</span>' : '');   /* alpha1：素材角標 */
      const wb = /(^|\/)網路素材\//.test(String(m.abs || m.rel || '').replace(/\\/g, '/')) ? '<span class="rb-b pho rb-webb" title="' + esc(LC.t('web.ui.tag')) + '">' + esc(LC.t('web.ui.tag')) + '</span>' : '';   /* aifetch：網路素材（保留／直接加入）仍標示 */
      return { tl: u, tr: fv, bl: wb + ab + wn + px, br, used };
    }
    const PLUS_BTN = '<button type="button" class="rb-plus" title="' + TX.plus + '" aria-label="' + TX.plus + '">' + IC.plus + '</button>';
    const starBtn = m => { const on = libHas('fav', m); return '<button type="button" class="rb-star" aria-pressed="' + on + '" title="' + (on ? TX.unstar : TX.star) + '" aria-label="' + (on ? TX.unstar : TX.star) + '">' + IC.bm + '</button>'; };
    function thumbBox(m, d, w, h, inner) {
      const dw = m.disp_w || m.w || (d.orient === 'v' ? 9 : 16), dh = m.disp_h || m.h || (d.orient === 'v' ? 16 : 9);
      const r = Math.min(w / dw, h / dh); const fw = Math.round(dw * r), fh = Math.round(dh * r);
      const ph = (m.kind === 'image') ? '▣' : '▶';
      return '<div class="rb-th" style="height:' + h + 'px">' + '<span class="rb-ph">' + ph + '</span>' +
        (m.thumb ? '<img loading="lazy" decoding="async" alt="" style="max-width:' + fw + 'px;max-height:' + fh + 'px" data-src="' + esc(fileUrl(m.thumb)) + '">' : '') +
        '<div class="rb-scrub" style="width:' + fw + 'px;height:' + fh + 'px"></div><div class="rb-sbar"></div>' + (inner || '') + '</div>';
    }
    function loadImg(n, m, d) {
      const img = n.querySelector('img'); if (!img) return;
      img.onload = () => {
        const ph = n.querySelector('.rb-ph'); if (ph) ph.remove();
        // 縮圖若沒套旋轉（寬高與顯示方向相反），用 CSS 轉正，確保直式縮圖是直的
        const nw = img.naturalWidth, nh = img.naturalHeight;
        if (m.rot && ((d.orient === 'v' && nw > nh * 1.05) || (d.orient === 'h' && nh > nw * 1.05))) {
          const box = img.parentElement; const bw = box.clientWidth, bh = box.clientHeight;
          img.style.maxWidth = bh + 'px'; img.style.maxHeight = bw + 'px';
          img.style.transform = 'rotate(' + m.rot + 'deg)';
        }
      };
      img.onerror = () => { img.remove(); };
      img.src = img.dataset.src;
    }
    function makeCell(m) {
      const d = info.get(m.id), n = document.createElement('div');
      n.className = 'rb-c'; n.dataset.id = m.id; n.draggable = true;
      const bd = badges(m, d);
      n.innerHTML = thumbBox(m, d, cellW - 12, thH,
        '<div class="rb-bd tl">' + bd.tl + '</div><div class="rb-bd tr">' + bd.tr + '</div><div class="rb-bd bl">' + bd.bl + '</div><div class="rb-bd br">' + bd.br + '</div>' + starBtn(m) + PLUS_BTN) +
        nmHtml(d.name);
      decorate(n, m, d);
      loadImg(n, m, d);
      return n;
    }
    function nmHtml(name) { const t = String(name == null ? '' : name), k = t.lastIndexOf('.'), ext = k > 0 && t.length - k <= 6 ? t.slice(k) : '', stem = ext ? t.slice(0, k) : t, tl = Math.min(4, Math.max(0, stem.length - 1)); return '<div class="rb-nm" title="' + esc(t) + '"><span class="rb-n1">' + esc(stem.slice(0, stem.length - tl)) + '</span><span class="rb-n2">' + esc(stem.slice(stem.length - tl) + ext) + '</span></div>'; }
    function shotTxt(m) { const t = info.get(m.id).t; if (!t) return ''; const x = new Date(t); const p2 = v => String(v).padStart(2, '0'); return p2(x.getMonth() + 1) + '-' + p2(x.getDate()) + ' ' + p2(x.getHours()) + ':' + p2(x.getMinutes()); }
    function resTxt(m) { const w = m.disp_w || m.w, h = m.disp_h || m.h; if (!w || !h) return ''; const s = Math.min(w, h); return s >= 2000 ? '4K' : s >= 1400 ? '1440p' : s >= 1000 ? '1080p' : s >= 700 ? '720p' : w + '×' + h; }
    function subline(m) { return [isVid(m) ? fmtDur(m.dur) : TX.photoB, shotTxt(m), resTxt(m)].filter(Boolean).join('・'); }
    function snippet(m, d) {
      const terms = st.q.toLowerCase().split(/\s+/).filter(Boolean);
      const all = [d.notes, m.speech].filter(Boolean).join(LC.t('reel.x.bin.006'));
      const i = terms.length ? all.toLowerCase().indexOf(terms[0]) : -1;
      if (i < 0) return '';
      let h = esc((i > 6 ? '…' : '') + all.slice(Math.max(0, i - 6), i + 60));
      for (const t of terms) { const re = new RegExp(t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/[&<>"']/g, ''), 'gi'); h = h.replace(re, x => '<span class="rb-hit">' + x + '</span>'); }
      return h;
    }
    function makeRow(m) {
      const d = info.get(m.id), n = document.createElement('div');
      n.className = 'rb-l'; n.dataset.id = m.id; n.draggable = true;
      const bd = badges(m, d), sn = snippet(m, d);
      n.innerHTML = thumbBox(m, d, 64, 40, '<div class="rb-bd bl">' + bd.bl + '</div>') +
        '<div class="rb-mid">' + nmHtml(d.name) +
        '<div class="rb-sub">' + (sn || esc(subline(m))) + '</div></div>' +
        '<div class="rb-rt">' + bd.tl + bd.tr + starBtn(m) + PLUS_BTN + '</div>';
      decorate(n, m, d);
      loadImg(n, m, d);
      return n;
    }
    function decorate(n, m, d) {
      n.classList.toggle('sel', !!(store.sel && store.sel.kind === 'media' && store.sel.id === m.id));
      n.classList.toggle('used', isUsed(m));
      n.setAttribute('aria-label', d.name); n.title = d.name;   /* F9：縮圖／列整個都有完整檔名 title（最小縮圖不顯示檔名時也看得到） */
    }
    function refreshSel() { for (const [k, n] of nodes) { const m = store.media ? store.media(k) : media.find(x => x.id === k); if (m && info.get(k)) decorate(n, m, info.get(k)); } }

    /* ---- 加到故事 ---- */
    function clipFor(m) {
      let inS = 0, outS;
      const dur = m.dur > 0 ? m.dur : 0;
      /* 分數最高、而且落在素材長度內的 include 窗口；沒有就取前 2 秒 */
      let bw = null;
      for (const w of (Array.isArray(m.windows) ? m.windows : [])) {
        if (w.decision !== 'include' || typeof w.t !== 'number' || !(w.dur > 0)) continue;
        if (dur > 0 && w.t > dur - 0.2) continue;
        const sc = typeof w.score === 'number' ? w.score : -1, bs = bw && typeof bw.score === 'number' ? bw.score : -1;
        if (!bw || sc > bs) bw = w;
      }
      if (bw) { inS = Math.max(0, bw.t); outS = bw.t + bw.dur; }
      else outS = dur > 0 ? Math.min(2, dur) : 2;
      if (dur > 0) { outS = Math.min(outS, dur); inS = Math.max(0, Math.min(inS, outS - 0.1)); }
      if (bw && outS - inS < 0.3) { bw = null; inS = 0; outS = dur > 0 ? Math.min(2, dur) : 2; }   /* 窗口太短（時間軸最短 0.3 秒）就改取前 2 秒 */
      const w = bw || {};
      return { media: m.id, in_s: Math.round(inS * 1000) / 1000, out_s: Math.round(outS * 1000) / 1000, speed: 1, mute: false,
        crop: { cx: 0.5, cy: 0.5, zoom: 1 }, caption: '', note: w.note || '', flags: w.flags || '', score: typeof w.score === 'number' ? w.score : null };
    }
    function newStoryId(story) {
      let mx = 0; for (const c of story) { const k = /^s(\d+)$/.exec(c.id || ''); if (k) mx = Math.max(mx, +k[1]); }
      let id = 's' + (mx + 1); while (story.some(c => c.id === id)) id = 's' + (++mx + 1);
      return id;
    }
    function addToStory(id) {
      const m = media.find(x => x.id === id); if (!m) return;
      const c = clipFor(m);
      store.edit(LC.t('reel.bin.c.addToStory.01', { name: (info.get(id).name) + '' }), story => { c.id = newStoryId(story); story.push(c); });
      libRecent(m);
      const n = nodes.get(id); if (n) { n.classList.remove('flash'); void n.offsetWidth; n.classList.add('flash'); }
    }

    /* ---- 加入素材：開啟資料夾／單一檔案（走 pick_media＋cam_set add）、拖 OS 檔案進來；聲音檔與流程候選片段列在底部兩節 ---- */
    const call = (c, a) => (window.APP && window.APP.call ? window.APP.call(c, a || {}) : Promise.resolve(null));
    async function addPaths(paths) {
      if (!paths || !paths.length) return;
      if (store.toast) store.toast(TX.adding);
      let j = null; try { j = await call('cam_set', { add: paths }); } catch (e) { j = { error: String(e && e.message || e) }; }
      if (!j || j.error || !j.ok) { if (store.toast) store.toast((j && j.error) || TX.addFail); return; }
      if (store.toast) store.toast(j.msg || TX.added);
      store.run && store.run('data.reload');
    }
    async function pickAdd(dir) { popClose(); const r = await call('pick_media', dir ? { dir: true } : {}); if (r && r.paths && r.paths.length) addPaths(r.paths); }
    root.querySelectorAll('.rb-open').forEach(b => b.addEventListener('click', () => pickAdd(!!b.dataset.dir)));
    const hasFiles = e => e.dataTransfer && Array.from(e.dataTransfer.types || []).includes('Files');
    root.addEventListener('dragover', e => { if (!hasFiles(e)) return; e.preventDefault(); e.dataTransfer.dropEffect = 'copy'; root.classList.add('dropfile'); });
    root.addEventListener('dragleave', e => { if (!root.contains(e.relatedTarget)) root.classList.remove('dropfile'); });
    root.addEventListener('drop', e => { if (!hasFiles(e)) return; e.preventDefault(); root.classList.remove('dropfile'); const ps = Array.from(e.dataTransfer.files).map(f => (window.APP && window.APP.pathOf ? window.APP.pathOf(f) : f.path)).filter(Boolean); addPaths(ps.map(x => x.replace(/\\/g, '/'))); });
    const foot = $('.rb-foot'); const fopen = { aud: false, cand: false, oth: true }; let audio = [];
    function candidates() { const out = []; for (const m of media) for (const w of (m.windows || [])) if (w.decision === 'include' && w.dur > 0) out.push({ m, w }); out.sort((a, b) => (b.w.score == null ? -1 : b.w.score) - (a.w.score == null ? -1 : a.w.score)); return out; }
    function renderFoot() {
      const cs = candidates(); let h = '';
      if (st.lib) {   /* 收藏／最近裡不在這個專案的素材：列在這裡，可以〔加入〕（同常用音樂） */
        const here = new Set(media.map(keyOf)), oth = lib[st.lib].filter(x => !here.has(x.key));
        if (oth.length) h += '<div class="rb-fh" data-s="oth">' + (fopen.oth ? '▾' : '▸') + ' ' + esc(TX.other) + '<span>' + oth.length + '</span></div>' + (!fopen.oth ? '' :
          oth.map(x => '<div class="rb-fi' + (x.exists ? '' : ' gone') + '" title="' + esc(x.key) + '"><b>' + esc(x.name) + '</b>' + (x.exists ? '<button type="button" data-addk="' + esc(x.key) + '" title="' + esc(TX.otherAdd) + '" aria-label="' + esc(TX.otherAdd) + '">' + IC.plus + '</button>' : '<em>' + TX.otherGone + '</em>') + '</div>').join(''));
      }
      if (audio.length) { h += '<div class="rb-fh" data-s="aud">' + (fopen.aud ? '▾' : '▸') + ' ' + LC.t('reel.bin.fhAud') + '<span>' + LC.t('reel.bin.fhN', { n: audio.length }) + '</span></div>'; if (fopen.aud) h += audio.map(a => '<div class="rb-fi" title="' + esc(a.path) + '"><b>' + esc(a.name) + '</b><em>' + (a.size_mb || 0) + ' MB</em></div>').join(''); }
      if (cs.length) { h += '<div class="rb-fh" data-s="cand">' + (fopen.cand ? '▾' : '▸') + ' ' + LC.t('reel.bin.fhCand') + '<span>' + LC.t('reel.bin.fhN', { n: cs.length }) + '</span></div>'; if (fopen.cand) h += cs.slice(0, 200).map((c, i) => '<div class="rb-fi cand" data-i="' + i + '" title="' + LC.t('reel.x.bin.003') + '"><b>' + esc(base(c.m.rel)) + '</b><em>' + fmtDur(c.w.t) + '＋' + fmtDur(c.w.dur) + (c.w.score != null ? ' · ' + Math.round(c.w.score * 10) / 10 : '') + '</em></div>').join(''); }
      foot.hidden = !h; foot.innerHTML = h; foot._cs = cs;
    }
    foot.addEventListener('click', e => { const ak = e.target.closest('[data-addk]'); if (ak) { addPaths([ak.dataset.addk]); return; } const hd = e.target.closest('.rb-fh'); if (hd) { fopen[hd.dataset.s] = !fopen[hd.dataset.s]; renderFoot(); return; } const it = e.target.closest('.rb-fi.cand'); if (it) { const c = foot._cs[+it.dataset.i]; if (c) store.select('media', c.m.id); } });
    foot.addEventListener('dblclick', e => { const it = e.target.closest('.rb-fi.cand'); const c = it && foot._cs[+it.dataset.i]; if (!c) return; const k = clipFor(c.m); const dur = c.m.dur > 0 ? c.m.dur : 1e9; k.in_s = Math.round(Math.max(0, c.w.t) * 1000) / 1000; k.out_s = Math.round(Math.min(dur, c.w.t + c.w.dur) * 1000) / 1000; k.note = c.w.note || ''; k.flags = c.w.flags || ''; k.score = typeof c.w.score === 'number' ? c.w.score : null; if (k.out_s - k.in_s < 0.3) return; store.edit(LC.t('reel.bin.s.mount.01'), story => { k.id = newStoryId(story); story.push(k); }); });
    /* aifetch（2026-12-01）：待確認（網路素材）群組（tlshared.js webPend，跟訪談素材庫同一個）放在頁尾上方；保留＝加進素材（重讀資料） */
    const webBox = document.createElement('div'); webBox.className = 'rb-web'; webBox.hidden = true; foot.before(webBox);
    const webR = () => window.TLSHARED && window.TLSHARED.webPend ? window.TLSHARED.webPend(webBox, { call, changed: st => { if (st === 'kept' && store.run) store.run('data.reload'); } }) : 0;
    window.__webPend = kept => { webR(); if (kept && store.run) store.run('data.reload'); };
    async function loadAudio() { webR(); try { const r = await call('media_list'); audio = ((r && r.items) || []).filter(x => x.kind === 'audio'); } catch (e) { audio = []; } renderFoot(); }

    /* ---- 指標拖曳到時間軸（Windows 多 WebContentsView 下 HTML5 拖放不通，做法同多機編輯器 preview.html 的 ptrdrag）：
       mousedown 後移動 >4px 出幽靈標籤；移到時間軸上高亮插入點；mouseup＝插入（clipFor 的入出點規則）；Esc 取消。HTML5 drop 留給檔案總管 ---- */
    let pd = null;
    /* W5 #35：拖曳影子＝小 icon token（縮圖方塊＋右下類型圖示），不顯示檔名；名稱只放 aria-label */
    const GI = { video: '<path d="M2.5 4.5h8v7h-8z"/><path d="M10.5 7l3-2v6l-3-2"/>', image: '<rect x="2.5" y="3" width="11" height="10" rx="1.5"/><path d="M2.5 11l3.5-3.5 3 3 2-2 2.5 2.5"/>', audio: '<path d="M6 12V4l7-1.5v8"/><circle cx="4.5" cy="12" r="1.5"/><circle cx="11.5" cy="10.5" r="1.5"/>' };
    function ghostTok(g, id) {
      const m = (store.media ? store.media(id) : media.find(x => x.id === id)) || {}, i0 = info.get(id), k = m.kind === 'image' ? 'image' : m.kind === 'audio' ? 'audio' : 'video';
      if (m.thumb) g.style.backgroundImage = 'url("' + String(fileUrl(m.thumb)).replace(/"/g, '%22') + '")';
      g.setAttribute('aria-label', i0 ? i0.name : id); g.dataset.kind = k;
      g.innerHTML = '<i><svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + GI[k] + '</svg></i>';
    }
    function pdEnd(commit, ev) {
      const d = pd; pd = null; if (!d) return false;
      document.body.classList.remove('rb-ptr'); if (d.ghost) d.ghost.remove();
      if (d.active) { if (commit && ev) { const ok = store.run && store.run('tl.ptr', 'drop', ev.clientX, ev.clientY, [d.id]); if (ok !== false) { const m = media.find(x => x.id === d.id); if (m) libRecent(m); } } else store.run && store.run('tl.ptr', 'clear'); }
      return d.active;
    }
    sizer.addEventListener('mousedown', e => {
      if (e.button !== 0 || e.target.closest('button,input,select')) return;
      const id = idOf(e); if (!id) return;
      e.preventDefault(); root.focus({ preventScroll: true });          /* 擋掉原生 dragstart，改走指標拖曳 */
      pdEnd(false); pd = { id, x: e.clientX, y: e.clientY, active: false, ghost: null };
    });
    window.addEventListener('mousemove', e => {
      const d = pd; if (!d) return;
      if (!(e.buttons & 1)) { pdEnd(false); return; }
      if (!d.active) {
        if (Math.hypot(e.clientX - d.x, e.clientY - d.y) <= 4) return;
        d.active = true; endScrub();
        const g = document.createElement('div'); g.className = 'rb-ghost'; g.id = 'rbGhost'; ghostTok(g, d.id); document.body.append(g); d.ghost = g; document.body.classList.add('rb-ptr');
      }
      d.ghost.style.left = (e.clientX + 10) + 'px'; d.ghost.style.top = (e.clientY + 10) + 'px';
      const on = store.run && store.run('tl.ptr', 'over', e.clientX, e.clientY);
      d.ghost.classList.toggle('bad', on === false);
    }, true);
    window.addEventListener('mouseup', e => { if (!pd || e.button !== 0) return; const was = pdEnd(true, e); if (was) { e.stopPropagation(); e.preventDefault(); } }, true);
    window.addEventListener('keydown', e => { if (e.key === 'Escape' && pd && pd.active) { e.stopImmediatePropagation(); e.preventDefault(); pdEnd(false); if (store.toast) store.toast(LC.t('reel.bin.s.mount.02')); } }, true);
    window.addEventListener('blur', () => { if (pd) pdEnd(false); });

    /* ---- 事件 ---- */
    const idOf = e => { const n = e.target.closest('.rb-c,.rb-l'); return n && sizer.contains(n) ? n.dataset.id : null; };
    sizer.addEventListener('click', e => {
      if (e.target.closest('.rb-clear')) { clearFilters(); return; }
      const eo = e.target.closest('.rb-eopen'); if (eo) { pickAdd(!!eo.dataset.dir); return; }
      const id = idOf(e); if (!id) return; root.focus({ preventScroll: true }); store.select('media', id, { user: !e.target.closest('.rb-plus,.rb-star') });   /* F9：使用者單擊已選取的素材也要進素材預覽（帶 user 標記，監視器 B1 守衛放行；背景重載重發的選取沒有這個標記） */
      if (e.target.closest('.rb-plus')) addToStory(id);
      else if (e.target.closest('.rb-star')) { const m = media.find(x => x.id === id); if (m) libFav(m); }
    });
    sizer.addEventListener('dblclick', e => { const id = idOf(e); if (!id || e.target.closest('.rb-plus,.rb-star')) return; if (!(store.run && store.run('src.play', id))) addToStory(id); });   /* W6（#36）：雙擊＝監視器播這支素材（素材預覽）；加進時間軸＝＋、拖曳、Enter */
    sizer.addEventListener('dragstart', e => {
      const id = idOf(e); if (!id) return;
      e.dataTransfer.setData(DND, id); e.dataTransfer.setData('text/plain', id); e.dataTransfer.effectAllowed = 'copy';
      const img = e.target.closest('.rb-c,.rb-l').querySelector('img'); if (img && img.complete && img.naturalWidth) { try { e.dataTransfer.setDragImage(img, 20, 20); } catch (x) { /* 忽略 */ } }
      endScrub();
    });
    // hover 掃片
    let scrubN = null;
    function endScrub() { if (scrubN) { scrubN.classList.remove('scrub'); scrubN = null; } }
    sizer.addEventListener('mousemove', e => {
      const th = e.target.closest('.rb-th'); const n = th && th.closest('.rb-c,.rb-l');   /* W3：清單檢視的小縮圖也能掃片 */
      if (!n) { endScrub(); return; }
      const m = store.media ? store.media(n.dataset.id) : media.find(x => x.id === n.dataset.id);
      if (!m || !m.strip || (m.kind || 'video') !== 'video') return;
      if (scrubN !== n) { endScrub(); scrubN = n; }
      const sc = n.querySelector('.rb-scrub');
      const sn = m.strip_n || 10; if (!sc.dataset.on) { sc.dataset.on = '1'; sc.style.backgroundImage = 'url("' + fileUrl(m.strip).replace(/"/g, '%22') + '")'; sc.style.backgroundSize = (sn * 100) + '% 100%'; }   /* strip 格數依素材長度（m.strip_n，舊快取 10） */
      const r = th.getBoundingClientRect(); const f = Math.max(0, Math.min(0.999, (e.clientX - r.left) / r.width));
      const i = Math.floor(f * sn);
      sc.style.backgroundPosition = (sn > 1 ? i / (sn - 1) * 100 : 0) + '% 0';
      const bar = n.querySelector('.rb-sbar'); bar.style.width = (f * 100) + '%';
      const br = n.querySelector('.rb-bd.br .rb-b'); if (br && m.dur) br.textContent = fmtDur(f * m.dur) + ' / ' + fmtDur(m.dur);
      n.classList.add('scrub');
    });
    sizer.addEventListener('mouseleave', () => { if (scrubN) { const m = store.media ? store.media(scrubN.dataset.id) : null; const br = scrubN.querySelector('.rb-bd.br .rb-b'); if (br && m) br.textContent = fmtDur(m.dur); } endScrub(); });
    sizer.addEventListener('mouseout', e => {
      const n = e.target.closest('.rb-c,.rb-l'); if (!n || n.contains(e.relatedTarget)) return;
      if (n === scrubN) { const m = store.media ? store.media(n.dataset.id) : null; const br = n.querySelector('.rb-bd.br .rb-b'); if (br && m) br.textContent = fmtDur(m.dur); endScrub(); }
    });
    scroller.addEventListener('scroll', schedule, { passive: true });
    if (window.ResizeObserver) { let roRaf = 0; new ResizeObserver(() => { if (!roRaf) roRaf = requestAnimationFrame(() => { roRaf = 0; layout(true); }); }).observe(scroller); }   /* 延後一幀：RO 回呼裡同步重排會觸發「ResizeObserver loop completed with undelivered notifications」（blank 單跑 errs 紅，0.5.87 起） */ else window.addEventListener('resize', () => layout(true));

    // 鍵盤（只在素材庫有焦點時）
    root.addEventListener('keydown', e => {
      if (e.target === qIn) {
        if (e.key === 'Escape') { if (qIn.value) { qIn.value = ''; st.q = ''; applyFilter(); } else root.focus(); e.preventDefault(); e.stopPropagation(); }
        else if (e.key === 'ArrowDown' || e.key === 'Enter') { root.focus(); if (!(store.sel && store.sel.kind === 'media') && list[0]) store.select('media', list[0].id); e.preventDefault(); e.stopPropagation(); }
        return;
      }
      if (e.target.closest('select,input,button')) return;
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      const cur = store.sel && store.sel.kind === 'media' ? list.findIndex(m => m.id === store.sel.id) : -1;
      let nx = null;
      const step = st.view === 'grid' ? cols : 1;
      if (e.key === 'ArrowRight') nx = cur + 1; else if (e.key === 'ArrowLeft') nx = cur - 1;
      else if (e.key === 'ArrowDown') nx = cur < 0 ? 0 : cur + step; else if (e.key === 'ArrowUp') nx = cur - step;
      else if (e.key === 'Enter') { if (cur >= 0) addToStory(list[cur].id); e.preventDefault(); e.stopPropagation(); return; }
      else if (e.key === '/') { qIn.focus(); qIn.select(); e.preventDefault(); e.stopPropagation(); return; }
      else return;
      e.preventDefault(); e.stopPropagation();
      if (st.view !== 'grid' && (e.key === 'ArrowRight' || e.key === 'ArrowLeft')) return;
      if (!list.length) return;
      nx = Math.max(0, Math.min(list.length - 1, nx));
      store.select('media', list[nx].id); scrollToId(list[nx].id);
    });
    function scrollToId(id) {
      const idx = list.findIndex(m => m.id === id); if (idx < 0) return;
      const row = rows.find(r => r.type === 'r' && r.items.includes(idx)); if (!row) return;
      const top = scroller.scrollTop, H = scroller.clientHeight;
      if (row.y < top) scroller.scrollTop = row.y - 4; else if (row.y + row.h > top + H) scroller.scrollTop = row.y + row.h - H + 4;
      render();
    }

    /* ---- 分類：本機（W7 bin_tags：人物／場景／地點＋bin 任務的拍攝日期）＋AI 自訂（bin_tags.json 的 custom，AI 在對話裡用 --custom 寫回）。
       tags＝{media:{id:{place,people,faces,scene,date}}, groups:{person,scene,place,date}, custom:{active, dims:[{id,label,groups:[{id,label,n,media}]}], new:[…]}|null}
       st.cat＝'person'｜'scene'｜'place'｜'date'｜'c:<AI 維度 id>'｜''（不分組）；分頁列＝收藏｜最近｜全部｜該維度的各分類 ---- */
    let tags = null, tagsBusy = false, tagsErr = '', tagsProg = null, tagsSeq = 0, tagsAgain = false, tagsNote = '', tagsNoteT = 0;
    const tstEl = $('.rb-tst'), tabsEl = $('.rb-tabs'), nbEl = $('.rb-nb'), aiBtn = $('.rb-ai'), dimBtn = $('.rb-dimb');
    const LOCAL = [['person', TX.dimPerson, TX.hintPerson], ['scene', TX.dimScene, TX.hintScene], ['place', TX.dimPlace, TX.hintPlace]];
    const GOPTS = [['kind', TX.gKind], ['used', TX.gUsed], ['date', TX.gDate], ['orient', TX.gOri], ['folder', TX.gFolder], ['device', TX.gDevice]].concat(LOCAL.map(x => [x[0], x[1]]), [['', TX.none]]);
    const cdims = () => (tags && tags.custom && Array.isArray(tags.custom.dims)) ? tags.custom.dims : [];
    const cdim = cat => /^c:/.test(cat || '') ? cdims().find(d => 'c:' + d.id === cat) || null : null;
    function memb(id, cat) {
      const c = cdim(cat); if (c) { for (const g of c.groups) if (g.media.includes(id)) return [g.id]; return []; }
      const t = tags && tags.media && tags.media[id]; if (!t) return [];
      if (cat === 'place') return t.place ? [t.place] : []; if (cat === 'scene') return t.scene || []; if (cat === 'date') return t.date ? [t.date] : [];
      return (t.people || []).concat(t.faces ? ['f_' + t.faces] : []);
    }
    const inCat = (id, cat, g) => memb(id, cat).includes(g);
    const groupsOf = cat => { const c = cdim(cat); if (c) return c.groups; return (tags && tags.groups && tags.groups[cat]) || []; };
    const catGrouping = () => !!(st.cat && !st.cg && !st.lib && tags);
    function catOf(id) { const ms = memb(id, st.cat); const gs = groupsOf(st.cat); for (const g of gs) if (ms.includes(g.id)) return g.id; return '_'; }   /* 主分類＝在分類清單裡排最前面的那一個（一支素材可屬多類，分組顯示只放一次） */
    function catIdx(id) { const g = catOf(id); const i = groupsOf(st.cat).findIndex(x => x.id === g); return i < 0 ? 1e6 : i; }
    const gLabel = g => g.id === '_new' ? TX.newGroup : g.id === 'nodate' ? TX.noTime : g.label;
    function catName(g) { const x = groupsOf(st.cat).find(y => y.id === g); return x ? gLabel(x) : TX.noArea; }
    function catSub(g) { const x = groupsOf(st.cat).find(y => y.id === g); return x ? (x.range || x.sub || '') : ''; }
    function dimName(g) { const c = cdim(g); if (c) return c.label; const l = GOPTS.find(x => x[0] === g); return l ? l[1] : TX.none; }
    function fixCat() {   /* 選的 AI 維度不見了（AI 清掉分類）＝回預設類型；AI 的維度之後才進來時，tags 還沒載入先不動 */
      if (/^c:/.test(st.gby || '') && tags && !cdim(st.gby)) { st.gby = undefined; gbyAuto = false; }
      syncCat();
    }
    let renaming = false;   /* 分頁正在改名：背景更新（AI 寫回輪詢、重算完成）先不重畫分頁，免得輸入框被換掉；改完再畫 */
    function renderTabs() {
      if (renaming) return;
      const gs = st.cat ? groupsOf(st.cat) : [];
      if (st.cg && !gs.some(g => g.id === st.cg)) st.cg = '';
      const ai = !!cdim(st.cat), on = (x) => String(!!x);
      const tb = (t, ic, nm, tip) => '<button type="button" class="rb-tab ico" data-t="' + t + '" aria-pressed="' + on(st.lib === t) + '" title="' + esc(tip) + '" aria-label="' + esc(nm) + '">' + ic + '</button>';
      let h = tb('fav', IC.bm, TX.fav, TX.favTip) + tb('recent', IC.clock, TX.recent, TX.recentTip) + '<span class="rb-tsep"></span>' +
        '<button type="button" class="rb-tab" data-t="all" aria-pressed="' + on(!st.lib && !st.cg) + '">' + TX.all + '</button>';
      h += gs.map(g => '<button type="button" class="rb-tab rb-chip' + (ai && g.id !== '_new' ? ' ai' : '') + '" data-g="' + esc(g.id) + '" aria-pressed="' + on(!st.lib && st.cg === g.id) + '" title="' + esc([g.sub, g.range].filter(Boolean).join(LC.t('reel.x.bin.006')) + (g.fixed || g.id === '_new' ? '' : (g.sub || g.range ? '\n' : '') + TX.renameTip)) + '">' +
        (g.thumb ? '<img alt="" src="' + esc(fileUrl(g.thumb)) + '">' : '') + '<b>' + esc(gLabel(g)) + '</b><i>' + g.n + '</i></button>').join('');
      if (st.cat && !gs.length) h += '<span class="rb-sub" style="align-self:center;padding:0 8px">' + esc(tagsBusy ? TX.tagBusy : tagsErr ? TX.tagErr : st.cat === 'scene' ? TX.sceneNeedAi : TX.tagNone) + '</span>';
      tabsEl.innerHTML = h;
      tabsEl.querySelectorAll('img').forEach(im => im.addEventListener('error', () => im.remove(), { once: true }));   /* CSP script-src-attr 'none'：不能再用行內 onerror */
      dimBtn.querySelector('b').textContent = dimName(gb());
      renderNb();
    }
    const renderChips = renderTabs;   /* 舊名（W7） */
    function renderNb() {   /* AI 分類之後又加了素材：提示一條，點〔AI分類〕再問一次 */
      const n = tags && tags.custom && cdim(st.cat) ? (tags.custom.new || []).length : 0;
      nbEl.hidden = !n; if (n) nbEl.querySelector('span').innerHTML = '<b>' + fmt(TX.newBannerA, { n }) + '</b>' + TX.newBannerB;
    }
    function setStatus() {
      tstEl.classList.toggle('err', !!tagsErr && !tagsBusy);
      tstEl.textContent = tagsBusy ? (tagsProg && tagsProg.n ? fmt(TX.tagProg, tagsProg) : TX.tagBusy) : tagsErr ? TX.tagErr : tagsNote;
      tstEl.title = tagsErr && !tagsBusy ? fmt(TX.tagErrTip, { e: tagsErr }) : '';
      root.dataset.tags = tagsBusy ? 'busy' : tagsErr ? 'err' : tags ? 'done' : '';   /* 給 reeltest w7／bin 等分類完成 */
    }
    function applyTags(j, fromAi) {
      const before = fromAi && tags && tags.custom ? new Map(media.map(m => [m.id, memb(m.id, st.cat).join()])) : null;
      tags = { media: j.media || {}, groups: j.groups || {}, custom: j.custom || null };
      if (fromAi && tags.custom && st.gby === undefined && cdim('c:' + tags.custom.active)) { st.gby = 'c:' + tags.custom.active; gbyAuto = true; st.cg = ''; st.lib = ''; }   /* AI 剛寫回：只有使用者從沒手選過分組才自動切到它的維度；選過就不動（只用「剛剛更新」「N 支新素材還沒分類」提示） */
      fixCat(); renderTabs(); applyFilter();
      if (fromAi) {
        clearTimeout(tagsNoteT); tagsNote = TX.updated; setStatus(); tagsNoteT = setTimeout(() => { tagsNote = ''; setStatus(); }, 4000);
        for (const m of media) { if (before && before.get(m.id) === memb(m.id, st.cat).join()) continue; const n = nodes.get(m.id); if (n) { n.classList.remove('flash'); void n.offsetWidth; n.classList.add('flash'); } }
      }
    }
    let tagsSig = '';
    async function loadTags(fromAi) {
      if (!media.length || !(window.APP && window.APP.call)) return;
      if (tagsBusy) { tagsAgain = tagsAgain || (fromAi ? 'ai' : true); return; }
      const seq = ++tagsSeq; tagsBusy = true; tagsErr = ''; tagsProg = null; setStatus(); if (st.cat && !tags) renderTabs();
      let j; try { j = await call('reel_bintags', {}); } catch (e) { j = { error: String(e && e.message || e) }; }
      if (seq !== tagsSeq) return;
      tagsBusy = false; if (j && j.xmp_notice && store.xmpNotice) store.xmpNotice({ xmp: { notice: j.xmp_notice } });   /* 0.5.87：素材資料夾唯讀＝分析紀錄改寫專案（吐司一次，字在 shell.js XMP_TX） */
      const sig = j && j.ok && j.media ? JSON.stringify([j.media, j.groups, j.custom]) : '';
      if (sig && sig === tagsSig && tags) { /* 跟畫面上的一樣：不重排（背景重算／輪詢不要把格子換掉） */ } else if (sig) { tagsSig = sig; applyTags(j, fromAi === true); } else if (j && j.running) tagsAgain = tagsAgain || (fromAi ? 'ai' : true); else if (!(j && j.mock)) tagsErr = (j && j.error) || LC.t('reel.bin.s.loadTags.01');
      setStatus(); if (st.cat) renderTabs();
      if (tagsAgain) { const a = tagsAgain === 'ai'; tagsAgain = false; setTimeout(() => loadTags(a), j && j.running ? 1500 : 0); }
    }
    tstEl.addEventListener('click', () => { if (tagsErr && !tagsBusy) loadTags(); });
    if (window.APP && window.APP.on) window.APP.on('reel:progress', x => {
      if (!x) return;
      if (x.kind === 'tags' && x.state === 'progress' && x.n) { tagsProg = { i: x.i || 0, n: x.n }; if (tagsBusy) setStatus(); }
      else if (x.kind === 'tags' && x.state === 'custom') loadTags(true);   /* AI 用 bin_tags.py --custom 寫回了（main.js 輪詢 bin_tags.json） */
      else if (x.kind === 'faces' && x.state === 'done') loadTags();          /* 臉部偵測做完：人物分類跟著更新 */
    });
    tabsEl.addEventListener('click', e => {
      const b = e.target.closest('.rb-tab'); if (!b || b.querySelector('input')) return;
      const t = b.dataset.t;
      if (t === 'fav' || t === 'recent') { st.lib = st.lib === t ? '' : t; st.cg = ''; if (st.lib) libLoad(); }
      else if (t === 'all') { st.lib = ''; st.cg = ''; }
      else { st.lib = ''; st.cg = st.cg === b.dataset.g ? '' : b.dataset.g; }
      renderTabs(); applyFilter(); renderFoot(); scroller.scrollTop = 0;
    });
    function renameChip(c) {
      const g = groupsOf(st.cat).find(x => x.id === c.dataset.g); if (!g || g.fixed || g.id === '_new' || c.querySelector('input')) return;
      const b = c.querySelector('b'), inp = document.createElement('input'); inp.value = g.label; inp.setAttribute('aria-label', TX.renameAria);
      b.replaceWith(inp); inp.focus(); inp.select(); renaming = true;
      let done = false;
      const fin = async ok => {
        if (done) return; done = true; renaming = false; const nm = inp.value.trim(), cat = st.cat, cd = cdim(cat);
        if (!ok || nm === g.label) { renderTabs(); return; }
        g.label = nm || g.label; renderTabs(); if (catGrouping()) layout(true);
        const rn = cd ? { kind: 'custom', dim: cd.id, id: g.id, name: nm } : { kind: cat, id: g.id, name: nm };
        const j = await call('reel_bintags', { rename: rn }).catch(e => ({ error: String(e) }));
        if (j && j.ok && j.media) { applyTags(j); if (catGrouping()) layout(true); } else if (j && j.error && store.toast) store.toast(fmt(TX.renameFail, { e: j.error }));
      };
      inp.addEventListener('keydown', e => { e.stopPropagation(); if (e.key === 'Enter') { e.preventDefault(); fin(true); } else if (e.key === 'Escape') { e.preventDefault(); fin(false); } });
      inp.addEventListener('blur', () => fin(true));
      inp.addEventListener('click', e => e.stopPropagation());
    }
    tabsEl.addEventListener('dblclick', e => { const c = e.target.closest('.rb-chip'); if (c) { e.preventDefault(); renameChip(c); } });
    tabsEl.addEventListener('contextmenu', e => { const c = e.target.closest('.rb-chip'); if (c) { e.preventDefault(); renameChip(c); } });

    /* ---- 〔AI分類〕：main.js bin_ai 幫使用者在右欄對話框（或終端機）送出「幫我分類素材」；沒有可用的 AI＝反灰 ---- */
    let aiOk = false, aiChkAt = 0;
    async function aiCheck(force) {
      if (!force && Date.now() - aiChkAt < 3000) return; aiChkAt = Date.now();
      let j = null; try { j = await call('bin_ai', { check: true }); } catch (e) { j = null; }
      aiOk = !!(j && j.avail); aiBtn.setAttribute('aria-disabled', String(!aiOk)); aiBtn.title = aiOk ? TX.aiTip : ((j && j.why) || TX.aiOff);
    }
    async function aiGo() {
      await aiCheck(true); if (!aiOk) { if (store.toast) store.toast(aiBtn.title); return; }
      let j = null; try { j = await call('bin_ai', {}); } catch (e) { j = { error: String(e && e.message || e) }; }
      if (!(j && j.ok) && store.toast) store.toast((j && j.error) || TX.aiOff);
    }
    aiBtn.addEventListener('click', aiGo); nbEl.querySelector('button').addEventListener('click', aiGo);
    root.addEventListener('mouseenter', () => aiCheck());

    /* ---- 收藏／最近使用（B-2，回饋 #16）：存使用者設定（main.js lib_get／lib_set，跨專案）；素材以檔案完整路徑記 ---- */
    let lib = { fav: [], recent: [] }, libT = 0;
    const normK = k => String(k || '').replace(/\\/g, '/');
    const keyOf = m => normK(m.abs || m.rel);
    const libNorm = a => (Array.isArray(a) ? a : []).map(x => ({ key: normK(x.key), name: x.name || base(x.key), exists: x.exists !== false }));
    const libTake = j => { if (j && j.ok) lib = { fav: libNorm(j.fav && j.fav.bin), recent: libNorm(j.recent && j.recent.bin).slice(0, 12) }; };
    function libHas(w, m) { const k = keyOf(m); return !!k && lib[w].some(x => x.key === k); }
    function libOrder() { const ix = new Map(lib.recent.map((x, i) => [x.key, i])); return m => { const i = ix.get(keyOf(m)); return i == null ? 1e6 : i; }; }
    function libChanged() { refreshUsed(); if (st.lib) applyFilter(); renderFoot(); }
    async function libLoad() { let j = null; try { j = await call('lib_get', { kind: 'bin' }); } catch (e) { j = null; } libTake(j); libChanged(); }
    async function libSet(m, o) { let j = null; try { j = await call('lib_set', Object.assign({ kind: 'bin', key: m.abs || m.rel }, o)); } catch (e) { j = null; } libTake(j); libChanged(); }
    function libFav(m) {   /* 先改畫面再存（不等 IPC） */
      const k = keyOf(m), on = libHas('fav', m);
      lib.fav = on ? lib.fav.filter(x => x.key !== k) : lib.fav.concat([{ key: k, name: base(k), exists: true }]); libChanged();
      libSet(m, { fav: !on });
    }
    function libRecent(m) { const k = keyOf(m); lib.recent = [{ key: k, name: base(k), exists: true }].concat(lib.recent.filter(x => x.key !== k)).slice(0, 12); clearTimeout(libT); libT = setTimeout(() => libSet(m, { recent: true }), 50); }

    /* ---- 彈出層：⋯ 篩選排序／依▾ 分類方式／加入素材 ---- */
    let pop = null;
    function popClose() { if (!pop) return; pop.el.hidden = true; pop.btn.setAttribute('aria-expanded', 'false'); pop = null; }
    function popOpen(sel, btn) {
      const was = pop && pop.el === $(sel); popClose(); if (was) return;
      const el2 = $(sel); el2.hidden = false; btn.setAttribute('aria-expanded', 'true'); pop = { el: el2, btn };
      const rr = root.getBoundingClientRect(), br = btn.getBoundingClientRect();
      const top = br.bottom - rr.top + 4; el2.style.top = top + 'px'; el2.style.maxHeight = Math.max(160, rr.height - top - 6) + 'px';   /* 面板矮（直式版面右上）時彈出層自己捲 */
      const w = el2.offsetWidth; el2.style.left = Math.max(6, Math.min(br.left - rr.left, rr.width - w - 6)) + 'px';
      const f = el2.querySelector('button[aria-checked="true"],button,input,select'); if (f) f.focus({ preventScroll: true });
    }
    document.addEventListener('mousedown', e => { if (pop && !pop.el.contains(e.target) && !pop.btn.contains(e.target)) popClose(); }, true);
    root.addEventListener('keydown', e => { if (e.key === 'Escape' && pop) { const b = pop.btn; popClose(); b.focus(); e.preventDefault(); e.stopPropagation(); } }, true);
    function renderDimPop() {
      const mi = (v, l, hint) => '<button type="button" class="rb-mi" role="menuitemradio" data-cat="' + esc(v) + '" aria-checked="' + (gb() === v) + '"><span class="ck">' + (gb() === v ? IC.check : '') + '</span>' + esc(l) + (hint ? '<em>' + esc(hint) + '</em>' : '') + '</button>';
      let h = GOPTS.slice(0, 6).map(([k, l]) => mi(k, l, '')).join('') + '<hr><div class="rb-pt">' + TX.secCat + '</div>' + LOCAL.map(([k, l, hint]) => mi(k, l, hint)).join('');
      if (cdims().length) h += cdims().map(d => mi('c:' + d.id, d.label, fmt(TX.hintN, { n: d.groups.filter(g => g.id !== '_new').length }))).join('');
      h += '<hr>' + mi('', TX.none, '');
      $('.rb-dimpop').innerHTML = h;
    }
    dimBtn.addEventListener('click', () => { renderDimPop(); popOpen('.rb-dimpop', dimBtn); });
    $('.rb-dimpop').addEventListener('click', e => {
      const b = e.target.closest('.rb-mi'); if (!b) return;
      st.gby = b.dataset.cat; gbyAuto = false; syncCat(); st.cg = ''; st.lib = ''; persist(); popClose(); dimBtn.focus();
      renderTabs(); applyFilter(); renderFoot(); scroller.scrollTop = 0; ensureDevices();
    });
    const treeBtn = $('.rb-tree');
    function syncTree() { treeBtn.setAttribute('aria-pressed', String(treeOn())); }
    treeBtn.addEventListener('click', () => { st.tree = !st.tree; persist(); syncTree(); renderTabs(); applyFilter(); renderFoot(); scroller.scrollTop = 0; });
    syncTree();
    $('.rb-fbtn').addEventListener('click', () => popOpen('.rb-fpop', $('.rb-fbtn')));
    $('.rb-addb').addEventListener('click', () => popOpen('.rb-addpop', $('.rb-addb')));

    /* ---- 滑過資訊卡（停 0.5 秒；取代原本的長 title） ---- */
    const hc = $('.rb-hc'); let hcT = 0, hcId = '';
    function hcHide() { clearTimeout(hcT); hcT = 0; hcId = ''; hc.hidden = true; }
    function tagNames(id, cat) { const gs = groupsOf(cat); return memb(id, cat).map(g => { const x = gs.find(y => y.id === g); return x ? (cat === 'place' && x.sub ? LC.t('reel.x.bin.008', { name: gLabel(x), sub: x.sub + '' }) : gLabel(x)) : ''; }).filter(Boolean).join('・'); }
    function hcShow(n) {
      if (pd && pd.active) return;
      const m = store.media ? store.media(n.dataset.id) : media.find(x => x.id === n.dataset.id), d = m && info.get(m.id); if (!d) return;
      const row = (k, v) => v ? '<dt>' + esc(k) + '</dt><dd>' + esc(v) + '</dd>' : '';
      const t = d.t ? new Date(d.t) : null, p2 = v => String(v).padStart(2, '0');
      const shot = t ? t.getFullYear() + '-' + p2(t.getMonth() + 1) + '-' + p2(t.getDate()) + ' ' + p2(t.getHours()) + ':' + p2(t.getMinutes()) : '';
      const w = m.disp_w || m.w, h = m.disp_h || m.h;
      const spec = [ORI_T[d.orient], w && h ? w + '×' + h : '', isVid(m) && m.fps ? fpsTxt(m.fps) + (m.vfr ? ' VFR' : '') : '', m.codec ? String(m.codec).toUpperCase() : ''].filter(Boolean).join('・');
      const sc = [d.score != null ? String(Math.round(d.score * 10) / 10) : '', d.voice ? TX.hcVoice : '', isVid(m) && m.has_audio === false ? TX.hcMute : ''].filter(Boolean).join('・');
      const note = String((d.bestInc && d.bestInc.note) || d.notes || '').split(/[；;　]/)[0].slice(0, 90);   /* VLM 描述第一句（後面是技術旗標） */
      hc.innerHTML = '<b>' + esc(d.name) + '</b><dl>' + row(TX.hcShot, shot) + row(TX.hcDevice, m.device || '') + row(TX.hcSpec, spec) + row(TX.hcPlace, tags ? tagNames(m.id, 'place') : '') +
        row(TX.hcPeople, tags ? tagNames(m.id, 'person') : '') + row(TX.hcScene, tags ? tagNames(m.id, 'scene') : '') + row(TX.hcScore, sc) + '</dl>' + (note ? '<p>' + esc(note) + '</p>' : '') + '<div class="ft">' + esc(TX.hcFoot) + '</div>';
      hc.hidden = false;
      const r = n.getBoundingClientRect(), sr = scroller.getBoundingClientRect(), W = Math.min(window.innerWidth, Math.round(sr.right) + 6), H = Math.min(window.innerHeight, Math.round(sr.bottom) + 6), cw = hc.offsetWidth, ch = hc.offsetHeight;   /* 以素材庫可視範圍為界（view 比可視區寬時不被右側 AI 欄蓋住） */
      window.TLSHARED.placeFloating(hc, n, { prefer: 'right', within: { left: 6, top: 6, right: W - 6, bottom: H - 6 } });   /* A0：共用定位（素材庫範圍內，並避開監視器） */
    }
    sizer.addEventListener('click', e => {   /* 分組標頭：點一下折疊／展開 */
      const h = e.target.closest('.rb-gh'); if (!h || !h.dataset.fk) return;
      if (/^tree\|/.test(h.dataset.fk)) { const p = h.dataset.fk.slice(5); if (p === '/') return; if (tOpen.has(p)) tOpen.delete(p); else tOpen.add(p); tOpenTouched = true; persist(); layout(false); return; }
      if (fold.has(h.dataset.fk)) fold.delete(h.dataset.fk); else fold.add(h.dataset.fk);
      layout(false);
    });
    sizer.addEventListener('mouseover', e => { const n = e.target.closest('.rb-c,.rb-l'); if (!n || hcId === n.dataset.id) return; hcHide(); hcId = n.dataset.id; hcT = setTimeout(() => hcShow(n), 500); });
    sizer.addEventListener('mouseout', e => { const n = e.target.closest('.rb-c,.rb-l'); if (n && !n.contains(e.relatedTarget)) hcHide(); });
    sizer.addEventListener('mousedown', hcHide, true);
    scroller.addEventListener('scroll', hcHide, { passive: true });

    // 篩選、排序、顯示（⋯ 彈出層；等寬分段鈕，回饋 #27）
    let qT = 0;
    qIn.addEventListener('input', () => { clearTimeout(qT); qT = setTimeout(() => { st.q = qIn.value.trim(); applyFilter(); scroller.scrollTop = 0; }, 120); });
    root.querySelectorAll('.rb-seg').forEach(seg => seg.addEventListener('click', e => {
      const b = e.target.closest('button'); if (!b) return; const k = seg.dataset.k, v = b.dataset.v;
      if (k === 'voice') st[k] = !!v; else if (k === 'dir') st.dir = +v; else st[k] = v;
      if (k === 'sort') st.dir = v === 'name' ? 1 : -1;
      syncBar(); persist();
      if (k === 'view' || k === 'size') layout(true); else { applyFilter(); scroller.scrollTop = 0; }
    }));
    root.querySelectorAll('select[data-k]').forEach(s => s.addEventListener('change', () => { st[s.dataset.k] = s.value; syncBar(); persist(); applyFilter(); scroller.scrollTop = 0; }));
    const minIn = $('input[data-k="min"]');
    minIn.addEventListener('input', () => { st.min = +minIn.value; syncBar(); applyFilter(); });
    $('.rb-fclr').addEventListener('click', () => { clearFilters(); popClose(); });
    function clearFilters() { Object.assign(st, FILT0); st.q = ''; st.cg = ''; st.lib = ''; qIn.value = ''; syncBar(); renderTabs(); persist(); applyFilter(); renderFoot(); }
    function syncBar() {
      const val = k => k === 'voice' ? (st[k] ? '1' : '') : k === 'dir' ? String(st.dir) : String(st[k]);
      root.querySelectorAll('.rb-seg').forEach(seg => seg.querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', String(val(seg.dataset.k) === b.dataset.v))));
      root.querySelectorAll('select[data-k]').forEach(s => { s.value = st[s.dataset.k]; });
      minIn.value = st.min; $('.rb-minv').textContent = st.min ? st.min : '—';
      const dt = TX.dirTxt[st.sort] || ['↑', '↓'];
      { const d1 = $('.rb-seg[data-k="dir"] button[data-v="-1"]'), d2 = $('.rb-seg[data-k="dir"] button[data-v="1"]'); d1.title = d1.ariaLabel = TX.dirDown + LC.t('reel.x.bin.004') + dt[1]; d2.title = d2.ariaLabel = TX.dirUp + LC.t('reel.x.bin.004') + dt[0]; d1.setAttribute('aria-label', d1.title); d2.setAttribute('aria-label', d2.title); }
      const sz = $('.rb-size'); sz.hidden = sz.previousElementSibling.hidden = st.view !== 'grid';
      const fb = $('.rb-fbtn'), nf = nFilt(); let dot = fb.querySelector('.dot');
      if (nf && !dot) { dot = document.createElement('span'); dot.className = 'dot'; fb.appendChild(dot); } else if (!nf && dot) dot.remove();
      fb.title = nf ? LC.t('reel.x.bin.005', { label: TX.more, n: nf + '' }) : TX.more;
    }

    // store 事件
    store.on('data', () => { rebuildData(); applyFilter(); ensureDevices(); });
    store.on('story', () => { rebuildUsed(); if (st.used) applyFilter(); else refreshUsed(); });
    /* 故事變了只更新可見格的徽章（不重建 DOM、不重載縮圖，避免閃爍） */
    function refreshUsed() {
      for (const [k, n] of nodes) {
        const m = store.media ? store.media(k) : media.find(x => x.id === k); const d = info.get(k); if (!m || !d) continue;
        const bd = badges(m, d);
        const set = (sel, h) => { const x = n.querySelector(sel); if (x && x.innerHTML !== h) x.innerHTML = h; };
        set('.rb-bd.bl', bd.bl);
        if (n.classList.contains('rb-c')) { set('.rb-bd.tl', bd.tl); set('.rb-bd.tr', bd.tr); }
        else { const rt = n.querySelector('.rb-rt'); if (rt) { rt.querySelectorAll('.rb-b.u,.rb-fv').forEach(x => x.remove()); rt.insertAdjacentHTML('afterbegin', bd.tl + bd.tr); } }
        const sb = n.querySelector('.rb-star'); if (sb) { const on = libHas('fav', m); sb.setAttribute('aria-pressed', String(on)); sb.title = on ? TX.unstar : TX.star; sb.setAttribute('aria-label', sb.title); }
        decorate(n, m, d);
      }
    }
    /* 外框快捷鍵（reel.html 檔頭表）：Enter＝bin.append、⌘F／／＝bin.search */
    if (typeof store.act === 'function') {
      store.act('bin.append', () => { if (store.sel && store.sel.kind === 'media' && media.some(m => m.id === store.sel.id)) { addToStory(store.sel.id); return true; } return false; });
      store.act('bin.search', () => { qIn.focus(); qIn.select(); return true; });
      /* 給時間軸（R6）共用同一套入出點規則：store.run('bin.clipFor', mediaId) → 片段物件（沒有 id） */
      store.act('bin.clipFor', id => { const m = media.find(x => x.id === id); return m ? clipFor(m) : null; });
    }
    store.on('proxy', () => refreshUsed());   /* 背景代理進度：只更新縮圖角落徽章（#7） */
    store.on('select', () => { refreshSel(); if (store.sel && store.sel.kind === 'media' && root.contains(document.activeElement) === false) scrollToId(store.sel.id); });

    let tagsT = 0;
    store.on('data', () => { renderFoot(); loadAudio(); clearTimeout(tagsT); tagsT = setTimeout(loadTags, 400); });
    syncBar(); rebuildData(); applyFilter(); renderFoot(); loadAudio(); renderTabs(); setStatus(); tagsT = setTimeout(loadTags, 400); libLoad(); aiCheck(true); ensureDevices();

    return {
      el: root,
      focusSearch() { qIn.focus(); qIn.select(); },
      add: addToStory,
      clipFor: id => { const m = media.find(x => x.id === id); return m ? clipFor(m) : null; },
      visible: () => list.map(m => m.id),
      tags: () => tags, reloadTags: loadTags, tagsBusy: () => tagsBusy,
      lib: () => lib, libLoad, aiCheck, aiOk: () => aiOk,
      state: st,
    };
  }

  window.ReelBin = { mount };
})();
