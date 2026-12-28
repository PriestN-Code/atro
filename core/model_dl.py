"""模型清單＋通用下載器（C4-1，2026-11-26；作者 2026-11-25 23:00 同意新增此模組）。
清單＝core/models.json（進 git；每檔 size／sha256／urls，revision 固定 Hugging Face commit）；放哪＝<App 資料夾>/models/<id>/（EDITDESK_MODELS_DIR 可蓋）。
python -I -X utf8 core/model_dl.py list｜status <id>｜ensure <id> [--only 檔名,…]｜resumable｜tier [--mem-gb N --arch arm64 --platform mac --vram-gb N]｜gate <id>｜import <離線包資料夾或.zip>｜export <資料夾> [--ids a,b] [--zip]
  stdout 一行一個 JSON：{id, file, done, total, speed, state}；state＝checking／downloading／verifying／done／skipped／paused／error（error 多帶 code、detail）。
  結束碼 0＝全部就緒，1＝有失敗，2＝使用者中止（SIGINT／SIGTERM → 留 .part，之後按〔繼續下載〕才續；絕不自動續傳）。
規則：①寫 <檔>.part，curl -C - 從斷點續（HTTP Range），60 秒低於 1 KB/s 判定卡住重來；②下載完才算 sha256，對了才改正式檔名，不對刪 .part 重抓一次、再不對回報（不留壞檔）；
  ③主來源 4xx（403／404…）或重試 5 次仍失敗就換清單的下一個 url（備援 ModelScope）；④下載前看磁碟，剩餘 < 還要下載的量＋2 GB 就不開始並回報差多少；
  ⑤舊位置（~/LocalVLM/models、Hugging Face 快取）的檔 size 與 sha256 都對＝直接當已安裝（登記在 registry.json，不搬不刪）；⑥用 curl（gotchas：Python urllib 本機 SSL 憑證會失敗）。"""
import fnmatch, hashlib, json, ntpath, os, re, shutil, signal, subprocess, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common

MANIFEST = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'models.json')
DISK_MARGIN = 2 << 30            # 下載前要多留 2 GB
GB = 1 << 30
CURL_ARGS = ['--connect-timeout', '20', '--speed-limit', '1024', '--speed-time', '60']   # 60 秒低於 1 KB/s＝卡住（curl 結束碼 28）


# ---------- 清單與位置 ----------
def load_manifest(path=None):
    p = path or os.environ.get('EDITDESK_MODELS_MANIFEST') or MANIFEST
    with open(p, encoding='utf-8') as fh: return json.load(fh)['models']


def models_root():
    return os.environ.get('EDITDESK_MODELS_DIR') or os.path.join(common.app_dir(), 'models')


def model_dir(mid, manifest=None, root=None):
    m = (manifest or load_manifest())[mid]
    return os.path.join(root or models_root(), m.get('dir') or mid)


def _sha256(p, on_bytes=None, cancel=None):
    h = hashlib.sha256(); n = 0
    with open(p, 'rb') as fh:
        for b in iter(lambda: fh.read(4 << 20), b''):
            h.update(b); n += len(b)
            if on_bytes: on_bytes(n)
            if cancel is not None and cancel.is_set(): return None
    return h.hexdigest()


def _retry_fs(fn, *a, tries=12, delay=0.5):
    """Windows 的檔案被防毒／索引程式暫時鎖住時，改名／刪除會丟 PermissionError（WinError 5／32）：等一下再試，最多約 tries*delay 秒；其他平台等於直接呼叫。"""
    for k in range(tries):
        try: return fn(*a)
        except PermissionError:
            if os.name != 'nt' or k == tries - 1: raise
            time.sleep(delay * (1 + k // 4))                     # 0.5→1→1.5 秒，總共約 10 秒


def _replace(src, dst): return _retry_fs(os.replace, src, dst)


def _remove(p): return _retry_fs(os.remove, p)


def disk_free(path):
    """獨立成函式，測試可換掉（假裝磁碟太小）。"""
    while path and not os.path.exists(path): path = os.path.dirname(path)
    return shutil.disk_usage(path or '.').free


def hf_cache_roots():
    r = []
    for e in (os.environ.get('HF_HUB_CACHE'), os.path.join(os.environ['HF_HOME'], 'hub') if os.environ.get('HF_HOME') else None, os.path.expanduser('~/.cache/huggingface/hub')):
        if e and e not in r: r.append(e)
    return r


# ---------- 登記（舊位置的檔雜湊對過就記下，之後只看 size＋mtime） ----------
def _reg_path(root): return os.path.join(root, 'registry.json')


def _reg_load(root):
    try:
        with open(_reg_path(root), encoding='utf-8') as fh: return json.load(fh)
    except Exception: return {}


def _reg_save(root, reg):
    os.makedirs(root, exist_ok=True); common.save_json(_reg_path(root), reg, ensure_ascii=False, indent=1)


def _legacy_candidates(m, name):
    out = []
    for d in m.get('legacy_dirs') or []: out.append(os.path.normpath(os.path.join(os.path.expanduser(d), name)))      # normpath：Windows 的 ~/x 會變 home/x\y 混合斜線
    if m.get('hf_cache'):
        for r in hf_cache_roots():
            sd = os.path.join(r, 'models--' + m['hf_cache'].replace('/', '--'), 'snapshots')
            if os.path.isdir(sd):
                for s in sorted(os.listdir(sd)): out.append(os.path.join(sd, s, name))
    return out


def bundled_path(m, name):
    """pubfix1（2026-12-09）：清單項 bundled＝main／全包版內附的位置（相對 runtime/：fonts/…、models/…）。安裝版 main.js 設 EDITDESK_FONTS／EDITDESK_MODELS 指到 Resources；開發＝repo 的 runtime/。
    回存在的檔案路徑或 ''（公開匯出樹沒有這些檔＝''，改走 App 資料夾下載）。只認檔名跟清單第一個 bundled 檔同名的那個檔。"""
    b = m.get('bundled') or ''
    if not b or os.path.basename(b) != name: return ''
    sub, rest = (b.split('/', 1) + [''])[:2]
    env = {'fonts': 'EDITDESK_FONTS', 'models': 'EDITDESK_MODELS'}.get(sub)
    for d in ((os.environ.get(env) if env else None), os.path.join(common.ZONE, 'runtime', sub)):
        if d and os.path.isfile(os.path.join(d, *rest.split('/'))): return os.path.join(d, *rest.split('/'))
    return ''


def locate(mid, f, manifest=None, root=None, verify_legacy=True, emit=None, cancel=None):
    """檔案 f（清單項）已在本機哪裡？回 (路徑, 來源 'bundled'｜'app'｜'legacy'｜None)。
    內附（bundled）與 app 資料夾裡的正式檔＝size 對就信（內附＝跟程式一起出貨；下載時才換過名＝雜湊驗過）；舊位置要 size 對且雜湊對（只算一次，記到 registry.json）。"""
    manifest = manifest or load_manifest(); m = manifest[mid]; root = root or models_root(); name = f['name']
    b = bundled_path(m, name)
    if b and (f.get('size') is None or os.path.getsize(b) == f['size']): return b, 'bundled'
    p = os.path.join(root, m.get('dir') or mid, name)
    if os.path.isfile(p) and (f.get('size') is None or os.path.getsize(p) == f['size']): return p, 'app'
    reg = _reg_load(root); key = '%s/%s' % (mid, name); ent = reg.get(key)
    if ent and ent.get('v') == 2 and os.path.isfile(ent.get('path', '')):
        st = os.stat(ent['path'])
        if st.st_size == ent.get('size') and st.st_mtime_ns == ent.get('mtime_ns') and ent.get('sha256') == f['sha256']: return ent['path'], 'legacy'
    for c in _legacy_candidates(m, name):
        if not os.path.isfile(c): continue
        st = os.stat(c)                                                     # 跟著符號連結（Hugging Face 快取 snapshots 的檔都是連到 blobs/ 的連結）
        if f.get('size') is not None and st.st_size != f['size']: continue
        if not verify_legacy: return c, 'legacy'                            # 回原路徑（不解連結）：同一個 snapshots/<版本>/ 資料夾才載得進 mlx
        if emit: emit(id=mid, file=name, done=0, total=st.st_size, speed=0, state='checking')
        if _sha256(c, cancel=cancel) != f['sha256']: continue
        reg[key] = {'v': 2, 'path': c, 'size': st.st_size, 'mtime_ns': st.st_mtime_ns, 'sha256': f['sha256']}; _reg_save(root, reg)
        return c, 'legacy'
    return None, None


def marker_ok(mid, manifest=None, root=None):
    """清單項有 installed_marker（相對模型資料夾的檔，例如解開後的 bin/llama-server.exe）而且在＝裝好了（zip 解完就刪，不再看檔案清單）。"""
    m = (manifest or load_manifest())[mid]; mk = m.get('installed_marker')
    return bool(mk) and os.path.isfile(os.path.join(root or models_root(), m.get('dir') or mid, *mk.split('/')))


def unzip_post(mid, manifest=None, root=None, emit=None):
    """下載完的 zip（清單 unzip 欄位）解到 <模型資料夾>/<to>：先解到 .tmp 再整個改名（中途掛掉不留半套）、擋 zip-slip、解完刪 zip。回 (ok, 說明)。
    winasr79：unzip.tree＝照包裡的資料夾結構解開（Python 的 .whl）；unzip.drop＝這些檔名不要（例：cudnn*.dll）。"""
    import zipfile
    m = (manifest or load_manifest())[mid]; u = m.get('unzip')
    if not u: return True, ''
    emit = emit or (lambda **k: None); d = os.path.join(root or models_root(), m.get('dir') or mid); tmp = os.path.join(d, u.get('to', 'bin') + '.tmp'); dst = os.path.join(d, u.get('to', 'bin'))
    zs = [os.path.join(d, f['name']) for f in m['files'] if f['name'].lower().endswith(('.zip', '.whl', '.tar.bz2'))]
    if not all(os.path.isfile(z) for z in zs): return False, '缺 zip'
    if os.path.isdir(tmp): shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp); done = 0; keep = set(u.get('keep') or [])
    try:
        total = sum(sum(i.file_size for i in zipfile.ZipFile(z).infolist()) for z in zs if not z.endswith('.tar.bz2'))
        for z in zs:
            if z.endswith('.tar.bz2'):                                     # asrlang：sherpa-onnx 模型是 tar.bz2；一樣攤平、只收 keep 清單的一般檔
                import tarfile
                with tarfile.open(z, 'r:bz2') as tf:
                    for info in tf:
                        name = os.path.basename(info.name)
                        if not info.isfile() or not name or (keep and name not in keep): continue
                        with tf.extractfile(info) as src, open(os.path.join(tmp, name), 'wb') as out: shutil.copyfileobj(src, out, 1 << 20)
                        done += info.size; emit(id=mid, file=name, done=done, total=max(total, done), speed=0, state='verifying')
                continue
            with zipfile.ZipFile(z) as zf:
                for info in zf.infolist():
                    if info.is_dir(): continue
                    name = os.path.basename(info.filename.replace(chr(92), '/'))                     # 全部攤平到同一層（官方 zip 本來就是平的）；basename 同時擋掉 ../
                    if not name or (keep and name not in keep) or any(fnmatch.fnmatch(name.lower(), p.lower()) for p in u.get('drop') or []): continue
                    if u.get('tree'):                                    # 保留資料夾結構：每一段都要是普通名稱（擋 ../、磁碟代號、絕對路徑）
                        parts = info.filename.replace(chr(92), '/').split('/')
                        if any(p in ('', '.', '..') or ':' in p for p in parts): raise ValueError('包裡的路徑不對：%s' % info.filename)
                        name = os.path.join(*parts); os.makedirs(os.path.dirname(os.path.join(tmp, name)), exist_ok=True)
                    with zf.open(info) as src, open(os.path.join(tmp, name), 'wb') as out: shutil.copyfileobj(src, out, 1 << 20)
                    done += info.file_size; emit(id=mid, file=name, done=done, total=total, speed=0, state='verifying')
        if os.path.isdir(dst): shutil.rmtree(dst, ignore_errors=True)
        _replace(tmp, dst)
    except Exception as e:
        shutil.rmtree(tmp, ignore_errors=True); return False, '解壓失敗：%s' % e
    if u.get('delete_zips', True):
        for z in zs:
            try: _remove(z)
            except OSError: pass
    return True, ''


def status(mid, manifest=None, root=None, verify_legacy=False):
    """{id, installed, files:[{name, size, state ok｜part｜missing, path, done}], total, missing_bytes, source}。verify_legacy=False＝只看 size（快，舊位置 size 對就算有）；True＝舊位置要算 sha256 才算。"""
    manifest = manifest or load_manifest(); m = manifest[mid]; root = root or models_root(); d = os.path.join(root, m.get('dir') or mid)
    if marker_ok(mid, manifest, root): return {'id': mid, 'installed': True, 'files': [], 'total': sum(f.get('size') or 0 for f in m['files']), 'missing_bytes': 0, 'source': 'app'}
    fl, miss, srcs = [], 0, set()
    for f in m['files']:
        p, src = locate(mid, f, manifest, root, verify_legacy=verify_legacy)
        if p: fl.append({'name': f['name'], 'size': f.get('size'), 'state': 'ok', 'path': p, 'done': f.get('size')}); srcs.add(src); continue
        pp = os.path.join(d, f['name'] + '.part'); done = os.path.getsize(pp) if os.path.isfile(pp) else 0
        fl.append({'name': f['name'], 'size': f.get('size'), 'state': 'part' if done else 'missing', 'path': None, 'done': done}); miss += (f.get('size') or 0) - done
    return {'id': mid, 'installed': all(x['state'] == 'ok' for x in fl), 'files': fl, 'total': sum(f.get('size') or 0 for f in m['files']),
            'missing_bytes': miss, 'source': 'legacy' if srcs == {'legacy'} else 'bundled' if srcs == {'bundled'} else 'app' if srcs else None}


def resumable(manifest=None, root=None):
    """中斷過、留著 .part 的檔（給〔繼續下載〕用；不自動續）。"""
    manifest = manifest or load_manifest(); root = root or models_root(); out = []
    for mid, m in manifest.items():
        d = os.path.join(root, m.get('dir') or mid)
        for f in m['files']:
            pp = os.path.join(d, f['name'] + '.part')
            if os.path.isfile(pp) and os.path.getsize(pp) > 0: out.append({'id': mid, 'file': f['name'], 'done': os.path.getsize(pp), 'total': f.get('size')})
    return out


# ---------- 下載 ----------
def _curl():
    return shutil.which('curl') or shutil.which('curl.exe') or ('/usr/bin/curl' if os.path.exists('/usr/bin/curl') else None)


def _head_size(curl, url):
    try:
        r = subprocess.run([curl, '-sIL', '-m', '20', url], capture_output=True, timeout=30)
        n = None
        for ln in r.stdout.decode('latin-1').splitlines():
            if ln.lower().startswith('content-length:'):
                try: n = int(ln.split(':', 1)[1].strip())
                except ValueError: pass
        return n
    except Exception: return None


class _Speed:
    """最近幾秒的平均速度（bytes/s）。"""
    def __init__(self): self.pts = []

    def add(self, done):
        now = time.time(); self.pts.append((now, done)); self.pts = [p for p in self.pts if now - p[0] <= 5]
        return 0 if len(self.pts) < 2 or self.pts[-1][0] == self.pts[0][0] else max(0, (self.pts[-1][1] - self.pts[0][1]) / (self.pts[-1][0] - self.pts[0][0]))


def _fetch(curl, url, part, total, ev, cancel, tick=0.25):
    """跑一次 curl（續傳到 part）。回 ('ok'｜'full'｜'cancel'｜'next'｜'retry'｜'restart'｜'disk', 說明)。
    ok＝curl 成功；full＝416（.part 已經是完整檔）；next＝這個 url 不用再試（4xx）；retry＝暫時性錯誤；restart＝伺服器不給續傳，要刪 .part 重來；
    disk＝寫不進磁碟（curl 23：下載到一半磁碟滿了、資料夾不能寫入）——重試、換來源都沒用。"""
    cmd = [curl, '-sS', '-L', '-f', '-C', '-', '-o', part, '-w', '%{http_code}'] + CURL_ARGS + [url]
    pr = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE); sp = _Speed(); last = 0
    while pr.poll() is None:
        if cancel is not None and cancel.is_set():
            pr.terminate()
            try: pr.wait(5)
            except Exception: pr.kill()
            return 'cancel', ''
        time.sleep(tick)
        now = time.time()
        if now - last >= 0.5:
            last = now; done = os.path.getsize(part) if os.path.exists(part) else 0; ev('downloading', done, total, sp.add(done))
    out = (pr.stdout.read() or b'').decode('latin-1').strip(); err = (pr.stderr.read() or b'').decode('utf-8', 'replace').strip()
    code = int(out[-3:]) if out[-3:].isdigit() else 0
    if pr.returncode == 0: return 'ok', ''
    if code == 416: return 'full', ''
    if pr.returncode == 33: return 'restart', err
    if pr.returncode == 23: return 'disk', err[-200:]
    if pr.returncode == 22 and 400 <= code < 500 and code not in (408, 429): return 'next', 'HTTP %d' % code
    return 'retry', ('HTTP %d ' % code if code else '') + err[-200:]


def _try_url(curl, url, part, total, ev, cancel, attempts, retry_delay, tick):
    """對一個 url 下載（含續傳重試）。回 ('done'｜'cancel'｜'fail'｜'disk', 說明)。"""
    err = None
    for k in range(attempts):
        if total and os.path.exists(part) and os.path.getsize(part) > total: _remove(part)         # 比預期大＝壞的
        if total and os.path.exists(part) and os.path.getsize(part) == total: r = ('full', '')
        else: r = _fetch(curl, url, part, total, ev, cancel, tick)
        st = r[0]
        if st == 'cancel': return 'cancel', ''
        if st == 'disk': return 'disk', r[1]
        if st == 'next': return 'fail', '%s：%s' % (url, r[1])                                        # 4xx：不用重試，換來源
        if st == 'restart':
            if os.path.exists(part): _remove(part)
            err = r[1]; continue
        if st in ('ok', 'full'):
            sz = os.path.getsize(part) if os.path.exists(part) else 0
            if not total or sz >= total: return 'done', ''
            err = '連線提早結束（%d／%d）' % (sz, total)                                                # 例如伺服器送一半就關：下一圈從斷點續
        else: err = r[1]
        if k < attempts - 1:
            if cancel is None: time.sleep(retry_delay)
            else: cancel.wait(retry_delay)
        if cancel is not None and cancel.is_set(): return 'cancel', ''
    return 'fail', err


def download_file(mid, f, dest_dir, emit=None, cancel=None, attempts=5, retry_delay=3, tick=0.25):
    """下載清單項 f 到 dest_dir/<name>。回 (True, 路徑)｜(False, {code, detail})。code：no_curl／http／sha_mismatch／cancelled／disk_write（recheck：寫不進磁碟，以前被說成「連不到下載站」）。
    順序：主 url（重試 attempts 次，續傳）→ 備援 url…；下載完驗 sha256，不符＝刪 .part 換下一個來源；所有來源跑完仍不符再整輪重抓一次，才回報 sha_mismatch。"""
    name = f['name']; dest = os.path.join(dest_dir, name); part = dest + '.part'; os.makedirs(dest_dir, exist_ok=True)
    emit = emit or (lambda **k: None); curl = _curl()
    if not curl: return False, {'code': 'no_curl', 'detail': '找不到 curl，無法下載 %s' % name}
    urls = list(f.get('urls') or []); total = f.get('size')
    if not urls: return False, {'code': 'http', 'detail': '清單沒有 %s 的下載網址' % name}
    if total is None: total = _head_size(curl, urls[0])
    ev = lambda state, done, tot, speed=0: emit(id=mid, file=name, done=done, total=tot, speed=int(speed), state=state)
    last_err = None; mism = None
    psz = lambda: os.path.getsize(part) if os.path.exists(part) else 0
    size0, refused = psz(), False                                      # offline 判斷用：這次有沒有收到任何東西、有沒有來源明確回 4xx
    for rnd in range(2):                                              # 第 2 輪＝sha 不符後重抓一次
        for url in urls:
            st, err = _try_url(curl, url, part, total, ev, cancel, attempts, retry_delay, tick)
            if st == 'cancel': return False, {'code': 'cancelled', 'detail': ''}
            if st == 'disk': return False, {'code': 'disk_write', 'detail': '寫不進磁碟（空間不足，或這個資料夾不能寫入）：%s' % dest_dir}
            if st == 'fail': last_err = err; refused = refused or bool(re.search(r'：HTTP 4\d\d$', err or '')); continue
            sz = os.path.getsize(part); lastt = [0.0]
            def hv(n):
                if time.time() - lastt[0] >= 0.5: lastt[0] = time.time(); ev('verifying', n, sz)
            got = _sha256(part, on_bytes=hv, cancel=cancel)
            if got is None: return False, {'code': 'cancelled', 'detail': ''}
            if got == f['sha256']:
                _replace(part, dest); ev('done', sz, sz); return True, dest
            _remove(part); mism = got; last_err = 'sha256 不符'          # 壞檔不留；換下一個來源（或下一輪）重抓
        if mism is None: break                                        # 沒有任何來源下載成功（不是雜湊問題）→ 不用再來一輪
    if mism: return False, {'code': 'sha_mismatch', 'detail': '檔案不完整或來源已更新：%s 預期 %s 實際 %s' % (name, f['sha256'], mism), 'expected': f['sha256'], 'actual': mism}
    # offline＝每個來源都連不上、一個位元組都沒收到（網路斷了、公司網路擋掉）：呼叫端不用再試後面的檔
    return False, {'code': 'http', 'detail': '連不到下載站：%s（%s）' % (name, last_err or '未知'), 'offline': not refused and psz() <= size0}


def ensure_files(mid, files, dest_dir, emit=None, cancel=None, margin=DISK_MARGIN, existing=None, **kw):
    """把 files（清單項）都備齊在 dest_dir。existing＝{檔名: 路徑}（舊位置已登記的，不用下載）。
    回 {ok, files:{檔名: 路徑}, errors:[{file, code, detail}]}。磁碟不夠＝一個都不開始（code disk_full，need_more＝還差幾 bytes）。"""
    emit = emit or (lambda **k: None); existing = existing or {}; out, errs = {}, []
    todo = [f for f in files if f['name'] not in existing and not (os.path.isfile(os.path.join(dest_dir, f['name'])) and (f.get('size') is None or os.path.getsize(os.path.join(dest_dir, f['name'])) == f['size']))]
    for f in files:
        if f in todo: continue
        out[f['name']] = existing.get(f['name']) or os.path.join(dest_dir, f['name'])
        emit(id=mid, file=f['name'], done=f.get('size') or 0, total=f.get('size'), speed=0, state='skipped')
    need = 0
    for f in todo:
        pp = os.path.join(dest_dir, f['name'] + '.part'); need += max(0, (f.get('size') or 0) - (os.path.getsize(pp) if os.path.isfile(pp) else 0))
    if todo and disk_free(dest_dir) < need + margin:
        more = need + margin - disk_free(dest_dir)
        emit(id=mid, file='', done=0, total=need, speed=0, state='error', code='disk_full', need_more=more, detail='磁碟空間不足，還差 %.1f GB' % (more / GB))
        return {'ok': False, 'files': out, 'errors': [{'file': '', 'code': 'disk_full', 'detail': '磁碟空間不足，還差 %.1f GB（%s）' % (more / GB, dest_dir), 'need_more': more}]}
    for f in todo:
        if cancel is not None and cancel.is_set(): errs.append({'file': f['name'], 'code': 'cancelled', 'detail': ''}); break
        ok, r = download_file(mid, f, dest_dir, emit=emit, cancel=cancel, **kw)
        if ok: out[f['name']] = r
        else:
            errs.append(dict(r, file=f['name']))
            emit(id=mid, file=f['name'], done=0, total=f.get('size'), speed=0, state='paused' if r['code'] == 'cancelled' else 'error', code=r['code'], detail=r.get('detail', ''))
            if r['code'] in ('cancelled', 'no_curl', 'disk_write') or (r['code'] == 'http' and r.get('offline')): break      # 整個站都連不到：後面的檔不用再各等一輪
    return {'ok': not errs, 'files': out, 'errors': errs}


def ensure(mid, manifest=None, root=None, only=None, emit=None, cancel=None, **kw):
    """備齊一個模型（清單 id）。先認舊位置（雜湊對＝登記、不下載），缺的才下載。回值同 ensure_files。"""
    manifest = manifest or load_manifest(); m = manifest[mid]; root = root or models_root(); d = os.path.join(root, m.get('dir') or mid)
    if marker_ok(mid, manifest, root): return {'ok': True, 'files': {}, 'errors': []}
    fl = [f for f in m['files'] if not only or f['name'] in only]; existing = {}
    for f in fl:
        p, src = locate(mid, f, manifest, root, emit=emit, cancel=cancel)
        if p: existing[f['name']] = p
    r = ensure_files(mid, fl, d, emit=emit, cancel=cancel, existing=existing, **kw)
    if r['ok'] and m.get('unzip') and not only:                                   # C4-8b：執行庫（CUDA 版 llama-server）下載完解壓
        ok, why = unzip_post(mid, manifest, root, emit=emit)
        if not ok: r = {'ok': False, 'files': r['files'], 'errors': [{'file': '', 'code': 'unzip', 'detail': why}]}; (emit or (lambda **k: None))(id=mid, file='', done=0, total=None, speed=0, state='error', code='unzip', detail=why)
    return r


# ---------- Windows：顯示卡偵測與 llama-server 後端（C4-8） ----------
# 隨附兩份官方預編譯檔：bundle/llama/vulkan（各家顯示卡）與 bundle/llama/cpu。顯存一律問 llama-server --list-devices（不用 WMI AdapterRAM：它是 32 位元、超過 4 GB 的顯示卡會回 4 GB）。
_SOFT_GPU = re.compile(r'llvmpipe|lavapipe|swiftshader|Microsoft Basic|Mesa .*CPU|software', re.I)                                 # 軟體繪圖＝等於沒有顯示卡
_IGPU = re.compile(r'UHD|Iris|HD Graphics|Intel\(R\) Graphics|Arc\(TM\) Graphics|Radeon(\(TM\))? Graphics|Radeon(\(TM\))? \w+M Graphics|Vega \d+ Graphics|Adreno', re.I)   # 內顯（共用系統記憶體）


def parse_list_devices(text):
    """llama-server --list-devices 的輸出 → [{id, name, total_mb, free_mb}]。"""
    out = []
    for ln in str(text or '').splitlines():
        m = re.match(r'^\s*([A-Za-z]+\d+):\s*(.+?)\s*\((\d+)\s*MiB(?:,\s*(\d+)\s*MiB free)?\)\s*$', ln)
        if m: out.append({'id': m.group(1), 'name': m.group(2), 'total_mb': int(m.group(3)), 'free_mb': int(m.group(4)) if m.group(4) else None})
    return out


def pick_backend(devices):
    """裝置清單 → {backend: vulkan｜cpu, vram_gb（獨顯顯存；沒有獨顯＝None）, device（顯示名稱）, integrated}。有獨顯用最大那張；只有內顯＝Vulkan 但不算獨顯；軟體繪圖或沒有裝置＝CPU。"""
    hw = [d for d in devices if not _SOFT_GPU.search(d['name'])]
    dg = [d for d in hw if not _IGPU.search(d['name'])]
    if dg:
        b = max(dg, key=lambda d: d['total_mb']); return {'backend': 'vulkan', 'vram_gb': round(b['total_mb'] / 1024, 1), 'device': b['name'], 'integrated': False}
    if hw: return {'backend': 'vulkan', 'vram_gb': None, 'device': hw[0]['name'], 'integrated': True}
    return {'backend': 'cpu', 'vram_gb': None, 'device': '', 'integrated': False}


def llama_dir(backend, bundle_dir=None):
    bd = bundle_dir or os.environ.get('EDITDESK_BUNDLE_DIR') or os.environ.get('EDITDESK_BUNDLE') or ''
    return os.path.join(bd, 'llama', backend) if bd else ''


_PROBE = {}


def probe_llama(bundle_dir=None, timeout=25, run=None):
    """這台 Windows 該用哪個 llama-server 後端與顯存。順序：環境變數 EDITDESK_LLAMA_BACKEND／EDITDESK_FAKE_VRAM_GB（測試）→ 跑 vulkan 版 --list-devices（約 0.2 秒；每個行程只跑一次）；設定 llama_force_cpu（Vulkan 起不來過）只把後端改成 cpu。
    非 Windows 回 None。量不到（沒有內附、執行失敗）＝cpu。"""
    if os.name != 'nt' and not os.environ.get('EDITDESK_LLAMA_BACKEND'): return None
    e = os.environ.get('EDITDESK_LLAMA_BACKEND')
    if e in ('vulkan', 'cpu', 'cuda'):
        v = os.environ.get('EDITDESK_FAKE_VRAM_GB'); return {'backend': e, 'vram_gb': float(v) if v else None, 'device': 'fake', 'integrated': False}
    try:
        st = common.app_settings()
    except Exception: st = {}
    key = bundle_dir or ''
    if key in _PROBE: return _PROBE[key]
    exe = os.path.join(llama_dir('vulkan', bundle_dir), 'llama-server.exe'); r = {'backend': 'cpu', 'vram_gb': None, 'device': '', 'integrated': False}
    if os.path.exists(exe):
        try:
            o = (run or (lambda c: subprocess.run(c, capture_output=True, timeout=timeout, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))))([exe, '--list-devices'])
            r = pick_backend(parse_list_devices((o.stdout or b'').decode('utf-8', 'replace') + (o.stderr or b'').decode('utf-8', 'replace')))
        except Exception: pass
    if st.get('llama_force_cpu') and r['backend'] == 'vulkan': r = dict(r, backend='cpu', forced=True)      # Vulkan 起不來過（main.js 記的）：只換後端，顯示卡與顯存照留＝分級不變
    r = dict(r, nvidia=bool(r.get('device') and 'nvidia' in r['device'].lower()), driver=None)
    r['driver'] = nvidia_driver() if r['nvidia'] else None
    cx = cuda_exe()                                                                  # C4-8b：下載過 CUDA 版、驅動夠新、近 3 天沒失敗過 → 用 CUDA（--list-devices 看得到 CUDA 裝置才算）
    try: failed = float(st.get('llama_cuda_failed') or 0)
    except (TypeError, ValueError): failed = 0
    if r['nvidia'] and os.path.isfile(cx) and driver_ok(r['driver'], (load_manifest().get('llama-cuda-win-124') or {}).get('min_driver', '551.61')) and time.time() * 1000 - failed > 3 * 86400000:
        try:
            o = (run or (lambda c: subprocess.run(c, capture_output=True, timeout=timeout, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))))([cx, '--list-devices'])
            cd = parse_list_devices((o.stdout or b'').decode('utf-8', 'replace') + (o.stderr or b'').decode('utf-8', 'replace'))
            cd = [d for d in cd if d['id'].upper().startswith('CUDA')]
            if cd: r = dict(r, **dict(pick_backend(cd), backend='cuda'))
        except Exception: pass
    if st.get('llama_force_cpu') and r['backend'] == 'cuda': r = dict(r, backend='cpu', forced=True)
    _PROBE[key] = r; return r


def fallback_cmd(cmd, bundle_dir=None):
    """退路命令：CUDA 版（models/llama-cuda/bin）→ 內附 Vulkan 版（bundle/llama/vulkan，其餘參數照舊）；Vulkan 版 → CPU 版（cpu_cmd）；其餘 None。desktop/setup_env.js fallbackCmd 同一套。"""
    if re.search(r'llama-cuda[\\/]bin[\\/]llama-server', cmd or '', re.I):
        if not bundle_dir: return None
        # 產出的是 Windows 命令（.exe、反斜線）：依目標平台而非執行平台；Windows 上 ntpath 就是 os.path
        exe = ntpath.join(bundle_dir, 'llama', 'vulkan', 'llama-server.exe'); q = '"%s"' % exe if re.search(r'\s', exe) else exe
        t = cmd.lstrip(); k = t.find('"', 1) + 1 if t.startswith('"') else (t.find(' ') if ' ' in t else len(t))
        return q + t[k:]
    return cpu_cmd(cmd)


def cpu_cmd(cmd):
    """Vulkan 版 start_cmd → CPU 版（資料夾 llama/vulkan → llama/cpu，反斜線也認；-ngl N → -ngl 0）；不是 Vulkan 版＝None（沒得退）。desktop/setup_env.js cpuCmd 同一套。"""
    m = re.search(r'([\\/]llama[\\/])vulkan([\\/])', cmd or '', re.I)
    return None if not m else re.sub(r'(\s-ngl\s+)\d+', r'\g<1>0', cmd[:m.start()] + m.group(1) + 'cpu' + m.group(2) + cmd[m.end():], count=1)


def nvidia_driver():
    """NVIDIA 驅動版本字串（nvidia-smi；沒有 N 卡／沒裝驅動＝None）。EDITDESK_FAKE_NV_DRIVER 給測試。"""
    e = os.environ.get('EDITDESK_FAKE_NV_DRIVER')
    if e is not None: return e or None
    try:
        r = subprocess.run(['nvidia-smi', '--query-gpu=driver_version', '--format=csv,noheader'], capture_output=True, text=True, timeout=10, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        return (r.stdout.strip().splitlines() or [None])[0] or None if r.returncode == 0 else None
    except Exception: return None


def nvidia_name():
    """NVIDIA 顯示卡名稱（多張以「、」相連；讀不到＝''）。EDITDESK_FAKE_NV_NAME 給測試。"""
    e = os.environ.get('EDITDESK_FAKE_NV_NAME')
    if e is not None: return e
    try:
        r = subprocess.run(['nvidia-smi', '--query-gpu=name', '--format=csv,noheader'], capture_output=True, text=True, timeout=10, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        return '、'.join(x.strip() for x in r.stdout.splitlines() if x.strip())[:120] if r.returncode == 0 else ''
    except Exception: return ''


def driver_ok(ver, need):
    """驅動版本 ver（如 596.21）是否 >= need（如 551.61）；看不懂＝False。"""
    try: a = [int(x) for x in str(ver).split('.')[:2]]; b = [int(x) for x in str(need).split('.')[:2]]; return a >= b
    except Exception: return False


def cuda_exe(root=None, manifest=None, mid='llama-cuda-win-124'):
    m = (manifest or load_manifest()).get(mid) or {}
    return os.path.join(root or models_root(), m.get('dir') or mid, 'bin', 'llama-server.exe')


def windows_vram_gb(bundle_dir=None):
    p = probe_llama(bundle_dir); return p['vram_gb'] if p else None


# ---------- 電腦分級（C4-4 的純函式；§3.2） ----------
def _win_mem():
    """Windows：(總實體記憶體 GB, 目前可用實體記憶體 GB)（GlobalMemoryStatusEx；不靠 wmic／PowerShell，中文系統與精簡版 Windows 也能用）。"""
    import ctypes
    class MS(ctypes.Structure): _fields_ = [('l', ctypes.c_ulong), ('m', ctypes.c_ulong), ('tp', ctypes.c_ulonglong), ('ap', ctypes.c_ulonglong), ('tpf', ctypes.c_ulonglong), ('apf', ctypes.c_ulonglong), ('tv', ctypes.c_ulonglong), ('av', ctypes.c_ulonglong), ('ae', ctypes.c_ulonglong)]
    s = MS(); s.l = ctypes.sizeof(MS)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)): raise OSError('GlobalMemoryStatusEx failed')
    return s.tp / GB, s.ap / GB


_MEM = {}
def detect_mem_gb():
    """這台的記憶體（GB）。EDITDESK_FAKE_MEM_GB 可假裝（驗 8 GB 等級用）。"""
    e = os.environ.get('EDITDESK_FAKE_MEM_GB')
    if e:
        try: return float(e)
        except ValueError: pass
    if _MEM.get(sys.platform): return _MEM[sys.platform]            # winperf：總記憶體開機後不會變，同一個行程只量一次（reel_data 一次載入會經 load_tools 展開 @vlm 呼叫 25 次，Mac 每次一支 sysctl）
    try:
        if sys.platform == 'darwin': v = int(subprocess.run(['sysctl', '-n', 'hw.memsize'], capture_output=True, text=True, timeout=5).stdout.strip()) / GB
        elif os.name == 'nt': v = _win_mem()[0]
        else:
            with open('/proc/meminfo') as fh: v = int(fh.readline().split()[1]) / 1048576
    except Exception: return 0.0
    if v > 0: _MEM[sys.platform] = v
    return v


def parse_vm_stat(text):
    """vm_stat 輸出 → 可立刻回收的記憶體 GB：free＋inactive＋speculative＋purgeable（不含 active／wired／compressor）。純函式（測試用假輸出）。"""
    ps = 16384; pg = {}
    for ln in (text or '').splitlines():
        if 'page size of' in ln:
            try: ps = int(ln.split('page size of')[1].split()[0])
            except (ValueError, IndexError): pass
        elif ':' in ln:
            k, v = ln.split(':', 1); v = v.strip().rstrip('.')
            if v.isdigit(): pg[k.strip()] = int(v)
    return sum(pg.get(k, 0) for k in ('Pages free', 'Pages inactive', 'Pages speculative', 'Pages purgeable')) * ps / GB


def parse_mem_pressure(text, total_gb):
    """memory_pressure 輸出的「System-wide memory free percentage: NN%」→ GB（含系統願意壓縮／換出就能騰出的部分）；沒有這行回 None。"""
    import re
    m = re.search(r'free percentage:\s*(\d+)\s*%', text or '')
    return None if not m or not total_gb else int(m.group(1)) / 100.0 * total_gb


def available_mem_gb():
    """目前實際騰得出來的記憶體（GB）；量不到回 None（閘門就不擋）。
    Mac＝vm_stat 的 free＋inactive＋speculative＋purgeable 與 memory_pressure 空閒比例×總量，取較大者（只看 free 會把可壓縮／可回收的算成不可用，16 GB 機常誤擋）；
    Windows＝GlobalMemoryStatusEx 的可用實體記憶體（已含待命快取）；Linux＝MemAvailable。"""
    try:
        if sys.platform == 'darwin':
            o = subprocess.run(['vm_stat'], capture_output=True, text=True, timeout=5).stdout; a = parse_vm_stat(o); tot = detect_mem_gb()
            try: b = parse_mem_pressure(subprocess.run(['memory_pressure'], capture_output=True, text=True, timeout=8).stdout, tot)
            except Exception: b = None
            return max(a, b or 0.0)
        if os.name == 'nt': return _win_mem()[1]
        if os.path.exists('/proc/meminfo'):
            for ln in open('/proc/meminfo'):
                if ln.startswith('MemAvailable:'): return int(ln.split()[1]) / 1048576
    except Exception: pass
    return None


def memwd_level(max_age=60):
    """記憶體 Watchdog（desktop/memwd.js，2026-11-27）目前的等級：0 ok｜1 注意｜2 警告｜3 危急。讀 App 的 logs/memwd_level.json（主程序換級與非 ok 時每 10 秒重寫）；
    沒檔案／超過 max_age 秒沒更新（App 沒在跑或監看關掉）／壞掉＝0（不影響單獨跑腳本）。EDITDESK_MEMWD_LEVEL 可覆蓋（測試）。"""
    e = os.environ.get('EDITDESK_MEMWD_LEVEL')
    if e is not None:
        try: return max(0, min(3, int(e)))
        except ValueError: return 0
    try:
        with open(os.path.join(common.app_dir(), 'logs', 'memwd_level.json'), encoding='utf-8') as fh: j = json.load(fh)
        if time.time() - float(j.get('ts', 0)) > max_age: return 0
        return max(0, min(3, int(j.get('level', 0))))
    except Exception: return 0


# 記憶體閘門（C4-4，11-26 修）：需要量用實測——內附 llama b12726 載入千問 8B Q4＋mmproj（檔案合計 5.76 GB）並問過圖後常駐 RSS 5.94 GB（剛載入時只有 4.8 GB，檔案是 lazy mmap，推論後才全進來；KV＋計算緩衝都含）→ 檔案大小×1.0＋0.3 GB 餘裕。
# 三級：可用 ≥ 需要＝ok；≥ 需要×0.6＝warn（提醒、讓使用者選繼續）；再少＝block（真的嚴重不足才擋）。
RES_RATIO, RES_PAD, WARN_FRAC = 1.0, 0.3, 0.6


def gate_level(tot_bytes, avail_gb):
    """回 {ok（block 才 False）, level ok｜warn｜block, need_gb, avail_gb}。avail_gb None＝量不到，放行。"""
    need = tot_bytes / GB * RES_RATIO + RES_PAD
    if avail_gb is None: return {'ok': True, 'level': 'ok', 'need_gb': round(need, 2), 'avail_gb': None}
    lv = 'ok' if avail_gb >= need else 'warn' if avail_gb >= need * WARN_FRAC else 'block'
    return {'ok': lv != 'block', 'level': lv, 'need_gb': round(need, 2), 'avail_gb': round(avail_gb, 2)}


TOL = 0.5     # 16 GB 的機器回報常是 15.x：留 0.5 GB 容差


def pick_vlm(platform, arch, mem_gb, vram_gb=None, cpu_ok=False, no_gpu=False):
    """依電腦等級挑看圖模型。platform＝mac／windows／linux；vram_gb＝獨顯記憶體（None＝沒有獨顯，內顯共用系統記憶體）；cpu_ok＝C+ 自選（Windows 只有 CPU、≥16 GB 且使用者打開）。
    回 {tier A｜B｜C, model_id｜None, reason, args（llama-server 額外參數）}。C＝不用看圖模型，走 MediaPipe＋規則。"""
    mem = float(mem_gb or 0); mac = platform in ('mac', 'darwin')
    A = {'tier': 'A', 'model_id': 'qwen3vl-8b-q4', 'args': '-ngl 99 -c 4096'}; B = {'tier': 'B', 'model_id': 'qwen3vl-4b-q4', 'args': '-c 4096'}
    if mac:
        if arch not in ('arm64', 'aarch64'): return {'tier': 'C', 'model_id': None, 'reason': 'mac_intel', 'args': ''}
        if mem >= 16 - TOL: return dict(A, reason='mac_16gb')
        if mem >= 8 - TOL: return dict(B, reason='mac_8gb', args='-ngl 99 -c 4096')
        return {'tier': 'C', 'model_id': None, 'reason': 'low_mem', 'args': ''}
    if vram_gb is not None and vram_gb >= 8 - TOL: return dict(A, reason='dgpu_8gb')
    if vram_gb is not None and vram_gb >= 4 - TOL: return dict(B, reason='dgpu_4gb', args='-ngl 99 -c 4096')
    if vram_gb is None and not no_gpu and mem >= 16 - TOL: return dict(B, reason='igpu_16gb')      # no_gpu＝C4-8：沒有可用顯示卡（純 CPU）不算內顯
    if cpu_ok and mem >= 16 - TOL: return dict(B, tier='C+', reason='cpu_optin', args='-ngl 0 -c 4096')
    return {'tier': 'C', 'model_id': None, 'reason': 'low_mem' if vram_gb is None and mem < 16 - TOL else 'no_gpu', 'args': ''}


def mem_gate(mid, avail_gb, manifest=None):
    """啟動 llama-server 前的記憶體閘門（以模型清單項算）：見 gate_level。"""
    m = (manifest or load_manifest())[mid]; return gate_level(sum(f.get('size') or 0 for f in m['files']), avail_gb)


def vlm_choice(platform=None, arch=None, mem_gb=None, vram_gb=None, pick=None, manifest=None, no_gpu=False, cpu_ok=False):
    """這台電腦實際用哪個看圖模型：使用者在系統設定指定（pick＝清單 id）優先，否則依分級（pick_vlm）。
    回 {tier, model_id（C 級也回最小的 4B，讓路徑展開有東西；要不要真的開看 tier）, alias, auto, mem_gb, reason}。"""
    import platform as _p
    mf = manifest or load_manifest(); plat = platform or common.platform_key(); mem = detect_mem_gb() if mem_gb is None else mem_gb
    r = pick_vlm(plat, arch or _p.machine().lower(), mem, vram_gb, cpu_ok, no_gpu)
    mid = pick if pick and pick in mf and mf[pick].get('kind') == 'vlm' else None
    out = dict(r, auto=mid is None, mem_gb=round(mem, 1))
    if mid: out.update(model_id=mid, tier='A' if mid == 'qwen3vl-8b-q4' else 'B')
    elif not out['model_id']: out['model_id'] = 'qwen3vl-4b-q4'
    out['alias'] = mf[out['model_id']].get('alias') or out['model_id']
    return out


def vlm_file(role, choice, manifest=None):
    """role＝model｜mmproj → 該模型清單項的檔名。"""
    mf = manifest or load_manifest()
    return next((f['name'] for f in mf[choice['model_id']]['files'] if f.get('role') == role), None)


def gate_for_cmd(cmd, avail_gb=None):
    """啟動前看 start_cmd 的 -m／--mmproj 檔案大小總和（EDITDESK_VLM_NOGATE=1 略過；找不到檔／量不到記憶體＝放行）。回 {ok, level, need_gb, avail_gb}。"""
    import shlex
    free = {'ok': True, 'level': 'ok', 'need_gb': 0, 'avail_gb': None}
    if os.environ.get('EDITDESK_VLM_NOGATE') == '1': return free
    try: parts = [x[1:-1] if len(x) > 1 and x[0] == x[-1] == '"' else x for x in shlex.split(cmd, posix=(os.name != 'nt'))]   # Windows 的非 posix 模式會留著引號：路徑有空白／中文時
    except ValueError: return free
    tot = 0
    for i, x in enumerate(parts[:-1]):
        if x in ('-m', '--model', '--mmproj'):
            try: tot += os.path.getsize(os.path.expanduser(parts[i + 1]))
            except OSError: pass
    if not tot: return free
    return gate_level(tot, available_mem_gb() if avail_gb is None else avail_gb)


# ---------- 離線匯入／匯出包（C4-6；設計 §2.5） ----------
PACK_INDEX = 'atro-models.json'


def _pack_open(src):
    """回 (讀取函式 open(name)→二進位檔物件, 清單 dict, 關閉函式)。src＝資料夾或 .zip（zip 用 store 不壓縮，但讀的時候不假設）。"""
    import zipfile
    if os.path.isdir(src):
        ip = os.path.join(src, PACK_INDEX)
        with open(ip, encoding='utf-8') as fh: idx = json.load(fh)
        return (lambda rel: open(os.path.join(src, *rel.split('/')), 'rb')), idx, (lambda: None)
    z = zipfile.ZipFile(src)
    names = {n.rstrip('/'): n for n in z.namelist()}
    root = ''
    if PACK_INDEX not in names:                                         # 壓縮時外面多包了一層資料夾
        for n in names:
            if n.endswith('/' + PACK_INDEX) and n.count('/') == 1: root = n[:-len(PACK_INDEX)]; break
        else: z.close(); raise FileNotFoundError('包裡沒有 %s' % PACK_INDEX)
    idx = json.loads(z.read(root + PACK_INDEX).decode('utf-8'))
    return (lambda rel: z.open(root + rel)), idx, z.close


def import_pack(src, manifest=None, root=None, emit=None, cancel=None):
    """匯入離線包：逐檔核 sha256——以 App 內清單為準，不信包內寫的雜湊；包內有清單沒有的 id／檔就略過並列出；雜湊不對的拒收（其他照收）。
    同一顆 APFS 磁碟的資料夾包用 cp -c（clone，瞬間、不佔兩倍空間），其他一般複製。回 {ok, imported:[{id,file}], rejected:[{id,file,code}], skipped:[{id,file?}]}。
    包格式：根目錄 atro-models.json＝{models:{<id>:{files:[{name}]}}}（只需要 id 與檔名；舉凡 revision／sha256 都只是參考）＋ <id>/<檔名>。"""
    emit = emit or (lambda **k: None); manifest = manifest or load_manifest(); root = root or models_root()
    opener, idx, close = _pack_open(src); out = {'ok': True, 'imported': [], 'rejected': [], 'skipped': []}
    try:
        packm = idx.get('models') if isinstance(idx, dict) else None
        if not isinstance(packm, dict): raise ValueError('%s 格式不對' % PACK_INDEX)
        for mid, pm in packm.items():
            if mid not in manifest: out['skipped'].append({'id': mid}); continue
            m = manifest[mid]; d = os.path.join(root, m.get('dir') or mid); byname = {f['name']: f for f in m['files']}
            if marker_ok(mid, manifest, root): continue                    # 執行庫已經裝好（解開後原檔就刪了）：不用再收一次
            for pf in (pm.get('files') or []):
                name = pf.get('name') if isinstance(pf, dict) else pf
                if os.path.basename(name or '') != name or name not in byname: out['skipped'].append({'id': mid, 'file': name}); continue      # 檔名帶路徑（../）或清單沒有 → 略過
                f = byname[name]; dst = os.path.join(d, name)
                if os.path.isfile(dst) and os.path.getsize(dst) == f['size']: continue                                                     # 已經有了
                if cancel is not None and cancel.is_set(): out['ok'] = False; return out
                os.makedirs(d, exist_ok=True); part = dst + '.part'
                try:
                    if os.path.isdir(src) and sys.platform == 'darwin' and shutil.which('cp'):
                        sp = os.path.join(src, mid, name)
                        r = subprocess.run(['cp', '-c', sp, part], capture_output=True)
                        if r.returncode != 0: shutil.copyfile(sp, part)
                    else:
                        total = f.get('size') or 0; n = 0
                        with opener(mid + '/' + name) as fi, open(part, 'wb') as fo:
                            for b in iter(lambda: fi.read(4 << 20), b''):
                                fo.write(b); n += len(b); emit(id=mid, file=name, done=n, total=total, speed=0, state='importing')
                except (OSError, KeyError) as e:
                    if os.path.exists(part): _remove(part)
                    out['rejected'].append({'id': mid, 'file': name, 'code': 'missing', 'detail': str(e)}); continue
                size = os.path.getsize(part)
                if size != f['size']: _remove(part); out['rejected'].append({'id': mid, 'file': name, 'code': 'size'}); emit(id=mid, file=name, done=0, total=f['size'], speed=0, state='error', code='size'); continue
                lastt = [0.0]
                def hv(n, mid=mid, name=name, size=size):
                    if time.time() - lastt[0] >= 0.5: lastt[0] = time.time(); emit(id=mid, file=name, done=n, total=size, speed=0, state='verifying')
                got = _sha256(part, on_bytes=hv, cancel=cancel)
                if got is None: _remove(part); out['ok'] = False; return out
                if got != f['sha256']:
                    _remove(part); out['rejected'].append({'id': mid, 'file': name, 'code': 'sha_mismatch'}); emit(id=mid, file=name, done=0, total=size, speed=0, state='error', code='sha_mismatch', detail='%s 的雜湊與 App 清單不符，已拒收' % name); continue
                _replace(part, dst); out['imported'].append({'id': mid, 'file': name}); emit(id=mid, file=name, done=size, total=size, speed=0, state='done')
            if m.get('unzip') and all(os.path.isfile(os.path.join(d, f['name'])) and os.path.getsize(os.path.join(d, f['name'])) == f['size'] for f in m['files']):      # winasr79：執行庫收齊了就解開（以前要等下次按下載才解）
                ok, why = unzip_post(mid, manifest, root, emit=emit)
                if not ok: out['rejected'].append({'id': mid, 'file': byname and next(iter(byname)), 'code': 'unzip', 'detail': why}); emit(id=mid, file='', done=0, total=None, speed=0, state='error', code='unzip', detail=why)
    finally: close()
    out['ok'] = not out['rejected'] or bool(out['imported'])
    return out


def export_pack(dest, ids=None, manifest=None, root=None, zip_it=False):
    """把本機已備齊（含舊位置、Hugging Face 快取）且授權允許再散布的模型打成離線包資料夾（zip_it＝再包成 .zip，store 不壓縮）。回 {ok, dest, exported:[id], skipped:[{id, why}]}。
    不允許再散布：清單項 redistribute 為 False（MiniCPM 這類；目前清單裡的都是 Apache／MIT，可以）。"""
    manifest = manifest or load_manifest(); root = root or models_root(); pick = bool(ids); ids = ids or list(manifest)
    os.makedirs(dest, exist_ok=True); idx = {'format': 1, 'models': {}}; out = {'ok': True, 'dest': dest, 'exported': [], 'skipped': []}
    for mid in ids:
        m = manifest.get(mid)
        if not m: out['skipped'].append({'id': mid, 'why': 'unknown'}); continue
        if m.get('redistribute') is False: out['skipped'].append({'id': mid, 'why': 'license'}); continue
        paths = {}
        for f in m['files']:
            p, _src = locate(mid, f, manifest, root, verify_legacy=True)
            if not p or (_src == 'bundled' and not pick): break                 # pubfix1：內附檔（跟程式一起出貨）沒指名就不打包
            paths[f['name']] = p
        else:
            td = os.path.join(dest, mid); os.makedirs(td, exist_ok=True)
            for name, p in paths.items():
                dst = os.path.join(td, name)
                if os.path.exists(dst): _remove(dst)
                if sys.platform == 'darwin' and subprocess.run(['cp', '-c', p, dst], capture_output=True).returncode == 0: continue
                shutil.copyfile(p, dst)
            idx['models'][mid] = {'revision': m.get('revision', ''), 'files': [{'name': f['name'], 'size': f['size'], 'sha256': f['sha256']} for f in m['files']]}
            out['exported'].append(mid); continue
        out['skipped'].append({'id': mid, 'why': 'not_installed'})
    common.save_json(os.path.join(dest, PACK_INDEX), idx, ensure_ascii=False, indent=1)
    if zip_it:
        import zipfile
        zp = dest.rstrip('/\\') + '.zip'
        with zipfile.ZipFile(zp, 'w', zipfile.ZIP_STORED, allowZip64=True) as z:
            for dp, _dn, fns in os.walk(dest):
                for fn in fns: full = os.path.join(dp, fn); z.write(full, os.path.relpath(full, dest))
        out['zip'] = zp
    return out


# ---------- 給 Python 流程用：用 Hugging Face repo 名找到本機『一個資料夾』（asr_qwen／asr 的 mlx 載入要整個資料夾） ----------
def model_id_for_repo(repo, manifest=None):
    for mid, m in (manifest or load_manifest()).items():
        if repo in (m.get('hf_cache'), m.get('repo')): return mid
    return None


def label(mid, manifest=None):
    """模型顯示名（繁中語言檔）；找不到就用 id。"""
    try:
        k = (manifest or load_manifest())[mid].get('label_key', '')
        with open(os.path.join(common.ZONE, 'locales', 'zh-TW.json'), encoding='utf-8') as fh: return json.load(fh).get(k) or mid
    except Exception: return mid


def single_dir(mid, manifest=None, root=None, verify=False):
    """這個模型的所有檔都在同一個資料夾裡（App 模型資料夾，或某一個 Hugging Face snapshots/<版本>/）就回那個資料夾，否則 None。"""
    mf = manifest or load_manifest(); root = root or models_root(); dirs = set()
    for f in mf[mid]['files']:
        p, _src = locate(mid, f, mf, root, verify_legacy=verify)
        if not p: return None
        dirs.add(os.path.dirname(p))
    return dirs.pop() if len(dirs) == 1 else None


def materialize(mid, manifest=None, root=None):
    """檔案分散在不同位置（例如舊快取版本不同、少幾個小檔）：把找得到的檔 clone／複製進 App 模型資料夾，湊成一個完整資料夾。回資料夾或 None。"""
    mf = manifest or load_manifest(); root = root or models_root(); m = mf[mid]; d = os.path.join(root, m.get('dir') or mid); os.makedirs(d, exist_ok=True)
    for f in m['files']:
        p, _src = locate(mid, f, mf, root, verify_legacy=True)
        if not p: return None
        dst = os.path.join(d, f['name'])
        if os.path.abspath(p) == os.path.abspath(dst) or (os.path.isfile(dst) and os.path.getsize(dst) == f['size']): continue
        tmp = dst + '.part'
        if sys.platform == 'darwin' and subprocess.run(['cp', '-c', os.path.realpath(p), tmp], capture_output=True).returncode == 0: pass
        else: shutil.copyfile(p, tmp)
        _replace(tmp, dst)
    return d


def repair(repo, printer=print, manifest=None, root=None):
    """模型載入失敗時叫：這個 repo 的每個檔重算 sha256，不符的＝壞掉了：App 模型資料夾裡的刪掉、舊位置（Hugging Face 快取…不是我們的檔）取消登記不再採用。
    回壞掉的檔名（空＝檔案都沒問題，載入失敗是別的原因）。之後 ensure_dir_for_repo 會重新下載缺的。清單沒有這個 repo＝[]。"""
    mf = manifest or load_manifest(); mid = model_id_for_repo(repo, mf)
    if not mid: return []
    root = root or models_root(); bad = []
    for f in mf[mid]['files']:
        p, src = locate(mid, f, mf, root, verify_legacy=False)
        if not p or src == 'bundled' or _sha256(p) == f['sha256']: continue
        bad.append(f['name'])
        if src == 'app': _remove(p)
        else:
            reg = _reg_load(root)
            if reg.pop('%s/%s' % (mid, f['name']), None) is not None: _reg_save(root, reg)
    if bad: printer('模型檔損壞（%s：%s）→ 重新下載' % (label(mid, mf), '、'.join(bad)))
    return bad


class Printer:
    """把下載事件合成人看的進度行（每 2 秒一行）：『　下載 Qwen3-ASR：43%（52.0 MB/s，約剩 3 分）』。給 Python 流程（步驟紀錄只看最後兩行）。"""
    def __init__(self, name, total, printer=print, every=2.0): self.name, self.total, self.pr, self.every = name, total, printer, every; self.files = {}; self.t = 0.0; self.v = False

    def __call__(self, **ev):
        st = ev.get('state'); f = ev.get('file')
        if st in ('downloading', 'done', 'skipped') and f: self.files[f] = ev.get('done') or 0
        if st == 'verifying' and not self.v: self.v = True; self.pr('　驗證檔案中…（%s）' % self.name)
        if st == 'downloading' and time.time() - self.t >= self.every:
            self.t = time.time(); done = sum(self.files.values()); pct = int(done * 100 / self.total) if self.total else 0; sp = ev.get('speed') or 0
            eta = ('，約剩 %d 分' % max(1, round((self.total - done) / sp / 60))) if sp and self.total > done else ''
            self.pr('　下載 %s：%d%%（%.1f MB/s%s）' % (self.name, pct, sp / 1048576, eta))
        if st == 'error': self.pr('　下載失敗：%s' % (ev.get('detail') or ev.get('code')))


def ensure_dir_for_repo(repo, printer=print, manifest=None, root=None, on_progress=None):
    """用 Hugging Face repo 名取得本機資料夾（沒有就用 model_dl 下載：固定 revision、續傳、sha256、進度行）。清單沒有這個 repo＝回 None（呼叫端照舊用 repo 名）；下載失敗丟 RuntimeError。"""
    try: mf = manifest or load_manifest()
    except Exception: return None
    mid = model_id_for_repo(repo, mf)
    if not mid: return None
    root = root or models_root(); d = single_dir(mid, mf, root, verify=True)
    if d: return d
    total = sum(f['size'] for f in mf[mid]['files']); name = label(mid, mf)
    printer('第一次使用，正在下載%s（約 %.1f GB，只需下載一次；中斷了下次會接著下載）…' % (name, total / GB))
    pr = Printer(name, total, printer)
    def emit(**ev):
        pr(**ev)
        if on_progress and ev.get('state') == 'downloading': on_progress(done=sum(pr.files.values()), total=total, speed=ev.get('speed') or 0)
    r = ensure(mid, mf, root, emit=emit)
    if not r['ok']: raise RuntimeError('下載%s失敗：%s' % (name, '；'.join((e.get('detail') or e['code']) for e in r['errors'])))
    d = single_dir(mid, mf, root, verify=False) or materialize(mid, mf, root)
    if not d: raise RuntimeError('%s 下載後找不到完整資料夾' % name)
    printer('下載完成：%s' % name)
    return d


# ---------- 命令列 ----------
def _out(**k): print(json.dumps(k, ensure_ascii=False), flush=True)


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(description='模型清單＋下載器'); sub = ap.add_subparsers(dest='cmd', required=True)
    for n in ('list', 'resumable'): sub.add_parser(n)
    sp = sub.add_parser('import'); sp.add_argument('src')
    sp = sub.add_parser('export'); sp.add_argument('dest'); sp.add_argument('--ids', default=''); sp.add_argument('--zip', action='store_true')
    for n in ('status', 'ensure', 'gate'): sp = sub.add_parser(n); sp.add_argument('id')
    sub.choices['ensure'].add_argument('--only', default='')
    sp = sub.add_parser('tier')
    for a, t in (('--mem-gb', float), ('--vram-gb', float)): sp.add_argument(a, type=t, default=None)
    sp.add_argument('--arch', default=None); sp.add_argument('--platform', default=None); sp.add_argument('--cpu-ok', action='store_true')
    a = ap.parse_args(argv); mf = load_manifest()
    if a.cmd == 'list':
        for mid in mf: _out(**{k: v for k, v in status(mid, mf).items() if k != 'files'}, kind=mf[mid]['kind'], license=mf[mid]['license'], min_mem_gb=mf[mid]['min_mem_gb'])
        return 0
    if a.cmd == 'status': _out(**status(a.id, mf, verify_legacy=True)); return 0
    if a.cmd == 'resumable': _out(items=resumable(mf)); return 0
    if a.cmd == 'tier':
        plat = a.platform or common.platform_key(); import platform as _p
        mem = a.mem_gb if a.mem_gb is not None else detect_mem_gb()
        vr = a.vram_gb if a.vram_gb is not None else (windows_vram_gb() if plat == 'windows' and os.name == 'nt' else None)
        pb = probe_llama() if plat == 'windows' and os.name == 'nt' else None
        _out(mem_gb=round(mem, 1), vram_gb=vr, backend=pb['backend'] if pb else None, device=pb['device'] if pb else None, **pick_vlm(plat, a.arch or _p.machine().lower(), mem, vr, a.cpu_ok)); return 0
    if a.cmd == 'gate': _out(**mem_gate(a.id, available_mem_gb(), mf)); return 0
    if a.cmd == 'export': r = export_pack(a.dest, [x for x in a.ids.split(',') if x] or None, mf, zip_it=a.zip); _out(state='done', **r); return 0 if r['exported'] else 1
    if a.cmd == 'import':
        cancel = threading.Event()
        for sg in (signal.SIGINT, signal.SIGTERM): signal.signal(sg, lambda *_: cancel.set())
        try: r = import_pack(a.src, mf, emit=lambda **k: _out(**k), cancel=cancel)
        except Exception as e: _out(id='import', file='', done=0, total=0, speed=0, state='error', code='bad_pack', detail=str(e)); return 1
        _out(id='import', file='', done=0, total=0, speed=0, state='done' if r['ok'] else 'paused', **{k: v for k, v in r.items() if k != 'ok'}); return 0 if r['ok'] else 2 if cancel.is_set() else 1
    cancel = threading.Event()
    for s in (signal.SIGINT, signal.SIGTERM): signal.signal(s, lambda *_: cancel.set())
    r = ensure(a.id, mf, only=[x for x in a.only.split(',') if x] or None, emit=lambda **k: _out(**k), cancel=cancel)
    return 0 if r['ok'] else 2 if cancel.is_set() else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
