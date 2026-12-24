/* vofollow.js —— 提詞稿「跟著我講」（B2 原型 2026-11-25；vf2 細緻化 2026-11-28）。純邏輯，瀏覽器與 node 共用（tests/test_vofollow.js、tests/vofollow_bench.js 重播辨識時間軸驗證）。
   輸入：講稿句子、辨識引擎給的「到目前為止的文字」（串流、每 0.6～1.3 秒才多 3～4 個字）、麥克風音量、（選用）每句在畫面上的 y；
   輸出：每個畫面的捲動位置 y（連續、速度不跳）＋講到第幾句／句內比例，shell.js 直接拿去捲。
   三層：
   1. 比對＝拼音模糊比對：稿與辨識結果都轉成無聲調拼音（簡繁都收；翹舌＝平舌、前後鼻音視為近音），辨識尾巴 K 個字對稿做 Sellers 近似子字串比對。
      符號（vf2）：阿拉伯數字照中文念法展開（60→六十、3,275→三千兩百七十五、5.2%→百分之五點二、2026 年→二零二六年、1/3→三分之一）；＋＝°～等換成念法；
      這些「念法不一定」的字＝軟字（念錯／沒念成本低），英文、$、括號、標點旁邊＝軟縫（多念幾個字成本低）——所以符號怎麼念都不會卡住。
   2. 位置＝辨識＋語速融合（vf2）：辨識確認的位置是階梯（一次跳 3～4 字），中間用「剛剛量到的語速」連續往前推（＝自動調速的固定速度捲動），
      每次確認再把差額交給彈簧慢慢吃掉。辨識落後照語速推最多 coastS 秒；停頓超過 pauseS 才停；新講的字連續對不上稿（稿外）就不再推。
   3. 畫面＝臨界阻尼彈簧＋速度前饋（在像素空間做，所以跳行、長短行、修正、回捲的速度都連續，不跳格不急停）；平常不倒退，確認「念回前面」才往回捲。
   沒照稿念的處理（策略表在 knowledge/評估_語音控制提詞_B2.md「vf2」節）：
     漏字／念錯字／加一兩個字＝比對本身吸收；加一串字、改說法＝對不上的那幾秒照語速推，對上後修正；
     跳句＝近處（往前 fwd 字）連兩次一致就跳、更遠（整份稿）用較嚴門檻連兩次一致；念回前面＝較嚴門檻＋連兩次一致＋至少再多對上 backNew 個字才往回（vf3：從句首／小句首重講＝新講 rsN 個字對得乾淨就退回；疑似重講先停推）；
     稿外即興＝新講 offN 個字都對不上就停止推進，講超過 lostS 秒＝lost（停在原處等），回到稿子（整份稿找）就重新對上。
   辨識失敗／沒元件＝呼叫端退回固定速度（本檔不管）。 */
(function (root) {
  'use strict';
  const PY = (typeof module !== 'undefined' && module.exports) ? require('./vopy.js') : (root.VOPY || {});
  const DIG = '零一二三四五六七八九';
  const split = p => { const m = /^(zh|ch|sh|[bpmfdtnlgkhjqxrzcsyw])?(.*)$/.exec(p); return [m[1] || '', m[2]]; };
  const nIni = i => (i === 'zh' ? 'z' : i === 'ch' ? 'c' : i === 'sh' ? 's' : i);                 // 翹舌＝平舌
  const nFin = f => f.replace(/ng$/, 'n').replace(/^(u|ü|v)e?$/, 'u');                            // 前後鼻音＝同；（簡化）
  /* 破音字：vopy.js 每個字只有一個讀音（pypinyin 的單字預設），常用詞裡的讀音常常不是它（大匙 chi、調味 tiao、切著 zhe、乾 gan、很長 chang…）。
     這裡補上其他常見讀音，比對時取最像的一個（第四輪：作者念「兩到三大匙」，辨識成「大池」，稿子的「匙」卻被當成 shi） */
  const ALT = { 匙: 'chi', 調: 'tiao', 调: 'tiao', 著: 'zhe zhao zhuo', 着: 'zhao zhuo', 還: 'huan', 还: 'huan', 重: 'chong', 長: 'chang', 长: 'chang', 行: 'hang', 得: 'dei', 乾: 'gan', 樂: 'yue', 乐: 'yue', 的: 'di', 地: 'de', 薄: 'bo', 血: 'xie', 熟: 'shou', 削: 'xiao',
    和: 'han huo', 朝: 'zhao', 都: 'du', 降: 'xiang', 強: 'jiang', 强: 'jiang', 便: 'pian', 了: 'liao', 大: 'dai', 會: 'kuai', 会: 'kuai', 覺: 'jiao', 觉: 'jiao', 說: 'shui', 说: 'shui', 給: 'ji', 给: 'ji', 色: 'shai', 參: 'shen can', 参: 'shen can', 差: 'chai ci cha',
    傳: 'zhuan chuan', 传: 'zhuan chuan', 彈: 'tan dan', 弹: 'tan dan', 落: 'la lao', 模: 'mu mo', 省: 'xing', 盛: 'cheng sheng', 校: 'jiao', 載: 'zai', 载: 'zai', 數: 'shuo shu', 数: 'shuo shu', 少: 'shao', 發: 'fa', 发: 'fa', 種: 'zhong', 种: 'zhong', 藏: 'zang', 率: 'lv shuai', 悶: 'men', 闷: 'men', 曲: 'qu', 當: 'dang', 当: 'dang', 卡: 'qia ka', 殼: 'qiao ke', 壳: 'qiao ke', 露: 'lou lu', 嚼: 'jiao jue', 炸: 'zha', 泡: 'pao', 奇: 'ji', 單: 'shan', 单: 'shan', 擔: 'dan', 担: 'dan', 樣: 'yang', 樹: 'shu' };
  const mkv = py => { const [i, f] = split(py); return { py, ini: nIni(i), fin: nFin(f) }; };
  const mku = (ch, extra) => { const py = PY[ch]; if (!py) return null; const u = Object.assign(mkv(py), extra); if (ALT[ch]) u.alt = ALT[ch].split(' ').filter(x => x !== py).map(mkv); return u; };
  /* 比對成本（集中在這裡）：GAP＝多念／少念一個字；SOFT＝軟字少念、軟縫多念；PUNCT＝標點處多念（語助詞）；SOFT_SUB＝軟字念成別的字的折扣 */
  const GAP = 0.8, SOFT = 0.3, PUNCT = 0.6, SOFT_SUB = 0.6, WILD = 0.3, WILD_STRICT = 0.5;   /* WILD＝英文佔位字配到任何字；驗新講的字（strict）時佔位字算 WILD_STRICT（vf3：稿上「PR 跟 FCP」的佔位字把重講的「一個小」吃掉，被當成往前一格） */
  /* 數字念法 */
  function read4(n) { let s = '', z = false; const u = ['千', '百', '十', ''], ds = [Math.floor(n / 1000), Math.floor(n / 100) % 10, Math.floor(n / 10) % 10, n % 10];
    for (let k = 0; k < 4; k++) { const d = ds[k]; if (!d) { if (s) z = true; continue; } if (z) { s += '零'; z = false; } s += (d === 2 && k < 2 ? '兩' : DIG[d]) + u[k]; } return s; }
  function card(str) { const n = parseInt(str, 10); if (!n) return '零'; const yi = Math.floor(n / 1e8), wan = Math.floor(n / 1e4) % 1e4, r = n % 1e4; let s = '';
    if (yi) s += read4(yi) + '億'; if (wan) s += (s && wan < 1000 ? '零' : '') + read4(wan) + '萬'; if (r) s += (s && r < 1000 ? '零' : '') + read4(r);
    return s.replace(/^一十/, '十').replace(/^二(?=[萬億])/, '兩'); }
  const digits = s => s.replace(/\d/g, d => DIG[+d]);
  const readNum = (int, frac, byDigit) => (byDigit || (int.length > 1 && int[0] === '0') || int.length > 12 ? digits(int) : card(int)) + (frac ? '點' + digits(frac) : '');
  const NUM = /(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?/y, LATIN = /[A-Za-z]+/y;
  const SYM = { '+': '加', '＋': '加', '=': '等於', '＝': '等於', '°': '度', '℃': '度', '×': '乘', '%': '百分之', '％': '百分之', '~': '到', '～': '到', '&': '和', '＆': '和' };
  const PUNCT_RE = /[，、。！？；：,.!?;:「」『』（）()《》〈〉【】[\]—…–\-"'“”‘’]/;
  /* 文字 → 單位 [{py, ini, fin, ce（這個字念完時在原文的字元位置）, soft, wild}]；回傳陣列另帶 .gap＝{第幾個單位之前: 多念成本}（軟縫／標點）。
     英文：稿子這邊每個字留佔位字（wild；縮寫一個字母一個、其餘約三個字母一個）——辨識不出英文，但念它要時間，佔位字讓位置與捲動照樣走過去；
     hyp＝true（辨識文字）時英文直接略過（small-ctc 的英文是 <unk>）。 */
  function units(text, hyp, en) {
    if (en) return unitsEn(text, hyp);
    const s = String(text || ''), out = [], gap = out.gap = {};
    const g = c => { const k = out.length; if (!(gap[k] <= c)) gap[k] = c; };
    const put = (str, a, b) => { const L = [...str]; g(SOFT); L.forEach((ch, k) => { const u = mku(ch, { ce: a + (b - a) * (k + 1) / L.length, soft: true }); if (u) out.push(u); }); g(SOFT); };
    for (let i = 0; i < s.length;) {
      const ch = s[i];
      if (ch >= '0' && ch <= '9') {
        NUM.lastIndex = i; const m = NUM.exec(s); let j = i + m[0].length; const int = m[1].replace(/,/g, ''), sp = /^\s*/.exec(s.slice(j, j + 3))[0].length;
        let rd = readNum(int, m[2], !m[2] && m[0].length === 4 && s[j + sp] === '年');                 // 四位數＋年＝逐位念
        if (s[j] === '%' || s[j] === '％') { rd = '百分之' + rd; j++; }
        else if (s[j] === '/' && !m[2] && int.length <= 2) { NUM.lastIndex = j + 1; const m2 = NUM.exec(s); if (m2 && !m2[2] && m2[1].length <= 2 && s[j + 1 + m2[0].length] !== '/') { rd = card(m2[1]) + '分之' + rd; j += 1 + m2[0].length; } }   // 1/3＝三分之一（日期 9/7/…不算）
        put(rd, i, j); i = j; continue;
      }
      if ((ch === '-' || ch === '–') && s[i - 1] >= '0' && s[i - 1] <= '9' && s[i + 1] >= '0' && s[i + 1] <= '9') { put('到', i, i + 1); i++; continue; }   // 6-8＝六到八
      if ((ch === '~' || ch === '～') && (/[~～]/.test(s[i - 1] || '') || /[~～啊啦喔哦耶欸呢吧嘛唷喲呀]/.test(s[i - 1] || ' ') || /[~～]/.test(s[i + 1] || '') || !/^\s*[0-9A-Za-z\u3400-\u9fff$]/.test(s.slice(i + 1, i + 4)))) { g(SOFT); i++; continue; }   /* vofar：拉長音的～（啊～～、好～）不念「到」 */
      if (SYM[ch]) { put(SYM[ch], i, i + 1); i++; continue; }
      if ((ch >= 'A' && ch <= 'Z') || (ch >= 'a' && ch <= 'z')) { LATIN.lastIndex = i; const w = LATIN.exec(s)[0], n = hyp ? 0 : /^[A-Z]{1,5}$/.test(w) ? w.length : Math.ceil(w.length / 3);
        g(SOFT); for (let k = 0; k < n; k++) out.push({ py: '*', ini: '*', fin: '*', ce: i + w.length * (k + 1) / n, soft: true, wild: true }); g(SOFT); i += w.length; continue; }
      const u = mku(ch, { ce: i + 1, soft: !hyp && /[啊啦喔哦耶欸呀唷喲]/.test(ch) && /^(?:$|[~～，。！？…、,.!?\s])/.test(s.slice(i + 1, i + 2)) });   /* vofar：句尾語助詞（啊～、啦。）常常不念或辨識不出來＝軟字 */
      if (u) out.push(u);
      else if (PUNCT_RE.test(ch)) g(PUNCT); else if (ch > ' ') g(SOFT);                              // 其他符號（$ # @ / 沒收的字）＝軟縫
      i++;
    }
    return out;
  }
  /* asrlang：英文稿（中英模型）＝一個單字一個單位，拼法相近算近似。數字念法不一定：稿子這邊留佔位字（wild）；辨識這邊照收。 */
  const WORD_EN = /[A-Za-zÀ-ɏ]+(?:['’][A-Za-z]+)*|\d+(?:[.,]\d+)*/y;
  function unitsEn(text, hyp) {
    const s = String(text || ''), out = [], gap = out.gap = {};
    const g = c => { const k = out.length; if (!(gap[k] <= c)) gap[k] = c; };
    for (let i = 0; i < s.length;) {
      WORD_EN.lastIndex = i; const m = WORD_EN.exec(s);
      if (!m) { if (PUNCT_RE.test(s[i])) g(PUNCT); else if (s[i] > ' ') g(SOFT); i++; continue; }
      const w = m[0].toLowerCase().replace(/['’]/g, ''), ce = i + m[0].length;
      if (!hyp && /^\d/.test(w)) { g(SOFT); out.push({ py: '*', ini: '*', fin: '*', ce, soft: true, wild: true }); g(SOFT); }
      else out.push({ py: w, ini: '', fin: '', w: true, ce, soft: false });
      i = ce;
    }
    return out;
  }
  function lev(a, b) { let p = Array.from({ length: b.length + 1 }, (_, j) => j); for (let i = 1; i <= a.length; i++) { const c = [i]; for (let j = 1; j <= b.length; j++) c[j] = Math.min(p[j] + 1, c[j - 1] + 1, p[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1)); p = c; } return p[b.length]; }
  function subW(x, y) {
    if (x === y) return 0; const lo = Math.min(x.length, y.length), hi = Math.max(x.length, y.length);
    if (lo >= 3 && (x.startsWith(y) || y.startsWith(x))) return 0.25;                  // 串流尾巴的半個字、字尾變化
    if (lo < 3 || lo < hi * 0.5) return 1;
    const r = lev(x, y) / hi; return r <= 0.25 ? 0.25 : r <= 0.45 ? 0.6 : 1;
  }
  /* 兩個單位的替換成本：同音 0；同近音 0.25；聲母或韻母同 0.6；不同 1 */
  function sub1(a, b) { if (a.py === b.py) return 0; if (a.w || b.w) return a.w && b.w ? subW(a.py, b.py) : 1; const si = a.ini === b.ini, sf = a.fin === b.fin; return si && sf ? 0.25 : si || sf ? 0.6 : 1; }
  function sub(a, b) { let c = sub1(a, b); if (c && (a.alt || b.alt)) { const A = a.alt ? [a].concat(a.alt) : [a], Bv = b.alt ? [b].concat(b.alt) : [b]; for (const x of A) for (const y of Bv) { const d = sub1(x, y); if (d < c) c = d; } } return c; }   /* 破音字取最像的讀音 */
  /* 講稿 → { units, sent:[{a,b,len}]（每句在 units 的起訖、原文字數）, ins（每個單位邊界多念一個字的成本）, n } */
  function makeScript(sentences, en) {
    const us = [], sent = [], G = {}, cl = []; const low = (k, c) => { if (!(G[k] <= c)) G[k] = c; };
    for (const s of sentences) { const a = us.length, u = units(s, false, en); cl.push(a); for (const k in u.gap) { low(a + +k, u.gap[k]); if (u.gap[k] === PUNCT && +k > 0 && +k < u.length) cl.push(a + +k); } for (const x of u) us.push(x); low(a, PUNCT); sent.push({ a, b: us.length, len: String(s || '').length }); }
    const n = us.length, ins = new Float32Array(n + 1); for (let k = 0; k <= n; k++) ins[k] = Math.min(G[k] != null ? G[k] : GAP, (k > 0 && us[k - 1].soft) || (k < n && us[k].soft) ? SOFT : GAP);
    return { units: us, sent, ins, insH: new Float32Array(n + 1).fill(GAP), n, cl };   /* cl＝句首與小句首（標點後）的單位位置：重講幾乎都從這裡開始 */
  }
  /* Sellers：tail（辨識尾巴）對 script.units[lo,hi) 的近似子字串比對，起點自由；只看終點 ≥ endLo 的；回傳分數（平均成本＋lam×離預期位置）最低的終點 */
  function costs(tail, S, lo, hi, strict) {   /* → c[j]＝tail 配到終點 lo+j 的平均成本（j=1..hi-lo）。strict＝多念的字一律算全價（不因為旁邊是數字／符號／標點就便宜）：驗「新講的字」用，
                                               不然對不上的新字會被稿子裡的軟縫便宜吸收，看起來像對上了（第四輪：清單稿每行開頭的編號、數字把回念的字吃掉，位置一格一格往前） */
    const INS = strict ? S.insH : S.ins, WC = strict === 'w' ? WILD_STRICT : WILD;   /* strict＝'w'：另外佔位字算 WILD_STRICT（只用在「往前接受」的驗證） */
    const K = tail.length, W = hi - lo; if (K < 1 || W < 1) return null;
    let prev = new Float32Array(W + 1), cur = new Float32Array(W + 1);                              // prev[j]＝tail 前 i 字配到 script[lo..lo+j) 的最小成本
    for (let i = 1; i <= K; i++) {
      cur[0] = prev[0] + INS[lo];
      for (let j = 1; j <= W; j++) { const u = S.units[lo + j - 1], c = u.wild ? WC : sub(tail[i - 1], u) * (u.soft ? SOFT_SUB : 1); cur[j] = Math.min(prev[j - 1] + c, prev[j] + INS[lo + j], cur[j - 1] + (u.soft ? SOFT : GAP)); }
      const t = prev; prev = cur; cur = t;
    }
    for (let j = 0; j <= W; j++) prev[j] /= K; return prev;
  }
  function match(tail, S, lo, hi, expect, lam, endLo, strict) {
    const c = costs(tail, S, lo, hi, strict); if (!c) return null;
    let best = null; for (let j = Math.max(1, (endLo || 0) - lo); j < c.length; j++) { const sc = c[j] + lam * Math.abs(lo + j - expect); if (!best || sc < best.sc) best = { end: lo + j, cost: c[j], sc }; }
    return best;
  }
  /* 整份稿找最像的地方，並回報「第二像的別處」差多少（同一個名詞／句型出現很多次的稿：好幾個地方一樣像＝不能跳）。sep＝離最佳點多遠才算別處 */
  function matchUnique(tail, S, lo, ref, sep, strict) {
    const c = costs(tail, S, lo, S.n, strict); if (!c) return null; let b = 0;
    for (let j = 1; j < c.length; j++) if (!b || c[j] < c[b] - 1e-6 || (Math.abs(c[j] - c[b]) <= 1e-6 && Math.abs(lo + j - ref) < Math.abs(lo + b - ref))) b = j;
    let second = 9; for (let j = 1; j < c.length; j++) if (Math.abs(j - b) > sep && c[j] < second) second = c[j];
    return { end: lo + b, cost: c[b], margin: second - c[b] };
  }
  /* 閱讀線＝正在念的字停在讀稿區高度的幾成處（從上算；作者 12/03 盲選 vonext2：35%→45%）。全部只認這一個數字：shell.js（開錄第一行、手動捲動接回、跳段、閒置捲稿、底部留白）與下面的 visF */
  const READ_LINE = 0.45;
  /* 參數（全部在這裡，都有預設；shell 只傳 rate0） */
  const DEF = {
    /* 比對 */ K: 8, minK: 3, accept: 0.42, acceptStrict: 0.5, lam: 0.004, jump: 18,                                    // 尾巴字數、最少字數、接受的平均成本、離預期位置的懲罰、目前位置往前幾字內＝局部視窗（直接接受；以外一律當候選）
    newAccept: 0.4, fresh: 5, freshAccept: 0.2, altAccept: 0.3, altK: 12, candTol: 4, confirmN: 2,    // 新講的那幾個字自己也要對得上（不能靠尾巴前半段的舊字撐過門檻）；剛岔開時只拿新講的字比（≥fresh 字、門檻較嚴）；局部視窗以外的門檻、最多拿幾個字比；候選要連 confirmN 次一致（差 ≤candTol 字）
    behind: 12, behindTie: 0.03, uniq: 0.15, freshUniq: 0.25, nearBack: 150, nearFwd: 60, farConfirm: 3, evMax: 16, evN: 7, evFarN: 9, evAccept: 0.3, evUniq: 0.2,                            // 位置超前的判斷：往回幾字內、成本差多少內算一樣好；候選要比「第二像的別處」好這麼多才算（同名詞多次出現＝好幾處一樣像＝不跳）；往回 nearBack／往前 nearFwd 字以外＝遠處，要連 farConfirm 次一致；新講的字（最多 evMax 個）連續 evN 字（遠處 evFarN 字）對在同一處、成本 ≤evAccept、比別處好 evUniq＝直接接受
    /* 回捲 */ backOn: true, backMin: 4, backNew: 2, backOmega: 7, rsN: 5, rsAccept: 0.15, rsUniq: 0.2, rsTol: 2, susN: 3,                                                  // 念回前面可關；往回 ≤backMin 字不捲（口吃、重念半句：只是不再往前推）；確認回捲前至少再多對上 backNew 個新字；
                                                                                                     // vf3 重講：新講的字 ≥rsN 個、從句首／小句首（差 ≤rsTol 字）開始、成本 ≤rsAccept、比別處好 rsUniq＝直接退回；新講 ≥susN 個字往前對不上、往後對得上（≤freshAccept）＝疑似重講，先停推
    /* vf5 平行候選（作者 12/01「跟著念的同時，在上下範圍內找接近的詞，信心夠就直接跳行／退回重講」）：門檻與範圍都在這一行 */
    scOn: true, scUp: 3, scDn: 5, scMin: 4, scAccept: 0.2, scUniq: 0.15, scConf: 5, scTc: 1, scTcTol: 3, scPre: 3,   // 目前句往上 scUp 句、往下 scDn 句內的句首／小句首都當候選；新講的字（可去掉開頭幾個）從候選起點連續對上 ≥scMin 字、平均成本 ≤scAccept、比範圍內第二像的地方好 scUniq；
    scLines: 5,   // vofar：畫面行範圍＝目前位置往上、往下各 scLines 行內的所有句首／小句首也是快候選（0＝只用句數）；超出 scUp／scDn 句的那些照遠處錨點的規矩（唯一性跟整份稿比：行範圍直接併進近處，同句型稿的雜訊誤跳會從 0 變多）
    fwdSlack: 0,   // 跟著走時一次最多往前「新講字數＋fwdSlack」字（0＝不限，到 jump 為止）
    /* vofar 遠處固定錨點（作者 12/02「最後一行念第一行」）：全稿開頭、每段開頭（paras＝段首的句號碼；沒給或只有一段＝每 paraN 句一個）、上一次跳離的地方——範圍外也用快門檻；唯一性改成跟「整份稿」比 */
    farOn: true, paras: null, paraN: 4, farMin: 4, farAccept: 0.23, farUniq: 0.15, farConf: 4, farCut: 1, farQuiet: 0,   // farCut＝辨識最新的 1 個字可以先不算（串流尾巴常是還對不上的字／多念的字）；farQuiet＝1：只在上次對上之後有停頓再開口才看遠處
                                                                                                     // 信心＝有效命中字數（字數×(1−平均成本)）＋時間一致（這幾個字剛好是最近一次開口後講的，差 ≤scTcTol 字）加 scTc；信心 ≥scConf＝直接跳（往前跳行／退回重講），不到照常跟隨
    /* 長錄音 */ tailChars: 900, tailSlack: 300,   // 送進比對的辨識文字只留最近 tailChars 字（0＝整串）；超過 tailChars＋tailSlack 才把切點往前移（Clio 用 900）
    /* 狀態 */ lostS: 2.5, offN0: 0, offN: 4, coastS: 2, startCoast: 3, pauseS: 0.6, endHold: 0.15, endSlack: 1.5, vadHang: 0.45, vadTh: 0.02,   // 講超過 lostS 秒且新講 offN 字都對不上＝lost；對不上 offN0→offN 個字之間推進力道線性降到 0；辨識沒更新最多照語速推 coastS 秒（開錄後、或手動改位置後還沒對上過＝最多 startCoast 個字：雜音不會把那一行推走）；安靜超過 pauseS 秒才停；安靜 endHold 秒後不推過句尾（已過句尾 endSlack 字內算還在上一句）
    /* vopad 停推跟字級連動（作者 12/03）：看得到的字越少越早停。V＝閱讀線以上放得下幾個字（visF×可見行數×每行字數；setGeom 第三個參數，沒給＝照上面固定值）；V ≥ visRef＝不變，往下按比例縮停推字數 offN（推進力道降到 0 的斜率跟著變陡），最低 offN×visOffFrac */
    visOn: true, visF: READ_LINE, visRef: 18, visOffFrac: 0.625,
    /* 語速 */ rate0: 4.5, rateMin: 1.5, rateMax: 9, rateWin: 6, rateMinS: 1.5, rateK: 0.35, lat: 0.3, innovKeep: 0.6, innovDead: 2, innovTau: 1, // 起始語速（字／秒，shell 用速度拉桿換算）、上下限、量語速的視窗（講話秒數）、至少量幾秒才採用、更新比例；辨識確認時落後講話的秒數
    /* 捲動 */ omega: 4, easeTau: 0.2, gateTau: 0.15, geomSmooth: 6 };                               // 彈簧角頻率（rad/s；大＝跟得緊、小＝更滑）；目標先過一層緩入（秒；修正、跳句、回捲的起步不突然）；推進力道開關的平滑時間；版面前後各取幾個字平均
  const DEF_EN = { visRef: 10, rate0: 2.5, rateMin: 0.8, rateMax: 4.5, innovDead: 1, geomSmooth: 3 };   /* asrlang：英文＝以單字為單位，語速是字（word）／秒 */
  /* vopad：中文「高準確」模型（中英雙語 160ms：約 0.2 秒出一次字、一次 1 個字左右；標準模型約 0.64 秒一次 2～3 字）用的參數。跟標準不同的原因：誤往回大多是「一次往前跳太遠→再退回」（fwdSlack 擋）；
     一次只多一個字，對不上 3 個就停推（offN）；錯字少，遠處錨點 3 個字就可以看（farMin／farConf，另收緊 farAccept）。量法與數字見 內部開發報告 */
  const DEF_HI = { accept: 0.38, offN: 3, visOffFrac: 0.8, fwdSlack: 3, farMin: 3, farConf: 3, farAccept: 0.18 };
  function Follower(sentences, opt) {
    const en = !!(opt && opt.lang === 'en'), o = this.o = Object.assign({}, DEF, en ? DEF_EN : opt && opt.hi ? DEF_HI : {}, opt || {}); this.en = en; this.S = makeScript(sentences, en);
    this.pos = 0; this.left = null; this.conf = 0; this.rate = o.rate0; this.lastMatchT = null; this.lastHypT = -1e9; this.lastLevelT = -1e9; this.cand = null; this.lost = false; this.hypN = 0; this.un = 0; this.t = null; this.startT = null; this.evs = [];
    this.spT = 0; this.off = 0; this.hypBase = 0; this.hypAcc = 0; this.confirmed = false; this.lastS = 0; this.onT = -1e9; this.bnd = null; this.samples = []; this.comp = 0; this.A = 0; this.g = 0; this.y = 0; this.v = 0; this.yF = 0; this.backing = false; this.kk = 0; this.hT = []; this.setGeom(null);
  }
  const P = Follower.prototype;
  /* vofar：遠處固定錨點（單位位置）＝全稿開頭＋每段開頭＋上一次跳離的地方（那裡所在的小句首與跳離點本身） */
  P._farAnchors = function () {
    const o = this.o, S = this.S, N = S.sent.length;
    if (!this.farBase) { let p = (o.paras || []).filter(i => i > 0 && i < N); if (!p.length) { p = []; for (let i = o.paraN; o.paraN > 0 && i < N; i += o.paraN) p.push(i); } this.farBase = N ? [0].concat(p.map(i => S.sent[i].a)) : []; }
    if (this.left == null || this.left >= S.n) return this.farBase;
    let c = 0; for (const a of S.cl) if (a <= this.left && a > c) c = a; return [...new Set(this.farBase.concat([c, this.left]))];
  };
  /* 版面：tops＝每句上緣的 y（最後多一個＝稿尾），shell 量 DOM 給；沒給＝用字數當 y（測試）。換版面時畫面位置照「講到哪」換算過去 */
  P.setGeom = function (tops, lh, view) {   /* view＝{ cols: 每行幾個字, rows: 看得到幾行 }（選填） */
    { const o = this.o; if (view !== undefined || !this.stop) { const Vc = o.visOn && view && view.cols > 0 && view.rows > 0 ? o.visF * view.rows * view.cols : 0, k = Vc ? Math.min(1, Vc / o.visRef) : 1, offN = o.offN * Math.max(k, Math.min(1, o.visOffFrac));
      this.stop = { V: Vc, offN: k < 1 ? offN : o.offN, offN0: Math.min(o.offN0, offN - 0.5) }; } }
    if (tops) { let m = 0; for (let i = 1; i < tops.length; i++) { const d = tops[i] - tops[i - 1]; if (d > 0 && (!m || d < m)) m = d; } this.lh = +lh > 0 ? +lh : m; } else this.lh = 14;
    const S = this.S, n = S.n, N = S.sent.length, had = !!this.Yb, u = had ? this._inv(this.y).u : 0, T = this.tops = new Float64Array(N + 1);
    for (let i = 0; i <= N; i++) T[i] = tops ? +tops[Math.min(i, tops.length - 1)] || 0 : i < N ? S.sent[i].a : n;
    const Y = this.Yb = new Float64Array(n + 1).fill(NaN);
    for (let i = 0; i < N; i++) { const s = S.sent[i], sp = T[i + 1] - T[i]; if (isNaN(Y[s.a])) Y[s.a] = T[i]; for (let k = s.a + 1; k < s.b; k++) Y[k] = T[i] + (s.len ? Math.min(1, S.units[k - 1].ce / s.len) : 0) * sp; }
    Y[n] = T[N]; if (isNaN(Y[0])) Y[0] = 0; this.Yr = Y.slice(); this.eps = tops ? 0.5 : 0.05; this.kk = 0;
    { const h = Math.max(0, this.o.geomSmooth | 0), R = Y.slice(); for (let k = 1; k < n; k++) { const w = Math.min(h, k, n - k); let a = 0; for (let j = k - w; j <= k + w; j++) a += R[j]; Y[k] = a / (2 * w + 1); } }   // 短行一行只有幾個字、長行十幾個：照原樣捲速度會忽快忽慢，前後各 geomSmooth 個字取平均（稿子是已知的，可以往前看）
    this.y = had ? this._Y(u) : Y[0]; this.v = 0; this.yF = this.y;
  };
  P._Y = function (u) { const Y = this.Yb, n = this.S.n; if (u <= 0) return Y[0]; if (u >= n) return Y[n]; const k = Math.floor(u); return Y[k] + (Y[k + 1] - Y[k]) * (u - k); };
  P._slope = function (u) { const Y = this.Yb, n = this.S.n; if (!n) return 0; const k = Math.max(0, Math.min(n - 1, Math.floor(u))); return Y[k + 1] - Y[k]; };
  P._inv = function (y) {   /* y → { u（字單位，浮點）, i（第幾句）, f（句內比例） } */
    const Y = this.Yb, T = this.tops, n = this.S.n, N = this.S.sent.length; let k = Math.max(0, Math.min(n - 1, this.kk)); while (k > 0 && Y[k] > y) k--; while (k < n - 1 && Y[k + 1] <= y) k++; this.kk = k;
    const u = n ? Math.max(0, Math.min(n, k + (Y[k + 1] > Y[k] ? (y - Y[k]) / (Y[k + 1] - Y[k]) : 0))) : 0; let i = 0; while (i < N - 1 && y >= T[i + 1]) i++;
    return { u, i, f: N && T[i + 1] > T[i] ? Math.max(0, Math.min(1, (y - T[i]) / (T[i + 1] - T[i]))) : 0 };
  };
  /* 麥克風音量（0..1 峰值）；呼叫端每個畫面餵一次。語音活動＝最近 vadHang 秒內超過門檻 */
  P.level = function (lv, t) { if (lv >= this.o.vadTh) { if (t - this.lastLevelT > this.o.pauseS) this.onT = t; this.lastLevelT = t; } };   /* onT＝這一輪開口的時間 */
  P.speaking = function (t) { return t - this.lastLevelT <= this.o.vadHang; };
  /* 接受一個比對結果。kind：fwd＝往前（一般）／jump＝往前大跳／back＝念回前面 */
  P._accept = function (m, t, kind, via) {
    const o = this.o, from = this.pos, dp = m.end - from, ds = this.spT - this.lastS; this.pos = m.end; this.lastS = this.spT; this.evs.push({ t, from, to: m.end, kind, via: via || '', cost: +m.cost.toFixed(2), margin: m.margin == null ? null : +m.margin.toFixed(2) });
    if (kind !== 'fwd') this.left = from;                                                          // vofar：跳離的地方留著當錨點（跳回去接著念）
    if (kind === 'fwd') {                                                                          // 語速（字／秒）＝最近 rateWin 秒「照語速推的時間」內確認前進的字數；離譜的一段（卡住重念、漏一大段）不算
      const q = this.samples, r = ds > 0.15 ? dp / ds : 0; if (r > 0.4 * this.rate && r < 2.5 * this.rate) { q.push({ dp, ds }); let P_ = 0, T = 0; for (const x of q) { P_ += x.dp; T += x.ds; } while (q.length > 1 && T - q[0].ds >= o.rateWin) { P_ -= q[0].dp; T -= q[0].ds; q.shift(); }
        if (T >= o.rateMinS) this.rate += (Math.max(o.rateMin, Math.min(o.rateMax, P_ / T)) - this.rate) * o.rateK; }
    } else { this.bnd = null; if (kind === 'back') this.backing = true; }
    const pred = from + this.comp + this.A + this.off;                                              // 確認前估的「現在講到哪」
    this.conf = 1 - m.cost; this.lastMatchT = this.accT = t; this.lost = false; this.un = 0; this.cand = null; this.sus = false; this.confirmed = true; this.hypAcc = this.accN = this.hypN; this.A = 0;
    this.comp = this.rate * Math.max(0, Math.min(o.lat, o.lat - (t - this.lastLevelT)));
    { const d = pred - (this.pos + this.comp); this.off = kind === 'fwd' ? Math.max(-o.innovDead, Math.min(o.innovDead, d)) * o.innovKeep : 0; }   // 辨識一次吐 3～4 個字，確認位置跟估計差一兩個字是常態（不是真的差）：小差額只修一部分，其餘留著在 innovTau 秒內慢慢收掉           // 辨識確認的是 lat 秒前講的：還在講就往前補，已經停了就不補
    return true;
  };
  /* 大跳／回頭的候選：要連 confirmN 次一致；往回另外要「候選出現後又多講了 backNew 個字還對得上」，一兩個誤認字拉不回去 */
  P._propose = function (m) {
    const o = this.o, c = this.cand, pos = this.pos;
    if (c && Math.abs(m.end - c.end) <= o.candTol) { c.n++; c.end = m.end; } else this.cand = { end: m.end, n: 1, h0: this.hypN };
    const k = this.cand, far = m.end < pos - o.nearBack || m.end > pos + o.nearFwd;
    return k.n >= (far ? o.farConfirm : o.confirmN) && (m.end >= pos || this.hypN - k.h0 >= o.backNew) ? k : null;
  };
  /* 長錄音：只拿最近 tailChars 字去轉單位（整串每筆都轉，錄越久越慢：30 分鐘在軌比對 後÷前 4.4×）。切掉的前綴轉成幾個單位記在 dropU，
     單位索引仍是「整串的絕對位置」（前面補空位），所以 hypN／hypAcc／accN／hT／候選位置全都不用換算、軌跡跟整串一模一樣（只要比對只看最近幾百字，現有參數 evMax＝16 字、K＝8 字都遠小於視窗）。
     切點只在文字超過 tailChars＋tailSlack 時才前移（不是每筆都動）、且切在漢字邊界（不切斷數字／英文詞） */
  P._tailUnits = function (text) {
    const o = this.o, s = String(text || ''), W = o.tailChars | 0;
    if (!(W > 0)) return units(s, true, this.en);
    if (s.length < (this.cutC || 0)) { this.cutC = 0; this.dropU = 0; this.pad = []; }                                  // 文字變短＝辨識重來：從頭
    if (s.length - (this.cutC || 0) > W + o.tailSlack) { let c = s.length - W; while (c < s.length && !(this.en ? /\s/ : /[\u3400-\u9fff]/).test(s[c])) c++; if (c > (this.cutC || 0)) { this.dropU = (this.dropU || 0) + units(s.slice(this.cutC || 0, c), true, this.en).length; this.cutC = c; } }
    const tu = units(s.slice(this.cutC || 0), true, this.en); if (!this.dropU) return tu;
    if (!this.pad || this.pad.length !== this.dropU) this.pad = new Array(this.dropU).fill(null);
    return this.pad.concat(tu);
  };
  /* 辨識的部分結果（到目前為止整串文字）。回傳是否接受了新位置 */
  P.hyp = function (text, t) {
    const o = this.o, S = this.S, hu = this._tailUnits(text), n = hu.length, dn = n - this.hypN, base = Math.min(this.hypBase, n); this.hypN = n; { const h = this.hT; h.length = Math.min(h.length, n); while (h.length < n) h.push(t); }
    if (dn) this.lastHypT = t; this.un = Math.max(0, Math.min(n - base, this.un + dn)); if (this.cand && dn > 0) this.cand.end += dn;   // 候選位置跟著新講的字數往前
    if (n - base < o.minK || !S.n) return false;                                                    // base＝手動改位置（seek）時已經辨識出來的字數：那之前講的不算
    const K = Math.min(o.K, n - base), tail = hu.slice(-K), need = Math.min(1, o.accept * (K < 5 ? 0.8 : 1)), pos = this.pos, un = this.un, exp = pos + un;
    const fresh = un >= o.fresh && un < K ? hu.slice(-un) : null;                                    // 剛岔開（漏一段）：整條尾巴跨在岔點上對不到，只拿新講的字比
    const eLo = Math.max(0, pos - o.backMin), nHi = Math.min(S.n, pos + o.jump + 2);
    /* 1. 局部視窗（目前位置往前 jump 字）優先：對得上就直接接受。位置沒前進的不算對上（辨識多了字卻停在原地＝口吃／重念／稿外：讓「對不上的字數」累積，推進會自己停） */
    let m = match(tail, S, Math.max(0, eLo - K), nHi, exp, o.lam, pos + 1); if (m && m.cost > need) m = null;
    if (m) { const ms = match(tail, S, Math.max(0, eLo - K), nHi, m.end, o.lam, pos + 1, 'w'); if (!ms || ms.cost > o.acceptStrict) m = null; }   // 多念的字算全價再驗一次：整條尾巴都是對不上的字、只靠軟縫便宜吸收的不算
    /* 位置已經超前（真正在念的地方在目前位置「後面一點」）：往前找只會被前面長得像的句子接走（同名詞、同句型）。往回 behind 字內有一樣好的對法、而往前那個跳得比新講的字數還遠＝不接受往前，
       先原地等（不往前推）。落後 ≤backMin 字＝等講的人追上來就好；更後面＝可能在重念這一行，交給下面第 2 步用「新講的字」累積證據決定要不要往回（這裡不直接往回：單看尾巴 8 個字太容易錯） */
    /* vf5 平行候選：跟著目前位置比對的同時，拿「上次確認位置之後新講的字」在上下範圍內找（不用等第 1 步失敗、也不受原地等吃掉證據影響）；信心夠＝直接跳／退回 */
    const outS = x => x && (o.backOn || x.end >= eLo) && (x.end < pos - o.backMin || x.end > pos + o.jump), f0 = Math.max(base, n - o.evMax, (this.accN || 0) - o.scPre);   // 往前多拿 scPre 字：重講的第一、二個字常被「往前一格」接走（句尾＋句首長得像）
    const sc = o.scOn && n - f0 >= o.scMin ? this._scan(hu, f0, t, pos, outS) : null;
    let held = false;
    { const bh = match(tail, S, Math.max(0, pos - o.behind - K), pos, pos, 0, Math.max(1, pos - o.behind), true);   // 多念的字算全價（不然尾巴只要第一個字對在句尾、後面全是別的話，也會被句界的軟縫吸收成「還在這裡」）
      const bhNew = bh && bh.cost <= need && (un < 2 || un >= K || (x => x && x.cost <= o.newAccept)(match(hu.slice(-un), S, Math.max(0, bh.end - un - 3), bh.end, bh.end, 0, bh.end, true)));   // 新講的那幾個字也要真的對在那裡（尾巴前半段的舊字本來就對在目前位置，不算）
      if (bhNew && (!m || (bh.cost <= m.cost + o.behindTie && m.end - pos > un + 2) )) { this.lastMatchT = t; this.un = Math.max(un, Math.ceil(this.stop.offN)); m = null; held = true; if (sc) return this._accept(sc, t, sc.end < pos ? 'back' : 'jump', sc.via); if (bh.end >= pos - o.backMin) { this.cand = null; this.sus = false; this.hypAcc = n; return false; } } }
    if (held) m = null; else {
    if (m && un >= 2 && un < K) { const nu = hu.slice(-un), m2 = match(nu, S, Math.max(0, m.end - un - 3), m.end, m.end, 0, m.end, 'w'); if (!m2 || m2.cost > o.newAccept) m = null; }
    if (!m && fresh) { m = match(fresh, S, Math.max(0, pos - 2), nHi, exp, o.lam, pos + 1, 'w'); if (m && (m.cost > o.freshAccept || m.end - pos > un + 8)) m = null; }
    }
    if (m && o.fwdSlack > 0 && m.end - pos > un + o.fwdSlack) m = null;   // 一次往前跳得比新講的字多太多＝多半是被前面長得像的地方接走
    if (m) return this._accept(m, t, 'fwd');
    if (sc) return this._accept(sc, t, sc.end < pos ? 'back' : 'jump', sc.via);   // 第 1 步最後沒接受（往前對得勉強被否決）＝候選信心夠就跳
    /* 2. 局部以外（跳句／念回前面的段落）：整份稿找（backOn 關＝只找前面）。主要證據＝「上次對上之後新講的字」（fr，最多 evMax 個）連續對在同一個地方、而且明顯比別處像：
          夠長（近處 evN 字、遠處 evFarN 字）＝直接接受，不用再等下一次辨識；還不夠長＝先當候選（畫面停止往前推），連 confirmN 次一致也接受。不能落在局部視窗裡 */
    const aLo = o.backOn ? 0 : eLo, ref = this.cand ? this.cand.end : pos, out = x => x && x.end >= aLo && (x.end < pos - o.backMin || x.end > pos + o.jump), far = x => x.end < pos - o.nearBack || x.end > pos + o.nearFwd;
    const fr = hu.slice(Math.max(this.hypAcc, base, n - o.evMax)), L = fr.length; m = null;
    /* vf3（作者 11/30 重講一句：退回慢、上面的字先捲出畫面）：
       ・疑似重講＝新講 ≥susN 個字往前對不上、在目前位置後面（近處）對得上＝先停止往前推（還不退回：只有 3、4 個字常常好幾處都像）
       ・重講幾乎都從句首或小句首重來：新講的字 ≥rsN 個、對在近處往回、起點就在句首／小句首、對得很乾淨又比別處明顯像、往回超過「新講字數＋backMin」（真的重講一段，不是位置超前幾個字的修正）＝不用等到 evN 個字，直接退回 */
    this.sus = false;
    if (o.backOn && L >= o.susN && pos - o.backMin > 0) { const sb = match(fr, S, Math.max(0, pos - o.nearBack - L), pos - o.backMin, pos, 0, 1, true); this.sus = !!(sb && sb.cost <= o.freshAccept); }
    if (L >= o.fresh) { const strong = L >= o.evN, mu = matchUnique(fr, S, aLo, ref, L, true);
      for (let j = 0; j <= (o.scOn ? 0 : L - o.rsN); j++) {   /* vf5：開平行候選時「去掉開頭再找」交給 _scan（範圍內錨定，便宜）；這裡整份稿找只做 j＝0（長稿每筆辨識省 15 ms 上下） */ const sub = j ? fr.slice(j) : fr, Ls = sub.length, ms = j ? matchUnique(sub, S, aLo, ref, Ls, true) : mu;   // vf4：前面幾個字是上一次沒念完／念錯的（辨識沒對上、沒被用掉）＝去掉開頭再找（從後面數至少 rsN 個字）
        if (!(out(ms) && !far(ms) && ms.cost <= o.rsAccept && ms.margin >= o.rsUniq)) continue; const st = ms.end - Ls;
        if (!S.cl.some(a => Math.abs(st - a) <= o.rsTol)) continue;
        const sent0 = S.sent.some(x => Math.abs(st - x.a) <= o.rsTol);   // vf4：從「句首」重講＝只要往回超過 backMin 就退（不用超過新講字數＋backMin）；小句首照舊
        if (pos - ms.end >= (sent0 ? o.backMin + 1 : Ls + o.backMin)) return this._accept(ms, t, 'back', 'rs' + Ls + (j ? '-' + j : '')); }
      if (out(mu) && mu.cost <= (strong ? o.evAccept : o.freshAccept) && mu.margin >= (strong ? o.evUniq : o.freshUniq)) { if (L >= (far(mu) ? o.evFarN : o.evN)) return this._accept(mu, t, mu.end < pos ? 'back' : 'jump', 'ev' + L); m = mu; } }
    if (!m) { const tA = hu.slice(-Math.min(n - base, Math.max(K, Math.min(un, o.altK)))); m = matchUnique(tA, S, Math.max(0, aLo - tA.length), ref, tA.length); if (!(out(m) && m.cost <= o.altAccept && m.margin >= o.uniq)) m = null; }
    if (m && this._propose(m)) return this._accept(m, t, m.end < pos ? 'back' : 'jump', 'cand');
    return false;
  };
  /* vf5 平行候選：目前句上下範圍內的每個句首／小句首各是一個候選，新講的字（fr＝hu[f0..]，可去掉開頭幾個沒對上的）從候選起點「錨定」對齊（起點固定、終點自由）。
     錨定＋範圍小＝4、5 個字就分得出是哪一處（整份稿找要 7 個字以上才敢說唯一）。回傳要接受的 { end, cost, margin, via } 或 null */
  P._scan = function (hu, f0, t, pos, out) {
    const o = this.o, S = this.S, N = S.sent.length, n = hu.length; let si = 0; while (si < N - 1 && S.sent[si].b <= pos) si++;
    let lo = S.sent[Math.max(0, si - o.scUp)].a, hi = S.sent[Math.min(N - 1, si + o.scDn)].b;
    const anc = S.cl.filter(a => a >= lo && a < hi && (o.backOn || a > pos));
    const sinceOn = Math.max(0, t - this.onT - o.lat), tcOn = this.onT > (this.accT == null ? -1e9 : this.accT) - o.pauseS;   // 時間一致：上次對上之後有重新開口
    let best = null;
    for (let s = f0; s <= n - o.scMin; s++) {
      const q = hu.slice(s), Ls = q.length, r = [];
      for (const a of anc) { const x = anch(q, S, a); if (x) r.push(x); }
      if (!r.length) continue; r.sort((x, y) => x.cost - y.cost); const b = r[0]; if (b.cost > o.scAccept) continue;
      let second = 9; { const c = costs(q, S, lo, hi, true); for (let j = 1; j < c.length; j++) if (Math.abs(lo + j - b.end) > Ls && c[j] < second) second = c[j]; }   // 第二像＝範圍內任何地方（不只候選起點：「最後把雞腿拿出來」裡的「把雞腿拿出來」也算）
      if (!out(b) || b.cost > o.scAccept || second - b.cost < o.scUniq) continue;
      if (b.end < pos && pos - b.end < o.backMin + 1) continue;
      const tc = tcOn && this.hT[s] >= this.onT && Math.abs(Ls - this.rate * sinceOn) <= o.scTcTol, conf = Ls * (1 - b.cost) + (tc ? o.scTc : 0);
      if (conf >= o.scConf && (!best || conf > best.conf)) best = { end: b.end, cost: b.cost, margin: second - b.cost, conf, via: 'sc' + Ls + (s > f0 ? '-' + (s - f0) : '') + (tc ? 't' : '') };
    }
    if (best || !o.farOn || (o.farQuiet && !tcOn)) return best;
    /* vofar：近處沒有夠有把握的，再看遠處固定錨點 */
    let fa = this._farAnchors();
    if (o.scLines > 0 && this.lh > 0) { const Y = this.Yr, y = Y[Math.min(pos, S.n)], d = (o.scLines + 0.5) * this.lh; fa = [...new Set(fa.concat(S.cl.filter(a => a < S.n && Math.abs(Y[a] - y) <= d)))]; }   /* 目前位置上下 scLines 畫面行內的句首／小句首 */
    const far = fa.filter(a => (a < lo || a >= hi) && (o.backOn || a > pos)); if (!far.length) return null;
    for (let cut = 0; cut <= o.farCut; cut++) for (let s = f0; s <= n - cut - o.farMin; s++) {
      const q = hu.slice(s, n - cut), Ls = q.length; let b = null;
      for (const a of far) { const x = anch(q, S, a); if (x && (!b || x.cost < b.cost)) b = x; }
      if (!b || b.cost > o.farAccept || !out(b) || Math.abs(b.end - pos) < o.backMin + 1) continue;
      const tc = tcOn && this.hT[s] >= this.onT && Math.abs(Ls + cut - this.rate * sinceOn) <= o.scTcTol, conf = Ls * (1 - b.cost) + (tc ? o.scTc : 0);
      if (conf < o.farConf || (best && conf <= best.conf)) continue;
      let second = 9; { const c = costs(q, S, 0, S.n, true); for (let j = 1; j < c.length; j++) if (Math.abs(j - b.end) > Ls && c[j] < second) second = c[j]; }
      if (second - b.cost < o.farUniq) continue;
      best = { end: b.end, cost: b.cost, margin: second - b.cost, conf, via: 'far' + Ls + (s > f0 ? '-' + (s - f0) : '') + (cut ? 'c' : '') + (tc ? 't' : '') };
    }
    return best;
  };
  /* 錨定對齊：sub 從 S.units[a] 開始對（起點固定），終點自由；多念／少念一律全價（驗證用，不讓軟縫吸收）。→ { end, cost（平均） } */
  function anch(q, S, a) {
    const K = q.length, W = Math.min(S.n - a, K + 4); if (W < 1) return null; let prev = new Float32Array(W + 1), cur = new Float32Array(W + 1);
    for (let j = 1; j <= W; j++) prev[j] = prev[j - 1] + (S.units[a + j - 1].soft ? SOFT : GAP);
    for (let i = 1; i <= K; i++) { cur[0] = prev[0] + GAP;
      for (let j = 1; j <= W; j++) { const u = S.units[a + j - 1], c = u.wild ? WILD_STRICT : sub(q[i - 1], u) * (u.soft ? SOFT_SUB : 1); cur[j] = Math.min(prev[j - 1] + c, prev[j] + GAP, cur[j - 1] + (u.soft ? SOFT : GAP)); }
      const x = prev; prev = cur; cur = x; }
    let bj = 1; for (let j = 2; j <= W; j++) if (prev[j] < prev[bj]) bj = j; return { end: a + bj, cost: prev[bj] / K };
  }
  /* 手動改位置（滑鼠捲動／點某一行／上下鍵）：以 y 為新的跟稿起點。那之前辨識出來的字全部不算（不會被舊的話拉回去）；animate＝true 用彈簧滑過去（點行、按鍵），false＝畫面已經在那裡（使用者自己捲的） */
  P.seek = function (y, t, animate) {
    const S = this.S, w = this._inv(Math.max(this.Yb[0], Math.min(this.Yb[S.n], y))), from = this.pos; this.pos = Math.max(0, Math.min(S.n, Math.round(w.u)));
    this.comp = 0; this.A = 0; this.off = w.u - this.pos; this.un = 0; this.cand = null; this.sus = false; this.confirmed = false; this.bnd = null; this.lost = false; this.samples = []; this.lastS = this.spT; this.hypBase = this.hypAcc = this.hypN; this.lastMatchT = t; this.lastHypT = t;
    if (animate) this.backing = this._Y(w.u) < this.y; else { this.y = this.yF = this._Y(w.u); this.v = 0; this.backing = false; }
    this.evs.push({ t, from, to: this.pos, kind: 'seek' }); return this.pos;
  };
  /* 每個畫面呼叫：回傳畫面位置 y（setGeom 的座標；沒給版面＝字單位）、pos（y 換回字單位）、i／f（第幾句、句內比例）與狀態 */
  P.tick = function (t) {
    const o = this.o, S = this.S, dt = this.t == null ? 0 : Math.max(0, Math.min(0.2, t - this.t)); this.t = t; if (this.startT == null) this.startT = t;
    const sp = this.speaking(t), sil = t - this.lastLevelT, since = t - (this.lastMatchT == null ? this.startT : this.lastMatchT);
    if (sp && since > o.lostS && this.un >= this.stop.offN && S.n) this.lost = true;   // 一直在講、新講的字都對不上稿 → 稿外即興：停在原處
    /* 推進力道 g：沒 lost、安靜不超過 pauseS、開口或上次辨識更新後不超過 coastS 秒、沒有「可能在念回前面」的候選（有就先停著等確認，不要往前推了又往回）；新講的字對不上越多越小 */
    let g = 0; if (!this.lost && sil <= o.pauseS && t - Math.max(this.lastHypT, this.onT) <= o.coastS && !(this.cand && this.cand.end < this.pos) && !this.sus) g = Math.max(0, Math.min(1, (this.stop.offN - this.un) / (this.stop.offN - this.stop.offN0)));
    if (dt > 0) this.g += (g - this.g) * (1 - Math.exp(-dt / o.gateTau));
    /* 安靜下來：最多推到這一句的句尾（下一句等開口再走） */
    let room = Infinity; if (sil <= o.endHold) this.bnd = null; else { if (this.bnd == null) { const u = this.pos + this.comp + this.A - o.endSlack; let i = 0; while (i < S.sent.length - 1 && S.sent[i].b < u) i++; this.bnd = S.sent[i] ? S.sent[i].b : 0; } this.comp = Math.min(this.comp, Math.max(0, this.bnd - this.pos)); room = Math.max(0, this.bnd - this.pos - this.comp); }
    const A1 = Math.max(0, Math.min(this.confirmed ? this.rate * o.coastS : o.startCoast, room, this.A + this.rate * this.g * dt)), moved = A1 > this.A;   // A＝上次確認之後照語速推了幾個字
    if (moved) this.spT += (A1 - this.A) / this.rate; this.A = A1;                                  // spT＝實際在推的時間：語速＝確認前進的字數÷這個時間，所以照語速推的平均結果剛好等於辨識
    if (dt > 0) this.off *= Math.exp(-dt / o.innovTau);
    let e = this.pos + this.comp + this.A + this.off; if (this.bnd != null) e = Math.min(e, Math.max(this.bnd, this.pos)); e = Math.max(0, Math.min(S.n, e));   // 估計「現在講到第幾個字」
    let yT = this._Y(e), vT = moved && e < S.n ? this.rate * this.g * this._slope(e) : 0;
    if (this.backing && yT >= this.y - this.eps) this.backing = false;
    if (o.easeTau > 0) { const k = 1 - Math.exp(-dt / o.easeTau), d = yT - (this.yF + vT * dt); this.yF += vT * dt + d * k; yT = this.yF; } else this.yF = yT;   // 緩入：目標的跳動先變成 easeTau 秒的指數逼近（等速前進的部分不延遲），彈簧再跟＝起步加速度從 0 開始
    { const w = this.backing ? o.backOmega : o.omega, x0 = this.y - (yT - vT * dt), u0 = this.v - vT, ex = Math.exp(-w * dt), c = u0 + w * x0; let y = yT + (x0 + c * dt) * ex, v = vT + (u0 - w * c * dt) * ex;   // 臨界阻尼彈簧（解析解，掉格也穩）＋速度前饋：修正量小＝只是變慢／變快，不會停
      if (!this.backing && (v < 0 || y < this.y)) { y = this.y; v = 0; }                            // 平常不倒退（推過頭就原地等）；確認念回前面才往回
      this.y = y; this.v = v; }
    const w = this._inv(this.y);
    return { y: this.y, v: this.v, pos: w.u, i: w.i, f: w.f, at: this.pos, est: e, state: this.lost ? 'lost' : sp ? 'follow' : 'wait', conf: this.conf, rate: this.rate, g: this.g, back: this.backing };
  };
  /* 位置（字單位）→ 句 index 與句內比例 */
  P.where = function (u) { const w = this._inv(this._Y(u)); return { i: w.i, f: w.f }; };
  const API = { Follower, units, makeScript, match, sub, card, DEF, READ_LINE };
  if (typeof module !== 'undefined' && module.exports) module.exports = API; else root.VOFOLLOW = API;
})(typeof self !== 'undefined' ? self : globalThis);
