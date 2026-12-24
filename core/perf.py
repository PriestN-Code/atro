"""量測（D2，設計 §7「沒量就不算優化」）：每一層、每支素材記耗時與記憶體峰值到 <專案>/logs/perf.jsonl（一行一筆 JSON，只 append）。
一筆＝{t（時間）, run（這個程序的代號）, layer, item, s（秒）, rss_mb（本程序峰值）, child_mb（這次呼叫的子程序峰值；量不到＝省略）, …額外欄位}。
layer：scan（既有掃描＝ffprobe）／l0／l1v（畫面）／l1a（聲音）／step:<步驟id>（run_pipeline 的每一步）。item＝素材相對路徑或空字串（整批／整步）。
給程式用：record()、timed()（with 區塊自動記）、run()（跑子程序並量它的記憶體峰值；POSIX 用 wait4 的 ru_maxrss，Windows 量不到＝None）。
印摘要：core/perf_report.py。
環境變數 EDITDESK_PERF_TAG＝這次的標籤（冷跑／熱跑，perf_report 分組顯示）；EDITDESK_PERF_OFF=1＝不記。"""
import json, os, re, subprocess, sys, threading, time

_LOCK = threading.Lock()
RUN = '%s-%d' % (time.strftime('%Y%m%d-%H%M%S'), os.getpid())
TAG = os.environ.get('EDITDESK_PERF_TAG', '')


def log_path(proj):
    return os.path.join(proj, 'logs', 'perf.jsonl')


def _mb(v):
    """getrusage 的 ru_maxrss：macOS 是位元組，Linux 是 KB。"""
    return round(v / (1048576 if sys.platform == 'darwin' else 1024), 1)


def rss_mb():
    """本程序到目前為止的記憶體峰值（MB）；量不到回 None。"""
    try:
        import resource
        return _mb(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    except Exception:
        pass
    if os.name == 'nt':                                                       # Windows：PeakWorkingSetSize
        try:
            import ctypes
            from ctypes import wintypes
            class PMC(ctypes.Structure):
                _fields_ = [('cb', wintypes.DWORD), ('PageFaultCount', wintypes.DWORD), ('PeakWorkingSetSize', ctypes.c_size_t),
                            ('WorkingSetSize', ctypes.c_size_t), ('QuotaPeakPagedPoolUsage', ctypes.c_size_t), ('QuotaPagedPoolUsage', ctypes.c_size_t),
                            ('QuotaPeakNonPagedPoolUsage', ctypes.c_size_t), ('QuotaNonPagedPoolUsage', ctypes.c_size_t),
                            ('PagefileUsage', ctypes.c_size_t), ('PeakPagefileUsage', ctypes.c_size_t)]
            k = ctypes.WinDLL('kernel32'); k.GetCurrentProcess.restype = wintypes.HANDLE                 # 不設 restype／argtypes 時 64 位元代號被截斷，回 0
            f = k.K32GetProcessMemoryInfo; f.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]; f.restype = wintypes.BOOL
            pmc = PMC(); pmc.cb = ctypes.sizeof(PMC)
            if not f(k.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb): return None
            return round(pmc.PeakWorkingSetSize / 1048576, 1)
        except Exception:
            return None
    return None


def record(proj, layer, item='', seconds=0.0, **extra):
    """附加一筆。失敗（唯讀、沒有專案）一律吞掉：量測不能害流程失敗。回寫入的 dict（沒寫＝None）。"""
    if not proj or os.environ.get('EDITDESK_PERF_OFF') == '1': return None
    rec = {'t': time.strftime('%Y-%m-%dT%H:%M:%S'), 'run': RUN, 'layer': layer, 'item': item or '', 's': round(float(seconds), 3)}
    if TAG: rec['tag'] = TAG
    if 'rss_mb' not in extra: extra['rss_mb'] = rss_mb()
    for k, v in extra.items():
        if v is not None: rec[k] = v
    line = json.dumps(rec, ensure_ascii=False) + '\n'
    try:
        p = log_path(proj); os.makedirs(os.path.dirname(p), exist_ok=True)
        with _LOCK:
            with open(p, 'a', encoding='utf-8', newline='\n') as fh: fh.write(line)     # 單次 write＋append 模式：多程序同時寫也不會互相截斷（行小於 PIPE_BUF）
        return rec
    except OSError:
        return None


class timed:
    """with perf.timed(proj, 'l1v', rel, n_frames=8) as t: … ；t.extra['x']=… 可在區塊內補欄位。例外也記（ok=False）。"""
    def __init__(self, proj, layer, item='', **extra):
        self.proj, self.layer, self.item, self.extra = proj, layer, item, dict(extra)
        self.s = 0.0

    def __enter__(self):
        self.t0 = time.time(); return self

    def __exit__(self, et, ev, tb):
        self.s = time.time() - self.t0
        if et is not None: self.extra['ok'] = False
        record(self.proj, self.layer, self.item, self.s, **self.extra)
        return False


def wait_peak(pr):
    """等 Popen 結束，回 (結束碼, 子程序記憶體峰值 MB｜None)。POSIX 用 os.wait4 取該子程序自己的 ru_maxrss；Windows 量不到。"""
    if os.name == 'nt' or not hasattr(os, 'wait4'):
        return pr.wait(), None
    try:
        _pid, status, ru = os.wait4(pr.pid, 0)
    except ChildProcessError:                                                 # 已被別處收走
        return pr.wait(), None
    rc = os.waitstatus_to_exitcode(status)
    pr.returncode = rc                                                        # 讓 Popen 知道已結束（不再 wait、不噴 ResourceWarning）
    return rc, _mb(ru.ru_maxrss)


def run(cmd, on_chunk=None, chunk=1 << 20, timeout=None, **kw):
    """跑子程序、收 stdout（stderr 丟掉；要看就自己加 -v error 並用 kw 蓋）。回 (結束碼, stdout bytes｜b''（有 on_chunk 時不累積）, 子程序峰值 MB｜None)。
    on_chunk(bytes)＝串流處理（聲音這種大輸出不全部放進記憶體）。timeout 到了就 kill（rc＝-9）。"""
    kw.setdefault('stdout', subprocess.PIPE); kw.setdefault('stderr', subprocess.DEVNULL); kw.setdefault('stdin', subprocess.DEVNULL)
    pr = subprocess.Popen(cmd, **kw)
    timer = None
    if timeout:
        timer = threading.Timer(timeout, lambda: pr.kill()); timer.daemon = True; timer.start()
    out = []
    try:
        while True:
            b = pr.stdout.read(chunk)
            if not b: break
            if on_chunk: on_chunk(b)
            else: out.append(b)
    finally:
        if timer: timer.cancel()
        try: pr.stdout.close()
        except Exception: pass
    rc, peak = wait_peak(pr)
    return rc, b''.join(out), peak


def read(proj):
    """讀 perf.jsonl → [dict]（壞行略過）。"""
    out = []
    try:
        with open(log_path(proj), encoding='utf-8') as fh:
            for ln in fh:
                try: out.append(json.loads(ln))
                except ValueError: pass
    except OSError:
        pass
    return out


# ---- 語音辨識速度紀錄（asrst）：這台電腦實際跑過多快，預估用。放 App 資料夾（模型資料夾旁），所有專案共用。 ----
def speed_file():
    import model_dl
    return os.path.join(model_dl.models_root(), 'asr_speed.json')


def speed_load():
    try:
        with open(speed_file(), encoding='utf-8') as f: j = json.load(f)
        if isinstance(j, dict): return j
    except Exception: pass
    return {}


def speed_add(run=None, last=''):
    """run＝{device, gpu, model, audio_s, work_s（不含下載／載入）,…}（None＝只記最後一行總結）；最多留 40 筆。失敗不影響流程。"""
    try:
        j = speed_load()
        if run: j['runs'] = (list(j.get('runs') or []) + [dict(run, t=round(time.time()))])[-40:]
        if last: j['last'] = last
        f = speed_file(); os.makedirs(os.path.dirname(f), exist_ok=True)
        with open(f + '.tmp', 'w', encoding='utf-8') as h: json.dump(j, h, ensure_ascii=False)
        os.replace(f + '.tmp', f)
    except Exception: pass


# ---- 同時在跑的重活（asrst）：逐字稿慢時看得出是誰在搶 CPU／顯示卡。只看行程清單，不動任何排程。 ----
BUSY_CODES = ('vlm_gpu', 'vlm', 'proxy', 'cam', 'faces', 'export', 'asr', 'flow', 'ffmpeg', 'other')


def _procs():
    """[(pid, ppid, 命令列)]；讀不到回 []。"""
    try:
        if os.name == 'nt':
            ps = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-CimInstance Win32_Process | ForEach-Object { '{0}|{1}|{2} {3}' -f $_.ProcessId,$_.ParentProcessId,$_.Name,$_.CommandLine }"
            r = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', ps], capture_output=True, timeout=20, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            rows = [x.split('|', 2) for x in r.stdout.decode('utf-8', 'replace').splitlines()]
        else:
            r = subprocess.run(['ps', '-axo', 'pid=,ppid=,command='], capture_output=True, timeout=10)
            rows = [x.split(None, 2) for x in r.stdout.decode('utf-8', 'replace').splitlines()]
        return [(int(a[0]), int(a[1]), a[2]) for a in rows if len(a) == 3 and a[0].strip().isdigit() and a[1].strip().isdigit()]
    except Exception: return []


def busy_jobs(proj='', procs=None, me=None):
    """除了自己（含自己開的子行程、叫起自己的上層）以外，同時在跑的重活代碼（照 BUSY_CODES 順序）。
    vlm_gpu＝看圖模型 llama-server 開著且放在顯示卡（-ngl 不是 0）；other＝其中有別的專案的工作。"""
    procs = _procs() if procs is None else procs
    me = os.getpid() if me is None else me
    up = {p: pp for p, pp, _c in procs}
    mine, p = set(), me
    while p and p not in mine: mine.add(p); p = up.get(p)
    def child(p):
        seen = set()
        while p and p not in seen:
            if p == me: return True
            seen.add(p); p = up.get(p)
        return False
    norm = lambda s: str(s).replace('\\', '/').lower()
    pj, got = norm(proj).rstrip('/'), set()
    for pid, _pp, cmd in procs:
        if pid in mine or child(pid): continue
        c = norm(cmd); name = c.split(' -', 1)[0]
        if 'llama-server' in name:
            m = re.search(r'(?:-ngl|--n-gpu-layers|--gpu-layers)\s+(\S+)', c)
            code = 'vlm' if m and m.group(1) == '0' else 'vlm_gpu'
        elif 'make_proxies' in c or ('ffmpeg' in name and ('prox' in c or '代理' in c)): code = 'proxy'
        elif re.search(r'(speaker_switch|cam_assign|cam_thumbs)(\.py| )', c): code = 'cam'
        elif re.search(r'(face_detect|mp_face)', c): code = 'faces'
        elif re.search(r'(export_mp4|reel_render)\.py', c): code = 'export'
        elif re.search(r'(talk_transcribe\w*|reel_asr)\.py', c): code = 'asr'
        elif 'run_pipeline.py' in c: code = 'flow'
        elif 'ffmpeg' in name: code = 'ffmpeg'
        else: continue
        got.add(code)
        if pj and '--project' in c and pj not in c: got.add('other')
    return [k for k in BUSY_CODES if k in got]


class BusyWatch:
    """背景每 60 秒看一次（Windows 每次要開一個 PowerShell；只用來說明為什麼慢，不用更密）；now＝目前、seen＝期間出現過的。"""
    def __init__(self, proj, every=60.0, on_change=None):
        self.proj, self.every, self.on_change = proj, every, on_change
        self.now, self.seen, self._stop = [], set(), threading.Event()
        self.t = threading.Thread(target=self._run, daemon=True); self.t.start()

    def _run(self):
        while True:
            try:
                n = busy_jobs(self.proj); self.seen.update(n)
                if n != self.now:
                    self.now = n
                    if self.on_change: self.on_change(n)
            except Exception: pass
            if self._stop.wait(self.every): return

    def stop(self):
        """停掉並回期間出現過的代碼（照 BUSY_CODES 順序）。"""
        self._stop.set(); self.t.join(3)                               # recheck：正好在查行程清單（Windows 的 PowerShell 慢的時候要十幾秒）就不等它了——以前逐字稿做完還要多等最多 25 秒
        return [k for k in BUSY_CODES if k in self.seen]
