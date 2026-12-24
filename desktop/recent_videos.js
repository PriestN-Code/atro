/* 空白專案「最近的影片」（onb2，2026-12-05）：掃「影片／下載／桌面」三個資料夾最上層的影片檔，新的在前、最多 50 支；縮圖與長度用 ffmpeg／ffprobe 抽一次，快取在 <HOME>/recent_cache。
   測試用環境變數覆寫掃描路徑（不碰真資料夾）：EDITDESK_RECENT_MOVIES／_DOWNLOADS／_DESKTOP。
   權限（macOS）：讀「下載」「桌面」第一次會跳系統詢問；被拒時 readdir 丟 EPERM／EACCES，回 denied 讓畫面說明去哪開。 */
const fs = require('fs'), path = require('path'), crypto = require('crypto'), cp = require('child_process');
const SRC = ['movies', 'downloads', 'desktop'], LIMIT = 50;
const ENV = { movies: 'EDITDESK_RECENT_MOVIES', downloads: 'EDITDESK_RECENT_DOWNLOADS', desktop: 'EDITDESK_RECENT_DESKTOP' };

function rootOf(src, defaults, env) { const o = env && env[ENV[src]]; return o ? path.resolve(o) : defaults[src]; }

/* which：要掃哪幾處；回 { items:[{path,name,src,mtime,size}], denied:[src] }，items 新的在前、最多 limit */
async function list(o) {
  const SR = o.SR, env = o.env || process.env, limit = o.limit || LIMIT, items = [], denied = [];
  for (const src of o.which || SRC) {
    const dir = rootOf(src, o.defaults || {}, env); if (!dir) continue;
    let ents;
    try { ents = await fs.promises.readdir(dir, { withFileTypes: true }); }
    catch (e) { if (e && (e.code === 'EPERM' || e.code === 'EACCES')) denied.push(src); continue; }
    for (const x of ents) {
      if (x.name.startsWith('.')) continue;
      const c = SR.classify(x.name, o.mode === 'talk' ? 'talk' : 'reel'); if (!c || c.kind !== 'video') continue;
      const p = path.join(dir, x.name); let st;
      try { st = await fs.promises.stat(p); } catch (e) { if (e && (e.code === 'EPERM' || e.code === 'EACCES') && !denied.includes(src)) denied.push(src); continue; }
      if (!st.isFile() || !st.size) continue;
      items.push({ path: p, name: x.name, src, mtime: Math.round(st.mtimeMs), size: st.size });
    }
  }
  items.sort((a, b) => b.mtime - a.mtime);
  return { items: items.slice(0, limit), denied };
}

/* 縮圖＋長度：回 { url（data:image/jpeg）, dur }｜{ error }。同時最多 2 個 ffmpeg 在跑 */
let busy = 0; const waiters = [];
const slot = () => new Promise(res => { if (busy < 2) { busy++; res(); } else waiters.push(res); });
const free = () => { const n = waiters.shift(); if (n) n(); else busy--; };
const run = (bin, args, ms) => new Promise(res => cp.execFile(bin, args, { windowsHide: true, timeout: ms || 30000, encoding: 'utf8' }, (err, out) => res(err ? null : String(out || ''))));

async function thumb(file, o) {
  let st; try { st = await fs.promises.stat(file); } catch (e) { return { error: 'gone' }; }
  const dir = path.join(o.home, 'recent_cache'); fs.mkdirSync(dir, { recursive: true });
  const key = crypto.createHash('sha1').update([file, st.size, Math.round(st.mtimeMs)].join('|')).digest('hex').slice(0, 20), jpg = path.join(dir, key + '.jpg'), meta = path.join(dir, key + '.json');
  let dur = 0; try { dur = JSON.parse(fs.readFileSync(meta, 'utf8')).dur || 0; } catch (e) {}
  if (!fs.existsSync(jpg) || !dur) {
    await slot();
    try {
      if (!dur) { const t = await run(o.ffprobe || 'ffprobe', ['-v', 'error', '-show_entries', 'format=duration', '-of', 'default=nw=1:nk=1', file]); dur = Math.max(0, parseFloat(t) || 0); if (dur) fs.writeFileSync(meta, JSON.stringify({ dur })); }
      if (!fs.existsSync(jpg)) { const at = dur > 4 ? Math.min(dur * 0.1, 30) : 0; await run(o.ffmpeg || 'ffmpeg', ['-v', 'error', '-nostdin', '-y', '-ss', String(at), '-i', file, '-frames:v', '1', '-vf', 'scale=w=480:h=270:force_original_aspect_ratio=decrease', '-q:v', '5', jpg], 30000); }
    } finally { free(); }
  }
  try { return { url: 'data:image/jpeg;base64,' + fs.readFileSync(jpg).toString('base64'), dur }; } catch (e) { return { error: 'nothumb', dur }; }
}

/* 快取只留最近用到的 300 組（超過就刪最舊的） */
function prune(home) {
  try { const dir = path.join(home, 'recent_cache'), fl = fs.readdirSync(dir).filter(f => /\.jpg$/.test(f)).map(f => ({ f, t: fs.statSync(path.join(dir, f)).mtimeMs })).sort((a, b) => b.t - a.t);
    for (const x of fl.slice(300)) { for (const e of ['.jpg', '.json']) try { fs.unlinkSync(path.join(dir, x.f.replace(/\.jpg$/, e))); } catch (e2) {} } } catch (e) {}
}

module.exports = { list, thumb, prune, SRC, LIMIT };
