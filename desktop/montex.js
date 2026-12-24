/* montex：Windows 監視器路 A 的主程序端（wa1；實驗開關 exp_mon_vsync／EDITDESK_MON_VSYNC，預設關＝完全不載入）。
   - 起 mpvhost.exe（desktop/native/mpvhost；獨立程序，mpv 當掉不拖垮 App）：mpv 選項照舊（mpvWinArgs），JSON IPC 照舊（mpvCmd 不用改）。
   - 主機每產一組共享貼圖（{"tex":g,...}）：importSharedTexture 匯入、sendSharedTexture 送到「目前顯示監視器的那一頁」（預覽頁或獨立視窗頁）。
   - 每格（{"f":...}）轉 montex:f 給那一頁；頁面用完 montex:rel → 主機 stdin「rel g s」。
   - 換目標頁（彈出／放回）、頁面重載（montex:ready）＝把目前這代的貼圖重送一次；舊頁手上的格由主程序代還。
   - 大小：setSize(像素寬, 像素高)，100 ms 內只送最後一次。
   - 主機非預期結束 → onExit(code)（main.js 決定要不要自動重開）。 */
const { spawn } = require('child_process');
const { sharedTexture, ipcMain } = require('electron');

function create(o) {
  const log = o.log || (() => {});
  let proc = null, buf = '', cur = null /* {g,w,h,fmt,imp[]} */, olds = [], target = null, sent = new WeakMap(), held = new Set(), stopping = false;
  let hb = 0, gmax = 0;   // 世代偏移：mpvhost 重開後世代號從 1 重算，主程序／頁面看到的＝hb＋主機世代，保持單調遞增（否則新貼圖被當成已送過／過期而丟掉，畫面不回來）
  const xfQ = { stats: [], snap: [] };   // s3win：xfstats／xfsnap 的回覆（主機照順序回）
  const xfAsk = (k, line, dflt) => new Promise(res => { if (!proc) return res(dflt); let done = false; const f = v => { if (!done) { done = true; res(v); } }; xfQ[k].push(f); hostSend(line); setTimeout(() => { const i = xfQ[k].indexOf(f); if (i >= 0) xfQ[k].splice(i, 1); f(dflt); }, 3000); });
  let sizeT = 0, wantSize = null, lastSize = '', logN = 0, stat = { frames: 0, tex: 0, restarts: 0, sendErr: 0 };
  const wcOk = wc => wc && !wc.isDestroyed();
  const hostSend = s => { try { if (proc && proc.stdin.writable) proc.stdin.write(s + '\n'); } catch (e) {} };
  function release(g, s) { held.delete(g + ':' + s); if (g > hb) hostSend('rel ' + (g - hb) + ' ' + s); }   // 前一支主機的格不送給新主機
  async function sendTex(wc) {   // 這一代的每一格貼圖送給 wc 一次（已送過就不送）
    if (!cur || !wcOk(wc)) return; let m = sent.get(wc); if (!m) sent.set(wc, m = new Set());
    if (m.has(cur.g)) return; m.add(cur.g); const c = cur;
    for (let s = 0; s < c.imp.length; s++) {
      try { await sharedTexture.sendSharedTexture({ frame: wc.mainFrame, importedSharedTexture: c.imp[s] }, c.g, s); }
      catch (e) { stat.sendErr++; if (stat.sendErr < 5) log('montex sendSharedTexture', String(e)); m.delete(c.g); return; }
    }
  }
  function onTex(j) {
    const imp = [];
    try { for (const h of j.handles) { const hb = Buffer.alloc(8); hb.writeBigUInt64LE(BigInt(h)); imp.push(sharedTexture.importSharedTexture({ textureInfo: { pixelFormat: j.fmt || 'bgra', codedSize: { width: j.w, height: j.h }, handle: { ntHandle: hb } } })); } }
    catch (e) { log('montex import failed', String(e)); for (const x of imp) try { x.release(); } catch (e2) {} return; }
    gmax = Math.max(gmax, j.tex + hb);
    if (cur) { olds.push(cur); for (const k of [...held]) if (+k.split(':')[0] === cur.g) held.delete(k); }
    while (olds.length > 2) { const x = olds.shift(); for (const t of x.imp) try { t.release(); } catch (e) {} }   // 舊代留兩組：頁面可能還在畫最後一格
    cur = { g: j.tex + hb, w: j.w, h: j.h, fmt: j.fmt, imp }; stat.tex++;
    if (wcOk(target)) sendTex(target);
  }
  function onLine(l) {
    let j; try { j = JSON.parse(l); } catch (e) { if (logN++ < 50) log('mpvhost', l.slice(0, 300)); return; }
    if (j.f !== undefined) {
      stat.frames++;
      const g = j.g + hb; if (!wcOk(target) || !cur || g !== cur.g) { hostSend('rel ' + j.g + ' ' + j.s); return; }
      held.add(g + ':' + j.s); j.g = g; target.send('montex:f', j); return;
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
  ipcMain.on('montex:ready', e => { const m = sent.get(e.sender); if (m) m.clear(); if (e.sender === target) { for (const k of [...held]) { const [g, s] = k.split(':'); release(+g, +s); } sendTex(target); hostSend('redraw'); } });   // 暫停中也要補畫一格   // 頁面重載：貼圖要重送（舊頁的接收端沒了）
  ipcMain.on('montex:err', (_e, s) => log('montex page error', String(s).slice(0, 400)));
  return {
    start(exe, args) {
      stopping = false; buf = ''; hb = gmax; cur = null; olds = []; held.clear(); lastSize = ''; for (const k of ['stats', 'snap']) { for (const f of xfQ[k].splice(0)) f(null); }
      try { proc = spawn(exe, [String(process.pid)].concat(args), { stdio: ['pipe', 'pipe', 'ignore'], windowsHide: true }); } catch (e) { log('mpvhost spawn 失敗', String(e && e.message || e)); proc = null; return null; }   // 檔壞（不是有效的 exe）spawn 會同步丟錯 → 回 null，由 main.js 退回舊路
      const me = proc;
      me.on('error', e => log('mpvhost spawn error', String(e && e.message || e)));   // 檔壞／被擋時 spawn 會丟 error 事件；沒人接＝主程序未捕捉例外
      me.stdout.on('data', d => { buf += d.toString('utf8'); let i; while ((i = buf.indexOf('\n')) >= 0) { const l = buf.slice(0, i).trim(); buf = buf.slice(i + 1); if (l) onLine(l); } });
      me.stdin.on('error', () => {});
      me.on('exit', (c, sig) => { if (proc !== me) return; proc = null; if (!stopping && o.onExit) o.onExit(c, sig); });   // 只有目前這支意外結束才算當掉：換專案 stop()→start() 後舊主機晚到的 exit 不能觸發自動重開（會多開一支）
      if (wantSize) { lastSize = ''; this.setSize(wantSize[0], wantSize[1]); }
      return me;
    },
    stop() { stopping = true; hostSend('quit'); const p = proc; proc = null; setTimeout(() => { try { if (p && p.exitCode == null) p.kill(); } catch (e) {} }, 1500); },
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
