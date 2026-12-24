"""Final Cut Pro 交換檔（FCPXML 1.10）：與 export_pr_stack.py 用同一份 cutlist_final，產生『疊軌可換機位』結構。
python -I core\\export_fcpxml.py --project <專案資料夾> [--cutlist 清單.json] [--out 檔名.fcpxml] [--multicam]
--multicam（2026-11-05）：改產多機位版 exports/<序列名>_multicam.fcpxml（multicam 片段＋mc-clip，在 FCP 角度檢視器換機位），做法見檔內「多機位版」
結構（參數同 deliver.project.*）：
  - 主故事線（spine）＝一個 gap 撐滿全長；每台攝影機一個 lane（track_order 第一個＝lane 1，往上遞增），
    每段都放、只有被選中的那段 enabled="1"，其餘 enabled="0"；在 FCP 要換機位＝啟用另一 lane 的同一段、停用原段
  - 攝影機片段 srcEnable="video"（只用畫面，攝影機收音不進來）；主音訊（MIX）放 lane -1，依 audio_pieces 分段
  - 片頭（intro_file）放 0 秒、lane 1（含自己的聲音）；標記掛在 gap 上（start＝序列時間）
  - 所有時間用有理數 "N/fps_num s"（N＝影格數×fps_den），序列與各素材各用自己的幀率對齊影格
  - 路徑：media.dir 可寫 {"windows": ..., "mac": ...}，有 mac 路徑就用 mac 的（FCP 匯入後也可 relink）
黑畫面（2026-11-07 作者）：cutlist 的 blank 片段（source None）＝所有 lane 都不放啟用片段（spine 的 gap 露出＝黑畫面、主音訊照常）；
  主音訊段 src_s<0（錄音機還沒開）＝前面留空；多機位版 blank＝只有主音訊角度的 mc-clip（沒有主音訊就是 gap）。
未驗證：本機沒有 Final Cut Pro。這裡只做結構自檢（XML 合法、影格對齊、每段回推與 cutlist 一致）；
        在 Mac 匯入若 FCP 報錯，把訊息貼回來。"""
import hashlib, math, os, subprocess, sys
from fractions import Fraction
from urllib.parse import quote
from xml.sax.saxutils import escape as _esc
import xml.etree.ElementTree as ET
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common

sys.stdout.reconfigure(encoding='utf-8')
PROJ, args = common.parse_project()
spec = common.load_spec(PROJ)
FP = common.load_tools().get('ffprobe', 'ffprobe')      # Mac 從 Finder 開的 App PATH 沒有 Homebrew，用 tools.json 的路徑
def escape(s): return _esc(str(s), {'"': '&quot;'})     # 都放在屬性裡，雙引號也要轉（標記說明可能有 "）


def opt(n, d=None): return args[args.index(n) + 1] if n in args else d


cut = common.load_json(common.cutlist_arg(PROJ, opt('--cutlist', common.final_cutlist(PROJ))))
o = spec['output']; NUM, DEN = int(o['fps_num']), int(o['fps_den']); FPS = NUM / DEN; FQ = common.FPS_FRAC(NUM, DEN)   # 秒→幀一律 common.sec_to_frames(…, FQ)（2026-11-06 精確時間）
dp = {'track_order': ['wide'], 'disable_unchosen': True, 'intro_file': None, 'intro_with_audio': True, 'markers': True, 'sequence_name': 'multicam_stack'}
dp.update(common.get_path(spec, 'deliver.project', {}) or {})
if not dp.get('intro_enabled', True): dp['intro_file'] = None      # 「使用片頭檔」關閉：路徑保留但不放
md = common.get_path(spec, 'media.dir')
media_dir = md.get(common.platform_key()) if isinstance(md, dict) else md                       # 本機路徑：ffprobe 讀素材用（Windows 上不能拿 Mac 路徑去 probe）
url_dir = (md.get('mac') or media_dir) if isinstance(md, dict) else md                          # FCPXML 裡的 src：FCP 在 Mac 開，有 mac 路徑就寫 mac 的


def probe(p, what):
    if not os.path.exists(p): import handoff_check; _c, _m, _f, _a = handoff_check.path_issue(p, None); sys.exit('%s\n→ %s' % (_m, _f))   # 白話原因（外接碟沒掛上／資料夾不見／檔案不見）同交棒檢查（2026-11-13）
    return subprocess.run([FP, '-v', 'error'] + what + ['-of', 'csv=p=0', p], capture_output=True, encoding='utf-8', errors='replace').stdout.strip()


def info(p):
    """(寬, 高, 幀率分子, 分母, 秒數, 有音訊, 聲道, 取樣率)"""
    v = probe(p, ['-select_streams', 'v:0', '-show_entries', 'stream=width,height,r_frame_rate']).split('\n')[0]      # ffprobe 9：有 tmcd（tref）的 .mov 會多印一份 stream_group 裡的同一軌，只取第一行
    w_, h_, fr = (v.split(',') + ['', '', ''])[:3] if v else ('', '', '')
    if '/' in fr: fn, fd = [int(x) for x in fr.split('/')]
    else: fn, fd = NUM, DEN
    ch = probe(p, ['-select_streams', 'a:0', '-show_entries', 'stream=channels']); sr = probe(p, ['-select_streams', 'a:0', '-show_entries', 'stream=sample_rate'])   # ffprobe 依內部欄位順序輸出，不依要求順序，分開問
    a = ch
    dur = float(probe(p, ['-show_entries', 'format=duration']) or 0)
    tc = probe(p, ['-show_entries', 'stream_tags=timecode:format_tags=timecode']).split()      # 素材原生時間碼；FCP 的素材時間從這裡開始
    tm = 'tmcd' in probe(p, ['-show_entries', 'stream=codec_tag_string']).split()      # 只有 QuickTime tmcd 軌 FCP 才讀得到（2026-11-12：Sony XAVC MP4 的 TC 在 rtmd／M01.XML，FCP 當 0 起算 → 寫 TC 會 relink「no shared media range」）
    tc0 = 0
    if tm and tc and v: tc0 = common.tc_parse(tc[0], round(fn / fd)) or 0      # ';'＝丟幀，照 SMPTE 扣幀（77-1：以前當非丟幀，29.97／59.94 每小時差 3.6 秒）
    return (int(w_) if w_ else 0, int(h_) if h_ else 0, fn, fd, dur, bool(a), int(ch or 0), int(sr or 48000), tc0)


def T(frames, num=NUM, den=DEN):                 # 影格 → 有理數秒，保證對齊影格
    return common.frac_str(common.frames_to_sec(frames, (num, den)))


def url(p):
    p = common.canon_media_path(p).replace('\\', '/')
    return 'file://' + quote(p, safe='/:') if p.startswith('/') else 'file:///' + quote(p, safe='/:')


def rate_code(num, den): return str(num // den) if den == 1 else ('%.2f' % (num / den)).replace('.', '')


# ---- 資源：格式與素材 ----
res, fmt_ids, asset_ids, meta, ST0 = [], {}, {}, {}, {}      # ST0：WAV 的 BWF 起點（秒，common.bwf_start；FCP 照它當素材起點）


def S(key, frames, num, den):     # 素材時間（片段／素材 start）：BWF 起點＋影格（影片 ST0＝0＝跟以前一樣）
    return common.frac_str(ST0.get(key, 0) + common.frames_to_sec(frames, (num, den)))


def fmt(w_, h_, fn, fd):
    k = (w_, h_, fn, fd)
    if k not in fmt_ids:
        fmt_ids[k] = 'r%d' % (len(res) + 1)
        res.append('<format id="%s" name="FFVideoFormat%dx%dp%s" frameDuration="%s" width="%d" height="%d"/>' % (fmt_ids[k], w_, h_, rate_code(fn, fd), T(1, fn, fd), w_, h_))
    return fmt_ids[k]


def asset(key, path, video=True, url_path=None):
    if key in asset_ids: return asset_ids[key]
    url_path = url_path or path
    w_, h_, fn, fd, dur, has_a, ch, sr, tc0 = info(path); meta[key] = (fn, fd, dur, has_a, tc0)
    if video and dur <= 0: print(common.msg('ex.fcp.dead') % os.path.basename(path), flush=True); asset_ids[key] = ''; return ''      # 壞掉的檔（沒複製完、0 位元組）沒有一格可以用：不列進素材清單，不然時間軸明明沒用到它，整份還是被交棒檢查擋下（77-g2）
    fid = fmt(w_, h_, fn, fd) if (video and w_) else None            # 先登記格式再取素材 id，避免 id 撞號
    aid = 'r%d' % (len(res) + 1); asset_ids[key] = aid
    ST0[key] = common.bwf_start(path) if not (video and w_) else Fraction(0)
    a_st, a_du = S(key, tc0, fn, fd), T(common.sec_to_frames(dur, (fn, fd)), fn, fd)
    attrs = 'id="%s" name="%s" uid="%s" start="%s" duration="%s"' % (aid, escape(os.path.splitext(os.path.basename(path))[0]), hashlib.md5(('%s|%s|%s' % (url_path, a_st, a_du)).encode('utf-8')).hexdigest().upper(), a_st, a_du)      # uid 含 start／duration：起點改了就是新 asset，不沿用庫裡舊的
    if fid: attrs += ' hasVideo="1" format="%s" videoSources="1"' % fid
    else: attrs += ' hasVideo="0"'
    if has_a: attrs += ' hasAudio="1" audioSources="1" audioChannels="%d" audioRate="%d"' % (ch or 2, sr)
    else: attrs += ' hasAudio="0"'
    res.append('<asset %s><media-rep kind="original-media" src="%s"/></asset>' % (attrs, url(url_path)))
    return aid


def fcp_xf(f):
    """frame120：機位構圖 → <adjust-transform>（scale＝zoom、position＝% of frame height，X 往右正、Y 往上正；來源與序列同長寬比，conform 倍數＝1）；沒構圖＝空字串"""
    fr = common.cam_frame(PC, f)
    if not fr: return ''
    z, x, y = fr; ar = float(o['width']) / float(o['height'])
    return '<adjust-transform position="%.4f %.4f" scale="%.4f %.4f"/>' % (x * ar * 100, -y * 100, z, z)

seq_fmt = fmt(int(o['width']), int(o['height']), NUM, DEN)
cams = {}
for g in common.cam_groups(common.get_path(spec, 'podcast', {})):      # 一台一軌：同一台拍多人（講話者2＋講話者3）不重複佔軌，key＝第一位講話者
    cams[g['key']] = (g['source'], g['offset_s'])
w = common.get_path(spec, 'podcast.wide')
if w and w.get('camera'): cams['wide'] = (w['camera'], float(w.get('offset_s', 0.0)))   # who104：wide.camera 空＝沒有全景
DR = {k: common.cam_sync(common.get_path(spec, 'podcast', {}), v[0])[1] for k, v in cams.items()}      # 時鐘漂移率 ppm（2026-11-11；0＝跟以前一樣）
order = [k for k in dp['track_order'] if k in cams]
order += [k for k in cams if k not in order]      # 順序沒列到的機位放最上面，避免選中它的段落變黑畫面
if not order: sys.exit(common.msg('ex.089'))
for k in order: asset(k, os.path.join(media_dir, cams[k][0]), url_path=os.path.join(url_dir, cams[k][0]))
PC = common.get_path(spec, 'podcast', {}); MORE = common.cam_more(PC)        # who104 #8：續錄檔（同一條軌／同一個角度，停錄空檔＝gap）
for k in order:
    for c_ in MORE.get(cams[k][0], []): asset('more:' + c_['file'], os.path.join(media_dir, c_['file']), url_path=os.path.join(url_dir, c_['file']))
def akey(k, f): return k if f == cams[k][0] else 'more:' + f
_vid = {}
def vid(ak):                                      # (影像軌自己的格數, 素材幀率)：只有碰到相機自動分檔的接點才會問（77-g2）
    if ak not in _vid:
        f_ = cams[ak][0] if ak in cams else ak[5:]; q_ = common.FPS_FRAC(*meta[ak][:2]); _vid[ak] = (common.video_frames(os.path.join(media_dir, f_), q_, FP), q_)
    return _vid[ak]
start_s = float(cut.get('start_s', 0.0))
intro_fr = 0
if dp.get('intro_file'):
    ip = dp['intro_file']; iid = asset('intro', ip); intro_fr = common.sec_to_frames(meta['intro'][2], FQ)
mix = common.main_audio(spec, PROJ)
if mix: mid = asset('mix', mix, video=False)
BRX = ''                                                                    # who104 #3：B-roll 素材放進事件（不上時間軸），關鍵字「B-roll」
for c_ in common.get_path(spec, 'podcast.cameras', []) or []:
    if not (isinstance(c_, dict) and c_.get('role') == 'broll' and c_.get('file')): continue
    f_ = c_['file']; lp = f_ if os.path.isabs(f_) else os.path.join(media_dir, f_); up = f_ if os.path.isabs(f_) else os.path.join(url_dir, f_)
    if not os.path.exists(lp): continue
    a_ = asset('broll:' + f_, lp, url_path=up); fn_, fd_, du_, ha_, tc_ = meta['broll:' + f_]; dd = T(common.sec_to_frames(du_, (fn_, fd_)), fn_, fd_)
    BRX += '<asset-clip ref="%s" name="%s" start="%s" duration="%s"><keyword start="%s" duration="%s" value="B-roll"/></asset-clip>' % (a_, escape(os.path.splitext(os.path.basename(f_))[0]), S('broll:' + f_, tc_, fn_, fd_), dd, S('broll:' + f_, tc_, fn_, fd_), dd)

# ---- 多機位版（--multicam，2026-11-05 作者）：一個 multicam 片段（每台攝影機一個角度＋主音訊一個角度），時間軸放一串 mc-clip ----
# 多機位時間 0＝最早開始錄的那台（攝影機比聲音早開→攝影機從檔頭整段放、主音訊角度開頭留空白；比錄音機晚開的攝影機同樣在開頭補空白）。
# 錄音機秒 t 的多機位影格＝round((t − O) × fps)，O＝各素材開頭在錄音機時間的最早值（攝影機開頭＝−偏移）。
# 每段 mc-clip：畫面用被選中機位的角度（srcEnable video）、聲音用主音訊角度（audio）；沒有主音訊就用該機位自己的聲音。
# 在 FCP 裡可以直接在角度檢視器換機位。片頭放在最前面（一般片段），標記掛在所在的 mc-clip 上。
if '--multicam' in args:
    labels = {g['key']: g['label'] for g in common.cam_groups(common.get_path(spec, 'podcast', {}))}; labels['wide'] = '全景'
    ANG = order + (['mix'] if mix else [])
    head = {k: common.cam_span(cams[k][1], DR[k], 0.0)[0] for k in order}         # 開頭照時鐘漂移換算（77-g2；沒漂移＝−偏移，跟以前一樣）
    if mix: head['mix'] = 0.0
    O = min(0.0, min(head.values()))
    def m0(t): return common.sec_to_frames(common.sec_q(t) - common.sec_q(O), FQ)
    aid = {k: 'angle-%d' % i for i, k in enumerate(ANG, 1)}; span = {}; spans = {}; angs = []
    for k in ANG:
        fn, fd = meta[k][0], meta[k][1]; g = m0(head[k]); L = common.sec_to_frames_floor(meta[k][2], FQ)            # 素材長度換成序列影格（捨去，不超出素材）
        J = common.split_joins(PC, cams[k][0], lambda f: meta[akey(k, f)][2]) if k != 'mix' else {}                     # 分檔接點（77-g2）
        cut_ = lambda f: J.get(f, (None, None))[1] is not None                                                          # 這個檔後面緊接著下一個檔
        if k != 'mix' and cut_(cams[k][0]): L = min(L, int(vid(k)[0] * FQ / vid(k)[1]))                                  # 接點前只放到影像軌的最後一格（檔長常是聲音比較長）
        span[k] = (g, g + L); src = mix if k == 'mix' else cams[k][0]
        el = ('<gap name="Gap" offset="0s" start="0s" duration="%s"/>' % T(g)) if g > 0 else ''
        if DR.get(k):                                                   # 時鐘漂移（2026-11-11）：角度切成每段 ≤ drift_chunk_s，每段用自己中點的偏移重新對位（段內漂移 ≤ 半格）
            C = max(1, int(common.drift_chunk_s(DR[k], FPS) * FPS)); o_ = g; srcN = vid(k)[0] if cut_(src) else common.sec_to_frames_floor(meta[k][2], (fn, fd))
            while True:
                r0 = common.sec_q(O) + common.frames_to_sec(o_, FQ)
                a_ = max(0, common.sec_to_frames(r0 + common.sec_q(common.off_at(cams[k][1], DR[k], float(r0) + C / FPS / 2)), (fn, fd)))
                Lj = min(C, (srcN - a_) * fd * NUM // (fn * DEN))
                if Lj <= 0: break
                el += '<asset-clip ref="%s" offset="%s" name="%s" start="%s" duration="%s">%s</asset-clip>' % (asset_ids[k], T(o_), escape(os.path.splitext(os.path.basename(src))[0]), S(k, meta[k][4] + a_, fn, fd), T(Lj), fcp_xf(src) if k != 'mix' else '')
                o_ += Lj
            span[k] = (g, o_)
        elif L > 0: el += '<asset-clip ref="%s" offset="%s" name="%s" start="%s" duration="%s"%s>%s</asset-clip>' % (asset_ids[k], T(g), escape(os.path.splitext(os.path.basename(src))[0]), S(k, meta[k][4], fn, fd), T(L), ' audioRole="dialogue"' if k == 'mix' else '', fcp_xf(src) if k != 'mix' else '')
        spans[k] = [span[k]]
        for c_ in (MORE.get(cams[k][0], []) if k != 'mix' else []):          # who104 #8：同一個角度裡接續錄檔，停錄空檔＝gap（不另開角度）
            mk_ = 'more:' + c_['file']; fn2, fd2 = meta[mk_][0], meta[mk_][1]; o2, p2 = common.cam_sync(PC, c_['file'])
            end1 = spans[k][-1][1]; g2 = m0(common.cam_span(o2, p2, 0.0)[0]); sk2 = max(0, end1 - g2); g2 += sk2      # 有漂移時開頭照漂移換算（77-g2）
            a2 = common.sec_to_frames(common.sec_q(O) + common.frames_to_sec(g2, FQ) + common.sec_q(common.off_at(o2, p2, float(common.sec_q(O) + common.frames_to_sec(g2, FQ)))), (fn2, fd2))
            L2 = common.sec_to_frames_floor(meta[mk_][2], FQ) - sk2
            if cut_(c_['file']): L2 = min(L2, int(vid(mk_)[0] * FQ / vid(mk_)[1]) - sk2)
            if L2 <= 0: continue
            pf = next((f_ for f_, j_ in J.items() if j_[1] is not None and j_[1] == J.get(c_['file'], (None, None))[0]), None)      # 接點的前一個檔
            if pf and 0 < g2 - end1 <= common.SPLIT_HOLD:                  # 兩個檔之間差幾格：重複前一個檔的最後幾格畫面，不留空（換到這個角度就不會閃黑）
                pk, h_ = akey(k, pf), g2 - end1; N_, q_ = vid(pk)
                el += '<asset-clip ref="%s" offset="%s" name="%s" start="%s" duration="%s">%s</asset-clip>' % (asset_ids[pk], T(end1), escape(os.path.splitext(os.path.basename(pf))[0]), S(pk, meta[pk][4] + max(0, N_ - math.ceil(h_ * q_ / FQ)), meta[pk][0], meta[pk][1]), T(h_), fcp_xf(pf))
                spans[k][-1] = (spans[k][-1][0], g2); end1 = g2
            if g2 > end1: el += '<gap name="Gap" offset="%s" start="0s" duration="%s"/>' % (T(end1), T(g2 - end1))
            if p2:                                                      # 續錄檔也有時鐘漂移：跟主檔一樣切段、每段用自己中點的偏移（以前整段用開頭的偏移，一小時 40ppm 尾巴差 3 格）
                C = max(1, int(common.drift_chunk_s(p2, FPS) * FPS)); o_ = g2; srcN = vid(mk_)[0] if cut_(c_['file']) else common.sec_to_frames_floor(meta[mk_][2], (fn2, fd2))
                while True:
                    r0 = common.sec_q(O) + common.frames_to_sec(o_, FQ)
                    a_ = max(0, common.sec_to_frames(r0 + common.sec_q(common.off_at(o2, p2, float(r0) + C / FPS / 2)), (fn2, fd2)))
                    Lj = min(C, (srcN - a_) * fd2 * NUM // (fn2 * DEN))
                    if Lj <= 0: break
                    el += '<asset-clip ref="%s" offset="%s" name="%s" start="%s" duration="%s">%s</asset-clip>' % (asset_ids[mk_], T(o_), escape(os.path.splitext(os.path.basename(c_['file']))[0]), S(mk_, meta[mk_][4] + a_, fn2, fd2), T(Lj), fcp_xf(c_['file']))
                    o_ += Lj
                L2 = o_ - g2
            else: el += '<asset-clip ref="%s" offset="%s" name="%s" start="%s" duration="%s">%s</asset-clip>' % (asset_ids[mk_], T(g2), escape(os.path.splitext(os.path.basename(c_['file']))[0]), S(mk_, meta[mk_][4] + max(0, a2), fn2, fd2), T(L2), fcp_xf(c_['file']))
            if spans[k][-1][1] == g2: spans[k][-1] = (spans[k][-1][0], g2 + L2)
            else: spans[k].append((g2, g2 + L2))
        angs.append('<mc-angle name="%s" angleID="%s">%s</mc-angle>' % (escape(labels.get(k, '主音訊' if k == 'mix' else k)), aid[k], el))
    seq_name = (dp.get('sequence_name') or os.path.basename(PROJ)) + '_multicam'
    mc_id = 'r%d' % (len(res) + 1)
    res.append('<media id="%s" name="%s"><multicam format="%s" tcStart="0s" tcFormat="NDF">%s</multicam></media>' % (mc_id, escape(seq_name + ' 多機位'), seq_fmt, ''.join(angs)))
    by_src = {cams[k][0]: k for k in order}; by_src.update({c_['file']: k for k in order for c_ in MORE.get(cams[k][0], [])})   # 續錄檔＝同一個角度
    items, segs, rec, prev, warn = [], [], intro_fr, None, 0
    if intro_fr:
        items.append('<asset-clip ref="%s" offset="0s" name="%s" start="%s" duration="%s" srcEnable="%s" audioRole="dialogue"/>' % (
            iid, escape(os.path.splitext(os.path.basename(dp['intro_file']))[0]), S('intro', meta['intro'][4], meta['intro'][0], meta['intro'][1]), T(intro_fr), 'all' if (meta['intro'][3] and dp.get('intro_with_audio', True)) else 'video'))
    for c in cut['clips']:
        src_s = common.sec_q(c['src_s']) if c.get('src_s') is not None else common.sec_q(start_s) + common.frames_to_sec(rec - intro_fr, FQ)
        if prev and abs(src_s - (prev[0] + common.frames_to_sec(prev[1], FQ))) < common.frames_to_sec(1, FQ) / 2: st = prev[2] + prev[1]      # 接著上一段（同一段聲音）：影格直接接續，不重新取整，避免多一格／少一格
        else: st = m0(src_s)
        k = by_src.get(c['source'], order[0]) if c.get('source') else None; L = int(c['frames'])     # None＝黑畫面（攝影機都還沒開機）
        if k is not None and not any(x <= st and st + L <= y for x, y in spans[k]): warn += 1; print(common.msg('ex.090') % (c['id'], labels.get(k, k)))
        segs.append([rec, L, st, k]); prev = (src_s, L, st); rec += L
    total = rec
    mks = {}
    if dp.get('markers', True):
        for m in common.apply_marker_state(PROJ, cut.get('markers', [])):
            p_ = intro_fr + common.sec_to_frames(m['t_s'], FQ)
            if not (intro_fr <= p_ < total): continue
            i = next(j for j, x in enumerate(segs) if x[0] <= p_ < x[0] + x[1]); c_ = common.marker_color(m); st_ = T(segs[i][2] + p_ - segs[i][0]); v = escape(common.msg('ex.091') % (common.MARKER_KIND_NAME.get(m.get('kind', ''), m.get('kind', '')), m.get('note', '')))
            mks.setdefault(i, []).append(('<chapter-marker start="%s" duration="%s" value="%s" posterOffset="0s"/>' % (st_, T(1), v)) if c_ == 'orange' else
                                         '<marker start="%s" duration="%s" value="%s"%s/>' % (st_, T(1), v, {'red': ' completed="0"', 'green': ' completed="1"'}.get(c_, '')))
    for i, (off_, L, st, k) in enumerate(segs):
        if k is None:                                                   # 黑畫面：只有主音訊角度（沒有主音訊就留 gap）
            items.append(('<mc-clip ref="%s" offset="%s" name="無畫面" start="%s" duration="%s"><mc-source angleID="%s" srcEnable="audio"/>%s</mc-clip>' % (mc_id, T(off_), T(st), T(L), aid['mix'], ''.join(mks.get(i, [])))) if mix else
                         '<gap name="Gap" offset="%s" start="0s" duration="%s">%s</gap>' % (T(off_), T(L), ''.join(mks.get(i, []))))
            continue
        srcs = ('<mc-source angleID="%s" srcEnable="video"/><mc-source angleID="%s" srcEnable="audio"/>' % (aid[k], aid['mix'])) if mix else '<mc-source angleID="%s" srcEnable="all"/>' % aid[k]
        items.append('<mc-clip ref="%s" offset="%s" name="%s" start="%s" duration="%s">%s%s</mc-clip>' % (mc_id, T(off_), escape(labels.get(k, k)), T(st), T(L), srcs, ''.join(mks.get(i, []))))
    name = escape(seq_name)
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n<fcpxml version="1.10"><resources>%s</resources><library><event name="%s">' + BRX.replace('%', '%%') + '<project name="%s">'
           '<sequence format="%s" duration="%s" tcStart="0s" tcFormat="NDF" audioLayout="stereo" audioRate="48k"><spine>%s</spine></sequence></project></event></library></fcpxml>') % (
        ''.join(res), name, name, seq_fmt, T(total), ''.join(items))
    out = opt('--out', os.path.join(PROJ, 'exports', seq_name + '.fcpxml')); os.makedirs(os.path.dirname(out), exist_ok=True)
    open(out, 'w', encoding='utf-8').write(xml)
    # 自檢：XML 合法、時間對齊影格、時間軸連續、每段機位與 cutlist 一致、聲音（主音訊角度）回推跟 audio_pieces 一致
    root = ET.parse(out).getroot()
    def frm(s_):
        f = Fraction(s_[:-1]); v = f * NUM / DEN
        assert v.denominator == 1, '時間沒對齊序列影格：%s' % s_
        return int(v)
    mcs = [e for e in root.find('.//spine') if e.tag in ('mc-clip', 'gap')]; assert len(mcs) == len(cut['clips']), '段數不符'
    pos = intro_fr; aud = []
    for e, c in zip(mcs, cut['clips']):
        assert frm(e.get('offset')) == pos, '時間軸有空隙或重疊'; L = frm(e.get('duration')); st = frm(e.get('start')); pos += L
        v = [x.get('angleID') for x in e.findall('mc-source') if x.get('srcEnable') in ('video', 'all')]
        assert v == ([aid[by_src.get(c['source'], order[0])]] if c.get('source') else []), '第 %d 段機位不符' % c['id']
        if e.tag == 'gap': continue
        if aud and aud[-1][0] + aud[-1][1] == st: aud[-1][1] += L
        else: aud.append([st, L])
    assert pos == total, '總長不符'
    if mix and cut.get('audio_pieces'):
        want = [[m0(pc['src_s']), int(pc['frames'])] for pc in cut['audio_pieces']]
        assert len(aud) == len(want) and all(abs(a[0] - b[0]) <= 1 and a[1] == b[1] for a, b in zip(aud, want)), '聲音段落與 audio_pieces 不一致：%s vs %s' % (aud[:5], want[:5])
    print('角度：' + '、'.join('%s 從 %.2f 秒' % (labels.get(k, '主音訊' if k == 'mix' else k), span[k][0] / FPS) for k in ANG) + '（多機位時間）')
    print(common.msg('ex.092'), out, common.msg('ex.093'), len(ANG), common.msg('ex.094'), len(segs), common.msg('ex.095') + (common.msg('ex.096') if intro_fr else ''), common.msg('ex.097') % (
        total / FPS, sum(len(v) for v in mks.values()), len(aud), warn))
    sys.exit(0)

# ---- 片段 ----
items, n, pieces, skipped = [], 0, [], 0
if intro_fr:
    items.append('<asset-clip ref="%s" lane="1" offset="0s" name="%s" start="%s" duration="%s" srcEnable="%s" audioRole="dialogue"/>' % (
        iid, escape(os.path.splitext(os.path.basename(dp['intro_file']))[0]), S('intro', meta['intro'][4], meta['intro'][0], meta['intro'][1]), T(intro_fr), 'all' if (meta['intro'][3] and dp.get('intro_with_audio', True)) else 'video'))
CVA = [k for k in order if cams[k][0] in set(common.get_path(spec, 'podcast.cam_audio', []) or []) and meta[k][3]]   # 拆出音軌的攝影機（2026-11-11 #23-4）：機內聲放 lane -2、-3…（srcEnable audio、啟用）；沒拆＝跟以前一樣
nca = 0
rec = intro_fr; expect = []; heads = set(); tails = set(); blanks = {}      # heads：開頭在素材之前、留空的啟用段；tails：結尾超出素材、留空的啟用段結束點；blanks：黑畫面段 起→止
for c in cut['clips']:
    rel = rec - intro_fr
    if not c.get('source'): blanks[rec] = rec + int(c['frames'])
    src_s0 = common.sec_q(c['src_s']) if c.get('src_s') is not None else common.sec_q(start_s) + common.frames_to_sec(rel, FQ)
    for li, k in enumerate(order, 1):
      for po, pn, cam, fix in common.lane_media(PC, cams[k][0], src_s0, int(c['frames']), FQ, lambda f: meta[akey(k, f)][2], lambda f: vid(akey(k, f)), c.get('source')):   # who104 #8：續錄檔在同一條 lane；fix＝分檔接點那段的入點格（77-g2）
        ak = akey(k, cam); off, ppm = (cams[k][1], DR[k]) if ak == k else common.cam_sync(PC, cam); fn, fd = meta[ak][0], meta[ak][1]
        src_s = src_s0 + common.frames_to_sec(po, FQ); r0 = rec + po
        off = common.clip_off(off, ppm, src_s, pn, FQ)                             # 片段中點的偏移（時鐘漂移）
        a = common.sec_to_frames(src_s + common.sec_q(off), (fn, fd)) if fix is None else fix; n += 1
        sk = 0
        if a < 0:                                                    # 素材開頭之前的部分留空（start 不可在素材之前）
            sk = -(-(-a) * NUM * fd // (DEN * fn)); a = common.sec_to_frames(src_s + common.frames_to_sec(sk, FQ) + common.sec_q(off), (fn, fd))
            print(common.msg('ex.098') % (k, c['id'], min(sk, pn)))
            if sk >= pn: skipped += 1; continue
        en = (not dp['disable_unchosen']) or (cam == c['source'])
        L = pn - sk; av = (common.sec_to_frames(meta[ak][2], (fn, fd)) - a) * fd * NUM // (fn * DEN)   # 結尾不可超過素材（2026-11-05）：剩餘可用的序列影格數
        if av < L:
            if av <= 0: skipped += 1; continue
            print(common.msg('ex.099') % (k, c['id'], L - av)); L = av
            if en: tails.add(r0 + sk + L)
        items.append('<asset-clip ref="%s" lane="%d" offset="%s" name="%s" start="%s" duration="%s" enabled="%d" srcEnable="video">%s</asset-clip>' % (
            asset_ids[ak], li, T(r0 + sk), escape(os.path.splitext(cam)[0]), S(ak, meta[ak][4] + a, fn, fd), T(L), 1 if en else 0, fcp_xf(cam)))
        if k in CVA: items.append('<asset-clip ref="%s" lane="%d" offset="%s" name="%s" start="%s" duration="%s" srcEnable="audio" audioRole="dialogue"/>' % (
            asset_ids[ak], -2 - CVA.index(k), T(r0 + sk), escape(os.path.splitext(cam)[0]), S(ak, meta[ak][4] + a, fn, fd), T(L))); nca += 1
        if en: expect.append((r0 + sk, L, li))
        if en and sk: heads.add(r0 + sk)
    rec += c['frames']
total = rec
if mix:
    fn, fd = meta['mix'][0], meta['mix'][1]
    pieces = cut.get('audio_pieces') or [{'src_s': start_s, 'frames': total - intro_fr}]
    pos = intro_fr; na = 0
    for pc in pieces:
        L = int(pc['frames']); hs, sq = common.audio_head(pc['src_s'], L, FQ)      # src_s<0（錄音機還沒開）：前面留空
        a = common.sec_to_frames(sq, (fn, fd)); La = L - hs
        av = (common.sec_to_frames(meta['mix'][2], (fn, fd)) - a) * fd * NUM // (fn * DEN)      # 結尾不可超過素材（同攝影機片段的做法；2026-12-04：剪輯清單比主音訊長時，片段會伸到素材外）
        if 0 < La and av < La:
            print('注意：主音訊結尾 %d 幀超出素材，留空' % (La - max(0, av))); La = av
        if La > 0:
            items.append('<asset-clip ref="%s" lane="-1" offset="%s" name="%s" start="%s" duration="%s" audioRole="dialogue"/>' % (
                mid, T(pos + hs), escape(os.path.splitext(os.path.basename(mix))[0]), S('mix', meta['mix'][4] + a, fn, fd), T(La))); na += 1
        pos += L
mk = ''
if dp.get('markers', True):
    def fmk(m):                                                         # 顏色跟預覽頁一致（common.MARKER_COLORS）：紅＝待辦、綠＝已完成、橘＝章節、藍＝一般
        c = common.marker_color(m); st = T(intro_fr + common.sec_to_frames(m['t_s'], FQ)); v = escape(common.msg('ex.091') % (common.MARKER_KIND_NAME.get(m.get('kind', ''), m.get('kind', '')), m.get('note', '')))
        if c == 'orange': return '<chapter-marker start="%s" duration="%s" value="%s" posterOffset="0s"/>' % (st, T(1), v)
        return '<marker start="%s" duration="%s" value="%s"%s/>' % (st, T(1), v, {'red': ' completed="0"', 'green': ' completed="1"'}.get(c, ''))
    mk = ''.join(fmk(m) for m in common.apply_marker_state(PROJ, cut.get('markers', [])) if intro_fr + common.sec_to_frames(m['t_s'], FQ) < total)
name = escape(dp.get('sequence_name') or os.path.basename(PROJ))
xml = ('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n<fcpxml version="1.10"><resources>%s</resources><library><event name="%s">' + BRX.replace('%', '%%') + '<project name="%s">'
       '<sequence format="%s" duration="%s" tcStart="0s" tcFormat="NDF" audioLayout="stereo" audioRate="48k"><spine>'
       '<gap name="Gap" offset="0s" start="0s" duration="%s">%s%s</gap></spine></sequence></project></event></library></fcpxml>') % (
    ''.join(res), name, name, seq_fmt, T(total), T(total), ''.join(items), mk)
out = opt('--out', os.path.join(PROJ, 'exports', (dp.get('sequence_name') or os.path.basename(PROJ)) + '.fcpxml')); os.makedirs(os.path.dirname(out), exist_ok=True)
open(out, 'w', encoding='utf-8').write(xml)

# ---- 自檢：XML 合法、啟用片段連續無縫、數量相符、時間對齊影格 ----
root = ET.parse(out).getroot()
clips = root.findall('.//gap/asset-clip')
assert len(clips) == n - skipped + (1 if intro_fr else 0) + (na if mix else 0) + nca, '片段數不符'


def fr(s):                                  # "N/Ds" → 序列影格數（必須整數）
    f = Fraction(s[:-1]); v = f * NUM / DEN
    assert v.denominator == 1, '時間沒對齊序列影格：%s' % s
    return int(v)


got = sorted((fr(c.get('offset')), fr(c.get('duration')), int(c.get('lane'))) for c in clips if int(c.get('lane')) > 0 and c.get('enabled', '1') == '1' and fr(c.get('offset')) >= intro_fr)
assert got == sorted(expect), '啟用片段與 cutlist 不一致'
pos = intro_fr
for off_, L, _ in got:
    while pos in blanks: pos = blanks[pos]                              # 黑畫面段：本來就沒有啟用片段（片段之間仍不可有空隙）
    if (off_ in heads or pos in tails) and off_ > pos: pos = off_
    assert off_ == pos, '啟用片段有空隙或重疊：%d≠%d' % (off_, pos); pos += L
while pos in blanks: pos = blanks[pos]
assert pos == total or pos in tails, '總長不符'
print(common.msg('ex.092'), out, '| FCPXML 1.10 |', len(order), 'lane ×', len(cut['clips']), common.msg('ex.100') % (total / FPS, mk.count('<marker'), len(pieces)))
