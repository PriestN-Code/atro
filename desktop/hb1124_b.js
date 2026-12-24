/* hb1124：真人行為驗證驅動（主程序跑；EDITDESK_HB1124TEST=<路徑代號> 例 P01；由 scripts/hb1124.ps1 啟動）
   設計：knowledge/驗證_真人行為_2026-11-24.md。只測、只記錄，不修 App。
   規定：一律 webContents.sendInputEvent（滑鼠移動＝一串中間點）；不 el.click()、不呼叫 App 內部函式完成操作（只讀狀態）；
         唯一例外＝原生檔案對話框改回傳夾具複本路徑（結果標 native_stub）。
   環境變數：HB_OUT（產物夾）、HB_PROJ（夾具複本）、HB_SEED（預設 1124）、HB_ROLE（novice|expert，預設依路徑）、HB_PHASE（P11 分階段）
   結果：<HB_OUT>\result.json = { id, role, seed, steps:[{n,action,expect,pass,evidence,ms,shots,confusion}], confusion:[], verdict, notes } */
const fs = require('fs'), path = require('path'), cp = require('child_process');
const { screen } = require('electron');
const wait = ms => new Promise(r => setTimeout(r, ms));

/* ---------- 固定種子亂數 ---------- */
function mulberry32(a) { return function () { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }

const ROLE_BY_PATH = { P01: 'novice', P02: 'novice', P03: 'expert', P04: 'novice', P05: 'novice', P06: 'expert', P07: 'expert', P08: 'novice', P09: 'expert', P10: 'expert', P11: 'novice', P12: 'expert' };
const TERMS = /pass1|pipeline|VLM|run_state|proxy|cutlist|stderr|traceback|undefined|NaN|\[object/i;

exports.paths = {};   /* 路徑登記表：id → async H => {…}（檔尾定義） */

exports.run = async function run(c) {
  const ID = String(process.env.EDITDESK_HB1124TEST || 'P01').trim();
  const SEED = Number(process.env.HB_SEED || 1124), R = mulberry32(SEED);
  const ROLE = process.env.HB_ROLE || ROLE_BY_PATH[ID] || 'novice';
  const OUT = process.env.HB_OUT || path.join(c.HOME, 'hb_out'); fs.mkdirSync(path.join(OUT, 'shots'), { recursive: true });
  const PHASE = Number(process.env.HB_PHASE || 1);
  const T0 = Date.now(), rnd = (a, b) => a + R() * (b - a), rint = (a, b) => Math.round(rnd(a, b));
  const RES = { id: ID, role: ROLE, seed: SEED, phase: PHASE, steps: [], confusion: [], verdict: 'pass', notes: [], native_stub: false, simulated: false };
  const resFile = path.join(OUT, 'result.json');
  if (PHASE > 1) { try { const o = JSON.parse(fs.readFileSync(resFile, 'utf8')); Object.assign(RES, o, { phase: PHASE }); } catch (e) {} }
  const saveRes = () => { try { fs.writeFileSync(resFile, JSON.stringify(RES, null, 1)); } catch (e) {} };
  const note = m => { RES.notes.push(m); saveRes(); };
  let nativeDlg = 0, dlgReply = null, stepNo = RES.steps.length;

  /* ---------- 原生對話框 stub ---------- */
  for (const k of ['showMessageBox', 'showMessageBoxSync', 'showOpenDialog', 'showOpenDialogSync', 'showSaveDialog', 'showSaveDialogSync', 'showErrorBox']) {
    const sync = /Sync$/.test(k);
    c.dialog[k] = (...a) => { nativeDlg++; RES.native_stub = true; const opt = a.find(x => x && typeof x === 'object' && !x.webContents) || {};
      RES.dialogs = (RES.dialogs || []).concat([{ k, title: opt.title || opt.message || '', t: Date.now() - T0 }]).slice(-40);
      if (/Open/.test(k)) { const fp = dlgReply || process.env.HB_PROJ || ''; const r = { canceled: !fp, filePaths: fp ? [fp] : [] }; return sync ? r.filePaths : Promise.resolve(r); }
      if (/Save/.test(k)) { const r = { canceled: true, filePath: undefined }; return sync ? undefined : Promise.resolve(r); }
      if (k === 'showMessageBox') return Promise.resolve({ response: dlgReply != null && typeof dlgReply === 'number' ? dlgReply : (opt.defaultId || 0), checkboxChecked: false });
      if (k === 'showMessageBoxSync') return opt.defaultId || 0;
      return undefined; };
  }

  /* ---------- view 取用 ---------- */
  const VN = { boot: () => c.bootView, console: () => c.consoleView, preview: () => c.previewView, term: () => c.termView, mm: () => c.mmWin };
  const V = n => { const v = VN[n] && VN[n](); return v && v.webContents && !v.webContents.isDestroyed() ? v : null; };
  const WC = n => { const v = V(n); return v ? v.webContents : null; };
  const vSize = n => { const v = V(n); if (!v) return { w: 0, h: 0 }; if (n === 'mm') { const s = v.getContentSize(); return { w: s[0], h: s[1] }; } const b = v.getBounds(); return { w: b.width, h: b.height }; };
  const tmo = (pr, ms) => Promise.race([pr, new Promise(r => setTimeout(() => r({ __err: 'timeout' }), ms))]);   /* 頁面還在載入時 executeJavaScript 會等到載完（啟動期可達 20 秒）→ 一律設逾時，不讓偵測卡住 */
  const js = async (n, code, ms) => { const w = WC(n); if (!w) return { __err: 'no view ' + n }; try { return await tmo(w.executeJavaScript(code), ms || 4000); } catch (e) { return { __err: String(e).slice(0, 160) }; } };

  /* ---------- 人手滑鼠 ---------- */
  const POS = {};
  const speed = role => role === 'expert' ? 2500 : 400;
  async function ev(n, e) { const w = WC(n); if (!w) return false; try { w.sendInputEvent(e); } catch (x) { return false; } return true; }
  async function moveTo(n, x, y, o) {
    o = o || {}; const role = o.role || ROLE, w = WC(n); if (!w) return false; const sz = vSize(n);
    const cl = (v, m) => Math.max(1, Math.min(m - 2, v)); x = cl(x, sz.w); y = cl(y, sz.h);
    const p0 = POS[n] || { x: cl(x + rint(-160, 160), sz.w), y: cl(y + rint(60, 200), sz.h) };
    const dx = x - p0.x, dy = y - p0.y, dist = Math.hypot(dx, dy), dt = o.dt || 12;
    const N = Math.max(3, Math.round(dist / (speed(role) * dt / 1000)));
    const nx = dist ? -dy / dist : 0, ny = dist ? dx / dist : 0, amp = role === 'expert' ? dist * 0.01 : Math.min(40, dist * 0.08) * (R() < 0.5 ? -1 : 1), jit = role === 'expert' ? 0.5 : 3;
    for (let i = 1; i <= N; i++) {
      let t = i / N; if (role !== 'expert') t = t * t * (3 - 2 * t);
      const bx = p0.x + dx * t + nx * amp * Math.sin(Math.PI * t) + (i < N ? rnd(-jit, jit) : 0), by = p0.y + dy * t + ny * amp * Math.sin(Math.PI * t) + (i < N ? rnd(-jit, jit) : 0);
      if (!await ev(n, { type: 'mouseMove', x: Math.round(cl(bx, sz.w)), y: Math.round(cl(by, sz.h)) })) return false; await wait(dt + rint(0, 4));
    }
    POS[n] = { x, y }; return true;
  }
  const dwell = (role, kind) => wait(role === 'expert' ? rint(60, 150) : (kind === 'step' ? rint(600, 1500) : rint(700, 1200)));
  async function press(n, x, y, o) { o = o || {}; const b = o.button || 'left'; await ev(n, { type: 'mouseDown', x: Math.round(x), y: Math.round(y), button: b, clickCount: o.clickCount || 1 }); await wait(o.hold || rint(50, 110)); await ev(n, { type: 'mouseUp', x: Math.round(x), y: Math.round(y), button: b, clickCount: o.clickCount || 1 }); }
  async function click(n, x, y, o) {
    o = o || {}; const role = o.role || ROLE;
    if (o.miss) { const a = R() * Math.PI * 2, d = rnd(12, 20), mx = x + Math.cos(a) * d, my = y + Math.sin(a) * d; await moveTo(n, mx, my, { role }); await dwell(role); await press(n, mx, my); LAST.click = { t: Date.now(), n, miss: true, sig: null }; await wait(role === 'expert' ? 100 : rint(500, 900)); }
    await moveTo(n, x, y, { role }); if (!o.noDwell) await dwell(role); LAST.click = { t: Date.now(), n }; LAST.sigBefore = await domSig(); await press(n, x, y, o);
  }
  async function multiClick(n, x, y, times, gap) { await moveTo(n, x, y, { role: 'expert' }); LAST.click = { t: Date.now(), n }; LAST.sigBefore = await domSig(); for (let i = 1; i <= times; i++) { await ev(n, { type: 'mouseDown', x: Math.round(x), y: Math.round(y), button: 'left', clickCount: i }); await wait(rint(30, 60)); await ev(n, { type: 'mouseUp', x: Math.round(x), y: Math.round(y), button: 'left', clickCount: i }); await wait(gap || rint(60, 120)); } }
  async function rclick(n, x, y, o) { o = o || {}; await moveTo(n, x, y, o); if (!o.noDwell) await dwell(o.role || ROLE); LAST.click = { t: Date.now(), n }; LAST.sigBefore = await domSig(); await press(n, x, y, { button: 'right' }); }
  async function drag(n, x0, y0, x1, y1, o) {
    o = o || {}; await moveTo(n, x0, y0, o); await wait(o.role === 'expert' ? 40 : 250); await ev(n, { type: 'mouseDown', x: Math.round(x0), y: Math.round(y0), button: 'left', clickCount: 1 });
    const dist = Math.hypot(x1 - x0, y1 - y0), N = Math.max(6, Math.round(dist / (speed(o.role || ROLE) * 0.012)));
    for (let i = 1; i <= N; i++) { const t = i / N, x = x0 + (x1 - x0) * t, y = y0 + (y1 - y0) * t + rnd(-1, 1); await ev(n, { type: 'mouseMove', x: Math.round(x), y: Math.round(y), button: 'left', modifiers: ['leftButtonDown'] }); await wait(12); if (o.hold && i === o.holdAt) await wait(o.hold); }
    await ev(n, { type: 'mouseUp', x: Math.round(x1), y: Math.round(y1), button: 'left', clickCount: 1 }); POS[n] = { x: x1, y: y1 };
  }
  async function key(n, k, mods) { const w = WC(n); if (w) { try { w.focus(); } catch (e) {} } await ev(n, { type: 'keyDown', keyCode: k, modifiers: mods || [] }); if (k.length === 1) await ev(n, { type: 'char', keyCode: k, modifiers: mods || [] }); await wait(rint(30, 70)); await ev(n, { type: 'keyUp', keyCode: k, modifiers: mods || [] }); }

  /* ---------- 元素查找（只讀）---------- */
  const FIND_JS = (spec, all) => `(()=>{ const sp=${JSON.stringify(spec)}; const css=typeof sp==='string'?sp:(sp.css||'*'); const re=sp.text?new RegExp(sp.text,'i'):null; const out=[];
    for (const el of document.querySelectorAll(css)) { const cs=getComputedStyle(el); if (cs.display==='none'||cs.visibility==='hidden'||+cs.opacity<0.05) continue; const r=el.getBoundingClientRect(); if (r.width<4||r.height<4||r.right<0||r.bottom<0||r.left>innerWidth||r.top>innerHeight) continue;
      const tx=((el.textContent||'')+' '+(el.title||'')+' '+(el.getAttribute('aria-label')||'')).replace(/\\s+/g,' ').trim(); if (re&&!re.test(tx)) continue; if (sp.leaf&&el.children.length>0&&re) { let ok=false; for (const ch of el.children) if (re.test(ch.textContent||'')) ok=true; if (ok) continue; }
      out.push({ x:r.left, y:r.top, w:r.width, h:r.height, cx:r.left+r.width/2, cy:r.top+r.height/2, tx:tx.slice(0,40), tag:el.tagName.toLowerCase()+(el.id?'#'+el.id:'')+(typeof el.className==='string'&&el.className.trim()?'.'+el.className.trim().split(/\\s+/).slice(0,2).join('.'):'')}); if (!${all ? 'true' : 'false'}) break; }
    return ${all ? 'out' : 'out[0]||null'}; })()`;
  const find = (n, spec) => js(n, FIND_JS(spec, false));
  const findAll = (n, spec) => js(n, FIND_JS(spec, true));
  async function waitFor(fn, ms, every) { const t = Date.now(); while (Date.now() - t < (ms || 10000)) { try { const r = await fn(); if (r) return r; } catch (e) {} await wait(every || 200); } return null; }
  const waitFind = (n, spec, ms) => waitFor(async () => { const r = await find(n, spec); return r && !r.__err ? r : null; }, ms);
  async function hover(n, spec, ms, o) { const el = typeof spec === 'object' && spec.cx != null ? spec : await find(n, spec); if (!el || el.__err) return null; await moveTo(n, el.cx, el.cy, o); await wait(Math.max(700, ms || 800)); return el; }
  /* 離開：移到空白處（不是直接點別處） */
  async function leave(n, o) { const sz = vSize(n); await moveTo(n, sz.w * 0.5, Math.min(sz.h - 8, sz.h * 0.5), o); }
  /* 新手「找不到」：滑到錯的區域繞一圈再回來 */
  async function wander(n, o) { const sz = vSize(n), role = (o && o.role) || ROLE; for (const [fx, fy] of [[0.8, 0.7], [0.2, 0.85], [0.6, 0.35]]) { await moveTo(n, sz.w * fx, sz.h * fy, { role }); await wait(rint(300, 600)); } RES.wandered = (RES.wandered || 0) + 1; }

  /* ---------- 讀狀態 ---------- */
  const normP = p => String(p || '').replace(/\\/g, '/').replace(/\/+$/, '').toLowerCase();
  const rd = f => { try { return JSON.parse(fs.readFileSync(f, 'utf8')); } catch (e) { return null; } };
  const runState = () => c.PROJECT ? rd(path.join(c.PROJECT, 'run_state.json')) : null;
  const runLogs = () => { if (!c.PROJECT) return []; const d = path.join(c.PROJECT, 'run_logs'); try { return fs.readdirSync(d).map(f => { const st = fs.statSync(path.join(d, f)); return { f, size: st.size, mtime: st.mtimeMs }; }); } catch (e) { return []; } };
  const runLogTail = (f, n) => { try { return fs.readFileSync(path.join(c.PROJECT, 'run_logs', f), 'utf8').split('\n').slice(-(n || 15)).join('\n'); } catch (e) { return ''; } };
  const LOGD = path.join(c.HOME, 'logs'); const logBase = {};
  const logFiles = () => { try { return fs.readdirSync(LOGD).filter(f => /^app\.log$/i.test(f)).map(f => path.join(LOGD, f)); } catch (e) { return []; } };
  for (const f of logFiles()) { try { logBase[f] = fs.statSync(f).size; } catch (e) {} }
  const LOG_BAD = /uncaught|TypeError|ReferenceError|renderer gone|SyntaxError|UnicodeDecodeError|Traceback|open project failed|failed:/i;
  function logNew() { const out = []; for (const f of logFiles()) { let st; try { st = fs.statSync(f); } catch (e) { continue; } const from = logBase[f] || 0; if (st.size <= from) continue; let t = ''; try { const fd = fs.openSync(f, 'r'); const b = Buffer.alloc(Math.min(st.size - from, 400000)); fs.readSync(fd, b, 0, b.length, from); fs.closeSync(fd); t = b.toString('utf8'); } catch (e) {} for (const ln of t.split('\n')) if (LOG_BAD.test(ln)) out.push(path.basename(f) + ': ' + ln.slice(0, 200)); } return out; }
  function procs() {   /* 只列自己 Electron 底下的與 python／ffmpeg／mpv／llama */
    if (process.platform === 'darwin') { try { const t = cp.execFileSync('ps', ['-axo', 'pid=,ppid=,comm=,command='], { timeout: 20000, encoding: 'utf8', maxBuffer: 20e6 }); const all = t.split('\n').map(l => { const m = l.match(/^\s*(\d+)\s+(\d+)\s+(\S+)\s*(.*)$/); return m ? { ProcessId: +m[1], ParentProcessId: +m[2], Name: path.basename(m[3]), CommandLine: m[4] } : null; }).filter(Boolean);
      const kids = {}; for (const p of all) (kids[p.ParentProcessId] = kids[p.ParentProcessId] || []).push(p); const out = [], walk = (pid, d) => { for (const k of (kids[pid] || [])) { out.push({ pid: k.ProcessId, name: k.Name, cmd: String(k.CommandLine || '').slice(0, 120), depth: d }); walk(k.ProcessId, d + 1); } }; walk(process.pid, 0);
      return out.filter(p => /python|ffmpeg|mpv|llama/i.test(p.name)); } catch (e) { return [{ err: String(e).slice(0, 100) }]; } }   /* Mac：ps 子行程樹 */
    try { const j = cp.execFileSync('powershell.exe', ['-NoProfile', '-Command', '[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId,Name,CommandLine | ConvertTo-Json -Compress'], { timeout: 20000, encoding: 'utf8', maxBuffer: 20e6 });
      const all = [].concat(JSON.parse(j)); const kids = {}; for (const p of all) (kids[p.ParentProcessId] = kids[p.ParentProcessId] || []).push(p);
      const out = [], walk = (pid, d) => { for (const k of (kids[pid] || [])) { out.push({ pid: k.ProcessId, name: k.Name, cmd: String(k.CommandLine || '').slice(0, 120), depth: d }); walk(k.ProcessId, d + 1); } }; walk(process.pid, 0);
      return out.filter(p => /python|ffmpeg|mpv|llama/i.test(p.name)); } catch (e) { return [{ err: String(e).slice(0, 100) }]; }
  }

  /* ---------- 截圖 ---------- */
  const shotPS = path.join(OUT, 'shot.ps1');
  fs.writeFileSync(shotPS, `param($x,$y,$w,$h,$f)
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System.Runtime.InteropServices; public class D { [DllImport("user32.dll")] public static extern bool SetProcessDPIAware(); }
"@
[D]::SetProcessDPIAware() | Out-Null
$b = New-Object System.Drawing.Bitmap([int]$w,[int]$h); $g = [System.Drawing.Graphics]::FromImage($b)
$g.CopyFromScreen([int]$x,[int]$y,0,0,$b.Size); $b.Save($f,[System.Drawing.Imaging.ImageFormat]::Png); $g.Dispose(); $b.Dispose()
`, 'utf8');
  async function compShot(tag) {   /* 螢幕合成截圖（含 mpv 原生視窗）：視窗不可最小化 */
    try { const w = c.win; if (!w || w.isMinimized()) return ''; const cb = w.getContentBounds(); const r = process.platform === "darwin" ? cb : screen.dipToScreenRect(w, cb); const f = path.join(OUT, 'shots', String(stepNo).padStart(2, '0') + '_' + tag.replace(/[^\w-]/g, '_').slice(0, 24) + '_comp.png');
      if (process.platform === 'darwin') { cp.execFileSync('screencapture', ['-x', '-R', [r.x, r.y, r.width, r.height].join(','), f], { timeout: 20000 }); return fs.existsSync(f) ? f : ''; }   /* Mac：screencapture（含 mpv 原生視窗；點為單位） */
      cp.execFileSync('powershell.exe', ['-NoProfile', '-File', shotPS, String(r.x), String(r.y), String(r.width), String(r.height), f], { timeout: 20000 }); return f; } catch (e) { return ''; }
  }
  async function pageShots(tag) { const out = []; for (const n of ['boot', 'console', 'preview', 'mm']) { const w = WC(n); if (!w) continue; try { const f = path.join(OUT, 'shots', String(stepNo).padStart(2, '0') + '_' + tag.replace(/[^\w-]/g, '_').slice(0, 24) + '_' + n + '.png'); const im = await tmo(w.capturePage(), 5000); if (im && im.toPNG) { fs.writeFileSync(f, im.toPNG()); out.push(f); } } catch (e) {} } return out; }

  /* ---------- 困惑偵測 C1～C8 ---------- */
  const LAST = { click: null, sigBefore: null };
  const BOXES = {};   /* C3 用：目前各 view 的浮層基線 */
  async function domSig() {
    const parts = []; for (const n of ['boot', 'console', 'preview', 'mm']) { const w = WC(n); if (!w) { parts.push(n + ':-'); continue; } const s = await js(n, `(()=>{ const t=document.body?document.body.innerText:''; let h=0; for (let i=0;i<Math.min(t.length,3000);i++) h=(h*31+t.charCodeAt(i))|0; return document.querySelectorAll('*').length+':'+t.length+':'+h+':'+Array.from(document.querySelectorAll('[data-layer],[role=dialog],.toast')).filter(e=>e.getBoundingClientRect().width>0).length; })()`); parts.push(n + ':' + (s && s.__err ? 'x' : s)); }
    return parts.join('|') + '|dlg' + nativeDlg + '|' + (c.win ? c.win.getTitle() : '') + '|' + (c.PROJECT || '');
  }
  const SAMPLER = { toasts: {}, prog: false, progAt: [], on: true, bar: [] };
  const PROG_RE = /spin|progress|busy|loading|working|run/i;
  async function sample() {   /* 背景取樣：吐司存在時間（C5）、等待期間有沒有進度（C8） */
    for (const n of ['console', 'preview', 'boot', 'mm']) { if (!WC(n)) continue;
      const r = await js(n, `(()=>{ const o={t:[],p:0}; for (const e of document.querySelectorAll('[data-layer="L8"],.toast,#toast,[class*=toast]')) { const r=e.getBoundingClientRect(), cs=getComputedStyle(e); if (r.width>8&&r.height>8&&cs.visibility!=='hidden'&&cs.display!=='none'&&+cs.opacity>0.2) { const tx=(e.innerText||'').replace(/\\s+/g,' ').trim(); if (tx) o.t.push(tx.slice(0,60)); } }
        for (const e of document.querySelectorAll('[role=progressbar],[aria-busy=true],[class*=spin],[class*=progress],[class*=busy],[class*=loading]')) { const r=e.getBoundingClientRect(); if (r.width>2&&r.height>2) { o.p=1; break; } } return o; })()`);
      if (r && !r.__err) { const now = Date.now(); for (const tx of r.t) { const k = n + '|' + tx; const e = SAMPLER.toasts[k] || (SAMPLER.toasts[k] = { first: now, last: now, tx, n, done: false, step: stepNo }); e.last = now; e.done = false; if (r.p) { } }
        if (r.p) { SAMPLER.prog = true; SAMPLER.progAt.push(Date.now()); } }
    }
    if (c.win && /…|\.\.\./.test(c.win.getTitle())) { SAMPLER.prog = true; SAMPLER.progAt.push(Date.now()); }
    const now = Date.now(); for (const k of Object.keys(SAMPLER.toasts)) { const e = SAMPLER.toasts[k]; if (!e.done && now - e.last > 700) { e.done = true; e.dur = e.last - e.first; if (e.dur < 2500 && !e.flagged) { e.flagged = true; conf('C5', '吐司「' + e.tx.slice(0, 30) + '」只存在約 ' + Math.round(e.dur) + 'ms（<2500ms）', e.step); } } }
  }
  const samplerTimer = setInterval(() => { if (SAMPLER.on) sample().catch(() => {}); }, 220);
  function conf(code, msg, st) { const k = code + '|' + msg; if (RES.confusion.some(x => x.k === k)) return; RES.confusion.push({ k, code, step: st == null ? stepNo : st, msg }); saveRes(); }
  let cur = null;   /* 目前 step 紀錄 */
  async function detect(stp) {
    /* C2 看不完 */
    for (const n of ['boot', 'console', 'preview', 'mm']) { if (!WC(n)) continue;
      const r = await js(n, `(()=>{ const o=[]; for (const e of document.querySelectorAll('body *')) { if (/^(SCRIPT|STYLE|CANVAS|svg|path)$/i.test(e.tagName)||e.closest('.xterm,svg')) continue; const cs=getComputedStyle(e); if (cs.display==='none'||cs.visibility==='hidden') continue; if (e.clientWidth<4||e.clientHeight<4) continue; if (!(e.scrollWidth>e.clientWidth+1)) continue; if (cs.overflowX==='visible'||cs.overflowX==='auto'||cs.overflowX==='scroll') continue; const tx=(e.innerText||e.textContent||'').trim(); if (!tx||tx.length<2) continue; if (e.title||e.closest('[title]')||e.getAttribute('aria-label')) continue; const r=e.getBoundingClientRect(); if (r.right<0||r.left>innerWidth||r.bottom<0||r.top>innerHeight) continue; o.push((e.tagName.toLowerCase()+(e.id?'#'+e.id:'')+'.'+String(e.className).split(' ')[0])+'「'+tx.replace(/\\s+/g,' ').slice(0,18)+'」'+Math.round(e.scrollWidth)+'>'+Math.round(e.clientWidth)); if (o.length>=4) break; } return o; })()`);
      if (Array.isArray(r)) for (const m of r) conf('C2', n + ' 文字被截斷且無 title：' + m, stepNo); }
    /* C4 術語 */
    for (const n of ['boot', 'console', 'preview', 'mm']) { if (!WC(n)) continue;
      const r = await js(n, `(()=>{ const t=document.body?document.body.innerText:''; const m=t.match(${TERMS.toString().replace(/\/i$/, '/gi')}); if (!m) return null; const i=t.search(${TERMS.toString()}); return { w:m[0], c:t.slice(Math.max(0,i-14),i+22).replace(/\\s+/g,' ') }; })()`);
      if (r && !r.__err) conf('C4', n + ' 畫面出現內部詞「' + r.w + '」：…' + r.c + '…', stepNo); }
    /* C6 兩個主角／對話框疊對話框 */
    let pri = 0, dlgs = 0, priTx = [];
    for (const n of ['boot', 'console', 'preview', 'mm']) { if (!WC(n)) continue;
      const r = await js(n, `(()=>{ let p=[],d=0; for (const e of document.querySelectorAll('button')) { const r=e.getBoundingClientRect(),cs=getComputedStyle(e); if (r.width<8||r.height<8||cs.display==='none'||cs.visibility==='hidden'||e.disabled) continue; if (/(^|\\s)(pri|primary|main|cta)(\\s|$)/.test(String(e.className))) p.push((e.textContent||'').trim().slice(0,10)); }
        for (const e of document.querySelectorAll('[role=dialog],[role=alertdialog]')) { const r=e.getBoundingClientRect(); if (r.width>40&&r.height>40&&getComputedStyle(e).display!=='none'&&!e.hidden) d++; } return { p, d }; })()`);
      if (r && !r.__err) { pri += r.p.length; priTx = priTx.concat(r.p); dlgs += r.d; } }
    if (WC('mm') && WC('console')) dlgs += 1;
    if (pri >= 2) conf('C6', '同畫面有 ' + pri + ' 顆主要樣式按鈕：' + priTx.join('／'), stepNo);
    if (dlgs >= 2) conf('C6', '對話框疊對話框（' + dlgs + ' 個）', stepNo);
    /* C3 被蓋住：浮層 vs 監視器／AI 欄 */
    for (const n of ['console', 'preview']) { const v = V(n); if (!v) continue;
      const r = await js(n, `(()=>{ const RE=/pop|menu|tip|modal|dlg|dialog|toast|card|drop|ctx|sheet|overlay|ask|float|prj/i; const o=[]; for (const e of document.querySelectorAll('body *')) { const cs=getComputedStyle(e),p=cs.position; if (p!=='fixed'&&p!=='absolute') continue; if (cs.display==='none'||cs.visibility==='hidden'||+cs.opacity<0.05) continue; const r=e.getBoundingClientRect(); if (r.width<40||r.height<20||r.width*r.height>=0.85*innerWidth*innerHeight) continue; const z=parseInt(cs.zIndex); const nm=String(e.className)+' '+e.id; if (!(p==='fixed'||z>=5||RE.test(nm))) continue; if (e.closest('.xterm')) continue; o.push({ d:e.tagName.toLowerCase()+(e.id?'#'+e.id:'')+'.'+String(e.className).split(' ')[0], x:r.left,y:r.top,w:r.width,h:r.height,layer:(e.closest('[data-layer]')||{dataset:{}}).dataset.layer||'' }); } return o; })()`);
      if (!Array.isArray(r)) continue; const vb = v.getBounds(); const mr = c.monRect(); const mon = mr && mr.w > 0 && !c.monHidden() && c.previewOn() && !c.popOn() ? (() => { const pb = c.previewView.getBounds(); return { x: pb.x + mr.x, y: pb.y + mr.y, w: mr.w, h: mr.h }; })() : null;
      const tv = c.termView && c.termView.getVisible && c.termView.getVisible() ? c.termView.getBounds() : null;
      for (const f of r) { const wr = { x: vb.x + f.x, y: vb.y + f.y, w: f.w, h: f.h }; const ix = b => { const ox = Math.min(wr.x + wr.w, b.x + b.w) - Math.max(wr.x, b.x), oy = Math.min(wr.y + wr.h, b.y + b.h) - Math.max(wr.y, b.y); return ox > 0 && oy > 0 ? Math.round(ox * oy) : 0; };
        if (mon && n === 'console') { const px = ix(mon); if (px > 60) conf('C3', '頂列浮層 ' + f.d + '（' + (f.layer || '未標層') + '）與監視器重疊 ' + px + 'px²', stepNo); }
        if (tv) { const px = ix({ x: tv.x, y: tv.y, w: tv.width, h: tv.height }); if (px > 60) conf('C3', n + ' 浮層 ' + f.d + ' 與 AI 欄重疊 ' + px + 'px²', stepNo); } } }
    /* C8 等太久沒說明 */
    if ((stp.waitedApp || 0) > 3000) { const had = SAMPLER.progAt.some(t => t >= stp.t0 && t <= stp.t0 + stp.ms); if (!had) conf('C8', '步驟「' + stp.action.slice(0, 30) + '」等 App 等了 ' + Math.round(stp.waitedApp / 1000) + ' 秒，期間畫面沒有進度／轉圈／標題文字', stepNo); }
  }

  /* ---------- step(n, action, expect, judgeFn) ---------- */
  async function step(n, action, expect, judgeFn, o) {
    o = o || {}; stepNo = RES.steps.length + 1; const stp = { n: n || stepNo, action, expect, pass: null, evidence: '', ms: 0, shots: [], t0: Date.now(), waited: 0 };
    cur = stp; LAST.click = null; LAST.sigBefore = null; const wasToasts = Object.keys(SAMPLER.toasts).length;
    try {
      const act = typeof o.run === 'function' ? o.run : null; if (act) { const t = Date.now(); const r = await act(stp); stp.waited = Date.now() - t - (stp.activeMs || 0); if (r != null) stp.evidence = typeof r === 'string' ? r : JSON.stringify(r).slice(0, 300); }
      /* C1 沒反應：點擊後 1000ms 內 DOM／標題／對話框都沒變 */
      if (LAST.click && LAST.sigBefore != null && !o.noC1) { const dl = Date.now() + 1000; let changed = false; while (Date.now() < dl) { const s = await domSig(); if (s !== LAST.sigBefore) { changed = true; break; } await wait(150); } if (!changed) conf('C1', '點擊（' + LAST.click.n + (LAST.click.miss ? '，誤點' : '') + '）後 1000ms 內畫面沒有任何變化：' + action.slice(0, 30), stepNo); }
      stp.ms = Date.now() - stp.t0;
      await wait(o.settle != null ? o.settle : 400);
      let j = true; if (typeof judgeFn === 'function') { const r = await judgeFn(stp); if (r && typeof r === 'object') { j = r.pass === null ? null : r.pass !== false; if (r.evidence) stp.evidence += (stp.evidence ? '｜' : '') + String(r.evidence).slice(0, 400); } else j = r !== false; }
      stp.pass = j === null ? null : !!j;
    } catch (e) { stp.pass = false; stp.evidence += (stp.evidence ? '｜' : '') + 'driver_exception: ' + String((e && e.stack) || e).slice(0, 300); }
    stp.shots = await pageShots(o.tag || ('s' + stepNo)); const cs = await compShot(o.tag || ('s' + stepNo)); if (cs) stp.shots.push(cs);
    try { await detect(stp); } catch (e) { stp.evidence += '｜detect_err ' + String(e).slice(0, 80); }
    stp.confusion = RES.confusion.filter(x => x.step === stepNo).map(x => x.code + ':' + x.msg.slice(0, 60));
    if (stp.pass === false && !o.soft) RES.verdict = 'fail'; delete stp.t0; RES.steps.push(stp); saveRes(); return stp;
  }

  const H = { c, RES, R, rnd, rint, ROLE, SEED, OUT, PHASE, T0, wait, js, V, WC, vSize, moveTo, click, multiClick, rclick, drag, key, hover, leave, wander, find, findAll, waitFor, waitFind, step, note, press, ev, dwell,
    runState, runLogs, runLogTail, logNew, procs, compShot, pageShots, normP, rd, sample: SAMPLER, conf, domSig,
    setDlgReply: v => { dlgReply = v; }, nativeCount: () => nativeDlg, POS,
    block: m => { RES.verdict = 'blocked'; note('blocked: ' + m); },
    uptime: () => Math.round(process.uptime() * 10) / 10,
    obs: m => { RES.observations = RES.observations || []; if (!RES.observations.includes(m)) { RES.observations.push(m); saveRes(); } },
    waitApp: async (fn, ms, every) => { const t = Date.now(); const r = await waitFor(fn, ms, every); if (cur) cur.waitedApp = (cur.waitedApp || 0) + Date.now() - t; return r; } };

  /* ---------- 執行 ---------- */
  try {
    const fn = exports.paths[ID]; if (!fn) { RES.verdict = 'blocked'; note('沒有這條路徑：' + ID); } else { await fn(H); }
    RES.log_errors = logNew().slice(0, 20);
    const stillKids = procs(); RES.procs_end = stillKids;
    const fails = RES.steps.filter(s => s.pass === false); if (RES.verdict === 'pass' && fails.length) RES.verdict = 'fail';
  } catch (e) { RES.verdict = 'blocked'; note('driver crash: ' + String((e && e.stack) || e).slice(0, 400)); }
  SAMPLER.on = false; clearInterval(samplerTimer); saveRes();
  if (process.env.HB_HOLD) await wait(Number(process.env.HB_HOLD) * 1000);   /* 除錯用：結束後多留一會兒 */
  RES.done = true; saveRes();
  if (!process.env.HB_NOQUIT) setTimeout(() => c.quit(), 800);
};

/* ---- 探路用：傾倒目前畫面結構（開發驅動時用，不是正式路徑）---- */
exports.paths.PX = async function PX(H) {
  const { wait, js, waitFor, find } = H; await waitFor(() => H.V('boot'), 40000, 100); await wait(1500);
  const dump = async (tag) => { const o = {}; for (const n of ['boot', 'console', 'preview', 'mm']) if (H.V(n)) o[n] = await js(n, `(()=>{ const r=[]; for (const e of document.querySelectorAll('button,[role=button],a,input,select,[data-layer]')) { const b=e.getBoundingClientRect(); if (b.width<4||b.height<4) continue; r.push((e.tagName.toLowerCase()+(e.id?'#'+e.id:'')+'.'+String(e.className).split(' ').slice(0,2).join('.'))+' ['+Math.round(b.left)+','+Math.round(b.top)+','+Math.round(b.width)+'x'+Math.round(b.height)+'] '+((e.innerText||e.title||e.getAttribute('aria-label')||'')+'').replace(/\s+/g,' ').slice(0,30)); } return { t: document.title, n: r.length, r: r.slice(0,90), txt: (document.body.innerText||'').slice(0,400) }; })()`); require('fs').writeFileSync(require('path').join(H.OUT, 'dump_' + tag + '.json'), JSON.stringify(o, null, 1)); };
  await dump('1boot');
  const talk = await find('boot', { css: '.card', text: '訪談' }); await H.click('boot', talk.cx, talk.cy, {});
  await waitFor(() => H.c.PROJECT && H.V('preview'), 40000, 200); await wait(4000); await dump('2editor');
  const pb = await find('console', { css: 'button.prjb' }); if (pb) { await H.click('console', pb.cx, pb.cy, {}); await wait(1200); await dump('3panel'); }
};

/* =====================================================================
   P01｜新手｜第一次開 App → 從資料夾建立專案 → 看到素材
   全新 HOME（不跳過啟動框）；原生選資料夾 stub 回夾具複本（native_stub）。
   ===================================================================== */
exports.paths.P01 = async function P01(H) {
  const { c, wait, js, find, findAll, waitFor, waitFind, moveTo, click, hover, leave, wander, step, rint, RES } = H;
  const PROJ = process.env.HB_PROJ, M = RES.metrics = RES.metrics || {};
  const binCount = async () => { const r = await js('preview', "document.querySelectorAll('#paneBin .it[data-path]').length"); return typeof r === 'number' ? r : -1; };
  const bootAlive = () => !!H.V('boot');

  await step(1, '全新 HOME 啟動（不跳過啟動畫面），停 3 秒看首頁', '看得到「要進入哪個介面？」與兩張卡（訪談／影片剪輯），一眼知道要選一個', async s => {
    const cards = await findAll('boot', { css: '.card' }); const ttl = await js('boot', 'document.getElementById("ttl")&&document.getElementById("ttl").textContent'); const hint = await js('boot', 'document.getElementById("hint")&&document.getElementById("hint").textContent');
    return { pass: Array.isArray(cards) && cards.length === 2 && /哪個介面/.test(ttl), evidence: '標題「' + ttl + '」卡片 ' + (Array.isArray(cards) ? cards.length : '?') + ' 張；提示「' + String(hint).slice(0, 40) + '」；App 啟動到啟動框可見 ' + M.boot_visible_s + 's' };
  }, { tag: 'boot_look', run: async s => { const ok = await waitFor(() => H.V('boot'), 60000, 100); M.boot_visible_s = H.uptime(); if (!ok) return; await waitFor(() => find('boot', { css: '.card' }), 10000, 100); await wait(3000); } });

  if (!bootAlive()) { H.note('啟動框在新手看完 3 秒後已自動進入（倒數 5 秒）'); H.obs('啟動框 5 秒倒數：新手停 3 秒看畫面、還沒動手就被自動帶進預設版面（影片剪輯），啟動框消失；這支測試的訪談素材因此是在「影片剪輯」版面下開的'); }

  await step(2, '滑過兩張大卡各停 800ms，再誤點旁邊空白一次', '滑過去倒數暫停、卡片有高亮；點空白什麼都不會發生（不會誤進入）', async s => {
    if (!bootAlive() && !s.hint) return { pass: null, evidence: '略過（啟動框已被倒數自動關掉）' };
    return { pass: bootAlive(), evidence: '誤點空白後啟動框仍在：' + bootAlive() + '；提示文字「' + String(s.hint || '').slice(0, 40) + '」' };
  }, { tag: 'boot_hover', noC1: true, run: async s => {
    if (!bootAlive()) return 'skip: 啟動框已不在';
    const cards = await findAll('boot', { css: '.card' }); if (!Array.isArray(cards) || cards.length < 2) return;
    for (const k of cards) { if (!bootAlive()) break; await hover('boot', k, 800); s.hint = await js('boot', 'document.getElementById("hint")&&document.getElementById("hint").textContent'); }
    if (bootAlive()) { const k = cards[0]; await wander('boot'); await click('boot', k.x - 60, k.y + k.h + 40, {}); }
  } }, );

  await step(3, '選「訪談」那張卡（素材是訪談）', '點下去就進入編輯器，有說「進入中」', async s => {
    const gone = !bootAlive(); return { pass: gone || !!c.PROJECT, evidence: '啟動框已關：' + gone + '；目前專案 ' + (c.PROJECT || '(尚無)') + '；點卡後提示「' + String(s.hintAfter || '').slice(0, 30) + '」' };
  }, { tag: 'boot_pick', run: async s => { if (!bootAlive()) return 'skip'; const k = await find('boot', { css: '.card', text: '訪談' }); if (!k) return; await click('boot', k.cx, k.cy, {}); await wait(150); const h2 = await js('boot', 'document.getElementById("hint")&&document.getElementById("hint").textContent'); s.hintAfter = typeof h2 === 'string' ? h2 : ''; } });

  await step(4, '等編輯器出現，停 2 秒看', '進到空白專案的編輯畫面，不是白畫面或卡住', async s => {
    const ok = !!c.PROJECT && !!H.V('preview'); return { pass: ok, evidence: '空白專案 ' + c.PROJECT + '；點卡到可操作 ' + M.editor_ready_s + 's；版面 ' + c.LAYOUT };
  }, { tag: 'editor_blank', run: async s => { const t = Date.now(); await H.waitApp(async () => c.PROJECT && H.V('preview') && await find('console', { css: 'button.prjb' }), 60000, 200); M.editor_ready_s = Math.round((Date.now() - t) / 100) / 10; M.blank_project = c.PROJECT; await wait(2000); } });

  await step(5, '滑過頂列每個大按鈕各停 800ms，找「開資料夾」入口（先滑到錯的地方繞一圈）', '頂列的按鈕都有說明；新手不用讀手冊就能猜到「專案」鈕是開檔案的地方', async s => {
    return { pass: true, evidence: '滑過：' + (s.seen || []).join('、') };
  }, { tag: 'topbar_hover', run: async s => {
    s.seen = []; await wander('preview');
    const btns = await findAll('console', { css: 'button.btn,button.ibtn' }); const top = (Array.isArray(btns) ? btns : []).filter(b => b.y < 40 && b.w >= 36).slice(0, 5);
    for (const b of top) { await hover('console', b, 800); s.seen.push(b.tx.slice(0, 12)); }
  } });

  await step(6, '點「專案」鈕（第一下偏 12～20px 點到旁邊，再修正）', '打開專案面板，看得到「開啟素材或專案資料夾…」', async s => {
    const ent = await find('console', { css: 'button.btn', text: '開啟素材或專案資料夾' });
    if (!ent) H.conf('C7', '點了專案鈕仍看不到「從資料夾建立專案」入口（試 ' + s.tries + ' 次）', 6); else H.conf('C7', '「從資料夾建立專案」藏在「專案」面板裡，要先點頂列最左邊小鈕才看得到（共 ' + s.tries + ' 步）', 6);
    return { pass: !!ent, evidence: '入口可見：' + !!ent + '；試 ' + s.tries + ' 次' };
  }, { tag: 'proj_panel', run: async s => { const pb = await find('console', { css: 'button.prjb' }); s.tries = 1; await click('console', pb.cx, pb.cy, { miss: true }); await wait(900); if (!await find('console', { css: 'button.btn', text: '開啟素材或專案資料夾' })) { s.tries++; await click('console', pb.cx, pb.cy, {}); await wait(900); } } });

  await step(7, '滑過「開啟素材或專案資料夾…」停 800ms 後點下去；原生選資料夾 stub 回夾具複本', '馬上有說「正在讀素材」之類的回應；選完專案打開', async s => {
    const same = H.normP(c.PROJECT) === H.normP(PROJ); return { pass: same, evidence: '目前專案 ' + c.PROJECT + '；要的 ' + PROJ + '；原生對話框 ' + H.nativeCount() + ' 次（stub）；切換耗時 ' + M.open_s + 's；標題「' + c.win.getTitle() + '」' };
  }, { tag: 'pick_folder', run: async s => {
    const ent = await find('console', { css: 'button.btn', text: '開啟素材或專案資料夾' }); if (!ent) return 'no entry'; await hover('console', ent, 800); const t = Date.now(); await click('console', ent.cx, ent.cy, { noDwell: true });
    await H.waitApp(() => H.normP(c.PROJECT) === H.normP(PROJ), 60000, 200); M.open_s = Math.round((Date.now() - t) / 100) / 10; await H.waitApp(async () => (await binCount()) > 0, 20000, 300); } });

  await step(8, '等掃描完，進到剪輯畫面後停 2 秒', '素材庫出現素材，監視器有畫面或有清楚的「還沒有片段」說明；不是黑塊蓋住文字', async s => {
    const n = await binCount(); const pj = H.rd(require('path').join(PROJ, 'project.json')); const mon = c.monRect(), hid = c.monHidden(); const rs = H.runState(); const rsum = rs && rs.steps ? Object.entries(rs.steps).map(([k, v]) => k + ':' + (v && (v.state || v.status))).join(',') : JSON.stringify(rs || {}).slice(0, 120); const top = await js('console', "(document.querySelector('.top')||document.body).innerText.replace(/\\s+/g,' ').slice(0,120)"); if (/重新計算|分析流程/.test(top + ' ' + (await js('preview', "(document.getElementById('taskChip')||{}).innerText||''")))) H.obs('開啟專案後沒按任何分析鈕，頂列就出現「重新計算：贅字移除（6／8）」且持續轉動（run_state：' + rsum.slice(0, 80) + '）；新手會以為是自己按錯了什麼');
    M.bin_items = n; return { pass: n >= 1 && !!pj, evidence: '素材庫項目 ' + n + '；project.json ' + (pj ? '在' : '不在') + '；監視器矩形 ' + (mon ? Math.round(mon.w) + 'x' + Math.round(mon.h) : '無') + ' 隱藏=' + hid + '；run_state ' + rsum.slice(0, 100) + '；啟動到此 ' + H.uptime() + 's' };
  }, { tag: 'editor_loaded', run: async s => { await wait(2000); } });

  RES.procs_after = H.procs(); M.total_s = H.uptime();
};

/* =====================================================================
   hbB 區（hb1124-b 分支新增；只新增，不改上面既有）：P04／P05／P06／P07／P10／P12 的共用小工具與路徑
   ===================================================================== */
const HB = {};
/* 把測試視窗放到螢幕 3（最左、2560 寬）左上，避開 hba 的視窗（hba 在最右螢幕）；拍合成前呼叫 front() 帶到最前面 */
HB.place = function (H) { try { const { screen } = require('electron'); const ds = screen.getAllDisplays().sort((a, b) => a.bounds.x - b.bounds.x); const d = ds[0]; H.c.win.setPosition(d.workArea.x + 20, d.workArea.y + 20); H.RES.placed = { display: d.id, x: d.workArea.x + 20, y: d.workArea.y + 20, of: ds.length }; } catch (e) { H.note('place fail ' + e); } };
HB.front = function (H) { try { const w = H.c.win; w.moveTop(); w.show(); w.focus(); } catch (e) {} };
HB.setSize = async function (H, w, h) { try { H.c.win.setContentSize(w, h); } catch (e) {} await H.wait(900); const cb = H.c.win.getContentBounds(); return { w: cb.width, h: cb.height }; };
/* 傾倒目前畫面結構（探路用） */
HB.dump = async function (H, tag) { const o = {}; for (const n of ['console', 'preview', 'term']) if (H.V(n)) o[n] = await H.js(n, `(()=>{ const r=[]; for (const e of document.querySelectorAll('button,[role=button],[role=tab],a,input,select,[data-layer],[data-path],.it,[class*=handle],[class*=split],[class*=grip],[class*=resiz]')) { const b=e.getBoundingClientRect(); const cs=getComputedStyle(e); if (b.width<4||b.height<4||cs.display==='none'||cs.visibility==='hidden') continue; r.push((e.tagName.toLowerCase()+(e.id?'#'+e.id:'')+'.'+String(e.className).split(' ').slice(0,2).join('.'))+' ['+Math.round(b.left)+','+Math.round(b.top)+','+Math.round(b.width)+'x'+Math.round(b.height)+'] cur='+cs.cursor+' '+((e.getAttribute('aria-label')||e.title||e.innerText||'')+'').replace(/\s+/g,' ').slice(0,36)); } return { t: document.title, n: r.length, r: r.slice(0,260) }; })()`, 8000); require('fs').writeFileSync(require('path').join(H.OUT, 'dump_' + tag + '.json'), JSON.stringify(o, null, 1)); };
HB.HANDLES_JS = `(()=>{ const o=[]; for (const el of document.querySelectorAll('body *')) { const cs=getComputedStyle(el); if (!/^(col-resize|row-resize|ew-resize|ns-resize)$/.test(cs.cursor)) continue; if (cs.display==='none'||cs.visibility==='hidden') continue; const r=el.getBoundingClientRect(); if (!(Math.min(r.width,r.height)<=16&&Math.max(r.width,r.height)>=30)) continue; if (r.right<0||r.bottom<0||r.left>innerWidth||r.top>innerHeight) continue; o.push({ d:(el.tagName.toLowerCase()+(el.id?'#'+el.id:'')+'.'+String(el.className).split(' ')[0]).slice(0,40), ax:r.width<r.height?'x':'y', x:r.left, y:r.top, w:r.width, h:r.height, cx:r.left+r.width/2, cy:r.top+r.height/2 }); } return o; })()`;
exports.paths.PXB = async function PXB(H) {
  HB.place(H); await H.waitFor(() => H.c.PROJECT && H.V('preview'), 60000, 200); await H.wait(6000); HB.front(H);
  await HB.dump(H, 'a_' + H.c.LAYOUT); for (const n of ['console', 'preview', 'term']) if (H.V(n)) H.note(n + ' handles ' + JSON.stringify(await H.js(n, HB.HANDLES_JS)) + ' bounds ' + JSON.stringify(H.V(n).getBounds ? H.V(n).getBounds() : '')); H.note('monRect ' + JSON.stringify(H.c.monRect()) + ' vlOn ' + H.c.vlOn + ' ' + (typeof H.c.vlOn === 'function' ? H.c.vlOn() : '') + ' TOP_H ' + H.c.TOP_H()); const f = await HB.setSize(H, 1280, 800); H.note('size ' + JSON.stringify(f)); await H.wait(1200); await HB.dump(H, 'b_small'); await H.compShot('x');
};

/* ---- hbB 共用：浮層／提示掃描與重疊量測 ---- */
HB.TIPS_JS = `(()=>{ const o=[]; for (const e of document.querySelectorAll('.rb-hc,.tl-instip,.rtip,.qm-t,.rtl .tip,[role=tooltip],[data-layer=tooltip],.tip,.tooltip,[class*=tooltip]')) { const cs=getComputedStyle(e); if (cs.display==='none'||cs.visibility==='hidden'||+cs.opacity<0.05||e.hidden) continue; const r=e.getBoundingClientRect(); if (r.width<8||r.height<8) continue; const tx=(e.innerText||e.textContent||'').replace(/\\s+/g,' ').trim(); if (!tx) continue; o.push({ d:(e.tagName.toLowerCase()+'.'+String(e.className).split(' ')[0]).slice(0,30), layer:e.dataset.layer||(e.closest('[data-layer]')||{dataset:{}}).dataset.layer||'', tx:tx.slice(0,160), x:r.left, y:r.top, w:r.width, h:r.height }); } return o; })()`;
HB.tipScan = async (H, n) => { const r = await H.js(n, HB.TIPS_JS); return Array.isArray(r) ? r : []; };
HB.winRects = H => {   /* 視窗座標：監視器、AI 欄；preview view 與 console view 的位移 */
  const c = H.c, o = { mon: null, ai: null, pv: { x: 0, y: 0 }, cv: { x: 0, y: 0 } };
  try { const pb = c.previewView.getBounds(); o.pv = { x: pb.x, y: pb.y }; const mr = c.monRect(); if (mr && mr.w > 0 && !c.monHidden() && c.previewOn() && !c.popOn()) o.mon = { x: pb.x + mr.x, y: pb.y + mr.y, w: mr.w, h: mr.h }; } catch (e) {}
  try { if (c.termView && c.termView.getVisible && c.termView.getVisible()) { const tb = c.termView.getBounds(); if (tb.width > 8) o.ai = { x: tb.x, y: tb.y, w: tb.width, h: tb.height }; } } catch (e) {}
  try { const cb = c.consoleView.getBounds(); o.cv = { x: cb.x, y: cb.y }; } catch (e) {}
  return o;
};
HB.ov = (H, n, f) => {   /* f：該 view 頁面座標的矩形 → 與監視器／AI 欄／視窗外 的重疊 px² */
  const W = HB.winRects(H), off = n === 'console' ? W.cv : (n === 'term' ? (W.ai ? { x: W.ai.x, y: W.ai.y } : { x: 0, y: 0 }) : W.pv), r = { x: f.x + off.x, y: f.y + off.y, w: f.w, h: f.h };
  const ix = b => { if (!b) return 0; const ox = Math.min(r.x + r.w, b.x + b.w) - Math.max(r.x, b.x), oy = Math.min(r.y + r.h, b.y + b.h) - Math.max(r.y, b.y); return ox > 0 && oy > 0 ? Math.round(ox * oy) : 0; };
  let out = 0; try { const cb = H.c.win.getContentBounds(); out = Math.round(Math.max(0, r.w * r.h - Math.max(0, Math.min(r.x + r.w, cb.width) - Math.max(r.x, 0)) * Math.max(0, Math.min(r.y + r.h, cb.height) - Math.max(r.y, 0)))); } catch (e) {}
  return { mon: ix(W.mon), ai: n === 'term' ? 0 : ix(W.ai), out };
};
/* 滑到元素上停 ms、掃提示、量重疊；回傳紀錄 */
HB.hoverEval = async function (H, n, el, label, ms) {
  await H.moveTo(n, el.cx, el.cy); await H.wait(ms || 900);
  const tips = await HB.tipScan(H, n), rec = { label, el: String(el.tx || '').slice(0, 24), tips: [] };
  for (const t of tips) { const o = HB.ov(H, n, t); rec.tips.push({ d: t.d, layer: t.layer, tx: t.tx.slice(0, 70), mon: o.mon, ai: o.ai, out: o.out }); if (o.mon > 60) H.conf('C3', '「' + label + '」的提示 ' + t.d + ' 與監視器重疊 ' + o.mon + 'px²'); if (o.ai > 60) H.conf('C3', '「' + label + '」的提示 ' + t.d + ' 與 AI 欄重疊 ' + o.ai + 'px²'); if (o.out > 60) H.conf('C3', '「' + label + '」的提示 ' + t.d + ' 超出視窗 ' + o.out + 'px²'); if (TERMS.test(t.tx)) H.conf('C4', '提示「' + t.tx.slice(0, 30) + '」含內部詞'); if (t.tx.length < 3) H.conf('C2', '提示幾乎是空的「' + t.tx + '」'); }
  return rec;
};
HB.neutral = async function (H, n) {   /* 離開：移到不會觸發任何提示的空白處 */
  const sz = H.vSize(n); let x = sz.w * 0.5, y = n === 'console' ? sz.h - 6 : 14; if (n === 'preview') { const m = H.c.monRect(); if (m && m.w > 0) { x = m.x + m.w / 2; y = Math.max(8, m.y - 10); } }
  await H.moveTo(n, x, y);
};
HB.attrAt = async function (H, n, cx, cy) {   /* 讀中心點在 (cx,cy) 的按鈕的 title／aria／可見文字（不用 elementFromPoint，播控列上面有透明層） */
  return H.js(n, `(()=>{ let best=null,bd=1e9; for (const b of document.querySelectorAll('button,[role=button],[role=tab],.r-ri,.savest')) { const r=b.getBoundingClientRect(); if (r.width<4) continue; const d=Math.hypot(r.left+r.width/2-${cx}, r.top+r.height/2-${cy}); if (d<bd) { bd=d; best=b; } } if (!best||bd>4) return null; return { t:best.getAttribute('title')||best.dataset.tipText||'', a:best.getAttribute('aria-label')||'', v:(best.innerText||'').replace(/\s+/g,' ').trim() }; })()`);
};
HB.kindOf = (tips, a) => tips.length ? 'custom' : (a && (a.t || a.a) ? 'native' : (a && a.v && a.v.length >= 2 ? 'label' : 'none'));
HB.residual = async function (H, n, base) {   /* 滑走後 450ms 還有沒有提示 */
  await H.wait(450); const t = await HB.tipScan(H, n); const bs = new Set((base || []).map(x => x.tx)); return t.filter(x => !bs.has(x.tx));
};

/* =====================================================================
   P04｜新手｜滑過素材看 AI 資訊卡與各種提示（短片版面）
   ===================================================================== */
exports.paths.P04 = async function P04(H) {
  const { c, wait, js, find, findAll, moveTo, waitFor, step, RES } = H; HB.place(H);
  await waitFor(() => c.PROJECT && H.V('preview'), 60000, 200); await waitFor(async () => { const a = await findAll('preview', { css: '.rb-c,.rb-l' }); return Array.isArray(a) && a.length; }, 45000, 300); await wait(4000); HB.front(H);
  const M = RES.metrics = RES.metrics || {}; M.layout = c.LAYOUT; M.hover = []; M.icons = [];
  const baseTips = await HB.tipScan(H, 'preview');
  const binItems = async () => { const a = await findAll('preview', { css: '.rb-c,.rb-l' }); return Array.isArray(a) ? a : []; };
  const hoverBin = async (max, tag) => { const its = (await binItems()).slice(0, max); const out = [];
    for (const it of its) { const r = await HB.hoverEval(H, 'preview', it, tag + '·素材 ' + it.tx.slice(0, 14), 900); if (!out.length) { HB.front(H); r.shot = await H.compShot('card_' + tag); } out.push(r); M.hover.push(r); await HB.neutral(H, 'preview'); const res = await HB.residual(H, 'preview', baseTips); if (res.length) { r.residual = res.map(x => x.d + ':' + x.tx.slice(0, 30)); H.obs('滑走後仍殘留提示：' + r.label + ' → ' + r.residual.join('／')); } }
    return out; };
  const reopenBin = async s => { if ((await binItems()).length) return; const b = await find('preview', { css: '.r-ri', text: '^素材' }); s.reopen = true; H.conf('C7', '開 AI 欄／縮小視窗後素材庫面板自動收起，素材滑不到；新手要自己想到按左欄「素材」才回來', null); if (b) { await H.click('preview', b.cx, b.cy, {}); await wait(1200); } };
  const cardOk = rs => rs.filter(r => r.tips.some(t => /rb-hc/.test(t.d))).length;

  await step(1, '慢速依序滑過素材庫前 6 個素材（每個停 900ms）', '每個素材滑過都出現白話資訊卡；滑走就消失；沒分析過的要說「還沒分析」', async s => {
    const rs = s.rs, withCard = cardOk(rs), empties = rs.filter(r => !r.tips.length).length, resid = rs.filter(r => r.residual).length;
    return { pass: rs.length > 0 && withCard === rs.length && resid === 0, evidence: '素材 ' + rs.length + ' 個、有資訊卡 ' + withCard + '、沒出卡 ' + empties + '、滑走殘留 ' + resid + '；卡片文字：' + rs.map(r => (r.tips[0] ? r.tips[0].tx.slice(0, 40) : '(無)')).slice(0, 3).join(' ／ ') };
  }, { tag: 'bin_hover', noC1: true, run: async s => { s.rs = await hoverBin(6, '橫式'); } });

  await step(2, '從資訊卡斜向移到監視器上再移回素材', '卡片不會卡住不消失、不會擋住下一個素材的卡', async s => {
    return { pass: !s.stuck && !s.nextMiss, evidence: '到監視器後卡片殘留：' + !!s.stuck + '；回到第二個素材時有出卡：' + !s.nextMiss };
  }, { tag: 'diag', noC1: true, run: async s => {
    const its = await binItems(); if (its.length < 2) { s.stuck = false; s.nextMiss = true; return; }
    await moveTo('preview', its[0].cx, its[0].cy); await wait(900); const m = c.monRect();
    if (m && m.w > 0) { await moveTo('preview', m.x + m.w * 0.5, m.y + m.h * 0.5, {}); await wait(700); const t = await HB.tipScan(H, 'preview'); s.stuck = t.some(x => /rb-hc/.test(x.d)); await moveTo('preview', its[1].cx, its[1].cy); await wait(900); const t2 = await HB.tipScan(H, 'preview'); s.nextMiss = !t2.some(x => /rb-hc/.test(x.d)); }
  } });

  await step(3, '滑過工具列／播控列／左欄每顆 icon 各停 800ms', '每顆 icon 都有說明（自訂提示或至少有 title）；說明不被監視器壓住', async s => {
    const none = M.icons.filter(i => i.kind === 'none').map(i => i.label), custom = M.icons.filter(i => i.kind === 'custom').length, nat = M.icons.filter(i => i.kind === 'native').length;
    if (none.length) H.conf('C7', '這些 icon 滑過沒有任何說明（連 title 都沒有）：' + none.slice(0, 8).join('、'), 3);
    return { pass: none.length === 0, evidence: 'icon ' + M.icons.length + ' 顆：自訂提示 ' + custom + '、只有原生 title ' + nat + '（OS 提示無法截到）、完全沒說明 ' + none.length + (none.length ? '（' + none.slice(0, 8).join('、') + '）' : '') };
  }, { tag: 'icons', noC1: true, run: async s => {
    const q = 'button,[role=button],[role=tab],.rb-ib,.r-ri'; const all = await findAll('preview', { css: q }); const list = (Array.isArray(all) ? all : []).filter(b => b.w <= 80 && b.h <= 60 && !/rb-star|rb-plus/.test(b.tag)).slice(0, 40);
    for (const b of list) { const attr = await HB.attrAt(H, 'preview', b.cx, b.cy);
      const r = await HB.hoverEval(H, 'preview', b, 'icon ' + b.tx.slice(0, 14), 800); const kind = HB.kindOf(r.tips, attr);
      M.icons.push({ label: b.tx.slice(0, 14), kind, tip: r.tips[0] ? r.tips[0].tx.slice(0, 40) : '' }); await HB.neutral(H, 'preview'); }
  } });

  await step(4, '滑過頂列（console）每顆按鈕與小問號各停 800ms', '頂列每顆都有說明，且不被監視器壓住', async s => {
    const none = s.items.filter(i => i.kind === 'none').map(i => i.label); if (none.length) H.conf('C7', '頂列這些按鈕滑過沒有說明：' + none.join('、'), 4);
    return { pass: none.length === 0, evidence: '頂列 ' + s.items.length + ' 顆：自訂提示 ' + s.items.filter(i => i.kind === 'custom').length + '、只有原生 title ' + s.items.filter(i => i.kind === 'native').length + '、沒說明 ' + none.length };
  }, { tag: 'topbar', noC1: true, run: async s => {
    s.items = []; const all = await findAll('console', { css: 'button,.savest,[role=button]' }); const list = (Array.isArray(all) ? all : []).filter(b => b.y < 40 && b.w < 260 && b.h < 40).slice(0, 18);
    for (const b of list) { const attr = await HB.attrAt(H, 'console', b.cx, b.cy); const r = await HB.hoverEval(H, 'console', b, '頂列 ' + b.tx.slice(0, 14), 800); const kind = HB.kindOf(r.tips, attr); s.items.push({ label: b.tx.slice(0, 14), kind }); await HB.neutral(H, 'console'); }
  } });

  await step(5, '打開 AI 欄，再做一次素材滑過', '資訊卡不被 AI 欄壓住、不超出素材庫', async s => {
    const rs = s.rs || [], bad = rs.filter(r => r.tips.some(t => t.ai > 60 || t.mon > 60 || t.out > 60)).length; return { pass: rs.length > 0 && bad === 0 && cardOk(rs) === rs.length, evidence: 'AI 欄 ' + (HB.winRects(H).ai ? '開（寬 ' + Math.round(HB.winRects(H).ai.w) + '）' : '沒開成') + '；素材 ' + rs.length + '、出卡 ' + cardOk(rs) + '、有壓到 ' + bad };
  }, { tag: 'ai_open', noC1: true, run: async s => { const b = await find('preview', { css: '#sideOpenBtn' }); if (b) { await H.click('preview', b.cx, b.cy, {}); await wait(1500); } else H.obs('找不到「展開 AI 欄」鈕'); await reopenBin(s); s.rs = await hoverBin(3, 'AI 欄開'); } });

  await step(6, '視窗縮成 1280×800 再做一次素材滑過', '縮小後資訊卡仍白話、不蓋到監視器／AI 欄', async s => {
    const rs = s.rs || [], bad = rs.filter(r => r.tips.some(t => t.ai > 60 || t.mon > 60 || t.out > 60)).length; return { pass: rs.length > 0 && bad === 0 && cardOk(rs) === rs.length, evidence: '視窗 ' + JSON.stringify(s.sz) + '；素材 ' + rs.length + '、出卡 ' + cardOk(rs) + '、有壓到 ' + bad };
  }, { tag: 'small', noC1: true, run: async s => { s.sz = await HB.setSize(H, 1280, 800); await wait(1500); HB.front(H); await reopenBin(s); s.rs = await hoverBin(3, '1280×800'); } });
};
// ==== END P04 ====

/* =====================================================================
   P06｜熟手｜拖分隔線到極限再拉回（-Layout talk | reel-std | reel-vert 各跑一次）
   ===================================================================== */
HB.PANELS_JS = `(()=>{ const out=[]; const ds=e=>(e.tagName.toLowerCase()+(e.id?'#'+e.id:'')+'.'+String(e.className).split(' ')[0]).slice(0,40); const add=(e,depth)=>{ for (const c of e.children) { const cs=getComputedStyle(c); if (/^(SCRIPT|STYLE)$/.test(c.tagName)||/r-vsp|r-aislot|tx-split|r-msg/.test(String(c.className))||cs.display==='none'||cs.visibility==='hidden'||cs.position==='fixed'||cs.position==='absolute') continue; const r=c.getBoundingClientRect(); if (r.width*r.height<6000) continue; out.push({ n:ds(c), x:r.left, y:r.top, w:r.width, h:r.height, el:c, depth }); if (depth<1&&r.width*r.height>60000) add(c,depth+1); } }; add(document.body,0);
  const bad=[]; for (let i=0;i<out.length;i++) for (let j=i+1;j<out.length;j++) { const a=out[i],b=out[j]; if (a.el.contains(b.el)||b.el.contains(a.el)) continue; const ox=Math.min(a.x+a.w,b.x+b.w)-Math.max(a.x,b.x), oy=Math.min(a.y+a.h,b.y+b.h)-Math.max(a.y,b.y); if (ox>3&&oy>3) bad.push(a.n+'×'+b.n+' '+Math.round(ox*oy)+'px²'); }
  const m=window.__monRect||null; return { n:out.length, names:out.map(a=>a.n), bad:bad.slice(0,5), minW:Math.round(Math.min(...out.map(a=>a.w))), minH:Math.round(Math.min(...out.map(a=>a.h))), rects:out.map(a=>[a.n,Math.round(a.x),Math.round(a.y),Math.round(a.w),Math.round(a.h)]), mon:m?{ x:m.left, y:m.top, w:m.right-m.left, h:m.bottom-m.top }:null, vw:innerWidth, vh:innerHeight, sw:document.documentElement.scrollWidth }; })()`;
HB.dragSeq = async function (H, n, x0, y0, pts) {
  await H.moveTo(n, x0, y0, { role: 'expert' }); await H.wait(90); await H.ev(n, { type: 'mouseDown', x: Math.round(x0), y: Math.round(y0), button: 'left', clickCount: 1 }); let px = x0, py = y0;
  for (const p of pts) { const sz = H.vSize(n); const tx = p.out ? p.x : Math.max(2, Math.min(sz.w - 2, p.x)), ty = p.out ? p.y : Math.max(2, Math.min(sz.h - 2, p.y)), dist = Math.hypot(tx - px, ty - py), N = Math.max(4, Math.round(dist / (2500 * 0.012)));
    for (let i = 1; i <= N; i++) { await H.ev(n, { type: 'mouseMove', x: Math.round(px + (tx - px) * i / N), y: Math.round(py + (ty - py) * i / N + H.rnd(-1, 1)), button: 'left', modifiers: ['leftButtonDown'] }); await H.wait(12); }
    px = tx; py = ty; if (p.hold) await H.wait(p.hold); if (p.esc) { await H.ev(n, { type: 'keyDown', keyCode: 'Escape' }); await H.wait(40); await H.ev(n, { type: 'keyUp', keyCode: 'Escape' }); await H.wait(80); } }
  await H.ev(n, { type: 'mouseUp', x: Math.round(px), y: Math.round(py), button: 'left', clickCount: 1 }); H.POS[n] = { x: px, y: py };
};
HB.measure = async function (H, base) {
  const c = H.c, o = { handles: {}, issues: [] }; const pv = await H.js('preview', HB.PANELS_JS, 6000); const ph = await H.js('preview', HB.HANDLES_JS, 4000);
  o.p = pv && !pv.__err ? { n: pv.n, bad: pv.bad, minW: pv.minW, minH: pv.minH, mon: pv.mon, sw: pv.sw, vw: pv.vw, vh: pv.vh, rects: pv.rects } : null;
  o.h = Array.isArray(ph) ? ph.map(x => ({ d: x.d, ax: x.ax, cx: Math.round(x.cx), cy: Math.round(x.cy), w: Math.round(x.w), h: Math.round(x.h) })) : [];
  try { const tb = c.termView && c.termView.getVisible && c.termView.getVisible() ? c.termView.getBounds() : null, pb = c.previewView.getBounds(), cb = c.win.getContentBounds(); o.tv = tb ? { x: tb.x, w: tb.width } : null; o.pb = { x: pb.x, w: pb.width, h: pb.height }; o.cb = { w: cb.width, h: cb.height };
    if (tb && !c.vlOn() && tb.x < pb.x + pb.width - 3 && tb.width > 8) o.issues.push('AI 欄與主畫面互相疊住 ' + Math.round(pb.x + pb.width - tb.x) + 'px'); if (tb && (tb.x + tb.width > cb.width + 2)) o.issues.push('AI 欄超出視窗右緣'); if (pb.width < 200) o.issues.push('主畫面被壓到只剩 ' + pb.width + 'px'); } catch (e) {}
  if (!o.p) o.issues.push('讀不到面板（頁面無回應）'); else { if (o.p.bad.length) o.issues.push('面板互疊：' + o.p.bad.join('；')); if (base && base.p && base.p.rects) { const bm = {}; for (const q of base.p.rects) bm[q[0]] = q; for (const q of o.p.rects) { const b0 = bm[q[0]]; if (b0 && ((q[3] < 40 && b0[3] >= 80) || (q[4] < 40 && b0[4] >= 80))) o.issues.push('面板被壓太小 ' + q[0] + ' ' + q[3] + '×' + q[4]); } } else if (o.p.minW < 40 || o.p.minH < 40) o.issues.push('面板被壓太小 ' + o.p.minW + '×' + o.p.minH); if (base && base.p && o.p.n < base.p.n) o.issues.push('面板消失（' + base.p.n + '→' + o.p.n + '）'); if (o.p.sw > o.p.vw + 6) o.issues.push('出現橫向捲動 ' + o.p.sw + '>' + o.p.vw);
    const mr = c.monRect(); if (o.p.mon && mr && mr.w > 0 && !c.monHidden()) { const d = Math.max(Math.abs(o.p.mon.x - mr.x), Math.abs(o.p.mon.y - mr.y), Math.abs(o.p.mon.w - mr.w), Math.abs(o.p.mon.h - mr.h)); o.monDiff = Math.round(d); if (d > 6) o.issues.push('監視器框與頁面差 ' + Math.round(d) + 'px'); } }
  if (base && base.h && o.h.length < base.h.length) o.issues.push('把手消失（' + base.h.length + '→' + o.h.length + '）');
  return o;
};
exports.paths.P06 = async function P06(H) {
  const { c, wait, js, step, RES, find } = H; HB.place(H);
  await H.waitFor(() => c.PROJECT && H.V('preview'), 60000, 200); await wait(6000); HB.front(H);
  const M = RES.metrics = RES.metrics || {}; M.layout = c.LAYOUT + '/' + (c.vlOn() ? 'vert' : 'std'); M.runs = [];
  const b = await find('preview', { css: '#sideOpenBtn' }); if (b) { await H.click('preview', b.cx, b.cy, {}); await wait(1500); }
  const base = await HB.measure(H); M.base = { h: base.h, p: base.p && { n: base.p.n, minW: base.p.minW, minH: base.p.minH }, tv: base.tv, pb: base.pb }; HB.front(H);
  const targets = base.h.map(h => ({ v: 'preview', d: h.d, ax: h.ax })); if (base.tv) targets.push({ v: 'term', d: '#edge', ax: 'x' });
  if (!targets.length) { H.block('這個版面找不到任何分隔線把手（preview／term 都沒有 col-resize／row-resize 細條）'); return; }
  H.note('把手：' + targets.map(t => t.v + ':' + t.d + '(' + t.ax + ')').join('、'));
  const curH = async t => { if (t.v === 'term') { const tb = c.termView.getBounds(); return { cx: 3, cy: 120, w: 6, h: tb.height, ax: 'x' }; } const l = await js('preview', HB.HANDLES_JS, 4000); return Array.isArray(l) ? l.find(x => x.d === t.d) : null; };
  const lim = (t, min) => { const sz = H.vSize(t.v); return t.ax === 'x' ? { x: min ? 2 : sz.w - 2 } : { y: min ? 2 : sz.h - 2 }; };
  const pt = (t, h, min) => { const l = lim(t, min); return t.ax === 'x' ? { x: l.x, y: h.cy } : { x: h.cx, y: l.y }; };
  const rec = async (t, op, extra) => { await wait(450); const m = await HB.measure(H, base); const r = { t: t.v + ':' + t.d, op, issues: m.issues, monDiff: m.monDiff, h: m.h.filter(x => x.d === t.d).map(x => [x.cx, x.cy])[0], tv: m.tv, pb: m.pb && [m.pb.x, m.pb.w], pmin: m.p && [m.p.minW, m.p.minH] }; if (extra) Object.assign(r, extra); M.runs.push(r); return { m, r }; };
  const MAXV = 5; let ti = 0;
  for (const t of targets) {
    if (t.v === 'term') { await step(null, 'AI 欄邊緣把手（term:#edge）：拖到最小再拖到最大', '寬度會跟著變、不壓壞主畫面', async s => ({ pass: s.moved ? true : null, evidence: '拖 AI 欄邊緣前後寬度 ' + s.w0 + '→' + s.w1 + '→' + s.w2 + (s.moved ? '（有動）' : '：完全沒動＝無法用 sendInputEvent 驗（診斷 PXT：pointerdown 到了、但 screenX 恆為 0、後續 pointermove／pointerup 沒到把手；App 用 screenX 算位移）→ 標 untestable（驅動限制），不算 App 失敗。直式版面的 rVsAi 分隔線同樣改 AI 欄寬，已另外驗過') + '；版面不變量：' + (s.iss.join('／') || 'OK') }) , { tag: 'term_edge', noC1: true, run: async s => { s.w0 = c.termView.getBounds().width; let h = await curH(t); await HB.dragSeq(H, 'term', 3, 120, [{ x: H.vSize('term').w - 2, y: 120 }]); await wait(500); s.w1 = c.termView.getBounds().width; await HB.dragSeq(H, 'term', 3, 120, [{ x: 2, y: 120 }]); await wait(500); s.w2 = c.termView.getBounds().width; s.moved = s.w0 !== s.w1 || s.w1 !== s.w2; const m = await HB.measure(H, base); s.iss = m.issues; RES.simulated = true; } }); continue; }
    ti++; const h0 = await curH(t); if (!h0) { await step(null, '找不到把手 ' + t.d, '把手存在', async () => ({ pass: false, evidence: '把手 ' + t.d + ' 不見了' }), { tag: 'h' + ti }); continue; } const origin = { cx: h0.cx, cy: h0.cy };
    await step(null, '把手 ' + t.v + ':' + t.d + '：快拖到最小→放；再拖到最大→放', '面板不消失、不互疊、拖到底有擋住；監視器跟著框走', async s => {
      const bad = s.recs.filter(r => r.issues.length); return { pass: bad.length === 0, evidence: s.recs.map(r => r.op + ' → ' + (r.issues.length ? '✗' + r.issues.join('／') : '✓') + (r.pmin ? ' 最小面板 ' + r.pmin.join('×') : '') + (r.monDiff != null ? ' 監視器差 ' + r.monDiff : '') + (r.pb ? ' 主畫面寬 ' + r.pb[1] : '') + (r.tv ? ' AI 欄寬 ' + r.tv.w : '')).join('；') };
    }, { tag: 'min_max' + ti, noC1: true, run: async s => { s.recs = [];
      let h = await curH(t); await HB.dragSeq(H, t.v, h.cx, h.cy, [pt(t, h, true)]); let o = await rec(t, '快拖到最小'); s.recs.push(o.r); HB.front(H); s.minShot = await H.compShot('min' + ti);
      h = await curH(t) || h; await HB.dragSeq(H, t.v, h.cx, h.cy, [pt(t, h, false)]); o = await rec(t, '再拖到最大'); s.recs.push(o.r); HB.front(H); s.maxShot = await H.compShot('max' + ti); RES.shots_extra = (RES.shots_extra || []).concat([s.minShot, s.maxShot]); } });
    await step(null, '把手 ' + t.d + '：不放手甩（最小→最大→最小）→放；來回 5 次每次 150ms', '連續甩動不會壞版面、不卡拖曳', async s => {
      const bad = s.recs.filter(r => r.issues.length); return { pass: bad.length === 0, evidence: s.recs.map(r => r.op + ' → ' + (r.issues.length ? '✗' + r.issues.join('／') : '✓')).join('；') };
    }, { tag: 'fling' + ti, noC1: true, run: async s => { s.recs = [];
      let h = await curH(t); await HB.dragSeq(H, t.v, h.cx, h.cy, [pt(t, h, true), pt(t, h, false), { ...pt(t, h, true), hold: 0 }]); let o = await rec(t, '不放手甩一圈後放'); s.recs.push(o.r);
      h = await curH(t) || h; const pts = []; for (let i = 0; i < MAXV; i++) { pts.push({ ...pt(t, h, i % 2 === 0), hold: 150 }); pts.push({ ...pt(t, h, i % 2 !== 0), hold: 150 }); } await HB.dragSeq(H, t.v, h.cx, h.cy, pts); o = await rec(t, '來回 5 次後放'); s.recs.push(o.r); } });
    await step(null, '把手 ' + t.d + '：拖曳中按 Esc；再拖到視窗外放手並檢查有沒有卡在拖曳中', 'Esc 不弄壞；放手在視窗外之後再移動滑鼠，面板不會跟著動', async s => {
      const bad = s.recs.filter(r => r.issues.length || r.stuck); return { pass: bad.length === 0, evidence: s.recs.map(r => r.op + ' → ' + (r.issues.length ? '✗' + r.issues.join('／') : '✓') + (r.stuck ? ' ✗放手後滑鼠移動，面板還跟著動' : '')).join('；') + '（out-of-view 事件可能被 sendInputEvent 丟掉，結果為 simulated）' };
    }, { tag: 'esc_out' + ti, noC1: true, run: async s => { s.recs = []; RES.simulated = true;
      let h = await curH(t); const mid = t.ax === 'x' ? { x: H.vSize(t.v).w * 0.5, y: h.cy } : { x: h.cx, y: H.vSize(t.v).h * 0.5 }; await HB.dragSeq(H, t.v, h.cx, h.cy, [{ ...mid, esc: true }, pt(t, h, false)]); let o = await rec(t, '拖曳中按 Esc 後放'); s.recs.push(o.r);
      h = await curH(t) || h; const before = await curH(t); await HB.dragSeq(H, t.v, h.cx, h.cy, [pt(t, h, true), { x: t.ax === 'x' ? -40 : h.cx, y: t.ax === 'x' ? h.cy : -40, out: true }]);
      o = await rec(t, '拖到窗外放手'); const a1 = await curH(t); const sz = H.vSize(t.v); await H.moveTo(t.v, Math.min(sz.w - 5, (a1 ? a1.cx : 100) + 160), Math.min(sz.h - 5, (a1 ? a1.cy : 100) + 120), { role: 'expert' }); await wait(500); const a2 = await curH(t);
      if (a1 && a2 && Math.hypot(a1.cx - a2.cx, a1.cy - a2.cy) > 6) { o.r.stuck = true; } s.recs.push(o.r); await H.ev(t.v, { type: 'mouseUp', x: Math.round(sz.w * 0.5), y: Math.round(sz.h * 0.5), button: 'left', clickCount: 1 }); } });
    await step(null, '把手 ' + t.d + '：拉回原位', '回到一開始的位置（誤差 ≤6px），畫面跟一開始一樣', async s => {
      const rr = s.r, err = s.err; return { pass: err <= 6 && rr.issues.length === 0, evidence: '回原位誤差 ' + Math.round(err) + 'px；' + (rr.issues.join('／') || '版面不變量 OK') + (t.v === 'term' ? '（AI 欄邊緣把手在 term view 內，往左拉要用視窗外座標，sendInputEvent 可能丟掉→simulated）' : '') };
    }, { tag: 'back' + ti, noC1: true, run: async s => { let h = await curH(t);
      if (t.v === 'term') { const w0 = base.tv.w, w1 = c.termView.getBounds().width, dx = w0 - w1; RES.simulated = true; await HB.dragSeq(H, 'term', 3, 120, [dx > 0 ? { x: 3 - dx, y: 120, out: true } : { x: 3 - dx, y: 120 }]); const o = await rec(t, '拉回原位'); s.r = o.r; s.err = Math.abs(c.termView.getBounds().width - w0); }
      else { await HB.dragSeq(H, t.v, h.cx, h.cy, [{ x: origin.cx, y: origin.cy }]); const o = await rec(t, '拉回原位'); s.r = o.r; const h2 = await curH(t); s.err = h2 ? Math.hypot(h2.cx - origin.cx, h2.cy - origin.cy) : 1e9; } } });
  }
  RES.procs_after = H.procs();
};
/* 診斷：AI 欄邊緣把手 pointer 事件有沒有到、screenX 長什麼樣（只量測，不改 App） */
exports.paths.PXT = async function PXT(H) {
  const { c, wait, js, find } = H; HB.place(H); await H.waitFor(() => c.PROJECT && H.V('preview'), 60000, 200); await wait(6000); HB.front(H);
  const b = await find('preview', { css: '#sideOpenBtn' }); if (b) { await H.click('preview', b.cx, b.cy, {}); await wait(1500); }
  await js('term', `(()=>{ window.__hb=[]; const e=document.getElementById('edge'); for (const t of ['pointerdown','pointermove','pointerup','lostpointercapture','mousedown']) e.addEventListener(t, ev=>{ if (window.__hb.length<60) window.__hb.push([t, Math.round(ev.clientX), Math.round(ev.screenX), Math.round(innerWidth)]); }, true); return 1; })()`);
  const w0 = c.termView.getBounds().width; await HB.dragSeq(H, 'term', 3, 120, [{ x: 300, y: 120 }, { x: 560, y: 120 }]); await wait(600); const w1 = c.termView.getBounds().width;
  const log = await js('term', 'JSON.stringify(window.__hb)'); H.note('term edge 診斷：寬 ' + w0 + '→' + w1 + '；事件 ' + log);
  const w2a = c.termView.getBounds().width; await H.moveTo('term', 3, 200, { role: 'expert' }); await wait(200); await H.press('term', 3, 200); await wait(300); const w2 = c.termView.getBounds().width; H.note('term edge 單擊後寬 ' + w2a + '→' + w2 + '；事件 ' + await js('term', 'JSON.stringify(window.__hb.slice(-6))'));
};
// ==== END P06 ====

/* =====================================================================
   P07｜熟手｜切 IG 預覽＋版面切換＋AI 欄開收（短片專案、時間軸 3 段）
   ===================================================================== */
HB.combo = async function (H, n, k, mods) { const w = H.WC(n); if (w) { try { w.focus(); } catch (e) {} } await H.ev(n, { type: 'keyDown', keyCode: k, modifiers: mods || [] }); await H.wait(60); await H.ev(n, { type: 'keyUp', keyCode: k, modifiers: mods || [] }); };
HB.bmp = f => { const { nativeImage } = require('electron'); const im = nativeImage.createFromPath(f); const sz = im.getSize(); return { w: sz.width, h: sz.height, b: im.toBitmap() }; };
HB.diffBox = (A, B, r) => { let x0 = 1e9, y0 = 1e9, x1 = -1, y1 = -1; const W = A.w; for (let y = Math.max(0, r.y); y < Math.min(A.h, r.y + r.h); y++) for (let x = Math.max(0, r.x); x < Math.min(W, r.x + r.w); x++) { const i = (y * W + x) * 4; const d = Math.abs(A.b[i] - B.b[i]) + Math.abs(A.b[i + 1] - B.b[i + 1]) + Math.abs(A.b[i + 2] - B.b[i + 2]); if (d > 40) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; } } return x1 < 0 ? null : { x: x0, y: y0, w: x1 - x0 + 1, h: y1 - y0 + 1 }; };
HB.contentBox = (A, r) => { const W = A.w, i0 = ((r.y + 2) * W + r.x + 2) * 4, bg = [A.b[i0], A.b[i0 + 1], A.b[i0 + 2]]; const cols = new Uint32Array(r.w), rows = new Uint32Array(r.h);
  for (let y = 0; y < r.h; y++) for (let x = 0; x < r.w; x++) { const i = ((r.y + y) * W + r.x + x) * 4; if (Math.abs(A.b[i] - bg[0]) + Math.abs(A.b[i + 1] - bg[1]) + Math.abs(A.b[i + 2] - bg[2]) > 30) { cols[x]++; rows[y]++; } }
  let x0 = -1, x1 = -1, y0 = -1, y1 = -1; for (let x = 0; x < r.w; x++) if (cols[x] >= 12) { if (x0 < 0) x0 = x; x1 = x; } for (let y = 0; y < r.h; y++) if (rows[y] >= 12) { if (y0 < 0) y0 = y; y1 = y; }
  return x0 < 0 ? null : { x: r.x + x0, y: r.y + y0, w: x1 - x0 + 1, h: y1 - y0 + 1 }; };
HB.IG_JS = `(()=>{ const q=s=>document.querySelector(s); const rc=e=>{ if(!e) return null; const r=e.getBoundingClientRect(); return { x:r.left, y:r.top, w:r.width, h:r.height }; }; const sim=q('.rm-sim'), svg=q('.rm-simsvg'), stage=q('.rm-stage'); const m=window.__monRect;
  const svgOn=!!svg&&!svg.hidden&&svg.getBoundingClientRect().width>2; const play=q('.rm-play'); let playOk=null; if (play) { const r=play.getBoundingClientRect(); const e=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2); playOk=!!e&&(e===play||play.contains(e)); }
  const T=window.ReelTimeline; let n=-1; try { n=T.layout().length; } catch(e){} const tr=q('.rm-tr'); const mt=(document.body.innerText.match(/(整支預覽|素材預覽).{0,24}/)||[''])[0]; let st=null; try { const x=window.ReelMonitor._state(); st={ mode:x.mode, live:x.live }; } catch(e){} return { monTitle:mt, st, simOn: !!sim&&sim.classList.contains('on'), plat: sim?sim.dataset.plat||'':'', simBtn: rc(sim), svgOn, svg: svgOn?rc(svg):null, stage: rc(stage), mon: m&&m.right>m.left?{ x:m.left, y:m.top, w:m.right-m.left, h:m.bottom-m.top }:null, playOk, clips:n, bar: rc(tr), body:document.body.className.slice(0,60), vw:innerWidth, vh:innerHeight }; })()`;
exports.paths.P07 = async function P07(H) {
  const { c, wait, js, find, findAll, step, RES, click, multiClick, key } = H; HB.place(H);
  if (await H.waitApp(() => H.V('boot'), 20000, 100)) { const k = await find('boot', { css: '.card', text: '影片剪輯' }); if (k) await click('boot', k.cx, k.cy, {}); }   /* U2 後啟動框不自動進入：真點「影片剪輯」 */
  await H.waitFor(() => c.PROJECT && H.V('preview'), 60000, 200); await H.waitFor(async () => { const a = await findAll('preview', { css: '.rb-c,.rb-l' }); return Array.isArray(a) && a.length >= 3; }, 45000, 300); await wait(4000); HB.front(H);
  const M = RES.metrics = RES.metrics || {}; M.ig = [];
  const ig = async () => { const r = await js('preview', HB.IG_JS, 5000); return r && !r.__err ? r : null; };
  const edgeDiff = (a, b) => a && b ? Math.round(Math.max(Math.abs(a.x - b.x), Math.abs(a.y - b.y), Math.abs((a.x + a.w) - (b.x + b.w)), Math.abs((a.y + a.h) - (b.y + b.h)))) : null;
  const judgeIg = async (label, needOn, ov, storyOnly) => { await wait(700); const s = await ig(); if (!s) return { pass: false, evidence: label + '：讀不到頁面' }; const rec = { label, monTitle: s.monTitle, st: s.st, simOn: s.simOn, plat: s.plat, playOk: s.playOk, clips: s.clips, body: s.body, stage: s.stage, mon: s.mon }; M.ig.push(rec);
    const probs = []; if (needOn != null && s.simOn !== needOn) probs.push('IG 預覽鈕狀態＝' + (s.simOn ? '開' : '關') + '，預期' + (needOn ? '開' : '關')); if (s.playOk === false) probs.push('播控列「播放」鈕被蓋住點不到'); if (storyOnly && s.st && s.st.mode !== 'story') probs.push('監視器自己從「整支預覽」跳成「' + (s.monTitle || '素材預覽') + '」（mode=' + s.st.mode + '）'); let ovTx = '';
    if (ov && s.simOn) { const o = await ovCheck(label, s); rec.ov = o; if (o.err) ovTx = '｜疊加層量測：' + o.err; else { ovTx = '｜疊加層 ' + o.ov.w + '×' + o.ov.h + '，影片區 ' + o.ct.w + '×' + o.ct.h + '，四邊差(左上右下) ' + o.gap.join('/') + 'px，溢出 ' + o.spill + 'px'; if (o.spill > 4) probs.push('IG 疊加層超出影片畫面 ' + o.spill + 'px（>4）'); if (Math.max(...o.gap.map(Math.abs)) > 4) probs.push('IG 疊加層與影片畫面四邊差 ' + Math.max(...o.gap.map(Math.abs)) + 'px（>4）'); } }
    return { pass: probs.length === 0, evidence: label + '：監視器「' + (s.monTitle || '?') + '」' + JSON.stringify(s.st) + '、預覽 ' + (s.simOn ? '開(' + (s.plat || '?') + ')' : '關') + '、播放鈕可點 ' + s.playOk + '、時間軸片段 ' + s.clips + ovTx + (probs.length ? '｜✗ ' + probs.join('／') : '') }; };
  /* 疊加層貼合量測：暫停、拍「開」與「關」兩張螢幕合成圖，差異區塊＝疊加層範圍；影片區＝關的那張裡與背景不同的範圍 */
  const ovCheck = async (label, s, tries) => { tries = tries || 0; try { const sg = s.stage || s.mon; if (!sg) return { err: '讀不到監視器框' }; const pb = c.previewView.getBounds(); const cb = c.win.getContentBounds(); const tag = label.replace(/[^\w一-鿿]/g, '').slice(0, 8);
      HB.front(H); await wait(300); const fOn = await H.compShot('ovon_' + H.RES.steps.length + tag); if (!fOn) return { err: '截圖失敗' }; for (let q = 0; q < 3; q++) { await clickSim(1); await wait(700); const sx = await ig(); if (sx && !sx.simOn) break; } await wait(500); HB.front(H); const fOff = await H.compShot('ovoff_' + H.RES.steps.length + tag); await clickSim(1); await wait(900); const s2 = await ig(); if (!s2 || !s2.simOn) { await ensureSim(true); }
      const A = HB.bmp(fOn), B = HB.bmp(fOff), k = A.w / cb.width, r = { x: Math.round((pb.x + sg.x) * k), y: Math.round((pb.y + sg.y) * k), w: Math.round(sg.w * k), h: Math.round(sg.h * k) };
      const ovb = HB.diffBox(A, B, r); let ct = s.mon ? { x: Math.round((pb.x + s.mon.x) * k), y: Math.round((pb.y + s.mon.y) * k), w: Math.round(s.mon.w * k), h: Math.round(s.mon.h * k), ref: 'mon' } : HB.contentBox(B, r); if (!ovb) { if (tries < 1) { await wait(800); return ovCheck(label, await ig() || s, tries + 1); } return { err: '開／關兩張圖沒有差異（疊加層沒畫出來？，重試 1 次仍同）', fOn, fOff }; } if (!ct) return { err: '找不到影片區（畫面全黑？）', fOn, fOff };
      const d = v => Math.round(v / k * 10) / 10, gap = [d(ovb.x - ct.x), d(ovb.y - ct.y), d((ct.x + ct.w) - (ovb.x + ovb.w)), d((ct.y + ct.h) - (ovb.y + ovb.h))]; const spill = Math.max(0, -gap[0], -gap[1], -gap[2], -gap[3]);
      return { ov: { w: d(ovb.w), h: d(ovb.h) }, ct: { w: d(ct.w), h: d(ct.h) }, gap, spill, fOn, fOff }; } catch (e) { return { err: String(e).slice(0, 120) }; } };
  const clickSim = async n => { const b = await find('preview', { css: '.rm-sim' }); if (!b) return false; if (n > 1) await multiClick('preview', b.cx, b.cy, n); else await click('preview', b.cx, b.cy, {}); return true; };
  const ensureSim = async want => { for (let i = 0; i < 4; i++) { const s = await ig(); if (s && s.simOn === want) return true; await clickSim(1); await wait(500); } return false; };
  const aiOpen = async () => { const b = await find('preview', { css: '#sideOpenBtn' }); if (b) { await click('preview', b.cx, b.cy, {}); await wait(1200); } return !!b; };
  const aiClose = async () => { const b = await find('term', { css: '#sideHide' }); if (b) { await click('term', b.cx, b.cy, {}); await wait(1200); } return !!b; };

  await step(1, '素材庫三個素材各按一下「＋」放進時間軸（熟手快按）', '時間軸有 3 段', async s => { const r = await ig(); return { pass: !!r && r.clips === 3, evidence: '時間軸片段 ' + (r ? r.clips : '?') + '（要 3）' }; }, { tag: 'add3', run: async s => {
    for (let i = 0; i < 3; i++) { const its = await findAll('preview', { css: '.rb-c,.rb-l' }); const it = its[i]; if (!it) break; await H.moveTo('preview', it.cx, it.cy, { role: 'expert' }); await wait(250); const pl = await find('preview', { css: '.rb-plus' }); const all = await findAll('preview', { css: '.rb-plus' }); const mine = (Array.isArray(all) ? all : []).sort((a, b) => Math.hypot(a.cx - it.cx, a.cy - it.cy) - Math.hypot(b.cx - it.cx, b.cy - it.cy))[0] || pl; if (mine) await click('preview', mine.cx, mine.cy, {}); await wait(700); } } });

  await step(2, '連點 IG 預覽鈕 3 下（間隔 60～120ms）', '設計預期：奇數次＝開', async s => {
    const j = await judgeIg('連點 3 下後', true); s.j = j; if (!j.pass) j.evidence += '｜備註：App 的鈕提示寫「關→IG→抖音→關」三態循環（tipS），連點 3 下＝回到關；設計文件的「奇數次＝開」可能是設計假設與 App 不符'; return j; }, { tag: 'sim3x', run: async s => { if (!await clickSim(3)) H.conf('C7', '找不到 IG 預覽鈕'); await wait(500); } });

  await step(3, '把 IG 預覽打開（真點，必要時再點）並量疊加層貼合', 'IG 框貼著影片畫面', async s => judgeIg('開啟(橫式)', true, true), { tag: 'sim_on', run: async s => { s.ok = await ensureSim(true); } });
  await step(4, '開著 IG 預覽時按播放（點播放鈕），播 2 秒再暫停', '播放中 IG 框仍貼著、不蓋控制列', async s => judgeIg('播放→暫停後', true, false, true), { tag: 'play', run: async s => { const p = await find('preview', { css: '.rm-play' }); if (p) { await click('preview', p.cx, p.cy, { role: 'expert' }); await wait(2000); await H.compShot('playing'); await click('preview', p.cx, p.cy, { role: 'expert' }); await wait(400); } } });
  await step(5, '開著 IG 預覽時切直式版面（Ctrl+Alt+2）', '直式版面 IG 框貼著影片', async s => { const j = await judgeIg('切直式後', true, true); const v = c.vlOn(); j.evidence += '；直式版面=' + v; if (!v) { j.pass = false; j.evidence += '｜✗ 沒切成直式'; } return j; }, { tag: 'vert', run: async s => { const st0 = await ig(); if (st0 && st0.st && st0.st.mode !== 'story') { await key('preview', 'Escape'); await wait(900); M.esc_recover = await ig(); } await HB.combo(H, 'preview', '2', ['control', 'alt']); await wait(1800); } });
  await step(6, '開 AI 欄 → 收 AI 欄 → 再開 AI 欄', 'IG 框每步都貼著、不跑位', async s => { const w = HB.winRects(H); return judgeIg('AI 欄開收後（AI 欄' + (w.ai ? '開' : '關') + '）', true); }, { tag: 'ai3', noC1: true, run: async s => { await aiOpen(); const j1 = await judgeIg('開 AI 欄', true); M.ig.push({ sub: 'ai開', ...j1 }); await H.compShot('ai_on'); await aiClose(); const j2 = await judgeIg('收 AI 欄', true); M.ig.push({ sub: 'ai收', ...j2 }); await H.compShot('ai_off'); await aiOpen(); s.sub = [j1, j2]; } });
  await step(7, '開著時拖監視器欄寬（rVsMon 分隔線，往左右各拖一次）', 'IG 框跟著監視器走', async s => { const j = await judgeIg('拖欄寬後', true, true); const sub = (s.subs || []).filter(x => !x.pass); if (sub.length) { j.pass = false; j.evidence += '｜拖曳途中放手點：' + sub.map(x => x.evidence).join(' ／ '); } return j; }, { tag: 'monw', noC1: true, run: async s => { s.subs = []; for (const dir of [-1, 1]) { const l = await js('preview', HB.HANDLES_JS, 4000); const h = Array.isArray(l) ? l.find(x => /rVsMon/.test(x.d)) : null; if (!h) { H.conf('C7', '直式版面找不到監視器欄寬把手'); break; } await HB.dragSeq(H, 'preview', h.cx, h.cy, [{ x: h.cx + dir * 120, y: h.cy }]); s.subs.push(await judgeIg(dir < 0 ? '往左拖後' : '往右拖後', true)); } } });
  await step(8, '切回橫式（Ctrl+Alt+1）', '橫式版面 IG 框貼著影片', async s => { const j = await judgeIg('切回橫式後', true, true); const v = c.vlOn(); j.evidence += '；直式版面=' + v; if (v) { j.pass = false; j.evidence += '｜✗ 沒切回橫式'; } return j; }, { tag: 'std', run: async s => { await HB.combo(H, 'preview', '1', ['control', 'alt']); await wait(1800); } });
  await step(9, '關掉 IG 預覽', '疊加層消失、監視器恢復乾淨', async s => judgeIg('關閉後', false), { tag: 'sim_off', run: async s => { s.ok = await ensureSim(false); } });
  RES.procs_after = H.procs();
};
/* 診斷：監視器什麼時候從「整支預覽」變成「素材預覽」 */
exports.paths.PXM = async function PXM(H) {
  const { c, wait, js, find, findAll, click } = H; HB.place(H);
  await H.waitFor(() => c.PROJECT && H.V('preview'), 60000, 200); await H.waitFor(async () => { const a = await findAll('preview', { css: '.rb-c,.rb-l' }); return Array.isArray(a) && a.length >= 3; }, 45000, 300); await wait(4000); HB.front(H);
  const T = async tag => { const r = await js('preview', HB.IG_JS, 4000); H.note(tag + '｜' + (r && r.monTitle) + ' ' + JSON.stringify(r && r.st) + ' 片段 ' + (r && r.clips)); };
  await T('開始');
  for (let i = 0; i < 3; i++) { const its = await findAll('preview', { css: '.rb-c,.rb-l' }); const it = its[i]; await H.moveTo('preview', it.cx, it.cy, { role: 'expert' }); await wait(250); const all = await findAll('preview', { css: '.rb-plus' }); const mine = all.sort((a, b) => Math.hypot(a.cx - it.cx, a.cy - it.cy) - Math.hypot(b.cx - it.cx, b.cy - it.cy))[0]; await click('preview', mine.cx, mine.cy, {}); await wait(700); await T('加第' + (i + 1) + '段後'); }
  const sb = await find('preview', { css: '.rm-sim' }); await click('preview', sb.cx, sb.cy, {}); await wait(800); await T('點 IG 預覽鈕 1 下後'); await HB.front(H); const fo = await H.compShot('pxm_ig_on'); for (let i = 0; i < 4; i++) { await wait(500); await T('IG 開後靜置 ' + (i + 1) * 0.5 + 's'); }
  const p = await find('preview', { css: '.rm-play' }); await click('preview', p.cx, p.cy, { role: 'expert' }); for (let i = 0; i < 6; i++) { await wait(400); await T('按播放後 ' + (i + 1) * 0.4 + 's'); }
  await click('preview', p.cx, p.cy, { role: 'expert' }); await wait(500); await T('再按暫停後');
};
exports.paths.PXP = async function PXP(H) {
  const { c, wait, js, find, click } = H; HB.place(H); await H.waitFor(() => c.PROJECT && H.V('preview'), 60000, 200); await wait(6000); HB.front(H);
  const pb = await find('console', { css: 'button.prjb' }); await click('console', pb.cx, pb.cy, {}); await wait(1500); await HB.dump(H, 'panel'); H.note('panel text: ' + String(await js('console', "(document.body.innerText||'').replace(/\s+/g,' ').slice(0,900)")));
  H.note('items: ' + JSON.stringify(await js('console', "Array.from(document.querySelectorAll('[data-path],.prj,.prjrow,.prj-it,li')).slice(0,12).map(e=>e.tagName+'.'+e.className+' '+(e.dataset.path||'')+' '+(e.innerText||'').replace(/\s+/g,' ').slice(0,60))")));
  H.note('min ' + JSON.stringify(c.win.getMinimumSize()) + ' cb ' + JSON.stringify(c.win.getContentBounds()));
};
// ==== END P07 ====

/* =====================================================================
   P12｜熟手｜視窗縮很小＋換專案
   ===================================================================== */
HB.TOP_JS = `(()=>{ const top=document.querySelector('.top')||document.body, vw=innerWidth, out=[]; for (const e of top.querySelectorAll('button,span,div,input,select')) { if (e.children.length>3) continue; const cs=getComputedStyle(e); if (cs.display==='none'||cs.visibility==='hidden') continue; const r=e.getBoundingClientRect(); if (r.width<6||r.height<6||r.top>40) continue; const tx=(e.innerText||'').trim(); if (!tx&&e.tagName!=='BUTTON') continue; out.push({ el:e, k:((e.id||String(e.className).split(' ')[0]||e.tagName)+':'+tx.slice(0,10)).slice(0,30), x:r.left, y:r.top, r:r.right, b:r.bottom }); }
  const over=[]; for (let i=0;i<out.length;i++) for (let j=i+1;j<out.length;j++) { const a=out[i],b=out[j]; if (a.el.contains(b.el)||b.el.contains(a.el)) continue; const ox=Math.min(a.r,b.r)-Math.max(a.x,b.x), oy=Math.min(a.b,b.b)-Math.max(a.y,b.y); if (ox>2&&oy>2) over.push(a.k+'×'+b.k); }
  return { n:out.length, vw, over:over.slice(0,6), off:out.filter(a=>a.r>vw+1||a.x<-1).map(a=>a.k).slice(0,6), clipped:Array.from(top.querySelectorAll('button')).filter(e=>{ const cs=getComputedStyle(e); return cs.display!=='none'&&e.getBoundingClientRect().width>6&&e.scrollWidth>e.clientWidth+2; }).map(e=>(e.id||e.textContent||'').trim().slice(0,12)).slice(0,5) }; })()`;
HB.BTNS_JS = `(()=>{ const o={}; const TOPONLY=location.href.indexOf('preview')<0&&!document.querySelector('.rb-c,#paneBin,.r-ri'); for (const e of document.querySelectorAll('button,[role=button],[role=tab]')) { const cs=getComputedStyle(e); if (cs.display==='none'||cs.visibility==='hidden') continue; const r=e.getBoundingClientRect(); if (r.width<6||r.height<6) continue; if (TOPONLY&&r.top>40) continue; const k=((e.getAttribute('title')||e.getAttribute('aria-label')||e.innerText||e.id||'')+'').replace(/\\s+/g,' ').trim().slice(0,22); if (!k) continue; o[k]= r.left>=-1&&r.top>=-1&&r.right<=innerWidth+1&&r.bottom<=innerHeight+1 ? 1 : 2; } return o; })()`;
exports.paths.P12 = async function P12(H) {
  const { c, wait, js, find, findAll, click, step, RES } = H; HB.place(H);
  const PROJ1 = process.env.HB_PROJ; const M = RES.metrics = RES.metrics || {}; M.sizes = [];
  await H.waitFor(() => c.PROJECT && H.V('preview'), 60000, 200); await H.waitFor(async () => { const a = await findAll('preview', { css: '.rb-c,.rb-l,#bin .it' }); return Array.isArray(a) && a.length; }, 45000, 300); await wait(4000); HB.front(H);
  const isP = (a, b) => H.normP(a) === H.normP(b), pj = () => H.normP(c.PROJECT).endsWith('小安預錄b') ? 'B' : (isP(c.PROJECT, PROJ1) ? 'A' : '?');
  let base = null;
  const measure = async label => {
    const cb = c.win.getContentBounds(), top = await js('console', HB.TOP_JS, 5000), bc = await js('console', HB.BTNS_JS, 5000), bp = await js('preview', HB.BTNS_JS, 5000);
    const r = { label, size: [cb.width, cb.height], top: top && !top.__err ? { n: top.n, over: top.over, off: top.off, clipped: top.clipped } : null, gone: [], clippedBtns: [], menu: null };
    const all = Object.assign({}, bc && !bc.__err ? bc : {}, bp && !bp.__err ? bp : {});
    if (!base) base = { keys: Object.keys(all) }; else { r.gone = base.keys.filter(k => !all[k]); r.clippedBtns = Object.keys(all).filter(k => all[k] === 2); }
    /* 開一個選單（頂列「切換模式」）→ 看有沒有跑出視窗 */
    const lb = await find('console', { css: '#laybtn' }); if (lb) { await click('console', lb.cx, lb.cy, { role: 'expert' }); await wait(800); const fl = await js('console', `(()=>{ const o=[]; for (const e of document.querySelectorAll('.pop,.menu,[role=menu],.ctx,[data-layer=popover]')) { const cs=getComputedStyle(e); if (cs.display==='none'||cs.visibility==='hidden') continue; const r=e.getBoundingClientRect(); if (r.width>20&&r.height>20) o.push({ x:r.left,y:r.top,w:r.width,h:r.height }); } return { o, vw:innerWidth, vh:innerHeight }; })()`); r.menu = fl && Array.isArray(fl.o) ? fl.o.map(f => ({ out: Math.round(Math.max(0, -f.x, -f.y, f.x + f.w - fl.vw, f.y + f.h - fl.vh)), w: Math.round(f.w), h: Math.round(f.h) })) : null; await HB.combo(H, 'console', 'Escape', []); await wait(300); }
    /* 滑過一個素材 → 資訊卡 */
    const its = await findAll('preview', { css: '.rb-c,.rb-l,#bin .it' }); if (Array.isArray(its) && its[0]) { const hv = await HB.hoverEval(H, 'preview', its[0], label + '·素材', 900); r.card = hv.tips.map(t => ({ d: t.d, mon: t.mon, ai: t.ai, out: t.out })); await HB.neutral(H, 'preview'); } else r.card = 'no bin item';
    /* 播放一下 */
    const pl = await find('preview', { css: '.rm-play' }); if (pl) { await click('preview', pl.cx, pl.cy, { role: 'expert' }); await wait(1200); await click('preview', pl.cx, pl.cy, { role: 'expert' }); await wait(300); r.play = true; } else r.play = false;
    HB.front(H); M.sizes.push(r); return r; };
  const sizeJudge = r => { const pr = []; if (!r.top) pr.push('讀不到頂列'); else { if (r.top.over.length) pr.push('頂列字疊在一起：' + r.top.over.join('、')); if (r.top.off.length) pr.push('頂列有元素超出右緣：' + r.top.off.join('、')); } if (r.gone.length) pr.push('原本看得到、現在消失的按鈕：' + r.gone.slice(0, 8).join('、')); if (r.clippedBtns.length) pr.push('被擠出視窗的按鈕：' + r.clippedBtns.slice(0, 6).join('、')); if (r.menu && r.menu.some(m => m.out > 2)) pr.push('選單跑出視窗 ' + Math.max(...r.menu.map(m => m.out)) + 'px'); if (Array.isArray(r.card) && r.card.some(t => t.mon > 60 || t.ai > 60 || t.out > 60)) pr.push('資訊卡被壓住／超出'); if (!r.play) pr.push('找不到播放鈕'); return { pass: pr.length === 0, evidence: r.label + ' 內容區 ' + r.size.join('×') + '；頂列元素 ' + (r.top ? r.top.n : '?') + '；選單 ' + JSON.stringify(r.menu) + '；資訊卡 ' + JSON.stringify(r.card) + (pr.length ? '｜✗ ' + pr.join('／') : '') }; };

  await step(1, '基準：1456×864 開選單、滑過素材、播放', '一切正常（作為對照）', async s => sizeJudge(s.r), { tag: 'base', noC1: true, run: async s => { s.r = await measure('1456×864'); } });
  await step(2, '視窗縮到 1280×800：開選單、滑過素材、播放', '再小也不會有按鈕被擠到看不到又沒替代入口；頂列字不疊', async s => sizeJudge(s.r), { tag: 's1280', noC1: true, run: async s => { await HB.setSize(H, 1280, 800); await wait(1200); HB.front(H); s.r = await measure('1280×800'); } });
  await step(3, '視窗縮到 900×600（App 最小 ' + JSON.stringify(c.win.getMinimumSize()) + '，實際會被擋住）', '同上', async s => { const j = sizeJudge(s.r); j.evidence += '；要求 900×600，實際 ' + s.r.size.join('×'); return j; }, { tag: 's900', noC1: true, run: async s => { await HB.setSize(H, 900, 600); await wait(1200); HB.front(H); s.r = await measure('900×600→實際'); } });
  await step(4, '視窗縮到 App 允許的最小', '同上', async s => sizeJudge(s.r), { tag: 'smin', noC1: true, run: async s => { const m = c.win.getMinimumSize(); c.win.setSize(m[0], m[1]); await wait(1400); HB.front(H); s.r = await measure('最小 ' + m.join('×')); } });
  await step(5, '拉回 1470×900，打開專案清單', '清單看得到目前專案與第二個專案', async s => { return { pass: s.names.length >= 2, evidence: '視窗 ' + JSON.stringify(c.win.getContentBounds()) + '；清單項目 ' + JSON.stringify(s.names) }; }, { tag: 'list', noC1: true, run: async s => { c.win.setSize(1470, 900); await wait(1400); HB.front(H); const pb = await find('console', { css: 'button.prjb' }); await click('console', pb.cx, pb.cy, {}); await wait(1200); const it = await findAll('console', { css: 'button.prjr' }); s.names = (Array.isArray(it) ? it : []).map(x => x.tx.slice(-28)); } });

  const verify = async (want, label) => { const t0 = Date.now(); if (label.indexOf('快速') < 0) await wait(6000); await H.waitFor(async () => { const b = await findAll('preview', { css: '.rb-c,.rb-l,#bin .it' }); return Array.isArray(b) && b.length > 0; }, label.indexOf('快速') >= 0 ? 1500 : 25000, 400); const readyS = Math.round((Date.now() - t0) / 100) / 10; await wait(800); const nm = pj(), top = await js('console', "(document.querySelector('.top')||document.body).innerText.replace(/\\s+/g,' ').slice(0,150)"), tk = await js('console', "(document.getElementById('taskChip')||{}).innerText||''"), rs = H.runState(), bin = await findAll('preview', { css: '.rb-c,.rb-l,#bin .it' }), ttl = c.win.getTitle(); const pr = H.procs().filter(p => /run_pipeline|talk_|reel_/.test(p.cmd)); const clips = await js('preview', "(()=>{ try { return window.ReelTimeline.layout().length; } catch(e) { return -1; } })()");
    const cnt = { A: 0, B: 0, other: 0 }; for (const q of H.procs().filter(p => /run_pipeline|talk_|reel_|python/.test(p.name + p.cmd))) { const t = String(q.cmd).replace(/\\/g, '/').toLowerCase(); if (/预|預錄b/.test(t)) cnt.B++; else if (/\/proj(\s|$|\/)/.test(t) || t.indexOf(H.normP(PROJ1)) >= 0) cnt.A++; else cnt.other++; }
    const rec = { label, want, now: nm, procsByProj: cnt, project: c.PROJECT && String(c.PROJECT).slice(-30), title: ttl.slice(0, 40), top: String(top).slice(0, 60), task: String(tk).slice(0, 40), readyS, bin: Array.isArray(bin) ? bin.length : -1, clips, runstate: rs && rs.steps ? Object.entries(rs.steps).map(([k, v]) => k + ':' + (v && (v.state || v.status))).join(',').slice(0, 80) : '', procs: pr.map(p => p.cmd.slice(0, 70)) }; M.sw = M.sw || []; M.sw.push(rec); return rec; };
  const openPanelPick = async which => { let it = await findAll('console', { css: 'button.prjr' }); if (!Array.isArray(it) || !it.length) { const pb = await find('console', { css: 'button.prjb' }); await click('console', pb.cx, pb.cy, { role: 'expert' }); await wait(700); it = await findAll('console', { css: 'button.prjr' }); } const pick = (Array.isArray(it) ? it : []).find(x => which === 'B' ? /預錄B/.test(x.tx) : !/預錄B/.test(x.tx)); if (!pick) return null; await click('console', pick.cx, pick.cy, { role: 'expert' }); return pick; };
  await step(6, '換到第二個專案（小安預錄B）', '畫面全部是新專案的東西，沒有上一個專案的殘留', async s => { const r = s.r; return { pass: r.now === 'B' && r.bin > 0, evidence: '目前=' + r.now + '（要 B）；專案 …' + r.project + '；頂列「' + r.top + '」；背景任務「' + r.task + '」；素材 ' + r.bin + '、時間軸 ' + r.clips + '；run_state ' + r.runstate + '；等素材出現 ' + r.readyS + 's；分析行程（依專案）' + JSON.stringify(r.procsByProj) }; }, { tag: 'to_B', run: async s => { const p = await openPanelPick('B'); if (!p) H.conf('C7', '清單裡找不到第二個專案'); await H.waitApp(() => pj() === 'B', 60000, 300); s.r = await verify('B', '換到B後'); } });
  await step(7, '馬上再換回第一個（點完 B 約 0.5 秒就開清單換回，不等載入完）', '最後停在第一個專案、畫面不混', async s => { const r = s.r; return { pass: r.now === 'A' && r.bin > 0, evidence: '目前=' + r.now + '（要 A）；專案 …' + r.project + '；頂列「' + r.top + '」；背景任務「' + r.task + '」；素材 ' + r.bin + '、時間軸 ' + r.clips + '；run_state ' + r.runstate + '；分析行程（依專案）' + JSON.stringify(r.procsByProj) }; }, { tag: 'quick_back', run: async s => { await openPanelPick('B'); await wait(500); const pk = await openPanelPick('A'); if (!pk) H.conf('C7', '快速換回時找不到清單（載入中面板打不開）'); await H.waitApp(() => pj() === 'A', 60000, 300); await wait(3000); s.r = await verify('A', '快速換回後'); } });
  await step(8, '第一個專案分析進行中再換一次到 B', '分析中換專案有交代（舊分析被停／被標示），新專案不帶舊的轉圈', async s => { const r = s.r; return { pass: r.now === 'B', evidence: '換前背景任務「' + (s.before || '') + '」→ 換後 目前=' + r.now + '、頂列「' + r.top + '」、任務「' + r.task + '」、分析行程（依專案）' + JSON.stringify(r.procsByProj) + '；舊專案 run_state（換走後）' + M.runstateA_after }; }, { tag: 'mid_analysis', run: async s => { s.before = String(await js('console', "(document.getElementById('taskChip')||{}).innerText||''")).slice(0, 50); await openPanelPick('B'); await H.waitApp(() => pj() === 'B', 60000, 300); await wait(2500); s.r = await verify('B', '分析中換到B後'); const rsA = H.rd(require('path').join(PROJ1, 'run_state.json')); M.runstateA_after = rsA && rsA.steps ? Object.entries(rsA.steps).map(([k, v]) => k + ':' + (v && (v.state || v.status))).join(',') : JSON.stringify(rsA || {}).slice(0, 120); } });
  RES.procs_after = H.procs();
};
// ==== END P12 ====

/* =====================================================================
   P05｜新手｜錄口白（循環開著、片段模式）——麥克風：Chromium 假裝置（EDITDESK_FAKE_MIC=1，hb1124.ps1 對 P05 自動設）
   ===================================================================== */
HB.S5_JS = `(()=>{ const lb=document.getElementById('rmLoop'); let st=null,rec=null; try{ const x=window.ReelMonitor._state(); st={mode:x.mode,live:x.live}; rec=window.ReelMonitor.isRec(); }catch(e){} const vs=document.getElementById('voStat'), vr=document.getElementById('voRec'); const mt=(document.body.innerText.match(/(整支預覽|素材預覽).{0,24}/)||[''])[0]; let rows=-1; try { rows=window.ReelTimeline.inst().rows().filter(r=>r.kind==='vo').length; } catch(e){} let clips=-1; try { clips=window.ReelTimeline.layout().length; } catch(e){} return { loop: lb?lb.getAttribute('aria-pressed'):null, loopDis: lb?lb.disabled:null, mode: st&&st.mode, live: st&&st.live, isRec: rec, vo: vs?vs.textContent:'', pressed: vr?vr.getAttribute('aria-pressed'):null, recLabel: vr?vr.getAttribute('aria-label'):'', mt, voRows: rows, clips }; })()`;
exports.paths.P05 = async function P05(H) {
  const { c, wait, js, find, findAll, click, hover, wander, step, RES } = H; HB.place(H);
  if (await H.waitApp(() => H.V('boot'), 20000, 100)) { const k = await find('boot', { css: '.card', text: '影片剪輯' }); if (k) await click('boot', k.cx, k.cy, {}); }   /* U2 後啟動框不自動進入：真點「影片剪輯」 */
  await H.waitFor(() => c.PROJECT && H.V('preview'), 60000, 200); await H.waitFor(async () => { const a = await findAll('preview', { css: '.rb-c,.rb-l' }); return Array.isArray(a) && a.length >= 1; }, 45000, 300); await wait(4000); HB.front(H);
  const M = RES.metrics = RES.metrics || {}; M.states = {}; const fs = require('fs'), path = require('path');
  const S5 = async tag => { const r = await js('preview', HB.S5_JS, 5000); if (r && !r.__err) M.states[tag] = r; return r; };
  const voDir = path.join(c.PROJECT, '錄音'), wavs = () => { try { return fs.readdirSync(voDir).filter(f => /\.wav$/i.test(f)).map(f => ({ f, size: fs.statSync(path.join(voDir, f)).size })); } catch (e) { return []; } };
  const w0 = wavs().length; const recBtn = () => find('preview', { css: '#voRec' });

  await step(1, '先開循環、切片段模式（點素材庫一個素材進「素材預覽」，再按循環鈕）', '循環鈕亮起、監視器是片段（素材預覽）模式', async s => { const r = await S5('before'); return { pass: !!r && r.loop === 'true' && r.mode === 'clip', evidence: '監視器「' + (r && r.mt) + '」mode=' + (r && r.mode) + '、時間軸片段 ' + (r && r.clips) + '、循環 aria-pressed=' + (r && r.loop) + '、循環鈕反灰=' + (r && r.loopDis) }; }, { tag: 'loop_clip', run: async s => { for (let i = 0; i < 2; i++) { const its0 = await findAll('preview', { css: '.rb-c,.rb-l' }); const it0 = its0[i]; if (!it0) break; await H.moveTo('preview', it0.cx, it0.cy, { role: 'expert' }); await wait(300); const pls = await findAll('preview', { css: '.rb-plus' }); const mine = (Array.isArray(pls) ? pls : []).sort((a, b) => Math.hypot(a.cx - it0.cx, a.cy - it0.cy) - Math.hypot(b.cx - it0.cx, b.cy - it0.cy))[0]; if (mine) await click('preview', mine.cx, mine.cy, { role: 'expert' }); await wait(800); } await wait(3000); s.clips = (await S5('x')).clips; const its2 = await findAll('preview', { css: '.rb-c,.rb-l' }); const it = its2[2] || its2[0]; await click('preview', it.cx, it.cy, {}); await wait(1500); for (let i = 0; i < 3; i++) { const r = await S5('x'); if (r && r.loop === 'true') break; const lb = await find('preview', { css: '#rmLoop' }); if (lb) { await click('preview', lb.cx, lb.cy, {}); await wait(1200); s.diag = await js('preview', "(()=>{ const lb=document.getElementById('rmLoop'); if(!lb) return null; const r=lb.getBoundingClientRect(); const e=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2); return { cls:lb.className, ap:lb.getAttribute('aria-pressed'), dis:lb.disabled, title:lb.title, at:e?e.tagName+'#'+e.id+'.'+e.className:'', rect:[Math.round(r.left),Math.round(r.top),Math.round(r.width),Math.round(r.height)] }; })()"); M.loopDiag = (M.loopDiag || []).concat([s.diag]); } } } });

  await step(2, '找錄口白入口（先滑到錯的地方繞一圈，再點左欄「旁白」）', '新手能在幾步內找到錄音鈕', async s => { const b = await recBtn(); H.conf('C7', '錄口白入口＝左欄「旁白」分頁裡的圓形錄音鈕；新手走了 ' + s.tries + ' 步才看到（先繞一圈、再點「旁白」）', 2); return { pass: !!b, evidence: '錄音鈕 ' + (b ? '看得到（' + Math.round(b.w) + '×' + Math.round(b.h) + '）' : '找不到') + '；找了 ' + s.tries + ' 步' }; }, { tag: 'find_rec', run: async s => { s.tries = 1; await wander('preview'); const rail = await find('preview', { css: '.r-ri', text: '^旁白' }); if (rail) { await click('preview', rail.cx, rail.cy, { miss: true }); await wait(1200); s.tries++; } if (!await recBtn()) { s.tries++; const r2 = await find('preview', { css: '.r-ri', text: '^旁白' }); if (r2) { await click('preview', r2.cx, r2.cy, {}); await wait(1200); } } } });

  await step(3, '滑過錄音鈕停 800ms → 按錄 → 倒數中再按一下取消 → 確認循環鈕可按', '倒數有說「準備…」；取消後回到閒置、循環與模式不變、循環鈕可按', async s => {
    const a = s.after, d = s.during; return { pass: !!a && a.isRec === false && a.loopDis === false && a.loop === 'true' && a.mode === 'clip' && /準備|倒數|count/i.test(String(d && d.vo)), evidence: '倒數中：狀態字「' + (d && d.vo) + '」、錄音鈕 aria-label「' + (d && d.recLabel) + '」；取消後：isRec=' + (a && a.isRec) + '、循環 ' + (a && a.loop) + '、循環鈕反灰=' + (a && a.loopDis) + '、mode=' + (a && a.mode) + '、狀態字「' + (a && a.vo) + '」；真點循環鈕後 aria-pressed=' + s.loopClick }; }, { tag: 'cancel', noC1: true, run: async s => {
    const b = await recBtn(); await hover('preview', b, 800); await click('preview', b.cx, b.cy, { noDwell: true }); await H.waitApp(async () => { const r = await S5('d'); return r && /準備|倒數/.test(r.vo); }, 3000, 150); await wait(500); s.during = await S5('during_count'); await click('preview', b.cx, b.cy, { noDwell: true }); await wait(1200); s.after = await S5('after_cancel');
    const lb = await find('preview', { css: '#rmLoop' }); if (lb) { await click('preview', lb.cx, lb.cy, {}); await wait(600); s.loopClick = (await S5('x')).loop; await click('preview', lb.cx, lb.cy, {}); await wait(600); } } });

  await step(4, '再按錄 → 倒數完錄約 4 秒；錄音中誤點素材庫一個素材、點循環鈕', '錄音中整支連續播（不循環一小段）；亂點不會壞；監視器來源不變', async s => {
    const d = s.rec, e = s.abuse; const ok = !!d && d.isRec === true && d.mode === 'story' && d.loop === 'false' && !!e && e.isRec === true && String(e.mt).slice(0, 4) === String(d.mt).slice(0, 4); return { pass: ok, evidence: '錄音中：isRec=' + (d && d.isRec) + '、mode=' + (d && d.mode) + '、循環 ' + (d && d.loop) + '（反灰 ' + (d && d.loopDis) + '）、監視器「' + (d && d.mt) + '」、狀態字「' + (d && d.vo) + '」；亂點後：isRec=' + (e && e.isRec) + '、監視器「' + (e && e.mt) + '」、循環 ' + (e && e.loop) + '；倒數秒數 ' + s.cd }; }, { tag: 'record', noC1: true, run: async s => {
    const b = await recBtn(); const t = Date.now(); await click('preview', b.cx, b.cy, {}); const ok = await H.waitApp(async () => { const r = await S5('x'); return r && r.isRec === true; }, 12000, 200); s.cd = Math.round((Date.now() - t) / 100) / 10; if (!ok) { s.rec = await S5('rec_fail'); return; } await H.waitApp(async () => { const r = await S5('x'); return r && /錄音|錄製|REC/i.test(String(r.vo)) && !/準備/.test(r.vo); }, 8000, 200); await wait(1200); s.rec = await S5('recording'); HB.front(H); await H.compShot('recording'); await wait(1200);
    const its = await findAll('preview', { css: '.rb-c,.rb-l' }); const it = its[its.length - 1]; if (it) { await click('preview', it.cx, it.cy, { miss: true }); await wait(500); } const lb = await find('preview', { css: '#rmLoop' }); if (lb) { await click('preview', lb.cx, lb.cy, {}); await wait(500); } s.abuse = await S5('rec_abuse'); await wait(1500); } });

  await step(5, '停止錄音（再按錄音鈕）→ 看新口白片段', '停止後循環與模式自動回到原樣；口白出現在時間軸、錄音檔 >0 bytes', async s => {
    const a = s.a, b = M.states.before, ws = wavs(), nw = ws.filter(x => x.size > 0).length; const toast = Object.values(H.sample.toasts).some(t => /已錄好旁白/.test(t.tx)); const ok = !!a && a.isRec === false && a.loop === b.loop && a.mode === b.mode && toast && ws.length > w0 && nw > 0; return { pass: ok, evidence: '停止後：isRec=' + (a && a.isRec) + '、mode=' + (a && a.mode) + '（原 ' + b.mode + '）、循環 ' + (a && a.loop) + '（原 ' + b.loop + '）、「已錄好旁白」吐司 ' + toast + '；錄音/ 檔 ' + JSON.stringify(ws.slice(-2)) + '（原有 ' + w0 + '）；狀態字「' + (a && a.vo) + '」；停止耗時 ' + s.stopS + 's' }; }, { tag: 'stop', run: async s => { const b = await recBtn(); const t = Date.now(); await click('preview', b.cx, b.cy, {}); await H.waitApp(async () => { const r = await S5('x'); return r && r.isRec === false && !/存檔|儲存|save/i.test(r.vo) && wavs().length > w0; }, 20000, 300); s.stopS = Math.round((Date.now() - t) / 100) / 10; await wait(800); s.a = await S5('after_stop'); } });

  await step(6, '按播放聽一次新口白', '會播、不報錯', async s => { const r = await S5('play'); return { pass: !!r && r.isRec === false, evidence: '播放後：mode=' + (r && r.mode) + '、監視器「' + (r && r.mt) + '」；log 新錯誤 ' + JSON.stringify(H.logNew().filter(x => !/UnicodeDecode|Traceback/.test(x)).slice(0, 3)) }; }, { tag: 'play', noC1: true, run: async s => { const p = await find('preview', { css: '.rm-play' }); if (p) { await click('preview', p.cx, p.cy, {}); await wait(2500); await click('preview', p.cx, p.cy, {}); await wait(400); } } });
  RES.procs_after = H.procs(); M.wavs = wavs();
};
// ==== END P05 ====

/* =====================================================================
   P10｜熟手＋亂來｜固定種子隨機 90 秒（-Layout talk | reel-std | reel-vert 各跑一輪；HB_CHAOS_S 可改秒數）
   ===================================================================== */
HB.FLOAT_JS = `(()=>{ const vis=e=>{ const cs=getComputedStyle(e); if (cs.display==='none'||cs.visibility==='hidden'||+cs.opacity<0.05||e.hidden) return false; const r=e.getBoundingClientRect(); return r.width>8&&r.height>8; }; let fl=0, bd=0, names=[]; for (const e of document.querySelectorAll('[data-layer=popover],[data-layer=modal],.pop,.modal,.ctx,[role=menu],[role=dialog],.rm-menu,.rb-pop')) if (vis(e)) { fl++; if (names.length<4) names.push((e.className||e.id||e.tagName).toString().split(' ')[0]); } for (const e of document.querySelectorAll('[class*=backdrop],[class*=scrim],[class*=mask],[class*=overlay]')) { if (!vis(e)) continue; const r=e.getBoundingClientRect(), cs=getComputedStyle(e); if (r.width*r.height>0.5*innerWidth*innerHeight&&cs.pointerEvents!=='none'&&(cs.position==='fixed'||cs.position==='absolute')) bd++; } return { fl, bd, names }; })()`;
exports.paths.P10 = async function P10(H) {
  const { c, wait, js, find, findAll, click, multiClick, rclick, key, step, RES, rint, R, WC } = H; HB.place(H);
  await H.waitFor(() => c.PROJECT && H.V('preview'), 60000, 200); await H.waitFor(async () => { const a = await findAll('preview', { css: '.rb-c,.rb-l,#bin .it' }); return Array.isArray(a) && a.length; }, 45000, 300); await wait(4000); HB.front(H);
  const M = RES.metrics = RES.metrics || {}; M.layout = c.LAYOUT + '/' + (c.vlOn() ? 'vert' : 'std'); M.seed = H.SEED; M.problems = []; M.counts = {}; M.ring = [];
  const CHAOS_S = Number(process.env.HB_CHAOS_S || 90);
  const DENY = /結束|離開|登出|匯入|新增素材|加入素材|載入|選擇.*(資料夾|檔案)|瀏覽|在檔案總管|另存|錄音|旁白|送出|傳送|send|返回|首頁|專案|編輯器|模式|版面|全螢幕|fullscreen|輸出|重新整理|reload|AI 欄|展開 AI|Claude|Codex|終端|回報問題|主題/i, DESTR = /刪除|移除|清除|delete|remove|trash|重置|清掉|從頭來|關閉專案/i;
  const ring = []; const act = (name, extra) => { ring.push(name + (extra ? ' ' + extra : '')); if (ring.length > 5) ring.shift(); M.counts[name] = (M.counts[name] || 0) + 1; };
  const lay = async () => { const l = await js('preview', "(()=>{ try { return JSON.stringify(window.ReelTimeline.layout().map(o=>[o.id,+o.t.toFixed(2),+o.d.toFixed(2)])); } catch(e) { return ''; } })()", 4000); return typeof l === 'string' ? l : ''; };
  const cands = async () => { const out = []; for (const [v, css, maxY] of [['preview', 'button,[role=button],[role=tab],.rb-c,.rb-l,#bin .it,.rb-plus,summary,select', 1e9], ['console', 'button,[role=button],.savest', 40]]) { const a = await findAll(v, { css }); if (!Array.isArray(a)) continue; for (const e of a) { if (e.y > maxY || e.w > 700) continue; const dn = String(e.tx || ''); if (DENY.test(dn) || DESTR.test(dn)) continue; out.push(Object.assign({ v }, e)); } } return out; };
  const pickC = async () => { const l = await cands(); return l.length ? l[Math.floor(R() * l.length)] : null; };
  const blank = async () => { const sz = H.vSize('preview'); return { x: Math.round(sz.w * (0.35 + R() * 0.3)), y: Math.round(sz.h * (0.15 + R() * 0.2)) }; };
  const actions = [
    [26, 'multiclick', async () => { const e = await pickC(); if (!e) return; const n = rint(2, 5); act('multiclick', e.v + ':' + String(e.tx).slice(0, 10) + '×' + n); await multiClick(e.v, e.cx, e.cy, n, rint(60, 120)); }],
    [14, 'menu_then_other', async () => { const l = await cands(); const m = l.filter(e => /ib|popup|更多|篩選|加入|分組|版面|選單|menu/i.test(e.tag + e.tx)); const a = m.length ? m[Math.floor(R() * m.length)] : l[Math.floor(R() * l.length)]; if (!a) return; act('menu_open', a.v + ':' + String(a.tx).slice(0, 10)); await click(a.v, a.cx, a.cy, { role: 'expert' }); await wait(250); const b = await pickC(); if (b) { act('menu_other', b.v + ':' + String(b.tx).slice(0, 10)); await click(b.v, b.cx, b.cy, { role: 'expert' }); } }],
    [14, 'rclick', async () => { const t = rint(0, 3); let tg = null; if (t === 0) { const b = await blank(); tg = { v: 'preview', cx: b.x, cy: b.y, w: '空白' }; } else if (t === 1) { const l = (await findAll('preview', { css: '.rb-c,.rb-l,#bin .it' })); tg = l.length ? Object.assign({ v: 'preview' }, l[Math.floor(R() * l.length)]) : null; } else if (t === 2) { const m = c.monRect(); if (m && m.w > 0) tg = { v: 'preview', cx: m.x + m.w / 2, cy: m.y + m.h / 2 }; } else { const sz = H.vSize('preview'); tg = { v: 'preview', cx: sz.w * 0.5, cy: sz.h - 60 }; } if (!tg) return; act('rclick', 't' + t); await rclick(tg.v, tg.cx, tg.cy, { role: 'expert', noDwell: true }); await wait(300); }],
    [10, 'dblclick', async () => { const e = await pickC(); const hs = await js('preview', HB.HANDLES_JS, 3000); const useH = Array.isArray(hs) && hs.length && R() < 0.3; const t = useH ? hs[0] : e; if (!t) return; act('dblclick', useH ? 'handle' : e.v + ':' + String(e.tx).slice(0, 10)); const v = useH ? 'preview' : e.v; await H.moveTo(v, t.cx, t.cy, { role: 'expert' }); await H.ev(v, { type: 'mouseDown', x: Math.round(t.cx), y: Math.round(t.cy), button: 'left', clickCount: 1 }); await H.ev(v, { type: 'mouseUp', x: Math.round(t.cx), y: Math.round(t.cy), button: 'left', clickCount: 1 }); await wait(50); await H.ev(v, { type: 'mouseDown', x: Math.round(t.cx), y: Math.round(t.cy), button: 'left', clickCount: 2 }); await H.ev(v, { type: 'mouseUp', x: Math.round(t.cx), y: Math.round(t.cy), button: 'left', clickCount: 2 }); await wait(300); }],
    [6, 'space6', async () => { act('space6'); for (let i = 0; i < 6; i++) { await HB.combo(H, 'preview', 'Space', []); await wait(110); } }],
    [8, 'undoredo', async () => { act('undoredo'); const a = await lay(); for (let i = 0; i < 10; i++) { await HB.combo(H, 'preview', 'z', ['control']); await wait(70); } for (let i = 0; i < 10; i++) { await HB.combo(H, 'preview', 'z', ['control', 'shift']); await wait(70); } await wait(500); const b = await lay(); M.undoPairs = (M.undoPairs || 0) + 1; if (a && b && a !== b) { M.undoMismatch = (M.undoMismatch || 0) + 1; M.problems.push({ t: Math.round((Date.now() - T0) / 1000), kind: '復原×10 再重做×10 後時間軸不一樣', ring: ring.slice() }); } }],
    [4, 'delete_none', async () => { act('delete'); await HB.combo(H, 'preview', 'Delete', []); await wait(200); }],
    [6, 'esc', async () => { act('esc'); for (let i = rint(2, 6); i > 0; i--) { await HB.combo(H, 'preview', 'Escape', []); await wait(80); } }]
  ];
  const TOT = actions.reduce((a, x) => a + x[0], 0); const pickA = () => { let r = R() * TOT; for (const a of actions) { r -= a[0]; if (r <= 0) return a; } return actions[0]; };
  let T0 = Date.now(); let base = null;
  const check = async tag => {
    const prob = (kind, ev) => { M.problems.push({ t: Math.round((Date.now() - T0) / 1000), kind, evidence: ev, ring: ring.slice() }); };
    for (const v of ['console', 'preview']) { const r = await js(v, '1+1', 3000); if (r !== 2) prob('view 沒回應：' + v, JSON.stringify(r)); }
    if (c.termView && c.termView.getVisible && c.termView.getVisible()) { const r = await js('term', '1+1', 3000); if (r !== 2) prob('view 沒回應：term', JSON.stringify(r)); }
    await wait(700); let f = await js('preview', HB.FLOAT_JS, 4000), f2 = await js('console', HB.FLOAT_JS, 4000); const sum = x => x && !x.__err ? x.fl + x.bd : 0; let tot = sum(f) + sum(f2);
    if (!base) { base = tot; M.floatBase = { preview: f, console: f2 }; }
    if (tot > base) { await HB.combo(H, 'preview', 'Escape', []); await wait(120); await HB.combo(H, 'preview', 'Escape', []); await wait(600); f = await js('preview', HB.FLOAT_JS, 4000); f2 = await js('console', HB.FLOAT_JS, 4000); const t2 = sum(f) + sum(f2); if (t2 > base) { prob('Esc 兩下後浮層／遮罩還是比基線多（基線 ' + base + '，現在 ' + t2 + '）', JSON.stringify({ preview: f, console: f2 })); HB.front(H); H.compShot('stuck_' + tag); } else M.escFixed = (M.escFixed || 0) + 1; }
    const w = HB.winRects(H); const mm = await js('preview', "(()=>{ const m=window.__monRect; return m&&m.right>m.left?{x:m.left,y:m.top,w:m.right-m.left,h:m.bottom-m.top}:null; })()", 3000); const mr = c.monRect(); if (mm && !mm.__err && mr && mr.w > 0 && !c.monHidden()) { const d = Math.max(Math.abs(mm.x - mr.x), Math.abs(mm.y - mr.y), Math.abs(mm.w - mr.w), Math.abs(mm.h - mr.h)); if (d > 6) prob('監視器框與頁面差 ' + Math.round(d) + 'px', JSON.stringify({ page: mm, main: mr })); }
    const le = H.logNew().filter(x => !/UnicodeDecode|Traceback/.test(x)); if (le.length > (M.logSeen || 0)) { prob('log 新例外', le.slice(M.logSeen || 0).join(' | ').slice(0, 300)); M.logSeen = le.length; }
    M.checks = (M.checks || 0) + 1; };

  await step(1, '準備：短片版面先把素材加進時間軸（3 段）；記下基線', '基線量到（浮層數、時間軸）', async s => ({ pass: true, evidence: '版面 ' + M.layout + '；時間軸 ' + s.l0 + '；種子 ' + H.SEED }), { tag: 'prep', noC1: true, run: async s => { if (c.LAYOUT === 'reel') { for (let i = 0; i < 3; i++) { const its = await findAll('preview', { css: '.rb-c,.rb-l' }); const it = its[i]; if (!it) break; await H.moveTo('preview', it.cx, it.cy, { role: 'expert' }); await wait(250); const pls = await findAll('preview', { css: '.rb-plus' }); const mine = (Array.isArray(pls) ? pls : []).sort((a, b) => Math.hypot(a.cx - it.cx, a.cy - it.cy) - Math.hypot(b.cx - it.cx, b.cy - it.cy))[0]; if (mine) await click('preview', mine.cx, mine.cy, { role: 'expert' }); await wait(700); } } s.l0 = (await lay()).slice(0, 80); await check('base'); } });

  await step(2, '隨機亂點 ' + CHAOS_S + ' 秒（每 5 秒做一次健康檢查）', '不當機、不白畫面、不留下關不掉的選單或遮罩；復原×10＋重做×10 後時間軸一致', async s => {
    const pr = M.problems; return { pass: pr.length === 0, evidence: '共 ' + Object.values(M.counts).reduce((a, b) => a + b, 0) + ' 個動作 ' + JSON.stringify(M.counts) + '；健康檢查 ' + M.checks + ' 次；Esc 救回 ' + (M.escFixed || 0) + ' 次；復原重做對 ' + (M.undoPairs || 0) + ' 組、不一致 ' + (M.undoMismatch || 0) + '；問題 ' + pr.length + (pr.length ? '：' + pr.slice(0, 3).map(p => '[' + p.t + 's] ' + p.kind + '｜前 5 個動作＝' + p.ring.join(' → ')).join(' ／ ') : '') + '；種子 ' + H.SEED };
  }, { tag: 'chaos', noC1: true, run: async s => { T0 = Date.now(); let lastCheck = Date.now(); while (Date.now() - T0 < CHAOS_S * 1000) { const a = pickA(); try { await a[2](); } catch (e) { M.problems.push({ t: Math.round((Date.now() - T0) / 1000), kind: '驅動例外（可能是 view 沒了）' + String(e).slice(0, 100), ring: ring.slice() }); } if (Date.now() - lastCheck > 5000) { await check('t' + Math.round((Date.now() - T0) / 1000)); lastCheck = Date.now(); } } await check('end'); } });

  await step(3, '收尾：Esc、再量基線、列行程', '回到可正常操作；沒有孤兒行程', async s => { return { pass: s.alive && s.floatOk, evidence: 'view 都活著=' + s.alive + '；浮層回到基線=' + s.floatOk + '（基線 ' + JSON.stringify(M.floatBase) + '，現在 ' + JSON.stringify(s.fnow) + '）；結束時時間軸 ' + s.l1 + '；log 例外 ' + JSON.stringify(H.logNew().filter(x => !/UnicodeDecode|Traceback/.test(x)).slice(0, 3)) }; }, { tag: 'end', noC1: true, run: async s => { for (let i = 0; i < 3; i++) { await HB.combo(H, 'preview', 'Escape', []); await wait(150); } await wait(800); const a = await js('console', '1+1', 3000), b = await js('preview', '1+1', 3000); s.alive = a === 2 && b === 2; const f = await js('preview', HB.FLOAT_JS, 3000), f2 = await js('console', HB.FLOAT_JS, 3000); s.fnow = { preview: f, console: f2 }; const sum = x => x && !x.__err ? x.fl + x.bd : 0; s.floatOk = sum(f) + sum(f2) <= base; s.l1 = (await lay()).slice(0, 80); HB.front(H); } });
  RES.procs_after = H.procs();
};
// ==== END P10 ====

/* ---- 補驗（hbB_verify）：PV1＝P07① 播放→暫停 監視器跳素材預覽；PV2＝P05② 取消／停止後模式。逐筆記錄滑鼠事件與 elementFromPoint ---- */
HB.tap = function (H) {
  const L = { t0: Date.now(), downs: [], moves: [], pend: [] };
  for (const n of ['preview', 'console']) { const w = H.WC(n); if (!w || w.__hbtap) continue; w.__hbtap = true; const o = w.sendInputEvent.bind(w);
    w.sendInputEvent = e => { const t = Date.now() - L.t0; if (e.type === 'mouseDown' || e.type === 'mouseUp') { const rec = { t, n, type: e.type, x: Math.round(e.x), y: Math.round(e.y), el: '' }; L.downs.push(rec); if (e.type === 'mouseDown') L.pend.push(H.js(n, `(()=>{ const e=document.elementFromPoint(${rec.x},${rec.y}); return e?(e.tagName+(e.id?'#'+e.id:'')+'.'+String(e.className&&e.className.baseVal!==undefined?e.className.baseVal:e.className).split(' ')[0]+' | '+((e.closest('button')||e).getAttribute('title')||'').slice(0,20)):''; })()`, 1500).then(r => { rec.el = typeof r === 'string' ? r : JSON.stringify(r); })); } else if (e.type === 'mouseMove' && n === 'preview') L.moves.push({ t, x: Math.round(e.x), y: Math.round(e.y) }); return o(e); }; }
  return L;
};
HB.binRects = async H => { const a = await H.findAll('preview', { css: '.rb-c,.rb-l,#bin .it,.binpane,#paneBin' }); return Array.isArray(a) ? a.map(r => ({ x: r.x, y: r.y, w: r.w, h: r.h, tag: r.tag })) : []; };
HB.inRects = (p, rs) => rs.find(r => p.x >= r.x && p.x <= r.x + r.w && p.y >= r.y && p.y <= r.y + r.h);
HB.monSampler = (H, L, js) => { const s = []; const id = setInterval(async () => { const r = await H.js('preview', HB.S5_JS, 1500); if (r && !r.__err) s.push({ t: Date.now() - L.t0, mode: r.mode, live: r.live, mt: r.mt, loop: r.loop, rec: r.isRec, vo: r.vo }); }, 200); return { s, stop: () => clearInterval(id) }; };
exports.paths.PV1 = async function PV1(H) {
  const { c, wait, js, find, findAll, click, RES } = H; HB.place(H); const IG = process.env.HB_IG !== '0'; const M = RES.metrics = RES.metrics || {}; M.ig = IG;
  await H.waitFor(() => c.PROJECT && H.V('preview'), 60000, 200); await H.waitFor(async () => { const a = await findAll('preview', { css: '.rb-c,.rb-l' }); return Array.isArray(a) && a.length >= 3; }, 45000, 300); await wait(4000); HB.front(H);
  for (let i = 0; i < 3; i++) { const its = await findAll('preview', { css: '.rb-c,.rb-l' }); const it = its[Math.min(i, its.length - 1)]; (RES.metrics.binCounts = RES.metrics.binCounts || []).push(its.length); if (!it) { RES.notes.push("no bin items"); break; } await H.moveTo('preview', it.cx, it.cy, { role: 'expert' }); await wait(250); const pls = await findAll('preview', { css: '.rb-plus' }); const mine = pls.sort((a, b) => Math.hypot(a.cx - it.cx, a.cy - it.cy) - Math.hypot(b.cx - it.cx, b.cy - it.cy))[0]; if (mine) await click('preview', mine.cx, mine.cy, { role: 'expert' }); await wait(700); }
  /* 滑鼠先離開素材庫：停在時間軸空白處 */
  const sz = H.vSize('preview'); await H.moveTo('preview', sz.w * 0.75, sz.h - 120, { role: 'expert' }); await wait(1500);
  const sim = async () => { const r = await js('preview', HB.IG_JS, 4000); return r && !r.__err ? r : {}; };
  if (IG) { for (let i = 0; i < 4; i++) { const s0 = await sim(); if (s0.simOn) break; const b = await find('preview', { css: '.rm-sim' }); await click('preview', b.cx, b.cy, {}); await wait(900); } await H.moveTo('preview', sz.w * 0.75, sz.h - 120, { role: 'expert' }); await wait(1200); }
  const st0 = await sim(); M.before = { simOn: st0.simOn, mode: st0.st, title: st0.monTitle }; const bins = await HB.binRects(H); M.binRects = bins;
  M.instr = await js('preview', "(()=>{ try { const st=window.REEL.store; window.__selLog=[]; const lg=(n,a)=>window.__selLog.push({t:Math.round(performance.now()),n,a:JSON.stringify(a).slice(0,80),stack:(new Error().stack||'').split(String.fromCharCode(10)).slice(2,8).map(x=>x.trim().slice(0,120)).join(' < ')}); const s0=st.select.bind(st); st.select=function(){ lg('select',[].slice.call(arguments)); return s0.apply(null,arguments); }; if(st.selectGroup){ const g0=st.selectGroup.bind(st); st.selectGroup=function(){ lg('selectGroup',[].slice.call(arguments)); return g0.apply(null,arguments); }; } const M=window.ReelMonitor; if(M&&M.setMode){ const m0=M.setMode; M.setMode=function(){ lg('setMode',[].slice.call(arguments)); return m0.apply(this,arguments); }; } return 'ok'; } catch(e){ return 'ERR '+e.message; } })()", 3000);
  const L = HB.tap(H); const S = HB.monSampler(H, L); await wait(600);
  const p = await find('preview', { css: '.rm-play' }); M.playRect = p && [Math.round(p.x), Math.round(p.y), Math.round(p.w), Math.round(p.h)];
  await click('preview', p.cx, p.cy, { role: 'expert' }); await wait(2000); const mid = await sim(); M.playing = { mode: mid.st, title: mid.monTitle };
  await click('preview', p.cx, p.cy, { role: 'expert' }); await wait(1800); const aft = await sim(); M.after = { simOn: aft.simOn, mode: aft.st, title: aft.monTitle };
  M.selLog = await js('preview', 'window.__selLog', 3000);
  S.stop(); await Promise.all(L.pend); M.downs = L.downs; M.movesInBin = L.moves.filter(m => HB.inRects(m, bins)).length; M.moveCount = L.moves.length; M.maxMoveX = Math.max(...L.moves.map(m => m.x)); M.minMoveX = Math.min(...L.moves.map(m => m.x));
  let prev = null; M.modeTimeline = []; for (const x of S.s) { const k = (x.mode || '') + '/' + x.live + '/' + x.mt; if (k !== prev) { M.modeTimeline.push({ t: x.t, mode: x.mode, live: x.live, mt: x.mt }); prev = k; } }
  M.flipped = !!(aft.st && aft.st.mode !== 'story'); RES.verdict = M.flipped ? 'fail' : 'pass'; HB.front(H); await H.compShot('pv1_end');
};
exports.paths.PV2 = async function PV2(H) {
  const { c, wait, js, find, findAll, click, hover, RES } = H; HB.place(H); const M = RES.metrics = RES.metrics || {}; const fs = require('fs'), path = require('path');
  await H.waitFor(() => c.PROJECT && H.V('preview'), 60000, 200); await H.waitFor(async () => { const a = await findAll('preview', { css: '.rb-c,.rb-l' }); return Array.isArray(a) && a.length >= 2; }, 45000, 300); await wait(4000); HB.front(H);
  for (let i = 0; i < 2; i++) { const its = await findAll('preview', { css: '.rb-c,.rb-l' }); const it = its[i]; await H.moveTo('preview', it.cx, it.cy, { role: 'expert' }); await wait(250); const pls = await findAll('preview', { css: '.rb-plus' }); const mine = pls.sort((a, b) => Math.hypot(a.cx - it.cx, a.cy - it.cy) - Math.hypot(b.cx - it.cx, b.cy - it.cy))[0]; if (mine) await click('preview', mine.cx, mine.cy, { role: 'expert' }); await wait(700); }
  const it0 = (await findAll('preview', { css: '.rb-c,.rb-l' }))[0]; await click('preview', it0.cx, it0.cy, {}); await wait(1500);
  for (let i = 0; i < 3; i++) { const r = await js('preview', HB.S5_JS, 3000); if (r && r.loop === 'true') break; const lb = await find('preview', { css: '#rmLoop' }); if (lb) { await click('preview', lb.cx, lb.cy, {}); await wait(1200); } }
  const rail = await find('preview', { css: '.r-ri', text: '^旁白' }); await click('preview', rail.cx, rail.cy, {}); await wait(1500);
  const bins = await HB.binRects(H); M.binRects = bins; const L = HB.tap(H); const S = HB.monSampler(H, L); const rb = () => find('preview', { css: '#voRec' }); const mark = (k) => { (M.marks = M.marks || []).push({ t: Date.now() - L.t0, k }); };
  const sn = async k => { const r = await js('preview', HB.S5_JS, 3000); M[k] = r && { mode: r.mode, live: r.live, mt: r.mt, loop: r.loop, vo: r.vo, rec: r.isRec }; };
  await sn('s0_before'); const b = await rb(); await click('preview', b.cx, b.cy, {}); mark('按錄(倒數開始)'); await wait(900); await sn('s1_counting'); await click('preview', b.cx, b.cy, { noDwell: true }); mark('倒數中再按＝取消'); await wait(1500); await sn('s2_after_cancel');
  await click('preview', b.cx, b.cy, {}); mark('再按錄'); await H.waitFor(async () => { const r = await js('preview', HB.S5_JS, 3000); return r && /錄音中/.test(r.vo); }, 10000, 200); await wait(2500); await sn('s3_recording'); await click('preview', b.cx, b.cy, {}); mark('按停止'); await H.waitFor(async () => { const r = await js('preview', HB.S5_JS, 3000); return r && r.isRec === false && !/存檔/.test(r.vo); }, 15000, 250); await wait(1500); await sn('s4_after_stop');
  S.stop(); await Promise.all(L.pend); M.downs = L.downs; M.movesInBin = L.moves.filter(m => HB.inRects(m, bins)).length; M.moveCount = L.moves.length;
  let prev = null; M.modeTimeline = []; for (const x of S.s) { const k = x.mode + '/' + x.live + '/' + x.mt + '/' + x.loop + '/' + x.rec; if (k !== prev) { M.modeTimeline.push({ t: x.t, mode: x.mode, live: x.live, mt: x.mt, loop: x.loop, rec: x.rec, vo: x.vo }); prev = k; } }
  M.toasts = Object.values(H.sample.toasts).map(t => t.tx).slice(-12);
  const bodyHint = await js('preview', "(document.body.innerText.match(/整支[^\\n]{0,30}|錄音[^\\n]{0,30}|模式[^\\n]{0,30}/g)||[]).slice(0,8)", 3000); M.hintTexts = bodyHint;
};
// ==== END P10 ====
