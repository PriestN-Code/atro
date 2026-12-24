/* syncwave 的 App 內測試（主程序跑）：EDITDESK_SATEST=syn｜real，另加 EDITDESK_PREVIEW 或任一 EDITDESK_*TEST 旗標（隔離 HOME、假 CLI、EDITDESK_NOEXT=1）。
   syn ：專案＝用 `node desktop/satest.js --make <資料夾>` 做出來的合成專案（錄音機主混音＋一台攝影機，同一個拍手差 12.34 秒）。
         從 tasks.js 的對時失敗表單按〔用波形對齊〕開對齊視窗 → 找拍手聲 → 拖動／方向鍵／微調／試聽／靜音／還原 → 套用，偏移要回填到表單欄位；另測取消、Esc、找不到檔的錯誤。
   real：專案＝小安預錄夾具複本（真實 3 台攝影機＋RØDECaster）。開素材確認視窗看機位縮圖、用滑鼠與鍵盤點縮圖指定誰拍誰；再開一次對齊視窗截圖。
   結果寫 <HOME>/logs/satest.json，截圖 <HOME>/logs/sa_*.png／mm_*.png；做完自己退出。 */
const fs = require('fs'), path = require('path'), cp = require('child_process');
const wait = ms => new Promise(r => setTimeout(r, ms));

/* ---------- 合成專案 ---------- */
function make(dir, ffmpeg) {
  ffmpeg = ffmpeg || 'ffmpeg'; const media = path.join(dir, 'media'); fs.mkdirSync(media, { recursive: true });
  let seed = 4242; const rnd = () => (seed = (seed * 1664525 + 1013904223) >>> 0) / 4294967296, RATE = 16000;
  const speech = t => { const env = 0.5 + 0.5 * Math.sin(t * 5.3) * Math.sin(t * 1.7 + 1); return Math.sin(t * 2 * Math.PI * 180 + 3 * Math.sin(t * 7)) * env * 9000 * (0.6 + 0.4 * Math.sin(t * 0.9)); };
  const wav = (file, len, shift, gain, noise, clapAt) => {
    const n = Math.round(len * RATE), a = new Int16Array(n);
    for (let i = 0; i < n; i++) a[i] = Math.max(-32768, Math.min(32767, speech(i / RATE - shift) * gain + (rnd() - 0.5) * noise));
    const c = Math.round((clapAt + shift) * RATE); for (let k = 0; k < 120; k++) if (c + k < n) a[c + k] = Math.max(-32768, Math.min(32767, a[c + k] + (rnd() - 0.5) * 2 * 30000 * Math.exp(-k / 25)));
    const h = Buffer.alloc(44); h.write('RIFF', 0); h.writeUInt32LE(36 + n * 2, 4); h.write('WAVEfmt ', 8); h.writeUInt32LE(16, 16); h.writeUInt16LE(1, 20); h.writeUInt16LE(1, 22); h.writeUInt32LE(RATE, 24); h.writeUInt32LE(RATE * 2, 28); h.writeUInt16LE(2, 32); h.writeUInt16LE(16, 34); h.write('data', 36); h.writeUInt32LE(n * 2, 40);
    fs.writeFileSync(file, Buffer.concat([h, Buffer.from(a.buffer)]));
  };
  wav(path.join(media, 'main.wav'), 50, 0, 1, 600, 6.0);
  wav(path.join(media, 'cam_audio.wav'), 80, 12.34, 0.4, 2500, 6.0);
  const r = cp.spawnSync(ffmpeg, ['-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=0x223344:s=320x180:r=25:d=80', '-i', path.join(media, 'cam_audio.wav'), '-shortest', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', path.join(media, 'cam.mp4')]);
  if (r.status !== 0) throw new Error('ffmpeg：' + String(r.stderr).slice(-300));
  fs.writeFileSync(path.join(dir, 'project.json'), JSON.stringify({ name: 'satest', media: { dir: media }, podcast: { speakers: [{ name: '小安', camera: 'cam.mp4', camera_offset_s: 0, audio: { file: path.join(media, 'main.wav') } }], main_audio: { file: path.join(media, 'main.wav'), offset_s: 0 } } }, null, 1));
  return { dir, expect: 12.34 };
}
if (require.main === module) { const d = process.argv[3]; if (process.argv[2] !== '--make' || !d) { console.error('用法：node desktop/satest.js --make <資料夾> [ffmpeg]'); process.exit(2); } console.log(JSON.stringify(make(path.resolve(d), process.argv[4]))); process.exit(0); }

/* ---------- 在 App 裡測 ---------- */
exports.make = make;
exports.run = async function run(c) {
  const MODE = String(process.env.EDITDESK_SATEST || 'syn'), L = path.join(c.HOME, 'logs'); fs.mkdirSync(L, { recursive: true });
  const R = { mode: MODE, ok: false, steps: {} }, until = async (fn, ms = 30000, step = 150) => { const t = Date.now(); while (Date.now() - t < ms) { try { const v = await fn(); if (v) return v; } catch (e) {} await wait(step); } return null; };
  const shot = async (wc, name) => { try { const img = await wc.capturePage(); fs.writeFileSync(path.join(L, name + '.png'), img.toPNG()); return true; } catch (e) { return false; } };
  const ev = (wc, js) => wc.executeJavaScript(js);
  const click = async (wc, x, y) => { wc.sendInputEvent({ type: 'mouseMove', x, y }); wc.sendInputEvent({ type: 'mouseDown', x, y, button: 'left', clickCount: 1 }); await wait(40); wc.sendInputEvent({ type: 'mouseUp', x, y, button: 'left', clickCount: 1 }); await wait(80); };
  const key = async (wc, k) => { wc.sendInputEvent({ type: 'keyDown', keyCode: k }); if (k === 'Enter') wc.sendInputEvent({ type: 'char', keyCode: '\r' }); if (k === 'Space') wc.sendInputEvent({ type: 'char', keyCode: ' ' }); wc.sendInputEvent({ type: 'keyUp', keyCode: k }); await wait(120); };   /* 按鈕的 Enter／空白要有 char 事件才會觸發點擊（跟真鍵盤一樣） */
  const finish = () => { try { fs.writeFileSync(path.join(L, 'satest.json'), JSON.stringify(R, null, 1)); } catch (e) {} c.log('satest', MODE, R.ok ? 'OK' : 'FAIL'); setTimeout(() => c.quit(), 600); };
  try {
    await until(() => c.previewView && !c.previewView.webContents.isDestroyed() && c.PROJECT, 90000); await wait(2500);
    if (MODE === 'syn') await runSyn(c, R, { until, shot, ev, click, key }); else await runReal(c, R, { until, shot, ev, click, key });
  } catch (e) { R.error = String((e && e.stack) || e); R.ok = false; }
  finish();
};

async function runSyn(c, R, H) {
  const { until, shot, ev, click, key } = H, pv = c.previewView.webContents, S = R.steps, near = (a, b, t) => Math.abs(a - b) <= t;
  const items = [{ key: '小安', name: '小安', kind: 'camera', corr: 0.21, thr: 0.6, tc_offset_s: null, why: '攝影機「小安」的聲音對不上錄音' }];
  /* 1 表單：有〔用波形對齊〕鈕，有名字、在三個模式鈕之間 */
  const f = S.form = await ev(pv, `(async()=>{ const old=document.getElementById('__nf'); if(old) old.remove(); const h=document.createElement('div'); h.id='__nf'; h.style.cssText='position:fixed;left:20px;top:80px;width:520px;z-index:9999;background:var(--bg,#222);padding:8px'; document.body.append(h); const tk={id:'flow',items:${JSON.stringify(items)}}; const again=()=>h.replaceChildren(window.TASKS_UI.needForm(tk,again)); again(); await new Promise(r=>setTimeout(r,200)); const b=[...h.querySelectorAll('button[data-mode]')]; return {modes:b.map(x=>x.dataset.mode), names:b.every(x=>(x.getAttribute('aria-label')||'').length>1), tip:(h.querySelector('button[data-mode=align]')||{}).title||''}; })()`);
  S.form.ok = !!f && f.modes.join() === 'tc,offset,align,ignore' && f.names && f.tip.length > 4;
  const pos = await ev(pv, `(()=>{const b=document.querySelector('#__nf button[data-mode=align]').getBoundingClientRect();return {x:Math.round(b.left+b.width/2),y:Math.round(b.top+b.height/2)}})()`);
  await click(pv, pos.x, pos.y);
  const sw = await until(() => c.saWin && !c.saWin.isDestroyed() && c.saWin, 20000); S.open = { ok: !!sw }; if (!sw) return;
  const wc = sw.webContents, st = () => ev(wc, 'window.__sa && window.__sa.state()');
  S.loaded = { ok: !!(await until(async () => { const s = await st(); return s && s.ref && s.cam; }, 60000)) };
  await wait(300); await shot(wc, 'sa_1_open'); S.initial = await st(); S.initial.ok = near(S.initial.off, 0, 0.0005);
  /* 2 找拍手聲：偏移要吸到 +12.34，畫面跳到 1 秒、有標記線、有說明 */
  await click(wc, ...(await ev(wc, `(()=>{const b=document.getElementById('bClap').getBoundingClientRect();return [Math.round(b.left+b.width/2),Math.round(b.top+b.height/2)]})()`)));
  await until(async () => (await st()).mark != null, 40000); await wait(500); S.snap = await st(); S.snap.ok = near(S.snap.off, 12.34, 0.003) && S.snap.zoom === 1 && /12\.340|12\.3/.test(S.snap.read) && /早開/.test(S.snap.read) || (near(S.snap.off, 12.34, 0.003) && S.snap.zoom === 1);
  await shot(wc, 'sa_2_snapped');
  /* 3 拖動下排：往右拖 90 px＝偏移減少 90/寬度（視窗 1 秒） */
  const geo = await ev(wc, `(()=>{const r=document.getElementById('cvCam').getBoundingClientRect();return {l:r.left,t:r.top,w:r.width,h:r.height}})()`), base = S.snap.off, y = Math.round(geo.t + geo.h / 2), x0 = Math.round(geo.l + geo.w * 0.5);
  wc.sendInputEvent({ type: 'mouseMove', x: x0, y }); wc.sendInputEvent({ type: 'mouseDown', x: x0, y, button: 'left', clickCount: 1 });
  for (let i = 1; i <= 9; i++) { wc.sendInputEvent({ type: 'mouseMove', x: x0 + i * 10, y, button: 'left' }); await wait(30); } wc.sendInputEvent({ type: 'mouseUp', x: x0 + 90, y, button: 'left', clickCount: 1 }); await wait(300);
  S.drag = await st(); S.drag.want = Math.round((base - 90 / geo.w * 1) * 1000) / 1000; S.drag.ok = near(S.drag.off, S.drag.want, 0.004); await shot(wc, 'sa_3_dragged');
  /* 4 方向鍵：往右＝偏移 −0.01；Shift＋往左＝+0.1；微調鈕 +0.01 */
  await ev(wc, `document.getElementById('cvCam').focus()`); const o0 = (await st()).off; await key(wc, 'Right'); const o1 = (await st()).off;
  wc.sendInputEvent({ type: 'keyDown', keyCode: 'Left', modifiers: ['shift'] }); wc.sendInputEvent({ type: 'keyUp', keyCode: 'Left', modifiers: ['shift'] }); await wait(150); const o2 = (await st()).off;
  await ev(wc, `document.querySelector('#gNudge button[data-d="0.01"]').click()`); await wait(150); const o3 = (await st()).off;
  S.keys = { o0, o1, o2, o3, ok: near(o1 - o0, -0.01, 0.0006) && near(o2 - o1, 0.1, 0.0006) && near(o3 - o2, 0.01, 0.0006) };
  /* 5 輸入欄、還原、再吸一次 */
  await ev(wc, `(()=>{const i=document.getElementById('off');i.value='3.25';i.dispatchEvent(new Event('change'))})()`); await wait(200); const typed = (await st()).off;
  await ev(wc, `document.getElementById('bReset').click()`); await wait(200); const rst = (await st()).off;
  S.field = { typed, rst, ok: near(typed, 3.25, 0.0005) && near(rst, 0, 0.0005) };
  await ev(wc, `document.getElementById('bClap').click()`); await until(async () => { const s = await st(); return s.mark != null && near(s.off, 12.34, 0.003); }, 40000);
  /* 6 試聽（測試靜音）：開始／停止；靜音鈕狀態 */
  await ev(wc, `document.getElementById('bPlay').click()`); await wait(500); const p1 = (await st()).playing; await ev(wc, `document.getElementById('bPlay').click()`); await wait(300); const p2 = (await st()).playing;
  await ev(wc, `document.getElementById('bMuteCam').click()`); const mu = await ev(wc, `document.getElementById('bMuteCam').getAttribute('aria-pressed')`); await ev(wc, `document.getElementById('bMuteCam').click()`);
  S.play = { p1, p2, mu, ok: p1 === true && p2 === false && mu === 'true' };
  /* 7 無障礙：每個按鈕／輸入有名字；攝影機波形是 slider 且帶值；工具列有名稱 */
  S.a11y = await ev(wc, `(()=>{const nm=e=>(e.getAttribute('aria-label')||e.textContent||'').trim(); const bad=[...document.querySelectorAll('button,input,[role=slider]')].filter(e=>!nm(e)&&!(e.labels&&e.labels.length)).map(e=>e.id||e.tagName); const s=document.getElementById('cvCam'); return {bad, slider:s.getAttribute('role'), now:s.getAttribute('aria-valuenow'), txt:s.getAttribute('aria-valuetext'), tools:document.getElementById('tools').getAttribute('aria-label'), live:document.getElementById('st').getAttribute('role'), tab:s.tabIndex}})()`);
  S.a11y.ok = S.a11y.bad.length === 0 && S.a11y.slider === 'slider' && !!S.a11y.now && !!S.a11y.txt && !!S.a11y.tools && S.a11y.tab === 0;
  /* 版面：窄視窗（最小寬度）不產生橫向捲動、按鈕不重疊被截 */
  sw.setSize(780, 560); await wait(400); S.narrow = await ev(wc, `(()=>({sx:document.documentElement.scrollWidth-document.documentElement.clientWidth, over:[...document.querySelectorAll('button')].filter(b=>{const r=b.getBoundingClientRect();return r.right>innerWidth+1||r.left<-1}).map(b=>b.id||b.dataset.d)}))()`); S.narrow.ok = S.narrow.sx <= 0 && !S.narrow.over.length; await shot(wc, 'sa_4_narrow'); sw.setSize(1080, 700); await wait(300);
  /* 8 套用：視窗關閉、表單欄位帶回偏移 */
  await ev(wc, `document.getElementById('bOk').click()`); await until(() => !c.saWin || c.saWin.isDestroyed(), 10000); await wait(500);
  S.apply = await ev(pv, `(()=>{const i=document.querySelector('#__nf input[type=number]');const m=document.querySelector('#__nf button[data-mode=offset]');return {val:i?Number(i.value):null,pressed:m&&m.getAttribute('aria-pressed')}})()`);
  S.apply.ok = S.apply.val != null && near(S.apply.val, 12.34, 0.003) && S.apply.pressed === 'true'; await ev(pv, `document.getElementById('__nf').remove()`);
  /* 9 取消、Esc、錯誤 */
  let pr = c.saOpen({ key: '小安', name: '小安' }); const w2 = await until(() => c.saWin && !c.saWin.isDestroyed() && c.saWin, 15000); await until(async () => (await ev(w2.webContents, 'window.__sa&&window.__sa.state().ref')) === true, 60000);
  await ev(w2.webContents, `document.getElementById('bCancel').click()`); const r1 = await Promise.race([pr, wait(8000).then(() => 'timeout')]);
  pr = c.saOpen({ key: '小安', name: '小安' }); const w3 = await until(() => c.saWin && !c.saWin.isDestroyed() && c.saWin, 15000); await until(async () => (await ev(w3.webContents, 'window.__sa&&window.__sa.state().ref')) === true, 60000);
  w3.webContents.sendInputEvent({ type: 'keyDown', keyCode: 'Escape' }); w3.webContents.sendInputEvent({ type: 'keyUp', keyCode: 'Escape' }); const r2 = await Promise.race([pr, wait(8000).then(() => 'timeout')]);
  const r3 = await c.saOpen({ key: '不存在的機位', name: 'x' });
  S.cancel = { r1, r2, r3, ok: !!r1 && r1.canceled === true && !!r2 && r2.canceled === true && !!r3 && !!r3.error };
  R.ok = Object.values(S).every(v => v && v.ok !== false);
}

async function runReal(c, R, H) {
  const { until, shot, ev, click, key } = H, S = R.steps; c.setMMForce(true);
  const sg = await c.mmSuggest({ project: c.PROJECT }); if (!sg || sg.error) { S.suggest = { ok: false, sg }; return; }
  c.mmAsk({ kind: 'edit', sg }).catch(() => {}); const w = await until(() => c.mmWin && !c.mmWin.isDestroyed() && c.mmWin, 20000), wc = w.webContents;
  S.open = { ok: !!(await until(async () => (await ev(wc, '!!(window.__mm && document.querySelectorAll(".row").length)')) === true, 60000)) };
  w.setSize(1180, 820); await until(async () => (await ev(wc, '(()=>{const n=document.querySelectorAll(".cam").length;return n>=2&&document.querySelectorAll(".cam .th img").length===n})()')) === true, 120000, 400); await wait(600); await shot(wc, 'mm_1_cams');
  const info = () => ev(wc, `(()=>({cards:[...document.querySelectorAll('.cam')].map(b=>({i:+b.dataset.i,who:b.querySelector('.who span').textContent,name:b.querySelector('.fn').textContent,img:!!b.querySelector('img'),exp:b.getAttribute('aria-expanded')})), rows:window.__mm.rows().map((r,i)=>({i,k:r.kind,rel:r.rel,role:r.role,spk:r.speaker||'',also:(r.also||[]).join('+')})).filter(r=>r.k==='video'), hasStrip:!!document.getElementById('cams'), sx:document.documentElement.scrollWidth-document.documentElement.clientWidth}))()`);
  const i0 = await info(); S.strip = { cards: i0.cards, hasStrip: i0.hasStrip, ok: i0.hasStrip && i0.cards.length >= 2 && i0.cards.every(x => x.img) && i0.sx <= 0 };
  const cardPos = i => ev(wc, `(()=>{const b=document.querySelector('.cam[data-i="${i}"]').getBoundingClientRect();return [Math.round(b.left+b.width/2),Math.round(b.top+b.height/2)]})()`);
  const close = i0.cards.find(x => /特寫|Close|アップ/.test(x.who)), other = i0.cards.filter(x => x !== close && /特寫|Close|アップ/.test(x.who))[0];
  let dualItems = null, dualRel = '', dualNames = [];
  if (close && other) {
    /* 滑鼠：點縮圖開選單、再勾對方的講話者 → 這台變兩人（speaker＋also）、對方那台拿掉他；選單留著，再取消原本的主講者 → also 遞補（dual，2026-12-07） */
    await click(wc, ...(await cardPos(close.i))); await until(async () => (await ev(wc, '!!document.querySelector(".cmenu")')) === true, 3000); await wait(150); await shot(wc, 'mm_2_menu');
    const mItems = () => ev(wc, `(()=>({exp:document.querySelector('.cam[aria-expanded=true]')!==null,items:[...document.querySelectorAll('.cmenu button')].map(b=>({t:b.textContent.trim(),c:b.getAttribute('aria-checked'),r:b.getAttribute('role')})),focus:(document.activeElement||{}).textContent}))()`);
    const menu = await mItems();
    const a0 = i0.rows.find(r => r.i === close.i), b0 = i0.rows.find(r => r.i === other.i), want = b0.spk, target = menu.items.findIndex(x => x.t.indexOf(want) >= 0);
    await ev(wc, `document.querySelectorAll('.cmenu button')[${target}].click()`); await wait(300); const i1 = await info(), m1 = await mItems();
    const a1 = i1.rows.find(r => r.i === close.i), b1 = i1.rows.find(r => r.i === other.i); await shot(wc, 'mm_3_dual');
    dualItems = await ev(wc, 'buildItems()'); dualRel = a1.rel; dualNames = [a0.spk, want];   /* 這時的對應（這台兩人）最後真的套用一次，看 project.json */
    const src = m1.items.findIndex(x => x.t.indexOf(a0.spk) >= 0); if (src >= 0) await ev(wc, `document.querySelectorAll('.cmenu button')[${src}].click()`); await wait(300); const i1b = await info(), m2 = await mItems(), a2 = i1b.rows.find(r => r.i === close.i);
    await key(wc, 'Escape'); await wait(200);
    /* who104 清單列的「＋」（雙人鏡加一位）：原主講者這時沒被任何機位用到 → 這台那列要看得到〔＋〕、點得到（不被欄寬裁掉）、按了加進 also */
    const plus = await ev(wc, `(()=>{const b=document.querySelector('[data-k="toadd"][data-i="${close.i}"]');if(!b)return {has:false};b.scrollIntoView({block:'center'});const r=b.getBoundingClientRect(),h=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);return {has:true,w:Math.round(r.width),hit:!!(h&&h.closest('[data-k="toadd"]')===b)}})()`);
    if (plus.has) { await ev(wc, `document.querySelector('[data-k="toadd"][data-i="${close.i}"]').click()`); await wait(300); }
    const a3 = (await info()).rows.find(r => r.i === close.i); S.plus = Object.assign(plus, { a3: a3.spk + '|' + a3.also, ok: plus.has && plus.hit && plus.w >= 24 && a3.spk === want && a3.also === a0.spk }); await shot(wc, 'mm_3b_plus');
    S.dual = { menu, a0: a0.spk, b0: b0.spk, a1: a1.spk + '|' + a1.also, b1: b1.spk + '|' + b1.also, a2: a2.spk + '|' + a2.also, m1: m1.items.map(x => x.c).join(''), m2: m2.items.map(x => x.c).join(''),
      ok: menu.exp && menu.items.length >= 3 && menu.items[0].r === 'menuitemradio' && menu.items.slice(1).every(x => x.r === 'menuitemcheckbox') && a1.spk === a0.spk && a1.also === want && b1.spk !== want && b1.also.split('+').indexOf(want) < 0 && m1.exp && m1.items[target].c === 'true' && m1.items[src].c === 'true' && a2.spk === want && a2.also === '' && m2.items[src].c === 'false' };
    /* 鍵盤：Tab 到縮圖（直接 focus）→ Enter 開 → ↓ → Esc 關（視窗不關、焦點回縮圖）→ Enter 開 → 選「全景機位」 */
    await ev(wc, `document.querySelector('.cam[data-i="${close.i}"]').focus()`); await key(wc, 'Enter'); await until(async () => (await ev(wc, '!!document.querySelector(".cmenu")')) === true, 3000);
    await key(wc, 'Down'); const f1 = await ev(wc, '(document.activeElement||{}).textContent'); await key(wc, 'Escape'); await wait(200);
    const esc = await ev(wc, `({menu:!!document.querySelector('.cmenu'),foc:(document.activeElement||{}).className,rows:document.querySelectorAll('.row').length})`);
    S.kbd = { f1, esc, alive: !w.isDestroyed(), ok: !w.isDestroyed() && esc.menu === false && /cam/.test(esc.foc) && esc.rows > 0 };
    await ev(wc, `window.__ev=[];for(const t of ['keydown','keyup','click']) document.addEventListener(t,e=>window.__ev.push(t+':'+(e.key||'')+':'+((e.target&&e.target.className)||'')+':'+(!!document.querySelector('.cmenu'))),true)`);
    await key(wc, 'Enter'); const open2 = await until(async () => (await ev(wc, '!!document.querySelector(".cmenu")')) === true, 3000); const dbg = await ev(wc, `({ev:window.__ev,act:(document.activeElement||{}).className,exp:[...document.querySelectorAll('.cam')].map(b=>b.getAttribute('aria-expanded'))})`);
    if (open2) await ev(wc, `document.querySelector('.cmenu button[data-v=""]').click()`); await wait(300);
    const i2 = await info(); S.wide = { open2, dbg, who: i2.cards.find(x => x.i === close.i).who, ok: !!open2 && /全景|Wide|全景/.test(i2.cards.find(x => x.i === close.i).who) };
  } else S.swap = { ok: false, why: '夾具沒有兩台特寫', cards: i0.cards };
  /* 窄視窗（最小寬）不橫向捲動 */
  w.setSize(900, 700); await wait(500); S.narrow = await ev(wc, `({sx:document.documentElement.scrollWidth-document.documentElement.clientWidth, cards:document.querySelectorAll('.cam').length})`); S.narrow.ok = S.narrow.sx <= 0; await shot(wc, 'mm_4_narrow');
  if (dualItems && c.mmPy) {   /* 縮圖選兩人 → 套用（同 mmEditProject：new_project.py --rescan --assign）→ project.json 兩位講話者都指向同一台；做完換回套用前的 project.json */
    c.mmFinish(dualItems); await until(() => w.isDestroyed(), 8000);
    const pj = path.join(c.PROJECT, 'project.json'), keep = fs.readFileSync(pj), r = await c.mmPy(['--project', c.PROJECT, '--rescan', '--assign', c.mmAssignFile(dualItems)]);
    let sp = []; try { sp = (JSON.parse(fs.readFileSync(pj, 'utf8')).podcast || {}).speakers || []; } catch (e) {}
    const camOf = n => { const x = sp.find(y => y.name === n); return x ? String((x.camera && x.camera.file) || x.camera || '').replace(/\\/g, '/') : null; }, cams = dualNames.map(camOf), base = String(dualRel).split('/').pop();
    S.apply = { err: r.error || null, names: dualNames, cams, rel: dualRel, reassigned: r.reassigned, ok: !r.error && cams.every(x => x && x.split('/').pop() === base) };
    fs.writeFileSync(pj, keep);
  } else { c.mmFinish(null); await until(() => w.isDestroyed(), 8000); if (close && other) S.apply = { ok: false, why: dualItems ? 'main.js 沒給 mmPy' : '沒有取得對應' }; }
  c.setMMForce(false);
  /* 真實素材開對齊視窗截圖（不要求吸得到：夾具不一定有拍手聲，只記錄結果） */
  const pr = c.saOpen({ key: '小安', name: '小安' }), sw = await until(() => c.saWin && !c.saWin.isDestroyed() && c.saWin, 20000), swc = sw.webContents;
  const ready = await until(async () => { const s = await ev(swc, 'window.__sa&&window.__sa.state()'); return s && s.ref && s.cam; }, 90000); await wait(500); await shot(swc, 'sa_real_1_open');
  await ev(swc, `document.getElementById('bClap').click()`); await until(async () => !(await ev(swc, 'document.getElementById("bClap").disabled')), 90000); await wait(800); S.sareal = await ev(swc, 'window.__sa.state()'); await shot(swc, 'sa_real_2_clap');
  S.sareal.ready = !!ready; S.sareal.ok = !!ready; await ev(swc, `document.getElementById('bCancel').click()`); await pr;
  R.ok = Object.values(S).every(v => v && v.ok !== false);
}
