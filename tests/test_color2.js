// color2（調色第二期）JS 端：白平衡吸管解出的色溫／色調代回新浮點段的增益＝R=G=B；分割比對的貼圖座標換算；暈影寫回規則；kcFor 有沒有暈影參數。
// node tests/test_color2.js
const fs = require('fs'), path = require('path'), assert = require('assert');
const D = path.join(__dirname, '..', 'desktop'), rd = p => fs.readFileSync(path.join(D, p), 'utf8');
let pass = 0; const ok = (c, m) => { assert(c, m); pass++; console.log('PASS ' + m); };
const CP = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'core', 'color_params.json'), 'utf8'));
const tl = rd('tlshared.js'), mon = rd('reel/monitor.js');
const a = tl.indexOf('  let COLP = null;'), b = tl.indexOf('  /* ---------- 內建字體');
const T = new Function(tl.slice(a, b) + '\nCOLP = arguments[0]; return { colorWb, colorClean, colorNow, colorMods, COLOR_NEW, KC };')(CP);
const fn = name => { const i = mon.indexOf('  function ' + name + '('); const j = mon.indexOf('\n  }\n', i) + 4; return mon.slice(i, j); };
const knVals = T.KC.knVals;   /* intcol：純函式搬到 tlshared.js（TLSHARED.KC） */

// 1. 白平衡吸管：解出的值代回 kn 增益 → 取樣點變中性（R=G=B）
ok(typeof T.colorWb === 'function', 'TLSHARED.colorWb 存在');
for (const rgb of [[0.52, 0.5, 0.47], [0.46, 0.5, 0.52], [0.5, 0.52, 0.5], [0.53, 0.49, 0.5], [0.3, 0.3, 0.3]]) {
  const w = T.colorWb(rgb); ok(w && !w.clip, '吸管 ' + rgb + ' 沒到頭');
  const v = knVals({ temp: w.temp, tint: w.tint }) || { gr: 1, gg: 1, gb: 1 }, o = [rgb[0] * v.gr, rgb[1] * v.gg, rgb[2] * v.gb];
  ok(Math.max(...o) - Math.min(...o) < 0.004, '吸管 ' + rgb + ' → 色溫 ' + w.temp + '、色調 ' + w.tint + ' 代回＝中性（' + o.map(x => x.toFixed(4)) + '）');
}
{ const w = T.colorWb([0.5, 0.5, 0.5]); ok(w && w.temp === 0 && w.tint === 0, '中性灰＝0、0'); }
{ const w = T.colorWb([0.9, 0.5, 0.2]); ok(w && w.clip && w.temp === -1, '偏太多＝夾在 −1、clip'); }
ok(T.colorWb([0.01, 0.02, 0.01]) === null && T.colorWb([1, 0.99, 1]) === null, '太暗／太亮＝null');

// 2. 暈影寫回規則：非 0 才帶、只有暈影也算有調色
ok(JSON.stringify(T.colorClean({ preset: 'none', vignette: -0.4 })) === JSON.stringify({ preset: 'none', brightness: 0, contrast: 1, saturation: 1, vignette: -0.4 }), 'colorClean 留暈影');
ok(T.colorClean({ preset: 'none', vignette: 0 }) === null, '暈影 0＝不寫');
ok(T.colorMods({ vignette: 0.3, tint: 0.1 }, ['tint', 'vibrance', 'vignette']) === 2, '色彩組「改了 2 條」算暈影');

// 3. 分割比對：畫布位置 → 貼圖 x（填滿＝同一個；卡片 kz→ks；鏡像反向）
const splitStr = new Function(fn('splitStr') + 'return splitStr;')();
const kv = s => Object.fromEntries(s.slice(1).split(',').map(x => x.split('=')));
ok(splitStr(null) === '' && splitStr(undefined) === '', '關＝不送參數（主路字串跟以前一樣）');
{ const o = kv(splitStr(0.3, null, null, [1, 1])); ok(+o.kc_sp === 0.3 && +o.kc_sd === 1 && +o.kv_sc === 0.3, '填滿：貼圖 x＝畫布 x'); }
{ const o = kv(splitStr(0.3, null, null, [-1, 1])); ok(Math.abs(+o.kc_sp - 0.7) < 1e-6 && +o.kc_sd === -1, '鏡像（iPhone 直拍 rotate 90）：x 反過來、原圖在另一側'); }
{ const o = kv(splitStr(0.5, { kz: [0.1, 0.2, 0.9, 0.8], ks: [0.25, 0, 0.75, 1] }, null, [1, 1])); ok(Math.abs(+o.kc_sp - 0.5) < 1e-6, '卡片置中：中線對中線'); }
{ const o = kv(splitStr(0.1, { kz: [0.1, 0.2, 0.9, 0.8], ks: [0.25, 0, 0.75, 1] }, null, [1, 1])); ok(Math.abs(+o.kc_sp - 0.25) < 1e-6, '卡片左緣＝貼圖 ks 左緣'); }

// 4. 監視器：暈影在 kcFor 的字串裡（調色關／按住比對＝沒有）
ok(T.KC.forColor({ vignette: -0.4, temp: 0.3 }, '', { hold: true }) === 'kc_on=0', 'kcFor：按住比對＝連暈影一起拿掉');
ok(/^kc_on=0,kv_k=/.test(T.KC.forColor({ vignette: -0.4 })) && /,kv_k=[^,]+,kv_in=[^,]+,kv_out=[^,]+$/.test(T.KC.forColor({ vignette: 0.3, temp: 0.2 })), 'kcFor：只有暈影＝kc_on=0＋kv_*；有調色＝結尾接 kv_*');
ok(/kcFor = KC\.forColor/.test(mon), 'monitor.js 用 TLSHARED.KC（intcol 搬家）');
ok(/splitStr\(p\.sp, p\.st, p\.zr, F\)/.test(mon) && /sp: M\.cmpSplit \}/.test(mon), 'shOpts 帶分割比對（主路與 M2 同一個值）');
console.log('\n' + pass + ' passed');
