(() => {
  try {
    const lum = c => { const m = (c.match(/\d+(\.\d+)?/g) || [0, 0, 0]).map(Number); const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(m[0]) + 0.7152 * f(m[1]) + 0.0722 * f(m[2]); };
    const bgOf = el => { let e = el; while (e) { const b = getComputedStyle(e).backgroundColor; if (b && b !== 'rgba(0, 0, 0, 0)' && b !== 'transparent') return b; e = e.parentElement; } return 'rgb(255, 255, 255)'; };
    const cr = (a, b) => { const x = lum(a), y = lum(b); return Number(((Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05)).toFixed(2)); };
    const sels = { '頂列標題 .top h1 .ps': '.top h1 .ps', '模式分頁 .seg button': '.seg button[aria-pressed="true"]', '進度條步名 .fb': '.flowbar .fb span:last-child', '左導覽 .nav button': '.nav button[aria-current="true"]', '頁標 .main>.ph': '.main > .ph', '頁標右側 .u-mute': '.main > .ph .u-mute', '步驟名 .shead .nm b': '.shead .nm b', '步驟狀態 .shead .st': '.shead .st', '參數名 .prow .pl': '.prow .pl, .prm .pl', '參數群組標 .pgroup h4, .gh': '.pgroup h4, .gh, .pg-title', '進階 summary': 'details.adv > summary', '說明 ?': '.q', '按鈕 .btn': '.btn', '主按鈕 .btn.pri': '.btn.pri', '欄位值 .field, select': '.field, .ddw .dd, .nbox input', '卡片內說明文字': '.hint, .sub, .u-mute' };
    const out = {};
    for (const [k, sel] of Object.entries(sels)) { const el = document.querySelector(sel); if (!el) { out[k] = null; continue; } const cs = getComputedStyle(el); out[k] = { fs: cs.fontSize, fw: cs.fontWeight, ls: cs.letterSpacing, lh: cs.lineHeight, color: cs.color, contrast: cr(cs.color, bgOf(el)), text: (el.textContent || '').trim().slice(0, 14) }; }
    return out;
  } catch (e) { return { error: String(e) }; }
})()
