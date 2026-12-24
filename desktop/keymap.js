/* 快捷鍵鍵位表（2026-11-04 K1）：編輯器 preview.html（<script src>）與 main.js（require → keymap_get 給專案設定「系統設定」）共用，資料只有這一份。
   INFO＝動作名稱 → [說明, 總覽區域 p 播放與時間軸／c 片段與選取／t 逐字稿／r 短片特有, （選填）同功能的選單項目名稱]（順序＝總覽與對照表的順序）
   REEL＝短片（reel.html）也用的共用動作；短片特有動作＝區域 r。短片的動作函式表在 reel/shell.js 的 REEL_FN（2026-11-07 作者：一個軟體只記一套鍵）
   KEYMAPS＝{ pr: Premiere 慣例（預設）, fcp: Final Cut Pro 慣例, cc: CapCut 慣例 }：動作 → 按鍵描述陣列（'mod+k'、'shift+delete'、'='；mod＝Ctrl／⌘，依實體鍵位）
   動作的函式在 preview.html 的 ACTION_FN；現用鍵位存在 main.js 設定 S.keymap（keymap_get／keymap_set） */
(function (root) {
  const INFO = {
    play: ['播放／暫停', 'p'], jklRev: ['倒播（J K L）', 'p'], jklStop: ['停（J K L）', 'p'], jklFwd: ['播放／加速（J K L）', 'p'],
    frameBack: ['上一幀', 'p'], frameFwd: ['下一幀', 'p'], prevEdit: ['上一個接點', 'p'], nextEdit: ['下一個接點', 'p'],   /* kacha-54：短片監視器有變形框（選到字卡／字幕／片段框）時，這四個鍵＝微移 1px、Shift 10px（reel/shell.js 先問 gz.nudge）；訪談沒有變形框＝照原本 */
    volUp: ['主音量 +5', 'p'], volDown: ['主音量 −5', 'p'], home: ['跳到開頭', 'p'], end: ['跳到結尾', 'p'], markIn: ['設入點', 'p'], markOut: ['設出點', 'p'], clearIO: ['清除入點與出點', 'p'],
    monSwitch: ['切換聽主混音／聽多軌（訪談監視器；等響度只在比較時）', 'p', '切換主混音／多軌'],   /* S0（2026-12-04）：播控列〔主混音｜多軌〕同一個動作 */
    famPrev: ['上一個子專案（停在同一時間點）', 'p', '上一個子專案'], famNext: ['下一個子專案（停在同一時間點）', 'p', '下一個子專案'], famTalk: ['回訪談（停在同一時間點）', 'p', '回訪談'],   /* famnav（2026-12-04 作者） */
    zoomIn: ['放大（以播放頭為中心）', 'p'], zoomOut: ['縮小（以播放頭為中心）', 'p'], zoomFit: ['整條時間軸（雙擊時間尺也可）', 'p'], tlBig: ['時間軸放大／還原（時間軸變高、監視器變小；再按回原本）', 'p'],   /* tlbig（2026-12-14）：兩個面板同一顆鈕＋同一個鍵 */
    solo: ['獨奏選取的音軌', 'p'], mute: ['靜音選取的音軌（沒選＝主音量靜音）', 'p'], hide: ['隱藏聽不到的音軌', 'p'], lock: ['鎖定／解除鎖定選取的軌道', 'p'],
    magnet: ['磁鐵吸附 開／關（拖曳時按住 Alt 暫停）', 'p'], reload: ['重載預覽', 'p'], handoff: ['匯出到剪輯軟體', 'p', '輸出…'], save: ['存檔（立即寫入並存一份手動版本）', 'p', '存檔'], captions: ['顯示字幕 開／關（監視器與輸出）', 'p'], help: ['快捷鍵總覽', 'p'],
    toolSel: ['選取工具', 'c'], toolRazor: ['剃刀工具（點片段切開）', 'c'], split: ['在播放頭切開', 'c'], selPlayhead: ['選取播放頭下的片段', 'c'],
    del: ['刪除選取的片段（短片：留下空白；訪談：後面補上）；逐字稿＝剪掉選取的字', 'c'], rippleDel: ['波紋刪除：刪除選取的片段並往前補（短片；訪談同 刪除）', 'c'],   /* reelgap（2026-12-05 作者）：照 Premiere——Delete 留空、Shift+Delete 波紋；FCP 相反 */
    extract: ['擷取：刪除入點到出點（後面補上）', 'c'], lift: ['提昇：刪除入點到出點（本軟體沒有空隙，與擷取同效果）', 'c'],
    selectAll: ['全選：逐字稿＝全部字、時間軸＝全部片段（選了影像軌只選那軌）', 'c'], deselect: ['取消選取', 'c'], cam: ['換機位', 'c'],
    restoreSeam: ['恢復接點（這段與下一段）', 'c'], trimMode: ['拖邊緣模式切換：調整接點↔剪除／加回（拖到一半也可以按）', 'c'],
    seamL: ['選取的接點左移 1 幀（先用上／下一個接點選接點）', 'c'], seamR: ['選取的接點右移 1 幀', 'c'], seamL5: ['選取的接點左移 5 幀', 'c'], seamR5: ['選取的接點右移 5 幀', 'c'],
    seamExtend: ['延伸：選取的接點移到播放頭', 'c'], cutHead: ['剪到播放頭：剪掉這段的開頭～播放頭', 'c'], cutTail: ['剪到播放頭：剪掉播放頭～這段的結尾', 'c'], keepClip: ['標記為手動保留', 'c'], undo: ['復原', 'c'], redo: ['重做', 'c'],
    find: ['搜尋逐字稿（Enter 下一個、Shift+Enter 上一個、Esc 關）；影片剪輯＝搜尋素材庫', 't'], restoreWords: ['恢復被剪的字', 't'],
    subIn: ['字幕起點設到播放頭', 's'], subOut: ['字幕終點設到播放頭', 's'],   /* subui1：區域 s＝只在字幕／翻譯版面（訪談頁的精簡模式）作用；那裡不剪片，I／O 拿來對時 */
    nudgeL: ['選取的片段往前移一個位置', 'r'], nudgeR: ['選取的片段往後移一個位置', 'r'], prevClip: ['選上一段', 'r'], nextClip: ['選下一段', 'r'], append: ['素材庫選取的素材加到尾端', 'r'],
    cropCenter: ['構圖置中', 'r'], cropFace: ['構圖臉部置中', 'r'], platform: ['平台介面模擬（關／IG／抖音）', 'r'],
    duplicate: ['複製片段（接在後面）', 'r'], cut: ['剪下片段（拷貝到片段剪貼簿＋刪除，一個復原點；⌘V 可貼回）', 'r'], copy: ['拷貝片段', 'r'], paste: ['貼上片段（插在播放頭的接點）', 'r'], pasteAttrs: ['貼上屬性（構圖、速度、調色…）', 'r'], exportReel: ['輸出（平台、比例、封面、MP4）', 'r', '輸出…'],
    kfToggle: ['關鍵影格：在播放頭加／刪（播放頭上有就刪；沒有就加在打開的面板那幾個屬性）', 'r'], kfPrev: ['上一個關鍵影格', 'r'], kfNext: ['下一個關鍵影格', 'r'],
    gotoClip: ['跳到第 N 段（多機位正片：1～9＝換機位，數字跟訪談一樣）', 'r'], edgePrev: ['上一個接點（有變形框時也照跳，不微移）', 'r'], edgeNext: ['下一個接點（有變形框時也照跳，不微移）', 'r'],
    capHide: ['隱藏／取消隱藏選取的字幕', 'r'],
    layStd: ['版面：標準', 'r'], layVert: ['版面：直式剪輯（監視器最左整高、時間軸右下）', 'r'], voFocus: ['口白區放大／縮小（蓋住右欄與時間軸，只留監視器；錄製中也能按，Esc 仍是停止）', 'r']   /* vlayout（2026-11-18 作者）：同全域列「版面」選單；只在短片頁 */   /* #9-A（W11b，2026-11-17 作者）：短片 1～9 跳段、Premiere 鍵位的 ; ' 跳接點（訪談 Premiere 的 ; ' 是提昇／擷取，所以短片另立動作；FCP 的 ; ' 本來就是 prevEdit／nextEdit） */   /* P2b：只在短片頁（區域 r） */
  };
  const REEL = ['play', 'jklRev', 'jklStop', 'jklFwd', 'frameBack', 'frameFwd', 'prevEdit', 'nextEdit', 'home', 'end', 'markIn', 'markOut', 'clearIO', 'split', 'del', 'rippleDel', 'selectAll', 'deselect', 'undo', 'redo', 'zoomIn', 'zoomOut', 'zoomFit', 'tlBig', 'toolSel', 'toolRazor', 'selPlayhead', 'find', 'reload', 'trimMode', 'hide', 'magnet', 'help', 'save', 'captions', 'cutHead', 'cutTail', 'seamExtend', 'solo', 'mute', 'famPrev', 'famNext', 'famTalk'];   /* #9-A（W11b）：Q／W／E、S／M 短片也用（跟訪談同一套）；solob：fix87 拿掉的 Solo（S）加回來（只管監視器） */
  const inReel = a => REEL.indexOf(a) >= 0 || !!(INFO[a] && INFO[a][1] === 'r'), inTalk = a => !(INFO[a] && /^[rs]$/.test(INFO[a][1]));
  /* subui1：字幕／翻譯版面（訪談頁精簡模式）用得到的動作＝區域 s＋訪談動作扣掉剪片／機位／軌道類（R1：精簡模式在指令層就擋掉，不只藏按鈕） */
  const SUB_OFF = ['markIn', 'markOut', 'clearIO', 'extract', 'lift', 'cam', 'toolRazor', 'split', 'selPlayhead', 'del', 'rippleDel', 'restoreSeam', 'trimMode', 'seamL', 'seamR', 'seamL5', 'seamR5', 'seamExtend', 'cutHead', 'cutTail', 'keepClip', 'restoreWords', 'magnet', 'solo', 'mute', 'hide', 'lock', 'handoff', 'famPrev', 'famNext', 'famTalk', 'monSwitch'];
  const inSub = a => !!(INFO[a] && INFO[a][1] === 's') || (inTalk(a) && SUB_OFF.indexOf(a) < 0);
  const OWN = ['solo', 'mute', 'hide', 'lock', 'reload', 'handoff', 'help', 'restoreSeam', 'seamL', 'seamR', 'seamL5', 'seamR5', 'seamExtend', 'cutHead', 'cutTail', 'keepClip', 'find', 'restoreWords', 'volUp', 'volDown', 'trimMode', 'append', 'cropCenter', 'cropFace', 'platform', 'exportReel', 'captions', 'capHide', 'layStd', 'layVert', 'voFocus', 'famPrev', 'famNext', 'famTalk', 'monSwitch'];   /* 本軟體特有（Premiere／FCP 沒有對應預設鍵） */
  const DIGITS = ['1', '2', '3', '4', '5', '6', '7', '8', '9'];
  const REEL_KEYS = { tlBig: ['`'],   /* Premiere「最大化面板」同鍵；三套鍵位共用（FCP／CapCut 沒佔用） */
    nudgeL: [','], nudgeR: ['.'], prevClip: ['['], nextClip: [']'], append: ['enter'], cropCenter: ['shift+c'], cropFace: ['f'], platform: ['p'],
    duplicate: ['mod+d'], cut: ['mod+x'], copy: ['mod+c'], paste: ['mod+v'], pasteAttrs: ['mod+alt+v'], exportReel: ['mod+e'],
    kfToggle: ['alt+k'], kfPrev: ['shift+['], kfNext: ['shift+]'], gotoClip: DIGITS, layStd: ['mod+alt+1'], layVert: ['mod+alt+2'], voFocus: ['mod+alt+f'], capHide: ['shift+e'] };   /* P2b 關鍵影格（CapCut 加／刪關鍵影格是 Alt+K 一類；[ ] 已是上一段／下一段，加 Shift＝上／下一個關鍵影格）；兩套都沒用到這三個鍵 */   /* 短片特有：兩套相同（1／2 跟訪談的換機位同鍵，兩邊不同頁面不衝突） */
  const KEYMAPS = {
    pr: { play: ['space'], jklRev: ['j'], jklStop: ['k'], jklFwd: ['l'], frameBack: ['left'], frameFwd: ['right'], prevEdit: ['up'], nextEdit: ['down'], volUp: ['mod+up'], volDown: ['mod+down'], home: ['home'], end: ['end'],
      markIn: ['i'], markOut: ['o'], clearIO: ['mod+shift+x'], zoomIn: ['=', 'shift+='], zoomOut: ['-'], zoomFit: ['\\'], solo: ['s'], mute: ['m'], hide: ['h'], lock: ['shift+l'], reload: ['f5'], handoff: ['mod+e'], save: ['mod+s'], help: ['shift+/', 'f1'],
      toolSel: ['v'], toolRazor: ['c', 'b'], split: ['mod+k'], selPlayhead: ['d'], del: ['delete', 'backspace'], rippleDel: ['shift+delete'], extract: ["'"], lift: [';'], selectAll: ['mod+a'], deselect: ['escape'], cam: DIGITS,
      restoreSeam: ['shift+z'], seamL: ['alt+left'], seamR: ['alt+right'], seamL5: ['alt+shift+left'], seamR5: ['alt+shift+right'], seamExtend: ['e'], cutHead: ['q'], cutTail: ['w'], keepClip: ['shift+k'], undo: ['mod+z'], redo: ['mod+shift+z', 'mod+y'], find: ['mod+f'], restoreWords: ['r'], trimMode: ['tab'],
      magnet: ['n'],                                                 /* Premiere 的吸附是 S（本軟體 S＝獨奏）→ 用 FCP 的 N，兩套同鍵 */
      captions: ['shift+t'],                                         /* 2026-11-08：顯示字幕（T＝Text；Shift+C 已是短片構圖置中），兩套同鍵 */
      edgePrev: [';'], edgeNext: ["'"],                              /* #9-A：短片 ; ' 跳接點（只在短片頁；訪談頁 ; ' 仍是提昇／擷取） */
      monSwitch: ['shift+m'],                                        /* S0：切換主混音／多軌（M＝靜音同一家；兩套鍵位表都還沒用到 Shift+M） */
      famPrev: ['mod+alt+left'], famNext: ['mod+alt+right'], famTalk: ['mod+alt+up'],   /* famnav：⌘⌥←→／⌘⌥↑（Windows Ctrl+Alt），兩套同鍵 */
      subIn: ['i'], subOut: ['o'],                                   /* subui1：字幕版面的 I／O（訪談的入點／出點在那裡關掉） */
      ...REEL_KEYS },
    fcp: { play: ['space'], jklRev: ['j'], jklStop: ['k'], jklFwd: ['l'], frameBack: ['left'], frameFwd: ['right'],
      prevEdit: ['up', ';'], nextEdit: ['down', "'"],               /* 不同：FCP 的 ; ' 也是上／下一個接點 */
      volUp: ['mod+up'], volDown: ['mod+down'], home: ['home'], end: ['end'], markIn: ['i'], markOut: ['o'], clearIO: ['alt+x'],
      zoomIn: ['mod+=', 'mod+shift+='], zoomOut: ['mod+-'],          /* 不同：FCP ⌘+／⌘- 縮放 */
      zoomFit: ['shift+z'],                                          /* 不同：FCP Shift+Z＝整條 */
      solo: ['alt+s'],                                               /* 不同：FCP ⌥S 獨奏 */
      mute: ['alt+m'],                                               /* 不同：FCP 的 M 是標記（本軟體沒有標記功能）→ 靜音加 alt */
      hide: ['alt+h'],                                               /* 不同：FCP 的 H 是手形工具 → 本軟體特有鍵加 alt */
      lock: ['shift+l'], reload: ['f5'], handoff: ['mod+e'], save: ['mod+s'], help: ['shift+/', 'f1'],   /* 2026-11-08：Ctrl+S＝存檔（兩頁共用）、交棒輸出改 Ctrl+E＝短片 exportReel 同鍵（訪談頁只認 handoff、短片頁只認 exportReel，不衝突） */
      toolSel: ['a'],                                                /* 不同：FCP A＝選取工具 */
      toolRazor: ['b'],                                              /* 不同：FCP B＝刀片（C 是選片段，剃刀只用 B） */
      split: ['mod+b'],                                              /* 不同：FCP ⌘B＝在播放頭切開 */
      selPlayhead: ['c'],                                            /* 不同：FCP C＝選取播放頭下的片段 */
      del: ['shift+delete'], rippleDel: ['delete', 'backspace'],     /* 不同：FCP 的 Delete＝波紋刪除、Shift+Delete＝換成空白（reelgap） */
      extract: ["alt+'"], lift: ['alt+;'],                           /* 不同：' ; 在 FCP 是跳接點 → 刪入出點範圍加 alt */
      selectAll: ['mod+a'], deselect: ['escape'], cam: DIGITS,
      restoreSeam: ['alt+shift+z'],                                  /* 不同：Shift+Z 被「整條」用掉 → 恢復接點改 ⌥⇧Z */
      seamL: ['alt+left'], seamR: ['alt+right'], seamL5: ['alt+shift+left'], seamR5: ['alt+shift+right'],   /* 與 Premiere 相同（FCP 沒有 ⌥← 的預設功能） */
      seamExtend: ['shift+x', 'e'],                                  /* FCP ⇧X＝延伸編輯到播放頭；E 為與 Premiere 一致的備用鍵 */
      cutHead: ['q'], cutTail: ['w'],                                /* FCP 的 Q／W 是連接／插入（本軟體沒有）→ 沿用 Premiere 的 Q／W */
      keepClip: ['shift+k'], undo: ['mod+z'],
      redo: ['mod+shift+z'],                                         /* 不同：FCP 沒有 ⌘Y */
      find: ['mod+f'],
      restoreWords: ['alt+r'],                                       /* 不同：FCP 的 R 是範圍選取工具 → 加 alt */
      trimMode: ['tab'], magnet: ['n'], captions: ['shift+t'], monSwitch: ['shift+m'], famPrev: ['mod+alt+left'], famNext: ['mod+alt+right'], famTalk: ['mod+alt+up'], subIn: ['i'], subOut: ['o'], ...REEL_KEYS }   /* 磁鐵吸附＝FCP 的 N；顯示字幕 Shift+T 兩套同鍵 */
  };
  /* cc＝CapCut 桌面版（剪映國際版）慣例（2026-12-08 作者）：以 Premiere 為底，只覆蓋跟 CapCut 不同的動作。來源只有第三方整理頁（capcut.com 沒有公開的快捷鍵列表，見 內部開發報告）；CapCut 沒有的 Atro 特有動作沿用 Premiere 並避開衝突 */
  KEYMAPS.cc = Object.assign({}, KEYMAPS.pr, {
    zoomIn: ['mod+=', 'mod+shift+='], zoomOut: ['mod+-'], zoomFit: ['shift+z'],   /* CapCut：Ctrl／⌘ ＋ = － 縮放、Shift+Z 適合視窗 */
    solo: ['alt+s'], mute: ['alt+m'], hide: ['alt+h'],                  /* CapCut 沒有這三個鍵（M＝標記）→ 加 alt，同 FCP 做法 */
    toolSel: ['a'], toolRazor: ['b'], split: ['mod+b'],                 /* CapCut：A 選取、B 刀片、Ctrl／⌘B 分割 */
    redo: ['mod+shift+z', 'mod+y'], clearIO: ['alt+x'],
    restoreSeam: ['alt+shift+z'],                                       /* Shift+Z 被「整條」用掉 */
    restoreWords: ['alt+r'], captions: ['shift+t'],
    kfPrev: ['alt+j'], kfNext: ['alt+l'], pasteAttrs: ['mod+shift+v']   /* CapCut：⌥J／⌥L 上下一個關鍵影格（只有一個來源）、Ctrl／⌘+Shift+V 貼上屬性 */
  });
  const NAME = { pr: 'Premiere Pro', fcp: 'Final Cut Pro', cc: 'CapCut' };
  const HIDE = ['shift+=', 'mod+shift+=', 'mod+y'];   /* 備用鍵：照樣有作用，提示只列主要的 */
  function label(d, mac) {   /* 'mod+shift+z' → Ctrl+Shift+Z／⌘⇧Z */
    if (d === 'shift+/') return '?'; const ps = String(d).split('+'); const k = ps.pop();
    const nm = { space: TX('km.x.009', '空白'), up: '↑', down: '↓', left: '←', right: '→', escape: 'Esc', delete: 'Delete', backspace: 'Backspace', home: 'Home', end: 'End', tab: 'Tab', enter: 'Enter', pageup: 'PgUp', pagedown: 'PgDn', insert: 'Ins' }[k] || (k.length === 1 || /^f\d+$/.test(k) ? k.toUpperCase() : k);
    return ps.map(p => p === 'mod' ? (mac ? '⌘' : 'Ctrl+') : p === 'alt' ? (mac ? '⌥' : 'Alt+') : p === 'shift' ? (mac ? '⇧' : 'Shift+') : '').join('') + nm;
  }
  function labels(map, a, mac) { if (a === 'cam' || a === 'gotoClip') return '1～9'; return ((KEYMAPS[map] || {})[a] || []).filter(k => HIDE.indexOf(k) < 0).map(k => label(k, mac)).join(TX('shared.x.sepSlash', '／')); }
  /* ---- 快捷鍵衝突檢查（資料驅動：讀 KEYMAPS，不寫死鍵位表；選單 accelerator 由 main.js 用 menuAccels 收集後傳入）---- */
  const ROLE_ACCEL = {   /* 選單 role 內建的鍵（Electron 預設）：soft＝編輯選單的標準鍵（輸入框用，頁面 keydown 先處理）→ 只列警告 */
    zoomIn: [['mod+=', 0], ['mod+shift+=', 0]], zoomOut: [['mod+-', 0], ['mod+shift+-', 0]], resetZoom: [['mod+0', 0]],
    undo: [['mod+z', 1]], redo: [['mod+shift+z', 1]], cut: [['mod+x', 1]], copy: [['mod+c', 1]], paste: [['mod+v', 1]], selectAll: [['mod+a', 1]],
    hide: [['mod+h', 0]], hideOthers: [['mod+alt+h', 0]], quit: [['mod+q', 0]], minimize: [['mod+m', 0]], close: [['mod+w', 0]]
  };
  const ROLE_PLAT = { hide: 'mac', hideOthers: 'mac', quit: 'mac', minimize: 'mac' };   /* 只有 Mac 的 role 才有預設鍵 */
  const RESERVED = [   /* 瀏覽器／系統保留鍵 → 警告 */
    ['mod+w', '關閉視窗／分頁'], ['mod+r', '重新整理'], ['mod+shift+r', '強制重新整理'], ['f5', '重新整理'], ['f11', '全螢幕'], ['f12', '開發人員工具'], ['mod+shift+i', '開發人員工具'], ['mod+t', '新分頁'], ['mod+l', '網址列'],
    ['mod+q', 'Mac：結束 App', 'mac'], ['mod+h', 'Mac：隱藏 App', 'mac'], ['mod+alt+h', 'Mac：隱藏其他', 'mac'], ['mod+m', 'Mac：最小化', 'mac'], ['mod+tab', 'Mac：切換 App', 'mac'], ['mod+space', 'Mac：Spotlight', 'mac'],
    ['alt+f4', 'Windows：關閉視窗', 'win'], ['alt+tab', 'Windows：切換視窗', 'win']
  ];
  const TX = (k, zh, p) => { const L = root && root.LC; if (L && L.has && L.has(k)) return L.t(k, p); return p ? zh.replace(/\{(\w+)\}/g, (m, n) => p[n]) : zh; };   /* 頁面有 LC 就照介面語言；main.js require 時沒有＝繁中 */
  const RWHY = { '關閉視窗／分頁': 'km.x.010', '重新整理': 'km.x.011', '強制重新整理': 'km.x.012', '全螢幕': 'km.x.013', '開發人員工具': 'km.x.014', '新分頁': 'km.x.015', '網址列': 'km.x.016', 'Mac：結束 App': 'km.x.017', 'Mac：隱藏 App': 'km.x.018', 'Mac：隱藏其他': 'km.x.019', 'Mac：最小化': 'km.x.020', 'Mac：切換 App': 'km.x.021', 'Mac：Spotlight': 'km.x.022', 'Windows：關閉視窗': 'km.x.023', 'Windows：切換視窗': 'km.x.024' };   /* 保留鍵說明（繁中原文 → 語言檔鍵） */
  const whyT = w => (RWHY[w] ? TX(RWHY[w], w) : w), acLabel = ac => (ac.role ? TX('km.x.008', '{label}（選單內建鍵）', { label: ac.label }) : ac.label);
  const plat = p => (/^(mac|darwin)/i.test(String(p || '')) ? 'mac' : 'win');
  const ORDER = ['mod', 'alt', 'shift'], ALIAS = { esc: 'escape', del: 'delete', return: 'enter', plus: '=', ' ': 'space' };
  function accelToDesc(acc) {   /* Electron accelerator 'CmdOrCtrl+Shift+O' → 'mod+shift+o'（Ctrl 與 Cmd 都算 mod；兩個一起＝ctrl+cmd 不會跟任何鍵位相等） */
    const ps = String(acc).split('+').map(x => x.trim()).filter(Boolean); const m = {}; let key = '', both = 0;
    for (const p of ps) { const l = p.toLowerCase();
      if (/^(cmdorctrl|commandorcontrol)$/.test(l)) m.mod = 1; else if (/^(ctrl|control|cmd|command|meta|super)$/.test(l)) { if (m.mod) both = 1; m.mod = 1; } else if (/^(alt|option)$/.test(l)) m.alt = 1; else if (l === 'shift') m.shift = 1; else key = ALIAS[l] || l; }
    return (both ? 'ctrl+' : '') + ORDER.filter(x => m[x]).map(x => x + '+').join('') + key;
  }
  function menuAccels(tpl, platform) {   /* 走訪選單樣板 → [{k, label, soft}]；含 role 內建鍵（i18nfix：選單照介面語言，main.js 另補 zh＝繁中標籤，比對 INFO[a][2] 用它） */
    const P = plat(platform), out = [];
    const walk = (L, path) => (L || []).forEach(it => { if (!it) return; const lb = (path ? path + '＞' : '') + (it.label || it.role || '');
      if (it.accelerator) out.push({ k: accelToDesc(it.accelerator), label: lb, soft: false });
      else if (it.role && ROLE_ACCEL[it.role] && (!ROLE_PLAT[it.role] || ROLE_PLAT[it.role] === P)) for (const [k, soft] of ROLE_ACCEL[it.role]) out.push({ k, label: lb, role: 1, soft: !!soft });
      if (Array.isArray(it.submenu)) walk(it.submenu, it.label || it.role || ''); });
    walk(tpl, ''); return out;
  }
  function keyConflicts(name, platform, accels, maps) {   /* → [{level:'衝突'|'警告', keys, actions, note}]；keys 用 label 顯示（Mac ⌘／Windows Ctrl） */
    const P = plat(platform), mac = P === 'mac', km = (maps || KEYMAPS)[name]; if (!km) return []; const out = [], by = new Map();
    for (const [a, ks] of Object.entries(km)) for (const k of ks) { if (!by.has(k)) by.set(k, []); if (by.get(k).indexOf(a) < 0) by.get(k).push(a); }
    const L = k => label(k, mac), nm = a => (INFO[a] ? TX('shared.x.paren', '{a}（{b}）', { a: a, b: INFO[a][0].replace(/[（(].*/, '') }) : a);
    const clash = as => as.filter(inTalk).length > 1 || as.filter(inReel).length > 1 || as.filter(inSub).length > 1;   /* 訪談頁與短片頁各自檢查（短片特有鍵只在短片頁作用） */
    for (const [k, as] of by) if (as.length > 1 && clash(as)) out.push({ level: '衝突', keys: L(k), actions: as, note: TX('km.x.001', '同一套鍵位裡 {list} 綁同一個鍵', { list: as.map(nm).join(TX('shared.x.sepList', '、')) }) });
    const got = new Set();
    for (const ac of accels || []) { const as = (by.get(ac.k) || []).filter(a => !(INFO[a] && INFO[a][2] && String(ac.zh || ac.label).endsWith(INFO[a][2]))); if (!as.length) continue; const id = ac.k + '|' + ac.label; const lab = acLabel(ac); if (got.has(id)) continue; got.add(id);
      out.push({ level: ac.soft ? '警告' : '衝突', keys: L(ac.k), actions: as, note: ac.soft ? TX('km.x.003', '選單「{label}」也用這個鍵，視窗有焦點時選單會先吃掉（編輯選單標準鍵，頁面先處理，通常無礙）', { label: lab }) : TX('km.x.002', '選單「{label}」也用這個鍵，視窗有焦點時選單會先吃掉', { label: lab }) }); }
    for (const [k, why, only] of RESERVED) { if (only && only !== P) continue; const as = by.get(k); if (as) out.push({ level: '警告', keys: L(k), actions: as, note: TX('km.x.004', '與系統／瀏覽器保留鍵相同（{why}）', { why: whyT(why) }) }); }
    return out;
  }
  /* 鍵盤事件 → 'mod+alt+shift+鍵'（訪談 preview.html 與短片 reel/shell.js 共用）；字母數字與符號依實體鍵位（ev.code），Mac ⌥ 打出特殊字也對得到 */
  const KEY_CODE = { Minus: '-', Equal: '=', BracketLeft: '[', BracketRight: ']', Backslash: '\\', IntlBackslash: '\\', Semicolon: ';', Quote: "'", Comma: ',', Period: '.', Slash: '/', Backquote: '`', NumpadAdd: '=', NumpadSubtract: '-', Space: 'space' };
  const KEY_NAME = { ' ': 'space', arrowup: 'up', arrowdown: 'down', arrowleft: 'left', arrowright: 'right', esc: 'escape', del: 'delete' };
  const KEY_SHIFTED = { '?': '/', '+': '=', '_': '-', '"': "'", ':': ';', '|': '\\', '<': ',', '>': '.' };   /* 合成事件沒有 code 時：Shift 打出來的符號換回原鍵 */
  function keyDesc(ev) {
    const c = ev.code || '', m = /^Key([A-Z])$/.exec(c) || /^Digit(\d)$/.exec(c) || /^Numpad(\d)$/.exec(c); let k = m ? m[1].toLowerCase() : KEY_CODE[c], sh = ev.shiftKey;
    if (!k) { const e = String(ev.key || ''); if (e.length === 1 && KEY_SHIFTED[e]) { k = KEY_SHIFTED[e]; sh = true; } else k = KEY_NAME[e.toLowerCase()] || e.toLowerCase(); }
    if (!k || /^(control|shift|alt|meta|os|altgraph|unidentified)$/.test(k)) return '';
    return ((ev.ctrlKey || ev.metaKey) ? 'mod+' : '') + (ev.altKey ? 'alt+' : '') + (sh ? 'shift+' : '') + k;
  }
  const IDX = {};
  function actionOf(map, d, page) {   /* 按鍵描述 → 動作名稱；page＝'reel'（短片頁）或省略（訪談頁）：同鍵綁兩個動作時取這頁用得到的那個 */
    const only = page === 'reel' ? inReel : page === 'sub' ? inSub : inTalk, key = map + '|' + (page || ''); let m = IDX[key];
    if (!m) { m = IDX[key] = new Map(); for (const [a, ks] of Object.entries(KEYMAPS[map] || {})) if (only(a)) for (const k of ks) m.set(k, a); }
    return m.get(d) || null;
  }
  /* ---- 「我的」鍵位（2026-11-08 作者）：main.js 存 S.keymap_custom = { base: 'pr'|'fcp'|'cc', over: { 動作: [鍵…] } }（只存跟底稿不同的動作；[]＝這個動作沒有鍵）
     setCustom(def) 把合成後的表放進 KEYMAPS.custom（main.js、訪談、短片三處都呼叫同一個），之後 actionOf／labels／keyConflicts 用 'custom' 就跟 pr／fcp 一樣 ---- */
  NAME.custom = '我的';
  const BASES = ['pr', 'fcp', 'cc'];
  let CUSTOM = null;
  const uniq = ks => ks.filter((k, i) => typeof k === 'string' && k && ks.indexOf(k) === i);
  function compose(def) {   /* 底稿＋覆蓋表 → 完整鍵位表（新物件） */
    if (!def || BASES.indexOf(def.base) < 0) return null; const b = KEYMAPS[def.base], m = {};
    for (const a of Object.keys(b)) m[a] = b[a].slice();
    for (const [a, ks] of Object.entries(def.over || {})) if (INFO[a] && Array.isArray(ks)) m[a] = uniq(ks);
    return m;
  }
  function setCustom(def) {
    const m = compose(def); for (const k of Object.keys(IDX)) if (k.indexOf('custom|') === 0) delete IDX[k];
    if (m) { KEYMAPS.custom = m; CUSTOM = { base: def.base, over: JSON.parse(JSON.stringify(def.over || {})) }; } else { delete KEYMAPS.custom; CUSTOM = null; }
    return !!m;
  }
  const getCustom = () => (CUSTOM ? JSON.parse(JSON.stringify(CUSTOM)) : null);
  const sameKs = (x, y) => x.length === y.length && x.every((k, i) => k === y[i]);
  function diffOver(base, m) { const b = KEYMAPS[base] || {}, over = {}; for (const a of Object.keys(INFO)) { const x = m[a] || [], y = b[a] || []; if (!sameKs(x, y)) over[a] = x.slice(); } return over; }
  const clashes = (a, b) => (inTalk(a) && inTalk(b)) || (inReel(a) && inReel(b)) || (inSub(a) && inSub(b));   /* 同一頁都用得到才算搶同一個鍵（訪談頁／短片頁分開，同 keyConflicts） */
  const onPage = page => (page === 'reel' ? inReel : page === 'sub' ? inSub : inTalk);
  function startDef(name) { if (name === 'custom' && CUSTOM) return getCustom(); return { base: BASES.indexOf(name) >= 0 ? name : 'pr', over: {} }; }
  const STD = [['mod+c', 'copy', '拷貝'], ['mod+v', 'paste', '貼上'], ['mod+x', 'cut', '剪下'], ['mod+z', 'undo', '復原'], ['mod+shift+z', 'redo', '重做'], ['mod+a', 'selectAll', '全選'], ['mod+s', 'save', '存檔']];   /* 系統標準鍵：可以改，但要警告 */
  /* 綁之前的檢查：會擠掉誰（同頁）、選單 accelerator、系統保留鍵／標準鍵 → { lost:[動作], menu:[選單名稱], warn:[說明] } */
  function bindCheck(name, action, key, platform, accels) {
    const m = KEYMAPS[name] || {}, P = plat(platform), lost = [], menu = [], warn = [];
    for (const b of Object.keys(m)) if (b !== action && (m[b] || []).indexOf(key) >= 0 && clashes(action, b)) lost.push(b);
    for (const ac of accels || []) if (ac.k === key && !(INFO[action] && INFO[action][2] && String(ac.zh || ac.label).endsWith(INFO[action][2])) && menu.indexOf(acLabel(ac)) < 0) menu.push(acLabel(ac));
    for (const [k, why, only] of RESERVED) if (k === key && (!only || only === P)) warn.push(TX('km.x.005', '系統／瀏覽器保留鍵（{why}）', { why: whyT(why) }));
    for (const [k, a, why] of STD) if (k === key && a !== action) { const wy = TX('km.short.' + a, why); warn.push(TX('km.x.006', '系統標準鍵（{why}）：改掉後這個鍵在時間軸上不再是{why}', { why: wy })); }
    return { lost, menu, warn };
  }
  /* 綁鍵 → { def, lost, orphan }：old 省略＝加上這個鍵；old 是字串＝把那個鍵換成 key；old＝null＝這個動作只剩 key。同頁搶到的動作失去這個鍵（orphan＝因此一個鍵都沒有的） */
  function rebind(name, action, key, old) {
    if (!INFO[action] || !key) return null; const def = startDef(name), m = compose(def), lost = [];
    for (const b of Object.keys(m)) if (b !== action && m[b].indexOf(key) >= 0 && clashes(action, b)) { m[b] = m[b].filter(k => k !== key); lost.push(b); }
    let ks = (m[action] || []).slice();
    if (old === null) ks = [key]; else if (typeof old === 'string' && ks.indexOf(old) >= 0) ks[ks.indexOf(old)] = key; else ks.push(key);
    m[action] = uniq(ks); def.over = diffOver(def.base, m);
    return { def, lost, orphan: lost.filter(b => !m[b].length) };
  }
  function unbindKey(name, key, page) {   /* 清除這個鍵（只清這一頁用得到的動作） → { def, lost } */
    const def = startDef(name), m = compose(def), only = onPage(page), lost = [];
    for (const b of Object.keys(m)) if (only(b) && m[b].indexOf(key) >= 0) { m[b] = m[b].filter(k => k !== key); lost.push(b); }
    def.over = diffOver(def.base, m); return { def, lost };
  }
  const unbound = (name, page) => Object.keys(INFO).filter(a => onPage(page)(a) && !((KEYMAPS[name] || {})[a] || []).length);   /* 沒有鍵的動作（這一頁） */
  const SHORT = { play: '播放', jklRev: '倒播', jklStop: '停', jklFwd: '正播', frameBack: '上一幀', frameFwd: '下一幀', prevEdit: '上接點', nextEdit: '下接點', volUp: '音量＋', volDown: '音量−', famPrev: '上子專案', famNext: '下子專案', famTalk: '回訪談', monSwitch: '切主混音／多軌', home: '開頭', end: '結尾',
    markIn: '入點', markOut: '出點', clearIO: '清入出點', zoomIn: '放大', zoomOut: '縮小', zoomFit: '整條', tlBig: '放大時間軸', solo: '獨奏', mute: '靜音', hide: '藏音軌', lock: '鎖軌', magnet: '吸附', reload: '重載', handoff: '匯出', save: '存檔', captions: '字幕', capHide: '藏字幕', help: '總覽',
    toolSel: '選取', toolRazor: '剃刀', split: '切開', selPlayhead: '選片段', del: '剪掉', extract: '擷取', lift: '提昇', selectAll: '全選', deselect: '取消選', cam: '機位', restoreSeam: '恢復接點', trimMode: '拖法',
    seamL: '接點←', seamR: '接點→', seamL5: '接點←5', seamR5: '接點→5', seamExtend: '延伸', cutHead: '剪前段', cutTail: '剪後段', keepClip: '保留', undo: '復原', redo: '重做', find: '搜尋', restoreWords: '恢復字', subIn: '起點', subOut: '終點',
    nudgeL: '前移', nudgeR: '後移', prevClip: '上一段', nextClip: '下一段', append: '加到尾', cropCenter: '置中', cropFace: '臉置中', platform: '平台', duplicate: '複製', cut: '剪下', copy: '拷貝', paste: '貼上', pasteAttrs: '貼屬性', exportReel: '輸出', kfToggle: '關鍵影格', kfPrev: '上關鍵影格', kfNext: '下關鍵影格', gotoClip: '跳段', edgePrev: '上接點', edgeNext: '下接點' };   /* 鍵盤圖鍵帽上的短名（hover 看完整說明） */

  /* ---- 匯入 Premiere（.kys）／Final Cut Pro（.commandset）自訂快捷鍵 → 「我的」（以來源為底、蓋上對到的鍵） ----
     PR_MAP／FCP_MAP：對方的指令名稱 → 本軟體動作（可多個）；對不上的忽略。help／find 等本軟體特有動作不對（保留本軟體的鍵） */
  const PR_MAP = {
    'cmd.transport.toggleplay': 'play', 'cmd.transport.shuttle.left': 'jklRev', 'cmd.transport.shuttle.stop': 'jklStop', 'cmd.transport.shuttle.right': 'jklFwd',
    'cmd.transport.step.back': 'frameBack', 'cmd.transport.step.forward': 'frameFwd', 'cmd.tlnav.prev.edit': 'prevEdit', 'cmd.tlnav.next.edit': 'nextEdit',
    'cmd.transport.sequence.start': 'home', 'cmd.transport.sequence.end': 'end', 'cmd.common.setin': 'markIn', 'cmd.common.setout': 'markOut',
    'cmd.zoom.in': 'zoomIn', 'cmd.zoom.out': 'zoomOut', 'cmd.tlnav.zoomto.sequence': 'zoomFit', 'cmd.tools.01pointer': 'toolSel', 'cmd.tools.06razor': 'toolRazor',
    'cmd.sequence.razorateditline': 'split', 'cmd.tlnav.select.clip.at.playhead': 'selPlayhead', 'cmd.edit.clear': 'del', 'cmd.edit.rippledelete': 'rippleDel', 'cmd.timeline.ripple.delete': 'rippleDel',
    'cmd.sequence.extract': 'extract', 'cmd.sequence.lift': 'lift', 'cmd.edit.selectall': 'selectAll', 'cmd.edit.deselectall': 'deselect', 'cmd.edit.undo': 'undo', 'cmd.edit.redo': 'redo',
    'cmd.file.save': 'save', 'cmd.file.export.movie': ['handoff', 'exportReel'], 'cmd.sequence.snap': 'magnet', 'cmd.edit.duplicate': 'duplicate', 'cmd.edit.copy': 'copy', 'cmd.edit.paste': 'paste',
    'cmd.edit.pasteattributes': 'pasteAttrs', 'cmd.timeline.nudge.left.one': 'nudgeL', 'cmd.timeline.nudge.right.one': 'nudgeR', 'cmd.tlnav.select.previous.clip': 'prevClip', 'cmd.tlnav.select.next.clip': 'nextClip',
    'cmd.sequence.trimbackward': 'seamL', 'cmd.sequence.trimforward': 'seamR', 'cmd.sequence.trimbackwardmany': 'seamL5', 'cmd.sequence.trimforwardmany': 'seamR5',
    'cmd.sequence.extendselectededittoplayhead': 'seamExtend', 'cmd.sequence.rippletrimpreviousedittoplayhead': 'cutHead', 'cmd.sequence.rippletrimnextedittoplayhead': 'cutTail',
    'cmd.multicam.choosenocut.camera1': 'cam', 'cmd.multicam.choosenocut.camera2': 'cam', 'cmd.multicam.choosenocut.camera3': 'cam', 'cmd.multicam.choosenocut.camera4': 'cam', 'cmd.multicam.choosenocut.camera5': 'cam',
    'cmd.multicam.choosenocut.camera6': 'cam', 'cmd.multicam.choosenocut.camera7': 'cam', 'cmd.multicam.choosenocut.camera8': 'cam', 'cmd.multicam.choosenocut.camera9': 'cam' };
  const FCP_MAP = {   /* Final Cut Pro 指令編輯器的指令 ID（同功能的別名都列） */
    PlayPause: 'play', PlayReverse: 'jklRev', Stop: 'jklStop', StopPlayback: 'jklStop', PlayForward: 'jklFwd', StepBackward: 'frameBack', PreviousFrame: 'frameBack', StepForward: 'frameFwd', NextFrame: 'frameFwd',
    PreviousEdit: 'prevEdit', GoToPreviousEdit: 'prevEdit', NextEdit: 'nextEdit', GoToNextEdit: 'nextEdit', GoToBeginning: 'home', JumpToStart: 'home', GoToEnd: 'end', JumpToEnd: 'end',
    SetSelectionStart: 'markIn', SetRangeStart: 'markIn', SetSelectionEnd: 'markOut', SetRangeEnd: 'markOut', ZoomIn: 'zoomIn', ZoomOut: 'zoomOut', ZoomToFit: 'zoomFit',
    SelectToolArrowOrRangeSelection: 'toolSel', SelectToolSelect: 'toolSel', SelectArrowTool: 'toolSel', SelectToolBlade: 'toolRazor', SelectBladeTool: 'toolRazor', BladeTool: 'toolRazor',
    Blade: 'split', AddEdit: 'split', SelectClipAtPlayhead: 'selPlayhead', SelectClip: 'selPlayhead', Delete: 'del', RippleDelete: 'rippleDel', DeleteSelection: 'del',
    Lift: 'lift', LiftFromPrimaryStoryline: 'lift', Extract: 'extract', SelectAll: 'selectAll', DeselectAll: 'deselect', Undo: 'undo', Redo: 'redo', Save: 'save',
    ShareDefaultDestination: ['handoff', 'exportReel'], ExportMovie: ['handoff', 'exportReel'], ToggleSnapping: 'magnet', Snapping: 'magnet', Duplicate: 'duplicate', Copy: 'copy', Paste: 'paste',
    PasteAttributes: 'pasteAttrs', PasteEffects: 'pasteAttrs', NudgeLeft: 'nudgeL', NudgeRight: 'nudgeR', SelectPreviousClip: 'prevClip', SelectNextClip: 'nextClip', ExtendEditToPlayhead: 'seamExtend', ExtendEdit: 'seamExtend',
    TrimStart: 'cutHead', TrimEnd: 'cutTail' };
  const VK_ADOBE = { 1: 'space', 2: 'backspace', 3: 'tab', 4: 'enter', 5: 'escape', 7: 'f1', 9: 'f2', 10: 'f3', 11: 'f4', 12: 'f5', 13: 'f6', 14: 'f7', 15: 'f8', 16: 'f9', 17: 'f10', 18: 'f11', 19: 'f12',
    35: 'delete', 36: 'home', 37: 'end', 38: 'pageup', 39: 'pagedown', 42: 'left', 43: 'right', 44: 'up', 45: 'down' };   /* .kys Version≥5 的特殊鍵碼（用 Premiere 內附 V4／V6 兩版同指令對照出來；F2～F8、Esc 為推算） */
  const VK_WIN = { 8: 'backspace', 9: 'tab', 13: 'enter', 27: 'escape', 32: 'space', 33: 'pageup', 34: 'pagedown', 35: 'end', 36: 'home', 37: 'left', 38: 'up', 39: 'right', 40: 'down', 45: 'insert', 46: 'delete',
    107: '=', 109: '-', 186: ';', 187: '=', 188: ',', 189: '-', 190: '.', 191: '/', 192: '`', 219: '[', 220: '\\', 221: ']', 222: "'" };   /* .kys Version 4（舊版）＝Windows VK */
  function charKey(c) { if (c === ' ') return ['space', false]; if (KEY_SHIFTED[c]) return [KEY_SHIFTED[c], true]; const l = c.toLowerCase(); return [l, l !== c && /[a-z]/.test(l)]; }
  function kysKey(v, ver) {
    if (v >= 0x80000000) { const c = v - 0x80000000; if (c >= 32 && c < 127) { const ch = String.fromCharCode(c); return /[A-Za-z]/.test(ch) ? [ch.toLowerCase(), false] : charKey(ch); } return null; }   /* 字母一律存大寫，大小寫不代表 Shift */
    if (ver >= 5) return VK_ADOBE[v] ? [VK_ADOBE[v], false] : null;
    if ((v >= 48 && v <= 57) || (v >= 65 && v <= 90)) return [String.fromCharCode(v).toLowerCase(), false]; if (v >= 96 && v <= 105) return [String(v - 96), false]; if (v >= 112 && v <= 123) return ['f' + (v - 111), false];
    return VK_WIN[v] ? [VK_WIN[v], false] : null;
  }
  const xmlText = s => String(s).replace(/&#x([0-9a-f]+);/gi, (_, h) => String.fromCharCode(parseInt(h, 16))).replace(/&#(\d+);/g, (_, d) => String.fromCharCode(+d)).replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&apos;/g, "'").replace(/&amp;/g, '&');
  const descOf = (k, mod, alt, shift) => (mod ? 'mod+' : '') + (alt ? 'alt+' : '') + (shift ? 'shift+' : '') + k;
  function parseKys(text) {   /* Premiere .kys（XML）：只取 global 與時間軸（timeline／sequence）情境 → { entries:[{cmd, key, ctx}], bad:[無法換算的指令] } */
    const t = String(text || ''); if (!/<PremiereData/.test(t)) return { error: '不是 Premiere 的快捷鍵檔（.kys）' };
    const ver = +((/<shortcuts[^>]*Version="(\d+)"/.exec(t) || [])[1] || 5), entries = [], bad = [], re = /<(context\.[\w.]+)[^>]*>([\s\S]*?)<\/\1>/g; let c;
    while ((c = re.exec(t))) { const ctx = c[1].slice(8); if (!/^(global|timeline|sequence)/i.test(ctx)) continue; const ir = /<item\.\d+[^>]*>([\s\S]*?)<\/item\.\d+>/g; let it;
      while ((it = ir.exec(c[2]))) { const b = it[1], g = n => { const m = new RegExp('<' + n.replace(/\./g, '\\.') + '>([\\s\\S]*?)</').exec(b); return m ? xmlText(m[1]).trim() : ''; };
        const cmd = g('commandname'); if (!cmd) continue; const k = kysKey(+g('virtualkey'), ver); if (!k) { bad.push(cmd); continue; }
        entries.push({ cmd, ctx, key: descOf(k[0], g('modifier.ctrl') === 'true' || g('modifier.cmd') === 'true', g('modifier.alt') === 'true', g('modifier.shift') === 'true' || k[1]) }); } }
    return { entries, bad, ver };
  }
  function plist(text) {   /* XML plist → JS（dict／array／string／integer／real／true／false；data／date 當字串） */
    const re = /<(\/?)(dict|array|key|string|integer|real|true|false|data|date)(\s*\/)?>|([^<]+)/g, stack = [], out = { v: undefined }; let m, cur = null, txt = '';
    const put = v => { const top = stack[stack.length - 1]; if (!top) { out.v = v; return; } if (Array.isArray(top.o)) top.o.push(v); else if (top.k != null) { top.o[top.k] = v; top.k = null; } };
    while ((m = re.exec(String(text || '')))) {
      if (m[4] != null) { if (cur) txt += m[4]; continue; } const close = !!m[1], tag = m[2], self = !!m[3];
      if (tag === 'dict' || tag === 'array') { if (self) { put(tag === 'dict' ? {} : []); continue; } if (!close) stack.push({ o: tag === 'dict' ? {} : [], k: null }); else { const s = stack.pop(); put(s.o); } continue; }
      if (tag === 'true' || tag === 'false') { put(tag === 'true'); continue; }
      if (self) { if (tag === 'key') { const top = stack[stack.length - 1]; if (top) top.k = ''; } else put(''); continue; }
      if (!close) { cur = tag; txt = ''; continue; }
      const v = xmlText(txt); cur = null; txt = '';
      if (tag === 'key') { const top = stack[stack.length - 1]; if (top) top.k = v; } else put(tag === 'integer' || tag === 'real' ? Number(v) : v); }
    return out.v;
  }
  const FCP_CH = { '': 'up', '': 'down', '': 'left', '': 'right', '': 'home', '': 'end', '': 'delete', '': 'pageup', '': 'pagedown', '\u007F': 'backspace', '\u0008': 'backspace', '\t': 'tab', '\r': 'enter', '\u0003': 'enter', '\u001B': 'escape' };
  function parseCommandset(text) {   /* Final Cut Pro .commandset（XML plist）：每個指令的 characterString／modifierMask（NSEvent：shift 1<<17、control 1<<18、option 1<<19、command 1<<20） */
    const t = String(text || ''); if (/^bplist/.test(t)) return { error: '這個 .commandset 是二進位 plist：請用「plutil -convert xml1 檔名」轉成 XML 再匯入' };
    if (!/<plist/.test(t)) return { error: '不是 Final Cut Pro 的指令集（.commandset）' };
    const root = plist(t), entries = [], bad = [];
    const visit = (n, name) => { if (Array.isArray(n)) { n.forEach(x => visit(x, name)); return; } if (!n || typeof n !== 'object') return;
      if (typeof n.characterString === 'string' || typeof n.character === 'string') { const cmd = String(n.commandName || n.command || n.commandID || n.name || name || ''); const ch = n.characterString != null ? n.characterString : n.character, mask = Number(n.modifierMask || n.modifiers || 0);
        const k = FCP_CH[ch] ? [FCP_CH[ch], false] : ch >= '' && ch <= '' ? ['f' + (ch.charCodeAt(0) - 0xF703), false] : ch.length === 1 ? charKey(ch) : null;
        if (!cmd) return; if (!k || (mask & (1 << 18))) { bad.push(cmd); return; }   /* 實體 Control 鍵（⌃）本軟體不分辨 → 略過 */
        entries.push({ cmd, ctx: 'fcp', key: descOf(k[0], !!(mask & (1 << 20)), !!(mask & (1 << 19)), !!(mask & (1 << 17)) || k[1]) }); return; }
      for (const [kk, v] of Object.entries(n)) visit(v, kk); };
    visit(root, ''); return { entries, bad };
  }
  /* 匯入 → { def, report:{ source, base, applied, skipped, skippedNames(前 20), pushed:[{a, key}], actions:{動作:[鍵]} } } 或 { error }
     規則：以來源（pr／fcp）為底；對到的動作＝檔裡的鍵＋（底稿鍵中檔案完全沒用到的，例如 Esc 取消選取）；被搶走鍵的其他動作列在 pushed（本軟體特有動作被擠掉） */
  function importShortcuts(kind, text) {
    const fcp = kind === 'fcp' || kind === 'commandset', P = fcp ? parseCommandset(text) : parseKys(text); if (P.error) return { error: P.error };
    const base = fcp ? 'fcp' : 'pr', MAP = fcp ? FCP_MAP : PR_MAP, m = compose({ base, over: {} }), got = {}, owner = {}, skippedNames = [], fileKeys = new Set(); let applied = 0, skipped = P.bad.length;
    for (const n of P.bad) if (skippedNames.indexOf(n) < 0) skippedNames.push(n);
    const tl = e => (/^(timeline|sequence)/i.test(e.ctx) ? 1 : 0), ents = P.entries.slice().sort((x, y) => tl(y) - tl(x));   /* 時間軸情境優先於 global */
    for (const e of ents) { fileKeys.add(e.key); const to = MAP[e.cmd]; if (!to) { skipped++; if (skippedNames.indexOf(e.cmd) < 0) skippedNames.push(e.cmd); continue; }
      for (const a of [].concat(to)) { if (!INFO[a]) continue; const o = owner[e.key] || []; if (o.some(b => b !== a && clashes(a, b))) { skipped++; continue; }
        if (!got[a]) got[a] = []; if (got[a].indexOf(e.key) < 0) { got[a].push(e.key); applied++; } if (o.indexOf(a) < 0) o.push(a); owner[e.key] = o; } }
    const pushed = [];
    for (const a of Object.keys(got)) if (got[a].every(k => /^\d$/.test(k))) got[a].sort();   /* 換機位 1～9 照順序 */
    for (const a of Object.keys(got)) m[a] = uniq(got[a].concat((m[a] || []).filter(k => !fileKeys.has(k) && !(owner[k] || []).some(b => b !== a && clashes(a, b)))));
    for (const b of Object.keys(m)) if (!got[b]) { const keep = m[b].filter(k => !(owner[k] || []).some(a => clashes(a, b))); for (const k of m[b]) if (keep.indexOf(k) < 0) pushed.push({ a: b, key: k }); m[b] = keep; }
    return { def: { base, over: diffOver(base, m) }, report: { source: fcp ? 'Final Cut Pro' : 'Premiere Pro', base, applied, skipped, skippedNames: skippedNames.slice(0, 20), skippedTotal: skippedNames.length, pushed, actions: got, ver: P.ver } };
  }
  /* ---- vopad（2026-12-02 作者）：口白面板的控制器（藍牙翻頁器、自拍遙控器、腳踏板、鍵盤、遊戲手把）。只在短片頁口白面板讀稿／錄製中作用（reel/shell.js voCtl*），所以不放進 KEYMAPS（那裡的鍵是整頁的，←→ 空白 Home 早有別的動作）。
     訊號＝keyDesc 的按鍵描述（'pageup'、'space'、'audiovolumeup'…）、單獨的修飾鍵 'key:ShiftLeft'、手把 'pad:b14'（按鈕）／'pad:a0-'（搖桿軸方向）。使用者按〔設定控制器〕學到的鍵（learned＝{ 動作:[訊號] }）優先，沒學到的照下面預設 ---- */
  const VOCTL = {
    ACTS: ['voPrev', 'voNext', 'voTop', 'voHold', 'voRecPz'],
    KEYS: { voPrev: ['left', 'up', 'pageup'], voNext: ['right', 'down', 'pagedown'], voTop: ['home'], voHold: ['space', 'enter'], voRecPz: [] },
    PAD: { voPrev: ['pad:b14', 'pad:b12', 'pad:b4', 'pad:a0-', 'pad:a1-'], voNext: ['pad:b15', 'pad:b13', 'pad:b5', 'pad:a0+', 'pad:a1+'], voTop: ['pad:b3'], voHold: ['pad:b0'], voRecPz: [] },
    GUARD: ['b', '.', 'f5'],   /* 簡報翻頁器的黑屏／播放鍵：讀稿／錄製中吃掉不做事（原本是剃刀、後移片段、重載） */
    PRESENTER: ['pageup', 'pagedown', 'b', '.', 'f5']   /* 這次錄製出現過這些鍵（或學過的鍵、手把）＝有控制器在用 → Esc 要連按兩次才停止錄製（翻頁器的 F5／Esc 是同一顆） */
  };
  function voClean(l) { const out = {}; for (const a of VOCTL.ACTS) { const v = l && l[a]; if (Array.isArray(v)) { const k = v.filter(x => typeof x === 'string' && x); if (k.length) out[a] = k; } } return out; }
  function voKeysOf(learned, a) {   /* 這個動作現在吃哪些訊號：學到的＋沒被學走的預設 */
    const l = learned || {}, taken = new Set(); for (const b of VOCTL.ACTS) for (const k of l[b] || []) taken.add(k);
    return (l[a] || []).concat((VOCTL.KEYS[a] || []).concat(VOCTL.PAD[a] || []).filter(k => !taken.has(k)));
  }
  function voAction(learned, sig) { if (!sig) return null; const l = learned || {}; for (const a of VOCTL.ACTS) if ((l[a] || []).indexOf(sig) >= 0) return a; for (const a of VOCTL.ACTS) if ((VOCTL.KEYS[a] || []).indexOf(sig) >= 0 || (VOCTL.PAD[a] || []).indexOf(sig) >= 0) return a; return null; }
  function voSig(ev) { return keyDesc(ev) || (ev.code ? 'key:' + ev.code : ev.keyCode ? 'key:' + ev.keyCode : ''); }
  function voLabel(sig, mac) {
    const s = String(sig || ''); if (/^pad:b\d+$/.test(s)) return '🎮' + s.slice(5); if (/^pad:a\d+[+-]$/.test(s)) return '🎮A' + s.slice(5);
    if (s.indexOf('key:') === 0) return s.slice(4); const nm = { audiovolumeup: 'Vol＋', audiovolumedown: 'Vol−', audiovolumemute: 'Mute', mediaplaypause: '⏯', mediatracknext: '⏭', mediatrackprevious: '⏮' }[s]; return nm || label(s, mac);
  }
  /* i18nfix：頁面（tlshared.js 的 LC 已載入）＝動作說明／短名換成目前介面語言（locales km.act.*／km.short.*）；INFO[a][2]（同功能的選單名，比對用）不動。main.js require 時沒有 LC＝繁中（keymap_get 另外照介面語言給） */
  try { const L = root && root.LC; if (L && L.has && L.has('km.act.play')) { if (L.has('km.x.007')) NAME.custom = L.t('km.x.007'); for (const a of Object.keys(INFO)) if (L.has('km.act.' + a)) INFO[a][0] = L.t('km.act.' + a); for (const a of Object.keys(SHORT)) if (L.has('km.short.' + a)) SHORT[a] = L.t('km.short.' + a); } } catch (e) {}
  const K = { INFO, KEYMAPS, NAME, OWN, HIDE, REEL, inReel, inTalk, inSub, SUB_OFF, label, labels, keyConflicts, menuAccels, accelToDesc, keyDesc, actionOf,
    BASES, SHORT, VOCTL, voClean, voKeysOf, voAction, voSig, voLabel, title: (n, mac) => { const L = root && root.LC; if (L && L.has && L.has('km.title.std')) return n === 'custom' && CUSTOM ? L.t('km.title.mine', { base: NAME[CUSTOM.base] }) : L.t('km.title.std', { name: NAME[n] || n }); return n === 'custom' && CUSTOM ? '我的鍵位（以 ' + NAME[CUSTOM.base] + ' 為底）' : (NAME[n] || n) + ' 慣例'; },   /* i18nfix：頁面照介面語言（km.title.*） */ compose, setCustom, getCustom, diffOver, bindCheck, rebind, unbindKey, unbound, PR_MAP, FCP_MAP, parseKys, parseCommandset, importShortcuts };
  if (typeof module === 'object' && module.exports) module.exports = K; else root.EDITKEYS = K;
})(typeof window !== 'undefined' ? window : this);
