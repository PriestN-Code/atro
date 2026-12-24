/* aifetch「抓素材」單元測試（node desktop/webfetchtest.js；不開 Electron、不連真網路：本機假伺服器 127.0.0.1）
   類型（Content-Type／副檔名／檔頭）、大小（單檔、每次對話）、去重、授權（不明／限制拒絕、需標示寫素材出處）、路徑不進原始素材（guard）、白名單、網域允許、
   轉址、保留／捨棄（App 垃圾桶）／救回、media.extra、AI 回合復原（undoOrphans） */
const fs = require('fs'), path = require('path'), os = require('os'), http = require('http');
const WF = require('./webfetch');
const R = []; const ok = (name, cond, info) => { R.push({ name, ok: !!cond }); console.log((cond ? '✓ ' : '✗ ') + name + (cond || info === undefined ? '' : '  ' + JSON.stringify(info).slice(0, 300))); };

const PNG = Buffer.concat([Buffer.from('89504e470d0a1a0a0000000d49484452', 'hex'), Buffer.alloc(200, 7)]);
const PNG2 = Buffer.concat([Buffer.from('89504e470d0a1a0a0000000d49484452', 'hex'), Buffer.alloc(200, 9)]);
const MP3 = Buffer.concat([Buffer.from('494433', 'hex'), Buffer.alloc(500, 1)]);
const ZIP = Buffer.concat([Buffer.from('504b0304', 'hex'), Buffer.alloc(100, 0)]);
const EXE = Buffer.concat([Buffer.from('4d5a9000', 'hex'), Buffer.alloc(100, 0)]);
const ROUTES = {
  '/a.png': ['image/png', PNG], '/same.png': ['image/png', PNG], '/b.png': ['image/png', PNG2], '/s.mp3': ['audio/mpeg', MP3],
  '/x.zip': ['application/zip', ZIP], '/fake.png': ['image/png', ZIP], '/prog.jpg': ['image/jpeg', EXE], '/page': ['text/html', Buffer.from('<!doctype html><p>hi')],
  '/raw': ['application/octet-stream', PNG2], '/raw.wav': ['application/octet-stream', Buffer.concat([Buffer.from('RIFF'), Buffer.alloc(300, 2)])],
  '/v.svg': ['image/svg+xml', Buffer.from('<svg></svg>')], '/html.png': ['image/png', Buffer.from('<html><script>x</script></html>')]
};
const srv = http.createServer((q, s) => {
  const u = q.url.split('?')[0];
  if (u === '/go') { s.writeHead(302, { location: '/b.png' }); return s.end(); }
  if (u === '/huge.mp4') { s.writeHead(200, { 'content-type': 'video/mp4', 'content-length': String(300 * 1048576) }); return s.end(); }   /* 宣告 300 MB：看標頭就拒，不用真的傳 */
  if (u === '/big.mp4') { s.writeHead(200, { 'content-type': 'video/mp4' }); const ch = Buffer.alloc(256 * 1024, 3); ch.write('\x00\x00\x00\x18ftypmp42', 0, 'latin1'); let n = 0; const w = () => { while (n < 12) { n++; if (!s.write(ch)) return s.once('drain', w); } s.end(); }; return w(); }   /* 3 MB、沒有 content-length（邊下載邊算） */
  const r = ROUTES[u]; if (!r) { s.writeHead(404); return s.end(); }
  s.writeHead(200, { 'content-type': r[0], 'content-length': String(r[1].length) }); s.end(r[1]);
});

(async () => {
  await new Promise(r => srv.listen(0, '127.0.0.1', r)); const B = 'http://127.0.0.1:' + srv.address().port;
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'webfetch_')), proj = path.join(tmp, 'proj'), media = path.join(tmp, 'media');
  fs.mkdirSync(proj); fs.mkdirSync(media); fs.writeFileSync(path.join(proj, 'project.json'), JSON.stringify({ media: { dir: media } }, null, 1));
  const within = (a, b) => path.resolve(a) === path.resolve(b) || path.resolve(a).startsWith(path.resolve(b) + path.sep);
  const guard = p => !within(p, media);   /* 同 main.js mediaGuard：原始素材資料夾裡不准寫 */
  let sess = 's1';
  const F = (u, x) => WF.fetchAsset(Object.assign({ proj, url: B + u, page: B + '/page', author: '測試作者', license: 'CC0', guard, allowed: h => h === '127.0.0.1', sessKey: sess, allowHttp: true }, x || {}));

  /* 白名單／網域 */
  ok('白名單：unsplash／子網域放行', WF.hostOk('images.unsplash.com') && WF.hostOk('unsplash.com') && WF.hostOk('upload.wikimedia.org') && WF.hostOk('cdn.freesound.org') && WF.hostOk('images-assets.nasa.gov'));
  ok('白名單：非白名單與相似網域不放行', !WF.hostOk('example.com') && !WF.hostOk('evilunsplash.com') && !WF.hostOk('unsplash.com.evil.io') && !WF.hostOk(''));
  const AR = WF.allowRules(['example.com', 'bad host;rm']);
  ok('allowRules：WebSearch＋白名單 WebFetch(domain:…)＋專案允許的網域；怪字串不進', AR[0] === 'WebSearch' && AR.includes('WebFetch(domain:images.pexels.com)') && AR.includes('WebFetch(domain:example.com)') && !AR.some(x => /rm/.test(x)), AR.slice(0, 4));
  ok('siteOf：記住主網域', WF.siteOf('img.cdn.example.com') === 'example.com' && WF.siteOf('example.com') === 'example.com');
  /* 授權分類 */
  const K = s => WF.licenseKind(s).kind;
  ok('授權：免費', ['CC0', 'CC0 1.0', 'Public Domain', 'Public Domain Mark 1.0', 'Unsplash License', 'Pexels License', 'Pixabay Content License', '公眾領域'].every(x => K(x) === 'free'));
  ok('授權：需標示', ['CC BY 4.0', 'CC-BY-SA 3.0', 'Attribution 4.0', 'Creative Commons Attribution', 'NASA'].every(x => K(x) === 'credit'), ['CC BY 4.0', 'CC-BY-SA 3.0', 'Attribution 4.0', 'Creative Commons Attribution', 'NASA'].map(K));
  ok('授權：限制（NC／ND／保留所有權利／編輯用）', ['CC BY-NC 4.0', 'CC BY-ND 4.0', 'Attribution-NonCommercial', 'All rights reserved', 'Editorial use only'].every(x => K(x) === 'restricted'));
  ok('授權：不明', ['', '   ', 'unknown', '不明', 'free to use', 'Royalty free'].every(x => K(x) === 'unknown'));

  /* 授權不明／限制：拒絕、不下載 */
  const u1 = await F('/a.png', { license: '' }); ok('授權不明：拒絕（license_unknown）', !u1.ok && u1.code === 'license_unknown', u1);
  const u2 = await F('/a.png', { license: 'CC BY-NC 4.0' }); ok('授權限制：拒絕（license_restricted）', !u2.ok && u2.code === 'license_restricted', u2);
  ok('拒絕時沒寫任何檔', !fs.existsSync(path.join(proj, WF.WEB_DIR)));
  /* 網域 */
  const d1 = await F('/a.png', { allowed: () => false }); ok('非白名單、專案沒允許過：拒絕（site_not_allowed）', !d1.ok && d1.code === 'site_not_allowed', d1);
  const d2 = await WF.fetchAsset({ proj, url: 'ftp://127.0.0.1/a.png', license: 'CC0' }); ok('非 http(s)：拒絕', !d2.ok && d2.code === 'bad_url');
  const d3 = await F('/a.png', { allowHttp: false }); ok('正式模式只收 https（http 拒絕）', !d3.ok && d3.code === 'bad_url', d3);

  /* 正常：圖片 */
  const a = await F('/a.png', { title: '海邊' });
  ok('圖片：成功、待確認', a.ok && a.item.status === 'pending' && a.item.kind === 'image' && a.item.need_credit === false, a);
  const af = a.ok && path.join(proj, a.item.file);
  ok('存在 <專案>/網路素材/<網域>/', a.ok && a.item.file.startsWith(WF.WEB_DIR + '/') && fs.existsSync(af) && fs.readFileSync(af).equals(PNG), a.item && a.item.file);
  const side = a.ok && JSON.parse(fs.readFileSync(af + '.json', 'utf8'));
  ok('旁邊 .json：來源、作者、授權、時間、hash', side && side.source_url === B + '/a.png' && side.source_page === B + '/page' && side.author === '測試作者' && side.license === 'CC0' && side.fetched_at && side.sha256 && side.sha256.length === 64, side);
  ok('免費授權不寫素材出處', !fs.existsSync(path.join(proj, WF.CREDITS)));
  ok('清單 web_assets.json 一筆', WF.readMan(proj).items.length === 1 && WF.list(proj).length === 1);
  /* 去重 */
  const dup = await F('/same.png'); ok('同內容（不同網址）：去重、不多存', dup.ok && dup.dup === true && WF.readMan(proj).items.length === 1 && fs.readdirSync(path.dirname(af)).filter(f => /\.png$/.test(f)).length === 1, dup);
  /* 需標示 → 素材出處 */
  const c = await F('/b.png', { license: 'CC BY 4.0', author: 'Jane Doe', title: '山景' });
  const cr = fs.existsSync(path.join(proj, WF.CREDITS)) ? fs.readFileSync(path.join(proj, WF.CREDITS), 'utf8') : '';
  ok('CC BY：收下、need_credit、寫進素材出處.txt', c.ok && c.item.need_credit && /「山景」 Jane Doe／CC BY 4\.0／/.test(cr), cr);
  /* 類型 */
  const t1 = await F('/x.zip'); ok('壓縮檔副檔名：拒收（不下載）', !t1.ok && t1.code === 'bad_type', t1);
  const t2 = await F('/fake.png'); ok('Content-Type 寫 png、檔頭是 zip：拒收', !t2.ok && t2.code === 'bad_type' && t2.what === 'archive', t2);
  const t3 = await F('/prog.jpg'); ok('檔頭是執行檔（MZ）：拒收', !t3.ok && t3.code === 'bad_type' && t3.what === 'exec', t3);
  const t4 = await F('/page'); ok('網頁（text/html）：拒收', !t4.ok && t4.code === 'bad_type', t4);
  const t5 = await F('/v.svg'); ok('SVG：拒收', !t5.ok && t5.code === 'bad_type', t5);
  const t6 = await F('/html.png'); ok('Content-Type 寫 png、內容是 HTML：拒收', !t6.ok && t6.code === 'bad_type' && t6.what === 'html', t6);
  const t7 = await F('/raw'); ok('octet-stream 又沒有影音副檔名：拒收', !t7.ok && t7.code === 'bad_type', t7);
  const t8 = await F('/raw.wav'); ok('octet-stream＋.wav：收（音檔）', t8.ok && t8.item.kind === 'audio' && /\.wav$/.test(t8.item.file), t8);
  const t9 = await F('/s.mp3', { license: 'Pixabay Content License' }); ok('音檔 mp3：收', t9.ok && t9.item.kind === 'audio');
  ok('拒收後沒有殘留暫存檔', !fs.readdirSync(path.join(proj, WF.WEB_DIR)).some(f => /\.part$/.test(f)));
  /* 轉址 */
  const rd = await F('/go'); ok('轉址：跟著走（同內容 b.png → 去重）', rd.ok && rd.dup === true, rd);
  /* 大小 */
  const h1 = await F('/huge.mp4'); ok('單檔上限：宣告 300 MB 直接拒（too_big）', !h1.ok && h1.code === 'too_big' && h1.mb === 200, h1);
  WF.LIM.file_mb = 1; const h2 = await F('/big.mp4'); ok('單檔上限：沒宣告長度、下載中超過就停（上限暫設 1 MB）', !h2.ok && h2.code === 'too_big', h2);
  ok('超過上限沒留下半個檔', !fs.readdirSync(path.join(proj, WF.WEB_DIR), { recursive: true }).some(f => /big|\.part$/.test(String(f))));
  WF.LIM.file_mb = 200; WF.LIM.session_mb = 2; sess = 's2';
  const g1 = await F('/big.mp4'); ok('每次對話上限：超過就停（上限暫設 2 MB，檔案 3 MB）', !g1.ok && g1.code === 'session_full', g1);
  WF.LIM.session_mb = 5; sess = 's3'; const g2 = await F('/big.mp4', { title: 'big1' }); ok('換一次對話：計數重來、3 MB 收下', g2.ok, g2);
  const g3 = await F('/s.mp3', { title: 'again' }); ok('同一次對話：去重的不算用量', g3.ok && g3.dup);
  WF.LIM.session_mb = 3; const g4 = await F('/a.png?x=1'); ok('同一次對話已用 3 MB（上限 3）：再抓新檔拒絕', !g4.ok && g4.code === 'session_full', g4); WF.LIM.session_mb = 1024;
  /* 路徑不進原始素材 */
  const proj2 = path.join(media, 'nested'); fs.mkdirSync(proj2); fs.writeFileSync(path.join(proj2, 'project.json'), '{}');
  const gd = await WF.fetchAsset({ proj: proj2, url: B + '/a.png?g', license: 'CC0', guard, allowed: () => true, sessKey: 'g', allowHttp: true });
  ok('專案在原始素材資料夾裡（不在專案子資料夾）：拒寫（guard），沒建資料夾', !gd.ok && gd.code === 'guard' && !fs.existsSync(path.join(proj2, WF.WEB_DIR, '127.0.0.1')), gd);
  ok('原始素材資料夾沒有多任何檔', fs.readdirSync(media).join() === 'nested' && fs.readdirSync(proj2).join() === 'project.json', fs.readdirSync(proj2));
  /* 直接加入（完全授權） */
  const dk = await F('/b.png?k', { direct: true }); ok('直接加入：已有同內容＝去重回原本那筆', dk.ok && dk.dup);
  /* 保留／捨棄／救回 */
  const k1 = WF.setStatus(proj, a.item.id, 'kept'); ok('保留：status kept', k1.ok && k1.item.status === 'kept');
  ok('media.extra：加入、仍在網路素材資料夾', WF.mediaExtra(proj, af, true) && JSON.parse(fs.readFileSync(path.join(proj, 'project.json'), 'utf8')).media.extra[0] === af.replace(/\\/g, '/'));
  const tr = WF.setStatus(proj, c.item.id, 'trashed'), cf = path.join(proj, c.item.file);
  ok('捨棄：搬到 網路素材/_垃圾桶/（檔＋.json），不刪', tr.ok && !fs.existsSync(cf) && fs.existsSync(path.join(proj, tr.item.trash_file)) && fs.existsSync(path.join(proj, tr.item.trash_file) + '.json') && tr.item.trash_file.startsWith(WF.WEB_DIR + '/' + WF.TRASH + '/'), tr.item);
  ok('捨棄：素材出處跟著拿掉（沒有需標示的就刪檔）', !fs.existsSync(path.join(proj, WF.CREDITS)));
  ok('捨棄：list 不再列', !WF.list(proj).some(x => x.id === c.item.id));
  const back = WF.setStatus(proj, c.item.id, 'pending'); ok('救回：檔案回原位、出處回來', back.ok && fs.existsSync(cf) && /Jane Doe/.test(fs.readFileSync(path.join(proj, WF.CREDITS), 'utf8')));
  ok('media.extra：捨棄時拿掉', WF.mediaExtra(proj, af, false) && !(JSON.parse(fs.readFileSync(path.join(proj, 'project.json'), 'utf8')).media.extra));
  /* AI 回合復原 */
  const before = fs.readFileSync(path.join(proj, WF.WEB_DIR, WF.MAN), 'utf8');
  const n1 = await F('/a.png?new', { license: 'CC0' }); void n1; WF.LIM.session_mb = 1024; sess = 's9';
  const n2 = await WF.fetchAsset({ proj, url: B + '/s.mp3?z', license: 'CC0', guard, allowed: () => true, sessKey: 'zz', allowHttp: true }); void n2;
  fs.writeFileSync(path.join(proj, 'x.bin'), PNG); const nn = await F('/b.png?nn'); void nn;
  const srvBuf = Buffer.concat([Buffer.from('89504e47', 'hex'), Buffer.alloc(50, 5)]); ROUTES['/n.png'] = ['image/png', srvBuf];
  const n3 = await F('/n.png'); const after = fs.readFileSync(path.join(proj, WF.WEB_DIR, WF.MAN), 'utf8');
  fs.writeFileSync(path.join(proj, WF.WEB_DIR, WF.MAN), before);   /* aiUndo 先把清單寫回 */
  const mv = WF.undoOrphans(proj, before, after);
  ok('AI 回合復原：這回合新抓的檔搬進垃圾桶、舊的不動', n3.ok && mv.length === 1 && mv[0] === n3.item.file && !fs.existsSync(path.join(proj, n3.item.file)) && fs.existsSync(af), { mv, n3: n3.item && n3.item.file });

  srv.close(); try { fs.rmSync(tmp, { recursive: true, force: true }); } catch (e) {}
  const bad = R.filter(r => !r.ok); console.log('\n' + (R.length - bad.length) + '/' + R.length + ' 通過'); process.exit(bad.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
