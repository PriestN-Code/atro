// 終端機與環境檢查頁用的通道
const { contextBridge, ipcRenderer, webUtils } = require('electron');
/* 語言檔（N3）：主程序把載入器原始碼＋三語資料經 i18n:boot 給過來，這裡建出來轉成 APP.locale（t／has／supports／group）；拿不到就沒有 APP.locale，頁面自己用鍵名頂著。
   i18nfix：boot 也帶目前介面語言（S.lang，含使用者 AI 語言）→ 沒帶語言的 t()／group() 就用它（缺字：使用者語言 → 英文 → 繁中）；切語言時主程序重載各頁 */
const LOCALE = (() => { try { const b = ipcRenderer.sendSync('i18n:boot'); if (!b || !b.src) return null; const m = { exports: {} }; new Function('module', 'exports', b.src).call(m.exports, m, m.exports); const c = m.exports.create(b.data, { lang: b.lang, names: b.names, user: b.user }); return { t: (k, p, l) => c.t(k, p, l), has: k => c.has(k), supports: l => c.supports(l), group: (pre, l) => c.group(pre, l), lang: b.lang || 'zh', names: Object.assign({}, b.names), user: (b.user || []).slice() }; } catch (e) { return null; } })();
/* i18n2：<html lang> 跟介面語言走（zh→zh-Hant、en、ja、使用者語言用自己的代碼）；日文介面的漢字才會用日本字形（直、角、骨、曜）。頁面載入時套一次，主程序送 'lang'（就地換語言的頁面）時更新；不動字體與字型堆疊 */
const HTML_LANG = l => { l = String(l || 'zh'); return l === 'zh' || l === 'zh-TW' || l === 'zh-Hant' ? 'zh-Hant' : l; };
const setHtmlLang = l => { try { if (document.documentElement) document.documentElement.lang = HTML_LANG(l); } catch (e) {} };
setHtmlLang(LOCALE && LOCALE.lang); try { new MutationObserver((_m, o) => { if (document.documentElement) { setHtmlLang(LOCALE && LOCALE.lang); o.disconnect(); } }).observe(document, { childList: true }); } catch (e) {} window.addEventListener('DOMContentLoaded', () => setHtmlLang(LOCALE && LOCALE.lang)); ipcRenderer.on('lang', (_e, v) => setHtmlLang(v));
/* i18nfix：會寫專案檔的編輯指令（訪談改字、剪接、換機位、字幕斷點／樣式…）；主程序切語言重載編輯器前等這些跑完，不然改到一半的字會被重載蓋掉 */
const EDIT_CMDS = new Set(['tx_edit', 'captions_build', 'tl_edit', 'manual_cut', 'manual_keep', 'cam_set', 'media_append', 'cam_override', 'cap_breaks', 'cap_edit_tmp', 'captions_style', 'cap_timing', 'rename_speaker', 'tl_undo_clip', 'proof_apply', 'tw_remember', 'autosave_manual', 'reel_save', 'story_save']);
let EDIT_N = 0;
contextBridge.exposeInMainWorld('APP', {
  locale: LOCALE,
  name: (() => { try { return ipcRenderer.sendSync('app:name') || 'Atro'; } catch (e) { return 'Atro'; } })(),   // 軟體名稱（brand.json）
  call: (cmd, args) => { if (!EDIT_CMDS.has(cmd)) return ipcRenderer.invoke('app', cmd, args || {}); EDIT_N++; return ipcRenderer.invoke('app', cmd, args || {}).finally(() => { EDIT_N--; }); },
  editsBusy: () => EDIT_N,   /* i18nfix：還在寫的編輯指令數（切語言整頁重載前等它歸零） */
  pathOf: f => { try { return webUtils.getPathForFile(f); } catch (e) { return f.path || ''; } },   // 拖進來的檔案→完整路徑
  on: (ch, cb) => ipcRenderer.on(ch, (_e, ...a) => cb(...a)),
  ptyWrite: d => ipcRenderer.send('pty:write', d),
  ptyResize: (c, r) => ipcRenderer.send('pty:resize', c, r),
});
/* wa1 Windows 監視器路 A：主程序判定這一頁要顯示監視器貼圖（預覽頁／獨立視窗頁、開關開著）才給原始碼（沙箱 preload 不能 require 本地檔）；
   monpace.js（挑 vsync）＋montex_page.js（canvas、收貼圖），在這個隔離世界跑、直接碰 DOM。測試／診斷：window.MONTEX.stat() */
try {
  const b = ipcRenderer.sendSync('montex:boot');
  if (b && b.on) {
    const { sharedTexture } = require('electron');
    const m = { exports: {} }; new Function('module', 'exports', b.pace).call(m.exports, m, m.exports);
    const api = new Function('MonPace', 'ipcRenderer', 'sharedTexture', b.src)(m.exports, ipcRenderer, sharedTexture);
    contextBridge.exposeInMainWorld('MONTEX', { stat: () => api.stat() });
  }
} catch (e) { try { ipcRenderer.send('montex:err', String(e && e.stack || e)); } catch (e2) {} }
