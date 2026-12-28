"""atro-alg 的輸入清單前處理（開源）：只決定「哪些檔案、哪些路徑」交給 atro-alg 讀、量原始特徵（音量、臉部），不含任何演算法與參數。
＝公開版唯一的「開源薄殼」（2026-12-05 pubalg）：MODULES 每支的前處理／分段呼叫／後處理都在這裡；保密的 core/<模組>.py 只剩 Python 版本體（過渡期標準答案）
並引用這裡的函式。公開版沒有那些 .py：流程步驟（run_pipeline）、漏斗（gen_windows）、App（alg_direct.js）改走 `alg_prepare.py run <模組>`，
一律叫 atro-alg（不看引擎設定）；找不到 atro-alg＝白話提示（ex.needAlg），手動剪輯與輸出不受影響。
用法：python -I core/alg_prepare.py <模組> --project <專案資料夾> [該模組的其他參數]　→ 寫 <專案>/.alg/<模組>.in.json，印清單路徑。"""
import hashlib, json, os, re, shutil, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common

MODULES = ('decide', 'cut_refine', 'join_smooth', 'select_pipeline', 'draft_cutlist', 'speaker_switch', 'cam_assign', 'talk_cleanup', 'funnel',
           'habits_learn')            # 有流程／App 入口的保密模組（switch_content 經 speaker_switch、vlmlib 經 select_pipeline、automix 經 common.am_*，沒有自己的入口）
JPG_SIZE = 640                      # funnel/frames 畫面快取的長邊像素（檔案格式；漏斗 L1 順存、格子圖、臉部抽特徵共用）


# ============================ 開源抽特徵（漏斗、短片挑畫面共用；只抽原始量，不判斷）============================
def frame_path(proj, fp_id, t):
    """L1 順便存的 640 px 畫面路徑（指紋 id＋取樣秒；同一支素材換專案、搬檔不影響名字）。"""
    return os.path.join(proj, 'funnel', 'frames', '%s_%s.jpg' % (fp_id or 'nofp', ('%.3f' % t).rstrip('0').rstrip('.')))


def load_rgb(path):
    import cv2, numpy as np
    try: img = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)        # wininst：不用 cv2.imread／imwrite——Windows 上非 ASCII 路徑讀寫都失敗（預設專案位置「影片\Atro\專案」就含中文），快取永遠不中
    except Exception: img = None
    return None if img is None else cv2.cvtColor(img, cv2.COLOR_BGR2RGB)


def save_jpg(path, img, quality=90):
    """BGR 圖存成 JPEG（先編碼再用 Python 寫檔，路徑含中文也寫得進去）。存不了回 False，不丟例外。"""
    import cv2
    try:
        ok, buf = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, quality])
        if not ok: return False
        buf.tofile(path); return True
    except Exception: return False


def _jpg_dims(dw, dh):
    """顯示尺寸 → 抓圖尺寸（長邊 JPG_SIZE、雙數）。"""
    if not dw or not dh: return 0, 0
    s = JPG_SIZE / float(max(dw, dh))
    return max(2, int(round(dw * s / 2)) * 2), max(2, int(round(dh * s / 2)) * 2)


def grab_rgb(proj, row, t, fp_id=None):
    """畫面來源：funnel/frames 的 640 px JPEG（L1 順存）；沒有（只有 .xmp 的數字、換了專案）→ 用 ffmpeg 單張抽（Mac 大畫面走 VideoToolbox）。回 (rgb｜None, 來源 'jpg'|'grab')。"""
    import perf
    jp = frame_path(proj, fp_id, t) if fp_id else None
    if jp and os.path.exists(jp):
        rgb = load_rgb(jp)
        if rgb is not None: return rgb, 'jpg'
    import cv2, numpy as np
    ff = common.load_tools().get('ffmpeg', 'ffmpeg')
    W, H = _jpg_dims(row.get('w'), row.get('h'))
    if not W: return None, 'grab'
    cmd = [ff, '-v', 'error', '-nostdin', '-noaccurate_seek', '-ss', '%.3f' % t, '-i', row['abs'], '-an', '-sn', '-frames:v', '1', '-vf', 'scale=%d:%d' % (W, H), '-f', 'image2pipe', '-c:v', 'bmp', '-']
    hw = sys.platform == 'darwin' and (row.get('w') or 0) * (row.get('h') or 0) > 1920 * 1080
    if hw: cmd = cmd[:3] + ['-hwaccel', 'videotoolbox'] + cmd[3:]
    rc, buf, _ = perf.run(cmd, timeout=120)
    if hw and not buf: rc, buf, _ = perf.run([a for a in cmd if a not in ('-hwaccel', 'videotoolbox')], timeout=120)
    if not buf: return None, 'grab'
    img = cv2.imdecode(np.frombuffer(buf, np.uint8), cv2.IMREAD_COLOR)
    if img is None: return None, 'grab'
    jp and os.makedirs(os.path.dirname(jp), exist_ok=True)
    if jp: save_jpg(jp, img)                                                                 # 補存起來，格子圖與下次都用得到
    return cv2.cvtColor(img, cv2.COLOR_BGR2RGB), 'grab'


def face_engines(p):
    """臉框、臉特徵點、人物姿勢三個 MediaPipe 引擎；參數（p）由 Rust 工作單給。缺模型／沒裝 mediapipe 丟 RuntimeError。"""
    import mp_face
    from mediapipe.tasks.python import BaseOptions, vision
    eng = {'det': mp_face.load_engine('detect'), 'lm': mp_face.load_engine('landmark', max_faces=p['lm_faces'])}
    with open(mp_face.model_path('pose_landmarker'), 'rb') as fh: buf = fh.read()
    eng['pose'] = vision.PoseLandmarker.create_from_options(vision.PoseLandmarkerOptions(
        base_options=BaseOptions(model_asset_buffer=buf), running_mode=vision.RunningMode.IMAGE, num_poses=1, min_pose_detection_confidence=p['pose_conf']))
    eng['mp'] = eng['det']['mp']
    return eng


def face_raw(eng, rgb, p):
    """一張 RGB → 原始特徵：臉框（依高度大到小）、最大幾張臉放大裁切後的特徵點結果、姿勢點 [x, y, visibility]。不判斷、不打分。"""
    import mp_face
    import numpy as np
    H, W = rgb.shape[:2]
    faces = sorted(mp_face.analyze_rgb(eng['det'], rgb), key=lambda f: -(f['box'][3] - f['box'][1]))
    lms = []
    for f in faces[:p['max_lm_faces']]:
        x1, y1, x2, y2 = f['box']; cx, cy = (x1 + x2) / 2 * W, (y1 + y2) / 2 * H
        side = max((x2 - x1) * W, (y2 - y1) * H) * p['expand']; side = min(max(p['min_side'], side), float(min(W, H)))
        ox = int(round(min(max(cx - side / 2, 0), W - side))); oy = int(round(min(max(cy - side / 2, 0), H - side))); sd = int(round(side))
        lm = mp_face._analyze_one(eng['lm'], rgb[oy:oy + sd, ox:ox + sd])
        lms.append([{k: g.get(k) for k in ('box', 'smile', 'yaw', 'pitch')} for g in lm or []])
    pose = None
    try:
        res = eng['pose'].detect(eng['mp'].Image(image_format=eng['mp'].ImageFormat.SRGB, data=np.ascontiguousarray(rgb)))
        if res.pose_landmarks: pose = [[q.x, q.y, getattr(q, 'visibility', 1.0)] for q in res.pose_landmarks[0]]
    except Exception: pose = None
    return {'faces': [f['box'] for f in faces], 'lm': lms, 'pose': pose}


def levels(spec, proj):
    """音量包絡（Python 版與前處理共用）：有 talk/lv_cut.json（最後使用的聲音檔的包絡，已換算成錄音機時間）就用它；
    否則 lv_main（已對齊錄音機時間的主混音包絡；快取認檔，換主混音或偏移就重量，2026-11-04）。回 (包絡, 檔案路徑)。"""
    T = os.path.join(proj, 'talk')
    lvp = os.path.join(T, 'lv_cut.json')
    mp = os.path.join(T, 'lv_main.json')
    if os.path.exists(lvp):
        try:
            x = json.load(open(lvp))
            if isinstance(x, list) and x: return x, lvp
        except Exception: pass                                               # -77 再檢查：寫到一半／讀不到＝當成沒有，改用主混音包絡（以前丟 JSON 錯誤）
        print('⚠ ' + common.msg('cutq.badLvCut'), flush=True)
    _mp = common.main_audio(spec, proj)
    _mch = common.main_channel(spec, _mp)
    return common.cached_levels(mp, _mp, lambda: common.track_levels(_mp, _mch, None, common.load_tools().get('ffmpeg', 'ffmpeg'), 0.0, None), common.lv_extra(_mch)), mp


def prepare_decide(proj, args, force=False):
    out = os.path.join(proj, 'pipeline_out')
    paths = {'state': os.path.join(out, 'state.json'), 'windows': os.path.join(proj, 'windows.json')}
    if os.path.exists(os.path.join(out, 'speech.csv')): paths['speech'] = os.path.join(out, 'speech.csv')
    return common.alg_manifest(proj, 'decide', args, paths=paths)


def prepare_cut_refine(proj, args, force=False):
    """確保音量包絡在（缺／過期就現場量，同 Python 版），把實際檔案列進輸入清單（Rust 不回頭叫 Python）。"""
    spec = common.load_spec(proj)
    T = os.path.join(proj, 'talk')
    if os.path.exists(os.path.join(T, 'cleanup_plan.json')):                 # -77 再檢查：移除贅字的結果寫到一半（被取消／當機）＝白話說怎麼救，不丟 JSON 錯誤
        try:
            if not isinstance(common.load_json(os.path.join(T, 'cleanup_plan.json')), dict): raise ValueError
        except Exception: raise SystemExit(common.msg('cutq.badCleanup').replace('{f}', 'talk/cleanup_plan.json'))
    _, lvp = levels(spec, proj)
    paths = {}
    if os.path.exists(os.path.join(T, 'cleanup_plan.json')): paths['cleanup_plan'] = os.path.join(T, 'cleanup_plan.json')
    for sp in common.get_path(spec, 'podcast.speakers', []):                       # 各麥克風軌的詞時間（有就列進去）
        tp = os.path.join(T, 'transcript_%s.json' % sp['name'])
        if os.path.exists(tp): paths['transcript:' + sp['name']] = tp
    return common.alg_manifest(proj, 'cut_refine', args, paths=paths, levels={'cut': lvp})


def prepare_join_smooth(proj, args, force=False):
    """算好主混音路徑（可能要現場對齊／自動混音，Rust 不回頭叫 Python）與 ffmpeg 路徑，列進輸入清單。"""
    spec, tools = common.load_spec(proj), common.load_tools()
    paths = {}
    cp = os.path.join(proj, 'talk', 'cleanup_plan.json')
    if os.path.exists(cp): paths['cleanup_plan'] = cp
    deps = [os.path.join(proj, 'project.json'), os.path.join(proj, 'logic.json'), cp]
    return common.alg_manifest(proj, 'join_smooth', args, paths=paths, extra={'main_audio': common.main_audio(spec, proj), 'ffmpeg': tools.get('ffmpeg', 'ffmpeg')}, deps=deps)


def prepare_select_pipeline(proj, args, force=False):
    """短片挑畫面：看圖模型網址／模型名、ffmpeg、抽圖濾鏡、每個窗口的素材絕對路徑、指紋、素材旁 .xmp 的 vlm／vlm_g 原始項；
    --story 時另附故事用到的素材 id（讀不到就附錯誤訊息，Rust 照 Python 版印 STORY_READ_FAIL）。不判斷要問哪些窗口。"""
    import xmp_sidecar as xs
    spec, tools = common.load_spec(proj), common.load_tools()
    win = common.load_json(os.path.join(proj, 'windows.json'))
    src = [common.source_path(spec, w) for w in win]
    fp, xmp = {}, {}
    for a in dict.fromkeys(src):
        try: f = xs.fp_cached(a, proj)
        except Exception: f = None
        if f: fp[a] = f.get('id')
        try: rec = xs.load(a, proj, f) if f else None
        except Exception: rec = None
        secs = (rec or {}).get('sections') or {}
        xmp[a] = {n: {'ver': secs[n].get('ver'), 'data': secs[n].get('data')} for n in ('vlm', 'vlm_g') if isinstance(secs.get(n), dict)}
    extra = {'vlm': {'url': tools['vlm']['url'], 'model': tools['vlm']['model']}, 'ffmpeg': tools['ffmpeg'], 'vf': common.thumb_vf(spec),
             'src': src, 'fp': fp, 'xmp': xmp}
    if '--story' in args:
        try:
            import reel_data
            st_ = common.load_json(common.rpath(proj, 'story.json')); st_ = st_.get('story', []) if isinstance(st_, dict) else st_
            extra['story'] = {'ids': sorted({s_.get('media') for s_ in st_}, key=lambda x: (x is None, str(x)))}
            extra['mids'] = {w['source']: reel_data.media_id(w['source']) for w in win if w.get('source')}
        except Exception as e: extra['story'] = {'err': str(e)}
    deps = [os.path.join(proj, 'project.json'), os.path.join(proj, 'windows.json')]
    return common.alg_manifest(proj, 'select_pipeline', args, paths={}, extra=extra, deps=deps)


def _sp_file(proj, name):
    return os.path.join(proj, '.alg', 'select_pipeline.%s.json' % name)


def _sp_faces(proj):
    """依 Rust 的工作單（.alg/select_pipeline.l2job.json）抽每窗頭中尾 3 張的臉部原始特徵 → l2raw。引擎先載（同 Python 版：載不起來＝整段改舊流程）。"""
    job = common.load_json(_sp_file(proj, 'l2job')); p = job['params']
    try: eng = face_engines(p)
    except Exception as e:
        common.save_json(_sp_file(proj, 'l2raw'), {'skip': str(e)}, ensure_ascii=False); return
    items = []
    for it in job['items']:
        row, pts = {'abs': it['abs'], 'w': it['w'], 'h': it['h']}, []
        for t in it['ts']:
            rgb, via = grab_rgb(proj, row, t, it.get('fp_id'))
            pts.append(None if rgb is None else face_raw(eng, rgb, p))
        items.append({'pts': pts})
    common.save_json(_sp_file(proj, 'l2raw'), {'items': items}, ensure_ascii=False)


def call_select_pipeline(exe, module, argv, env=None, out=None):
    """取代「叫一次 atro-alg」：Rust 第一段（第一次確認）→ 抽臉部（要 L2 時）→ Rust 第二段 → 寫 .xmp → perf → 印最後一行；
    --only／--story 補做完重算 table.csv。both 模式（輸出加 .rust）不寫 .xmp、不記 perf、不重算（標準答案那邊會做）。"""
    t_start = time.time()
    proj, rest = common.parse_project(argv)
    write = not (env or {}).get('ATRO_ALG_OUT_SUFFIX')
    if out and os.path.exists(out): os.remove(out)
    def say(lines):
        if out:
            with open(out, 'a', encoding='utf-8', newline='') as fh: fh.write(''.join(x + '\n' for x in lines))
        else:
            for x in lines: print(x, flush=True)
    def one(stage):
        args = list(argv) + ['--stage', stage]
        if not out: return common._alg_call(exe, module, args, env=env)
        part = out + '.part'
        rc = common._alg_call(exe, module, args, env=env, out=part)
        with open(part, encoding='utf-8') as fh: say([x.rstrip('\n') for x in fh.readlines()])
        os.remove(part)
        return rc
    rc = one('a')
    if rc: return rc
    if common.load_json(_sp_file(proj, 'res')).get('next') == 'done': return 0          # ONLY_NOTHING
    if os.path.exists(_sp_file(proj, 'l2job')): _sp_faces(proj)
    rc = one('b')
    if rc: return rc
    res = common.load_json(_sp_file(proj, 'res'))
    xf = _sp_file(proj, 'xmp'); lines = []
    ups = common.load_json(xf) if os.path.exists(xf) else []
    if os.path.exists(xf): os.remove(xf)
    if write:
        import xmp_sidecar as xs
        for u in ups:
            try: xs.put(u['abs'], proj, {u['name']: (u['ver'], xs.win_merge(xs.get(u['abs'], proj, u['name'], u['ver']), u['items']))})
            except Exception as e: lines.append('XMP_WRITE_FAIL %s %s' % (os.path.basename(u['abs']), e))
    say(lines)
    if write:
        import perf
        perf.record(proj, 'vlm', '', time.time() - t_start, **res.get('perf', {}))
    say([res['line']])
    if write and ('--only' in rest or '--story' in rest):                               # 插隊補做完：重算 table.csv（pending → include／maybe／exclude）
        here = os.path.dirname(os.path.abspath(__file__))
        dp = os.path.join(here, 'decide.py')
        cmd = [dp, '--project', proj] if os.path.exists(dp) else [os.path.join(here, 'alg_prepare.py'), 'run', 'decide', '--project', proj]
        subprocess.run([sys.executable, '-I', '-X', 'utf8'] + cmd, check=False)
    return 0


def _loc(key):
    """介面字串（locales/zh-TW.json；缺就回鍵名，同 draft_cutlist.T）。"""
    try:
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'locales', 'zh-TW.json'), encoding='utf-8') as fh: return json.load(fh).get(key) or key
    except Exception: return key


def prepare_draft_cutlist(proj, args, force=False):
    """短片初剪：要跟拍的音樂（reel/music.json 的 beat_grid.music，沒設＝第一條未靜音的音樂；同時間軸〔對齊節拍格〕）、
    它的拍點（beat_detect，開源）、ffmpeg、片段備註標籤。不指定目標總長時不跟拍（同 Python 版，不量拍點）。"""
    spec = common.load_spec(proj)
    extra = {'ffmpeg': common.load_tools().get('ffmpeg', 'ffmpeg'), 'music': None,
             'loc': {k: _loc('reel.draft.' + k) for k in ('hook', 'end', 'beat')}}
    if spec['output'].get('target_enabled', True) is not False:
        try:
            import reel_data, beat_detect
            mus, g = reel_data.read_music_doc(proj)
            mus = [m for m in mus if m.get('kind') != 'sfx']
            m = next((x for x in mus if str(x.get('id')) == str(g.get('music'))), None) or next((x for x in mus if not x.get('mute')), None)
            if m:
                ab = m['file'] if os.path.isabs(m['file']) else os.path.normpath(os.path.join(proj, m['file']))
                b = beat_detect.run(proj, ab)
                extra['music'] = {'m': m, 'g': g, 'abs': ab, 'b': {k: b.get(k) for k in ('ok', 'beats', 'dur')}}
        except Exception: extra['music'] = None
    deps = [os.path.join(proj, 'project.json'), os.path.join(proj, 'windows.json'), os.path.join(proj, 'pipeline_out', 'table.csv')]
    return common.alg_manifest(proj, 'draft_cutlist', args, paths={}, extra=extra, deps=deps)


def finish_draft_cutlist(proj, args):
    """REEL 專案：草稿換上時間軸（story.json 優先於草稿，不寫的話已有片段時看不到新排的）；先驗過再刪舊檔再存（同 Python 版）。"""
    spec = common.load_spec(proj)
    if 'REEL' not in str(spec.get('mode', '')).upper(): return
    try:
        import reel_data, reel_edit
        clips = common.load_json(os.path.join(proj, 'cutlist_draft.json'))['clips']
        media, _ = reel_data.load_media(proj, spec, thumbs=False)
        st = reel_data.story_from_cutlist({'clips': clips}, media, common.fps(spec))
        res = reel_edit.run(proj, {'op': 'validate', 'story': st})
        if res.get('ok'):
            sf = common.rpath(proj, 'story.json')
            if os.path.exists(sf): os.remove(sf)
            res = reel_edit.run(proj, {'op': 'save', 'story': st})
        print('已換上時間軸：%d 段' % len(st) if res.get('ok') else '沒換上時間軸：%s' % '；'.join(map(str, res.get('errors') or [])), flush=True)
    except Exception as e:
        print('沒換上時間軸：%s' % e, flush=True)


# ============================ speaker_switch（招牌切機位；content 引擎的畫面分析在開源 mp_face）============================
def ss_levels(proj, spec, sp, ffmpeg, start, end, use_cache):
    """講話者音量包絡（對齊來源、快取 speaker_switch/levels_*.json、ffmpeg 量測）。Python 版 speaker_switch.get_levels 也是這支。"""
    a = sp['audio']
    if a.get('offset_s') or a.get('drift_ppm'): a = common.spk_audio(spec, proj, sp, ffmpeg)    # mix90：時鐘不同的收音來源 → 對齊錄音機時間的檔
    path = a['file'] if os.path.isabs(a['file']) else os.path.join(common.media_dir(spec), a['file'])
    key = re.sub(r'[^A-Za-z0-9_.-]', '_', '%s_%s_%s_%s_%s' % (os.path.basename(path), a.get('channel'), a.get('stream'), start, end))
    cache = os.path.join(proj, 'speaker_switch', 'levels_%s.json' % key)
    sig = [os.path.getsize(path), int(os.path.getmtime(path))]
    if use_cache and os.path.exists(cache):
        c = common.load_json(cache)
        if c.get('sig') == sig:
            return c['db']
    db = common.track_levels(path, a.get('channel'), a.get('stream'), ffmpeg, start, end)
    os.makedirs(os.path.dirname(cache), exist_ok=True)
    json.dump({'sig': sig, 'db': [round(x, 2) for x in db]}, open(cache, 'w'))
    return db


def _npy_f8(path, xs):
    """一維 float64 .npy（計畫決定 9：新增的逐格資料一律 .npy）；不 import numpy。"""
    import array
    a = array.array('d', xs)
    if sys.byteorder != 'little': a.byteswap()
    h = "{'descr': '<f8', 'fortran_order': False, 'shape': (%d,), }" % len(a)
    h += ' ' * ((64 - (10 + len(h) + 1) % 64) % 64) + '\n'
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(b'\x93NUMPY\x01\x00' + len(h).to_bytes(2, 'little') + h.encode('latin1')); f.write(a.tobytes())


def _probe_dur(tools, path):
    """ffprobe 檔長（秒）；讀不到＝None。"""
    return common.media_dur(path, tools.get('ffprobe'))


def ss_main_dur(proj, spec, tools, start):
    """主混音從時間軸起點算起還有幾秒（只在 start>0 時比檔長短）；讀不到＝None。"""
    try: d = _probe_dur(tools, common.main_audio(spec, proj, tools.get('ffmpeg', 'ffmpeg')))
    except Exception: d = None
    return None if d is None else d - max(0.0, start)


def ss_fit(proj, spec, tools, spk, levels, start, end=None):
    """時間軸長度＝總混音涵蓋範圍（-77）：各軌音量包絡裁／補到同一個長度，Python／Rust 兩版引擎都吃這份。
    分軌比總混音晚停＝裁掉（後面沒有主音訊可放，匯出會指到總混音檔尾之後）；比總混音早停＝之後當作這個人沒講話，機位和總混音照常
    （以前跟著最早停的分軌結束，一台相機先停就丟掉後面整段）。沒有總混音、或自動混音（由分軌做的）＝以最長的分軌為準。"""
    F, fps = common.FRAME_S, common.fps(spec)
    pad = int(round(-start / F)) if start < 0 else 0
    offs = [int(round(s.get('audio_offset_s', 0) / F)) for s in spk]            # 每軌前面補（負＝裁）幾格，同 speaker_switch
    ends = [max(0, len(x) + pad + o) for x, o in zip(levels, offs)]; n = max(ends)
    root = common.load_spec(common.parent_root(proj))
    d = None if common.automix_on(root) else ss_main_dur(proj, spec, tools, 0.0)
    lim = round(-start * fps) + int(d * fps + 1e-6) if d else 0      # 時間軸最多幾格（總混音長度捨去到整格，同多機位匯出）
    if lim > 0:
        n = int(lim / fps / F) + 2
        while round(n * F * fps) > lim: n -= 1
    if end is not None: n = min(n, int(round((end - start) / F)))
    over = min(ends) - n
    if over * F >= 0.5: print('分軌比總混音長 %.1f 秒：時間軸到總混音結尾為止（後面沒有總混音的聲音）' % (over * F), flush=True)
    v = dict(common.VAD_DEFAULTS, **(common.get_path(spec, 'podcast.vad', {}) or {})); out = []
    for s, x, o, e in zip(spk, levels, offs, ends):
        k = n - pad - o
        if (n - e) * F > 0.5: print('「%s」的分軌早停 %.1f 秒：之後當作沒有講話，機位和聲音照常到結尾' % (s.get('name', '?'), (n - e) * F), flush=True)
        seen = [-120.0] * (pad + o) + x if pad + o > 0 else x[-(pad + o):]
        out.append(x[:max(0, k)] if len(x) >= k else common.quiet_tail(x, k, v, seen))
    return out


def prepare_speaker_switch(proj, args, force=False):
    """各講話者音量包絡寫成 .alg/speaker_switch.lv<i>.npy、共用麥判斷用的收音鍵（normcase 絕對路徑）、機位檔長（ffprobe）、
    引擎（命令列＞環境變數＞專案＞App 設定）、主混音長度（只有略過判斷時）；content 引擎另備畫面分析快取（mp_face）與逐字稿路徑。不含任何判斷參數。"""
    FRAME_S = common.FRAME_S
    spec, tools = common.load_spec(proj), common.load_tools()
    pod = spec['podcast']
    start = float(args[args.index('--start') + 1]) if '--start' in args else float(pod.get('start_s') or 0.0)
    end = float(args[args.index('--end') + 1]) if '--end' in args else None
    use_cache = '--no-cache' not in args
    explicit = args[args.index('--engine') + 1] if '--engine' in args else None
    if not explicit and not os.environ.get('EDITDESK_SWITCH_ENGINE'): explicit = (pod.get('switch') or {}).get('engine')
    extra = {'engine': common.exp_switch_engine(explicit)}
    extra['switch_over'] = common.content_switch_over(proj, spec) if extra['engine'] == 'content' else {}
    levels = {}
    spk = [s for s in pod['speakers'] if (s.get('audio') or {}).get('file')]
    if (spec.get('sub') and not spec['sub'].get('blank')) or not spk:
        extra['main_dur'] = ss_main_dur(proj, spec, tools, start)
    else:
        levels_mem = ss_fit(proj, spec, tools, spk, [ss_levels(proj, spec, s, tools['ffmpeg'], max(0.0, start), end, use_cache) for s in spk], start, end)
        for i, lv in enumerate(levels_mem):
            levels[str(i)] = os.path.join(proj, '.alg', 'speaker_switch.lv%d.npy' % i); _npy_f8(levels[str(i)], lv)
        def _ak(s_):
            a_ = s_.get('audio') or {}; f_ = a_.get('file') or ''
            return [os.path.normcase(os.path.abspath(f_ if os.path.isabs(f_) else os.path.join(common.media_dir(spec), f_))), a_.get('channel'), a_.get('stream')]
        extra['audio_keys'] = [_ak(s) for s in spk]
        if extra['engine'] == 'content':          # content 引擎：畫面分析（開源 mp_face）＋逐字稿路徑；判斷在 atro-alg
            lens = [len(x) for x in levels_mem]
            if start < 0: lens = [x + int(round(-start / FRAME_S)) for x in lens]
            for i, s in enumerate(spk):
                off = int(round(s.get('audio_offset_s', 0) / FRAME_S))
                lens[i] = lens[i] + off if off > 0 else max(0, lens[i] + off) if off < 0 else lens[i]
            n = min(lens)
            cam_of = [next(j for j in range(len(spk)) if spk[i].get('camera') and spk[j].get('camera') == spk[i]['camera']) if spk[i].get('camera') else i for i in range(len(spk))]
            cams = []
            for i in sorted(set(cam_of)):
                s = spk[i]
                if s.get('camera'): cams.append((i, s['name'], s['camera'], float(s.get('camera_offset_s') or 0), float(s.get('camera_drift_ppm') or 0)))
            paths, mot = {}, {}
            if (pod.get('wide') or {}).get('camera'):
                import mp_face
                mot = mp_face.load_motion(proj, spec, tools, cams, n * FRAME_S, start, use_cache, paths=paths)
            mo = []
            for k, v in mot.items():
                if k not in paths:
                    paths[k] = os.path.join(proj, '.alg', 'speaker_switch.motion%d.json' % k); common.save_json(paths[k], v, ensure_ascii=False)
                mo.append([k, paths[k]])
            extra['motion'] = mo
            td = os.path.join(proj, 'talk'); tps = [os.path.join(td, 'transcript_mix.json')]
            if not os.path.exists(tps[0]):
                tps = [os.path.join(td, 'transcript_%s.json' % s['name']) for s in common.get_path(spec, 'podcast.speakers', []) or []]
            extra['transcripts'] = tps
    srcs = [s.get('camera') for s in pod.get('speakers') or []] + [(pod.get('wide') or {}).get('camera')] + \
           [c.get('file') for c in pod.get('cameras') or [] if isinstance(c, dict)]
    durs = {}
    for f in srcs:
        if f and isinstance(f, str) and f not in durs: durs[f] = _probe_dur(tools, os.path.join(common.media_dir(spec), f))
    extra['durs'] = durs
    return common.alg_manifest(proj, 'speaker_switch', args, levels=levels, extra=extra)


def sync_unsure_markers(pc, start, total_f, fps):
    """對齊未確認的檔 → 時間軸標記（§2.6：一支檔一個、放在它的開頭；紅＝低／無，藍＝中並寫「請確認」）。"""
    out, used = [], set()
    total_s = total_f / fps
    cams = {common._cam_path(x.get('camera')) for x in (pc.get('speakers') or []) + [pc.get('wide') or {}]}
    cams |= {common._cam_path(c.get('file')) for c in pc.get('cameras') or [] if isinstance(c, dict)}
    for key, u in (pc.get('sync_unsure') or {}).items():
        if not isinstance(u, dict) or u.get('confirmed'): continue
        f = str(u.get('file') or '')
        t = -common.cam_sync(pc, f)[0] - start if f and common._cam_path(f) in cams else 0.0      # 主混音／收音＝整支的事，放開頭
        t = round(max(0.0, min(t, total_s - 1 / fps)), 2)
        while t in used: t = round(t + 0.1, 2)                        # 同一秒兩支：錯開，預覽頁的「已確認」才分得開
        used.add(t)
        note = common.msg('ex.su.note') % (os.path.basename(f) or key, common.unsure_text(u))
        m = {'t_s': t, 'kind': 'sync_unsure', 'note': note}
        if u.get('level') == 'mid': m.update(color='blue', note=common.msg('ex.su.confirm') % note)
        out.append(m)
    return out


def _reroute_unsure(pc, clips, avoid, start, fps, dur_of, reason='sync_unsure'):
    """clips 裡用到沒把握機位的部分 → 換成那段時間有畫面的別台（全景優先）；都沒有＝黑畫面。回 (新清單, 換掉的格數)。"""
    w = pc.get('wide') or {}
    cands = ([('wide', w['camera'], w.get('offset_s'))] if w.get('camera') else []) + \
            [(g['key'], g['source'], g['offset_s']) for g in common.cam_groups(pc) if g['source'] != w.get('camera')]
    covers = [(key, [iv for iv in common.cam_cover(pc, src, off, dur_of) if common._cam_path(iv[2]) not in avoid]) for key, src, off in cands]
    out, t, changed = [], 0, 0
    for c in clips:
        n = c['frames']; ra = start + t / fps; t += n
        if not c.get('source') or common._cam_path(c['source']) not in avoid: out.append(c); continue
        changed += n
        ivs = [(key, f, max(0, a), min(n, b)) for key, cv in covers for a, b, f, _ in common.cover_frames(cv, ra, fps)]      # 分檔接點那一格不留空（77-g2）
        ivs = [v for v in ivs if v[2] < v[3]]
        pts = sorted({0, n} | {p for v in ivs for p in v[2:]})
        for a, b in zip(pts, pts[1:]):
            hit = next((v for v in ivs if v[2] <= a and b <= v[3]), None)
            if not hit:
                out.append({'id': 0, 'source': None, 'in_s': 0.0, 'frames': b - a, 'speaker': None, 'camera': 'blank', 'reason': reason}); continue
            key, f = hit[0], hit[1]; rec = ra + a / fps; off, ppm = common.cam_sync(pc, f)
            out.append({'id': 0, 'source': f, 'in_s': round(max(0.0, rec + common.off_at(off, ppm, rec)), 4), 'frames': b - a,
                        'speaker': c.get('speaker'), 'camera': key, 'reason': reason})
    return _ss_join(out, fps), changed


def _ss_join(clips, fps):
    """同 speaker_switch：相鄰同機位且畫面連續就併（不做同機位跳剪），重編 id。"""
    merged = []
    for c in clips:
        pv = merged[-1] if merged else None
        if pv and pv['camera'] == c['camera'] and (c['camera'] == 'blank' or pv['source'] == c['source'] and abs(pv['in_s'] + pv['frames'] / fps - c['in_s']) < 2 / fps):
            pv['frames'] += c['frames']
        else: merged.append(dict(c))
    for i, c in enumerate(merged): c['id'] = i + 1
    return merged


SS_SINGLE = 'speaker_switch 略過（沒有分軌）：單一機位'


def _ss_is_single(spec, pc):
    """字幕專案（只有一支影片）或沒有任何講話者分軌＝不判斷切到誰，單一機位。"""
    return bool(spec.get('sub') and not spec['sub'].get('blank')) or not any((s.get('audio') or {}).get('file') for s in pc.get('speakers') or [])


def single_speaker_switch(proj, args):
    """沒有分軌可判斷講話者（或字幕專案）＝單一機位的清單，Python／Rust 兩版共用、不進引擎。回 True＝已處理。
    寫法跟引擎原本的一樣（全景優先，沒有就第一台有攝影機的；整條一段，長度＝主混音）。差別（-77）：
    那台比錄音機晚開（偏移為負）時引擎不產出，留下上一次的舊清單或沒有清單，下一步「套用剪輯」跟著壞 → 這裡照樣產出，
    那台沒畫面的部分（還沒開機／停錄空檔／錄完了）由「套用剪輯」改用別台有畫面的機位，都沒有＝黑畫面、聲音照常；
    拿不到主混音長度時，用最後一台攝影機停錄的時間。內容沒變就不動檔案。"""
    spec = common.load_spec(proj); pc = spec.get('podcast') or {}
    if '--start' in args or '--end' in args or not _ss_is_single(spec, pc): return False
    if spec.get('sub') and not spec['sub'].get('blank'): print('字幕專案：單一影片，略過機位判斷', flush=True)
    else:
        no = [s.get('name', '?') for s in pc.get('speakers') or []]
        if no: print('⚠ 有講話者沒有分軌聲音，自動切換略過：' + '、'.join(no), flush=True)
        print('⚠ 沒有任何講話者分軌（只有主混音）→ 跳過機位切換，維持單一機位（全景／第一台攝影機），請手動剪切', flush=True)
    tools, lens = common.load_tools(), {}
    def dur_of(f):
        if f not in lens: lens[f] = _probe_dur(tools, os.path.join(common.media_dir(spec), f))
        return lens[f]
    fps = common.fps(spec); start = float(pc.get('start_s') or 0.0); w = pc.get('wide') or {}
    cands = ([(w['camera'], float(w.get('offset_s') or 0))] if w.get('camera') else []) + [(g['source'], g['offset_s']) for g in common.cam_groups(pc) if g['source'] != w.get('camera')]
    cov = [common.cam_cover(pc, src, off, dur_of) for src, off in cands]          # 每台（含續錄檔）實際有畫面的時間
    dur = ss_main_dur(proj, spec, tools, start)
    dur = dur + max(0.0, -start) if dur and dur > 0 else max([iv[1] for cv in cov for iv in cv] + [start]) - start   # 沒有主混音＝到最後一台停錄為止
    n = int(dur * fps)
    if not cands or n <= 0: print('⚠ 無法產生單一機位的剪輯清單（缺機位／主混音長度），請手動處理', flush=True); return True
    cam, off = cands[0]
    p = os.path.join(proj, 'speaker_switch', 'cutlist.json'); rp = os.path.join(proj, 'speaker_switch', 'report.json')
    cl = {'version': 1, 'label': SS_SINGLE, 'start_s': start,
          'clips': [{'id': 1, 'source': cam, 'in_s': round(max(0.0, start + off), 4), 'frames': n, 'speaker': None, 'camera': 'wide', 'reason': 'no_tracks'}], 'markers': []}
    try: old = common.load_json(p) if os.path.exists(p) else None
    except Exception: old = None                                              # 寫到一半／讀不到＝重寫
    if not isinstance(old, dict) or dict(old, markers=[]) != cl:
        os.makedirs(os.path.dirname(p), exist_ok=True); common.save_json(p, cl, ensure_ascii=False, indent=1)
        if os.path.exists(rp): os.remove(rp)                                  # 上一次（有分軌時）的統計，跟這份清單無關
    print('已產生單一機位 cutlist：%s（%.1f 秒）' % (cam, dur), flush=True)
    lack = n / fps - sum(max(0.0, min(e, start + n / fps) - max(s, start)) for s, e, _, _ in cov[0])
    if lack >= 0.5: print(common.msg('ex.sw.single') % (os.path.basename(cam), lack), flush=True)
    return True


def _ss_cover(pc, clips, avoid, start, fps, dur_of):
    """補位的鏡頭再看一次各台「含續錄檔」的實際畫面（引擎找替補只看得到各台的主檔）：
    黑畫面那段其實有別台有畫面 → 用它（全景優先）；講者的機位沒畫面而被排到別人的特寫、但全景那段有畫面 → 改全景。回 (新清單, 改了幾格)。"""
    if not common.cam_more(pc): return clips, 0
    out, t, changed, wm = [], 0, 0, (pc.get('wide') or {}).get('camera')
    for c in clips:
        n = c['frames']; ra = start + t / fps; t += n
        blank = not c.get('source') and c.get('camera') == 'blank'
        if not blank and not (c.get('source') and c.get('camera') != 'wide' and c.get('reason') in ('camera_ended', 'camera_not_started')): out.append(c); continue
        new = _reroute_unsure(pc, [dict(c, source='?')], set(avoid) | {'?'}, ra, fps, dur_of, c.get('reason') or 'camera_not_started')[0]
        fits = all(x['in_s'] + x['frames'] / fps <= (dur_of(x['source']) or 0) + (0 if x is new[-1] else 2 * common.SPLIT_GAP_S) for x in new if x.get('source'))    # 完整落在檔內（同交付前驗證的算法）；差一點點的，套用剪輯會再切掉 1 格換別台
        joined = all(x['camera'] == 'wide' for x in new) and any(x['source'] != wm for x in new)      # 77-g2：跨過全景自己的分檔接點也算整段都有全景
        if blank and any(x.get('source') for x in new) or not blank and fits and joined: out += new; changed += n   # 改全景：只在整段落在「全景的續錄檔」裡才改（主檔引擎自己看得到，它沒選就不動）
        else: out.append(c)
    return (_ss_join(out, fps), changed) if changed else (clips, 0)


def finish_speaker_switch(proj, args):
    """切機位寫完 cutlist.json 之後（Python／Rust 兩版共用，Rust 不用改）：紅的／忽略的機位換掉、對齊未確認加標記。
    專案沒有未確認或忽略＝檔案一個位元組都不動。重跑一次結果相同。"""
    spec = common.load_spec(proj); pc = spec.get('podcast') or {}
    avoid = common.auto_avoid(pc)
    p = os.path.join(proj, 'speaker_switch', 'cutlist.json'); rp = os.path.join(proj, 'speaker_switch', 'report.json')
    tools, lens = common.load_tools(), {}
    def dur_of(f):
        if f not in lens: lens[f] = _probe_dur(tools, os.path.join(common.media_dir(spec), f))
        return lens[f]
    single = _ss_is_single(spec, pc)                                 # 沒有分軌：單一機位的清單已經照各台實際有畫面的時間排好（single_speaker_switch）
    if not os.path.exists(p): return
    cl = common.load_json(p); rep = common.load_json(rp) if os.path.exists(rp) else {}; tot0 = sum(c['frames'] for c in cl['clips'])
    miss = int(rep.get('expected_frames') or 0) - tot0 if rep.get('total_frames') == tot0 and rep.get('clamped_end_frames') else 0      # 片尾被截掉幾格（report 是同一次產生的才算）
    if miss < 0.5 * common.fps(spec) or single: miss = 0              # 不到半秒：照舊截掉，免得片尾閃一下
    more = bool(common.cam_more(pc)) and not single                   # 有續錄檔：補位的鏡頭再看一次實際畫面（-77）
    if not avoid and not pc.get('sync_unsure') and not miss and not more: return
    fps = common.fps(spec); start = float(cl.get('start_s') or 0)
    clips, changed = _reroute_unsure(pc, cl['clips'], avoid, start, fps, dur_of) if avoid else (cl['clips'], 0)
    clips, covered = _ss_cover(pc, clips, avoid, start, fps, dur_of) if more else (clips, 0)
    if miss:                                     # 選到的機位在片尾停了、沒有一台能整段補：有畫面的機位接著用，都沒有＝黑畫面，總混音照常到結尾
        clips = clips + _reroute_unsure(pc, [{'source': '?', 'frames': miss}], set(avoid) | {'?'}, start + tot0 / fps, fps, dur_of, 'camera_ended')[0]
        clips = [dict(c, id=i + 1) for i, c in enumerate(clips)]
    total = sum(c['frames'] for c in clips)
    mk = [m for m in cl.get('markers') or [] if m.get('kind') != 'sync_unsure'] + sync_unsure_markers(pc, start, total, fps)
    if not changed and not miss and not covered and mk == (cl.get('markers') or []): return
    cl = dict(cl, clips=clips, markers=sorted(mk, key=lambda m: m['t_s']))
    common.save_json(p, cl, ensure_ascii=False, indent=1)
    if rep:
        if miss: rep.update(total_frames=total, clamped_end_frames=0)
        ln = [c['frames'] / fps for c in clips]
        rep.update(cuts=len(clips) - 1, markers=len(cl['markers']), avg_shot_s=round(sum(ln) / len(ln), 2), min_shot_s=round(min(ln), 2), max_shot_s=round(max(ln), 2),
                   same_camera_cuts=sum(1 for x, y in zip(clips, clips[1:]) if x['source'] == y['source']),
                   blank_frames=sum(c['frames'] for c in clips if c['camera'] == 'blank'), sync_unsure_frames=changed)
        common.save_json(rp, rep, ensure_ascii=False, indent=1)
    if changed:
        w = (pc.get('wide') or {}).get('camera')
        print(common.msg('ex.su.rerouted') % (changed / fps), flush=True)
        if w and common._cam_path(w) in avoid: print(common.msg('ex.su.wide'), flush=True)


# ============================ cam_assign（自動判斷機位；手動入口在開源 cam_override）============================
def cam_apply_auto(PROJ, best, offsets):
    """決定要改機位時的寫檔（Python 版與 Rust 版的後處理共用）：備份 → 套用配法 → 代理檔清單跟著改 → 標記從「切機位」重跑 → 舊配法的 lv_sync_cam 改名 .old。"""
    T = os.path.join(PROJ, 'talk')
    pj = os.path.join(PROJ, 'project.json'); shutil.copy2(pj, os.path.join(PROJ, 'project.before_cam_assign.json')); P = common.load_json(pj)
    was = common.cam_roles(P); common.apply_cam_map(P['podcast'], best, offsets); common.sync_cam_map(P, was)      # 確認過的對應跟著改； 兩人指向同一台＝共用（camera 同一個檔、偏移同一個），不互相覆蓋
    common.save_json(pj, P, ensure_ascii=False, indent=1)
    common.cam_remap_proxies(PROJ, P['podcast'], offsets); common.cam_mark_stale(PROJ, 'switch')
    for f in os.listdir(T):                                          # 跟講話者綁的攝影機快取失效（lv_sync_cam_<講話者>.json 是舊配法的）
        if f.startswith('lv_sync_cam_') and f != 'lv_sync_cam_wide.json': os.replace(os.path.join(T, f), os.path.join(T, f + '.old'))


def _cached(path_json, make):
    if os.path.exists(path_json):
        try: json.load(open(path_json)); return
        except Exception: pass
    json.dump(make(), open(path_json, 'w'))


def prepare_cam_assign(proj, args, force=False):
    """特寫機清單與偏移、沒有聲音軌的機位、介面訊息、各台攝影機／各講話者／（缺偏移時）主混音的音量包絡（Rust 不量音量、不叫 ffprobe）。
    副作用與 Python 版同一順序：判斷不必做（講話者或特寫機不到兩個）就不量、不碰主混音。"""
    ex = {'msg': {k: common.msg(k) for k in ('ex.017', 'ex.182', 'ex.183', 'ex.184')}}
    if '--write' in args and common.family_locked(proj):
        ex['family_locked'] = common.family_locked(proj); return common.alg_manifest(proj, 'cam_assign', args, extra=ex)
    spec, tools = common.load_spec(proj), common.load_tools(); ff = tools.get('ffmpeg', 'ffmpeg')
    md = common.get_path(spec, 'media.dir'); md = md.get(common.platform_key()) if isinstance(md, dict) else md
    T = os.path.join(proj, 'talk'); os.makedirs(T, exist_ok=True)
    pc = spec.get('podcast', {}); speakers = [s for s in pc.get('speakers', []) if (s.get('audio') or {}).get('file')]
    cams = common.closeup_cams(pc)
    _src = lambda c: os.path.join(md, c) if md else c
    mute = [c for c in cams if os.path.isfile(_src(c)) and not common.has_sound(_src(c), tools.get('ffprobe'))]
    bad = [c for c in cams if c not in mute and common.cam_unsure(pc, c)]        # 對齊沒把握／忽略的機位不拿來算分
    if bad: mute += bad; ex['msg']['ex.182'] = common.msg('ex.su.mute')
    for c in mute: cams.pop(c)
    speakers = [s for s in speakers if (s.get('camera') or '') not in mute]
    ex['cams'] = [[c, o] for c, o in cams.items()]; ex['mute'] = mute
    levels = {}
    if len(speakers) >= 2 and len(cams) >= 2:
        ref_file = common.main_audio(spec, proj) or ''
        for cf in cams:
            p = _src(cf)
            hk = hashlib.sha1(os.path.normcase(os.path.abspath(p)).replace('\\', '/').encode('utf-8')).hexdigest()[:8]
            lp = os.path.join(T, 'lv_cam_%s_%s.json' % (os.path.splitext(os.path.basename(cf))[0], hk))
            _cached(lp, lambda: common.track_levels(p, None, 0, ff, 0.0, None)); levels['cam:' + cf] = common.cam_lv_file(p, lp, proj)      # 聲音比畫面晚開始的：給從檔案開頭算起的那份
            if cams[cf] is None and 'ref' not in levels:
                rp = os.path.join(T, 'lv_main.json')
                common.cached_levels(rp, ref_file, lambda: common.track_levels(ref_file, None, None, ff, 0.0, None)); levels['ref'] = rp
        for s in speakers:
            _sa = common.spk_audio(spec, proj, s, ff); _ch, _st = _sa['channel'], _sa['stream']
            lp = os.path.join(T, 'lv_%s.json' % s['name'])
            common.cached_levels(lp, _sa['file'], lambda _sa=_sa: common.track_levels(_sa['file'], _ch, _st, ff, 0.0, None), common.lv_extra(_ch, _st))
            levels['spk:' + s['name']] = lp
    return common.alg_manifest(proj, 'cam_assign', args, levels=levels, extra=ex)


def finish_cam_assign(proj, args):
    """Rust 版決定要改機位時（.alg/cam_assign.post.json）照 Python 版同一段寫回專案，做完刪掉。"""
    p = os.path.join(proj, '.alg', 'cam_assign.post.json')
    if not os.path.exists(p): return
    acts = common.load_json(p); os.remove(p)
    for a in acts or []:
        if a.get('op') == 'apply_cam_map': cam_apply_auto(proj, a['map'], a['offsets'])


# ============================ talk_cleanup（贅字移除）============================
TC_WORD_KEYS = ('opening_cue_words', 'greeting_phrases')       # 要繁轉簡的字串清單設定鍵（預設值在 atro-alg 裡，連同它們的轉換結果）


def _tc_lst(v):
    return [x for x in re.split(r'[,，、;；\s]+', v) if x] if isinstance(v, str) else list(v)


def prepare_talk_cleanup(proj, args, force=False):
    """各講話者音量包絡（缺／過期就量）、逐字稿用到的字串與專案自訂字詞清單的繁轉簡對照表（opencc；沒裝＝原樣，t2s_ok=false）、
    主混音音量包絡（只有開頭找到問候語才要：Rust 要了〔force〕才量）。預設字詞清單不在這裡（在 atro-alg）。"""
    spec, tools = common.load_spec(proj), common.load_tools(); ff = tools.get('ffmpeg', 'ffmpeg')
    T = os.path.join(proj, 'talk')
    user = common.get_path(spec, 'talk.cleanup', {}) or {}
    sps = [sp for sp in common.get_path(spec, 'podcast.speakers', []) if common.get_path(sp, 'audio.file')]
    # -77 再檢查：有收音的講話者沒有逐字稿（還沒跑逐字稿；或換了分軌、舊的退役了還沒重新分字）→ atro-alg 會丟「找不到檔案」。先用白話說要做什麼。
    _miss = [sp['name'] for sp in sps if not os.path.exists(os.path.join(T, 'transcript_%s.json' % sp['name']))]
    if _miss: raise SystemExit(common.msg('cutq.spkNoTx').replace('{who}', '、'.join(_miss)) if os.path.exists(os.path.join(T, 'transcript_mix.json')) else common.msg('cutq.noTx'))
    levels, texts = {}, set()
    for sp in sps:
        p = os.path.join(T, 'lv_%s.json' % sp['name']); _sa = common.spk_audio(spec, proj, sp); _af, _ch, _st = _sa['file'], _sa['channel'], _sa['stream']
        common.cached_levels(p, _af, lambda: common.track_levels(_af, _ch, _st, ff, 0.0, None), common.lv_extra(_ch, _st))
        levels['spk:' + sp['name']] = p
    for f in ['transcript_%s.json' % sp['name'] for sp in sps] + ['opening_mix.json']:
        if os.path.exists(os.path.join(T, f)):
            try:
                for s in common.load_json(os.path.join(T, f)): texts.update(w[2] for w in s['w'])
            except Exception:                                                # 寫到一半／格式不對
                if f == 'opening_mix.json':                                  # 開頭段只是輔助：讀不到就另存、這次不檢查開頭（留在原位 atro-alg 會讀到壞檔而整步失敗；重新分字時不會重產它）
                    try: os.replace(os.path.join(T, f), os.path.join(T, f + '.bad'))
                    except OSError: pass
                    print('⚠ ' + common.msg('cutq.badOpening'), flush=True); continue
                raise SystemExit(common.msg('cutq.badTx').replace('{f}', 'talk/' + f))
    for k in TC_WORD_KEYS:
        if k in user: texts.update(x for x in _tc_lst(user[k]) if isinstance(x, str))
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'runtime', 'pylib'))   # 自帶的純 Python opencc；python -I 不會自動看到（2026-12-05 hintfix）
        import opencc; t2s = opencc.OpenCC('t2s').convert; t2s_ok = True
    except Exception:
        t2s = lambda x: x; t2s_ok = False
    mp = os.path.join(T, 'lv_main.json'); mf = os.path.join(proj, '.alg', 'talk_cleanup.in.json')
    # 主混音：上一份清單沒有、Rust 又回缺（force）＝它要了才量（同 Python 版只在找到問候語時才碰主混音，不多產生對齊檔／快取）
    if force and os.path.exists(mf) and 'main' not in (common.load_json(mf).get('levels') or {}):
        mainp = common.main_audio(spec, proj); _mch = common.main_channel(spec, mainp)
        common.cached_levels(mp, mainp, lambda: common.track_levels(mainp, _mch, None, ff, 0.0, None), common.lv_extra(_mch)); levels['main'] = mp
    return common.alg_manifest(proj, 'talk_cleanup', args, levels=levels, extra={'t2s': {t: t2s(t) for t in sorted(texts)}, 't2s_ok': t2s_ok})


# ============================ funnel（短片速度漏斗；權重門檻都在 atro-alg）============================
def funnel_ts(created):
    import bin_tags
    d = bin_tags.local_dt(created)
    return d.timestamp() if d else None


def is_motion_derived(rel):
    """motion-broll 的衍生檔（工作檔、預覽、輸出）不是素材：路徑任一層資料夾叫 motion，或檔名是 *_preview.mp4（2026-11-28 作者：全部排除）。規則只在這裡。"""
    parts = str(rel).replace('\\', '/').split('/')
    return any(p.lower() == 'motion' for p in parts[:-1]) or parts[-1].lower().endswith('_preview.mp4')


def small_source(proj, m):
    """回 (路徑, 種類)：代理檔（m['proxy']、<專案>/proxy/<id>.mp4）＞相機小檔（GoPro .LRV、DJI .LRF）＞原檔。"""
    p = m.get('proxy')
    if p and os.path.exists(p): return p, 'proxy'
    p = common.rpath(proj, 'proxy', m['id'] + '.mp4')
    if os.path.exists(p): return p, 'proxy'
    ab = m['abs']; d, b = os.path.split(ab); stem, ext = os.path.splitext(b)
    g = re.match(r'^G([XH])(\d\d)(\d{4})$', stem, re.I)                      # GoPro：GX01 4540.MP4 ↔ GL01 4540.LRV（GH 同）
    cands = []
    if g: cands.append(os.path.join(d, 'GL%s%s.LRV' % (g.group(2), g.group(3))))
    cands += [os.path.join(d, stem + '.LRF'), os.path.join(d, stem + '.LRV'), os.path.join(d, stem + '.lrf'), os.path.join(d, stem + '.lrv')]
    for c in cands:
        if os.path.exists(c) and os.path.getsize(c) > 0: return c, 'camera_small'
    return ab, 'orig'


_FN_PHASES = {'l0': ('l0', None), 'l1': ('l0,l1', None), 'all': ('l0,l1', None), 'rank': ('l0,rank', None),
              'l2': ('l0,l2prep', 'l2'), 'full': ('l0,l1,l2prep', 'l2,rank')}
_FN_MEDIA_KEYS = ('id', 'rel', 'abs', 'kind', 'dur', 'orient', 'disp_w', 'disp_h', 'fps', 'codec', 'has_audio', 'size_mb')
_FN_MEDIA_OPT = ('created', 'device', 'error', 'w', 'h')


def _opt(rest, n, d=None):
    return rest[rest.index(n) + 1] if n in rest else d


def _fn_file(proj, name):
    return os.path.join(proj, '.alg', 'funnel.%s.json' % name)


def prepare_funnel(proj, args, force=False):
    """掃描素材（reel_data.load_media）、檔案指紋、.xmp 已有的 GPS／l1／l2 原始項、拍攝時間戳、代理檔／相機小檔路徑，寫進輸入清單。
    L0 的 motion-broll 衍生檔排除在這裡做（is_motion_derived）。"""
    import reel_data, xmp_sidecar as xs
    rest = list(args)
    layer = _opt(rest, '--layer', 'all'); limit = int(_opt(rest, '--limit', 0))
    spec = common.load_spec(proj)
    t0 = time.time()
    media, _w = reel_data.load_media(proj, spec, thumbs=False, strips=False)
    scan_s = time.time() - t0
    if limit: media = media[:limit]
    out = []
    for m in media:
        if is_motion_derived(m['rel']): continue
        fp = xs.fp_cached(m['abs'], proj)
        try: rec = xs.load(m['abs'], proj, fp) if fp else None
        except Exception: rec = None
        secs = (rec or {}).get('sections') or {}
        gps = None
        try:
            g = secs.get('gps') or {}
            gd = g.get('data') if isinstance(g, dict) else None
            if isinstance(gd, dict) and gd.get('ll'): gps = gd['ll']
        except Exception: pass
        src, kind = small_source(proj, m)
        d = {k: m[k] for k in _FN_MEDIA_KEYS}
        d.update({k: m.get(k) for k in _FN_MEDIA_OPT})
        sec = lambda n: ({'ver': secs[n].get('ver'), 'data': secs[n].get('data')} if isinstance(secs.get(n), dict) else None)
        d.update(fp=fp, gps=gps, ts=funnel_ts(m.get('created')), src=src, src_kind=kind, l1=sec('l1'), l2=sec('l2'))
        out.append(d)
    extra = {'media': out, 'ffmpeg': common.load_tools().get('ffmpeg', 'ffmpeg'), 'scan_s': round(scan_s, 2),
             'tz_off': time.localtime().tm_gmtoff, 'selection': spec.get('selection'), 'output': spec.get('output'), 'l2_prefix': None}
    if layer in ('l2', 'full'):
        import mp_face
        extra['l2_prefix'] = 'funnel.l2/%s+%s+%s' % (mp_face.engine_key('detect'), mp_face.engine_key('landmark'), mp_face.MODELS['pose_landmarker'][1][:8])
    return common.alg_manifest(proj, 'funnel', args, paths={}, extra=extra)


def funnel_l2_faces(proj):
    """依 Rust 的工作單（.alg/funnel.l2job.json）逐點抽臉部原始特徵 → .alg/funnel.l2raw.json。回要印的行（L2_SKIP）。"""
    job = common.load_json(_fn_file(proj, 'l2job')); p = job['params']
    pts, eng = [], None
    try:
        for it in job['items']:
            row = {'abs': it['abs'], 'w': it['w'], 'h': it['h']}
            for q in it['pts']:
                if q.get('cached') is not None: continue
                rgb, via = grab_rgb(proj, row, q['t'], it.get('fp_id'))
                if rgb is None: pts.append({'via': 'fail'}); continue
                if eng is None: eng = face_engines(p)
                d = face_raw(eng, rgb, p); d['via'] = via; pts.append(d)
    except (RuntimeError, ImportError) as e:                                # 沒裝 mediapipe 丟的是 ModuleNotFoundError
        common.save_json(_fn_file(proj, 'l2raw'), {'skip': str(e)}, ensure_ascii=False)
        return ['L2_SKIP %s' % e]
    common.save_json(_fn_file(proj, 'l2raw'), {'points': pts}, ensure_ascii=False)
    return []


def _fn_apply_xmp(proj, write):
    """Rust 要寫回 .xmp 的項目（l1 原始量測、l2 結果）。both 模式不寫（免得標準答案讀到 Rust 的快取）。回要印的行。"""
    import xmp_sidecar as xs
    f = _fn_file(proj, 'xmp'); lines = []
    if not os.path.exists(f): return lines
    ups = common.load_json(f)
    os.remove(f)
    for u in ups if write else []:
        try: xs.put(u['abs'], proj, {u['name']: (u['ver'], u['data'])})
        except Exception as e: lines.append('XMP_WRITE_FAIL %s %s' % (u['rel'], e))
    return lines


def _fn_perf(proj, res):
    """Rust 不寫 logs/perf.jsonl（Python 版寫；perf_report 讀它）→ 薄殼依 Rust 回的結果補記各層總計（沒有逐檔明細：l0／l1v／l1a 逐檔列只有 Python 版有）。both 模式不補（Python 那次自己會記）。"""
    if not isinstance(res, dict): return
    import perf
    def rec(layer, key, **kw):
        if isinstance(res.get(key), (int, float)): perf.record(proj, layer, '', res[key], engine='rust', **kw)
    try:
        rec('scan', 'scan_s', n=res.get('n'))
        rec('l0_total', 'l0_s', n=res.get('n'))
        rec('l1_total', 'l1_s', n=res.get('l1_n'), cached=res.get('l1_cached'))
        rec('l2', 'l2_s', points=res.get('l2_points'), cached=res.get('l2_cached'), grab=res.get('l2_grab'), fail=res.get('l2_fail'))
        rec('rank', 'rank_s')
    except Exception: pass


def call_funnel(exe, module, argv, env=None, out=None):
    """取代「叫一次 atro-alg」：Rust 第一段 → 寫 .xmp → 抽臉部（要 L2 時）→ Rust 第二段 → 寫 .xmp → 印最後一行 JSON。"""
    proj, rest = common.parse_project(argv)
    a, b = _FN_PHASES.get(_opt(rest, '--layer', 'all'), ('l0', None))
    write = not (env or {}).get('ATRO_ALG_OUT_SUFFIX')
    if out and os.path.exists(out): os.remove(out)
    def say(lines):
        if out:
            with open(out, 'a', encoding='utf-8', newline='') as fh: fh.write(''.join(x + '\n' for x in lines))
        else:
            for x in lines: print(x, flush=True)
    def one(layers):
        args = [x for x in argv]
        if '--layer' in args: args[args.index('--layer') + 1] = layers
        else: args += ['--layer', layers]
        args.append('--no-emit')
        if not out: return common._alg_call(exe, module, args, env=env)
        part = out + '.part'
        rc = common._alg_call(exe, module, args, env=env, out=part)
        with open(part, encoding='utf-8') as fh: say([x.rstrip('\n') for x in fh.readlines()])
        os.remove(part)
        return rc
    rf = _fn_file(proj, 'res')
    if os.path.exists(rf): os.remove(rf)
    rc = one(a)
    if rc: return rc
    say(_fn_apply_xmp(proj, write))
    if b:
        say(funnel_l2_faces(proj))
        rc = one(b)
        if rc: return rc
        say(_fn_apply_xmp(proj, write))
    res = common.load_json(rf)
    if write: _fn_perf(proj, res)
    say([json.dumps(res, ensure_ascii=False)])
    return 0


PREPARE = {'decide': prepare_decide, 'cut_refine': prepare_cut_refine, 'join_smooth': prepare_join_smooth, 'select_pipeline': prepare_select_pipeline,
           'draft_cutlist': prepare_draft_cutlist, 'speaker_switch': prepare_speaker_switch, 'cam_assign': prepare_cam_assign,
           'talk_cleanup': prepare_talk_cleanup, 'funnel': prepare_funnel, 'habits_learn': None}      # habits_learn：Rust 自己讀專案與習慣檔，不用清單
CALL = {'select_pipeline': call_select_pipeline, 'funnel': call_funnel}      # 要分段跑（中間夾開源抽特徵）的模組；其他＝叫一次 atro-alg
FINISH = {'draft_cutlist': finish_draft_cutlist, 'cam_assign': finish_cam_assign, 'speaker_switch': finish_speaker_switch}      # Rust 跑完的開源後處理


def run(argv):
    """公開版的入口（流程步驟、漏斗、App 都叫這支）：前處理 → atro-alg（輸出原樣給呼叫端，結束碼＝atro-alg 的）→ 後處理。
    一律走 atro-alg（不看引擎設定、沒有 Python 版可退）。缺清單（3）就再補寫重叫一次。找不到 atro-alg＝白話提示、結束碼 1。
    habits_learn --record 不需要 atro-alg（開源 hab_record）。"""
    mod = argv[0] if argv else ''
    if mod not in PREPARE: print('用法：alg_prepare.py run <%s> --project <專案>' % '|'.join(MODULES), file=sys.stderr); return 2
    if mod == 'habits_learn' and '--record' in argv[1:]:
        import hab_record
        return hab_record.main(argv[1:])
    proj, rest = common.parse_project(argv[1:])
    exe = common.alg_bin()
    if not exe: print(common.msg('ex.needAlg') % mod, file=sys.stderr); return 1
    call, prep = CALL.get(mod, common._alg_call), PREPARE[mod]
    if prep: prep(proj, rest, False)
    rc = call(exe, mod, argv[1:])
    if rc == common.ALG_EXIT_MISSING and prep:
        prep(proj, rest, True); rc = call(exe, mod, argv[1:])
    if rc == 0 and mod in FINISH: FINISH[mod](proj, rest)
    return rc


def main(argv):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    if argv and argv[0] == 'run': return run(argv[1:])
    if not argv or not PREPARE.get(argv[0]):
        print(json.dumps({'ok': False, 'error': '用法：alg_prepare.py [run] <%s> --project <專案>' % '|'.join(MODULES)}, ensure_ascii=False)); return 2
    proj, rest = common.parse_project(argv[1:])
    try:
        p = PREPARE[argv[0]](proj, rest, True)
    except Exception as e:
        print(json.dumps({'ok': False, 'error': '%s: %s' % (type(e).__name__, e)}, ensure_ascii=False)); return 1
    print(json.dumps({'ok': True, 'manifest': p}, ensure_ascii=False)); return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
