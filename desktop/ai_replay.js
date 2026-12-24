/* AI 回合重播（2026-11-05 作者）：右側終端機裡的 Claude Code 改了專案檔／跑了 core 腳本 → 回合結束時比對前後快照，轉成「動作清單」在介面上演一遍。
   這個檔在主程序跑（main.js require）：snapshot() 拍快照、diff() 比對出動作、plan() 依動作數決定每個動作演多久（總長 5～10 秒）並翻成演出指令（toCmd）、OVERLAY_JS 注入各頁的凍結遮罩。
   演出（2026-11-07 作者：看起來像回歸測試在操作軟體）：不重跑流程、不還原快照，頁面載入的就是 AI 改完的最終狀態；各頁 window.__aiDemo（commands.js CMD.demo）用假游標演一遍。
   動作（action）格式：{ kind, op, label, … }
     clip  剪輯：op＝split（剃刀切開）／cam（換機位）／trim（修剪接點）／join（接回接點）／cut（刪除範圍）／keep（恢復）／rebuild（重產剪輯清單）；r0／r1＝錄音機秒，tool＝razor／select
     tx    改字：speaker、s（句子開始秒）
     param 專案設定參數：path、old、new
     step  執行了流程步驟：step
     reel  短片片段：id、op＝add／del／mod／order
     note  其他看得懂的改動（專案設定、短片設定、音樂、字幕檔）
     file  比對不出語意：file（相對路徑）
   合併後的動作：group:true、items:[…]（同類一次演）。 */
(function (root) {
/* A8 S1（2026-11-25）：這個檔也會被頁面（reel.html 的 <script>）載入——storyDiff／camOps／whyText 是純函式、不碰 fs；
   fs／path 只有主程序用（snapshot），頁面裡沒有 require 就留空（掛成 window.AIReplay）。 */
let fs = null, path = null; try { if (typeof require === 'function') { fs = require('fs'); path = require('path'); } } catch (e) {}

const READ = ['project.json', 'logic.json', 'run_state.json', 'speaker_switch/cutlist_final.json', 'talk/cutlist_manual.json', 'speaker_switch/timeline_edits.json', 'talk/timeline_edits_manual.json',
  'talk/manual_cuts.json', 'talk/manual_cuts_raw.json', 'talk/transcript_edits.json', 'reel/story.json', 'reel/settings.json', 'reel/music.json', '專案檔/story.json', '專案檔/settings.json', '專案檔/music.json', 'captions/captions.srt', 'captions/style.json', 'captions/breaks.json', '網路素材/web_assets.json', '素材出處.txt'];   // aifetch：網路素材清單＋素材出處（文字，復原寫得回去）
const SKIP_DIRS = new Set(['proxy', 'thumbs', '_render_preview', '_stale', 'node_modules', '.git', '__pycache__']);
const NOISE = /^(preview\/|run_logs\/|logic_console\.html$|cache[^/]*\.json$|speaker_switch\/levels_|talk\/lv_|reel\/cache\.json$|reel\/beats|reel\/faces|暫存\/|生成\/|.*\.before_edit\.json$|.*\.orig\.json$|exports\/|網路素材\/|\.autosave\/|habits\/|_ai_req\.json$|reel_req\.json$|cutlist\.json$|.*\.lock$)/;   // 讀頁面、跑流程時自動產生的，不列成「改了檔案」（aianim 2026-12-03：自動存檔、使用習慣紀錄、AI 請求暫存、短片存檔時跟著重產的 cutlist.json 也算——作者實測重播一半時間在演這些）

function snapshot(proj) {
  const t0 = Date.now(), files = {}, stats = {};
  const rd = rel => { try { const f = path.join(proj, rel); const st = fs.statSync(f); if (!st.isFile() || st.size > 40e6) return; files[rel] = fs.readFileSync(f, 'utf8'); } catch (e) {} };
  READ.forEach(rd);
  try { for (const f of fs.readdirSync(path.join(proj, 'talk'))) if (/^transcript_[^.]+\.json$/.test(f) && f !== 'transcript_edits.json') rd('talk/' + f); } catch (e) {}
  let n = 0;
  const walk = (dir, rel, depth) => {
    let ents = []; try { ents = fs.readdirSync(dir, { withFileTypes: true }); } catch (e) { return; }
    for (const d of ents) {
      if (n > 6000) return; const r = rel ? rel + '/' + d.name : d.name;
      if (d.isDirectory()) { if (!SKIP_DIRS.has(d.name) && depth < 5) walk(path.join(dir, d.name), r, depth + 1); continue; }
      try { const st = fs.statSync(path.join(dir, d.name)); stats[r] = st.size + ':' + Math.round(st.mtimeMs); n++; } catch (e) {}
    }
  };
  walk(proj, '', 0);
  return { proj, files, stats, at: Date.now(), ms: Date.now() - t0 };
}

/* ---------- 小工具 ---------- */
const J = s => { if (s == null) return undefined; try { return JSON.parse(s); } catch (e) { return undefined; } };
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const short = (v, n = 18) => { let s = v === undefined ? '（無）' : typeof v === 'string' ? v : JSON.stringify(v); if (s === '') s = '（空）'; return s.length > n ? s.slice(0, n - 1) + '…' : s; };
const mmss = s => { s = Math.max(0, Math.round(s || 0)); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = s % 60; return (h ? h + ':' + String(m).padStart(2, '0') : String(m)) + ':' + String(x).padStart(2, '0'); };
const CAM_NAME = k => k == null ? '（無）' : k === 'wide' ? '全景' : String(k);
function merge(iv, gap = 0.02) { const a = iv.filter(x => x[1] > x[0]).sort((p, q) => p[0] - q[0]); const o = []; for (const x of a) { const l = o[o.length - 1]; if (l && x[0] <= l[1] + gap) l[1] = Math.max(l[1], x[1]); else o.push([x[0], x[1]]); } return o; }
function subtract(A, B) {   // A−B（都已 merge）
  const out = []; for (const [a0, a1] of A) { let cur = a0; for (const [b0, b1] of B) { if (b1 <= cur || b0 >= a1) continue; if (b0 > cur) out.push([cur, b0]); cur = Math.max(cur, b1); if (cur >= a1) break; } if (cur < a1) out.push([cur, a1]); }
  return out;
}

/* ---------- 剪輯清單 → 錄音機時間的片段 ---------- */
function clMap(cl, fps) {
  const clips = (cl && cl.clips) || [], pieces = (cl && cl.audio_pieces) || [];
  const P = []; let pf = 0; for (const p of pieces) { const fr = Number(p.frames) || 0; P.push({ f0: pf, f1: pf + fr, src: Number(p.src_s) || 0 }); pf += fr; }
  const segs = []; let f = 0;
  for (const c of clips) {
    const fr = Number(c.frames) || 0, f0 = f, f1 = f + fr; f = f1;
    if (!P.length) { const r0 = Number(c.src_s) || 0; segs.push({ r0, r1: r0 + fr / fps, cam: c.camera, t0: f0 / fps, id: c.id }); continue; }
    for (const p of P) { const a = Math.max(f0, p.f0), b = Math.min(f1, p.f1); if (b <= a) continue; segs.push({ r0: p.src + (a - p.f0) / fps, r1: p.src + (b - p.f0) / fps, cam: c.camera, t0: a / fps, id: c.id }); }
  }
  const recToTl = r => { let best = null, bd = 1e9; for (const s of segs) { if (r >= s.r0 - 1e-6 && r <= s.r1 + 1e-6) return s.t0 + (r - s.r0); const d = Math.min(Math.abs(r - s.r0), Math.abs(r - s.r1)); if (d < bd) { bd = d; best = r < s.r0 ? s.t0 : s.t0 + (s.r1 - s.r0); } } return best == null ? 0 : best; };
  const bounds = []; for (let i = 1; i < segs.length; i++) { const L = segs[i - 1], R = segs[i]; if (L.id !== R.id && Math.abs(L.r1 - R.r0) < 0.02) bounds.push({ r: R.r0, camL: L.cam, camR: R.cam }); }
  return { segs, recToTl, bounds, kept: merge(segs.map(s => [s.r0, s.r1])) };
}
function camAt(segs, r) { for (const s of segs) if (r >= s.r0 && r < s.r1) return s.cam; return undefined; }

function cutlistDiff(a, b, fps, words) {
  const acts = [];
  if (!b || !Array.isArray(b.clips)) return acts;
  if (!a || !Array.isArray(a.clips)) return [{ kind: 'clip', op: 'rebuild', r0: 0, r1: 0, tool: 'select', label: '產生了剪輯清單（' + b.clips.length + ' 段）' }];
  const A = clMap(a, fps), B = clMap(b, fps), tol = Math.max(0.6 / fps, 0.02);
  const tl = r => mmss(B.recToTl(r));
  const txt = (r0, r1) => { const w = words.filter(x => x[0] >= r0 - 0.05 && x[1] <= r1 + 0.05).map(x => x[2]).join(''); return w ? '「' + short(w, 14) + '」' : ''; };
  const removed = subtract(A.kept, B.kept).filter(x => x[1] - x[0] >= 0.04), added = subtract(B.kept, A.kept).filter(x => x[1] - x[0] >= 0.04);
  for (const [r0, r1] of removed) acts.push({ kind: 'clip', op: 'cut', r0, r1, tool: 'select', label: '刪除' + (txt(r0, r1) || ' ' + (r1 - r0).toFixed(1) + ' 秒') + '（' + tl(r0) + '）' });
  for (const [r0, r1] of added) acts.push({ kind: 'clip', op: 'keep', r0, r1, tool: 'select', label: '恢復' + (txt(r0, r1) || ' ' + (r1 - r0).toFixed(1) + ' 秒') + '（' + tl(r0) + '）' });
  const nearEdge = r => removed.concat(added).some(([x, y]) => Math.abs(r - x) < 0.05 || Math.abs(r - y) < 0.05);
  const has = (L, r) => L.some(x => Math.abs(x.r - r) < tol);
  const newB = B.bounds.filter(x => !has(A.bounds, x.r) && !nearEdge(x.r)), oldB = A.bounds.filter(x => !has(B.bounds, x.r) && !nearEdge(x.r));
  // 機位不同的範圍（兩邊都保留的部分）
  let cd = [];
  for (const s of B.segs) for (const o of A.segs) { const x = Math.max(s.r0, o.r0), y = Math.min(s.r1, o.r1); if (y - x > 0.5 / fps && s.cam !== o.cam) cd.push({ r0: x, r1: y, from: o.cam, to: s.cam }); }
  cd.sort((p, q) => p.r0 - q.r0); const cm = []; for (const c of cd) { const l = cm[cm.length - 1]; if (l && Math.abs(l.r1 - c.r0) < 0.03 && l.from === c.from && l.to === c.to) l.r1 = c.r1; else cm.push(Object.assign({}, c)); }
  const take = (L, r) => { const i = L.findIndex(x => Math.abs(x.r - r) < tol); return i >= 0 ? L.splice(i, 1)[0] : null; };
  for (const c of cm) {
    const oL = take(oldB, c.r0), nR = oL ? take(newB, c.r1) : null;
    if (oL && nR) { acts.push({ kind: 'clip', op: 'trim', r0: c.r0, r1: c.r1, at: c.r1, tool: 'select', label: '修剪接點 ' + Math.round((c.r1 - c.r0) * fps) + ' 幀（' + tl(c.r1) + '）' }); continue; }
    if (oL) oldB.push(oL);
    const nL = take(newB, c.r0), oR = nL ? take(oldB, c.r1) : null;
    if (nL && oR) { acts.push({ kind: 'clip', op: 'trim', r0: c.r0, r1: c.r1, at: c.r0, tool: 'select', label: '修剪接點 ' + Math.round((c.r1 - c.r0) * fps) + ' 幀（' + tl(c.r0) + '）' }); continue; }
    if (nL) newB.push(nL);
    take(newB, c.r0); take(newB, c.r1); take(oldB, c.r0); take(oldB, c.r1);
    acts.push({ kind: 'clip', op: 'cam', r0: c.r0, r1: c.r1, from: c.from, to: c.to, tool: 'select', label: '換機位 ' + CAM_NAME(c.from) + '→' + CAM_NAME(c.to) + '（' + tl(c.r0) + '）' });
  }
  for (const x of newB) acts.push({ kind: 'clip', op: 'split', r0: x.r, r1: x.r, tool: 'razor', label: '剃刀切開（' + tl(x.r) + '）' });
  for (const x of oldB) acts.push({ kind: 'clip', op: 'join', r0: x.r, r1: x.r, tool: 'select', label: '接回接點（' + tl(x.r) + '）' });
  // 刪除／恢復後重跑「套用剪輯」會連帶重排附近的機位（短段合併、插話全景），那些是刪除的連帶結果，不另外列
  const edges = removed.concat(added).flatMap(x => x);
  const side = x => edges.length && x.op !== 'cut' && x.op !== 'keep' && edges.some(e => (x.r0 - 3 <= e && e <= x.r1 + 3));
  return acts.filter(x => !side(x)).sort((p, q) => p.r0 - q.r0);
}

function flat(o, pre, out, depth) { out = out || {}; if (o && typeof o === 'object' && !Array.isArray(o) && depth < 4) { for (const k of Object.keys(o)) flat(o[k], pre ? pre + '.' + k : k, out, depth + 1); } else out[pre] = o; return out; }
function leafDiff(a, b) { const A = flat(a || {}, '', {}, 0), B = flat(b || {}, '', {}, 0); const ks = new Set(Object.keys(A).concat(Object.keys(B))); const o = []; for (const k of ks) if (!same(A[k], B[k])) o.push({ key: k, old: A[k], new: B[k] }); return o; }

function txLabel(o, n) {   // 只列不同的那幾個字：改字「新聞」→「消息」
  let p = 0; while (p < o.length && p < n.length && o[p] === n[p]) p++;
  let q = 0; while (q < o.length - p && q < n.length - p && o[o.length - 1 - q] === n[n.length - 1 - q]) q++;
  const om = o.slice(p, o.length - q), nm = n.slice(p, n.length - q);
  return '改字「' + (short(om, 10) || '（插入）') + '」→「' + (short(nm, 10) || '（刪掉）') + '」';
}
/* ---------- 前後比對 → 動作清單 ---------- */
function diff(A, B, ctx) {
  ctx = ctx || {}; const fps = Number(ctx.fps) || 23.976, acts = [];
  const al = rel => /^reel\//.test(rel) && (A.files['專案檔/' + rel.slice(5)] !== undefined || B.files['專案檔/' + rel.slice(5)] !== undefined) ? '專案檔/' + rel.slice(5) : rel;   /* proj89 #7：新專案的設定檔在 專案檔/（同一份內容，不同位置） */
  const F = rel => [J(A.files[al(rel)]), J(B.files[al(rel)])], changed = rel => A.files[al(rel)] !== B.files[al(rel)];
  // 字（錄音機秒）：給刪除／恢復加上那段話
  let words = []; const tm = J(B.files['talk/transcript_mix.json']) || J(A.files['talk/transcript_mix.json']);
  const tsrc = Array.isArray(tm) ? [tm] : Object.keys(B.files).filter(k => /^talk\/transcript_/.test(k)).map(k => J(B.files[k])).filter(Array.isArray);
  for (const T of tsrc) for (const g of T) for (const w of (g && g.w) || []) if (Array.isArray(w) && w.length >= 3) words.push(w);
  // 1. 剪輯清單
  let clipActs = [];
  for (const rel of ['speaker_switch/cutlist_final.json', 'talk/cutlist_manual.json']) if (changed(rel)) { const [a, b] = F(rel); clipActs = clipActs.concat(cutlistDiff(a, b, fps, words)); }
  if (!clipActs.length) {   // 清單沒變（例如只寫了手動剪清單、還沒套用）：用手動剪清單新增的那幾筆
    for (const rel of ['talk/manual_cuts.json', 'talk/manual_cuts_raw.json']) if (changed(rel)) {
      const [a, b] = F(rel); const n0 = Array.isArray(a) ? a.length : 0; if (!Array.isArray(b)) continue;
      for (const x of b.slice(n0)) { const r0 = Number(x.src_a), r1 = Number(x.src_b); if (!(r1 > r0)) continue; const keep = x.action === 'keep'; clipActs.push({ kind: 'clip', op: keep ? 'keep' : 'cut', r0, r1, tool: 'select', label: (keep ? '恢復' : '刪除') + (x.text ? '「' + short(x.text, 14) + '」' : ' ' + (r1 - r0).toFixed(1) + ' 秒') }); }
    }
  }
  acts.push(...clipActs);
  // 2. 逐字稿改字
  for (const rel of Object.keys(B.files).filter(k => /^talk\/transcript_[^.]+\.json$/.test(k) && k !== 'talk/transcript_edits.json')) {
    if (!changed(rel)) continue; const [a, b] = F(rel); const sp = rel.slice(16, -5);
    if (!Array.isArray(b)) continue;
    if (!Array.isArray(a) || Math.abs(a.length - b.length) > 2) { acts.push({ kind: 'note', label: '重新產生逐字稿（' + sp + '）' }); continue; }
    const segText = g => g ? (g.w ? g.w.map(w => w[2]).join('') : String(g.t || '')) : '';
    for (const g of b) { const o = a.find(x => Math.abs(Number(x.s) - Number(g.s)) < 0.005); if (o && segText(o) !== segText(g)) acts.push({ kind: 'tx', speaker: sp, s: Number(g.s), old: segText(o), new: segText(g), label: txLabel(segText(o), segText(g)) }); }
  }
  // 3. 專案設定參數（logic.json）
  if (changed('logic.json')) {
    const [a, b] = F('logic.json'); const pa = (a && a.params) || {}, pb = (b && b.params) || {};
    for (const k of new Set(Object.keys(pa).concat(Object.keys(pb)))) if (!same(pa[k], pb[k])) acts.push({ kind: 'param', path: k, old: pa[k], new: pb[k], label: k, val: (pa[k] === undefined ? '預設' : short(pa[k], 14)) + ' → ' + (pb[k] === undefined ? '預設' : short(pb[k], 14)) });
    for (const sec of ['modules', 'stages', 'features']) { const ma = (a && a[sec]) || {}, mb = (b && b[sec]) || {}; for (const k of new Set(Object.keys(ma).concat(Object.keys(mb)))) { const x = Object.assign({}, ma[k]), y = Object.assign({}, mb[k]); delete x.updated; delete y.updated; if (!same(x, y)) acts.push({ kind: 'note', label: '專案設定「' + ((y && y.name) || (x && x.name) || k) + '」的說明／狀態' }); } }
  }
  // 4. 跑了哪些步驟（run_state.json）
  const stepActs = [];
  if (changed('run_state.json')) {
    const [a, b] = F('run_state.json'); const sa = (a && a.steps) || {}, sb = (b && b.steps) || {};
    for (const id of Object.keys(sb)) { const x = sa[id] || {}, y = sb[id] || {}; if (y.started && (y.started !== x.started || y.ended !== x.ended)) stepActs.push({ kind: 'step', step: id, state: y.state, label: '執行「' + ((ctx.stepName && ctx.stepName(id)) || id) + '」' + (y.state === 'failed' ? '（失敗）' : y.state === 'running' ? '（執行中）' : '') }); }
    stepActs.sort((p, q) => String(sb[p.step].started).localeCompare(String(sb[q.step].started)));
  }
  acts.push(...stepActs);
  // 4b. 網路素材（aifetch）：抓了哪些、保留／捨棄
  const webCh = changed('網路素材/web_assets.json');
  if (webCh) { const [a, b] = F('網路素材/web_assets.json'); const ia = new Map(((a && a.items) || []).map(x => [x.id, x])), nm = x => '「' + short(x.title || x.name, 16) + '」';
    for (const x of (b && b.items) || []) { const o = ia.get(x.id); if (!o) acts.push({ kind: 'note', web: true, label: '抓網路素材' + nm(x) + '（' + (x.status === 'kept' ? '已加入素材庫' : '待確認') + (x.need_credit ? '，需標示出處' : '') + '）' }); else if (o.status !== x.status) acts.push({ kind: 'note', web: true, label: ({ kept: '保留', trashed: '捨棄', pending: '救回' }[x.status] || x.status) + '網路素材' + nm(x) }); } }
  // 5. 專案設定
  if (changed('project.json')) { const [a, b] = F('project.json'); const d = leafDiff(a, b).filter(x => !/(^|\.)(updated|saved_at|synced)$/.test(x.key) && !(webCh && /^media\.(extra|added|exclude)$/.test(x.key))); if (d.length > 4) acts.push({ kind: 'note', label: '專案設定改了 ' + d.length + ' 項' }); else for (const x of d) acts.push({ kind: 'note', label: '專案設定 ' + x.key + '：' + short(x.old, 12) + ' → ' + short(x.new, 12) }); }
  // 6. 短片故事
  if (changed('reel/story.json')) {
    const [a, b] = F('reel/story.json'); const sa = (a && a.story) || [], sb = (b && b.story) || []; const ida = sa.map(x => x.id), idb = sb.map(x => x.id);
    const nm = x => x.caption ? '「' + short(x.caption, 10) + '」' : x.source ? short(String(x.source).replace(/^.*[\\/]/, ''), 18) : String(x.id);
    for (const x of sb) { const o = sa.find(y => y.id === x.id); if (!o) acts.push({ kind: 'reel', op: 'add', id: x.id, label: '加入片段 ' + nm(x) }); else if (!same(o, x)) { const ks = Object.keys(Object.assign({}, o, x)).filter(k => !same(o[k], x[k]));
      const slip = ks.length === 2 && ks.includes('in_s') && ks.includes('out_s') && Math.abs((x.out_s - x.in_s) - (o.out_s - o.in_s)) < 1e-3;   /* 只有入出點同步動、長度不變＝滑移（2026-11-07） */
      acts.push(Object.assign({ kind: 'reel', op: 'mod', id: x.id, label: (slip ? '滑移片段 ' : '調整片段 ') + nm(x) + (slip ? '（入點 ' + Number(o.in_s).toFixed(2) + ' → ' + Number(x.in_s).toFixed(2) + ' s）' : '（' + ks.slice(0, 3).join('、') + '）') }, slip ? { slip: true } : {})); } }
    for (const o of sa) if (!idb.includes(o.id)) acts.push({ kind: 'reel', op: 'del', id: o.id, label: '移除片段 ' + nm(o) });
    const common = ida.filter(i => idb.includes(i)), order2 = idb.filter(i => ida.includes(i)); if (!same(common, order2)) acts.push({ kind: 'reel', op: 'order', id: order2[0], label: '重新排列片段順序' });
  }
  if (changed('reel/settings.json')) { const [a, b] = F('reel/settings.json'); const d = leafDiff(a, b).filter(x => !/(^|\.)(saved_at|updated)$/.test(x.key)); if (d.length > 3) acts.push({ kind: 'note', label: '影片剪輯設定改了 ' + d.length + ' 項' }); else for (const x of d) acts.push({ kind: 'note', reel: true, label: '影片剪輯設定 ' + x.key + '：' + short(x.old, 12) + ' → ' + short(x.new, 12) }); }
  if (changed('reel/music.json')) acts.push({ kind: 'note', reel: true, label: '音樂軌改動' });
  if (changed('captions/breaks.json')) { const [a, b] = F('captions/breaks.json'); const A0 = Array.isArray(a) ? a : [], B0 = Array.isArray(b) ? b : [], key = x => x.who + '|' + Math.round(Number(x.r) * 1000) + '|' + x.action;   /* 手動斷字幕（2026-11-08）：演出＝游標點改字、那句打亮 */
    const ka = new Set(A0.map(key)), kb = new Set(B0.map(key)), add = B0.filter(x => !ka.has(key(x))), gone = A0.filter(x => !kb.has(key(x)) && !B0.some(y => y.who === x.who && Math.abs(Number(y.r) - Number(x.r)) < 0.006));
    for (const x of add) acts.push({ kind: 'capbreak', speaker: x.who, r: Number(x.r), action: x.action, label: (x.action === 'join' ? '合併字幕' : '斷開字幕') + '（Enter）' });
    for (const x of gone) acts.push({ kind: 'capbreak', speaker: x.who, r: Number(x.r), action: 'undo', label: '取消字幕' + (x.action === 'join' ? '合併' : '斷點') }); }
  if (changed('captions/captions.srt') && !stepActs.length && !changed('captions/breaks.json')) acts.push({ kind: 'note', label: '字幕檔更新（captions.srt）' });
  if (changed('captions/style.json')) { const [a, b] = F('captions/style.json'); const x = a || {}, y = b || {}; const ps = [];   /* 長片字幕樣式／位置／顯示（2026-11-08）：演出＝假游標點字幕樣式鈕（打亮） */
    if (!same(x.preset, y.preset)) ps.push('樣式 ' + (x.preset || 'clean') + ' → ' + (y.preset || 'clean')); if (!same(x.pos, y.pos)) ps.push('位置移動'); if (!same(x.show, y.show)) ps.push(y.show === false ? '隱藏字幕' : '顯示字幕');
    acts.push({ kind: 'note', cap: y.show === false || !same(x.show, y.show) ? 'show' : 'style', label: '字幕：' + (ps.join('、') || '設定更新') }); }
  // 7. 其他檔案：看不出語意的列「改了 檔名」（跑了流程步驟時，步驟的產物不逐一列）
  const known = new Set(READ.concat(Object.keys(A.files), Object.keys(B.files)));
  const ch = []; for (const k of new Set(Object.keys(A.stats).concat(Object.keys(B.stats)))) { if (A.stats[k] === B.stats[k] || known.has(k) || NOISE.test(k)) continue; ch.push({ k, how: !A.stats[k] ? '新增' : !B.stats[k] ? '刪除' : '改了' }); }
  if (stepActs.length) { if (ch.length) acts.push({ kind: 'note', label: '步驟產生／更新了 ' + ch.length + ' 個檔案' }); }
  else for (const x of ch) acts.push({ kind: 'file', file: x.k, label: x.how + ' ' + x.k });
  return acts;
}

/* ---------- 排程：合併、每個動作演多久 ---------- */
const GROUP_LABEL = { 'clip:cut': n => '刪除 ' + n + ' 段', 'clip:keep': n => '恢復 ' + n + ' 段', 'clip:split': n => '剃刀切開 ' + n + ' 處', 'clip:cam': n => '換機位 ' + n + ' 處', 'clip:trim': n => '修剪 ' + n + ' 個接點', 'clip:join': n => '接回 ' + n + ' 個接點',
  'tx:': n => '改字 ' + n + ' 句', 'capbreak:': n => '字幕斷點 ' + n + ' 處', 'param:': n => '改了 ' + n + ' 個參數', 'step:': n => '執行 ' + n + ' 個步驟', 'reel:add': n => '加入 ' + n + ' 個片段', 'reel:del': n => '移除 ' + n + ' 個片段', 'reel:mod': n => '調整 ' + n + ' 個片段', 'note:': n => '其他 ' + n + ' 項改動', 'file:': n => '改了 ' + n + ' 個檔案' };
const MAX_SHOW = 12;
/* 動作 → 演出指令（commands.js 的指令 id）：{ …原動作, cmd, args, page }；page＝preview（訪談編輯器）／reel（短片）／console（專案設定）／null（只有提示框文字）
   cmd＝focus＝沒有對應的單一指令，照舊打亮（修剪接點 trim、重產剪輯清單 rebuild、移除的短片片段、其他設定） */
const CLIP_CMD = { cut: 'tx.cut', keep: 'tx.keep', split: 'clip.split', cam: 'clip.cam', join: 'clip.restoreSeam' };   // 剪字／恢復先演逐字稿（選字→右鍵選單），那段沒有逐字稿時編輯器改演時間軸片段選單
function toCmd(a) {
  let cmd = 'focus', args = {}, page = null;
  if (a.kind === 'clip') { page = 'preview'; cmd = CLIP_CMD[a.op] || 'focus'; args = { r0: a.r0, r1: a.r1 }; if (a.op === 'cam') args.cam = a.to; }
  else if (a.kind === 'tx') { page = 'preview'; cmd = 'tx.edit'; args = { speaker: a.speaker, s: a.s }; }
  else if (a.kind === 'param') { page = 'console'; cmd = 'console.param'; args = { path: a.path, old: a.old, new: a.new }; }
  else if (a.kind === 'step') { page = 'console'; cmd = 'console.run'; args = { steps: (a.items || [a]).map(x => x.step) }; }
  else if (a.kind === 'reel') { page = 'reel'; if (a.op !== 'del') cmd = a.slip && !a.group ? 'reel.slip' : 'reel.select'; args = { id: a.id }; }   /* reel.slip＝演滑移（reel/shell.js __aiDemo），其餘＝選起來 */
  else if (a.kind === 'capbreak') { page = 'preview'; cmd = 'tx.capBreak'; args = { speaker: a.speaker, r: a.r }; }   /* 手動斷字幕：preview __aiDemo 演改字＋打亮那句 */
  else if (a.kind === 'note' && a.reel) page = 'reel';
  else if (a.kind === 'note' && a.cap) { page = 'preview'; cmd = a.cap === 'show' ? 'tx.captionsShow' : 'tx.captionsStyle'; }   /* 字幕樣式／位置：游標點字幕鈕打亮（拖曳演出未做） */
  return Object.assign({}, a, { cmd, args, page });
}
function plan(acts) {
  let items = acts.slice();
  if (items.length > MAX_SHOW) {
    const g = new Map(); for (const a of items) { const k = a.kind + ':' + (a.kind === 'clip' || a.kind === 'reel' ? a.op || '' : ''); if (!g.has(k)) g.set(k, []); g.get(k).push(a); }
    items = [...g.entries()].map(([k, L]) => L.length === 1 ? L[0] : Object.assign({}, L[0], { group: true, items: L, label: (GROUP_LABEL[k] || (n => n + ' 項改動'))(L.length) }));
    if (items.length > MAX_SHOW) { const rest = items.splice(MAX_SHOW - 1); const n = rest.reduce((s, x) => s + (x.items ? x.items.length : 1), 0); items.push({ kind: 'note', group: true, items: rest, label: '其他 ' + n + ' 項改動' }); }
  }
  items = items.map(toCmd);
  const N = items.length; if (!N) return { items, per: 0, total: 0 };
  const per = N * 1500 < 5000 ? 5000 / N : Math.min(1500, 10000 / N);   // 總長 5～10 秒：少就放慢到 5 秒，多就壓縮到 10 秒內
  return { items, per: Math.round(per), total: Math.round(per * N) };
}

/* ---------- 注入各頁的凍結遮罩（專案設定、編輯器、短片、輸出視窗）：擋滑鼠鍵盤、顯示「AI 處理中…」／重播字幕＋略過 ---------- */
const OVERLAY_JS = `(()=>{ if (window.__aiOv) return true;
  window.__aiSkip = () => { const B = window.APP || window.WULING_BRIDGE; if (B && B.call) B.call('ai_skip'); };
  const st = document.createElement('style'); st.textContent = \`
  #__aiov{position:fixed;inset:0;z-index:var(--z-system,2147483000);background:color-mix(in srgb,var(--bg,#1d1d1d) 52%,transparent);cursor:progress;display:none;transition:background .25s}
  #__aiov.rp{background:color-mix(in srgb,var(--bg,#1d1d1d) 10%,transparent);cursor:default}
  #__aiov .b{position:absolute;left:50%;top:14px;transform:translateX(-50%);display:flex;align-items:center;gap:10px;max-width:min(560px,90vw);padding:6px 8px 6px 14px;border-radius:20px;background:var(--pop,#2f2f2f);color:var(--ink,#e6e6e6);border:1px solid var(--line2,#555);box-shadow:var(--shadow,0 8px 24px rgba(0,0,0,.45));font:14px/1.5 "Noto Sans TC","Microsoft JhengHei",system-ui,sans-serif;white-space:nowrap}
  #__aiov .b[hidden]{display:none}
  #__aiov .t{overflow:hidden;text-overflow:ellipsis;min-width:0}
  #__aiov .n{color:var(--text2,#aaa);font-size:13px;flex:none}
  #__aiov .d{width:8px;height:8px;border-radius:50%;background:var(--ink,#ddd);flex:none;animation:__aip 1.1s ease-in-out infinite}
  @keyframes __aip{0%,100%{opacity:.25}50%{opacity:1}}
  #__aiov button{flex:none;min-height:30px;border:1px solid transparent;border-radius:15px;background:transparent;color:inherit;font:inherit;padding:0 12px;cursor:pointer}
  #__aiov button:hover{background:var(--act-bg,#363636)}
  .__ai-lit{background:var(--act-bg,#363636)!important;color:var(--act-fg,#f4f4f4)!important;transition:background .2s}
  .__ai-chg{position:absolute;z-index:calc(var(--z-system,2147483000) - 1);padding:3px 10px;border-radius:12px;background:var(--pop,#2f2f2f);color:var(--act-fg,#f4f4f4);border:1px solid var(--line2,#555);font:13px/1.5 "IBM Plex Mono",Consolas,"Noto Sans TC",monospace;white-space:nowrap;pointer-events:none;box-shadow:var(--shadow,0 8px 24px rgba(0,0,0,.45))}
  @media (prefers-reduced-motion: reduce){#__aiov .d{animation:none}}\`;
  document.head.append(st);
  const ov = document.createElement('div'); ov.id = '__aiov'; ov.setAttribute('role', 'status'); ov.setAttribute('aria-live', 'polite');
  ov.innerHTML = '<div class="b" hidden><span class="d"></span><span class="t"></span><span class="n"></span><button type="button" class="sk" hidden>略過（Esc）</button></div>';
  document.body.append(ov);
  const stop = e => { if (ov.style.display === 'none') return; if (e.target && e.target.closest && e.target.closest('#__aiov .sk')) return; e.preventDefault(); e.stopImmediatePropagation(); };
  for (const ev of ['keydown', 'keyup', 'keypress', 'wheel', 'contextmenu', 'dragstart', 'drop', 'dragover']) addEventListener(ev, e => { if (ov.style.display === 'none') return; if (ev === 'keydown' && e.key === 'Escape' && ov.classList.contains('rp')) { window.__aiSkip && window.__aiSkip(); } stop(e); }, { capture: true, passive: false });
  ov.querySelector('.sk').onclick = () => window.__aiSkip && window.__aiSkip();
  ov.addEventListener('pointerdown', e => { if (ov.classList.contains('rp') && !(e.target && e.target.closest && e.target.closest('#__aiov .sk'))) { e.preventDefault(); window.__aiSkip && window.__aiSkip(); } });   /* aianim：重演中點畫面任何地方＝跳到結果 */
  window.__aiOv = { set(o) { o = o || {}; const on = o.mode === 'busy' || o.mode === 'replay'; ov.style.display = on ? 'block' : 'none'; ov.classList.toggle('rp', o.mode === 'replay');
      const b = ov.querySelector('.b'); b.hidden = !on || !o.badge; ov.querySelector('.t').textContent = o.text || ''; ov.querySelector('.n').textContent = o.n || ''; ov.querySelector('.sk').hidden = o.mode !== 'replay'; ov.querySelector('.d').style.display = o.mode === 'busy' ? '' : 'none';
      if (on && document.activeElement && document.activeElement.blur && document.activeElement !== document.body) { try { document.activeElement.blur(); } catch (e) {} }
      if (!on) { document.querySelectorAll('.__ai-lit').forEach(e => e.classList.remove('__ai-lit')); document.querySelectorAll('.__ai-chg').forEach(e => e.remove()); } return true; },
    lit(el, ms) { if (!el) return; el.classList.add('__ai-lit'); setTimeout(() => el.classList.remove('__ai-lit'), ms || 1200); },
    chg(el, text, ms) { if (!el) return; const r = el.getBoundingClientRect(); const c = document.createElement('div'); c.className = '__ai-chg'; c.textContent = text; document.body.append(c); const x = Math.min(innerWidth - c.offsetWidth - 8, Math.max(8, r.right - c.offsetWidth)); const y = r.top - c.offsetHeight - 6 > 4 ? r.top - c.offsetHeight - 6 : r.bottom + 6; c.style.left = (x + scrollX) + 'px'; c.style.top = (y + scrollY) + 'px'; setTimeout(() => c.remove(), ms || 1500); } };
  return true; })()`;

/* ================= A8 S1：動作稿（op）＝「邊想邊做」舞台的輸入（knowledge/設計_AI排片動畫_A8.md §3） =================
   op：{ seq, turn, src:'ai'|'auto'|'cam', op:'add'|'del'|'move'|'trim'|'speed'|'trans'|'mod'|'card'|'music'|'cam'|'cut'|'keep', id,
         before:{…}, after:{…}（只放這步有變的欄位；after 沒有、gone 有的欄位＝刪掉）, gone:[…], why?, whyKey?, whyArgs?, from? }
   add：after.index＋after.clip；del：before.index＋before.clip；move：before.index→after.index（都是「套用當下」的位置）。
   核心保證：applyOps(前, storyDiff(前, 後)) 深度等於 後（tests/test_ai_stage.js 隨機驗）。 */
const clone = v => v === undefined ? undefined : JSON.parse(JSON.stringify(v));
function deq(a, b) {   // 不看 key 順序的深度相等
  if (a === b) return true; if (a == null || b == null || typeof a !== 'object' || typeof b !== 'object') return false;
  if (Array.isArray(a) !== Array.isArray(b)) return false;
  if (Array.isArray(a)) return a.length === b.length && a.every((x, i) => deq(x, b[i]));
  const ka = Object.keys(a).filter(k => a[k] !== undefined), kb = Object.keys(b).filter(k => b[k] !== undefined);
  return ka.length === kb.length && ka.every(k => deq(a[k], b[k]));
}
const SPEED_KEYS = ['speed', 'curve'], TRANS_KEYS = ['trans_in'], TRIM_KEYS = ['in_s', 'out_s'];
function normState(x) { return Array.isArray(x) ? { story: x } : Object.assign({}, x || {}, { story: (x && x.story) || [] }); }

/* 最長遞增子序列（回傳「留在原位」的索引集合）：O(n log n) */
function lisKeep(seq) {
  const n = seq.length, tails = [], prev = new Array(n).fill(-1); let tIdx = [];
  for (let i = 0; i < n; i++) {
    let lo = 0, hi = tails.length; while (lo < hi) { const m = (lo + hi) >> 1; if (tails[m] < seq[i]) lo = m + 1; else hi = m; }
    tails[lo] = seq[i]; tIdx[lo] = i; prev[i] = lo ? tIdx[lo - 1] : -1;
  }
  const keep = new Set(); let k = tails.length ? tIdx[tails.length - 1] : -1; while (k >= 0) { keep.add(k); k = prev[k]; }
  return keep;
}
function fieldDelta(o, n, keys) {   // 這幾個欄位的前後差：{ before, after, gone } 或 null
  const before = {}, after = {}, gone = []; let any = false;
  for (const k of keys) { if (deq(o[k], n[k])) continue; any = true; if (o[k] !== undefined) before[k] = clone(o[k]); if (n[k] === undefined) gone.push(k); else after[k] = clone(n[k]); }
  return any ? { before, after, gone } : null;
}
function storyDiff(A, B, opt) {
  opt = opt || {}; const a = normState(A), b = normState(B), sa = a.story, sb = b.story, ops = [];
  const push = (op, id, extra) => { const o = Object.assign({ seq: ops.length + 1, turn: opt.turn || null, src: opt.src || 'ai', op, id }, extra); const w = typeof opt.why === 'string' ? opt.why : opt.why && opt.why[id]; if (w && !o.why) o.why = String(w); ops.push(o); return o; };
  const idsB = new Set(sb.map(c => c.id)), idsA = new Set(sa.map(c => c.id));
  let W = sa.map(c => c.id);   // 模擬套用中的 id 順序
  // 1. 刪除（依目前位置；先刪後面的，index 不互相影響）
  for (const c of sa.slice().reverse()) if (!idsB.has(c.id)) { const i = W.indexOf(c.id); W.splice(i, 1); push('del', c.id, { before: { index: i, clip: clone(c) } }); }
  // 2. 移動：共同的 id，目標順序裡不在 LIS 的搬到「目標前一個」後面
  const common = sb.map(c => c.id).filter(i => idsA.has(i)), posA = new Map(W.map((id, i) => [id, i]));
  const keep = lisKeep(common.map(id => posA.get(id)));
  common.forEach((id, ti) => { if (keep.has(ti)) return; const from = W.indexOf(id); W.splice(from, 1); const to = ti ? W.indexOf(common[ti - 1]) + 1 : 0; W.splice(to, 0, id); push('move', id, { before: { index: from }, after: { index: to } }); });
  // 3. 新增（依 after 順序；前面的都已就位，插在最終 index）
  sb.forEach((c, i) => { if (idsA.has(c.id)) return; W.splice(i, 0, c.id); push('add', c.id, { after: { index: i, clip: clone(c) }, from: opt.from || null }); });
  // 4. 逐欄：trim／speed／trans／mod
  const byA = new Map(sa.map(c => [c.id, c]));
  for (const n of sb) {
    const o = byA.get(n.id); if (!o) continue;
    for (const [op, keys] of [['trim', TRIM_KEYS], ['speed', SPEED_KEYS], ['trans', TRANS_KEYS]]) { const d = fieldDelta(o, n, keys); if (d) push(op, n.id, d); }
    const rest = Array.from(new Set(Object.keys(o).concat(Object.keys(n)))).filter(k => k !== 'id' && ![].concat(TRIM_KEYS, SPEED_KEYS, TRANS_KEYS).includes(k));
    const d = fieldDelta(o, n, rest); if (d) push('mod', n.id, d);
  }
  // 5. 整體：音樂、卡片
  if (!deq(a.music, b.music)) push('music', 'music', { before: clone(a.music), after: clone(b.music) });
  if (!deq(a.cards, b.cards)) push('card', 'cards', { before: clone(a.cards), after: clone(b.cards) });
  // 安全網：套回去不等於「後」→ 整份取代（不該發生；測試會抓）
  if (!deq(applyOps(a, ops), b)) return [{ seq: 1, turn: opt.turn || null, src: opt.src || 'ai', op: 'replace', id: '*', before: clone(a), after: clone(b) }];
  return ops;
}
function applyOps(A, ops) {   // 依序套 op → 新狀態（不改輸入）
  const st = clone(normState(A)); let S = st.story;
  for (const o of ops) {
    if (o.op === 'replace') { return clone(normState(o.after)); }
    if (o.op === 'music') { if (o.after === undefined) delete st.music; else st.music = clone(o.after); continue; }
    if (o.op === 'card') { if (o.after === undefined) delete st.cards; else st.cards = clone(o.after); continue; }
    if (o.op === 'del') { const i = S.findIndex(c => c.id === o.id); if (i >= 0) S.splice(i, 1); continue; }
    if (o.op === 'add') { S.splice(Math.min(o.after.index, S.length), 0, clone(o.after.clip)); continue; }
    if (o.op === 'move') { const i = S.findIndex(c => c.id === o.id); if (i < 0) continue; const [c] = S.splice(i, 1); S.splice(Math.min(o.after.index, S.length), 0, c); continue; }
    const c = S.find(x => x.id === o.id); if (!c) continue;
    for (const k of Object.keys(o.after || {})) c[k] = clone(o.after[k]); for (const k of o.gone || []) delete c[k];
  }
  return Array.isArray(A) ? st.story : st;
}

/* 自動切機位：cutlistDiff 的動作 → 舞台 op（id＝「r0-r1」錄音機秒；cam 的 before／after＝機位名；reason／who 給 why 模板用） */
function camOps(a, b, fps, opt) {
  opt = opt || {}; fps = Number(fps) || 23.976; const acts = cutlistDiff(a, b, fps, opt.words || []), B = b && Array.isArray(b.clips) ? clMap(b, fps) : { segs: [] };
  const byId = new Map(((b && b.clips) || []).map(c => [c.id, c])), out = [];
  for (const x of acts) {
    if (!['cam', 'cut', 'keep', 'trim'].includes(x.op)) continue;
    const seg = B.segs.find(s => x.r0 >= s.r0 - 1e-6 && x.r0 < s.r1), clip = seg && byId.get(seg.id);
    const o = { seq: out.length + 1, turn: opt.turn || null, src: 'cam', op: x.op, id: x.r0.toFixed(2) + '-' + x.r1.toFixed(2), r0: x.r0, r1: x.r1 };
    if (x.op === 'cam') { o.before = { camera: x.from }; o.after = { camera: x.to }; o.reason = clip ? clip.reason : undefined; o.who = clip && clip.speaker || (x.to !== 'wide' ? x.to : undefined); }
    out.push(o);
  }
  return out;
}

/* 訪談時間軸（timeline.json 的 clips）前後比對 → 機位 op：頁面重載前後各拿一份 D.clips。每個「最終」片段，用它的錄音機時間中點（src_s＋dur_s／2）去找排片前同一刻的機位，不同就一個 cam op。
   op：{ seq, src:'cam', op:'cam', id, clipId（最終片段 id）, t0／t1（最終時間軸秒）, r0／r1（錄音機秒）, before:{camera}, after:{camera}, reason, who }；依時間軸順序。
   blank（空白段）與沒有錄音機時間的片段略過；排片前沒有涵蓋那一刻（例如那段是新恢復的）＝不算機位改動（剪／恢復不在這裡演）。 */
function camOpsFromClips(before, after, opt) {
  opt = opt || {}; const B = (before || []).filter(c => c && isFinite(c.src_s) && c.dur_s > 0).map(c => ({ a: c.src_s, b: c.src_s + c.dur_s, cam: c.camera })).sort((p, q) => p.a - q.a), out = [];
  const find = r => { let lo = 0, hi = B.length - 1; while (lo <= hi) { const m = (lo + hi) >> 1; if (r < B[m].a) hi = m - 1; else if (r >= B[m].b) lo = m + 1; else return B[m]; } return null; };
  for (const c of after || []) {
    if (!c || c.camera === 'blank' || !isFinite(c.src_s) || !(c.dur_s > 0)) continue; const b = find(c.src_s + c.dur_s / 2); if (!b || b.cam === 'blank' || b.cam === c.camera) continue;
    out.push({ seq: out.length + 1, turn: opt.turn || null, src: 'cam', op: 'cam', id: 'c' + c.id, clipId: c.id, t0: c.tl_s, t1: c.tl_s + c.dur_s, r0: c.src_s, r1: c.src_s + c.dur_s, before: { camera: b.cam }, after: { camera: c.camera }, reason: c.reason, who: c.speaker || (c.camera !== 'wide' ? c.camera : undefined) });
  }
  return out.sort((p, q) => p.t0 - q.t0).map((o, i) => Object.assign(o, { seq: i + 1 }));
}

/* why：AI 自己的理由原樣顯示（截 24 字）；沒有就用字串表模板。t(key, args) 由呼叫端給（頁面＝LC.t；測試＝假字典） */
const WHY_MAX = 24;
const trunc = (s, n = WHY_MAX) => { const cs = Array.from(String(s == null ? '' : s).replace(/\s+/g, ' ').trim()); return cs.length > n ? cs.slice(0, n - 1).join('') + '…' : cs.join(''); };
const clipName = c => c ? (c.caption ? c.caption : c.source ? String(c.source).replace(/^.*[\\/]/, '') : String(c.id)) : '';
function whyParts(op, ctx) {   // → { key, args }（ctx.story＝套用後的故事，用來算第幾段）
  ctx = ctx || {}; const S = ctx.story || [], k = Math.max(1, S.findIndex(c => c.id === op.id) + 1), c = S.find(x => x.id === op.id) || (op.before && op.before.clip) || (op.after && op.after.clip);
  const name = trunc(clipName(c), 12);
  if (op.src === 'auto' && op.op === 'add' && c && c.score != null) return { key: 'aistage.why.auto', args: { score: c.score, note: trunc(c.note || '', 12) } };
  switch (op.op) {
    case 'add': return { key: 'aistage.why.add', args: { name } };
    case 'del': return { key: 'aistage.why.del', args: { name } };
    case 'move': return { key: 'aistage.why.move', args: { name, k } };
    case 'trim': { const aft = Object.assign({}, c, op.after); return { key: 'aistage.why.trim', args: { k, s: (Math.round((aft.out_s - aft.in_s) / ((aft.speed || 1)) * 10) / 10) } }; }
    case 'speed': return { key: 'aistage.why.speed', args: { k, x: (op.after && op.after.speed) || 1 } };
    case 'cam': { const r = op.reason; if (r === 'speaking' || r === 'override' && op.who) return { key: 'aistage.why.cam.speaker', args: { who: op.who || op.after.camera } };
      if (r === 'overlap' || r === 'silence' || r === 'no_closeup' || op.after.camera === 'wide') return { key: 'aistage.why.cam.wide', args: {} };
      return { key: 'aistage.why.cam.other', args: { cam: op.after && op.after.camera } }; }
    default: return null;
  }
}
function whyText(op, t, ctx) {
  if (op && op.why) return trunc(op.why);
  const p = whyParts(op, ctx); if (!p) return '';
  return trunc(typeof t === 'function' ? t(p.key, p.args) : p.key, WHY_MAX + 6);   // 模板句不截太短（≤30）；AI 原句才 24
}

/* ================= aianim（2026-12-03 作者：「像跑回歸測試那樣的真正操作」）：AI 回合的逐步操作腳本 =================
   stories＝[回合開始的故事, AI 每次存檔後的故事…, 最終故事]（主程序在每次工具呼叫後拍的快照；只有頭尾＝一段）。每一段 storyDiff 成 op，串起來：
   新加入的片段先「粗剪」落到軌道（入點往前、出點往後各留一點），同一段的片段都落完後，再一段段修剪到 AI 真正的長度（rough→trim），看起來像人先排再修。
   這只是畫法：applyOps(stories[0], 腳本) 一定深度等於最後一個故事（tests/test_ai_stage.js 驗）；粗剪多出來的長度從不寫檔。
   pace(ops, o)：每步時長（batchMs）——整段 1× 落在 o.min～o.max（預設 5～16 秒）；步數太多（每步會短於 120ms）就只演前面與最後幾步，中間直接到位（quick）。 */
const ROUGH = { pre: 0.6, post: 0.9, frac: 0.35 };
function animScript(stories, opt) {
  opt = opt || {}; const L = (stories || []).filter(x => x != null).map(normState); if (L.length < 2) return [];
  const out = []; let seq = 0;
  for (let i = 1; i < L.length; i++) {
    const ops = storyDiff(L[i - 1], L[i], { src: opt.src || 'ai', turn: opt.turn || null, why: opt.whys ? opt.whys[i - 1] : opt.why, from: opt.from === undefined ? 'bin' : opt.from });
    if (ops.length === 1 && ops[0].op === 'replace') { out.push(Object.assign(ops[0], { seq: ++seq, stage: i })); continue; }
    const trims = [];
    for (const o of ops) {
      if (o.op === 'add' && opt.rough !== false && o.after && o.after.clip) {
        const c = o.after.clip, a = Number(c.in_s), b = Number(c.out_s);
        if (isFinite(a) && isFinite(b) && b - a > 0.3) {
          const len = b - a, pre = Math.min(ROUGH.pre, a, len * ROUGH.frac), post = Math.min(ROUGH.post, len * ROUGH.frac), r = clone(c);
          r.in_s = Math.round((a - pre) * 1000) / 1000; r.out_s = Math.round((b + post) * 1000) / 1000;
          if (pre > 0.04 || post > 0.04) {
            out.push(Object.assign({}, o, { seq: ++seq, stage: i, rough: true, after: { index: o.after.index, clip: r } }));
            trims.push({ seq: 0, turn: o.turn, src: o.src, op: 'trim', id: o.id, stage: i, fine: true, why: o.why, before: { in_s: r.in_s, out_s: r.out_s }, after: { in_s: c.in_s, out_s: c.out_s }, gone: [] });
            continue;
          }
        }
      }
      out.push(Object.assign(o, { seq: ++seq, stage: i }));
    }
    for (const t of trims) out.push(Object.assign(t, { seq: ++seq }));
  }
  return out;
}
const PACE_BASE = { add: 650, del: 380, move: 520, trim: 480, speed: 420, trans: 450, mod: 320, card: 400, music: 500, replace: 600 };
function pace(ops, o) {
  o = o || {}; const min = o.min || 5000, max = o.max || 16000, floor = o.floor || 130, N = ops.length; if (!N) return { ops, total: 0, shown: 0 };
  const base = ops.map(x => PACE_BASE[x.op] || 400), sum = base.reduce((a, b) => a + b, 0);
  let k = Math.min(max, Math.max(min, sum)) / sum, quick = new Set();
  if (sum * k / N < floor) {   // 太多步：演前面一批＋最後 3 步，中間直接到位（每步至少 floor ms）
    const keep = Math.max(6, Math.floor(max / Math.max(floor, 300))), head = keep - 3;
    for (let i = head; i < N - 3; i++) quick.add(i);
    const shownSum = base.filter((_, i) => !quick.has(i)).reduce((a, b) => a + b, 0); k = Math.min(max, Math.max(min, shownSum)) / shownSum;
  }
  let total = 0; const res = ops.map((x, i) => { if (quick.has(i)) return Object.assign(x, { quick: true }); const ms = Math.round(base[i] * k); total += ms; return Object.assign(x, { batchMs: ms, maxMs: Math.max(800, ms + 50) }); });
  return { ops: res, total, shown: N - quick.size };
}
/* 回合快照串（主程序 AI.trail）→ 每一段的短片故事（同一份連續重複的去掉）；rel＝故事檔相對路徑候選 */
function trailStories(snaps) {
  const out = []; let last = null;
  for (const s of snaps || []) { if (!s || !s.files) continue; const raw = s.files['專案檔/story.json'] !== undefined ? s.files['專案檔/story.json'] : s.files['reel/story.json']; if (raw === undefined || raw === last) continue; const j = J(raw); if (!j) continue; last = raw; out.push(Array.isArray(j) ? { story: j } : j); }
  return out;
}

const API = { snapshot, diff, plan, toCmd, cutlistDiff, OVERLAY_JS, READ, storyDiff, applyOps, camOps, camOpsFromClips, whyText, whyParts, trunc, deq, animScript, pace, trailStories };
if (typeof module !== 'undefined' && module.exports) module.exports = API; else root.AIReplay = API;
})(typeof window !== 'undefined' ? window : globalThis);
