/* 兩個剪輯面板的共用操作核心（2026-11-07 作者：rules.md 第 16 條）：訪談 preview.html 與短片 reel.html 都用 <script src> 載入，資料／邏輯只有這一份。
   fmtTC(s, fps)            時間碼 HH:MM:SS:FF（fps 由呼叫端給：訪談＝專案 fps、短片＝target.fps）
   toastInit(el, onUndo)    吐司容器（role=status、aria-live、滑鼠移上暫停倒數）；onUndo(名稱)＝按〔復原〕鈕時呼叫
   toast(m, o) / toastHide() 吐司（U1：堆疊最多 3 則、依字數 4～10 秒、滑鼠移上去暫停；o.sticky＝不自動消失＋✕、o.onClick＝點本體做事）；o.ms 停留時間下限、o.undo＝帶〔復原〕鈕（值傳回 onUndo）；o.undoFn＝按〔復原〕改呼叫這個函式；o.acts＝[[字, 函式], …] 自訂動作鈕
   wheelFrame(ev, st, step) Ctrl（Mac＝⌘）＋滾輪＝逐幀；觸控板小 delta 累積到 ±50 才走一格；step(up) 走一格。回傳 true＝已處理
   volWheel(el, get, set, opt) 滑鼠停在音量鈕／拉桿上滾輪調音量：上＝+5、下＝−5（opt.step／min／max，預設 5／0／130）；觸控板小 delta 累積到 ±50 才動一格；只吃 el 上的滾輪。get()＝目前音量、set(v)＝套用（呼叫端自己夾範圍與同步 mpv）
   monScrub(el, o)          監視器畫面上左右拖＝逐幀拖播放頭（pointer capture、4px 內放開＝單擊、每 o.px（預設 4）px 一幀、可往回拖）。o＝{ accept(ev)→bool（選填：false＝不接手，例如按在字幕上）, onStart()（跨過門檻時：先暫停、記起點）, step(frames, fps)（相對起點的幀數，每次變動呼叫）, onEnd(active, ev)（放開／取消；active＝有拖動，沒拖動且 ev.type＝pointerup 才是單擊）, fps（數字或函式） }；拖動中 el 加 class scrub
   wheelNav(ev, ctx)        時間軸滾輪：無修飾＝水平捲、Alt＝以游標為中心縮放（錨點 300ms）、Shift＝垂直捲（沒超出當水平捲）、Mac 觸控板兩指上下＝垂直捲（沒超出不動）／左右＝水平、縮放＝⌥＋上下或捏合
                            ctx＝{ view:{x0,z}, left: 內容區左緣 px, el: 畫布, clamp(), vscroll(v)→bool, st: {anchor,padUntil,frameAcc}, frame(up)（選填：有給才先判逐幀） }
   clampView(view, o)       縮放與捲動範圍：o＝{ vis0: 內容區寬 px, zmin, zmax（上限，兩邊各自給）, end: 可捲到的最後秒（數字或 z => 秒）, z0: z 無效時的預設 }
   zoomAround(view, f, o)   以播放頭為中心縮放：播放頭在畫面內就固定它的螢幕位置，不在就移到中間；o＝{ t: 播放頭秒, left, right, clamp() }
   diffRange(before, after) 復原前後片段列表（[起點秒, 長度, 鍵]）不同的時間範圍 {t0, t1}；很長的段只取開頭 4 秒；沒變＝null
   flash(t0, t1, cb)        復原閃示：650ms 淡出，cb({t0,t1,a}) 每格呼叫、結束 cb(null)；系統「減少動畫」直接 cb(null)
   drawFlash(g, f, xa, xb, y, h) 畫閃示（範圍淡灰＋頂端亮條）
   menuItems(m, items, close, after) 右鍵選單內容：items＝{label, kbd, act, disabled, title, checked, run}｜'sep'｜{head}（checked 有給＝單選項 menuitemradio，true 打勾）；點了先 close() 再 run()、最後 after()
   placeFloating(el, anchor, o) L6／L9 浮層共用定位（A0）：避開視窗邊界與監視器矩形，回傳 {x,y,side,overlap}；stampLayers／LAYER_MAP＝data-layer 自動宣告
   placeMenu(m, x, y, o)    選單位置（client 座標）：o.avoid＝監視器 rect（放在它下方，放不下移到右邊；mpv 原生視窗在最上層）；o.within＝只能放在這個 rect 內（超出就捲動）
   panStart(ev, view) / panMove(p, ev, view)  中鍵或 Alt＋左鍵拖＝平移：panStart 不是平移手勢回 null；panMove 依拖的距離改 view.x0（呼叫端再 clamp）
   altGuard(ev)             單按 Alt（沒按其他鍵、焦點不在輸入框）preventDefault：Windows 的 autoHideMenuBar 才不會把選單列彈出來；Alt＋字母照常
   SPEEDS / jklNext(cur, dir) / JKL_REV  播放速度：選單 6 檔；J K L 的下一個倍速（cur＝目前實際倍速、暫停＝0；L 上限 8×；J 回負數＝不能順暢倒播，呼叫端改逐幀回退並吐司 JKL_REV）
   speedMenu(o)             播放速度無框鈕＋選單（訪談 #spd 為準）：o＝{ btn, menu（.ctx）, get()→目前倍速, set(v), speeds, down（true＝開在鈕下方：短片監視器在播控列上面）, before()（開之前關別的選單） }
                            回傳 { show, hide, sync（鈕文字＋勾選）, isOpen }；選了只改倍速（暫停中不會開始播）；Esc／點外面關
   keysPanel(o)             快捷鍵總覽「?」面板（訪談 keysPop 為準，樣式 .keyspop 在 theme.css）：o＝{ btn, id, infoAreas: [[區域, 標題]…], rows()→[[鍵, 說明, 區域]…]（動作＋滑鼠說明）,
                            title()→標題, conflicts()→keyConflicts 結果, settings()（「到系統設定切換」）, place(p)（打開時定位） }；鈕懸停 300ms 開（離開 300ms 收）、點一下固定、Esc／點外面關
                            回傳 { toggle(on)（省略＝切換）, isOpen, el() }；面板被移掉（換鍵位重建）時下次 toggle 重做
                            o.kbd（2026-11-08）＝線稿鍵盤圖＋改鍵（kbSection）：{ page, mac, name(), desc(a), accels(), toast(m), has(a)（這頁有這個動作） }；rows 的第 4 欄＝動作名稱（列表 hover 打亮鍵、點鍵位錄新鍵）
   rrect(g, x, y, w, h, r)  圓角矩形路徑（半徑防負值）
   磁鐵吸附（2026-11-07 作者「滑鼠移動到時間軸邊緣的磁鐵」，照 Premiere 的 Snap）：兩頁共用開關（localStorage MAGNET_KEY，預設開）、距離 SNAP_PX（8px）
   MAGNET_KEY / SNAP_PX     開關存的 key（兩頁同一個）／吸附距離 px（拖邊緣、剃刀、播放頭、音樂、旁白都用這個）
   magnetOn() / setMagnet(on) / toggleMagnet()  讀／設／切換開關（toggleMagnet 會吐司「磁鐵吸附：開／關」）（setMagnet 會發 window 事件 'tl-magnet'，兩頁的鈕與畫面跟著更新；別的視窗改了靠 storage 事件同步）
   snapOk(ev)               這次要不要吸：磁鐵開、而且沒按 Alt（Alt＝暫停吸附，原本拖邊緣／剃刀的暫停鍵，現在同時暫停磁鐵）
   snapNear(t, cands, z, px) 最近的目標：cands＝秒數或 {t, k（目標名稱，提示框用）} 陣列（null／NaN 略過），距離 ≤ px（預設 SNAP_PX）/z 秒才算；同距離取先列的 → { t, d（秒）, k } 或 null
   snapSpan(ts, cands, z, px) 一起移動的幾個邊（例：片段頭尾）：ts＝這些邊現在的秒 → 讓其中一邊貼上最近目標的位移 { dt, t（吸到的位置）, d, k } 或 null
   magnetBtn(b, o)          把工具列按鈕做成磁鐵開關：圖示、aria-pressed、title（o.title() 給含快捷鍵的名稱、o.hint 吸哪些目標）、點一下切換＋吐司；o.change() 開關變了（重畫）。回傳 { sync() }
   instantTips(root, sel)   kacha-38：工具列按鈕滑鼠移上去 ≤150ms 立即顯示「名稱＋快捷鍵」（讀按鈕的 title，顯示時暫時拿掉原生提示避免重複）；兩個剪輯面板共用
   trimHint({seam, ripple, mod}) kacha-38：滑鼠停在片段邊緣／接點時游標旁的白話說明；ripple＝「不按修飾鍵直接拖」是剪除／加回（短片預設）還是調整接點（訪談預設）
   drawSnap(g, px, y0, h, col) 吸附亮線：吸到的位置畫一條 2px 亮線（col＝--tl-snap）、上下各一個小三角，y0／h＝時間尺上緣到畫面底
   drawTrackIcon(g, n, cx, cy, col, bg) 軌頭 14px 線條圖示：lock 鎖頭、mute 喇叭斜線、hide 眼睛、solo 實心「S」
   tutor.find／point／clear／skip／list／state  教學指向（2026-12-02 tutor）：假游標滑到目標＋發光框＋其餘微暗＋說明泡泡；wait＝「換你按」等使用者點到；說明在本檔 TUTOR 段落與 knowledge/AI教學卡.md
   AI 重播演出（2026-11-07 作者：看起來像回歸測試在操作軟體；commands.js demo、專案設定 CONSOLE_API.aiDemo、短片 __aiDemo 共用）：
   fakeCursor()             假游標（固定定位 SVG 箭頭，顏色 --accent，樣式在 theme.css「AI 重播演出」；頁面沒載 theme.css（專案設定）時補同一份）：
                            { glideTo(x, y, ms)→Promise（easing 移動）, press(el)→Promise（縮放點擊＋el 加 demo-press）, razor(on)（換剃刀圖示）, hide() }
   demoPress(el, ms)        元件短暫按下樣式（class demo-press，預設 120ms）
   demoSlider(el, from, to, ms) 拉桿從舊值動畫到新值：el 有 setValue（專案設定 slider）就只改畫面；否則改 input.value 並 dispatch input（期間 window.__demo＝true，寫檔的 handler 要跳過）；最後值＝to
   demoGen() / demoLive(g) / demoSleep(ms, g) / demoOnEnd(fn) / demoEnd()  一段演出的代號；demoEnd（重播結束、略過、再下指令）＝代號作廢、進行中的動畫立刻結束、藏游標、清 demo-press／demo-sel、跑 demoOnEnd 登記的還原 
   字幕（2026-11-08 作者：訪談長片與短片共用；rules.md 第 18 條）：
   capStylesLoad(call) / capStyles()  樣式表 core/caption_styles.json（main.js 'caption_styles'）：開頁載一次，之後 capStyles() 同步取（還沒載到＝null）；preset 名稱兩頁一致
   colorParamsLoad(call) / colorParams() / colorTrack(k) / colorNow(c) / colorClean(o) / colorMods(c, keys)  調色參數表 core/color_params.json（col1；main.js 'color_params'，Python reel_text.color_params 同一份）：colorClean＝寫回 story[].color 的唯一規則
   fontsLoad(call) / fonts(subtitleOnly) / fontEntry(id) / fontFamily(id, fallback) / fontReady(id) / fontEnsure(id)  內建字體（2026-11-16；core/fonts.json＋runtime/fonts，main.js 'caption_fonts'；Python 版 core/caption_style.py fonts()／fonts_dir()／font_name()）：
                            fontsLoad 開頁載一次清單（資料夾沒放＝空清單＝全部用系統預設）；fonts(true)＝字幕選單用的；fontFamily(id, fb)＝CSS／canvas 字體串（沒這個字體＝fb）；
                            fontReady(id)＝已載好（沒選字體＝true）；fontEnsure(id)＝用 FontFace 從資料夾載入（Promise，只載一次）。⚠ 量字寬前一定要 fontReady，沒好就 fontEnsure 後重畫
   capUnits(s) / capSplit(text, maxU, words) / capSplitTimed(text, t0, t1, maxU)  一行斷句：跟 core/caption_style.py split_line／split_timed 同一套規則（字寬單位：中文 1、英數 0.55；
                            段數 ceil(總寬/maxU)、評分＝優先度（標點後／停頓≥0.25 秒 3、中英交界／連接詞前 2、語尾後 1、斷在詞中間 −4）− 2×|累積−目標|/目標、剩下要放得進 n−1 句、多切一句扣 0.5；
                            2026-11-08：，。、；：？！ 之後強制斷（＜2 字併前段）、輸出去掉 ，。、；：,.;:（capStrip）；capSplit(text, maxU, words, gaps) gaps＝詞前靜音秒）
   capDragStart(ev, o)      監視器上按住字幕拖曳：o＝{ rect()→影片在畫面上的 client 矩形, box:{cx,cy,w,h}（字塊，影片座標 0～1）, safe:{x0,y0,x1,y1}, onMove(d), onEnd(d) }；
                            不在字塊上回 null（呼叫端照原本的手勢）；拖曳中 d＝{cx,cy,snapX,snapY,moved}：夾在畫面內、靠近水平置中／垂直置中／安全框邊 8px 內吸過去（按 Alt 不吸）
   capGuideAss(g)           拖曳參考線（osd-overlay 的 ASS 事件）：g＝{RX,RY 疊圖解析度, vx,vy,w,h 影片矩形, safe, box, snapX, snapY}：安全框、水平／垂直置中線（吸到的變亮）、字塊外框
*/
/* 語言檔（N3b）：preview.html／reel.html 共用的 LC。有 panel-preload 的 APP.locale 就用它（主程序載入 locales/*.json）；沒有（瀏覽器 mock、舊頁面）就同步讀 ../locales/zh-TW.json 頂著，再不行 t() 回鍵名。
   用法：LC.t(鍵, 參數物件)、LC.group(前綴)；文字都在 locales/zh-TW.json，格式見 knowledge/設計_語言檔.md。 */
(function () {
  if (typeof window === 'undefined' || window.LC) return;
  const L = window.APP && window.APP.locale, memo = new Map();   /* 無參數的 t() 快取：畫時間軸／監視器每格都會取字，不要每次掃佔位符 */
  if (L) window.LC = { t: (k, p, l) => { if (p || l) return L.t(k, p, l); let v = memo.get(k); if (v === undefined) { v = L.t(k); memo.set(k, v); } return v; }, has: k => L.has(k), supports: l => L.supports(l), group: (pre, l) => L.group(pre, l) };
  else {
  let zh = {}; try { const x = new XMLHttpRequest(); x.open('GET', new URL('../locales/zh-TW.json', (document.currentScript || {}).src || location.href).href, false); x.send(); zh = JSON.parse(x.responseText); } catch (e) { /* 讀不到：t() 回鍵名 */ }
  const fill = (s, p) => String(s).replace(/\{(\w+)\}/g, (m, k) => (p && p[k] != null ? String(p[k]) : m));
  window.LC = { t: (k, p) => (typeof zh[k] === 'string' ? fill(zh[k], p) : k), has: k => typeof zh[k] === 'string', supports: l => /^zh/.test(l || 'zh'),
    group: pre => { const out = {}, pp = pre + '.'; for (const k of Object.keys(zh)) if (k.startsWith(pp)) { const parts = k.slice(pp.length).split('.'); let o = out; for (let i = 0; i < parts.length - 1; i++) o = (o[parts[i]] = o[parts[i]] || {}); o[parts[parts.length - 1]] = zh[k]; } return out; } };
  }
  /* 靜態 HTML 的字：元素寫 data-i18n="鍵"（文字）、data-i18n-title／-aria-label／-placeholder／-alt="鍵"（屬性）；載入時與 DOMContentLoaded 各套一次（可重複呼叫） */
  window.LC.apply = root => { const r = root || document; if (!r.querySelectorAll) return; for (const e of r.querySelectorAll('[data-i18n]')) { if (e.__lc) continue; e.__lc = 1; e.textContent = window.LC.t(e.getAttribute('data-i18n')); }
    for (const at of ['title', 'aria-label', 'placeholder', 'alt']) for (const e of r.querySelectorAll('[data-i18n-' + at + ']')) if (!(e.__lcA = e.__lcA || {})[at]) { e.__lcA[at] = 1; e.setAttribute(at, window.LC.t(e.getAttribute('data-i18n-' + at))); } };
  window.LC.apply(); if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', () => window.LC.apply());
})();

(function (root) {
  const MAC = /Mac/.test(navigator.platform), MOD = MAC ? '⌘' : 'Ctrl+';
  const REDUCE_MOTION = matchMedia('(prefers-reduced-motion: reduce)');

  function fmtTC(s, fps) {
    const f = fps > 0 ? fps : 30, rf = Math.round(f), fr = Math.round(Math.max(0, s || 0) * f), ff = fr % rf, t = Math.floor(fr / rf);
    return [Math.floor(t / 3600), Math.floor(t / 60) % 60, t % 60].map(x => String(x).padStart(2, '0')).join(':') + ':' + String(ff).padStart(2, '0');
  }

  /* ---------- 吐司（以訪談版為準；U1 fix1124：堆疊） ----------
     host（.toast）＝堆疊容器；每則＝host 裡一個 .ti。停留時間依字數：至少 4 秒、每 10 字 +1 秒、上限 10 秒（o.ms 當下限）；滑鼠移到那一則上暫停計時、移開接著倒數；
     新吐司排在舊的旁邊不蓋掉（最多 3 則同時，滿了擠掉最舊的）；同一句還在就只重新計時；o.sticky／o.acts＝有動作的吐司：不自動消失，直到點動作、點本體（o.onClick）或按關閉。 */
  const TOAST_TX = { close: LC.t('shared.top.01') };
  const TS = { el: null, onUndo: null, items: [] };
  const toastMs = (m, o) => Math.max((o && o.ms) || 0, Math.min(10000, 4000 + Math.floor(String(m).length / 10) * 1000));
  function toastSync() { const el = TS.el; if (!el) return; const any = TS.items.length > 0; el.classList.toggle('on', any); el.classList.toggle('act', TS.items.some(i => i.el.classList.contains('act'))); }
  function toastDrop(it) { clearTimeout(it.t); const k = TS.items.indexOf(it); if (k >= 0) TS.items.splice(k, 1); if (it.el.parentNode) it.el.remove(); toastSync(); }
  function toastArm(it) { clearTimeout(it.t); if (it.sticky) return; it.end = performance.now() + it.left; it.t = setTimeout(() => toastDrop(it), it.left); }
  function toastInit(el, onUndo) {
    TS.el = el; TS.onUndo = onUndo || null; if (!el) return;
    el.setAttribute('role', 'status'); el.setAttribute('aria-live', 'polite');
  }
  function toast(m, o) {
    const host = TS.el; if (!host) return; o = o || {}; m = String(m);
    const same = TS.items.find(i => i.msg === m && !i.sticky); if (same && !o.acts && !o.undo) { same.left = toastMs(m, o); if (!same.hover) toastArm(same); return; }
    const act = o.undo, hasActs = !!(act || Array.isArray(o.acts));
    const e = document.createElement('div'); e.className = 'ti'; e.append(document.createTextNode(m));
    const it = { el: e, msg: m, t: 0, left: toastMs(m, o), end: 0, hover: false, sticky: !!o.sticky };
    const done = fn => ev => { ev.stopPropagation(); toastDrop(it); if (fn) fn(); };
    if (Array.isArray(o.acts)) for (const [lab, fn] of o.acts) { const b = document.createElement('button'); b.type = 'button'; b.className = 'tundo'; b.textContent = lab; b.onclick = done(fn); e.append(LC.t('shared.x.sepGap'), b); }   /* compose：自訂動作鈕（例：〔恢復〕〔不用〕） */
    if (act) { const b = document.createElement('button'); b.type = 'button'; b.className = 'tundo'; b.textContent = LC.t('shared.toast.01'); b.title = LC.t('shared.c.toast.01', { MOD: MOD + '' }); b.onclick = done(() => { if (o.undoFn) o.undoFn(); else if (TS.onUndo) TS.onUndo(act); });   /* o.undoFn（fx2）＝不是編輯復原點的〔復原〕（例：刪掉的使用者字體放回來） */ e.append(LC.t('shared.x.sepGap'), b); }
    if (it.sticky) { e.classList.add('sticky'); if (o.onClick) { e.classList.add('go'); e.tabIndex = 0; e.onclick = done(o.onClick); e.onkeydown = ev => { if (ev.key === 'Enter') done(o.onClick)(ev); }; }
      const x = document.createElement('button'); x.type = 'button'; x.className = 'tx-close'; x.textContent = '✕'; x.title = TOAST_TX.close; x.setAttribute('aria-label', TOAST_TX.close); x.onclick = done(); e.append(x); }
    e.classList.toggle('act', hasActs || it.sticky);
    e.addEventListener('mouseenter', () => { it.hover = true; clearTimeout(it.t); it.left = Math.max(1500, (it.end || 0) - performance.now()); });
    e.addEventListener('mouseleave', () => { if (!it.hover) return; it.hover = false; toastArm(it); });
    while (TS.items.length >= 3) toastDrop(TS.items.find(i => !i.sticky) || TS.items[0]);
    TS.items.push(it); host.append(e); toastArm(it); toastSync();
  }
  function toastHide() { for (const it of TS.items.slice()) toastDrop(it); }

  /* ---------- 滾輪／平移／縮放 ---------- */
  const unit = ev => ev.deltaMode === 1 ? 16 : ev.deltaMode === 2 ? 400 : 1;
  function wheelFrame(ev, st, step) {
    if (!(MAC ? ev.metaKey : ev.ctrlKey) || ev.altKey) return false;
    ev.preventDefault();
    const d = (ev.deltaY || ev.deltaX) * unit(ev);
    if (!d) return true;
    if (Math.abs(d) >= 50) st.frameAcc = 0; else { st.frameAcc = (st.frameAcc || 0) + d; if (Math.abs(st.frameAcc) < 50) return true; }
    const up = (Math.abs(d) >= 50 ? d : st.frameAcc) < 0; st.frameAcc = 0;
    step(up); return true;
  }
  function volWheel(el, get, set, o) {
    o = o || {}; const stp = o.step || 5, lo = o.min == null ? 0 : o.min, hi = o.max == null ? 130 : o.max, st = { acc: 0 };
    el.addEventListener('wheel', ev => {
      ev.preventDefault(); ev.stopPropagation();
      const d = (ev.deltaY || ev.deltaX) * unit(ev); if (!d) return;
      if (Math.abs(d) >= 50) st.acc = 0; else { st.acc += d; if (Math.abs(st.acc) < 50) return; }
      const up = (Math.abs(d) >= 50 ? d : st.acc) < 0; st.acc = 0;
      const v = Math.max(lo, Math.min(hi, (Number(get()) || 0) + (up ? stp : -stp))); set(v);
    }, { passive: false });
  }
  /* volPop（2026-11-28 U1）：播控列音量＝喇叭圖示。點一下＝onToggle（靜音／取消）；長按 ≥450ms 或按住＝跳出小拉桿（input 搬進 .vpop）；滾輪＝volWheel；點外面／Esc／滑鼠離開 0.6 秒收起。窄版「⋯」面板（.rm-menu）裡 .vpop 直接攤開（CSS）。回傳 { open, close, tip(text) }：tip 把「音量 N」收進按鈕與拉桿的提示 */
  function volPop(wrap, btn, input, o) {
    const pop = document.createElement('span'); pop.className = 'vpop'; pop.hidden = true; pop.append(input); wrap.classList.add('vpw'); wrap.append(pop);
    let tm = 0, lt = 0, longed = false;
    const close = () => { pop.hidden = true; clearTimeout(lt); }, open = () => { pop.hidden = false; clearTimeout(lt); };
    btn.addEventListener('pointerdown', ev => { if (ev.button !== 0) return; longed = false; clearTimeout(tm); tm = setTimeout(() => { longed = true; open(); }, 450); });
    for (const t of ['pointerup', 'pointercancel', 'pointerleave']) btn.addEventListener(t, () => clearTimeout(tm));
    btn.addEventListener('click', ev => { if (longed) { longed = false; ev.preventDefault(); ev.stopImmediatePropagation(); } }, true);
    btn.addEventListener('click', () => { if (o && o.onToggle) o.onToggle(); });
    wrap.addEventListener('pointerleave', e => { if (!pop.hidden && !e.buttons) { clearTimeout(lt); lt = setTimeout(close, 600); } });
    wrap.addEventListener('pointerenter', () => clearTimeout(lt));
    document.addEventListener('pointerdown', e => { if (!pop.hidden && !wrap.contains(e.target)) close(); }, true);
    document.addEventListener('keydown', e => { if (e.key === 'Escape' && !pop.hidden) close(); });
    volWheel(btn, o.get, o.set); volWheel(input, o.get, o.set);
    return { open, close, tip(text) { btn.title = text; input.title = text; } };
  }
  function monScrub(el, o) {
    const PX = o.px || 4; let s = null;
    el.addEventListener('pointerdown', ev => {
      if (ev.button !== 0 || (o.accept && !o.accept(ev))) return;
      s = { id: ev.pointerId, x: ev.clientX, f: 0, active: false }; try { el.setPointerCapture(ev.pointerId); } catch (e) {}
    });
    el.addEventListener('pointermove', ev => {
      if (!s || ev.pointerId !== s.id) return; const dx = ev.clientX - s.x;
      if (!s.active) { if (Math.abs(dx) < PX) return; s.active = true; if (o.onStart) o.onStart(); el.classList.add('scrub'); }
      const f = Math.round(dx / PX); if (f === s.f) return; s.f = f; o.step(f, typeof o.fps === 'function' ? o.fps() : o.fps);
    });
    const end = ev => {
      if (!s || ev.pointerId !== s.id) return; const a = s.active; s = null; el.classList.remove('scrub'); try { el.releasePointerCapture(ev.pointerId); } catch (e) {}
      if (o.onEnd) o.onEnd(a, ev);
    };
    el.addEventListener('pointerup', end); el.addEventListener('pointercancel', end);
  }
  function isPad(ev, st) {   /* 只在 Mac 判觸控板：deltaMode 0 且（wheelDeltaY 不是 120 倍數，或有橫向且 deltaY 非整數）；成立後 400ms 內都算觸控板（黏性）。Windows 一律當滑鼠 */
    if (!MAC) return false; const now = performance.now(), wy = ev.wheelDeltaY || 0;
    if (ev.deltaMode === 0 && (Math.abs(wy) % 120 !== 0 || (ev.deltaX !== 0 && !Number.isInteger(ev.deltaY)))) st.padUntil = now + 400;
    return now < (st.padUntil || 0);
  }
  function wheelNav(ev, c) {
    const st = c.st; if (c.frame && wheelFrame(ev, st, c.frame)) return 'frame';
    ev.preventDefault();
    const k = unit(ev), d = ev.deltaY * k, dX = ev.deltaX * k, view = c.view, L = c.left;
    const hpan = dx => { view.x0 += dx / view.z; c.clamp(); };
    const zoom = (dd, gain) => { const zf = Math.pow(1.0015, -Math.max(-300, Math.min(300, dd * gain))), now = performance.now(), mx = Math.max(L, ev.clientX - c.el.getBoundingClientRect().left);   /* 用 clientX 換算（合成事件的 offsetX 會算錯） */
      if (!st.anchor || now - st.anchor.at > 300 || Math.abs(mx - st.anchor.px) > 4) st.anchor = { t: view.x0 + (mx - L) / view.z, px: mx }; st.anchor.at = now;
      view.z = view.z * zf; c.clamp(); view.x0 = st.anchor.t - (st.anchor.px - L) / view.z; c.clamp(); };
    const pad = isPad(ev, st), pinch = MAC && ev.ctrlKey;
    if ((pinch || ev.altKey) && ((ev.buttons & 1) || (c.hold && c.hold()))) return 'hold';   /* 拖曳途中（左鍵按著）不縮放：拖接點時按著 ⌥（暫停吸附）或觸控板誤觸捏合，慣性滾動會一路縮到整條時間軸（2026-12-04 作者） */
    if (pinch) zoom(d || dX, 5);
    else if (ev.altKey) zoom(d || dX, 1);
    else if (ev.shiftKey) { const v = d || dX; if (!c.vscroll(v)) hpan(v); }
    else if (pad) { if (Math.abs(dX) > Math.abs(d)) hpan(dX); else c.vscroll(d); }   /* 觸控板兩指上下＝捲軌道；沒有可捲空間就不動（tlwheel 2026-12-03） */
    else hpan(Math.abs(dX) > Math.abs(d) ? dX : d);
    return 'nav';
  }
  function clampView(view, o) {
    if (!(view.z > 0) || !isFinite(view.z)) view.z = o.z0 != null ? o.z0 : o.zmin;
    view.z = Math.min(o.zmax, Math.max(o.zmin, view.z));
    const vis = o.vis0 / view.z, end = typeof o.end === 'function' ? o.end(view.z) : o.end;
    view.x0 = Math.max(0, Math.min(Math.max(0, end - vis), view.x0));
  }
  function zoomAround(view, f, o) {
    const t = o.t, L = o.left; let px = L + (t - view.x0) * view.z;
    if (!(px >= L && px <= o.right)) px = L + (o.right - L) / 2;
    view.z = view.z * f; o.clamp(); view.x0 = t - (px - L) / view.z; o.clamp();
  }

  function panStart(ev, view) { if (!(ev.button === 1 || (ev.button === 0 && ev.altKey))) return null; ev.preventDefault(); return { x: ev.clientX, x0: view.x0 }; }
  function panMove(p, ev, view) { view.x0 = p.x0 - (ev.clientX - p.x) / view.z; }

  /* ---------- 復原閃示 ---------- */
  function diffRange(before, after) {
    const same = (p, q) => p && q && Math.abs(p[0] - q[0]) < 1e-3 && Math.abs(p[1] - q[1]) < 1e-3 && p[2] === q[2];
    let i = 0; while (i < before.length && i < after.length && same(before[i], after[i])) i++;
    if (i === before.length && i === after.length) return null;
    let j = 0; while (j < before.length - i && j < after.length - i && same(before[before.length - 1 - j], after[after.length - 1 - j])) j++;
    const seg = (arr, k0, k1) => arr.slice(k0, Math.max(k0 + 1, arr.length - k1)).filter(Boolean);
    const all = seg(before, i, j).concat(seg(after, i, j)); if (!all.length) return null;
    return { t0: Math.min(...all.map(c => c[0])), t1: Math.max(...all.map(c => c[0] + Math.min(c[1], 4))) };   // 很長的段只亮開頭 4 秒，不要整條都黃
  }
  let flashTok = 0;
  function flash(t0, t1, cb) {
    const tok = ++flashTok; if (REDUCE_MOTION.matches) { cb(null); return; }
    const st = performance.now(), f = { t0, t1, a: 0 }; cb(f);
    const tick = now => { if (tok !== flashTok) return; f.a = Math.min(1, (now - st) / 650); if (f.a < 1) { cb(f); requestAnimationFrame(tick); } else cb(null); };
    requestAnimationFrame(tick);
  }
  function drawFlash(g, f, xa, xb, y, h) {
    if (!f || f.a >= 1 || !(xb > xa)) return; const k = f.a;
    g.fillStyle = 'rgba(190,190,195,' + (0.4 * (1 - k)).toFixed(3) + ')'; g.fillRect(xa, y, xb - xa, h);
    g.fillStyle = 'rgba(210,210,215,' + (1 - k).toFixed(3) + ')'; g.fillRect(xa, y, xb - xa, 3);
  }

  /* ---------- 右鍵選單 ---------- */
  function menuItems(m, items, close, after) {
    m.replaceChildren(...items.map(it => {
      if (it === 'sep' || it.head) { const s = document.createElement('div'); s.className = it === 'sep' ? 'sep' : 'mh'; if (it === 'sep') s.setAttribute('role', 'separator'); else s.textContent = it.head; return s; }
      const b = document.createElement('button'); b.type = 'button'; b.setAttribute('role', 'menuitem'); b.dataset.act = it.act || ''; b.disabled = !!it.disabled; if (it.title) b.title = it.title; if (it.checked != null) { b.setAttribute('role', 'menuitemradio'); b.setAttribute('aria-checked', String(!!it.checked)); }
      const sp = document.createElement('span'); sp.textContent = it.label; if (it.icon) { const w = document.createElement('span'); w.className = 'mil'; w.innerHTML = it.icon; w.append(sp); b.append(w); } else b.append(sp);   /* it.icon＝前置 16px SVG（緩動選單的小曲線，P2b） */ if (it.kbd) { const kb = document.createElement('kbd'); kb.textContent = it.kbd; b.append(kb); }
      b.onclick = () => { if (b.disabled) return; if (close) close(); try { it.run(); } catch (e) { console.error(e); } if (after) after(); }; return b; }));
  }
  /* ---------- A0 圖層層級（knowledge/設計_圖層層級.md）：data-layer 宣告＋placeFloating 共用定位 ---------- */
  /* 元件類型→層（z-index 值在 theme.css 的 --z-*）。既有元件由這張表自動蓋上 data-layer（新元件直接寫 data-layer 即可）；
     audit124 會檢查「position fixed／absolute 且 z-index 非 auto 卻沒有 data-layer」＝紅（表裡沒有的新浮動元件會被抓到）。 */
  const LAYER_MAP = {
    popover: '.rb-pop, .ri.cpk-layer, .ri .fpick .flist, .rm-menu, .rm-simmenu, .r-dr .vo-pop, .pop:not(.modeask), .ctx, #taskPop',
    modal: '.pop.modeask, .modal, .hb, .keyspop',
    toast: '.toast',
    tooltip: '.rb-hc, .ri .rtip, .ri .qm-t, .rtl .tip, .tl-instip',
    'panel-float': '.rb-ghost, .rb-plus, .rb-star, .snd-rm, .r-ifold, .lh-star, .slipbar, .dragghost, .tx-split, #pxChip',
    'monitor-overlay': '.frbar',
    chrome: '.r-msg, .r-vsp, .r-sidebtn',
    panel: '.dr-tile em',
    system: '#__aiov, .__ai-chg, #__fcur, #__fbub'
  };
  function stampLayers(rootEl) {
    const r = rootEl || document;
    for (const k in LAYER_MAP) for (const e of r.querySelectorAll(LAYER_MAP[k].split(',').map(s => s.trim() + ':not([data-layer])').join(','))) e.dataset.layer = k;
  }
  if (typeof document !== 'undefined' && document.documentElement) {
    let pend = 0; const kick = () => { if (pend) return; pend = requestAnimationFrame(() => { pend = 0; stampLayers(); }); };
    const start = () => { stampLayers(); new MutationObserver(kick).observe(document.body, { childList: true, subtree: true }); };
    if (document.body) start(); else document.addEventListener('DOMContentLoaded', start);
  }
  /* 監視器矩形（頁面座標）：頁面回報 monitor_rect 時一併寫在 window.__monRect（preview.html reportRect、reel/monitor.js reportRect）；
     不在畫面上／被蓋住（寬高 0）＝null。AI 欄是獨立的視圖、不在本頁視窗內，視窗邊界已涵蓋。 */
  function monitorRect() { const r = root.__monRect; return r && r.right > r.left && r.bottom > r.top ? r : null; }
  /* A0b 監視器嵌入（EDITDESK_MONEMBED=1，主程序 monitor_embed 回 on）：浮層蓋到監視器的矩形回報給主程序，從 mpv 視窗剪掉（內部開發報告 方案 d）＝浮層畫在畫面上面。
     嵌入時 placeFloating／placeMenu 不再避讓監視器（monitorAvoid＝null）；monitorRect() 照舊給 L3 監視器疊加定位。旗標關＝monEmbed() false，以下全部不動 */
  let monEmb = false;
  function monEmbed() { return monEmb; }
  function monitorAvoid() { return monEmb ? null : monitorRect(); }
  const HOLE_SEL = '[data-layer="popover"], [data-layer="modal"], [data-layer="toast"], [data-layer="tooltip"], [data-layer="system"], [data-layer="monitor-overlay"], [role="dialog"], [role="alertdialog"], [role="tooltip"], #rPop, .vo-pop, .rb-pop';   /* 後三個＝reel/monitor.js popCover 的彈窗（#rPop 沒有 data-layer） */
  function holeRects() {
    const mr = monitorRect(); if (!mr) return [];
    const W = innerWidth, H = innerHeight, out = [];
    const vis = e => { if (e.hidden || !e.isConnected || !e.getClientRects().length) return false; const cs = getComputedStyle(e); return cs.visibility !== 'hidden' && cs.display !== 'none' && +cs.opacity > 0.02; };
    const add = (e, depth) => { if (!vis(e)) return; const r = e.getBoundingClientRect(); if (r.width < 1 || r.height < 1) return;
      if (r.width >= W * 0.9 && r.height >= H * 0.9) { if (depth < 3) for (const c of e.children) add(c, depth + 1); return; }   /* 蓋滿視窗的遮罩（對話框背景、AI 凍結遮罩）：只挖裡面的內容框 */
      const l = Math.max(r.left, mr.left), t = Math.max(r.top, mr.top), rr = Math.min(r.right, mr.right), b = Math.min(r.bottom, mr.bottom);
      if (rr > l && b > t) { const rad = parseFloat(getComputedStyle(e).borderTopLeftRadius) || 0, cut = l > r.left + 0.5 || t > r.top + 0.5 || rr < r.right - 0.5 || b < r.bottom - 0.5;   /* 圓角：整塊都在監視器裡才帶（洞挖成圓角，角落露影片不露黑底）；被監視器邊切到＝直角 */
        out.push({ x: Math.round(l * 100) / 100, y: Math.round(t * 100) / 100, w: Math.round((rr - l) * 100) / 100, h: Math.round((b - t) * 100) / 100, r: cut ? 0 : Math.min(rad, (rr - l) / 2, (b - t) / 2) }); } };
    for (const e of document.querySelectorAll(HOLE_SEL)) add(e, 0);
    return out.slice(0, 64);
  }
  let holeSig = '[]', holeT = 0, holeLast = 0, holePoll = 0;
  function holeScan() { holeT = 0; holeLast = performance.now(); const rs = holeRects(), sig = JSON.stringify(rs);
    if (sig !== holeSig) { holeSig = sig; try { root.APP.call('monitor_holes', { rects: rs }); } catch (e) {} }
    clearInterval(holePoll); holePoll = rs.length ? setInterval(holeKick, 200) : 0; }   /* 有洞時每 200ms 再對一次（淡入淡出、跟著滑鼠走的提示） */
  function holeKick() { if (!monEmb || holeT) return; const wait = Math.max(0, 50 - (performance.now() - holeLast)); holeT = setTimeout(() => requestAnimationFrame(holeScan), wait); }
  /* A0c（EDITDESK_MONEMBED=under，Mac）：監視器在網頁底下（主程序把 mpv 的 View 插在預覽頁 NSView 正下方、預覽頁背景透明）＝真 L2，浮層本來就畫在影片上，不用挖洞、不送 monitor_holes。
     頁面要做的只有一件：監視器矩形（window.__monRect）底下的「底色」挖空——監視器元素和它的祖先（訪談 #monbox→#mon→body→html；短片同理）凡有底色的，
     底色改成四條 linear-gradient 拼成「外框」（行內樣式，不動頁面 CSS、不加元素），中間露出影片。__monRect＝null（監視器藏起來／訊息畫面）＝全部還原＝不透明。
     不碰監視器裡面的東西（疊加、浮層照常畫在上面）。主題換了／元素大小變了重算（先拿掉自己的行內樣式量原本的底色，同一格內做完，不閃）。 */
  let monUnd = false, undEls = [], undT = 0, undSig = '', undLastBox = null; const undObs = [];
  const UND_PROPS = ['background-color', 'background-image', 'background-size', 'background-position', 'background-repeat', 'background-origin'];
  function monUnder() { return monUnd; }
  function undRestore(e) { const o = e.__undSave; if (!o) return; for (const k of UND_PROPS) { if (o[k][0]) e.style.setProperty(k, o[k][0], o[k][1]); else e.style.removeProperty(k); } delete e.__undSave; }
  function undBox(mr) {   /* 監視器元素＝跟監視器矩形一樣大的最底下那個（不是浮層）；只用來判斷「換人了沒」 */
    if (!mr) return null; const cx = (mr.left + mr.right) / 2, cy = (mr.top + mr.bottom) / 2, near = (a, b) => Math.abs(a - b) < 1.5; let box = null;
    for (const e of document.elementsFromPoint(cx, cy)) { const b = e.getBoundingClientRect(); if (near(b.left, mr.left) && near(b.top, mr.top) && near(b.right, mr.right) && near(b.bottom, mr.bottom) && !e.closest('[data-layer]')) box = e; }
    return box; }
  function undPaint() {
    undT = 0; const mr = monitorRect(), de = document.documentElement, bd = document.body;
    const sig = JSON.stringify([mr && [mr.left, mr.top, mr.right, mr.bottom], innerWidth, innerHeight, de.className, de.getAttribute('data-theme'), de.getAttribute('data-skin'), bd && bd.className, bd && bd.getAttribute('data-theme'), undEls.map(e => { const b = e.getBoundingClientRect(); return [b.left, b.top, b.width, b.height]; })]);   /* 祖先元素自己大小變了（監視器沒動）也要重算 */
    const bx = undBox(mr); undLastBox = bx; let chain = ''; for (let e = bx; e; e = e.parentElement) chain += e.tagName + '#' + e.id + '.' + (typeof e.className === 'string' ? e.className : '') + '>';
    const sig2 = sig + '|' + chain;   /* wa1：監視器元素或它的祖先的 class 變了（例：#mon 加 sized 後 #monbox 才有底色，矩形數值不變）也要重挖；只看 class（自己改的是行內 style，不會自己觸發） */
    if (sig2 === undSig && undEls.every(e => e.isConnected && e.__undSave && e.style.getPropertyValue('background-color') === 'transparent')) return; undSig = sig2;   /* 挖過的元素被頁面整串改寫行內 style（sizeMon 設 #monbox 的 top/left/寬高）＝挖空被洗掉 → 重挖 */   /* 同一個矩形、同一個主題＝不重畫（reportRect 常常重送同一個值） */
    for (const e of undEls) undRestore(e); undEls = [];
    if (!mr) return;
    const cx = (mr.left + mr.right) / 2, cy = (mr.top + mr.bottom) / 2, near = (a, b) => Math.abs(a - b) < 1.5;
    let box = null; for (const e of document.elementsFromPoint(cx, cy)) { const b = e.getBoundingClientRect(); if (near(b.left, mr.left) && near(b.top, mr.top) && near(b.right, mr.right) && near(b.bottom, mr.bottom) && !e.closest('[data-layer]')) box = e; }   /* 監視器元素＝跟監視器矩形一樣大的最底下那個（不是浮層） */
    if (!box) { const L = document.elementsFromPoint(cx, cy); box = L.find(e => { const b = e.getBoundingClientRect(); return b.left <= mr.left + 1 && b.top <= mr.top + 1 && b.right >= mr.right - 1 && b.bottom >= mr.bottom - 1 && !e.closest('[data-layer]'); }) || document.body; }
    for (let e = box; e; e = e.parentElement) {
      const cs = getComputedStyle(e), c = cs.backgroundColor; if (!c || c === 'rgba(0, 0, 0, 0)' || c === 'transparent') continue;
      if (cs.backgroundImage !== 'none') continue;   /* 有背景圖的不動（目前兩頁的監視器祖先都沒有） */
      const b = e.getBoundingClientRect(), x = Math.max(0, mr.left - b.left), y = Math.max(0, mr.top - b.top), w = Math.min(b.width, mr.right - b.left) - x, h = Math.min(b.height, mr.bottom - b.top) - y;
      if (w <= 0 || h <= 0) continue;
      const save = {}; for (const k of UND_PROPS) save[k] = [e.style.getPropertyValue(k), e.style.getPropertyPriority(k)]; e.__undSave = save; undEls.push(e);
      const g = 'linear-gradient(' + c + ',' + c + ')', W = b.width, H = b.height, px = v => Math.max(0, v).toFixed(2) + 'px';
      e.style.setProperty('background-color', 'transparent', 'important');
      e.style.setProperty('background-image', [g, g, g, g].join(','), 'important');
      e.style.setProperty('background-size', [px(W) + ' ' + px(y), px(W) + ' ' + px(H - y - h), px(x) + ' ' + px(h), px(W - x - w) + ' ' + px(h)].join(','), 'important');
      e.style.setProperty('background-position', ['0 0', '0 ' + px(y + h), '0 ' + px(y), px(x + w) + ' ' + px(y)].join(','), 'important');
      e.style.setProperty('background-repeat', 'no-repeat', 'important'); e.style.setProperty('background-origin', 'border-box', 'important');
    }
    for (const o of undObs) o.takeRecords();   /* 自己改的行內樣式（html／body 也在祖先鏈裡）不算變動，不然 style 監聽＝每格重畫一次的迴圈 */
  }
  function undKick() { if (monUnd && !undT) undT = requestAnimationFrame(undPaint); }
  function monUnderInit() {
    monUnd = true; document.documentElement.dataset.monunder = '1';
    let v = root.__monRect; try { Object.defineProperty(root, '__monRect', { configurable: true, get() { return v; }, set(x) { v = x; undKick(); } }); } catch (e) {}   /* 兩頁 reportRect 都寫 window.__monRect → 寫的時候重畫 */
    const mo = () => { const m = new MutationObserver(undKick); undObs.push(m); return m; };
    mo().observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme', 'data-skin', 'class', 'style'] });   /* 主題（底色變了） */
    if (document.body) mo().observe(document.body, { attributes: true, attributeFilter: ['data-theme', 'data-skin', 'class', 'style'] });
    if (document.body) { const m = new MutationObserver(list => { for (const r of list) { const t = r.target; if (t.nodeType !== 1) continue; if (r.attributeName === 'style') { if (t.__undSave && t.style.getPropertyValue('background-color') !== 'transparent') { undKick(); return; } continue; } if (!undLastBox || t === undLastBox || t.contains(undLastBox) || undLastBox.contains(t)) { undKick(); return; } } });
      undObs.push(m); m.observe(document.body, { attributes: true, subtree: true, attributeFilter: ['class', 'style'] }); }   /* wa1：①監視器元素或它的祖先／子孫的 class 變了（例：#mon 加 sized 後 #monbox 才有底色，矩形數值不變）②挖過的元素行內 style 被頁面整串改寫（挖空被洗掉）→ 重算；別處變化不觸發 */
    addEventListener('resize', undKick); undKick();
  }
  function monEmbedInit() {
    if (typeof document === 'undefined' || !root.APP || !root.APP.call) return;
    root.APP.call('monitor_embed').then(r => { if (!r || !r.on) return; monEmb = true; document.documentElement.dataset.monembed = '1'; if (r.under) return monUnderInit();
      new MutationObserver(list => { for (const m of list) { if (m.type === 'childList') return holeKick(); const t = m.target; if (t.nodeType === 1 && (t.matches(HOLE_SEL) || t.closest('[data-layer]'))) return holeKick(); } })
        .observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['hidden', 'style', 'class', 'open', 'data-layer'] });
      addEventListener('resize', holeKick); holeKick(); }).catch(() => {});
  }
  /* A2 監視器獨立視窗（Mac under；設計 knowledge/設計_監視器獨立視窗_A2.md §2-4～2-6）：兩頁共用。
     monOutInit({ host, fn, tc })：host＝監視器那格（訪談 #mon、短片 #rMon），彈出時收起、只留一條 L3 提示（〔放回〕〔找出視窗〕）；
     fn(name, ev)＝執行一個快捷鍵動作（訪談 ACTION_FN、短片 REEL_FN），給獨立視窗的控制列與快捷鍵轉送（main.js mon_action → window.__monAction）；
     tc＝時間碼元素，彈出中把它顯示的字原樣轉給獨立視窗（格式、剪輯／原始影片模式以頁面為準）。
     狀態來源：monitor_embed 回的 out（頁面重載、換版面）＋主程序的 monitor:out 事件。body.mon-out 由各頁 CSS 決定版面怎麼讓位；監視器收起後頁面回報寬 0（原協定）→ undPaint 還原不透明。 */
  const MONOUT_SVG = { pop: '<rect x="1.5" y="4.5" width="9.5" height="9" rx="1.5"/><path d="M9 1.8h5.2V7M14.2 1.8 7.6 8.4"/>', back: '<rect x="1.5" y="1.5" width="13" height="13" rx="1.6"/><path d="M10.8 5.2 5.6 10.4M5.6 6.4v4h4"/>', find: '<circle cx="7" cy="7" r="4.6"/><path d="m10.4 10.4 3.8 3.8"/>' };
  const monOutIco = k => '<svg class="ico" viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">' + MONOUT_SVG[k] + '</svg>';
  let monOutOn = false, monOutOk = false; const monOutBtns = new Set(); let monOutHint = null, monOutTcObs = null;
  const monKeyName = t => (MAC ? t : t.replace('⌘⇧', 'Ctrl+Shift+'));   /* 說明文字裡的彈出快捷鍵：Mac＝⌘⇧M，Windows＝Ctrl+Shift+M */
  function monOutIs() { return monOutOn; }
  /* ig1：獨立視窗裡 mpv 視窗的實際像素大小（main.js placeMonOut／monOutLayoutWin 推 monitor:outsize）。疊在影片上的 osd 層（介面預覽、字幕、字卡、轉場）一律以它算座標，不看主畫面 #monbox（彈出時被收起＝0 或舊比例，疊層就被拉成整個視窗比例）；沒彈出或還沒收到＝null */
  let monOutSz = null; function monOutSize() { return monOutOn && monOutSz && monOutSz.pw > 0 && monOutSz.ph > 0 ? monOutSz : null; }
  function monOutSzSet(z) { const n = z && z.pw > 0 && z.ph > 0 ? { pw: z.pw, ph: z.ph } : null; if ((n && n.pw) === (monOutSz && monOutSz.pw) && (n && n.ph) === (monOutSz && monOutSz.ph)) return; monOutSz = n; try { root.dispatchEvent(new CustomEvent('monoutsize', { detail: n })); } catch (e) {} }
  function monOutSync() {
    if (typeof document === 'undefined' || !document.body) return;
    document.body.classList.toggle('mon-out', monOutOn);
    for (const b of monOutBtns) { b.hidden = !monOutOk; b.setAttribute('aria-pressed', String(monOutOn)); const t = monKeyName(LC.t(monOutOn ? 'monout.btnBack' : 'monout.btnPop')); b.title = t; b.setAttribute('aria-label', t); b.dataset.ml = t; b.innerHTML = monOutIco(monOutOn ? 'back' : 'pop'); }
    if (monOutHint) monOutHint.hidden = !monOutOn;
    try { root.dispatchEvent(new CustomEvent('monout', { detail: { on: monOutOn } })); } catch (e) {}
  }
  function monPopBtn(cls) {   /* 監視器控制列的〔彈出／放回〕鈕（icon；說明在 tooltip）；Mac under 與 Windows 都顯示（monitor_embed 的 pop） */
    const b = document.createElement('button'); b.type = 'button'; b.className = cls || 'btn'; b.id = 'monPopBtn'; b.hidden = true; b.setAttribute('aria-pressed', 'false');
    b.onclick = () => { try { root.APP.call('monitor_pop', {}); } catch (e) {} }; monOutBtns.add(b); monOutSync(); return b;
  }
  /* tlbig（2026-12-14，使用者小美：軌道多時最下面一軌得手動拉）：「時間軸放大」開關——監視器與時間軸之間（播控列）一顆 icon 鈕，一鍵讓時間軸變高、監視器變小，再按回原本。
     兩個面板共用這一份：鈕＋狀態（localStorage `<scope>.tlbig`，訪談 scope＝pv、短片＝reel；記在這台電腦）＋鍵（keymap.js tlBig）；高度怎麼算各頁自己決定（訪談 fitRows、短片 --tl-h）。
     狀態變了發 window 'tlbig' 事件（detail.scope／on），頁面聽這個重排；icon 用 Lucide panel-bottom-open（還沒放大，按了往上長）／panel-bottom-close（已放大，按了收回），說明只在 tooltip */
  const TLBIG_MON_MIN = 200, tlBigMonMin = h => Math.max(TLBIG_MON_MIN, Math.round(h * .25));   /* 放大時監視器那一列至少留這麼高＝max(200, 視窗高的 1/4)（影片再小就看不清；訪談 fitRows 用） */
  const TLBIG_SVG = { off: '<path d="M3 15h18"/><path d="m9 10 3-3 3 3"/>', on: '<path d="M3 15h18"/><path d="m15 8-3 3-3-3"/>' }, tlBigBtns = new Set();
  const tlBigGet = scope => { try { return localStorage.getItem(scope + '.tlbig') === '1'; } catch (e) { return false; } };
  function tlBigSync() { for (const b of tlBigBtns) { const on = tlBigGet(b.dataset.scope), t = LC.t(on ? 'tlbig.on' : 'tlbig.off'); b.setAttribute('aria-pressed', String(on)); b.title = t; b.setAttribute('aria-label', t); b.dataset.ml = t;
    b.innerHTML = '<svg class="ico" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><rect width="18" height="18" x="3" y="3" rx="2"/>' + TLBIG_SVG[on ? 'on' : 'off'] + '</svg>'; } }
  function tlBigSet(scope, on) { try { if (on) localStorage.setItem(scope + '.tlbig', '1'); else localStorage.removeItem(scope + '.tlbig'); } catch (e) {} tlBigSync(); try { root.dispatchEvent(new CustomEvent('tlbig', { detail: { scope, on: !!on } })); } catch (e) {} return !!on; }
  const tlBigToggle = scope => tlBigSet(scope, !tlBigGet(scope));
  function tlBigBtn(scope, cls) { const b = document.createElement('button'); b.type = 'button'; b.className = cls || 'btn'; b.id = 'tlBigBtn'; b.dataset.scope = scope; b.onclick = () => tlBigToggle(scope); tlBigBtns.add(b); tlBigSync(); return b; }
  /* hdr1：監視器「HDR 以色調映射顯示」切換（參考 FCP 檢視器同名選項；main.js monHdrSet）。只在目前畫面是 HLG／PQ 時出現；aria-pressed＝色調映射開（＝成片樣子，U4 起是預設）、關＝用 EDR 看原樣。兩頁共用、設定存全域（main.js S.mon_hdr_edr） */
  const MONHDR_SVG = '<svg class="ico" viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><circle cx="8" cy="8" r="3"/><path d="M8 1.5v1.4M8 13.1v1.4M1.5 8h1.4M13.1 8h1.4M3.4 3.4l1 1M11.6 11.6l1 1M3.4 12.6l1-1M11.6 4.4l1-1"/></svg>';
  let monHdrSt = { hdr: false, tm: false }; const monHdrBtns = new Set(); let monHdrInit = false;
  function monHdrSync(st) { if (st) monHdrSt = st; for (const b of monHdrBtns) { b.hidden = !monHdrSt.hdr; b.setAttribute('aria-pressed', String(!!monHdrSt.tm)); const t = LC.t(monHdrSt.tm ? 'monhdr.on' : 'monhdr.off'); b.title = t; b.dataset.ml = t; } }
  function monHdrBtn(cls) {
    const b = document.createElement('button'); b.type = 'button'; b.className = cls || 'btn'; b.id = 'monHdrBtn'; b.hidden = true; b.innerHTML = MONHDR_SVG; b.setAttribute('aria-label', LC.t('monhdr.aria'));
    b.onclick = () => { try { root.APP.call('monitor_hdr', {}).then(r => { if (r && r.ok) monHdrSync(r); }).catch(() => {}); } catch (e) {} };
    monHdrBtns.add(b);
    if (!monHdrInit && root.APP && root.APP.call) { monHdrInit = true; if (root.APP.on) root.APP.on('monitor:hdr', st => monHdrSync(st)); root.APP.call('monitor_hdr', { get: true }).then(r => { if (r && r.ok) monHdrSync(r); }).catch(() => {}); }
    monHdrSync(); return b;
  }
  function monOutInit(o) {
    if (typeof document === 'undefined' || !root.APP || !root.APP.call) return;
    root.__monAction = (name, m) => { try { m = m || {}; const ev = { key: m.key || '', code: '', shiftKey: !!m.shift, altKey: !!m.alt, ctrlKey: !!m.mod, metaKey: !!m.mod, repeat: false, target: document.body, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; }, stopPropagation() {}, stopImmediatePropagation() {}, monOut: true };
      return o.fn(String(name), ev, String(m.key || '')) !== false; } catch (e) { console.error('[monout] action', name, e); return false; } };
    if (o.host && !monOutHint) {
      const h = document.createElement('div'); h.className = 'monout-hint'; h.dataset.layer = 'monitor-overlay'; h.hidden = true; h.setAttribute('role', 'status');
      const s = document.createElement('span'); s.className = 'monout-tx'; s.textContent = LC.t('monout.hint'); h.append(s);
      for (const [k, cmd, key] of [['back', 'monitor_pop', 'monout.btnBack'], ['find', 'monitor_find', 'monout.btnFind']]) { const b = document.createElement('button'); b.type = 'button'; b.className = 'btn ib'; b.dataset.monout = k; b.innerHTML = monOutIco(k); b.title = monKeyName(LC.t(key)); b.setAttribute('aria-label', monKeyName(LC.t(key))); b.onclick = () => { try { root.APP.call(cmd, k === 'back' ? { on: false } : {}); } catch (e) {} }; h.append(b); }
      o.host.append(h); monOutHint = h; }
    if (o.tc && !monOutTcObs) { let last = ''; const send = () => { if (!monOutOn) return; const t = (o.tc.firstChild && o.tc.firstChild.nodeType === 3 ? o.tc.firstChild.nodeValue : o.tc.textContent) || ''; if (t === last) return; last = t; try { root.APP.call('monout_tc', { text: t }); } catch (e) {} };
      monOutTcObs = new MutationObserver(send); monOutTcObs.observe(o.tc, { childList: true, characterData: true, subtree: true }); root.addEventListener('monout', () => { last = ''; send(); }); }
    if (root.APP.on) { root.APP.on('monitor:out', on => { monOutOn = !!on; if (!monOutOn) monOutSzSet(null); monOutSync(); }); root.APP.on('monitor:outsize', z => monOutSzSet(z)); }
    root.APP.call('monitor_embed').then(r => { monOutOk = !!(r && (r.pop != null ? r.pop : r.under)); monOutOn = !!(r && r.out); if (r && r.outsz) monOutSzSet(r.outsz); monOutSync(); }).catch(() => {});
  }
  if (typeof document !== 'undefined' && document.documentElement) { if (document.body) monEmbedInit(); else document.addEventListener('DOMContentLoaded', monEmbedInit); }
  /* placeFloating(el, anchor, o)：L6 選單／L9 提示共用。el＝已在 DOM 且可量測的浮層；anchor＝元素、{left,top,right,bottom} 或 {x,y} 點；
     o.prefer＝'below'|'above'|'right'|'left'（預設 below，放不下依序換邊）、o.gap（6）、o.avoid＝額外要避開的 rect 陣列、o.within＝邊界 rect（預設視窗）。
     依序試各邊，挑「完全在邊界內、不碰監視器／avoid」的第一個；都不行就挑重疊最小的，回傳 {x,y,side,overlap}（overlap>0＝仍有重疊，
     呼叫端可改走透明子視窗；A0 先不做）。 */
  function placeFloating(el, anchor, o) {
    o = o || {}; const gap = o.gap == null ? 6 : o.gap, hid = el.hidden; if (hid) el.hidden = false;
    const a = anchor && anchor.getBoundingClientRect ? anchor.getBoundingClientRect() : anchor && anchor.left != null ? anchor : { left: anchor.x, top: anchor.y, right: anchor.x, bottom: anchor.y };
    const w = el.offsetWidth, h = el.offsetHeight, B = o.within || { left: 4, top: 4, right: innerWidth - 4, bottom: innerHeight - 4 };
    const av = [monitorAvoid()].concat(o.avoid || []).filter(Boolean);   /* A0b：嵌入時不避讓監視器 */
    const clamp = (v, lo, hi) => Math.max(lo, Math.min(v, hi));
    const cx = clamp(a.left + (a.right - a.left) / 2 - w / 2, B.left, B.right - w), cy = clamp(a.top + (a.bottom - a.top) / 2 - h / 2, B.top, B.bottom - h);
    const sides = { below: [clamp(a.left, B.left, B.right - w), a.bottom + gap], above: [clamp(a.left, B.left, B.right - w), a.top - h - gap], right: [a.right + gap, cy], left: [a.left - w - gap, cy] };
    sides.below[0] = o.center ? cx : sides.below[0]; sides.above[0] = o.center ? cx : sides.above[0];
    const order = [o.prefer || 'below'].concat(['below', 'above', 'right', 'left']).filter((s, i, arr) => arr.indexOf(s) === i);
    const cand = order.map(s => ({ side: s, x: sides[s][0], y: sides[s][1] }));
    for (const r of av) { cand.push({ side: 'monBelow', x: clamp(a.left, B.left, B.right - w), y: r.bottom + gap }, { side: 'monRight', x: r.right + gap, y: cy }); }   /* 貼著監視器邊緣的備案 */
    let best = null;
    for (const c of cand) {
      const x = clamp(c.x, B.left, B.right - w), y = clamp(c.y, B.top, B.bottom - h);
      let ov = Math.abs(x - c.x) + Math.abs(y - c.y) > 1 ? 1e6 : 0;   /* 被邊界推回來＝這邊放不下 */
      for (const r of av) ov += Math.max(0, Math.min(x + w, r.right) - Math.max(x, r.left)) * Math.max(0, Math.min(y + h, r.bottom) - Math.max(y, r.top));
      if (!best || ov < best.overlap) best = { x, y, side: c.side, overlap: ov }; if (ov === 0) break;
    }
    const op = el.offsetParent && getComputedStyle(el).position !== 'fixed' ? el.offsetParent.getBoundingClientRect() : { left: 0, top: 0 };
    el.style.left = Math.round(best.x - op.left) + 'px'; el.style.top = Math.round(best.y - op.top) + 'px'; if (hid) el.hidden = true;
    return best;
  }
  function placeMenu(m, x, y, o) {
    o = o || {}; m.hidden = false; let left, top;
    if (o.within) { const w0 = o.within, r = { left: Math.max(w0.left, 0), top: Math.max(w0.top, 0), right: Math.min(w0.right, innerWidth), bottom: Math.min(w0.bottom, innerHeight) }; r.width = r.right - r.left; r.height = r.bottom - r.top;   /* w47c：within 再跟視窗（viewport）取交集——時間軸容器比可視範圍高／寬時，選單不能被放到視窗外（audit124 reel-std out_of_window） */
      m.style.maxHeight = Math.max(60, r.height - 8) + 'px'; const w = m.offsetWidth, h = Math.min(m.scrollHeight, r.height - 8);
      left = x + 2; top = y + 2; if (left + w > r.right - 4) left = Math.max(r.left + 4, r.right - w - 4); if (top + h > r.bottom - 4) top = Math.max(r.top + 4, r.bottom - h - 4); }
    else { const w = m.offsetWidth, h = m.offsetHeight, W = innerWidth, H = innerHeight, mon = o.avoid || monitorAvoid() || { bottom: 0, right: 0 };   /* A0：沒給 avoid 就用頁面回報的監視器矩形（placeFloating 同一來源） */
      left = Math.max(4, Math.min(x, W - w - 4)); top = Math.max(mon.bottom + 2, Math.min(y, H - h - 4));
      if (top + h > H - 2) { top = Math.max(4, Math.min(y, H - h - 4)); left = Math.max(mon.right + 4, Math.min(x, W - w - 4)); } }
    const op = m.offsetParent && getComputedStyle(m).position !== 'fixed' ? m.offsetParent.getBoundingClientRect() : { left: 0, top: 0 };   /* position:absolute 的選單換成父層座標 */
    m.style.left = (left - op.left) + 'px'; m.style.top = (top - op.top) + 'px';
  }

  /* ---------- 單按 Alt 不彈選單列 ---------- */
  function altGuard(ev) {
    if (ev.key !== 'Alt' || ev.ctrlKey || ev.metaKey || ev.shiftKey) return false;
    const a = document.activeElement; if (a && (a.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName))) return false;
    ev.preventDefault(); return true;
  }

  /* ---------- 播放速度（以訪談 #spd／jkl 為準） ---------- */
  const SPEEDS = [0.5, 1, 1.5, 2, 4, 8], JKL_MAX = 8, JKL_REV = LC.t('shared.top.02');
  function jklNext(cur, dir) { if (dir > 0) return cur >= 1 ? Math.min(JKL_MAX, cur * 2) : 1; return cur <= -1 ? Math.max(-JKL_MAX, cur * 2) : -1; }
  function speedMenu(o) {
    const b = o.btn, m = o.menu, sp = o.speeds || SPEEDS;
    b.setAttribute('aria-haspopup', 'menu'); b.setAttribute('aria-expanded', 'false'); m.setAttribute('role', 'menu'); if (!m.getAttribute('aria-label')) m.setAttribute('aria-label', LC.t('shared.speedMenu.01')); m.hidden = true;
    const isOpen = () => !m.hidden;
    function sync() { const v = o.get(); b.textContent = v + '×'; if (m.hidden) return; for (const x of m.querySelectorAll('button')) x.setAttribute('aria-checked', String(Number(x.dataset.v) === v)); }
    function hide() { if (m.hidden) return; m.hidden = true; b.setAttribute('aria-expanded', 'false'); }
    function show() { if (o.before) o.before();
      m.replaceChildren(...sp.map(v => { const x = document.createElement('button'); x.type = 'button'; x.setAttribute('role', 'menuitemradio'); x.dataset.v = String(v); x.textContent = v + '×'; x.onclick = () => { o.set(v); hide(); b.focus(); }; return x; }));
      m.hidden = false; b.setAttribute('aria-expanded', 'true'); sync(); const r = b.getBoundingClientRect();
      m.style.left = Math.max(4, Math.min(r.left, innerWidth - m.offsetWidth - 4)) + 'px'; m.style.top = (o.down ? Math.max(4, Math.min(r.bottom + 4, innerHeight - m.offsetHeight - 4)) : Math.max(4, r.top - m.offsetHeight - 4)) + 'px'; }
    b.onclick = () => { if (m.hidden) show(); else hide(); };
    window.addEventListener('mousedown', ev => { if (!m.hidden && !m.contains(ev.target) && ev.target !== b) hide(); }, true);
    window.addEventListener('blur', hide);   /* U11：點到別的頁面（指令台頂列、監視器）＝這頁收掉，不用 Esc */
    document.addEventListener('keydown', ev => { if (!m.hidden && ev.key === 'Escape') { ev.stopImmediatePropagation(); hide(); b.focus(); } }, true);
    return { show, hide, sync, isOpen };
  }

  /* ---------- 線稿鍵盤圖＋改鍵（2026-11-08 作者；keysPanel 的 o.kbd，兩頁共用）----------
     o.kbd＝{ page: 'talk'|'reel', mac, name()→目前鍵位名稱, desc(a)→這頁的說明, accels()→選單 accelerator, toast(m) }
     鍵帽小字＝目前修飾鍵層（上方切換鈕，或真的按住 Ctrl／⌘、Shift、Alt）在這頁的功能；點鍵＝指派動作／清除；點列表的鍵位＝錄新鍵（Esc 取消）。
     任何修改都存成「我的」鍵位（main.js keymap_custom_set，keymap.js rebind／unbindKey 算差異），兩頁與專案設定同步 */
  const KB_U = 40;
  const KB_FROW = [['escape', 1.5, 'Esc'], [null, 0.5], ['f1', 1], ['f2', 1], ['f3', 1], ['f4', 1], [null, 0.5], ['f5', 1], ['f6', 1], ['f7', 1], ['f8', 1], [null, 0.5], ['f9', 1], ['f10', 1], ['f11', 1], ['f12', 1]];
  const KB_MAIN = [
    [['`', 1], ['1', 1], ['2', 1], ['3', 1], ['4', 1], ['5', 1], ['6', 1], ['7', 1], ['8', 1], ['9', 1], ['0', 1], ['-', 1], ['=', 1], ['backspace', 2, 'Backspace']],
    [['tab', 1.5, 'Tab'], ...'qwertyuiop'.split('').map(c => [c, 1]), ['[', 1], [']', 1], ['\\', 1.5]],
    [['#caps', 1.75, 'Caps'], ...'asdfghjkl'.split('').map(c => [c, 1]), [';', 1], ["'", 1], ['enter', 2.25, 'Enter']],
    [['#lshift', 2.25], ...'zxcvbnm'.split('').map(c => [c, 1]), [',', 1], ['.', 1], ['/', 1], ['#rshift', 2.75]]];
  const KB_BOT_WIN = [['#lctrl', 1.25], ['#win', 1.25, 'Win'], ['#lalt', 1.25], ['space', 6.25, ''], ['#ralt', 1.25], ['#win2', 1.25, 'Win'], ['#menu', 1.25, 'Menu'], ['#rctrl', 1.25]];
  const KB_BOT_MAC = [['#fn', 1, 'fn'], ['#ctl', 1.25, '⌃'], ['#lalt', 1.25], ['#lcmd', 1.5], ['space', 5, ''], ['#rcmd', 1.5], ['#ralt', 1.25], [null, 2.25]];
  const KB_NAV = [[0, 0, 'insert', 'Ins'], [1, 0, 'home', 'Home'], [2, 0, 'pageup', 'PgUp'], [0, 1, 'delete', 'Del'], [1, 1, 'end', 'End'], [2, 1, 'pagedown', 'PgDn'], [1, 3, 'up', '↑'], [0, 4, 'left', '←'], [1, 4, 'down', '↓'], [2, 4, 'right', '→']];
  const KB_MODK = { '#lctrl': 'mod', '#rctrl': 'mod', '#lcmd': 'mod', '#rcmd': 'mod', '#lalt': 'alt', '#ralt': 'alt', '#lshift': 'shift', '#rshift': 'shift' };
  const KB_LAYERS = [[], ['mod'], ['shift'], ['alt'], ['mod', 'shift'], ['mod', 'alt'], ['alt', 'shift']];
  const kbPre = ms => ['mod', 'alt', 'shift'].filter(x => ms.indexOf(x) >= 0).map(x => x + '+').join('');
  const kbModName = (m, mac) => (m === 'mod' ? (mac ? '⌘' : 'Ctrl') : m === 'alt' ? (mac ? '⌥' : 'Alt') : (mac ? '⇧' : 'Shift'));
  const kbFit = (s, w) => { let n = 0, out = ''; for (const ch of String(s)) { const cw = /[\u0000-ÿ←→↑↓]/.test(ch) ? 5.6 : 9.6; if (n + cw > w) return out.replace(/.$/, '') + '…'; n += cw; out += ch; } return out; };   /* 依鍵寬截斷（hover 看全名） */
  function kbSection(o, st, toggle, panel) {
    const EK = root.EDITKEYS, K = o.kbd; if (!EK || !K) return null; const mac = !!K.mac, page = K.page === 'reel' ? 'reel' : undefined, plat = mac ? 'darwin' : 'win32';
    const kb = st.kb || (st.kb = { layer: [], live: null, force: false, report: null, files: null });
    const mk = (tag, cls, txt) => { const e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; };
    const NS = 'http://www.w3.org/2000/svg', sv = (tag, at) => { const e = document.createElementNS(NS, tag); for (const k in at || {}) e.setAttribute(k, at[k]); return e; };
    const name = () => K.name(), map = () => EK.KEYMAPS[name()] || {}, desc = a => (K.desc ? K.desc(a) : (EK.INFO[a] || [a])[0]), short = a => EK.SHORT[a] || desc(a).replace(/（.*$/, '');
    const L = k => EK.label(k, mac), toastM = m => { try { (K.toast || toast)(m); } catch (e) {} };
    const box = mk('div', 'kb'); box.id = (o.id || 'keysPop') + 'Kb';
    /* 修飾鍵層切換列 */
    const bar = mk('div', 'kbbar'); bar.setAttribute('role', 'group'); bar.setAttribute('aria-label', LC.t('shared.kbSection.01'));
    for (const ms of KB_LAYERS) { const b = mk('button', 'kbb', ms.length ? ms.map(m => kbModName(m, mac)).join(mac ? '' : '+') : LC.t('shared.kbSection.02')); b.type = 'button'; b.dataset.layer = kbPre(ms); b.onclick = () => { kb.layer = ms.slice(); kb.live = null; paint(); }; bar.append(b); }
    const showBtn = mk('button', 'kbb kbshow', LC.t('shared.kbSection.03')); showBtn.type = 'button'; showBtn.onclick = () => { kb.force = !kb.force; fit(); };
    bar.append(mk('span', 'kbsp'), showBtn);
    /* SVG 鍵盤 */
    const W = 18.5 * KB_U, H = 6.25 * KB_U, svg = sv('svg', { viewBox: '0 0 ' + W + ' ' + H, role: 'img', 'aria-label': LC.t('shared.kbSection.04') }), keys = [];
    const addKey = (k, x, y, w, cap) => { const g = sv('g', { class: 'k', 'data-k': k }); const r = sv('rect', { x: x * KB_U + 2, y: y * KB_U + 2, width: w * KB_U - 4, height: KB_U - 4, rx: 4 });
      const c = sv('text', { x: x * KB_U + 7, y: y * KB_U + 14, class: 'cap' }), f = sv('text', { x: x * KB_U + 7, y: y * KB_U + KB_U - 8, class: 'fn' }), t = sv('title');
      c.textContent = cap; g.append(t, r, c, f); svg.append(g); keys.push({ k, g, f, t, w: w * KB_U - 9, cap }); };   /* 字可用寬度：鍵寬 − 左右留白（1u 鍵放得下 3 個中文字） */
    const capOf = (k, cap) => cap != null ? cap : KB_MODK[k] ? kbModName(KB_MODK[k], mac) : k.length === 1 ? k.toUpperCase() : /^f\d+$/.test(k) ? k.toUpperCase() : k;
    { let x = 0; for (const [k, w, cap] of KB_FROW) { if (k) addKey(k, x, 0, w, capOf(k, cap)); x += w; } }
    KB_MAIN.concat([mac ? KB_BOT_MAC : KB_BOT_WIN]).forEach((row, i) => { let x = 0; for (const [k, w, cap] of row) { if (k) addKey(k, x, 1.25 + i, w, capOf(k, cap)); x += w; } });
    for (const [cx, cy, k, cap] of KB_NAV) addKey(k, 15.5 + cx, 1.25 + cy, 1, cap);
    const wrap = mk('div', 'kbsvg'); wrap.append(svg);
    const info = mk('div', 'kbinfo'); info.setAttribute('aria-live', 'polite');
    const hint = LC.t('shared.kbSection.05');
    const cfm = mk('div', 'kbconfirm'); cfm.hidden = true;
    const layerPre = () => kbPre(kb.live || kb.layer);
    const actOf = d => EK.actionOf(name(), d, page);
    function paint(hl) {
      const pre = layerPre(), ms = kb.live || kb.layer;
      for (const b of bar.querySelectorAll('[data-layer]')) b.setAttribute('aria-pressed', String(b.dataset.layer === pre));
      for (const it of keys) { const mod = KB_MODK[it.k]; it.g.classList.remove('on', 'hl', 'pressed');
        if (it.k[0] === '#') { it.g.classList.add('mod'); if (mod && ms.indexOf(mod) >= 0) it.g.classList.add('pressed'); if (!mod) it.g.classList.add('dis'); it.f.textContent = ''; it.t.textContent = mod ? LC.t('shared.c.paint.01', { cap: it.cap + '' }) : LC.t('shared.c.paint.02', { cap: it.cap + '' }); continue; }
        const d = pre + it.k, a = actOf(d); it.g.dataset.d = d; it.g.dataset.a = a || '';
        if (a) { it.g.classList.add('on'); it.f.textContent = kbFit(short(a), it.w); it.t.textContent = LC.t('shared.x.pair', { a: L(d) + '', b: desc(a) + '' }); } else { it.f.textContent = ''; it.t.textContent = LC.t('shared.c.paint.03', { L: L(d) + '' }); }
        if (hl && hl.indexOf(d) >= 0) it.g.classList.add('hl'); }
    }
    svg.addEventListener('mouseover', ev => { const g = ev.target.closest && ev.target.closest('.k'); if (!g) return; const d = g.dataset.d, a = g.dataset.a;
      if (!d) { info.textContent = g.querySelector('title').textContent; return; } info.textContent = a ? LC.t('shared.c.kbSection.01', { L: L(d) + '', desc: desc(a) + '', v: EK.labels(name(), a, mac) || L(d) + '' }) : LC.t('shared.c.kbSection.02', { L: L(d) + '' }); });
    svg.addEventListener('mouseleave', () => { info.textContent = hint; });
    svg.addEventListener('click', ev => { const g = ev.target.closest && ev.target.closest('.k'); if (!g) return; const k = g.dataset.k, mod = KB_MODK[k];
      if (mod) { const i = kb.layer.indexOf(mod); if (i >= 0) kb.layer.splice(i, 1); else kb.layer.push(mod); kb.live = null; paint(); return; }
      if (k[0] === '#') return; openMenu(g.dataset.d, g); });
    /* 列表 hover → 鍵盤打亮（切到那個鍵所在的修飾鍵層） */
    function highlight(a) { if (!a) { kb.live = null; paint(); return; } const ks = (map()[a] || []); if (!ks.length) { paint(); return; }
      const k0 = ks[0], parts = k0.split('+'); parts.pop(); kb.live = parts.length ? parts : null; if (!kb.live && kb.layer.length) kb.live = [];
      paint(ks.filter(k => { const p = k.split('+'); p.pop(); return kbPre(p) === layerPre(); })); }
    /* 改鍵：確認（會取代誰、選單、系統鍵）→ main.js 存「我的」 */
    async function apply(cmd, args, msg) {
      let r = null; try { r = await root.APP.call(cmd, args || {}); } catch (e) { r = { error: String(e.message || e) }; }
      if (!r || r.error || r.canceled) { if (r && r.error) toastM(r.error); return r; }
      if (r.report) kb.report = r.report;
      try { if (root.setKeymapCustom) root.setKeymapCustom(r.custom || null); if (root.setKeymap) root.setKeymap(r.current || 'custom', true); } catch (e) {}
      if (msg) toastM(msg); return r;
    }
    const nm = a => LC.t('shared.x.quote', { s: short(a) + '' });
    function confirmBind(a, key, old) {
      const ck = EK.bindCheck(name(), a, key, plat, K.accels ? K.accels() : []), msgs = [];
      if (ck.lost.length) msgs.push(LC.t('shared.c.confirmBind.01', { join: ck.lost.map(nm).join(LC.t('shared.x.sepList')) + '' }));
      for (const m of ck.menu) msgs.push(LC.t('shared.c.confirmBind.02', { m: m + '' }));
      msgs.push(...ck.warn);
      const go = () => { const r = EK.rebind(name(), a, key, old); if (!r) return; apply('keymap_custom_set', { def: r.def }, L(key) + ' → ' + nm(a) + (r.lost.length ? LC.t('shared.c.go.01', { join: r.lost.map(nm).join(LC.t('shared.x.sepList')) + '' }) : '')); };
      if (!msgs.length) { go(); return; }
      cfm.replaceChildren(mk('b', '', LC.t('shared.c.confirmBind.03', { L: L(key) + '', nm: nm(a) + '' })), ...msgs.map(m => mk('div', '', m)));
      const row = mk('div', 'kbrow'), y = mk('button', 'kbb ok', LC.t('shared.confirmBind.01')), n = mk('button', 'kbb', LC.t('shared.confirmBind.02')); y.type = n.type = 'button';
      y.onclick = () => { cfm.hidden = true; go(); }; n.onclick = () => { cfm.hidden = true; }; row.append(y, n); cfm.append(row); cfm.hidden = false; try { y.focus(); } catch (e) {}
    }
    /* 點鍵 → 指派選單（依區域分組、可搜尋）＋清除這個鍵 */
    function openMenu(d, g) {
      closeMenu(); const cur = actOf(d), m = mk('div', 'ctx kbmenu'); m.setAttribute('role', 'menu'); m.id = 'kbMenu';
      m.append(mk('div', 'kbmh', L(d) + (cur ? LC.t('shared.c.openMenu.01', { short: short(cur) + '' }) : LC.t('shared.openMenu.01'))));
      const q = mk('input', 'field kbq'); q.type = 'search'; q.placeholder = LC.t('shared.openMenu.02'); q.setAttribute('aria-label', LC.t('shared.openMenu.02')); m.append(q);
      const list = mk('div', 'kbml'); m.append(list);
      const acts = Object.keys(EK.INFO).filter(a => (page === 'reel' ? EK.inReel : EK.inTalk)(a) && (!K.has || K.has(a)));
      const fill = () => { const s = q.value.trim().toLowerCase(); list.replaceChildren();
        for (const [ar, title] of o.infoAreas) { const its = acts.filter(a => ((EK.INFO[a][1] === 't' && page === 'reel') ? 'r' : EK.INFO[a][1]) === ar && (!s || (desc(a) + short(a) + a).toLowerCase().indexOf(s) >= 0)); if (!its.length) continue;
          list.append(mk('div', 'kbmg', title));
          for (const a of its) { const b = mk('button', '', null); b.type = 'button'; b.setAttribute('role', 'menuitem'); b.dataset.act = a; b.title = desc(a); b.append(mk('span', '', short(a)), mk('kbd', '', EK.labels(name(), a, mac) || '—')); if (a === cur) b.setAttribute('aria-current', 'true');
            b.onclick = () => { closeMenu(); if (a !== cur) confirmBind(a, d); }; list.append(b); } } };
      fill(); q.addEventListener('input', fill);
      const clr = mk('button', 'kbclr', LC.t('shared.openMenu.03')); clr.type = 'button'; clr.dataset.act = '__clear'; clr.disabled = !cur;
      clr.onclick = () => { closeMenu(); const r = EK.unbindKey(name(), d, page); apply('keymap_custom_set', { def: r.def }, LC.t('shared.c.onclick.02', { L: L(d) + '', v: (r.lost.length ? LC.t('shared.c.onclick.01', { join: r.lost.map(nm).join(LC.t('shared.x.sepList')) + '' }) : '') + '' })); };
      m.append(clr); document.body.append(m);
      const rr = g.getBoundingClientRect(), mw = m.offsetWidth || 240, mh = m.offsetHeight || 300; let x = rr.left, y = rr.bottom + 4;
      if (x + mw > innerWidth - 8) x = innerWidth - 8 - mw; if (y + mh > innerHeight - 8) y = Math.max(8, rr.top - 4 - mh); m.style.left = Math.max(8, x) + 'px'; m.style.top = y + 'px';
      st.menu = m; setTimeout(() => { try { q.focus(); } catch (e) {} }, 0);
    }
    function closeMenu() { if (st.menu) { st.menu.remove(); st.menu = null; } }
    /* 「我的」鍵位列：狀態、匯入、重設、刪除 */
    const mine = mk('div', 'kbbar kbmine');
    const cus = EK.getCustom ? EK.getCustom() : null, isC = name() === 'custom' && cus;
    mine.append(mk('span', 'kbst', isC ? LC.t('shared.c.kbSection.03', { v: (EK.NAME[cus.base]) + '', length: (Object.keys(cus.over || {}).length) + '' }) : LC.t('shared.c.kbSection.04', { v: (EK.NAME[name()]) + '' })));
    const bt = (t, f, id) => { const b = mk('button', 'kbb', t); b.type = 'button'; if (id) b.dataset.kb = id; b.onclick = f; mine.append(b); return b; };
    bt(LC.t('shared.kbSection.06'), () => importPane(), 'import');
    if (isC) { bt(LC.t('shared.kbSection.07'), () => apply('keymap_custom_reset', { base: 'pr' }, LC.t('shared.kbSection.08')), 'resetPr'); bt(LC.t('shared.kbSection.09'), () => apply('keymap_custom_reset', { base: 'fcp' }, LC.t('shared.kbSection.10')), 'resetFcp'); bt(LC.t('shared.kbSection.14'), () => apply('keymap_custom_reset', { base: 'cc' }, LC.t('shared.kbSection.15')), 'resetCc');
      bt(LC.t('shared.kbSection.11'), () => apply('keymap_custom_del', {}, LC.t('shared.kbSection.12')), 'del'); }
    const imp = mk('div', 'kbimp'); imp.hidden = !kb.files && !kb.report;
    function paintImp() {
      imp.replaceChildren();
      if (kb.report) { const R = kb.report, ps = R.pushed || [];
        const rep = mk('div', 'kbrep'); rep.append(mk('b', '', LC.t('shared.c.paintImp.02', { source: R.source + '', applied: R.applied + '', skipped: R.skipped + '', v: (ps.length ? LC.t('shared.c.paintImp.01', { length: ps.length + '' }) : '') + '' })));
        if (ps.length) rep.append(mk('div', '', LC.t('shared.c.paintImp.03', { join: ps.map(p => LC.t('shared.x.paren', { a: short(p.a) + '', b: L(p.key) + '' })).join(LC.t('shared.x.sepList')) + '' })));
        if ((R.skippedNames || []).length) rep.append(mk('div', 'kbsk', LC.t('shared.c.paintImp.05', { join: R.skippedNames.join(LC.t('shared.x.sepList')) + '', v: (R.skippedTotal > R.skippedNames.length ? LC.t('shared.c.paintImp.04', { skippedTotal: R.skippedTotal + '' }) : '') + '' })));
        const x = mk('button', 'kbb', LC.t('shared.paintImp.01')); x.type = 'button'; x.onclick = () => { kb.report = null; kb.files = null; imp.hidden = true; }; rep.append(x); imp.append(rep); return; }
      if (!kb.files) return; imp.append(mk('b', '', kb.files.length ? LC.t('shared.paintImp.02') : LC.t('shared.paintImp.03')));
      for (const f of kb.files) { const b = mk('button', 'kbfile', null); b.type = 'button'; b.title = f.path; b.append(mk('span', '', (f.kind === 'kys' ? 'Premiere ' + f.version : 'Final Cut Pro') + LC.t('shared.x.sepGap') + f.name), mk('span', 'kbsk', new Date(f.mtime).toLocaleDateString()));
        b.onclick = () => apply('keymap_import', { path: f.path }, LC.t('shared.c.onclick.03', { name: f.name + '' })); imp.append(b); }
      const row = mk('div', 'kbrow'), pk = mk('button', 'kbb', LC.t('shared.paintImp.04')), x = mk('button', 'kbb', LC.t('shared.confirmBind.02')); pk.type = x.type = 'button';
      pk.onclick = () => apply('keymap_import', { pick: true }, LC.t('shared.onclick.01')); x.onclick = () => { kb.files = null; imp.hidden = true; }; row.append(pk, x); imp.append(row);
    }
    async function importPane() { kb.report = null; let r = null; try { r = await root.APP.call('keymap_import_scan', {}); } catch (e) {} kb.files = (r && r.files) || []; imp.hidden = false; paintImp(); }
    paintImp();
    /* 沒有鍵的動作 → 點了錄鍵 */
    const ub = mk('div', 'kbbar kbub'), ubs = EK.unbound(name(), page).filter(a => !K.has || K.has(a));
    if (ubs.length) { ub.append(mk('span', 'kbst', LC.t('shared.kbSection.13'))); for (const a of ubs) { const b = mk('button', 'kbb', short(a)); b.type = 'button'; b.dataset.rec = a; b.title = LC.t('shared.c.kbSection.05', { desc: desc(a) + '' }); b.onclick = () => record(a, null, b); ub.append(b); } } else ub.hidden = true;
    /* 錄鍵：按下新的鍵（Esc 取消）；window capture 先於頁面快捷鍵與面板的 Esc */
    function record(a, old, el) { stopRec(); st.rec = { a, old, el, txt: el.textContent }; el.textContent = LC.t('shared.record.01'); el.classList.add('rec'); info.textContent = LC.t('shared.c.record.01', { nm: nm(a) + '' }); }
    function stopRec() { if (st.rec && st.rec.el && st.rec.el.isConnected) { st.rec.el.textContent = st.rec.txt; st.rec.el.classList.remove('rec'); } st.rec = null; }
    box.__record = record; box.__highlight = highlight; box.__paint = paint; box.__bind = confirmBind; box.__stopRec = stopRec; box.__closeMenu = closeMenu;
    /* 寬度不夠：等比縮小（SVG viewBox）；窄於 460px 收成「顯示鍵盤」 */
    function fit() { const w = panel.clientWidth || 0, narrow = w > 0 && w < 460; wrap.hidden = narrow && !kb.force; showBtn.hidden = !narrow; showBtn.textContent = wrap.hidden ? LC.t('shared.kbSection.03') : LC.t('shared.fit.01'); }
    if (typeof ResizeObserver === 'function') { try { new ResizeObserver(fit).observe(panel); } catch (e) {} }
    info.textContent = hint; box.append(mine, imp, bar, wrap, info, cfm, ub); paint(); setTimeout(fit, 0);
    return box;
  }

  /* ---------- 快捷鍵總覽「?」面板（以訪談 keysPop 為準） ---------- */
  function keysPanel(o) {
    const st = { el: null, t: 0, pin: false, auto: false }, b = o.btn, id = o.id || 'keysPop';
    const isOpen = () => !!st.el && st.el.isConnected && !st.el.hidden;
    const sched = fn => { clearTimeout(st.t); st.t = setTimeout(fn, 300); };
    const leave = () => { if (!st.auto || st.pin) { clearTimeout(st.t); return; } sched(() => { if (st.auto && !st.pin) toggle(false); }); };
    const mk = (tag, cls, txt) => { const e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; };
    function build() {
      const p = mk('div', 'keyspop'); p.id = id; p.setAttribute('role', 'dialog'); p.setAttribute('aria-label', LC.t('shared.build.01')); p.hidden = true;
      const hd = mk('div', 'kh'), t = mk('b', '', o.title ? o.title() : LC.t('shared.build.02')); t.id = 'keysMap'; hd.append(t);
      if (o.settings) { const go = mk('button', 'btn kgo', LC.t('shared.build.03')); go.type = 'button'; go.title = LC.t('shared.build.04'); go.onclick = () => { toggle(false); o.settings(); }; hd.append(go); }
      const x = mk('button', 'btn kx', LC.t('shared.build.05')); x.type = 'button'; x.onclick = () => toggle(false); hd.append(mk('span', '', LC.t('shared.build.06')), x);
      const kbx = o.kbd ? kbSection(o, st, toggle, p) : null; st.kbEl = kbx;   /* 線稿鍵盤圖（2026-11-08） */
      const cols = mk('div', 'kcols'), rows = o.rows();
      for (const [g, name] of o.infoAreas) { const sec = mk('section'); sec.append(mk('h4', '', name));
        for (const [k, v, gg, a] of rows) if ((gg || 'p') === g) { const row = mk('div', 'kr'), kd = mk('kbd', '', k); row.append(kd, mk('span', '', v)); sec.append(row);
          if (a && kbx) { row.dataset.a = a; row.addEventListener('mouseenter', () => kbx.__highlight(a)); row.addEventListener('mouseleave', () => kbx.__highlight(null));
            if (a !== 'cam') { kd.classList.add('kbrec'); kd.tabIndex = 0; kd.setAttribute('role', 'button'); kd.title = LC.t('shared.build.07');
              const go = () => { const ks = ((root.EDITKEYS.KEYMAPS[o.kbd.name()] || {})[a] || []).filter(q => (root.EDITKEYS.HIDE || []).indexOf(q) < 0); kbx.__record(a, ks.length ? ks[0] : null, kd); };
              kd.addEventListener('click', go); kd.addEventListener('keydown', ev => { if (ev.key === 'Enter') { ev.preventDefault(); ev.stopPropagation(); go(); } }); } } }
        cols.append(sec); }
      const all = (o.conflicts && o.conflicts()) || [], cf = all.filter(c => c.level === '衝突'); let warn = null;
      if (cf.length) { warn = mk('details', 'kwarn'); warn.style.cssText = 'margin:2px 0 6px;color:var(--mute);font-size:12.5px'; const sy = mk('summary', '', LC.t('shared.c.build.01', { length: cf.length + '' })); sy.style.cursor = 'pointer'; warn.append(sy);
        for (const c of all) { const r = mk('div', '', (c.level === '衝突' ? LC.t('shared.x.lvConflict') : c.level === '警告' ? LC.t('shared.x.lvWarn') : c.level) + LC.t('shared.x.sepGap') + c.keys + LC.t('shared.x.sepGap') + c.note); r.style.cssText = 'padding:1px 0 1px 14px'; warn.append(r); } }
      const lay = mk('details', 'klayers'), lsu = mk('summary', '', STR.layersTitle); lay.append(lsu, mk('p', '', STR.layersIntro));   /* A0 介面結構簡圖：由上往下＝由上層到下層（樣式 theme.css .klayers） */
      const stack = mk('div', 'kstack'); for (const [lv, nm, ex] of STR.layersRows) { const r = mk('div', 'kl'); r.dataset.lv = lv; r.style.setProperty('--kl', String(+lv.slice(1))); r.append(mk('b', '', lv), mk('span', 'kn', nm), mk('span', 'ke', ex)); stack.append(r); } lay.append(stack);
      p.append(hd); if (warn) p.append(warn); if (kbx) p.append(kbx); p.append(cols, lay); document.body.append(p);
      p.addEventListener('mouseenter', () => clearTimeout(st.t)); p.addEventListener('mouseleave', leave);
      return p;
    }
    function toggle(on) {
      let p = st.el && st.el.isConnected ? st.el : null; if (on == null) on = !p || p.hidden; if (!p && !on) return;
      if (!p) p = st.el = build();
      if (on && o.place) o.place(p);
      p.hidden = !on; if (on) p.scrollTop = 0;
      if (!on) { st.pin = false; st.auto = false; clearTimeout(st.t); if (st.kbEl) { st.kbEl.__closeMenu(); st.kbEl.__stopRec(); } if (st.kb) st.kb.live = null; } else st.auto = false;
      if (b) b.setAttribute('aria-expanded', String(!!on));
      if (o.cover) { try { o.cover(!!on); } catch (e) {} }   /* 總覽佔滿整個視窗：原生 mpv 監視器蓋得過網頁 → 開時藏起來、關時還原（各頁給 o.cover；不動播放狀態） */
    }
    let kbNav = false; document.addEventListener('keydown', ev => { if (ev.key === 'Tab') kbNav = true; }, true);   /* U11：開頁預設關——只有使用者真的按過 Tab 才讓「Tab 到鈕」自動開（頁面剛載入焦點落在鈕上不算） */
    if (b) {
      b.setAttribute('aria-haspopup', 'dialog'); b.setAttribute('aria-expanded', 'false');
      b.addEventListener('mouseleave', leave);   /* 2026-11-11：總覽改全畫面，不再滑過自動開（會蓋住鈕本身）；點／Focus／?／F1 開，Esc／再按一次關 */
      b.addEventListener('click', () => { clearTimeout(st.t); if (isOpen() && st.pin) { toggle(false); return; } toggle(true); st.pin = true; st.auto = false; });
      b.addEventListener('focus', () => { try { if (kbNav && b.matches(':focus-visible')) { toggle(true); st.auto = false; } } catch (e) {} });
      b.addEventListener('blur', () => { if (!st.pin && isOpen() && !st.el.matches(':hover')) { st.auto = true; sched(() => { if (st.auto && !st.pin) toggle(false); }); } });
    }
    /* 鍵盤圖（o.kbd）：錄鍵中＝攔下這個鍵（window capture 先於頁面快捷鍵與下面的 Esc 關面板）；按住 Ctrl／⌘、Shift、Alt＝即時切換顯示的修飾鍵層；指派選單開著時 Esc 只關選單 */
    const MODKEY = /^(Control|Meta|Shift|Alt|OS)$/;
    const liveLayer = ev => { const ms = []; if (ev.ctrlKey || ev.metaKey) ms.push('mod'); if (ev.altKey) ms.push('alt'); if (ev.shiftKey) ms.push('shift'); st.kb.live = ms.length ? ms : null; st.kbEl.__paint(); };
    if (o.kbd) {
      root.addEventListener('keydown', ev => { if (!isOpen() || !st.kbEl) return;
        if (st.rec) { if (MODKEY.test(ev.key)) return; ev.preventDefault(); ev.stopImmediatePropagation(); if (ev.key === 'Escape') { st.kbEl.__stopRec(); return; }
          const d = root.EDITKEYS.keyDesc(ev); if (!d) return; const r = st.rec; st.kbEl.__stopRec(); st.kbEl.__bind(r.a, d, r.old); return; }
        if (st.menu && ev.key === 'Escape') { ev.preventDefault(); ev.stopImmediatePropagation(); st.kbEl.__closeMenu(); return; }
        if (MODKEY.test(ev.key) && st.kb) liveLayer(ev); }, true);
      root.addEventListener('keyup', ev => { if (isOpen() && st.kbEl && st.kb && MODKEY.test(ev.key)) liveLayer(ev); }, true);
      root.addEventListener('blur', () => { if (st.kb && st.kb.live && st.kbEl) { st.kb.live = null; st.kbEl.__paint(); } });
    }
    document.addEventListener('keydown', ev => { if (ev.key === 'Escape' && isOpen()) { ev.stopImmediatePropagation(); ev.preventDefault(); toggle(false); } }, true);
    document.addEventListener('mousedown', ev => { if (!ev.target.closest) return; if (st.menu && !ev.target.closest('.kbmenu')) st.kbEl && st.kbEl.__closeMenu(); if (!isOpen()) return; if (!st.el.contains(ev.target) && !ev.target.closest('.keyshint') && !ev.target.closest('.kbmenu')) toggle(false); }, true);   /* 點外面關（不吃掉這次點擊）；指派選單在 body 下，不算外面 */
    return { toggle, isOpen, el: () => st.el };
  }

  /* ---------- A8 S3：舞台排程器（knowledge/設計_AI排片動畫_A8.md §5、§7）：一條迴圈驅動所有 AI 演出動畫 ----------
     createStage(env)：env＝{ now(), raf(cb)→id, caf(id), setT(cb,ms)→id, clearT(id), still()→bool（減少動畫／頁面看不到＝直接到位） }（測試給假時鐘）
     tween(ms, step(u, dt), o)  時間軸上的一段動畫：step 每格拿到 0～1；o.alive()＝false 就停（o.abortFinal＝停的那一格補一次 step(1)）；回傳 Promise（結束／被停都 resolve）
     push(op) / pushBatch(ops)  動作稿進佇列，一個個交給 handlers.play(op, {ms, speed, n})（回 Promise）演；handlers.settle(op)＝不演、直接畫到結果；handlers.fail(op)＝這步沒做成
     速度：1×／2×（setSpeed）；每步 ms＝clamp(基本時長÷速度, 120, 800)；佇列等著演的 >6 步自動 1.5×、>15 步只演最後一步、其餘直接到位（追趕）
     自動排片一次 N 段（pushBatch、src 'auto'）：總長 ≤6 秒；N>24 只演前 8＋最後 1、中間一次到位
     skip()＝清佇列、全部直接到位、這回合之後的 op 也直接到位（資料本來就先落地，這裡只影響畫面）；stop()＝skip＋handlers.onStop（呼叫端中斷 AI）；beginTurn()＝新回合重置
     量測：每格迴圈本體花的時間（performance.now 差）記起來；report()＝{ p50, p95, max, frames, dropped, ops, ms, skipped, longtasks }，回合結束 flush() 交給 env.write(report)
     迴圈沒東西動就停；rAF 在視窗被遮住時不來（舊演出就是因此不用 rAF），所以每格同時掛一個 50ms 的備援計時器，誰先到誰跑 */
  /*STAGE-BEGIN*/
  function createStage(env) {
    const H = { play: null, settle: null, fail: null, onStop: null, idle: null, onFrame: null, drain: null, cancel: null };
    const tasks = []; let raf = 0, tmr = 0, last = 0, genS = 0, speed = 1, playing = false, skipRest = false, stopped = false, idleT = 0;
    const Q = []; let cur = null;
    const st = { work: [], frames: 0, dropped: 0, ops: 0, ms: 0, skipped: false, longtasks: [], draws: [] };
    const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
    function frame() {
      if (raf) { try { env.caf(raf); } catch (e) {} raf = 0; } if (tmr) { env.clearT(tmr); tmr = 0; }
      const t0 = env.now(), dt = last ? t0 - last : 16; last = t0; if (st.frames && dt > 34) st.dropped++;
      for (let i = 0; i < tasks.length; i++) { const k = tasks[i]; let u = clamp((t0 - k.t0) / k.ms, 0, 1), dead = false;
        try { if (k.alive && !k.alive()) { dead = true; if (k.abortFinal) k.step(1, dt); } else { k.step(u, dt); } } catch (e) { dead = true; }
        if (dead || u >= 1) { tasks.splice(i--, 1); k.res(); } }
      if (H.onFrame) { try { H.onFrame(t0, dt); } catch (e) {} }
      st.frames++; st.work.push(env.now() - t0); if (st.work.length > 4000) st.work.shift();
      if (tasks.length) arm(); else last = 0;
    }
    function arm() { if (raf || tmr) return; raf = env.raf(frame); tmr = env.setT(frame, 50); }
    function tween(ms, step, o) {
      o = o || {}; if (!(ms > 0) || env.still()) { try { step(1, 0); } catch (e) {} return Promise.resolve(); }
      return new Promise(res => { tasks.push({ t0: env.now(), ms, step, alive: o.alive, abortFinal: o.abortFinal, res }); arm(); });
    }
    const BASE = { scan: 8000, add: 650, del: 350, move: 500, trim: 450, speed: 400, trans: 450, mod: 300, card: 400, music: 500, cam: 500, cut: 400, keep: 400, trim2: 450 };
    const stepMs = (op, n, batchMs) => clamp((batchMs || BASE[op.op] || 400) / (speed * (n > 6 ? 1.5 : 1)), 120, op.maxMs || 800);   /* op.maxMs：訪談掃描那一步要 8 秒，超過預設 800 上限 */
    function bump() { if (idleT) env.clearT(idleT); idleT = 0; if (H.idle) idleT = env.setT(() => { idleT = 0; try { H.idle(); } catch (e) {} }, 20000); }
    function settleOne(op) { if (op.failed) { try { H.fail && H.fail(op); } catch (e) {} return; } try { H.settle && H.settle(op); } catch (e) {} }
    async function pump() {
      if (playing) return; playing = true; const g = genS; await null;   /* 讓同一批 push 先全進佇列，再決定要不要追趕 */
      try {
        while (Q.length && g === genS) {
          const n = Q.filter(o => !o.batchMs).length;   /* 追趕只算沒有排好時長的步；自動排片那批（batchMs）照自己的規則 */
          if (n > 15) { const keep = Q.splice(Q.length - 1, 1)[0]; for (const o of Q.splice(0)) settleOne(o); Q.push(keep); }
          const op = Q.shift(); cur = op;
          if (op.quick || op.failed && !H.fail) { settleOne(op); cur = null; continue; }
          const ms = stepMs(op, op.batchMs ? 1 : Q.length + 1, op.batchMs); const t0 = env.now();
          try { if (op.failed) { await (H.fail && H.fail(op, { ms })); } else { await (H.play ? H.play(op, { ms, speed, n: Q.length + 1 }) : settleOne(op)); } } catch (e) { st.error = String(e && e.message || e); settleOne(op); }
          st.ms += env.now() - t0; cur = null;
        }
      } finally { if (g === genS) { playing = false; cur = null; if (!Q.length && H.drain) { try { H.drain(); } catch (e) {} } } }   /* 佇列演完（H.drain：呼叫端收尾、時間軸回到真實資料） */
    }
    const api = {
      handlers: H, tween, tasks: () => tasks.length, running: () => !!(raf || tmr), queued: () => Q.length + (cur ? 1 : 0), speed: () => speed, skipped: () => skipRest,
      setSpeed(v) { speed = v >= 2 ? 2 : 1; return speed; },
      beginTurn() { genS++; Q.length = 0; cur = null; playing = false; skipRest = false; stopped = false; st.work = []; st.frames = 0; st.dropped = 0; st.ops = 0; st.ms = 0; st.skipped = false; st.longtasks = []; st.draws = []; last = 0; bump(); },
      push(op) { st.ops++; bump(); if (skipRest || stopped) { settleOne(op); return; } Q.push(op); pump(); },
      pushBatch(ops) {
        ops = ops.slice(); if (!ops.length) return; const auto = ops.every(o => o.src === 'auto'), N = ops.length;
        if (auto && N > 1) { const show = N > 24 ? 9 : N, per = Math.max(120, Math.min(650, 6000 / show)); ops.forEach((o, i) => { o.batchMs = per * speed; if (N > 24 && i >= 8 && i < N - 1) o.quick = true; }); }
        for (const o of ops) api.push(o);
      },
      skip() { genS++; skipRest = true; st.skipped = true; const L = Q.splice(0); const c = cur; cur = null; playing = false; try { H.cancel && H.cancel(c); } catch (e) {} if (c) settleOne(c); for (const o of L) settleOne(o); for (const k of tasks.splice(0)) { try { k.step(1, 0); } catch (e) {} k.res(); } try { H.drain && H.drain(); } catch (e) {} return true; },
      stop() { const r = api.skip(); stopped = true; try { H.onStop && H.onStop(); } catch (e) {} return r; },
      noteDraw(ms) { st.draws.push(ms); if (st.draws.length > 500) st.draws.shift(); },   /* 落地那一格時間軸本體 draw() 花的時間（>4ms 就該改用覆蓋層畫位移後的影子） */
      noteLongtask(ms) { if (ms > 50) st.longtasks.push(Math.round(ms)); },
      report() { const w = st.work.slice().sort((a, b) => a - b), q = p => w.length ? w[Math.min(w.length - 1, Math.floor(p * w.length))] : 0, r2 = v => Math.round(v * 100) / 100;
        return { p50: r2(q(0.5)), p95: r2(q(0.95)), max: r2(w.length ? w[w.length - 1] : 0), frames: st.frames, dropped: st.dropped, ops: st.ops, ms: Math.round(st.ms), skipped: st.skipped, longtasks: st.longtasks.slice(), draws: st.draws.length, drawMax: r2(st.draws.length ? Math.max(...st.draws) : 0), drawP95: r2((() => { const d = st.draws.slice().sort((a, b) => a - b); return d.length ? d[Math.min(d.length - 1, Math.floor(0.95 * d.length))] : 0; })()), error: st.error }; },
      flush() { const r = api.report(); try { env.write && env.write(r); } catch (e) {} return r; },
    };
    return api;
  }
  /*STAGE-END*/
  const STAGE = createStage({ now: () => performance.now(), raf: f => requestAnimationFrame(f), caf: id => cancelAnimationFrame(id), setT: (f, ms) => setTimeout(f, ms), clearT: id => clearTimeout(id), still: () => REDUCE_MOTION.matches || document.hidden, write: r => { try { const B = root.APP || root.WULING_BRIDGE; if (B && B.call) { const p = B.call('ai_stage_log', r); if (p && p.catch) p.catch(() => {}); } } catch (e) {} } });   /* 回合結束的量測寫 HOME/logs/ai_stage.json（main.js ai_stage_log） */

  /*GEO-BEGIN*/
  /* A8 S4：游標路徑避開監視器（嵌入前監視器是原生視窗，網頁游標畫在它底下看不到）。純函式：線段是否穿過矩形、繞行折線 */
  function segHitsRect(x0, y0, x1, y1, r) {   // Liang–Barsky：線段與矩形（含邊）相交
    let t0 = 0, t1 = 1; const dx = x1 - x0, dy = y1 - y0, P = [-dx, dx, -dy, dy], Qs = [x0 - r.left, r.right - x0, y0 - r.top, r.bottom - y0];
    for (let i = 0; i < 4; i++) { if (P[i] === 0) { if (Qs[i] < 0) return false; } else { const t = Qs[i] / P[i]; if (P[i] < 0) { if (t > t1) return false; if (t > t0) t0 = t; } else { if (t < t0) return false; if (t < t1) t1 = t; } } }
    return true;
  }
  function routeAround(x0, y0, x1, y1, rect, pad) {   // → 折線點 [[x,y]…]（含起訖）；終點／起點在監視器上、或線段沒穿過＝直線
    const A = [[x0, y0], [x1, y1]]; if (!rect) return A; pad = pad == null ? 14 : pad;
    const R = { left: rect.left - pad, top: rect.top - pad, right: rect.right + pad, bottom: rect.bottom + pad }, inside = (x, y) => x > rect.left && x < rect.right && y > rect.top && y < rect.bottom;
    if (inside(x0, y0) || inside(x1, y1) || !segHitsRect(x0, y0, x1, y1, rect)) return A;
    const L = R.left, T = R.top, Rr = R.right, B = R.bottom, len = pts => { let n = 0; for (let i = 1; i < pts.length; i++) n += Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]); return n; };
    const ok = pts => { for (let i = 1; i < pts.length; i++) if (segHitsRect(pts[i - 1][0], pts[i - 1][1], pts[i][0], pts[i][1], rect)) return false; return true; };
    const cs = { tl: [L, T], tr: [Rr, T], bl: [L, B], br: [Rr, B] }, S = [x0, y0], E = [x1, y1], routes = [];
    for (const [a, b] of [['tl', 'tr'], ['tr', 'tl'], ['bl', 'br'], ['br', 'bl'], ['tl', 'bl'], ['bl', 'tl'], ['tr', 'br'], ['br', 'tr']]) routes.push([S, cs[a], cs[b], E]);
    for (const c of Object.keys(cs)) routes.push([S, cs[c], E]);
    let best = null; for (const r of routes) { if (!ok(r)) continue; const l = len(r); if (!best || l < best.l) best = { r, l }; }
    return best ? best.r : A;
  }
  function pathAt(pts, u) {   // 折線依弧長走 u（0～1）→ [x,y]
    let tot = 0; const seg = []; for (let i = 1; i < pts.length; i++) { const l = Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]); seg.push(l); tot += l; }
    if (!(tot > 0)) return pts[pts.length - 1].slice(); let d = u * tot; for (let i = 0; i < seg.length; i++) { if (d <= seg[i] || i === seg.length - 1) { const k = seg[i] ? Math.min(1, d / seg[i]) : 1; return [pts[i][0] + (pts[i + 1][0] - pts[i][0]) * k, pts[i][1] + (pts[i + 1][1] - pts[i][1]) * k]; } d -= seg[i]; }
    return pts[pts.length - 1].slice();
  }
  /*GEO-END*/
  /* ---------- AI 重播演出：假游標、按下、拉桿動畫（不用 rAF：視窗被遮住時 rAF 停住，演出會卡著不結束） ---------- */
  const DEMO = { gen: 0, ends: [], cur: null };
  const DEMO_CSS = '#__fcur{position:fixed;left:0;top:0;z-index:calc(var(--z-system,2147483000) + 1);width:20px;height:20px;pointer-events:none;display:none}#__fcur svg{display:block;width:20px;height:20px;transform-origin:3px 2px;transition:transform .09s ease-out}#__fcur.down svg{transform:scale(.8)}#__fcur .rz,#__fcur.razor .ar{display:none}#__fcur.razor .rz{display:inline}.demo-press{background:var(--act-bg)!important;color:var(--act-fg)!important;transform:scale(.96);transition:transform .08s}.demo-sel{background:var(--sel)!important}#__fcur .hl{position:absolute;left:-17px;top:-18px;width:40px;height:40px;border-radius:50%;background:color-mix(in srgb,var(--accent) 30%,transparent);animation:__fhl 1.2s ease-in-out infinite}#__fcur .ai{position:absolute;left:13px;top:13px;padding:0 4px;border-radius:6px;background:var(--accent);color:var(--bg);font:700 9px/13px system-ui,sans-serif;letter-spacing:.3px}#__fbub{position:fixed;left:0;top:0;z-index:calc(var(--z-system) + 1);max-width:min(320px,60vw);padding:3px 10px;border-radius:12px;background:var(--pop);color:var(--ink);border:1px solid var(--line2);box-shadow:var(--shadow);font:13px/1.5 \"Noto Sans TC\",\"Microsoft JhengHei\",system-ui,sans-serif;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;pointer-events:none;display:none;opacity:0;transition:opacity .12s}#__fbub.on{opacity:1}#__fbub.out{opacity:0;transition-duration:.08s}@keyframes __fhl{0%,100%{transform:scale(.7);opacity:.35}50%{transform:scale(1);opacity:1}}@media (prefers-reduced-motion: reduce){#__fcur svg{transition:none}.demo-press{transform:none}#__fcur .hl{animation:none}#__fbub{transition:none}}';   /* 同 theme.css「AI 重播演出」那段 */
  const demoGen = () => DEMO.gen, demoLive = g => g === DEMO.gen;
  const still = () => REDUCE_MOTION.matches || document.hidden;   /* 頁面看不到（被遮住／背景）時計時器被節流到 1 秒一格：不做動畫，直接跳到終點，演出不會拖長 */
  function demoSleep(ms, g) { if (!(ms > 0) || document.hidden) return Promise.resolve(); return new Promise(res => { const end = Date.now() + Math.max(0, ms || 0); const t = () => (g != null && g !== DEMO.gen) || Date.now() >= end ? res() : setTimeout(t, Math.min(30, end - Date.now())); t(); }); }
  function demoOnEnd(fn) { if (typeof fn === 'function') DEMO.ends.push(fn); }
  function demoPress(el, ms) { if (!el || !el.classList) return; el.classList.add('demo-press'); setTimeout(() => el.classList.remove('demo-press'), ms || 120); }
  const BUB_MAX = 24, bubTrunc = t => { const cs = Array.from(String(t == null ? '' : t).replace(/\s+/g, ' ').trim()); return cs.length > BUB_MAX ? cs.slice(0, BUB_MAX - 1).join('') + '…' : cs.join(''); };
  function fakeCursor() {
    if (DEMO.cur && DEMO.cur.el.isConnected) return DEMO.cur;
    const el = document.createElement('div'); el.id = '__fcur'; el.setAttribute('aria-hidden', 'true'); el.dataset.layer = 'system';
    el.innerHTML = '<i class="hl"></i><svg viewBox="0 0 20 20"><path class="ar" d="M3 2v15l4.2-4 2.8 6 2.6-1.2-2.7-5.8h5.6z" fill="var(--accent)" stroke="var(--bg)" stroke-width="1.2" stroke-linejoin="round"/><g class="rz" stroke="var(--accent)" stroke-width="1.6" stroke-linecap="round" fill="none"><path d="M3 1v18"/><path d="M5 5h9l3 3-3 3H5z"/></g></svg><b class="ai">AI</b>';   /* A8 S4：外圈光圈（呼吸）＋右下小字「AI」 */
    document.body.append(el);
    if (getComputedStyle(el).position !== 'fixed' && !document.getElementById('__demoCss')) { const st = document.createElement('style'); st.id = '__demoCss'; st.textContent = DEMO_CSS; document.head.append(st); }
    const bub = document.createElement('div'); bub.id = '__fbub'; bub.dataset.layer = 'system'; bub.setAttribute('aria-hidden', 'true'); document.body.append(bub);   /* 一句話泡泡（≤24 字），跟著游標；位置在每次 say() 時用 placeFloating 量一次，之後每格只改 transform */
    const P = { x: innerWidth / 2, y: innerHeight / 2 }, off = { x: 12, y: 12 }, put = () => { el.style.transform = 'translate(' + Math.round(P.x - 3) + 'px,' + Math.round(P.y - 2) + 'px)'; if (bub.style.display === 'block') bub.style.transform = 'translate(' + Math.round(P.x + off.x) + 'px,' + Math.round(P.y + off.y) + 'px)'; };
    const ease = u => u < 0.5 ? 4 * u * u * u : 1 - Math.pow(-2 * u + 2, 3) / 2; let sayT = 0, sayId = 0;
    const C = DEMO.cur = { el, bub, pos: P,
      glideTo(x, y, ms, o) { const g = DEMO.gen; el.style.display = 'block'; if (!isFinite(x) || !isFinite(y)) return Promise.resolve();   /* A8 S3：掛到舞台的單一迴圈（舊介面不變）；S4：監視器還是原生視窗時，路徑穿過它就繞上緣／下緣 */
        const x0 = P.x, y0 = P.y, pts = o && o.avoid === false ? [[x0, y0], [x, y]] : routeAround(x0, y0, x, y, monitorAvoid());
        return STAGE.tween(still() || !(ms > 20) ? 0 : ms, u => { const k = ease(u), q = pts.length === 2 ? [x0 + (x - x0) * k, y0 + (y - y0) * k] : pathAt(pts, k); P.x = q[0]; P.y = q[1]; put(); }, { alive: () => g === DEMO.gen }); },
      /* say(text, dx, dy)：游標旁一句話；dx／dy＝游標接下來要到的位置（沒給＝現在位置）。泡泡貼在游標右下 12px，被視窗邊界／監視器矩形推開（placeFloating，只在這時量一次）；換字＝舊字淡出 80ms、新字淡入 120ms */
      say(text, dx, dy) { text = bubTrunc(text); const id = ++sayId; clearTimeout(sayT); if (!text) { bub.classList.remove('on'); bub.style.display = 'none'; return; }
        const show = () => { if (id !== sayId) return; bub.textContent = text; bub.style.left = '0px'; bub.style.top = '0px'; bub.style.transform = 'none'; bub.style.display = 'block'; bub.classList.remove('out');
          const ax = isFinite(dx) ? dx : P.x, ay = isFinite(dy) ? dy : P.y, r = placeFloating(bub, { x: ax + 6, y: ay + 6 }, { prefer: 'below', gap: 6 }); off.x = r.x - ax; off.y = r.y - ay; bub.style.left = '0px'; bub.style.top = '0px'; put(); bub.classList.add('on'); };
        if (bub.style.display === 'block' && bub.textContent && !still()) { bub.classList.add('out'); bub.classList.remove('on'); sayT = setTimeout(show, 80); } else show(); },
      press(target) { el.style.display = 'block'; el.classList.add('down'); demoPress(target, 140); if (document.hidden) { setTimeout(() => el.classList.remove('down'), 110); return Promise.resolve(); } return new Promise(res => setTimeout(() => { el.classList.remove('down'); setTimeout(res, 60); }, 110)); },
      moveTo(x, y) { if (!isFinite(x) || !isFinite(y)) return; el.style.display = 'block'; P.x = x; P.y = y; put(); },   /* A8 S5：舞台逐格直接擺位置（拖著片段卡走） */
      razor(on) { el.classList.toggle('razor', !!on); },
      hide() { clearTimeout(sayT); sayId++; el.style.display = 'none'; el.classList.remove('down', 'razor'); bub.classList.remove('on', 'out'); bub.style.display = 'none'; } };
    put(); return C;
  }
  function demoSlider(el, from, to, ms) {
    from = Number(from); to = Number(to); if (!el || !isFinite(from) || !isFinite(to)) return Promise.resolve(false);
    const int = Number.isInteger(from) && Number.isInteger(to), set = v => { v = int ? Math.round(v) : Math.round(v * 100) / 100;
      if (typeof el.setValue === 'function') { el.setValue(v); return; }
      root.__demo = true; try { el.value = v; el.dispatchEvent(new Event('input', { bubbles: true })); } finally { root.__demo = false; } };
    const g = DEMO.gen, dur = still() ? 0 : Math.max(0, ms || 0); set(from);   /* A8 S3：掛到舞台的單一迴圈；演出被作廢＝直接到終點（同舊行為） */
    return STAGE.tween(dur, u => { if (u < 1) { set(from + (to - from) * (1 - Math.pow(1 - u, 3))); return; }
      if (typeof el.setValue === 'function') el.setValue(to); else { root.__demo = true; try { el.value = to; el.dispatchEvent(new Event('input', { bubbles: true })); } finally { root.__demo = false; } } }, { alive: () => g === DEMO.gen, abortFinal: true }).then(() => true);
  }
  function demoEnd() {
    DEMO.gen++; const L = DEMO.ends.splice(0); for (const f of L) { try { f(); } catch (e) {} }
    if (DEMO.cur) DEMO.cur.hide();
    for (const e of document.querySelectorAll('.demo-press, .demo-sel')) e.classList.remove('demo-press', 'demo-sel');
    return true;
  }

  /* ---------- 磁鐵吸附（兩頁共用開關與規則；目標由各頁依內容給） ---------- */
  const MAGNET_KEY = 'editdesk-tl-magnet', SNAP_PX = 8; let MAG_MEM = true;   /* localStorage 不能用時（私密模式等）記在記憶體 */
  function magnetOn() { try { const v = localStorage.getItem(MAGNET_KEY); if (v != null) return v !== '0'; } catch (e) {} return MAG_MEM; }
  function setMagnet(on) { MAG_MEM = !!on; try { localStorage.setItem(MAGNET_KEY, on ? '1' : '0'); } catch (e) {} try { root.dispatchEvent(new CustomEvent('tl-magnet', { detail: { on: !!on } })); } catch (e) {} return !!on; }
  if (root.addEventListener) root.addEventListener('storage', ev => { if (ev.key === MAGNET_KEY) { try { root.dispatchEvent(new CustomEvent('tl-magnet', { detail: { on: magnetOn() } })); } catch (e) {} } });
  const snapOk = ev => magnetOn() && !(ev && ev.altKey);
  function snapNear(t, cands, z, px) {
    if (!(z > 0) || !isFinite(t)) return null; let best = null, bk = '', bd = (px == null ? SNAP_PX : px) / z + 1e-9;
    for (const c of cands || []) { const v = c != null && typeof c === 'object' ? c.t : c; if (v == null || !isFinite(v)) continue; const d = Math.abs(v - t); if (d < bd || (d <= bd && best == null)) { bd = d; best = v; bk = typeof c === 'object' ? c.k || '' : ''; } }
    return best == null ? null : { t: best, d: bd, k: bk };
  }
  function snapSpan(ts, cands, z, px) {
    let best = null; for (const e of ts || []) { const h = snapNear(e, cands, z, px); if (h && (!best || h.d < best.d)) best = { dt: h.t - e, t: h.t, d: h.d, k: h.k }; } return best;
  }
  const MAGNET_SVG = '<svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M3 2.2h3.1v5.6a1.9 1.9 0 0 0 3.8 0V2.2H13v5.6a5 5 0 0 1-10 0z"/><path d="M3 4.9h3.1M9.9 4.9H13"/></svg>';
  function toggleMagnet() { const on = setMagnet(!magnetOn()); toast(on ? LC.t('shared.toggleMagnet.01') : LC.t('shared.toggleMagnet.02')); return on; }   /* 鍵盤（keymap magnet）與工具列鈕共用 */
  function magnetBtn(b, o) {
    o = o || {}; if (!b) return { sync() {} }; b.type = 'button'; b.innerHTML = MAGNET_SVG; b.dataset.tool = b.dataset.tool || 'magnet';
    const sync = () => { const on = magnetOn(), t = LC.t('shared.c.sync.01', { v: (o.title ? o.title() : LC.t('shared.sync.01')) + '', v2: (on ? LC.t('shared.sync.02') : LC.t('shared.sync.03')) + '', v3: (o.hint || LC.t('shared.sync.04')) + '' });
      b.setAttribute('aria-pressed', String(on)); b.title = t; b.setAttribute('aria-label', (o.title ? o.title() : LC.t('shared.sync.01'))); };
    b.addEventListener('click', () => { toggleMagnet(); if (o.after) o.after(); });
    if (root.addEventListener) root.addEventListener('tl-magnet', () => { sync(); if (o.change) o.change(); });
    sync(); return { sync };
  }
  function drawSnap(g, px, y0, h, col) {
    if (!isFinite(px)) return; g.save(); g.fillStyle = col || '#c6ff4d'; const x = Math.round(px);
    g.globalAlpha = 0.28; g.fillRect(x - 2, y0, 5, h); g.globalAlpha = 1; g.fillRect(x - 1, y0, 2, h);   /* 外圈淡光＋2px 實線 */
    g.beginPath(); g.moveTo(x - 5, y0); g.lineTo(x + 5, y0); g.lineTo(x, y0 + 6); g.closePath(); g.fill();
    g.beginPath(); g.moveTo(x - 5, y0 + h); g.lineTo(x + 5, y0 + h); g.lineTo(x, y0 + h - 6); g.closePath(); g.fill(); g.restore();
  }

  /* ---------- 軌頭圖示（以訪談為準） ---------- */
  function rrect(g, x, y, w, h, r) { r = Math.max(0, Math.min(r, h / 2, w / 2)); g.beginPath(); g.moveTo(x + r, y); g.arcTo(x + w, y, x + w, y + h, r); g.arcTo(x + w, y + h, x, y + h, r); g.arcTo(x, y + h, x, y, r); g.arcTo(x, y, x + w, y, r); g.closePath(); }
  function drawTrackIcon(g, n, cx, cy, col, bg) {                     /* 14px 線條圖示（stroke 1.5）：lock 鎖頭、mute 喇叭斜線、hide 眼睛（虹膜＋瞳孔）、solo 實心「S」 */
    g.save(); g.strokeStyle = col; g.fillStyle = col; g.lineWidth = 1.5; g.lineCap = 'round'; g.lineJoin = 'round'; g.beginPath();
    if (n === 'lock') { g.moveTo(cx - 3.5, cy - 0.5); g.lineTo(cx - 3.5, cy - 3); g.arc(cx, cy - 3, 3.5, Math.PI, 0); g.lineTo(cx + 3.5, cy - 0.5); g.stroke(); rrect(g, cx - 5.5, cy - 0.5, 11, 7, 1.5); g.stroke(); }
    else if (n === 'mute') { g.moveTo(cx - 6, cy - 2); g.lineTo(cx - 3.5, cy - 2); g.lineTo(cx, cy - 5.5); g.lineTo(cx, cy + 5.5); g.lineTo(cx - 3.5, cy + 2); g.lineTo(cx - 6, cy + 2); g.closePath(); g.moveTo(cx - 6.5, cy - 6.5); g.lineTo(cx + 6.5, cy + 6.5); g.stroke(); }
    else if (n === 'hide') { g.translate(cx - 7, cy - 7); g.scale(14 / 24, 14 / 24); g.lineWidth = 1.5 * 24 / 14; for (const d of ['M10.733 5.076a10.744 10.744 0 0 1 11.205 6.575 1 1 0 0 1 0 .696 10.747 10.747 0 0 1-1.444 2.49', 'M14.084 14.158a3 3 0 0 1-4.242-4.242', 'M17.479 17.499a10.75 10.75 0 0 1-15.417-5.151 1 1 0 0 1 0-.696 10.75 10.75 0 0 1 4.446-5.143', 'm2 2 20 20']) g.stroke(new Path2D(d)); }   /* mon110：Lucide eye-off（ISC）官方 path，14px 框、線寬 1.5px；等比縮放 */
    else if (n === 'swap') { g.translate(cx - 7, cy - 7); g.scale(14 / 24, 14 / 24); g.lineWidth = 1.6 * 24 / 14; for (const d of ['M8 3 4 7l4 4', 'M4 7h16', 'm16 21 4-4-4-4', 'M20 17H4']) g.stroke(new Path2D(d)); }   /* vmulti 換機位：Lucide arrow-left-right（ISC），14px 框 */
    else if (n === 'solo') { rrect(g, cx - 7, cy - 7, 14, 14, 3); g.fill(); g.fillStyle = bg; g.font = '700 10px ' + getComputedStyle(document.documentElement).getPropertyValue('--sans'); g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText('S', cx, cy + 0.5); }
    g.restore(); }

  /* ---------- 字幕：樣式表、一行斷句、監視器拖曳（2026-11-08 作者；Python 版 core/caption_style.py，規則逐行相同） ---------- */
  let CAPT = null;
  function capStyles() { return CAPT; }
  function capStylesLoad(call) { if (CAPT) return Promise.resolve(CAPT); return Promise.resolve().then(() => call('caption_styles')).then(j => { if (j && j.presets) CAPT = j; return CAPT; }).catch(() => null); }
  /* ---------- 調色參數表（col1，2026-11-29）：core/color_params.json（main.js 'color_params'；Python reel_text.color_params 讀同一份）。開頁載一次（shell.js），之後 colorParams() 同步取（還沒載到＝null）。
     colorClean(o)＝寫回 story[].color 的唯一規則（右欄、外掛、貼上調色共用）：舊三條一律帶、新欄位非 0 才帶、on 只有 false 才帶、look 有檔才帶；全部預設＝null（呼叫端刪掉 color 欄）。 ---------- */
  let COLP = null;
  const COLOR_NEW = ['temp', 'tint', 'exposure', 'highlights', 'shadows', 'whites', 'blacks', 'vibrance', 'vignette'];   /* color2：暈影跟新欄位同一套寫回規則（非 0 才帶） */
  function colorParams() { return COLP; }
  /* colui（2026-11-29）：參數 k 的軌道漸層（color_params.json 的 params[k].track → tracks[名字]）轉成 CSS background；沒有＝''（一般灰軌道）。
     顏色只收 #rrggbb／#rrggbbaa；band [y0, y1]＝這層佔軌道高度的哪一段（換成 background-position／size）；JSON 裡後面的層疊在上面＝CSS 要排前面。 */
  function colorTrack(k) {
    const P = COLP && COLP.params && COLP.params[k], L = P && P.track && COLP.tracks && COLP.tracks[P.track]; if (!Array.isArray(L)) return '';
    const out = [], c01 = x => Math.min(1, Math.max(0, +x || 0));
    for (const l of L) { const st = ((l && l.stops) || []).filter(c => /^#[0-9a-f]{6}([0-9a-f]{2})?$/i.test(c)); if (st.length < 2) continue;
      const b = Array.isArray(l.band) ? l.band : [0, 1], y0 = c01(b[0]), y1 = Math.max(y0, b[1] == null ? 1 : c01(b[1])), h = y1 - y0; if (!(h > 0)) continue;
      out.unshift('linear-gradient(to right,' + st.join(',') + ') 0 ' + (h >= 1 ? 0 : Math.round(y0 / (1 - h) * 100)) + '% / 100% ' + Math.round(h * 100) + '% no-repeat'); }
    return out.join(',');
  }
  function colorParamsLoad(call) { if (COLP) return Promise.resolve(COLP); return Promise.resolve().then(() => call('color_params')).then(j => { if (j && j.params) COLP = j; return COLP; }).catch(() => null); }
  function colorNow(c) {   /* 片段的調色（補上預設值） */
    c = c || {}; const P = COLP && COLP.params, o = { preset: c.preset || 'none', on: c.on !== false };
    const nm = (v, d) => { v = Number(v); return v === v && v != null ? v : d; };
    ['brightness', 'contrast', 'saturation'].concat(COLOR_NEW).forEach(k => { const d = P && P[k] ? P[k].def : ({ contrast: 1, saturation: 1 }[k] || 0); o[k] = c[k] == null ? d : nm(c[k], d); });
    if (c.look && c.look.lut) o.look = { lut: String(c.look.lut), mix: c.look.mix == null ? 1 : Math.max(0, Math.min(1, nm(c.look.mix, 1))) };
    return o;
  }
  function colorClean(o) {
    const r3 = v => Math.round(v * 1000) / 1000, c = colorNow(o), P = COLP && COLP.params;
    const cl = (k, v) => P && P[k] ? Math.max(P[k].range[0], Math.min(P[k].range[1], v)) : v;
    const n = { preset: c.preset, brightness: r3(cl('brightness', c.brightness)), contrast: r3(cl('contrast', c.contrast)), saturation: r3(cl('saturation', c.saturation)) };
    COLOR_NEW.forEach(k => { const v = r3(cl(k, c[k])); if (Math.abs(v) >= 0.0005) n[k] = v; });
    if (c.look) n.look = { lut: c.look.lut, mix: r3(c.look.mix) };
    const plain = n.preset === 'none' && Math.abs(n.brightness) < 0.005 && Math.abs(n.contrast - 1) < 0.005 && Math.abs(n.saturation - 1) < 0.005 && !COLOR_NEW.some(k => k in n) && !n.look;
    if (plain) return null;
    if (!c.on) n.on = false;
    return n;
  }
  /* color2 白平衡吸管：取樣點（調色前的 R'G'B' 0～1）→ 讓它變中性灰的 {temp, tint, clip}（＝新浮點段的三個增益：R×(1+a+b/2)、G×(1−b)、B×(1−a+b/2)，a＝temp×coef.temp、b＝tint×coef.tint）。
     解：R、B 相等 → a＝−(1+b/2)(R−B)/(R+B)；G＝R、B 調完的值（＝調和平均 H＝2RB/(R+B)×(1+b/2)）→ b＝(G−H)/(G+H/2)。超出 ±1 夾住、clip＝true（只修一部分）。太暗／太亮（最大 <0.04 或最小 >0.98）回 null。 */
  function colorWb(rgb) {
    const K = COLP && COLP.coef; if (!K || !Array.isArray(rgb) || rgb.length < 3) return null; const [R, G, B] = rgb.map(Number);
    if (!(R >= 0 && G >= 0 && B >= 0) || Math.max(R, G, B) < 0.04 || Math.min(R, G, B) > 0.98 || R + B <= 0) return null;
    const H = 2 * R * B / (R + B), b = (G - H) / (G + H / 2), a = -(1 + b / 2) * (R - B) / (R + B);
    const t = a / K.temp, n = b / K.tint, cl = v => Math.max(-1, Math.min(1, v)), r3 = v => Math.round(v * 1000) / 1000;
    return { temp: r3(cl(t)), tint: r3(cl(n)), clip: Math.abs(t) > 1 || Math.abs(n) > 1 };
  }
  function colorMods(c, keys) { c = colorNow(c); const P = COLP && COLP.params; return (keys || []).filter(k => Math.abs(c[k] - (P && P[k] ? P[k].def : 0)) >= 0.0005).length; }   /* 收合組標題的「改了 n 條」 */
  /* ---------- intcol（2026-11-30）：調色 → kgrot.glsl shader 參數的純函式（原本在 reel/monitor.js，訪談監視器也要用，搬來共用；行為不變）。
     參數照 core/reel_text.py：_CP（RGB、PRE）、norm_color（norm）、color_filter 的 '%.4f' 與 eq 參數以 float32 讀（stage）。改一邊要改另一邊；對拍 tests/test_color_grade.py。
     KC.forColor(color, logLut, ctx)＝唯一入口：ctx＝{hold: 按住比對, col: {loaded, log:[檔名], look:[檔名]}（LUT 產生檔狀態）, hx: EDR} → glsl-shader-opts 片段字串。 ---------- */
  const KC = (() => {
    const RGB = { warm: [0.05, 0.05, 0.03, -0.05, -0.05, -0.03, 0], cool: [-0.04, -0.04, -0.02, 0.05, 0.05, 0.03, 0], film: [0, 0.03, 0, 0, -0.03, 0, 1] };
    const PRE = { none: [1, 1, 0], warm: [1, 1.08, 0], cool: [1, 1, 0], vivid: [1.08, 1.25, 0], bw: [1, 0, 0], film: [1, 0.85, 0] };   // [對比, 飽和, 亮度]
    const OFF = 'kc_on=0';
    const KN_KEYS = ['temp', 'tint', 'exposure', 'highlights', 'shadows', 'whites', 'blacks', 'vibrance'];   /* col1：新浮點段（core/color_params.json；＝reel_text.NEW_KEYS） */
    const KV_KEYS = ['vignette'];   /* color2：暈影（畫布上的遮罩，kgrot 旋轉 pass；＝reel_text.VIG_KEYS） */
    function range(k, lo, hi) { const q = COLP && COLP.params && COLP.params[k]; return q ? q.range : [lo, hi]; }
    function norm(c) {   /* = reel_text.norm_color；不調色（或 on:false）回 null */
      if (!c || typeof c !== 'object' || c.on === false) return null; const f = (k, d) => { const v = Number(c[k] == null ? d : c[k]); return isFinite(v) ? v : d; };
      const pre = PRE[c.preset] ? c.preset : 'none'; let b = f('brightness', 0), ct = f('contrast', 1), sa = f('saturation', 1);
      if (Math.abs(b) > 1 || ct > 3 || sa > 3 || ct < 0 || sa < 0) { if (Math.abs(b) > 1) b /= 100; if (ct > 3 || ct < 0) ct = 1 + ct / 100; if (sa > 3 || sa < 0) sa = 1 + sa / 100; }
      const r4 = v => Math.round(v * 1e4) / 1e4, cl = (k, v, lo, hi) => { const R = range(k, lo, hi); return r4(Math.min(R[1], Math.max(R[0], v))); };
      const o = { preset: pre, brightness: cl('brightness', b, -0.3, 0.3), contrast: cl('contrast', ct, 0.7, 1.5), saturation: cl('saturation', sa, 0, 2) };
      for (const k of KN_KEYS.concat(KV_KEYS)) { const v = cl(k, f(k, 0), k === 'exposure' ? -2 : -1, k === 'exposure' ? 2 : 1); if (Math.abs(v) >= 1e-4) o[k] = v; }
      if (c.look && typeof c.look.lut === 'string' && c.look.lut.trim()) { let m = Number(c.look.mix == null ? 1 : c.look.mix); m = r4(Math.min(1, Math.max(0, isFinite(m) ? m : 1))); if (m > 1e-4) o.look = { lut: c.look.lut.trim(), mix: m }; }
      return pre === 'none' && Math.abs(o.brightness) < 1e-4 && Math.abs(o.contrast - 1) < 1e-4 && Math.abs(o.saturation - 1) < 1e-4 && !KN_KEYS.some(k => k in o) && !KV_KEYS.some(k => k in o) && !o.look ? null : o;
    }
    function grade(c) {   /* color2：norm 的結果拿掉暈影（＝reel_text.grade_only）；只剩暈影＝null */
      if (!c || !KV_KEYS.some(k => k in c)) return c; const o = Object.assign({}, c); KV_KEYS.forEach(k => { delete o[k]; });
      return o.preset === 'none' && Math.abs(o.brightness) < 1e-4 && Math.abs(o.contrast - 1) < 1e-4 && Math.abs(o.saturation - 1) < 1e-4 && !KN_KEYS.some(k => k in o) && !o.look ? null : o;
    }
    function kvStr(c) {   /* color2 暈影 → kgrot.glsl kv_*（係數 color_params.json vig；＝reel_text.vig_alpha）：kv_k＝帶正負號的不透明度上限（負＝疊黑 dark×|a|、正＝疊白 light×a） */
      const a = c && c.vignette || 0, V = COLP && COLP.vig; if (!a || !V) return '';
      return ',kv_k=' + (a < 0 ? -V.dark * -a : V.light * a).toFixed(6) + ',kv_in=' + V.in + ',kv_out=' + V.out;
    }
    function oldOn(c) { return !!c && (c.preset !== 'none' || Math.abs(c.brightness) > 1e-4 || Math.abs(c.contrast - 1) > 1e-4 || Math.abs(c.saturation - 1) > 1e-4); }
    function knVals(c) {   /* ＝reel_text.kn_vals（係數 core/color_params.json coef）；恆等回 null */
      if (!c || !KN_KEYS.some(k => Math.abs(c[k] || 0) >= 1e-4)) return null;
      const K = COLP && COLP.coef; if (!K) return null;
      const t = c.temp || 0, n = c.tint || 0, e = c.exposure || 0, W = [0.2126, 0.7152, 0.0722];
      let g = [1 + t * K.temp + n * K.tint / 2, 1 - n * K.tint, 1 - t * K.temp + n * K.tint / 2]; const y = g[0] * W[0] + g[1] * W[1] + g[2] * W[2], x = Math.pow(2, e / K.gamma); g = g.map(v => v / y * x);
      return { gr: g[0], gg: g[1], gb: g[2], lo: (c.blacks || 0) * K.blacks, hi: 1 + (c.whites || 0) * K.whites, sh: (c.shadows || 0) * K.shadows, hl: (c.highlights || 0) * K.highlights, vb: (c.vibrance || 0) * K.vibrance };
    }
    function stage(c, b, s) {   /* ffmpeg vf_eq（gamma 1）：參數先過 '%.4f' 再當 float32；恆等的平面傳 C 4096、B 0 */
      const q = v => Math.fround(Number(v.toFixed(4))); c = q(c); b = q(b); s = q(s); const T = Math.trunc;
      const yOn = !(c === 1 && b === 0), cOn = s !== 1, Cy = T(c * 4096), Cc = T(s * 4096);
      return [yOn ? Cy : 4096, yOn ? T(T(100 * b + 100) * 511 / 200) - 128 - T(Cy / 32) : 0, cOn ? Cc : 4096, cOn ? 127 - T(Cc / 32) : 0];
    }
    function forColor(color, lg, ctx) {   /* 舊段（kc_*）＋新段（kn_*）＋LUT（kl_*，產生檔載好才 kl_ext=1）；按住比對＝只留 Log 還原（調色前） */
      ctx = ctx || {}; const c0 = ctx.hold ? null : norm(color), kv = kvStr(c0), c = grade(c0), col = ctx.col || {};
      const li = lg && col.loaded ? (col.log || []).indexOf(lg) : -1, ki = c && c.look && col.loaded ? (col.look || []).indexOf(c.look.lut) : -1;
      if (!c && li < 0) return OFF + kv;
      const old = oldOn(c), hx = ',kc_hx=' + (ctx.hx || 0);
      let o = 'kc_on=1,kc_ol=' + (old ? 1 : 0) + hx;
      if (old) {
        const R = RGB[c.preset] || [0, 0, 0, 0, 0, 0, 0], P = PRE[c.preset], st = [];
        if (c.preset !== 'bw' && (Math.abs(P[0] - 1) > 1e-6 || Math.abs(P[1] - 1) > 1e-6 || Math.abs(P[2]) > 1e-6)) st.push(stage(P[0], P[2], P[1]));
        if (Math.abs(c.brightness) > 1e-4 || Math.abs(c.contrast - 1) > 1e-4 || Math.abs(c.saturation - 1) > 1e-4) st.push(stage(c.contrast, c.brightness, c.saturation));
        while (st.length < 2) st.push([4096, 0, 4096, 0]);
        o += ',kc_rs=' + R[0] + ',kc_rm=' + R[1] + ',kc_rh=' + R[2] + ',kc_bs=' + R[3] + ',kc_bm=' + R[4] + ',kc_bh=' + R[5] + ',kc_cv=' + R[6] + ',kc_bw=' + (c.preset === 'bw' ? 1 : 0)
          + st.map((x, i) => ',kc_cy' + (i + 1) + '=' + x[0] + ',kc_by' + (i + 1) + '=' + x[1] + ',kc_cc' + (i + 1) + '=' + x[2] + ',kc_bc' + (i + 1) + '=' + x[3]).join('');
      }
      const v = knVals(c); if (v) o += ',kn_on=1,kn_gr=' + v.gr.toFixed(6) + ',kn_gg=' + v.gg.toFixed(6) + ',kn_gb=' + v.gb.toFixed(6) + ',kn_lo=' + v.lo.toFixed(6) + ',kn_hi=' + v.hi.toFixed(6) + ',kn_sh=' + v.sh.toFixed(6) + ',kn_hl=' + v.hl.toFixed(6) + ',kn_vb=' + v.vb.toFixed(6);
      if (col.loaded && (li >= 0 || ki >= 0)) o += ',kl_ext=1,kl_lg=' + li + ',kl_lk=' + ki + ',kl_mx=' + (ki >= 0 ? c.look.mix : 1);
      return o + kv;
    }
    return { RGB, PRE, OFF, KN_KEYS, KV_KEYS, norm, grade, kvStr, oldOn, knVals, stage, forColor };
  })();
  /* ---------- intcol（2026-11-30）：右欄調色頁共用元件（短片 reel/inspector.js 的片段調色頁、訪談 preview.html 右欄「調整 › 調色」同一份）。
     原本整段在 inspector.js（col1／colui／clog／color2），搬來只把「讀寫哪一筆調色」換成轉接器 A，其餘逐行照舊：
       html(o)        調色頁本體（Log 還原＋我的曲線、預設、基本／光線／色彩三組拉桿、風格 LUT 縮圖＋強度、複製貼上）；o＝{img: 圖片（沒有 Log 還原）, icon(name), svg(name), mine: 短片「我的預設」列＋存成預設, wb: 白平衡吸管鈕}
       defs()         拉桿定義（PROP.row／bind 用；鍵 cobri…comix）
       wire(root, A)  事件；fill(root, A) 填值（拉桿、組標題、風格 LUT 縮圖、Log 區、提示）
     A＝{call, toast, get()（目前的 color 物件）, set(patch, label)（寫回，一個復原點）, live(patch)（拖動中即時）, logGet()／logSet(v)（Log 還原 {lut,on}）,
         media()（素材 {abs, path, rel, device, make, model}）, frame()（縮圖那一格 {src, t}）, key()（換對象＝Log 區重判要不要展開）, refill()（非同步結果回來重填）, noFx()（監視器載不了 LUT）}。
     文字沿用 reel.insp.color.*（兩邊同一批鍵）。 ---------- */
  const COPAGE = (() => {
    const CO_BASIC = ['brightness', 'contrast', 'saturation', 'temp'], CO_LIGHT = ['exposure', 'highlights', 'shadows', 'whites', 'blacks'], CO_TONE = ['tint', 'vibrance', 'vignette'];   /* color2：暈影放色彩組最後（計畫 §3.2） */
    const CO_ROW = { brightness: 'cobri', contrast: 'cocon', saturation: 'cosat' };
    function coRow(k) { return CO_ROW[k] || 'co' + k; }
    function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])); }
    function baseName(rel) { rel = String(rel || ''); const i = Math.max(rel.lastIndexOf('/'), rel.lastIndexOf('\\')); return i >= 0 ? rel.slice(i + 1) : rel; }
    function CX(k, o) { return LC.t('reel.insp.color.' + k, o); }
    function lutM(e) { e = String(e || ''); return /^[a-z_]+$/.test(e) ? CX('err.' + e) : e; }   /* colorfix 🟡8：main.js 回的錯誤代碼（not_lut／missing／no_project／busy）轉成語言檔字串；Python 端的 LutError 是中文原文，照顯示 */
    function coDef(k) {
      const Q = (colorParams() || { params: {} }).params[k] || { range: [-1, 1], def: 0 }, ev = k === 'exposure';
      return { k: coRow(k), label: CX('p.' + k), min: Q.range[0], max: Q.range[1], step: ev ? 0.01 : 0.005, def: Q.def, zero: Q.def, unit: ev ? CX('unit.ev') : '', dp: ev ? 1 : 0, dstep: ev ? 0.1 : 1, sign: true, trk: colorTrack(k),
        to: ev ? null : function (v) { return v * 100; }, from: ev ? null : function (d) { return d / 100; }, aria: k === 'temp' ? LC.t('shared.x.pair', { a: CX('p.temp'), b: CX('tipTemp') }) : k === 'tint' ? LC.t('shared.x.pair', { a: CX('p.tint'), b: CX('tipTint') }) : k === 'vignette' ? LC.t('shared.x.pair', { a: CX('p.vignette'), b: CX('tipVig') }) : CX('p.' + k) };
    }
    function defs() {
      return {
        cobri: { k: 'cobri', label: LC.t('reel.insp.s.prStory.23'), min: -0.3, max: 0.3, step: 0.001, def: 0, zero: 0, unit: '', dp: 0, dstep: 1, sign: true, trk: colorTrack('brightness'), to: function (v) { return v / 0.3 * 100; }, from: function (d) { return d * 0.3 / 100; }, aria: LC.t('reel.insp.s.prStory.24') },
        cocon: { k: 'cocon', label: LC.t('reel.insp.s.prStory.25'), min: 0.7, max: 1.5, step: 0.001, def: 1, zero: 1, unit: '', dp: 0, dstep: 1, sign: true, trk: colorTrack('contrast'), lin: true /* colui：零點置中（存檔範圍兩邊不一樣長） */, to: function (v) { return v < 1 ? (v - 1) / 0.3 * 100 : (v - 1) / 0.5 * 100; }, from: function (d) { return d < 0 ? 1 + d * 0.3 / 100 : 1 + d * 0.5 / 100; }, aria: LC.t('reel.insp.s.prStory.26') },
        /* col1：新拉桿（範圍＝core/color_params.json；存檔 −1～1、介面 ×100；曝光存級數） */
        cotemp: coDef('temp'), cotint: coDef('tint'), coexposure: coDef('exposure'), cohighlights: coDef('highlights'), coshadows: coDef('shadows'), cowhites: coDef('whites'), coblacks: coDef('blacks'), covibrance: coDef('vibrance'), covignette: coDef('vignette'),
        comix: { k: 'comix', label: CX('p.mix'), min: 0, max: 1, step: 0.01, def: 1, unit: '', dp: 0, dstep: 1, to: function (v) { return v * 100; }, from: function (d) { return d / 100; }, aria: CX('p.mix') },
        cosat: { k: 'cosat', label: LC.t('reel.insp.s.prStory.30'), min: 0, max: 2, step: 0.01, def: 1, zero: 1, unit: '', dp: 0, dstep: 1, sign: true, trk: colorTrack('saturation'), to: function (v) { return (v - 1) * 100; }, from: function (d) { return 1 + d / 100; }, aria: LC.t('reel.insp.s.prStory.31') }
      };
    }
    const luts = { lib: [], proj: [], at: 0 };   /* LUT 庫清單（main.js color_lut list；載入後重抓） */
    let logMat = {};   /* 素材路徑 → 符合的使用者曲線（color_lut curves match；存曲線時清掉重比） */
    const logDet = {};   /* 素材路徑 → 'S-Log3'／''（main.js color_lut detect） */
    const th = { sig: '', urls: {} };   /* 風格 LUT 縮圖（main.js color_thumbs：輸出公式對目前畫面算） */
    function lutLoad(A, force) { if (!A.call || Date.now() - luts.at < (force ? 800 : 5000)) return; luts.at = Date.now(); Promise.resolve(A.call('color_lut', { op: 'list' })).then(function (r) { if (r && r.ok) { luts.lib = r.lib || []; luts.proj = r.proj || []; luts.at = Date.now(); A.refill(); } }, function () {}); }
    function grpOpen(g) { try { return window.localStorage.getItem('atro.color.grp.' + g) === '1'; } catch (e) { return false; } }
    function grpSet(g, on) { try { window.localStorage.setItem('atro.color.grp.' + g, on ? '1' : '0'); } catch (e) {} }
    function seg(k, opts, label) { return '<div class="seg segn" role="radiogroup" aria-label="' + label + '" data-r="' + k + '" style="grid-template-columns:repeat(' + opts.length + ',minmax(0,1fr))">' + opts.map(function (o) { return '<button type="button" role="radio" data-k="' + k + '-' + (o[0] || 'g') + '" data-v="' + o[0] + '" aria-checked="false">' + o[1] + '</button>'; }).join('') + '</div>'; }
    function segSet(node, v) { if (!node) return; let any = false; node.querySelectorAll('[data-v]').forEach(function (b) { const on = b.getAttribute('data-v') === String(v); if (on) any = true; b.setAttribute('aria-checked', on ? 'true' : 'false'); b.tabIndex = on ? 0 : -1; }); if (!any) { const f = node.querySelector('[data-v]'); if (f) f.tabIndex = 0; } }
    function segWire(node, onPick) {   /* 單選列：點／← → 選；onPick(value) */
      node.addEventListener('click', function (e) { const b = e.target.closest('[data-v]'); if (b && !b.disabled) onPick(b.getAttribute('data-v')); });
      node.addEventListener('keydown', function (e) {
        if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return; const bs = Array.prototype.slice.call(node.querySelectorAll('[data-v]')); const i = bs.indexOf(document.activeElement); if (i < 0) return;
        e.preventDefault(); e.stopPropagation(); const n = bs[(i + (e.key === 'ArrowRight' ? 1 : bs.length - 1)) % bs.length]; n.focus(); onPick(n.getAttribute('data-v'));
      });
    }
    function html(o) {
      const P = PROP; o = o || {}; const D = defs(), ib = function (tk, icon, k, cls, attr, tip, lab) { return '<button type="button" class="btn ic' + (cls ? ' ' + cls : '') + '" data-k="' + k + '"' + (attr || '') + ' title="' + esc(tip) + '" aria-label="' + esc(lab) + '">' + o.icon(icon) + '</button>'; };
      return '<div class="warnbox co-edr" data-r="coedr" role="status" hidden><span>' + esc(CX('edr')) + '</span> <button type="button" class="btn xs2" data-k="coedrb">' + esc(CX('edrBack')) + '</button></div>' +
        (o.img ? '' : '<details class="adv co-log" data-r="colog"><summary><span>' + esc(CX('grp.log')) + '</span> <small data-r="cologdet"></small></summary>' +
          '<div class="co-logr"><label class="chk sw" title="' + esc(CX('logOn')) + '"><input type="checkbox" role="switch" data-k="cologon" aria-label="' + esc(CX('logOn')) + '"><span></span></label>' +
          '<select data-k="cologsel" aria-label="' + esc(CX('logPick')) + '"></select>' + ib('colog', 'folder', 'cologload', '', '', CX('loadTip'), CX('load')) + ib('colask', 'wand', 'cologask', '', '', CX('askTip'), CX('ask')) + ib('cocv', 'curve', 'cocvtog', '', ' aria-expanded="false"', CX('cv.tip'), CX('cv.title')) + '</div>' +
          '<div class="co-sug" data-r="cosug" role="status" hidden><span data-r="cosugt"></span>' + ib('cosug', 'check', 'cosugapply', '', '', CX('cv.applyTip'), CX('cv.apply')) + '</div>' +
          '<div class="hint co-loghint" data-r="cologhint"></div>' +
          '<div class="co-cv" data-r="cocv" hidden><div class="co-cvh"><b>' + esc(CX('cv.title')) + '</b><button type="button" class="btn ic" data-k="cocvq" aria-expanded="false" title="' + esc(CX('cv.helpTip')) + '" aria-label="' + esc(CX('cv.helpTip')) + '"><svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><circle cx="8" cy="8" r="6"/><path d="M6.4 6.2a1.7 1.7 0 1 1 2.2 1.6c-.4.2-.6.5-.6.9v.4"/><path d="M8 11.3v.1"/></svg></button><span class="sp"></span>' + ib('cocvadd', 'plus', 'cocvadd', '', '', CX('cv.addTip'), CX('cv.add')) + '</div>' +
          '<div class="hint" data-r="cocvhelp" hidden>' + esc(CX('cv.help')) + '</div><div data-r="cocvlist"></div>' +
          '<div class="co-cvf" data-r="cocvform" hidden><input type="text" data-k="cvname" maxlength="60" placeholder="' + esc(CX('cv.name')) + '" aria-label="' + esc(CX('cv.name')) + '"><select data-k="cvlut" aria-label="' + esc(CX('cv.lut')) + '"></select>' +
          ['make', 'model', 'gamma', 'file'].map(function (k) { return '<input type="text" data-k="cv' + k + '" maxlength="80" placeholder="' + esc(CX('cv.' + k)) + '" aria-label="' + esc(CX('cv.' + k)) + '">'; }).join('') +
          '<div class="co-cvb">' + ib('cocvfill', 'cam', 'cvfill', '', '', CX('cv.fillTip'), CX('cv.fill')) + ib('cocvok', 'check', 'cvok', '', '', CX('cv.save'), CX('cv.save')) + ib('cocvno', 'x', 'cvno', '', '', CX('cv.cancel'), CX('cv.cancel')) + '</div></div></div>' +
          '</details>') +
        seg('copre', [['none', LC.t('reel.insp.s.top.04')], ['warm', LC.t('reel.insp.s.buildStory.06')], ['cool', LC.t('reel.insp.s.buildStory.07')], ['vivid', LC.t('reel.insp.s.buildStory.08')], ['bw', LC.t('reel.insp.s.buildStory.09')], ['film', LC.t('reel.insp.s.buildStory.10')]], LC.t('reel.insp.s.buildStory.11')) +
        (o.mine ? '<div class="co-my" data-r="comy" role="group" aria-label="' + esc(CX('mineRow')) + '"></div>' : '') +   /* color2：自己的預設直接在這裡套／刪（短片才有） */
        (o.mine ? '<div class="co-mine"><button type="button" class="btn sm" data-k="comine" title="' + esc(CX('mineTip')) + '">' + esc(CX('mine')) + ' ›</button></div>' : '') +   /* bridge U6：預設列尾「我的 ›」（短片才有） */
        '<div class="co-body" data-r="cobody">' + (o.wb ? P.head(CX('grp.basic'), 'color').replace('</span>', '</span><button type="button" class="qb co-wb" data-k="cowb" aria-pressed="false" aria-label="' + esc(CX('wb')) + '" title="' + esc(monOk() ? CX('wbTip') : CX('monNa')) + '"' + (monOk() ? '' : ' disabled aria-disabled="true" data-na="1"') + '>' + o.svg('cowb') + '</button>') : P.head(CX('grp.basic'), 'color')) +   /* color2：白平衡吸管（色溫／色調） */ P.row(D.cobri) + P.row(D.cocon) + P.row(D.cosat) + P.row(D.cotemp) +
        ['light', 'tone'].map(function (g) { var ks = g === 'light' ? CO_LIGHT : CO_TONE;
          return '<details class="adv co-grp" data-cog="' + g + '"' + (grpOpen(g) ? ' open' : '') + '><summary><span>' + esc(CX('grp.' + g)) + '</span><span class="co-n" data-r="con-' + g + '"></span><span class="sp"></span><button type="button" class="prr-r" data-prall="co-' + g + '" aria-label="' + esc(CX('resetAll', { name: CX('grp.' + g) })) + '" title="' + esc(CX('resetAll', { name: CX('grp.' + g) })) + '">' + P.svg(P.ICON.reset) + '</button></summary>' +
            ks.map(function (k) { var r = P.row(D[coRow(k)]); return k === 'tint' ? r.replace('class="prr', 'class="prr co-tr-tint') : r; }).join('') + '</details>'; }).join('') +
        '<div class="co-look" data-r="colookbox"><div class="prh"><span>' + esc(CX('grp.look')) + '</span></div><div class="co-lk" role="radiogroup" aria-label="' + esc(CX('grp.look')) + '" data-r="colook" title="' + esc(CX('lookTip')) + '"></div>' + P.row(D.comix) + '</div>' +
        '</div><div class="co-cp"><button type="button" class="btn" data-k="cocopy" title="' + esc(CX('copy')) + '">' + o.svg('cocopy') + '<span>' + esc(CX('copy')) + '</span></button><button type="button" class="btn" data-k="copaste" title="' + esc(CX('pasteTip')) + '">' + o.svg('copaste') + '<span>' + esc(CX('paste')) + '</span></button>' + (o.mine ? '<button type="button" class="btn" data-k="cosave" title="' + esc(CX('saveTip')) + '">' + o.svg('cosave') + '<span>' + esc(CX('save')) + '</span></button>' : '') + '</div>' +   /* bridge U6：存成預設＝左欄調色抽屜同一支 colSave */ /* 只複製／貼上調色（時間軸右鍵「貼上屬性」照舊貼全部） */
        '<div class="hint">' + esc(CX('help')) + '</div>' +
        '<div class="warnbox" data-r="cohint" role="status"></div>';
    }
    function wire(root, A) {
      const q = function (k) { return root.querySelector('[data-k="' + k + '"]'); }, rf = function (k) { return root.querySelector('[data-r="' + k + '"]'); };
      const coNow = function () { return colorNow(A.get()); };
      const ib = function (tk, icon, k, cls, attr, tip, lab) { return '<button type="button" class="btn ic' + (cls ? ' ' + cls : '') + '" data-k="' + k + '"' + (attr || '') + ' title="' + esc(tip) + '" aria-label="' + esc(lab) + '">' + (A.icon ? A.icon(icon) : '') + '</button>'; };
      root.querySelectorAll('[data-prall="color"],[data-prall="co-light"],[data-prall="co-tone"]').forEach(function (b) { b.addEventListener('click', function (ev) { const w = b.getAttribute('data-prall'); if (/^co-/.test(w)) { ev.preventDefault(); ev.stopPropagation(); }   /* 收合組標題上的 ↺：不要順便開／關那組 */
        if (w === 'color') A.set({ preset: 'none', brightness: 0, contrast: 1, saturation: 1, temp: 0 }, LC.t('reel.insp.s.wireStory.06'));   /* col1：基本組（含色溫）＋預設歸零；光線／色彩各自的 ↺ */
        else { const z = {}; (w === 'co-light' ? CO_LIGHT : CO_TONE).forEach(function (k) { z[k] = 0; }); A.set(z, LC.t('reel.insp.s.wireStory.06')); } }); });
      segWire(rf('copre'), function (v) { A.set({ preset: v }, LC.t('reel.insp.c.wireStory.01', { v: (v === 'none' ? LC.t('reel.insp.s.top.04') : v) + '' })); });
      CO_BASIC.concat(CO_LIGHT, CO_TONE).forEach(function (k) {
        var inp = q(coRow(k)); if (!inp) return; var lab = CX('p.' + k); if (k === 'brightness') lab = LC.t('reel.insp.s.prStory.23'); else if (k === 'contrast') lab = LC.t('reel.insp.s.prStory.25'); else if (k === 'saturation') lab = LC.t('reel.insp.s.prStory.30');
        inp.addEventListener('input', function () { var pt = {}; pt[k] = Number(inp.value); A.live(pt); });   /* 拖的時候監視器即時跟著變，放開才寫進故事 */
        inp.addEventListener('change', function () { var pt = {}; pt[k] = Number(inp.value); A.set(pt, LC.t('reel.insp.c.wireStory.02', { v: lab + '' })); });
      });
      root.querySelectorAll('details.co-grp').forEach(function (d) { d.addEventListener('toggle', function () { grpSet(d.getAttribute('data-cog'), d.open); }); });
      /* 風格 LUT：縮圖格（點＝套用／「無」＝拿掉）、強度拉桿（拖＝即時，放開寫入） */
      if (rf('colook')) rf('colook').addEventListener('click', function (e) {
        var b = e.target.closest('[data-lk]'); if (!b) return; var v = b.getAttribute('data-lk');
        if (v === '+') { lutPick('look'); return; }
        var c0 = coNow(); A.set({ look: v ? { lut: v, mix: c0.look ? c0.look.mix : 1 } : null }, CX('lookUndo'));
      });
      var mxI = q('comix');
      if (mxI) { mxI.addEventListener('input', function () { var c0 = coNow(); if (c0 && c0.look) A.live({ look: { lut: c0.look.lut, mix: Number(mxI.value) } }); });
        mxI.addEventListener('change', function () { var c0 = coNow(); if (c0 && c0.look) A.set({ look: { lut: c0.look.lut, mix: Number(mxI.value) } }, LC.t('reel.insp.c.wireStory.02', { v: CX('p.mix') })); }); }
      function lutPick(kind, done) {
        Promise.resolve(A.call('color_lut', { op: 'pick', kind: kind, title: CX('load') })).then(function (r) {
          if (!r || r.canceled) return; if (!r.ok) { A.toast(CX('lutErr', { msg: lutM(r.error || '') })); return; }
          A.toast(r.warn ? CX('lutWarn', { name: r.name, warn: r.warn }) : CX('lutOk', { name: r.name })); lutLoad(A, true);
          if (done) { done(r); return; }   /* 曲線表單：只載進庫，不動目前素材的 Log 設定 */
          if (kind === 'look') A.set({ look: { lut: r.name, mix: 1 } }, CX('lookUndo')); else A.logSet({ lut: r.name, on: true });
        }, function () {});
      }
      /* Log 還原（settings.media_log[素材 id]，套用到同一支素材的所有片段） */
      if (q('cologon')) {
        q('cologon').addEventListener('change', function () { var L = A.logGet(), on = q('cologon').checked; if (L) A.logSet({ lut: L.lut, on: on }); else if (on) { var v = q('cologsel').value; if (v) A.logSet({ lut: v, on: true }); else { q('cologon').checked = false; lutPick('log'); } } });
        q('cologsel').addEventListener('change', function () { var v = q('cologsel').value; if (v === '+') { q('cologsel').value = (A.logGet() || {}).lut || ''; lutPick('log'); return; }
          if (!v) { A.logSet(null); return; } Promise.resolve(A.call('color_lut', { op: 'use', name: v })).then(function (r) { if (r && r.ok) A.logSet({ lut: v, on: true }); else A.toast(CX('lutErr', { msg: lutM((r && r.error) || '') })); }); });
        q('cologload').addEventListener('click', function () { lutPick('log'); });
        q('cologask').addEventListener('click', function () {
          var mm = A.media(), f = mm && (mm.abs || mm.path), nm = logDet[f] || 'Log';
          var msg = CX('askMsg', { file: baseName((mm && mm.rel) || ''), name: nm, cam: (mm && (mm.device || [mm.make, mm.model].filter(Boolean).join(' '))) || '?' });
          Promise.resolve(A.call('color_lut', { op: 'ask', text: msg })).then(function (r) { if (!r || !r.avail) A.toast(CX('askNone')); else if (!r.ok) A.toast(CX('lutErr', { msg: lutM(r.error || '') })); }, function () {});
        });
      }
      if (q('cocvtog')) {   /* clog：我的 Log 曲線（名稱＋LUT＋比對條件；<HOME>/luts/curves.json 跨專案；符合的素材提示一鍵套用，不自動強套） */
        var cvEd = null, cvDel = null;
        var cvCall = function (o) { return Promise.resolve(A.call('color_lut', Object.assign({ op: 'curves' }, o))); };
        var cvRefresh = function () { logMat = {}; /* 整個清掉：其他看過的素材也要用新曲線庫重比 */ return cvList().then(function () { A.refill(); }); };
        var cvLutOpts = function (want) {   /* 表單的 LUT 下拉：照目前庫重建並選 want（沒有就選空） */
          var f = q('cvlut'), logs = luts.lib.slice().sort(function (a, b) { return (b.kind === 'log') - (a.kind === 'log'); });
          f.innerHTML = '<option value="">' + esc(CX('cv.lut')) + '…</option>' + logs.map(function (x) { return '<option value="' + esc(x.name) + '">' + esc(x.name.replace(/\.(cube|3dl)$/i, '')) + '</option>'; }).join('') + '<option value="+">' + esc(CX('load')) + '</option>';
          f.value = want || ''; if (f.value !== (want || '')) f.value = '';
        };
        var cvForm = function (c) {
          cvEd = c || {}; var mt = cvEd.match || {}, f = q('cvlut'), mm = A.media() || {};
          q('cvname').value = cvEd.name || ''; q('cvmake').value = mt.make || ''; q('cvmodel').value = mt.model || ''; q('cvgamma').value = mt.gamma || ''; q('cvfile').value = mt.name || '';
          cvLutOpts(cvEd.lut || ((A.logGet() || {}).lut || ''));
          rf('cocvform').hidden = false; try { rf('cocvform').scrollIntoView({ block: 'nearest' }); } catch (e) {} q('cvname').focus();
        };
        var cvFill = function () {   /* 從目前素材帶入：品牌、型號、Gamma／色彩標籤（偵測到的第一個像 Log 的），檔名樣式＝副檔名前的字母開頭 */
          var m = A.media(), f = m && (m.abs || m.path); if (!f) return;
          cvCall({ cop: 'meta', file: f }).then(function (r) { var mt = (r && r.meta) || {}, g = (mt.gamma || []).filter(function (x) { return !/^bt(709|2020)/i.test(x); });
            q('cvmake').value = mt.make || (m.make || ''); q('cvmodel').value = mt.model || (m.model || ''); q('cvgamma').value = logDet[f] || g[0] || ''; q('cvfile').value = '';
            if (!q('cvname').value) q('cvname').value = [mt.make || m.make, mt.model || m.model, q('cvgamma').value].filter(Boolean).join(' '); });
        };
        var cvList = function () { return cvCall({ cop: 'list' }).then(function (r) { cvAll = (r && r.curves) || []; cvPaint(); }); };
        var cvAll = [];
        var cvPaint = function () {
          var box = rf('cocvlist'); if (!box) return;
          box.innerHTML = cvAll.length ? cvAll.map(function (c) { var mt = c.match || {}, cond = [mt.make, mt.model, mt.gamma, mt.name].filter(Boolean).join(' · ');
            return '<div class="co-cvi" data-id="' + esc(c.id) + '"><div><span>' + esc(c.name) + '</span><small>' + esc(cond) + ' → ' + esc(String(c.lut).replace(/\.(cube|3dl)$/i, '')) + '</small></div>' +
              ib('cvedit', 'edit', 'cvedit', '', ' data-id="' + esc(c.id) + '"', CX('cv.edit'), CX('cv.edit')) + ib('cvdel', 'trash', 'cvdel', cvDel === c.id ? 'danger' : '', ' data-id="' + esc(c.id) + '"', cvDel === c.id ? CX('cv.delSure') : CX('cv.del'), CX('cv.del')) + '</div>'; }).join('') : '<div class="hint">' + esc(CX('cv.empty')) + '</div>';
        };
        q('cocvtog').addEventListener('click', function () { var o = rf('cocv').hidden; rf('cocv').hidden = !o; q('cocvtog').setAttribute('aria-expanded', String(o)); if (o) cvList(); });
        q('cocvq').addEventListener('click', function () { var o = rf('cocvhelp').hidden; rf('cocvhelp').hidden = !o; q('cocvq').setAttribute('aria-expanded', String(o)); });
        q('cocvadd').addEventListener('click', function () { cvForm(null); cvFill(); });
        q('cvfill').addEventListener('click', cvFill);
        q('cvno').addEventListener('click', function () { cvEd = null; rf('cocvform').hidden = true; });
        q('cvlut').addEventListener('change', function () { if (q('cvlut').value === '+') { q('cvlut').value = ''; lutPick('log', function (r) {   /* 只 import；載完重抓庫、重建下拉並選它 */
          Promise.resolve(A.call('color_lut', { op: 'list' })).then(function (l) { if (l && l.ok) { luts.lib = l.lib || []; luts.proj = l.proj || []; luts.at = Date.now(); } cvLutOpts(r.name); }, function () {}); }); } });
        rf('cocvlist').addEventListener('click', function (e) {
          var b = e.target.closest('[data-k]'); if (!b) return; var id = b.getAttribute('data-id'), k = b.getAttribute('data-k');
          if (k === 'cvedit') { cvForm(cvAll.filter(function (c) { return c.id === id; })[0]); }
          else if (k === 'cvdel') { if (cvDel !== id) { cvDel = id; cvPaint(); return; } cvDel = null; cvCall({ cop: 'del', id: id }).then(function () { A.toast(CX('cv.deleted')); cvRefresh(); }); }
        });
        q('cvok').addEventListener('click', function () {
          var c = { id: (cvEd && cvEd.id) || '', name: q('cvname').value, lut: q('cvlut').value, match: { make: q('cvmake').value, model: q('cvmodel').value, gamma: q('cvgamma').value, name: q('cvfile').value } };
          cvCall({ cop: 'save', curve: c }).then(function (r) { if (!r || !r.ok) { A.toast(CX('cv.saveFail', { msg: CX('cv.err.' + ((r && r.code) || 'other'), { arg: (r && (r.arg || r.error)) || '' }) })); return; } cvEd = null; rf('cocvform').hidden = true; A.toast(r.curve.bad ? CX('cv.saved', { name: r.curve.name }) + LC.t('shared.x.sepGap') + CX('cv.badMoved', { name: r.curve.bad }) : CX('cv.saved', { name: r.curve.name })); cvRefresh(); }, function () {});
        });
        q('cosugapply').addEventListener('click', function () {
          var c = rf('cosug')._c; if (!c) return;
          Promise.resolve(A.call('color_lut', { op: 'use', name: c.lut })).then(function (r) { if (r && r.ok) A.logSet({ lut: c.lut, on: true }); else A.toast(CX('lutErr', { msg: lutM((r && r.error) || '') })); });
        });
      }
      if (q('coedrb')) q('coedrb').addEventListener('click', function () { Promise.resolve(A.call('monitor_hdr', { tm: true })).catch(function () {}); });

    }
    function fill(root, A) {
      const P = PROP;
      const q = function (k) { return root.querySelector('[data-k="' + k + '"]'); }, rf = function (k) { return root.querySelector('[data-r="' + k + '"]'); };
      const raw = A.get(), co = raw || {}, cpre = co.preset || 'none', cN = colorNow(raw); segSet(rf('copre'), cpre);
      CO_BASIC.concat(CO_LIGHT, CO_TONE).forEach(function (k) { const n = q(coRow(k)), rw = n && n.closest('.prr'); if (n && document.activeElement !== n && !(rw && rw.contains(document.activeElement) && document.activeElement.type === 'range')) n.value = cN[k]; });
      P.sync(root);   /* intcol：拉桿重畫（PROP.sync 吃容器；短片 inspector 之後本來也會整頁同步） */
      { const ca = root.querySelector('[data-prall="color"]'); if (ca) ca.classList.toggle('off', !raw || (cpre === 'none' && !colorMods(raw, CO_BASIC))); }
      ['light', 'tone'].forEach(function (g) { const n = colorMods(raw, g === 'light' ? CO_LIGHT : CO_TONE), b = rf('con-' + g); if (b) { b.textContent = n ? '•' + n : ''; b.title = n ? CX('changed', { n: n }) : ''; } const rb = root.querySelector('[data-prall="co-' + g + '"]'); if (rb) rb.classList.toggle('off', !n); });
      if (rf('cobody')) rf('cobody').classList.toggle('co-off', !cN.on);
      fillLook(root, A, cN); fillLog(root, A);
      { const miss = cN.look && luts.at && luts.lib.concat(luts.proj.map(function (n) { return { name: n }; })).every(function (x) { return x.name !== cN.look.lut; }) ? cN.look.lut : ''; if (rf('cohint')) rf('cohint').textContent = miss ? CX('lutMissing', { name: miss }) : A.noFx && A.noFx() && (cN.look || rf('colog') && q('cologon') && q('cologon').checked) ? CX('noFx') : ''; }
      return cN;
    }
    function fillLook(root, A, cN) {
      const P = PROP;
      const rf = function (k) { return root.querySelector('[data-r="' + k + '"]'); }, box = rf('colook'); if (!box) return; lutLoad(A, false);
      const names = luts.lib.filter(function (x) { return x.kind === 'look'; }).map(function (x) { return x.name; }); if (cN.look && names.indexOf(cN.look.lut) < 0) names.push(cN.look.lut);
      const cur = cN.look ? cN.look.lut : '', sig = JSON.stringify([names, cur]);
      if (box._sig !== sig) { box._sig = sig;
        box.innerHTML = [''].concat(names).map(function (n) { return '<button type="button" class="co-lt" role="radio" data-lk="' + esc(n) + '" aria-checked="' + (n === cur) + '" title="' + esc(n || CX('lookNone')) + '"><span class="co-lv" data-lv="' + esc(n) + '"></span><em>' + esc(n ? n.replace(/\.(cube|3dl)$/i, '') : CX('lookNone')) + '</em></button>'; }).join('') +
          '<button type="button" class="co-lt co-add" data-lk="+" title="' + esc(CX('loadTip')) + '" aria-label="' + esc(CX('load')) + '"><span class="co-lv">' + (A.svg ? A.svg('colut') : '') + '</span><em>' + esc(CX('lookAdd')) + '</em></button>'; }
      box.querySelectorAll('[data-lk]').forEach(function (b) { if (b.getAttribute('data-lk') !== '+') b.setAttribute('aria-checked', String(b.getAttribute('data-lk') === cur)); });
      const mx = root.querySelector('[data-k="comix"]'); if (mx) { const row = mx.closest('.prr'); if (row) row.hidden = !cN.look; if (document.activeElement !== mx) mx.value = cN.look ? cN.look.mix : 1; if (row) P.sync(row); }
      thumbs(root, A, names);
    }
    function thumbs(root, A, names) {
      if (!A.call || !names.length || !A.frame) return; const f = A.frame(); if (!f) return; const L0 = A.logGet(), L = L0 && L0.lut && L0.on !== false ? L0.lut : null, base = Object.assign({}, A.get() || {}); delete base.look; base.on = true;
      const items = [''].concat(names).map(function (n) { return { key: n || '-', color: n ? Object.assign({}, base, { look: { lut: n, mix: 1 } }) : base, log: L }; }), sig = f.src + '|' + f.t + '|' + JSON.stringify(items);
      const paint = function () { const b = root.querySelector('[data-r="colook"]'); if (b) b.querySelectorAll('[data-lv]').forEach(function (s) { const u = th.urls[s.getAttribute('data-lv') || '-']; s.style.backgroundImage = u ? 'url("' + u + '")' : ''; }); };
      if (sig === th.sig) { paint(); return; } th.sig = sig;
      Promise.all(names.map(function (n) { return A.call('color_lut', { op: 'use', name: n }); })).then(function () { return A.call('color_thumbs', { src: f.src, t: f.t, items: items }); }).then(function (j) { if (th.sig !== sig || !j || !j.ok) return; th.urls = j.urls || {}; paint(); }, function () {});
    }
    function fillLog(root, A) {
      const q = function (k) { return root.querySelector('[data-k="' + k + '"]'); }, rf = function (k) { return root.querySelector('[data-r="' + k + '"]'); };
      const box = rf('colog'); if (!box) return; const m = A.media() || {}, f = m.abs || m.path, L0 = A.logGet(), L = L0 && L0.lut ? L0 : null;
      if (f && logDet[f] === undefined && A.call) { logDet[f] = null; Promise.resolve(A.call('color_lut', { op: 'detect', file: f })).then(function (r) { logDet[f] = (r && r.log) || ''; A.refill(); }, function () { logDet[f] = ''; }); }
      if (f && logMat[f] === undefined && A.call) { logMat[f] = null; Promise.resolve(A.call('color_lut', { op: 'curves', cop: 'match', file: f })).then(function (r) { logMat[f] = (r && r.curves) || []; A.refill(); }, function () { logMat[f] = []; }); }
      const mc = L ? null : (logMat[f] || [])[0] || null;   /* 這支素材已有自己的 Log 設定（選過 LUT、套用過、刻意關掉）就不再提示 */
      if (rf('cosug')) { rf('cosug')._c = mc; rf('cosug').hidden = !mc; if (mc) rf('cosugt').textContent = CX('cv.sug', { name: mc.name }); }
      const det = logDet[f] || '';
      rf('cologdet').textContent = det ? CX('logDet', { name: det }) : L ? L.lut.replace(/\.(cube|3dl)$/i, '') : '';
      const kk = A.key ? A.key() : ''; if (box._k !== kk) { box._k = kk; box.open = !!(det || L || mc); }   /* 偵測到 Log／已設＝打開；沒有＝收著（11/18：沒偵測到不搶位置） */
      box.classList.toggle('det', !!det);
      const sel = q('cologsel'), logs = luts.lib.filter(function (x) { return x.kind === 'log'; }).map(function (x) { return x.name; }); if (L && logs.indexOf(L.lut) < 0) logs.push(L.lut);
      const sig = JSON.stringify([logs, L && L.lut]); if (sel._sig !== sig) { sel._sig = sig; sel.innerHTML = '<option value="">' + esc(CX('logPick')) + '…</option>' + logs.map(function (n) { return '<option value="' + esc(n) + '">' + esc(n.replace(/\.(cube|3dl)$/i, '')) + '</option>'; }).join('') + '<option value="+">' + esc(CX('load')) + '</option>'; }
      if (document.activeElement !== sel) sel.value = L ? L.lut : '';
      q('cologon').checked = !!(L && L.on !== false);
      rf('cologhint').textContent = det || L ? CX('logOn') : CX('logNone');
    }
    /* 樣式（原本在 inspector.js 的樣式表裡，逐字搬來）：col1 收合組、Log 還原列、風格 LUT 縮圖列、頁首鈕、我的預設、複製貼上；colui 拉桿軌道與欄寬。
       css()＝短片原樣（.ri 範圍）；css(scope, panel)＝把 '.ri .rp[data-panel="color"]' 換成 panel、其餘 '.ri ' 換成 scope（訪談 #paneAdj）。變數 --ri-* 由呼叫端定義。 */
    const CSS = ".ri details.co-grp>summary .co-n{font:400 12px/1 var(--mono,Menlo,monospace);color:var(--ri-accent);letter-spacing:0;} .ri details.co-grp>summary .sp{flex:1;} .ri details.co-grp>summary .prr-r{order:3;} .ri details.co-grp>summary .prr-r.off{visibility:hidden;} .ri .rp[data-panel=\"color\"] .prr{grid-template-columns:64px minmax(0,1fr) 48px 24px;} .ri .rp[data-panel=\"color\"] .prr-kf,.ri .rp[data-panel=\"color\"] .prr-u{display:none;} .ri .rp[data-panel=\"color\"] .prr-v{padding:0 2px;} .ri .rp[data-panel=\"color\"] .prr:has(.prr-r.off) .prr-v input.prr-n{color:var(--ri-mute);} .ri details.adv.co-grp>summary,.ri details.adv.co-log>summary,.ri .co-body .prh{min-height:30px;font-size:12.5px;font-weight:600;letter-spacing:.04em;color:var(--ri-text2);} .ri details.adv.co-grp>summary::after,.ri details.adv.co-log>summary::after{order:-1;margin:0 4px 0 2px;} .ri details.adv.co-grp[open]>summary::after,.ri details.adv.co-log[open]>summary::after{margin:0 4px 3px 2px;} .ri details.adv.co-grp{padding-top:2px;} .ri .co-body>.prh,.ri .co-look{margin-top:8px;border-top:1px solid var(--ri-line);padding-top:2px;} .ri .co-body.co-off .prr,.ri .co-body.co-off .co-grp>summary,.ri .co-body.co-off .co-look{opacity:.45;} .ri .co-edr{display:flex;flex-wrap:wrap;align-items:center;gap:4px 8px;margin:0 0 8px;} .ri .co-edr[hidden]{display:none;} .ri details.adv.co-log{margin:0 0 8px;border-top:0;padding-top:0;} .ri details.co-log.det>summary small{color:var(--ri-warn);} .ri details.co-log>summary small{font-size:12px;font-weight:400;letter-spacing:0;color:var(--ri-mute);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0;} .ri .co-sug{display:flex;align-items:center;gap:6px;margin:4px 0;padding:4px 8px;border:1px solid var(--ri-warn);border-radius:var(--ri-r);font-size:13px;} .ri .co-sug span{flex:1;min-width:0;} .ri .co-sug[hidden],.ri .co-cv[hidden],.ri .co-cvf[hidden],.ri .co-cv [hidden]{display:none;} .ri .co-cv{margin:6px 0;padding-top:6px;border-top:1px solid var(--ri-line2);} .ri .co-cvh{display:flex;align-items:center;gap:6px;font-size:13px;} .ri .co-cvh .sp{flex:1;} .ri .co-cvi{display:flex;align-items:center;gap:6px;margin:3px 0;font-size:13px;} .ri .co-cvi>div{flex:1;min-width:0;} .ri .co-cvi small{display:block;color:var(--ri-mute);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;} .ri .co-cvf{display:grid;gap:5px;margin:6px 0;} .ri .co-cvf select{min-height:36px;min-width:0;width:100%;} .ri .co-cvf .co-cvb{display:flex;gap:6px;justify-content:flex-end;} .ri .co-logr{display:flex;align-items:center;gap:6px;margin:4px 0;} .ri .co-logr select{flex:1;min-width:0;min-height:36px;} .ri .co-logr .chk{flex:none;} .ri .co-loghint{margin-top:0;} .ri .co-lk{display:flex;gap:6px;overflow-x:auto;padding:2px 0 6px;scrollbar-width:thin;} .ri .co-lt{flex:none;width:56px;display:flex;flex-direction:column;align-items:center;gap:3px;padding:3px;border:1px solid transparent;border-radius:var(--ri-r);background:transparent;color:var(--ri-text2);cursor:pointer;font:11.5px/1.2 var(--sans,system-ui,sans-serif);min-height:36px;} .ri .co-lt .co-lv{display:grid;place-items:center;width:48px;height:64px;border-radius:4px;background:var(--mon,#000) center/cover no-repeat;outline:1px solid var(--ri-line);color:var(--ri-mute);} .ri .co-lt em{font-style:normal;max-width:52px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;} .ri .co-lt:hover{background:var(--ri-panel2);} .ri .co-lt[aria-checked=true]{border-color:var(--accent);color:var(--ri-text);} .ri .co-lt[aria-checked=true] .co-lv{outline:2px solid var(--accent);} .ri .co-look .prr[hidden]{display:none;} .ri .rph .co-hb[aria-pressed=true]{color:var(--ri-accent);} .ri .rph .co-hb[data-k=\"coon\"][aria-pressed=false]{color:var(--ri-mute);} .ri .rph .co-hb:disabled{opacity:.4;cursor:default;} .ri .rp[data-panel=\"color\"] .rpf{gap:8px;} .ri .rp[data-panel=\"color\"] .rpf .scope div{gap:0 8px;} .ri .rp[data-panel=\"color\"] .rpf .btn.pri{padding:0 12px;} .ri .rp[data-panel=\"color\"] .rpf{box-shadow:0 18px 0 var(--ri-panel);} .ri .rp[data-panel=\"color\"] .rpf .rd{min-height:32px;} .ri .co-my{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0 0;} .ri .co-my:empty{display:none;} .ri .co-myi{display:inline-flex;align-items:stretch;max-width:100%;border:1px solid var(--ri-line);border-radius:var(--ri-r);overflow:hidden;} .ri .co-myb{min-height:28px;padding:0 8px;border:0;background:transparent;color:var(--ri-text2);font:12.5px/1.2 var(--sans,system-ui,sans-serif);cursor:pointer;max-width:150px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;} .ri .co-myb:hover{background:var(--ri-panel2);} .ri .co-myb[aria-pressed=true]{color:var(--ri-text);box-shadow:inset 0 -2px 0 var(--accent);} .ri .co-myx{display:grid;place-items:center;width:24px;border:0;border-left:1px solid var(--ri-line);background:transparent;color:var(--ri-mute);cursor:pointer;} .ri .co-myx svg{width:12px;height:12px;} .ri .co-myx:hover,.ri .co-myx[aria-pressed=true]{color:var(--ri-warn);} .ri .co-body .prh .co-wb{margin-left:auto;width:28px;height:28px;} .ri .co-body .prh .co-wb[aria-pressed=true]{color:var(--ri-accent);} .ri .co-hb[data-na],.ri .co-wb[data-na]{opacity:.45;cursor:help;} .ri .co-hb[data-na]::after,.ri .co-wb[data-na]::after{content:\"?\";font-size:9px;margin-left:1px;vertical-align:super;} .ri .co-mine{display:flex;justify-content:flex-end;margin:4px 0 2px;} .ri .co-mine .btn{padding:2px 6px;color:var(--ri-mute);} .ri .co-cp{display:grid;grid-template-columns:1fr 1fr 1fr;gap:6px;margin-top:12px;} .ri .co-cp .btn{display:flex;align-items:center;justify-content:center;gap:6px;min-width:0;} .ri .co-cp .btn span{overflow:hidden;text-overflow:ellipsis;}";
    /* colwin：分割比對／白平衡吸管要在監視器畫面上疊線、點取樣。Windows 原生子視窗（mpv.exe）網頁疊不上去也點不到 → 停用＋小問號；
       Mac（畫面在網頁底下）與 Windows 路 A（mpvhost 畫進網頁＝window.MONTEX，溶接 S3 也走這條）照常。條件只寫這一處；測試可用 window.__coMonForce（true／false）蓋掉。 */
    function monOk() { if (typeof window.__coMonForce === 'boolean') return window.__coMonForce; return /Mac/i.test(navigator.platform || navigator.userAgent || '') || !!window.MONTEX; }
    function monSync(root) { const ok = monOk(); root.querySelectorAll('[data-k="cosplit"],[data-k="cowb"]').forEach(b => { const k = b.getAttribute('data-k') === 'cosplit' ? 'splitTip' : 'wbTip'; b.disabled = !ok; if (ok) { b.removeAttribute('aria-disabled'); b.removeAttribute('data-na'); } else { b.setAttribute('aria-disabled', 'true'); b.setAttribute('data-na', '1'); } b.title = CX(ok ? k : 'monNa'); }); }
    function css(scope, panel) { if (!scope) return CSS; return CSS.split('.ri .rp[data-panel="color"]').join(panel || scope).split('.ri ').join(scope + ' '); }
    function logMatReset() { logMat = {}; }   /* 曲線庫被 UI 以外的路徑改過（測試直接呼叫後端、AI）＝清掉比對快取（winred _cvReset 用） */
    return { CO_BASIC, CO_LIGHT, CO_TONE, coRow, defs, html, wire, fill, lutLoad, luts, logDet, CX, lutM, segSet, segWire, css, monOk, monSync, logMatReset };
  })();
  /* ---------- 內建字體（2026-11-16 任務 40a）：清單＝core/fonts.json 裡檔案真的在 runtime/fonts 的；網頁用 FontFace 載入，載好前呼叫端不量字寬 ---------- */
  let FONTS = [], FDIR = '', FUDIR = '', FALIAS = {}, FFB = '', FMISS = [], FWANT = null, FGEN = 0; const FLOAD = {}, FASKED = {};
  function fontsLoad(call) { return Promise.resolve().then(() => call('caption_fonts')).then(j => { if (j && Array.isArray(j.fonts)) { FONTS = j.fonts; FDIR = j.dir || ''; FUDIR = j.udir || ''; FALIAS = j.alias || {}; FFB = j.fallback || ''; FMISS = j.missing || []; FGEN++; } return FONTS; }).catch(() => FONTS); }
  /* win87（缺字後備）：cjk:false＝字體沒有中文（main.js fontCjk 讀 cmap；內建寫在 core/fonts.json）。打中文時漢字那幾段換後備字型（main.js fontFallback＝fonts.json fallback_cjk）：
     監視器 ASS 用 fbAss 包 \fn（main.js fontsActiveSync 把後備檔一起放進 fonts_active）、網頁量字寬用 fontFamily 的第二順位。CJK_RE＝core/caption_style.py CJK_RE 同一份（改一邊要改另一邊） */
  const CJK_RE = /[\u2e80-\u2fdf\u3000-\u303f\u3040-\u30ff\u3100-\u312f\u3130-\u318f\u31a0-\u31bf\u3200-\u33ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uf900-\ufaff\ufe30-\ufe4f\uff00-\uffef\u{20000}-\u{2fa1f}]+/gu;
  function fontCjk(id) { const e = fontEntry(id); return !(e && e.cjk === false); }
  function fontFb() { return FFB ? FONTS.find(f => f.id === FFB) || null : null; }
  function fontAssName(id) { const e = fontEntry(id); return e ? e.family : (MAC ? 'PingFang TC' : 'Microsoft JhengHei'); }   // win87：ASS \fn 名稱一律 family（＝輸出 caption_style.font_name、core/fonts.json 註解「ASS／libass 仍用 family」）。以前用 web：使用者字體的 web 是自編別名 kacha-user-…（只給網頁 FontFace）libass 找不到＝退回系統字型；內建 Noto 的 web「Noto Sans TC Bold」全名 libass 也對不到字體資料夾的 Bold 檔（mpv 實測畫成別的細字）
  function fbAss(t, id, fs, fsFb) {   // ASS 文字（已跳脫）裡的漢字段 → {\fn後備}…{\fn原字體}；fs／fsFb＝字卡用（各字體依 asr 換算的 \fs，原字體／後備），字幕不帶（同一個 \fs）。= core/caption_style.py fb_ass
    if (fontCjk(id) || !t) return t; const fb = fontFb(), fbn = fb ? fb.family : (MAC ? 'PingFang TC' : 'Microsoft JhengHei'), on = fontAssName(id);
    return String(t).replace(CJK_RE, m => '{\\fn' + fbn + (fsFb ? '\\fs' + fsFb : '') + '}' + m + '{\\fn' + on + (fs ? '\\fs' + fs : '') + '}');
  }
  function fonts(subtitleOnly) { const L = FONTS.filter(f => !f.card_only); return subtitleOnly ? L.filter(f => f.subtitle) : L; }   /* card_only（可調粗細）＝只給新版字卡 */
  function cardFonts() { return FONTS.slice(); }
  /* cardb1 下載制字型：還沒下載的清單、下載（做完重讀清單）、量到缺字型時通知一次（onFontMissing 由短片頁掛吐司） */
  function fontsMissing() { return FMISS.slice(); }
  function fontMissing(id) { id = FALIAS[id] || id; return id ? FMISS.find(f => f.id === id) || null : null; }
  function fontDownload(id, call) { return Promise.resolve(call('font_dl', { id })).then(r => fontsLoad(call).then(() => { if (r && r.ok) delete FASKED[id]; return r; })); }
  function onFontMissing(fn) { FWANT = fn; }
  function fontNotify(id) { const m = fontMissing(id); if (m && FWANT && !FASKED[m.id]) { FASKED[m.id] = true; setTimeout(() => FWANT(m), 0); } }
  function fontsGen() { return FGEN; }
  function fontEntry(id) { id = FALIAS[id] || id; return id ? FONTS.find(f => f.id === id) || null : null; }
  function fontFamily(id, fallback) { const e = fontEntry(id); if (!e) return fallback; const fb = (e.cjk === false || e.part) && fontFb(); return '"' + (e.web || e.family) + '",' + (fb ? '"' + (fb.web || fb.family) + '",' : '') + fallback; }   // win87：沒中文的字體＝後備字型排第二（網頁量寬＝輸出 Pillow 分段）
  const fontVwName = id => 'vw-' + id;
  /* 字卡指定字重：可變字型＝帶範圍的別名；固定字型＝原本那套（回 null） */
  function fontWeightCss(id, wght, fallback) { const e = fontEntry(id); if (!e || !e.wght || !wght) return null; const fb = (e.cjk === false || e.part) && fontFb(); return { weight: Math.max(e.wght[0], Math.min(e.wght[2], Math.round(wght))), family: '"' + fontVwName(e.id) + '",' + (fb ? '"' + (fb.web || fb.family) + '",' : '') + fallback }; }
  function fontReady(id) { const e = fontEntry(id); if (!e) return true; return FLOAD[e.id] === true; }
  function fontEnsure(id) {
    { const e0 = fontEntry(id); if (e0 && (e0.cjk === false || e0.part) && FFB && FFB !== e0.id) fontEnsure(FFB); }   // win87：後備字型一起載（量寬要用到）
    const e = fontEntry(id), base = e && (e.base || (e.user ? FUDIR : FDIR));
    if (!e) { fontNotify(id); return Promise.resolve(false); }
    if (!base) return Promise.resolve(false); if (FLOAD[e.id] === true) return Promise.resolve(true); if (FLOAD[e.id]) return FLOAD[e.id];   // fx2 #17：使用者加的字體（user:true）從 <HOME>/fonts_user 載
    const src = 'url("' + base + e.file.split('/').map(encodeURIComponent).join('/') + '")';
    const faces = [new FontFace(e.web || e.family, src)]; if (e.wght) faces.push(new FontFace(fontVwName(e.id), src, { weight: e.wght[0] + ' ' + e.wght[2] }));   /* cardb1：可變字重另掛一個帶範圍的別名（原別名照舊只有檔案預設字重） */
    return FLOAD[e.id] = Promise.all(faces.map(f => f.load())).then(ffs => { ffs.forEach(ff => document.fonts.add(ff)); FLOAD[e.id] = true; return true; }).catch(() => { delete FLOAD[e.id]; FONTS = FONTS.filter(f => f.id !== e.id); return false; });   // 載不進來（檔案壞掉等）＝從清單拿掉、用系統預設
  }
  /* 2026-11-08 作者：字幕與逐字稿不顯示 ，。、；：,.;:（？！保留）；這些標點之後一定斷（＜2 字的碎片併到前一段）；不斷在詞中間（量詞、的了著過們前、動補、疊字、固定詞） */
  const CAP_PUNCT = '，。、！？；：,.!?;:…」』）)》', CAP_BRK = '，。、；：,.;:！？!?', CAP_DROP = /[，。、；：;]|(?<![0-9])[,.:]|[,.:](?![0-9])/g;
  const CAP_START = [LC.t('shared.top.03', null, 'zh'), LC.t('shared.top.04', null, 'zh'), LC.t('shared.top.05', null, 'zh'), LC.t('shared.top.06', null, 'zh'), LC.t('shared.top.07', null, 'zh'), LC.t('shared.top.08', null, 'zh'), LC.t('shared.top.09', null, 'zh'), LC.t('shared.top.10', null, 'zh'), LC.t('shared.top.11', null, 'zh'), LC.t('shared.top.12', null, 'zh'), LC.t('shared.top.13', null, 'zh'), LC.t('shared.top.14', null, 'zh'), LC.t('shared.top.15', null, 'zh'), LC.t('shared.top.16', null, 'zh'), LC.t('shared.top.17', null, 'zh'), LC.t('shared.top.18', null, 'zh'), LC.t('shared.top.19', null, 'zh'), LC.t('shared.top.20', null, 'zh'), LC.t('shared.top.21', null, 'zh'), LC.t('shared.top.22', null, 'zh')], CAP_END = LC.t('shared.top.23', null, 'zh');
  const CAP_NOSTART = LC.t('shared.top.24', null, 'zh'), CAP_FREE = [LC.t('shared.top.25', null, 'zh'), LC.t('shared.top.26', null, 'zh'), LC.t('shared.top.27', null, 'zh'), LC.t('shared.top.28', null, 'zh'), LC.t('shared.top.29', null, 'zh'), LC.t('shared.top.30', null, 'zh')], CAP_NUM = LC.t('shared.top.31', null, 'zh'), CAP_DEM = LC.t('shared.top.32', null, 'zh');
  const CAP_MEAS = LC.t('shared.top.33', null, 'zh'), CAP_UNIT = LC.t('shared.c.top.01', { CAP_MEAS: CAP_MEAS + '' }, 'zh');
  const CAP_COMP = [LC.t('shared.top.34', null, 'zh'), LC.t('shared.top.35', null, 'zh'), LC.t('shared.top.36', null, 'zh'), LC.t('shared.top.37', null, 'zh'), LC.t('shared.top.38', null, 'zh'), LC.t('shared.top.39', null, 'zh'), LC.t('shared.top.40', null, 'zh'), LC.t('shared.top.41', null, 'zh'), LC.t('shared.top.42', null, 'zh'), LC.t('shared.top.43', null, 'zh'), LC.t('shared.top.44', null, 'zh'), LC.t('shared.top.45', null, 'zh'), LC.t('shared.top.46', null, 'zh'), LC.t('shared.top.47', null, 'zh'), LC.t('shared.top.48', null, 'zh'), LC.t('shared.top.49', null, 'zh'), LC.t('shared.top.50', null, 'zh')];
  const CAP_FIX = [LC.t('shared.top.51', null, 'zh'), LC.t('shared.top.52', null, 'zh'), LC.t('shared.top.53', null, 'zh'), LC.t('shared.top.54', null, 'zh'), LC.t('shared.top.55', null, 'zh'), LC.t('shared.top.56', null, 'zh'), LC.t('shared.top.57', null, 'zh'), LC.t('shared.top.58', null, 'zh'), LC.t('shared.top.59', null, 'zh'), LC.t('shared.top.60', null, 'zh'), LC.t('shared.top.07', null, 'zh'), LC.t('shared.top.05', null, 'zh'), LC.t('shared.top.03', null, 'zh'), LC.t('shared.top.06', null, 'zh'), LC.t('shared.top.08', null, 'zh'), LC.t('shared.top.61', null, 'zh'), LC.t('shared.top.62', null, 'zh'), LC.t('shared.top.63', null, 'zh'), LC.t('shared.top.12', null, 'zh'), LC.t('shared.top.14', null, 'zh'), LC.t('shared.top.64', null, 'zh'), LC.t('shared.top.65', null, 'zh'), LC.t('shared.top.66', null, 'zh'), LC.t('shared.top.67', null, 'zh'),
    LC.t('shared.top.68', null, 'zh'), LC.t('shared.top.69', null, 'zh'), LC.t('shared.top.70', null, 'zh'), LC.t('shared.top.71', null, 'zh'), LC.t('shared.top.72', null, 'zh'), LC.t('shared.top.73', null, 'zh'), LC.t('shared.top.74', null, 'zh'), LC.t('shared.top.75', null, 'zh'), LC.t('shared.top.76', null, 'zh'), LC.t('shared.top.77', null, 'zh'), LC.t('shared.top.78', null, 'zh'), LC.t('shared.top.79', null, 'zh'), LC.t('shared.top.80', null, 'zh'), LC.t('shared.top.81', null, 'zh'), LC.t('shared.top.82', null, 'zh'), LC.t('shared.top.83', null, 'zh'), LC.t('shared.top.84', null, 'zh'), LC.t('shared.top.85', null, 'zh'), LC.t('shared.top.86', null, 'zh'), LC.t('shared.top.87', null, 'zh'), LC.t('shared.top.88', null, 'zh'), LC.t('shared.top.89', null, 'zh'), LC.t('shared.top.90', null, 'zh'), LC.t('shared.top.13', null, 'zh'),
    LC.t('shared.top.04', null, 'zh'), LC.t('shared.top.09', null, 'zh'), LC.t('shared.top.10', null, 'zh'), LC.t('shared.top.11', null, 'zh'), LC.t('shared.top.91', null, 'zh'), LC.t('shared.top.92', null, 'zh'), LC.t('shared.top.93', null, 'zh'), LC.t('shared.top.94', null, 'zh'), LC.t('shared.top.95', null, 'zh'), LC.t('shared.top.96', null, 'zh'), LC.t('shared.top.97', null, 'zh'), LC.t('shared.top.98', null, 'zh'), LC.t('shared.top.99', null, 'zh'), LC.t('shared.top.100', null, 'zh'), LC.t('shared.top.101', null, 'zh'), LC.t('shared.top.102', null, 'zh'), LC.t('shared.top.41', null, 'zh'), LC.t('shared.top.40', null, 'zh'), LC.t('shared.top.42', null, 'zh'), LC.t('shared.top.44', null, 'zh'), LC.t('shared.top.45', null, 'zh'), LC.t('shared.top.46', null, 'zh')];
  const CAP_PAUSE = 0.25, CAP_BAD = -4;
  const CAP_TOK = /[A-Za-z0-9_'\u2019$\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f.%#@&+\-\/:]+|\s+|[\s\S]/gu;
  /* asrlang：英文／日文斷行＝caption_style.py 同一套（BRK_EN／EN_*／JA_*／split_mode） */
  const CAP_BRK_EN = '.;:!?';
  const CAP_EN_NOEND = ['a', 'an', 'the', 'to', 'of', 'in', 'on', 'at', 'for', 'with', 'and', 'or', 'but', 'my', 'your', 'his', 'her', 'its', 'our', 'their', 'is', 'are', 'was', 'be', 'i', 'very', 'from', 'by', 'as'];
  const CAP_EN_BEFORE = ['and', 'but', 'or', 'so', 'because', 'which', 'that', 'who', 'when', 'where', 'while', 'if', 'then', 'with', 'for', 'to', 'of', 'in', 'on', 'at', 'from', 'about', 'like', 'than'];
  const CAP_JA_NOSTART = 'ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶー々ゝゞ';
  const CAP_JA_PART = 'はがをにでとへもの', CAP_JA_START = ['でも', 'しかし', 'そして', 'だから', 'また', 'それで', 'ところで', 'じゃあ', 'あと'];
  const capKata = c => (c >= 'ァ' && c <= 'ヺ') || c === 'ー', capHira = c => c >= 'ぁ' && c <= 'ゟ', capHan = c => (c >= '㐀' && c <= '鿿') || c === '々';
  function capMode(s) {
    const wide = String(s).match(/[぀-ヿ㐀-鿿가-힯㄀-ㄯ]/g) || [];
    if (!wide.length) return /[A-Za-zÀ-ɏ]/.test(s) ? 'en' : 'zh';
    const kana = wide.filter(c => c >= '぀' && c <= 'ヿ').length; return kana >= 2 && kana >= 0.2 * wide.length ? 'ja' : 'zh';
  }
  const capWord = (s, last) => { const w = String(s).split(/\s+/).filter(Boolean); return w.length ? w[last ? w.length - 1 : 0].replace(/^[^A-Za-z0-9']+|[^A-Za-z0-9']+$/g, '').toLowerCase() : ''; };
  function capBadJa(L, R, chars) {
    const a = L.slice(-1), b = R[0];
    if (CAP_JA_NOSTART.includes(b) || a === 'っ' || a === 'ッ') return true;
    if (['たち', 'さん', 'ちゃん', 'ます', 'ませ', 'まし'].some(x => R.startsWith(x)) || ['この', 'その', 'あの', 'どの'].some(x => L.endsWith(x)) || (a === 'ま' && R.startsWith('せん'))) return true;   /* 接尾詞不放行首、連體詞不放行尾 */
    if (CAP_JA_PART.includes(b) && !CAP_PUNCT.includes(a)) return true;
    if (chars) { if (capKata(a) && capKata(b)) return true; if (capHan(a) && (capHan(b) || capHira(b))) return true; }
    return false;
  }
  function capUnits(s) { const U = (CAPT && CAPT.units) || { cjk: 1, ascii: 0.55 }; let u = 0; for (const ch of String(s)) u += ch.codePointAt(0) >= 0x2E80 ? U.cjk : U.ascii; return u; }
  const capStrip = s => String(s).replace(CAP_DROP, ''), capUw = t => capUnits(capStrip(t));
  const capSp = t => /^\s+$/.test(t), capAsc = t => !capSp(t) && [...t].every(c => c.codePointAt(0) < 0x2E80), capCjk = c => c.codePointAt(0) >= 0x2E80 && !CAP_PUNCT.includes(c);
  const capSw = (R, ws) => ws.some(w => R.startsWith(w)), capDig = c => c >= '0' && c <= '9';
  function capBad(L, R, mode, chars) {   /* 切在 L｜R 之間會斷在詞中間？＝ caption_style._bad */
    if (!L || !R) return false; if ((mode || capMode(L + R)) === 'ja') return capBadJa(L, R, chars); const a = L.slice(-1), b = R[0];
    if (capSw(R, CAP_FREE)) return false;
    if (CAP_NOSTART.includes(b)) return true;
    if ((CAP_NUM.includes(a) || CAP_DEM.includes(a)) && CAP_MEAS.includes(b)) return true;
    if (CAP_NUM.includes(a) && CAP_NUM.includes(b)) return true;
    if (capDig(a) && CAP_UNIT.includes(b)) return true;
    if (CAP_MEAS.includes(a) && L.length >= 2 && (CAP_NUM.includes(L[L.length - 2]) || CAP_DEM.includes(L[L.length - 2])) && !capSw(R, CAP_START)) return true;
    if (capCjk(a) && capCjk(b) && a === b) return true;
    if (L.length >= 2 && R.length >= 2 && L.slice(-2) === R.slice(0, 2) && capCjk(a)) return true;
    if (capCjk(a) && capSw(R, CAP_COMP)) return true;
    for (const w of CAP_FIX) for (let k = 1; k < w.length; k++) if (L.endsWith(w.slice(0, k)) && R.startsWith(w.slice(k))) return true;
    return false;
  }
  function capGroups(toks, maxU, gaps, mode) {
    const res = []; let base = 0; toks = toks.slice(); mode = mode || capMode(toks.join(''));
    const chars = mode === 'ja' && toks.every(t => [...t.trim()].length <= 1 || capAsc(t));
    while (toks.length) {
      let tot = 0; for (const t of toks) tot += capUw(t);
      if (tot <= maxU + 1e-9 || toks.length < 2) { res.push([base, base + toks.length]); break; }
      const n = Math.ceil(tot / maxU - 1e-9), target = tot / n; let best = null, loose = null, acc = 0, L = '';
      for (let i = 1; i < toks.length; i++) {
        acc += capUw(toks[i - 1]); L += toks[i - 1]; if (acc > maxU + 1e-9) break;
        const a = toks[i - 1], b = toks[i]; let pr;
        if (CAP_PUNCT.includes(b[0])) continue;
        const R = toks.slice(i, i + 3).join(''), g = gaps ? gaps[base + i] : null;
        if (mode === 'en') {   /* 只在單字之間切 */
          if (!(/\s$/.test(a) || /^\s/.test(b))) continue;
          const prev = capWord(L, true), nxt = capWord(toks.slice(i, i + 4).join(''), false);
          if (CAP_PUNCT.includes(L.replace(/\s+$/, '').slice(-1) || '\u0000')) pr = 3;
          else if (g != null && g >= CAP_PAUSE) pr = 3;
          else if (CAP_EN_NOEND.includes(prev)) pr = -1;
          else if (CAP_EN_BEFORE.includes(nxt)) pr = 2;
          else pr = 1;
        } else if (capBad(L.trim(), R.trim(), mode, chars)) pr = CAP_BAD;
        else if (CAP_PUNCT.includes(a.slice(-1)) || capSp(a)) pr = 3;
        else if (g != null && g >= CAP_PAUSE) pr = 3;
        else if (capAsc(a) !== capAsc(b) && !capSp(b)) pr = 2;
        else if (capSw(R, mode === 'ja' ? CAP_JA_START : CAP_START)) pr = 2;
        else if ((mode === 'ja' ? CAP_JA_PART + '\u3066\u306d' : CAP_END).includes(a.slice(-1))) pr = 1;
        else pr = 0;
        const sc = pr - 2.0 * Math.abs(acc - target) / target;
        if (!loose || sc > loose[0] + 1e-9) loose = [sc, i];
        if (tot - acc <= (n - 1) * maxU + 1e-9 && (!best || sc > best[0] + 1e-9)) best = [sc, i];
      }
      if (loose && (!best || loose[0] - 0.5 > best[0] + 1e-9)) best = loose;
      if (!best) { res.push([base, base + toks.length]); break; }
      const i = best[1]; res.push([base, base + i]); toks = toks.slice(i); base += i;
      while (toks.length && capSp(toks[0])) { toks = toks.slice(1); base++; }
    }
    return res;
  }
  const capShown = toks => [...capStrip(toks.join('')).replace(/\s/g, '')].length;
  function capPieces(toks, maxU, gaps) {   /* ＝ caption_style.split_idx：標點後強制斷（＜2 字併到前一段）→ 每段 capGroups */
    const ps = []; let s0 = 0; const mode = capMode(toks.join('')), brk = mode === 'en' ? CAP_BRK_EN : CAP_BRK;
    toks.forEach((t, i) => { const e = t.replace(/\s+$/, ''); if (e && brk.includes(e.slice(-1)) && i + 1 < toks.length && !(mode === 'en' && !(/\s$/.test(t) || /^\s/.test(toks[i + 1])))) { ps.push([s0, i + 1]); s0 = i + 1; } });
    if (s0 < toks.length) ps.push([s0, toks.length]);
    let k = 0;
    while (ps.length > 1 && k < ps.length) {
      if (capShown(toks.slice(ps[k][0], ps[k][1])) < 2) { if (k > 0) { ps[k - 1][1] = ps[k][1]; ps.splice(k, 1); k -= 1; } else { ps[1][0] = ps[0][0]; ps.splice(0, 1); } k = Math.max(k, 0); continue; }
      k += 1;
    }
    const res = []; for (const [a, b] of ps) for (const [x, y] of capGroups(toks.slice(a, b), maxU, gaps ? gaps.slice(a, b) : null, mode)) res.push([a + x, a + y]);
    return res;
  }
  function capSplit(text, maxU, words, gaps) {
    text = String(text || '').trim(); const toks = words && words.length ? words.filter(Boolean) : (text.match(CAP_TOK) || []);
    if (!(maxU > 0)) { const t = capStrip(text).trim(); return t ? [t] : []; }
    return capPieces(toks, maxU, gaps).map(([a, b]) => capStrip(toks.slice(a, b).join('')).trim()).filter(Boolean);
  }
  function capSplitTimed(text, t0, t1, maxU) {
    const ps = capSplit(text, maxU); if (ps.length <= 1) return [{ text: ps[0] || capStrip(text).trim(), t0, t1 }];
    const us = ps.map(p => Math.max(0.5, capUnits(p))), tot = us.reduce((a, b) => a + b, 0); let cum = 0;
    return ps.map((p, k) => { const a = t0 + (t1 - t0) * cum / tot; cum += us[k]; const b = t0 + (t1 - t0) * cum / tot; return { text: p, t0: Math.round(a * 1000) / 1000, t1: Math.round(b * 1000) / 1000 }; });
  }
  /* 短片重新產生字幕時保留「隱藏」（= core/reel_asr.py carry_hide）：新句子有一半以上落在舊的隱藏範圍＝跟著隱藏；lost＝對不到任何新句子的舊隱藏句數 */
  function capCarryHide(old, neu, a, b) {
    const hid = (old || []).filter(c => c && c.hide === true && Math.min(+c.t1, b) - Math.max(+c.t0, a) > 1e-6), ov = (c, h) => Math.max(0, Math.min(+c.t1, +h.t1) - Math.max(+c.t0, +h.t0));
    const list = (neu || []).map(c => { const d = Object.assign({}, c); delete d.hide; if (hid.length && hid.reduce((s, h) => s + ov(d, h), 0) >= 0.5 * (d.t1 - d.t0) - 1e-6) d.hide = true; return d; });
    return { list, lost: hid.filter(h => !list.some(d => d.hide && ov(d, h) > 1e-6)).length };
  }
  /* reelcard：重新產生字幕時保留「轉成字卡」（= core/reel_asr.py carry_card）：新句子跟某句舊的已轉字卡句重疊最多、且超過自己長度一半＝接上同一張字卡；lost＝對不到的舊字卡 id（字卡留著變一般字卡） */
  function capCarryCard(old, neu, a, b) {
    const lk = (old || []).filter(c => c && typeof c.card === 'string' && c.card && Math.min(+c.t1, b) - Math.max(+c.t0, a) > 1e-6), ov = (c, h) => Math.max(0, Math.min(+c.t1, +h.t1) - Math.max(+c.t0, +h.t0));
    const list = (neu || []).map(c => { const d = Object.assign({}, c); delete d.card; delete d.card_dt; let best = null, bo = -1; for (const h of lk) { const v = ov(d, h); if (v > bo) { bo = v; best = h; } }
      if (best && bo > 1e-6 && bo >= 0.5 * (d.t1 - d.t0) - 1e-6) { d.card = best.card; if (best.card_dt) d.card_dt = best.card_dt; } return d; });
    const got = new Set(list.map(d => d.card)), lost = []; for (const h of lk) if (!got.has(h.card) && lost.indexOf(h.card) < 0) lost.push(h.card);
    return { list, lost };
  }
  function capDragStart(ev, o) {
    if (ev.button !== 0 || !o || !o.box) return null; const r = o.rect(); if (!r || !(r.width > 0)) return null; const B = o.box;
    const x0 = r.left + (B.cx - B.w / 2) * r.width - 6, x1 = r.left + (B.cx + B.w / 2) * r.width + 6, y0 = r.top + (B.cy - B.h / 2) * r.height - 6, y1 = r.top + (B.cy + B.h / 2) * r.height + 6;
    if (ev.clientX < x0 || ev.clientX > x1 || ev.clientY < y0 || ev.clientY > y1) return null;
    const S = o.safe || { x0: 0.05, y0: 0.05, x1: 0.95, y1: 0.95 }, cl = (v, a, b) => Math.max(a, Math.min(b, v));
    const d = { id: ev.pointerId, sx: ev.clientX, sy: ev.clientY, cx: B.cx, cy: B.cy, w: B.w, h: B.h, snapX: null, snapY: null, moved: false };
    const move = e => {
      if (e.pointerId != null && d.id != null && e.pointerId !== d.id) return; const R = o.rect() || r;
      const dx = e.clientX - d.sx, dy = e.clientY - d.sy; if (!d.moved && Math.hypot(dx, dy) < 3) return; d.moved = true;
      let cx = cl(B.cx + dx / R.width, B.w / 2, 1 - B.w / 2), cy = cl(B.cy + dy / R.height, B.h / 2, 1 - B.h / 2); d.snapX = d.snapY = null;
      if (!e.altKey) {
        const tx = 8 / R.width, ty = 8 / R.height;
        if (Math.abs(cx - 0.5) < tx) { cx = 0.5; d.snapX = 'center'; }
        if (Math.abs(cy - 0.5) < ty) { cy = 0.5; d.snapY = 'center'; }
        else if (Math.abs(cy + B.h / 2 - S.y1) < ty) { cy = S.y1 - B.h / 2; d.snapY = 'safeBot'; }
        else if (Math.abs(cy - B.h / 2 - S.y1) < ty) { cy = S.y1 + B.h / 2; d.snapY = 'safeOut'; }
        else if (Math.abs(cy - B.h / 2 - S.y0) < ty) { cy = S.y0 + B.h / 2; d.snapY = 'safeTop'; }
      }
      d.cx = cx; d.cy = cy; if (o.onMove) o.onMove(d);
    };
    const end = e => { if (e && e.pointerId != null && d.id != null && e.pointerId !== d.id) return; window.removeEventListener('pointermove', move, true); window.removeEventListener('pointerup', end, true); window.removeEventListener('pointercancel', end, true); d.cancel = e && e.type === 'pointercancel'; if (o.onEnd) o.onEnd(d); };
    window.addEventListener('pointermove', move, true); window.addEventListener('pointerup', end, true); window.addEventListener('pointercancel', end, true);
    ev.preventDefault(); ev.stopPropagation(); return d;
  }
  function capGuideAss(g) {
    const n = v => Math.round(v * 10) / 10, X = f => g.vx + f * g.w, Y = f => g.vy + f * g.h, out = [];
    const rect = (x, y, w, h, col, a) => out.push('{\\an7\\pos(0,0)\\bord0\\shad0\\1c&H' + col + '&\\1a&H' + a + '&\\p1}m ' + n(x) + ' ' + n(y) + ' l ' + n(x + w) + ' ' + n(y) + ' ' + n(x + w) + ' ' + n(y + h) + ' ' + n(x) + ' ' + n(y + h) + '{\\p0}');
    const W1 = '9A9A9A', HOT = '00A5FF', S = g.safe || { x0: 0.05, y0: 0.05, x1: 0.95, y1: 0.95 };
    const sx0 = X(S.x0), sy0 = Y(S.y0), sx1 = X(S.x1), sy1 = Y(S.y1), sw = 1, hotS = g.snapY === 'safeBot' || g.snapY === 'safeOut' || g.snapY === 'safeTop';
    rect(sx0, sy0, sx1 - sx0, sw, W1, '60'); rect(sx0, sy1 - sw, sx1 - sx0, hotS ? 2 : sw, hotS ? HOT : W1, hotS ? '00' : '60'); rect(sx0, sy0, sw, sy1 - sy0, W1, '60'); rect(sx1 - sw, sy0, sw, sy1 - sy0, W1, '60');
    rect(X(0.5) - 0.5, g.vy, g.snapX ? 2 : 1, g.h, g.snapX ? HOT : W1, g.snapX ? '00' : '80');
    rect(g.vx, Y(0.5) - 0.5, g.w, g.snapY === 'center' ? 2 : 1, g.snapY === 'center' ? HOT : W1, g.snapY === 'center' ? '00' : '80');
    if (g.box) { const b = g.box, bx = X(b.cx - b.w / 2), by = Y(b.cy - b.h / 2), bw = b.w * g.w, bh = b.h * g.h; rect(bx, by, bw, 2, HOT, '00'); rect(bx, by + bh - 2, bw, 2, HOT, '00'); rect(bx, by, 2, bh, HOT, '00'); rect(bx + bw - 2, by, 2, bh, HOT, '00'); }
    return out.join('\n');
  }

  /* ---------- kacha-38：立即提示（工具鈕）與修剪白話說明 ---------- */
  function instantTips(rootEl, sel) {
    if (!rootEl || rootEl._instTips) return; rootEl._instTips = true;
    let tipEl = null, timer = 0, cur = null;
    const hide = () => { clearTimeout(timer); timer = 0; if (tipEl) tipEl.style.display = 'none'; if (cur) { if (cur.dataset.tipText && !cur.getAttribute('title')) cur.setAttribute('title', cur.dataset.tipText); cur = null; } };
    const show = b => {
      const text = b.getAttribute('title') || b.dataset.tipText || b.getAttribute('aria-label') || ''; if (!text) return;
      b.dataset.tipText = text; b.removeAttribute('title'); cur = b;
      if (!tipEl) { tipEl = document.createElement('div'); tipEl.className = 'tl-instip'; tipEl.setAttribute('role', 'tooltip');
        tipEl.style.cssText = 'position:fixed;display:none;z-index:var(--z-tooltip);background:#000c;color:#fff;font:12px/1.4 var(--mono,Consolas,monospace);padding:4px 8px;border-radius:4px;pointer-events:none;white-space:nowrap;max-width:60vw'; document.body.appendChild(tipEl); }
      tipEl.textContent = text; tipEl.style.display = 'block'; const r = b.getBoundingClientRect(), w = tipEl.offsetWidth, h = tipEl.offsetHeight;
      placeFloating(tipEl, b, { prefer: 'right', gap: 8 });
    };
    rootEl.addEventListener('mouseover', e => { const b = e.target.closest && e.target.closest(sel); if (!b || !rootEl.contains(b) || b === cur) return; hide(); timer = setTimeout(() => show(b), 80); });
    rootEl.addEventListener('mouseout', e => { const b = e.target.closest && e.target.closest(sel); if (b && !(e.relatedTarget && b.contains(e.relatedTarget))) hide(); });
    rootEl.addEventListener('mousedown', hide, true);
  }
  /* #9-B（W11b，2026-11-17 作者）：時間軸頭左上角的拖邊緣模式鈕（兩版面共用）：顯示「直接拖」目前是調整接點還是剪除／加回，點一下＝等同 Tab；
     o.ripple()＝目前直接拖是否剪除／加回、o.toggle()＝切換（呼叫端的 Tab 函式）、o.key()＝Tab 的鍵名。狀態改了（Tab、系統設定）呼叫端要叫 btn.sync() */
  /* 字串表（W11b，作者 2026-11-17：介面文字集中在模組字串表，鍵＝用途；組句用 {佔位符}，1.0 前抽成單一語言檔） */
  const STR = {
    trimRipple: LC.t('shared.top.103'),                               /* 拖邊緣模式名（模式鈕提示），≤6 字 */
    trimRoll: LC.t('shared.top.104'),                                   /* 同上，≤6 字 */
    trimTip: LC.t('shared.top.105'),           /* 模式鈕 tooltip／aria-label；{mode}＝上兩個之一、{key}＝Tab 的鍵名 */
    meterLabel: LC.t('shared.top.106'),                                   /* 音量錶 aria-label，≤6 字 */
    layersTitle: LC.t('shared.top.107'),                       /* 說明面板的折疊標題，≤10 字 */
    layersIntro: LC.t('shared.top.108'),   /* 一段說明，≤60 字 */
    layersRows: [['L10', LC.t('shared.top.109'), LC.t('shared.top.110')], ['L9', LC.t('shared.top.111'), LC.t('shared.top.112')], ['L8', LC.t('shared.top.113'), LC.t('shared.top.114')], ['L7', LC.t('shared.top.115'), LC.t('shared.top.116')], ['L6', LC.t('shared.top.117'), LC.t('shared.top.118')], ['L5', LC.t('shared.top.119'), LC.t('shared.top.120')], ['L4', LC.t('shared.top.121'), LC.t('shared.top.122')], ['L3', LC.t('shared.top.123'), LC.t('shared.top.124')], ['L2', LC.t('shared.top.125'), LC.t('shared.top.126')], ['L1', LC.t('shared.top.127'), LC.t('shared.top.128')], ['L0', LC.t('shared.top.129'), LC.t('shared.top.130')]],   /* [層, 名稱, 例子]：由上往下，名稱≤5 字、例子≤14 字 */
    meterTip: LC.t('shared.top.131')          /* 音量錶 tooltip，一行 */
  };
  const fmt = (s, o) => String(s).replace(/\{(\w+)\}/g, (m, k) => (o && o[k] != null ? o[k] : m));   /* 字串表佔位符 {n} → 值 */
  const TRIM_ICON = { roll: '<svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M6 3v10M10 3v10M2.5 8h11M4 6.5 2.5 8 4 9.5M12 6.5l1.5 1.5L12 9.5"/></svg>',
    ripple: '<svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M7 3H4.5v10H7M4.5 8h9M12 6.5l1.5 1.5L12 9.5"/></svg>' };
  function trimModeBtn(o) {
    const b = document.createElement('button'); b.type = 'button'; b.className = 'trimmode';
    const sync = () => { const r = !!o.ripple(); b.innerHTML = TRIM_ICON[r ? 'ripple' : 'roll']; b.dataset.mode = r ? 'ripple' : 'roll'; const t = fmt(STR.trimTip, { mode: r ? STR.trimRipple : STR.trimRoll, key: (o.key && o.key()) || 'Tab' }); b.title = t; b.setAttribute('aria-label', t); };
    b.addEventListener('mousedown', ev => ev.stopPropagation()); b.onclick = ev => { ev.stopPropagation(); o.toggle(); sync(); };
    b.sync = sync; sync(); return b;
  }
  /* 音量錶（W11b，2026-11-17 作者）：時間軸右側雙聲道 L／R，綠＝正常、黃＝偏大、紅＝爆音，不顯示 dB 刻度；紅色峰值停 1.5 秒。兩版面共用。
     訊號＝mpv 實際送到喇叭的混音：main.js 在 mpv 的 af 尾端掛 @kmeter（lavfi astats，每個音訊框一筆 Peak_level），觀察 af-metadata/kmeter（走 IPC 事件，mpv 核心不等），
     再乘上 mpv 的 volume／mute（主音量、靜音、短片的整支增益都在 volume 上）。頁面把 mpv:prop 全丟給 m.prop(name, v)；暫停或 250ms 沒新資料就往下掉。 */
  const METER = { floor: -48, yellow: -12, red: -3, clip: -1, hold: 1500, fall: 30 };   /* dB；fall＝每秒往下掉幾 dB */
  function levelMeter() {
    const el = document.createElement('div'); el.className = 'lvmeter'; el.setAttribute('role', 'img'); el.setAttribute('aria-label', STR.meterLabel); el.title = STR.meterTip;
    const ch = [0, 1].map(() => { const c = document.createElement('div'); c.className = 'ch'; const f = document.createElement('i'); f.className = 'fill'; const k = document.createElement('b'); k.className = 'clip'; c.append(f, k); el.append(c); return { f, k, tgt: -Infinity, db: -Infinity, holdT: 0 }; });
    let vol = 100, mute = false, paused = true, last = 0, raf = 0, prevT = 0, n = 0;
    const frac = db => (db <= METER.floor ? 0 : db >= 0 ? 1 : 1 - db / METER.floor);
    const paint = c => { const f = frac(c.db), r = ((1 - f) * 100).toFixed(1) + '%'; c.f.style.clipPath = el.classList.contains('h') ? 'inset(0 ' + r + ' 0 0)' : 'inset(' + r + ' 0 0 0)';   /* .h＝橫放（旁白面板），由左往右 */
    c.k.classList.toggle('on', performance.now() < c.holdT);
      const lv = c.db > 4 ? 'r' : c.db > 0 ? 'a' : ''; if (c.lv !== lv) { c.lv = lv; c.f.parentNode.dataset.lv = lv; } };   /* hardware 主題：整條 >0 dB 琥珀、>+4 dB 紅（只換屬性，顏色在 theme.css） */
    function tick(now) {
      raf = 0; const dt = prevT ? Math.min(0.1, (now - prevT) / 1000) : 0; prevT = now; const stale = paused || now - last > 250; let busy = false;
      for (const c of ch) { const tgt = stale ? -Infinity : c.tgt; c.db = tgt >= c.db ? tgt : Math.max(tgt, (isFinite(c.db) ? c.db : METER.floor) - METER.fall * dt); if (c.db <= METER.floor) c.db = -Infinity; paint(c); if (isFinite(c.db) || now < c.holdT) busy = true; }
      if (busy) raf = requestAnimationFrame(tick); else prevT = 0;
    }
    const kick = () => { if (!raf) raf = requestAnimationFrame(tick); };
    function feed(m) {
      n++; const g = mute || vol <= 0 ? -Infinity : 20 * Math.log10(vol / 100), now = performance.now(); last = now;
      const pk = k => { const v = parseFloat(m && m['lavfi.astats.' + k + '.Peak_level']); return isFinite(v) ? v : null; };
      const a = pk(1), b = pk(2); const L = a == null ? -Infinity : a + g, R = b == null ? L : b + g;   /* 單聲道：右邊跟左邊一樣 */
      [L, R].forEach((v, i) => { const c = ch[i]; c.tgt = v; if (v >= METER.clip) c.holdT = now + METER.hold; });
      kick();
    }
    function prop(name, v) {
      if (name === 'af-metadata/kmeter') feed(v); else if (name === 'volume' && typeof v === 'number') vol = v; else if (name === 'mute') mute = !!v; else if (name === 'pause') { paused = !!v; kick(); }
    }
    return { el, prop, feed, state: () => ({ n, db: ch.map(c => c.db), clip: ch.map(c => performance.now() < c.holdT), vol, mute, paused, fill: ch.map(c => c.f.style.clipPath) }) };
  }
  function trimHint(o) {
    o = o || {}; const mod = o.mod || 'Ctrl', RIP = LC.t('shared.trimHint.01'), ROLL = LC.t('shared.trimHint.02');
    if (!o.seam) return LC.t('shared.c.trimHint.01', { RIP: RIP + '' });   /* 故事頭尾的邊緣只有剪除／加回 */
    return o.ripple ? LC.t('shared.c.trimHint.02', { RIP: RIP + '', mod: mod + '', ROLL: ROLL + '' }) : LC.t('shared.c.trimHint.03', { ROLL: ROLL + '', mod: mod + '', RIP: RIP + '' });
  }

  /* ---------- 關鍵影格（kacha-56）：片段／字卡的 kf＝{ 屬性: [{t, v, ease}] }（t＝片段（字卡）內秒數，相對片段開頭、照時間軸秒數算，不乘速度；ease＝'inout'（預設，緩入緩出）或 'linear'，管「這個點到下一個點」）。
     沒有 kf 的屬性＝照原本靜態值（舊專案不變）。可掛關鍵影格的屬性表 PROPS 是唯一來源：之後要加別的數值屬性（例如 rot 旋轉）只要在這裡加一列，
     並在 get／set 補上該屬性怎麼讀寫靜態值；監視器（kfApply）與輸出（core/reel_render.py kf_expr）各自再接一次。Python 端公式要跟 evalKf 同一套（core/reel_render.py kf_eval）。 ---------- */
  /* 構圖縮放上限（單一來源）：變形框錨點、構圖滑桿、關鍵影格、構圖墊、成片輸出都用這個（原本 gz 8／其餘 4 不一致；t12q 代作者決定取 8，要改只改這裡） */
  const ZMAX = 8;
  const CV = () => (window.ReelOverlay && window.ReelOverlay.canvas ? window.ReelOverlay.canvas() : { w: 1080, h: 1920 });   /* H1：版面座標畫布（橫式 1920×1080）；沒載 overlay_gl 的頁面＝直式 */
  const KF_PROPS = {
    story: [
      { k: 'cx', name: LC.t('shared.top.132'), min: 0, max: 1, step: 0.001, get: c => ((c.crop || {}).cx != null ? c.crop.cx : 0.5), set: (c, v) => { c.crop = Object.assign({ cx: 0.5, cy: 0.5, zoom: 1 }, c.crop || {}, { cx: v }); } },
      { k: 'cy', name: LC.t('shared.top.133'), min: 0, max: 1, step: 0.001, get: c => ((c.crop || {}).cy != null ? c.crop.cy : 0.5), set: (c, v) => { c.crop = Object.assign({ cx: 0.5, cy: 0.5, zoom: 1 }, c.crop || {}, { cy: v }); } },
      { k: 'zoom', name: LC.t('shared.top.134'), min: 1, max: ZMAX, step: 0.01, get: c => ((c.crop || {}).zoom != null ? c.crop.zoom : 1), set: (c, v) => { c.crop = Object.assign({ cx: 0.5, cy: 0.5, zoom: 1 }, c.crop || {}, { zoom: v }); } },
      { k: 'rot', name: LC.t('shared.top.135'), min: -180, max: 180, step: 0.1, get: c => (+c.rot || 0), set: (c, v) => { if (Math.abs(v) >= 0.05) c.rot = v; else delete c.rot; } }
    ],
    card: [
      { k: 'x', name: LC.t('shared.top.136'), min: 0, get max() { return CV().w; }, step: 1, get: c => (c.x != null ? +c.x : CV().w / 2), set: (c, v) => { c.x = v; } },
      { k: 'y', name: LC.t('shared.top.137'), min: 0, get max() { return CV().h; }, step: 1, get: c => (c.y != null ? +c.y : Math.round(CV().h * 700 / 1920)), set: (c, v) => { c.y = v; } },
      { k: 'size', name: LC.t('shared.top.138'), min: 20, max: 300, step: 1, get: c => ((c.style || {}).size != null ? +c.style.size : 100), set: (c, v) => { c.style = Object.assign({}, c.style || {}, { size: v }); } },
      { k: 'opacity', name: LC.t('shared.top.139'), min: 0, max: 1, step: 0.01, get: c => (c.opacity != null ? +c.opacity : 1), set: (c, v) => { c.opacity = v; } },
      { k: 'rot', name: LC.t('shared.top.135'), min: -180, max: 180, step: 0.1, get: c => (+c.rot || 0), set: (c, v) => { if (Math.abs(v) >= 0.05) c.rot = v; else delete c.rot; } }
    ],
    /* alpha2：疊加片段（V2…）——值在 tf 裡（x／y＝錨點位置 0～1、w＝框寬占畫面寬、rot 度、opacity）；範圍＝core/reel_layers.KF_OV（旋轉關鍵影格可到 ±720 轉圈，拉桿只到 ±180） */
    ov: [
      { k: 'x', name: LC.t('shared.top.136'), min: -1, max: 2, step: 0.001, get: c => ovTf(c, 'x', 0.5), set: (c, v) => ovTfSet(c, 'x', v) },
      { k: 'y', name: LC.t('shared.top.137'), min: -1, max: 2, step: 0.001, get: c => ovTf(c, 'y', 0.5), set: (c, v) => ovTfSet(c, 'y', v) },
      { k: 'w', name: LC.t('reel.ov.insp.size'), min: 0.02, max: 4, step: 0.001, get: c => ovTf(c, 'w', 1), set: (c, v) => ovTfSet(c, 'w', v) },
      { k: 'rot', name: LC.t('shared.top.135'), min: -720, max: 720, step: 0.1, get: c => ovTf(c, 'rot', 0), set: (c, v) => ovTfSet(c, 'rot', v) },
      { k: 'opacity', name: LC.t('shared.top.139'), min: 0, max: 1, step: 0.01, get: c => ovTf(c, 'opacity', 1), set: (c, v) => ovTfSet(c, 'opacity', v) }
    ]
  };
  function ovTf(c, k, d) { const v = c && c.tf ? +c.tf[k] : NaN; return Number.isFinite(v) ? v : d; }
  function ovTfSet(c, k, v) { c.tf = Object.assign({}, c.tf || {}); c.tf[k] = v; }
  const kfProp = (kind, k) => (KF_PROPS[kind] || []).find(p => p.k === k) || null;
  const kfList = (o, k) => (o && o.kf && Array.isArray(o.kf[k]) ? o.kf[k] : []);
  const kfHas = (o, k) => kfList(o, k).length > 0;
  const kfAny = o => !!(o && o.kf && Object.keys(o.kf).some(k => kfHas(o, k)));
  /* 緩動（P2b）：linear 線性｜in 緩入（u²）｜out 緩出（u(2−u)）｜inout 緩入緩出（smoothstep，預設；沒寫或不認得的值都當 inout，舊檔相容）。
     Python（core/reel_text.py kf_eval／kf_expr）同一套公式，預覽與輸出同值 */
  const KF_EASES = ['linear', 'in', 'out', 'inout'];
  const kfEase = (e, u) => (e === 'linear' ? u : e === 'in' ? u * u : e === 'out' ? u * (2 - u) : u * u * (3 - 2 * u));
  function kfEval(list, t, fb) {   // 依緩動補間；t 在第一點之前＝第一點值、最後一點之後＝最後一點值
    if (!list || !list.length) return fb;
    if (t <= list[0].t) return +list[0].v; const n = list.length; if (t >= list[n - 1].t) return +list[n - 1].v;
    let i = 0; while (i < n - 2 && t >= list[i + 1].t) i++; const a = list[i], b = list[i + 1], d = b.t - a.t; if (!(d > 1e-9)) return +b.v;
    return +a.v + (+b.v - +a.v) * kfEase(a.ease, (t - a.t) / d);
  }
  const kfValue = (kind, o, k, t) => { const P = kfProp(kind, k); return P ? kfEval(kfList(o, k), t, P.get(o)) : null; };
  function kfUpsert(o, k, t, v, ease) {   // 在 t 加或更新一個點（0.04 秒內視為同一點）；就地改、保持依 t 排序
    if (!o.kf) o.kf = {}; if (!Array.isArray(o.kf[k])) o.kf[k] = []; const L = o.kf[k]; t = Math.round(Math.max(0, t) * 1000) / 1000; v = Math.round(v * 10000) / 10000;
    const i = L.findIndex(p => Math.abs(p.t - t) < 0.04); if (i >= 0) { L[i].v = v; if (ease) L[i].ease = ease; return i; }
    L.push({ t, v, ease: ease || 'inout' }); L.sort((x, y) => x.t - y.t); return L.findIndex(p => p.t === t);
  }
  function kfRemove(o, k, i) { const L = kfList(o, k); if (i < 0 || i >= L.length) return; L.splice(i, 1); if (!L.length) { delete o.kf[k]; if (!Object.keys(o.kf).length) delete o.kf; } }
  const kfNear = (o, k, t) => kfList(o, k).findIndex(p => Math.abs(p.t - t) < 0.04);
  const kfPrev = (o, k, t) => { const L = kfList(o, k); for (let i = L.length - 1; i >= 0; i--) if (L[i].t < t - 0.04) return L[i]; return null; };
  const kfNext = (o, k, t) => { const L = kfList(o, k); for (let i = 0; i < L.length; i++) if (L[i].t > t + 0.04) return L[i]; return null; };
  /* 調整數值時：該屬性已有關鍵影格 → 在 t 新增／更新關鍵影格（不動靜態值）；沒有 → 照舊改靜態值。回傳「走了關鍵影格」的屬性清單。vals＝{屬性: 值} */
  function kfSetProps(kind, o, vals, t) {
    const hit = []; for (const k in vals) { const P = kfProp(kind, k); if (!P || vals[k] == null) continue; if (kfHas(o, k)) { kfUpsert(o, k, t, Math.min(P.max, Math.max(P.min, +vals[k]))); hit.push(k); } else P.set(o, vals[k]); } return hit;
  }
  const kfCropAt = (c, t) => { const KFc = ['cx', 'cy', 'zoom']; if (!KFc.some(k => kfHas(c, k))) return c.crop; const o = Object.assign({ cx: 0.5, cy: 0.5, zoom: 1 }, c.crop || {}); for (const k of KFc) if (kfHas(c, k)) o[k] = kfValue('story', c, k, t); return o; };
  const kfCount = o => (o && o.kf ? Object.keys(o.kf).reduce((n, k) => n + kfList(o, k).length, 0) : 0);
  const KF = { PROPS: KF_PROPS, EASES: KF_EASES, ease: kfEase, count: kfCount, setProps: kfSetProps, cropAt: kfCropAt, prop: kfProp, list: kfList, has: kfHas, any: kfAny, eval: kfEval, value: kfValue, upsert: kfUpsert, remove: kfRemove, near: kfNear, prev: kfPrev, next: kfNext };

  /* ---------- 屬性列 propRow（P2b，uxspec 3-1／3-2；參考 CapCut 右側屬性面板）：兩個剪輯面板共用，樣式在 theme.css 的 .prr
     ｜標籤 64｜自畫拉桿 1fr｜可拖可打的數值框 64｜‹ ◆ ›｜↺ 24｜；拉桿就是原生 <input type=range data-k=…>（值＝存檔單位，舊程式的 input／change 事件照用），
     數值框顯示統一單位（%、px、°、×、dB、−100～+100），打字／拖曳／↑↓ 都是改拉桿的值再送 input（拖動中）＋change（放開）。
     o＝{ k: 拉桿 data-k, label, min, max, step, def: 預設（存檔單位，↺ 回到它）, zero: 雙向值的零點（從零點往兩邊填色、±2% 吸附；null＝單向）, snap: false＝不吸附零點（旋轉）,
          unit: 顯示單位, to(v)→顯示值, from(d)→存檔值, dstep: 顯示值一步, dp: 小數位, sign: 顯示正號, p: 關鍵影格屬性（null＝留空的 ◆ 欄）, aria,
          trk: 軌道漸層（CSS background，colui；列加 .trk＝畫漸層、不從零點填色、零點改小三角，樣式 theme.css）,
          lin: true＝拉桿位置照「顯示值」線性排（colui：對比存檔 0.7～1.5、預設 1，照存檔值排零點會停在 37.5%）。做法＝畫面上多一條顯示值的拉桿 .prr-w，
               存檔值那條（data-k，呼叫端與測試照舊讀寫它、收它的 input／change）藏起來（.prr-h）；.prr-w 動＝改存檔值那條再代送事件 } ---------- */
  const PR_SVG = d => '<svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">' + d + '</svg>';
  const PR_ICON = { kf: '<path class="kfd-f" d="M8 2.3L13.7 8 8 13.7 2.3 8z"/>', prev: '<path d="M9.5 4.5L6 8l3.5 3.5"/>', next: '<path d="M6.5 4.5L10 8l-3.5 3.5"/>', reset: '<path d="M3.2 8.6A4.9 4.9 0 1 0 4.6 4.4"/><path d="M4.4 1.9v2.7h2.7"/>', help: '<circle cx="8" cy="8" r="6.2"/><path d="M6.3 6.3a1.8 1.8 0 1 1 2.5 1.6c-.5.3-.8.6-.8 1.2v.4"/><path d="M8 11.6v.01"/>' };
  const EASE_INFO = { linear: [LC.t('shared.top.140'), '<path d="M2.5 13.5L13.5 2.5"/>'], in: [LC.t('shared.top.141'), '<path d="M2.5 13.5C9 13.5 12.5 9 13.5 2.5"/>'], out: [LC.t('shared.top.142'), '<path d="M2.5 13.5C3.5 7 7 2.5 13.5 2.5"/>'], inout: [LC.t('shared.top.143'), '<path d="M2.5 13.5C8.5 13.5 7.5 2.5 13.5 2.5"/>'] };
  const prEsc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
  const PR_DEFS = new WeakMap();   /* 列 → o（propBind 存） */
  function propRow(o) {
    const k = prEsc(o.k), lab = prEsc(o.label), u = prEsc(o.unit || '');
    const kf = o.p ? '<span class="prr-kf"><button type="button" class="prr-kb prr-kn" data-kf="prev" aria-label="' + LC.t('shared.x.kfPrevAria', { lab: lab }) + '" title="' + LC.t('reel.ov.kf.prev') + '">' + PR_SVG(PR_ICON.prev) + '</button>' +
      '<button type="button" class="prr-kb kfdi" data-kf="tog" aria-pressed="false" aria-label="' + LC.t('shared.x.kfTogAria', { lab: lab }) + '" title="' + LC.t('reel.ov.kf.add') + '">' + PR_SVG(PR_ICON.kf) + '</button>' +
      '<button type="button" class="prr-kb prr-kn" data-kf="next" aria-label="' + LC.t('shared.x.kfNextAria', { lab: lab }) + '" title="' + LC.t('reel.ov.kf.next') + '">' + PR_SVG(PR_ICON.next) + '</button></span>' : '<span class="prr-kf"></span>';
    const lin = !!(o.lin && o.to && o.from);
    return '<div class="prr' + (o.zero != null ? ' bi' : '') + (o.trk ? ' trk' : '') + '" data-pr="' + k + '"' + (o.p ? ' data-p="' + prEsc(o.p) + '"' : '') + (o.trk ? ' style="--trk:' + prEsc(o.trk) + '"' : '') + '><span class="prr-l" title="' + lab + '">' + lab + '</span>' +
      '<span class="prr-s"><input type="range" data-k="' + k + '" min="' + o.min + '" max="' + o.max + '" step="' + o.step + '"' + (lin ? ' class="prr-h" tabindex="-1" aria-hidden="true"' : ' aria-label="' + prEsc(o.aria || o.label) + '"') + '>' +
      (lin ? '<input type="range" class="prr-w" min="' + +o.to(o.min).toFixed(6) + '" max="' + +o.to(o.max).toFixed(6) + '" step="' + (o.dstep || 1) + '" aria-label="' + prEsc(o.aria || o.label) + '">' : '') + '</span>' +
      '<span class="prr-v"><input type="text" class="prr-n" data-pn="' + k + '" inputmode="decimal" autocomplete="off" spellcheck="false" aria-label="' + (u ? LC.t('shared.x.paren', { a: lab, b: u }) : lab) + '" title="' + LC.t('shared.x.dragTip', { alt: MAC ? '⌥' : 'Alt' }) + '"><span class="prr-u" aria-hidden="true">' + u + '</span></span>' +
      kf + '<button type="button" class="prr-r" data-prr="reset" aria-label="' + LC.t('shared.x.resetAria', { lab: lab }) + '" title="' + LC.t('shared.x.resetTip', { lab: lab }) + '">' + PR_SVG(PR_ICON.reset) + '</button></div>';
  }
  /* 小節標題＋「全部重設」↺：data-prall＝這一節的名稱（呼叫端自己接 click） */
  const propHead = (title, key) => '<div class="prh"><span>' + prEsc(title) + '</span><button type="button" class="prr-r" data-prall="' + prEsc(key) + '" aria-label="' + LC.t('shared.x.resetAllAria', { title: prEsc(title) }) + '" title="' + LC.t('shared.x.resetAllTip', { title: prEsc(title) }) + '">' + PR_SVG(PR_ICON.reset) + '</button></div>';
  const prRange = row => row.querySelector('input[type=range]'), prNum = row => row.querySelector('.prr-n');
  /* 範圍與一步一律讀拉桿本身（呼叫端可在 fill 時改 min／max，例如構圖位置的可移範圍隨縮放變） */
  const prLim = row => { const r = prRange(row); return { min: +r.min, max: +r.max, step: +r.step || 1 }; };
  const prClamp = (row, v) => { const L = prLim(row); return Math.min(L.max, Math.max(L.min, v)); };
  const prRound = (row, v) => { const L = prLim(row), r = Math.round((v - L.min) / L.step) * L.step + L.min; return +prClamp(row, r).toFixed(6); };
  const prDisp = (o, v) => { const d = o.to ? o.to(v) : v, dp = o.dp || 0; let s = (Math.round(d * Math.pow(10, dp)) / Math.pow(10, dp)).toFixed(dp); if (/^-0(\.0+)?$/.test(s)) s = s.slice(1); return (o.sign && +s > 0 ? '+' : '') + s; };
  const prParse = (o, s) => { const d = parseFloat(String(s).replace(/[−–]/g, '-').replace(/[^\d.+-]/g, '')); return isFinite(d) ? (o.from ? o.from(d) : d) : NaN; };
  function prPaint(row, o) {   /* 拉桿填色（--a～--b，0～1）、零點刻度（--z）、數值框文字、↺ 顯示與否 */
    const r = prRange(row), n = prNum(row), v = +r.value, L = prLim(row), w = row.querySelector('.prr-w'), T = w ? o.to : x => x, lo = T(L.min), span = (T(L.max) - lo) || 1, f = x => Math.min(1, Math.max(0, (T(x) - lo) / span));
    if (w) { const d = +o.to(v).toFixed(6); if (Math.abs(+w.value - d) > (+w.step || 1) * 0.51) w.value = d; w.disabled = r.disabled; }   /* lin：畫面那條跟著存檔值（差不到一步不寫回，拖的時候不抖） */
    if (o.zero != null) { const z = f(o.zero), a = f(v); row.style.setProperty('--a', Math.min(z, a)); row.style.setProperty('--b', Math.max(z, a)); row.style.setProperty('--z', z); }
    else { row.style.setProperty('--a', 0); row.style.setProperty('--b', f(v)); }
    if (n && document.activeElement !== n) n.value = prDisp(o, v);
    if (o.unit === 'dB') { const d = o.to ? o.to(v) : v; row.dataset.lv = d > 4 ? 'r' : d > 0 ? 'a' : ''; }   /* hardware 主題：音量列 >0 dB 琥珀、>+4 dB 紅 */
    const rb = row.querySelector('[data-prr="reset"]'); if (rb) rb.classList.toggle('off', o.def == null || r.disabled || Math.abs(v - +o.def) < L.step / 2);
    if (n) n.disabled = r.disabled; row.classList.toggle('dis', !!r.disabled);
  }
  /* 設值（程式碼呼叫）＝改拉桿並送 input（拖動中）或 input＋change（放開／打字） */
  function prSend(row, o, v, done) { const r = prRange(row); v = prRound(row, v); if (r.disabled) return; const same = +r.value === v; r.value = v; prPaint(row, o); if (!same || !done) r.dispatchEvent(new Event('input', { bubbles: true })); if (done) r.dispatchEvent(new Event('change', { bubbles: true })); }
  function propBind(row, o) {
    if (!row || PR_DEFS.has(row)) return; PR_DEFS.set(row, o); const r = prRange(row), n = prNum(row);
    /* 雙向值：拖到零點 ±2% 吸住（capture：比呼叫端的 input 監聽先跑，送出去的就是吸住後的值） */
    row.addEventListener('input', e => { if (e.target !== r) return; if (o.zero != null && o.snap !== false && Math.abs(+r.value - o.zero) <= (+r.max - +r.min) * 0.02) r.value = o.zero; prPaint(row, o); }, true);
    r.addEventListener('dblclick', () => { if (o.def != null) prSend(row, o, +o.def, true); });   /* 雙擊拉桿＝重設（保留舊行為） */
    const w = row.querySelector('.prr-w');
    if (w) {   /* lin：畫面那條動＝換成存檔值寫到 data-k 那條，再由它送 input／change（零點吸附、呼叫端監聽都照舊走它） */
      w.addEventListener('input', e => { e.stopPropagation(); r.value = prRound(row, o.from(+w.value)); r.dispatchEvent(new Event('input', { bubbles: true })); });
      w.addEventListener('change', e => { e.stopPropagation(); r.dispatchEvent(new Event('change', { bubbles: true })); });
      w.addEventListener('dblclick', () => { if (o.def != null) prSend(row, o, +o.def, true); });
    }
    row.querySelector('[data-prr="reset"]').addEventListener('click', () => { if (o.def != null) prSend(row, o, +o.def, true); });
    if (!n) return;
    let drag = null;
    n.addEventListener('pointerdown', e => {   /* 數值框：左右拖＝微調（1px＝一步、Shift ×10、Alt ×0.1）；沒拖動＝點一下進入輸入 */
      if (e.button !== 0 || document.activeElement === n || n.disabled) return; e.preventDefault();
      drag = { id: e.pointerId, x: e.clientX, d: o.to ? o.to(+r.value) : +r.value, moved: false }; try { n.setPointerCapture(e.pointerId); } catch (_) {}
    });
    n.addEventListener('pointermove', e => {
      if (!drag || e.pointerId !== drag.id) return; const dx = e.clientX - drag.x; if (!drag.moved && Math.abs(dx) < 3) return;
      if (!drag.moved) { drag.moved = true; row.classList.add('drag'); } drag.x = e.clientX;
      drag.d += dx * (o.dstep || 1) * (e.shiftKey ? 10 : e.altKey ? 0.1 : 1); const v = prClamp(row, o.from ? o.from(drag.d) : drag.d); drag.d = o.to ? o.to(v) : v; prSend(row, o, v, false);
    });
    const end = e => { if (!drag || (e && e.pointerId !== drag.id)) return; const d = drag; drag = null; row.classList.remove('drag'); try { n.releasePointerCapture(d.id); } catch (_) {}
      if (d.moved) r.dispatchEvent(new Event('change', { bubbles: true })); else { n.focus(); n.select(); } };
    n.addEventListener('pointerup', end); n.addEventListener('pointercancel', end); n.addEventListener('lostpointercapture', end);
    n.addEventListener('keydown', e => {
      e.stopPropagation();   /* 打字時不觸發外框快捷鍵（空白鍵播放、S 分割…） */
      if (e.key === 'Enter') { e.preventDefault(); const v = prParse(o, n.value); if (isFinite(v)) prSend(row, o, prClamp(row, v), true); n.value = prDisp(o, +r.value); n.select(); }
      else if (e.key === 'Escape') { e.preventDefault(); n.value = prDisp(o, +r.value); n.blur(); }
      else if (e.key === 'ArrowUp' || e.key === 'ArrowDown') { e.preventDefault(); const d0 = prParse(o, n.value), cur = isFinite(d0) ? (o.to ? o.to(d0) : d0) : (o.to ? o.to(+r.value) : +r.value);
        const d = cur + (e.key === 'ArrowUp' ? 1 : -1) * (o.dstep || 1) * (e.shiftKey ? 10 : e.altKey ? 0.1 : 1); prSend(row, o, prClamp(row, o.from ? o.from(d) : d), true); n.value = prDisp(o, +r.value); n.select(); }
    });
    n.addEventListener('change', () => { const v = prParse(o, n.value); if (isFinite(v) && Math.abs(prRound(row, v) - +r.value) > 1e-9) prSend(row, o, prClamp(row, v), true); n.value = prDisp(o, +r.value); });
    n.addEventListener('blur', () => { n.value = prDisp(o, +r.value); });
    prPaint(row, o);
  }
  /* 依拉桿目前的值重畫（呼叫端 fill 之後呼叫）；root 裡所有綁過的列 */
  function propSync(rootEl) { if (!rootEl) return; rootEl.querySelectorAll('.prr').forEach(row => { const o = PR_DEFS.get(row); if (o) prPaint(row, o); }); }
  /* ◆ 三種狀態（CapCut）：0＝這個屬性沒有關鍵影格（空心淡）｜1＝有，但播放頭不在點上（空心＋數值框 accent＝內插值）｜2＝播放頭在關鍵影格上（實心 accent） */
  function propKf(row, st) {
    const b = row && row.querySelector('[data-kf="tog"]'); if (!b) return; const s = st.on ? 2 : st.n ? 1 : 0;
    row.classList.toggle('kf1', s === 1); row.classList.toggle('kf2', s === 2); row.classList.toggle('kfa', s > 0);
    b.setAttribute('aria-pressed', String(s === 2)); b.title = s === 2 ? LC.t('shared.propKf.01') : LC.t('shared.c.propKf.02', { v: (s ? LC.t('shared.c.propKf.01', { n: st.n + '' }) : '') + '' });
    const pv = row.querySelector('[data-kf="prev"]'), nx = row.querySelector('[data-kf="next"]'); if (pv) pv.disabled = !st.prev; if (nx) nx.disabled = !st.next;
  }
  /* 緩動選單（面板 ◆ 右鍵、時間軸 ◆ 右鍵共用）：每項前面一個 16px 小曲線；cur＝目前的緩動；onPick(ease) */
  const easeItems = (cur, onPick) => KF_EASES.map(e => ({ label: EASE_INFO[e][0], act: 'ease-' + e, icon: PR_SVG(EASE_INFO[e][1]), checked: (cur || 'inout') === e, run: () => onPick(e) }));
  let easeEl = null;
  function easeMenu(x, y, cur, onPick, head) {
    if (!easeEl) { easeEl = document.createElement('div'); easeEl.className = 'ctx easemenu'; easeEl.setAttribute('role', 'menu'); easeEl.hidden = true; document.body.appendChild(easeEl);
      const close = () => { easeEl.hidden = true; document.removeEventListener('mousedown', out, true); }, out = ev => { if (!easeEl.contains(ev.target)) close(); };
      easeEl._close = close; easeEl._out = out;
      easeEl.addEventListener('keydown', ev => { const bs = [...easeEl.querySelectorAll('button:not(:disabled)')], i = bs.indexOf(document.activeElement);
        if (ev.key === 'Escape') { ev.preventDefault(); close(); if (easeEl._back) easeEl._back.focus(); } else if (ev.key === 'ArrowDown' || ev.key === 'ArrowUp') { ev.preventDefault(); const nb = bs[(i + (ev.key === 'ArrowDown' ? 1 : -1) + bs.length) % bs.length]; if (nb) nb.focus(); } ev.stopPropagation(); }); }
    easeEl._back = document.activeElement;
    menuItems(easeEl, (head ? [{ head }] : []).concat(easeItems(cur, onPick)), easeEl._close);
    easeEl.style.position = 'fixed'; placeMenu(easeEl, x, y); document.addEventListener('mousedown', easeEl._out, true);
    const f = easeEl.querySelector('[aria-checked="true"]') || easeEl.querySelector('button'); if (f) f.focus();
    return easeEl;
  }
  const PROP = { row: propRow, head: propHead, bind: propBind, sync: propSync, kf: propKf, send: (row, v, done) => { const o = PR_DEFS.get(row); if (o) prSend(row, o, v, done !== false); }, def: row => PR_DEFS.get(row) || null, disp: prDisp, parse: prParse, svg: PR_SVG, ICON: PR_ICON, EASE: EASE_INFO, easeItems, easeMenu };
  /* ---------- 組織稿逐行編輯（W6 list #6：訪談逐字稿「改字」preview.html cueEd 跟短片字幕面板共用同一套按鍵）：一行一個 contenteditable（ed._o＝原字）。
     Enter＝在游標處斷開（o.split(ed, 游標)；沒給＝跳下一行）、行首 Backspace（沒改字）＝跟上一行合併（o.join）、Shift／Ctrl／⌘+Enter＝存並跳下一行、
     ↑↓＝上下行（這行只有一列時）、Esc＝取消改字（o.cancel）。o.all()＝目前所有行（依序）。回傳 true＝處理掉了 ---------- */
  function edCaret(ed) { const s = getSelection(); if (!s || !s.rangeCount || !ed.contains(s.anchorNode)) return null; const r = s.getRangeAt(0); if (!r.collapsed) return null; const p = document.createRange(); p.selectNodeContents(ed); p.setEnd(r.startContainer, r.startOffset); return p.toString().length; }
  function edPut(ed, off, noScroll) { ed.focus({ preventScroll: !!noScroll }); const tn = ed.firstChild, rg = document.createRange(); if (tn) rg.setStart(tn, Math.min(off, tn.length)); else rg.setStart(ed, 0); rg.collapse(true); const sl = getSelection(); sl.removeAllRanges(); sl.addRange(rg); }
  function edOneRow(ed) { const rg = document.createRange(); rg.selectNodeContents(ed); return new Set([...rg.getClientRects()].filter(q => q.width > 0).map(q => Math.round(q.top))).size <= 1; }
  function lineEdKey(ev, ed, o) {
    if (ev.key === 'Enter' && !ev.isComposing) { ev.preventDefault(); if (ev.shiftKey || ev.ctrlKey || ev.metaKey || !o.split) { const all = o.all(), nx = all[all.indexOf(ed) + 1]; ed.blur(); if (nx) nx.focus(); } else o.split(ed, edCaret(ed)); return true; }
    if (ev.key === 'Backspace' && !ev.isComposing && o.join && ed.textContent === ed._o && edCaret(ed) === 0) { ev.preventDefault(); o.join(ed); return true; }
    if ((ev.key === 'ArrowUp' || ev.key === 'ArrowDown') && !ev.shiftKey && !ev.isComposing && edOneRow(ed)) { const all = o.all(), nx = all[all.indexOf(ed) + (ev.key === 'ArrowUp' ? -1 : 1)], c = edCaret(ed); if (nx && c != null) { ev.preventDefault(); edPut(nx, c); return true; } }
    if (ev.key === 'Escape') { ev.preventDefault(); ed.textContent = ed._o; if (o.cancel) o.cancel(ed); ed.blur(); return true; }
    return false;
  }
  /* ---------- 變速曲線（W5 #20，CapCut 式）：跟 core/reel_text.py clean_curve／curve_v／curve_pieces／curve_speed 同一套公式（改一邊要改另一邊）----------
     curve＝{pts:[[u,v]…], preset}；u＝素材位置 0～1，v＝速度 0.1～10×；點之間在 log2(v) 上餘弦平滑；切 N＝32 段、每段取 M＝8 個中點算平均 1/v。
     片段 speed＝平均速度（跟 a、b 無關），所以時間軸長度照舊用 speed。預覽：pieces() 給逐段 [素材起, 素材迄, 輸出起, 輸出迄]（mpv 逐段改 speed 或 EDL 用） */
  const SPEEDCURVE = (() => {
    const V = [0.1, 10], N = 32, M = 8, MAXP = 10;
    const PRESETS = [['montage', LC.t('shared.top.144'), [[0, 0.6], [0.2, 3], [0.45, 0.4], [0.7, 3], [1, 0.8]]], ['hero', LC.t('shared.top.145'), [[0, 1], [0.38, 1.2], [0.52, 0.2], [0.66, 1.2], [1, 1]]],
      ['bullet', LC.t('shared.top.146'), [[0, 2.5], [0.35, 0.25], [0.65, 0.25], [1, 2.5]]], ['jump', LC.t('shared.top.147'), [[0, 1], [0.42, 1], [0.5, 6], [0.58, 1], [1, 1]]], ['flin', LC.t('shared.top.148'), [[0, 6], [0.3, 1], [1, 1]]], ['flout', LC.t('shared.top.149'), [[0, 1], [0.7, 1], [1, 6]]]];
    const r4 = x => Math.round(x * 1e4) / 1e4, r3 = x => Math.round(x * 1e3) / 1e3;
    function clean(c) {
      if (!c || !Array.isArray(c.pts)) return null; let pts = [];
      for (const p of c.pts) { const u = +(p && p[0]), v = +(p && p[1]); if (!isFinite(u) || !isFinite(v)) continue; pts.push([r4(Math.min(1, Math.max(0, u))), r3(Math.min(V[1], Math.max(V[0], v)))]); }
      pts.sort((a, b) => a[0] - b[0]); const out = []; for (const p of pts) { if (out.length && Math.abs(p[0] - out[out.length - 1][0]) < 1e-3) out[out.length - 1] = p; else out.push(p); }
      if (out.length < 2) return null; out[0][0] = 0; out[out.length - 1][0] = 1; const pp = out.length > MAXP ? out.slice(0, MAXP - 1).concat([out[out.length - 1]]) : out;
      const r = { pts: pp }; if (typeof c.preset === 'string' && c.preset) r.preset = c.preset.slice(0, 20); return r;
    }
    function v(pts, u) {
      if (u <= pts[0][0]) return pts[0][1];
      for (let i = 1; i < pts.length; i++) { const [u0, v0] = pts[i - 1], [u1, v1] = pts[i]; if (u <= u1) { const f = u1 <= u0 ? 0 : (u - u0) / (u1 - u0), w = (1 - Math.cos(Math.PI * f)) / 2; return Math.pow(2, Math.log2(v0) + (Math.log2(v1) - Math.log2(v0)) * w); } }
      return pts[pts.length - 1][1];
    }
    function pieces(c, a, b) { const pts = c.pts, L = b - a, out = []; let t = 0;
      for (let k = 0; k < N; k++) { const u0 = k / N, u1 = (k + 1) / N; let inv = 0; for (let j = 0; j < M; j++) inv += 1 / v(pts, u0 + (j + 0.5) / M * (u1 - u0)); inv /= M; const d = L * (u1 - u0) * inv; out.push([a + L * u0, a + L * u1, t, t + d]); t += d; }
      return out; }
    function speed(c) { const P = pieces(c, 0, 1); return 1 / P[P.length - 1][3]; }
    function src2out(c, a, b, s) { for (const [s0, s1, t0, t1] of pieces(c, a, b)) if (s <= s1 || s1 >= b - 1e-9) return s1 > s0 ? t0 + (Math.min(Math.max(s, s0), s1) - s0) / (s1 - s0) * (t1 - t0) : t0; return 0; }
    function out2src(c, a, b, t) { const P = pieces(c, a, b); for (const [s0, s1, t0, t1] of P) if (t <= t1) return t1 > t0 ? s0 + (Math.max(t, t0) - t0) / (t1 - t0) * (s1 - s0) : s0; return b; }
    return { V, N, M, PRESETS, clean, v, pieces, speed, src2out, out2src };
  })();

  /* famnav（2026-12-04 作者）：切子專案停在同一時間點。家族共用錄音機時間——每個成員把自己的時間軸列成片段 { t 時間軸起秒, d 長, r0, r1 錄音機秒, a, b 素材秒, speed, curve }，
     切走前把播放頭換成錄音機秒、到了目標再換回它的時間軸秒。沒有錄音機時間的片段（照片、片頭、廣告）不列。tests/test_famtime.js */
  const FAMT = (() => {
    const EPS = 0.05;   /* 秒：片段邊界吃影格格線的捨入 */
    const talk = pieces => (pieces || []).map(p => ({ t: p.tl_s, d: p.dur_s, r0: p.src_s, r1: p.src_s + p.dur_s, a: p.src_s, b: p.src_s + p.dur_s, speed: 1 }));
    function reel(layout, mediaOf) {   /* layout＝store.layoutOf(story)；media.rec_off／rec_ppm＝core/reel_data.rec_offsets */
      const out = [];
      for (const o of layout || []) { const c = o.c, m = mediaOf(c.media); if (!m || m.kind !== 'video' || m.rec_off == null || !(o.d > 0)) continue;
        const k = 1 + (m.rec_ppm || 0) * 1e-6, rec = s => (s - m.rec_off) / k;
        out.push({ t: o.t, d: o.d, r0: rec(c.in_s), r1: rec(c.out_s), a: c.in_s, b: c.out_s, speed: c.speed || 1, curve: c.curve || null }); }
      return out;
    }
    const srcAt = (s, dt) => s.curve ? SPEEDCURVE.out2src(s.curve, s.a, s.b, dt) : s.a + dt * s.speed;
    const outAt = (s, src) => s.curve ? SPEEDCURVE.src2out(s.curve, s.a, s.b, src) : (src - s.a) / s.speed;
    const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
    const recIn = (s, dt) => s.r0 + (srcAt(s, clamp(dt, 0, s.d)) - s.a) / (s.b - s.a || 1) * (s.r1 - s.r0);
    function toRec(segs, t) {   /* → { rec, exact }；exact=false＝播放頭在沒有錄音機時間的片段上，取時間軸上最近的邊界。整條都沒有＝null */
      let hit = null; for (const s of segs) if (t >= s.t - 1e-6 && t < s.t + s.d - 1e-6 && (!hit || s.t > hit.t)) hit = s;   /* 溶接重疊：算後面那段 */
      if (hit) return { rec: recIn(hit, t - hit.t), exact: true };
      let best = null; for (const s of segs) for (const [x, rec] of [[s.t, s.r0], [s.t + s.d, s.r1]]) { const g = Math.abs(t - x); if (!best || g < best.g) best = { g, rec }; }
      return best ? { rec: best.rec, exact: best.g <= EPS } : null;
    }
    function toTl(segs, rec, fps) {   /* → { t, exact }；exact=false＝這個成員沒用到這一刻，停在最接近的片段邊界（頭＝第一格、尾＝最後一格）。同一刻用了兩次（開頭預告）＝取後面那次 */
      const last = f => { let h = null; for (const s of segs) if (f(s) && (!h || s.t > h.t)) h = s; return h; };
      const hit = last(s => rec >= s.r0 - 1e-6 && rec < s.r1 - 1e-6) || last(s => rec >= s.r0 - EPS && rec <= s.r1 + EPS);
      const frame = 1 / (fps || 30), end = s => Math.max(s.t, s.t + s.d - frame);
      if (hit) { const src = hit.a + (rec - hit.r0) / (hit.r1 - hit.r0 || 1) * (hit.b - hit.a); return { t: clamp(hit.t + outAt(hit, clamp(src, hit.a, hit.b)), hit.t, end(hit)), exact: true }; }
      let best = null; for (const s of segs) for (const [r, t] of [[s.r0, s.t], [s.r1, end(s)]]) { const g = Math.abs(rec - r); if (!best || g < best.g) best = { g, t }; }
      return best ? { t: best.t, exact: false } : null;
    }
    return { EPS, talk, reel, toRec, toTl };
  })();

  /* vmulti（2026-12-04 作者）：正片影像多軌——每台攝影機一條影像軌，換機位＝這一段換成另一台在同一刻的畫面。
     cams＝core/reel_data.cam_tracks（順序＝訪談數字鍵順序＝V1、V2…；files＝素材 id，主檔＋續錄段）。換算同 reel_data.cam_switch（tests/test_vmulti 對拍）：
     錄音機秒＝(素材秒−rec_off)÷(1＋rec_ppm×1e-6)；入點、出點、這段字幕時間一起換＝主混音位置不變。構圖回置中，其他不動。 */
  const CAMS = (() => {
    const EDGE = 0.02;   /* 秒：另一台的畫面要蓋住整段（頭尾各容許約半格；同 reel_data.CAM_EDGE_S） */
    const r6 = v => Math.round(v * 1e6) / 1e6, r3 = v => Math.round(v * 1e3) / 1e3;
    const of = (cams, mid) => (cams || []).findIndex(c => c.files.includes(mid));
    function fit(clip, cams, mediaOf, to) {   /* 第 to 台蓋得住這段的那個檔 → { id, f（素材秒換算）, a, b } ；沒有＝null */
      const m = mediaOf(clip.media); if (!m || m.rec_off == null || !cams[to]) return null;
      const k0 = 1 + (m.rec_ppm || 0) * 1e-6;
      for (const id of cams[to].files) { const n = mediaOf(id); if (!n || n.rec_off == null) continue;
        const k1 = 1 + (n.rec_ppm || 0) * 1e-6, f = s => r6((s - m.rec_off) / k0 * k1 + n.rec_off), a = f(clip.in_s), b = f(clip.out_s);
        if (a < -EDGE || (n.dur && b > n.dur + EDGE)) continue;
        return { id, f, a, b, rel: n.rel }; }
      return null;
    }
    function sw(clip, cams, mediaOf, to) {   /* → { clip: 新片段 } 或 { why: same｜nocam｜curve｜none｜bad } */
      if (!(to >= 0 && to < (cams || []).length)) return { why: 'bad' };
      const cur = of(cams, clip.media), m = mediaOf(clip.media); if (cur < 0 || !m || m.rec_off == null) return { why: 'nocam' };
      if (cur === to) return { why: 'same' };
      if (clip.curve && clip.curve.pts) return { why: 'curve' };
      const h = fit(clip, cams, mediaOf, to); if (!h) return { why: 'none' };
      const c = JSON.parse(JSON.stringify(clip)), sh = Math.max(0, -h.a);   /* 頭差不到半格：夾到 0，長度不變 */
      c.media = h.id; c.in_s = r6(h.a + sh); c.out_s = r6(h.b + sh); c.crop = { cx: 0.5, cy: 0.5, zoom: 1 }; if (h.rel) c.source = h.rel;
      for (const q of c.captions_auto || []) { if (!q || typeof q !== 'object') continue; for (const k of ['t0', 't1']) if (q[k] != null) q[k] = r3(h.f(q[k]) + sh); if (Array.isArray(q.o)) q.o = q.o.map(x => r3(h.f(x) + sh)); }
      return { clip: c };
    }
    /* 這一段在各台有沒有畫面：[{ cur: 目前用這台, ok: 可以換過去 }]（時間軸畫備用塊、右鍵選單反灰用）；不是攝影機素材＝null */
    function avail(clip, cams, mediaOf) { const cur = of(cams, clip.media); if (cur < 0) return null; const cv = !!(clip.curve && clip.curve.pts); return cams.map((c, i) => ({ cur: i === cur, ok: i !== cur && !cv && !!fit(clip, cams, mediaOf, i) })); }
    return { EDGE, of, fit, switch: sw, avail };
  })();

  /* aud1 一鍵人聲優化（audio_fx）：核心＝core/reel_audio.py 的 FX_* 表與 fx_chain；這裡是同一張表同一個公式（監視器 mpv af／lavfi-complex 用），
     tests/test_audio_fx.py 把 375 種旋鈕組合逐字對拍（改表兩邊一起改）。物件＝{on:true, low, bright, dyn, nr}（四顆旋鈕整數格；跟預設相同的不存）。
     名稱集中一處：旋鈕名稱／格數標籤都在 locales（reel.fx.*），這裡只放數字。 */
  const AUDFX = (() => {
    const DEF = { low: 2, bright: 3, dyn: 2, nr: 1 }, MAX = { low: 4, bright: 4, dyn: 4, nr: 2 }, KEYS = ['low', 'bright', 'dyn', 'nr'];
    const HP = [110, 90, 90, 65, 60], LOWSH = ['-12', '-10', '-8', '-6', '-4'], BRIGHT = [2, 5.5, 9, 12.5, 15], NR = [null, ['10', '-50'], ['18', '-45']], NRHF = [0, 1, 2.5];
    const DYN = [['0.063096', '1.6', '1.7', 0, 0], ['0.050119', '2', '2.2', -0.5, -0.5], ['0.039811', '2.8', '3', -1, -1], ['0.031623', '3.5', '3.8', -1.5, -1.5], ['0.025119', '4.5', '5', -2, -2]];
    const LIMIT = '0.891251';
    /* 新每軌預設（作者 2026-12-09 選 A/B ⑥）＝reel_audio FX_FIRST／FX_BASE6：只在一軌第一次開人聲優化時寫進去；base:6＝旋鈕以 ⑥ 為基準（預設格 4 kHz 0、200 Hz −3、不加 12 kHz 去噪補償），舊專案沒有 base＝照原表 */
    const FIRST = { deess: 2, base: 6 }, BASE_LV = [6], BASE6 = { low: -3, high: 0, hf: 0 };
    const pyRound = x => { const r = Math.round(x); return Math.abs(x % 1) === 0.5 && r % 2 ? r - 1 : r; };   /* Python round()：.5 取偶數 */
    const g = v => { const r = pyRound(+v * 2) / 2; return Number.isInteger(r) ? String(r) : r.toFixed(1); };
    /* aud2 弧線 EQ（audio_fx.eq）：＝core/reel_audio.py 的 EQ_* 與 eq_clean／eq_chain（tests/test_audio_fx.py 對拍）。最多 6 段 {t,f,g,q,on}；
       t＝bell／ls／hs／hp／lp；排在壓縮之後、限幅之前（人聲優化關著＝EQ 單獨作用）。跟預設 6 段一樣＝不存。 */
    const EQ_TYPES = ['bell', 'ls', 'hs', 'hp', 'lp'], EQ_N = 6, EQ_F = [20, 20000], EQ_G = [-18, 18], EQ_Q = [0.1, 10];
    const EQ_DEF = [{ t: 'hp', f: 70, q: 0.71, on: false }, { t: 'ls', f: 150, g: 0, q: 0.71 }, { t: 'bell', f: 300, g: 0, q: 1 }, { t: 'bell', f: 630, g: 0, q: 1.4 }, { t: 'bell', f: 3000, g: 0, q: 1 }, { t: 'hs', f: 8000, g: 0, q: 0.71 }];
    const EQ_FILT = { bell: 'equalizer', ls: 'lowshelf', hs: 'highshelf', hp: 'highpass', lp: 'lowpass', tilt: 'tiltshelf', notch: 'equalizer' };
    /* W3：v:2 的修正 EQ／音色加段（eqBand(b, true)）才認：傾斜 tilt（tiltshelf；g＝高頻端、低頻端 −g，字串寫 g=-g）、凹口 notch（equalizer，g≤0）；增益下限 −30、Q 上限 30（＝reel_audio EQ_*2） */
    const EQ_TYPES2 = EQ_TYPES.concat(['tilt', 'notch']), EQ_G2 = [-30, 18], EQ_Q2 = [0.1, 30];
    const clampN = (v, a, b) => Math.min(b, Math.max(a, v));
    const num = (v, dp) => { let t = (+v).toFixed(dp); if (t.indexOf('.') >= 0) t = t.replace(/0+$/, '').replace(/\.$/, ''); return t === '-0' || t === '' ? '0' : t; };
    function eqBand(b, v2) {
      const TY = v2 ? EQ_TYPES2 : EQ_TYPES, G = v2 ? EQ_G2 : EQ_G, Q = v2 ? EQ_Q2 : EQ_Q;
      if (!b || typeof b !== 'object' || TY.indexOf(b.t) < 0 || b.f == null) return null;
      const f = +b.f, q = b.q == null ? 0.71 : +b.q, gg = +(b.g || 0); if (!isFinite(f) || !isFinite(q) || !isFinite(gg)) return null;
      const o = { t: b.t, f: clampN(pyRound(f), EQ_F[0], EQ_F[1]) };
      if (b.t !== 'hp' && b.t !== 'lp') o.g = clampN(pyRound(gg * 10) / 10, G[0], G[1]);
      if (b.t === 'notch') o.g = Math.min(0, o.g) + 0;
      o.q = clampN(pyRound(q * 100) / 100, Q[0], Q[1]); if (b.on === false) o.on = false; return o;
    }
    const EQ_DEF_N = JSON.stringify(EQ_DEF.map(eqBand));
    function eqClean(x) { if (!Array.isArray(x)) return null; const out = x.slice(0, EQ_N).map(eqBand).filter(Boolean); return !out.length || JSON.stringify(out) === EQ_DEF_N ? null : out; }
    const eqActive = o => o.on !== false && (o.t === 'hp' || o.t === 'lp' || Math.abs(o.g || 0) > 1e-9);
    function eqChain(eq, named) {
      const f = []; (eq || []).forEach((o, i) => { if (!eqActive(o)) return; const n = EQ_FILT[o.t] + (named ? '@q' + (i + 1) : '');
        f.push(o.t === 'hp' || o.t === 'lp' ? n + '=f=' + o.f + ':poles=2:t=q:w=' + num(o.q, 2) : n + '=f=' + o.f + ':t=q:w=' + num(o.q, 2) + ':g=' + num(o.t === 'tilt' ? -o.g : o.g, 1)); });
      return f.join(',');
    }
    /* 頻率響應（dB）：ffmpeg af_biquads 的雙二階係數（RBJ cookbook；width_type q）。o＝{t,f,g,q}，f＝Hz */
    function coef(o, sr) {
      const w0 = 2 * Math.PI * Math.min(o.f, sr * 0.499) / sr, c = Math.cos(w0), al = Math.sin(w0) / (2 * (o.q || 0.707)), A = Math.pow(10, (o.g || 0) / 40), sA = 2 * Math.sqrt(A) * al;
      switch (o.t) {
        case 'bell': case 'notch': return [1 + al * A, -2 * c, 1 - al * A, 1 + al / A, -2 * c, 1 - al / A];
        case 'tilt': { /* ffmpeg tiltshelf(g')＝lowshelf(2g') ÷ 10^(g'/20)，g'＝−g（實測對拍） */ const B = Math.pow(10, -(o.g || 0) / 20), sB = 2 * Math.sqrt(B) * al;
          return [((B + 1) - (B - 1) * c + sB), 2 * ((B - 1) - (B + 1) * c), ((B + 1) - (B - 1) * c - sB), (B + 1) + (B - 1) * c + sB, -2 * ((B - 1) + (B + 1) * c), (B + 1) + (B - 1) * c - sB]; }
        case 'ls': return [A * ((A + 1) - (A - 1) * c + sA), 2 * A * ((A - 1) - (A + 1) * c), A * ((A + 1) - (A - 1) * c - sA), (A + 1) + (A - 1) * c + sA, -2 * ((A - 1) + (A + 1) * c), (A + 1) + (A - 1) * c - sA];
        case 'hs': return [A * ((A + 1) + (A - 1) * c + sA), -2 * A * ((A - 1) + (A + 1) * c), A * ((A + 1) + (A - 1) * c - sA), (A + 1) - (A - 1) * c + sA, 2 * ((A - 1) - (A + 1) * c), (A + 1) - (A - 1) * c - sA];
        case 'hp': if (o.p === 1) { const a1 = -Math.exp(-w0); return [(1 - a1) / 2, -(1 - a1) / 2, 0, 1, a1, 0]; }   /* poles=1＝一階（低切 6／18 dB） */
          return [(1 + c) / 2, -(1 + c), (1 + c) / 2, 1 + al, -2 * c, 1 - al];
        case 'lp': return [(1 - c) / 2, 1 - c, (1 - c) / 2, 1 + al, -2 * c, 1 - al];
      } return [1, 0, 0, 1, 0, 0];
    }
    function bandDb(o, f, sr) {
      sr = sr || 48000; const k = coef(o, sr), w = 2 * Math.PI * f / sr, c1 = Math.cos(w), s1 = Math.sin(w), c2 = Math.cos(2 * w), s2 = Math.sin(2 * w);
      const nr = k[0] + k[1] * c1 + k[2] * c2, ni = -(k[1] * s1 + k[2] * s2), dr = k[3] + k[4] * c1 + k[5] * c2, di = -(k[4] * s1 + k[5] * s2);
      return 10 * Math.log10(Math.max(1e-30, (nr * nr + ni * ni) / (dr * dr + di * di)));
    }
    /* 低切（v:2 chain.hp）→ 畫曲線用的段（＝reel_audio C2_HP）：6＝一階、12＝Q 0.707、18＝一階＋Q 1、24＝Q 0.54＋Q 1.31 */
    const HP_Q = { 6: [0], 12: [0.707], 18: [0, 1], 24: [0.54, 1.31] };
    const hpBands = hp => !hp || !hp.on ? [] : (HP_Q[hp.slope] || HP_Q[12]).map(q => q ? { t: 'hp', f: hp.f, q } : { t: 'hp', f: hp.f, q: 0.707, p: 1 });
    const eqDb = (bands, f, sr) => (bands || []).reduce((s, o) => s + (o && eqActive(o) ? bandDb(o, f, sr) : 0), 0);
    /* 人聲優化旋鈕本身的固定等化（壓縮、去噪、限幅不算；EQ 抽屜畫成淡灰虛線） */
    function knobBands(x) {
      const c = clean(x); if (!c) return []; const k = Object.assign({}, DEF, c), d = DYN[k.dyn], t = fxV1toV2(c).chain, hb = t.tone.high.g, lb = t.tone.low.g, hf = t.nr.hf;   /* 低／高擱架、去噪補償照換算（base:6＝⑥ 基準） */
      const o = [{ t: 'hp', f: HP[k.low], q: 0.707 }]; if (lb) o.push({ t: 'ls', f: 200, g: lb, q: 0.5 });
      if (d[3]) o.push({ t: 'bell', f: 250, g: pyRound(d[3] * 2) / 2, q: 0.8 }); if (hb) o.push({ t: 'hs', f: 4000, g: pyRound(hb * 2) / 2, q: 0.5 }); if (hf) o.push({ t: 'hs', f: 12000, g: hf, q: 0.5 });
      return o;
    }
    /* 預設清單（作者語彙：清楚、不悶、去箱音、去低頻）：完整 6 段；名稱在 locales reel.eq.pre.<鍵> */
    const PS = m => EQ_DEF.map((b, i) => Object.assign({}, b, m[i] || {}));
    const EQ_PRESETS = { flat: PS({}), clear: PS({ 2: { g: -2 }, 4: { g: 3 }, 5: { g: 3 } }), bright: PS({ 1: { g: -1.5 }, 2: { g: -3, q: 1.2 }, 4: { g: 1.5 }, 5: { g: 4 } }),
      box: PS({ 2: { g: -2 }, 3: { g: -6, q: 3 } }), lowcut: PS({ 0: { f: 100, on: true }, 1: { g: -4 } }) };
    /* aud3 參考匹配／麥克風修正（audio_fx.match）：＝core/reel_audio.py 的 MT_*／MIC_PROFILES、mt_clean、mt_chain（tests/test_audio_fx.py 對拍）。
       排在壓縮與固定補償之後、使用者 EQ 之前；人聲優化關著＝單獨作用（同 eq）。ref＝firequalizer（晚 MT_LAG 秒、鏈裡切掉）；mic＝鐘形。 */
    const MT_G = [-12, 12], MT_AMT = [0, 150], MT_LAG = 0.05, MIC_PROFILES = { sm58_sm7b: [[922, -0.6, 1.42], [1263, 2.2, 2.47], [7981, 0.9, 3.0], [10787, -2.4, 3.0]] };
    const pyNum = v => typeof v === 'number' || (typeof v === 'string' && v.trim() !== '') ? +v : NaN;
    function mtClean(x) {
      if (!x || typeof x !== 'object' || (x.k !== 'ref' && x.k !== 'mic')) return null; const o = { k: x.k };
      if (x.k === 'mic') { if (!Object.prototype.hasOwnProperty.call(MIC_PROFILES, x.mic)) return null; o.mic = x.mic; }
      else {
        const pts = []; for (const p of Array.isArray(x.curve) ? x.curve.slice(0, 32) : []) { if (!p || typeof p !== 'object') continue; const f = pyNum(p[0]), gg = pyNum(p[1]); if (!isFinite(f) || !isFinite(gg)) continue;
          const fi = clampN(pyRound(f), EQ_F[0], EQ_F[1]); if (pts.length && fi <= pts[pts.length - 1][0]) continue; pts.push([fi, clampN(pyRound(gg * 10) / 10, MT_G[0], MT_G[1])]); }
        if (!pts.length) return null; o.curve = pts; if (x.same === true || x.same === false) o.same = x.same; if (typeof x.ref === 'string' && x.ref) o.ref = x.ref.slice(0, 1000);
      }
      let a = x.amt == null ? 100 : pyNum(x.amt); if (!isFinite(a)) a = 100; a = clampN(pyRound(a), MT_AMT[0], MT_AMT[1]); if (a !== 100) o.amt = a;
      return o;
    }
    const mtGain = (m, gg) => pyRound(gg * (m.amt == null ? 100 : m.amt) / 100 * 10) / 10;
    const mtLagged = m => !!m && m.k === 'ref' && (m.amt == null ? 100 : m.amt) > 0 && m.curve.some(p => Math.abs(mtGain(m, p[1])) > 1e-9);
    function mtChain(m) {
      if (!m || (m.amt != null && m.amt <= 0)) return '';
      if (m.k === 'mic') return MIC_PROFILES[m.mic].filter(b => Math.abs(mtGain(m, b[1])) > 1e-9).map(b => 'equalizer=f=' + b[0] + ':t=q:w=' + num(b[2], 2) + ':g=' + num(mtGain(m, b[1]), 1)).join(',');
      if (!mtLagged(m)) return '';
      return "firequalizer=gain_entry='" + m.curve.map(p => 'entry(' + p[0] + ',' + num(mtGain(m, p[1]), 1) + ')').join(';') + "':delay=" + MT_LAG + ',atrim=start=' + MT_LAG + ',asetpts=PTS-STARTPTS';
    }
    function clean(x) {
      if (!x || typeof x !== 'object' || x.on !== true) return null; const o = { on: true };
      for (const k of KEYS) { if (!(k in x)) continue; const r = x[k]; if (r == null || typeof r === 'object' || (typeof r === 'string' && r.trim() === '')) continue; let v = +r;   /* null／""／[]／{} 丟掉（Python float() 會丟例外 → 跳過；JS +null＝0 會不一致） */ if (!isFinite(v)) continue; v = Math.min(MAX[k], Math.max(0, pyRound(v))); if (v !== DEF[k]) o[k] = v; }
      const eq = eqClean(x.eq); if (eq) o.eq = eq;
      const mt = mtClean(x.match); if (mt) o.match = mt;
      if (DEESS_LV.includes(x.deess)) o.deess = x.deess; if (HUM_HZ.includes(x.hum)) o.hum = x.hum; if (DN_LV.includes(x.dn)) o.dn = x.dn; if (BASE_LV.includes(x.base)) o.base = x.base;   /* S1 聲音校正（跟 eq 一樣，人聲優化關著也作用）；dfn2：AI 降噪檔位（不進濾鏡鏈，只是存著） */
      return o;
    }
    /* S1：＝reel_audio.DEESS／hum_chain／deess_chain */
    const DEESS = [null, 'deesser=i=0.4:f=0.6', 'deesser=i=0.5:f=0.6'], DEESS_LV = [1, 2], HUM_HZ = [50, 60], DN_LV = [1, 2], CAL_INV = 'pan=mono|c0=-1*c0';
    const humChain = x => x && HUM_HZ.includes(x.hum) ? [1, 2, 3, 4].map(k => 'bandreject=f=' + x.hum * k + ':t=h:w=' + (k === 1 ? 2 : 3)).join(',') : '';
    const deessChain = x => x && DEESS_LV.includes(x.deess) ? DEESS[x.deess] : '';
    function store(x) {   /* 存檔用：開著＝clean；關著但旋鈕不是預設或有 EQ＝{on:false,…}；其餘＝null（刪欄位） */
      if (!x || typeof x !== 'object') return null; const c = clean(Object.assign({}, x, { on: true }));
      if (x.on === true) return c; return Object.keys(c).length > 1 ? Object.assign({}, c, { on: false }) : null;
    }
    const knobs = x => { const o = Object.assign({}, DEF, x || {}); delete o.eq; delete o.match; delete o.deess; delete o.hum; delete o.dn; delete o.base; return o; };   /* 缺的旋鈕補預設（只拿來讀、顯示） */
    function chainV1(x, named) {   /* 舊鏈（model 1 旋鈕格）＝reel_audio.fx_chain_v1：W2 起只當對拍參考，chain 一律走 fx2Chain（舊格式先換算，字串一字不差） */
      if (!x || typeof x !== 'object') return ''; const E = [mtChain(mtClean(x.match)), eqChain(eqClean(x.eq), named)].filter(Boolean).join(',');
      const c = clean(x), hm = humChain(x), de = deessChain(x); if (!c) return [hm, E, de].filter(Boolean).join(','); const k = Object.assign({}, DEF, c); delete k.on; delete k.eq;
      const f = ['highpass=f=' + HP[k.low] + ':poles=2']; if (hm) f.push(hm);
      if (NR[k.nr]) f.push('afftdn=nr=' + NR[k.nr][0] + ':nf=' + NR[k.nr][1] + ':tn=1,atrim=start=0.025,asetpts=PTS-STARTPTS');   /* afftdn 固定晚 25 ms → 馬上切掉（同 Python FX_LAG_CUT） */
      const d = DYN[k.dyn]; f.push('acompressor=threshold=' + d[0] + ':ratio=' + d[1] + ':attack=10:release=150:knee=4:makeup=' + d[2]);
      if (LOWSH[k.low]) f.push('lowshelf=f=200:g=' + LOWSH[k.low]);
      if (d[3]) f.push('equalizer=f=250:t=q:w=0.8:g=' + g(d[3]));
      const hb = BRIGHT[k.bright] + d[4]; if (hb) f.push('highshelf=f=4000:g=' + g(hb));
      if (NRHF[k.nr]) f.push('highshelf=f=12000:g=' + g(NRHF[k.nr]));
      if (E) f.push(E);
      if (de) f.push(de);
      f.push('alimiter=limit=' + LIMIT + ':level=false:latency=1');
      return f.join(',');
    }
    /* W2 新處理鏈（model 2：明確數值）：＝core/reel_audio.py 的 C2_*、fx2_clean／fx_v1_to_v2／fx2_chain／fx2_out（tests/test_audio_fx.py W2 段逐字對拍；改一邊兩邊一起改）。
       順序：工作音量 → 低切 → 嗡聲 → 降噪 → 修正 EQ → 壓縮 → 音色低／中／高 → 去噪高頻補償 → 匹配 → 音色加段 → 去齒音 → 上限。舊格式（沒有 v:2）先換算成 v:2。 */
    const C2_PRE_LUFS = [-30, -10], C2_HP_F = [20, 400], C2_HP_SLOPE = [6, 12, 18, 24], C2_EQ_N = 8, C2_MORE_N = 6, C2_TH = [-60, 0], C2_RATIO = [1, 20], C2_KNEE = [1, 8], C2_ATT = [0.01, 2000], C2_REL = [0.01, 9000],
      C2_MAKEUP = [0, 36], C2_TONE_G = [-18, 18], C2_CEIL = [-6, 0], C2_OUT_LUFS = [-30, -5], C2_NR_HF = [0, 6], C2_SHELF_Q = 0.5, TRACK_LUFS = -14, GAIN_RANGE = [-40, 20];
    const C2_HP = { 6: ['poles=1'], 12: ['poles=2'], 18: ['poles=1', 'poles=2:t=q:w=1'], 24: ['poles=2:t=q:w=0.54', 'poles=2:t=q:w=1.31'] };   /* 低切斜率（W3）＝reel_audio C2_HP */
    const C2_DEF = { pre: { on: false, lufs: -20 }, hp: { on: true, f: 90, slope: 12 }, nr: { fft: 1, dn: 0 }, eq: [],
      comp: { on: true, th: -28, ratio: 2.8, knee: 4, att: 10, rel: 150, makeup: 9.54 },
      tone: { low: { f: 200, g: -8, q: 0.5 }, mid: { f: 600, g: 0, q: 1 }, high: { f: 4000, g: 11.5, q: 0.5 }, more: [] }, match: null, deess: 0, out: { on: true, lufs: -14, ceil: -1 } };
    const isObj = v => !!v && typeof v === 'object' && !Array.isArray(v), getK = (o, k, d) => isObj(o) && Object.prototype.hasOwnProperty.call(o, k) ? o[k] : d;
    const subK = (o, k) => { const v = getK(o, k); return isObj(v) ? v : {}; }, inLv = (v, a) => typeof v === 'number' && a.includes(v);
    /* Python float()：數字、布林（True＝1）、數字字串；其餘＝NaN */
    const pyF = v => typeof v === 'number' ? v : typeof v === 'boolean' ? +v : typeof v === 'string' && /^\s*[+-]?(\d+\.?\d*|\.\d+)(e[+-]?\d+)?\s*$/i.test(v) ? parseFloat(v) : NaN;
    const clip2 = (v, r, d, k) => { v = pyF(v); if (!isFinite(v)) return d; v = clampN(v, r[0], r[1]); return k ? pyRound(v * k) / k : v; };
    const rnd = (v, n) => +v.toFixed(n);   /* Python round(v, n)（只用在舊表換算，不會碰到剛好 .5） */
    const fx2Tone = (b, d) => ({ f: clip2(getK(b, 'f', d.f), EQ_F, d.f, 1), g: clip2(getK(b, 'g', d.g), C2_TONE_G, d.g, 10), q: clip2(getK(b, 'q', d.q), EQ_Q, d.q, 100) });
    function fx2Clean(x) {   /* v:2 → 正規化（每一步補齊、超範圍夾住、不認得的丟掉）；不是 v:2＝null */
      if (!isObj(x) || x.v !== 2) return null; const c = subK(x, 'chain'), D = C2_DEF, pre = subK(c, 'pre'), hp = subK(c, 'hp'), nr = subK(c, 'nr'), cp = subK(c, 'comp'), tn = subK(c, 'tone'), out = subK(c, 'out');
      const mk = getK(cp, 'makeup', D.comp.makeup), bands = (a, n) => Array.isArray(a) ? a.slice(0, n).map(b => eqBand(b, true)).filter(Boolean) : [];
      const o = { pre: { on: getK(pre, 'on') === true, lufs: clip2(getK(pre, 'lufs', -20), C2_PRE_LUFS, -20, 10) },
        hp: { on: getK(hp, 'on', true) !== false, f: clip2(getK(hp, 'f', 90), C2_HP_F, 90, 1), slope: inLv(hp.slope, C2_HP_SLOPE) ? hp.slope : 12 },
        nr: { fft: inLv(nr.fft, [0, 1, 2]) ? nr.fft : D.nr.fft, dn: inLv(nr.dn, [0, 1, 2]) ? nr.dn : D.nr.dn },
        eq: bands(c.eq, C2_EQ_N),
        comp: { on: getK(cp, 'on', true) !== false, th: clip2(cp.th, C2_TH, D.comp.th, 10), ratio: clip2(cp.ratio, C2_RATIO, D.comp.ratio, 100), knee: clip2(cp.knee, C2_KNEE, D.comp.knee, 10),
          att: clip2(cp.att, C2_ATT, D.comp.att, 100), rel: clip2(cp.rel, C2_REL, D.comp.rel, 100), makeup: mk === 'auto' ? 'auto' : clip2(mk, C2_MAKEUP, D.comp.makeup, 100) },
        tone: { low: fx2Tone(subK(tn, 'low'), D.tone.low), mid: fx2Tone(subK(tn, 'mid'), D.tone.mid), high: fx2Tone(subK(tn, 'high'), D.tone.high), more: bands(tn.more, C2_MORE_N) },
        match: mtClean(c.match), deess: inLv(c.deess, DEESS_LV) ? c.deess : 0,
        out: { on: getK(out, 'on', true) !== false, lufs: clip2(getK(out, 'lufs', -14), C2_OUT_LUFS, -14, 10), ceil: clip2(getK(out, 'ceil', -1), C2_CEIL, -1, 10) } };
      o.nr.hf = Object.prototype.hasOwnProperty.call(nr, 'hf') && typeof nr.hf !== 'boolean' ? clip2(nr.hf, C2_NR_HF, NRHF[o.nr.fft], 10) : NRHF[o.nr.fft];   /* 去噪高頻補償 dB（沒給＝照降噪檔位）＝Python nr.hf */
      const r = { v: 2, chain: o }; if (inLv(x.hum, HUM_HZ)) r.hum = x.hum; return r;
    }
    function fxV1toV2(x) {   /* 舊旋鈕格 → 等效的 v:2（純函式）：低頻格＝低切＋200 Hz 低擱架；亮度＋動態補償＝4 kHz 高擱架；動態格＝壓縮那一列＋250 Hz 補償；舊 EQ＝音色加段 */
      x = isObj(x) ? x : {}; const c = clean(x), k = Object.assign({}, DEF); if (c) KEYS.forEach(a => { if (a in c) k[a] = c[a]; });
      const d = DYN[k.dyn], on = c !== null, b6 = on && c.base === 6;   /* 新每軌預設 ⑥：低／高擱架、去噪補償以 ⑥ 為基準（旋鈕格差照原表） */
      const lo = b6 ? +LOWSH[k.low] - +LOWSH[DEF.low] + BASE6.low : +LOWSH[k.low], hi = b6 ? BRIGHT[k.bright] + d[4] - (BRIGHT[DEF.bright] + DYN[DEF.dyn][4]) + BASE6.high : BRIGHT[k.bright] + d[4];
      return fx2Clean(Object.assign({ v: 2, chain: { pre: { on: false, lufs: -20 }, hp: { on, f: HP[k.low], slope: 12 }, nr: { fft: on ? k.nr : 0, dn: inLv(x.dn, DN_LV) ? x.dn : 0, hf: on ? (b6 ? BASE6.hf : NRHF[k.nr]) : 0 }, eq: [],
        comp: { on, th: rnd(20 * Math.log10(+d[0]), 1), ratio: +d[1], knee: 4, att: 10, rel: 150, makeup: rnd(20 * Math.log10(+d[2]), 2) },
        tone: { low: { f: 200, g: on ? lo : 0, q: C2_SHELF_Q }, mid: { f: 250, g: on ? d[3] : 0, q: 0.8 }, high: { f: 4000, g: on ? hi : 0, q: C2_SHELF_Q }, more: eqClean(x.eq) || [] },
        match: mtClean(x.match), deess: inLv(x.deess, DEESS_LV) ? x.deess : 0, out: { on, lufs: TRACK_LUFS, ceil: -1 } } }, inLv(x.hum, HUM_HZ) ? { hum: x.hum } : {}));
    }
    const fx2Of = x => isObj(x) && x.v === 2 ? fx2Clean(x) : fxV1toV2(x);
    const fx2Makeup = cp => cp.makeup !== 'auto' ? cp.makeup : pyRound(clampN(0.9 * (-12 - cp.th) * (1 - 1 / cp.ratio), C2_MAKEUP[0], C2_MAKEUP[1]) * 100) / 100;
    const lin6 = db => Math.pow(10, db / 20).toFixed(6);
    const shelf = (t, b) => t + '=f=' + b.f + ':' + (Math.abs(b.q - C2_SHELF_Q) < 1e-9 ? '' : 't=q:w=' + num(b.q, 2) + ':') + 'g=' + num(b.g, 1);
    function fx2Chain(x, named, preG) {   /* named＝音色加段帶名字 <濾鏡>@qN（監視器 af-command 用）；preG＝工作音量要補的 dB（沒量到＝不加） */
      const v = fx2Of(x), c = v.chain, f = [];
      if (c.pre.on && preG != null) { const pg = clampN(+preG, GAIN_RANGE[0], GAIN_RANGE[1]); f.push('volume=' + (Object.is(pg, -0) ? '-' : '') + pg.toFixed(3) + 'dB'); }
      if (c.hp.on) f.push(C2_HP[c.hp.slope].map(h => 'highpass=f=' + c.hp.f + ':' + h).join(','));
      const hm = humChain(v); if (hm) f.push(hm);
      const nr = c.nr.fft; if (NR[nr]) f.push('afftdn=nr=' + NR[nr][0] + ':nf=' + NR[nr][1] + ':tn=1,atrim=start=0.025,asetpts=PTS-STARTPTS');
      let e = eqChain(c.eq); if (e) f.push(e);
      const cp = c.comp; if (cp.on) f.push('acompressor=threshold=' + lin6(cp.th) + ':ratio=' + num(cp.ratio, 2) + ':attack=' + num(cp.att, 2) + ':release=' + num(cp.rel, 2) + ':knee=' + num(cp.knee, 1) + ':makeup=' + num(Math.pow(10, fx2Makeup(cp) / 20), 2));
      const t = c.tone;
      if (Math.abs(t.low.g) > 1e-9) f.push(shelf('lowshelf', t.low));
      if (Math.abs(t.mid.g) > 1e-9) f.push('equalizer=f=' + t.mid.f + ':t=q:w=' + num(t.mid.q, 2) + ':g=' + num(t.mid.g, 1));
      if (Math.abs(t.high.g) > 1e-9) f.push(shelf('highshelf', t.high));
      if (Math.abs(c.nr.hf) > 1e-9) f.push('highshelf=f=12000:g=' + num(c.nr.hf, 1));   /* 去噪高頻補償（nr.hf） */
      const m = mtChain(c.match); if (m) f.push(m);
      e = eqChain(t.more, named); if (e) f.push(e);
      if (c.deess) f.push(DEESS[c.deess]);
      if (c.out.on) f.push('alimiter=limit=' + lin6(c.out.ceil) + ':level=false:latency=1');
      return f.join(',');
    }
    const fx2Out = x => { const o = fx2Of(x).chain.out; return [o.lufs, lin6(o.ceil)]; };   /* 每軌響度目標與上限 alimiter limit 字串；舊格式＝[-14, LIMIT] */
    const chain = (x, named, preG) => !x || typeof x !== 'object' ? '' : fx2Chain(x, named, preG);   /* 輸出與監視器共用；W2 起一律走新鏈 */
    /* intaud2 訪談監視器即時聽處理後（audio.bus.mon）：＝core/reel_audio.py 的 talk_mon_graph（talk_pre／talk_track_f／talk_bus_f，跟 talk_export 同一套公式；tests/test_audio_fx.py 逐字對拍）。
       tracks＝[{id, env, ch, fx, g, mute}]（id／env＝mpv 音軌 id；env＝R9 gate 包絡音軌）；輸出 [ao] 立體聲兩邊相同 */
    const TALK_FMT = 'aresample=48000,aformat=sample_fmts=fltp:channel_layouts=mono', TALK_HP = 90, TALK_LIMIT = '0.851138';
    const TALK_COMP = [null, ['0.125', '2', '20', '250'], ['0.0794', '3', '15', '200']];
    const db3 = v => (+v).toFixed(3) + 'dB';
    /* 去噪／匹配 FIR 的延遲補償（＝reel_audio.mon_split）：輸出＝atrim＋PTS-STARTPTS（從 0 開始的檔才對）；mpv 每次 seek 重建圖會把時間戳歸零＝位置亂跳、seek 卡死
       → 監視器拿掉、回報延遲；amix 照樣本順序加 → 短的軌補 adelay 到一樣長，總線再一次往前挪 */
    const LAG_RE = /,?atrim=start=([0-9.]+),asetpts=PTS-STARTPTS/g;
    const monSplit = c => { let lag = 0; c.replace(LAG_RE, (_, x) => { lag += parseFloat(x); return ''; }); return [c.replace(LAG_RE, ''), lag]; };
    /* 短片監視器（reel/monitor.js）同一個問題：一條鏈→（鏈, 延遲秒）＝monSplit；單條串流（mpv af）＝拿掉延遲補償、尾巴時間戳往前挪 */
    const liveAf = c => { const [x, lag] = monSplit(c); return lag > 0 ? (x ? x + ',' : '') + 'asetpts=PTS-' + num(lag, 3) + '/TB' : x; };
    function monB(tracks, comp, lab) {   /* 「多軌」那一邊（talkMon 與 talkMonDual 共用）＝reel_audio._mon_b：回 [fc 到加總 [s] 為止, 延遲秒 L] */
      lab = lab || (i => '[aid' + i + ']'); const fc = [], tl = [], lags = [], body = [];
      tracks.forEach((t, i) => {
        fc.push(lab(t.id) + (t.ch != null ? 'pan=mono|c0=c' + (t.ch | 0) : 'aformat=channel_layouts=mono') + ',' + TALK_FMT + (t.inv ? ',' + CAL_INV : '') + '[r' + i + ']'); let cur = 'r' + i;
        if (t.env != null) { fc.push(lab(t.env) + TALK_FMT + '[e' + i + '];[' + cur + '][e' + i + ']amultiply[m' + i + ']'); cur = 'm' + i; }
        const c0 = chain(t.fx), sp = (c0 ? [c0] : []).concat(['volume=' + db3((+t.g || 0) + (+t.trim || 0)), 'alimiter=limit=' + fx2Out(t.fx)[1] + ':level=false:latency=1']).map(monSplit);
        lags.push(sp.reduce((s, x) => s + x[1], 0) - ((t.delay | 0) / 48000)); body.push([sp.map(x => x[0]).filter(Boolean), cur, t.mute]);
      });
      const L = Math.max(0, ...lags);
      body.forEach(([f, cur, mute], i) => { const n = Math.round((L - lags[i]) * 48000);
        f = f.concat(n > 0 ? ['adelay=delays=' + n + 'S:all=1'] : []).concat(mute ? ['volume=0'] : []);
        fc.push('[' + cur + ']' + f.join(',') + '[t' + i + ']'); tl.push('[t' + i + ']'); });
      fc.push(tl.length > 1 ? tl.join('') + 'amix=inputs=' + tl.length + ':normalize=0:duration=longest[s]' : tl[0] + 'anull[s]');
      return [fc, L];
    }
    /* W4 總線 v:2（明確數值）＝reel_audio 的 BUS2_DEF／bus2_clean／bus_v1_to_v2／bus_fx／bus2_f（tests/test_audio_fx.py W4 段逐字對拍）。
       低切 → 選配降噪（afftdn，預設關；延遲在監視器拿掉、併進總延遲）→ 壓縮數值 → 增益 → 上限（out.ceil＝真峰值，限幅放在 ceil − 0.4）。舊格式（沒有 v:2）＝下面 busF 的舊字串。 */
    const BUS_TP_PAD = 0.4, BUS2_DEF = { hp: { on: true, f: TALK_HP, slope: 12 }, nr: { fft: 0 }, comp: { on: true, th: -18.1, ratio: 2, knee: 6, att: 20, rel: 250, makeup: 0 }, out: { ceil: -1 } };
    function bus2Clean(x) {
      if (!isObj(x) || x.v !== 2) return null; const c = subK(x, 'chain'), D = BUS2_DEF, hp = subK(c, 'hp'), nr = subK(c, 'nr'), cp = subK(c, 'comp'), out = subK(c, 'out'), mk = getK(cp, 'makeup', D.comp.makeup);
      return { v: 2, chain: {
        hp: { on: getK(hp, 'on', true) !== false, f: clip2(getK(hp, 'f', D.hp.f), C2_HP_F, D.hp.f, 1), slope: inLv(hp.slope, C2_HP_SLOPE) ? hp.slope : 12 },
        nr: { fft: inLv(nr.fft, [0, 1, 2]) ? nr.fft : 0 },
        comp: { on: getK(cp, 'on', true) !== false, th: clip2(cp.th, C2_TH, D.comp.th, 10), ratio: clip2(cp.ratio, C2_RATIO, D.comp.ratio, 100), knee: clip2(cp.knee, C2_KNEE, D.comp.knee, 10),
          att: clip2(cp.att, C2_ATT, D.comp.att, 100), rel: clip2(cp.rel, C2_REL, D.comp.rel, 100), makeup: mk === 'auto' ? 'auto' : clip2(mk, C2_MAKEUP, D.comp.makeup, 100) },
        out: { ceil: clip2(getK(out, 'ceil', D.out.ceil), C2_CEIL, D.out.ceil, 10) } } };
    }
    function busV1toV2(comp) { let c = pyRound(pyF(comp)); c = isFinite(c) ? clampN(c, 0, 2) : 1; const k = TALK_COMP[c] || TALK_COMP[1];
      return bus2Clean({ v: 2, chain: { comp: { on: c > 0, th: 20 * Math.log10(+k[0]), ratio: +k[1], att: +k[2], rel: +k[3], knee: 6, makeup: 0 } } }); }
    /* talkMon／talkMonDual 的 comp：總線 v:2＝正規化物件；舊格式＝壓縮格整數（沒寫＝1；畫面存的 bus 已經 bus_clean 過） */
    const busFx = b => bus2Clean(b) || (isObj(b) && b.comp != null ? b.comp : 1);
    const compS = cp => 'acompressor=threshold=' + lin6(cp.th) + ':ratio=' + num(cp.ratio, 2) + ':attack=' + num(cp.att, 2) + ':release=' + num(cp.rel, 2) + ':knee=' + num(cp.knee, 1) + ':makeup=' + num(Math.pow(10, fx2Makeup(cp) / 20), 2);
    function bus2F(x, busG) { const c = (bus2Clean(x) || bus2Clean({ v: 2 })).chain, b = [];
      if (c.hp.on) b.push(C2_HP[c.hp.slope].map(h => 'highpass=f=' + c.hp.f + ':' + h).join(','));
      const nr = c.nr.fft; if (NR[nr]) b.push('afftdn=nr=' + NR[nr][0] + ':nf=' + NR[nr][1] + ':tn=1,atrim=start=0.025,asetpts=PTS-STARTPTS', 'highshelf=f=12000:g=' + g(NRHF[nr]));
      if (c.comp.on) b.push(compS(c.comp));
      b.push('volume=' + db3(busG || 0), 'aresample=192000', 'alimiter=limit=' + lin6(c.out.ceil - BUS_TP_PAD) + ':level=false:latency=1', 'aresample=48000'); return b; }
    const monBus = (comp, busG) => monSplit(busF(comp, busG).join(','));   /* ＝reel_audio._mon_bus */
    const busF = (comp, busG) => { if (isObj(comp)) return bus2F(comp, busG); const b = ['highpass=f=' + TALK_HP + ':poles=2']; const k = TALK_COMP[comp]; if (k) b.push('acompressor=threshold=' + k[0] + ':ratio=' + k[1] + ':attack=' + k[2] + ':release=' + k[3] + ':knee=6');
      b.push('volume=' + db3(busG || 0), 'aresample=192000', 'alimiter=limit=' + TALK_LIMIT + ':level=false:latency=1', 'aresample=48000'); return b; };
    function talkMon(tracks, busG, comp) {
      comp = comp == null ? 1 : comp; const [fc, L0] = monB(tracks, comp), [bs, bl] = monBus(comp, busG), L = L0 + bl;
      fc.push('[s]' + bs + ',' + (L > 0 ? 'asetpts=PTS-' + num(L, 6) + '/TB,' : '') + 'pan=stereo|c0=c0|c1=c0[ao]'); return fc.join(';');
    }
    /* S0 切換鈕（評估_多軌混音 §2.1 做法丙）：＝reel_audio.talk_mon_dual／talk_mon_sw／talk_mon_align。一張圖同時算 A（主混音：每條音軌 volume v 再 amix）與 B（多軌）→ 4 聲道 [ao]（0,1＝A；2,3＝B）；
       聽哪邊＝後面 mpv af @tms 的 pan 係數（talkMonSw；同標籤原地換，圖不重建、不 loadfile）。A 補 B 的延遲 L，合併後一起挪回，兩邊時間差 0。 */
    function talkMonDual(atracks, tracks, busG, comp) {
      comp = comp == null ? 1 : comp; const ids = new Set(tracks.map(t => t.id)), both = [...new Set(atracks.map(a => a.id).filter(i => ids.has(i)))].sort((x, y) => x - y), has = new Set(both);
      const fc = both.map(i => '[aid' + i + ']asplit=2[xa' + i + '][xb' + i + ']'); const [bf, L0] = monB(tracks, comp, i => has.has(i) ? '[xb' + i + ']' : '[aid' + i + ']'); fc.push(...bf);
      const [bs, bl] = monBus(comp, busG), L = L0 + bl, N = atracks.length, n = Math.round(L * 48000);
      fc.push('[s]' + bs + ',pan=stereo|c0=c0|c1=c0' + (n > 0 ? ',atrim=start_sample=' + n + ',asetpts=PTS-' + num(L, 6) + '/TB' : '') + ',aformat=sample_fmts=fltp:channel_layouts=stereo[bs]');
      atracks.forEach((a, i) => fc.push((has.has(a.id) ? '[xa' + a.id + ']' : '[aid' + a.id + ']') + (a.ch != null ? 'pan=stereo|c0=c' + (a.ch | 0) + '|c1=c' + (a.ch | 0) + ',' : '') + 'volume=' + (a.v ? 1 : 0) + '[a' + i + ']'));
      fc.push(N > 1 ? atracks.map((_, i) => '[a' + i + ']').join('') + 'amix=inputs=' + N + ':normalize=0:dropout_transition=0[aa]' : '[a0]anull[aa]');
      fc.push('[aa]aformat=sample_fmts=fltp:channel_layouts=stereo,aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[as]');
      fc.push('[as][bs]amerge=inputs=2,channelmap=map=0|1|2|3:channel_layout=quad[ao]'); return fc.join(';');
    }
    const swF = v => (+v).toFixed(5);
    function talkMonSw(side, aDb, bDb) { const ga = side === 'a' ? Math.pow(10, (+aDb || 0) / 20) : 0, gb = side === 'b' ? Math.pow(10, (+bDb || 0) / 20) : 0;
      return 'lavfi=[pan=stereo|c0=' + swF(ga) + '*c0+' + swF(gb) + '*c2|c1=' + swF(ga) + '*c1+' + swF(gb) + '*c3]'; }
    function talkMonAlign(aI, bI) { if (aI == null || bI == null) return [0, 0]; const d = pyRound((+bI - +aI) * 100) / 100; return d > 0 ? [0, -d] : [d, 0]; }
    /* 旁白存檔／量測請求共用的欄位表（reel_edit clean_voice 吃這份）；audio_fx 沒動過不帶欄位 */
    const voiceDoc = arr => arr.map(v => Object.assign({ id: v.id, file: v.file, start_s: v.start_s || 0, in_s: v.in_s || 0, out_s: v.out_s, gain_db: v.gain_db || 0, mute: !!v.mute }, v.audio_fx ? { audio_fx: v.audio_fx } : {}));
    return { DEF, MAX, KEYS, LIMIT, FIRST, clean, store, knobs, chain, voiceDoc, on: x => !!x && x.on === true, pyRound,
      EQ_TYPES, EQ_N, EQ_F, EQ_G, EQ_Q, EQ_DEF, EQ_FILT, EQ_PRESETS, eqBand, eqClean, eqActive, eqChain, eqDb, bandDb, hpBands, EQ_TYPES2, EQ_G2, EQ_Q2, C2_HP_SLOPE, knobBands, num,
      eqOf: x => eqClean(x && x.eq) || EQ_DEF.map(eqBand), MIC_PROFILES, MT_LAG, mtClean, mtChain, mtLagged, DEESS, humChain, deessChain, talkMon, talkMonDual, talkMonSw, talkMonAlign, monSplit, liveAf,
      C2_DEF, chainV1, fx2Clean, fxV1toV2, fx2Of, fx2Chain, fx2Out, BUS2_DEF, bus2Clean, busV1toV2, busFx, busF };   /* 顯示用：沒存＝預設 6 段 */
  })();

  /* hardware 主題（2026-11-20）：播控列音量滑桿（訪談 #vol／短片 .rm-vol）0～130％，100％＝0 dB；>0 dB 琥珀、>+4 dB 紅。其他主題不跑。 */
  if (typeof document !== 'undefined') setInterval(() => { if (document.documentElement.dataset.theme !== 'hardware') return; for (const el of document.querySelectorAll('#vol, .rm-vol input, .rm-menu .rm-vol input')) { const v = +el.value, db = v > 0 ? 20 * Math.log10(v / 100) : -99, lv = db > 4 ? 'r' : db > 0.05 ? 'a' : ''; if (el.dataset.lv !== lv) el.dataset.lv = lv; el.style.setProperty('--pct', ((v - (+el.min || 0)) / ((+el.max || 100) - (+el.min || 0)) * 100).toFixed(1)); } }, 250);
  /* refui：「參考檔匹配」共用元件（訪談右欄「調整 › 聲音」與短片右欄片段／旁白的聲音頁同一份，不複製）。
     只畫 HTML 與接線，不碰資料：資料／分析由呼叫端的 adapter 做（訪談＝talk_audio match；短片＝reel_edit audio_match）。字串鍵 aud.mt.*（locales 三語）。
     html(o)＝參考檔列（選檔／素材庫／不用）＋強度＋狀態＋各頻段差；micHtml(o)＝麥克風修正下拉；wire(root, ad)＝事件委派（root 重畫也不用重接）；css(scope)＝樣式。 */
  const MTUI = (() => {
    const E = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    const bn = p => String(p || '').split(/[\\/]/).pop();
    const F = [50, 63, 80, 100, 125, 160, 200, 250, 315, 400, 500, 630, 800, 1000, 1250, 1600, 2000, 2500, 3150, 4000, 5000, 6300, 8000, 10000, 12500, 16000];
    /* 各頻段差（處理後 − 參考；8 kHz↑ 已扣 R7 的 +2.5）→ 26 根細棒：往上＝比參考多、往下＝比參考少；|差| > 3 dB 用警示色 */
    function bands(rep, t) {
      if (!rep || !Array.isArray(rep.bands) || !rep.bands.length) return '';
      const bars = rep.bands.map((b, i) => { const v = Math.max(-6, Math.min(6, +b[1] || 0)), h = Math.abs(v) / 6 * 13; return '<rect class="' + (Math.abs(+b[1]) > 3 ? 'w' : 'g') + '" x="' + (i * 4 + 0.5) + '" y="' + (v >= 0 ? 14 - h : 14) + '" width="3" height="' + Math.max(0.6, h).toFixed(1) + '"><title>' + LC.t('shared.x.bandTip', { hz: b[0] + '', db: (+b[1] > 0 ? '+' : '') + (+b[1]).toFixed(1) }) + '</title></rect>'; }).join('');
      const sum = t('aud.mt.bands.sum', { max: rep.max_abs == null ? '–' : rep.max_abs, low: rep.low_over });
      return '<div class="mtb-bands"><svg viewBox="0 0 104 28" preserveAspectRatio="none" role="img" aria-label="' + E(LC.t('shared.x.pair', { a: t('aud.mt.bands'), b: sum + '' })) + '"><line x1="0" y1="14" x2="104" y2="14" class="z"/>' + bars + '</svg>' +
        '<div class="mtb-ax" aria-hidden="true"><span>50</span><span>1k</span><span>16k</span></div><div class="st">' + E(LC.t('shared.x.pair', { a: t('aud.mt.bands'), b: sum + '' })) + '</div></div>';
    }
    /* o＝{ t, ref（路徑，沒有＝''）, lib:[{path,name}], amt（0～150）, active（有匹配）, dis, busy（字串）, status（一行字）, reps:[{name, report}], icon:{folder, x, gauge}, qm（說明小問號 HTML） } */
    function html(o) {
      const t = o.t, dis = o.dis || o.busy ? ' disabled' : '', ic = o.icon || {}, amt = o.amt == null ? 100 : o.amt;
      let h = '<div class="mtb" data-r="mtb"><div class="crow"><button type="button" class="btn ic mtb-pick" data-k="refPick"' + dis + '>' + (ic.folder || '') + '<span>' + E(t(o.ref ? 'aud.mt.change' : 'aud.mt.pick')) + '</span></button>';
      if ((o.lib || []).length) h += '<select data-k="refLib"' + dis + ' aria-label="' + E(t('aud.mt.lib')) + '" title="' + E(t('aud.mt.lib.tip')) + '"><option value="">' + E(t('aud.mt.lib')) + '</option>' + o.lib.map(x => '<option value="' + E(x.path) + '"' + (x.path === o.ref ? ' selected' : '') + '>' + E(x.name || bn(x.path)) + '</option>').join('') + '</select>';
      h += '</div>';
      if (o.ref) h += '<div class="crow"><span class="st mtb-name" title="' + E(o.ref) + '">' + E(bn(o.ref)) + '</span><span class="sp" style="flex:1"></span><button type="button" class="qb" data-k="refRun"' + dis + ' aria-label="' + E(t('aud.mt.rerun')) + '" title="' + E(t('aud.mt.rerun')) + '">' + (ic.gauge || '') + '</button>' +
        '<button type="button" class="qb" data-k="refClear"' + dis + ' aria-label="' + E(t('aud.mt.clear')) + '" title="' + E(t('aud.mt.clear')) + '">' + (ic.x || '') + '</button></div>';
      if (o.active) h += '<label class="knob mtb-amt" title="' + E(t('aud.mt.amt.tip')) + '"><span>' + E(t('aud.mt.amt')) + '</span><input type="range" min="0" max="150" step="5" value="' + amt + '" data-k="mtAmt"' + dis + ' aria-label="' + E(t('aud.mt.amt')) + '"><output>' + amt + '%</output></label>';
      if (o.busy) h += '<div class="busy" role="status" aria-live="polite">' + E(o.busy) + '</div>';
      else if (o.status) h += '<div class="st' + (o.warn ? ' warn' : '') + '" role="status">' + E(o.status) + '</div>';
      (o.reps || []).forEach(r => { if (r && r.report) h += (r.name ? '<div class="st mtb-who">' + E(r.name) + '</div>' : '') + bands(r.report, t); });
      return h + '</div>';
    }
    function micHtml(o) {   /* o＝{ t, mics:[鍵], cur（目前選的鍵或''）, dis } */
      const t = o.t;
      return '<select data-k="mic"' + (o.dis ? ' disabled' : '') + ' aria-label="' + E(t('prev.adj.mic')) + '" title="' + E(t('prev.adj.mic.tip')) + '"><option value="">' + E(t('prev.adj.mic.none')) + '</option>' + (o.mics || []).map(m => '<option value="' + E(m) + '"' + (o.cur === m ? ' selected' : '') + '>' + E(t('prev.adj.mic.' + m)) + '</option>').join('') + '</select>';
    }
    /* 事件委派：ad＝{ pick(), lib(path), run(), clear(), amt(v 0～150, final), amtLive(v)?, mic(v, 下拉元素) }；root 內容重畫也不用重接（接一次，標記 __mt） */
    function wire(root, ad) {
      if (!root || root.__mt) { if (root) root.__mtAd = ad; return; } root.__mt = true; root.__mtAd = ad;
      const A = () => root.__mtAd || {};
      root.addEventListener('click', ev => { const b = ev.target.closest('[data-k="refPick"],[data-k="refRun"],[data-k="refClear"]'); if (!b || b.disabled || !root.contains(b)) return; const a = A(), k = b.dataset.k; if (k === 'refPick' && a.pick) a.pick(); else if (k === 'refRun' && a.run) a.run(); else if (k === 'refClear' && a.clear) a.clear(); });
      root.addEventListener('change', ev => { const x = ev.target, k = x && x.dataset && x.dataset.k, a = A(); if (!k || !root.contains(x)) return;
        if (k === 'refLib' && x.value && a.lib) a.lib(x.value); else if (k === 'mtAmt' && a.amt) a.amt(+x.value); else if (k === 'mic' && a.mic) a.mic(x.value, x); }, true);   /* 捕獲階段：測試用 new Event('change')（不冒泡）也收得到 */
      root.addEventListener('input', ev => { const x = ev.target; if (x && x.dataset && x.dataset.k === 'mtAmt') { if (x.nextElementSibling) x.nextElementSibling.textContent = x.value + '%'; const a = A(); if (a.amtLive) a.amtLive(+x.value); } }, true);
    }
    function css(sc) {   /* sc＝樣式範圍（'#paneAdj'／'.ri'） */
      const q = s => s.split(',').map(x => sc + ' ' + x.trim()).join(',');
      return q('.mtb') + '{display:flex;flex-direction:column;gap:6px}' + q('.mtb .crow') + '{display:flex;align-items:center;gap:6px;flex-wrap:wrap}' +
        q('.mtb select,.mtb button.btn') + '{min-height:36px;max-width:100%;min-width:0}' + q('.mtb .btn.ic.mtb-pick') + '{width:auto;min-width:0;border-radius:999px;padding:0 12px 0 8px;gap:6px;font-size:13px;flex:none}' + q('.mtb .btn.ic.mtb-pick svg') + '{width:16px;height:16px;flex:none}' + q('.mtb select[data-k=refLib]') + '{flex:1 1 7em}' + q('.mtb .mtb-name') + '{flex:0 1 auto;min-width:0;max-width:14em;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}' +
        q('.mtb .mtb-amt') + '{display:grid;grid-template-columns:44px 1fr 44px;align-items:center;gap:6px;font-size:12.5px;color:var(--text2);min-height:36px}' + q('.mtb .mtb-amt input') + '{width:100%;accent-color:var(--accent)}' + q('.mtb .mtb-amt output') + '{color:var(--ink);text-align:right}' +
        q('.mtb .st') + '{font-size:12px;color:var(--mute);line-height:1.5}' + q('.mtb .st.warn') + '{color:var(--warn)}' + q('.mtb .busy') + '{color:var(--accent);font-size:12.5px}' +
        q('.mtb .qb') + '{width:36px;height:36px;border:0;background:transparent;color:var(--text2);border-radius:6px;display:grid;place-items:center;cursor:pointer;padding:0}' + q('.mtb .qb:hover,.mtb .qb:focus-visible') + '{color:var(--ink);background:var(--act-bg,transparent)}' + q('.mtb .qb svg') + '{width:16px;height:16px}' +
        q('.mtb-bands svg') + '{display:block;width:100%;height:44px}' + q('.mtb-bands .z') + '{stroke:var(--line2,currentColor);stroke-width:.4;vector-effect:non-scaling-stroke}' + q('.mtb-bands .g') + '{fill:var(--accent)}' + q('.mtb-bands .w') + '{fill:var(--warn)}' +
        q('.mtb-ax') + '{display:flex;justify-content:space-between;font:10.5px var(--mono,Menlo,monospace);color:var(--mute)}';
    }
    return { html, micHtml, wire, css, bands };
  })();

  /* aifetch（2026-12-01 作者）：素材庫「待確認（網路素材）」群組——訪談素材庫（preview.html #bin）與短片素材庫（reel/bin.js 頁尾）共用。
     資料＝main.js web_list（<專案>/網路素材/web_assets.json）；〔保留〕＝web_set kept（加進素材庫、仍標網路素材）、〔捨棄〕＝web_set trashed（搬到 網路素材/_垃圾桶/，吐司〔復原〕＝救回）。
     完全授權的專案多一個勾選「之後直接加入」（web_set direct）。webPend(box, { call, changed }) → 待確認筆數；box 內容整個重畫（沒東西＝清空、hidden） */
  const WP_CSS = '.wp{margin:8px 0 4px;border-top:1px solid var(--line2,var(--line));padding-top:6px}.wp-h{display:flex;align-items:center;gap:6px;font-weight:600;font-size:12px;color:var(--ink);padding:2px 4px}.wp-h span{color:var(--mute);font-weight:400}'
    + '.wp-d{display:flex;align-items:center;gap:6px;font-size:11.5px;color:var(--mute);padding:2px 4px;cursor:pointer}.wp-r{display:flex;align-items:center;gap:6px;padding:3px 4px;min-height:30px}.wp-n{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:12px;color:var(--ink)}'
    + '.wp-n small{display:block;color:var(--mute);font-size:10.5px;overflow:hidden;text-overflow:ellipsis}.wp-r button{flex:none;min-height:26px;padding:0 9px;border-radius:var(--r,6px);border:1px solid var(--line2,var(--line));background:transparent;color:var(--ink);font:inherit;font-size:11.5px;cursor:pointer}'
    + '.wp-r button.keep{background:var(--accent-fill,var(--accent));border-color:var(--accent-fill,var(--accent));color:var(--on-accent,#fff)}.wp-tag{display:inline-block;margin-left:6px;padding:0 5px;border-radius:4px;font-size:10px;line-height:15px;color:var(--mute);border:1px solid var(--line2,var(--line))}';
  async function webPend(box, o) {
    o = o || {}; if (!box) return 0; const call = o.call || (window.APP && window.APP.call); if (!call) return 0;
    if (!document.getElementById('wpCss')) document.head.append(Object.assign(document.createElement('style'), { id: 'wpCss', textContent: WP_CSS }));
    let j = null; try { j = await call('web_list', {}); } catch (e) {}
    const items = (j && j.items) || [], pend = items.filter(x => x.status === 'pending'), T = (k, p) => (window.LC ? LC.t(k, p) : k);
    box.replaceChildren(); box.hidden = !pend.length && !(j && j.full && items.length);
    if (box.hidden) return 0;
    const w = document.createElement('div'); w.className = 'wp'; w.dataset.auto = 'bin.web';
    const h = document.createElement('div'); h.className = 'wp-h'; h.textContent = T('web.ui.group'); const n = document.createElement('span'); n.textContent = String(pend.length); h.append(n); w.append(h);
    if (j && j.full) { const l = document.createElement('label'); l.className = 'wp-d'; const c = document.createElement('input'); c.type = 'checkbox'; c.checked = !!j.direct; c.dataset.auto = 'bin.webDirect';
      c.onchange = async () => { await call('web_set', { direct: c.checked }); }; l.append(c, document.createTextNode(T('web.ui.direct'))); l.title = T('web.ui.directTip'); w.append(l); }
    for (const it of pend) {
      const r = document.createElement('div'); r.className = 'wp-r'; r.dataset.id = it.id;
      const nm = document.createElement('span'); nm.className = 'wp-n'; nm.textContent = it.title || it.name; nm.title = [it.file, it.page || it.url, it.license + (it.author ? LC.t('shared.x.sepSlash') + it.author : '')].join('\n');
      const sm = document.createElement('small'); sm.textContent = [it.site, it.license, it.author].filter(Boolean).join(' · ') + (it.need_credit ? LC.t('shared.x.sepGap') + T('web.ui.credit') : ''); nm.append(sm);
      const k = document.createElement('button'); k.type = 'button'; k.className = 'keep'; k.textContent = T('web.ui.keep'); k.dataset.auto = 'bin.webKeep';
      const t = document.createElement('button'); t.type = 'button'; t.textContent = T('web.ui.trash'); t.title = T('web.ui.trashTip'); t.dataset.auto = 'bin.webTrash';
      const done = async (st) => { const x = await call('web_set', { id: it.id, status: st }); if (!x || x.ok === false) { toast((x && x.error) || T('web.ui.fail')); return; }
        toast(T(st === 'kept' ? 'web.ui.kept' : 'web.ui.trashed', { name: it.title || it.name }), st === 'trashed' ? { ms: 6000, undo: true, undoFn: async () => { await call('web_set', { id: it.id, status: 'pending' }); await webPend(box, o); if (o.changed) o.changed('pending'); } } : undefined);
        await webPend(box, o); if (o.changed) o.changed(st); };
      k.onclick = () => done('kept'); t.onclick = () => done('trashed');
      r.append(nm, k, t); w.append(r);
    }
    box.append(w); return pend.length;
  }

  /* ---------- 教學指向（tutor，2026-12-02 作者：新手問右欄 AI「怎麼用」時，把畫面上的位置指出來；內部計畫文件）----------
     主程序 tutorPoint（cli.js point）呼叫；三頁共用（專案設定頁由主程序注入本檔）。樣式在下面 TUT_CSS（專案設定沒載 theme.css，所以只放這一份）。
     TUTOR.find(target)  → { ok, rect:{x,y,w,h}, visible } ｜ { miss } ｜ { hidden }
       目標 id（穩定的 data 屬性，不靠文字）：`cat:<類>`＝[data-cat]、`dr:<面板>`＝[data-dr]、`auto:<id>`＝[data-auto]、`tool:<鈕>`＝[data-tool]（時間軸工具列）、`clip:<n|id>`＝時間軸片段（頁面掛 window.__tutFind 給畫布位置）、
       其他字串＝[data-tut="<名稱>"]。頁面的 window.__tutFind(target) 先問（回 {el} 或 {rect}），沒有才走通用規則。
     TUTOR.point(o) → Promise { ok, result: shown|clicked|skipped|timeout|replaced, wrong }：o＝{ target, say, wait, timeout(ms), hold(ms), glide(ms), step('2/6'), tx（主程序帶的當下語言字串） }
       假游標（fakeCursor）滑到目標 → 外框發光＋其餘微暗（框的 box-shadow 當暗幕：不擋點擊、不算進監視器挖洞）→ 說明泡泡（可按〔跳過〕）。
       wait＝「換你按」：不按下、游標收起，等使用者自己點到目標（真的執行）才回 clicked；點到別處＝那一下吃掉、泡泡換成提示（不懲罰）；Esc／〔跳過〕＝skipped；逾時＝timeout。
       show（沒 wait）：游標到位就回 shown，框留 hold 毫秒（預設 6 秒）或到下一次 point／clear。
     TUTOR.clear() / TUTOR.skip() / TUTOR.list() / TUTOR.state()
     位置每 120ms 重量一次（視窗縮放、面板展開、捲動都跟著；不用 rAF：視窗被遮住時 rAF 會停）。 */
  const TUT_CSS = '#__tut{position:fixed;inset:0;pointer-events:none;z-index:calc(var(--z-system,2147483000) - 2)}#__tut[hidden]{display:none}' +
    '#__tut .tut-ring{position:fixed;left:0;top:0;border-radius:8px;border:2px solid var(--accent,#5aa9ff);box-shadow:0 0 0 4px color-mix(in srgb,var(--accent,#5aa9ff) 35%,transparent),0 0 18px 4px color-mix(in srgb,var(--accent,#5aa9ff) 55%,transparent),0 0 0 200vmax color-mix(in srgb,#000 58%,transparent);transition:left .18s ease-out,top .18s ease-out,width .18s ease-out,height .18s ease-out;animation:__tutp 1.4s ease-in-out infinite}' +
    '#__tut.wait .tut-ring{animation-duration:.9s}#__tut.nope .tut-ring{animation:__tutn .32s ease-in-out 2}' +
    '#__tut .tut-bub[hidden]{display:none}#__tut .tut-bub{position:fixed;left:0;top:0;pointer-events:auto;max-width:min(340px,70vw);padding:8px 10px 8px 12px;border-radius:12px;background:var(--pop,#2f2f2f);color:var(--ink,#e6e6e6);border:1px solid var(--accent,#5aa9ff);box-shadow:var(--shadow,0 8px 24px rgba(0,0,0,.45));font:14px/1.5 "Noto Sans TC","Microsoft JhengHei",system-ui,sans-serif;display:flex;flex-direction:column;gap:6px}' +
    '#__tut .tut-hd{display:flex;align-items:center;gap:6px;font-size:12px;color:var(--text2,#aaa)}#__tut .tut-hd .tut-you{display:none;align-items:center;gap:4px;padding:0 6px;border-radius:9px;background:var(--accent,#5aa9ff);color:var(--bg,#111);font-weight:700}#__tut.wait .tut-hd .tut-you{display:inline-flex}' +
    '#__tut .tut-hd svg{width:12px;height:12px}#__tut .tut-hd .sp{flex:1}#__tut .tut-x{flex:none;display:inline-flex;align-items:center;gap:4px;min-height:24px;padding:0 8px;border:0;border-radius:12px;background:transparent;color:inherit;font:inherit;cursor:pointer}#__tut .tut-x:hover,#__tut .tut-x:focus-visible{background:var(--act-bg,#363636);color:var(--act-fg,#f4f4f4)}' +
    '#__tut .tut-t{white-space:pre-wrap}#__tut .tut-hint{display:none;color:var(--warn,#e0b050)}#__tut.nope .tut-hint,#__tut.hinted .tut-hint{display:block}' +
    '@keyframes __tutp{0%,100%{outline:0 solid transparent;opacity:.85}50%{opacity:1;outline:6px solid color-mix(in srgb,var(--accent,#5aa9ff) 18%,transparent)}}@keyframes __tutn{0%,100%{transform:translateX(0)}25%{transform:translateX(-4px)}75%{transform:translateX(4px)}}' +
    '@media (prefers-reduced-motion: reduce){#__tut .tut-ring{animation:none;transition:none}}';
  const TUT_ICO = { hand: '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 8V3.2a1.1 1.1 0 0 1 2.2 0V7.5M8.2 7V6a1.1 1.1 0 0 1 2.2 0v1.6M10.4 7.2a1.1 1.1 0 0 1 2.2 0v2.6c0 2.4-1.6 4.4-4.2 4.4-1.6 0-2.6-.7-3.4-2L3.4 9.6a1.1 1.1 0 0 1 1.8-1.2L6 9.4"/></svg>',
    x: '<svg viewBox="0 0 16 16" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true"><path d="M4 4l8 8M12 4l-8 8"/></svg>' };
  const TUT = { el: null, ring: null, bub: null, rect: null, relay: false, target: '', wait: false, res: null, timer: 0, poll: 0, hold: 0, wrong: 0, last: null, swallow: 0, tx: {}, seq: 0 };
  const tutTx = k => (TUT.tx && TUT.tx[k]) || (root.LC && root.LC.has && root.LC.has('tutor.' + k) ? root.LC.t('tutor.' + k) : k);
  function tutEl(target) {   /* 目標 → { el } ｜ { rect } ｜ null；頁面 hook 優先；'@rect'＝主程序直接給的矩形（TUT.rect：頂列按鈕換算到編輯器座標） */
    target = String(target || '').trim(); if (!target) return null; if (target === '@rect') return TUT.rect ? { rect: TUT.rect } : null;
    if (typeof root.__tutFind === 'function') { try { const r = root.__tutFind(target); if (r) return r; } catch (e) {} }
    const m = /^(cat|dr|auto|tool):(.+)$/.exec(target), q = v => document.querySelector(v);
    const sel = m ? '[data-' + m[1] + '="' + CSS.escape(m[2]) + '"]' : '[data-tut="' + CSS.escape(target) + '"]';
    const el = [...document.querySelectorAll(sel)].find(e => (tutRect({ el: e }) || {}).visible) || q(sel);   /* 同名目標可能不只一個（auto＝分析流程那列／引導卡）：先挑看得見的 */
    return el ? { el } : null;
  }
  function tutRect(f) {
    if (!f) return null;
    if (f.rect) { const r = f.rect; return { x: r.x != null ? r.x : r.left, y: r.y != null ? r.y : r.top, w: r.w != null ? r.w : r.width, h: r.h != null ? r.h : r.height, visible: r.visible !== false }; }
    const e = f.el; if (!e || !e.isConnected) return null;
    const b = e.getBoundingClientRect(), cs = getComputedStyle(e), vis = !!e.getClientRects().length && b.width > 0 && b.height > 0 && cs.visibility !== 'hidden' && !e.closest('[hidden]');
    return { x: b.left, y: b.top, w: b.width, h: b.height, visible: vis };
  }
  function tutFind(target) {
    const f = tutEl(target); if (!f) return { miss: true, target };
    let r = tutRect(f); if (!r || !r.visible) return { hidden: true, target };
    if (f.el && (r.y + r.h < 0 || r.y > innerHeight || r.x + r.w < 0 || r.x > innerWidth)) { try { f.el.scrollIntoView({ block: 'center', inline: 'center' }); } catch (e) {} r = tutRect(f); }
    return { ok: true, rect: { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.w), h: Math.round(r.h) }, visible: true, target };
  }
  function tutBuild() {
    if (TUT.el && TUT.el.isConnected) return;
    if (!document.getElementById('__tutCss')) { const st = document.createElement('style'); st.id = '__tutCss'; st.textContent = TUT_CSS; document.head.append(st); }
    const el = TUT.el = document.createElement('div'); el.id = '__tut'; el.hidden = true;
    el.innerHTML = '<div class="tut-ring"></div><div class="tut-bub" data-layer="system" role="dialog" aria-live="polite"><div class="tut-hd"><span class="tut-you">' + TUT_ICO.hand + '<b></b></span><span class="tut-step"></span><span class="sp"></span><button type="button" class="tut-x">' + TUT_ICO.x + '<span></span></button></div><div class="tut-t"></div><div class="tut-hint"></div></div>';
    document.body.append(el); TUT.ring = el.querySelector('.tut-ring'); TUT.bub = el.querySelector('.tut-bub');
    el.querySelector('.tut-x').onclick = ev => { ev.preventDefault(); ev.stopPropagation(); tutDone('skipped'); };
  }
  function tutPlace() {   /* 量目標、擺框與泡泡（泡泡用 placeFloating 避開視窗邊與框本身） */
    if (!TUT.target || !TUT.el || TUT.el.hidden) return;
    const f = tutEl(TUT.target), r = tutRect(f);
    if (!r || !r.visible) { TUT.ring.style.opacity = '0'; return; } TUT.ring.style.opacity = '';
    const pad = 4, R = { x: Math.round(r.x - pad), y: Math.round(r.y - pad), w: Math.round(r.w + pad * 2), h: Math.round(r.h + pad * 2) }, sig = R.x + ',' + R.y + ',' + R.w + ',' + R.h + '|' + innerWidth + 'x' + innerHeight + '|' + TUT.bub.textContent.length + (TUT.el.className);
    TUT.last = R; if (sig === TUT.sig) return; TUT.sig = sig;
    Object.assign(TUT.ring.style, { left: R.x + 'px', top: R.y + 'px', width: R.w + 'px', height: R.h + 'px' });
    const b = TUT.bub, bw = b.offsetWidth, bh = b.offsetHeight, gap = 10, W = innerWidth, H = innerHeight;
    let x, y; const below = R.y + R.h + gap + bh <= H - 8, above = R.y - gap - bh >= 8, right = R.x + R.w + gap + bw <= W - 8;
    if (below) { x = R.x; y = R.y + R.h + gap; } else if (above) { x = R.x; y = R.y - gap - bh; } else if (right) { x = R.x + R.w + gap; y = R.y; } else { x = R.x - gap - bw; y = R.y; }
    x = Math.max(8, Math.min(W - bw - 8, x)); y = Math.max(8, Math.min(H - bh - 8, y));
    b.style.transform = 'translate(' + Math.round(x) + 'px,' + Math.round(y) + 'px)';
  }
  function tutInside(ev) {
    if (TUT.bub && TUT.bub.contains(ev.target)) return 'bub';
    const f = tutEl(TUT.target); if (f && f.el && f.el.contains(ev.target)) return 'hit';
    const R = TUT.last; if (R && ev.clientX >= R.x && ev.clientX <= R.x + R.w && ev.clientY >= R.y && ev.clientY <= R.y + R.h) return 'hit';
    return '';
  }
  const TUT_EVS = ['pointerdown', 'mousedown', 'mouseup', 'pointerup', 'click', 'dblclick', 'contextmenu'];
  function tutOnPtr(ev) {
    if (!TUT.wait || !TUT.res) return;
    if (ev.type === 'pointerdown' || ev.type === 'mousedown') { const w = tutInside(ev); if (w === 'bub') return;
      if (w === 'hit') { if (ev.type === 'pointerdown') { const seq = TUT.seq; setTimeout(() => { if (seq === TUT.seq) tutDone('clicked'); }, 260); } return; }
      if (ev.type === 'pointerdown') { TUT.wrong++; TUT.swallow = Date.now() + 700; TUT.el.classList.remove('nope'); void TUT.el.offsetWidth; TUT.el.classList.add('nope', 'hinted'); TUT.bub.querySelector('.tut-hint').textContent = tutTx(TUT.wrong >= 3 ? 'wrong2' : 'wrong'); TUT.sig = ''; tutPlace(); }
    }
    if (Date.now() < TUT.swallow && tutInside(ev) !== 'bub') { ev.preventDefault(); ev.stopImmediatePropagation(); if (ev.type === 'click' || ev.type === 'contextmenu') TUT.swallow = 0; }
  }
  function tutOnKey(ev) { if (!TUT.target || TUT.el.hidden) return; if (ev.key === 'Escape') { ev.preventDefault(); ev.stopImmediatePropagation(); tutDone('skipped'); } }
  let tutHooked = false;
  function tutHook() { if (tutHooked) return; tutHooked = true; for (const t of TUT_EVS) addEventListener(t, tutOnPtr, { capture: true, passive: false }); addEventListener('keydown', tutOnKey, { capture: true }); addEventListener('resize', () => { TUT.sig = ''; tutPlace(); }); }
  function tutDone(result) {   /* 收掉這次指向（clicked／skipped／timeout／replaced／cleared），回給等待中的 point */
    const res = TUT.res; TUT.res = null; TUT.seq++; clearTimeout(TUT.timer); clearTimeout(TUT.hold); clearInterval(TUT.poll); TUT.poll = 0;
    const out = { ok: true, result, wrong: TUT.wrong, target: TUT.target }; TUT.target = ''; TUT.wait = false; TUT.swallow = 0; TUT.sig = '';
    if (TUT.el) { TUT.el.hidden = true; TUT.el.className = ''; }
    if (DEMO.cur && DEMO.cur.el.isConnected) DEMO.cur.hide();
    if (result === 'skipped' && TUT.relay) { TUT.relay = false; try { if (root.APP && root.APP.call) root.APP.call('tutor_skip'); } catch (e) {} }   /* 只放泡泡的那一頁按了〔跳過〕：請主程序把真正等待的那頁也收掉 */
    TUT.relay = false; TUT.lastResult = out;   /* 主程序：wait 等 point 回傳就知道結果；show 由主程序的 hold 計時收回「暫停凍結」 */
    if (res) res(out); return out;
  }
  async function tutPoint(o) {
    o = o || {}; tutBuild(); tutHook();
    if (TUT.res || TUT.target) tutDone('replaced');
    TUT.rect = o.rect || null; const f0 = o.rect ? { ok: true } : tutFind(o.target); if (!f0.ok) return Object.assign({ ok: false }, f0);
    TUT.tx = o.tx || TUT.tx || {}; TUT.target = String(o.target); TUT.wait = !!o.wait; TUT.wrong = 0; TUT.relay = !!o.relay; const seq = ++TUT.seq;
    const el = TUT.el; el.className = TUT.wait ? 'wait' : ''; el.hidden = false; TUT.bub.hidden = !!o.noBub;
    el.querySelector('.tut-you b').textContent = tutTx('yourTurn'); el.querySelector('.tut-step').textContent = o.step ? String(o.step) : '';
    el.querySelector('.tut-x span').textContent = tutTx('skip'); el.querySelector('.tut-x').title = tutTx('skipTip'); el.querySelector('.tut-x').setAttribute('aria-label', tutTx('skipTip'));
    el.querySelector('.tut-t').textContent = String(o.say || ''); el.querySelector('.tut-t').hidden = !o.say; el.querySelector('.tut-hint').textContent = '';
    TUT.sig = ''; tutPlace(); TUT.poll = setInterval(tutPlace, 120);
    const r = TUT.last, cx = r ? r.x + r.w / 2 : innerWidth / 2, cy = r ? r.y + r.h / 2 : innerHeight / 2, glide = o.glide == null ? 700 : Math.max(0, Number(o.glide) || 0);
    const waitP = TUT.wait ? new Promise(res => { TUT.res = res; TUT.timer = setTimeout(() => { if (seq === TUT.seq) tutDone('timeout'); }, Math.max(1000, Math.min(110000, Number(o.timeout) || 90000)) + glide); }) : null;   /* 換你按：游標還在滑的時候點到也算 */
    if (!o.noCursor) try { const cur = fakeCursor(); cur.say(''); await cur.glideTo(cx, cy, glide, { avoid: false }); if (seq === TUT.seq) { if (!TUT.wait) await cur.press(null); else cur.hide(); } } catch (e) {}
    if (waitP) return waitP;
    if (seq !== TUT.seq) return { ok: true, result: 'replaced' };
    if (!TUT.wait) { const hold = o.hold == null ? 6000 : Math.max(500, Number(o.hold) || 0); TUT.hold = setTimeout(() => { if (seq === TUT.seq) tutDone('expired'); }, hold); return { ok: true, result: 'shown', rect: TUT.last }; }
  }
  function tutList() {   /* 這一頁現在找得到的目標（看得見的）：data-tut、分類列、面板鈕、片段數 */
    const out = [], vis = e => { const r = tutRect({ el: e }); return r && r.visible; };
    for (const e of document.querySelectorAll('[data-tut]')) if (vis(e)) out.push(e.dataset.tut);
    for (const e of document.querySelectorAll('[data-cat]')) if (vis(e)) out.push('cat:' + e.dataset.cat);
    for (const e of document.querySelectorAll('[data-dr]:not([data-cat])')) if (vis(e)) out.push('dr:' + e.dataset.dr);
    let clips = 0; if (typeof root.__tutFind === 'function') { try { clips = root.__tutFind('clip:count') || 0; } catch (e) {} } if (clips) out.push('clip:1…' + clips);
    return [...new Set(out)];
  }
  const TUTOR = { find: tutFind, point: tutPoint, setRect: r => { if (TUT.target === '@rect' && r) { TUT.rect = r; TUT.sig = ''; tutPlace(); } return !!r; }, clear: () => (TUT.target ? tutDone('cleared') : { ok: true, result: 'none' }), skip: () => tutDone('skipped'), list: tutList,
    state: () => ({ on: !!TUT.target && !!TUT.el && !TUT.el.hidden, target: TUT.target, wait: TUT.wait, wrong: TUT.wrong, ring: TUT.last, bub: TUT.bub && !TUT.el.hidden ? (b => ({ x: Math.round(b.left), y: Math.round(b.top), w: Math.round(b.width), h: Math.round(b.height) }))(TUT.bub.getBoundingClientRect()) : null, hint: TUT.bub ? TUT.bub.querySelector('.tut-hint').textContent : '', last: TUT.lastResult || null }) };

  /* Reel 挑句檢查（2026-12-04 作者，研究 knowledge/研究_長片自動精華_2026-12-04.md 的 B）：純規則、只提示不擋。
     picks＝[[錄音機起, 迄, 講者]]；segs＝逐字稿 [{s, e, speaker, w:[[起, 迄, 字]]}]（字保留標點）；cuts＝章節切點（錄音機秒，talk/chapters.json 的 rec_s；沒有章節＝不查話題）。
     回 { n 句數, t 總長, target, runs, items:[{k, lvl: ok|info|warn, v:{…}}] }。item.k 對應語言檔 prev.reel.chk.<k>。tests/test_reel_check.js */
  const REELCHK = (() => {
    const TARGET = 45, OVER = 5, HOOK_MAX = 6, GAP = 0.6, END = /[。？！?!.…]\s*$/;
    const LEAD = /^\s*(所以|但是|可是|不過|然後|而且|因為|因此|於是|然而|還有|另外|或者|那就|那麼|這樣|他們|她們|它們|他|她|它|それで|でも|だから|しかし|そして|また|それ|and\b|but\b|so\b|because\b|then\b|also\b|or\b|however\b|which\b|this\b|that\b|it\b|he\b|she\b|they\b)/i;
    function runs(picks) {   /* 同一講者連著講（間隔 ≤ GAP）算一句；照時間排 */
      const L = (picks || []).map(w => [Number(w[0]), Number(w[1]), w[2]]).filter(w => w[1] > w[0]).sort((p, q) => p[0] - q[0]), out = [];
      for (const w of L) { const r = out[out.length - 1]; if (r && r.who === w[2] && w[0] - r.b <= GAP) r.b = Math.max(r.b, w[1]); else out.push({ a: w[0], b: w[1], who: w[2] }); }
      return out;
    }
    function locate(segs, a, b, who) {   /* 起點／終點的字在哪一句、第幾個字：{ seg, k }；對不到＝null */
      const hit = (t, key) => { let best = null; for (const sg of segs || []) { const W = sg.w || []; for (let k = 0; k < W.length; k++) { const d = Math.abs(W[k][key] - t); if (d < 0.03 && (!best || d < best.d || (d === best.d && sg.speaker === who))) best = { seg: sg, k, d }; } } return best; };
      return { first: hit(a, 0), last: hit(b, 1) };
    }
    function check(picks, segs, cuts, o) {
      o = o || {}; const target = o.target || TARGET, R = runs(picks), items = [];
      if (!R.length) return { n: 0, t: 0, target, runs: R, items };
      const t = R.reduce((s, r) => s + r.b - r.a, 0), hook = R[0], tail = R[R.length - 1], lc = locate(segs, tail.a, tail.b, tail.who);
      const sec = Math.round(t);
      if (t > target + OVER) items.push({ k: 'over', lvl: 'warn', v: { s: Math.round(t - target) } });
      else if (t < target - OVER) items.push({ k: 'left', lvl: 'info', v: { s: Math.round(target - t) } });
      else items.push({ k: 'near', lvl: 'ok', v: {} });
      const f = locate(segs, hook.a, hook.b, hook.who).first, e = lc.last; let bad = 0;
      if (f) { const W = f.seg.w, prev = f.k > 0 ? String(W[f.k - 1][2]) : ''; if (f.k > 0 && !END.test(prev)) { items.push({ k: 'open', lvl: 'warn', v: {} }); bad++; }
        else if (LEAD.test(W.slice(f.k, f.k + 3).map(x => String(x[2])).join(''))) { items.push({ k: 'ctx', lvl: 'warn', v: {} }); bad++; } }
      const hs = hook.b - hook.a; if (hs > HOOK_MAX) items.push({ k: 'hook', lvl: 'warn', v: { s: Math.round(hs * 10) / 10 } });
      if (e) { const W = e.seg.w; const rest = W.slice(e.k + 1).map(x => String(x[2])).join(''); if (e.k < W.length - 1 && !END.test(String(W[e.k][2]) + (/^[\s，。、；：？！?!.…,;:]*$/.test(rest) ? rest : ''))) { items.push({ k: 'end', lvl: 'warn', v: {} }); bad++; } }
      if (cuts && cuts.length) { const ix = a => cuts.filter(c => c <= a + 0.001).length, S = new Set(R.map(r => ix(r.a))); if (S.size > 1) items.push({ k: 'topic', lvl: 'warn', v: { n: S.size } }); }
      if (!bad && f && e) items.push({ k: 'ok', lvl: 'ok', v: {} });
      return { n: R.length, t, sec, target, runs: R, items };
    }
    return { TARGET, HOOK_MAX, runs, check };
  })();

  root.TLSHARED = { webPend, REELCHK, ZMAX, AUDFX, MTUI, toastMs, placeFloating, monitorRect, monitorAvoid, monEmbed, monUnder, monOutInit, monPopBtn, monHdrBtn, tlBigBtn, tlBigGet, tlBigSet, tlBigToggle, TLBIG_MON_MIN, tlBigMonMin, tlBigSync, monOutIs, monOutSize, holeRects, stampLayers, LAYER_MAP, KF, PROP, SPEEDCURVE, FAMT, CAMS, instantTips, trimHint, trimModeBtn, TRIM_ICON, levelMeter, METER, STR, fmt, SPEEDS, JKL_MAX, JKL_REV, jklNext, speedMenu, keysPanel, rrect, drawTrackIcon, fmtTC, toastInit, toast, toastHide, wheelFrame, volWheel, volPop, monScrub, wheelNav, clampView, zoomAround, panStart, panMove, diffRange, flash, drawFlash, menuItems, placeMenu, altGuard, REDUCE_MOTION,
    MAGNET_KEY, SNAP_PX, magnetOn, setMagnet, toggleMagnet, snapOk, snapNear, snapSpan, magnetBtn, drawSnap,
    fakeCursor, STAGE, createStage, segHitsRect, routeAround, pathAt, bubTrunc, demoPress, demoSlider, demoGen, demoLive, demoSleep, demoOnEnd, demoEnd, tutor: TUTOR,
    capStyles, capStylesLoad, colorParams, colorParamsLoad, colorTrack, colorNow, colorClean, colorMods, colorWb, COLOR_NEW, KC, COPAGE, fontsLoad, fonts, cardFonts, fontsMissing, fontMissing, fontDownload, onFontMissing, fontNotify, fontsGen, fontWeightCss, fontEntry, fontFamily, fontReady, fontEnsure, fontCjk, fontFb, fontAssName, fbAss, CJK_RE, capUnits, capStrip, capSplit, capSplitTimed, capDragStart, capGuideAss, edCaret, edPut, edOneRow, lineEdKey, capCarryHide, capCarryCard };
})(typeof window !== 'undefined' ? window : this);

/* O5③：使用者操作偵測（兩個編輯頁共用）。拖曳（按著滑鼠移動）、拉滑桿、滾輪、按鍵 → 每 500 ms 最多通知外殼一次（sched_active）；
   外殼暫停背景工作（SIGSTOP），閒置 2 秒（外殼計時）自動恢復。播放狀態由外殼自己從 mpv 的 pause 事件得知，不在這裡。 */
(function (root) {
  if (!root.addEventListener) return;
  let last = 0;
  const ping = () => { const n = Date.now(); if (n - last < 500) return; last = n; try { const r = root.APP && root.APP.call('sched_active', {}); if (r && r.catch) r.catch(() => {}); } catch (e) {} };
  root.addEventListener('pointermove', e => { if (e.buttons) ping(); }, true);
  root.addEventListener('input', e => { if (e.target && e.target.type === 'range') ping(); }, true);
  root.addEventListener('wheel', ping, { passive: true, capture: true });
  root.addEventListener('keydown', ping, true);
})(typeof window !== 'undefined' ? window : this);

/* N4：素材離線提示（訪談 preview.html、影片剪輯 reel.html 共用）：頂列一顆警示膠囊「N 個素材找不到」＋〔重新連結…〕。
   資料＝主程序 media_offline（家族的攝影機／分軌／主混音／自己加的素材在不在）；按鈕＝media_relink（選新資料夾 → relink.html 確認 → 改寫母子專案 → 重開專案，膠囊自然消失）。
   字幕專案不顯示（字幕有自己的 C6 提示條） */
(function (root) {
  if (!root.document || !root.TLSHARED) return;
  const SV = d => '<svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">' + d + '</svg>';
  const WARN = SV('<path d="M8 2.2 14.3 13.3H1.7Z"/><path d="M8 6.6v3"/><path d="M8 11.6v.1"/>');
  const LINK = SV('<path d="M6.8 9.2a3 3 0 0 0 4.2 0l2.4-2.4a3 3 0 0 0-4.2-4.2l-.8.8"/><path d="M9.2 6.8a3 3 0 0 0-4.2 0L2.6 9.2a3 3 0 0 0 4.2 4.2l.8-.8"/>');
  let css = false, hooked = false;
  async function mediaOff(bar, before) {
    if (!bar || !root.APP) return null;
    if (!hooked && root.APP.on) { hooked = true; root.APP.on('media:relinked', () => mediaOff(bar, before)); }   /* 重新連結完：重查一次，膠囊消失或更新數字 */
    if (!css) { css = true; const st = document.createElement('style'); st.textContent = '.mediaoff { display: inline-flex; align-items: center; gap: 4px; flex: none; min-height: 36px; padding: 0 2px 0 8px; border: 1px solid var(--warn); border-radius: 6px; background: var(--warn-soft); white-space: nowrap; font-size: 13px; } .mediaoff .mo-t { display: inline-flex; align-items: center; gap: 6px; color: var(--warn); } .mediaoff .mo-b { display: inline-flex; align-items: center; gap: 6px; min-height: 30px; padding: 0 8px; border: 1px solid transparent; border-radius: 6px; background: transparent; color: var(--ink, var(--text)); font: inherit; cursor: pointer; } .mediaoff .mo-b:hover, .mediaoff .mo-b:focus-visible { border-color: var(--accent); outline: none; } .mediaoff .mo-b:disabled { opacity: .5; cursor: default; } .mediaoff svg { flex: none; }'; document.head.append(st); }
    let j = null; try { j = await root.APP.call('media_offline', {}); } catch (e) {}
    let c = document.getElementById('mediaOff');
    if (!j || !j.n) { if (c) c.remove(); return j; }
    if (!c) { c = document.createElement('span'); c.id = 'mediaOff'; c.className = 'mediaoff'; c.setAttribute('role', 'status'); bar.insertBefore(c, (typeof before === 'string' ? bar.querySelector(before) : before) || null); }
    c.innerHTML = '<span class="mo-t">' + WARN + '<span></span></span><button type="button" class="mo-b">' + LINK + '<span></span></button>';
    const t = c.querySelector('.mo-t'), b = c.querySelector('.mo-b');
    t.lastChild.textContent = LC.t('mrel.bar', { n: j.n }); t.title = LC.t('mrel.tip', { f: (j.names || []).join('、') });
    b.lastChild.textContent = LC.t('mrel.btn'); b.title = LC.t('mrel.btnTip');
    b.onclick = async () => {
      b.disabled = true; let r = null; try { r = await root.APP.call('media_relink', {}); } catch (e) { r = { error: String(e) }; }
      b.disabled = false; if (r && r.error) root.TLSHARED.toast(r.error, { ms: 7000 });
    };
    return j;
  }
  root.TLSHARED.mediaOff = mediaOff;
})(typeof window !== 'undefined' ? window : this);
