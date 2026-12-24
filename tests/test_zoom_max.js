// zoom8：構圖縮放上限單一來源（tlshared ZMAX）。>4 的 zoom 經 關鍵影格／滑桿／構圖墊／輸出 都保持
// node tests/test_zoom_max.js
const fs = require('fs'), path = require('path'), assert = require('assert');
const D = path.join(__dirname, '..', 'desktop');
const rd = p => fs.readFileSync(path.join(D, p), 'utf8');
let pass = 0; const ok = (c, m) => { assert(c, m); pass++; console.log('PASS ' + m); };
const tl = rd('tlshared.js'), mon = rd('reel/monitor.js'), ins = rd('reel/inspector.js');
const ZMAX = +(tl.match(/const ZMAX = (\d+);/) || [])[1];
ok(ZMAX === 8, 'tlshared ZMAX＝8（單一常數）');
ok(/KF_PROPS[\s\S]{0,900}k: 'zoom'[^\n]*max: ZMAX/.test(tl), '關鍵影格 zoom max 引用 ZMAX');
ok(/zoomr: \{[^\n]*max: ZMAX/.test(ins), '構圖滑桿 zoomr max 引用 ZMAX');
ok(/zoom\.max = ZMAX/.test(mon), '構圖墊滑桿 max 引用 ZMAX');
// 不准再有寫死的 zoom 上限 4／8（face 自動建議 1~4 之外）
const bad = (mon + ins).split('\n').filter(l => /ZMIN, [48]\)|zoom\.max = [48]|min: ZMIN, max: [48]/.test(l));
ok(bad.length === 0, '監視器／檢視器沒有寫死的 zoom 上限');
// 行為：實際取函式跑
const grab = (src, name) => { const i = src.indexOf('function ' + name + '('); assert(i >= 0, name); let d = 0, j = src.indexOf('{', i); for (; j < src.length; j++) { if (src[j] === '{') d++; else if (src[j] === '}' && --d === 0) break; } return src.slice(i, j + 1); };
const clamp = (v, a, b) => Math.max(a, Math.min(b, v)), zcl = (v, a, b) => clamp(v, Math.min(a, b), Math.max(a, b));
const cropRect = new Function('clamp', 'zcl', 'AR', 'ZMIN', 'ZMAX', grab(mon, 'cropRect') + '\nreturn cropRect;')(clamp, zcl, 9 / 16, 0.25, ZMAX);
for (const z of [5, 6, 8]) { const r = cropRect(1080, 1920, { cx: 0.5, cy: 0.5, zoom: z }); ok(Math.abs(r.w - 1 / z) < 1e-9, 'cropRect zoom ' + z + ' 不被夾到 4'); }
ok(Math.abs(cropRect(1080, 1920, { zoom: 20 }).w - 1 / 8) < 1e-9, 'cropRect 超過上限夾 8');
console.log('zoom_max.js：' + pass + ' 項全部通過');
