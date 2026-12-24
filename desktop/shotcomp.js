/* 截圖補上監視器（Mac under：mpv 畫在網頁「底下」，capturePage／螢幕截圖的監視器區域是黑的或透明的）。
   純函式（不碰 Electron，tests/test_shotcomp.js 測）：把 mpv 的 screenshot-to-file 結果（BGRA，已縮成目的矩形大小）
   蓋進頁面截圖（BGRA）的監視器矩形，黑或透明的像素直接換掉、半透明的疊上去——網頁畫在監視器上面的東西（浮層、提示、字幕預覽框、暗幕…）保留。 */
function isHole(b, g, r, a) { return a < 16 || (b + g + r) <= 12; }
/* base：{buf,w,h}（BGRA）；mon：{buf,w,h}（BGRA，大小＝rect 的 w×h）；rect：{x,y,w,h}（base 像素座標，可超出邊界，會裁）。回傳被改的像素數（直接改 base.buf） */
function compose(base, mon, rect) {
  let n = 0;
  for (let y = 0; y < rect.h; y++) {
    const by = rect.y + y; if (by < 0 || by >= base.h || y >= mon.h) continue;
    for (let x = 0; x < rect.w; x++) {
      const bx = rect.x + x; if (bx < 0 || bx >= base.w || x >= mon.w) continue;
      const bi = (by * base.w + bx) * 4, mi = (y * mon.w + x) * 4;
      const a = base.buf[bi + 3], hole = isHole(base.buf[bi], base.buf[bi + 1], base.buf[bi + 2], a);
      if (!hole && a >= 250) continue;
      const k = hole ? 0 : 1, t = hole ? 1 : (255 - a) / 255;   /* 半透明（例：AI 回合中的暗幕）：像素是預乘 alpha → 疊在影片格上，跟畫面上看到的一樣 */
      for (let c = 0; c < 3; c++) base.buf[bi + c] = Math.min(255, Math.round(k * base.buf[bi + c] + t * mon.buf[mi + c]));
      base.buf[bi + 3] = 255; n++;
    }
  }
  return n;
}
/* 監視器矩形（預覽頁座標，CSS px）→ 截圖像素矩形。kind＝'screen'（整個視窗內容區的螢幕截圖：加預覽頁在視窗內的位置）｜'view'（只有預覽頁的截圖） */
function rectIn(kind, imgW, monRect, pb, cb) {
  const k = kind === 'screen' ? imgW / cb.width : imgW / pb.width, ox = kind === 'screen' ? pb.x : 0, oy = kind === 'screen' ? pb.y : 0;
  return { x: Math.round((ox + monRect.x) * k), y: Math.round((oy + monRect.y) * k), w: Math.round(monRect.w * k), h: Math.round(monRect.h * k) };
}
module.exports = { compose, rectIn, isHole };
