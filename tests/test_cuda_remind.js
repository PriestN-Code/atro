'use strict';
/* 沒用到 GPU 的提醒觸發條件與自我檢測文字（desktop/setup_env.js）。執行：node tests/test_cuda_remind.js */
const assert = require('assert'), fs = require('fs'), path = require('path');
const S = require('../desktop/setup_env'), R = require('../desktop/repair');
const d = { device: 'cpu', reason: 'no_cublas', nvidia: true, gpu: 'NVIDIA GeForce RTX 4060 Ti', driver: '596.21', min_driver: '551.61', cublas: '', source: '', error: '' };
const P = (x, o) => S.cudaRemind(Object.assign({}, d, x), o);
assert.deepStrictEqual(P({}), { show: true, dl: true });
assert.deepStrictEqual(P({}, { off: true }), { show: false, dl: true });
assert.deepStrictEqual(P({}, { installed: true }), { show: true, dl: false });
assert.deepStrictEqual(P({ reason: 'load_failed' }), { show: true, dl: true });
assert.deepStrictEqual(P({ reason: 'driver_old', driver: '536.00' }), { show: true, dl: false });
for (const x of [{ device: 'cuda', reason: '' }, { nvidia: false, reason: 'no_nvidia' }, { device: 'mlx' }]) assert.strictEqual(P(x).show, false);
assert.strictEqual(S.cudaRemind(null).show, false);

for (const lang of ['zh-TW', 'en', 'ja']) {
  const L = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'locales', lang + '.json'), 'utf8'));
  const t = (k, p) => { assert.ok(L[k], lang + ' 缺 ' + k); return L[k].replace(/\{(\w+)\}/g, (m, n) => p && p[n] != null ? p[n] : m); };
  for (const reason of ['no_nvidia', 'driver_old', 'no_cublas', 'load_failed']) for (const source of ['dll_dir', 'download', 'pip', 'toolkit', 'path']) {
    const s = S.asrGpuText(Object.assign({}, d, { reason, source, cublas: 'C:\\x\\cublas64_12.dll', error: 'boom' }), t);
    assert.ok(s.includes('RTX 4060 Ti') && s.includes('596.21') && s.includes('boom') && s.includes('reason=' + reason) && !/\{\w+\}/.test(s), s);
  }
  assert.ok(S.asrGpuText({ device: 'mlx' }, t).includes('MLX'));
  assert.ok(S.asrGpuText(null, t).split('\n').length === 2);
  assert.ok(S.asrGpuText(Object.assign({}, d, { nvidia: false, reason: 'no_nvidia' }), t, 'AMD Radeon').includes('AMD Radeon'));
  for (const k of ['tasks.cuda.name', 'tasks.cuda.download', 'tasks.cuda.ask', 'tasks.cuda.off', 'cudaask.q', 'cudaask.copied', 'asr.task.cudaFailed']) assert.ok(L[k], lang + ' 缺 ' + k);
}
assert.ok(R.buildDiag({ asrgpu: 'ASRGPU-LINE' }).includes('ASRGPU-LINE'));
console.log('test_cuda_remind OK');
