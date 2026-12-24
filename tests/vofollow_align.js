/* vonext3 基2「事後對齊當標準答案」（bench 工具，不進 App）。
   問題：現在每份實錄的重講開口時間／起點都是人工標的，所以樣本一直只有一份稿。
   做法：錄音結束後整段辨識文字都知道了，回頭做一次「允許往回跳、往前跳」的整體對齊（動態規劃，跟即時猜不同：看得到全局），
         求出每個辨識出來的字真正對在稿子哪一個字；往回跳＝重講，往前跳＝跳段。再用開口／安靜（vad）把重講的「開口時間」找出來。
   輸入：講稿句子、辨識時間軸 tl＝[[秒, 到目前為止整串文字]…]、vad＝[[秒, 1開口／0安靜]…]（App 的 vofollow_last.json 也行：用 fromLog 轉）。
   輸出：{ restates:[{t0（重講開口秒）, u（重講起點，稿上第幾個單位）, from（跳之前在哪）, run（重講後連續對上幾個字）, cost（開頭 4 字平均成本）, low（把握低，要人看）}],
          jumps（往前跳段）, truth:[[秒, 稿上位置]…]（標準答案軌跡）, truthAt(t), units（每個辨識字的對齊結果）, ins（沒對上的辨識字數）, avgCost }
   用法：node tests/vofollow_align.js --check            用現有兩份作者實錄夾具驗證：跟人工標記比誤差（±0.3 秒、±2 字）
         node tests/vofollow_align.js 紀錄.json [--emit 輸出.json]   一份 App 紀錄檔（vofollow_last.json）→ 印出重講清單，可存成 bench 案例
   參數都在 P（常數，不進 App）。 */
'use strict';
const fs = require('fs'), path = require('path');
const V = require('../desktop/reel/vofollow.js');
const P = {
  SKIP: 0.35,       // 講的人略過稿上一個字（少念）的成本
  INS: 0.8,         // 辨識多出一個字（念錯、<unk>、口頭語）沒對到稿的成本（替換最貴是 1）
  J_ANCHOR: 2.2,    // 跳到句首／小句首的成本（約 3 個字對上就划算）
  J_ANY: 4.0,       // 跳到稿上任意位置的成本
  LATE: 0.4, LATE_MAX: 3,   // 落在句首後第 k 個字（第一個字漏掉／聽錯）：跳的成本多 k×LATE
  BACK_MIN: 4,      // 往回跳超過幾個字才算重講（口吃／重念半句只是不再往前）
  SKIP_MAX: 8,      // 一次最多略過幾個字
  LAT: 0.6,         // 辨識比講話晚幾秒（只用在畫標準答案軌跡）
  GAP_MIN: 0.3,     // 「停頓後開口」：開口前至少安靜幾秒
  ONSET_LEAD: 0.15, // 開口要比第一個字被辨識出來早至少這麼多秒
  CONF_N: 6, RUN_MIN: 4, LOW_COST: 0.4, EXACT_MIN: 0.5   // 把握低：重講後連對不到 RUN_MIN 字、或開頭 CONF_N 字平均成本 > LOW_COST、或其中完全同音的不到 EXACT_MIN
};

/* 辨識時間軸 → 辨識字序列＋每個字第一次被辨識出來的時間 */
function hypUnits(tl) {
  const seen = []; let last = [];
  for (const [t, tx] of tl) { const u = V.units(tx, true); for (let j = 0; j < u.length; j++) if (seen[j] == null) seen[j] = t; if (u.length) last = u; if (seen.length > u.length) seen.length = Math.max(seen.length, u.length); }
  const fin = V.units(tl.length ? tl[tl.length - 1][1] : '', true);
  return { H: fin, seen: fin.map((_, j) => seen[j] != null ? seen[j] : tl[tl.length - 1][0]) };
}

/* 整體對齊。回傳 [{ j, a（對到稿的單位索引，沒對到＝-1）, jump（'back'|'fwd'|''）, from }] */
function align(sents, H) {
  const S = V.makeScript(sents), N = S.n, M = H.length, INF = 1e9, anchor = new Uint8Array(N + 1); for (const a of S.cl) anchor[a] = 1;
  if (!M || !N) return { S, path: [], anc: u => u };
  /* 跳到哪的成本：句首／小句首最便宜；重講的第一、二、三個字常被辨識漏掉或聽成別的字（「丟」→「頭」），所以句首後 1～3 個字也算（每多一格貴 LATE） */
  const jc = u => { for (let k = 0; k <= P.LATE_MAX; k++) if (u - k >= 0 && anchor[u - k]) return P.J_ANCHOR + k * P.LATE; return P.J_ANY; }, anc = u => { for (let k = 0; k <= P.LATE_MAX; k++) if (u - k >= 0 && anchor[u - k]) return u - k; return u; };
  const f = [], bp = [];                                   // f[j][p]：辨識前 j+1 個字處理完、稿游標在 p（下一個要念稿的第 p 個單位）的最小成本；bp＝回溯 [前一個 p, 動作]
  let prev = new Float64Array(N + 1).fill(INF); prev[0] = 0;   // 虛擬起點：游標 0
  const act = [];                                          // act[j][p] = 動作碼：0 對上、1 略過稿再對上、2 辨識多出、3 跳到句首、4 跳到任意處；from[j][p]＝前一個 p
  const fromA = [];
  for (let j = 0; j < M; j++) {
    const cur = new Float64Array(N + 1).fill(INF), ac = new Uint8Array(N + 1), fr = new Int32Array(N + 1).fill(-1); let mn = INF, mi = -1;
    for (let p = 0; p <= N; p++) if (prev[p] < mn) { mn = prev[p]; mi = p; }
    for (let p = 0; p <= N; p++) {
      if (prev[p] < cur[p] ) { /* 辨識多出一個字：游標不動 */ const c = prev[p] + P.INS; if (c < cur[p]) { cur[p] = c; ac[p] = 2; fr[p] = p; } }
    }
    for (let p = 1; p <= N; p++) {                         // 這個辨識字對到稿的第 p-1 個單位
      const sc = S.units[p - 1].wild ? 1 : V.sub(H[j], S.units[p - 1]) * (S.units[p - 1].soft ? 0.5 : 1);   // 稿上的英文／符號佔位字（辨識不出來＝<unk>，沒有單位）：任何辨識字配上去都算全價，只能被略過（不然「個小時」會被它便宜吸走、湊出假的往回跳）
      for (let k = 0; k <= P.SKIP_MAX && p - 1 - k >= 0; k++) { const q = p - 1 - k, c = prev[q] + k * P.SKIP + sc; if (c < cur[p]) { cur[p] = c; ac[p] = k ? 1 : 0; fr[p] = q; } }
      if (mi >= 0) { const c = mn + jc(p - 1) + sc; if (c < cur[p]) { cur[p] = c; ac[p] = anchor[p - 1] ? 3 : 4; fr[p] = mi; } }
    }
    act.push(ac); fromA.push(fr); f.push(cur); prev = cur;
  }
  let bp0 = 0; for (let p = 0; p <= N; p++) if (prev[p] < prev[bp0]) bp0 = p;
  const out = new Array(M); let p = bp0;
  for (let j = M - 1; j >= 0; j--) { const a = act[j][p], q = fromA[j][p]; out[j] = { j, a: a === 2 ? -1 : p - 1, jump: '', from: q, act: a, cost: 0 }; p = q; }
  /* 事後補每個字的成本、判斷往回／往前跳：動作 3／4＝跳；跳之前的游標＝前一個有對上的字的位置 */
  let cursor = 0;
  for (let j = 0; j < M; j++) { const o = out[j]; if (o.a >= 0) o.cost = S.units[o.a].wild ? 1 : V.sub(H[j], S.units[o.a]) * (S.units[o.a].soft ? 0.5 : 1); else o.cost = P.INS;
    if (o.act === 3 || o.act === 4) { o.from = cursor; if (o.a < cursor - P.BACK_MIN) o.jump = 'back'; else if (o.a > cursor + P.SKIP_MAX) o.jump = 'fwd'; }
    if (o.a >= 0) cursor = o.a + 1; }
  return { S, path: out, anc };
}

/* vad 找重講開口：第一個跳過去的字被辨識出來（ts）之前最近一次「停頓後開口」 */
function onsetBefore(vad, ts) {
  let best = null, lastOff = -1e9;
  const ev = (vad || []).map(x => [+x[0], +x[1] ? 1 : 0]).sort((a, b) => a[0] - b[0]);
  for (const [t, on] of ev) { if (!on) { lastOff = t; continue; } if (t > ts - P.ONSET_LEAD) break; if (t - lastOff >= P.GAP_MIN || lastOff < -1e8) best = t; }
  return best != null ? best : ts - 0.65;
}

function alignRun(sents, tl, vad) {
  const { H, seen } = hypUnits(tl), { S, path: A, anc } = align(sents, H), restates = [], jumps = [], pts = [];
  let aligned = 0, costSum = 0, ins = 0;
  for (const o of A) { if (o.a >= 0) { aligned++; costSum += o.cost; } else ins++; }
  for (let i = 0; i < A.length; i++) { const o = A[i]; if (!o.jump) continue;
    let r = 0, c = 0, ex = 0, n = 0; for (let k = i; k < A.length && (k === i || !A[k].jump); k++) { if (A[k].a < 0) continue; r++; if (n < P.CONF_N) { c += A[k].cost; ex += A[k].cost === 0 ? 1 : 0; n++; } }
    const ts = seen[i], ev = { t0: +onsetBefore(vad, ts).toFixed(2), u: anc(o.a), from: o.from, run: r, cost: +(n ? c / n : 1).toFixed(2), exact: +(n ? ex / n : 0).toFixed(2), ts, i };
    ev.low = r < P.RUN_MIN || ev.cost > P.LOW_COST || ev.exact < P.EXACT_MIN;                 // 把握低（辨識走樣、念的不是稿、強迫對齊湊出來的）：不當標準答案，要人看
    (o.jump === 'back' ? restates : jumps).push(ev); }
  /* 同一次開口、一串連續的跳（強迫對齊在亂講的地方來回湊）只留最後一個 */
  for (const L of [restates, jumps]) for (let k = L.length - 2; k >= 0; k--) if (L[k].t0 === L[k + 1].t0 || L[k + 1].i - L[k].i < 3) { L[k + 1].low = L[k + 1].low || L[k].low; L.splice(k, 1); }
  /* 標準答案軌跡：每個對上的字在（被辨識出來時間 − LAT）時講到它；重講開口到第一個字之間停在起點 */
  const jt = new Map(restates.concat(jumps).map(e => [e.ts, e]));
  for (let j = 0; j < A.length; j++) { if (A[j].a < 0) continue; const e = A[j].jump ? jt.get(seen[j]) : null; if (e) pts.push([e.t0, A[j].a]); pts.push([+(seen[j] - P.LAT).toFixed(2), A[j].a + 1]); }
  pts.sort((a, b) => a[0] - b[0]);
  const truthAt = t => { if (!pts.length || t <= pts[0][0]) return pts.length ? pts[0][1] : 0; for (let i = 1; i < pts.length; i++) if (t <= pts[i][0]) { const [t0, p0] = pts[i - 1], [t1, p1] = pts[i]; return t1 > t0 ? p0 + (p1 - p0) * (t - t0) / (t1 - t0) : p1; } return pts[pts.length - 1][1]; };
  return { restates, jumps, truth: pts, truthAt, units: A, ins, aligned, avgCost: aligned ? costSum / aligned : 1, n: S.n, M: H.length };
}

/* ---------- 讀各種來源 ---------- */
const FIXD = path.join(__dirname, 'fixtures');
function fixtureRuns() {   /* 現有兩份作者實錄夾具 → [{ name, sents, tl, vad, human:[[t0,u]…] }] */
  const out = [], X1 = JSON.parse(fs.readFileSync(path.join(FIXD, 'vofollow_nick1130.json'), 'utf8')), X2 = JSON.parse(fs.readFileSync(path.join(FIXD, 'vofollow_nick1130b.json'), 'utf8'));
  const B = require('./vofollow_bench.js'), L = B.fromLog({ sents: X1.sents, tops: X1.tops, log: X1.log });
  out.push({ name: '1130wav', sents: X1.sents, tops: X1.tops, rate0: X1.rate0, tl: X1.wav.tl, vad: X1.wav.vad, human: X1.restate, end: X1.wav.end });
  out.push({ name: '1130log', sents: X1.sents, tops: X1.tops, rate0: X1.rate0, tl: L.run.tl, vad: L.run.vad, human: X1.restate, end: L.run.end });
  for (const [k, R] of Object.entries(X2.runs)) { let p = ''; const tl = R.add.map(([t, a, full]) => [t, p = full ? a : p + a]); out.push({ name: k === 'log' ? '1130blog' : k, sents: X2.sents, tops: X2.tops, rate0: X2.rate0, tl, vad: R.vad, human: R.restate, end: R.end }); }
  return out;
}
/* 人工標記 vs 自動：每個人工標記找最近的自動重講（開口差 ≤dt 秒、起點差 ≤du 字）；沒配到的自動重講＝多報 */
function compare(run, res, dt, du) {
  dt = dt == null ? 0.3 : dt; du = du == null ? 2 : du; const used = new Set(), rows = [];
  for (const [t0, u] of run.human) { let bi = -1, bd = 1e9; res.restates.forEach((e, i) => { if (used.has(i)) return; const d = Math.abs(e.t0 - t0); if (d < bd && d <= 2 && Math.abs(e.u - u) <= du + 4) { bd = d; bi = i; } });
    const e = bi >= 0 ? res.restates[bi] : null; if (e) used.add(bi); rows.push({ t0, u, auto: e, dt: e ? +(e.t0 - t0).toFixed(2) : null, du: e ? e.u - u : null, ok: !!e && Math.abs(e.t0 - t0) <= dt && Math.abs(e.u - u) <= du }); }
  const extra = res.restates.filter((_, i) => !used.has(i));
  return { rows, extra };
}

function fmt(x, d) { return x == null ? '—' : (+x).toFixed(d == null ? 2 : d); }
function check() {
  let tot = 0, ok = 0, miss = 0, ex = 0; const dts = [], dus = [];
  for (const run of fixtureRuns()) {
    const res = alignRun(run.sents, run.tl, run.vad), c = compare(run, res); tot += c.rows.length; ok += c.rows.filter(r => r.ok).length; miss += c.rows.filter(r => !r.auto).length; ex += c.extra.length;
    console.log('— ' + run.name + '：辨識 ' + res.M + ' 字、對上 ' + res.aligned + '（平均成本 ' + fmt(res.avgCost) + '）、沒對上 ' + res.ins + '；人工重講 ' + run.human.length + '、自動 ' + res.restates.length + '、自動跳段 ' + res.jumps.length);
    for (const r of c.rows) { if (r.auto) { dts.push(Math.abs(r.dt)); dus.push(Math.abs(r.du)); } console.log('   人工 ' + fmt(r.t0) + 's 起點 ' + r.u + ' → ' + (r.auto ? '自動 ' + fmt(r.auto.t0) + 's 起點 ' + r.auto.u + '（差 ' + fmt(r.dt) + 's／' + r.du + ' 字；連對 ' + r.auto.run + '、成本 ' + fmt(r.auto.cost) + '、同音 ' + fmt(r.auto.exact, 1) + (r.auto.low ? '、把握低' : '') + '）' + (r.ok ? ' ✓' : ' ✗') : '沒找到 ✗')); }
    for (const e of c.extra) console.log('   多報 ' + fmt(e.t0) + 's 起點 ' + e.u + '（從 ' + e.from + '；連對 ' + e.run + '、成本 ' + fmt(e.cost) + (e.low ? '、把握低' : '') + '）');
  }
  const q = (a, p) => { a = a.slice().sort((x, y) => x - y); return a[Math.min(a.length - 1, Math.floor(a.length * p))]; };
  console.log('\n合計：人工 ' + tot + ' 次，自動找到且開口 ±0.3 秒、起點 ±2 字 ' + ok + ' 次（' + (100 * ok / tot).toFixed(0) + '%）、沒找到 ' + miss + '、多報 ' + ex + '；開口差 中位／p90 ' + fmt(q(dts, 0.5)) + '／' + fmt(q(dts, 0.9)) + ' 秒，起點差 中位／p90 ' + fmt(q(dus, 0.5), 0) + '／' + fmt(q(dus, 0.9), 0) + ' 字');
  return { tot, ok, miss, ex };
}
/* 一份 App 紀錄（vofollow_last.json）→ 重講清單；--emit 存成 bench 案例（格式同 vofollow_nick1130b.json 的 runs，另附 truth 軌跡） */
function fromLogFile(file) { const B = require('./vofollow_bench.js'), j = JSON.parse(fs.readFileSync(file, 'utf8')), L = B.fromLog(j); return { name: path.basename(file, '.json'), sents: j.sents, tops: j.tops, tl: L.run.tl, vad: L.run.vad, end: L.run.end, fs: j.fs, H: j.H }; }
function toCase(run, res) {
  let p = ''; const add = run.tl.map(([t, tx]) => { const a = tx.startsWith(p) ? [t, tx.slice(p.length)] : [t, tx, 1]; p = tx; return a; });
  return { note: '事後對齊自動產生（tests/vofollow_align.js）：restate＝[重講開口秒, 起點字位置]；truth＝標準答案軌跡 [秒, 稿上位置]', sents: run.sents, tops: run.tops, name: run.name, end: run.end, vad: run.vad, add, restate: res.restates.map(e => [e.t0, e.u]), low: res.restates.map(e => e.low ? 1 : 0), truth: res.truth };
}
module.exports = { P, align, alignRun, compare, fixtureRuns, fromLogFile, toCase, hypUnits, check };
if (require.main === module) {
  const a = process.argv.slice(2);
  if (a.includes('--check') || !a.length) check();
  else { const file = a.find(x => !x.startsWith('--')), run = fromLogFile(file), res = alignRun(run.sents, run.tl, run.vad);
    console.log(run.name + '：辨識 ' + res.M + ' 字、對上 ' + res.aligned + '、沒對上 ' + res.ins + '；重講 ' + res.restates.length + ' 次、跳段 ' + res.jumps.length + ' 次');
    for (const e of res.restates) console.log('  重講 ' + fmt(e.t0) + 's 從 ' + e.from + ' 退到 ' + e.u + '（連對 ' + e.run + '、成本 ' + fmt(e.cost) + (e.low ? '、把握低，請人看' : '') + '）');
    for (const e of res.jumps) console.log('  跳段 ' + fmt(e.t0) + 's 從 ' + e.from + ' 到 ' + e.u + '（連對 ' + e.run + (e.low ? '、把握低' : '') + '）');
    const i = a.indexOf('--emit'); if (i >= 0) { fs.writeFileSync(a[i + 1], JSON.stringify(toCase(run, res))); console.log('→ ' + a[i + 1]); } }
}
