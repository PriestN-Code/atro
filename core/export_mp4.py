"""直接輸出成片（MP4／MOV）：依剪輯清單從原始素材逐段抽出、硬體編碼、串接，主混音依刪除段拼接。做法同 Premiere／Resolve 匯出。
python -I core\\export_mp4.py --project <專案資料夾> [--cutlist 清單.json] [--out 檔名] [--limit N 只做前 N 段（測試）] [--height 540 改輸出高度（測試）]
設定（專案內容頁）：output.width／height／fps、export.codec（H.264／HEVC／ProRes）、export.bitrate（壓縮率）、export.quality（進階）、export.audio；
export.platform（exp12，輸出視窗選）：youtube＝四個設定改用 YouTube 建議值（common.talk_youtube）；響度＝aud3〔調整 › 聲音〕開著才標準化到 −14（talk_master），沒開只提醒。
片頭：deliver.project.intro_enabled／intro_file／intro_with_audio（和交棒 XML 一樣放最前面）。
黑畫面（2026-11-07 作者）：blank 片段（source None，攝影機都還沒開機）＝lavfi 黑畫面；主音訊段 src_s<0（錄音機還沒開）＝前面補靜音。
編碼：H.264／HEVC 有 NVIDIA 卡就用 NVENC（h264_nvenc／hevc_nvenc），Mac 用 VideoToolbox（h264_videotoolbox／hevc_videotoolbox），否則 libx264／libx265；ProRes 走 CPU。
字幕（2026-11-08 作者）：有 captions/captions.ass 而且 captions/style.json show 沒關 → 逐段編碼時燒進畫面（樣式＝監視器看到的同一份，時間依實際片頭長度對齊）；字幕檔照樣複製到成片旁邊（同檔名 .srt／.ass）。
  burnsub（2026-12-02）：不靠 libass（Homebrew 與全包版內附的 ffmpeg 都沒有 ass 濾鏡）→ caption_style.burn_plan 用 Pillow 照 ASS 規則畫 PNG（同內容同一張）＋ffmpeg overlay（每段只疊自己那段時間；沒字幕的段不變），各平台一致、不多一次整支重編。
中繼段放 <專案>/exports/_mp4_segs/，中斷再跑會沿用已做好的段（同設定才沿用）。進度印「進度 NN%」，網頁會顯示。
HDR（U4 2026-11-28，decisions D4）：HLG／PQ 來源（例 iPhone）逐段用 core/hdr_lut.py 的「自然」3D LUT 轉成 SDR 709（＝監視器預設看到的樣子、短片輸出同一個檔），段尾 setparams 寫 709 標籤；SDR 來源照舊。"""
import hashlib, json, os, shutil, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common, caption_style, reel_audio
from export_video import encode_args
try: import hdr_lut                                                   # U4：HDR 來源轉 SDR（跟短片 reel_render、監視器同一個 LUT）
except Exception: hdr_lut = None

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
PROJ, args = common.parse_project()


def opt(name, default=None):
    return args[args.index(name) + 1] if name in args else default


spec, tools = common.load_spec(PROJ), common.load_tools()
if 'REEL' in str(spec.get('mode', '')).upper():                      # REEL 專案：改走直式成片 reel_render.py（依 reel/story.json）；以下訪談路徑不變
    sys.exit(subprocess.call([sys.executable, '-I', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'reel_render.py'), '--project', PROJ] + (['--out', opt('--out')] if opt('--out') else []) + (['--preview'] if '--preview' in args else [])))
FF, FP = tools['ffmpeg'], tools.get('ffprobe', 'ffprobe')
out_cfg = spec['output']; FPS_N, FPS_D = int(out_cfg['fps_num']), int(out_cfg.get('fps_den', 1)); FPS = FPS_N / FPS_D
W, H = int(out_cfg['width']), int(out_cfg['height'])
if opt('--height'): H = int(opt('--height')); W = int(round(out_cfg['width'] * H / out_cfg['height'] / 2) * 2)
ex = {'codec': 'H.264（MP4）', 'quality': '高品質', 'audio': 'AAC 320k', 'bitrate': '自動（依畫質）'}; ex.update(spec.get('export') or {})
PLATFORM = common.talk_platform(spec)                                  # exp12：輸出視窗「發佈影片」的平台；youtube＝照 core/export_presets.json 覆蓋四個技術設定（custom＝照舊）
if PLATFORM == 'youtube': ex.update(common.talk_youtube(W, H, FPS))
CLF = common.cutlist_arg(PROJ, opt('--cutlist', common.final_cutlist(PROJ)))
if not os.path.exists(CLF): sys.exit(common.no_cutlist_msg(PROJ, CLF))
cl = common.load_json(CLF)
clips = cl['clips'][:int(opt('--limit'))] if opt('--limit') else cl['clips']
name = os.path.basename(os.path.normpath(PROJ)).split('_', 1)[-1] or 'output'
EXP = os.path.join(PROJ, 'exports'); os.makedirs(EXP, exist_ok=True)


def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, **kw)
    if r.returncode != 0: raise SystemExit(common.msg('ex.002') % (' '.join(cmd[:12]), r.stderr.decode('utf-8', 'replace')[-800:]))
    return r


def enc_to(cmd, seg):                       # 先寫 .part 再改名：中斷時留下的半截檔不會被當成「已做好」沿用
    tmp = seg[:-len(EXT)] + 'part.' + EXT
    run(cmd + [tmp]); os.replace(tmp, seg)


def probe(path, sel):
    return subprocess.run([FP, '-v', 'error', '-of', 'csv=p=0'] + sel + [path], capture_output=True, text=True, encoding='utf-8', errors='replace').stdout.strip()


# ---------- 片段超出素材結尾（-77）----------
# 剪輯清單通常已經處理過（套用剪輯會換別台或黑畫面）；手動把接點拖過機位檔尾、素材後來換成比較短的檔、或檔案的影像比聲音早結束，清單裡才會有超出的片段。
# 以前那一段抽不滿格數，整支做完在最後校對才報「影格數不符」，使用者沒辦法處理。改成：超出的部分輸出黑畫面（交給剪輯軟體的專案檔那段也是空的），紀錄裡提醒。
# 差 3 格以內照舊用最後一格補（tpad）。
def _vlen(path):
    for sel in (['-select_streams', 'v:0', '-show_entries', 'stream=duration'], ['-show_entries', 'format=duration']):
        try: return float(probe(path, sel).split('\n')[0].split(',')[0])
        except ValueError: pass
    return None


_vl, _fit, _over = {}, [], []
for _c in clips:
    _p = common.source_path(spec, _c) if _c.get('source') else None
    if _p and _p not in _vl: _vl[_p] = _vlen(_p) if os.path.exists(_p) else None
    _have = _c['frames'] if not _p or _vl[_p] is None else max(0, int(_vl[_p] * FPS + 0.02) - max(0, round(float(_c['in_s']) * FPS)))      # 跟下面抽段同一個算法（從第 round(in_s×fps) 格抽起）
    if _c['frames'] - _have <= 3: _fit.append(_c); continue
    if _have > 0: _fit.append(dict(_c, frames=_have))
    _fit.append({'id': max(int(x['id']) for x in clips) + 1 + len(_over), 'source': None, 'in_s': 0.0, 'frames': _c['frames'] - _have, 'speaker': None, 'camera': 'blank', 'reason': 'camera_ended'})
    _over.append((os.path.basename(_c['source']), _c['frames'] - _have))
if _over:
    clips = _fit
    print(common.msg('ex.mp4.over') % (len(_over), sum(n_ for _, n_ in _over) / FPS, '、'.join(dict.fromkeys(f_ for f_, _ in _over))), flush=True)


_FCOPT = []


def fc_args(fc, name):
    """perf77：filter_complex 太長就寫成檔案讀。Windows 命令列上限 32767 字元：剪口約 290 處以上（一兩小時的節目移除贅字後就會到），聲音那條濾鏡就超過，
    整支影像編完才在最後丟「檔名或副檔名太長」（WinError 206）。ffmpeg ≥7 是 -/filter_complex、≤6 是 -filter_complex_script（同 reel_render.fc_args：最小濾鏡試跑一次決定）。
    短的照舊放命令列（指令跟以前一字不差）。"""
    if len(fc) < 12000: return ['-filter_complex', fc]
    f = os.path.join(SEGD, name)
    with open(f, 'w', encoding='utf-8') as fh: fh.write(fc)
    if not _FCOPT:
        t = os.path.join(SEGD, 'fcprobe.txt')
        with open(t, 'w', encoding='utf-8') as fh: fh.write('[0:a]anull[o]')
        ok = subprocess.run([FF, '-v', 'error', '-f', 'lavfi', '-i', 'anullsrc=d=0.04', '-/filter_complex', t, '-map', '[o]', '-f', 'null', '-'], capture_output=True).returncode == 0
        _FCOPT.append('-/filter_complex' if ok else '-filter_complex_script')
    return [_FCOPT[0], f]


# ---------- 編碼參數 ----------
_NVENC = {}                                  # winnv：編碼器 → 試編結果（本程序內每種只試一次）


def has_nvenc(enc='h264_nvenc'):
    """NVENC 能不能用：真的試編 0.2 秒（比照 reel_render.nv_ok；清單有編碼器＋nvidia-smi 有卡不代表能用，例如內附 ffmpeg 要驅動 610 以上）。不行＝退軟體編碼。"""
    if os.environ.get('EDITDESK_REEL_ENC') == 'cpu': return False        # 和短片輸出同一個開關：強制軟編（Windows 也要認，原本只有 Mac 的 VT 路徑看它）
    if sys.platform == 'darwin': return False
    if enc not in _NVENC:
        try:
            r = subprocess.run([FF, '-v', 'error', '-f', 'lavfi', '-i', 'color=c=gray:s=640x360:r=24:d=0.2', '-c:v', enc, '-pix_fmt', 'yuv420p', '-f', 'null', '-'], capture_output=True, timeout=30, **({'creationflags': 0x08000000} if os.name == 'nt' else {}))
            _NVENC[enc] = r.returncode == 0; why = (r.stderr or b'').decode('utf-8', 'replace').strip()
        except Exception as e: _NVENC[enc] = False; why = str(e)
        if not _NVENC[enc]: print(common.msg('ex.053') % (enc, ' / '.join(why.splitlines()[:2])[:300]), flush=True)
    return _NVENC[enc]


def has_videotoolbox():
    """Mac 預設用 VideoToolbox 硬體編碼；先真的試編 0.2 秒（編碼器列在清單上不代表能用，例如虛擬機），不行就退 libx264。EDITDESK_REEL_ENC=cpu 強制軟編（和短片輸出同一個開關）。"""
    if sys.platform != 'darwin' or os.environ.get('EDITDESK_REEL_ENC') == 'cpu': return False
    try:
        if 'h264_videotoolbox' not in subprocess.run([FF, '-hide_banner', '-encoders'], capture_output=True, text=True, timeout=20).stdout: return False
        return subprocess.run([FF, '-v', 'error', '-f', 'lavfi', '-i', 'color=c=gray:s=640x360:r=24:d=0.2', '-c:v', 'h264_videotoolbox', '-f', 'null', '-'], capture_output=True, timeout=30).returncode == 0
    except Exception: return False


def video_args():
    """回 (參數, 副檔名, 說明)。壓縮率有指定 Mbps 就用位元率；「自動」依畫質用 CQ／CRF。"""
    v_sw, _, ext = encode_args({'export': ex})
    br = ''.join(ch for ch in str(ex.get('bitrate', '')) if ch.isdigit())
    codec = ex['codec']; q = ex.get('quality') if ex.get('quality') in ('高品質', '標準', '小檔案') else '高品質'
    if codec.startswith(('H.264', 'H.265')) and has_nvenc('h264_nvenc' if codec.startswith('H.264') else 'hevc_nvenc'):
        enc = 'h264_nvenc' if codec.startswith('H.264') else 'hevc_nvenc'
        a = ['-c:v', enc, '-preset', 'p5', '-pix_fmt', 'yuv420p', '-bf', '2', '-g', str(int(round(FPS * 2)))]
        if enc == 'hevc_nvenc': a += ['-tag:v', 'hvc1']
        if br: a += ['-rc', 'vbr', '-b:v', br + 'M', '-maxrate', str(int(br) * 2) + 'M', '-bufsize', str(int(br) * 4) + 'M']
        else: a += ['-rc', 'vbr', '-cq', {'高品質': '19', '標準': '23', '小檔案': '27'}[q], '-b:v', '0']
        return a, ext, enc + ('（%s Mbps）' % br if br else '（CQ %s）' % q)
    if codec.startswith(('H.264', 'H.265')) and has_videotoolbox():   # Mac：Apple 晶片硬體編碼
        enc = 'h264_videotoolbox' if codec.startswith('H.264') else 'hevc_videotoolbox'
        a = ['-c:v', enc, '-pix_fmt', 'yuv420p', '-g', str(int(round(FPS * 2)))]
        if enc == 'hevc_videotoolbox': a += ['-tag:v', 'hvc1']
        if br: a += ['-b:v', br + 'M', '-maxrate', str(int(br) * 2) + 'M', '-bufsize', str(int(br) * 4) + 'M']
        else: a += ['-q:v', {'高品質': '70', '標準': '60', '小檔案': '50'}[q]]
        return a, ext, enc + ('（%s Mbps）' % br if br else '（q %s）' % q)
    if br and codec.startswith(('H.264', 'H.265')):                 # 軟體編碼也吃位元率
        if '-crf' in v_sw: j = v_sw.index('-crf'); del v_sw[j:j + 2]   # -crf 與它的值一起拿掉（只刪旗標會留下數字被 ffmpeg 當成輸出檔名）
        v_sw += ['-b:v', br + 'M', '-maxrate', str(int(br) * 2) + 'M', '-bufsize', str(int(br) * 4) + 'M']
    return v_sw, ext, ' '.join(v_sw[1:2]) + ('（%s Mbps）' % br if br else '（%s）' % q)


VARGS, EXT, VDESC = video_args(); VARGS = VARGS + common.SEG_V_ONLY      # 段檔只留影像一條軌（帶時間碼／章節的素材不會多一條軌把段的起點變成 0）；成品也不帶時間碼。設定簽章含 VARGS：舊版留下的中繼段會重做
_jobs_env = os.environ.get('EDITDESK_EXPORT_JOBS', '')
JOBS = max(1, int(_jobs_env)) if _jobs_env.isdigit() else 3                 # 同時編幾段（量測：小安 4K 926 秒，1 段 552 秒→3 段 460 秒）
HWDEC = ['-hwaccel', 'videotoolbox'] if has_videotoolbox() else []     # Mac：4K HEVC 用 GPU 解碼（同畫面、約快 3 倍、CPU 少很多）；不支援的格式 ffmpeg 自己退回軟解
_, AARGS, _ = encode_args({'export': ex})
if EXT == 'mp4' and AARGS[1] == 'pcm_s16le': AARGS = ['-c:a', 'aac', '-b:a', '320k']
OUT = os.path.abspath(opt('--out', os.path.join(EXP, '%s.%s' % (name, EXT)))); os.makedirs(os.path.dirname(OUT), exist_ok=True)
SEGD = os.path.join(EXP, '_mp4_segs'); os.makedirs(SEGD, exist_ok=True)
FIT = common.fit_scale_vf(W, H) + ':flags=lanczos'                       # 77-2：等比縮放（以前直接 scale=W:H，直式／17:9 機位被拉伸）
PAD = ',' + common.fit_pad_vf(W, H) + ",setsar='if(sar,1,0)'"             # 補黑邊接在調色之後（黑邊不被調色染到）；像素比例清成方形（沒標的保持沒標）
VF = '%s,fps=%d/%d,format=yuv420p' % (FIT, FPS_N, FPS_D) if EXT == 'mp4' else '%s,fps=%d/%d' % (FIT, FPS_N, FPS_D)
SIG = hashlib.sha1(json.dumps([VARGS, W, H, FPS_N, FPS_D, VF + PAD, 'ss-round']).encode()).hexdigest()[:8]        # 設定變了就不沿用舊中繼段
sig_f = os.path.join(SEGD, 'settings.txt')
if os.path.exists(sig_f) and open(sig_f).read().strip() != SIG:
    for f in os.listdir(SEGD): (shutil.rmtree if os.path.isdir(os.path.join(SEGD, f)) else os.remove)(os.path.join(SEGD, f))   # burnsub／ 是資料夾
open(sig_f, 'w').write(SIG)

_colc = {}
def cam_vf(src):                                                      # src＝剪輯清單的 source（含子資料夾的相對路徑，同監視器／存檔的鍵）
    """intcol：機位調色（podcast.cam_colors，續錄檔跟主檔）→ 接在縮放／HDR 自然 LUT 之後的濾鏡（＝短片同一支 reel_text.color_filter；監視器 kgrot 同式）；
    沒調色＝''（段名、濾鏡都跟以前一字不差）。非 MP4 規格（ProRes）用 10-bit 輸出，不降成 8-bit。"""
    k = src or ''
    if k in _colc: return _colc[k]
    r = ''
    try:
        c, lg = common.cam_color(common.get_path(spec, 'podcast', {}), k)
        if c or lg:
            import reel_text
            r = reel_text.color_filter(c, log=lg, proj=PROJ, pix='yuv420p' if EXT == 'mp4' else 'yuv422p10le')
            for w in getattr(reel_text, 'WARN', []):
                if w not in _colc.setdefault('_warned', []): _colc['_warned'].append(w); print('⚠ ' + w, flush=True)
    except Exception as e:
        print(common.msg('ex.054') % str(e)[:120], flush=True); r = ''
    _colc[k] = r; return r


_hdrc = {}
def hdr_vf(src):
    """U4：HLG／PQ 來源 → (濾鏡, 段名標記)：縮放後接 hdr_lut 自然 LUT（輸出 BT.709 limited）＋fps＋setparams 709；SDR 來源 → (None, '')＝照舊 VF。"""
    if src in _hdrc: return _hdrc[src]
    r = (None, '')
    if hdr_lut:
        try:
            st = (json.loads(subprocess.run([FP, '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=color_transfer,color_primaries,color_space,color_range', '-of', 'json', src],
                                            capture_output=True, text=True, encoding='utf-8', errors='replace').stdout or '{}').get('streams') or [{}])[0]
        except Exception: st = {}
        cs = st.get('color_space') or ''
        lf = hdr_lut.lut_filter(st.get('color_transfer'), st.get('color_primaries'), 'bt2020' if cs.startswith('bt2020') or not cs else 'bt709', 'pc' if st.get('color_range') == 'pc' else 'tv')
        if lf:
            if EXT != 'mp4': lf = lf.rsplit(',format=yuv420p', 1)[0]           # ProRes：不先壓成 4:2:0，交給編碼器選 4:2:2
            r = ('%s,%s,fps=%d/%d,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv' % (FIT, lf, FPS_N, FPS_D), '|hdr%d' % hdr_lut.VER)
            print(common.msg('ex.055') % os.path.basename(src), flush=True)
    _hdrc[src] = r; return r


CTAGS = ['-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709']   # HDR 段：舊版 ffmpeg 看輸出選項（ffmpeg 9 看 setparams）

# ---------- 片頭 ----------
dp = spec.get('deliver', {}).get('project', {}) if isinstance(spec.get('deliver'), dict) else {}
intro = dp.get('intro_file') if dp.get('intro_enabled', True) else None
intro_frames = 0; intro_audio = None
total_frames = sum(c['frames'] for c in clips)
_fg = common.fps_guard(PROJ, spec)                                    # exportsync：已剪過的專案被改了輸出 fps（格數會被讀錯）＝不輸出，白話說明
if _fg: sys.exit(_fg)
try:                                                                  # exportsync：輸出前素材檢查（幀率不同／機位不一致／可變幀率／聲音取樣率），白話印在輸出記錄
    for _l in common.media_check_text(common.media_check(spec, PROJ, sorted(set(c['source'] for c in clips if c.get('source'))), FP), locked=bool(common.fps_edit_files(PROJ))): print('⚠ ' + _l, flush=True)
except Exception as _e: print(common.msg('ex.058'), _e, flush=True)
try:                                                                  # 出片前磁碟檢查（2026-11-03）：估成片＋中繼段，不夠就先停
    import shutil as _sh
    _br = ''.join(ch for ch in str(ex.get('bitrate', '')) if ch.isdigit())
    _mbps = float(_br) if _br else max(12.0, W * H / (1920 * 1080) * 18.0)
    _sec = total_frames / FPS
    _need = _mbps * 1e6 / 8 * _sec * 2.4                              # 成片 ＋ 中繼段 ＋ 餘裕
    _free = _sh.disk_usage(EXP).free
    if _free < _need:
        print(common.msg('ex.056') % (os.path.splitdrive(EXP)[0] or EXP, _free / 1e9, _need / 1e9), flush=True); sys.exit(2)
    print(common.msg('ex.057') % (os.path.splitdrive(EXP)[0] or EXP, _free / 1e9, _need / 1e9), flush=True)
except SystemExit: raise
except Exception as _e: print(common.msg('ex.058'), _e, flush=True)
t0 = time.time(); TM = {}                                             # TM＝各階段累計秒數（最後印「分段耗時」，量輸出速度用）
print(common.msg('ex.059') % (OUT, W, H, FPS_N, FPS_D, VDESC, ' '.join(AARGS[1:]), len(clips), total_frames / FPS, common.msg('ex.060') + os.path.basename(intro) if intro else ''), flush=True)

segs = []
if intro and os.path.exists(intro): intro_frames = common.intro_frames(intro, (FPS_N, FPS_D), FP)

# ---------- 字幕：燒進畫面（同監視器樣式）----------
# burnsub（2026-12-02）：caption_style.burn_plan 照監視器那份 ASS 的規則用 Pillow 畫 PNG（同內容同一張）；逐段編碼時每段自己 overlay 它那段時間的字幕
# （burn_window；沒字幕的段指令跟段名都跟以前一樣＝照樣沿用），不用整支串完再重編一次。不靠 libass：Homebrew 與全包版內附的 ffmpeg 都沒有 ass 濾鏡。
cap_ass = os.path.join(PROJ, 'captions', 'captions.ass'); cap_st = caption_style.load_style(PROJ); BURN = None; _t = time.time()
SIDE_SRT = PLATFORM == 'youtube' and os.path.exists(os.path.join(PROJ, 'captions', 'captions.srt'))   # exp12：YouTube＝字幕附 .srt 上傳（比燒進畫面好，觀眾可開關／自動翻譯），不燒
if SIDE_SRT and cap_st['show']: print(common.msg('ex.061'), flush=True)
elif os.path.exists(cap_ass) and cap_st['show']:
    _off = intro_frames / FPS - caption_style.intro_s(spec)                                                                  # 字幕時間（含 intro_s）→ 輸出時間（實際片頭長度）
    r = caption_style.write_ass(PROJ, spec, offset=_off, out=os.path.join(SEGD, 'burn.ass'))                                # 監視器同一份 ASS（留在中繼資料夾對照用）
    cues = r.get('cues') or []
    if cap_st.get('tr'): cues = caption_style.tr_apply(PROJ, cues, r.get('max_u') or 0)                                    # 翻譯開關開＝燒譯文（同 write_ass 的 ASS）
    BURN = caption_style.burn_plan(caption_style.events(cues, W, H, cap_st), W, H, cap_st, os.path.join(SEGD, 'burnsub'), offset=_off) if r.get('ok') else None
    if BURN: print(common.msg('ex.062') % (BURN['n'], BURN['png'], BURN['made'], BURN['sec'], cap_st['preset']), flush=True)
    else: print(common.msg('ex.063') % (r.get('error') or common.msg('ex.064')), flush=True)
TM['字幕圖'] = time.time() - _t


def sub_win(seg, f0, nfr):
    """這段（輸出第 f0 格起 nfr 格）有字幕 → (段名加字幕簽章＝字幕改了只重做那幾段, 這段的字幕 ffconcat)；沒有＝(原段名, None)。"""
    if not BURN: return seg, None
    lst = os.path.join(BURN['dir'], os.path.splitext(os.path.basename(seg))[0] + '.ffconcat')
    sig = caption_style.burn_window(BURN, f0 / FPS, (f0 + nfr) / FPS, lst)
    return ('%s_s%s.%s' % (os.path.splitext(seg)[0], sig, EXT), lst) if sig else (seg, None)


def add_sub(cmd, lst):
    """逐段指令（-vf 縮放／HDR／調色）→ 同一串濾鏡後面接 overlay 字幕（-filter_complex；字幕 ffconcat 當第二路輸入）。"""
    if not lst: return cmd
    i = cmd.index('-vf'); j = cmd.index('-i') + 2
    bin_, fc, lab = caption_style.burn_args(BURN, vf=cmd[i + 1], fmt='yuv420p' if EXT == 'mp4' else None, lst=lst)
    return cmd[:j] + bin_ + cmd[j:i] + ['-filter_complex', fc, '-map', lab] + cmd[i + 2:]


if intro and os.path.exists(intro):
    ivf, ihk = hdr_vf(intro)
    seg, slst = sub_win(os.path.join(SEGD, 'intro%s.%s' % (ihk.replace('|', '_'), EXT)), 0, intro_frames)
    if not (os.path.exists(seg) and os.path.getsize(seg) > 0):
        enc_to(add_sub([FF, '-v', 'error', '-y', '-i', intro, '-frames:v', str(intro_frames), '-an', '-vf', (ivf or VF) + PAD + ',tpad=stop=-1:stop_mode=clone'] + (CTAGS if ivf else []) + VARGS, slst), seg)
    segs.append(seg)                                                   # tpad：片頭一定剛好 intro_frames 格（交棒檔也是這個數字），差一兩格就停在最後一格，不會整支輸出失敗
    if dp.get('intro_with_audio', True) and probe(intro, ['-select_streams', 'a:0', '-show_entries', 'stream=codec_type']):
        intro_audio = intro

# ---------- 聲音：主混音依刪除段拼接（片頭聲音在最前）：和影像無關，跟逐段編碼同時做（以前接在最後、單獨佔 85～90 秒） ----------
def _main_audio():
    """aud3：訪談〔調整 › 聲音〕開著（audio.bus.on）＝用處理後的整集聲音（talk/main_proc.wav，錄音機時間）；沒開＝照舊主混音。"""
    if reel_audio.bus_on(spec): return reel_audio.talk_master(spec, PROJ, FF) or common.main_audio(spec, PROJ) or ''
    if reel_audio.bus_loud(spec): return reel_audio.talk_main_loud(spec, PROJ, FF, progress=lambda m: print(m, flush=True)) or common.main_audio(spec, PROJ) or ''   # S1：主混音補到 -14（預設關）
    return common.main_audio(spec, PROJ) or ''


def build_audio():
    global aud
    main_audio = _main_audio()
    pieces = cl.get('audio_pieces') or [{'src_s': float(cl.get('start_s', 0)), 'frames': total_frames}]
    fl_ = common.fills_on(common.main_fills(spec, PROJ), cl, intro_frames / FPS, FPS)      # 77-g2：總混音缺的段落用講者分軌補過
    if fl_: print('⚠ ' + common.fills_note(fl_, common.fills_on(common.fills_left(spec, PROJ), cl, intro_frames / FPS, FPS)), flush=True)
    if opt('--limit'):                                                   # 測試：聲音只取到影像長度
        lim = total_frames; pieces2 = []
        for p in pieces:
            if lim <= 0: break
            f = min(p['frames'], lim); pieces2.append({'src_s': p['src_s'], 'frames': f}); lim -= f
        pieces = pieces2
    _t = time.time()
    aud = os.path.join(SEGD, 'audio.m4a' if AARGS[1] == 'aac' else 'audio.wav')
    inputs = []; parts = []; k = 0
    if intro_audio:
        inputs += ['-i', intro_audio]; parts.append('[%d:a]aresample=async=1:first_pts=0,apad,atrim=0:%.4f,asetpts=PTS-STARTPTS,aformat=sample_rates=48000:channel_layouts=stereo[a%d]' % (k, intro_frames / FPS, k)); k += 1      # 片頭的聲音比畫面晚開始＝前面補靜音、比畫面短＝後面補靜音：這段一定跟片頭畫面一樣長，不然後面的主混音會整段提早，校對也看不出來（總長照樣補滿）
    elif intro_frames:
        parts.append('anullsrc=r=48000:cl=stereo,atrim=0:%.4f[a%d]' % (intro_frames / FPS, k)); k += 1
    if main_audio and os.path.exists(main_audio):
        inputs += ['-i', main_audio]; mi = len(inputs) // 2 - 1
        for p in pieces:
            hs, sq = common.audio_head(p['src_s'], p['frames'], (FPS_N, FPS_D)); L = p['frames'] - hs; sq = float(sq)     # src_s<0（錄音機還沒開）：前面補靜音
            if hs: parts.append('anullsrc=r=48000:cl=stereo,atrim=0:%.4f[a%d]' % (hs / FPS, k)); k += 1
            if L > 0: parts.append('[%d:a]atrim=%.4f:%.4f,asetpts=PTS-STARTPTS,aformat=sample_rates=48000:channel_layouts=stereo[a%d]' % (mi, sq, sq + L / FPS, k)); k += 1
        vdur = (intro_frames + total_frames) / FPS                       # 聲音補到跟影像一樣長再切齊，避免 AAC 顆粒讓 -shortest 砍掉最後幾幀
        fc = ';'.join(parts) + ';' + ''.join('[a%d]' % i for i in range(k)) + 'concat=n=%d:v=0:a=1[cat];[cat]apad=whole_dur=%.4f,atrim=0:%.4f[out]' % (k, vdur + 0.05, vdur)
        run([FF, '-v', 'error', '-y'] + inputs + fc_args(fc, 'audio_fc.txt') + ['-map', '[out]'] + AARGS + [aud])
        print(common.msg('ex.065') % k, flush=True); TM[common.msg('ex.066')] = time.time() - _t


import threading
_aerr = []
def _arun():
    try: build_audio()
    except BaseException as e: _aerr.append(e)
_ath = threading.Thread(target=_arun, daemon=True); _ath.start()

# ---------- 逐段抽出（可續跑；多段同時編：段與段各自獨立編碼、最後 stream copy 串接，接點本來就是各段 IDR 開頭，平行不影響接點） ----------
TM['片頭'] = time.time() - t0; _t = time.time()
jobs = []                                                             # (序號, 段檔, ffmpeg 指令或 None＝沿用)
_f0 = intro_frames                                                    # 這段在輸出的第幾格開始（字幕對時間用）
for n, c in enumerate(clips):
    src = common.source_path(spec, c) if c.get('source') else None
    hvf, hk = hdr_vf(src) if src and os.path.exists(src) else (None, '')
    cvf = cam_vf(c['source']) if src else ''                                 # intcol：機位調色（沒調色＝''）
    ck = '|col' + hashlib.sha1(cvf.encode()).hexdigest()[:10] if cvf else ''   # 段名含調色（濾鏡字串含 cube 檔名＝參數＋LUT 內容簽章）；沒調色＝段名跟以前一字不差
    seg = os.path.join(SEGD, 'seg%04d_%s.%s' % (c['id'], hashlib.sha1(('%s|%.4f|%d|%s%s' % (c['source'], c['in_s'], c['frames'], common.cam_frame(common.get_path(spec, 'podcast', {}), c['source']), hk + ck)).encode()).hexdigest()[:6], EXT))
    seg, slst = sub_win(seg, _f0, c['frames'])                               # burnsub：這段有字幕＝段名加字幕簽章、指令接 overlay（add_sub）
    if os.path.exists(seg) and os.path.getsize(seg) > 0: cmd = None
    elif not src:                                                     # 黑畫面（攝影機都還沒開機）
        cmd = [FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=black:s=%dx%d:r=%d/%d' % (W, H, FPS_N, FPS_D), '-frames:v', str(c['frames']), '-an', '-vf', VF] + VARGS
    else:
        ss = max(0.0, (round(c['in_s'] * FPS) - 0.5) / FPS)        # 對準 round(in_s×fps) 那一格（和 XML／預覽一致）；直接 -ss in_s 會取 pts≥ss 的下一格，慢 1 幀
        cmd = [FF, '-v', 'error', '-y'] + HWDEC + ['-ss', '%.6f' % ss, '-i', src, '-frames:v', str(c['frames']), '-an', '-vf', common.frame_vf(common.cam_frame(common.get_path(spec, 'podcast', {}), c['source'])) + (hvf or VF) + (',' + cvf if cvf else '') + PAD + ',tpad=stop=3:stop_mode=clone'] + (CTAGS if hvf else []) + VARGS   # intcol：調色接在 HDR 自然 LUT／縮放＋fps 之後；frame120：機位構圖（放大＋位移）先裁再縮到輸出尺寸
    if cmd is not None: cmd = add_sub(cmd, slst)
    _f0 += c['frames']; jobs.append((n, seg, cmd)); segs.append(seg)
reused = sum(1 for j in jobs if j[2] is None)
done_frames = sum(clips[n]['frames'] for n, _, cmd in jobs if cmd is None); last_pct = -1; ndone = reused


def _progress(n):
    global last_pct
    pct = int(done_frames * 100 / max(1, total_frames))
    if pct // 2 != last_pct // 2 or ndone == len(clips):
        el = time.time() - t0; eta = el / max(1, done_frames) * (total_frames - done_frames)
        print(common.msg('ex.067') % (pct, ndone, len(clips), el // 60, el % 60, eta // 60 + 1), flush=True); last_pct = pct


todo = [j for j in jobs if j[2] is not None]
if todo:
    from concurrent.futures import ThreadPoolExecutor, as_completed
    with ThreadPoolExecutor(max_workers=JOBS) as ex_:
        futs = {ex_.submit(enc_to, cmd, seg): n for n, seg, cmd in todo}
        try:
            for f in as_completed(futs):
                f.result(); ndone += 1; done_frames += clips[futs[f]]['frames']; _progress(futs[f])
        except BaseException:
            for f in futs: f.cancel()
            raise
TM['逐段編碼'] = time.time() - _t; _t = time.time()
lst = os.path.join(SEGD, 'concat.txt')                                # exportsync：每段寫死 duration＝格數÷fps（不靠各段容器長度；以前某段多算一格＝之後整條影像慢一格）
open(lst, 'w', encoding='utf-8').write(common.concat_list(segs, ([intro_frames] if len(segs) > len(clips) else []) + [c['frames'] for c in clips], (FPS_N, FPS_D)))
vid = os.path.join(SEGD, 'video.' + EXT)
run([FF, '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', lst, '-c', 'copy', vid])
TM['串接'] = time.time() - _t; _t = time.time()
vid_fr = probe(vid, ['-select_streams', 'v:0', '-count_packets', '-show_entries', 'stream=nb_read_packets'])
print(common.msg('ex.068') % vid_fr, flush=True)

# ---------- 聲音：主混音依刪除段拼接（片頭聲音在最前）——已在上面和逐段編碼同時做完，這裡等它結束 ----------
_ath.join(); _t = time.time()
if _aerr: raise _aerr[0]
main_audio = _main_audio()
if PLATFORM == 'youtube' and not (reel_audio.bus_on(spec) or reel_audio.bus_loud(spec)): print('提醒：聲音沒有做響度標準化（開〔調整 › 聲音〕就會自動調到 −14 LUFS）', flush=True)
if main_audio and os.path.exists(main_audio):
    run([FF, '-v', 'error', '-y', '-i', vid, '-i', aud, '-map', '0:v:0', '-map', '1:a:0', '-c', 'copy', '-movflags', '+faststart', OUT]); TM[common.msg('ex.069')] = time.time() - _t
else:
    print(common.msg('ex.070'), flush=True)
    shutil.copyfile(vid, OUT)

_t = time.time(); exp_fr = intro_frames + total_frames               # exportsync：輸出後校對（只讀封包）→ 有跳格＝無損重標時間、校對通過才替換；修不了＝明講、不默默給壞檔
_tc = common.ts_check(OUT, (FPS_N, FPS_D), FP, exp_fr)
if _tc['ok']: print(common.msg('ex.238') % (_tc['frames'], _tc['av_s'] or 0.0, time.time() - _t), flush=True)
else:
    _tf = common.ts_fix(OUT, (FPS_N, FPS_D), FF, FP, exp_fr)
    if _tf.get('fixed'): print(common.msg('ex.239') % (_tc['njumps'], _tc['drift'], time.time() - _t), flush=True)
    else: sys.exit(common.msg('ex.241') % (common.msg('ex.242') % (_tc['frames'], exp_fr, _tc['njumps'], _tc['drift'], _tc['av_s'] if _tc['av_s'] is not None else '?') + ((' / ' + str(_tc['error'])) if _tc.get('error') else '')))
TM[common.msg('ex.245')] = time.time() - _t
dur = float(probe(OUT, ['-show_entries', 'format=duration']) or 0); nfr = probe(OUT, ['-select_streams', 'v:0', '-count_packets', '-show_entries', 'stream=nb_read_packets'])
exp_fr = intro_frames + total_frames
for ext in ('srt', 'ass'):                                           # 字幕檔附在成片旁邊（交給平台上 CC 字幕用）
    f = os.path.join(PROJ, 'captions', 'captions.' + ext)
    if os.path.exists(f) and cap_st['show']: shutil.copyfile(f, os.path.splitext(OUT)[0] + '.' + ext)
print(common.msg('ex.071') % (OUT, dur, nfr, exp_fr, os.path.getsize(OUT) / 1048576, (time.time() - t0) // 60, (time.time() - t0) % 60, common.msg('ex.043') % reused if reused else ''), flush=True)
print(common.msg('ex.044') + common.msg('ex.045').join(common.msg('ex.046') % kv for kv in TM.items()), flush=True)
if str(nfr).isdigit() and int(nfr) != exp_fr: sys.exit(common.msg('ex.072') % (nfr, exp_fr))
if not opt('--limit'): shutil.rmtree(SEGD, ignore_errors=True)
