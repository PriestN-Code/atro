// 短片字幕翻譯（B3）端到端（不開 Electron、不叫真 Claude）：造短片專案 → reel_text.py --tr-info 取待辦 → 用假 CLI（desktop/fixtures/fake_claude.js，同 main.js trBatch 的參數與提示）
// 分批翻 → 照 main.js trSave 寫 captions/captions_tr.json → 再問一次待辦（只剩 FAIL 句）→ 開關開／關時 reel_text.py（ASS 事件）跟著換字。
// 執行：node tests/test_reel_cap_tr.js（Python 預設用 ~/venvs/editdesk/bin/python，可用 KACHA_PY 指定）
const fs = require('fs'), os = require('os'), path = require('path'), assert = require('assert'), { execFileSync, spawnSync } = require('child_process');
const ROOT = path.join(__dirname, '..'), AC = require(path.join(ROOT, 'desktop', 'ai_chat.js'));
const PY = process.env.KACHA_PY || (process.platform === 'win32' ? 'python' : path.join(os.homedir(), 'venvs', 'editdesk', 'bin', 'python'));
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'reeltr-')), LOG = path.join(tmp, 'fake.log');
const py = (script, args) => JSON.parse(String(execFileSync(PY, ['-I', '-X', 'utf8', path.join(ROOT, 'core', script), '--project', tmp].concat(args), { cwd: ROOT, encoding: 'utf8', env: { ...process.env, PYTHONUTF8: '1' } })).trim().split(/\r?\n/).pop());
const sh = (ro, ...x) => path.join(tmp, ro, ...x); let n = 0; const ok = (c, m) => { assert.ok(c, m); n++; };
const story = [{ id: 's1', in_s: 0, out_s: 4, speed: 1, caption: 'Welcome to the show everyone', captions_auto: [{ t0: 0, t1: 2, text: 'Hello world, nice to meet you' }, { t0: 2, t1: 4, text: '這是中文句子' }] },
  { id: 's2', in_s: 0, out_s: 3, speed: 1, caption: '', captions_auto: [{ t0: 0, t1: 2, text: 'Hello world, nice to meet you' }, { t0: 2, t1: 3, text: 'FAIL this sentence never works' }] }];
const rd = py0 => { const r = spawnSync(PY, ['-I', '-X', 'utf8', '-c', 'import sys;sys.path.insert(0,"core");import common;print(common.rpath(sys.argv[1],"story.json"))', tmp], { cwd: ROOT, encoding: 'utf8' }); return r.stdout.trim(); };
const storyF = rd(); fs.mkdirSync(path.dirname(storyF), { recursive: true }); fs.mkdirSync(path.join(tmp, 'captions'), { recursive: true });
fs.writeFileSync(storyF, JSON.stringify({ story, media: [] })); const setF = path.join(path.dirname(storyF), 'settings.json');
const setTr = tr => fs.writeFileSync(setF, JSON.stringify({ captions: Object.assign({ enabled: true, source: 'both', style: { preset: 'clean', pos: 'bottom', size: 1 } }, tr ? { tr: true } : {}) }));
const ev = () => JSON.stringify(py('reel_text.py', []).events);   // ass_events（監視器預覽同一套字）
async function batch(items) {   // = main.js trBatch：同一組參數與提示丟給（假）CLI
  return new Promise(res => { const p = require('child_process').spawn(process.execPath, [path.join(ROOT, 'desktop', 'fixtures', 'fake_claude.js')].concat(AC.translateArgs('claude-haiku-5-5', true)), { env: { ...process.env, FAKE_CLAUDE_LOG: LOG } });
    let out = ''; p.stdout.on('data', d => { out += d; }); p.on('exit', code => res({ code, out })); p.stdin.end(AC.translatePrompt(items)); }); }
(async () => {
  setTr(false); let t = py('reel_text.py', ['--tr-info']);
  ok(t.total === 4 && t.done === 0 && t.todo.length === 3, '待辦：4 條要翻（手打標題＋3 句英文），同句只列一次＝3 個');
  ok(ev().includes('Hello'), '開關關：ASS 是原文'); ok(!ev().includes('【譯】'), '開關關：沒有譯文');
  // 翻（批次＝AC.TR_BATCH；一批沒翻到的再試一次，同 trRun）
  let got = {}, left = t.todo;
  for (let k = 0; k < 2 && left.length; k++) { const r = await batch(left), arr = r.code === 0 ? AC.parseTranslate(r.out, left.length) : []; left.forEach((it, j) => { if (arr[j]) got[it.h] = arr[j]; }); left = t.todo.filter(it => !got[it.h]); }
  ok(Object.keys(got).length === 2 && left.length === 1 && left[0].t.startsWith('FAIL'), '假 CLI：FAIL 句兩次都沒翻到，其他 2 句翻好');
  ok((fs.readFileSync(LOG, 'utf8').match(/^translate /mg) || []).length === 2, '呼叫 2 次：第一批 3 句、第二次只重送沒翻到的 1 句');
  const cf = path.join(tmp, 'captions', 'captions_tr.json'); fs.writeFileSync(cf, JSON.stringify({ v: 1, tr: got }, null, 1));   // = main.js trSave
  t = py('reel_text.py', ['--tr-info']); ok(t.total === 4 && t.done === 3 && t.todo.length === 1, '翻好後只剩 FAIL 句（保留原文、下次再補）');
  ok(t.map['Hello world, nice to meet you'] === '【譯】Hello world, nice to meet you' && t.map['Welcome to the show everyone'], '對照表（監視器用）：原文→譯文');
  ok(ev().includes('Hello') && !ev().includes('【譯】'), '開關還是關：仍是原文（翻好不會自己換）');
  setTr(true); const e1 = ev(); ok(e1.includes('【譯】') && !e1.includes('Hello world'), '開關開：監視器 ASS 換成譯文'); ok(e1.includes('FAIL this') && !e1.includes('【譯】FAIL'), '沒翻成的句子顯示原文'); ok(e1.includes('這是中文句子'), '中文句子原樣');
  setTr(false); ok(ev().includes('Hello'), '關回原文');
  assert.ok(JSON.parse(fs.readFileSync(storyF, 'utf8')).story[0].captions_auto[0].text === 'Hello world, nice to meet you'); ok(true, '母資料（story.json）不變');
  fs.rmSync(tmp, { recursive: true, force: true }); console.log('test_reel_cap_tr.js：' + n + ' 項通過');
})().catch(e => { console.error(e); try { fs.rmSync(tmp, { recursive: true, force: true }); } catch (x) {} process.exit(1); });
