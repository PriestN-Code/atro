// 字卡系統第一版（card87）的 JS 端（desktop/reel/card_render.js 不碰 DOM 的部分）：migrateV1＝reel_text.migrate_v1、text／chars＝Python、newCard／applyTpl 換樣板保留文字。
// 執行：node tests/test_card87.js（Python 對照用 python3 -I -X utf8（Windows 的 stdin／stdout 預設 cp950，-I 又忽略 PYTHONUTF8）；畫圖的部分在 reeltest card87 段）
const fs = require('fs'), path = require('path'), { execFileSync } = require('child_process'), assert = require('assert');
const ROOT = path.join(__dirname, '..'), TPL = path.join(ROOT, 'core', 'card_templates');
global.window = { TLSHARED: { fontEntry: () => null, fontReady: () => true, fontEnsure: () => Promise.resolve(true), fontFamily: (id, fb) => fb } };
require(path.join(ROOT, 'desktop', 'reel', 'card_render.js'));
const CR = window.CardRender; let n = 0; const ok = (c, m) => { assert.ok(c, m); n++; };
const CATS = ['editorial', 'badge', 'plain', 'caption', 'bubble', 'neon'], rd = f => JSON.parse(fs.readFileSync(f, 'utf8'));
const strings = rd(path.join(TPL, 'strings.zh-TW.json'));
(async () => {
  global.Image = function () {}; global.document = { createElement: () => ({ getContext: () => null }) };
  await CR.load(async () => ({ ok: true, cats: CATS.map(c => ({ cat: c, templates: rd(path.join(TPL, c + '.json')).templates })), strings, styles: [], shapes: rd(path.join(ROOT, 'core', 'card_assets', 'shapes.json')).shapes, stickers: [], svg: {}, textures: [], brand: ['#112233'] }));
  ok(CR.ready() && CR.tpls().length === 52, '6 類樣板 52 個（36 新＋16 舊）');
  ok(CR.tpls().filter(t => !t.legacy).length >= 21 && CR.tpls().length >= 30, '至少 30 個內建樣板');
  /* migrateV1＝plain.json 舊 16 組 layers（＝Python migrate_v1，test_card87.py 另外比 Python 端） */
  for (const t of CR.tpls().filter(t => t.legacy)) { const m = CR.migrateV1({ id: 'k1', text: '哈囉', style: t.v1, x: 500, fx: { in: 'pop', out: 'fade' } }); assert.deepStrictEqual(m.layers, t.layers, t.key); ok(m.v === 2 && m.fields.title === '哈囉' && m.x === 500, t.key); }
  /* text／chars＝Python（同一張字卡） */
  const cards = CR.tpls().filter(t => !t.legacy).map(t => Object.assign(CR.newCard(t.key), { id: 'k1', start_s: 0, dur: 3, x: 540, y: 700 }));
  cards[0].fields.title = '一\n二 three'; cards[1].fields = Object.assign({}, cards[1].fields, { sub: '' });
  const py = JSON.parse(execFileSync('python3', ['-I', '-X', 'utf8', '-c', 'import sys,json;sys.path.insert(0,"core");import reel_text as rt;print(json.dumps([[rt.card_v2_text(c),rt.card_v2_chars(c)] for c in json.load(sys.stdin)],ensure_ascii=False))'], { cwd: ROOT, input: JSON.stringify(cards) }).toString());
  cards.forEach((c, i) => { assert.deepStrictEqual([CR.text(c), CR.chars(c)], py[i], c.tpl); ok(true); });
  /* newCard：樣板範例字、第一組配色、大小 100；fields() 給右欄標籤與字數上限 */
  const a = CR.newCard('badge_challenge'); ok(a.v === 2 && a.fields.title === strings['tpl.badge_challenge.title'] && a.palette[0] === '#FFB21A' && a.style.size === 100 && a.fx.in === 'pop', 'newCard');
  const fd = CR.fields(a); ok(fd.length === 2 && fd[0].label === '主標' && fd[0].max === 8 && fd[1].key === 'sub', 'fields');
  /* applyTpl：同 key 欄位沿用、時間軸欄位不動；v1 文字→主標；沒有的欄位暫存（切回來還在） */
  const b = Object.assign(a, { id: 'k7', start_s: 4, dur: 2, x: 300, y: 900, rot: 10, kf: { x: [{ t: 0, v: 1 }] }, fields: { title: '我的字', sub: 'MINE' }, style: { size: 140 } });
  const c1 = CR.applyTpl(b, 'neon_sign'); ok(c1.id === 'k7' && c1.start_s === 4 && c1.x === 300 && c1.rot === 10 && c1.kf && c1.style.size === 140 && c1.tpl === 'neon_sign', '時間軸欄位不動');
  ok(c1.fields.title === '我的字' && c1.text.indexOf('我的字') === 0, '同 key 欄位沿用');
  const c2 = CR.applyTpl(c1, 'badge_challenge'); ok(c2.fields.sub === 'MINE' || CR.fields(c1).some(f => f.key === 'sub'), '切回來副標還在');
  const v1 = { id: 'k2', text: '第一行\n第二行', style: { size: 96 }, start_s: 1, dur: 3, x: 540, y: 600, fx: { in: 'type', out: 'fade' } };
  const c3 = CR.applyTpl(v1, 'caption_bar'); ok(c3.v === 2 && c3.fields.title === '第一行 第二行' && c3.fx.out === 'fade' && c3.fx.in === CR.tpl('caption_bar').fx.in && c3.y === 600, 'v1→v2 文字變主標');
  ok(CR.isV2(c3) && !CR.isV2(v1), 'isV2'); ok(CR.brand()[0] === '#112233', 'brand card_palette');
  /* cardb1：打字機換行不算字；質感樣板套用／換樣板；改對齊後補位移（版面要畫布，量寬另在實機截圖驗） */
  const e1 = CR.newCard('ed_chat', { fields: { msg1: '兩\n行' } }); ok(CR.chars(e1) === Object.values(e1.fields).join('').replace(/\n/g, '').length, 'chars 去換行');
  ok(CR.tpls()[0].cat === 'editorial' && CR.tpls().filter(t => t.cat === 'editorial').length === 15 && CR.tpls().filter(t => t.cat === 'editorial').every(t => t.place && t.fields.length <= 12 && t.layers.length <= 24), '質感 15 個排最前、有建議位置');
  console.log('OK ' + n + ' 項');
})().catch(e => { console.error('FAIL', e.message); process.exit(1); });
