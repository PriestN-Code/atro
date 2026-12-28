/* tasks.js —— ux90：背景任務狀態（訪談 preview.html／短片 reel.html 共用）
   資料來源只有一個：main.js 的 TASKS（'tasks:update' 整份清單、tasks_get 開頁取一次）。
   ① 頂列任務區 #taskChip：有任務才出現；點／Enter／Space 展開清單（名稱、第幾步、進度、剩餘、取消、失敗原因＋重試＋看紀錄）。
   ② gate(規則)：依賴未完成的功能元件 → aria-disabled＋沙漏圖示＋tooltip（不靜默）；完成時吐司一次；失敗時 tooltip 寫原因。
   文字全在 TK_TX（規則 19：鍵＝用途、{n} 佔位符、註解寫字數上限）；顏色只用 theme.css token（三主題）；icon 優先，面板沒有說明文字。 */
(function (root) {
  'use strict';
  const TK_TX = {
    names: { review: LC.t('review.task'), model: LC.t('tasks.names.model'), flow: LC.t('tasks.names.flow'), flowQueue: LC.t('tasks.names.flowQueue'), flowAuto: LC.t('tasks.names.flowAuto'), asr: LC.t('tasks.names.asr'), faces: LC.t('tasks.names.faces'), beats: LC.t('tasks.names.beats'), tags: LC.t('tasks.names.tags'), skin: LC.t('tasks.names.skin'), render: LC.t('tasks.names.render'), export: LC.t('tasks.names.export'), proxy: LC.t('tasks.names.proxy'), mem: LC.t('tasks.names.mem'), heal: LC.t('tasks.names.heal'), seam: LC.t('tasks.names.seam') },   // 任務名 ≤6 字
    steps: { rescan: LC.t('tasks.steps.rescan'), setup: LC.t('tasks.steps.setup'), sync: LC.t('tasks.steps.sync'), cam_check: LC.t('tasks.steps.cam_check'), transcript: LC.t('tasks.steps.transcript'), captions: LC.t('tasks.steps.captions'), cleanup: LC.t('tasks.steps.cleanup'), cuts: LC.t('tasks.steps.cuts'), switch: LC.t('tasks.steps.switch'), apply_cuts: LC.t('tasks.steps.apply_cuts'), project: LC.t('tasks.steps.project'), mp4: LC.t('tasks.steps.mp4'), proxies: LC.t('tasks.steps.proxies'), windows: LC.t('tasks.steps.windows'), select: LC.t('tasks.steps.select'), speech: LC.t('tasks.steps.speech'), decide: LC.t('tasks.steps.decide'), pacing: LC.t('tasks.steps.pacing'), thumbnail: LC.t('tasks.steps.thumbnail') },   // 流程步驟名 ≤6 字
    chipTip: LC.t('tasks.chipTip'),                    // 頂列鈕 tooltip／aria-label
    chipTipFail: LC.t('tasks.chipTipFail'),       // 有失敗時
    chipTipDone: LC.t('tasks.chipTipDone'),                    // 剛完成（淡出前）
    simpleTip: LC.t('tasks.simpleTip'),               // R2：這台電腦用簡化分析的小圖示 tooltip（C4-9 退路）
    vlmStart: LC.t('tasks.vlmStart'),                       // 流程在開本機 AI 看圖伺服器時（頂列鈕＋清單列，≤12 字）
    stepOf: LC.t('tasks.stepOf'),                  // 頂列鈕文字：「分析流程：亮點挑選（2／3）」≤16（C1 #4：寫步驟名）
    stepName: LC.t('tasks.stepName'),                           // 清單列：「分析流程：逐字稿」
    queueLeft: LC.t('tasks.queueLeft'), queueLast: LC.t('tasks.queueLast'), queueFailNext: LC.t('tasks.queueFailNext'), queueFailLast: LC.t('tasks.queueFailLast'), queueDoneRow: LC.t('tasks.queueDoneRow'), queueDoneToast: LC.t('tasks.queueDoneToast'), queueStopped: { cancel: LC.t('tasks.queueStopped.cancel'), pause: LC.t('tasks.queueStopped.pause') }, queueStoppedChip: { cancel: LC.t('tasks.queueStoppedChip.cancel'), pause: LC.t('tasks.queueStoppedChip.pause') },   // 排隊執行選取的項目（t.queue＝{items, n, left, at}）：還沒做的步驟、停下來之後怎麼做
    stepCount: LC.t('tasks.stepCount'),                          // 清單列副標
    elapsed: LC.t('tasks.elapsed'),                                    // 清單列：已經過
    leave: LC.t('tasks.leaveHint'),                               // 預估剩餘 ≥10 分的訪談分析／代理檔：提示可以先去做別的事
    remain: LC.t('tasks.remain'),                                   // 清單列：預估剩餘
    estRange: LC.t('tasks.estRange'),
    asr: { download: LC.t('tasks.asr.download'), load: LC.t('tasks.asr.load'), prep: LC.t('tasks.asr.prep'), asr: LC.t('tasks.asr.asr'), speed: LC.t('tasks.asr.speed'), est: LC.t('tasks.asr.est'), post: LC.t('tasks.asr.post'), gpu: LC.t('tasks.asr.gpu'), mac: LC.t('tasks.asr.mac'), cpu: LC.t('tasks.asr.cpu'), busy: LC.t('tasks.asr.busy') },   // asrst：逐字稿現在在做什麼
    asrBusy: { vlm_gpu: LC.t('asr.busy.vlm_gpu'), vlm: LC.t('asr.busy.vlm'), proxy: LC.t('asr.busy.proxy'), cam: LC.t('asr.busy.cam'), faces: LC.t('asr.busy.faces'), export: LC.t('asr.busy.export'), asr: LC.t('asr.busy.asr'), flow: LC.t('asr.busy.flow'), ffmpeg: LC.t('asr.busy.ffmpeg'), other: LC.t('asr.busy.other') },
    asrWhy: { no_nvidia: LC.t('asrgpu.why.no_nvidia'), driver_old: LC.t('asrgpu.why.driver_old'), no_cublas: LC.t('asrgpu.why.no_cublas'), load_failed: LC.t('asrgpu.why.load_failed') },
    schedWhy: { battery: LC.t('tasks.schedWhy.battery'), user: LC.t('tasks.schedWhy.user'), heavy: LC.t('tasks.schedWhy.heavy'), decode: LC.t('tasks.schedWhy.decode') },   // O5：排隊原因（清單列副標，≤14 字）
    queued: LC.t('tasks.queued'),                                     // 清單列：還沒開始
    proxyWait: LC.t('tasks.proxyWait'), proxyRedo: LC.t('tasks.proxyRedo'),   // U2：舊規格代理檔背景重做（≤14 字）
    proxyBg: LC.t('tasks.proxyBg'),   // proxy2：Mac 短片背景整支代理（≤10 字）
                    // C1 #5：代理檔排在分析之後時的清單列（≤14 字）
    modelName: LC.t('tasks.modelName'), modelSub: LC.t('tasks.modelSub'), modelPaused: LC.t('tasks.modelPaused'), modelVerify: LC.t('tasks.modelVerify'), modelCheck: LC.t('tasks.modelCheck'),   // C4-3：模型下載（清單列名稱／副標／暫停中／驗證中／檢查舊檔）
    pause: LC.t('tasks.pause'),                     // C1 #2：暫停 icon tooltip
    resume: LC.t('tasks.resume'),                                       // 已取消／已暫停／中斷 → 繼續 icon tooltip
    stoppedChip: { cancel: LC.t('tasks.stoppedChip.cancel'), pause: LC.t('tasks.stoppedChip.pause'), crash: LC.t('tasks.stoppedChip.crash'), model: LC.t('tasks.stoppedChip.model'), disk: LC.t('tasks.stoppedChip.disk') },   // 頂列鈕文字（≤8）
    stoppedSub: {                                         // 清單列副標；{n}／{N}＝已完成步驟／全部步驟，{k}＝第幾步
      cancel: LC.t('tasks.stoppedSub.cancel'),
      pause: LC.t('tasks.stoppedSub.pause'),
      model: LC.t('tasks.stoppedSub.model'),
      crash: LC.t('tasks.stoppedSub.crash'),
      disk: LC.t('tasks.stoppedSub.disk') },   // proxy2：磁碟剩不到 10 GB，背景代理停下
    stoppedAsk: LC.t('tasks.stoppedAsk'),                                // 中斷列的問句（接在副標後）
    progWin: LC.t('tasks.progWin'), progSeg: LC.t('tasks.progSeg'),   // C1 #3：n／N 進度（清單列副標）
    nextTalk: LC.t('tasks.nextTalk'),                  // C1 #6：訪談分析完成後的吐司後半句
    nextReel: LC.t('tasks.nextReel'),            // 短片
    resumeFail: LC.t('tasks.resumeFail'),
    /* C2：按〔AI分析〕前預估（{t}＝約幾分鐘） */
    estTalk: LC.t('tasks.estTalk'), estReel: LC.t('tasks.estReel'),
    doneRow: LC.t('tasks.doneRow'),                                      // 清單列：完成列
    cancelled: LC.t('tasks.cancelled'),                                  // 清單列：使用者取消
    cancel: LC.t('tasks.cancel'),                               // 取消 icon tooltip
    retry: LC.t('tasks.retry'),                                        // 重試 icon tooltip
    log: LC.t('tasks.log'),
    fix: LC.t('repair.fixTip'),                                      // aifirst：AI 幫我修 icon tooltip                                      // 紀錄 icon tooltip
    dismiss: LC.t('tasks.dismiss'),                                  // 失敗列 ✕ tooltip
    failRow: LC.t('tasks.failRow'),                                 // 清單列：失敗原因一行（{e}＝原因，截 80 字）
    failUnknown: LC.t('tasks.failUnknown'),           // 沒有原因時
    waitTip: LC.t('tasks.waitTip'),             // 依賴功能 tooltip ≤28 字；{eta}＝「（約 3 分鐘）」或空
    waitEta: LC.t('tasks.waitEta'),                                // eta 片段
    waitToast: LC.t('tasks.waitToast'),     // 點了等待中的功能 → 吐司
    failTip: LC.t('tasks.failTip'),         // 依賴功能 tooltip（任務失敗時）
    doneToast: LC.t('tasks.doneToast'),                    // 任務完成吐司（每次只一次）
    failToast: LC.t('tasks.failToast'),                         // 任務失敗吐司
    /* stop91：對時失敗要使用者決定（流程停在影音對齊） */
    tcAuto: LC.t('tasks.tcAuto'),                     // 清單列標黃提示
    /* who104（作者）：影音漂移整集 ≥ 1 格 → 不停流程，先照設定修正，這裡問要不要切 */
    cudaName: LC.t('tasks.cuda.name'), cudaDl: LC.t('tasks.cuda.download'), cudaAsk: LC.t('tasks.cuda.ask'), cudaOff: LC.t('tasks.cuda.off'), cudaCopied: LC.t('cudaask.copied'), encName: LC.t('gpuenc.task'),
    seamRedo: LC.t('tasks.seamRedo'),
    driftName: LC.t('tasks.driftName'),                                 // 清單列名稱 ≤6
    driftSub: LC.t('tasks.driftSub'),   // 清單列副標
    driftQ: LC.t('tasks.driftQ'),
    driftFix: LC.t('tasks.driftFix'), driftKeep: LC.t('tasks.driftKeep'), driftRemember: LC.t('tasks.driftRemember'),
    driftDone: { fix: LC.t('tasks.driftDone.fix'), keep: LC.t('tasks.driftDone.keep') },
    needChip: LC.t('tasks.needChip'),                            // 頂列鈕文字 ≤12
    chipTipNeed: LC.t('tasks.chipTipNeed'),    // 頂列鈕 tooltip
    needSub: LC.t('tasks.needSub'),      // 清單列副標 ≤24
    needItem: LC.t('tasks.needItem'),                // 每項標題
    needNoSound: LC.t('tasks.needNoSound'), needNoSoundTip: LC.t('tasks.needNoSoundTip'),
    needKind: { camera: LC.t('tasks.needKind.camera'), source: LC.t('tasks.needKind.source'), main: LC.t('tasks.needKind.main') },
    needTc: LC.t('tasks.needTc'), needTcNo: LC.t('tasks.needTcNo'),
    needOffset: LC.t('tasks.needOffset'), needOffsetPh: LC.t('tasks.needOffsetPh'), needAlign: LC.t('tasks.needAlign'),
    needIgnore: LC.t('tasks.needIgnore'), needGo: LC.t('tasks.needGo'), needBad: LC.t('tasks.needBad'),
    panel: LC.t('tasks.panel'),                                    // 面板 aria-label
    min: LC.t('tasks.min'), sec: LC.t('tasks.sec'), less: LC.t('tasks.less'), hm: LC.t('tasks.hm')       // 時間字
  };
  const T = (k, o) => { let s = TK_TX[k] || k; if (o) for (const q in o) s = s.split('{' + q + '}').join(o[q] == null ? '' : o[q]); return s; };
  const S = (b) => '<svg class="ico" viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">' + b + '</svg>';
  const ICON = {
    busy: S('<path d="M8 2.2a5.8 5.8 0 1 0 5.8 5.8" class="tk-spin"/>'),
    warn: S('<path d="M8 2 14.2 13H1.8z"/><path d="M8 6.5v3.2M8 11.6v.1"/>'),
    done: S('<path d="m3 8.5 3.2 3.2L13 4.8"/>'),
    wait: '<svg class="tk-hg" viewBox="0 0 12 12" width="11" height="11" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M3 1.5h6M3 10.5h6M3.6 1.5c0 2.2 1.6 2.6 2.4 4.5C5.2 7.9 3.6 8.3 3.6 10.5M8.4 1.5C8.4 3.7 6.8 4.1 6 6c.8 1.9 2.4 2.3 2.4 4.5"/></svg>',
    cancel: S('<path d="m4 4 8 8M12 4l-8 8"/>'),
    retry: S('<path d="M13 3.2V6.6H9.6"/><path d="M12.7 6.6A5 5 0 1 0 13 9"/>'),
    fix: S('<path d="M10.5 2.5a3 3 0 0 0-3.8 3.8L2.5 10.5l3 3 4.2-4.2a3 3 0 0 0 3.8-3.8l-1.8 1.8-1.7-.3-.3-1.7z"/>'),   // aifirst：扳手（AI 幫我修）
    log: S('<path d="M4 1.8h5.2L12 4.6v9.6H4z"/><path d="M9 1.8v3h3M6 8h4M6 10.6h4"/>'),
    clock: S('<circle cx="8" cy="8" r="5.8"/><path d="M8 4.6V8l2.3 1.4"/>'),
    edit: S('<path d="M3 13h2.6L13 5.6 10.4 3 3 10.4z"/><path d="M9 4.4l2.6 2.6"/>'),
    skip: S('<path d="M3 3.5v9l6-4.5zM11 3.5v9"/>'),
    wave: S('<path d="M1.8 8h1.6M5.2 5v6M7.8 2.8v10.4M10.4 5.6v4.8M12.6 8h1.6"/>'),   /* syncwave：波形對齊 */
    pause: S('<path d="M5.5 3.5v9M10.5 3.5v9"/>'),
    dl: S('<path d="M8 2.2v8M4.8 7.2 8 10.4l3.2-3.2M3 13.4h10"/>'), ask: S('<path d="M2.5 3h11v8h-6l-3 2.5V11h-2z"/>'), mute: S('<path d="M4 11V7a4 4 0 0 1 8 0v4l1 1.4H3zM2.5 2l11 12"/>'),   /* cudachk：沒用到顯卡的提醒 */
    play: S('<path d="M5 3.2v9.6l8-4.8z"/>'),
    lite: S('<rect x="4" y="4" width="8" height="8" rx="1.2"/><path d="M6.5 1.8V4M9.5 1.8V4M6.5 12v2.2M9.5 12v2.2M1.8 6.5H4M1.8 9.5H4M12 6.5h2.2M12 9.5h2.2"/>'),   /* R2：簡化分析（晶片）*/
  };
  const CSS = '' +
    '#taskChip { position: relative; flex: none; display: inline-flex; align-items: center; gap: 6px; height: 32px; padding: 0 10px; border: 1px solid transparent; border-radius: var(--r, 6px); background: transparent; color: var(--text2, inherit); font: 13.5px/1 var(--sans, inherit); cursor: pointer; white-space: nowrap; }' +
    '#taskChip[hidden] { display: none; } #taskChip:hover, #taskChip:focus-visible, #taskChip[aria-expanded="true"] { border-color: var(--accent); background: var(--panel); color: var(--ink, inherit); }' +
    '#taskChip .tk-t { max-width: 16em; overflow: hidden; text-overflow: ellipsis; } #taskChip .tk-n { min-width: 16px; height: 16px; padding: 0 4px; box-sizing: border-box; border-radius: 8px; background: var(--accent-fill, var(--accent)); color: #fff; font-size: 11px; line-height: 16px; text-align: center; }' +
    '#taskChip .tk-bar { position: absolute; left: 8px; right: 8px; bottom: 2px; height: 2px; background: var(--line); border-radius: 1px; overflow: hidden; } #taskChip .tk-bar b { display: block; height: 100%; width: 0; background: var(--accent); transition: width .4s; } #taskChip .tk-bar.ind b { width: 35%; animation: tkInd 1.4s ease-in-out infinite; }' +
    '#taskChip.err { color: var(--bad); } #taskChip.ok { color: var(--ok); } #taskChip.need { color: var(--warn); }' +
    '#taskPop .tk-row.need .tk-ic { color: var(--warn); } #taskPop .tk-need { grid-column: 1 / 4; display: grid; gap: 8px; padding: 2px 0 2px 28px; } #taskPop .tk-ni { display: grid; gap: 4px; } #taskPop .tk-nl { font-size: 13.5px; color: var(--ink, inherit); } #taskPop .tk-no { display: flex; align-items: center; gap: 4px; }' +
    '#taskPop .tk-no button, #taskPop .tk-go { width: 30px; height: 30px; padding: 0; display: grid; place-items: center; border: 1px solid transparent; border-radius: 6px; background: transparent; color: var(--text2, inherit); cursor: pointer; } #taskPop .tk-no button:hover, #taskPop .tk-no button:focus-visible, #taskPop .tk-go:hover:not(:disabled), #taskPop .tk-go:focus-visible { border-color: var(--accent); background: var(--panel); color: var(--ink, inherit); outline: none; } #taskPop .tk-no button[aria-pressed="true"] { background: var(--act-bg, var(--accent)); color: var(--act-fg, #fff); border-color: var(--accent); } #taskPop .tk-no button:disabled, #taskPop .tk-go:disabled { opacity: .4; cursor: not-allowed; }' +
    '#taskPop .tk-rv .tk-need, #flowReview .tk-rv .tk-need { grid-column: auto; padding: 0; } .tk-rv .tk-go { justify-self: end; } #taskPop .tk-rv button.tk-go, #flowReview .tk-rv button.tk-go { width: auto; display: flex; align-items: center; gap: 4px; padding: 0 10px; border-color: var(--line2); } .tk-rv .tk-sum { font-size: 13px; line-height: 1.5; } .tk-rv .tk-ni { display: grid; gap: 4px; padding-top: 6px; border-top: 1px solid var(--line); } .tk-rv .tk-nl { display: grid; grid-template-columns: auto 1fr; column-gap: 6px; align-items: center; overflow-wrap: anywhere; } .tk-rv .tk-why { grid-column: 1 / -1; font-size: 12.5px; line-height: 1.45; color: var(--text2, inherit); }' +
    '.tk-rv .tk-lv { width: 8px; height: 8px; border-radius: 50%; background: var(--bad); } .tk-rv .tk-lv.mid { background: var(--warn); } .tk-rv .tk-view, .tk-rv .tk-txt button { justify-self: start; min-height: 30px; padding: 2px 10px; border: 1px solid var(--line2); border-radius: 6px; background: transparent; color: inherit; font: inherit; cursor: pointer; } .tk-rv .tk-ask { display: grid; gap: 6px; padding: 8px 10px; border: 1px solid var(--warn); border-radius: 6px; } #taskPop .tk-txt, #flowReview .tk-txt { flex-wrap: wrap; } #taskPop .tk-txt button, #flowReview .tk-txt button { width: auto; height: auto; min-height: 30px; padding: 2px 10px; border-color: var(--line2); white-space: nowrap; }' +
    '#flowReview .tk-need { display: grid; gap: 8px; } #flowReview .tk-no { display: flex; align-items: center; gap: 4px; } #flowReview .tk-no button[aria-pressed="true"] { border-color: var(--accent); }' +
    '#taskPop .tk-ab { display: flex; flex-direction: column; gap: 6px; } #taskPop .tk-ab button { display: flex; align-items: center; gap: 6px; min-height: 36px; padding: 4px 10px; text-align: left; border: 1px solid transparent; border-radius: 6px; background: transparent; color: var(--ink, inherit); font: inherit; font-size: 13.5px; cursor: pointer; } #taskPop .tk-ab button:hover, #taskPop .tk-ab button:focus-visible { border-color: var(--accent); } #taskPop .tk-rem { display: inline-flex; align-items: center; gap: 6px; font-size: 13.5px; color: var(--text2, inherit); }' +
    '#taskPop .tk-no input { width: 84px; height: 30px; box-sizing: border-box; padding: 0 6px; border: 1px solid var(--line2); border-radius: 6px; background: var(--bg); color: var(--ink, inherit); font: inherit; } #taskPop .tk-no input.bad { border-color: var(--bad); } #taskPop .tk-go { justify-self: end; width: auto; padding: 0 10px; }' +
    '@keyframes tkInd { 0% { margin-left: 0; } 50% { margin-left: 65%; } 100% { margin-left: 0; } } @keyframes tkSpin { to { transform: rotate(360deg); } }' +
    '.tk-spin { transform-origin: 8px 8px; animation: tkSpin 1s linear infinite; } @media (prefers-reduced-motion: reduce) { .tk-spin, #taskChip .tk-bar.ind b { animation: none; } }' +
    '.tk-lite { display: inline-grid; place-items: center; flex: none; color: var(--warn); cursor: help; } .tk-lite svg { width: 14px; height: 14px; } .tk-nm .tk-lite { margin-left: 6px; vertical-align: -2px; }' +
    '@media (max-width: 900px) { #taskChip .tk-t { display: none; } }' +
    '#taskPop { position: fixed; z-index:var(--z-popover); width: 340px; max-width: calc(100vw - 16px); max-height: 60vh; overflow: auto; box-sizing: border-box; padding: 6px; background: var(--panel); color: var(--ink, inherit); border: 1px solid var(--line2); border-radius: var(--r, 8px); box-shadow: 0 8px 24px rgba(0,0,0,.45); font: 13.5px/1.35 var(--sans, inherit); }' +
    '#taskPop[hidden] { display: none; } #taskPop .tk-row { display: grid; grid-template-columns: 20px 1fr auto; gap: 2px 8px; align-items: center; padding: 7px 8px; border-radius: 6px; } #taskPop .tk-row + .tk-row { border-top: 1px solid var(--line); }' +
    '#taskPop .tk-ic { color: var(--text2, inherit); display: grid; place-items: center; } #taskPop .tk-row.error .tk-ic { color: var(--bad); } #taskPop .tk-row.done .tk-ic { color: var(--ok); }' +
    '#taskPop .tk-nm { font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; } #taskPop .tk-sub { grid-column: 2 / 4; color: var(--text2, inherit); font-size: 13.5px; user-select: text; word-break: break-all; } #taskPop .tk-row.error .tk-sub { color: var(--bad); } #taskPop .tk-row .tk-sub.tk-q { color: var(--text2, inherit); word-break: normal; overflow-wrap: anywhere; }' +
    '#taskPop .tk-acts { display: inline-flex; gap: 2px; } #taskPop .tk-acts button { width: 28px; height: 28px; padding: 0; display: grid; place-items: center; border: 1px solid transparent; border-radius: 6px; background: transparent; color: var(--text2, inherit); cursor: pointer; } #taskPop .tk-acts button:hover, #taskPop .tk-acts button:focus-visible { border-color: var(--accent); background: var(--bg); color: var(--ink, inherit); }' +
    '#taskPop .tk-pb { grid-column: 2 / 4; height: 3px; background: var(--line); border-radius: 2px; overflow: hidden; } #taskPop .tk-pb b { display: block; height: 100%; width: 0; background: var(--accent); } #taskPop .tk-pb.ind b { width: 35%; animation: tkInd 1.4s ease-in-out infinite; }' +
    '.tk-wait { position: relative; opacity: .55; cursor: not-allowed !important; } .tk-wait > .tk-hgw { position: absolute; right: 1px; bottom: 1px; width: 13px; height: 13px; display: grid; place-items: center; border-radius: 7px; background: var(--panel); color: var(--warn); pointer-events: none; } .tk-wait .tk-hgw svg { animation: tkHg 2.4s ease-in-out infinite; } @keyframes tkHg { 0%, 40% { transform: rotate(0); } 60%, 100% { transform: rotate(180deg); } }' +
    '.tk-fail { position: relative; } .tk-fail > .tk-hgw { position: absolute; right: 1px; bottom: 1px; width: 13px; height: 13px; display: grid; place-items: center; border-radius: 7px; background: var(--panel); color: var(--bad); pointer-events: none; } .tk-fail .tk-hgw svg { width: 11px; height: 11px; }' +
    '.tk-sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }';

  const ST = { need: {}, armed: {}, reviewOpen: false, list: [], seen: {}, gates: [], opt: {}, chip: null, pop: null, live: null, open: false, first: true, mo: null, raf: 0 };
  const el = (t, c, h) => { const e = document.createElement(t); if (c) e.className = c; if (h != null) e.innerHTML = h; return e; };
  const active = t => t.state === 'running' || t.state === 'queued';
  const cudaWarn = t => t.state === 'notice' && (t.cuda && !t.txReady || t.enc || t.kind === 'seam');   /* cudachk、接縫空檔：只有這則提醒時，頂列鈕也要是警示色＋名稱（不是打勾） */
  const fmtT = s => { s = Math.max(0, Math.round(s || 0)); if (s < 60) return s < 5 ? T('less') : T('sec', { n: s }); const m = Math.round(s / 60); return m >= 60 ? Math.floor(m / 60) + ':' + String(m % 60).padStart(2, '0') : T('min', { n: m }); };
  const fmtClock = s => { s = Math.max(0, Math.round(s || 0)); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); };
  /* asrst：逐字稿「現在在做什麼」一行（t.stage＝core 寫進 run_state 的階段，含 busy＝同時在跑的重活） */
  const fill_ = (s, o) => { for (const q in o) s = String(s).split('{' + q + '}').join(o[q] == null ? '' : o[q]); return s; };
  const hms = s => { s = Math.max(0, Math.round(s || 0)); const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60, x = s % 60, z = n => String(n).padStart(2, '0'); return h ? h + ':' + z(m) + ':' + z(x) : m + ':' + z(x); };
  function stageText(t) {
    const s = t.stage, A = TK_TX.asr; if (!s || !A[s.k]) return '';
    const dev = s.device === 'cuda' ? fill_(A.gpu, { name: s.gpu || 'NVIDIA' }) : s.device === 'mlx' ? A.mac : s.device === 'cpu' ? fill_(A.cpu, { why: fill_(TK_TX.asrWhy[s.reason] || '', { min: '551.61' }) + (s.reason === 'load_failed' && s.error ? ' ' + String(s.error).slice(0, 80) : '') }) : '';
    const L = [fill_(A[s.k], { m: s.model || '', dev, done: s.k === 'download' ? ((s.done || 0) / 1073741824).toFixed(2) : hms(s.done_s), total: s.k === 'download' ? ((s.total || 0) / 1073741824).toFixed(2) : hms(s.total_s), speed: ((s.speed || 0) / 1048576).toFixed(1), el: hms(s.el_s) }).replace(/[（(][）)]/, '')];
    if (s.k === 'asr') { if (s.per_hour) L.push(fill_(A.speed, { n: s.per_hour })); else if (s.est) L.push(fill_(A.est, { a: s.est[0], b: s.est[1] })); }
    if (s.busy && s.busy.length) L.push(fill_(A.busy, { what: s.busy.map(k => TK_TX.asrBusy[k] || k).join(LC.t('main.x.tasks.005')) }));
    return L.join(LC.t('main.x.tasks.004'));
  }
  const nameOf = t => (t.kind === 'flow' && t.queue ? TK_TX.names.flowQueue : t.kind === 'flow' && t.group === 'sub' ? TK_TX.names.flowSub : t.kind === 'flow' && t.auto ? TK_TX.names.flowAuto : TK_TX.names[t.kind]) || t.kind;   /* 設定改了自動重算：任務名顯示「重新計算」（≤6 字） */
  const stepNm = id => (TK_TX.steps[id] || (ST.opt.stepNames && ST.opt.stepNames[id]) || id);
  const fullName = t => t.kind === 'model' ? T('modelName', { name: t.label || '' }) : t.kind === 'proxy' && t.waitFlow && t.state === 'queued' ? T('proxyWait') : t.kind === 'proxy' && t.redo ? T('proxyRedo') : t.kind === 'proxy' && t.bg ? T('proxyBg') : t.ask ? T('driftName') : t.cuda && !t.txReady ? T('cudaName') : t.enc ? T('encName') : t.kind === 'flow' && t.phase === 'vlm_start' ? T('vlmStart') : t.kind === 'flow' && t.stepId ? T('stepName', { task: nameOf(t), step: stepNm(t.stepId) }) : nameOf(t);
  const etaOf = t => t.state === 'running' && t.eta != null && t.eta > 0 ? Math.max(1, t.eta - Math.round((Date.now() - (t._rx || Date.now())) / 1000)) : null;
  const toast = (m, o) => { try { (ST.opt.toast || (root.TLSHARED && root.TLSHARED.toast) || (() => {}))(m, o); } catch (e) {} };
  const say = m => { if (ST.live) { ST.live.textContent = ''; setTimeout(() => { ST.live.textContent = m; }, 30); } };

  function onList(L) {
    L = Array.isArray(L) ? L : []; const now = Date.now();
    for (const t of L) { const o = ST.list.find(q => q.id === t.id); t._rx = o && o.eta === t.eta ? o._rx : now; }
    const prev = ST.list; ST.list = L;
    if (!ST.first) for (const t of L) {   /* 轉場通知：只在這次看到 running→done／error 時一次 */
      const o = prev.find(q => q.id === t.id); const key = t.id + ':' + (t.t1 || 0);
      if (ST.seen[key] || !o || !active(o) || active(t)) continue;
      ST.seen[key] = 1;
      if (t.state === 'done') { const m = t.queue ? T('queueDoneToast') : T('doneToast', { task: nameOf(t) }) + (t.kind === 'flow' && t.next ? LC.t('main.x.tasks.001') + T(t.next === 'reel' ? 'nextReel' : 'nextTalk') : ''); toast(m, t.next ? { sticky: true, onClick: () => { if (ST.opt && ST.opt.goNext) ST.opt.goNext(t.next); else toggle(true); } } : undefined); say(m); }   /* C1 #6：分析完成後說下一步按哪裡；U1：有「下一步」的吐司不自動消失、點本體＝前往（短片＝自動排片鈕；訪談＝打開任務面板）、可按 ✕ 關 */
      else if (t.state === 'error' && !t.cancelled) { const m = T('failToast', { task: fullName(t), e: (t.err || T('failUnknown')).slice(0, 60) }); toast(m, { ms: 4000 }); say(m); }
    }
    ST.first = false; render(); applyGates();
  }

  function chipText() {
    const A = ST.list.filter(active), F = ST.list.filter(t => t.state === 'error' && !t.cancelled), N = ST.list.filter(t => t.state === 'need_user');
    if (N.length) return T('needChip', { name: nameOf(N[0]) });
    if (A.length) { const t = A.find(q => q.kind === 'flow') || A[0]; if (t.kind === 'flow' && t.phase === 'vlm_start') return T('vlmStart'); return t.kind === 'flow' && t.steps > 1 ? T('stepOf', { name: nameOf(t), step: t.stepId ? stepNm(t.stepId) : '', i: t.step, n: t.steps }) : nameOf(t) + (t.pct != null ? ' ' + t.pct + '%' : ''); }
    const SP = ST.list.filter(t => t.state === 'stopped'); if (SP.length) return (SP[0].queue && T('queueStoppedChip')[SP[0].why]) || T('stoppedChip')[SP[0].why] || T('stoppedChip').cancel;
    if (F.length) return nameOf(F[0]); const V = reviewTask(); if (V) return LC.t('review.chip', { n: V.review.length + '' }); const W = ST.list.find(cudaWarn); if (W) return fullName(W); const D = ST.list.filter(t => t.state === 'done'); return D.length ? nameOf(D[0]) : '';
  }
  function render() {
    const c = ST.chip; if (!c) return;
    const A = ST.list.filter(active), F = ST.list.filter(t => t.state === 'error' && !t.cancelled), shown = ST.list.filter(t => active(t) || t.state === 'done' || t.state === 'need_user' || t.state === 'notice' || t.state === 'stopped' || (t.state === 'error' && !t.cancelled));
    c.hidden = !shown.length; flowReview();
    if (!shown.length) { if (ST.open) toggle(false); return; }
    const N = ST.list.filter(t => t.state === 'need_user'), SP = ST.list.filter(t => t.state === 'stopped');
    const V = reviewTask(), mode = N.length ? 'need' : A.length ? 'run' : SP.length ? 'stop' : F.length ? 'err' : V ? 'need' : ST.list.some(cudaWarn) ? 'cuda' : 'ok'; c.classList.toggle('err', mode === 'err'); c.classList.toggle('ok', mode === 'ok'); c.classList.toggle('need', mode === 'need' || mode === 'stop' || mode === 'cuda');
    const tip = mode === 'cuda' ? chipText() : mode === 'need' ? (N.length ? T('chipTipNeed', { n: N.length }) : reviewSummary(V.review)[0] || '') : mode === 'stop' ? chipText() : mode === 'run' ? T('chipTip', { n: A.length }) : mode === 'err' ? T('chipTipFail', { f: F.length }) : T('chipTipDone');
    c.title = tip + (chipText() && chipText() !== tip ? LC.t('main.x.tasks.002') + chipText() : '');   /* B3：停止模式的 tip 本來就是頂列文字，不再重複成「分析中斷了：分析中斷了」 */ c.setAttribute('aria-label', c.title); c.dataset.mode = mode;
    const t0 = A.find(q => q.kind === 'flow') || A[0], pc = t0 && t0.pct != null ? t0.pct : null, ind = mode === 'run' && pc == null && !(t0 && t0.kind === 'flow' && t0.steps > 1);
    const fp = t0 && t0.kind === 'flow' && t0.steps > 1 ? Math.round((((t0.step - 1) + (pc != null ? pc / 100 : 0)) / t0.steps) * 100) : pc;
    const lite = shown.some(t => t.simple); if (lite) { c.title += LC.t('main.x.tasks.003') + T('simpleTip'); c.setAttribute('aria-label', c.title); }   /* R2：有任務用簡化分析＝頂列鈕多一顆小晶片 icon，tooltip 補一句 */
    c.innerHTML = (mode === 'run' ? ICON.busy : mode === 'stop' ? ICON.pause : mode === 'err' || mode === 'need' || mode === 'cuda' ? ICON.warn : ICON.done) + '<span class="tk-t"></span>' + (lite ? '<span class="tk-lite" aria-hidden="true">' + ICON.lite + '</span>' : '') + (shown.length > 1 ? '<span class="tk-n"></span>' : '') + (mode === 'run' ? '<span class="tk-bar' + (ind ? ' ind' : '') + '"><b style="width:' + (ind ? '' : Math.max(3, fp || 0) + '%') + '"></b></span>' : '');
    c.querySelector('.tk-t').textContent = chipText(); const n = c.querySelector('.tk-n'); if (n) n.textContent = String(shown.length);
    if (ST.open) fill();
  }
  function fill() {
    const p = ST.pop; if (!p) return; p.replaceChildren();
    const shown = ST.list.filter(t => active(t) || t.state === 'done' || t.state === 'need_user' || t.state === 'notice' || t.state === 'stopped' || (t.state === 'error' && !t.cancelled));
    for (const t of shown) {
      const r = el('div', 'tk-row ' + (t.state === 'error' ? 'error' : t.state === 'done' ? 'done' : t.state === 'need_user' || t.state === 'notice' || t.state === 'stopped' ? 'need' : 'run')); r.dataset.id = t.id; r.dataset.kind = t.kind;
      r.append(el('span', 'tk-ic', t.state === 'stopped' ? ICON.pause : t.state === 'error' || t.state === 'need_user' || t.state === 'notice' ? ICON.warn : t.state === 'done' ? ICON.done : ICON.busy));
      const nm = el('span', 'tk-nm'); nm.textContent = fullName(t); nm.title = nm.textContent; r.append(nm);
      if (t.simple) { const li = el('span', 'tk-lite', ICON.lite); li.title = T('simpleTip'); li.setAttribute('role', 'img'); li.setAttribute('aria-label', T('simpleTip')); li.dataset.k = 'simple'; nm.append(li); }   /* 放在名稱裡面（列是 3 欄格線，不另開一欄） */   /* R2：這步改用簡化分析（C4-9 退路）：小晶片 icon＋tooltip */
      const acts = el('span', 'tk-acts'); const btn = (k, tip, fn) => { const b = el('button', null, ICON[k]); b.type = 'button'; b.title = tip; b.setAttribute('aria-label', tip); b.dataset.k = k; b.onclick = ev => { ev.stopPropagation(); fn(); }; acts.append(b); };
      if (active(t) && t.pause) btn('pause', T('pause'), () => call('tasks_pause', { id: t.id }));
      if (active(t) && t.cancel) btn('cancel', T('cancel'), () => call('tasks_cancel', { id: t.id }));
      if (t.state === 'stopped') { btn('play', T('resume'), () => call('tasks_resume', { id: t.id }).then(r => { if (r && r.error) toast(T('resumeFail', { e: String(r.error).slice(0, 60) })); })); btn('cancel', T('dismiss'), () => dismiss(t.id)); }
      if (t.state === 'notice' && t.relisten) btn('retry', LC.t('asr.ask.btn'), () => call('tasks_retry', { id: t.id }));   /* 77fix5：要不要整支重聽（開確認視窗） */
      if (t.state === 'notice') btn('cancel', T('dismiss'), () => dismiss(t.id));
      if (t.state === 'error') { btn('retry', T('retry'), () => call('tasks_retry', { id: t.id })); btn('fix', T('fix'), () => call('repair_open', { from: 'task', id: t.id })); btn('log', T('log'), () => call('tasks_log', { id: t.id })); btn('cancel', T('dismiss'), () => dismiss(t.id)); }
      r.append(acts);
      const sub = [];
      if (t.kind === 'review') sub.push(LC.t('review.chip', { n: t.review.length + '' }));
      else if (t.state === 'notice' && t.ask) sub.push(T('driftSub'));
      else if (t.state === 'notice' && (t.kind === 'mem' || t.plain)) sub.push((t.err || '').slice(0, t.kind === 'seam' ? 1500 : 400));   /* memwd：記憶體提示列、缺 CUDA 提醒（文字在 t.err） */
      else if (t.state === 'notice') sub.push(T('tcAuto') + LC.t('main.x.tasks.002') + (t.err || '').slice(0, 80));
      else if (t.state === 'need_user') sub.push(T('needSub'));
      else if (t.state === 'error') sub.push(T('failRow', { e: (t.err || T('failUnknown')).slice(0, 80) }));
      else if (t.state === 'done') sub.push(t.queue && t.queue.n ? T('queueDoneRow', { n: t.queue.n }) : T('doneRow'));
      else if (t.state === 'stopped' && t.kind === 'model') sub.push(T('modelPaused', { pct: t.pct == null ? 0 : t.pct }));
      else if (t.state === 'stopped' && t.queue && T('queueStopped')[t.why]) sub.push(T('queueStopped')[t.why].split('{k}').join(t.step).split('{N}').join(t.steps));   /* 排隊執行：停在第幾步（續跑會重新算計畫，舊的「已完成 n／N」在這裡會誤導） */
      else if (t.state === 'stopped') { sub.push(T('stoppedSub')[t.why] ? T('stoppedSub')[t.why].split('{k}').join(t.step).split('{n}').join(t.doneN == null ? 0 : t.doneN).split('{N}').join(t.steps) : T('cancelled')); if (t.prog) sub.push(T(t.prog.kind === 'seg' ? 'progSeg' : 'progWin', { n: t.prog.n, N: t.prog.N })); if (t.why === 'crash') sub.push(T('stoppedAsk')); }
      else if (t.state === 'queued' && t.waitFlow) { /* 名稱列已寫「代理檔：等分析完成後開始」，副標不重複 */ }
      else if (t.kind === 'model' && t.state !== 'queued') { sub.push(t.phase === 'verifying' ? T('modelVerify') : t.phase === 'checking' ? T('modelCheck') : T('modelSub', { done: ((t.done || 0) / 1073741824).toFixed(1), total: ((t.total || 0) / 1073741824).toFixed(1), speed: ((t.speed || 0) / 1048576).toFixed(1) })); const e = etaOf(t); if (e) sub.push(T('remain', { t: fmtT(e) })); }
      else { if (t.kind === 'flow' && t.steps > 1) sub.push(T('stepCount', { i: t.step, n: t.steps })); if (t.kind === 'flow' && t.prog && t.prog.kind !== 'pct') sub.push(T(t.prog.kind === 'seg' ? 'progSeg' : 'progWin', { n: t.prog.n, N: t.prog.N })); if (t.state === 'queued') { sub.push(T('queued')); if (t.schedWhy && T('schedWhy')[t.schedWhy]) sub.push(T('schedWhy')[t.schedWhy]); } else { sub.push(T('elapsed', { t: fmtClock((Date.now() - t.t0) / 1000) })); const e = etaOf(t); if (e) sub.push(T('remain', { t: fmtT(e) })); } }
      const sb = el('span', 'tk-sub'); sb.textContent = sub.join(LC.t('main.x.tasks.004')); if (t.kind === 'seam') sb.style.whiteSpace = 'pre-line'; r.append(sb);
      { const e3 = t.state === 'running' && (t.kind === 'flow' || t.kind === 'proxy') ? etaOf(t) : null; if (e3 && e3 >= 600) { const lv = el('span', 'tk-sub'); lv.dataset.k = 'leave'; lv.textContent = T('leave'); r.append(lv); } }   /* 長步驟（逐字稿、代理檔、MP4）：預估 ≥10 分＝多一行「可以先去做別的事」 */
      { const st = t.state === 'running' && t.kind === 'flow' ? stageText(t) : ''; if (st) { const sl = el('span', 'tk-sub tk-q'); sl.dataset.k = 'stage'; sl.textContent = st; sl.title = st; r.append(sl); } }
      if (t.queue && (active(t) || t.state === 'error')) {   /* 排隊執行：第二行＝還沒做的步驟；停下來＝處理好按重試會從這一步接著跑 */
        const L = (t.queue.left || []).map(stepNm), q2 = el('span', 'tk-sub tk-q'); q2.dataset.k = 'queue';
        q2.textContent = t.state === 'error' ? (L.length ? T('queueFailNext', { n: L.length, list: L.join(LC.t('main.x.tasks.005')) }) : T('queueFailLast')) : L.length ? T('queueLeft', { list: L.join(LC.t('main.x.tasks.005')) }) : T('queueLast'); r.append(q2); }
      if (t.state === 'need_user') r.append(needForm(t));
      if (t.state === 'notice' && t.ask) r.append(askForm(t));
      if (t.state === 'notice' && t.cuda) r.append(cudaForm(t));
      if (t.state === 'notice' && t.enc) r.append(encForm());
      if (t.state === 'notice' && t.kind === 'seam' && t.redo) r.append(seamForm());
      if (t.kind === 'review') r.append(reviewBox(t));
      if (active(t)) { const ind = t.pct == null; const pb = el('span', 'tk-pb' + (ind ? ' ind' : ''), '<b style="width:' + (ind ? '' : Math.max(2, t.pct) + '%') + '"></b>'); pb.setAttribute('role', 'progressbar'); pb.setAttribute('aria-label', fullName(t)); if (!ind) pb.setAttribute('aria-valuenow', String(t.pct)); pb.setAttribute('aria-valuemin', '0'); pb.setAttribute('aria-valuemax', '100'); r.append(pb); }
      p.append(r);
    }
  }
  function cudaForm(t) {   /* cudachk：看得到 NVIDIA 卻用 CPU——〔下載 CUDA 加速〕〔問 AI〕〔不再提醒〕 */
    const box = el('div', 'tk-need'), row = el('div', 'tk-ab');
    const mk = (act, icon, txt) => { const b = el('button', null, ICON[icon]); b.type = 'button'; b.dataset.k = 'cuda-' + act; b.append(document.createTextNode(txt)); b.title = txt;
      b.onclick = ev => { ev.stopPropagation(); call('cuda_remind', { act }).then(r => { if (r && r.copied) toast(T('cudaCopied'), { ms: 6000 }); else if (r && r.error) toast(String(r.error).slice(0, 80)); }); }; row.append(b); };
    if (t.cuda.dl) mk('download', 'dl', T('cudaDl', { gb: t.cuda.gb }));
    mk('ask', 'ask', T('cudaAsk')); mk('off', 'mute', T('cudaOff')); box.append(row); return box;
  }
  function seamForm() {   /* nx-82：接縫的空檔重新量過、跟上次不同——〔重跑影音對齊〕 */
    const box = el('div', 'tk-need'), row = el('div', 'tk-ab'), b = el('button', null, ICON.retry); b.type = 'button'; b.dataset.k = 'seam-redo'; b.append(document.createTextNode(T('seamRedo'))); b.title = T('seamRedo');
    b.onclick = ev => { ev.stopPropagation(); call('seam_redo').then(r => { if (r && r.error) toast(String(r.error).slice(0, 80)); }); }; row.append(b); box.append(row); return box;
  }
  function encForm() {   /* 77g4：驅動太舊、影片改用 CPU 編碼——〔不再提醒〕 */
    const box = el('div', 'tk-need'), row = el('div', 'tk-ab'), b = el('button', null, ICON.mute); b.type = 'button'; b.dataset.k = 'enc-off'; b.append(document.createTextNode(T('cudaOff'))); b.title = T('cudaOff');
    b.onclick = ev => { ev.stopPropagation(); call('enc_remind', { act: 'off' }); }; row.append(b); box.append(row); return box;
  }
  function askForm(t) {   /* who104：漂移要不要切——每台一行說明；〔修正〕〔不切〕＋「以後都這樣」 */
    const box = el('div', 'tk-need'), items = Array.isArray(t.ask) ? t.ask : [], n = Math.max(0, ...items.map(it => it.chunks || 0));
    for (const it of items) { const q = el('span', 'tk-nl'); q.textContent = T('driftQ', { name: it.name, m: it.min_per_frame, s: it.total_s, f: it.frames }); box.append(q); }
    const rem = el('label', 'tk-rem'); const cb = el('input'); cb.type = 'checkbox'; cb.dataset.k = 'remember'; rem.append(cb, document.createTextNode(T('driftRemember')));
    const row = el('div', 'tk-ab'); const mk = (fix, icon, txt) => { const b = el('button', null, ICON[icon]); b.type = 'button'; b.dataset.k = fix ? 'fix' : 'keep'; b.append(document.createTextNode(txt)); b.title = txt;
      b.onclick = ev => { ev.stopPropagation(); call('drift_answer', { id: t.id, fix, remember: cb.checked }).then(r => { if (r && r.done && TK_TX.driftDone[r.done]) toast(TK_TX.driftDone[r.done]); }); }; row.append(b); };
    mk(true, 'done', T('driftFix', { n })); mk(false, 'skip', T('driftKeep')); box.append(row, rem); return box;
  }
  /* 對時的決定表單：待確認清單（-77 庚，it.src==='sync'）與舊版停住的專案共用。每項各自選、按 ✓ 只送有選的那幾項（不用全選）。
     做法：位置是對的（accept）／時間碼／手動偏移（秒）／波形對齊／不要用這支；送 sync_fix → run_pipeline 寫進 project.json 並重跑受影響的步驟 */
  const durTx = s => { s = Math.abs(Number(s) || 0); const [u, v] = s < 120 ? ['s', s] : s < 7200 ? ['m', s / 60] : s < 172800 ? ['h', s / 3600] : ['d', s / 86400]; return LC.t('syncq.d.' + u, { n: v.toFixed(u === 's' || u === 'd' ? 0 : 1) }); };   /* 同 core/common.py dur_text */
  const why = it => it.why === 'clock_conflict' && Math.abs(Number(it.diff_s) || 0) > 172800 ? LC.t('syncq.why.clock_reset') : it.why === 'clock_conflict' ? LC.t('syncq.why.clock_conflict', { d: durTx(it.diff_s) }) : it.why ? LC.t('syncq.why.' + it.why) : '';
  const UNREAD = ['unreadable', 'stalled'];   /* 讀不了／讀太久沒有反應：沒有位置可以確認 */
  const who = it => it.key === 'main_audio' ? TK_TX.needKind.main : it.key === 'wide' ? LC.t('review.wide') : it.key.startsWith('cam:') ? LC.t('review.free') : it.key.startsWith('src:') ? TK_TX.needKind.source + ' ' + it.key.slice(4) : it.key;
  const title = it => { const w = who(it); return w.includes(it.name) ? w : it.name + LC.t('shared.x.sepList') + w; };   /* 續錄的鍵本身就帶檔名（「續錄 X.MP4」）：同一個檔名只寫一次 */
  function needForm(t, again) {   /* again＝選了之後怎麼重畫（任務清單＝fill；分析流程頁自己傳） */
    const box = el('div', 'tk-need'), ch = ST.need[t.id] = ST.need[t.id] || {}, items = Array.isArray(t.items) ? t.items : [];
    for (const it of items) if (it.joined && ch[it.key] && /^(offset|tc)$/.test(ch[it.key].mode)) delete ch[it.key];   /* 77g4：先選了位置、重跑後才知道這段是接進整串的＝選了也沒作用，拿掉 */
    const valid = c => c.mode !== 'offset' || (c.offset_s !== '' && c.offset_s != null && isFinite(Number(c.offset_s)));
    const ready = () => { const picked = items.map(it => ch[it.key]).filter(Boolean); return picked.length > 0 && picked.every(valid); };
    const go = el('button', 'tk-go', ICON.done); go.type = 'button'; go.title = T('needGo'); go.setAttribute('aria-label', T('needGo')); go.dataset.k = 'go'; go.disabled = !ready();
    for (const it of items) {
      const rv = it.src === 'sync', unread = rv && UNREAD.includes(it.why), joined = rv && !!it.joined /* 聲音已接進整串：av_sync 不會套用另外給的位置，三個改位置的選項都收起來 */, row = el('div', 'tk-ni'); row.dataset.key = it.key; const lab = el('span', 'tk-nl'); const mute = it.reason === 'no_audio' || it.why === 'no_audio';
      if (rv) { row.dataset.level = it.level; const dot = el('span', 'tk-lv ' + (it.level === 'mid' ? 'mid' : 'bad')); dot.title = LC.t(it.level === 'mid' ? 'review.lvMid' : 'review.lvBad'); dot.setAttribute('role', 'img'); dot.setAttribute('aria-label', dot.title);
        const nm = el('b'); nm.textContent = title(it); const sub = el('span', 'tk-why'); sub.textContent = why(it) + (it.by ? LC.t('syncq.by.' + it.by) : ''); lab.append(dot, nm, sub); if (joined) lab.title = LC.t('review.joinedTip'); }
      else { lab.textContent = T(mute ? 'needNoSound' : 'needItem', { name: it.name, c: it.corr == null ? '—' : it.corr }); lab.title = mute ? TK_TX.needNoSoundTip : (TK_TX.needKind[it.kind] || '') + (it.why ? LC.t('main.x.tasks.002') + it.why : ''); }
      row.append(lab);
      const opts = el('span', 'tk-no'), cur = ch[it.key];
      const mk = (mode, icon, tip, off) => { const b = el('button', null, ICON[icon]); b.type = 'button'; b.title = tip; b.setAttribute('aria-label', tip); b.dataset.mode = mode; b.setAttribute('aria-pressed', String(!!cur && cur.mode === mode)); b.disabled = !!off;
        b.onclick = ev => { ev.stopPropagation(); if (cur && cur.mode === mode) delete ch[it.key]; else ch[it.key] = mode === 'offset' ? { mode, offset_s: (cur && cur.offset_s != null) ? cur.offset_s : (rv && it.offset_s != null ? it.offset_s : '') } : { mode }; (again || fill)(); }; opts.append(b); };
      if (rv && !unread && it.offset_s != null) mk('accept', 'done', LC.t('review.accept'));
      if (!rv || (it.kind === 'camera' && !unread && !joined)) mk('tc', 'clock', it.tc_offset_s != null ? T('needTc', { s: (Math.round(it.tc_offset_s * 1000) / 1000).toFixed(3) }) : T('needTcNo'), it.kind !== 'camera' || it.tc_offset_s == null);
      if (!unread && !joined) mk('offset', 'edit', T('needOffset'));
      if (it.kind === 'camera' && !mute && !unread && !joined) { const ab = el('button', null, ICON.wave); ab.type = 'button'; ab.title = T('needAlign'); ab.setAttribute('aria-label', T('needAlign')); ab.dataset.mode = 'align';   /* syncwave：看波形、拖動、試聽、找拍手聲；結果填回手動偏移欄位（沿用 sync_fix offset） */
        ab.onclick = async ev => { ev.stopPropagation(); const c0 = ch[it.key]; ab.disabled = true; let r = null; try { r = await Promise.resolve(root.APP.call('sa_open', { key: it.key, name: it.name, kind: it.kind, offset_s: c0 && c0.mode === 'offset' ? c0.offset_s : null, tc_offset_s: it.tc_offset_s })); } catch (e) {} ab.disabled = false;
          if (r && r.offset_s != null) { ch[it.key] = { mode: 'offset', offset_s: r.offset_s }; (again || fill)(); } else if (r && r.error) toast(r.error); }; opts.append(ab); }
      mk('ignore', 'skip', rv ? LC.t('review.ignore') : T('needIgnore'));
      if (cur && cur.mode === 'offset') { const inp = el('input'); inp.type = 'number'; inp.step = '0.01'; inp.placeholder = T('needOffsetPh'); inp.title = T('needOffset'); inp.setAttribute('aria-label', T('needOffset')); inp.dataset.key = it.key; if (cur.offset_s !== '' && cur.offset_s != null) inp.value = cur.offset_s;
        inp.oninput = () => { cur.offset_s = inp.value; const okv = inp.value !== '' && isFinite(Number(inp.value)); inp.classList.toggle('bad', inp.value !== '' && !okv); go.disabled = !ready(); }; inp.onclick = ev => ev.stopPropagation(); opts.append(inp); }
      row.append(opts); box.append(row);
    }
    go.onclick = ev => { ev.stopPropagation(); if (!ready()) { toast(T('needBad')); return; } const fixes = {}; for (const it of items) { const c = ch[it.key]; if (c) fixes[it.key] = c.mode === 'offset' ? { mode: 'offset', offset_s: Number(c.offset_s) } : { mode: c.mode }; } delete ST.need[t.id]; go.disabled = true; call('sync_fix', { fixes }).then(r => { if (r && r.error) toast(r.error); else if (items[0] && items[0].src) toast(LC.t(r && r.later ? 'review.sentLater' : 'review.sent')); }); };
    if (items[0] && items[0].src) go.append(document.createTextNode(LC.t('review.apply')));   /* 跟每項的〔位置是對的〕勾勾分得開 */
    box.append(go); return box;
  }
  /* -77 庚：待確認清單——一行摘要＋〔查看〕展開（對時表單＋建專案沒放進來的檔） */
  function reviewSummary(items) {
    const sy = items.filter(i => i.src === 'sync'), main = sy.some(i => i.key === 'main_audio' && i.level !== 'mid'), bad = sy.filter(i => i.key !== 'main_audio' && !UNREAD.includes(i.why) && i.level !== 'mid').length,
      mid = sy.filter(i => i.level === 'mid').length, un = sy.filter(i => UNREAD.includes(i.why)).length, imp = items.length - sy.length, o = [];
    if (main) o.push(LC.t('review.sum.main'));
    if (bad) o.push(LC.t('review.sum.red', { n: bad + '' })); else if (mid) o.push(LC.t('review.sum.yellow', { n: mid + '' }));
    if (un) o.push(LC.t('review.sum.unreadable', { n: un + '' }));
    if (imp) o.push(LC.t('review.sum.import', { n: imp + '' }));
    return o;
  }
  function attachRow(it, again) {   /* 建專案沒放進來的檔：〔接在這一場後面〕／〔不使用〕 */
    const row = el('div', 'tk-ni'); row.dataset.rel = it.rel; const lab = el('span', 'tk-nl'); const nm = el('b'); nm.textContent = it.name; const sub = el('span', 'tk-why'); sub.textContent = it.reason; lab.append(nm, sub); row.append(lab);
    const opts = el('span', 'tk-no tk-txt'); const armed = ST.armed[it.rel];
    const btn = (k, txt, fn) => { const b = el('button'); b.type = 'button'; b.dataset.k = k; b.textContent = txt; b.onclick = ev => { ev.stopPropagation(); fn(b); }; opts.append(b); };
    const append = async (pair, b) => { b.disabled = true; let r = null; try { r = await Promise.resolve(root.APP.call('media_append', { pairs: [pair] })); } catch (e) {} b.disabled = false;
      if (!r || r.error || !r.ok) toast(appendErr(r), { ms: 8000 }); else toast(LC.t(r.shifts ? 'prev.append.doneFull' : 'prev.append.done', { n: '1' }), { ms: 8000 }); };
    btn('attach', armed ? LC.t('prev.append.go') : LC.t('review.attach'), async b => {
      if (armed) { delete ST.armed[it.rel]; return append(armed, b); }
      b.disabled = true; let j = null; try { j = await Promise.resolve(root.APP.call('media_append_plan', { files: [it.rel] })); } catch (e) {} b.disabled = false;
      const r = j && j.ok && j.rows && j.rows[0]; if (!r || !r.best) return toast(appendErr(r || j), { ms: 6000 });
      const c = r.candidates.find(q => q.of === r.best), pair = { file: r.file, of: r.best };
      if (c && c.shifts) { ST.armed[it.rel] = pair; return (again || fill)(); }   /* 插在中間＝後面的時間會移：再按一次確認 */
      append(pair, b); });
    btn('ok', LC.t('review.ok'), () => call('review_dismiss', { files: [it.rel] }));
    row.append(opts); if (armed) { const w = el('span', 'tk-why'); w.textContent = LC.t('prev.append.shiftHead2'); row.append(w); }
    return row;
  }
  const appendErr = r => { const c = String((r && r.reason) || ''); return /^(missing|type|used|nowav|nohead|format|before|join|busy)$/.test(c) ? LC.t('prev.append.err.' + c, { detail: String(r.detail || '').slice(-120) }) : LC.t('prev.append.err.error', { detail: String((r && (r.error || r.detail || r.reason)) || '').slice(-160) }); };
  function noneText(items) {   /* 確認的說明：幾個檔不再使用（主混音仍照用，不算）、標黃機位不再自動切 */
    const main = items.some(i => i.key === 'main_audio'), n = items.length - (main ? 1 : 0), mid = items.filter(i => i.src === 'sync' && i.kind === 'camera' && i.level === 'mid').length, o = [LC.t('review.noneAsk', { n: n + '' })];
    if (mid) o.push(LC.t('review.noneAskMid', { n: mid + '' })); if (main) o.push(LC.t('review.noneAskMain')); return o;
  }
  async function reviewNone(items, send = (c, a) => root.APP.call(c, a)) {   /* 全部不使用（send＝測試用來看送了什麼）：沒放進來的檔從清單拿掉；對時的寫成忽略並重跑（一次送出，只重跑一次） */
    const rel = items.filter(i => i.src === 'import').map(i => i.rel), sy = items.filter(i => i.src === 'sync'); let r = { ok: true };
    try { if (rel.length) r = await Promise.resolve(send('review_dismiss', { files: rel }));
      if (sy.length && !(r && r.error)) { r = await Promise.resolve(send('sync_fix', { fixes: Object.fromEntries(sy.map(i => [i.key, { mode: 'ignore' }])) })); if (!(r && r.error)) { delete ST.need.review; toast(LC.t('review.sent')); } }
    } catch (e) { r = { error: String((e && e.message) || e) }; }
    return r;
  }
  function reviewBox(t, again) {
    const items = t.review || [], box = el('div', 'tk-need tk-rv');
    for (const line of reviewSummary(items)) { const s = el('span', 'tk-sum'); s.textContent = line; box.append(s); }
    const v = el('button', 'tk-view'); v.type = 'button'; v.dataset.k = 'view'; v.textContent = LC.t(ST.reviewOpen ? 'review.hide' : 'review.view'); v.setAttribute('aria-expanded', String(!!ST.reviewOpen)); v.onclick = ev => { ev.stopPropagation(); ST.reviewOpen = !ST.reviewOpen; (again || fill)(); }; box.append(v);
    if (items.length > 1) { const sig = JSON.stringify(items.map(i => i.key || i.rel)), mk = (k, txt, fn) => { const b = el('button', 'tk-view'); b.type = 'button'; b.dataset.k = k; b.textContent = txt; b.onclick = ev => { ev.stopPropagation(); fn(b); }; return b; };
      if (ST.noneAsk !== sig) { const no = mk('none', LC.t('review.none'), () => { ST.noneAsk = sig; (again || fill)(); }); no.title = LC.t('review.noneTip'); box.append(no); }
      else {   /* 再確認一次；清單變了就要重按 */
        const ask = el('div', 'tk-ask'); ask.setAttribute('role', 'alert'); for (const line of noneText(items)) { const p = el('span', 'tk-sum'); p.textContent = line; ask.append(p); }
        const r = el('span', 'tk-no tk-txt'); r.append(mk('noneGo', LC.t('review.noneGo'), b => { b.disabled = true; reviewNone(items).then(x => { ST.noneAsk = ''; if (x && x.error) { toast(x.error); (again || fill)(); } }); }), mk('noneBack', LC.t('review.noneBack'), () => { ST.noneAsk = ''; (again || fill)(); })); ask.append(r); box.append(ask); } }
    if (ST.reviewOpen) { const sy = items.filter(i => i.src === 'sync'); if (sy.length) box.append(needForm({ id: 'review', items: sy }, again)); for (const it of items.filter(i => i.src === 'import')) box.append(attachRow(it, again)); }
    return box;
  }
  const reviewTask = () => ST.list.find(t => t.kind === 'review' && (t.review || []).length);
  function flowReview(host) {   /* 分析流程頁的同一份清單；清單沒變就不重畫（輸入框不掉焦點） */
    const h = host || document.getElementById('flowReview'); if (!h) return; const t = reviewTask(), sig = t ? JSON.stringify(t.review) : '';
    if (!host && h.dataset.sig === sig) return; h.dataset.sig = sig; h.hidden = !t; h.replaceChildren(...(t ? [reviewBox(t, () => flowReview(h))] : []));
  }
  function dismiss(id) { ST.list = ST.list.filter(q => q.id !== id); render(); applyGates(); return call('tasks_dismiss', { id });   /* F9：按〔關閉這則〕立刻從本地清單拿掉並重畫頂列（不等主程序 tasks:update 推送往返）；主程序真的刪了之後的推送會跟這裡一致 */ }
  function call(cmd, a) { try { return Promise.resolve(root.APP.call(cmd, a)).catch(() => {}); } catch (e) { return Promise.resolve(); } }
  function place() { const c = ST.chip, p = ST.pop; if (!c || !p) return; const r = c.getBoundingClientRect(); if (!r.width) { p.style.top = '8px'; p.style.right = '8px'; return; }   /* 短片併入全域列時，頁內的頂列是藏起來的：清單放頁面右上角 */
    p.style.top = Math.round(r.bottom + 4) + 'px'; p.style.right = Math.max(8, Math.round(innerWidth - r.right)) + 'px'; }
  function toggle(on) {
    on = on == null ? !ST.open : !!on; if (on === ST.open || !ST.chip) return; ST.open = on; ST.chip.setAttribute('aria-expanded', String(on)); ST.pop.hidden = !on;
    if (on) { fill(); place(); } try { if (ST.opt.cover) ST.opt.cover(on); } catch (e) {}   /* mpv 原生視窗在網頁之上：開時藏監視器（同快捷鍵總覽），關時還原 */
  }

  /* ---------- gate ---------- */
  function gate(rule) { ST.gates.push(rule); schedule(); return rule; }
  function schedule() { if (ST.raf) return; ST.raf = requestAnimationFrame(() => { ST.raf = 0; applyGates(); }); }
  function depState(rule) {
    const need = rule.needs || []; const act = ST.list.filter(t => need.includes(t.kind) && active(t)); if (act.length) return { s: 'wait', t: act[0] };
    const bad = ST.list.filter(t => need.includes(t.kind) && t.state === 'error' && !t.cancelled); if (bad.length && !rule.noFail) return { s: 'fail', t: bad[0] };
    return { s: 'ok' };
  }
  function mark(e, st, rule) {
    const was = e.dataset.tk || '';
    if (st.s === 'ok') { if (was) { e.classList.remove('tk-wait', 'tk-fail'); e.removeAttribute('aria-disabled'); if (e._tkTitle != null) { e.title = e._tkTitle; if (e._tkTitle === '') e.removeAttribute('title'); } const h = e.querySelector(':scope > .tk-hgw'); if (h) h.remove(); delete e.dataset.tk; delete e._tkTitle; } return; }
    if (!was) { e._tkTitle = e.getAttribute('title') || ''; }
    const eta = st.t && etaOf(st.t); const tip = st.s === 'wait' ? T('waitTip', { what: rule.what, task: fullName(st.t), eta: eta ? T('waitEta', { t: fmtT(eta) }) : '' }) : T('failTip', { task: fullName(st.t), e: (st.t.err || T('failUnknown')).slice(0, 60) });
    e.title = tip; e.dataset.tk = st.s; e.classList.toggle('tk-wait', st.s === 'wait'); e.classList.toggle('tk-fail', st.s === 'fail');
    if (st.s === 'wait') e.setAttribute('aria-disabled', 'true'); else e.removeAttribute('aria-disabled');
    let h = e.querySelector(':scope > .tk-hgw'); if (!h) { h = el('span', 'tk-hgw', ''); h.setAttribute('aria-hidden', 'true'); e.append(h); } h.innerHTML = st.s === 'wait' ? ICON.wait : ICON.warn.replace('width="16" height="16"', 'width="11" height="11"');
    if (!e.getAttribute('aria-label') || e._tkAria) { e._tkAria = 1; e.setAttribute('aria-label', tip); }
  }
  function applyGates() {
    if (ST.mo) ST.mo.disconnect();
    for (const rule of ST.gates) { const st = depState(rule); let es = []; try { es = [...document.querySelectorAll(rule.sel)]; } catch (e) {} for (const e of es) { if (rule.when && !rule.when(e)) { mark(e, { s: 'ok' }, rule); continue; } mark(e, st, rule); } }
    if (ST.mo) ST.mo.observe(document.body, { childList: true, subtree: true });
  }
  function guardClick(ev) {   /* 等待中的功能：擋掉並說明（捕捉階段，早於各模組的 onclick／委派） */
    const e = ev.target.closest && ev.target.closest('.tk-wait[data-tk="wait"]'); if (!e) return;
    ev.preventDefault(); ev.stopImmediatePropagation(); const rule = ST.gates.find(r => { try { return e.matches(r.sel); } catch (x) { return false; } }); if (!rule) return;
    const st = depState(rule); if (st.s === 'wait') { const eta = etaOf(st.t); toast(T('waitToast', { task: fullName(st.t), eta: eta ? T('waitEta', { t: fmtT(eta) }) : '' })); }
  }
  function guardKey(ev) { if (ev.key !== 'Enter' && ev.key !== ' ') return; const e = ev.target; if (e && e.classList && e.classList.contains('tk-wait') && e.dataset.tk === 'wait') { ev.preventDefault(); ev.stopImmediatePropagation(); guardClick({ target: e, preventDefault() {}, stopImmediatePropagation() {} }); } }

  function init(opt) {
    ST.opt = opt || {};
    const st = document.createElement('style'); st.textContent = CSS; document.head.append(st);
    const c = el('button', null, ''); c.type = 'button'; c.id = 'taskChip'; c.hidden = true; c.setAttribute('aria-label', T('panel')); c.setAttribute('aria-haspopup', 'true'); c.setAttribute('aria-expanded', 'false'); c.setAttribute('aria-controls', 'taskPop');
    const p = el('div', null, ''); p.id = 'taskPop'; p.hidden = true; p.setAttribute('role', 'region'); p.setAttribute('aria-label', T('panel'));
    const lv = el('div', 'tk-sr', ''); lv.id = 'tkLive'; lv.setAttribute('aria-live', 'polite'); lv.setAttribute('role', 'status');
    ST.chip = c; ST.pop = p; ST.live = lv;
    const host = typeof opt.host === 'string' ? document.querySelector(opt.host) : opt.host; const bef = opt.before && (typeof opt.before === 'string' ? document.querySelector(opt.before) : opt.before);
    if (host) host.insertBefore(c, bef || null); document.body.append(p, lv);
    c.onclick = () => toggle();
    document.addEventListener('keydown', ev => { if (ev.key === 'Escape' && ST.open) { toggle(false); c.focus(); } }, true);
    document.addEventListener('mousedown', ev => { if (ST.open && !p.contains(ev.target) && !c.contains(ev.target)) toggle(false); }, true);
    window.addEventListener('resize', () => { if (ST.open) place(); });
    document.addEventListener('click', guardClick, true); document.addEventListener('keydown', guardKey, true);
    ST.mo = new MutationObserver(schedule); ST.mo.observe(document.body, { childList: true, subtree: true });
    setInterval(() => { if (ST.list.some(active)) { if (ST.open) fill(); applyGates(); } }, 1000);
    try { root.APP.on('tasks:update', onList); } catch (e) {}
    call('tasks_get', {}).then(j => { if (j && j.tasks) onList(j.tasks); else ST.first = false; });
    return api;
  }
  /* C2：按〔AI分析〕前預估總時間（main.js flow_estimate：訪談用錄音秒數、短片用影片總秒數）；回一句話（沒有資料＝空字串），由頁面接在「已開始」吐司後 */
  async function estimateText(group) {
    if (group !== 'analyze') return '';
    let j = null; try { j = await Promise.resolve(root.APP.call('flow_estimate', { group })); } catch (e) {}
    if (j && j.note) return j.note;
    if (!j || !(j.secs > 0)) return '';
    const fm = secs => { const m = Math.max(1, Math.round(secs / 60)); return m >= 60 ? T('hm', { h: Math.floor(m / 60), m: m % 60 }) : T('min', { n: m }); };
    const t = j.secs_lo > 0 && fm(j.secs_lo) !== fm(j.secs_hi) ? T('estRange', { a: fm(j.secs_lo), b: fm(j.secs_hi) }) : fm(j.secs);
    return T(j.kind === 'reel' ? 'estReel' : 'estTalk', { t });
  }
  const api = { init, gate, T, TK_TX, list: () => ST.list.slice(), onList, toggle, applyGates, needForm, flowReview, reviewNone, noneText, estimateText };
  root.TASKS_UI = api;
})(window);
