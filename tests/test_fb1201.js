// fb1201：訪談 AI 流程列狀態（grpInfo）。從 preview.html 抽出函式在 node 跑；用法：node tests/test_fb1201.js [preview.html 路徑，預設 desktop/preview.html]
const fs = require('fs'), path = require('path'), assert = require('assert');
const file = process.argv[2] || path.join(__dirname, '..', 'desktop', 'preview.html'); const src = fs.readFileSync(file, 'utf8');
const loc = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'locales', 'zh-TW.json'), 'utf8'));
const grab = (a, b) => { const i = src.indexOf(a); assert(i >= 0, '找不到 ' + a); const j = src.indexOf(b, i); assert(j > i, '找不到結尾 ' + b); return src.slice(i, j); };
const code = [grab("const RUNK =", "function jumpFlag"), grab("function runText(", "function flowChip"), grab("function runElapsed(", "function runText(")].join('\n');
const LC = { t: (k, o) => { let v = loc[k]; if (v == null) return '<' + k + '>'; for (const [a, b] of Object.entries(o || {})) v = v.replace('{' + a + '}', b); return v; } };
const fmtMS = s => String(Math.round(s));
const mod = new Function('LC', 'fmtMS', code + '; return { grpInfo, typeof_grpOwner: typeof grpOwner };')(LC, fmtMS);
const talk = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'core', 'logic_template.json'), 'utf8')).flows.talk;
const F = { steps: talk.steps, groups: talk.groups }; const shown = F.groups.filter(g => !g.hidden && g.id !== 'full');
const run = Date.now() / 1000 - 30;
const infos = (steps, cur) => Object.fromEntries(shown.map(g => [g.id, mod.grpInfo(g, F, steps, cur)]));
let bad = 0; const t = (n, f) => { try { f(); console.log('✓', n); } catch (e) { bad++; console.log('✗', n, '—', e.message); } };
// 全部執行（rs.group = full）：sync 在跑 → ①AI分析要顯示進行中，其他列是排隊中
const full = { setup: { state: 'done' }, sync: { state: 'running', started_at: run } };
t('全部執行：正在跑的那一列是 running', () => assert.strictEqual(infos(full, 'full').analyze.state, 'running'));
t('全部執行：其他列是排隊中（不是 pending）', () => { const r = infos(full, 'full'); assert.strictEqual(r.camswitch.state, 'queued'); assert(/排隊/.test(r.camswitch.text), r.camswitch.text); });
t('全部執行：進行中那列有進度比例', () => { const r = infos(full, 'full').analyze; assert(r.frac > 0 && r.frac < 1, String(r.frac)); });
t('全部執行：跑到 switch → ②才是 running，①不是 running', () => { const r = infos({ setup: { state: 'done' }, sync: { state: 'done' }, cam_check: { state: 'done' }, transcript: { state: 'done' }, captions: { state: 'done' }, switch: { state: 'running', started_at: run } }, 'full'); assert.strictEqual(r.camswitch.state, 'running'); assert.strictEqual(r.analyze.state, 'done'); });
t('按單一群組：只有那一組 running', () => { const r = infos(full, 'analyze'); assert.strictEqual(r.analyze.state, 'running'); assert.strictEqual(r.camswitch.state, 'queued'); });
t('沒有任何步驟在跑：寫「尚未執行」，不寫排隊', () => { const r = infos({}, null).analyze; assert.strictEqual(r.state, 'pending'); assert(!/排隊/.test(r.text) && /尚未/.test(r.text), r.text); });
console.log(bad ? '紅 ' + bad : '全綠'); process.exit(bad ? 1 : 0);
