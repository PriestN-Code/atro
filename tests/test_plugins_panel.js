/* 外掛面板純邏輯（由 test_plugins.js 呼叫）：U3 參數管線節流／放開補送／非 live 250 ms、ops＝一個復原點、reelHost 路徑存取與夾值、markdown 轉換 */
module.exports = function ({ assert, W, ROOT, PARAMS }) {
  const PP = require('../desktop/plugin_panel.js');
  /* 假時鐘 */
  function clock() { let t = 0, id = 0; const q = new Map(); return { now: () => t, setT: (f, ms) => { q.set(++id, [t + ms, f]); return id; }, clrT: i => q.delete(i), tick(ms) { const end = t + ms; for (;;) { let best = null; for (const [i, [at]] of q) if (at <= end && (!best || at < q.get(best)[0])) best = i; if (best == null) break; const [at, f] = q.get(best); q.delete(best); t = Math.max(t, at); f(); } t = end; } }; }

  { /* live：30 次／0.3 秒拖動 → 送 ≤ 15 次／秒；放開補送精確值並 commit 一次 */
    const c = clock(), sent = [], commits = []; const p = PP.createPipe({ live: true, now: c.now, setT: c.setT, clrT: c.clrT, send: v => sent.push([c.now(), v]), commit: v => commits.push(v) });
    for (let i = 1; i <= 30; i++) { p.input(i / 100); c.tick(10); }
    assert.ok(sent.length <= 6 && sent.length >= 3, '0.3 秒內最多約 5 次，實際 ' + sent.length);
    for (let i = 1; i < sent.length; i++) assert.ok(sent[i][0] - sent[i - 1][0] >= 66, '間隔 ≥ 66ms');
    p.release(0.3); assert.deepStrictEqual(commits, [0.3]); assert.strictEqual(sent[sent.length - 1][1], 0.3, '放開補送最後一次精確值');
    c.tick(1000); assert.deepStrictEqual(commits, [0.3], '不重複 commit');
    const n = sent.length; p.input(0.5); p.release(0.5); assert.strictEqual(sent.length, n + 1, '一次點選＝只送一次，不重送'); assert.strictEqual(commits.length, 2);
    W('管線：live 拖動 ≤15 次／秒、放開補送、只 commit 一次'); }
  { /* 非 live：拖動中只 preview；放開 250 ms 後才 commit；連續放開只做最後一次 */
    const c = clock(), prev = [], sent = [], commits = []; const p = PP.createPipe({ live: false, now: c.now, setT: c.setT, clrT: c.clrT, preview: v => prev.push(v), send: v => sent.push(v), commit: v => commits.push(v) });
    for (let i = 0; i < 20; i++) { p.input(i); c.tick(16); } assert.strictEqual(sent.length, 0, '非 live 不送'); assert.strictEqual(commits.length, 0); assert.strictEqual(prev.length, 20);
    p.release(19); c.tick(249); assert.strictEqual(commits.length, 0, '250ms 內不套用'); p.input(25); c.tick(100); p.release(25); c.tick(249); assert.strictEqual(commits.length, 0, '又動＝重新計時'); c.tick(2); assert.deepStrictEqual(commits, [25], '只做最後一次');
    p.release(1); p.release(2); c.tick(300); assert.deepStrictEqual(commits, [25, 2], '連續放開＝最後一次'); p.release(3); p.cancel(); c.tick(500); assert.deepStrictEqual(commits, [25, 2], 'cancel 不套用');
    W('管線：非 live 放開 250 ms 後套用、連續動只做最後一次'); }

  /* 假 store：復原堆疊語意跟 reel/shell.js 的 edit／editSettings／batch 一致（真 store 在 Electron 測） */
  function fakeStore() {
    const S = { story: [{ id: 's1', in_s: 0, out_s: 4 }, { id: 's2', in_s: 0, out_s: 2 }, { id: 's3', in_s: 0, out_s: 1 }], undo: [], batch: 0, sel: ['s1'], settings: { audio: { duck: true, duck_db: -10, loudnorm: true, lufs: -14, music_fade_in: 0.3 }, captions: { style: { preset: 'clean', size: 1, pos: 'under' } }, export: { preset: 'ig' } }, live: [], t: 0, data: { music: [], dir: '/p' } };
    const snap = l => JSON.parse(JSON.stringify({ l, story: S.story, settings: S.settings }));
    const st = { story: S.story, data: S.data, view: { t: 0 }, undo: S.undo, S,
      selected: () => S.sel.slice(), clip: id => S.story.find(c => c.id === id), settings: () => S.settings, run: (n, ...a) => { S.live.push([n, ...a]); }, setTime: t => { S.t = t; st.view.t = t; }, total: () => 7, clipDur: c => (c.out_s - c.in_s) / (c.speed || 1),
      edit(l, fn) { const b = JSON.stringify(S.story); fn(S.story); if (b === JSON.stringify(S.story)) return false; if (!S.batch) S.undo.push({ l, story: JSON.parse(b), settings: JSON.parse(JSON.stringify(S.settings)) }); return true; },
      editSettings(l, patch) { if (!S.batch) S.undo.push(snap(l)); const mg = (a, b) => { for (const k of Object.keys(b)) a[k] = b[k] && typeof b[k] === 'object' && !Array.isArray(b[k]) ? mg(a[k] || {}, b[k]) : b[k]; return a; }; mg(S.settings, patch); return true; },
      setSettings(patch) { const mg = (a, b) => { for (const k of Object.keys(b)) a[k] = b[k] && typeof b[k] === 'object' ? mg(a[k] || {}, b[k]) : b[k]; return a; }; mg(S.settings, patch); },
      batch(l, fn) { const j0 = JSON.stringify(snap(l)); S.undo.push(snap(l)); S.batch++; let r; try { r = fn(); } finally { S.batch--; } if (JSON.stringify(snap(l)) === j0) S.undo.pop(); return r; },
      setTarget: s => { S.target = s; }, addMusic: f => Promise.resolve({ ok: true, f }), select(k, id) { S.sel = id ? [id] : []; }, selectMany(ids) { S.sel = ids; } };
    return st;
  }
  const mkHost = store => PP.reelHost(store, PARAMS, { t: (k, p) => k + (p ? JSON.stringify(p) : '') });

  return (async () => {
    { const st = fakeStore(), h = mkHost(st);
      const r = await PP.applyOps(h, [{ cmd: 'reel.set_param', args: { path: 'clip.color.brightness', value: 0.3 } }, { cmd: 'reel.set_param', args: { path: 'clip.gain', value: 3 } }, { cmd: 'reel.set_param', args: { path: 'settings.audio.duck_db', value: -20 } }, { cmd: 'reel.seek', args: { t: 2.5 } }, { cmd: 'reel.target', args: { seconds: 30 } }], 'plugin X');
      assert.ok(r.ok && r.done === 5, JSON.stringify(r)); assert.strictEqual(st.undo.length, 1, '5 個動作＝1 個復原點'); assert.strictEqual(st.undo[0].l, 'plugin X');
      assert.deepStrictEqual(st.story[0].color, { preset: 'none', brightness: 0.3, contrast: 1, saturation: 1 }); assert.strictEqual(st.story[0].gain_db, 3); assert.strictEqual(st.S.settings.audio.duck_db, -20); assert.strictEqual(st.S.t, 2.5); assert.strictEqual(st.S.target, 30);
      assert.strictEqual(st.undo[0].story[0].color, undefined, '復原點是動作前的樣子'); assert.strictEqual(st.undo[0].settings.audio.duck_db, -10);
      assert.strictEqual(st.S.batch, 0);
      /* 沒有變化＝不留復原點 */ await PP.applyOps(h, [{ cmd: 'reel.set_param', args: { path: 'clip.gain', value: 3 } }], 'noop'); assert.strictEqual(st.undo.length, 1, '沒變就沒有新復原點');
      /* 夾值：外掛丟超出範圍的值 */ await PP.applyOps(h, [{ cmd: 'reel.set_param', args: { path: 'settings.audio.lufs', value: 0 } }, { cmd: 'reel.set_param', args: { path: 'clip.color.brightness', value: 9 } }], 'clamp');
      assert.strictEqual(st.S.settings.audio.lufs, -5, 'lufs 0 → -5'); assert.strictEqual(st.story[0].color.brightness, 0.3);   /* col1：窄範圍 */
      /* 失敗的動作被記錄、其餘照做 */ const r2 = await PP.applyOps(h, [{ cmd: 'reel.nope' }, { cmd: 'reel.set_param', args: { path: 'logic.x', value: 1 } }, { cmd: 'reel.seek', args: { t: 1 } }], 'bad'); assert.ok(!r2.ok && r2.failed.length === 2 && r2.done === 1, JSON.stringify(r2));
      W('ops：一次回應＝一個復原點、動作前快照、沒變不留點、夾值、失敗項回報'); }
    {
      /* 片段欄位：全預設就刪 color；scope all 一次 edit；套到全部 */
      const st = fakeStore(), h = mkHost(st);
      h.commit('clip.color.saturation', 1.5, 'selected'); assert.strictEqual(st.story[0].color.saturation, 1.5); h.commit('clip.color.saturation', 1, 'selected'); assert.strictEqual(st.story[0].color, undefined, '回到預設就刪欄位（同 inspector）');
      const n0 = st.undo.length; h.commit('clip.color.preset', 'warm', 'all'); assert.strictEqual(st.undo.length, n0 + 1, 'scope all＝一次 edit'); assert.ok(st.story.every(c => c.color.preset === 'warm'));
      h.commit('clip.gain', 2.26, 'selected'); assert.strictEqual(st.story[0].gain_db, 2.5, '音量取 0.5 dB 步');
      st.story[0].color = { preset: 'cool', brightness: 0.2, contrast: 1.1, saturation: 1 }; const n1 = st.undo.length; assert.ok(h.exec({ cmd: 'reel.apply_to_all', args: { paths: ['clip.color'] } }).ok); assert.ok(st.story.every(c => c.color.preset === 'cool' && c.color.brightness === 0.2)); assert.strictEqual(st.undo.length, n1 + 1);
      st.S.sel = []; assert.strictEqual(h.hasTarget('clip.color.brightness', 'selected'), false); assert.strictEqual(h.hasTarget('settings.audio.lufs', 'selected'), true); assert.ok(h.exec({ cmd: 'reel.apply_to_all', args: { paths: ['clip.color'] } }).error);
      st.S.sel = ['s1']; assert.strictEqual(h.get('clip.color.preset', 'selected'), 'cool'); assert.strictEqual(h.get('settings.audio.lufs', 'selected'), -5 === st.S.settings.audio.lufs ? -5 : -14); assert.strictEqual(h.get('settings.export.preset'), 'ig');
      h.live('clip.color.brightness', 0.4, 'selected'); assert.deepStrictEqual(st.S.live[st.S.live.length - 1], ['color.live', 's1', { brightness: 0.4 }]); assert.strictEqual(h.live('clip.gain', 1, 'selected'), false, 'gain 不是 live'); assert.strictEqual(h.live('clip.color.brightness', 1, 'all'), false, 'scope all 不走 live');
      h.commit('settings.export.preset', 'tiktok'); assert.strictEqual(st.S.settings.export.preset, 'tiktok');
      W('reelHost：片段欄位同 inspector 規則、scope all 一次 edit、套到全部、live 只走 color.live'); 
    { const st = fakeStore(), h = mkHost(st); st.S.story[0].audio_fx = { on: true, deess: 2, base: 6 };   /* 新每軌預設 ⑥：外掛調旋鈕不能把 base／deess 丟掉 */
      const r = await PP.applyOps(h, [{ cmd: 'reel.set_param', args: { path: 'clip.audio_fx.bright', value: 4 } }]); assert.ok(r.ok, 'set_param bright');
      assert.deepStrictEqual(st.S.story[0].audio_fx, { on: true, bright: 4, deess: 2, base: 6 }, '外掛調旋鈕保留 base／deess：' + JSON.stringify(st.S.story[0].audio_fx));
      W('reelHost：外掛調人聲優化旋鈕保留 base:6 與去齒音'); }

      /* snapshot 公開格式 */
      const sn = h.snapshot(); assert.strictEqual(sn.format, 1); assert.strictEqual(sn.clips.length, 3); assert.deepStrictEqual(sn.clips.map(c => c.start_s), [0, 4, 6]); assert.ok(!('logic' in sn)); assert.deepStrictEqual(Object.keys(sn.settings).sort(), ['audio', 'captions', 'export']);
      W('snapshot v1：片段成片時間、只含公開欄位');
      /* talk host：全部走 CMD */
      const calls = []; const CMD = { run: async (id, a) => { calls.push([id, a]); return id === 'tx.captionsStyle' ? { ok: true, result: { preset: a.preset || 'bold' } } : id === 'state.get' ? { ok: true, result: { vol: 80 } } : { ok: true, result: null }; } };
      const th = PP.talkHost(CMD, PARAMS, {}); await th.refresh(); { assert.strictEqual(th.get('talk.captions.preset'), 'bold'); assert.strictEqual(th.get('talk.audio.volume'), 80); await th.commit('talk.captions.preset', 'box'); await th.commit('talk.audio.volume', 999); assert.deepStrictEqual(calls.slice(-2), [['tx.captionsStyle', { preset: 'box' }], ['audio.volume', { v: 130 }]]);
        await PP.applyOps(th, [{ cmd: 'tl.seek', args: { t: 3 } }], 'x'); assert.deepStrictEqual(calls[calls.length - 1], ['tl.seek', { t: 3 }]); W('talkHost：全部走 CMD（字幕預設、音量夾到 130、seek）'); }
    }
    {
      const html = PP.md('# T\n\n- a **b** `c`\n\n| x | y |\n|---|---|\n| 1 | 2 |\n\n```js\n<b>\n```\n'); assert.ok(/<h1>T<\/h1>/.test(html) && /<li>a <b>b<\/b> <code>c<\/code><\/li>/.test(html) && /<th>x<\/th>/.test(html) && /&lt;b&gt;/.test(html) && !/<b>\n/.test(html)); W('markdown 轉換（說明頁）');
    }
  })();
};
