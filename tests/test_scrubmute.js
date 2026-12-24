// scrubmute（scrubfix）：抽 desktop/reel/monitor.js 的 seekTo＋scrubAud 段，配假 mpv。node tests/test_scrubmute.js
const fs = require('fs'), path = require('path'), assert = require('assert');
const src = fs.readFileSync(path.join(__dirname, '..', 'desktop', 'reel', 'monitor.js'), 'utf8');
const cut = (a, b) => { const i = src.indexOf(a), j = src.indexOf(b, i); assert(i >= 0 && j > i, a); return src.slice(i, j); };
const seekSrc = cut('  function seekTo(', '  function seekSettle');
let body = cut('  let saQ = Promise.resolve()', '  function seekOne');
assert(/const SA_IDLE = 1500/.test(body)); body = body.replace('const SA_IDLE = 1500', 'const SA_IDLE = 150');   // 測試縮時 10 倍
const sleep = ms => new Promise(r => setTimeout(r, ms));
function make(opts) {
  opts = opts || {};
  const log = [], gl = { aid: 1 }, loc = {};   // gl＝全域 aid；loc＝file-local（換檔清掉）
  const M = { file: 'a.mp4', edl: null, pos: 0, store: { view: { t: 0 } } };
  const mpv = async (cmd, k, v, ex) => { log.push([Date.now(), cmd, k, v, ex]);
    if (cmd === 'get_property') return 'aid' === k ? ('aid' in loc ? loc.aid : gl.aid) : null;
    if (cmd === 'set_property') { if (k === 'aid') gl.aid = v; if (k === 'file-local-options/aid') loc.aid = v; } return null; };
  const loadFile = f => { M.file = f; delete loc.aid; };   // mpv：file-local 選項換檔即清
  const f = new Function('M', 'mpv', 'inEdl', 'edlPos', 'applyGain', 'skState', `let skQ = null, skLast = 0, skTm = 0, skKf = false, skFast = false, skRun = null, skDrag = false, skDragTm = 0; const skDragArm = () => {}; const seekSettle = () => {}; const onOrig = () => false;   /* scrubj：拖動旗標與閒置清旗標在本測試範圍外，給空殼 */\n${seekSrc.replace(/skRun = \(async[\s\S]*?\}\)\(\);/, 'skRun = null;')}\n${body}\nreturn { seekTo, scrubAud, st: () => !!saSt };`);
  return { M, mpv, log, gl, loc, loadFile, api: f(M, mpv, () => false, x => x, () => {}, null) };
}
(async () => {
  // 🟡4：連拖 600ms（每 20ms 一次 seek，> SA_IDLE 150ms）→ 拖動中一直沒聲音、沒有 seek absolute+exact；停手 150ms 後才還原
  { const t = make(); await t.api.scrubAud(true); assert.strictEqual(t.loc.aid, 'no');
    const t0 = Date.now(); while (Date.now() - t0 < 600) { t.api.seekTo(1); await sleep(20); }
    assert(t.api.st(), '拖動中不該還原'); assert.strictEqual(t.loc.aid, 'no');
    assert(!t.log.some(x => x[1] === 'seek' && x[4] === 'absolute+exact'), '拖動中不該插 exact seek');
    await sleep(300); assert(!t.api.st(), '停手後要還原'); assert.strictEqual(t.loc.aid, 1); console.log('ok 🟡4 停手才還原'); }
  // 🟡5：全部走 file-local-options/aid；拖動中換檔（loadClip／loadMedia 不帶 aid）→ 全域 aid 沒被動、新檔有聲音
  { const t = make(); await t.api.scrubAud(true); assert.strictEqual(t.gl.aid, 1, '不准動全域 aid');
    t.loadFile('b.mp4'); await t.api.scrubAud(false);
    assert.strictEqual(t.gl.aid, 1); assert(!('aid' in t.loc)); assert.strictEqual(await t.mpv('get_property', 'aid'), 1, '換檔後要有聲音');
    assert(!t.log.some(x => x[1] === 'set_property' && x[2] === 'aid'), '不准寫全域 aid'); console.log('ok 🟡5 換檔有聲音'); }
  console.log('scrubmute test done');
})().catch(e => { console.error('FAIL', e.message); process.exit(1); });
