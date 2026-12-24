// fx2 #17＋刪除（2026-11-18）：使用者字體 加入／刪除／復原 的單元測試（不開 Electron）。
// 從 desktop/main.js 抽出 fontMeta／fontsUser*／fontAddFiles／fontDel／fontUndel，用暫存 HOME 跑；字體檔用 runtime/fonts 裡的一套（沒有就略過）。
// 用法：node tests/test_font_user.js   （全過印 OK，失敗 exit 1）
'use strict';
const fs = require('fs'), path = require('path'), os = require('os'), assert = require('assert');
const ROOT = path.join(__dirname, '..');
const src = fs.readFileSync(path.join(ROOT, 'desktop', 'main.js'), 'utf8');
function grab(name) { const i = src.search(new RegExp('\\n(async )?function ' + name + '\\(')); assert(i >= 0, '找不到 ' + name); const j = src.indexOf('\n}\n', i); return src.slice(i, j + 3); }
const HOME = fs.mkdtempSync(path.join(os.tmpdir(), 'kacha_fontuser_'));
let font = null; try { const d = path.join(ROOT, 'runtime', 'fonts'); for (const sub of fs.readdirSync(d)) { const f = (fs.readdirSync(path.join(d, sub)).find(x => /\.(ttf|otf)$/i.test(x))); if (f) { font = path.join(d, sub, f); break; } } } catch (e) {}
if (!font) { console.log('SKIP：runtime/fonts 沒有字體檔'); process.exit(0); }
process.env.EDITDESK_TEST_FONT_ADD = font;   // fontDel 走直接刪（不丟系統垃圾桶）
const log = () => {}, shell = { trashItem: async () => { throw new Error('測試不該用系統垃圾桶'); } };
const code = ['fontsUserDir', 'fontsUser', 'fontMeta', 'fontAddFiles', 'fontsUserWrite', 'fontDel', 'fontUndel'].map(grab).join('\n');
const api = new Function('fs', 'path', 'HOME', 'log', 'shell', 'process', 'LOCUI', code + '\nreturn { fontsUserDir, fontsUser, fontMeta, fontAddFiles, fontDel, fontUndel };')(fs, path, HOME, log, shell, process, { t: k => k });
(async () => {
  try {
    const meta = api.fontMeta(fs.readFileSync(font)); assert(meta && meta.family && meta.asr > 0.8, 'fontMeta 讀不到 family／asr');
    assert.strictEqual(api.fontMeta(Buffer.from('not a font at all, nope')), null, '非字體檔要回 null');
    const bad = path.join(HOME, 'bad.ttf'); fs.writeFileSync(bad, 'xxxx');
    const r = api.fontAddFiles([font, bad]); assert(r.ok && r.added.length === 1 && r.bad.length === 1, '加入：1 套成功、1 個壞檔');
    const e = r.added[0]; assert(/^user-[a-z0-9-]{1,35}$/.test(e.id), 'id 格式（要合 reel_data.clean_style 的 [a-z0-9-]{0,40}）：' + e.id);
    assert(fs.existsSync(path.join(api.fontsUserDir(), e.file)), '字體檔有複製進 fonts_user');
    assert.strictEqual(api.fontsUser().length, 1); assert(api.fontsUser()[0].user, '清單項目帶 user:true');
    const r2 = api.fontAddFiles([font]); assert(r2.ok && api.fontsUser().length === 1, '同一套再加一次＝覆蓋，不重複');
    assert.strictEqual((await api.fontDel('noto-sans-tc')).ok, false, '不能刪內建字體');
    const d = await api.fontDel(e.id); assert(d.ok && d.entry && d.entry.id === e.id, '刪除回傳原本的項目');
    assert.strictEqual(api.fontsUser().length, 0, '刪除後清單沒有'); assert(!fs.existsSync(path.join(api.fontsUserDir(), e.id)), '刪除後資料夾不在');
    assert(fs.existsSync(path.join(api.fontsUserDir(), '_undo', e.id)), '留了復原用備份');
    const u = api.fontUndel(d.entry); assert(u.ok, '復原成功'); assert.strictEqual(api.fontsUser().length, 1, '復原後清單回來');
    assert(fs.existsSync(path.join(api.fontsUserDir(), e.file)), '復原後檔案回來');
    assert.strictEqual(api.fontUndel(d.entry).ok, false, '備份用掉了，不能再復原一次');
    const json = JSON.parse(fs.readFileSync(path.join(api.fontsUserDir(), 'fonts.json'), 'utf8')); assert(json.fonts.every(x => !('user' in x)), 'fonts.json 不存 user 欄位');
    console.log('OK test_font_user（' + meta.family + '）');
  } catch (x) { console.error('FAIL', x.message); process.exitCode = 1; }
  finally { fs.rmSync(HOME, { recursive: true, force: true }); }
})();
