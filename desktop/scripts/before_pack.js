/* RC0 前置：electron-builder 的 beforePack hook（electron-builder.yml 頂層 beforePack；allinone 兩檔 extends 自動繼承）。
   打包前自動跑 stage_alg（編譯 atro-alg＋查版號＋查指令清單＋放進 runtime/alg），不用再手動先跑；任何一項不過就丟錯、整個打包中止。
   - darwin：desktop/scripts/stage_alg.sh；win32：desktop/scripts/stage_alg.ps1（在 Windows 機用 MSVC 編）。
   - 從 Mac 打 Windows（跨平台）：ps1 跑不了，只檢查 runtime/alg/atro-alg.exe 在不在，不在就中止。
   - 臉部模型（runtime/models 不進 git，各台自己放）缺任何一個就中止：切機位 content 引擎要用，曾漏帶 blaze_face_short_range.tflite（Windows 安裝版切機位失敗「缺模型檔」）。
   - ATRO_SKIP_STAGE_ALG=1：略過編譯，只檢查 runtime/alg 已有對應檔（想沿用現成執行檔時用；預設不略過）。 */
const path = require('path');
const fs = require('fs');
const { spawnSync } = require('child_process');

exports.default = async function beforePack(context) {
  const plat = context.electronPlatformName;      /* 'darwin' | 'win32' | 'linux' */
  if (plat !== 'darwin' && plat !== 'win32') return;
  const root = path.resolve(__dirname, '..', '..');
  const lost = ['face_detection_yunet.onnx', 'mediapipe/blaze_face_short_range.tflite', 'mediapipe/face_landmarker.task', 'mediapipe/pose_landmarker_lite.task']
    .filter(f => !fs.existsSync(path.join(root, 'runtime', 'models', f)));
  if (lost.length) throw new Error('缺臉部模型：' + lost.map(f => 'runtime/models/' + f).join('、') + '（來源與 sha256 見 runtime/models/mediapipe/SOURCES.md、core/models.json），打包中止');
  const out = path.join(root, 'runtime', 'alg', plat === 'win32' ? 'atro-alg.exe' : 'atro-alg');
  const skip = process.env.ATRO_SKIP_STAGE_ALG === '1';
  const native = (plat === 'darwin' && process.platform === 'darwin') || (plat === 'win32' && process.platform === 'win32');
  if (native && !skip) {
    console.log('[beforePack] stage_alg：編譯並放進 runtime/alg（' + plat + '）');
    const r = plat === 'darwin'
      ? spawnSync('bash', [path.join(__dirname, 'stage_alg.sh')], { stdio: 'inherit' })
      : spawnSync('powershell', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', path.join(__dirname, 'stage_alg.ps1')], { stdio: 'inherit' });
    if (r.status !== 0) throw new Error('stage_alg 失敗（rc=' + r.status + '），打包中止；不會帶舊 atro-alg 出貨');
  } else {
    console.log('[beforePack] stage_alg 略過（' + (skip ? 'ATRO_SKIP_STAGE_ALG=1' : '跨平台打包，無法在此編譯') + '），只檢查現成檔');
  }
  if (!fs.existsSync(out)) throw new Error('缺 ' + path.relative(root, out) + '：請先在 ' + (plat === 'win32' ? 'Windows' : 'Mac') + ' 機跑 stage_alg');
  /* pubfix1：atro-alg 專屬條款要在執行檔旁（Resources/alg/LICENSE-atro-alg）。略過編譯／跨平台時 stage_alg 沒跑，這裡補放；內容要跟 overlay 來源一致 */
  /* pubpack：公開樹裡沒有 tools/public_export，但 overlay 會把 LICENSE-atro-alg 放在樹根目錄；兩處都找，找到第一個有內容的 */
  const lic = [path.join(root, 'tools', 'public_export', 'overlay', 'root', 'LICENSE-atro-alg'), path.join(root, 'LICENSE-atro-alg')]
    .find(f => fs.existsSync(f) && fs.statSync(f).size > 0);
  const licOut = path.join(path.dirname(out), 'LICENSE-atro-alg');
  if (!lic) throw new Error('缺 LICENSE-atro-alg（atro-alg 條款；私有樹在 tools/public_export/overlay/root/，公開樹在根目錄），打包中止');
  if (!fs.existsSync(licOut) || !fs.readFileSync(licOut).equals(fs.readFileSync(lic))) fs.copyFileSync(lic, licOut);
  console.log('[beforePack] LICENSE-atro-alg 已放在 ' + path.relative(root, licOut));
};
