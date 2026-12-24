/* A8「AI 邊做邊演」純函式測試（不開 Electron）：node tests/test_ai_stage.js
   S1：storyDiff／applyOps（隨機 30 組＋極端）、camOps（小安夾具前後 cutlist）、whyText（截字、字串表代入）
   S3：舞台排程器（見檔尾，S3 才加） */
const assert = require('assert'), fs = require('fs'), os = require('os'), path = require('path');
const R = require('../desktop/ai_replay.js'), ROOT = path.join(__dirname, '..');
let n = 0; const W = m => { n++; process.stdout.write('ok  ' + m + '\n'); };
const clone = v => JSON.parse(JSON.stringify(v));
/* 小安測試夾具（唯一來源 tests/fixtures/kacha_fixture.txt；環境變數 KACHA_FIXTURE 優先） */
const KACHA = process.env.KACHA_FIXTURE || fs.readFileSync(path.join(__dirname, 'fixtures', 'kacha_fixture.txt'), 'utf8').trim().replace(/^~(?=\/|$)/, os.homedir());

/* ---------- 亂數（固定種子，可重現） ---------- */
function rng(seed) { let s = seed >>> 0; return () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; }; }
function mkStory(rand, n, base) { const out = []; for (let i = 0; i < n; i++) { const in_s = Math.round(rand() * 100) / 10; out.push({ id: 'c' + (base + i), media: 'm' + Math.floor(rand() * 4), in_s, out_s: in_s + 1 + Math.round(rand() * 30) / 10, speed: 1, caption: '', source: 'S' + i + '.MP4', note: '', flags: '', score: null, crop: { cx: 0.5, cy: 0.5, zoom: 1 } }); } return out; }
function shuffle(a, rand) { for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(rand() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return a; }
function mutate(story, rand, nextId) {
  let S = clone(story);
  const k = () => Math.floor(rand() * 6);
  if (rand() < 0.5) S = S.filter(() => rand() > 0.25);                                  // 刪
  if (rand() < 0.5 && S.length > 1) { const a = shuffle(S.slice(), rand); S = rand() < 0.5 ? a : (S.splice(0, 0, ...S.splice(Math.floor(rand() * S.length), 1)), S); }   // 亂排／搬一個
  for (const c of S) {                                                                  // 逐欄
    if (rand() < 0.3) { c.in_s += 0.5; c.out_s += rand() < 0.5 ? 0.3 : -0.2; }
    if (rand() < 0.15) c.speed = [1.5, 2, 0.5][k() % 3];
    if (rand() < 0.1) c.trans_in = { type: 'dissolve', dur: 0.3 }; else if (rand() < 0.05) delete c.trans_in;
    if (rand() < 0.1) c.caption = '字' + k();
    if (rand() < 0.05) delete c.crop;
    if (rand() < 0.05) c.curve = { pts: [[0, 1], [1, 2]], preset: 'custom' };
  }
  const add = k() % 4; for (let i = 0; i < add; i++) S.splice(Math.floor(rand() * (S.length + 1)), 0, mkStory(rand, 1, nextId++)[0]);   // 加
  return S;
}

/* ---------- storyDiff ---------- */
{ const A = [{ id: 'a', in_s: 0, out_s: 2 }, { id: 'b', in_s: 1, out_s: 3 }];
  assert.deepStrictEqual(R.storyDiff(A, A), [], '沒變＝沒有 op'); W('storyDiff：沒變＝空'); }
{ const A = [{ id: 'a', in_s: 0, out_s: 2 }], B = [{ id: 'a', in_s: 0, out_s: 2 }, { id: 'b', in_s: 1, out_s: 3 }];
  const ops = R.storyDiff(A, B, { turn: 'ai-1', src: 'ai' }); assert.strictEqual(ops.length, 1); assert.strictEqual(ops[0].op, 'add'); assert.strictEqual(ops[0].after.index, 1); assert.strictEqual(ops[0].turn, 'ai-1'); assert.strictEqual(ops[0].seq, 1);
  assert.ok(R.deq(R.applyOps(A, ops), B)); W('storyDiff：新增'); }
{ const A = [{ id: 'a', in_s: 0, out_s: 2 }, { id: 'b', in_s: 1, out_s: 3 }, { id: 'c', in_s: 1, out_s: 3 }], B = [{ id: 'a', in_s: 0, out_s: 2 }, { id: 'c', in_s: 1, out_s: 3 }];
  const ops = R.storyDiff(A, B); assert.deepStrictEqual(ops.map(o => o.op + ':' + o.id), ['del:b']); assert.strictEqual(ops[0].before.index, 1); assert.ok(R.deq(R.applyOps(A, ops), B)); W('storyDiff：刪除'); }
{ const A = ['a', 'b', 'c', 'd', 'e'].map(id => ({ id })), B = ['a', 'c', 'd', 'e', 'b'].map(id => ({ id }));
  const ops = R.storyDiff(A, B); assert.strictEqual(ops.length, 1, '搬一個＝1 個 move（LIS）'); assert.strictEqual(ops[0].op, 'move'); assert.strictEqual(ops[0].id, 'b'); assert.ok(R.deq(R.applyOps(A, ops), B));
  const B2 = ['e', 'a', 'b', 'c', 'd'].map(id => ({ id })); const o2 = R.storyDiff(A, B2); assert.strictEqual(o2.length, 1); assert.strictEqual(o2[0].id, 'e'); assert.strictEqual(o2[0].after.index, 0); assert.ok(R.deq(R.applyOps(A, o2), B2));
  const B3 = ['e', 'd', 'c', 'b', 'a'].map(id => ({ id })); const o3 = R.storyDiff(A, B3); assert.strictEqual(o3.length, 4, '全反轉＝n-1 個 move'); assert.ok(R.deq(R.applyOps(A, o3), B3)); W('storyDiff：移動用 LIS（op 數最少）'); }
{ const A = [{ id: 'a', in_s: 0, out_s: 5, speed: 1, caption: 'x', kb: { mode: 'right' } }], B = [{ id: 'a', in_s: 1, out_s: 4, speed: 2, caption: 'y', trans_in: { type: 'fade', dur: 0.3 } }];
  const ops = R.storyDiff(A, B); assert.deepStrictEqual(ops.map(o => o.op), ['trim', 'speed', 'trans', 'mod']); assert.deepStrictEqual(ops[0].before, { in_s: 0, out_s: 5 }); assert.deepStrictEqual(ops[0].after, { in_s: 1, out_s: 4 });
  const mod = ops[3]; assert.deepStrictEqual(mod.gone, ['kb']); assert.strictEqual(mod.after.caption, 'y'); assert.ok(R.deq(R.applyOps(A, ops), B)); assert.strictEqual(A[0].in_s, 0, '不改輸入'); W('storyDiff：逐欄 trim／speed／trans／mod、刪欄位'); }
{ const A = { story: [{ id: 'a' }], music: { file: 'x.mp3' } }, B = { story: [{ id: 'a' }], music: { file: 'y.mp3' }, cards: [{ id: 1 }] };
  const ops = R.storyDiff(A, B); assert.deepStrictEqual(ops.map(o => o.op), ['music', 'card']); assert.ok(R.deq(R.applyOps(A, ops), B)); W('storyDiff：音樂／卡片整體'); }
{ let bad = 0, total = 0, minViol = 0;
  for (let seed = 1; seed <= 60; seed++) {
    const rand = rng(seed * 7919), A = mkStory(rand, Math.floor(rand() * 12), 0), B = mutate(A, rand, 100);
    const ops = R.storyDiff(A, B, { src: 'auto', turn: 't' + seed }); total++;
    if (!R.deq(R.applyOps(A, ops), B)) { bad++; console.error('不等於後：seed', seed); }
    if (ops.some(o => o.op === 'replace')) { bad++; console.error('走到安全網：seed', seed); }
    const idsB = new Set(B.map(c => c.id)), idsA = new Set(A.map(c => c.id)), common = B.map(c => c.id).filter(i => idsA.has(i)), posA = new Map(A.filter(c => idsB.has(c.id)).map((c, i) => [c.id, i]));
    // 共同 id 的最長遞增子序列長度（DP 對照）：move 數必須 = 共同數 − LIS
    const seq = common.map(i => posA.get(i)); const dp = seq.map(() => 1); for (let i = 0; i < seq.length; i++) for (let j = 0; j < i; j++) if (seq[j] < seq[i]) dp[i] = Math.max(dp[i], dp[j] + 1); const lis = seq.length ? Math.max(...dp) : 0;
    if (ops.filter(o => o.op === 'move').length !== seq.length - lis) minViol++;
    ops.forEach((o, i) => { if (o.seq !== i + 1) bad++; });
  }
  assert.strictEqual(bad, 0, '隨機 60 組：套回前＝後'); assert.strictEqual(minViol, 0, 'move 數＝共同數−LIS'); W('storyDiff：隨機 60 組「op 依序套回前＝後」、move 數最少'); }
{ const A = [{ id: 'a' }], big = []; for (let i = 0; i < 400; i++) big.push({ id: 'x' + i, in_s: i, out_s: i + 1 });
  const t0 = process.hrtime.bigint(); const ops = R.storyDiff(A, big); const ms = Number(process.hrtime.bigint() - t0) / 1e6; assert.ok(R.deq(R.applyOps(A, ops), big)); assert.ok(ms < 50, '400 段 ' + ms + 'ms'); W('storyDiff：400 段 ' + ms.toFixed(1) + 'ms'); }

/* ---------- aianim：逐步操作腳本（animScript：多段存檔串起來、粗剪→修剪）＋每步時長（pace）＋快照串取故事（trailStories） ---------- */
{ const mk = (id, a, b, x) => Object.assign({ id, media: 'm' + id, in_s: a, out_s: b }, x || {});
  const s0 = { story: [] }, s1 = { story: [mk('a', 1, 3), mk('b', 0, 2), { id: 'p', media: 'img', dur_s: 2 }] }, s2 = { story: [mk('b', 0, 1.5), mk('a', 1, 3, { speed: 1.5 }), mk('c', 5, 9)] };
  const sc = R.animScript([s0, s1, s2]); assert.ok(R.deq(R.applyOps(s0, sc), s2), '套完＝最後的故事');
  const adds = sc.filter(o => o.op === 'add'), rough = adds.filter(o => o.rough), fine = sc.filter(o => o.fine);
  assert.strictEqual(rough.length, 3, '有入出點的新片段都先粗剪落下（照片沒有入出點＝直接落）'); assert.strictEqual(fine.length, 3, '每個粗剪都修回真正長度');
  const iA = sc.findIndex(o => o.fine && o.id === 'a'), lastAdd1 = sc.map((o, i) => o.stage === 1 && o.op === 'add' ? i : -1).filter(i => i >= 0).pop(); assert.ok(iA > lastAdd1, '同一段：先全部落下，再修剪');
  assert.ok(sc.every((o, i) => i === 0 || o.stage >= sc[i - 1].stage), '依存檔先後'); assert.deepStrictEqual(sc.map(o => o.seq), sc.map((_, i) => i + 1));
  for (const o of rough) { const c = o.after.clip, real = s1.story.concat(s2.story).find(x => x.id === o.id); assert.ok(c.in_s >= 0 && c.in_s <= real.in_s && c.out_s > real.out_s, '粗剪包住真正的範圍、入點不小於 0'); }
  assert.ok(R.deq(R.applyOps(s0, R.animScript([s0, s1, s2], { rough: false })), s2) && !R.animScript([s0, s2], { rough: false }).some(o => o.rough), 'rough:false＝不加粗剪');
  // 隨機：多段存檔串起來，套完一定等於最後一段
  const rand = rng(1203); let bad = 0; for (let t = 0; t < 40; t++) { const L = [mkStory(rand, Math.floor(rand() * 8), 0)]; let id = 100; for (let k = 0; k < 1 + Math.floor(rand() * 4); k++) { L.push(mutate(L[L.length - 1], rand, id)); id += 10; } const s = R.animScript(L); if (!R.deq(R.applyOps(L[0], s), L[L.length - 1])) bad++; }
  assert.strictEqual(bad, 0, '隨機 40 串：套完＝最後一段');
  W('animScript：多段存檔串起來、新片段先粗剪落下再修剪、套完＝最終故事（隨機 40 串）');
  const p = R.pace(sc); assert.ok(p.total >= 5000 && p.total <= 16000 && p.ops.every(o => o.batchMs >= 120), '少步＝放慢到 ≥5 秒、每步 ≥120ms');
  const big = []; for (let i = 0; i < 300; i++) big.push({ op: 'add', id: 'x' + i }); const q = R.pace(big); assert.ok(q.total <= 16100 && q.shown < 300 && q.shown >= 6 && big[299].batchMs > 0 && big[0].batchMs > 0 && big[150].quick, '很多步：總長 ≤16 秒、頭尾演、中間直接到位');
  W('pace：整段 5～16 秒，步數太多只演頭尾');
  const snap = st => ({ files: { '專案檔/story.json': JSON.stringify(st) } }); const ts = R.trailStories([snap(s0), snap(s0), { files: {} }, snap(s1), snap(s2)]); assert.strictEqual(ts.length, 3, '重複與沒有故事的快照去掉'); assert.ok(R.deq(ts[2], s2));
  assert.strictEqual(R.trailStories([{ files: { 'reel/story.json': JSON.stringify(s1.story) } }])[0].story.length, 3, '舊位置 reel/story.json、陣列格式');
  W('trailStories：快照串 → 每次存檔的故事');
  const nz = R.diff({ files: {}, stats: { '.autosave/1/logic.json': '1:1', 'habits/events.jsonl': '1:1', '_ai_req.json': '1:1', 'cutlist.json': '1:1', 'x.txt': '1:1' } }, { files: {}, stats: { '.autosave/1/logic.json': '2:2', '.autosave/2/project.json': '1:1', 'habits/events.jsonl': '2:2', '_ai_req.json': '2:2', 'cutlist.json': '2:2', 'x.txt': '2:2' } });
  assert.deepStrictEqual(nz.map(a => a.label), ['改了 x.txt'], '自動存檔、使用紀錄、AI 請求暫存、短片 cutlist.json 不列成改動');
  W('diff：雜訊檔不列（作者 12/03 重播一半時間在演這些）');
}
/* ---------- camOps（小安夾具前後 cutlist） ---------- */
if (fs.existsSync(KACHA)) { const FIX = path.join(KACHA, 'speaker_switch', 'cutlist_final.json');
  const after = JSON.parse(fs.readFileSync(FIX, 'utf8')), before = clone(after), fps = 23.976;
  // 把前 8 個「有特寫」的片段改成全景、再改 2 個全景成特寫＝前狀態（這樣 after 相對 before 有 10 處換機位）
  let k = 0; for (const c of before.clips) { if (k < 8 && c.camera !== 'wide' && c.camera !== 'blank') { c.camera = 'wide'; k++; } }
  const ops = R.camOps(before, after, fps); assert.ok(ops.length >= 1 && ops.length <= 8, 'cam op 數 ' + ops.length);
  assert.ok(ops.every(o => o.src === 'cam' && o.op === 'cam' && o.before.camera === 'wide' && o.after.camera && o.after.camera !== 'wide' && o.r1 > o.r0), '全是 wide→特寫');
  assert.ok(ops.every((o, i) => o.seq === i + 1 && /^-?\d+\.\d\d-\d+\.\d\d$/.test(o.id)));   /* clip8：錄音機秒可以是負的（12/02 夾具 podcast.start_s＝−0.92：攝影機比錄音機早開） */
  assert.ok(ops.some(o => o.reason === 'speaking' && o.who), '有 reason＝speaking 且帶 who'); assert.deepStrictEqual(R.camOps(after, after, fps), [], '沒變＝空');
  assert.deepStrictEqual(R.camOps(null, after, fps).length, 0, '前沒有清單（rebuild）＝不演'); W('camOps：小安夾具 ' + ops.length + ' 處換機位'); }

/* ---------- camOpsFromClips（timeline.json 的 clips 前後；S9 訪談） ---------- */
if (fs.existsSync(KACHA)) { const FIX = path.join(KACHA, 'preview', 'timeline.json');
  const after = JSON.parse(fs.readFileSync(FIX, 'utf8')).clips, before = clone(after); let k = 0, changed = [];
  for (const c of before) { if (k < 12 && c.camera !== 'wide' && c.camera !== 'blank') { c.camera = 'wide'; changed.push(c.id); k++; } }
  const ops = R.camOpsFromClips(before, after, { turn: 't' }); assert.strictEqual(ops.length, changed.length, '每個被改的片段一個 op');
  assert.ok(ops.every((o, i) => o.src === 'cam' && o.op === 'cam' && o.seq === i + 1 && o.before.camera === 'wide' && o.after.camera !== 'wide' && changed.includes(o.clipId) && o.t1 > o.t0), 'wide→特寫、依序'); assert.ok(ops.every((o, i) => !i || ops[i - 1].t0 <= o.t0), '依時間軸排序');
  assert.ok(ops.some(o => o.reason === 'speaking' && o.who), '帶 reason＝speaking 與 who'); assert.deepStrictEqual(R.camOpsFromClips(after, after), [], '沒變＝空'); assert.deepStrictEqual(R.camOpsFromClips(null, after), [], '排片前沒有資料＝不演');
  // 排片前把一個片段切成兩半（最終片段中點只落在其中一半）也要找得到
  const b2 = clone(after); const c0 = b2.find(c => c.camera !== 'wide' && c.dur_s > 2); const half = { ...c0, dur_s: c0.dur_s / 2 }, half2 = { ...c0, src_s: c0.src_s + c0.dur_s / 2, dur_s: c0.dur_s / 2, camera: 'wide' }; b2.splice(b2.indexOf(c0), 1, half, half2);
  assert.strictEqual(R.camOpsFromClips(b2, after).length, 1, '前後切點不同也能用中點對上（只有下半不同→最終片段中點在下半→1 個 op）');
  let t0 = process.hrtime.bigint(); const big = []; for (let i = 0; i < 2000; i++) big.push({ id: i, tl_s: i, dur_s: 1, src_s: i, camera: i % 2 ? 'A' : 'B' }); const bb = big.map(c => ({ ...c, camera: 'wide' })); const o2 = R.camOpsFromClips(bb, big); const ms = Number(process.hrtime.bigint() - t0) / 1e6; assert.strictEqual(o2.length, 2000); assert.ok(ms < 100, '2000 段 ' + ms + 'ms');
  W('camOpsFromClips：小安夾具 ' + ops.length + ' 處、2000 段 ' + ms.toFixed(1) + 'ms'); }

/* ---------- why ---------- */
{ const DICT = { 'aistage.why.add': '加入 {name}', 'aistage.why.del': '拿掉 {name}', 'aistage.why.trim': '把第 {k} 段縮到 {s} 秒', 'aistage.why.move': '把 {name} 移到第 {k} 段', 'aistage.why.speed': '第 {k} 段改成 {x}×', 'aistage.why.auto': '分數 {score}：{note}', 'aistage.why.cam.speaker': '{who} 在講，切他的特寫', 'aistage.why.cam.wide': '兩人對話，拉全景', 'aistage.why.cam.other': '換到 {cam}' };
  const t = (k, a) => String(DICT[k] || k).replace(/\{(\w+)\}/g, (m, x) => a && a[x] !== undefined ? a[x] : m);
  const S = [{ id: 'a', caption: '開場', in_s: 0, out_s: 2 }, { id: 'b', source: 'GX014.MP4', in_s: 0, out_s: 4, speed: 2, score: 7.5, note: '笑聲最大' }];
  assert.strictEqual(R.whyText({ op: 'add', id: 'b', after: { clip: S[1] } }, t, { story: S }), '加入 GX014.MP4');
  assert.strictEqual(R.whyText({ op: 'add', id: 'b', src: 'auto', after: { clip: S[1] } }, t, { story: S }), '分數 7.5：笑聲最大');
  assert.strictEqual(R.whyText({ op: 'del', id: 'a', before: { clip: S[0] } }, t, { story: S }), '拿掉 開場');
  assert.strictEqual(R.whyText({ op: 'move', id: 'b' }, t, { story: S }), '把 GX014.MP4 移到第 2 段');
  assert.strictEqual(R.whyText({ op: 'speed', id: 'b', after: { speed: 1.5 } }, t, { story: S }), '第 2 段改成 1.5×');
  assert.strictEqual(R.whyText({ op: 'trim', id: 'b', after: { in_s: 0, out_s: 3 } }, t, { story: S }), '把第 2 段縮到 1.5 秒', '長度＝(out−in)/speed');
  assert.strictEqual(R.whyText({ op: 'cam', reason: 'speaking', who: 'AMING', after: { camera: 'AMING' } }, t), 'AMING 在講，切他的特寫');
  assert.strictEqual(R.whyText({ op: 'cam', reason: 'overlap', after: { camera: 'wide' } }, t), '兩人對話，拉全景');
  assert.strictEqual(R.whyText({ op: 'cam', reason: 'hold', after: { camera: 'B' } }, t), '換到 B');
  const long = '這段笑聲最大所以放在最開頭當作鉤子讓人想繼續看下去'; const w = R.whyText({ op: 'add', id: 'b', why: long }, t, { story: S });
  assert.strictEqual(Array.from(w).length, 24); assert.ok(w.endsWith('…'), 'AI 句截 24 字加…'); assert.strictEqual(R.whyText({ op: 'add', id: 'b', why: '短句' }, t), '短句', 'AI 句不經字串表');
  assert.ok(!/\{\w+\}/.test(R.whyText({ op: 'move', id: 'zz' }, t, { story: S })), '佔位符都代入'); W('whyText：模板代入、AI 原句截 24 字'); }

/* ---------- 字串表（S2）：why 用到的鍵都在 zh-TW、佔位符都有程式會代入的名字 ---------- */
{ const zh = JSON.parse(fs.readFileSync(path.join(ROOT, 'locales', 'zh-TW.json'), 'utf8')); const t = (k, a) => String(zh[k] || k).replace(/\{(\w+)\}/g, (m, x) => a && a[x] !== undefined ? a[x] : m);
  const S = [{ id: 'a', caption: '開場', in_s: 0, out_s: 2, score: 8, note: '好' }];
  for (const o of [{ op: 'add', id: 'a' }, { op: 'add', id: 'a', src: 'auto' }, { op: 'del', id: 'a', before: { clip: S[0] } }, { op: 'trim', id: 'a', after: { out_s: 3 } }, { op: 'move', id: 'a' }, { op: 'speed', id: 'a', after: { speed: 2 } }, { op: 'cam', reason: 'speaking', who: 'A', after: { camera: 'A' } }, { op: 'cam', reason: 'overlap', after: { camera: 'wide' } }, { op: 'cam', reason: 'hold', after: { camera: 'B' } }]) {
    const w = R.whyParts(o, { story: S }); assert.ok(zh[w.key], '字串表沒有 ' + w.key); const txt = R.whyText(o, t, { story: S }); assert.ok(txt && !/\{\w+\}/.test(txt), w.key + ' 佔位符沒代完：' + txt); }
  W('字串表：why 九種都有鍵、佔位符代完'); }

/* ---------- S4 游標路徑避開監視器（GEO-BEGIN／END 純函式） ---------- */
{ const src = fs.readFileSync(path.join(ROOT, 'desktop', 'tlshared.js'), 'utf8'), m = src.match(/\/\*GEO-BEGIN\*\/([\s\S]*?)\/\*GEO-END\*\//); assert.ok(m, '找不到 GEO 區段');
  const G = new Function(m[1] + '; return { segHitsRect, routeAround, pathAt };')(), rect = { left: 300, top: 100, right: 700, bottom: 500 };
  assert.ok(G.segHitsRect(100, 300, 900, 300, rect) && !G.segHitsRect(100, 50, 900, 50, rect) && G.segHitsRect(350, 150, 360, 160, rect) && !G.segHitsRect(100, 300, 290, 300, rect));
  assert.deepStrictEqual(G.routeAround(100, 700, 900, 650, rect), [[100, 700], [900, 650]], '沒穿過＝直線'); assert.deepStrictEqual(G.routeAround(100, 300, 900, 300, null), [[100, 300], [900, 300]], '沒有監視器矩形＝直線');
  assert.strictEqual(G.routeAround(500, 300, 900, 300, rect).length, 2, '起點在監視器上＝直線（終點本來就不在監視器上）');
  for (const [a, b, c, d] of [[100, 300, 900, 300], [100, 120, 900, 480], [500, 20, 500, 800], [100, 800, 900, 20]]) {
    const R = G.routeAround(a, b, c, d, rect); assert.ok(R.length >= 3, '穿過＝折線'); assert.deepStrictEqual(R[0], [a, b]); assert.deepStrictEqual(R[R.length - 1], [c, d]);
    for (let i = 1; i < R.length; i++) assert.ok(!G.segHitsRect(R[i - 1][0], R[i - 1][1], R[i][0], R[i][1], rect), '折線每一段都不穿過監視器'); }
  const R2 = G.routeAround(100, 300, 900, 300, rect), p1 = G.pathAt(R2, 0), p2 = G.pathAt(R2, 1), pm = G.pathAt(R2, 0.5); assert.deepStrictEqual(p1, [100, 300]); assert.deepStrictEqual(p2, [900, 300]); assert.ok(pm[1] < rect.top || pm[1] > rect.bottom, '中段走監視器上緣或下緣');
  W('游標路徑：穿過監視器就繞上緣／下緣、折線不穿過、起訖不動'); }

/* ---------- S3 舞台排程器（假時鐘、假 rAF；原始碼取自 tlshared.js 的 STAGE-BEGIN／END） ---------- */
{ const src = fs.readFileSync(path.join(ROOT, 'desktop', 'tlshared.js'), 'utf8'), m = src.match(/\/\*STAGE-BEGIN\*\/([\s\S]*?)\/\*STAGE-END\*\//); assert.ok(m, '找不到 STAGE 區段');
  const createStage = new Function(m[1] + '; return createStage;')();
  function rig(o) {
    o = o || {}; let t = 1000, id = 0; const raf = new Map(), timers = new Map(), written = []; let still = !!o.still, rafOn = o.rafOn !== false;
    const env = { now: () => t, raf: f => { const k = ++id; if (rafOn) raf.set(k, f); return k; }, caf: k => raf.delete(k), setT: (f, ms) => { const k = ++id; timers.set(k, { at: t + ms, f }); return k; }, clearT: k => timers.delete(k), still: () => still, write: r => written.push(r) };
    const S = createStage(env), log = [];
    S.handlers.play = (op, c) => { log.push(['play', op.id, Math.round(c.ms)]); return S.tween(c.ms, () => {}); }; S.handlers.settle = op => log.push(['settle', op.id]); S.handlers.fail = op => { log.push(['fail', op.id]); };
    const flush = () => new Promise(r => setImmediate(r));
    async function advance(ms, step) { step = step || 16; const end = t + ms; while (t < end) { t = Math.min(end, t + step); const f = [...raf.values()]; raf.clear(); for (const fn of f) fn(); for (const [k, v] of [...timers]) if (v.at <= t) { timers.delete(k); v.f(); } await flush(); } }
    return { S, env, log, advance, flush, written, setStill: v => { still = v; }, pending: () => raf.size + timers.size, setRaf: v => { rafOn = v; } };
  }
  const mk = (n, o) => Array.from({ length: n }, (_, i) => Object.assign({ id: 'c' + i, op: 'add', src: 'ai' }, o));
  (async () => {
    { const r = rig(); const got = []; const p = r.S.tween(100, u => got.push(+u.toFixed(2))); await r.advance(200); await p; assert.strictEqual(got[got.length - 1], 1); assert.ok(got.length >= 6 && got.length <= 9, '16ms 一格 ≈ ' + got.length + ' 格'); await r.advance(100); assert.strictEqual(r.pending(), 0, '沒東西動＝迴圈停（rAF 與備援計時器都清掉）'); W('排程器：一條迴圈、tween 0→1、跑完迴圈停'); }
    { const r = rig({ rafOn: false }); const p = r.S.tween(120, () => {}); await r.advance(400, 50); await p; W('排程器：rAF 不來（視窗被遮住）時備援計時器照樣推進'); }
    { const r = rig({ still: true }); const got = []; await r.S.tween(500, u => got.push(u)); assert.deepStrictEqual(got, [1]); assert.strictEqual(r.S.running(), false); W('排程器：still（減少動畫／背景頁）＝直接到位'); }
    { const r = rig(); let alive = true; const got = []; const p = r.S.tween(1000, u => got.push(u), { alive: () => alive, abortFinal: true }); await r.advance(100); alive = false; await r.advance(40); await p; assert.strictEqual(got[got.length - 1], 1, 'abortFinal 補到終點'); const q = r.S.tween(1000, u => got.push('x' + u), { alive: () => false }); await r.advance(40); await q; assert.ok(!got.some(x => typeof x === 'string'), '沒 abortFinal 就不補'); W('排程器：demoEnd 式作廢（alive）＋abortFinal'); }
    { const r = rig(); r.S.beginTurn(); r.S.pushBatch(mk(3)); await r.advance(4000); assert.deepStrictEqual(r.log.map(x => x[0] + x[1]), ['playc0', 'playc1', 'playc2']); assert.deepStrictEqual(r.log.map(x => x[2]), [650, 650, 650], '1× add＝650ms'); W('排程器：1× 每步基本時長'); }
    { const r = rig(); r.S.beginTurn(); r.S.setSpeed(2); r.S.push({ id: 'a', op: 'add' }); r.S.push({ id: 'b', op: 'trim' }); await r.advance(2000); assert.deepStrictEqual(r.log.map(x => x[2]), [325, 225], '2×＝減半'); r.S.setSpeed(1); W('排程器：2× 時間減半'); }
    { const r = rig(); r.S.beginTurn(); r.S.pushBatch(mk(8)); await r.flush(); await r.advance(20); assert.strictEqual(r.log[0][2], Math.round(650 / 1.5), '佇列 >6 → 1.5×'); await r.advance(8000); W('排程器：追趕 >6 步自動 1.5×'); }
    { const r = rig(); r.S.beginTurn(); r.S.pushBatch(mk(20)); await r.advance(30); const played = r.log.filter(x => x[0] === 'play').map(x => x[1]), settled = r.log.filter(x => x[0] === 'settle').map(x => x[1]); await r.advance(3000);
      assert.ok(settled.length >= 18 || r.log.filter(x => x[0] === 'settle').length >= 18, '>15 步：前面的直接到位'); assert.strictEqual(r.log.filter(x => x[0] === 'play').pop()[1], 'c19', '只演最新一步'); W('排程器：追趕 >15 步只演最新一步、其餘到位'); }
    { const r = rig(); r.S.beginTurn(); const ops = mk(30, { src: 'auto' }); r.S.pushBatch(ops); await r.advance(9000); const pl = r.log.filter(x => x[0] === 'play'), se = r.log.filter(x => x[0] === 'settle');
      assert.strictEqual(pl.length, 9, '>24 段：演前 8＋最後 1'); assert.strictEqual(pl[8][1], 'c29'); assert.strictEqual(se.length, 21, '中間 21 段一次到位'); assert.ok(pl.reduce((a, x) => a + x[2], 0) <= 6000, '總長 ≤6 秒'); W('排程器：自動排片 30 段＝前 8＋最後 1、總長 ≤6 秒'); }
    { const r = rig(); r.S.beginTurn(); r.S.pushBatch(mk(10, { src: 'auto' })); await r.advance(8000); const pl = r.log.filter(x => x[0] === 'play'); assert.ok(pl.reduce((a, x) => a + x[2], 0) <= 6000 + 1, '10 段 1× 總長 ≤6 秒：' + pl.reduce((a, x) => a + x[2], 0)); W('排程器：自動排片 10 段總長 ≤6 秒'); }
    { const r = rig(); r.S.beginTurn(); r.S.pushBatch(mk(5)); await r.advance(100); const t0 = r.env.now(); r.S.skip(); const ms = r.env.now() - t0; assert.strictEqual(r.log.filter(x => x[0] === 'settle').length, 5, '正在演的＋佇列裡的全部到位'); assert.strictEqual(r.S.queued(), 0); assert.ok(ms < 200, '<200ms'); assert.strictEqual(r.S.tasks(), 0, '動畫計時器全清');
      r.log.length = 0; r.S.push({ id: 'late', op: 'add' }); await r.advance(100); assert.deepStrictEqual(r.log, [['settle', 'late']], '跳過後這回合的 op 直接到位'); r.S.beginTurn(); r.S.push({ id: 'new', op: 'add' }); await r.advance(100); assert.strictEqual(r.log.pop()[0], 'play', '新回合恢復演出'); W('排程器：跳過＝清佇列、到位、記住這回合；新回合恢復'); }
    { const r = rig(); let stopped = 0; r.S.handlers.onStop = () => stopped++; r.S.beginTurn(); r.S.pushBatch(mk(4)); await r.advance(50); r.S.stop(); assert.strictEqual(stopped, 1); assert.strictEqual(r.log.filter(x => x[0] === 'settle').length, 4); r.S.push({ id: 'x', op: 'add' }); assert.strictEqual(r.log.pop()[0], 'settle'); W('排程器：停止＝onStop＋已落地的全部到位'); }
    { const r = rig(); r.S.beginTurn(); r.S.push({ id: 'ok1', op: 'add' }); r.S.push({ id: 'bad', op: 'trim', failed: '入點超出素材' }); r.S.push({ id: 'ok2', op: 'add' }); await r.advance(3000); assert.deepStrictEqual(r.log.map(x => x[0] + ':' + x[1]), ['play:ok1', 'fail:bad', 'play:ok2'], '失敗的步走 fail、後面的照演'); W('排程器：op 失敗走 fail、不影響後續'); }
    { const r = rig(); let thrown = 0; r.S.handlers.play = () => { thrown++; throw new Error('boom'); }; r.S.beginTurn(); r.S.push({ id: 'a', op: 'add' }); r.S.push({ id: 'b', op: 'add' }); await r.advance(500); assert.strictEqual(thrown, 2); assert.strictEqual(r.log.filter(x => x[0] === 'settle').length, 2, '演出例外＝該步直接到位'); assert.ok(r.S.report().error); W('排程器：舞台例外＝到位、記 error'); }
    { const r = rig(); r.S.beginTurn(); r.S.pushBatch(mk(3)); await r.advance(3000); const rep = r.S.flush(); assert.strictEqual(r.written.length, 1); assert.strictEqual(rep.ops, 3); assert.ok(rep.frames > 50 && rep.p95 >= 0 && rep.max >= rep.p95 && rep.p50 <= rep.p95); assert.strictEqual(rep.skipped, false); assert.ok(rep.ms >= 1900); W('排程器：量測 report／flush（p50／p95／max／frames／ops／ms）'); }
    { const r = rig(); let idle = 0; r.S.handlers.idle = () => idle++; r.S.beginTurn(); r.S.push({ id: 'a', op: 'add' }); await r.advance(15000); assert.strictEqual(idle, 0); await r.advance(6000); assert.strictEqual(idle, 1, '20 秒沒新 op＝idle（游標淡出）'); W('排程器：等待超過 20 秒沒新 op → idle'); }
    process.stdout.write('\n' + n + ' 組通過\n');
  })().catch(e => { console.error(e); process.exit(1); });
}
