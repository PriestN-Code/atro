"""給桌面版「輸出」視窗：這個專案能輸出什麼、各項最後狀態、產出檔案、驗證明細、目前 MP4 輸出設定。
python -I -X utf8 core/export_info.py --project <專案資料夾> [--layout talk|reel]
→ stdout 最後一行 JSON：
{ layout, name, proj, src:{path, at}, running:{step, key}|null,
  items:[ { key:'project'|'verify'|'mp4'|'reel_mp4'|'edl', step, title, desc, state:'none'|'stale'|'done'|'failed'|'running', at, seconds, files:[{path,name,size_mb,at}], detail, verdict, check? } ],
  check（只有 project）：run_logs/handoff_check.json（交棒檢查：ok、files[{name, ok, issues[{level,msg,fix,count}]}]、notes、open、summary）
  verify:[ {id, name, status:'pass'|'fail'|'todo', detail, checked} ],
  settings:{ codec, quality, bitrate, audio, out_dir, module:'deliver.export', params:[{key,path,idx,label,options,value}], doc:{instructions,status,note} } }
狀態：run_state.json 的步驟（project／verify／mp4）；「過期」＝產出檔（或驗證時間）比剪輯清單舊；沒跑過但 exports/ 有檔＝完成（時間用檔案時間）。
驗證明細：run_logs/verify.log（PASS／FAIL 行）與 progress.json 取較新的；S3／S4 要有成片 MP4 才驗。只讀，不寫任何檔。"""
import glob, json, os, re, sys, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common, reel_text

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
PROJ, args = common.parse_project()
spec = common.load_spec(PROJ); logic = common.load_logic(PROJ)
T = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'logic_template.json'), encoding='utf-8'))
MODE = common.mode(spec)
LAYOUT = args[args.index('--layout') + 1] if '--layout' in args and args.index('--layout') + 1 < len(args) else MODE
if LAYOUT not in ('talk', 'reel'): LAYOUT = MODE
EXP = os.path.join(PROJ, 'exports')
P = lambda *n: os.path.join(PROJ, *n)


def ts(t): return dt.datetime.fromtimestamp(t).strftime('%Y-%m-%d %H:%M:%S') if t else ''


def parse_t(s):
    try: return dt.datetime.strptime(s, '%Y-%m-%d %H:%M:%S').timestamp()
    except Exception: return 0


def mtime(f): return os.path.getmtime(f) if os.path.exists(f) else 0


def markers_csv(out_arg):
    """--markers-csv [路徑]：時間軸標記匯出 CSV（UTF-8 BOM，Excel 直接開；給同事審片填備註）。時間一律整數幀換算。
    欄位：序號、時間碼、秒、類型、說明、機位／講話者、狀態、備註、片段編號。reel 專案另輸出 <名>_reel_markers.csv（story.json 的 flags／note）。"""
    import csv
    CRLF = chr(13) + chr(10)
    fq = common.FPS_FRAC((spec.get('output') or {}).get('fps_num', 30), (spec.get('output') or {}).get('fps_den', 1))
    name = os.path.basename(os.path.normpath(PROJ))
    HEAD = ['序號', '時間碼', '秒', '類型', '說明', '機位／講話者', '狀態', '備註', '片段編號']
    os.makedirs(EXP, exist_ok=True)

    def write(path, rows):
        with open(path, 'w', encoding='utf-8-sig', newline='') as f:
            w = csv.writer(f, lineterminator=CRLF); w.writerow(HEAD)
            for i, r in enumerate(rows, 1): w.writerow([i] + r)
        return path

    def tcs(fr): return common.fmt_tc(fr, fq), '%.3f' % float(common.frames_to_sec(fr, fq))
    made, notes = [], []
    cf = P('speaker_switch', 'cutlist_final.json')
    if os.path.exists(cf):
        cl = common.load_json(cf); clips = cl.get('clips') or []
        starts, acc = [], 0          # 每個片段在時間軸上的起點（整數幀；標記 t_s 是時間軸秒，0＝時間軸開頭，不加 start_s——2026-11-07 起 start_s 可為負）
        for c in clips: starts.append(acc); acc += int(c.get('frames', 0) or 0)
        rows = []
        for m in sorted(common.apply_marker_state(PROJ, cl.get('markers') or []), key=lambda m: float(m.get('t_s', 0))):
            fr = common.sec_to_frames(m.get('t_s', 0), fq); who, cid = '', ''
            for c, st in zip(clips, starts):
                if st <= fr < st + int(c.get('frames', 0) or 0):
                    cam = c.get('camera'); who = c.get('speaker') or ('全景' if cam == 'wide' else '無畫面' if cam == 'blank' else (cam or '')); cid = c.get('id', ''); break
            tc, sec = tcs(fr)
            rows.append([tc, sec, common.MARKER_KIND_NAME.get(m.get('kind', ''), m.get('kind', '')), m.get('note', ''), who, '已處理' if m.get('done') else '未處理', '', cid])
        outp = os.path.abspath(out_arg) if out_arg else os.path.join(EXP, name + '_markers.csv')
        os.makedirs(os.path.dirname(outp), exist_ok=True); made.append({'path': write(outp, rows), 'count': len(rows), 'kind': 'talk'})
    sf = common.rpath(PROJ, 'story.json')
    if MODE == 'reel' and os.path.exists(sf):
        story = common.load_json(sf).get('story') or []; rows, acc = [], 0
        for sg in story:
            dur = common.sec_to_frames((float(sg.get('out_s', 0)) - float(sg.get('in_s', 0))) / (float(sg.get('speed') or 1) or 1), fq)
            fl, nt = str(sg.get('flags') or '').strip(), str(sg.get('note') or '').strip()
            if fl or nt:
                tc, sec = tcs(acc); rows.append([tc, sec, fl.replace('|', '、'), nt, sg.get('source', ''), '未處理', '', sg.get('id', '')])
            acc += dur
        if rows:
            outp = os.path.join(EXP, name + '_reel_markers.csv') if not (out_arg and not made) else os.path.abspath(out_arg)
            made.append({'path': write(outp, rows), 'count': len(rows), 'kind': 'reel'})
        else: notes.append('Reels 故事沒有旗標或備註，略過 reel 標記表')
    if not made: print(json.dumps({'error': '這個專案沒有可匯出的標記（還沒有剪輯清單）', 'notes': notes}, ensure_ascii=False)); return
    print(json.dumps({'ok': True, 'file': made[0]['path'].replace(chr(92), '/'), 'count': made[0]['count'], 'files': [dict(m, path=m['path'].replace(chr(92), '/')) for m in made], 'notes': notes}, ensure_ascii=False))


if '--markers-csv' in args:
    _i = args.index('--markers-csv'); markers_csv(args[_i + 1] if _i + 1 < len(args) and not args[_i + 1].startswith('--') else None); sys.exit(0)

rs = common.load_json(P('run_state.json')) if os.path.exists(P('run_state.json')) else {}
steps = rs.get('steps', {}) if rs.get('mode') in (None, MODE) else {}

# 剪輯清單（「過期」的比較基準）
if MODE == 'talk':
    src_files = [P('speaker_switch', 'cutlist_final.json')]
else:
    src_files = [common.rpath(PROJ, 'story.json'), P('cutlist.json')] + ([] if os.path.exists(P('cutlist.json')) else [P('cutlist_draft.json')])
src = max(src_files, key=mtime); SRC_T = mtime(src)


REEL_OUT = re.compile(r'_reel(?:_[^.]*)?\.[^.]+$|_cover\.jpg$', re.I)   # 短片版面的產出（<名>_reel.mp4／_reel_1x1.mp4／_reel_premiere.xml／_reel.fcpxml／_cover.jpg）


def files(patterns):   # W11a #8：輸出視窗只列目前版面的產出（訪談不列 _reel／封面，短片只列 _reel／封面）
    out = []
    for pat in patterns:
        for f in sorted(glob.glob(os.path.join(EXP, pat))):
            if bool(REEL_OUT.search(os.path.basename(f))) != (LAYOUT == 'reel'): continue
            if os.path.isfile(f) and not os.path.basename(f).startswith(('.', '_')) and '.part.' not in f and f not in [x['path'] for x in out]:
                out.append({'path': f, 'name': os.path.basename(f), 'size_mb': round(os.path.getsize(f) / 1048576, 2), 'at': ts(os.path.getmtime(f)), '_t': os.path.getmtime(f)})
    return out


def last_line(step):
    f = P('run_logs', step + '.log')
    try:
        lines = [l.strip() for l in open(f, encoding='utf-8', errors='replace').read()[-4000:].splitlines() if l.strip() and not l.startswith('#')]
        return lines[-1][:300] if lines else ''
    except Exception: return ''


VNAME = {'S1_cutlist_pacing': '節奏（段長與總長）', 'S2_media_in_range': '素材存在且在範圍內', 'S3_export_spec': '影片規格（解析度、幀率、長度）', 'S4_no_black': '沒有黑畫面'}


def verify_rows():
    rows = {k: {'id': k, 'name': v, 'status': 'todo', 'detail': '', 'checked': ''} for k, v in VNAME.items()}
    got = {}
    pj = P('progress.json')
    if os.path.exists(pj):
        try:
            for s in common.load_json(pj).get('steps', []):
                if s.get('id') in rows and s.get('status') in ('pass', 'fail'):
                    got[s['id']] = (parse_t((s.get('checked') or '') + ':00'), {'status': s['status'], 'detail': s.get('detail', ''), 'checked': s.get('checked', '')})
        except Exception: pass
    lf = P('run_logs', 'verify.log')
    if os.path.exists(lf):
        lt = mtime(lf); checked = ts(lt)[:16]
        for l in open(lf, encoding='utf-8', errors='replace').read().splitlines():
            w = l.split(' ', 2)
            if len(w) >= 2 and w[0] in ('PASS', 'FAIL') and w[1] in rows:
                if w[1] not in got or got[w[1]][0] <= lt:
                    got[w[1]] = (lt, {'status': w[0].lower(), 'detail': (w[2] if len(w) > 2 else '').lstrip('- ').strip(), 'checked': checked})
    for k, (_, v) in got.items(): rows[k].update(v)
    for k in ('S3_export_spec', 'S4_no_black'):
        if rows[k]['status'] == 'todo': rows[k]['detail'] = '這個專案沒列入（要先有整支影片 MP4，且 progress.json 列了這一項才會驗）'
    return list(rows.values())


def placed_files(key):   # exports/.placed.json（外殼 export_place 寫）：{項目 key: [搬走後的檔案路徑]}；檔案不在了就略過
    try: j = common.load_json(os.path.join(EXP, '.placed.json')) or {}
    except Exception: return []
    return [q for q in (j.get(key) or []) if isinstance(q, str) and os.path.isfile(q)]


def item(key, step, title, desc, pats, kind='file', extra_src=None):   # extra_src＝[(檔案, 說明)]：這些檔比輸出新也算過期（K11：平台／字幕／響度設定改在 settings.json）
    rec = steps.get(step, {}) or {}; why = ''
    st = rec.get('state', '')
    fl = files(pats) if pats else []
    for q in placed_files(key):   # onb34：搬到「影片/Atro」的輸出（exports 不留）仍算這一項的檔，狀態與過期照樣判斷
        if q not in [x['path'] for x in fl]: fl.append({'path': q, 'name': os.path.basename(q), 'size_mb': round(os.path.getsize(q) / 1048576, 2), 'at': ts(os.path.getmtime(q)), '_t': os.path.getmtime(q)})
    newest = max([f['_t'] for f in fl], default=0)
    at = rec.get('ended') if st in ('done', 'failed') else ''
    if st == 'running': state = 'running'
    elif st == 'failed': state = 'failed'
    elif st == 'done' or (kind == 'file' and fl):
        state = 'done'
        if not at: at = ts(newest)
        base = newest if kind == 'file' and fl else parse_t(rec.get('ended', ''))
        if SRC_T and base and base + 1 < SRC_T: state = 'stale'
        else:
            for f, w in extra_src or []:
                if mtime(f) and base and base + 1 < mtime(f): state = 'stale'; why = '%s在 %s 改過，這份是改之前輸出的' % (w, ts(mtime(f))[5:16]); break
    else: state = 'none'
    detail = ''
    if state == 'failed': detail = str(rec.get('note') or last_line(step))[:300]
    elif state == 'running': detail = last_line(step)
    elif state == 'stale': detail = why or '剪輯清單在 %s 改過，這份是改之前輸出的' % ts(SRC_T)[5:16]
    elif state == 'done' and rec.get('note') and kind == 'file': detail = str(rec['note'])[:300]
    for f in fl: f.pop('_t', None)
    return {'key': key, 'step': step, 'title': title, 'desc': desc, 'state': state, 'at': at, 'seconds': rec.get('seconds'), 'files': fl, 'detail': detail, 'verdict': None}


V = verify_rows()
if LAYOUT == 'talk':
    _cap = [(P('captions', f), w) for f, w in zip(common.EXPORT_CAP_SRC, ('字幕', '字幕樣式'))]   # -77 再檢查：輸出之後只改字幕（改字、樣式）也算過期（交棒檔附字幕檔、MP4 燒字幕）
    items = [item('project', 'project', '匯出到剪輯軟體', 'Premiere XML＋Final Cut FCPXML：把剪好的多機時間軸匯出到剪輯軟體精修（DaVinci Resolve 也匯入同一份 XML）。', ['*.xml', '*.fcpxml', '*.fcpxmld'], extra_src=_cap),
             item('mp4', 'mp4', '輸出影片', '依剪輯清單從原始素材逐段抽出、硬體編碼、串接；主混音依刪除段拼接。長片要花一段時間，中斷再按會沿用已做好的段。', ['*.mp4', '*.mov'], extra_src=_cap)]
else:
    items = [item('reel_mp4', 'reel_mp4', '直式影片', '9:16 整支影片：每段照故事裡的構圖裁切、縮放、速度，聲音接起來。', ['*_reel.mp4', '*_reel_1x1.mp4', '*_reel_4x5.mp4', '*_cover.jpg', '*.mp4', '*.mov'], extra_src=[(common.rpath(PROJ, 'settings.json'), '輸出設定（平台、字幕、響度）')]),   # 外殼 export_run {step:'reel_mp4'} 直接跑 reel_render.py（不經 run_pipeline，run_state 沒紀錄 → 狀態看檔案時間）
             item('edl', 'project', '匯出到剪輯軟體', 'Premiere XML＋Final Cut FCPXML：把影片剪輯時間軸匯出到剪輯軟體精修（DaVinci Resolve 也匯入同一份 XML）。', ['*.xml', '*.fcpxml'])]   # 交付前驗證 2026-11-05 作者從輸出視窗移除（verify 步驟本身保留，App 自我檢查還在用）
if LAYOUT == 'reel':                                             # H1：橫式影片剪輯的成片卡片不叫直式
    _o = spec.get('output') or {}
    if int(_o.get('width') or 0) > int(_o.get('height') or 0): items[0].update(title='橫式影片', desc='整支影片：每段照故事裡的構圖裁切、縮放、速度，聲音接起來。')
HC = P('run_logs', 'handoff_check.json')        # 交棒檢查結果（2026-11-13 handoff_check.py）：比這次交棒檔新才附上
for it in items:
    if it['key'] == 'project' and LAYOUT == 'talk' and os.path.exists(HC):
        try:
            hc = common.load_json(HC); xs = [mtime(f.get('file', '')) for f in hc.get('files') or []]
            if xs and all(xs) and mtime(HC) + 1 >= max(xs): it['check'] = hc        # 檢查過的檔之後又被重新輸出（沒經過檢查）就不顯示
        except Exception: pass
    if it['key'] == 'verify':
        done = [v for v in V if v['status'] != 'todo']; bad = [v for v in done if v['status'] == 'fail']
        if done: it['verdict'] = 'fail' if bad else 'pass'
        if it['state'] == 'none' and done: it['state'] = 'done'; it['at'] = max(v['checked'] for v in done)
        if it['state'] in ('done', 'stale') and done:
            it['detail'] = ('%d 項未通過：%s' % (len(bad), '；'.join(b['id'].split('_')[0] + ' ' + b['detail'] for b in bad))) if bad else '%d 項都通過' % len(done)
            if it['state'] == 'stale': it['detail'] = '剪輯清單改過，要重新驗證。上次：' + it['detail']

# MP4 輸出設定（專案設定「輸出影片（Export）」模組 deliver.export 的參數）
mod = next((m for m in T['modules'] if m['id'] == 'deliver.export'), {'params': []})
params = []
for i, p in enumerate(mod.get('params', [])):
    if not p.get('path'): continue
    v = common.get_path(spec, p['path'])
    params.append({'key': p['path'].split('.')[-1], 'path': p['path'], 'idx': i, 'label': p.get('label', ''), 'short': p.get('short', ''), 'hint': p.get('hint', ''), 'options': p.get('options', []), 'value': v if v not in (None, '') else p.get('default', '')})
md = (logic.get('modules') or {}).get('deliver.export') or {}
settings = {pp['key']: pp['value'] for pp in params}
settings.update(out_dir=EXP, module='deliver.export', params=params, doc={'instructions': md.get('instructions', ''), 'status': md.get('status'), 'note': md.get('note', '')},
                size='%s×%s %s fps' % ((spec.get('output') or {}).get('width', '?'), (spec.get('output') or {}).get('height', '?'),
                                     round(int((spec.get('output') or {}).get('fps_num', 0) or 0) / int((spec.get('output') or {}).get('fps_den', 1) or 1), 3)))
pm = next((m for m in T['modules'] if m['id'] == 'deliver.project_file'), {'params': []})   # 匯出到剪輯軟體的勾選格式（deliver.project.targets；模組 id 是 deliver.project_file，值存 deliver.project.targets）
tgi = next((i for i, p in enumerate(pm.get('params', [])) if p.get('path') == 'deliver.project.targets'), None)
if tgi is not None:
    tgv = common.get_path(spec, 'deliver.project.targets'); tgd = pm['params'][tgi].get('default')
    settings['targets'] = {'idx': tgi, 'module': 'deliver.project_file', 'value': tgv if isinstance(tgv, list) else tgd}
if LAYOUT == 'talk':                                                    # colfix：輸出視窗的〔含標記〕勾選＋漂移切段提示（同事回報：標記想關、多機被切成一段段）
    mkm = next((m for m in T['modules'] if any(p.get('path') == 'deliver.project.markers' for p in m.get('params', []))), None)
    if mkm:                                                             # 參數在「多機排列」模組（只在輸出時用到，改它不會讓流程過期）；explicit＝這個專案自己設過（logic.json 有覆蓋）
        settings['markers'] = {'idx': next(i for i, p in enumerate(mkm['params']) if p.get('path') == 'deliver.project.markers'), 'module': mkm['id'],
                               'value': common.get_path(spec, 'deliver.project.markers', True) is not False, 'explicit': 'deliver.project.markers' in (logic.get('params') or {})}
    try:                                                                # 漂移修正開著且真的會切：每台最多切成幾段（片段最長 common.drift_chunk_s；FCP 多機位的角度照這個長度切）
        import math
        _oc = spec.get('output') or {}; _fq = int(_oc.get('fps_num', 30) or 30) / int(_oc.get('fps_den', 1) or 1); _pc = spec.get('podcast') or {}
        _cf = P('speaker_switch', 'cutlist_final.json'); _tot = sum(int(c.get('frames', 0) or 0) for c in (common.load_json(_cf).get('clips') or [])) / _fq if os.path.exists(_cf) else 0
        _src = ([_pc['wide']['camera']] if (_pc.get('wide') or {}).get('camera') else []) + [g['source'] for g in common.cam_groups(_pc)]
        _n = [int(math.ceil(_tot / common.drift_chunk_s(common.cam_sync(_pc, s_)[1], _fq))) for s_ in _src if common.cam_sync(_pc, s_)[1]] if _tot > 0 else []
        settings['drift'] = {'on': common.get_path(spec, 'podcast.sync.drift_check', True) is not False, 'cams': len([n for n in _n if n >= 2]), 'chunks': max(_n + [0])}
    except Exception: pass
running = next(({'step': k, 'key': next((i['key'] for i in items if i['step'] == k), None)} for k, r in steps.items() if (r or {}).get('state') == 'running'), None)
PUB = None                                                              # exp12：訪談「發佈影片」頁要的資料（平台、YouTube 設定、長度、響度有沒有標準化、字幕檔）
if LAYOUT == 'talk':
    try:
        import reel_audio
        oc = spec.get('output') or {}; fq = int(oc.get('fps_num', 30) or 30) / int(oc.get('fps_den', 1) or 1)
        cf = P('speaker_switch', 'cutlist_final.json'); tot = sum(int(c.get('frames', 0) or 0) for c in (common.load_json(cf).get('clips') or [])) / fq if os.path.exists(cf) else 0
        PUB = {'platform': common.talk_platform(spec), 'youtube': common.talk_youtube(oc.get('width'), oc.get('height'), fq), 'total_s': round(tot, 2),
               'bus_on': reel_audio.bus_on(spec), 'srt': os.path.exists(P('captions', 'captions.srt')), 'w': oc.get('width'), 'h': oc.get('height'), 'fps': round(fq, 3)}
        try:                                                            # exportsync：輸出前素材檢查（幀率／機位不一致／可變幀率／聲音取樣率）；locked＝已剪過、幀率不能改（只建議不給改）
            _cl = common.load_json(common.final_cutlist(PROJ)) if os.path.exists(common.final_cutlist(PROJ)) else {}
            PUB['media'] = common.media_check(spec, PROJ, sorted(set(c['source'] for c in (_cl.get('clips') or []) if c.get('source'))), common.load_tools().get('ffprobe', 'ffprobe'))
            PUB['locked'] = bool(common.fps_edit_files(PROJ))
        except Exception as e: PUB['media_error'] = str(e)[:200]
    except Exception as e: PUB = {'error': str(e)[:200]}
BASE = common.export_base(PROJ)   # ui87：輸出檔的主檔名（reel_render／reel_xml／export_mp4 同一個公式）；輸出視窗「檔名」欄的預設值
DN = {'items': [], 'running': False}                                              # N3：降噪還沒處理完的軌（輸出視窗檢查列提示「現在輸出會用原音」）；只在訪談版面
if LAYOUT == 'talk':
    try:
        import reel_audio; DN = reel_audio.dn_pending(PROJ)
    except Exception: pass
print(json.dumps({'layout': LAYOUT, 'mode': MODE, 'dn': DN, 'base': BASE, 'name': os.path.basename(os.path.normpath(PROJ)), 'proj': PROJ.replace('\\', '/'),
                  'src': {'path': src, 'at': ts(SRC_T)}, 'running': running, 'items': items, 'verify': V, 'settings': settings, 'platforms': reel_text.PLATFORMS, 'presets': reel_text.EXPORT_PRESETS, 'pub': PUB}, ensure_ascii=False))
