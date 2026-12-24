// famnav（2026-12-04 作者）：切子專案停在同一時間點——時間軸秒 ↔ 錄音機秒（desktop/tlshared.js FAMT）。版面照 reel/shell.js layoutOf、變速照 TLSHARED.SPEEDCURVE，都取原始碼來跑
// node tests/test_famtime.js
const fs = require('fs'), path = require('path'), assert = require('assert');
const D = path.join(__dirname, '..', 'desktop'), rd = p => fs.readFileSync(path.join(D, p), 'utf8');
let pass = 0; const ok = (c, m) => { assert(c, m); pass++; console.log('PASS ' + m); };
const near = (a, b, e) => Math.abs(a - b) <= (e == null ? 1e-6 : e);
const tl = rd('tlshared.js'), block = name => { const i = tl.indexOf('  const ' + name + ' = (() => {'), j = tl.indexOf('\n  })();', i); assert(i >= 0 && j > i, name); return tl.slice(i, j + 8); };
const { FAMT, SPEEDCURVE } = new Function('LC', block('SPEEDCURVE') + '\n' + block('FAMT') + '\nreturn { FAMT, SPEEDCURVE };')({ t: k => k });
const lo = rd('reel/shell.js').split('\n').find(l => l.trim().startsWith('layoutOf(list, durFn)')); assert(lo, 'layoutOf');
const go = rd('reel/shell.js').split('\n').find(l => l.trim().startsWith('gapOf:')); assert(go, 'gapOf');   /* win07：reelgap 後 layoutOf 會叫 store.gapOf */
const store = new Function('const store = { clipDur: c => Math.max(0, (c.out_s - c.in_s) / (c.speed || 1)), ' + go.trim() + ' ' + lo.trim().replace(/,\s*$/, '') + ' }; return store;')();
const MEDIA = { a: { kind: 'video', rec_off: 1.0 }, b: { kind: 'video', rec_off: 0.75 }, w: { kind: 'video', rec_off: -2.5 }, pic: { kind: 'image' }, ad: { kind: 'video' }, drift: { kind: 'video', rec_off: 10, rec_ppm: 100 } };
const reel = story => FAMT.reel(store.layoutOf(story), id => MEDIA[id]);
const clip = (id, media, r0, r1, x) => Object.assign({ id, media, in_s: r0 + (MEDIA[media].rec_off || 0), out_s: r1 + (MEDIA[media].rec_off || 0), speed: 1 }, x);
const FPS = 30, F = 1 / FPS;

// 訪談：錄音 0～100，剪掉 20～30、50～55
const talk = FAMT.talk([{ tl_s: 0, src_s: 0, dur_s: 20 }, { tl_s: 20, src_s: 30, dur_s: 20 }, { tl_s: 40, src_s: 55, dur_s: 45 }]);
let r = FAMT.toRec(talk, 25); ok(r.exact && near(r.rec, 35), '訪談 25 秒＝錄音 35 秒');
r = FAMT.toTl(talk, 35, FPS); ok(r.exact && near(r.t, 25), '錄音 35 秒＝訪談 25 秒');
r = FAMT.toTl(talk, 22, FPS); ok(!r.exact && near(r.t, 20 - F), '片段被剪（錄音 22 秒）：停在前一段最後一格（較近）');
r = FAMT.toTl(talk, 29, FPS); ok(!r.exact && near(r.t, 20), '片段被剪（錄音 29 秒）：停在下一段第一格（較近）');
r = FAMT.toTl(talk, 150, FPS); ok(!r.exact && near(r.t, 85 - F), '超過結尾：停在最後一格');
r = FAMT.toTl(talk, -3, FPS); ok(!r.exact && near(r.t, 0), '開頭之前：停在第一格');
r = FAMT.toTl(talk, 19.98, FPS); ok(r.exact && r.t <= 20, '邊界前 20 毫秒（影格格線）＝算用到');
r = FAMT.toTl(talk, 29.97, FPS); ok(r.exact && near(r.t, 20), '段頭前 30 毫秒＝算用到、停在段頭');

// 正片（子專案）：片頭照片 3 秒、訪談 0～20、廣告（沒有錄音機時間）10 秒、30～50
const main = reel([{ id: 'p', media: 'pic', in_s: 0, out_s: 3, speed: 1 }, clip('s1', 'a', 0, 20), { id: 'x', media: 'ad', in_s: 0, out_s: 10, speed: 1 }, clip('s2', 'b', 30, 50)]);
r = FAMT.toTl(main, 35, FPS); ok(r.exact && near(r.t, 3 + 20 + 10 + 5), '訪談→正片：錄音 35 秒在廣告後那段');
r = FAMT.toRec(main, 38); ok(r.exact && near(r.rec, 35), '正片→訪談：同一刻換回來');
r = FAMT.toRec(main, 1); ok(!r.exact && near(r.rec, 0), '播放頭在片頭照片：取最近的邊界（正片第一刻）並標記不精確');
r = FAMT.toRec(main, 31); ok(!r.exact && near(r.rec, 30), '播放頭在廣告後段：取下一段開頭');
r = FAMT.toRec(main, 24); ok(!r.exact && near(r.rec, 20), '播放頭在廣告前段：取上一段結尾');
r = FAMT.toTl(main, 25, FPS); ok(!r.exact && (near(r.t, 23 - F) || near(r.t, 33)), '正片沒用到 25 秒：停在片段邊界');

// Reel：三句不相鄰、順序重排、直接切
const rl = reel([clip('s1', 'w', 60, 64), clip('s2', 'a', 5, 8), clip('s3', 'b', 40, 42)]);
r = FAMT.toTl(rl, 6, FPS); ok(r.exact && near(r.t, 5), '訪談→Reel：順序重排照錄音時間找');
r = FAMT.toRec(rl, 5); ok(r.exact && near(r.rec, 6), 'Reel→訪談');
r = FAMT.toTl(talk, FAMT.toRec(rl, 7.5).rec, FPS); ok(r.exact && near(r.t, 30.5), 'Reel→訪談：錄音 40.5 秒＝時間軸 30.5 秒');
r = FAMT.toTl(talk, FAMT.toRec(rl, 1).rec, FPS); ok(r.exact && near(r.t, 40 + 6), 'Reel 全景段（偏移 −2.5）→訪談 61 秒＝時間軸 46 秒');
r = FAMT.toTl(rl, FAMT.toRec(main, 38).rec, FPS); ok(!r.exact && near(r.t, 7), 'Reel↔正片：Reel 沒用到 35 秒 → 最近邊界（40 秒那段開頭）');

// 速度：固定 2×、0.5×
const sp = reel([clip('s1', 'a', 0, 10, { speed: 2 }), clip('s2', 'b', 10, 12, { speed: 0.5 })]);
r = FAMT.toTl(sp, 6, FPS); ok(r.exact && near(r.t, 3), '2×：錄音 6 秒＝時間軸 3 秒');
r = FAMT.toTl(sp, 11, FPS); ok(r.exact && near(r.t, 5 + 2), '0.5×：錄音 11 秒＝時間軸 7 秒');
r = FAMT.toRec(sp, 7); ok(r.exact && near(r.rec, 11), '0.5× 換回');

// 變速曲線：speed＝曲線平均速度（同 core/reel_edit validate），中間點依曲線
const curve = { pts: [[0, 0.5], [0.5, 4], [1, 0.5]] }, a = 1, b = 9, P = SPEEDCURVE.pieces(curve, a, b), dur = P[P.length - 1][3];
const cv = reel([clip('s1', 'a', 0, 8, { curve, speed: (b - a) / dur }), clip('s2', 'a', 20, 22)]);
ok(near(cv[0].d, dur, 1e-6), '變速段長度＝曲線總輸出秒');
for (const t of [0.3, dur / 3, dur / 2, dur * 0.9]) { const x = FAMT.toRec(cv, t), y = FAMT.toTl(cv, x.rec, FPS); ok(near(x.rec, SPEEDCURVE.out2src(curve, a, b, t) - 1, 1e-9) && near(y.t, t, 1e-6), '變速曲線往返 t=' + t.toFixed(2)); }
ok(Math.abs(FAMT.toRec(cv, dur / 3).rec - 8 / 3) > 0.2, '曲線不是線性（用平均速度算會差超過 0.2 秒）');

// 黑畫面段：訪談的黑畫面照樣有錄音機時間（聲音在跑）；建子專案時黑畫面沒帶過去 → 子專案沒用到
const blackTalk = FAMT.talk([{ tl_s: 0, src_s: -4, dur_s: 14 }]);   // 攝影機／錄音機還沒開的黑畫面：錄音機秒可以是負的
r = FAMT.toRec(blackTalk, 1); ok(r.exact && near(r.rec, -3), '訪談黑畫面段：錄音機秒照算（可為負）');
const noBlack = reel([clip('s1', 'a', 0, 3), clip('s2', 'a', 6, 10)]);   // 3～6 秒訪談是黑畫面，子專案跳過
r = FAMT.toTl(noBlack, 3.5, FPS); ok(!r.exact && near(r.t, 3 - F), '黑畫面段→子專案沒帶：停在前段尾');
r = FAMT.toTl(noBlack, 5.8, FPS); ok(!r.exact && near(r.t, 3), '黑畫面段→子專案沒帶：停在後段頭');

// 溶接重疊：重疊處算後面那段
const xf = reel([clip('s1', 'a', 0, 4), clip('s2', 'b', 10, 14, { trans_in: { type: 'dissolve', dur: 1 } })]);
ok(near(xf[1].t, 3), '溶接：第二段提早 1 秒');
r = FAMT.toRec(xf, 3.5); ok(near(r.rec, 10.5), '重疊處算後面那段');
r = FAMT.toTl(xf, 12, FPS); ok(near(r.t, 5), '溶接後的位置');
// 同一刻用兩次（開頭預告）：取後面那次（正文）
const teaser = reel([clip('t', 'a', 40, 42), clip('s1', 'a', 0, 60)]);
r = FAMT.toTl(teaser, 41, FPS); ok(near(r.t, 2 + 41), '開頭預告：停在正文那次');
// 時鐘漂移：素材秒＝錄音機秒×(1+ppm)+偏移
const dr = FAMT.reel(store.layoutOf([{ id: 's', media: 'drift', in_s: 10 + 3000 * 1.0001, out_s: 10 + 3010 * 1.0001, speed: 1 }]), id => MEDIA[id]);
r = FAMT.toRec(dr, 0); ok(near(r.rec, 3000, 1e-6), '漂移 100ppm：3000 秒處差 0.3 秒有扣掉');
// 整條沒有錄音機時間
ok(FAMT.toRec(reel([{ id: 'x', media: 'ad', in_s: 0, out_s: 3 }]), 1) === null && FAMT.toTl([], 1, FPS) === null, '沒有任何錄音機時間＝null（不移播放頭）');

// keymap：兩套鍵位都有、訪談／短片兩頁都用得到、沒有衝突（含選單 accelerator）
const K = require(path.join(D, 'keymap.js'));
for (const n of ['pr', 'fcp', 'cc']) for (const [act, key] of [['famPrev', 'mod+alt+left'], ['famNext', 'mod+alt+right'], ['famTalk', 'mod+alt+up']]) assert(K.actionOf(n, key) === act && K.actionOf(n, key, 'reel') === act && K.actionOf(n, key, 'sub') === null, n + ' ' + act);
const zh = JSON.parse(fs.readFileSync(path.join(D, '..', 'locales', 'zh-TW.json'), 'utf8'));
const acc = [['famPrev', 'Left'], ['famNext', 'Right'], ['famTalk', 'Up']].map(([a, k]) => ({ k: K.accelToDesc('CmdOrCtrl+Alt+' + k), label: '專案＞' + zh['menu.' + a], soft: false }));
for (const n of ['pr', 'fcp', 'cc']) for (const p of ['darwin', 'win32']) assert(!K.keyConflicts(n, p, acc).some(c => c.level === '衝突'), n + p);
ok(true, '快捷鍵：兩套鍵位、兩頁都有；字幕版面關掉；與選單項目不算衝突、沒有其他衝突');
console.log('famtime.js：' + pass + ' 項全部通過');
