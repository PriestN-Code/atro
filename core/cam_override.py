"""預覽頁按 1～9 換機位的寫回（2026-11-03）：把「最終時間軸 a～b 秒改用某台機位」記到 project.json 的 talk.apply.overrides，
再由 apply_cuts.py 套用（它的第 4 步就是讀這個清單）。
python -I core\\cam_override.py --project <專案> --a 12.3 --b 15.8 --cam 講話者1   （cam 用 wide 或講話者名）
python -I core\\cam_override.py --project <專案> --undo                              （拿掉最後一筆）
python -I core\\cam_override.py --project <專案> --list
輸出一行 JSON {ok, overrides, count}
錄音機秒錨定（2026-11-10 稽核 #3）：--a／--b 仍是「目前時間軸秒」，寫入前用目前的 final 剪輯清單（每段 src_s）換成錄音機秒，
存成 {src_a, src_b, cam, seam}；apply_cuts 套用時再換回時間軸，前面再剪／加回不會錯位。舊格式 [時間軸起, 止, 機位] 在下次寫入時一次轉換；換算不到的照舊格式留著。

手動寫 project.json 的入口（2026-12-05 從 cam_assign.py 搬來；呼叫端 desktop/main.js 的 cam_set／cam_frame／cam_color／media_append*）：
手動：--set '{"講話者1":"B.MP4"}'（講話者→攝影機，舊格式）或 --set '{"B.MP4":["講話者1"],"A.MP4":["講話者2","講話者3"]}'
      （攝影機→講話者清單，「人物對應」勾選用；沒列到的講話者＝沒有特寫）。同一台共用 camera_offset_s。
輸入：podcast.speakers[].{audio.file, camera, camera_offset_s}、podcast.wide.camera、media.dir、talk/lv_<講話者>.json（沒有就算）
輸出：talk/cam_assign.json {scores, current, best, margin, changed, reliable}；stdout 一行 JSON 摘要。
拖素材到軌道（2026-11-04 作者：空白專案時間軸要能從素材庫拖檔案到對應格式的軌道）：
      --set-track '{"role":"wide|cam|audio|mix","speaker":"講話者1","file":"<路徑>"}'
        wide＝podcast.wide.camera、cam＝該講者的 camera、audio＝該講者的 audio.file、mix＝podcast.main_audio.file；
        講者不存在就新增（名稱「講話者N」）；攝影機在 media.dir 裡存相對路徑，其餘存完整路徑（資料夾外的檔記到 media.extra 讓素材庫列出）。
        同一支影片只能有一個角色（放到別軌會從原本的軌拿掉）。
        影像軌 JSON 加 "with_audio": true（時間軸拖影片用）：講者沒有收音→同一支影片當收音；全景沒有主混音→當主混音（影片要有聲音串流）。聲音軌也接受有聲音的影片。
      --add-speaker '講話者3'：新增一位講者（camera／audio 空，時間軸出現空軌）；名稱重複就報錯，空字串自動取「講話者N」。
      --clear-track '{"role":"wide|cam|audio|mix","speaker":"講話者1"}'：刪除軌道＝清掉來源（cam 清這台攝影機、共用的講者一起清；
        講者沒有攝影機也沒有收音就整位刪除）；輸出 cleared＝[{role, speaker, file}]（復原＝逐筆 --set-track 回去）。
      --append-plan '["<檔>",…]'／--append '[{"file":"<檔>","of":"<第一段>"}]'（ivp4）：接在這一場後面（只加續錄段、其他指定原樣；標記從影音對齊重跑）。
      --add-media '["<資料夾或檔案>",…]'：加入素材。只有「資料夾」才會設成 media.dir（media.dir 空著時，第一個資料夾）；
        「檔案」一律只記到 media.extra，media.dir 維持原樣（空就空）——開啟單一檔案不可把整個資料夾列進來（2026-11-04 BUG）。
        其他資料夾裡的影音檔逐一記到 media.extra。只加入清單，不自動配軌（使用者自己拖）。"""
import json, os, re, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
PROJ, args = common.parse_project()
def opt(name, default=None): return args[args.index(name) + 1] if name in args else default


def set_roles(pc, m, off_by_cam):
    """who104：「人物對應」每台攝影機的用途。m＝{攝影機檔: [講話者…]｜'wide'｜'unused'}；'wide' 可以好幾支，第一支＝主全景（自動切換用），
    其餘記在 podcast.cameras[] role='wide'（備用全景：目前自動切換不用，可隨時改成主全景）；'unused' 記 role='unused'（不放進剪輯、自動判斷不算它）。
    m 沒提到目前的全景＝全景不變（舊呼叫只送特寫機）。回傳 (全景有沒有換, 用途有沒有變)。偏移／漂移跟著檔走（同一台換用途不用重量）。"""
    wides = [c for c, v in m.items() if v == 'wide']; unused = [c for c, v in m.items() if v == 'unused']; brolls = [c for c, v in m.items() if v == 'broll']   # who104 #3：B-roll（不對時、不切機位，交棒放 bin）
    mores = {c: v['more_of'] for c, v in m.items() if isinstance(v, dict) and v.get('more_of') and v['more_of'] != c}   # who104 #8：這支是哪台的續錄（同一台中途停錄又續錄）
    w0 = (pc.get('wide') or {}).get('camera') or ''
    new_w = wides[0] if wides else ('' if w0 in m else w0)
    dr = {}
    for c in pc.get('cameras') or []:
        if isinstance(c, dict) and c.get('file') and c.get('drift_ppm'): dr[c['file']] = float(c['drift_ppm'])
    for s in pc.get('speakers') or []:
        if s.get('camera') and s.get('camera_drift_ppm'): dr[s['camera']] = float(s['camera_drift_ppm'])
    if w0 and (pc.get('wide') or {}).get('drift_ppm'): dr[w0] = float(pc['wide']['drift_ppm'])
    def ent(f, role=''):
        o = off_by_cam.get(f); e = {'file': f, 'offset_s': o}
        if dr.get(f): e['drift_ppm'] = dr[f]
        if role: e['role'] = role
        return e
    def snap(): return json.dumps([pc.get('wide'), sorted((c if isinstance(c, dict) else {'file': c} for c in pc.get('cameras') or []), key=lambda c: str(c.get('file')))], ensure_ascii=False, sort_keys=True)   # 不看順序
    before = snap()
    wide_changed = new_w != w0
    if wide_changed:
        pc['wide'] = dict({'camera': new_w, 'offset_s': float(off_by_cam.get(new_w) or 0.0)}, **({'drift_ppm': dr[new_w]} if new_w and dr.get(new_w) else {}))
    roled = set(wides) | set(unused) | set(brolls) | set(mores)
    cams = [c for c in pc.get('cameras') or [] if (c.get('file') if isinstance(c, dict) else c) not in roled and (c.get('file') if isinstance(c, dict) else c) != new_w]
    cams = [c for c in cams if not (common.cam_role(c) and c.get('file') in m)]          # 這次改成特寫的備用全景／不使用：拿掉舊標記
    for f, v in m.items():                                                         # 改成特寫的（含原本的全景、原本不使用的）：先記進特寫機清單，apply_map 再配人
        if isinstance(v, list) and f != new_w and not any((c.get('file') if isinstance(c, dict) else c) == f for c in cams): cams.append(ent(f))
    cams += [ent(f, 'wide') for f in wides[1:]] + [ent(f, 'unused') for f in unused if f != new_w] + [ent(f, 'broll') for f in brolls if f != new_w] + [dict(ent(f, 'more'), of=o) for f, o in mores.items() if f != new_w]
    if w0 and w0 != new_w and w0 not in m: cams.append(ent(w0, 'unused'))        # 保險：舊全景不會憑空消失
    pc['cameras'] = cams
    for s in pc.get('speakers') or []:                                             # 拍誰：改成全景／不使用的那台不再是誰的特寫
        if s.get('camera') and (s['camera'] in roled or s['camera'] == new_w): s['camera'] = ''; s['camera_offset_s'] = 0.0; s.pop('camera_drift_ppm', None)
    return wide_changed, before != snap()


VEXT = ('.mp4', '.mov', '.mxf', '.mts', '.m4v'); AEXT = ('.wav', '.mp3', '.m4a', '.flac', '.aif', '.aiff', '.aac', '.ogg')   # 跟 new_project.py 一致


def _fw(x): return str(x or '').replace('\\', '/').rstrip('/')


def _same(a, b): return _fw(a).lower() == _fw(b).lower()


def _layout(f):                                                       # 檔案裡每條音軌各幾聲道；讀不到＝None
    try:
        import subprocess
        r = subprocess.run([common.load_tools().get('ffprobe', 'ffprobe'), '-v', 'error', '-select_streams', 'a', '-show_entries', 'stream=channels', '-of', 'csv=p=0', f], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=20)
        return [int(x.strip(',')) for x in (r.stdout or '').split() if x.strip(',').isdigit()] or None
    except Exception: return None


def snd_pick(old, f, full=lambda x: x):
    """收音要用檔案裡的哪一軌：{stream, channel}。換了檔＝同一種格式的另一份（降噪、重新混音）沿用原本的軌，格式不同就用整支
    （以前一律沿用：三聲道檔的第 2 聲道換成單聲道檔＝那一位整段沒聲音；相機第 2 條音軌換成 wav＝讀不到）。原本的檔已清掉（刪軌）＝那一軌在新檔裡有才沿用。"""
    keep = {k: old[k] for k in ('stream', 'channel') if (old or {}).get(k) is not None}
    if not keep or _same(old.get('file'), f): return keep
    new = _layout(full(f)); was = _layout(full(old['file'])) if old.get('file') else None; st = int(keep.get('stream') or 0)
    if not str(f).lower().endswith(VEXT) and not st: keep.pop('stream', None)
    return keep if new and (new == was if was else st < len(new) and int(keep.get('channel') or 0) < new[st]) else {}


def _mdir(P):
    d = (P.get('media') or {}).get('dir') or ''
    return (d.get(common.platform_key()) or '') if isinstance(d, dict) else d


def _out(o): print(json.dumps(o, ensure_ascii=False)); sys.exit(0)

REUSE_MIN_CORR = 0.6                                                 # colfix：新舊音檔「是同一段錄音」的門檻（同 av_sync 攝影機對時的 min_corr）


def reuse_offset(old, new):
    """colfix（同事回報：換音檔後全部要重算）：新音檔先對舊音檔——同一段錄音的另一個版本（重新混音、降噪、裁過頭尾）就量出差幾秒，
    對時、逐字稿、剪輯全部沿用。old／new＝(檔, 聲道, stream)。新檔時間＝舊檔時間＋delta_s。
    回 {ok: True, delta_s, corr}；對不上 {ok: False, why: low｜drift｜short｜error, corr}。整支比（不限搜尋範圍），20 ms 音量包絡＋多點細修。"""
    try:
        ff = common.load_tools().get('ffmpeg', 'ffmpeg')
        a = common.track_levels(old[0], old[1], old[2], ff, 0.0, None); b = common.track_levels(new[0], new[1], new[2], ff, 0.0, None)
        if min(len(a), len(b)) * common.FRAME_S < 5.0: return {'ok': False, 'why': 'short', 'corr': None}
        r = common.am_align(a, b, max(len(a), len(b)) * common.FRAME_S, common.FRAME_S, REUSE_MIN_CORR)
    except Exception as e:
        return {'ok': False, 'why': 'error', 'corr': None, 'detail': str(e)[:200]}
    if not r.get('reliable'): return {'ok': False, 'why': 'low', 'corr': r.get('corr')}
    dr = r.get('drift') or {}
    if dr.get('apply'): return {'ok': False, 'why': 'drift', 'corr': r.get('corr'), 'ppm': dr.get('ppm')}      # 兩支檔的速度不一樣（重新取樣過）：不是單純位移，照舊重新對時
    good = sorted(p['offset_s'] for p in dr.get('points') or [] if p.get('corr', 0) >= REUSE_MIN_CORR)
    d = good[len(good) // 2] if len(good) >= 3 and abs(good[len(good) // 2] - r['offset_s']) <= common.FRAME_S else r['offset_s']   # 多點中位數（拋物線內插，比 20 ms 格細）；跟整支量的差超過一格就用整支的
    return {'ok': True, 'delta_s': round(float(d), 3), 'corr': r.get('corr')}


def _has_audio(f):                                                    # 影片有沒有內嵌聲音（拖到 V 軌時順便當收音用）
    try:
        import subprocess
        r = subprocess.run([common.load_tools().get('ffprobe', 'ffprobe'), '-v', 'error', '-select_streams', 'a', '-show_entries', 'stream=index', '-of', 'csv=p=0', f], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=20)
        return bool((r.stdout or '').strip())
    except Exception: return False


def _status(pc):
    """素材齊了嗎：至少一台攝影機（全景或特寫）就能跑流程；回傳 {ready, missing}"""
    cams = bool((pc.get('wide') or {}).get('camera')) or any(s.get('camera') for s in pc.get('speakers') or [])
    miss = []
    if not cams: miss.append('攝影機')
    if not any((s.get('audio') or {}).get('file') for s in pc.get('speakers') or []) and not (pc.get('main_audio') or {}).get('file'): miss.append('收音檔')
    mix = bool(common.main_audio_src({'podcast': pc}))                   # 沒有可用的主音訊（好幾個收音檔、沒指定哪個是主混音）就不算齊（2026-11-15 #25）
    if cams and not mix: miss.append('主混音')
    return {'ready': cams and mix, 'missing': miss}


def manual_main(PROJ, args):
    """手動寫 project.json 的入口（原本混在閉源的 cam_assign.py 裡，2026-12-05 拆法：搬進開源檔；行為不變）。每個入口寫完自己印一行 JSON 並結束。"""
    def opt(name, default=None): return args[args.index(name) + 1] if name in args else default
    ADD_SPEAKER = opt('--add-speaker'); CLEAR_TRACK = opt('--clear-track')   # 時間軸「＋」新增軌道／刪除軌道（2026-11-04）
    SET = opt('--set'); SET_AUDIO = opt('--set-audio'); SET_TRACK = opt('--set-track'); ADD_MEDIA = opt('--add-media'); REMOVE_MEDIA = opt('--remove-media')                   # 手動指定：--set '{"講話者1":"B.MP4",...}'  --set-audio '{"講話者1":"...Track2.wav"}'
    APPEND_PLAN, APPEND = opt('--append-plan'), opt('--append')             # ivp4：接在這一場後面。--append-plan '["檔"…]'＝只回可以接在哪一支後面；--append '[{"file":"檔","of":"第一段"}…]'＝接上
    if APPEND_PLAN:
        P = common.load_json(os.path.join(PROJ, 'project.json')); _out({'ok': True, 'rows': common.append_candidates(P, [_fw(x) for x in json.loads(APPEND_PLAN) if x])})
    if APPEND:
        pj = os.path.join(PROJ, 'project.json'); P = common.load_json(pj); shutil.copy2(pj, os.path.join(PROJ, 'project.before_append.json'))
        seams = {}; say = []; before = common.more_state(P); T_ = common.load_tools(); ff = T_.get('ffmpeg', 'ffmpeg'); media = P.setdefault('media', {}); done = []
        common.cam_unjoin(P); pc = P.setdefault('podcast', {}); K = common._anorm
        pairs = json.loads(APPEND); od = {f: k for k, f in enumerate(common.name_order([os.path.basename(str(x.get('file'))) for x in pairs]))}; pairs.sort(key=lambda x: od[os.path.basename(str(x.get('file')))])
        for pr in pairs:
            row = common.append_candidates(P, [_fw(pr.get('file'))])[0]; f = row['file']
            c = next((c for c in row['candidates'] if K(c['of']) == K(common.append_full(P, _fw(pr.get('of'))))), None)
            if not c: _out({'ok': False, 'reason': row['reason'] or 'format', 'file': row['name']})   # 還沒寫任何東西到 project.json
            head = common.append_heads(P)[K(c['of'])]; parts = list(head['parts']); parts.insert(c['at'], f)
            if row['kind'] == 'audio':
                joins = pc.setdefault('audio_joins', []); j = next((j for j in joins if K(j['parts'][0]) == K(head['head'])), None)
                to = re.sub(r'\.alt\d(?=\.[^.]+$)', '', j['file']) if j else os.path.join(PROJ, 'audio', os.path.basename(head['head'])).replace('\\', '/')
                if not j and any(os.path.basename(x['file']).lower() == os.path.basename(to).lower() for x in joins): to = os.path.join(PROJ, 'audio', re.sub(r'[\\/:*?"<>|]+', '_', common.append_rel(P, head['head']).lstrip('/'))).replace('\\', '/')
                cams = [common.append_full(P, x) for x in [(pc.get('wide') or {}).get('camera')] + [s.get('camera') for s in pc.get('speakers') or []] if x]
                others = sorted(set(cams + [h['head'] for h in common.append_heads(P).values() if K(h['head']) != K(head['head'])]) - set(parts))
                try:
                    gaps = common.rec_seams(parts, [common.rec_info(p_, p_) for p_ in parts], others, to, ff, log=common.seam_say(print, say), memo=seams, peers=[(x['parts'], re.sub(r'\.alt\d(?=\.[^.]+$)', '', x['file'])) for x in joins])
                    out = common.rec_join(parts, to, gaps, ff).replace('\\', '/')
                except Exception as e: _out({'ok': False, 'reason': 'join', 'file': row['name'], 'detail': str(e)[-160:]})
                for d, _k in list(common._audio_refs(pc)):
                    if K(common.append_full(P, d['file'])) == K(head['file']): d['file'] = out
                if j: j.update(file=out, parts=parts)
                else: joins.append({'file': out, 'parts': parts})
            else:
                hr = common.append_rel(P, head['head']); cams = pc.setdefault('cameras', [])
                have = {K(common.append_full(P, x['file'])): x for x in cams if isinstance(x, dict) and x.get('role') == 'more' and K(common.append_full(P, x.get('of'))) == K(head['head'])}
                seq = [have.get(K(p_)) or {'file': common.append_rel(P, p_), 'offset_s': None, 'role': 'more', 'of': hr} for p_ in parts[1:]]
                if c['shifts']:
                    for x in seq: x['offset_s'] = None; x.pop('drift_ppm', None)          # 插在中間且聲音取自這台：照清單順序重接、偏移重算
                pc['cameras'] = [x for x in cams if not any(x is y for y in have.values())] + seq
            rel = common.append_rel(P, f); md = _fw(_mdir(P)); inside = rel != f
            if media.get('exclude'):
                media['exclude'] = [e for e in media['exclude'] if not _same(e, f)]
                if not media['exclude']: media.pop('exclude')
            if not inside and not any(_same(f, e) for e in media.get('extra') or []): media.setdefault('extra', []).append(f)
            if inside and isinstance(media.get('only'), list) and rel not in media['only']: media['only'].append(rel)
            mm = P.get('media_map') or {}
            if mm.get('confirmed') and isinstance(mm.get('items'), list):             # 之後「重新掃描／確認素材對應」照這份走
                hr = common.append_rel(P, head['head']); order = {common.rel_key(common.append_rel(P, p_)): n for n, p_ in enumerate(parts[1:], 1)}
                mm['items'] = [i for i in mm['items'] if common.rel_key(i.get('rel')) != common.rel_key(rel)] + [{'rel': rel, 'channel': None, 'role': 'more', 'speaker': '', 'of': hr}]
                for i in mm['items']:
                    if i.get('role') == 'more' and common.rel_key(i.get('rel')) in order: i['seq'] = order[common.rel_key(i['rel'])]
                if inside and isinstance(mm.get('seen'), list) and rel not in mm['seen']: mm['seen'].append(rel)
            done.append({'file': row['name'], 'of': os.path.basename(head['head']), 'kind': row['kind'], 'shifts': c['shifts']})
        common.cam_join(P, PROJ, common.seam_say(lambda m: print(m, file=sys.stderr), say)); common.seam_note(P, say)
        mark = common.mark_appended(PROJ, before, P)
        common.save_json(pj, P, ensure_ascii=False, indent=1)
        _out({'ok': True, 'done': done, 'grew': bool(mark and mark['grew']), 'shifts': bool(mark and mark['shifts']), 'stale_from': 'sync'})


    SET_FRAME = opt('--set-frame')                                        # frame120：機位構圖 --set-frame '{"file":"A.MP4","zoom":1.2,"x":-0.08,"y":-0.08}'（zoom≤1＝清除）；存 podcast.cam_frames[主檔]
    if SET_FRAME:
        _a = json.loads(SET_FRAME); pj = os.path.join(PROJ, 'project.json'); P = common.load_json(pj); pc = P.setdefault('podcast', {})
        _k = common.more_main(pc, _a.get('file')); _f = common.frame_clamp(_a); cf = pc.setdefault('cam_frames', {})
        if _f: cf[_k] = {'zoom': round(_f[0], 4), 'x': round(_f[1], 4), 'y': round(_f[2], 4)}
        else: cf.pop(_k, None)
        if not cf: pc.pop('cam_frames', None)
        common.save_json(pj, P, ensure_ascii=False, indent=1); _out({'ok': True, 'file': _k, 'frame': cf.get(_k)})


    SET_COLOR = opt('--set-color')                                        # intcol：機位調色 --set-color '{"file":"A.MP4","color":{…}|null,"log":{"lut":"x.cube","on":true}|null}'（或 {"items":[同上…]} 一次寫多台）；存 podcast.cam_colors[主檔]
    if SET_COLOR:
        import reel_text
        _a = json.loads(SET_COLOR); pj = os.path.join(PROJ, 'project.json'); P = common.load_json(pj); pc = P.setdefault('podcast', {})
        cc = pc.setdefault('cam_colors', {}); _r = {}
        for _it in (_a.get('items') if isinstance(_a.get('items'), list) else [_a]):
            if not isinstance(_it, dict) or not _it.get('file'): continue
            _k = common.more_main(pc, _it['file']); _old = cc.get(_k) if isinstance(cc.get(_k), dict) else {}
            _c = reel_text.color_clean(_it['color']) if 'color' in _it else ({k: v for k, v in _old.items() if k != 'log'} or None)
            _lg = _it['log'] if 'log' in _it else _old.get('log')
            _lg = {'lut': os.path.basename(str(_lg['lut'])), 'on': _lg.get('on') is not False} if isinstance(_lg, dict) and _lg.get('lut') else None
            _e = dict(_c or {}); _e.update({'log': _lg} if _lg else {})
            if _e: cc[_k] = _e
            else: cc.pop(_k, None)
            _r[_k] = cc.get(_k)
        if not cc: pc.pop('cam_colors', None)
        common.save_json(pj, P, ensure_ascii=False, indent=1); _out({'ok': True, 'colors': _r})

    if (SET or SET_AUDIO or SET_TRACK or ADD_SPEAKER is not None or CLEAR_TRACK) and common.family_locked(PROJ):   # 子專案：講話者／機位唯讀
        print(json.dumps({'ok': False, 'error': common.family_locked(PROJ)}, ensure_ascii=False)); sys.exit(0)
    if ADD_MEDIA:
        pj = os.path.join(PROJ, 'project.json'); P = common.load_json(pj); shutil.copy2(pj, os.path.join(PROJ, 'project.before_add_media.json'))
        paths = [_fw(x) for x in json.loads(ADD_MEDIA) if x]; md = _fw(_mdir(P)); media = P.setdefault('media', {}); extra = media.setdefault('extra', [])
        if media.get('exclude'):                                             # 之前「從素材庫移除」的檔：再加入＝從 exclude 拿掉（復原用）
            media['exclude'] = [e for e in media['exclude'] if not any(_same(e, x) for x in paths)]
            if not media['exclude']: media.pop('exclude')
        added = []; set_dir = ''
        for x in paths:
            if not os.path.exists(x): continue
            if os.path.isdir(x):
                if not md: md = x; set_dir = x; continue
                if _same(x, md) or x.lower().startswith(md.lower() + '/'): continue
                for root, dirs, files in os.walk(x):                         # 另一個資料夾：裡面的影音檔逐一記到 extra（最多往下三層，略過隱藏檔）
                    dirs[:] = [d for d in dirs if not d.startswith('.')]
                    if root[len(x):].count(os.sep) > 3: continue
                    for f in sorted(files):
                        if not f.startswith('.') and f.lower().endswith(VEXT + AEXT): added.append(_fw(os.path.join(root, f)))
                continue
            if not x.lower().endswith(VEXT + AEXT): continue
            if not (md and x.lower().startswith(md.lower() + '/')): added.append(x)   # 檔案：只記這一個（不把所在資料夾設成 media.dir）
            elif isinstance(media.get('only'), list) and x[len(md) + 1:] not in media['only']: media['only'].append(x[len(md) + 1:]); added.append(x[len(md) + 1:])   # ivp4：拖「檔案」建的專案只認清單裡的檔
        inside = [f for f in added if not os.path.isabs(f)]; added = [f for f in added if os.path.isabs(f)]
        if set_dir: media['dir'] = set_dir
        media['added'] = True                                                # 素材是使用者自己加的：之後拖檔進來＝加入素材，不建新專案
        for f in added:
            if not any(_same(f, e) for e in extra): extra.append(f)
        if set_dir:                                                          # 之前（或同一次）單獨加入、落在新素材資料夾裡的檔：交給資料夾列，不重複
            extra[:] = [e for e in extra if not _fw(e).lower().startswith(set_dir.lower() + '/')]; added = [f for f in added if f in extra]
        if not extra: media.pop('extra', None)
        common.save_json(pj, P, ensure_ascii=False, indent=1)
        msg = '；'.join(([('素材資料夾：' + set_dir)] if set_dir else []) + (['已加入 %d 個檔案' % len(added + inside)] if added + inside else [])) or '沒有新的影音檔'
        full = [f if os.path.isabs(f) else md + '/' + f for f in added + inside]
        _out({'ok': True, 'dir': set_dir or md, 'set_dir': bool(set_dir), 'extra': len(added), 'added': full, 'msg': msg})

    if REMOVE_MEDIA:                                                         # 從素材庫移除（2026-11-04）：不刪實體檔；使用中的檔不能移除
        pj = os.path.join(PROJ, 'project.json'); P = common.load_json(pj); pc = P.get('podcast') or {}; md = _fw(_mdir(P)); media = P.setdefault('media', {})
        def _is(x, f): x = _fw(x); return bool(x) and (_same(x, f) or (bool(md) and _same(md + '/' + x, f)))
        def _use(f):
            if _is((pc.get('wide') or {}).get('camera'), f): return '全景'
            if _is((pc.get('main_audio') or {}).get('file'), f): return '主混音'
            for s in pc.get('speakers') or []:
                if _is(s.get('camera'), f): return s.get('name', '') + ' 特寫'
                if _is((s.get('audio') or {}).get('file'), f): return s.get('name', '') + ' 收音'
            return ''
        removed = []
        for f in [_fw(x) for x in json.loads(REMOVE_MEDIA) if x]:
            u = _use(f)
            if u: _out({'ok': False, 'in_use': u, 'error': common.msg('ex.155') % u})
        shutil.copy2(pj, os.path.join(PROJ, 'project.before_remove_media.json'))
        for f in [_fw(x) for x in json.loads(REMOVE_MEDIA) if x]:
            ex = media.get('extra') or []
            if any(_same(f, e) for e in ex): media['extra'] = [e for e in ex if not _same(f, e)]; removed.append(f)
            if md and f.lower().startswith(md.lower() + '/'):                # 在素材資料夾裡：記到 exclude，列出時略過
                if not any(_same(f, e) for e in media.setdefault('exclude', [])): media['exclude'].append(f)
                removed.append(f)
        if not media.get('extra'): media.pop('extra', None)
        common.save_json(pj, P, ensure_ascii=False, indent=1)
        _out({'ok': True, 'removed': len(set(removed)), 'msg': common.msg('ex.156') % len(set(removed))})

    if ADD_SPEAKER is not None:                                              # 新增一位講者（只加，不改既有欄位）：camera／audio 空 → 時間軸出現空軌
        pj = os.path.join(PROJ, 'project.json'); P = common.load_json(pj); pc = P.setdefault('podcast', {}); sps = pc.setdefault('speakers', [])
        name = ADD_SPEAKER.strip(); k = len(sps) + 1
        if any(s.get('name') == name for s in sps): _out({'ok': False, 'error': common.msg('ex.157') % name})
        while not name or any(s.get('name') == name for s in sps): name = common.speaker_default(k); k += 1
        shutil.copy2(pj, os.path.join(PROJ, 'project.before_cam_assign.json'))
        sps.append({'name': name, 'audio': {'file': ''}, 'camera': '', 'camera_offset_s': 0.0})
        P.setdefault('deliver', {}).setdefault('project', {})['track_order'] = ['wide'] + [s['name'] for s in sps]
        common.save_json(pj, P, ensure_ascii=False, indent=1)
        _out({'ok': True, 'speaker': name, 'msg': common.msg('ex.158') + name})

    if CLEAR_TRACK:                                                          # 刪除軌道：清掉該軌的來源（不刪檔）；回傳 cleared＝[{role, speaker, file}] 供復原（再 --set-track 回去）
        t = json.loads(CLEAR_TRACK); role = t.get('role'); name = (t.get('speaker') or '').strip()
        if role not in ('wide', 'cam', 'audio', 'mix'): _out({'ok': False, 'error': common.msg('ex.159')})
        pj = os.path.join(PROJ, 'project.json'); P = common.load_json(pj); pc = P.setdefault('podcast', {}); sps = pc.setdefault('speakers', []); md = _fw(_mdir(P))
        def full(x): x = _fw(x); return (md + '/' + x) if x and md and not os.path.isabs(x) else x
        cleared, dropped = [], []; was = common.cam_roles(P)
        sp = next((s for s in sps if s.get('name') == name), None)
        if role in ('cam', 'audio') and not sp: _out({'ok': False, 'error': common.msg('ex.160') + name})
        if role == 'wide':
            if (pc.get('wide') or {}).get('camera'): cleared.append({'role': 'wide', 'speaker': '', 'file': full(pc['wide']['camera'])})
            pc['wide'] = {'camera': '', 'offset_s': 0.0}
        elif role == 'mix':
            if (pc.get('main_audio') or {}).get('file'): cleared.append({'role': 'mix', 'speaker': '', 'file': _fw(pc['main_audio']['file'])})
            pc['main_audio'] = {'file': ''}
        elif role == 'audio':
            if (sp.get('audio') or {}).get('file'): cleared.append({'role': 'audio', 'speaker': name, 'file': _fw(sp['audio']['file'])})
            sp.setdefault('audio', {})['file'] = ''
        else:                                                                # 影像軌＝這台攝影機（共用一台的講者一起清）
            cam = sp.get('camera')
            for s in sps:
                if (cam and _same(s.get('camera'), cam)) or s is sp:
                    if s.get('camera'): cleared.append({'role': 'cam', 'speaker': s['name'], 'file': full(s['camera'])})
                    s['camera'] = ''; s['camera_offset_s'] = 0.0; s.pop('camera_drift_ppm', None)
            if cam: pc['cameras'] = [c for c in pc.get('cameras') or [] if not _same(c.get('file') if isinstance(c, dict) else c, cam)]
        for s in list(sps):                                                  # 講者沒有攝影機也沒有收音：整位刪除
            if role in ('cam', 'audio') and (s is sp or any(c['speaker'] == s['name'] for c in cleared)) and not s.get('camera') and not (s.get('audio') or {}).get('file'):
                sps.remove(s); dropped.append(s['name'])
        if not cleared and not dropped: _out({'ok': False, 'error': common.msg('ex.161')})
        shutil.copy2(pj, os.path.join(PROJ, 'project.before_cam_assign.json'))
        if role in ('wide', 'cam'):
            common.cam_remap_proxies(PROJ, pc, {})
            T0 = os.path.join(PROJ, 'talk')
            for x in os.listdir(T0) if os.path.isdir(T0) else []:
                if x.startswith('lv_sync_cam_') and x.endswith('.json'): os.replace(os.path.join(T0, x), os.path.join(T0, x + '.old'))
        P.setdefault('deliver', {}).setdefault('project', {})['track_order'] = ['wide'] + [s['name'] for s in sps]
        common.sync_cam_map(P, was)
        common.save_json(pj, P, ensure_ascii=False, indent=1)
        if cleared: common.cam_mark_stale(PROJ, 'sync')
        _out(dict({'ok': True, 'cleared': cleared, 'dropped': dropped, 'msg': common.msg('ex.162') + (common.msg('ex.163') + common.msg('ex.017').join(dropped) + common.msg('ex.164') if dropped else '')}, **_status(pc)))

    if SET_TRACK:
        t = json.loads(SET_TRACK); role = t.get('role'); f = _fw(t.get('file'))
        if role not in ('wide', 'cam', 'audio', 'mix') or (not f and role != 'mix'): _out({'ok': False, 'error': '參數不對：role 要是 wide／cam／audio／mix，file 不可空'})
        if role == 'mix' and f and not f.lower().endswith(VEXT + AEXT): _out({'ok': False, 'error': '主混音只能是影音檔（' + os.path.basename(f) + '）'})
        is_v = f.lower().endswith(VEXT); is_a = f.lower().endswith(AEXT)
        if role in ('wide', 'cam') and not is_v: _out({'ok': False, 'error': common.msg('ex.165') + os.path.basename(f) + common.msg('ex.166')})
        if role == 'audio' and not (is_a or (is_v and _has_audio(f))): _out({'ok': False, 'error': '聲音軌只能放聲音檔（' + os.path.basename(f) + ' 不是聲音檔）'})
        pj = os.path.join(PROJ, 'project.json'); P = common.load_json(pj); shutil.copy2(pj, os.path.join(PROJ, 'project.before_cam_assign.json'))
        pc = P.setdefault('podcast', {}); sps = pc.setdefault('speakers', []); md = _fw(_mdir(P))
        inside = bool(md) and f.lower().startswith(md.lower() + '/')
        if not inside and f:                                                       # 素材資料夾外的檔：記到 media.extra（素材庫才列得出來）
            ex = P.setdefault('media', {}).setdefault('extra', [])
            if not any(_same(f, e) for e in ex): ex.append(f)
        cam = f[len(md) + 1:] if inside else f                              # 攝影機：資料夾內存相對路徑（跟 new_project.py 一樣）
        sp = None; created = ''; was = common.cam_roles(P)
        if role in ('cam', 'audio'):
            name = (t.get('speaker') or '').strip()
            sp = next((s for s in sps if s.get('name') == name), None) if name else None
            if not sp:
                k = len(sps) + 1
                while not name or any(s.get('name') == name for s in sps): name = common.speaker_default(k); k += 1
                sp = {'name': name, 'audio': {'file': ''}, 'camera': '', 'camera_offset_s': 0.0}; sps.append(sp); created = name
        T0 = os.path.join(PROJ, 'talk')

        def retire(*names):                                                  # 跟來源綁的快取失效（改名 .old，不刪）
            for n in names:
                q = os.path.join(T0, n)
                if os.path.exists(q): os.replace(q, q + '.old')
        what = ''; reuse = None

        def _abs(x): return x if os.path.isabs(x) else os.path.join(md, x)

        def try_reuse(old_file, old_ch, old_st, new_ch, new_st):            # colfix：原本有音檔、換成另一支 → 先量新檔對舊檔；對不上且沒說「照換」＝什麼都不寫，回 need_confirm 讓介面問
            if not old_file or _same(old_file, f) or _same(old_file, cam) or t.get('reuse') is False or not os.path.exists(_abs(old_file)): return None
            r = reuse_offset((_abs(old_file), old_ch, old_st), (f, new_ch, new_st))
            if not r['ok'] and not t.get('force'):
                _out({'ok': False, 'need_confirm': 'resync', 'role': role, 'speaker': sp['name'] if sp else '', 'why': r.get('why'), 'corr': r.get('corr'),
                      'error': common.msg('ex.167') % (common.msg('ex.168') % r['corr'] if r.get('corr') is not None else r.get('why'))})
            return r if r['ok'] else None
        if role in ('wide', 'cam'):
            def same_cam(x): return bool(x) and (_same(x, cam) or _same(x, f))
            if role == 'wide':
                for s in sps:
                    if same_cam(s.get('camera')): s['camera'] = ''
                if not same_cam((pc.get('wide') or {}).get('camera')): pc['wide'] = {'camera': cam, 'offset_s': 0.0}
                what = '全景 ← ' + os.path.basename(f)
            else:
                if same_cam((pc.get('wide') or {}).get('camera')): pc['wide'] = {'camera': '', 'offset_s': 0.0}
                if not same_cam(sp.get('camera')): sp['camera'] = cam; sp['camera_offset_s'] = 0.0; sp.pop('camera_drift_ppm', None)
                what = sp['name'] + ' 特寫 ← ' + os.path.basename(f)
            pc['cameras'] = [c for c in pc.get('cameras') or [] if not same_cam(c.get('file') if isinstance(c, dict) else c)]
            if role == 'cam': pc['cameras'].append({'file': cam, 'offset_s': None})
            pc['cam_manual'] = True
            common.cam_remap_proxies(PROJ, pc, {})
            for x in os.listdir(T0) if os.path.isdir(T0) else []:
                if x.startswith('lv_sync_cam_') and x.endswith('.json'): retire(x)
        elif role == 'audio':
            oa = dict(sp.get('audio') or {}); pick = snd_pick(oa, f, _abs); reuse = try_reuse(oa.get('file'), oa.get('channel'), oa.get('stream'), pick.get('channel'), pick.get('stream'))
            sp['audio'] = dict({k: v for k, v in oa.items() if k not in ('stream', 'channel')}, file=f, **pick)
            if reuse:                                                        # 對得上：收音時間＝錄音機秒×(1+ppm)＋offset_s，新檔只是多了一段位移；逐字稿沿用，只有音量快取要重量
                no = round(float(oa.get('offset_s') or 0) + reuse['delta_s'], 3)
                if abs(no) >= 0.0005 or 'offset_s' in oa: sp['audio']['offset_s'] = no
                retire('lv_%s.json' % sp['name'])
            else: retire('lv_%s.json' % sp['name']); common.tx_retire_speaker(PROJ, sp['name'])
            what = sp['name'] + ' 收音 ← ' + os.path.basename(f)
        else:
            om = dict(pc.get('main_audio') or {})
            reuse = try_reuse(om.get('file'), common.main_channel(P, _abs(om['file'])) if om.get('file') else None, om.get('stream'), None, None) if f else None
            if reuse:                                                        # 對得上：主混音時間＝錄音機時間＋offset_s → 新偏移＝舊偏移＋差；錄音機時間不變＝機位偏移、逐字稿、剪輯清單全部沿用
                pc['main_audio'] = {'file': f, 'offset_s': round(float(om.get('offset_s') or 0) + reuse['delta_s'], 3)}; retire('lv_main.json')
            else: pc['main_audio'] = {'file': f}; retire('lv_main.json'); common.tx_retire_mix(PROJ, P)
            what = '主混音 ← ' + (os.path.basename(f) if f else '（無）')
        auto = ''                                                            # 影片拖到 V 軌（with_audio）：講者沒有收音就用影片內嵌聲音；全景沒有主混音就當主混音（2026-11-04 作者）
        if t.get('with_audio') and role in ('wide', 'cam') and _has_audio(f):
            if role == 'cam' and not (sp.get('audio') or {}).get('file'): sp.setdefault('audio', {})['file'] = f; retire('lv_%s.json' % sp['name']); common.tx_retire_speaker(PROJ, sp['name']); auto = sp['name'] + ' 收音'
            elif role == 'wide' and not (pc.get('main_audio') or {}).get('file'): pc['main_audio'] = {'file': f}; retire('lv_main.json'); common.tx_retire_mix(PROJ, P); auto = '主混音'
        P.setdefault('deliver', {}).setdefault('project', {})['track_order'] = ['wide'] + [s['name'] for s in sps]
        P.setdefault('media', {})['added'] = True
        if role == 'wide': was[pc['wide']['camera']] = None                   # 明確指定的主全景：跟現在同一支也算這次換過（原本那支暫時不在、由它頂替的時候）
        else: common.gone_taken(P, role, sp['name'] if sp else '')
        common.sync_cam_map(P, was)
        common.cam_join(P, PROJ, lambda m: print(m, file=sys.stderr))       # ivp2：指到有續錄段的影片當收音＝整串接起來
        common.save_json(pj, P, ensure_ascii=False, indent=1)
        if not reuse: common.cam_mark_stale(PROJ, 'sync')                               # 換了來源：對時要重算，從「影音對齊」重跑（colfix：新音檔對得上舊的＝沿用，不重跑）
        st = _status(pc)
        _out(dict({'ok': True, 'role': role, 'speaker': sp['name'] if sp else '', 'created': created, 'auto_audio': auto, 'stale_from': None if reuse else 'sync', 'reuse': reuse, 'msg': common.msg('ex.169') + what + (common.msg('ex.170') + created + common.msg('ex.164') if created else '') + (common.msg('ex.010') + auto + common.msg('ex.171') if auto else '')}, **st))

    if SET or SET_AUDIO:
        pj = os.path.join(PROJ, 'project.json'); shutil.copy2(pj, os.path.join(PROJ, 'project.before_cam_assign.json')); P = common.load_json(pj)
        sps = P['podcast']['speakers']; changed_cam = changed_aud = changed_wide = False; was = common.cam_roles(P)
        for n_, f_ in ((json.loads(SET_AUDIO) if SET_AUDIO else {}) or {}).items():   # who104：收音可選影片（機頂麥）；影片沒有聲音就擋下（先擋，什麼都還沒寫）
            if isinstance(f_, dict): continue
            if f_ and str(f_).lower().endswith(VEXT) and f_ != ((next((s for s in sps if s['name'] == n_), {}).get('audio') or {}).get('file')) and not _has_audio(f_ if os.path.isabs(f_) else os.path.join(_mdir(P), f_)):
                print(json.dumps({'ok': False, 'error': common.msg('ex.172') % (os.path.basename(f_), n_)}, ensure_ascii=False)); sys.exit(0)
        if SET:
            m = json.loads(SET); off_by_cam = {}
            for f, o in common.closeup_cams(P['podcast']).items():
                if o is not None: off_by_cam[f] = o
            if (P['podcast'].get('wide') or {}).get('camera'): off_by_cam[P['podcast']['wide']['camera']] = P['podcast']['wide'].get('offset_s')
            for c in P['podcast'].get('cameras') or []:                  # who104：備用全景／不使用的那幾台也帶偏移（換用途時沿用）
                if isinstance(c, dict) and c.get('file') and c.get('offset_s') is not None: off_by_cam.setdefault(c['file'], c['offset_s'])
            names = [sp['name'] for sp in sps]; changed_wide = changed_role = False
            if m and all(isinstance(v, list) or (isinstance(v, dict) and v.get('more_of')) or v in ('wide', 'unused', 'broll') for v in m.values()):     # 新格式：攝影機 → [講話者…]（一台可多人，一人只能一台）｜'wide'（全景，可多支）｜'unused'（who104）
                if any(not isinstance(v, list) for v in m.values()) or (P['podcast'].get('wide') or {}).get('camera') in m:
                    changed_wide, changed_role = set_roles(P['podcast'], m, off_by_cam)
                want = {n: '' for n in names}; seen = {}
                for cam, who in m.items():
                    if not isinstance(who, list): continue
                    for n in who:
                        if n not in want: print(json.dumps({'ok': False, 'error': common.msg('ex.160') + str(n)}, ensure_ascii=False)); sys.exit(1)
                        if n in seen and seen[n] != cam: print(json.dumps({'ok': False, 'error': common.msg('ex.173') % n}, ensure_ascii=False)); sys.exit(1)
                        seen[n] = cam; want[n] = cam
                kc = common.closeup_cams(P['podcast'])
                for cam, who in m.items():
                    if isinstance(who, list) and cam not in kc and cam != (P['podcast'].get('wide') or {}).get('camera'): P['podcast'].setdefault('cameras', []).append({'file': cam, 'offset_s': off_by_cam.get(cam)})
                common.sync_media_map(P, m)
            else:                                                        # 舊格式：講話者 → 攝影機（沒列到的不動；同一台＝共用）
                want = {n: v for n, v in m.items() if v and n in names}
            changed_cam = common.apply_cam_map(P['podcast'], want, off_by_cam) or changed_role
            if changed_cam:
                common.cam_remap_proxies(PROJ, P['podcast'], off_by_cam)
                T0 = os.path.join(PROJ, 'talk')
                for f in os.listdir(T0) if os.path.isdir(T0) else []:
                    if f.startswith('lv_sync_cam_') and f != 'lv_sync_cam_wide.json' and f.endswith('.json'): os.replace(os.path.join(T0, f), os.path.join(T0, f + '.old'))
                if changed_wide: common.cam_mark_stale(PROJ, 'sync')   # who104：換了主全景＝全景機的對時要重量（av_sync 快取認來源檔，換檔自動重算）
                common.cam_mark_stale(PROJ, 'cam_check')   # 攝影機改了：lv_sync_cam_ 快取已失效，要從「機位判斷」重跑（2026-11-07 作者：警告詞原寫「機位切換」）
        if SET_AUDIO:
            m = json.loads(SET_AUDIO)
            merged = []
            for n_, v_ in list(m.items()):                               # who104 #4：{"講話者3": {"backup_of": "小安"}}＝這條收音其實是小安的第二支麥 → 收進小安的 audio_backup、講話者3 拿掉
                if not (isinstance(v_, dict) and v_.get('backup_of')): continue
                m.pop(n_); y = next((s for s in sps if s['name'] == n_), None); x = next((s for s in sps if s['name'] == v_['backup_of']), None)
                if not y or not x or x is y: print(json.dumps({'ok': False, 'error': common.msg('ex.174') % (n_, v_.get('backup_of'))}, ensure_ascii=False)); sys.exit(0)
                a = dict(y.get('audio') or {}); a = {k: a[k] for k in ('file', 'channel', 'stream') if a.get(k) is not None}
                if v_.get('file'): a['file'] = v_['file']
                x['audio_backup'] = a
                if y.get('camera') and not x.get('camera'): x['camera'] = y['camera']; x['camera_offset_s'] = y.get('camera_offset_s', 0.0)   # 它有特寫、本人沒有：特寫給本人
                elif y.get('camera') and not any(s is not y and s.get('camera') == y['camera'] for s in sps):
                    P['podcast'].setdefault('cameras', []).append({'file': y['camera'], 'offset_s': y.get('camera_offset_s')})   # 特寫機留在清單（沒人用）
                sps.remove(y); merged.append((n_, x['name']))
                T0 = os.path.join(PROJ, 'talk')
                common.tx_retire_speaker(PROJ, n_)
                for f in ('lv_%s.json' % n_, 'lv_sync_cam_%s.json' % n_):
                    q = os.path.join(T0, f)
                    if os.path.exists(q): os.replace(q, q + '.old')
                mm_ = P.get('media_map') or {}
                for it in mm_.get('items') or []:                              # 確認過的對應：那條收音改成「備援」
                    if it.get('role') == 'speaker' and it.get('speaker') == n_: it['speaker'] = x['name']; it['backup'] = True
                P.setdefault('deliver', {}).setdefault('project', {})['track_order'] = ['wide'] + [s['name'] for s in sps]
                changed_aud = True
            for sp in sps:
                if sp['name'] in m and m[sp['name']] and m[sp['name']] != (sp.get('audio') or {}).get('file'):
                    oa = sp.get('audio') or {}; pk = snd_pick(oa, m[sp['name']], lambda x: x if os.path.isabs(x) else os.path.join(_mdir(P), x)); sp['audio'] = dict({k: v for k, v in oa.items() if k not in ('stream', 'channel')}, file=m[sp['name']], **pk); changed_aud = True
                    T0 = os.path.join(PROJ, 'talk')
                    common.tx_retire_speaker(PROJ, sp['name'])
                    for f in ('lv_%s.json' % sp['name'],):   # 跟分軌綁的快取失效（改名為 .old，不刪）
                        q = os.path.join(T0, f)
                        if os.path.exists(q): os.replace(q, q + '.old')
            if changed_aud: common.cam_mark_stale(PROJ, 'sync')
        if changed_cam: P['podcast']['cam_manual'] = True
        if (changed_cam or changed_aud or changed_wide) and common.cam_join(P, PROJ, lambda m: print(m, file=sys.stderr)): common.cam_mark_stale(PROJ, 'sync')   # ivp2：續錄／全景改了 → 相機聲音重接
        common.sync_cam_map(P, was)
        common.save_json(pj, P, ensure_ascii=False, indent=1)
        if SET_AUDIO and merged and os.path.exists(os.path.join(PROJ, 'talk', 'transcript_mix.json')):   # who104 #4：逐字稿只重新分字（不重跑辨識），拿掉的人講的字分回本人
            import subprocess
            r_ = subprocess.run([sys.executable, '-I', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'talk_transcribe_mix.py'), '--project', PROJ, '--reassign'], capture_output=True, text=True, encoding='utf-8', errors='replace')
            if r_.returncode: print(common.msg('ex.175') + (r_.stderr or '')[-300:], file=sys.stderr)
        print(json.dumps({'ok': True, 'applied': True, 'changed_camera': changed_cam, 'changed_audio': changed_aud, 'changed_wide': changed_wide, 'wide': (P['podcast'].get('wide') or {}).get('camera') or '',
                          'stale_from': 'sync' if (changed_aud or changed_wide) else ('cam_check' if changed_cam else None),
                          'merged': [{'from': a, 'to': b} for a, b in (merged if SET_AUDIO else [])],
                          'msg': (common.msg('ex.176') + ''.join(common.msg('ex.177') % (a, b) for a, b in (merged if SET_AUDIO else [])) + (common.msg('ex.178') if changed_aud else '') + (common.msg('ex.179') if changed_wide else '') + (common.msg('ex.180') if changed_cam and not changed_wide else '')) if (changed_cam or changed_aud) else common.msg('ex.181')}, ensure_ascii=False))
        sys.exit(0)

    _out({'ok': False, 'error': '沒有可執行的手動參數（用法見檔頭）'})


MANUAL_FLAGS = ('--append-plan', '--append', '--set-frame', '--set-color', '--add-media', '--remove-media', '--add-speaker', '--clear-track', '--set-track', '--set', '--set-audio')
if any(a in args for a in MANUAL_FLAGS): manual_main(PROJ, args)   # 手動入口：自己印 JSON 並結束

pj = os.path.join(PROJ, 'project.json'); P = common.load_json(pj)
talk = P.setdefault('talk', {}); ap = talk.setdefault('apply', {}); ov = ap.setdefault(common.edit_paths(PROJ)['ov_key'], [])   # 原始剪輯清單期間另記 overrides_raw（時間軸秒不同，不混進正式那組）
EP = common.edit_paths(PROJ)
_map = None


def tl_map():                                          # 目前時間軸（final 清單，0＝start_s）→ [(起幀, 止幀, 錄音機起秒 Fraction)]
    global _map
    if _map is None:
        _map = []
        try:
            fq = common.fps_q(common.load_spec(PROJ)); t = 0
            for c in common.load_json(EP['final']).get('clips', []):
                n = int(c['frames'])
                if c.get('src_s') is not None: _map.append((t, t + n, common.sec_q(c['src_s'])))
                t += n
            _map = (fq, _map)
        except Exception: _map = (None, [])
    return _map


def to_src(x, end):                                    # 時間軸秒 → 錄音機秒；end＝範圍止點（取前一段的尾，不取接點後那段的頭）
    fq, m = tl_map()
    if not fq: return None
    f = common.sec_to_frames(x, fq)
    for a, b, s0 in m:
        if (a < f <= b) if end else (a <= f < b): return common.json_s(s0 + common.frames_to_sec(f - a, fq), 4)
    return None


def to_new(o):                                         # 舊格式 [時間軸起, 止, 機位] → {src_a, src_b, cam}；換算不到回 None
    if isinstance(o, dict): return o
    sa, sb = to_src(float(o[0]), False), to_src(float(o[1]), True)
    return {'src_a': sa, 'src_b': sb, 'cam': o[2]} if sa is not None and sb is not None and sb > sa else None


if '--undo' in args:
    if not ov: print(json.dumps({'ok': False, 'error': common.msg('ex.185')}, ensure_ascii=False)); sys.exit(1)
    last = ov.pop()
    for i, o in (last.get('repl') or []) if isinstance(last, dict) else []: ov.insert(min(int(i), len(ov)), o)   # 這筆當初取代掉的紀錄放回原位（2026-12-04：同一段連換幾次再復原，之前每次都多彈掉一筆不相干的舊紀錄）
elif '--list' in args:
    print(json.dumps({'ok': True, 'overrides': ov, 'count': len(ov)}, ensure_ascii=False)); sys.exit(0)
else:
    a, b, cam = float(opt('--a', 'nan')), float(opt('--b', 'nan')), opt('--cam', '')
    if not (b > a >= 0) or not cam: print(json.dumps({'ok': False, 'error': common.msg('ex.186')}, ensure_ascii=False)); sys.exit(1)
    names = (['wide'] if ((P.get('podcast') or {}).get('wide') or {}).get('camera') else []) + [s['name'] for s in P.get('podcast', {}).get('speakers', []) if s.get('camera')]
    if cam not in names: print(json.dumps({'ok': False, 'error': common.msg('ex.187') + cam}, ensure_ascii=False)); sys.exit(1)
    ov[:] = [to_new(o) or o for o in ov]                                               # 舊格式一次轉換（換算不到的照舊留著）
    sa, sb = to_src(a, False), to_src(b, True)
    if sa is not None and sb is not None and sb > sa:
        hit = lambda o: (isinstance(o, dict) and float(o['src_a']) >= sa - 1e-3 and float(o['src_b']) <= sb + 1e-3) or (isinstance(o, list) and float(o[0]) >= a and float(o[1]) <= b)
        gone = [[i, o] for i, o in enumerate(ov) if hit(o)]; ov[:] = [o for o in ov if not hit(o)]     # 同一段再指定就取代；被取代的記在新紀錄的 repl，--undo 時放回去
        ov.append(dict({'src_a': sa, 'src_b': sb, 'cam': cam, 'seam': 1}, **({'repl': gone} if gone else {})))                    # seam（2026-12-04）：這段的邊界留成接點，apply_cuts 不跟前後同機位併段（之前換完併段，下次按數字會換到整個合併段）
    else:                                                                              # 沒有 final 清單／換算不到 → 照舊存時間軸秒
        ov[:] = [o for o in ov if not (isinstance(o, list) and float(o[0]) >= a and float(o[1]) <= b)]
        ov.append([round(a, 3), round(b, 3), cam])
common.save_json(pj, P, ensure_ascii=False, indent=1)
print(json.dumps({'ok': True, 'overrides': ov, 'count': len(ov)}, ensure_ascii=False))
