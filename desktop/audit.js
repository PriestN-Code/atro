(() => {
  try {
    const lum = c => { const m = (c.match(/\d+(\.\d+)?/g) || [0, 0, 0]).map(Number); const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(m[0]) + 0.7152 * f(m[1]) + 0.0722 * f(m[2]); };
    const bgOf = el => { let e = el; while (e) { const cs = getComputedStyle(e), b = cs.backgroundColor, gi = cs.backgroundImage || '';   /* audit88 F4：硬體主題＝透明底＋漸層圖 → 取漸層裡不透明色標的平均當底色 */
      if (/gradient/.test(gi)) { const cl = (gi.match(/rgba?\([^)]*\)/g) || []).map(x => (x.match(/\d+(\.\d+)?/g) || []).map(Number)).filter(m => m.length < 4 || m[3] >= 0.99); if (cl.length) return 'rgb(' + [0, 1, 2].map(i => Math.round(cl.reduce((a, m) => a + m[i], 0) / cl.length)).join(', ') + ')'; }
      if (b && b !== 'rgba(0, 0, 0, 0)' && b !== 'transparent') return b; e = e.parentElement; } return 'rgb(255, 255, 255)'; };
    const cr = (a, b) => { const x = lum(a), y = lum(b); return Number(((Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05)).toFixed(2)); };
    return [...document.querySelectorAll('.bar .t, .bar .cwd, .bar button, .hd b, .hd span:not(.sp), .hd select, .send, textarea')].map(el => {
      const cs = getComputedStyle(el);
      return { el: (el.id || el.className || el.tagName.toLowerCase()).slice(0, 12), fs: cs.fontSize, h: el.offsetHeight, contrast: cr(cs.color, bgOf(el)), ph: el.tagName === 'TEXTAREA' ? cr(getComputedStyle(el, '::placeholder').color, cs.backgroundColor) : undefined };
    });
  } catch (e) { return { error: String(e) }; }
})()
