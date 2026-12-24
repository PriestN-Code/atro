/* 「外部 AI 操作中」徽章（2026-12-05，Atro MCP）：外部終端 AI 經 MCP 操作時，兩頁（編輯器／專案設定）頂端中間顯示小膠囊——圖示（插頭）＋短字。
   不擋輸入（pointer-events:none）、不閃動、顏色只用 theme.css token。字由呼叫端傳（語言檔 main.x.extAi），這裡不放字串。main.js 把 BADGE_JS 注入各頁，再 window.__extAi.set({on,text})。 */
const BADGE_JS = `(()=>{ if (window.__extAi) return true;
  const st = document.createElement('style'); st.textContent = \`
  #__extai{position:fixed;left:50%;top:14px;transform:translateX(-50%);z-index:var(--z-system,2147483000);display:none;align-items:center;gap:8px;max-width:min(420px,90vw);min-height:30px;padding:0 14px 0 10px;border-radius:15px;background:var(--pop,#2f2f2f);color:var(--ink,#e6e6e6);border:1px solid var(--line2,#555);box-shadow:var(--shadow,0 8px 24px rgba(0,0,0,.45));font:13px/1.5 "Noto Sans TC",system-ui,sans-serif;pointer-events:none;white-space:nowrap}
  #__extai.on{display:flex}
  #__extai svg{flex:none;width:16px;height:16px;fill:none;stroke:currentColor;stroke-width:1.6;stroke-linecap:round;stroke-linejoin:round}
  #__extai span{overflow:hidden;text-overflow:ellipsis;min-width:0}\`;
  document.head.append(st);
  const el = document.createElement('div'); el.id = '__extai'; el.setAttribute('role', 'status'); el.setAttribute('aria-live', 'polite');
  el.innerHTML = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M5.5 1.5v3M10.5 1.5v3M3.5 4.5h9v2.5a4.5 4.5 0 0 1-9 0zM8 11.5v3"/></svg><span></span>';
  document.body.append(el);
  window.__extAi = { set(o) { o = o || {}; el.classList.toggle('on', !!o.on); el.querySelector('span').textContent = o.text || ''; return true; } };
  return true; })()`;
module.exports = { BADGE_JS };
