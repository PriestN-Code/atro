// 打包前檢查：專案設定模板的 inline script 能不能解析（模板常被一行式註解弄壞）。node desktop/check_template.js
// 2026-11-03：連 export.html、reel.html 的 inline script 與 reel/*.js、audit*.js 一起檢查（這些檔打包後才會被載入，少包或壞掉在開發模式看不出來）。
const fs = require('fs'), path = require('path');
const f = path.join(__dirname, '..', 'core', 'logic_console.v3.template.html');
const s = fs.readFileSync(f, 'utf8'); const re = /<script(?:[^>]*)>([\s\S]*?)<\/script>/g; let m, n = 0, bad = 0, warn = 0;
while ((m = re.exec(s))) { n++; const js = m[1]; if (/^\s*[\[{]/.test(js) || /type="application\/json"/.test(m[0])) continue; try { new Function(js); } catch (e) { bad++; console.log('模板 script', n, '語法錯誤：', e.message); } }
for (const p of ['preview.html', 'side.html', 'envcheck.html', 'setup.html', 'export.html', 'reel.html']) {
  const fp = path.join(__dirname, p); if (!fs.existsSync(fp)) { console.log(p, '不存在（略過）'); continue; }
  const h = fs.readFileSync(fp, 'utf8'); const re2 = /<script(?:[^>]*)>([\s\S]*?)<\/script>/g; let k;
  while ((k = re2.exec(h))) { if (/src=/.test(k[0])) { const src = (k[0].match(/src="([^"]+)"/) || [])[1]; if (src && !/^(https?:|node_modules\/)/.test(src) && !fs.existsSync(path.join(__dirname, src))) { bad++; console.log(p, '引用的檔不存在：', src); } continue; } try { new Function(k[1]); } catch (e) { bad++; console.log(p, '語法錯誤：', e.message); } }
}
const jsFiles = ['main.js', 'preload.js', 'panel-preload.js', 'audit.js', 'audit_console.js', 'keymap.js', 'setup_env.js'];
const reelDir = path.join(__dirname, 'reel'); if (fs.existsSync(reelDir)) for (const x of fs.readdirSync(reelDir)) if (x.endsWith('.js')) jsFiles.push('reel/' + x);
for (const p of jsFiles) { const fp = path.join(__dirname, p); if (!fs.existsSync(fp)) continue; try { new Function(fs.readFileSync(fp, 'utf8')); } catch (e) { bad++; console.log(p, '語法錯誤：', e.message); } }
/* 打包設定：main.js 會載入的頁面要在 electron-builder.yml 的 files 清單裡，少列的打包後會變成「這個頁面還沒有」佔位頁 */
try {
  const yml = fs.readFileSync(path.join(__dirname, 'electron-builder.yml'), 'utf8'); const filesSec = (yml.match(/^files:\r?\n([\s\S]*?)^\S/m) || [])[1] || '';
  const listed = filesSec.split(/\r?\n/).map(l => l.replace(/#.*$/, '').replace(/^\s*-\s*/, '').trim().replace(/^"|"$/g, '')).filter(Boolean);
  for (const p of ['export.html', 'reel.html', 'reel/**', 'theme.css', 'setup.html', 'setup_env.js']) { const dir = p.endsWith('/**') ? p.slice(0, -3) : p; if (fs.existsSync(path.join(__dirname, dir)) && !listed.includes(p)) { warn++; console.log('⚠ electron-builder.yml files 缺', p, '（打包後這頁會變成佔位頁）'); } }
} catch (e) { console.log('electron-builder.yml 讀不到：', e.message); }
/* icon88：icon-only 按鈕（<button> 裡只有 svg／icon 函式、沒有文字）必須同時有 title 與 aria-label（語言檔化後寫成 data-i18n-title／data-i18n-aria-label 也算，N3b），避免之後退化。掃全介面頁面、reel/*.js、指令台模板的字串型按鈕；
   用 createElement 組的按鈕靠 reeltest theme88 段的執行期檢查（各分頁沒有可見文字的 button 要有 title＋aria-label）。 */
{ const files = ['reel.html', 'preview.html', 'export.html', 'side.html', 'setup.html', 'envcheck.html', 'boot.html', '../core/logic_console.v3.template.html'];
  if (fs.existsSync(reelDir)) for (const x of fs.readdirSync(reelDir)) if (x.endsWith('.js')) files.push('reel/' + x);
  let nIcon = 0, miss = [];
  for (const p of files) { const fp = path.join(__dirname, p); if (!fs.existsSync(fp)) continue; const t = fs.readFileSync(fp, 'utf8'); const reB = /<button\b([^>]*)>([\s\S]{0,500}?)<\/button>/g; let q;
    while ((q = reB.exec(t))) { const attrs = q[1], inner = q[2];
      const hasIcon = /<svg\b|\b(?:ReelIcon|svgI|drIco|ico|svg|icoEl|ICON)\b/.test(inner); if (!hasIcon) continue;
      let r = inner.replace(/<svg[\s\S]*?<\/svg>/g, '').replace(/<[^>]+>/g, '').replace(/[\w.$]*(?:ReelIcon|svgI|drIco|PR\.svg|ico|icoEl)\s*\([^)]*\)/g, '').replace(/\bPR\.ICON\.\w+/g, '').replace(/[\s'"+()]/g, '');
      if (r || /\bdata-i18n=/.test(inner)) continue;   /* 還有文字（或動態文字、語言檔文字 data-i18n）＝不是 icon-only */
      nIcon++; const line = t.slice(0, q.index).split('\n').length;
      if (!/\b(data-i18n-)?title=/.test(attrs) || !/\b(data-i18n-)?aria-label=/.test(attrs)) miss.push(p + ':' + line); } }
  if (miss.length) { bad += miss.length; console.log('✗ icon-only 按鈕缺 title 或 aria-label：\n  ' + miss.join('\n  ')); } else console.log('✓ icon-only 按鈕（' + nIcon + ' 顆字串型）都有 title＋aria-label'); }
/* A0 圖層層級（knowledge/設計_圖層層級.md）：html／css／js 裡 z-index 後面直接接數字＝紅（只准 var(--z-*)；tokens 定義在 theme.css 的 --z-* 變數、不是 z-index 屬性）。
   測試／稽核腳本（*test.js、audit*.js）會臨時注入樣式，不在此限。 */
{ const hits = []; const walk = d => { for (const x of fs.readdirSync(d, { withFileTypes: true })) { if (/^(node_modules|build|fixtures|scripts)$/.test(x.name)) continue; const fp = path.join(d, x.name);
      if (x.isDirectory()) { walk(fp); continue; } if (!/\.(html|css|js)$/.test(x.name) || /test\.js$|^audit/.test(x.name)) continue;
      const t = fs.readFileSync(fp, 'utf8'); const re3 = /z-index\s*:\s*-?\d|\.zIndex\s*=\s*['"]?-?\d/g; let q; while ((q = re3.exec(t))) hits.push(path.relative(__dirname, fp) + ':' + (t.slice(0, q.index).split('\n').length)); } };
  walk(__dirname); { const tp = path.join(__dirname, '..', 'core', 'logic_console.v3.template.html'); const tt = fs.readFileSync(tp, 'utf8'); const r4 = /z-index\s*:\s*-?\d/g; let q4; while ((q4 = r4.exec(tt))) hits.push('core/logic_console.v3.template.html:' + (tt.slice(0, q4.index).split('\n').length)); }   /* 專案設定模板（單檔內嵌）也要走 tokens */
  if (hits.length) { bad += hits.length; console.log('✗ 寫死的 z-index（改用 var(--z-*)，見 theme.css 圖層 tokens）：\n  ' + hits.join('\n  ')); } else console.log('✓ 沒有寫死的 z-index（全部走 --z-* tokens）'); }
/* koffi1（難題 7-A）koffi 重入：會讓 AppKit 在呼叫裡同步回呼進 Electron 的 selector（動視窗大小／位置／排序／key、換 first responder、搬 view、styleMask、全螢幕）
   不准在 koffi 裡直接 o.sel('…') 同步呼叫，一律走 main.js 的 nsLater（單一入口，下一輪 run loop 才做）。nsLater 自己的函式本體不算；
   確定要同步的那一行寫 koffi-sync: 理由（目前只有 mpv 代理視窗的 setFrame:display:）。gotchas「koffi 單一入口」 */
{ const BAN = new Set(['setHidden:', 'removeFromSuperview', 'addSubview:', 'addSubview:positioned:relativeTo:', 'replaceSubview:with:', 'setContentView:', 'addChildWindow:ordered:', 'removeChildWindow:',
    'orderFront:', 'orderFrontRegardless', 'orderOut:', 'orderBack:', 'orderWindow:relativeTo:', 'makeKeyWindow', 'makeKeyAndOrderFront:', 'makeMainWindow', 'makeFirstResponder:', 'resignFirstResponder', 'becomeFirstResponder',
    'setStyleMask:', 'setPresentationOptions:', 'toggleFullScreen:', 'setCollectionBehavior:', 'setLevel:', 'miniaturize:', 'deminiaturize:', 'performMiniaturize:', 'close', 'performClose:', 'setIsVisible:',
    'setFrame:display:', 'setFrame:display:animate:', 'setFrameOrigin:', 'setFrameTopLeftPoint:', 'setContentSize:', 'center', 'activateIgnoringOtherApps:', 'activate', 'hide:', 'unhide:',
    'setValuesForKeysWithDictionary:', 'setValue:forKey:', 'performSelector:withObject:afterDelay:', 'cancelPreviousPerformRequestsWithTarget:', 'cancelPreviousPerformRequestsWithTarget:selector:object:']);
  const hits = []; let nSync = 0;
  for (const p of jsFiles) { const fp = path.join(__dirname, p); if (!fs.existsSync(fp)) continue; let t = fs.readFileSync(fp, 'utf8'); if (!/libobjc/.test(t)) continue;
    const i0 = t.indexOf('function nsLater('); if (p === 'main.js' && i0 < 0) { hits.push('main.js：找不到 nsLater（koffi 單一入口）'); }
    let body = [-1, -1]; if (i0 >= 0) { let d = 0, j = t.indexOf('{', i0); for (; j < t.length; j++) { if (t[j] === '{') d++; else if (t[j] === '}' && --d === 0) break; } body = [i0, j]; }
    const lines = t.split('\n'); let off = 0;
    for (let n = 0; n < lines.length; n++) { const L = lines[n], s0 = off; off += L.length + 1; if (s0 >= body[0] && s0 <= body[1]) continue;
      const re5 = /\bsel\(\s*['"]([^'"]+)['"]\s*\)/g; let q5; while ((q5 = re5.exec(L))) { if (!BAN.has(q5[1])) continue; if (/koffi-sync:/.test(L)) { nSync++; continue; } hits.push(p + ':' + (n + 1) + ' ' + q5[1]); } } }
  if (hits.length) { bad += hits.length; console.log('✗ koffi 裡直接同步呼叫會回呼進 Electron 的 selector（改走 nsLater；真的要同步就在該行寫 koffi-sync: 理由）：\n  ' + hits.join('\n  ')); }
  else console.log('✓ koffi 重入：危險 selector 都走 nsLater（標 koffi-sync 的同步例外 ' + nSync + ' 處）'); }
console.log((bad ? '✗ ' + bad + ' 個錯誤' : '✓ 模板與頁面腳本都能解析') + (warn ? '；⚠ ' + warn + ' 個打包設定警告' : '')); process.exit(bad ? 1 : 0);
