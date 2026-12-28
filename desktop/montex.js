/* montex：Windows 監視器路 A 的主程序端（wa1；實驗開關 exp_mon_vsync／EDITDESK_MON_VSYNC，預設關＝完全不載入）。
   - 起 mpvhost.exe（desktop/native/mpvhost；獨立程序，mpv 當掉不拖垮 App）：mpv 選項照舊（mpvWinArgs），JSON IPC 照舊（mpvCmd 不用改）。
   - 主機每產一組共享貼圖（{"tex":g,...}）：匯入、送到「目前顯示監視器的那一頁」（預覽頁或獨立視窗頁）。
     mon82：改用 sharedTexture.subtle 自己送、頁面逐張回 montex:has。sendSharedTexture 固定等 1 秒，頁面忙（開專案）就逾時，那一代剩下的貼圖永遠沒送＝
     落在缺的格子上的畫面全被頁面丟掉（剛開啟全黑、播放只畫 1/4）；它在主程序另記頁面的參考、頁面不還就一直占著（每改一次大小漏 4 張）。
     規則：同一頁一次只送一代；ACK_MS 內沒收齊＝重送缺的那幾張（最多 TRY_MAX 次）；4 張都收到＝要求主機重畫一次；送不到＝onFail（記錄＋告訴使用者），之後收齊了照樣恢復。
   - 每格（{"f":...}）轉 montex:f 給那一頁；頁面用完 montex:rel → 主機 stdin「rel g s」。
   - 換目標頁（彈出／放回）、頁面重載（montex:ready）＝把目前這代的貼圖重送一次；舊頁手上的格由主程序代還。
   - 大小：setSize(像素寬, 像素高)，100 ms 內只送最後一次。
   - 主機非預期結束 → onExit(code)（main.js 決定要不要自動重開）。 */
const { spawn } = require('child_process');
const { sharedTexture, ipcMain } = require('electron');
const ACK_MS = 2000, TRY_MAX = 5;   // 頁面 2 秒沒收齊就重送；5 次（約 12 秒）還不行＝告訴使用者

function create(o) {
  const log = o.log || (() => {});
  let proc = null, buf = '', cur = null /* {g,w,h,fmt,imp[],fl（幾頁正在收）,lost（幾頁放棄了還沒確定處理完）,dead} */, olds = [], target = null, pages = new WeakMap(), failed = false, held = new Set(), full = 0, fullT = 0, stopping = false;
  let hb = 0, gmax = 0;   // 世代偏移：mpvhost 重開後世代號從 1 重算，主程序／頁面看到的＝hb＋主機世代，保持單調遞增（否則新貼圖被當成已送過／過期而丟掉，畫面不回來）
  const xfQ = { stats: [], snap: [] };   // s3win：xfstats／xfsnap 的回覆（主機照順序回）
  const xfAsk = (k, line, dflt) => new Promise(res => { if (!proc) return res(dflt); let done = false; const f = v => { if (!done) { done = true; res(v); } }; xfQ[k].push(f); hostSend(line); setTimeout(() => { const i = xfQ[k].indexOf(f); if (i >= 0) xfQ[k].splice(i, 1); f(dflt); }, 3000); });
  let sizeT = 0, wantSize = null, lastSize = '', logN = 0, stat = { frames: 0, tex: 0, restarts: 0, sendErr: 0, resend: 0, fail: 0 };
  const wcOk = wc => wc && !wc.isDestroyed();
  const hostSend = s => { try { if (proc && proc.stdin.writable) proc.stdin.write(s + '\n'); } catch (e) {} };
  function release(g, s) { held.delete(g + ':' + s); if (g > hb) hostSend('rel ' + (g - hb) + ' ' + s); if (full && !fullT) fullT = setTimeout(() => { fullT = 0; const n = full; full = 0; if (n && n === stat.frames) redraw(); }, 100); }   // 前一支主機的格不送給新主機
  /* 主機 4 格都被頁面占著時，新的一格（或要求重畫的那格）沒地方放就丟了，而且不會再補：暫停中＝畫面停在舊的（頁面忙、影片還沒出來的黑格先占滿＝全黑）。
     所以滿過就記下當時的格數（full），還出空位後 100 ms 內沒有新格＝補畫一次；播放中一直有新格＝不用補。 */
  function redraw() { if (cur && held.size >= cur.imp.length) full = stat.frames; else hostSend('redraw'); }
  /* 每一頁的收件狀態：has＝已收齊的那一代；fl＝正在送的那一代 { c, ok（收到的格）, tries, t（計時器）, bad（到上限了） }；lost＝放棄了、但這頁的佇列裡可能還有它的那幾代 */
  const pg = wc => { let p = pages.get(wc); if (!p) pages.set(wc, p = { has: 0, fl: null, lost: [] }); return p; };
  function free(c) { for (const x of c.imp.splice(0)) try { x.release(); } catch (e) {} }
  function retire(c) { if (!c) return; c.dead = true; if (!c.fl && !c.lost) free(c); }   // 還在送的先不放：頁面晚一點才匯入時，來源必須還在
  function flEnd(p, lost) { const f = p.fl; if (!f) return; p.fl = null; clearTimeout(f.t); f.c.fl--; if (lost) { p.lost.push(f.c); f.c.lost++; } else if (f.c.dead && !f.c.fl && !f.c.lost) free(f.c); }
  /* 放棄的那一代不能放、也不能丟給垃圾回收（頁面卡 20 秒時真機實測：回收時就被釋放，頁面醒來匯入已放掉的貼圖＝整頁的顯示通道斷掉、畫面全黑）。
     握著它，等這頁回了「更後面那一代」（訊息照順序處理＝前面的一定處理完了）或頁面重新載入才放。 */
  function lostEnd(p, g) { p.lost = p.lost.filter(c => { if (c.g >= g) return true; c.lost--; if (c.dead && !c.fl && !c.lost) free(c); return false; }); }
  function sendTex(wc) {   // 把目前這代送給 wc（收齊過、或正在送就不送）
    if (!cur || !wcOk(wc)) return; const p = pg(wc); if (p.has === cur.g) return;
    if (p.fl) { if (!p.fl.bad || p.fl.c === cur) return; flEnd(p, true); }   // 上一代還沒收齊：等它（montex:has 收齊會再叫一次），連續改大小時不疊一堆代在頁面的佇列裡
    p.fl = { c: cur, ok: new Set(), tries: 0, t: 0, bad: false }; cur.fl++; push(wc, p);
  }
  function push(wc, p) {   // 送這一代還沒收到的格；同一個 IPC 通道＝一定比之後的 montex:f 先到
    const f = p.fl, c = f.c;
    for (let s = 0; s < c.imp.length; s++) if (!f.ok.has(s)) try { wc.send('montex:tex', c.g, s, Object.assign({}, c.imp[s].startTransferSharedTexture(), { id: 'montex-' + c.g + '-' + s })); } catch (e) { stat.sendErr++; if (stat.sendErr < 5) log('montex 貼圖送出失敗', String(e)); }
    f.t = setTimeout(() => {
      if (p.fl !== f) return; if (!wcOk(wc)) { flEnd(p); return; }
      if (++f.tries <= TRY_MAX) { stat.resend++; log('montex 貼圖沒收齊，重送', 'g' + c.g, f.ok.size + '/' + c.imp.length, '第 ' + f.tries + ' 次'); push(wc, p); return; }
      if (c !== cur) { flEnd(p, true); sendTex(wc); return; }   // 已經有新的一代：放掉這代，改送新的
      f.bad = true; log('montex 貼圖送不到頁面', 'g' + c.g, f.ok.size + '/' + c.imp.length, '重送 ' + TRY_MAX + ' 次'); try { wc.send('montex:chk', c.g); } catch (e) {}   // 頁面只是卡住＝醒來會先收貼圖再回 chk，那時已收齊就不提示
    }, ACK_MS);
  }
  function onTex(j) {
    const imp = [];
    try { for (const h of j.handles) { const b8 = Buffer.alloc(8); b8.writeBigUInt64LE(BigInt(h)); imp.push(sharedTexture.subtle.importSharedTexture({ id: 'montex-' + (j.tex + hb), pixelFormat: j.fmt || 'bgra', codedSize: { width: j.w, height: j.h }, handle: { ntHandle: b8 } })); } }
    catch (e) { log('montex import failed', String(e)); for (const x of imp.splice(0)) try { x.release(); } catch (e2) {} fail('import'); return; }
    finally { if (o.closeHandle) for (const h of j.handles) o.closeHandle(h); }   // Electron 匯入時自己複製一份 handle；mpvhost 複製進來的這份要我們關，不關＝那張貼圖的顯示記憶體永遠還不了
    gmax = Math.max(gmax, j.tex + hb);
    if (cur) { olds.push(cur); for (const k of [...held]) if (+k.split(':')[0] === cur.g) held.delete(k); }
    while (olds.length > 2) retire(olds.shift());   // 舊代留兩組：頁面可能還在畫最後一格
    cur = { g: j.tex + hb, w: j.w, h: j.h, fmt: j.fmt, imp, fl: 0, lost: 0, dead: false }; stat.tex++;
    if (wcOk(target)) sendTex(target);
  }
  function drop() { for (const c of olds.splice(0)) retire(c); retire(cur); cur = null; }   // 主機換一支／結束：這支的貼圖全放掉
  function fail(why) { stat.fail++; if (failed) return; failed = true; if (o.onFail) o.onFail(why); }   // 同一次出事只提示一次；收齊過才重新武裝
  function onLine(l) {
    let j; try { j = JSON.parse(l); } catch (e) { if (logN++ < 50) log('mpvhost', l.slice(0, 300)); return; }
    if (j.f !== undefined) {
      stat.frames++;
      const g = j.g + hb; if (!wcOk(target) || !cur || g !== cur.g) { hostSend('rel ' + j.g + ' ' + j.s); return; }
      held.add(g + ':' + j.s); if (held.size >= cur.imp.length) full = stat.frames; j.g = g; target.send('montex:f', j); return;
    }
    if (j.tex) return onTex(j);
    if (j.xf2 !== undefined) { if (o.onXf2) o.onXf2(j); return; }   /* s3win：M2（溶接第二路）起來了／起不來 */
    if (j.xfstats !== undefined) { const q = xfQ.stats.shift(); if (q) q(j.xfstats); return; }
    if (j.xfsnap !== undefined) { const q = xfQ.snap.shift(); if (q) q(j); return; }
    if (j.stall || j.stall_vo) { log('mpvhost stall', JSON.stringify(j)); return; }   // winfix69：time-pos N 秒沒動（播放中）的自動紀錄＋mpv vo 統計，寫進 App log（只記錄）
    if (j.log) { if (o.onMpvLog) o.onMpvLog(j.log); if (!/^(vo|libmpv_render)\//.test(j.log) || /Backtrace|:\s+#\d/.test(j.log) || logN++ > 200) return; log('mpvhost', j.log); return; }   // 解碼器的錯誤（HEVC 缺參考格…）不進 App log（現行 mpv.exe 路徑也不記）；完整紀錄在 mpv.log
    if (j.err) { log('mpvhost error', j.err); return; }
  }
  ipcMain.on('montex:rel', (e, g, s) => { if (wcOk(target) && e.sender === target) release(g, s); });
  ipcMain.on('montex:shown', (e, f, t, v) => { if (wcOk(target) && e.sender === target && f >= 0 && t > 0) hostSend('shown ' + f + ' ' + t.toFixed(3) + ' ' + (+v || 0).toFixed(4)); });   // 上屏回報 → mpvhost → mpv_render_context_report_presented
  ipcMain.on('montex:has', (e, g, s, tok) => {   // 頁面收到第 g 代第 s 格（tok＝頁面匯入完成的同步點：來源要等它才真的釋放）
    const p = pg(e.sender), f = p.fl, L = p.lost.find(c => c.g === g); if (L && tok && L.imp[s]) try { L.imp[s].setReleaseSyncToken(tok); } catch (er) {}
    if (p.lost.length) lostEnd(p, g); if (!f || f.c.g !== g || !(s >= 0 && s < f.c.imp.length)) return;
    if (tok) try { f.c.imp[s].setReleaseSyncToken(tok); } catch (er) {}
    f.ok.add(s); if (f.ok.size < f.c.imp.length) return;
    p.has = g; if (f.tries) log('montex 貼圖收齊', 'g' + g, '重送 ' + Math.min(f.tries, TRY_MAX) + ' 次'); flEnd(p); failed = false;
    if (cur && cur.g !== g) sendTex(e.sender); else if (e.sender === target) redraw();   // 收齊前的格可能已經丟了（暫停中不會再有新格）→ 補畫一格
  });
  ipcMain.on('montex:chk', (e, g) => { const f = pg(e.sender).fl; if (f && f.bad && f.c.g === g) fail('send'); });
  ipcMain.on('montex:again', e => { if (wcOk(target) && e.sender === target) redraw(); });   // 頁面畫布的繪圖環境斷過、剛恢復：斷掉期間畫的都不算，補一格
  ipcMain.on('montex:ready', e => { const p = pg(e.sender); flEnd(p); lostEnd(p, Infinity); p.has = 0; if (e.sender === target) { for (const k of [...held]) { const [g, s] = k.split(':'); release(+g, +s); } sendTex(target); hostSend('redraw'); } });   // 暫停中也要補畫一格   // 頁面重載：貼圖要重送（舊頁的接收端沒了）
  ipcMain.on('montex:err', (_e, s) => log('montex page error', String(s).slice(0, 400)));
  return {
    start(exe, args) {
      stopping = false; buf = ''; hb = gmax; drop(); held.clear(); lastSize = ''; for (const k of ['stats', 'snap']) { for (const f of xfQ[k].splice(0)) f(null); }
      try { proc = spawn(exe, [String(process.pid)].concat(args), { stdio: ['pipe', 'pipe', 'ignore'], windowsHide: true }); } catch (e) { log('mpvhost spawn 失敗', String(e && e.message || e)); proc = null; return null; }   // 檔壞（不是有效的 exe）spawn 會同步丟錯 → 回 null，由 main.js 退回舊路
      const me = proc;
      me.on('error', e => log('mpvhost spawn error', String(e && e.message || e)));   // 檔壞／被擋時 spawn 會丟 error 事件；沒人接＝主程序未捕捉例外
      me.stdout.on('data', d => { if (proc !== me) return; buf += d.toString('utf8'); let i; while ((i = buf.indexOf('\n')) >= 0) { const l = buf.slice(0, i).trim(); buf = buf.slice(i + 1); if (l) onLine(l); } });
      me.stdin.on('error', () => {});
      me.on('exit', (c, sig) => { if (proc !== me) return; proc = null; if (!stopping && o.onExit) o.onExit(c, sig); });   // 只有目前這支意外結束才算當掉：換專案 stop()→start() 後舊主機晚到的 exit 不能觸發自動重開（會多開一支）
      if (wantSize) { lastSize = ''; this.setSize(wantSize[0], wantSize[1]); }
      return me;
    },
    stop() { stopping = true; hostSend('quit'); const p = proc; proc = null; drop(); setTimeout(() => { try { if (p && p.exitCode == null) p.kill(); } catch (e) {} }, 1500); },
    proc: () => proc,
    setSize(w, h) {
      w = Math.max(16, Math.round(w)); h = Math.max(16, Math.round(h)); wantSize = [w, h];
      if (sizeT) return; sizeT = setTimeout(() => { sizeT = 0; const s = wantSize[0] + ' ' + wantSize[1]; if (s !== lastSize && proc) { lastSize = s; hostSend('size ' + s); } }, 100);
    },
    redraw() { hostSend('redraw'); },
    /* s3win：溶接第二路（mpvhost 的 M2）。plan＝[{n, fr:[[k/n,主路秒,M2秒]…], sh, sd}]（同 Mac am_xf_plan 的 x）；一次送完（xfplan…xfend），主機收齊才換 */
    xfPlan(fps, plan) { const L = ['xfplan ' + (+fps || 30) + ' ' + plan.length]; for (const p of plan) L.push('xfd ' + (+p.sd || 0).toFixed(9) + ' ' + p.fr.length + ' ' + p.fr.map(r => r.map(v => (+v).toFixed(6)).join(' ')).join(' ') + ' |' + String(p.sh || '').replace(/[\r\n]/g, ' ')); L.push('xfend'); hostSend(L.join('\n')); },
    xfOn(on) { hostSend('xfon ' + (on ? 1 : 0)); },
    xfStats() { return xfAsk('stats', 'xfstats', null); },
    xfSnap(file) { return xfAsk('snap', 'xfsnap ' + String(file).replace(/[\r\n]/g, ''), null); },
    setTarget(wc, rect) {   // wc＝要顯示監視器的頁（null＝都不顯示）；rect＝那頁裡的監視器矩形（CSS px）
      if (target !== wc) {
        if (wcOk(target)) target.send('montex:stop');
        for (const k of [...held]) { const [g, s] = k.split(':'); release(+g, +s); }
        target = wc; if (wcOk(target)) { sendTex(target); hostSend('redraw'); }
      }
      if (wcOk(target)) target.send('montex:rect', rect || null);
    },
    target: () => target,
    stats: () => Object.assign({ target: wcOk(target) ? target.getURL().split('/').pop().split('?')[0] : null, gen: cur && cur.g, w: cur && cur.w, h: cur && cur.h, fmt: cur && cur.fmt, held: held.size, alive: !!proc }, stat),
    bumpRestart() { stat.restarts++; },
  };
}
module.exports = { create };
