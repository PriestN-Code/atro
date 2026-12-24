/* macfloor（2026-12-08）：electron-builder 的 afterPack hook（electron-builder.yml 頂層 afterPack；allinone 兩檔 extends 自動繼承）。
   Mac 才做，簽章之前：
   ① Info.plist 的 LSMinimumSystemVersion 寫成 desktop/package.json 的 macosFloor（單一來源；yml 不再寫死）。
   ② 閘門：掃整個 .app 的每個 Mach-O（Electron、koffi、bundle 的 ffmpeg／dylib／Python 套件、mon_vsync、llama、alg…），
      任何一個最低系統版本（minos）高於地板 → 丟錯、整個打包中止，並列出是哪些檔（例：Homebrew 換了 26 版瓶子、pip 又挑到 macosx_26 wheel）。
   ATRO_SKIP_FLOOR_GATE=1：只寫 Info.plist、不擋（只給開發中想先看 dmg 的人用；正式打包不要設）。 */
const path = require('path');
const fs = require('fs');
const F = require('./macos_floor');

exports.default = async function afterPack(context) {
  if (context.electronPlatformName !== 'darwin') return;
  const floor = F.floorValue(path.join(__dirname, '..', 'package.json'));
  const apps = fs.readdirSync(context.appOutDir).filter(n => n.endsWith('.app'));   /* .app 檔名＝mac.executableName（Atro.app），直接找 */
  if (apps.length !== 1) throw new Error('afterPack：' + context.appOutDir + ' 裡找不到唯一的 .app（' + apps.join(', ') + '）');
  const app = path.join(context.appOutDir, apps[0]);
  const plist = path.join(app, 'Contents', 'Info.plist');
  const got = F.setPlistMin(plist, floor);
  if (got !== floor) throw new Error('Info.plist LSMinimumSystemVersion 寫入失敗（' + got + '）');
  console.log('[afterPack] Info.plist LSMinimumSystemVersion = ' + floor);
  const r = F.gate(app, floor);
  console.log('[afterPack] ' + F.gateText(r).split('\n')[0]);
  if (!r.ok) {
    console.error(F.gateText(r));
    if (process.env.ATRO_SKIP_FLOOR_GATE === '1') { console.warn('[afterPack] ATRO_SKIP_FLOOR_GATE=1：不擋（這個 dmg 不能出貨）'); return; }
    throw new Error('macOS 地板閘門失敗：' + r.over.length + ' 個檔案的最低系統版本高於 ' + floor + '，打包中止（清單見上）');
  }
};
