"""用素材資料夾開新剪輯專案（Kiri.exe 的「更換素材＝新專案」）。
python -X utf8 core/new_project.py --media <素材資料夾> [--mode talk|reel] [--name 名稱] [--dir 專案要放哪]
python -X utf8 core/new_project.py --suggest --media <素材資料夾> [--mode talk|reel] | --suggest --project <既有專案>
                                  只回「建議」的素材對應（每個檔的類型／規格／建議角色＋信心＋理由），不寫任何檔（imp90：給「確認素材對應」視窗）
python -X utf8 core/new_project.py --media <資料夾> --assign <對應.json> [...]   用使用者確認過的對應建專案（--project <專案> --rescan --assign <對應.json>＝改既有專案的對應）；確認過的對應存在 project.json 的 media_map，之後重新掃描照它走、不重猜
python -X utf8 core/new_project.py --family-create --project <母專案或子專案> [--name 名稱] [--from talk|<子專案資料夾名>] [--size 1080x1920] [--fps 30|24000/1001]
python -X utf8 core/new_project.py --family-create --project <訪談專案> --picks <json 檔 {"words":[[起,迄,講者],…]}> [--name][--from]   F3 金句 Reel（直式 1080×1920＋字幕）
python -X utf8 core/new_project.py --family-list|--family-sync|--family-delete --project <專案>      子專案：列出／重抄母專案共用段／移到垃圾桶
python -X utf8 core/new_project.py --project <專案> --relink-items|--relink-scan <新資料夾>|--relink-check <舊路徑> --file <新檔>|--relink-apply <{rows:[{old,new,same}]} json>   N4 素材搬家重新連結（母子專案一起）
python -X utf8 core/new_project.py --family-captions --project <訪談交出去的子專案> [--story <故事 JSON>]   H3 從訪談帶入字幕：只印結果（各片段字幕＋字幕設定），不寫檔
python -X utf8 core/new_project.py --project <既有專案> --rescan      影片分析（重新掃描素材）（只更新機位、講話者、主混音、片頭；其他設定不動）
做法：
  1. 樣板：core/project_template_talk.json（訪談，取自 talk_demo 的 v1 基準）或 project_template_reel.json
  2. 掃素材資料夾（含子資料夾一層）：影片＝.mp4/.mov/.mxf/.mts，音檔＝.wav
     訪談：每個 wav 當一位講話者（檔名當名字；含 mix／stereo／master 的當主混音，不當講話者）；
           影片依檔名排序，檔名含 wide／全景／廣角（整個英文字，cam_right、night 不算）的當全景，其餘依序配給講話者（對時偏移先 0，「影音對齊」步驟會算）
     REEL：media.dir、glob（最多的副檔名）、files（全部影片，含子資料夾、副檔名大小寫不一）、images（jpg/png/heic…）；
           略過隱藏檔／._ 雜檔／隱藏資料夾；逐支 ffprobe 算直／橫／方（rotation 90／270 寬高對調）、列出太短與讀不到的影片
  3. 專案放在 專案根目錄（common.projects_dir：預設 <工作區>/projects）/<日期>_<素材資料夾名>/project.json（同名加流水號）
輸出：最後一行印 JSON {project, name, speakers, cameras, notes}（給 pick_server 用）。沒給 --media 就建空白專案。"""
import subprocess
import datetime as dt, json, os, re, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import common   # save_json 原子寫檔
_t = common.msg   # i18n2：訊息字串走語言檔 np.*（依 App 介面語言）
sys.stdout.reconfigure(encoding='utf-8')
HERE = os.path.dirname(os.path.abspath(__file__)); ZONE = os.path.dirname(HERE)
A = sys.argv[1:]
def arg(n, d=None): return A[A.index(n) + 1] if n in A else d
media = (arg('--media') or '').replace('\\', '/').rstrip('/')
mode = arg('--mode', 'talk'); mode = 'reel' if mode.startswith('r') or 'REEL' in mode else 'talk'
# flow92：副檔名／層數／略過資料夾集中在 core/scan_rules.json（common.scan_media；JS 端 desktop/scan_rules.js 讀同一份）


def safe(n):
    """專案資料夾名：去掉不能當檔名的字與控制字元；太長就截短（最多 60 個字、150 位元組）。一段路徑名的上限是 255（有的檔案系統算字、有的算位元組，exFAT／網路磁碟常見），
    Windows 整條路徑約 260 字：素材資料夾名字很長時，以前專案資料夾照抄整個名字，裡面的暫存檔、自動存檔路徑就超過上限（步驟寫檔失敗）。專案顯示的名稱不受影響。"""
    n = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', '_', n).strip(' .')
    while len(n) > 60 or len(n.encode('utf-8')) > 150: n = n[:-1]
    return n.strip(' .') or 'project'


def family_cli():
    """專案＋子專案（common 的 family_*）：--family-create／--family-list／--family-sync／--family-delete --project <母專案或子專案>。最後一行印 JSON。"""
    proj = arg('--project')
    try:
        if not proj: raise common.FamilyError('需要 --project <專案資料夾>')
        if '--family-create' in A:
            def pair(flag, pattern):
                v = arg(flag)
                if v is None: return None
                m = re.fullmatch(pattern, v.strip())
                if not m: raise common.FamilyError('%s 格式不對：%s' % (flag, v))
                return int(m.group(1)), int(m.group(2) or 1)
            picks = None
            if '--picks' in A: picks = (common.load_json(arg('--picks')) or {}).get('words') or []
            res = common.family_create(proj, arg('--name'), arg('--from'), pair('--size', r'(\d+)[x×X](\d+)'), pair('--fps', r'(\d+)(?:/(\d+))?'), picks=picks)
            if picks is not None: res['faces'] = common.family_face_center(res['project'])
        elif '--family-handoff' in A:                                          # H2 交給影片剪輯：--mode auto|new|replace [--to <子專案資料夾名>]；--info 只回確認框要的資料
            res = common.family_handoff_info(proj) if '--info' in A else common.family_handoff(proj, arg('--mode', 'auto'), arg('--to'))
        elif '--family-captions' in A:                                         # H3 已交出去的正片補帶訪談字幕：[--story <前端目前的故事 JSON 檔>]；只回結果、不寫檔
            st = common.load_json(arg('--story')) if arg('--story') else None
            res = common.family_talk_captions(proj, st.get('story') if isinstance(st, dict) else st)
        elif '--relink-scan' in A: res = common.relink_scan(proj, arg('--relink-scan'))          # N4 素材搬家：在新資料夾找離線素材＋聲音指紋確認（不寫檔）
        elif '--relink-check' in A: res = common.relink_check_one(proj, arg('--relink-check'), arg('--file'))   # 逐一選檔：舊路徑＋--file 新檔
        elif '--relink-apply' in A: res = common.relink_apply(proj, (common.load_json(arg('--relink-apply')) or {}).get('rows') or [])   # 改寫全家族（先備份 project.json.bak）
        elif '--relink-items' in A: res = {'items': common.relink_items(common.parent_root(os.path.abspath(proj)))}
        elif '--family-list' in A: res = common.family_list(proj)
        elif '--family-sync' in A: res = common.family_sync(os.path.abspath(proj))
        else: res = common.family_delete(proj)
    except (common.FamilyError, OSError, ValueError) as e:
        print(json.dumps({'error': str(e)}, ensure_ascii=False)); sys.exit(1)
    print(json.dumps(res, ensure_ascii=False)); sys.exit(0)


if any(x in A for x in ('--family-create', '--family-handoff', '--family-captions', '--family-list', '--family-sync', '--family-delete', '--relink-scan', '--relink-check', '--relink-apply', '--relink-items')): family_cli()


def _tools():
    try:
        sys.path.insert(0, HERE); import common; return common.load_tools()
    except Exception: return {'ffmpeg': 'ffmpeg', 'ffprobe': 'ffprobe'}


SILENT_DB = -46.0
# 檔名規則（stop91）：關鍵字表在 common.NAME_RULES（前後不是英文字母才算；每條規則的中／不中範例在 tests/test_name_rules.py）
name_hit, export_kind = common.name_hit, common.export_kind


ONLY = None      # stop91：只處理這些檔（相對 media 的路徑集合；拖「檔案」進來建專案時用，不掃整個資料夾）；None＝掃整個資料夾。由 --files 或 project.json 的 media.only 設定
if arg('--files'): ONLY = {str(x).replace('\\', '/') for x in json.load(open(arg('--files'), encoding='utf-8')) if x}   # stop91：--files <JSON 檔：相對 media 的路徑清單>


def scan(d, imgs=None, unsup=None):
    """回 (影片, 音檔)（相對 d 的路徑）；reel 模式（imgs 給清單）另收照片。unsup 給清單＝把「看起來是影音但不支援」的檔放進去（dict: rel／ext／what／hint）。
    ONLY 有值＝只看那幾個檔（不走訪資料夾）。規則全在 core/scan_rules.json（flow92：Python／JS 同一份）。"""
    vids, auds = [], []
    for x in common.scan_media(d, 'reel' if imgs is not None else 'talk', ONLY):
        if x['kind'] == 'video': vids.append(x['rel'])
        elif x['kind'] == 'audio': auds.append(x['rel'])
        elif x['kind'] == 'image': imgs.append(x['rel'])
        elif unsup is not None: unsup.append({'rel': x['rel'], 'ext': x['ext'], 'what': x['what'], 'hint': x['hint']})
    return vids, auds


def vinfo(path):
    """REEL 掃描用：(長度秒, 顯示寬, 顯示高)；rotation 90／270 時寬高對調（iPhone 直式片存成橫的像素＋旋轉中繼）。"""
    try:
        r = subprocess.run([_tools().get('ffprobe', 'ffprobe'), '-v', 'error', '-select_streams', 'v:0', '-show_entries',
                            'stream=width,height:stream_tags=rotate:stream_side_data=rotation:format=duration', '-of', 'json', path],
                           capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=60)
        j = json.loads(r.stdout or '{}'); st = (j.get('streams') or [{}])[0]
        rot = next((float(s['rotation']) for s in st.get('side_data_list') or [] if 'rotation' in s), float((st.get('tags') or {}).get('rotate') or 0))
        w, h = st.get('width') or 0, st.get('height') or 0
        if int(round(rot)) % 180: w, h = h, w
        return float((j.get('format') or {}).get('duration') or 0), w, h
    except Exception: return 0.0, 0, 0



# ---------- imp90：素材對應「建議」（不寫檔）與「確認過的對應」 ----------
MIN_TALK_S = 5.0                                              # 太短（<5 秒）的影音檔建議不使用；短片模式只擋 <1 秒（3 秒 B-roll 很正常）
MIN_REEL_S = 1.0
LOW_CONF = 0.6                                                # 低於這個＝視窗標黃色提醒
EXCL_CONF = 0.9                                               # stop91：「不使用」的判斷信心低於這個也標黃（排除的東西要看得見）
_norm = lambda p: os.path.normcase(os.path.normpath(p))
def is_low(r): return r['conf'] < (EXCL_CONF if r['role'] == 'unused' else LOW_CONF)   # 視窗標黃的條件（mediamap.html isLow 的 Python 版；flow92：不經視窗時用它挑「待確認」）


def probe_file(path):
    """一次 ffprobe：長度、影像（寬高已算旋轉、fps）、音訊（聲道、取樣率）、建立時間、時碼。讀不到＝dur 0。"""
    import common
    o = {'dur': 0.0, 'w': 0, 'h': 0, 'fps': 0.0, 'channels': 0, 'sr': 0, 'created': '', 'tc': '', 'vcodec': '', 'acodec': '', 'ok': False, 'astreams': []}
    try:
        r = subprocess.run([_tools().get('ffprobe', 'ffprobe'), '-v', 'error', '-show_entries',
                            'format=duration:format_tags=creation_time,date,time_reference:stream=codec_type,codec_name,width,height,r_frame_rate,channels,sample_rate,duration_ts:stream_tags=creation_time,timecode,rotate,handler_name,title:stream_side_data=rotation',
                            '-of', 'json'] + common.wav_in(path), capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=60)
        j = json.loads(r.stdout or '{}'); fm = j.get('format') or {}; o['dur'] = float(fm.get('duration') or 0); o['ok'] = bool(j.get('streams') or o['dur'])
        ft = fm.get('tags') or {}; o['created'] = ft.get('creation_time', '')
        if re.fullmatch(r'\d\d:\d\d:\d\d', o['created']) and re.fullmatch(r'\d{4}-\d\d-\d\d', ft.get('date', '')): o['created'] = ft['date'] + 'T' + o['created']      # ses93：錄音機 bext——origination_date 讀成 date、origination_time 讀成 creation_time（只有時分秒），合起來才是拍攝時間
        for st in j.get('streams') or []:
            tg = st.get('tags') or {}
            if tg.get('timecode') and not o['tc']: o['tc'] = tg['timecode']
            if st.get('codec_type') == 'video' and not o['vcodec']:
                o['vcodec'] = st.get('codec_name', ''); w, h = st.get('width') or 0, st.get('height') or 0
                rot = next((float(x['rotation']) for x in st.get('side_data_list') or [] if 'rotation' in x), float(tg.get('rotate') or 0))
                if int(round(rot)) % 180: w, h = h, w
                o['w'], o['h'] = w, h; o['rot'] = int(round(rot)) % 360
                try: a, b = (st.get('r_frame_rate') or '0/1').split('/'); o['fps'] = round(float(a) / float(b), 3) if float(b) else 0.0
                except Exception: pass
                if not o['created']: o['created'] = tg.get('creation_time', '')
            elif st.get('codec_type') == 'audio':
                if not o['acodec']: o['acodec'] = st.get('codec_name', ''); o['channels'] = int(st.get('channels') or 0); o['sr'] = int(st.get('sample_rate') or 0); o['nsamp'] = int(st.get('duration_ts') or 0)
                if str(ft.get('time_reference') or '').strip().isdigit(): o['tref'] = int(ft['time_reference'])     # f6join：BWF 時間碼（取樣數），判斷錄音機續錄檔
                o['astreams'].append({'index': len(o['astreams']), 'channels': int(st.get('channels') or 0), 'sr': int(st.get('sample_rate') or 0), 'handler': tg.get('handler_name', ''), 'title': tg.get('title', '')})   # ses93 L13：每條音軌（index＝第幾條音訊 stream，0 起算，ffmpeg 的 0:a:N）
    except Exception: pass
    if o['ok'] and str(path).lower().endswith('.wav'):
        m = common.wav_meta(path)                                  # ivp0：大檔檔頭（溢位型）ffprobe 的長度只剩餘數 → 用檔案實際大小回推
        if m.get('size_fix') == 'wrap' and m.get('nsamp'): o.update(dur=m['nsamp'] / float(m['sr']), nsamp=m['nsamp'], wrap=True)
    return o


def chan_levels(path, seconds=300, stream=None):
    """前 5 分鐘每個聲道的 RMS（dBFS）清單（astats）；量不到回 []。多聲道 WAV 靠它找出沒插麥的軌。"""
    import common
    try:
        r = subprocess.run([_tools().get('ffmpeg', 'ffmpeg'), '-v', 'info', '-nostdin', '-t', str(seconds)] + common.wav_in(path) + ['-vn'] + (['-map', '0:a:%d' % int(stream)] if stream is not None else []) + ['-af', 'astats=metadata=0', '-f', 'null', '-'], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=180)
        out, cur = [], None
        for ln in r.stderr.splitlines():
            m = re.search(r'Channel:\s*(\d+)', ln)
            if m: cur = int(m.group(1)); continue
            if 'Overall' in ln: cur = None; continue
            m = re.search(r'RMS level dB:\s*(-?[\d.]+|-inf|inf)', ln)
            if m and cur is not None:
                v = m.group(1); out.append(-120.0 if 'inf' in v else float(v))
        return out
    except Exception: return []


def stereo_probe(path, dur, ffmpeg=None, stream=0):
    """lr90：2 聲道來源（音檔或影片的音軌）是「一般立體聲／單邊有聲音的單聲道麥／左右各一個人」？
    抽最多 8 段各 20 秒（均勻分布）、16 kHz、20 ms 一格：量左右音量、取樣相關、包絡相關、「左比右大 8 dB 以上／右比左大 8 dB 以上／差不多」的格數比例。
    回 {kind: stereo|mono|split|unsure|silent|none, channel（mono 才有）, conf, why, L, R（dBFS）, corr, pL, pR}；量不到＝kind none。規則見 knowledge/多軌錄音辨識規則.md §9。"""
    import common
    try:
        import numpy as np
        ff = ffmpeg or _tools().get('ffmpeg', 'ffmpeg'); W = 20.0; n = 8 if dur >= 8 * W else max(1, int(dur // W))
        starts = [0.0] if dur <= W else [max(0.0, (dur - W) * (i + 0.5) / n) for i in range(n)]
        FR = 320; xs = []
        for st in starts:
            r = subprocess.run([ff, '-nostdin', '-v', 'error', '-ss', '%.2f' % st, '-t', '%g' % W] + common.wav_in(path) + ['-vn', '-map', '0:a:%d' % int(stream or 0), '-af', 'aresample=16000', '-ac', '2', '-f', 'f32le', '-'], capture_output=True, timeout=120)
            if r.returncode == 0 and len(r.stdout) >= FR * 8:
                x = np.frombuffer(r.stdout[:len(r.stdout) // 8 * 8], np.float32).reshape(-1, 2).astype('float64'); m = len(x) // FR * FR; xs.append(x[:m])
        if not xs: return {'kind': 'none', 'conf': 0.0, 'why': _t('np.001')}
        X = np.concatenate(xs); N = len(X) // FR; F = X[:N * FR].reshape(N, FR, 2); P = (F ** 2).mean(1) + 1e-12; D = 10 * np.log10(P)
        lv = lambda c: float(10 * np.log10(P[:, c].mean())); L, R = lv(0), lv(1)
        act = D.max(1) > -50.0
        if act.sum() < 25: return {'kind': 'silent', 'conf': 0.8, 'why': _t('np.002'), 'L': round(L, 1), 'R': round(R, 1)}
        sl, sr = L < SILENT_DB and R - L >= 25, R < SILENT_DB and L - R >= 25          # 靜音＝低於 SILENT_DB 且比另一邊小 25 dB 以上（兩邊都很小聲的錄音不算靜音）
        d = (D[:, 0] - D[:, 1])[act]; pL, pR = float((d > 8).mean()), float((d < -8).mean())
        A = F[act]; a, b = A[:, :, 0].ravel(), A[:, :, 1].ravel()
        corr = float(np.corrcoef(a, b)[0, 1]) if a.std() > 0 and b.std() > 0 else 0.0
        out = {'L': round(L, 1), 'R': round(R, 1), 'corr': round(corr, 2), 'pL': round(pL, 2), 'pR': round(pR, 2)}
        if L < -70 and R < -70: return dict(out, kind='silent', conf=0.8, why=_t('np.003'))
        if sl != sr:
            c = 1 if sl else 0
            side = _t('np.004') if c else _t('np.005'); return dict(out, kind='mono', channel=c, conf=0.85, why=_t('np.006') % (side, (L if c else R), side))
        if corr <= common.LR_INV['corr'] and abs(L - R) < common.LR_INV['db']: return dict(out, kind='mono', channel=0, conf=0.85, inv=True, why=_t('audioq.lrInv') % corr)   # 同一個聲音、左右極性相反（平衡線接進立體聲孔）：相加會抵銷成靜音 → 當單聲道麥，用左聲道（以前落到「左右關係不明確」）
        if corr > 0.8 and abs(L - R) < 4: return dict(out, kind='stereo', conf=0.9, why=_t('np.007') % (corr, abs(L - R)))
        if corr > 0.6 and abs(L - R) < 6: return dict(out, kind='stereo', conf=0.7, why=_t('np.008') % (corr, abs(L - R)))
        env = np.clip(D[act], -70, -10); ec = float(np.corrcoef(env[:, 0], env[:, 1])[0, 1]) if env[:, 0].std() > 0 and env[:, 1].std() > 0 else 0.0
        out['env'] = round(ec, 2)
        if pL >= 0.1 and pR >= 0.1 and abs(corr) < 0.5:
            hi = pL + pR >= 0.7 and abs(corr) < 0.3 and ec < 0.3
            return dict(out, kind='split', conf=0.9 if hi else 0.65, why=_t('np.009') % (corr, round(pL * 100), round(pR * 100), L, R))
        if abs(L - R) >= 35: c = 0 if L > R else 1; return dict(out, kind='mono', channel=c, conf=0.7, why=_t('np.010') % (_t('np.004') if c == 0 else _t('np.005'), abs(L - R), _t('np.005') if c == 0 else _t('np.004')))
        if max(pL, pR) >= 0.85: return dict(out, kind='unsure', conf=0.4, why=_t('np.011') % (_t('np.005') if pL > pR else _t('np.004'), round(max(pL, pR) * 100))) 
        return dict(out, kind='unsure', conf=0.4, why=_t('np.012') % (corr, L, R))
    except Exception as e: return {'kind': 'none', 'conf': 0.0, 'why': _t('np.013') % e}


def _speaker_name(a, i):
    return re.sub(r'[-_ ]*(combo|track)[-_ ]*\d*', '', os.path.splitext(os.path.basename(a))[0], flags=re.I).strip() or common.speaker_default(i + 1)


SESS_GAP_S = 1800.0                                           # ses93 L15：同一場的停錄重開（間隔 < 30 分鐘）不算新場
SESS_MIN_S = 20.0                                             # 一場至少要有一個 20 秒以上的檔（再短的零星檔不當一場）
LAST_SESS = {'list': [], 'chosen': 0}                         # 最近一次 suggest_rows 偵測到的各場（--suggest 回傳 sessions、AUTO 入口記 notes）


def detect_sessions(items):
    """ses93 L15：影片＋收音依拍攝時間（creation_time；錄音機 bext 時間 ffprobe 也給成 creation_time）與長度分群。
    時間相連（前一檔結束到下一檔開始 < 30 分鐘）＝同一場；沒有時間的檔，長度跟某一場最長的檔差在 10%／20 秒內（且只對到一場）才歸入。
    「各自完整」＝至少一支橫式影片＋（有音檔，或影片自帶聲音），且最長的檔 ≥ 20 秒；完整的場 ≥ 2 才算多場。回 (sessions, 預設場的 index)；少於兩場回 ([], 0)。
    session＝{id, files（rel）, start（ISO）, label（MM/DD HH:MM）, dur（最長檔秒數）, n_video, n_audio}"""
    U = []
    for it in items:
        if it['kind'] not in ('video', 'audio') or not it.get('ok') or it['dur'] < SESS_MIN_S: continue
        if it['kind'] == 'video' and (name_hit('intro', it['name']) or name_hit('test', it['name']) or export_kind(it['name']) == 'strong' or it['h'] > it['w'] * 1.05): continue
        if it['kind'] == 'audio' and not it.get('channels'): continue
        U.append((it, local_dt_(it['created'])))
    cl = []
    for it, st in sorted([x for x in U if x[1]], key=lambda x: x[1]):
        e = st + dt.timedelta(seconds=it['dur'])
        if cl and (st - cl[-1]['e']).total_seconds() < SESS_GAP_S: cl[-1]['its'].append(it); cl[-1]['e'] = max(cl[-1]['e'], e)
        else: cl.append({'its': [it], 's': st, 'e': e})
    for it in [x[0] for x in U if not x[1]]:
        tol = max(it['dur'] * 0.1, 20.0); hit = [c for c in cl if abs(max(x['dur'] for x in c['its']) - it['dur']) <= tol]
        if len(hit) == 1: hit[0]['its'].append(it)
    for ch in common.rec_analyze([{'rel': x[0]['rel'], 'dur': x[0]['dur'], 'size': x[0].get('size'), 'start': x[1].isoformat() if x[1] else '', 'w': x[0]['w'], 'h': x[0]['h'],
                                   'fps': x[0].get('fps'), 'device': x[0].get('device') or ''} for x in U if x[0]['kind'] == 'video'], kind='video')['chains']:   # -77 戊：同一台的連號續錄不拆場（時鐘歸零、跨日、寫成收檔時間也跟著第一支）
        own = lambda rel: next((c for c in cl if any(x['rel'] == rel for x in c['its'])), None)
        home = next((own(p) for p in ch['parts'] if own(p)), None)
        if not home: continue
        for p in ch['parts']:
            c = own(p)
            if c is home: continue
            if c: home['its'] += c['its']; cl.remove(c)
            else: home['its'].append(next(x[0] for x in U if x[0]['rel'] == p))
    out = []
    for c in cl:
        V = [x for x in c['its'] if x['kind'] == 'video']; A = [x for x in c['its'] if x['kind'] == 'audio']
        if V and (A or any(x.get('channels') for x in V)):
            out.append({'id': len(out), 'files': sorted(x['rel'] for x in c['its']), 'start': c['s'].isoformat(timespec='seconds'), 'label': c['s'].strftime('%m/%d %H:%M'), 'dur': round(max(x['dur'] for x in c['its']), 1), 'n_video': len(V), 'n_audio': len(A)})
    # who104（作者裁示）：相機時鐘錯的機位——一場裡只有 1 支影片、沒有收音檔，而且長度跟另一場的某個檔差 < 0.2%（同時開錄、同時停）→ 併回那一場
    LAST_SESS['clock'] = {}
    durs = {it['rel']: float(it['dur'] or 0) for it, _ in U}; sts = {it['rel']: st for it, st in U}
    for c in list(out):
        if len(out) < 2 or c['n_video'] != 1 or c['n_audio'] or len(c['files']) != 1: continue
        f = c['files'][0]; d = durs.get(f, 0)
        tgt = next((o for o in out if o is not c and any(abs(durs.get(g, -1) - d) <= max(0.002 * d, 0.05) for g in o['files'])), None)
        if not tgt or not d: continue
        g = next(g for g in tgt['files'] if abs(durs.get(g, -1) - d) <= max(0.002 * d, 0.05))
        mins = abs((sts[f] - sts[g]).total_seconds()) / 60 if sts.get(f) and sts.get(g) else 0
        tgt['files'] = sorted(tgt['files'] + [f]); tgt['n_video'] += 1; out.remove(c); LAST_SESS['clock'][f] = round(mins)
    for i, c in enumerate(out): c['id'] = i
    if len(out) < 2: return [], 0
    return out, max(range(len(out)), key=lambda k: (out[k]['dur'], len(out[k]['files']), -k))


def cam_multi(info):
    """相機聲音要不要逐軌列：兩條以上的音訊 stream，或合計 ≥3 聲道（兩聲道單 stream 走 lr90 的左右判斷）"""
    st = info.get('astreams') or []
    return len(st) >= 2 or sum(max(1, int(s.get('channels') or 1)) for s in st) >= 3


def _trk_title(it, i):
    s = next((x for x in it.get('astreams') or [] if x['index'] == i), {}); t = s.get('title') or s.get('handler') or ''
    return _t('np.014') % t if t and t.lower() not in ('soundhandler', 'sound handler', 'sound media handler') else ''


def cam_track_rows(it, mk, mode_):
    """ivp3（承 ses93 L13）：多音軌相機一軌一列（kind＝audio、rel＝影片、stream＝第幾條音訊 stream、channel＝那條裡第幾聲道、trk＝總序號 1 起）。
    mode_：'rec'＝另外有收音檔；'pick'＝只有相機、這支是預選的那台（講話者候選，一律標黃）；'other'＝只有相機、別台已預選。
    多條 stream 而且第 1 條以外有別的聲音：第 1 條＝機頂麥，不預選（ses93）。回 rows。"""
    T = it.get('trks') or []; live = [t for t in T if not t['silent']]
    if not T: return []
    many_st = len({t['stream'] for t in T}) > 1
    oncam = many_st and any(t['stream'] == 0 for t in live) and any(t['stream'] != 0 and t['dup'] is None for t in live)
    pair = [t for t in live if t['mix'] == 'pair']
    one = [t for t in live if t['mix'] == 'one']
    if not pair and len(one) == 2 and one[0]['stream'] == one[1]['stream']: pair = one       # 同一條 stream 的兩軌是同一份混音
    take = ({t['trk'] for t in pair[:2]} if pair[0]['stream'] == pair[1]['stream'] else {pair[0]['trk']}) if len(pair) >= 2 else {t['trk'] for t in pair}      # 跨 stream 的立體聲混音只能取一軌
    rows = []
    for t in T:
        i = t['trk']; lv = '%.0f dB' % t['p95']
        label = _t('np.015') % (i + 1, _t('np.016') % (t['stream'] + 1, _t('np.017') % (t['channel'] + 1) if t['channel'] is not None else '') if many_st else '', _trk_title(it, t['stream']))
        base = dict(kind='audio', stream=t['stream'], channel=t['channel'], key_ch=i, trk=i + 1, name=_t('np.018') % (it['name'], i + 1), channels=t['channels'], db=[])
        if t['channels'] > 1: base['db'] = [round(x['p95'], 1) for x in T if x['stream'] == t['stream']]
        role, conf, why = 'unused', 0.5, ''
        if t['silent']: rows.append(mk(it, role='unused', conf=0.9, silent=True, reason=_t('np.019') % (label, t['why']), **base)); continue
        if t['mix']:
            why = _t('np.020') % (label, t['mix_corr'])
            if i in take and mode_ == 'pick': role, conf, why = 'main', 0.55, why + _t('np.021')
            else: why += _t('np.022')
        elif t['dup'] is not None: why = _t('np.023') % (label, t['dup'] + 1, t['dup_db'])
        elif oncam and t['stream'] == 0: conf, why = 0.6, _t('np.024') % (label, lv)
        elif mode_ == 'pick': role, why = 'speaker', _t('np.025') % (label, lv)
        elif mode_ == 'other': why = _t('np.026') % (label, lv)
        elif many_st and t['stream'] > 0: role, conf, why = 'speaker', 0.55, _t('np.027') % (t['stream'] + 1, label, lv)
        else: conf, why = 0.9, _t('np.028') % (label, lv)
        rows.append(mk(it, role=role, conf=conf, reason=why, **base))
    return rows


def cam_simple_rows(it, mk, pick):
    """ivp3：單 stream、1～2 聲道的相機，只有相機的專案用——講話者候選一列（左右是兩個人的走 lr90 的左右指派，不在這裡）"""
    st = (it.get('astreams') or [None])[0]
    if not st: return []
    ch = int(st.get('channels') or 1); sp = it.get('split') or {}; act = it.get('cam_act') or []
    if sp.get('kind') == 'silent' or (act and all(a['silent'] for a in act)): return []
    c = sp.get('channel') if sp.get('kind') == 'mono' else None
    what = _t('np.029') % (_t('np.004') if c else _t('np.005')) if c is not None else (_t('np.030') if sp.get('kind') == 'stereo' else _t('np.031') if sp.get('kind') == 'unsure' else _t('np.032'))
    why = (_t('np.033') % what) if pick else _t('np.034') % what
    return [mk(it, kind='audio', stream=0, channel=c, key_ch=0, trk=1, name=_t('np.035') % it['name'], channels=ch, db=[], role='speaker' if pick else 'unused', conf=0.5, reason=why)]


def pick_camera(keep, wide_i):
    """ivp3：只有相機時，從哪一台的聲音建講話者候選。回 keep 的索引（沒有一台有聲音＝None）。
    先比可預選的講話者軌數；一樣多時以全景（以前的退路就是它），別台的講話起伏（講話與底噪差）大 6 dB 以上＝麥比較近，改用別台。"""
    score = {}
    for k, (it, c, w) in enumerate(keep):
        if cam_multi(it):
            sp = [r for r in cam_track_rows(it, lambda i_, **kw: dict(kw), 'pick') if r['role'] in ('speaker', 'main')]
            if not sp: continue
            T = it.get('trks') or []; n = len([r for r in sp if r['role'] == 'speaker']); rng = max(t['p95'] - t['p10'] for t in T if not t['silent'])
        else:
            if not it.get('astreams'): continue
            act = common.track_activity(it['path'], it['dur'], it.get('channels'), 0); it['cam_act'] = act
            live = [a for a in act if not a['silent']]
            if not live or (it.get('split') or {}).get('kind') == 'silent': continue
            n = 2 if (it.get('split') or {}).get('kind') == 'split' else 1; rng = max(a['p95'] - a['p10'] for a in live)
        score[k] = (n, rng)
    if not score: return None
    top = max(n for n, _ in score.values()); c = [k for k in score if score[k][0] == top]
    best = max(c, key=lambda k: (score[k][1], -k))
    if wide_i in c and score[best][1] - score[wide_i][1] < 6.0: return wide_i
    return best


WF_VER = 1


def face_shape(items):
    """who104（作者裁示 §4-1）：匯入時用畫面判全景——每支影片抽 3 格（25／50／75%），臉部偵測（Mac＝Apple Vision face_vision；其他＝YuNet；不用 VLM）。
    回 {rel: {'n': 每格臉數中位數, 'h': 每格最大臉高（佔畫面高）中位數}}；偵測不到引擎或失敗＝{}（退回舊規則）。快取在系統暫存 kacha_wideface.json（路徑＋大小＋時間）。
    臉高 < 0.05 的不算（背景海報、遠處路人）。"""
    import tempfile
    cp = os.path.join(tempfile.gettempdir(), 'kacha_wideface.json')
    try: cache = json.load(open(cp, encoding='utf-8'))
    except Exception: cache = {}
    def key(it):
        try: st = os.stat(it['path']); return '%d|%s|%d|%d' % (WF_VER, it['path'], st.st_size, int(st.st_mtime))
        except OSError: return None
    out, todo = {}, []
    for it in items:
        k = key(it)
        if k and k in cache: out[it['rel']] = cache[k]
        elif k: todo.append((it, k))
    if not todo: return out
    try:
        sys.path.insert(0, HERE); import face_detect as fd
    except Exception: return out
    ff = _tools().get('ffmpeg', 'ffmpeg'); tmp = tempfile.mkdtemp(prefix='kacha_wf_'); shots = {}
    try:
        from concurrent.futures import ThreadPoolExecutor
        jobs = [(it, os.path.join(tmp, '%d_%d.jpg' % (i, j)), float(it.get('dur') or 0) * fr) for i, (it, k) in enumerate(todo) for j, fr in enumerate((0.25, 0.5, 0.75))]
        def grab(job):                                                   # 只解關鍵幀（4K 長 GOP 精準 seek 一張要 3 秒）
            it, jp, t = job; subprocess.run([ff, '-v', 'error', '-y', '-skip_frame', 'nokey', '-ss', '%.2f' % t, '-i', it['path'], '-frames:v', '1', '-vf', 'scale=640:-2', '-q:v', '5', jp], capture_output=True, timeout=60)
        with ThreadPoolExecutor(max_workers=6) as ex: list(ex.map(grab, jobs))
        for it, jp, t in jobs:
            if os.path.exists(jp): shots.setdefault(it['rel'], []).append(jp)
        paths = [p_ for v in shots.values() for p_ in v]; det = {}
        cmd = fd.vision_cmd()
        if cmd:
            try: det = {p_: [f['box'] for f in r.get('faces', []) if f.get('score', 1) >= 0.5] for p_, r in fd.run_vision(cmd, paths).items()}
            except Exception: det = {}
        if not det:
            eng = fd.yunet_engine(sface=False)
            if eng:
                cv2, np = eng['cv2'], eng['np']
                for p_ in paths:
                    img = fd._imread(cv2, np, p_)
                    if img is None: continue
                    hh, ww = img.shape[:2]; eng['det'].setInputSize((ww, hh)); _, fs = eng['det'].detect(img)
                    det[p_] = [[f[0] / ww, f[1] / hh, (f[0] + f[2]) / ww, (f[1] + f[3]) / hh] for f in (fs if fs is not None else []) if f[-1] >= 0.5]
        if not det: return out
        med = lambda xs: sorted(xs)[len(xs) // 2] if xs else 0.0
        for it, k in todo:
            fr = [[b[3] - b[1] for b in det.get(p_, []) if b[3] - b[1] >= 0.05] for p_ in shots.get(it['rel'], []) if p_ in det]
            if not fr: continue
            r = {'n': med([len(x) for x in fr]), 'h': round(med([max(x) if x else 0.0 for x in fr]), 3)}
            out[it['rel']] = cache[k] = r
        try: json.dump(cache, open(cp, 'w', encoding='utf-8'))
        except Exception: pass
    except Exception as e: sys.stderr.write(_t('np.036') % e)
    finally: shutil.rmtree(tmp, ignore_errors=True)
    return out


def cam_chains(its):
    """影片續錄鏈（common.rec_analyze kind='video'）"""
    def st(it):
        t = local_dt_(it.get('created')); return t.isoformat() if t else ''
    return common.rec_analyze([{'rel': it['rel'], 'dur': it['dur'], 'size': it.get('size'), 'start': st(it), 'w': it['w'], 'h': it['h'], 'fps': it.get('fps'), 'device': it.get('device') or ''} for it in its], kind='video')


def chain_spans(videos):
    """ivp1：同一台切成好幾檔時，長度判斷要看整串。回 ({rel: 整串實際錄到的長度}, 後段 rel 集合)；不在鏈裡的不列。停錄空檔不算（停 10 分鐘不代表素材多 10 分鐘）。"""
    its = [it for it in videos if it.get('ok') and not name_hit('intro', it['name']) and not name_hit('test', it['name']) and export_kind(it['name']) != 'strong' and it['h'] <= it['w'] * 1.05]
    by = {it['rel']: it for it in its}; span, tails = {}, set()
    for ch in cam_chains(its)['chains']:
        n = sum(float(by[r]['dur']) for r in ch['parts'])
        span.update({r: n for r in ch['parts']}); tails.update(ch['parts'][1:])
    return span, tails


def more_detect(keep, mk):
    """who104 #8：keep＝[(it, conf, why)]。同資料夾、解析度與 fps 相同、檔名只差一組序號（C0001→C0002、A7734→A7735），
    而且後一支的拍攝時間在前一支「開始＋長度」之後 −5 秒～30 分鐘內 → 後一支是續錄（同一台中途停錄又開始）。回 (剩下的 keep, 續錄列)。信心 0.55（標黃，請使用者確認）。
    f6join：判斷跟錄音機續錄共用 common.rec_analyze／cont_judge（無縫續錄 vs 中斷後重開分開寫理由；三段以上的續錄都接到第一支）。"""
    an = cam_chains([it for it, c, w in keep]); by = {it['rel']: it for it, c, w in keep}; out = []; drop = set()
    for ch in an['chains']:
        for k, p_ in enumerate(ch['parts'][1:]):
            drop.add(p_); g = ch['gaps'][k]
            out.append(mk(by[p_], role='more', of=ch['parts'][0], conf=0.55, reason=_t('np.037') % (by[ch['parts'][0]]['name'], ch['why'][k])))
    return [x for x in keep if x[0]['rel'] not in drop], out


def wide_by_faces(keep):
    """keep＝[(it, conf, why)]；回 (索引, 理由) 或 (None, '')。規則：臉數中位數 ≥2 的影片裡、最大臉最小的那支；
    其他影片要嘛不到 2 張臉、要嘛最大臉至少大 1.4 倍（雙人特寫的臉比全景大）才算分得出來。"""
    if len(keep) < 2: return None, ''
    fs = face_shape([it for it, c, w in keep])
    st = [(k, fs.get(it['rel'])) for k, (it, c, w) in enumerate(keep)]
    multi = [(k, f) for k, f in st if f and f['n'] >= 2 and f['h'] > 0]
    if not multi: return None, ''
    k0, f0 = min(multi, key=lambda x: x[1]['h'])
    for k, f in st:
        if k == k0 or not f: continue
        if f['n'] >= 2 and f['h'] < f0['h'] * 1.4: return None, ''
    return k0, _t('np.038') % (f0['n'], round(f0['h'] * 100))


JOIN_WHY = {'format': _t('np.039'), 'device': _t('np.040'), 'family': _t('np.041')}


def join_items(items):
    """f6join：音檔的續錄鏈／分軌組／判斷不了（common.rec_analyze，規則 knowledge/多軌錄音辨識規則.md）。
    續錄鏈：第一段那個 item 代表整支（parts、joined＝段數、長度＝各段＋空檔、大小相加），後段另成「續錄」列（role more、of＝第一段，跟相機續錄同一套）。
    回 (items（後段拿掉）, mores [(item, 第一段 rel, 信心, 理由)], notes, unsure {rel: 原因}, tracks {rel: 說明})。"""
    aud = [it for it in items if it['kind'] == 'audio' and it.get('ok') and (it.get('ri') or {}).get('sr')]
    an = common.rec_analyze([dict(it['ri'], rel=it['rel'], dur=it['dur']) for it in aud])
    by = {it['rel']: it for it in items}; drop = set(); notes = []; mores = []; trk = {}
    for ch in an['chains']:
        ps = ch['parts']; h = by[ps[0]]; drop.update(ps[1:])
        h['parts'] = list(ps); h['joined'] = len(ps); h['dur'] = sum(float(by[r].get('dur') or 0) for r in ps) + sum(ch['gaps']); h['size'] = sum(int(by[r].get('size') or 0) for r in ps)
        for k, r in enumerate(ps[1:]):
            mores.append((by[r], ps[0], ch['conf'], _t('np.042') % (h['name'], _t('np.043') % ch['gaps'][k] if ch['gaps'][k] > 0 else _t('np.044'), ch['why'][k])))
        notes.append(_t('np.045') % (_t('np.046').join(by[r]['name'] for r in ps), len(ps), _mmss(h['dur']), _t('np.047') if any(ch['gaps']) else ''))
    for a, b, why in an['skipped']:
        w = (_t('np.048') % float(why[4:])) if why.startswith('gap:') else JOIN_WHY.get(why, why)
        notes.append(_t('np.049') % (by[b]['name'], by[a]['name'], w))
    for g in an['tracks']:
        for k, r in enumerate(g): trk[r] = _t('np.050') % (k + 1, len(g))
        notes.append(_t('np.051') % (len(g), _t('np.182').join(by[r]['name'] for r in g)))
    for r, w in an['unsure'].items(): notes.append(_t('np.052') + w + _t('np.053'))
    return [it for it in items if it['rel'] not in drop], mores, notes, an['unsure'], trk


def _suggest_rows(media, mode, unsup, session=None, extra=()):
    """掃資料夾、逐檔 probe，回 (rows, notes)。rows 每個檔（多聲道錄音拆成一個聲道一列）：
    rel path kind(video|audio|image) name dir dur w h fps channels sr created tc size db role speaker channel conf reason。
    訪談 role：wide 全景｜close 特寫（speaker＝對應講話者）｜speaker 講話者音軌（channel＝第幾軌，0 起算）｜main 主混音｜intro 片頭｜unused；短片 role：use｜unused。"""
    from concurrent.futures import ThreadPoolExecutor
    imgs = [] if mode == 'reel' else None
    vids, auds = scan(media, imgs, unsup)
    files = [(v, 'video') for v in vids] + [(a, 'audio') for a in auds] + [(i, 'image') for i in (imgs or [])] + [(x, common._media_kind(x)) for x in extra]
    ab = lambda rel: os.path.join(media, rel)
    def one(t):
        rel, kind = t; p = ab(rel); info = probe_file(p) if kind != 'image' else {'dur': 0.0, 'w': 0, 'h': 0, 'fps': 0.0, 'channels': 0, 'sr': 0, 'created': '', 'tc': '', 'ok': True}
        db = chan_levels(p) if kind == 'audio' else []
        ri = common.rec_info(p, rel) if kind == 'audio' and mode != 'reel' else None                       # f6join：WAV 表頭（時間碼、iXML、位元深度）判續錄／分軌
        fr = common.track_frames(p, info['dur'], info.get('channels')) if kind == 'audio' and mode != 'reel' and info.get('dur', 0) >= MIN_TALK_S else None
        act = common.track_activity(p, info['dur'], info.get('channels'), frames=fr) if fr is not None else []   # f6join：整段無聲軌檢查
        mp = common.mix_pair(fr, [c for c, a in enumerate(act) if not a['silent']]) if (info.get('channels') or 0) > 2 else None   # ivp0：多聲道單檔裡有沒有「＝其餘聲道加總」的兩軌（主混音）
        sp2 = stereo_probe(p, info['dur']) if (mode != 'reel' and kind in ('audio', 'video') and info.get('channels') == 2 and len(info.get('astreams') or []) < 2 and info.get('dur', 0) >= MIN_TALK_S) else None   # lr90：2 聲道要分辨一般立體聲／單聲道麥／左右各一人
        trks = None
        if mode != 'reel' and kind == 'video' and info.get('dur', 0) >= MIN_TALK_S and cam_multi(info):   # ivp3：相機有好幾軌聲音（多條 stream 或一條 ≥3 聲道）→ 逐軌量
            trks = common.cam_tracks(p, info['dur'], info['astreams'])
        try: size = os.path.getsize(p)
        except Exception: size = 0
        v_ = common.video_vfr(p, _tools().get('ffprobe', 'ffprobe')) if kind == 'video' and info.get('ok') else None
        if v_ and v_[0]: info['vfr'] = True
        return dict(info, **({'trks': trks} if trks else {}), rel=rel, path=p.replace('\\', '/'), kind=kind, name=os.path.basename(rel), dir=os.path.dirname(rel), size=size, db=[round(x, 1) for x in db], **({'split': sp2} if sp2 else {}), **({'ri': ri} if ri else {}), **({'act': act} if act else {}), **({'mixpair': mp} if mp else {}))
    with ThreadPoolExecutor(max_workers=6) as ex: items = list(ex.map(one, files))
    notes = []; rows = []
    MORES, UNS, TRK = [], {}, {}
    if mode != 'reel': items, MORES, jn, UNS, TRK = join_items(items); notes.extend(jn)     # f6join：續錄檔／分軌／判斷不了
    def mk(it, **kw):
        r = dict(it); r.update(role='unused', speaker='', channel=None, conf=0.5, reason=''); r.update(kw); return r
    for it_, head_, c_, why_ in MORES: rows.append(mk(it_, role='more', of=head_, conf=c_, reason=why_))
    if mode == 'reel':
        aud_ok = [it for it in items if it['kind'] == 'audio' and it['ok'] and it['channels'] and it['dur'] >= MIN_REEL_S and name_hit('reelmix', it['name'])]
        aud_pick = max(aud_ok, key=lambda a: a['dur']) if aud_ok else None   # mm91：像主混音／錄音檔的音檔挑最長的一個建議使用（放進旁白軌）
        for it in items:
            if it['kind'] == 'audio':
                if it is aud_pick: rows.append(mk(it, role='use', conf=0.7, reason=_t('np.054') % _mmss(it['dur'])))
                elif it['ok'] and it['channels'] and it['dur'] >= MIN_REEL_S: rows.append(mk(it, conf=0.6, reason=_t('np.055')))
                else: rows.append(mk(it, conf=0.85, reason=_t('np.056')))
                continue
            if it['kind'] == 'video' and not it['ok']: rows.append(mk(it, conf=0.9, reason=_t('np.057'))); continue
            if it['kind'] == 'video' and it['dur'] < MIN_REEL_S: rows.append(mk(it, conf=0.7, reason=_t('np.058') % it['dur'])); continue
            if name_hit('test', it['name']) or export_kind(it['name']) == 'strong': rows.append(mk(it, conf=0.55, reason=_t('np.059')))
            else: rows.append(mk(it, role='use', conf=0.9, reason=_t('np.060') if it['kind'] == 'image' else (_t('np.061') if it['h'] > it['w'] * 1.05 else _t('np.062') if it['w'] > it['h'] * 1.05 else _t('np.063')) + _t('np.064')))
            continue
        return rows, notes
    # ---- 訪談 ----
    sessions, dflt = detect_sessions(items); chosen = dflt if session is None or not (0 <= int(session) < len(sessions)) else int(session)   # ses93 L15：多場錄影
    LAST_SESS['list'], LAST_SESS['chosen'] = sessions, chosen
    if sessions:
        of = {rel: k for k, se in enumerate(sessions) for rel in se['files']}; items2 = []
        for it in items:
            k = of.get(it['rel'])
            if k is not None and k != chosen: rows.append(mk(it, conf=0.5, sess=k, reason=_t('np.065') % sessions[k]['label']))
            else: items2.append(dict(it, sess=k) if k is not None else it)
        items = items2
        notes.append(_t('np.066') % (len(sessions), _t('np.067') if session is None else _t('np.068'), sessions[chosen]['label'], _mmss(sessions[chosen]['dur'])))
    V = [it for it in items if it['kind'] == 'video']; A = [it for it in items if it['kind'] == 'audio']
    # 影片：先挑出不當機位的，再用「同一場錄影」的長度群組／拍攝時間／解析度排除外圍檔
    cand = []; xrows = []
    span, tails = chain_spans(V)
    L = lambda it: span.get(it['rel'], it['dur'])                     # ivp1：同場長度、全景挑選都看整串續錄的長度，不看單檔
    for it in V:
        n = it['name']
        if not it['ok']: rows.append(mk(it, conf=0.9, reason=_t('np.057')))
        elif name_hit('intro', n): rows.append(mk(it, role='intro', conf=0.8, reason=_t('np.069')))
        elif export_kind(n) == 'strong': xrows.append(mk(it, conf=0.7, reason=_t('np.070'))); rows.append(xrows[-1])   # stop91：長度在主場群組內時信心再降（見下）
        elif L(it) < MIN_TALK_S: rows.append(mk(it, conf=0.85, reason=_t('np.058') % it['dur']))
        elif name_hit('test', n): rows.append(mk(it, conf=0.6, reason=_t('np.071')))
        else: cand.append(it)
    ref = 0.0; ref_start = None; res_main = None
    if cand:
        tol = lambda d: max(d * 0.1, 20.0)
        one = [b for b in cand if b['rel'] not in tails] or cand      # 一串續錄只算一票
        best = max(one, key=lambda a: (sum(1 for b in one if abs(L(b) - L(a)) <= tol(L(a))), L(a)))
        grp = [b for b in one if abs(L(b) - L(best)) <= tol(L(best))]
        ref = sorted(L(b) for b in grp)[len(grp) // 2]
        starts = [d for d in (local_dt_(b['created']) for b in grp) if d]
        ref_start = sorted(starts)[len(starts) // 2] if starts else None
        rc = {}
        for b in grp: rc[(b['w'], b['h'])] = rc.get((b['w'], b['h']), 0) + 1
        res_main = max(rc, key=rc.get)
    for r in xrows:                                                # stop91：檔名像輸出檔、但長度跟同場錄影一致＝可能其實是機位 → 信心再降並說明（反正都標黃，使用者看得到）
        if ref and abs(L(r) - ref) <= max(ref * 0.1, 20.0): r['conf'] = 0.5; r['reason'] += _t('np.072') % _mmss(L(r))
    keep = []
    for it in cand:
        why, conf = [], 0.85
        st = local_dt_(it['created'])
        if it['h'] > it['w'] * 1.05: rows.append(mk(it, conf=0.6, reason=_t('np.073'))); continue
        if export_kind(it['name']) == 'weak' and ref and abs(L(it) - ref) > max(ref * 0.1, 20.0): rows.append(mk(it, conf=0.7, reason=_t('np.074') % (_mmss(L(it)), _mmss(ref)))); continue   # stop91：解析度字樣單獨不排除，長度也不同才排除
        chained = it['rel'] in span                                                    # -77 戊：同一台切成好幾檔（續錄鏈）＝確定是機位，不因為短或時間怪就丟掉
        if ref and L(it) < ref * 0.5:
            if not chained: rows.append(mk(it, conf=0.5, reason=_t('np.075') % _mmss(ref))); continue
            conf = 0.5; why.append(_t('np.075') % _mmss(ref))
        if st and ref_start and abs((st - ref_start).total_seconds()) > max(7200.0, ref):
            if not chained and not (ref and abs(L(it) - ref) <= max(ref * 0.1, 20.0)): rows.append(mk(it, conf=0.5, reason=_t('np.076') % st.strftime('%m/%d %H:%M'))); continue
            conf = min(conf, 0.5); why.append(_t('np.076') % st.strftime('%m/%d %H:%M'))
        if ref and abs(L(it) - ref) > max(ref * 0.1, 20.0): conf = min(conf, 0.55); why.append(_t('np.077') % (_mmss(L(it)), _mmss(ref)))
        if res_main and (it['w'], it['h']) != res_main: conf = min(conf, 0.55); why.append(_t('np.078') % (it['w'], it['h'], res_main[0], res_main[1]))
        keep.append((it, conf, why))
    for it_, c_, w_ in keep:                                          # who104：相機時鐘錯、被併回同一場的機位，理由寫清楚
        if it_['rel'] in (LAST_SESS.get('clock') or {}): w_.append(_t('np.079') % LAST_SESS['clock'][it_['rel']])
    keep, more_rows = more_detect(keep, mk)                            # who104 #8：同一台中途停錄又續錄 → 後一支建議「續錄」（標黃）
    rows.extend(more_rows)
    wide_i = next((k for k, (it, c, w) in enumerate(keep) if name_hit('wide', it['name'])), None)
    wide_by_name = wide_i is not None; wide_face = ''
    if wide_i is None and keep: wide_i, wide_face = wide_by_faces(keep)   # who104：檔名看不出來 → 用畫面（臉數＋臉大小）
    if wide_i is None and keep: wide_i = max(range(len(keep)), key=lambda k: (L(keep[k][0]), -k))
    # 音軌
    mixes = [it for it in A if name_hit('mix', it['name'])]; weak = not mixes
    # 錄音機的 _LR：有寫 Mix 的檔就讓它；沒有才當主混音（挑最長的，試音那場不算）。旁邊沒有別的收音軌＝照一般音檔判斷（可能左右各一個人）
    heard = [it for it in A if it['ok'] and it['channels'] and it['dur'] >= MIN_TALK_S and not name_hit('mix', it['name']) and not name_hit('aux', it['name']) and (not it['db'] or any(d >= SILENT_DB for d in it['db']))]
    lrs = [it for it in heard if name_hit('lr', it['name'])]; mics = [it for it in heard if not name_hit('lr', it['name'])]
    if mixes or mics: mixes += sorted(lrs, key=lambda it: -it['dur'])
    sess = os.path.dirname(mixes[0]['rel']) if mixes else None
    if mixes and weak and not any(os.path.dirname(it['rel']) == sess for it in mics): sess = None      # _LR 自己一個資料夾、麥克風在別的資料夾：不能拿資料夾排除麥克風
    spk_items = []; pair_main = None
    for it in A:
        n = it['name']; ch = it['channels']
        if not it['ok'] or not ch: rows.append(mk(it, conf=0.9, reason=_t('np.080'))); continue
        if it['dur'] < MIN_TALK_S: rows.append(mk(it, conf=0.85, reason=_t('np.058') % it['dur'])); continue
        if any(it is m for m in mixes):
            rows.append(mk(it, role='main', conf=(0.55 if weak else 0.9) if it is mixes[0] else 0.5, reason=(_t('np.185') + _t('np.089') if weak else _t('np.081')) if it is mixes[0] else _t('np.082')))
            if it is not mixes[0]: rows[-1]['role'] = 'unused'
            continue
        if name_hit('aux', n):                                       # stop91：排除的軌有人聲（整檔不是靜音）→ 信心 0.5 標黃，不是 0.7 默默丟掉
            d0 = it['db'][0] if it['db'] else None
            if d0 is not None and d0 > SILENT_DB: rows.append(mk(it, conf=0.5, reason=_t('np.083') % d0))
            else: rows.append(mk(it, conf=0.7, reason=_t('np.084')))
            continue
        sps = it.get('split') or {}
        if ch == 2 and sps.get('kind') == 'mono' and not (sess is not None and os.path.dirname(it['rel']) != sess):   # lr90：單邊有聲音＝單聲道麥，用有聲音的那邊
            c = sps['channel']; r = mk(it, role='speaker', channel=c, conf=sps['conf'], reason=_t('np.085') + sps['why']); rows.append(r); spk_items.append(r); continue
        if ch > 2 or (ch == 2 and sps.get('kind') == 'split'):   # 多聲道錄音（X-Live／X32／F6）、或左右各一個人的雙聲道（lr90）：一個聲道一列，沒聲音的聲道建議不使用
            mp = it.get('mixpair')
            if mp:                                            # ivp0（規則 §5 L／R 加總檢查）：通過＝預選主混音（標黃）、不當講話者；已有主混音就只排除
                take = not mixes and pair_main is None; pair_main = pair_main or (it['rel'] if take else None)
                nums = _t('np.086') % (mp['pair'][0] + 1, mp['pair'][1] + 1)
                if take: notes.append(_t('np.087') % (it['name'], nums))
            for c in range(ch):
                d = it['db'][c] if c < len(it['db']) else None
                if mp and c in mp['pair']:
                    why = _t('np.088') % (nums, mp['corr'])
                    rows.append(mk(it, role='main' if take else 'unused', channel=c, key_ch=c, conf=0.55 if take else 0.5, reason=why + (_t('np.089') if take else _t('np.090'))))
                    continue
                if d is not None and d < SILENT_DB: rows.append(mk(it, channel=c, key_ch=c, conf=0.8, silent=True, reason=_t('np.091') % (c + 1, d)))
                elif sess is not None and os.path.dirname(it['rel']) != sess: rows.append(mk(it, channel=c, key_ch=c, conf=0.5, reason=_t('np.092') % (c + 1, sess or _t('np.093'))))
                else:
                    r = mk(it, role='speaker', channel=c, key_ch=c, conf=sps['conf'] if ch == 2 else 0.6, reason=(_t('np.094') % (c + 1, _t('np.004') if c else _t('np.005'), ('%.0f dB' % d) if d is not None else _t('np.095'), sps['why'])) if ch == 2 else _t('np.096') % (c + 1, ('%.0f dB' % d) if d is not None else _t('np.095')))
                    rows.append(r); spk_items.append(r)
            continue
        d = it['db'][0] if it['db'] else None
        if d is not None and d < SILENT_DB: rows.append(mk(it, conf=0.8, silent=True, reason=_t('np.097') % d)); continue
        if sess is not None and os.path.dirname(it['rel']) != sess: rows.append(mk(it, conf=0.5, reason=_t('np.098') % (sess or _t('np.093')))); continue
        conf = 0.8 if sess is not None else 0.7; why = _t('np.099') + (_t('np.100') if sess is not None else '')
        if ref and abs(it['dur'] - ref) > ref * 0.5: conf = 0.5; why += _t('np.101') % (_mmss(it['dur']), _mmss(ref))
        if ch == 2 and sps.get('kind') == 'unsure': conf = min(conf, sps['conf'] + 0.05); why += _t('np.102') + sps['why'] + _t('np.103')
        r = mk(it, role='speaker', conf=conf, reason=why); rows.append(r); spk_items.append(r)
    for r in rows:                                                # f6join：無聲軌（整段近乎無聲／只有底噪）不當講話者、標「無聲軌」；分軌組與判斷不了寫進理由
        if r['kind'] != 'audio' or r.get('stream') is not None or r['role'] == 'more': continue
        act = r.get('act') or []; ch = r.get('channel')
        sil = [a for a in ([act[ch]] if ch is not None and ch < len(act) else act if ch is None else [])]
        if sil and all(a['silent'] for a in sil):
            r['silent'] = True
            if r['role'] in ('speaker', 'unused'):
                if r in spk_items: spk_items.remove(r)
                r.update(role='unused', conf=0.9 if ch is not None and r.get('channels', 1) > 2 else 0.8, reason=(_t('np.104') % (ch + 1) if ch is not None and r.get('channels', 1) > 1 else '') + _t('np.105') + sil[0]['why'] + _t('np.103'))
        if r['rel'] in TRK: r['reason'] += _t('np.107') + TRK[r['rel']]
        if r['rel'] in UNS: r['unsure'] = UNS[r['rel']]; r['conf'] = min(r['conf'], 0.5); r['reason'] += _t('np.108') + UNS[r['rel']] + _t('np.053')
    # ivp3：只有相機（沒有任何另外的收音檔可當講話者／主混音）→ 從一台相機的聲音建講話者候選（標黃、在確認視窗改）
    camonly = bool(keep) and not any(r['kind'] == 'audio' and r['role'] in ('speaker', 'main') for r in rows)
    pick = pick_camera(keep, wide_i) if camonly else None
    for k_, (it, c_, w_) in enumerate(keep):                      # ses93 L13／ivp3：影片的多條音軌，一軌一列
        if cam_multi(it): srows = cam_track_rows(it, mk, ('pick' if k_ == pick else 'other') if camonly else 'rec')
        elif camonly and (it.get('split') or {}).get('kind') != 'split': srows = cam_simple_rows(it, mk, k_ == pick)
        else: srows = []
        for r in srows:
            rows.append(r)
            if r['role'] == 'speaker': spk_items.append(r)
    if camonly and pick is not None: notes.append(_t('np.109') % keep[pick][0]['name'])
    for k, r in enumerate(spk_items): r['speaker'] = (_speaker_name(r['name'], k) if r.get('key_ch') is None else common.speaker_default(k + 1))
    seen = set()
    for r in spk_items:
        base = r['speaker']; n = 2
        while r['speaker'] in seen: r['speaker'] = '%s%d' % (base, n); n += 1
        seen.add(r['speaker'])
    # lr90：影片的聲音是左右各一個人？（接收器的左右聲道接進相機）只有一支影片＋沒有分軌錄音時預選；其他只顯示、不預選
    vs_k = None; vnames = []
    cands = [k for k, (it, c, w) in enumerate(keep) if (it.get('split') or {}).get('kind') in ('split', 'unsure') and not cam_multi(it)]
    if cands:
        vs_k = pick if pick in cands else next((k for k in cands if k == wide_i and keep[k][0]['split']['kind'] == 'split'), None)
        if vs_k is None: vs_k = max(cands, key=lambda k: ((keep[k][0]['split']['kind'] == 'split'), keep[k][0]['split']['conf']))
    used_names = {r['speaker'] for r in spk_items}
    def free_name():
        n = 1
        while common.speaker_default(n) in used_names: n += 1
        used_names.add(common.speaker_default(n)); return common.speaker_default(n)
    closes = []
    for k, (it, conf, why) in enumerate(keep):
        vs = None
        if (it.get('split') or {}).get('kind') in ('split', 'unsure') and not cam_multi(it):
            sp_ = it['split']; on = k == vs_k and sp_['kind'] == 'split' and not spk_items
            nL, nR = free_name(), free_name()
            if not on: used_names.discard(nL); used_names.discard(nR)
            vs = {'kind': sp_['kind'], 'on': on, 'L': nL, 'R': nR, 'conf': sp_['conf'], 'why': sp_['why'] + ('' if on else (_t('np.110') if spk_items and sp_['kind'] == 'split' else _t('np.111') if sp_['kind'] == 'unsure' else _t('np.112'))), 'Ldb': sp_.get('L'), 'Rdb': sp_.get('R')}
            if on: vnames += [nL, nR]
            if on and camonly: vs['pick'] = True                  # ivp3：只有相機時的左右指派也只是候選 → 標黃
            if sp_['kind'] == 'unsure' or sp_['conf'] < LOW_CONF + 0.1 and on or on and camonly: conf = min(conf, 0.5)
        if k == wide_i:
            wc = 0.85 if wide_by_name else 0.75 if wide_face else 0.4
            rows.append(mk(it, role='wide', conf=min(wc, conf) if (wide_by_name or wide_face) else wc, reason=(_t('np.113') if wide_by_name else wide_face if wide_face else _t('np.114')) + (_t('np.107') + _t('np.107').join(why) if why else '') + ((_t('np.115') + vs['why']) if vs else ''), **({'vs': vs} if vs else {})))
        else:
            r = mk(it, role='close', conf=conf, reason=_t('np.116') + (_t('np.107') + _t('np.107').join(why) if why else '') + ((_t('np.115') + vs['why']) if vs else ''), **({'vs': vs} if vs else {})); rows.append(r); closes.append(r)
    od_ = {r: k for k, r in enumerate(common.name_order([r['rel'] for r in closes]))}; closes.sort(key=lambda r: od_[r['rel']])
    spk_names = [r['speaker'] for r in spk_items] + vnames
    own = {}
    for r in spk_items:
        if r.get('stream') is not None: own.setdefault(r['rel'], []).append(r['speaker'])
    spk_names = [n for n in spk_names if not any(n in v[:1] for v in own.values())]; rest = []
    for r in closes:
        if own.get(r['rel']): r['speaker'] = own[r['rel']][0]; r['conf'] = min(r['conf'], 0.8); r['reason'] += _t('np.117') % r['speaker']
        else: rest.append(r)
    for i, r in enumerate(rest):
        if i < len(spk_names):
            r['speaker'] = spk_names[i]
            r['conf'] = min(r['conf'], 0.8 if len(spk_names) == 1 and len(rest) == 1 else 0.45); r['reason'] += _t('np.118') % r['speaker']
        else: r['conf'] = min(r['conf'], 0.5); r['reason'] += _t('np.119')
    for r in rows:
        if (r.get('vs') or {}).get('on'): notes.append(_t('np.120') % (r['name'], r['vs']['L'], r['vs']['R']))
    if not any(r['role'] == 'main' for r in rows) and len(spk_items) == 1: notes.append(_t('np.121'))
    return rows, notes


def suggest_rows(media, mode, session=None, extra=()):
    """回 (rows, notes, unsupported)。unsupported＝看得到但不能用的影音檔（BRAW／R3D／INSV…的副檔名、讀不到的壞檔）：不進 rows（視窗不給勾選），視窗底部用紅字列出原因與建議（stop91，不再靜默略過）。"""
    unsup = []; rows, notes = _suggest_rows(media, mode, unsup, session, extra); good = []
    for r in rows:
        if (r['kind'] == 'video' and not r.get('ok')) or (r['kind'] == 'audio' and (not r.get('ok') or not r.get('channels'))):
            unsup.append({'rel': r['rel'], 'ext': os.path.splitext(r['rel'])[1].lower(), 'what': _t('np.122'), 'hint': _t('np.123'), 'unread': True})
        else: good.append(r)
    for u in unsup:
        p = os.path.join(media, u['rel']); u.update(path=p.replace('\\', '/'), name=os.path.basename(u['rel']), dir=os.path.dirname(u['rel']))
        try: u['size'] = os.path.getsize(p)
        except Exception: u['size'] = 0
    unsup.sort(key=lambda u: u['rel'].lower())
    return good, notes, unsup


def detect_kind(rows, mode):
    """mm91：素材看起來像哪一種專案。回 {'kind': 'talk'|'reel', 'why': 說明}（跟目前 mode 不同才回，一樣回 None）。
    訪談＝≥2 支同場長片（長度差 ≤10% 或 20 秒，≥30 秒）＋有分軌／混音音檔（長度跟影片同一級，或多聲道錄音）；
    短片＝訪談模式匯入、影片大多是直式、沒有任何夠長的音檔。"""
    seen = set(); vids = []; auds = []
    for r in rows:
        k = (r['rel'], r.get('kind'))
        if k in seen or r.get('stream') is not None: continue      # ses93：影片的音軌列不算獨立音檔
        seen.add(k)
        if r['kind'] == 'video' and r.get('ok') and r.get('dur', 0) >= 1.0: vids.append(r)
        elif r['kind'] == 'audio' and r.get('ok') and r.get('channels') and r.get('dur', 0) >= MIN_TALK_S: auds.append(r)
    cand = [v for v in vids if v['dur'] >= 30 and v['w'] >= v['h'] and export_kind(v['name']) != 'strong' and not name_hit('test', v['name']) and not name_hit('intro', v['name'])]
    tol = lambda d: max(d * 0.1, 20.0)
    grp = max(([b for b in cand if abs(b['dur'] - a['dur']) <= tol(a['dur'])] for a in cand), key=len, default=[])
    if len(grp) >= 2:
        ref = sorted(b['dur'] for b in grp)[len(grp) // 2]
        if any(a['dur'] >= ref * 0.5 or a['channels'] > 2 for a in auds):
            return None if mode == 'talk' else {'kind': 'talk', 'why': _t('np.124') % (len(grp), _mmss(ref), len(auds))}
    if mode == 'talk' and vids and not auds:
        vert = [v for v in vids if v['h'] > v['w'] * 1.05]
        if len(vert) >= max(1, int(len(vids) * 0.8 + 0.5)): return {'kind': 'reel', 'why': _t('np.125') % (len(vids), len(vert))}
    return None


def mix_hint(rows):
    """mix90：講話者音軌 ≥2、沒有主混音 → 將自動生成總混音。kind：c＝同一台錄音機（同一個檔的不同聲道，或長度與取樣率相同）、b＝各自時鐘（無線麥內錄等，會自動對時）。"""
    spk = [r for r in rows if r.get('role') == 'speaker']; mains = [r for r in rows if r.get('role') == 'main']
    vs = [r for r in rows if r.get('role') in ('wide', 'close') and (r.get('vs') or {}).get('on')]   # lr90：影片的左右聲道各算一位
    n = len(spk) + sum(len([k for k in 'LR' if r['vs'].get(k)]) for r in vs); spk = spk + vs
    if mains or n < 2: return {'auto': False}
    same = len({r['rel'] for r in spk}) == 1 or (len({r.get('sr') for r in spk}) == 1 and max(r['dur'] for r in spk) - min(r['dur'] for r in spk) <= 0.05)
    return {'auto': True, 'kind': 'c' if same else 'b', 'n': n, 'strength': '標準', 'conf': 0.9 if same else 0.7,
            'why': _t('np.126') % n if same else _t('np.127') % n}


def local_dt_(s):
    try: sys.path.insert(0, HERE); import bin_tags; return bin_tags.local_dt(s)       # 一律 aware（gotchas 2026-11-19：混 iPhone 帶時區與 FX3 不帶的才不會例外）
    except Exception: return None


def _mmss(s): s = int(round(s)); return '%d:%02d' % (s // 60, s % 60) if s < 3600 else '%d:%02d:%02d' % (s // 3600, s % 3600 // 60, s % 60)


def overlay_current(rows, old, media, mode, proj=None, unsup=()):
    """既有專案：把「目前專案實際用的對應」蓋到建議上（讓視窗重開時顯示現況）。有確認過的 media_map 直接用它；舊專案沒有就由 podcast／media.files 反推。"""
    mm = old.get('media_map') or {}
    if mm.get('confirmed') and mm.get('items'):
        K = common.rel_key   # L24：NFC（Windows 另外不分大小寫）才比
        io_ = False
        if mode == 'talk': old = json.loads(json.dumps(old)); io_ = common.sync_cam_map(old, {}); mm = old['media_map']      # 影片的角色照專案現況（之前的版本換過機位沒寫回對應表）；只給視窗看，不寫檔
        byk = {(K(i.get('rel')), i.get('stream'), i.get('channel')): i for i in mm['items']}
        more_, seen_ = {K(i.get('rel')) for i in mm['items'] if i.get('role') == 'more'}, set()      # ivp4
        use_ = {K(common.append_rel(old, d['file'])) for d, _ in common._audio_refs(old.get('podcast') or {})}      # 續錄段那支相機的聲音還有人在用：照舊擋下（還沒選接在哪一支後面），放行的話那個人會不見
        vid_ = {K(r['rel']) for r in rows if not r.get('trk')} - use_
        for r in [r for r in rows if K(r['rel']) in more_]:
            if K(r['rel']) in seen_ or r.get('trk') and K(r['rel']) in vid_: rows.remove(r)
            else: seen_.add(K(r['rel'])); r.update(channel=None, stream=None); r.pop('trk', None); r.pop('vs', None)
        for r in rows:
            i = byk.get((K(r['rel']), r.get('stream'), r.get('channel'))) or (byk.get((K(r['rel']), r.get('stream'), None)) if r.get('channel') is None else None)
            if not i and r.get('trk') and r.get('channel') == 0 and (K(r['rel']), r['stream'], None) in byk: i = dict(byk[(K(r['rel']), r['stream'], None)], channel=None)   # ivp3：以前整條 stream 一列
            if i: r.update(role=i.get('role', 'unused'), speaker=i.get('speaker', ''), channel=i.get('channel', r.get('channel')), conf=1.0, reason=_t('np.128'), backup=bool(i.get('backup')), also=list(i.get('also') or []), **({'of': i['of']} if i.get('of') else {}), **({'seq': i['seq']} if i.get('of') and isinstance(i.get('seq'), int) else {}))      # -77 g1：排過的順序也要帶回視窗，不然再按確定就沒了
            elif r.get('trk'): r.update(role='unused', speaker='', conf=0.9)                     # ivp3：確認過的專案多列出來的相機音軌，不算新檔
            else: r.update(role='unused', speaker='', conf=0.5, reason=_t('np.129'))
            if i and r.get('vs'): r['vs'] = dict(r['vs'], on=bool(i.get('vs')), **({'L': i['vs']['L'], 'R': i['vs']['R']} if i.get('vs') else {}))
        pos_ = {(K(i.get('rel')), i.get('stream'), i.get('channel')): n for n, i in enumerate(mm['items'])}; at_ = lambda r: pos_.get((K(r['rel']), r.get('stream'), r.get('channel')), -1)      # 確認過、檔還在、只是這次讀不到：原本的指定附給視窗（keep），按確定照舊送回來，不當成「不使用」
        for u in unsup:
            kp_ = [dict(i, rel=u['rel'], kind=common._media_kind(u['rel'])) for i in mm['items'] if u.get('unread') and K(i.get('rel')) == K(u['rel']) and i.get('role') != 'unused']
            if kp_: u['keep'] = kp_
        if any(u.get('keep') for u in unsup):                          # 少了那幾支，其他列的自動排法會跟著變：照確認過的順序排回去
            n_ = -1; od_ = {}
            for r in rows: n_ = at_(r) if at_(r) >= 0 else n_; od_[id(r)] = n_
            rows.sort(key=lambda r: od_[id(r)])
        heads_ = lambda rs: {(K(r['rel']), r['kind']) for r in rs if r['role'] in (('speaker', 'main') if r['kind'] == 'audio' else ('wide', 'close'))}
        head_ = heads_(rows) | heads_([i for u in unsup for i in u.get('keep') or []])
        for r in rows:                                               # 接的那一支已經沒在用的續錄段＝不使用（不然改別的一列也按不了確定）；片頭那支正當機位（io_）＝照舊擋下，不然主全景會不見
            if not io_ and r['role'] == 'more' and (K(r.get('of')), r['kind']) not in head_ and not (r['kind'] == 'audio' and K(r['rel']) in use_): r['role'] = 'unused'; r.pop('of', None)
        ws_ = [n for n, r in enumerate(rows) if r['role'] == 'wide' and r['kind'] == 'video']; mw_ = next((K(i.get('rel')) for i in mm['items'] if i.get('role') == 'wide'), ''); mw_ = mw_ if mw_ in common.map_gone(old) else K(((old.get('podcast') or {}).get('wide') or {}).get('camera') or ''); w_ = next((n for n in ws_ if K(rows[n]['rel']) == mw_), None)
        if w_ is not None and w_ != ws_[0]: rows.insert(ws_[0], rows.pop(w_))      # 多支全景：第一支＝主全景（照檔名排的話，改別的一列再按確定，主全景會跟著換掉）
        for u in unsup:                                              # 讀不到的那幾支放回原本的位置（at＝插在第幾列前面）：機位的順序、哪支是主全景都照舊
            if not u.get('keep'): continue
            u['keep'] = [i for i in u['keep'] if i['role'] != 'more' or (K(i.get('of')), i['kind']) in head_]
            w0_ = next((n for n, r in enumerate(rows) if r['role'] == 'wide' and r['kind'] == 'video'), len(rows))
            for i in u['keep']:
                i['at'] = next((n for n, r in enumerate(rows) if at_(r) > at_(i)), len(rows))
                if i['role'] == 'wide': i['at'] = min(i['at'], w0_) if K(i['rel']) == mw_ else max(i['at'], w0_ + 1) if w_ is not None else i['at']; i['main'] = K(i['rel']) == mw_
        return rows
    ab = lambda rel: _norm(os.path.join(media, rel))
    if mode == 'reel':
        used = {_norm(os.path.join(media, f)) for f in ((old.get('media') or {}).get('files') or []) + ((old.get('media') or {}).get('images') or [])}
        vfiles = set()
        if proj:
            try: vfiles = {_norm(v['file'] if os.path.isabs(v['file']) else os.path.join(proj, v['file'])) for v in (common.load_json(common.rpath(proj, 'voice.json')) or {}).get('voice') or [] if isinstance(v, dict) and v.get('file')}
            except Exception: vfiles = set()
        for r in rows:
            if r['kind'] == 'audio':                                 # mm91：短片專案裡的獨立音檔＝旁白軌有它就是「使用」
                on = ab(r['rel']) in vfiles; r.update(role='use' if on else 'unused', conf=1.0 if on else 0.9, reason=_t('np.130') if on else _t('np.131')); continue
            on = ab(r['rel']) in used; r.update(role='use' if on else 'unused', conf=1.0 if on else 0.9, reason=_t('np.132') if on else _t('np.131'))
        return rows
    old = json.loads(json.dumps(old)); common.cam_unjoin(old)       # ivp2：接好的相機聲音對回原本的影片
    opc = old.get('podcast') or {}; roles = {}
    jmap = {_norm(j['file']): j['parts'] for j in opc.get('audio_joins') or [] if isinstance(j, dict) and j.get('file') and j.get('parts')}   # f6join：串好的那支 → 原始各段
    def put(path, role, **kw):
        if path and _norm(path) in jmap:
            ps = jmap[_norm(path)]; path = ps[0]
            for n_, x in enumerate(ps[1:], 1): roles.setdefault(_norm(x), []).append(dict(role='more', of=common.append_rel(old, ps[0]), seq=n_))
        if path: roles.setdefault(_norm(path), []).append(dict(role=role, **kw))
    for s in opc.get('speakers') or []:
        a = s.get('audio') or {}; put(a.get('file'), 'speaker', speaker=s.get('name', ''), channel=a.get('channel'), stream=a.get('stream'))
        if s.get('camera'): put(os.path.join(media, s['camera']), 'close', speaker=s.get('name', ''))
    w = (opc.get('wide') or {}).get('camera'); put(os.path.join(media, w) if w else '', 'wide')
    sq_ = {c['file']: n for l in common.cam_more(opc).values() for n, c in enumerate(l, 1)}
    for c in opc.get('cameras') or []:
        f = c.get('file') if isinstance(c, dict) else c; cr = (c.get('role') if isinstance(c, dict) else '') or ''   # who104：備用全景＝wide；不使用＝不放（視窗顯示不使用）
        if cr == 'unused': continue
        if cr == 'more': put(os.path.join(media, f), 'more', of=c.get('of', ''), **({'seq': sq_[f]} if f in sq_ else {})); continue
        if f and not any(x['role'] in ('close', 'wide', 'broll') for x in roles.get(_norm(os.path.join(media, f)), [])): put(os.path.join(media, f), cr if cr in ('wide', 'broll') else 'close')
    ma = opc.get('main_audio') or {}
    for c_ in common.main_channels(old) or [None]: put(ma.get('file'), 'main', channel=c_, stream=ma.get('stream'))      # ivp0：主混音可以是同一檔的兩個聲道
    inf = ((old.get('deliver') or {}).get('project') or {}).get('intro_file'); put(inf, 'intro')
    for r in rows:
        hit = roles.get(ab(r['rel'])) or []
        if r['kind'] == 'video':                                   # lr90：影片當收音來源的講話者＝這支影片的左右聲道指派，不是影片本身的角色
            vh = {h.get('channel'): h.get('speaker') for h in hit if h['role'] == 'speaker' and h.get('channel') in (0, 1) and h.get('stream') is None}; hit = [h for h in hit if h['role'] != 'speaker']
            if vh: r['vs'] = dict(r.get('vs') or {'kind': 'split', 'conf': 1.0, 'why': _t('np.133')}, on=True, L=vh.get(0, ''), R=vh.get(1, ''))
            elif r.get('vs'): r['vs']['on'] = False
        if r.get('stream') is not None:                                  # ses93 L13：影片的某一條音軌
            all_ = hit; hit = [h for h in all_ if h.get('stream') == r['stream'] and h.get('channel') == r.get('channel')]
            if not hit and r.get('trk') and r.get('channel') in (None, 0):          # ivp3：整條 stream（沒寫聲道）／只有一條音軌時沒寫 stream
                hit = [h for h in all_ if h['role'] in ('speaker', 'main') and h.get('channel') is None and (h.get('stream') == r['stream'] or h.get('stream') is None and r['trk'] == 1 and not r.get('vs'))]
                if hit: r['channel'] = None
        elif r.get('channel') is not None and r['kind'] == 'audio': hit = [h for h in hit if h.get('channel') == r['channel'] and h.get('stream') is None]
        elif r['kind'] == 'audio': hit = [h for h in hit if (h.get('channel') is None or r.get('channel') is None) and h.get('stream') is None]
        elif r['kind'] == 'video': hit = [h for h in hit if h.get('stream') is None]
        if hit and hit[0]['role'] == 'more': r['of'] = hit[0].get('of', ''); r.update({k: hit[0][k] for k in ('seq',) if k in hit[0]})
        if hit: h = hit[0]; r.update(role=h['role'], speaker=h.get('speaker', ''), channel=h.get('channel', r.get('channel')), conf=1.0, reason=_t('np.133'), also=[x.get('speaker', '') for x in hit[1:] if x['role'] == 'close' and h['role'] == 'close' and x.get('speaker')])   # who104：同一台拍多人
        else: r.update(role='unused', speaker='', conf=0.9, reason=_t('np.131'))
    return rows


def after_hint(rows, old):
    """ivp4：確認視窗裡「不使用」的檔如果接得上目前這一場的某一支，附上 after＝{of, name, shifts}（視窗顯示「接在這一場後面」鈕）"""
    used = {common.rel_key(r['rel']) for r in rows if r['role'] != 'unused'}
    todo = [r for r in rows if r['role'] == 'unused' and r['kind'] in ('video', 'audio') and common.rel_key(r['rel']) not in used]
    if not todo: return
    heads = {common.rel_key(r['rel']): r['rel'] for r in rows if r['role'] in ('wide', 'close', 'speaker', 'main')}
    got = {x['file']: x for x in common.append_candidates(old, list(dict.fromkeys(r['rel'] for r in todo)))}
    for r in todo:
        x = got.get(common.append_full(old, r['rel']))
        c = next((c for c in (x or {}).get('candidates') or [] if c['of'] == x['best']), None)
        of = heads.get(common.rel_key(common.append_rel(old, c['of']))) if c else None
        if not of: continue
        r['after'] = {'of': of, 'name': c['name'], 'shifts': c['shifts']}
        if c['shifts']:                                          # 插在中間：整串新的順序一起給視窗（排過的順序會留著，不能只靠檔名）
            ps = next((h['parts'] for h in common.append_heads(old).values() if h['head'] == c['of']), [])
            if ps: ps = list(ps); ps.insert(c['at'], x['file']); r['after']['order'] = [common.append_rel(old, p) for p in ps[1:]]


def mm_doc(items, media, mode):
    """確認過的對應（存 project.json media_map）。seen＝確認當下掃到的全部檔（含不支援、讀不到的），之後重開專案比對「多了幾個檔」時用（flow92 L16）。"""
    return {'confirmed': True, 'at': dt.datetime.now().isoformat(timespec='seconds'), 'items': items, 'seen': sorted(x['rel'] for x in common.scan_media(media, mode, ONLY))}


native_talk = lambda P: '訪談' in str(P.get('mode', ''))


def map_asis(old, rows, unsup):
    """視窗沒有改就按確定時能不能什麼都不做：確認過、沒有新的檔、專案也已經有機位或講話者（影片剪輯＝有素材）。"""
    mm = old.get('media_map') or {}; pc = old.get('podcast') or {}; md = old.get('media') or {}
    if not mm.get('confirmed') or not mm.get('items') or old.get('import_pending'): return False
    if not (((pc.get('wide') or {}).get('camera') or pc.get('speakers') or pc.get('cameras')) if native_talk(old) else (md.get('files') or md.get('images'))): return False
    q = json.loads(json.dumps(old)); common.cam_unjoin(q); pq = q.get('podcast') or {}; jn = {_norm(j['file']): j['parts'][0] for j in pq.get('audio_joins') or [] if j.get('file') and j.get('parts')}
    use = {common.rel_key(common.append_rel(q, jn.get(_norm(d['file']), d['file']))) for d, _ in common._audio_refs(pq)}; has = {s.get('name') for s in pq.get('speakers') or [] if (s.get('audio') or {}).get('file')}; ma = pq.get('main_audio') or {}
    ns_ = lambda r: [r.get('speaker')] if r['kind'] == 'audio' and r['role'] == 'speaker' and not r.get('backup') else [r['vs'].get(k) for k in 'LR'] if r['role'] in ('wide', 'close') and (r.get('vs') or {}).get('on') else []      # 這一列在視窗裡是哪幾位的收音
    if native_talk(old) and not ma.get('file') and not ma.get('auto') and (any(r['role'] == 'main' for r in rows) or len({n for r in rows for n in ns_(r) if n}) >= 2): return False      # 時間軸刪掉主混音：視窗還顯示在用（或寫明會自動混音）→ 按確定照舊放回來
    for r in rows:                                                   # 時間軸刪掉某人的收音：同上；換過麥、合併成備援的不算（那位有別的收音，或那條聲音還有人用）
        if any(n and n not in has for n in ns_(r)) and common.rel_key(r['rel']) not in use: return False
    gone_ = common.map_gone(old)
    if any(r['role'] != 'unused' and common.rel_key(r['rel']) in gone_ for r in rows): return False      # 重新掃描時不在、現在放回來的檔：按確定照舊放回專案
    known = {common.rel_key(i.get('rel')) for i in mm['items']} | {common.rel_key(x) for x in mm.get('seen') or []}
    return all(common.rel_key(r['rel']) in known for r in list(rows) + list(unsup))


def pend_write(spec, pending):
    """flow92：不經確認視窗建／重掃的專案，把低信心（標黃）的項目寫進 project.json 的 notes（給人看的句子）與 import_pending（項目＋原因）；開專案時狀態列提示一次「有 N 項素材判斷待確認」。
    沒有待確認＝清掉舊的。使用者之後經確認視窗確認（media_map confirmed）就不再有 pending。"""
    spec['notes'] = [n for n in (spec.get('notes') or []) if not str(n).startswith(('素材判斷待確認', '這個資料夾看起來有', _t('np.134').split('%')[0], _t('np.066').split('%')[0]))] + list(SESS_NOTES)      # ses93 L15：多場錄影的提示（不經視窗選最完整那場）也記在這裡
    if pending:
        spec['notes'] += [_t('np.134') % (x['rel'] + (_t('np.135') % (x['stream'] + 1) if x.get('stream') is not None else '') + ('#%d' % x['channel'] if x.get('channel') is not None else ''), x['reason'] or _t('np.136') % x['conf']) for x in pending[:12]]
        spec['import_pending'] = {'n': len(pending), 'items': pending[:50], 'shown': False}
    else: spec.pop('import_pending', None)


def reel_voice_sync(proj, media, amap, auds):
    """mm91：短片專案——確認視窗裡標「使用」的獨立音檔放進旁白軌（voice.json，從 0 秒開始、整檔）；改回「不使用」的從旁白軌拿掉（只動確認視窗管的那些檔，使用者自己加的旁白不動）。"""
    f = common.rpath(proj, 'voice.json'); aset = {_norm(os.path.join(media, a)): a for a in auds}
    role = {_norm(os.path.join(media, i['rel'])): i['role'] for i in amap if _norm(os.path.join(media, i['rel'])) in aset}
    try: doc = common.load_json(f) or {}
    except Exception: doc = {}
    if isinstance(doc, list): doc = {'voice': doc}
    cur = [v for v in doc.get('voice') or [] if isinstance(v, dict) and v.get('file')]
    key = lambda v: _norm(v['file'] if os.path.isabs(v['file']) else os.path.join(proj, v['file']))
    keep = [v for v in cur if role.get(key(v)) != 'unused']
    have = {key(v) for v in keep}; ids = {str(v.get('id')) for v in keep}; n = 1
    for k, r in role.items():
        if r != 'use' or k in have: continue
        while 'v%d' % n in ids: n += 1
        ids.add('v%d' % n); keep.append({'id': 'v%d' % n, 'file': os.path.normpath(os.path.join(media, aset[k])), 'start_s': 0.0, 'in_s': 0.0, 'gain_db': 0.0, 'mute': False})
    if keep == cur and os.path.exists(f): return
    if not keep and not os.path.exists(f): return
    os.makedirs(os.path.dirname(f), exist_ok=True)
    doc['version'] = 1; doc['voice'] = keep; common.save_json(f, doc, ensure_ascii=False, indent=1)


def fill_missing(dst, src):
    """mm91：專案換另一種類型（短片↔訪談）時，補上樣板裡專案還沒有的設定（已有的一律不動）。"""
    for k, v in src.items():
        if k not in dst: dst[k] = json.loads(json.dumps(v))
        elif isinstance(dst[k], dict) and isinstance(v, dict): fill_missing(dst[k], v)


def clean_items(items):
    out = []
    for i in items or []:
        if not isinstance(i, dict) or not i.get('rel'): continue
        ch = i.get('channel')
        it = {'rel': str(i['rel']).replace('\\', '/'), 'channel': int(ch) if ch not in (None, '') else None, 'role': i.get('role') or 'unused', 'speaker': str(i.get('speaker') or '').strip()}
        if i.get('backup') and it['role'] == 'speaker' and it['speaker']: it['backup'] = True       # mix93：同一人的第二份收音（備援）；speaker 名稱＝它備援的那位講話者
        if i.get('stream') not in (None, ''): it['stream'] = int(i['stream'])      # ses93 L13：影片的第幾條音軌（0 起算）
        if it['role'] == 'more' and i.get('of'): it['of'] = str(i['of']).replace('\\', '/')      # who104 #8：續錄檔接在哪一支後面（f6join：音檔也一樣）
        if it.get('of') and isinstance(i.get('seq'), int): it['seq'] = i['seq']      # ivp4：續錄段的順序（接在後面的檔不照檔名排）
        if i.get('silent'): it['silent'] = True                                        # f6join：無聲軌（掃描判斷，素材庫標示用）
        if i.get('unsure'): it['unsure'] = str(i['unsure'])[:300]                       # f6join：判斷不了的原因
        if it['role'] == 'close' and isinstance(i.get('also'), list):                 # who104：雙人鏡——同一台特寫還拍到誰（speaker＝第一位）
            al = [str(x).strip() for x in i['also'] if str(x or '').strip() and str(x).strip() != it['speaker']]
            if al and it['speaker']: it['also'] = list(dict.fromkeys(al))
        v = i.get('vs')
        if isinstance(v, dict) and v.get('on') and it['role'] in ('wide', 'close') and (str(v.get('L') or '').strip() or str(v.get('R') or '').strip()): it['vs'] = {'on': True, 'L': str(v.get('L') or '').strip(), 'R': str(v.get('R') or '').strip()}   # lr90：這支影片的左右聲道各是一位講話者（ivp3：空的那邊＝不使用）
        out.append(it)
    return out


def more_order(rels, seq):
    """接在同一支後面的續錄段怎麼排：使用者排過的（seq）照他的順序；沒排過的照檔名插進去；「接在這一場後面」加的（seq ≥ 1000）一律最後。"""
    rk = {r: k for k, r in enumerate(common.name_order(rels))}; s = {r: seq.get(r) for r in rels}
    out = sorted((r for r in rels if s[r] is not None and s[r] < 1000), key=lambda r: (s[r], rk[r]))
    for r in sorted((r for r in rels if s[r] is None), key=rk.get): out.insert(next((k for k, x in enumerate(out) if rk[x] > rk[r]), len(out)), r)
    return out + sorted((r for r in rels if s[r] is not None and s[r] >= 1000), key=lambda r: (s[r], rk[r]))


SEAM_SAY = []                                                  # 這次要讓使用者看到的接縫訊息（沿用上次的空檔、有檔讀不到還不能定案）→ podcast.seam_note


def seam_log(notes):
    """接聲音時的記錄函式：照樣印；使用者要知道的另外寫進 notes 與 SEAM_SAY（App 不留一般輸出）"""
    return common.seam_say(common.seam_say(lambda m: print(m, flush=True), notes), SEAM_SAY)


def build_talk_assign(spec, media, items, notes, scanned, join_dir=None):
    """用確認過的對應填訪談專案 spec（跟自動偵測同一種欄位寫法）；回 (機位清單)。
    join_dir（f6join）：錄音機續錄檔無損串接到這裡（<專案>/audio），講話者／主混音改指串好的那支，podcast.audio_joins 記來源各段。"""
    K = common.rel_key; act = {K(r): r for r in scanned}      # L24：媒體對應裡的檔名（NFD／大小寫不同）→ 換成磁碟上掃到的實際寫法
    items = [dict(i, rel=act.get(K(i['rel']), i['rel'])) for i in items]
    exists = lambda rel: os.path.exists(os.path.join(media, rel))
    mp = lambda rel: rel if os.path.isabs(rel) else media + '/' + rel          # ivp4：素材資料夾外的檔（media.extra）記完整路徑
    its = [i for i in items if exists(i['rel'])]
    AEXT = set(common.SCAN_RULES.get('talk', {}).get('audio') or ['.wav'])
    is_aud = lambda rel: os.path.splitext(rel)[1].lower() in AEXT
    joins = {}                                            # f6join：確認過的音檔續錄（role more、of＝第一段）→ {第一段: [各段]}
    for i in its:
        if i['role'] == 'more' and i.get('of') and is_aud(i['rel']): joins.setdefault(act.get(K(i['of']), i['of']), []).append(i['rel'])
    seq = {i['rel']: i['seq'] for i in its if i.get('seq') is not None}
    joins = {h: [h] + more_order(v, seq) for h, v in joins.items() if exists(h)}
    for i in its:                                         # ivp0：溢位檔頭的收音檔（單一支也一樣）→ 重寫成 RF64 放專案 audio/，之後各步驟讀修好的那支
        if join_dir and i['role'] in ('speaker', 'main') and is_aud(i['rel']) and i['rel'] not in joins and common.wav_wrapped(os.path.join(media, i['rel'])): joins[i['rel']] = [i['rel']]
    jdone = {}
    _bn = {}
    for h in joins: _bn.setdefault(os.path.basename(h).lower(), []).append(h)
    def jname(h):                                     # 串好的檔名：不同資料夾的續錄第一段同名（兩台錄音機各一個 A/、B/）→ 加上相對路徑避免互蓋；不同名＝跟以前一樣只用檔名
        if len(_bn[os.path.basename(h).lower()]) < 2: return os.path.basename(h)
        return re.sub(r'[\\/:*?"<>|]+', '_', h)
    seam_memo = {}                                        # ivp4：同一台錄音機的各軌共用接縫
    def others_of(rel):                                   # 同一場的其他影音檔（量停錄接縫用）：不含這條續錄鏈本身
        mine = set(joins[rel]); use = ('wide', 'close', 'speaker', 'main', 'more')
        return sorted({os.path.join(media, i['rel']) for i in its if i['role'] in use and i['rel'] not in mine and exists(i['rel'])})
    def afile(rel):                                       # 講話者／主混音的收音檔絕對路徑：續錄的第一段 → 串好的那支（中斷後重開的空檔依時間碼補靜音）
        if rel not in joins or not join_dir: return mp(rel)
        if rel not in jdone:
            ps = [os.path.join(media, r) for r in joins[rel]]; kept = common.join_kept(os.path.join(join_dir, jname(rel)), ps)
            if kept: jdone[rel] = kept.replace('\\', '/'); return jdone[rel]
            inf = [common.rec_info(p_, r) for p_, r in zip(ps, joins[rel])]
            try:
                to = os.path.join(join_dir, jname(rel)); ff = _tools().get('ffmpeg', 'ffmpeg')
                gaps = common.rec_seams(ps, inf, others_of(rel), to, ff, log=seam_log(notes), memo=seam_memo, peers=[([os.path.join(media, r) for r in joins[h]], os.path.join(join_dir, jname(h))) for h in joins if h != rel]) if len(ps) > 1 else []      # ivp3：別台那段仍在錄才留空
                jdone[rel] = common.rec_join(ps, to, gaps, ff).replace('\\', '/')
            except Exception as e:
                notes.append(_t('np.137') % (os.path.basename(rel), str(e)[-120:])); jdone[rel] = mp(rel); return jdone[rel]
            if common.join_fmt(ps): notes.append(_t('np.184') % _t('np.046').join(os.path.basename(r) for r in joins[rel]))
            if len(joins[rel]) == 1: notes.append(_t('np.138') % (os.path.basename(rel), jdone[rel]))
            else: notes.append(_t('np.139') % (_t('np.046').join(os.path.basename(r) for r in joins[rel]), len(joins[rel]), _t('np.140') + _t('np.182').join(_t('np.141') % g for g in gaps if g > 0) if any(gaps) else '', jdone[rel]))
        return jdone[rel]
    gone = [i['rel'] for i in items if not exists(i['rel']) and i['role'] != 'unused']
    if gone: notes.append(_t('np.142') + _t('np.182').join(gone[:4]))
    sp, seen = [], set()
    bks = [x for x in its if x['role'] == 'speaker' and x.get('backup')]
    prim = {x['speaker'] for x in its if x['role'] == 'speaker' and not x.get('backup') and x['speaker']}
    bks = [b for b in bks if b['speaker'] in prim]                                      # 沒有對應主收音的「備援」當一般講話者
    for i in (x for x in its if x['role'] == 'speaker' and x not in bks):
        nm = i['speaker'] or common.speaker_default(len(sp) + 1); base = nm; n = 2
        while nm in seen: nm = '%s%d' % (base, n); n += 1
        seen.add(nm); a = {'file': afile(i['rel'])}
        if i['channel'] is not None: a['channel'] = i['channel']
        if i.get('stream') is not None: a['stream'] = i['stream']      # ses93 L13：影片的第幾條音軌
        sp.append({'name': nm, 'audio': a, 'camera': '', 'camera_offset_s': 0.0, '_src': i})
    for i in (x for x in its if x['role'] in ('wide', 'close') and x.get('vs')):      # lr90：影片的左／右聲道＝兩位講話者（audio.file＝影片、channel 0／1；同一支影片同一個時鐘）
        for c, key in ((0, 'L'), (1, 'R')):
            nm = i['vs'][key]; base = nm; n = 2
            if not nm: continue
            while nm in seen: nm = '%s%d' % (base, n); n += 1
            seen.add(nm); sp.append({'name': nm, 'audio': {'file': mp(i['rel']), 'channel': c}, 'camera': '', 'camera_offset_s': 0.0, '_src': {'speaker': nm}})
    closes = [x for x in its if x['role'] == 'close']; wides = [x for x in its if x['role'] == 'wide']; brolls = [x['rel'] for x in its if x['role'] == 'broll']; mv = {}   # who104 #3／#8
    for x in its:
        if x['role'] == 'more' and x.get('of') and not is_aud(x['rel']): mv.setdefault(act.get(K(x['of']), x['of']), []).append(x['rel'])
    mores = [(r, h) for h, v in mv.items() for r in more_order(v, seq)]
    for c in closes:
        for nm_ in [c['speaker']] + list(c.get('also') or []):                       # who104：雙人鏡＝同一台指給多位講話者（camera 同一個檔＝共用）
            s_ = next((s for s in sp if s['_src']['speaker'] and (s['_src']['speaker'] == nm_ or s['name'] == nm_) and not s['camera']), None)
            if s_: s_['camera'] = c['rel']
    for b in bks:                                                                     # mix93：備援收音收進它備援的那位講話者（不是新的講話者）
        s_ = next((s for s in sp if s['name'] == b['speaker'] and 'audio_backup' not in s), None)
        if s_: s_['audio_backup'] = dict({'file': afile(b['rel'])}, **({'channel': b['channel']} if b['channel'] is not None else {}))
    for s in sp: s.pop('_src', None)
    wide = wides[0]['rel'] if wides else ''
    cams = [c['rel'] for c in closes]; cams2 = [w['rel'] for w in wides[1:]]        # who104：第二支起的全景＝備用全景（cameras[] role='wide'；自動切換只用第一支）
    mains = [x for x in its if x['role'] == 'main']; intros = [x for x in its if x['role'] == 'intro']
    spec['podcast']['speakers'] = sp
    spec['podcast']['wide'] = {'camera': wide, 'offset_s': 0.0}
    spec['podcast']['cameras'] = [{'file': v, 'offset_s': None} for v in cams] + [{'file': v, 'offset_s': None, 'role': 'wide'} for v in cams2] + [{'file': v, 'offset_s': None, 'role': 'broll'} for v in brolls] + [{'file': v, 'offset_s': None, 'role': 'more', 'of': o} for v, o in mores]
    if cams2: notes.append(_t('np.143') % (len(wides), wide))
    ma = {'file': afile(mains[0]['rel']) if mains else ''}
    mset = []                                                       # ivp0：同一檔（同一條音軌）的兩列都設主混音＝立體聲兩聲道
    if mains and mains[0]['channel'] is not None:
        for x in mains:
            if x['rel'] == mains[0]['rel'] and x.get('stream') == mains[0].get('stream') and x['channel'] is not None and x['channel'] not in [y['channel'] for y in mset] and len(mset) < 2: mset.append(x)
        if len(mset) == 2: ma['channels'] = sorted(x['channel'] for x in mset)
        else: ma['channel'] = mains[0]['channel']
    if mains and mains[0].get('stream') is not None: ma['stream'] = mains[0]['stream']
    if not mains and len(sp) >= 2: ma.update(auto=True, automix={'strength': AMIX if AMIX in common.AM_STRENGTH else '標準'})   # mix90：沒有總混音 → 自動生成
    solo = sp[0]['audio'] if not mains and len(sp) == 1 and not is_aud(sp[0]['audio']['file']) else None    # ivp3：唯一收音是影片的某一軌／某一聲道 → 主混音寫明（退路只認整支檔的第一條）
    if solo and (solo.get('channel') is not None or solo.get('stream') is not None): ma = dict(solo)
    spec['podcast']['main_audio'] = ma
    spec['deliver']['project']['track_order'] = ['wide'] + [s['name'] for s in sp]
    if intros: spec['deliver']['project'].update(intro_file=mp(intros[0]['rel']), intro_enabled=True); notes.append(_t('np.144') + intros[0]['rel'])
    if not wide and not closes: notes.append(_t('np.145'))
    if not sp: notes.append(_t('np.146'))
    nocam = [s['name'] for s in sp if not s['camera']]
    if sp and nocam: notes.append(_t('np.147') + _t('np.182').join(nocam))
    if len(mains) > max(1, len(mset)): notes.append(_t('np.148') % (_t('np.149') if len(mset) == 2 else '', mains[0]['rel']))
    if not mains and len(sp) == 1: notes.append(_t('np.150') % os.path.basename(sp[0]['audio']['file']))
    if not mains and len(sp) >= 2: notes.append(_t('np.151') % ma['automix']['strength'])
    spec['podcast']['audio_joins'] = [{'file': jdone[r], 'parts': [mp(x) for x in joins[r]]} for r in jdone if jdone[r] != mp(r)]     # f6join：素材庫把各段顯示成一支
    chk = {}                                              # f6join：素材庫標「無聲軌」「判斷不了」（掃描的事實，跟著確認過的對應帶進來）
    for i in its:
        if i.get('silent'): chk.setdefault(i['rel'], {}).setdefault('silent', []).append(-1 if i.get('channel') is None else i['channel'])
        if i.get('unsure'): chk.setdefault(i['rel'], {})['unsure'] = i['unsure']
    spec.setdefault('media', {})['audio_check'] = chk
    known = {K(i['rel']) for i in items}
    new = [r for r in scanned if K(r) not in known]
    if new: notes.append(_t('np.152') % (len(new), _t('np.182').join(new[:4])))
    return ([wide] if wide else []) + cams + cams2


def cam_audio_join(spec, proj, notes):
    """ivp2：聲音在相機裡又切檔 → 各段聲音接成一支（common.cam_join），記進專案備註"""
    if common.cam_join(spec, proj, seam_log(notes)): notes.extend(common.cam_join_note(r) for r in spec['podcast'].get('cam_joins') or [])


def mix_preview(req):
    """mix90 試聽（確認視窗用，還沒建專案）：各收音前 10 分鐘的 20 ms 音量粗對齊（不修漂移）→ 挑「輪流講、主導切換最多」的 30 秒 →
    自動混音＋直接相加對照，各轉成 22 kHz 單聲道小檔。req＝{sources:[{path, channel}], strength, out, plain}；回 {ok, at_s, offsets, metrics}。"""
    import numpy as np
    ff = _tools().get('ffmpeg', 'ffmpeg'); srcs = [x for x in req.get('sources') or [] if x.get('path') and os.path.exists(x['path'])]
    if len(srcs) < 2: return {'error': _t('np.153')}
    E = []; RAW = []
    for x in srcs:
        lv = np.array(common.track_levels(x['path'], x.get('channel'), x.get('stream'), ff, 0.0, 600.0)); RAW.append(lv); E.append(np.clip(lv, -70, -10))
    offs = [0.0] + [0.0 if _norm(x['path']) == _norm(srcs[0]['path']) else float(common.am_align(E[0], e)['offset_s']) for x, e in zip(srcs[1:], E[1:])]   # lr90：同一支檔的不同聲道＝同一個時鐘，不對時   # 對第一個來源的偏移（來源時間＝參考時間＋off；不修漂移）
    sh = [int(round(o / common.FRAME_S)) for o in offs]; lo = max(0, -min(sh)); hi = min(len(e) - s_ for e, s_ in zip(E, sh))
    if req.get('dup_only'):                                                         # mix93：哪幾個來源是同一個人（內錄＋接收器）：粗對齊後比音量差是不是常數（common.am_same）；不混音
        if hi - lo < 50 * 5: return {'ok': True, 'dups': [], 'offsets': [round(o, 2) for o in offs]}
        Pa = np.stack([10 ** (RAW[i][lo + sh[i]:hi + sh[i]] / 10) for i in range(len(E))]); same = common.am_same(Pa, Pa > 0, dict(common.AM, frame=int(common.FRAME_S * 48000)))
        return {'ok': True, 'dups': [[i, j, v[1]] for (i, j), v in sorted(same.items()) if v[0] and _norm(srcs[i]['path']) != _norm(srcs[j]['path'])], 'offsets': [round(o, 2) for o in offs]}
    W = int(30 / common.FRAME_S); best, at = -1, lo
    if hi - lo > W:
        A = np.stack([E[i][lo + sh[i]:hi + sh[i]] for i in range(len(E))]); lead = np.argmax(A, 0); live = A.max(0) > -45
        sw = np.r_[0, (np.diff(lead) != 0) & live[1:]].cumsum(); act = np.r_[0, live].cumsum()
        for t in range(0, len(lead) - W, int(5 / common.FRAME_S)):
            sc = (sw[t + W] - sw[t]) * 10 + (act[t + W] - act[t])
            if sc > best: best, at = sc, lo + t
    t0 = at * common.FRAME_S; items = []
    for x, o in zip(srcs, offs):
        st = t0 + o; pre = ['pan=mono|c0=c%d' % int(x['channel'])] if x.get('channel') is not None else ['aformat=channel_layouts=mono']
        if st < 0: pre.append('adelay=delays=%dS:all=1' % int(round(-st * 48000))); st = 0.0
        items.append((os.path.basename(x['path']), {'file': x['path'], 'channel': x.get('channel'), 'stream': x.get('stream'), 'ss': st, 't': 30.0}, pre))
    k = common.AM_STRENGTH.get(req.get('strength') or '標準', 2.0); big = req['out'] + '.full.wav'; bigp = req['plain'] + '.full.wav' if req.get('plain') else None
    rep = common.am_call_render(items, big, k, ff, -24.0, plain=bigp)
    if rep is None: return {'error': common.AM_TX['nosrc']}                     # 拆法 C：沒有自動混音模組（公開版）
    for src_, dst in ((big, req['out']), (bigp, req.get('plain'))):
        if src_: subprocess.run([ff, '-nostdin', '-v', 'error', '-y', '-i', src_, '-ac', '1', '-ar', '22050', '-c:a', 'pcm_s16le', dst], check=True); os.remove(src_)
    return {'ok': True, 'at_s': round(t0, 2), 'offsets': [round(o, 2) for o in offs], 'metrics': rep['metrics'], 'warnings': rep['warnings']}


if '--mix-preview' in sys.argv:
    try: print(json.dumps(mix_preview(json.load(open(arg('--mix-preview'), encoding='utf-8'))), ensure_ascii=False))
    except Exception as e: print(json.dumps({'error': _t('np.154') % e}, ensure_ascii=False))
    sys.exit(0)

def fps_frac(f):
    """ffprobe 讀到的幀率（三位小數）→ 分數；23.976／29.97／59.94 這類＝NTSC 分數（limit_denominator 會給 2997/125）"""
    from fractions import Fraction
    r = round(f)
    return Fraction(r * 1000, 1001) if abs(f - r * 1000 / 1001) < 0.005 and r in (24, 30, 48, 60, 120) else Fraction(f).limit_denominator(1001)


STD_FPS = (24000 / 1001, 24, 25, 30000 / 1001, 30, 48000 / 1001, 48, 50, 60000 / 1001, 60, 100, 120000 / 1001, 120)


def talk_output(spec, media, notes):
    """訪談專案的輸出規格照全景機（沒有全景＝第一台特寫）的寬高與幀率；記在 spec.output_talk（切版面、重開專案時「訪談預設」就是它）。
    讀不到／沒有機位＝保留範本值。其他機位規格不一樣 → notes 記一行。"""
    pc = spec.get('podcast') or {}
    cams = [(pc.get('wide') or {}).get('camera')] + [s.get('camera') for s in pc.get('speakers') or []] + [c.get('file') for c in pc.get('cameras') or [] if c.get('role') not in ('broll', 'unused')]
    cams = list(dict.fromkeys(c for c in cams if c))
    P = {c: probe_file(os.path.join(media, c)) for c in cams}
    src = next((c for c in cams if P[c]['w'] and P[c]['h']), None)
    if not src: return
    near = lambda f: min(STD_FPS, key=lambda x: abs(x - f))
    snap = lambda f: near(f) if abs(near(f) - f) < 0.05 else f                    # 手機的 29.98 這類＝靠到標準幀率
    o = spec.setdefault('output', {}); p = P[src]
    o['width'], o['height'] = p['w'] - p['w'] % 2, p['h'] - p['h'] % 2
    if 10 <= p['fps'] <= 121:
        fq = fps_frac(round(snap(p['fps']), 3)); o['fps_num'], o['fps_den'] = fq.numerator, fq.denominator
    spec['output_talk'] = dict({k: o[k] for k in ('width', 'height', 'fps_num', 'fps_den')}, src=src)
    desc = lambda q: _t('np.183') % (q['w'], q['h'], round(q['fps'], 3))
    odd = [_t('np.155') % (c, desc(P[c])) for c in cams if c != src and P[c]['w'] and ((P[c]['w'], P[c]['h']) != (p['w'], p['h']) or abs(snap(P[c]['fps']) - snap(p['fps'])) > 0.005)]
    if odd:
        n = _t('np.156') % (src, desc(p), _t('np.182').join(odd[:4]) + ('…' if len(odd) > 4 else ''))
        notes.append(n); spec.setdefault('notes', []).append(n)


def sub_project(src, pdir=None, name=None):
    """subui1（字幕／翻譯版面 N1）：一支成片（影片或聲音）→ 訪談格式的專案，不經確認素材對應、不套「像輸出檔」的規則。
    影片＝全景、它自己的聲音＝唯一講話者＋主聲音；輸出規格照影片；sub 區塊記來源、內嵌時間碼、幀率、長度。
    同一支檔再拖一次＝開回同一個專案（pdir 裡 sub.src 相同的那個），不另開。回 {project, name, mode, reused, notes}。"""
    src = os.path.abspath(src).replace('\\', '/')
    if not os.path.isfile(src): return {'error': _t('np.157') % src}
    ext = os.path.splitext(src)[1].lower(); R = common.SCAN_RULES.get('talk', {})
    is_v, is_a = ext in (R.get('video') or []), ext in (R.get('audio') or [])
    if not (is_v or is_a): return {'error': _t('np.158') % ext}
    pdir = os.path.abspath(pdir or common.projects_dir(ZONE))
    if os.path.isdir(pdir):                                                   # 同一支檔＝同一個專案
        for d in sorted(os.listdir(pdir)):
            pj_ = os.path.join(pdir, d, 'project.json')
            try: o_ = json.load(open(pj_, encoding='utf-8')) if os.path.isfile(pj_) else None
            except Exception: o_ = None
            if o_ and _norm(((o_.get('sub') or {}).get('src') or '')) == _norm(src): return {'project': os.path.join(pdir, d).replace('\\', '/'), 'name': o_.get('name', d), 'mode': 'talk', 'reused': True, 'notes': []}
    pf = probe_file(src)
    if not pf['ok'] or pf['dur'] <= 0: return {'error': _t('np.159') % os.path.basename(src)}
    if not pf['channels']: return {'error': _t('np.160') % os.path.basename(src)}
    if is_v and not pf['w']: is_v = False
    stem = os.path.splitext(os.path.basename(src))[0]; name = name or stem
    tpl = json.load(open(os.path.join(HERE, 'project_template_talk.json'), encoding='utf-8'))
    mdir = os.path.dirname(src); rel = os.path.basename(src)
    spec = json.loads(json.dumps(tpl, ensure_ascii=False).replace('{name}', name.replace('"', '')).replace('{date}', dt.date.today().isoformat()).replace('{media_dir}', mdir.replace('"', '')))
    spec.pop('_template', None)
    spec['language'] = common.norm_lang(arg('--lang')) or 'auto'              # B5（2026-12-03）：字幕版面拖進來不用管語言＝聽寫前自動偵測（不跟介面語言）
    spec.setdefault('media', {})['only'] = [rel]; spec['media']['glob'] = '*' + os.path.splitext(rel)[1]
    sp = {'name': common.speaker_default(1), 'audio': {'file': src}, 'camera': '', 'camera_offset_s': 0.0}
    if pf['astreams'] and len(pf['astreams']) > 1: sp['audio']['stream'] = 0
    spec['podcast']['speakers'] = [sp]
    spec['podcast']['wide'] = {'camera': rel if is_v else '', 'offset_s': 0.0}
    spec['podcast']['cameras'] = []
    spec['podcast']['main_audio'] = dict({'file': src, 'offset_s': 0.0}, **({'stream': 0} if 'stream' in sp['audio'] else {}))
    spec['deliver']['project']['track_order'] = ['wide', sp['name']]
    o = spec.setdefault('output', {})
    if is_v: o['width'], o['height'] = int(pf['w']), int(pf['h'])
    if pf['fps']:
        fq = fps_frac(pf['fps'])
        o['fps_num'], o['fps_den'] = fq.numerator, fq.denominator
    if is_v: spec['output_talk'] = {k: o[k] for k in ('width', 'height', 'fps_num', 'fps_den')}      # 同訪談專案：素材規格＝這個專案的「訪談預設」（切去短片再回來照它還原）
    t = common.media_tc(src) if is_v else None
    spec['sub'] = {'src': src, 'kind': 'video' if is_v else 'audio', 'dur': round(pf['dur'], 3), 'w': pf['w'], 'h': pf['h'], 'fps': pf['fps'],
                   'tc': (t or {}).get('tc') or '', 'tc_s': float(common.tc_seconds(t)) if t else 0.0, 'vcodec': pf['vcodec'], 'created': dt.datetime.now().isoformat(timespec='seconds')}
    spec['media_map'] = {'confirmed': True, 'items': [{'rel': rel, 'channel': None, 'role': 'wide' if is_v else 'main', 'speaker': ''}], 'sub': True}
    stem2 = '%s_%s' % (dt.datetime.now().strftime('%Y%m%d'), safe(name)); out = os.path.join(pdir, stem2); k = 2
    while os.path.exists(out): out = os.path.join(pdir, '%s_%d' % (stem2, k)); k += 1
    os.makedirs(out, exist_ok=True)
    common.save_json(os.path.join(out, 'project.json'), spec, ensure_ascii=False, indent=1)
    common.save_json(os.path.join(out, 'logic.json'), {'params': {}, 'modules': {}, 'stages': {}, 'features': {}}, ensure_ascii=False, indent=1)
    return {'project': out.replace('\\', '/'), 'name': name, 'mode': 'talk', 'reused': False, 'notes': [], 'sub': spec['sub']}


if arg('--sub'):
    try: _r = sub_project(arg('--sub'), arg('--dir'), arg('--name'))
    except Exception as e: _r = {'error': _t('np.161') % e}
    if not _r.get('error'): print(_t('np.162') % (_r['project'], _t('np.163') if _r.get('reused') else ''))
    print(json.dumps(_r, ensure_ascii=False)); sys.exit(0)

if '--suggest' in sys.argv:
    mdir = media; mmode = mode; old_ = None
    if arg('--project'):
        pj_ = os.path.join(os.path.abspath(arg('--project')), 'project.json')
        if not os.path.exists(pj_): sys.exit('--suggest --project 找不到 project.json')
        old_ = json.load(open(pj_, encoding='utf-8')); md_ = (old_.get('media') or {}).get('dir') or ''
        if isinstance(md_, dict): md_ = md_.get({'win32': 'windows', 'darwin': 'mac'}.get(sys.platform, 'linux')) or md_.get('windows') or md_.get('mac') or ''
        mdir = md_.replace('\\', '/').rstrip('/')
        if ONLY is None and (old_.get('media') or {}).get('only'): ONLY = set(old_['media']['only'])   # stop91：專案是用拖進來的檔建的＝只認那幾個檔
        if '--mode' not in A: mmode = 'talk' if '訪談' in str(old_.get('mode', '')) else 'reel'
    if not mdir or not os.path.isdir(mdir): print(json.dumps({'error': '找不到素材資料夾：%s' % mdir}, ensure_ascii=False)); sys.exit(0)
    extra_ = []
    if old_ is not None and mmode == 'talk':                    # ivp4：素材資料夾外加進素材庫的檔（media.extra）也要在確認視窗裡，不然一按確認就掉了
        md_x = (old_.get('media') or {}); gone_ = {_norm(e) for e in md_x.get('exclude') or []}; in_ = _norm(mdir) + os.sep
        extra_ = [str(f_).replace('\\', '/') for f_ in md_x.get('extra') or [] if os.path.isfile(f_) and common._media_kind(f_) and _norm(f_) not in gone_ and not _norm(f_).startswith(in_)]
    rows_, notes_, unsup_ = suggest_rows(mdir, mmode, int(arg('--session')) if arg('--session') not in (None, '') else None, extra_)
    for r_ in rows_: r_['sug'] = {'role': r_['role'], 'speaker': r_['speaker'], 'channel': r_['channel'], 'conf': r_['conf'], 'reason': r_['reason'], 'vs': dict(r_['vs']) if r_.get('vs') else None}
    native_ = ('talk' if '訪談' in str(old_.get('mode', '')) else 'reel') if old_ is not None else None
    if old_ is not None and native_ == mmode: overlay_current(rows_, old_, mdir, mmode, os.path.abspath(arg('--project')), unsup_)   # mm91：專案原本是另一種類型（短片專案要用訪談建議）＝純建議，不蓋現況
    if old_ is not None and native_ == mmode == 'talk': after_hint(rows_, old_)
    asis_ = bool(old_ is not None and native_ == mmode and map_asis(old_, rows_, unsup_))
    hint_ = detect_kind(rows_, mmode)
    if not rows_ and not unsup_: notes_.append(_t('np.164') % (_t('np.165') if mmode != 'talk' else _t('np.166'), common.SCAN_RULES.get('max_depth', 3)))
    mix_ = mix_hint(rows_) if mmode == 'talk' else {'auto': False}
    if old_ is not None and native_ == mmode and mix_.get('auto'): mix_['strength'] = ((old_.get('podcast') or {}).get('main_audio') or {}).get('automix', {}).get('strength') or '標準'
    print(json.dumps({'ok': True, 'media': mdir, 'mode': mmode, 'rows': rows_, 'notes': notes_, 'mix': mix_, 'strengths': list(common.AM_STRENGTH), 'project': (os.path.abspath(arg('--project')).replace('\\', '/') if old_ is not None else ''), 'low_conf': LOW_CONF, 'excl_conf': EXCL_CONF, 'unsupported': unsup_, 'asis': asis_, 'only': sorted(ONLY) if ONLY is not None else None, 'hint': hint_, 'sessions': LAST_SESS['list'] if mmode == 'talk' else [], 'session': LAST_SESS['chosen']}, ensure_ascii=False)); sys.exit(0)

RESCAN = '--rescan' in sys.argv
if RESCAN:
    proj = os.path.abspath(arg('--project') or ''); pj = os.path.join(proj, 'project.json')
    if not os.path.exists(pj): sys.exit('--rescan 需要 --project <既有專案>')
    if common.family_locked(proj):                                # 子專案：素材對應跟母專案；重新掃描＝重抄母專案的，不自己猜
        if arg('--assign'): print(json.dumps({'error': common.family_locked(proj)}, ensure_ascii=False)); sys.exit(0)
        common.family_sync(proj); print(common.family_locked(proj))
        print(json.dumps({'project': proj.replace('\\', '/'), 'rescan': True, 'skipped': True, 'speakers': [s.get('name') for s in (common.load_json(pj).get('podcast') or {}).get('speakers') or []], 'cameras': [], 'notes': [common.family_locked(proj)]}, ensure_ascii=False)); sys.exit(0)
    import shutil; shutil.copyfile(pj, pj[:-5] + '.before_rescan.json')
    old = common.load_json(pj); media = (old.get('media') or {}).get('dir') or media
    SEAM0 = common.seam_state(old)                             # 重掃前各接縫的空檔：變了要提示重跑影音對齊
    PREV = common.more_state(old)                              # ivp4：重掃前的續錄狀態（比對有沒有多接段落）
    common.cam_unjoin(old)                                     # ivp2：接好的相機聲音先改回影片，比對舊指定才認得（最後會重接）
    if ONLY is None and (old.get('media') or {}).get('only'): ONLY = set(old['media']['only'])
    if isinstance(media, dict): media = media.get({'win32': 'windows', 'darwin': 'mac'}.get(sys.platform, 'linux')) or media.get('windows') or media.get('mac') or ''   # 先取本機平台的路徑（Mac 不可拿到 Windows 路徑）
    if '--mode' not in A: mode = 'talk' if '訪談' in str(old.get('mode', '')) else 'reel'      # 照舊專案的剪輯目標（REEL 專案重掃不可寫進訪談設定）
    CROSS = mode != ('talk' if '訪談' in str(old.get('mode', '')) else 'reel')    # mm91：這次是用另一種類型重掃（短片專案切訪談等）
    media = media.replace('\\', '/').rstrip('/')
    if not media:                                               # 沒有素材資料夾（素材是一個個「開啟單一檔案」加進來的）：沒東西可掃，機位／收音維持使用者拖到軌道上的指定，不清空
        res = {'project': proj.replace('\\', '/'), 'rescan': True, 'skipped': True, 'speakers': [s.get('name') for s in (old.get('podcast') or {}).get('speakers') or []], 'cameras': [], 'notes': [_t('np.167')]}
        print('沒有素材資料夾，不重新掃描：%s' % proj); print(json.dumps(res, ensure_ascii=False)); sys.exit(0)
AMIX = '標準'                                                   # mix90：確認視窗選的自動混音強度
amap = None                                                    # imp90：使用者確認過的對應（--assign 檔，或重新掃描時專案裡的 media_map）；有＝不再自動猜
if arg('--assign'):
    _aj = json.load(open(arg('--assign'), encoding='utf-8')); amap = clean_items(_aj.get('items') if isinstance(_aj, dict) else _aj)
    AMIX = ((_aj.get('mix') or {}).get('strength') if isinstance(_aj, dict) else None) or '標準'
    if ONLY is None and isinstance(_aj, dict) and isinstance(_aj.get('only'), list): ONLY = {str(x).replace('\\', '/') for x in _aj['only'] if x}   # stop91：確認視窗當時只列拖進來的檔
elif RESCAN and (old.get('media_map') or {}).get('confirmed'):
    if mode == 'talk': common.sync_cam_map(old, {})              # 之前的版本換過機位沒寫回對應表：照專案現況補上再掃，不然重新掃描會換回去
    amap = clean_items(old['media_map'].get('items'))
AUTO = False; PENDING = []; SESS_NOTES = []                                      # flow92：不經確認視窗的入口（命令列 --media、重新掃描沒有 media_map、自動測試）＝跑 suggest_rows 照建議直接 assign，只剩一套判斷引擎
if amap is None and media and os.path.isdir(media):
    _rows, _sn, _un = suggest_rows(media, mode); SESS_NOTES = [n for n in _sn if n.startswith(_t('np.066').split('%')[0])]
    amap = clean_items([{'rel': r['rel'], 'channel': r.get('channel'), 'stream': r.get('stream'), 'role': r['role'], 'speaker': r.get('speaker'), 'vs': r.get('vs'), 'of': r.get('of'), 'silent': r.get('silent'), 'unsure': r.get('unsure')} for r in _rows]); AUTO = True
    if mode == 'talk': AMIX = mix_hint(_rows).get('strength') or '標準'
    PENDING = [{'rel': r['rel'], 'channel': r.get('channel'), 'stream': r.get('stream'), 'role': r['role'], 'conf': round(r['conf'], 2), 'reason': r.get('reason', '')} for r in _rows if is_low(r)]
if RESCAN and AUTO and mode == 'talk' and amap is not None:      # ivp4：沒經確認視窗的專案重掃＝已經接上的段落照舊接著（含資料夾外的檔）
    for k_, ps_ in common.more_state(old)['chains'].items():
        kind_ = k_[0]; opc_ = old.get('podcast') or {}
        raw_ = ([j['parts'] for j in opc_.get('audio_joins') or []] if kind_ == 'a' else [[common.append_full(old, h)] + [common.append_full(old, c['file']) for c in l] for h, l in common.cam_more(opc_).items()])
        full_ = next((p for p in raw_ if p and common._anorm(p[0]) == k_[2:]), None)
        if not full_ or not all(os.path.isfile(p) for p in full_): continue
        head_ = common.append_rel(old, full_[0])
        for n_, p_ in enumerate(full_[1:], 1):
            rel_ = common.append_rel(old, p_); amap = [i for i in amap if common.rel_key(i['rel']) != common.rel_key(rel_)] + [{'rel': rel_, 'channel': None, 'role': 'more', 'speaker': '', 'of': head_, 'seq': n_}]
ASSIGNED = amap is not None and not AUTO                       # 使用者（確認視窗）給的對應；AUTO 時重新掃描仍沿用舊專案已改過的講話者名稱與機位指定
base = os.path.basename(media) if media else '空白專案'
name = arg('--name') or base
tpl = json.load(open(os.path.join(HERE, 'project_template_%s.json' % mode), encoding='utf-8'))
today = dt.date.today().isoformat()
txt = json.dumps(tpl, ensure_ascii=False).replace('{name}', name.replace('"', '')).replace('{date}', today).replace('{media_dir}', media)
spec = json.loads(txt); spec.pop('_template', None)
if not RESCAN:                                                  # asrlang：新專案語言＝--lang，沒給跟介面語言（重新掃描不動專案語言）
    _lg = common.norm_lang(arg('--lang')); spec['language'] = _lg if _lg else common.ui_default_lang()
if ONLY is not None and not RESCAN: spec.setdefault('media', {})['only'] = sorted(ONLY)      # stop91：拖「檔案」建的專案——掃描範圍只限這幾個檔（之後重新掃描、素材庫都不看資料夾裡的其他檔）
imgs = [] if mode == 'reel' else None
vids, auds = scan(media, imgs)
notes = list(SESS_NOTES)      # ses93 L15：不經視窗的入口＝選最完整那場，notes 記一筆（也寫進 project.json notes）
if not RESCAN:                                                  # 專案資料夾先決定（f6join：續錄檔串接要放進 <專案>/audio）
    pdir = arg('--dir') or common.projects_dir(ZONE)
    stem = '%s_%s' % (dt.datetime.now().strftime('%Y%m%d'), safe(name)); out = os.path.join(pdir, stem); k = 2
    while os.path.exists(out): out = os.path.join(pdir, '%s_%d' % (stem, k)); k += 1
if mode == 'talk' and amap is not None:
    have_ = {common.rel_key(x) for x in vids + auds}; gone_ = [i['rel'] for i in amap if i['role'] != 'unused' and common.rel_key(i['rel']) not in have_ and not os.path.exists(os.path.join(media, i['rel']))]
    vids = build_talk_assign(spec, media, amap, notes, vids + auds, os.path.join(proj if RESCAN else out, 'audio'))
elif mode == 'talk':                                           # 沒有素材資料夾（空白專案）：沒東西可判斷，給空的機位／收音（有素材資料夾一律走上面的 suggest_rows）
    spec['podcast']['speakers'] = []; spec['podcast']['wide'] = {'camera': '', 'offset_s': 0.0}; spec['podcast']['cameras'] = []; spec['podcast']['main_audio'] = {'file': ''}
    spec['deliver']['project']['track_order'] = ['wide']
else:
    # REEL 素材常是雜亂的：子資料夾、.MOV／.mp4 混用、大小寫不一、照片、直橫方混合（2026-11-03）
    if amap is not None:                                       # 使用者標「不使用」的不收；確認之後新增的檔案照預設（短片素材本來就是一袋）
        _ex = {common.rel_key(i['rel']) for i in amap if i['role'] == 'unused'}; vids = [v for v in vids if common.rel_key(v) not in _ex]; imgs = [v for v in imgs if common.rel_key(v) not in _ex]
    vids.sort(key=lambda v: v.lower()); imgs.sort(key=lambda v: v.lower())
    if media and not vids and not imgs: notes.append(_t('np.170'))
    elif media and not vids: notes.append(_t('np.171'))
    exts = {}
    for v in vids: e = os.path.splitext(v)[1].lower(); exts[e] = exts.get(e, 0) + 1
    top = max(exts, key=exts.get) if exts else '.mp4'
    spec['media']['glob'] = '*' + top                              # glob 只描述最多的副檔名（舊步驟用；gen_windows 不分大小寫）
    spec['media']['files'] = vids                                  # 全部影片（含子資料夾、各種副檔名；相對 media.dir）
    spec['media']['images'] = imgs
    sub = [v for v in vids if '/' in v]; other = [v for v in vids if os.path.splitext(v)[1].lower() != top]
    if sub or other: notes.append(_t('np.172') % len(set(sub + other)))
    cnt = {'v': 0, 'h': 0, 'sq': 0}; short = []; bad = []
    win = float((spec.get('selection') or {}).get('window_s') or 3.0)
    for v in vids[:400]:                                           # 只 probe 前 400 支（素材再多就不逐支看）
        d_, w_, h_ = vinfo(os.path.join(media, v))
        if not w_ or not d_: bad.append(v); continue
        cnt['v' if h_ > w_ * 1.05 else 'h' if w_ > h_ * 1.05 else 'sq'] += 1
        if d_ < win: short.append(_t('np.173') % (v, d_))
    if vids: notes.append(_t('np.174') % (cnt['v'], cnt['h'], cnt['sq'], (_t('np.175') % len(imgs)) if imgs else ''))
    if short: notes.append(_t('np.176') % (win, _t('np.182').join(short[:4])))
    if bad: notes.append(_t('np.177') % _t('np.182').join(bad[:4]))
if RESCAN and mode == 'reel':                                   # REEL：只更新素材清單（glob／files／images）
    if vids or imgs:
        for k in ('glob', 'files', 'images'): old.setdefault('media', {})[k] = spec['media'][k]
    if arg('--assign'): old['media_map'] = mm_doc(amap, media, mode); old.pop('import_pending', None)
    if amap is not None: reel_voice_sync(proj, media, amap, auds)
    if CROSS: fill_missing(old, spec)
    if AUTO: pend_write(old, PENDING)
    common.save_json(pj, old, ensure_ascii=False, indent=1)
    res = {'project': proj.replace('\\', '/'), 'rescan': True, 'speakers': [], 'cameras': vids, 'notes': notes, 'pending': len(PENDING)}
    print(_t('np.178') % (proj, len(vids), (_t('np.107') + _t('np.107').join(notes)) if notes else ''))
    print(json.dumps(res, ensure_ascii=False)); sys.exit(0)
if RESCAN:                                                      # 只搬掃描結果到舊專案，其他設定原樣
    opc = old.get('podcast') or {}                                 # 同一支攝影機的對時偏移保留，不用重跑影音對齊
    _spk_sig = lambda L: sorted((str(x.get('name') or ''), str((x.get('audio') or {}).get('file') or '').replace('\\', '/').lower(), str((x.get('audio') or {}).get('channel')), str((x.get('audio') or {}).get('stream'))) for x in L or [] if (x.get('audio') or {}).get('file'))
    _osig = _spk_sig(opc.get('speakers'))                          # dual：套用前的講話者（名稱＋收音），套用後比對要不要重新分字
    if not CROSS and not (opc.get('wide') or {}).get('camera') and not any(s.get('camera') for s in opc.get('speakers') or []) and not old.get('output_talk') and old.get('output') == json.loads(txt).get('output'):
        talk_output(spec, media, notes)                            # 空白專案第一次指定機位＝等同建專案：輸出規格照全景機（指定過機位或改過規格的不動）
        if spec.get('output_talk'): old['output'], old['output_talk'] = spec['output'], spec['output_talk']
    old_off = {s.get('camera'): s.get('camera_offset_s', 0.0) for s in opc.get('speakers') or [] if s.get('camera')}
    if (opc.get('wide') or {}).get('camera'): old_off[opc['wide']['camera']] = opc['wide'].get('offset_s', 0.0)
    old_dr = {c.get('file'): c['drift_ppm'] for c in opc.get('cameras') or [] if isinstance(c, dict) and c.get('drift_ppm')}     # 時鐘漂移率（2026-11-11）同一台一起保留
    old_dr.update({s.get('camera'): s['camera_drift_ppm'] for s in opc.get('speakers') or [] if s.get('camera') and s.get('camera_drift_ppm')})
    if (opc.get('wide') or {}).get('camera') and opc['wide'].get('drift_ppm'): old_dr[opc['wide']['camera']] = opc['wide']['drift_ppm']
    _osp = {}
    for s in opc.get('speakers') or []: _osp.setdefault((s.get('audio') or {}).get('file'), []).append(s)
    class _OldSp:                                                    # lr90：同一個檔可能有兩位講話者（左右聲道）→ 先認（檔, 聲道），沒有就只在該檔只有一位時退回檔名
        def get(self, a):
            f, ch = a['file'], a.get('channel'); l = _osp.get(f) or []
            return next((x for x in l if (x.get('audio') or {}).get('channel') == ch), None) or (l[0] if len(l) == 1 else None)
    old_sp = _OldSp()
    for s_ in spec['podcast']['speakers']:                         # 同一條分軌：沿用改過的講話者名稱與指定的機位（逐字稿 transcript_<名>.json、track_order 都靠名字）
        o_ = old_sp.get(s_['audio'])
        if o_ and not ASSIGNED and o_.get('name') and not any(x is not s_ and x['name'] == o_['name'] for x in spec['podcast']['speakers']): s_['name'] = o_['name']
        if o_ and not ASSIGNED and o_.get('camera') in vids: s_['camera'] = o_['camera']
        if s_.get('camera') in old_off: s_['camera_offset_s'] = old_off[s_['camera']]
        if old_dr.get(s_.get('camera')): s_['camera_drift_ppm'] = old_dr[s_['camera']]
        o_ = next((x for x in opc.get('speakers') or [] if x.get('name') == s_['name']), None) or (o_ if o_ and not any(x['name'] == o_.get('name') for x in spec['podcast']['speakers']) else None) or {}      # 每人的調音、校正跟名字走，改了名字的照聲音認（以前改一項按確定，大家的都不見）
        s_.update({k_: v_ for k_, v_ in o_.items() if k_ not in s_ and k_ != 'audio_backup' and (k_ not in ('camera_drift_ppm', 'sync_src') or s_.get('camera') == o_.get('camera'))})
    ow = (opc.get('wide') or {}).get('camera') or ''
    if not ASSIGNED and opc.get('cam_manual') and ow in vids and spec['podcast']['wide'].get('camera') != ow:   # who104：使用者在「人物對應」指定過的全景，重新掃描不重猜
        gw = spec['podcast']['wide'].get('camera') or ''
        for s_ in spec['podcast']['speakers']:
            if s_.get('camera') == ow: s_['camera'] = ''
        spec['podcast']['cameras'] = [c for c in spec['podcast'].get('cameras') or [] if c.get('file') not in (ow, gw)] + ([{'file': gw, 'offset_s': None}] if gw and not any(s_.get('camera') == gw for s_ in spec['podcast']['speakers']) else [])
        spec['podcast']['wide'] = {'camera': ow, 'offset_s': 0.0}; notes.append(_t('np.179') + ow)
    if not ASSIGNED and opc.get('cam_manual'):                    # who104：備用全景／不使用的標記沿用
        _rl = {c.get('file'): c['role'] for c in opc.get('cameras') or [] if isinstance(c, dict) and c.get('role') and (c['role'] != 'more' or c.get('of')) and c.get('file') in vids and c.get('file') != spec['podcast']['wide'].get('camera')}
        if _rl:
            for s_ in spec['podcast']['speakers']:
                if s_.get('camera') in _rl: s_['camera'] = ''
            spec['podcast']['cameras'] = [c for c in spec['podcast'].get('cameras') or [] if c.get('file') not in _rl] + [dict({'file': f, 'offset_s': None, 'role': r}, **({'of': next(c['of'] for c in opc['cameras'] if c.get('file') == f)} if r == 'more' else {})) for f, r in _rl.items()]
    spec['deliver']['project']['track_order'] = ['wide'] + [s['name'] for s in spec['podcast']['speakers']]
    if spec['podcast']['wide'].get('camera') in old_off: spec['podcast']['wide']['offset_s'] = old_off[spec['podcast']['wide']['camera']]
    if old_dr.get(spec['podcast']['wide'].get('camera')): spec['podcast']['wide']['drift_ppm'] = old_dr[spec['podcast']['wide']['camera']]
    old_cams = {(c.get('file') if isinstance(c, dict) else c): (c.get('offset_s') if isinstance(c, dict) else None) for c in opc.get('cameras') or []}
    spec['podcast']['cameras'] = [dict({'file': c['file'], 'offset_s': old_off.get(c['file'], old_cams.get(c['file']))}, **({'drift_ppm': old_dr[c['file']]} if old_dr.get(c['file']) else {}), **({k_: c[k_] for k_ in ('role', 'of') if c.get(k_)})) for c in spec['podcast'].get('cameras') or []]   # 同一台沿用偏移（ivp2：續錄段的 of 要帶著，以前重掃就斷鏈）（與漂移率）
    _jm = {_norm(j['file']): _norm(j['parts'][0]) for j in (opc.get('audio_joins') or []) + (spec['podcast'].get('audio_joins') or []) if j.get('file') and j.get('parts')}
    _head = lambda f: _jm.get(_norm(f), _norm(f))
    oma, nma = opc.get('main_audio') or {}, spec['podcast'].get('main_audio') or {}      # 主混音：同一個檔沿用 offset_s 等對時欄位；換檔就清掉並提醒重跑影音對齊（2026-11-10 稽核）
    if oma.get('file') and nma.get('file') and os.path.normcase(os.path.normpath(oma['file'])) == os.path.normcase(os.path.normpath(nma['file'])):
        spec['podcast']['main_audio'] = dict(oma)
    elif oma.get('file') and nma.get('file') and _head(oma['file']) == _head(nma['file']):      # ivp4：同一條錄音只是接長了（尾端），開頭的對時照舊
        nma.update({k_: oma[k_] for k_ in ('offset_s', 'drift_ppm') if k_ in oma})
    elif oma.get('offset_s'): notes.append(_t('np.180') % oma['offset_s'])
    if oma.get('auto') and nma.get('auto'):                         # mix90：都是自動混音 → 沿用強度（--assign 有給就用新的）與主時鐘；同一條收音沿用偏移／漂移
        if not arg('--assign') and oma.get('automix'): nma['automix'] = dict(oma['automix'])
        if oma.get('clock'): nma['clock'] = oma['clock']
        for s_ in spec['podcast']['speakers']:
            o_ = old_sp.get(s_['audio'])
            if o_ and (o_.get('audio') or {}).get('channel') == s_['audio'].get('channel'):
                for k_ in ('offset_s', 'drift_ppm'):
                    if k_ in (o_.get('audio') or {}): s_['audio'][k_] = o_['audio'][k_]
    _snd = lambda a: (_head(a['file']), a.get('stream') or 0, tuple(a.get('channels') or ([] if a.get('channel') is None else [a['channel']]))) if (a or {}).get('file') and not a.get('auto') else None
    if ASSIGNED and _snd(oma) and _snd(oma) == _snd(spec['podcast'].get('main_audio')):      # 主混音沒換：同一條收音的對時結果照舊（以前按一次確定就不見，跟主混音不同時鐘的收音會錯位）
        _oa = {k_: s_['audio'] for s_ in reversed(opc.get('speakers') or []) if _snd(s_.get('audio')) for k_ in (_snd(s_['audio']), (s_.get('name'), _snd(s_['audio'])))}      # 先認名字＋聲音，沒有才只認聲音
        for s_ in spec['podcast']['speakers']: s_['audio'].update({k_: v_ for k_, v_ in (_oa.get((s_['name'], _snd(s_['audio']))) or _oa.get(_snd(s_['audio'])) or {}).items() if k_ in ('offset_s', 'drift_ppm')})
    _dp, _op = spec['deliver']['project'], (old.get('deliver') or {}).get('project') or {}
    if _dp.get('intro_file') and _op.get('intro_enabled') is False and _norm(_dp['intro_file']) == _norm(_op.get('intro_file') or ''): _dp['intro_enabled'] = False      # 同一支片頭、使用者關掉的照舊關著
    for k in ('speakers', 'wide', 'main_audio', 'cameras', 'audio_joins'): old.setdefault('podcast', {})[k] = spec['podcast'].get(k)
    cam_audio_join(old, proj, notes)
    old.setdefault('deliver', {}).setdefault('project', {})['track_order'] = spec['deliver']['project']['track_order']
    for k in ('intro_file', 'intro_enabled'):
        if k in spec['deliver']['project']: old['deliver']['project'][k] = spec['deliver']['project'][k]
    if vids: old.setdefault('media', {})['glob'] = spec['media'].get('glob', old.get('media', {}).get('glob'))
    if 'audio_check' in spec.get('media', {}): old.setdefault('media', {})['audio_check'] = spec['media']['audio_check']      # f6join
    if arg('--assign'): old['media_map'] = mm_doc(amap, media, mode); old.pop('import_pending', None)
    elif ASSIGNED:                                                 # 記下這次哪幾支不在：放回來時才知道該接回去，不拿缺檔的現況去改對應表
        old['media_map'].pop('gone', None)
        if mode == 'talk' and gone_: old['media_map']['gone'] = gone_
    if CROSS: fill_missing(old, spec)
    if AUTO: pend_write(old, PENDING)
    mark_ = common.mark_appended(proj, PREV, old) if mode == 'talk' else None      # ivp4：多接了段落 → 從影音對齊重跑、逐字稿只補新增段
    if mode == 'talk': common.seam_note(old, SEAM_SAY, None if mark_ else SEAM0, proj)      # 接了新段＝本來就會從影音對齊重跑
    common.save_json(pj, old, ensure_ascii=False, indent=1)
    _td, _nsp = os.path.join(proj, 'talk'), [x for x in spec['podcast']['speakers'] if (x.get('audio') or {}).get('file')]
    _reas = None
    if _nsp and not mark_ and os.path.exists(os.path.join(_td, 'transcript_mix.json')) and os.path.exists(os.path.join(_td, 'opening_mix.json')) and \
            (_spk_sig(_nsp) != _osig or any(not os.path.exists(os.path.join(_td, 'transcript_%s.json' % x['name'])) for x in _nsp)):
        # dual（2026-12-07）：講話者名稱／收音變了（或有講話者還沒有自己的逐字稿）→ 逐字稿只重新分字（不重跑辨識；改過的字由 talk_transcribe_mix 保留），
        # 不然畫面上還是舊名字的標籤，點兩下改名會失敗。只在已經有逐字稿（含開頭段）時做，才不會變成跑辨識模型。
        r_ = subprocess.run([sys.executable, '-I', os.path.join(HERE, 'talk_transcribe_mix.py'), '--project', proj, '--reassign'], capture_output=True, text=True, encoding='utf-8', errors='replace')
        _reas = r_.returncode == 0
        if r_.returncode: notes.append(_t('ex.175') + (r_.stderr or r_.stdout or '')[-300:])
        else: notes.append(_t('ex.231'))
    res = {'project': proj.replace('\\', '/'), 'rescan': True, 'reassigned': _reas, 'appended': mark_, 'speakers': [x['name'] for x in spec['podcast']['speakers']], 'cameras': vids, 'notes': notes, 'pending': len(PENDING)}
    print(_t('np.181') % (proj, len(vids), spec['podcast']['wide'].get('camera') or '—', _t('np.182').join(res['speakers']) or '—', os.path.basename(spec['podcast']['main_audio'].get('file') or '—'), (_t('np.107') + _t('np.107').join(notes)) if notes else ''))
    print(json.dumps(res, ensure_ascii=False)); sys.exit(0)
os.makedirs(out, exist_ok=True)
if mode == 'talk': talk_output(spec, media, notes)
if mode == 'reel' and arg('--assign') and (json.load(open(arg('--assign'), encoding='utf-8')) or {}).get('orient') == 'h':   # H1：確認視窗選了橫式（output_reel＝這個專案的影片剪輯預設，切版面不改回直式）
    spec.setdefault('output', {}).update(width=1920, height=1080); spec['output_reel'] = {'width': 1920, 'height': 1080}
if mode == 'reel' and amap is not None: reel_voice_sync(out, media, amap, auds)
if mode == 'talk' and amap is not None: cam_audio_join(spec, out, notes); common.seam_note(spec, SEAM_SAY)
if AUTO: pend_write(spec, PENDING)
if amap is not None and not AUTO: spec['media_map'] = mm_doc(amap, media, mode)
common.save_json(os.path.join(out, 'project.json'), spec, ensure_ascii=False, indent=1)
common.save_json(os.path.join(out, 'logic.json'), {'params': {}, 'modules': {}, 'stages': {}, 'features': {}}, ensure_ascii=False, indent=1)
res = {'project': out.replace('\\', '/'), 'name': name, 'mode': mode, 'speakers': [s['name'] for s in spec.get('podcast', {}).get('speakers', [])], 'cameras': vids, 'audio': auds, 'images': imgs or [], 'notes': notes, 'pending': len(PENDING)}
print('新專案：%s（%s）影片 %d、音檔 %d%s%s' % (out, '訪談' if mode == 'talk' else 'Reels', len(vids), len(auds), ('、照片 %d' % len(imgs)) if imgs else '', ('；' + '；'.join(notes)) if notes else ''))
print(json.dumps(res, ensure_ascii=False))
