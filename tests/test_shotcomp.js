// 截圖補上監視器（desktop/shotcomp.js）純函式測試：node tests/test_shotcomp.js
const assert = require('assert'), SC = require('../desktop/shotcomp');
let n = 0; const ok = (c, m) => { assert(c, m); n++; };
const mk = (w, h, f) => { const buf = Buffer.alloc(w * h * 4); for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const p = f(x, y), i = (y * w + x) * 4; buf[i] = p[0]; buf[i + 1] = p[1]; buf[i + 2] = p[2]; buf[i + 3] = p[3]; } return { buf, w, h }; };
const px = (im, x, y) => Array.from(im.buf.slice((y * im.w + x) * 4, (y * im.w + x) * 4 + 4));
// 基底 20×10：全黑；(12,5) 是網頁浮層（灰、不透明）；右邊 x>=16 是網頁（藍）
const base = mk(20, 10, (x) => x >= 16 ? [200, 50, 50, 255] : [0, 0, 0, 255]); base.buf.set([90, 90, 90, 255], (5 * 20 + 12) * 4);
const mon = mk(10, 6, () => [10, 200, 30, 255]);
const n1 = SC.compose(base, mon, { x: 8, y: 2, w: 10, h: 6 });
ok(px(base, 9, 3)[1] === 200 && px(base, 9, 3)[3] === 255, '黑的像素被蓋上影片');
ok(px(base, 12, 5).join() === '90,90,90,255', '浮層（非黑）保留');
ok(px(base, 17, 4).join() === '200,50,50,255' || px(base, 17, 4)[1] === 50 || px(base, 17, 4)[1] === 200, '範圍內網頁色：只有黑／透明才蓋');
ok(px(base, 17, 4).join() === '200,50,50,255', '右邊網頁（藍）保留');
ok(px(base, 2, 2).join() === '0,0,0,255', '矩形外不動');
ok(n1 > 0, '回傳改的像素數');
// 透明＝洞
const b2 = mk(4, 4, () => [0, 0, 0, 0]); SC.compose(b2, mk(2, 2, () => [1, 2, 3, 255]), { x: 1, y: 1, w: 2, h: 2 });
ok(px(b2, 1, 1).join() === '1,2,3,255' && px(b2, 0, 0)[3] === 0, '透明像素被蓋、矩形外仍透明');
// 半透明暗幕（AI 回合中；預乘 alpha）：疊在影片格上
const b4 = mk(2, 2, () => [15, 15, 15, 133]); SC.compose(b4, mk(2, 2, () => [0, 200, 250, 255]), { x: 0, y: 0, w: 2, h: 2 });
ok(px(b4, 1, 1).join() === '15,111,135,255', '半透明暗幕：影片看得到（變暗）' + px(b4, 1, 1));
// 超出邊界不當
const b3 = mk(4, 4, () => [0, 0, 0, 255]); ok(SC.compose(b3, mk(4, 4, () => [9, 9, 9, 255]), { x: 2, y: 2, w: 4, h: 4 }) === 4, '超出邊界只蓋範圍內');
ok(SC.compose(b3, mk(2, 2, () => [5, 5, 5, 255]), { x: -9, y: -9, w: 2, h: 2 }) === 0, '完全在外面＝不改');
// 座標換算：螢幕截圖（視窗內容 1470 → 2940 px，預覽頁在 (0,40)）與只有預覽頁的截圖
const r1 = SC.rectIn('screen', 2940, { x: 100, y: 50, w: 300, h: 200 }, { x: 0, y: 40, width: 1100, height: 860 }, { width: 1470 });
ok(r1.x === 200 && r1.y === 180 && r1.w === 600 && r1.h === 400, 'screen：2 倍＋預覽頁位移 ' + JSON.stringify(r1));
const r2 = SC.rectIn('view', 2200, { x: 100, y: 50, w: 300, h: 200 }, { x: 0, y: 40, width: 1100, height: 860 }, { width: 1470 });
ok(r2.x === 200 && r2.y === 100 && r2.w === 600 && r2.h === 400, 'view：只有預覽頁，不加位移 ' + JSON.stringify(r2));
console.log('shotcomp ' + n + '/' + n + ' 通過');
