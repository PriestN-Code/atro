"""把剪輯清單轉成 mpv 的 EDL（給預覽頁的節目監視器），並產生時間軸對照表給介面畫軌道、換算時間。
python -I core\\edl_build.py --project <專案資料夾> [--cutlist speaker_switch/cutlist_final.json] [--source proxy|original]
沒有 cutlist_final、也還沒跑流程（沒有 speaker_switch/cutlist.json）：產生「原始剪輯清單」talk/cutlist_manual.json 來讀（timeline.json raw=true），見 raw_cutlist()。
輸出：<專案>/preview/timeline.edl（mpv 直接開）、<專案>/preview/timeline.json：
  clips[]：{id, tl_s（時間軸起秒）, dur_s, source, in_s（來源秒）, src_s（錄音機秒）, camera, speaker, reason}
  cams[]：來自 proxy/proxies.json（機位、代理檔、偏移）＋ edl／shift（對照原始用的 EDL：影像整支＋同一組音訊；EDL 秒 = 錄音機秒 + shift）
  audio[]：音訊多軌（主混音＋各講話者收音），每條在每個 EDL 裡都是一個 !new_stream，介面用 lavfi-complex 做 Solo／Mute
  pieces[]：audio_pieces（錄音機秒→時間軸秒的對照）；markers[]；fps、total_s、media（代理檔或原檔）
  grid：2×2 格子檔＋ grid.edl（格子影像＋同一組音訊）；沒有格子檔時 live:true＋ grid_live.edl（每台一條影像串流，錄音機時間；預覽頁即時 xstack；Mac under＝網頁四格用 grid.web）
黑畫面（2026-11-07 作者）：時間軸 0＝最早啟動的設備；blank 片段（source None，攝影機都還沒開機）與主音訊 src_s<0 的前段（錄音機還沒開）
  都指向 <專案>/preview/black.mp4（ffmpeg lavfi 黑畫面＋靜音，尺寸／fps 照序列設定，長度夠就沿用；要重做但檔案被監視器開著＝改用 black_<長度>_<行程>.mp4）；clips[] 的 blank 帶 camera 'blank'。"""
import glob, json, math, os, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
PROJ, args = common.parse_project()
def opt(name, default=None): return args[args.index(name) + 1] if name in args else default
spec = common.load_spec(PROJ)
FPS = spec['output']['fps_num'] / spec['output'].get('fps_den', 1)
CLP = opt('--cutlist', os.path.join(PROJ, 'speaker_switch', 'cutlist_final.json'))
FFPROBE = common.load_tools().get('ffprobe', 'ffprobe'); FFMPEG = common.load_tools().get('ffmpeg', 'ffmpeg')


def _vdur(p):
    try: return float(subprocess.run([FFPROBE, '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', p], capture_output=True, text=True).stdout.strip() or 0) or None
    except Exception: return None


def vdur(p):                                                           # winperf：檔長依路徑＋大小＋修改時間快取（開專案每次 ffprobe×7）；讀不到＝0 不記
    return common.probe_cache(os.path.join(PROJ, 'preview', 'probe_cache.json'), 'dur', p, _vdur) or 0.0


_flen = {}
def seg(path, start, dur):                                             # 段長不可超過檔長（影格取整／音訊比影像短幾十毫秒時 mpv 會警告 'EDL: entry N uses … but file has only …'）
    if path not in _flen: _flen[path] = vdur(path)
    L = _flen[path]
    if L > 0 and start + dur > L - 1e-4 and L - start > 1e-3: dur = int((L - start) * 1e4 - 1) / 1e4
    path = path.replace('\\', '/'); return '%%%d%%%s,%.4f,%.4f' % (len(path.encode('utf-8')), path, start, dur)


pc = spec.get('podcast', {})


def cam_list():
    c = []
    if (pc.get('wide') or {}).get('camera'): c.append(('wide', pc['wide']['camera'], float(pc['wide'].get('offset_s', 0))))
    for g in common.cam_groups(pc): c.append((g['key'], g['source'], g['offset_s']))      # 同一台拍多人只算一台
    return c


def sdur(f): return vdur(common.source_path(spec, {'source': f}))


def main_audio_len():                                                  # 主混音長度（已在錄音機時間上）；產不出來＝0
    try: p = common.main_audio(spec, PROJ) or ''
    except (Exception, SystemExit) as e: print('主混音長度量不到：', e, flush=True); return 0.0
    return vdur(p) if p and os.path.exists(p) else 0.0


def sync_plan(cams0):
    """ivp1：還沒分析前的時間軸（0＝錄音機開錄）。長度涵蓋主混音與每一台的所有續錄段（只算偏移已知的）。
    回 (總格數, 各台 cam_cover, [(起格, 止格, 第幾台／None＝沒有畫面)])：第一台有畫面（或還沒開機）就用它，否則用別台有畫面的。"""
    covs = [common.cam_cover(pc, src, off, sdur) for _, src, off in cams0]
    fr = lambda s: max(0, int(round(s * FPS)))
    total = max([fr(en) for cv in covs for _, en, _, _ in cv] + [fr(main_audio_len())])
    up = lambda s: max(0, int(math.ceil(s * FPS - 1e-6)))              # 續錄段起點取開始後的第一格（早半格＝多一格黑畫面）
    iv = [[(fr(st) if f == src else up(st), fr(en)) for st, en, f, _ in cv] for (_, src, _), cv in zip(cams0, covs)]
    for v, cv in zip(iv, covs):                                        # 77-g2：自動分檔的接點（前一段的止＝後一段的起）取同一格，不留空（以前那一格換到別台）
        for q in range(1, len(cv)):
            if cv[q - 1][1] == cv[q][0]: j_ = max(0, common.join_frame(cv[q][0], 0.0, common.fps_q(spec))); v[q - 1] = (v[q - 1][0], j_); v[q] = (j_, v[q][1])
    start0 = fr(-float(cams0[0][2]))
    pts = sorted({0, total, min(start0, total)} | {x for v in iv for ab in v for x in ab if x <= total})
    has = lambda i, x, y: any(a <= x and b >= y for a, b in iv[i])
    plan = []
    for x, y in zip(pts, pts[1:]):
        i = 0 if y <= start0 or has(0, x, y) else next((j for j in range(1, len(cams0)) if has(j, x, y)), None)
        if plan and plan[-1][2] == i: plan[-1] = (plan[-1][0], y, i)
        else: plan.append((x, y, i))
    return total, covs, plan


def vlines(cov, a, b, path_of):
    """錄音機秒 [a, b) 的一台攝影機畫面 → EDL 行：照 cam_cover 接各檔，沒畫面的地方放黑畫面；有時鐘漂移就分段、各用中點的偏移"""
    out = []; x = a
    for st, en, f, off in list(cov) + [(b, b, None, 0.0)]:
        s, e = min(max(st, x), b), min(en, b)
        if s - x > 1e-3: out.append(seg(black(s - x), 0.0, s - x)); x = s
        if f is None or e - x <= 1e-4: continue
        ppm = common.cam_sync(pc, f)[1]; C = common.drift_chunk_s(ppm, FPS) if ppm else e - x
        while x < e - 1e-4:
            dj = min(C, e - x); out.append(seg(path_of(f), max(0.0, x + common.off_at(off, ppm, x + dj / 2)), dj)); x += dj
    return out


def raw_cutlist():
    '''原始剪輯清單（2026-11-04 作者：拖進軌道就能剪）：還沒跑流程（沒有 speaker_switch/cutlist.json）但已有攝影機時，
    節目軌放全景（沒有全景就第一位講者的特寫），長度＝主混音與所有續錄段（sync_plan）；第一台沒畫面的段落換別台／黑畫面。寫 talk/cutlist_raw.json（套用前）；
    再由 apply_cuts.py 依 talk/manual_cuts_raw.json 等產生 talk/cutlist_manual.json（跟 cutlist_final 同格式）。攝影機變了才重產（raw_sig）。'''
    cams0 = cam_list()
    if not cams0: return None
    frames, covs, plan = sync_plan(cams0)
    if frames <= 0 or not any(covs): return None
    T_ = os.path.join(PROJ, 'talk'); os.makedirs(T_, exist_ok=True); bp = os.path.join(T_, 'cutlist_raw.json'); fp = os.path.join(T_, 'cutlist_manual.json')
    sig = [[k, s_, round(o, 4)] for k, s_, o in cams0] + [frames]
    more = [[f_, round(o_, 4)] for (_, src, _), cv in zip(cams0, covs) for _, _, f_, o_ in cv if f_ != src]
    if more or len(plan) > 1: sig.append([more, [list(p_) for p_ in plan]])       # 沒有續錄段、單一片段＝簽章跟以前相同
    try: old = common.load_json(bp) if os.path.exists(bp) else {}
    except Exception: old = {}
    if old.get('raw_sig') == sig and os.path.exists(fp): return fp
    base_clips = []
    for n, (x, y, i) in enumerate(plan, 1):
        if i is None: base_clips.append({'id': n, 'source': None, 'in_s': 0.0, 'src_s': round(x / FPS, 4), 'frames': y - x, 'camera': 'blank', 'speaker': None, 'reason': 'camera_ended'}); continue
        key, src, off = cams0[i]
        base_clips.append({'id': n, 'source': src, 'in_s': off if not x else round(x / FPS + off, 4), 'src_s': round(x / FPS, 4), 'frames': y - x, 'camera': key, 'speaker': None if key == 'wide' else key, 'reason': 'raw'})
    base = {'version': 1, 'label': '原始剪輯清單', 'raw': True, 'raw_sig': sig, 'start_s': 0.0, 'markers': [],
            'clips': base_clips,
            'audio_pieces': [{'src_s': 0.0, 'frames': frames}]}
    json.dump(base, open(bp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    r = subprocess.run([sys.executable, '-I', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'apply_cuts.py'), '--project', PROJ], capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode != 0 or not os.path.exists(fp):                   # 套用失敗（例如舊的手動剪超出新長度）：先用沒剪過的整段
        print('原始剪輯清單套用手動剪失敗，改用整段：', (r.stderr or r.stdout or '')[-300:], flush=True)
        json.dump(dict(base, cuts_applied=[]), open(fp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return fp


RAW = False
if '--sync' not in args and not opt('--cutlist') and not os.path.exists(CLP) and not os.path.exists(os.path.join(PROJ, 'speaker_switch', 'cutlist.json')):
    rp = raw_cutlist()
    if rp: CLP = rp; RAW = True
SYNC = '--sync' in args or not os.path.exists(CLP)
if SYNC:                                                               # 還沒有剪輯清單：同步時間軸模式——每台攝影機的主檔與續錄段各當一段（以錄音機時間為軸），監視器播第一台
    cams0 = cam_list()
    if not cams0: sys.exit('專案沒有攝影機（素材設定還沒指定）')
    total, covs, plan = sync_plan(cams0); clips = []
    for (key, src, off), cv in zip(cams0, covs):
        who = {'camera': key, 'speaker': None if key == 'wide' else key, 'reason': 'sync'}
        d = sdur(src); clips.append(dict(who, id=len(clips) + 1, source=src, in_s=off, src_s=0.0, tl=0.0, frames=int(round(max(0.0, d - off) * FPS))))
        for st, en, f_, o_ in cv:
            if f_ != src: clips.append(dict(who, id=len(clips) + 1, source=f_, in_s=round(max(0.0, st + o_), 4), src_s=round(st, 4), tl=round(max(0.0, st), 4), frames=int(round((en - st) * FPS))))
    cl = {'clips': clips, 'markers': [], 'audio_pieces': [{'src_s': 0.0, 'frames': total}], 'sync_mode': True}
else:
    cl = common.load_json(CLP)
use = opt('--source', 'proxy')
px = None
pj = os.path.join(PROJ, 'proxy', 'proxies.json')
if use == 'proxy' and os.path.exists(pj): px = common.load_json(pj)
elif use == 'proxy': print('沒有代理檔（proxy/proxies.json），改用原檔；要順就先跑 make_proxies.py', flush=True)
def skey(src):                                                        # 來源鍵用相對 media.dir 的完整路徑，不只檔名（兩台都有 C0001.MP4 不互蓋，稽核 #10）
    return os.path.normcase(os.path.normpath(str(src or ''))).replace('\\', '/')


by_src = {skey(c['source']): os.path.join(PROJ, c['proxy']) for c in (px or {}).get('cams', [])}
for c in (px or {}).get('more') or []:                                # perf77：續錄檔的代理（make_proxies --more）；還沒做好／做不出來的照舊播原檔
    if isinstance(c, dict) and c.get('source') and c.get('proxy') and os.path.exists(os.path.join(PROJ, c['proxy'])): by_src.setdefault(skey(c['source']), os.path.join(PROJ, c['proxy']))


def media_for(src):
    return by_src.get(skey(src)) or common.source_path(spec, {'source': src})


OUTD = os.path.join(PROJ, 'preview'); os.makedirs(OUTD, exist_ok=True)
BLACK = os.path.join(OUTD, 'black.mp4'); _BUSED = set()                 # _BUSED＝這次的 EDL 指到的黑畫面檔（收舊檔時留著）


def _black_ok(path, key, need):
    try:
        with open(path + '.src', encoding='utf-8') as f: return os.path.exists(path) and f.read().strip() == key and vdur(path) >= need - 1e-3
    except Exception: return False


def _black_unit_ok(path, key):
    try:
        with open(path + '.src', encoding='utf-8') as f: return os.path.getsize(path) > 0 and f.read().strip() == key
    except Exception: return False


def _black_put(tmp, dst, tries):
    '''暫存檔改名成 dst；dst 被別的程式開著（Windows：監視器的 mpv 載著 EDL 就一直開著黑畫面檔）→ 重試後回 False，不丟例外'''
    for i in range(tries):
        try: os.replace(tmp, dst); return True
        except OSError:                                                # PermissionError（WinError 5／32）
            if i + 1 < tries: time.sleep(0.15 * (i + 1))
    return False


def _black_sweep(keep):
    '''收掉沒用到的備用黑畫面檔與上次留下的暫存檔（一小時前的，免得刪到別的行程正在寫的）；刪不掉（還被開著）就下次再收'''
    for f in glob.glob(os.path.join(glob.escape(OUTD), 'black[._]*.mp4')):
        n = os.path.basename(f)
        try:
            if n.endswith('.tmp.mp4'):
                if time.time() - os.path.getmtime(f) > 3600: os.remove(f)
            elif n.startswith('black_') and f not in keep and time.time() - os.path.getmtime(f) > 3600:
                os.remove(f)
                if os.path.exists(f + '.src'): os.remove(f + '.src')
        except OSError: pass


def black(need):
    '''黑畫面＋靜音（給 blank 片段與錄音機開錄前的聲音）：已存在、同尺寸／fps、長度夠就沿用。
    不夠長要重做、但 black.mp4 正被開著換不掉（Windows）→ 改用新檔名 black_<長度>_<行程>.mp4，不讓整個預覽失敗；回傳並記住這次用的檔（BLACK）'''
    global BLACK
    o_ = spec['output']; key = '%sx%s|%s/%s' % (o_['width'], o_['height'], o_['fps_num'], o_.get('fps_den', 1)); base = os.path.join(OUTD, 'black.mp4')
    for f in [BLACK, base] + sorted(glob.glob(os.path.join(glob.escape(OUTD), 'black_*.mp4'))):
        if _black_ok(f, key, need): BLACK = f; _BUSED.add(f); return f
    L = math.ceil(need) + 1; tmp = os.path.join(OUTD, 'black.%d.tmp.mp4' % os.getpid())   # longproj：兩個 edl_build 同時跑會搶同一個暫存檔（FileNotFoundError → 時間軸空）
    G = max(1, round(FPS)); UNIT_S = 10                                 # 單元＝10 個關鍵幀間隔
    unit = os.path.join(OUTD, 'blackunit.mp4'); ukey = '%s|g%d|u%d' % (key, G, UNIT_S); ut = os.path.join(OUTD, 'black.%d.unit.tmp.mp4' % os.getpid())   # 單元留著：之後要更長的黑畫面（或下次開專案）不用再編
    src = ['-f', 'lavfi', '-i', 'color=c=black:s=%sx%s:r=%s/%s' % (o_['width'], o_['height'], o_['fps_num'], o_.get('fps_den', 1))]
    venc = ['-c:v', 'libx264', '-preset', 'ultrafast', '-tune', 'stillimage', '-pix_fmt', 'yuv420p', '-g', str(G)]
    sil = ['-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo']; aenc = ['-c:a', 'aac', '-b:a', '64k']
    try:
        # perf77：超過 10 秒的全尺寸（4K）黑畫面只編開頭 10 秒（單元），再原樣重複接到需要的長度（-c copy）；靜音照舊整條編。
        # 以前整條即時編：4K 每秒只編得出約 8 秒，別台晚半小時才開錄就要等近 4 分鐘，開專案看起來像卡住。規格（尺寸、幀率、關鍵幀間隔、編碼）不變；
        # 10 秒以內的照以前一次編完（短專案做出來的檔跟以前一樣）
        ok = G >= 2 and L > UNIT_S
        if ok:
            try:
                if not _black_unit_ok(unit, ukey):
                    subprocess.run([FFMPEG, '-nostdin', '-v', 'error', '-y'] + src + ['-frames:v', str(G * UNIT_S)] + venc + ['-an', ut], check=True)
                    if _black_put(ut, unit, 2):
                        with open(unit + '.src', 'w', encoding='utf-8') as f: f.write(ukey)
                    else: unit = ut                                    # 換不上去（別的行程正在讀）：這次直接用暫存那支
                subprocess.run([FFMPEG, '-nostdin', '-v', 'error', '-y', '-stream_loop', '-1', '-i', unit] + sil + ['-t', str(L), '-map', '0:v:0', '-map', '1:a:0', '-c:v', 'copy'] + aenc + [tmp], check=True)
                ok = (_vdur(tmp) or 0.0) >= need - 1e-3
            except (subprocess.CalledProcessError, OSError): ok = False
            finally:
                try: os.remove(ut)
                except OSError: pass
        if not ok:                                                     # 短的，或重複接不起來（很舊的 ffmpeg 等）：照以前整條編
            subprocess.run([FFMPEG, '-nostdin', '-v', 'error', '-y'] + src + sil + ['-t', str(L)] + venc + aenc + [tmp], check=True)
        dst = base
        if not _black_put(tmp, dst, 3):
            dst = os.path.join(OUTD, 'black_%d_%d.mp4' % (L, os.getpid()))
            print('黑畫面檔正被使用，改用新檔名：%s' % os.path.basename(dst), flush=True)
            if not _black_put(tmp, dst, 5): raise OSError('黑畫面檔寫不進去：%s' % dst)
    finally:
        try: os.remove(tmp)                                            # 改名成功＝已經不在；失敗＝不留幾十 MB 的暫存
        except OSError: pass
    with open(dst + '.src', 'w', encoding='utf-8') as f: f.write(key)
    BLACK = dst; _BUSED.add(dst); _flen.pop(dst, None)
    print('黑畫面 %d 秒 → %s' % (L, dst), flush=True)
    return dst


_pcs0 = cl.get('audio_pieces') or [{'src_s': float(cl.get('start_s', 0)), 'frames': sum(x['frames'] for x in cl['clips'])}]
_need = max([c['frames'] / FPS for c in cl['clips'] if not c.get('source')] + [min(-p['src_s'], p['frames'] / FPS) for p in _pcs0 if p['src_s'] < 0] + [0.0])
if _need > 0: black(_need)
lines = ['# mpv EDL v0']; clips = []; t = 0.0; limit = (px or {}).get('limit_s')
for k, c in enumerate(cl['clips']):
    d = c['frames'] / FPS; path = media_for(c['source']) if c.get('source') else BLACK      # blank：黑畫面
    if limit and c.get('source') and c['in_s'] + d > limit:          # 測試代理檔只做了前幾秒
        if not SYNC: break
        d = max(0.0, limit - c['in_s'])
    if not SYNC: lines.append(seg(path, c['in_s'] if c.get('source') else 0.0, d))
    clips.append({'id': c['id'], 'tl_s': c['tl'] if SYNC else round(t, 4), 'dur_s': round(d, 4), 'source': c['source'], 'in_s': c['in_s'], 'src_s': c.get('src_s'), 'camera': c.get('camera'), 'speaker': c.get('speaker'), 'reason': c.get('reason')})
    if not SYNC: t += d
if SYNC:                                                               # 監視器照 sync_plan：第一台（含續錄段），它沒畫面的段落換別台／黑畫面；只有一整支時跟以前同一行
    t = total / FPS
    if limit: t = min(t, max([c['dur_s'] + c['tl_s'] for c in clips] + [0.0]))
    if len(plan) == 1 and plan[0][2] == 0 and all(x[2] == cams0[0][1] for x in covs[0]): lines.append(seg(media_for(cams0[0][1]), cams0[0][2], t))
    else:
        for x, y, i in plan:
            a_, b_ = x / FPS, min(y / FPS, t)
            if b_ > a_: lines += vlines(covs[i] if i is not None else [], a_, b_, media_for)
pieces = []; acc = 0.0
for p in _pcs0:
    d = p['frames'] / FPS; pieces.append({'tl_s': round(acc, 4), 'src_s': p['src_s'], 'dur_s': round(d, 4)}); acc += d

# 音訊多軌：主混音＋各講話者收音（都以錄音機時間為基準）。每條各一個 !new_stream；攝影機自帶的聲音一律不用（介面用 lavfi-complex 只接這幾軌）
main_audio = common.main_audio(spec, PROJ) or ''
audio = []
if main_audio and os.path.exists(main_audio): audio.append({'key': 'mix', 'label': '主混音', 'file': main_audio.replace('\\', '/'), 'default_on': True})
for sp_ in pc.get('speakers', []):
    _a = common.spk_audio(spec, PROJ, sp_) if (sp_.get('audio') or {}).get('file') else {}   # mix90：有對齊（offset_s／drift_ppm）＝播對齊檔
    if _a and common.dn_mode(sp_): _a = common.dn_src(spec, PROJ, sp_, _a)             # dfn2：降噪開著且處理檔現成＝監視器放處理後的（沒開不碰）
    af = _a.get('file') or ''; _ch, _st = _a.get('channel'), _a.get('stream')           # 去重鍵＝（檔, 聲道, stream）：同一個多聲道檔的不同聲道各有一條音軌（2026-11-20 mtp0 P0）
    if af and os.path.exists(af) and (af.replace('\\', '/'), _ch, _st) not in [(a['file'], a.get('channel'), a.get('stream')) for a in audio]:
        audio.append(dict({'key': sp_['name'], 'label': sp_['name'], 'file': af.replace('\\', '/'), 'default_on': False}, **({'channel': int(_ch)} if _ch is not None else {}), **({'stream': int(_st)} if _st is not None else {})))
# 拆出影像音軌（2026-11-11 #23-4）：podcast.cam_audio＝[攝影機檔（同 camera／wide.camera 的寫法）]；每台一條獨立音軌 key 'cv:<軌 key>'，
# 用原檔的機內聲（攝影機秒＝錄音機秒＋offset_s，記在音軌上、拼接時換算）；沒拆時 audio[] 與 EDL 跟以前完全一樣
_cvk = set(pc.get('cam_audio') or [])
for c_ in ([{'key': 'wide', 'label': '全景', 'source': pc['wide']['camera'], 'offset_s': float(pc['wide'].get('offset_s', 0))}] if (pc.get('wide') or {}).get('camera') else []) + common.cam_groups(pc):
    cf_ = common.source_path(spec, {'source': c_['source']})
    if c_['source'] in _cvk and os.path.exists(cf_):
        audio.append({'key': 'cv:' + c_['key'], 'label': c_['label'] + ' 機內聲', 'file': cf_.replace('\\', '/'), 'default_on': False, 'offset_s': round(float(c_['offset_s'] or 0), 4), 'cam': c_['key'], 'source': c_['source']})
        if common.cam_sync(pc, c_['source'])[1]: audio[-1]['drift_ppm'] = common.cam_sync(pc, c_['source'])[1]      # 時鐘漂移（2026-11-11）：拼接時分段換算
# intaud2：監視器即時聽處理後（audio.bus.mon）＋跨軌 gate 開＝每位講話者多一條 gate 包絡音軌（1 kHz WAV，錄音機時間，跟講話者音軌同樣拼接），接在 audio[] 之後；
# 沒開 mon＝aenv 空、所有 EDL 與 timeline.json 跟以前一字不差
import reel_audio
_ak = {a['key'] for a in audio}
aenv = [{'key': n, 'file': f.replace(chr(92), '/')} for n, f in reel_audio.talk_mon_env(spec, PROJ, FFMPEG)]
if any(e['key'] not in _ak for e in aenv): aenv = []


def aseg(a_, s0, d):                                                  # 一段音訊（錄音機秒 s0 起 d 秒）→ EDL 行；換算成檔案秒＜0（錄音機／攝影機還沒開錄）的前段放黑畫面檔的靜音
    if a_.get('drift_ppm'):                                           # 機內聲有時鐘漂移：每 drift_chunk_s 一段，各用中點的偏移
        C = common.drift_chunk_s(a_['drift_ppm'], FPS); out = []; x = 0.0
        while x < d - 1e-4:
            dj = min(C, d - x); out += aseg(dict(a_, drift_ppm=0, offset_s=common.off_at(float(a_.get('offset_s') or 0), a_['drift_ppm'], s0 + x + dj / 2)), s0 + x, dj); x += dj
        return out
    s0 = s0 + float(a_.get('offset_s') or 0)
    if s0 >= 0: return afile(a_['file'], s0, d)
    h = min(d, -s0); out = [seg(black(h), 0.0, h)]                    # 機內聲的偏移可能比 _need 長：black() 長度不夠才重做
    if d - h > 1e-4: out += afile(a_['file'], 0.0, d - h)
    return out


def afile(path, s0, d):                                               # 檔案秒 s0 起 d 秒；時間軸比這支收音長（別台續錄段／主混音較長）：超過的部分補靜音，後面的段落才不會往前擠
    if path not in _flen: _flen[path] = vdur(path)
    L = _flen[path]
    if L <= 0 or s0 + d <= L + 0.5: return [seg(path, s0, d)]
    h = max(0.0, L - s0); h = h if h > 1e-3 else 0.0
    return ([seg(path, s0, h)] if h else []) + [seg(black(d - h), 0.0, d - h)]


for a_ in audio + aenv:                                               # 節目 EDL：音訊依刪除段拼接（intaud2：gate 包絡音軌同樣拼）
    lines.append('!new_stream'); used = 0.0
    for pc_ in pieces:
        if used >= t - 1e-3: break
        d = min(pc_['dur_s'], t - used)
        lines += aseg(a_, pc_['src_s'], d)                            # 錄音機開錄之前（攝影機比錄音機早開）：前段放黑畫面檔的靜音
        used += d
open(os.path.join(OUTD, 'timeline.edl'), 'w', encoding='utf-8', newline='\n').write('\n'.join(lines) + '\n')

# 機位清單一律照專案目前的配法（2026-11-04）：一台一筆，共用一台的 key＝第一位講話者、label＝「講話者2＋講話者3」；
# 代理檔只提供 proxy／duration_s（proxies.json 的 key／label 可能是舊配法）。有代理檔時照代理檔的順序（特寫在前、全景在後），沒有就全景在前
pxc = {skey(c['source']): c for c in (px or {}).get('cams', [])}
w_ = [{'key': 'wide', 'label': '全景', 'source': pc['wide']['camera'], 'offset_s': float(pc['wide'].get('offset_s', 0))}] if (pc.get('wide') or {}).get('camera') else []
g_ = [{'key': g['key'], 'label': g['label'], 'source': g['source'], 'offset_s': g['offset_s'], 'speakers': g['speakers']} for g in common.cam_groups(pc)]
cams = common.cam_order(w_, g_, bool(pxc))
for c in cams:
    p_ = pxc.get(skey(c['source'])) or {}; c['proxy'] = p_.get('proxy'); c['duration_s'] = p_.get('duration_s', 0) if p_.get('proxy') else 0
covers = []                                                           # ivp1：有已定位續錄段的機位 → cam_cover；沒有＝None（跟以前一樣）
for c in cams:
    cv = common.cam_cover(pc, c['source'], c.get('offset_s'), lambda f: vdur(media_for(f))) if common.cam_more(pc).get(c['source']) else []
    covers.append(cv if any(x[2] != c['source'] for x in cv) else None)
for i, c in enumerate(cams):                                          # 對照原始 EDL：整支機位影像（從錄音機開始的那一刻起）＋ 連續的同一組音訊；EDL 秒 = 錄音機秒 + shift
    path = media_for(c['source']); off = float(c.get('offset_s') or 0)
    L = float(c.get('duration_s') or 0) or vdur(path); c['duration_s'] = L
    v0 = max(0.0, off); d = max(0.0, L - v0); shift = min(0.0, off); ppm = common.cam_sync(pc, c['source'])[1]
    cv = covers[i]
    if cv:                                                            # ivp1：有續錄段＝整串接起來（停錄空檔黑畫面）；duration_s 改成整串（小地圖用）
        d = max(0.0, cv[-1][1] + shift); c['duration_s'] = round(v0 + d, 4); ppm = 0.0
        el = ['# mpv EDL v0'] + vlines(cv, -shift, -shift + d, media_for)
    else: el = ['# mpv EDL v0', seg(path, v0, d)]
    if ppm:                                                           # 時鐘漂移（2026-11-11）：影像每 drift_chunk_s 一段、各用中點的偏移，聲音照錄音機時間連續 → EDL 秒＝錄音機秒＋shift 仍成立
        C = common.drift_chunk_s(ppm, FPS); el = el[:1]; x = 0.0
        while x < d - 1e-4:
            dj = min(C, d - x); r_ = x - shift; el.append(seg(path, max(0.0, r_ + common.off_at(off, ppm, r_ + dj / 2)), dj)); x += dj
    for a_ in audio + aenv: el += ['!new_stream'] + aseg(a_, -shift + 0.0, d)
    rel = 'preview/cam_%d.edl' % (i + 1); open(os.path.join(PROJ, rel), 'w', encoding='utf-8', newline='\n').write('\n'.join(el) + '\n')
    c['edl'] = rel; c['shift'] = round(shift, 4)
grid = (px or {}).get('grid')
for c in cams:                                                        # frame120：機位構圖帶進預覽資料（介面即時用 mpv zoom／pan 與 lavfi crop）
    _f = common.cam_frame(pc, c.get('source'))
    if _f: c['frame'] = {'zoom': _f[0], 'x': _f[1], 'y': _f[2]}
    _e = ((pc.get('cam_colors') or {}).get(common.more_main(pc, c.get('source'))))   # intcol：機位調色（原樣；沒有＝不加欄位，舊專案預覽資料不變）
    if isinstance(_e, dict) and _e: c['color'] = _e
ANYF = any(c.get('frame') for c in cams)
if grid:                                                              # 2×2 格子已經是錄音機時間
    gp = os.path.join(PROJ, grid['proxy']); L = float(grid.get('duration_s') or 0) or vdur(gp)
    el = ['# mpv EDL v0', seg(gp, 0.0, L)]
    for a_ in audio + aenv: el += ['!new_stream'] + aseg(a_, 0.0, L)
    open(os.path.join(OUTD, 'grid.edl'), 'w', encoding='utf-8', newline='\n').write('\n'.join(el) + '\n'); grid = dict(grid, edl='preview/grid.edl')
if cams:                                                              # 沒有格子檔（2026-11-11 作者）：即時四格——每台一條影像串流（錄音機時間；有代理檔用代理、沒有才用原檔），預覽頁用 lavfi-complex 的 xstack 合成
    el = ['# mpv EDL v0']; ends = []; src_orig = False; web = []
    for k, c in enumerate(cams[:4]):
        path = media_for(c['source']); off = float(c.get('offset_s') or 0); L = float(c.get('duration_s') or 0) or vdur(path); ppm = common.cam_sync(pc, c['source'])[1]
        src_orig = src_orig or path == common.source_path(spec, {'source': c['source']}) and not c.get('proxy')
        rec0 = max(0.0, -off); rec1 = rec0 + max(0.0, L - max(0.0, off))     # 攝影機比錄音機晚開（偏移為負）：前 |偏移| 秒補黑，不整格早播
        if k: el.append('!new_stream')
        if rec0 > 1e-3: el.append(seg(black(rec0), 0.0, rec0))
        if covers[k]:                                                 # ivp1：續錄段接在同一格
            rec1 = max(rec0, covers[k][-1][1]); el += vlines(covers[k], rec0, rec1, media_for); ends.append(rec1); continue
        C = common.drift_chunk_s(ppm, FPS) if ppm else max(rec1 - rec0, 1e-3); r_ = rec0
        while r_ < rec1 - 1e-4:                                           # 漂移：每 drift_chunk_s 一段、各用中點的偏移（跟 cam_N.edl 同一套）
            dj = min(C, rec1 - r_); el.append(seg(path, max(0.0, r_ + common.off_at(off, ppm, r_ + dj / 2)), dj)); r_ += dj
        ends.append(rec1); web.append({'path': os.path.abspath(path), 'off': off, 'ppm': ppm, 'rec0': round(rec0, 4), 'rec1': round(rec1, 4)})   # R3：Mac 網頁四格（<video>）每格的檔案與時間對應（攝影機秒＝錄音機秒＋off_at）
    GL = round(max(ends + [main_audio_len()]), 3)
    for a_ in audio + aenv: el += ['!new_stream'] + aseg(a_, 0.0, GL)
    open(os.path.join(OUTD, 'grid_live.edl'), 'w', encoding='utf-8', newline='\n').write('\n'.join(el) + '\n')
    lg = {'live': True, 'proxy': None, 'edl': 'preview/grid_live.edl', 'cells': [c['key'] for c in cams[:4]], 'duration_s': GL, 'source': 'original' if src_orig else 'proxy', 'cell_w': 960, 'cell_h': 540, 'web': web}
    if any(covers[:4]): lg['web'] = []                                # ivp1：網頁四格一格只能放一支檔：有續錄段＝改走 mpv 即時合成
    grid = lg if (not grid or ANYF or any(covers[:4])) else dict(grid, live_alt=lg)       # frame120：有機位構圖（2×2 格要即時裁）＝一律用即時四格；已有格子檔但還沒設構圖時備一份 live_alt，介面一設構圖就換過去
info = {'fps': FPS, 'total_s': round(t, 4), 'media': 'proxy' if by_src else 'original', 'clips': clips, 'pieces': pieces,
        'markers': [dict(m, hex=common.MARKER_COLORS[m['color']]['hex'], key=common.marker_key(m)) for m in common.apply_marker_state(PROJ, cl.get('markers') or []) if m.get('t_s', 0) <= t], 'cams': cams, 'grid': grid,
        'main_audio': main_audio, 'cuts': cl.get('cuts_applied') or [], 'sync_mode': bool(cl.get('sync_mode')), 'audio': audio, 'raw': RAW and not SYNC,
        'lv_files': {x['key']: x['json'].replace(chr(92), '/') for x in common.level_targets(spec, PROJ)}}   # 波形包絡檔（#24／#23-3）：main.js 讀，缺檔背景補算
if reel_audio.talk_dual_ready(PROJ) or (reel_audio.bus_clean(common.get_path(spec, 'audio.bus')) or {}).get('mon'): info['talk_mon'] = True   # S0：切換鈕的「多軌」那邊聽得到（量過整集或專案存了平常聽多軌）；沒量過＝不加欄位
info['talk_side'] = 'b' if (reel_audio.bus_clean(common.get_path(spec, 'audio.bus')) or {}).get('mon') else 'a' if info.get('talk_mon') else None
if info['talk_side'] is None: del info['talk_side']
if aenv: info['aenv'] = aenv
_black_sweep(_BUSED)
json.dump(info, open(os.path.join(OUTD, 'timeline.json'), 'w', encoding='utf-8'), ensure_ascii=False)
print('EDL %d 段 %.1f 秒（%s）音訊 %d 軌 → %s' % (len(clips), t, info['media'], len(audio), os.path.join(OUTD, 'timeline.edl')), flush=True)
