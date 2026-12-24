"""直式成片（IG Reels）：依 <專案>/reel/story.json 逐段輸出 9:16，串接成一支 MP4。
python -I core/reel_render.py --project <專案資料夾> [--preview] [--out 檔名]
   --card-plan：只印要 App 畫的 v2 字卡狀態清單（JSON {ok, dir, fps, items:[{key, W, H, card, st}]}），不輸出影片（card87）
每段：旋轉校正後的來源（ffmpeg 依 rotation 中繼自動轉正）→ 裁切（crop.cx／cy＝9:16 框中心 0~1；zoom 1＝能塞進來源的最大 9:16 框，>1 放大）
→ 縮放到 output 寬高（--preview 540×960）→ 速度（setpts＋atempo）→ 統一成 output fps（VFR／23.976／60 都轉定幀率）；
照片＝靜止畫面（in_s～out_s 決定長度）；沒聲音或靜音的段補靜音。每段長度＝round((out_s−in_s)/speed×fps) 幀，總長幀精確。
Mac：VideoToolbox 解碼（失敗退軟解）＋ h264_videotoolbox／hevc_videotoolbox 編碼（不能用就 libx264／libx265）。
Windows：NVIDIA 卡 → cuda 解碼（失敗退軟解）＋ h264_nvenc／hevc_nvenc 編碼；沒有 N 卡或 ffmpeg 沒 nvenc 就 libx264／libx265。
沒有 story.json 時由 cutlist.json（沒有就 cutlist_draft.json）轉出（置中、zoom 1）。
音樂（<專案>/reel/music.json）：每條從 in_s 開始、放在成片 start_s、gain_db、mute 的略過；跟片段原音混（normalize=0＋限幅器）；截到成片長、結尾淡出 0.5 秒。
v0.5.21 多軌：多機訪談專案的攝影機片段預設用對齊過的主混音（reel_audio.seg_audio_input）；旁白軌 reel/voice.json 跟原音一起混；settings.tracks 的 M／S 照做。
輸出：正式 exports/<專案名>_reel.mp4；--preview → preview/reel_preview.mp4。過程印「進度 N%」，最後一行 JSON {ok, file, seconds, frames}。
色彩：成片一律 BT.709／limited（tv）並寫入標籤。來源依自己的矩陣／範圍解讀（沒標籤：高 ≥720 或寬 ≥1280 當 709，其餘 601；照片＝RGB）再轉 709；
HLG／PQ（HDR）用 hdr_lut 的自然 3D LUT 色調映射到 SDR 709（U4：跟監視器同一套；zscale＋hable 只剩退路）。fix871：每段濾鏡鏈尾 setparams 把影格屬性改成 709（ffmpeg 9 起輸出選項蓋不過影格屬性）。之前每段沿用來源標籤、串接只留第一段的標籤 → 照片（601）／沒標籤的片段混在 709 片裡顏色偏（2026-11-04）。
測試：環境變數 EDITDESK_REEL_ENC=cpu 強制 libx264（比對沒有 N 卡／VideoToolbox 的路徑）。
第七輪（W-TEXT）：
- 字卡（kacha-44）：reel/cards.json 每張字卡照 reel_text.card_state 逐格算特效狀態，相同狀態的連續格共用一張 PNG（reel_text.seg_cards），疊在每段最上層（淡入淡出黑場之後，不跟著變黑）。
- 字幕／標題：core/reel_text.py 用 Pillow 畫透明 PNG（ffmpeg 沒 libass／drawtext），每段 overlay（enable＝這段輸出時間）；settings.captions 決定開關／來源／樣式，片段 caption_style 覆蓋。--preview（App 監視器用）不燒字幕和字卡，監視器用 osd 疊（P2a）。
- 動態（Ken Burns）kb {mode none|in|out|left|right, amount}：照片預設 in 0.12、影片預設 none。先放大 K 倍（正式 3、preview 2）再 zoompan 回輸出尺寸 → 位移精度 1/K 像素，不抖。
- 轉場 trans_in {type cut|fade|dissolve, dur}：fade＝前段尾巴＋這段開頭各 dur/2 黑場淡出淡入（畫面＋聲音，總長不變）；
  dissolve＝xfade＋acrossfade 重疊 dur 秒（總長變短；重疊幀數最多兩段較短者的一半）。有 dissolve 時串接改成重新編碼，沒有就照舊 stream copy。
- 聲音：有 core/reel_audio.py 就呼叫 reel_audio.build()（片段 gain／淡入淡出、音樂、人聲閃避、響度標準化；正式輸出兩次量測），失敗或沒有就用舊的 music_mix。
- 輸出預設（settings.export.platforms 複選；沒有＝preset。數字在 core/export_presets.json，正式輸出才套）：H.264、碼率照參數表（30fps 8／60fps 12 Mbps，多平台取大）、AAC 256k 48 kHz；
  長度兩階（超過建議長度／超過上限，reel_text.length_checks）在 warnings 提醒（不截）；多平台一支通用＝字幕用共同安全框（reel_text.zone_rect）。
- --cover：只算 cover_t（settings.export.cover_t，或 --t 秒；沒有就 0）落在的那段，取那一格（含構圖＋字幕）→ exports/<名>_cover.jpg（--preview 時用 540 寬）。
A5（N1）V2 以上疊加影像軌（reel/layers.json，core/reel_layers.py）：有（沒隱藏的）疊加片段時輸出改兩階段——
  第 1 階段＝照舊逐段 V1（不燒字幕、字卡；段檔用高碼率中繼 VSEG，免得第 2 階段再壓一次掉畫質）→ 串接；
  第 2 階段＝整條時間軸一個 filter_complex：依 V 軌由下往上疊每個疊加片段（裁切→縮放→旋轉→不透明度／淡入淡出 alpha→放到 D5 錨點位置），再疊字幕、字卡。
  疊加不受 V1 的推移／縮放轉場、溶接影響（跟 Premiere／FCP 一樣）。沒有疊加＝跳過第 2 階段，跟以前逐位元相同。
  --preview（監視器用的整支預覽檔）這一批不疊 V2（監視器合成是 N2，在那之前監視器顯示說明，預覽檔不做半套）；--cover、多比例照疊。
  疊加片段的聲音（D4 預設靜音；打開的）交給 reel_audio.build(ov=…) 跟原音一起混——--preview 也混（畫面不疊、聲音照輸出；監視器的聲音＝輸出同一份清單，Fable 難題 5）。
最後一行 JSON 多帶 warnings（list）。"""
import glob, hashlib, json, math, os, shutil, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common, reel_text
try: import reel_layers as _RL                                         # A5 疊加影像軌
except Exception: _RL = None
import reel_shapes as _RS                                              # pipshape：疊加形狀（遮罩／邊框／陰影）
from export_video import encode_args
try: import hdr_lut                                                     # 沒有 zscale（Mac Homebrew ffmpeg）時 HDR 改用 3D LUT 色調映射（2026-11-04）
except Exception: hdr_lut = None
try: import skin as _SK                                                 # 0.5.87 磨皮 BETA：片段有開磨皮＝臉部範圍用 core/skin.py（同監視器 shader 的公式）處理，管線餵進該段 ffmpeg
except Exception: _SK = None

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
PROJ, args = common.parse_project()
try:                                                                   # 輸出在背景跑：降一級優先權（子行程 ffmpeg 會繼承），4K 軟解吃滿 CPU 時監視器（mpv）與介面才不會卡（2026-11-04）
    if os.name == 'nt': import ctypes; ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)   # BELOW_NORMAL_PRIORITY_CLASS
    else: os.nice(10)
except Exception: pass


def opt(name, default=None):
    return args[args.index(name) + 1] if name in args else default


def done(ok, **kw):
    w = list(dict.fromkeys(WARNINGS + reel_text.WARN))
    if w: kw['warnings'] = w
    print(json.dumps(dict(ok=ok, **kw), ensure_ascii=False), flush=True)
    sys.exit(0 if ok else 1)


PREVIEW = '--preview' in args


def prog(p, extra=''):
    """進度：有多比例時 9:16 佔第一份（0～100/NJOBS），其他比例依序接下去。"""
    print(common.msg('ex.001') % (int(p / NJOBS), extra), flush=True)

COVER = '--cover' in args
reel_text.ORIGIN_ZERO = PREVIEW or COVER                              # reelgap：監視器預覽檔／封面用時間軸秒（原點 0）
WARNINGS = []
SETTINGS = reel_text.load_settings(PROJ)
EXP = SETTINGS.get('export') or {}
PLATS = reel_text.plat_list(SETTINGS)                                  # exp12：複選平台（一支通用）
PRESET = PLATS[0]
PRESET_NAME = '、'.join(reel_text.PLATFORMS[k][0] for k in PLATS)
spec, tools = common.load_spec(PROJ), common.load_tools()
FF, FP = tools['ffmpeg'], tools.get('ffprobe', 'ffprobe')
oc = spec['output']; FPS_N, FPS_D = int(oc.get('fps_num', 30)), int(oc.get('fps_den', 1)); FPS = FPS_N / FPS_D
W, H = int(oc.get('width', 1080)), int(oc.get('height', 1920))
ASPECTS = {'1:1': (1, 1), '4:5': (4, 5)}
ASPECT = opt('--aspect') if opt('--aspect') in ASPECTS and not PREVIEW and not COVER else None   # 子行程：另一個比例（由 9:16 主行程叫）
if ASPECT: W, H = W, int(round(W * ASPECTS[ASPECT][1] / ASPECTS[ASPECT][0] / 2) * 2)
LAND = reel_text.landscape()                                          # H1：橫式專案＝只出專案比例、不套直式平台（碼率／長度提醒）
EXTRA = [] if (PREVIEW or COVER or ASPECT or LAND) else [a for a in dict.fromkeys(EXP.get('aspects') or []) if a in ASPECTS]
NJOBS = 1 + len(EXTRA)
if PREVIEW: H2 = 960; W, H = int(round(W * H2 / H / 2) * 2), H2
AR = W / H
if '--card-plan' in args:                                              # card87：App 輸出前先問要畫哪些 v2 字卡狀態（9:16＋這次要的其他比例；--cover 同一個寬高），畫好放 reel/_cards/<鍵>.png＋.json
    _cp = reel_text.card_v2_plan(reel_text.load_cards(PROJ, shift=True), FPS, [(W, H)] + [(W, int(round(W * ASPECTS[a][1] / ASPECTS[a][0] / 2) * 2)) for a in EXTRA])
    print(json.dumps({'ok': True, 'dir': common.rpath(PROJ, reel_text.CARD_V2_DIR), 'fps': FPS, 'items': _cp}, ensure_ascii=False), flush=True); sys.exit(0)
SR = 48000
IMG_EXT = ('.jpg', '.jpeg', '.png', '.heic', '.heif', '.webp', '.tif', '.tiff', '.bmp', '.gif', '.apng')
name = common.export_base(PROJ)                                       # 子專案＝母專案_子專案（F1）
if PREVIEW: OUT = os.path.join(PROJ, 'preview', 'reel_preview.mp4'); SEGD = common.rpath(PROJ, '_render_preview')
else: OUT = os.path.join(PROJ, 'exports', '%s_reel.mp4' % name); SEGD = os.path.join(PROJ, 'exports', '_reel_segs')
if ASPECT: tag = ASPECT.replace(':', 'x'); OUT = os.path.join(PROJ, 'exports', '%s_reel_%s.mp4' % (name, tag)); SEGD = os.path.join(PROJ, 'exports', '_reel_segs_' + tag)
if COVER:
    OUT = os.path.join(PROJ, 'exports', '%s_cover.jpg' % name)
    if not PREVIEW: SEGD = os.path.join(PROJ, 'exports', '_reel_cover')   # 不跟正式輸出共用中繼資料夾（可能同時在跑），做完整個刪掉
OUT = os.path.abspath(opt('--out', OUT))
os.makedirs(os.path.dirname(OUT), exist_ok=True); os.makedirs(SEGD, exist_ok=True)
PNGD = os.path.join(PROJ, 'exports', '_png_cache')                     # 字幕／字卡 PNG 快取（內容雜湊命名）：放在中繼資料夾外面，輸出完刪中繼段時不跟著刪，下次同內容不重畫（2026-11-25 P4）
os.makedirs(PNGD, exist_ok=True)
try:                                                                   # 超過 30 天沒用到的清掉（讀取時 touch，所以常用的不會被清）
    _old = time.time() - 30 * 86400
    for _f in os.listdir(PNGD):
        _fp = os.path.join(PNGD, _f)
        if os.path.getmtime(_fp) < _old: os.remove(_fp)
except Exception: pass


def run(cmd, job=None):
    if job is None:
        r = subprocess.run(cmd, capture_output=True)
        if r.returncode != 0: raise RuntimeError(common.msg('ex.002') % (' '.join(cmd[:14]), r.stderr.decode('utf-8', 'replace')[-800:]))
        return r
    import threading                                                   # 磨皮：job.feed 在執行緒裡把處理好的臉部範圍寫進 ffmpeg 的 stdin（pipe:0 那個輸入）
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    th = threading.Thread(target=job.feed, args=(p.stdin,), daemon=True); th.start()
    err = p.stderr.read(); p.wait(); th.join(timeout=60)
    if p.returncode != 0: raise RuntimeError(common.msg('ex.002') % (' '.join(cmd[:14]), err.decode('utf-8', 'replace')[-800:]))
    return p


def probe_json(path):
    r = subprocess.run([FP, '-v', 'error', '-of', 'json', '-show_streams', '-show_format', path], capture_output=True, text=True, encoding='utf-8', errors='replace')
    try: return json.loads(r.stdout or '{}')
    except Exception: return {}


_pc = {}
def _src_fps(v):
    """來源定幀率（r_frame_rate 分數）；VFR（r 與平均差 >1%）或讀不到＝0（不對齊格線）。"""
    def fr(x):
        try: n, d = str(x).split('/'); return float(n) / float(d)
        except Exception: return 0.0
    r, a = fr((v or {}).get('r_frame_rate')), fr((v or {}).get('avg_frame_rate'))
    return r if r > 0 and (not a or abs(r - a) / max(r, a) <= 0.01) else 0.0


def src_info(path):
    """來源資訊：kind、顯示寬高（旋轉後）、rotation、有無聲音、長度。"""
    if path in _pc: return _pc[path]
    j = probe_json(path); v = next((s for s in j.get('streams', []) if s.get('codec_type') == 'video'), None)
    kind = 'image' if os.path.splitext(path)[1].lower() in IMG_EXT else 'video'
    rot = 0
    if v:
        for sd in v.get('side_data_list') or []:
            if 'rotation' in sd: rot = int(round(float(sd['rotation'])))
        if not rot and (v.get('tags') or {}).get('rotate'): rot = -int(v['tags']['rotate'])
    rot %= 360
    w, h = (int(v.get('width', 0)), int(v.get('height', 0))) if v else (0, 0)
    dw, dh = (h, w) if rot in (90, 270) else (w, h)
    info = {'kind': kind, 'w': w, 'h': h, 'rot': rot, 'disp_w': dw, 'disp_h': dh,
            'has_audio': any(s.get('codec_type') == 'audio' for s in j.get('streams', [])),
            'fps': _src_fps(v), 'dur': float((j.get('format') or {}).get('duration') or 0), 'codec': (v or {}).get('codec_name', ''),
            'pix_fmt': (v or {}).get('pix_fmt', ''), 'color_space': (v or {}).get('color_space', ''), 'color_range': (v or {}).get('color_range', ''),
            'color_transfer': (v or {}).get('color_transfer', ''), 'color_primaries': (v or {}).get('color_primaries', '')}
    _pc[path] = info; return info


LIBVPX = {'vp9': 'libvpx-vp9', 'vp8': 'libvpx'}


def has_dec(name):
    """這支 ffmpeg 有沒有這個解碼器（規則一份＝reel_data.has_dec；Windows 版不一定有 libvpx，沒有就用內建的＝沒有 alpha，跟以前一樣）。"""
    import reel_data as _RD
    return _RD.has_dec(name, FF)


_ac = {}
def alpha_of(path):
    """alpha1：素材有沒有透明／是不是動圖（規則＝reel_data.alpha_info；先查 reel_data 的 cache.json，沒有才現場判斷＝reel_data.alpha_cached）。"""
    if path not in _ac:
        import reel_data as _RD
        _ac[path] = _RD.alpha_cached(PROJ, spec, path, 'image' if os.path.splitext(path)[1].lower() in IMG_EXT else 'video', FP, FF)
    return _ac[path]


def anim_mov(path):
    """動圖（GIF／APNG／動態 WebP）→ 中繼檔 PNG-in-MOV（RGBA、無損、每格都是關鍵格＝可 -ss／-stream_loop；動態 WebP 不能 -ss，APNG -ss 會停在同一格）。
    之後 V1／疊加都把它當一般透明影片。不是動圖＝原路徑。"""
    if not alpha_of(path).get('anim'): return path
    out = os.path.join(SEGD, 'anim_%s.mov' % hashlib.sha1(('%s|%s' % (path, os.path.getmtime(path))).encode()).hexdigest()[:10])
    if not (os.path.exists(out) and os.path.getsize(out) > 0):
        os.makedirs(SEGD, exist_ok=True); tmp = out[:-4] + '.part.mov'
        run([FF, '-v', 'error', '-y', '-i', path, '-map', '0:v:0', '-an', '-fps_mode', 'passthrough', '-c:v', 'png', '-pix_fmt', 'rgba', tmp]); os.replace(tmp, out)
    ANIMF.add(os.path.basename(out))                                   # 這次用到的中繼檔（cleanup 不刪；素材改過＝新檔名，舊的清掉）
    _ac[out] = dict(alpha_of(path), anim=False, loop=float(alpha_of(path).get('anim_dur') or 0)); return out


ANIMF = set()


def loop_in(path, a, ln, fps, dec=()):
    """alpha1 R1／Y2：動圖中繼檔的循環輸入＝(輸入參數, 時間濾鏡開頭)。不在輸入端 -ss（-stream_loop 繞回不是從 -ss 起算 → 第二輪起錯格），
    改成從頭讀、trim 掉入點前的格；入點先取 mod 一輪（＝監視器 overlay_gl.js srcTime＋loopT）。a＝來源入點秒、ln＝要用的來源秒數。"""
    L = float(alpha_of(path).get('loop') or 0)
    p = common.snap_in(a, fps) % L if L > 0 else common.snap_in(a, fps)
    if L > 0 and L - p < 1e-6: p = 0.0
    st = max(0.0, p - 0.25 / fps) if fps and p > 1e-9 else 0.0
    return ['-stream_loop', '-1', '-t', '%.6f' % (st + ln + 0.5)] + list(dec) + ['-i', path], 'trim=start=%.6f,setpts=PTS-STARTPTS' % st


# ---------- 讀故事 ----------
def media_map():
    """media id → 絕對路徑：story.json 自帶的 media、<專案>/reel/*.json 的 media 清單（R8 快取），都沒有就跑 reel_data.py。"""
    m = {}
    def add(lst):
        for x in lst or []:
            if isinstance(x, dict) and x.get('id'):
                p = x.get('abs') or (os.path.join(common.media_dir(spec), x['rel']) if x.get('rel') else None)
                if p: m.setdefault(x['id'], p)
    add(STORY_DOC.get('media') if isinstance(STORY_DOC, dict) else None)
    for f in common.rglob_json(PROJ):
        if os.path.basename(f) == 'story.json': continue
        try: d = common.load_json(f)
        except Exception: continue
        if isinstance(d, dict): add(d.get('media'))
    return m


def reel_data_media():
    """media id＝reel_data.media_id(相對路徑)：直接掃素材資料夾算 id（不跑縮圖）；匯入失敗才跑 reel_data.py --no-thumbs。"""
    root = common.media_dir(spec)
    try:
        import reel_data
        return {reel_data.media_id(rel): ab for rel, ab, _ in reel_data.scan(root)}
    except Exception: pass
    rd = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'reel_data.py')
    if not os.path.exists(rd): return {}
    r = subprocess.run([sys.executable, '-I', rd, '--project', PROJ, '--no-thumbs'], capture_output=True, text=True, encoding='utf-8', errors='replace')
    for line in reversed((r.stdout or '').strip().splitlines()):
        try: d = json.loads(line); break
        except Exception: continue
    else: return {}
    return {x['id']: x.get('abs') or os.path.join(root, x.get('rel', '')) for x in d.get('media', []) if x.get('id')}


story_f = common.rpath(PROJ, 'story.json'); STORY_DOC = None
if os.path.exists(story_f):
    STORY_DOC = common.load_json(story_f)
    story = STORY_DOC.get('story', []) if isinstance(STORY_DOC, dict) else STORY_DOC
    src_note = 'reel/story.json'
else:
    cl_f = next((f for f in (os.path.join(PROJ, 'cutlist.json'), os.path.join(PROJ, 'cutlist_draft.json')) if os.path.exists(f)), None)
    if not cl_f: done(False, error='沒有 reel/story.json，也沒有 cutlist.json／cutlist_draft.json')
    cfps = common.fps(spec)
    story = []                                                         # 與 reel_data.story_from_cutlist 同規則（out_s 優先，否則 frames／fps×speed）
    for i, c in enumerate(common.load_json(cl_f).get('clips', [])):
        sp0 = float(c.get('speed') or 1); a0 = float(c.get('in_s') or 0)
        b0 = float(c['out_s']) if c.get('out_s') is not None else a0 + float(c.get('frames') or 0) / cfps * sp0
        story.append({'id': 's%d' % (i + 1), 'source': c['source'], 'in_s': a0, 'out_s': b0, 'speed': sp0, 'mute': bool(c.get('mute', False)),
                      'crop': {'cx': 0.5, 'cy': 0.5, 'zoom': 1, **(c.get('crop') if isinstance(c.get('crop'), dict) else {})}})
    src_note = os.path.basename(cl_f) + common.msg('ex.003')
if not story: done(False, error='故事是空的')
story = reel_text.fill_lead(story, SETTINGS)                          # reelgap：舊檔 settings.lead_s 還沒搬＝當第一段 gap_s
ORG = reel_text.lead_s(PROJ)                                          # 輸出原點（時間軸秒）：成片第 0 格

MM = None
def resolve(it):
    global MM
    for k in ('abs', 'path'):
        if it.get(k) and os.path.exists(it[k]): return it[k]
    for k in ('rel', 'source'):
        if it.get(k): return os.path.join(common.media_dir(spec), it[k])
    mid = it.get('media')
    if mid:
        if MM is None: MM = media_map()
        if mid not in MM: MM.update(reel_data_media())
        if mid in MM: return MM[mid]
    raise RuntimeError(common.msg('ex.004') % (it.get('id'), mid))


def atempo(s):
    parts = []
    while s > 2.0: parts.append(2.0); s /= 2.0
    while s < 0.5: parts.append(0.5); s /= 0.5
    parts.append(s)
    return ','.join('atempo=%.6f' % p for p in parts if abs(p - 1) > 1e-9) or 'anull'


def vspeed(s):
    """畫面的時間濾鏡：固定速度＝setpts 除 speed；變速曲線＝分段線性 F(T)（reel_text.curve_setpts，跟前端 TLSHARED.SPEEDCURVE 同一套）。"""
    if s.get('cv'): return 'setpts=PTS-STARTPTS,' + reel_text.curve_setpts(s['cv'], s['a'], s['b'])
    return 'setpts=(PTS-STARTPTS)/%.6f' % s['sp']


def aspeed(s, inp):
    """聲音的速度鏈：固定速度＝atempo（不變調）；變速曲線＝跟畫面同樣切 CURVE_N 段、每段各自 atempo（不變調）、截到該段精確樣本數再接回（總長＝畫面長、不漂移）。回 (濾鏡片段, 輸出標籤)。"""
    if not s.get('cv'): return '%s,%s' % (inp[0], atempo(s['sp'])), inp[1]
    P = reel_text.curve_pieces(s['cv'], s['a'], s['b']); n = len(P); tag = inp[1]
    f = ['%s,apad=whole_dur=%.6f,asplit=%d%s' % (inp[0], s['b'] - s['a'] + 0.3, n, ''.join('[cs%d]' % k for k in range(n)))]   # wintest77：先補靜音到用到的長度——來源聲音比畫面早結束時會有兩段以上是空的，ffmpeg 9.1 的 concat 直接報錯（整支輸出失敗）
    for k, (s0, s1, t0, t1) in enumerate(P):
        ns = int(round(t1 * SR)) - int(round(t0 * SR))               # 每段多讀 0.25 秒再截到精確樣本數：atempo 收尾會吃掉幾十 ms，不補會越拖越短、聲畫漂掉
        f.append('[cs%d]atrim=start=%.6f:end=%.6f,asetpts=PTS-STARTPTS,%s,apad,atrim=end_sample=%d[cq%d]' % (k, s0 - s['a'], s1 - s['a'] + 0.25, atempo((s1 - s0) / max(1e-9, t1 - t0)), max(1, ns), k))
    f.append('%sconcat=n=%d:v=0:a=1[%s]' % (''.join('[cq%d]' % k for k in range(n)), n, tag))
    return ';'.join(f), tag


def crop_expr(c):
    """以 iw／ih（ffmpeg 自動轉正後的畫面）算 9:16 框：zoom 1＝能塞進來源的最大框；中心 cx,cy，框超出來源就推回邊內。
    x／y 取偶數：VideoToolbox 解出 nv12，exact=1 遇到奇數 x 會把 U／V 錯位（紅藍互換）。"""
    cx = min(1.0, max(0.0, float(c.get('cx', 0.5)))); cy = min(1.0, max(0.0, float(c.get('cy', 0.5)))); z = max(1.0, float(c.get('zoom', 1) or 1))
    bw = "(if(gte(iw/ih,{ar}),ih*{ar},iw)/{z})".format(ar='%.8f' % AR, z='%.6f' % z)
    bh = "(if(gte(iw/ih,{ar}),ih,iw/{ar})/{z})".format(ar='%.8f' % AR, z='%.6f' % z)
    return "crop=w='max(2,trunc({bw}/2)*2)':h='max(2,trunc({bh}/2)*2)':x='trunc(clip({cx}*iw-out_w/2,0,iw-out_w)/2)*2':y='trunc(clip({cy}*ih-out_h/2,0,ih-out_h)/2)*2':exact=1".format(bw=bw, bh=bh, cx='%.6f' % cx, cy='%.6f' % cy)


def zoom_small(c, inf):
    """fx86：zoom <1＝9:16 框比來源大（縮小、露出背景）。回 None（zoom≥1）或幾何 dict（正規化，對來源顯示尺寸）：
    框中心夾在「畫面不出框」的範圍（框比來源大的那一軸：畫面在框內移動）；vis＝框內看得到的來源範圍；fg＝那塊在 9:16 畫布的位置大小（畫布比例）。
    監視器 monitor.js cropRect／zbgRect 同一套。"""
    z = float(c.get('zoom', 1) or 1)
    if z >= 1.0 or inf['kind'] not in ('video', 'image'): return None
    z = max(0.25, z); dw, dh = float(inf['disp_w']), float(inf['disp_h'])
    if dw / dh > AR: bw, bh = dh * AR / z, dh / z
    else: bw, bh = dw / z, dw / AR / z
    cl = lambda v, a, b: min(max(v, min(a, b)), max(a, b))
    cx = cl(min(1.0, max(0.0, float(c.get('cx', 0.5)))) * dw, bw / 2, dw - bw / 2); cy = cl(min(1.0, max(0.0, float(c.get('cy', 0.5)))) * dh, bh / 2, dh - bh / 2)
    bx, by = cx - bw / 2, cy - bh / 2; vx0, vy0, vx1, vy1 = max(0.0, bx), max(0.0, by), min(dw, bx + bw), min(dh, by + bh)
    return {'vis': (vx0 / dw, vy0 / dh, (vx1 - vx0) / dw, (vy1 - vy0) / dh), 'fg': ((vx0 - bx) / bw, (vy0 - by) / bh, (vx1 - vx0) / bw, (vy1 - vy0) / bh)}


def zoom_small_chain(g, inf, Wc, Hc, black, cf=''):
    """zoom <1 的畫面鏈（取代 crop_expr＋scale_color）：看得到的來源 → 縮到畫布上的大小（fg）；背景＝同一塊放大到蓋滿畫布、置中裁、模糊＋壓暗 0.4（＝旋轉空白的模糊背景；black＝黑）→ 疊上。
    cf＝調色濾鏡（cardcol：接在 HDR→709 之後、前景／背景分流之前＝監視器 kgrot 先調色再壓暗背景；呼叫端不要再整張套）。
    回 (濾鏡鏈片段〔接在輸入後、可再接 ,〕, 色彩註記)。監視器 kgrot.glsl zbg() 同一公式。"""
    vx, vy, vw, vh = g['vis']; fx, fy, fw0, fh0 = g['fg']
    fw, fh = max(2, int(round(fw0 * Wc / 2)) * 2), max(2, int(round(fh0 * Hc / 2)) * 2); px, py = int(round(fx * Wc)), int(round(fy * Hc))
    scc, cn = scale_color(inf, inf['kind'] == 'image', fw, fh)
    crop = "crop=w='max(2,trunc(iw*%.6f/2)*2)':h='max(2,trunc(ih*%.6f/2)*2)':x='trunc(iw*%.6f/2)*2':y='trunc(ih*%.6f/2)*2':exact=1" % (vw, vh, vx, vy)
    k = max(Wc / fw, Hc / fh); cw, ch = int(math.ceil(fw * k / 2)) * 2, int(math.ceil(fh * k / 2)) * 2
    bgc = ('drawbox=x=0:y=0:w=iw:h=ih:color=black:t=fill' if black else
           "scale=trunc(iw/8)*2:trunc(ih/8)*2,gblur=sigma=%.2f,scale=%d:%d:flags=bilinear,lutyuv=y='16+(val-16)*0.4':u='128+(val-128)*0.4':v='128+(val-128)*0.4'" % (28.0 * Wc / float(reel_text.BASE_W) / 4, Wc, Hc))
    f = ("%s,%s,setsar=1%s,split=2[zsa][zsb];[zsa]scale=%d:%d:flags=bilinear,crop=%d:%d:%d:%d,%s,format=yuv420p[zsg];[zsg][zsb]overlay=x=%d:y=%d:format=yuv420"
         % (crop, scc, (',' + cf) if cf else '', cw, ch, Wc, Hc, (cw - Wc) // 2, (ch - Hc) // 2, bgc, px, py))
    return f, cn


def crop_kf_chain(it, c, inf, sp, nfr, K):
    """構圖關鍵幀（kacha-56）：回 (crop 濾鏡, zoompan 濾鏡或 None)。cx／cy 有關鍵幀：crop 的 x／y 用 t（素材秒，乘 1/速度＝片段內秒數）逐格算；
    zoom 有關鍵幀：先用 zoom 1 的最大 9:16 框 crop（x／y 逐格），scv 放大 K 倍後用 zoompan 在框內縮到 1/Z（位置公式＝靜態 crop_expr 的 clip，換算成框內座標）。沒有 kf 回 None。"""
    kf = it.get('kf') or {}
    if inf['kind'] == 'image' or not any(kf.get(k) for k in ('cx', 'cy', 'zoom')): return None
    cxL, cyL, zL = kf.get('cx'), kf.get('cy'), kf.get('zoom')
    sx = 1.0 / sp                                                  # crop 看到的 t＝素材秒；片段內秒數＝t／速度
    cx = reel_text.kf_expr(cxL, 't', min(1.0, max(0.0, float(c.get('cx', 0.5)))), sx); cy = reel_text.kf_expr(cyL, 't', min(1.0, max(0.0, float(c.get('cy', 0.5)))), sx)
    z0 = max(1.0, float(c.get('zoom', 1) or 1))
    zs = 1.0 if zL else z0
    bw = "(if(gte(iw/ih,{ar}),ih*{ar},iw)/{z})".format(ar='%.8f' % AR, z='%.6f' % zs); bh = "(if(gte(iw/ih,{ar}),ih,iw/{ar})/{z})".format(ar='%.8f' % AR, z='%.6f' % zs)
    crop = ("crop=w='max(2,trunc({bw}/2)*2)':h='max(2,trunc({bh}/2)*2)':x='trunc(clip(({cx})*iw-out_w/2,0,iw-out_w)/2)*2':y='trunc(clip(({cy})*ih-out_h/2,0,ih-out_h)/2)*2':exact=1").format(bw=bw, bh=bh, cx=cx, cy=cy)
    if not zL: return crop, None
    # zoompan（輸入＝crop 後再放大 K 倍的 (W*K)x(H*K)；on＝輸出格序，片段內秒數＝on/FPS）。框內座標：視窗左上＝clip(cx*Iw - w2/2, 0, Iw-w2) - clip(cx*Iw - w1/2, 0, Iw-w1)，Iw／Ih＝來源顯示尺寸（比例換算到放大後的框）
    Iw, Ih = float(inf['disp_w']), float(inf['disp_h']); w1 = (Ih * AR if Iw / Ih >= AR else Iw); h1 = (Ih if Iw / Ih >= AR else Iw / AR)
    ex = lambda L, fb: reel_text.kf_expr(L, '(on/%.6f)' % FPS, fb)
    cxe = reel_text.kf_expr(cxL, '(on/%.6f)' % FPS, min(1.0, max(0.0, float(c.get('cx', 0.5))))); cye = reel_text.kf_expr(cyL, '(on/%.6f)' % FPS, min(1.0, max(0.0, float(c.get('cy', 0.5)))))
    Z = 'clip(%s,1,%g)' % (ex(zL, z0), reel_text.ZOOM_MAX)
    w2 = '(%.4f/(%s))' % (w1, Z); h2 = '(%.4f/(%s))' % (h1, Z)
    x1 = 'clip((%s)*%.4f-%.4f/2,0,%.4f)' % (cxe, Iw, w1, Iw - w1); y1 = 'clip((%s)*%.4f-%.4f/2,0,%.4f)' % (cye, Ih, h1, Ih - h1)
    x2 = 'clip((%s)*%.4f-%s/2,0,%.4f-%s)' % (cxe, Iw, w2, Iw, w2); y2 = 'clip((%s)*%.4f-%s/2,0,%.4f-%s)' % (cye, Ih, h2, Ih, h2)
    k = '(iw/%.4f)' % w1                                           # 框內 1 單位來源像素 ＝ k 個放大後像素
    zp = "zoompan=z='%s':x='(%s-%s)*%s':y='(%s-%s)*%s':d=1:s=%dx%d:fps=%d/%d,setsar=1" % (Z, x2, x1, k, y2, y1, k, W, H, FPS_N, FPS_D)
    return crop, zp


def card_on(it):
    """compose（0.5.87 構圖重設計，畫面框併入構圖）：卡片＝frame.on 且 frame.v≥2（新介面才寫 v）。0.5.85 隱藏期間存下的 frame.on（沒有 v）維持關＝那時的輸出；
    右欄開專案時問一次要不要恢復（inspector.js cmpLegacy）。監視器 monitor.js cardOn、右欄 inspector.js cardOn 同一套。"""
    fm = it.get('frame')
    if not isinstance(fm, dict) or not fm.get('on'): return False
    try: return float(fm.get('v') or 0) >= 2
    except Exception: return False


def bg_black(it):
    """背景只有一個 rot_bg（模糊／黑）：旋轉空白、完整（zoom <1）、卡片外面都看它。舊卡片 frame.bg=='dark' 且沒有 rot_bg＝黑（讀的時候換算，不改檔）。"""
    if it.get('rot_bg') == 'black': return True
    return it.get('rot_bg') is None and card_on(it) and (it.get('frame') or {}).get('bg') == 'dark'


FM_ON = card_on


def seg_rot(it):
    """片段旋轉角度（度，順時針為正；kacha-54）；0＝不轉。"""
    try: r = float(it.get('rot') or 0)
    except Exception: return 0.0
    r = ((r + 180.0) % 360.0) - 180.0
    return 0.0 if abs(r) < 0.05 else round(r, 2)


def frame_geo(fm, inf, S, path, image):
    """畫面框幾何（輸出尺寸 W×H 乘 S＝K 倍）：回 dict(cw,ch,px,py,rad,crop[x,y,w,h 比例],bg)。來源長方形等比縮到卡片寬 width×W（高度上限 62% 畫面高，超過以高為準）。"""
    dw, dh = inf['disp_w'], inf['disp_h']
    if image:
        try:
            from PIL import Image
            dw, dh = Image.open(still_png(path)).size
        except Exception: pass
    fx, fy = fnum(fm.get('x'), 0.0), fnum(fm.get('y'), 0.0); fw, fh = fnum(fm.get('w'), 1.0), fnum(fm.get('h'), 1.0)
    fx, fy = min(0.98, max(0.0, fx)), min(0.98, max(0.0, fy)); fw, fh = min(1.0 - fx, max(0.02, fw)), min(1.0 - fy, max(0.02, fh))
    asp = (dw * fw) / max(1.0, dh * fh)
    cw = W * S * min(1.0, max(0.5, fnum(fm.get('width'), 0.88))); ch = cw / asp
    if ch > H * S * 0.62: ch = H * S * 0.62; cw = ch * asp
    cw, ch = max(2, int(cw) // 2 * 2), max(2, int(ch) // 2 * 2)
    cyc = min(1.0, max(0.0, fnum(fm.get('cy'), 0.45))) * H * S
    px = int((W * S - cw) / 2) // 2 * 2; py = int(min(H * S - ch, max(0, cyc - ch / 2))) // 2 * 2
    rad = max(0.0, min(200.0, fnum(fm.get('radius'), 36.0))) * W * S / float(reel_text.BASE_W)
    return {'cw': cw, 'ch': ch, 'px': px, 'py': py, 'rad': min(rad, cw / 2, ch / 2), 'crop': (fx, fy, fw, fh), 'bg': 'dark' if fm.get('bg') == 'dark' else 'blur', 'S': S, 'dw': dw, 'dh': dh}


def frame_pngs(g):
    """圓角遮罩（灰階 cw×ch）＋淡陰影（全畫面 RGBA）。同參數沿用檔案；檔名 cap_fm_ 開頭（cleanup 會清掉沒用到的）。"""
    from PIL import Image, ImageDraw, ImageFilter
    key = hashlib.sha1(json.dumps([g['cw'], g['ch'], g['px'], g['py'], round(g['rad'], 2), W, H, g['S'], 'fm1'] + reel_text._land_key()).encode()).hexdigest()[:10]
    mk, sh = os.path.join(SEGD, 'cap_fm_%s_m.png' % key), os.path.join(SEGD, 'cap_fm_%s_s.png' % key)
    if not (os.path.exists(mk) and os.path.exists(sh)):
        m = Image.new('L', (g['cw'], g['ch']), 0); ImageDraw.Draw(m).rounded_rectangle([0, 0, g['cw'] - 1, g['ch'] - 1], g['rad'], fill=255); m.save(mk)
        k = W * g['S'] / float(reel_text.BASE_W)
        lay = Image.new('RGBA', (W * g['S'], H * g['S']), (0, 0, 0, 0))
        ImageDraw.Draw(lay).rounded_rectangle([g['px'], g['py'] + 12 * k, g['px'] + g['cw'], g['py'] + g['ch'] + 12 * k], g['rad'], fill=(0, 0, 0, 170))
        lay.filter(ImageFilter.GaussianBlur(18 * k)).save(sh)
    return mk, sh


# ---------- 色彩：成片一律 BT.709 limited ----------
CTAGS = ['-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709', '-color_range', 'tv']
CSET = 'setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv'   # fix871：ffmpeg 9 編碼器的色彩參數以濾鏡輸出的影格屬性為準，-color_trc 這些輸出選項蓋不過去——HDR 來源過 LUT 後像素已是 SDR 709，但影格還帶 arib-std-b67／bt2020，位元流就被寫成 HLG（容器標 709、VUI 標 HLG），mpv 當 HDR 再映射一次＝整片偏紅。每段濾鏡鏈最後用 setparams 把影格屬性改成 709（CTAGS 留著，舊版 ffmpeg 照舊）
_zs = None
def has_zscale():
    global _zs
    if _zs is None:
        try: _zs = ' zscale ' in subprocess.run([FF, '-hide_banner', '-filters'], capture_output=True, text=True, timeout=20).stdout
        except Exception: _zs = False
    return _zs


def src_color(inf):
    """來源怎麼解讀：(matrix 'bt709'|'bt601'|'bt2020', range 'tv'|'pc', hdr 'hlg'|'pq'|None)。沒標籤照播放器慣例（HD＝709、SD＝601）。"""
    cs, pf = inf.get('color_space') or '', inf.get('pix_fmt') or ''
    if cs in ('bt709',): m = 'bt709'
    elif cs in ('bt470bg', 'smpte170m', 'bt601', 'fcc', 'smpte240m'): m = 'bt601'
    elif cs.startswith('bt2020'): m = 'bt2020'
    else: m = 'bt709' if (inf.get('h', 0) >= 720 or inf.get('w', 0) >= 1280) else 'bt601'
    rg = 'pc' if inf.get('color_range') == 'pc' or pf.startswith('yuvj') else 'tv'
    tr = inf.get('color_transfer') or ''
    hdr = 'hlg' if tr == 'arib-std-b67' else 'pq' if tr == 'smpte2084' else None
    return m, rg, hdr


def scale_color(inf, image, sw=None, sh=None):
    """縮放＋轉成 BT.709 limited 的 yuv420p。709 limited 來源只縮放（跟以前一樣）；其他矩陣／full range 先依來源矩陣轉 RGB 再用 709 轉回；照片（RGB PNG）直接用 709 轉。"""
    sc = 'scale=%d:%d:flags=lanczos' % (sw or W, sh or H)
    if image: return sc + ':out_color_matrix=bt709:out_range=tv,format=yuv420p', 'RGB→709'
    m, rg, hdr = src_color(inf)
    if hdr and hdr_lut:                                               # U4：HLG／PQ 一律用 core/hdr_lut.py 的「自然」3D LUT（＝監視器同一套 libplacebo 映射，Mac／Windows 同一個檔）
        lf = hdr_lut.lut_filter(inf.get('color_transfer'), inf.get('color_primaries'), m, rg)
        if lf: return sc + ',' + lf, '%s→709（自然色調映射）' % hdr.upper()
    if hdr and has_zscale():                                          # 退路（LUT 載不到才走）：線性光、轉 709 原色、hable 色調映射——跟監視器不一致
        npl = 100 if hdr == 'pq' else 203
        return (sc + ',zscale=t=linear:npl=%d,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p' % npl), '%s→709（色調映射）' % hdr.upper()
    if m == 'bt709' and rg == 'tv' and not hdr: return sc + ',format=yuv420p', None
    return (sc + ':in_color_matrix=%s:in_range=%s,format=gbrp16le,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p' % (m, rg)), '%s %s→709%s' % (m, rg, '（HDR 沒有 zscale，未色調映射）' if hdr else '')


# ---------- 編碼器 ----------
ex = {'codec': 'H.264（MP4）', 'quality': '高品質'}; ex.update(spec.get('export') or {})
HEVC = str(ex.get('codec', '')).startswith('H.265') and not PREVIEW
if not PREVIEW:                                                       # 平台輸出預設：H.264、約 8 Mbps（覆蓋專案的 export 碼率／品質）
    HEVC = False; ex['bitrate'] = common.talk_youtube(W, H, FPS)['bitrate'].split()[0] if LAND else str(reel_text.mbps_for(PLATS, FPS))
    if not ASPECT and not LAND and (W, H) != (1080, 1920): WARNINGS.append(common.msg('ex.005') % (PRESET_NAME, W, H))   # K13：各平台都收 24～60 fps，不因為不是 30fps 提醒
q = ex.get('quality') if ex.get('quality') in ('高品質', '標準', '小檔案') else '高品質'
br = ''.join(ch for ch in str(ex.get('bitrate', '')) if ch.isdigit())
G = ['-g', str(int(round(FPS)))]


FORCE_CPU = os.environ.get('EDITDESK_REEL_ENC') == 'cpu'


def vt_ok():
    if sys.platform != 'darwin' or FORCE_CPU: return False
    enc = 'hevc_videotoolbox' if HEVC else 'h264_videotoolbox'
    try:
        r = subprocess.run([FF, '-v', 'error', '-f', 'lavfi', '-i', 'color=c=gray:s=%dx%d:r=%d/%d:d=0.2' % (W, H, FPS_N, FPS_D), '-c:v', enc, '-f', 'null', '-'], capture_output=True, timeout=30)
        return r.returncode == 0
    except Exception: return False


def nv_ok():
    """Windows／Linux：NVIDIA NVENC 能不能用（沒有 N 卡、驅動太舊、ffmpeg 沒編 nvenc 都回 False → libx264）。"""
    if sys.platform == 'darwin' or FORCE_CPU: return False
    enc = 'hevc_nvenc' if HEVC else 'h264_nvenc'
    try:
        r = subprocess.run([FF, '-v', 'error', '-f', 'lavfi', '-i', 'color=c=gray:s=%dx%d:r=%d/%d:d=0.2' % (W, H, FPS_N, FPS_D), '-c:v', enc, '-f', 'null', '-'], capture_output=True, timeout=30)
        return r.returncode == 0
    except Exception: return False


if vt_ok():
    VENC = ['-c:v', 'hevc_videotoolbox' if HEVC else 'h264_videotoolbox', '-pix_fmt', 'yuv420p'] + G + (['-tag:v', 'hvc1'] if HEVC else [])
    if PREVIEW: VENC += ['-b:v', '3M', '-maxrate', '5M', '-bufsize', '6M']
    elif br: VENC += ['-b:v', br + 'M', '-maxrate', str(int(br) * 3 // 2) + 'M', '-bufsize', str(int(br) * 2) + 'M']
    else: VENC += ['-q:v', {'高品質': '70', '標準': '60', '小檔案': '50'}[q]]
    HWDEC = ['-hwaccel', 'videotoolbox']
elif nv_ok():
    VENC = ['-c:v', 'hevc_nvenc' if HEVC else 'h264_nvenc', '-preset', 'p1' if PREVIEW else 'p5', '-pix_fmt', 'yuv420p'] + G + (['-tag:v', 'hvc1'] if HEVC else [])
    if PREVIEW: VENC += ['-rc', 'vbr', '-b:v', '3M', '-maxrate', '5M', '-bufsize', '6M']
    elif br: VENC += ['-rc', 'vbr', '-b:v', br + 'M', '-maxrate', str(int(br) * 3 // 2) + 'M', '-bufsize', str(int(br) * 2) + 'M']
    else: VENC += ['-rc', 'vbr', '-cq', {'高品質': '19', '標準': '23', '小檔案': '27'}[q], '-b:v', '0']   # 固定品質（cq）：跟 libx264 的 crf 18／22／26 差不多大小
    HWDEC = ['-hwaccel', 'cuda']                                     # NVDEC 解碼（解出來放回系統記憶體給 crop／scale）；不支援的來源（ProRes、4:2:2…）每段自動退軟解
else:
    VENC = ['-c:v', 'libx265' if HEVC else 'libx264', '-preset', 'veryfast' if PREVIEW else 'medium'] + (['-crf', '26'] if PREVIEW else ['-b:v', br + 'M', '-maxrate', str(int(br) * 3 // 2) + 'M', '-bufsize', str(int(br) * 2) + 'M'] if br else ['-crf', {'高品質': '18', '標準': '22', '小檔案': '26'}[q]]) + ['-pix_fmt', 'yuv420p'] + G + (['-tag:v', 'hvc1'] if HEVC else [])
    HWDEC = []
VENC += CTAGS                                                         # 每段都寫 709 標籤（串接只留第一段的標籤，所以每段必須一樣）
_, AARGS, _ = encode_args({'export': ex})
if AARGS[1] != 'aac': AARGS = ['-c:a', 'aac', '-b:a', '320k']
if PREVIEW: AARGS = ['-c:a', 'aac', '-b:a', '160k']
else: AARGS = ['-c:a', 'aac', '-b:a', '256k', '-ar', str(SR)]          # 平台輸出預設：AAC 256k 48 kHz


# ---------- 照片：轉正（EXIF）存 PNG 給 ffmpeg ----------
def still_png(path):
    out = os.path.join(SEGD, 'img_%s.png' % hashlib.sha1(('%s|%s%s' % (path, os.path.getmtime(path), '|k' if alpha_of(path).get('alpha') else '')).encode()).hexdigest()[:10])   # alpha1：透明照片補黑＝新檔名（舊的沒補黑）
    if os.path.exists(out): return out
    src = path
    if os.path.splitext(path)[1].lower() in ('.heic', '.heif'):
        tmp = out[:-4] + '_sips.png'
        if sys.platform == 'darwin' and subprocess.run(['sips', '-s', 'format', 'png', path, '--out', tmp], capture_output=True).returncode == 0: src = tmp
    try:
        from PIL import Image, ImageOps
        im = ImageOps.exif_transpose(Image.open(src))
        if im.mode in ('RGBA', 'LA', 'PA') or (im.mode == 'P' and 'transparency' in im.info):   # alpha1：透明照片放 V1＝透明處補黑（convert('RGB') 會露出藏的顏色）；不透明的照片結果跟以前一樣
            im = im.convert('RGBA'); bg = Image.new('RGBA', im.size, (0, 0, 0, 255)); bg.alpha_composite(im); im = bg
        im.convert('RGB').save(out); return out
    except Exception:
        if src != path: shutil.copyfile(src, out); return out
        return path



# ---------- 音樂音軌（<專案>/reel/music.json）：從 in_s 開始、放在成片 start_s、gain_db、mute；跟片段原音混；截到成片長；淡出 0.5 秒 ----------
FADE_S = 0.5


def music_mix(total_s):
    """回 (ffmpeg 額外參數〔-ss/-t/-i 各音樂＋-filter_complex …[aout]〕, 說明文字)；沒有可用音樂回 (None, 說明)。輸入 0 是串接好的 cat.mov。"""
    mf = common.rpath(PROJ, 'music.json')
    if not os.path.exists(mf): return None, ''
    try: j = common.load_json(mf)
    except Exception as e: return None, '音樂設定讀不到（%s），只用片段原音' % e
    ms = reel_text.shift_items([m for m in ((j.get('music') if isinstance(j, dict) else j) or []) if isinstance(m, dict)], reel_text.lead_s(PROJ), True)
    ins, chains, labels, notes = [], [], [], []
    ns = int(round(total_s * SR))
    for m in ms or []:
        if not isinstance(m, dict) or m.get('mute'): continue
        f = m.get('file') or ''
        if f and not os.path.isabs(f): f = os.path.join(PROJ, f)
        if not f or not os.path.exists(f): notes.append(common.msg('ex.006') % f); continue
        pj = probe_json(f)
        if not any(x.get('codec_type') == 'audio' for x in pj.get('streams', [])): notes.append('沒有音軌：%s' % os.path.basename(f)); continue
        try: mdur = float((pj.get('format') or {}).get('duration') or 0)
        except Exception: mdur = 0.0
        st = max(0.0, float(m.get('start_s') or 0)); a0 = max(0.0, float(m.get('in_s') or 0))
        g = min(24.0, max(-60.0, float(m.get('gain_db') or 0)))
        if st >= total_s - 1.0 / FPS: notes.append(common.msg('ex.007') % (m.get('id'), st)); continue
        span = total_s - st                                            # 這條在成片裡最多能放多長
        if mdur: span = min(span, max(0.0, mdur - a0))
        if span <= 0.02: notes.append(common.msg('ex.008') % (m.get('id'), a0)); continue
        k = len(ins) // 6 + 1                                          # 輸入編號（0 是畫面＋原音）
        ins += ['-ss', '%.6f' % a0, '-t', '%.6f' % (span + 0.1), '-i', f]
        fo = max(0.0, span - FADE_S)
        lab = 'm%d' % k
        chains.append('[%d:a:0]aresample=%d,aformat=sample_fmts=fltp:channel_layouts=stereo,asetpts=PTS-STARTPTS,atrim=end_sample=%d,'
                      'afade=t=out:st=%.6f:d=%.3f,volume=%.3fdB,adelay=%d:all=1,apad,atrim=end_sample=%d[%s]'
                      % (k, SR, int(round(span * SR)), fo, min(FADE_S, span), g, int(round(st * 1000)), ns, lab))
        labels.append(lab)
        notes.append(common.msg('ex.009') % (m.get('id'), os.path.basename(f), st, a0, g, span))
    if not labels: return None, common.msg('ex.010').join(notes)
    base = '[0:a:0]aresample=%d,aformat=sample_fmts=fltp:channel_layouts=stereo,apad,atrim=end_sample=%d[a0]' % (SR, ns)
    fc = ';'.join([base] + chains) + ';[a0]%s amix=inputs=%d:duration=first:dropout_transition=0:normalize=0,alimiter=limit=0.97:level=false:latency=1,atrim=end_sample=%d[aout]' % (''.join('[%s]' % l for l in labels), len(labels) + 1, ns)
    fc = fc.replace('] amix', ']amix')
    return ins + ['-filter_complex', fc], common.msg('ex.011') + common.msg('ex.010').join(notes)

# ---------- 每段 ----------
def fnum(x, d=0.0):
    try: v = float(x); return v if v == v else d
    except Exception: return d


KB_MODES = ('none', 'in', 'out', 'left', 'right', 'up', 'down')   # up／down：kacha-49
TR_DIP = ('fade', 'flashw', 'flashb', 'pushl', 'pushr', 'pushu', 'pushd', 'zoomin', 'zoomout', 'wipel', 'wiper', 'wipeu', 'wiped', 'circle', 'shake')
TR_ALL = TR_DIP + ('dissolve',)
KB_K = 2 if PREVIEW else 3                                             # Ken Burns 先放大 K 倍再 zoompan（位移精度 1/K 像素）
segs = []; cum_s = 0.0                                                # cum_s：累積輸出秒（逐段取整會累積誤差 → 用累積秒取整，跟前端連續秒一致）


def gap_seg(nfr):
    """reelgap：空白＝一段黑畫面＋無聲（全黑照片走一般的段落流程，字卡照疊；串接、聲音時間軸不用另外處理）。"""
    p = os.path.join(SEGD, 'gapblk_%dx%d.png' % (W, H))
    if not os.path.exists(p):
        os.makedirs(SEGD, exist_ok=True)
        run([FF, '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=black:s=%dx%d' % (W, H), '-frames:v', '1', '-pix_fmt', 'rgb24', p])
    n = sum(1 for x in segs if x.get('gap')) + 1
    return {'gap': True, 'it': {'id': 'gap%d' % n, 'mute': True, 'in_s': 0.0, 'out_s': nfr / FPS, 'speed': 1}, 'path': p, 'inf': src_info(p), 'sp': 1.0, 'cv': None,
            'a0': 0.0, 'a': 0.0, 'b': nfr / FPS, 'nfr': nfr, 'ns': int(round(nfr * SR * FPS_D / FPS_N)), 'kb': ('none', 0.0), 'tt': 'cut', 'tdur': 0.0, 'sec': nfr / FPS,
            'fi': 0, 'fo': 0, 'xf': 0, 'oty': 'cut'}


for i, it in enumerate(story):
    path = resolve(it)
    if not os.path.exists(path): done(False, error='素材不存在：%s' % path)
    path = anim_mov(path)                                              # alpha1：動圖當影片
    inf = src_info(path)
    sp = float(it.get('speed') or 1); sp = min(4.0, max(0.25, sp))
    a, b = float(it['in_s']), float(it['out_s']); a0 = a
    if b <= a: done(False, error='片段 %s 出點不大於入點' % it.get('id'))
    if inf['kind'] == 'video': a, b = common.snap_in(a, inf.get('fps', 0)), common.snap_in(a, inf.get('fps', 0)) + (b - a)   # 入點先對齊格線（長度不變）
    gap = reel_text.gap_of(it); g = max(0.0, gap - ORG) if i == 0 else gap   # reelgap：開頭空白只輸出 [原點, 第一段) 那部分
    if g > 1e-6:
        gf = int(round((cum_s + g) * FPS)) - int(round(cum_s * FPS)); cum_s += g
        if gf >= 1: segs.append(gap_seg(gf))
    nfr = int(round((cum_s + (b - a) / sp) * FPS)) - int(round(cum_s * FPS)); cum_s += (b - a) / sp
    if nfr < 1: continue
    ns = int(round(nfr * SR * FPS_D / FPS_N))
    kb = it.get('kb') if isinstance(it.get('kb'), dict) else {}
    mode = kb.get('mode') if kb.get('mode') in KB_MODES else ('in' if inf['kind'] == 'image' else 'none')
    amt = min(0.5, max(0.0, fnum(kb.get('amount'), 0.12)))           # 範圍跟 reel_edit 一樣（0～0.5）；0＝不動
    if amt < 0.001: mode = 'none'
    tr = it.get('trans_in') if isinstance(it.get('trans_in'), dict) else {}
    if gap and (i == 0 or tr.get('type') == 'dissolve'):              # 空白後的溶接當硬切（第一段的轉場照舊忽略）；聲音鏈也要看到硬切
        tr = {}; it = {k: v for k, v in it.items() if k != 'trans_in'}
    cv = reel_text.clean_curve(it.get('curve')) if inf['kind'] != 'image' else None   # W5 #20 變速曲線（speed 欄位＝平均速度，長度照舊）
    segs.append({'it': it, 'path': path, 'inf': inf, 'sp': sp, 'cv': cv, 'a0': a0, 'a': a, 'b': b, 'nfr': nfr, 'ns': ns, 'kb': (mode, round(amt, 4)),
                 'tt': tr.get('type') if tr.get('type') in TR_ALL else 'cut', 'tdur': min(3.0, max(0.0, fnum(tr.get('dur'), 0.3))), 'sec': (b - a) / sp,
                 'fi': 0, 'fo': 0, 'xf': 0, 'oty': 'cut'})
if all(s.get('gap') for s in segs): done(False, error='故事裡沒有長度 ≥ 1 幀的片段')
# 轉場：fade＝前段尾巴＋這段開頭各一半黑場（幀數）；dissolve＝重疊 xf 幀＝round(min(dur, round(min(前段秒, 本段秒)×0.5, 3))×fps)
#      （跟 reel_edit.save 的夾值＋overlap_frames、W-UI 長度計同一公式 → 總長一致）
for j in range(1, len(segs)):
    s, p = segs[j], segs[j - 1]; df = int(round(s['tdur'] * FPS))
    if s['tt'] in TR_DIP:                                              # kacha-50：接點置中的轉場（淡入淡出、閃白／閃黑、推、縮放、擦除、圓形、震動）：前段尾 fo 格＋這段頭 fi 格，總長不變
        h = max(1, df // (4 if s['tt'] in ('flashw', 'flashb') else 2)); s['fi'] = min(h, s['nfr'] // 2); p['fo'] = min(h, max(0, p['nfr'] - p['fi'] - p['xf']) // 2 if p['fi'] else p['nfr'] // 2); p['oty'] = s['tt']
    elif s['tt'] == 'dissolve':
        x = int(round(min(s['tdur'], round(min(s['sec'], p['sec']) * 0.5, 3)) * FPS))
        x = min(x, s['nfr'] - 1, p['nfr'] - 1)                         # xfade 兩邊都至少要多 1 幀（只有 1～2 幀的極短段才會用到）
        if x >= 1: s['xf'] = x
        else: WARNINGS.append(common.msg('ex.012') % s['it'].get('id'))
st_f = 0
for j, s in enumerate(segs):
    if j: st_f -= s['xf']
    s['st'] = st_f; st_f += s['nfr']
total_frames = st_f
TOTAL_S = total_frames / FPS
RNG = None if (PREVIEW or COVER) else reel_text.export_range(PROJ, FPS, total_frames)   # 輸出範圍（輸出視窗「只輸出範圍」）：整支照舊做完，最後一步依幀精確裁切（字幕、響度、轉場跟整支完全一樣）
if RNG and RNG[1] > total_frames:                                     # reelgap：出點在最後一段之後＝尾端補黑
    _g = gap_seg(RNG[1] - total_frames); _g['st'] = total_frames; segs.append(_g)
    total_frames = RNG[1]; TOTAL_S = total_frames / FPS
    if RNG[0] == 0: RNG = None
OUT_FRAMES = (RNG[1] - RNG[0]) if RNG else total_frames
for _k, _tier, _lim in reel_text.length_checks(TOTAL_S, [] if LAND else PLATS):
    WARNINGS.append(('整支影片 %.1f 秒，超過 %s 上限 %d 秒（沒有截掉，上傳前請剪短）' if _tier == 'max' else '整支影片 %.1f 秒，超過 %s 建議長度 %d 秒（沒有截掉）') % (TOTAL_S, reel_text.PLATFORMS[_k][0], _lim))
ALL_SEGS = segs
AUD_NOTES = []                                                         # 聲音備註（reel_audio.build notes：疊加片段的聲音、音樂…）→ 最後一行 JSON 的 audio（reeltest ovaud 看預覽檔有沒有混疊加聲音）
OVS = []                                                               # A5：要疊的 V2 以上片段（anchor 已換成絕對格 f0、長 nf；隱藏的軌不算）
if _RL:                                                                # 監視器預覽檔（--preview）也要：畫面不疊 V2（監視器自己合成），聲音照輸出混（Fable 難題 5）
    for _x in reel_text.shift_items(_RL.active(_RL.abs_times(story, _RL.load_layers(PROJ), WARNINGS)), ORG, False):   # reelgap：時間軸秒 → 成片秒
        _f0 = int(round(_x['start_s'] * FPS)); _nf = int(round((_x['start_s'] + _x['dur']) * FPS)) - _f0
        if _f0 >= total_frames or _nf < 1: WARNINGS.append(_RL.T('reel.ov.warnOutside', id=_x['id'])); continue
        _p = os.path.join(common.media_dir(spec), _x['source']) if _x.get('source') else ''
        if not os.path.exists(_p) and _x.get('media'):                 # 相對路徑找不到＝用素材 id（story.json 的 media 清單／素材資料夾掃描）
            try: _p = resolve({'id': _x['id'], 'media': _x['media']})
            except RuntimeError as e: WARNINGS.append(str(e)); continue
        if not os.path.exists(_p): WARNINGS.append(_RL.T('reel.ov.warnMissing', id=_x['id'], path=_p)); continue
        _ap = anim_mov(_p)                                             # alpha1：動圖＝中繼檔、片段比一輪長＝循環（D5）
        OVS.append(dict(_x, f0=_f0, nf=min(_nf, total_frames - _f0), path=_ap, src=_p, loop=_ap != _p))   # src＝原檔（alpha2 預乘偵測查它；path 可能是動圖中繼檔）
STAGE2 = bool(OVS) and not (PREVIEW and not COVER)
if COVER:                                                              # 封面：只算 cover_t 落在的那段
    ct = fnum(opt('--t'), None) if opt('--t') is not None else fnum(EXP.get('cover_t'), 0.0) if EXP.get('cover_t') is not None else reel_text.gap_of(story[0])   # reelgap：時間軸秒；沒指定＝第一段開頭（不是開頭的黑）
    CF = min(total_frames - 1, max(0, int(round(ct * FPS))))
    CS = [s for s in segs if s['st'] <= CF][-1]
    CLOCAL = min(CS['nfr'] - 1, CF - CS['st'])
    segs = [CS]
nx = sum(1 for s in segs if s['xf']); nfade = sum(1 for s in segs if s['fi'])
nkb = sum(1 for s in segs if s['kb'][0] != 'none')
print(common.msg('ex.013') % (common.msg('ex.014') if LAND else common.msg('ex.015'), OUT, W, H, FPS_N, FPS_D, VENC[1], src_note, len(ALL_SEGS), total_frames, TOTAL_S, common.msg('ex.014') if LAND else PRESET_NAME, nx, nfade, nkb), flush=True)
def mid_venc(v):
    """第 2 階段前的中繼段：同一個編碼器、高碼率（約 40 Mbps／crf 12），第 2 階段再壓一次時畫質不掉。"""
    v = list(v); kv = {'-b:v': '40M', '-maxrate': '60M', '-bufsize': '80M', '-crf': '12', '-cq': '14'}
    for i in range(len(v) - 1):
        if v[i] in kv: v[i + 1] = kv[v[i]]
    if '-q:v' in v: i = v.index('-q:v'); v[i:i + 2] = ['-b:v', '40M']
    return v
VSEG = mid_venc(VENC) if STAGE2 and not PREVIEW else VENC
SIG = hashlib.sha1(json.dumps([VSEG, W, H, FPS_N, FPS_D, SR, 'v8', 'hdrlut%d' % (hdr_lut.VER if hdr_lut else 0)]).encode()).hexdigest()[:8]   # v5：字幕／動態／轉場淡入淡出；v7：fix871 每段 setparams 709；v8：rv89 卡片段動態只推卡片


def trans_fx(ty, side, nf, nfr, tag, cur):
    """接點置中轉場的畫面濾鏡（kacha-50）。side＝'in'（這段開頭 nf 格）／'out'（這段結尾 nf 格）。n＝這段內的格序號；
    強度 E：in＝1-n/nf（第一格最強）、out＝(n-(nfr-nf))/nf（最後一格最強），範圍外 0＝原樣。監視器（monitor.js trFrame）用同一組公式 → 預覽跟輸出長得一樣。
    回傳 (濾鏡鏈片段 list, 新標籤)；fade／flash 用內建 fade；其餘用「黑底＋疊圖」依 E 算位移／縮放，或黑色擦除／圓形遮罩。"""
    nf = max(1, nf); S0 = nfr - nf; r = '%d/%d' % (FPS_N, FPS_D)
    E = 'max(0,1-n/%d)' % nf if side == 'in' else 'max(0,(n-%d)/%d)' % (S0, nf)
    K = 'n' if side == 'in' else '(n-%d)' % nfr                         # 離接點的格數（in＝0,1,2…；out＝…-2,-1）
    o = '%s_%s' % (tag, side); bk = "color=c=black:s=%dx%d:r=%s[bk%s]" % (W, H, r, o)
    if ty in ('fade', 'flashb', 'flashw'):
        col = 'white' if ty == 'flashw' else 'black'
        f = ('fade=t=in:s=0:n=%d:color=%s' % (nf, col)) if side == 'in' else ('fade=t=out:s=%d:n=%d:color=%s' % (S0, nf, col))
        return ['[%s]%s[t%s]' % (cur, f, o)], 't' + o
    if ty in ('pushl', 'pushr', 'pushu', 'pushd'):
        sg = {'pushl': (-1, 1, 'x', 'W'), 'pushr': (1, -1, 'x', 'W'), 'pushu': (-1, 1, 'y', 'H'), 'pushd': (1, -1, 'y', 'H')}[ty]
        d = (sg[0] if side == 'out' else sg[1]); ax = sg[2]; sz = sg[3]
        ex = "'%s*%s*(%d)'" % (E, sz, d)
        xy = ('x=%s:y=0' % ex) if ax == 'x' else ('x=0:y=%s' % ex)
        return [bk, '[bk%s][%s]overlay=%s:shortest=1:format=yuv420[t%s]' % (o, cur, xy, o)], 't' + o
    if ty in ('zoomin', 'zoomout'):
        z = '(1+0.5*%s)' % E if ty == 'zoomin' else '(1-0.35*%s)' % E
        return [bk, "[%s]scale=w='trunc(%d*%s/2)*2':h='trunc(%d*%s/2)*2':eval=frame:flags=bilinear[z%s]" % (cur, W, z, H, z, o),
                "[bk%s][z%s]overlay=x='(W-w)/2':y='(H-h)/2':shortest=1:format=yuv420[t%s]" % (o, o, o)], 't' + o
    if ty in ('wipel', 'wiper', 'wipeu', 'wiped'):
        # 黑色從一側掃過（out：黑色蓋上來；in：黑色往同方向退開）。overlay 的黑底大小＝整個畫面，x／y＝黑底左上角
        if ty in ('wiper', 'wipel'):
            r_ = ty == 'wiper'
            ex = ("'%s*W-W'" % E if (side == 'out') == r_ else "'W-%s*W'" % E)
            xy = 'x=%s:y=0' % ex
        else:
            d_ = ty == 'wiped'
            ex = ("'%s*H-H'" % E if (side == 'out') == d_ else "'H-%s*H'" % E)
            xy = 'x=0:y=%s' % ex
        return [bk, '[%s][bk%s]overlay=%s:shortest=1:format=yuv420[t%s]' % (cur, o, xy, o)], 't' + o
    if ty == 'circle':
        mw, mh = max(2, W // 10), max(2, H // 10); rmax = (W * W + H * H) ** 0.5 / 2
        rad = ('%.3f*min(1,N/%d)' % (rmax, nf)) if side == 'in' else ('%.3f*(1-max(0,(N-%d)/%d))' % (rmax, S0, nf))
        mk = ("color=c=white:s=%dx%d:r=%s,format=gray,geq=lum='255*gt(hypot((X-W/2)*%.5f,(Y-H/2)*%.5f),%s)',scale=%d:%d:flags=bilinear,format=gray[mk%s]" % (mw, mh, r, W / mw, H / mh, rad, W, H, o))
        return [mk, "color=c=black:s=%dx%d:r=%s,format=yuv420p[bb%s]" % (W, H, r, o), '[bb%s][mk%s]alphamerge[ba%s]' % (o, o, o),
                '[%s][ba%s]overlay=x=0:y=0:shortest=1:format=yuv420[t%s]' % (cur, o, o)], 't' + o
    if ty == 'shake':
        import re as _re
        E = _re.sub(r'(?<![a-z])n(?![a-z])', 'on', E); K = _re.sub(r'(?<![a-z])n(?![a-z])', 'on', K); z = '1+0.12*%s' % E
        return ["[%s]zoompan=z='%s':x='(iw-iw/zoom)/2+%.2f*%s*sin(%s*1.9)':y='(ih-ih/zoom)/2+%.2f*%s*cos(%s*2.3)':d=1:s=%dx%d:fps=%s,setsar=1,trim=end_frame=%d,setpts=PTS-STARTPTS[t%s]"
                % (cur, z, 0.03 * W, E, K, 0.03 * W, E, K, W, H, r, nfr, o)], 't' + o
    return [], cur


def kb_filter(mode, amt, nfr, w=None, h=None):
    w = w or W; h = h or H                                               # rv89：卡片段（frame.v=2）只推卡片裡的畫面＝尺寸用卡片大小
    p = 'min(1,on/%d)' % max(1, nfr - 1); A = '%.5f' % amt
    z = {'in': '1+%s*%s' % (A, p), 'out': '1+%s-%s*%s' % (A, A, p)}.get(mode, '1+%s' % A)
    x = {'left': '(iw-iw/zoom)*(1-%s)' % p, 'right': '(iw-iw/zoom)*%s' % p}.get(mode, '(iw-iw/zoom)/2')
    y = {'up': '(ih-ih/zoom)*(1-%s)' % p, 'down': '(ih-ih/zoom)*%s' % p}.get(mode, '(ih-ih/zoom)/2')
    return "zoompan=z='%s':x='%s':y='%s':d=1:s=%dx%d:fps=%d/%d,setsar=1,trim=end_frame=%d,setpts=PTS-STARTPTS" % (z, x, y, w, h, FPS_N, FPS_D, nfr)


# 聲音來源（v0.5.21 多軌）：多機訪談專案的攝影機片段預設改用「對齊過的主混音」（錄音機時間＝素材秒 − offset），片段 audio_src＝'clip' 才用原音；
# 原始聲音／主混音軌的 M／S（settings.tracks）在這裡決定每段有沒有聲音；旁白與音樂軌在 reel_audio.build
try: import reel_audio as _RA
except Exception: _RA = None
MMIX = _RA.main_mix(spec, PROJ) if _RA else None
TRK = (_RA.clean_tracks(SETTINGS.get('tracks')) if _RA else {})
JOINS = set()                                                          # H2：聲音連續的接點（後一段的索引）：主混音接著前一段讀（rec，樣本連續）、原音那道不切不加微淡化
if _RA and MMIX:
    for j in range(1, len(ALL_SEGS)):
        p_, s_ = ALL_SEGS[j - 1], ALL_SEGS[j]
        if _RA.aud_join(p_['it'], p_['path'], s_['it'], s_['path'], MMIX, p_['inf']['kind'], s_['inf']['kind']):
            r_ = p_['rec'] if p_.get('rec') is not None else _RA.main_pos(MMIX, p_['path'], p_['a0'])
            s_['rec'] = r_ + p_['ns'] / SR; JOINS.add(j)
if _RA and any(v['mute'] or v['solo'] for k, v in TRK.items() if k in _RA.TRACK_KEYS):
    WARNINGS.append(common.msg('ex.016') % common.msg('ex.017').join(common.msg('ex.018') % {'orig': common.msg('ex.019'), 'main': common.msg('ex.020'), 'vo': common.msg('ex.021'), 'music': common.msg('ex.022')}[k] for k, v in TRK.items() if k in _RA.TRACK_KEYS and v['mute']))   # fix87：Solo 已拿掉（clean_tracks 的 solo 一律 False）
STEMS = []                                                             # H2c：開著的講話者分軌（母專案 talk/<代號>.wav；沒產過就產）
if _RA and MMIX and any(k.startswith(_RA.SPK) and not v['mute'] for k, v in TRK.items()):
    try: STEMS = common.spk_stems(spec, PROJ, FF, only={k[len(_RA.SPK):] for k, v in TRK.items() if k.startswith(_RA.SPK) and not v['mute']})
    except Exception as e: WARNINGS.append(common.msg('ex.023') % str(e)[-200:])
nmain = 0
TM = {'字幕字卡PNG': 0.0, '逐段編碼': 0.0, '串接與聲音': 0.0}                # 輸出各階段累計秒數（完成時印「分段耗時」）
t0 = time.time(); done_fr = 0; last = -1; used = set(ANIMF); reused = 0; cnotes = {}; ncap = 0; ncol = 0; ncard = 0; nskin = 0; nvig = 0
def glass_parts(cur, inp, group, tag, W, H, nfr):
    """cardb2 霧面玻璃：一張字卡（group＝它在這段裡帶遮罩的所有狀態）底下的畫面只模糊一次——各狀態的遮罩（剪影）先依時間疊成一條遮罩軌，
    裁字卡會到的範圍做一次 gblur、用遮罩軌當 alpha 疊回。要在這張卡的第一張 PNG 之前呼叫；遮罩輸入直接加進 inp → ([濾鏡片段], 新 cur 標籤)。"""
    x0 = max(0, min(c['x'] for c in group)); y0 = max(0, min(c['y'] for c in group)); x1 = min(W, max(c['x'] + c['w'] for c in group)); y1 = min(H, max(c['y'] + c['h'] for c in group))
    x0 -= x0 % 2; y0 -= y0 % 2; cw, ch = (x1 - x0) // 2 * 2, (y1 - y0) // 2 * 2; blur = max(float(c.get('blur') or 0) for c in group)
    if cw < 4 or ch < 4 or blur <= 0: return [], cur
    sg = max(0.5, blur * W / reel_text.BASE_W * 0.6)
    on = "between(t,%.5f,%.5f)" % ((min(c['f0'] for c in group) - 0.5) / FPS, (max(c['f1'] for c in group) - 0.5) / FPS)
    parts = ['color=c=black@0:s=%dx%d:r=%d/%d:d=%.6f,format=rgba[%sm0]' % (cw, ch, FPS_N, FPS_D, (nfr + 1) / FPS, tag)]
    for i, c in enumerate(group):
        inp += ['-threads', '1', '-i', c['mask']]
        parts.append("[%sm%d][%d:v:0]overlay=x=%d:y=%d:format=rgb:eof_action=repeat:enable='between(t,%.5f,%.5f)'[%sm%d]" % (tag, i, inp.count('-i') - 1, c['x'] - x0, c['y'] - y0, (c['f0'] - 0.5) / FPS, (c['f1'] - 0.5) / FPS, tag, i + 1))
    parts += ['[%sm%d]alphaextract,format=gray[%sm]' % (tag, len(group), tag),
              '[%s]split[%sa][%sb]' % (cur, tag, tag),
              "[%sb]crop=%d:%d:%d:%d,gblur=sigma=%.2f:steps=2:enable='%s',format=yuv420p[%sc]" % (tag, cw, ch, x0, y0, sg, on, tag),
              '[%sc][%sm]alphamerge[%sd]' % (tag, tag, tag),
              "[%sa][%sd]overlay=x=%d:y=%d:format=yuv420:eof_action=pass:enable='%s'[%sg]" % (tag, tag, x0, y0, on, tag)]
    return parts, tag + 'g'


CARDS = reel_text.load_cards(PROJ, shift=True)
OSD_TEXT = PREVIEW and not COVER                                       # P2a：App 監視器用的整支預覽檔不燒字幕／字卡（監視器一律 osd 疊，拖了不必重做預覽）；正式輸出、封面照燒
for n, s in enumerate(segs):
    it, inf = s['it'], s['inf']
    c = it.get('crop') or {}
    _tp = time.time()
    caps = [] if (OSD_TEXT or STAGE2) else reel_text.seg_captions(it, SETTINGS, s['nfr'] / FPS, W, H, PNGD); ncap += len(caps)
    _ml = (SETTINGS.get('media_log') or {}).get(str(it.get('media'))) if isinstance(SETTINGS.get('media_log'), dict) else None   # col1（W14）：Log 還原存在素材上（settings.media_log）；調色關（color.on false）時 Log 還原照套（技術轉換，不算調色）
    _lg = _ml.get('lut') if isinstance(_ml, dict) and _ml.get('on') is not False and inf['kind'] == 'video' else None
    cf = reel_text.color_filter(it.get('color'), log=_lg, proj=PROJ); ncol += bool(cf)
    vg = reel_text.vignette_png(it.get('color'), W, H, PNGD); nvig += bool(vg)   # color2：暈影＝畫布上疊一張 PNG（旋轉之後、字幕之前；交棒用同一張）
    for cp in caps: used.add(os.path.basename(cp['png'])); used.add(os.path.basename(cp['png'])[:-4] + '.json')
    capk = [[os.path.basename(cp['png']), cp['x'], cp['y'], int(round(cp['t0'] * FPS)), int(round(cp['t1'] * FPS))] for cp in caps]
    cards = reel_text.seg_cards(CARDS, s['st'], s['nfr'], FPS, W, H, PNGD, PROJ) if CARDS and not OSD_TEXT and not STAGE2 else []; ncard += len(cards)
    for cp in caps + cards:                                            # 用到就更新修改時間（30 天清理看這個）
        for _fp in (cp['png'], cp['png'][:-4] + '.json') + ((cp['mask'],) if cp.get('mask') else ()):
            try: os.utime(_fp, None)
            except OSError: pass
    TM['字幕字卡PNG'] += time.time() - _tp
    for cp in cards: used.add(os.path.basename(cp['png'])); used.add(os.path.basename(cp['png'])[:-4] + '.json')
    au = s['a0'] if _RA and _RA.clip_src(it, s['path'], MMIX, inf['kind']) == 'main' else s['a']   # F3：主混音從沒對齊格線的入點取（只有畫面收格線）＝跟訪談輸出、監視器同一個位置
    if _RA: ain, apad, asrc = _RA.seg_audio_input(it, s['path'], inf['kind'], au, au + (s['b'] - s['a']), MMIX, TRK, inf['has_audio'], rec=s.get('rec'))
    else: ain, apad, asrc = ((['-ss', '%.6f' % s['a'], '-t', '%.6f' % (s['b'] - s['a'] + 0.5), '-i', s['path']] if inf['has_audio'] and inf['kind'] == 'video' and not it.get('mute') else None), 0.0, 'clip')
    nmain += asrc == 'main'
    akey = [asrc, ain, apad, os.path.getmtime(MMIX['file']) if asrc == 'main' else 0]
    fm = it.get('frame') if FM_ON(it) else None
    fmk = ['frame2', bg_black(it)] + (['cc1'] if cf else []) + [fm.get(k) for k in ('x', 'y', 'w', 'h', 'width', 'cy', 'radius')] if fm else []   # compose：背景公式改（卡片那塊蓋滿）＝新鍵；cc1＝cardcol 調色移到分流前（舊快取不沿用）
    key = hashlib.sha1(json.dumps([SIG, s['path'], os.path.getmtime(s['path']), s['a'], s['b'], s['sp'], s.get('cv') or 0, bool(it.get('mute')), c.get('cx', .5), c.get('cy', .5), c.get('zoom', 1), it.get('kf') or 0,
                                   s['kb'], s['fi'], s['fo'], s['tt'] if s['fi'] else '', s['oty'] if s['fo'] else '', capk, akey] + ([['rot', seg_rot(it), 'black' if bg_black(it) else ('zblur' if fm else 'blur')]] if seg_rot(it) or (it.get('kf') or {}).get('rot') else []) + ([['zs', 'black' if bg_black(it) else 'blur'] + (['cc1'] if cf else [])] if float(c.get('zoom', 1) or 1) < 1 else []) + ([cf] if cf else []) + ([fmk] if fm else []) + ([['card1'] + [[os.path.basename(cp['png']), cp['x'], cp['y'], cp['f0'], cp['f1']] for cp in cards]] if cards else [])).encode()).hexdigest()[:12]
    if vg: key = hashlib.sha1((key + '|vig|' + os.path.basename(vg)).encode()).hexdigest()[:12]   # 沒暈影的段鍵不變（舊專案沿用中繼段）
    v1a = bool(alpha_of(s['path']).get('alpha'))                       # alpha1：透明素材放 V1（使用者按了〔改放主軌〕）＝透明處補黑（不露檔案裡藏的顏色）
    if v1a: key = hashlib.sha1((key + '|v1a').encode()).hexdigest()[:12]
    v1l = bool(alpha_of(s['path']).get('loop')) and inf['kind'] == 'video'   # alpha1 Y2：動圖放 V1＝循環（片段比一輪長不再凍在最後一格）
    if v1l: key = hashlib.sha1((key + '|loop').encode()).hexdigest()[:12]
    sksig = _SK.job_sig(PROJ, it, s['path']) if (_SK and inf['kind'] == 'video') else None
    if sksig: key = hashlib.sha1((key + json.dumps(sksig)).encode()).hexdigest()[:12]   # 磨皮設定不同＝另一段（沒開磨皮的鍵跟以前一樣）
    seg = os.path.join(SEGD, 'seg_%s.mov' % key); used.add(os.path.basename(seg))
    if os.path.exists(seg) and os.path.getsize(seg) > 0: reused += 1
    else:
        kbm, kba = s['kb']; KFC = crop_kf_chain(it, c, inf, s['sp'], s['nfr'], KB_K)
        if KFC and KFC[1]: kbm = 'none'                             # 構圖有縮放關鍵幀：不疊 Ken Burns（同一個 zoompan）
        K = KB_K if (kbm != 'none' or (KFC and KFC[1])) else 1
        scv, cn = scale_color(inf, inf['kind'] == 'image', W * K, H * K)
        ZS = None if (KFC or fm) else zoom_small(c, inf)                # fx86：zoom <1（沒有構圖關鍵幀時）＝縮小露出背景
        if ZS: zsf, cn = zoom_small_chain(ZS, inf, W * K, H * K, bg_black(it), cf)   # cardcol：調色在分流之前（背景先調色再壓暗＝監視器）
        if cn and not s.get('gap'): cnotes.setdefault(cn, []).append(n + 1)
        vchain = '%s,%s,setsar=1,%s,fps=%d/%d,tpad=stop_mode=clone:stop_duration=%.3f,trim=end_frame=%d,setpts=PTS-STARTPTS,format=yuv420p' % ((KFC[0] if KFC else crop_expr(c)), scv, vspeed(s), FPS_N, FPS_D, s['nfr'] / FPS + 1, s['nfr'])
        if ZS: vchain = '%s,setsar=1,%s,fps=%d/%d,tpad=stop_mode=clone:stop_duration=%.3f,trim=end_frame=%d,setpts=PTS-STARTPTS,format=yuv420p' % (zsf, vspeed(s), FPS_N, FPS_D, s['nfr'] / FPS + 1, s['nfr'])
        if KFC and KFC[1]: vchain += ',' + KFC[1] + ',trim=end_frame=%d,setpts=PTS-STARTPTS' % s['nfr']
        elif kbm != 'none': vchain += ',' + kb_filter(kbm, kba, s['nfr'])
        if cf and not ZS: vchain += ',' + cf                           # 調色（縮小路線已在 zoom_small_chain 分流前套過）：HDR→709／構圖／Ken Burns 之後、字幕之前（字幕顏色不受影響）
        if inf['kind'] == 'image':
            inp = ['-loop', '1', '-framerate', '%d/%d' % (FPS_N, FPS_D), '-t', '%.4f' % (s['nfr'] / FPS + 1), '-i', still_png(s['path'])]; hw_ok = False
            vchain = vchain.replace(vspeed(s) + ',', 'setpts=PTS-STARTPTS,')
        else:
            vdec = ['-c:v', LIBVPX[inf['codec']]] if v1a and inf.get('codec') in LIBVPX and has_dec(LIBVPX[inf['codec']]) else []
            if v1l: inp, v1lt = loop_in(s['path'], s['a'], s['b'] - s['a'], inf.get('fps', 0), vdec); hw_ok = False
            else: inp = ['-ss', '%.6f' % common.snap_ss(s['a'], inf.get('fps', 0)), '-t', '%.6f' % (s['b'] - s['a'] + 0.5)] + vdec + ['-i', s['path']]; hw_ok = bool(HWDEC) and not v1a   # HEVC alpha 用 VideoToolbox 解會失敗
        nfin = 0
        if fm:                                                         # 畫面框：先做時間（速度／定幀／補尾）→ 分兩路：背景（模糊或深色，填滿 9:16）＋卡片（裁長方形→圓角＋陰影）→ 疊起來，再走 Ken Burns／調色／字幕
            g = frame_geo(fm, inf, K, s['path'], inf['kind'] == 'image'); mk, shp = frame_pngs(g); nfin = 2
            zbr = bool(seg_rot(it) or (it.get('kf') or {}).get('rot')) and not bg_black(it)
            tch = '%s,fps=%d/%d,tpad=stop_mode=clone:stop_duration=%.3f,trim=end_frame=%d,setpts=PTS-STARTPTS' % (vspeed(s), FPS_N, FPS_D, s['nfr'] / FPS + 1, s['nfr'])
            if inf['kind'] == 'image': tch = tch.replace(vspeed(s) + ',', 'setpts=PTS-STARTPTS,')
            fx0, fy0, fw0, fh0 = g['crop']
            fcrop = "crop=w='max(2,trunc(iw*%.6f/2)*2)':h='max(2,trunc(ih*%.6f/2)*2)':x='trunc(iw*%.6f/2)*2':y='trunc(ih*%.6f/2)*2':exact=1" % (fw0, fh0, fx0, fy0)
            scc, _cn = scale_color(inf, inf['kind'] == 'image', g['cw'], g['ch'])
            # compose（待裁示 #2）：背景＝卡片那塊放大蓋滿畫布、置中裁、模糊＋壓暗 0.4（＝zoom_small_chain 的背景＝監視器 kgrot.glsl zbg）；黑＝bg_black（舊 dark #111 改黑）
            WK, HK = W * K, H * K; basp = (g['dw'] * fw0) / max(1.0, g['dh'] * fh0)
            if basp > WK / float(HK): bh_ = HK; bw_ = int(math.ceil(HK * basp / 2)) * 2
            else: bw_ = WK; bh_ = int(math.ceil(WK / basp / 2)) * 2
            sbg, _cn2 = scale_color(inf, inf['kind'] == 'image', bw_, bh_)
            if bg_black(it): bgc = 'drawbox=x=0:y=0:w=iw:h=ih:color=black:t=fill'
            else: bgc = "scale=trunc(iw/8)*2:trunc(ih/8)*2,gblur=sigma=%.2f,scale=%d:%d:flags=bilinear,lutyuv=y='16+(val-16)*0.4':u='128+(val-128)*0.4':v='128+(val-128)*0.4'" % (28.0 * W * K / float(reel_text.BASE_W) / 4, WK, HK)
            parts = ['[0:v:0]%s,split=2[fa][fb]' % tch,
                     '[fa]%s,%s,setsar=1,crop=%d:%d:%d:%d,format=yuv420p%s,%s[bg]' % (fcrop, sbg, WK, HK, (bw_ - WK) // 2, (bh_ - HK) // 2, (',' + cf) if cf else '', bgc + (',split=2[bgx][zbr0];[bgx]null' if zbr else '')),   # cardcol：背景先調色再模糊壓暗（＝監視器 kgrot：調色 pass 在背景 pass 之前）
                     '[fb]%s,%s,setsar=1,format=yuv420p%s%s[fg0]' % (fcrop, scc, (',' + cf) if cf else '', (',' + kb_filter(kbm, kba, s['nfr'], g['cw'], g['ch'])) if kbm != 'none' else ''),   # rv89：動態只推卡片裡的畫面（卡片框、圓角遮罩、背景不動）＝跟監視器一致
                     '[1:v:0]format=gray[mk]', '[fg0][mk]alphamerge[fg]',
                     '[2:v:0]scale=out_color_matrix=bt709:out_range=tv,format=yuva420p[shd]',
                     '[bg][shd]overlay=x=0:y=0:format=yuv420:eof_action=repeat:shortest=1[b2]',
                     '[b2][fg]overlay=x=%d:y=%d:format=yuv420:eof_action=repeat:shortest=1,setsar=1,trim=end_frame=%d,setpts=PTS-STARTPTS,format=yuv420p%s[v0]' % (g['px'], g['py'], s['nfr'], (',scale=%d:%d:flags=lanczos,setsar=1' % (W, H)) if kbm != 'none' else '')]   # K 倍畫布縮回 W×H（以前由整畫布的 kb_filter 順便縮）
            cur = 'v0'
            if zbr: parts.append('[zbr0]%sformat=yuv420p[zbr]' % (('scale=%d:%d:flags=bilinear,setsar=1,' % (W, H)) if K != 1 else ''))   # redrest：旋轉空白＝卡片背景本身（不轉、壓暗一次）＝監視器 kgrot rotAt 的 zbg
            inp += ['-loop', '1', '-framerate', '%d/%d' % (FPS_N, FPS_D), '-t', '%.4f' % (s['nfr'] / FPS + 1), '-i', mk, '-loop', '1', '-framerate', '%d/%d' % (FPS_N, FPS_D), '-t', '%.4f' % (s['nfr'] / FPS + 1), '-i', shp]
            used.add(os.path.basename(mk)); used.add(os.path.basename(shp))
        else: parts = ['[0:v:0]%s[v0]' % vchain]; cur = 'v0'
        if seg_rot(it) or (it.get('kf') or {}).get('rot'):             # kacha-54／56／59：片段旋轉＝構圖／動態／調色（含畫面框）之後，以 9:16 畫面中心轉（順時針為正；有關鍵幀＝rotate 的 a 用 t 表達式逐格算）；空出來＝模糊背景（同一格模糊＋壓暗，同畫面框背景；rot_bg 'black'＝黑）；字幕、轉場、字卡在這之後疊＝監視器 kgrot.glsl 同一公式
            kr = (it.get('kf') or {}).get('rot'); ang = ("'(%s)*%.10f'" % (reel_text.kf_expr(kr, 't', seg_rot(it)), math.pi / 180.0)) if kr else '%.8f' % (seg_rot(it) * math.pi / 180.0)
            if bg_black(it): parts.append('[%s]rotate=a=%s:ow=iw:oh=ih:c=black,format=yuv420p[vrot]' % (cur, ang))
            elif fm and zbr:                                           # redrest：卡片＋旋轉＝空白看卡片背景（以前把合成畫面再模糊＋再壓暗 0.4 → 角落近黑，跟監視器不一樣）
                parts += ['[%s]format=yuva420p,rotate=a=%s:ow=iw:oh=ih:c=none[rtf]' % (cur, ang), '[zbr][rtf]overlay=x=0:y=0:format=yuv420,format=yuv420p[vrot]']
            else:
                parts += ['[%s]split=2[rta][rtb]' % cur,
                          "[rta]scale=trunc(iw/8)*2:trunc(ih/8)*2,gblur=sigma=%.2f,scale=%d:%d:flags=bilinear,lutyuv=y='16+(val-16)*0.4':u='128+(val-128)*0.4':v='128+(val-128)*0.4',format=yuv420p[rtg]" % (28.0 * W / float(reel_text.BASE_W) / 4, W, H),
                          '[rtb]format=yuva420p,rotate=a=%s:ow=iw:oh=ih:c=none[rtf]' % ang, '[rtg][rtf]overlay=x=0:y=0:format=yuv420,format=yuv420p[vrot]']
            cur = 'vrot'
        if vg:                                                         # color2 暈影：疊黑／白＋alpha（709 轉 yuva，＝字幕 PNG 的做法）；輸入排在畫面框 PNG 之後（nfin+1，後面的字幕／字卡／主混音編號跟著位移）
            inp += ['-i', vg]; nfin += 1
            parts += ['[%d:v:0]scale=out_color_matrix=bt709:out_range=tv,format=yuva420p[vgm]' % nfin, '[%s]setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv[vgb]' % cur, '[vgb][vgm]overlay=x=0:y=0:format=yuv420:eof_action=repeat[vgo]']; cur = 'vgo'   # 先標 709 limited（＝段尾 CSET）：沒標籤的來源 ffmpeg 9 會在 overlay 前自動當 601 轉成 709（實測中心偏 7 階）
        for k, cp in enumerate(caps):                                  # 字幕 PNG：先依 709 轉 yuva（不然 swscale 預設 601，黃字會偏），enable 用這段輸出時間（幀中點）
            inp += ['-i', cp['png']]
            f0, f1 = int(round(cp['t0'] * FPS)), int(round(cp['t1'] * FPS))
            parts.append('[%d:v:0]scale=out_color_matrix=bt709:out_range=tv,format=yuva420p[c%d]' % (k + 1 + nfin, k + 1))
            parts.append("[%s][c%d]overlay=x=%d:y=%d:format=yuv420:eof_action=repeat:enable='between(t,%.5f,%.5f)'[o%d]" % (cur, k + 1, cp['x'], cp['y'], (f0 - 0.5) / FPS, (f1 - 0.5) / FPS, k + 1))
            cur = 'o%d' % (k + 1)
        fx = []
        if s['fi']:                                                    # 轉場：這段開頭（自己的 trans_in）＋結尾（下一段的 trans_in）；放在字幕之後、字卡之前（字卡不跟著動）
            tp, cur = trans_fx(s['tt'], 'in', s['fi'], s['nfr'], 'a%d' % n, cur); parts += tp
        if s['fo']:
            tp, cur = trans_fx(s['oty'], 'out', s['fo'], s['nfr'], 'a%d' % n, cur); parts += tp
        if cards:                                                      # 字卡：淡入淡出黑場之後才疊（字卡在最上層）；每筆＝一個狀態的 PNG＋這段的格範圍
            parts.append('[%s]%s[vk0]' % (cur, ','.join(fx + ['format=yuv420p']))); cur = 'vk0'
            glassed = set()
            for j, cp in enumerate(cards):
                en = 'between(t,%.5f,%.5f)' % ((cp['f0'] - 0.5) / FPS, (cp['f1'] - 0.5) / FPS)
                if cp.get('mask') and cp['cid'] not in glassed:        # cardb2：玻璃字卡——這張卡第一個狀態之前，把它底下的畫面模糊（整張卡一次）
                    glassed.add(cp['cid']); gp, cur = glass_parts(cur, inp, [c for c in cards if c.get('mask') and c['cid'] == cp['cid']], 'gk%d' % j, W, H, s['nfr']); parts += gp
                inp += ['-threads', '1', '-i', cp['png']]                 # cardb2：分層動態一張卡幾十個狀態＝幾十個 PNG 輸入，每個再開多執行緒解碼會撞系統上限
                parts.append('[%d:v:0]scale=out_color_matrix=bt709:out_range=tv,format=yuva420p[k%d]' % (inp.count('-i') - 1, j))
                parts.append("[%s][k%d]overlay=x=%d:y=%d:format=yuv420:eof_action=repeat:enable='%s'[vk%d]" % (cur, j, cp['x'], cp['y'], en, j + 1))
                cur = 'vk%d' % (j + 1)
            parts.append('[%s]format=yuv420p,%s[v]' % (cur, CSET))
        else: parts.append('[%s]%s[v]' % (cur, ','.join(fx + ['format=yuv420p', CSET])))
        afx = ''
        if s['fi']: afx += ',afade=t=in:st=0:d=%.5f' % (s['fi'] / FPS)
        if s['fo']: afx += ',afade=t=out:st=%.5f:d=%.5f' % ((s['nfr'] - s['fo']) / FPS, s['fo'] / FPS)
        if ain and asrc == 'clip':                                    # 原音：跟畫面同一個輸入
            ac, al = aspeed(s, ('[0:a:0]asetpts=PTS-STARTPTS', 'asp'))
            achain = ('%s,aresample=%d,aformat=sample_fmts=s16:channel_layouts=stereo,apad,atrim=end_sample=%d%s[a]' % (ac, SR, s['ns'], afx)) if not s.get('cv') else ('%s;[%s]aresample=%d,aformat=sample_fmts=s16:channel_layouts=stereo,apad,atrim=end_sample=%d%s[a]' % (ac, al, SR, s['ns'], afx))
        elif ain:                                                       # 主混音：另一個輸入（放在字幕 PNG 後面），開頭在錄音機開始前的部分補靜音
            ai = 1 + nfin + len(caps) + len(cards); inp += ain
            dl = ',adelay=%d:all=1' % int(round(apad * 1000)) if apad > 0 else ''
            ac, al = aspeed(s, ('[%d:a:0]asetpts=PTS-STARTPTS%s' % (ai, dl), 'asp'))
            achain = ('%s,aresample=%d,aformat=sample_fmts=s16:channel_layouts=stereo,apad,atrim=end_sample=%d%s[a]' % (ac, SR, s['ns'], afx)) if not s.get('cv') else ('%s;[%s]aresample=%d,aformat=sample_fmts=s16:channel_layouts=stereo,apad,atrim=end_sample=%d%s[a]' % (ac, al, SR, s['ns'], afx))
        else: achain = 'anullsrc=r=%d:cl=stereo,aformat=sample_fmts=s16,atrim=end_sample=%d[a]' % (SR, s['ns'])
        skj = None
        if sksig:                                                       # 磨皮：在 HDR→709／構圖之前（＝監視器 MAIN 階段）疊上處理好的臉部範圍
            try: skj = _SK.seg_job(PROJ, it, s['path'], s['a'], s['b'] - s['a'] + 0.5, FF=FF, FP=FP)
            except Exception as e: WARNINGS.append(common.msg('ex.024') % (n + 1, str(e)[-160:])); skj = None
            if skj and parts[0].startswith('[0:v:0]'):
                ski = sum(1 for x in inp if x == '-i'); inp += skj.args()
                parts[0] = '[skv]' + parts[0][len('[0:v:0]'):]; parts.insert(0, skj.filt('0:v:0', ski, 'skv')); nskin += 1
            else: skj = None
        if v1a and inf['kind'] == 'video':                              # premultiply＝疊在黑底上（YUV 也照 16／128 偏移算）；照片在 still_png 就補黑了
            parts = ['[0:v:0]premultiply=inplace=1[v1a]'] + [x.replace('[0:v:0]', '[v1a]') for x in parts]
        if v1l: parts = ['[0:v:0]%s[v1l]' % v1lt] + [x.replace('[0:v:0]', '[v1l]') for x in parts]
        fc = ';'.join(parts + [achain])
        tail = ['-filter_complex', fc, '-map', '[v]', '-map', '[a]'] + VSEG + ['-c:a', 'pcm_s16le', '-f', 'mov']
        tmp = seg[:-4] + '.part.mov'; _te = time.time()
        try:
            try: run([FF, '-v', 'error', '-y'] + (HWDEC if hw_ok else []) + inp + tail + [tmp], skj)
            except RuntimeError as e:
                if not hw_ok: raise
                print(common.msg('ex.025') % (n + 1, str(e).splitlines()[-1][:120]), flush=True)
                run([FF, '-v', 'error', '-y'] + inp + tail + [tmp], skj)
            if skj: print(common.msg('ex.026') % (n + 1, skj.frames, skj.secs, skj.w, skj.h, skj.err), flush=True)
        except RuntimeError as e: done(False, error='第 %d 段（%s）輸出失敗：%s' % (n + 1, os.path.basename(s['path']), str(e)[-600:]))
        os.replace(tmp, seg); TM['逐段編碼'] += time.time() - _te
    s['seg'] = seg; done_fr += s['nfr']
    pct = int(done_fr * (90 if not COVER else 95) / max(1, sum(x['nfr'] for x in segs)))
    if pct != last: prog(pct, '（%d/%d 段）' % (n + 1, len(segs))); last = pct

if nmain: print(common.msg('ex.027') % (nmain, os.path.basename(MMIX['file'])), flush=True)
if cnotes: print(common.msg('ex.028') + common.msg('ex.010').join(common.msg('ex.029') % (k, common.msg('ex.017').join(map(str, v))) for k, v in cnotes.items()), flush=True)
if ncol: print(common.msg('ex.030') % ncol, flush=True)
if nskin: print(common.msg('ex.031') % nskin, flush=True)
if nvig: print(common.msg('ex.032') % nvig, flush=True)
if ncap: print(common.msg('ex.033') % (ncap, reel_text.font(64)[1]), flush=True)


def ov_still(path):
    """疊加用的照片：轉正（EXIF）存 RGBA PNG（保留透明；still_png 是給 V1 的、會丟 alpha）→ (png, 寬, 高)。"""
    out = os.path.join(SEGD, 'ovimg_%s.png' % hashlib.sha1(('%s|%s' % (path, os.path.getmtime(path))).encode()).hexdigest()[:10])
    try:
        from PIL import Image, ImageOps
        if not os.path.exists(out):
            src = path
            if os.path.splitext(path)[1].lower() in ('.heic', '.heif'): src = still_png(path)
            ImageOps.exif_transpose(Image.open(src)).convert('RGBA').save(out)
        w, h = Image.open(out).size; return out, w, h
    except Exception:
        inf = src_info(path); return path, inf['disp_w'], inf['disp_h']


def _steps(vals, f0, fmt='%d'):
    """alpha2：逐格值表 → ffmpeg 表達式（vals[i]＝從「t＝(f0+i)/FPS」那格起的值；只在變的那格加一項 gte(t, 格−半格)×差）。
    用 t 不用 n：ffmpeg 9 的 scale／overlay 的 n 第一格就是 1（版本間不一致），t＝格的 pts 秒各版一樣。"""
    tm = []
    for i in range(1, len(vals)):
        d = vals[i] - vals[i - 1]
        if d: tm.append('+gte(t,%.6f)*(%s)' % ((f0 + i - 0.5) / FPS, fmt % d))
    while len(tm) > 40: tm = ['+(' + ''.join(tm[i:i + 40])[1:] + ')' for i in range(0, len(tm), 40)]   # ffmpeg 表達式一層約 100 項就失敗（ENOMEM）→ 每 40 項包一層括號
    return fmt % vals[0] + ''.join(tm)


def ov_premul(o):
    """alpha2：這個疊加片段的顏色要不要先「去預乘」（邊緣＝預乘，或自動且素材偵測是預乘；規則＝reel_layers.edge_premul）。"""
    return _RL.edge_premul(o, alpha_of(o['src']).get('premul') if o.get('edge') == 'auto' else False)


UNPREMUL = "geq=r='min(255,trunc(r(X,Y)*255/max(alpha(X,Y),1)+0.5))':g='min(255,trunc(g(X,Y)*255/max(alpha(X,Y),1)+0.5))':b='min(255,trunc(b(X,Y)*255/max(alpha(X,Y),1)+0.5))':a='alpha(X,Y)'"   # ffmpeg 9 的 unpremultiply 實測不改顏色 → 用 geq


def ov_chain(o, idx, fbase, nfr, inp, rgba=False):
    """一個疊加片段 → (濾鏡片段, 輸出標籤, x, y)；輸入加進 inp。視窗＝成片格 [fbase, fbase+nfr)；片段開頭在視窗之前（封面）就先丟掉前面的格。
    alpha2：有關鍵影格＝逐格表（reel_layers.ov_geom_at）→ 縮放／旋轉／位置用格號階梯表達式、不透明度 sendcmd；x／y 回傳表達式字串（沒有關鍵影格＝整數，跟以前一字不差）。
    預乘＝縮放後先去預乘（之後整條照 straight）；rgba＝輸出留 rgba（混合模式用），不轉 yuva420p。"""
    inf = src_info(o['path']); img = inf['kind'] == 'image'; sp = float(o.get('speed') or 1)
    skip = max(0, fbase - o['f0']); n = min(o['nf'], fbase + nfr - o['f0'])
    if img:
        png, sw, sh = ov_still(o['path']); inp += ['-loop', '1', '-framerate', '%d/%d' % (FPS_N, FPS_D), '-t', '%.4f' % (n / FPS + 1), '-i', png]; tch = 'setpts=PTS-STARTPTS'
    else:
        sw, sh = inf['disp_w'], inf['disp_h']; dec = ['-c:v', LIBVPX[inf['codec']]] if inf.get('codec') in LIBVPX and has_dec(LIBVPX[inf['codec']]) else []   # N2：ffmpeg 內建 VP8／VP9 解碼器不解 alpha（WebM 透明疊加會變不透明），要指定 libvpx
        if o.get('loop'): _li, _lt = loop_in(o['path'], float(o.get('in_s') or 0), n / FPS * sp, inf.get('fps', 0), dec); inp += _li; tch = _lt + ',setpts=(PTS-STARTPTS)/%.6f' % sp   # alpha1 R1：動圖比一輪長＝循環
        else: inp += ['-ss', '%.6f' % common.snap_ss(float(o.get('in_s') or 0), inf.get('fps', 0)), '-t', '%.6f' % (n / FPS * sp + 0.5)] + dec + ['-i', o['path']]; tch = 'setpts=(PTS-STARTPTS)/%.6f' % sp   # alpha1：動圖比一輪長＝循環
    g = _RL.ov_geom(o, W, H, sw, sh, FPS)                              # 整數化幾何（監視器 overlay_gl.js frameGeom 同一份，N2）
    KF = [_RL.ov_geom_at(o, k, W, H, sw, sh, FPS) for k in range(o['nf'])] if o.get('kf') else None   # alpha2：逐格（= overlay_gl.js frameGeomAt）
    cx, cy, cw, ch = g['crop']; BWp, BHp = g['bw'], g['bh']
    if KF: BWp, BHp = max(q['bw'] for q in KF), max(q['bh'] for q in KF)   # 先縮到最大那格，再逐格縮
    if img: sc = 'scale=%d:%d:flags=lanczos,format=rgba' % (BWp, BHp)
    else:
        m, rg, hdr = src_color(inf)
        if hdr: sc = scale_color(inf, False, BWp, BHp)[0] + ',scale=in_color_matrix=bt709:in_range=tv,format=rgba'   # HDR 疊加：先色調映射成 709（不保留 alpha；HDR 來源本來就不帶透明）
        else: sc = 'scale=%d:%d:flags=lanczos:in_color_matrix=%s:in_range=%s,format=rgba' % (BWp, BHp, m, rg)
    if ov_premul(o): sc += ',' + UNPREMUL                              # alpha2：預乘（AE「預乘（黑色）」）→ 先還原成 straight，之後不透明度／淡入淡出／疊法都照舊
    op, rot = g['op'], g['rot']
    c = '[%d:v:0]%s,fps=%d/%d,tpad=stop_mode=clone:stop_duration=%.3f,trim=end_frame=%d,setpts=PTS-STARTPTS,crop=%d:%d:%d:%d,%s' % (idx, tch, FPS_N, FPS_D, o['nf'] / FPS + 1, skip + n, cw, ch, cx, cy, sc)
    SHP = o.get('shape') if _RS.has_shape(o.get('shape')) else None
    if SHP:                                                            # pipshape：形狀（遮罩相乘 → 邊框環 → 墊陰影；三張圖都是 reel_shapes 畫的 PNG，框大小＝縮放後的 BWp×BHp；沒有 shape＝整段不走，指令一字不差）
        _pg = _RS.render_pngs(SHP, BWp, BHp, PNGD, PROJ); lp = ['-loop', '1', '-framerate', '%d/%d' % (FPS_N, FPS_D), '-t', '%.4f' % (n / FPS + 2), '-i']
        def _in(f): inp.extend(lp + [f]); return inp.count('-i') - 1
        im = _in(_pg['mask']); isd = _in(_pg['shadow']) if _pg['shadow'] else None; irg = _in(_pg['ring']) if _pg['ring'] else None
        lb = 'sz%d' % idx                                              # 遮罩 PNG 是 RGBA（alpha＝覆蓋率）→ blend 單一濾鏡把內容的 alpha 乘上去（不用 split／alphamerge：分支在 ffmpeg 9 偶發死結）
        c += ',format=gbrap[sa%d];[%d:v:0]format=gbrap[sm%d];[sa%d][sm%d]blend=c0_expr=A:c1_expr=A:c2_expr=A:c3_expr=A*B/255:shortest=1[%s]' % (idx, im, idx, idx, idx, lb)
        if isd is not None: c += ';[%d:v:0]format=rgba[sd%d];[sd%d][%s]overlay=x=%d:y=%d:format=rgb:shortest=1[sp%d]' % (isd, idx, idx, lb, _pg['pad'], _pg['pad'], idx); lb = 'sp%d' % idx
        if irg is not None: c += ';[%d:v:0]format=rgba[sr%d];[%s][sr%d]overlay=x=%d:y=%d:format=rgb:shortest=1[sq%d]' % (irg, idx, lb, idx, 0 if isd is None else _pg['pad'], 0 if isd is None else _pg['pad'], idx); lb = 'sq%d' % idx
        c += ';[%s]trim=end_frame=%d,setpts=PTS-STARTPTS' % (lb, skip + n)
    if KF and len({q['op'] for q in KF}) > 1:                          # 不透明度關鍵影格：colorchannelmixer 的 aa 逐格改（sendcmd 在同一條線上，跟格同步）
        ops = [q['op'] for q in KF]; cmd = ['%.6f colorchannelmixer@oa%d aa %.4f' % (0, idx, ops[0])] + ['%.6f colorchannelmixer@oa%d aa %.4f' % ((k - 0.5) / FPS, idx, ops[k]) for k in range(1, len(ops)) if ops[k] != ops[k - 1]]
        c += ",sendcmd=c='%s',colorchannelmixer@oa%d=aa=%.4f" % (';'.join(cmd), idx, ops[0])
    elif KF:
        if KF[0]['op'] < 0.999: c += ',colorchannelmixer=aa=%.4f' % KF[0]['op']
    elif op < 0.999: c += ',colorchannelmixer=aa=%.4f' % op
    fi, fo = g['fi'], g['fo']                                          # 淡入淡出（alpha），以片段自己的格算（在丟掉封面前面的格之前）
    if fi > 0: c += ',fade=t=in:s=0:n=%d:alpha=1' % fi
    if fo > 0: c += ',fade=t=out:s=%d:n=%d:alpha=1' % (max(0, o['nf'] - fo), fo)
    if skip: c += ',trim=start_frame=%d,setpts=PTS-STARTPTS' % skip
    RW, RH = g['rw'], g['rh']; DYN709 = False
    if KF:                                                             # 逐格縮放（緊接 rotate／overlay：format、colorchannelmixer 會擋住逐格尺寸變化，所以放在不透明度／淡入淡出之後）
        _p0 = _RS.pad_for(SHP, BWp) if SHP else 0                      # pipshape：有陰影＝圖是外擴過的（BWp＋2pad），逐格縮放的目標也要含 pad
        if any((q['bw'] + 2 * q['pad'], q['bh'] + 2 * q['pad']) != (BWp + 2 * _p0, BHp + 2 * _p0) for q in KF):
            c += ",scale=w='%s':h='%s':eval=frame:flags=lanczos" % (_steps([q['bw'] + 2 * q['pad'] for q in KF], -skip), _steps([q['bh'] + 2 * q['pad'] for q in KF], -skip))
            if not rgba and not any(q['rot'] for q in KF): c += ':out_color_matrix=bt709:out_range=tv'; DYN709 = True   # pipshape：沒旋轉的逐格縮放後面不能再接固定大小的 scale（ffmpeg 9 會把畫面釘回第一格大小＝縮放沒動）→ 色彩矩陣併進逐格縮放
        if any(q['rot'] for q in KF):                                  # 有旋轉：外框固定＝最大那格，內容在外框正中 → 位置＝框中心 − 外框一半；c=none 不清外框（角度在變＝前幾格殘影）→ 填透明
            RW, RH = max(q['rw'] for q in KF), max(q['rh'] for q in KF); _sz = [(q['bw'] + 2 * q['pad'], q['bh'] + 2 * q['pad']) for q in KF]; _un = ''
            if len(set(_sz)) > 1:                                      # wintest77：大小也在變——ffmpeg 9.1（Windows 內附）的 rotate 遇到逐格換尺寸直接報錯（整支輸出失敗）→ 先補透明邊成固定大小再轉；先預乘再轉回來，邊緣才不會混到黑
                PW, PH = max(RW, max(a_ for a_, _ in _sz)), max(RH, max(b_ for _, b_ in _sz))
                c += ",pad=w=%d:h=%d:x='(ow-iw)/2':y='(oh-ih)/2':color=black@0:eval=frame,format=gbrap,premultiply=inplace=1" % (PW + PW % 2, PH + PH % 2); _un = ',unpremultiply=inplace=1'
            c += ",rotate=a='(%s)*%.10f':ow=%d:oh=%d:c=black@0" % (_steps([q['rot'] for q in KF], -skip, '%.6f'), math.pi / 180.0, RW, RH) + _un
            xs = [q['x'] + q['rw'] // 2 - RW // 2 for q in KF]; ys = [q['y'] + q['rh'] // 2 - RH // 2 for q in KF]
        else: xs = [q['x'] for q in KF]; ys = [q['y'] for q in KF]   # 沒旋轉：overlay 直接吃逐格大小的圖（rotate 角度 0 也會把邊糊 1 px，不用它）
        x = "'%s'" % _steps(xs, o['f0'] - fbase); y = "'%s'" % _steps(ys, o['f0'] - fbase)
    else:
        x, y = g['x'], g['y']
        if rot: c += ',rotate=a=%.8f:ow=%d:oh=%d:c=none' % (rot * math.pi / 180.0, RW, RH)
    lab = 'ov%d' % idx
    c += (',setpts=PTS+%.6f/TB[%s]' if rgba else (',format=yuva420p' if DYN709 else ',scale=out_color_matrix=bt709:out_range=tv,format=yuva420p') + ',setpts=PTS+%.6f/TB[%s]') % (max(0, o['f0'] - fbase) / FPS, lab)
    return c, lab, x, y


BLEND_FF = {'screen': 'screen', 'multiply': 'multiply', 'lighten': 'lighten'}
_FCOPT = []


def fc_args(fc, name):
    """alpha2：filter_complex 太長（關鍵影格的逐格表）＝寫成檔案讀（Windows 命令列上限 32767 字元）。ffmpeg ≥7 是 -/filter_complex、≤6 是 -filter_complex_script
    （同 main.js winff：不看版本字串，最小 filter 試跑一次決定）。短的照舊放命令列（舊專案指令一字不差）。"""
    if len(fc) < 12000: return ['-filter_complex', fc]
    os.makedirs(SEGD, exist_ok=True); f = os.path.join(SEGD, name)
    with open(f, 'w', encoding='utf-8') as fh: fh.write(fc)
    if not _FCOPT:
        t = os.path.join(SEGD, 'fcprobe.txt')
        with open(t, 'w', encoding='utf-8') as fh: fh.write('[0:v]null[o]')
        ok = subprocess.run([FF, '-v', 'error', '-f', 'lavfi', '-i', 'nullsrc=s=16x16:d=0.04', '-/filter_complex', t, '-map', '[o]', '-f', 'null', '-'], capture_output=True).returncode == 0
        _FCOPT.append('-/filter_complex' if ok else '-filter_complex_script')
    used.add(name); return [_FCOPT[0], f]


def stage2(src, fbase, nfr, out):
    """第 2 階段：src（V1 已接好，成片格 fbase 起 nfr 格）→ 疊 V2…（由下往上）→ 字幕 → 字卡 → out（mov，聲音照抄）。"""
    inp, parts, cur, k = ['-i', src], [], '0:v:0', 0
    ovs = [o for o in OVS if o['f0'] < fbase + nfr and o['f0'] + o['nf'] > fbase]
    for o in ovs:
        k += 1; bm = BLEND_FF.get(o.get('blend')); c, lab, x, y = ov_chain(o, k, fbase, nfr, inp, rgba=bool(bm)); parts.append(c); k = inp.count('-i') - 1   # pipshape：形狀會多吃幾個 PNG 輸入
        if not bm: parts.append('[%s][%s]overlay=x=%s:y=%s:format=yuv420:eof_action=pass:repeatlast=0[s2v%d]' % (cur, lab, x, y, k)); cur = 's2v%d' % k; continue
        # alpha2 D7 混合模式（計畫 §五-5）：疊加層放到全畫面透明畫布（straight）→ 跟底（gbrp＝709 編碼值）做 blend＝「整片都套用」的結果 →
        #   疊加的 alpha（含不透明度／淡入淡出）接回去 → overlay＝底×(1−a)＋混合(底, 疊)×a（＝計畫的 maskedmerge，同式）
        parts.append('color=c=black@0:s=%dx%d:r=%d/%d:d=%.6f,format=rgba[cv%d]' % (W, H, FPS_N, FPS_D, (nfr + 1) / FPS, k))
        parts.append('[cv%d][%s]overlay=x=%s:y=%s:format=rgb:eof_action=pass:repeatlast=0,trim=end_frame=%d,split[oc%d][oa%d]' % (k, lab, x, y, nfr, k, k))
        parts.append('[oa%d]alphaextract[om%d]' % (k, k))
        parts.append('[%s]scale=in_color_matrix=bt709:in_range=tv,format=gbrp,split[ob%d][oq%d]' % (cur, k, k))
        parts.append('[oc%d]format=gbrp[og%d]' % (k, k))
        parts.append('[ob%d][og%d]blend=all_mode=%s[ox%d]' % (k, k, bm, k))
        parts.append('[ox%d][om%d]alphamerge[oy%d]' % (k, k, k))
        parts.append('[oq%d][oy%d]overlay=format=gbrp,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[s2v%d]' % (k, k, k)); cur = 's2v%d' % k
    caps, cards = [], []
    if not OSD_TEXT:
        for sg in ALL_SEGS:
            if sg['st'] + sg['nfr'] <= fbase or sg['st'] >= fbase + nfr: continue
            for cp in reel_text.seg_captions(sg['it'], SETTINGS, sg['nfr'] / FPS, W, H, PNGD):
                caps.append(dict(cp, g0=sg['st'] + int(round(cp['t0'] * FPS)) - fbase, g1=sg['st'] + int(round(cp['t1'] * FPS)) - fbase))
        if CARDS: cards = reel_text.seg_cards(CARDS, fbase, nfr, FPS, W, H, PNGD, PROJ)
    for cp in caps + cards:
        for _fp in (cp['png'], cp['png'][:-4] + '.json') + ((cp['mask'],) if cp.get('mask') else ()):
            try: os.utime(_fp, None)
            except OSError: pass
    for j, cp in enumerate(caps):                                      # 字幕：疊加之上（D3 甲：字幕列在 V2 上面）
        k += 1; inp += ['-i', cp['png']]
        parts.append('[%d:v:0]scale=out_color_matrix=bt709:out_range=tv,format=yuva420p[c2_%d]' % (k, j))
        parts.append("[%s][c2_%d]overlay=x=%d:y=%d:format=yuv420:eof_action=repeat:enable='between(t,%.5f,%.5f)'[s2c%d]" % (cur, j, cp['x'], cp['y'], (cp['g0'] - 0.5) / FPS, (cp['g1'] - 0.5) / FPS, j)); cur = 's2c%d' % j
    glassed = set()
    for j, cp in enumerate(cards):                                     # 字卡：最上層
        en = 'between(t,%.5f,%.5f)' % ((cp['f0'] - 0.5) / FPS, (cp['f1'] - 0.5) / FPS)
        if cp.get('mask') and cp['cid'] not in glassed:                # cardb2：玻璃字卡——先模糊底下畫面（整張卡一次）
            glassed.add(cp['cid']); gp, cur = glass_parts(cur, inp, [c for c in cards if c.get('mask') and c['cid'] == cp['cid']], 'gs%d' % j, W, H, nfr); parts += gp; k = inp.count('-i') - 1
        k += 1; inp += ['-threads', '1', '-i', cp['png']]
        parts.append('[%d:v:0]scale=out_color_matrix=bt709:out_range=tv,format=yuva420p[k2_%d]' % (k, j))
        parts.append("[%s][k2_%d]overlay=x=%d:y=%d:format=yuv420:eof_action=repeat:enable='%s'[s2k%d]" % (cur, j, cp['x'], cp['y'], en, j)); cur = 's2k%d' % j
    parts.append('[%s]trim=end_frame=%d,setpts=PTS-STARTPTS,format=yuv420p,%s[v]' % (cur, nfr, CSET))
    print(common.msg('ex.034') % (len(ovs), len(caps), len(cards)), flush=True)
    tmp = out[:-4] + '.part.mov'
    run([FF, '-v', 'error', '-y'] + inp + fc_args(';'.join(parts), 'fc2.txt') + ['-map', '[v]', '-map', '0:a:0?'] + VENC + ['-c:a', 'copy', '-f', 'mov', tmp])
    os.replace(tmp, out); return len(ovs)


def ov_audio():
    """打開聲音的疊加片段（D4：預設靜音）→ reel_audio.build 的 ov 清單。"""
    out = []
    for o in OVS:
        if o.get('mute', True): continue
        a = _RL.ov_audio(o, FPS, total_frames, src_info(o['path'])['kind'] == 'video' and src_info(o['path'])['has_audio'])   # 規則只有一份（reel_layers.ov_audio＝監視器 overlay_gl.js ovAudio）
        if a: a['file'] = o['path']; out.append(a)
    return out


def cleanup():
    for f in os.listdir(SEGD):                                         # 清掉這次沒用到的舊中繼段／字幕圖
        if f not in used and (f.startswith('seg_') or f.startswith('cap_') or f.startswith('ovimg_') or f.startswith('anim_') or f in ('cat.mov', 'cat2.mov', 'concat.txt')):
            try: os.remove(os.path.join(SEGD, f))
            except OSError: pass


if COVER:                                                              # 封面 JPG：那段的第 CLOCAL 格（709 limited → JPEG 601 full）
    try:
        if STAGE2: _cv2 = os.path.join(SEGD, 'cover2.mov'); stage2(CS['seg'], CS['st'], CS['nfr'], _cv2); CS['seg'] = _cv2   # A5：封面也要有疊加／字幕／字卡
        run([FF, '-v', 'error', '-y', '-i', CS['seg'], '-vf', "select='eq(n\\,%d)',scale=in_color_matrix=bt709:in_range=tv:out_color_matrix=bt601:out_range=pc,format=yuvj420p" % CLOCAL,
             '-frames:v', '1', '-q:v', '2', OUT])
    except RuntimeError as e: done(False, error=str(e)[-800:])
    if not PREVIEW: shutil.rmtree(SEGD, ignore_errors=True)
    prog(100)
    print(common.msg('ex.035') % (OUT, CF, CF / FPS, CS['it'].get('id'), CLOCAL), flush=True)
    done(True, file=OUT, t=round(CF / FPS, 3), frame=CF, segment=CS['it'].get('id'), w=W, h=H)

# ---------- 串接（有溶接 → xfade／acrossfade 重新編碼；沒有 → stream copy）＋聲音 ----------
lst = os.path.join(SEGD, 'concat.txt'); _tc = time.time()
cat = os.path.join(SEGD, 'cat.mov')
NS_TOTAL = int(round(total_frames * SR * FPS_D / FPS_N))
try:
    if any(s['xf'] for s in segs):
        ins, fv, fa = [], [], []
        for j, s in enumerate(segs):
            ins += ['-i', s['seg']]
            fv.append('[%d:v:0]settb=AVTB,setpts=PTS-STARTPTS%s[v%d]' % (j, ',tpad=stop=1:stop_mode=clone' if j == len(segs) - 1 else '', j)); fa.append('[%d:a:0]aformat=sample_fmts=fltp:channel_layouts=stereo,asetpts=PTS-STARTPTS[a%d]' % (j, j))
        cv, ca, clen = 'v0', 'a0', segs[0]['nfr']
        for j in range(1, len(segs)):
            s = segs[j]
            if s['xf']:
                fv.append('[%s][v%d]xfade=transition=fade:duration=%.6f:offset=%.6f,settb=AVTB[w%d]' % (cv, j, s['xf'] / FPS, (clen - s['xf']) / FPS, j))
                fa.append('[%s][a%d]acrossfade=ns=%d:c1=tri:c2=tri[b%d]' % (ca, j, int(round(s['xf'] * SR * FPS_D / FPS_N)), j))
                clen += s['nfr'] - s['xf']
            else:
                fv.append('[%s][v%d]concat=n=2:v=1:a=0,settb=AVTB[w%d]' % (cv, j, j)); fa.append('[%s][a%d]concat=n=2:v=0:a=1[b%d]' % (ca, j, j))
                clen += s['nfr']
            cv, ca = 'w%d' % j, 'b%d' % j
        fv.append('[%s]fps=%d/%d,trim=end_frame=%d,setpts=PTS-STARTPTS,format=yuv420p,%s[vout]' % (cv, FPS_N, FPS_D, total_frames, CSET))
        fa.append('[%s]apad,atrim=end_sample=%d,aformat=sample_fmts=s16[aout]' % (ca, NS_TOTAL))
        print(common.msg('ex.036') % nx, flush=True)
        # s3win2：聲音、影像分兩次串（聲音先做成 cat_a.mov，影像那次當普通輸入直接 map，不進 filter graph）。
        # FFmpeg 6.1 之前（vf_xfade 的 activate 在 e62824835d「rewrite activate inputs handling」2023-06-02 才改寫）用 ff_outlink_get_status(第一路)
        # 判斷 A 結束：同一張 graph 裡有聲音時，讀檔順序讓 A 的 EOF 狀態比 A 還沒取完的畫面先到 → xfade_is_over、丟掉剩下的 A 直接放 B
        # （溶接約 7 格就跳滿 B；Windows PATH 上 AutoPod 附的 2023-04 版就是）；舊版 xfade 也會少最後 1 格 → 最後一段 tpad 補 1 格（被 trim 切掉，新版不變）。
        # 新版（2025-07、9.1）影像逐格、聲音解碼後逐樣本都與合在一起時相同（內部開發報告）。
        cat_a = os.path.join(SEGD, 'cat_a.mov')
        run([FF, '-v', 'error', '-y'] + ins + ['-filter_complex', ';'.join(fa), '-map', '[aout]', '-c:a', 'pcm_s16le', '-f', 'mov', cat_a])
        run([FF, '-v', 'error', '-y'] + ins + ['-i', cat_a, '-filter_complex', ';'.join(fv), '-map', '[vout]', '-map', '%d:a:0' % len(segs)] + VSEG + ['-c:a', 'pcm_s16le', '-f', 'mov', cat])
    else:
        open(lst, 'w', encoding='utf-8').write(common.concat_list([s['seg'] for s in segs], [s['nfr'] for s in segs], (FPS_N, FPS_D)))   # exportsync：每段寫死 duration＝格數÷fps（不靠各段容器長度，訪談 export_mp4 同一支）；Windows 路徑改用 /
        run([FF, '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', lst, '-c', 'copy', cat])
    if STAGE2:                                                         # A5 第 2 階段：整條時間軸疊 V2…、字幕、字卡
        _t2 = time.time(); cat2 = os.path.join(SEGD, 'cat2.mov'); stage2(cat, 0, total_frames, cat2); cat = cat2; TM['疊加（第 2 階段）'] = time.time() - _t2
    prog(95, '（串接完成）')
    tmp = OUT[:-4] + '.part.mp4'
    final = lambda X, amap: run([FF, '-v', 'error', '-y', '-i', cat] + X + ['-map', '0:v:0', '-map', amap, '-c:v', 'copy'] + CTAGS + AARGS + ['-movflags', '+faststart', '-f', 'mp4', tmp])
    AUD_OK = False
    try:
        import reel_audio
    except Exception as e:
        reel_audio = None; print(common.msg('ex.037') % e, flush=True)
    if reel_audio is not None:                                         # W-AUDIO：片段 gain／淡入淡出、音樂、人聲閃避、響度標準化
        try:
            os.environ['EDITDESK_PROJ'] = PROJ
            mj = common.rpath(PROJ, 'music.json'); music = []
            if os.path.exists(mj):
                try: jm = common.load_json(mj); music = reel_text.shift_items([m for m in ((jm.get('music') if isinstance(jm, dict) else jm) or []) if isinstance(m, dict)], reel_text.lead_s(PROJ), True)
                except Exception as e: WARNINGS.append(common.msg('ex.038') % e)
            st_it = [s['it'] for s in segs]; bounds = [(s['st'] / FPS, (s['st'] + s['nfr']) / FPS) for s in segs]
            try:
                import reel_data as _RD; voice = reel_text.shift_items(_RD.read_voice_doc(PROJ), reel_text.lead_s(PROJ), True)
            except Exception as e: voice = []; WARNINGS.append(common.msg('ex.039') % e)
            kw = dict(fps=FPS, sr=SR, voice_in=0, bounds=bounds, voice=voice, ov=ov_audio(), joins=JOINS, probe=lambda f: float((probe_json(f).get('format') or {}).get('duration') or 0) if any(x.get('codec_type') == 'audio' for x in probe_json(f).get('streams', [])) else 0)
            VSRC = cat
            if STEMS:                                                   # H2c：開著的分軌照片段的錄音機區間疊到原音上（之後片段音量、淡入淡出、微淡化照舊）
                _tv = time.time(); recs = [(s['rec'] if s.get('rec') is not None else reel_audio.main_pos(MMIX, s['path'], s['a0'])) if reel_audio.clip_src(s['it'], s['path'], MMIX, s['inf']['kind']) == 'main' else None for s in segs]
                recs = [None if r is None else r - (MMIX.get('main_offset_s') or 0.0) for r in recs]
                rows = reel_audio.spk_rows(st_it, bounds, [s['ns'] for s in segs], recs, SR)
                VSRC = reel_audio.spk_mix(FF, cat, rows, STEMS, SETTINGS.get('tracks'), SR, int(round(TOTAL_S * SR)), os.path.join(SEGD, 'voice_spk.wav'), log=lambda m: print(m, flush=True)) or cat
                TM['分軌'] = time.time() - _tv
            _tv = time.time(); VPRE = reel_audio.voice_prerender(FF, VSRC, st_it, bounds, TOTAL_S, SR, os.path.join(SEGD, 'voice_pre.wav'), JOINS, log=lambda m: print(m, flush=True)) or (VSRC if VSRC != cat else None)   # H2b：段數多＝原音那道先分批處理
            if VPRE and VPRE != VSRC: TM['原音分批'] = time.time() - _tv
            PREOK = bool(VPRE) and VPRE != VSRC                         # True＝原音那道已處理好；VPRE＝VSRC＝分軌疊好但還沒處理（段數少，照舊一張圖做）
            mpre, kwf, fin_in = (['-i', VPRE], dict(kw, pre=PREOK), ['-i', VPRE]) if VPRE else (['-i', cat], kw, [])
            if VPRE: kwf['voice_in'] = 1                                # 成片那次：第 0 個輸入是 cat（影像），第 1 個是原音
            meas = None
            if not PREVIEW:
                pre = reel_audio.build(st_it, music, SETTINGS, TOTAL_S, norm=False, **dict(kw, pre=PREOK))
                if pre and (SETTINGS.get('audio') or {}).get('loudnorm', True): meas = reel_audio.measure(FF, mpre, pre)
            B = reel_audio.build(st_it, music, SETTINGS, TOTAL_S, measured=meas, **kwf)
            if B: AUD_NOTES[:] = B.get('notes') or []; print(common.msg('ex.040') + common.msg('ex.010').join(AUD_NOTES), flush=True); final(fin_in + B['inputs'] + ['-filter_complex', B['filter']], B['out'])
            elif VPRE: final(fin_in, '1:a:0')                           # S2：不用再混（沒開響度標準化、沒音樂）時，分軌／分批處理好的原音照樣要進成片（以前這裡拿串接檔的聲音＝分軌整個沒出現）
            else: final([], '0:a:0')
            AUD_OK = True
        except Exception as e:
            print('  reel_audio 失敗，改用舊的混音：%s' % str(e).splitlines()[-1][:200] if str(e) else e, flush=True); WARNINGS.append('聲音處理（reel_audio）失敗，改用舊混音（沒有閃避／響度標準化）')
    if not AUD_OK:
        MIX, MNOTE = music_mix(TOTAL_S)
        if MNOTE: print(MNOTE, flush=True)
        if MIX:
            try: final(MIX, '[aout]')
            except RuntimeError as e:                                     # 舊版 ffmpeg 的 alimiter 沒有 latency／amix 沒有 normalize：拿掉限幅器再試
                print(common.msg('ex.041') % str(e).splitlines()[-1][:160], flush=True)
                final([x.replace('alimiter=limit=0.97:level=false:latency=1,', '') for x in MIX], '[aout]')
        else: final([], '0:a:0')
    os.replace(tmp, OUT); TM['串接與聲音'] = time.time() - _tc - TM.get('疊加（第 2 階段）', 0.0)
    if RNG:                                                            # 只輸出範圍：整支做好後依幀裁切（影像 trim 到幀、聲音 atrim 到同一秒數），重新編碼一次
        _t3 = time.time(); _f0, _f1 = RNG; _tmp2 = OUT[:-4] + '.rng.mp4'
        print(common.msg('ex.227') % (_f0 / FPS, _f1 / FPS, _f1 - _f0), flush=True)
        run([FF, '-v', 'error', '-y', '-i', OUT, '-vf', 'trim=start_frame=%d:end_frame=%d,setpts=PTS-STARTPTS,%s' % (_f0, _f1, CSET), '-af', 'atrim=start=%.6f:end=%.6f,asetpts=PTS-STARTPTS' % (_f0 * FPS_D / FPS_N, _f1 * FPS_D / FPS_N)]
            + VENC + AARGS + ['-movflags', '+faststart', '-f', 'mp4', _tmp2])
        os.replace(_tmp2, OUT); TM['範圍裁切'] = time.time() - _t3
except RuntimeError as e: done(False, error=str(e)[-800:])

_tq = time.time(); _tc = common.ts_check(OUT, (FPS_N, FPS_D), FP, OUT_FRAMES)   # exportsync：輸出後校對（同訪談）→ 有跳格＝無損重標時間；修不了＝輸出失敗並說明
if _tc['ok']: print(common.msg('ex.238') % (_tc['frames'], _tc['av_s'] or 0.0, time.time() - _tq), flush=True)
elif common.ts_fix(OUT, (FPS_N, FPS_D), FF, FP, OUT_FRAMES).get('fixed'): print(common.msg('ex.239') % (_tc['njumps'], _tc['drift'], time.time() - _tq), flush=True)
else: done(False, file=OUT, error=common.msg('ex.241') % (common.msg('ex.242') % (_tc['frames'], OUT_FRAMES, _tc['njumps'], _tc['drift'], _tc['av_s'] if _tc['av_s'] is not None else '?')))
TM[common.msg('ex.245')] = time.time() - _tq
r = subprocess.run([FP, '-v', 'error', '-select_streams', 'v:0', '-count_packets', '-show_entries', 'stream=nb_read_packets,width,height,color_range,color_space,color_transfer,color_primaries', '-of', 'json', OUT], capture_output=True, text=True)
vs = (json.loads(r.stdout or '{}').get('streams') or [{}])[0]
got = int(vs.get('nb_read_packets') or 0)
cleanup()
if not PREVIEW: shutil.rmtree(SEGD, ignore_errors=True)
prog(100)
print(common.msg('ex.042') % (OUT, vs.get('width', 0), vs.get('height', 0), got, OUT_FRAMES, got / FPS, os.path.getsize(OUT) / 1048576, time.time() - t0, common.msg('ex.043') % reused if reused else ''), flush=True)
print(common.msg('ex.044') + common.msg('ex.045').join(common.msg('ex.046') % kv for kv in TM.items()), flush=True)
if got != OUT_FRAMES: done(False, file=OUT, seconds=round(got / FPS, 3), frames=got, error='影格數不符：%d ≠ %d' % (got, OUT_FRAMES))
COLOR = {k: vs.get('color_' + k, '') for k in ('range', 'space', 'transfer', 'primaries')}   # 給測試／呼叫端檢查：應為 tv／bt709／bt709／bt709
FILES = [OUT]
for k, asp in enumerate(EXTRA):                                       # 多比例：同一支腳本帶 --aspect 依序跑（各自的中繼資料夾），進度接在 9:16 後面
    cmd = [sys.executable, '-I', os.path.abspath(__file__), '--project', PROJ, '--aspect', asp]
    print(common.msg('ex.047') % asp, flush=True)
    pr = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace', env=dict(os.environ, PYTHONIOENCODING='utf-8'))
    lastj = None
    for line in pr.stdout:
        line = line.rstrip('\n')
        if line.startswith('進度 '):
            try: pc = int(line[3:].split('%')[0]); print(common.msg('ex.048') % (int(((k + 1) * 100 + pc) / NJOBS), asp), flush=True)
            except Exception: pass
        elif line.startswith('{'): lastj = line
        elif line.startswith('完成 ') or line.startswith('  '): print('  [%s] %s' % (asp, line), flush=True)
    pr.wait()
    try: jj = json.loads(lastj or '{}')
    except Exception: jj = {}
    for w in jj.get('warnings') or []:
        if w not in WARNINGS: WARNINGS.append('[%s] %s' % (asp, w))
    if jj.get('ok'):
        FILES.append(jj['file'])
        if jj.get('frames') != OUT_FRAMES: WARNINGS.append(common.msg('ex.049') % (asp, jj.get('frames'), OUT_FRAMES))
    else: WARNINGS.append(common.msg('ex.050') % (asp, str(jj.get('error') or common.msg('ex.051'))[-300:]))
if EXTRA: print(common.msg('ex.052'), flush=True)
done(True, file=OUT, files=FILES, seconds=round(OUT_FRAMES / FPS, 3), frames=OUT_FRAMES, color=COLOR, preset=PRESET, platforms=PLATS, audio=AUD_NOTES)
