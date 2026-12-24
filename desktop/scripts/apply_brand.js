#!/usr/bin/env node
/* apply_brand（brand118，2026-11-22 作者定名 Atro）：打包前跑。brand.json 是軟體名稱／圖示的唯一來源，
   這支把它寫進 package.json（productName、description）與 electron-builder.yml／electron-builder.allinone.yml
   （productName、mac.executableName、mac.artifactName、dmg.title、nsis.shortcutName、麥克風權限說明），
   並從 icon_source（1024×1024 PNG）產生 build/icon.png／icon.icns（Mac：內容 824／1024 留邊）與 build/icon.ico（Windows：滿版）。
   不動：專案檔格式、設定鍵名。（rename14：bundle id 已改 tw.atro.app；資料夾改 Atro，首次啟動自動搬舊的「剪輯指令台」；Windows 安裝識別 nsis.guid 固定為舊值。）
   用法：node scripts/apply_brand.js [--no-icons]   （可重複執行；內容沒變就不改檔） */
'use strict';
const fs = require('fs'), path = require('path'), os = require('os'), { execFileSync } = require('child_process');
const D = path.join(__dirname, '..'), ROOT = path.join(D, '..');
const B = JSON.parse(fs.readFileSync(path.join(ROOT, 'brand.json'), 'utf8'));
const NAME = String(B.name || B.name_zh || '').trim();
if (!NAME || /[\\/:*?"<>|]/.test(NAME)) { console.error('brand.json 的 name 空白或含不能當檔名的字元'); process.exit(1); }
const ZH = String(B.name_zh || '').trim();
const wr = (f, t) => { const o = fs.existsSync(f) ? fs.readFileSync(f, 'utf8') : null; if (o !== t) { fs.writeFileSync(f, t); console.log('更新 ' + path.relative(ROOT, f)); } };

// package.json
{ const f = path.join(D, 'package.json'), j = JSON.parse(fs.readFileSync(f, 'utf8'));
  j.productName = NAME; j.description = NAME + (ZH && ZH !== NAME ? ' ' + ZH : '') + ' 剪輯軟體';
  j.scripts = Object.assign({ 'apply-brand': 'node scripts/apply_brand.js', prebuild: 'node scripts/apply_brand.js' }, j.scripts || {});
  wr(f, JSON.stringify(j, null, 1) + '\n'); }

// electron-builder（只改「名稱欄位」的行，不依賴舊名稱）
const edit = (f, rules) => { if (!fs.existsSync(f)) return; let t = fs.readFileSync(f, 'utf8'); for (const [re, rep] of rules) t = t.replace(re, rep); wr(f, t); };
edit(path.join(D, 'electron-builder.yml'), [
  [/^productName:.*$/m, 'productName: ' + NAME],
  [/^(  executableName:)[^#\n]*?(\s*#|$)/m, '$1 ' + NAME + '      #'],
  [/^(  artifactName:) .*-\$\{version\}-mac-\$\{arch\}\.\$\{ext\}/m, '$1 ' + NAME + '-${version}-mac-${arch}.${ext}'],
  [/^(  title:) .*\$\{version\}\s*$/m, '$1 ' + NAME + ' ${version}'],
  [/^(  shortcutName:).*$/m, '$1 ' + NAME],
  [/(NSMicrophoneUsageDescription: ")[^"]*?( 錄旁白時需要使用麥克風。")/, '$1' + NAME + '$2'],
  [/(NSCameraUsageDescription: ")[^"]*?( 錄影（口白加影像）時需要使用相機。")/, '$1' + NAME + '$2'],
]);
edit(path.join(D, 'electron-builder.allinone.yml'), [
  [/^(  artifactName:) .*-\$\{version\}-allinone-mac-\$\{arch\}\.\$\{ext\}/m, '$1 ' + NAME + '-${version}-allinone-mac-${arch}.${ext}'],
  [/^(  title:) .*\$\{version\} 全包版/m, '$1 ' + NAME + ' ${version} 全包版'],
]);

// 圖示
if (!process.argv.includes('--no-icons')) {
  const src = path.resolve(ROOT, B.icon_source || 'docs/images/logo_source_1024.png'), out = path.join(D, 'build');
  if (!fs.existsSync(src)) { console.error('找不到 icon_source：' + src); process.exit(1); }
  if (process.platform !== 'darwin') { console.log('非 macOS：略過圖示產生（icns／ico 要在 Mac 上跑）'); process.exit(0); }
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'brandicon-'));
  // 1) Mac 版：1024 畫布、內容 824（Apple 圖示範本留邊），透明底（CoreGraphics；沒有 PIL 也能跑）
  const swiftSrc = 'import AppKit\nlet a = CommandLine.arguments\nguard let img = NSImage(contentsOfFile: a[1]) else { exit(1) }\nlet S = 1024.0, C = 824.0, o = (S - C) / 2\nlet rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: 1024, pixelsHigh: 1024, bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!\nNSGraphicsContext.saveGraphicsState()\nNSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)\nNSGraphicsContext.current?.imageInterpolation = .high\nimg.draw(in: NSRect(x: o, y: o, width: C, height: C), from: .zero, operation: .sourceOver, fraction: 1)\nNSGraphicsContext.restoreGraphicsState()\ntry! rep.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: a[2]))\n';
  fs.writeFileSync(path.join(tmp, 'pad.swift'), swiftSrc);
  const mac = path.join(tmp, 'mac1024.png');
  execFileSync('swift', [path.join(tmp, 'pad.swift'), src, mac], { stdio: 'inherit' });
  fs.copyFileSync(mac, path.join(out, 'icon.png')); console.log('更新 desktop/build/icon.png');
  // 2) icns：iconset 各尺寸（sips 縮放）→ iconutil
  const set = path.join(tmp, 'icon.iconset'); fs.mkdirSync(set);
  for (const [n, px] of [['16', 16], ['16@2x', 32], ['32', 32], ['32@2x', 64], ['128', 128], ['128@2x', 256], ['256', 256], ['256@2x', 512], ['512', 512], ['512@2x', 1024]])
    execFileSync('sips', ['-z', px, px, mac, '--out', path.join(set, 'icon_' + (n.includes('@') ? n.replace('@2x', '') + 'x' + n.replace('@2x', '') : n + 'x' + n) + (n.includes('@') ? '@2x' : '') + '.png')], { stdio: 'ignore' });
  execFileSync('iconutil', ['-c', 'icns', set, '-o', path.join(out, 'icon.icns')]); console.log('更新 desktop/build/icon.icns');
  // 3) ico：滿版（來源直接縮），內嵌 PNG 的多尺寸 ICO
  const sizes = [16, 32, 48, 64, 128, 256], imgs = sizes.map(px => { const f = path.join(tmp, 'w' + px + '.png'); execFileSync('sips', ['-z', px, px, src, '--out', f], { stdio: 'ignore' }); return fs.readFileSync(f); });
  const head = Buffer.alloc(6 + 16 * sizes.length); head.writeUInt16LE(1, 2); head.writeUInt16LE(sizes.length, 4);
  let off = head.length; sizes.forEach((px, i) => { const p = 6 + 16 * i; head[p] = px === 256 ? 0 : px; head[p + 1] = px === 256 ? 0 : px; head.writeUInt16LE(1, p + 4); head.writeUInt16LE(32, p + 6); head.writeUInt32LE(imgs[i].length, p + 8); head.writeUInt32LE(off, p + 12); off += imgs[i].length; });
  fs.writeFileSync(path.join(out, 'icon.ico'), Buffer.concat([head, ...imgs])); console.log('更新 desktop/build/icon.ico');
  fs.rmSync(tmp, { recursive: true, force: true });
}
