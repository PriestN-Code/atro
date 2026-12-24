/* audit124：彈出層／拉動邊緣／視窗大小 版面回歸驅動（主程序跑；EDITDESK_AUDIT124TEST=1；見 scripts/audit124.sh）
   對 前端三個 view（preview 頁、頂列 console、AI 欄 term）：
   A 彈出層：爬每個可點的按鈕（點擊＋滑過＝tooltip）、右鍵選單、吐司 → 量新出現的浮層（position fixed／高 z-index／常見 class）
   B 每個浮層量：超出視窗／超出所屬 view／被 AI 欄蓋住／被監視器（mpv 原生視窗）蓋住／頂列浮層被預覽頁蓋住／被頁面其他元素蓋住／擋住觸發鈕／關閉後殘留
   C 拉動邊緣：自動找 cursor 為 *-resize 的細長元素（左右欄、時間軸高、監視器欄寬、AI 欄寬、旁白把手…）拉到最小／最大／回原位，量版面重疊、監視器跟框
   D 視窗大小：1280×800、1470×900、1920×1080、全螢幕
   結果：HOME/logs/audit124.json（rows＋summary）；失敗才存截圖 HOME/logs/a124_N.png；進度 HOME/logs/a124_progress.txt */
const fs = require('fs'), path = require('path');
const BW = require('electron').BrowserWindow;
const wait = ms => new Promise(r => setTimeout(r, ms));

const PAGE_JS = `(()=>{ if (window.__a124) return 1; let uid = 0; const map = {}, cm = {};
const RE = /pop|menu|tip|modal|dlg|dialog|toast|card|drop|ctx|sheet|overlay|ask|float/i;
const desc = e => (e.tagName.toLowerCase() + (e.id ? '#' + e.id : '') + (typeof e.className === 'string' && e.className.trim() ? '.' + e.className.trim().split(/\\s+/).slice(0, 2).join('.') : '')) + ((e.textContent || '').trim() ? '「' + e.textContent.trim().replace(/\\s+/g, ' ').slice(0, 16) + '」' : '');
const vw = () => innerWidth, vh = () => innerHeight;
window.__a124 = {
  snap() { const all = []; for (const el of document.querySelectorAll('body *')) { if (/^(SCRIPT|STYLE|LINK|META)$/.test(el.tagName) || (el.closest && el.closest('.xterm'))) continue; const cs = getComputedStyle(el), p = cs.position;   /* xterm 是第三方（AI 欄終端機），內部捲軸不歸我們宣告 data-layer */ if (p !== 'fixed' && p !== 'absolute') continue; if (cs.display === 'none' || cs.visibility === 'hidden' || +cs.opacity < 0.05) continue; const r = el.getBoundingClientRect(); if (r.width < 6 || r.height < 6) continue; const z = parseInt(cs.zIndex); const nm = (typeof el.className === 'string' ? el.className : '') + ' ' + el.id; if (!(p === 'fixed' || z >= 5 || RE.test(nm))) continue; if (!el.__a) el.__a = ++uid; map[el.__a] = el; all.push({ id: el.__a, el, r, pe: cs.pointerEvents, p, z: cs.zIndex, layer: (el.closest('[data-layer]') || { dataset: {} }).dataset.layer || '' }); }
    const set = new Set(all.map(a => a.el)); const out = [];
    for (const a of all) { let anc = null; for (let q = a.el.parentElement; q; q = q.parentElement) if (set.has(q)) { anc = q; break; } const big = x => { const r = x.getBoundingClientRect(); return r.width * r.height >= 0.85 * vw() * vh(); };
      a.backdrop = big(a.el); if (anc && !big(anc)) continue; out.push(a); }
    return out.map(a => ({ id: a.id, d: desc(a.el), x: a.r.left, y: a.r.top, w: a.r.width, h: a.r.height, pe: a.pe, backdrop: a.backdrop, p: a.p, z: a.z, layer: a.layer })); },
  fo(i) { const e = cm[i]; if (e && e.focus) { try { e.focus({ focusVisible: true }); } catch (x) { e.focus(); } } return 1; },
  cands() { const o = []; const seen = {}; for (const el of document.querySelectorAll('button,[role=button],[role=tab],summary,select,[aria-haspopup],[aria-expanded]')) { if (el.disabled || el.closest('[data-a124-skip]')) continue; const r = el.getBoundingClientRect(); if (r.width < 8 || r.height < 8 || r.right < 0 || r.bottom < 0 || r.left > vw() || r.top > vh()) continue; const cs = getComputedStyle(el); if (cs.visibility === 'hidden' || cs.display === 'none' || +cs.opacity < 0.1) continue;
      const key = (el.id || '') + '|' + (el.title || el.getAttribute('aria-label') || '') + '|' + (el.textContent || '').trim().slice(0, 12) + '|' + (el.className || '').toString().split(' ')[0]; seen[key] = (seen[key] || 0) + 1; if (seen[key] > 2) continue; const i = ++uid; cm[i] = el; o.push({ i, d: desc(el), dn: ((el.textContent || '') + ' ' + (el.id || '')).trim().slice(0, 60), t: ((el.textContent || '') + ' ' + (el.title || '') + ' ' + (el.getAttribute('aria-label') || '') + ' ' + (el.id || '')).trim().slice(0, 60), x: r.left, y: r.top, w: r.width, h: r.height }); } return o; },
  rc(i) { const e = cm[i]; if (!e || !e.isConnected) return null; const r = e.getBoundingClientRect(); return r.width < 4 ? null : { x: r.left, y: r.top, w: r.width, h: r.height }; },
  topAt(id, px, py) { const e = map[id]; if (!e) return null; const t = document.elementFromPoint(px, py); return t ? (e.contains(t) ? 'in' : desc(t)) : 'none'; },
  vp() { return { w: vw(), h: vh(), sw: document.documentElement.scrollWidth, sh: document.documentElement.scrollHeight, url: location.href.slice(-30) }; },
  panels() { const out = []; const base = document.body; const add = (e, depth) => { for (const c of e.children) { const cs = getComputedStyle(c); if (/^(SCRIPT|STYLE)$/.test(c.tagName) || /r-vsp|r-aislot|tx-split/.test(String(c.className)) || cs.display === 'none' || cs.visibility === 'hidden' || cs.position === 'fixed' || cs.position === 'absolute') continue; const r = c.getBoundingClientRect(); if (r.width * r.height < 6000) continue; out.push({ n: desc(c).slice(0, 40), x: r.left, y: r.top, w: r.width, h: r.height, el: c, depth }); if (depth < 1 && r.width * r.height > 60000) add(c, depth + 1); } }; add(base, 0);
    const bad = []; for (let i = 0; i < out.length; i++) for (let j = i + 1; j < out.length; j++) { const a = out[i], b = out[j]; if (a.el.contains(b.el) || b.el.contains(a.el)) continue; const ox = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x), oy = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y); if (ox > 3 && oy > 3) bad.push({ a: a.n, b: b.n, px: Math.round(ox * oy) }); }
    return { n: out.length, bad: bad.slice(0, 6), rects: out.map(a => ({ n: a.n, x: a.x, y: a.y, w: a.w, h: a.h })) }; },
  monBox(mx, my, mw, mh) { let best = null; for (const el of document.querySelectorAll('body *')) { const r = el.getBoundingClientRect(); if (Math.abs(r.left - mx) <= 2.5 && Math.abs(r.top - my) <= 2.5 && Math.abs(r.width - mw) <= 2.5 && Math.abs(r.height - mh) <= 2.5) { best = desc(el); break; } } return best; },
  handles() { const o = []; for (const el of document.querySelectorAll('body *')) { const cs = getComputedStyle(el); if (!/^(col-resize|row-resize|ew-resize|ns-resize)$/.test(cs.cursor)) continue; if (cs.display === 'none' || cs.visibility === 'hidden') continue; const r = el.getBoundingClientRect(); const thin = Math.min(r.width, r.height) <= 16 && Math.max(r.width, r.height) >= 30; if (!thin) continue; const i = ++uid; cm[i] = el; o.push({ i, d: desc(el).slice(0, 40), id: el.id, ax: r.width < r.height ? 'x' : 'y', x: r.left + r.width / 2, y: r.top + r.height / 2, w: r.width, h: r.height }); } return o; },
  noRange(i) { const e = cm[i], g = e && e.closest('[role=separator]'); if (!g) return false; const a = g.getAttribute('aria-valuemin'), b = g.getAttribute('aria-valuemax'); return a != null && b != null && +b <= +a; },   /* 把手所屬的 separator 宣告「最小＝最大」＝這個視窗尺寸下沒有可拖的範圍（例：旁白錄音卡在矮面板），不是壞掉 */
  ls() { const o = {}; try { for (let i = 0; i < localStorage.length; i++) { const k = localStorage.key(i); o[k] = localStorage.getItem(k); } } catch (e) {} return o; },
  esc() { return 1; }
}; return 1; })()`;

exports.run = async function run(c) {
  const { win, consoleView, previewView, termView, HOME } = c;
  const LOGD = path.join(HOME, 'logs'); try { fs.mkdirSync(LOGD, { recursive: true }); } catch (e) {}
  const NAME = process.env.EDITDESK_AUDIT124_NAME || (c.LAYOUT + (c.vlOn() ? '-vert' : c.LAYOUT === 'reel' ? '-std' : ''));
  const rows = []; let shotN = 0, nativeDlg = 0; const prog = m => { try { fs.appendFileSync(path.join(LOGD, 'a124_progress.txt'), new Date().toISOString().slice(11, 19) + ' ' + m + '\n'); } catch (e) {} };
  const save = () => { const bad = rows.filter(r => !r.pass); const byType = {}; for (const r of bad) { const k = r.type; byType[k] = (byType[k] || 0) + 1; }
    try { fs.writeFileSync(path.join(LOGD, 'audit124.json'), JSON.stringify({ name: NAME, summary: { total: rows.length, pass: rows.length - bad.length, fail: bad.length, byType, nativeDialogs: nativeDlg }, rows }, null, 1)); } catch (e) {} };
  try { for (const k of ['showMessageBox', 'showMessageBoxSync', 'showOpenDialog', 'showOpenDialogSync', 'showSaveDialog', 'showSaveDialogSync', 'showErrorBox']) { const sync = /Sync$/.test(k); c.dialog[k] = (...a) => { nativeDlg++; return sync ? (k === 'showMessageBoxSync' ? 1 : undefined) : Promise.resolve(k === 'showMessageBox' ? { response: 1, checkboxChecked: false } : { canceled: true, filePaths: [], filePath: undefined }); }; } } catch (e) {}   /* 原生對話框會卡死測試：一律當取消，次數記在 summary.nativeDialogs */

  const V = { preview: previewView, console: consoleView, term: termView };
  const js = (v, code) => v.webContents.executeJavaScript(code).catch(e => ({ __err: String(e).slice(0, 120) }));
  const inj = async v => { await js(v, PAGE_JS); };
  const A = (v, code) => js(v, '(()=>{try{return window.__a124.' + code + '}catch(e){return {__err:String(e)}}})()');
  const bounds = v => v.getBounds();
  const monInfo = () => { const r = c.monRect(); const hid = c.monHidden() || !c.previewOn() || c.popOn() || !r || !(r.w > 0); if (hid) return { vis: false }; const pb = bounds(previewView); return { vis: true, x: pb.x + r.x, y: pb.y + r.y, w: r.w, h: r.h }; };
  const rectOf = o => ({ x: o.x, y: o.y, w: o.w ?? o.width, h: o.h ?? o.height });
  const ix = (a, b) => { a = rectOf(a); b = rectOf(b); const ox = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x), oy = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y); return ox > 0 && oy > 0 ? { ox, oy, px: Math.round(ox * oy) } : null; };
  const shot = async (v, tag) => { if (shotN >= 60) return ''; try { const f = 'a124_' + (++shotN) + '_' + tag.replace(/[^\w-]/g, '_').slice(0, 30) + '.png';
    if (/^(under_|monitor_|panel_under)/.test(tag)) { const cb = win.getContentBounds(); require('child_process').execFileSync('/usr/sbin/screencapture', ['-x', '-R' + [cb.x, cb.y, cb.width, cb.height].join(','), path.join(LOGD, f)], { timeout: 8000 }); return f; }   /* 被蓋住類：要看真正合成後的畫面（含 mpv 原生視窗、view 疊放），用螢幕截圖 */
    fs.writeFileSync(path.join(LOGD, f), (await v.webContents.capturePage()).toPNG()); return f; } catch (e) { return ''; } };
  let CFG = {};   // 目前尺寸／AI 狀態標籤
  const row = async (scn, pass, type, px, extra, v) => { const r = { ctx: NAME + '|' + CFG.tag, scenario: scn, pass: !!pass, type: pass ? '' : type, px: pass ? 0 : Math.round(px || 0), note: extra || '' }; if (!pass && v) r.shot = await shot(v, type + '_' + scn); rows.push(r); if (rows.length % 25 === 0) save(); return r; };

  const mouse = async (v, evs, gap) => { const wc = v.webContents; for (const e of evs) { if (e.wait) { await wait(e.wait); continue; } wc.sendInputEvent(e); await wait(gap || 12); } };
  const clickAt = (v, x, y, right) => mouse(v, [{ type: 'mouseMove', x, y }, { type: 'mouseDown', x, y, button: right ? 'right' : 'left', clickCount: 1 }, { type: 'mouseUp', x, y, button: right ? 'right' : 'left', clickCount: 1 }]);
  const esc = async v => { v.webContents.focus(); await mouse(v, [{ type: 'keyDown', keyCode: 'Escape' }, { type: 'keyUp', keyCode: 'Escape' }]); };

  /* 評估一個浮層（f：頁面座標）；trig：觸發鈕矩形（頁面座標）或 null */
  async function evalFloater(vn, f, trig, scn) {
    const v = V[vn], vb = bounds(v), cb = win.getContentBounds(); const W = cb.width, H = cb.height;
    const wr = { x: vb.x + f.x, y: vb.y + f.y, w: f.w, h: f.h }; const area = f.w * f.h; const probs = [];
    if (f.backdrop) return;
    if ((f.p === 'fixed' || f.p === 'absolute') && f.z !== 'auto' && !f.layer) probs.push(['no_data_layer', 1]);   /* A0：浮動元素必須宣告 data-layer（類型表見 tlshared.js LAYER_MAP／knowledge/設計_圖層層級.md） */
    const mon = monInfo(), tv = termView.getVisible && termView.getVisible() ? bounds(termView) : null, vl = c.vlOn();
    const ord = win.contentView.children || []; const zi = x => ord.indexOf(x); const above = (a, b) => zi(a) > zi(b);   /* z 順序：children 後面的在上面（popSet 會把頂列 view 提到最上） */
    const ovWin = Math.max(0, -wr.x, -wr.y, wr.x + wr.w - W, wr.y + wr.h - H); if (ovWin > 1) probs.push(['out_of_window', ovWin * Math.min(f.w, f.h)]);
    const ovView = Math.max(0, -f.x, -f.y, f.x + f.w - vb.width, f.y + f.h - vb.height); if (ovView > 1 && ovView > ovWin + 1) probs.push(['clipped_by_view', ovView * Math.min(f.w, f.h)]);
    if (mon.vis && vn !== 'term') { const i = ix(wr, mon); if (i && i.px > 60) { const px = c.monUnder && c.monUnder() && vn === 'preview' ? 0 : c.monEmbed && c.monEmbed() && vn === 'preview' ? uncovered(wr, mon, vb) : i.px;   /* A0c（=under）：監視器在預覽頁底下，預覽頁的浮層一定畫在上面 */ if (px > 60) probs.push(['under_monitor', px]); } }   /* A0b（EDITDESK_MONEMBED=1）：主程序已挖洞的部分看得到，只算沒被洞蓋到的面積 */
    if (tv && vn !== 'term' && above(termView, v)) { const i = ix(wr, tv); if (i && i.px > 60) probs.push(['under_ai_column', i.px]); }
    if (vn === 'console' && c.previewOn() && above(previewView, consoleView)) { const pv = bounds(previewView); const i = ix(wr, pv); if (i && i.px > 60) probs.push(['under_preview_page', i.px]); }
    if (trig && area < 0.4 * vb.width * vb.height) { const t = { x: trig.x, y: trig.y, w: trig.w, h: trig.h }; const i = ix({ x: f.x, y: f.y, w: f.w, h: f.h }, t); if (i && i.px > 0.5 * t.w * t.h) probs.push(['covers_trigger', i.px]); }
    if (f.pe !== 'none' && area > 1500) { const pts = [[f.x + f.w / 2, f.y + f.h / 2], [f.x + f.w * 0.2, f.y + f.h * 0.5], [f.x + f.w * 0.8, f.y + f.h * 0.5]].filter(p => p[0] >= 0 && p[1] >= 0 && p[0] < vb.width && p[1] < vb.height); if (pts.length) { let inCnt = 0, other = ''; for (const p of pts) { const r = await A(v, 'topAt(' + f.id + ',' + p[0] + ',' + p[1] + ')'); if (r === 'in') inCnt++; else other = String(r).slice(0, 40); } if (!inCnt) probs.push(['behind_other_element', area]); } }
    if (!probs.length) await row(scn, true, '', 0, f.d.slice(0, 40) + ' ' + Math.round(f.w) + '×' + Math.round(f.h));
    else for (const [t, px] of probs) await row(scn, false, t, px, f.d.slice(0, 60) + ' topH=' + c.TOP_H() + ' @' + Math.round(wr.x) + ',' + Math.round(wr.y) + ' ' + Math.round(f.w) + '×' + Math.round(f.h) + (probs.some(q => q[0] === 'covers_trigger') && trig ? ' trig=' + Math.round(trig.x) + ',' + Math.round(trig.y) + ' ' + Math.round(trig.w) + '×' + Math.round(trig.h) + (trig.d ? ' ' + trig.d : '') : ''), v);   /* 觸發鈕座標也寫進備註，才看得出是誰蓋誰 */
  }
  /* A0b：浮層∩監視器 之中，沒被主程序目前套用的洞（c.monHoles，預覽頁座標）蓋到的面積（2px 格點取樣） */
  function uncovered(wr, mon, vb) { const hs = (c.monHoles() || []).map(h => ({ x: vb.x + h.x, y: vb.y + h.y, w: h.w, h: h.h })); if (c.monAllHoled && c.monAllHoled()) return 0;
    const l = Math.max(wr.x, mon.x), t = Math.max(wr.y, mon.y), r = Math.min(wr.x + wr.w, mon.x + mon.w), b = Math.min(wr.y + wr.h, mon.y + mon.h); let n = 0;
    for (let y = t + 1; y < b; y += 2) for (let x = l + 1; x < r; x += 2) if (!hs.some(h => x >= h.x - 0.5 && x <= h.x + h.w + 0.5 && y >= h.y - 0.5 && y <= h.y + h.h + 0.5)) n += 4;
    return n; }
  /* 常駐控制鈕不算「關閉後殘留」：.r-ifold＝短片右欄展開後自己的收合鈕（rail 展開是停靠欄、不是彈出層，Esc 本來就不收）；#tobot＝AI 欄終端機捲離底部時的「回到底部」，由捲動狀態決定顯示。兩者都是狀態驅動、有自己的關閉方式，不是點擊開出來的浮層（G2 2026-11-25） */
  const PERSIST_CTL = /^button\.fold\.r-ifold\b|^button#tobot\b/;
  const keyOf = f => f.id;
  async function diffFloaters(vn, before) { const now = await A(V[vn], 'snap()'); if (!Array.isArray(now)) return []; const b = new Set((before || []).map(keyOf)); return now.filter(f => !b.has(f.id)); }

  const DENY = /結束|離開|登出|匯入|加入素材|新增素材|選擇.*(資料夾|檔案)|瀏覽|在 Finder|另存|錄音|送出|傳送|發送|send|返回|首頁|專案設定|編輯器|全螢幕|fullscreen|fsb|新專案|開啟專案|切換專案|quit|重新載入|reload/i, DESTR = /刪除|移除|清除|delete|remove|trash|關閉專案|重置|全部還原/i;   /* DENY 只比對按鈕文字＋id（title 常是長說明，會誤殺）；DESTR 連 title 一起比 */
  const URLDRIFT = v => A(v, 'vp()').then(x => x && x.url);

  /* ---- A：爬按鈕 ---- */
  async function crawl(vn, opt) {
    const v = V[vn]; if (!v || (vn === 'term' && !termView.getVisible()) || (vn === 'preview' && !c.previewOn())) return;
    await inj(v); const url0 = await URLDRIFT(v); const cands = await A(v, 'cands()'); if (!Array.isArray(cands)) { await row('crawl:' + vn, false, 'driver_error', 0, JSON.stringify(cands).slice(0, 80)); return; }
    const den = cands.filter(k => DENY.test(k.dn) || DESTR.test(k.t)).map(k => k.d.slice(0, 30)); if (den.length) prog('  略過 ' + vn + ': ' + den.join(' | ').slice(0, 600)); let list = cands.filter(k => !DENY.test(k.dn) && !DESTR.test(k.t)); if (opt.core) list = list.filter(k => k.y < 110); list = list.slice(0, opt.max || 90);
    prog(NAME + ' ' + CFG.tag + ' crawl ' + vn + ' ' + list.length + '/' + cands.length);
    for (const k of list) {
      const rc = await A(v, 'rc(' + k.i + ')'); if (!rc || rc.__err) continue; const cx = rc.x + rc.w / 2, cy = rc.y + rc.h / 2; if (cx < 0 || cy < 0) continue;
      const scn = vn + ':' + k.d.slice(0, 36);
      await esc(v); await wait(80); const b0 = await A(v, 'snap()');
      // 滑過（tooltip／資訊卡）
      await mouse(v, [{ type: 'mouseMove', x: cx - 3, y: cy }, { type: 'mouseMove', x: cx, y: cy }, { wait: 750 }]); let nf = await diffFloaters(vn, b0);
      for (const f of nf) await evalFloater(vn, f, rc, 'hover|' + scn);
      await mouse(v, [{ type: 'mouseMove', x: 2, y: 2 }, { wait: 150 }]);
      // 聚焦（鍵盤聚焦也會出提示：A0 第三種觸發）
      await A(v, 'fo(' + k.i + ')'); await wait(450); nf = await diffFloaters(vn, b0); for (const f of nf) await evalFloater(vn, f, rc, 'focus|' + scn);
      await esc(v); await wait(80);
      // 點擊
      const b1 = await A(v, 'snap()'); const d0 = nativeDlg; const W0 = new Set(BW.getAllWindows().map(w => w.id)); await clickAt(v, cx, cy); await wait(420); nf = await diffFloaters(vn, b1);
      for (const w of BW.getAllWindows()) if (!W0.has(w.id) && !w.isDestroyed()) { const b = w.getBounds(); const d = require('electron').screen.getDisplayMatching(b).workArea; const out = Math.max(0, d.x - b.x, d.y - b.y, b.x + b.width - d.x - d.width, b.y + b.height - d.y - d.height); await row('window|' + scn, out <= 2, 'new_window_off_screen', out, '新視窗 ' + b.width + '×' + b.height + ' @' + b.x + ',' + b.y + ' 標題「' + w.getTitle().slice(0, 20) + '」', v); try { w.close(); } catch (e) {} await wait(300); }
      if (nf.length) { const rc2 = await A(v, 'rc(' + k.i + ')'); const trig2 = rc2 && !rc2.__err ? rc2 : null; /* 點下去版面會重排（例：〔彈出〕監視器→欄位收成 48px 條）：觸發鈕要用點完之後的位置量，用點之前的舊座標會把已經搬走的鈕當成被蓋住 */
        for (const f of nf) await evalFloater(vn, f, trig2 ? Object.assign({ d: k.d }, trig2) : null, 'click|' + scn); }
      if (nativeDlg > d0) await row('click|' + scn, true, '', 0, '叫了原生對話框（已當取消）');
      const u = await URLDRIFT(v); if (u && url0 && u !== url0) { await row('click|' + scn, false, 'page_navigated', 0, url0 + '→' + u, v); prog('page navigated, stop crawl ' + vn); return; }
      // 關閉：Esc
      if (nf.length) { await esc(v); await mouse(v, [{ type: 'mouseMove', x: 2, y: 2 }]); await wait(300); const left = (await diffFloaters(vn, b1)).filter(f => !f.backdrop && !/toast|tip/i.test(f.d) && !PERSIST_CTL.test(f.d)); if (left.length) { await clickAt(v, 3, 3); await wait(250); const left2 = (await diffFloaters(vn, b1)).filter(f => !f.backdrop && !/toast|tip/i.test(f.d) && !PERSIST_CTL.test(f.d)); await row('close|' + scn, !left2.length, 'residue_after_close', left2.length, (left.length ? 'Esc 沒關（' + left.map(f => f.d.slice(0, 24)).join(',') + '）' : '') + (left2.length ? ' 點空白也沒關' : ''), v); } }
      else await row('click|' + scn, true, '', 0, '沒有浮層（動作型按鈕）');
    }
    await esc(v);
  }

  /* ---- A2：右鍵選單 ---- */
  async function rightClicks() {
    const v = previewView; if (!c.previewOn()) return; await inj(v);
    const targets = await js(v, `(()=>{ const t = []; const add = (n, x, y) => t.push({ n, x: Math.round(x), y: Math.round(y) });
      const rect = s => { const e = document.querySelector(s); if (!e) return null; const r = e.getBoundingClientRect(); return r.width > 8 && r.height > 8 ? r : null; };
      for (const [n, s] of [['時間軸', '#tlc'], ['時間軸(短片)', '.rtl canvas'], ['監視器', '#monbox'], ['監視器(短片)', '#rMonMount'], ['逐字稿', '#txb'], ['素材庫', '#paneBin'], ['素材庫(短片)', '#rBinMount'], ['字幕鈕', '#capBtn'], ['字幕顯示', '#capShow']]) { const r = rect(s); if (!r) continue;
        for (const fx of [0.04, 0.12, 0.5, 0.97]) for (const fy of (/時間軸/.test(n) ? [0.12, 0.3, 0.5, 0.7, 0.9, 0.97] : [0.2, 0.6, 0.97])) add(n + '@' + fx + ',' + fy, r.left + r.width * fx, r.top + r.height * fy); }
      return t; })()`);
    if (!Array.isArray(targets)) return; prog(NAME + ' ' + CFG.tag + ' rightclick ' + targets.length);
    for (const t of targets) { await esc(v); await wait(60); const b0 = await A(v, 'snap()'); await clickAt(v, t.x, t.y, true); await wait(350); const nf = await diffFloaters('preview', b0);
      if (!nf.length) { continue; } for (const f of nf) await evalFloater('preview', f, null, 'rclick|' + t.n);
      await esc(v); await mouse(v, [{ type: 'mouseMove', x: 2, y: 2 }]); await wait(300); const left = (await diffFloaters('preview', b0)).filter(f => !f.backdrop && !/toast|tip/i.test(f.d) && !PERSIST_CTL.test(f.d)); if (left.length) { await clickAt(v, 3, 3); await wait(200); const l2 = (await diffFloaters('preview', b0)).filter(f => !f.backdrop && !/toast|tip/i.test(f.d) && !PERSIST_CTL.test(f.d)); await row('rclose|' + t.n, !l2.length, 'residue_after_close', l2.length, 'Esc 沒關 ' + left.map(f => f.d.slice(0, 24)).join(','), v); } }
    await esc(v);
  }
  /* 吐司 */
  async function toasts() { const v = previewView; if (!c.previewOn()) return; await inj(v); await esc(v); const b0 = await A(v, 'snap()');
    const r = await js(v, "(()=>{ try { if (typeof toast === 'function') { toast('audit124 測試吐司：這是一行比較長的提示文字用來看有沒有被切到'); return 'toast'; } if (window.REEL && REEL.toast) { REEL.toast('audit124 測試吐司：這是一行比較長的提示文字用來看有沒有被切到'); return 'REEL.toast'; } } catch (e) { return 'err ' + e; } return 'none'; })()");
    await wait(300); const nf = await diffFloaters('preview', b0); if (!nf.length) { await row('toast', r === 'none' || /err/.test(String(r)) ? true : false, 'toast_not_visible', 0, String(r)); return; } for (const f of nf) await evalFloater('preview', f, null, 'toast'); await wait(3500); }

  /* ---- 版面不變式 ---- */
  async function invariants(scn, opt) {
    opt = opt || {}; await wait(opt.settle || 700); const v = previewView; let issues = [];
    if (c.previewOn()) { await inj(v); const vp = await A(v, 'vp()'); if (vp && vp.sw > vp.w + 2) issues.push(['h_scroll', vp.sw - vp.w]); if (vp && vp.sh > vp.h + 2) issues.push(['v_scroll', vp.sh - vp.h]);
      const pn = await A(v, 'panels()'); if (pn && pn.bad) for (const b of pn.bad) issues.push(['panel_overlap', b.px, b.a + ' × ' + b.b]);
      const pb = bounds(previewView), tv = termView.getVisible() ? bounds(termView) : null, mon = monInfo();
      if (tv && pn && pn.rects && !c.vlOn()) for (const r of pn.rects) { const i = ix({ x: pb.x + r.x, y: pb.y + r.y, w: r.w, h: r.h }, tv); if (i && i.px > 40) issues.push(['panel_under_ai', i.px, r.n]); }
      if (mon.vis) { if (tv) { const i = ix(mon, tv); if (i && i.px > 40) issues.push(['monitor_over_ai', i.px]); }
        const st = await c.monState(); if (st && st.real && st.want) { const d = Math.max(Math.abs(st.real.x - st.want.x), Math.abs(st.real.y - st.want.y), Math.abs(st.real.w - st.want.w), Math.abs(st.real.h - st.want.h)); if (d > 2.5) issues.push(['monitor_misaligned', d, 'real ' + JSON.stringify(st.real) + ' want ' + JSON.stringify(st.want)]); }
        const r = c.monRect(); const bx = await A(v, 'monBox(' + r.x + ',' + r.y + ',' + r.w + ',' + r.h + ')'); if (!bx) issues.push(['monitor_rect_stale', 1, JSON.stringify({ x: r.x, y: r.y, w: r.w, h: r.h })]);
        const cb = win.getContentBounds(); if (mon.x < -1 || mon.y < -1 || mon.x + mon.w > cb.width + 1 || mon.y + mon.h > cb.height + 1) issues.push(['monitor_out_of_window', 1]); } }
    if (opt.edge) { const tvb = termView.getVisible() ? bounds(termView) : null; if (tvb && tvb.width < 200) issues.push(['ai_too_narrow', tvb.width]); }
    const nb = win.getContentBounds(); const cbo = (await js(consoleView, '(()=>{const t=document.querySelector(".top");if(!t)return null;const r=t.getBoundingClientRect();const kids=[...t.querySelectorAll(":scope > *, :scope > * > *, .tgr > .rbar > *, .tgr .btn")].map(e=>{const q=e.getBoundingClientRect();return q.width?(e.id||e.className||e.tagName)+"@"+Math.round(q.left)+"-"+Math.round(q.right)+" w"+Math.round(q.width):null}).filter(Boolean).join(" | ");const cs=getComputedStyle(t),bd=document.body.getBoundingClientRect(),g=t.querySelector(".tgr");const gs=g?getComputedStyle(g):null;return {h:r.height,sw:document.documentElement.scrollWidth,w:document.documentElement.clientWidth,tl:Math.round(r.left),tr:Math.round(r.right),kids:"cw "+document.documentElement.clientWidth+" bodySW "+document.body.scrollWidth+" par "+t.parentElement.tagName+"."+t.parentElement.className+" "+Math.round(t.parentElement.getBoundingClientRect().left)+"-"+Math.round(t.parentElement.getBoundingClientRect().right)+" topMargin "+cs.marginLeft+"/"+cs.marginRight+" topMinW "+cs.minWidth+" topDisp "+cs.display+" bodyMinW "+getComputedStyle(document.body).minWidth+" body "+Math.round(bd.left)+"-"+Math.round(bd.right)+" topPad "+cs.paddingLeft+"/"+cs.paddingRight+" topW "+cs.width+" tgr flex "+(gs&&gs.flex)+" minW "+(gs&&gs.minWidth)+" :: "+kids}})()')); if (cbo && cbo.sw > cbo.w + 2) issues.push(['top_bar_h_scroll', cbo.sw - cbo.w, 'top ' + cbo.tl + '-' + cbo.tr + ' vw ' + cbo.w + ' :: ' + cbo.kids]);
    if (!issues.length) await row(scn, true, '', 0, nb.width + '×' + nb.height);
    else for (const [t, px, n] of issues) await row(scn, false, t, px, (n || '') + ' win ' + nb.width + '×' + nb.height, previewView);
    return issues.length;
  }

  /* ---- C：拉動邊緣 ---- */
  async function edges() {
    const targets = [];
    if (c.previewOn()) { await inj(previewView); const h = await A(previewView, 'handles()'); if (Array.isArray(h)) for (const x of h) targets.push(Object.assign({ vn: 'preview' }, x)); }
    if (termView.getVisible()) { await inj(termView); const h = await A(termView, 'handles()'); if (Array.isArray(h)) for (const x of h) targets.push(Object.assign({ vn: 'term' }, x)); }
    prog(NAME + ' ' + CFG.tag + ' edges ' + targets.map(t => t.vn + ':' + t.d).join(' | '));
    for (const t of targets) {
      const v = V[t.vn]; const ax = t.ax, scn = 'drag|' + t.vn + ':' + t.d; const ls0 = t.vn === 'preview' ? await A(v, 'ls()') : null;
      const run = async (label, delta) => { const a = await A(v, 'rc(' + t.i + ')'); if (!a || a.__err) return null; const vp = await A(v, 'vp()'); const x = a.x + a.w / 2, y = a.y + a.h / 2;
        const tx = ax === 'x' ? Math.max(2, Math.min(vp.w - 2, x + delta)) : x, ty = ax === 'y' ? Math.max(2, Math.min(vp.h - 2, y + delta)) : y;   /* sendInputEvent 超出 view 的座標會被丟掉，要夾在 view 內（view 邊緣＝拉到底） */
        const dist = Math.abs(ax === 'x' ? tx - x : ty - y), steps = Math.max(6, Math.ceil(dist / 25)); const evs = [{ type: 'mouseMove', x: x + 4, y: y + 4 }, { type: 'mouseMove', x, y }, { wait: 250 }, { type: 'mouseDown', x, y, button: 'left', clickCount: 1 }];
        for (let s2 = 1; s2 <= steps; s2++) { const f = s2 / steps; evs.push({ type: 'mouseMove', x: x + (tx - x) * f, y: y + (ty - y) * f, button: 'left', modifiers: ['leftButtonDown'] }); }
        evs.push({ type: 'mouseUp', x: tx, y: ty, button: 'left', clickCount: 1 }); v.webContents.focus(); await mouse(v, evs, 10); await wait(500);
        let n = await A(v, 'rc(' + t.i + ')'); const nb = termView.getVisible() ? bounds(termView) : null; if (t.vn === 'term' && nb) n = { x: nb.x, y: nb.y, w: 6, h: nb.height };   /* AI 欄邊緣把手在 term view 內（view 自己跟著動）→ 改用 term view 的螢幕位置 */
        await invariants(scn + '|' + label, { edge: true, settle: 350 }); return { rc: n, term: nb }; };
      const o = await A(v, 'rc(' + t.i + ')'); if (!o || o.__err) { await row(scn, false, 'handle_gone', 0, '把手不見了', v); continue; }
      const dmin = ax === 'x' ? -3000 : -3000, dmax = 3000;
      const r1 = await run('min', dmin), r2 = await run('max', dmax); const r3 = await run('back', (ax === 'x' ? (o.x + o.w / 2) - ((r2 && r2.rc) ? r2.rc.x + r2.rc.w / 2 : o.x) : (o.y + o.h / 2) - ((r2 && r2.rc) ? r2.rc.y + r2.rc.h / 2 : o.y)));
      const moved = t.vn === 'term' ? 1e9 : r1 && r2 && r1.rc && r2.rc && (ax === 'x' ? Math.abs(r1.rc.x - r2.rc.x) : Math.abs(r1.rc.y - r2.rc.y)); const nr = !moved || moved <= 4 ? await A(v, 'noRange(' + t.i + ')') : false; await row(scn + '|moves', (!!moved && moved > 4) || nr === true, 'handle_does_not_move', moved || 0, '最小→最大 位移 ' + Math.round(moved || 0) + 'px' + (nr === true ? '（此尺寸沒有可拖範圍：aria-valuemin＝valuemax，判定通過）' : ''), v);
      if (t.vn !== 'term' && r3 && r3.rc) { const err = ax === 'x' ? Math.abs((r3.rc.x + r3.rc.w / 2) - (o.x + o.w / 2)) : Math.abs((r3.rc.y + r3.rc.h / 2) - (o.y + o.h / 2)); await row(scn + '|roundtrip', err <= 6, 'drag_no_roundtrip', err, '回原位誤差 ' + Math.round(err) + 'px（原 ' + Math.round(ax === 'x' ? o.x : o.y) + '／最小 ' + (r1 && r1.rc ? Math.round(ax === 'x' ? r1.rc.x : r1.rc.y) : '?') + '／最大 ' + (r2 && r2.rc ? Math.round(ax === 'x' ? r2.rc.x : r2.rc.y) : '?') + '／回 ' + Math.round(ax === 'x' ? r3.rc.x : r3.rc.y) + '）', v); }
      if (t.vn === 'term') { await wait(900); let sv = null; try { sv = JSON.parse(fs.readFileSync(c.settingsFile, 'utf8')).side_w; } catch (e) {} const tw = bounds(termView).width; const exp = c.sideW(); await row(scn + '|saved', sv != null && Math.abs(sv - exp) <= 2, 'state_not_saved', Math.abs((sv || 0) - exp), 'settings side_w=' + sv + ' 記憶體=' + exp + ' 視圖寬=' + tw, termView); }
      else { const ls1 = await A(v, 'ls()'); const ch = ls0 && ls1 ? Object.keys(ls1).filter(k => ls1[k] !== ls0[k]) : []; await row(scn + '|persist', true, '', 0, 'localStorage 變動：' + (ch.join(',') || '無')); }
    }
  }

  /* ---- 時間軸片段修剪（短片頁：ReelTimeline）---- */
  async function trims() {
    if (!c.previewOn() || c.LAYOUT !== 'reel') return; const v = previewView; await inj(v);
    const info = await js(v, "(()=>{ const T = window.ReelTimeline; if (!T || !T.inst || !T.inst()) return null; const cv = document.querySelector('.rtl canvas'); if (!cv) return null; const r = cv.getBoundingClientRect(); const rows = T.rows(); const vr = rows.find(q => q.kind === 'v'); const L = T.layout(); return { x: r.left, y: r.top, rows, vr, L, X: L.map(o => ({ id: o.id, x0: T.inst().X(o.t), x1: T.inst().X(o.t + o.d) })) }; })()");
    if (!info || !info.vr || !info.L || info.L.length < 2) { await row('trim', true, '', 0, '沒有可修剪的片段（略過）'); return; }
    const lay = () => js(v, 'JSON.stringify(window.ReelTimeline.layout())').then(s => { try { return JSON.parse(s); } catch (e) { return null; } });
    const sane = L => L && L.every(o => isFinite(o.t) && isFinite(o.d) && o.d > 0.01);
    for (let [label, idx, side, dx] of [['右緣縮到最小', 0, 1, -4000], ['右緣拉到最大', 0, 1, 4000], ['左緣縮到最小', 1, 0, 4000], ['左緣拉到最大', 1, 0, -4000]]) {
      const fresh = await js(v, "(()=>{ const T = window.ReelTimeline; const L = T.layout(); const r = document.querySelector('.rtl canvas').getBoundingClientRect(); const vr = T.rows().find(q => q.kind === 'v'); return { x: r.left, y: r.top + vr.y + vr.h / 2, a: L.map(o => ({ x0: T.inst().X(o.t), x1: T.inst().X(o.t + o.d) })) }; })()"); if (!fresh || !fresh.a || !fresh.a[idx]) continue;
      const ex = fresh.x + (side ? fresh.a[idx].x1 - 2 : fresh.a[idx].x0 + 2), ey = fresh.y; const vpw = (await A(v, 'vp()')).w; dx = Math.max(2 - ex, Math.min(vpw - 2 - ex, dx)); const steps = Math.max(8, Math.ceil(Math.abs(dx) / 25)); const evs = [{ type: 'mouseMove', x: ex, y: ey }, { type: 'mouseDown', x: ex, y: ey, button: 'left', clickCount: 1 }];
      for (let s = 1; s <= steps; s++) evs.push({ type: 'mouseMove', x: ex + dx * s / steps, y: ey, button: 'left', modifiers: ['leftButtonDown'] }); evs.push({ type: 'mouseUp', x: ex + dx, y: ey, button: 'left', clickCount: 1 }); v.webContents.focus(); await mouse(v, evs, 14); await wait(500);
      const L = await lay(); await row('trim|' + label, sane(L), 'trim_invalid_layout', 1, JSON.stringify((L || []).map(o => [+o.t.toFixed(2), +o.d.toFixed(2)])).slice(0, 120), v); await invariants('trim|' + label + '|layout', { settle: 200 });
      await v.webContents.focus(); await mouse(v, [{ type: 'keyDown', keyCode: 'z', modifiers: ['meta'] }, { type: 'keyUp', keyCode: 'z', modifiers: ['meta'] }]); await wait(300);
    }
  }

  /* ---- 一輪（目前尺寸＋AI 狀態）---- */
  async function round(tag, full) {
    CFG = { tag }; if (process.env.EDITDESK_AUDIT124_ONLY === 'edges') { /* 略過吐司 */ } if (!c.previewOn() && c.showPreview) { await c.showPreview(true); await wait(2500); await inj(previewView); } await invariants('layout'); if (process.env.EDITDESK_AUDIT124_ONLY !== 'edges') await toasts();
    const only = process.env.EDITDESK_AUDIT124_ONLY || '';   // edges＝只跑拉動邊緣＋修剪；popups＝只跑彈出層
    if (only !== 'edges') { for (const vn of ['console', 'preview', 'term']) await crawl(vn, { core: !full, max: full ? 90 : 40 }); await rightClicks(); }
    if (only !== 'popups') { await edges(); await trims(); } save();
  }
  const setAI = async on => { c.toggleTerminal(on); await wait(900); };
  const sizes = (process.env.EDITDESK_AUDIT124_SIZES || '1280x800,1470x900,1920x1080,full').split(',');
  const first = (process.env.EDITDESK_AUDIT124_FULL || '1280x800,1470x900').split(',');
  try {
    await wait(5000); if (c.showPreview) await c.showPreview(true); await wait(4000); await inj(previewView); await inj(consoleView); await inj(termView);
    for (const sz of sizes) {
      if (sz === 'full') { c.toggleFull(true); await wait(2500); } else { if (c.fullOn()) { c.toggleFull(false); await wait(2000); } const [w, h] = sz.split('x').map(Number); win.setSize(w, h); win.center && 0; await wait(1500); }
      const cb = win.getContentBounds(); prog(NAME + ' size ' + sz + ' → ' + cb.width + '×' + cb.height);
      for (const ai of ['open', 'closed']) { await setAI(ai === 'open'); if (sz !== 'full') { const [w, h] = sz.split('x').map(Number); const cur = win.getSize(); if (cur[0] !== w || cur[1] !== h) { win.setSize(w, h); await wait(1200); } } await inj(previewView); await inj(consoleView); await inj(termView); await round(sz + '|AI' + ai, first.includes(sz) && process.env.EDITDESK_AUDIT124_QUICK !== '1'); }
    }
    if (c.fullOn()) { c.toggleFull(false); await wait(1500); }
  } catch (e) { await row('driver', false, 'driver_error', 0, String(e.stack || e).slice(0, 300)); }
  save(); prog('done ' + rows.length + ' rows'); setTimeout(() => c.quit(), 500);
};
