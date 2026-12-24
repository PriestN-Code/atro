"""做預覽代理（照 Premiere 1/4：4K→960×540）：每台攝影機一支 H.264、關鍵幀每 12 幀（切點切換不卡），另做一支 2×2 格子檔（各機位依對時偏移對齊）。
python -I core\\make_proxies.py --project <專案資料夾> [--height 540] [--limit 秒（測試用，只做前幾秒）] [--no-grid]
python -I core\\make_proxies.py --project <專案資料夾> --auto        背景佇列（App 自動）：先判斷要不要做（common.proxy_need：Mac 單機訪談不做），不需要就印「不需要代理」結束
python -I core\\make_proxies.py --project <專案資料夾> --reel [--auto] [--all] [--ids a,b]   短片：每支影片一個 <專案>/reel/proxy/<media_id>.mp4（見 reel_main）
輸出：<專案>/proxy/<攝影機檔名>_<路徑雜湊8碼>.mp4、<專案>/proxy/grid.mp4、<專案>/proxy/proxies.json（對照表：機位、來源、偏移、代理檔、長度）
解碼：原檔 HEVC 4:2:2 10-bit 多數顯示卡不能硬解→CPU 解；編碼有 NVIDIA 就 NVENC，否則 libx264。可續跑（已存在且非空就跳過）。

加速（2026-11-04，量測見 knowledge/研究_代理檔加速_2026-11-04.md）：瓶頸是 CPU 解 4K HEVC 4:2:2（RTX 40 的 NVDEC 不支援 4:2:2，
-hwaccel cuda 會自動退回軟解，實測時間相同），縮圖與 NVENC 編碼幾乎不花時間。所以：
1. 各機位同時跑（最多 3 支 ffmpeg）：單支 ffmpeg 只吃到約 6 成 CPU，同時跑才吃滿。
2. 軟解加 -skip_loop_filter all（不做去區塊／SAO）：解碼快約 15%；縮到 1/4 後與原做法 PSNR 49.9 dB，看不出差別。
3. 相機機內代理優先：素材旁或 SUB/ 資料夾有同名 *S03.MP4（Sony FX3／A7S 開 Proxy 錄製時產生，1080p H.264 4:2:0）就從它轉，
   不解 4K 原檔（GPU 解碼＋縮圖，十幾倍快）；長度與原檔差超過 1 秒就不用它。
4. 2×2 格子檔本來就是從做好的代理檔合成（不再解原檔），維持 CPU 解 540p（全段實測 24 秒；改 NVDEC 反而 33 秒，只是 CPU 較低）。
5. 本程序與子程序降一級優先權（BELOW_NORMAL／nice 10），吃滿 CPU 時介面與監視器不卡。
進度：「進度 N%」照 ffmpeg 回報的實際處理秒數換算（三台合計），每 2% 印一行；每台做完仍印一行耗時。"""
import hashlib, json, os, re, subprocess, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
PROJ, args = common.parse_project()
def opt(name, default=None): return args[args.index(name) + 1] if name in args else default
spec, tools = common.load_spec(PROJ), common.load_tools()
FF, FP = tools['ffmpeg'], tools.get('ffprobe', 'ffprobe')
H = int(opt('--height', 540)); W = int(round(spec['output']['width'] * H / spec['output']['height'] / 2) * 2)
FPS_N, FPS_D = int(spec['output']['fps_num']), int(spec['output'].get('fps_den', 1)); FPS = FPS_N / FPS_D
LIMIT = float(opt('--limit', 0) or 0)
OUTD = os.path.join(PROJ, 'proxy')
if '--reel' not in args: os.makedirs(OUTD, exist_ok=True)
media = common.media_dir(spec)
def auto_jobs(n, hw):
    """同時幾支 ffmpeg（2026-11-25 P5）。EDITDESK_DECODE_MAX 有設就照它。
    硬解（Mac VideoToolbox）：解碼器是瓶頸，實測 1 支 4.8 倍速、2 支 6.1 倍、3 支 8.6 倍、6 支（每支切半）也一樣 → 最多 3 支。
    軟解：每支 4K 解碼要吃多顆核心（約 4 核、約 1.5 GB）→ 依 CPU 核數 ÷4 與可用記憶體 ÷1.5 GB 取小，至少 1、最多 3。"""
    env = os.environ.get('EDITDESK_DECODE_MAX')
    if env: return max(1, min(int(env), max(1, n)))
    if hw: return max(1, min(3, n))
    return max(1, min(3, n, (os.cpu_count() or 4) // 4, int(avail_mem_gb() / 1.5)))


def jobs_for(n): return auto_jobs(n, HW)


def avail_mem_gb():
    """可用記憶體（GB）。Mac：vm_stat 的 free＋inactive＋speculative；其他：sysconf／Windows GlobalMemoryStatusEx；都失敗回 8。"""
    try:
        if sys.platform == 'darwin':
            o = subprocess.run(['vm_stat'], capture_output=True, text=True, timeout=5).stdout
            pg = int(o.split('page size of')[1].split('bytes')[0]); d = {}
            for ln in o.splitlines():
                if ':' in ln: k, v = ln.split(':', 1); d[k.strip()] = int(v.strip().rstrip('.') or 0)
            return (d.get('Pages free', 0) + d.get('Pages inactive', 0) + d.get('Pages speculative', 0)) * pg / 2**30
        if os.name == 'nt':
            import ctypes
            class MS(ctypes.Structure): _fields_ = [('l', ctypes.c_ulong), ('ml', ctypes.c_ulong), ('tp', ctypes.c_ulonglong), ('ap', ctypes.c_ulonglong), ('x', ctypes.c_ulonglong * 5)]
            m = MS(); m.l = ctypes.sizeof(MS); ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)); return m.ap / 2**30
        return os.sysconf('SC_AVPHYS_PAGES') * os.sysconf('SC_PAGE_SIZE') / 2**30
    except Exception: return 8.0


try:                                                                    # 背景大量解碼：降一級優先權（子程序 ffmpeg 繼承）
    if os.name == 'nt': import ctypes; ctypes.windll.kernel32.SetPriorityClass(ctypes.c_void_p(-1), 0x4000)   # BELOW_NORMAL_PRIORITY_CLASS；c_void_p(-1)＝GetCurrentProcess 的假握把（2026-11-06：直接傳 GetCurrentProcess() 的 -1 會被當 32 位元 int，呼叫失敗、ffmpeg 一直是 Normal）
    else: os.nice(10)
except Exception: pass
NOWIN = {'creationflags': 0x08000000} if os.name == 'nt' else {}       # Windows：子程序不閃黑窗


_NVENC = {}                                                           # winnv：試編結果快取（本程序內只試一次）


def has_nvenc():
    """NVENC 能不能用：真的試編 0.2 秒（比照 reel_render.nv_ok；清單有編碼器＋nvidia-smi 有卡不代表能用，例如內附 ffmpeg 要驅動 610 以上）。不行＝退 libx264。"""
    if 'ok' not in _NVENC:
        try:
            r = subprocess.run([FF, '-v', 'error', '-f', 'lavfi', '-i', 'color=c=gray:s=640x360:r=24:d=0.2', '-c:v', 'h264_nvenc', '-pix_fmt', 'yuv420p', '-f', 'null', '-'], capture_output=True, timeout=30, **NOWIN)
            _NVENC['ok'] = r.returncode == 0; why = (r.stderr or b'').decode('utf-8', 'replace').strip()
        except Exception as e: _NVENC['ok'] = False; why = str(e)
        if not _NVENC['ok'] and sys.platform != 'darwin': print('NVENC 試編失敗，代理檔改用軟體編碼（libx264）：%s' % ' / '.join(why.splitlines()[:2])[:300], flush=True)
    return _NVENC['ok']


def has_videotoolbox():
    if sys.platform != 'darwin': return False
    try: return 'h264_videotoolbox' in subprocess.run([FF, '-hide_banner', '-encoders'], capture_output=True, text=True, timeout=20).stdout
    except Exception: return False


def has_hevc_vt():
    if sys.platform != 'darwin': return False
    try: return 'hevc_videotoolbox' in subprocess.run([FF, '-hide_banner', '-encoders'], capture_output=True, text=True, timeout=20).stdout
    except Exception: return False


NV = has_nvenc()
ENC = (['-c:v', 'h264_nvenc', '-preset', 'p4', '-rc', 'vbr', '-b:v', '4M', '-maxrate', '6M', '-bufsize', '8M'] if NV
       else ['-c:v', 'h264_videotoolbox', '-b:v', '4M', '-maxrate', '6M', '-bufsize', '8M'] if has_videotoolbox()   # Mac：Apple 晶片硬體編碼
       else ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '23'])
ENC += ['-g', '3', '-bf', '0', '-pix_fmt', 'yuv420p']                   # U2：關鍵幀每 3 幀（拖動 47～55 → 約 60 次／秒；研究_代理檔規格spike_2026-11-28）
HW = ENC[1] == 'h264_videotoolbox'
# 代理檔規格版本（main.js 用正規式讀這一行，改規格就 +1：舊專案的代理檔會在背景自動重做；新檔名帶 _p<版本>，做好才換、舊檔不動，使用中不擋）
PROXY_VER = 4
# 檔名版本：v4（77-3）只改「比例不同／非方形像素／帶旋轉」的素材（檔名另加 fit），其他素材做出來跟 v3 一樣＝沿用 _p3 舊檔不重做。短片代理不受影響
FILE_VER = 3
# HDR（HLG／PQ）來源：Mac 用 10-bit HEVC（高光區色階 90 → 336 階）。Windows 維持 H.264 8-bit（沒有 EDR 顯示、網頁路徑吃 HEVC 要看驅動）
ENC_HDR = ['-c:v', 'hevc_videotoolbox', '-profile:v', 'main10', '-tag:v', 'hvc1', '-b:v', '4M', '-maxrate', '6M', '-bufsize', '8M', '-g', '3', '-bf', '0'] if has_hevc_vt() else None                                      # Mac：VideoToolbox 解碼＋編碼（4:2:2 10-bit 實測也能硬解）


class Prog:
    """各支 ffmpeg 的已處理秒數加總 → 「進度 N%」（每 2% 印一行）。格子檔佔最後 5%。"""
    def __init__(self, totals, grid):
        self.tot, self.done, self.lock, self.last = dict(totals), {k: 0.0 for k in totals}, threading.Lock(), -1
        self.cw = (95.0 if totals else 0.0) if grid else 100.0          # 機位都已有、只剩格子檔時，格子檔佔 100%
    def set(self, key, sec, extra=0.0):
        with self.lock:
            if key in self.done: self.done[key] = min(sec, self.tot[key])
            T = sum(self.tot.values()) or 1
            p = int(sum(self.done.values()) / T * self.cw + extra)
            if p >= self.last + 2 or (p >= 100 and self.last < 100): self.last = p; print('進度 %d%%' % min(p, 100), flush=True)
    def finish(self):
        with self.lock:
            if self.last < 100: self.last = 100; print('進度 100%', flush=True)


def run(cmd, prog=None, key=None, extra=None, base=0.0):
    """跑 ffmpeg；輸出先寫 .part.mp4 再改名（中斷留下的半截檔不會被當成「已有，沿用」）。prog 有給就用 -progress 回報進度。"""
    out = cmd[-1]; tmp = out[:-4] + '.part.mp4' if out.endswith('.mp4') else out
    full = cmd[:-1] + ['-nostats', '-progress', 'pipe:1', tmp]
    p = subprocess.Popen(full, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **NOWIN)
    err = []; th = threading.Thread(target=lambda: err.append(p.stderr.read()), daemon=True); th.start()
    for line in p.stdout:
        if prog and line.startswith(b'out_time_us='):
            try: v = int(line.split(b'=')[1]) / 1e6
            except ValueError: continue
            prog.set(key, base + v) if extra is None else prog.set(None, 0, extra(v))
    p.wait(); th.join()
    if p.returncode != 0:
        raise SystemExit('ffmpeg 失敗：%s\n%s' % (' '.join(cmd[:12]), (err[0] if err else b'').decode('utf-8', 'replace')[-600:]))
    if tmp != out: common.swap_in(tmp, out)


def dur(path):
    try: return float(subprocess.run([FP, '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', path], capture_output=True, text=True, encoding='utf-8', errors='replace', **NOWIN).stdout.strip() or 0)
    except ValueError: return 0.0


def camera_proxy(src):
    """相機機內代理：Sony 原檔 C0001.MP4 ↔ M4ROOT/SUB/C0001S03.MP4。找素材同資料夾、其下 SUB/、上一層 SUB/（原檔在 CLIP/ 時）。
    長度和原檔差超過 1 秒就不用（避免拿到別支片的代理）。回傳路徑或 None。"""
    d, stem = os.path.dirname(src), os.path.splitext(os.path.basename(src))[0]
    for cd in (d, os.path.join(d, 'SUB'), os.path.join(os.path.dirname(d), 'SUB')):
        for ext in ('.MP4', '.mp4'):
            p = os.path.join(cd, stem + 'S03' + ext)
            if os.path.isfile(p):
                ds, dp = dur(src), dur(p)
                if ds and dp and abs(ds - dp) <= 1.0: return p
                print('  %s 長度 %.1f 秒與原檔 %.1f 秒不符，不用它' % (os.path.basename(p), dp, ds), flush=True)
                return None
    return None


def hdr_of(src):
    """來源是 HLG／PQ 回 'hlg'／'pq'，否則 ''。只有 Mac 且有 hevc_videotoolbox 才會用到（ENC_HDR）。"""
    if not ENC_HDR: return ''
    try:
        t = subprocess.run([FP, '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=color_transfer', '-of', 'csv=p=0', src], capture_output=True, text=True, timeout=60, **NOWIN).stdout.strip().split(',')[0]
    except Exception: return ''
    return 'hlg' if t == 'arib-std-b67' else 'pq' if t == 'smpte2084' else ''


def need_fit(src):
    """77-3：代理檔要不要走「轉正＋等比縮放＋補黑邊」：帶旋轉資訊（scale_vt 轉不正）、非方形像素、顯示比例跟代理不同（直式／17:9）。讀不到回 False（照舊做法）。"""
    v = common.video_shape(src, FP)
    if not v: return False
    w, h, sar, rot = v
    return rot != 0 or abs(sar - 1) > 0.001 or abs(w / h - W / H) / (W / H) > 0.005


def small_enough(src):
    """素材已經夠小就不轉（P5）：H.264 4:2:0、高 ≤ 代理高度、長寬比與代理相同、幀率與專案相同、位元率 ≤ 8 Mbps、前 20 秒關鍵幀間隔 ≤ 3 幀（U2）。
    符合就只做 -c:v copy -an 重封裝（秒級），不重新編碼。回 True／False。"""
    if need_fit(src): return False
    try:
        j = json.loads(subprocess.run([FP, '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=codec_name,pix_fmt,width,height,r_frame_rate,bit_rate:format=bit_rate',
                                       '-of', 'json', src], capture_output=True, text=True, encoding='utf-8', errors='replace', **NOWIN).stdout)
        st = j['streams'][0]; n, d = st['r_frame_rate'].split('/'); fps = float(n) / float(d or 1)
        br = float(st.get('bit_rate') or j['format'].get('bit_rate') or 1e12)
        if st['codec_name'] != 'h264' or st['pix_fmt'] != 'yuv420p' or int(st['height']) > H or br > 8e6: return False
        if abs(int(st['width']) / int(st['height']) - W / H) > 0.02 or abs(fps - FPS) > 0.01: return False
        pk = subprocess.run([FP, '-v', 'error', '-select_streams', 'v:0', '-read_intervals', '%+20', '-show_entries', 'packet=pts_time,flags', '-of', 'csv=p=0', src],
                            capture_output=True, text=True, encoding='utf-8', errors='replace', **NOWIN).stdout.splitlines()
        ks = [float(x.split(',')[0]) for x in pk if ',' in x and 'K' in x.split(',')[1] and x.split(',')[0] not in ('', 'N/A')]
        return len(ks) >= 2 and max(b - a for a, b in zip(ks, ks[1:])) <= 3 / FPS + 0.01
    except Exception: return False


A_EXT = ('.gif', '.png', '.apng', '.webp', '.mov', '.webm', '.mkv')        # 可能帶透明／是動圖的副檔名（其他格式不花時間判斷）
OV_PLAY = ('h264', 'hevc', 'vp8', 'vp9', 'av1')                       # 網頁 <video> 解得了的（desktop/reel/monitor.js OV_PLAY 同一份）
OV_ENC_HEVC = ['-c:v', 'hevc_videotoolbox', '-tag:v', 'hvc1', '-b:v', '4M', '-g', '12', '-bf', '0', '-f', 'mov']   # alpha1（D2）：Mac 疊加代理
OV_ENC = ['-c:v', 'libvpx-vp9', '-deadline', 'realtime', '-cpu-used', '8', '-row-mt', '1', '-crf', '30', '-b:v', '0', '-g', '12', '-auto-alt-ref', '0', '-f', 'webm']


def ov_probe(ab):
    """(codec, 有沒有 alpha, 旋轉度數)。alpha 看 pix_fmt（yuva／rgba／argb／ya…；ProRes 4444 是 yuva444p10le）。"""
    try:
        j = json.loads(subprocess.run([FP, '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=codec_name,pix_fmt:stream_tags=rotate:stream_side_data=rotation', '-of', 'json', ab], capture_output=True, timeout=60).stdout or b'{}')
        v = (j.get('streams') or [{}])[0]
    except Exception: return '', False, 0
    pf = (v.get('pix_fmt') or '').lower(); rot = 0
    try: rot = int(float((v.get('tags') or {}).get('rotate') or 0))
    except ValueError: rot = 0
    for sd in v.get('side_data_list') or []:
        if 'rotation' in sd:
            try: rot = int(float(sd['rotation']))
            except (TypeError, ValueError): pass
    return (v.get('codec_name') or '').lower(), pf.startswith(('yuva', 'rgba', 'argb', 'bgra', 'abgr', 'ya', 'gbrap', 'pal8')), rot % 360


def pf_ok(ab):
    """網頁解得了的像素格式（4:2:0 8／10 bit；4:2:2、4:4:4 的 HEVC／H.264 Chromium 不解）。"""
    try: pf = subprocess.run([FP, '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=pix_fmt', '-of', 'csv=p=0', ab], capture_output=True, text=True, timeout=60).stdout.strip()
    except Exception: return True
    return pf in ('yuv420p', 'yuvj420p', 'yuv420p10le', 'nv12', 'p010le', '')


def ov_ext():
    """疊加代理副檔名（D2）：Mac 有 hevc_videotoolbox＝HEVC with Alpha（.ov.mov；Chromium 走 VideoToolbox 硬解，5 層 seek p90 ~18 ms）；其他＝VP9（.ov.webm）。"""
    return '.ov.mov' if sys.platform == 'darwin' and has_hevc_vt() else '.ov.webm'


def ov_todo(rd, files, ids, talk_px=()):
    """疊加軌用到、網頁解不了（或有旋轉、有透明、是動圖）的素材 → 疊加代理工作清單。透明／動圖的判斷＝reel_data.alpha_info（alpha1）。"""
    try:
        import reel_data, reel_layers
        used = {x.get('media') for x in reel_layers.load_layers(PROJ).get('items') or []}
    except Exception: return []
    out = []; ext = ov_ext()
    for rel, ab, kind in files:
        mid = reel_data.media_id(rel)
        if mid not in used or (ids and mid not in ids): continue
        o = os.path.join(rd, mid + ext)
        if os.path.exists(o) and os.path.getsize(o) > 0: continue                # alphafix Y4：只認本平台的副檔名（Mac 做的 .ov.mov＝HEVC alpha，Windows Chromium 解不了）
        ai = reel_data.alpha_cached(PROJ, spec, ab, kind, FP, FF)
        if kind != 'video' and not ai['anim']: continue                   # 照片：網頁直接畫（動圖除外）
        codec, _a, rot = ov_probe(ab); alpha = ai['alpha']
        if not alpha and not ai['anim'] and (os.path.exists(os.path.join(rd, mid + '.mp4')) or os.path.normcase(os.path.abspath(ab)) in talk_px or (codec in OV_PLAY and not rot and pf_ok(ab))): continue   # 沒透明：一般代理（短片／訪談）已有就用它；網頁解得了也不用做
        out.append({'key': mid + '.ov', 'source': rel, '_in': ab, '_out': o, 'hw': False, 'ov': True, 'alpha': alpha, 'dec': reel_data.vpx_dec(codec, alpha, FF)})
    return out


# ---------- proxy2（2026-11-30 作者：Mac 短片代理全做、分兩階段）----------
# 「旁路代理」＝只給監視器的溶接第二路（W／B）與拖動切代理用，主路停格照播原檔。檔案跟一般短片代理同處，proxywhy.json 記做的原因（bg＝旁路；reel_data 看到 bg 回 sproxy 不回 proxy）。
# 階段一（--seg）：時間軸用到的段落（入出點前後各 SEG_PAD 秒）→ seg/<id>_<起毫秒>_<迄毫秒>.mp4＋segs.json（a＝實際第一格的原檔秒）；短的素材（≤ SEG_WHOLE_S）或段落蓋過六成＝整支。
# 階段二（--bg）：其餘影片整支、一次一支；長檔（> LONG_S）切 CHUNK_S 一塊（bg/<id>/cNNN.mp4，做完一塊留一塊＝可續做），全好再 -c copy 接起來。
# 兩階段都是只有畫面（-an）；剩餘空間 < DISK_MIN_GB 就停（印「磁碟空間不足」）。量測見 內部開發報告。
SEG_PAD, SEG_WHOLE_S, LONG_S, CHUNK_S, DISK_MIN_GB = 3.0, 60.0, 180.0, 120.0, 10.0


def free_gb(p):
    try: import shutil; return shutil.disk_usage(p).free / 2**30
    except Exception: return 1e9


def disk_low(p):
    v = float(os.environ.get('EDITDESK_PX_FREE_GB') or free_gb(p))   # 測試可用環境變數假裝磁碟快滿
    return v < DISK_MIN_GB


class DiskLow(Exception): pass


def vinfo(ab):
    """(寬, 高, 長度秒, 起始秒) 轉正前的編碼尺寸。"""
    try:
        j = json.loads(subprocess.run([FP, '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=width,height:format=duration,start_time', '-of', 'json', ab], capture_output=True, timeout=60, **NOWIN).stdout or b'{}')
        s = (j.get('streams') or [{}])[0]; f = j.get('format') or {}
        return int(s.get('width') or 0), int(s.get('height') or 0), float(f.get('duration') or 0), float(f.get('start_time') or 0)
    except Exception: return 0, 0, 0.0, 0.0


def first_frame_at(ab, t, st=0.0):
    """原檔裡第一個 pts ≥ t 的畫格（相對檔頭，＝mpv／ffmpeg -ss 的秒）。片段代理從這一格開始；找不到回 t。"""
    if t <= 0: return 0.0
    try:
        o = subprocess.run([FP, '-v', 'error', '-select_streams', 'v:0', '-read_intervals', '%.3f%%%.3f' % (max(0.0, t - 0.5 + st), t + 3.0 + st), '-show_entries', 'packet=pts_time', '-of', 'csv=p=0', ab],
                           capture_output=True, text=True, timeout=60, **NOWIN).stdout.split()
        ps = sorted(float(x.strip(',')) - st for x in o if x.strip(',') not in ('', 'N/A'))
        for p in ps:
            if p >= t - 1e-4: return round(p, 6)
    except Exception: pass
    return t


def used_ranges(spec_files):
    """時間軸（story.json V1＋layers.json 疊加軌）用到的原檔秒區間 → {media_id: [[a, b], …]}（前後各加 SEG_PAD、重疊合併）。"""
    import reel_data, reel_layers
    try:
        j = common.load_json(common.rpath(PROJ, 'story.json')); st = j.get('story', []) if isinstance(j, dict) else j
    except Exception: st = []
    try: its = reel_layers.load_layers(PROJ).get('items') or []
    except Exception: its = []
    R = {}
    for c in list(st) + list(its):
        try: a, b = float(c.get('in_s') or 0), float(c.get('out_s'))
        except (TypeError, ValueError): continue
        if c.get('media') and b > a: R.setdefault(c['media'], []).append([max(0.0, a - SEG_PAD), b + SEG_PAD])
    for k, v in R.items():
        v.sort(); out = []
        for a, b in v:
            if out and a <= out[-1][1] + 1.0: out[-1][1] = max(out[-1][1], b)
            else: out.append([a, b])
        R[k] = out
    return R


def side_cmd(c, ss=None, t=None):
    """旁路代理的 ffmpeg 指令（只有畫面）。Mac 能硬解、沒旋轉、不是 HDR／透明／動圖＝解碼＋縮圖＋編碼都在 GPU（scale_vt；CPU 約降 12 倍）；
    有旋轉中繼資料（手機直拍）scale_vt 轉不正，照舊硬解＋CPU 縮圖（autorotate）。回 (主要指令, 退路指令)。"""
    cut = (['-ss', '%.4f' % ss] if ss is not None else []) + (['-t', '%.4f' % t] if t is not None else [])
    lim = ['-t', str(LIMIT)] if LIMIT and t is None else []
    vf = "scale='if(gte(iw,ih),trunc(min(960,iw)/2)*2,-2)':'if(gte(iw,ih),-2,trunc(min(960,ih)/2)*2)'"
    venc = [x for x in ENC if x not in ('-pix_fmt', 'yuv420p')]
    hdr = c.get('hdr') and ENC_HDR
    tail = ['-map', '0:v:0', '-an', '-fps_mode', 'passthrough']
    cpu = [FF, '-v', 'error', '-y'] + (['-hwaccel', 'videotoolbox'] if sys.platform == 'darwin' and c.get('hw') is not False else []) + cut + lim + ['-i', c['_in']] + tail + ['-vf', vf] + ((ENC_HDR + ['-pix_fmt', 'yuv420p10le']) if hdr else (venc + ['-pix_fmt', 'yuv420p'])) + [c['_out']]
    w, h = c.get('wh') or (0, 0)
    if sys.platform == 'darwin' and c.get('hw') is not False and not c.get('rot') and not hdr and w > 0 and h > 0:
        sw, sh = (min(960, w), int(round(min(960, w) * h / w / 2)) * 2) if w >= h else (int(round(min(960, h) * w / h / 2)) * 2, min(960, h))
        gpu = [FF, '-v', 'error', '-y', '-hwaccel', 'videotoolbox', '-hwaccel_output_format', 'videotoolbox_vld'] + cut + lim + ['-i', c['_in']] + tail + ['-vf', 'scale_vt=%d:%d' % (sw, sh)] + venc + [c['_out']]
        return gpu, cpu
    return cpu, None


def segs_load(rd):
    """segs.json＝{media_id: [{f（seg/ 下檔名）, a（第一格原檔秒）, b}]}；檔案不見的條目丟掉。"""
    try: j = common.load_json(os.path.join(rd, 'segs.json'))
    except Exception: j = {}
    return {k: [x for x in v if os.path.exists(os.path.join(rd, 'seg', x.get('f', '')))] for k, v in (j or {}).items() if isinstance(v, list)}


def segs_save(rd, S):
    try:
        tmp = os.path.join(rd, 'segs.json.part'); json.dump({k: v for k, v in S.items() if v}, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1); os.replace(tmp, os.path.join(rd, 'segs.json'))
    except OSError: pass


def segs_drop(rd, S, mid):
    """這支整支代理好了：片段代理用不到了，刪掉。"""
    for x in S.pop(mid, []) or []:
        try: os.remove(os.path.join(rd, 'seg', x['f']))
        except OSError: pass


def side_todo(rd, vids):
    """proxy2：Mac 旁路代理工作清單。--seg＝階段一（時間軸用到的段落／短素材整支）；--bg＝階段二（其餘整支，長檔分塊）。"""
    SEG, BG = '--seg' in args, '--bg' in args
    if sys.platform != 'darwin' or not (SEG or BG) or not vids: return []
    S = segs_load(rd); R = used_ranges(None); out = []
    gone = [k for k in S if os.path.exists(os.path.join(rd, k + '.mp4'))]      # 整支已經有了（例如上次做完沒清到）：片段刪掉
    for k in gone: segs_drop(rd, S, k)
    if gone: segs_save(rd, S)
    for c in vids:
        mid = c['mid']; w, h, d, st = vinfo(c['_in']); rot = ov_probe(c['_in'])[2]
        if d <= 0: continue
        c.update(wh=(w, h), rot=rot, dur=d, st=st)
        rr = [[max(0.0, a), min(d, b)] for a, b in R.get(mid, []) if min(d, b) - max(0.0, a) > 0.05]
        whole = d <= SEG_WHOLE_S or (rr and sum(b - a for a, b in rr) >= 0.6 * d)
        if SEG and rr and not whole:                                          # 階段一：片段（已經有片段蓋住的不重做）
            have = S.get(mid, [])
            for a, b in rr:
                if any(x['a'] <= a + 0.05 and x['b'] >= b - 0.05 for x in have): continue
                a0 = first_frame_at(c['_in'], a, st)
                f = '%s_%d_%d.mp4' % (mid, round(a0 * 1000), round(b * 1000))
                out.append(dict(c, key='%s@%d' % (mid, round(a0 * 1000)), seg=True, a=a0, b=b, _len=max(0.05, b - a0), _out=os.path.join(rd, 'seg', f), segf=f))
        elif (SEG and rr) or BG:                                              # 階段一的短素材／蓋過六成，或階段二：整支
            out.append(dict(c, _len=d, used=bool(rr), chunk=BG and d > LONG_S))
    if BG: out.sort(key=lambda c: (not c.get('used'), c.get('_len', 0)))      # 階段二：時間軸用到的先、短的先
    return out


def reel_main():
    """短片代理（2026-11-18 作者 #6／#7）：<專案>/reel/proxy/<media_id>.mp4（reel_data 看到就自動改用，頁面背景重讀時就地換）。
    --auto：只做需要的（common.proxy_need：Windows 全部影片；Mac 預設不做，只做硬解沒吃到的；--all＝系統設定「短片也做代理」）。
    沒有 --auto（手動）：全部影片都做。--ids a,b：只看這幾支（剛加入的素材）。已存在且非空就跳過（可續跑）。
    格式：長邊 960（不放大）、依旋轉轉正、保留原時間戳（手機 VFR 不重取樣）、帶聲音 AAC、關鍵幀每 12 幀（拖動不卡）。
    硬解檢查結果快取在 reel/proxy/hwdec.json（{rel: {key: 大小:修改秒, ok, by}}；監視器發現 hwdec-current 不是 videotoolbox 也會寫 ok:false）。
    輸出行：「需要 N 支：id,…」「代理 <id> 完成」「進度 N%」「完成」。
    疊加代理（N2，A5 設計 §3-4／V4）：放進 V2 以上疊加軌（layers.json）的影片，若網頁 <video> 解不了（不是 H.264／HEVC／VP8／VP9／AV1，例如 ProRes 4444、DNxHD、qtrle）
    或帶旋轉中繼資料，另做 <id>.ov.webm（VP9；來源有 alpha＝yuva420p 保留透明；轉正、長邊 960、關鍵幀每 12 幀），監視器 WebGL 合成器用它。
    不管 --auto／proxy_need（監視器一定要）；輸出不用它（輸出讀原檔）。代理 id 印成 <id>.ov。"""
    import reel_data
    rd = common.rpath(PROJ, 'proxy'); os.makedirs(rd, exist_ok=True)
    files, _ = reel_data.list_files(spec)
    ids = {x for x in (opt('--ids', '') or '').split(',') if x}
    auto, force = '--auto' in args, '--all' in args
    hpath = os.path.join(rd, 'hwdec.json')
    try: hwc = common.load_json(hpath)
    except Exception: hwc = {}
    try: talk_px = {os.path.normcase(os.path.abspath(os.path.join(common.media_dir(spec), c.get('source', ''))))                    # 訪談流程已做過代理的機位（reel_data 會優先用它）
                    for c in common.load_json(common.shared_path(PROJ, 'proxy', 'proxies.json')).get('cams', []) if c.get('proxy') and os.path.exists(common.shared_path(PROJ, c['proxy']))}
    except Exception: talk_px = set()
    spath = os.path.join(rd, 'proxyspec.json')                                  # {media_id: '<版本>:<hlg|pq|sdr>'}：沒記＝舊規格（U2 之前），背景重做
    try: spec_map = common.load_json(spath)
    except Exception: spec_map = {}
    hw_dirty = False; todo = []; why = {}; redo_n = 0
    wpath = os.path.join(rd, 'proxywhy.json')                                   # proxy2：{media_id: 做的原因}；bg＝旁路代理（Mac 主路不播）
    try: whymap = common.load_json(wpath)
    except Exception: whymap = {}
    w_dirty = False; vids = []                                                  # vids：沒有整支代理、也不在這輪「需要」清單的影片（階段一／二的候選）
    amap = {}                                                                   # alpha1：{mid: alpha_info}（透明／動圖；只看可能是的格式）
    for rel, ab, kind in files:
        mid = reel_data.media_id(rel)
        if (ids and mid not in ids): continue
        ext = os.path.splitext(ab)[1].lower()
        if ext in A_EXT:                                                        # alphafix R2／Y1：透明／動圖的判斷跟硬解無關、新做與重做同一份（先查 reel_data 快取）
            ai = reel_data.alpha_cached(PROJ, spec, ab, kind, FP, FF)
            if ai.get('alpha') or ai.get('anim'): amap[mid] = ai
        if kind == 'image':
            if not amap.get(mid, {}).get('anim'): continue
            kind = 'video'                                                      # 動圖放 V1：mpv EDL 不吃 GIF／WebP 動圖的 seek → 一律做代理
        if kind != 'video': continue
        if os.path.normcase(os.path.abspath(ab)) in talk_px: continue
        out = os.path.join(rd, mid + '.mp4')
        va = bool(amap.get(mid, {}).get('alpha'))
        hdr = hdr_of(ab); tag = '%d:%s' % (FILE_VER, hdr or 'sdr') + (':a' if va else '')   # alphafix R2：透明素材多 :a（alpha1 前做的沒補黑代理＝規格不同 → 自動重做）
        v1 = {'v1a': va, 'dec': reel_data.vpx_dec(ov_probe(ab)[0], va, FF) if va else []}   # 透明素材的 V1 代理＝疊黑底（同輸出）；透明 WebM 用 libvpx 解
        if os.path.exists(out) and os.path.getsize(out) > 0:
            w0 = whymap.get(mid)
            if sys.platform == 'darwin' and w0 in ('bg', 'setting'):            # proxy2：系統設定「短片也做代理」開＝旁路代理升格給主路；關＝退回旁路（硬解不了的那支照舊給主路）
                w1 = 'setting' if force else ('no_hw' if (hwc.get(rel) or {}).get('ok') is False else 'bg')
                if w1 != w0: whymap[mid] = w1; w_dirty = True
            if spec_map.get(mid) == tag: continue                              # 已有代理、規格是新的：照用
            todo.append(dict(v1, key=mid, source=rel, _in=ab, _out=out, hw=False if va else None, redo=True, hdr=hdr, tag=tag, side=whymap.get(mid) == 'bg', why=whymap.get(mid))); redo_n += 1; continue   # 舊規格：就地重做（.part 做好才換，舊檔做的期間照用）
        hw = None
        if sys.platform == 'darwin':
            try: key = '%d:%d' % (os.path.getsize(ab), int(os.path.getmtime(ab)))
            except OSError: continue
            c = hwc.get(rel) or {}
            if c.get('key') == key and c.get('ok') is not None: hw = c['ok']
            elif auto and not force:
                hw, by = common.hw_decode_check(ab, tools); hwc[rel] = {'key': key, 'ok': hw, 'by': by}; hw_dirty = True
        need, r = common.proxy_need(sys.platform, 'reel', hw_ok=hw, force=force) if auto else (True, 'manual')
        if amap.get(mid, {}).get('anim'): need, r = True, 'anim'
        elif va and ext == '.webm': need, r = True, 'alpha'                   # 透明 WebM 放 V1：mpv 用內建 VP9／VP8 解碼器（不解 alpha）＝露出藏的顏色 → 一律做疊黑底的代理
        why[mid] = r
        if need: todo.append(dict(v1, key=mid, source=rel, _in=ab, _out=out, hw=False if mid in amap else hw, hdr=hdr, tag=tag, why=r))   # 透明／動圖：一律軟解（VideoToolbox 解 HEVC alpha 會失敗、解 ProRes 4444 丟 alpha）
        elif not va: vids.append(dict(key=mid, mid=mid, source=rel, _in=ab, _out=out, hw=hw, hdr=hdr, tag=tag, side=True, why='bg'))
    if hw_dirty:
        try: json.dump(hwc, open(hpath, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        except OSError: pass
    todo += side_todo(rd, vids)
    if w_dirty:
        try: json.dump(whymap, open(wpath, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        except OSError: pass
    todo += ov_todo(rd, files, ids, talk_px)
    if redo_n: print('重做代理 %d 支（規格更新 v%d）' % (redo_n, PROXY_VER), flush=True)
    print('需要 %d 支：%s' % (len(todo), ','.join(dict.fromkeys(c.get('mid') or c['key'] for c in todo))), flush=True)
    if not todo: print('完成', flush=True); return
    prog = Prog({c['key']: (c.get('_len') or LIMIT or dur(c['_in']) or 1.0) for c in todo}, False)
    SS = segs_load(rd); stop = []                                               # proxy2：片段表（worker 共用，ql 保護）；stop＝磁碟不足就不再開新工作
    lim = ['-t', str(LIMIT)] if LIMIT else []
    vf = "scale='if(gte(iw,ih),trunc(min(960,iw)/2)*2,-2)':'if(gte(iw,ih),-2,trunc(min(960,ih)/2)*2)'"
    venc = [x for x in ENC if x not in ('-pix_fmt', 'yuv420p')] + ['-pix_fmt', 'yuv420p']
    venc_hdr = ENC_HDR + ['-pix_fmt', 'yuv420p10le'] if ENC_HDR else None
    def side(c):                                                            # proxy2：旁路代理（只有畫面；GPU 縮圖優先、失敗退 CPU）
        t1 = time.time()
        def go(o, ss=None, t=None, base=0.0):
            cc = dict(c, _out=o); a, b = side_cmd(cc, ss, t)
            try: run(a, prog, c['key'], base=base)
            except SystemExit as e:
                if not b: raise
                print('  %s GPU 縮圖失敗，改 CPU：%s' % (c['source'], str(e)[:120]), flush=True); run(b, prog, c['key'], base=base)
        if c.get('seg'):
            os.makedirs(os.path.dirname(c['_out']), exist_ok=True)
            go(c['_out'], max(0.0, c['a'] - 0.002) if c['a'] > 0 else None, c['_len']); return time.time() - t1
        if not c.get('chunk'): go(c['_out']); return time.time() - t1
        cd = os.path.join(rd, 'bg', c['mid']); os.makedirs(cd, exist_ok=True); n = int(c['dur'] // CHUNK_S) + (1 if c['dur'] % CHUNK_S > 0.05 else 0); parts = []
        bd = {}                                                             # 塊界＝k×CHUNK_S 之後第一個畫格的原檔秒（整數秒切＝非整數幀率會在塊界多一格，90 分鐘 23.976p 實測多 38 格、尾端漂 1.6 秒）
        fb = lambda k: 0.0 if k <= 0 else bd.setdefault(k, first_frame_at(c['_in'], k * CHUNK_S, c.get('st', 0.0)))
        for k in range(n):                                                  # 長檔分塊：做好一塊留一塊（App 關掉再開從下一塊續做）
            o = os.path.join(cd, 'c%03d.mp4' % k); parts.append(o)
            if os.path.exists(o) and os.path.getsize(o) > 0: prog.set(c['key'], (k + 1) * CHUNK_S); continue
            if disk_low(rd): raise DiskLow()
            a0 = fb(k); go(o, a0 - 0.002 if k else None, (fb(k + 1) - a0 - 0.002) if k < n - 1 else None, base=k * CHUNK_S)   # 這塊＝[塊界 k, 塊界 k+1) 的畫格
        lst = os.path.join(cd, 'list.txt'); open(lst, 'w', encoding='utf-8').write(''.join("file '%s'\n" % os.path.basename(x).replace("'", "'\\''") for x in parts))
        run([FF, '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', lst, '-c', 'copy', '-movflags', '+faststart', c['_out']])
        import shutil; shutil.rmtree(cd, ignore_errors=True)
        return time.time() - t1
    def one(c):
        if c.get('side'): return side(c)
        t1 = time.time()
        if c.get('ov'):                                                     # 疊加代理：Mac HEVC with Alpha／其他 VP9（有 alpha 保留），先寫 .part 再改名（半成品不會被當成做好）；來源一律軟解（HEVC alpha 用 VideoToolbox 解會失敗）
            mov = c['_out'].endswith('.mov'); tmp = c['_out'][:-4 if mov else -5] + ('.part.mov' if mov else '.part.webm')
            enc = (OV_ENC_HEVC + (['-alpha_quality', '0.75'] if c['alpha'] else [])) if mov else OV_ENC
            pf = ('bgra' if c['alpha'] else 'nv12') if mov else ('yuva420p' if c['alpha'] else 'yuv420p')
            run([FF, '-v', 'error', '-y'] + lim + c.get('dec', []) + ['-i', c['_in'], '-map', '0:v:0', '-an', '-vf', vf + ',format=' + pf, '-fps_mode', 'passthrough']
                + enc + [tmp], prog, c['key']); os.replace(tmp, c['_out']); return time.time() - t1
        base = lim + c.get('dec', []) + ['-i', c['_in'], '-map', '0:v:0', '-map', '0:a:0?', '-vf', ('premultiply=inplace=1,' if c.get('v1a') else '') + vf, '-fps_mode', 'passthrough'] + (venc_hdr if c.get('hdr') and venc_hdr else venc) + ['-c:a', 'aac', '-b:a', '160k', c['_out']]   # alpha1：透明素材的 V1 代理＝疊黑底（同輸出）
        if sys.platform == 'darwin' and c['hw'] is not False:               # 能硬解就硬解（解出來下載回 CPU 縮圖、轉正）；失敗退回軟解
            try: run([FF, '-v', 'error', '-y', '-hwaccel', 'videotoolbox'] + base, prog, c['key']); return time.time() - t1
            except SystemExit as e: print('  %s 硬解失敗，改軟解：%s' % (c['source'], str(e)[:120]), flush=True)
        run([FF, '-v', 'error', '-y'] + base, prog, c['key']); return time.time() - t1
    errs = []; ql = threading.Lock(); q = list(todo)
    def worker():
        while True:
            with ql:
                if not q or stop: return
                c = q.pop(0)
            if c.get('side') and disk_low(rd):                                  # proxy2：剩餘空間 < 10 GB 不開新的
                with ql: stop.append(1)
                return
            try:
                sec = one(c); prog.set(c['key'], prog.tot[c['key']])
                with ql:
                    if c.get('seg'): SS.setdefault(c['mid'], []).append({'f': c['segf'], 'a': c['a'], 'b': c['b']}); segs_save(rd, SS)
                    else:
                        if c.get('tag'): spec_map[c['key']] = c['tag']; json.dump(spec_map, open(spath, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
                        if c.get('why') and not c.get('ov'):
                            whymap[c['key']] = c['why']; json.dump(whymap, open(wpath, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
                            if c['key'] in SS: segs_drop(rd, SS, c['key']); segs_save(rd, SS)   # 整支好了：片段刪掉
                print('代理 %s 完成（%s，%d 秒）' % (c.get('mid') or c['key'], c['source'], sec), flush=True)
            except DiskLow:
                with ql: stop.append(1)
            except SystemExit as e: errs.append(str(e))
            except Exception as e: errs.append('%s：%r' % (c['source'], e))
    ths = [threading.Thread(target=worker, daemon=True) for _ in range(1 if '--bg' in args else jobs_for(len(todo)))]   # proxy2：階段二同時只做 1 支（長檔不搶）
    for t in ths: t.start()
    for t in ths: t.join()
    if stop: print('磁碟空間不足（剩 %.1f GB，低於 %d GB），背景代理暫停' % (float(os.environ.get('EDITDESK_PX_FREE_GB') or free_gb(rd)), DISK_MIN_GB), flush=True); return
    prog.finish()
    if errs: raise SystemExit('\n'.join(errs))
    print('完成', flush=True)


# 機位：podcast.speakers[].camera（偏移 camera_offset_s）＋ wide.camera（offset_s）
pc = spec.get('podcast', {}); cams = []
for g in common.cam_groups(pc):                                      # 同一台拍多人（講話者2＋講話者3）只做一個代理檔
    cams.append({'key': g['key'], 'label': g['label'], 'source': g['source'], 'offset_s': g['offset_s']})
if (pc.get('wide') or {}).get('camera'): cams.append({'key': 'wide', 'label': '全景', 'source': pc['wide']['camera'], 'offset_s': float(pc['wide'].get('offset_s', 0))})
if '--reel' in args: reel_main(); sys.exit(0)
if not cams: sys.exit('project.json 沒有攝影機（podcast.speakers[].camera／podcast.wide.camera）')
MORE_RUN = '--more' in args                                             # perf77：第二階段＝只做續錄檔的代理（more_main；主檔的代理要先做好）
try: OLD_VER = int(common.load_json(os.path.join(OUTD, 'proxies.json')).get('spec') or 1) if os.path.exists(os.path.join(OUTD, 'proxies.json')) else None
except Exception: OLD_VER = 1
STALE = OLD_VER is not None and OLD_VER != PROXY_VER                     # 舊規格的代理檔：用新檔名重做，做好才換（proxies.json 最後才改，期間照舊使用）
if '--auto' in args and not STALE:                                    # 背景佇列：Mac 單機訪談可硬解原檔，不做（2026-11-18 #6）
    need, why = common.proxy_need(sys.platform, 'talk', len(cams))
    if not need: print('不需要代理（%s）' % why, flush=True); sys.exit(0)

t0 = time.time(); info = {'spec': PROXY_VER, 'height': H, 'width': W, 'fps': [FPS_N, FPS_D], 'cams': [], 'grid': None, 'limit_s': LIMIT or None}
GRID = '--no-grid' not in args
if not MORE_RUN: print('代理檔 %d×%d，%d 台（同時 %d 支），編碼 %s%s' % (W, H, len(cams), jobs_for(len(cams)), ENC[1], '（測試：前 %.0f 秒）' % LIMIT if LIMIT else ''), flush=True)
if STALE and not MORE_RUN: print('代理檔規格更新（v%s → v%d），背景重做，做好才換' % (OLD_VER, PROXY_VER), flush=True)

def plan(c, todo):
    """這支素材的代理要不要做、怎麼做（主檔與續錄檔共用）：設 c['_out']／'_fit'／'_in'…；要做的加進 todo。"""
    src = os.path.join(media, c['source'])                             # 檔名＋完整路徑雜湊：兩台都有 C0001.MP4 不共用同一個代理檔（稽核 #10；舊的 <檔名>.mp4 不再沿用 → 重建）
    c['_fit'] = need_fit(src)
    c['_out'] = os.path.join(OUTD, '%s_%s_p%d%s.mp4' % (os.path.splitext(os.path.basename(c['source']))[0], hashlib.sha1(os.path.normcase(os.path.abspath(src)).replace('\\', '/').encode('utf-8')).hexdigest()[:8], FILE_VER, 'fit' if c['_fit'] else ''))   # _p<檔名版本>：規格變了檔名就變，舊檔不被覆蓋（Windows 開著也換得掉）
    if os.path.exists(c['_out']) and os.path.getsize(c['_out']) > 0: print('  %s 已有，沿用' % os.path.basename(c['_out']), flush=True); return
    if any(t['_out'] == c['_out'] for t in todo): return                  # 全景與特寫指到同一個檔：只做一次（同時跑會搶同一個 .part）
    if small_enough(src): c['_in'], c['_campx'], c['_copy'] = src, False, True; print('  %s 已經夠小（H.264 ≤%dp、關鍵幀夠密），只重封裝不轉檔' % (c['source'], H), flush=True); todo.append(c); return
    cp = None if c['_fit'] else camera_proxy(src)      # 77-3：要補邊／轉正的一律解原檔（機內代理不帶旋轉資訊）
    if cp: print('  %s 用相機代理 %s（不解 4K 原檔）' % (c['source'], os.path.relpath(cp, media)), flush=True)
    c['_in'], c['_campx'] = cp or src, bool(cp)
    c['_hdr'] = hdr_of(src)                                              # 原檔的色彩傳輸（相機代理是 SDR 轉出的，看原檔）
    todo.append(c)


todo = []
for c in ([] if MORE_RUN else cams): plan(c, todo)
prog = Prog({c['key']: (LIMIT or dur(c['_in']) or 1.0) for c in todo}, GRID)


def make(c):
    src, out, t1 = c['_in'], c['_out'], time.time()
    lim = ['-t', str(LIMIT)] if LIMIT else []
    if c.get('_copy'): run([FF, '-v', 'error', '-y'] + lim + ['-i', src, '-map', '0:v:0', '-c:v', 'copy', '-an', '-movflags', '+faststart', out], prog, c['key']); return c, time.time() - t1
    fit = c.get('_fit')                                                    # 77-3：走軟體濾鏡（ffmpeg 會先依旋轉資訊轉正）、等比補邊、方形像素
    vf = ['-vf', ('%s,%s,setsar=1,fps=%d/%d' % (common.fit_scale_vf(W, H), common.fit_pad_vf(W, H), FPS_N, FPS_D)) if fit else 'scale=%d:%d,fps=%d/%d' % (W, H, FPS_N, FPS_D), '-an']
    hdr = bool(c.get('_hdr')) and ENC_HDR is not None
    enc = ENC_HDR + ['-pix_fmt', 'yuv420p10le'] if hdr else ENC
    if hdr and not fit:                                                # HDR 來源（Mac）：單輸出 10-bit HEVC，不出格子小格（格子檔退回用代理檔縮）
        print('  %s 是 %s，代理檔用 10-bit HEVC' % (c['source'], c['_hdr'].upper()), flush=True)
        hw = [FF, '-v', 'error', '-y', '-hwaccel', 'videotoolbox', '-hwaccel_output_format', 'videotoolbox_vld'] + lim + ['-i', src, '-vf', 'scale_vt=%d:%d,fps=%d/%d' % (W, H, FPS_N, FPS_D), '-an'] + ENC_HDR + [out]
        try: run(hw, prog, c['key']); return c, time.time() - t1
        except SystemExit as e: print('  GPU 縮圖失敗，改軟體：', str(e)[:120], flush=True)
    elif not hdr and not fit and ENC[1] == 'h264_videotoolbox':                # Mac：解碼＋縮圖＋編碼全在 GPU（4K HEVC 約快 1.7 倍、CPU 幾乎不用）；不支援的格式退回軟體縮圖
        # 同一次解碼順便再出一支 1/4 面積的「格子檔格」（<代理>.cell.mp4，480×270）：2×2 格子檔直接用它，不必再解 3 支 540p＋軟體縮圖（P5：格子檔 64→29 秒）
        cell, cellp = out[:-4] + '.cell.mp4', out[:-4] + '.cell.part.mp4'
        fc = '[0:v]fps=%d/%d,scale_vt=%d:%d,split=2[a][b];[b]scale_vt=%d:%d[c]' % (FPS_N, FPS_D, W, H, W // 2, H // 2)
        venc = [x for x in ENC if x not in ('-pix_fmt', 'yuv420p')]
        hw = [FF, '-v', 'error', '-y', '-hwaccel', 'videotoolbox', '-hwaccel_output_format', 'videotoolbox_vld'] + lim + ['-i', src, '-filter_complex', fc,
              '-map', '[c]', '-an', '-f', 'mp4'] + [x for x in venc if x not in ('-b:v', '4M', '-maxrate', '6M', '-bufsize', '8M')] + ['-b:v', '1M', cellp] + ['-map', '[a]', '-an'] + venc + [out]
        try:
            run(hw, prog, c['key']); hw = None
            try: os.replace(cellp, cell)
            except OSError: pass
        except SystemExit as e:
            print('  GPU 縮圖失敗，改軟體：', str(e)[:120], flush=True)
            for f in (cellp, cell):
                try: os.remove(f)
                except OSError: pass
            hw = [FF, '-v', 'error', '-y', '-hwaccel', 'videotoolbox', '-hwaccel_output_format', 'videotoolbox_vld'] + lim + ['-i', src, '-vf', 'scale_vt=%d:%d,fps=%d/%d' % (W, H, FPS_N, FPS_D), '-an'] + venc + [out]   # 沒格子檔、單輸出再試一次
            try: run(hw, prog, c['key']); hw = None
            except SystemExit as e2: print('  GPU 縮圖失敗，改軟體：', str(e2)[:120], flush=True)
        if hw is None: return c, time.time() - t1
    dec = (['-hwaccel', 'cuda'] if NV else []) if c['_campx'] else ['-skip_loop_filter', 'all']   # 相機代理（H.264 4:2:0）NVDEC 解；4K 原檔 CPU 解、跳過迴路濾波
    if fit and sys.platform == 'darwin': dec = ['-hwaccel', 'videotoolbox']   # 只用硬體解碼（影格回系統記憶體，旋轉照轉）
    run([FF, '-v', 'error', '-y'] + dec + lim + ['-i', src] + vf + enc + [out], prog, c['key'])
    return c, time.time() - t1


def more_main():
    """perf77 第二階段：同一台攝影機的續錄檔（podcast.cameras[] role=more、已經對上位置的）各做一支代理檔，記在 proxies.json 的 more[]：
    {source, of＝主檔, proxy, duration_s, sig＝素材簽章}；做不出來＝proxy 空＋error，素材沒換就不再試（不會每次開專案都重來）。
    以前只做每台的第一支：每台重開過幾次的節目，重開之後的部分在編輯器裡一直播 4K 原檔（跳一個剪點約 0.7 秒，代理檔 0.1 秒）。
    不動 cams／grid；每做好一支就寫回 proxies.json（中途關掉專案，做好的下次直接用）。App 在主檔做完後接著排這一件（main.js talkmore）。"""
    global prog
    pj = os.path.join(OUTD, 'proxies.json')
    if LIMIT or not os.path.exists(pj): print('不需要代理（%s）' % ('測試模式不做續錄檔' if LIMIT else '主檔的代理還沒做'), flush=True); return
    more = common.cam_more(pc); want = []
    for c in cams:
        for m in more.get(c['source'], []):
            if m.get('offset_s') is None or any(w['source'] == m['file'] for w in want): continue      # 還沒對上位置的不在時間軸上，先不做
            want.append({'key': 'more:' + m['file'], 'label': c['label'], 'source': m['file'], 'of': c['source']})
    if not want: print('不需要代理（沒有續錄檔）', flush=True); return
    old = {x.get('source'): x for x in (common.load_json(pj).get('more') or []) if isinstance(x, dict)}
    todo = []; lock = threading.Lock()
    for w in want:
        src = os.path.join(media, w['source']); o = old.get(w['source']) or {}; w['_sig'] = common.file_sig(src)
        if o and not o.get('proxy') and o.get('sig') == w['_sig']:        # 上次做不出來、素材沒換：不再試
            w['_err'] = o.get('error') or '?'; w['_out'] = ''; continue
        plan(w, todo)

    def rows():
        out = []
        for w in want:
            if w in todo and not w.get('_done'): continue                  # 還沒輪到的不列（下次再做）
            ok = not w.get('_err') and bool(w['_out']) and os.path.exists(w['_out']) and os.path.getsize(w['_out']) > 0
            r = {'source': w['source'], 'of': w['of'], 'proxy': os.path.relpath(w['_out'], PROJ).replace('\\', '/') if ok else None, 'duration_s': round(dur(w['_out']), 3) if ok else 0, 'sig': w['_sig']}
            if not ok: r['error'] = str(w.get('_err') or '做不出來')[:200]
            out.append(r)
        return out

    def save():
        with lock:
            cur = common.load_json(pj); new = rows()
            if cur.get('more') != new: cur['more'] = new; common.save_json(pj, cur, ensure_ascii=False, indent=1)

    if not todo: save(); print('不需要代理（續錄檔的代理都有了）', flush=True); return
    t0 = time.time(); prog = Prog({w['key']: (dur(w['_in']) or 1.0) for w in todo}, False)
    print('代理檔 %d×%d，續錄檔 %d 支（同時 %d 支），編碼 %s' % (W, H, len(todo), jobs_for(len(todo)), ENC[1]), flush=True)
    queue = list(todo)

    def work():
        while True:
            with lock:
                if not queue: return
                w = queue.pop(0)
            try:
                _, sec = make(w); prog.set(w['key'], prog.tot[w['key']])
                print('  %s → %s（%d 分 %02d 秒）' % (w['source'], os.path.basename(w['_out']), sec // 60, sec % 60), flush=True)
            except (SystemExit, Exception) as e:
                w['_err'] = str(e).strip().splitlines()[-1][:200] if str(e).strip() else repr(e); print('⚠ 續錄檔 %s 的代理做不出來，編輯時這支照舊用原檔：%s' % (w['source'], w['_err']), flush=True)
            try: os.remove(w['_out'][:-4] + '.cell.mp4')                     # Mac 順便出的格子小格：續錄檔用不到
            except OSError: pass
            w['_done'] = True; save()
    ths = [threading.Thread(target=work, daemon=True) for _ in range(jobs_for(len(todo)))]
    for t in ths: t.start()
    for t in ths: t.join()
    prog.finish(); save()
    print('完成 續錄檔代理 %d 支｜%d 分 %02d 秒' % (sum(1 for w in todo if not w.get('_err')), (time.time() - t0) // 60, (time.time() - t0) % 60), flush=True)


if MORE_RUN: more_main(); sys.exit(0)

errs = []
def worker(q):
    while True:
        with qlock:
            if not q: return
            c = q.pop(0)
        try:
            c, sec = make(c); prog.set(c['key'], prog.tot[c['key']])
            print('  %s → %s（%d 分 %02d 秒）' % (c['source'], os.path.basename(c['_out']), sec // 60, sec % 60), flush=True)
        except SystemExit as e: errs.append(str(e))
        except Exception as e: errs.append('%s：%r' % (c['source'], e))
qlock = threading.Lock(); queue = list(todo)
ths = [threading.Thread(target=worker, args=(queue,), daemon=True) for _ in range(jobs_for(len(todo)))]
for t in ths: t.start()
for t in ths: t.join()
if errs: raise SystemExit('\n'.join(errs))                             # 做好的機位已改名留著，下次續跑會沿用
for c in cams:
    info['cams'].append({'key': c['key'], 'label': c['label'], 'source': c['source'], 'offset_s': c['offset_s'],
                         'proxy': os.path.relpath(c['_out'], PROJ).replace('\\', '/'), 'duration_s': round(dur(c['_out']), 3)})

# 2×2 格子檔：以「錄音機時間」為共同基準（各機位 in_s = 錄音機秒 + offset），把每路往前位移 offset 秒
if GRID:
    grid = os.path.join(OUTD, 'grid_p%d.mp4' % PROXY_VER); n = len(info['cams'])
    gppm = [common.cam_sync(pc, c['source'])[1] for c in info['cams'][:4]]      # 時鐘漂移率（2026-11-11）
    gsig = json.dumps([[c['source'], c['offset_s'], p_] for c, p_ in zip(info['cams'][:4], gppm)], ensure_ascii=False)
    try: gold = open(grid + '.src', encoding='utf-8').read().strip()
    except Exception: gold = None
    redo = False
    if os.path.exists(grid) and ((gold is not None and gold != gsig) or (gold is None and any(gppm))):      # 舊格子檔沒記簽章：沒漂移就沿用（跟以前一樣）
        print('  偏移／時鐘漂移跟格子檔不符，2×2 格子檔重做', flush=True); redo = True              # 舊檔先不刪（可能正被播放）：做好再換
    if redo or not (os.path.exists(grid) and os.path.getsize(grid) > 0):
        gw, gh = W // 2, H // 2; inputs = []; filt = []
        cells = [os.path.join(PROJ, c['proxy'])[:-4] + '.cell.mp4' for c in info['cams'][:4]]
        use_cell = all(os.path.exists(x) and os.path.getsize(x) > 0 for x in cells)                      # 每支代理做的時候順便出的小格（P5）；有缺就退回用代理檔
        if use_cell: print('  格子檔用代理順便出的 %d×%d 小格' % (gw, gh), flush=True)
        for k, c in enumerate(info['cams'][:4]):
            inputs += ['-ss', '%.4f' % max(0.0, (round(c['offset_s'] * FPS) - 0.5) / FPS), '-i', cells[k] if use_cell else os.path.join(PROJ, c['proxy'])]      # 對準 round(offset×fps) 那一格；直接 -ss offset 會取下一格（慢 1 幀）
            pad = 'tpad=start=%d:color=black,' % -round(c['offset_s'] * FPS) if round(c['offset_s'] * FPS) < 0 else ''      # 偏移為負（攝影機比錄音機晚開）：前面補黑格（2026-11-11：以前直接從檔頭放，整支早 |偏移| 秒）
            pts = 'setpts=PTS-STARTPTS' if not gppm[k] else 'setpts=(PTS-STARTPTS)/%.9f,fps=%d/%d' % (1 + gppm[k] * 1e-6, FPS_N, FPS_D)     # 漂移：攝影機秒＝錄音機秒×(1+r)＋偏移 → 時間軸縮放後重取固定幀率
            filt.append('[%d:v]scale=%d:%d,setsar=1,%s%s[v%d]' % (k, gw, gh, pad, pts, k))      # 機位名稱由介面疊字（Windows 版 ffmpeg 的 drawtext 缺字型設定）
        while len(filt) < 4:
            k = len(filt); filt.append('color=c=black:s=%dx%d:r=%d/%d:d=%.3f[v%d]' % (gw, gh, FPS_N, FPS_D, min(c['duration_s'] for c in info['cams']), k))   # 補位黑畫面要有長度，否則濾鏡永遠不結束
        filt.append('[v0][v1]hstack=shortest=1[top];[v2][v3]hstack=shortest=1[bot];[top][bot]vstack=shortest=1[out]')
        cmd = [FF, '-v', 'error', '-y'] + inputs + ['-filter_complex', ';'.join(filt), '-map', '[out]', '-shortest', '-an'] + ENC + [grid]
        gd = min(c['duration_s'] for c in info['cams']) or 1.0
        t1 = time.time(); run(cmd, prog, extra=lambda v: (100.0 - prog.cw) * min(1.0, v / gd))
        print('  2×2 格子檔 grid.mp4（%d 分 %02d 秒）' % ((time.time() - t1) // 60, (time.time() - t1) % 60), flush=True)
        open(grid + '.src', 'w', encoding='utf-8').write(gsig)
    info['grid'] = {'proxy': 'proxy/' + os.path.basename(grid), 'cells': [c['key'] for c in info['cams'][:4]], 'duration_s': round(dur(grid), 3)}
for c in cams:                                                          # 小格用完就刪（只是格子檔的中間檔）
    try: os.remove(c['_out'][:-4] + '.cell.mp4')
    except OSError: pass
prog.finish()
try: _more = [x for x in (common.load_json(os.path.join(OUTD, 'proxies.json')).get('more') or []) if isinstance(x, dict)]   # perf77：續錄檔的代理紀錄（more_main 寫的）照留
except Exception: _more = []
if _more: info['more'] = _more
json.dump(info, open(os.path.join(OUTD, 'proxies.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
if STALE:                                                               # 舊規格的檔（proxies.json 已指向新檔）：刪不掉（Windows 還開著）就留著，下次跑再清
    keep = {os.path.basename(c['_out']) for c in cams} | ({os.path.basename(grid), os.path.basename(grid) + '.src'} if GRID else set()) | {os.path.basename(x['proxy']) for x in _more if x.get('proxy')}
    for f in os.listdir(OUTD):
        if f not in keep and re.match(r'^(.+_[0-9a-f]{8}(_p\d+(fit)?)?|grid(_p\d+)?)\.mp4(\.src|\.\d+_\d+\.old)?$', f):
            try: os.remove(os.path.join(OUTD, f))
            except OSError: pass
print('完成 %s｜%d 分 %02d 秒' % (os.path.join(OUTD, 'proxies.json'), (time.time() - t0) // 60, (time.time() - t0) % 60), flush=True)
