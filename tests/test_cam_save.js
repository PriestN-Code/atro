/* G3 錄影＋錄音：camSave（MP4＝重新封裝不轉檔；webm＝轉 mp4（硬體編碼優先）→登記 project.json media.extra）的節點測試。
   從 desktop/main.js 把 camAccess／camProj／camSave 抽出來，用假環境跑（不需要 Electron）。
   用法：node tests/test_cam_save.js */
const fs = require('fs'), os = require('os'), path = require('path'), cp = require('child_process');
const src = fs.readFileSync(path.join(__dirname, '..', 'desktop', 'main.js'), 'utf8');
const a = src.indexOf('async function camAccess()'), b = src.indexOf('function reelEdit(a) {');
if (a < 0 || b < a) { console.error('找不到 camSave 區塊'); process.exit(1); }
const body = src.slice(a, b);
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'g3cam-')); let fail = 0; const ok = (c, m) => { if (!c) { fail++; console.error('✗', m); } else console.log('✓', m); };
const proj = path.join(tmp, '專案'); fs.mkdirSync(proj); fs.writeFileSync(path.join(proj, 'project.json'), JSON.stringify({ name: 't', media: { dir: '' } }));
const ffmpeg = process.env.FFMPEG || 'ffmpeg';
const webm = path.join(tmp, 'in.webm');
const r = cp.spawnSync(ffmpeg, ['-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc=s=640x360:r=25:d=2', '-f', 'lavfi', '-i', 'sine=f=440:d=2', '-c:v', 'libvpx', '-c:a', 'libopus', webm]);
if (r.status !== 0) { console.log('跳過：ffmpeg 沒有 libvpx／libopus', String(r.stderr).slice(0, 120)); fs.rmSync(tmp, { recursive: true, force: true }); process.exit(0); }
process.env.EDITDESK_FAKE_MIC = '';
const AS = { writeAtomic: (f, t) => { fs.writeFileSync(f + '.tmp', t); fs.renameSync(f + '.tmp', f); } };
const LOCUI = { t: k => k };   /* i18n2：camSave 的錯誤字走 LOCUI.t；這個測試只看 ok／error 有沒有，不比對字 */
const mk = new Function('fs', 'path', 'PROJECT', 'S', 'samePath', 'readJson', 'AS', 'fwd', 'home', 'TOOLS', 'MAC', 'require', 'log', 'isRecentProj', 'LOCUI', body + '\nreturn { camSave, camAccess };');
const fwd = p => String(p || '').replace(/\\/g, '/');
const stat = { camera: 'granted', microphone: 'granted' }, asked = [];
const req = n => n === 'electron' ? { systemPreferences: { getMediaAccessStatus: k => stat[k], askForMediaAccess: async k => { asked.push(k); stat[k] = 'granted'; return true; } } } : require(n);
const M = mk(fs, path, proj, { recent: [] }, (x, y) => path.resolve(x) === path.resolve(y), f => { try { return JSON.parse(fs.readFileSync(f, 'utf8')); } catch (e) { return null; } }, AS, fwd, x => x, { ffmpeg }, process.platform === 'darwin', req, () => {}, () => false /* 測的專案就是目前專案，不走最近清單授權 */, LOCUI);
(async () => {
  const bad = await M.camSave({ project: proj, data: new Uint8Array(10) }); ok(!bad.ok, '空資料被拒');
  const nop = await M.camSave({ project: path.join(tmp, '沒有'), data: fs.readFileSync(webm) }); ok(!nop.ok, '不是專案被拒');
  const j = await M.camSave({ project: proj, data: new Uint8Array(fs.readFileSync(webm)), mime: 'video/webm;codecs=vp8,opus' }); ok(j.ok && /\.mp4$/.test(j.file) && fs.existsSync(j.file) && /^transcode/.test(j.mode), 'webm 轉成 mp4：' + (j.error || j.file + ' ' + j.mode));
  if (j.ok) {
    ok(/素材\/自錄\/cam_\d{8}_\d{6}\.mp4$/.test(j.file), '存在 素材/自錄/cam_時間.mp4');
    ok(!fs.readdirSync(path.dirname(j.file)).some(f => /\.webm$|\.part/.test(f)), '暫存 webm／part 已清掉');
    const pr = JSON.parse(cp.spawnSync(process.env.FFPROBE || 'ffprobe', ['-v', 'error', '-show_entries', 'stream=codec_name,pix_fmt,r_frame_rate:format=duration', '-of', 'json', j.file]).stdout);
    const v = pr.streams.find(s => s.codec_name === 'h264'), au = pr.streams.find(s => s.codec_name === 'aac');
    ok(v && v.pix_fmt === 'yuv420p' && v.r_frame_rate === '30/1', '影像 H.264 yuv420p 30fps');
    ok(!!au, '聲音 AAC');
    ok(Math.abs(+pr.format.duration - 2) < 0.2, '長度約 2 秒：' + pr.format.duration);
    const spec = JSON.parse(fs.readFileSync(path.join(proj, 'project.json'), 'utf8')); ok(spec.media.extra.length === 1 && spec.media.extra[0] === j.file && spec.name === 't' && spec.media.dir === '', 'project.json media.extra 登記、其他欄位不動');
    const j2 = await M.camSave({ project: proj, data: new Uint8Array(fs.readFileSync(webm)) }); const spec2 = JSON.parse(fs.readFileSync(path.join(proj, 'project.json'), 'utf8')); ok(j2.ok && j2.file !== j.file && spec2.media.extra.length === 2, '連錄兩次檔名不撞');
  }
  { /* cam2：MediaRecorder 的 MP4（fragmented、H.264＋AAC、smpte170m 標記）→ 只重新封裝：一般 MP4、moov 在前、bt709、不重新編碼 */
    const fm = path.join(tmp, 'in_frag.mp4');
    const r2 = cp.spawnSync(ffmpeg, ['-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc=s=640x360:r=30:d=3', '-f', 'lavfi', '-i', 'sine=f=440:d=3', '-c:v', 'libx264', '-g', '30', '-pix_fmt', 'yuv420p', '-colorspace', 'smpte170m', '-color_primaries', 'smpte170m', '-color_trc', 'smpte170m', '-c:a', 'aac', '-movflags', 'frag_keyframe+empty_moov+default_base_moof', fm]);
    if (r2.status !== 0) console.log('跳過 MP4 段：ffmpeg 做不出 fragmented mp4', String(r2.stderr).slice(0, 120)); else {
      const inPk = cp.spawnSync(process.env.FFPROBE || 'ffprobe', ['-v', 'error', '-select_streams', 'v', '-show_entries', 'packet=size', '-of', 'csv=p=0', fm]).stdout.toString().trim();
      const j3 = await M.camSave({ project: proj, data: new Uint8Array(fs.readFileSync(fm)), mime: 'video/mp4;codecs=avc1.640028,mp4a.40.2' });
      ok(j3.ok && j3.mode === 'remux' && /素材\/自錄\/cam_\d{8}_\d{6}(_\d+)?\.mp4$/.test(j3.file), 'MP4 錄影：只重新封裝（mode=remux）：' + (j3.error || j3.mode));
      if (j3.ok) {
        const pr = JSON.parse(cp.spawnSync(process.env.FFPROBE || 'ffprobe', ['-v', 'error', '-show_entries', 'stream=codec_name,color_space,color_primaries,color_transfer:format=duration', '-of', 'json', j3.file]).stdout);
        const v = pr.streams.find(x => x.codec_name === 'h264');
        ok(v && v.color_space === 'bt709' && v.color_primaries === 'bt709' && v.color_transfer === 'bt709', '色彩標記改成 bt709：' + JSON.stringify(v));
        ok(pr.streams.some(x => x.codec_name === 'aac') && Math.abs(+pr.format.duration - 3) < 0.2, '有 AAC、長度約 3 秒：' + pr.format.duration);
        const outPk = cp.spawnSync(process.env.FFPROBE || 'ffprobe', ['-v', 'error', '-select_streams', 'v', '-show_entries', 'packet=size', '-of', 'csv=p=0', j3.file]).stdout.toString().trim();
        ok(outPk.split('\n').length === inPk.split('\n').length, '影像封包數不變（沒有重新編碼）：' + inPk.split('\n').length);
        const b = fs.readFileSync(j3.file), moov = b.indexOf('moov'), mdat = b.indexOf('mdat');
        ok(moov > 0 && moov < mdat && b.indexOf('moof') < 0, '一般 MP4（沒有 moof）、moov 在 mdat 前（faststart）');
        ok(!fs.readdirSync(path.dirname(j3.file)).some(f => /\.rec\.mp4$|\.part/.test(f)), '暫存 .rec.mp4／part 已清掉');
      }
      const bad2 = await M.camSave({ project: proj, data: new Uint8Array(fs.readFileSync(webm)), mime: 'video/mp4' });   /* 頁面說 mp4 但內容壞／不是 H.264 MP4 → 重新封裝失敗退轉檔 */
      ok(bad2.ok && /^transcode/.test(bad2.mode), '重新封裝失敗時退回轉檔：' + (bad2.error || bad2.mode));
    }
  }
  let ac = await M.camAccess(); ok(ac.ok && !asked.length, '兩個權限都已允許：直接通過');
  stat.camera = 'denied'; ac = await M.camAccess(); ok(!ac.ok && ac.kind === 'camera' && ac.status === 'denied', '相機被拒：回 kind=camera');
  stat.camera = 'granted'; stat.microphone = 'denied'; ac = await M.camAccess(); ok(!ac.ok && ac.kind === 'microphone', '麥克風被拒：回 kind=microphone（面板據此指向麥克風設定）');
  stat.microphone = 'not-determined'; ac = await M.camAccess(); if (process.platform === 'darwin') ok(ac.ok && asked.join() === 'microphone', '第一次（not-determined）：Mac 跳系統詢問，允許後通過'); else ok(!ac.ok && ac.kind === 'microphone' && ac.status === 'not-determined' && !asked.length, '第一次（not-determined）：非 Mac 不跳詢問，回 kind=microphone');
  fs.rmSync(tmp, { recursive: true, force: true }); console.log(fail ? '失敗 ' + fail : '全部通過'); process.exit(fail ? 1 : 0);
})().catch(e => { console.error(e); fs.rmSync(tmp, { recursive: true, force: true }); process.exit(1); });
