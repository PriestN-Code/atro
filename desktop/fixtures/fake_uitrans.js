/* 假 AI 的「介面翻譯」（aitrans 測試用；fake_claude.js／fake_codex.js 共用）：輸入 {strings:{鍵:原文}} → {鍵:'〔代碼〕原文'}（佔位符、標籤原樣保留）。
   原文含標記時（測試用的來源檔才有）：UTBREAK＝每次都弄壞佔位符（{x}→x）；UTFLAKY＝第一次弄壞、第二次正常（測重試）；UTDROP＝不回這個鍵；UTSLOW＝這批等 3 秒（測停止）。
   環境變數 FAKE_UITR_FAIL=1＝整個呼叫失敗（結束碼 1，模擬沒登入）；FAKE_UITR_LOG＝每次呼叫記一行「uitrans <代碼> <條數> <第一個鍵>」（同時用來判斷 UTFLAKY 第幾次）。 */
const fs = require('fs');
async function translate(inp, code) {
  const logf = process.env.FAKE_UITR_LOG, seen = (() => { try { return logf ? fs.readFileSync(logf, 'utf8') : ''; } catch (e) { return ''; } })();
  let o = {}; try { o = JSON.parse(inp); } catch (e) {} const S = (o && o.strings) || {}; const ks = Object.keys(S);
  if (logf) try { fs.appendFileSync(logf, 'uitrans ' + code + ' ' + ks.length + ' ' + (ks[0] || '') + ' ' + ks.filter(k => /UTFLAKY/.test(S[k])).join(',') + '\n'); } catch (e) {}
  if (process.env.FAKE_UITR_FAIL === '1') return { fail: 'Error: not logged in · Please run /login' };
  if (ks.some(k => /UTSLOW/.test(S[k]))) await new Promise(r => setTimeout(r, 3000));
  const r = {};
  for (const k of ks) {
    const v = String(S[k]);
    if (/UTDROP/.test(v)) continue;
    const brk = /UTBREAK/.test(v) || (/UTFLAKY/.test(v) && !new RegExp('\\b' + k.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '\\b').test(seen));
    r[k] = '〔' + code + '〕' + (brk ? v.replace(/\{(\w+)\}/g, '$1') : v);
  }
  return { out: r };
}
module.exports = { translate };
