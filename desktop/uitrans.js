/* uitrans.js —— AI 翻譯介面（aitrans，2026-12-02 作者）：用使用者自己登入的 Claude Code／Codex CLI，把介面語言檔翻成三語以外的語言。純 Node、不碰 Electron（測試 desktop/uitranstest.js）。
   原則：App 主導，AI 只回 JSON、不寫檔（claude -p 不開工具；codex exec 唯讀沙箱）；每批驗證通過的才收，翻不好的留空＝畫面回退英文。
   ① 來源＝英文（en.json），英文沒有的鍵用繁中（zh-TW.json）。每個鍵記來源雜湊（src），版本更新後只補「缺的／原文改過的」。
   ② 使用者語言檔＝<App 資料夾>/locales/<代碼>.json：{ v, lang, name（該語言自稱）, by, updated, src:{鍵:雜湊}, failed:[鍵…], strings:{鍵:譯文} }。安裝包裡的 locales 唯讀不寫。
   ③ 一批約 BATCH 鍵（另限字數）；驗證：鍵齊、{佔位符}、HTML 標籤、快捷鍵符號、換行數一致、長度合理。不合格的那幾個鍵重送一次，仍不合格＝留空。
   ④ 每批翻完立刻原子寫入（取消／當機不丟）；再按一次＝續翻（只翻還沒有的）。
   ⑤ 由右至左的語言（阿拉伯、希伯來…）目前不支援：畫面版面沒做 RTL。 */
'use strict';
const fs = require('fs'), path = require('path'), crypto = require('crypto');

const BUILTIN = ['zh-TW', 'en', 'ja'];
const RTL = ['ar', 'he', 'iw', 'fa', 'ur', 'yi', 'ps', 'sd', 'ug', 'dv', 'ckb'];
const BATCH = 250, BATCH_CHARS = 9000;
/* 常用語言（設定頁的選單；自稱名＝該語言自己的寫法）。不在清單的可以自己填代碼 */
const COMMON = [['ko', '한국어'], ['zh-CN', '简体中文'], ['es', 'Español'], ['fr', 'Français'], ['de', 'Deutsch'], ['it', 'Italiano'], ['pt-BR', 'Português (Brasil)'], ['pt', 'Português'], ['ru', 'Русский'], ['uk', 'Українська'], ['pl', 'Polski'], ['nl', 'Nederlands'], ['sv', 'Svenska'], ['tr', 'Türkçe'], ['vi', 'Tiếng Việt'], ['th', 'ไทย'], ['id', 'Bahasa Indonesia'], ['ms', 'Bahasa Melayu'], ['fil', 'Filipino'], ['hi', 'हिन्दी']];

const normCode = c => { c = String(c || '').trim().replace(/_/g, '-'); const m = /^([A-Za-z]{2,3})(?:-([A-Za-z0-9]{2,8}))?$/.exec(c); if (!m) return ''; const a = m[1].toLowerCase(), b = m[2] ? (m[2].length === 2 ? m[2].toUpperCase() : m[2].length === 4 ? m[2][0].toUpperCase() + m[2].slice(1).toLowerCase() : m[2]) : ''; return b ? a + '-' + b : a; };
/* 這個代碼能不能當使用者語言：格式對、不是內建三語（含 zh／zh-Hant 這類別名）、不是由右至左 */
function codeCheck(c) {
  const n = normCode(c); if (!n) return { ok: false, why: 'code' };
  const base = n.split('-')[0];
  if (BUILTIN.includes(n) || n === 'zh' || /^zh-(TW|Hant|HK|MO)$/i.test(n) || n === 'en' || base === 'en' || base === 'ja') return { ok: false, why: 'builtin', code: n };
  if (RTL.includes(base)) return { ok: false, why: 'rtl', code: n };
  return { ok: true, code: n };
}
const nameOf = c => { const x = COMMON.find(y => y[0] === c); return x ? x[1] : c; };

const hash = (from, text) => crypto.createHash('sha1').update(from + '\0' + text).digest('hex').slice(0, 12);
/* 來源表：{鍵: {t, from, h}}；鍵順序照 zh-TW（同一區的字排在一起，翻譯有語境） */
function source(zh, en) {
  const out = {};
  for (const k of Object.keys(zh || {})) {
    const e = en && typeof en[k] === 'string' && en[k] ? en[k] : null, z = zh[k];
    if (e == null && (typeof z !== 'string' || !z)) continue;
    const from = e != null ? 'en' : 'zh-TW', t = e != null ? e : z; out[k] = { t, from, h: hash(from, t) };
  }
  return out;
}

/* ---------- 使用者語言檔 ---------- */
const fileOf = (dir, code) => path.join(dir, code + '.json');
function empty(code, name) { return { v: 1, lang: code, name: name || nameOf(code), by: '', updated: '', src: {}, failed: [], strings: {} }; }
function readUser(dir, code) {
  try { const j = JSON.parse(fs.readFileSync(fileOf(dir, code), 'utf8')); if (!j || typeof j !== 'object' || !j.strings || typeof j.strings !== 'object') return null;
    return Object.assign(empty(code), j, { lang: code, src: j.src && typeof j.src === 'object' ? j.src : {}, failed: Array.isArray(j.failed) ? j.failed : [] }); } catch (e) { return null; }
}
function writeAtomic(f, s) { fs.mkdirSync(path.dirname(f), { recursive: true }); const t = f + '.tmp' + process.pid; fs.writeFileSync(t, s); fs.renameSync(t, f); }
function writeUser(dir, u) { u.updated = new Date().toISOString(); writeAtomic(fileOf(dir, u.lang), JSON.stringify(u, null, 1) + '\n'); }
function listUser(dir) {
  let fsn = []; try { fsn = fs.readdirSync(dir); } catch (e) { return []; }
  return fsn.filter(f => /\.json$/.test(f) && !/^_/.test(f)).map(f => f.slice(0, -5)).filter(c => codeCheck(c).ok && codeCheck(c).code === c).map(c => readUser(dir, c)).filter(Boolean);
}
/* 待翻譯：來源有、但使用者檔沒有譯文或記的雜湊跟現在的來源不同（原文改過） */
function todoKeys(src, u) { return Object.keys(src).filter(k => !(u && typeof u.strings[k] === 'string' && u.strings[k] && u.src[k] === src[k].h)); }
function stat(src, u) { const total = Object.keys(src).length, todo = todoKeys(src, u).length; return { code: u.lang, name: u.name, total, done: total - todo, pending: todo, failed: (u.failed || []).length, by: u.by || '', updated: u.updated || '' }; }

/* ---------- 驗證 ---------- */
const bag = a => a.slice().sort().join('\u0001');
const PH = s => (String(s).match(/\{\w+\}/g) || []);
const TAGS = s => (String(s).match(/<\/?[A-Za-z][\w-]*/g) || []).map(x => x.toLowerCase());
/* M5（2026-12-10）：標籤要「整段」跟原文逐一相同（含屬性），不能只比標籤名；標籤以外的文字不准多出 < > 與雙引號（會跳出屬性、拼出新標籤） */
const TAGFULL = s => (String(s).match(/<[^>]*>/g) || []);
const NOTAG = s => String(s).replace(/<[^>]*>/g, '');
const CNT = (s, ch) => String(s).split(ch).length - 1;
const KEYSYM = s => (String(s).match(/[⌘⇧⌥⌃↵⏎⌫⌦⎋⇥←→↑↓]/g) || []);
const COMBO = s => (String(s).match(/\b(?:Ctrl|Cmd|Shift|Alt|Option)(?:\s*[+＋]\s*(?:Ctrl|Cmd|Shift|Alt|Option|F\d{1,2}|[A-Za-z0-9]|Enter|Esc|Tab|Space|Delete|Backspace))+/g) || []).map(x => x.replace(/\s+/g, '').replace(/＋/g, '+'));
const NL = s => (String(s).match(/\n/g) || []).length;
/* 一條譯文合不合格：回 ''＝合格，否則回原因代碼 */
function checkOne(key, srcText, out) {
  if (typeof out !== 'string') return 'missing';
  const o = out.trim(); if (!o) return 'empty';
  if (o === key && srcText !== key) return 'key';
  if (bag(PH(srcText)) !== bag(PH(o))) return 'placeholder';
  if (bag(TAGS(srcText)) !== bag(TAGS(o))) return 'tag';
  if (bag(TAGFULL(srcText)) !== bag(TAGFULL(o))) return 'tag';
  { const a = NOTAG(srcText), c = NOTAG(o); for (const ch of ['<', '>', '"']) if (CNT(c, ch) > CNT(a, ch)) return 'html'; }
  if (bag(KEYSYM(srcText)) !== bag(KEYSYM(o))) return 'keysym';
  if (bag(COMBO(srcText)) !== bag(COMBO(o))) return 'shortcut';
  if (NL(srcText) !== NL(o)) return 'newline';
  const n = [...srcText].length, m = [...o].length;
  if (m > Math.max(40, n * 4)) return 'long';
  if (n >= 20 && m < n * 0.1) return 'short';
  return '';
}

/* ---------- 提示與 CLI 參數 ---------- */
const SYS_MARK = 'You translate the user interface';   // 假 CLI 靠這句認出「介面翻譯」
function sysPrompt(code, name, app) {
  return SYS_MARK + ' of ' + (app || 'Atro') + ', a desktop video editing app (multicam interview editing and short vertical videos / Reels), into ' + name + ' (language code ' + code + ').\n' +
    'The user message is a JSON object {"strings": {...}, "notes": {...}}. "strings" maps string IDs to source text (mostly English, a few in Traditional Chinese). The IDs hint where the text appears (menu.*, export.*, settings.*, reel.timeline.* …). "notes" (optional) gives context or length limits for some IDs.\n' +
    'Translate every value into natural, concise ' + name + ' user-interface text, consistent in terminology. Rules:\n' +
    '- Keep every {placeholder} exactly as written, e.g. {n}, {app}, {0}.\n- Keep HTML tags such as <b>…</b> and <br> unchanged.\n' +
    '- Keep keyboard shortcuts and key symbols unchanged (⌘ ⇧ ⌥ ⌃, arrows, Ctrl+Z, Shift+Enter, F1).\n- Keep the same number of line breaks (\\n).\n' +
    '- Keep product, app and format names as they are (' + (app || 'Atro') + ', Premiere Pro, Final Cut Pro, DaVinci Resolve, Claude, Codex, MP4, SRT, XML, FCPXML, LUFS…).\n- Buttons and labels stay short; do not add explanations or quotes.\n' +
    'Output only one JSON object with exactly the same IDs as "strings" and the translations as values. No markdown, no other text.';
}
function promptOf(items, notes) {
  const strings = {}, nt = {};
  for (const k of items) { strings[k.k] = k.t; if (notes && typeof notes[k.k] === 'string') nt[k.k] = notes[k.k]; }
  return JSON.stringify(Object.keys(nt).length ? { strings, notes: nt } : { strings });
}
const MODEL = 'claude-sonnet-5-5';
function claudeArgs(sys, model, safe) { return ['-p', '--output-format', 'json', '--model', model || MODEL, '--tools', '', '--strict-mcp-config', '--no-session-persistence', '--system-prompt', sys].concat(safe ? ['--safe-mode'] : []); }
function codexArgs() { return ['exec', '--json', '--skip-git-repo-check', '--ignore-user-config', '-c', 'sandbox_mode="read-only"', '-c', 'approval_policy="never"', '-']; }
/* CLI 輸出 → 物件：claude＝{result:"…"}；codex＝JSONL，取最後一則 agent_message；再從文字裡抓第一個 {…} */
function parseOut(out, cli) {
  let r = String(out || '');
  if (cli === 'codex') { let last = ''; for (const line of r.split('\n')) { let j; try { j = JSON.parse(line); } catch (e) { continue; } const it = j && j.item; if (j.type === 'item.completed' && it && it.type === 'agent_message' && typeof it.text === 'string') last = it.text; } r = last; }
  else { try { const j = JSON.parse(r); if (j && typeof j.result === 'string') r = j.result; } catch (e) {} }
  r = r.replace(/^\s*```(?:json)?\s*/i, '').replace(/\s*```\s*$/, '');
  const a = r.indexOf('{'), b = r.lastIndexOf('}'); if (a < 0 || b <= a) return null;
  try { const o = JSON.parse(r.slice(a, b + 1)); if (o && typeof o === 'object' && o.strings && typeof o.strings === 'object' && !Array.isArray(o.strings)) return o.strings; return o && typeof o === 'object' && !Array.isArray(o) ? o : null; } catch (e) { return null; }
}

/* 切批：照順序，每批 ≤ BATCH 鍵、來源字數 ≤ BATCH_CHARS */
function batches(items, n, chars) {
  n = n || BATCH; chars = chars || BATCH_CHARS; const out = []; let cur = [], c = 0;
  for (const it of items) { const l = it.t.length + it.k.length + 8; if (cur.length && (cur.length >= n || c + l > chars)) { out.push(cur); cur = []; c = 0; } cur.push(it); c += l; }
  if (cur.length) out.push(cur); return out;
}

/* 叫一次 CLI：opt＝{ exe:[file, 前置參數], cli, sys, model, env, cwd, timeoutMs, spawn, onChild } → { code, out, er } */
function callOnce(opt, input, safe) {
  const sp = opt.spawn || require('child_process').spawn;
  const args = opt.exe[1].concat(opt.cli === 'codex' ? codexArgs() : claudeArgs(opt.sys, opt.model, safe));
  const stdin = opt.cli === 'codex' ? opt.sys + '\n\n' + input : input;
  return new Promise(res => {
    let out = '', er = '', p, done = false; const end = r => { if (done) return; done = true; clearTimeout(t); if (opt.onChild) opt.onChild(null); res(r); };
    try { p = sp(opt.exe[0], args, { cwd: opt.cwd, env: opt.env, windowsHide: true }); } catch (e) { return res({ code: -1, out, er: String(e) }); }
    if (opt.onChild) opt.onChild(p);
    const t = setTimeout(() => { er += '\n(timeout)'; try { p.kill(); } catch (e) {} }, opt.timeoutMs || 300000);
    p.stdout.on('data', d => { out += d; }); p.stderr.on('data', d => { er += d; }); p.on('error', e => { er += String(e); end({ code: -1, out, er }); }); p.stdin.on('error', () => {}); p.stdin.end(stdin);
    p.on('close', code => end({ code, out, er }));
  });
}
async function call(opt, input, job) {
  const r = await callOnce(opt, input, opt.cli !== 'codex');
  if (opt.cli !== 'codex' && r.code !== 0 && !(job && job.cancelled) && /safe-mode|unknown option/i.test(r.er)) return callOnce(opt, input, false);   // 舊版 CLI 沒有 --safe-mode
  return r;
}

/* ---------- 翻譯工作 ----------
   job＝{ code, name, state:'run'|'done'|'cancel'|'err', total, done, ok, failed, batch, batches, cancelled, msg, ch }（呼叫端建、會被更新，給進度條讀）
   opt＝{ dir（使用者語言檔資料夾）, zh, en, notes, exe, cli, app, model, env, cwd, spawn, timeoutMs, log, onSave(u), onChild(ch), batch, batchChars } */
async function run(job, opt) {
  const log = opt.log || (() => {});
  const src = source(opt.zh, opt.en);
  const u = readUser(opt.dir, job.code) || empty(job.code, job.name);
  if (job.name) u.name = job.name;
  u.by = opt.cli || 'claude';
  for (const k of Object.keys(u.strings)) if (!src[k]) { delete u.strings[k]; delete u.src[k]; }   // 新版刪掉的鍵
  const todo = todoKeys(src, u);
  job.total = Object.keys(src).length; job.done = job.total - todo.length; job.ok = 0; job.failed = 0;
  const failed = new Set((u.failed || []).filter(k => src[k] && todo.includes(k)));
  const B = batches(todo.map(k => ({ k, t: src[k].t })), opt.batch, opt.batchChars); job.batches = B.length; job.batch = 0;
  const sys = sysPrompt(job.code, u.name, opt.app), copt = Object.assign({}, opt, { sys, onChild: ch => { job.ch = ch; if (opt.onChild) opt.onChild(ch); } });
  let hardFail = 0;
  try {
    if (!todo.length) { writeUser(opt.dir, Object.assign(u, { failed: [] })); if (opt.onSave) opt.onSave(u); }
    for (const items of B) {
      if (job.cancelled) break;
      job.batch++; let left = items; const got = {}; let codeOk = false, lastEr = '';
      for (let k = 0; k < 2 && left.length && !job.cancelled; k++) {                  // 第 2 次只重送這批不合格的
        const r = await call(copt, promptOf(left, opt.notes), job); if (job.cancelled) break;
        const o = r.code === 0 ? parseOut(r.out, opt.cli) : null; if (r.code === 0) codeOk = true; else lastEr = String(r.er || '').trim().slice(-300);
        const why = {};
        for (const it of left) { const v = o ? o[it.k] : undefined, w = checkOne(it.k, it.t, v); if (!w) got[it.k] = String(v).trim(); else why[it.k] = w; }
        log('uitrans', job.code, 'batch', job.batch + '/' + job.batches, 'try', k, 'code', r.code, 'ok', left.length - Object.keys(why).length + '/' + left.length, Object.keys(why).length ? JSON.stringify(Object.entries(why).slice(0, 5)) : '', String(r.er || '').slice(0, 120));
        left = left.filter(it => !got[it.k]);
      }
      if (job.cancelled && !Object.keys(got).length) break;
      for (const it of items) { if (got[it.k]) { u.strings[it.k] = got[it.k]; u.src[it.k] = src[it.k].h; failed.delete(it.k); } else if (!job.cancelled) { delete u.strings[it.k]; delete u.src[it.k]; failed.add(it.k); } }
      u.failed = [...failed]; writeUser(opt.dir, u); if (opt.onSave) opt.onSave(u);   // 每批立刻寫（取消／當機不丟）
      const n = Object.keys(got).length; job.done += n; job.ok += n; if (!job.cancelled) job.failed += items.length - n;
      hardFail = codeOk ? 0 : hardFail + 1;
      if (hardFail >= 2) { job.state = 'err'; job.msg = lastEr || 'cli'; break; }   // 連兩批 CLI 都失敗（沒登入、過期、斷網）＝停，不要一路白叫
    }
    if (job.state !== 'err') job.state = job.cancelled ? 'cancel' : 'done';
  } catch (e) { job.state = 'err'; job.msg = String(e && e.message || e); log('uitrans err', job.msg); }
  job.ch = null; return job;
}

/* ---------- 匯出／匯入（分享語言檔） ---------- */
function exportTo(dir, code, file) { const u = readUser(dir, code); if (!u) return { error: 'missing' }; writeAtomic(file, JSON.stringify(u, null, 1) + '\n'); return { ok: true, file, n: Object.keys(u.strings).length }; }
/* 匯入：檢查代碼、只收 zh-TW 有的鍵、每條照同一套驗證（對它記的來源；來源雜湊對不上的照收，但算待翻譯） */
function importFrom(dir, file, zh, en) {
  let j; try { j = JSON.parse(fs.readFileSync(file, 'utf8')); } catch (e) { return { error: 'read' }; }
  if (!j || typeof j !== 'object' || !j.strings || typeof j.strings !== 'object') return { error: 'format' };
  const cc = codeCheck(j.lang || path.basename(file).replace(/\.json$/i, '')); if (!cc.ok) return { error: cc.why, code: cc.code || '' };
  const src = source(zh, en), u = readUser(dir, cc.code) || empty(cc.code, j.name);
  if (typeof j.name === 'string' && j.name.trim()) u.name = j.name.trim().slice(0, 40);
  let n = 0, bad = 0;
  for (const [k, v] of Object.entries(j.strings)) {
    if (!src[k]) continue;
    if (checkOne(k, src[k].t, v)) { bad++; continue; }
    u.strings[k] = String(v).trim(); u.src[k] = j.src && j.src[k] === src[k].h ? src[k].h : ''; n++;
  }
  u.failed = (u.failed || []).filter(k => !u.strings[k]); u.by = u.by || 'import';
  writeUser(dir, u); return { ok: true, code: cc.code, name: u.name, n, bad, pending: todoKeys(src, u).length };
}

module.exports = { BUILTIN, RTL, COMMON, BATCH, BATCH_CHARS, MODEL, SYS_MARK, normCode, codeCheck, nameOf, hash, source, readUser, writeUser, listUser, todoKeys, stat, checkOne, sysPrompt, promptOf, claudeArgs, codexArgs, parseOut, batches, run, exportTo, importFrom, empty };
