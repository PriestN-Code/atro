/* vofollow_host.js —— 主程序端：管「跟著我講」辨識子程序的生命週期（B2 原型）。
   語音元件（vf1：隨 App 打包，Resources/voice_follow；開發＝<分區>/runtime/voice_follow，取得腳本 desktop/scripts/fetch_voice_follow.sh）＝資料夾：
     node_modules/sherpa-onnx-node（含平台套件）＋ 模型資料夾（見 vofollow_sidecar.js 的 MODELS）。找的順序＝App 內附 → <HOME>/voice_follow（使用者可自換更大模型）→ 環境變數 EDITDESK_VOICE_FOLLOW_DIR；
     每個候選要同時有 sherpa-onnx-node 與至少一個模型才算（內附壞了會往下找）。都沒有＝status.installed:false，前端用顯眼提示並退回固定速度。
   指令（main.js 的 app 通道 vo_follow）：{op:'status'}／{op:'start', model?}／{op:'pcm', d}／{op:'stop'}／{op:'log', d}（除錯紀錄，見 saveLog）；辨識文字用 send('vo_follow:hyp', text, ms) 推給前端。 */
'use strict';
const fs = require('fs'), path = require('path'), cp = require('child_process');
function create(o) {   // o：{ logDir?:除錯紀錄資料夾, dirs:[候選資料夾], send:(ch,...a)=>void, nodeBin?:執行檔（測試用 node；App 內預設 process.execPath）, log? }
  let child = null, ready = false, waiters = [], pending = 0;
  const log = o.log || (() => {});
  const modelsIn = d => { try { return fs.readdirSync(d).filter(n => fs.existsSync(path.join(d, n, 'tokens.txt'))); } catch (e) { return []; } };
  const okDir = d => { try { return !!d && fs.statSync(path.join(d, 'node_modules', 'sherpa-onnx-node')).isDirectory() && modelsIn(d).length > 0; } catch (e) { return false; } };
  const dir = () => (o.dirs || []).concat([process.env.EDITDESK_VOICE_FOLLOW_DIR]).find(okDir) || '';
  const extra = () => (o.extraModels ? o.extraModels() : []).filter(m => { try { return fs.existsSync(path.join(m, 'tokens.txt')); } catch (e) { return false; } });   /* asrlang：元件資料夾以外的模型資料夾（App 下載的中英模型） */
  const status = () => { const d = dir(), models = d ? modelsIn(d).concat(extra().map(m => path.basename(m)).filter(n => !modelsIn(d).includes(n))) : []; return { ok: true, installed: !!d, dir: d || (o.dirs && o.dirs[0]) || '', models, running: !!child, ready }; };
  function stop() { const c = child; child = null; ready = false; pending = 0; for (const w of waiters.splice(0)) w({ ok: false, error: 'stopped' }); if (c) { try { c.send({ cmd: 'stop' }); } catch (e) {} setTimeout(() => { try { c.kill(); } catch (e) {} }, 300); } return { ok: true }; }
  function start(a) {
    return new Promise(res => {
      const s = status(); if (!s.installed) return res({ ok: false, error: 'not-installed', dir: s.dir });
      const want = a && a.model; if (want && !s.models.includes(want)) return res({ ok: false, error: 'no-model', model: want });   /* 指定的模型沒有就明講，不偷換成別的語言 */
      if (child) stop();
      let c; try { c = cp.fork(path.join(__dirname, 'vofollow_sidecar.js'), [], { execPath: o.nodeBin || process.execPath, env: Object.assign({}, process.env, { ELECTRON_RUN_AS_NODE: '1' }), silent: true, windowsHide: true, serialization: 'advanced' }); } catch (e) { return res({ ok: false, error: 'spawn:' + (e && e.message || e) }); }
      child = c; ready = false; let done = false; const fin = r => { if (done) return; done = true; clearTimeout(tm); res(r); }; waiters.push(fin);
      const tm = setTimeout(() => { fin({ ok: false, error: 'timeout' }); if (child === c) stop(); }, 20000);
      c.on('message', m => { if (child !== c || !m) return; if (m.ev === 'ready') { ready = true; fin({ ok: true, loadMs: m.loadMs, model: m.model }); } else if (m.ev === 'err') { fin({ ok: false, error: m.msg }); if (child === c) stop(); } else if (m.ev === 'ack') pending = Math.max(0, pending - 1); else if (m.ev === 'hyp') o.send('vo_follow:hyp', m.text, m.ms); });
      c.on('exit', () => { if (child === c) { const was = ready; child = null; ready = false; fin({ ok: false, error: 'exit' }); if (was) o.send('vo_follow:dead'); } });
      c.on('error', e => { log('vofollow child error', String(e)); fin({ ok: false, error: 'spawn:' + e.message }); });
      if (c.stderr) c.stderr.on('data', b => log('vofollow', String(b).slice(0, 200)));
      c.send({ cmd: 'init', dir: s.dir, model: want, modelDir: want && !modelsIn(s.dir).includes(want) ? extra().find(m => path.basename(m) === want) : '' });
    });
  }
  function pcm(a) {   // 前端每 ~100 ms 送一塊 16 kHz Int16；子程序塞車（積壓 >30 塊＝3 秒）就丟棄，寧可少辨識也不要延遲越積越多
    if (!child || !ready || !a || !a.d) return { ok: false };
    if (pending > 30) return { ok: true, dropped: true };
    try { child.send({ cmd: 'pcm', d: a.d instanceof Int16Array ? a.d : new Int16Array(a.d.buffer ? a.d.buffer : a.d) }); pending++; } catch (e) { return { ok: false }; } return { ok: true };
  }
  function saveLog(a) {   /* vf2 第四輪：除錯紀錄。前端在每次錄音結束時把這一段的「辨識文字＋跟稿狀態」（最多最近 3000 筆）交來，寫到 <logs>/vofollow_last.json（上一份改名 vofollow_prev.json）。只留在本機，回報問題時附這個檔就能重現 */
    if (!o.logDir || !a || !a.d) return { ok: false }; try { const f = path.join(o.logDir, 'vofollow_last.json'); fs.mkdirSync(o.logDir, { recursive: true }); try { fs.renameSync(f, path.join(o.logDir, 'vofollow_prev.json')); } catch (e) {} fs.writeFileSync(f + '.tmp', JSON.stringify(a.d)); fs.renameSync(f + '.tmp', f); return { ok: true, file: f }; } catch (e) { return { ok: false, error: String(e && e.message || e) }; } }
  async function run(a) { a = a || {}; if (a.op === 'log') return saveLog(a); if (a.op === 'status') return status(); if (a.op === 'start') return start(a); if (a.op === 'pcm') return pcm(a); if (a.op === 'stop') return stop(); return { ok: false, error: 'op' }; }
  return { run, status, stop };
}
module.exports = { create };
