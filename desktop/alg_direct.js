/* Rust 化（計畫 §2.2／§2.4）：main.js 直接叫 atro-alg，省掉 Python 薄殼的啟動成本（約 90 ms：Python＋import common）。
   純函式＋子行程，不依賴 electron；tests/test_alg_direct.js 核對。**任何一步不成立都回 null＝呼叫端照舊跑 Python**：
   模組沒有 Rust 版、引擎不是 rust（預設 py；both 要兩版都跑，只有 Python 薄殼會做）、找不到執行檔（被防毒隔離／沒內附／沒編）、
   執行檔跑不起來、輸入清單沒有或過期（結束碼 3）、協定版本不合（4）、執行檔沒有這個指令（5）。
   Python 薄殼在 rust 模式會自己重做前處理（寫輸入清單）再叫 atro-alg，所以退回之後下一次直接叫就接得上。
   其他非 0 結束碼＝真的錯誤，原樣回報（跟薄殼一樣，不重跑 Python）。 */
const fs = require('fs'), path = require('path'), { execFile } = require('child_process');
const MODULES = ['decide', 'cut_refine', 'join_smooth', 'habits_learn'];      /* 已有 Rust 版（rust/crates/atro-alg/src/cmd/<模組>.rs）；新增一支就加一行 */
/* 模組只有部分參數有 Rust 版：沒列的參數一律回 null（跑 Python）。habits_learn --record（拆法 D）在開源的 common.hab_record，Rust 沒有，
   而且它是 main.js 最頻繁的呼叫（每次手動剪／加回／換機位／拖接點一筆），所以這裡明確擋掉。 */
const DIRECT_FLAGS = { habits_learn: ['--learn', '--apply', '--skip', '--revert'] };
/* 這幾支不靠輸入清單（Rust 自己讀專案資料夾與個人習慣檔）：永遠不會「清單過期」 */
const PREPARE_MODULES = ['decide', 'cut_refine', 'join_smooth'];   /* 需要輸入清單的三支；前處理在開源的 core/alg_prepare.py（呼叫端傳 prepare 回呼去跑它） */
const FALLBACK_EXIT = [3, 4, 5];                               /* 缺輸入／過期、協定版本不合、沒有這個指令（rust/crates/proj/src/exitcode.rs） */
const ENGINES = ['py', 'rust', 'both'];
const DEFAULT_ENGINE = 'rust';   /* 預設引擎（2026-12-06 作者定案，同 core/common.py ALG_DEFAULT）；atro-alg 不在或版本不合才退回 Python，並記 <專案>/logs/alg_fallback.jsonl */
/* 退回 Python 時留紀錄（同 core/common.py alg_fallback_log 的格式）：<專案>/logs/alg_fallback.jsonl 一行 {at, module, reason, via:'app'}；o.onFallback 讓 App 另外記進 app.log／回報 */
function logFallback(o, mod, reason) {
  try { const d = path.join(o.proj, 'logs'); fs.mkdirSync(d, { recursive: true });
    fs.appendFileSync(path.join(d, 'alg_fallback.jsonl'), JSON.stringify({ at: new Date().toISOString().replace(/\.\d+Z$/, 'Z'), module: mod, reason, via: 'app' }) + '\n'); } catch (e) {}
  try { if (typeof o.onFallback === 'function') o.onFallback(mod, reason); } catch (e) {}
}
const readJson = p => { try { return JSON.parse(fs.readFileSync(p, 'utf8')); } catch (e) { return null; } };
const isFile = p => { try { return !!p && fs.statSync(p).isFile(); } catch (e) { return false; } };

/* 這支模組用哪一版：環境變數 ATRO_ALG＞專案 logic.json params['alg.engine.<模組>']＞project.json alg.engine.<模組>＞rust（同 core/common.py alg_engine） */
function engine(proj, mod, env) {
  const e = String((env || process.env).ATRO_ALG || '').trim().toLowerCase();
  if (ENGINES.includes(e)) return e;
  const lg = readJson(path.join(proj, 'logic.json')), pj = readJson(path.join(proj, 'project.json'));
  const v = String(((lg && lg.params && lg.params['alg.engine.' + mod]) || (pj && pj.alg && pj.alg.engine && pj.alg.engine[mod])) || DEFAULT_ENGINE).trim().toLowerCase();
  return ENGINES.includes(v) ? v : DEFAULT_ENGINE;
}

/* atro-alg 執行檔：EDITDESK_ALG_BIN＞tools.json 的 alg＞開發樹 rust/target/release（同 core/common.py alg_bin）；找不到回 '' */
function binPath(o) {
  const exe = process.platform === 'win32' ? 'atro-alg.exe' : 'atro-alg';
  const c = [(o.env || process.env).EDITDESK_ALG_BIN, o.tools && o.tools.alg, o.zone && path.join(o.zone, 'rust', 'target', 'release', exe)];
  return c.find(isFile) || '';
}

/* 回 null（呼叫端跑 Python）或 { ok, rc, out, err }。o: { mod, proj, extra, env, zone, tools, ms, force, execFileImpl } */
function run(o) {
  const mod = String(o.mod || '').replace(/\.py$/, '');
  if (!MODULES.includes(mod) || !o.proj) return Promise.resolve(null);
  const fl = DIRECT_FLAGS[mod];
  if (fl && !(o.extra || []).some(a => fl.includes(a))) return Promise.resolve(null);
  if ((o.extra || []).includes('--record')) return Promise.resolve(null);
  if (!o.force && engine(o.proj, mod, o.env) !== 'rust') return Promise.resolve(null);   /* force＝公開版沒有這支 Python（core/<模組>.py 不存在）：不看引擎設定，atro-alg 是唯一做法 */
  const bin = binPath(o);
  if (!bin) { logFallback(o, mod, 'no_binary'); return Promise.resolve(null); }
  const ef = o.execFileImpl || execFile;
  const call = () => new Promise(res => ef(bin, [mod, '--project', o.proj].concat(o.extra || []),
    { cwd: o.zone || undefined, windowsHide: true, encoding: 'utf8', maxBuffer: 64 * 1024 * 1024, timeout: o.ms || 0, env: Object.assign({}, o.env || process.env) },
    (err, out, errout) => {
      if (!err) return res({ ok: true, rc: 0, out: String(out || ''), err: String(errout || ''), via: 'rust' });
      if (typeof err.code === 'string' || err.killed) { logFallback(o, mod, err.killed ? 'killed' : 'spawn_' + err.code); return res(null); }   /* ENOENT／EACCES／被殺＝執行檔用不了，退回 Python */
      if (err.code === 3) return res({ missing: true });                                   /* 缺輸入清單／過期：有 prepare 就補寫再叫一次，沒有就退回 */
      if (FALLBACK_EXIT.includes(err.code)) { logFallback(o, mod, 'exit_' + err.code); return res(null); }
      res({ ok: false, rc: typeof err.code === 'number' ? err.code : 1, out: String(out || ''), err: String(errout || err.message || ''), via: 'rust' });
    }));
  return call().then(async r => {
    if (!r || !r.missing) return r;
    if (typeof o.prepare !== 'function' || !PREPARE_MODULES.includes(mod)) { logFallback(o, mod, 'manifest_missing'); return null; }
    let okp = false; try { okp = !!(await o.prepare(mod, o.proj, o.extra || [])); } catch (e) {}
    if (!okp) { logFallback(o, mod, 'prepare_failed'); return null; }
    const r2 = await call();
    if (r2 && r2.missing) logFallback(o, mod, 'manifest_missing');
    return r2 && r2.missing ? null : r2;                                                   /* 補寫後還是缺＝退回（有 Python 薄殼的版本會自己重做） */
  });
}
module.exports = { run, DEFAULT_ENGINE, PREPARE_MODULES, engine, binPath, MODULES, FALLBACK_EXIT, DIRECT_FLAGS };
