"""套用刪除到時間軸（通用版，2026-11-01 作者要求；取代 NEWS_edit/build_final_xml.py 的專案專用邏輯）。
python -I core/apply_cuts.py --project <專案資料夾> [--cutlist speaker_switch/cutlist.json] [--cuts talk/cut_plan.json] [--out speaker_switch/cutlist_final.json]
輸入：切機位的剪輯清單（時間軸連續、從 start_s 起）、聲音切點計畫（每筆 src_a／src_b＝錄音機時間，action 不是 remove 的略過）
做法（全部以影格計算，錄音機時間為準）：
  1. 把每個刪除範圍從時間軸拿掉，鏡頭被切開的部分各自保留，時間軸往前接（ripple）
  2. 碎片併鏡：夾在同一機位兩段之間、短於 sliver_merge_s 的鏡頭併入該機位（預設 1.5 秒）
  3. 插話改全景（選用）：指定講話者（interject.speaker）在別人說話當中 1–6 秒的插話，前後各 pad_s 秒改成全景；
     需要 talk/transcript_<講話者>.json（talk_transcribe.py 產生）；沒指定講話者就不做
  4. 手動覆寫（選用）：talk.apply.overrides＝[{src_a, src_b（錄音機秒）, cam, seam}, …]（cam_override.py 寫；seam＝邊界留成接點、跟前後同機位也不併段）；舊格式 [最終時間軸起秒, 止秒, 機位] 照舊套用
  5. 標記依刪除位移；落在被刪範圍內的丟掉
  6. 刪除接點必須換機位（2026-11-02 作者）：接點前後同一機位會讓人物跳格 → 接點後那側改成別的機位（特寫→全景、全景→講話者特寫）至少 hold_s 秒；換不了就留 jump_cut 標記
  7. 黑畫面（2026-11-07 作者）：時間軸 0＝最早啟動的設備；任何一段落在該機位開機之前的部分改成 blank（source None、camera 'blank'、in_s 0），聲音照常
輸出：同格式的剪輯清單，另加每段的 src_s（錄音機秒，export_pr_stack 用它定位，不再假設時間軸連續）、
      audio_pieces（主音訊要放的段：src_s＋frames）、cuts_applied、keeps_applied（「加回」的保留覆寫）；沒有刪除計畫時就是原清單加 src_s。
原始剪輯清單（2026-11-04）：還沒跑流程時預設改成 talk/cutlist_raw.json → talk/cutlist_manual.json，手動剪讀 talk/manual_cuts_raw.json、換機位讀 talk.apply.overrides_raw（common.edit_paths）。
手動刪除／加回：talk/manual_cuts.json＝[{src_a, src_b（錄音機秒）, action: 'remove'|'keep', source, text, at, exact?}]，依順序套用（keep＝把前面的刪除在該範圍扣掉）；exact＝時間軸拖邊緣，不貼齊停頓。
參數：talk.apply.*（專案設定「套用刪除到時間軸」）。"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common

sys.stdout.reconfigure(encoding='utf-8')
PROJ, args = common.parse_project()
def _plain_oserror(t, e, tb):                          # -77 再檢查：檔案被別的程式開著（Windows 常見：防毒掃描、剪輯軟體、檔案總管預覽）／沒有寫入權限／磁碟滿＝一句白話，不丟程式錯誤（結束碼照舊非零）；其他錯誤照舊
    import errno
    f = os.path.basename(str(getattr(e, 'filename2', None) or getattr(e, 'filename', None) or '')); f = f[:f.rindex('.json') + 5] if f.endswith('.tmp') and '.json' in f else f
    if issubclass(t, PermissionError): sys.stdout.flush(); print(common.msg('cutq.locked').replace('{f}', f or '?'), file=sys.stderr, flush=True)
    elif issubclass(t, OSError) and getattr(e, 'errno', None) == errno.ENOSPC: sys.stdout.flush(); print(common.msg('cutq.diskFull'), file=sys.stderr, flush=True)
    else: sys.__excepthook__(t, e, tb)
sys.excepthook = _plain_oserror
_LOCK = common.work_lock(PROJ, 'apply')                               # -77 再檢查：同一個專案一次只套用一個（連剪兩刀、流程與手動同時）；要在讀任何檔之前拿，留到結束
spec = common.load_spec(PROJ)
_fg = common.fps_guard(PROJ, spec)                                    # exportsync：已剪過的專案被改了輸出 fps＝舊格數會被讀錯，不動剪輯資料
if _fg: sys.exit(_fg)


def opt(n, d=None): return args[args.index(n) + 1] if n in args else d


def _stop(key, p):                                     # -77 再檢查：要用的檔不在／讀不到（寫到一半、0 位元組）＝一句白話＋怎麼救（結束碼 2），不丟程式錯誤
    sys.stdout.flush(); print(common.msg(key).replace('{f}', os.path.relpath(p, PROJ).replace('\\', '/')), file=sys.stderr, flush=True); sys.exit(2)   # 印到 stderr：App 手動剪顯示的是 stderr（印在 stdout 只會看到「Command failed…」）；流程頁取紀錄檔最後一行，兩邊都看得到


def _num(v):                                           # 是不是有限的數字（缺、空值、NaN、無限大＝不是；數字字串照舊收）
    if v is None or isinstance(v, bool): return False
    try: v = float(v)
    except (TypeError, ValueError): return False
    return v == v and abs(v) != float('inf')


def _skipped(p, n):                                    # 看不懂的紀錄不套，但要說（⚠ 開頭＝流程頁顯示成警告）
    if n: print('⚠ ' + common.msg('cutq.skipRows').replace('{f}', os.path.relpath(p, PROJ).replace('\\', '/')).replace('{n}', str(n)), flush=True)


FPS = common.fps(spec); FQ = common.fps_q(spec)     # 秒→幀一律走 Fraction（common.sec_to_frames，2026-11-06）
A = {'sliver_merge_s': 1.5, 'interject': {'speaker': '', 'min_s': 1.0, 'max_s': 6.0, 'pad_s': 0.25, 'merge_gap_s': 0.6, 'neighbor_window_s': 1.2}, 'overrides': [], 'wide_key': 'wide',
     'jump_cut': {'enabled': True, 'hold_s': 4.0}}
cfg = common.get_path(spec, 'talk.apply', {}) or {}
A.update({k: v for k, v in cfg.items() if k not in ('interject', 'jump_cut')}); A['interject'].update(cfg.get('interject') or {}); A['jump_cut'].update(cfg.get('jump_cut') or {})
EP = common.edit_paths(PROJ)                                          # 原始剪輯清單（還沒跑流程）：讀寫 talk/ 那組，不套自動聲音切點計畫
cut_p = opt('--cutlist', EP['base'])
cuts_p = opt('--cuts', '' if EP['raw'] else os.path.join(PROJ, 'talk', 'cut_plan.json'))
out_p = opt('--out', EP['final'])
if EP['raw']: A['overrides'] = cfg.get(EP['ov_key']) or []; A['interject']['speaker'] = ''
if not os.path.exists(cut_p): _stop('cutq.noBase', cut_p)
try:
    cut = common.load_json(cut_p)
    if not isinstance(cut, dict) or not isinstance(cut.get('clips'), list): raise ValueError
except Exception: _stop('cutq.badBase', cut_p)
START = float(cut.get('start_s', common.get_path(spec, 'podcast.start_s', 0.0)))
START_Q = common.sec_q(START)
fr = lambda s: common.sec_to_frames(s, FQ)                       # 長度（秒）→ 幀
frs = lambda s: common.sec_to_frames(common.sec_q(s) - START_Q, FQ)   # 錄音機絕對秒 → 相對 start_s 的幀（先各自轉分數再相減，不做 float 相減）
sec_out = lambda frames, nd: common.json_s(START_Q + common.frames_to_sec(frames, FQ), nd)   # 相對幀 → 錄音機秒（寫 JSON 用）

# 機位 key（source 檔名 → 講話者名／wide）
cams = {}
for g in common.cam_groups(common.get_path(spec, 'podcast', {})): cams[g['source']] = g['key']   # 同一台多位講者（講話者2＋3）→ 組的 key，不然後面的講者會蓋掉前面的
MORE = common.cam_more(common.get_path(spec, 'podcast', {}))                                     # who104 #8：續錄段（同一台中途停錄又續錄）
w = common.get_path(spec, 'podcast.wide')
if w and not w.get('camera'): w = None                             # who104：沒有全景（{'camera': ''}）
if w: cams[w['camera']] = A['wide_key']
for _m, _l in MORE.items():
    for _c in _l:
        if _m in cams: cams[_c['file']] = cams[_m]                     # 續錄段的機位 key＝主檔的
WIDE_SRC = w['camera'] if w else None
# -77：對齊沒把握／忽略的機位，自動插進來的鏡頭（插話、接點換機位、檔尾換台）不用它；手動換機位照做。原始剪輯清單（手剪）不套。
AVOID = set() if EP['raw'] else common.auto_avoid(common.get_path(spec, 'podcast', {}))
def ok_cam(src): return not src or str(src).replace('\\', '/') not in AVOID
FREE_CAMS = [g['source'] for g in common.cam_groups(common.get_path(spec, 'podcast', {})) if not g['speakers'] and ok_cam(g['source'])]      # 沒有指定講話者的相機：只當替補
CLOSEUPS = [g['source'] for g in common.cam_groups(common.get_path(spec, 'podcast', {})) if ok_cam(g['source'])]
AUTO_WIDE = None if not WIDE_SRC else WIDE_SRC if ok_cam(WIDE_SRC) else next(iter(CLOSEUPS), None)      # 全景沒把握＝第一台對上的當替身

# 1) 原時間軸（影格，0＝start_s）→ 鏡頭表 [a, b, clip]
shots = []; t = 0
for c in cut['clips']:
    shots.append([t, t + int(c['frames']), c]); t += int(c['frames'])
TOTAL0 = t
# 刪除範圍（影格，相對 start_s）
R = []
if cuts_p and os.path.exists(cuts_p):
    try:
        _plan = common.load_json(cuts_p)
        if not isinstance(_plan, list): raise ValueError
    except Exception: _stop('cutq.badPlan', cuts_p)
    _bad = 0
    for x in _plan:
        if not isinstance(x, dict): _bad += 1; continue
        if x.get('action', 'remove') != 'remove': continue
        if not (_num(x.get('src_a')) and _num(x.get('src_b'))): _bad += 1; continue      # 缺時間／空值／NaN：以前空值被當成 0 秒＝從頭多剪一段
        a, b = frs(x['src_a']), frs(x['src_b'])
        a, b = max(0, a), min(TOTAL0, b)
        if b > a: R.append([a, b])
    _skipped(cuts_p, _bad)
mc_p = EP['manual']                 # 編輯器「選字即剪」寫的手動刪除（錄音機秒），跟聲音切點計畫一起套
# 「加回」（2026-11-04 作者）：manual_cuts.json 裡 action='keep' 的項目＝保留覆寫，依檔案順序套用——keep 把它之前所有刪除（聲音切點計畫＋前面的手動剪）
# 在這個範圍內扣掉；之後再剪同一處的 remove 仍然有效。扣完剩下短於 KEEP_MIN 的刪除碎片一併還原（不然會多出只剪掉零點幾秒的接點，還觸發接點換機位）。
KEEP_MIN = fr(0.25)
keeps = []


def subtract(R, a, b):
    out = []
    for ra, rb in R:
        if rb <= a or ra >= b: out.append([ra, rb]); continue
        if a - ra >= KEEP_MIN: out.append([ra, a])
        if rb - b >= KEEP_MIN: out.append([b, rb])
    return out


# 選字即剪的接點貼齊停頓（2026-11-05 作者：逐字稿剪掉後前後聲音接得不自然）：手動剪用的是詞時間（Whisper 可差零點幾秒，會切到字頭字尾、或留下整段停頓），
# 跟「修剪停頓」同一個音量包絡（talk/lv_cut.json 或 lv_main.json，20ms）、同一組門檻（talk.joins.cut_quiet_db／cut_gap_min_s／cut_in_pre_s）重找切點：
# 切出＝名義點附近最近一段靜音的開頭（前一句字尾完整收掉），切入＝名義點附近最近一段靜音結束、下一個起音前 cut_in_pre_s；靜音要貼著名義點（≤0.08 秒，容許詞時間誤差），只增減靜音、不碰聲音。
# 找不到靜音（連續說話）那一側照名義點（取最低點會把短字整個縮掉，小安 730.56「好」實例）；貼齊後短於名義長度一半也照名義點。
# manual_cuts.json 照存名義點（復原／加回不受影響），只在套用時換算；加回蓋住整筆名義範圍時，連貼齊多剪的停頓一起還原。沒有包絡檔就照名義點。
JN = {'cut_quiet_db': -45.0, 'cut_gap_min_s': 0.06, 'cut_in_pre_s': 0.15}; JN.update({k: v for k, v in (common.get_path(spec, 'talk.joins', {}) or {}).items() if k in JN})
_lvp = LV = None
for _p in (os.path.join(PROJ, 'talk', 'lv_cut.json'), os.path.join(PROJ, 'talk', 'lv_main.json')):
    if not os.path.exists(_p): continue
    try: _x = common.load_json(_p)
    except Exception: _x = None                        # 寫到一半／0 位元組：以前直接丟 JSON 錯誤，之後每一次手動剪都失敗
    if isinstance(_x, list) and _x: _lvp, LV = _p, _x; break
    if _p.endswith('lv_cut.json'): print('⚠ ' + common.msg('cutq.badLvCut'), flush=True)   # 指定的剪點參考包絡讀不到：改用總混音，要說一聲
if LV is None:                                         # 包絡被 retire（改名 .old）：現場用主混音重算 lv_main（#24；原本會默默退回名義點）
    try: LV = common.main_levels(spec, PROJ)
    except Exception as e: print('主混音包絡重算失敗，照名義點：', e, flush=True)
ST = 0.02; SNAP_W = float(A.get('snap_w_s', 0.08)); snapped = 0; snaps = []   # snap_w_s／ext_max_s：沒有 UI，只給剪輯習慣檔（habits_learn.py）覆寫（2026-11-12）


def lvl(t): return LV[min(len(LV) - 1, max(0, int(round(t / ST))))]


def gap_near(t):                                       # 貼著名義點（距離 ≤ SNAP_W）的一段靜音 (起, 止)；名義點落在靜音裡就是那一段。
    # 只看貼著的：中間隔著聲音的靜音不能用，不然會把沒選的字（或選了的字）一起剪掉／留下（小安 561.88「所以」實例）
    i0, i1 = max(0, int((t - SNAP_W) / ST)), min(len(LV) - 1, int((t + SNAP_W) / ST)); best = None; i = i0
    while i <= i1:
        if LV[i] < JN['cut_quiet_db']:
            j, k = i, i
            while j > 0 and LV[j - 1] < JN['cut_quiet_db']: j -= 1
            while k + 1 < len(LV) and LV[k + 1] < JN['cut_quiet_db']: k += 1
            g = (j * ST, (k + 1) * ST)
            if g[1] - g[0] >= JN['cut_gap_min_s'] - 1e-9:
                d = 0 if g[0] <= t <= g[1] else min(abs(g[0] - t), abs(g[1] - t))
                if d <= SNAP_W and (best is None or d < best[0]): best = (d, g)
            i = k + 1
        else: i += 1
    return best[1] if best else None


# 剪點在聲音上、貼著找不到停頓 → 沿連續聲音往外延到停頓（2026-11-12 作者「一帶一路」選「一路」：Whisper 把「路」標到 3791.31，尾音拖到 3791.48、真停頓 3791.50–3791.64，照詞時間剪殘留 0.19 秒尾音）。
# 防呆（小安 561.88「所以」）：只往外（不縮進選取）；整段停頓必須落在相鄰那個詞的詞時間範圍內（容差 EXT_TOL）＝詞時間標歪、那個詞真正的聲音在停頓另一側；
# 停頓延伸到相鄰詞之外＝相鄰詞的聲音就是剪點後那段連續聲音（小安_2 選「說」561.66–561.88，「所以」561.88–562.18 有聲、停頓 562.20 起延到詞尾 562.42 之後），不延；延伸 ≤ EXT_MAX 秒。
# 相鄰詞＝講話者逐字稿（同編輯器：podcast.speakers 的 transcript_<名>.json，沒有才用 transcript_mix.json）裡邊界貼著剪點（≤ 0.03 秒）的詞；找不到就不延。
EXT_MAX = float(A.get('ext_max_s', 0.35)); EXT_TOL = 0.04
WORDS = []
_tn = [os.path.join(PROJ, 'talk', 'transcript_%s.json' % sp['name']) for sp in common.get_path(spec, 'podcast.speakers', []) or []]
for _tp in ([p for p in _tn if os.path.exists(p)] or [os.path.join(PROJ, 'talk', 'transcript_mix.json')]):
    try: WORDS += [(float(w[0]), float(w[1])) for s in (common.load_json(_tp) or []) for w in (s.get('w') or []) if float(w[1]) > float(w[0])]
    except Exception: pass
extended = []


def gap_out(t, d):                                     # d=+1：訖點往後；d=-1：起點往前。回傳停頓 (起, 止) 或 None
    if not WORDS or lvl(t) < JN['cut_quiet_db']: return None
    nb = [w for w in WORDS if abs((w[0] if d > 0 else w[1]) - t) <= 0.03]
    if not nb: return None
    lim = max(w[1] for w in nb) if d > 0 else min(w[0] for w in nb)   # 相鄰詞的另一端
    i = int(round(t / ST))
    while 0 <= i < len(LV) and abs(i * ST - t) <= EXT_MAX:
        if LV[i] < JN['cut_quiet_db']:
            j, k = i, i
            while j > 0 and LV[j - 1] < JN['cut_quiet_db']: j -= 1
            while k + 1 < len(LV) and LV[k + 1] < JN['cut_quiet_db']: k += 1
            g = (j * ST, (k + 1) * ST)
            if g[1] - g[0] >= JN['cut_gap_min_s'] - 1e-9:
                far = g[1] if d > 0 else g[0]           # 停頓遠端（停頓後的起音）也要在相鄰詞範圍內＝那個詞真正的聲音在停頓另一側
                return g if (far <= lim + EXT_TOL if d > 0 else far >= lim - EXT_TOL) else None
            i = k + 1 if d > 0 else j - 1                # 太短的落差當作聲音，繼續找
        else: i += d
    return None


def snap(sa, sb):
    ga, gb = gap_near(sa), gap_near(sb)
    xa = not ga and gap_out(sa, -1); xb = not gb and gap_out(sb, 1)
    ga, gb = ga or xa, gb or xb
    o = min(ga[0] + 0.02, (ga[0] + ga[1]) / 2) if ga else sa
    i = max(gb[1] - JN['cut_in_pre_s'], (gb[0] + gb[1]) / 2) if gb else sb
    if xa: o = max(o, sa - EXT_MAX)                    # 延伸的停頓很長：剪點停在上限（仍在停頓裡）
    if xb: i = min(i, sb + EXT_MAX)
    if i - o < (sb - sa) / 2: return sa, sb
    if xa or xb: extended.append((sa, sb, o, i))
    return o, i


KTOL = common.Fraction(1, 1000)                     # 加回的向外取整容差（2026-11-11）：manual_cuts 的秒數存 3 位小數、片段邊界對齊幀（4 位），差不到 1ms 不算「沒蓋到」，否則多還原一幀、咬進前面的手動刪除
if os.path.exists(mc_p):
    try:
        _mc = common.load_json(mc_p)
        if not isinstance(_mc, list): raise ValueError
    except Exception: _stop('cutq.badManual', mc_p)
    _bad = _nosnap = 0
    for x in _mc:
        if not isinstance(x, dict): _bad += 1; continue
        act = x.get('action', 'remove')
        if act not in ('remove', 'keep'): continue
        if not (_num(x.get('src_a')) and _num(x.get('src_b'))): _bad += 1; continue      # 一筆壞掉的紀錄不能讓之後每一次剪都失敗
        na, nb = float(x['src_a']), float(x['src_b']); sa, sb = na, nb
        if not nb > na: continue                                            # 零長／反向的範圍（App 不會寫出這種；時間平移把開頭前的剪口夾到 0 會變零長）：不拿去貼齊停頓，免得憑空多剪一小段；不算壞紀錄（不然每次都警告）
        exact = x.get('exact') or str(x.get('text', '')).startswith(('時間軸片段', '入出點範圍'))   # 時間軸上的刪除（拖邊緣、Delete 片段、入出點）照原範圍；舊紀錄沒有 exact 欄位，看說明文字認
        if act == 'remove' and LV and not exact:                               # 只有逐字稿選字的剪才貼齊停頓
            sa, sb = snap(na, nb); snapped += 1; snaps.append((na, nb, sa, sb))
        elif act == 'remove' and not exact: _nosnap += 1                       # 沒有音量資料：照字的時間剪（下面警告）
        a, b = frs(sa), frs(sb)
        if act == 'keep':                                                  # 加回以幀為單位向外取整（2026-11-06 作者：剪的起點貼齊停頓後咬到前一個字 17ms，加回換成同一幀扣不掉）
            if common.frames_to_sec(a, FQ) > common.sec_q(sa) - START_Q + KTOL: a -= 1
            if common.frames_to_sec(b, FQ) < common.sec_q(sb) - START_Q - KTOL: b += 1
        a, b = max(0, a), min(TOTAL0, b)
        if b <= a: continue
        if act == 'remove': R.append([a, b]); continue
        keeps.append([a, b])
        for p, q, u, v in snaps:                       # 這筆加回蓋住某次手動剪的名義範圍 → 連貼齊多剪的部分一起還原
            if p >= na - 0.02 and q <= nb + 0.02: a, b = min(a, frs(u)), max(b, frs(v))
        R = subtract(R, a, b)
    _skipped(mc_p, _bad)
    if _nosnap: print('⚠ ' + common.msg('cutq.noSnap').replace('{n}', str(_nosnap)), flush=True)   # 選字剪本來靠音量找停頓（不咬到字）；量不到＝照字的時間剪，要說
if keeps: print('加回（保留覆寫）%d 筆' % len(keeps))
if snapped: print('選字即剪貼齊停頓 %d 筆（%s）%s' % (snapped, os.path.basename(_lvp or 'lv_main'), '，其中 %d 筆剪點延到相鄰詞裡的停頓' % len(extended) if extended else ''))
R.sort()
merged = []
for a, b in R:
    if merged and a <= merged[-1][1]: merged[-1][1] = max(merged[-1][1], b)
    else: merged.append([a, b])
R = merged
removed = sum(b - a for a, b in R)


def shift(x): return x - sum(min(b, x) - a for a, b in R if x > a)


pieces = []; cur = 0                                   # 保留的原時間軸區段
for a, b in R:
    if a > cur: pieces.append((cur, a))
    cur = max(cur, b)
if cur < TOTAL0: pieces.append((cur, TOTAL0))
segs = []                                              # [新起, 新止, 原起, clip]
for pa, pb in pieces:
    for sa, sb, c in shots:
        a, b = max(pa, sa), min(pb, sb)
        if a < b: segs.append([shift(a), shift(b), a, c])


def setcam(segs, x, y, src, why='override'):
    out = []
    for s in segs:
        if s[1] <= x or s[0] >= y: out.append(s); continue
        if s[0] < x: out.append([s[0], x, s[2], s[3]])
        a, b = max(s[0], x), min(s[1], y)
        c = dict(s[3]); c['source'] = src; c['camera'] = cams.get(src, c.get('camera')); c['reason'] = why
        out.append([a, b, s[2] + (a - s[0]), c])
        if s[1] > y: out.append([y, s[1], s[2] + (y - s[0]), s[3]])
    return out


# 3) 插話改全景
inter = []
I = A['interject']
if I.get('speaker') and AUTO_WIDE:
    me = os.path.join(PROJ, 'talk', 'transcript_%s.json' % I['speaker'])
    others = [os.path.join(PROJ, 'talk', 'transcript_%s.json' % sp['name']) for sp in common.get_path(spec, 'podcast.speakers', []) if sp['name'] != I['speaker']]
    try: M = sorted((s['s'], s['e']) for s in common.load_json(me)) if os.path.exists(me) else None; F = sorted((s['s'], s['e']) for p in others if os.path.exists(p) for s in common.load_json(p))
    except Exception as e: M = None; print('⚠ ' + common.msg('cutq.interjectSkip') + '（%s）' % e, flush=True)
    if M is not None:
        mg = []
        for a, b in M:
            if mg and a - mg[-1][1] < I['merge_gap_s']: mg[-1][1] = b
            else: mg.append([a, b])
        near = lambda x: any(abs(e - x) < I['neighbor_window_s'] or s <= x <= e for s, e in F)
        for a, b in mg:
            if b - a < I['min_s'] or b - a > I['max_s'] or not (near(a) and near(b)): continue
            oa, ob = frs(a), frs(b)
            if any(ra <= oa <= rb or ra <= ob <= rb for ra, rb in R): continue
            inter.append((shift(oa) - fr(I['pad_s']), shift(ob) + fr(I['pad_s'])))
        for x, y in inter: segs = setcam(segs, max(0, x), y, AUTO_WIDE)
    else:
        print('（插話改全景略過：找不到', me, '）')
# 2) 碎片併鏡
sl = fr(float(A['sliver_merge_s']))
for _ in range(2):
    for i in range(1, len(segs) - 1):
        p, s, n = segs[i - 1], segs[i], segs[i + 1]
        if s[1] - s[0] < sl and p[3]['source'] == n[3]['source'] and s[3]['source'] != p[3]['source']:
            c = dict(s[3]); c['source'] = p[3]['source']; c['camera'] = p[3].get('camera'); c['reason'] = 'sliver_merge'; s[3] = c
segs = [s for s in segs if s[1] > s[0]]
# 4) 手動覆寫（最終時間軸秒）：放在碎片併鏡之後（2026-11-04 作者：剪刀切兩刀、中間那塊拖去換機位，短於 sliver_merge_s 會被併回、兩側殘段也會被吃掉，整段變成同一機位）；手動指定的機位以使用者為準
# 3b) 以檔案為準（2026-12-04 作者）：上次流程寫出剪輯清單之後，有人直接改了那個檔（右欄 AI／CLI 換機位、移接點；頁面重新載入看得到）→ 之前頁面下一次編輯重算就把它蓋掉。
#     清單的 own＝流程自己寫出的鏡頭表（common.cut_own），own_ov＝當時的換機位紀錄；clips 跟 own 對不上的部分記成手動換機位（ext＝1），排在那之後才加的紀錄之前，照常由第 4 步套用。
#     seam＝[左, 右]：那一邊在外部清單裡是接點才保留。總長／刪除範圍被改＝換算不了，不帶（刪除請改 talk/manual_cuts.json）。
def adopt_external():
    if os.path.abspath(out_p) != os.path.abspath(EP['final']) or not os.path.exists(EP['final']): return
    try: old = common.load_json(EP['final'])
    except Exception: return
    own, ext, pcs = old.get('own'), common.cut_own(old.get('clips') or []), old.get('audio_pieces') or []
    if not own or own == ext: return
    if sum(r[0] for r in own) != sum(r[0] for r in ext) or sum(int(p['frames']) for p in pcs) != sum(r[0] for r in ext):
        print('（剪輯清單被外部改過，但總長跟流程版本不同，換算不了：這次重算不帶外部改動）'); return
    def iv(rows):
        out, t = [], 0
        for n, cam, src in rows: out.append((t, t + n, cams.get(src, cam) if src else cam)); t += n
        return out
    def src_s(t, end):                                 # 外部清單的時間軸幀 → 錄音機秒；end＝取前一段的尾
        p0 = 0
        for p in pcs:
            n = int(p['frames'])
            if (p0 < t <= p0 + n) if end else (p0 <= t < p0 + n): return common.json_s(common.sec_q(p['src_s']) + common.frames_to_sec(t - p0, FQ), 4)
            p0 += n
        return None
    cuts_, acc = set(), 0
    for p in pcs: acc += int(p['frames']); cuts_.add(acc)
    O, add = iv(own), []
    for a, b, k in iv(ext):
        if k not in cams.values(): continue            # 黑畫面／不認得的機位不帶
        runs = []
        for oa, ob, ok_ in O:
            lo, hi = max(a, oa), min(b, ob)
            if lo >= hi or ok_ == k: continue
            if runs and runs[-1][1] == lo and lo not in cuts_: runs[-1][1] = hi
            else: runs.append([lo, hi])
        for lo, hi in runs:
            for x in sorted(c_ for c_ in cuts_ if lo < c_ < hi) + [hi]:          # 跨過刪除接點的拆開（兩邊錄音機時間不連續）
                sa, sb = src_s(lo, False), src_s(x, True)
                if sa is not None and sb is not None and sb > sa: add.append({'src_a': sa, 'src_b': sb, 'cam': k, 'seam': [int(lo == a or lo in cuts_), int(x == b or x in cuts_)], 'ext': 1})
                lo = x
    if not add: return
    pj_ = os.path.join(PROJ, 'project.json'); P_ = common.load_json(pj_); ov_ = P_.setdefault('talk', {}).setdefault('apply', {}).setdefault(EP['ov_key'], [])
    seen = old.get('own_ov') or []
    at = next((i for i, o in enumerate(ov_) if o not in seen), len(ov_))          # 外部改動發生在上次流程存檔之後、這次新加的紀錄之前
    ov_[at:at] = add; common.save_json(pj_, P_, ensure_ascii=False, indent=1); A['overrides'] = ov_
    print('剪輯清單被外部改過：帶入 %d 段換機位（以檔案為準）' % len(add))


adopt_external()
OVCUT = set()                                         # 手動換機位的邊界（時間軸幀）：接點保留，兩側同機位也不併（2026-12-04 作者：換完跟前後同機位就併成一段，下一次按數字換到整個合併段，連按幾次接點全被吃掉）。只有帶 seam 的紀錄（cam_override.py 12/04 起寫的）才保留；之前的紀錄照舊併段＝舊專案重套不會多出接點
for o in A.get('overrides') or []:                    # 錄音機秒錨定（2026-11-10 #3）：換回時間軸，前面再剪／加回會跟著移；舊格式是時間軸秒
    if isinstance(o, dict): x, y, key = shift(min(TOTAL0, max(0, frs(o['src_a'])))), shift(min(TOTAL0, max(0, frs(o['src_b'])))), o['cam']
    else: x, y, key = fr(float(o[0])), fr(float(o[1])), o[2]
    if y <= x: continue                                 # 整段被剪掉了
    src = next((s for s, k in cams.items() if k == key), None)
    if src is None:                                     # who104：機位 key 已不存在（這人併進雙人鏡、改名、拿掉特寫）→ 用這位講話者現在的攝影機；沒有就略過，不可把名字當檔名
        sp_ = next((q for q in common.get_path(spec, 'podcast.speakers', []) or [] if q.get('name') == key and q.get('camera')), None)
        if not sp_: print('（手動換機位略過：「%s」現在沒有攝影機）' % key); continue
        src = sp_['camera']
    segs = setcam(segs, x, y, src)
    if isinstance(o, dict) and o.get('seam'): sm_ = o['seam'] if isinstance(o['seam'], list) else [1, 1]; OVCUT |= ({x} if sm_[0] else set()) | ({y} if sm_[1] else set())
#    覆寫邊界沒對齊鏡頭邊界留下的碎片（≤ 0.25 秒、緊貼覆寫段、本身不是覆寫）→ 併入那段覆寫（2026-11-05 作者：覆寫 244.536 對上鏡頭起點 244.452，差 2 格 → 每次重算都留 2 格小安、整理不掉）
OV_SLIVER = fr(0.25)
for i, s in enumerate(segs):
    if s[1] - s[0] > OV_SLIVER or s[3].get('reason') == 'override': continue
    nb = next((q for q in (segs[i - 1] if i else None, segs[i + 1] if i + 1 < len(segs) else None) if q and q[3].get('reason') == 'override' and (q[1] == s[0] or q[0] == s[1])), None)
    if nb and nb[3]['source'] != s[3]['source']:
        c = dict(s[3]); c['source'] = nb[3]['source']; c['camera'] = nb[3].get('camera'); c['reason'] = 'sliver_merge'; s[3] = c
        if (s[0] if nb[1] == s[0] else s[1]) in OVCUT: OVCUT.discard(s[0] if nb[1] == s[0] else s[1]); OVCUT.add(s[1] if nb[1] == s[0] else s[0])   # 碎片併進覆寫段：保留的接點移到碎片外側
# 相鄰同機位且來源連續 → 合併（手動換機位的邊界除外）
out_segs = []
for s in segs:
    if out_segs and out_segs[-1][3]['source'] == s[3]['source'] and out_segs[-1][1] == s[0] and out_segs[-1][2] + (out_segs[-1][1] - out_segs[-1][0]) == s[2] and s[0] not in OVCUT:
        out_segs[-1][1] = s[1]
    else: out_segs.append(list(s))
segs = out_segs
# 第 6 步用：這台機位（主檔 m，含同一台的續錄檔）在時間軸 [x, y) 是不是整段都有畫面。只拿來挑接點要換到哪一台（差不到半格不計較）；
# 片段實際的頭尾由第 8 步用精確的格數處理。-77：以前不看，換到還沒開機／停錄空檔／已經錄到檔尾的那台＝那幾秒變成黑畫面。
PC_ = common.get_path(spec, 'podcast', {})
_pl = {}


def _pic_len(f):
    if f not in _pl:
        _pl[f] = common.media_dur(os.path.join(common.media_dir(spec), f))
        if _pl[f] is None: _pl[f] = 1e9                                             # 找不到檔長＝開機後都算有畫面（同第 8 步）
    return _pl[f]


def cam_covers(m, x, y):
    off = float(w.get('offset_s') or 0) if w and m == w['camera'] else common.cam_sync(PC_, m)[0]
    cv = []; tol = 0.5 / FPS
    for st, en, f, _ in common.cam_cover(PC_, m, off, _pic_len):
        if not ok_cam(f): continue
        if cv and cv[-1][1] == st: cv[-1] = (cv[-1][0], en)                              # 自動分檔的接點：同一台一直有畫面（77-g2）
        else: cv.append((st, en))
    for a, b, oa, _c in segs:
        lo, hi = max(a, x), min(b, y)
        if lo >= hi: continue
        ra, rb = float(START_Q + common.frames_to_sec(oa + lo - a, FQ)), float(START_Q + common.frames_to_sec(oa + hi - a, FQ))
        if not any(st <= ra + tol and rb - tol <= en for st, en in cv): return False
    return True


# 6) 刪除接點必須換機位（2026-11-02 作者）：同一機位跨過刪除點，人物肢體會跳格；接點後那一側改成別的機位，至少維持 hold_s 秒
#    規則：接點前是全景 → 接點後切到「接點後在講的人」的特寫（沒特寫就改接點前那側切到「接點前在講的人」的特寫）；接點前是特寫 → 接點後切全景。
#    兩邊都沒得換（只有一台機位）時不動，但留一個 jump_cut 標記給人看。
jump_hidden, jump_open = [], []
JC = A['jump_cut']
if JC.get('enabled', True) and R:
    hold = fr(float(JC.get('hold_s', 4.0)))
    closeup = {sp['name']: sp['camera'] for sp in common.get_path(spec, 'podcast.speakers', []) if sp.get('camera') and ok_cam(sp['camera'])}

    JUNC = sorted(shift(ra) for ra, rb in R)

    def span(i, side):
        """接點那一側要改機位的範圍：長度 hold 影格，可跨越多個鏡頭（但不越過下一個接點）；尾端剩不到 hold/2 就一併改掉，避免留下一閃而過的短鏡頭"""
        j = segs[i][0] if side == 'after' else segs[i][1]
        if side == 'after':
            nxt = next((k for k in JUNC if k > j), shift(TOTAL0)); y = min(j + hold, nxt)
            end = next((s_[1] for s_ in segs if s_[0] < y <= s_[1]), y)
            if end - y < hold // 2 and end <= nxt: y = end
            x = j
        else:
            prv = next((k for k in reversed(JUNC) if k < j), 0); x = max(j - hold, prv)
            beg = next((s_[0] for s_ in segs if s_[0] <= x < s_[1]), x)
            if x - beg < hold // 2 and beg >= prv: x = beg
            y = j
        return (x, y)

    def recam(i, side, src, why):
        x, y = span(i, side); segs[:] = setcam(segs, x, y, src, why)
        return (x, y)

    same = lambda p, q: p == q or bool(p and q) and common.more_main(PC_, p) == common.more_main(PC_, q)   # 續錄檔跟主檔是同一台（-77）

    for ra, rb in R:
        j = shift(ra)
        if j <= 0 or j >= shift(TOTAL0): continue
        bi = next((i for i, s_ in enumerate(segs) if s_[1] == j), None); ai = next((i for i, s_ in enumerate(segs) if s_[0] == j), None)
        if bi is None or ai is None: continue
        if 'override' in (segs[bi][3].get('reason'), segs[ai][3].get('reason')): continue   # 接點任一側是手動換機位 → 以使用者為準，不併殘段、不改機位（2026-11-06：多選拖到全景，第一段剛好在刪除接點後、前一段也是全景 → 被改回特寫 4 秒整段吃掉）
        # 接點兩側被刪除截短的殘段（短於碎片門檻）先併入外側鄰鏡，不然會留下一閃而過的鏡頭
        if segs[bi][1] - segs[bi][0] < sl and bi > 0:
            segs[:] = setcam(segs, segs[bi][0], segs[bi][1], segs[bi - 1][3]['source'], 'sliver_merge'); bi = next(i for i, s_ in enumerate(segs) if s_[1] == j)
        if segs[ai][1] - segs[ai][0] < sl and ai + 1 < len(segs):
            segs[:] = setcam(segs, segs[ai][0], segs[ai][1], segs[ai + 1][3]['source'], 'sliver_merge'); ai = next(i for i, s_ in enumerate(segs) if s_[0] == j)
        if segs[bi][3]['source'] == segs[ai][3]['source'] is None or not same(segs[bi][3]['source'], segs[ai][3]['source']): continue   # 本來就不同機位，不是跳格
        src = common.more_main(PC_, segs[ai][3]['source'])
        if src != AUTO_WIDE and AUTO_WIDE:                                                              # 特寫 → 接點後切全景；全景那段沒畫面＝別的特寫
            opts = [(ai, 'after', AUTO_WIDE)] + [(ai, 'after', c_) for c_ in closeup.values()]
        else:                                                                                           # 全景 → 接點後在講的人的特寫 → 接點前在講的人的特寫（改接點前那側）→ 任一特寫（兩邊都沒人在講，例如靜音段）
            opts = [(ai, 'after', closeup.get(segs[ai][3].get('speaker') or '')), (bi, 'before', closeup.get(segs[bi][3].get('speaker') or ''))] + [(ai, 'after', c_) for c_ in closeup.values()]
        opts += [(ai, 'after', c_) for c_ in FREE_CAMS]                                                 # 都不行才用沒指定給人的相機（-77 g1）
        pick = next((o_ for o_ in opts if o_[2] and o_[2] != src and cam_covers(o_[2], *span(o_[0], o_[1]))), None)   # -77：要換過去的那台在那段整段有畫面才換
        if pick: jump_hidden.append(recam(pick[0], pick[1], pick[2], 'jump_cut_hide'))
        else: jump_open.append(j)
    out_segs = []                                                                                       # 換機位後再合併一次相鄰同機位且來源連續的段
    for s_ in segs:
        if out_segs and out_segs[-1][3]['source'] == s_[3]['source'] and out_segs[-1][1] == s_[0] and out_segs[-1][2] + (out_segs[-1][1] - out_segs[-1][0]) == s_[2] and s_[0] not in OVCUT:
            out_segs[-1][1] = s_[1]
        else: out_segs.append(list(s_))
    segs = out_segs
_JO = {}
def joins_of(f):
    """檔 f 的自動分檔接點 (開頭, 結尾)（錄音機秒；不是接點＝None），見 common.split_joins（77-g2）"""
    if not MORE or not f: return None, None
    m = common.more_main(PC_, f)
    if m not in _JO: _JO[m] = common.split_joins(PC_, m, _pic_len)
    return _JO[m].get(f, (None, None))


# 6b) 續錄段（who104 #8）：落在續錄檔時間裡的部分改用續錄檔（換機位／插話改全景／接點換機位寫的都是主檔）
if MORE:
    _dl = {}
    def _mdur(f):
        if f not in _dl:
            _dl[f] = common.media_dur(os.path.join(common.media_dir(spec), f))
        return _dl[f]
    _ms = []
    for a, b, oa, c in segs:
        src0 = common.more_main(common.get_path(spec, 'podcast', {}), c.get('source')) if c.get('source') else None
        if not src0 or src0 not in MORE: _ms.append([a, b, oa, c]); continue
        ra = float(START_Q + common.frames_to_sec(oa, FQ)); rb = float(START_Q + common.frames_to_sec(oa + b - a, FQ)); done = 0; ps = common.seg_pieces(common.get_path(spec, 'podcast', {}), src0, ra, rb, _mdur)
        for k_, (x, y, f) in enumerate(ps):
            to_more = k_ + 1 < len(ps) and ps[k_ + 1][2] != src0 and joins_of(ps[k_ + 1][2])[0] is None   # ivp1：停錄後重開，接進續錄段的邊界取「續錄段開始後的第一格」，四捨五入早半格＝多一格黑畫面；自動分檔的接點＝跟匯出端一樣取最近的一格（77-g2）
            m_ = (b - a) - done if k_ == len(ps) - 1 else min(b - a, int(-(-((y - ra) * float(FQ) - 1e-6) // 1)) if to_more else common.join_frame(y, ra, FQ)) - done
            if m_ > 0: _ms.append([a + done, a + done + m_, oa + done, dict(c, source=f)]); done += m_
    segs = _ms
# 7) 機位還沒開機的部分改黑畫面（2026-11-07 作者）：speaker_switch 已處理自動切的部分；這裡擋住換機位／插話改全景／接點換機位換到還沒開機的機位
BLANK = {'source': None, 'camera': 'blank', 'speaker': None, 'reason': 'camera_not_started'}


def cam_ppm_of(src): return common.cam_sync(common.get_path(spec, 'podcast', {}), src)[1]     # 時鐘漂移率（2026-11-11；0＝跟以前一樣）
def cam_off_of(src):
    if src and common.more_main(common.get_path(spec, 'podcast', {}), src) != src: return common.cam_sync(common.get_path(spec, 'podcast', {}), src)[0]   # who104 #8：續錄段用自己的偏移
    return next((float(sp.get('camera_offset_s') or 0) for sp in common.get_path(spec, 'podcast.speakers', []) if sp.get('camera') == src), float((w or {}).get('offset_s') or 0) if w and src == w['camera'] else common.cam_sync(common.get_path(spec, 'podcast', {}), src)[0])


# （-77：「還沒開機」跟下面第 8 步的「檔尾」併成一個迴圈處理，見 cam_fill）
# 8) 機位檔尾（W8／盤點 3.7，bugs 2026-11-03 S2_media_in_range）：換機位／插話改全景／接點換機位會把片段換到檔比較短的機位，片段結束點超出該機位檔長
#    → 超出的格數改用別台還有畫面的機位（全景優先）；都沒有就黑畫面（camera_ended）。時間軸長度與聲音不變。
_lens = {}
_dc_p = os.path.join(PROJ, 'cache_durations.json')
try: _dc = common.load_json(_dc_p) if os.path.exists(_dc_p) else {}
except Exception: _dc = {}                             # 檔長快取讀不到＝當成沒有（現場再量）
if not isinstance(_dc, dict): _dc = {}


def cam_len_s(src):
    if src not in _lens:
        p = os.path.join(common.media_dir(spec), src)
        L = _dc.get(p)
        if L is None and os.path.exists(p):
            L = common.media_dur(p)
        _lens[src] = L
    return _lens[src]


def vid_n(src): return common.video_frames(os.path.join(common.media_dir(spec), src), FQ, common.load_tools().get('ffprobe', 'ffprobe')) or 1


def cam_room(src, oa, n):
    '''錄音機幀 oa 起 n 格裡，這台機位從頭算有幾格在檔內（找不到檔長＝全部算在內）'''
    L = cam_len_s(src)
    if L is None: return n
    t_ = joins_of(src)[1]; end_ = common.join_frame(t_, START_Q, FQ) - oa if t_ is not None else 0    # 後面緊接著同一台的下一個檔：這個檔用到接點那一格為止（不滿一格也算，不然那一格變成黑畫面或別台）
    o_, p_ = cam_off_of(src), cam_ppm_of(src)
    off = max(common.sec_q(common.off_at(o_, p_, START_Q + common.frames_to_sec(k, FQ))) for k in (oa, oa + n))   # 有漂移時取頭尾較大的偏移（片段用中點偏移，不會更大）
    beg_q = START_Q + common.frames_to_sec(oa, FQ) + off
    if beg_q < 0: return n                                                            # 還沒開機是上一步的事，這裡只管檔尾
    k = max(0, min(n, int((common.sec_q(L) - beg_q) * FQ)))
    while k and common.json_s(beg_q, 4) + float(common.frames_to_sec(k, FQ)) > L: k -= 1   # in_s 存 4 位小數：用存檔後的值再驗一次（＝交付前驗證的算法）
    return max(k, min(n, end_)) if 0 < end_ - k <= common.SPLIT_HOLD else k


def cam_has(f, oa, n):
    '''錄音機幀 oa 起 n 格裡，檔案 f 有畫面的是第 k0 格到第 k1 格（不含 k1）：k0 之前＝還沒開機，k1 之後＝已經錄到檔尾。'''
    off = common.sec_q(common.off_at(cam_off_of(f), cam_ppm_of(f), START_Q + common.frames_to_sec(oa, FQ)))
    k0 = max(0, min(n, int(-(((START_Q + off) * FQ + oa) // 1))))                    # 第一格「錄音機時間＋偏移 ≥ 0」的
    o_, p_ = cam_off_of(f), cam_ppm_of(f)
    while k0 < n and START_Q + common.frames_to_sec(oa + k0, FQ) + max(common.sec_q(common.off_at(o_, p_, START_Q + common.frames_to_sec(k, FQ))) for k in (oa + k0, oa + n)) < 0: k0 += 1   # 有漂移時 cam_room 取頭尾較大的偏移：用同一個算法再確認（不然它當成「還沒開機」整段放行）
    k1 = k0 + cam_room(f, oa + k0, n - k0); h_ = joins_of(f)[0]
    if h_ is not None and 0 < k0 - (common.join_frame(h_, START_Q, FQ) - oa) <= common.SPLIT_HOLD: k0 = max(0, common.join_frame(h_, START_Q, FQ) - oa); k1 = max(k0, k1)    # 前面緊接著同一台的上一個檔：從接點那一格就用這個檔
    return k0, k1


_ORD = ([WIDE_SRC] if WIDE_SRC else []) + [g['source'] for g in common.cam_groups(PC_) if g['source'] != WIDE_SRC]
_CAND = [f for m in _ORD for f in [m] + [q['file'] for q in MORE.get(m, []) if q.get('offset_s') is not None] if ok_cam(f)]   # 替補的順序：全景優先，再照機位順序；每台含它的續錄檔（位置還沒量到的不算）；對齊沒把握的不用


def cam_fill(x, y, ox, c, why):
    '''時間軸 [x, y)（錄音機幀 ox 起）原本的機位沒畫面 → 改用那段有畫面的別台：先挑能接最久的（少切幾刀），一樣久＝全景 → 其他機位；都沒有＝黑畫面。'''
    n = y - x; iv = []
    for pr, f in enumerate(_CAND):
        if f == c.get('source'): continue                                          # 原本那個檔就是沒畫面才來這裡（差在 in_s 取小數的那 1 格也不給它，免得併回去又超出檔尾）
        k0, k1 = cam_has(f, ox, n)
        if k1 > k0: iv.append((k0, k1, pr, f))
    out, k = [], 0
    while k < n:
        hit = max((v for v in iv if v[0] <= k < v[1]), key=lambda v: (v[1], -v[2]), default=None)
        e = hit[1] if hit else min([v[0] for v in iv if v[0] > k] + [n])
        out.append([x + k, x + e, ox + k, dict(c, source=hit[3], camera=cams.get(hit[3], c.get('camera')), reason=why) if hit else dict(BLANK, reason=why)])
        k = e
    return out


# 7) 8) 機位在那一段沒畫面（還沒開機／停錄空檔／超出檔尾／對齊沒把握）→ 改用那段有畫面的別台（全景優先，含各台的續錄檔）；沒有任何一台有畫面才黑畫面。
#    2026-11-07 作者：沒有任何攝影機畫面＝黑畫面、聲音照常；W8：片段超出機位檔長改用別台。-77：以前「還沒開機」一律黑畫面、替補只看各台的主檔——
#    幾台各自中途重開的素材，會在別台明明有畫面時排成黑畫面。清單裡原有的黑畫面也再看一次。時間軸長度與聲音不變。
_pm = []                                                               # 同一個檔、畫面連續的相鄰段先併回去再看（6b 切出來的小段單獨算，in_s 取 4 位小數後會被當成超出檔尾 1 格）
for s_ in segs:
    if _pm and s_[3].get('source') and _pm[-1][3].get('source') == s_[3]['source'] and _pm[-1][1] == s_[0] and _pm[-1][2] + (_pm[-1][1] - _pm[-1][0]) == s_[2] and s_[0] not in OVCUT: _pm[-1][1] = s_[1]
    else: _pm.append(list(s_))
parts = []                                                             # [a, b, 原起, clip, 原因]；原因 None＝這段有畫面，照用
for a, b, oa, c in _pm:
    if not c.get('source'): parts.append([a, b, oa, c, (c.get('reason') if c.get('camera') == 'blank' else None) or 'camera_not_started']); continue
    if not ok_cam(c['source']) and c.get('reason') != 'override': parts.append([a, b, oa, c, 'sync_unsure']); continue   # 續錄切段帶進來的沒把握檔（手動指定的照做）
    k0, k1 = cam_has(c['source'], oa, b - a)
    if k0: parts.append([a, a + k0, oa, c, 'camera_not_started'])
    if k1 > k0: parts.append([a + k0, a + k1, oa + k0, c, None])
    if a + k1 < b: parts.append([a + k1, b, oa + k1, c, 'camera_ended'])
_cl, ended = [], 0
for a, b, oa, c, why in parts:
    if why is None: _cl.append([a, b, oa, c]); continue
    _cl += cam_fill(a, b, oa, c, why)
    if why == 'camera_ended' and c.get('source'): ended += b - a
if ended: print('機位檔尾：%d 格超出機位檔長，改用別台或黑畫面' % ended)
segs = []
for s_ in _cl:
    if segs and segs[-1][3]['source'] == s_[3]['source'] and segs[-1][1] == s_[0] and segs[-1][2] + (segs[-1][1] - segs[-1][0]) == s_[2] and s_[0] not in OVCUT \
       and (not s_[3].get('source') or cam_room(s_[3]['source'], segs[-1][2], s_[1] - segs[-1][0]) == s_[1] - segs[-1][0]): segs[-1][1] = s_[1]   # 併起來還在檔內才併（各自在檔內，併成一段後 in_s 取小數可能差一點點超出）
    else: segs.append(list(s_))
_long, _nl = [], 0                                                     # 時鐘漂移（2026-11-11）：同一段太長（漂移在段內超過半格）就切成幾段，每段用自己中點的偏移
for a, b, oa, c in segs:
    ppm = cam_ppm_of(c['source']) if c.get('source') else 0.0
    n_ = int(-(-(b - a) // max(1, int(common.drift_chunk_s(ppm, FPS) * FPS)))) if ppm else 1
    _nl += n_ > 1
    for i in range(n_): x, y = a + (b - a) * i // n_, a + (b - a) * (i + 1) // n_; _long.append([x, y, oa + x - a, c])
if _nl: print('時鐘漂移：%d 個長片段切開（片段 %d→%d），每段內漂移不超過半格' % (_nl, len(segs), len(_long)))
segs = _long
# 輸出清單
clips = []
for k, (a, b, oa, c) in enumerate(segs, 1):
    src_q = START_Q + common.frames_to_sec(oa, FQ)
    if not c.get('source'):                                                # 黑畫面：沒有來源檔
        clips.append({'id': k, 'source': None, 'in_s': 0.0, 'src_s': common.json_s(src_q, 4), 'frames': b - a, 'speaker': None, 'camera': 'blank', 'reason': c.get('reason') or 'camera_not_started'}); continue
    cam_off = cam_off_of(c['source']) if common.more_main(common.get_path(spec, 'podcast', {}), c['source']) != c['source'] else next((float(sp.get('camera_offset_s') or 0) for sp in common.get_path(spec, 'podcast.speakers', []) if sp.get('camera') == c['source']), float((w or {}).get('offset_s') or 0) if w and c['source'] == w['camera'] else common.cam_sync(common.get_path(spec, 'podcast', {}), c['source'])[0])
    cam_off = common.clip_off(cam_off, cam_ppm_of(c['source']), src_q, b - a, FQ)
    in_q = src_q + common.sec_q(cam_off); j_ = joins_of(c['source'])
    if j_[0] is not None: in_q = max(common.Fraction(0), in_q)                                        # 分檔接點：第一格離檔頭不到半格，就是檔案的第 0 格
    if j_[1] is not None and cam_len_s(c['source']): in_q = min(in_q, max(common.Fraction(0), common.frames_to_sec(vid_n(c['source']) - 1, FQ)))      # 整段都落在兩個檔之間的縫裡：用前一個檔的最後一格
    clips.append({'id': k, 'source': c['source'], 'in_s': common.json_s(in_q, 4), 'src_s': common.json_s(src_q, 4), 'frames': b - a, 'speaker': c.get('speaker'), 'camera': c.get('camera'), 'reason': c.get('reason')})
audio = [{'src_s': sec_out(pa, 4), 'frames': shift(pb) - shift(pa)} for pa, pb in pieces]
markers = [{'t_s': common.frames_to_float(j, FQ, 3), 'kind': 'jump_cut', 'note': '刪除接點前後同一機位、沒有別的機位可換，會跳格，請人工處理'} for j in jump_open]
for m in cut.get('markers', []):
    o = fr(float(m['t_s']))
    if m.get('kind') == 'sync_unsure': n_ = max(0, min(shift(o), shift(TOTAL0) - 1))   # 整支檔的提醒：開頭被剪掉也留著（移到接點）
    elif any(a <= o <= b for a, b in R) or shift(o) >= shift(TOTAL0): continue
    else: n_ = shift(o)
    mm = dict(m); mm['t_s'] = common.frames_to_float(n_, FQ, 3); markers.append(mm)
res = {'version': cut.get('version', 1), 'label': (cut.get('label') or '') + ' +cuts', 'start_s': START, 'clips': clips, 'markers': markers,
       'audio_pieces': audio, 'cuts_applied': [[sec_out(a, 3), sec_out(b, 3)] for a, b in R], 'keeps_applied': [[sec_out(a, 3), sec_out(b, 3)] for a, b in keeps],
       'interject_wide': [[common.frames_to_float(x, FQ, 2), common.frames_to_float(y, FQ, 2)] for x, y in inter], 'jump_cut_hidden': [[common.frames_to_float(x, FQ, 2), common.frames_to_float(y, FQ, 2)] for x, y in jump_hidden],
       'jump_cut_open': [common.frames_to_float(j, FQ, 2) for j in jump_open], 'source_cutlist': os.path.relpath(cut_p, PROJ),
       'snaps': [[round(p, 3), round(q, 3), round(u, 3), round(v, 3)] for p, q, u, v in snaps],   # 選字剪：名義範圍→貼齊後範圍（剪輯習慣比對「自動剪點」用）
       'own': common.cut_own(clips), 'own_ov': list(A.get('overrides') or [])}                    # 流程自己寫出的鏡頭表與當時的換機位紀錄（見 3b 以檔案為準）
tot = sum(c['frames'] for c in clips)
if tot != TOTAL0 - removed:                            # 先檢查再存：算錯的清單不寫出去（以前存完才檢查，錯的檔已經蓋掉好的）
    sys.stdout.flush(); print(common.msg('cutq.badTotal').replace('{a}', str(tot)).replace('{b}', str(TOTAL0 - removed)), file=sys.stderr, flush=True); sys.exit(1)
os.makedirs(os.path.dirname(out_p), exist_ok=True)
common.save_json(out_p, res, ensure_ascii=False, indent=1)
hist_p = EP['hist']   # 重新產生 cutlist_final 後：時間軸手動剪輯（timeline_edit.py）依接點的錄音機時間重套（片段 id 會變，不能照 id 套）
if os.path.abspath(out_p) == os.path.abspath(EP['final']) and os.path.exists(hist_p):
    import subprocess
    r_ = subprocess.run([sys.executable, '-I', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'timeline_edit.py'), '--project', PROJ, '--replay'], capture_output=True, text=True, encoding='utf-8', errors='replace')
    try:
        j_ = json.loads((r_.stdout or '').strip().splitlines()[-1]); print('時間軸手動剪輯：重套 %d 筆%s' % (j_['replayed'], '，略過 %d 筆（接點已不在）' % j_['skipped'] if j_['skipped'] else ''))
        if j_.get('hist_lost'): print('⚠ ' + common.msg('cutq.histLost').replace('{b}', str(j_['hist_lost'])), flush=True)
    except Exception: print('⚠ ' + common.msg('cutq.replayFail') + '（%s）' % ' '.join((r_.stderr or r_.stdout or '').split())[-200:], flush=True)   # 拖過的接點／剪刀沒有套回去：要說（以前只印一行、步驟照樣顯示完成）
if not tot: print('⚠ ' + common.msg('cutq.allCut' if TOTAL0 else 'cutq.emptyBase'), flush=True)   # 剪完是空的：照做（整段都剪掉可能是故意的），但要說（以前 0 個片段、沒有任何訊息）
wide_s = sum(c['frames'] for c in clips if c['source'] == WIDE_SRC) / FPS
print('已輸出', out_p, '| 刪 %d 段共 %.2f 秒 | 長度 %.1f→%.1f 秒 | 片段 %d→%d | 全景 %.0f 秒 | 插話改全景 %d | 接點換機位 %d（無法換 %d） | 標記 %d→%d | 音訊段 %d' % (
    len(R), removed / FPS, TOTAL0 / FPS, tot / FPS, len(cut['clips']), len(clips), wide_s, len(inter), len(jump_hidden), len(jump_open), len(cut.get('markers', [])), len(markers), len(audio)))
