/* vofollow_sidecar.js —— 「跟著我講」的串流辨識子程序（B2 原型）。由 vofollow_host.js 用 ELECTRON_RUN_AS_NODE／node 啟動；辨識在這個程序跑，不佔主程序與介面執行緒。
   訊息（process.send／on('message')）：
     → {cmd:'init', dir, model, modelDir?}   modelDir＝模型資料夾不在元件資料夾裡時（App 下載的中英模型）；dir＝語音元件資料夾（內含 node_modules/sherpa-onnx-node 與模型資料夾）
     ← {ev:'ready', loadMs} ／ {ev:'err', msg}
     → {cmd:'pcm', d:Int16Array（16 kHz 單聲道）}      ← {ev:'hyp', text, ms}（文字有變才送；ms＝這一塊解碼耗時）＋每塊一個 {ev:'ack'}（主程序用來算積壓）
     → {cmd:'stop'}  結束 */
'use strict';
const fs = require('fs'), path = require('path');
const send = m => { try { process.send && process.send(m); } catch (e) {} };
let rec = null, st = null, last = '', loaded = '', base = '', quiet = 0;   /* base＝已封存的前面各段文字；quiet＝目前連續安靜秒數 */
const QUIET_PEAK = 0.02, QUIET_RESET_S = 2.0;   /* 安靜＝這一塊最大振幅 <0.02（約 -34 dBFS，同 Clio）；連續 ≥2.0 秒才重置辨識串流（12/02：1.2 秒在 16 次重講有 2 次變差，2.0 秒與不重置逐字相同） */
const MODELS = {   /* 模型資料夾名 → 設定（sherpa-onnx 串流）；small-ctc＝預設（21 MB、CPU 約 5%），x160＝中英雙語（133 MB；英文專案與中文「高準確」） */
  'sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01': d => ({ zipformer2Ctc: { model: path.join(d, 'model.int8.onnx') } }),
  'sherpa-onnx-x-asr-160ms-streaming-zipformer-transducer-zh-en-punct-int8-2026-06-05': d => ({ numThreads: 1,   /* vopad：只餵音檔量，1 執行緒約 15%（一核）、2 執行緒約 53%（執行緒空轉），解碼時間與文字相同；App 錄影中 1 執行緒約 29%、2 執行緒約 70% */ transducer: { encoder: path.join(d, 'encoder.int8.onnx'), decoder: path.join(d, 'decoder.onnx'), joiner: path.join(d, 'joiner.int8.onnx') }, modelingUnit: 'cjkchar+bpe', bpeVocab: path.join(d, 'bpe.model') }),
};
function init(dir, model, modelDir) {
  if (rec) { st = rec.createStream(); last = ''; base = ''; quiet = 0; return send({ ev: 'ready', loadMs: 0, model: loaded }); }   /* 已載入：只換新串流、不重載模型（每重建一次 recognizer 約漏 60 MB，sherpa-onnx-node 沒有釋放介面） */
  const t0 = Date.now();
  let sp; try { sp = require(path.join(dir, 'node_modules', 'sherpa-onnx-node')); } catch (e) { return send({ ev: 'err', msg: 'no-sherpa:' + (e && e.message || e) }); }
  const name = model && MODELS[model] ? model : Object.keys(MODELS).find(k => fs.existsSync(path.join(dir, k)));
  if (!name) return send({ ev: 'err', msg: 'no-model' });
  const md = modelDir || path.join(dir, name);
  try {
    rec = new sp.OnlineRecognizer({ featConfig: { sampleRate: 16000, featureDim: 80 }, modelConfig: Object.assign({ tokens: path.join(md, 'tokens.txt'), numThreads: 2, provider: 'cpu', debug: 0 }, MODELS[name](md)), decodingMethod: 'greedy_search', enableEndpoint: 0 });
    st = rec.createStream();
  } catch (e) { return send({ ev: 'err', msg: 'load:' + (e && e.message || e) }); }
  loaded = name; send({ ev: 'ready', loadMs: Date.now() - t0, model: name });
}
process.on('message', m => {
  if (!m) return;
  if (m.cmd === 'init') init(String(m.dir || ''), m.model, m.modelDir ? String(m.modelDir) : '');
  else if (m.cmd === 'pcm' && rec) {
    const d = m.d, f = new Float32Array(d.length); for (let i = 0; i < d.length; i++) f[i] = d[i] / 32768;
    let pk = 0; for (let i = 0; i < f.length; i++) { const v = f[i] < 0 ? -f[i] : f[i]; if (v > pk) pk = v; } quiet = pk < QUIET_PEAK ? quiet + d.length / 16000 : 0;
    const a = process.hrtime.bigint(); st.acceptWaveform({ sampleRate: 16000, samples: f }); while (rec.isReady(st)) rec.decode(st);
    const cur = rec.getResult(st).text || '', tx = base + (base && cur && /[A-Za-z0-9]$/.test(base) && /^[A-Za-z0-9]/.test(cur) ? ' ' : '') + cur;   /* 回報整串＝已封存＋目前串流 */
    if (tx !== last) { last = tx; send({ ev: 'hyp', text: tx, ms: Number(process.hrtime.bigint() - a) / 1e6 }); }
    /* vonext4：安靜 ≥1.2 秒且目前串流有字 → 封存進 base、recognizer.reset(st)（不重建串流／不重載模型）。sherpa-onnx-node 沒有釋放介面，串流越長 getResult 越慢（30 分鐘 5.4×）；reset 後全程平。last＝base+cur 不變，所以不多送訊息、前端看到的整串文字只增不縮 */
    if (quiet >= QUIET_RESET_S && cur) { base = tx; rec.reset(st); quiet = 0; }
    send({ ev: 'ack' });
  } else if (m.cmd === 'stop') process.exit(0);
});
process.on('disconnect', () => process.exit(0));
