/* M4：問題回報不可帶出逐字稿文字：node tests/test_bug_no_transcript.js
   鎖三件事：python 進度行不印文字、main.js 的 bugNoTranscript 會切掉舊紀錄的文字、它接在 bugRunTail 與 bugMaskAll（所有送出）上。flowProg 仍認得進度行。 */
const assert = require('assert'), fs = require('fs'), path = require('path');
const R = path.join(__dirname, '..'), main = fs.readFileSync(path.join(R, 'desktop/main.js'), 'utf8'), py = fs.readFileSync(path.join(R, 'core/talk_transcribe_mix.py'), 'utf8');
const m = main.match(/function bugNoTranscript\(s\) \{[^\n]*\}(?=   \/\*)/); assert.ok(m, '找不到 bugNoTranscript');
const f = new Function(m[0] + '; return bugNoTranscript;')();
const SECRET = '今天我們來聊客戶的機密預算';
const out = f('辨識 3／9 段（到 120 秒）：' + SECRET + '\r\n  辨識 4／9 段（到 160 秒）:' + SECRET + '\n其他行：保留 ' + SECRET);
assert.ok(!/客戶的機密預算/.test(out.split('其他行')[0]), out); assert.ok(out.includes('辨識 3／9 段（到 120 秒）') && out.includes('辨識 4／9 段（到 160 秒）') && out.includes('其他行：保留'));
assert.strictEqual(f(null), ''); console.log('ok  舊紀錄的逐字稿文字被切掉，段號／秒數與其他行保留');
const prints = py.split('\n').filter(l => /print\('辨識 %d／%d 段/.test(l)); assert.strictEqual(prints.length, 2);
for (const l of prints) assert.ok(!/texts\[-1\]|%s/.test(l.split('# M4')[0]), l); console.log('ok  talk_transcribe_mix 兩處進度行不再印文字');
assert.ok(/bugMask\(bugNoTranscript\(L\.join/.test(main) && /AR\.mask\(bugNoTranscript\(s\)/.test(main)); console.log('ok  bugRunTail 與 bugMaskAll 都過濾');
const re = /辨識 (\d+)[／\/](\d+) 段/; assert.ok(re.test('辨識 4／6 段（到 709 秒）') && main.includes('辨識 (\\d+)[／\\/](\\d+) 段')); console.log('ok  flowProg 進度解析不受影響');
const pv = fs.readFileSync([path.join(R, 'docs/PRIVACY.md'), path.join(R, 'tools/public_export/overlay/root/docs/PRIVACY.md')].find(x => fs.existsSync(x)), 'utf8'); assert.ok(/不會上傳/.test(pv) && /不含逐字稿/.test(pv)); console.log('ok  PRIVACY.md 聲明與行為一致');
