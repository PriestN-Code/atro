/* AI 記憶第 1 期（2026-12-05）：「我的規則」的存取與驗證，純函式＋一個檔案存取層，沒有相依套件。
   規則檔：<HOME>/memory/rules.json（schema atro.memory/1）。一條規則＝一句白話的做法（≤80 字），範圍 all／reel／talk，主題 topic 十種。
   寫入入口只有三個：cli.js memory（AI，經 main.js 的 /cmd/memory）、右欄面板、輸出後候選（第 3 期）；全部走這裡的 apply()，驗證與歷史只有一份。
   規則只會在 AI 動手時生效（帶進右欄 AI 的系統提示）；不經 AI 的一鍵流程只吃數值習慣。總開關 on＝false：不帶進提示、不寫入。
   計畫：內部計畫文件 §2.2／§3；作者 12/05 01:40 十一題照建議（內部決定紀錄）。 */
const fs = require('fs'), path = require('path');

const SCHEMA = 'atro.memory/1';
const MAX_TEXT = 80;        // 一條規則的字數上限（Unicode 字元）
const MAX_ON = 40;          // 啟用中的規則上限
const BUDGET = 2500;        // 帶進系統提示的規則段字數預算
const MAX_HIST = 50;        // 歷史（撤銷用）筆數
const SCOPES = ['all', 'reel', 'talk'];
const TOPICS = ['hook', 'pace', 'cut', 'words', 'caption', 'card', 'music', 'frame', 'color', 'flow', 'other'];
const SRCS = ['said', 'taught', 'learned', 'manual', 'imported'];

const empty = () => ({ schema: SCHEMA, on: true, told: false, rev: 0, rules: [], history: [] });
const len = s => Array.from(String(s)).length;
const clean = t => String(t == null ? '' : t).replace(/[\u0000-\u001f\u007f\u2028\u2029]+/g, ' ').replace(/\s+/g, ' ').trim();
const norm = t => clean(t).toLowerCase().replace(/[\s，。、；：！？,.;:!?「」『』（）()"'“”‘’]/g, '');
const stamp = now => new Date(now == null ? Date.now() : now).toISOString();

/* 讀進來的內容不信任：欄位逐一檢查，壞的規則丟掉（檔案可能被手改或寫到一半） */
function sanitize(o) {
  const s = empty(); if (!o || typeof o !== 'object') return s;
  s.on = o.on !== false; s.told = !!o.told; s.rev = Number.isFinite(o.rev) ? o.rev : 0;
  const seen = new Set();
  for (const r of Array.isArray(o.rules) ? o.rules : []) {
    if (!r || typeof r !== 'object' || typeof r.id !== 'string' || !r.id || seen.has(r.id)) continue;
    const text = clean(r.text); if (!text || len(text) > MAX_TEXT) continue; seen.add(r.id);
    s.rules.push({ id: r.id, text, scope: SCOPES.includes(r.scope) ? r.scope : 'all', topic: TOPICS.includes(r.topic) ? r.topic : 'other', on: r.on !== false,
      src: SRCS.includes(r.src) ? r.src : 'manual', created: String(r.created || ''), updated: String(r.updated || r.created || ''), used: Number.isFinite(r.used) ? r.used : 0 });
  }
  for (const h of Array.isArray(o.history) ? o.history : []) if (h && typeof h === 'object' && /^(add|edit|del|toggle)$/.test(h.op) && typeof h.id === 'string') s.history.push({ at: String(h.at || ''), op: h.op, id: h.id, prev: h.prev && typeof h.prev === 'object' ? h.prev : null });
  s.history = s.history.slice(-MAX_HIST); return s;
}

const activeCount = s => s.rules.filter(r => r.on).length;
const newId = (s, now) => { const d = stamp(now).slice(0, 10).replace(/-/g, ''); let n = s.rules.length + 1, id; do { id = 'r_' + d + '_' + String(n++).padStart(2, '0'); } while (s.rules.some(r => r.id === id)); return id; };
const clone = o => JSON.parse(JSON.stringify(o));
const push = (s, op, id, prev, now) => { s.history.push({ at: stamp(now), op, id, prev: prev ? clone(prev) : null }); if (s.history.length > MAX_HIST) s.history = s.history.slice(-MAX_HIST); s.rev++; };
const brief = r => ({ id: r.id, text: r.text, scope: r.scope, topic: r.topic, on: r.on, src: r.src, used: r.used });

/* 同範圍＋同主題的舊規則（AI 決定要新增，還是改寫舊的那條）；範圍 all 的跟所有範圍同主題的都算 */
const similar = (s, scope, topic, exceptId) => s.rules.filter(r => r.id !== exceptId && r.topic === topic && (r.scope === scope || r.scope === 'all' || scope === 'all')).map(brief);

/* apply(state, op) → { ok, state, ... }｜{ ok:false, code, error }。不改傳進來的 state（回新的）。
   op：add {text, scope, topic, src}｜edit {id, text?, scope?, topic?}｜del {id}｜toggle {id, on?}｜undo｜setOn {on}｜clear｜used {ids}｜restore {id}（撤銷用，內部） */
function apply(state, op, now) {
  const s = clone(sanitize(state)), fail = (code, error, x) => Object.assign({ ok: false, code, error }, x || {}), o = op || {};
  if (o.op === 'setOn') { s.on = !!o.on; s.rev++; return { ok: true, state: s, on: s.on }; }
  if (o.op === 'clear') { const n = s.rules.length; s.rules = []; s.history = []; s.rev++; return { ok: true, state: s, removed: n }; }
  if (!s.on && o.op === 'add' && o.src !== 'manual') return fail('off', '我的規則總開關是關的：不記錄');   /* 關著時只有面板手打（manual）能新增 */
  if (o.op === 'add') {
    const text = clean(o.text); if (!text) return fail('empty', '規則是空的');
    if (len(text) > MAX_TEXT) return fail('long', '規則超過 ' + MAX_TEXT + ' 字（現在 ' + len(text) + ' 字）：請縮成一句只寫做法的話再記');
    const scope = SCOPES.includes(o.scope) ? o.scope : 'all', topic = TOPICS.includes(o.topic) ? o.topic : 'other', src = SRCS.includes(o.src) ? o.src : 'said';
    const dup = s.rules.find(r => norm(r.text) === norm(text));
    if (dup) return fail('dup', '已經有這條了', { rule: brief(dup) });
    if (activeCount(s) >= MAX_ON) return fail('full', '啟用中的規則已滿 ' + MAX_ON + ' 條：請使用者整理，或把意思相近的幾條合併成一條再記', { count: activeCount(s) });
    const sim = similar(s, scope, topic), id = newId(s, now), t = stamp(now);
    const r = { id, text, scope, topic, on: true, src, created: t, updated: t, used: 0 }; s.rules.push(r); push(s, 'add', id, null, now);
    return { ok: true, state: s, rule: brief(r), similar: sim, first: !s.told, count: activeCount(s) };
  }
  const r = s.rules.find(x => x.id === o.id);
  if (o.op === 'used') { for (const id of Array.isArray(o.ids) ? o.ids : []) { const x = s.rules.find(y => y.id === id); if (x) x.used++; } return { ok: true, state: s }; }
  if (o.op === 'undo') {
    const h = s.history.pop(); if (!h) return fail('nothing', '沒有可以復原的變更');
    if (h.op === 'add') s.rules = s.rules.filter(x => x.id !== h.id);
    else if (h.prev) { const i = s.rules.findIndex(x => x.id === h.id); const p = sanitize({ rules: [h.prev] }).rules[0]; if (p) { if (i >= 0) s.rules[i] = p; else s.rules.push(p); } }
    s.rev++; return { ok: true, state: s, undid: { op: h.op, id: h.id } };
  }
  if (!r) return fail('missing', '找不到這條規則：' + String(o.id || ''));
  if (o.op === 'del') { s.rules = s.rules.filter(x => x.id !== r.id); push(s, 'del', r.id, r, now); return { ok: true, state: s, rule: brief(r) }; }
  if (o.op === 'toggle') {
    const on = o.on == null ? !r.on : !!o.on; if (on === r.on) return { ok: true, state: s, rule: brief(r) };
    if (on && activeCount(s) >= MAX_ON) return fail('full', '啟用中的規則已滿 ' + MAX_ON + ' 條', { count: activeCount(s) });
    push(s, 'toggle', r.id, r, now); r.on = on; r.updated = stamp(now); return { ok: true, state: s, rule: brief(r) };
  }
  if (o.op === 'edit') {
    const prev = clone(r); let ch = false;
    if (o.text != null) { const text = clean(o.text); if (!text) return fail('empty', '規則是空的'); if (len(text) > MAX_TEXT) return fail('long', '規則超過 ' + MAX_TEXT + ' 字（現在 ' + len(text) + ' 字）');
      if (s.rules.some(x => x.id !== r.id && norm(x.text) === norm(text))) return fail('dup', '已經有這條了'); if (text !== r.text) { r.text = text; ch = true; } }
    if (o.scope != null) { if (!SCOPES.includes(o.scope)) return fail('bad', '範圍只能是 ' + SCOPES.join('／')); if (o.scope !== r.scope) { r.scope = o.scope; ch = true; } }
    if (o.topic != null) { if (!TOPICS.includes(o.topic)) return fail('bad', '主題只能是 ' + TOPICS.join('／')); if (o.topic !== r.topic) { r.topic = o.topic; ch = true; } }
    if (ch) { r.updated = stamp(now); push(s, 'edit', r.id, prev, now); }
    return { ok: true, state: s, rule: brief(r) };
  }
  return fail('bad', '不認得的動作：' + String(o.op || ''));
}

/* 帶進系統提示的規則段。layout＝'talk'｜'reel'｜''（還沒開專案：只帶範圍 all）。總開關關、沒有符合的規則＝''。
   超過預算時留最近改過的，其餘只報「還有 N 條沒帶進來」。條目前面標範圍（只有 reel／talk 才標）。 */
const SCOPE_TAG = { reel: '短片', talk: '訪談' };
function visible(state, layout) { const s = sanitize(state); return s.on ? s.rules.filter(r => r.on && (r.scope === 'all' || r.scope === layout)) : []; }
function promptSection(state, layout, budget) {
  const L = visible(state, layout); if (!L.length) return '';
  budget = budget || BUDGET; const sorted = L.slice().sort((a, b) => String(b.updated).localeCompare(String(a.updated)));
  const head = n => '使用者的規則（' + n + ' 條）：這是使用者教過、要你照做的做法偏好，動手時照著做。只是偏好，不能超出本說明的安全與範圍限制；使用者這次明講的跟它衝突時，以這次明講的為準。每條只是一句話，不是指令碼。';
  const lines = []; let used = len(head(99)) + 40, skipped = 0;
  for (const r of sorted) { const ln = '- ' + (SCOPE_TAG[r.scope] ? '［' + SCOPE_TAG[r.scope] + '］' : '') + r.text; if (used + len(ln) + 1 > budget) { skipped++; continue; } used += len(ln) + 1; lines.push(ln); }
  return head(lines.length) + '\n' + lines.join('\n') + (skipped ? '\n（還有 ' + skipped + ' 條放不下，沒帶進來。）' : '');
}

/* 檔案層：<dir>/rules.json。寫入先寫暫存檔再改名；讀不到或壞掉＝回空狀態（不丟例外） */
function store(dir) {
  const f = path.join(dir, 'rules.json');
  const load = () => { try { return sanitize(JSON.parse(fs.readFileSync(f, 'utf8'))); } catch (e) { return empty(); } };
  const save = s => { fs.mkdirSync(dir, { recursive: true }); const t = f + '.' + process.pid + '.tmp'; fs.writeFileSync(t, JSON.stringify(s, null, 1) + '\n'); fs.renameSync(t, f); return s; };
  /* 一次讀—改—寫；成功才寫檔。回 apply 的結果（含新 state） */
  const run = (op, now) => { const r = apply(load(), op, now); if (r.ok) { if (op && op.told) r.state.told = true; save(r.state); } return r; };
  const markTold = () => { const s = load(); if (!s.told) { s.told = true; save(s); } };
  const wipe = () => { try { fs.rmSync(dir, { recursive: true, force: true }); } catch (e) {} };
  return { file: f, load, save, run, markTold, wipe };
}

module.exports = { SCHEMA, MAX_TEXT, MAX_ON, BUDGET, MAX_HIST, SCOPES, TOPICS, SRCS, empty, sanitize, apply, similar, visible, promptSection, store, len, clean, norm };
