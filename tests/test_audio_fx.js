// aud1：一鍵人聲優化（audio_fx）JS 端——旋鈕預設單一來源、外掛白名單一致、clipSet 與存檔規則一致、監視器 fxPlan（單一設定＝直接串、多種＝閘門分支、沒開＝null）。
// 濾鏡字串與 Python 的 375 組對拍在 tests/test_audio_fx.py。 node tests/test_audio_fx.js
const fs = require('fs'), path = require('path'), assert = require('assert');
const D = path.join(__dirname, '..', 'desktop'), rd = p => fs.readFileSync(path.join(D, p), 'utf8');
let pass = 0; const ok = (c, m) => { assert(c, m); pass++; console.log('PASS ' + m); };
const tl = rd('tlshared.js'), mon = rd('reel/monitor.js'), ins = rd('reel/inspector.js'), shell = rd('reel/shell.js');
const AUDFX = new Function(tl.match(/const AUDFX = \(\(\) => \{.*?\n  \}\)\(\);\n/s)[0] + '\nreturn AUDFX;')();
const PARAMS = JSON.parse(rd('plugin_params.json')).params, P = require('../desktop/plugin_panel.js');

// 旋鈕預設／範圍：Python、AUDFX、外掛白名單三處一致
const py = fs.readFileSync(path.join(__dirname, '..', 'core', 'reel_audio.py'), 'utf8');
ok(/FX_DEF = \{'low': 2, 'bright': 3, 'dyn': 2, 'nr': 1\}/.test(py) && JSON.stringify(AUDFX.DEF) === JSON.stringify({ low: 2, bright: 3, dyn: 2, nr: 1 }), '旋鈕預設 Python＝AUDFX（亮度中間偏右一格、去噪輕）');
ok(/FX_MAX = \{'low': 4, 'bright': 4, 'dyn': 4, 'nr': 2\}/.test(py) && JSON.stringify(AUDFX.MAX) === JSON.stringify({ low: 4, bright: 4, dyn: 4, nr: 2 }), '旋鈕範圍 Python＝AUDFX');
for (const k of AUDFX.KEYS) { const p = PARAMS.find(x => x.path === 'clip.audio_fx.' + k); ok(p && p.default === AUDFX.DEF[k] && p.range[0] === 0 && p.range[1] === AUDFX.MAX[k] && p.live === false, '白名單 clip.audio_fx.' + k + ' 預設／範圍同 AUDFX，非 live'); }
ok(PARAMS.find(x => x.path === 'clip.audio_fx.on').type === 'boolean', '白名單 clip.audio_fx.on 是 boolean');

// clipSet／clipGet：跟 AUDFX.store 同一套規則
const c = {}; P.clipSet(c, 'clip.audio_fx.on', true); ok(JSON.stringify(c.audio_fx) === '{"on":true}', '外掛開啟＝只存 on');
P.clipSet(c, 'clip.audio_fx.low', 4); ok(JSON.stringify(c.audio_fx) === JSON.stringify(AUDFX.store({ on: true, low: 4 })), '外掛調低頻＝跟 store 相同');
P.clipSet(c, 'clip.audio_fx.bright', 3); ok(!('bright' in c.audio_fx), '旋鈕回預設＝不存');
P.clipSet(c, 'clip.audio_fx.on', false); ok(JSON.stringify(c.audio_fx) === JSON.stringify(AUDFX.store({ on: false, low: 4 })), '關掉但旋鈕有動＝留 on:false 與旋鈕');
P.clipSet(c, 'clip.audio_fx.low', 2); ok(c.audio_fx === undefined, '關著又全預設＝刪欄位（沒動過不寫檔）');
ok(P.clipGet({}, 'clip.audio_fx.bright') === 3 && P.clipGet({}, 'clip.audio_fx.on') === false, 'clipGet 預設值');

// 監視器 fxPlan
const f5 = v => (+v).toFixed(5), ENV_N = 240, fxGate = L => '(' + (L.map(q => 'gte(ld(0),' + f5(q.s0) + ')*lt(ld(0),' + f5(q.s1) + ')').join('+') || '0') + ')';
const a = mon.indexOf('  function fxPlan('), b = mon.indexOf('  function setFx(');
const { fxPlan, fxAf } = new Function('fxGate', 'ENV_N', 'f5', 'window', mon.slice(a, b) + '\nreturn { fxPlan, fxAf };')(fxGate, ENV_N, f5, { TLSHARED: { AUDFX } });
const A0 = AUDFX.chain({ on: true }), B0 = AUDFX.chain({ on: true, dyn: 4 }), [A, lagA] = AUDFX.monSplit(A0), [B] = AUDFX.monSplit(B0);   /* intaud2：監視器拿掉 atrim＋PTS-STARTPTS（seek 會歸零），回報延遲 */
ok(fxPlan([{ s0: 0, s1: 3, fx: '' }, { s0: 3, s1: 6, fx: '' }], 't', 'x') === null, '都沒開＝null（濾鏡圖跟改版前一字不差）');
ok(fxPlan([], 't', 'x') === null, '空＝null');
{ const p = fxPlan([{ s0: 0, s1: 3, fx: A0 }, { s0: 3, s1: 6, fx: A0 }], 't', 'x'); ok(p.plain === A && p.lag === 0.025 && lagA === 0.025 && !/STARTPTS/.test(A), '全部一樣＝直接串（拿掉延遲補償、lag 0.025）'); }
const m = fxPlan([{ s0: 0, s1: 3, fx: A0 }, { s0: 3, s1: 6, fx: B0 }, { s0: 6, s1: 9, fx: '' }], 't', 'x');
ok(/adelay=delays=25:all=1\[xy2\]$/.test(m.body[2]) && m.lag === 0.025, '沒開的那支補 25 ms（amix 照樣本順序加）');
ok(m.body.length === 3 && /asplit=3/.test(m.head) && /amix=inputs=3/.test(m.mix), '三種設定（A、B、沒開）＝asplit 3 支＋amix');
ok(m.body[0].indexOf(A) > 0 && m.body[1].indexOf(B) > 0 && m.body[2].indexOf('(1-') > 0 && m.body[2].indexOf('highpass') < 0, '各支套各自的鏈、沒開的那支只過閘門');
ok(/^lavfi=\[asetnsamples=n=240:p=0,asplit=2\[fx0\]\[fx1\];/.test(fxAf([{ s0: 0, s1: 3, fx: A }, { s0: 3, s1: 6, fx: '' }], 't')), '單條聲音軌的 af 字串');
ok(fxAf([], 't') === '', '沒有項目＝空字串');

// 接線（靜態）
ok(/vol: \['gain_db', 'mute', 'fade_in', 'fade_out', 'audio_fx'\]/.test(ins), '套用到全部素材時 audio_fx 一起複製');
ok(/args\.voice = window\.TLSHARED\.AUDFX\.voiceDoc\(store\.data\.voice\)/.test(shell), '旁白存檔走 AUDFX.voiceDoc（shell 不再自己拼）');
{ const o = AUDFX.voiceDoc([{ id: 'v1', file: 'a.wav', start_s: 1.5, in_s: 0, out_s: 4, gain_db: -3, mute: false, audio_fx: { on: true } }, { id: 'v2', file: 'b.wav' }]);
  ok(o.length === 2 && o[0].id === 'v1' && o[0].file === 'a.wav' && o[0].start_s === 1.5 && o[0].gain_db === -3 && o[0].mute === false && o[0].out_s === 4 && o[0].audio_fx.on === true, '旁白存檔 map 真的執行：id／file／start_s／audio_fx 都在');
  ok(o[1].id === 'v2' && o[1].file === 'b.wav' && !('audio_fx' in o[1]), '沒動過人聲優化＝不帶 audio_fx 欄位'); }
ok(/store\.act\('fx\.bypass'/.test(mon) && /store\.run\('fx\.bypass'/.test(ins), 'A/B：檢視器 → 監視器 fx.bypass');
// aud2 弧線 EQ：外掛白名單（eq.preset＋各段 f／g／q）、clipSet／clipGet 跟 AUDFX 同一套規則、監視器 eq.live／eq.lowlat 接線
{ const EQP = PARAMS.filter(x => /^clip\.audio_fx\.eq\./.test(x.path)), L = JSON.parse(rd('plugin_params.json'));
  ok(EQP.length === 1 + 6 * 2 + 5 && EQP.every(x => x.live === false && x.layout === 'reel'), '白名單 EQ：preset＋6 段 f／q＋5 段 g（高通沒有 g），非 live');
  ok(JSON.stringify(L.lists['eq.presets'].filter(k => k !== 'custom')) === JSON.stringify(Object.keys(AUDFX.EQ_PRESETS)), '白名單 eq.presets＝AUDFX.EQ_PRESETS');
  AUDFX.EQ_DEF.forEach((b, i) => { const f = EQP.find(x => x.path === 'clip.audio_fx.eq.' + (i + 1) + '.f'), q = EQP.find(x => x.path === 'clip.audio_fx.eq.' + (i + 1) + '.q'); ok(f.default === b.f && q.default === b.q, '白名單第 ' + (i + 1) + ' 段預設＝AUDFX.EQ_DEF'); });
  const pa = rd('plugin_panel.js'), eqd = JSON.parse(pa.match(/const EQD = (\[.*?\]);/)[1].replace(/(\w+):/g, '"$1":').replace(/'/g, '"'));
  ok(JSON.stringify(eqd) === JSON.stringify(AUDFX.EQ_DEF), 'plugin_panel 的 EQD（沒有 TLSHARED 的退路）＝AUDFX.EQ_DEF');
  global.window = { TLSHARED: { AUDFX } };
  const c = {}; P.clipSet(c, 'clip.audio_fx.eq.preset', 'box'); ok(JSON.stringify(c.audio_fx) === JSON.stringify({ on: false, eq: AUDFX.eqClean(AUDFX.EQ_PRESETS.box) }), '外掛套預設「去箱音」＝EQ 單獨作用、跟 AUDFX 同一份');
  ok(P.clipGet(c, 'clip.audio_fx.eq.preset') === 'box' && P.clipGet(c, 'clip.audio_fx.eq.4.g') === -6 && P.clipGet(c, 'clip.audio_fx.eq.4.q') === 3, 'clipGet 讀得回預設名與段落值');
  P.clipSet(c, 'clip.audio_fx.eq.4.g', 2.25); ok(c.audio_fx.eq[3].g === 2.2 && P.clipGet(c, 'clip.audio_fx.eq.preset') === 'custom', '改一段＝量化 0.1 dB（.5 取偶數）、預設名變 custom');
  P.clipSet(c, 'clip.audio_fx.eq.preset', 'flat'); ok(c.audio_fx === undefined, '回到平坦＝刪欄位（沒動過不寫檔）');
  P.clipSet(c, 'clip.audio_fx.on', true); P.clipSet(c, 'clip.audio_fx.eq.6.g', 3); P.clipSet(c, 'clip.audio_fx.low', 4); ok(c.audio_fx.on === true && c.audio_fx.low === 4 && c.audio_fx.eq[5].g === 3, '旋鈕與 EQ 一起存、互不覆蓋');
  ok(P.clipGet({}, 'clip.audio_fx.eq.2.f') === 150 && P.clipGet({}, 'clip.audio_fx.eq.preset') === 'flat', 'clipGet 沒資料＝預設');
  delete global.window; }
ok(/store\.act\('eq\.live'/.test(mon) && /store\.act\('eq\.lowlat'/.test(mon) && /store\.run\('eq\.live'/.test(ins) && /run\('eq\.lowlat'/.test(rd('reel/eq.js')), 'EQ 抽屜 → 監視器 eq.live／eq.lowlat');
ok(/const fxc = \(x, id\)/.test(mon) && (mon.match(/fxc\(\w\.audio_fx, \w\.id\)/g) || []).length === 8 && !/fxc\(\w\.audio_fx\)/.test(mon), '監視器 fxc 每個呼叫都帶 id（拖動中這一軌的 EQ 從圖裡拿掉）');
ok(/op: 'loudness', story: store\.story, music: [^}]*voice: window\.TLSHARED\.AUDFX\.voiceDoc\(/.test(ins), '響度量測請求帶旁白（跟存檔同一份 voiceDoc）');
ok(/on0 = AFX\.on\(read\(\)\)/.test(ins) && /\{ on: on0 \}/.test(ins) && !/Object\.assign\(\{ on: true \}, x\.audio_fx/.test(ins), '多選調旋鈕：開關以主選取為準');
{ const put = (x, f) => { const st = AUDFX.store(f); if (st) x.audio_fx = st; else delete x.audio_fx; };   // 把 change handler 的邏輯拿出來跑：A 開著（主選取）、B 沒欄位、C 關著有旋鈕
  const xs = [{ audio_fx: { on: true } }, {}, { audio_fx: { on: false, low: 0 } }], on0 = AUDFX.on(xs[0].audio_fx);
  for (const x of xs) { const f = Object.assign({}, x.audio_fx || {}, { on: on0 }); f.bright = 4; put(x, f); }
  ok(xs.every(x => x.audio_fx && x.audio_fx.on === true && x.audio_fx.bright === 4), '三條都跟主選取一致（開著、亮度 4）'); }
ok(/store\.run\('fx\.bypass', false\);[^\n]*\n\s*ab\.addEventListener\('pointerdown'/.test(ins), 'fxWire 每次接線先放開 A/B（右欄重建不卡原音）');
// eqlive（fabrev B4）：EQ 抽屜拖動中，這一軌的限幅器從 kfx 拿掉、補在 @keq 後面（＝放開後 AUDFX.chain「EQ 在限幅之前」同順序）；沒開人聲優化（只有 EQ）本來就沒限幅＝不補
{ const sg = (x, y) => { const p = mon.indexOf(x), q = mon.indexOf(y, p); if (p < 0 || q < 0) throw new Error('找不到 ' + x); return mon.slice(p, q); };
  const src = sg('  const fxc = ', '  /* edl2 ①') + sg('  function eqLiveBands(', '  function eqRefresh(');
  const run = (x, id) => { const cmds = [], M = { eqLive: { id }, fxBypass: false }, window = { TLSHARED: { AUDFX } };
    const F = new Function('M', 'window', 'mpv', src + '\nreturn { fxc, eqLiveAf };')(M, window, (...a) => cmds.push(a));
    const kfx = F.fxc(x, 's1'), eq = AUDFX.eqClean(x.eq) || [];
    F.eqLiveAf(eq.map(AUDFX.eqBand).filter(Boolean), null); const add = cmds.find(c => c[0] === 'af' && c[1] === 'add');
    return { kfx, keq: add ? add[2] : '', cmds, M }; };
  const eq = [{ t: 'bell', f: 1000, g: 9, q: 1 }], x1 = { on: true, eq };
  const r = run(x1, 's1');
  ok(!/alimiter/.test(r.kfx) && /^highpass/.test(r.kfx) && !/equalizer=f=1000/.test(r.kfx), '拖動中 kfx 沒有限幅、也沒有使用者 EQ');
  ok(/^@keq:lavfi=\[.*equalizer@q\d=f=1000.*,alimiter=limit=0\.891251:level=false:latency=1\]$/.test(r.keq), '@keq＝EQ 之後補同參數限幅：' + r.keq);
  const full = AUDFX.chain(x1); ok(full.endsWith(',alimiter=limit=0.891251:level=false:latency=1') && full.indexOf('equalizer=f=1000') < full.indexOf('alimiter'), '放開後（烤回）＝EQ 在限幅之前（同順序）');
  const r2 = run({ on: false, eq }, 's1'); ok(r2.kfx === '' && !/alimiter/.test(r2.keq) && /equalizer@q/.test(r2.keq), '只有 EQ（人聲優化關）＝本來就沒限幅，@keq 也不補');
  const r3 = run(x1, 'other'); ok(/alimiter/.test(r3.kfx), '別的片段的鏈不動（限幅照舊在鏈尾）');
  ok(r.M.eqLive.lim === ',alimiter=limit=0.891251:level=false:latency=1', '拖動中記住這一軌的限幅（W2：原字串，上限照 out.ceil；同一次拖動 af-command 就地改、sig 不變）'); }
ok(/if \(start\) M\.eqLive = \{ id: p\.id \};/.test(mon), 'eq.live 同一軌拖動中不換 M.eqLive（lim 不會被清掉）');

// refui：參考檔匹配共用元件 TLSHARED.MTUI——一份本體、訪談與短片都用；輸出的 HTML／事件接線
{
  const MTUI = new Function('LC', tl.match(/const MTUI = \(\(\) => \{.*?\n  \}\)\(\);\n/s)[0] + '\nreturn MTUI;')(require('../locales/i18n.js').create(Object.fromEntries(['zh-TW', 'en', 'ja'].map(l => [l, require('../locales/' + l + '.json')]))));
  const T = (k, v) => k + (v ? JSON.stringify(v) : ''), pv = rd('preview.html');
  const rep = { bands: Array.from({ length: 26 }, (_, i) => [[50, 63, 80][i % 3], i === 5 ? 4.2 : -1]), max_abs: 4.2, low_over: 0 };
  const h0 = MTUI.html({ t: T, ref: '', lib: [], active: false });
  ok(/data-k="refPick"/.test(h0) && !/data-k="mtAmt"/.test(h0) && !/refClear|refRun|refLib/.test(h0), '沒選參考檔：只有「選參考檔」（沒有強度／清除／素材庫）');
  const h1 = MTUI.html({ t: T, ref: '/a/<b>.wav', lib: [{ path: '/a/<b>.wav', name: 'x"y' }, { path: '/c/d.wav' }], active: true, amt: 70, reps: [{ name: 'AMING', report: rep }], status: 'ok' });
  ok(/data-k="refClear"/.test(h1) && /data-k="refRun"/.test(h1) && /data-k="refLib"/.test(h1) && /value="70"/.test(h1) && />70%</.test(h1), '有參考檔：換檔／重新分析／不用／素材庫／強度 70%');
  ok(!/<b>\.wav/.test(h1) && /&lt;b&gt;\.wav/.test(h1) && /x&quot;y/.test(h1), '路徑與名稱都跳脫（不會注入）');
  ok((h1.match(/<rect /g) || []).length === 26 && (h1.match(/class="w"/g) || []).length === 1 && /AMING/.test(h1), '各頻段差 26 根棒、|差|>3 dB 才用警示色');
  ok(MTUI.html({ t: T, ref: '', busy: '分析中' }).includes('disabled') && /class="busy"/.test(MTUI.html({ t: T, busy: '分析中' })), '忙碌時按鈕停用＋忙碌字');
  ok(/<select data-k="mic"[^>]*>.*sm58_sm7b.*selected/s.test(MTUI.micHtml({ t: T, mics: ['sm58_sm7b'], cur: 'sm58_sm7b' })), '麥克風下拉選到目前型號');
  // 事件接線：委派在容器上、重畫不重接；change 用捕獲（不冒泡的測試事件也收得到）
  const L = {}, root = { contains: () => true, addEventListener: (t, f, cap) => { (L[t] = L[t] || []).push([f, cap]); } }, calls = [];
  MTUI.wire(root, { pick: () => calls.push('pick'), amt: v => calls.push('amt' + v), mic: (v, el) => calls.push('mic:' + v + ':' + el.tag) });
  MTUI.wire(root, { pick: () => calls.push('pick2'), amt: v => calls.push('amtB' + v), mic: () => {} });
  ok(L.click.length === 1 && L.change.length === 1 && L.change[0][1] === true, '重複 wire 不會多接（只換 adapter），change 走捕獲');
  const mk = k => ({ closest: () => ({ dataset: { k }, disabled: false }) });
  L.click[0][0]({ target: mk('refPick') }); L.change[0][0]({ target: { dataset: { k: 'mtAmt' }, value: '50', tag: 'i' } }); L.change[0][0]({ target: { dataset: { k: 'mic' }, value: 'sm58_sm7b', tag: 'sel' } });
  ok(JSON.stringify(calls) === JSON.stringify(['pick2', 'amtB50']), '事件進到最後一次 wire 的 adapter（mic 沒給＝不呼叫）');
  // 單一來源：訪談與短片都掛 TLSHARED.MTUI，兩邊沒有自己的選參考檔按鈕
  ok(/TLSHARED\.MTUI\.html\(/.test(pv) && /TLSHARED\.MTUI\.wire\(/.test(pv) && /TLSHARED\.MTUI\.micHtml\(/.test(pv) && !/data-k="refPick"/.test(pv), '訪談 preview.html 用共用元件（沒有自己的 refPick 標記）');
  ok(/MTU\.html\(/.test(ins) && /MTU\.wire\(/.test(ins) && /MTU\.micHtml\(/.test(ins) && !/data-k="refPick"/.test(ins) && /op: 'audio_match'/.test(ins), '短片 inspector.js 用共用元件＋reel_edit audio_match');
  ok(/TLSHARED\.MTUI\.css\('#paneAdj'\)/.test(pv) && /MTU\.css\('\.ri'\)/.test(ins), '兩邊各注入一份樣式（只換範圍前綴）');
}
console.log('test_audio_fx.js：' + pass + ' 項全部通過');
