/* vf2「跟著我講」測試台（2026-11-28）：可重現地量「捲動位置誤差／跳行時速度連續性／回捲誤判／符號處延遲」。
   兩段：
     node tests/vofollow_bench.js --synth [情境,…]  （不給＝全部重做；給了＝只重做那幾個、其餘沿用）用 macOS say（Meijia）逐小句合成 → 接成整段 → 餵「同一支」vofollow_sidecar.js（sherpa-onnx small-ctc）→ 把辨識時間軸寫進
                                               tests/fixtures/vofollow_bench.json（只在 Mac＋有語音元件時跑；元件＝EDITDESK_VOICE_FOLLOW_DIR 或 <分區>/runtime/voice_follow）
     node tests/vofollow_bench.js --wav <情境> <輸出.wav>   把某個情境的整段合成音存成 wav（16 kHz 單聲道；實機／Electron 測試餵音用）
     node tests/vofollow_bench.js --restate [--impl 檔]   作者 11/30 實錄重講（App 紀錄＋音軌重辨識兩份）：開口到退回確認、捲過頭、到位
     node tests/vofollow_bench.js --restate2 [--impl 檔]  vf4：作者 11/30 09:11／09:12 兩段實錄（App 紀錄＋兩段音軌重辨識，重講 16 次）：每次重講的確認、捲過頭、到位
     node tests/vofollow_bench.js --replay <logs/vofollow_last.json> [--impl 檔]   重播 App 的除錯紀錄（實機那一次的辨識文字、開口／安靜、手動改位置、版面），對照當時與現在的走向
     node tests/vofollow_bench.js --noise [--impl 檔] [--only 情境,…] [--seeds N]   在辨識文字注入 10／20／30% 錯字，統計誤跳（同名詞多次出現的稿＝recipe）
     node tests/vofollow_bench.js [--impl 檔] [--json] [--only 情境]
                                               讀夾具、用 reel/vofollow.js（或 --impl 指定的舊版）重播（60 次／秒 tick），印各情境指標
   真值：每個小句（標點之間）單獨合成、去頭尾靜音，所以每小句的起訖時間是準的；小句內用「顯示字數」均分（含符號的小句有 ±0.2 秒誤差）。
   版面模型（把字位置換成像素，量捲動用）：每行 GEOM.cols 個全形字、行高 GEOM.line px、段落（一句一段）下方 GEOM.gap px —— 對應 reel.css .vo-prompt p。
   tests/test_vofollow.js 會 require 本檔的 evaluate() 做回歸門檻。 */
'use strict';
const fs = require('fs'), path = require('path'), cp = require('child_process'), os = require('os'), crypto = require('crypto');
const FIX = process.env.VOFOLLOW_FIX || path.join(__dirname, 'fixtures', 'vofollow_bench.json');
const GEOM = { cols: 14, line: 40, pad: 2, gap: 4 };
const SCRIPTS = {
  P: ['各位好，今天要跟大家分享武嶺騎乘的準備心得。', '首先是補給。', '每小時至少要補充六十克的碳水化合物，水也要喝夠。', '再來是配速，前半段千萬不要衝，把心率壓在第二區間。',
    '到了清境農場以後，海拔開始快速上升，呼吸會變得比較急促。', '這時候要記得多喝水。', '也要適度地調整踩踏的節奏，不要跟別人比速度。', '過了大禹嶺就剩下最後十公里，是整段路最陡的地方。',
    '很累，但是很值得。', '最後衝線的時候，記得停下來拍張照片留念。', '回程下坡要注意保暖，風很大，手指很容易凍僵。', '謝謝大家，我們下次再見。'],
  S: ['2026 年 9 月 7 日，我們從埔里出發，目標是海拔 3,275 公尺的武嶺。', '全程 54.6 公里、總爬升約 2,800 公尺，平均坡度 5.2%。', '我的 FTP 是 250 瓦，體重 68 公斤（也就是 3.7 W/kg）。',
    '補給：每小時 60～90 克碳水＋500 毫升的水，成本大概 $120。', '「不要衝！」教練說了 3 次——前 20 公里心率不能超過 150。', '氣溫從 28°C 降到 8°C，溫差 20 度，風速 30 km/h。',
    '最後 1/3 最陡，最大坡度 12%，時速只剩 6～8 公里。', '完成時間 4:35:20，比去年快了 15 分鐘，進步 5.5%！'],
  /* 食譜：同一個名詞（雞腿）每句都出現、句型相近——作者 11/28 實測「講到雞腿會跳回前面」 */
  R: ['今天要做的是香煎雞腿排，材料很簡單。', '首先把雞腿洗乾淨，用紙巾擦乾。', '在雞腿的皮上劃幾刀，這樣比較容易入味。', '接著用鹽和黑胡椒把雞腿醃十五分鐘。', '鍋子不用放油，把雞腿皮朝下放進去。', '用中小火慢慢煎，把雞腿的油逼出來。',
    '等到皮變得金黃酥脆，再把雞腿翻面。', '蓋上鍋蓋，把雞腿燜五分鐘。', '最後把雞腿拿出來，靜置三分鐘再切。', '切好的雞腿排擺盤，淋上鍋裡的醬汁。', '這樣香煎雞腿排就完成了。'],
  /* 食譜 2：句型幾乎一樣、只差幾個字（更容易跳錯） */
  R2: ['先把雞腿放進鍋裡，煎三分鐘。', '再把雞腿翻面，煎三分鐘。', '接著把雞腿放進烤箱，烤十分鐘。', '把雞腿拿出來，放涼三分鐘。', '把醬汁倒進鍋裡，煮三分鐘。', '再把雞腿放進鍋裡，沾滿醬汁。', '最後把雞腿拿出來，切成小塊。', '把雞腿排在盤子上，淋上醬汁。', '再把青菜放進鍋裡，炒三分鐘。', '把青菜拿出來，排在雞腿旁邊。'],
  /* 清單式食譜（作者 11/28 第四輪：往回念「醬油 兩到三大匙」回不去、螢幕一直往下捲）：每行很短、都是「X：N～M 大匙」，數字是軟字 */
  L: ['蘿蔔燒雞是一道鹹香下飯的家常菜，白蘿蔔吸飽醬汁的鮮甜，雞肉軟嫩不柴。', '食材準備（約 3～4 人份）', '• 去骨雞腿肉：300～400g（切塊）', '• 白蘿蔔：1 條（約 500g，去皮切滾刀塊）', '• 薑片：4～5 片', '• 蔥段：少許', '• 食用油：1～2 大匙', '調味料：',
    '• 醬油：2～3 大匙', '• 米酒：1～2 大匙', '• 糖或味醂：1 大匙', '• 水：約 200～250ml', '詳細做法', '1. 備料：白蘿蔔去皮切塊；雞腿肉切適口大小；薑切片。', '2. 煎香雞肉：鍋中放少許油，中火熱鍋後放入雞肉，煎至表面微金黃後先盛出備用。',
    '3. 爆香蘿蔔：利用鍋中餘油放入薑片爆香，接著放入白蘿蔔塊翻炒約 1～2 分鐘。', '4. 調味悶煮：將雞肉倒回鍋中，加入醬油、米酒、糖與水，大火煮滾後轉小火。'],
};
const ADLIB = '欸對了，說到這個，我上禮拜去買了一台新的咖啡機，結果發現根本不會用，研究了老半天才煮出第一杯。';
/* 小句：依標點切，回傳 [{a, b}]（句內字元起訖，含尾端標點） */
const CL = /[，、：；。！？;!?]+[」）)]?|——/g;   /* 半形逗號、冒號不切（3,275、4:35:20 是一個數字） */
function clauses(s) { const out = []; let a = 0, m; CL.lastIndex = 0; while ((m = CL.exec(s))) { const b = m.index + m[0].length; if (s.slice(a, m.index).trim()) { out.push({ a, b }); a = b; } } if (s.slice(a).trim()) out.push({ a, b: s.length }); else if (out.length) out[out.length - 1].b = s.length; return out; }
/* 情境 → 發聲清單 [{say, rate, ref:{s,a,b}|null, gap}]；sent(i, 改寫表) 產生一句的小句 */
function buildScenario(name) {
  const U = [], key = name === 'punct' ? 'S' : /^list/.test(name) ? 'L' : /^recipe2/.test(name) ? 'R2' : /^recipe/.test(name) ? 'R' : 'P', L = SCRIPTS[key];
  const sent = (i, o) => { o = o || {}; const cs = clauses(L[i]); cs.forEach((c, k) => { if (o.from != null && k < o.from) return; if (o.to != null && k > o.to) return; const txt = L[i].slice(c.a, c.b); U.push({ say: o.re && o.re[k] != null ? o.re[k] : txt, rate: o.rate || 200, voice: o.voice, ref: { s: i, a: c.a, b: c.b }, gap: k === cs.length - 1 || k === o.to ? (o.gap != null ? o.gap : 0.6) : 0.25 }); }); };
  const part = (i, from, o) => { o = o || {}; const a = L[i].indexOf(from); U.push({ say: L[i].slice(a), rate: o.rate || 200, ref: { s: i, a, b: L[i].length }, gap: o.gap != null ? o.gap : 0.6 }); };   /* 追加 4：從句子中間（不是句首／小句首）開口 */
  const all = (a, b, o) => { for (let i = a; i <= b; i++) sent(i, typeof o === 'function' ? o(i) : o); };
  if (name === 'read') all(0, 11, i => (i === 4 ? { gap: 1.8 } : null));
  else if (name === 'punct') all(0, 7);
  else if (name === 'pace') { all(0, 5, { rate: 165 }); all(6, 11, { rate: 255 }); }
  else if (name === 'omit') all(0, 11, i => ({ 2: { re: { 0: '每小時要補充六十克的碳水化合物，' } }, 3: { re: { 1: '前半段不要衝，' } }, 6: { re: { 0: '也要調整踩踏的節奏，' } }, 9: { re: { 1: '記得拍張照片留念。' } }, 10: { re: { 0: '回程要注意保暖，' } } }[i]));
  else if (name === 'add') all(0, 11, i => ({ 1: { re: { 0: '那首先呢就是補給這件事。' } }, 3: { re: { 0: '然後再來是那個配速，', 2: '其實就是把心率壓在第二區間。' } }, 5: { re: { 0: '這時候真的要記得多喝水喔。' } }, 7: { re: { 1: '而且是我覺得整段路最陡的地方。' } }, 10: { re: { 1: '因為山上風很大，' } } }[i]));
  else if (name === 'para') all(0, 11, i => ({ 2: { re: { 0: '一個小時起碼要吃六十克的碳水，', 1: '水一定要喝夠。' } }, 3: { re: { 1: '前面一半絕對不可以衝太快，', 2: '心率要控制在第二區。' } }, 6: { re: { 0: '踩踏的節奏要自己調整一下，' } }, 9: { re: { 0: '最後到終點的時候，' } } }[i]));
  else if (name === 'wrong') all(0, 11, i => ({ 0: { re: { 1: '今天要跟大家分享五嶺騎車的準備心得。' } }, 2: { re: { 0: '每小時至少要補充六十克的炭水化合物，' } }, 4: { re: { 0: '到了清靜農莊以後，' } }, 7: { re: { 0: '過了大雨嶺就剩下最後七公里，' } }, 10: { re: { 2: '手指很容易動僵。' } } }[i]));
  else if (name === 'skip') { all(0, 2); all(5, 11); }                                   /* 跳過句 3、4（約 55 字） */
  else if (name === 'skip1') { all(0, 3); all(5, 8); all(10, 11); }                   /* vf5 跳行：念到下一段（跳過句 4、句 9 各一段，約 25、20 字） */
  else if (name === 'restate') { all(0, 3); sent(4, { to: 0, re: { 0: '到了清境農場以後，海拔開' }, gap: 0.5 }); all(4, 6); sent(7, { to: 0, re: { 0: '過了大雨嶺就' }, gap: 0.7 }); all(7, 8); sent(9, { to: 1, gap: 0.6 }); all(9, 11); }   /* vf5 重講：念到一半停住、從句首重講（句 4、句 7 前面念錯、句 9 念完兩小句再重講） */
  else if (name === 'skipfar') { all(0, 1); all(7, 11); }                                 /* 跳過句 2～6（約 110 字，超出一般視窗） */
  else if (name === 'adlib') { all(0, 3); U.push({ say: ADLIB, rate: 200, ref: null, gap: 0.6 }); all(4, 11); }
  else if (name === 'back') { all(0, 5); all(4, 7); sent(8, { to: 0, gap: 0.5 }); sent(7, { from: 1 }); all(8, 11); }   /* 念完句 5 回上一行（句 4）重念；念到句 8 第一小句又回句 7 後半重念 */
  else if (name === 'midre') { all(0, 3); sent(4, { to: 1 }); part(4, '快速上升', { gap: 0.5 }); all(5, 6); sent(7, { to: 0 }); part(7, '最後十公里'); all(8, 8); sent(9, { to: 0 }); part(9, '停下來拍張'); all(10, 11); }   /* 追加 4：從句中重講三次（上一小句中段） */
  else if (name === 'midskip') { all(0, 3); part(4, '快速上升'); all(5, 6); part(7, '最後十公里'); all(8, 8); part(10, '要注意保暖'); all(11, 11); }   /* 追加 4：往下跳到句子中間三次 */
  else if (name === 'endhome') { all(0, 11); all(0, 2); }                                 /* vofar：念完最後一行，跳回開頭重講 */
  else if (name === 'parahome') { all(0, 10); all(4, 7); }                               /* vofar：中段（句 10）跳回段首（句 4，往回 6 句，超出近處範圍）重講 */
  else if (name === 'recipehome') { all(0, 10); all(0, 3); }                             /* vofar：同名詞稿跳回開頭 */
  else if (name === 'recipe2home') { all(0, 9); all(0, 3); }                             /* vofar：句型幾乎一樣的稿跳回開頭（第一句跟第六句只差一個字） */
  else if (name === 'recipe') all(0, 10);
  else if (name === 'recipe2') all(0, 9);
  else if (name === 'recipe2v') all(0, 9, i => ({ voice: VOICES[i % VOICES.length], rate: 235 }));   /* 換別的聲音、講快一點：辨識錯得比較像真人 */
  else if (name === 'recipev') all(0, 10, i => ({ voice: VOICES[i % VOICES.length], rate: 235 }));
  else if (name === 'recipex') all(0, 10, i => ({ 2: { re: { 0: '然後在雞腿皮上面劃個幾刀，' } }, 4: { re: { 1: '直接把雞腿皮朝下放下去。' } }, 5: { re: { 1: '把那個雞腿的油給逼出來。' } }, 7: { re: { 1: '讓雞腿燜個五分鐘。' } }, 8: { re: { 0: '最後雞腿拿出來，' } } }[i]));   /* 同名詞稿＋口語改說法（更容易對不上、去別處找） */
  else if (name === 'backpara') { all(0, 6); all(3, 11); }                                 /* 念完句 6 回到句 3 重念（往回一整段，約 75 字） */
  else if (name === 'backmid') { all(0, 6); sent(4, { from: 1 }); all(5, 11); }           /* 念完句 6 回到句 4 的第二小句（不是句首）重念 */
  else if (/^list/.test(name)) {   /* 清單稿：照人會念的方式念（數字用口語念法、括號照念） */
    const SAY = { 1: ['食材準備，', '約三到四人份。'], 2: ['去骨雞腿肉，', '三百到四百克，切塊。'], 3: ['白蘿蔔，', '一條，', '約五百克，', '去皮切滾刀塊。'], 4: ['薑片，', '四到五片。'], 5: ['蔥段，', '少許。'], 6: ['食用油，', '一到兩大匙。'], 7: ['調味料。'], 8: ['醬油，', '兩到三大匙。'], 9: ['米酒，', '一到兩大匙。'], 10: ['糖或味醂，', '一大匙。'], 11: ['水，', '約兩百到兩百五十毫升。'], 12: ['詳細做法。'],
      13: ['一，備料，', '白蘿蔔去皮切塊，', '雞腿肉切適口大小，', '薑切片。'], 15: ['三，爆香蘿蔔，', '利用鍋中餘油放入薑片爆香，', '接著放入白蘿蔔塊翻炒約一到兩分鐘。'] };
    const line = i => { const o = {}; if (SAY[i]) { o.re = {}; const n = clauses(L[i]).length; SAY[i].forEach((x, k) => { if (k < n) o.re[k] = x; }); for (let k = SAY[i].length; k < n; k++) o.re[k] = ''; if (SAY[i].length > n) o.re[n - 1] = SAY[i].slice(n - 1).join(''); } sent(i, o); }, rng = (a, b) => { for (let i = a; i <= b; i++) line(i); };
    if (name === 'list') rng(0, 16);
    else if (name === 'listback') { rng(0, 13); rng(8, 16); }        /* 念到做法 1 後回去念「醬油 兩到三大匙」起的調味料，再一路念下去 */
    else if (name === 'listback2') { rng(0, 15); rng(1, 9); rng(16, 16); }   /* 念到做法 3 後回到「食材準備」整段重念 */
    else throw new Error('未知情境 ' + name);
    for (let k = U.length - 1; k >= 0; k--) if (!U[k].say) U.splice(k, 1);
  }
  else if (name === 'pause') all(0, 11, i => ({ gap: i % 3 === 1 ? 2.5 : 0.9 }));       /* 句間停得久（0.9／2.5 秒） */
  else throw new Error('未知情境 ' + name);
  return { script: key, utt: U };
}
const VOICES = ['Grandpa (中文（台灣）)', 'Sandy (中文（台灣）)', 'Rocko (中文（台灣）)', 'Shelley (中文（台灣）)', 'Flo (中文（台灣）)'];
const SCEN = ['read', 'punct', 'pace', 'pause', 'omit', 'add', 'para', 'wrong', 'skip', 'skipfar', 'adlib', 'back', 'recipe', 'recipex', 'recipe2', 'recipev', 'recipe2v', 'backpara', 'backmid', 'list', 'listback', 'listback2', 'skip1', 'restate', 'midre', 'midskip', 'endhome', 'parahome', 'recipehome', 'recipe2home'];
/* ---------- 合成（--synth） ---------- */
function sayPcm(text, rate, dir, voice) {
  const h = crypto.createHash('sha1').update(text + '|' + rate + (voice ? '|' + voice : '')).digest('hex').slice(0, 16), f = path.join(dir, h + '.wav');
  if (!fs.existsSync(f)) cp.execFileSync('say', ['-v', voice || 'Meijia', '-r', String(rate), '-o', f, '--data-format=LEI16@16000', text]);
  const b = fs.readFileSync(f); let off = 12; while (off < b.length - 8 && b.toString('latin1', off, off + 4) !== 'data') off += 8 + b.readUInt32LE(off + 4); off += 8;
  const pcm = new Int16Array(b.buffer.slice(b.byteOffset + off, b.byteOffset + off + ((b.length - off) & ~1)));
  let a = 0, e = pcm.length; const th = 330; while (a < e && Math.abs(pcm[a]) < th) a++; while (e > a && Math.abs(pcm[e - 1]) < th) e--;
  return pcm.slice(Math.max(0, a - 160), Math.min(pcm.length, e + 160));
}
function vfDir() { const c = [process.env.EDITDESK_VOICE_FOLLOW_DIR, path.join(__dirname, '..', 'runtime', 'voice_follow')]; return c.find(d => d && fs.existsSync(path.join(d, 'node_modules', 'sherpa-onnx-node'))) || ''; }
function recognize(pcm, dir) {   /* 跟 App 同一支 sidecar：每 100 ms 一塊，等 ack 再送下一塊；時間＝這塊結尾的音訊時間＋解碼耗時 */
  return new Promise((res, rej) => {
    const c = cp.fork(path.join(__dirname, '..', 'desktop', 'vofollow_sidecar.js'), [], { silent: true, serialization: 'advanced' }), tl = []; let i = 0, cur = null;
    const next = () => { if (i >= pcm.length) { c.send({ cmd: 'stop' }); return res(tl); } cur = null; c.send({ cmd: 'pcm', d: pcm.slice(i, i + 1600) }); i += 1600; };
    c.on('message', m => { if (m.ev === 'ready') next(); else if (m.ev === 'err') rej(new Error(m.msg)); else if (m.ev === 'hyp') cur = m; else if (m.ev === 'ack') { if (cur) tl.push([+(Math.min(i, pcm.length) / 16000 + cur.ms / 1000).toFixed(3), cur.text]); next(); } });
    c.on('error', rej); c.send({ cmd: 'init', dir });
  });
}
const sayDir = () => { const d = path.join(os.tmpdir(), 'vofollow_bench_say'); fs.mkdirSync(d, { recursive: true }); return d; };
function scenarioPcm(name) {   /* 情境 → { script, pcm（16 kHz Int16：開頭 0.5 秒靜音＋各小句＋停頓＋結尾 1.5 秒）, segs } */
  const sc = buildScenario(name), tmp = sayDir(), parts = [new Int16Array(8000)], segs = []; let n = 8000;
  for (const u of sc.utt) { const p = sayPcm(u.say, u.rate, tmp, u.voice); segs.push([u.ref ? u.ref.s : -1, u.ref ? u.ref.a : 0, u.ref ? u.ref.b : 0, +(n / 16000).toFixed(3), +((n + p.length) / 16000).toFixed(3)]); parts.push(p); n += p.length; const g = new Int16Array(Math.round(u.gap * 16000)); parts.push(g); n += g.length; }
  parts.push(new Int16Array(24000)); n += 24000; const pcm = new Int16Array(n); let o = 0; for (const p of parts) { pcm.set(p, o); o += p.length; }
  return { script: sc.script, pcm, segs };
}
function writeWav(f, pcm) { const h = Buffer.alloc(44); h.write('RIFF', 0); h.writeUInt32LE(36 + pcm.length * 2, 4); h.write('WAVEfmt ', 8); h.writeUInt32LE(16, 16); h.writeUInt16LE(1, 20); h.writeUInt16LE(1, 22); h.writeUInt32LE(16000, 24); h.writeUInt32LE(32000, 28); h.writeUInt16LE(2, 32); h.writeUInt16LE(16, 34); h.write('data', 36); h.writeUInt32LE(pcm.length * 2, 40); fs.writeFileSync(f, Buffer.concat([h, Buffer.from(pcm.buffer, pcm.byteOffset, pcm.length * 2)])); }
async function synth(only) {
  const dir = vfDir(); if (!dir) throw new Error('找不到語音元件（runtime/voice_follow 或 EDITDESK_VOICE_FOLLOW_DIR）');
  const old = only && fs.existsSync(FIX) ? JSON.parse(fs.readFileSync(FIX, 'utf8')) : null, out = { '_說明': 'vf2 測試台夾具：macOS say（Meijia）逐小句合成＋sherpa-onnx small-ctc-zh-int8 串流辨識（跟 App 同一支 sidecar）的時間軸。segs＝[句, 字起, 字訖, 開始秒, 結束秒]（句 -1＝稿外即興）；tl＝[秒, 到目前為止的辨識文字]。無私人內容。重做：node tests/vofollow_bench.js --synth', geom: GEOM, scripts: SCRIPTS, runs: {} };
  if (old) Object.assign(out.runs, old.runs);
  for (const name of SCEN) { if (only && !only.includes(name)) continue;
    const { script, pcm, segs } = scenarioPcm(name), n = pcm.length, tl = await recognize(pcm, dir); out.runs[name] = { script, end: +(n / 16000).toFixed(3), segs, tl };
    console.log(name.padEnd(8), (n / 16000).toFixed(1) + 's', tl.length + ' 次辨識更新；最後：' + (tl.length ? tl[tl.length - 1][1].slice(-24) : ''));
  }
  fs.writeFileSync(FIX, JSON.stringify(out) + '\n'); console.log('→ ' + FIX);
}
/* ---------- 版面模型 ---------- */
const cw = ch => (ch.charCodeAt(0) < 0x2000 ? 0.55 : 1);
function layout(sents, G) {   /* → { top[i]（每段上緣 px）, h[i]（段高，不含段距）, end } */
  G = G || GEOM; const top = [], h = []; let y = 0;
  for (const s of sents) { let w = 0; for (const ch of s) w += cw(ch); const lines = Math.max(1, Math.ceil(w / G.cols - 1e-9)); top.push(y); h.push(lines * G.line + G.pad); y += lines * G.line + G.pad + G.gap; }
  return { top, h, end: y, pxChar: G.line / G.cols };
}
/* ---------- 重播＋指標 ---------- */
const q = (a, p) => { if (!a.length) return NaN; a = a.slice().sort((x, y) => x - y); return a[Math.min(a.length - 1, Math.floor(a.length * p))]; };
function replay(V, run, sents, opt) {
  const F = new V.Follower(sents, run.paras ? Object.assign({ paras: run.paras }, opt || {}) : opt), L = layout(sents), isNew = typeof F.setGeom === 'function', HZ = 60, tr = []; let ti = 0, si = 0;
  if (isNew) { if (run.tops && !GEOM.rows) F.setGeom(run.tops, undefined, run.view || undefined); else F.setGeom(run.tops || L.top.concat([L.end]), GEOM.rows ? GEOM.line : undefined, GEOM.rows ? { cols: GEOM.cols, rows: GEOM.rows } : undefined); }
  for (let k = 0; k * (1 / HZ) <= run.end; k++) { const t = k / HZ;
    while (ti < run.tl.length && run.tl[ti][0] <= t) { F.hyp(run.tl[ti][1], run.tl[ti][0]); ti++; }
    F.level((run.vad ? vadOn(run.vad, t) : run.segs.some(s => t >= s[3] && t <= s[4])) ? 0.3 : 0, t); if (run.seeks) while (si < run.seeks.length && run.seeks[si][0] <= t) { F.seek(run.seeks[si][1], t, !!run.seeks[si][2]); si++; } const r = F.tick(t); let y;
    if (isNew) y = r.y; else { const w = F.where(r.pos); y = Math.round(L.top[w.i] + w.f * L.h[w.i]); }   /* 舊版＝shell 的算法：句內比例×段高、取整數像素 */
    tr.push({ t, y, at: F.pos, st: r.state });
  }
  return { F, L, tr, HZ };
}
const vadOn = (vad, t) => { let on = false; for (const x of vad) { if (x[0] > t) break; on = !!x[1]; } return on; };
/* App 的除錯紀錄（logs/vofollow_last.json）→ 可重播的 run：辨識文字照時間、開口／安靜、手動改位置、當時的版面。speaking 有 0.45 秒的尾巴，重播時把「安靜」往前挪回去 */
function fromLog(log) {
  const tl = [], vad = [], seeks = []; let tx = ''; for (const e of log.log) { if (e.k === 'hyp') { tx = e.full != null ? e.full : tx + (e.add || ''); tl.push([e.t, tx]); } else if (e.k === 'vad') vad.push([e.on ? e.t : Math.max(0, e.t - 0.45), e.on]); else if (e.k === 'seek') seeks.push([e.t, e.y, e.anim]); }
  const end = (log.log.length ? log.log[log.log.length - 1].t : 0) + 1; return { sents: log.sents, run: { script: '_', end, segs: [], tl, vad, seeks, tops: log.tops || null, view: log.view || null, paras: (log.opt && log.opt.paras) || null }, logged: log.log };
}
function replayLog(V, log) {   /* 重播紀錄，印出「紀錄當時」與「現在的程式」各自的位置與事件，方便對照 */
  const { sents, run, logged } = fromLog(log), { F, tr } = replay(V, run, sents), was = logged.filter(e => e.k === 'hyp');
  console.log('紀錄：' + (log.at || '') + '，' + sents.length + ' 句、' + run.tl.length + ' 次辨識更新、' + run.end.toFixed(0) + ' 秒；當時事件 ' + (log.evs || []).filter(e => e.kind !== 'fwd').map(e => e.kind + '@' + (+e.t - (log.evs[0] ? 0 : 0)).toFixed(0)).length + ' 個非一般前進');
  let k = 0; for (const e of F.evs) { while (k < was.length - 1 && was[k + 1].t <= e.t + 1e-6) k++; if (e.kind !== 'fwd') console.log('  現在 ' + e.t.toFixed(1) + 's ' + e.kind + (e.via ? ':' + e.via : '') + ' ' + e.from + '→' + e.to + '　（當時這一刻 pos=' + (was[k] ? was[k].pos : '?') + '）　' + run.tl.filter(z => z[0] <= e.t).pop()[1].slice(-14)); }
  for (let t = 0; t < run.end; t += 5) { const x = tr[Math.min(tr.length - 1, Math.round(t * 60))], w = was.filter(e => e.t <= t).pop(); console.log('  ' + String(t).padStart(4) + 's　現在 pos ' + String(x.at).padStart(4) + ' ' + x.st.padEnd(6) + '　當時 pos ' + (w ? w.pos : 0)); }
  return { F, tr };
}
function evaluate(V, FX, name, opt) {
  const run = FX.runs[name], sents = FX.scripts[run.script], { F, L, tr, HZ } = replay(V, run, sents, opt), segs = run.segs, pc = L.pxChar;
  const yAt = (s, c) => L.top[s] + (sents[s].length ? c / sents[s].length : 0) * ((s + 1 < L.top.length ? L.top[s + 1] : L.end) - L.top[s]);
  /* 真值 y(t)：小句內線性；小句之間停在上一小句尾；稿外＝不動 */
  const truth = t => { let y = 0; for (const g of segs) { if (g[0] < 0) { if (t < g[3]) break; continue; } if (t < g[3]) break; y = t >= g[4] ? yAt(g[0], g[2]) : yAt(g[0], g[1] + (g[2] - g[1]) * (t - g[3]) / (g[4] - g[3])); } return y; };
  const sp = t => segs.some(g => t >= g[3] && t <= g[4]);
  const err = [], lag = [], M = {};
  for (const x of tr) { x.ty = truth(x.t); x.e = (x.y - x.ty) / pc; if (x.t > segs[0][3] + 1) err.push(Math.abs(x.e)); if (x.t > segs[0][3] + 1) lag.push(x.e); }
  M.errMed = q(err, 0.5); M.errP90 = q(err, 0.9); M.bias = lag.reduce((a, b) => a + b, 0) / (lag.length || 1);
  /* 速度／加速度（px/s、px/s²）；講話中的停頓（頓）：在小句裡（開講 0.4 秒後）速度 < 平均講話速度的 15% 連續 ≥0.25 秒 */
  const v = [], a = []; for (let i = 1; i < tr.length; i++) v.push((tr[i].y - tr[i - 1].y) * HZ); for (let i = 1; i < v.length; i++) a.push((v[i] - v[i - 1]) * HZ);
  M.accMax = Math.max(...a.map(Math.abs)); M.accP99 = q(a.map(Math.abs), 0.99); M.vMax = Math.max(...v.map(Math.abs));
  const vAvg = (tr[tr.length - 1].ty - tr[0].ty) / (segs.reduce((s, g) => s + (g[0] >= 0 ? g[4] - g[3] : 0), 0) || 1);
  { let run_ = 0, n = 0, tot = 0; for (let i = 0; i < v.length; i++) { const t = tr[i + 1].t, g = segs.find(z => t >= z[3] + 0.4 && t <= z[4]); if (g && g[0] >= 0 && v[i] < 0.15 * vAvg) run_++; else { if (run_ >= 0.25 * HZ) { n++; tot += run_ / HZ; } run_ = 0; } } M.stallN = n; M.stallS = tot; }
  /* 速度波動：講話中（小句開講 0.4 秒後）畫面速度的變異係數（標準差÷平均）；jit＝速度的高頻成分（減掉 0.5 秒移動平均後的 RMS，px/s）＝每次辨識更新造成的小幅修正 */
  { const sv = []; const hp = []; const W = 15; for (let i = W; i < v.length - W; i++) { const t = tr[i + 1].t, g = segs.find(z => t >= z[3] + 0.4 && t <= z[4]); if (!(g && g[0] >= 0)) continue; sv.push(v[i]); let m = 0; for (let j = i - W; j <= i + W; j++) m += v[j]; hp.push(v[i] - m / (2 * W + 1)); }
    const mean = sv.reduce((x, y) => x + y, 0) / (sv.length || 1); M.vCv = Math.sqrt(sv.reduce((x, y) => x + (y - mean) * (y - mean), 0) / (sv.length || 1)) / (mean || 1); M.jit = Math.sqrt(hp.reduce((x, y) => x + y * y, 0) / (hp.length || 1)); }
  /* 跳行：真值換到下一段的那一刻（下一句開講）前後 0.3～1.2 秒內的最大加速度、最大速度；每次換行取一個值 */
  { const am = [], vm = []; for (let k = 1; k < segs.length; k++) { const p = segs[k - 1], c = segs[k]; if (p[0] < 0 || c[0] !== p[0] + 1) continue; const i0 = Math.max(0, Math.floor((c[3] - 0.3) * HZ)), i1 = Math.min(a.length - 1, Math.ceil((c[3] + 1.2) * HZ)); let mx = 0, mv = 0; for (let i = i0; i <= i1; i++) { mx = Math.max(mx, Math.abs(a[i])); mv = Math.max(mv, Math.abs(v[i])); } am.push(mx); vm.push(mv); }
    M.lineN = am.length; M.lineAccMed = q(am, 0.5); M.lineAccMax = am.length ? Math.max(...am) : 0; M.lineVMax = vm.length ? Math.max(...vm) : 0; }
  /* 回捲：畫面往回累積超過 0.5 行算一次；真的有回念（真值往回）的時刻 ±4 秒內的算「對的」，其餘＝誤判 */
  { const realBack = []; for (let k = 1; k < segs.length; k++) { const p = segs.slice(0, k).reverse().find(g => g[0] >= 0), c = segs[k]; if (p && c[0] >= 0 && (c[0] < p[0] || (c[0] === p[0] && c[1] < p[1]))) realBack.push(c[3]); }
    let hi = -1e9, ev = [], open = false; for (const x of tr) { if (x.y > hi) { hi = x.y; open = false; } else if (hi - x.y > 0.5 * GEOM.line && !open) { open = true; ev.push(x.t); hi = x.y; } else if (open && x.y < hi) hi = x.y; }
    M.backN = ev.length; M.backFalse = ev.filter(t => !realBack.some(r => t >= r - 0.2 && t <= r + 4)).length; M.backReal = realBack.length;
    M.backCreep = realBack.map(r => { const i0 = tr.findIndex(z => z.t >= r); let mx = 0; for (let i = i0; i < tr.length && tr[i].t < r + 20; i++) { if (tr[i].y < tr[i0].y - 0.5 * GEOM.line) break; mx = Math.max(mx, tr[i].y - tr[i0].y); } return +(mx / pc).toFixed(1); });   /* 開始回念後、畫面往回之前，又往前捲了幾個字（一直沒往回＝算 20 秒內的） */
    M.backLock = realBack.map(r => { const x = tr.find(z => z.t >= r && Math.abs(z.e) <= GEOM.cols * 0.75); return x ? +(x.t - r).toFixed(2) : null; }); }
  /* 重新對上：跳句／稿外之後的下一小句開講起，畫面誤差回到 0.75 行內要幾秒 */
  { const out = []; for (let k = 1; k < segs.length; k++) { const p = segs[k - 1], c = segs[k]; if (c[0] < 0) continue; if (p[0] < 0 || c[0] > p[0] + 1) { const x = tr.find(z => z.t >= c[3] && Math.abs(z.e) <= GEOM.cols * 0.75); out.push(x ? +(x.t - c[3]).toFixed(2) : null); } } M.relock = out; }
  /* 稿外期間畫面移動（字） */
  { const g = segs.find(z => z[0] < 0); if (g) { const s = tr.filter(x => x.t >= g[3] && x.t <= g[4]); M.adlibMove = (Math.max(...s.map(x => x.y)) - s[0].y) / pc; M.adlibLost = s.some(x => x.st === 'lost'); } }
  /* 畫面延遲（秒）：畫面到達某小句尾的時間 − 該小句說完的時間；含符號（數字／英文／特殊符號）的小句與一般小句分開 */
  { const sym = [], plain = []; for (let k = 0; k < segs.length; k++) { const g = segs[k]; if (g[0] < 0) continue; const txt = sents[g[0]].slice(g[1], g[2]), ys = yAt(g[0], g[1] + (g[2] - g[1]) * 0.9), x = tr.find(z => z.t >= g[3] && z.y >= ys - 0.5), tt = g[3] + (g[4] - g[3]) * 0.9, d = x ? x.t - tt : 9; (/[0-9A-Za-z%$°/～＋]/.test(txt) ? sym : plain).push(d); }
    M.dlyPlainMed = q(plain, 0.5); M.dlyPlainP90 = q(plain, 0.9); M.dlySymMed = q(sym, 0.5); M.dlySymP90 = q(sym, 0.9); M.dlySymN = sym.length; }
  M.endErr = tr[tr.length - 1].e; M.tr = tr; M.F = F; return M;
}
/* 辨識雜訊：模擬真麥克風的辨識錯誤（合成音太乾淨，重現不了「同名詞誤跳」）。每個字依位置固定決定：換成別的字／漏掉／多一個字（比例 rate，三種 6:2:2），
   同一個 seed 對整條時間軸一致（辨識文字只會往後長，前面的錯字不會變）。回傳新的 run（segs 不變）。 */
const POOL = '的一是了我不人在他有這個上們來到時大地為子中你說生國年著就那和要她出也得裡後自以會家可下而過天去能對小多然於心學麼之都好看起發當沒成只如事把還用第樣道想作種開美總從無情己面最女但現前些所同日手又行意動方期它頭經長兒回位分愛老因很給名法間斯知世什兩次使身者被高已親其進此話常與活正感';
function noisy(run, rate, seed, burst) {   /* burst＝一次錯連續 3～5 個字（整個詞沒辨識出來），總錯字率仍約 rate */
  let st = (seed * 2654435761 + 12345) >>> 0; const rnd = () => { st = (Math.imul(st, 1664525) + 1013904223) >>> 0; return st / 4294967296; };
  const full = run.tl.length ? run.tl[run.tl.length - 1][1] : '', map = [0]; let out = '';
  let left = 0; for (const ch of full) { const r0 = rnd(), pick = () => POOL[Math.floor(rnd() * POOL.length)]; if (burst) { if (left > 0) { left--; out += pick(); map.push(out.length); continue; } if (/[一-鿿]/.test(ch) && r0 < rate / 4) { left = 2 + Math.floor(rnd() * 3); out += pick(); map.push(out.length); continue; } out += ch; map.push(out.length); continue; }
    const r = r0; if (/[一-鿿]/.test(ch) && r < rate) { const k = r / rate; if (k < 0.6) out += pick(); else if (k < 0.8) out += ''; else out += ch + pick(); } else out += ch; map.push(out.length); }
  return Object.assign({}, run, { tl: run.tl.map(([t, x]) => [t, full.startsWith(x) ? out.slice(0, map[[...x].length]) : x]) });
}
/* 誤跳統計：某情境在 rate 的辨識錯誤率下跑 seeds 輪，回傳 { jump（跳到錯的地方的次數）, recover（卡住後跳回正確位置）, back（畫面往回 >0.5 行的次數）, runs（有發生的輪數）, errP90（各輪 p90 誤差的中位） } */
function jumpStats(V, FX, name, rate, seeds, opt, burst) {
  let jump = 0, recover = 0, back = 0, runs = 0, ahead = 0; const e90 = [], HZ = 60;
  for (let sd = 0; sd < seeds; sd++) { const fx = { scripts: FX.scripts, runs: { [name]: noisy(FX.runs[name], rate, sd + 1, burst) } }, m = evaluate(V, fx, name, opt); let j = 0, ah = false;
    for (const e of m.F.evs || []) { if (m.F._inv && e.to - m.F._inv(m.tr[Math.min(m.tr.length - 1, Math.round(e.t * HZ))].ty).u > 10) ah = true;   /* 位置跑到真正講到的地方前面 10 字以上（被前面長得像的句子接走） */
      if (!(e.kind === 'jump' || e.kind === 'back' || (e.kind == null && Math.abs(e.to - e.from) > 18))) continue;
      const x = m.tr[Math.min(m.tr.length - 1, Math.round(e.t * HZ))], u = m.F._inv ? m.F._inv(x.ty).u : null;   /* 跳到的地方離當時真正講到的位置 >15 字＝誤跳；否則＝卡住後跳回正確位置（恢復） */
      if (u == null || Math.abs(e.to - u) > 15) j++; else recover++; }
    jump += j; back += m.backFalse; if (ah) ahead++; if (j || m.backFalse || ah) runs++; e90.push(m.errP90); }
  return { jump, recover, back, ahead, runs, seeds, errP90: q(e90, 0.5) };
}
/* 回捲偵測統計：有真的回念的情境在辨識錯誤率 rate 下跑 seeds 輪 → { hit（有往回且畫面到位的輪數）, t（到位秒數中位，從開始回念算）, wrong（跳到錯的地方次數） } */
function backStats(V, FX, name, rate, seeds, opt, burst) {
  let hit = 0, wrong = 0; const ts = [];
  for (let sd = 0; sd < seeds; sd++) { const fx = { scripts: FX.scripts, runs: { [name]: rate ? noisy(FX.runs[name], rate, sd + 1, burst) : FX.runs[name] } }, m = evaluate(V, fx, name, opt);
    if (m.backLock[0] != null && m.backLock[0] < 8) { hit++; ts.push(m.backLock[0]); }
    for (const e of m.F.evs || []) if ((e.kind === 'jump' || e.kind === 'back') && m.F._inv && Math.abs(e.to - m.F._inv(m.tr[Math.min(m.tr.length - 1, Math.round(e.t * 60))].ty).u) > 15) wrong++; }
  return { hit, seeds, t: q(ts, 0.5), tP90: q(ts, 0.9), wrong };
}
/* vf3 實錄重講（tests/fixtures/vofollow_nick1130.json，作者 11/30 口播重講兩句）：src＝'log'（App 當時的辨識）或 'wav'（同一次音軌離線重辨識）。
   每次重講 → { acc（開口到確認往回，秒）, via, over（開口後到確認前畫面又往前捲了幾 px）, lock（畫面回到講的人實際位置 0.5 行內，秒） }；others＝其他非一般前進事件數 */
const NICK = path.join(__dirname, 'fixtures', 'vofollow_nick1130.json');
function restateStats(V, src, opt) {
  const X = JSON.parse(fs.readFileSync(NICK, 'utf8')), run = src === 'wav' ? { script: '_', end: X.wav.end, segs: [], tl: X.wav.tl, vad: X.wav.vad, seeks: [], tops: X.tops } : Object.assign(fromLog({ sents: X.sents, tops: X.tops, log: X.log }).run, { end: X.log[X.log.length - 1].t + 1 });
  const { F, tr } = replay(V, run, X.sents, Object.assign({ rate0: X.rate0 }, opt || {})), line = X.tops[2] - X.tops[1], used = new Set();
  const rs = X.restate.map(([t0, u]) => { const e = F.evs.find(x => x.t >= t0 && x.kind === 'back'); if (e) used.add(e); const i0 = tr.findIndex(x => x.t >= t0), y0 = tr[i0].y; let mx = y0; for (let i = i0; i < tr.length && (!e || tr[i].t <= e.t); i++) mx = Math.max(mx, tr[i].y);
    const tp = t => { let p = u; for (const z of X.truth) { if (z[0] < t0 - 1) continue; if (z[0] > t) break; p = z[1]; } return p; }, lk = e && tr.find(x => x.t >= e.t && x.y <= F._Y(tp(x.t)) + 0.5 * line);
    return { acc: e ? +(e.t - t0).toFixed(2) : null, via: e ? e.via : '', over: +(mx - y0).toFixed(1), lock: lk ? +(lk.t - t0).toFixed(2) : null }; });
  return { rs, others: F.evs.filter(e => e.kind !== 'fwd' && !used.has(e)).length, endPos: F.pos, n: F.S.n };
}
/* vf4 實錄重講第二批（tests/fixtures/vofollow_nick1130b.json：09:11／09:12 兩段，重講 16 次）。src＝log／w1209／w1106。沒有逐字真值：開口後的真位置用「從重講起點照 truthRate 字／秒念」近似（只拿來判斷到位）。
   每次重講 → { t0, u, from（開口時的位置）, acc（開口到確認往回、落在近似真位置 ±8 字內，秒；沒往回＝null）, over（開口到確認往回或到位前，畫面又往前捲 px）, lock（開口到畫面回到真位置 0.5 行內，秒）, held（從起點只差 ≤backMin＋2 字：人追上來＝不用退） } */
const NICK2 = path.join(__dirname, 'fixtures', 'vofollow_nick1130b.json');
function restate2(V, src, opt) {
  const X = JSON.parse(fs.readFileSync(NICK2, 'utf8')), R = X.runs[src]; if (GEOM.rows) { const l = layout(X.sents); X.tops = l.top.concat([l.end]); } let p = ''; const tl = R.add.map(([t, a, full]) => [t, p = full ? a : p + a]);
  const { F, tr } = replay(V, { script: '_', end: R.end, segs: [], tl, vad: R.vad, seeks: [], tops: X.tops }, X.sents, Object.assign({ rate0: X.rate0 }, opt || {})), line = X.tops[2] - X.tops[1], used = new Set();
  const rs = R.restate.map(([t0, u], k) => { const t1 = k + 1 < R.restate.length ? R.restate[k + 1][0] : R.end, i0 = tr.findIndex(x => x.t >= t0), from = tr[i0].at;
    const e = F.evs.find(x => x.t >= t0 && x.t < t1 && x.kind === 'back' && Math.abs(x.to - u - X.truthRate * Math.max(0, x.t - t0 - 0.5)) <= 8); if (e) used.add(e); const lk = tr.find(x => x.t >= t0 && x.t < t1 && x.y <= F._Y(u + X.truthRate * Math.max(0, x.t - t0)) + 0.5 * line); let mx = tr[i0].y; for (let i = i0; i < tr.length && tr[i].t < Math.min(e ? e.t : t1, lk ? lk.t : t1); i++) mx = Math.max(mx, tr[i].y);
    return { t0, u, from, acc: e ? +(e.t - t0).toFixed(2) : null, via: e ? e.via : '', over: +(mx - tr[i0].y).toFixed(1), lock: lk ? +(lk.t - t0).toFixed(2) : null }; });
  return { rs, others: F.evs.filter(e => e.kind !== 'fwd' && e.kind !== 'seek' && !used.has(e)).map(e => e.t.toFixed(1) + ' ' + e.kind + ' ' + e.from + '→' + e.to), endPos: F.pos, n: F.S.n, F, tr };
}
/* ---------- vonext3 基2 事後對齊當標準答案（tests/vofollow_align.js）----------
   一份紀錄（App 的 vofollow_last.json，或夾具的某一段）→ 事後強制對齊 → 每次重講的開口時間、起點與整條真位置軌跡 → 跟 restate2 同樣的量法（acc＝開口到確認往回、lock＝畫面回到真位置 0.5 行內），
   但「真位置」是對齊出來的軌跡 truthAt(t)，不是「照 truthRate 字／秒念」的近似。把握低的重講（念的不是稿、辨識走樣）不當標準答案，另列。 */
function autoStats(V, run, res, opt) {
  const { F, tr } = replay(V, { script: '_', end: run.end, segs: [], tl: run.tl, vad: run.vad, seeks: run.seeks || [], tops: run.tops }, run.sents, Object.assign({ rate0: run.rate0 || 2.25 }, opt || {})), line = run.tops ? lineOfTops(run.tops) : GEOM.line, used = new Set();
  const good = res.restates.filter(e => !e.low), rs = good.map((r, k) => { const t0 = r.t0, t1 = k + 1 < good.length ? good[k + 1].t0 : run.end, i0 = Math.max(0, tr.findIndex(x => x.t >= t0)), from = tr[i0].at;
    const e = F.evs.find(x => x.t >= t0 && x.t < t1 && x.kind === 'back' && Math.abs(x.to - res.truthAt(x.t)) <= 8); if (e) used.add(e); const lk = tr.find(x => x.t >= t0 && x.t < t1 && x.y <= F._Y(res.truthAt(x.t)) + 0.5 * line); let mx = tr[i0].y; for (let i = i0; i < tr.length && tr[i].t < Math.min(e ? e.t : t1, lk ? lk.t : t1); i++) mx = Math.max(mx, tr[i].y);
    return { t0, u: r.u, from, acc: e ? +(e.t - t0).toFixed(2) : null, via: e ? e.via : '', over: +(mx - tr[i0].y).toFixed(1), lock: lk ? +(lk.t - t0).toFixed(2) : null }; });
  return { rs, low: res.restates.filter(e => e.low).length, others: F.evs.filter(e => e.kind !== 'fwd' && e.kind !== 'seek' && !used.has(e)).map(e => e.t.toFixed(1) + ' ' + e.kind + ' ' + e.from + '→' + e.to), endPos: F.pos, n: F.S.n };
}
/* ---------- vonext2 基3 體感量尺：「要念的字不在看得到的範圍內幾秒」（2026-12-02）----------
   讀稿區高 H＝N 行×行高 L（N＝3／4／5＝讀稿字級大／中／小；作者實機 11/30 的紀錄是 H=312 px、字級 35、約 5.4 行），閱讀線在區高 f 處（預設＝產品的 vofollow.js READ_LINE；12/03 以前是 0.35）。
   畫面 y＝閱讀線對到的稿上位置；要念的字在稿上 ty。d＝y−ty（>0＝畫面跑在字前面，字在閱讀線上方 d px；<0＝畫面落後，字在閱讀線下方）。
   看不到＝字在區外（d>f·H 或 d<−(1−f)·H）；不舒適＝字離區緣不到 margin 行（d>f·H−margin·L 或 d<−((1−f)·H−margin·L)）。回傳這一段時間內兩者的秒數、字離閱讀線最遠（往上／往下）的 px。 */
const VIS = { N: 4, f: require('../desktop/reel/vofollow.js').READ_LINE, margin: 0.5, L: 40 };   /* L＝行高 px：實錄夾具用 lineOfTops(tops) 自動算（1130＝42.9、1130b＝72.6），沒給版面的合成情境用 GEOM.line＝40 */
const lineOfTops = tops => { let m = 1e9; for (let i = 1; i < tops.length; i++) m = Math.min(m, tops[i] - tops[i - 1]); return +(m - (GEOM.pad + GEOM.gap)).toFixed(1); };   /* 一行的段高＝行高＋pad＋gap */
function visSecs(tr, ty, t0, t1, G) {
  G = Object.assign({}, VIS, G || {}); const H = G.N * G.L, up = G.f * H, dn = (1 - G.f) * H; let hid = 0, off = 0, mu = 0, md = 0, n = 0;
  for (let i = 1; i < tr.length; i++) { const x = tr[i]; if (x.t < t0 || x.t >= t1) continue; const dt = x.t - tr[i - 1].t, d = x.y - ty(x.t); n++;
    if (d > up || d < -dn) hid += dt; if (d > up - G.margin * G.L || d < -(dn - G.margin * G.L)) off += dt; mu = Math.max(mu, d); md = Math.max(md, -d); }
  return { hid: +hid.toFixed(3), off: +off.toFixed(3), up: +mu.toFixed(1), down: +md.toFixed(1) };
}
/* 實錄重講的量尺：每次重講（人工標的開口 t0）之後 W 秒內，要念的字（從重講起點照語速念：nick1130 用夾具 truth 點、nick1130b 用 truthRate）有幾秒不在畫面內／不舒適。
   src：1130wav／1130log（vofollow_nick1130）、w1209／w1106／1130blog（vofollow_nick1130b）。回 [{src, t0, hid, off, up, down}] */
function restateVis(V, opt, G, W) {
  W = W || 4; const out = [], X1 = JSON.parse(fs.readFileSync(NICK, 'utf8')), X2 = JSON.parse(fs.readFileSync(NICK2, 'utf8'));
  if (GEOM.rows) for (const X of [X1, X2]) { const l = layout(X.sents); X.tops = l.top.concat([l.end]); } if (GEOM.rows) { G = Object.assign({ N: GEOM.rows }, G); }
  const one = (src, run, sents, tops, rate0, list, truthAt) => { const { F, tr } = replay(V, run, sents, Object.assign({ rate0 }, opt || {})), L = GEOM.rows ? GEOM.line : lineOfTops(tops); list.forEach(([t0, u], k) => { const t1 = Math.min(t0 + W, k + 1 < list.length ? list[k + 1][0] : run.end);
    out.push(Object.assign({ src, t0, u, L }, visSecs(tr, t => F._Y(truthAt(t0, u, t)), t0, t1, Object.assign({ L }, G)))); }); };
  for (const src of ['wav', 'log']) { const run = src === 'wav' ? { script: '_', end: X1.wav.end, segs: [], tl: X1.wav.tl, vad: X1.wav.vad, seeks: [], tops: X1.tops } : Object.assign(fromLog({ sents: X1.sents, tops: X1.tops, log: X1.log }).run, { end: X1.log[X1.log.length - 1].t + 1 });
    one('1130' + src, run, X1.sents, X1.tops, X1.rate0, X1.restate, (t0, u, t) => { let p = u; for (const z of X1.truth) { if (z[0] < t0 - 1) continue; if (z[0] > t) break; p = z[1]; } return p; }); }
  for (const src of ['w1209', 'w1106', 'log']) { const R = X2.runs[src]; let p = ''; const tl = R.add.map(([t, a, full]) => [t, p = full ? a : p + a]);
    one(src === 'log' ? '1130blog' : src, { script: '_', end: R.end, segs: [], tl, vad: R.vad, seeks: [], tops: X2.tops }, X2.sents, X2.tops, X2.rate0, R.restate, (t0, u, t) => u + X2.truthRate * Math.max(0, t - t0)); }
  return out;
}
const fmt = (x, d) => (x == null || isNaN(x) ? '—' : (+x).toFixed(d == null ? 1 : d));
function report(V, FX, only) {
  const rows = [];
  for (const name of Object.keys(FX.runs)) { if (only && name !== only) continue; const m = evaluate(V, FX, name);
    rows.push({ name, m }); console.log(name.padEnd(8) + ' 誤差 中位／p90 ' + fmt(m.errMed) + '／' + fmt(m.errP90) + ' 字（偏 ' + fmt(m.bias) + '）｜加速度 max／p99 ' + fmt(m.accMax, 0) + '／' + fmt(m.accP99, 0) + ' px/s²，跳行 中位／max ' + fmt(m.lineAccMed, 0) + '／' + fmt(m.lineAccMax, 0) + '（' + m.lineN + ' 次）｜頓 ' + m.stallN + ' 次 ' + fmt(m.stallS) + 's｜回捲 ' + m.backN + '（誤判 ' + m.backFalse + '，應有 ' + m.backReal + '，到位 ' + JSON.stringify(m.backLock) + '）｜延遲 一般 ' + fmt(m.dlyPlainMed, 2) + '／' + fmt(m.dlyPlainP90, 2) + (m.dlySymN ? '，符號 ' + fmt(m.dlySymMed, 2) + '／' + fmt(m.dlySymP90, 2) + 's（' + m.dlySymN + '）' : 's') + (m.relock.length ? '｜重新對上 ' + JSON.stringify(m.relock) + 's' : '') + (m.adlibMove != null ? '｜稿外移動 ' + fmt(m.adlibMove) + ' 字' + (m.adlibLost ? '（lost）' : '') : '') + '｜結尾差 ' + fmt(m.endErr) + ' 字'); }
  return rows;
}
/* vopad 字級量尺（--font）：緊密／標準／寬鬆＝看得到 5／4／3 排、每行 14／11／8 字（閱讀線＝READ_LINE）。每種字級跑全部合成情境＋作者兩批實錄重講（換成這個版面）：
   跑出＝正在念的字不在畫面內的秒數（上＝畫面推過頭字從上面出去、下＝畫面落後）；頓＝全部情境的次數／秒；誤停＝照稿順念的情境（read,punct,pace,omit,add）＋這些情境加 10% 錯字 5 組 的頓次數；稿外＝稿外即興時畫面又走了幾字 */
const FONTS = { 緊密: { cols: 14, rows: 5 }, 標準: { cols: 11, rows: 4 }, 寬鬆: { cols: 8, rows: 3 } };
function fontStats(V, FX, G, opt, f) {
  const old = Object.assign({}, GEOM); Object.assign(GEOM, G); f = f || VIS.f;
  try {
    const H = G.rows * GEOM.line, hidOf = m => { let up = 0, dn = 0; const run = m.tr; for (let i = 1; i < run.length; i++) { const x = run[i], d = x.y - x.ty, dt = x.t - run[i - 1].t; if (x.t < m.t0 || x.t > m.t1) continue; if (d > f * H) up += dt; else if (d < -(1 - f) * H) dn += dt; } return [up, dn]; };
    const o = { up: 0, dn: 0, stallN: 0, stallS: 0, falseN: 0, falseS: 0, noiseN: 0, adlib: null, backFalse: 0, errP90: [] };
    for (const name of Object.keys(FX.runs)) { const m = evaluate(V, FX, name, opt), sg = FX.runs[name].segs; m.t0 = sg[0][3]; m.t1 = sg[sg.length - 1][4]; const [u, d] = hidOf(m); o.up += u; o.dn += d; o.stallN += m.stallN; o.stallS += m.stallS; o.backFalse += m.backFalse; o.errP90.push(m.errP90);
      if (m.adlibMove != null) o.adlib = m.adlibMove;
      if (/^(read|punct|pace|omit|add)$/.test(name)) { o.falseN += m.stallN; o.falseS += m.stallS; for (let sd = 1; sd <= 5; sd++) o.noiseN += evaluate(V, { scripts: FX.scripts, runs: { [name]: noisy(FX.runs[name], 0.1, sd) } }, name, opt).stallN; } }
    const vis = restateVis(V, opt, { L: GEOM.line }).filter(r => !/log$/.test(r.src)), rs = ['log', 'w1209', 'w1106'].map(s => restate2(V, s, opt));
    o.nickHid = vis.reduce((a, r) => a + r.hid, 0); const w = rs.slice(1).flatMap(x => x.rs); o.nickAcc = w.filter(r => r.acc != null).length; const a = w.map(r => r.acc).filter(z => z != null).sort((x, y) => x - y); o.nickMed = a[Math.floor(a.length / 2)]; o.nickN = w.length;
    o.errP90 = q(o.errP90, 0.5); o.offN = new V.Follower(['一二三'], opt || {}); o.offN.setGeom(null, 40, { cols: G.cols, rows: G.rows }); o.offN = +o.offN.stop.offN.toFixed(2);
    return o;
  } finally { for (const k of Object.keys(GEOM)) delete GEOM[k]; Object.assign(GEOM, old); }
}
module.exports = { FONTS, fontStats, autoStats, visSecs, restateVis, lineOfTops, VIS, restate2, NICK2, restateStats, NICK, fromLog, replayLog, noisy, jumpStats, backStats, evaluate, replay, layout, clauses, scenarioPcm, writeWav, GEOM, FIX, SCRIPTS, SCEN };
if (require.main === module) {
  const arg = k => { const i = process.argv.indexOf(k); return i > 0 ? process.argv[i + 1] : null; };
  if (process.argv.includes('--auto')) {   /* vonext3 基2：--auto 紀錄.json…（App 的 vofollow_last.json）或 --auto --fixtures（現有兩份作者實錄夾具的各段）；--impl 檔／--opt '{…}'；--emit 目錄＝把自動產生的案例存起來 */
    const V = require(path.resolve(arg('--impl') || path.join(__dirname, '..', 'desktop', 'reel', 'vofollow.js'))), AL = require('./vofollow_align.js'), opt = arg('--opt') ? JSON.parse(arg('--opt')) : null, files = process.argv.slice(2).filter((x, i, a) => !x.startsWith('--') && a[i - 1] !== '--impl' && a[i - 1] !== '--opt' && a[i - 1] !== '--emit');
    const runs = process.argv.includes('--fixtures') ? AL.fixtureRuns() : files.map(f => AL.fromLogFile(f)); let all = [];
    for (const run of runs) { const res = AL.alignRun(run.sents, run.tl, run.vad), x = autoStats(V, run, res, opt); all = all.concat(x.rs);
      console.log(run.name.padEnd(9) + ' 重講 ' + res.restates.length + '（可當標準答案 ' + x.rs.length + '、把握低 ' + x.low + '）跳段 ' + res.jumps.length + '；其他非前進事件 ' + x.others.length + (x.others.length ? '：' + x.others.join(', ') : ''));
      for (const r of x.rs) console.log('   ' + String(r.t0).padStart(7) + 's 起點 ' + String(r.u).padStart(3) + '  確認 ' + (r.acc == null ? '—' : fmt(r.acc, 2) + 's').padEnd(7) + ' ' + (r.via || '').padEnd(8) + ' 到位 ' + (r.lock == null ? '—' : fmt(r.lock, 2) + 's') + '  過頭 ' + fmt(r.over, 0) + 'px');
      if (arg('--emit')) { fs.mkdirSync(arg('--emit'), { recursive: true }); fs.writeFileSync(path.join(arg('--emit'), run.name + '.case.json'), JSON.stringify(AL.toCase(run, res))); } }
    const v = k => all.map(r => r[k]).filter(z => z != null).sort((a, b) => a - b), md = a => a.length ? a[Math.floor(a.length / 2)] : null;
    console.log('合計 ' + all.length + ' 次：確認 ' + v('acc').length + ' 次（中位 ' + fmt(md(v('acc')), 2) + 's、合計 ' + fmt(v('acc').reduce((a, b) => a + b, 0), 1) + 's）、到位 ' + v('lock').length + ' 次（中位 ' + fmt(md(v('lock')), 2) + 's、合計 ' + fmt(v('lock').reduce((a, b) => a + b, 0), 1) + 's）、過頭合計 ' + fmt(v('over').reduce((a, b) => a + b, 0), 0) + 'px'); }
  else if (process.argv.includes('--restate')) { const V = require(path.resolve(arg('--impl') || path.join(__dirname, '..', 'desktop', 'reel', 'vofollow.js'))); for (const src of ['log', 'wav']) { const x = restateStats(V, src); console.log(src.padEnd(4) + x.rs.map((r, i) => '重講' + (i + 1) + '：確認 ' + fmt(r.acc, 2) + 's（' + r.via + '）捲過頭 ' + fmt(r.over) + 'px 到位 ' + fmt(r.lock, 2) + 's').join('｜') + '｜其他往回／跳 ' + x.others + '｜結尾 ' + x.endPos + '/' + x.n); } }
  else if (process.argv.includes('--restate2')) { const V = require(path.resolve(arg('--impl') || path.join(__dirname, '..', 'desktop', 'reel', 'vofollow.js'))); for (const src of ['log', 'w1209', 'w1106']) { const x = restate2(V, src); console.log(src.padEnd(6) + '其他往回／跳 ' + x.others.length + (x.others.length ? '（' + x.others.join('、') + '）' : '') + '｜結尾 ' + x.endPos + '/' + x.n); for (const r of x.rs) console.log('  ' + fmt(r.t0, 2).padStart(6) + 's ' + String(r.from).padStart(3) + '→' + String(r.u).padStart(3) + '：確認 ' + fmt(r.acc, 2) + 's' + (r.via ? '（' + r.via + '）' : '') + ' 捲過頭 ' + fmt(r.over) + 'px 到位 ' + fmt(r.lock, 2) + 's'); } }
  else if (process.argv.includes('--font')) {   /* vopad：--font [--impl 檔] [--opt '{…}']；不給 --opt＝對照「不連動」與目前預設 */
    const V = require(path.resolve(arg('--impl') || path.join(__dirname, '..', 'desktop', 'reel', 'vofollow.js'))), FX = JSON.parse(fs.readFileSync(FIX, 'utf8')), sets = arg('--opt') ? [['--opt', JSON.parse(arg('--opt'))]] : [['不連動', { visOn: false }], ['連動', {}]];
    for (const [g, G] of Object.entries(FONTS)) for (const [n, opt] of sets) { const x = fontStats(V, FX, G, opt); console.log(g + '（' + G.rows + ' 排×' + G.cols + ' 字）' + n.padEnd(4) + ' 停推 ' + x.offN + ' 字｜跑出畫面 上 ' + fmt(x.up, 1) + 's／下 ' + fmt(x.dn, 1) + 's（作者重講 ' + fmt(x.nickHid, 2) + 's）｜頓 ' + x.stallN + ' 次 ' + fmt(x.stallS, 1) + 's｜誤停（順念）' + x.falseN + ' 次 ' + fmt(x.falseS, 1) + 's、加 10% 錯字 ' + x.noiseN + ' 次｜稿外又走 ' + fmt(x.adlib, 1) + ' 字｜誤回 ' + x.backFalse + '｜誤差 p90 ' + fmt(x.errP90, 1) + ' 字｜作者確認 ' + x.nickAcc + '/' + x.nickN + ' 中位 ' + fmt(x.nickMed, 2) + 's'); } }
  else if (process.argv.includes('--vis')) {   /* vonext2 基3：實錄 16 次重講的「字不在看得到範圍內」秒數（--N 3|4|5 行、--f 閱讀線位置、--opt '{"openDamp":0.5}'、--impl 檔） */
    const V = require(path.resolve(arg('--impl') || path.join(__dirname, '..', 'desktop', 'reel', 'vofollow.js'))), G = Object.assign({ N: +(arg('--N') || VIS.N), f: +(arg('--f') || VIS.f) }, arg('--L') ? { L: +arg('--L') } : {}), opt = arg('--opt') ? JSON.parse(arg('--opt')) : null, rows = restateVis(V, opt, G);
    for (const r of rows) console.log(r.src.padEnd(9) + String(r.t0).padStart(7) + 's  看不到 ' + fmt(r.hid, 2) + 's  不舒適 ' + fmt(r.off, 2) + 's  字在閱讀線上方最遠 ' + fmt(r.up, 0) + 'px（' + fmt(r.up / r.L, 1) + ' 行）／下方 ' + fmt(r.down, 0) + 'px');
    const au = rows.filter(r => r.src !== '1130log' && r.src !== '1130blog'), sum = (a, k) => a.reduce((x, y) => x + y[k], 0); console.log('音軌重辨識 ' + au.length + ' 次：看不到合計 ' + fmt(sum(au, 'hid'), 2) + 's（' + au.filter(r => r.hid > 0).length + ' 次有）、不舒適合計 ' + fmt(sum(au, 'off'), 2) + 's（' + au.filter(r => r.off > 0).length + ' 次有）；幾何 N=' + G.N + ' 行、閱讀線 ' + G.f + '、行高＝夾具實際（1130 約 43px、1130b 約 73px）'); }
  else if (arg('--replay')) replayLog(require(path.resolve(arg('--impl') || path.join(__dirname, '..', 'desktop', 'reel', 'vofollow.js'))), JSON.parse(fs.readFileSync(arg('--replay'), 'utf8')));
  else if (arg('--wav')) { const f = process.argv[process.argv.indexOf('--wav') + 2]; writeWav(f, scenarioPcm(arg('--wav')).pcm); console.log('→ ' + f); }
  else if (process.argv.includes('--synth')) synth(arg('--synth') && !arg('--synth').startsWith('--') ? arg('--synth').split(',') : null).catch(e => { console.error(String(e && e.stack || e)); process.exit(1); });
  else if (process.argv.includes('--noise')) { const V = require(path.resolve(arg('--impl') || path.join(__dirname, '..', 'desktop', 'reel', 'vofollow.js'))), FX = JSON.parse(fs.readFileSync(FIX, 'utf8')), seeds = +(arg('--seeds') || 30);
    const burst = process.argv.includes('--burst'); for (const name of (arg('--only') || 'recipe,recipex,recipe2,read,punct').split(',')) for (const r of [0.1, 0.2, 0.3]) { const x = jumpStats(V, FX, name, r, seeds, null, burst); console.log(name.padEnd(8), (burst ? '整詞' : '單字') + '辨識錯誤率 ' + (r * 100) + '%：' + seeds + ' 輪裡 ' + x.runs + ' 輪有誤跳；跳到錯的地方 ' + x.jump + ' 次（另有 ' + x.recover + ' 次是卡住後跳回正確位置）、位置超前 >10 字 ' + x.ahead + ' 輪、畫面往回 ' + x.back + ' 次；誤差 p90 中位 ' + fmt(x.errP90) + ' 字'); } }
  else { const V = require(path.resolve(arg('--impl') || path.join(__dirname, '..', 'desktop', 'reel', 'vofollow.js'))), FX = JSON.parse(fs.readFileSync(FIX, 'utf8')), rows = report(V, FX, arg('--only'));
    if (process.argv.includes('--json')) console.log(JSON.stringify(rows.map(r => { const m = Object.assign({}, r.m); delete m.tr; delete m.F; return { name: r.name, m }; }))); }
}
