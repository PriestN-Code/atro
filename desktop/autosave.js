'use strict';
// 原子存檔＋滾動自動存檔＋當機復原日誌（2026-11-06）。專案資料夾內：.autosave/<yyyymmdd_HHMMSS>/（最多 10 份、60 秒節流）、.journal.json（編輯後約 1 秒寫）。
// 手動版本（2026-11-08 Ctrl+S）：.autosave/<yyyymmdd_HHMMSS>_m/，不受節流、自動輪替不刪，另外最多 20 份（超過刪最舊的手動版）。標記放在資料夾名：列清單只掃一層目錄就分得出來，複製／還原的檔案內容跟自動版完全一樣。
const fs = require('fs'), path = require('path');

const EDIT_CMDS = new Set(['manual_cut', 'manual_keep', 'tl_edit', 'tl_undo_clip', 'cam_override', 'reel_edit', 'tx_edit', 'cam_color', 'proof_apply', 'media_append']);   // proof1：外包校對整批套用（改逐字稿）   // intcol：機位調色（比構圖容易調壞，進自動存檔）
const KEEP = 10, KEEP_MANUAL = 20, THROTTLE_MS = 60000, JOURNAL_MS = 1000, STAMP_RE = /^\d{8}_\d{6}$/, MANUAL_RE = /^\d{8}_\d{6}_m$/, ANY_RE = /^\d{8}_\d{6}(_m)?$/;

const nap = ms => { try { Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms); } catch (e) { const t = Date.now() + ms; while (Date.now() < t) { /* 沒有 SharedArrayBuffer 的環境才會走到這 */ } } };
let tmpSeq = 0;
const tmpName = f => f + '.' + process.pid + '.' + (++tmpSeq) + '.tmp';   // 每個行程、每次寫各一個暫存檔名：兩個行程（App、MCP、Python 步驟）同時寫同一個檔不會互相踩到
/* 換檔被擋時每次等多久（毫秒），全部約 1.5 秒。先密集短試、再拉長：Windows 實機量過（2026-12-23）——有人正好在讀／在換同一個檔時 rename 會 EPERM，
   那種一瞬間就過了，多試幾次比等久有用（以前 6 次、每次等 0.1～0.5 秒：兩個行程搶寫又有人一直在讀時會整個放棄）；防毒掃描、雲端同步上傳握比較久，靠後面幾次長的等 */
const SWAP_WAITS = [2, 5, 10, 20, 40, 80, 150, 250, 400, 500];
function swapIn(tmp, f) {                              // 把寫好的暫存檔換進去。Windows 上目標正被防毒／雲端同步／別的程式開著會 EPERM／EBUSY：等一下再試，還不行才丟出去；暫存檔一律收掉
  for (let i = 0; ; i++) {
    try { fs.renameSync(tmp, f); return; }
    catch (e) { if (i >= SWAP_WAITS.length || !/EPERM|EBUSY|EACCES/.test(String(e.code))) { try { fs.unlinkSync(tmp); } catch (e2) {} throw e; } nap(SWAP_WAITS[i]); }
  }
}
function writeTmp(f, data) {                           // 寫同目錄暫存檔＋fsync，回暫存檔名
  const tmp = tmpName(f); fs.mkdirSync(path.dirname(f), { recursive: true });
  try { const fd = fs.openSync(tmp, 'w'); try { fs.writeFileSync(fd, data); fs.fsyncSync(fd); } finally { fs.closeSync(fd); } }
  catch (e) { try { fs.unlinkSync(tmp); } catch (e2) {} throw e; }   // 磁碟滿、不能寫：不留半個暫存檔
  return tmp;
}
function writeAtomic(f, data) { swapIn(writeTmp(f, data), f); }   // 寫同目錄暫存檔 → fsync → rename：寫到一半當機／斷電／磁碟滿，原本的檔還在
function text(buf) {                                   // 檔案內容 → 文字。記事本／PowerShell 5.1（App 內的 AI 用它改檔）存出來的常帶 BOM 或整份 UTF-16：照 BOM 解，不讓專案因此讀不到
  if (buf.length >= 3 && buf[0] === 0xEF && buf[1] === 0xBB && buf[2] === 0xBF) return buf.toString('utf8', 3);
  if (buf.length >= 2 && buf[0] === 0xFF && buf[1] === 0xFE) return buf.toString('utf16le', 2);
  if (buf.length >= 2 && buf[0] === 0xFE && buf[1] === 0xFF) { const b = Buffer.from(buf.subarray(2)); if (b.length % 2) return '\uFFFD'; b.swap16(); return b.toString('utf16le'); }
  return buf.toString('utf8');
}
function readJson(f) { try { return JSON.parse(text(fs.readFileSync(f))); } catch (e) { return null; } }   // 讀不到／壞掉都回 null（要分辨用 probe）

/* proj89 #7：短片專案資料夾分類（跟 core/common.py rpath／reel_new 同一份對照）。新專案：專案檔／錄音／生成／暫存；舊專案 <專案>/reel/… 照舊讀寫、不自動搬。 */
const REEL_DIRS = { cfg: '專案檔', rec: '錄音', gen: '生成', gen_cards: '字卡', tmp: '暫存' }, REEL_CFG = ['story.json', 'settings.json', 'cards.json', 'music.json', 'voice.json', 'layers.json'];
const reelParts = rel => rel.join('/').replace(/\\/g, '/').split('/').filter(Boolean);
function reelNew(proj, ...rel) { const p = reelParts(rel); if (!p.length) return path.join(proj, REEL_DIRS.tmp); const h = p[0], rest = p.slice(1);
  if (REEL_CFG.includes(h)) return path.join(proj, REEL_DIRS.cfg, h, ...rest); if (h === 'voice') return path.join(proj, REEL_DIRS.rec, ...rest); if (h === '_cards') return path.join(proj, REEL_DIRS.gen, REEL_DIRS.gen_cards, ...rest); return path.join(proj, REEL_DIRS.tmp, h, ...rest); }
function rp(proj, ...rel) { const n = reelNew(proj, ...rel); if (fs.existsSync(n)) return n; const o = path.join(proj, 'reel', ...reelParts(rel)); return fs.existsSync(o) ? o : n; }   /* 新位置有＝新；舊位置有＝舊；都沒有＝新（新檔一律寫新結構） */

function listDir(d) { try { return fs.readdirSync(d); } catch (e) { return []; } }
function stateFiles(proj) {                            // 編輯狀態檔（以實際存在者為準），回傳相對路徑（/ 分隔）
  const out = [], has = r => { try { return fs.statSync(path.join(proj, r)).isFile(); } catch (e) { return false; } };
  const add = r => { if (has(r) && !out.includes(r)) out.push(r); };
  add('project.json'); add('logic.json'); add('reel/story.json'); add('專案檔/story.json');
  for (const f of listDir(path.join(proj, 'talk'))) if (/^(manual_cuts.*|cutlist_manual(\.before_edit)?|timeline_edits_manual.*|transcript_edits.*|transcript_[^/]*|asr_sig|cuts_shift)\.json$/.test(f) && !/\.tmp$/.test(f)) add('talk/' + f);
  for (const f of listDir(path.join(proj, 'speaker_switch'))) if (/^(timeline_edits|cutlist_final(\.before_edit)?|marker_state)\.json$/.test(f)) add('speaker_switch/' + f);
  return out;
}
const pad = n => String(n).padStart(2, '0');
const stampOf = d => d.getFullYear() + pad(d.getMonth() + 1) + pad(d.getDate()) + '_' + pad(d.getHours()) + pad(d.getMinutes()) + pad(d.getSeconds());
const labelOf = s => s.slice(0, 4) + '-' + s.slice(4, 6) + '-' + s.slice(6, 8) + ' ' + s.slice(9, 11) + ':' + s.slice(11, 13) + ':' + s.slice(13, 15);

const st = new Map();                                  // proj → { last, trail, jt, mt }
const S = p => { let x = st.get(p); if (!x) { x = { last: 0, trail: null, jt: null, mt: {} }; st.set(p, x); } return x; };

function snapshot(proj, force, manual) {               // 複製狀態檔到 .autosave/<stamp>/（manual＝<stamp>_m/）；回傳資料夾名或 null
  const files = stateFiles(proj); if (!files.length) return null;
  const sfx = manual ? '_m' : '', root = path.join(proj, '.autosave'); let stamp = stampOf(new Date()) + sfx; let dst = path.join(root, stamp);
  if (manual) {                                        // 手動版名稱要比現有手動版都新（同一秒連按會往後推一秒；不然輪替會把剛存的當成最舊刪掉）
    const last = listDir(root).filter(n => MANUAL_RE.test(n)).sort().pop();
    if (last && last >= stamp) { const p = last.slice(0, 15); const t = new Date(+p.slice(0, 4), +p.slice(4, 6) - 1, +p.slice(6, 8), +p.slice(9, 11), +p.slice(11, 13), +p.slice(13, 15) + 1); stamp = stampOf(t) + sfx; dst = path.join(root, stamp); }
  }
  if (fs.existsSync(dst)) { if (!force) return null; for (let i = 1; fs.existsSync(dst) && i < 60; i++) { stamp = stampOf(new Date(Date.now() + i * 1000)) + sfx; dst = path.join(root, stamp); } }
  const tmp = dst + '.wip';
  try {
    for (const r of files) { const to = path.join(tmp, r); fs.mkdirSync(path.dirname(to), { recursive: true }); fs.copyFileSync(path.join(proj, r), to); }
    fs.renameSync(tmp, dst);
  } catch (e) { try { fs.rmSync(tmp, { recursive: true, force: true }); } catch (e2) {} return null; }
  prune(proj); if (!manual) S(proj).last = Date.now(); return stamp;
}
function manual(proj) {                               // Ctrl+S：建一份手動版本 → { ok, stamp, label, mt }（mt＝各狀態檔現在的 mtime）
  if (!proj) return { error: '沒有開啟專案' };
  if (!stateFiles(proj).length) return { error: '專案裡沒有可存的編輯檔' };
  const stamp = snapshot(proj, true, true); if (!stamp) return { error: '寫入 .autosave 失敗（磁碟滿或資料夾被鎖住？）' };
  const mt = {}; for (const r of stateFiles(proj)) { try { mt[r] = Math.round(fs.statSync(path.join(proj, r)).mtimeMs); } catch (e) {} }
  return { ok: true, stamp, label: labelOf(stamp), manual: true, mt };
}
function prune(proj) {                                 // 只刪 .autosave 底下自己命名格式的資料夾（及殘留 .wip）
  const root = path.join(proj, '.autosave'); const names = listDir(root);
  for (const n of names) if (/^\d{8}_\d{6}(_m)?\.wip$/.test(n)) { try { fs.rmSync(path.join(root, n), { recursive: true, force: true }); } catch (e) {} }
  const ds = names.filter(n => STAMP_RE.test(n)).sort(), ms = names.filter(n => MANUAL_RE.test(n)).sort();   // 自動版、手動版各自輪替
  for (const n of ds.slice(0, Math.max(0, ds.length - KEEP)).concat(ms.slice(0, Math.max(0, ms.length - KEEP_MANUAL)))) { const p = path.join(root, n); if (path.dirname(path.resolve(p)) === path.resolve(root)) { try { fs.rmSync(p, { recursive: true, force: true }); } catch (e) {} } }
}
function list(proj) {
  const root = path.join(proj, '.autosave'); const out = [];
  for (const n of listDir(root).filter(n => ANY_RE.test(n)).sort((a, b) => a.slice(0, 15) === b.slice(0, 15) ? (a < b ? -1 : 1) : (a.slice(0, 15) < b.slice(0, 15) ? -1 : 1)).reverse()) {   // 新→舊（同一秒：手動版排前）
    let size = 0, cnt = 0; const walk = d => { for (const f of listDir(d)) { const p = path.join(d, f); let s; try { s = fs.statSync(p); } catch (e) { continue; } if (s.isDirectory()) walk(p); else { size += s.size; cnt++; } } };
    walk(path.join(root, n)); out.push({ stamp: n, label: labelOf(n), size, files: cnt, manual: MANUAL_RE.test(n) });
  }
  return out;
}
function restore(proj, stamp) {                        // 先把現狀再存一份，再把該版檔案複製回原位
  if (!ANY_RE.test(String(stamp))) return { error: '版本名稱不對' };
  const src = path.join(proj, '.autosave', stamp); if (!fs.existsSync(src)) return { error: '找不到這份自動存檔' };
  const backup = snapshot(proj, true); let n = 0; const rels = [];
  const walk = (d, rel) => { for (const f of listDir(d)) { const p = path.join(d, f); const r = rel ? rel + '/' + f : f; let s; try { s = fs.statSync(p); } catch (e) { continue; } if (s.isDirectory()) walk(p, r); else rels.push(r); } };
  walk(src, '');
  const org = d => { const j = readJson(path.join(d, 'talk', 'cuts_shift.json')); return (Array.isArray(j) ? j : []).reduce((n, x) => n + (Number(x && x.origin) || 0), 0); }, od = org(proj) - org(src);   /* 這版跟現在差了幾秒的時間軸原點 */
  const cf = path.join(proj, 'speaker_switch', 'cutlist.json'), cl = Math.abs(od) > 1e-4 ? readJson(cf) : null, g = v => (typeof v === 'number' ? Math.round((v - od) * 10000) / 10000 : v);
  if (cl && Array.isArray(cl.clips)) {                 // upchk：自動切機位的清單不在備份裡，原點移過就跟著移回去（移的欄位同 common.py move_origin），不然整條機位跟畫面錯開
    if (cl.start_s != null) cl.start_s = g(cl.start_s);
    for (const c of cl.clips.concat(cl.audio_pieces || [])) if (typeof c.src_s === 'number') c.src_s = g(c.src_s);
    for (const k of ['cuts_applied', 'keeps_applied']) if (Array.isArray(cl[k])) cl[k] = cl[k].map(x => x.map(g));
    mvCuts(cl.own_ov, g); writeAtomic(cf, JSON.stringify(cl, null, 1));
  }
  try { fs.rmSync(path.join(proj, 'talk', 'move_pending.json'), { force: true }); } catch (e) {}      // 影音對齊移到一半中斷的紀錄（common.py move_commit）：換回來的就是要的，下次對齊不要再拿中斷前的蓋掉
  const seam = cutsLog(proj).some(x => x.seam && Number(x.t) * 1000 > stampMs(stamp));      // 這版之後續錄接縫換過位置：接好的聲音檔、切機位的清單已經是新的，換回來的剪口與偏移是舊的
  if (stampMs(stamp) < Math.max(txSince(proj), cutsSince(proj))) for (const r of SHIFT_FILES) if (!rels.includes(r)) { try { fs.rmSync(path.join(proj, r), { force: true }); } catch (e) {} }   /* 這版存的時候還沒有這兩個紀錄、之後時間平移過：整組回到平移前，紀錄留著會把已經是舊位置的檔再移一次（現狀那份剛備份過） */
  for (const r of rels) { const to = path.join(proj, r); fs.mkdirSync(path.dirname(to), { recursive: true }); const tmp = tmpName(to); try { fs.copyFileSync(path.join(src, r), tmp); } catch (e) { try { fs.unlinkSync(tmp); } catch (e2) {} throw e; } swapIn(tmp, to); n++; }
  if (seam) { const lp = path.join(proj, 'logic.json'), lg = readJson(lp) || {}; if (!['rescan', 'setup', 'sync'].includes(lg.stale_from)) { lg.stale_from = 'sync'; writeAtomic(lp, JSON.stringify(lg, null, 1)); } }   /* 從影音對齊重做：剪口會照備份的接縫移一次 */
  return { ok: true, restored: n, stamp, backup };
}

function writeJournal(proj, op, args) {
  const x = S(proj), now = Date.now(), files = {};
  for (const r of stateFiles(proj)) {
    let m; try { m = fs.statSync(path.join(proj, r)).mtimeMs; } catch (e) { continue; }
    if (x.mt[r] == null ? now - m < 20000 : m !== x.mt[r]) files[r] = Math.round(m);   // 只列這次編輯動到的檔
    x.mt[r] = m;
  }
  const sum = {}; for (const k of Object.keys(args || {}).slice(0, 8)) { const v = args[k]; sum[k] = typeof v === 'string' ? v.slice(0, 40) : (typeof v === 'number' || typeof v === 'boolean' ? v : typeof v); }
  try { writeAtomic(path.join(proj, '.journal.json'), JSON.stringify({ ts: now, op, args: sum, files }, null, 1)); } catch (e) {}
}
const TMP_RE = /\.json(\.\d+)*\.tmp$/, TMP_LIVE_MS = 60000;   // <檔>.json.tmp（舊版）、<檔>.json.<行程>.<序>.tmp（App）、<檔>.json.<行程>.<執行緒>.json.tmp（Python）
function check(proj) {                                 // 開專案時：.tmp 殘留，或日誌 ts 比最新列檔 mtime 晚超過 2 秒＝上次可能寫到一半 → 清 .tmp，回傳 true
  const jf = path.join(proj, '.journal.json'); let j = null; try { j = JSON.parse(fs.readFileSync(jf, 'utf8')); } catch (e) {}
  let bad = false;
  const dirs = ['', 'talk', 'speaker_switch', 'reel', REEL_DIRS.cfg];
  for (const d of dirs) for (const f of listDir(path.join(proj, d))) {
    if (!TMP_RE.test(f)) continue;
    const p = path.join(proj, d, f); try { const s = fs.statSync(p); if (s.isFile() && Date.now() - s.mtimeMs > TMP_LIVE_MS) { fs.unlinkSync(p); bad = true; } } catch (e) {}   /* 一分鐘內的暫存檔＝可能有人正在寫（還在跑的分析步驟、另一個行程）：不刪、不算殘留 */
  }
  if (j && !j.recovered_at && j.files && typeof j.ts === 'number') {
    let newest = 0, any = false;
    for (const r of Object.keys(j.files)) { try { newest = Math.max(newest, fs.statSync(path.join(proj, r)).mtimeMs); any = true; } catch (e) {} }
    if (any && j.ts - newest > 2000) bad = true;
    if (bad) { j.recovered_at = Date.now(); try { writeAtomic(jf, JSON.stringify(j, null, 1)); } catch (e) {} }
  }
  return bad;
}
function ok(r) { return !!r && typeof r === 'object' && !r.error && r.ok !== false; }
function after(proj, cmd, a, r) {                      // 編輯類指令成功後：自動存檔（60 秒節流，節流內補一份尾端）＋ 1 秒後寫日誌
  if (!proj || !EDIT_CMDS.has(cmd) || !ok(r)) return;
  if (cmd === 'tl_edit' && a && a.list) return;
  const x = S(proj), now = Date.now();
  if (now - x.last >= THROTTLE_MS) snapshot(proj, false);
  else if (!x.trail) { x.trail = setTimeout(() => { x.trail = null; try { snapshot(proj, false); } catch (e) {} }, THROTTLE_MS - (now - x.last) + 50); if (x.trail.unref) x.trail.unref(); }
  clearTimeout(x.jt); x.jt = setTimeout(() => { x.jt = null; try { writeJournal(proj, cmd, a); } catch (e) {} }, JOURNAL_MS); if (x.jt.unref) x.jt.unref();
}

/* ---------- 壞檔自救（2026-12-23，-77 再檢查；同一套規則在 core/common.py heal_json） ----------
   專案裡的狀態檔讀不出來（寫到一半斷電、磁碟滿、被別的程式改壞）時，開專案不能卡住、也不能默默拿空的內容繼續：
   換回 .autosave 裡最新一份讀得懂的同一個檔（project.json 另看 project.json.bak*）；壞檔另存 <檔>.broken_<時間>；
   沒有備份＝把壞檔移開、當成沒有這個檔（project.json 例外：留在原位，回報 fatal——沒有它專案開不了）。
   project.json／logic.json 換過或沒了、或 run_state.json 自己壞了＝run_state.json 移開：已完成的步驟是照壞掉前的內容算的，分析要重新跑。 */
const OBJ_FILES = new Set(['project.json', 'logic.json', 'run_state.json']);   // 最外層一定是物件：null、清單、字串＝被改壞了
function probe(f) {                                    // { state: 'ok'|'missing'|'bad'|'locked', j?, raw? }
  let raw; try { raw = fs.readFileSync(f); } catch (e) { return { state: e.code === 'ENOENT' || e.code === 'ENOTDIR' ? 'missing' : 'locked', err: e }; }
  try { const j = JSON.parse(text(raw)); if (OBJ_FILES.has(path.basename(f)) && (!j || typeof j !== 'object' || Array.isArray(j))) return { state: 'bad', raw }; return { state: 'ok', j, raw }; }
  catch (e) { return { state: 'bad', raw }; }
}
const stampMs = n => new Date(+n.slice(0, 4), +n.slice(4, 6) - 1, +n.slice(6, 8), +n.slice(9, 11), +n.slice(11, 13), +n.slice(13, 15)).getTime();
function bakCopies(proj, rel) {                        // 可以換回的複本，新到舊：[{ t, label, file }]
  const out = [], root = path.join(proj, '.autosave');
  for (const n of listDir(root)) if (ANY_RE.test(n)) out.push({ t: stampMs(n), label: labelOf(n).slice(0, 16), file: path.join(root, n, rel) });
  if (rel === 'project.json') for (const n of listDir(proj)) if (n.startsWith('project.json.bak')) { try { const t = fs.statSync(path.join(proj, n)).mtimeMs; out.push({ t, label: labelOf(stampOf(new Date(t))).slice(0, 16), file: path.join(proj, n) }); } catch (e) {} }
  return out.sort((a, b) => b.t - a.t);
}
/* 逐字稿最後一次「時間平移／整支重聽／接新段落」是什麼時候（talk/asr_sig.json）。比它早的備份不能直接換回：時間或內容跟現在對不上。
   這種壞檔留在原位，逐字稿步驟（talk_transcribe_mix.py bak_time）會把備份換算到現在的時間再換回。 */
function txSince(proj) { const s = readJson(path.join(proj, 'talk', 'asr_sig.json')) || {}; return 1000 * Math.max(Number(s.at) || 0, Number(s.head && s.head.t) || 0, ...(Array.isArray(s.hist) ? s.hist : []).map(h => Number(h && h.t) || 0)); }
/* 手動剪口的備份換算到現在的位置：talk/cuts_shift.json（core/common.py cuts_log）記每一次平移，把備份之後的每一筆照順序再做一次。
   origin＝原點平移，全部一起移；seam＝續錄接縫換位置，只移不是選逐字稿剪的；d／cut／pre＝逐字稿平移，只移選逐字稿剪的（來源規則同 talk_transcribe_mix.py cut_origin）。回 { rows, n }，n＝補做了幾次 */
const SHIFT_FILES = ['talk/asr_sig.json', 'talk/cuts_shift.json'], CUTS_RE = /^talk\/manual_cuts(_raw)?\.json$/;
function cutsLog(proj) { const j = readJson(path.join(proj, 'talk', 'cuts_shift.json')); return (Array.isArray(j) ? j : []).filter(x => x && typeof x === 'object'); }
function cutsSince(proj) { return 1000 * Math.max(0, ...cutsLog(proj).map(x => Number(x.t) || 0)); }
function mvCuts(x, f) {                                // ＝common.py mv_cuts
  if (Array.isArray(x)) { for (const y of x) mvCuts(y, f); return; }
  if (!x || typeof x !== 'object') return;
  for (const [k, tl] of [['src_a', 'tl_a'], ['src_b', 'tl_b'], ['src', null]]) if (typeof x[k] === 'number') { const v = f(x[k]); if (tl && typeof x[tl] === 'number') x[tl] = Math.round((x[tl] + v - x[k]) * 1000) / 1000; x[k] = v; }
  if (Array.isArray(x.nominal)) x.nominal = x.nominal.map(f);
  for (const y of Object.values(x)) mvCuts(y, f);
}
const OLD_TL = /^(時間軸片段|入出點範圍)/;               // 更早的時間軸剪口沒有 exact，看說明文字認（同 core/apply_cuts.py、talk_transcribe_mix.py cut_origin）
const byTx = e => !!e && typeof e === 'object' && (e.from === 'transcript' || (e.from !== 'timeline' && !e.exact && !OLD_TL.test(String(e.text || '')) && e.source === 'manual' && e.action === 'remove'));
/* 續錄接縫換位置（cuts_shift.json 的 seam）：起點、終點各照所在的那支檔移；換算不過來就留在原位。同 core/common.py seam_at／seam_span */
function seamAt(op, t, end) {
  let k = 0; op.cut.forEach((c, i) => { if (t > c + 0.05 || (t >= c - 0.05 && (!end || (i && c - op.end[i - 1] > 0.05)))) k = i; });
  const d = op.d[k], e = op.end[k]; if (d == null || (e != null && t > e + 0.05 && (op.d[k + 1] == null || Math.abs(op.d[k + 1] - d) > 0.02))) return null;
  return Math.round((t + d) * 10000) / 10000;
}
function seamSpan(x, op) {
  if (!x || typeof x.src_a !== 'number' || typeof x.src_b !== 'number') return;
  const a = x.src_a, b = x.src_b, na = seamAt(op, a, false), nb = seamAt(op, b, true); if (na == null || nb == null || nb <= na) return;
  for (const [k, d] of [['tl_a', na - a], ['tl_b', nb - b]]) if (typeof x[k] === 'number') x[k] = Math.round((x[k] + d) * 1000) / 1000;
  if (Array.isArray(x.nominal) && x.nominal.length === 2) x.nominal = [Math.round((x.nominal[0] + na - a) * 10000) / 10000, Math.round((x.nominal[1] + nb - b) * 10000) / 10000];
  x.src_a = na; x.src_b = nb;
}
function cutsNow(proj, t, rows) {
  let n = 0; if (!Array.isArray(rows)) return { rows, n };
  for (const s of cutsLog(proj)) {
    if (!(Number(s.t) * 1000 > t)) continue; n++;
    if (s.seam && Array.isArray(s.seam.cut)) { for (const e of rows) if (!byTx(e)) seamSpan(e, s.seam); }
    else if (typeof s.origin === 'number') mvCuts(rows, v => Math.round((v + s.origin) * 10000) / 10000);
    else if (Array.isArray(s.d) && Array.isArray(s.cut)) mvCuts(rows.filter(byTx), v => { const x = v - (Number(s.pre) || 0); let k = 0; while (k + 1 < s.d.length && x >= s.cut[k + 1] - 1e-6) k++; return Math.round(Math.max(0, x + s.d[k]) * 1000) / 1000; });
  }
  return { rows, n };
}
/* 使用者改過字的句數（單獨按逐字稿＝整支重聽，會被蓋掉）：講話者的逐字稿裡，跟原始辨識（transcript_mix.json）對不上的句子。沒有講話者＝改的就是原始辨識那份，跟第一次改之前的備份（.orig.json）比。 */
function txEdited(proj) {
  const T = path.join(proj, 'talk'), rd = n => { const f = 'transcript_' + n + '.json', j = readJson(names.includes(n) && !fs.existsSync(path.join(T, f)) ? path.join(T, '_stale', f) : path.join(T, f)); /* 剛換收音、還沒重新分字：退在 _stale（common.py tx_edited 同一套） */ return Array.isArray(j) ? j.filter(g => g && typeof g === 'object') : null; };
  const names = ((((readJson(path.join(proj, 'project.json')) || {}).podcast || {}).speakers) || []).filter(s => s && s.audio && s.audio.file).map(s => String(s.name));
  const key = g => Math.round(Number(g.s) * 1000) + '|' + (g.w || []).map(w => w[2]).join(''), base = rd(names.length ? 'mix' : 'mix.orig'); if (!base) return 0;
  const S0 = new Set(base.map(key)); let n = 0;
  for (const x of names.length ? names : ['mix']) for (const g of rd(x) || []) if (!S0.has(key(g)) || (g.kept || []).length) n++;   /* kept＝使用者手動指定的字（common.py kept_words），字可能跟原始辨識一樣 */
  return n;
}
function heal(proj) {                                  // 回 { restored: [{ rel, label }], lost: [rel], kept: [檔名], blocked: [rel], resetRun, fatal }；沒事＝全空
  const R = { restored: [], lost: [], kept: [], blocked: [], resetRun: false, fatal: '' }, stamp = stampOf(new Date());
  const rels = stateFiles(proj); if (fs.existsSync(path.join(proj, 'run_state.json'))) rels.push('run_state.json');
  for (const rel of rels) {
    const f = path.join(proj, rel); let p = probe(f); if (p.state !== 'bad') continue;
    nap(300); p = probe(f); if (p.state !== 'bad') continue;   // 別的程式（不是先寫暫存檔再換的那種）正寫到一半：等一下再讀就好
    let good = null;
    if (rel !== 'run_state.json') for (const c of bakCopies(proj, rel)) { const q = probe(c.file); if (q.state === 'ok') { good = { raw: q.raw, label: c.label, t: c.t }; break; } }
    if (SHIFT_FILES.includes(rel)) good = null;        // 平移紀錄只能是最新的：舊的那份會讓逐字稿／剪口再移一次；壞了＝移開，以現在的位置為準
    if (good && CUTS_RE.test(rel)) { const m = cutsNow(proj, good.t, JSON.parse(text(good.raw))); if (m.n) good.raw = JSON.stringify(m.rows, null, 1); }
    if (good && /^talk\/transcript_/.test(rel) && good.t < txSince(proj)) { if (/transcript_(edits|extend)\.json$/.test(rel)) good = null; else continue; }   /* 改字復原紀錄沒有人換算：當成沒有備份（移開），不能照舊時間復原到別句 */
    if (!good && rel === 'project.json') { R.fatal = rel; continue; }   // 原檔留在原位
    const hasData = p.raw.some(b => b !== 0 && b !== 0x20 && b !== 0x0A && b !== 0x0D && b !== 0x09), keep = f + '.broken_' + stamp; let tmp = '', kept = '';
    try {
      if (good) {                                      // 先把備份寫成暫存檔（寫不進去＝什麼都還沒動），再留壞檔、換檔
        tmp = writeTmp(f, good.raw);
        if (hasData) { try { fs.writeFileSync(keep, p.raw); kept = keep; } catch (e) {} }
        swapIn(tmp, f); tmp = ''; R.restored.push({ rel, label: good.label });
      } else if (hasData) { fs.renameSync(f, keep); kept = keep; R.lost.push(rel); }   // 沒有備份：改名移開（不多佔空間，也不會留半份）
      else { fs.unlinkSync(f); R.lost.push(rel); }
    } catch (e) {                                      // 專案資料夾寫不進去（唯讀、磁碟滿、檔被別的程式鎖住）：這次做的暫存檔、壞檔複本收掉，壞檔留在原位，照實回報
      for (const x of [tmp, kept]) if (x) { try { fs.unlinkSync(x); } catch (e2) {} }
      R.blocked.push(rel); if (rel === 'project.json') R.fatal = rel; continue;
    }
    if (kept) R.kept.push(path.basename(kept));
    if (rel === 'project.json' || rel === 'logic.json' || rel === 'run_state.json') R.resetRun = true;
  }
  if (R.resetRun) { const rs = path.join(proj, 'run_state.json'); try { if (fs.existsSync(rs)) fs.renameSync(rs, rs + '.broken_' + stamp); } catch (e) {} }
  return R;
}
/* 斷電／當機／強制重開機／分析被強制結束之後：run.lock 與 run_state.json 裡記的行程編號是「當時」的，同一個編號現在可能是別的程式
   （重開機後一定是；沒重開機時 Windows 也很快就把編號給別的程式）。只看編號還在不在的話，會永遠以為分析還在跑；按停止、換專案還會去結束那個不相干的程式。
   開專案時把確定不是當時那一個的紀錄清掉——比這次開機還早記的，或那個編號現在的程式是「記錄之後才啟動」的：
   run.lock 刪除、run_state.json 裡的行程編號拿掉——接著原本的「上次中斷，可繼續」偵測就會正常出現。判斷不了的一律不動。回 true＝有清到。 */
function bootMs() { return Date.now() - require('os').uptime() * 1000; }
const PID_SLACK_MS = 60000;                            // 行程比「記下它的時間」晚這麼多才啟動＝不是當時那一個（時鐘校正、紀錄只到秒，留寬）
function procStarts(pids) {                            // 這些行程各是什麼時候啟動的：{ 編號: 毫秒 }；不在了、問不到的沒有鍵
  const out = {}, ids = [...new Set(pids.map(Number).filter(n => Number.isInteger(n) && n > 1))]; if (!ids.length) return out;
  try {
    const { spawnSync } = require('child_process');
    if (process.platform === 'win32') {
      const r = spawnSync('powershell', ['-NoProfile', '-NonInteractive', '-Command', "Get-Process -Id " + ids.join(',') + " -ErrorAction SilentlyContinue | ForEach-Object { try { '{0} {1}' -f $_.Id, $_.StartTime.ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ss.fffZ') } catch {} }"], { encoding: 'utf8', windowsHide: true, timeout: 10000 });
      for (const l of String(r.stdout || '').split(/\r?\n/)) { const m = /^(\d+) (\S+)$/.exec(l.trim()), t = m ? Date.parse(m[2]) : NaN; if (m && isFinite(t)) out[m[1]] = t; }
    } else for (const id of ids) {                     // 一個一個問：清單裡有一個不合法的編號（別台電腦記的大數字），ps 會整批不回
      const r = spawnSync('ps', ['-o', 'lstart=', '-p', String(id)], { encoding: 'utf8', env: Object.assign({}, process.env, { LC_ALL: 'C', LANG: 'C' }), timeout: 5000 });
      const t = Date.parse(String(r.stdout || '').trim().replace(/\s+/g, ' ')); if (r.status === 0 && isFinite(t)) out[id] = t;
    }
  } catch (e) {}
  return out;
}
function staleRun(proj, boot) {
  boot = (boot == null ? bootMs() : boot) - 10000; let hit = false;
  const local = s => { const m = /^(\d{4})-(\d\d)-(\d\d)[ T](\d\d):(\d\d):(\d\d)/.exec(String(s || '')); return m ? new Date(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +m[6]).getTime() : NaN; };
  const mtime = f => { try { return fs.statSync(f).mtimeMs; } catch (e) { return NaN; } }, alive = pid => { try { process.kill(Number(pid), 0); return true; } catch (e) { return e.code === 'EPERM'; } };
  const or = (a, b) => (isFinite(a) ? a : b);          // 這筆紀錄自己沒有寫時間＝用檔案最後寫入的時間（檔裡每個編號都是在那之前記的）
  const lf = path.join(proj, 'run.lock'), lk = readJson(lf), rf = path.join(proj, 'run_state.json'), rs0 = readJson(rf), rs = rs0 && rs0.steps && typeof rs0.steps === 'object' ? rs0 : null, rsT = mtime(rf);
  const run = rs ? Object.values(rs.steps).filter(r => r && r.state === 'running' && r.pid) : [], stepT = r => or(typeof r.started_at === 'number' ? r.started_at * 1000 : local(r.started), rsT);
  const recs = [];                                     // [編號, 記下它的時間]
  if (lk && lk.pid) recs.push([lk.pid, or(local(lk.started), mtime(lf))]);
  for (const r of run) recs.push([r.pid, stepT(r)]);
  if (rs && rs.pid) recs.push([rs.pid, rsT]);
  if (rs && rs.vlm && rs.vlm.pid) recs.push([rs.vlm.pid, or(local(rs.vlm.at), rsT)]);
  const later = recs.filter(([p, t]) => !(t < boot) && alive(p)), st = later.length ? procStarts(later.map(x => x[0])) : {};   // 開機之後記的、編號還在的才需要問啟動時間
  const gone = (pid, t) => t < boot || (isFinite(t) && st[pid] != null && st[pid] > t + PID_SLACK_MS);
  if (lk && lk.pid && gone(lk.pid, or(local(lk.started), mtime(lf)))) { try { fs.unlinkSync(lf); hit = true; } catch (e) {} }
  if (rs) {
    let ch = false; const old = run.filter(r => gone(r.pid, stepT(r)));
    for (const r of old) { delete r.pid; ch = true; }
    if (rs.pid && (old.length || gone(rs.pid, rsT))) { delete rs.pid; ch = true; }
    if (rs.vlm && (old.length || (rs.vlm.pid && gone(rs.vlm.pid, or(local(rs.vlm.at), rsT))))) { delete rs.vlm; ch = true; }
    if (ch) { try { writeAtomic(rf, JSON.stringify(rs, null, 1)); hit = true; } catch (e) {} }
  }
  return hit;
}
function openSnapshot(proj) {                          // 開專案（讀得懂）時：狀態檔跟最新一份自動存檔不一樣（或還沒有任何一份）就補一份。分析步驟寫的結果（對時、講話者）不經過編輯指令，以前在第一次手動編輯之前完全沒有備份可換
  const files = stateFiles(proj); if (!files.length) return null;
  const last = listDir(path.join(proj, '.autosave')).filter(n => ANY_RE.test(n)).sort((a, b) => stampMs(a) - stampMs(b) || (a < b ? -1 : 1)).pop();
  if (last) {
    const same = files.every(r => { try { return fs.readFileSync(path.join(proj, r)).equals(fs.readFileSync(path.join(proj, '.autosave', last, r))); } catch (e) { return false; } });
    if (same) return null;
  }
  return snapshot(proj, false);
}
module.exports = { rp, reelNew, REEL_DIRS, REEL_CFG, writeAtomic, text, readJson, probe, heal, staleRun, bootMs, procStarts, openSnapshot, stateFiles, snapshot, manual, list, restore, check, after, txEdited, EDIT_CMDS };
