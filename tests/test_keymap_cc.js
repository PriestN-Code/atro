// CapCut 鍵位（cc）：衝突 0、CapCut 慣例對應、跟 pr／fcp 一樣每個動作都有鍵、「我的」可以 cc 為底
const path = require('path'), assert = require('assert'); const K = require(path.join(__dirname, '..', 'desktop', 'keymap.js'));
let n = 0; const ok = (c, m) => { assert(c, m); n++; };
ok(K.BASES.includes('cc') && K.NAME.cc === 'CapCut' && K.KEYMAPS.cc, 'cc 已登錄');
for (const p of ['darwin', 'win32']) ok(!K.keyConflicts('cc', p, [], K.KEYMAPS).some(c => c.level === '衝突'), 'cc 衝突 ' + p);
const want = { 'mod+b': 'split', b: 'toolRazor', a: 'toolSel', 'shift+z': 'zoomFit', 'mod+=': 'zoomIn', 'mod+-': 'zoomOut', q: 'cutHead', w: 'cutTail', n: 'magnet', i: 'markIn', o: 'markOut', space: 'play', 'mod+shift+z': 'redo', 'mod+e': 'handoff', 'mod+s': 'save' };
for (const [k, a] of Object.entries(want)) ok(K.actionOf('cc', k) === a, k + ' → ' + a);
ok(K.actionOf('cc', 'mod+shift+v', 'reel') === 'pasteAttrs' && K.actionOf('cc', 'alt+j', 'reel') === 'kfPrev' && K.actionOf('cc', 'alt+l', 'reel') === 'kfNext', '短片：貼上屬性／關鍵影格');
ok(K.actionOf('cc', '[', 'reel') === 'prevClip' && K.actionOf('cc', ']', 'reel') === 'nextClip', '[ ] 上下一段（CapCut 也是選左右剪輯）');
for (const a of Object.keys(K.INFO)) { const dup = (K.KEYMAPS.pr[a] || []).length > 0; ok(!dup || (K.KEYMAPS.cc[a] || []).length > 0, 'cc 缺鍵：' + a); }
K.setCustom({ base: 'cc', over: { split: ['mod+k'] } });
ok(K.KEYMAPS.custom.split[0] === 'mod+k' && K.KEYMAPS.custom.zoomFit[0] === 'shift+z' && K.getCustom().base === 'cc', '「我的」以 cc 為底');
ok(K.setCustom({ base: 'zz', over: {} }) === false || !K.KEYMAPS.custom, '不認得的底稿被拒');
console.log('keymap_cc：' + n + ' 項全部通過');
