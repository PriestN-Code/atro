// 待確認清單「不使用」寫進專案檔、重開不再出現（desktop/main.js 的 reviewItems／reviewDrop）。用法：node tests/test_review_none.js
'use strict';
const fs = require('fs'), os = require('os'), path = require('path'), assert = require('assert');
const src = fs.readFileSync(path.join(__dirname, '..', 'desktop', 'main.js'), 'utf8');
const i = src.indexOf('const REVIEW = {'), j = src.indexOf('\nfunction reviewDrop('), k = src.indexOf('\n}', j); assert(i > 0 && j > i && k > j);
const readJson = f => { try { return JSON.parse(fs.readFileSync(f, 'utf8')); } catch (e) { return null; } };
const open = () => { const T = new Map(); return Object.assign(new Function('path', 'readJson', 'TASKS', 'taskPush', 'taskUpd', 'AS', src.slice(i, k + 2) + '; return { reviewItems, reviewDrop, reviewPoll };')(path, readJson, T, () => {}, (id, o) => T.set(id, Object.assign({ id }, o)), { writeAtomic: (f, s) => fs.writeFileSync(f, s) }), { T }); };   // 每叫一次＝重開 App
const d = fs.mkdtempSync(path.join(os.tmpdir(), 'review_')), f = path.join(d, 'project.json'), imp = rel => ({ rel, role: 'unused', channel: null, stream: null, reason: 'r' });
const u = (file, x) => Object.assign({ file, level: 'low', why: 'no_overlap', by: 'head', offset_s: 0, confirmed: false }, x);
try {
  const P = { podcast: { sync_unsure: { wide: u('w.mp4'), main_audio: u('m.wav'), 'src:A': u('a.wav'), A: u('bad.mp4', { why: 'unreadable', offset_s: null }), '續錄 w2.mp4': u('w2.mp4', { level: 'mid' }) } }, import_pending: { n: 4, items: [imp('a.mp4'), imp('sub/a.mp4'), imp('sub/b.mp4'), { rel: 'c.wav', role: 'unused', channel: 1, reason: '' }] } };
  fs.writeFileSync(f, JSON.stringify(P)); const keys = () => open().reviewItems(d).map(x => x.key || x.rel);
  assert.deepStrictEqual(keys(), ['wide', 'main_audio', 'src:A', 'A', '續錄 w2.mp4', 'a.mp4', 'sub/a.mp4', 'sub/b.mp4']);
  open().reviewDrop(d, ['sub/a.mp4']); assert.deepStrictEqual(keys().slice(5), ['a.mp4', 'sub/b.mp4']);                       // 根目錄同名的不能一起收掉
  open().reviewDrop(d, ['/素材/sub/b.mp4']); assert.deepStrictEqual(keys().slice(5), ['a.mp4']);                              // 接上去時給絕對路徑
  for (const key of Object.keys(P.podcast.sync_unsure)) { const p = readJson(f); (p.podcast.sync_fix = p.podcast.sync_fix || {})[key] = { mode: 'ignore' }; fs.writeFileSync(f, JSON.stringify(p)); assert(!keys().includes(key), key); }   // 決定已寫、重跑還沒跑完就重開
  { const p = readJson(f); p.podcast.sync_fix.wide = { mode: 'tc' }; fs.writeFileSync(f, JSON.stringify(p)); assert(keys().includes('wide')); p.podcast.sync_fix.wide = { mode: 'ignore' }; fs.writeFileSync(f, JSON.stringify(p)); }
  open().reviewDrop(d, ['a.mp4']); const A = open(); A.reviewPoll(d); assert.deepStrictEqual(A.reviewItems(d), []); assert(!A.T.has('review'));
  console.log('test_review_none OK');
} finally { fs.rmSync(d, { recursive: true, force: true }); }
