// pipshape：監視器 WebGL（overlay_gl.js createGL）的形狀讀回——Electron 主程序（不開視窗，show:false），給 tests/test_shapes_gl.py 用。
// 用法：electron tests/shapes_gl_main.js <spec.json> <out.json>
//   spec＝{W, H, src:{url, sw, sh}, cases:[{name, item, mask:{url, sdf}|null}]}；out＝{cases:[{name, w, h, drawn, b64（premultiplied RGBA，上到下）}]}
const { app, BrowserWindow } = require('electron'); const fs = require('fs'), path = require('path');
const [spec, outF] = process.argv.slice(-2); const S = JSON.parse(fs.readFileSync(spec, 'utf8'));
app.whenReady().then(async () => {
  const win = new BrowserWindow({ show: false, width: 400, height: 400, webPreferences: { contextIsolation: false, nodeIntegration: false, webSecurity: false, backgroundThrottling: false } });
  await win.loadURL('data:text/html,<meta charset=utf-8><body></body>');
  await win.webContents.executeJavaScript(fs.readFileSync(path.join(__dirname, '..', 'desktop', 'reel', 'overlay_gl.js'), 'utf8'));
  const code = `(async () => { const S = ${JSON.stringify(S)}; const O = window.ReelOverlay, out = [];
    for (const c of S.cases) {
      const cv = document.createElement('canvas'); cv.width = S.W; cv.height = S.H; document.body.appendChild(cv); const gl = O.createGL(cv); if (!gl) { out.push({ name: c.name, err: 'no webgl2' }); continue; }
      const args = { items: [c.item], t: 0.5, playing: false, rate: 1, fps: 30, W: S.W, H: S.H, total: 120, src: () => ({ url: S.src.url, kind: 'image', sw: S.src.sw, sh: S.src.sh, fps: 0 }), mask: () => c.mask, top: null };
      let r = null; for (let i = 0; i < 100; i++) { r = gl.frame(args); if (!r.pending && r.drawn.length) break; await new Promise(z => setTimeout(z, 50)); }
      const sn = gl.snapshot(); let bin = ''; const d = sn.data; for (let i = 0; i < d.length; i += 8192) bin += String.fromCharCode.apply(null, d.subarray(i, i + 8192));
      out.push({ name: c.name, w: sn.w, h: sn.h, drawn: r && r.drawn, pending: r && r.pending, missing: r && r.missing, b64: btoa(bin) }); gl.destroy(); cv.remove();
    } return out; })()`;
  let res; try { res = await win.webContents.executeJavaScript(code); } catch (e) { res = { err: String(e && e.message || e) }; }
  fs.writeFileSync(outF, JSON.stringify({ cases: res })); app.quit();
});
