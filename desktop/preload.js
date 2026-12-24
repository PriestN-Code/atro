// 專案設定頁面的原生橋：頁面偵測到 window.WULING_BRIDGE 就走原生模式（協定見 core/BRIDGE_PROTOCOL.md）
const { contextBridge, ipcRenderer, webUtils } = require('electron');
contextBridge.exposeInMainWorld('WULING_BRIDGE', {
  name: (() => { try { return ipcRenderer.sendSync('app:name') || 'Atro'; } catch (e) { return 'Atro'; } })(),   // 軟體名稱（brand.json）
  call: (cmd, args) => ipcRenderer.invoke('bridge', cmd, args || {}),
  pathOf: f => { try { return webUtils.getPathForFile(f); } catch (e) { return f.path || ''; } },   // 拖進專案設定頁的檔案→完整路徑（拖放＝開新專案）
});
