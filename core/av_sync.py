"""多機位／錄音機對時：用『聲音音量包絡』互相關，估計每台攝影機相對於主音訊（錄音機）的時間偏移。
python -I core\\av_sync.py --project <專案資料夾> [--write]
輸入：podcast.main_audio.file（參考）、podcast.speakers[].camera、podcast.wide.camera（讀攝影機內建收音）、media.dir
參數：podcast.sync.*（見專案設定「攝影機與錄音機對時」）
做法：兩階段——粗掃（coarse_step_s 一格、±coarse_range_s）找大致位置，再細掃（20ms 一格、±fine_range_s）精準對位；
      相關係數 < min_corr 的判為不可靠，不寫入。
輸出：<專案>\\talk\\av_sync.json；加 --write 才把偏移寫進 project.json（podcast.speakers[].camera_offset_s、podcast.wide.offset_s、podcast.main_audio.offset_s）。
時鐘漂移（2026-11-11 作者：攝影機比錄音機慢／快 31～37ppm，98 分鐘漂 0.2 秒）：drift_check 開著時每台在 drift_points 個位置各量一次偏移
      （20ms 包絡＋拋物線內插到次幀），剔除相關 < min_corr 的點，擬合「偏移＝截距＋漂移率×錄音機秒」，殘差最大的點超過 drift_tol_s/2 就剔掉重擬（至少留 3 點）。
      擬合可靠且全片累積漂移 ≥ drift_tol_s/2 → 寫 camera_drift_ppm（講話者）／wide.drift_ppm／cameras[].drift_ppm，偏移改寫截距；
      否則 drift_ppm＝0、偏移照舊（跟以前完全一樣）。消費端一律用 common.off_at／clip_off（見 common.py）。
對時體檢（syncchk）：同時另開一個程序比同一台錄音機的主混音與分軌（common.sync_check）→ talk/sync_check.json；只回報掉樣本／長度／極性／延遲，不改聲音。
起點（2026-11-07 作者，取代「起剪秒數」）：--write 同時寫 podcast.start_s ＝ −max(0, 所有設備偏移)——時間軸 0＝最早開始錄的那台設備
      （攝影機比錄音機早開 → start_s 為負；都比錄音機晚開 → 0）；值變了且後面的步驟已跑過 → logic.json stale_from 從「整理對話」重跑。
主混音（2026-11-04）：先跟講話者分軌（＝錄音機時間）對位，量出 main_audio.offset_s（主混音時間 = 錄音機時間 + offset_s）；
      偏移不為 0 時 common.main_audio() 產生 talk/main_aligned.wav，攝影機與後面所有步驟都對它。
對不上也不停（77-甲，2026-12-22 作者）：某條收音／某支攝影機／主混音對不上，或某支檔讀不了，都不擋流程、結束碼 0：照後備順序先排一個位置
      （common.guess_pos：同一台的拍攝時間差 → 別台的拍攝時間 → 檔名順序接續 → 開頭），寫進現有的偏移欄位、sync_src＝'guess'，並列進 podcast.sync_unsure 等使用者確認：
      {鍵: {file, level: 'mid'｜'low'｜'none', by, offset_s, why: 原因代碼, candidates, confirmed}}（文字在語言檔 syncq.why.*／syncq.by.*）；印「⚠ 未確認對齊」。
      mid（黃）＝位置照用、請確認（用時間碼排的、聲音跟拍攝時間矛盾的聽聲音）；low／none（紅）＝自動切機位不用（common.cam_unsure）。讀不了的檔（unreadable；太久沒有反應＝stalled）不動它原本的偏移。
      鍵＝講話者名稱或 wide（攝影機）、'cam:<檔>'（沒有指定講話者的相機）、'續錄 <檔>'、'src:<名稱以、連接>'（收音）、main_audio（主混音）。只有完全沒有可用的聲音基準才算失敗。
      使用者的決定寫在 project.json 的 podcast.sync_fix（只在量測不可靠或跟拍攝時間矛盾時才用）：{鍵: {mode: 'tc'｜'offset'｜'ignore'｜'accept', offset_s}}
      tc＝用相機時間碼推得的偏移（各台 TC 有同步才有）；offset＝手動輸入的偏移（秒，符號同下）；accept＝現在的位置是對的（offset_s＝確認當下的位置）；
      ignore＝不要用這一支（攝影機照後備位置排、自動切機位不用；收音不混進去；主混音沿用原偏移）。
整條找位置（syncfix 2026-12-22）：上面的粗掃只看 ±coarse_range_s、只比開頭一段；每一項另外用 common.env_locate 整條找一次（很多小窗各自找、看多少窗指到同一個偏移）。
      兩邊一致＝照原本的結果（一個字都不變）；原本對不上、或原本「很像但位置錯」→ 用整條找到的。還是找不到就每個聲道各自試（左右各一支麥、一邊是雜訊）。
      續錄檔不靠拍攝時間也能各自找到；講話者的麥在不同機器上（各台相機的左右聲道）又有指定主混音時，每台各自對主混音量，寫 speakers[].audio.offset_s。
符號（與專案設定一致）：攝影機時間 = 錄音機時間 + offset_s；offset_s 為負＝同一個聲音在攝影機檔裡出現得比錄音機早。"""
import atexit, json, math, os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common

sys.stdout.reconfigure(encoding='utf-8')
PROJ, args = common.parse_project()
spec, tools = common.load_spec(PROJ), common.load_tools()
D = {'coarse_step_s': 0.2, 'coarse_range_s': 60.0, 'fine_range_s': 0.5, 'min_corr': 0.6, 'env_floor_db': -70.0, 'env_ceil_db': -10.0, 'max_corr_s': 60.0,
     'drift_check': True, 'drift_points': 10, 'drift_window_s': 60.0, 'drift_search_s': 0.3, 'drift_tol_s': 0.04}
cfg = dict(D); cfg.update(common.get_path(spec, 'podcast.sync', {}) or {})
if cfg.get('head_only'): cfg['drift_check'] = False          # av103：影音對齊只對齊開頭（不修漂移 → 不寫 drift_ppm → 下游不分段）；寫 0 會把舊的漂移率清掉
ff = tools.get('ffmpeg', 'ffmpeg'); FPS = float(common.fps(spec))
FIX = common.get_path(spec, 'podcast.sync_fix', {}) or {}                       # stop91：使用者對「對時失敗」的決定
UNSURE = {}                                                                       # 77-甲：待使用者確認的項目（寫進 podcast.sync_unsure）
NAMES = {'main_audio': common.msg('syncq.main')}                                                                        # 鍵 → 給人看的名字


def fix_of(key):
    """使用者的決定；accept（位置是對的）＝照確認當下的偏移，跟手動偏移同一條路"""
    f = FIX.get(key)
    if not isinstance(f, dict) or f.get('mode') not in ('tc', 'offset', 'ignore', 'accept'): return None
    if f['mode'] in ('offset', 'accept'): return dict(f, mode='offset') if isinstance(f.get('offset_s'), (int, float)) else None
    return f


def unused(key, name, want, got):
    """手動填的偏移沒用上（聲音量得到就照聲音的）：差 0.05 秒以上講一聲，run_pipeline 會放進任務區"""
    if (FIX.get(key) or {}).get('mode') == 'offset' and abs(want - got) > 0.05: print('⚠ ' + common.msg('syncq.fixUnused') % (name, got, want), flush=True)


def unsure(key, file, level, by, offset_s, why, cands=None, diff=0.0):
    """記一筆待確認，並印 ⚠（run_pipeline 會掛到步驟的警告上）"""
    UNSURE[key] = {'file': file, 'level': level, 'by': by, 'offset_s': offset_s, 'why': why, 'candidates': cands or [], 'confirmed': False}
    if diff: UNSURE[key]['diff_s'] = round(diff, 1)
    t = common.unsure_text(UNSURE[key])
    print('⚠ ' + common.msg('syncq.line').replace('{name}', common.msg('syncq.mic').replace('{name}', key[4:]) if key.startswith('src:') else NAMES.get(key, key)).replace('{text}', t), flush=True)


def sound_at(P, old=False):
    """辨識聽的聲音（主混音）現在放在錄音機時間的哪裡。主混音＝一個來源；自動混音＝每支沒被略過的麥各一個。
    段落＝續錄接起來的各段原始檔（沒接＝一段）；開頭秒＝這段的第 0 秒在錄音機時間的位置（＝它在整串裡的開頭 − 偏移）。cut＝這段開頭因重疊被裁掉的秒數。
    old＝這次對齊之前（剪口、逐字稿現在的位置）：換機位、加素材時已經先重接過的，用重接前的排法（common.cam_join 的 was）。"""
    pc = P.get('podcast') or {}; nk = lambda f: os.path.normcase(os.path.normpath(common.source_path(P, {'source': f})))
    J = {nk(j['file']): dict(j, **(j.get('was') or {})) if old else j for j in pc.get('cam_joins') or []}
    def one(f, off):
        j = J.get(nk(f))
        if not j: return {'parts': [nk(f)], 'at': [-off], 'cut': [0.0], 'end': [None]}
        return {'parts': [nk(x) for x in j['parts']], 'at': [float(x) - off for x in j['starts']], 'cut': [0.0] + [max(0.0, -float(g)) for g in j.get('gaps') or []],
                'end': [float(x) - float(g) - off for x, g in zip(j['starts'][1:], j.get('gaps') or [])] + [None]}      # end＝這段的結尾（後面是停錄的空檔；最後一段＝None）
    if common.automix_on(P):
        skip = set(common.get_path(P, 'podcast.main_audio.clock.skip', []) or [])
        return {'auto': True, 'src': {sp['name']: one(sp['audio']['file'], float(sp['audio'].get('offset_s') or 0)) for sp in pc.get('speakers') or [] if (sp.get('audio') or {}).get('file') and sp['name'] not in skip}}
    f = common.main_audio_src(P); ex = common.get_path(P, 'podcast.main_audio.file', '')
    return {'auto': False, 'src': {'main': one(f, float(common.get_path(P, 'podcast.main_audio.offset_s', 0) or 0) if ex else 0.0)} if f else {}}


def sound_map(old, new):
    """舊→新的時間對映：(segs, 算不出來的原因)。segs＝[{t0: 舊錄音機秒, shift: 秒}]：t ≥ t0 的最後一段適用（停錄空檔歸前一段）；整條只有一個偏移＝一段、t0＝0。"""
    if old['auto'] != new['auto'] or set(old['src']) != set(new['src']): return [], '收音來源不一樣了'
    rows = []
    for k, o in old['src'].items():
        n = dict(zip(new['src'][k]['parts'], new['src'][k]['at']))
        if any(p not in n for p in o['parts']): return [], '續錄的段落不一樣了'
        rows.append([n[p] - a for p, a in zip(o['parts'], o['at'])])
    if not rows: return [], ''
    if old['auto']:                                                                 # 自動混音：每支麥都移一樣多才等於整條平移；不一樣＝合成出來的聲音本來就變了
        al = [x for r in rows for x in r]
        if max(al) - min(al) > 0.05: return [], '各支麥移動的量不一樣，自動混音的聲音變了'
        return [{'t0': 0.0, 'shift': round(sum(al) / len(al), 4)}], ''
    o = next(iter(old['src'].values())); out = []
    for i, (x, t) in enumerate(zip(rows[0], [a + c for a, c in zip(o['at'], o['cut'])])):
        if not out or abs(x - out[-1]['shift']) > 0.0005: out.append({'t0': round(t, 4) if i else 0.0, 'shift': round(x, 4)})
    return out, ''


def places(P):
    """各來源的開頭在錄音機時間的哪裡：{'cam': {檔: 秒}, 'mic': {名字: 秒}}（後備排的、沒有偏移的不算）"""
    pc = P.get('podcast') or {}; w = pc.get('wide') or {}
    cam = {d['camera']: -float(d[k]) for d, k in [(x, 'camera_offset_s') for x in pc.get('speakers') or []] + [(w, 'offset_s')] if d.get('camera') and d.get(k) is not None and d.get('sync_src') not in ('guess', 'kept')}
    return {'cam': cam, 'mic': {x['name']: -float((x['audio']).get('offset_s') or 0) for x in pc.get('speakers') or [] if (x.get('audio') or {}).get('file')}}


def origin_shift(old, new, seg):
    """這次對齊是不是「座標原點」移了：所有來源往後移一樣多（例：總混音早開錄，時間 0 改成總混音開頭）。回移了幾秒，0＝不是。
    總混音、麥克風、攝影機三類裡，至少兩類移了同樣的量才算——只有總混音相對相機變了（手動剪的不動）、只有某台相機被修正，都不算。old／new＝places()，seg＝sound_map 的段落。"""
    def shared(a, b):
        d = sorted(b[k] - a[k] for k in a if k in b); m = d[len(d) // 2] if d else None
        return m if d and sum(abs(x - m) <= 0.15 for x in d) * 2 > len(d) else None
    S = seg[0]['shift'] if seg else 0.0; M, C = shared(old['mic'], new['mic']), shared(old['cam'], new['cam'])
    for a, b in ((S, M), (S, C), (M, C)):
        if a is not None and b is not None and abs(a) > 0.02 and abs(a - b) <= 0.15: return round(a, 4)
    return 0.0


def write_time_map(old, new, P, origin=0.0, seam=None):
    """重跑對齊後主混音偏移／續錄接縫變了 → talk/time_map.json＝{"segs": [{t0, shift}…]}，只輸出對映：逐字稿、剪口由逐字稿那邊（talk_transcribe_mix.py --retime）平移，這裡不動它們、不標重聽。
    內容只代表「這一次」對齊的變動，每次都重寫：沒變＝segs 空；換算不出來＝segs 空＋reason。還沒有逐字稿＝不寫。
    origin＝這是座標原點平移（秒）：手動剪口、換機位等已經由這裡（common.move_origin）一起移過；逐字稿那邊讀了就清掉，還沒讀的累加。
    seam＝續錄接縫換位置、手動的已經由 common.move_seam 逐段移過（org＝那時候累計的原點平移）；跟 origin 一樣讀了就清掉，還沒讀的接在後面。"""
    p = os.path.join(T, 'time_map.json')
    if not os.path.exists(os.path.join(T, 'transcript_mix.json')) and not os.path.exists(p): return
    seg, why = sound_map(old, new)
    if all(abs(x['shift']) <= 0.02 for x in seg): seg = []
    was = []
    try: m = common.load_json(p); was = m.get('seam') or []; origin = round(origin + float(m.get('origin') or 0), 4)
    except Exception: pass
    if seam: was = was + [dict(seam, org=origin)]
    common.save_json(p, dict({'segs': seg}, **({'reason': why} if why else {}), **({'origin': origin} if origin else {}), **({'seam': was} if was else {})), ensure_ascii=False, indent=1)
    if not seg and not why: return
    for n in ['lv_main.json'] + ['lv_%s.json' % sp.get('name') for sp in P['podcast'].get('speakers') or []]:      # 音量包絡快取是舊位置的 → 讓開，缺檔會重算
        q = os.path.join(T, n)
        if os.path.exists(q): os.replace(q, q + '.old')
    print(('⚠ 聲音在時間軸上的位置變了，但換算不出來（%s）' % why) if why else '聲音在時間軸上的位置變了：%s（talk/time_map.json）' % '、'.join('%.2f 秒起 %+.3f 秒' % (x['t0'], x['shift']) for x in seg), flush=True)


SND0 = sound_at(spec)                                                             # 這次對齊之前，聲音在時間軸的哪裡


def write_start(P):
    """podcast.start_s＝−max(0, 各設備偏移)（時間軸 0＝最早啟動的設備；2026-11-07 作者）；值變了且後面步驟跑過 → 標記從 cleanup 重跑"""
    pod = P['podcast']; offs = [float(sp.get('camera_offset_s') or 0) for sp in pod.get('speakers', []) if sp.get('camera')]
    if (pod.get('wide') or {}).get('camera'): offs.append(float(pod['wide'].get('offset_s') or 0))
    offs.append(float((pod.get('main_audio') or {}).get('offset_s') or 0))
    st = round(-max([0.0] + offs), 3) + 0.0; old = float(pod.get('start_s') or 0); pod['start_s'] = st
    print('時間軸起點 podcast.start_s = %.3f（最早啟動的設備%s）' % (st, '比錄音機早 %.3f 秒' % -st if st < 0 else '＝錄音機'), flush=True)
    if abs(st - old) >= 1e-4: stale_cleanup('起點改了')


def stale_cleanup(why):
    """聲音在時間軸上的位置變了：後面的步驟跑過的話，標記從「整理對話」重跑"""
    order = ['rescan', 'setup', 'sync', 'cam_check', 'transcript', 'cleanup', 'cuts', 'switch', 'apply_cuts', 'project', 'verify']
    try: done = [k for k, v in (common.load_json(os.path.join(PROJ, 'run_state.json')).get('steps') or {}).items() if v.get('state') == 'done']
    except Exception: done = []
    if not any(k in order[order.index('cleanup'):] for k in done): return
    lp = os.path.join(PROJ, 'logic.json')
    try: lg = common.load_json(lp)
    except Exception: lg = {}
    if lg.get('stale_from') not in order or order.index(lg['stale_from']) > order.index('cleanup'): lg['stale_from'] = 'cleanup'
    common.save_json(lp, lg, ensure_ascii=False, indent=1); print(why + '：之後從「整理對話」重跑', flush=True)


if '--from-nle' in args:
    nle = common.load_json(args[args.index('--from-nle') + 1]); res = {}
    for k, v in nle.items():
        off = v['offset_s'] if 'offset_s' in v else round(v['audio_start_s'] - v['cam_start_s'], 3)
        res[k] = {'offset_s': off, 'corr': None, 'coarse_corr': None, 'reliable': True, 'source': '剪輯軟體內建對時'}
        print(k, res[k])
    os.makedirs(os.path.join(PROJ, 'talk'), exist_ok=True)
    common.save_json(os.path.join(PROJ, 'talk', 'av_sync.json'), res, ensure_ascii=False, indent=1)
    if '--write' in args:
        pj = os.path.join(PROJ, 'project.json'); P = common.load_json(pj)
        for sp in P['podcast']['speakers']:
            if sp['name'] in res: sp['camera_offset_s'] = res[sp['name']]['offset_s']; sp.pop('sync_src', None)
        if 'wide' in res: P['podcast']['wide']['offset_s'] = res['wide']['offset_s']; P['podcast']['wide'].pop('sync_src', None)
        for k in res: (P['podcast'].get('sync_unsure') or {}).pop(k, None)
        write_start(P); common.save_json(pj, P, ensure_ascii=False, indent=1); print('已寫入 project.json')
    sys.exit(0)
md = common.get_path(spec, 'media.dir'); md = md.get(common.platform_key()) if isinstance(md, dict) else md
T = os.path.join(PROJ, 'talk'); os.makedirs(T, exist_ok=True)
if '--check-only' in args: common.sync_check_run(spec, PROJ, ff, tools.get('ffprobe')); sys.exit(0)      # 下面開的子程序：只做對時體檢
# 對時體檢（syncchk）：同一台錄音機的主混音與分軌比樣本數／延遲／極性／掉樣本的階梯。另開一個程序跟對齊平行跑；只回報，不改聲音、不影響這一步成敗。
CHECK = subprocess.Popen([sys.executable, '-I', os.path.abspath(__file__), '--project', PROJ, '--check-only'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace', env=dict(os.environ, PYTHONIOENCODING='utf-8'))
atexit.register(lambda: CHECK.poll() is None and CHECK.kill())


def check_join():
    """等體檢跑完、把它的訊息印進這一步的 log；階梯時間換成錄音機秒（參考分軌自己有偏移時）。"""
    common.step_detail(PROJ, 'sync', '對時體檢')
    try: text = CHECK.communicate(timeout=5 if common.STALLED else 1800)[0] or ''      # 有素材讀不動：體檢多半卡在同一支，不等它
    except subprocess.TimeoutExpired:
        CHECK.kill()
        try: text = CHECK.communicate(timeout=10)[0] or ''
        except subprocess.TimeoutExpired: text = ''
        if common.STALLED: print('（有素材讀不動，這次略過對時體檢）', flush=True); return
        text += '\n⚠ 對時體檢超過 30 分鐘，先略過'
    if CHECK.returncode: print('⚠ 對時體檢沒跑完（不影響對齊）：%s' % (text.strip().splitlines() or ['結束碼 %s' % CHECK.returncode])[-1], flush=True); return
    print(text.rstrip(), flush=True)
    try:
        p = os.path.join(T, 'sync_check.json'); rep = common.load_json(p)
        off = 0.0 if rep.get('ref_main') else float(next((((sp.get('audio') or {}).get('offset_s') or 0) for sp in spec['podcast'].get('speakers') or [] if sp.get('name') == rep.get('ref')), 0))
        for s_ in rep.get('steps') or []: s_['rec_s'] = round(s_['t'] - off, 3)
        common.save_json(p, rep, ensure_ascii=False, indent=1)
    except Exception as e: print('（對時體檢結果讀不回來：%s）' % e, flush=True)




def levels(name, path, stream=None, channel=None):     # 一支檔全專案共用一份（common.lv_shared；認來源檔的路徑＋大小＋時間，換檔就重算）；name 只給人看
    LV_USED[(path, channel, stream)] = 1; return common.lv_shared(spec, PROJ, path, channel, stream, ff)
LV_USED = {}                                           # 這次對時讀過哪些聲音（最後檢查聲音時間戳的缺口）


CANDS = {}                                             # syncfix：對不上的項目 → 整條找到的前三個候選（寫進 sync.need.json 給介面／AI 當建議；不影響判定）


def locate(ref_lv, lv, path=None, stream=None, name='', ref_path=None):
    '''整條找 lv 在 ref 的位置（common.env_locate）；找不到又給了檔案 → 左右聲道各自找，取票最多的。回 env_locate 的結果（多一個 channel），或 None＝找不到（候選記在 CANDS[name]）'''
    r = common.env_locate(ref_lv, lv)
    if r['reliable']: return r
    CANDS[name] = r['candidates']
    def chs(p, st):
        if not p or common.audio_channels(p) != 2: return []
        q = os.path.join(T, 'lv_sync_%s_each_s%d.json' % (os.path.basename(common.lv_cam_path(spec, PROJ, os.path.abspath(p)))[7:-5], int(st or 0)))
        try: return common.cached_levels(q, p, lambda: common.ch_levels(p, st, ff, 2), 'each|st=%s' % st)
        except Exception as e: print('（%s：聲道分開讀不到：%s）' % (name, e), flush=True); return []
    best = None
    for rl in [ref_lv] + chs(ref_path, None):
        for c, l in [(None, lv)] + list(enumerate(chs(path, stream))):
            if rl is ref_lv and c is None: continue
            x = common.env_locate(rl, l)
            if x['reliable'] and (best is None or x['votes'] * x['corr'] > best['votes'] * best['corr']): best = dict(x, channel=c, ref_lv=rl, lv=l)
    return best


def drift_at(ref_lv, lv, off):
    '''已知偏移 → 漂移（音節起伏那把尺，門檻 src_min_corr）：左右聲道、單支麥這類整體相關低的也量得到'''
    return common.am_align(ref_lv, lv, 0, common.FRAME_S, cfg.get('src_min_corr', 0.3), cfg['drift_points'], cfg['drift_window_s'], cfg['drift_search_s'], cfg['drift_tol_s'], at=off)


def far(a, b): return abs(a - b) > 0.5


def env(lv): return [min(cfg['env_ceil_db'], max(cfg['env_floor_db'], x)) for x in lv]
def dec(x, k): return [sum(x[i:i + k]) / k for i in range(0, len(x) - k + 1, k)]


def corr(a, b):
    n = min(len(a), len(b))
    if n < 10: return -1
    ma, mb = sum(a[:n]) / n, sum(b[:n]) / n
    num = sum((a[i] - ma) * (b[i] - mb) for i in range(n))
    da = math.sqrt(sum((a[i] - ma) ** 2 for i in range(n))); db = math.sqrt(sum((b[i] - mb) ** 2 for i in range(n)))
    return num / (da * db + 1e-9)


def best_lag(ref, cam, k, lags, max_s=None):
    r, c = dec(env(ref), k), dec(env(cam), k); best = (-2, 0); n_max = int((max_s or cfg['max_corr_s']) / (common.FRAME_S * k)) + 1
    for L in lags:
        a, b = (r[L:], c) if L >= 0 else (r, c[-L:])
        n = min(len(a), len(b), n_max); v = corr(a[:n], b[:n])
        if v > best[0]: best = (v, L)
    return best


def lag_scan(renv, cenv, t0, W, center, S):
    '''攝影機幀 t0 起 W 幀，在 center±S 幀找最像的位移；回傳 (相關, 次幀位移)：拋物線內插峰值'''
    vals = {}
    for L in range(center - S, center + S + 1):
        s0, e0 = max(t0, -L), min(t0 + W, len(renv) - L, len(cenv))
        if e0 - s0 < W // 2: continue
        vals[L] = corr(renv[s0 + L:e0 + L], cenv[s0:e0])
    if not vals: return -2, center
    L = max(vals, key=vals.get); v = vals[L]
    if L - 1 in vals and L + 1 in vals:
        a, b = vals[L - 1], vals[L + 1]; d = a - 2 * v + b
        if d < 0: return v, L + max(-0.5, min(0.5, 0.5 * (a - b) / d))
    return v, float(L)


def linfit(xs, ys):
    n = len(xs); mx, my = sum(xs) / n, sum(ys) / n; sxx = sum((x - mx) ** 2 for x in xs)
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx if sxx > 0 else 0.0
    return my - b * mx, b


def drift_fit(renv, cenv, L2):
    '''多點量偏移 → 擬合 偏移＝a＋b×錄音機秒。回傳寫進 av_sync.json 的 drift（含 apply、ppm、offset_s、殘差）'''
    W = int(cfg['drift_window_s'] / common.FRAME_S); S = int(cfg['drift_search_s'] / common.FRAME_S); tol = float(cfg['drift_tol_s'])
    lo = max(0, -L2); hi = min(len(cenv), len(renv) - L2) - W; pts = []
    if hi <= lo: return {'points': [], 'apply': False, 'ppm': 0.0, 'why': '素材太短'}
    npt = max(2, int(cfg['drift_points'])); fit = (float(L2), 0.0); good = []
    for q in range(npt):
        t0 = lo + int((hi - lo) * q / max(1, npt - 1))
        v, lag = lag_scan(renv, cenv, t0, W, int(round(fit[0] + fit[1] * t0)) if len(good) >= 2 else L2, S)       # 搜尋中心沿目前估的漂移外推（長片漂移可超過 drift_search_s）
        o = -lag * common.FRAME_S; tc = (t0 + W / 2) * common.FRAME_S
        pts.append({'at_s': round(t0 * common.FRAME_S, 1), 'rec_s': round(tc - o, 1), 'offset_s': round(o, 4), 'corr': round(v, 3)})
        if v >= cfg['min_corr']:
            good.append((t0, lag))
            if len(good) >= 2: fit = linfit([g[0] for g in good], [g[1] for g in good])
    offs = [p['offset_s'] for p in pts]; out = {'points': pts, 'spread_s': round(max(offs) - min(offs), 3), 'ok': max(offs) - min(offs) <= tol, 'apply': False, 'ppm': 0.0}
    use = [p for p in pts if p['corr'] >= cfg['min_corr']]
    while len(use) >= 3:
        a, b = linfit([p['rec_s'] for p in use], [p['offset_s'] for p in use]); r = [abs(p['offset_s'] - (a + b * p['rec_s'])) for p in use]
        k = max(range(len(use)), key=lambda i: r[i])
        if r[k] > tol / 2 and len(use) > 3: use = use[:k] + use[k + 1:]; continue
        break
    if len(use) < 3: out['why'] = '可用的點不到 3 個（相關 ≥ %.2f 的只有 %d 個）' % (cfg['min_corr'], len(use)); return out
    span = max(p['rec_s'] for p in use) - min(p['rec_s'] for p in use); full = (len(renv) * common.FRAME_S)
    out.update(ppm_fit=round(b * 1e6, 2), offset_fit_s=round(a, 4), used=len(use), resid_max_s=round(max(r), 4),
               resid_rms_s=round(math.sqrt(sum(x * x for x in r) / len(r)), 4), total_drift_s=round(b * full, 3))
    if max(r) > tol / 2: out['why'] = '擬合殘差 %.3f 秒 > %.3f（漂移不是直線，不套用）' % (max(r), tol / 2); return out
    if span < full / 3: out['why'] = '可用的點只涵蓋 %.0f 秒，不足以估漂移' % span; return out
    if abs(b * full) < max(tol / 2, 1.0 / FPS): out['why'] = '全片漂移 %.3f 秒，不到 1 格，不修也不問' % (b * full); return out   # who104（作者）：整集累積不到 1 格＝不切
    out.update(apply=True, ppm=round(b * 1e6, 2), offset_s=round(a, 4)); return out


# ivp2：聲音在相機裡又切檔 → 先把各段聲音接好（common.cam_join；建專案時接過、素材沒變就直接沿用）。接好的那支＝那台相機整串的聲音：
# 相機對時拿整串量主檔偏移，續錄段偏移＝主檔偏移 − 它在整串裡的開頭秒（接法本身決定，不另外量）。
# 讀不動的素材（網路磁碟斷線、只存在雲端）先一次找出來：之後不再等它，列待確認（why＝stalled）
_pc = spec.get('podcast') or {}
common.media_ahead([common.source_path(spec, {'source': f}) for f in [common.get_path(spec, 'podcast.main_audio.file', '')] + [(s.get('audio') or {}).get('file') for s in _pc.get('speakers') or []]
                    + [s.get('camera') for s in _pc.get('speakers') or []] + [(_pc.get('wide') or {}).get('camera')] + [c.get('file') for c in _pc.get('cameras') or [] if isinstance(c, dict) and c.get('role') in (None, '', 'more')] if f])
UNREAD = ('unreadable', 'stalled')                                                 # 這兩種原因＝沒有聲音可以量，原本的偏移不動
def why_unread(path): return 'stalled' if common.stalled(path) else 'unreadable'
common.cam_join(spec, PROJ, lambda m: print(m, flush=True), recheck=True)
JOINS = {r['cam']: r for r in common.get_path(spec, 'podcast.cam_joins', []) or []}
JOINED_SEG = {f: r for r in JOINS.values() for f in r['parts'][1:]}
def readable(cam):
    '''這支攝影機的聲音讀不讀得到（壞檔、0 位元組、沒複製完＝False）'''
    try: levels('cam', cam_audio(cam), 0); return True
    except Exception as e: print('（%s）' % e, flush=True); return False
def cam_audio(cam):
    '''這支攝影機的聲音在哪：接過＝整串那支，沒有＝影片本身'''
    return JOINS[cam]['file'] if cam in JOINS else os.path.join(md, cam)


def mic_names(a): return '、'.join(sp['name'] for sp in spec['podcast']['speakers'] if (sp.get('audio') or {}) is a)


def mic_ok(a):
    '''這條收音讀不讀得到；壞檔＝列待確認、這次不拿來對（77-丙）'''
    try: levels('src', a['file'], a.get('stream'), a.get('channel')); return True
    except Exception as e: print('（%s：%s）' % (mic_names(a), e), flush=True); (fix_of('src:' + mic_names(a)) or {}).get('mode') == 'ignore' or unsure('src:' + mic_names(a), a['file'], 'none', None, None, why_unread(a['file'])); return False


def trk_drift(ref_lv, g_lv, off):
    '''講話者分軌那一台對總混音的時鐘漂移（分軌時間＝總混音時間×(1+ppm·1e-6)＋截距；off＝已知的偏移＝分軌時間−總混音時間）。
    先用整體音量量（跟攝影機同一把尺，搜尋中心沿著漂移追）；可用的點不到 3 個（那台只收到一個人、整體音量不像）再用音節起伏。回 drift_fit／am_align 的 drift（apply 才有 ppm／offset_s）。'''
    d = drift_fit(env(ref_lv), env(g_lv), int(round(-off / common.FRAME_S)))
    if not d.get('apply') and len([p for p in d['points'] if p['corr'] >= cfg['min_corr']]) < 3: d = drift_at(ref_lv, g_lv, off).get('drift') or d
    return d


# ---- 主混音 vs 講話者分軌：分軌定義錄音機時間；主混音若被修過／裁過頭會差一段，量出來寫 main_audio.offset_s（2026-11-04）----
main_src = common.get_path(spec, 'podcast.main_audio.file', '') or ''
def main_bad(path, e):
    '''主混音本身讀不了（壞檔、0 位元組、沒複製完、檔案不見）：沒有基準，這一步做不下去。講清楚是哪支檔、要怎麼辦；
    流程的失敗備註只顯示最後一行，所以原本的錯誤印在前面、白話放最後（以前直接丟 RuntimeError 一長串）'''
    print('（%s）' % str(e)[-300:], flush=True)
    if common.stalled(path): sys.exit(common.msg('syncq.mainStalled') % os.path.basename(path))
    if os.path.exists(path) and os.path.getsize(path) and not common.has_sound(path, tools.get('ffprobe')): sys.exit(common.msg('syncq.noSound') % os.path.basename(path))
    sys.exit(common.msg('cm.076' if not os.path.exists(path) else 'syncq.mainBad') % os.path.basename(path))
if main_src and not os.path.exists(main_src): main_bad(main_src, '找不到檔案')
trk = [(sp.get('audio') or {}) for sp in common.get_path(spec, 'podcast.speakers', []) if (sp.get('audio') or {}).get('file')]
trk = [a for a in trk if a.get('channel') is not None or a.get('stream') is not None or os.path.normcase(os.path.abspath(a['file'])) != os.path.normcase(os.path.abspath(main_src))] if main_src else []   # 同檔但指定了聲道＝分軌，不是主混音本身（2026-11-20 mtp0 P0）
main_res = None; TRK_OFF = []; TRK_REF = None                    # TRK_REF＝主混音對不上時，攝影機可以改對的分軌包絡（最長那台錄音機的）
_mst = common.get_path(spec, 'podcast.main_audio.stream', None)
if main_src and common.main_channels(spec) and any(os.path.normcase(os.path.abspath(a['file'])) == os.path.normcase(os.path.abspath(main_src)) and a.get('stream') == _mst for a in trk):
    main_res = {'offset_s': 0.0, 'corr': 1.0, 'reliable': True, 'same_file': True}; spec['podcast']['main_audio']['offset_s'] = 0.0      # ivp0：主混音與分軌是同一支多聲道檔的不同聲道＝同一個樣本框，不用量
    print('主混音跟講話者分軌在同一支檔，不用對時', flush=True)
elif main_src and trk and cfg.get('main_align', True):
    trk = [a for a in trk if mic_ok(a)]
if main_src and trk and cfg.get('main_align', True) and not main_res:
    common.lv_ahead([lambda: levels('main', main_src, _mst, common.main_channel(spec, main_src))] + [lambda a=a: levels('trk', a['file'], a.get('stream'), a.get('channel')) for a in trk])
    try: mlv = levels('mainsrc', main_src, _mst, common.main_channel(spec, main_src))      # ses93 L13：主混音是影片的第 N 條音軌
    except Exception as e: main_bad(main_src, e)
    tls = [levels('trk%d' % i, a['file'], a.get('stream'), a.get('channel')) for i, a in enumerate(trk)]
    n = max(len(t) for t in tls); tsum = [max(t[i] if i < len(t) else -120.0 for t in tls) for i in range(n)]
    k1 = max(1, round(cfg['coarse_step_s'] / common.FRAME_S)); R = int(cfg['coarse_range_s'] / (common.FRAME_S * k1))
    v1, L1 = best_lag(tsum, mlv, k1, range(-R, R + 1)); L1s = L1 * k1; F = int(cfg['fine_range_s'] / common.FRAME_S) + k1
    v2, L2 = best_lag(tsum, mlv, 1, range(L1s - F, L1s + F + 1))
    moff = round(-L2 * common.FRAME_S, 3); lo_ = locate(tsum, mlv, main_src, _mst, 'main_audio'); mhow = {}
    if lo_ and (v2 < cfg['min_corr'] or far(lo_['offset_s'], moff)):               # syncfix：差超過搜尋範圍，或開頭「很像」但位置錯
        print('主混音：整條找到位置 %+.2f 秒（%d／%d 個時間點一致；開頭比對是 %+.2f 秒、相關 %.2f）' % (lo_['offset_s'], lo_['votes'], lo_['windows'], moff, v2), flush=True)
        moff = round(lo_['offset_s'], 3); v1 = v2 = lo_['corr']; mhow = {'method': 'windows', 'votes': lo_['votes'], 'windows': lo_['windows']}
    # syncfix：講話者的麥在好幾台機器上（各台相機的左右聲道…）＝時鐘不同、開錄時間也不同：各自對主混音量，最長那台當錄音機時間，其他的寫 audio.offset_s
    clk = []
    for a, t in zip(trk, tls):
        g = next((g for g in clk if g['file'] == os.path.normcase(os.path.abspath(a['file'])) or abs(len(g['lv'][0]) - len(t)) <= 3), None)      # 同一個檔、或長度一樣＝同一台（同 sync_sources）
        if g: g['a'].append(a); g['lv'].append(t)
        else: clk.append({'file': os.path.normcase(os.path.abspath(a['file'])), 'a': [a], 'lv': [t]})
    if len(clk) > 1:
        for g in clk:
            m_ = max(len(t) for t in g['lv']); g['env'] = [max(t[i] if i < len(t) else -120.0 for t in g['lv']) for i in range(m_)]; g['loc'] = locate(mlv, g['env'], name=g['file'])      # 麥克風時間＝主混音時間＋offset_s
        ok_ = [g for g in clk if g['loc']]
        if any(abs(x['loc']['offset_s'] - y['loc']['offset_s']) > 0.3 for x in ok_ for y in ok_):
            b_ = max(ok_, key=lambda g: len(g['env'])); b0_ = float(b_['a'][0].get('offset_s') or 0); moff = round(-b_['loc']['offset_s'], 3); v1 = v2 = b_['loc']['corr']; mhow = {'method': 'windows', 'votes': b_['loc']['votes'], 'windows': b_['loc']['windows']}
            for g in clk:
                nm_ = '、'.join(sp['name'] for sp in spec['podcast']['speakers'] if any((sp.get('audio') or {}) is a for a in g['a']))
                if g['loc']:                                                # 基準那台也量：總混音是另一台機器錄的時，它對總混音一樣會漂（以前寫死 0，片尾分軌跟畫面差 ppm×長度）
                    d_ = trk_drift(mlv, g['env'], g['loc']['offset_s']) if cfg['drift_check'] else {}
                    o_, p_ = (d_['offset_s'] + moff * (1 + d_['ppm'] * 1e-6), d_['ppm']) if d_.get('apply') else (0.0 if g is b_ else g['loc']['offset_s'] + moff, 0.0); o_ = round(o_, 5)
                else:
                    sk_ = 'src:' + nm_; f_ = fix_of(sk_)
                    o_, p_ = round(float((f_ if f_ and f_['mode'] == 'offset' else g['a'][0]).get('offset_s') or 0) - b0_, 5), 0.0      # 偏移記的是現在的時間軸 → 換成相對於基準那支麥（時間軸原點移了也跟著）
                    if not f_ or f_['mode'] == 'tc': unsure(sk_, g['a'][0]['file'], 'none', 'head', round(float(g['a'][0].get('offset_s') or 0), 5), 'no_overlap', CANDS.get(g['file']))
                    if not f_ or f_['mode'] != 'offset':
                        for a in g['a']: TRK_OFF.append((a, o_, p_))
                        continue
                print('收音 %s：和別的麥克風不是同時開錄，偏移 %+.3f 秒、漂移 %+.2f ppm' % (nm_, o_, p_), flush=True)
                for a in g['a']: TRK_OFF.append((a, o_, p_))
    main_res = {'offset_s': moff, 'corr': round(v2, 3), 'coarse_corr': round(v1, 3), 'reliable': bool(mhow) or v2 >= cfg['min_corr'], **mhow}
    print('主混音', main_res, flush=True)
    if main_res['reliable']:
        spec['podcast']['main_audio']['offset_s'] = moff; f_ = fix_of('main_audio')
        if f_: unused('main_audio', NAMES['main_audio'], float(f_.get('offset_s') or 0) - float(max(clk, key=lambda g: max(len(t) for t in g['lv']))['a'][0].get('offset_s') or 0), moff)
    else:
        f_ = fix_of('main_audio')
        if f_ and f_['mode'] == 'offset': main_res.update(offset_s=round(float(f_['offset_s']) - float(max(clk, key=lambda g: max(len(t) for t in g['lv']))['a'][0].get('offset_s') or 0), 3), reliable=True, manual=True); spec['podcast']['main_audio']['offset_s'] = main_res['offset_s']; print('主混音：量測對不上（相關 %.2f），照你手動輸入的偏移 %+.3f 秒' % (v2, main_res['offset_s']), flush=True)
        elif f_ and f_['mode'] == 'ignore': main_res['ignored'] = True; print('主混音：量測對不上（相關 %.2f），照你的選擇忽略、沿用原本的偏移 %s' % (v2, common.get_path(spec, 'podcast.main_audio.offset_s', 0)), flush=True)
        else: unsure('main_audio', main_src, 'low', 'head', round(float(common.get_path(spec, 'podcast.main_audio.offset_s', 0) or 0), 3), 'main_silent' if sorted(mlv)[int(len(mlv) * 0.99)] < -65.0 else 'main_mismatch', CANDS.get('main_audio'))      # 對不上是因為總混音整段幾乎沒聲音（選錯聲道、線沒接）＝原因照實寫
        if not main_res['reliable']: TRK_REF = max(clk, key=lambda g: max(len(t) for t in g['lv']))      # 沒有手動偏移：攝影機可以改對分軌
# 分軌跟總混音不是同一台機器錄的（例：總混音＝全景機的聲音、分軌＝另一台相機的左右聲道）：兩邊時鐘會慢慢錯開，量出來寫 audio.drift_ppm（spk_audio 照它修）。
# 同一台錄音機（同時開錄、一樣長）不量。以前這裡只記固定偏移：1 小時差 30 ppm＝片尾分軌比畫面與總混音偏 0.1 秒，全部還標可靠。
if trk and main_res and main_res['reliable'] and not main_res.get('same_file') and not main_res.get('manual') and not TRK_OFF and cfg['drift_check']:
    _rows = []
    for g in clk:
        ge_ = g.get('env') or [max(t[i] if i < len(t) else -120.0 for t in g['lv']) for i in range(max(len(t) for t in g['lv']))]
        of_ = (g['loc']['offset_s'] if g.get('loc') else None) if len(clk) > 1 else -moff
        d_ = trk_drift(mlv, ge_, of_) if of_ is not None and not (abs(len(mlv) - len(ge_)) <= 3 and abs(of_) < 0.02) else {}
        o_, p_ = (round(d_['offset_s'] + moff * (1 + d_['ppm'] * 1e-6), 5), d_['ppm']) if d_.get('apply') else (0.0, 0.0)
        if p_: print('收音 %s：跟總混音不是同一台機器錄的，時鐘漂移 %+.2f ppm（整段 %+.3f 秒）已修正' % ('、'.join(dict.fromkeys(n for a in g['a'] for n in mic_names(a).split('、'))), p_, d_.get('total_drift_s', 0)), flush=True)
        _rows += [(a, o_, p_) for a in g['a']]
    if any(p_ for _, _, p_ in _rows): TRK_OFF = _rows
# 總混音比分軌早開錄：錄音機時間 0 改成總混音的開頭、分軌記成晚開始（以前 0＝分軌開頭，main_audio() 會把早錄的那段裁掉）。不到 MAIN_HEAD_S 的照舊。
MAIN_HEAD_S = 0.5
if trk and main_res and main_res['reliable'] and not main_res.get('same_file'):
    h_ = float(main_res['offset_s']); h_ = h_ if h_ > MAIN_HEAD_S else 0.0
    if not TRK_OFF: TRK_OFF = [(a, 0.0, 0.0) for a in trk]                               # 同一台：彼此沒有偏移（也清掉上次對齊留下的）
    TRK_OFF = [(a, round(o_ - h_ * (1 + p_ * 1e-6), 5), p_) for a, o_, p_ in TRK_OFF]
    for a, o_, p_ in TRK_OFF:
        for k_, x_, e_ in (('offset_s', o_, 0.0005), ('drift_ppm', round(p_, 3), 0.05)):
            if abs(x_) >= e_: a[k_] = x_
            else: a.pop(k_, None)
    for k_, u_ in UNSURE.items():
        if k_.startswith('src:') and u_['by']: u_['offset_s'] = next((float(a.get('offset_s') or 0) for a, _, _ in TRK_OFF if k_[4:].split('、')[0] in mic_names(a).split('、')), u_['offset_s'])
    if h_:
        main_res.update(offset_s=0.0, head_s=round(h_, 3)); spec['podcast']['main_audio']['offset_s'] = 0.0
        print('總混音比分軌早 %.2f 秒開錄：保留前面這段，時間軸從總混音開頭算，分軌晚 %.2f 秒才有聲音' % (h_, h_), flush=True)
# ---- mix90：沒有總混音（podcast.main_audio.auto）→ 各收音來源對「主時鐘」量偏移與漂移，再自動混音（規格 內部開發報告 §2）----
# 主時鐘：聽得到所有人、涵蓋整場的全景機現場音優先；沒有就取最長的收音來源。同一個檔（不同聲道）或長度與取樣率相同的檔＝同一台錄音機（同時鐘）。
# 寫入：speakers[].audio.offset_s／drift_ppm（來源時間＝錄音機秒×(1+ppm·1e-6)＋offset_s）、main_audio.clock（主時鐘、跳過的來源、型態）。
# 錄音機時間 0＝主時鐘與各收音來源中最早開錄的那個（之後攝影機照舊對自動混音量偏移；比它早開的攝影機 start_s 照規則變負）。
def _probe(path):
    try:
        import subprocess as _sp
        r = _sp.run([tools.get('ffprobe', 'ffprobe'), '-v', 'error', '-select_streams', 'a:0', '-show_entries', 'stream=sample_rate:format=duration', '-of', 'json', path], capture_output=True, text=True, timeout=60)
        j = json.loads(r.stdout or '{}'); return float((j.get('format') or {}).get('duration') or 0), int(((j.get('streams') or [{}])[0]).get('sample_rate') or 0)
    except Exception: return 0.0, 0


def _measure(ref, lv):
    '''收音來源 lv 對 ref 的偏移（lv 時間＝ref 時間＋offset_s）＋漂移：common.am_align（包絡去掉慢變化再互相關；攝影機那套用在兩支領夾麥會被「輪流講」騙）'''
    r = common.am_align(ref, lv, cfg['coarse_range_s'], common.FRAME_S, cfg.get('src_min_corr', 0.3), cfg['drift_points'], cfg['drift_window_s'], cfg['drift_search_s'], cfg['drift_tol_s'])
    if not r['reliable']:
        r3 = common.am_align(ref, lv, cfg['coarse_range_s'] * 3, common.FRAME_S, cfg.get('src_min_corr', 0.3), cfg['drift_points'], cfg['drift_window_s'], cfg['drift_search_s'], cfg['drift_tol_s'])
        if r3['corr'] > r['corr']: r = r3
    lo_ = common.env_locate(ref, lv)                                                # syncfix：整條找（開錄時間差幾分鐘以上；或範圍內碰巧像、真正位置在外面）
    if lo_['reliable'] and (not r['reliable'] or far(lo_['offset_s'], r['offset_s'])):
        x = drift_at(ref, lv, lo_['offset_s']); x.update(offset_s=lo_['offset_s'], corr=max(x['corr'], lo_['corr']), reliable=True, votes=lo_['votes'], windows=lo_['windows']); return x
    if not r['reliable']: r['candidates'] = lo_['candidates']
    return r


def sync_sources():
    sps = [sp for sp in spec['podcast'].get('speakers') or [] if (sp.get('audio') or {}).get('file') and os.path.exists(sp['audio']['file'])]
    out = {'kind': 'c', 'master': '', 'camera': '', 'offset_s': 0.0, 'drift_ppm': 0.0, 'skip': [], 'sources': {}}
    was = {sp['name']: float(sp['audio'].get('offset_s') or 0) for sp in sps}; wclk = common.get_path(spec, 'podcast.main_audio.clock', {}) or {}
    for sp in sps: sp['audio'].pop('offset_s', None); sp['audio'].pop('drift_ppm', None)
    bad = [sp for sp in sps if not mic_ok(sp['audio'])]; out['skip'] += [sp['name'] for sp in bad]; sps = [sp for sp in sps if sp not in bad]
    if not sps: return out
    groups = []                                                                    # 時鐘群組：[{'files': [...], 'sps': [...], 'dur', 'sr'}]
    for sp in sps:
        f = sp['audio']['file']; d, sr = _probe(f)
        g = next((g for g in groups if any(os.path.normcase(os.path.abspath(f)) == os.path.normcase(os.path.abspath(x)) for x in g['files']) or
                  (sr and g['sr'] == sr and abs(g['dur'] - d) <= 0.05)), None)
        if g: g['sps'].append(sp); g['files'].append(f)
        else: groups.append({'files': [f], 'sps': [sp], 'dur': d, 'sr': sr})
    if len(groups) == 1:
        print('收音來源都是同一台錄音機（同一個時鐘），不用對時', flush=True); return out
    common.step_detail(PROJ, 'sync', '對齊麥克風時間')
    common.lv_ahead([lambda a=sp['audio']: levels('src', a['file'], a.get('stream'), a.get('channel')) for g in groups for sp in g['sps']])
    for gi, g in enumerate(groups):                                                # 群組包絡＝群組內各來源的最大值
        tls = [levels('src_%d_%d' % (gi, j), sp['audio']['file'], sp['audio'].get('stream'), sp['audio'].get('channel')) for j, sp in enumerate(g['sps'])]
        n = max(len(t) for t in tls); g['env'] = [max(t[i] if i < len(t) else -120.0 for t in tls) for i in range(n)]
    master = max(range(len(groups)), key=lambda i: groups[i]['dur']); mref = groups[master]['env']; mname = groups[master]['sps'][0]['name']
    wcam = common.get_path(spec, 'podcast.wide.camera') or ''
    if wcam and os.path.exists(cam_audio(wcam)) and common.has_sound(cam_audio(wcam), tools.get('ffprobe')) and readable(wcam):   # 全景機的現場音：涵蓋 ≥ 最長來源 90%、跟每個來源都對得上（相關 ≥ 0.5）→ 當主時鐘
        wlv = levels('cam_wide', cam_audio(wcam), 0); wdur = len(wlv) * common.FRAME_S
        cs = [_measure(wlv, g['env'])['corr'] for g in groups]
        print('全景機現場音 vs 各來源相關：%s（涵蓋 %.0f 秒，最長來源 %.0f 秒）' % (cs, wdur, groups[master]['dur']), flush=True)
        if wdur >= 0.9 * max(g['dur'] for g in groups) and min(cs) >= cfg.get('src_min_corr', 0.3): master, mref, mname = -1, wlv, 'wide'
    out.update(kind='b', master=mname)
    res_ = {}
    for gi, g in enumerate(groups):
        names = [sp['name'] for sp in g['sps']]
        if gi == master: res_[gi] = (0.0, 0.0, True); continue
        common.step_detail(PROJ, 'sync', '對齊麥克風時間 %d／%d（%s）' % (gi + 1, len(groups), '、'.join(names)))
        r = _measure(mref, g['env']); d = r.get('drift') or {}
        off, ppm = (d['offset_s'], d['ppm']) if d.get('apply') else (r['offset_s'], 0.0)
        res_[gi] = (off, ppm, r['reliable']); out['sources']['、'.join(names)] = dict(r, offset_used=off, ppm_used=ppm)
        if not r['reliable']:                                                      # stop91：對不上＝問使用者（手動偏移／忽略），不是默默不混
            sk = 'src:' + '、'.join(names); f_ = fix_of(sk)
            if f_ and f_['mode'] == 'offset': off, ppm = round(float(f_['offset_s']) - (was[mname] if master != -1 else float(wclk.get('offset_s') or 0)), 5), 0.0; res_[gi] = (off, ppm, True); out['sources']['、'.join(names)].update(offset_used=off, ppm_used=ppm, manual=True); print('收音 %s：量測對不上，照你手動輸入的偏移 %+.3f 秒' % ('、'.join(names), off), flush=True); continue
            if not (f_ and f_['mode'] == 'ignore'): unsure(sk, g['files'][0], 'none', 'head', 0.0, 'no_overlap', r.get('candidates'))
        print('收音 %s：偏移 %+.3f 秒、漂移 %+.2f ppm、相關 %.2f%s' % ('、'.join(names), off, ppm, r['corr'], '' if r['reliable'] else '（對不上）'), flush=True)
        if not r['reliable']: print('%s〔%s〕的麥克風對不上時間（相關 %.2f），不混進去' % ('→ 照你的選擇忽略：' if (fix_of('src:' + '、'.join(names)) or {}).get('mode') == 'ignore' else '→ ', '、'.join(names), r['corr']), flush=True); out['skip'] += names
    ok = [gi for gi in res_ if res_[gi][2]]
    h = max([0.0] + [res_[gi][0] / (1 + res_[gi][1] * 1e-6) for gi in ok])           # 最早開錄的來源比主時鐘早 h 秒 → 錄音機時間往前延到它
    for gi, g in enumerate(groups):
        if gi not in ok: continue
        off, ppm, _ = res_[gi]; off = round(off - h * (1 + ppm * 1e-6), 5)
        for sp in g['sps']:
            if abs(off) >= 0.0005: sp['audio']['offset_s'] = off
            if abs(ppm) >= 0.05: sp['audio']['drift_ppm'] = round(ppm, 3)
    if master == -1: out.update(camera=wcam, offset_s=round(-h, 5))
    if h: print('錄音機時間 0＝最早開錄的收音來源（比主時鐘早 %.3f 秒）' % h, flush=True)
    return out


CLOCK = None
if common.automix_on(spec):
    CLOCK = sync_sources()
    spec['podcast']['main_audio']['clock'] = {k: v for k, v in CLOCK.items() if k != 'sources'}
if UNSURE: spec['podcast']['sync_unsure'] = dict(UNSURE)                             # 這次對不上的麥不拿來補總混音的缺段（77-g2）
else: spec['podcast'].pop('sync_unsure', None)
_base = None                                                                        # 缺段沒補過的總混音（跟哪支相機是同一個聲音、各段有沒有依據，都看它）
try: _ref = common.main_audio(spec, PROJ, ff); _base = common.main_base(spec, PROJ, ff)
except (subprocess.CalledProcessError, common.MediaStall) as e:                                          # 轉不出對齊檔：來源真的讀不了才說「讀不了」；別的原因（磁碟滿、寫不進去）照原本的錯誤
    _s = '' if common.automix_on(spec) else (common.main_audio_src(spec) or main_src)      # 自動混音失敗不是「主混音讀不了」
    if _s:
        try: common.track_levels(_s, None, common.get_path(spec, 'podcast.main_audio.stream', None), ff, 0.0, 1.0)
        except Exception: main_bad(_s, e)
    raise
if not _ref or not os.path.exists(_ref): sys.exit(common.no_main_audio_msg(spec))      # 以前讀空路徑直接丟 RuntimeError（2026-11-15 #25）
if not common.has_sound(_ref, tools.get('ffprobe')): sys.exit(common.msg('syncq.noSound') % os.path.basename(_ref))
HOLES = common.main_fills(spec, PROJ) if _base and _ref != _base else []
if HOLES: print('⚠ ' + common.fills_note(HOLES, common.fills_left(spec, PROJ)), flush=True)      # run_pipeline 會放進任務區
if not common.get_path(spec, 'podcast.main_audio.file', '') and not CLOCK: print('沒有指定主混音，用「%s」的聲音當對齊基準' % os.path.basename(_ref), flush=True)
try: ref = levels('main', _ref)
except Exception as e: main_bad(_ref, e)
FSH = (sound_map(SND0, sound_at(spec))[0] or [{'shift': 0.0}])[0]['shift']           # 總混音這次往後移了幾秒：使用者之前決定的攝影機偏移是照它看的，一起移
for _k, _f in FIX.items():
    if abs(FSH) > 0.02 and isinstance(_f, dict) and isinstance(_f.get('offset_s'), (int, float)) and _k != 'main_audio' and not _k.startswith('src:'): _f['offset_s'] = round(_f['offset_s'] - FSH, 4)
cams = {sp['name']: sp['camera'] for sp in common.get_path(spec, 'podcast.speakers', []) if sp.get('camera')}
if common.get_path(spec, 'podcast.wide.camera'): cams['wide'] = spec['podcast']['wide']['camera']
FREE = {c['key']: c['file'] for c in common.free_cams(spec.get('podcast'))}          # -77 g1：沒有指定講話者的相機（第 4 台）也照量、照列待確認；以前只量差超過 55 秒的，其餘不寫、不上時間軸、也沒有提示
cams.update(FREE)
MORE_K, GUESS, GUESS_D = {}, {}, {}                                                             # who104 #8：同一台的續錄檔各自量偏移；開頭可能差幾十分鐘 → 先用拍攝時間（creation_time）推個起點再找
def _ctime(f):
    try:
        import datetime as _dt
        r_ = subprocess.run([tools.get('ffprobe', 'ffprobe'), '-v', 'error', '-show_entries', 'format_tags=creation_time', '-of', 'csv=p=0', f], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=min(60, common.READ_STALL_S))
        return _dt.datetime.fromisoformat(r_.stdout.strip().replace('Z', '+00:00'))
    except Exception: return None
for _m, _l in common.cam_more(spec.get('podcast') or {}).items():
    _t0 = _ctime(os.path.join(md, _m)); _o0 = common.cam_sync(spec.get('podcast') or {}, _m)[0] - FSH; _mk = next((n for n, c in cams.items() if c == _m), None)
    for _c in _l:
        _k = '續錄 ' + os.path.basename(_c['file'])
        if _k in MORE_K: _k = '續錄 ' + _c['file']                                 # 兩台相機各有同名的續錄檔 → 後面那支用相對路徑當鍵（以前互蓋，只量得到一支）
        MORE_K[_k] = _c
        if _c['file'] in JOINED_SEG: continue                                       # ivp2：聲音已接進整串，偏移跟著主檔算
        cams[_k] = _c['file']
        _t1 = _ctime(os.path.join(md, _c['file']))
        if _c.get('offset_s') is not None: GUESS[_k] = float(_c['offset_s']) - FSH
        elif _t0 and _t1: GUESS[_k] = _o0 - (_t1 - _t0).total_seconds(); GUESS_D[_k] = (_mk, (_t1 - _t0).total_seconds())
        if _k in GUESS: print('%s：續錄檔，預估偏移 %+.1f 秒（拍攝時間）' % (_k, GUESS[_k]), flush=True)
k1 = max(1, round(cfg['coarse_step_s'] / common.FRAME_S)); res = {}; BAD = {}                    # BAD＝位置定不下來的攝影機檔 {鍵: 原因代碼}（全部量完再照後備順序排）
NAMES.update({n: '%s（%s）' % (n, os.path.basename(c)) if n in MORE_K or n == 'wide' else common.msg('syncq.free') % os.path.basename(c) if n in FREE else '%s 的攝影機（%s）' % (n, os.path.basename(c)) for n, c in cams.items()})
# 聲音比畫面晚開始的攝影機檔：包絡從第一個聲音樣本算起，量到的是「聲音」的偏移，要加上這段空白才是畫面的（接好的 .cam.wav 已經補過＝0）。
# 基準本身就是一支原樣的影片時，它的片段照檔案時間放，所以減掉它自己的；逐字稿與剪口差的那一段留到 -78。
REF_LAG = common.cam_lag(_ref, PROJ, tools.get('ffprobe'))
if REF_LAG: print('註：總混音是影片「%s」，它的聲音比畫面晚 %.3f 秒開始：攝影機之間照畫面對齊，但逐字稿與剪口會早這一段（這一版還沒修）' % (os.path.basename(_ref), REF_LAG), flush=True)
SILENT_DB, WEAK_DB = -65.0, -45.0                                                                # 對不上的檔最大聲的地方低於這個＝幾乎靜音／聲音太小（只決定原因怎麼寫）
if ref and sorted(ref)[int(len(ref) * 0.99)] < SILENT_DB and 'main_audio' not in UNSURE: print('⚠ ' + common.msg('audioq.mainSilent') % sorted(ref)[int(len(ref) * 0.99)], flush=True)      # 總混音整段幾乎沒聲音：各機位對不上的真正原因在這裡，逐字稿也會是空的
def pic_lag(cam):
    '''量到的（聲音）偏移 ＋ 這個 ＝ 畫面的偏移'''
    d = common.cam_lag(cam_audio(cam), PROJ, tools.get('ffprobe')) - REF_LAG; return round(d, 4) if abs(d) >= common.CAM_LAG_MIN_S else 0.0
def add_lag(r, d):
    if not d: return
    r['offset_s'] = round(r['offset_s'] + d, 3); r['av_lag_s'] = d; x = r.get('drift') or {}
    for o in [x] + list(x.get('points') or []):
        for k in ('offset_s', 'offset_fit_s'):
            if o.get(k) is not None: o[k] = round(o[k] + d, 4)
def twin(n):
    '''跟 n 同一支攝影機檔、排在最前面的那個鍵（兩個人共用一台＝同一支檔：待確認清單只列一次）'''
    return next((k for k, c in cams.items() if c == cams.get(n)), n)
def fix_any(n):
    '''使用者對這支攝影機檔的決定：兩個人共用一台時記在哪一位名下都算（自己名下的優先；舊專案可能只回答過第二位那一筆）'''
    return next((f for f in [fix_of(n)] + [fix_of(k) for k, c in cams.items() if k != n and c == cams.get(n)] if f), None)
def settle(n, why):
    '''聲音定不了位置的攝影機檔：有使用者的決定就照做，沒有就記下原因、全部量完再照後備順序排'''
    f_ = fix_any(n); r = res[n]
    if f_ and f_['mode'] == 'offset': r.update(offset_s=round(float(f_['offset_s']), 3), reliable=True, manual=True); print('%s：聲音對不上，照你決定的偏移 %+.3f 秒' % (NAMES[n], r['offset_s']), flush=True); return
    if f_ and f_['mode'] == 'ignore': r['ignored'] = True; print('→ %s：照你的選擇忽略這一軌，自動切換機位不會用到' % NAMES[n], flush=True)
    if f_ and f_['mode'] == 'tc': r['want_tc'] = True
    BAD[n] = why
SAME_SRC = {os.path.normcase(os.path.abspath(sp['audio']['file'])) for sp in common.get_path(spec, 'podcast.speakers', []) if (sp.get('audio') or {}).get('file')} if (CLOCK and CLOCK.get('kind') == 'c') else set()
common.lv_ahead([lambda c=c: levels('cam', cam_audio(c), 0) for c in cams.values() if common.has_sound(cam_audio(c), tools.get('ffprobe'))])      # 幾台同時讀
if TRK_REF:                                                                         # 主混音跟分軌對不上：攝影機對哪一邊？看哪一邊對得上的攝影機多（一樣多＝分軌，它才是錄音機時間；都對不上＝照舊用主混音）
    n_ = max(len(t) for t in TRK_REF['lv']); te_ = [max(t[i] if i < len(t) else -120.0 for t in TRK_REF['lv']) for i in range(n_)]
    ls_ = [levels('cam', cam_audio(c), 0) for c in dict.fromkeys(cams.values()) if os.path.normcase(os.path.abspath(cam_audio(c))) != os.path.normcase(os.path.abspath(main_src)) and common.has_sound(cam_audio(c), tools.get('ffprobe')) and readable(c)]
    hit_ = lambda e: sum(bool(common.env_locate(e, l)['reliable']) for l in ls_)
    if hit_(te_) >= max(1, hit_(ref)): ref, _ref = te_, None; REF_LAG = common.cam_lag(TRK_REF['a'][0]['file'], PROJ, tools.get('ffprobe')); print('主混音對不上：攝影機改跟各人的麥克風對', flush=True)
for name, cam in cams.items():
    if (SAME_SRC and os.path.normcase(os.path.abspath(cam_audio(cam))) in SAME_SRC) or (_ref and cam in JOINS and os.path.normcase(os.path.abspath(cam_audio(cam))) == os.path.normcase(os.path.abspath(_base or _ref))):      # lr90：收音來源就是這支影片的聲音軌（接收器左右聲道進相機）＝同一個時鐘、與畫面零偏移，不用量
        res[name] = {'offset_s': 0.0, 'corr': 1.0, 'coarse_corr': 1.0, 'reliable': True, 'same_file': True}; add_lag(res[name], pic_lag(cam)); print(name, '收音就是這支影片的聲音：不對時' + ('，聲音比畫面晚 %.3f 秒開始' % res[name]['av_lag_s'] if res[name].get('av_lag_s') else '，與畫面零偏移'), flush=True); continue
    if not common.has_sound(cam_audio(cam), tools.get('ffprobe')):                 # 影片沒有聲音軌：量不了，照時間碼或後備順序排
        res[name] = {'offset_s': 0.0, 'corr': None, 'coarse_corr': None, 'reliable': False, 'no_audio': True}; settle(name, 'no_audio'); continue
    if not readable(cam): res[name] = {'offset_s': None, 'corr': None, 'coarse_corr': None, 'reliable': False, 'unreadable': True, 'ignored': (fix_any(name) or {}).get('mode') == 'ignore'}; BAD[name] = why_unread(cam_audio(cam)); continue      # 77-丙
    lv = levels('cam_' + name, cam_audio(cam), 0)
    R = int(cfg['coarse_range_s'] / (common.FRAME_S * k1))
    F = int(cfg['fine_range_s'] / common.FRAME_S) + k1
    _g = GUESS_D.get(name)
    if _g and (res.get(_g[0]) or {}).get('reliable'): GUESS[name] = res[_g[0]]['offset_s'] - _g[1]      # syncfix：主檔剛量到的偏移（以前用量之前的舊值＝0，主檔差幾分鐘時續錄檔跟著找錯地方）
    C0 = int(round(-GUESS.get(name, 0.0) / (common.FRAME_S * k1)))                     # who104 #8：搜尋中心（一般＝0；續錄檔＝拍攝時間推的位置）
    v1, L1 = best_lag(ref, lv, k1, range(C0 - R, C0 + R + 1)); L1s = L1 * k1
    v2, L2 = best_lag(ref, lv, 1, range(L1s - F, L1s + F + 1))
    lo_ = locate(ref, lv, cam_audio(cam) if v2 < cfg['min_corr'] else None, 0, name, _ref); how = {}
    if lo_ and (v2 < cfg['min_corr'] or far(lo_['offset_s'], -L2 * common.FRAME_S)):   # syncfix：整條找到的位置（原本對不上，或開頭碰巧像但位置錯）
        print('%s：整條找到位置 %+.2f 秒（%d／%d 個時間點一致%s；開頭比對是 %+.2f 秒、相關 %.2f）' % (name, lo_['offset_s'], lo_['votes'], lo_['windows'], '' if lo_.get('channel') is None else '，用第 %d 聲道' % (lo_['channel'] + 1), -L2 * common.FRAME_S, v2), flush=True)
        how = {'method': 'windows', 'votes': lo_['votes'], 'windows': lo_['windows']}
        if lo_.get('channel') is not None: how['channel'] = lo_['channel']
        L2 = int(round(-lo_['offset_s'] / common.FRAME_S)); v1 = v2 = lo_['corr']
    if v2 < cfg['min_corr'] and not how:      # 不可靠 → 用 3 倍長的搜尋範圍／比對長度重試一次（2026-11-10 稽核：開機差超過 60 秒時以前靜默當成 0）
        R3 = R * 3; v1b, L1b = best_lag(ref, lv, k1, range(C0 - R3, C0 + R3 + 1), cfg['max_corr_s'] * 3); L1bs = L1b * k1
        v2b, L2b = best_lag(ref, lv, 1, range(L1bs - F, L1bs + F + 1), cfg['max_corr_s'] * 3)
        if v2b > v2: v1, v2, L2 = v1b, v2b, L2b; print('%s：加長搜尋範圍重試（±%d 秒、比對 %d 秒）' % (name, cfg['coarse_range_s'] * 3, cfg['max_corr_s'] * 3), flush=True)
    res[name] = {'offset_s': round(-L2 * common.FRAME_S, 2), 'corr': round(v2, 3), 'coarse_corr': round(v1, 3), 'reliable': bool(how) or v2 >= cfg['min_corr'], **how}
    if cfg['drift_check'] and res[name]['reliable']:      # 多點量偏移、擬合時鐘漂移（2026-10-31 只回報；2026-11-11 改成擬合並修正）
        res[name]['drift'] = drift_fit(env(ref), env(lv), L2)
        if how and len([p for p in res[name]['drift']['points'] if p['corr'] >= cfg['min_corr']]) < 3:      # 整體音量不像（只收到一個人、有雜訊）→ 改用音節起伏量漂移
            d_ = drift_at(lo_.get('ref_lv', ref), lo_.get('lv', lv), lo_['offset_s']).get('drift')
            if d_:
                os_ = [p['offset_s'] for p in d_['points']] or [0.0]; d_.update(spread_s=round(max(os_) - min(os_), 3), ok=max(os_) - min(os_) <= cfg['drift_tol_s']); d_.setdefault('resid_rms_s', d_.get('resid_max_s', 0.0)); res[name]['drift'] = d_
    _d = pic_lag(cam); add_lag(res[name], _d)
    if _d: print('%s：聲音比畫面晚 %.3f 秒開始，偏移已換成畫面的' % (name, _d) if not REF_LAG else '%s：聲音與畫面的起點差（相對總混音）%+.3f 秒，偏移已換成畫面的' % (name, _d), flush=True)
    print(name, {k: v for k, v in res[name].items() if k != 'drift'}, flush=True)
    dr = res[name].get('drift')
    if dr:
        print('   漂移：%s' % '  '.join('%.0fs→%+.3f(%.2f)' % (p['rec_s'], p['offset_s'], p['corr']) for p in dr['points']), flush=True)
        if dr.get('apply'): print('   ✓ 修正漂移 %+.2f ppm（全片 %+.3f 秒），偏移截距 %.4f，用 %d 點，殘差最大 %.4f／均方根 %.4f 秒' % (
            dr['ppm'], dr['total_drift_s'], dr['offset_s'], dr['used'], dr['resid_max_s'], dr['resid_rms_s']), flush=True)
        elif not dr.get('ok', True): print('   ⚠ 有漂移（%.3f 秒）但沒修正：%s' % (dr.get('spread_s', 0), dr.get('why', '')), flush=True)
        else: print('   漂移：%s' % dr.get('why', '沒有明顯漂移'), flush=True)
    if not res[name]['reliable']:
        CANDS[name] = [dict(c, offset_s=round(c['offset_s'] + _d, 3)) for c in CANDS.get(name) or []]; top = sorted(lv)[int(len(lv) * 0.99)]      # 這支最大聲的地方
        if not CANDS[name] and res[name]['corr'] >= 0.1: CANDS[name] = [{'offset_s': res[name]['offset_s'], 'votes': 0, 'windows': 0, 'corr': res[name]['corr']}]      # 整條找沒有候選：至少把量到最像的位置列出來給人看
        settle(name, 'silent' if top < SILENT_DB else 'weak' if top < WEAK_DB else 'no_overlap')
_gs = {}
for (_f, _c, _s) in LV_USED: _gs.setdefault(_f, common.lv_gaps(spec, PROJ, _f, _c, _s))
for _f, _g in _gs.items():                                                          # 聲音的時間戳中間缺一段的檔：包絡已經把缺口補成靜音（位置照畫面的時間），但別的步驟解出來的聲音是接在一起的 → 告訴使用者
    if _g: print('⚠ ' + common.msg('audioq.gap') % (os.path.basename(_f), len(_g), sum(x[1] for x in _g), _g[0][0]), flush=True)
if main_res: res['main_audio'] = main_res
if CLOCK: res['automix_clock'] = CLOCK
# 相機時間碼（W8／盤點 3.5）：Sony 的 TC 在 rtmd／M01.XML／nrtm（common.media_tc）。各機 TC 起點差＝聲音量到的偏移差 → 判定「TC 有同步（jam）」；
# 有同步時，聲音對不上的機位改用 TC 推的偏移（以聲音可靠的機位為基準），寫入時標 sync_src='tc'。TC 沒同步（各台自由走）只回報、不用。
TCS = {n: None if common.stalled(os.path.join(md, c)) else common.media_tc(os.path.join(md, c), tools.get('ffprobe')) for n, c in cams.items()}
tc_info = {'cams': {n: {'tc': TCS[n]['tc'], 'src': TCS[n]['src']} for n in cams if TCS.get(n)}}
jam, err, fill = common.tc_jam({n: (res[n]['offset_s'] if res[n]['reliable'] and not res[n].get('manual') else None) for n in cams}, {n: common.tc_seconds(t) for n, t in TCS.items() if t})
tc_info.update(jammed=jam, max_err_s=None if err is None else round(err, 3))
if tc_info['cams']:
    print('相機時間碼：%s｜%s' % ('  '.join('%s %s(%s)' % (n, TCS[n]['tc'], TCS[n]['src']) for n in cams if TCS.get(n)),
          '聲音可靠的機位不到 2 台，無法判斷 TC 是否同步' if jam is None else ('各台 TC 有同步（與聲音對位差 %.3f 秒）' % err if jam else '各台 TC 沒有同步（差 %.0f 秒），只供參考' % err)), flush=True)
for n, o_ in fill.items():
    res[n]['tc_candidate_s'] = o_                                                   # stop91：時間碼推得的偏移只當「選項」，使用者選了「用時間碼」才用
    if res[n].get('want_tc'): res[n]['tc_offset_s'] = o_; print('   %s：聲音對不上，照你的選擇改用時間碼推得偏移 %+.3f 秒' % (n, o_), flush=True)
CT, DUR = {}, {}                                                                   # 後備排位要的：每支檔的拍攝時間與長度
def probe_(f):
    '''長度與拍攝時間；讀不到（ffprobe 卡住超過時限、回的不是 JSON）＝當成沒有，不讓整步失敗（以前 TimeoutExpired 直接冒出去）'''
    try: return common._cam_probe(os.path.join(md, f), 0, tools.get('ffprobe') or 'ffprobe')
    except Exception as e: print('（%s：讀不到長度與拍攝時間：%s）' % (os.path.basename(f), str(e)[-120:]), flush=True); return {'dur': 0, 'ctime': None}
for n, c in cams.items():
    i_ = probe_(c) if BAD or n in MORE_K or common.cam_more(spec['podcast']).get(c) else {'dur': 0, 'ctime': None}
    CT[c] = i_['ctime']; j_ = JOINS.get(c); DUR[c] = i_['dur'] if not j_ else j_['starts'][-1] + probe_(j_['parts'][-1])['dur']
for n in [n for n in BAD if BAD[n] not in UNREAD and not res[n].get('ignored') and res[n].get('tc_candidate_s') is not None]:      # 有可信的時間碼（各台 TC 有同步）→ 用 TC 推的偏移，標黃
    res[n]['tc_offset_s'] = res[n]['tc_candidate_s']; why_ = BAD.pop(n)
    if res[n].get('want_tc'): continue                                              # 使用者自己選的，不用再問
    res[n]['tc_auto'] = True
    print('⚠ 用時碼對齊（聲音對不上）：%s %s，改用時間碼推得偏移 %+.3f 秒' % (n, '影片沒有聲音軌' if res[n].get('no_audio') else '相關 %.2f < %.2f' % (res[n]['corr'], cfg['min_corr']), res[n]['tc_offset_s']), flush=True)
    unsure(n, cams[n], 'mid', 'tc', res[n]['tc_offset_s'], why_, CANDS.get(n))
GOT = {c: r_ for n, c in cams.items() for r_ in [res[n]['offset_s'] if res[n]['reliable'] else res[n].get('tc_offset_s')] if r_ is not None}
SPAN = (0.0, len(ref) * common.FRAME_S); PLACED = {}
for n, why_ in BAD.items():
    c = cams[n]; r = res[n]
    if why_ in UNREAD:                                                              # 讀不了＝沒有東西可排：原本的偏移不動
        if not r['ignored'] and (twin(n) == n or twin(n) not in UNSURE): unsure(n, c, 'none', None, None, why_)
        continue
    if c not in PLACED:                                                             # 兩個人共用一台只排一次；同一台的檔依檔名順序
        h_ = MORE_K[n]['of'] if n in MORE_K else c
        ch_ = [h_] + sorted((x['file'] for x in common.cam_more(spec['podcast']).get(h_, []) if x['file'] in cams.values()), key=str.lower)
        PLACED[c] = common.guess_pos(c, ch_, dict(GOT, **{x: PLACED[x][0] for x in ch_ if x in PLACED}), CT, DUR, SPAN)
    r['guess_s'], r['guess_by'] = (r['tc_candidate_s'], 'tc') if r.get('ignored') and r.get('tc_candidate_s') is not None else PLACED[c]; r['keep'] = bool(r.get('ignored'))
    if r.get('want_tc'): why_ = 'tc_unsynced'
    if not r.get('ignored') and (twin(n) == n or twin(n) not in UNSURE): unsure(n, c, 'none' if r['guess_by'] == 'head' else 'low', r['guess_by'], r['guess_s'], why_, CANDS.get(n))      # 同一支檔已經列過（twin）就不再列第二次
res['timecode'] = tc_info
for _k, _c in MORE_K.items():                                                      # ivp2：接進整串的續錄段＝主檔的結果往後挪它在整串裡的開頭秒（主檔沒量到就一起沒有）
    _j = JOINED_SEG.get(_c['file'])
    _h = next((res[n] for n, c in cams.items() if _j and c == _j['cam'] and n in res), None)
    if not _h: continue
    _at = dict(zip(_j['parts'], _j['starts']))[_c['file']]; _d = _h.get('drift') or {}
    res[_k] = {'offset_s': round(_h['offset_s'] - _at, 3), 'corr': _h.get('corr'), 'reliable': bool(_h.get('reliable')), 'from_join': True}
    if _d.get('apply'): res[_k]['drift'] = {'apply': True, 'offset_s': round(_d['offset_s'] - _at, 4), 'ppm': _d['ppm']}
    for _t in ('tc_offset_s', 'guess_s'):
        if _h.get(_t) is not None: res[_k][_t] = round(_h[_t] - _at, 3)
    print(_k, '聲音已接進整串（開頭在 %.2f 秒）：偏移 %+.2f 秒' % (_at, res[_k].get('guess_s', res[_k]['offset_s'])), flush=True)
def JM_(j):
    '''接好的整串旁邊那份紀錄（接縫有沒有聲音依據 heard、跟拍攝時間差多少 clock_diff_s）；讀不到＝空'''
    try: return common.load_json(j['file'] + '.json')
    except Exception: return {}
# fb-sync：接進整串的每一段，自己在基準裡對不對得上。整串的位置是「對得上的那幾段」定的；某一段自己對不上（那段時間總混音沒聲音／沒在錄，或這一段本身沒聲音），
# 它跟對得上的段之間的接縫又沒有聲音依據（全部設備都停過、直接相接）＝這一段的位置其實是猜的 → 標紅列待確認，自動切機位不用它。
# 以前一律跟著主檔算可靠：全景續錄的機頂麥沒開（或那支檔壞掉）時，來賓機的續錄排錯 9 秒也照用，清單上什麼都沒有。
def part_fit(lv, st, n, off, ref=None):
    '''整串包絡 lv 從第 st 格起的 n 格，放在基準 ref 的 off 秒（攝影機時間＝錄音機時間＋off）附近像不像：回 (夠像的 40 秒窗數, 最高相關)'''
    import numpy as np
    r, c = common.am_hp(REF0 if ref is None else ref), common.am_hp(lv); W = int(40 / common.FRAME_S); S = int(0.5 / common.FRAME_S); o = int(round(off / common.FRAME_S)); good, top = 0, -1.0
    for t0 in range(st, max(st + 1, st + n - W // 2), W):
        t1 = min(st + n, len(c), t0 + W); best = -1.0
        for L in range(-S, S + 1):
            a, b = max(t0, o - L), min(t1, len(r) + o - L)                              # 基準的格＝整串的格 − o ＋ L，要落在基準裡
            if b - a < 200: continue                                                    # 重疊不到 4 秒：沒得比
            x, y = c[a:b], r[a - o + L:b - o + L]
            if x.std() < common.LOC['min_std'] or y.std() < common.LOC['min_std']: continue      # 其中一邊這段沒聲音
            best = max(best, float(np.corrcoef(x, y)[0, 1]))
        good += best >= 0.3; top = max(top, best)
    return good, top
REF0 = levels('main', _base) if HOLES else ref                                      # 依據只看原本的總混音：補上去的就是這些相機自己的聲音，拿來驗自己一定會過
def in_hole(a, b):
    '''錄音機時間 a～b 秒有一半以上是補上的（這段的聲音就是分軌）'''
    return b > a and sum(max(0.0, min(b, y) - max(a, x)) for x, y, _w in HOLES) >= 0.5 * (b - a)
def peers_agree(_cam, _lv, st, n, off):
    '''總混音那段沒聲音：改跟其他人的分軌比（不含這台相機自己的）。對得上、或那段只有這台在收音＝畫面跟補上的聲音對得準；別台有聲音卻對不上＝False'''
    own = {os.path.normcase(os.path.abspath(x)) for x in [cam_audio(_cam), os.path.join(md, _cam)]}; heard = False; a = int(round(st - off / common.FRAME_S))
    for sp in common.get_path(spec, 'podcast.speakers', []) or []:
        f_ = (sp.get('audio') or {}).get('file')
        if not f_ or os.path.normcase(os.path.abspath(f_)) in own: continue
        q = common.spk_audio(spec, PROJ, sp, ff); lv2 = levels('trk', q['file'], q.get('stream'), q.get('channel'))
        if sum(x > SILENT_DB for x in lv2[max(0, a):max(0, a + n)]) < 200: continue
        g, t = part_fit(_lv, st, n, off, lv2); heard = True
        if g >= 2 or t >= 0.45: return True
    return not heard
def main_silent_parts():
    '''總混音那台自己也有一段沒聲音、跟前後段的接縫又沒有依據：那段的聲音現在是別台補的，畫面位置是猜的＝嘴型可能對不上 → 標紅，自動切機位不用它（以前那段沒有聲音，看不出來）'''
    cam, j = common._fill_cam(spec)
    if not j or not HOLES: return
    k0 = next((n for n, c in cams.items() if c == cam and n in res), None); o = (res.get(k0) or {}).get('offset_s') or 0.0
    st = list(j['starts']); en = [s - max(0.0, g) for s, g in zip(st[1:], j['gaps'])] + [len(REF0) * common.FRAME_S]; mute = [in_hole(a - o, b - o) for a, b in zip(st, en)]
    hd = list(JM_(j).get('heard') or []); hd += [False] * (len(st) - 1 - len(hd)); grp = [0]
    for h in hd: grp.append(grp[-1] if h else grp[-1] + 1)
    for i, f_ in enumerate(j['parts']):
        k = k0 if i == 0 else next((k for k, c in MORE_K.items() if c['file'] == f_), None)
        if not mute[i] or any(not mute[q] for q in range(len(grp)) if grp[q] == grp[i]) or not k or k in UNSURE or not res.get(k): continue
        fx_ = fix_of(k)
        if fx_ and FIX[k]['mode'] == 'accept': continue
        NAMES.setdefault(k, k); unsure(k, f_, 'low', 'name', res[k].get('offset_s'), 'silent'); UNSURE[k]['joined'] = True
def part_check(_cam, _j):
    '''一台接好的整串：每一段各自驗一次，位置沒有聲音依據的列待確認'''
    _n = next((n for n, c in cams.items() if c == _cam and n in res), None); _h = res.get(_n) or {}
    if not _n or not _h.get('reliable') or _h.get('manual') or _h.get('same_file') or len(_j['parts']) < 2: return
    try: _lv = levels('cam', cam_audio(_cam), 0, _h.get('channel'))
    except Exception: return
    _o = _h['offset_s'] - (_h.get('av_lag_s') or 0); _st = [int(round(x / common.FRAME_S)) for x in _j['starts']] + [len(_lv)]
    _ln = [max(0, (_st[i + 1] - _st[i]) - int(round(max(0.0, g) / common.FRAME_S))) for i, g in enumerate(list(_j['gaps']) + [0.0])]      # 每段自己的長度（不含後面的空檔）
    _fit = [part_fit(_lv, _st[i], _ln[i], _o) for i in range(len(_j['parts']))]; _ok = [g >= 2 or t >= 0.45 for g, t in _fit]
    for i in [i for i, k in enumerate(_ok) if not k and _ln[i] >= 200]:                  # 固定窗沒過：這一段單獨整條找，找到的位置就是預期的那裡也算（跟主檔量測用同一個判準）
        lo_ = common.env_locate(REF0, _lv[_st[i]:_st[i] + _ln[i]])
        _ok[i] = bool(lo_['reliable']) and abs(lo_['offset_s'] - (_o - _st[i] * common.FRAME_S)) <= 0.5
    _hd = list(JM_(_j).get('heard') or []); _hd += [False] * (len(_j['parts']) - 1 - len(_hd)); _grp = [0]
    for i in range(1, len(_j['parts'])): _grp.append(_grp[-1] if _hd[i - 1] else _grp[-1] + 1)      # 接縫有聲音依據的幾段算同一組
    for i, f_ in enumerate(_j['parts']):
        if any(_ok[q] for q in range(len(_grp)) if _grp[q] == _grp[i]): continue                  # 這一組有一段自己對得上＝整組的位置有依據
        _k = _n if i == 0 else next((k for k, c in MORE_K.items() if c['file'] == f_), None); r = res.get(_k)
        if not _k or not r or _k in UNSURE or not r.get('reliable'): continue
        _seg = sorted(_lv[_st[i]:_st[i] + _ln[i]]) or [-120.0]; _top = _seg[int(len(_seg) * 0.99)]; fx_ = fix_of(_k); NAMES.setdefault(_k, _k)
        print('%s：這一段自己在總混音裡對不上（最高相關 %.2f），跟前後段的接縫也沒有聲音依據' % (NAMES[_k], _fit[i][1]), flush=True)
        if fx_ and fx_['mode'] == 'ignore': r.update(reliable=False, ignored=True, guess_s=r['offset_s'], guess_by='name'); continue
        if fx_ and FIX[_k]['mode'] == 'accept': continue                                        # 使用者看過、說位置是對的
        if fx_ and fx_['mode'] == 'offset': print('→ %s：這一段的聲音已經接進整串，畫面跟著聲音走，手動偏移沒有套用' % NAMES[_k], flush=True)
        _a = _st[i] * common.FRAME_S - _o
        if in_hole(_a, _a + _ln[i] * common.FRAME_S) and _top >= WEAK_DB:                         # 77-g2：那段的聲音就是分軌補的，畫面跟著自己的聲音走＝嘴型對得準 → 照用（標紅的話那幾段會整段黑畫面），標黃請使用者看；跟別人的分軌對不起來＝兩人說話的先後是猜的，照實說
            unsure(_k, f_, 'mid', 'audio', r['offset_s'], 'main_gap' if peers_agree(_cam, _lv, _st[i], _ln[i], _o) else 'main_gap_guess'); UNSURE[_k]['joined'] = True; continue
        unsure(_k, f_, 'low', 'name', r['offset_s'], 'silent' if _top < SILENT_DB else 'weak' if _top < WEAK_DB else 'no_overlap'); UNSURE[_k]['joined'] = True      # joined＝聲音已接進整串：手動偏移不會套用（介面可據此收起那兩個選項）
for _cam, _j in JOINS.items():
    try: part_check(_cam, _j)
    except Exception as e: print('（%s：各段的位置沒驗到：%s）' % (os.path.basename(_cam), str(e)[-160:]), flush=True)      # 這是多一道檢查，出錯不能拖垮整步
try: main_silent_parts()
except Exception as e: print('（總混音沒聲音的段落沒驗到：%s）' % str(e)[-160:], flush=True)
# -77 g1（A4）：錄音中間漏掉一段樣本 → 那一點前後，畫面跟聲音差一截。只提醒，不改位置。
# 偏移（相機時間−總混音時間）在那之後變大＝總混音那台漏了；變小＝這支相機漏了。接好的整串在接縫上的跳動不算（接縫另有檢查）。
# 基準用沒補過的總混音（REF0）：補上去的是相機自己的聲音，不能拿來驗自己（77-g2）。
def jump_check():
    G = []; seen = set()
    for n, c in cams.items():
        r = res.get(n) or {}
        if c in seen or not r.get('reliable') or r.get('manual') or r.get('same_file') or r.get('no_audio'): continue
        seen.add(c); o = r['offset_s'] - (r.get('av_lag_s') or 0); j = common.lv_jump(REF0, levels('cam', cam_audio(c), 0, r.get('channel')), o)
        if not j or any(j['span'][0] - 1 <= x - o <= j['span'][1] + 1 for x in (JOINS.get(c) or {}).get('starts', [])[1:]): continue
        r['jump'] = dict(j, wrong='before' if abs(o - j['after']) < abs(o - j['before']) else 'after', lost='main' if j['jump_s'] > 0 else 'camera')
        g = next((g for g in G if j['jump_s'] > 0 and g[0]['lost'] == 'main' and g[0]['wrong'] == r['jump']['wrong'] and abs(g[0]['rec_s'] - j['rec_s']) <= 40 and abs(g[0]['jump_s'] - j['jump_s']) <= 0.15), None)
        if g: g[1].append(os.path.basename(c))
        else: G.append((r['jump'], [os.path.basename(c)]))
    for j, fs in G:
        t = int(j['rec_s']); who = common.msg('syncq.main') if j['lost'] == 'main' else fs[0]
        print('⚠ ' + common.msg('audioq.jump.' + j['wrong']).replace('{who}', who).replace('{t}', '%d:%02d' % (t // 60, t % 60)).replace('{d}', '%.1f' % abs(j['jump_s'])).replace('{cams}', '、'.join(fs)), flush=True)
try: jump_check()
except Exception as e: print('（漏錄檢查沒做成：%s）' % str(e)[-160:], flush=True)      # 多一道提醒，出錯不能拖垮整步
# 77-丁：聲音量到的位置跟拍攝時間說的不一樣 → 聽聲音的，標黃請使用者看一眼（差多少在 av_sync.json 的 clock_diff_s）。
# 只比「有聲音依據」的：所有設備都停過、直接相接的接縫本來就跟時鐘不同，不算矛盾。
JM = {c: JM_(j) for c, j in JOINS.items()}
SOLID = not common.get_path(spec, 'podcast.audio_joins') and all(all(m.get('heard') or [False]) for m in JM.values())      # 基準的時間軸沒有直接相接的地方
for _k, _c in MORE_K.items():
    r = res.get(_k) or {}; h_ = next((n for n, c in cams.items() if c == _c['of']), None); d_ = None
    if _k in UNSURE or not r.get('reliable') or r.get('manual') or not h_ or not res[h_].get('reliable') or res[h_].get('manual'): continue      # 已經標紅（位置沒有聲音依據）的不再用黃色蓋掉
    if r.get('from_join'):
        d_ = dict(zip(JOINED_SEG[_c['file']]['parts'][1:], JM[_c['of']].get('clock_diff_s') or [])).get(_c['file'])
    elif SOLID and CT.get(_c['file']) and CT.get(_c['of']):
        d_ = (res[h_]['offset_s'] - r['offset_s']) - (CT[_c['file']] - CT[_c['of']]).total_seconds()
    if d_ is None or abs(d_) <= common.CAM_SEAM['clock_tol_s']: continue
    r['clock_diff_s'] = round(d_, 1); f_ = fix_of(_k); NAMES.setdefault(_k, _k)
    if f_ and f_['mode'] == 'ignore': r.update(reliable=False, ignored=True, guess_s=r['offset_s']); continue
    if f_ and f_['mode'] == 'offset' and (not r.get('from_join') or FIX[_k]['mode'] == 'accept'):
        if FIX[_k]['mode'] == 'offset': r.update(offset_s=round(float(f_['offset_s']), 3), manual=True); r.pop('drift', None)
        continue
    if f_ and f_['mode'] == 'offset': print('→ %s：這一段的聲音已經接進整串，畫面跟著聲音走，手動偏移沒有套用' % _k, flush=True)
    unsure(_k, _c['file'], 'mid', 'audio', r['offset_s'], 'clock_reset' if common.clock_off(d_, CT.get(_c['file']), CT.get(_c['of'])) else 'clock_conflict', diff=d_)
    if r.get('from_join'): UNSURE[_k]['joined'] = True
# 77-6：同一台中途換設定（解析度／幀率跟前一段不同）接上的續錄＝標黃請使用者看一眼；位置照聲音的，照用。確認過（sync_fix 有決定）就不再問。
_cm = common.cam_more(spec.get('podcast') or {})
for _k, _c in MORE_K.items():
    r = res.get(_k) or {}
    if _k in UNSURE or fix_of(_k) or not r.get('reliable') or r.get('manual'): continue
    _ps = [_c['of']] + sorted((x['file'] for x in _cm.get(_c['of'], [])), key=str.lower)
    _prev = _ps[_ps.index(_c['file']) - 1] if _c['file'] in _ps[1:] else _c['of']
    if not any(common.stalled(os.path.join(md, x)) for x in (_prev, _c['file'])) and common.cam_format_changed(os.path.join(md, _prev), os.path.join(md, _c['file']), tools.get('ffprobe') or 'ffprobe'):
        NAMES.setdefault(_k, _k); unsure(_k, _c['file'], 'mid', 'audio', r['offset_s'], 'format_change')
# who104（作者裁示）：漂移整集累積 ≥ 1 格 → 問使用者要不要修（修＝素材切成 N 段、FCP 多機位角度也會被切開；不切＝整段保留）。
#   不停流程：先照 drift_check（預設修正）跑完；問題寫進 av_sync.json 的 drift_ask，run_pipeline 掛到步驟上、外殼在頂列任務區問。
#   已回答過（podcast.sync.drift_ask＝false，專案或 HOME 習慣檔「以後都這樣」）就不問。
if cfg['drift_check'] and cfg.get('drift_ask', True) is not False:
    _full = len(ref) * common.FRAME_S; _ask = []
    for n_, r_ in res.items():
        d_ = (r_ or {}).get('drift') if isinstance(r_, dict) else None
        if not d_ or not d_.get('apply') or not d_.get('ppm') or r_.get('from_join'): continue
        ppm_ = abs(float(d_['ppm'])); tot = ppm_ * 1e-6 * _full
        _ask.append({'key': n_, 'name': os.path.basename(FREE[n_]) if n_ in FREE else n_, 'ppm': round(float(d_['ppm']), 2), 'min_per_frame': round(1.0 / FPS / (ppm_ * 1e-6) / 60, 1), 'total_s': round(tot, 3),
                     'frames': round(tot * FPS, 1), 'chunks': int(math.ceil(_full / common.drift_chunk_s(ppm_, FPS)))})
    if _ask: res['drift_ask'] = _ask; print('漂移：' + '、'.join('%s 每 %.0f 分鐘偏 1 格（整集 %.2f 秒）' % (a['name'], a['min_per_frame'], a['total_s']) for a in _ask) + '——已先修正，頂列會問你要不要切', flush=True)
for _k, _u in UNSURE.items():
    if (res.get(_k) or {}).get('tc_candidate_s') is not None: _u['tc_offset_s'] = res[_k]['tc_candidate_s']      # 有可信的時間碼：清單的〔用時間碼〕能按
if UNSURE: res['sync_unsure'] = UNSURE
for _k in [k for k in FIX if k in cams or k in MORE_K]:
    f_, r = fix_of(_k), res.get(_k) or {}
    if f_ and f_['mode'] == 'offset' and r.get('reliable') and not r.get('manual') and r.get('offset_s') is not None: unused(_k, NAMES.get(_k, _k), float(f_['offset_s']), float(r['offset_s']))
check_join()
common.save_json(os.path.join(T, 'av_sync.json'), res, ensure_ascii=False, indent=1)
if '--write' in args:
    pj = os.path.join(PROJ, 'project.json'); P = common.load_json(pj)
    _s0, _p0 = sound_at(P, True), places(P); common.move_undo(PROJ, json.dumps([_s0, _p0], sort_keys=True)); _st0 = float(P['podcast'].get('start_s') or 0)
    common.cam_join(P, PROJ, lambda m: None)                      # ivp2：把接好的相機聲音寫進專案（素材沒變不重接）
    if TRK_OFF:                                           # syncfix：不同機器的麥（指定了主混音）
        sa = {sp['name']: sp.get('audio') or {} for sp in spec['podcast']['speakers']}
        for sp in P['podcast']['speakers']:
            n_ = sa.get(sp['name'])
            if not n_ or not any(n_ is a for a, _, _ in TRK_OFF): continue
            for k_ in ('offset_s', 'drift_ppm'):
                if k_ in n_: sp['audio'][k_] = n_[k_]
                else: sp['audio'].pop(k_, None)
    if main_res and main_res['reliable']: P['podcast']['main_audio']['offset_s'] = main_res['offset_s']
    if CLOCK is not None:                                 # mix90：各收音來源的偏移／漂移與主時鐘
        P['podcast']['main_audio']['clock'] = spec['podcast']['main_audio']['clock']
        sa = {sp['name']: sp.get('audio') or {} for sp in spec['podcast']['speakers']}
        for sp in P['podcast']['speakers']:
            a_ = sp.get('audio') or {}; n_ = sa.get(sp['name']) or {}
            for k_ in ('offset_s', 'drift_ppm'):
                if k_ in n_: a_[k_] = n_[k_]
                else: a_.pop(k_, None)
    def sync_of(r):                       # (偏移, 漂移率)：漂移可靠就用擬合截距＋漂移率，否則照舊（漂移率 0）
        d = r.get('drift') or {}
        return (d['offset_s'], d['ppm']) if d.get('apply') else (r['offset_s'], 0.0)
    by_cam = {}
    def put(d, r, ok, dk, f):             # 一支攝影機檔的結果寫回 d（講話者／wide／cameras[] 那一筆）
        if r.get('reliable'):
            d[ok], ppm = sync_of(r); by_cam[f] = (d[ok], ppm); d.pop('sync_src', None)
            if ppm or dk in d: d[dk] = ppm                                         # 沒漂移的舊專案不多寫欄位
        elif r.get('tc_offset_s') is not None: d[ok] = r['tc_offset_s']; d['sync_src'] = 'tc'; by_cam[f] = (d[ok], 0.0)      # 聲音對不上、TC 有同步 → 用時間碼推的偏移（W8）
        elif r.get('keep') and d.get(ok) and d.get('sync_src') != 'guess':       # upchk：忽略的這台原本有量到或手動填的位置（-76 的「忽略」＝維持原值）→ 不換成後備排的；原點移了下面一起跟著移
            d['sync_src'] = 'kept'; r['guess_s'] = None
        elif r.get('guess_s') is not None:                                         # 77-甲：後備排的
            d[ok] = r['guess_s']; d['sync_src'] = 'guess'
            if dk in d: d[dk] = 0.0
        elif r.get('unreadable') and r.get('ignored'): d['sync_src'] = 'guess'       # 讀不了又被忽略：清單不再問，但自動化仍不能用
    for sp in P['podcast']['speakers']: put(sp, res.get(sp['name']) or {}, 'camera_offset_s', 'camera_drift_ppm', sp.get('camera'))
    if res.get('wide'): put(P['podcast']['wide'], res['wide'], 'offset_s', 'drift_ppm', P['podcast']['wide'].get('camera'))
    for _k, _c in MORE_K.items():                        # who104 #8：續錄檔的偏移／漂移寫回 cameras[] 那一筆
        tgt = next((c for c in P['podcast'].get('cameras') or [] if isinstance(c, dict) and c.get('role') == 'more' and c.get('file') == _c['file']), None)
        if tgt: put(tgt, res.get(_k) or {}, 'offset_s', 'drift_ppm', tgt['file'])
    for _k, _f in FREE.items():                          # 沒有指定講話者的相機：寫回 cameras[] 那一筆，之後就跟其他機位一樣上時間軸（common.cam_groups）
        tgt = next((c for c in P['podcast'].get('cameras') or [] if isinstance(c, dict) and not c.get('role') and c.get('file') == _f), None)
        if tgt is None: continue
        put(tgt, res.get(_k) or {}, 'offset_s', 'drift_ppm', _f)
        if tgt.get('offset_s') is not None: print(common.msg('syncq.freeOn') % os.path.basename(_f), flush=True)
    if UNSURE: P['podcast']['sync_unsure'] = UNSURE
    else: P['podcast'].pop('sync_unsure', None)
    for k_ in [k for k, f in (P['podcast'].get('sync_fix') or {}).items() if isinstance(f, dict) and f.get('mode') == 'ignore' and (res.get(k) or {}).get('reliable') and k in list(cams) + list(MORE_K)]:
        P['podcast']['sync_fix'].pop(k_); print('%s：聲音現在對得上，之前選的「忽略」取消' % NAMES.get(k_, k_), flush=True)
    for c in P['podcast'].get('cameras') or []:          # 「人物對應」清單跟著同一台的偏移／漂移（cam_assign 換人時從這裡帶）
        if isinstance(c, dict) and c.get('file') in by_cam:
            o, ppm = by_cam[c['file']]
            if ppm or 'drift_ppm' in c:                    # 沒漂移＝跟以前一樣不動這份清單
                c['drift_ppm'] = ppm
                if c.get('offset_s') is not None: c['offset_s'] = o
    for k_, f_ in (P['podcast'].get('sync_fix') or {}).items():      # 使用者決定的偏移也換成新的時間軸，下次重跑才不會又移一次
        if not isinstance(f_, dict) or not isinstance(f_.get('offset_s'), (int, float)): continue
        if k_ == 'main_audio': f_['offset_s'] = main_res['offset_s'] if main_res and main_res.get('manual') else f_['offset_s']
        elif k_.startswith('src:') and (CLOCK is not None or main_res and main_res['reliable']): f_['offset_s'] = next((float(sp['audio'].get('offset_s') or 0) for sp in P['podcast']['speakers'] if sp['name'] == k_[4:].split('、')[0] and sp.get('audio')), f_['offset_s'])
        elif k_ in FIX: f_['offset_s'] = FIX[k_]['offset_s']
    _s1 = sound_at(P); OD = origin_shift(_p0, places(P), sound_map(_s0, _s1)[0])
    if OD:                                                # 原點移了：這次沒有重新量的（讀不了的檔、還沒指定給人的機位）也要跟著
        for d_, k_, f_ in [(sp, 'camera_offset_s', sp.get('camera')) for sp in P['podcast']['speakers']] + [(P['podcast'].get('wide') or {}, 'offset_s', (P['podcast'].get('wide') or {}).get('camera'))] + [(c, 'offset_s', c.get('file')) for c in P['podcast'].get('cameras') or [] if isinstance(c, dict)]:
            if d_.get(k_) is None or not f_: continue
            r_ = [res.get(n) or {} for n, c in list(cams.items()) + [(q, c['file']) for q, c in MORE_K.items()] if c == f_]
            own_ = next((x[q] for x, q in [(sp, 'camera_offset_s') for sp in P['podcast']['speakers']] + [(P['podcast'].get('wide') or {}, 'offset_s')] if x is not d_ and x.get('camera') == f_ and x.get(q) is not None), None)
            if 'camera' not in d_ and d_.get('role') != 'more' and own_ is not None: d_[k_] = own_      # 人物對應清單跟著用它的那個人
            elif not any(r.get('reliable') or r.get('tc_offset_s') is not None or r.get('guess_s') is not None for r in r_): d_[k_] = round(float(d_[k_]) - OD, 3)
        done_ = [n for a, _, _ in TRK_OFF for n in mic_names(a).split('、')]
        for sp in P['podcast']['speakers']:
            if CLOCK is None and (sp.get('audio') or {}).get('file') and sp['name'] not in done_: sp['audio']['offset_s'] = round(float(sp['audio'].get('offset_s') or 0) - OD, 5)
    write_start(P)
    for c in common.free_cams(P['podcast']):             # 時間軸開頭照舊由講話者的相機、全景與總混音決定；這台更早開錄的那段不在時間軸上，要說
        h_ = float(c.get('offset_s') or 0) + float(P['podcast']['start_s'])
        if h_ >= 5 and c.get('sync_src') != 'guess': print('⚠ ' + common.msg('syncq.freeHead') % (os.path.basename(c['file']), common.dur_text(h_)), flush=True)
    if OD: print('時間軸的原點移了 %+.3f 秒：手動剪口、換機位、接點微調一起跟著移' % OD, flush=True)
    n_, SEAM, there_ = common.move_manual(PROJ, P, OD, OD - (P['podcast']['start_s'] - _st0), _s0['src'].get('main'), _s1['src'].get('main'), json.dumps([_s1, places(P)], sort_keys=True))
    if SEAM:                                              # 77fix7：總混音是續錄相機的聲音、接縫換了位置
        print('續錄接縫的位置變了：看畫面剪的剪口、換機位、剪刀、接點微調照所在的那支檔移', flush=True); stale_cleanup('接縫的位置變了')
        print('retimed=1 cuts_unmoved=%d' % n_, flush=True)                # run_pipeline 讀這行：重套剪輯、任務列提醒
        if n_: print('⚠ ' + common.msg('retime.cutsUnmoved').replace('{n}', str(n_)), flush=True)
    for r_ in P['podcast'].get('cam_joins') or []: r_.pop('was', None)      # 手動的移完了，舊排法用不到了
    write_time_map(_s0, _s1, P, 0.0 if there_ else OD, None if there_ else SEAM)      # there_＝檔案早就在新位置，只有 project.json 換回舊的
    common.seam_note_done(P); common.save_json(pj, P, ensure_ascii=False, indent=1); common.move_done(PROJ); print('已寫入 project.json')
