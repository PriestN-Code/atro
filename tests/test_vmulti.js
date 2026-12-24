// vmulti：正片影像多軌的換機位換算——前端 desktop/tlshared.js CAMS 與 core/reel_data.cam_switch 對拍（同一批片段、結果要一樣）
// node tests/test_vmulti.js
const fs = require('fs'), path = require('path'), os = require('os'), assert = require('assert'), { execFileSync } = require('child_process');
const ROOT = path.join(__dirname, '..'), tl = fs.readFileSync(path.join(ROOT, 'desktop', 'tlshared.js'), 'utf8');
let pass = 0; const ok = (c, m) => { assert(c, m); pass++; console.log('PASS ' + m); };
const i = tl.indexOf('  const CAMS = (() => {'), j = tl.indexOf('\n  })();', i); assert(i >= 0 && j > i, 'CAMS');
const CAMS = new Function(tl.slice(i, j + 8) + '\nreturn CAMS;')();
const venv = path.join(os.homedir(), 'venvs/editdesk/bin/python'), PY = process.env.PY || (process.platform === 'win32' ? 'python' : fs.existsSync(venv) ? venv : 'python3');
const J = JSON.parse(execFileSync(PY, ['-I', '-X', 'utf8', path.join(ROOT, 'tests', 'test_vmulti.py'), '--cases'], { cwd: ROOT, encoding: 'utf8', maxBuffer: 1 << 26 }));
const M = id => J.media.find(m => m.id === id), near = (a, b, e) => Math.abs(a - b) <= e;
ok(J.cams.length === 3 && J.cases.length >= 10, '夾具：3 台攝影機、' + J.cases.length + ' 個片段');
let same = 0, refused = 0;
for (const k of J.cases) {
  const r = CAMS.switch(k.clip, J.cams, M, k.to), tag = k.clip.media + '→' + k.to;
  if (!k.out) { assert.strictEqual(r.why, k.why, tag + ' 原因'); refused++; continue; }
  assert(r.clip, tag + ' 要換得過去（' + r.why + '）');
  assert.strictEqual(r.clip.media, k.out.media, tag + ' 檔'); assert.strictEqual(r.clip.source, k.out.source, tag + ' source');
  for (const f of ['in_s', 'out_s']) assert(near(r.clip[f], k.out[f], 2e-6), tag + ' ' + f + ' ' + r.clip[f] + ' vs ' + k.out[f]);
  assert.deepStrictEqual(r.clip.crop, { cx: 0.5, cy: 0.5, zoom: 1 }, tag + ' 構圖置中');
  (k.out.captions_auto || []).forEach((q, n) => { const p = r.clip.captions_auto[n]; assert(near(p.t0, q.t0, 1.1e-3) && near(p.t1, q.t1, 1.1e-3) && p.text === q.text, tag + ' 字幕 ' + n); if (q.o) assert(near(p.o[0], q.o[0], 1.1e-3) && near(p.o[1], q.o[1], 1.1e-3), tag + ' 字幕原時間'); });
  for (const f of Object.keys(k.out)) if (!['media', 'source', 'in_s', 'out_s', 'crop', 'captions_auto'].includes(f)) assert.deepStrictEqual(r.clip[f], k.out[f], tag + ' 欄位 ' + f);
  assert.strictEqual(k.clip.media, J.cases.find(x => x === k).clip.media); same++;
}
ok(same >= 5, '換得過去的 ' + same + ' 段：檔、入出點（≤2 µs）、字幕時間、其他欄位都跟 Python 一樣');
ok(refused >= 5, '換不過去的 ' + refused + ' 段：原因代碼一樣（same／nocam／curve／none／bad）');
{ const c = J.cases[0].clip, a = CAMS.avail(c, J.cams, M); ok(a.length === 3 && a.filter(x => x.cur).length === 1 && a[CAMS.of(J.cams, c.media)].cur && a.filter(x => x.ok).length === 2, '各台有沒有畫面：目前那台 cur、另外兩台 ok'); }
{ const k = J.cases.find(x => x.why === 'none'), a = CAMS.avail(k.clip, J.cams, M); ok(a[k.to].ok === false && !a[k.to].cur, '那台這一刻沒畫面＝不能換（備用塊不畫）'); }
ok(CAMS.avail({ media: 'mad', in_s: 0, out_s: 5 }, J.cams, M) === null && CAMS.of(J.cams, 'mpic') === -1, '不是攝影機素材（廣告、照片）＝沒有機位');
{ const k = J.cases.find(x => x.clip.curve), a = CAMS.avail(k.clip, J.cams, M); ok(a.every(x => !x.ok), '變速曲線的段落不能換'); }
console.log(pass + ' passed');
