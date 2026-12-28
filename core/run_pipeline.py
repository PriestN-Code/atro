"""一鍵跑完：依專案設定的流程定義（logic_template.json 的 flows）把各步驟腳本依序跑完，遇到「需要你看」的檢查點就停。
python -I core/run_pipeline.py --project <專案資料夾>                 從頭（或從上次停的地方）跑
python -I core/run_pipeline.py --project <專案> --continue            檢查點看完了，繼續往下
python -I core/run_pipeline.py --project <專案> --from <步驟id>        從某一步重跑到底（之後的步驟會重做）
python -I core/run_pipeline.py --project <專案> --only <步驟id>        只跑一步
python -I core/run_pipeline.py --project <專案> --group <群組id>       跑一組步驟（flows 的 groups，例 analyze／video／trim；照流程順序，失敗或等待就停）
python -I core/run_pipeline.py --project <專案> --queue <項目,項目…>   排隊執行勾選的項目（flows 的 queue：align／transcript／camswitch／trim_words／trim_gaps／apply／captions／project／mp4）：併成一份步驟清單照流程順序跑一次、輸出排最後；已完成的略過，失敗就停
python -I core/run_pipeline.py --project <專案> --list                 列出步驟與狀態
python -I core/run_pipeline.py --project <專案> --reset                清掉狀態從頭來
python -I core/run_pipeline.py --request <請求.json>                   由本機服務／App 呼叫（{project, action: start|continue|from|only|group|queue|sync_fix, step}；group 時 step＝群組 id；queue 時 items＝[項目 id]）
    action=sync_fix：{project, action:'sync_fix', fixes:{鍵:{mode:'tc'|'offset'|'ignore'|'accept', offset_s}}}——使用者對「未確認對齊」（podcast.sync_unsure）的決定，可以只給其中幾項：
        寫進 podcast.sync_fix，然後重跑影音對齊與後面已經跑過的步驟（不含逐字稿；舊版停在對時失敗的專案＝照原本的範圍繼續）
規則：
  - 流程依專案的剪輯目標（mode）挑 talk 或 reel；選用模組被關掉（logic.json features）的步驟跳過
  - kind=setting／manual／gap 的步驟不執行、只標示（由 Claude 用 MCP 或人手做），不會擋住後面；kind=button（輸出 MP4）只在 --only 時執行
  - 檢查點預設不停（2026-11-01 作者：自動跑到產出輸出檔），步驟備註會寫「檢查點已自動通過，看：檔案」；加 --review（請求 JSON review:true）才會停下等複核，--continue 再往下
  - 影音對齊對不上不停（77-甲）：待確認的項目掛在步驟紀錄 rec.sync_unsure（＝podcast.sync_unsure）。主混音沒對上時不自動開始逐字稿（與要靠它的步驟），標 pending 並寫原因；使用者單獨按逐字稿照跑
  - 每步輸出寫到 <專案>/run_logs/<步驟>.log；總狀態 <專案>/run_state.json（網頁與 Claude 都讀這個）
  - {py}＝目前的 python、{whisper}＝tools.json 的 whisper.python、{project}＝專案資料夾（正斜線）"""
import json, os, re, sys, subprocess, time, datetime as dt, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common, perf, alg_prepare

sys.stdout.reconfigure(encoding='utf-8')
HERE = os.path.dirname(os.path.abspath(__file__)); ZONE = os.path.dirname(HERE)
ARGV = sys.argv[1:]
REVIEW = '--review' in sys.argv                                              # 加了才會在檢查點停下等複核；預設一路跑到輸出檔


def arg(name, default=None, flag=False):
    if name not in ARGV: return default
    i = ARGV.index(name)
    return True if flag else ARGV[i + 1]


# ---- 請求檔（本機服務／App）→ 轉成一般參數 ----
SYNC_FIX = None                                                               # stop91：請求檔 action=sync_fix 的 fixes（{鍵:{mode, offset_s}}）
REQ_LIMIT = None                                                              # 請求檔的 limit（秒）：只傳給 proxies 步驟（make_proxies --limit，測試只做前幾秒）
if '--request' in ARGV:
    req = json.load(open(arg('--request'), encoding='utf-8'))
    ARGV = ['--project', req['project']]
    a = req.get('action', 'start')
    if a == 'continue': ARGV.append('--continue')
    if req.get('review'): ARGV.append('--review')
    if a in ('from', 'only', 'group') and req.get('step'): ARGV += ['--' + a, req['step']]
    if req.get('wait_dn'): ARGV.append('--wait-dn')                            # N3：輸出前等降噪做完
    if a == 'queue': ARGV += ['--queue', ','.join(str(x) for x in (req.get('items') or []))]   # 排隊執行勾選的項目（2026-12-04）
    if a == 'auto_stale': ARGV.append('--auto-stale')                         # 2026-11-21 作者：設定改了自動在背景重算（只重跑受影響且已跑過的步驟；沒按過的剪除不跑）
    if a == 'sync_fix':                                                       # 決定後照原本的範圍繼續（停住時記在 run_state.need_ctx：單步／群組／全部）
        SYNC_FIX = req.get('fixes') or {}
        try: _ctx = common.load_json(os.path.join(req['project'], 'run_state.json')).get('need_ctx') or {}
        except Exception: _ctx = {}
        if _ctx.get('only'): ARGV += ['--only', _ctx['only']]
        elif _ctx.get('group'): ARGV += ['--group', _ctx['group']]
        elif _ctx.get('queue'): ARGV += ['--queue', ','.join(_ctx['queue'])]
        elif not _ctx: ARGV.append('--auto-stale')                             # 流程沒有停過：只重算影響到的步驟
    REQ_LIMIT = req.get('limit')
    sys.argv = [sys.argv[0]] + ARGV

PROJ, _ = common.parse_project(ARGV)


def apply_sync_fix(proj, fixes):
    """使用者對對時失敗的決定 → project.json 的 podcast.sync_fix（原子寫檔）；回記下的鍵。mode 不對／偏移不是有限數字／accept 但清單裡沒有這項（或檔案讀不了、沒有位置）的略過。"""
    pj = os.path.join(proj, 'project.json'); P = common.load_json(pj); got = {}; un = common.get_path(P, 'podcast.sync_unsure', {}) or {}
    for k, v in (fixes or {}).items():
        if not isinstance(v, dict) or v.get('mode') not in ('tc', 'offset', 'ignore', 'accept') or not str(k).strip(): continue
        o = {'mode': v['mode'], 'at': dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
        if v['mode'] in ('offset', 'accept'):                                  # accept＝現在的位置是對的：把確認當下的偏移記下來，之後重跑照用
            try: x = float(v.get('offset_s') if v['mode'] == 'offset' else (un.get(k) or {}).get('offset_s'))
            except (TypeError, ValueError): continue
            if x != x or abs(x) == float('inf'): continue
            o['offset_s'] = round(x, 4)
        got[str(k)] = o
    if got: P.setdefault('podcast', {}).setdefault('sync_fix', {}).update(got); common.save_json(pj, P, ensure_ascii=False, indent=1)
    return got


if SYNC_FIX is not None:
    _got = apply_sync_fix(PROJ, SYNC_FIX)
    if _got and '--auto-stale' in ARGV:                                       # 從影音對齊重算
        _lp = os.path.join(PROJ, 'logic.json'); _lg = common.load_logic(PROJ) if os.path.exists(_lp) else {}
        if _lg.get('stale_from') not in ('rescan', 'setup'): _lg['stale_from'] = 'sync'; common.save_json(_lp, _lg, ensure_ascii=False, indent=1)
    print(common.msg('ex.113') % common.msg('ex.017').join(common.msg('ex.114') % (k, v['mode'], (common.msg('ex.115') % v['offset_s']) if 'offset_s' in v else '') for k, v in _got.items()) if _got else common.msg('ex.116'), flush=True)
try: spec = common.load_spec(PROJ)
except common.BadJsonError as _e: sys.exit(str(_e))                           # project.json 壞了又沒有備份可換：一句白話（帶檔名）結束，不丟整串追蹤
logic = common.load_logic(PROJ)
_tx = lambda n: os.path.exists(os.path.join(PROJ, 'talk', n))
OLD_TX = logic.get('stale_from') == 'transcript' and _tx('transcript_mix.json') and not _tx('asr_sig.json')      # upchk：-76 的逐字稿沒有簽章，逐字稿那邊比不出設定改過（會把新設定記成舊逐字稿的簽章、不重聽）→ 改過逐字稿設定的要重聽
tools = common.load_tools()
T = common.load_json(os.path.join(HERE, 'logic_template.json'))
MODE = common.mode(spec)
FLOW = T['flows'][MODE]
MODS = {m['id']: m for m in T['modules']}
STATE_P = os.path.join(PROJ, 'run_state.json'); LOGD = os.path.join(PROJ, 'run_logs')
try: os.makedirs(LOGD, exist_ok=True)
except OSError: pass                                                    # 專案資料夾寫不進去（唯讀的外接碟／網路磁碟、磁碟滿）：--list 照樣要看得到；要跑步驟時開不了紀錄檔＝那一步標失敗、備註寫原因（run_step 外層）
PY = sys.executable
WH = (tools.get('whisper') or {}).get('python') or PY
if WH.startswith('（'): WH = PY                                      # Mac 預留佔位：退回目前 python
SUB = {'{py}': PY, '{whisper}': WH, '{project}': PROJ.replace('\\', '/')}


def now(): return dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def pid_alive(pid, since=None):
    """since＝這個行程編號是什麼時候記下的（有給才看）：比這次開機還早＝一定不在了；現在這個編號是那之後才啟動的＝別的程式（編號被重用），也算不在。
    斷電／強制重開機／分析被強制結束之後，同一個編號可能已經是別的程式，只看「編號還在」會永遠以為分析還在跑。"""
    if common.before_boot(since): return False
    if os.name == 'nt':                                                       # Windows 的 os.kill(pid, 0) 會送 Ctrl+C，不能拿來探測
        try:                                                                  # 輸出讀 bytes、不解碼（同 pick_server._pid_alive）：tasklist 印的是系統碼頁（中文 Windows＝cp950），
            out = subprocess.run(['tasklist', '/FI', 'PID eq %d' % int(pid), '/FO', 'CSV', '/NH'], capture_output=True).stdout   # 以前 text=True 在 UTF-8 模式下解不開＝這裡一律回「不在」
            ok = ('"%d"' % int(pid)).encode('ascii') in (out or b'')          # （同一個專案同時跑兩個流程的防護、「還在執行」的判斷在中文 Windows 全部失效）。CSV 的 PID 欄固定是 "1234"
        except Exception: return False
        if not ok: return False
    else:
        try: os.kill(int(pid), 0)
        except Exception: return False
    return not common.pid_reused(pid, since)


def proc_born(pid):
    """這個 PID 的行程是什麼時候開始的（epoch 秒）；行程不在了、查不到＝None；在、但不是我們開得了的行程（Windows 拒絕存取）＝inf。
    flow77：PID 會被別的程式重用（Windows 很快、重開機後更常見）——鎖檔與步驟紀錄另外記開始時間，對不上＝不是原來那個行程（見 pid_ours）。"""
    try:
        pid = int(pid)
        if os.name == 'nt':
            import ctypes
            from ctypes import wintypes
            k = ctypes.WinDLL('kernel32', use_last_error=True)
            k.OpenProcess.restype = wintypes.HANDLE; k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
            k.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(wintypes.FILETIME),) * 4
            k.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)); k.CloseHandle.argtypes = (wintypes.HANDLE,)
            h = k.OpenProcess(0x1000, False, pid)                              # PROCESS_QUERY_LIMITED_INFORMATION
            if not h: return float('inf') if ctypes.get_last_error() == 5 else None
            try:
                code = wintypes.DWORD(); ft = [wintypes.FILETIME() for _ in range(4)]
                if k.GetExitCodeProcess(h, ctypes.byref(code)) and code.value != 259: return None    # 已經結束（控制代碼還被別人開著）
                if not k.GetProcessTimes(h, *[ctypes.byref(x) for x in ft]): return None
                return ((ft[0].dwHighDateTime << 32) | ft[0].dwLowDateTime) / 1e7 - 11644473600
            finally: k.CloseHandle(h)
        if os.uname().sysname == 'Darwin':                                     # libproc 直接問（不另開行程）：proc_bsdinfo 共 136 位元組，開始時間在最後兩個 uint64（秒、微秒）
            import ctypes, struct
            buf = ctypes.create_string_buffer(136)
            if ctypes.CDLL('/usr/lib/libproc.dylib').proc_pidinfo(pid, 3, ctypes.c_uint64(0), buf, 136) != 136: return None
            sec, usec = struct.unpack_from('QQ', buf.raw, 120); return sec + usec / 1e6
        out = subprocess.run(['ps', '-o', 'lstart=', '-p', str(pid)], capture_output=True, text=True, timeout=5, env=dict(os.environ, LC_ALL='C', LANG='C')).stdout.strip()
        return time.mktime(time.strptime(out, '%a %b %d %H:%M:%S %Y')) if out else None
    except Exception: return None


def pid_ours(pid, born=None, before=None):
    """PID 還活著，而且就是當初記下的那個行程。born＝當時記的開始時間（差超過 3 秒＝PID 被別的程式重用）；
    舊紀錄沒有 born 時給 before（這個時間之後才開始的行程不可能是它）。查不到開始時間＝照舊只看活著（不誤判成已結束）。"""
    try: int(pid)
    except (TypeError, ValueError): return False
    b = proc_born(pid)
    if b is None: return pid_alive(pid)                                       # 不在了（兩邊都說沒有）；或開始時間查不出來＝照舊只看活著
    if born is not None: return abs(b - float(born)) < 3
    if before is not None: return b <= float(before) + 3
    return True


def lock_alive(old):
    """run.lock 記的那個 run_pipeline 還在跑嗎（自己不算；PID 被別的程式重用不算）。"""
    try:
        if not old or not old.get('pid') or int(old['pid']) == os.getpid(): return False
        before = None
        if old.get('born') is None:                                            # flow77 以前的鎖檔：只有 started（秒）
            try: before = time.mktime(time.strptime(str(old.get('started')), '%Y-%m-%d %H:%M:%S')) + 1
            except ValueError: pass
        return pid_ours(old['pid'], born=old.get('born'), before=before)
    except Exception: return False


def read_lock():
    try: return common.load_json(os.path.join(PROJ, 'run.lock')) or {}
    except Exception: return {}


def born_of(pid):
    """要寫進鎖檔／狀態檔的開始時間：查不到＝None（不寫 inf——JSON 沒有 Infinity，外殼會整份讀不出來）。"""
    b = proc_born(pid)
    return round(b, 3) if b is not None and b != float('inf') else None


CANCELLED_NOTE = '已取消，等重新計算'                                          # 步驟上次被中斷（行程已不在）：算「跑過、要重算」，不算做完
ME_BORN = born_of(os.getpid())


def fresh_state(): return {'mode': MODE, 'flow': FLOW['name'], 'steps': {}, 'waiting': None, 'started': now()}


def load_state():
    if not os.path.exists(STATE_P): return fresh_state()
    s = None
    for i in range(3):
        try:
            s = common.load_json(STATE_P)
            if not isinstance(s, dict): raise ValueError('不是物件')
            break
        except OSError:                                                       # 被別的程式暫時鎖住：等一下再讀；真的讀不到才往外丟
            if i == 2: raise
            time.sleep(0.2)
        except ValueError:                                                    # flow77：內容壞了（寫到一半斷電、被改壞）——以前每一次執行都死在這裡，所有按鈕都沒反應。另存一份、狀態從頭記
            bad = os.path.join(PROJ, 'run_state.bad.json')
            try: os.replace(STATE_P, bad)
            except OSError: pass
            print(common.msg('ex.stateBad') % os.path.basename(bad), file=sys.stderr, flush=True)
            return fresh_state()
    if s.get('mode') != MODE: return fresh_state()
    s['steps'] = {k: v for k, v in s['steps'].items() if isinstance(v, dict)} if isinstance(s.get('steps'), dict) else {}
    if not lock_alive(read_lock()):                                           # 沒有別的 run_pipeline 在跑：還寫著 running 的步驟都是上次被中斷的（取消的自動重算、App 被關掉、當機）
        for r in s['steps'].values():                                         # → 標回 done＋附註，等重跑（不留「執行中」假象）。還沒記到 PID 就被停掉的、PID 已被別的程式重用的也算
            if r.get('state') == 'running' and not (r.get('pid') and pid_ours(r['pid'], born=r.get('pid_born')) and (r.get('pid_born') or pid_alive(r['pid'], r.get('started_at') or r.get('started')))): r.update(state='done', note=CANCELLED_NOTE)
    return s


SAVE_FAIL = {'n': 0}
def save_state(s):
    """存 run_state.json。存不進去（磁碟滿、檔被防毒或同步程式鎖住超過幾秒）不讓整個流程死掉：步驟照跑，這次的進度下次存檔再補；第一次失敗印一行說明。"""
    s['updated'] = now()
    try: common.save_json(STATE_P, s, ensure_ascii=False, indent=1); SAVE_FAIL['n'] = 0
    except OSError as e:
        SAVE_FAIL['n'] += 1
        if SAVE_FAIL['n'] == 1: print(common.msg('ex.246') % common.os_why(e), file=sys.stderr, flush=True)


def extend_pending(front=True):
    """ivp4：接了新段落，逐字稿要補聽寫。只有開始時間往前移（{"front": true}，talk_transcribe_mix）＝前面一段要補聽；front=False＝這種不算"""
    p = os.path.join(PROJ, 'talk', 'transcript_extend.json')
    if front or not os.path.exists(p): return os.path.exists(p)
    try: j = common.load_json(p)
    except Exception: return True
    return not (isinstance(j, dict) and j.get('front') and not j.get('full') and not j.get('from_s'))


def extend_full():
    """記號是「整支重聽」：使用者單獨按逐字稿＝答應了，要帶 --force（不帶的話改過字的又會再問一次，永遠按不下去；77fix5）"""
    try: j = common.load_json(os.path.join(PROJ, 'talk', 'transcript_extend.json'))
    except Exception: return False
    return isinstance(j, dict) and bool(j.get('full'))


def tx_half_written(p):
    '''講話者的逐字稿寫到一半（聽寫最後存檔時被停止／當機；那幾個檔不是原子寫）：0 位元組，或檔尾不是完整的 JSON 清單。
    只看檔尾幾個位元組、不整份解析（--list 也會問，逐字稿可能好幾 MB）。聽寫寫的檔有縮排，完整的檔最後一行就是「]」；縮排裡的「]」前面是空白＝寫到一半。'''
    try:
        n = os.path.getsize(p)
        if not n: return True
        with open(p, 'rb') as f: f.seek(max(0, n - 16)); t = f.read().rstrip()
        return not t.endswith(b']') or t[-2:-1] in (b' ', b'\t')
    except OSError: return False


def speakers_unassigned():
    '''winfix71：已有 transcript_mix.json，但有收音的講話者還沒有自己的逐字稿（沒指定講話者時跑過、之後才改好素材對應）→ 逐字稿步驟不能被「已完成」略過，要只重新分字（--reassign，不重跑辨識）
    -77 再檢查：講話者的逐字稿在、但寫到一半（讀不了）也算——不然字幕／移除贅字說「重跑逐字稿」，逐字稿卻因為「已完成」被略過，只剩整支重聽一條路。'''
    T = os.path.join(PROJ, 'talk')
    if not os.path.exists(os.path.join(T, 'transcript_mix.json')): return False
    if tx_half_written(os.path.join(T, 'transcript_mix.json')): return True   # int77c：總逐字稿壞了、備份又是時間平移之前的（autosave.js heal 留給逐字稿步驟換算）
    try: sp = common.get_path(common.load_spec(PROJ), 'podcast.speakers', [])
    except Exception: return False
    def back(x):
        """recheck：上次分字時這條分軌讀不到（talk_transcribe_mix 留的 lv_<名>.json.bad 記著當時的檔案簽章），現在檔案換過／回來了＝重新分字"""
        try:
            with open(os.path.join(T, 'lv_%s.json.bad' % x['name']), encoding='utf-8') as f: old = f.read().strip()
        except OSError: return False
        return common.file_sig(str(common.get_path(x, 'audio.file') or '')) not in ('', old)
    return any(common.get_path(x, 'audio.file') and (not os.path.exists(os.path.join(T, 'transcript_%s.json' % x['name'])) or tx_half_written(os.path.join(T, 'transcript_%s.json' % x['name'])) or back(x)) for x in sp)


def with_reassign(todo, st):
    '''-77 spkfix：換了分軌、講者逐字稿退役 → 沒含逐字稿的群組（套用人物對應後的「對齊＋切機位」、移除贅字…）也插進去重新分字（不重聽）'''
    ids = [s['id'] for s in FLOW['steps']]
    if not todo or 'transcript' not in ids or any(s['id'] == 'transcript' for s in todo): return todo
    if st['steps'].get('transcript', {}).get('state') != 'done' or extend_pending(front=False) or not speakers_unassigned(): return todo
    k = ids.index('transcript'); i = next((n for n, s in enumerate(todo) if s['id'] in ids[k + 1:]), len(todo))
    if i == len(todo) and not arg('--group'): return todo                 # 單步／排隊：這次沒有排在逐字稿後面的步驟（只做對齊、只輸出）＝不用插
    return todo[:i] + [dict(FLOW['steps'][k], run=FLOW['steps'][k]['run'] + ['--reassign'])] + todo[i:]    # 只重新分字：前面有一段要補聽的，留給逐字稿自己跑的時候


def transcript_retired():
    '''colfix：換音檔時 cam_assign 把逐字稿改名 .old → 步驟還顯示完成、檔卻不在（字幕等後面的步驟會失敗）；自動重算要把逐字稿算進去'''
    p = os.path.join(PROJ, 'talk', 'transcript_mix.json')
    return os.path.exists(p + '.old') and not os.path.exists(p)


def clear_stale():
    """清掉「設定改過」標記。flow77：重讀磁碟上的 logic.json 再清——排隊跑到最後才清時，手上那份是開跑時讀的，整份寫回去會把使用者中途改的設定蓋掉。"""
    logic.pop('stale_from', None)
    lp = os.path.join(PROJ, 'logic.json')
    try: lg = common.load_json(lp) if os.path.exists(lp) else None
    except Exception: lg = None
    if isinstance(lg, dict) and 'stale_from' in lg:
        lg.pop('stale_from'); common.save_json(lp, lg, ensure_ascii=False, indent=1)


STEP_SIG = {}                                                                 # 步驟 id → 這次開跑前的 stale_sig()


def stale_sig():
    """「設定改過」的指紋：logic.json 的 stale_from／params／features＋使用者對對齊的決定（project.json podcast.sync_fix）。
    flow77：每一步開跑前記一次；跑完要清（或往後移）標記時比對——那一步開跑之後又變了＝使用者在執行中又改了設定、回答了對齊確認，這次的結果沒用到，
    標記要留著讓背景重算。步驟自己重寫 logic.json（對齊起點改了、記 fps、synced 時間）不算。"""
    try: lg = common.load_json(os.path.join(PROJ, 'logic.json'))
    except Exception: lg = {}
    try: fx = common.get_path(common.load_json(os.path.join(PROJ, 'project.json')), 'podcast.sync_fix')
    except Exception: fx = None
    lg = lg if isinstance(lg, dict) else {}
    return json.dumps([lg.get('stale_from'), lg.get('params'), lg.get('features'), fx], sort_keys=True, ensure_ascii=False, default=str)


def enabled(step):
    """選用模組（這次要用）被關掉 → 整步跳過。以步驟的第一個模組為準。"""
    if not step['modules']: return True
    m = MODS.get(step['modules'][0], {})
    if not m.get('optional'): return True
    return bool(logic.get('features', {}).get(m['id'], m.get('default_on', True)))


def vlm_up():
    url = (tools.get('vlm') or {}).get('url', '')
    try:
        urllib.request.urlopen(url.rsplit('/v1/', 1)[0] + '/health', timeout=2); return True
    except Exception:
        return False


VLM_OWN = {'proc': None, 'pid': None}                                         # 這次 run 自己開的 VLM 伺服器（使用者自己開的不記、不關）
VLM_WAIT_S = 120                                                              # 啟動後等 /health 的上限（模型載入約十幾秒到一分多鐘）


def vlm_pids_alive(pid):
    try: return bool(pid) and pid_alive(pid)
    except Exception: return False


def vlm_kill(pid):
    """關掉整組（sh／cmd 底下的 llama-server 一起收）。"""
    if not pid: return
    try:
        if os.name == 'nt': subprocess.run(['taskkill', '/F', '/T', '/PID', str(int(pid))], capture_output=True)
        else:
            import signal
            try: os.killpg(int(pid), signal.SIGTERM)
            except ProcessLookupError: return
            for _ in range(30):                                                # 最多等 3 秒讓它釋放記憶體，還在就強制收
                if not pid_alive(pid): return
                time.sleep(0.1)
            try: os.killpg(int(pid), signal.SIGKILL)
            except ProcessLookupError: pass
    except Exception: pass


def vlm_release(st=None):
    """這次 run 自己開的才關；使用者自己開的、沒開過的什麼都不做。"""
    pid = VLM_OWN.get('pid')
    if not pid: return False
    proc = VLM_OWN.get('proc'); VLM_OWN.update(proc=None, pid=None)
    vlm_kill(pid)
    if proc is not None:
        try: proc.wait(timeout=5)
        except Exception: pass
    if st is not None:
        st.pop('vlm', None)
        try: save_state(st)
        except Exception: pass
    print(common.msg('ex.117'), flush=True)
    return True


def vlm_cmd_files(cmd):
    """從 start_cmd 找出會用到的檔案（執行檔、-m／--mmproj 模型）：不存在就能在啟動前白話告訴使用者。"""
    import shlex
    try: parts = shlex.split(cmd, posix=(os.name != 'nt'))
    except ValueError: return []
    parts = [x[1:-1] if len(x) > 1 and x[0] == x[-1] == '"' else x for x in parts]      # Windows 非 posix 模式會留著引號（路徑有空白時 start_cmd 會加雙引號）：去掉才查得到檔
    if '&&' in parts: parts = parts[parts.index('&&') + 1:]                  # 「cd … && llama-server …」只看後半
    out = []
    if parts: out.append(('執行檔', parts[0]))
    for i, x in enumerate(parts[:-1]):
        if x in ('-m', '--model', '--mmproj'): out.append(('模型檔', parts[i + 1]))
    return out


def vlm_ensure(step, st, rec):
    """needs_vlm 的步驟開跑前：伺服器沒開且 tools 有 vlm.start_cmd → 背景啟動、等 /health；回 (ok, 原因)。
    ok=True 且 VLM_OWN['pid'] 有值＝這次是我們開的（跑完要關）。沒有 start_cmd＝回 (False, None)，維持原本「請使用者先啟動」。
    C4-9：失敗原因代碼放在 vlm_ensure.code（no_cmd／exe_missing／model_missing／mem／start_fail／timeout），給簡化挑選退路用。"""
    vlm_ensure.code = ''
    if vlm_up(): return True, ''
    cmd = ((tools.get('vlm') or {}).get('start_cmd') or '').strip()
    if not cmd: vlm_ensure.code = 'no_cmd'; return False, None
    for kind, f in vlm_cmd_files(cmd):                                     # 先查檔案在不在（只查看起來是路徑的）
        f = os.path.expanduser(f)
        if os.sep in f or '/' in f:
            if not os.path.exists(f): vlm_ensure.code = 'exe_missing' if kind == '執行檔' else 'model_missing'; return False, 'AI 看圖%s不在：%s。請先安裝或下載，到「環境檢查」看缺什麼。' % ('程式' if kind == '執行檔' else '模型', f)
    try:
        import model_dl
        g = model_dl.gate_for_cmd(cmd)                                      # C4-4 記憶體閘門（可用＝vm_stat 與 memory_pressure 取大、需要量用實測）：只有「嚴重不足」才擋；偏緊只提醒、照開（EDITDESK_VLM_NOGATE=1 略過）
    except Exception: g = {'ok': True}
    try: mw = __import__('model_dl').memwd_level()                          # 記憶體 Watchdog（App 主程序 memwd.js）同一套判斷：危急＝不再開新的重工作；警告＝提醒
    except Exception: mw = 0
    if mw >= 3: vlm_ensure.code = 'mem'; return False, '記憶體危急（系統可用記憶體快用完了），不開 AI 看圖模型。先關掉其他大型 App，或改用簡化挑選（不用看圖模型）。'
    if mw == 2 and g.get('level') != 'warn': print('提醒：系統記憶體吃緊（記憶體監看判斷為警告級），仍嘗試開啟 AI 看圖模型；若變慢可先關掉其他程式。', flush=True)
    if g.get('level') == 'warn': print('提醒：記憶體偏緊（AI 看圖約需 %.1f GB、目前可用約 %.1f GB），仍嘗試開啟；若變慢可先關掉其他程式。' % (g['need_gb'], g['avail_gb']), flush=True)
    if not g['ok']: vlm_ensure.code = 'mem'; return False, '記憶體嚴重不足，不開 AI 看圖模型（需要約 %.1f GB、目前可用約 %.1f GB）。先關掉其他程式，或改用簡化挑選（不用看圖模型）。' % (g['need_gb'], g['avail_gb'])
    lp = os.path.join(LOGD, 'vlm_server.log')
    rec.update(state='running', phase='vlm_start', started=now(), started_at=round(time.time(), 1), pid=None)       # 頂列任務顯示「啟動 AI 看圖模型中…」
    save_state(st)
    print(common.msg('ex.118') % VLM_WAIT_S, flush=True)
    lg = open(lp, 'w', encoding='utf-8'); lg.write('# %s\n# %s\n\n' % (now(), cmd)); lg.flush()
    kw = dict(shell=True, stdin=subprocess.DEVNULL, stdout=lg, stderr=subprocess.STDOUT)
    if os.name == 'nt': kw['creationflags'] = 0x00000008 | 0x00000200 | 0x08000000     # DETACHED_PROCESS｜CREATE_NEW_PROCESS_GROUP｜CREATE_NO_WINDOW
    else: kw['start_new_session'] = True                                       # 自成行程群組：關閉時整組收，不連累 App
    try: pr = subprocess.Popen(cmd, **kw)
    except OSError as e: lg.close(); vlm_ensure.code = 'start_fail'; return False, '啟動 AI 看圖模型失敗：%s' % e
    VLM_OWN.update(proc=pr, pid=pr.pid); st['vlm'] = {'pid': pr.pid, 'run_pid': os.getpid(), 'at': now()}; save_state(st)
    t0 = time.time(); why = ''; alt = __import__('model_dl').fallback_cmd(cmd, os.environ.get('EDITDESK_BUNDLE_DIR')) if os.name == 'nt' else None
    while time.time() - t0 < VLM_WAIT_S:
        if vlm_up(): lg.close(); rec['vlm_seconds'] = round(time.time() - t0, 1); return True, ''
        if pr.poll() is not None and alt:                                  # C4-8：Windows Vulkan 版沒起來（驅動／顯存／DLL）→ 同一個模型改用 CPU 版再試一次（只這一次；App 本體另外記 3 天）
            lg.write(common.msg('ex.119') % (pr.returncode, alt)); lg.flush(); print(common.msg('ex.120'), flush=True)
            try: pr = subprocess.Popen(alt, **kw)
            except OSError as e: lg.close(); vlm_ensure.code = 'start_fail'; return False, '啟動 AI 看圖模型失敗：%s' % e
            VLM_OWN.update(proc=pr, pid=pr.pid); st['vlm'] = {'pid': pr.pid, 'run_pid': os.getpid(), 'at': now()}; save_state(st); alt = None; continue
        if pr.poll() is not None:
            tail = open(lp, encoding='utf-8', errors='replace').read().strip().splitlines()
            why = 'AI 看圖模型啟動後馬上結束了（%s）。詳細在 run_logs/vlm_server.log。' % ((tail[-1].strip()[:80]) if tail else '沒有訊息'); break
        time.sleep(1)
    lg.close()
    vlm_ensure.code = 'start_fail' if why else 'timeout'
    if not why: why = '等了 %d 秒 AI 看圖模型還沒準備好（可能記憶體不夠，先關掉其他大程式再試）。詳細在 run_logs/vlm_server.log。' % VLM_WAIT_S
    vlm_release(st)
    return False, why


def vlm_adopt_orphan(st):
    """上次 run 自己開的伺服器，run 被硬殺（沒機會關）而留下 → 這次若伺服器還活著、記錄的 pid 還在且舊 run 已不在，就接手（跑完照樣關）。"""
    v = st.get('vlm') or {}
    if v.get('pid') and pid_alive(v['pid'], v.get('at')) and not vlm_pids_alive(v.get('run_pid')) and v.get('run_pid') != os.getpid() and vlm_up():   # 記錄的時間有給：開機前記的、編號已經換成別的程式＝不接手（接手了跑完會把它關掉）
        VLM_OWN.update(proc=None, pid=v['pid']); print(common.msg('ex.121'), flush=True)


def retime_transcript(lg, since=None):
    """已經有逐字稿時：talk_transcribe_mix.py --retime（不載模型）。出錯只記在步驟紀錄，不影響影音對齊。"""
    s = next((x for x in FLOW['steps'] if x['id'] == 'transcript'), None)
    if not s or 'core/talk_transcribe_mix.py' not in s.get('run', []) or not os.path.exists(os.path.join(PROJ, 'talk', 'transcript_mix.json')): return
    cmd = [str(x) for x in s['run']] + ['--retime'] + (['--since', '%.1f' % since] if since else [])   # since＝對齊開始的時間：這次寫的 time_map.json 拿來交叉檢查
    cmd[1:1] = ['-X', 'utf8']
    for k, v in SUB.items(): cmd = [c.replace(k, v) for c in cmd]
    try:
        r = subprocess.run(cmd, cwd=ZONE, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=600, env=dict(os.environ, PYTHONUTF8='1'))
        out = (r.stdout or '') + ((r.stderr or '')[-800:] if r.returncode else '')
    except Exception as e: out = '逐字稿時間平移沒有跑成：%s\n' % e
    if out.strip(): lg.write(out); lg.flush()


RULES_FIRST = False                                                      # 代理檔還沒好時，切機位先用舊規則（代理檔好了再重切）。只有使用者單獨按〔自動切換機位〕（群組 camswitch／--only switch）不走這條：照他要的直接看內容


def proxies_pending():
    """多機訪談、代理檔還沒做好（之後會由 App 背景做）。"""
    pod = common.load_spec(PROJ).get('podcast') or {}
    n = len(common.cam_groups(pod)) + bool((pod.get('wide') or {}).get('camera'))
    return common.proxy_need(sys.platform, 'talk', n)[0] and n >= 2 and not os.path.exists(os.path.join(PROJ, 'proxy', 'proxies.json'))


def hand_picked_cams():
    """使用者手動改過機位（按數字鍵換機位、拖過切換點）。"""
    ap = common.get_path(common.load_json(os.path.join(PROJ, 'project.json')), 'talk.apply', {}) or {}
    if ap.get('overrides') or ap.get('overrides_raw'): return True
    for p in (os.path.join(PROJ, 'speaker_switch', 'timeline_edits.json'), os.path.join(PROJ, 'talk', 'timeline_edits_manual.json')):
        if os.path.exists(p) and any(h.get('op') == 'roll' for h in common.load_json(p) or []): return True
    return False


def recut_check(st):
    """代理檔做好後 App 來問：先用舊規則切的機位，要不要用看內容的版本重切一次。回 {recut, busy, exported}。"""
    rec = st['steps'].get('switch') or {}
    if not rec.get('recut_pending') or proxies_pending(): return {'recut': False}
    if lock_alive(read_lock()): return {'recut': False, 'busy': True}
    if hand_picked_cams():
        rec.pop('recut_pending'); save_state(st); return {'recut': False}
    sw = str(rec.get('ended') or '')                                         # 切機位之後輸出過（排隊勾了輸出、或使用者自己按）＝那份是舊的切法，App 要提醒
    return {'recut': True, 'exported': any(r.get('state') == 'done' and str(r.get('ended') or '') >= sw for k, r in st['steps'].items() if k in ('project', 'mp4') and isinstance(r, dict))}


def read_retime(log, rec, st):
    """talk_transcribe_mix 的「retimed=1 cuts_unmoved=N」行 → 記下要重跑字幕、任務列要提醒幾個剪口。"""
    with open(log, encoding='utf-8', errors='replace') as f: tx = f.read()
    a = re.findall(r'^relisten_ask=(\d+) hold=(\d)', tx, re.M)                          # 77fix5：要整支重聽、但有改過的字 → 沒有動，等使用者決定（App 任務區的按鈕、流程頁）
    if a: rec['relisten_ask'] = int(a[-1][0]); rec['relisten_hold'] = a[-1][1] == '1'
    o = re.findall(r'^cuts_oldsound=(\d+)', tx, re.M)                       # 換了另一個總混音檔：之前的手動選字剪還是舊聲音的時間
    if o: rec['cuts_oldsound'] = int(o[-1])
    m = re.findall(r'^retimed=1 cuts_unmoved=(\d+)', tx, re.M)
    if not m: return
    st['captions_retime'] = True
    n = sum(map(int, m))
    if n: rec['cuts_unmoved'] = n


def retime_followups(todo, i, st):
    """逐字稿平移過：套用剪輯（做過的話）與字幕（有字幕檔的話）接在這次後面重做，排在輸出之前。
    兩件事各看各的（-77 再檢查：以前沒有字幕檔就連套用剪輯也不重做，剪口計畫已經移了、剪輯清單卻還是舊位置）。
    i＝-1：上一次平移後還沒補做就停了（中途失敗／取消），這次開跑前補排（main）。"""
    if not st.get('captions_retime'): return
    S = {s['id']: s for s in FLOW['steps']}; cap, ap = S.get('captions'), S.get('apply_cuts')
    if cap and not os.path.exists(os.path.join(PROJ, 'captions', 'captions.srt')): cap = None      # 還沒有字幕：不用重產
    if ap and st['steps'].get('apply_cuts', {}).get('state') != 'done': ap = None                  # 沒套用過剪輯：不用重套
    if not cap and not ap: st.pop('captions_retime'); return
    exp = {s['id'] for s in FLOW.get('exports', [])}
    later = todo[i + 1:]
    body = [s for s in later if s['id'] not in exp and s is not cap]
    if ap and ap not in body: body.append(ap)
    todo[i + 1:] = body + ([cap] if cap else []) + [s for s in later if s['id'] in exp]


def switch_followups(todo, i, st):
    """第一次切完機位、套用剪輯也做完：剪輯清單從 talk/ 的手動剪那份換成正式的（剪輯重算，移除贅字的刪除也是這時才套上），之前產的字幕是照舊的那份排的 → 對不上就接著重產，排在輸出之前。
    切機位做完只記 captions_check（分兩次跑、中途停了也記得），等套用剪輯做完才比；重產沿用 captions_retime，沒做完下次會補。"""
    st.pop('captions_check')
    cap = next((s for s in FLOW['steps'] if s['id'] == 'captions'), None)
    if not cap or not enabled(cap) or not os.path.exists(os.path.join(PROJ, 'captions', 'captions.srt')): return
    if not any(s['id'] == 'captions' for s in todo[i + 1:]):
        import cutmap
        try: old = cutmap.captions_old(PROJ, spec)
        except Exception as e: print('字幕檔看不懂，直接重產：%s' % e); old = True      # 字幕檔有怪值／寫到一半：比不出來就重產（整份照逐字稿重寫），不能讓流程死在這裡
        if not old: return
        k = next((n for n in range(i + 1, len(todo)) if todo[n]['id'] in {s['id'] for s in FLOW.get('exports', [])}), len(todo)); todo.insert(k, cap)
    st['captions_retime'] = True


def tx_hold(step, todo, st):
    """主混音跟各人的麥克風對不上（podcast.sync_unsure.main_audio）時，自動流程不開始逐字稿：回原因文字（這步先不做），''＝照跑。
    逐字稿跑錯很貴；對齊、切機位照跑。要靠逐字稿的步驟（字幕、移除贅字、剪點）沒有逐字稿檔就一起先不做。
    使用者自己按的不擋：單獨按這一步、只要字幕／剪除的群組、排隊時對齊早就做完了（已經看過提示才勾逐字稿）。"""
    if MODE != 'talk' or step['id'] not in ('transcript', 'captions', 'cleanup', 'cuts'): return ''
    if step['id'] != 'transcript' and (st['steps'].get('transcript') or {}).get('relisten_hold') and any(s['id'] == 'transcript' for s in todo): return common.msg('asr.ask.hold')      # 77fix5：逐字稿跟現在的聲音對不上、等使用者決定要不要重聽：不拿舊的去剪
    if arg('--only') or arg('--group') in ('sub', 'trim_words', 'trim_gaps') or (arg('--queue') is not None and not any(s['id'] == 'sync' for s in todo)): return ''
    try: u = (common.get_path(common.load_json(os.path.join(PROJ, 'project.json')), 'podcast.sync_unsure', {}) or {}).get('main_audio') or {}
    except Exception: return ''
    if u.get('level') not in common.SYNC_RED: return ''
    if step['id'] == 'transcript': return common.msg('syncq.noTx')
    return '' if os.path.exists(os.path.join(PROJ, 'talk', 'transcript_mix.json')) else common.msg('syncq.needTx')


def run_step(step, st):
    rec = st['steps'].setdefault(step['id'], {})
    kind = step.get('kind', 'run')
    if not enabled(step):
        rec.update(state='skipped', note=common.msg('ex.122'), ended=now()); return 'skipped'
    if kind == 'button' and arg('--only') != step['id'] and step['id'] not in QUEUE_EXP:                         # 按鈕型步驟（如輸出 MP4）：全部執行時不跑，按 ▶ 才跑
        if rec.get('state') != 'done': rec.update(state='manual', note=step.get('help', ''), ended=now())
        return rec.get('state', 'manual')
    if kind in ('setting', 'manual', 'gap', 'check') and not step.get('run'):
        rec.update(state=kind, note=step.get('help', ''), ended=now()); return kind
    rec.pop('simple', None)
    simple = None                                                            # C4-9：看圖模型用不了（沒下載／先不要／記憶體不夠／起不來）→ 有 fallback_args 的步驟改跑簡化挑選（MediaPipe＋規則），不卡住剪輯；結果標記『簡化挑選』
    if step.get('needs_vlm') and not vlm_up():
        ok, why = vlm_ensure(step, st, rec)
        rec.pop('phase', None)
        if (why or why is None) and step.get('fallback_args') and not os.environ.get('EDITDESK_NO_SIMPLE'):
            simple = {'reason': getattr(vlm_ensure, 'code', '') or 'unknown', 'why': why or '看圖伺服器沒有開，也沒有設定自動啟動的指令'}
            print(common.msg('ex.123') % simple['why'], flush=True)
        elif why:                                                            # 自己啟動失敗（模型檔不在、逾時…）：停下，白話說原因
            rec.update(state='failed', note=why, ended=now()); return 'failed'
    if step.get('needs_vlm') and not vlm_up() and not simple:
        rec.update(state='waiting', note=common.msg('ex.124'), ended=now())
        st['waiting'] = {'step': step['id'], 'title': '請先啟動 VLM 伺服器', 'files': [], 'text': 'tools.json 的 vlm.start_cmd：\n' + str((tools.get('vlm') or {}).get('start_cmd', ''))}
        return 'waiting'
    cmd = [str(x) for x in step['run']]
    if simple: cmd = cmd + [str(x) for x in step['fallback_args']]
    if cmd[0] in ('{py}', '{whisper}') and '-X' not in cmd: cmd[1:1] = ['-X', 'utf8']    # -I 會讓 PYTHONUTF8／PYTHONIOENCODING 失效 → Windows 的錯誤訊息變 cp950 亂碼（2026-11-15 #24）；-X utf8 是命令列旗標，-I 擋不掉
    for k, v in SUB.items(): cmd = [c.replace(k, v) for c in cmd]
    if step['id'] == 'transcript' and OLD_TX and not _tx('transcript_extend.json'): common.save_json(os.path.join(PROJ, 'talk', 'transcript_extend.json'), {'full': True}, ensure_ascii=False)      # 留「整支重聽」記號，不帶 --force：有改過字的先問（77fix5），不能直接蓋掉
    if step['id'] == 'switch':                                               # 代理檔還沒好：看內容的版本直接讀 4K 原檔很久（3 小時的節目約 1.7 小時）→ 先用舊規則切，代理檔好了再重切（recut_check）
        rec.pop('recut_pending', None)
        if RULES_FIRST and common.exp_switch_engine(common.get_path(common.load_spec(PROJ), 'podcast.switch.engine')) == 'content' and proxies_pending() and not hand_picked_cams():
            cmd += ['--engine', 'rules']; rec['recut_pending'] = True
    if step['id'] == 'sync': rec.pop('cuts_unmoved', None)
    if step['id'] in ('sync', 'transcript'): rec.pop('cuts_oldsound', None)
    was_ask = (rec.pop('relisten_ask', None), rec.pop('relisten_hold', None))[0] if step['id'] == 'transcript' else None
    asked = step['id'] == 'transcript' and arg('--only') == 'transcript'                    # 使用者單獨按逐字稿
    if step['id'] == 'transcript' and not asked and '--reassign' not in cmd and speakers_unassigned() and not extend_pending(): cmd.append('--reassign')   # winfix71：只缺講話者逐字稿＝沿用辨識結果、重新分字
    if asked and 'core/talk_transcribe_mix.py' in step['run'] and '--reassign' not in cmd and (not extend_pending(front=False) or extend_full() or speakers_unassigned()): cmd.append('--force')   # -77：單獨按逐字稿＝明確要重聽，缺逐字稿的講者一次就有（其他入口：簽章對得上就沿用）
    if step['id'] == 'proxies' and REQ_LIMIT: cmd += ['--limit', str(REQ_LIMIT)]
    sc_ = next((c for c in cmd[1:] if c.endswith('.py')), '')     # 公開版沒有保密模組的 .py：不要讓子行程丟「找不到檔案」，白話說明需要 Atro 演算法元件（手動剪輯與輸出不受影響）
    if sc_ and not os.path.exists(sc_ if os.path.isabs(sc_) else os.path.join(ZONE, sc_)) and os.path.splitext(os.path.basename(sc_))[0] in alg_prepare.MODULES and common.alg_bin():
        k = cmd.index(sc_); cmd[k:k + 1] = [os.path.join(ZONE, 'core', 'alg_prepare.py'), 'run', os.path.splitext(os.path.basename(sc_))[0]]    # 公開版：前處理（開源）→ atro-alg，沒有那支 .py 也跑得通
        sc_ = ''
    if sc_ and not os.path.exists(sc_ if os.path.isabs(sc_) else os.path.join(ZONE, sc_)):
        rec.update(state='failed', note=common.msg('ex.needAlgMod' if common.alg_bin() else 'ex.needAlg') % os.path.basename(sc_), ended=now(), needs_alg=True); return 'failed'   # 有 atro-alg 但這支沒有 Rust 版＝說明公開版還沒有，不說「找不到元件」
    log = os.path.join(LOGD, step['id'] + '.log')
    last = rec.get('seconds') or rec.get('last_seconds') or (st.get('last_seconds') or {}).get(step['id'])   # 上次耗時（--from／設定改過會把步驟紀錄清掉，所以另存在最上層 last_seconds）：執行中顯示「執行中 0:42／上次 2:09」（seconds 跑完才會被這次蓋掉）
    rec.update(state='running', started=now(), started_at=round(time.time(), 1), cmd=' '.join(cmd), log=os.path.relpath(log, PROJ), pid=None); rec.pop('pid_born', None)
    if last: rec['last_seconds'] = last
    if simple: rec.update(simple=simple['reason'], simple_why=simple['why'][:200])    # R2：執行中就標，流程頁／任務列不用等跑完才看得到簡化小圖示
    save_state(st)
    t0 = time.time(); child_mb = None
    with open(log, 'w', encoding='utf-8') as lg:
        lg.write('# %s\n# %s\n\n' % (now(), ' '.join(cmd))); lg.flush()
        if step['id'] == 'sync': retime_transcript(lg)                       # -77：對齊前先記下逐字稿現在的位置（舊專案沒有簽章）
        env = dict(os.environ, PYTHONIOENCODING='utf-8', PYTHONUTF8='1', PYTHONUNBUFFERED='1')     # 不緩衝：執行中的步驟 log 才會即時寫出，網頁能顯示進度
        if step['id'] in QUEUE_EXP or (arg('--wait-dn', flag=True) and step['id'] in [e['id'] for e in FLOW.get('exports', [])]):   # N3：排隊執行到輸出前、或輸出視窗按了〔等它做完〕＝先等 AI 降噪背景處理做完（不然成品悄悄用原音）
            import reel_audio
            ok_dn = reel_audio.dn_wait(PROJ, say=lambda m: (lg.write(common.msg('ex.229') % m + '\n'), lg.flush()))
            if not ok_dn: lg.write(common.msg('ex.230') + '\n'); lg.flush()
            t0 = time.time()
        try:
            pr = subprocess.Popen(cmd, cwd=ZONE, stdout=lg, stderr=subprocess.STDOUT, env=env); rec['pid'] = pr.pid; rec['pid_born'] = born_of(pr.pid); st['pid'] = os.getpid(); save_state(st)   # 記 pid：設定一改要取消舊的自動重算時，外殼靠這個結束它
            rc, child_mb = perf.wait_peak(pr)                                       # D2：同時量這一步子程序的記憶體峰值（POSIX；Windows 量不到＝省略）
        except OSError as e:                                                     # 找不到執行檔（tools.json 路徑錯）：標失敗並寫原因，不要永遠停在執行中
            lg.write('啟動失敗：%s（%s）；請到環境檢查或 tools.json 確認路徑\n' % (e, cmd[0])); rc = -1
        if step['id'] == 'sync': retime_transcript(lg, t0)                   # -77：偏移／續錄接縫變了 → 逐字稿時間平移（只跑「對齊」群組也會做到）
    if step['id'] in ('sync', 'transcript'): read_retime(log, rec, st)
    if was_ask and rc == 0 and not rec.get('relisten_ask'): st['captions_retime'] = True      # 等決定的時候先沒做的字幕／剪輯：重聽完接著補
    rec.update(rc=rc, seconds=round(time.time() - t0, 1), ended=now())
    perf.record(PROJ, 'step:' + step['id'], '', time.time() - t0, rc=rc, child_mb=child_mb, rss_mb=None)   # D2：logs/perf.jsonl（本程序 rss 不代表這一步，所以不記；子程序峰值才是）
    if rc == 0:
        st.setdefault('last_seconds', {})[step['id']] = rec['seconds']; rec.pop('need_user', None)
        try: os.remove(os.path.join(LOGD, step['id'] + '.need.json'))
        except OSError: pass
    if rc != 0:
        tail = open(log, encoding='utf-8', errors='replace').read()[-600:]
        last = tail.strip().splitlines()[-1].strip() if tail.strip() else ''
        last = re.sub(r'^(?:[A-Za-z_][\w.]*\.)?[A-Z]\w*(?:Error|Exception|Interrupt)\b:?\s*', '', last) or '程式出錯了，詳細內容在紀錄檔'   # 白話：拿掉例外類別名（RuntimeError: …），完整堆疊留在紀錄檔（#24）
        why = common.os_why(last)                                             # 磁碟滿、檔被鎖、路徑太長、磁碟不見：前面加一句白話原因（原文留在後面）
        if why != last: last = '%s：%s' % (why, last)
        rec.update(state='failed', note=last)
        return 'failed'
    if step.get('checkpoint'):                                                   # 刪除候選數（cleanup_plan.json 的 removals）：編輯器「自動修剪」旁顯示「刪 N 處、標記 M 處」，點了跳逐字稿第一個標記（#25）
        rec.pop('counts', None)
        try:
            rm = common.load_json(os.path.join(PROJ, step['outputs'][0])).get('removals')
            if isinstance(rm, list):
                fl = [r for r in rm if r.get('action') == 'flag']
                rec['counts'] = {'remove': sum(1 for r in rm if r.get('action') == 'remove'), 'flag': len(fl), 'first_flag': min((r['src_a'] for r in fl if isinstance(r.get('src_a'), (int, float))), default=None)}
        except Exception: pass
    if step.get('checkpoint') and REVIEW:
        cp = step['checkpoint']
        rec.update(state='waiting', note=cp['title'])
        st['waiting'] = {'step': step['id'], 'title': cp['title'], 'files': cp.get('files', []), 'text': cp.get('text', '')}
        return 'waiting'
    if step.get('checkpoint'):                                                   # 不停：記下有東西可以事後看
        cp = step['checkpoint']; rec.update(state='done', note=common.msg('ex.128') % (cp['title'], common.msg('ex.017').join(cp.get('files', [])) or '—')); return 'done'
    warns = [l.strip() for l in open(log, encoding='utf-8', errors='replace') if l.startswith('⚠')]   # 步驟 log 裡以 ⚠ 開頭的行＝警告：步驟仍算完成，但備註與 --list 會顯示（2026-11-10 稽核：對時不可靠不能靜默）
    rec.update(state='done', note=step.get('after', ''))
    if simple: rec.update(simple=simple['reason'], simple_why=simple['why'][:200], note=common.msg('ex.129') + simple['why'][:120])   # C4-9：流程頁／任務列看得到這一步是簡化結果
    rec.pop('warn', None)
    rec.pop('notice', None)
    tcw = [l for l in warns if l.startswith(('⚠ 用時碼對齊（聲音對不上）',) + tuple('⚠ ' + re.split('[%{]', common.msg(k))[0] for k in ('mainfill.note', 'asr.fill.todo', 'asr.fill.gone', 'asr.fill.failed', 'retime.soundChanged')))]      # 總混音缺段用分軌補（77-g2）、那幾段的逐字稿（77fix5）
    if step['id'] == 'transcript':                                               # 對齊那一步說的「還沒有逐字稿／要重聽」：逐字稿跑過就不算數了
        sy = st['steps'].get('sync') or {}; old = tuple('⚠ ' + common.msg(k).split('%')[0] for k in ('asr.fill.todo', 'asr.fill.gone', 'retime.soundChanged'))
        if sy.get('notice'):
            sy['notice'] = [l for l in sy['notice'] if not l.startswith(old)]
            if not sy['notice']: sy.pop('notice')
    if tcw: rec['notice'] = tcw[:5]                                              # stop91：有可信 TC 時自動用時碼對齊（不停流程）——任務區／流程頁標黃、errors.jsonl 記一筆
    rec.pop('drift_ask', None)
    if step['id'] == 'sync':                                                     # upchk：手動填的偏移沒用上（聲音現在量得到）
        mo = [l for l in warns if l.startswith('⚠ ' + common.msg('syncq.fixUnused').split('%')[0])]
        if mo: rec['notice'] = ((rec.get('notice') or []) + mo)[:5]
    if step['id'] == 'sync':                                                     # who104（作者）：漂移整集 ≥ 1 格 → 不停流程，外殼在頂列問要不要切（av_sync.json drift_ask）
        try:
            da = (common.load_json(os.path.join(PROJ, 'talk', 'av_sync.json')) or {}).get('drift_ask')
            if da: rec['drift_ask'] = da
        except Exception: pass
        try: un = common.get_path(common.load_json(os.path.join(PROJ, 'project.json')), 'podcast.sync_unsure')
        except Exception: un = None
        rec.pop('sync_unsure', None)
        if un: rec['sync_unsure'] = un                                           # 77-甲：待確認的項目（外殼據此顯示，流程不停）
    if warns: rec['warn'] = warns[:5]; print(common.msg('ex.127') % (step['name'], common.msg('ex.130').join(warns[:3])), flush=True)
    return 'done'


def auto(s): return s.get('auto', True) is not False                   # auto:false＝不在自動流程裡（全部執行／--from／--continue／新專案／重新掃描都不跑），只有 --group／--only 才跑（2026-11-21 作者：剪除改按鈕）


QUEUE_EXP = set()                                                      # --queue 勾了、這次要跑的輸出項目（kind=button 的輸出 MP4 平常只有 --only 才跑）
DONE_ALL = ('done', 'skipped', 'setting', 'manual', 'gap', 'check')


def skip_done_plan(todo, st, done, force=()):
    """已完成的步驟略過；前面有步驟要重跑，後面的跟著重跑（逐字稿、字幕除外＝重活／只看逐字稿）；剪除有跑＝字幕最後再產一次。
    full／sub 群組、取消後同一群組續跑、--queue 共用（預覽頁確認視窗 fullPlan 是同一套規則，改這裡要改那邊）。force＝不管狀態都要跑的步驟 id。"""
    ran = False; plan = []
    for s in todo:
        r_ = st['steps'].get(s['id'], {})   # subui1：「執行中但程序已死」被 load_state 標回 done（附註已取消）≠ 真的做完 → 要重跑（逐字稿會從中斷的那段接著辨識）
        if r_.get('state') not in done or r_.get('note') == CANCELLED_NOTE or s['id'] in force or (ran and s['id'] not in ('transcript', 'captions')) or (s['id'] == 'transcript' and (extend_pending() or speakers_unassigned() or r_.get('relisten_ask'))): plan.append(s); ran = True
    cap = next((s for s in todo if s['id'] == 'captions'), None)
    if cap and any(not auto(s) for s in plan): plan = [s for s in plan if s is not cap] + [cap]
    return plan


def export_fresh(step, rec):
    """輸出項目上次有做完、而且比剪輯清單新＝這次不用再輸出（跟輸出視窗的「過期」同一個基準：core/export_info.py）。"""
    if rec.get('state') != 'done' or '--cutlist' not in step.get('run', []): return False
    src = common.cutlist_arg(PROJ, step['run'][step['run'].index('--cutlist') + 1].replace('{project}', PROJ))
    try: t = time.mktime(time.strptime(rec.get('ended', ''), '%Y-%m-%d %H:%M:%S')) + 1
    except ValueError: return False
    try:
        if t < os.path.getmtime(src): return False
    except OSError: return False
    for f in common.EXPORT_CAP_SRC:                                          # -77 再檢查：輸出之後只改了字幕（改字、樣式）也要重新輸出，不然排隊會略過、成品是舊字幕
        try:
            if t < os.path.getmtime(os.path.join(PROJ, 'captions', f)): return False
        except OSError: pass
    return True


def queue_plan(items, st):
    """--queue：勾選的項目 → (只標記不執行的步驟, 要跑的步驟, 要跑的輸出, 設定改過要一起重算的步驟 id)。
    項目＝flows 的 queue（一個群組／幾個步驟／一個輸出項目）；併成一份清單照流程順序、重複的步驟只留一次，輸出排最後。"""
    QI = {q['id']: q for q in FLOW.get('queue', [])}; ids = [s['id'] for s in FLOW['steps']]
    want = set(); exps = []
    for x in items:
        q = QI[x]; g = GROUPS.get(q.get('group') or '', {})
        want |= set(g.get('steps', [])) | set(g.get('after', [])) | set(q.get('steps', []))
        if q.get('export'): exps.append(q['export'])
    sf = next((s for s in FLOW['steps'] if s['id'] == logic.get('stale_from')), None); force = set()
    if sf:                                                                   # 設定改過、背景還沒重算完：受影響且已跑過的步驟一起重跑（同 --auto-stale），整份跑完才清掉提示
        force = {s['id'] for s in FLOW['steps'][ids.index(sf['id']):] if s.get('kind') != 'button' and st['steps'].get(s['id'], {}).get('state') == 'done' and (s['id'] != 'transcript' or s is sf or extend_pending() or speakers_unassigned())}
    cand = [s for s in FLOW['steps'] if s['id'] in want | force]
    norun = lambda s: (s.get('kind') in ('setting', 'manual', 'gap', 'check') and not s.get('run')) or not enabled(s)   # 設定型／模組關掉的步驟：只標狀態，不算「有步驟重跑」
    state = lambda s: st['steps'].get(s['id'], {}).get('state')
    mark = [s for s in cand if norun(s) and state(s) not in DONE_ALL]
    redo = force | {s['id'] for s in cand if not norun(s) and state(s) == 'skipped'}   # 之前模組關著被跳過、現在開了＝要跑
    plan = skip_done_plan([s for s in cand if not norun(s)], st, DONE_ALL, redo)
    xs = [s for s in FLOW.get('exports', []) if s['id'] in exps and (plan or not export_fresh(s, st['steps'].get(s['id'], {})))]   # 前面有步驟重跑＝剪輯清單會變，輸出一定重做
    return mark, plan, xs, force


NAMES = {s['id']: s['name'] for s in FLOW['steps']}
GROUPS = {g['id']: g for g in FLOW.get('groups', [])}
ICON = {'cancelled': '⏹', 'need_user': '⏸', 'done': '✓', 'failed': '✗', 'skipped': '－', 'waiting': '⏸', 'setting': '⚙', 'manual': '✋', 'gap': '△', 'check': '✓', 'running': '…', 'pending': '·'}


def show(st):
    print(common.msg('ex.131') % (FLOW['name'], MODE, os.path.basename(PROJ)))
    k = 0
    for s in FLOW['steps']:                                            # 編號只給會自動跑的步驟；按鈕步驟顯示 ▶（跟專案設定進度條一致）
        r = st['steps'].get(s['id'], {}); state = r.get('state', 'pending')
        if state == 'done' and r.get('note') == CANCELLED_NOTE: state = 'cancelled'      # flow77：上次被中斷的步驟不能顯示成打勾（AI／命令列看 --list 會以為做完了）
        extra = (' %ss' % r['seconds']) if r.get('seconds') else ''
        note = (' — ' + str(r.get('note', ''))[:70].replace('\n', ' ')) if r.get('note') and state in ('failed', 'waiting', 'skipped', 'gap', 'pending', 'cancelled') else ''
        if r.get('warn'): note += '  ⚠ ' + common.msg('ex.130').join(r['warn'])[:160]
        if s.get('kind') == 'button' or not auto(s): no = ' ▶'
        else: k += 1; no = '%2d' % k
        print(' %s. %s %-10s %-8s%s%s' % (no, ICON.get(state, '·'), s['name'], state, extra, note))
    for g in FLOW.get('groups', []):
        sts = [st['steps'].get(i, {}).get('state', 'pending') for i in g['steps']]
        print(common.msg('ex.132') % (g['id'], g['name'], common.msg('ex.017').join('%s%s' % (ICON.get(x, '·'), NAMES.get(i, i)) for i, x in zip(g['steps'], sts))))
    EXP = FLOW.get('exports', [])
    if EXP: print(common.msg('ex.133') + common.msg('ex.017').join('%s %s %s' % (ICON.get(st['steps'].get(s['id'], {}).get('state', 'pending'), '·'), s['id'], s['name']) for s in EXP))
    if st.get('waiting'):
        w = st['waiting']; print(common.msg('ex.134') % (w['title'], w['text'], common.msg('ex.017').join(w['files']) or '—'))


LOCK_P = os.path.join(PROJ, 'run.lock')
def run_lock():
    """同一專案只允許一個 run_pipeline（使用者按鈕、自動重算、右欄 AI 叫的都算）。已有活著的就印白話＋JSON 後結束碼 4，不重複跑。"""
    me = {'pid': os.getpid(), 'started': now(), 'born': ME_BORN, 'argv': sys.argv[1:]}    # born＝這個行程的開始時間：之後 PID 被別的程式重用時認得出來（flow77）
    for _ in range(3):
        try: fd = os.open(LOCK_P, os.O_CREAT | os.O_EXCL | os.O_WRONLY)       # 不存在才建：兩個同時啟動只有一個建得成（以前兩邊都覆寫、都開跑）
        except FileExistsError:
            old = read_lock()
            if not old: time.sleep(0.2); old = read_lock()                    # 對方剛建好、內容還沒寫完
            if lock_alive(old):
                msg = common.msg('ex.135') % (old.get('started', '?'), old['pid'])
                print(msg); print(json.dumps({'ok': False, 'busy': True, 'error': msg}, ensure_ascii=False)); sys.exit(4)
            try:
                if read_lock() == old: os.remove(LOCK_P)                      # 殘留的鎖（行程已不在，或 PID 已被別的程式重用）。刪之前再讀一次：內容變了＝另一個剛啟動的已經換上它的鎖，不能刪
            except OSError: pass
            continue
        except OSError: fd = None                                             # 建不了（唯讀磁碟、權限）：照舊不擋
        if fd is not None:
            with os.fdopen(fd, 'w', encoding='utf-8') as f: json.dump(me, f, ensure_ascii=False)
        break
    else:                                                                     # 殘留的鎖刪不掉（被別的程式開著）：照舊直接覆寫，不能因此卡住
        try:
            with open(LOCK_P, 'w', encoding='utf-8') as f: json.dump(me, f, ensure_ascii=False)
        except OSError: pass
    import atexit
    def _rel():
        try:
            if (common.load_json(LOCK_P) or {}).get('pid') == os.getpid(): os.remove(LOCK_P)
        except Exception: pass
    atexit.register(_rel)


def main():
    st = load_state()
    if arg('--reset', flag=True):
        st = {'mode': MODE, 'flow': FLOW['name'], 'steps': {}, 'waiting': None, 'started': now()}; save_state(st); print(common.msg('ex.136')); return
    if arg('--list', flag=True): show(st); return
    if arg('--recut-check', flag=True): print(json.dumps(recut_check(st))); return
    _fg = common.fps_guard(PROJ)                                             # exportsync：已剪過的專案被改了輸出 fps（AI 直接改 project.json／logic.json 也算）＝不跑，白話說明
    if _fg: sys.exit(_fg)
    run_lock()                                                                # 2026-11-22 作者：防重複分析／對齊——同一個專案同時只能有一個 run_pipeline 在跑
    ids = [s['id'] for s in FLOW['steps']]
    only = arg('--only'); frm = arg('--from'); cont = arg('--continue', flag=True); grp = arg('--group')
    EXP = FLOW.get('exports', [])                                        # 輸出視窗的項目（交棒／驗證／MP4）：不在流程裡、全部執行不跑，只能 --only
    if grp and grp not in GROUPS: sys.exit(common.msg('ex.137') % (grp, ' '.join(GROUPS) or common.msg('ex.138')))
    que = arg('--queue'); q_items = []; q_mark = []; q_force = set()
    if que is not None:                                                      # 排隊執行勾選的項目（2026-12-04 作者）：一個 run_pipeline 一路跑完，不另做排程器
        QI = [q['id'] for q in FLOW.get('queue', [])]; asked = [x.strip() for x in que.split(',') if x.strip()]
        asked = [y for x in asked for y in FLOW.get('queue_alias', {}).get(x, [x])]   # 舊 id（analyze＝對齊＋逐字稿）：停下的排隊、舊指令照跑
        bad = [x for x in asked if x not in QI]
        if bad or not asked: sys.exit(common.msg('ex.139') % (common.msg('ex.140') + ' '.join(bad) if bad else common.msg('ex.141'), ' '.join(QI) or common.msg('ex.138')))
        q_items = [x for x in QI if x in asked]                              # 照流程定義的順序、去重複
        q_mark, plan, xs, q_force = queue_plan(q_items, st)
        plan = with_reassign(plan, st)                                         # -77 再檢查：排隊也一樣（以前只有群組會插；排「移除贅字」遇到缺逐字稿的講者就失敗）
        if st.get('captions_retime') and not any(s['id'] in ('sync', 'transcript') for s in plan):   # 上次時間平移後沒補做完：這次先補（套用剪輯→字幕），勾的輸出跟著重做（不能因為「比剪輯清單新」被略過）
            retime_followups(plan, -1, st)
            if plan: xs = [s for s in FLOW.get('exports', []) if s['id'] in [q.get('export') for q in FLOW.get('queue', []) if q['id'] in q_items]]
        if any(s['id'] == 'cuts' for s in plan) and not any(s['id'] == 'cleanup' for s in plan) and not os.path.exists(os.path.join(PROJ, 'talk', 'cleanup_plan.json')):
            sys.exit(common.msg('ex.142'))
        QUEUE_EXP.update(s['id'] for s in xs)
        if not plan and not xs:
            for s in q_mark: run_step(s, st)
            st['queue'] = {'items': q_items, 'steps': [], 'state': 'done', 'started': now(), 'ended': now()}; st.pop('cancelled', None); save_state(st)
            print(common.msg('ex.143')); return
        todo = q_mark + plan + xs
        st['queue'] = {'items': q_items, 'steps': [s['id'] for s in plan + xs], 'state': 'running', 'started': now(), 'started_at': round(time.time(), 1)}
    elif grp:
        todo = [s for s in FLOW['steps'] if s['id'] in GROUPS[grp]['steps']]          # 照流程順序；步驟紀錄不清（跟 --only 一樣），失敗／等待就停
        todo += [s for s in FLOW['steps'] if s['id'] in GROUPS[grp].get('after', []) and s not in todo]   # after＝群組跑完後接著重做的步驟（剪除後重產字幕）
        if GROUPS[grp].get('skip_done') or (st.get('cancelled') or {}).get('group') == grp:   # C1（2026-11-24）：取消／暫停／中斷後從同一群組續跑＝跳過已完成的步驟（亮點挑選靠 .xmp 逐窗快取再跳過已看的窗口）
            # 全自動執行：已完成的步驟略過；前面有步驟要重跑，後面的跟著重跑（逐字稿、字幕除外＝重活／只看逐字稿）；剪除有跑＝字幕最後再產一次（預覽頁確認視窗用同一套規則）
            DONE = DONE_ALL if (st.get('cancelled') or {}).get('group') == grp else ('done',)   # 續跑時，設定／手動這類不用跑的步驟也算「已完成」（不然排在最前面的「多機排列」會讓後面全部重跑）
            todo = skip_done_plan(todo, st, DONE)
            if not todo and not st.get('captions_retime'):                    # 上次時間平移後沒補做完＝還有事要做（下面補排）
                if st.pop('cancelled', None): save_state(st)                  # flow77：已經沒有要跑的了——外殼的「已停止，可繼續」紀錄一起清（不然按〔繼續〕永遠在「等開跑→又變回已停止」打轉）
                print(common.msg('ex.144')); return
    elif only and only in [s['id'] for s in EXP]:
        todo = [s for s in EXP if s['id'] == only]
    elif (only or frm) and (only or frm) not in ids: sys.exit(common.msg('ex.145') % (only or frm, ' '.join(ids), ' '.join(s['id'] for s in EXP)))
    elif only:
        todo = [s for s in FLOW['steps'] if s['id'] == only]
    elif arg('--auto-stale', flag=True):
        sf = next((s for s in FLOW['steps'] if s['id'] == logic.get('stale_from')), None)
        isdone = lambda s: st['steps'].get(s['id'], {}).get('state') == 'done'
        todo = [s for s in FLOW['steps'][ids.index(sf['id']):] if s.get('kind') != 'button' and isdone(s) and (s['id'] != 'transcript' or s is sf or extend_pending() or transcript_retired() or speakers_unassigned())] if sf else []   # 受影響（該步與其後）且「已經跑過」的步驟；沒跑過的、沒按過的剪除（auto:false）都不會因設定改動被啟動；逐字稿（重活）只有改到逐字稿自己的設定才重跑
        if any(not auto(s) for s in todo):                                       # 剪除有重算 → 字幕要照新的剪輯再產一次
            cap = next((s for s in FLOW['steps'] if s['id'] == 'captions'), None)
            if cap and isdone(cap): todo = [s for s in todo if s is not cap] + [cap]
        AUTO_SF = logic.get('stale_from')
        if not todo:
            if sf: clear_stale()
            print(common.msg('ex.146')); return
        st['waiting'] = None
    elif frm:
        i = ids.index(frm); todo = [s for s in FLOW['steps'][i:] if auto(s)]
        if logic.get('stale_from') in [s['id'] for s in todo]: clear_stale()
        for s in todo: st['steps'].pop(s['id'], None)
        st['waiting'] = None
    else:
        w_step = (st.get('waiting') or {}).get('step')
        if st.get('waiting'):
            if not cont:
                show(st); print(common.msg('ex.147')); return
            w = st['waiting']; st['steps'][w['step']].update(state='done', note=common.msg('ex.148')); st['waiting'] = None
            i = ids.index(w['step']) + 1
        else:
            i = 0
            sf = next((s for s in FLOW['steps'] if s['id'] == logic.get('stale_from')), None)
            if sf and auto(sf):                                              # 設定改過：受影響的步驟與之後都重跑（剪除步驟 auto:false 的改動只影響剪除按鈕，不在這裡處理）
                for s in FLOW['steps'][ids.index(sf['id']):]:
                    if auto(s): st['steps'].pop(s['id'], None)
                clear_stale()
            for k, s in enumerate(FLOW['steps']):
                if not auto(s): continue
                r_ = st['steps'].get(s['id'], {})
                if r_.get('state') in ('done', 'skipped', 'setting', 'manual', 'gap', 'check') and r_.get('note') != CANCELLED_NOTE: i = k + 1   # flow77：上次被中斷的步驟（load_state 標回 done＋附註）不能當做完略過
                else: break
        wg = next((g for g in GROUPS.values() if w_step and w_step in g['steps']), None) if cont and w_step and not auto(next(s for s in FLOW['steps'] if s['id'] == w_step)) else None
        todo = [s for s in FLOW['steps'][i:] if s['id'] in (wg['steps'] + wg.get('after', []))] if wg else [s for s in FLOW['steps'][i:] if auto(s)]   # 複核停在剪除步驟（--review）→ 繼續只跑那一組剩下的
    if grp or (only and only in ids and not any(s.get('kind') == 'button' for s in todo)): todo = with_reassign(todo, st)   # 單步也插（-77 再檢查）：不然只能自己再按逐字稿，而單獨按逐字稿＝整支重聽；按鈕型步驟（背景做代理檔）不插
    if st.get('captions_check') and os.path.exists(os.path.join(PROJ, 'speaker_switch', 'cutlist_final.json')) and not any(s['id'] in ('switch', 'apply_cuts') for s in todo): switch_followups(todo, -1, st)   # 上次套用剪輯做完、還沒比字幕就停了：這次先比
    if st.get('captions_retime') and not any(s['id'] in ('sync', 'transcript') for s in todo): retime_followups(todo, -1, st)   # 上次平移後沒補做完（中途失敗／取消）：這次先補，排在輸出之前
    if not todo:
        if st.pop('cancelled', None): save_state(st)                          # flow77：同上
        print(common.msg('ex.149')); show(st); return
    if any(q.get('needs_vlm') for q in todo): vlm_adopt_orphan(st)
    if que is None and not arg('--auto-stale', flag=True): st.pop('queue', None)   # 上一次排隊的紀錄（停在哪一步）只留到下一次使用者自己開跑；背景重算不清
    st['waiting'] = None; st['group'] = grp or ('queue' if que is not None else None); st.pop('need_ctx', None); st.pop('cancelled', None)
    st['only'] = only if (only and not grp and que is None) else None; st['auto'] = True if (arg('--auto-stale', flag=True) and not grp and not only and que is None) else None   # flow77：這次的範圍——外殼停止後〔繼續〕要接同一個範圍（單步／輸出不能變成跑整條流程）
    st['wait_dn'] = True if (st['only'] and arg('--wait-dn', flag=True)) else None   # 輸出視窗選了〔等降噪做完〕：續跑時也要等（不然成品悄悄用原音）
    st['pid'] = os.getpid(); st['pid_born'] = ME_BORN; save_state(st)          # flow77：一開跑就記（以前到第一個子行程開出來才記，那之前外殼按停止殺不到）   # cancelled＝外殼（App）停止分析時寫的紀錄；重新開跑就清掉                # group：編輯器據此只在被按的那顆群組顯示「影片分析 2/5」
    if grp: print(common.msg('ex.150') % (GROUPS[grp]['name'], common.msg('ex.017').join(s['name'] for s in todo)))
    if que is not None: print(common.msg('ex.151') % ' → '.join(s['name'] for s in todo if s not in q_mark))
    global RULES_FIRST
    RULES_FIRST = grp != 'camswitch' and only != 'switch'                    # 77g4：以前只有快速路線；全自動（含逐字稿）、全部執行、背景重算也一樣——代理檔要等整個流程跑完才開始做，切機位時一定還沒好
    RAW0 = MODE == 'talk' and common.edit_paths(PROJ)['raw']                 # 這次開跑前還沒切過機位
    res = []; EXP_FAIL = []
    for i, s in enumerate(todo):                                          # todo 執行中可能在後面追加（retime_followups）
        print('▶ %s' % s['name'], end=' ', flush=True)
        STEP_SIG[s['id']] = stale_sig()
        hold = tx_hold(s, todo, st); old = st['steps'].get(s['id'], {})
        if hold and s['id'] != 'transcript' and old.get('state') == 'done' and hold == common.msg('asr.ask.hold'): r = 'done'      # 逐字稿沒有動，上次做好的字幕／剪點也照舊
        elif hold and s['id'] == 'transcript' and old.get('state') == 'done' and os.path.exists(os.path.join(PROJ, 'talk', 'transcript_mix.json')): r = 'done'      # 已經有逐字稿：沿用，不重聽
        elif hold: st['steps'].setdefault(s['id'], {}).update(state='pending', note=hold, ended=now()); r = 'pending'
        else:
            try: r = run_step(s, st)
            except Exception as e:                                           # flow77：這一步沒能跑起來（log 檔開不了、路徑太長、沒有權限、程式錯誤…）。以前整個 run_pipeline 死在這裡：步驟永遠寫著執行中、畫面沒有任何說明
                import traceback; traceback.print_exc()
                st['steps'].setdefault(s['id'], {}).update(state='failed', note=common.msg('ex.stepCrash') % ('%s: %s' % (type(e).__name__, str(e)[:240])), ended=now(), pid=None); r = 'failed'
        if que is not None and s['id'] == 'transcript' and r == 'done' and st['steps'][s['id']].get('relisten_hold'):      # 77fix5：聲音變了、等使用者決定要不要重聽 → 排隊停在這裡（後面的切機位、套用剪輯、輸出會拿舊字幕、舊剪點去做）；決定了再跑同一份排隊會接著做。單獨按輸出不擋
            r = 'waiting'; (st.get('queue') or {}).update(note=common.msg('asr.ask.hold'))
            for x in todo[i + 1:]:                                            # 這次本來要重做的（對齊剛重跑過…）還沒做：標成要重算，下次同一份排隊才不會當成做過、拿舊的切法去輸出
                if x['id'] not in QUEUE_EXP and st['steps'].get(x['id'], {}).get('state') == 'done': st['steps'][x['id']]['note'] = CANCELLED_NOTE
        save_state(st); res.append(r)
        rec = st['steps'][s['id']]
        if r == 'done':
            if s['id'] == 'captions' and hold: pass                         # 這次沒有真的重產
            elif s['id'] == 'captions': st.pop('captions_retime', None); save_state(st)
            elif s['id'] in ('sync', 'transcript'): retime_followups(todo, i, st); save_state(st)
            elif s['id'] == 'switch' and RAW0: st['captions_check'] = True; save_state(st)
            if s['id'] == 'apply_cuts' and st.get('captions_check'): switch_followups(todo, i, st); save_state(st)
            if s['id'] == 'apply_cuts' and st.get('captions_retime') and not any(x['id'] == 'captions' for x in todo[i + 1:]): st.pop('captions_retime', None); save_state(st)   # 平移後只需要重套剪輯（沒有字幕）：做完就清
        print(ICON.get(r, '·'), r, ('%ss' % rec['seconds']) if rec.get('seconds') else '', ('— ' + str(rec.get('note', ''))[:90].replace('\n', ' ')) if r in ('failed', 'waiting', 'skipped', 'pending') else '')
        if r == 'failed' and s['id'] in QUEUE_EXP and any(x['id'] in QUEUE_EXP for x in todo[todo.index(s) + 1:]): EXP_FAIL.append(len(res) - 1); continue   # winfix71：交棒檔（XML／FCPXML）失敗不擋後面的輸出 MP4；失敗仍記進排隊結果（下面 stop）
        if r in ('failed', 'waiting'): break
        if VLM_OWN['pid'] and not any(q.get('needs_vlm') for q in todo[todo.index(s) + 1:]): vlm_release(st)      # 後面沒有要用 VLM 的步驟了：馬上關（接著的逐字稿等要記憶體）
        if only and r == 'done' and s['id'] == only:                     # 單步重跑了「設定改過」那步（2026-11-11 作者：單步跑完提示還在）→ 標記移到下一步（之後的步驟仍要重跑）
            lp = os.path.join(PROJ, 'logic.json'); lg = common.load_json(lp) if os.path.exists(lp) else {}
            if lg.get('stale_from') == s['id'] and STEP_SIG.get(s['id']) == stale_sig():   # flow77：這一步開跑之後又被標一次（執行中回答對齊確認／改設定）＝這次沒用到，不移
                k = ids.index(s['id']) + 1
                if k < len(ids): lg['stale_from'] = ids[k]
                else: lg.pop('stale_from', None)
                common.save_json(lp, lg, ensure_ascii=False, indent=1); logic.pop('stale_from', None); logic.update({k: v for k, v in lg.items() if k == 'stale_from'})
    if grp and res and res[-1] not in ('failed', 'waiting') and len(res) == len(todo):   # 群組跑完：「設定改過」那步在這組裡 → 清掉提示（2026-11-11 作者：人物對應套用後自動跑影片分析，跑完清掉）
        lp = os.path.join(PROJ, 'logic.json'); lg = common.load_logic(PROJ) if os.path.exists(lp) else {}
        if lg.get('stale_from') in GROUPS[grp]['steps'] and STEP_SIG.get(lg['stale_from']) == stale_sig():   # flow77：那一步這次真的有跑、而且開跑之後標記沒再變才清（已完成被略過、執行中又改＝留給背景重算）
            print(common.msg('ex.152') % NAMES.get(lg['stale_from'], lg['stale_from'])); lg.pop('stale_from', None); common.save_json(lp, lg, ensure_ascii=False, indent=1); logic.pop('stale_from', None)
    if arg('--auto-stale', flag=True) and res and len(res) == len(todo) and all(r in ('done', 'skipped', 'manual', 'setting') for r in res):   # 全部算完才清「設定改過」；中途又改設定時外殼已取消這次，不會走到這裡
        lp = os.path.join(PROJ, 'logic.json'); lg = common.load_logic(PROJ) if os.path.exists(lp) else {}
        if lg.get('stale_from') == AUTO_SF and STEP_SIG.get(todo[0]['id']) == stale_sig(): lg.pop('stale_from', None); common.save_json(lp, lg, ensure_ascii=False, indent=1)   # flow77：重算途中使用者又決定了一項（同樣標 sync）＝再算一次，不清
    if grp: st['group'] = None
    q_msg = ''
    if que is not None:                                                      # 排隊的結果：做完／停在哪一步、後面還有哪些沒做（任務區、流程頁、系統通知都讀 run_state.queue）
        q = st.get('queue') or {}; stop = res[-1] if res and res[-1] in ('failed', 'waiting') else ''; fi = len(res) - 1
        if EXP_FAIL and not stop: stop = 'failed'; fi = EXP_FAIL[0]   # 只有較前面的輸出（交棒檔）失敗、後面的 MP4 照做完了
        if stop:
            fs = todo[fi]; left = [s for s in todo[len(res):] if s not in q_mark]
            q.update(state=stop, step=fs['id'], left=[s['id'] for s in left])
            q_msg = '排隊停在「%s」%s%s。處理好之後再跑同一份排隊（--queue %s），會從這一步接著做，已完成的不重跑。' % (fs['name'], '：' + str(st['steps'][fs['id']].get('note', ''))[:120] if stop == 'failed' else '（等你決定）', ('；還沒做：' + '、'.join(s['name'] for s in left)) if left else '', ','.join(q_items))
        else:
            q['state'] = 'done'; q_msg = common.msg('ex.153') % len(q.get('steps') or [])
            if q_force and logic.get('stale_from') and STEP_SIG.get(next((s['id'] for s in todo if s['id'] in q_force), None)) == stale_sig(): clear_stale()   # 設定改過要重算的步驟這次一起跑完了（flow77：途中又改＝不清）
        q['ended'] = now(); st['queue'] = q; st['group'] = None
    for k_ in ('pid', 'pid_born', 'only', 'wait_dn', 'auto'): st.pop(k_, None)   # flow77：跑完了，不留已結束的 PID（之後被別的程式重用時外殼會殺錯）
    save_state(st)
    print(); show(st)
    if q_msg: print('\n' + q_msg)


if __name__ == '__main__':
    import signal, atexit
    def _term(*_):                                                            # 被取消（外殼送 SIGTERM）也要把自己開的 VLM 收掉
        vlm_release(); os._exit(143)
    try: signal.signal(signal.SIGTERM, _term)
    except Exception: pass
    atexit.register(vlm_release)
    try: main()
    finally: vlm_release()
