/* sched.js —— O5：背景工作排程（純 Node、不碰 Electron，測試用假工作／假電池／假計時器）
   設計：knowledge/設計_整體速度優化_2026-11-22.md §2。main.js 的背景工作（reelTool：asr／faces／beats／tags／skin、代理檔 pxNext）都經 run() 進同一個佇列。
   ① 優先順序 PRIO：VIEW（使用者按的／正在看的專案）＞ NEW（新匯入）＞ BG（背景補做）；同級先進先出；不是目前專案的工作一律降成 BG。
   ② 重模型（heavy：'vlm'／'asr'）同時只跑一個（含主程序外的流程，用 opt.externalHeavy 探測）；4K 解碼數（decode）加總 ≤ maxDecode（預設 2）。
   ③ 使用者操作中（activity／setPlaying）→ 非 VIEW 的執行中工作用 SIGSTOP 暫停、新工作不開跑；閒置 idleMs（預設 2 秒）後 SIGCONT 繼續。
      只暫停 attach 進來的子行程（Mac 自成行程群組、對 -pid 送訊號）；Windows 沒有 SIGSTOP → 只「不開新工作」，不暫停執行中的。
      取消／逾時／結束前一律先 cont（被 SIGSTOP 的行程收不到 SIGTERM）。
   ④ 用電池時延後 heavy 工作（非 VIEW）；電池狀態由 opt.battery() 給（預設讀 pmset -g batt），設定 opt.cfg().deferOnBattery 可關。
   ⑤ proxy2（2026-11-30）：low 工作（Mac 短片背景整支代理）＝用電池（deferOnBattery）或 hold 原因（setHold('export')＝輸出中）時不開跑、跑到一半就暫停（SIGSTOP），
      插電／輸出結束才繼續；使用者閒置恢復時也不叫醒它。執行中的 low 工作每 batteryPollMs 重測一次電池。 */
(function (root) {
  'use strict';
  const PRIO = { VIEW: 0, NEW: 1, BG: 2 };
  const PRIO_NAME = ['view', 'new', 'bg'];

  /* pmset -g batt 輸出 → { onBattery, pct, has }；沒電池（桌機）→ has:false、onBattery:false */
  function parsePmset(txt) {
    txt = String(txt || '');
    const src = /Now drawing from '([^']*)'/.exec(txt);
    const pct = /(\d+)%/.exec(txt);
    const has = !!pct || /InternalBattery/.test(txt);
    return { has, onBattery: !!src && /Battery/i.test(src[1]) && has, pct: pct ? Number(pct[1]) : null };
  }

  /* 預設電池探測：同步讀快取、背景 15 秒更新一次（execFile 非同步，不卡主程序）；非 Mac 一律「插電」 */
  function pmsetProbe(opt) {
    opt = opt || {}; const mac = opt.mac != null ? opt.mac : process.platform === 'darwin';
    const st = { has: false, onBattery: false, pct: null, at: 0 };
    const refresh = force => new Promise(res => {
      if (!mac || (!force && st.at && Date.now() - st.at < (opt.maxAge || 15000))) return res(st);
      try { (opt.execFile || require('child_process').execFile)('pmset', ['-g', 'batt'], { timeout: 3000 }, (e, out) => { if (!e) Object.assign(st, parsePmset(out)); st.at = Date.now(); res(st); }); } catch (e) { res(st); }
    });
    return { get: () => st, refresh };
  }

  function createScheduler(opt) {
    opt = opt || {};
    const now = opt.now || Date.now, st = opt.setTimeout || setTimeout, ct = opt.clearTimeout || clearTimeout;
    const log = opt.log || (() => {});
    const cfg = () => Object.assign({ deferOnBattery: true, idleMs: 2000, maxHeavy: 1, maxDecode: 2, batteryPollMs: 30000 }, opt.cfg ? opt.cfg() : {});
    const canSignal = opt.canSignal != null ? opt.canSignal : process.platform !== 'win32';
    const signal = opt.signal || ((pid, sg) => { try { process.kill(-pid, sg); return true; } catch (e) { try { process.kill(pid, sg); return true; } catch (e2) { return false; } } });
    const battery = opt.battery || (() => ({ onBattery: false }));
    const extHeavy = opt.externalHeavy || (() => false);   // 主程序外有重模型在跑（一鍵流程的千問／ASR）
    let seq = 0, viewing = '', lastAct = 0, playing = false, idleTm = null, battTm = null, pumping = false;
    const queue = [], running = new Set(); const reasons = new Set();   // reasons：目前暫停原因（'user'）
    const holds = new Set(); let lowTm = null;   // proxy2：low 工作的暫停原因（'export'…）
    const stats = { started: 0, finished: 0, pauses: 0, resumes: 0, deferred: 0 };

    const eff = j => (j.proj && viewing && j.proj !== viewing) ? PRIO.BG : j.prio;   // 不是目前專案的一律 BG
    const heavyUsed = () => [...running].filter(j => j.heavy).length + (extHeavy() ? 1 : 0);
    const decodeUsed = () => [...running].reduce((n, j) => n + (j.decode || 0), 0);
    const userBusy = () => playing || reasons.has('user') || reasons.has('mem');   // memwd（11-27）：記憶體偏緊＝跟「使用者操作中」同一套——非 VIEW 的執行中工作暫停（Mac）、不開新工作
    const lowWhy = () => holds.size ? [...holds][0] : (cfg().deferOnBattery && (battery() || {}).onBattery ? 'battery' : '');   // proxy2：low 工作現在該停的原因（''＝可以跑）
    const canCont = j => !(j.low && lowWhy());

    function pauseJob(j) { if (!canSignal || j.paused) return; j.paused = true; j.pauseT0 = now(); for (const c of j.children) if (c.pid) signal(c.pid, 'SIGSTOP'); stats.pauses++; log('sched pause', j.id); }
    function contJob(j) { if (!j.paused) return; j.paused = false; j.pausedMs += now() - j.pauseT0; for (const c of j.children) if (c.pid) signal(c.pid, 'SIGCONT'); stats.resumes++; log('sched resume', j.id); }

    function pump() {
      if (pumping) return; pumping = true;
      try {
        let again = true;
        while (again) {
          again = false;
          const c = cfg(), b = battery() || {};
          const order = queue.map(j => [eff(j), j.seq, j]).sort((x, y) => x[0] - y[0] || x[1] - y[1]);
          for (const [p, , j] of order) {
            if (j.heavy && heavyUsed() >= c.maxHeavy) { j.why = 'heavy'; continue; }
            if (j.decode && decodeUsed() + j.decode > c.maxDecode && decodeUsed() > 0) { j.why = 'decode'; continue; }
            if (p > PRIO.VIEW && userBusy()) { j.why = 'user'; continue; }
            if (j.heavy && p > PRIO.VIEW && c.deferOnBattery && b.onBattery) { if (j.why !== 'battery') stats.deferred++; j.why = 'battery'; continue; }
            if (j.low && lowWhy()) { const w = lowWhy(); if (w === 'battery' && j.why !== 'battery') stats.deferred++; j.why = w; continue; }
            start(j); again = true; break;
          }
        }
      } finally { pumping = false; }
      armBattery();
    }

    function armBattery() {   // 有 heavy 工作因電池而等 → 定時重測（插上電源就放行）
      const need = queue.some(j => j.why === 'battery');
      if (need && !battTm) battTm = st(() => { battTm = null; Promise.resolve(opt.refreshBattery ? opt.refreshBattery() : null).then(pump, pump); }, cfg().batteryPollMs);
      else if (!need && battTm) { ct(battTm); battTm = null; }
      armLow();
    }
    function lowSync() {   // proxy2：執行中的 low 工作照現況停／續
      const w = lowWhy();
      for (const j of running) if (j.low) { if (w) { pauseJob(j); j.lowHeld = w; } else if (j.paused && j.lowHeld && !(userBusy() && eff(j) > PRIO.VIEW)) { j.lowHeld = ''; contJob(j); } }
    }
    function armLow() {   // 有 low 工作在跑＝定時重測電池（拔電源就暫停、插回就繼續）
      const need = [...running].some(j => j.low);
      if (need && !lowTm) lowTm = st(() => { lowTm = null; Promise.resolve(opt.refreshBattery ? opt.refreshBattery() : null).then(() => { lowSync(); armLow(); }, () => armLow()); }, cfg().batteryPollMs);
      else if (!need && lowTm) { ct(lowTm); lowTm = null; }
    }

    function start(j) {
      queue.splice(queue.indexOf(j), 1); running.add(j); j.state = 'running'; j.why = ''; j.t0 = now(); stats.started++;
      if (userBusy() && eff(j) > PRIO.VIEW) j.paused = false;   // 不會發生（pump 擋了），保險
      try { if (j.spec.onStart) j.spec.onStart(j); } catch (e) {}
      const ctx = { job: j, attach(ch) { if (!ch) return ch; j.children.add(ch); ch.on && ch.on('close', () => j.children.delete(ch)); if (j.paused && ch.pid) signal(ch.pid, 'SIGSTOP'); return ch; }, pausedMs: () => j.pausedMs + (j.paused ? now() - j.pauseT0 : 0), isPaused: () => !!j.paused };
      let p; try { p = Promise.resolve(j.fn(ctx)); } catch (e) { p = Promise.reject(e); }
      p.then(j.res, j.rej).finally(() => { contJob(j); running.delete(j); j.state = 'done'; stats.finished++; try { if (j.spec.onEnd) j.spec.onEnd(j); } catch (e) {} pump(); });
    }

    /* run(spec, fn)：spec＝{id, prio, heavy, decode, proj, label, onQueued, onStart, onEnd}；fn(ctx) 回 Promise。回傳 Promise（fn 的結果）。 */
    function run(spec, fn) {
      spec = spec || {};
      return new Promise((res, rej) => {
        const j = { id: spec.id || ('job' + (seq + 1)), seq: ++seq, prio: spec.prio != null ? spec.prio : PRIO.BG, heavy: spec.heavy || null, decode: spec.decode || 0, low: !!spec.low, lowHeld: '', proj: spec.proj || '', spec, fn, res, rej, state: 'queued', why: '', children: new Set(), paused: false, pausedMs: 0, pauseT0: 0, tq: now() };
        queue.push(j); try { if (spec.onQueued) spec.onQueued(j); } catch (e) {}
        pump();
      });
    }

    function cancel(id) {   // 取消還在排隊的；回傳 true＝有取消
      const j = queue.find(q => q.id === id); if (!j) return false;
      queue.splice(queue.indexOf(j), 1); j.state = 'done'; j.rej(Object.assign(new Error('cancelled'), { cancelled: true })); armBattery(); return true;
    }

    /* 使用者操作：每次呼叫都把「閒置倒數」重排；第一次進入操作狀態就暫停所有非 VIEW 的執行中工作 */
    function activity() {
      lastAct = now(); const first = !reasons.has('user'); reasons.add('user');
      if (first) for (const j of running) if (eff(j) > PRIO.VIEW) pauseJob(j);
      armIdle();
    }
    function armIdle() { if (idleTm) ct(idleTm); idleTm = null; if (playing) return; idleTm = st(() => { idleTm = null; if (playing) return; reasons.delete('user'); if (!userBusy()) for (const j of running) if (canCont(j)) contJob(j); pump(); }, cfg().idleMs); }
    function setPlaying(on) { on = !!on; if (on === playing) return; playing = on; if (on) { activity(); if (idleTm) { ct(idleTm); idleTm = null; } } else armIdle(); }
    /* memwd：記憶體偏緊（注意級以上）＝true → 非 VIEW 的執行中工作暫停、不開新工作；解除（false）後若沒有別的暫停原因就恢復並繼續排隊 */
    function setMem(on) { on = !!on; if (on === reasons.has('mem')) return; if (on) { reasons.add('mem'); for (const j of running) if (eff(j) > PRIO.VIEW) pauseJob(j); } else { reasons.delete('mem'); if (!userBusy()) for (const j of running) if (canCont(j)) contJob(j); pump(); } }
    /* proxy2：setHold('export', true)＝輸出中，low 工作暫停／不開跑；false＝放行（沒有別的原因就繼續） */
    function setHold(why, on) { why = String(why || ''); if (!why || !!on === holds.has(why)) return; if (on) holds.add(why); else holds.delete(why); lowSync(); pump(); }
    function setViewing(proj) { viewing = proj || ''; pump(); }   // 換專案：舊專案的排隊工作自動降成 BG

    /* cont(ch)：外部要殺某個子行程前先叫醒它（SIGSTOP 的行程收不到 SIGTERM） */
    function cont(ch) { for (const j of running) if (j.children.has(ch)) { if (j.paused && ch.pid) signal(ch.pid, 'SIGCONT'); return true; } return false; }
    function resumeAll() { reasons.clear(); if (idleTm) { ct(idleTm); idleTm = null; } for (const j of running) contJob(j); }
    function state() { return { viewing, playing, userBusy: userBusy(), holds: [...holds], lowWhy: lowWhy(), running: [...running].map(j => ({ id: j.id, prio: PRIO_NAME[eff(j)], heavy: j.heavy, decode: j.decode, low: j.low, paused: j.paused, held: j.lowHeld || '' })), queued: queue.map(j => ({ id: j.id, prio: PRIO_NAME[eff(j)], heavy: j.heavy, decode: j.decode, why: j.why })), stats: Object.assign({}, stats), heavyUsed: heavyUsed(), decodeUsed: decodeUsed(), battery: battery() }; }
    return { run, cancel, activity, setPlaying, setMem, setHold, setViewing, cont, resumeAll, state, pump, PRIO };
  }

  const api = { createScheduler, parsePmset, pmsetProbe, PRIO };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.EDSCHED = api;
})(typeof window !== 'undefined' ? window : globalThis);
