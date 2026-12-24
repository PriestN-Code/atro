/* macfloor（2026-12-08）：Mac 最低系統版本（地板）的單一來源＋打包閘門。
   - 地板值：desktop/package.json 的 "macosFloor"（例 "15.0"）。Info.plist 的 LSMinimumSystemVersion 由 after_pack.js 用同一個值寫入；App 內安裝精靈也讀它（main.js）。
   - scanTree(dir)：掃資料夾裡每個 Mach-O（含 fat／universal 各切片）讀 LC_BUILD_VERSION／LC_VERSION_MIN_MACOSX 的 minos，直接讀檔頭，不靠 vtool／otool。
   - gate(dir, floor)：任何一個 macOS minos > floor ＝ 失敗並列出（打包中止，不出貨）。
   CLI：node desktop/scripts/macos_floor.js <資料夾或 .app> [地板，預設讀 package.json]   → 列出超標檔，超標時結束碼 1；--all 列出全部 */
const fs = require('fs');
const path = require('path');

const LC_VERSION_MIN_MACOSX = 0x24, LC_BUILD_VERSION = 0x32, PLATFORM_MACOS = 1, PLATFORM_MACCATALYST = 6;

function floorValue(pkgPath) {
  const p = pkgPath || path.join(__dirname, '..', 'package.json');
  const v = JSON.parse(fs.readFileSync(p, 'utf8')).macosFloor;
  if (!/^\d+\.\d+(\.\d+)?$/.test(String(v || ''))) throw new Error('package.json 缺 macosFloor（例 "15.0"）：' + p);
  return String(v);
}
function verStr(n) { const a = n >>> 16, b = (n >>> 8) & 0xff, c = n & 0xff; return a + '.' + b + (c ? '.' + c : ''); }
function verCmp(a, b) { const x = String(a).split('.').map(Number), y = String(b).split('.').map(Number); for (let i = 0; i < 3; i++) { const d = (x[i] || 0) - (y[i] || 0); if (d) return d < 0 ? -1 : 1; } return 0; }

function readAt(fd, off, len) { const b = Buffer.alloc(len); const n = fs.readSync(fd, b, 0, len, off); return n === len ? b : b.subarray(0, n); }
/* 一個 thin Mach-O 切片 → { minos, platform, cmd } 或 null（沒有版本指令） */
function sliceInfo(fd, off) {
  const h = readAt(fd, off, 32); if (h.length < 28) return null;
  const m = h.readUInt32LE(0); let le;
  if (m === 0xfeedfacf || m === 0xfeedface) le = true; else if (m === 0xcffaedfe || m === 0xcefaedfe) le = false; else return null;
  const u32 = (b, o) => le ? b.readUInt32LE(o) : b.readUInt32BE(o);
  const is64 = m === 0xfeedfacf || m === 0xcffaedfe, ncmds = u32(h, 16), size = u32(h, 20), hs = is64 ? 32 : 28;
  if (size > 16 << 20 || ncmds > 100000) return null;
  const c = readAt(fd, off + hs, size); let p = 0, best = null;
  for (let i = 0; i < ncmds && p + 8 <= c.length; i++) {
    const cmd = u32(c, p), cs = u32(c, p + 4); if (cs < 8) break;
    if (cmd === LC_BUILD_VERSION && p + 12 <= c.length) { const plat = u32(c, p + 8), mn = u32(c, p + 12); if (plat === PLATFORM_MACOS || plat === PLATFORM_MACCATALYST || !best) best = { minos: verStr(mn), platform: plat, cmd: 'LC_BUILD_VERSION' }; if (plat === PLATFORM_MACOS) break; }
    else if (cmd === LC_VERSION_MIN_MACOSX && p + 12 <= c.length) { best = { minos: verStr(u32(c, p + 8)), platform: PLATFORM_MACOS, cmd: 'LC_VERSION_MIN_MACOSX' }; break; }
    p += cs;
  }
  return best;
}
/* 檔案 → null（不是 Mach-O）或 [{ arch, minos, platform }]；fat 檔每個切片一筆 */
function machoInfo(file) {
  let fd; try { fd = fs.openSync(file, 'r'); } catch (e) { return null; }
  try {
    const h = readAt(fd, 0, 8); if (h.length < 8) return null;
    const m = h.readUInt32BE(0);
    if (m === 0xcafebabe || m === 0xcafebabf) {   /* fat；Java .class 也是 cafebabe，靠切片數（class 檔這格是版號 ≥45）分 */
      const n = h.readUInt32BE(4); if (n === 0 || n > 20) return null;
      const w = m === 0xcafebabf ? 32 : 20, t = readAt(fd, 8, n * w), out = [];
      for (let i = 0; i < n; i++) {
        const cpu = t.readUInt32BE(i * w), off = m === 0xcafebabf ? Number(t.readBigUInt64BE(i * w + 8)) : t.readUInt32BE(i * w + 8);
        const s = sliceInfo(fd, off); out.push(Object.assign({ arch: archName(cpu) }, s || { minos: null }));
      }
      return out;
    }
    const le = h.readUInt32LE(0);
    if (le !== 0xfeedfacf && le !== 0xfeedface && m !== 0xfeedfacf && m !== 0xfeedface) return null;
    const cpu = (le === 0xfeedfacf || le === 0xfeedface) ? h.readUInt32LE(4) : h.readUInt32BE(4);
    return [Object.assign({ arch: archName(cpu) }, sliceInfo(fd, 0) || { minos: null })];
  } finally { fs.closeSync(fd); }
}
function archName(cpu) { return ({ 0x0100000c: 'arm64', 0x01000007: 'x86_64', 7: 'i386', 12: 'arm', 0x0200000c: 'arm64_32' })[cpu >>> 0] || ('cpu' + cpu); }

/* 掃整棵樹（不跟符號連結，避免重複與跳出 App）→ [{ file, rel, slices, minos（各 macOS 切片最大值） }] */
function scanTree(root) {
  const out = [];
  const walk = d => {
    let es; try { es = fs.readdirSync(d, { withFileTypes: true }); } catch (e) { return; }
    for (const e of es) {
      const p = path.join(d, e.name);
      if (e.isSymbolicLink()) continue;
      if (e.isDirectory()) { walk(p); continue; }
      if (!e.isFile()) continue;
      const s = machoInfo(p); if (!s) continue;
      const mac = s.filter(x => x.minos && (x.platform === PLATFORM_MACOS || x.platform === PLATFORM_MACCATALYST));
      const minos = mac.reduce((a, x) => !a || verCmp(x.minos, a) > 0 ? x.minos : a, null);
      out.push({ file: p, rel: path.relative(root, p), slices: s, minos });
    }
  };
  const st = fs.statSync(root); if (st.isDirectory()) walk(root); else { const s = machoInfo(root); if (s) out.push({ file: root, rel: path.basename(root), slices: s, minos: s.reduce((a, x) => x.minos && (!a || verCmp(x.minos, a) > 0) ? x.minos : a, null) }); }
  return out;
}
/* 閘門：→ { ok, floor, total, over:[{rel,minos}], max } */
function gate(root, floor) {
  const all = scanTree(root), over = all.filter(x => x.minos && verCmp(x.minos, floor) > 0).map(x => ({ rel: x.rel, minos: x.minos }));
  const max = all.reduce((a, x) => x.minos && (!a || verCmp(x.minos, a) > 0) ? x.minos : a, null);
  return { ok: !over.length, floor, total: all.length, over, max, all };
}
function gateText(r) {
  if (r.ok) return 'macOS 地板閘門通過：' + r.total + ' 個 Mach-O，最高 minos ' + r.max + ' ≤ 宣告 ' + r.floor;
  return 'macOS 地板閘門失敗：' + r.over.length + ' 個 Mach-O 的最低系統版本高於宣告 ' + r.floor + '（App 在 ' + r.floor + ' 會載入失敗）：\n' + r.over.map(x => '  ' + x.minos + '  ' + x.rel).join('\n');
}
/* Info.plist 的 LSMinimumSystemVersion：有就改、沒有就加（XML plist，electron-builder 產的就是 XML） */
function setPlistMin(plistPath, floor) {
  let t = fs.readFileSync(plistPath, 'utf8');
  if (!/^\s*<\?xml|<plist/.test(t)) throw new Error('Info.plist 不是 XML 格式：' + plistPath);
  const re = /(<key>LSMinimumSystemVersion<\/key>\s*<string>)[^<]*(<\/string>)/;
  t = re.test(t) ? t.replace(re, '$1' + floor + '$2') : t.replace(/<dict>/, '<dict>\n    <key>LSMinimumSystemVersion</key>\n    <string>' + floor + '</string>');
  fs.writeFileSync(plistPath, t);
  return plistMin(plistPath);
}
function plistMin(plistPath) { const m = fs.readFileSync(plistPath, 'utf8').match(/<key>LSMinimumSystemVersion<\/key>\s*<string>([^<]*)<\/string>/); return m ? m[1] : null; }

module.exports = { floorValue, verStr, verCmp, machoInfo, scanTree, gate, gateText, setPlistMin, plistMin };

if (require.main === module) {
  const a = process.argv.slice(2), all = a.includes('--all'), pos = a.filter(x => !x.startsWith('--'));
  if (!pos[0]) { console.error('用法：node macos_floor.js <資料夾或 .app> [地板] [--all]'); process.exit(2); }
  const floor = pos[1] || floorValue(), r = gate(pos[0], floor);
  if (all) for (const x of r.all.sort((p, q) => verCmp(q.minos || '0', p.minos || '0'))) console.log((x.minos || '-').padEnd(8), x.rel);
  console.log(gateText(r));
  process.exit(r.ok ? 0 : 1);
}
