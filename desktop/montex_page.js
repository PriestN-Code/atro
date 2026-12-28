/* montex_page：Windows 監視器路 A 的網頁端（wa1；實驗開關 exp_mon_vsync／EDITDESK_MON_VSYNC）。
   在 panel-preload.js（沙箱、隔離世界）裡由主程序 montex:boot 給原始碼後執行：new Function('MonPace', 'ipcRenderer', 'sharedTexture', src)。
   做的事：
   - 頁面最底層一張 <canvas>（position:fixed、圖層 --z-under、不吃滑鼠、data-layer=monitor-video）：畫在根背景之上、所有頁面內容之下；
     頁面照 Mac under 模式把監視器處的底色挖空（tlshared undPaint；monitor_embed 回 under:true），浮層一律在影片上面＝真 L2。
   - 主程序 montex:rect 給監視器矩形（頁面座標 CSS px；w=0＝藏）；montex:tex 收貼圖（第 g 代第 s 格）；montex:f 每格通知。
   - 每個 rAF 用 MonPace（desktop/monpace.js：照 mpv 目標時間挑 vsync＋相位鎖定）挑要畫的格，drawImage(VideoFrame)；畫過的格下一個 rAF 還給主機。
   - 頁面藏起來（rAF 停）時把手上的格全部還掉，主機不會被占滿。 */
const cv = document.createElement('canvas');
cv.id = '__montex'; cv.dataset.layer = 'monitor-video'; cv.setAttribute('aria-hidden', 'true');
cv.style.cssText = 'position:fixed;left:0;top:0;width:0;height:0;z-index:var(--z-under,-1);pointer-events:none;display:none;background:#000';
const g2 = cv.getContext('2d', { alpha: false, desynchronized: true });
cv.addEventListener('contextrestored', () => ipcRenderer.send('montex:again'));   // 繪圖環境遺失（顯示卡重設等）期間畫的都丟了；暫停中沒有下一格，要主動討一格
const slots = new Map();        // 'g:s' → 匯入的貼圖（換代時自己 release）
let gen = 0, mp = new MonPace({}), hold = [], cur = null, rect = null, ticking = false, stat = { drawn: 0, rel: 0, tex: 0, frames: 0, rafMiss: 0, drawMax: 0, drawSum: 0, gapMax: 0, gh: {}, rep: 0, dup: 0, texErr: 0, miss: 0 }, lastM = -1, lastTs = 0, lastDm = -1, lastDg = -1;   // gh＝相鄰兩次上屏隔幾個 vsync；rep＝與上一個間隔相同（24p＠60Hz 應 2/3 交替）
const key = (g, s) => g + ':' + s;
const rel = (g, s) => { stat.rel++; ipcRenderer.send('montex:rel', g, s); };
function mount() { if (!cv.isConnected && document.body) document.body.prepend(cv); }
function place() {
  mount(); if (!rect || !(rect.w > 0 && rect.h > 0)) { cv.style.display = 'none'; return; }
  Object.assign(cv.style, { display: 'block', left: rect.x + 'px', top: rect.y + 'px', width: rect.w + 'px', height: rect.h + 'px' });
}
function releaseAll() { for (const it of mp.flush()) rel(it.raw.g, it.s); for (const h of hold) rel(h.g, h.s); hold = []; }
ipcRenderer.on('montex:tex', (_e, g, s, tr) => {   // mon82：收一張＝回一張（主程序沒等到就重送）。重複收到的不再匯入（只補回覆）＝不會多占一份
  if (g < gen) return;
  if (g > gen) { releaseAll(); for (const k of [...slots.keys()]) if (+k.split(':')[0] < g - 1) { try { slots.get(k).release(); } catch (e) {} slots.delete(k); } gen = g; }
  let tok = null;
  if (slots.has(key(g, s))) stat.dup++;
  else { try { const x = sharedTexture.subtle.finishTransferSharedTexture(tr); tok = x.getFrameCreationSyncToken(); slots.set(key(g, s), x); stat.tex++; } catch (e) { if (stat.texErr++ < 3) ipcRenderer.send('montex:err', '貼圖匯入失敗 g' + g + ' s' + s + ' ' + e); return; } }
  ipcRenderer.send('montex:has', g, s, tok);
});
ipcRenderer.on('montex:chk', (_e, g) => ipcRenderer.send('montex:chk', g));
function draw(it) {
  const imp = slots.get(key(it.raw.g, it.s)); if (!imp) return false;
  let vf = null; try { vf = imp.getVideoFrame(); } catch (e) { return false; }
  if (cv.width !== vf.codedWidth || cv.height !== vf.codedHeight) { cv.width = vf.codedWidth; cv.height = vf.codedHeight; }
  const t0 = performance.now(); g2.drawImage(vf, 0, 0, cv.width, cv.height); vf.close(); const dt = performance.now() - t0; stat.drawSum += dt; if (dt > stat.drawMax) stat.drawMax = dt; stat.drawn++; return true;
}
function tick(ts) {
  ticking = false;
  if (document.hidden) { releaseAll(); lastM = -1; return; }
  const tv = performance.timeOrigin + ts; if (lastTs && lastM >= 0 && ts - lastTs > stat.gapMax) stat.gapMax = ts - lastTs; lastTs = ts;
  for (const h of hold) rel(h.g, h.s); hold = [];
  const m = mp.vsync(tv), { sel, drop } = mp.pick(m);
  if (lastM >= 0 && m - lastM > 1) stat.rafMiss += m - lastM - 1; lastM = m;   // 頁面主執行緒忙＝漏掉的 vsync（影片跟著頓）
  for (const d of drop) rel(d.raw.g, d.s);
  if (sel) { if (draw(sel)) { cur = sel; if (lastDm >= 0 && m - lastDm <= 8) { const g = m - lastDm; stat.gh[g] = (stat.gh[g] || 0) + 1; if (g === lastDg) stat.rep++; lastDg = g; } lastDm = m; ipcRenderer.send('montex:shown', sel.f, mp.A + (m + 1) * mp.V, mp.V); } hold.push({ g: sel.raw.g, s: sel.s }); }   // 上屏回報：畫在 tick m 的格在下一個 vsync 被看到（共用 patch：mpv 建 vsync 格線）
  if (mp.q.length || hold.length) kick(); else lastM = -1;   // 沒有待畫的格＝停（暫停中不每個 vsync 跑，頁面主執行緒輕一點）；下一格到（montex:f）再起
}
function kick() { if (!ticking) { ticking = true; requestAnimationFrame(tick); } }
ipcRenderer.on('montex:f', (_e, j) => {
  stat.frames++;
  if (j.g === gen && !slots.has(key(j.g, j.s))) stat.miss++;   // 這代的貼圖還沒到：這格畫不了（主程序收齊後會補畫）
  if (j.g !== gen || !slots.has(key(j.g, j.s)) || document.hidden) { rel(j.g, j.s); return; }
  mp.push({ f: j.f, s: j.s, tt: j.tt, ta: performance.timeOrigin + performance.now(), g: j.g });
  kick();
});
ipcRenderer.on('montex:rect', (_e, r) => { rect = r; place(); });
ipcRenderer.on('montex:stop', () => { releaseAll(); rect = null; place(); });
document.addEventListener('visibilitychange', () => { if (document.hidden) releaseAll(); else kick(); });
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', place); else place();
ipcRenderer.send('montex:ready');
return { stat: () => Object.assign({ gen, slots: slots.size, q: mp.q.length, L: mp.L, V: mp.V, rect }, stat, mp.stat) };
