// B：挑句檢查列的規則（desktop/tlshared.js REELCHK）——只提示、不擋。node tests/test_reel_check.js
const fs = require('fs'), path = require('path'), assert = require('assert');
const tl = fs.readFileSync(path.join(__dirname, '..', 'desktop', 'tlshared.js'), 'utf8');
const i = tl.indexOf('  const REELCHK = (() => {'), j = tl.indexOf('\n  })();', i); assert(i >= 0 && j > i, 'REELCHK block');
const R = new Function(tl.slice(i, j + 8) + '\nreturn REELCHK;')();
let pass = 0; const ok = (c, m) => { assert(c, m); pass++; console.log('PASS ' + m); };
const sent = (who, a, text) => { const d = 0.3; return { s: a, e: a + d * text.length, speaker: who, w: [...text].map((ch, k) => [+(a + k * d).toFixed(2), +(a + (k + 1) * d).toFixed(2), ch]) }; };
// 錄音機秒：甲 0–3（一句 10 字）、乙 5–8、甲 20–25、乙 40–44（「所以」開頭）
const A = sent('甲', 0, '我們一開始很掙扎。'), B = sent('乙', 5, '後來才想通了。'), C = sent('甲', 20, '然後我們就出發，到了山頂。'), D = sent('乙', 40, '所以大家都笑了。');
const SEGS = [A, B, C, D], pick = (s, k0, k1) => s.w.slice(k0, k1 == null ? s.w.length : k1).map(w => [w[0], w[1], s.speaker]);
const keys = r => r.items.map(x => x.k);

let r = R.check(pick(A, 0).concat(pick(B, 0)), SEGS, []);
ok(r.n === 2 && Math.abs(r.t - (A.e - A.s + B.e - B.s)) < 0.01, '兩句：句數與總長');
ok(keys(r).includes('left') && r.items[0].lvl === 'info' && r.items[0].v.s === Math.round(45 - r.t), '不到目標：只說還差幾秒（info，不是警告）');
ok(keys(r).includes('ok') && !r.items.some(x => x.lvl === 'warn'), '整句開頭整句結尾＝沒有警告');

r = R.check(pick(A, 3), SEGS, []);
ok(keys(r).includes('open') && !keys(r).includes('ok'), '從句子中間開始＝開頭不在句首');
r = R.check(pick(A, 0, 5), SEGS, []);
ok(keys(r).includes('end'), '停在句子中間＝結尾不在句尾');
ok(R.check(pick(C, 8), SEGS, []).items.some(x => x.k === 'open'), '「，」之後的字不是句首（逗號不算句子結束）');
ok(!R.check(pick(A, 0, 8), SEGS, []).items.some(x => x.k === 'end'), '句子只剩標點沒挑＝結尾還算句尾');
r = R.check(pick(C, 0, 12), SEGS, []);
ok(keys(r).includes('ctx') && !keys(r).includes('open'), '句首是「然後」＝像接著上文');
r = R.check(pick(D, 0), SEGS, []);
ok(keys(r).includes('ctx'), '句首是「所以」＝像接著上文');
ok(R.check(pick(A, 0), SEGS, []).items.every(x => x.k !== 'ctx'), '「我們」不算上文詞');

// 鉤子：第一個範圍超過 6 秒
const L = sent('甲', 100, '這是一句非常非常非常非常非常非常非常非常非常非常長的話。');
r = R.check(pick(L, 0), [L], []);
ok(keys(r).includes('hook') && r.items.find(x => x.k === 'hook').v.s > 6, '鉤子超過 6 秒＝偏長');
ok(!keys(R.check(pick(A, 0), SEGS, [])).includes('hook'), '鉤子 2.7 秒不提醒');

// 長度
const many = []; for (let k = 0; k < 9; k++) many.push(...pick(sent('甲', 200 + k * 20, '一二三四五六七八九十一二三四五六七八九十。'), 0));
r = R.check(many, [], []);
ok(r.t > 50 && r.items[0].k === 'over' && r.items[0].lvl === 'warn', '超過目標 5 秒以上＝警告');
const near = pick(sent('甲', 300, '一二三四五六七八九十一二三四五六七八九十一二三四五六七八九十一二三四五六七八九十一二三四五六七八九十一二三四五六七八九十一二三四五六七八九十一二三四五六七八九十'), 0);
r = R.check(near, [], []); ok(['near', 'left', 'over'].includes(r.items[0].k), '沒有逐字稿也算得出長度');

// 話題：章節切點 30、60
r = R.check(pick(A, 0).concat(pick(C, 0)), SEGS, [0, 10, 30]); ok(r.items.find(x => x.k === 'topic').v.n === 2, '兩句在不同章節＝跨 2 個話題');
r = R.check(pick(A, 0).concat(pick(B, 0)), SEGS, [0, 30, 60]); ok(!keys(r).includes('topic'), '同一章節＝不提');
r = R.check(pick(A, 0).concat(pick(C, 0)), SEGS, []); ok(!keys(r).includes('topic'), '沒有章節資料＝不查話題');

// 句子（同一講者間隔 ≤ 0.6 秒）合併、不同講者分開
ok(R.runs([[0, 1, 'a'], [1.3, 2, 'a'], [2.1, 3, 'b']]).length === 2, 'runs：同講者近的併一句，換人分開');
ok(R.check([], SEGS, []).n === 0 && R.check([], SEGS, []).items.length === 0, '沒挑＝空');
console.log(pass + ' passed');
