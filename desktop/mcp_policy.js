/* Atro MCP 政策（純函式，2026-12-05）：外部 AI 叫的指令分三級。main.js（/mcp/run）與 mcp_server.js（工具提示）共用，tests/test_atromcp.js 核對。
   read＝只讀（state.*）；edit＝一般剪輯（可用 Atro 的復原還原）；danger＝破壞性或對外產出，App 要先跳確認視窗給使用者按。
   appConfirm＝指令自己會在 App 開確認視窗（flow.*：等使用者按開始），不重複確認。 */
const DANGER = new Set(['track.delete', 'bin.remove', 'clip.removeSource', 'flow.export']);
const APP_CONFIRM = new Set(['flow.group', 'flow.runAll', 'flow.step', 'flow.continue']);
const DANGER_WORD = /(^|\.)(delete|remove|clear|reset|wipe|purge|overwrite|erase)/i;
function classify(id) {
  id = String(id || '');
  if (APP_CONFIRM.has(id)) return 'appConfirm';
  if (DANGER.has(id) || DANGER_WORD.test(id)) return 'danger';
  if (/^state\./.test(id)) return 'read';
  return 'edit';
}
/* 給 AI 看的指令清單：加上 risk，不放函式 */
const annotate = list => (Array.isArray(list) ? list : []).map(c => Object.assign({}, c, { risk: classify(c.id) }));
module.exports = { classify, annotate, DANGER, APP_CONFIRM };
