/* AI 找素材（aifetch，2026-12-01 作者批准；內部決定紀錄 同日「AI 找素材照草案」）——「抓素材」指令的本體（main.js require；不碰 Electron，單元測試直接 require）
   規則：只收圖片／影片／音檔（Content-Type＋副檔名＋檔頭三道檢查，壓縮檔、執行檔、網頁一律拒收）；單檔 200 MB、每次對話 1 GB（web_sources.json limits）；sha256 去重；
   授權：free（CC0／公眾領域／Unsplash、Pexels、Pixabay 授權）直接收；credit（CC BY、CC BY-SA、NASA）收並寫進專案「素材出處.txt」；restricted（NC、ND、保留所有權利、僅限編輯用途）與 unknown（沒寫、看不懂）拒絕。
   存放：<專案>/網路素材/<網域>/<檔名>，旁邊 <檔名>.json＝來源網址、來源頁、作者、授權、時間、sha256；清單 <專案>/網路素材/web_assets.json（status pending＝待確認／kept＝保留／trashed＝捨棄）。
   捨棄＝搬到 <專案>/網路素材/_垃圾桶/（App 自己的垃圾桶，可救回；不丟系統垃圾桶）。原始素材資料夾：呼叫端給 guard(目標路徑)（main.js mediaGuard），不過就拒絕。
   網域：白名單（web_sources.json）直接放行；其他網域要使用者在這個專案允許過一次（呼叫端給 allowed(host)）。 */
'use strict';
const fs = require('fs'), path = require('path'), crypto = require('crypto'), http = require('http'), https = require('https');

const CFG = (() => { try { return JSON.parse(fs.readFileSync(path.join(__dirname, 'web_sources.json'), 'utf8')); } catch (e) { return { sites: [], limits: {} }; } })();
const LIM = Object.assign({ file_mb: 200, session_mb: 1024, redirects: 5, timeout_s: 120 }, CFG.limits || {});
const WEB_DIR = '網路素材', TRASH = '_垃圾桶', MAN = 'web_assets.json', CREDITS = '素材出處.txt';
const HOSTS = [].concat(...(CFG.sites || []).map(s => s.hosts || [])).map(h => String(h).toLowerCase());

/* ---------- 網域 ---------- */
function hostOf(u) { try { return new URL(String(u)).hostname.toLowerCase().replace(/\.$/, ''); } catch (e) { return ''; } }
function hostOk(h) { h = String(h || '').toLowerCase(); return !!h && HOSTS.some(x => h === x || h.endsWith('.' + x)); }
function siteOf(h) { if (/^[\d.]+$|:/.test(String(h || ''))) return String(h); const p = String(h || '').toLowerCase().split('.').filter(Boolean); return p.length <= 2 ? p.join('.') : p.slice(-2).join('.'); }   /* 每專案記住的單位：主網域（img.example.com → example.com） */
function siteName(h) { const s = (CFG.sites || []).find(x => (x.hosts || []).some(y => h === y || String(h).endsWith('.' + y))); return s ? s.name : ''; }
/* Claude Code 的 --allowedTools：WebSearch＋白名單（與使用者在這個專案允許過的網域）的 WebFetch(domain:…) */
function allowRules(extra) { const hs = [...new Set(HOSTS.concat((extra || []).map(x => String(x).toLowerCase()).filter(x => /^[a-z0-9.-]+$/.test(x))))]; return ['WebSearch'].concat(hs.map(h => 'WebFetch(domain:' + h + ')')); }

/* ---------- 授權 ---------- */
function licenseKind(s) {
  const raw = String(s || '').trim(), t = raw.toLowerCase().replace(/[_\s]+/g, ' ').replace(/creative commons/g, 'cc').replace(/attribution/g, 'by');
  if (!t || /^(unknown|n\/?a|none|不明|未知|\?)$/.test(t)) return { kind: 'unknown', name: raw };
  if (/all rights reserved|保留所有權利|rights managed|editorial|僅限編輯|non ?commercial|\bnc\b|no ?deriv|\bnd\b|非商業|禁止改作/.test(t)) return { kind: 'restricted', name: raw };
  if (/\bcc ?0\b|cc zero|public domain|公眾領域|公有領域|\bpdm\b|no rights reserved|unsplash licen[cs]e|pexels licen[cs]e|pixabay (content )?licen[cs]e/.test(t)) return { kind: 'free', name: raw };
  if (/\bcc[ -]?by\b|\bby[ -]sa\b|^by( [0-9.]+)?$|姓名標示/.test(t)) return { kind: 'credit', name: raw };
  if (/\bnasa\b/.test(t)) return { kind: 'credit', name: raw };   /* NASA 素材原則上不受著作權保護，但要求註明「NASA」 */
  return { kind: 'unknown', name: raw };
}

/* ---------- 檔案類型 ---------- */
const BAD_EXT = /\.(zip|rar|7z|tar|gz|tgz|bz2|xz|zst|dmg|pkg|mpkg|exe|msi|bat|cmd|com|scr|sh|command|app|jar|apk|ipa|iso|img|js|mjs|vbs|ps1|py|rb|pl|php|deb|rpm|dll|so|dylib|bin|run|appimage|lnk|svg|svgz|html?|xhtml)$/i;
const EXT_KIND = { jpg: 'image', jpeg: 'image', png: 'image', webp: 'image', gif: 'image', heic: 'image', heif: 'image', tif: 'image', tiff: 'image', avif: 'image', bmp: 'image',
  mp4: 'video', mov: 'video', m4v: 'video', webm: 'video', mkv: 'video',
  mp3: 'audio', wav: 'audio', m4a: 'audio', aac: 'audio', flac: 'audio', ogg: 'audio', oga: 'audio', opus: 'audio', aif: 'audio', aiff: 'audio' };
const CT_EXT = { 'image/jpeg': 'jpg', 'image/jpg': 'jpg', 'image/pjpeg': 'jpg', 'image/png': 'png', 'image/webp': 'webp', 'image/gif': 'gif', 'image/heic': 'heic', 'image/heif': 'heif', 'image/tiff': 'tif', 'image/avif': 'avif', 'image/bmp': 'bmp',
  'video/mp4': 'mp4', 'video/quicktime': 'mov', 'video/x-m4v': 'm4v', 'video/webm': 'webm', 'video/x-matroska': 'mkv',
  'audio/mpeg': 'mp3', 'audio/mp3': 'mp3', 'audio/wav': 'wav', 'audio/x-wav': 'wav', 'audio/wave': 'wav', 'audio/vnd.wave': 'wav', 'audio/mp4': 'm4a', 'audio/x-m4a': 'm4a', 'audio/aac': 'aac', 'audio/flac': 'flac', 'audio/x-flac': 'flac', 'audio/ogg': 'ogg', 'audio/opus': 'opus', 'audio/aiff': 'aif', 'audio/x-aiff': 'aif' };
const extOf = p => { const m = /\.([a-z0-9]{1,6})$/i.exec(String(p || '')); return m ? m[1].toLowerCase() : ''; };
/* Content-Type＋網址副檔名 → { kind, ext } 或 { error }：Content-Type 是影像／影片／聲音才收；octet-stream 之類的通用型別要副檔名是影音才收 */
function typeOf(ct, urlPath) {
  const c = String(ct || '').split(';')[0].trim().toLowerCase(), ue = extOf(urlPath);
  if (BAD_EXT.test('.' + ue) && ue) return { error: 'bad_type', what: '.' + ue };
  if (CT_EXT[c]) return { kind: EXT_KIND[CT_EXT[c]], ext: EXT_KIND[ue] === EXT_KIND[CT_EXT[c]] ? (ue === 'jpeg' ? 'jpg' : ue) : CT_EXT[c] };
  if (/^(image|video|audio)\//.test(c)) { if (c === 'image/svg+xml') return { error: 'bad_type', what: c }; if (EXT_KIND[ue] && EXT_KIND[ue] === c.split('/')[0]) return { kind: EXT_KIND[ue], ext: ue }; return { error: 'bad_type', what: c }; }
  if ((!c || c === 'application/octet-stream' || c === 'binary/octet-stream') && EXT_KIND[ue]) return { kind: EXT_KIND[ue], ext: ue };
  return { error: 'bad_type', what: c || '?' };
}
/* 檔頭：壓縮檔／執行檔／網頁就算 Content-Type 寫影像也拒收 */
function magicBad(b) {
  if (!b || b.length < 4) return '';
  const h = b.slice(0, 8).toString('hex'), s = b.slice(0, 64).toString('latin1').trimStart().toLowerCase();
  if (h.startsWith('504b0304') || h.startsWith('526172211a07') || h.startsWith('377abcaf271c') || h.startsWith('1f8b') || h.startsWith('fd377a585a00')) return 'archive';
  if (h.startsWith('4d5a') || h.startsWith('7f454c46') || /^(feedface|feedfacf|cefaedfe|cffaedfe|cafebabe)/.test(h) || s.startsWith('#!')) return 'exec';
  if (s.startsWith('<!doctype') || s.startsWith('<html') || s.startsWith('<?xml') || s.startsWith('<svg')) return 'html';
  return '';
}

/* ---------- 清單 ---------- */
const webDir = proj => path.join(proj, WEB_DIR);
const manFile = proj => path.join(webDir(proj), MAN);
function readMan(proj) { try { const j = JSON.parse(fs.readFileSync(manFile(proj), 'utf8')); if (j && Array.isArray(j.items)) return j; } catch (e) {} return { version: 1, items: [] }; }
function writeMan(proj, m) { fs.mkdirSync(webDir(proj), { recursive: true }); const f = manFile(proj), t = f + '.tmp'; fs.writeFileSync(t, JSON.stringify(m, null, 1)); fs.renameSync(t, f); }
/* 素材出處：需要標示（credit）、沒捨棄的 → <專案>/素材出處.txt（整份照清單重寫，捨棄／復原自動跟著變；給字幕／片尾用） */
function writeCredits(proj, m) {
  const f = path.join(proj, CREDITS), L = (m || readMan(proj)).items.filter(x => x.need_credit && x.status !== 'trashed');
  if (!L.length) { try { fs.unlinkSync(f); } catch (e) {} return 0; }
  const out = ['素材出處（網路素材，依授權需標示；給字幕／片尾用）', ''].concat(L.map(x => '「' + (x.title || x.name) + '」 ' + (x.author || '作者不詳') + '／' + x.license + '／' + (x.page || x.url)));
  fs.writeFileSync(f, out.join('\n') + '\n'); return L.length;
}
const safeName = s => String(s || '').replace(/[\u0000-\u001f<>:"/\\|?*]+/g, '_').replace(/^[.\s]+|[.\s]+$/g, '').slice(0, 80) || 'asset';
function uniq(dir, base, ext) { let n = 1, f = path.join(dir, base + '.' + ext); while (fs.existsSync(f)) f = path.join(dir, base + '_' + (++n) + '.' + ext); return f; }

/* ---------- 每次對話的用量（呼叫端給 sessKey；換對話／換專案換 key） ---------- */
const SESS = { key: null, bytes: 0 };
function sessUse(key) { if (SESS.key !== key) { SESS.key = key; SESS.bytes = 0; } return SESS; }

/* ---------- 下載 ---------- */
function get(u, o, hops) {
  return new Promise((res, rej) => {
    let U; try { U = new URL(u); } catch (e) { return rej(Object.assign(new Error('bad_url'), { code: 'bad_url' })); }
    if (U.protocol !== 'https:' && !(o.allowHttp && U.protocol === 'http:')) return rej(Object.assign(new Error('bad_url'), { code: 'bad_url' }));
    const rq = (U.protocol === 'https:' ? https : http).get(U, { headers: { 'user-agent': 'Atro-asset-fetch/1.0', accept: 'image/*,video/*,audio/*;q=0.9,*/*;q=0.1' }, timeout: LIM.timeout_s * 1000 }, rs => {
      if ([301, 302, 303, 307, 308].includes(rs.statusCode) && rs.headers.location) { rs.resume(); if (hops >= LIM.redirects) return rej(Object.assign(new Error('http'), { code: 'http', what: 'too many redirects' })); return get(new URL(rs.headers.location, U).href, o, hops + 1).then(res, rej); }
      if (rs.statusCode !== 200) { rs.resume(); return rej(Object.assign(new Error('http'), { code: 'http', what: 'HTTP ' + rs.statusCode })); }
      res({ rs, url: U.href });
    });
    rq.on('timeout', () => rq.destroy(Object.assign(new Error('http'), { code: 'http', what: 'timeout' })));
    rq.on('error', e => rej(e.code === 'http' ? e : Object.assign(new Error('http'), { code: 'http', what: String(e.code || e.message || e) })));
  });
}
const fail = (code, x) => Object.assign({ ok: false, code }, x || {});
/* o：{ proj, url, page, author, license, title, guard(p)→bool, allowed(host)→bool, sessKey, direct, by, allowHttp }
   → { ok:true, item, dup? } | { ok:false, code, what?, ... }（code：no_project bad_url license_unknown license_restricted site_not_allowed bad_type too_big session_full guard http） */
async function fetchAsset(o) {
  o = o || {}; const proj = o.proj;
  if (!proj || !fs.existsSync(proj)) return fail('no_project');
  const url = String(o.url || '').trim(), h = hostOf(url);
  if (!h || !/^https?:$/.test((() => { try { return new URL(url).protocol; } catch (e) { return ''; } })())) return fail('bad_url', { what: url });
  const lic = licenseKind(o.license);
  if (lic.kind === 'unknown') return fail('license_unknown', { what: lic.name || '' });
  if (lic.kind === 'restricted') return fail('license_restricted', { what: lic.name });
  const ph = hostOf(o.page);
  if (!hostOk(h) && !(o.allowed && (o.allowed(h) || (ph && hostOk(ph) && siteOf(ph) === siteOf(h)) || (ph && o.allowed(ph) && siteOf(ph) === siteOf(h))))) return fail('site_not_allowed', { what: siteOf(h) });
  if (BAD_EXT.test(new URL(url).pathname)) return fail('bad_type', { what: '.' + extOf(new URL(url).pathname) });
  const maxF = LIM.file_mb * 1048576, S = sessUse(o.sessKey || 'default'), left = LIM.session_mb * 1048576 - S.bytes;
  if (left <= 0) return fail('session_full', { mb: LIM.session_mb });
  let r; try { r = await get(url, o, 0); } catch (e) { return fail(e.code === 'bad_url' ? 'bad_url' : 'http', { what: e.what || String(e.message || e) }); }
  const rs = r.rs, ty = typeOf(rs.headers['content-type'], new URL(r.url).pathname);
  if (ty.error) { rs.resume(); rs.destroy(); return fail('bad_type', { what: ty.what }); }
  const cl = Number(rs.headers['content-length']) || 0;
  if (cl > maxF) { rs.destroy(); return fail('too_big', { mb: LIM.file_mb }); }
  if (cl > left) { rs.destroy(); return fail('session_full', { mb: LIM.session_mb }); }
  const site = siteOf(hostOf(r.url)) || siteOf(h), dir = path.join(webDir(proj), safeName(site));
  if (o.guard && (!o.guard(dir) || !o.guard(path.join(dir, 'x.' + ty.ext)))) { rs.destroy(); return fail('guard'); }
  fs.mkdirSync(dir, { recursive: true });
  const tmp = path.join(webDir(proj), '.dl_' + process.pid + '_' + Date.now() + '.part'), hash = crypto.createHash('sha256');
  let n = 0, head = Buffer.alloc(0), why = null;
  try {
    await new Promise((res, rej) => {
      const ws = fs.createWriteStream(tmp);
      rs.on('data', d => { if (why) return; n += d.length; if (head.length < 64) head = Buffer.concat([head, d]).slice(0, 64);
        if (head.length >= 4 && n === d.length) { const m = magicBad(head); if (m) { why = fail('bad_type', { what: m }); rs.destroy(); ws.destroy(); return res(); } }
        if (n > maxF) { why = fail('too_big', { mb: LIM.file_mb }); rs.destroy(); ws.destroy(); return res(); }
        if (n > left) { why = fail('session_full', { mb: LIM.session_mb }); rs.destroy(); ws.destroy(); return res(); }
        hash.update(d); if (!ws.write(d)) { rs.pause(); ws.once('drain', () => rs.resume()); } });
      rs.on('end', () => { if (!why) ws.end(); }); rs.on('error', e => { if (!why) rej(e); }); rs.on('aborted', () => { if (!why) rej(new Error('aborted')); });
      ws.on('finish', res); ws.on('error', rej);
    });
  } catch (e) { try { fs.unlinkSync(tmp); } catch (x) {} return fail('http', { what: String(e.message || e) }); }
  if (!why) { const m = magicBad(head); if (m) why = fail('bad_type', { what: m }); }
  if (why) { try { fs.unlinkSync(tmp); } catch (x) {} return why; }
  if (!n) { try { fs.unlinkSync(tmp); } catch (x) {} return fail('http', { what: 'empty' }); }
  const sha = hash.digest('hex'), M = readMan(proj), same = M.items.find(x => x.sha256 === sha && x.status !== 'trashed');
  if (same) { try { fs.unlinkSync(tmp); } catch (x) {} return { ok: true, dup: true, item: same }; }   /* 去重：同內容已經有了（不算用量） */
  S.bytes += n;
  const nm0 = decodeURIComponent((new URL(r.url).pathname.split('/').pop() || '')).replace(/\.[a-z0-9]{1,6}$/i, ''), base = safeName(o.title || nm0 || ty.kind);
  const dst = uniq(dir, base, ty.ext);
  if (o.guard && !o.guard(dst)) { try { fs.unlinkSync(tmp); } catch (x) {} return fail('guard'); }
  fs.renameSync(tmp, dst);
  const rel = path.relative(proj, dst).split(path.sep).join('/');
  const item = { id: sha.slice(0, 12), file: rel, name: path.basename(dst), title: String(o.title || '').trim() || path.basename(dst), kind: ty.kind, bytes: n, sha256: sha,
    url, final_url: r.url, page: String(o.page || ''), site: siteName(hostOf(r.url)) || site, author: String(o.author || '').trim(), license: lic.name, license_kind: lic.kind, need_credit: lic.kind === 'credit',
    at: new Date().toISOString(), by: o.by || 'ai', status: o.direct ? 'kept' : 'pending' };
  fs.writeFileSync(dst + '.json', JSON.stringify({ source_url: item.url, final_url: item.final_url, source_page: item.page, author: item.author, license: item.license, license_kind: item.license_kind, need_credit: item.need_credit, fetched_at: item.at, sha256: sha, bytes: n }, null, 1));
  M.items.push(item); writeMan(proj, M); writeCredits(proj, M);
  return { ok: true, item };
}

/* ---------- 待確認：保留／捨棄 ---------- */
function setStatus(proj, id, status) {
  const M = readMan(proj), it = M.items.find(x => x.id === id); if (!it) return { ok: false, code: 'not_found' };
  if (status === 'trashed' && it.status !== 'trashed') {   /* 捨棄＝搬到 網路素材/_垃圾桶/（檔案＋旁邊的 .json） */
    const src = path.join(proj, it.file), td = path.join(webDir(proj), TRASH); fs.mkdirSync(td, { recursive: true });
    const dst = uniq(td, path.basename(it.file).replace(/\.[^.]+$/, ''), extOf(it.file) || 'bin');
    try { fs.renameSync(src, dst); } catch (e) {} try { fs.renameSync(src + '.json', dst + '.json'); } catch (e) {}
    it.trash_file = path.relative(proj, dst).split(path.sep).join('/'); it.was = it.status;
  } else if (status !== 'trashed' && it.status === 'trashed' && it.trash_file) {   /* 從垃圾桶救回 */
    const src = path.join(proj, it.trash_file), dst = path.join(proj, it.file); fs.mkdirSync(path.dirname(dst), { recursive: true });
    try { fs.renameSync(src, dst); } catch (e) {} try { fs.renameSync(src + '.json', dst + '.json'); } catch (e) {} delete it.trash_file; delete it.was;
  }
  it.status = status; it.decided_at = new Date().toISOString(); writeMan(proj, M); writeCredits(proj, M);
  return { ok: true, item: it };
}
/* project.json media.extra：保留的網路素材加進素材庫（同 cam_override --add-media 的寫法；圖片也收，短片素材庫認得）；捨棄時拿掉 */
function mediaExtra(proj, abs, on) {
  const pj = path.join(proj, 'project.json'); let P; try { P = JSON.parse(fs.readFileSync(pj, 'utf8')); } catch (e) { return false; }
  const md = P.media = P.media || {}, ex = md.extra = md.extra || [], fw = String(abs).replace(/\\/g, '/'), eq = x => String(x).replace(/\\/g, '/').toLowerCase() === fw.toLowerCase();
  if (on) { if (!ex.some(eq)) ex.push(fw); if (md.exclude) { md.exclude = md.exclude.filter(x => !eq(x)); if (!md.exclude.length) delete md.exclude; } md.added = true; }
  else { md.extra = ex.filter(x => !eq(x)); if (!md.extra.length) delete md.extra; }
  require('./autosave.js').writeAtomic(pj, JSON.stringify(P, null, 1)); return true;
}
/* AI 回合復原（main.js aiUndo）：清單已寫回 AI 之前的內容 → 這回合新抓、清單裡已經沒有的檔搬進垃圾桶（不直接刪） */
function undoOrphans(proj, beforeText, afterText) {
  const J = s => { try { return (JSON.parse(s) || {}).items || []; } catch (e) { return []; } };
  const had = new Set(J(beforeText).map(x => x.file)), moved = [];
  for (const it of J(afterText)) { if (had.has(it.file) || it.status === 'trashed') continue; const src = path.join(proj, it.file); if (!fs.existsSync(src)) continue;
    const td = path.join(webDir(proj), TRASH); fs.mkdirSync(td, { recursive: true }); const dst = uniq(td, path.basename(it.file).replace(/\.[^.]+$/, ''), extOf(it.file) || 'bin');
    try { fs.renameSync(src, dst); moved.push(it.file); } catch (e) {} try { fs.renameSync(src + '.json', dst + '.json'); } catch (e) {} }
  return moved;
}
function list(proj) { const M = readMan(proj); return M.items.filter(x => x.status !== 'trashed').map(x => Object.assign({ path: path.join(proj, x.file).replace(/\\/g, '/') }, x)); }

module.exports = { CFG, LIM, HOSTS, WEB_DIR, MAN, CREDITS, TRASH, hostOf, hostOk, siteOf, allowRules, licenseKind, typeOf, magicBad, fetchAsset, setStatus, mediaExtra, undoOrphans, list, readMan, writeCredits, _sess: SESS };
