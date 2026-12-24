/* memwd.js —— 記憶體 Watchdog（2026-11-27，作者核准；純 Node、不碰 Electron，測試用假取樣／假動作）
   目的：App 執行中盯記憶體，避免吃太多導致崩潰／閃退／系統卡死（16 GB Mac）。main.js 的 MEMWD 區塊把動作接上去。
   四級：0 ok｜1 notice（注意）｜2 warn（警告）｜3 crit（危急）。動作（累加）：
     注意＝自動存檔、暫停背景代理檔／縮圖、背景排程不開新工作；警告＝再關閒置 llama-server、縮小 mpv vd-queue、狀態提示；
     危急＝再中止正在跑的分析（可續跑，不丟成果）、提示一次請關其他 App。解除＝回落後撐過 holdMs 才降一級（遲滯），降級時反向恢復。
   ★ 門檻集中在 CFG（改這裡就好）。判斷依據：「系統空閒％」＋「系統壓力等級」兩個一起看，取較嚴重者：
     Mac＝sysctl kern.memorystatus_level（＝memory_pressure 印的 System-wide memory free percentage，含可壓縮／可回收）、kern.memorystatus_vm_pressure_level（1／2／4；只用 4）、vm.compressor.swapper.swapouts_total（換出速率，提早的訊號，見 CFG 註解）；
     Windows＝os.freemem／os.totalmem（freemem＝可用實體記憶體，已含待命快取）。取樣用 koffi 直接呼叫 sysctlbyname（約 2 微秒，不 spawn 行程）；
     各部分 RSS（要 spawn ps）只在換級時與「非 ok 狀態每 snapMs」取一次。 */
(function (root) {
  'use strict';
  const LV = { ok: 0, notice: 1, warn: 2, crit: 3 }, LV_NAME = ['ok', 'notice', 'warn', 'crit'];

  const CFG = {
    intervalMs: 2000,   // 取樣間隔
    upN: 2,             // 連續幾次取樣都達到才升級（4 秒；擋單次抖動）
    holdMs: 30000,      // 回落後要穩定多久才降一級（遲滯，避免來回跳）
    margin: 4,          // 降級判斷：空閒％要比「進入門檻」再多出這麼多個百分點才算回落（遲滯帶）
    snapMs: 10000,      // 非 ok 時，各部分 RSS 快照的最短間隔
    ring: 30,           // 最近取樣環形緩衝（換級時寫最後 10 筆進紀錄）
    /* 空閒％（占總量）低於這三個值＝進入 注意／警告／危急。16 GB：22%≈3.5 GB、14%≈2.2 GB、7%≈1.1 GB。校準見 內部開發報告 */
    pct: { mac: [22, 14, 7], win: [15, 9, 5] },
    /* 系統壓力等級（Mac kern.memorystatus_vm_pressure_level：1 正常、2 警告、4 危急）：只有 4（OS 說危急）直接算危急。
       ★ 2（警告）不單獨算：這台 16 GB 實測空閒 28～43% 時就會跳 2（別的程式忙時 4 分鐘內出現 25 次），照它動作會一直誤關 AI 看圖模型；只記在紀錄裡。 */
    pressure: { 4: 3 },
    /* 換出速率（MB/s，近 swapWinMs 的平均；Mac 讀 vm.compressor.swapper.swapouts_total 計數器）：OS 會靠壓縮＋換出把「空閒％」硬撐在約 30%，
       實測這台 16 GB 疊 7 GB 測試負載時空閒％一直停在 29～31%、壓力等級只是 2，真正的徵兆是「持續大量換出」（3.7～12 K 頁/秒＝60～190 MB/s）；
       空閒％掉到 22% 以下時通常已經是換不動了（上次 11-25 事故：空閒 12%、swap 11.4/12.3 GB）。所以換出速率是「提早」的訊號、空閒％是「晚了」的訊號，兩個都看 */
    swapMBs: [24, 100, 320],   // 校準：11-27 實測正常使用偶爾 20～60 MB/s 短暫出現；回歸測試＋別的 App 同時跑時 10 秒平均 50～100 MB/s（空閒 25～36%、swap 5→8.7 GB）＝注意級；疊 7 GB 測試負載爆發 100～190 MB/s
    /* ★ 上面三個值以 swapRefGb（16 GB）校準；記憶體越大、同樣的換出速率越不嚴重 → 實際門檻 ×(totalGb/16)，下限＝原值（32 GB＝48／200／640）。
       另外（2026-12-07，測試者 32 GB 空閒 32% 卻被暫停逐字稿）：空閒％還在「注意」門檻以上時，換出速率最多推到「警告」，不推到「危急」（危急會暫停分析）。 */
    swapRefGb: 16,
    swapMaxMBs: 10240,  // 取樣器防呆：兩次讀數換算超過 min(這個值, 實體記憶體/秒)＝計數器單位／語意不對，那次不算
    swapWinMs: 10000,
    critGb: 1.0,        // 實際可用低於這個 GB＝危急（大記憶體機器用百分比會太鬆時的底線）
  };

  /* 單次取樣 → 原始等級（不含遲滯）。margin＝降級判斷時加在百分比門檻上的點數（壓力等級是離散值，不加） */
  function rawLevel(s, cfg, margin) {
    cfg = cfg || CFG; margin = margin || 0;
    let lv = 0; const T = cfg.pct[s.win ? 'win' : 'mac'];
    if (s.freePct != null) for (let i = 0; i < 3; i++) if (s.freePct < T[i] + margin) lv = i + 1;
    if (s.pressure != null) lv = Math.max(lv, cfg.pressure[s.pressure] || (s.pressure >= 4 ? 3 : 0));
    if (s.availGb != null && s.availGb < cfg.critGb + (margin ? 0.3 : 0)) lv = 3;
    if (s.swapMBs != null && cfg.swapMBs) {
      const scale = Math.max(1, (s.totalGb || 0) / cfg.swapRefGb || 1), cap = s.freePct != null && s.freePct >= T[0] + margin ? LV.warn : LV.crit;   // 空閒％充足＝換出最多到警告
      for (let i = 0; i < 3; i++) if (s.swapMBs >= cfg.swapMBs[i] * scale * (margin ? 0.5 : 1)) lv = Math.max(lv, Math.min(i + 1, cap));   // 降級判斷：換出速率要掉到門檻一半以下才算回落
    }
    return lv;
  }

  /* 遲滯狀態機：feed(sample, nowMs) → { level, prev, changed, raw }。升級連續 upN 次、可直接跳級；降級＝回落（含 margin）撐過 holdMs 才降一級 */
  function createStepper(cfg) {
    cfg = cfg || CFG; let level = 0, up = 0, calmSince = null;
    return {
      get level() { return level; },
      reset() { level = 0; up = 0; calmSince = null; },
      feed(s, now) {
        const raw = rawLevel(s, cfg, 0), prev = level;
        if (raw > level) { calmSince = null; if (++up >= cfg.upN) { level = raw; up = 0; } }
        else {
          up = 0;
          const calm = rawLevel(s, cfg, cfg.margin);
          if (calm < level) { if (calmSince == null) calmSince = now; if (now - calmSince >= cfg.holdMs) { level--; calmSince = level > 0 ? now : null; } }   // 一次降一級，下一級再等 holdMs
          else calmSince = null;
        }
        return { level, prev, changed: level !== prev, raw };
      },
    };
  }

  /* ---- 取樣 ---- */
  /* fake：EDITDESK_FAKE_AVAIL_GB（固定值，沿用 C4 閘門的測試變數）或 EDITDESK_MEMWD_FAKE（檔案路徑，內容＝數字 GB 或 {"gb":3,"pressure":2}；測試中途改檔就能模擬三級升降）。回 null＝沒開假資料 */
  function fakeSample(env, os, fsm) {
    const tot = os.totalmem() / (1 << 30); let v = null;
    const f = env.EDITDESK_MEMWD_FAKE;
    if (f) { try { const t = fsm.readFileSync(f, 'utf8').trim(); v = t[0] === '{' ? JSON.parse(t) : { gb: parseFloat(t) }; } catch (e) { v = null; } }
    if (!v) { const e = parseFloat(env.EDITDESK_FAKE_AVAIL_GB); if (Number.isFinite(e)) v = { gb: e }; }
    if (!v || !Number.isFinite(v.gb)) return null;
    return { src: 'fake', win: process.platform === 'win32', totalGb: tot, availGb: v.gb, freePct: v.gb / tot * 100, pressure: v.pressure != null ? v.pressure : null, swapMBs: v.swapMBs != null ? v.swapMBs : null };
  }

  /* 取樣器：回 sample()（同步、很省）。Mac 用 koffi 呼叫 sysctlbyname；koffi 載不起來就退回「每 6 秒 spawn 一次 sysctl」（非同步更新快取）；其他平台 os.freemem */
  function createSampler(o) {
    o = o || {}; const os = o.os || require('os'), env = o.env || process.env, fsm = o.fs || require('fs'), mac = o.mac != null ? o.mac : process.platform === 'darwin';
    const tot = os.totalmem() / (1 << 30); let geti = null, get8 = null, pageB = 16384, cache = { level: null, pressure: null, at: 0 }; const swr = []; let swapBadSeen = false;   // swr：[時間, 換出頁數累計] 近 swapWinMs 的讀數
    const swapLimit = Math.min(CFG.swapMaxMBs, tot * 1024);
    if (mac) {
      try {
        const koffi = o.koffi || require('koffi'), sc = koffi.load('/usr/lib/libSystem.B.dylib').func('int sysctlbyname(const char*, _Out_ int32_t*, _Inout_ size_t*, void*, size_t)');
        geti = n => { const out = [0], len = [4]; return sc(n, out, len, null, 0) === 0 ? out[0] : null; };
        const sc8 = koffi.load('/usr/lib/libSystem.B.dylib').func('int sysctlbyname(const char*, _Out_ uint64_t*, _Inout_ size_t*, void*, size_t)');
        get8 = n => { const out = [0n], len = [8]; return sc8(n, out, len, null, 0) === 0 ? Number(out[0]) : null; };
        geti('kern.memorystatus_level'); pageB = geti('hw.pagesize') || 16384;
      } catch (e) { geti = null; }
    }
    function spawnRefresh() {   // 退路：非同步 spawn sysctl（6 秒一次）
      if (Date.now() - cache.at < 6000) return; cache.at = Date.now();
      try { (o.execFile || require('child_process').execFile)('sysctl', ['-n', 'kern.memorystatus_level', 'kern.memorystatus_vm_pressure_level'], { timeout: 3000 }, (e, out) => { if (e) return; const p = String(out).trim().split(/\s+/).map(Number); cache.level = Number.isFinite(p[0]) ? p[0] : null; cache.pressure = Number.isFinite(p[1]) ? p[1] : null; }); } catch (e) {}
    }
    return function sample() {
      const f = fakeSample(env, os, fsm); if (f) return f;
      if (mac) {
        let lvl, pr; if (geti) { lvl = geti('kern.memorystatus_level'); pr = geti('kern.memorystatus_vm_pressure_level'); } else { spawnRefresh(); lvl = cache.level; pr = cache.pressure; }
        if (lvl == null) return { src: 'none', win: false, totalGb: tot, availGb: null, freePct: null, pressure: null };   // 量不到＝不動作
        let swapMBs = null, swapBad = null;
        if (get8) { const c = get8('vm.compressor.swapper.swapouts_total'), t = (o.now || Date.now)(); if (c != null) {
          const p = swr[swr.length - 1];   // 防呆：計數倒退或單次跳增不合理（時間差至少當 1 秒算，避免連續兩次取樣太近誤判）→ 丟掉舊讀數、從這筆重新起算，這次 swapMBs＝null
          const step = p ? (c - p[1]) * pageB / 1048576 / Math.max(1, (t - p[0]) / 1000) : 0;
          if (step < 0 || step > swapLimit) { swr.length = 0; if (!swapBadSeen) { swapBadSeen = true; swapBad = { why: step < 0 ? 'backwards' : 'jump', prev: p[1], cur: c, dtMs: t - p[0], pageB }; } }
          swr.push([t, c]); while (swr.length > 2 && t - swr[0][0] > (o.swapWinMs || CFG.swapWinMs)) swr.shift(); if (swr.length >= 2) { const a = swr[0], b = swr[swr.length - 1]; swapMBs = b[0] > a[0] ? Math.max(0, (b[1] - a[1]) * pageB / 1048576 / ((b[0] - a[0]) / 1000)) : 0; } } }
        const out = { src: geti ? 'sysctl' : 'sysctl-spawn', win: false, totalGb: tot, availGb: lvl / 100 * tot, freePct: lvl, pressure: pr, swapMBs };
        if (swapBad) out.swapBad = swapBad;   // 只在第一次異常時帶（控制器記一次）
        return out;
      }
      const free = os.freemem() / (1 << 30); return { src: 'os', win: process.platform === 'win32', totalGb: tot, availGb: free, freePct: free / tot * 100, pressure: null };
    };
  }

  /* ---- 各部分 RSS ---- */
  /* ps -axo pid=,ppid=,rss=,command= 的輸出 → [{pid,ppid,rssKb,cmd}] */
  function parsePs(txt) {
    const rows = []; for (const ln of String(txt || '').split(/\r?\n/)) { const m = /^\s*(\d+)\s+(\d+)\s+(\d+)\s+(.*)$/.exec(ln); if (m) rows.push({ pid: +m[1], ppid: +m[2], rssKb: +m[3], cmd: m[4] }); }
    return rows;
  }
  /* PowerShell Get-CimInstance Win32_Process | ConvertTo-Json 的輸出 → 同上（Windows 未實機驗證） */
  function parseWinProcs(txt) {
    let a; try { a = JSON.parse(String(txt || '[]')); } catch (e) { return []; } if (!Array.isArray(a)) a = [a];
    return a.map(x => ({ pid: +x.ProcessId, ppid: +x.ParentProcessId, rssKb: Math.round((+x.WorkingSetSize || 0) / 1024), cmd: String(x.CommandLine || x.Name || '') })).filter(r => r.pid);
  }
  const LABELS = [[/llama-server/i, 'llama-server'], [/pick_server/, 'pick_server'], [/run_pipeline/, 'run_pipeline'], [/ffmpeg/i, 'ffmpeg'], [/make_proxies/, 'make_proxies'], [/reel_data/, 'reel_data'], [/reel_render/, 'reel_render'], [/mlx|whisper|transcri/i, 'asr'], [/python/i, 'python']];
  const labelOf = cmd => { for (const [re, n] of LABELS) if (re.test(cmd)) return n; return 'other'; };
  /* 以 rootPid 為根的行程樹，依用途加總 RSS（MB）。libmpv 跟 Electron 主程序同行程，無法單獨列出＝含在 main 裡 */
  function childRss(rows, rootPid) {
    const kids = new Map(); for (const r of rows) { if (!kids.has(r.ppid)) kids.set(r.ppid, []); kids.get(r.ppid).push(r); }
    const out = {}, seen = new Set(), stack = [rootPid];
    while (stack.length) { const p = stack.pop(); for (const c of kids.get(p) || []) { if (seen.has(c.pid)) continue; seen.add(c.pid); stack.push(c.pid); const l = labelOf(c.cmd); if (/Electron|Atro|Kacha/.test(c.cmd) && /--type=/.test(c.cmd)) continue; out[l] = Math.round(((out[l] || 0) + c.rssKb / 1024) * 10) / 10; } }
    return out;
  }
  /* Electron 自己各行程（app.getAppMetrics 的輸出：workingSetSize 是 KB）→ { main, renderer, gpu, other }（MB） */
  function electronRss(metrics) {
    const o = { main: 0, renderer: 0, gpu: 0, other: 0 };
    for (const m of metrics || []) { const mb = ((m.memory && (m.memory.workingSetSize || m.memory.privateBytes)) || 0) / 1024, k = m.type === 'Browser' ? 'main' : m.type === 'Tab' || m.type === 'Renderer' ? 'renderer' : m.type === 'GPU' ? 'gpu' : 'other'; o[k] += mb; }
    for (const k in o) o[k] = Math.round(o[k]);
    return o;
  }

  /* ---- 控制器 ----
     deps：{ sample()→sample, snapshot()→Promise<物件>｜物件, enabled()→bool, now?, log(物件), enter:{1,2,3}(info), exit:{1,2,3}(info), setTimeout? }
     升級時由低到高呼叫 enter[k]；降級時由高到低呼叫 exit[k]。動作自己要冪等（controller 不重複呼叫同一級）。 */
  function createMemwd(deps, cfg) {
    cfg = cfg || CFG; const now = deps.now || Date.now, st = createStepper(cfg), ring = []; let tm = null, snapAt = 0, last = null, nTick = 0, busy = false;
    const info = (s, extra) => Object.assign({ level: st.level, name: LV_NAME[st.level], sample: s, recent: ring.slice(-10) }, extra);
    async function snap(force) { if (!force && now() - snapAt < cfg.snapMs) return null; snapAt = now(); try { return await deps.snapshot(); } catch (e) { return { error: String(e && e.message || e) }; } }
    async function tick() {
      if (busy) return; busy = true;
      try {
        if (deps.enabled && !deps.enabled()) { if (st.level > 0) { const prev = st.level; st.reset(); for (let k = prev; k >= 1; k--) { try { deps.exit[k] && deps.exit[k](info(last, { off: true })); } catch (e) {} } deps.log({ ev: 'off', from: LV_NAME[prev], to: 'ok' }); } return; }
        const s = deps.sample(); last = s; nTick++;
        if (s.freePct == null && s.availGb == null) return;
        if (s.swapBad) deps.log(Object.assign({ ev: 'swap_bad' }, s.swapBad));
        ring.push({ t: now(), pct: s.freePct == null ? null : Math.round(s.freePct * 10) / 10, p: s.pressure, gb: s.availGb == null ? null : Math.round(s.availGb * 100) / 100, sw: s.swapMBs == null ? null : Math.round(s.swapMBs) }); if (ring.length > cfg.ring) ring.shift();
        const r = st.feed(s, now());
        if (r.changed) {   // 動作先做（快照要 spawn ps，可能要幾百毫秒，不能讓保護動作等它），再取快照寫紀錄
          if (r.level > r.prev) for (let k = r.prev + 1; k <= r.level; k++) { try { deps.enter[k] && deps.enter[k](info(s)); } catch (e) { deps.log({ ev: 'action_error', lvl: k, dir: 'enter', error: String(e && e.message || e) }); } }
          else for (let k = r.prev; k > r.level; k--) { try { deps.exit[k] && deps.exit[k](info(s)); } catch (e) { deps.log({ ev: 'action_error', lvl: k, dir: 'exit', error: String(e && e.message || e) }); } }
          const snp = await snap(true); deps.log({ ev: r.level > r.prev ? 'up' : 'down', from: LV_NAME[r.prev], to: LV_NAME[r.level], raw: LV_NAME[r.raw], sample: s, recent: ring.slice(-10), rss: snp });
        } else if (st.level > 0) { const snp = await snap(false); if (snp) deps.log({ ev: 'hold', level: LV_NAME[st.level], sample: s, rss: snp }); }
      } finally { busy = false; }
    }
    return {
      tick, get level() { return st.level; }, get name() { return LV_NAME[st.level]; }, get last() { return last; }, get ticks() { return nTick; }, ring: () => ring.slice(),
      start() { if (tm) return; const set = deps.setInterval || setInterval; tm = set(() => { tick().catch(() => {}); }, cfg.intervalMs); if (tm && tm.unref) tm.unref(); },
      stop() { if (tm) { (deps.clearInterval || clearInterval)(tm); tm = null; } },
    };
  }

  const api = { CFG, LV, LV_NAME, rawLevel, createStepper, createSampler, fakeSample, parsePs, parseWinProcs, labelOf, childRss, electronRss, createMemwd };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.EDMEMWD = api;
})(typeof window !== 'undefined' ? window : globalThis);
