"""Reels 直式交棒（2026-11-05 作者）：把 <專案>/reel/story.json 輸出成 Premiere XML（FCP7 xmeml）＋ Final Cut Pro（FCPXML 1.10），帶構圖裁切。
python -I core/reel_xml.py --project <專案資料夾> [--format both|premiere|fcpxml]（沒給＝照 deliver.project.targets，同訪談 export_handoff）
輸出：exports/<名>_reel_premiere.xml、exports/<名>_reel.fcpxml、字幕圖 exports/<名>_reel_captions/*.png（整張 W×H 透明，放 100% 就在對的位置）。
跟 reel_render.py 同一套算法（成片 MP4 與交棒檔對得上）：
  - 序列＝output 寬高／幀率（預設 1080×1920 30p）；每段長度 round((out−in)/speed×fps) 幀；溶接重疊／淡入淡出幀數同 reel_render
  - 構圖 crop {cx, cy, zoom}：旋轉後的來源畫面上，zoom 1＝能塞進來源的最大 9:16 框 → 換成「縮放＋位置」：
      s＝W／框寬（輸出像素／來源像素），框中心對到畫面中心 → 位移（序列像素，往右／往下為正）＝s×(來源中心−框中心)
    Premiere：Basic Motion Scale＝s×100；Center＝位移／素材寬高（horiz 往右正、vert 往下正）
    FCP：預設 conform＝fit 會先縮放 → scale＝s／fit 倍數；position＝位移／畫面高×100（% of frame height，Y 往上為正）
  - Ken Burns kb：跟 reel_render zoompan 同式（in／out 縮放 1→1+A、left／right 固定 1+A 左右平移），頭尾兩個關鍵影格（線性，跟成片一致）
  - 速度：Premiere Time Remap（speed %）；FCP timeMap
  - 轉場：dissolve＝在接點置中的 Cross Dissolve（長度＝重疊幀數，兩邊用自己素材的把手）；fade＝Premiere 單邊 Cross Dissolve（start-black／end-black）、FCP 片段透明度淡入淡出
  - 字幕：reel_text 畫的字（手打＋語音字幕，跟成片同樣式）合成整張透明 PNG，放上面一軌（不是可改字的文字圖層）
  - 聲音：片段原音（mute 不放）＋ gain_db；音樂（reel/music.json）放下面的音軌；FCP 另帶片段淡入淡出
  - v0.5.21 多軌：多機訪談專案用主混音的段 → Premiere 原音照放但停用、主混音放 A3／A4（錄音機秒＝素材秒 − offset）；FCP 片段只放畫面、主混音接在下面（lane -1）；
    旁白（reel/voice.json）Premiere 自己一對音軌、FCP lane -2；音樂 FCP lane -3 起；軌道 M／S（settings.tracks）＝那軌的片段停用（enabled FALSE／0）
  - A5（N1）V2 以上疊加影像軌（reel/layers.json）：Premiere＝V1 上面每條疊加軌一條影像軌（同一軌重疊就再開一條），字幕軌往上推；
      每個片段 Basic Motion（Scale＝框寬／裁切寬、Center、Rotation）＋Crop（左右上下 %）＋Opacity（淡入淡出關鍵影格）；打開聲音的另放一對音軌。
    FCP＝接在 anchor 時間那段 spine 片段上的 connected clip，lane 1…n（字幕 lane 往上推到 n+1 起），adjust-crop trim＋adjust-transform（position／scale／rotation）＋adjust-blend（淡入淡出）。
  - N1 分軌取代主混音（同 MP4）：講話者分軌開著＝主混音片段設停用（不刪、等速且無曲線的段）；分軌音量＝片段音量＋軌道 dB＋母專案講話者校正 trim；校正的反相／延遲出 warnings。
帶不過去（在剪輯軟體裡重做）：調色、Log 還原、人聲優化與 EQ（片段與旁白）、人聲閃避、-14 LUFS 響度、音樂淡入淡出、溶接時的聲音交叉淡化（前四項與響度、閃避都會出 warnings）。
最後一行 JSON {ok, files, seconds, frames, warnings}。
未實測：本機有 Premiere 2026 但沒有可自動匯入的介面、沒有 Final Cut Pro → 只做結構自檢（XML 合法、FCPXML 用 DTD 1.10 驗證過格式、時間對齊影格、總長＝成片）；
       Premiere Center 的單位與關鍵影格時間基準、FCP 的 timeMap／接在片段上的字幕與音樂位置，要匯入後跟成片 MP4 對照。"""
import glob, hashlib, json, math, os, subprocess, sys
from fractions import Fraction
from urllib.parse import quote
from xml.sax.saxutils import escape as _esc
import xml.etree.ElementTree as ET
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common, reel_text
try: import reel_layers as _RL                                         # A5 疊加影像軌
except Exception: _RL = None

TRANS_ALL = ('fade', 'dissolve', 'flashw', 'flashb', 'pushl', 'pushr', 'pushu', 'pushd', 'zoomin', 'zoomout', 'wipel', 'wiper', 'wipeu', 'wiped', 'circle', 'shake')
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
PROJ, args = common.parse_project()


def opt(n, d=None): return args[args.index(n) + 1] if n in args else d
def escape(s): return _esc(str(s), {'"': '&quot;'})
def done(ok, **kw):
    w = list(dict.fromkeys(WARN + reel_text.WARN))
    if w: kw['warnings'] = w
    print(json.dumps(dict(ok=ok, **kw), ensure_ascii=False), flush=True); sys.exit(0 if ok else 1)


WARN = []
spec, tools = common.load_spec(PROJ), common.load_tools()
FORMAT = opt('--format')
if FORMAT not in ('both', 'premiere', 'fcpxml'):                       # 沒指定：照「交棒目標」deliver.project.targets（同 export_handoff）
    tg = common.get_path(spec, 'deliver.project.targets', None); tg = [str(x) for x in tg] if isinstance(tg, list) and tg else ['premiere', 'fcp']
    pr, fc = ('premiere' in tg or 'resolve' in tg), 'fcp' in tg
    FORMAT = 'both' if (pr and fc) or not (pr or fc) else 'premiere' if pr else 'fcpxml'
    if 'capcut' in tg: print(common.msg('ex.104'), flush=True)
FP = tools.get('ffprobe', 'ffprobe')
oc = spec['output']; NUM, DEN = int(oc.get('fps_num', 30)), int(oc.get('fps_den', 1)); FPS = NUM / DEN; FQ = common.FPS_FRAC(NUM, DEN)   # 秒→幀一律 common.sec_to_frames(…, FQ)（2026-11-06 精確時間）
W, H = int(oc.get('width', 1080)), int(oc.get('height', 1920)); AR = W / H
TB = round(FPS); NTSC = 'TRUE' if DEN != 1 else 'FALSE'; RATE = '<rate><timebase>%d</timebase><ntsc>%s</ntsc></rate>' % (TB, NTSC)
SETTINGS = reel_text.load_settings(PROJ)
IMG_EXT = ('.jpg', '.jpeg', '.png', '.heic', '.heif', '.webp', '.tif', '.tiff', '.bmp', '.gif', '.apng')
name = common.export_base(PROJ)                                       # 子專案＝母專案_子專案（F1）
EXP = os.path.join(PROJ, 'exports'); CAPD = os.path.join(EXP, '%s_reel_captions' % name); os.makedirs(CAPD, exist_ok=True)


# ---------- 讀故事（同 reel_render：story.json → media id → 檔案） ----------
story_f = common.rpath(PROJ, 'story.json')
if not os.path.exists(story_f): done(False, error='沒有 reel/story.json（先在影片剪輯排好故事）')
DOC = common.load_json(story_f); story = DOC.get('story', []) if isinstance(DOC, dict) else DOC
if not story: done(False, error='故事是空的')
story = reel_text.fill_lead(story, SETTINGS)                          # reelgap：舊檔 settings.lead_s＝第一段 gap_s
ORG = reel_text.lead_s(PROJ)                                          # 輸出原點（時間軸秒）＝序列第 0 格
MM = {}
for x in (DOC.get('media') if isinstance(DOC, dict) else None) or []:
    if isinstance(x, dict) and x.get('id'): MM[x['id']] = x.get('abs') or (os.path.join(common.media_dir(spec), x['rel']) if x.get('rel') else None)
for f in common.rglob_json(PROJ):
    if os.path.basename(f) == 'story.json': continue
    try: d = common.load_json(f)
    except Exception: continue
    for x in (d.get('media') if isinstance(d, dict) else None) or []:
        if isinstance(x, dict) and x.get('id') and (x.get('abs') or x.get('rel')): MM.setdefault(x['id'], x.get('abs') or os.path.join(common.media_dir(spec), x['rel']))


def resolve(it):
    for k in ('abs', 'path'):
        if it.get(k) and os.path.exists(it[k]): return it[k]
    p = MM.get(it.get('media'))
    if p and os.path.exists(p): return p
    if it.get('media'):
        try:
            import reel_data
            for rel, ab, _ in reel_data.scan(common.media_dir(spec)): MM.setdefault(reel_data.media_id(rel), ab)
        except Exception: pass
        if MM.get(it['media']) and os.path.exists(MM[it['media']]): return MM[it['media']]
    for k in ('rel', 'source'):
        if it.get(k) and os.path.exists(os.path.join(common.media_dir(spec), it[k])): return os.path.join(common.media_dir(spec), it[k])
    done(False, error='片段 %s 找不到素材（media=%s）' % (it.get('id'), it.get('media')))


_pc = {}
def info(path):
    """顯示寬高（旋轉後）、幀率、長度、音訊、時間碼起點（FCP 素材時間從這裡開始）。"""
    if path in _pc: return _pc[path]
    r = subprocess.run([FP, '-v', 'error', '-of', 'json', '-show_streams', '-show_format', path], capture_output=True, text=True, encoding='utf-8', errors='replace')
    try: j = json.loads(r.stdout or '{}')
    except Exception: j = {}
    v = next((s for s in j.get('streams', []) if s.get('codec_type') == 'video'), None); a = next((s for s in j.get('streams', []) if s.get('codec_type') == 'audio'), None)
    kind = 'image' if os.path.splitext(path)[1].lower() in IMG_EXT else 'video'
    rot = 0
    if v:
        for sd in v.get('side_data_list') or []:
            if 'rotation' in sd: rot = int(round(float(sd['rotation'])))
        if not rot and (v.get('tags') or {}).get('rotate'): rot = -int(v['tags']['rotate'])
    rot %= 360; w, h = (int(v.get('width', 0)), int(v.get('height', 0))) if v else (0, 0)
    dw, dh = (h, w) if rot in (90, 270) else (w, h)
    fr = (v or {}).get('r_frame_rate') or '%d/%d' % (NUM, DEN); fn, fd = [int(x) for x in fr.split('/')] if '/' in fr else (NUM, DEN)
    if kind == 'image' or not fn: fn, fd = NUM, DEN
    tcs = ((v or {}).get('tags') or {}).get('timecode') or ((j.get('format') or {}).get('tags') or {}).get('timecode') or ''
    tc0 = (common.tc_parse(tcs, round(fn / fd)) or 0) if kind == 'video' else 0      # ';'＝丟幀，照 SMPTE 扣幀（同 export_fcpxml）
    _pc[path] = {'kind': kind, 'codec': (v or {}).get('codec_name', ''), 'dw': dw, 'dh': dh, 'fn': fn, 'fd': fd, 'dur': float((j.get('format') or {}).get('duration') or 0), 'tc0': tc0,
                 'tcf': tc0 if any(s_.get('codec_tag_string') == 'tmcd' for s_ in j.get('streams', [])) else 0,      # FCPXML 用：只有 QuickTime tmcd 軌 FCP 才讀得到（2026-11-12：Sony XAVC MP4 的 TC 在 rtmd／M01.XML，FCP 當 0 起算 → 寫 TC 會 relink「no shared media range」）
                 'ch': int((a or {}).get('channels') or 0), 'sr': int((a or {}).get('sample_rate') or 48000),
                 'bwf': Fraction(0) if v else common.bwf_start(path)}      # WAV 的 BWF 起點：FCP 照它當素材起點（2026-12-10 fcpmc），FCPXML 的 start 都要加上
    return _pc[path]


def fnum(x, d=0.0):
    try: v = float(x); return v if v == v else d
    except Exception: return d


OVD = os.path.join(EXP, '%s_reel_overlays' % name); OVCONV = []        # alpha1（D6 丙）：NLE 不吃的疊加素材（WebM、GIF／APNG／動態 WebP）轉 ProRes 側檔


def ov_conv(p, x):
    """疊加素材 NLE 開不了／不認透明 → 轉 ProRes 側檔（有透明＝4444 yuva444p10le、沒透明＝422 HQ），只轉用到的那段＋前後 1 秒把手（動圖：從頭轉到用到的長度，會循環）。
    回 (新路徑, 新 in_s)；不用轉＝(p, None)。檔名含來源＋範圍雜湊，同一份不重轉。alphafix Y3：V1 片段也走這裡（x＝{in_s, dur, speed}）。"""
    import reel_data
    ext = os.path.splitext(p)[1].lower(); ai = reel_data.alpha_cached(PROJ, spec, p, 'image' if ext in IMG_EXT else 'video', FP, tools.get('ffmpeg', 'ffmpeg'))
    if not (ext == '.webm' or ai['anim']): return p, None
    FFX = tools.get('ffmpeg', 'ffmpeg'); sp = min(4.0, max(0.25, fnum(x.get('speed'), 1) or 1)); ins = max(0.0, fnum(x.get('in_s'))); need = fnum(x.get('dur')) * sp
    big = False
    if ai['anim']:                                                      # 動圖：loop 濾鏡在記憶體裡重播（動態 WebP 加 -stream_loop 會卡住）；一律換成序列幀率
        a0, ln, pre = 0.0, ins + need + 1.0, []; k = int(math.ceil(ln / max(0.05, ai['anim_dur']))) - 1
        big = k > 0 and ai['anim_n'] * max(1, info(p)['dw'] * info(p)['dh']) * 4 >= 1.5e9   # alphafix G3：太大放不進記憶體＝先轉一輪 ProRes，再 -stream_loop 那一輪（mov 可以）
        vf = ('loop=loop=%d:size=%d,' % (k, ai['anim_n']) if k > 0 and not big else '') + 'fps=%d/%d' % (NUM, DEN)
    else: a0 = max(0.0, ins - 1.0); ln = ins - a0 + need + 1.0; pre = ['-ss', '%.6f' % a0]; vf = 'null'
    dec = reel_data.vpx_dec(info(p).get('codec'), ai['alpha'], FFX)  # 透明 WebM 用 libvpx 解（這支 ffmpeg 沒有＝內建，alphafix Y5）
    enc = ['-c:v', 'prores_ks', '-profile:v', '4444', '-pix_fmt', 'yuva444p10le'] if ai['alpha'] else ['-c:v', 'prores_ks', '-profile:v', '3', '-pix_fmt', 'yuv422p10le']
    key = hashlib.sha1(json.dumps([p, os.path.getmtime(p), round(a0, 4), round(ln, 4), ai['alpha'], NUM, DEN]).encode()).hexdigest()[:8]
    out = os.path.join(OVD, '%s_%s.mov' % (os.path.splitext(os.path.basename(p))[0], key))
    if not (os.path.exists(out) and os.path.getsize(out) > 0):
        os.makedirs(OVD, exist_ok=True); tmp = out[:-4] + '.part.mov'
        one = out[:-4] + '.one.mov'
        cmds = ([[FFX, '-v', 'error', '-y', '-i', p, '-map', '0:v:0', '-vf', vf] + enc + [one], [FFX, '-v', 'error', '-y', '-stream_loop', '-1', '-i', one, '-t', '%.6f' % ln, '-map', '0:v:0', '-c', 'copy', tmp]] if big
                else [[FFX, '-v', 'error', '-y'] + pre + dec + ['-i', p, '-t', '%.6f' % ln, '-map', '0:v:0', '-map', '0:a:0?', '-vf', vf] + enc + ['-c:a', 'pcm_s16le', tmp]])
        for cmd in cmds:
            r = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace')
            if r.returncode != 0:
                WARN.append(_RL.T('reel.ov.handoffConvFail', name=os.path.basename(p), err=r.stderr[-200:]) if _RL else 'ProRes: %s: %s' % (os.path.basename(p), r.stderr[-200:])); return p, None
        os.replace(tmp, out)
        if big:
            try: os.remove(one)
            except OSError: pass
    OVCONV.append({'src': p, 'out': out, 'alpha': ai['alpha']}); return out, ins - a0



# ---------- 每段（同 reel_render 的幀數、轉場公式） ----------
KB_MODES = ('none', 'in', 'out', 'left', 'right', 'up', 'down')
segs = []; pend = 0                                                    # pend＝這段前面的空白格數（reelgap；跳過的片段的空白併給下一段）
for i, it in enumerate(story):
    gap = reel_text.gap_of(it); g = max(0.0, gap - ORG) if i == 0 else gap
    if g > 1e-6: pend += common.sec_to_frames(g, FQ)
    path = resolve(it)
    sp = min(4.0, max(0.25, fnum(it.get('speed'), 1) or 1)); a, b = float(it['in_s']), float(it['out_s'])
    if b <= a: continue
    if os.path.splitext(path)[1].lower() in ('.webm', '.gif', '.png', '.apng', '.webp'):   # alphafix Y3：V1 的 WebM／動圖也轉 ProRes 側檔（NLE 開不了；動圖會動、超過一輪循環）
        path, _ni = ov_conv(path, {'in_s': a, 'dur': (b - a) / sp, 'speed': sp})
        if _ni is not None: a, b = _ni, _ni + (b - a)
    inf = info(path); a0 = a
    if inf['kind'] == 'video': a, b = common.snap_in(a, inf['fn'] / inf['fd'] if inf['fd'] else 0), common.snap_in(a, inf['fn'] / inf['fd'] if inf['fd'] else 0) + (b - a)   # 入點先對齊來源格線（同 reel_render，common.snap_in）
    nfr = common.sec_to_frames((common.sec_q(b) - common.sec_q(a)) / common.sec_q(sp), FQ)
    if nfr < 1: continue
    kb = it.get('kb') if isinstance(it.get('kb'), dict) else {}
    mode = kb.get('mode') if kb.get('mode') in KB_MODES else ('in' if inf['kind'] == 'image' else 'none')
    amt = min(0.5, max(0.0, fnum(kb.get('amount'), 0.12)))
    if amt < 0.001: mode = 'none'
    tr = it.get('trans_in') if isinstance(it.get('trans_in'), dict) else {}
    if (gap and (i == 0 or tr.get('type') == 'dissolve')) or (pend and tr.get('type') == 'dissolve'):   # 空白後的溶接當硬切
        tr = {}; it = {k: v for k, v in it.items() if k != 'trans_in'}
    segs.append({'gap': pend, 'it': it, 'path': path, 'inf': inf, 'sp': sp, 'a': a, 'a0': a0, 'b': b, 'nfr': nfr, 'kb': (mode, amt), 'tt': ('dissolve' if tr.get('type') == 'dissolve' else 'fade') if tr.get('type') in TRANS_ALL else 'cut',   # kacha-50：新轉場（閃白、推、擦除…）交棒時一律當淡入淡出（NLE 沒有同名轉場）
                 'tdur': min(3.0, max(0.0, fnum(tr.get('dur'), 0.3))), 'sec': (b - a) / sp, 'fi': 0, 'fo': 0, 'xf': 0})
    pend = 0
if not segs: done(False, error='故事裡沒有長度 ≥ 1 幀的片段')
for j in range(1, len(segs)):
    s, p = segs[j], segs[j - 1]; df = common.sec_to_frames(s['tdur'], FQ)
    if s['tt'] == 'fade':
        h = max(1, df // 2); s['fi'] = min(h, s['nfr'] // 2)
        if not s['gap']: p['fo'] = min(h, max(0, p['nfr'] - p['fi'] - p['xf']) // 2 if p['fi'] else p['nfr'] // 2)   # 中間有空白＝前一段不跟著淡出
    elif s['tt'] == 'dissolve':
        x = common.sec_to_frames(min(s['tdur'], round(min(s['sec'], p['sec']) * 0.5, 3)), FQ); x = min(x, s['nfr'] - 1, p['nfr'] - 1)
        if x >= 1: s['xf'] = x
        else: WARN.append('片段 %s 太短，溶接改成直接切' % s['it'].get('id'))
st = 0
for j, s in enumerate(segs):
    if j: st -= s['xf']
    st += s['gap']; s['st'] = st; st += s['nfr']
TOTAL = st
# ---------- 只輸出範圍（輸出視窗「只輸出範圍」，reel/settings.json export.range_on＋range）：先算好整條，再把範圍外的片段丟掉、頭尾片段裁到範圍邊界，從 0 重排；範圍起點 RA 秒給音樂／旁白／疊加／字幕當位移 ----------
RA = 0.0
_RF = reel_text.export_range(PROJ, FPS, TOTAL)
for s in segs: s['head'] = 0
if _RF:
    _f0, _f1 = _RF; _keep = []; _tail = 0
    for s in segs:
        _e = s['st'] + s['nfr']
        if _e <= _f0 or s['st'] >= _f1: continue
        if not _keep: s['gap'] = max(0, s['st'] - _f0)                # reelgap：範圍起點到第一個留下的片段之間的空白
        _tail = max(0, _f1 - _e)                                      # 範圍出點在最後留下的片段之後的空白（含超過結尾的部分）
        _d0, _d1 = max(0, _f0 - s['st']), max(0, _e - _f1)
        if _d0: s['a'] += _d0 / FPS * s['sp']; s['a0'] += _d0 / FPS * s['sp']; s['head'] = _d0; s['xf'] = 0; s['fi'] = 0
        if _d1: s['fo'] = 0
        s['nfr'] -= _d0 + _d1; s['b'] = s['a'] + s['nfr'] / FPS * s['sp']; s['sec'] = s['nfr'] / FPS
        if s['nfr'] >= 1: _keep.append(s)
    if not _keep: done(False, error=common.msg('ex.226'))
    segs[:] = _keep; st = 0
    for j, s in enumerate(segs):
        if j: s['xf'] = min(s['xf'], s['nfr'] - 1, segs[j - 1]['nfr'] - 1); st -= s['xf']
        s['fi'] = min(s['fi'], s['nfr'] // 2); s['fo'] = min(s['fo'], s['nfr'] // 2); st += s['gap']; s['st'] = st; st += s['nfr']
    TOTAL = st + _tail; RA = _f0 / FPS
    print(common.msg('ex.228') % (_f0 / FPS, _f1 / FPS, TOTAL), flush=True)
# 每段在時間軸上實際佔的範圍：溶接把接點放在重疊的中間（前段到 cut、後段從 cut 起，轉場吃兩邊的把手）
for j, s in enumerate(segs):
    s['t0'] = s['st'] + (s['xf'] - s['xf'] // 2 if j and s['xf'] else 0)
    nx = segs[j + 1] if j + 1 < len(segs) else None
    s['t1'] = (nx['st'] + nx['xf'] - nx['xf'] // 2) if nx and nx['xf'] else s['st'] + s['nfr']
GAPS = []                                                              # reelgap：序列上沒有主影像的區間 [(起, 迄)]（開頭、中間、尾端）
_pe = 0
for s in segs:
    if s['t0'] > _pe: GAPS.append((_pe, s['t0']))
    _pe = s['t1']
if TOTAL > _pe: GAPS.append((_pe, TOTAL))


# 片尾超出素材保護（2026-11-06，同 export_pr_stack 0.5.4）：入點＋經過的素材幀超過素材長度 → 超出部分留空（黑畫面）並印注意，時間軸總長不變
def src_in(s): return common.sec_to_frames(s['a'], FQ) + round((s['t0'] - s['st']) * common.sec_q(s['sp']))     # 這段在素材裡的入點（序列幀）
for j, s in enumerate(segs):
    s['cut'] = 0
    if s['inf']['kind'] != 'video' or not s['inf']['dur']: continue
    L = s['t1'] - s['t0']; spq = common.sec_q(s['sp']); i0 = src_in(s); avail = common.sec_to_frames(s['inf']['dur'], FQ)
    over = i0 + round(L * spq) - avail
    if over <= 0: continue
    cut = min(L, -(-over // spq))                                     # 超出的素材幀 → 時間軸幀（進位）
    while cut < L and i0 + round((L - cut) * spq) > avail: cut += 1
    s['cut'] = cut; WARN.append(common.msg('ex.105') % (s['it'].get('id'), cut)); print(common.msg('ex.106') + WARN[-1], flush=True)
    if j + 1 < len(segs) and segs[j + 1]['xf']: WARN.append('片段 %s 片尾不夠，接下一段的溶接會溶到黑畫面' % s['it'].get('id'))


# ---------- vmulti：正片影像多軌（2026-12-04 作者） ----------
# 訪談交棒出來的正片（reel_data.cam_tracks 有 ≥2 台）：每台攝影機一條影像軌（順序＝訪談數字鍵順序，V1＝第一台）。
# 每段在「這一刻有畫面的每一台」各放一個片段、時間對齊：目前用的那台啟用，其他停用（進剪輯軟體後啟用另一條軌的片段＝換機位）。
# 備用片段不帶構圖／效果（置中填滿）。其他專案 CAMS＝[]＝輸出跟以前逐字相同。
CAMS = []; _cby = {}
if isinstance(spec, dict) and isinstance(spec.get('parent'), dict) and spec['parent'].get('handoff'):
    try:
        import reel_data
        _cm = [{'id': reel_data.media_id(rel), 'rel': rel, 'abs': ab, 'kind': kind} for rel, ab, kind in reel_data.list_files(spec)[0]]
        reel_data.rec_offsets(spec, _cm); CAMS = reel_data.cam_tracks(PROJ, spec, _cm); _cby = {m['id']: m for m in _cm}
        for _c in CAMS:
            for _f in _c['files']: _cby[_f]['dur'] = info(_cby[_f]['abs'])['dur']
    except Exception as e:
        CAMS = []; WARN.append('攝影機分軌帶不過去（%s），影像放在同一條軌' % str(e)[-120:])
NCAM = len(CAMS); NV = max(1, NCAM)                                   # NV＝主影像佔幾條軌（沒有多機位＝1）
for s in segs:
    s['cam'] = None; s['alts'] = []
    if not NCAM or s['inf']['kind'] != 'video': continue
    cur = reel_data.cam_of(CAMS, s['it'].get('media'))
    if cur is None or os.path.normcase(os.path.abspath(_cby[s['it']['media']]['abs'])) != os.path.normcase(os.path.abspath(s['path'])): continue
    s['cam'] = cur
    for i in range(NCAM):
        if i == cur: continue
        alt, _why = reel_data.cam_switch(s['it'], CAMS, _cby, i)
        if not alt: continue
        pa = _cby[alt['media']]['abs']; ia = info(pa)
        if ia['kind'] != 'video' or not ia['dur']: continue
        a2 = common.snap_in(float(alt['in_s']), ia['fn'] / ia['fd'] if ia['fd'] else 0)
        if common.sec_to_frames(a2, FQ) + round((s['t1'] - s['cut'] - s['st']) * common.sec_q(s['sp'])) > common.sec_to_frames(ia['dur'], FQ): continue   # 那台的檔在這段結尾前就沒了：不放
        s['alts'].append(dict(s, it={'id': s['it'].get('id'), 'media': alt['media'], 'crop': reel_data.default_crop()}, path=pa, inf=ia, a=a2, a0=float(alt['in_s']), b=a2 + (s['b'] - s['a']), kb=('none', 0), cam=i, alts=[]))


# ---------- 構圖 → 縮放＋位移 ----------
def card(s):
    """compose（0.5.87，待裁示 #6）：卡片段＝(來源範圍 fx,fy,fw,fh 比例, 卡片 px,py,cw,ch 序列像素)；不是卡片＝None。
    幾何＝reel_render.frame_geo（卡片寬 width×W、高上限 62%、cy、水平置中）。交棒只帶「卡片層」：裁切＋縮放＋位置；圓角、陰影、模糊背景不帶（warnings 一句）。"""
    fm = s['it'].get('frame')
    if not isinstance(fm, dict) or not fm.get('on') or fnum(fm.get('v')) < 2: return None
    inf = s['inf']; dw, dh = inf['dw'] or W, inf['dh'] or H
    fx, fy = min(0.98, max(0.0, fnum(fm.get('x'), 0.1))), min(0.98, max(0.0, fnum(fm.get('y'), 0.1))); fw, fh = min(1.0 - fx, max(0.02, fnum(fm.get('w'), 0.8))), min(1.0 - fy, max(0.02, fnum(fm.get('h'), 0.8)))
    asp = (dw * fw) / max(1.0, dh * fh); cw = W * min(1.0, max(0.5, fnum(fm.get('width'), 0.88))); ch = cw / asp
    if ch > H * 0.62: ch = H * 0.62; cw = ch * asp
    cw, ch = max(2, int(cw) // 2 * 2), max(2, int(ch) // 2 * 2)
    px = int((W - cw) / 2) // 2 * 2; py = int(min(H - ch, max(0, min(1.0, max(0.0, fnum(fm.get('cy'), 0.45))) * H - ch / 2))) // 2 * 2
    return (fx, fy, fw, fh), (px, py, cw, ch)


def geom(s, p):
    """p＝這段進度 0～1（Ken Burns 用）→ (總縮放 s×z〔輸出像素／來源像素〕, 位移 x, y〔序列像素，右／下為正〕)。"""
    inf = s['inf']; dw, dh = inf['dw'] or W, inf['dh'] or H; c = s['it'].get('crop') if isinstance(s['it'].get('crop'), dict) else {}
    cd = card(s)
    if cd:                                                         # 卡片：範圍中心對到卡片中心、範圍寬＝卡片寬（裁切另外帶）
        (fx, fy, fw, fh), (px, py, cw, ch) = cd; sc = cw / (fw * dw)
        ox = (px + cw / 2 - W / 2) + sc * (dw / 2 - (fx + fw / 2) * dw); oy = (py + ch / 2 - H / 2) + sc * (dh / 2 - (fy + fh / 2) * dh)
        mode, A = s['kb']; z, shx, shy = 1.0, 0.0, 0.0
        if mode == 'in': z = 1 + A * p
        elif mode == 'out': z = 1 + A - A * p
        elif mode in ('left', 'right'): z = 1 + A; shx = W * (z - 1) * ((p - 0.5) if mode == 'left' else (0.5 - p))
        elif mode in ('up', 'down'): z = 1 + A; shy = H * (z - 1) * ((p - 0.5) if mode == 'up' else (0.5 - p))
        return sc * z, ox * z + shx, oy * z + shy
    cx = min(1.0, max(0.0, fnum(c.get('cx'), 0.5))); cy = min(1.0, max(0.0, fnum(c.get('cy'), 0.5))); zm = max(0.25, fnum(c.get('zoom'), 1) or 1)
    bw0, bh0 = (dh * AR, dh) if dw / dh >= AR else (dw, dw / AR); bw, bh = bw0 / zm, bh0 / zm
    x0 = min(max(cx * dw - bw / 2, min(0, dw - bw)), max(0, dw - bw)); y0 = min(max(cy * dh - bh / 2, min(0, dh - bh)), max(0, dh - bh))   # fx86：zoom <1 框比來源大＝畫面在框內可移（不出框）
    sc = W / bw; ox, oy = sc * (dw / 2 - (x0 + bw / 2)), sc * (dh / 2 - (y0 + bh / 2))
    mode, A = s['kb']; z, shx, shy = 1.0, 0.0, 0.0
    if mode == 'in': z = 1 + A * p
    elif mode == 'out': z = 1 + A - A * p
    elif mode in ('left', 'right'): z = 1 + A; shx = W * (z - 1) * ((p - 0.5) if mode == 'left' else (0.5 - p))
    elif mode in ('up', 'down'): z = 1 + A; shy = H * (z - 1) * ((p - 0.5) if mode == 'up' else (0.5 - p))   # kacha-49 上移／下移
    return sc * z, ox * z + shx, oy * z + shy


if any(card(x) for x in segs): WARN.append('有片段是卡片（第 %s 段）：剪輯軟體專案檔只帶卡片的裁切、縮放與位置，圓角、陰影與模糊背景要在剪輯軟體裡補' % '、'.join(str(i + 1) for i, x in enumerate(segs) if card(x)))   # compose 待裁示 #6

# ---------- 字幕：整張透明 PNG（跟成片同樣式） ----------
def captions(s):
    out = []
    for cp in reel_text.seg_captions(s['it'], SETTINGS, (s['nfr'] + s['head']) / FPS, W, H, CAPD):
        f = os.path.join(CAPD, 'full_%s.png' % hashlib.sha1(json.dumps([cp['png'], cp['x'], cp['y'], W, H]).encode()).hexdigest()[:12])
        if not os.path.exists(f):
            from PIL import Image
            im = Image.new('RGBA', (W, H), (0, 0, 0, 0)); im.paste(Image.open(cp['png']).convert('RGBA'), (int(cp['x']), int(cp['y']))); im.save(f)
        a0 = s['st'] + common.sec_to_frames(cp['t0'], FQ) - s['head']; a1 = min(s['st'] + s['nfr'], s['st'] + common.sec_to_frames(cp['t1'], FQ) - s['head'])   # head＝範圍起點切掉的頭幾格
        a0 = max(a0, s['st'])
        if a1 > a0: out.append((f, a0, a1, cp.get('text', '')))
    return out


CAPS = [c for s in segs for c in captions(s)]
# ---------- color2 暈影：跟成片同一張全畫布透明 PNG（reel_text.vignette_png），放在 V1 正上方一軌（FCPXML lane 1）；沒有暈影＝不多這一軌（舊專案 XML 位元組不變） ----------
VIGS = []
for _j, _s in enumerate(segs):
    _f = reel_text.vignette_png(_s['it'].get('color'), W, H, CAPD)
    if _f and _s['t1'] - _s['cut'] > _s['t0']: VIGS.append((_f, _s['t0'], _s['t1'] - _s['cut'], _j))
NVG = 1 if VIGS else 0
if VIGS: print(common.msg('ex.107') % len(VIGS), flush=True)
# ---------- 聲音來源／軌道（v0.5.21 多軌）：同 reel_render（reel_audio.clip_src／track_on） ----------
import reel_audio
MMIX = reel_audio.main_mix(spec, PROJ); TRK = reel_audio.clean_tracks(SETTINGS.get('tracks'))
ON = {k: reel_audio.track_on(TRK, k) for k in reel_audio.TRACK_KEYS}
MINF = info(MMIX['file']) if MMIX else None
STEMS = []                                                              # H2c：講話者分軌（母專案 talk/<代號>.wav）：Premiere 每人一條音軌、FCPXML 每人一個 lane（dialogue.<名>）；靜音的軌放進去但停用
if MMIX:
    try:
        for x in common.spk_stems(spec, PROJ, tools.get('ffmpeg', 'ffmpeg')):
            if x['file']:
                k_ = reel_audio.SPK + x['id']; x['inf'] = info(x['file']); x['on'] = reel_audio.track_on(TRK, k_); x['g'] = (TRK.get(k_) or {}).get('gain_db', 0.0)
                if x['inf'] and x['inf']['ch']:
                    x['cal'] = reel_audio.cal_clean(x.get('cal')) or {}; x['trim'] = float(x['cal'].get('trim', 0.0)); STEMS.append(x)   # N1：母專案講話者的校正 ±dB 寫進片段音量（跟 MP4 的 spk_mix 同一個算法）
    except Exception as e: WARN.append('講話者分軌讀不到（%s）' % str(e)[-200:])
REPL = any(x['on'] for x in STEMS)                                      # N1：分軌開著＝「取代」主混音（比照 MP4 reel_audio.spk_mix）：主混音片段設停用（不刪），同事在剪輯軟體一鍵切回
def main_en(s): return 'TRUE' if ON['main'] and not (REPL and abs(s['sp'] - 1) < 1e-6 and not s['it'].get('curve')) else 'FALSE'   # 取代條件同 spk_rows：等速、沒有曲線；沒靜音／主混音段由呼叫端已篩過
_cal = [x['name'] for x in STEMS if x['on'] and x['cal'].get('inv')]
if _cal: WARN.append('講話者分軌的「反相」帶不過去（%s）：相位要在剪輯軟體裡自己翻' % '、'.join(_cal))
_cal = [x['name'] for x in STEMS if x['on'] and x['cal'].get('delay')]
if _cal: WARN.append('講話者分軌的「延遲」帶不過去（%s）：要在剪輯軟體裡自己挪' % '、'.join(_cal))
for s in segs:
    s['asrc'] = reel_audio.clip_src(s['it'], s['path'], MMIX, s['inf']['kind'])
    s['moff'] = reel_audio.main_offset(MMIX, s['path'], s['a0']) if s['asrc'] == 'main' else None   # 主混音從沒對齊格線的入點算（＝reel_render、監視器、訪談輸出；只有畫面收來源格線）
for j in range(len(segs) - 1, -1, -1):                                  # H2：聲音連續的相鄰段（交棒過來的機位切換）主混音併成一個片段：每段各自捨入到影格會一段一段跳
    s, p = segs[j], segs[j - 1] if j else None
    s['mjoin'] = bool(p and MMIX and not s['gap'] and not s['xf'] and not s['fi'] and not p['fo'] and not p['cut'] and reel_audio.aud_join(p['it'], p['path'], s['it'], s['path'], MMIX, p['inf']['kind'], s['inf']['kind']))
    nx = segs[j + 1] if j + 1 < len(segs) else None
    s['mend'] = nx['mend'] if nx and nx['mjoin'] else s['t1'] - s['cut']    # 這段開頭的主混音片段放到哪一格（連續的接到最後一段）
if MMIX and any(s['asrc'] == 'main' for s in segs):
    if not MINF or not MINF['ch']: WARN.append('主混音讀不到音軌：%s' % MMIX['file']); MMIX = None
    else: print('主混音：%d 段改用對齊過的 %s（原音放在原本的音軌但停用）' % (sum(1 for s in segs if s['asrc'] == 'main'), os.path.basename(MMIX['file'])), flush=True)
if any(s['asrc'] == 'main' and abs(s['sp'] - 1) > 1e-6 for s in segs): WARN.append('有變速的片段用主混音：FCP 的主混音沒有跟著變速（Premiere 有）')
if not all(ON.values()): WARN.append('有聲音軌被靜音：那些軌的片段放進去但停用（%s）' % '、'.join({'orig': '原始聲音', 'main': '主混音', 'vo': '旁白', 'music': '音樂'}[k] for k, v in ON.items() if not v))


def main_src(s, t0):
    """主混音片段在序列 t0 開始時對應的錄音機秒（Fraction）；錄音機還沒開始（負的）→ 回 (起點往後挪幾幀, 秒)。"""
    sec = common.sec_q(s['a0']) - common.sec_q(s['moff']) + Fraction(t0 - s['st'], 1) * Fraction(DEN, NUM) * common.sec_q(s['sp'])
    if sec >= 0: return 0, sec
    k = -(-(-sec) * Fraction(NUM, DEN) / common.sec_q(s['sp']) // 1)
    k = int(k); return k, sec + Fraction(k * DEN, NUM) * common.sec_q(s['sp'])


VOICE = []; VOICE_FX = []
try:
    import reel_data
    for v in reel_text.shift_items(reel_data.read_voice_doc(PROJ), ORG + RA, True):
        if v.get('mute'): continue
        f = v['file'] if os.path.isabs(v['file']) else os.path.join(PROJ, v['file'])
        if not os.path.exists(f): WARN.append('旁白不存在：%s' % f); continue
        vi = info(f)
        if not vi['ch']: WARN.append('旁白沒有音軌：%s' % os.path.basename(f)); continue
        a0 = max(0.0, fnum(v.get('in_s'))); a1 = fnum(v.get('out_s'), vi['dur']) or vi['dur']; a1 = min(vi['dur'], a1) if a1 > a0 else vi['dur']
        s0 = common.sec_to_frames(max(0.0, fnum(v.get('start_s'))), FQ); L = min(TOTAL - s0, common.sec_to_frames_floor(common.sec_q(a1) - common.sec_q(a0), FQ))
        if L >= 1: VOICE.append({'path': f, 'inf': vi, 'start': s0, 'in_s': a0, 'in': common.sec_to_frames(a0, FQ), 'len': L, 'gain': min(24.0, max(-60.0, fnum(v.get('gain_db')))), 'id': v.get('id')})
        if L >= 1 and reel_audio.fx_chain(v.get('audio_fx')): VOICE_FX.append(v)
except Exception as e: WARN.append('旁白設定讀不到（%s）' % e)
MUS = []
mj = common.rpath(PROJ, 'music.json')
if os.path.exists(mj):
    try: jm = common.load_json(mj); ml = (jm.get('music') if isinstance(jm, dict) else jm) or []
    except Exception: ml = []; WARN.append('音樂設定讀不到')
    for m in reel_text.shift_items([x for x in ml if isinstance(x, dict)], ORG + RA, True):
        if m.get('mute'): continue
        f = m.get('file') or ''
        if f and not os.path.isabs(f): f = os.path.join(PROJ, f)
        if not f or not os.path.exists(f): WARN.append('音樂不存在：%s' % f); continue
        mi = info(f); a0 = max(0.0, fnum(m.get('in_s'))); s0 = common.sec_to_frames(max(0.0, fnum(m.get('start_s'))), FQ)
        L = min(TOTAL - s0, common.sec_to_frames_floor(common.sec_q(mi['dur']) - common.sec_q(a0), FQ))
        if L >= 1 and mi['ch']: MUS.append({'path': f, 'inf': mi, 'start': s0, 'in': common.sec_to_frames(a0, FQ), 'len': L, 'gain': min(24.0, max(-60.0, fnum(m.get('gain_db'))))})
_MLG = SETTINGS.get('media_log') if isinstance(SETTINGS.get('media_log'), dict) else {}
def _has_log(it):   # colorfix 🟢13：只有 Log 還原（settings.media_log，開著、影片素材）的片段也要警告
    L = _MLG.get(str(it.get('media'))); return isinstance(L, dict) and bool(L.get('lut')) and L.get('on') is not False
def _vig_only(co): return bool(co) and abs(reel_text.vig_amount(co)) >= 1e-4 and reel_text.grade_only(reel_text.norm_color(co)) is None   # color2：只有暈影（已經帶過去）不算「調色帶不過去」
for s in segs:
    if s['it'].get('color') and not _vig_only(s['it']['color']): WARN.append('調色帶不過去，請在剪輯軟體裡重做（%s）' % s['it'].get('id')); break
def _T(k, **kw):   # xmlwarn：警告走字串表（locales；reel_layers 不在時退回 key）
    return _RL.T(k, **kw) if _RL else k
_lg = [str(s['it'].get('id')) for s in segs if _has_log(s['it'])]
if _lg: WARN.append(_T('reel.xml.warnLog', ids=common.msg('ex.017').join(_lg)))   # xmlwarn（fabrev C1）：Log 還原另一句（不再混在調色那句）
_afx = [str(s['it'].get('id')) for s in segs if reel_audio.fx_chain(s['it'].get('audio_fx'))] + [str(v.get('id')) for v in VOICE_FX]
if _afx: WARN.append(_T('reel.xml.warnAudioFx', ids=common.msg('ex.017').join(_afx)))   # xmlwarn：人聲優化／EQ（片段＋旁白，鏈會作用的才算）
# ---------- A5 疊加影像軌：anchor → 絕對格、幾何（同 reel_render.ov_chain：裁切框 → D5 錨點位置） ----------
def ov_path(x):
    p = os.path.join(common.media_dir(spec), x['source']) if x.get('source') else ''
    if p and os.path.exists(p): return p
    p = MM.get(x.get('media'))
    if (not p or not os.path.exists(p)) and x.get('media'):
        try:
            import reel_data
            for rel, ab, _ in reel_data.scan(common.media_dir(spec)): MM.setdefault(reel_data.media_id(rel), ab)
        except Exception: pass
        p = MM.get(x['media'])
    return p if p and os.path.exists(p) else None


OVX = []
XM_BLEND = ('screen', 'multiply', 'lighten')                           # alpha2：xmeml compositemode 同名
FX_BLEND = {'multiply': '4', 'lighten': '9', 'screen': '10'}           # alpha2：FCPXML adjust-blend mode 編號（依記憶：0 Normal、4 Multiply、9 Lighten、10 Screen；無 DTD，要作者匯入驗證）
if _RL:
    for x in reel_text.shift_items(_RL.active(_RL.abs_times(story, _RL.load_layers(PROJ), WARN)), ORG + RA, False):
        p = ov_path(x)
        if not p: WARN.append(_RL.T('reel.ov.warnMissing', id=x['id'], path=x.get('source') or x.get('media'))); continue
        f0 = common.sec_to_frames(x['start_s'], FQ); nf = min(TOTAL - f0, common.sec_to_frames(common.sec_q(x['start_s']) + common.sec_q(x['dur']), FQ) - f0)
        if f0 >= TOTAL or nf < 1: WARN.append(_RL.T('reel.ov.warnOutside', id=x['id'])); continue
        if x.get('shape'): WARN.append(_RL.T('reel.ov.warnShape', id=x['id'], shape='+'.join([x['shape'].get('k') or 'rect'] + (['border'] if x['shape'].get('bd') else []) + (['shadow'] if x['shape'].get('sh') else []))))   # pipshape：形狀交棒不了（NLE 的 XML 沒有可靠的遮罩）＝照矩形交，給警告
        p, _ni = ov_conv(p, x)
        if _ni is not None: x = dict(x, in_s=round(_ni, 6))
        inf = info(p); dw, dh = inf['dw'] or W, inf['dh'] or H
        cx, cy, cw, ch = _RL.src_crop(x.get('crop'), dw, dh)
        def _tfg(tf_, cx=cx, cy=cy, cw=cw, ch=ch, dw=dw, dh=dh):        # tf → (縮放, 中心位移 x, y)：整張素材中心的位移（序列像素，右／下為正；同 geom）
            bx, by, bw, bh = _RL.box(tf_, W, H, cw / float(ch)); sc_ = bw / cw
            return sc_, (bx + bw / 2 - W / 2) + sc_ * (dw / 2 - (cx + cw / 2)), (by + bh / 2 - H / 2) + sc_ * (dh / 2 - (cy + ch / 2))
        sc, ox, oy = _tfg(x.get('tf'))
        sp = min(4.0, max(0.25, fnum(x.get('speed'), 1) or 1)); tf = x.get('tf') or {}; fd = x.get('fade') or {}
        kfs = None                                                      # alpha2：疊加關鍵影格 → [(k, 縮放, ox, oy, 旋轉, 不透明度)]（關鍵影格那幾格＋非線性段每 3 格取樣；NLE 那邊是線性補間）
        if x.get('kf'):
            fq = NUM / float(DEN); ks = {0, nf - 1}
            for L_ in x['kf'].values():
                for i_, q_ in enumerate(L_):
                    k0 = int(round(q_['t'] * fq)); ks.add(min(nf - 1, max(0, k0)))
                    if i_ + 1 < len(L_) and q_.get('ease') != 'linear':
                        for kk in range(k0, int(round(L_[i_ + 1]['t'] * fq)), 3): ks.add(min(nf - 1, max(0, kk)))
            kfs = []
            for k_ in sorted(ks):
                t_ = _RL.tf_at(x, k_, fq); g_ = _tfg(t_); kfs.append((k_,) + g_ + (t_['rot'], t_['opacity']))
        try:
            import reel_data as _RDx; _pm = _RL.edge_premul(x, _RDx.alpha_cached(PROJ, spec, p, 'image' if os.path.splitext(p)[1].lower() in IMG_EXT else 'video', FP, tools.get('ffmpeg', 'ffmpeg')).get('premul') if x.get('edge') == 'auto' else False)
        except Exception: _pm = x.get('edge') == 'premul'
        OVX.append({'kfs': kfs, 'blend': x.get('blend'), 'premul': _pm, 'x': x, 'path': p, 'inf': inf, 'f0': f0, 'nf': nf, 'sp': sp, 'sc': sc, 'ox': ox, 'oy': oy, 'rot': fnum(tf.get('rot')), 'op': fnum(tf.get('opacity'), 1.0),
                    'crop': (cx / dw, cy / dh, (dw - cx - cw) / dw, (dh - cy - ch) / dh), 'dw': dw, 'dh': dh, 'in_s': max(0.0, fnum(x.get('in_s'))),
                    'fi': min(nf // 2, common.sec_to_frames(fnum(fd.get('in')), FQ)), 'fo': min(nf // 2, common.sec_to_frames(fnum(fd.get('out')), FQ)),
                    'aud': (not x.get('mute', True)) and inf['kind'] == 'video' and inf['ch'] > 0, 'gain': min(24.0, max(-60.0, fnum(x.get('gain_db'))))})
    _ends = {}                                                          # 交棒的影像軌：同一條疊加軌裡重疊的片段再開一條（NLE 同軌不能重疊）；OVX 已依軌、起點排好
    for o in OVX:
        sub = 0
        while _ends.get((o['x']['track'], sub), 0) > o['f0']: sub += 1
        _ends[(o['x']['track'], sub)] = o['f0'] + o['nf']; o['ls'] = (_RL.TRACK_IDS.index(o['x']['track']), sub)
    _keys = sorted({o['ls'] for o in OVX})
    for o in OVX: o['lane'] = _keys.index(o['ls'])
    NOVL = len(_keys)
    if OVX: print(common.msg('ex.108') % (len(OVX), NOVL, sum(1 for o in OVX if o['aud'])), flush=True)
else: NOVL = 0
if OVCONV and _RL: print(_RL.T('reel.ov.handoffConv', n=len({c['out'] for c in OVCONV})) + common.msg('ex.109') + common.msg('ex.017').join(sorted({os.path.basename(c['out']) for c in OVCONV})), flush=True)
AU = SETTINGS.get('audio') or {}
if AU.get('duck', True) and MUS: WARN.append('人聲閃避帶不過去：音樂音量要在剪輯軟體裡自己壓')
if AU.get('loudnorm', True): WARN.append('響度標準化（%s LUFS）帶不過去：輸出時在剪輯軟體裡設' % AU.get('lufs', -14))


def url_pr(p): return 'file://localhost/' + quote(common.canon_media_path(p).replace(chr(92), '/').lstrip('/'), safe='/:')
def url_fcp(p): p = common.canon_media_path(p).replace('\\', '/'); return 'file://' + quote(p, safe='/:') if p.startswith('/') else 'file:///' + quote(p, safe='/:')


files_out = []
# ================= Premiere（xmeml） =================
if FORMAT in ('both', 'premiere'):
    used = set(); fid = {}
    def fileref(path, inf):
        k = fid.setdefault(path, 'file-%d' % (len(fid) + 1))
        if k in used: return '<file id="%s"/>' % k
        used.add(k)
        dur = 108000 if inf['kind'] == 'image' else common.sec_to_frames(inf['dur'], FQ)
        vid = '' if (inf['kind'] == 'video' and not inf['dw'] and inf['ch']) else '<video><samplecharacteristics>%s<width>%d</width><height>%d</height></samplecharacteristics></video>' % (RATE, inf['dw'], inf['dh'])
        aud = ('<audio><samplecharacteristics><depth>16</depth><samplerate>%d</samplerate></samplecharacteristics><channelcount>%d</channelcount></audio>' % (inf['sr'], inf['ch'])) if inf['ch'] else ''
        return '<file id="%s"><name>%s</name><pathurl>%s</pathurl>%s<duration>%d</duration><media>%s%s</media></file>' % (k, escape(os.path.basename(path)), url_pr(path), RATE, dur, vid, aud)
    def param(pid, nm, val, kf=None, lo=0, hi=1000):
        if kf: v = ''.join('<keyframe><when>%d</when><value>%s</value></keyframe>' % (w_, v_) for w_, v_ in kf); return '<parameter><parameterid>%s</parameterid><name>%s</name><valuemin>%s</valuemin><valuemax>%s</valuemax>%s</parameter>' % (pid, nm, lo, hi, v)
        return '<parameter><parameterid>%s</parameterid><name>%s</name><valuemin>%s</valuemin><valuemax>%s</valuemax><value>%s</value></parameter>' % (pid, nm, lo, hi, val)
    def motion(s, in_f):   # 照片：關鍵影格從 0 起
        inf = s['inf']; dw, dh = inf['dw'] or W, inf['dh'] or H
        def vals(p): sc, x, y = geom(s, p); return '%.4f' % (sc * 100), '<horiz>%.6f</horiz><vert>%.6f</vert>' % (x / dw, y / dh)
        if s['inf']['kind'] == 'image': in_f = 0
        if s['kb'][0] == 'none': sc, ce = vals(0); kfs = kfc = None
        else:
            # 關鍵影格時間＝素材影格（in 起算，未實測：若 Premiere 以片段開頭為 0，改成 0／長度）
            w0 = common.sec_to_frames(s['a'], FQ); w1 = w0 + round((s['nfr'] - 1) * common.sec_q(s['sp'])); v0, v1 = vals(0), vals(1); sc = ce = None   # 這段開頭＝p 0（溶接進來時片段從接點才開始，關鍵影格在把手裡）
            kfs = [(w0, v0[0]), (w1, v1[0])]; kfc = [(w0, v0[1]), (w1, v1[1])]
        cd = card(s); crop = ''
        if cd:                                                     # compose：卡片＝Crop 效果（左右上下，素材的百分比）
            fx, fy, fw, fh = cd[0]
            crop = ('<filter><effect><name>Crop</name><effectid>crop</effectid><effectcategory>motion</effectcategory><effecttype>motion</effecttype><mediatype>video</mediatype>%s%s%s%s</effect></filter>'
                    % tuple(param(k, k, '%.4f' % v, None, 0, 100) for k, v in (('left', fx * 100), ('right', (1 - fx - fw) * 100), ('top', fy * 100), ('bottom', (1 - fy - fh) * 100))))
        return ('<filter><effect><name>Basic Motion</name><effectid>basic</effectid><effectcategory>motion</effectcategory><effecttype>motion</effecttype><mediatype>video</mediatype>%s%s</effect></filter>'
                % (param('scale', 'Scale', sc, kfs), param('center', 'Center', ce, kfc, -100000, 100000))) + crop
    def speed(sp):
        if abs(sp - 1) < 1e-6: return ''
        return ('<filter><effect><name>Time Remap</name><effectid>timeremap</effectid><effectcategory>motion</effectcategory><effecttype>motion</effecttype><mediatype>video</mediatype>'
                '<parameter><parameterid>variablespeed</parameterid><name>variablespeed</name><valuemin>0</valuemin><valuemax>1</valuemax><value>0</value></parameter>'
                '<parameter><parameterid>speed</parameterid><name>speed</name><valuemin>-100000</valuemin><valuemax>100000</valuemax><value>%g</value></parameter>'
                '<parameter><parameterid>reverse</parameterid><name>reverse</name><value>FALSE</value></parameter><parameter><parameterid>frameblending</parameterid><name>frameblending</name><value>FALSE</value></parameter></effect></filter>') % (sp * 100)
    def level(db): return '' if abs(db) < 0.01 else ('<filter><effect><name>Audio Levels</name><effectid>audiolevels</effectid><effectcategory>audiolevels</effectcategory><effecttype>audiolevels</effecttype><mediatype>audio</mediatype>'
                                                      '<parameter><parameterid>level</parameterid><name>Level</name><valuemin>0.00002</valuemin><valuemax>31.6228</valuemax><value>%.5f</value></parameter></effect></filter>') % (10 ** (db / 20))
    def trans(start, end, align):
        return ('<transitionitem><start>%d</start><end>%d</end><alignment>%s</alignment>%s<effect><name>Cross Dissolve</name><effectid>Cross Dissolve</effectid><effectcategory>Dissolve</effectcategory>'
                '<effecttype>transition</effecttype><mediatype>video</mediatype><wipecode>0</wipecode><wipeaccuracy>100</wipeaccuracy><startratio>0</startratio><endratio>1</endratio><reverse>FALSE</reverse></effect></transitionitem>') % (start, end, align, RATE)
    vcam = [[] for _ in range(NV)]; tk = 0                                 # vmulti：主影像軌（沒有多機位＝只有一條，跟以前一樣）；tk＝這段的啟用片段放哪一條
    a1, a2, n = [], [], 0; HOLES = set(GAPS); am1, am2 = [], []; skt = [[] for _ in STEMS]                  # HOLES：空白與片尾超出素材留空的 (起, 迄)
    for j, s in enumerate(segs):
        n += 1; inf = s['inf']; t0, t1 = s['t0'], s['t1'] - s['cut']                  # t1 扣掉片尾超出素材的幀（留空）
        in_f = src_in(s); out_f = in_f + round((t1 - t0) * common.sec_q(s['sp']))
        if inf['kind'] == 'image': in_f, out_f = 0, t1 - t0
        if s['cut']: HOLES.add((t1, s['t1']))
        if t1 <= t0: continue
        nm = escape(os.path.splitext(os.path.basename(s['path']))[0])
        if not (NCAM and j and s['xf']): tk = s['cam'] or 0                      # 溶接不能跨軌：有溶接的這段接在前一段那條軌上（畫面結果不變）
        v1 = vcam[tk]
        if j and s['xf']: v1.append(trans(s['st'], s['st'] + s['xf'], 'center'))
        if s['fi']: v1.append(trans(t0, t0 + s['fi'], 'start-black'))
        v1.append('<clipitem id="v-%d"><name>%s</name><enabled>TRUE</enabled><duration>%d</duration>%s<start>%d</start><end>%d</end><in>%d</in><out>%d</out>%s%s%s</clipitem>' % (
            n, nm, 108000 if inf['kind'] == 'image' else common.sec_to_frames(inf['dur'], FQ), RATE, t0, t1, in_f, out_f, fileref(s['path'], inf), motion(s, in_f), speed(s['sp'])))
        if s['fo']: v1.append(trans(max(t0, t1 - s['fo']), t1, 'end-black'))
        for sa in s['alts']:                                           # vmulti：其他機位同一刻的畫面（停用）
            if sa['cam'] == tk: continue                               # 那條軌這一段已經放了啟用片段（溶接挪過來的）
            ia = sa['inf']; in_a = src_in(sa); out_a = in_a + round((t1 - t0) * common.sec_q(s['sp']))
            vcam[sa['cam']].append('<clipitem id="vc%d-%d"><name>%s</name><enabled>FALSE</enabled><duration>%d</duration>%s<start>%d</start><end>%d</end><in>%d</in><out>%d</out>%s%s%s</clipitem>' % (
                sa['cam'] + 1, n, escape(os.path.splitext(os.path.basename(sa['path']))[0]), common.sec_to_frames(ia['dur'], FQ), RATE, t0, t1, in_a, out_a, fileref(sa['path'], ia), motion(sa, in_a), speed(s['sp'])))
        if inf['ch'] and not s['it'].get('mute') and inf['kind'] == 'video':
            g = level(fnum(s['it'].get('gain_db')))
            en = 'TRUE' if s['asrc'] == 'clip' and ON['orig'] else 'FALSE'      # 用主混音的段：原音照放但停用（v0.5.21：影片原本的音軌靜音）
            for ch, lst in ((1, a1), (2, a2))[:min(2, inf['ch'])]:     # 立體聲兩軌（A1／A2），單聲道只放 A1
                lst.append('<clipitem id="a%d-%d"><name>%s</name><enabled>%s</enabled><duration>%d</duration>%s<start>%d</start><end>%d</end><in>%d</in><out>%d</out><file id="%s"/><sourcetrack><mediatype>audio</mediatype><trackindex>%d</trackindex></sourcetrack>%s%s</clipitem>' % (
                    ch, n, nm, en, common.sec_to_frames(inf['dur'], FQ), RATE, t0, t1, in_f, out_f, fid[s['path']], ch, speed(s['sp']).replace('<mediatype>video</mediatype>', '<mediatype>audio</mediatype>'), g))
        if s['asrc'] == 'main' and MMIX and not s['it'].get('mute') and not s['mjoin']:     # 主混音（對齊過）：錄音機秒＝素材秒 − offset；聲音連續的後幾段併在第一段的片段裡
            T1 = max(t1, s['mend']); k, sec = main_src(s, t0); m0 = common.sec_to_frames(sec, FQ); mlen = round((T1 - t0 - k) * common.sec_q(s['sp']))
            if T1 - t0 - k >= 1:
                g = level(fnum(s['it'].get('gain_db'))); en = main_en(s)
                for ch, lst in ((1, am1), (2, am2))[:min(2, MINF['ch'])]:
                    lst.append('<clipitem id="mm%d-%d"><name>%s</name><enabled>%s</enabled><duration>%d</duration>%s<start>%d</start><end>%d</end><in>%d</in><out>%d</out>%s<sourcetrack><mediatype>audio</mediatype><trackindex>%d</trackindex></sourcetrack>%s%s</clipitem>' % (
                        ch, n, escape(os.path.splitext(os.path.basename(MMIX['file']))[0]), en, common.sec_to_frames_floor(MINF['dur'], FQ), RATE, t0 + k, T1, m0, m0 + mlen, fileref(MMIX['file'], MINF), ch,
                        speed(s['sp']).replace('<mediatype>video</mediatype>', '<mediatype>audio</mediatype>'), g))
                if abs(s['sp'] - 1) < 1e-6:                                 # H2c 分軌：同一段錄音機區間（變速的段不放）
                    for q, x in enumerate(STEMS):
                        r0 = sec - common.sec_q(MMIX.get('main_offset_s') or 0.0); kk = 0
                        if r0 < 0: kk = int(-(-(-r0) * Fraction(NUM, DEN) // 1)); r0 += Fraction(kk * DEN, NUM)
                        if T1 - t0 - k - kk < 1: continue
                        f0 = common.sec_to_frames(r0, FQ)
                        skt[q].append('<clipitem id="sk%d-%d"><name>%s</name><enabled>%s</enabled><duration>%d</duration>%s<start>%d</start><end>%d</end><in>%d</in><out>%d</out>%s<sourcetrack><mediatype>audio</mediatype><trackindex>1</trackindex></sourcetrack>%s</clipitem>' % (
                            q + 1, n, escape(x['name']), 'TRUE' if x['on'] else 'FALSE', common.sec_to_frames_floor(x['inf']['dur'], FQ), RATE, t0 + k + kk, T1, f0, f0 + (T1 - t0 - k - kk), fileref(x['file'], x['inf']), level(fnum(s['it'].get('gain_db')) + x['g'] + x['trim'])))
    v2, v3, last = [], [], [-1, -1]                                     # 溶接時前後兩段的字幕會重疊幾格：同一軌不能重疊 → 輪流放 V2／V3
    for k, (f, c0, c1, txt) in enumerate(CAPS):
        ti = 0 if c0 >= last[0] else 1; last[ti] = c1
        (v2 if ti == 0 else v3).append('<clipitem id="cap-%d"><name>%s</name><enabled>TRUE</enabled><duration>108000</duration>%s<start>%d</start><end>%d</end><in>0</in><out>%d</out>%s</clipitem>' % (
            k + 1, escape(('字幕 ' + txt)[:40]), RATE, c0, c1, c1 - c0, fileref(f, {'kind': 'image', 'dw': W, 'dh': H, 'ch': 0, 'sr': 48000, 'dur': 0})))
    vtr = []                                                            # 旁白：不重疊的放同一對音軌，重疊就再開一對
    lanes = []
    for k, v in enumerate(VOICE):
        li = next((i for i, e in enumerate(lanes) if e <= v['start']), None)
        if li is None: lanes.append(0); vtr.append(([], [])); li = len(lanes) - 1
        lanes[li] = v['start'] + v['len']
        for ch in range(1, min(2, v['inf']['ch']) + 1):
            vtr[li][ch - 1].append('<clipitem id="vo%d-%d"><name>%s</name><enabled>%s</enabled><duration>%d</duration>%s<start>%d</start><end>%d</end><in>%d</in><out>%d</out>%s<sourcetrack><mediatype>audio</mediatype><trackindex>%d</trackindex></sourcetrack>%s</clipitem>' % (
                k + 1, ch, escape('旁白 ' + os.path.splitext(os.path.basename(v['path']))[0]), 'TRUE' if ON['vo'] else 'FALSE', common.sec_to_frames_floor(v['inf']['dur'], FQ), RATE, v['start'], v['start'] + v['len'], v['in'], v['in'] + v['len'], fileref(v['path'], v['inf']), ch, level(v['gain'])))
    mtr = []
    for k, m in enumerate(MUS):
        it_ = []
        for ch in range(1, min(2, m['inf']['ch']) + 1):
            it_.append(('<track><clipitem id="m%d-%d"><name>%s</name><enabled>' + ('TRUE' if ON['music'] else 'FALSE') + '</enabled><duration>%d</duration>%s<start>%d</start><end>%d</end><in>%d</in><out>%d</out>%s<sourcetrack><mediatype>audio</mediatype><trackindex>%d</trackindex></sourcetrack>%s</clipitem></track>') % (
                k + 1, ch, escape(os.path.splitext(os.path.basename(m['path']))[0]), common.sec_to_frames_floor(m['inf']['dur'], FQ), RATE, m['start'], m['start'] + m['len'], m['in'], m['in'] + m['len'], fileref(m['path'], m['inf']), ch, level(m['gain'])))
        mtr += it_
    ovt = [[] for _ in range(NOVL)]; oa1, oa2 = [], []                  # A5 疊加：V1 上面每條一軌；打開聲音的另一對音軌
    def opac(o, in_f):
        K = o['kfs']
        if K and len({q[5] for q in K}) > 1:                            # alpha2：不透明度關鍵影格 × 淡入淡出（兩者乘起來，在取樣格＋淡入淡出邊界打點）
            img = o['inf']['kind'] == 'image'; kw = lambda k_: in_f + (k_ if img else int(round(k_ * o['sp']))); nf = o['nf']
            ks = sorted({q[0] for q in K} | {0, nf} | ({o['fi']} if o['fi'] else set()) | ({nf - o['fo']} if o['fo'] else set()))
            def at(k_):
                j = max([i for i, q in enumerate(K) if q[0] <= k_] or [0]); a = K[j][5]
                if j + 1 < len(K) and K[j + 1][0] > K[j][0]: a += (K[j + 1][5] - a) * (k_ - K[j][0]) / float(K[j + 1][0] - K[j][0])
                if o['fi'] and k_ < o['fi']: a *= k_ / float(o['fi'])
                if o['fo'] and k_ > nf - o['fo']: a *= (nf - k_) / float(o['fo'])
                return '%.2f' % (a * 100)
            return '<filter><effect><name>Opacity</name><effectid>opacity</effectid><effectcategory>motion</effectcategory><effecttype>motion</effecttype><mediatype>video</mediatype>%s</effect></filter>' % param('opacity', 'opacity', at(0), [(kw(k_), at(k_)) for k_ in ks], 0, 100)
        if K: o = dict(o, op=K[0][5])
        if o['op'] >= 0.999 and not o['fi'] and not o['fo']: return ''
        v = '%.2f' % (o['op'] * 100); kf = None
        if o['fi'] or o['fo']:                                          # 關鍵影格時間＝素材影格（同 motion 的寫法，未實測）
            kf = ([(in_f, '0'), (in_f + o['fi'], v)] if o['fi'] else [(in_f, v)]) + ([(in_f + o['nf'] - o['fo'], v), (in_f + o['nf'], '0')] if o['fo'] else [(in_f + o['nf'], v)])
        return '<filter><effect><name>Opacity</name><effectid>opacity</effectid><effectcategory>motion</effectcategory><effecttype>motion</effecttype><mediatype>video</mediatype>%s</effect></filter>' % param('opacity', 'opacity', v, kf, 0, 100)
    for k, o in enumerate(OVX):
        inf = o['inf']; img = inf['kind'] == 'image'; nm = escape(os.path.splitext(os.path.basename(o['path']))[0])
        in_f = 0 if img else common.sec_to_frames(o['in_s'], FQ); out_f = in_f + (o['nf'] if img else round(o['nf'] * common.sec_q(o['sp'])))
        l, t, r, b = o['crop']
        K = o['kfs']; kw = (lambda k_: in_f + (k_ if img else int(round(k_ * o['sp'])))) if K else None   # alpha2：關鍵影格時間＝素材影格（同 opac 的寫法，未實測）
        mot = ('<filter><effect><name>Basic Motion</name><effectid>basic</effectid><effectcategory>motion</effectcategory><effecttype>motion</effecttype><mediatype>video</mediatype>%s%s%s</effect></filter>'
               % (param('scale', 'Scale', '%.4f' % (o['sc'] * 100), [(kw(q[0]), '%.4f' % (q[1] * 100)) for q in K] if K else None),
                  param('center', 'Center', '<horiz>%.6f</horiz><vert>%.6f</vert>' % (o['ox'] / o['dw'], o['oy'] / o['dh']), [(kw(q[0]), '<horiz>%.6f</horiz><vert>%.6f</vert>' % (q[2] / o['dw'], q[3] / o['dh'])) for q in K] if K else None, -100000, 100000),
                  param('rotation', 'Rotation', '%.3f' % o['rot'], [(kw(q[0]), '%.3f' % q[4]) for q in K] if K else None, -8640, 8640)))
        if max(l, t, r, b) > 1e-6:
            mot += ('<filter><effect><name>Crop</name><effectid>crop</effectid><effectcategory>motion</effectcategory><effecttype>motion</effecttype><mediatype>video</mediatype>%s%s%s%s</effect></filter>'
                    % tuple(param(kk, kk, '%.4f' % (vv * 100), None, 0, 100) for kk, vv in (('left', l), ('right', r), ('top', t), ('bottom', b))))
        am = ('<alphatype>black</alphatype>' if o['premul'] else '') + ('<compositemode>%s</compositemode>' % o['blend'] if o['blend'] in XM_BLEND else '')   # alpha2：預乘＝black（預乘黑）、混合模式（xmeml 元素名依記憶，無 DTD，要作者匯入驗證）；沒設＝不寫（舊專案不變）
        ovt[o['lane']].append('<clipitem id="ov-%d"><name>%s</name><enabled>TRUE</enabled><duration>%d</duration>%s<start>%d</start><end>%d</end><in>%d</in><out>%d</out>%s%s%s%s%s</clipitem>' % (
            k + 1, nm, 108000 if img else common.sec_to_frames(inf['dur'], FQ), RATE, o['f0'], o['f0'] + o['nf'], in_f, out_f, am, fileref(o['path'], inf), mot, opac(o, in_f), speed(o['sp'])))
        if o['aud']:
            for ch, lst in ((1, oa1), (2, oa2))[:min(2, inf['ch'])]:
                lst.append('<clipitem id="oa%d-%d"><name>%s</name><enabled>TRUE</enabled><duration>%d</duration>%s<start>%d</start><end>%d</end><in>%d</in><out>%d</out><file id="%s"/><sourcetrack><mediatype>audio</mediatype><trackindex>%d</trackindex></sourcetrack>%s%s</clipitem>' % (
                    ch, k + 1, nm, common.sec_to_frames(inf['dur'], FQ), RATE, o['f0'], o['f0'] + o['nf'], in_f, out_f, fid[o['path']], ch, speed(o['sp']).replace('<mediatype>video</mediatype>', '<mediatype>audio</mediatype>'), level(o['gain'])))
    vgt = ''.join('<clipitem id="vig-%d"><name>%s</name><enabled>TRUE</enabled><duration>108000</duration>%s<start>%d</start><end>%d</end><in>0</in><out>%d</out>%s</clipitem>' % (
        k + 1, escape(_T('reel.xml.vigName')), RATE, a0, a1, a1 - a0, fileref(f, {'kind': 'image', 'dw': W, 'dh': H, 'ch': 0, 'sr': 48000, 'dur': 0})) for k, (f, a0, a1, _) in enumerate(VIGS))
    vt = ''.join('<track>%s</track>' % ''.join(x) for x in vcam) + ('<track>%s</track>' % vgt if VIGS else '') + ''.join('<track>%s</track>' % ''.join(x) for x in ovt) + ''.join('<track>%s</track>' % ''.join(x) for x in (v2, v3) if x)
    at = ''.join('<track>%s</track>' % ''.join(x) for x in (a1, a2, am1, am2, *skt, oa1, oa2) if x) + ''.join('<track>%s</track>' % ''.join(x) for p in vtr for x in p if x) + ''.join(mtr)
    xml = ('<?xml version="1.0" encoding="UTF-8"?><!DOCTYPE xmeml><xmeml version="4"><sequence id="seq-1"><name>%s</name><duration>%d</duration>%s<media><video><format><samplecharacteristics>%s'
           '<width>%d</width><height>%d</height><pixelaspectratio>square</pixelaspectratio></samplecharacteristics></format>%s</video><audio>%s</audio></media></sequence></xmeml>') % (
        escape(name + '_reel'), TOTAL, RATE, RATE, W, H, vt, at)
    out = os.path.join(EXP, '%s_reel_premiere.xml' % name); open(out, 'w', encoding='utf-8').write(xml)
    root = ET.parse(out).getroot()                                      # 自檢：XML 合法、V1 片段頭尾相接、總長＝成片
    ci = sorted((c for tr_ in root.findall('./sequence/media/video/track')[:NV] for c in tr_.findall('clipitem') if c.find('enabled').text == 'TRUE'), key=lambda c: int(c.find('start').text)); pos = 0   # vmulti：多機位＝各攝影機軌上啟用的片段合起來頭尾相接
    def over(p, to):                                                   # 從 p 沿著留空區間走到 to（空白與片尾留空可能接在一起）
        while p < to:
            q = max((h1 for h0, h1 in HOLES if h0 == p and h1 > p), default=None)
            if q is None: break
            p = q
        return p
    for c in ci:
        assert over(pos, int(c.find('start').text)) == int(c.find('start').text), 'Premiere V1 有空隙或重疊：%s≠%d' % (c.find('start').text, pos); pos = int(c.find('end').text)
    assert over(pos, TOTAL) == TOTAL, 'Premiere 總長不符 %d≠%d' % (pos, TOTAL)
    for tr_ in root.findall('./sequence/media/video/track')[:NV]:      # vmulti：同一條攝影機軌上（含停用的備用片段）不重疊
        e_ = 0
        for c in tr_.findall('clipitem'): assert int(c.find('start').text) >= e_, 'Premiere 攝影機軌片段重疊'; e_ = int(c.find('end').text)
    for tr_ in root.findall('./sequence/media/video/track')[NV + NVG:NV + NVG + NOVL]:   # 疊加軌：同一軌不重疊、不超出總長
        e_ = 0
        for c in tr_.findall('clipitem'): assert int(c.find('start').text) >= e_ and int(c.find('end').text) <= TOTAL, 'Premiere 疊加軌重疊或超出'; e_ = int(c.find('end').text)
    files_out.append(out)

# ================= Final Cut Pro（FCPXML 1.10） =================
if FORMAT in ('both', 'fcpxml'):
    def T(fr_, num=NUM, den=DEN): return common.frac_str(common.frames_to_sec(fr_, (num, den)))   # 影格 → 有理數秒
    def TS(f): return common.frac_str(Fraction(f))
    def rate_code(fn, fd): return str(fn // fd) if fd == 1 else ('%.2f' % (fn / fd)).replace('.', '')
    res, fmts, assets = [], {}, {}
    def fmt(w_, h_, fn=None, fd=None):
        k = (w_, h_, fn, fd)
        if k not in fmts:
            fmts[k] = 'r%d' % (len(res) + 1)
            res.append('<format id="%s" name="%s" width="%d" height="%d"%s/>' % (fmts[k], 'FFVideoFormat%dx%dp%s' % (w_, h_, rate_code(fn, fd)) if fn else 'FFVideoFormatRateUndefined', w_, h_, ' frameDuration="%s"' % T(1, fn, fd) if fn else ''))
        return fmts[k]
    def asset(path, inf):
        if path in assets: return assets[path]
        img = inf['kind'] == 'image'
        fid_ = fmt(inf['dw'], inf['dh'], None if img else inf['fn'], None if img else inf['fd']) if inf['dw'] else None
        aid = 'r%d' % (len(res) + 1); assets[path] = aid
        a_st, a_du = ('0s', '0s') if img else (TS(common.frames_to_sec(inf['tcf'], (inf['fn'], inf['fd'])) + inf.get('bwf', 0)), T(common.sec_to_frames(inf['dur'], (inf['fn'], inf['fd'])), inf['fn'], inf['fd']))
        at_ = 'id="%s" name="%s" uid="%s" start="%s" duration="%s"' % (aid, escape(os.path.splitext(os.path.basename(path))[0]), hashlib.md5(('%s|%s|%s' % (path, a_st, a_du)).encode('utf-8')).hexdigest().upper(), a_st, a_du)      # uid 含 start／duration：起點改了就是新 asset
        at_ += (' hasVideo="1" format="%s" videoSources="1"' % fid_) if fid_ else ' hasVideo="0"'
        at_ += (' hasAudio="1" audioSources="1" audioChannels="%d" audioRate="%d"' % (inf['ch'], inf['sr'])) if inf['ch'] else ' hasAudio="0"'
        res.append('<asset %s><media-rep kind="original-media" src="%s"/></asset>' % (at_, url_fcp(path)))
        return aid
    seq_fmt = fmt(W, H, NUM, DEN)
    fx = None
    if any(s['xf'] for s in segs):
        fx = 'r%d' % (len(res) + 1); res.append('<effect id="%s" name="Cross Dissolve" uid="FxPlug:4731E73A-8DAC-4113-9A30-AE85B1761265"/>' % fx)
    def src_t(s, seq_frames_from_a):                                    # 這段素材時間（素材時間碼起點＋入點＋經過的素材秒），有理數秒
        inf = s['inf']
        if inf['kind'] == 'image': return Fraction(seq_frames_from_a * DEN, NUM)
        return Fraction(inf['tcf'] * inf['fd'], inf['fn']) + common.frames_to_sec(common.sec_to_frames(s['a'], (inf['fn'], inf['fd'])), (inf['fn'], inf['fd'])) + Fraction(seq_frames_from_a * DEN, NUM) * Fraction(s['sp']).limit_denominator(1000)
    def transform(s, start_local):
        inf = s['inf']; dw, dh = inf['dw'] or W, inf['dh'] or H; fit = min(W / dw, H / dh)
        def v(p): sc, x, y = geom(s, p); return '%.5f %.5f' % (sc / fit, sc / fit), '%.4f %.4f' % (x / H * 100, -y / H * 100)
        if s['kb'][0] == 'none': sc, po = v(0); return '<adjust-transform position="%s" scale="%s"/>' % (po, sc)
        a0, a1 = v(0), v(1); t0_, t1_ = TS(src_t(s, 0)), TS(src_t(s, s['nfr'] - 1))   # 這段開頭＝p 0（溶接進來的段從接點才開始，前面在把手裡）
        return ('<adjust-transform position="%s" scale="%s"><param name="position"><keyframeAnimation><keyframe time="%s" value="%s" interp="linear" curve="linear"/><keyframe time="%s" value="%s" interp="linear" curve="linear"/></keyframeAnimation></param>'
                '<param name="scale"><keyframeAnimation><keyframe time="%s" value="%s" interp="linear" curve="linear"/><keyframe time="%s" value="%s" interp="linear" curve="linear"/></keyframeAnimation></param></adjust-transform>') % (
            a0[1], a0[0], t0_, a0[1], t1_, a1[1], t0_, a0[0], t1_, a1[0])
    spine, anchored = [], {}
    gaps = []                                                          # reelgap：主故事線的 <gap>（字幕、音樂等落在空白裡的就接在它上面）
    def add_gap(a_, b_):
        spine.append('<gap name="Gap" offset="%s" start="0s" duration="%s">{ANCHG%d}</gap>' % (T(a_), T(b_ - a_), len(gaps))); gaps.append((a_, b_))
    gap_at = {b_: a_ for a_, b_ in GAPS}
    for j, s in enumerate(segs):
        if s['t0'] in gap_at: add_gap(gap_at[s['t0']], s['t0'])
        inf = s['inf']; t0, t1 = s['t0'], s['t1']; L = t1 - t0 - s['cut']          # 片尾超出素材的幀改放 gap（留空）
        start = src_t(s, t0 - s['st'])
        if j and s['xf']: spine.append('<transition name="Cross Dissolve" offset="%s" duration="%s"><filter-video ref="%s" name="Cross Dissolve"/></transition>' % (T(s['st']), T(s['xf']), fx))
        tm = ''
        if abs(s['sp'] - 1) > 1e-6 and inf['kind'] == 'video':
            tm = '<timeMap><timept time="%s" value="%s" interp="linear"/><timept time="%s" value="%s" interp="linear"/></timeMap>' % (TS(start), TS(start), TS(start + Fraction(L * DEN, NUM)), TS(start + Fraction(L * DEN, NUM) * Fraction(s['sp']).limit_denominator(1000)))
        conf = '<adjust-conform type="fit"/>'
        blend = ''
        if s['fi'] or s['fo']:
            blend = '<adjust-blend amount="1"><param name="amount">%s%s</param></adjust-blend>' % ('<fadeIn type="linear" duration="%s"/>' % T(s['fi']) if s['fi'] else '', '<fadeOut type="linear" duration="%s"/>' % T(min(s['fo'], L)) if s['fo'] else '')
        g = fnum(s['it'].get('gain_db')); fi_a, fo_a = fnum(s['it'].get('fade_in')), fnum(s['it'].get('fade_out'))
        vol = ''
        if inf['ch'] and (abs(g) > 0.01 or fi_a > 0 or fo_a > 0):
            vol = '<adjust-volume amount="%.2fdB">%s</adjust-volume>' % (g, ('<param name="amount">%s%s</param>' % ('<fadeIn type="easeIn" duration="%s"/>' % TS(Fraction(fi_a).limit_denominator(1000)) if fi_a > 0 else '', '<fadeOut type="easeOut" duration="%s"/>' % TS(Fraction(fo_a).limit_denominator(1000)) if fo_a > 0 else '')) if (fi_a > 0 or fo_a > 0) else '')
        cd = card(s); acrop = ''
        if cd:                                                     # compose：卡片＝adjust-crop trim（左上右下；單位＝畫面高的百分比，未實測）
            fx, fy, fw, fh = cd[0]; dw_, dh_ = s['inf']['dw'] or W, s['inf']['dh'] or H
            acrop = '<adjust-crop mode="trim"><trim-rect left="%.4f" top="%.4f" right="%.4f" bottom="%.4f"/></adjust-crop>' % (fx * dw_ / dh_ * 100, fy * 100, (1 - fx - fw) * dw_ / dh_ * 100, (1 - fy - fh) * 100)
        body = tm + conf + acrop + transform(s, start) + blend + vol + '{ANCH%d}' % j
        nm = escape(os.path.splitext(os.path.basename(s['path']))[0])
        if inf['kind'] == 'image': spine.append('<video ref="%s" offset="%s" name="%s" start="%s" duration="%s">%s</video>' % (asset(s['path'], inf), T(t0), nm, TS(start), T(L), body.replace(vol, '')))
        else:
            oa = inf['ch'] and not s['it'].get('mute') and s['asrc'] == 'clip' and ON['orig']   # 用主混音（或原始聲音軌靜音）的段：只放畫面
            spine.append('<asset-clip ref="%s" offset="%s" name="%s" start="%s" duration="%s" srcEnable="%s"%s>%s</asset-clip>' % (
                asset(s['path'], inf), T(t0), nm, TS(start), T(L), 'all' if oa else 'video', ' audioRole="dialogue"' if oa else '', body if oa else body.replace(vol, '')))
        if s['cut']: spine.append('<gap name="Gap" offset="%s" start="0s" duration="%s"/>' % (T(t0 + L), T(s['cut'])))
        for sa in (s['alts'] if L > 0 else []):                        # vmulti：其他機位同一刻的畫面＝停用的連接片段（lane＝第幾台；暈影、疊加、字幕往上排）
            st2 = src_t(sa, t0 - s['st'])
            tm2 = '<timeMap><timept time="%s" value="%s" interp="linear"/><timept time="%s" value="%s" interp="linear"/></timeMap>' % (TS(st2), TS(st2), TS(st2 + Fraction(L * DEN, NUM)), TS(st2 + Fraction(L * DEN, NUM) * Fraction(s['sp']).limit_denominator(1000))) if abs(s['sp'] - 1) > 1e-6 else ''
            anchored.setdefault(j, []).append('<asset-clip ref="%s" lane="%d" offset="%s" name="%s" start="%s" duration="%s" enabled="0" srcEnable="video">%s<adjust-conform type="fit"/>%s</asset-clip>' % (
                asset(sa['path'], sa['inf']), sa['cam'] + 1, TS(start), escape(os.path.splitext(os.path.basename(sa['path']))[0]), TS(st2), T(L), tm2, transform(sa, st2)))
        if L <= 0: spine.pop(-2)                                           # 整段都在素材之外：只留 gap
        s['fstart'] = start
    if TOTAL > segs[-1]['t1']: add_gap(segs[-1]['t1'], TOTAL)
    def host(t):                                                       # 接在哪一段上（字幕、音樂在那一段的局部時間）；在空白裡＝('g', 第幾個 gap)
        for j, s in enumerate(segs):
            if s['t0'] <= t < s['t1']: return j
        for k, (a_, b_) in enumerate(gaps):
            if a_ <= t < b_: return ('g', k)
        return len(segs) - 1
    def local(j, t):
        if isinstance(j, tuple): return Fraction((t - gaps[j[1]][0]) * DEN, NUM)   # gap start="0s"
        s = segs[j]; return s['fstart'] + Fraction((t - s['t0']) * DEN, NUM)
    last = [-1, -1]
    for k, (f, c0, c1, txt) in enumerate(CAPS):
        ti = 0 if c0 >= last[0] else 1; last[ti] = c1
        j = host(c0); anchored.setdefault(j, []).append('<video ref="%s" lane="%d" offset="%s" name="%s" start="0s" duration="%s"/>' % (asset(f, {'kind': 'image', 'dw': W, 'dh': H, 'ch': 0, 'sr': 48000, 'dur': 0}), NCAM + NVG + NOVL + ti + 1, TS(local(j, c0)), escape(('字幕 ' + txt)[:40]), T(c1 - c0)))   # A5：字幕 lane 在疊加之上
    for k, o in enumerate(OVX):                                        # A5 疊加：接在起點那段 spine 片段上（lane 1…n）
        inf = o['inf']; img = inf['kind'] == 'image'; dw, dh = o['dw'], o['dh']; fit = min(W / dw, H / dh); j = host(o['f0']); l, t, r, b = o['crop']
        crop = '<adjust-crop mode="trim"><trim-rect left="%.4f" top="%.4f" right="%.4f" bottom="%.4f"/></adjust-crop>' % (l * dw / dh * 100, t * 100, r * dw / dh * 100, b * 100) if max(l, t, r, b) > 1e-6 else ''
        trf = '<adjust-transform position="%.4f %.4f" scale="%.5f %.5f"%s/>' % (o['ox'] / H * 100, -o['oy'] / H * 100, o['sc'] / fit, o['sc'] / fit, ' rotation="%.3f"' % -o['rot'] if abs(o['rot']) > 1e-3 else '')   # FCP 旋轉逆時針為正
        K = o['kfs']; kst = Fraction(0) if img else Fraction(inf['tcf'] * inf['fd'], inf['fn']) + common.frames_to_sec(common.sec_to_frames(o['in_s'], (inf['fn'], inf['fd'])), (inf['fn'], inf['fd']))
        kt = lambda k_: TS(kst + Fraction(k_ * DEN, NUM) * (1 if img else Fraction(o['sp']).limit_denominator(1000)))   # alpha2：關鍵影格時間＝片段的來源時間（同 V1 動態的寫法）
        kan = lambda name_, vals_: '<param name="%s"><keyframeAnimation>%s</keyframeAnimation></param>' % (name_, ''.join('<keyframe time="%s" value="%s" interp="linear" curve="linear"/>' % (kt(k_), v_) for k_, v_ in vals_))
        if K:
            trf = '<adjust-transform position="%.4f %.4f" scale="%.5f %.5f" rotation="%.3f">%s%s%s</adjust-transform>' % (K[0][2] / H * 100, -K[0][3] / H * 100, K[0][1] / fit, K[0][1] / fit, -K[0][4],
                  kan('position', [(q[0], '%.4f %.4f' % (q[2] / H * 100, -q[3] / H * 100)) for q in K]), kan('scale', [(q[0], '%.5f %.5f' % (q[1] / fit, q[1] / fit)) for q in K]), kan('rotation', [(q[0], '%.3f' % -q[4]) for q in K]))
        bl = ''; bm = ' mode="%s"' % FX_BLEND[o['blend']] if o['blend'] in FX_BLEND else ''
        if K and len({q[5] for q in K}) > 1:
            bl = '<adjust-blend amount="%.4f"%s><param name="amount">%s%s%s</param></adjust-blend>' % (K[0][5], bm, '<fadeIn type="linear" duration="%s"/>' % T(o['fi']) if o['fi'] else '', '<fadeOut type="linear" duration="%s"/>' % T(o['fo']) if o['fo'] else '',
                                                                                              '<keyframeAnimation>%s</keyframeAnimation>' % ''.join('<keyframe time="%s" value="%.4f" interp="linear" curve="linear"/>' % (kt(q[0]), q[5]) for q in K))
        elif (K[0][5] if K else o['op']) < 0.999 or o['fi'] or o['fo'] or bm:
            op_ = K[0][5] if K else o['op']
            bl = '<adjust-blend amount="%.4f"%s>%s</adjust-blend>' % (op_, bm, ('<param name="amount">%s%s</param>' % ('<fadeIn type="linear" duration="%s"/>' % T(o['fi']) if o['fi'] else '', '<fadeOut type="linear" duration="%s"/>' % T(o['fo']) if o['fo'] else '')) if (o['fi'] or o['fo']) else '')
        body = crop + '<adjust-conform type="fit"/>' + trf + bl
        vol = '<adjust-volume amount="%.2fdB"/>' % o['gain'] if o['aud'] and abs(o['gain']) > 0.01 else ''
        if img: anchored.setdefault(j, []).append('<video ref="%s" lane="%d" offset="%s" name="%s" start="0s" duration="%s">%s</video>' % (asset(o['path'], inf), NCAM + NVG + o['lane'] + 1, TS(local(j, o['f0'])), escape(os.path.splitext(os.path.basename(o['path']))[0]), T(o['nf']), body))
        else:
            st_ = Fraction(inf['tcf'] * inf['fd'], inf['fn']) + common.frames_to_sec(common.sec_to_frames(o['in_s'], (inf['fn'], inf['fd'])), (inf['fn'], inf['fd']))
            tm = '<timeMap><timept time="%s" value="%s" interp="linear"/><timept time="%s" value="%s" interp="linear"/></timeMap>' % (TS(st_), TS(st_), TS(st_ + Fraction(o['nf'] * DEN, NUM)), TS(st_ + Fraction(o['nf'] * DEN, NUM) * Fraction(o['sp']).limit_denominator(1000))) if abs(o['sp'] - 1) > 1e-6 else ''
            anchored.setdefault(j, []).append('<asset-clip ref="%s" lane="%d" offset="%s" name="%s" start="%s" duration="%s" srcEnable="%s"%s>%s%s%s</asset-clip>' % (
                asset(o['path'], inf), NCAM + NVG + o['lane'] + 1, TS(local(j, o['f0'])), escape(os.path.splitext(os.path.basename(o['path']))[0]), TS(st_), T(o['nf']), 'all' if o['aud'] else 'video', ' audioRole="dialogue"' if o['aud'] else '', tm, body, vol))
    for f, a0, a1, j in VIGS:                                          # color2 暈影：接在自己那段上（lane 1，疊加與字幕往上排）
        anchored.setdefault(j, []).append('<video ref="%s" lane="%d" offset="%s" name="%s" start="0s" duration="%s"/>' % (asset(f, {'kind': 'image', 'dw': W, 'dh': H, 'ch': 0, 'sr': 48000, 'dur': 0}), NCAM + 1, TS(local(j, a0)), escape(_T('reel.xml.vigName')), T(a1 - a0)))
    for j, s in enumerate(segs):                                       # 主混音：接在那一段上（lane -1），從錄音機秒（素材秒 − offset）開始；以 48k 取樣為單位
        if s['asrc'] != 'main' or not MMIX or s['it'].get('mute') or s['inf']['kind'] != 'video' or s['mjoin']: continue
        L = max(s['t1'] - s['cut'], s['mend']) - s['t0']; k, sec = main_src(s, s['t0'])   # H2：聲音連續的後幾段併進來（接在第一段上、比它長）
        if L - k < 1: continue
        g = fnum(s['it'].get('gain_db'))
        anchored.setdefault(j, []).append('<asset-clip ref="%s" lane="-1" offset="%s" name="%s" start="%s" duration="%s"%s audioRole="dialogue">%s</asset-clip>' % (
            asset(MMIX['file'], MINF), TS(local(j, s['t0'] + k)), escape(os.path.splitext(os.path.basename(MMIX['file']))[0]), TS(MINF.get('bwf', 0) + Fraction(round(sec * 48000), 48000)), T(L - k), '' if main_en(s) == 'TRUE' else ' enabled="0"',
            '<adjust-volume amount="%.2fdB"/>' % g if abs(g) > 0.01 else ''))
        if abs(s['sp'] - 1) < 1e-6:                                    # H2c 分軌：每人一個 lane（-2 起），從同一個錄音機秒開始
            for q, x in enumerate(STEMS):
                r0 = sec - common.sec_q(MMIX.get('main_offset_s') or 0.0); kk = 0
                if r0 < 0: kk = int(-(-(-r0) * Fraction(NUM, DEN) // 1)); r0 += Fraction(kk * DEN, NUM)
                if L - k - kk < 1: continue
                gq = g + x['g'] + x['trim']
                anchored.setdefault(j, []).append('<asset-clip ref="%s" lane="%d" offset="%s" name="%s" start="%s" duration="%s"%s audioRole="dialogue.%s">%s</asset-clip>' % (
                    asset(x['file'], x['inf']), -2 - q, TS(local(j, s['t0'] + k + kk)), escape(x['name']), TS(x['inf'].get('bwf', 0) + Fraction(round(r0 * 48000), 48000)), T(L - k - kk), '' if x['on'] else ' enabled="0"', escape(x['name']),
                    '<adjust-volume amount="%.2fdB"/>' % gq if abs(gq) > 0.01 else ''))
    NST = len(STEMS)
    for k, v in enumerate(VOICE):
        j = host(v['start'])
        anchored.setdefault(j, []).append('<asset-clip ref="%s" lane="%d" offset="%s" name="%s" start="%s" duration="%s"%s audioRole="dialogue">%s</asset-clip>' % (
            asset(v['path'], v['inf']), -2 - NST, TS(local(j, v['start'])), escape('旁白 ' + os.path.splitext(os.path.basename(v['path']))[0]), TS(v['inf'].get('bwf', 0) + Fraction(round(v['in_s'] * 48000), 48000)), T(v['len']), '' if ON['vo'] else ' enabled="0"',
            '<adjust-volume amount="%.2fdB"/>' % v['gain'] if abs(v['gain']) > 0.01 else ''))
    for k, m in enumerate(MUS):
        j = host(m['start']); mi = m['inf']
        anchored.setdefault(j, []).append('<asset-clip ref="%s" lane="%d" offset="%s" name="%s" start="%s" duration="%s"%s audioRole="music">%s</asset-clip>' % (
            asset(m['path'], mi), -3 - NST - k, TS(local(j, m['start'])), escape(os.path.splitext(os.path.basename(m['path']))[0]), TS(mi.get('bwf', 0) + Fraction(m['in'] * DEN, NUM)), T(m['len']), '' if ON['music'] else ' enabled="0"', '<adjust-volume amount="%.2fdB"/>' % m['gain'] if abs(m['gain']) > 0.01 else ''))
    sp_xml = ''.join(spine)
    for j in range(len(segs)): sp_xml = sp_xml.replace('{ANCH%d}' % j, ''.join(anchored.get(j, [])))
    for k in range(len(gaps)): sp_xml = sp_xml.replace('{ANCHG%d}' % k, ''.join(anchored.get(('g', k), [])))
    nm = escape(name + '_reel')
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n<fcpxml version="1.10"><resources>%s</resources><library><event name="%s"><project name="%s">'
           '<sequence format="%s" duration="%s" tcStart="0s" tcFormat="NDF" audioLayout="stereo" audioRate="48k"><spine>%s</spine></sequence></project></event></library></fcpxml>') % (''.join(res), nm, nm, seq_fmt, T(TOTAL), sp_xml)
    out = os.path.join(EXP, '%s_reel.fcpxml' % name); open(out, 'w', encoding='utf-8').write(xml)
    root = ET.parse(out).getroot()                                      # 自檢：主故事線片段頭尾相接、時間對齊序列影格、總長＝成片
    def fr(v): f = Fraction(v[:-1]) * NUM / DEN; assert f.denominator == 1, '時間沒對齊序列影格：%s' % v; return int(f)
    pos = 0
    for c in [e for e in root.find('.//sequence/spine') if e.tag in ('asset-clip', 'video', 'gap')]:
        assert fr(c.get('offset')) == pos, 'FCPXML 主故事線有空隙或重疊'; pos += fr(c.get('duration'))
    assert pos == TOTAL, 'FCPXML 總長不符 %d≠%d' % (pos, TOTAL)
    files_out.append(out)

print(common.msg('ex.110') % (len(segs), TOTAL, TOTAL / FPS, sum(1 for s in segs if s['xf']), sum(1 for s in segs if s['fi']),
      sum(1 for s in segs if s['kb'][0] != 'none'), len(OVX), len(CAPS), len(MUS), len(VOICE), sum(1 for s in segs if s['asrc'] == 'main' and MMIX)), flush=True)
done(True, files=files_out, seconds=round(TOTAL / FPS, 3), frames=TOTAL)
