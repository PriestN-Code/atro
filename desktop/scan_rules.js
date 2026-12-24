/* flow92：素材掃描規則（JS 端）。規則唯一一份在 core/scan_rules.json（Python 端 core/common.py scan_media 讀同一個檔），這裡只實作走訪。
   main.js 啟動時 load(…/core/scan_rules.json)；測試（tests/test_flow92.py）用 `node desktop/scan_rules.js <資料夾> <talk|reel>` 印出掃描結果，跟 Python 比對。 */
const fs = require('fs'), path = require('path');
let R = null;
function load(file) { R = JSON.parse(fs.readFileSync(file || path.join(__dirname, '..', 'core', 'scan_rules.json'), 'utf8')); return R; }
const rules = () => R || load();
const mk = a => new Set(a);
function ext(mode) { const m = rules()[mode === 'reel' ? 'reel' : 'talk']; return { video: mk(m.video), audio: mk(m.audio), image: mk(m.image) }; }
function unsupInfo(e, mode) { const u = rules().unsupported; return u.common[e] || (mode !== 'reel' ? u.talk_only[e] : null) || null; }
const extOf = n => { const i = n.lastIndexOf('.'); return i <= 0 ? '' : n.slice(i).toLowerCase(); };
function relKey(rel) { const s = String(rel || '').replace(/\\/g, '/').normalize('NFC'); return process.platform === 'win32' ? s.toLowerCase() : s; }   /* L24：跟 Python common.rel_key 同一套 */
function cardOk(low) {
  const r = rules();
  for (let i = 0; i < low.length; i++) {
    const sub = low.slice(i);
    if (r.card_dir_suffix.some(s => sub[0].endsWith(s))) return true;
    for (const c of r.card_paths) { const n = Math.min(sub.length, c.length); if (sub.slice(0, n).join('/') === c.slice(0, n).join('/')) return true; }
  }
  return false;
}
function dirOk(parts, hasProject) {   /* parts＝相對素材根的各層資料夾名（不含根） */
  const r = rules(), low = parts.map(s => s.toLowerCase()), name = low[low.length - 1];
  if (name.startsWith('.') || r.skip_dirs.includes(name)) return false;
  if (hasProject && r.project_skip_dirs.includes(name)) return false;
  if (r.skip_ext.some(s => name.endsWith(s))) return false;
  if (low.length >= 2 && (r.proxy_under[low[low.length - 2]] || []).includes(name)) return false;
  return low.length <= r.max_depth || cardOk(low);
}
function classify(name, mode) {   /* → { kind, ext, what?, hint? }｜null（不是媒體／要略過） */
  const e = extOf(name), X = ext(mode);
  if (name.startsWith('.') || rules().skip_ext.includes(e)) return null;
  if (X.video.has(e)) return { kind: 'video', ext: e };
  if (X.audio.has(e)) return { kind: 'audio', ext: e };
  if (X.image.has(e)) return { kind: 'image', ext: e };
  const w = unsupInfo(e, mode); return w ? { kind: 'unsup', ext: e, what: w[0], hint: w[1] } : null;
}
async function listMedia(root, mode, only) {   /* 非同步走訪（不卡 UI）；回 [{ rel, kind, ext, … }]，順序跟 Python scan_media 相同（檔先、再子資料夾，各自排序） */
  const out = [];
  if (!root) return out;
  if (Array.isArray(only)) { for (const rel of [...only].map(x => String(x).replace(/\\/g, '/')).sort()) { try { if (!(await fs.promises.stat(path.join(root, rel))).isFile()) continue; } catch (e) { continue; } const c = classify(rel.split('/').pop(), mode); if (c) out.push(Object.assign({ rel }, c)); } return out; }
  const walk = async (d, parts) => {
    let ents; try { ents = await fs.promises.readdir(d, { withFileTypes: true }); } catch (e) { return; }
    ents.sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
    const hasProj = ents.some(x => x.name === 'project.json'), subs = [];
    for (const x of ents) {
      let isDir = x.isDirectory(), isFile = x.isFile();
      if (x.isSymbolicLink()) { try { const st = await fs.promises.stat(path.join(d, x.name)); isDir = st.isDirectory(); isFile = st.isFile(); } catch (e) { continue; } }
      if (isDir) subs.push(x.name); else if (isFile) { const c = classify(x.name, mode); if (c) out.push(Object.assign({ rel: parts.concat([x.name]).join('/') }, c)); }
    }
    for (const n of subs) if (dirOk(parts.concat([n]), hasProj)) await walk(path.join(d, n), parts.concat([n]));
  };
  await walk(root, []); return out;
}
function listMediaSync(root, mode, only) {   /* 同上的同步版（素材庫、拖檔展開用；規則同一份） */
  const out = [];
  if (!root) return out;
  if (Array.isArray(only)) { for (const rel of [...only].map(x => String(x).replace(/\\/g, '/')).sort()) { try { if (!fs.statSync(path.join(root, rel)).isFile()) continue; } catch (e) { continue; } const c = classify(rel.split('/').pop(), mode); if (c) out.push(Object.assign({ rel }, c)); } return out; }
  const walk = (d, parts) => {
    let ents; try { ents = fs.readdirSync(d, { withFileTypes: true }); } catch (e) { return; }
    ents.sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
    const hasProj = ents.some(x => x.name === 'project.json'), subs = [];
    for (const x of ents) {
      let isDir = x.isDirectory(), isFile = x.isFile();
      if (x.isSymbolicLink()) { try { const st = fs.statSync(path.join(d, x.name)); isDir = st.isDirectory(); isFile = st.isFile(); } catch (e) { continue; } }
      if (isDir) subs.push(x.name); else if (isFile) { const c = classify(x.name, mode); if (c) out.push(Object.assign({ rel: parts.concat([x.name]).join('/') }, c)); }
    }
    for (const n of subs) if (dirOk(parts.concat([n]), hasProj)) walk(path.join(d, n), parts.concat([n]));
  };
  walk(root, []); return out;
}
module.exports = { listMediaSync, load, rules, ext, classify, dirOk, listMedia, relKey, unsupInfo };
if (require.main === module) { const [d, m, sync] = process.argv.slice(2); load(); (sync === 'sync' ? Promise.resolve(listMediaSync(d, m || 'talk')) : listMedia(d, m || 'talk')).then(r => process.stdout.write(JSON.stringify(r.map(x => [x.rel, x.kind])))); }
