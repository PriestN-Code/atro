"""本機選檔小幫手：讓專案設定網頁按「選擇…」時，跳出 Windows 的資料夾／檔案視窗，回傳完整路徑。
用法：python core/pick_server.py        （只聽 127.0.0.1:8791；只回傳你選的路徑，不讀寫任何檔案）
GET /ping → {ok}；GET /pick?kind=folder|file&title=...&start=... → {path}（取消則 path 為空；這個 Python 沒有 tkinter（如 Mac 的 venv）回 {path:'', error}）
預留給打包後 App／終端機的通道（協定見 BRIDGE_PROTOCOL.md）：
  POST /run  {project, ...} → 存成 <request_dir>/<job>.json；bridge_config.json 有 runner 就執行，回 {ok, job}
  GET /status?job=<id> → {state: saved|running|done|failed, returncode, log_tail}
  GET /run_state?project=<專案資料夾> → run_pipeline 的 run_state.json（步驟狀態與檢查點）
  POST /save_edit {project, module, doc} → 專案設定改的值寫進專案 logic.json（桌面版：主程序帶目前開啟的專案；舊 Kiri.exe：只收本機頁面、只限分區 projects 內）"""
import hmac, json, os, re, subprocess, sys, tempfile, threading, time, urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer
sys.stdout.reconfigure(encoding='utf-8')
DLG = r'''
import sys, tkinter as tk
from tkinter import filedialog
kind, title, start = sys.argv[1:4]
r = tk.Tk(); r.withdraw(); r.attributes('-topmost', True)
kw = dict(title=title or None, parent=r)
if start: kw['initialdir'] = start
p = filedialog.askdirectory(**kw) if kind == 'folder' else filedialog.askopenfilename(**kw)
sys.stdout.buffer.write((p or '').encode('utf-8'))
'''
HERE = os.path.dirname(os.path.abspath(__file__))
CFG = {'port': 8791, 'runner': None, 'request_dir': '_bridge', 'python': None, 'console_html': None}   # python／console_html 由 kiri_app（exe）填
try: CFG.update(json.load(open(os.path.join(HERE, 'bridge_config.json'), encoding='utf-8')))
except Exception: pass
JOBS = {}
TOKEN = os.environ.pop('EDITDESK_SVC_TOKEN', '')   # 桌面版 main.js 啟動時給的隨機權杖；pop 掉，流程腳本／終端機不會繼承到
def PYEXE(): return CFG.get('python') or sys.executable          # 打包成 exe 後 sys.executable 是 exe，不能拿來跑 -c
def run_dlg(kind, title, start):                                  # 跳選檔視窗；回 (路徑, 錯誤)。tkinter 不能用（Mac venv 沒有）就回錯誤，不要讓頁面以為是取消
    if os.name == 'nt': start = start.replace('/', chr(92))
    try: r = subprocess.run([PYEXE(), '-c', DLG, kind, title, start], capture_output=True)
    except Exception as e: return '', '選檔視窗開不起來：%s' % e
    if r.returncode != 0:
        err = r.stderr.decode('utf-8', 'replace').strip().splitlines()
        return '', '選檔視窗開不起來（%s）；請在桌面版用「選擇…」或直接貼上路徑' % (err[-1] if err else 'returncode %d' % r.returncode)
    return r.stdout.decode('utf-8', 'replace').strip().replace(chr(92), '/'), ''


def start_job(body):
    d = os.path.abspath(os.path.join(HERE, '..', CFG['request_dir'])); os.makedirs(d, exist_ok=True)
    job = time.strftime('%Y%m%d_%H%M%S') + '_%03d' % (int(time.time() * 1000) % 1000); req = os.path.join(d, job + '.json')   # 毫秒：同一秒兩個 run 不互蓋
    json.dump(body, open(req, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    JOBS[job] = {'state': 'saved', 'returncode': None, 'log': os.path.join(d, job + '.log')}
    if CFG.get('runner'):
        cmd = [str(x).replace('{project}', str(body.get('project', ''))).replace('{request}', req) for x in CFG['runner']]
        def go():
            JOBS[job]['state'] = 'running'
            with open(JOBS[job]['log'], 'wb') as lg: rc = subprocess.run(cmd, stdout=lg, stderr=subprocess.STDOUT, cwd=os.path.join(HERE, '..')).returncode
            JOBS[job].update(state='done' if rc == 0 else 'failed', returncode=rc)
        threading.Thread(target=go, daemon=True).start()
    return job


SE_TX = {   # save_edit 回給頁面的錯誤（規則 19 字串表；頂列紅點滑過說明，一句話、不放代碼）
    'noProj': '這個資料夾不是專案（找不到 project.json），設定改動沒存',
    'outside': '這個專案不在工作區，設定改動沒存',
    'badMod': '這項設定的格式不對，沒存',
    'writeFail': '設定寫不進專案資料夾，沒存',
}


def save_edit(body):
    zone = os.path.abspath(os.path.join(HERE, '..'))
    proj = os.path.abspath(str(body.get('project', '')).replace('/', os.sep)); mid = str(body.get('module', ''))
    sys.path.insert(0, HERE); import common   # 專案根目錄可設定（W8）
    if not os.path.exists(os.path.join(proj, 'project.json')): return {'error': SE_TX['noProj'], 'code': 'not a project'}, 403
    # 0.5.85 #1：桌面版（有權杖）＝主程序帶「目前開啟的專案」進來（main.js 不採用頁面傳的路徑），跟開專案同一套判斷，工作區外的專案也能存；
    # 沒權杖（舊 Kiri.exe／手動跑，任何本機頁面都可能送來）才維持「只限工作區 projects 底下」
    if not TOKEN and os.path.dirname(proj).lower() != common.projects_dir(zone).lower(): return {'error': SE_TX['outside'], 'code': 'not a project'}, 403
    if not re.fullmatch(r'[\w.-]+', mid) or not isinstance(body.get('doc'), dict): return {'error': SE_TX['badMod'], 'code': 'bad module'}, 400
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, 'modules'))
        with open(os.path.join(td, 'modules', mid + '.json'), 'w', encoding='utf-8') as f: json.dump(body['doc'], f, ensure_ascii=False)
        r = subprocess.run([PYEXE(), '-I', '-X', 'utf8', os.path.join(HERE, 'logic_apply.py'), '--project', proj, '--from', td, '--params-only'], capture_output=True, cwd=zone, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if r.returncode == 3: return {'error': r.stderr.decode('utf-8', 'replace').strip().splitlines()[-1], 'code': 'fps locked'}, 409   # exportsync：已剪過的專案不能改輸出 fps（其他設定照存；原因是 logic_apply 印的白話句）
    if r.returncode != 0: return {'error': SE_TX['writeFail'], 'detail': r.stderr.decode('utf-8', 'replace')[-400:]}, 500
    try: stale = json.load(open(os.path.join(proj, 'logic.json'), encoding='utf-8')).get('stale_from')
    except Exception: stale = None
    return {'ok': True, 'stale_from': stale}, 200



def _pid_in_tasklist(out, pid):
    """tasklist /FO CSV /NH 的輸出（bytes，不解碼）裡有沒有這個 PID：CSV 的 PID 欄固定是 \"1234\"，純 ASCII，所以不管主控台是 cp950／cp936／UTF-8 都不用解碼。"""
    return ('"%d"' % int(pid)).encode('ascii') in (out or b'')

def _pid_alive(pid):
    """行程還在嗎（Windows 用 tasklist；其他 os.kill(pid, 0)）。查不出來＝當作還在，不誤判。
    B5（fix1124）：Windows 的 tasklist 輸出是系統碼頁（中文系統 cp950），text=True 會用 UTF-8 解碼、每次開專案噴 UnicodeDecodeError → 改讀 bytes＋CSV 格式的 PID 欄比對，完全不解碼。"""
    try:
        if os.name == 'nt':
            import subprocess
            return _pid_in_tasklist(subprocess.run(['tasklist', '/FI', 'PID eq %d' % int(pid), '/FO', 'CSV', '/NH'], capture_output=True).stdout, pid)
        os.kill(int(pid), 0); return True
    except ProcessLookupError: return False
    except PermissionError: return True
    except Exception: return True

def _parent_gone_fn(pid):
    """回傳一個「父行程是否已不在」的檢查函式。Windows 開一次控制代碼（SYNCHRONIZE）再 WaitForSingleObject(0)，不怕 PID 被重用、也不用每次叫 tasklist；POSIX 用 pid 存活＋ppid 沒被收養（變 1／換人）。"""
    if os.name == 'nt':
        import ctypes
        k = ctypes.windll.kernel32; k.OpenProcess.restype = ctypes.c_void_p; k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        h = k.OpenProcess(0x00100000, False, int(pid))   # SYNCHRONIZE
        if not h: return lambda: not _pid_alive(pid)     # 開不到：退回 tasklist 查
        return lambda: k.WaitForSingleObject(h, 0) == 0   # WAIT_OBJECT_0＝行程已結束
    ppid0 = os.getppid()
    return lambda: (not _pid_alive(pid)) or (ppid0 == int(pid) and os.getppid() != ppid0)

def _die_with_children():
    """收掉自己與它開的流程腳本（run_pipeline→ffmpeg…）後結束。Mac／Linux：自己是行程群組組長（main.js detached）→ 整組 SIGTERM；Windows：taskkill /T /F。"""
    try:
        if os.name == 'nt':
            subprocess.run(['taskkill', '/T', '/F', '/PID', str(os.getpid())], capture_output=True, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        else:
            import signal
            if os.getpgrp() == os.getpid(): os.killpg(os.getpgrp(), signal.SIGTERM)   # 自己也在組內、一起收到 SIGTERM（執行緒裡不能改 signal handler）；下面 os._exit 是保險
    finally: os._exit(0)

def watch_parent(pid, interval=2.0):
    """桌面版 main.js 以 EDITDESK_PARENT_PID 傳入 Electron 主程序 PID；它被 kill -9／閃退時服務不再有人需要 → 自己收尾。頁面重載不影響（主程序 PID 不變）。"""
    gone = _parent_gone_fn(pid)
    def loop():
        while True:
            time.sleep(interval)
            try:
                if gone():
                    try: print('父行程已不在，服務結束', flush=True)   # Electron 被 kill 後 stdout 管線已斷：寫不出去不能擋住收尾（實機踩到，BrokenPipe 被下面的 except 吞掉＝沒結束）
                    except Exception: pass
                    _die_with_children()
            except Exception: pass
    threading.Thread(target=loop, daemon=True).start()

class H(BaseHTTPRequestHandler):
    def _own(self): return ('http://127.0.0.1:%d' % int(CFG['port']), 'http://localhost:%d' % int(CFG['port']))
    def _send(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        hd = {'Content-Type': 'application/json; charset=utf-8', 'Content-Length': str(len(b))}
        if not TOKEN and self.headers.get('Origin') in self._own(): hd.update({'Access-Control-Allow-Origin': self.headers['Origin'], 'Vary': 'Origin', 'Access-Control-Allow-Headers': 'Content-Type'})   # 不再給 *：只有本機服務自己送的頁面可跨來源讀
        for k, v in hd.items(): self.send_header(k, v)
        self.end_headers(); self.wfile.write(b)
    def _deny(self, path, q):                                      # 回 None＝放行；否則 (錯誤, 狀態碼)
        if TOKEN:                                                  # 桌面版：每個端點都要權杖（header 優先，?t= 備用）
            t = self.headers.get('X-Kacha-Token') or (q.get('t') or [''])[0]
            return None if hmac.compare_digest(t.encode('utf-8'), TOKEN.encode('utf-8')) else ({'error': 'token'}, 401)
        if path in ('/ping', '/popup'): return None                # 舊 Kiri.exe／手動跑：沒權杖，擋掉別的網站送來的請求
        o = self.headers.get('Origin')
        if (o is not None and o not in self._own()) or self.headers.get('Sec-Fetch-Site') == 'cross-site': return ({'error': 'origin'}, 403)
        return None
    def do_OPTIONS(self): self._send({})
    def do_POST(self):
        u = urllib.parse.urlparse(self.path); path = u.path
        if path not in ('/run', '/save_edit'): return self._send({'error': 'not found'}, 404)
        d = self._deny(path, urllib.parse.parse_qs(u.query))
        if d: return self._send(*d)
        try: body = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)).decode('utf-8') or '{}')
        except Exception: return self._send({'error': 'bad json'}, 400)
        if path == '/save_edit':
            if self.headers.get('Origin') not in (None,) + self._own(): return self._send({'error': 'origin'}, 403)   # 其他網站不能改專案設定
            res, code = save_edit(body); return self._send(res, code)
        self._send({'ok': True, 'job': start_job(body), 'runner': bool(CFG.get('runner'))})
    def do_GET(self):
        u = urllib.parse.urlparse(self.path); q = urllib.parse.parse_qs(u.query)
        d = self._deny(u.path, q)
        if d: return self._send(*d)
        if u.path in ('/', '/index.html', '/console') and CFG.get('console_html'):      # exe 模式：直接送專案設定網頁
            try: b = open(CFG['console_html'], 'rb').read()
            except Exception: return self._send({'error': 'no console'}, 404)
            self.send_response(200); self.send_header('Content-Type', 'text/html; charset=utf-8'); self.send_header('Content-Length', str(len(b))); self.send_header('Cache-Control', 'no-store'); self.end_headers(); self.wfile.write(b); return
        if u.path == '/ping': return self._send({'ok': True, 'version': 1, 'runner': bool(CFG.get('runner'))})
        if u.path == '/status':
            j = JOBS.get((q.get('job') or [''])[0])
            if not j: return self._send({'error': 'no such job'}, 404)
            tail = ''
            try: tail = open(j['log'], encoding='utf-8', errors='replace').read()[-1500:]
            except Exception: pass
            return self._send({'state': j['state'], 'returncode': j['returncode'], 'log_tail': tail})
        if u.path == '/run_state':                               # 一鍵跑完的進度：<project>/run_state.json（只允許分區內的專案）
            proj = os.path.abspath((q.get('project') or [''])[0].replace('/', os.sep))
            if not os.path.exists(os.path.join(proj, 'project.json')): return self._send({'error': 'not a project'}, 403)   # 只讀有 project.json 的資料夾
            f = os.path.join(proj, 'run_state.json')
            try: st = json.load(open(f, encoding='utf-8'))
            except Exception: st = {'steps': {}, 'waiting': None}
            if not isinstance(st, dict): st = {'steps': {}, 'waiting': None}      # flow77：狀態檔被寫壞（不是物件）不能讓每次輪詢都丟例外
            st['steps'] = {k: v for k, v in st['steps'].items() if isinstance(v, dict)} if isinstance(st.get('steps'), dict) else {}
            st['has_cleanup'] = os.path.exists(os.path.join(proj, 'talk', 'cleanup_plan.json'))   # fixa：沒有移除贅字的結果＝〔修剪停頓〕反灰
            try: st['stale_from'] = json.load(open(os.path.join(proj, 'logic.json'), encoding='utf-8')).get('stale_from')
            except Exception: pass
            for sid, rec in (st.get('steps') or {}).items():                 # 執行中：附上 log 最後兩行與已經過秒數，網頁顯示進度
                if rec.get('state') != 'running': continue
                if rec.get('pid') and not _pid_alive(rec['pid']) and not (st.get('pid') and _pid_alive(st['pid'])):   # win07：步驟子行程剛結束、run_pipeline（st.pid）還沒寫 done——Windows 的 tasklist 立刻查不到子行程（Mac 是 zombie 仍算活著），執行者還在就不算中斷   # 2026-11-22 作者：顯示跑了 7 小時——行程早就不在（App 關掉／換版時被停），只是狀態檔停在 running → 回報成中斷，畫面不再一直輪詢、監視器不再反覆重載
                    try: now_rec = (json.load(open(f, encoding='utf-8')).get('steps') or {}).get(sid) or {}   # win07：tasklist 一次約 0.5 秒，查完時 run_pipeline 可能已寫好 done 並結束 → 重讀一次狀態檔
                    except Exception: now_rec = {}
                    if now_rec and (now_rec.get('state') != 'running' or now_rec.get('pid') != rec.get('pid')): rec.clear(); rec.update(now_rec); continue
                    rec.update(state='failed', note='上次執行中斷（App 關閉或更新時被停掉），請重新執行'); continue
                try:
                    lines = [l.strip() for l in open(os.path.join(proj, rec.get('log') or ('run_logs/%s.log' % sid)), encoding='utf-8', errors='replace').read().splitlines() if l.strip() and not l.startswith('#')]
                    rec['tail'] = ' ｜ '.join(lines[-2:])[-240:]
                except Exception: rec['tail'] = ''
                try: rec['elapsed_s'] = int(time.time() - float(rec['started_at'])) if rec.get('started_at') else int(time.time() - time.mktime(time.strptime(rec['started'], '%Y-%m-%d %H:%M:%S')))   # started_at（epoch 秒）優先；舊的 run_state 只有 started 字串
                except Exception: pass
                if rec.get('last_seconds') is None and rec.get('seconds'): rec['last_seconds'] = rec['seconds']   # 舊的 run_state：執行中時 seconds 還是上一次的耗時
            return self._send(st)
        if u.path in ('/new_project', '/open'):                  # exe 模式：用素材資料夾開新專案／切到既有專案，然後重建專案設定
            g = lambda k, d='': (q.get(k) or [d])[0]
            zone = os.path.abspath(os.path.join(HERE, '..'))
            if u.path == '/new_project':
                cmd = [PYEXE(), '-X', 'utf8', os.path.join(HERE, 'new_project.py'), '--media', g('media').replace('/', os.sep), '--mode', g('mode', 'talk')] + (['--dir', g('dir').replace('/', os.sep)] if g('dir') else []) + (['--assign', g('assign')] if g('assign') else []) + (['--files', g('files')] if g('files') else []) + (['--name', g('name')] if g('name') else [])   # ses93：每場各建一個專案要給專案名；stop91：拖檔案建專案＝只掃這幾個檔（JSON 檔路徑）；imp90：使用者確認過的素材對應（JSON 檔路徑）；proj89：指定專案存放資料夾（素材資料夾裡的 Kacha專案/）
                r = subprocess.run(cmd, capture_output=True, cwd=zone, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                lines = r.stdout.decode('utf-8', 'replace').strip().splitlines()
                try: info = json.loads(lines[-1])
                except Exception: return self._send({'error': '建立失敗', 'detail': (r.stdout + r.stderr).decode('utf-8', 'replace')[-600:]}, 500)
                proj = info['project'].replace('/', os.sep)
            else:
                proj = g('project').replace('/', os.sep); info = {'project': proj}
            if not os.path.exists(os.path.join(proj, 'project.json')): return self._send({'error': 'not a project'}, 404)
            r = subprocess.run([PYEXE(), '-X', 'utf8', os.path.join(HERE, 'build_logic_page.py'), '--project', proj], capture_output=True, cwd=zone, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            html = os.path.join(proj, 'logic_console.html')
            if r.returncode != 0 or not os.path.exists(html): return self._send({'error': '專案設定產生失敗', 'detail': (r.stdout + r.stderr).decode('utf-8', 'replace')[-600:]}, 500)
            CFG['console_html'] = html
            try: json.dump({'project': proj, 'at': time.strftime('%Y-%m-%d %H:%M:%S')}, open(os.path.join(zone, CFG['request_dir'], 'last_project.json'), 'w', encoding='utf-8'), ensure_ascii=False)
            except Exception: pass
            info['ok'] = True; return self._send(info)
        if u.path == '/pick':
            g = lambda k, d='': (q.get(k) or [d])[0]
            kind = 'folder' if g('kind') == 'folder' else 'file'
            out, err = run_dlg(kind, g('title'), g('start'))
            return self._send({'path': out, 'error': err} if err else {'path': out}, 500 if err else 200)
        if u.path == '/popup':                                   # 網頁用 window.open 開這頁；選完用 postMessage 把路徑交回原網頁後自動關閉
            g = lambda k, d='': (q.get(k) or [d])[0]
            kind = 'folder' if g('kind') == 'folder' else 'file'
            out, err = run_dlg(kind, g('title'), g('start'))
            html = ('<!doctype html><meta charset=utf-8><body style="font:14px sans-serif;padding:16px">%s<script>'
                    'try{opener.postMessage({pick:%s,path:%s},"*")}catch(e){}setTimeout(function(){close()},%d)</script>' % (err.replace('<', '&lt;') if err else '已選擇，視窗即將關閉…', json.dumps(g('id')), json.dumps(out), 8000 if err else 300))
            b = html.encode('utf-8'); self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8'); self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b); return
        self._send({'error': 'not found'}, 404)
    def log_message(self, *a): pass


class Server(HTTPServer):
    def handle_error(self, request, client_address):
        '''flow77：頁面重載／關視窗時用戶端先斷線（Windows＝WinError 10053／10054、Mac＝Broken pipe）不是錯誤——以前每次印一整段 traceback，把問題回報的「最近錯誤」洗掉。其他例外照舊印。'''
        if isinstance(sys.exc_info()[1], ConnectionError): return
        super().handle_error(request, client_address)


if __name__ == '__main__':
    if '--python' in sys.argv: CFG['python'] = sys.argv[sys.argv.index('--python') + 1]          # 桌面版：流程腳本用哪個 Python
    if '--port' in sys.argv: CFG['port'] = int(sys.argv[sys.argv.index('--port') + 1])
    if CFG.get('python') and CFG.get('runner') and str(CFG['runner'][0]).lower() in ('python', 'python3', 'py'): CFG['runner'][0] = CFG['python']
    _pp = os.environ.pop('EDITDESK_PARENT_PID', '')   # 桌面版：Electron 主程序 PID（pop 掉，流程腳本不繼承）；沒給（舊 Kiri.exe／手動跑）＝不監看
    if _pp.isdigit() and int(_pp) > 1: watch_parent(int(_pp), float(os.environ.get('EDITDESK_PARENT_POLL', '2')))
    print('選檔小幫手執行中 http://127.0.0.1:8791 （關閉視窗即停止）')
    Server(('127.0.0.1', int(CFG['port'])), H).serve_forever()
