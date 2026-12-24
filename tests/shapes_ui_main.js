// pipshape：屬性面板「形狀」區的介面測試＋截圖——Electron 主程序（show:false，reel.html mock 模式，沒有 window.APP＝不碰專案檔）。
// 用法：electron tests/shapes_ui_main.js <out.json> [截圖資料夾]    ＊用 eslot get／put 包起來
// 驗：選疊加片段→面板有 9 顆形狀鈕；點形狀／拉桿／顏色→store.layers().items[0].shape 對；改回矩形且沒邊框陰影＝shape 欄位消失；
//     復原一步回到上一個形狀；三語字串都有（沒有顯示鍵名）；點形狀鈕不會擠掉其他區塊（面板沒有橫向捲動）。
const { app, BrowserWindow } = require('electron'); const fs = require('fs'), path = require('path');
const outF = process.argv[2], shots = process.argv[3];
const sleep = ms => new Promise(r => setTimeout(r, ms));
app.whenReady().then(async () => {
  const win = new BrowserWindow({ show: false, width: 1500, height: 940, webPreferences: { contextIsolation: false, nodeIntegration: false, webSecurity: false, backgroundThrottling: false } });
  const R = { steps: [] }; const ev = js => win.webContents.executeJavaScript(js);
  try {
    await win.loadFile(path.join(__dirname, '..', 'desktop', 'reel.html'), { query: { dark: '1', nosave: '1' } });
    for (let i = 0; i < 100; i++) { if (await ev('!!(window.REEL && REEL.store && REEL.store.data && REEL.store.data.media && REEL.store.data.media.length && document.querySelector(".ri"))')) break; await sleep(100); }
    await sleep(500);
    R.setup = await ev(`(async () => { const S = REEL.store; const mm = S.data.media.find(q => q.kind === 'video' && +q.dur > 5) || S.data.media[0]; const oid = S.addOverlay(mm.id, 1.0); await new Promise(r => setTimeout(r, 300)); S.select('ov', oid); await new Promise(r => setTimeout(r, 400));
      return { oid, media: S.data.media.map(q => q.id + ':' + q.kind).slice(0, 8), sel: S.sel, n: S.layers().items.length, btns: document.querySelectorAll('[data-k="o-shk"]').length, titles: [...document.querySelectorAll('[data-k="o-shk"]')].map(b => b.title) }; })()`);
    const shot = async name => { if (!shots) return; await ev(`(() => { const g = document.querySelector('.shgrid'); if (g) g.parentElement.scrollIntoView({ block: 'start' }); })()`); await sleep(200); fs.mkdirSync(shots, { recursive: true }); const img = await win.webContents.capturePage(); fs.writeFileSync(path.join(shots, name + '.png'), img.toPNG()); };
    const shape = () => ev('JSON.stringify(REEL.store.layers().items[0].shape || null)').then(JSON.parse);
    const click = (k, s) => ev(`(document.querySelector('[data-k="${k}"]${s ? `[data-s="${s}"]` : ''}')).click()`).then(() => sleep(250));
    const slide = (k, v) => ev(`(() => { const n = document.querySelector('[data-k="${k}"]'); n.value = ${JSON.stringify(v)}; n.dispatchEvent(new Event('input', { bubbles: true })); })()`).then(() => sleep(250));
    R.s0 = await shape(); await shot('ui_default');
    await click('o-shk', 'star'); R.s1 = await shape(); await shot('ui_star');
    await click('o-shk', 'round'); await slide('o-sr', 35); R.s2 = await shape();
    await slide('o-bw', 4); R.s3 = await shape();
    await slide('o-so', 60); R.s4 = await shape(); await shot('ui_round_border_shadow');
    await slide('o-sb', 8); await slide('o-sy', 6); R.s5 = await shape();
    await ev(`(() => { const n = document.querySelector('[data-k="o-bc"]'); n.value = '#ffee00'; n.dispatchEvent(new Event('input', { bubbles: true })); })()`); await sleep(250); R.s6 = await shape();
    await click('o-shk', 'heart'); R.s7 = await shape(); await shot('ui_heart');
    await ev('REEL.store.undo()'); await sleep(250); R.undo1 = await shape();
    await slide('o-bw', 0); await slide('o-so', 0); await click('o-shk', 'rect'); R.s8 = await shape();
    R.noScroll = await ev('(() => { const p = document.querySelector(".ri"); return p ? p.scrollWidth <= p.clientWidth + 1 : null; })()');
    R.rawKeys = await ev('[...document.querySelectorAll(".ri [data-k^=\\"o-sh\\"], .ri section h3")].map(n => (n.title || n.textContent || "").trim()).filter(t => /^reel\\./.test(t))');
    await click('o-shk', 'circle'); await slide('o-bw', 3); await shot('ui_circle_border');
    R.ok = true;
  } catch (e) { R.err = String(e && e.message || e); }
  fs.writeFileSync(outF, JSON.stringify(R, null, 1)); app.quit();
});
