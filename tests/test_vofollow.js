/* B2「跟著我講」測試：重播辨識時間軸（夾具＝say 合成朗讀＋sherpa-onnx small-ctc 串流辨識）驗證 reel/vofollow.js；vf2 另用 tests/fixtures/vofollow_bench.json（12 種情境，tests/vofollow_bench.js 產生與計分）；
   有裝語音元件（EDITDESK_VOICE_FOLLOW_DIR 或 <HOME>/voice_follow）時另跑子程序整合（vofollow_host＋sidecar，用 node，不開 Electron）。 */
'use strict';
const fs = require('fs'), path = require('path'), assert = require('assert');
const V = require('../desktop/reel/vofollow.js'), H = require('../desktop/vofollow_host.js');
const FX = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'vofollow_timelines.json'), 'utf8'));
let n = 0; const ok = (c, m) => { n++; if (!c) throw new Error('✗ ' + m); };
/* 單位／近音 */
ok(V.units('今天 60 克 abc', true).length === 5 && V.units('今天 60 克 abc').length === 6 && V.units('今天 60 克 abc')[5].wild, 'units：漢字＋數字；英文在辨識文字略過、在稿子留佔位字');
ok(V.sub(V.units('是')[0], V.units('事')[0]) === 0 && V.sub(V.units('是')[0], V.units('四')[0]) === 0.25 && V.sub(V.units('是')[0], V.units('好')[0]) === 1, 'sub：同音 0、翹舌平舌近音');
ok(V.units('清')[0].fin === V.units('親')[0].fin, '前後鼻音視為同韻');
ok(V.units('國')[0] && V.units('国')[0] && V.units('國')[0].py === V.units('国')[0].py, '簡繁同拼音');
/* 重播：每 1/30 秒 tick；level 由真值語音段合成 */
function replay(name, opt) {
  const R = FX.runs[name], F = new V.Follower(FX.sents, opt), dur = (R.end || R.segs[R.segs.length - 1][2]) + 1.5; let ti = 0; const tr = [];
  for (let t = 0; t <= dur; t += 1 / 30) {
    while (ti < R.tl.length && R.tl[ti][0] <= t) { F.hyp(R.tl[ti][1], R.tl[ti][0]); ti++; }
    F.level(R.segs.some(s => t >= s[1] && t <= s[2]) ? 0.3 : 0, t); const r = F.tick(t); tr.push({ t, at: F.pos, pos: r.pos, st: r.state });
  }
  return { F, tr, R };
}
const q = (a, p) => { a = a.slice().sort((x, y) => x - y); return a[Math.min(a.length - 1, Math.floor(a.length * p))]; };
/* 1. 朗讀：延遲（畫面位置到達某字的時間 − 該字說完的時間）、位置誤差、停頓不動 */
{ const { F, tr, R } = replay('synth'), S = F.S, T = []; R.segs.forEach(([i, s, e]) => { const a = S.sent[i].a, b = S.sent[i].b; for (let k = a; k < b; k++) T[k] = s + (e - s) * (k - a + 1) / (b - a); });
  const lat = []; let u = 0; for (const x of tr) while (u < S.n && x.pos >= u + 1) { lat.push(x.t - T[u]); u++; }
  ok(u >= S.n * 0.95, '朗讀：位置涵蓋稿子 95% 以上（' + u + '/' + S.n + '）'); const med = q(lat, .5), p90 = q(lat, .9);
  ok(med < 0.5 && p90 < 0.8, '朗讀：畫面延遲中位 <0.5s、p90 <0.8s（實 ' + med.toFixed(2) + '／' + p90.toFixed(2) + '）');
  const err = tr.map(x => { let tp = 0; for (let k = 0; k < S.n; k++) if (T[k] <= x.t) tp = k + 1; return Math.abs(x.pos - tp); }); ok(q(err, .5) <= 2 && q(err, .9) <= 4, '朗讀：位置誤差中位 ≤2 字、p90 ≤4 字（實 ' + q(err, .5).toFixed(1) + '／' + q(err, .9).toFixed(1) + '）');
  const gap = R.segs[3], g0 = gap[2] + 0.9, g1 = R.segs[4][1] - 0.05, a = tr.find(x => x.t >= g0), b = tr.find(x => x.t >= g1); ok(b.pos - a.pos < 1, '停頓 1.8 秒：畫面位置不前進（實 ' + (b.pos - a.pos).toFixed(2) + '）'); }
/* 2. 跳行：句 3、4 沒念，直接念句 5 → 3 秒內位置進到句 5 */
{ const { F, tr, R } = replay('skip'), s5 = R.segs.find(s => s[0] === 5), a5 = F.S.sent[5].a, hit = tr.find(x => x.t >= s5[1] && x.at >= a5 + 3); ok(hit && hit.t - s5[1] < 3, '跳行：念到句 5 後 3 秒內追上（' + (hit ? (hit.t - s5[1]).toFixed(2) : '沒追上') + ' s）'); ok(tr[tr.length - 1].at >= F.S.sent[7].b - 3, '跳行：念完停在稿尾'); }
/* 3. 念回前面：第二次念句 1 後位置回到句 1 尾（不留在句 2 尾） */
{ const { F, tr, R } = replay('repeat'), second = R.segs.filter(s => s[0] === 1)[1], x = tr.find(y => y.t >= second[2] + 0.3); ok(x.at <= F.S.sent[1].b + 2 && x.at >= F.S.sent[1].b - 4, '念回前面：位置回到句 1（at=' + x.at + '，句 1 尾=' + F.S.sent[1].b + '）');
  const off = replay('repeat', { backOn: false }); const x2 = off.tr.find(y => y.t >= second[2] + 0.3); ok(x2.at > off.F.S.sent[1].b + 4, '念回前面可關：關掉時不往回'); }
/* 4. 稿外即興 8 秒：畫面位置移動 ≤6 字、進入 lost；念回稿子（句 2）2.5 秒內重新鎖定 */
{ const { F, tr, R } = replay('adlib'), k = R.segs.find(s => s[0] === -1), seg = tr.filter(x => x.t >= k[1] && x.t <= k[2]); ok(seg[seg.length - 1].pos - seg[0].pos <= 9, '稿外即興：畫面位置移動 ≤9 字（vf2：開口後先照語速推，約 1.3 秒內新講的字都對不上才停；實 ' + (seg[seg.length - 1].pos - seg[0].pos).toFixed(1) + '）'); ok(seg.some(x => x.st === 'lost'), '稿外即興：進入 lost'); const s2 = R.segs.find(s => s[0] === 2), hit = tr.find(x => x.t >= s2[1] && x.at >= F.S.sent[2].a + 3); ok(hit && hit.t - s2[1] < 2.5, '稿外回來：2.5 秒內重新鎖定（' + (hit ? (hit.t - s2[1]).toFixed(2) : '沒有') + '）'); }
/* vonext3：長錄音只送最近 tailChars 字去比對——軌跡要跟整串完全一樣（3,000 字、每 3 字一筆辨識，含一次重講退回） */
{ const base = '今天天氣很好我們去爬山山上風很大要多穿一件衣服才不會冷下山以後去吃飯回家洗澡睡覺明天還要上班', sents = []; for (let i = 0; i < 40; i++) sents.push(base.slice(i % 20, i % 20 + 14) + '第' + i + '段。');
  const spoken = sents.join('').replace(/[第段。0-9]/g, ''), FA = new V.Follower(sents, { tailChars: 0 }), FB = new V.Follower(sents, { tailChars: 300, tailSlack: 100 }); let same = true, t = 0;
  for (let i = 3; i <= spoken.length; i += 3) { t += 0.65; const tx = i > 900 && i < 906 ? spoken.slice(0, 700) + spoken.slice(i - 6, i) : spoken.slice(0, i); const ra = FA.hyp(tx, t), rb = FB.hyp(tx, t); FA.level(0.3, t); FB.level(0.3, t); FA.tick(t); FB.tick(t); if (ra !== rb || FA.pos !== FB.pos || FA.un !== FB.un) same = false; }
  ok(same && JSON.stringify(FA.evs) === JSON.stringify(FB.evs) && FB.dropU > 0, '長錄音截短到最近 300 字：軌跡與整串完全相同（pos ' + FA.pos + '，切掉 ' + FB.dropU + ' 個單位）'); }
/* vonext3 基2：事後對齊（tests/vofollow_align.js）跟現有兩份作者實錄的人工標記比：重講開口 ±0.3 秒、起點 ±2 字要對上 ≥90%、不能多報、不能漏 */
{ const AL = require('./vofollow_align.js'); let tot = 0, hit = 0, extra = 0, miss = 0, low = 0;
  for (const run of AL.fixtureRuns()) { const res = AL.alignRun(run.sents, run.tl, run.vad), c = AL.compare(run, res); tot += c.rows.length; hit += c.rows.filter(r => r.ok).length; miss += c.rows.filter(r => !r.auto).length; extra += c.extra.length; low += res.restates.filter(e => e.low).length; }
  ok(tot === 20 && hit / tot >= 0.9 && miss === 0 && extra === 0 && low === 0, '事後對齊 vs 人工標記：' + hit + '／' + tot + ' 對上（≥90%）、漏 ' + miss + '、多報 ' + extra + '、把握低 ' + low);
  const z = AL.alignRun(['今天天氣很好我們去爬山。', '山上風很大要多穿一件衣服。'], [[1, '今天天气很好'], [2, '今天天气很好我们去爬山'], [3, '今天天气很好我们去爬山山上风很大'], [4, '今天天气很好我们去爬山山上风很大要多穿一件衣服']], [[0.5, 1], [4.5, 0]]);
  ok(z.restates.length === 0 && z.jumps.length === 0 && z.ins === 0, '事後對齊：照稿念完沒有重講也沒有跳段'); }
/* 5. 壞資料：空稿、空辨識、純英文辨識不當機、不動 */
{ const F = new V.Follower([]); ok(F.hyp('你好嗎', 0) === false && F.tick(0.1).pos >= 0, '空稿不當機'); const G = new V.Follower(['今天天氣很好']); ok(G.hyp('', 0) === false && G.hyp('hello world', 1) === false && G.tick(1).at === 0, '空／英文辨識不動'); }
/* ---------- vf2（2026-11-28）：符號正規化、語速融合＋彈簧捲動、回捲確認；指標定義見 tests/vofollow_bench.js ---------- */
/* 7. 數字／符號念法 */
{ const rd = t => V.units(t).map(u => u.py).join(' '), py = t => V.units(t, true).map(u => u.py).join(' ');
  ok(V.card('60') === '六十' && V.card('3275') === '三千兩百七十五' && V.card('105') === '一百零五' && V.card('1050') === '一千零五十' && V.card('12') === '十二' && V.card('20000') === '兩萬' && V.card('120003') === '十二萬零三', '數字念法：十／百／千／萬、補零、兩');
  ok(rd('3,275') === py('三千兩百七十五') && rd('5.2%') === py('百分之五點二') && rd('2026 年') === py('二零二六年') && rd('1/3') === py('三分之一') && rd('6～8') === py('六到八') && rd('28°C').startsWith(py('二十八度')) && rd('0912') === py('零九一二') && rd('54.6') === py('五十四點六'), '符號展開：千分位、小數、百分比、年份逐位、分數、範圍、度');
  ok(V.units('3.7 W/kg').filter(u => u.wild).length === 2 && V.units('FTP').length === 3 && V.units('<unk> FTP', true).length === 0, '英文：稿子留佔位字（縮寫一字母一個），辨識文字略過');
  const S = V.makeScript(['成本大概 $120。']); ok(S.units.slice(4).every(u => u.soft) && S.ins[4] < 0.5 && S.ins[S.n] < 0.5 && S.ins[2] > 0.7, '數字＝軟字、符號旁邊＝軟縫、一般字之間照舊');
  /* 同一句稿三種念法都要一路對到句尾：照念、數字換個念法（二百五／兩百五十）、英文念成別的字 */
  for (const said of ['我的是两百五十瓦体重六十八公斤', '我的艾夫踢批是二百五十瓦体重六十八公斤', '我的功率是两百五瓦体重六十八公斤']) { const F = new V.Follower(['我的 FTP 是 250 瓦，體重 68 公斤。']); let k = 0; for (let t = 0; t < 6; t += 1 / 30) { const n = Math.floor(t * 4.5); if (n > k && n % 3 === 0) { k = n; F.hyp(said.slice(0, n), t); } F.level(0.3, t); F.tick(t); } F.hyp(said, 6.1); ok(F.pos >= F.S.n - 1, '符號句怎麼念都跟到句尾（「' + said.slice(0, 8) + '…」→ ' + F.pos + '/' + F.S.n + '）'); } }
/* vopad：停推字數跟字級連動＋「高準確」模型參數 */
{ const S = ['今天要跟大家分享一個很簡單的晚餐做法。', '先把雞腿洗乾淨擦乾備用。'], mk = (o, view) => { const F = new V.Follower(S, o); F.setGeom(null, 40, view); return F; };
  const base = mk().stop.offN, big = mk({}, { cols: 14, rows: 5 }).stop.offN, std = mk({}, { cols: 11, rows: 4 }).stop.offN, mid = mk({}, { cols: 9, rows: 4 }).stop.offN, loose = mk({}, { cols: 8, rows: 3 }).stop.offN;
  ok(base === 4 && big === 4 && std === 4 && mid < 4 && loose < mid && loose >= 2.5, '停推字數：沒給版面／看得到很多字＝不變，字越大越早停 ' + [base, big, std, mid, loose].join('／'));
  ok(V.READ_LINE === 0.45 && V.DEF.visF === V.READ_LINE && Math.abs(mk({}, { cols: 8, rows: 3 }).stop.V - V.READ_LINE * 24) < 1e-9, '閱讀線 45%，可見字數照同一個數字算');
  const F = mk({}, { cols: 8, rows: 3 }); F.setGeom(null); ok(F.stop.offN === loose, '之後只換版面座標（沒給 view）＝沿用上次的停推字數');
  ok(mk({ visOn: false }, { cols: 8, rows: 3 }).stop.offN === 4, 'visOn 關＝照固定值');
  const H = mk({ hi: true }), E = mk({ hi: true, lang: 'en' }), D = mk(); ok(H.o.offN === 3 && H.o.fwdSlack === 3 && D.o.offN === 4 && D.o.fwdSlack === 0 && E.o.fwdSlack === 0 && E.o.offN === 4, '「高準確」參數只套在中文＋hi；標準與英文不變'); }
/* 8. 測試台夾具（say 合成 12 種情境＋同一支 sidecar 辨識）：誤差、速度連續性、回捲誤判、符號處延遲的門檻。改前數字見 內部開發報告 */
{ const B = require('./vofollow_bench.js'), BX = JSON.parse(fs.readFileSync(B.FIX, 'utf8')), M = {}; for (const k of Object.keys(BX.runs)) M[k] = B.evaluate(V, BX, k);
  const all = Object.keys(M), f1 = x => x.toFixed(1);
  ok(all.every(k => M[k].backFalse === 0), '回捲誤判 0 次（' + all.map(k => k + ':' + M[k].backFalse).join(' ') + '）');
  ok(all.filter(k => !M[k].backReal).every(k => M[k].backN === 0 && !M[k].F.evs.some(e => e.kind === 'back')), '沒回念的情境完全不往回捲（' + all.filter(k => !M[k].backReal && (M[k].backN || M[k].F.evs.some(e => e.kind === 'back'))).join(' ') + '）');
  for (const k of ['read', 'pace', 'pause', 'wrong', 'recipe', 'recipe2']) ok(M[k].stallN === 0 && M[k].errMed <= 1.5 && M[k].errP90 <= 3.5 && M[k].accMax < 500 && M[k].lineAccMax < 400 && M[k].jit < 1.1, k + '：講話中不頓、誤差中位 ≤1.5／p90 ≤3.5 字、加速度 <500（跳行 <400）px/s²、速度高頻抖動 <1.1 px/s（實 頓 ' + M[k].stallN + '、' + f1(M[k].errMed) + '／' + f1(M[k].errP90) + '、' + Math.round(M[k].accMax) + '／' + Math.round(M[k].lineAccMax) + '）');
  ok(M.punct.stallN <= 4 && M.punct.errP90 <= 6 && M.punct.dlySymP90 < 0.8 && M.punct.accMax < 1500, '大量符號：頓 ≤4 次、誤差 p90 ≤6 字、符號小句延遲 p90 <0.8 秒（實 ' + M.punct.stallN + '、' + f1(M.punct.errP90) + '、' + M.punct.dlySymP90.toFixed(2) + '）');
  for (const k of ['omit', 'add', 'para']) ok(M[k].errP90 <= 6 && M[k].stallN <= 5 && M[k].accMax < 1500 && Math.abs(M[k].endErr) < 3, k + '（漏字／加字／改說法）：誤差 p90 ≤6 字、一路跟到稿尾（實 ' + f1(M[k].errP90) + '、頓 ' + M[k].stallN + '、尾差 ' + f1(M[k].endErr) + '）');
  ok(M.skip.relock[0] != null && M.skip.relock[0] <= 3.2 && M.skipfar.relock[0] != null && M.skipfar.relock[0] <= 4.8, '跳句：近（55 字）3.2 秒內、遠（110 字，要連 3 次一致）4.8 秒內畫面到位（實 ' + M.skip.relock[0] + '／' + M.skipfar.relock[0] + '）');
  ok(M.skip.accMax < 3000 && M.skipfar.accMax < 6000, '跳句的捲動也是平滑的（加速度 ' + Math.round(M.skip.accMax) + '／' + Math.round(M.skipfar.accMax) + ' px/s²）');
  ok(M.adlib.adlibMove <= 9 && M.adlib.adlibLost && M.adlib.relock[0] != null && M.adlib.relock[0] <= 2.5, '稿外即興：畫面移動 ≤9 字、進入 lost、回稿 2.5 秒內對上（實 ' + f1(M.adlib.adlibMove) + '、' + M.adlib.relock[0] + '）');
  ok(M.back.backN >= 1 && M.back.backLock[0] != null && M.back.backLock[0] <= 3.5 && M.back.accMax < 2500, '念回上一行：往回捲、3.5 秒內到位、不是瞬移（實 ' + M.back.backLock[0] + ' s、加速度 ' + Math.round(M.back.accMax) + '）');
  ok(Math.abs(M.pace.F.rate - 5.6) < 1.2, '語速：後半段講快（say 255）後量到的語速跟上（實 ' + M.pace.F.rate.toFixed(2) + ' 字／秒）'); }
/* 8b. 同一個名詞／句型出現很多次（作者 11/28 念食譜：講到「雞腿」跳到別段再跳回來） */
{ const B = require('./vofollow_bench.js'), BX = JSON.parse(fs.readFileSync(B.FIX, 'utf8')), R2 = B.SCRIPTS.R2, say = (F, pre, txt, t) => { for (let i = 3; i < txt.length + 3; i += 3) { t += 0.65; F.level(0.3, t); F.tick(t); F.hyp(pre + txt.slice(0, i), t); } return t; };
  /* 位置已經超前到句 3 尾，講的人其實才念到句 3 的「把雞腿拿出來」：不能被句 5、6 的「把雞腿…」接走（舊版 46→61→77 再被拉回） */
  { const F = new V.Follower(R2), e3 = F.S.sent[3].b; F.pos = e3; let t = say(F, '', '烤箱烤十分鐘', 0); t = say(F, '烤箱烤十分鐘', '把雞腿拿出來', t); ok(F.pos <= e3 && F.pos >= F.S.sent[3].a && !F.evs.some(e => e.kind === 'jump'), '位置超前時念到同名詞：不往前跳到長得像的句子（留在句 3：pos ' + e3 + '→' + F.pos + '）');
    t = say(F, '烤箱烤十分鐘把雞腿拿出來', '放涼三分鐘把醬汁倒進鍋裡', t); ok(F.pos > e3 && F.pos <= F.S.sent[4].b && !F.evs.some(e => e.kind === 'jump'), '講的人追上來之後照常往前（pos ' + F.pos + '，句 4＝' + F.S.sent[4].a + '–' + F.S.sent[4].b + '）'); }
  /* 一長段沒對上之後，只講出好幾處都有的「把雞腿拿出來」：不跳；講到只有一處有的字才跳，而且跳到對的那一句 */
  { const F = new V.Follower(R2); let t = say(F, '', R2.slice(0, 4).join('').replace(/[，。]/g, ''), 0); const p0 = F.pos, pre = R2.slice(0, 4).join('').replace(/[，。]/g, '') + '然後那個我想一下喔這邊其實有點忘記了反正就是要等它涼';
    t = say(F, R2.slice(0, 4).join('').replace(/[，。]/g, ''), '然後那個我想一下喔這邊其實有點忘記了反正就是要等它涼', t); t = say(F, pre, '把雞腿拿出來', t); ok(F.pos === p0, '好幾處都有的詞（把雞腿拿出來）不足以跳（pos ' + p0 + '→' + F.pos + '）');
    t = say(F, pre + '把雞腿拿出來', '切成小塊把雞腿排在盤子上', t); ok(F.pos > F.S.sent[6].a && F.pos <= F.S.sent[7].b, '講到只有一處有的字才跳，落在對的句子（pos ' + F.pos + '，句 6–7＝' + F.S.sent[6].a + '–' + F.S.sent[7].b + '）'); }
  /* 辨識錯字（單字 20%、整詞 20%，各 15 輪）：同名詞稿不跳到錯的地方、畫面不誤往回 */
  for (const [name, burst] of [['recipe', false], ['recipe2', false], ['recipex', true], ['recipe2', true]]) { const x = B.jumpStats(V, BX, name, 0.2, 15, null, burst); ok(x.jump === 0 && x.back === 0, name + '＋' + (burst ? '整詞' : '單字') + '錯 20%：跳到錯的地方 0 次、畫面誤往回 0 次（實 ' + x.jump + '／' + x.back + '；卡住後跳回正確位置 ' + x.recover + ' 次）'); }
  /* 啟動：第一格的畫面位置＝第一句上緣（shell 把它放在閱讀線上；稿子等開口才動） */
  { const F = new V.Follower(R2); F.setGeom(R2.map((_, i) => 300 + i * 92).concat([300 + R2.length * 92])); let r = F.tick(0); for (let t = 0; t < 3; t += 1 / 60) { F.level(0, t); r = F.tick(t); } ok(Math.abs(r.y - 300) < 0.01 && r.i === 0 && r.f === 0, '啟動後還沒開口：畫面停在第一句上緣（y=' + r.y + '）'); } }
/* 8c. 第三輪：念回上一段要回得去（不用等太久）、手動改位置（seek） */
{ const B = require('./vofollow_bench.js'), BX = JSON.parse(fs.readFileSync(B.FIX, 'utf8'));
  for (const name of ['backpara', 'backmid']) { const m = B.evaluate(V, BX, name); ok(m.backLock[0] != null && m.backLock[0] <= 3.3 && m.F.evs.filter(e => e.kind === 'back').length === 1 && Math.abs(m.endErr) < 3, name + '：念回上一段，3.3 秒內畫面到位、只回一次、之後一路跟到稿尾（實 ' + m.backLock[0] + ' s）'); }
  for (const [name, burst] of [['backpara', false], ['backpara', true], ['back', false]]) { const x = B.backStats(V, BX, name, 0.2, 15, null, burst); ok(x.hit >= 14 && x.wrong === 0 && x.t <= 3.4, name + '＋' + (burst ? '整詞' : '單字') + '錯 20%：15 輪至少 14 輪回得去、到位中位 ≤3.4 秒、跳錯 0（實 ' + x.hit + '／15、' + x.t.toFixed(1) + ' s、' + x.wrong + '）'); }
  ok(B.evaluate(V, BX, 'skip').relock[0] <= 2.8 && B.evaluate(V, BX, 'skipfar').relock[0] <= 4, '跳句也跟著變快（近 ≤2.8、遠 ≤4 秒）');
  /* 手動往回：念到句 6 後 seek 回句 2 開頭——之前講過的話不算數（不會被拉回句 6），從句 2 接著跟 */
  const P_ = B.SCRIPTS.P, flat = a => a.join('').replace(/[，。]/g, ''), say = (F, pre, txt, t) => { for (let i = 3; i < txt.length + 3; i += 3) { t += 0.65; for (let k = 0; k < 39; k++) { F.level(0.3, t - 0.65 + k / 60); F.tick(t - 0.65 + k / 60); } F.hyp(pre + txt.slice(0, i), t); } return t; };
  { const F = new V.Follower(P_); let t = say(F, '', flat(P_.slice(0, 7)), 0); const p6 = F.pos, y2 = F._Y(F.S.sent[2].a); F.seek(y2, t, false); const r0 = F.tick(t + 0.02);
    ok(F.pos === F.S.sent[2].a && Math.abs(r0.y - y2) < 0.5 && (r0.i === 2 || (r0.i === 1 && r0.f > 0.9)), '手動往回（捲到句 2）：位置、畫面立刻就是使用者選的地方（pos ' + p6 + '→' + F.pos + '）');
    let held = true; for (let k = 0; k < 120; k++) { t += 1 / 60; F.level(0, t); const r = F.tick(t); if (Math.abs(r.y - y2) > 1) held = false; } ok(held && F.pos === F.S.sent[2].a, '手動改位置後沒開口：停在那裡，不被拉回原處');
    F.hyp(flat(P_.slice(0, 7)) + '嗯', t); F.tick(t += 0.1); ok(F.pos === F.S.sent[2].a && !F.cand, '改位置前講過的話不算數（辨識晚到的舊字不會造成候選）');
    t = say(F, flat(P_.slice(0, 7)) + '嗯', flat(P_.slice(2, 4)), t); ok(F.pos > F.S.sent[3].a && F.pos <= F.S.sent[3].b + 1 && !F.evs.some(e => e.kind === 'jump'), '從手動選的地方接著跟（pos ' + F.pos + '，句 3＝' + F.S.sent[3].a + '–' + F.S.sent[3].b + '）'); }
  /* 手動往前跳（點後面某一行，animate）：畫面用彈簧滑過去、不瞬移；到了之後從那裡跟 */
  { const F = new V.Follower(P_); let t = say(F, '', flat(P_.slice(0, 2)), 0); const y8 = F._Y(F.S.sent[8].a), y0 = F.y; F.seek(y8, t, true); let mx = 0, last = F.y, r = null; for (let k = 0; k < 150; k++) { t += 1 / 60; F.level(0, t); r = F.tick(t); mx = Math.max(mx, Math.abs(r.y - last)); last = r.y; }
    ok(F.pos === F.S.sent[8].a && Math.abs(r.y - y8) < 0.5 && mx < (y8 - y0) * 0.1, '點後面一行：2.5 秒內滑到、不是瞬移（每格最多 ' + mx.toFixed(1) + '，全程 ' + (y8 - y0).toFixed(0) + '）');
    t = say(F, flat(P_.slice(0, 2)), flat(P_.slice(8, 10)), t); ok(F.pos > F.S.sent[9].a, '點後面一行後從那裡跟（pos ' + F.pos + '）'); }
  /* 手動往回後又繼續念原本的地方（沒照新位置念）：還是能靠辨識回到真正在念的地方 */
  { const F = new V.Follower(P_); let t = say(F, '', flat(P_.slice(0, 7)), 0); F.seek(F._Y(F.S.sent[1].a), t, false); t = say(F, flat(P_.slice(0, 7)), flat(P_.slice(7, 9)), t); ok(F.pos > F.S.sent[8].a, '改了位置卻照原本的地方念：辨識還是會帶到真正在念的地方（pos ' + F.pos + '）'); } }
/* 8d. 第四輪：清單式食譜往回念「醬油 兩到三大匙」回不去、螢幕一直往下捲 */
{ const B = require('./vofollow_bench.js'), BX = JSON.parse(fs.readFileSync(B.FIX, 'utf8')), u1 = t => V.units(t)[0];
  ok(V.sub(u1('匙'), u1('池')) === 0 && V.sub(u1('調'), u1('條')) === 0 && V.sub(u1('乾'), u1('甘')) === 0 && V.sub(u1('長'), u1('常')) === 0 && V.sub(u1('是'), u1('好')) === 1, '破音字取最像的讀音（大匙 chi、調味 tiao、乾 gan、很長 chang）');
  /* 對不上的新字不能被下一行開頭的編號／數字便宜吸收成「往前一格」（舊版 146→147→148…，每次都重新開始往前推） */
  { const F = new V.Follower(['雞腿肉切適口大小；薑切片。', '2. 煎香雞肉：鍋中放少許油，中火熱鍋後放入雞肉。', '3. 爆香蘿蔔：放入薑片爆香。']); let t = 0; const feed = (pre, txt) => { for (let i = 3; i < txt.length + 3; i += 3) { t += 0.65; for (let k = 0; k < 39; k++) { F.level(0.3, t - 0.65 + k / 60); F.tick(t - 0.65 + k / 60); } F.hyp(pre + txt.slice(0, i), t); } };
    feed('', '雞腿肉切適口大小薑切片'); const p0 = F.pos, y0 = F.tick(t).y; feed('雞腿肉切適口大小薑切片', '醬油兩到三大匙米酒一到兩大匙糖或味醂一大匙'); const r = F.tick(t);
    ok(p0 === F.S.sent[0].b && F.pos === p0, '念別的地方的內容（稿上這附近沒有）：位置一格都不往前（' + p0 + '→' + F.pos + '）'); ok(r.y - y0 < 6 && r.g < 0.05, '…畫面也不再往下推（多捲 ' + (r.y - y0).toFixed(1) + ' 字、推進力道 ' + r.g.toFixed(2) + '）'); }
  const L0 = B.evaluate(V, BX, 'list'); ok(L0.stallN === 0 && L0.backN === 0 && L0.errP90 <= 4.5 && Math.abs(L0.endErr) < 3, '清單稿照念：不頓、不誤往回、跟到稿尾（誤差 p90 ' + L0.errP90.toFixed(1) + '）');
  for (const [name, lim] of [['listback', 3.6], ['listback2', 4.4]]) { const m = B.evaluate(V, BX, name); ok(m.backLock[0] != null && m.backLock[0] <= lim && m.backCreep[0] <= 10 && m.backFalse === 0 && Math.abs(m.endErr) < 3, name + '：往回念清單那段，' + lim + ' 秒內到位、回念後畫面最多再往前 10 字、之後跟到稿尾（實 ' + m.backLock[0] + ' s、' + m.backCreep[0] + ' 字；舊版 16.5 s／5.8 s）'); }
  for (const [name, burst] of [['listback', true], ['listback2', false]]) { const x = B.backStats(V, BX, name, 0.2, 15, null, burst); ok(x.hit >= 11 && x.wrong === 0, name + '＋' + (burst ? '整詞' : '單字') + '錯 20%：15 輪至少 11 輪回得去、跳錯 0（實 ' + x.hit + '／15、' + x.wrong + '；舊版 0～5／15）'); }
  /* 除錯紀錄 → 重播：辨識文字（只記增量）、開口／安靜、手動改位置都還原得回來 */
  { const log = { sents: ['一二三四五。', '六七八九十。'], tops: null, log: [{ k: 'vad', on: 1, t: 0.5 }, { k: 'hyp', add: '一二三', t: 1.2 }, { k: 'hyp', add: '四五', t: 1.9 }, { k: 'seek', y: 5, anim: 1, t: 2.5 }, { k: 'hyp', full: '一二三四五六七八', t: 3.1 }, { k: 'vad', on: 0, t: 4 }] }, r = B.fromLog(log);
    ok(r.run.tl.length === 3 && r.run.tl[1][1] === '一二三四五' && r.run.tl[2][1] === '一二三四五六七八' && r.run.seeks.length === 1 && r.run.vad.length === 2 && Math.abs(r.run.vad[1][0] - 3.55) < 1e-9, '除錯紀錄還原成可重播的時間軸'); const x = B.replay(V, r.run, r.sents); ok(x.F.evs.some(e => e.kind === 'seek') && x.F.pos >= 5, '重播紀錄：手動改位置與辨識都有作用（pos ' + x.F.pos + '）'); } }
/* 8e. vf3（作者 11/30 實錄口播重講一句：退回慢、上面的字先捲出畫面）：App 當時的辨識紀錄＋同一次音軌離線重辨識，兩份都要快退回、不多跳 */
{ const B = require('./vofollow_bench.js');
  for (const src of ['log', 'wav']) { const x = B.restateStats(V, src), s_ = x.rs.map(r => r.acc + 's/' + r.over + 'px/' + r.lock + 's').join('、');
    ok(x.rs.every(r => r.acc != null && r.acc <= 1.8 && r.lock != null && r.lock <= 2.5), '作者重講（' + src + '）：開口後 1.8 秒內確認退回、2.5 秒內畫面到位（實 ' + s_ + '；舊版 log 2.35／1.35 s、wav 2.93／3.20 s）');
    ok(x.others === 0 && x.endPos >= x.n - 1, '作者重講（' + src + '）：沒有其他往回／跳句、跟到稿尾（' + x.others + '、' + x.endPos + '/' + x.n + '）'); }
  ok(B.restateStats(V, 'wav').rs[1].over <= 6, '作者重講（wav）第 2 次：稿上英文佔位字不再把重講的字吃成「往前一格」，退回前畫面幾乎不往前捲（實 ' + B.restateStats(V, 'wav').rs[1].over + ' px；舊版 19.6）');
  /* 疑似重講先停推：新講的字往前對不上、往後對得上 → 推進力道 0 */
  { const F = new V.Follower(['今天天氣很好我們去爬山。', '山上風很大要多穿一件。', '下山以後去吃飯。']); let t = 0; const say = (pre, txt) => { for (let i = 3; i < txt.length + 3; i += 3) { t += 0.65; for (let k = 0; k < 39; k++) { F.level(0.3, t - 0.65 + k / 60); F.tick(t - 0.65 + k / 60); } F.hyp(pre + txt.slice(0, i), t); } };
    say('', '今天天氣很好我們去爬山山上風很大要多穿一件'); const p0 = F.pos; F.hyp('今天天氣很好我們去爬山山上風很大要多穿一件山上風', t + 0.65); ok(F.sus && F.pos === p0, '疑似重講（新講 3 個字對在後面）：先停推、還不退回（pos ' + p0 + '→' + F.pos + '）');
    let r; for (let k = 0; k < 30; k++) { F.level(0.3, t + 0.65 + k / 60); r = F.tick(t + 0.65 + k / 60); } ok(r.g < 0.1, '…推進力道降到 0（實 ' + r.g.toFixed(2) + '）'); }
  /* 8f. vf4（作者 09:11／09:12 兩段實錄，重講 16 次：tests/fixtures/vofollow_nick1130b.json）：重講前念錯的字不擋退回、從句首重講不用等夠長、往回明顯比往前像就不往前接 */
  const lk = (src) => B.restate2(V, src), w9 = lk('w1209'), w6 = lk('w1106'), lg = lk('log'), L_ = x => x.rs.map(r => r.lock).join('/');
  for (const [x, nm] of [[w9, 'w1209'], [w6, 'w1106'], [lg, 'log']]) ok(x.others.length === 0 && x.rs.every(r => r.lock != null), '作者重講（' + nm + '）：每次都回到位、沒有其他往回／跳（' + x.others.join('、') + '）');
  ok(w9.rs[0].lock <= 2.2 && w9.rs[2].lock <= 2.0 && w9.endPos === w9.n, 'w1209：念錯「總沒有動作」後重講第 1 句、第 4 句句首重講，到位 ≤2.2／2.0 s、跟到稿尾（實 ' + L_(w9) + '；vf3 5.02／1.71／2.33）');
  ok(w6.rs[1].lock <= 2.8 && w6.rs[6].lock <= 2.1 && w6.rs[7].lock <= 2.3, 'w1106：第 4 句前有沒對上的字、第 2 句重講、第 5 句重講，到位 ≤2.8／2.1／2.3 s（實 ' + L_(w6) + '；vf3 3.72／2.28／2.79）');
  ok(lg.rs.every(r => r.lock <= 1.5), 'App 紀錄 09:12：兩次重講 1.5 秒內到位（實 ' + L_(lg) + '）');
  /* 8g. vf5 平行候選（上 scUp 句、下 scDn 句內的句首／小句首錨定比對）：作者兩次錄音每次重講到位都不比 main（vf3）慢、合計明顯快 */
  { const MAIN = { w1209: [5.02, 1.71, 2.33], w1106: [0, 3.72, 1.78, 1.49, 0.19, 1.86, 2.28, 2.79, 0.04, 1.75, 0.08], log: [1.43, 1.45] },   /* main 的到位秒數 */
      MACC = { w1209: [4.52, 1.05, null], w1106: [null, 3.61, 0.73, 0.89, null, null, null, 2.43, 1.28, 1.60, 1.53], log: [0.83, null] }; let sm = 0, sv = 0;   /* main 的確認退回秒數（null＝main 沒退回、靠畫面停著等人追上） */
    for (const [x, nm] of [[w9, 'w1209'], [w6, 'w1106'], [lg, 'log']]) x.rs.forEach((r, k) => { sm += MAIN[nm][k]; sv += r.lock; const ma = MACC[nm][k];
      ok(ma == null || (r.acc != null && r.acc <= ma + 0.05), 'vf5 ' + nm + ' 第 ' + (k + 1) + ' 次重講：確認退回 ' + r.acc + ' s 不比 main ' + ma + ' s 晚'); });   /* 到位用合計比：上一次重講提早確認後，畫面停的位置不同，個別「到位」差半行內會互有出入（w1106 第 9 次） */
    ok(sv <= sm - 3, 'vf5 作者 11/30 第二批 16 次重講到位合計比 main 快 ≥3 s（實 ' + sv.toFixed(2) + '／main ' + sm.toFixed(2) + '）');
    const r1 = B.restateStats(V, 'log'), r2 = B.restateStats(V, 'wav'); ok(r1.others === 0 && r2.others === 0 && r1.rs.every(r => r.lock <= 2.4) && r2.rs.every(r => r.lock <= 2.35), 'vf5 作者 11/30 第一批（App 紀錄／音軌）重講到位不比 main 慢、沒有其他往回／跳（實 ' + r1.rs.map(r => r.lock).join('/') + '｜' + r2.rs.map(r => r.lock).join('/') + '）'); }
  /* vf5 新情境（bench）：skip1＝念到下一段（跳過一段）、restate＝念到一半停住從句首重講 */
  { const BX = JSON.parse(fs.readFileSync(B.FIX, 'utf8')), s1 = B.evaluate(V, BX, 'skip1'), rs = B.evaluate(V, BX, 'restate');
    ok(s1.backN === 0 && s1.relock.every(x => x != null && x <= 2.6) && s1.stallN === 0, 'vf5 skip1（跳行）：兩次跳段都在 2.6 s 內重新對上、沒往回、不頓（實 ' + JSON.stringify(s1.relock) + '；main 2.48／3.05、頓 1 次）');
    ok(rs.backFalse === 0 && rs.backLock.every(x => x != null && x <= 2.0) && Math.abs(rs.endErr) <= 3, 'vf5 restate（重講）：回捲沒誤判、到位 ≤2.0 s、跟到稿尾（實 ' + JSON.stringify(rs.backLock) + '）'); }
  /* 範圍外不看、同一句型在範圍內好幾處＝不跳：食譜 2「把雞腿拿出來」在句 3、句 6 都有（句 6 前面多「最後」，不是候選起點也算第二像） */
  { const F = new V.Follower(B.SCRIPTS.R2); ok(F.o.scUp === 3 && F.o.scDn === 5 && F.o.scOn, 'vf5 平行候選範圍：上 3 句、下 5 句（DEF 一處）'); }
  /* 去掉開頭沒對上的字再找：念錯幾個字、停一下、從句首重講 → 不用等到新講的字累積 7 個 */
  { const F = new V.Follower(['今天天氣很好我們去爬山。', '山上風很大要多穿一件衣服才不會冷。', '下山以後去吃飯。']); let t = 0; const say = (pre, txt) => { for (let i = 3; i < txt.length + 3; i += 3) { t += 0.65; for (let k = 0; k < 39; k++) { F.level(0.3, t - 0.65 + k / 60); F.tick(t - 0.65 + k / 60); } F.hyp(pre + txt.slice(0, i), t); } };
    say('', '今天天氣很好我們去爬山山上風很大要多穿一件'); const p0 = F.pos; say('今天天氣很好我們去爬山山上風很大要多穿一件', '哎呀不對山上風很大');
    const e = F.evs.find(x => x.kind === 'back'); ok(e && /^(rs|sc)\d+-\d+t?$/.test(e.via) && Math.abs(e.to - (F.S.sent[1].a + 5)) <= 2, '念錯「哎呀不對」後從句首重講：去掉開頭再找、新講 5 個字就退回（' + p0 + '→' + (e ? e.to + ' ' + e.via : '沒退') + '）'); } }
/* 8h. vofar（作者 12/02「最後一行念第一行」）：全稿開頭／段首／跳離處的固定錨點、±5 畫面行候選、拉長音的～、句尾語助詞 */
{ const B = require('./vofollow_bench.js'), BX = JSON.parse(fs.readFileSync(B.FIX, 'utf8')), py = t => V.units(t).map(u => u.py).join(' ');
  ok(!py('來啊～～大家好').includes('dao') && !py('好～').includes('dao') && py('6～8 公里').includes('dao') && py('週一～週五').includes('dao'), '拉長音的～不念「到」，範圍的～照念');
  ok(V.units('好啊～走吧。')[1].soft && !V.units('啊哈哈')[0].soft && !V.units('好啊～', true)[1].soft, '句尾語助詞＝軟字（只在稿子這邊）');
  const LIM = { endhome: [2.6, 3.7], parahome: [2.2, 2.8], recipehome: [2.6, 3.0], recipe2home: [2.65, 4.4] };   /* [上限, 關掉錨點時至少] */
  for (const k of Object.keys(LIM)) { const m = B.evaluate(V, BX, k), off = B.evaluate(V, BX, k, { farOn: false }); ok(m.backLock[0] != null && m.backLock[0] <= LIM[k][0] && off.backLock[0] >= LIM[k][1] && m.backFalse === 0 && Math.abs(m.endErr) < 3 && m.F.evs.some(e => /^far/.test(e.via)), k + '：跳回開頭／段首 ' + LIM[k][0] + ' 秒內到位（實 ' + m.backLock[0] + ' s；關錨點 ' + off.backLock[0] + ' s）、之後跟到稿尾'); }
  for (const [name, burst] of [['endhome', false], ['endhome', true], ['recipe2home', true], ['recipehome', false]]) { const x = B.jumpStats(V, BX, name, 0.2, 15, null, burst); ok(x.jump === 0, name + '＋' + (burst ? '整詞' : '單字') + '錯 20%：跳到錯的地方 0 次（實 ' + x.jump + '）'); }
  const F = new V.Follower(B.SCRIPTS.P, { paras: [2, 7] }); ok(F._farAnchors().join() === [0, F.S.sent[2].a, F.S.sent[7].a].join(), '段首錨點照稿子分段');
  const G = new V.Follower(B.SCRIPTS.P); ok(G._farAnchors().join() === [0, G.S.sent[4].a, G.S.sent[8].a].join(), '沒分段＝每 4 句一個錨點');
  G.pos = 100; G._accept({ end: 10, cost: 0 }, 1, 'back'); ok(G._farAnchors().includes(100), '跳離的位置也是錨點'); }
/* 9. 合成辨識（不靠夾具）：每 0.65 秒吐一次、落後 0.3 秒 */
function feed(F, text, t0, o) { o = o || {}; const cps = o.cps || 4.6, tr = []; let last = 0; const pre = o.pre || '', dur = text.length / cps + 1.2;
  for (let t = t0; t < t0 + dur; t += 1 / 60) { const k = Math.floor((t - t0) / 0.65); if (k > last) { last = k; F.hyp(pre + text.slice(0, Math.max(0, Math.floor((t - t0 - 0.3) * cps))), t); } F.level(t - t0 < text.length / cps ? 0.3 : 0, t); const r = F.tick(t); tr.push({ t, y: r.y, v: r.v, at: F.pos, st: r.state }); }
  return { tr, end: t0 + dur, said: pre + text }; }
{ /* 重複句（副歌）：照順序念不會被前面一樣的句子拉回去 */
  const refrain = ['今天我們要一起往山上騎', '不要急慢慢來就會到', '風很大路很長腳很酸', '不要急慢慢來就會到', '雲在腳下太陽在頭上', '不要急慢慢來就會到', '終點就在前面的轉彎'], F = new V.Follower(refrain), a = feed(F, refrain.join(''), 0);
  ok(!F.evs.some(e => e.kind === 'back') && F.pos >= F.S.n - 2, '重複句照順序念：不回捲、跟到稿尾（事件 ' + F.evs.filter(e => e.kind !== 'fwd').map(e => e.kind).join(',') + '）'); let mono = true; for (let i = 1; i < a.tr.length; i++) if (a.tr[i].y < a.tr[i - 1].y - 1e-6) mono = false; ok(mono, '重複句：畫面位置不倒退');
  /* 一兩個誤認字拉不回去：念到一半辨識結果尾巴突然多了前面出現過的詞 */
  const G = new V.Follower(refrain), b = feed(G, refrain.slice(0, 5).join(''), 0), p0 = G.pos; G.hyp(b.said + '不要急', b.end); G.level(0.3, b.end); G.tick(b.end); G.hyp(b.said + '不要急慢', b.end + 0.3); G.tick(b.end + 0.3);
  ok(G.pos >= p0 && !G.evs.some(e => e.kind === 'back'), '誤認兩三個字不會往回（pos ' + p0 + '→' + G.pos + '）');
  /* 真的念回上一行：要連兩次一致才回，回捲過程速度連續 */
  const H2 = new V.Follower(refrain), c = feed(H2, refrain.slice(0, 5).join(''), 0), pBack = H2.S.sent[2].a, d = feed(H2, refrain[2] + refrain[3], c.end, { pre: c.said });
  ok(H2.evs.some(e => e.kind === 'back') && Math.abs(H2.pos - H2.S.sent[3].b) <= 3, '念回前兩行：確認後往回、接著跟（pos ' + H2.pos + '，應在 ' + H2.S.sent[3].b + ' 附近）'); let dv = 0, dy = 0; for (let i = 1; i < d.tr.length; i++) { dv = Math.max(dv, Math.abs(d.tr[i].v - d.tr[i - 1].v)); dy = Math.max(dy, Math.abs(d.tr[i].y - d.tr[i - 1].y)); } ok(dv < 4 && dy < 1 && d.tr.some(x => x.v < -1), '回捲：不瞬移、速度連續（往回約 20 字；每格最多移 ' + dy.toFixed(2) + ' 字、速度變化 ' + dv.toFixed(2) + ' 字／秒；舊版＝一格跳完）');
  ok(pBack < H2.S.sent[4].a, '（夾具自檢）');
  const off = new V.Follower(refrain, { backOn: false }), e1 = feed(off, refrain.slice(0, 5).join(''), 0); feed(off, refrain[2] + refrain[3], e1.end, { pre: e1.said }); ok(!off.evs.some(e => e.kind === 'back'), '念回前面可關：關掉時不往回');
  /* 停頓：安靜下來最多推到句尾；開口就走（不等辨識） */
  const Pz = new V.Follower(['第一句話講完了就停在這裡。', '第二句話等開口之後才會開始往上捲動。']), f1_ = feed(Pz, '第一句話講完了就停在這裡', 0); let r = null; for (let t = f1_.end; t < f1_.end + 3; t += 1 / 60) { Pz.level(0, t); r = Pz.tick(t); } ok(r.pos <= Pz.S.sent[0].b + 0.5 && Math.abs(r.v) < 0.01, '停頓 3 秒：停在句尾、不往下一句推（' + r.pos.toFixed(1) + '／' + Pz.S.sent[0].b + '）');
  const t1 = f1_.end + 3; let moved = null; for (let t = t1; t < t1 + 0.6; t += 1 / 60) { Pz.level(0.3, t); const x = Pz.tick(t); if (moved == null && x.v > 1) moved = t - t1; } ok(moved != null && moved < 0.45, '停頓後開口：0.45 秒內開始捲（不等辨識結果；實 ' + (moved == null ? '沒動' : moved.toFixed(2)) + '）');
  /* 換版面（改字級／拉面板）：位置照「講到哪」換算，不跳回開頭 */
  const Gm = new V.Follower(refrain); feed(Gm, refrain.slice(0, 3).join(''), 0); const u0 = Gm.tick(99).pos, tops = []; for (let i = 0; i <= refrain.length; i++) tops.push(100 + i * 46); Gm.setGeom(tops); const g1 = Gm.tick(99.02); ok(Math.abs(g1.pos - u0) < 0.6 && g1.y > 100 + 46 * 2, '換版面：位置不變（' + u0.toFixed(1) + '→' + g1.pos.toFixed(1) + '，y=' + g1.y.toFixed(0) + '）'); }
/* 6. 主程序橋接：沒裝語音元件＝installed:false；整合（有元件才跑） */
(async () => {
  const dir = process.env.EDITDESK_VOICE_FOLLOW_DIR; delete process.env.EDITDESK_VOICE_FOLLOW_DIR;   // 先測「沒元件」，再還原
  const none = H.create({ dirs: ['/nonexistent_vf_dir'], send() {} }); const st = await none.run({ op: 'status' }); ok(st.installed === false, '沒元件：status.installed=false'); const r0 = await none.run({ op: 'start' }); ok(r0.ok === false && r0.error === 'not-installed', '沒元件：start 回 not-installed'); ok((await none.run({ op: 'pcm', d: new Int16Array(10) })).ok === false, '沒啟動：pcm 回 ok:false');
  if (dir) process.env.EDITDESK_VOICE_FOLLOW_DIR = dir; let msg = '';
  if (dir && fs.existsSync(path.join(dir, 'node_modules', 'sherpa-onnx-node'))) {
    const wavp = process.env.VF_TEST_WAV; if (wavp) {
      const got = []; const h = H.create({ dirs: [dir], nodeBin: process.execPath, send: (ch, text, ms) => { if (ch === 'vo_follow:hyp') got.push([text, ms]); } }); const t0 = Date.now(); const s = await h.run({ op: 'start' }); ok(s.ok, '整合：子程序啟動（' + JSON.stringify(s) + '）');
      const b = fs.readFileSync(wavp), pcm = new Int16Array(b.buffer.slice(b.byteOffset + 44, b.byteOffset + b.length - ((b.length - 44) % 2))); for (let i = 0; i < pcm.length; i += 1600) { h.run({ op: 'pcm', d: pcm.slice(i, i + 1600) }); await new Promise(r => setTimeout(r, 20)); }
      await new Promise(r => setTimeout(r, 1500)); h.stop(); ok(got.length > 5 && /[一-鿿]/.test(got[got.length - 1][0]), '整合：收到辨識文字（' + got.length + ' 次，最後「' + (got.length ? got[got.length - 1][0].slice(0, 20) : '') + '」）'); msg = '；整合 OK（載入＋跑完 ' + (Date.now() - t0) + ' ms）';
      /* vonext4 安靜重置：同一段音訊＋2 秒靜音＋同一段音訊。sidecar 在靜音 ≥1.2 秒時 recognizer.reset(stream)（不重建）；整串文字必須接續——第一段的最終文字保留在最前面、第二段的字接在後面，不縮短、不從頭 */
      { const got2 = [], h2 = H.create({ dirs: [dir], nodeBin: process.execPath, send: (ch, text) => { if (ch === 'vo_follow:hyp') got2.push(text); } }), s2 = await h2.run({ op: 'start' }); ok(s2.ok, '重置：子程序啟動');
        const feed = async x => { for (let i = 0; i < x.length; i += 1600) { h2.run({ op: 'pcm', d: x.slice(i, i + 1600) }); await new Promise(r => setTimeout(r, 20)); } };
        await feed(pcm); await feed(new Int16Array(25600)); await new Promise(r => setTimeout(r, 1500)); const firstEnd = got2[got2.length - 1] || '';   // 第一段＋1.6 秒靜音（>1.2 秒＝已重置）後的整串
        await feed(new Int16Array(6400)); await feed(pcm);
        await new Promise(r => setTimeout(r, 1500)); h2.stop(); const last2 = got2[got2.length - 1] || '';
        ok(firstEnd.length > 5 && last2.startsWith(firstEnd) && last2.length > firstEnd.length * 1.5, '重置：第二段接在第一段後面（第一段 ' + firstEnd.length + ' 字保留在最前面，整串 ' + last2.length + ' 字）');
        let shrink = 0; for (let k = 1; k < got2.length; k++) if (got2[k].length + 3 < got2[k - 1].length) shrink++; ok(shrink === 0, '重置：整串文字全程不縮短（' + got2.length + ' 次更新，縮短 ' + shrink + ' 次）'); }
    } else msg = '；整合略過（沒設 VF_TEST_WAV）';
    /* 記憶體：開關 20 次（像 App 每次錄音 start／stop），主程序 RSS 增量 <50 MB、不留子程序；同一子程序重複 init 也不重載模型（vonext1：重建 recognizer 每次約漏 60 MB） */
    { const cp = require('child_process'), cnt = () => { try { return +cp.execSync("pgrep -f vofollow_sidecar | wc -l").toString().trim(); } catch (e) { return 0; } };
      const rss = () => process.memoryUsage().rss / 1048576, h = H.create({ dirs: [dir], nodeBin: process.execPath, send() {} }), noise = new Int16Array(1600).map((_, i) => Math.sin(i * 0.3) * 3000 + (i * 7919 % 2001 - 1000)), c0 = cnt(); let r0 = 0;
      for (let k = 0; k < 20; k++) { const s = await h.run({ op: 'start' }); if (!s.ok) throw new Error('記憶體測試：start 失敗 ' + JSON.stringify(s)); if (k === 1) r0 = rss(); for (let i = 0; i < 20; i++) { h.run({ op: 'pcm', d: noise }); await new Promise(r => setTimeout(r, 5)); } h.stop(); await new Promise(r => setTimeout(r, 350)); }
      await new Promise(r => setTimeout(r, 500)); ok(rss() - r0 < 50, '開關 20 次：主程序 RSS 增量 ' + (rss() - r0).toFixed(1) + ' MB（<50）'); ok(cnt() <= c0, '開關 20 次：沒有留下辨識子程序');
      const c = cp.fork(path.join(__dirname, '..', 'desktop', 'vofollow_sidecar.js'), [], { silent: true, serialization: 'advanced' }), ps = () => +cp.execSync('ps -o rss= -p ' + c.pid).toString().trim() / 1024, init = () => new Promise(res => { c.once('message', res); c.send({ cmd: 'init', dir }); }); await init(); const a = ps(); for (let k = 0; k < 5; k++) await init(); const d = ps() - a; c.send({ cmd: 'stop' }); ok(d < 50, '同一子程序重複 init 5 次：RSS 增量 ' + d.toFixed(1) + ' MB（<50，不重載模型）'); }
  } else msg = '；整合略過（沒裝語音元件）';
  console.log('✓ test_vofollow：' + n + ' 項通過' + msg);
})().catch(e => { console.error(String(e && e.message || e)); process.exit(1); });
