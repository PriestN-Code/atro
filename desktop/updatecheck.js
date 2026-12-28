/* updatecheck.js —— C1：有新版通知（不自動下載、不自動安裝）。純 Node、不碰 Electron；main.js 接線，tests/test_updatecheck.js 用假伺服器測。
   流程：查 <發佈倉庫>/releases/latest（GitHub API，不用登入）→ 比 build/version.json 的版本 → 較新才回 { update:true, ... }。
   版本比較：「主版號.次版號.修訂-建置號」。0.5.87-41 < 0.5.87-42 < 0.5.88；沒寫建置號＝0（0.5.87 < 0.5.87-1）；開頭 v 忽略；
   其他寫法（beta、日期）→ 不能比，一律當「沒有新版」（寧可不通知，不誤報）。
   查不到（私人倉庫 404、斷網、逾時、回應壞掉）一律安靜略過：回 { update:false, why }，由呼叫端決定要不要告訴使用者（手動檢查才說）。 */
'use strict';
const https = require('https'), http = require('http');

function parseVer(s) {
  const m = /^\s*v?(\d+)\.(\d+)\.(\d+)(?:-(\d+))?\s*$/i.exec(String(s == null ? '' : s));
  return m ? [Number(m[1]), Number(m[2]), Number(m[3]), m[4] == null ? 0 : Number(m[4])] : null;
}
/* a、b 任一不能比＝null；否則 -1／0／1 */
function cmpVer(a, b) {
  const x = parseVer(a), y = parseVer(b); if (!x || !y) return null;
  for (let i = 0; i < 4; i++) if (x[i] !== y[i]) return x[i] < y[i] ? -1 : 1;
  return 0;
}

/* brand.json 的 update_repo：'https://github.com/擁有者/倉庫'、'github.com/擁有者/倉庫' 或 '擁有者/倉庫' → { owner, repo, html }；不合格式 → null */
function parseRepo(u) {
  const m = /^\s*(?:https?:\/\/)?(?:www\.)?(?:github\.com\/)?([\w.-]+)\/([\w.-]+?)(?:\.git)?\/?\s*$/i.exec(String(u || ''));
  return m ? { owner: m[1], repo: m[2], html: 'https://github.com/' + m[1] + '/' + m[2] } : null;
}

/* 公開倉庫網址還沒定（brand.json public_repo 仍是 OWNER_TODO 占位）或留空＝不當成真的倉庫：不發請求、不顯示回報鈕 */
const isPlaceholder = u => !parseRepo(u) || /OWNER_TODO/i.test(String(u));

/* 問題回報：開公開倉庫的「新增 Issue」頁，標題與內文帶進網址（使用者在 GitHub 上看得到、改得了、按了才送）。
   網址整體限 6000 字內（瀏覽器與 GitHub 對長網址會截斷）；超過就砍內文尾端。占位／格式不對 → ''。 */
function issueUrl(repo, title, body) {
  if (isPlaceholder(repo)) return '';
  const R = parseRepo(repo), base = R.html + '/issues/new?title=', enc = encodeURIComponent;
  let t = String(title || '').replace(/\s+/g, ' ').trim().slice(0, 100), b = String(body || '');
  const mk = () => base + enc(t) + '&body=' + enc(b);
  let u = mk(); while (u.length > 6000 && b.length > 50) { b = b.slice(0, Math.floor(b.length * 0.8)); u = mk(); }
  return u;
}

/* 更新摘要：release body 去掉 markdown 標記後的前 maxLines 行（空行略過）、每行最多 maxChars 字 */
function summarize(body, maxLines, maxChars) {
  maxLines = maxLines || 6; maxChars = maxChars || 100;
  const out = [];
  for (let line of String(body || '').replace(/\r/g, '').split('\n')) {
    line = line.replace(/^\s{0,3}#{1,6}\s*/, '').replace(/^\s*[-*+]\s+/, '・').replace(/[*_`]/g, '').replace(/\[([^\]]*)\]\([^)]*\)/g, '$1').trim();
    if (!line) continue;
    out.push(line.length > maxChars ? line.slice(0, maxChars - 1) + '…' : line);
    if (out.length >= maxLines) break;
  }
  return out;
}

/* 只接受 http(s) 的下載頁，避免 release 內容塞怪連結被 shell.openExternal 打開 */
const safeUrl = u => /^https?:\/\//i.test(String(u || '')) ? String(u) : '';

/* 倉庫改名或搬家後 GitHub 會回 301 指到新位置：跟過去，最多 3 次，只跟同一台（協定、主機、埠都一樣），指到別處＝略過 */
const HOPS = 3;
function hopUrl(from, loc) { try { const a = new URL(from), b = new URL(String(loc || ''), a); return loc && a.origin === b.origin ? b.href : ''; } catch (e) { return ''; } }
function getJson(url, opt, hop) {
  opt = opt || {}; hop = hop || 0;
  return new Promise(resolve => {
    let done = false; const fin = r => { if (!done) { done = true; resolve(r); } };
    try {
      const lib = /^http:/i.test(url) ? http : https;
      const req = lib.get(url, { headers: { 'User-Agent': opt.ua || 'Atro-update-check', Accept: 'application/vnd.github+json' }, timeout: opt.timeout || 8000 }, res => {
        if ([301, 302, 307, 308].includes(res.statusCode)) {
          res.resume(); const to = hop < HOPS ? hopUrl(url, res.headers.location) : '';
          return to ? getJson(to, opt, hop + 1).then(fin) : fin({ ok: false, status: res.statusCode, why: 'redirect' });
        }
        if (res.statusCode !== 200) { res.resume(); return fin({ ok: false, status: res.statusCode, why: 'http' + res.statusCode }); }
        let n = 0; const bufs = [];
        res.on('data', d => { n += d.length; if (n > 512 * 1024) { req.destroy(); fin({ ok: false, why: 'toolarge' }); } else bufs.push(d); });
        res.on('end', () => { try { fin({ ok: true, json: JSON.parse(Buffer.concat(bufs).toString('utf8')) }); } catch (e) { fin({ ok: false, why: 'badjson' }); } });
        res.on('error', () => fin({ ok: false, why: 'neterr' }));
      });
      req.on('timeout', () => { req.destroy(); fin({ ok: false, why: 'timeout' }); });
      req.on('error', () => fin({ ok: false, why: 'neterr' }));
    } catch (e) { fin({ ok: false, why: 'neterr' }); }
  });
}

/* 查一次。opt：{ repo（update_repo 欄位）, current（目前版本）, api（API 根網址，預設 https://api.github.com；測試指向假伺服器）, timeout } */
async function check(opt) {
  const R = parseRepo(opt && opt.repo); if (!R || (isPlaceholder(opt.repo) && !opt.api)) return { update: false, why: 'norepo' };   /* 占位倉庫不發請求；測試指向假伺服器（opt.api）時照常查 */
  const api = String((opt && opt.api) || 'https://api.github.com').replace(/\/+$/, '');
  const r = await getJson(api + '/repos/' + R.owner + '/' + R.repo + '/releases/latest', opt);
  if (!r.ok) return { update: false, why: r.why };
  const j = r.json || {}, tag = j.tag_name || j.name || '';
  const c = cmpVer(tag, opt.current);
  if (c === null) return { update: false, why: 'unparsable', latest: String(tag) };
  const ver = String(tag).replace(/^v/i, '').trim();
  if (c <= 0) return { update: false, why: c === 0 ? 'same' : 'older', latest: ver };
  return { update: true, latest: ver, notes: summarize(j.body), url: safeUrl(j.html_url) || (R.html + '/releases/latest'), name: String(j.name || '') };
}

/* 啟動自動查要不要做：設定開著（預設開）、距上次查超過 24 小時；上次時間在未來（改過系統時間）也算該查 */
function dueNow(S, now) {
  now = now == null ? Date.now() : now;
  if (S && S.update_check === false) return false;
  const last = Number(S && S.update_last) || 0;
  return !(last && last <= now && now - last < 24 * 3600 * 1000);
}
/* 自動查到的新版要不要打擾：使用者按過〔略過此版〕的那一版就不再提（再更新一版會再提）；手動檢查不看這個 */
function skipped(S, ver) { return !!(S && S.update_skip) && cmpVer(S.update_skip, ver) === 0; }

module.exports = { parseVer, cmpVer, parseRepo, isPlaceholder, issueUrl, summarize, safeUrl, check, dueNow, skipped };
