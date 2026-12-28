"""語音辨識轉接層（MAC_PORTING A1）：tools.json 的 whisper.engine 挑引擎，回傳跟 faster-whisper 一樣的介面
model.transcribe(wav, ...) → (segments, info)，segment 有 start／end／text／words（start／end／word）／no_speech_prob／avg_logprob。
  engine 空白或 faster-whisper：Windows 現用（CUDA float16，失敗改 CPU int8；whisper.dll_dir 補 CUDA DLL）
  engine mlx：Mac Apple 晶片 GPU（mlx-whisper；模型 whisper.mlx_model，沒填依 whisper.model 對到 mlx-community 版）
mlx-whisper 沒有 beam search 與 VAD：beam_size、vad_filter 會被忽略（靜音處的幻覺字仍由呼叫端的 hallucination 清單過濾）。
repo＝直接指定 mlx 模型（資料夾或 HF repo），例如 Breeze-ASR-25 轉好的 ~/LocalASR/models/breeze-asr-25-mlx（2026-11-06）。
Qwen3-ASR 不走這裡，見 asr_qwen.py。"""
import json
import os
import re
import sys
import time
from types import SimpleNamespace as NS

MLX_REPO = {'large-v3': 'mlx-community/whisper-large-v3-mlx', 'large-v3-turbo': 'mlx-community/whisper-large-v3-turbo',
            'medium': 'mlx-community/whisper-medium-mlx', 'small': 'mlx-community/whisper-small-mlx', 'base': 'mlx-community/whisper-base-mlx'}

FW_REPO = {'large-v3': 'Systran/faster-whisper-large-v3', 'large-v3-turbo': 'mobiuslabsgmbh/faster-whisper-large-v3-turbo'}   # winasr71：Windows faster-whisper 的 CTranslate2 模型（清單 core/models.json，platform windows）
DEFAULT_MODEL = 'large-v3-turbo'      # asrst（12-23 作者）：Windows faster-whisper 預設；舊預設＝large-v3（舊逐字稿照樣沿用，見 talk_transcribe_mix.why_relisten）

# asrst：預估對照表＝每秒聲音要幾秒（低, 高），高低比一律 ≤2（77eta）。cuda＝RTX 4060 Ti float16 實測（asrspeed 2026-12-22）、cpu＝Ryzen 5600X int8；其他顯卡乘 GPU_FACTOR。
# 不含固定開銷（載入、抽聲音、後段）：那段 App 端另外加、不乘聲音長度（desktop/main.js asrSecs）。這台電腦實際跑過（perf.speed_add）就改用自己的數字。
SPEED_TABLE = {
    'cuda': {'large-v3-turbo': (0.034, 0.065), 'large-v3': (0.12, 0.135), 'medium': (0.08, 0.12), 'small': (0.035, 0.07)},
    'cpu': {'large-v3-turbo': (0.35, 0.7), 'large-v3': (1.15, 2.3), 'medium': (0.7, 1.4), 'small': (0.2, 0.4)},
    'mlx': {'Qwen3-ASR-1.7B': (0.25, 0.5), 'Qwen3-ASR-0.6B': (0.07, 0.14), 'large-v3': (0.23, 0.45), 'large-v3-turbo': (0.1, 0.2), 'medium': (0.15, 0.3), 'small': (0.07, 0.14), 'Breeze-ASR-25': (0.23, 0.45)},
}
GPU_FACTOR = {'fast': 0.45, 'mid': 1.0, 'slow': 2.0, 'unknown': 1.5}


def gpu_class(name):
    """顯示卡分級（只用在還沒有本機紀錄時）；不認得＝unknown（保守區間）。"""
    n = str(name or '').upper()
    if re.search(r'\b([345]0[89]0|[45]070|A[56]000)\b', n): return 'fast'
    if re.search(r'\b(GTX|MX\d*|[345]050|T\d{3,4}|P\d{3,4})\b', n): return 'slow'
    if re.search(r'\b(RTX ?[2345]0[67]0|RTX ?2080|A[234]000)\b', n): return 'mid'
    return 'unknown'


def speed_ratio(device, model, gpu='', runs=None):
    """每秒聲音要幾秒 → (低, 高, 'history'｜'table')；完全沒資料回 None。本機同裝置＋同模型最近 5 次的中位數優先。"""
    if runs is None:
        import perf; runs = perf.speed_load().get('runs') or []
    got = []
    for r in runs:
        try:
            if r['device'] == device and r['model'] == model and (device != 'cuda' or r.get('gpu', '') == gpu) and float(r['audio_s']) >= 60: got.append(float(r['work_s']) / float(r['audio_s']))
        except Exception: pass
    if got:
        v = sorted(got[-5:]); n = len(v); m = v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2
        return (round(m * 0.85, 4), round(m * 1.2, 4), 'history')
    t = (SPEED_TABLE.get(device) or {}).get(model)
    if not t: return None
    if device == 'cuda':
        k = GPU_FACTOR[gpu_class(gpu)]; t = (t[0] * k, t[1] * k)
    return (round(t[0], 4), round(t[1], 4), 'table')


def speed_ranges(device, gpu=''):
    """每個模型一組預估（App 端拿去乘聲音長度）。"""
    try:
        import perf; runs = perf.speed_load().get('runs') or []
    except Exception: runs = []
    names = set(SPEED_TABLE.get(device) or {}) | {r.get('model') for r in runs if r.get('device') == device}
    return {m: list(x) for m in names if m for x in [speed_ratio(device, m, gpu, runs)] if x}


def minutes_pair(ratio):
    """1 小時素材約幾分鐘（低, 高）；取整後高低比仍 ≤2。"""
    lo = max(1, round(ratio[0] * 60))
    return lo, max(lo, min(round(ratio[1] * 60), lo * 2))


def minutes_text(ratio):
    """1 小時素材約幾分鐘的範圍字串（例「21～42」）。"""
    lo, hi = minutes_pair(ratio)
    return str(lo) if lo == hi else '%d～%d' % (lo, hi)


class Eta:
    """辨識剩餘時間：開頭約 10 秒用事前預估（prior＝每秒聲音秒數），之後改用實際進度速度（指數平滑，避免跳）。elapsed 只算辨識，下載／載入模型不算。"""
    def __init__(self, total_s, prior=None, warmup=10.0, alpha=0.2):
        self.total, self.prior, self.warmup, self.alpha, self.rate = float(total_s), prior, warmup, alpha, None

    def update(self, elapsed, done_s):
        """回 (剩餘秒數｜None, 是否已用實際速度)。"""
        left = max(0.0, self.total - done_s)
        if elapsed < self.warmup or done_s <= 0:
            return (max(0.0, self.prior * self.total - elapsed) if self.prior else None), False
        r = elapsed / done_s
        self.rate = r if self.rate is None else self.rate + (r - self.rate) * self.alpha
        return left * self.rate, True


def phys_cores():
    """實體核心數（CPU 辨識的執行緒數；asrspeed：5600X 由預設 4 改 6 快約 13%，開到邏輯核心數沒有更快）。量不到＝0（讓 CTranslate2 自己決定）。"""
    try:
        if os.name == 'nt':
            import ctypes
            f = ctypes.windll.kernel32.GetLogicalProcessorInformationEx; n = ctypes.c_ulong(0)
            f(0, None, ctypes.byref(n)); buf = ctypes.create_string_buffer(n.value)      # 0＝RelationProcessorCore：每個實體核心一筆
            if not f(0, buf, ctypes.byref(n)): return 0
            i = c = 0
            while i < n.value: c += 1; i += int.from_bytes(buf.raw[i + 4:i + 8], 'little') or n.value
            return c
        if sys.platform == 'darwin':
            import subprocess
            return int(subprocess.run(['sysctl', '-n', 'hw.physicalcpu'], capture_output=True, text=True, timeout=5).stdout.strip())
        return max(1, (os.cpu_count() or 2) // 2)
    except Exception: return 0


ON_STAGE = None      # asrst：呼叫端掛上來看階段（kind＝'download'｜'load', dict）
LOAD_INFO = {}       # asrst：這次載入的裝置 {device, gpu, reason, error}


def _stage(kind, **kv):
    try:
        if ON_STAGE: ON_STAGE(kind, kv)
    except Exception: pass


def _gpu_name():
    try:
        import model_dl; return model_dl.nvidia_name()
    except Exception: return ''


def _info(device, reason='', error=''):
    global LOAD_INFO
    LOAD_INFO = {'device': device, 'gpu': _gpu_name() if device == 'cuda' else '', 'reason': reason, 'error': error[:200]}


def _cpu_reason(default):
    try:
        import model_dl; drv = model_dl.nvidia_driver()
        if not drv: return 'no_nvidia'
        return 'driver_old' if not model_dl.driver_ok(drv, MIN_DRIVER) else default
    except Exception: return default


def _fw_path(name):
    """winasr71（只在 Windows 呼叫）：large-v3／turbo 走 model_dl（先問過進度行、續傳、sha256、空間檢查、ModelScope 備援；舊 Hugging Face 快取的檔雜湊對就沿用），回本機資料夾；清單沒有的（medium…）照舊用名稱讓 faster-whisper 自己下載。"""
    repo = FW_REPO.get(name)
    if not repo: return _fw_other(name)
    try:
        import model_dl
        return model_dl.ensure_dir_for_repo(repo, printer=lambda m: print(m, flush=True), on_progress=lambda **kv: _stage('download', model=name, **kv)) or name
    except RuntimeError: raise
    except Exception: return name


def _fw_other(name):
    """清單沒有的模型（medium、small…）：先讓 faster-whisper 把檔案抓到本機、回資料夾，再去載入——抓不到＝說清楚是下載的問題
    （以前下載失敗會被當成「顯示卡載入失敗」記下來，CPU 再試一次又失敗，最後只剩一行英文）。資料夾路徑原樣用；沒有 download_model 的舊版照舊。"""
    if os.path.isdir(name): return name
    try: from faster_whisper.utils import download_model
    except Exception: return name
    try: return download_model(name, local_files_only=True)                # 以前下載過：不連網
    except Exception: pass
    print(_fmt('asr.dl.other', name), flush=True)
    try: return download_model(name)
    except Exception as e: raise RuntimeError(_fmt('asr.dl.otherFailed', name, str(e)[:160])) from e


def _fw_repair(name):
    """模型載入失敗（CPU 也載不起來）時叫：清單有的模型重算每個檔的 sha256，壞掉的拿掉 → 回壞掉的檔名（空＝檔案沒問題）。之後 _fw_path 會重新下載。"""
    repo = FW_REPO.get(name)
    if not repo: return []
    try:
        import model_dl
        return model_dl.repair(repo, printer=lambda m: print(m, flush=True))
    except Exception: return []


def _fmt(key, *a):
    """語言檔的字套上參數；缺鍵、格式不對＝鍵名加參數（訊息只是資訊，不能因為它讓辨識失敗）。"""
    try:
        import common; return common.msg(key) % a
    except Exception: return ' '.join([key] + [str(x) for x in a])


NO_CUDA = False      # 這次載入：看得到 NVIDIA、卻缺 CUDA 元件而退回 CPU（呼叫端拿去寫任務列提醒）
CUDA_ERROR = ''      # 這次載入：CUDA 元件在、但 GPU 載入失敗的錯誤字串（退回 CPU）
FORCE_CPU = ''       # 辨識到一半顯示卡出錯（顯存不足、驅動重置、這張卡跑不動…）：呼叫端 gpu_failed(錯誤) 之後再 load()＝這個行程剩下的都用 CPU
MIN_DRIVER = '551.61'
HARD_MIN_DRIVER = '527.41'      # CUDA 12 系列能動的最低 Windows 驅動（NVIDIA 的小版本相容下限）；比這個舊，CUDA 12 的元件一定起不來
CUBLAS = 'cublas64_12.dll'


def _cpu_notice(name):
    try: return _cpu_notice_(name)
    except Exception: print('CPU mode (no CUDA)', flush=True)             # 提示只是資訊：語言檔缺鍵／格式錯都不能讓辨識失敗


def _cpu_notice_(name):
    """winasr71：沒有 NVIDIA（找不到 cublas／CUDA）改用 CPU 時，先印一行預估（步驟紀錄看得到）。每次載入都印。要換模型＝專案設定「語音辨識模型」（tools.json 的 whisper.model 對訪談逐字稿不生效）。"""
    import common
    r = speed_ratio('cpu', name); m = minutes_text(r) if r else '?'
    try:
        import model_dl
        if model_dl.nvidia_driver():                                          # 追加：看得到 NVIDIA 卻走 CPU＝缺 cublas（全包版不附）；既有的〔下載 CUDA 加速〕（系統設定，大小見 models.json 的 llama-cuda-win-124，解出 cublas／cudart）下完這裡就會自動用（上面的 cuda_exe 路徑）
            print(common.msg('asr.cpu.nvNoCuda') % (m, cuda_dl_gb()), flush=True); return True
    except Exception: pass
    if r: print(common.msg('asr.cpu.notice') % (m, '' if name == DEFAULT_MODEL else common.msg('asr.cpu.turboHint')), flush=True)
    else: print(common.msg('asr.cpu.noticeGeneric'), flush=True)


def cuda_dl_gb():
    """〔下載 CUDA 加速〕的下載大小（GB，字串），從 models.json 的檔案大小算；讀不到＝'?'。"""
    try:
        import model_dl
        return '%.1f' % (sum(f.get('size') or 0 for f in model_dl.load_manifest()['llama-cuda-win-124']['files']) / 1073741824)
    except Exception: return '?'


def _download_dir():
    """「下載 CUDA 加速」解開的資料夾；讀不到清單＝''。"""
    try:
        import model_dl; return os.path.dirname(model_dl.cuda_exe())
    except Exception: return ''


RUNTIME_IDS = ('asr-runtime-win', 'asr-cublas-win')


def use_runtime():
    """winasr79：Windows 的語音辨識元件（faster-whisper…、cuBLAS）不隨安裝檔附，第一次用到才下載到 models/<資料夾>/site；接在搜尋路徑最後面（內附的、舊版精靈裝在 pylib 的優先）。回加了哪些。"""
    if os.name != 'nt': return []
    out = []
    try:
        import model_dl; mf = model_dl.load_manifest()
        for mid in RUNTIME_IDS:
            d = os.path.join(model_dl.model_dir(mid, mf), 'site') if mid in mf else ''
            if d and os.path.isdir(d):
                out.append(d)
                if d not in sys.path: sys.path.append(d)
    except Exception: pass
    return out


def _need_runtime():
    """還沒裝語音辨識元件＝白話說明（流程步驟的失敗原因；按〔重試〕外殼會先問要不要下載），不要丟 No module named。"""
    if os.name != 'nt' or 'faster_whisper' in sys.modules: return
    import importlib.util
    if all(importlib.util.find_spec(n) for n in ('faster_whisper', 'ctranslate2', 'av')): return
    import common; raise RuntimeError(common.msg('asr.rt.missing'))


def _pip_dirs():
    return [os.path.join(p, 'nvidia', n, 'bin') for p in sys.path for n in ('cublas', 'cudnn')]


def toolkit_dirs(env=None):
    """系統已裝的 CUDA Toolkit 12.x 的 bin（先 CUDA_PATH、再 CUDA_PATH_V12_*、最後預設安裝位置，新版在前）；裡面要有 cublas64_12.dll 才算（13.x／11.x 的 DLL 名稱不同，自然排除）。"""
    env = os.environ if env is None else env
    up = {k.upper(): v for k, v in env.items()}
    ver = sorted((k for k in up if re.match(r'CUDA_PATH_V12_\d+$', k)), key=lambda k: int(k.rsplit('_', 1)[1]), reverse=True)
    out = []
    roots = [str(up.get(k) or '').strip().strip('"') for k in ['CUDA_PATH'] + ver]
    # 環境變數沒有也看預設安裝位置（新版在前）：App 開著的時候才裝 Toolkit，要重開 App 才看得到新的環境變數
    base = os.path.join(str(up.get('PROGRAMFILES') or 'C:\\Program Files'), 'NVIDIA GPU Computing Toolkit', 'CUDA')
    try: vs = sorted((v for v in os.listdir(base) if re.match(r'v12\.\d+$', v)), key=lambda v: int(v.split('.')[1]), reverse=True)
    except OSError: vs = []
    for root in roots + [os.path.join(base, v) for v in vs]:
        d = os.path.join(root, 'bin') if root else ''
        if d and d not in out and os.path.isfile(os.path.join(d, CUBLAS)): out.append(d)
    return out


def _add_dir(d):
    os.environ['PATH'] = d + os.pathsep + os.environ['PATH']
    if hasattr(os, 'add_dll_directory'): os.add_dll_directory(d)


def _toolkit_minor(d):
    """系統 CUDA Toolkit 12.x 的小版號（d＝它的 bin）：先看資料夾名 v12.N，裝在別處就讀上一層的 version.json；看不出來＝-1。"""
    m = re.search(r'[\\/]v12\.(\d+)[\\/]bin[\\/]?$', d)
    if m: return int(m.group(1))
    try:
        with open(os.path.join(os.path.dirname(d.rstrip('\\/')), 'version.json'), encoding='utf-8') as f: v = str(json.load(f)['cuda']['version']).split('.')
        return int(v[1]) if v[0] == '12' else -1
    except Exception: return -1


_TK_GPU = {}


def _toolkit_first(gpu=None):
    """recheck：RTX 50 系（Blackwell）——NVIDIA 說 CUDA 12.8 起才原生支援，12.4 是相容模式、可能不穩。系統裝了 12.8 以上的 Toolkit 就優先用它
    （客戶的 5070 Ti 裝的是 12.9），不拿〔下載 CUDA 加速〕那包的 12.4 蓋過去。其他顯示卡、沒有夠新的 Toolkit＝''（順序照舊）。"""
    if os.name != 'nt': return ''
    try:
        if gpu is None:                                                       # 一個行程只問一次 nvidia-smi（測試的假名稱每次照讀）
            if 'n' not in _TK_GPU or os.environ.get('EDITDESK_FAKE_NV_NAME') is not None: import model_dl; _TK_GPU['n'] = model_dl.nvidia_name()
            gpu = _TK_GPU['n']
        if not re.search(r'RTX\s*50\d\d|Blackwell', gpu or '', re.I): return ''
    except Exception: return ''
    return next((d for d in toolkit_dirs() if _toolkit_minor(d) >= 8), '')


def _cuda_dll_dirs(w):
    """把放 CUDA 函式庫的資料夾加進搜尋路徑（load 與 cpu_only 同一套）。順序：tools.json whisper.dll_dir → 下載的 CUDA 加速 → pip 的 nvidia-cublas → 系統的 CUDA Toolkit 12.x。
    例外（_toolkit_first）：RTX 50 系而且系統有 12.8 以上的 Toolkit＝它排最前面（tools.json 明確指定 dll_dir 的不動）。"""
    wd = w.get('dll_dir')
    tk = '' if wd and os.path.isdir(wd) else _toolkit_first()
    if not (wd and os.path.isdir(wd)):                                       # C4-8b：沒指定就用「下載 CUDA 加速」解開的資料夾（cublas／cudart；faster-whisper 的 GPU 要它）
        cd = _download_dir()
        if cd and os.path.isfile(os.path.join(cd, CUBLAS)): wd = cd
    if wd and os.path.isdir(wd): _add_dir(wd)
    if os.name == 'nt' and hasattr(os, 'add_dll_directory'):                  # winnv：pip 裝的 nvidia-cublas／cudnn，DLL 在 site-packages/nvidia/*/bin
        for d in _pip_dirs():
            if os.path.isdir(d): _add_dir(d)
    if tk: _add_dir(tk)                                                      # 最後加＝排在搜尋路徑最前面
    elif os.name == 'nt' and not any(d and os.path.isfile(os.path.join(d, CUBLAS)) for d in [wd] + _pip_dirs()):
        for d in toolkit_dirs()[:1]: _add_dir(d)


def _cublas_where(w):
    """cublas64_12.dll 是從哪裡找到的 → (完整路徑, 來源代碼)。跟 _cuda_dll_dirs 同一個順序；找不到＝('', '')。"""
    name = lambda d: os.path.join(d, CUBLAS)
    wd = w.get('dll_dir'); tk = '' if wd and os.path.isfile(name(wd)) else _toolkit_first()
    if tk: return name(tk), 'toolkit'
    for src, dirs in (('dll_dir', [w.get('dll_dir')]), ('download', [_download_dir()]), ('pip', _pip_dirs()), ('toolkit', toolkit_dirs()),
                      ('path', os.environ.get('PATH', '').split(os.pathsep))):
        for d in dirs:
            if d and os.path.isfile(name(d)): return name(d), src
    return '', ''


def _fail_file():
    import model_dl
    return os.path.join(model_dl.models_root(), 'cuda_last_error.json')


def _note_cuda(error='', driver=None, cublas='', run=False, keep_run=False):
    """記下／清掉上一次 GPU 失敗（自我檢測是另一個行程，靠這個檔看到錯誤字串）。run＝辨識到一半才出錯的：
    模型載得起來不代表跑得完，所以載入成功時（keep_run）不清它，整趟用顯示卡跑完（gpu_ok）才清。
    n＝連續失敗幾次（清掉就歸零）：一時的失敗只記 1 小時，見 cuda_once。"""
    try:
        f = _fail_file()
        if not error:
            if keep_run:
                try:
                    with open(f, encoding='utf-8') as h:
                        if json.load(h).get('run'): return
                except Exception: pass
            if os.path.isfile(f): os.remove(f)
            return
        n = 0
        try:
            with open(f, encoding='utf-8') as h: o = json.load(h)
            if o.get('driver') == driver and o.get('cublas') == cublas: n = int(o.get('n') or 1)
        except Exception: pass
        os.makedirs(os.path.dirname(f), exist_ok=True)
        with open(f, 'w', encoding='utf-8') as h: json.dump(dict({'error': error, 'driver': driver, 'cublas': cublas, 't': time.time(), 'n': n + 1}, **({'run': True} if run else {})), h, ensure_ascii=False)
    except Exception: pass


def gpu_failed(error, tools=None):
    """辨識到一半顯示卡出錯：記下來（自我檢測與預估改看 CPU，直到哪一次整趟用顯示卡跑完），並讓這個行程之後的 load() 直接用 CPU。"""
    global FORCE_CPU
    FORCE_CPU = str(error)[:300] or 'GPU error'
    if os.name != 'nt': return
    try:
        import model_dl; drv = model_dl.nvidia_driver()
        if drv: _note_cuda(FORCE_CPU, drv, _cublas_where((tools or {}).get('whisper') or {})[0], run=True)
    except Exception: pass


def gpu_ok():
    """整趟辨識都用顯示卡跑完：上次「辨識到一半出錯」的紀錄可以清了。"""
    if os.name == 'nt' and not FORCE_CPU: _note_cuda()


def gpu_cleared():
    """gpu_failed 記錯了（改用 CPU 之後錯得一模一樣＝不是顯示卡的問題）：把剛才記的清掉，下次照樣先試顯示卡、提醒也不會說顯示卡失敗。"""
    if os.name == 'nt' and FORCE_CPU: _note_cuda()


ONCE_TTL = 3600                                                                # 一次性的失敗只記 1 小時
_ONCE = re.compile(r'out of memory|alloc|unknown error|execution_failed|illegal memory|device.{0,12}lost', re.I)


def cuda_once(error, n=1, run=False):
    """這種失敗多半是一時的（顯存被別的程式佔著、睡眠喚醒後顯示卡掉了）：只發生一次就不該讓之後 30 天都被當成「不能用顯示卡」。
    連續兩次以上＝當成固定的問題（例如顯存本來就不夠的卡）。run＝辨識到一半才出的錯。"""
    return int(n or 1) < 2 and (bool(run) or bool(_ONCE.search(str(error or ''))))


def _last_cuda_error(driver, cublas):
    """上次失敗的字串；驅動或 cublas 換過、超過 30 天＝不算；一時的失敗（cuda_once）超過 1 小時也不算。"""
    try:
        with open(_fail_file(), encoding='utf-8') as h: j = json.load(h)
        age = time.time() - float(j.get('t') or 0)
        ttl = ONCE_TTL if cuda_once(j.get('error'), j.get('n'), j.get('run')) else 30 * 86400
        if j.get('driver') == driver and j.get('cublas') == cublas and age < ttl: return str(j.get('error') or '')
    except Exception: pass
    return ''


def _with_speed(r):
    """自我檢測帶上預估對照（每模型每秒聲音秒數）與上次逐字稿的總結行（錯誤回報看得出慢在哪）。"""
    try:
        import perf
        return dict(r, speed=speed_ranges(r['device'], r.get('gpu', '')), last=str(perf.speed_load().get('last') or ''), download=to_download(r['device']))
    except Exception: return r


def to_download(device):
    """還沒下載的辨識模型 → {模型名: GB}（預估另外註明下載時間）。"""
    repos = dict(MLX_REPO, **{'Qwen3-ASR-1.7B': 'mlx-community/Qwen3-ASR-1.7B-bf16', 'Qwen3-ASR-0.6B': 'mlx-community/Qwen3-ASR-0.6B-bf16'}) if device == 'mlx' else FW_REPO
    out = {}
    try:
        import model_dl; mf = model_dl.load_manifest()
    except Exception: return out
    for name, repo in repos.items():
        try:
            mid = model_dl.model_id_for_repo(repo, mf)
            st = model_dl.status(mid, mf) if mid else None
            if st and not st['installed']: out[name] = max(0.1, round(st['missing_bytes'] / 1073741824, 1))
        except Exception: pass
    return out


def diagnose(tools):
    """語音辨識加速自我檢測（不載模型）。回 {device: cuda｜cpu｜mlx, reason: ''｜no_nvidia｜driver_old｜no_cublas｜load_failed, nvidia, gpu, driver, min_driver, cublas, source, error}。"""
    w = tools.get('whisper') or {}
    use_runtime()
    r = {'device': 'cuda', 'reason': '', 'nvidia': False, 'gpu': '', 'driver': '', 'min_driver': MIN_DRIVER, 'cublas': '', 'source': '', 'error': ''}
    if str(w.get('engine', '')).lower().startswith('mlx') or sys.platform == 'darwin' and os.name != 'nt': return _with_speed(dict(r, device='mlx'))
    if os.name != 'nt': return dict(r, device='')
    import model_dl
    drv = model_dl.nvidia_driver(); r.update(nvidia=bool(drv), driver=drv or '', gpu=model_dl.nvidia_name() if drv else '')
    _cuda_dll_dirs(w); r['cublas'], r['source'] = _cublas_where(w)
    err = ''
    try:
        import ctypes; ctypes.WinDLL(CUBLAS, winmode=0)
    except OSError as e: err = str(e)[:300]
    if not drv: return _with_speed(dict(r, device='cpu', reason='no_nvidia'))
    if not model_dl.driver_ok(drv, HARD_MIN_DRIVER): return _with_speed(dict(r, device='cpu', reason='driver_old', error=err if r['cublas'] else ''))   # wininst：比 CUDA 12 的最低驅動還舊＝一定失敗，不必等辨識失敗一次才說
    old = not model_dl.driver_ok(drv, MIN_DRIVER)
    if err: return _with_speed(dict(r, device='cpu', reason='driver_old' if old else 'load_failed' if r['cublas'] else 'no_cublas', error=err if r['cublas'] else ''))
    last = _last_cuda_error(drv, r['cublas'])
    if last: return _with_speed(dict(r, device='cpu', reason='driver_old' if old else 'load_failed', error=last))
    return _with_speed(r)


def cpu_only(tools):
    """不載模型先問：語音辨識會不會落在 CPU → (會不會, 看不看得到 NVIDIA)。完全沒有 NVIDIA 顯卡也算。跟 load() 同一套（diagnose）。介面用它決定預設要不要做逐字稿。"""
    d = diagnose(tools)
    return d['device'] == 'cpu', d['nvidia']


def load(tools, model=None, repo=None):
    """回 (model, 裝置說明)。"""
    global NO_CUDA, CUDA_ERROR; NO_CUDA = False; CUDA_ERROR = ''
    w = tools.get('whisper') or {}
    name = model or w.get('model') or DEFAULT_MODEL
    if str(w.get('engine', '')).lower().startswith('mlx'):
        _info('mlx'); _stage('load', model=name)
        return Mlx(repo or w.get('mlx_model') or MLX_REPO.get(name, name)), 'mlx（Apple GPU）'
    use_runtime(); _cuda_dll_dirs(w); _need_runtime()
    from faster_whisper import WhisperModel
    path = [_fw_path(name) if sys.platform == 'win32' else name]      # winasr71：Windows 走 model_dl 的本機資料夾；其他平台原樣
    _stage('load', model=name)
    fixed = []

    def cpu():
        """CPU 也載不起來＝不是顯示卡的問題：先驗模型檔（壞的拿掉、重新下載再試一次），還是不行＝白話說明。"""
        mk = lambda: WhisperModel(path[0], device='cpu', compute_type='int8', cpu_threads=phys_cores())
        try: return mk()
        except Exception as e:
            if sys.platform == 'win32' and _fw_repair(name):
                fixed.append(1); path[0] = _fw_path(name)
                try: return mk()
                except Exception as e2: e = e2
            raise RuntimeError(_fmt('asr.load.failed', name, '%s: %s' % (type(e).__name__, str(e)[:200]))) from e

    if FORCE_CPU:                                                             # 這個行程裡顯示卡已經出過錯：不再試
        CUDA_ERROR = FORCE_CPU
        m = cpu(); _info('cpu', _cpu_reason('load_failed'), FORCE_CPU)
        return m, 'cpu'
    if os.name == 'nt':                                                       # winnv：全包版不內附 CUDA 函式庫；缺 cublas 時模型建得起來、辨識時才失敗，所以先試載
        try:
            import ctypes; ctypes.WinDLL('cublas64_12.dll', winmode=0)
        except OSError:
            print('沒有 CUDA 函式庫（cublas64_12.dll），語音辨識改用 CPU（較慢）', flush=True)
            NO_CUDA = bool(_cpu_notice(name))
            m = cpu(); _info('cpu', _cpu_reason('no_cublas'))
            return m, 'cpu'
    try:
        m = WhisperModel(path[0], device='cuda', compute_type='float16')
        if os.name == 'nt': _note_cuda(keep_run=True)
        _info('cuda')
        return m, 'cuda'
    except Exception as e:
        print('GPU 失敗，改 CPU：', str(e)[:80])
        noted = False
        if os.name == 'nt':
            try:
                import model_dl; drv = model_dl.nvidia_driver()
                if drv: CUDA_ERROR = str(e)[:300]; _note_cuda(CUDA_ERROR, drv, _cublas_where(w)[0]); noted = True; import common; print(common.msg('asr.task.cudaFailed'), flush=True)
            except Exception: pass
        if sys.platform == 'win32' and not CUDA_ERROR: _cpu_notice(name)
        try: m = cpu()
        except Exception:
            if noted: _note_cuda(); CUDA_ERROR = ''                           # 模型本身載不起來：剛才記的「顯示卡失敗」不算數
            raise
        if fixed and noted: _note_cuda(); CUDA_ERROR = ''                     # 原來是模型檔壞了（已重新下載）：也不算顯示卡的錯，下次照樣先試顯示卡
        _info('cpu', _cpu_reason('load_failed'), str(e))
        return m, 'cpu'


class Mlx:
    def __init__(self, repo):
        import mlx_whisper
        import mlx.core as mx
        try: mx.set_cache_limit(2 << 30)                        # 不設的話 mlx 快取會把系統用量推到 12GB 以上（16GB Mac 會卡）
        except Exception: pass
        self.mw = mlx_whisper
        self.repo = repo
        try:                                                    # C4-7：清單有的 Whisper（large-v3／large-v3-turbo）走 model_dl（續傳、sha256、進度行）；其他大小照舊用 repo 名讓 mlx-whisper 自己下載
            import model_dl
            self.repo = model_dl.ensure_dir_for_repo(repo, printer=lambda m: print(m, flush=True)) or repo
        except RuntimeError: raise
        except Exception: pass

    def close(self):
        """釋放模型（接著要載對齊器時呼叫；mlx-whisper 把模型存在 ModelHolder 類別變數裡）。"""
        import gc, importlib
        import mlx.core as mx
        H = importlib.import_module('mlx_whisper.transcribe').ModelHolder
        H.model = None; H.model_path = None
        gc.collect(); mx.clear_cache()

    def transcribe(self, wav, language=None, condition_on_previous_text=True, word_timestamps=False, initial_prompt=None,
                   hallucination_silence_threshold=None, **_ignored):
        # 所有溫度都失敗（壓縮比仍超過 2.4＝重複字）的段、空字段丟掉（2026-11-03 小安預錄開頭 20～32 秒不過 VAD＋加增益：吐出「x1 1 1 1…」上百段）
        # hallucination_silence_threshold 兩個引擎同名（faster-whisper 1.0 起也有），要詞級時間才有效
        r = self.mw.transcribe(wav, path_or_hf_repo=self.repo, language=language, word_timestamps=word_timestamps,
                               condition_on_previous_text=condition_on_previous_text, initial_prompt=initial_prompt, verbose=None,
                               hallucination_silence_threshold=hallucination_silence_threshold if word_timestamps else None)
        segs = [NS(start=s['start'], end=s['end'], text=s['text'], no_speech_prob=s.get('no_speech_prob', 0.0), avg_logprob=s.get('avg_logprob', 0.0),
                   words=[NS(start=x['start'], end=x['end'], word=x['word'], probability=x.get('probability')) for x in (s.get('words') or [])])
                for s in r.get('segments', []) if s['text'].strip() and s.get('compression_ratio', 0.0) <= 2.4]
        return segs, NS(language=r.get('language'))
