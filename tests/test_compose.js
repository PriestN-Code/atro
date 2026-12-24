// compose（0.5.87 構圖重設計）：監視器幾何＝輸出幾何（tests/test_compose.py 先跑，產 tests/fixtures/compose_geo.json＝reel_render.frame_geo 的結果）
// node tests/test_compose.js
//   1. monitor.js cardGeo（卡片在 1080×1920 畫布上的位置大小、圓角）＝reel_render.frame_geo
//   2. monitor.js stZP：照 mpv aspect.c（顯示大小＝fit×2^zoom×scale、pan 單位＝放大後整張）算，tex 那塊剛好拉滿視窗（9:16 與非 9:16 視窗、橫／直來源）
//   3. inspector.js fitZoom：「完整」＝整張塞進 9:16（16:9 素材 0.31，直式 1）
const fs = require('fs'), path = require('path'), assert = require('assert');
const D = path.join(__dirname, '..', 'desktop', 'reel');
const grab = (src, name) => { const i = src.indexOf('function ' + name + '('); assert(i >= 0, name); let d = 0, j = src.indexOf('{', i); for (; j < src.length; j++) { if (src[j] === '{') d++; else if (src[j] === '}' && --d === 0) break; } return src.slice(i, j + 1); };
const mon = fs.readFileSync(path.join(D, 'monitor.js'), 'utf8'), ins = fs.readFileSync(path.join(D, 'inspector.js'), 'utf8');
let pass = 0; const ok = (c, m) => { assert(c, m); pass++; console.log('PASS ' + m); };
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const geo = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'compose_geo.json'), 'utf8'));
for (const g of geo) {
  const dispWH = () => [g.dw, g.dh], cardGeo = new Function('clamp', 'dispWH', 'BW', 'BH', grab(mon, 'cardGeo') + '\nreturn cardGeo;')(clamp, dispWH, 1080, 1920);   /* H1：版面座標畫布（直式） */
  const f = Object.assign({ x: 0.1, y: 0.1, w: 0.8, h: 0.8, width: 0.88, cy: 0.45, radius: 36 }, g.fm), r = cardGeo(null, f, null);
  ok(r.px === g.geo[0] && r.py === g.geo[1] && r.cw === g.geo[2] && r.ch === g.geo[3] && Math.abs(r.rad - g.geo[4]) < 1e-3, '監視器卡片＝輸出卡片 ' + g.dw + '×' + g.dh + ' ' + JSON.stringify(g.fm) + ' → ' + [r.px, r.py, r.cw, r.ch].join(','));
}
for (const [rx, ry] of [[1080, 1920], [1090, 1920], [1080, 1950]]) for (const [w, h, rot] of [[3840, 2160, 0], [1080, 1920, 0], [1920, 1080, 90]]) for (const tex of [[0.1, 0.1, 0.8, 0.8], [0.425, 0.13, 0.241, 0.415], [0, 0, 1, 1]]) {
  const simGeom = () => ({ rx, ry, ox: (rx - 1080) / 2, oy: (ry - 1920) / 2 }), stZP = new Function('simGeom', 'BW', 'BH', grab(mon, 'stZP') + '\nreturn stZP;')(simGeom, 1080, 1920);
  const z = stZP(tex, { w, h, rotate: rot }), dw = rot % 180 ? h : w, dh = rot % 180 ? w : h, s0 = Math.min(rx / dw, ry / dh);   /* mpv aspect.c src_dst_split_scaling：每軸 scaled＝fit 後大小×2^zoom×scale；dst 起點＝(視窗−scaled)/2＋pan×scaled */
  const SW = dw * s0 * Math.pow(2, z[0]) * z[5], SH = dh * s0 * Math.pow(2, z[0]) * z[6], x0 = (rx - SW) / 2 + z[1] * SW, y0 = (ry - SH) / 2 + z[2] * SH;
  const L = x0 + tex[0] * SW, T = y0 + tex[1] * SH, R = L + tex[2] * SW, B = T + tex[3] * SH;
  ok(Math.abs(L) < 1e-6 && Math.abs(T) < 1e-6 && Math.abs(R - rx) < 1e-6 && Math.abs(B - ry) < 1e-6, '拉伸：tex ' + tex.join(',') + ' 拉滿 ' + rx + '×' + ry + ' 視窗（來源 ' + w + '×' + h + ' 轉 ' + rot + '）');
}
{ const num = (v, d) => (isFinite(+v) && v !== '' && v != null ? +v : d), dispOf = m => ({ w: num(m && (m.disp_w || m.w), 1920) || 1920, h: num(m && (m.disp_h || m.h), 1080) || 1080 }); const CV = () => ({ ar: 9 / 16 }); const fitZoom = new Function('dispOf', 'ZMIN', 'CV', grab(ins, 'fitZoom') + '\nreturn fitZoom;')(dispOf, 0.25, CV);
  ok(fitZoom({ disp_w: 3840, disp_h: 2160 }) === 0.31 && fitZoom({ disp_w: 1080, disp_h: 1920 }) === 1 && fitZoom({ disp_w: 1080, disp_h: 1080 }) === 0.56, '完整＝整張塞進 9:16（16:9→0.31、9:16→1、1:1→0.56）'); }
console.log('compose.js：' + pass + ' 項全部通過');
