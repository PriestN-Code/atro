#!/usr/bin/env node
/* 指令列控制（2026-11-06）：透過 main.js 的本機 ai hook server（127.0.0.1、隨機埠＋token，寫在 <HOME>/logs/ai_hooks.json）呼叫編輯器的指令登錄表（desktop/commands.js）。
   node desktop/cli.js list [--md]            列出全部指令（JSON；--md＝knowledge/指令清單.md 的表格）
   node desktop/cli.js run <id> '<json 參數>'   執行一個指令 → {ok, result|error}
   node desktop/cli.js shot <path.png>        截編輯器畫面
   node desktop/cli.js fetch <檔案網址> --license <授權> [--author <作者>] [--page <來源頁>] [--title <名稱>]   抓素材（aifetch：＝run asset.fetch；只收圖片／影片／音檔，授權不明拒絕）
   node desktop/cli.js report --kind <種類> --error <錯誤> [--solution <解決辦法>] [--resolved yes|no] [--steps <重現>]   G10：AI 錯誤自動回報（使用者同意才送；同一錯誤一次只送一筆）
   node desktop/cli.js tutor                  教學：當次專案的白話狀態＋數字（版面、機位、長度、流程做到哪、字幕、短片段數…）→ {ok, text, facts, next}
   node desktop/cli.js point <目標> [--say <說明>] [--wait] [--timeout <秒>] [--hold <秒>] [--step <2/6>]   教學指向：假游標滑到目標、外框發光＋其餘微暗＋說明泡泡；
                                              --wait＝換你按（等使用者自己點到才回 clicked；Esc／跳過＝skipped；逾時＝timeout，最多 110 秒）。目標 id 見 knowledge/AI教學卡.md
   node desktop/cli.js point --list｜--clear  列出兩頁現在找得到的目標／收掉指向
   node desktop/cli.js memory add --text <一句做法> [--scope all|reel|talk] [--topic hook|pace|cut|words|caption|card|music|frame|color|flow|other] [--src said|taught]   AI 記憶：寫入「我的規則」（成功才回 ok；回應帶同主題的舊規則 similar；對話裡由 App 顯示「已記住」小卡）
   node desktop/cli.js memory list｜edit <id> [--text …] [--scope …] [--topic …]｜del <id>｜undo｜used <id,id>   看／改／刪／復原上一個變更／記下哪幾條規則這回合有用到
   HOME：環境變數 EDITDESK_HOME，或 --home <資料夾>；都沒有＝預設使用者資料夾（Windows %APPDATA%\Atro、Mac ~/Library/Application Support/Atro；舊名「剪輯指令台」只在新的不存在時沿用）。
   程式要開著（AI 處理中時 cmd_run 會被擋，同 AI_BLOCK）。結束碼：0 成功、1 指令失敗、2 連不上。 */
const fs = require('fs'), path = require('path'), os = require('os'), http = require('http');
const argv = process.argv.slice(2); let home = process.env.EDITDESK_HOME || '';
{ const i = argv.indexOf('--home'); if (i >= 0) { home = argv[i + 1] || ''; argv.splice(i, 2); } }
if (!home) home = require('./home_migrate').defaultDir({ base: process.platform === 'darwin' ? path.join(os.homedir(), 'Library', 'Application Support') : (process.env.APPDATA || path.join(os.homedir(), 'AppData', 'Roaming')) });   // rename14：Atro；只有舊名「剪輯指令台」存在時沿用
function endpoint() {
  const f = path.join(home, 'logs', 'ai_hooks.json'); let s = '';
  try { s = fs.readFileSync(f, 'utf8'); } catch (e) { return null; }
  const m = /127\.0\.0\.1:(\d+)\/ai\/\w+\?t=([0-9a-f]+)/.exec(s); return m ? { port: Number(m[1]), tok: m[2] } : null;
}
function call(ep, p, body) {
  return new Promise((res, rej) => {
    const data = Buffer.from(JSON.stringify(body || {}), 'utf8');
    const rq = http.request({ host: '127.0.0.1', port: ep.port, path: p + '?t=' + ep.tok, method: 'POST', headers: { 'content-type': 'application/json', 'content-length': data.length }, timeout: 120000 }, rs => {
      let b = ''; rs.setEncoding('utf8'); rs.on('data', d => { b += d; }); rs.on('end', () => { try { res(JSON.parse(b)); } catch (e) { rej(new Error('回應不是 JSON：' + b.slice(0, 200))); } });
    });
    rq.on('timeout', () => rq.destroy(new Error('逾時'))); rq.on('error', rej); rq.end(data);
  });
}
const cell = s => String(s == null ? '' : s).replace(/\|/g, '\\|').replace(/\n/g, ' ');
function md(list) {
  const pr = p => Object.entries(p || {}).map(([k, v]) => '`' + k + '`:' + (v.type || 'any') + (v.required ? '（必填）' : '') + (v.enum ? '＝' + v.enum.join('/') : '')).join('<br>');
  const L = ['# 指令清單', '', '由 `node desktop/cli.js list --md` 產生（' + new Date().toLocaleDateString('sv-SE') + '，' + list.length + ' 個指令）。鍵位＝產生當下的鍵位慣例；auto＝畫面元件的 `data-auto`；選單＝右鍵選單的 act。', '',
    '| id | 群組 | 說明 | 參數 | 鍵位 | auto id／選單 |', '|---|---|---|---|---|---|'];
  for (const c of list) L.push('| `' + cell(c.id) + '` | ' + cell(c.group) + ' | ' + cell(c.label) + ' | ' + cell(pr(c.params)) + ' | ' + cell([].concat(c.keys || []).join('、')) + ' | ' + cell([c.auto, ...(c.menu || [])].filter(Boolean).join('<br>')) + ' |');
  return L.join('\n') + '\n';
}
(async () => {
  const [sub, a1, a2] = argv; const ep = endpoint();
  if (!sub || !/^(list|run|shot|report|fetch|point|tutor|memory)$/.test(sub)) { console.error('用法：node desktop/cli.js list [--md]｜run <id> \'<json>\'｜tutor｜memory add|list|edit|del|undo｜point <目標> [--say <說明>] [--wait] [--timeout 秒] [--hold 秒] [--step 2/6]｜point --list｜point --clear｜shot <path.png>｜fetch <網址> --license <授權> [--author <作者>] [--page <來源頁>] [--title <名稱>]｜report --kind <step_failed|handoff_check|install_login|ai_cmd_error> --error <文字> [--solution <文字>] [--resolved yes|no] [--steps <文字>]  [--home <HOME>]'); process.exit(2); }
  if (!ep) { console.error('找不到 ' + path.join(home, 'logs', 'ai_hooks.json') + '：程式沒開，或 HOME 不對（設 EDITDESK_HOME 或 --home）'); process.exit(2); }
  let r;
  try {
    if (sub === 'list') r = await call(ep, '/cmd/list');
    else if (sub === 'run') { let args = {}; if (a1 == null) throw new Error('缺指令 id'); if (a2) { try { args = JSON.parse(a2); } catch (e) { throw new Error('參數不是 JSON：' + a2); } } r = await call(ep, '/cmd/run', { id: a1, args }); }
    else if (sub === 'fetch') { if (!a1 || /^--/.test(a1)) throw new Error('缺檔案網址'); const o = { url: a1 }; for (let i = 2; i < argv.length; i += 2) { const k = /^--(license|author|page|title)$/.exec(argv[i]); if (!k) throw new Error('未知參數：' + argv[i]); o[k[1]] = argv[i + 1] == null ? '' : argv[i + 1]; } r = await call(ep, '/cmd/run', { id: 'asset.fetch', args: o }); }
    else if (sub === 'memory') {   /* AI 記憶：add／list／edit／del／undo／used → /cmd/memory（App 端驗證、寫檔、對話裡出小卡） */
      if (!/^(add|list|edit|del|undo|used)$/.test(a1 || '')) throw new Error('用法：memory add --text … [--scope all|reel|talk] [--topic …]｜list｜edit <id> [--text …]｜del <id>｜undo｜used <id,id>');
      const o = { op: a1 === 'list' ? 'list' : a1 }; let i = 2; if (/^(edit|del|used)$/.test(a1)) { if (!a2 || /^--/.test(a2)) throw new Error('缺規則 id'); if (a1 === 'used') o.ids = a2.split(',').filter(Boolean); else o.id = a2; i = 3; }
      for (; i < argv.length; i += 2) { const k = /^--(text|scope|topic|src)$/.exec(argv[i]); if (!k) throw new Error('未知參數：' + argv[i]); o[k[1]] = argv[i + 1] == null ? '' : argv[i + 1]; }
      r = await call(ep, '/cmd/memory', o); }
    else if (sub === 'tutor') r = await call(ep, '/cmd/tutor', {});
    else if (sub === 'point') { const o = {}; let i = 1; if (a1 === '--list') o.list = true; else if (a1 === '--clear') o.clear = true; else { if (!a1 || /^--/.test(a1)) throw new Error('缺目標（例：cat:cap、export、clip:2；--list 看有哪些）'); o.target = a1; }
      for (i = 1; i < argv.length; i++) { const k = argv[i]; if (i === 1 && !/^--/.test(k)) continue; if (k === '--list' || k === '--clear') continue; if (k === '--wait') { o.wait = true; continue; } const m = /^--(say|timeout|hold|step)$/.exec(k); if (!m) throw new Error('未知參數：' + k); const v = argv[++i]; o[m[1]] = m[1] === 'hold' ? Number(v) * 1000 : m[1] === 'timeout' ? Number(v) : v == null ? '' : v; }
      r = await call(ep, '/cmd/point', o); }
    else if (sub === 'report') { const o = {}; for (let i = 1; i < argv.length; i += 2) { const k = /^--(kind|error|solution|resolved|steps)$/.exec(argv[i]); if (!k) throw new Error('未知參數：' + argv[i]); o[k[1]] = argv[i + 1] == null ? '' : argv[i + 1]; } r = await call(ep, '/cmd/report', o); }
    else { if (!a1) throw new Error('缺輸出路徑'); r = await call(ep, '/cmd/shot', { path: path.resolve(a1) }); }
  } catch (e) { console.error(String(e.message || e)); process.exit(2); }
  if (sub === 'list' && argv.includes('--md') && r && Array.isArray(r.list)) process.stdout.write(md(r.list));
  else process.stdout.write(JSON.stringify(r, null, 1) + '\n');
  process.exit(r && (r.ok || Array.isArray(r.list)) ? 0 : 1);
})();
