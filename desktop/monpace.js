// monpace：路 A（Windows 監視器貼圖）網頁端上屏節奏——照 mpv 的目標時間挑 vsync，加相位鎖定與遲滯。
// 原因（w48c）：60 fps 對 59.95 Hz 時「tt ≤ 本次 vsync＋V/2」門檻落在抖動裡會來回翻面（0.35～1.2 次跳格／秒）。
// 做法：
//   1. vsync 格線：rAF 時間戳對「第幾個 vsync」做線性回歸（最近 5 秒），得到穩定的 A（原點）與 V（週期）。
//   2. 每格目標時間平滑：tt 對 pts 做線性回歸（最近 30 格），抖動被壓掉；pts 倒退／跳 >1 秒或偏離 >40 ms（seek、暫停、改速）就重新起算。
//   3. 相位＝到達餘裕：mpv 每格只比目標時間提早約 14.6 ms 送到（實測，不到 1 個 vsync），所以「排在哪個 vsync」的下限
//      由到達時間決定。L＝（最早可排的 tick − 理想 tick）的中位數（vsync 單位，含 rAF 餘裕 ARR）。
//   4. 遲滯：新格預設接續上一格（n_prev＋步長），只要 n−x 還在 [L, L+1+H] 內就不換；超出才重新取 ceil(x+L)。
//      來源與螢幕頻率接近時，只在累積漂移真的超過一個 vsync 時跳一次（理論最小＝兩者頻率差，例 60 對 59.95＝0.05 次／秒）；
//      24p 的 2:3 節奏也由同一條規則自然產生。
//   顯示延遲（相對 mpv 目標時間）落在 L～L+1+H 個 vsync（60 Hz 約 +5～+21 ms），固定、可用 audio-delay 補。
// 純邏輯，不碰 DOM／Electron：網頁每個 rAF 呼叫 vsync(ts)，每收到一格 push(frame)，再 pick(m) 取這次要畫的格。
(function (root) {
  'use strict';
  const H = 0.15;            // 遲滯（vsync 單位）
  const GRID_N = 300;        // vsync 回歸視窗（約 5 秒）
  const TS_N = 30;           // 目標時間回歸視窗（格）
  const RESET_MS = 40;       // 偏離超過就重新起算
  const ARR = 0.15;          // 格到達後至少隔幾個 vsync 才排它上屏（rAF 回呼在 vsync 之後才跑，留餘裕）
  const L_N = 60;            // L 的中位數視窗（格）

  function linfit(xs, ys) {   // 最小平方 y = a + b x
    const n = xs.length; if (n < 2) return null;
    let sx = 0, sy = 0, sxx = 0, sxy = 0; const x0 = xs[0], y0 = ys[0];
    for (let i = 0; i < n; i++) { const x = xs[i] - x0, y = ys[i] - y0; sx += x; sy += y; sxx += x * x; sxy += x * y; }
    const d = n * sxx - sx * sx; if (Math.abs(d) < 1e-12) return null;
    const b = (n * sxy - sx * sy) / d, a = (sy - b * sx) / n;
    return { a: y0 + a - b * x0, b };
  }
  function median(a) { const s = a.slice().sort((p, q) => p - q); return s.length ? s[s.length >> 1] : 0; }

  class MonPace {
    constructor(opt) {
      opt = opt || {};
      this.delay = +opt.delay || 0;          // 額外固定延遲（ms），畫在 tick m 的內容在 A+(m+1)V+delay 被看到
      this.V = opt.V || 1000 / 60;
      this.gm = []; this.gt = []; this.m = -1; this.lastTv = 0; this.A = 0;
      this.q = [];                            // 已收到、還沒上屏的格（照 f 排）
      this.stat = { resets: 0, jumps: 0, late: 0, dropped: 0, shown: 0 };
      this.reset('init'); this.stat.resets = 0;
    }
    reset(why) {
      this.tp = []; this.tt = []; this.Ls = []; this.nPrev = null; this.xPrev = null; this.why = why;
      this.stat.resets++;
    }
    // 允許區間下限：到達限制與「不早於理想 −0.5」取大（24p 等格子很早就到時，不要讓畫面早於目標）
    get L() { return Math.max(this.Ls.length ? median(this.Ls) : ARR, -0.5 - H / 2); }
    // 每個 rAF 呼叫：tv＝這個 vsync 的 epoch ms。回傳 vsync 序號 m。
    vsync(tv) {
      if (this.m < 0) { this.m = 0; this.A = tv; }
      else this.m += Math.max(1, Math.round((tv - this.lastTv) / this.V));
      this.lastTv = tv;
      this.gm.push(this.m); this.gt.push(tv);
      if (this.gm.length > GRID_N) { this.gm.shift(); this.gt.shift(); }
      if (this.gm.length >= 30) { const f = linfit(this.gm, this.gt); if (f && f.b > 4 && f.b < 50) { this.V = f.b; this.A = f.a; } }
      return this.m;
    }
    // 收到一格：{f, s, tt（mpv 目標時間，epoch ms；0＝沒有）, pts（秒）, ta（到達時間，epoch ms）}
    push(fr) {
      if (this.m < 0 && (fr.ta || fr.tm || fr.tt > 0)) this.vsync(fr.ta || fr.tm || fr.tt);   // s3win2：還沒有任何 vsync（剛開的頁：第一格比第一次 rAF 先到，例如監視器彈出成新視窗）＝先拿到達時間當格線起點；否則 A＝0 → x≈epoch/V、n 變天文數字，之後每格都不能早於它＝全卡在佇列、主機的貼圖格被佔光
      const tt = fr.tt > 0 ? fr.tt : (fr.ta || fr.tm), pts = fr.pts;
      let ts = tt;
      const lp = this.tp.length ? this.tp[this.tp.length - 1] : null;
      if (Number.isFinite(pts) && !(lp !== null && Math.abs(pts - lp) < 1e-6)) {   // 同 pts（重畫同一格）不進回歸
        if (lp !== null && (pts < lp || pts - lp > 1.0)) this.reset('pts');
        else if (this.tp.length >= 4) {
          const f = linfit(this.tp, this.tt);
          if (!f || f.b <= 0 || Math.abs(f.a + f.b * pts - tt) > RESET_MS) this.reset('dev');
        }
        this.tp.push(pts); this.tt.push(tt);
        if (this.tp.length > TS_N) { this.tp.shift(); this.tt.shift(); }
      }
      if (this.tp.length >= 4 && Number.isFinite(pts)) { const f = linfit(this.tp, this.tt); if (f && f.b > 0) ts = f.a + f.b * pts; }
      const x = (ts - this.delay - this.A) / this.V - 1;                    // 理想 tick（實數）：A+(x+1)V+delay＝ts
      const ta = fr.ta || fr.tm || 0;
      if (ta) { this.Ls.push((ta - this.A) / this.V + ARR - x); if (this.Ls.length > L_N) this.Ls.shift(); }
      const L = this.L, ex = ta ? (ta - this.A) / this.V + ARR : -Infinity;
      let n;
      if (this.nPrev === null) n = Math.ceil(x + L);
      else {
        const exp = this.nPrev + Math.max(0, Math.round(x - this.xPrev)), d = exp - x;
        if (d >= L && d <= L + 1 + H) n = exp;                               // 遲滯：接續上一格
        else { n = Math.ceil(x + L); const st = x - this.xPrev; if (Math.abs(st - Math.round(st)) < 0.25) this.stat.jumps++; }   // 24p 的 2:3 換步不算跳格
        if (n < this.nPrev) n = this.nPrev;
      }
      if (n < ex - ARR) n = Math.ceil(ex - ARR);                              // 這格在該 vsync 之後才到：只能往後（只差 ARR 內的交給 pick 當下判斷）
      const it = { f: fr.f, s: fr.s, tt: fr.tt, ts, x, n, L, ex, raw: fr };
      this.nPrev = n; this.xPrev = x;
      this.q.push(it);
      return it;
    }
    // 這個 tick（序號 m）要畫哪格：回傳 {sel, drop[]}；sel＝null 表示維持上一格。
    pick(m) {
      let i = -1;
      for (let k = 0; k < this.q.length; k++) { if (this.q[k].n <= m) i = k; else break; }
      if (i < 0) return { sel: null, drop: [] };
      const drop = this.q.splice(0, i + 1), sel = drop.pop();
      this.stat.dropped += drop.length; this.stat.shown++;
      if (sel.n < m) this.stat.late++;
      return { sel, drop };
    }
    // 佇列清空（seek、換檔）：回傳要還給主機的格
    flush() { const d = this.q; this.q = []; this.reset('flush'); return d; }
  }
  if (typeof module !== 'undefined' && module.exports) module.exports = MonPace;
  else root.MonPace = MonPace;
})(this);
