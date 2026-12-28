/* 安裝精靈的核心（W9 2026-11-17，折衷盤點 2.1＋6.4、版本規劃 0.7）：
   ① App 專屬資料夾與 tools.json「@app/…」路徑展開（core/common.py app_dir／resolve_app_path 同一套規則）
   ② 檢查清單 detect：必要＝Python、Python 環境（venv）、ffmpeg／ffprobe、預覽播放器（libmpv／mpv）、語音辨識；選配＝本機影像模型、AI 終端機
   ③ 安裝步驟 plan（Mac、Windows 兩套）：缺什麼列什麼；純函式，dry-run 只回步驟清單不執行
   ④ 執行 run：照順序跑、每行記錄、失敗停在那一步（重試＝從那一步再跑）
   不放任何金鑰／token；下載只用官方來源（Homebrew、Python 套件庫、Hugging Face 公開模型、官方 CLI 安裝器）。
   命令列：node desktop/setup_env.js --dry-run [--platform mac|windows] [--appdir 資料夾] [--missing python,venv,…]（印出步驟清單 JSON） */
'use strict';
const path = require('path'), fs = require('fs'), os = require('os');

const APP_DIR_NAME = 'Atro', OLD_APP_DIR_NAME = '剪輯指令台';   // rename14：App 資料夾叫 Atro；舊名「剪輯指令台」只在新的不存在、舊的存在時沿用（main.js 啟動時會自動搬）
const ASRRT = require('./asrrt');   // winasr79：Windows 語音辨識元件（第一次用到才下載）
const plat = p => (p === 'win32' || p === 'windows') ? 'windows' : (p === 'darwin' || p === 'mac') ? 'mac' : 'linux';
const P = pf => pf === 'windows' ? path.win32 : path.posix;

/* App 專屬資料夾：EDITDESK_APPDIR（桌面版設成 HOME）＞ EDITDESK_HOME ＞ 平台預設 */
function appDir(o) {
  o = o || {}; const env = o.env || process.env, pf = plat(o.platform || process.platform), hd = o.homedir || os.homedir(), J = P(pf).join;
  if (env.EDITDESK_APPDIR) return env.EDITDESK_APPDIR;
  if (env.EDITDESK_HOME) return env.EDITDESK_HOME;
  const base = pf === 'mac' ? J(hd, 'Library', 'Application Support') : pf === 'windows' ? (env.APPDATA || J(hd, 'AppData', 'Roaming')) : (env.XDG_CONFIG_HOME || J(hd, '.config'));
  const ex = o.exists || (p => { try { return fs.existsSync(p); } catch (e) { return false; } });
  return !ex(J(base, APP_DIR_NAME)) && ex(J(base, OLD_APP_DIR_NAME)) ? J(base, OLD_APP_DIR_NAME) : J(base, APP_DIR_NAME);
}

/* 「@app/…」→ App 專屬資料夾底下；在 @app/venv/ 底下而那裡沒有 → 依序找 legacy（~/ 開頭、絕對、或相對工作區）同一個相對位置；都沒有回 ''。其他值原樣 */
function resolveAppPath(v, o) {
  if (!(typeof v === 'string' && v.startsWith('@app/'))) return v;
  o = o || {}; const pf = plat(o.platform || process.platform), PP = P(pf), exists = o.exists || fs.existsSync, hd = o.homedir || os.homedir();
  const rest = v.slice(5).replace(/^\/+|\/+$/g, ''), parts = rest.split('/').filter(Boolean);
  const p = PP.join(o.appDir || appDir(o), ...parts); if (exists(p)) return p;
  if (parts[0] === 'venv') {
    for (const L of o.legacy || []) {
      if (typeof L !== 'string' || !L) continue;
      const b = L.startsWith('~') ? PP.join(hd, L.slice(1)) : PP.isAbsolute(L) ? L : PP.join(o.zone || '', ...L.split('/'));
      const q = PP.join(b, ...parts.slice(1)); if (exists(q)) return q;
    }
  }
  return '';
}
/* C4-4：依電腦等級挑看圖模型（core/model_dl.py pick_vlm／vlm_choice 同一套規則；tests/test_tools_paths.py 逐案比對）。
   platform＝mac｜windows；memGb＝系統記憶體；vramGb＝獨顯記憶體（null＝沒有獨顯，內顯共用系統記憶體）。Mac arm64 ≥16 GB＝A（千問 8B）、8～16 GB＝B（4B）、其餘 C（不用看圖模型）。 */
function pickVlm(platform, arch, memGb, vramGb, cpuOk, noGpu) {
  const mem = Number(memGb) || 0, TOL = 0.5, mac = plat(platform) === 'mac';
  const A = { tier: 'A', model_id: 'qwen3vl-8b-q4', args: '-ngl 99 -c 4096' }, B = { tier: 'B', model_id: 'qwen3vl-4b-q4', args: '-c 4096' }, C = reason => ({ tier: 'C', model_id: null, reason, args: '' });
  if (mac) {
    if (arch !== 'arm64' && arch !== 'aarch64') return C('mac_intel');
    if (mem >= 16 - TOL) return Object.assign({}, A, { reason: 'mac_16gb' });
    if (mem >= 8 - TOL) return Object.assign({}, B, { reason: 'mac_8gb', args: '-ngl 99 -c 4096' });
    return C('low_mem');
  }
  if (vramGb != null && vramGb >= 8 - TOL) return Object.assign({}, A, { reason: 'dgpu_8gb' });
  if (vramGb != null && vramGb >= 4 - TOL) return Object.assign({}, B, { reason: 'dgpu_4gb', args: '-ngl 99 -c 4096' });
  if (vramGb == null && !noGpu && mem >= 16 - TOL) return Object.assign({}, B, { reason: 'igpu_16gb' });   // noGpu＝C4-8：沒有可用顯示卡（Vulkan 裝置都是軟體繪圖／沒有）＝純 CPU，不算內顯
  if (cpuOk && mem >= 16 - TOL) return Object.assign({}, B, { tier: 'C+', reason: 'cpu_optin', args: '-ngl 0 -c 4096' });
  return C(vramGb == null && mem < 16 - TOL ? 'low_mem' : 'no_gpu');
}
/* 目前實際騰得出來的記憶體（GB）：Mac＝vm_stat 的 free＋inactive＋speculative＋purgeable 與 memory_pressure 空閒比例×總量取較大者（只看 free 會把可壓縮／可回收的當成不可用）；
   其他＝os.freemem（Windows 的 freemem 是可用實體記憶體，已含待命快取）；量不到回 null（閘門放行）。EDITDESK_FAKE_AVAIL_GB 給測試。core/model_dl.py available_mem_gb 同一套 */
function parseVmStat(t) {
  const ps = parseInt((String(t).match(/page size of (\d+)/) || [])[1] || '16384', 10); let n = 0;
  for (const k of ['Pages free', 'Pages inactive', 'Pages speculative', 'Pages purgeable']) n += parseInt((String(t).match(new RegExp(k + ':\\s+(\\d+)')) || [])[1] || '0', 10);
  return n * ps / (1 << 30);
}
function parseMemPressure(t, totalGb) { const m = String(t).match(/free percentage:\s*(\d+)\s*%/); return !m || !totalGb ? null : parseInt(m[1], 10) / 100 * totalGb; }
function availMemGb(o) {
  o = o || {}; const e = parseFloat((o.env || process.env).EDITDESK_FAKE_AVAIL_GB); if (Number.isFinite(e)) return e;
  try {
    if (plat(o.platform || process.platform) === 'mac') {
      const sp = require('child_process').spawnSync, a = parseVmStat(sp('vm_stat', [], { encoding: 'utf8', timeout: 5000 }).stdout || '');
      let b = null; try { b = parseMemPressure(sp('memory_pressure', [], { encoding: 'utf8', timeout: 8000 }).stdout || '', os.totalmem() / (1 << 30)); } catch (e2) {}
      return Math.max(a, b || 0);
    }
    return os.freemem() / (1 << 30);
  } catch (err) { return null; }
}
/* 啟動前記憶體閘門（C4-4，11-26 修）：需要量用實測（內附 llama b12726 載入千問 8B Q4＋mmproj，檔案合計 5.76 GB，問過圖後常駐 5.94 GB）＝檔案大小×1.0＋0.3 GB。
   三級：可用 ≥ 需要＝ok；≥ 需要×0.6＝warn（提醒、讓使用者選繼續）；再少＝block（嚴重不足才擋）。EDITDESK_VLM_NOGATE=1 略過；找不到檔／量不到記憶體＝放行。core/model_dl.py gate_for_cmd 同一套 */
const RES_RATIO = 1.0, RES_PAD = 0.3, WARN_FRAC = 0.6;
function gateLevel(totBytes, av) {
  const need = totBytes / (1 << 30) * RES_RATIO + RES_PAD, r2 = x => Math.round(x * 100) / 100;
  if (av == null) return { ok: true, level: 'ok', need_gb: r2(need), avail_gb: null };
  const lv = av >= need ? 'ok' : av >= need * WARN_FRAC ? 'warn' : 'block'; return { ok: lv !== 'block', level: lv, need_gb: r2(need), avail_gb: r2(av) };
}
function vlmGate(cmd, o) {
  o = o || {}; if ((o.env || process.env).EDITDESK_VLM_NOGATE === '1') return { ok: true, level: 'ok', need_gb: 0, avail_gb: null };
  let tot = 0; for (const m of String(cmd || '').matchAll(/(?:-m|--model|--mmproj)\s+(?:"([^"]+)"|(\S+))/g)) { const f = m[1] || m[2]; try { tot += fs.statSync(f.startsWith('~') ? path.join(os.homedir(), f.slice(1)) : f).size; } catch (e) {} }
  if (!tot) return { ok: true, level: 'ok', need_gb: 0, avail_gb: null };
  return gateLevel(tot, o.availGb != null ? o.availGb : availMemGb(o));
}
function detectMemGb(o) { const e = (o && o.env || process.env).EDITDESK_FAKE_MEM_GB; const f = e ? parseFloat(e) : NaN; return Number.isFinite(f) ? f : os.totalmem() / (1 << 30); }
/* C4-8 Windows 顯示卡／llama-server 後端（core/model_dl.py parse_list_devices／pick_backend／probe_llama 同一套規則）。隨附兩份官方預編譯檔 bundle/llama/vulkan 與 bundle/llama/cpu；
   顯存問 llama-server --list-devices（不用 WMI AdapterRAM：32 位元，超過 4 GB 的卡會回 4 GB）。獨顯用最大那張；只有內顯＝Vulkan 但不算獨顯；軟體繪圖或沒有裝置＝CPU。 */
const SOFT_GPU = /llvmpipe|lavapipe|swiftshader|Microsoft Basic|Mesa .*CPU|software/i, IGPU = /UHD|Iris|HD Graphics|Intel\(R\) Graphics|Arc\(TM\) Graphics|Radeon(\(TM\))? Graphics|Radeon(\(TM\))? \w+M Graphics|Vega \d+ Graphics|Adreno/i;
function parseListDevices(text) {
  const out = []; for (const ln of String(text || '').split(/\r?\n/)) { const m = ln.match(/^\s*([A-Za-z]+\d+):\s*(.+?)\s*\((\d+)\s*MiB(?:,\s*(\d+)\s*MiB free)?\)\s*$/); if (m) out.push({ id: m[1], name: m[2], total_mb: +m[3], free_mb: m[4] ? +m[4] : null }); }
  return out;
}
function pickBackend(devs) {
  const hw = (devs || []).filter(d => !SOFT_GPU.test(d.name)), dg = hw.filter(d => !IGPU.test(d.name));
  if (dg.length) { const b = dg.reduce((a, d) => d.total_mb > a.total_mb ? d : a); return { backend: 'vulkan', vram_gb: Math.round(b.total_mb / 1024 * 10) / 10, device: b.name, integrated: false }; }
  if (hw.length) return { backend: 'vulkan', vram_gb: null, device: hw[0].name, integrated: true };
  return { backend: 'cpu', vram_gb: null, device: '', integrated: false };
}
/* 這台 Windows 該用哪個後端與顯存：EDITDESK_LLAMA_BACKEND／EDITDESK_FAKE_VRAM_GB（測試）→ 跑 vulkan 版 --list-devices；forceCpu（Vulkan 起不來過，settings.json llama_force_cpu）只把後端改成 cpu（約 0.2 秒）。量不到＝cpu */
function probeLlama(o) {
  o = o || {}; const env = o.env || process.env, e = env.EDITDESK_LLAMA_BACKEND, ex = o.exists || fs.existsSync, sp = o.spawnSync || require('child_process').spawnSync;
  if (e === 'vulkan' || e === 'cpu' || e === 'cuda') return { backend: e, vram_gb: env.EDITDESK_FAKE_VRAM_GB ? parseFloat(env.EDITDESK_FAKE_VRAM_GB) : null, device: 'fake', integrated: false, nvidia: e === 'cuda', driver: env.EDITDESK_FAKE_NV_DRIVER || null };
  const exe = path.win32.join(o.bundle || env.EDITDESK_BUNDLE_DIR || env.EDITDESK_BUNDLE || '', 'llama', 'vulkan', 'llama-server.exe'), devs = x => { const r = sp(x, ['--list-devices'], { encoding: 'utf8', timeout: 25000, windowsHide: true }); return parseListDevices(String(r.stdout || '') + String(r.stderr || '')); };
  try {
    if (!ex(exe)) return { backend: 'cpu', vram_gb: null, device: '', integrated: false, nvidia: false, driver: null };
    let g = pickBackend(devs(exe)); g.nvidia = /nvidia/i.test(g.device || ''); g.driver = null;
    if (g.nvidia) { try { const r = sp('nvidia-smi', ['--query-gpu=driver_version', '--format=csv,noheader'], { encoding: 'utf8', timeout: 10000, windowsHide: true }); g.driver = r.status === 0 ? String(r.stdout || '').trim().split(/\r?\n/)[0] || null : null; } catch (err) {} }
    /* C4-8b：下載過 CUDA 版（models/llama-cuda/bin）、驅動夠新、近 3 天沒失敗過 → 用 CUDA（它的 --list-devices 看得到 CUDA 裝置才算） */
    const cx = o.cudaExe || cudaExePath(o);
    if (g.nvidia && cx && ex(cx) && driverOk(g.driver, o.minDriver || CUDA_MIN_DRIVER) && !(o.cudaFailed && Date.now() - o.cudaFailed < 3 * 864e5)) {
      const cd = devs(cx).filter(d => /^CUDA/i.test(d.id)); if (cd.length) g = Object.assign(g, pickBackend(cd), { backend: 'cuda' });
    }
    return o.forceCpu && g.backend !== 'cpu' ? Object.assign(g, { backend: 'cpu', forced: true }) : g;   // forceCpu（Vulkan／CUDA 起不來過）：只換後端，顯示卡與顯存照留＝分級不變（只是跑得慢），不因一次失敗就停用看圖模型
  } catch (err) { return { backend: 'cpu', vram_gb: null, device: '', integrated: false, nvidia: false, driver: null }; }
}
const CUDA_MIN_DRIVER = '551.61', CUDA_ID = 'llama-cuda-win-124';   // CUDA 12.4 要 Windows 驅動 ≥ 551.61（core/models.json min_driver 同值）
function driverOk(ver, need) { const a = String(ver || '').split('.').map(Number), b = String(need).split('.').map(Number); if (!(a[0] >= 0) || isNaN(a[0])) return false; return a[0] > b[0] || (a[0] === b[0] && (a[1] || 0) >= (b[1] || 0)); }
function cudaExePath(o) { o = o || {}; const env = o.env || process.env, root = o.modelsRoot || env.EDITDESK_MODELS_DIR || path.win32.join(o.appDir || appDir(Object.assign({ platform: 'windows' }, o)), 'models'); return path.win32.join(root, 'llama-cuda', 'bin', 'llama-server.exe'); }
/* 退路命令（Windows）：CUDA 版 → 內附 Vulkan 版（其餘參數照舊）；Vulkan 版 → CPU 版（cpuCmd）；其他 null。core/model_dl.py fallback_cmd 同一套 */
function fallbackCmd(cmd, bundle) {
  const s = String(cmd || '');
  if (usesCuda(s)) { if (!bundle) return null; const exe = path.win32.join(bundle, 'llama', 'vulkan', 'llama-server.exe'), q = /\s/.test(exe) ? '"' + exe + '"' : exe, t = s.trimStart(), k = t.startsWith('"') ? t.indexOf('"', 1) + 1 : (t.includes(' ') ? t.indexOf(' ') : t.length); return q + t.slice(k); }
  return cpuCmd(s);
}
const usesCuda = cmd => /llama-cuda[\\/]bin[\\/]llama-server/i.test(String(cmd || ''));
/* C4-8：start_cmd 整串命令 → argv（只認雙引號；有 && | > < % 這類 shell 運算＝回 null，呼叫端改走 cmd.exe）。Windows 直接 spawn exe：不經 cmd.exe 的引號地雷（Node 會把內層引號跳脫成 \" 而 cmd 不認），中文／空白路徑也安全，PID 就是 llama-server 本身 */
function splitCmd(cmd) {
  const a = []; let cur = '', inq = false, has = false;
  for (const ch of String(cmd || '')) {
    if (ch === '"') { inq = !inq; has = true; continue; }
    if (!inq && /\s/.test(ch)) { if (has || cur) a.push(cur); cur = ''; has = false; continue; }
    if (!inq && /[&|<>%^]/.test(ch)) return null;
    cur += ch;
  }
  if (inq) return null; if (has || cur) a.push(cur); return a;
}
/* Vulkan 版命令 → CPU 版（Vulkan 起不來時的退路）：資料夾 llama\vulkan → llama\cpu、-ngl N → -ngl 0；不是 Vulkan 版的命令原樣回（回 null＝沒得退） */
function cpuCmd(cmd) {
  const s = String(cmd || ''), re = /([\\/]llama[\\/])vulkan([\\/])/i; if (!re.test(s)) return null;
  return s.replace(re, '$1cpu$2').replace(/(\s-ngl\s+)\d+/, '$10');
}
const usesVulkan = cmd => /[\\/]llama[\\/]vulkan[\\/]/i.test(String(cmd || ''));
/* 「用哪張卡」一句話（精靈、環境檢查、系統設定那一行共用）：c＝{backend, device, vram_gb, forced} */
function gpuText(c) {
  if (!c || !c.backend) return '';
  if (c.backend === 'cuda') return TXT('setup.vlm.gpuC', { device: c.device, vram: c.vram_gb });
  if (c.backend === 'vulkan') return c.vram_gb != null ? TXT('setup.vlm.gpuD', { device: c.device, vram: c.vram_gb }) : TXT('setup.vlm.gpuI', { device: c.device });
  return c.forced ? TXT('setup.vlm.cpuForced') : TXT('setup.vlm.cpuOnly');
}
let GPU = null;
function setGpu(g) { GPU = g || null; }
function getGpu() { return GPU; }
function refreshGpu(o) { o = o || {}; GPU = plat(o.platform || process.platform) === 'windows' ? probeLlama(o) : null; return GPU; }
/* 這台電腦實際用的看圖模型：使用者指定（pick＝清單 id）優先，否則依分級；C 級也回最小的 4B（讓路徑展開有東西，要不要真的開看 tier）。manifest＝core/models.json 的 models */
function vlmChoice(manifest, o) {
  o = o || {}; const mg = o.memGb != null ? o.memGb : detectMemGb(o), pf = plat(o.platform || process.platform), arch = o.arch || (process.arch === 'arm64' ? 'arm64' : process.arch);
  const gpu = o.gpu !== undefined ? o.gpu : GPU, vram = o.vramGb != null ? o.vramGb : (pf === 'windows' && gpu ? gpu.vram_gb : null), noGpu = pf === 'windows' && !!gpu && gpu.backend === 'cpu' && !gpu.forced && vram == null;   // C4-8：Windows 的獨顯顯存（內顯／沒有／CPU 後端＝null）
  const r = pickVlm(pf, arch, mg, vram, !!o.cpuOk, noGpu), pk = o.pick && manifest[o.pick] && manifest[o.pick].kind === 'vlm' ? o.pick : null;
  const out = Object.assign({}, r, { auto: !pk, mem_gb: Math.round(mg * 10) / 10 }); if (pf === 'windows' && gpu) Object.assign(out, { vram_gb: vram, backend: gpu.backend, device: gpu.device, forced: !!gpu.forced });
  if (pk) Object.assign(out, { model_id: pk, tier: pk === 'qwen3vl-8b-q4' ? 'A' : 'B' }); else if (!out.model_id) out.model_id = 'qwen3vl-4b-q4';
  out.alias = (manifest[out.model_id] || {}).alias || out.model_id; return out;
}
/* C4-2：字串裡的「@bundle/…」「@models/<id>/<檔名>」展開（core/common.py expand_tokens 同一套規則）。
   @bundle/＝App 內附資料夾（o.bundle）底下的檔；沒有時 llama-server 退回開發模式 Homebrew（再沒有留 llama-server 交給 PATH）；其他檔留原字串。
   @vlm/model、@vlm/mmproj、@vlm/alias＝依電腦等級挑的看圖模型檔與別名（vlmChoice；使用者指定＝o.vlmPick＝settings.json 的 vlm_pick）。
   @models/＝core/models.json 的檔：App 模型資料夾（o.modelsRoot｜EDITDESK_MODELS_DIR｜<App 資料夾>/models）有就用，再找舊位置（legacy_dirs，只看大小），都沒有＝將來下載的位置。有空白的路徑加雙引號。 */
function expandTokens(v, o) {
  if (!(typeof v === 'string' && (v.includes('@bundle/') || v.includes('@models/') || v.includes('@vlm/')))) return v;
  o = o || {}; const pf = plat(o.platform || process.platform), PP = P(pf), exists = o.exists || fs.existsSync, hd = o.homedir || os.homedir(), env = o.env || process.env;
  const bd = o.bundle || env.EDITDESK_BUNDLE_DIR || env.EDITDESK_BUNDLE || '', q = p => /\s/.test(p) ? '"' + p + '"' : p;
  let man = null; const manifest = () => { if (man) return man; try { man = JSON.parse(fs.readFileSync(env.EDITDESK_MODELS_MANIFEST || path.join(o.zone || '', 'core', 'models.json'), 'utf8')).models || {}; } catch (e) { man = {}; } return man; };
  return v.replace(/@(bundle|models|vlm)\/[^\s"']+/g, (tok, kind) => {
    const rel = tok.slice(tok.indexOf('/') + 1);
    if (kind === 'bundle') {
      const p = bd ? PP.join(bd, ...rel.split('/')) : ''; if (p && exists(p)) return q(p);
      if (bd && pf === 'windows' && rel.startsWith('llama/llama-server')) {   // C4-8：Windows＝bundle/llama/<vulkan｜cpu>/llama-server.exe；後端看 o.gpu／refreshGpu 的結果，挑到的沒有再試另一個
        const g = o.gpu !== undefined ? o.gpu : (GPU || (process.platform === 'win32' ? (GPU = probeLlama({ bundle: bd, env })) : null)), pb = (g && g.backend) || 'cpu';
        for (const b of { cuda: ['cuda', 'vulkan', 'cpu'], vulkan: ['vulkan', 'cpu'], cpu: ['cpu', 'vulkan'] }[pb] || ['cpu', 'vulkan']) { const c = b === 'cuda' ? PP.join(o.modelsRoot || env.EDITDESK_MODELS_DIR || PP.join(o.appDir || appDir(o), 'models'), 'llama-cuda', 'bin', 'llama-server.exe') : PP.join(bd, 'llama', b, 'llama-server.exe'); if (exists(c)) return q(c); }
      }
      if (PP.basename(rel).startsWith('llama-server')) { for (const c of ['/opt/homebrew/bin/llama-server', '/usr/local/bin/llama-server']) if (exists(c)) return c; return 'llama-server'; }
      return tok;
    }
    let i = rel.indexOf('/'), mid = rel.slice(0, i), name = rel.slice(i + 1);
    if (kind === 'vlm') {   /* @vlm/model｜mmproj｜alias：依這台電腦的等級（或 o.vlmPick）挑 8B／4B；8B 的別名維持 qwen3-vl */
      const ch = vlmChoice(manifest(), Object.assign({}, o.machine, { pick: o.vlmPick, env, platform: pf })); if (rel === 'alias') return ch.alias;
      const fl = (manifest()[ch.model_id] || {}).files || [], ff = fl.find(x => x.role === rel); if (!ff) return tok; mid = ch.model_id; name = ff.name;
    }
    const mm = manifest()[mid]; if (!mm) return tok;
    const root = o.modelsRoot || env.EDITDESK_MODELS_DIR || PP.join(o.appDir || appDir(o), 'models'), f = (mm.files || []).find(x => x.name === name);
    const cands = [PP.join(root, mm.dir || mid, name), ...(mm.legacy_dirs || []).map(d => PP.join(d.startsWith('~') ? PP.join(hd, d.slice(1)) : d, name))];
    const sizeOk = c => { if (!f || f.size == null) return true; try { return fs.statSync(c).size === f.size; } catch (e) { return false; } };
    for (const c of cands) if (exists(c) && sizeOk(c)) return q(c);
    return q(cands[0]);
  });
}
/* tools（已挑好平台 profile）裡所有字串做 @app、@bundle、@models 展開；legacy 取 tools.venv_legacy */
function resolveTools(t, o) {
  o = Object.assign({}, o, { legacy: (o && o.legacy) || (t && t.venv_legacy) || [] });
  const walk = v => Array.isArray(v) ? v : v && typeof v === 'object' ? Object.fromEntries(Object.entries(v).map(([k, x]) => [k, walk(x)])) : expandTokens(resolveAppPath(v, o), o);
  return walk(t);
}
/* venv 要建在哪：tools 原始值（@app/venv）展開但不看存不存在；沒寫就 App 資料夾/venv */
function venvTarget(rawVenv, o) {
  o = o || {}; const pf = plat(o.platform || process.platform), PP = P(pf), ad = o.appDir || appDir(o);
  const v = typeof rawVenv === 'string' && rawVenv ? rawVenv : '@app/venv';
  if (v.startsWith('@app/')) return PP.join(ad, ...v.slice(5).split('/').filter(Boolean));
  return v.startsWith('~') ? PP.join(o.homedir || os.homedir(), v.slice(1)) : v;
}
const venvPython = (dir, pf) => pf === 'windows' ? path.win32.join(dir, 'Scripts', 'python.exe') : path.posix.join(dir, 'bin', 'python');

/* 模型清單（core/models.json；EDITDESK_MODELS_MANIFEST 可換成測試用） */
function readModels(ctx) { try { return JSON.parse(fs.readFileSync(((ctx && ctx.env) || process.env).EDITDESK_MODELS_MANIFEST || path.join((ctx && ctx.zone) || '', 'core', 'models.json'), 'utf8')).models || {}; } catch (e) { return {}; } }
/* ---------- 檢查清單 ---------- */
/* 精靈字串（rules 第 19 條）：在 locales/zh-TW.json 的 setup.vlm.*／setup.asr.*；main.js 啟動時 setLocale(LOC) 交進來（沒交＝回鍵名，只有單獨跑測試會看到，測試自己載語言檔） */
let LOCX = null; const setLocale = l => { LOCX = l; };
const TXT = (k, v) => { let s = LOCX ? LOCX.t(k) : k; for (const x in v || {}) s = s.split('{' + x + '}').join(v[x]); return s; };
const ITEMS = [   // need：required 必要（剪輯要用）／optional 選配（沒有也能剪）
  { key: 'python', need: 'required', name: 'Python 3.12' },
  { key: 'venv', need: 'required', name: 'Python 環境' },
  { key: 'ffmpeg', need: 'required', name: 'ffmpeg／ffprobe' },
  { key: 'mpv', need: 'required', name: '預覽播放器' },
  { key: 'whisper', need: 'required', name: '語音辨識' },
  { key: 'llm', need: 'optional', name: '本機影像模型', hintKey: 'setup.vlm.hint' },   /* D4：安裝時提示一行；C4-5：模型沒下載不算紅，顯示「第一次用到時下載」 */
  { key: 'asr_model', need: 'optional', name: '語音辨識模型', macOnly: true },   /* C4-5：逐字稿模型（Qwen3-ASR＋對齊器）改『第一次用到才下載』，精靈列一行說明＋〔現在下載〕 */
  { key: 'ai', need: 'optional', name: 'AI 終端機' },
];
const NAME_KEY = {'venv': 'main.x.setup_env.001', 'ffmpeg': 'main.x.setup_env.002', 'mpv': 'main.x.setup_env.003', 'whisper': 'main.x.setup_env.004', 'llm': 'main.x.setup_env.005', 'asr_model': 'main.x.setup_env.006', 'ai': 'main.x.setup_env.007'};   /* 項目名走語言檔（ITEMS.name 留繁中當後備） */
const VENV_PKGS = ['numpy', 'pillow', 'scipy', 'huggingface_hub'];
const WHISPER_PKGS = { mac: ['mlx-whisper', 'mlx-audio'], windows: ['faster-whisper==1.2.1', 'av==16.1.0', 'nvidia-cublas-cu12==12.9.2.10'] };   // 版本＝knowledge/本機AI安裝手冊.md 實測過的；av 釘 16（19 版拿掉 faster-whisper 1.2.1 用的 metadata_errors）
const VLM = { repo: 'Qwen/Qwen3-VL-8B-Instruct-GGUF', files: ['Qwen3VL-8B-Instruct-Q4_K_M.gguf', 'mmproj-Qwen3VL-8B-Instruct-F16.gguf'], dir: '~/LocalVLM/models' };   // 與 tools.json mac vlm.start_cmd 同一個位置
const BREW_INSTALL = '/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"';

/* ctx：{ platform, tools（已展開）, appDir, zone, bundle（全包版內附資料夾，沒有＝''）, run(file,args)→Promise{ok,text}, which(name)→路徑或'', exists(p), libmpv()→路徑, mpvExe()→路徑, cli()→{claude,codex} } */
function ffVer(t) { const l = String(t || '').split(/\r?\n/)[0], m = l.match(/version\s+(\S+)/i); return m ? 'ffmpeg ' + m[1].slice(0, 24) : l.slice(0, 24); }   // polish88 A17：只取版號（例：ffmpeg 9.0.2），不放整行版權字串
/* macfloor（2026-12-08）：系統版本與「元件載入失敗的真正原因」。
   macosInfo(ctx)：ctx.osVersion（main.js 讀 sw_vers；EDITDESK_FAKE_MACOS 可模擬）對 ctx.macosFloor（desktop/package.json macosFloor）→ { ver, floor, ok }；不是 Mac 或沒資料＝null。
   loadWhy(text)：載入／執行失敗的輸出（Python traceback、dyld 訊息）→ { note（一句白話）, hint（原始錯誤，收進「?」）}；認不出＝錯誤最後一行。 */
function verCmp(a, b) { const x = String(a).split('.').map(Number), y = String(b).split('.').map(Number); for (let i = 0; i < 3; i++) { const d = (x[i] || 0) - (y[i] || 0); if (d) return d < 0 ? -1 : 1; } return 0; }
function macosInfo(ctx) {
  const env = ctx.env || process.env, ver = String(env.EDITDESK_FAKE_MACOS || ctx.osVersion || '').trim(), floor = String(ctx.macosFloor || '').trim();
  if (plat(ctx.platform || process.platform) !== 'mac' || !/^\d+(\.\d+)*$/.test(ver) || !/^\d+(\.\d+)*$/.test(floor)) return null;
  return { ver, floor, ok: verCmp(ver, floor) >= 0 };
}
function loadWhy(text) {
  const t = String(text || '').replace(/\r/g, ''), lines = t.split('\n').map(l => l.trim()).filter(Boolean);
  const raw = lines.slice(-6).join('\n').slice(-900);
  let m = t.match(/built for (?:macOS|newer macOS version)\s*\(?\s*([\d.]+)\)?/i);
  if (m) return { note: TXT('setup.why.osOld', { need: m[1].replace(/\.0$/, '') }), hint: raw, why: 'os' };
  m = t.match(/No module named '([^']+)'/); if (m) return { note: TXT('setup.why.module', { name: m[1].split('.')[0] }), hint: raw, why: 'module' };
  m = t.match(/Library not loaded:\s*(\S+)/); if (m) return { note: TXT('setup.why.lib', { name: m[1].split('/').pop() }), hint: raw, why: 'lib' };
  const last = lines.filter(l => !/^(File |Traceback|\^|~)/.test(l)).pop() || '';
  return last ? { note: TXT('setup.why.other', { line: last.slice(0, 120) }), hint: raw, why: 'other' } : null;
}
async function detect(ctx) {
  const pf = plat(ctx.platform || process.platform), T = ctx.tools || {}, exists = ctx.exists || fs.existsSync, run = ctx.run, which = ctx.which || (() => '');
  const out = {}; const set = (k, ok, note, detail, extra) => { out[k] = Object.assign({ state: ok ? 'ok' : 'missing', note: note || '', detail: detail || '' }, extra || {}); };
  const W = T.whisper || {};
  const py = T.python && exists(T.python) ? T.python : '';
  let r = py ? await run(py, ['-c', 'import sys,numpy,PIL;print(sys.version.split()[0])']) : { ok: false, text: '' };
  const vw = !r.ok && py ? loadWhy(r.text) : null, vNo = vw && vw.why === 'module' && /^(numpy|PIL)$/.test((String(r.text).match(/No module named '([^'.]+)/) || [])[1] || '');   /* macfloor：缺 numpy／Pillow 照舊說法；其他（系統太舊、dylib 載入失敗）講真正原因 */
  const slowOf = (x, k) => { if (!x.ok && x.timeout) out[k] = { state: 'missing', note: TXT('setup.why.slow'), detail: out[k].detail, why: 'slow' }; };
  set('venv', r.ok, r.ok ? TXT('main.x.setup_env.008', { v: r.text.split(/\r?\n/).pop() }) : py ? (vw && !vNo ? vw.note : TXT('main.x.setup_env.009')) : TXT('main.x.setup_env.010'), py || venvTarget(ctx.rawVenv, { platform: pf, appDir: ctx.appDir, homedir: ctx.homedir }), Object.assign({ venv: py, pyv: r.ok ? r.text.split(/\r?\n/).pop() : '' }, vw && !vNo ? { hint: vw.hint, why: vw.why } : {}));
  slowOf(r, 'venv');
  const base = await findBasePython(ctx, pf);
  set('python', !!base || out.venv.state === 'ok', base ? 'Python ' + base.ver : out.venv.state === 'ok' ? TXT('main.x.setup_env.011') : TXT(pf === 'mac' ? 'main.x.setup_env.012' : 'main.x.setup_env.013'), base ? base.exe : '', { base: base ? base.exe : '' });
  const ff = T.ffmpeg || 'ffmpeg', fp = T.ffprobe || 'ffprobe';
  const a = await run(ff, ['-version']), b = await run(fp, ['-version']);
  const fw = a.ok && b.ok ? null : loadWhy((!a.ok ? a : b).text), fNo = /ENOENT|not found|找不到/i.test((!a.ok ? a : b).text || '') || !((!a.ok ? a : b).text || '').trim();   /* macfloor：執行檔在但跑不起來（系統太舊、少 dylib）＝講原因；找不到才說找不到 */
  set('ffmpeg', a.ok && b.ok, a.ok && b.ok ? ffVer(a.text) : fw && !fNo ? fw.note : TXT(!a.ok ? 'main.x.setup_env.014' : 'main.x.setup_env.015'), ff, fw && !fNo ? { hint: fw.hint, why: fw.why } : {});
  slowOf(a.ok ? b : a, 'ffmpeg');
  const mp = pf === 'mac' ? (ctx.libmpv ? ctx.libmpv() : '') : (ctx.mpvExe ? ctx.mpvExe() : '');
  set('mpv', !!mp, mp ? (pf === 'mac' ? 'libmpv' : 'mpv.exe') : TXT(pf === 'mac' ? 'main.x.setup_env.016' : 'main.x.setup_env.017'), mp);
  const wp = W.python && exists(W.python) ? W.python : py;
  r = wp ? await run(wp, pf === 'mac' ? ['-c', 'import mlx_whisper;from importlib.metadata import version as v;print("mlx-whisper",v("mlx-whisper"))'] : ASRRT.probeArgs(ctx.asrSites)) : { ok: false, text: '' };
  const ww = !r.ok && wp ? loadWhy(r.text) : null, wNo = ww && ww.why === 'module' && /^(mlx_whisper|faster_whisper)$/.test((String(r.text).match(/No module named '([^'.]+)/) || [])[1] || '');   /* macfloor（Guest -69）：mlx 載入失敗（例：mlx 是 macOS 26 版、這台是 15）不要只寫「缺 mlx-whisper」，講真正原因；真的沒裝才照舊 */
  set('whisper', r.ok, r.ok ? r.text.split(/\r?\n/).pop() : ww && !wNo ? ww.note : TXT(pf === 'mac' ? 'main.x.setup_env.018' : 'main.x.setup_env.019'), wp, ww && !wNo ? { hint: ww.hint, why: ww.why } : {});
  slowOf(r, 'whisper');
  if (pf === 'windows' && ctx.bundle && ctx.asrReady === false && !r.ok) out.whisper = { state: 'later', note: TXT('asr.rt.later', { mb: ASRRT.mb(ASRRT.total(readModels(ctx)[ASRRT.RT])) }), detail: wp };   /* winasr79：全包版不附語音辨識元件，第一次做逐字稿才下載＝不算缺 */
  const sc = (T.vlm || {}).start_cmd || ''; const exe0 = (sc.match(/^\s*(\S+)/) || [])[1] || '';
  const exe = pf === 'mac' ? (exe0.includes('/') ? exe0 : which(exe0 || 'llama-server')) : (() => { const m = sc.match(/cd\s+("?)([^&"]+)\1\s*&&\s*(\S+)/i); if (m) return path.win32.join(m[2].trim(), m[3]); const a = splitCmd(sc), x = a && a[0] || ''; return x ? (path.win32.isAbsolute(x) ? x : which(x) || '') : ''; })();   // Windows：舊式「cd … && llama-server.exe」或新式第一個字（C4-8：直接路徑，可含引號／中文／空白；沒路徑就找 PATH）
  const cdDir = pf === 'windows' ? ((sc.match(/cd\s+("?)([^&"]+)\1\s*&&/i) || [])[2] || '').trim() : '';   // Windows start_cmd 先 cd 到 llama 資料夾，模型相對路徑（..\models\x.gguf）要從那裡算
  const models = [...sc.matchAll(/(?:-m|--mmproj)\s+(?:"([^"]+?\.gguf)"|(\S+?\.gguf))/g)].map(m => ({ 2: m[1] || m[2] })).map(m => m[2].startsWith('~') ? P(pf).join(ctx.homedir || os.homedir(), m[2].slice(1)) : cdDir && !path.win32.isAbsolute(m[2]) ? path.win32.join(cdDir, m[2]) : m[2]);
  const exeOk = !!exe && exists(exe), miss = models.filter(m => !exists(m));
  /* C4-5：我們管的千問模型（start_cmd 用到清單裡 vlmChoice 挑的那個）沒下載＝中性狀態 'later'（不是紅色）：第一次用到時才問、下載（C4-3）；C 級電腦（記憶體不夠）說明會用簡化挑選。自訂路徑缺檔照舊紅。 */
  const mf = readModels(ctx), vch = Object.keys(mf).length ? vlmChoice(mf, { pick: ctx.vlmPick, platform: pf, memGb: ctx.memGb, arch: ctx.arch, env: ctx.env }) : null, vm = vch && mf[vch.model_id], vf = vm && (vm.files || []).find(x => x.role === 'model');
  const managed = !!vf && models.some(m => P(pf).basename(m) === vf.name), gb = vm ? Math.round((vm.files || []).reduce((a, f) => a + (f.size || 0), 0) / 107374182.4) / 10 : 0;
  const vlmInfo = vch ? { model_id: vch.model_id, tier: vch.tier, mem_gb: vch.mem_gb, gb, name: vm ? TXT(vm.label_key) : '', managed, exe_ok: exeOk, backend: vch.backend || null, device: vch.device || '', vram_gb: vch.vram_gb == null ? null : vch.vram_gb } : null;
  const gpuNote = vch && pf === 'windows' && vch.backend ? TXT('main.x.setup_env.020') + gpuText(vch) : '';   // C4-8：Windows 多顯示「用哪張卡／Vulkan 或 CPU」
  if (exeOk && managed && miss.length && miss.every(m => P(pf).basename(m) === vf.name || (vm.files || []).some(f => f.name === P(pf).basename(m)))) {
    out.llm = { state: 'later', note: (vch.tier === 'C' ? TXT('setup.vlm.low', { mem: vch.mem_gb }) : TXT('setup.vlm.later', { name: vlmInfo.name, gb })) + gpuNote, detail: exe };
  } else set('llm', exeOk && models.length && !miss.length, !exeOk ? TXT(pf === 'windows' ? 'setup.vlm.noExeWin' : 'setup.vlm.noExe') : !models.length ? TXT('main.x.setup_env.022') : miss.length ? TXT('main.x.setup_env.023', { list: miss.map(m => P(pf).basename(m)).join(TXT('main.x.setup_env.021')) }) : TXT('main.x.setup_env.024', { name: vlmInfo && vlmInfo.name || 'Qwen3-VL' }) + gpuNote, exe || sc.slice(0, 80));
  if (pf === 'mac') {   /* 逐字稿模型：Qwen3-ASR＋對齊器（Mac）；舊位置（Hugging Face 快取）有就算已就緒 */
    const ids = ['qwen3-asr-1.7b', 'qwen3-aligner-0.6b'].filter(k => mf[k]), mroot = ctx.modelsRoot || (ctx.env || process.env).EDITDESK_MODELS_DIR || path.join(ctx.appDir || '', 'models');
    const MDLm = require('./modeldl'), have = ctx.haveModel || MDLm.haveModel, miss2 = ids.filter(k => !have(k, mf[k], mroot, ctx.homedir, ctx.env)), gb2 = Math.round(ids.filter(k => miss2.includes(k)).reduce((a, k) => a + mf[k].files.reduce((b, f) => b + f.size, 0), 0) / 107374182.4) / 10;
    if (ids.length) out.asr_model = miss2.length ? { state: 'later', note: TXT('setup.asr.later', { gb: gb2 }), detail: '' } : { state: 'ok', note: TXT('setup.asr.ok'), detail: '' };
    out.asr_miss = miss2;
  }
  const c = ctx.cli ? ctx.cli() : {};
  set('ai', !!(c.claude || c.codex), c.claude ? 'Claude Code' : c.codex ? 'Codex' : TXT('main.x.setup_env.025'), c.claude || c.codex || '');
  const brewPath = pf === 'mac' ? ['/opt/homebrew/bin/brew', '/usr/local/bin/brew', which('brew')].find(x => x && exists(x)) || '' : '';
  if (ctx.bundle) {   // N2 親友版：全包版（App 內附 Resources/bundle）的工具標「已內附」
    const inB = x => !!x && String(x).startsWith(ctx.bundle);
    for (const k of ['ffmpeg', 'mpv', 'venv', 'whisper']) if (out[k] && out[k].state === 'ok' && inB(out[k].detail)) out[k].bundled = true;
    if (out.venv && out.venv.bundled && out.python && out.python.state === 'ok') Object.assign(out.python, { bundled: true, note: out.venv.pyv ? 'Python ' + out.venv.pyv : String(out.venv.note), detail: out.venv.detail });   /* winnv：電腦另外裝了系統 Python 時，這列仍顯示內附的版本 */
  }
  const asrMiss = out.asr_miss || []; delete out.asr_miss;
  return { platform: pf, os: macosInfo(ctx), appDir: ctx.appDir, zone: ctx.zone, vlm: vlmInfo, asr_miss: asrMiss, items: ITEMS.filter(i => !i.macOnly || pf === 'mac').map(i => { const o = Object.assign({}, i, out[i.key]); if (NAME_KEY[i.key]) o.name = TXT(NAME_KEY[i.key]); if (o.hintKey) o.hint = TXT(o.hintKey); delete o.hintKey; delete o.macOnly; return o; }), brew: pf === 'mac' ? !!brewPath : null, brewPath };
}
/* winnv：Windows 全包版語音辨識用哪個 Python：沒有安裝精靈的 venv、或那個 venv 裡沒裝 faster-whisper（舊版／別人另外建的空環境）＝用內附的。core/common.load_tools 同一套規則 */
function bundleWhisperPy(wp, bundlePy, exists) {
  exists = exists || fs.existsSync; if (!wp) return bundlePy;
  const d = path.win32.dirname(wp); if (path.win32.basename(d).toLowerCase() !== 'scripts') return wp;   // 自訂的一般 Python：照使用者設定
  return exists(path.win32.join(path.win32.dirname(d), 'Lib', 'site-packages', 'faster_whisper')) ? wp : bundlePy;
}
async function findBasePython(ctx, pf) {   // 建 venv 用的 Python（3.10～3.13；mlx 需要 3.10+，tests 的 audioop 3.13 已移除→首選 3.12）
  const exists = ctx.exists || fs.existsSync, which = ctx.which || (() => ''), c = [];
  if (pf === 'mac') c.push('/opt/homebrew/bin/python3.12', '/usr/local/bin/python3.12', which('python3.12'), '/opt/homebrew/bin/python3.13', '/opt/homebrew/bin/python3.11', which('python3'));
  else c.push(which('python'), which('py'));
  for (const x of c.filter((x, i, a) => x && a.indexOf(x) === i)) {
    if (!exists(x)) continue; if (pf === 'mac' && x === '/usr/bin/python3') continue;   // 系統的 3.9（沒裝 CLT 還會跳安裝視窗）
    const args = /(^|[\\/])py(\.exe)?$/i.test(x) ? ['-3.12', '-c'] : ['-c'];
    const r = await ctx.run(x, [...args, 'import sys;print("%d.%d.%d"%sys.version_info[:3])']); if (!r.ok) continue;
    const ver = r.text.trim().split(/\r?\n/).pop(), m = ver.match(/^3\.(\d+)/); if (m && +m[1] >= 10 && +m[1] <= 13) return { exe: x, ver, py: args.length > 1 ? args.slice(0, 1) : [] };
  }
  return null;
}

/* ---------- 安裝步驟 ----------
   state：detect() 的結果（或測試給的 { items:[{key,state}], brew, base, venv }）；keys：要裝哪些（沒給＝缺的必要項）
   每步 { item, label, kind:'run'|'manual', file, args, env?, show（顯示用指令）, askpass? } */
function plan(state, o) {
  o = o || {}; const pf = plat(o.platform || state.platform || process.platform), PP = P(pf), hd = o.homedir || os.homedir();
  const st = {}; for (const i of state.items || []) st[i.key] = i;
  const missing = k => st[k] && st[k].state !== 'ok';
  const keys = (o.keys && o.keys.length ? o.keys : ITEMS.filter(i => i.need === 'required' && (st[i.key] || {}).state !== 'later').map(i => i.key)).filter(missing).filter(k => st[k].why !== 'slow');   /* bundlefix：偵測逾時（why:'slow'）不是缺少，不排安裝步驟，只請使用者重新檢查 */
  const want = new Set(keys);
  if (want.has('whisper') && missing('venv')) want.add('venv');   // 語音辨識裝在 venv 裡
  if (((want.has('llm') || want.has('asr_model')) && pf === 'mac' || want.has('llm') && pf === 'windows' && state.vlm && state.vlm.managed && state.vlm.tier !== 'C') && missing('venv')) want.add('venv');   /* winmon：Windows 看圖模型也走 model_dl（要 venv 的 Python） */   // 模型下載（core/model_dl.py）用 venv 的 Python 跑
  if (want.has('venv') && missing('python')) want.add('python');
  const venvOk = st.venv && st.venv.state === 'ok';
  const vdir = venvOk && st.venv.venv ? PP.dirname(PP.dirname(st.venv.venv)) : venvTarget(o.rawVenv, { platform: pf, appDir: o.appDir || state.appDir, homedir: hd });
  const vpy = venvOk && st.venv.venv ? st.venv.venv : venvPython(vdir, pf);
  const base = (st.python && st.python.base) || (pf === 'mac' ? '/opt/homebrew/bin/python3.12' : 'py');
  const baseArgs = /(^|[\\/])py(\.exe)?$/i.test(base) ? ['-3.12'] : [];
  const bm = pf === 'mac' && !!o.bundle, inB = x => bm && !!x && String(x).startsWith(o.bundle);   /* bundlefix：Mac 全包版元件（.app 內的 Python／ffmpeg／libmpv）壞了＝只給「重新下載 Atro」手動步驟；絕不 pip 寫進 .app（會弄壞簽章）、不要求裝 Homebrew（12/08 設計 §3.4，比照 Windows pyExtra 保護） */
  const noPip = bm && (inB(vpy) || want.has('python')), redo = item => add({ item, label: TXT('setup.bundle.redo'), kind: 'manual', show: TXT('setup.bundle.redo.how') });
  const steps = [], add = s => { s.show = s.show || [s.file, ...(s.args || [])].map(q).join(' '); steps.push(s); };
  const inBundle = pf === 'windows' && !!o.bundle && !!o.pyExtra && String(vpy).startsWith(o.bundle);   /* winnv：全包版用內附 Python（附 pip）；套件裝到使用者資料夾（pyExtra），更新 App 不會清掉、也不寫進安裝資料夾 */
  const pip = (item, label, pkgs) => add({ item, label, kind: 'run', file: vpy, ...(inBundle ? { env: { PIP_USER: '0' } } : {}), args: ['-m', 'pip', 'install', '--disable-pip-version-check', ...(inBundle ? ['--prefix', o.pyExtra] : []), ...(pkgs[0] === 'pip' ? ['--upgrade'] : []), ...pkgs] });   // 只有 pip 自己升級；套件不加 --upgrade（舊 venv 已有的版本不動）
  if (bm) { for (const k of ['python', 'ffmpeg', 'mpv']) if (want.has(k)) redo(k); }
  else if (pf === 'mac') {
    const brew = o.brewPath || state.brewPath || '/opt/homebrew/bin/brew';   // 還沒裝 Homebrew：Apple 晶片裝在 /opt/homebrew
    const needBrew = ['python', 'ffmpeg', 'mpv'].some(k => want.has(k)) && state.brew === false;   /* C4-5：llm 不再需要 Homebrew（llama-server 隨 App 附帶；模型走 model_dl） */
    if (needBrew) add({ item: 'brew', label: TXT('main.x.setup_env.026'), kind: 'run', file: '/bin/bash', args: ['-c', BREW_INSTALL], env: { NONINTERACTIVE: '1' }, askpass: true, show: BREW_INSTALL });
    if (want.has('python')) add({ item: 'python', label: TXT('main.x.setup_env.027'), kind: 'run', file: brew, args: ['install', 'python@3.12'] });
    if (want.has('ffmpeg')) add({ item: 'ffmpeg', label: TXT('main.x.setup_env.028'), kind: 'run', file: brew, args: ['install', 'ffmpeg'] });
    if (want.has('mpv')) add({ item: 'mpv', label: TXT('main.x.setup_env.029'), kind: 'run', file: brew, args: ['install', 'mpv'] });
  } else {
    const wg = (item, label, id) => add({ item, label, kind: 'run', file: 'winget', args: ['install', '-e', '--id', id, '--scope', 'user', '--accept-package-agreements', '--accept-source-agreements', '--disable-interactivity'] });
    if (want.has('python')) wg('python', TXT('main.x.setup_env.027'), 'Python.Python.3.12');
    if (want.has('ffmpeg')) wg('ffmpeg', TXT('main.x.setup_env.028'), 'Gyan.FFmpeg');
    if (want.has('mpv')) add({ item: 'mpv', label: TXT('main.x.setup_env.030'), kind: 'manual', show: TXT('main.x.setup_env.031') });
  }
  if (want.has('venv') && noPip) redo('venv');
  else if (want.has('venv')) {
    if (!venvOk) add({ item: 'venv', label: TXT('main.x.setup_env.032', { dir: vdir }), kind: 'run', file: base, args: [...baseArgs, '-m', 'venv', vdir] });
    pip('venv', TXT('main.x.setup_env.033'), ['pip']);
    pip('venv', TXT('main.x.setup_env.034'), VENV_PKGS);
  }
  if (want.has('whisper') && noPip) redo('whisper');
  else if (want.has('whisper') && inBundle) add({ item: 'whisper', label: TXT('asr.rt.step'), kind: 'run', file: vpy, args: ['-I', '-X', 'utf8', PP.join(o.zone || state.zone || '', 'core', 'model_dl.py'), 'ensure', ASRRT.RT] });   /* winasr79：全包版走下載器（鎖版本與雜湊），不用 pip */
  else if (want.has('whisper')) pip('whisper', TXT(pf === 'mac' ? 'main.x.setup_env.035' : 'main.x.setup_env.036'), WHISPER_PKGS[pf]);
  const zone = o.zone || state.zone || '', dl = (item, label, mid) => add({ item, label, kind: 'run', file: vpy, args: ['-I', '-X', 'utf8', PP.join(zone, 'core', 'model_dl.py'), 'ensure', mid] });   /* C4-5：下載走 core/model_dl.py（續傳、sha256、進度 JSON 行進 log） */
  if (want.has('asr_model') && pf === 'mac') for (const mid of state.asr_miss && state.asr_miss.length ? state.asr_miss : ['qwen3-asr-1.7b', 'qwen3-aligner-0.6b']) dl('asr_model', TXT('setup.asr.step', { name: mid }), mid);
  if (want.has('llm')) {
    if (pf === 'mac') {
      const v = state.vlm;
      if (v && v.exe_ok === false) add({ item: 'llm', label: TXT('setup.vlm.noExe'), kind: 'manual', show: 'brew install llama.cpp' });   /* 沒內附也沒有 Homebrew 版（開發模式）：不替使用者裝 Homebrew，只說明 */
      if (v && v.managed && v.tier !== 'C') dl('llm', TXT('setup.vlm.step', { name: v.name, gb: v.gb }), v.model_id);
    } else {   /* winmon：Windows 看圖模型自動下載（core/model_dl.py，續傳＋sha256）；llama-server 全包版已內附，真的找不到才請人處理（不叫使用者自己下載模型） */
      const v = state.vlm;
      if (v && v.exe_ok === false) add({ item: 'llm', label: TXT('setup.vlm.noExeWin'), kind: 'manual', show: TXT('setup.vlm.noExeWin') });
      if (v && v.managed && v.tier !== 'C') dl('llm', TXT('setup.vlm.step', { name: v.name, gb: v.gb }), v.model_id);
      else if (!v) add({ item: 'llm', label: TXT('setup.vlm.noExeWin'), kind: 'manual', show: TXT('setup.vlm.noExeWin') });
    }
  }
  if (want.has('ai')) {
    if (pf === 'mac') add({ item: 'ai', label: TXT('main.x.setup_env.039'), kind: 'run', file: '/bin/bash', args: ['-c', 'curl -fsSL https://claude.ai/install.sh | bash'] });
    else add({ item: 'ai', label: TXT('main.x.setup_env.040'), kind: 'run', file: 'powershell.exe', args: ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', 'irm https://claude.ai/install.ps1 | iex'] });
  }
  return { platform: pf, venv: vdir, keys: [...want], steps };
}
function q(s) { s = String(s); return /^[\w@%+=:,./\\-]+$/.test(s) ? s : '"' + s.replace(/(["\\$`])/g, '\\$1') + '"'; }

/* ---------- AI CLI 登入狀態（N2 親友版 2026-11-25）：沒裝／沒登入／登入過期／已登入，main.js 右欄與環境檢查共用 ----------
   authParse：狀態指令（claude auth status／codex login status）的結束碼＋輸出 → 'ok'｜'out'｜'expired'｜null（查不出來）
   authExpired：CLI 印出的登入失效訊息（終端機輸出、對話回合錯誤、狀態指令）；先去掉終端機控制碼。只認明確的失效字句，AI 回答裡提到「過期」不算 */
const AUTH_EXPIRED = /please run \/login|oauth token (?:has )?expired|(?:access|auth(?:entication)?) token (?:has )?expired|invalid api key|authentication_error|could not be refreshed|refresh token (?:was already used|is invalid|has expired|expired)|\b401\b[^\n]{0,24}unauthori[sz]ed|(?:log|sign) ?in again/i;
const ANSI = /\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-9;?]*[ -\/]*[@-~]|\x1b[()][0-9A-B]|\r/g;
function authExpired(s) { return AUTH_EXPIRED.test(String(s || '').replace(ANSI, '')); }
function authParse(cli, code, out) {
  if (code == null) return null; out = String(out || '');
  if (authExpired(out)) return 'expired';
  if (cli === 'codex') return code === 0 && !/not logged in/i.test(out) ? 'ok' : 'out';
  return code === 0 && !/"loggedIn"\s*:\s*false/.test(out) ? 'ok' : 'out';
}

/* ---------- AI 登入引導（aiboard 2026-12-07，評估 U1～U3、D3、D4）：純規則、不花用量；main.js 右欄與 setuptest.js 共用 ----------
   failWhy(text, stage)：終端機輸出（安裝／登入／試一句）→ 原因鍵（side.why.<鍵>、side.next.<鍵>）或 ''（認不出來）。stage：install｜login｜probe；方案／額度只在 login、probe 認（安裝時的 403 多半是網路）
   probeWhy(code, out)：登入後試一句的結果 → 'ok'｜'plan'｜'quota'｜'expired'｜'fail'
   tailLines(raw, n)：終端機原始輸出 → 去控制碼、處理 \r 覆寫，留最後 n 行
   maskPrivate(s, o)：遮家目錄、使用者名稱、電腦名稱、信箱、登入網址的參數（D3）
   helpPrompt(tpl, v)：求救提示詞（佔位符一次代入，終端機文字裡的大括號不會被當成佔位符） */
const WHY_RULES = [   // 順序有意義：額度在方案前面（Codex 額度訊息裡有「Upgrade to Pro」）
  ['quota', /usage limit|rate[ _]limit|limit (?:reached|exceeded)|insufficient_quota|exceeded your (?:current )?quota|credit balance is too low|out of credits|you'?ve hit your|resets? (?:at|in) \d|\b429\b/i, 'acct'],
  ['plan', /not (?:included|available) (?:in|on|with) your (?:current )?(?:plan|subscription)|does not have access to claude code|(?:requires|need) (?:a )?(?:paid|pro|plus|max|team)\b[^\n]{0,20}(?:plan|subscription)|upgrade (?:your plan|to (?:pro|plus|max|team))|no active subscription|subscription (?:is )?(?:required|not found|inactive)|free plan|not entitled|permission_error|\b403\b[^\n]{0,30}forbidden/i, 'acct'],
  ['arch32', /32-bit|x86 is not supported|unsupported (?:cpu )?architecture|not a valid win32 application|requires (?:a )?64-bit/i],
  ['cmd', /'?irm'? is not recognized|irm\s*:\s*the term|'curl' is not recognized/i],
  ['policy', /running scripts is disabled|execution ?polic(?:y|ies)/i],
  ['cert', /certificate|unable to get local issuer|self[- ]signed|ssl (?:connect )?error|tls handshake|schannel|crypt_e_|revocation|curl: \((?:35|51|60)\)/i],
  ['proxy', /\bproxy\b|\b407\b|tunnel connection failed/i],
  ['net', /could not resolve host|getaddrinfo|enotfound|etimedout|timed? ?out|network is unreachable|connection (?:refused|reset|timed out)|failed to connect|no route to host|unable to connect|remote name could not be resolved|econnreset|econnrefused|curl: \((?:6|7|28|56)\)/i],
  ['port', /address already in use|eaddrinuse|port 1455/i],
  ['disk', /no space left|enospc|not enough (?:disk )?space/i],
  ['av', /being used by another process|ebusy|access (?:is|to the path [^\n]* is) denied|eperm|operation not permitted|permission denied|virus|quarantin|blocked by (?:your )?(?:antivirus|defender|security)/i],
  ['keychain', /keychain|errsec|seckeychain/i],
  ['path', /'?(?:claude|codex)'? is not recognized|(?:claude|codex): command not found|command not found: (?:claude|codex)/i],
];
function failWhy(text, stage) {
  const s = String(text || '').replace(ANSI, ''); if (!s.trim()) return '';
  for (const [k, re, only] of WHY_RULES) { if (only === 'acct' && stage === 'install') continue; if (re.test(s)) return k; }
  return '';
}
function probeWhy(code, out) {
  out = String(out || '').replace(ANSI, '');
  let j = null; try { const m = out.match(/\{[\s\S]*\}\s*$/); if (m) j = JSON.parse(m[0]); } catch (e) {}
  const bad = code !== 0 || (j && (j.is_error === true || /error/i.test(String(j.subtype || ''))));
  if (authExpired(out)) return 'expired';
  const w = failWhy(bad ? out : out.replace(/(":\s*)-?\d[\d.eE+-]*/g, '$10'), 'probe'); if (w === 'plan' || w === 'quota') return w;   // rv1207：成功時先拿掉 JSON 數值（用量 429 個 token 曾被當成 HTTP 429＝額度用完）
  return bad ? 'fail' : 'ok';
}
function tailLines(raw, n) {
  const s = String(raw || '').replace(/\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-9;?]*[ -\/]*[@-~]|\x1b[()][0-9A-B]|\x1b[=>78]/g, '').replace(/\r\n/g, '\n');
  const L = s.split('\n').map(l => { const p = l.split('\r'); let v = p[0]; for (let i = 1; i < p.length; i++) v = p[i] + v.slice(p[i].length); return v.replace(/[\x00-\x08\x0b-\x1f\x7f]/g, '').replace(/\s+$/, ''); });
  while (L.length && !L[L.length - 1]) L.pop(); while (L.length && !L[0]) L.shift();
  return L.slice(-(n || 40)).join('\n');
}
function maskPrivate(s, o) {
  o = o || {}; s = String(s || '');
  const esc = x => x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const home = String(o.home || '').replace(/[\\/]+$/, '');
  if (home.length > 3) for (const h of new Set(/^[A-Za-z]:/.test(home) ? [home, home.replace(/\\/g, '/')] : [home])) s = s.replace(new RegExp(esc(h) + '(?=[\\\\/\\s"\'\\]),:;>|<]|$)', 'gi'), '~');   // rv1207：加 > | <（PowerShell 提示列「PS C:\\Users\\王 小明>」原本只遮到名字、姓氏外洩）
  s = s.replace(/\b([A-Za-z]:[\\/]+Users[\\/]+)(?:[^\\/\r\n"'<>|]+?(?=[\\/])|[^\\/\s"']+)/gi, '$1<user>').replace(/(\/(?:Users|home)\/)[^\/\s"']+/g, '$1<user>');
  s = s.replace(/[\w.+-]+@[\w-]+(?:\.[\w-]+)+/g, '<email>');
  s = s.replace(/(https?:\/\/[^\s?"'<>]+)\?[^\s"'<>]+/g, '$1?…');
  const hn = String(o.host || '').replace(/\.(?:local|lan|home)$/i, ''); if (hn.length >= 2) s = s.replace(new RegExp(esc(hn) + '(?:\\.(?:local|lan|home))?', 'gi'), '<host>');
  const u = String(o.user || ''); if (u.length >= 2 && !/^(?:user|admin|root)$/i.test(u)) s = s.replace(new RegExp('(^|[^\\w])' + esc(u) + '(?![\\w])', 'gi'), '$1<user>');
  return s;
}
function helpPrompt(tpl, v) { v = v || {}; return String(tpl || '').replace(/\{(\w+)\}/g, (m, k) => v[k] != null ? String(v[k]) : m); }

/* ---------- 執行 ----------
   o：{ dryRun, from（從第幾步開始，重試用）, onLog(line), onStep({i,n,step,state}), logFile, appDir, spawn }；回 { ok, failed?（失敗那步的序號）, code?, manual:[…] } */
let current = null;
async function run(p, o) {
  o = o || {}; const steps = p.steps || [], n = steps.length, from = Math.max(0, o.from || 0);
  const log = s => { const line = new Date().toISOString().slice(11, 19) + ' ' + s; try { o.onLog && o.onLog(line); } catch (e) {} if (o.logFile && !o.dryRun) { try { fs.mkdirSync(path.dirname(o.logFile), { recursive: true }); fs.appendFileSync(o.logFile, line + '\n'); } catch (e) {} } };
  const manual = [];
  for (let i = from; i < n; i++) {
    const s = steps[i];
    try { o.onStep && o.onStep({ i, n, step: s, state: 'run' }); } catch (e) {}
    log(TXT('main.x.setup_env.041', { i: i + 1, n, label: s.label }) + (s.kind === 'manual' ? TXT('main.x.setup_env.042') : '') + '\n  ' + s.show);
    if (s.kind === 'manual') { manual.push(i); try { o.onStep && o.onStep({ i, n, step: s, state: 'manual' }); } catch (e) {} continue; }
    if (o.dryRun) { try { o.onStep && o.onStep({ i, n, step: s, state: 'dry' }); } catch (e) {} continue; }
    const env = Object.assign({}, process.env, s.env || {}, { PYTHONUTF8: '1', PIP_NO_INPUT: '1' });
    if (s.askpass) env.SUDO_ASKPASS = askpassScript(o.appDir || appDir());
    const tail = [];   /* winfix71：這一步最後幾行輸出（失敗時交給畫面顯示原文；以前畫面只說「看訊息」卻沒有訊息） */
    const code = await new Promise(res => {
      let ch; try { ch = (o.spawn || require('child_process').spawn)(s.file, s.args || [], { env, windowsHide: true }); } catch (e) { log(TXT('main.x.setup_env.043', { e: e.message })); tail.push(String(e.message).slice(0, 400)); return res(-1); }
      current = ch; let buf = '';
      const feed = d => { buf += String(d); const parts = buf.split(/\r?\n|\r/); buf = parts.pop(); for (const l of parts) if (l.trim()) { log('  ' + l.slice(0, 400)); tail.push(l.trim().slice(0, 400)); if (tail.length > 8) tail.shift(); } };
      ch.stdout && ch.stdout.on('data', feed); ch.stderr && ch.stderr.on('data', feed);
      ch.on('error', e => { log(TXT('main.x.setup_env.043', { e: e.message })); tail.push(String(e.message).slice(0, 400)); res(-1); });
      ch.on('close', c => { if (buf.trim()) { log('  ' + buf.slice(0, 400)); tail.push(buf.trim().slice(0, 400)); if (tail.length > 8) tail.shift(); } res(c == null ? -1 : c); });
    });
    current = null;
    if (code !== 0) { log(TXT('main.x.setup_env.044', { code })); try { o.onStep && o.onStep({ i, n, step: s, state: 'fail', code }); } catch (e) {} return { ok: false, failed: i, code, manual, tail }; }
    log(TXT('main.x.setup_env.045')); try { o.onStep && o.onStep({ i, n, step: s, state: 'done' }); } catch (e) {}
  }
  return { ok: true, manual };
}
function stop() { if (current) { try { current.kill(); } catch (e) {} return true; } return false; }
function askpassScript(dir) {   // sudo -A 用：macOS 系統對話框問電腦密碼（密碼只交給 sudo，不寫檔、不記錄）
  const f = path.join(dir, 'setup', 'askpass.sh');
  fs.mkdirSync(path.dirname(f), { recursive: true });
  /* M5：語言字串不拼進 AppleScript／shell 原始碼——一律當 osascript 的參數（argv），每個參數用單引號整段跳脫 */
  const q = x => "'" + String(x).replace(/'/g, "'\\''") + "'", app = process.env.EDITDESK_APP_NAME || 'Atro';
  fs.writeFileSync(f, '#!/bin/sh\nexec /usr/bin/osascript -e \'on run argv\' -e \'text returned of (display dialog (item 1 of argv) default answer "" with hidden answer with title (item 2 of argv))\' -e \'end run\' -- ' + q(TXT('main.x.setup_env.046', { app })) + ' ' + q(TXT('main.x.setup_env.047', { app })) + '\n', { mode: 0o700 });
  return f;
}

/* 語音辨識沒用到 GPU（cudachk）：d＝core/asr.diagnose 的結果。看得到 NVIDIA、辨識卻走 CPU 且沒按過〔不再提醒〕才提醒；
   dl＝要不要給〔下載 CUDA 加速〕（缺 cublas 或載入失敗、還沒下載過、驅動夠新） */
function cudaRemind(d, o) {
  o = o || {}; if (!d || !d.nvidia || d.device !== 'cpu') return { show: false, dl: false };
  return { show: !o.off, dl: !o.installed && (d.reason === 'no_cublas' || d.reason === 'load_failed') && driverOk(d.driver, d.min_driver || CUDA_MIN_DRIVER) };
}
/* 77g4：顯示卡編碼（NVENC）試編的錯誤文字 → 是不是「驅動太舊」。需要的版本用 ffmpeg 自己講的（每版 ffmpeg 不同），它沒講才用 NVENC_DRIVER（內附的 ffmpeg 要 610 以上）。不是驅動太舊＝null */
const NVENC_TRY = ['-v', 'error', '-f', 'lavfi', '-i', 'color=c=gray:s=640x360:r=24:d=0.2', '-c:v', 'h264_nvenc', '-pix_fmt', 'yuv420p', '-f', 'null', '-'], NVENC_DRIVER = '610';
function nvencOld(text) {
  const t = String(text || ''); if (!/driver does not support the required nvenc api|minimum required nvidia driver for nvenc/i.test(t)) return null;
  const m = /minimum required nvidia driver for nvenc is\s+v?(\d+(?:\.\d+)?)/i.exec(t); return { min: m ? m[1] : NVENC_DRIVER };
}
/* 自我檢測的「語音辨識加速」段落（給人看；錯誤回報也帶這段）。t＝語言檔查字；other＝非 NVIDIA 的顯示卡名稱 */
function asrGpuText(d, t, other) {
  const L = [t('asrgpu.title')];
  if (!d) L.push(t('asrgpu.unknown'));
  else if (d.device === 'mlx') { L.push(t('asrgpu.mac')); if (d.last) L.push(d.last); }
  else {
    L.push(d.nvidia ? t('asrgpu.gpu', { name: d.gpu || 'NVIDIA', drv: d.driver || '?' }) : t('asrgpu.noGpu', { other: other ? ' (' + other + ')' : '' }));
    L.push(d.device === 'cuda' ? t('asrgpu.cuda') : t('asrgpu.cpu', { why: t('asrgpu.why.' + d.reason, { min: d.min_driver || CUDA_MIN_DRIVER }) }));
    L.push(d.cublas ? t('asrgpu.found', { path: d.cublas, src: t('asrgpu.src.' + d.source) }) : t('asrgpu.notFound'));
    if (d.error) L.push(t('asrgpu.error', { e: d.error }));
    if (d.last) L.push(d.last);
    L.push('[device=' + d.device + ' reason=' + (d.reason || '-') + ' source=' + (d.source || '-') + ']');
  }
  return L.join('\n');
}
/* ---------- wininst（2026-12-23）：啟動與長時間工作的環境防護（純函式；tests/test_wininst.js） ----------
   waitService：等背景服務起來。o.ping()→Promise＜有沒有回應＞、o.alive()＝服務行程還在不在、o.onWait(已等毫秒)＝每圈通知一次（可省）。
     行程還活著就等到 maxMs（預設 90 秒：第一次啟動被防毒掃描拖慢，以前固定 10 秒常不夠）；行程已經結束＝立刻回 'dead'（不用等滿）。回 'up'｜'dead'｜'slow'。
   wantAwake／Awake：任務列有工作在跑（state＝running）時擋住系統睡眠（螢幕照樣可以關），都做完就放行。blocker＝Electron 的 powerSaveBlocker（或回傳它的函式；測試給假的）。 */
async function waitService(o) {
  const step = o.step || 200, max = o.maxMs || 90000, sleep = o.sleep || (ms => new Promise(r => setTimeout(r, ms))), now = o.now || Date.now, t0 = now();
  for (;;) {
    await sleep(step);
    try { if (await o.ping()) return 'up'; } catch (e) {}
    if (!o.alive()) return 'dead';
    if (now() - t0 >= max) return 'slow';
    try { o.onWait && o.onWait(now() - t0); } catch (e) {}
  }
}
function wantAwake(tasks) { for (const t of tasks || []) if (t && t.state === 'running') return true; return false; }
class Awake {
  constructor(blocker) { this.b = blocker; this.id = null; }
  sync(want) {
    try {
      const b = typeof this.b === 'function' ? this.b() : this.b; if (!b) return false;
      if (want && this.id == null) this.id = b.start('prevent-app-suspension');
      else if (!want && this.id != null) { const id = this.id; this.id = null; b.stop(id); }
    } catch (e) {}
    return this.id != null;
  }
}

module.exports = { waitService, wantAwake, Awake, macosInfo, cudaRemind, nvencOld, NVENC_TRY, asrGpuText, loadWhy, bundleWhisperPy, CUDA_ID, CUDA_MIN_DRIVER, driverOk, cudaExePath, fallbackCmd, usesCuda, gpuText, splitCmd, cpuCmd, usesVulkan, parseListDevices, pickBackend, probeLlama, setGpu, getGpu, refreshGpu, setLocale, readModels, APP_DIR_NAME, appDir, resolveAppPath, pickVlm, vlmChoice, detectMemGb, availMemGb, vlmGate, expandTokens, resolveTools, venvTarget, venvPython, ITEMS, VENV_PKGS, WHISPER_PKGS, detect, plan, run, stop, authParse, authExpired, failWhy, probeWhy, tailLines, maskPrivate, helpPrompt, parseVmStat, parseMemPressure, gateLevel };

if (require.main === module) {   // 命令列 dry-run：照「缺哪些」產生步驟清單（不檢查、不執行）
  const A = process.argv.slice(2), arg = k => { const i = A.indexOf(k); return i >= 0 ? A[i + 1] : ''; };
  const pf = plat(arg('--platform') || process.platform), ad = arg('--appdir') || appDir({ platform: pf });
  const miss = (arg('--missing') || ITEMS.map(i => i.key).join(',')).split(',').filter(Boolean);
  const st = { platform: pf, appDir: ad, brew: !A.includes('--no-brew'), items: ITEMS.map(i => ({ key: i.key, state: miss.includes(i.key) ? 'missing' : 'ok' })) };
  const p = plan(st, { platform: pf, appDir: ad, keys: (arg('--keys') || '').split(',').filter(Boolean) });
  if (!A.includes('--dry-run')) { console.error('只支援 --dry-run（真正安裝請用 App 的 工具 > 安裝精靈）'); process.exit(2); }
  console.log(JSON.stringify({ platform: p.platform, venv: p.venv, keys: p.keys, steps: p.steps.map(s => ({ item: s.item, label: s.label, kind: s.kind, cmd: s.show })) }, null, 1));
}
