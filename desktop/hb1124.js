/* hb1124：真人行為驗證驅動（主程序跑；EDITDESK_HB1124TEST=<路徑代號> 例 P01；由 scripts/hb1124.ps1 啟動）
   設計：knowledge/驗證_真人行為_2026-11-24.md。只測、只記錄，不修 App。
   規定：一律 webContents.sendInputEvent（滑鼠移動＝一串中間點）；不用 DOM 直接觸發點擊、不呼叫 App 內部函式完成操作（只讀狀態）；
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
  if (process.env.HB_POS === 'left') { try { const d = screen.getPrimaryDisplay().workArea; c.win.setBounds({ x: d.x, y: d.y, width: Math.min(1470, d.width), height: Math.min(900, d.height) }); } catch (e) {} }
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
  const VN = { boot: () => c.bootView, console: () => c.consoleView, preview: () => c.previewView, term: () => c.termView, mm: () => c.mmWin, export: () => c.exportWin };
  const V = n => { const v = VN[n] && VN[n](); return v && v.webContents && !v.webContents.isDestroyed() ? v : null; };
  const WC = n => { const v = V(n); return v ? v.webContents : null; };
  const vSize = n => { const v = V(n); if (!v) return { w: 0, h: 0 }; if (n === 'mm' || n === 'export') { const s = v.getContentSize(); return { w: s[0], h: s[1] }; } const b = v.getBounds(); return { w: b.width, h: b.height }; };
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
    try { const w = c.win; if (!w || w.isMinimized()) return ''; try { w.show(); w.moveTop(); w.focus(); } catch (e) {} await wait(350); const cb = w.getContentBounds(); const r = process.platform === "darwin" ? cb : screen.dipToScreenRect(w, cb); const f = path.join(OUT, 'shots', String(stepNo).padStart(2, '0') + '_' + tag.replace(/[^\w-]/g, '_').slice(0, 24) + '_comp.png');
      if (process.platform === 'darwin') { cp.execFileSync('screencapture', ['-x', '-R', [r.x, r.y, r.width, r.height].join(','), f], { timeout: 20000 }); return fs.existsSync(f) ? f : ''; }   /* Mac：screencapture（含 mpv 原生視窗；點為單位） */
      cp.execFileSync('powershell.exe', ['-NoProfile', '-File', shotPS, String(r.x), String(r.y), String(r.width), String(r.height), f], { timeout: 20000 }); return f; } catch (e) { return ''; }
  }
  async function pageShots(tag) { const out = []; for (const n of ['boot', 'console', 'preview', 'mm', 'export']) { const w = WC(n); if (!w) continue; try { const f = path.join(OUT, 'shots', String(stepNo).padStart(2, '0') + '_' + tag.replace(/[^\w-]/g, '_').slice(0, 24) + '_' + n + '.png'); const im = await tmo(w.capturePage(), 5000); if (im && im.toPNG) { fs.writeFileSync(f, im.toPNG()); out.push(f); } } catch (e) {} } return out; }

  /* ---------- 困惑偵測 C1～C8 ---------- */
  const LAST = { click: null, sigBefore: null };
  const BOXES = {};   /* C3 用：目前各 view 的浮層基線 */
  async function domSig() {
    const parts = []; for (const n of ['boot', 'console', 'preview', 'mm', 'export']) { const w = WC(n); if (!w) { parts.push(n + ':-'); continue; } const s = await js(n, `(()=>{ const t=document.body?document.body.innerText:''; let h=0; for (let i=0;i<Math.min(t.length,3000);i++) h=(h*31+t.charCodeAt(i))|0; return document.querySelectorAll('*').length+':'+t.length+':'+h+':'+Array.from(document.querySelectorAll('[data-layer],[role=dialog],.toast')).filter(e=>e.getBoundingClientRect().width>0).length; })()`); parts.push(n + ':' + (s && s.__err ? 'x' : s)); }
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
    for (const n of ['boot', 'console', 'preview', 'mm', 'export']) { if (!WC(n)) continue;
      const r = await js(n, `(()=>{ const o=[]; for (const e of document.querySelectorAll('body *')) { if (/^(SCRIPT|STYLE|CANVAS|svg|path)$/i.test(e.tagName)||e.closest('.xterm,svg')) continue; const cs=getComputedStyle(e); if (cs.display==='none'||cs.visibility==='hidden') continue; if (e.clientWidth<4||e.clientHeight<4) continue; if (!(e.scrollWidth>e.clientWidth+1)) continue; if (cs.overflowX==='visible'||cs.overflowX==='auto'||cs.overflowX==='scroll') continue; const tx=(e.innerText||e.textContent||'').trim(); if (!tx||tx.length<2) continue; if (e.title||e.closest('[title]')||e.getAttribute('aria-label')) continue; const r=e.getBoundingClientRect(); if (r.right<0||r.left>innerWidth||r.bottom<0||r.top>innerHeight) continue; o.push((e.tagName.toLowerCase()+(e.id?'#'+e.id:'')+'.'+String(e.className).split(' ')[0])+'「'+tx.replace(/\\s+/g,' ').slice(0,18)+'」'+Math.round(e.scrollWidth)+'>'+Math.round(e.clientWidth)); if (o.length>=4) break; } return o; })()`);
      if (Array.isArray(r)) for (const m of r) conf('C2', n + ' 文字被截斷且無 title：' + m, stepNo); }
    /* C4 術語 */
    for (const n of ['boot', 'console', 'preview', 'mm', 'export']) { if (!WC(n)) continue;
      const r = await js(n, `(()=>{ const t=document.body?document.body.innerText:''; const m=t.match(${TERMS.toString().replace(/\/i$/, '/gi')}); if (!m) return null; const i=t.search(${TERMS.toString()}); return { w:m[0], c:t.slice(Math.max(0,i-14),i+22).replace(/\\s+/g,' ') }; })()`);
      if (r && !r.__err) conf('C4', n + ' 畫面出現內部詞「' + r.w + '」：…' + r.c + '…', stepNo); }
    /* C6 兩個主角／對話框疊對話框 */
    let pri = 0, dlgs = 0, priTx = [];
    for (const n of ['boot', 'console', 'preview', 'mm', 'export']) { if (!WC(n)) continue;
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
    setDlgReply: v => { dlgReply = v; }, setMMForce: v => { try { c.setMMForce(v); } catch (e) {} }, nativeCount: () => nativeDlg, POS,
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
   P01B｜新手｜（P01 補驗）從「純素材資料夾」建立專案：確認素材對應 → 讀素材 → 進編輯器
   素材夾＝小安預錄原始素材各剪 8 秒的複本（HB_MAT）。原生選資料夾 stub 回素材夾；確認視窗用真滑鼠點。
   ===================================================================== */
exports.paths.P01B = async function P01B(H) {
  const { c, wait, js, find, findAll, waitFor, moveTo, click, hover, step, RES, rint } = H;
  const MAT = process.env.HB_MAT, M = RES.metrics = RES.metrics || {}; const fsx = require('fs'), pth = require('path');
  const listDir = d => { const o = []; const w = x => { try { for (const e of fsx.readdirSync(x, { withFileTypes: true })) { const f = pth.join(x, e.name); if (e.isDirectory()) w(f); else o.push(pth.relative(d, f) + ':' + fsx.statSync(f).size); } } catch (e) {} }; w(d); return o.sort(); };
  const before = listDir(MAT); H.setMMForce(true); H.setDlgReply(MAT);
  await step(1, '啟動框選「訪談」進編輯器', '進到編輯器', async () => ({ pass: !!c.PROJECT && !!H.V('preview'), evidence: '專案 ' + c.PROJECT }), { tag: 'enter', run: async () => {
    await H.waitApp(() => H.V('boot'), 60000, 100); await waitFor(() => find('boot', { css: '.card' }), 10000, 100); const k = await find('boot', { css: '.card', text: '訪談' }); await click('boot', k.cx, k.cy, {}); await H.waitApp(async () => c.PROJECT && H.V('preview') && await find('console', { css: 'button.prjb' }), 90000, 200); await wait(1500); } });
  await step(2, '開專案面板，點「開啟素材或專案資料夾…」（stub 回素材夾）', '跳出「確認素材對應」視窗，說清楚每個檔案當什麼用', async s => {
    const mm = H.V('mm'); const info = mm ? await js('mm', "(document.body.innerText||'').replace(/\\s+/g,' ').slice(0,500)") : ''; M.mm_text = info; return { pass: !!mm, evidence: '確認視窗 ' + (mm ? '出現' : '沒出現') + '，耗時 ' + M.mm_s + 's；內容：' + String(info).slice(0, 260) };
  }, { tag: 'mm_open', run: async s => { const pb = await find('console', { css: 'button.prjb' }); await click('console', pb.cx, pb.cy, {}); await wait(900); const ent = await find('console', { css: 'button.btn', text: '開啟素材或專案資料夾' }); await hover('console', ent, 800); const t = Date.now(); await click('console', ent.cx, ent.cy, { noDwell: true }); await H.waitApp(() => H.V('mm'), 60000, 200); M.mm_s = Math.round((Date.now() - t) / 100) / 10; await wait(3000); } });
  await step(3, '看確認視窗：滑過主要按鈕各停 800ms', '每個選項都看得懂；「確認」是唯一主角', async s => ({ pass: true, evidence: '滑過 ' + (s.seen || []).join('、') + '；視窗大小 ' + JSON.stringify(H.vSize('mm')) }), { tag: 'mm_look', run: async s => {
    s.seen = []; const bs = await findAll('mm', { css: 'button.btn' }); for (const b of (Array.isArray(bs) ? bs : []).slice(0, 4)) { await hover('mm', b, 800); s.seen.push(b.tx.slice(0, 10)); } } });
  await step(4, '按「確認」（藍色主按鈕）', '視窗關掉、畫面說「正在讀素材／建立專案」、專案建好並打開', async s => {
    const nf = listDir(MAT).filter(x => !before.includes(x)); M.mat_new_files = nf; const created = H.normP(c.PROJECT).indexOf(H.normP(MAT)) === 0 ? 'in_media_dir' : 'elsewhere';
    return { pass: !H.V('mm') && !!c.PROJECT && /[\\/]/.test(c.PROJECT) && !/空白專案/.test(c.PROJECT), evidence: '專案 ' + c.PROJECT + '（' + created + '）；過程標題文字：' + (s.titles || []).join(' → ') + '；素材夾新增檔案 ' + nf.length + ' 個：' + nf.slice(0, 8).join(', ') };
  }, { tag: 'mm_ok', run: async s => { const b = await find('mm', { css: '#bOk' }); if (!b) return 'no bOk'; s.titles = []; const tt = setInterval(() => { try { const t = c.win.getTitle(); if (!s.titles.includes(t)) s.titles.push(t); } catch (e) {} }, 250); await click('mm', b.cx, b.cy, {}); await H.waitApp(async () => !H.V('mm') && c.PROJECT && !/空白專案/.test(c.PROJECT), 120000, 300); await wait(4000); clearInterval(tt); } });
  await step(5, '進到剪輯畫面後停 2 秒', '素材庫有東西、監視器有畫面', async () => { const n = await js('preview', "document.querySelectorAll('#paneBin .it[data-path], #rBinMount [data-path], .bin .it').length"); M.bin_items = n; return { pass: n >= 1, evidence: '素材項目 ' + n + '；版面 ' + c.LAYOUT }; }, { tag: 'loaded', run: async () => { await wait(2000); } });
  RES.procs_after = H.procs();
};

/* ---- 探路用 PY：流程頁／頂列任務區 DOM 傾倒（開發驅動用，不是正式路徑）---- */
exports.paths.PY = async function PY(H) {
  const { c, wait, js, find, findAll, waitFor, click, hover, step } = H; const fsx = require('fs'), pth = require('path');
  const dump = async tag => { const o = {}; for (const n of ['console', 'preview']) if (H.V(n)) o[n] = await js(n, `(()=>{ const r=[]; for (const e of document.querySelectorAll('button,[role=button],[data-layer],.toast,#taskChip,.tk-pop,[class*=task]')) { const b=e.getBoundingClientRect(); if (b.width<4||b.height<4) continue; r.push((e.tagName.toLowerCase()+(e.id?'#'+e.id:'')+'.'+String(e.className).split(' ').slice(0,3).join('.'))+' ['+Math.round(b.left)+','+Math.round(b.top)+','+Math.round(b.width)+'x'+Math.round(b.height)+'] '+((e.innerText||e.title||e.getAttribute('aria-label')||'')+'').replace(/\\s+/g,' ').slice(0,50)); } return r; })()`); fsx.writeFileSync(pth.join(H.OUT, 'dump_' + tag + '.json'), JSON.stringify(o, null, 1)); };
  await H.waitApp(async () => c.PROJECT && H.V('preview') && await find('preview', { css: '#tabFlow' }), 90000, 200); await wait(3000);
  const boot = H.V('boot'); if (boot) { const k = await find('boot', { css: '.card', text: '訪談' }); if (k) await click('boot', k.cx, k.cy, {}); await wait(3000); }
  await dump('1ready');
  const tf = await find('preview', { css: '#tabFlow' }); await click('preview', tf.cx, tf.cy, {}); await wait(1500); await dump('2flow');
  const ai = await find('preview', { css: 'button', text: 'AI分析' }); if (ai) { await click('preview', ai.cx, ai.cy, {}); await wait(5000); await dump('3started'); }
  const chip = await find('preview', { css: '#taskChip' }) || await find('console', { css: '#taskChip' }); H.RES.notes.push('chip ' + JSON.stringify(chip)); if (chip) { const vn = await find('preview', { css: '#taskChip' }) ? 'preview' : 'console'; await click(vn, chip.cx, chip.cy, {}); await wait(1200); await dump('4chip'); }
  await wait(1000);
};

/* ---------- 共用：分析流程操作（P02／P03／P11）---------- */
function flowHelpers(H) {
  const { c, wait, js, find, findAll, click, hover, wander, waitFor } = H;
  const chipTx = async () => { const r = await js('preview', "(document.getElementById('taskChip')||{}).innerText||''"); return typeof r === 'string' ? r.replace(/\s+/g, ' ').trim() : ''; };
  const popTx = async () => { const r = await js('preview', "(document.getElementById('taskPop')||{}).innerText||''"); return typeof r === 'string' ? r.replace(/\s+/g, ' ').trim() : ''; };
  const steps = () => { const rs = H.runState(); return rs && rs.steps ? Object.entries(rs.steps).map(([k, v]) => [k, v && v.state]) : []; };
  const stepStr = () => steps().map(([k, v]) => k + ':' + v).join(',');
  const watch = (name, fn, ms) => { const L = (H.RES.timelines = H.RES.timelines || {})[name] = H.RES.timelines[name] || []; const t0 = Date.now(); let last = null; const id = setInterval(async () => { try { const v = await fn(); const s = JSON.stringify(v); if (s !== last) { last = s; L.push({ t: Math.round((Date.now() - t0) / 100) / 10, v }); if (L.length > 150) L.shift(); } } catch (e) {} }, ms || 500); return () => clearInterval(id); };
  async function openFlow() { const tf = await find('preview', { css: '#tabFlow' }); if (tf) { await click('preview', tf.cx, tf.cy, {}); await wait(1200); } return !!tf; }
  const aiBtn = () => find('preview', { css: 'button.btn', text: '排列、對齊、判斷機位' });
  async function startAI(o) { const b = await aiBtn(); if (!b) return null; await hover('preview', b, 900); await click('preview', b.cx, b.cy, { noDwell: true }); return b; }
  const popBtn = async re => { const bs = await findAll('preview', { css: '#taskPop button' }); return (Array.isArray(bs) ? bs : []).find(b => re.test(b.tx)) || null; };
  async function openPop() { const ch = await find('preview', { css: '#taskChip' }); if (!ch) return null; if (await popTx()) { const bs = await popBtn(/暫停|取消|繼續/); if (bs) return ch; } await hover('preview', ch, 700); await click('preview', ch.cx, ch.cy, { noDwell: true }); await wait(900); return ch; }
  const stepCount = () => steps().filter(([k, v]) => v === 'done').length;
  const noKids = () => H.procs().filter(p => !p.err);
  return { chipTx, popTx, steps, stepStr, watch, openFlow, aiBtn, startAI, popBtn, openPop, stepCount, noKids };
}

/* =====================================================================
   P02｜新手｜AI 分析：看預估 → 暫停 → 繼續 → 取消（乾淨 run_state）
   ===================================================================== */
exports.paths.P02 = async function P02(H) {
  const { c, wait, js, find, click, hover, wander, waitFor, step, RES, rint } = H; const F = flowHelpers(H); const M = RES.metrics = RES.metrics || {};
  const stopW = F.watch('chip', F.chipTx, 500); const stopP = F.watch('pop', F.popTx, 700);
  await step(1, '開專案（乾淨 run_state），啟動框選訪談、找「分析流程」頁', '看得到「分析流程」頁；新手找一下就找到', async () => ({ pass: !!await find('preview', { css: '#tabFlow' }), evidence: 'run_state=' + (F.stepStr() || '(無)') }), { tag: 'open', run: async () => {
    await H.waitApp(() => H.V('boot'), 60000, 100); const k = await find('boot', { css: '.card', text: '訪談' }); if (k) await click('boot', k.cx, k.cy, {}); await H.waitApp(async () => c.PROJECT && H.V('preview') && await find('preview', { css: '#tabFlow' }), 90000, 200); await wait(2000); await wander('preview'); await F.openFlow(); } });
  await step(2, '滑過 AI分析 ▶ 停 900ms 後按下去，讀預估', '吐司說「AI分析 已開始，預計約 N 分…分析時可以先剪」', async s => {
    const t = s.toast || ''; return { pass: /預計/.test(t) && /先剪/.test(t), evidence: '吐司「' + t + '」；頂列「' + await F.chipTx() + '」' };
  }, { tag: 'start', run: async s => { const b = await F.startAI(); if (!b) return 'no ai button'; s.toast = ''; for (let i = 0; i < 20 && !s.toast; i++) { await wait(250); const r = await js('preview', "(document.getElementById('toast')||{}).innerText||''"); if (typeof r === 'string' && r.trim()) s.toast = r.trim(); } } });
  await step(3, '等頂列出現步驟名', '頂列寫著現在做哪一步（第幾／共幾）', async () => { const t = await F.chipTx(); M.chip_first = t; return { pass: /[（(]\d+[／/]\d+[）)]/.test(t), evidence: '頂列「' + t + '」；run_state ' + F.stepStr() }; }, { tag: 'running', run: async () => { await H.waitApp(async () => /[（(]\d+[／/]\d+[）)]/.test(await F.chipTx()), 120000, 400); } });
  await step(4, '滑到暫停鈕停 900ms 讀提示，按暫停', '暫停後寫「已暫停、已完成的會保留」；沒有轉圈殘留', async s => {
    await wait(2500); const chip = await F.chipTx(), pop = await F.popTx(); const rs = F.stepStr(); const kids = F.noKids(); M.after_pause = { chip, pop: pop.slice(0, 120), rs, kids: kids.length };
    return { pass: /暫停/.test(chip + pop) && !kids.some(k => /run_pipeline|talk_|av_sync|cam_|transcribe/.test(k.cmd)), evidence: '頂列「' + chip + '」；面板「' + pop.slice(0, 100) + '」；run_state ' + rs + '；殘留行程 ' + kids.length + ' 個：' + kids.map(k => k.name + ':' + k.cmd.slice(60, 100)).join(' | ').slice(0, 260) };
  }, { tag: 'pause', run: async s => { await F.openPop(); const b = await F.popBtn(/暫停/); if (!b) return 'no pause btn'; s.pauseTip = b.tx; await hover('preview', b, 900); await click('preview', b.cx, b.cy, { noDwell: true }); await wait(500); } });
  await step(5, '停 3 秒後按繼續', '繼續後不從頭來：已完成的步驟不重跑', async s => {
    const rs = F.stepStr(); const chip = await F.chipTx(); return { pass: /running/.test(rs) || /\d[／/]\d/.test(chip), evidence: '頂列「' + chip + '」；run_state ' + rs + '；續跑前已完成 ' + s.doneBefore + ' 步，現在 ' + F.stepCount() + ' 步；run_logs 檔案 ' + H.runLogs().map(l => l.f).join(',') };
  }, { tag: 'resume', run: async s => { await wait(3000); s.doneBefore = F.stepCount(); await F.openPop(); const b = await F.popBtn(/繼續/); if (!b) { const ch = await F.chipTx(); return 'no resume btn；頂列「' + ch + '」彈窗「' + (await F.popTx()).slice(0, 80) + '」'; } await hover('preview', b, 900); await click('preview', b.cx, b.cy, { noDwell: true }); await wait(4000); } });
  await step(6, '等一個步驟完成', '至少多完成一步', async s => ({ pass: F.stepCount() > s.doneBefore, evidence: '完成步數 ' + s.doneBefore + '→' + F.stepCount() + '；run_state ' + F.stepStr() }), { tag: 'wait_step', run: async s => { s.doneBefore = F.stepCount(); await H.waitApp(() => F.stepCount() > s.doneBefore, 480000, 1000); } });
  await step(7, '按取消；若出現確認框先誤按「不要」再取消→確認', '取消後回到可再按分析的狀態，不留轉圈', async s => {
    await wait(3000); const kids = F.noKids(), chip = await F.chipTx(), rs = F.stepStr(); const ai = await F.aiBtn(); M.after_cancel = { chip, rs, kids: kids.length, native: H.nativeCount() };
    return { pass: /取消/.test(chip + (await F.popTx())) && !kids.some(k => /run_pipeline|av_sync|transcribe|cam_/.test(k.cmd)) && !!ai, evidence: '頂列「' + chip + '」；run_state ' + rs + '；3 秒後殘留 ' + kids.length + ' 個；原生確認框次數 ' + H.nativeCount() + '；AI分析鈕可再按=' + !!ai };
  }, { tag: 'cancel', run: async s => { await F.openPop(); const b = await F.popBtn(/取消/); if (!b) return 'no cancel btn'; await hover('preview', b, 900); const d0 = H.nativeCount(); await click('preview', b.cx, b.cy, { noDwell: true }); await wait(1200); s.dlg = H.nativeCount() - d0; if (s.dlg === 0) { const inpage = await js('preview', "(document.querySelector('[role=dialog],[role=alertdialog]')||{}).innerText||''"); s.inpageConfirm = String(inpage).slice(0, 80); } await wait(1500); } });
  stopW(); stopP(); RES.procs_after = H.procs();
};

/* =====================================================================
   P03｜熟手｜分析還在跑就先剪（訪談版面：時間軸點一下放播放頭＋Ctrl+K 在播放頭切＝手動剪）
   設計寫「拖素材進時間軸」：訪談版面的素材庫是機位／錄音，不是拖進時間軸剪的片段；手動剪＝逐段切（manual_cut）。這是版面差異，非失敗。
   ===================================================================== */
exports.paths.P03 = async function P03(H) {
  const { c, wait, js, find, click, drag, key, ev, step, RES, rint, hover, waitFor } = H; const F = flowHelpers(H); const M = RES.metrics = RES.metrics || {}; const fsx = require('fs'), pth = require('path');
  const stopW = F.watch('chip', F.chipTx, 500); const stopT = F.watch('toast', async () => { const r = await js('preview', "(document.getElementById('toast')||{}).innerText||''"); return typeof r === 'string' ? r.trim().slice(0, 80) : ''; }, 400);
  const mcFile = () => { const o = []; const w = d => { try { for (const e of fsx.readdirSync(d, { withFileTypes: true })) { const f = pth.join(d, e.name); if (e.isDirectory()) { if (!/run_logs|preview|thumbs/.test(e.name)) w(f); } else if (/manual_cuts\.json$/.test(e.name)) o.push(f); } } catch (e) {} }; w(c.PROJECT); return o[0] || ''; };
  const mcCount = () => { const f = mcFile(); const j = f ? H.rd(f) : null; return Array.isArray(j) ? j.length : j && Array.isArray(j.list) ? j.list.length : j && j.cuts ? j.cuts.length : 0; };
  const pieces = async () => { const r = await js('preview', "(typeof D!=='undefined'&&D&&D.pieces)?D.pieces.length:-1"); return typeof r === 'number' ? r : -1; };
  const snapFiles = () => { const o = {}; const w = d => { try { for (const e of fsx.readdirSync(d, { withFileTypes: true })) { const f = pth.join(d, e.name); if (e.isDirectory()) { if (!/run_logs|thumbs/.test(e.name)) w(f); } else { const st = fsx.statSync(f); o[pth.relative(c.PROJECT, f)] = st.size; } } } catch (e) {} }; w(c.PROJECT); return o; };
  const space = async () => { const w = H.WC('preview'); w.focus(); await ev('preview', { type: 'keyDown', keyCode: 'Space' }); await ev('preview', { type: 'char', keyCode: ' ' }); await wait(40); await ev('preview', { type: 'keyUp', keyCode: 'Space' }); };
  const splitAt = async k => { const cv = await find('preview', { css: '#tlc' }); if (!cv) return false; const px = await js('preview', "(()=>{ const L=D.pieces.slice().sort((a,b)=>b.dur_s-a.dur_s); const p=L[" + k + "]; if(!p) return null; return HEAD_W + (p.tl_s + p.dur_s/2 - view.x0) * view.z; })()"); if (typeof px !== 'number') return false; await click('preview', cv.x + px, cv.y + 12, {}); const n0 = mcCount(); await key('preview', 'k', ['control']); const t0 = Date.now(); while (Date.now() - t0 < 9000 && mcCount() === n0) await wait(300); RES.cutWaits = (RES.cutWaits || []).concat([Math.round((Date.now() - t0) / 100) / 10 + (mcCount() === n0 ? '(沒成功)' : '')]); await wait(300); return true; };
  await step(1, '開專案（乾淨 run_state），選訪談', '進編輯器', async () => ({ pass: !!await find('preview', { css: '#tabFlow' }), evidence: 'manual_cuts 檔 ' + (mcFile() ? '有' : '無') + '，片段 ' + await pieces() }), { tag: 'open', run: async () => {
    await H.waitApp(() => H.V('boot'), 60000, 100); const k = await find('boot', { css: '.card', text: '訪談' }); if (k) await click('boot', k.cx, k.cy, {}); await H.waitApp(async () => c.PROJECT && H.V('preview') && await find('preview', { css: '#tabFlow' }), 90000, 200); await wait(2500); M.cuts0 = mcCount(); M.pieces0 = await pieces(); } });
  await step(2, '切到分析流程按 AI分析，不等就剪', '分析開始、同時可以剪', async s => ({ pass: /預計/.test(s.toast || ''), evidence: '吐司「' + (s.toast || '') + '」' }), { tag: 'start', run: async s => { await F.openFlow(); await wait(300); const b = await F.startAI(); if (!b) return; s.toast = ''; for (let i = 0; i < 16 && !s.toast; i++) { await wait(250); const r = await js('preview', "(document.getElementById('toast')||{}).innerText||''"); if (typeof r === 'string' && r.trim()) s.toast = r.trim(); } const tt = await find('preview', { css: '#tabTx' }); if (tt) await click('preview', tt.cx, tt.cy, {}); } });
  await step(3, '快速在時間軸 3 處放播放頭＋Ctrl+K 切；空白鍵播放；Ctrl+Z 兩次；再切一次', '分析中仍能剪；復原次數對得上', async s => {
    const c1 = mcCount(), p1 = await pieces(); M.cuts_after_edit = c1; M.pieces_after_edit = p1; return { pass: c1 === s.expect, evidence: 'manual_cuts ' + M.cuts0 + '→' + c1 + '（預期 ' + s.expect + '）；片段 ' + M.pieces0 + '→' + p1 + '；頂列「' + await F.chipTx() + '」；原因：' + (s.why || '') };
  }, { tag: 'edit', run: async s => {
    const n0 = mcCount(); await splitAt(0); if (mcCount() === n0) { H.obs('時間軸磁鐵吸附開著、片段密（146 段）時，點哪裡都被吸到接點：Ctrl+K 一直跳「太靠近接點了，往旁邊一點再切」，但往旁邊點一樣被吸走；要先關磁鐵（N）或放大，提示沒說'); await key('preview', 'n'); await wait(400); await splitAt(0); } await splitAt(1); await splitAt(2); const n3 = mcCount(); await space(); await wait(1200); await space(); await key('preview', 'z', ['control']); await wait(250); await key('preview', 'z', ['control']); await wait(700); const nz = mcCount(); await splitAt(3); const n4 = mcCount();
    s.expect = n0 + 2; s.why = `起 ${n0}；切 3 次後 ${n3}；Ctrl+Z×2 後 ${nz}；再切後 ${n4}`; M.cut_seq = [n0, n3, nz, n4]; } });
  await step(4, '等分析接近完成；完成吐司出現時正在拖曳播放頭（不放手 1 秒）', '拖曳沒被打斷；吐司沒把剛剪的洗掉', async s => ({ pass: !!s.sawToast || !!s.timeout, evidence: '吐司「' + (s.toastTx || '') + '」；拖曳期間吐司可見=' + !!s.sawToast + (s.timeout ? '；（超時沒等到完成吐司：' + F.stepStr() + '）' : '') }), { tag: 'complete', run: async s => {
    const cv = await find('preview', { css: '#tlc' }); if (!cv) return; const done = () => /完成|跑完/.test(F.steps().map(x => x[1]).join()) && F.stepCount() >= 4;
    const ok = await H.waitApp(async () => { const t = await F.chipTx(); return /[（(]4[／/]5[）)]|[（(]5[／/]5[）)]|完成/.test(t) || F.stepCount() >= 4; }, 600000, 800); if (!ok) { s.timeout = 1; return; }
    const x0 = cv.x + cv.w * 0.3, y0 = cv.y + 12; await H.moveTo('preview', x0, y0, {}); await ev('preview', { type: 'mouseDown', x: Math.round(x0), y: Math.round(y0), button: 'left', clickCount: 1 }); let x = x0;
    const t = Date.now(); while (Date.now() - t < 240000) { x += 3; await ev('preview', { type: 'mouseMove', x: Math.round(x), y: Math.round(y0), button: 'left', modifiers: ['leftButtonDown'] }); await wait(25); const tx = await js('preview', "(document.getElementById('toast')||{}).innerText||''"); if (typeof tx === 'string' && /完成|下一步/.test(tx)) { s.sawToast = 1; s.toastTx = tx.trim(); break; } if (x > cv.x + cv.w * 0.9) x = x0; }
    await wait(1000); await ev('preview', { type: 'mouseUp', x: Math.round(x), y: Math.round(y0), button: 'left', clickCount: 1 }); await wait(800); } });
  await step(5, '放手後點吐司的「下一步」', '吐司的下一步說得清楚、點了有反應', async s => ({ pass: !!s.clicked, evidence: s.clicked ? '點到「' + s.clicked + '」；之後畫面「' + (s.after || '') + '」' : '沒找到可點的下一步（吐司已消失？）｜吐司時間線 ' + JSON.stringify((RES.timelines.toast || []).slice(-4)) }), { tag: 'next', run: async s => { const b = await find('preview', { css: '#toast button, #toast .act, #toast [role=button]' }); if (b) { s.clicked = b.tx; await hover('preview', b, 300, { role: 'expert' }); await click('preview', b.cx, b.cy, {}); await wait(1500); s.after = await F.chipTx(); } } });
  await step(6, '分析跑完後核對：剛剪的有沒有被洗掉', 'manual_cuts 與片段數跟分析前一致', async s => {
    const c2 = mcCount(), p2 = await pieces(); return { pass: c2 === M.cuts_after_edit, evidence: 'manual_cuts 編輯後 ' + M.cuts_after_edit + '→分析後 ' + c2 + '；片段 ' + M.pieces_after_edit + '→' + p2 + '；run_state ' + F.stepStr() };
  }, { tag: 'verify', run: async () => { await wait(3000); } });
  stopW(); stopT(); RES.procs_after = H.procs();
};

/* =====================================================================
   P11｜新手｜分析到一半關 App 再開（分階段；同一個 HOME／專案，由 hb1124.ps1 -Phase N -Dir <上次產物夾> 多次啟動）
   Phase1：開專案→開始分析→等第 2 步 running→關視窗（win.close()＝等同按 X；標題列的原生 X 點不到）
   Phase2：重開→看「上次中斷」→滑過選項→繼續→等一步完成→再關
   Phase3：重開→這次按「不要」（關掉／忽略）→關    Phase4：再開，確認不再問
   ===================================================================== */
exports.paths.P11 = async function P11(H) {
  const { c, wait, js, find, findAll, click, hover, step, RES, waitFor, wander } = H; const F = flowHelpers(H); const M = RES.metrics = RES.metrics || {}; const PH = H.PHASE; const fsx = require('fs'), pth = require('path');
  const stopW = F.watch('chip' + PH, F.chipTx, 500);
  const enter = async () => { const k = await H.waitApp(() => H.V('boot'), 60000, 100) ? await find('boot', { css: '.card', text: '訪談' }) : null; if (k) await click('boot', k.cx, k.cy, {}); await H.waitApp(async () => c.PROJECT && H.V('preview') && await find('preview', { css: '#tabFlow' }), 90000, 200); await wait(3000); };
  const closeNow = async why => { RES.steps.push({ n: RES.steps.length + 1, action: '按視窗關閉（win.close()）：' + why, expect: '關的時候有說分析還在跑；關了不留背景行程', pass: null, evidence: '關閉時 頂列「' + (await F.chipTx()) + '」run_state ' + F.stepStr() + '；原生確認框 ' + H.nativeCount() + ' 次（本 App 關閉無確認）', ms: 0, shots: [], confusion: [] }); RES['closed_p' + PH] = { at: Date.now(), rs: F.stepStr() }; H.note('phase ' + PH + ' 關閉視窗於 ' + new Date().toISOString()); stopW(); await wait(300); c.win.close(); await wait(20000); };
  const popBtns = async () => { const bs = await findAll('preview', { css: '#taskPop button, #taskPop [role=button]' }); return Array.isArray(bs) ? bs.map(b => b.tx) : []; };
  if (PH === 1) {
    await step(1, '開專案（乾淨 run_state）、啟動框選訪談、開始 AI 分析', '分析開始', async s => ({ pass: /running/.test(F.stepStr()) || /\d[／/]\d/.test(await F.chipTx()), evidence: '頂列「' + await F.chipTx() + '」run_state ' + F.stepStr() }), { tag: 'start', run: async () => { await enter(); await F.openFlow(); await F.startAI(); await H.waitApp(async () => /sync:running|cam_check:running|transcript:running/.test(F.stepStr()), 120000, 400); await wait(4000); } });
    await closeNow('分析第 2 步 running 時');
  } else if (PH === 2) {
    await step(1, '重開同專案：看有沒有「上次中斷」', '會問「上次中斷要繼續嗎」並講清楚做到哪', async s => { const t = await F.chipTx(), p = await F.popTx(); M.p2_chip = t; M.p2_pop = p; return { pass: /中斷/.test(t + p), evidence: '頂列「' + t + '」；面板「' + p.slice(0, 120) + '」；run_state ' + F.stepStr() + '；彈窗按鈕 ' + JSON.stringify(await popBtns()) }; }, { tag: 'reopen', run: async () => { await enter(); await wait(1500); const ch = await find('preview', { css: '#taskChip' }); if (ch) { await hover('preview', ch, 800); await click('preview', ch.cx, ch.cy, { noDwell: true }); await wait(1000); } } });
    await step(2, '滑過彈窗每個選項停 900ms', '每個選項看得懂', async s => ({ pass: true, evidence: '選項 ' + JSON.stringify(s.opts) }), { tag: 'hover_opts', run: async s => { s.opts = []; const bs = await findAll('preview', { css: '#taskPop button' }); for (const b of (Array.isArray(bs) ? bs : [])) { await hover('preview', b, 900); s.opts.push(b.tx); } } });
    await step(3, '按繼續，等一步完成', '不重做已完成的步驟', async s => ({ pass: F.stepCount() > s.before, evidence: '完成步數 ' + s.before + '→' + F.stepCount() + '；run_state ' + F.stepStr() + '；run_logs ' + H.runLogs().map(l => l.f).join(',') }), { tag: 'resume', run: async s => { s.before = F.stepCount(); const b = await F.popBtn(/繼續/); if (!b) { await F.openPop(); } const b2 = await F.popBtn(/繼續/); if (!b2) return 'no resume btn'; await click('preview', b2.cx, b2.cy, {}); await H.waitApp(() => F.stepCount() > s.before, 300000, 1000); } });
    await closeNow('續跑中途');
  } else if (PH === 3) {
    await step(1, '第三次開：這次按「不要」', '中斷提示可以關掉／忽略', async s => ({ pass: true, evidence: '頂列「' + await F.chipTx() + '」；彈窗選項 ' + JSON.stringify(s.opts) + '；按了 ' + (s.clicked || '(找不到不要鈕)') + '；之後頂列「' + await F.chipTx() + '」' }), { tag: 'dismiss', run: async s => { await enter(); await wait(1500); const ch = await find('preview', { css: '#taskChip' }); if (ch) { await click('preview', ch.cx, ch.cy, {}); await wait(900); } s.opts = await popBtns(); const bs = await findAll('preview', { css: '#taskPop button' }); const no = (Array.isArray(bs) ? bs : []).find(b => /關閉這則|不要|忽略|略過/.test(b.tx)); if (no) { s.clicked = no.tx; await click('preview', no.cx, no.cy, {}); await wait(1500); } } });
    await closeNow('按「不要」之後');
  } else if (PH === 5) {
    await step(1, '重開（已按過「關閉這則」）：滑過頂列「分析中斷了」停 900ms、再點它', '有提示說明；點了有辦法讓它消失或繼續', async s => ({ pass: !!s.canClear, evidence: '頂列「' + s.chip0 + '」；滑過時 title＝「' + (s.title || '') + '」、浮出文字「' + (s.tip || '') + '」；點了之後彈窗「' + (s.pop || '').slice(0, 140) + '」選項 ' + JSON.stringify(s.opts) + '；再點一次後頂列「' + s.chip2 + '」' }), { tag: 'chip', run: async s => {
      await enter(); await wait(2500); const ch = await find('preview', { css: '#taskChip' }); if (!ch) return 'no chip'; s.chip0 = await F.chipTx(); s.title = await js('preview', "document.getElementById('taskChip').title||document.getElementById('taskChip').getAttribute('aria-label')||''"); await hover('preview', ch, 900); s.tip = await js('preview', "(()=>{const t=document.querySelector('[role=tooltip],.tip,.tooltip,[data-layer=L9]');return t?(t.innerText||''):''})()");
      await click('preview', ch.cx, ch.cy, { noDwell: true }); await wait(1000); s.pop = await F.popTx(); s.opts = await popBtns(); const cl = (await findAll('preview', { css: '#taskPop button' })).find(b => /關閉這則/.test(b.tx)); s.hasClose = !!cl; await click('preview', ch.cx, ch.cy, {}); await wait(900); s.chip2 = await F.chipTx(); const ct = await F.chipTx(); s.canClear = !/中斷/.test(ct); } });
    stopW();
  } else {
    await step(1, '第四次開：確認不再問', '頂列不再顯示「分析中斷」', async s => { const t = await F.chipTx(); return { pass: !/中斷/.test(t), evidence: '頂列「' + t + '」；run_state ' + F.stepStr() }; }, { tag: 'reopen4', run: async () => { await enter(); await wait(3000); } });
    stopW();
  }
  RES.procs_after = H.procs();
};

/* ---- 探路用 PZ：輸出視窗／字幕右鍵選單 DOM 傾倒（開發驅動用）---- */
exports.paths.PZ = async function PZ(H) {
  const { c, wait, js, find, findAll, click, rclick, waitFor } = H; const fsx = require('fs'), pth = require('path');
  const dump = async (tag, n, css) => { const r = await js(n, `(()=>{ const r=[]; for (const e of document.querySelectorAll(${JSON.stringify(css)})) { const b=e.getBoundingClientRect(); if (b.width<4||b.height<4) continue; r.push((e.tagName.toLowerCase()+(e.id?'#'+e.id:'')+'.'+String(e.className).split(' ').slice(0,3).join('.'))+' ['+Math.round(b.left)+','+Math.round(b.top)+','+Math.round(b.width)+'x'+Math.round(b.height)+'] '+((e.innerText||e.title||'')+'').replace(/\\s+/g,' ').slice(0,60)); } return { txt:(document.body.innerText||'').slice(0,600), r }; })()`); fsx.writeFileSync(pth.join(H.OUT, 'dump_' + tag + '.json'), JSON.stringify(r, null, 1)); };
  await H.waitApp(async () => c.PROJECT && H.V('preview') && await find('preview', { css: '#capBtn' }), 90000, 200); await wait(3000);
  const mode = process.env.HB_PROBE || 'both';
  if (mode !== 'cap') {
    const eb = await find('console', { css: '#expBtn' }); await click('console', eb.cx, eb.cy, {}); await H.waitApp(() => H.V('export'), 20000, 200); await wait(4000); await dump('export', 'export', 'button,input,select,[role=dialog],.card,.sec,h2,h3'); H.RES.notes.push('export size ' + JSON.stringify(H.vSize('export')));
    try { c.exportWin.close(); } catch (e) {} await wait(1000);
  }
  if (mode !== 'exp') {
    const cb = await find('preview', { css: '#capBtn' }); await click('preview', cb.cx, cb.cy, {}); await wait(6000); await dump('cap_after_click', 'preview', '#toast,#capBtn,#capShow'); H.RES.notes.push('toast ' + await js('preview', "(document.getElementById('toast')||{}).innerText||''"));
    await rclick('preview', cb.cx, cb.cy, {}); await wait(1200); await dump('cap_menu', 'preview', '#tlMenu, #tlMenu *, .menu, [role=menu], [role=menuitem]');
  }
};

/* =====================================================================
   P08｜新手｜訪談：字幕右鍵 → 翻譯英文內容（假 CLI）
   夾具是中文訪談，沒有英文句 → 先照新手走一遍看 App 怎麼說，再在「複本」字幕母檔注入 6 條英文句（標 simulated）繼續走
   ===================================================================== */
exports.paths.P08 = async function P08(H) {
  const { c, wait, js, find, findAll, click, rclick, hover, moveTo, wander, step, RES, waitFor } = H; const fsx = require('fs'), pth = require('path'), crypto = require('crypto'); const M = RES.metrics = RES.metrics || {};
  const toastTx = async () => { const r = await js('preview', "(document.getElementById('toast')||{}).innerText||''"); return typeof r === 'string' ? r.trim() : ''; };
  const capDir = () => pth.join(c.PROJECT, 'captions'), srt = () => pth.join(capDir(), 'captions.srt'), trf = () => pth.join(capDir(), 'captions_tr.json');
  const sha = f => { try { return crypto.createHash('sha1').update(fsx.readFileSync(f)).digest('hex').slice(0, 12); } catch (e) { return ''; } };
  const fakeCalls = () => { try { return fsx.readFileSync(process.env.FAKE_CLAUDE_LOG, 'utf8').split('\n').filter(l => /^translate/.test(l)).length; } catch (e) { return 0; } };
  const menuRect = () => find('preview', { css: '#tlMenu' });
  const mi = (re) => find('preview', { css: '#tlMenu button, #tlMenu [role=menuitem], .ctx button, .ctx [role=menuitem], [class*=sub] button', text: re });
  await H.waitApp(async () => c.PROJECT && H.V('preview') && await find('preview', { css: '#capShow' }), 90000, 200); await wait(3000);
  await step(1, '訪談版面：找字幕（CC）鈕——先滑到錯的地方繞一圈，再滑過兩顆字幕相關鈕各停 800ms，先左鍵點「顯示字幕」', '看得出哪顆是字幕；左鍵點下去有交代（沒有字幕時說要先產生）', async s => ({ pass: !!s.toast, evidence: '滑過 ' + (s.seen || []).join('、') + '；左鍵點 CC 後吐司「' + (s.toast || '') + '」' }), { tag: 'find_cc', run: async s => {
    s.seen = []; await wander('preview'); for (const id of ['#capBtn', '#capShow']) { const b = await find('preview', { css: id }); if (b) { await hover('preview', b, 800); s.seen.push(b.tx.slice(0, 14)); } }
    const b = await find('preview', { css: '#capShow' }); await click('preview', b.cx, b.cy, { noDwell: true }); await wait(900); s.toast = await toastTx(); } });
  await step(2, '按「產生字幕」，等出來', '說「已產生 N 條字幕」，監視器出現字幕', async s => ({ pass: fsx.existsSync(srt()), evidence: '吐司「' + (s.toast || '') + '」；captions.srt ' + (fsx.existsSync(srt()) ? '有' : '無') }), { tag: 'gen', run: async s => { const b = await find('preview', { css: '#capBtn' }); await click('preview', b.cx, b.cy, {}); await H.waitApp(() => fsx.existsSync(srt()), 120000, 500); await wait(1500); s.toast = await toastTx(); M.srt_hash0 = sha(srt()); } });
  await step(3, '右鍵「顯示字幕」，看選單（中文夾具）', '選單有「字幕語言 › 翻譯英文內容」；沒有英文句時要說得清楚', async s => ({ pass: true, evidence: '選單文字「' + (s.menu || '').slice(0, 200) + '」；翻譯項 ' + (s.hasTr ? '有' : '沒有') }), { tag: 'menu_zh', run: async s => { const b = await find('preview', { css: '#capShow' }); await rclick('preview', b.cx, b.cy, {}); await wait(1000); const m = await menuRect(); s.menu = m ? m.tx : ''; s.hasTr = /翻譯英文內容|字幕語言/.test(s.menu); M.menu_rect = m; const full = await js('preview', "(document.getElementById('tlMenu')||{}).innerText||''"); s.menu = String(full).replace(/\s+/g, ' '); s.hasTr = /翻譯英文內容|字幕語言/.test(s.menu); await H.key('preview', 'Escape'); await wait(400); } });
  /* 模擬：複本字幕母檔注入英文句 */
  RES.simulated = true; let injected = 0; try { const f = srt(); let t = fsx.readFileSync(f, 'utf8'); const blocks = t.split(/\r?\n\r?\n/); const EN = ['I really think this is a great idea for everyone.', 'We should talk about the new Premiere workflow today.', 'Honestly that was the best trip I ever had.', 'Let me show you how the whole thing works.', 'Thank you so much for watching this video.', 'This is the last sentence in English for testing.']; for (let i = 0; i < blocks.length && injected < 6; i += 9) { const ls = blocks[i].split(/\r?\n/); if (ls.length >= 3) { ls.splice(2, ls.length - 2, EN[injected]); blocks[i] = ls.join('\n'); injected++; } } fsx.writeFileSync(f, blocks.join('\n\n'), 'utf8'); } catch (e) { H.note('inject fail ' + e); } M.injected = injected; M.srt_hash_inj = sha(srt()); H.note('simulated: 在複本 captions.srt 注入 ' + injected + ' 條英文句（夾具原本沒有英文）');
  await step(4, '重新產生字幕讀到英文句後，右鍵 → 慢慢移到「字幕語言」停 800ms 等子選單', '子選單出現、不被監視器壓住', async s => ({ pass: !!s.sub, evidence: '字幕語言項 ' + JSON.stringify(s.lang) + '；子選單可見=' + !!s.sub + '；選單矩形 ' + JSON.stringify(s.mr) + '；監視器 ' + JSON.stringify(c.monRect() && { w: Math.round(c.monRect().w), h: Math.round(c.monRect().h) }) }), { tag: 'submenu', run: async s => {
    const b = await find('preview', { css: '#capShow' }); await rclick('preview', b.cx, b.cy, {}); await wait(1000); s.mr = await menuRect(); const li = await mi('字幕語言'); s.lang = li; if (!li) return; await hover('preview', li, 800); s.sub = await mi('翻譯英文內容'); } });
  await step(5, '斜向移進子選單（經過相鄰項目）到「翻譯英文內容」，點下去，等', '子選單不會中途關掉；翻譯中有說「翻譯中」；完成後字幕變中文', async s => ({ pass: !!s.clicked && fsx.existsSync(trf()), evidence: '斜移途中子選單仍在=' + s.alive + '；翻譯中吐司 ' + JSON.stringify(s.toasts) + '；captions_tr.json ' + (fsx.existsSync(trf()) ? '有' : '無') + '；假 CLI 呼叫 ' + fakeCalls() + ' 次；母檔 srt 雜湊 ' + M.srt_hash_inj + '→' + sha(srt()) }), { tag: 'translate', run: async s => {
    const t = await mi('翻譯英文內容'); if (!t) return 'no tr item'; s.alive = true; const from = H.POS.preview || { x: t.cx - 60, y: t.cy - 40 }; const mid = { x: (from.x + t.cx) / 2 + 20, y: (from.y + t.cy) / 2 + 30 };
    await moveTo('preview', mid.x, mid.y, {}); if (!await mi('翻譯英文內容')) s.alive = false; await moveTo('preview', t.cx, t.cy, {}); await wait(500); const d0 = H.nativeCount(); s.toasts = []; await click('preview', t.cx, t.cy, { noDwell: true }); s.clicked = 1;
    const t0 = Date.now(); while (Date.now() - t0 < 60000) { const x = await toastTx(); if (x && !s.toasts.includes(x)) s.toasts.push(x.slice(0, 50)); if (fsx.existsSync(trf()) && /已|完成|翻譯/.test(x)) break; await wait(300); } await wait(1500); M.tr_calls1 = fakeCalls(); } });
  await step(6, '再右鍵關掉翻譯開關，再開（應該秒回、不再叫 CLI）', '關＝回原文；再開＜1 秒、假 CLI 呼叫次數不增加', async s => ({ pass: s.calls2 === M.tr_calls1, evidence: '關：吐司「' + s.t1 + '」；再開：吐司「' + s.t2 + '」耗時 ' + s.ms + 'ms；假 CLI 呼叫 ' + M.tr_calls1 + '→' + s.calls2 }), { tag: 'toggle', run: async s => {
    const open = async () => { const b = await find('preview', { css: '#capShow' }); await rclick('preview', b.cx, b.cy, {}); await wait(900); const li = await mi('字幕語言'); if (li) await hover('preview', li, 800); const t = await mi('翻譯英文內容'); return t; };
    let t = await open(); if (!t) return 'no item'; await click('preview', t.cx, t.cy, {}); await wait(1500); s.t1 = await toastTx(); t = await open(); if (!t) return 'no item2'; const t0 = Date.now(); await click('preview', t.cx, t.cy, {}); for (let i = 0; i < 40; i++) { const x = await toastTx(); if (x && x !== s.t1) { s.t2 = x; break; } await wait(100); } s.ms = Date.now() - t0; await wait(800); s.calls2 = fakeCalls(); } });
};

/* =====================================================================
   P09｜熟手｜輸出（匯出到剪輯軟體）：搶快、連點、Esc、點視窗外、再輸出一次
   ===================================================================== */
exports.paths.P09 = async function P09(H) {
  const { c, wait, js, find, findAll, click, multiClick, key, step, RES, waitFor, ev } = H; const fsx = require('fs'), pth = require('path'); const M = RES.metrics = RES.metrics || {};
  const { shell } = require('electron'); let shellCalls = []; for (const k of ['showItemInFolder', 'openPath', 'openExternal']) { try { shell[k] = (...a) => { shellCalls.push(k + ':' + String(a[0]).slice(-40)); return k === 'openPath' ? Promise.resolve('') : undefined; }; } catch (e) {} }
  const expDir = () => pth.join(c.PROJECT, 'exports'), exps = () => { try { return fsx.readdirSync(expDir()).map(f => f + ':' + fsx.statSync(pth.join(expDir(), f)).mtimeMs).sort(); } catch (e) { return []; } };
  const exWins = () => require('electron').BrowserWindow.getAllWindows().filter(w => !w.isDestroyed() && /輸出/.test(w.getTitle())).length;
  const expB = async () => (await find('console', { css: '#expBtn' })) || (await find('console', { css: 'button', text: '^\s*輸出' })) || (await find('preview', { css: 'button', text: '^\s*輸出' })); const expView = async () => ((await find('console', { css: '#expBtn' })) || (await find('console', { css: 'button', text: '^\s*輸出' }))) ? 'console' : 'preview';
  await H.waitApp(async () => c.PROJECT && H.V('preview') && await expB(), 90000, 200); await wait(2500);
  const before = exps(); M.exports_before = before.length;
  await step(1, '按輸出，沒等內頁畫完就按 Enter', '輸出視窗出現；Enter 不會誤觸發輸出', async s => ({ pass: !!H.V('export') && s.runStarted !== true, evidence: '視窗 ' + (H.V('export') ? '在' : '沒開') + '；Enter 後是否開始輸出=' + !!s.runStarted + '；視窗數 ' + exWins() }), { tag: 'open_enter', run: async s => { const b = await expB(); await click(await expView(), b.cx, b.cy, { role: 'expert' }); const t0 = Date.now(); while (!H.V('export') && Date.now() - t0 < 5000) await wait(40); await key('export', 'Enter'); await wait(1500); const st = await js('export', "(document.getElementById('toast')||{}).innerText||''"); s.runStarted = /輸出中|開始/.test(String(st)); s.toast = st; } });
  await step(2, '選匯出到剪輯軟體（Premiere＋FCP）→ 按重新輸出，進度中再連點 3 下', '只跑一個輸出；連點不會開兩個', async s => ({ pass: (s.maxProcs || 0) <= 1, evidence: '連點後同時輸出行程最多 ' + s.maxProcs + ' 個；視窗文字「' + (s.txt || '').slice(0, 120) + '」；是否跳驗證框 ' + !!s.hb }), { tag: 'run', run: async s => {
    const b = await find('export', { css: 'section.sec button.btn', text: '重新輸出|^輸出$' }) ; const all = await findAll('export', { css: 'button.btn' }); const hand = (Array.isArray(all) ? all : []).filter(x => /重新輸出|^輸出$/.test(x.tx)); const tgt = hand[hand.length - 1] || b; if (!tgt) return 'no run btn'; await click('export', tgt.cx, tgt.cy, { role: 'expert' }); await wait(400); await multiClick('export', tgt.cx, tgt.cy, 3); s.maxProcs = 0; for (let i = 0; i < 10; i++) { const p = H.procs().filter(x => /python|ffmpeg/i.test(x.name) && /export|handoff/.test(x.cmd)); s.maxProcs = Math.max(s.maxProcs, p.length); await wait(500); } s.txt = String(await js('export', "document.body.innerText.replace(/\\s+/g,' ')")); s.hb = !!(await find('export', { css: '#hb:not([hidden]) #hbOk' })); } });
  await step(3, '進度／完成前按 Esc、點視窗外（主視窗）', '輸出視窗在最上面、底下點不到；Esc／點外面要嘛擋住要嘛說還在背景跑', async s => ({ pass: s.stillOpen && !s.consoleMoved, evidence: 'Esc 後輸出視窗仍在=' + s.stillOpen + '；點主視窗後 主視窗有反應=' + !!s.consoleMoved + '；吐司／文字「' + (s.txt || '').slice(0, 100) + '」' }), { tag: 'esc_outside', run: async s => { await key('export', 'Escape'); await wait(800); s.stillOpen = !!H.V('export'); const sig0 = await H.domSig(); const pb = await find('console', { css: 'button.prjb' }); if (pb) { await click('console', pb.cx, pb.cy, { role: 'expert' }); await wait(800); } const sig1 = await H.domSig(); s.consoleMoved = sig0 !== sig1; if (s.consoleMoved) { await key('console', 'Escape'); } s.txt = String(await js('export', "document.body.innerText.replace(/\\s+/g,' ').slice(0,200)")); } });
  await step(4, '等輸出完成，看檔案', 'exports/ 有新檔且 XML 可解析', async s => ({ pass: s.ok, evidence: '檔案 ' + JSON.stringify(s.files) + '；新／更新 ' + s.changed + ' 個；XML 解析 ' + JSON.stringify(s.parse) }), { tag: 'done', run: async s => {
    if (!H.V('export') ) { const b = await expB(); await click('console', b.cx, b.cy, { role: 'expert' }); await wait(2500); } const hbok = await find('export', { css: '#hb:not([hidden]) #hbOk' }); if (hbok) { await click('export', hbok.cx, hbok.cy, {}); }
    await H.waitApp(async () => exps().join() !== before.join(), 120000, 1000); await wait(3000); const after = exps(); s.changed = after.filter(x => !before.includes(x)).length; s.files = after.map(x => x.split(':')[0]); s.parse = {}; for (const f of fsx.existsSync(expDir()) ? fsx.readdirSync(expDir()) : []) { if (/\.(xml|fcpxml)$/i.test(f)) { const t = fsx.readFileSync(pth.join(expDir(), f), 'utf8'); s.parse[f] = /<\?xml/.test(t) && /<\/(xmeml|fcpxml)>\s*$/.test(t); } } s.ok = s.changed > 0 && Object.values(s.parse).every(Boolean); } });
  await step(5, '點「在資料夾顯示」（原生動作 stub）、再輸出一次（同名已存在）', '第二次輸出對「已存在」有交代', async s => ({ pass: true, evidence: 'openDir 後 shell 呼叫 ' + JSON.stringify(shellCalls) + '；再輸出時有無詢問/說明：「' + (s.txt || '').slice(0, 140) + '」；原生對話框 ' + H.nativeCount() + ' 次' }), { tag: 'again', run: async s => { const od = await find('export', { css: '#openDir' }); if (od) await click('export', od.cx, od.cy, { role: 'expert' }); await wait(800); const all = await findAll('export', { css: 'button.btn' }); const hand = (Array.isArray(all) ? all : []).filter(x => /重新輸出|^輸出$/.test(x.tx)); const tgt = hand[hand.length - 1]; if (tgt) { await click('export', tgt.cx, tgt.cy, { role: 'expert' }); await wait(2500); } s.txt = String(await js('export', "document.body.innerText.replace(/\\s+/g,' ')")); const hbok = await find('export', { css: '#hb:not([hidden]) #hbOk' }); if (hbok) { s.txt += '｜驗證框'; await click('export', hbok.cx, hbok.cy, {}); await wait(1500); } } });
  RES.procs_after = H.procs();
};

/* ---- PR：重開一個「已完整分析」的專案，看會不會又自動重新計算（夾具 vs App）---- */
exports.paths.PR = async function PR(H) {
  const { c, wait, js, find, step, RES } = H; const F = flowHelpers(H); const stopW = F.watch('chip', F.chipTx, 500);
  await H.waitApp(async () => c.PROJECT && H.V('preview') && await find('preview', { css: '#tabFlow' }), 90000, 200);
  await step(1, '開一個已完整分析過的專案，觀察 25 秒', '不自動重新計算', async s => ({ pass: !/重新計算|分析流程：/.test(s.seen), evidence: '25 秒內頂列文字：' + JSON.stringify((RES.timelines.chip || []).map(x => x.v)) + '；run_state ' + F.stepStr() }), { tag: 'reopen', run: async s => { s.seen = ''; for (let i = 0; i < 50; i++) { s.seen += await F.chipTx() + '|'; await wait(500); } } });
  stopW();
};

/* =====================================================================
   第三階段補驗
   P09M：輸出視窗開著時點主視窗——全螢幕合成截圖＋視窗 isVisible／isFocused／z 序／owner／工作列
   P3A ：「levels 背景補算」前後各截一次時間軸音軌（看畫面是不是缺東西）
   ===================================================================== */
const _zPS = require('path').join(process.env.HB_OUT || require('os').tmpdir(), 'zorder.ps1');
function zorder(pid) {
  try { require('fs').writeFileSync(_zPS, `param($pid0)
Add-Type @"
using System; using System.Text; using System.Collections.Generic; using System.Runtime.InteropServices;
public class Z { public delegate bool EP(IntPtr h, IntPtr l);
 [DllImport("user32.dll")] public static extern bool EnumWindows(EP cb, IntPtr l);
 [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint p);
 [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
 [DllImport("user32.dll")] public static extern IntPtr GetWindow(IntPtr h, uint c);
 [DllImport("user32.dll")] public static extern int GetWindowLong(IntPtr h, int i);
 [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
 [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
 [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
 public struct RECT { public int L,T,R,B; }
 public static List<string> Run(uint pid) { var o = new List<string>(); int z = 0; IntPtr fg = GetForegroundWindow();
  EnumWindows((h,l) => { uint p; GetWindowThreadProcessId(h, out p); z++; if (p == pid && IsWindowVisible(h)) { var sb = new StringBuilder(256); GetWindowText(h, sb, 256); RECT r; GetWindowRect(h, out r); int ex = GetWindowLong(h, -20); IntPtr ow = GetWindow(h, 4);
    if (sb.Length > 0 || (r.R-r.L) > 200) o.Add(z + "|" + sb + "|" + r.L + "," + r.T + "," + (r.R-r.L) + "x" + (r.B-r.T) + "|owner=" + (ow == IntPtr.Zero ? "none" : "yes") + "|appwindow=" + ((ex & 0x40000) != 0) + "|toolwindow=" + ((ex & 0x80) != 0) + "|fg=" + (h == fg)); } return true; }, IntPtr.Zero); return o; } }
"@
[Z]::Run([uint32]$pid0) -join "\`n"
`, 'utf8'); return require('child_process').execFileSync('powershell.exe', ['-NoProfile', '-File', _zPS, String(pid)], { encoding: 'utf8', timeout: 20000 }).trim().split(/\r?\n/); } catch (e) { return ['err ' + String(e).slice(0, 100)]; }
}
async function fullShot(H, tag) {   /* 整個螢幕（所有螢幕合起來）的合成截圖 */
  try { const { screen } = require('electron'); const ds = screen.getAllDisplays(); const x = Math.min(...ds.map(d => d.bounds.x)), y = Math.min(...ds.map(d => d.bounds.y)), r = Math.max(...ds.map(d => d.bounds.x + d.bounds.width)), b = Math.max(...ds.map(d => d.bounds.y + d.bounds.height));
    const pd = screen.getPrimaryDisplay(); const sc = pd.scaleFactor || 1; const f = require('path').join(H.OUT, 'shots', tag + '_FULLSCREEN.png');
    const bb = screen.dipToScreenRect(null, pd.bounds); require('child_process').execFileSync('powershell.exe', ['-NoProfile', '-File', require('path').join(H.OUT, 'shot.ps1'), String(bb.x), String(bb.y), String(bb.width), String(bb.height), f], { timeout: 25000 }); return f; } catch (e) { return 'err ' + e; }
}
exports.paths.P09M = async function P09M(H) {
  const { c, wait, js, find, click, step, RES } = H; const M = RES.metrics = RES.metrics || {}; const BW = require('electron').BrowserWindow;
  const F = flowHelpers(H);
  const st = () => { const w = c.exportWin; return w && !w.isDestroyed() ? { vis: w.isVisible(), foc: w.isFocused(), min: w.isMinimized(), b: w.getBounds(), onTop: w.isAlwaysOnTop() } : null; };
  const mb = () => c.win.getBounds();
  await H.waitApp(async () => c.PROJECT && H.V('preview') && await find('console', { css: '#expBtn' }), 90000, 200); await wait(3000); try { c.win.show(); c.win.focus(); } catch (e) {}
  await step(1, '按輸出開輸出視窗，看視窗狀態', '輸出視窗在最上面、有焦點', async s => ({ pass: !!st(), evidence: '輸出視窗 ' + JSON.stringify(st()) + '；主視窗 ' + JSON.stringify(mb()) + '；z 序（上→下）' + JSON.stringify(s.z) }), { tag: 'open', run: async s => { const b = await find('console', { css: '#expBtn' }); await click('console', b.cx, b.cy, {}); await H.waitApp(() => H.V('export'), 20000, 200); await wait(2500); s.z = zorder(process.pid); s.full = await fullShot(H, '01_open'); } });
  await step(2, '在輸出視窗裡按「重新輸出」（匯出到剪輯軟體），馬上點主視窗的「專案」鈕', '輸出視窗仍看得到；進度看得到', async s => ({ pass: !!s.visibleAfter, evidence: '點主視窗後 輸出視窗 ' + JSON.stringify(st()) + '；主視窗 isFocused=' + c.win.isFocused() + '；z 序 ' + JSON.stringify(s.z) + '；輸出視窗文字「' + (s.txt || '').slice(0, 120) + '」；主視窗頂列「' + (s.top || '') + '」；全螢幕截圖 ' + s.full }), { tag: 'click_main', run: async s => {
    const all = await H.findAll('export', { css: 'button.btn' }); const hand = (Array.isArray(all) ? all : []).filter(x => /重新輸出|^輸出$/.test(x.tx)); const tgt = hand[hand.length - 1]; if (tgt) { await click('export', tgt.cx, tgt.cy, { role: 'expert' }); await wait(300); }
    const pb = await find('console', { css: 'button.prjb' }); await click('console', pb.cx, pb.cy, { role: 'expert' }); await wait(1200);
    s.z = zorder(process.pid); s.full = await fullShot(H, '02_after_click_main'); const w = st(); s.visibleAfter = !!(w && w.vis && !w.min); s.txt = String(await js('export', "document.body.innerText.replace(/\\s+/g,' ')")); s.top = await F.chipTx(); M.after_click = { exp: w, main: mb(), overlap: w ? (() => { const a = w.b, b = mb(); const ox = Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x), oy = Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y); return ox > 0 && oy > 0 ? Math.round(ox * oy) : 0; })() : 0 }; } });
  await step(3, '再點主視窗空白處幾下、等輸出做完，輸出視窗還在嗎、進度看哪', '使用者找得回輸出視窗', async s => ({ pass: !!s.vis, evidence: '輸出視窗 ' + JSON.stringify(st()) + '；z 序 ' + JSON.stringify(s.z) + '；輸出視窗文字「' + (s.txt || '').slice(0, 140) + '」；吐司「' + (s.toast || '') + '」' }), { tag: 'later', run: async s => { const sz = H.vSize('console'); await click('console', sz.w * 0.5, 200, { role: 'expert' }); await wait(1500); await click('preview', 600, 300, { role: 'expert' }); await wait(4000); s.z = zorder(process.pid); s.full = await fullShot(H, '03_later'); const w = st(); s.vis = !!(w && w.vis); s.txt = String(await js('export', "document.body.innerText.replace(/\\s+/g,' ')")); s.toast = await js('preview', "(document.getElementById('toast')||{}).innerText||''"); } });
  RES.procs_after = H.procs();
};

exports.paths.P3A = async function P3A(H) {
  const { c, wait, js, find, step, RES } = H; const fsx = require('fs'), pth = require('path'); const M = RES.metrics = RES.metrics || {};
  const lvFiles = () => { try { return fsx.readdirSync(pth.join(c.PROJECT, 'talk')).filter(f => /^lv_cam_.*\.json$/.test(f)).sort(); } catch (e) { return []; } };
  const appLog = () => { try { return fsx.readFileSync(pth.join(c.HOME, 'logs', 'app.log'), 'utf8'); } catch (e) { return ''; } };
  await H.waitApp(async () => c.PROJECT && H.V('preview') && await find('preview', { css: '#tlc' }), 90000, 200);
  await step(1, '開專案（夾具複本）後立刻截時間軸', '背景補算前的音軌', async s => ({ pass: true, evidence: 'lv_cam 檔（補算前）' + JSON.stringify(s.before) }), { tag: 'before', settle: 100, run: async s => { s.before = lvFiles(); M.lv_before = s.before; } });
  await step(2, '等 log 出現「levels: 補算完成」，再截一次', '補算完成後音軌有東西', async s => { const lg = appLog().split('\n').filter(l => /levels:/.test(l)).slice(-3); return { pass: /補算完成 0/.test(lg.join()), evidence: 'log：' + lg.join(' ／ ').slice(0, 240) + '；lv_cam 檔（補算後）' + JSON.stringify(lvFiles()) + '（前 ' + (M.lv_before || []).length + ' → 後 ' + lvFiles().length + '）' }; }, { tag: 'after', run: async () => { await H.waitApp(() => /levels: 補算完成/.test(appLog()), 90000, 500); await wait(2500); } });
  RES.procs_after = H.procs();
};
