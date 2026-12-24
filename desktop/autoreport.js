/* autoreport.js —— G10：AI 錯誤自動回報（版本規劃第 3 點）。純 Node、不碰 Electron；main.js 接線，tests/test_autoreport.js 用假伺服器測。
   流程：AI（Claude Code／Codex）遇到錯誤並處理完 → 呼叫 `node desktop/cli.js report ...` → main.js 的 autoReport() → 這裡的 reporter.report()：
     ①沒同意（settings.autoreport !== 'on'）不送、不留底 ②同一個錯誤一次工作階段只送一筆 ③內容遮罩（使用者資料夾、素材檔名、專案名；逐字稿不收）④送 Google 表單（BUG_FORM 同一張）
   表單欄位：沿用小蟲子的 5 個 entry；「解決辦法」「是否已解決」兩欄是新增的，entry id 待作者在表單加欄位後填進 IDS.solution／IDS.resolved（現在是佔位）。
   佔位沒填＝兩欄內容併進「問題描述」文字（不丟資訊）；回報編號一律加 `AI-` 前綴，跟人工回報分開。 */
'use strict';
const crypto = require('crypto');

const IDS = {
  description: 'entry.1855683670', steps: 'entry.956120912', env: 'entry.1407876352', log: 'entry.598861303', id: 'entry.28249220',   // 小蟲子表單既有欄位（main.js bugSend 同一組）
  solution: 'entry.TODO_SOLUTION', resolved: 'entry.TODO_RESOLVED',   // ← 待作者在 Google 表單加「解決辦法」「是否已解決」後，把這兩個換成真的 entry.數字
};
const KINDS = ['step_failed', 'handoff_check', 'install_login', 'ai_cmd_error'];   // 觸發時機（版本規劃）：流程步驟失敗／交棒檢查不過／安裝登入失敗／AI 自己執行指令出錯
const LIM = { error: 4000, solution: 2000, steps: 1500, session: 20 };
const isReal = k => /^entry\.\d+$/.test(String(k || ''));

/* 同意狀態：settings.autoreport＝'on'｜'off'｜沒有（沒問過）。只有 'on' 才送。 */
const consent = {
  state: S => (S && (S.autoreport === 'on' || S.autoreport === 'off')) ? S.autoreport : 'ask',
  needAsk: S => consent.state(S) === 'ask',
  allowed: S => consent.state(S) === 'on',
  set(S, on) { S.autoreport = on ? 'on' : 'off'; return S.autoreport; },
};

const MEDIA_EXT = 'mp4|mov|m4v|mkv|avi|mxf|mts|m2ts|wmv|webm|r3d|braw|wav|aif|aiff|mp3|m4a|flac|aac|ogg|jpg|jpeg|png|heic|tif|tiff|gif|webp|srt|vtt|fcpxml|xml|prproj|drp';
const esc = s => String(s).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

/* 外接碟／非系統碟上的路徑（安全稽核 §8 R1）：/Volumes/<碟>/<客戶資料夾>/… 與 D:\\客戶\\… 整段收成 <專案位置>（碟名、客戶資料夾名常是客戶名）。
   區段內的空白只有「空白後的下一段緊接斜線」才算路徑的一部分，免得吃掉路徑後面的句子。 */
const SEG = '(?:[^\\\\/\\s"\'<>|?*，、）)；;]| (?=[^\\s\\\\/]+[\\\\/]))+';
const VOL_RE = new RegExp('/Volumes/' + SEG + '(?:/' + SEG + ')*/?', 'g');
const WINDRIVE_RE = new RegExp('(?<![A-Za-z0-9])[D-Za-z]:[\\\\/]+' + SEG + '(?:[\\\\/]+' + SEG + ')*', 'g');
const UNC_RE = new RegExp('(?<![^\\s"\'（(：=，、「])(?:\\\\{2,}|//)' + SEG + '(?:[\\\\/]+' + SEG + ')+', 'g');   // 網路磁碟：\\\\伺服器\\共用\\客戶資料夾…（或 //伺服器/共用/…）。只認開頭在句首、空白、引號、括號之後的（https://… 與路徑中間的 \\\\ 不算）
const maskVolumes = s => String(s == null ? '' : s).replace(VOL_RE, '<專案位置>').replace(WINDRIVE_RE, '<專案位置>').replace(UNC_RE, '<專案位置>');

/* 遮罩：base（main.js 的 bugMask：使用者資料夾、使用者名）＋素材檔名（副檔名是影音／字幕／專案檔的路徑或檔名）＋專案名／已知素材名。
   程式自己的檔名（.py／.js／.json／.log）不遮，讓作者看得出是哪支程式。 */
function mask(text, opt) {
  opt = opt || {}; let s = String(text == null ? '' : text);
  if (typeof opt.base === 'function') s = opt.base(s);
  s = maskVolumes(s);
  for (const n of [].concat(opt.names || []).map(String).filter(x => x.length >= 2).sort((a, b) => b.length - a.length)) s = s.split(n).join('<專案或素材>');
  // 含目錄的路徑：連目錄一起收成 <素材>.副檔名（資料夾名常是專案名／人名）
  s = s.replace(new RegExp('(?:[A-Za-z]:)?[\\\\/][^\\n"\'<>|?*]*?[^\\\\/\\n"\'<>|?*]+\\.(?:' + MEDIA_EXT + ')\\b', 'gi'), m => '<素材路徑>.' + /\.(\w+)$/.exec(m)[1].toLowerCase());
  s = s.replace(new RegExp('(?<![\\w<])[^\\s"\'<>|?*\\\\/:，、（）()]+\\.(?:' + MEDIA_EXT + ')\\b', 'gi'), m => '<素材>.' + /\.(\w+)$/.exec(m)[1].toLowerCase());
  return s;
}

/* 指紋：同一個錯誤（數字、路徑、十六進位、時間不同也算同一個）→ 同一個 key */
function fingerprint(kind, error) {
  const n = String(error == null ? '' : error).toLowerCase()
    .replace(/<[^>]*>/g, '<>').replace(/0x[0-9a-f]+/g, '#').replace(/[0-9a-f]{8,}/g, '#').replace(/\d+([.:]\d+)*/g, '#')
    .replace(/(?:[a-z]:)?[\\/][^\s"']+/g, '/p').replace(/\s+/g, ' ').trim().slice(0, 400);
  return crypto.createHash('sha1').update(String(kind) + '|' + n).digest('hex').slice(0, 12);
}

const yes = v => v === true || /^(1|y|yes|true|是|已解決|resolved|solved)$/i.test(String(v == null ? '' : v).trim());
const stamp = d => { const z = n => String(n).padStart(2, '0'); return d.getFullYear() + z(d.getMonth() + 1) + z(d.getDate()) + '-' + z(d.getHours()) + z(d.getMinutes()) + z(d.getSeconds()); };

/* 組出表單欄位（URLSearchParams）。ids 可被測試換掉。 */
function buildForm(rep, ids) {
  ids = Object.assign({}, IDS, ids || {}); const f = new URLSearchParams();
  const solText = '【解決辦法】' + (rep.solution || '（無）') + '\n【是否已解決】' + (rep.resolved ? '是' : '否');
  const desc = '[' + rep.kind + '] ' + rep.error;
  f.set(ids.description, isReal(ids.solution) && isReal(ids.resolved) ? desc : desc + '\n\n' + solText);   // 新欄位還沒加＝併進描述
  f.set(ids.steps, rep.steps || '');
  f.set(ids.env, 'v' + rep.app_version + '　' + rep.os + '　（AI 自動回報）');
  f.set(ids.log, String(rep.log || '').slice(0, 30000));
  f.set(ids.id, rep.id);
  if (isReal(ids.solution)) f.set(ids.solution, rep.solution || '');
  if (isReal(ids.resolved)) f.set(ids.resolved, rep.resolved ? '是' : '否');
  return f;
}

/* 預設傳送：Node 內建 fetch（測試指向本機假伺服器；main.js 會換成 electron net.fetch） */
async function defaultSend(url, f) {
  const ac = new AbortController(), tm = setTimeout(() => ac.abort(), 15000);
  try { const r = await fetch(url, { method: 'POST', headers: { 'content-type': 'application/x-www-form-urlencoded;charset=UTF-8' }, body: f.toString(), signal: ac.signal, redirect: 'follow' }); return { status: r.status }; }
  finally { clearTimeout(tm); }
}

/* reporter：每個 App 工作階段一個。
   opt：getSettings()→settings 物件；url；send(url, URLSearchParams)→{status}；names()→要遮的專案／素材名；base（遮罩基底）；
        ctx()→{app_version, os}；ids；save(rep, sent)→本機留底（沒同意不叫）；now()；logText()→附帶的近期錯誤摘要（呼叫端已遮罩）。 */
function createReporter(opt) {
  const seen = new Map(), st = { sent: 0, last: null }; const now = opt.now || (() => new Date());
  async function report(a) {
    a = a || {}; const kind = String(a.kind || '').trim();
    if (!KINDS.includes(kind)) return { ok: false, sent: false, reason: 'bad_kind', kinds: KINDS };
    if (!consent.allowed(opt.getSettings ? opt.getSettings() : {})) return { ok: true, sent: false, reason: 'no_consent' };   // 沒同意：不送、也不留底
    const M = t => mask(t, { base: opt.base, names: opt.names ? opt.names() : [] });
    const error = M(a.error).replace(/\s+$/g, '').slice(0, LIM.error); if (!error.trim()) return { ok: false, sent: false, reason: 'empty' };
    const fp = fingerprint(kind, error);
    if (seen.has(fp)) return { ok: true, sent: false, reason: 'duplicate', id: seen.get(fp) };   // 同一個錯誤一次工作階段只送一筆
    if (seen.size >= LIM.session) return { ok: true, sent: false, reason: 'session_limit' };
    const d = now(), c = opt.ctx ? opt.ctx() : {};
    const rep = { id: 'AI-' + stamp(d) + '-' + fp.slice(0, 4), kind, error, solution: M(a.solution).slice(0, LIM.solution), resolved: yes(a.resolved), steps: M(a.steps).slice(0, LIM.steps),
      app_version: c.app_version || '', os: c.os || '', time: d.toISOString(), log: opt.logText ? String(opt.logText() || '') : '', fp, ai: true };
    seen.set(fp, rep.id);   // 先占位（送失敗也算這個工作階段回報過，避免 AI 反覆重試洗版；本機留底還在）
    const form = buildForm(rep, opt.ids); let sent = { sent: false };
    try { const r = await (opt.send || defaultSend)(opt.url, form); sent = r && r.status === 200 ? { sent: true } : { sent: false, error: 'HTTP ' + (r && r.status) }; }
    catch (e) { sent = { sent: false, error: String((e && e.message) || e) }; }
    st.sent += sent.sent ? 1 : 0; st.last = { id: rep.id, keys: [...form.keys()], status: sent.sent ? 200 : null, solutionFolded: !(isReal(Object.assign({}, IDS, opt.ids).solution) && isReal(Object.assign({}, IDS, opt.ids).resolved)) };
    try { if (opt.save) opt.save(rep, sent); } catch (e) {}
    return Object.assign({ ok: true, id: rep.id }, sent, sent.sent ? {} : { reason: 'send_failed' });
  }
  return { report, stat: () => st, seen };
}

module.exports = { maskVolumes, IDS, KINDS, LIM, consent, mask, fingerprint, buildForm, createReporter, isReal, yes };
