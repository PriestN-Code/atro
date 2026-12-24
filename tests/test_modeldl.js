/* desktop/modeldl.js（C4-3 下載任務）測試：Node 假伺服器（Range）＋真的 core/model_dl.py，不連外網、小檔。
   node tests/test_modeldl.js        Python：環境變數 PY（預設 Mac＝~/venvs/editdesk/bin/python，Windows＝PATH 的 python）*/
'use strict';
const http = require('http'), fs = require('fs'), os = require('os'), path = require('path'), crypto = require('crypto');
const M = require('../desktop/modeldl');
const ROOT = path.join(__dirname, '..'), PY = process.env.PY || (process.platform === 'win32' ? 'python' : path.join(os.homedir(), 'venvs', 'editdesk', 'bin', 'python'));   /* C4-8：Windows 預設用 PATH 的 python */
let fails = 0; const ok = (c, m) => { if (!c) { fails++; console.log('FAIL ' + m); } else console.log('ok   ' + m); };
const BODY = crypto.randomBytes(400000), SHA = crypto.createHash('sha256').update(BODY).digest('hex');
const log = []; let mode = 'ok';
const srv = http.createServer((q, r) => {
  const rng = q.headers.range; log.push({ url: q.url, rng });
  if (mode === '404') { r.writeHead(404, { 'Content-Length': 0 }); return r.end(); }
  let start = 0; if (rng) start = parseInt(rng.split('=')[1], 10);
  if (start >= BODY.length) { r.writeHead(416, { 'Content-Length': 0 }); return r.end(); }
  const data = BODY.subarray(start); r.writeHead(rng ? 206 : 200, Object.assign({ 'Content-Length': data.length }, rng ? { 'Content-Range': 'bytes ' + start + '-' + (BODY.length - 1) + '/' + BODY.length } : {}));
  if (mode === 'slow') { let i = 0; const t = setInterval(() => { if (i >= data.length) { clearInterval(t); return r.end(); } r.write(data.subarray(i, i + 20000)); i += 20000; }, 120); r.on('close', () => clearInterval(t)); } else r.end(data);
});
(async () => {
  await new Promise(r => srv.listen(0, '127.0.0.1', r)); const port = srv.address().port, tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'mdl-'));
  const manifest = path.join(tmp, 'm.json'), root = path.join(tmp, 'root');
  fs.writeFileSync(manifest, JSON.stringify({ models: { t1: { kind: 'x', label_key: 'model.x', license: 'MIT', min_mem_gb: 0, files: [{ name: 'a.bin', size: BODY.length, sha256: SHA, urls: ['http://127.0.0.1:' + port + '/a'] }] } } }));
  const env = { EDITDESK_MODELS_MANIFEST: manifest, EDITDESK_MODELS_DIR: root };
  const mk = (extra) => { const ups = []; const j = new M.Job(Object.assign({ python: PY, script: path.join(ROOT, 'core', 'model_dl.py'), mid: 't1', env, dir: path.join(root, 't1'), total: BODY.length, onUpdate: s => ups.push(s) }, extra)); return { j, ups }; };
  // 1. 慢速下載 → 暫停（留 .part）→ 〔繼續〕帶 Range 續完
  mode = 'slow'; let a = mk(); const pa = a.j.start(); await new Promise(r => setTimeout(r, 900)); a.j.stop(false); const ra = await pa;
  ok(ra.state === 'paused', '暫停：state=paused（' + ra.state + '）'); const part = path.join(root, 't1', 'a.bin.part');
  ok(fs.existsSync(part) && fs.statSync(part).size > 0 && fs.statSync(part).size < BODY.length, '暫停後留著 .part（' + (fs.existsSync(part) && fs.statSync(part).size) + ' bytes）');
  ok(a.ups.some(s => s.state === 'running' && s.pct > 0 && s.speed > 0), '有百分比與速度的更新');
  const n0 = log.length; await new Promise(r => setTimeout(r, 600)); ok(log.length === n0, '暫停後沒有人自動續');
  mode = 'ok'; const b = mk(); const rb = await b.j.start();
  ok(rb.state === 'done' && rb.pct === 100, '繼續：done'); ok(log[log.length - 1].rng && /^bytes=\d+-$/.test(log[log.length - 1].rng) && !/^bytes=0-/.test(log[log.length - 1].rng), '繼續帶 Range 從斷點（' + log[log.length - 1].rng + '）');
  ok(Buffer.compare(fs.readFileSync(path.join(root, 't1', 'a.bin')), BODY) === 0 && !fs.existsSync(part), '檔案內容對、.part 已改名');
  ok(b.ups.every((s, i, arr) => i === 0 || s.pct == null || arr[i - 1].pct == null || s.pct >= arr[i - 1].pct), '百分比不倒退');
  const m = JSON.parse(fs.readFileSync(manifest, 'utf8')).models.t1; ok(M.haveModel('t1', m, root, tmp) === true, 'haveModel：備齊');
  // 2. 取消（remove）→ .part 被刪
  fs.rmSync(path.join(root, 't1', 'a.bin')); mode = 'slow'; const c = mk(); const pc = c.j.start(); await new Promise(r => setTimeout(r, 800)); c.j.stop(true); await pc;
  ok(!fs.existsSync(part), '取消：.part 被刪'); ok(M.haveModel('t1', m, root, tmp) === false, 'haveModel：沒有');
  // 3. 404 → error 與白話
  mode = '404'; const d = mk(); const rd = await d.j.start(); ok(rd.state === 'error' && rd.code === 'http', '404：error／http（' + rd.code + '）');
  ok(/連不到/.test(M.errText({ code: 'http', detail: 'x' }, { http: '連不到下載站（{detail}）', other: '{detail}' })), 'errText 換白話');
  ok(M.errText({ code: 'disk_full', need_more: 3.1 * (1 << 30) }, { disk_full: '還差 {need} GB' }) === '還差 3.1 GB', 'errText 磁碟不足 GB');
  ok(M.errText({ code: 'zzz', detail: 'd' }, {}) === 'd', 'errText 缺鍵退回 detail');
  // 4. 找不到 python → spawn 錯誤變 error（不丟例外）
  const e = mk({ python: '/nonexistent/python' }); const re = await e.j.start(); ok(re.state === 'error', '找不到 python：error（' + re.code + '）');
  // 5. Hugging Face 快取也算已安裝（逐字稿模型 hf_cache）；匯入包走 Job（sub import）
  { const hf = path.join(tmp, 'hf', 'models--org--name', 'snapshots', 'abc'); fs.mkdirSync(hf, { recursive: true }); fs.writeFileSync(path.join(hf, 'w.bin'), 'abcd');
    const mm = { hf_cache: 'org/name', files: [{ name: 'w.bin', size: 4 }] }; ok(M.haveModel('x', mm, path.join(tmp, 'none'), tmp, { HF_HUB_CACHE: path.join(tmp, 'hf') }) === true, 'haveModel：Hugging Face 快取'); ok(M.haveModel('x', { hf_cache: 'org/name', files: [{ name: 'w.bin', size: 5 }] }, path.join(tmp, 'none'), tmp, { HF_HUB_CACHE: path.join(tmp, 'hf') }) === false, 'haveModel：大小不對不算'); }
  { const pack = path.join(tmp, 'pack'); fs.mkdirSync(path.join(pack, 't1'), { recursive: true }); fs.writeFileSync(path.join(pack, 't1', 'a.bin'), BODY); fs.writeFileSync(path.join(pack, 'atro-models.json'), JSON.stringify({ models: { t1: { files: [{ name: 'a.bin' }] }, nope: { files: [{ name: 'x' }] } } }));
    fs.rmSync(path.join(root, 't1'), { recursive: true, force: true }); ok(M.packTotal(pack, JSON.parse(fs.readFileSync(manifest, 'utf8')).models) === BODY.length, 'packTotal 只算清單有的檔');
    const ups = []; const j = new M.Job({ python: PY, script: path.join(ROOT, 'core', 'model_dl.py'), mid: 'import', sub: 'import', subArgs: [pack], anyId: true, env, total: BODY.length, onUpdate: s => ups.push(s) }); const rj = await j.start();
    ok(rj.state === 'done' && j.result && j.result.imported.length === 1 && j.result.skipped.length === 1, '匯入 Job：done、結果行（imported 1、skipped 1）'); ok(Buffer.compare(fs.readFileSync(path.join(root, 't1', 'a.bin')), BODY) === 0, '匯入的檔內容對');
    const j2 = new M.Job({ python: PY, script: path.join(ROOT, 'core', 'model_dl.py'), mid: 'import', sub: 'import', subArgs: [path.join(tmp, 'nope')], anyId: true, env, onUpdate: () => {} }); const r2 = await j2.start(); ok(r2.state === 'error' && r2.code === 'bad_pack', '壞包：error／bad_pack（' + r2.code + '）'); }
  srv.close(); fs.rmSync(tmp, { recursive: true, force: true }); console.log(fails ? fails + ' 項失敗' : 'PASS test_modeldl'); process.exit(fails ? 1 : 0);
})();
