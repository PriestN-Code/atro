// win87：Windows 監視器 vo 改 gpu-next（decisions 2026-11-18「Windows 驗收 0.5.86」）。這台是 Mac，Windows 部分用程式閱讀＋這支單元測試把關。
// node tests/test_win_vo.js
//   1. main.js mpvWinArgs：第一次 --vo=gpu-next,gpu（mpv 自己退回 gpu）、第二次（整個起不來）--vo=gpu；d3d11va 硬解、--wid、IPC 管道照舊；不強制 gpu-api／gpu-context
//   2. main.js mpvFxOk：Mac 一律載 kgrot.glsl（行為不變）；Windows 只有 current-vo＝gpu-next 才載
//   3. monitor.js flipTab：gpu-next 的 kg_fx／kg_fy 表（Mac 與 Windows 實測 90°→[-1,1]、180°→[-1,-1]、270°→[1,-1]）；其他 vo＝[1,1]
//   4. kgrot.glsl 的 //!PARAM 數 >16（--vo=gpu 的上限）＝為什麼 Windows 不能留在 gpu
const fs = require('fs'), path = require('path'), assert = require('assert');
const D = path.join(__dirname, '..', 'desktop');
const grab = (src, name) => { const i = src.indexOf('function ' + name + '('); assert(i >= 0, name); let d = 0, j = src.indexOf('{', i); for (; j < src.length; j++) { if (src[j] === '{') d++; else if (src[j] === '}' && --d === 0) break; } return src.slice(i, j + 1); };
const main = fs.readFileSync(path.join(D, 'main.js'), 'utf8'), mon = fs.readFileSync(path.join(D, 'reel', 'monitor.js'), 'utf8');
const voLine = /const MPV_WIN_VO = (\[[^\]]*\]);/.exec(main); assert(voLine, 'MPV_WIN_VO');
const MPV_WIN_VO = JSON.parse(voLine[1].replace(/'/g, '"'));
const mpvWinArgs = new Function(grab(main, 'mpvWinArgs') + '\nreturn mpvWinArgs;')();
const mpvFxOk = new Function(grab(main, 'mpvFxOk') + '\nreturn mpvFxOk;')();
const mpvBgFor = new Function(grab(main, 'mpvBgFor') + '\nreturn mpvBgFor;')();
const flipTab = new Function(grab(mon, 'flipTab') + '\nreturn flipTab;')();
let pass = 0; const ok = (c, m) => { assert(c, m); pass++; console.log('PASS ' + m); };

ok(MPV_WIN_VO.length === 2 && MPV_WIN_VO[0] === 'gpu-next,gpu' && MPV_WIN_VO[1] === 'gpu', 'vo 順序：gpu-next,gpu → gpu');
const common = ['--idle=yes', '--no-config'];
const a0 = mpvWinArgs(common, 1234, '\\\\.\\pipe\\editdesk-mpv-1-1', MPV_WIN_VO[0]);
ok(a0.includes('--vo=gpu-next,gpu') && !a0.includes('--vo=gpu'), '第一次啟動 --vo=gpu-next,gpu');
ok(a0.includes('--wid=1234') && a0.includes('--hwdec=d3d11va') && a0.includes('--input-ipc-server=\\\\.\\pipe\\editdesk-mpv-1-1'), '--wid／d3d11va 硬解／IPC 管道照舊');
ok(a0[0] === '--idle=yes' && a0[1] === '--no-config' && common.length === 2, '共用參數在前、不改到 common');
ok(!a0.some(x => /^--gpu-(api|context)=/.test(x)), '不強制 gpu-api／gpu-context（auto：Windows 第一個就是 d3d11）');
const a1 = mpvWinArgs(common, 1234, 'p2', MPV_WIN_VO[1]);
ok(a1.includes('--vo=gpu') && !a1.some(x => /gpu-next/.test(x)), '重開一次 --vo=gpu');
ok(a0.filter(x => /^--vo=/.test(x)).length === 1, '只有一個 --vo');

// win1129e：透明處補黑——0.41 起 --background 是選項值（要 color＋background-color）；舊版是顏色值；認不出版本＝不加
ok(mpvBgFor('mpv v0.41.0-1386-g2137d21b2 Copyright').join() === '--background=color,--background-color=#000000', 'mpv 0.41（含 git 版）：--background=color＋--background-color=#000000');
ok(mpvBgFor('mpv 0.39.0 Copyright').join() === '--background=#000000' && mpvBgFor('mpv v0.40.1').join() === '--background=#000000', 'mpv ≤0.40：--background=#000000（顏色值，不能給 color）');
ok(mpvBgFor('mpv v1.0.0').length === 2 && mpvBgFor('').length === 0 && mpvBgFor('garbage').length === 0, '大版本 1.x 走新式；認不出版本＝不加（維持現狀）');
ok(!a0.some(x => /^--background/.test(x)), 'mpvWinArgs 本身不帶背景參數（由呼叫端 common.concat(mpvWinBg())）');

ok(mpvFxOk(true, '') && mpvFxOk(true, 'gpu') && mpvFxOk(true, 'gpu-next'), 'Mac：kgrot.glsl 一律載（行為不變）');
ok(mpvFxOk(false, 'gpu-next'), 'Windows gpu-next：載 kgrot.glsl');
ok(!mpvFxOk(false, 'gpu') && !mpvFxOk(false, '') && !mpvFxOk(false, 'direct3d'), 'Windows 不是 gpu-next（或讀不到）：不載');

const eq = (a, b) => a[0] === b[0] && a[1] === b[1];
ok(eq(flipTab('gpu-next', 0), [1, 1]) && eq(flipTab('gpu-next', 90), [-1, 1]) && eq(flipTab('gpu-next', 180), [-1, -1]) && eq(flipTab('gpu-next', 270), [1, -1]), 'gpu-next 表：0／90／180／270');
ok(eq(flipTab('gpu-next', -90), [1, -1]) && eq(flipTab('gpu-next', 450), [-1, 1]) && eq(flipTab('gpu-next', '90'), [-1, 1]), '角度正規化（-90＝270、450＝90、字串）');
ok([0, 90, 180, 270].every(r => eq(flipTab('gpu', r), [1, 1])) && eq(flipTab(null, 90), [1, 1]), '其他 vo＝[1,1]');
ok(/return flipTab\(M\.vo, r\)/.test(mon) && !/MAC[^\n]*flipTab/.test(mon), 'shFlip 只依 current-vo 查表（不分平台）');

const np = (fs.readFileSync(path.join(D, 'reel', 'kgrot.glsl'), 'utf8').match(/^\/\/!PARAM /mg) || []).length;
ok(np > 16, 'kgrot.glsl 有 ' + np + ' 個 //!PARAM（> gpu 的上限 16）');
ok(!/'--vo=gpu'/.test(main), 'main.js 不再寫死 --vo=gpu');
console.log('全部通過 %d 項', pass);
