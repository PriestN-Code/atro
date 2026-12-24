/* 語言檔載入器（N3）：主程序（require）、桌面頁面（panel-preload 以 APP.locale 轉出）、指令台（build_logic_page 內嵌）共用同一份。
   資料＝{ 'zh-TW': {鍵: 文字}, en: {...}, ja: {...} }；鍵＝用途（點分層，如 export.rx.tgPick）、文字內 {n}／{0} 是佔位符。缺字回退繁中，繁中也沒有就回鍵本身。
   使用者語言（aitrans：AI 翻的 ko／fr…，放 <App 資料夾>/locales/<代碼>.json，見 desktop/uitrans.js）：缺字順序＝使用者語言 → 英文 → 繁中（內建的英日仍直接回退繁中）。
   格式與新增字串的做法見 knowledge/設計_語言檔.md。 */
(function (root, factory) { if (typeof module === 'object' && module.exports) module.exports = factory(); else root.Locale = factory(); })(this, function () {
  const BASE = 'zh-TW', ALIAS = { zh: 'zh-TW', 'zh-tw': 'zh-TW', 'zh-Hant': 'zh-TW', 'zh-Hant-TW': 'zh-TW' }, BUILTIN = ['zh-TW', 'en', 'ja'];
  const norm = l => ALIAS[l] || l || BASE;
  const chain = l => { l = norm(l); return l === BASE ? [BASE] : BUILTIN.includes(l) ? [l, BASE] : [l, 'en', BASE]; };   /* 缺字回退順序（空字串＝沒翻，也回退） */
  const fill = (s, p) => String(s).replace(/\{(\w+)\}/g, (m, x) => (p && p[x] != null ? String(p[x]) : m));   /* p 可以是物件（{n}）或陣列（{0}） */
  function create(data, meta) {
    data = data || {}; meta = meta || {};
    const pick = (key, ch) => { for (const c of ch) { const d = data[c]; if (d && typeof d[key] === 'string' && (d[key] || c === BASE)) return d[key]; } return null; };
    const DEF = meta.lang || BASE;   /* i18nfix：沒帶語言的 t()／group() 用這個（頁面＝目前介面語言，主程序 locLoad 不給＝繁中） */
    const raw = (key, lang) => pick(key, chain(lang || DEF));
    return {
      t: (key, p, lang) => { const s = raw(key, lang); return s == null ? key : fill(s, p); },
      has: key => raw(key, BASE) != null,
      supports: lang => !!data[norm(lang)],
      /* 取一組：group('side') → { gNoneH: '…', term: { mac: '…' } }；值保持原樣（佔位符不代入），缺字逐鍵回退繁中 */
      group: (prefix, lang) => {
        const out = {}, pre = prefix + '.', put = (k, v) => { const parts = k.slice(pre.length).split('.'); let o = out; for (let i = 0; i < parts.length - 1; i++) o = (o[parts[i]] = o[parts[i]] && typeof o[parts[i]] === 'object' ? o[parts[i]] : {}); o[parts[parts.length - 1]] = v; };
        const b = data[BASE] || {}, ch = chain(lang || DEF);
        for (const k of Object.keys(b)) if (k.startsWith(pre)) put(k, pick(k, ch));
        return out;
      },
      data,
      lang: norm(DEF),          /* 預設語言（i18nfix） */
      names: meta.names || {},   /* 使用者語言的自稱名（{ko:'한국어'}） */
      user: meta.user || [],     /* 使用者語言代碼清單 */
    };
  }
  function vet(str, data, check) {   /* 只留：值是字串、原文存在、check 通過 */
    const out = {}, zh = data[BASE] || {}, en = data.en || {};
    for (const k of Object.keys(str)) { const v = str[k], src = typeof en[k] === 'string' && en[k] ? en[k] : zh[k]; if (typeof v !== 'string' || typeof src !== 'string') continue; let bad = true; try { bad = check(k, src, v); } catch (e) {} if (!bad) out[k] = v; }
    return out;
  }
  /* Node：讀資料夾裡的 <語言>.json（底線開頭的是註解／清單檔，不載入） */
  /* userDir（可省）：使用者語言檔 {lang, name, strings:{…}}；內建三語的代碼一律不收（安裝包的為準） */
  function load(dir, fs, path, userDir, check) {   /* check（可省）：(鍵, 原文, 譯文) → 真值＝不合格，該條丟掉退回內建語言（M5：手動放進去的語言檔也要驗） */
    fs = fs || require('fs'); path = path || require('path'); const data = {}, names = {}, user = [];
    for (const f of fs.readdirSync(dir)) if (/\.json$/.test(f) && !/^_/.test(f)) { try { data[f.replace(/\.json$/, '')] = JSON.parse(fs.readFileSync(path.join(dir, f), 'utf8')); } catch (e) {} }
    let uf = []; try { uf = userDir ? fs.readdirSync(userDir) : []; } catch (e) {}
    for (const f of uf) { const c = f.replace(/\.json$/, ''); if (!/\.json$/.test(f) || /^_/.test(f) || data[c] || BUILTIN.includes(norm(c))) continue;
      try { const j = JSON.parse(fs.readFileSync(path.join(userDir, f), 'utf8')); if (j && j.strings && typeof j.strings === 'object') { data[c] = check ? vet(j.strings, data, check) : j.strings; names[c] = String(j.name || c); user.push(c); } } catch (e) {} }
    return create(data, { names, user });
  }
  return { create, load, norm, fill, chain, BASE, BUILTIN };
});
