/* modeldl.js —— C4-3：模型下載任務（純 Node、不碰 Electron；main.js 接線，tests/test_modeldl.js 用假伺服器測）。
   跑 core/model_dl.py ensure <id>（續傳、雜湊、備援、磁碟檢查都在 Python 那支），讀它 stdout 的 JSON 行（{id,file,done,total,speed,state[,code,detail,need_more]}），
   合成「這個模型整體」的進度（百分比、速度、剩餘秒數、目前檔名）交給 onUpdate；結束碼 0＝完成、2＝被中止（留 .part，之後按〔繼續下載〕才續，絕不自動續）、其他＝失敗。
   stop()＝送 SIGTERM（Mac 整組；Windows taskkill）；remove=true 時結束後把這個模型資料夾裡的 .part 刪掉（〔取消〕）；remove=false＝〔暫停〕。 */
'use strict';
const { spawn, spawnSync } = require('child_process'), path = require('path'), fs = require('fs');

const GB = 1 << 30;
const fmtGB = b => (b / GB >= 10 ? Math.round(b / GB) : Math.round(b / GB * 10) / 10) + '';

/* 把 Python 回報的錯誤碼換成白話；tx＝字串表（{need}／{file} 佔位符），缺鍵退回 detail */
function errText(ev, tx) {
  tx = tx || {}; const code = ev && ev.code || '', fill = s => String(s).replace('{need}', ev && ev.need_more != null ? fmtGB(ev.need_more) : '').replace('{file}', ev && ev.file || '').replace('{detail}', ev && ev.detail || '');
  if (tx[code]) return fill(tx[code]);
  return fill(tx.other || '{detail}') || (ev && ev.detail) || code;
}

class Job {
  /* o: { python, script, mid, sub?（ensure｜import｜export，缺＝ensure）, subArgs?（缺＝[mid]）, anyId?（匯入：事件的 id 是各模型的，不挑）, args?:[], env?, cwd?, total?（整體 bytes，缺＝用事件的 total 加起來）, onUpdate(state), spawnFn? } */
  constructor(o) { this.o = o; this.files = {}; this.sizes = {}; this.speeds = {}; this.state = { id: o.mid, state: 'running', pct: null, speed: 0, eta: null, done: 0, total: o.total || 0, file: '', code: '', detail: '' }; this.child = null; this.stopped = false; this.remove = false; this.t0 = Date.now(); this.lastErr = null; }
  _push(p) { Object.assign(this.state, p); try { this.o.onUpdate && this.o.onUpdate(Object.assign({}, this.state)); } catch (e) {} }
  _ev(ev) {
    if (ev && typeof ev === 'object' && (ev.imported !== undefined || ev.exported !== undefined)) { this.result = ev; if (ev.state === 'error') this.lastErr = ev; }   /* 匯入／匯出的結果行（imported／rejected／skipped／exported） */
    if (!ev || typeof ev !== 'object' || (!this.o.anyId && ev.id !== this.o.mid)) return;
    const f = ev.file || ''; if (f && ev.total != null) this.sizes[(ev.id || '') + '/' + f] = ev.total;
    if (ev.state === 'downloading' || ev.state === 'importing' || ev.state === 'done' || ev.state === 'skipped') { if (f) this.files[(ev.id || '') + '/' + f] = ev.done || 0; }
    if (ev.state === 'verifying' && f && ev.total != null) this.files[(ev.id || '') + '/' + f] = ev.total;
    if (ev.state === 'error') { this.lastErr = ev; return this._push({ state: 'error', code: ev.code || 'other', detail: ev.detail || '', speed: 0, eta: null }); }
    if (ev.state === 'paused') return this._push({ state: 'paused', speed: 0, eta: null });
    const done = Object.values(this.files).reduce((a, b) => a + b, 0), total = this.o.total || Object.values(this.sizes).reduce((a, b) => a + b, 0), sp = ev.state === 'downloading' ? (ev.speed || 0) : this.state.speed;
    const pct = total ? Math.min(99, Math.floor(done / total * 100)) : null, eta = sp > 0 && total ? Math.max(1, Math.round((total - done) / sp)) : null;
    this._push({ state: ev.state === 'verifying' ? 'verifying' : ev.state === 'checking' ? 'checking' : ev.state === 'importing' ? 'importing' : 'running', done, total, pct, speed: sp, eta, file: f || this.state.file });
  }
  start() {
    const o = this.o, sp = o.spawnFn || spawn;
    return new Promise(res => {
      let buf = '', err = '';
      const ch = this.child = sp(o.python, ['-I', '-X', 'utf8', o.script, o.sub || 'ensure', ...(o.subArgs || [o.mid]), ...(o.args || [])], { cwd: o.cwd, env: Object.assign({}, process.env, o.env || {}, { PYTHONUTF8: '1' }), stdio: ['ignore', 'pipe', 'pipe'], detached: process.platform !== 'win32', windowsHide: true });
      ch.stdout.on('data', d => { buf += d.toString('utf8'); let i; while ((i = buf.indexOf('\n')) >= 0) { const ln = buf.slice(0, i).trim(); buf = buf.slice(i + 1); if (ln) { try { this._ev(JSON.parse(ln)); } catch (e) {} } } });
      ch.stderr.on('data', d => { err = (err + d.toString('utf8')).slice(-400); });
      ch.on('error', e => { this._push({ state: 'error', code: 'spawn', detail: String(e.message || e) }); res(this.state); });
      ch.on('close', code => {
        if (this.stopped && this.remove) this._rmPart();
        if (code === 0) this._push({ state: 'done', pct: 100, speed: 0, eta: 0 });
        else if (this.stopped || code === 2) this._push({ state: 'paused', speed: 0, eta: null });
        else if (this.state.state !== 'error') this._push({ state: 'error', code: 'exit', detail: err.trim() || ('exit ' + code), speed: 0, eta: null });
        res(Object.assign({}, this.state));
      });
    });
  }
  /* remove＝〔取消〕（結束後刪 .part）；否則＝〔暫停〕（留著之後續） */
  stop(remove) {
    this.stopped = true; this.remove = !!remove; const ch = this.child; if (!ch || ch.exitCode != null) return;
    try { if (process.platform === 'win32') spawnSync('taskkill', ['/T', '/F', '/PID', String(ch.pid)], { windowsHide: true }); else process.kill(-ch.pid, 'SIGTERM'); } catch (e) { try { ch.kill('SIGTERM'); } catch (e2) {} }
  }
  _rmPart() { const d = this.o.dir; if (!d) return; try { for (const f of fs.readdirSync(d)) if (f.endsWith('.part')) fs.rmSync(path.join(d, f), { force: true }); } catch (e) {} }
}

/* 這個模型清單項（manifest[mid]）在本機是不是都備齊了（內附、App 資料夾、舊位置 legacy_dirs、Hugging Face 快取，大小對就算；雜湊在下載／登記時驗過）。homedir 展開 ~ */
function haveModel(mid, m, root, homedir, env) {
  const os = require('os'), hd = homedir || os.homedir(), e = env || process.env;
  if (m.installed_marker) { try { if (fs.statSync(path.join(root, m.dir || mid, ...m.installed_marker.split('/'))).isFile()) return true; } catch (err) {} }   /* winasr79：執行庫解開後原檔就刪了，看標記檔（同 core/model_dl.py marker_ok） */
  const hfRoots = [e.HF_HUB_CACHE, e.HF_HOME && path.join(e.HF_HOME, 'hub'), path.join(hd, '.cache', 'huggingface', 'hub')].filter((x, i, a) => x && a.indexOf(x) === i);
  const hfSnaps = () => { const out = []; if (!m.hf_cache) return out; for (const r of hfRoots) { const sd = path.join(r, 'models--' + m.hf_cache.replace('/', '--'), 'snapshots'); try { for (const n of fs.readdirSync(sd)) out.push(path.join(sd, n)); } catch (err) {} } return out; };
  const bd = (() => { const b = String(m.bundled || ''), i = b.indexOf('/'), d = i > 0 && e[{ fonts: 'EDITDESK_FONTS', models: 'EDITDESK_MODELS' }[b.slice(0, i)]]; return d ? [path.join(d, ...b.slice(i + 1).split('/'))] : []; })();   /* pubfix1：main／全包版內附（core/models.json bundled；同 core/model_dl.py bundled_path） */
  const cand = f => [...bd.filter(c => path.basename(c) === f.name), path.join(root, m.dir || mid, f.name), ...(m.legacy_dirs || []).map(d => path.join(d.startsWith('~') ? path.join(hd, d.slice(1)) : d, f.name)), ...hfSnaps().map(d => path.join(d, f.name))];
  return (m.files || []).every(f => cand(f).some(c => { try { return fs.statSync(c).size === f.size; } catch (err) { return false; } }));   /* statSync 會跟著符號連結（Hugging Face 快取的 snapshots 都是連到 blobs 的連結） */
}

/* 資料夾型離線包的總大小（照 App 清單的大小算，只算包裡有列、清單也有的檔）；zip 或讀不到＝0（進度條不定長） */
function packTotal(src, manifest) {
  try { if (!fs.statSync(src).isDirectory()) return 0; const idx = JSON.parse(fs.readFileSync(path.join(src, 'atro-models.json'), 'utf8')).models || {}; let t = 0;
    for (const [id, pm] of Object.entries(idx)) { const m = manifest[id]; if (!m) continue; for (const pf of pm.files || []) { const f = (m.files || []).find(x => x.name === (pf.name || pf)); if (f) t += f.size || 0; } } return t; } catch (e) { return 0; }
}

/* wininst（2026-12-23）：結束 App 時把還在下載的工作都暫停（留 .part，下次開 App 只列〔繼續〕）。
   以前沒停：下載程序在背景繼續跑，重開後畫面寫「已暫停」，按〔繼續〕變成兩個程序同時寫同一個檔。回暫停了幾個。 */
function stopAll(jobs) {
  let n = 0;
  for (const j of jobs || []) { try { if (j && typeof j.stop === 'function') { j.stop(false); n++; } } catch (e) {} }
  return n;
}

module.exports = { Job, errText, haveModel, fmtGB, packTotal, stopAll };
