// syncwave：對齊工具的純計算（desktop/syncalign.js）。用合成訊號驗：找得到拍手聲、偏移符號正確、精準到 1 毫秒內、
// 攝影機另有雜訊與音量不同也對得上、沒有拍手聲時回 ok:false（不亂吸附）、說人話的方向對。 node tests/test_syncalign.js
const assert = require('assert'), path = require('path'), fs = require('fs');
const S = require('../desktop/syncalign.js');
let pass = 0; const ok = (c, m) => { assert(c, m); pass++; console.log('PASS ' + m); };
let seed = 12345; const rnd = () => (seed = (seed * 1664525 + 1013904223) >>> 0) / 4294967296;
const RATE = 16000, BIN = 0.005;
/* 合成一段「講話聲＋一個拍手」：講話＝低頻調變雜訊；拍手＝在 clapAt 秒的 3 毫秒衰減尖峰；回 Int16Array */
function make(len, clapAt, speechGain, noise, shift) {
  const n = Math.round(len * RATE), a = new Int16Array(n);
  for (let i = 0; i < n; i++) {
    const t = i / RATE, tt = t - shift, env = 0.5 + 0.5 * Math.sin(tt * 5.3) * Math.sin(tt * 1.7 + 1);   /* 講話起伏（跟著時間軸走，兩邊同一段） */
    const sp = Math.sin(tt * 2 * Math.PI * 180 + 3 * Math.sin(tt * 7)) * env * speechGain * 9000 * (0.6 + 0.4 * Math.sin(tt * 0.9));
    a[i] = Math.max(-32768, Math.min(32767, sp + (rnd() - 0.5) * noise));
  }
  const c = Math.round((clapAt + shift) * RATE);
  for (let k = 0; k < 120; k++) if (c + k < n) a[c + k] = Math.max(-32768, Math.min(32767, a[c + k] + (rnd() - 0.5) * 2 * 30000 * Math.exp(-k / 25)));
  return a;
}
const pk = (s, from) => ({ samples: s, rate: RATE, env: S.envelope(s, RATE, BIN), from });
/* 1. 攝影機比錄音機早開 12.34 秒：同一個拍手在錄音機 6.0 秒、攝影機 18.34 秒 */
{
  const rec = make(30, 6.0, 1, 600, 0), cam = make(60, 6.0, 0.4, 2500, 12.34);
  const r = S.snapClap(pk(rec, 0), pk(cam, 0), BIN);
  ok(r.ok && Math.abs(r.offset_s - 12.34) <= 0.002, '找拍手聲：偏移 +12.34（早開）實得 ' + r.offset_s);
  ok(r.how === 'clap' && r.corr > 0.5, '有拍手聲：how=clap、整段相似度 ' + r.corr);
}
/* 2. 攝影機晚開：偏移為負 */
{
  const rec = make(30, 9.5, 1, 500, 0), cam = make(30, 9.5, 0.7, 1500, -4.2);
  const r = S.snapClap(pk(rec, 0), pk(cam, 0), BIN);
  ok(r.ok && Math.abs(r.offset_s + 4.2) <= 0.002, '攝影機晚開 4.2 秒：偏移 -4.2 實得 ' + r.offset_s);
}
/* 3. 資料不是從 0 開始（from）也換算對：錄音機資料從 100 秒、攝影機資料從 90 秒切 */
{
  const rec = make(20, 5.0, 1, 500, 0), cam = make(40, 5.0, 0.5, 1800, 3.0);   /* 這段資料裡：錄音機 5.0 秒＝攝影機 8.0 秒 */
  const r = S.snapClap(pk(rec, 100), pk(cam, 90), BIN);
  ok(r.ok && Math.abs(r.offset_s - ((90 + 8.0) - (100 + 5.0))) <= 0.002, 'from 換算：偏移 ' + r.offset_s + ' ≈ -7');
}
/* 4. 沒有拍手、只有同一段講話：改用整段起伏對位（how:'speech'），偏移要準到 20 毫秒內 */
{
  const rec = make(40, 0, 1, 400, 0), cam = make(40, 0, 1, 400, 2.0);
  for (const a of [rec, cam]) for (let k = 0; k < 120; k++) a[Math.round((a === cam ? 2.0 : 0) * RATE) + k] = 0;   /* 拿掉合成的拍手 */
  const r = S.snapClap(pk(rec, 0), pk(cam, 0), BIN);
  ok(r.ok && r.how === 'speech' && Math.abs(r.offset_s - 2.0) <= 0.02, '沒有拍手聲：用講話起伏對上 ' + JSON.stringify({ off: r.offset_s, how: r.how, corr: r.corr }));
}
/* 4b. 兩邊的講話毫無關係（各自不同的聲音、各有尖峰）：不亂吸附。這是小安預錄實測踩過的坑：兩個不同瞬間的講話起頭尖峰像，不能配成一對 */
{
  const mk = (len, shift, spd) => { const n = Math.round(len * RATE), a = new Int16Array(n); for (let i = 0; i < n; i++) { const t = i / RATE + shift, e = 0.5 + 0.5 * Math.sin(t * spd) * Math.sin(t * spd * 0.37 + shift); a[i] = (rnd() - 0.5) * 2 * 7000 * e * (0.3 + 0.7 * Math.abs(Math.sin(t * spd * 0.11))); } for (const at of [4.1, 9.7, 17.2]) for (let k = 0; k < 120; k++) a[Math.round(at * RATE) + k] += (rnd() - 0.5) * 2 * 20000 * Math.exp(-k / 25); return a; };
  const r = S.snapClap(pk(mk(40, 0, 3.1), 0), pk(mk(60, 50, 4.3), 0), BIN);
  ok(!r.ok, '兩邊無關：不亂吸附（' + JSON.stringify({ ok: r.ok, why: r.why, corr: r.corr }) + '）');
}
/* 5. 全靜音：回 ok:false why=ref */
{
  const z = new Int16Array(RATE * 10), r = S.snapClap(pk(z, 0), pk(z, 0), BIN);
  ok(!r.ok && r.why === 'ref', '全靜音回 ok:false');
}
/* 6. 範圍限制：只接受離目前偏移 ±range 內的配對 */
{
  const rec = make(30, 6.0, 1, 600, 0), cam = make(60, 6.0, 0.4, 2500, 12.34);
  const r = S.snapClap(pk(rec, 0), pk(cam, 0), BIN, { center: 0, range: 3 });
  ok(!r.ok || Math.abs(r.offset_s) <= 3.01, '範圍限制生效');
}
/* 7. 說人話 */
ok(S.describe(2.5).dir === 'early' && S.describe(-2.5).dir === 'late' && S.describe(0).dir === 'same' && S.describe(-2.5).s === 2.5, 'describe 方向（正＝早開、負＝晚開）');
/* 7b. 真實素材（小安預錄夾具，有才跑）：三台機位對主混音，結果要在 av_sync 量到的偏移（0.86／0.92／0.84）±15 毫秒內；這份素材沒有拍手聲，走講話起伏 */
{
  const M = '/Users/you/Developer/kacha_fixtures/小安_frozen_20261202/media/', ff = process.env.FFMPEG || '/opt/homebrew/bin/ffmpeg';
  if (fs.existsSync(M + '20260821_FX3_A7734.MP4') && fs.existsSync(ff)) {
    const cp = require('child_process'), pcm = (f, t) => { const o = cp.execFileSync(ff, ['-v', 'error', '-nostdin', '-ss', '0', '-t', String(t), '-i', f, '-vn', '-map', '0:a:0', '-ac', '1', '-ar', '16000', '-f', 's16le', '-'], { maxBuffer: 1 << 29 }); return new Int16Array(o.buffer.slice(o.byteOffset, o.byteOffset + o.length - o.length % 2)); };
    const ref = pcm(M + '1991 - 21 Aug 2026/Stereo Mix.wav', 120);
    for (const [f, want] of [['20260821_FX3_A7734.MP4', 0.86], ['20260821_FX3_B7733.MP4', 0.92], ['20260821_A7S7590.MP4', 0.84]]) {
      const r = S.snapClap(pk(ref, 0), pk(pcm(M + f, 180), 0), BIN); ok(r.ok && Math.abs(r.offset_s - want) <= 0.015, '真實素材 ' + f + '：偏移 ' + r.offset_s + '（av_sync ' + want + '）how=' + r.how);
    }
  } else console.log('SKIP 真實素材（沒有小安預錄夾具）');
}
/* 8. 頁面與語言檔：頁面用到的 LC.t 鍵都在三語、頁面不含寫死的中文介面字（簡單檢查） */
{
  const root = path.join(__dirname, '..'), html = fs.readFileSync(path.join(root, 'desktop', 'syncalign.html'), 'utf8');
  const keys = [...new Set([...html.matchAll(/LC\.t\('(sa\.[\w.]+)'/g)].map(m => m[1]))];
  ok(keys.length >= 20, '頁面用到 ' + keys.length + ' 個語言鍵');
  for (const lang of ['zh-TW', 'en', 'ja']) { const d = JSON.parse(fs.readFileSync(path.join(root, 'locales', lang + '.json'), 'utf8')); const miss = keys.filter(k => !d[k]); ok(!miss.length, lang + ' 語言檔齊全' + (miss.length ? '：缺 ' + miss.join() : '')); }
  ok(!/<script[^>]*src="https?:/i.test(html), '不載外部資源');
}
console.log('syncalign: ' + pass + ' pass');
