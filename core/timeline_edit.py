"""預覽頁時間軸的手動剪輯（2026-11-03）：拖接點＝滾動剪輯（roll）——接點兩側的鏡頭一邊變長一邊變短，總長與聲音不動，精確到幀。
python -I core\\timeline_edit.py --project <專案> --roll --clip <id> --delta <幀數>   （delta>0：這段變長、下一段變短）
python -I core\\timeline_edit.py --project <專案> --undo
python -I core\\timeline_edit.py --project <專案> --list
直接改 speaker_switch/cutlist_final.json（第一次改先備份 cutlist_final.before_edit.json），歷史記在 speaker_switch/timeline_edits.json。
限制：接點落在刪除接點（audio_pieces 的接縫）上不能拉（會讓畫面跟聲音對不上）；每段至少 1 幀；不能拉超過來源檔長度。
重跑「套用剪輯」會重新產生 cutlist_final（片段 id 會變），之後自動 --replay：每筆 roll 記著接點的錄音機時間（src）與兩側機位，
在新清單找同一個接點重套；找不到（例如那裡換了機位）就略過並列出（2026-11-03 作者：保留手動剪輯）。
python -I core/timeline_edit.py --project <專案> --replay
剪刀（2026-11-03 作者）：--split --clip <id> --at <這段第幾幀>　把一段切成兩段（同機位、畫面聲音都不動），之後可以各自刪掉或換機位；
--undo 會把它接回去；重產清單後依切點的錄音機時間與機位重切。
恢復接點（2026-11-04 作者，預覽頁時間軸右鍵／Shift+Z）：--undo-clip <id>　這段與下一段之間拖過的 roll 全部反向套用（淨幀數一次拉回）並從歷史移除，
其他接點的歷史不動；輸出 removed（被拿掉的那幾筆，頁面 Ctrl+Z 時照原樣重拉）。拖完之後這段又被剪刀切開過就拒絕（接點已經不是同一個）。"""
import json, os, shutil, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
PROJ, args = common.parse_project()
def opt(name, default=None): return args[args.index(name) + 1] if name in args else default
def out(o, code=0): print(json.dumps(o, ensure_ascii=False)); sys.exit(code)
spec = common.load_spec(PROJ); FPS = common.fps(spec); FQ = common.fps_q(spec)
_fg = common.fps_guard(PROJ, spec)                                    # exportsync：已剪過的專案被改了輸出 fps＝舊格數會被讀錯，不動剪輯資料
if _fg: out({'ok': False, 'error': _fg}, 1)
Q, F2S = common.sec_q, (lambda n: common.frames_to_sec(n, FQ)); HALF = F2S(1) / 2   # 精確時間（2026-11-06）：秒先轉分數再加減比較，寫回 JSON 才 round 成 4 位
EP = common.edit_paths(PROJ)                                          # 還沒跑流程：改 talk/cutlist_manual.json（原始剪輯清單），歷史 talk/timeline_edits_manual.json
CL = EP['final']; HIST = EP['hist']
if not os.path.exists(CL): out({'ok': False, 'error': common.msg('ex.188')}, 1)
cl = common.load_json(CL); clips = cl['clips']
OWN_OK = cl.get('own') in (None, common.cut_own(clips))               # False＝清單被外部改過、還沒帶進流程：存檔時不更新 own，留給 apply_cuts 帶（以檔案為準，2026-12-04）
hist = []; HIST_BAD = False
if os.path.exists(HIST):                                              # -77 再檢查：讀不到的時候以前當成「沒有歷史」，接著把空清單存回去＝拖過的接點、剪刀全部不見，而且回報成功
    for _i in range(4):
        try:
            with open(HIST, encoding='utf-8') as _f: hist = json.load(_f)
            if not isinstance(hist, list): raise ValueError
            break
        except FileNotFoundError: hist = []; break                   # 剛好被拿走：就是沒有
        except OSError:                                               # 別的程序正在換這個檔（Windows 會擋讀取）：等一下再讀；一直讀不到＝不動它、這次不做
            if _i == 3: out({'ok': False, 'error': common.msg('cutq.histBusy')}, 1)
            time.sleep(0.1 * (_i + 1))
        except ValueError: HIST_BAD = True; hist = []; break         # 內容壞了：先當成空的；要存檔之前才把壞的另存（下面 hist_lost），只是列出來（--list）不動它


def hist_lost():
    """紀錄檔壞了、這次又要存新的：壞的那份另存成 .bad（不刪，救得回來）。回另存的相對路徑；沒壞回 ''。"""
    if not HIST_BAD: return ''
    try: os.replace(HIST, HIST + '.bad')
    except OSError: pass
    return os.path.relpath(HIST + '.bad', PROJ).replace('\\', '/')
try: DUR = {os.path.basename(k).lower(): v for k, v in common.load_json(os.path.join(PROJ, 'cache_durations.json')).items()}
except Exception: DUR = {}
seams = set()
acc = 0
for p in cl.get('audio_pieces') or []:
    acc += int(p['frames']); seams.add(acc)


def src_dur(src):
    """來源檔長度（秒）：cache_durations.json 有就用；沒有（一般專案都沒有，只有驗證工具會寫）就量一次。
    不量＝接點可以拖過機位檔尾：那一段在剪輯軟體裡是空的，輸出 MP4 做到最後才報影格數不符（-77）。"""
    k = os.path.basename(src or '').lower()
    if k and k not in DUR:
        try:
            r = subprocess.run([common.load_tools().get('ffprobe', 'ffprobe'), '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', common.source_path(spec, {'source': src})],
                               capture_output=True, text=True, encoding='utf-8', errors='replace', **({'creationflags': 0x08000000} if os.name == 'nt' else {}))
            DUR[k] = float(r.stdout.strip().split('\n')[0].split(',')[0])
        except Exception: DUR[k] = None
    return DUR.get(k)


def starts():
    s = []; t = 0
    for c in clips: s.append(t); t += int(c['frames'])
    return s


def roll(cid, delta, record=True):
    idx = next((i for i, c in enumerate(clips) if c['id'] == cid), None)
    if idx is None: return {'ok': False, 'error': common.msg('ex.189') % cid}
    if idx + 1 >= len(clips): return {'ok': False, 'error': common.msg('ex.190')}
    a, b = clips[idx], clips[idx + 1]; st = starts(); boundary = st[idx] + int(a['frames']); anchor = round(float(b['src_s']), 4); cams = [a.get('camera'), b.get('camera')]
    if boundary in seams: return {'ok': False, 'error': common.msg('ex.191')}
    delta = int(delta)
    if delta == 0: return {'ok': True, 'noop': True}
    if int(a['frames']) + delta < 1 or int(b['frames']) - delta < 1: return {'ok': False, 'error': common.msg('ex.192')}
    new_b_in = Q(b['in_s']) + F2S(delta)
    if new_b_in < 0 and b.get('source'): return {'ok': False, 'error': common.msg('ex.193')}
    if not b.get('source'): new_b_in = Q(0)                                # 黑畫面（2026-11-07）：沒有來源檔，in_s 固定 0
    d_a = src_dur(a.get('source')) if delta > 0 else None
    if d_a and Q(a['in_s']) + F2S(int(a['frames']) + delta) > Q(d_a) + common.Fraction(1, 10 ** 6): return {'ok': False, 'error': common.msg('ex.194')}
    a['frames'] = int(a['frames']) + delta
    b['frames'] = int(b['frames']) - delta; b['in_s'] = common.json_s(new_b_in, 4); b['src_s'] = common.json_s(Q(b['src_s']) + F2S(delta), 4)
    if record: hist.append({'op': 'roll', 'clip': cid, 'delta': delta, 'src': anchor, 'cams': cams, 'at': time.strftime('%Y-%m-%d %H:%M:%S')})   # src＝接點（改之前）的錄音機時間：重產清單後靠它找回同一個接點
    return {'ok': True, 'clip': cid, 'delta': delta, 'frames': [a['frames'], b['frames']]}


def split(cid, at, record=True):
    idx = next((i for i, c in enumerate(clips) if c['id'] == cid), None)
    if idx is None: return {'ok': False, 'error': common.msg('ex.189') % cid}
    a = clips[idx]; at = int(at); n = int(a['frames'])
    if at < 1 or at > n - 1: return {'ok': False, 'error': common.msg('ex.195')}
    b = dict(a); b['id'] = max(int(c['id']) for c in clips) + 1
    b['frames'] = n - at; b['in_s'] = common.json_s(Q(a['in_s']) + F2S(at), 4); b['src_s'] = common.json_s(Q(a['src_s']) + F2S(at), 4)
    a['frames'] = at
    clips.insert(idx + 1, b)
    if record: hist.append({'op': 'split', 'clip': cid, 'new': b['id'], 'at': at, 'src': b['src_s'], 'cam': a.get('camera'), 'at_time': time.strftime('%Y-%m-%d %H:%M:%S')})
    return {'ok': True, 'clip': cid, 'new': b['id'], 'frames': [a['frames'], b['frames']]}


def unsplit(h):
    i = next((k for k, c in enumerate(clips) if c['id'] == h['new']), None)
    if i is None or i == 0: return {'ok': False, 'error': common.msg('ex.196')}
    a, b = clips[i - 1], clips[i]
    if a.get('camera') != b.get('camera') or abs(Q(a['src_s']) + F2S(a['frames']) - Q(b['src_s'])) > HALF: return {'ok': False, 'error': common.msg('ex.197')}
    a['frames'] = int(a['frames']) + int(b['frames']); clips.pop(i)
    return {'ok': True}


ACT = lambda: [h for h in hist if not h.get('dormant')]   # 休眠（2026-11-11）：重產清單後找不到的切點／接點不丟，留在歷史裡標 dormant（不算數、不能復原），之後清單又有那個位置（例如刪片段後 Ctrl+Z）再重套回來
WAKE = lambda h: {k: v for k, v in h.items() if k not in ('dormant', 'why')}
if '--list' in args: out({'ok': True, 'history': ACT(), 'count': len(ACT()), 'dormant': len(hist) - len(ACT())})
if HIST_BAD and '--replay' not in args:                                  # 使用者正在拖接點／剪刀／復原：紀錄壞了要當場說（這次先不做，壞的另存；再做一次就從新的紀錄開始）
    out({'ok': False, 'error': common.msg('cutq.histReset').replace('{b}', hist_lost())}, 1)
if '--undo' in args:
    if not ACT(): out({'ok': False, 'error': common.msg('ex.198')}, 1)
    h = ACT()[-1]
    if h['op'] == 'roll':
        r = roll(h['clip'], -int(h['delta']), record=False)
        if not r.get('ok'): out(r, 1)
    elif h['op'] == 'split':
        r = unsplit(h)
        if not r.get('ok'): out(r, 1)
    hist = [x for x in hist if x is not h]; res = {'ok': True, 'undone': h, 'count': len(ACT())}
elif '--roll' in args:
    BK = EP['backup']
    if not hist or not os.path.exists(BK): shutil.copy2(CL, BK)          # 第一次改（或套用剪輯重產清單、歷史清空後）才備份；之前檢查的檔名跟寫的不同，每次都會蓋掉
    res = roll(int(opt('--clip', -1)), int(opt('--delta', 0)))
    if not res.get('ok'): out(res, 1)
    res['count'] = len(ACT())
elif '--split' in args:
    BK = EP['backup']
    if not hist or not os.path.exists(BK): shutil.copy2(CL, BK)
    res = split(int(opt('--clip', -1)), int(opt('--at', 0)))
    if not res.get('ok'): out(res, 1)
    res['count'] = len(ACT())
elif '--replay' in args:                                                 # 套用剪輯重產清單後：把手動 roll 依接點的錄音機時間重套到新清單
    old, hist, done, skipped = hist, [], [], []
    shutil.copy2(CL, EP['backup'])   # 備份＝重產後、重套前的清單
    for h in old:
        idx = None
        if h.get('op') == 'roll' and h.get('src') is not None:
            idx = next((i for i in range(len(clips) - 1) if abs(Q(clips[i + 1]['src_s']) - Q(h['src'])) <= HALF
                        and [clips[i].get('camera'), clips[i + 1].get('camera')] == list(h.get('cams') or [clips[i].get('camera'), clips[i + 1].get('camera')])), None)
        if h.get('op') == 'split':                                       # 剪刀：找包含切點（錄音機時間）且同機位的那一段重切
            k = next((i for i, c in enumerate(clips) if c.get('camera') == h.get('cam') and Q(c['src_s']) + HALF < Q(h['src']) < Q(c['src_s']) + F2S(c['frames']) - HALF), None)   # 離兩端不到半幀＝本來就是接點（秒數四捨五入會差 0.0001）
            j = next((i for i, c in enumerate(clips) if i > 0 and abs(Q(c['src_s']) - Q(h['src'])) <= HALF), None) if k is None else None
            if j is not None:                                            # 切點已經是接點（例如中間那塊換了機位）：不用再切，但歷史留著，之後換回同機位重產清單時還切得回去（2026-11-04）
                hist.append(dict(WAKE(h), new=clips[j]['id'])); done.append(h); continue
            r = split(clips[k]['id'], common.sec_to_frames(Q(h['src']) - Q(clips[k]['src_s']), FQ)) if k is not None else {'ok': False, 'error': common.msg('ex.199')}
            if not r.get('ok'): hist.append(dict(WAKE(h), dormant=True, why=r.get('error')))
            (done if r.get('ok') else skipped).append(dict(h, why=r.get('error')) if not r.get('ok') else h); continue
        r = roll(clips[idx]['id'], int(h['delta'])) if idx is not None else {'ok': False, 'error': common.msg('ex.200')}
        if not r.get('ok'): hist.append(dict(WAKE(h), dormant=True, why=r.get('error')))
        (done if r.get('ok') else skipped).append(dict(h, why=r.get('error')) if not r.get('ok') else h)
    res = {'ok': True, 'replayed': len(done), 'skipped': len(skipped), 'skipped_detail': skipped, 'count': len(ACT()), 'dormant': len(hist) - len(ACT())}
elif '--undo-clip' in args:                                              # 恢復接點：這段與下一段之間的 roll 全部還原
    cid = int(opt('--undo-clip', -1))
    mine = [h for h in hist if h.get('op') == 'roll' and not h.get('dormant') and int(h.get('clip', -1)) == cid]
    if not mine: out({'ok': False, 'error': common.msg('ex.201')}, 1)
    k0 = hist.index(mine[0])
    if any(h.get('op') == 'split' and not h.get('dormant') and int(h.get('clip', -1)) == cid for h in hist[k0:]): out({'ok': False, 'error': '拖完之後這段又被切開過：請用 Ctrl+Z 一步步復原'}, 1)
    total = sum(int(h['delta']) for h in mine)
    r = roll(cid, -total, record=False) if total else {'ok': True}
    if not r.get('ok'): out(r, 1)
    hist = [h for h in hist if not any(h is m for m in mine)]
    res = {'ok': True, 'clip': cid, 'delta': -total, 'removed': mine, 'count': len(ACT())}
else: out({'ok': False, 'error': common.msg('ex.202')}, 1)
cl['edited'] = time.strftime('%Y-%m-%d %H:%M:%S')
if OWN_OK: cl['own'] = common.cut_own(clips)
common.save_json(CL, cl, ensure_ascii=False, indent=1)
_lost = hist_lost()                                                   # 重套（--replay）遇到壞的紀錄：另存後從空的開始，回報給 apply_cuts 顯示警告
common.save_json(HIST, hist, ensure_ascii=False, indent=1)
if _lost: res['hist_lost'] = _lost
out(res)
