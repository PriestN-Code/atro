/* asrrt.js —— winasr79（2026-12-25）：Windows 語音辨識元件（faster-whisper／CTranslate2／PyAV，選配 NVIDIA cuBLAS）不隨安裝檔附，第一次做逐字稿才問、才下載。
   這裡只放純函式（不碰 Electron；tests/test_asrrt.js 測）；main.js 接線。下載、續傳、雜湊、離線包都走 core/model_dl.py（清單 core/models.json 的 asr-runtime-win、asr-cublas-win）。 */
'use strict';
const path = require('path'), fs = require('fs');
const RT = 'asr-runtime-win', CB = 'asr-cublas-win', PKGS = ['faster_whisper', 'ctranslate2', 'av'];
const W = path.win32, ex0 = p => { try { return fs.existsSync(p); } catch (e) { return false; } };
const total = m => ((m && m.files) || []).reduce((a, f) => a + (f.size || 0), 0);
const mb = b => String(Math.max(1, Math.round(b / 1048576)));
/* 元件解開後的 site 資料夾（給 Python 加進搜尋路徑；core/asr.use_runtime 同一套） */
function sites(mf, root) { return [RT, CB].filter(k => mf[k]).map(k => path.join(root, mf[k].dir || k, 'site')); }
/* 這台能不能做語音辨識（不開 Python）。o：{ win, bundle, python（whisper.python 完整路徑）, pyExtra（使用者資料夾 pylib）, mf, root, exists? }
   不是 Windows 全包版、或使用者自己指定別的 Python＝照舊當作有；內附 Python、舊版精靈裝在 pylib 的、這版下載的，三處任一處三個套件都在＝有（已裝過的電腦不重抓） */
function ready(o) {
  if (!o.win || !o.bundle) return true;
  const ex = o.exists || ex0, py = String(o.python || ''), same = (a, b) => W.normalize(a).toLowerCase().startsWith(W.normalize(b).toLowerCase());
  if (py && !same(py, o.bundle)) return true;
  const dirs = [W.join(o.bundle, 'python', 'Lib', 'site-packages'), o.pyExtra ? W.join(o.pyExtra, 'Lib', 'site-packages') : '', ...sites(o.mf || {}, o.root || '')].filter(Boolean);
  return dirs.some(d => PKGS.every(p => ex(path.join(d, p))));
}
/* 這次「開始跑」（svc run 的參數）會不會用到語音辨識。mode＝專案模式、steps＝run_state 的步驟紀錄（逐字稿做完了＝群組會略過它，不問）。auto_stale 等背景重算不問（真的用到時 core/asr 會講清楚） */
function needs(a, mode, steps) {
  a = a || {}; const act = String(a.action || 'start'), st = String(a.step || ''), done = k => { const s = ((steps || {})[k] || {}).state; return s === 'done' || s === 'skipped'; };
  if (/reel|短/.test(String(mode || ''))) return act === 'only' ? st === 'speech' : act === 'group' ? st === 'analyze' : act === 'start' || act === 'from' && ['windows', 'select', 'speech'].includes(st);
  if (act === 'only') return st === 'transcript';
  if (act === 'queue') return (a.items || []).some(x => x === 'transcript' || x === 'analyze') && !done('transcript');
  if (act === 'group') return ['analyze', 'full', 'sub'].includes(st) && !done('transcript');
  if (act === 'from') return ['setup', 'sync', 'cam_check', 'transcript'].includes(st);
  return act === 'start' && !done('transcript');
}
/* 要不要一起裝顯示卡加速：看得到 NVIDIA、驅動夠新、只差 cuBLAS（系統已有 CUDA Toolkit 12.x、或下載過 CUDA 加速＝不用再抓） */
function wantGpu(diag) { return !!(diag && diag.nvidia && diag.reason === 'no_cublas'); }
/* 確認框內容。o：{ mf, diag, cpuMin（1 小時素材 CPU 約幾分鐘）, modelGb（辨識模型還要下載幾 GB，0＝有了） }；t＝語言檔查字。回 cardAsk 的 spec，keys＝每顆按鈕的代碼 */
function askSpec(o, t) {
  const gpu = wantGpu(o.diag), a = total(o.mf[RT]), b = total(o.mf[CB]), list = [{ icon: 'layers', text: t('asr.rt.what') }, { icon: 'folder', text: t('asr.rt.from') }];
  if (gpu) list.push({ icon: 'spec', text: t('asr.rt.gpu', { name: o.diag.gpu || 'NVIDIA', mb: mb(b) }) });
  else if (o.diag && o.diag.device === 'cuda') list.push({ icon: 'spec', text: t('asr.rt.gpuHave', { name: o.diag.gpu || 'NVIDIA' }) });
  else list.push({ icon: 'spec', text: t(o.diag && o.diag.nvidia ? 'asr.rt.cpuNv' : 'asr.rt.cpu', { m: o.cpuMin || '?' }) });
  if (o.modelGb) list.push({ icon: 'empty', text: t('asr.rt.model', { gb: o.modelGb }), dim: true });
  const btn = [{ k: 'now', label: t('asr.rt.agree', { mb: mb(a + (gpu ? b : 0)) }), primary: true }, { k: 'later', label: t('model.ask.later'), cancel: true }];
  if (gpu) btn.push({ k: 'cpu', label: t('asr.rt.cpuOnly', { mb: mb(a) }) });
  btn.push({ k: 'import', label: t('model.ask.import') }, { k: 'terms', label: t('asr.rt.terms') });
  return { spec: { title: t('asr.rt.title'), lead: t('asr.rt.lead'), help: t('asr.rt.help'), helpTip: t('family.hand.helpTip'), list, note: t('asr.rt.note'), buttons: btn.map(({ k, ...x }) => x) }, keys: btn.map(x => x.k), gpu };
}
/* 檢查用的 Python 參數：把元件的 site 接在搜尋路徑最後面再 import（內附的、舊版裝過的優先） */
function probeArgs(dirs, full) {
  return ['-c', 'import sys,os;sys.path+=[d for d in sys.argv[1:] if os.path.isdir(d)];' + (full ? 'import faster_whisper,ctranslate2;print("faster-whisper",faster_whisper.__version__,"CUDA",ctranslate2.get_cuda_device_count())' : 'import faster_whisper;print("faster-whisper",faster_whisper.__version__)'), ...(dirs || [])];
}
module.exports = { RT, CB, PKGS, sites, ready, needs, wantGpu, askSpec, probeArgs, total, mb };
