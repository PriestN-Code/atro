"""交棒檢查（2026-11-13，版本規劃 0.8「交棒前自動檢查」提早做）：對輸出好的 FCPXML／Premiere XML 實際解析，有問題用白話說明怎麼解決。
python -I -X utf8 core/handoff_check.py --project <專案資料夾> [--files a.fcpxml b.xml …] [--open-fcp]
  沒給 --files＝檢查 <專案>/exports/ 裡所有 .fcpxml 與 .xml。--json：只印一行 JSON（給程式讀）。
  --open-fcp（export_handoff 結尾才帶）：Final Cut 版檢查通過、本機有 Final Cut Pro → `open -a <FCP> <檔>.fcpxml` 送進去；
             多機位版通過就送多機位版，否則送疊軌版。只送一份（避免 FCP 連跳兩個匯入視窗）。沒有 FCP 只印檔案位置。
             FCP 沒開時不直接丟檔（2026-12-04 同事回報：交棒後 FCP 一打開就閃退、重開就好）：先 `open -a <FCP>` 開 App，
             等主視窗出現並穩定幾秒再送檔（open_in_fcp／wait_fcp）；FCP 開了又自己結束＝不送，結果記 ek＝openQuit。
→ 寫 <專案>/run_logs/handoff_check.json（輸出視窗讀），stdout 印白話結果，最後一行是一句總結（run_pipeline 失敗時把最後一行當原因）。
結束碼：0＝可以交棒（含「多機位版不行但疊軌版可以」）；1＝有要先處理的問題。
檢查項目：
  共用：檔案能 parse（有 xmllint 就加跑 xmllint --noout）；每個素材路徑 file:// 解碼後存在、可讀（中文／空白／% 編碼；/Volumes/<碟> 沒掛上給明確訊息；URL 沒編碼、編碼兩次各有訊息）。
  FCPXML：asset start／duration 在檔案實際範圍內——沒有 QuickTime tmcd 軌時 start 必須是 0（0.5.64 修的 Sony XAVC 相機 TC → FCP「no shared media range」防回歸）；
          WAV 帶 BWF 時間戳（bext time_reference）時 start 必須＝它（2026-12-10 fcpmc：寫 0 → FCP 照時間戳擺、聲音跟畫面錯開）；
          所有 asset-clip（含多機位角度裡的）start＋duration 在 asset 範圍內；mc-clip 在多機位片段範圍內、角度存在；
          format 尺寸／幀率與素材一致；音訊聲道數、取樣率與素材一致；ref 都指得到。
  Premiere XML：pathurl 存在、檔案長度與 clipitem in／out 不超出素材、序列長度合理；幀率（timebase／ntsc）和素材不同只提醒（in／out 用序列幀、時間一致）。"""
import json, os, re, shutil, subprocess, sys, time
from fractions import Fraction
from urllib.parse import unquote, urlparse
import xml.etree.ElementTree as ET
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common

FCP_HELP = '在 Final Cut Pro 裡素材顯示紅色「遺失檔案」：選取片段 → 檔案 > 重新連結檔案… → 全部尋找… → 指到放原始 MP4／WAV 的資料夾（不能指到 proxy 資料夾裡的代理檔）。'
_PROBE = {}


def ffprobe():
    try: return common.load_tools().get('ffprobe', 'ffprobe') or 'ffprobe'
    except Exception: return 'ffprobe'


def probe(p):
    """素材實際規格：{dur, w, h, fps(Fraction)|None, ch, sr, tmcd, tc}；讀不到回 None。"""
    if p in _PROBE: return _PROBE[p]
    try:
        r = subprocess.run([ffprobe(), '-v', 'error', '-show_entries', 'format=duration:format_tags=timecode:stream=codec_type,codec_tag_string,width,height,r_frame_rate,channels,sample_rate:stream_tags=timecode',
                            '-of', 'json', p], capture_output=True, encoding='utf-8', errors='replace', timeout=60)
        j = json.loads(r.stdout or '{}')
    except Exception: j = {}
    if not j.get('format'): _PROBE[p] = None; return None
    st = j.get('streams') or []
    v = next((s for s in st if s.get('codec_type') == 'video' and s.get('width')), None)
    a = next((s for s in st if s.get('codec_type') == 'audio'), None)
    fps = None
    if v and '/' in str(v.get('r_frame_rate', '')):
        n, d = [int(x) for x in v['r_frame_rate'].split('/')]
        if n and d: fps = Fraction(n, d)
    tc = ((j['format'].get('tags') or {}).get('timecode') or next(((s.get('tags') or {}).get('timecode') for s in st if (s.get('tags') or {}).get('timecode')), None))
    out = {'dur': float(j['format'].get('duration') or 0), 'w': int(v['width']) if v else 0, 'h': int(v['height']) if v else 0, 'fps': fps,
           'ch': int(a.get('channels') or 0) if a else 0, 'sr': int(a.get('sample_rate') or 0) if a else 0,
           'tmcd': any(s.get('codec_tag_string') == 'tmcd' for s in st), 'tc': tc, 'bwf': common.bwf_start(p)}      # bwf：WAV 的 BWF 起點（FCP 照它當素材起點）
    _PROBE[p] = out; return out


def tsec(s):
    """FCPXML 時間 "N/Ds"／"Ns" → Fraction 秒。"""
    s = str(s or '0s').strip()
    if s.endswith('s'): s = s[:-1]
    return Fraction(s) if s else Fraction(0)


def tc_frames(tc, fps):
    return common.tc_parse(tc, round(fps))                           # 丟幀（';'）照 SMPTE 扣幀，和輸出器同一個算法


# ---------- 路徑 ----------
URL_OK = re.compile(r"^[A-Za-z0-9\-._~/%:!$&'()*+,;=@]*$")


def url_path(u):
    """file:// URL → (本機路徑, 問題代碼|None)。問題代碼：not_file、raw（沒編碼）。"""
    u = (u or '').strip()
    pr = urlparse(u)
    if pr.scheme != 'file': return u, 'not_file'
    p = unquote(pr.path)
    if os.name == 'nt' and re.match(r'^/[A-Za-z]:', p): p = p[1:]
    return p, (None if URL_OK.match(u[len('file://'):]) else 'raw')


def path_issue(p, raw_flag):
    """路徑存在、可讀；回 (code, msg, fix, 訊息參數) 或 None。"""
    name = os.path.basename(p) or p
    if raw_flag == 'not_file':
        return ('bad_url', '素材位置不是檔案路徑：%s' % p, '這份剪輯專案檔寫錯了，請用這版 ' + common.app_name() + ' 重新輸出。', {'p': p})
    if os.path.isfile(p):
        if not os.access(p, os.R_OK):
            return ('no_read', '讀不到「%s」（沒有讀取權限）' % name, '在 Finder 對這個檔案按右鍵 > 取得資訊，確認「共享與權限」你可以讀寫；素材在外接碟或 NAS 時，系統設定 > 隱私權與安全性 > 檔案與資料夾 > 打開 ' + common.app_name() + ' 和 Final Cut Pro。', {'name': name})
        if sys.platform != 'darwin': pass
        elif cloud_only(p):
            return ('cloud_only', '「%s」只存在 iCloud，還沒下載到這台電腦' % name, '在 Finder 對這個檔案按右鍵 > 立即下載（或把素材資料夾設成「保留下載」），下載完再按「重新輸出」。', {'name': name})
        elif name_form_issue(p):
            part = name_form_issue(p)
            return ('name_form', '「%s」的路徑和磁碟上的寫法不同（%s：Unicode 組合方式或大小寫不一樣）——外接碟／NAS 上 Final Cut 會顯示素材離線' % (name, name_form_issue(p)),
                    '請用這版 ' + common.app_name() + ' 重新輸出（新版會自動改成磁碟上的寫法）；還是一樣就回報。', {'name': name, 'part': part})
        if raw_flag == 'raw':
            return ('raw_url', '「%s」的路徑沒有轉成網址格式（中文或空白直接寫進去）' % name, 'Final Cut／Premiere 會找不到檔案。請用這版 ' + common.app_name() + ' 重新輸出（新版會自動轉換）；還是一樣就回報。', {'name': name})
        return None
    if '%' in p and os.path.isfile(unquote(p)):
        return ('double_url', '「%s」的路徑被轉碼了兩次，剪輯軟體會找不到' % os.path.basename(unquote(p)), '請用這版 ' + common.app_name() + ' 重新輸出；還是一樣就回報。', {'name': os.path.basename(unquote(p))})
    m = re.match(r'^/Volumes/([^/]+)', p)
    if m and not os.path.isdir('/Volumes/' + m.group(1)):
        return ('unmounted', '外接硬碟或 NAS「%s」沒有接上（找不到 %s）' % (m.group(1), name), '把「%s」接上或掛載，在 Finder 看得到之後，再按「重新輸出」。' % m.group(1), {'drive': m.group(1), 'name': name})
    d = os.path.dirname(p)
    if not os.path.isdir(d):
        return ('missing_dir', '找不到素材資料夾：%s' % d, '素材被搬走或資料夾改名了：搬回原位置；或到「素材設定」把素材資料夾改成新位置，再按「重新輸出」。', {'dir': d})
    return ('missing', '找不到素材「%s」（應該在 %s）' % (name, d), '確認檔案還在、檔名沒改；搬過位置就到「素材設定」改素材資料夾，再按「重新輸出」。', {'name': name, 'dir': d})


def name_form_issue(p):
    """路徑每一層的字串要和磁碟上完全一致（Unicode NFC／NFD、大小寫）。Python／APFS 找得到不代表 FCP／外接碟／NAS 找得到。"""
    cur = '/'
    for n in [x for x in p.split('/') if x]:
        try: names = os.listdir(cur)
        except OSError: return None
        if n not in names: return n
        cur = os.path.join(cur, n)
    return None


def cloud_only(p):
    """iCloud 沒下載到本機的檔案（dataless）：檔案「存在」但內容不在這台電腦，FCP 讀不到。"""
    try: return bool(os.stat(p).st_flags & 0x40000000)
    except (OSError, AttributeError): return False


class Report:
    def __init__(self, f, kind):
        self.f, self.kind, self.issues, self.media, self._seen = f, kind, [], [], {}

    def add(self, level, code, msg, fix, media='', key='', a=None):   # k＋a：訊息代碼與參數，輸出視窗照介面語言翻（locales export.hc.<k>.m／.f）；msg／fix 繁中照舊（終端機、紀錄）
        k = (code, media)
        if k in self._seen:                       # 同一素材同一種問題只列一次，其餘累計次數
            self._seen[k]['count'] += 1; return
        it = {'level': level, 'code': code, 'msg': msg, 'fix': fix, 'media': media, 'count': 1, 'k': key or code, 'a': a or {}}
        self._seen[k] = it; self.issues.append(it)

    @property
    def ok(self): return not any(i['level'] == 'error' for i in self.issues)

    def out(self):
        return {'file': self.f, 'name': os.path.basename(self.f), 'kind': self.kind, 'ok': self.ok, 'media': self.media, 'issues': self.issues}


def parse(rep):
    if shutil.which('xmllint'):
        r = subprocess.run(['xmllint', '--noout', rep.f], capture_output=True, encoding='utf-8', errors='replace')
        if r.returncode != 0:
            rep.add('error', 'xml', '「%s」格式壞了（xmllint：%s）' % (rep.f and os.path.basename(rep.f), (r.stderr.strip().splitlines() or [''])[0][:160]), '請按「重新輸出」重做這份剪輯專案檔；還是一樣就回報。', key='xml_lint', a={'name': os.path.basename(rep.f), 'e': (r.stderr.strip().splitlines() or [''])[0][:160]})
            return None
    try: return ET.parse(rep.f).getroot()
    except Exception as e:
        rep.add('error', 'xml', '「%s」格式壞了（%s）' % (os.path.basename(rep.f), str(e)[:160]), '請按「重新輸出」重做這份剪輯專案檔；還是一樣就回報。', a={'name': os.path.basename(rep.f), 'e': str(e)[:160]})
        return None


# ---------- FCPXML ----------
def check_fcpxml(f):
    with open(f, encoding='utf-8', errors='replace') as fh: rep = Report(f, 'fcpxml_mc' if '<multicam' in fh.read() else 'fcpxml')
    root = parse(rep)
    if root is None: return rep
    fmts = {e.get('id'): e for e in root.iter('format')}
    sq = root.find('.//sequence'); sfd = tsec(fmts[sq.get('format')].get('frameDuration')) if sq is not None and sq.get('format') in fmts else Fraction(1, 1000)   # 純音訊素材的長度以序列格對齊
    assets = {}
    for a in root.iter('asset'):
        mr = a.find('media-rep'); src = (mr.get('src') if mr is not None else a.get('src')) or ''
        p, flag = url_path(src); name = os.path.basename(p)
        rep.media.append(p)
        pi = path_issue(p, flag)
        if re.match(r'^/?[A-Za-z]:[/\\]', p):
            wp = ('win_path', '「%s」的路徑是 Windows 路徑（%s），Final Cut 在 Mac 上找不到' % (name, p), '到「素材設定」填這份素材在 Mac 上的資料夾路徑（Mac 欄），再按「重新輸出」。', {'name': name, 'p': p})
            if os.name == 'nt': rep.add('warn', wp[0], wp[1], wp[2], name, a=wp[3])   # winfix71：Windows 上本來就是 Windows 路徑（要交給 Mac 才需要 Mac 欄）＝只提醒不擋；其餘檢查照常（路徑在本機找得到）
            else: pi = wp
        A = {'start': tsec(a.get('start')), 'dur': tsec(a.get('duration')), 'name': name, 'path': p, 'ok': pi is None}
        assets[a.get('id')] = A
        if pi:
            code, msg, fix, args = pi; rep.add('error', code, msg, fix, name, a=args); continue
        if not os.path.isfile(p): continue
        P = probe(p)
        if P is None:
            rep.add('error', 'unreadable', '「%s」打不開，可能壞了或格式不支援' % name, '用 QuickTime 播播看這個檔；能播就回報，不能播就換一份原始檔。', name, a={'name': name}); continue
        fps = P['fps'] if P['w'] else None
        one = Fraction(1) / fps if fps else sfd                       # 容許誤差：一格（純音訊＝序列的一格）
        # 起點：沒有 tmcd 軌 → 必須 0（相機 TC 寫進來 = 0.5.64 前的 bug）；WAV 有 BWF 時間戳 → 必須＝它（2026-12-10 fcpmc：寫 0 ＝ FCP 裡聲音錯開）
        if not P['tmcd'] and P.get('bwf'):
            if abs(A['start'] - P['bwf']) > Fraction(1, 1000):
                A['ok'] = False
                rep.add('error', 'start_tc', '「%s」的起點寫成 %s 秒，但這個錄音檔帶有錄音時間戳（%s 秒），Final Cut 會照時間戳擺放——聲音會跟畫面錯開' % (name, _s(A['start']), _s(P['bwf'])),
                        '這是舊版 ' + common.app_name() + ' 的寫法：按「重新輸出」用這版重做，並在 FCP 用「檔案 > 新增 > 資料庫」開新的資料庫再匯入（舊資料庫會記住錯的起點）。', name, key='start_bwf', a={'name': name, 's': _s(A['start']), 't': _s(P['bwf'])})
        elif not P['tmcd']:
            if A['start'] != 0:
                A['ok'] = False                                       # 起點錯了，片段範圍跟著錯：不再逐段重複報
                rep.add('error', 'start_tc', '「%s」的起點寫成 %s 秒（用了相機時間碼），但這個檔沒有 Final Cut 讀得到的時間碼——匯入後重新連結會出現「no shared media range」' % (name, _s(A['start'])),
                        '這是舊版 ' + common.app_name() + ' 的寫法：按「重新輸出」用這版重做，並在 FCP 用「檔案 > 新增 > 資料庫」開新的資料庫再匯入（舊資料庫會記住錯的起點）。', name, key='start_tc_notmcd', a={'name': name, 's': _s(A['start'])})
        elif fps and P['tc']:
            tf = tc_frames(P['tc'], fps)
            if tf is not None and abs(A['start'] - Fraction(tf) / fps) > one:
                A['ok'] = False
                rep.add('error', 'start_tc', '「%s」的起點 %s 秒和素材時間碼 %s 對不上' % (name, _s(A['start']), P['tc']), '按「重新輸出」用這版重做；在 FCP 開新的資料庫再匯入。', name, key='start_tc_diff', a={'name': name, 's': _s(A['start']), 'tc': P['tc']})
        if A['dur'] > Fraction(P['dur']).limit_denominator(1000000) + one:
            rep.add('error', 'asset_long', '「%s」剪輯專案檔寫的長度 %s 秒比實際檔案 %.2f 秒長' % (name, _s(A['dur']), P['dur']), '素材可能被換成較短的版本：確認是原始檔，再按「重新輸出」。', name, a={'name': name, 'x': _s(A['dur']), 'y': '%.2f' % P['dur']})
        A['tol'] = one
        fe = fmts.get(a.get('format'))
        if a.get('hasVideo') == '1':
            if fe is None: rep.add('error', 'format', '「%s」沒有對應的畫面格式' % name, '按「重新輸出」重做；還是一樣就回報。', name, key='format_none', a={'name': name})
            elif P['w']:
                fd = tsec(fe.get('frameDuration'))
                if (int(fe.get('width') or 0), int(fe.get('height') or 0)) != (P['w'], P['h']) or (fps and fd and abs(fd - 1 / fps) > Fraction(1, 1000000)):
                    rep.add('error', 'format', '「%s」剪輯專案檔寫的畫面規格（%sx%s、%s fps）和素材（%dx%d、%s fps）不同' % (name, fe.get('width'), fe.get('height'), _fps(1 / fd) if fd else '?', P['w'], P['h'], _fps(fps)),
                            '素材可能被換過：確認是原始檔，再按「重新輸出」。', name, key='format_diff', a={'name': name, 'w': fe.get('width'), 'h': fe.get('height'), 'f': _fps(1 / fd) if fd else '?', 'w2': P['w'], 'h2': P['h'], 'f2': _fps(fps)})
        if a.get('hasAudio') == '1':
            ch, sr = int(a.get('audioChannels') or 0), int(a.get('audioRate') or 0)
            if not P['ch']: rep.add('error', 'audio', '「%s」剪輯專案檔說有聲音，但檔案裡沒有音軌' % name, '確認是原始檔（不是只有畫面的代理檔），再按「重新輸出」。', name, key='audio_none', a={'name': name})
            elif ch != P['ch'] or (sr and P['sr'] and sr != P['sr']):
                rep.add('error', 'audio', '「%s」聲道／取樣率寫成 %d 聲道 %d Hz，素材是 %d 聲道 %d Hz' % (name, ch, sr, P['ch'], P['sr']), '素材可能被換過：確認是原始檔，再按「重新輸出」。', name, key='audio_diff', a={'name': name, 'c': ch, 'r': sr, 'c2': P['ch'], 'r2': P['sr']})
    # 片段範圍
    for e in root.iter():
        if e.tag not in ('asset-clip', 'clip', 'video', 'audio') or not e.get('ref'): continue
        A = assets.get(e.get('ref'))
        if A is None:
            if e.get('ref') not in {m.get('id') for m in root.iter('media')}:
                rep.add('error', 'ref', '剪輯專案檔裡有片段指到不存在的素材（%s）' % e.get('ref'), '按「重新輸出」重做；還是一樣就回報。', a={'ref': e.get('ref')})
            continue
        if not A['ok'] or 'tol' not in A: continue
        st, du = tsec(e.get('start', A['start'])), tsec(e.get('duration'))
        if st < A['start'] - A['tol'] or st + du > A['start'] + A['dur'] + A['tol']:
            rep.add('error', 'clip_range', '有片段用到「%s」範圍外的畫面（素材 %s～%s 秒，片段 %s～%s 秒）' % (A['name'], _s(A['start']), _s(A['start'] + A['dur']), _s(st), _s(st + du)),
                    '按「套用剪輯」重算後再「重新輸出」；還是一樣就回報（附上這段訊息）。', A['name'], a={'name': A['name'], 'a': _s(A['start']), 'b': _s(A['start'] + A['dur']), 'c': _s(st), 'd': _s(st + du)})
    # 多機位：mc-clip 在多機位片段範圍內、角度存在
    for med in root.iter('media'):
        mc = med.find('multicam')
        if mc is None: continue
        angles = {g.get('angleID') for g in mc.findall('mc-angle')}
        end = Fraction(0)
        for g in mc.findall('mc-angle'):
            for c in g:
                end = max(end, tsec(c.get('offset')) + tsec(c.get('duration')))
        for c in root.iter('mc-clip'):
            if c.get('ref') != med.get('id'): continue
            st, du = tsec(c.get('start')), tsec(c.get('duration'))
            if st < 0 or st + du > end + Fraction(1, 1000):
                rep.add('error', 'mc_range', '多機位片段「%s」超出多機位素材範圍（%s～%s 秒，素材到 %s 秒）' % (c.get('name', ''), _s(st), _s(st + du), _s(end)), '按「套用剪輯」重算後再「重新輸出」；還是一樣就改用疊軌版。', 'multicam', a={'name': c.get('name', ''), 'a': _s(st), 'b': _s(st + du), 'c': _s(end)})
            for s in c.findall('mc-source'):
                if s.get('angleID') not in angles:
                    rep.add('error', 'mc_angle', '多機位片段指到不存在的角度（%s）' % s.get('angleID'), '按「重新輸出」重做；還是一樣就改用疊軌版。', 'multicam', a={'angle': s.get('angleID')})
    return rep


# ---------- Premiere（FCP7 XML／xmeml） ----------
def rate_of(e):
    r = e.find('rate') if e is not None else None
    if r is None: return None
    tb = int((r.findtext('timebase') or '0').strip() or 0); nt = (r.findtext('ntsc') or '').strip().upper() == 'TRUE'
    return Fraction(tb * 1000, 1001) if nt else Fraction(tb) if tb else None


def check_premiere(f):
    rep = Report(f, 'premiere')
    root = parse(rep)
    if root is None: return rep
    seq = root.find('.//sequence')
    srate = rate_of(seq)
    files = {}
    for fe in root.iter('file'):
        pu = fe.findtext('pathurl')
        if pu is None: continue
        p, flag = url_path(pu.strip()); name = os.path.basename(p); rep.media.append(p)
        F = {'path': p, 'name': name, 'ok': False, 'rate': rate_of(fe) or srate, 'dur': int((fe.findtext('duration') or '0').strip() or 0)}
        files[fe.get('id')] = F
        pi = path_issue(p, flag)
        if pi: code, msg, fix, args = pi; rep.add('error', code, msg, fix, name, a=args); continue
        P = probe(p)
        if P is None: rep.add('error', 'unreadable', '「%s」打不開，可能壞了或格式不支援' % name, '用 QuickTime 播播看這個檔；能播就回報，不能播就換一份原始檔。', name, a={'name': name}); continue
        F['ok'] = True
        r = F['rate']
        if P['w'] and P['fps'] and r and abs(P['fps'] - r) > Fraction(1, 100):
            rep.add('warn', 'fps', '「%s」是 %s fps，時間軸是 %s fps（Premiere 會照素材實際幀率讀，剪點以時間換算）' % (name, _fps(P['fps']), _fps(r)),   # 只提醒不擋：export_pr_stack 的 in／out 都用序列幀，時間一致（2026-11-13 新專案 23.976 樣板＋30fps 攝影機實測）
                    '通常可以直接用；若匯入後畫面有跳格或長度不對，到「專案設定」把輸出幀率改成和攝影機一樣，再按「重新輸出」。', name, a={'name': name, 'a': _fps(P['fps']), 'b': _fps(r)})
        if r and F['dur']:
            real = Fraction(P['dur']).limit_denominator(1000000) * r
            F['max'] = real
            if F['dur'] > real + 2:
                rep.add('error', 'file_long', '「%s」剪輯專案檔寫的長度 %d 格比實際檔案（約 %d 格）長' % (name, F['dur'], int(real)), '素材可能被換成較短的版本：確認是原始檔，再按「重新輸出」。', name, a={'name': name, 'x': F['dur'], 'y': int(real)})
    total = 0
    for ci in root.iter('clipitem'):
        st, en = int(ci.findtext('start') or -1), int(ci.findtext('end') or -1)
        total = max(total, en)
        fe = ci.find('file'); F = files.get(fe.get('id')) if fe is not None else None
        if not F or not F['ok'] or 'max' not in F: continue
        i_, o_ = int(ci.findtext('in') or 0), int(ci.findtext('out') or 0)
        if i_ < 0 or o_ > F['max'] + 2:
            rep.add('error', 'clip_range', '有片段用到「%s」範圍外的畫面（素材約 %d 格，片段 %d～%d 格）' % (F['name'], int(F['max']), i_, o_), '按「套用剪輯」重算後再「重新輸出」；還是一樣就回報（附上這段訊息）。', F['name'], key='clip_range_pr', a={'name': F['name'], 'x': int(F['max']), 'a': i_, 'b': o_})
    sd = int((seq.findtext('duration') or '0').strip() or 0) if seq is not None else 0
    if not sd or not total:
        rep.add('error', 'empty', '「%s」時間軸是空的' % os.path.basename(f), '先確認「套用剪輯」那一步做完、剪輯清單有片段，再按「重新輸出」。', a={'name': os.path.basename(f)})
    elif abs(sd - total) > 1:
        rep.add('warn', 'seq_len', '時間軸長度（%d 格）和片段結尾（%d 格）不一致' % (sd, total), 'Premiere 仍可匯入，結尾可能多出空白；在意的話回報。', a={'a': sd, 'b': total})
    return rep


def _s(x): return ('%.3f' % float(x)).rstrip('0').rstrip('.')


def _fps(x):
    if not x: return '?'
    v = float(x); return ('%.3f' % v).rstrip('0').rstrip('.')


# ---------- Final Cut Pro ----------
def find_fcp():
    if sys.platform != 'darwin': return None
    for p in ('/Applications/Final Cut Pro.app', os.path.expanduser('~/Applications/Final Cut Pro.app')):
        if os.path.isdir(p): return p
    try:
        r = subprocess.run(['mdfind', "kMDItemCFBundleIdentifier == 'com.apple.FinalCut'"], capture_output=True, encoding='utf-8', errors='replace', timeout=15)
        for l in r.stdout.splitlines():
            if l.strip().endswith('.app'): return l.strip()
    except Exception: pass
    return None


FCP_WAIT_S = 60            # FCP 沒開：開啟後最多等這麼久（等不到照舊送檔，不比以前差）
FCP_SETTLE_S = 3           # 主視窗出現後再等幾秒（資料庫還在載入）才送檔
FCP_BLIND_S = 12           # 讀不到視窗（osascript 不能用）時，程序出現後固定等的秒數
FCP_MAIN_WH = (800, 500)   # 比這個大的一般視窗＝主視窗（啟動畫面比較小）
_WIN_JS = ("ObjC.import('CoreGraphics');function run(a){var p=parseInt(a[0],10),o=[],l=ObjC.deepUnwrap(ObjC.castRefToObject($.CGWindowListCopyWindowInfo($.kCGWindowListOptionOnScreenOnly,0)));"
           "for(var i=0;i<l.length;i++){var w=l[i];if(w.kCGWindowOwnerPID===p&&w.kCGWindowLayer===0)o.push(Math.round(w.kCGWindowBounds.Width)+'x'+Math.round(w.kCGWindowBounds.Height));}return o.join(' ');}")
_sleep, _now = time.sleep, time.monotonic          # 測試換成假時鐘


def fcp_pid(app):
    """這個 Final Cut Pro 開著嗎：回 pid，沒開回 None（ps 的 comm＝執行檔完整路徑）。"""
    try: r = subprocess.run(['ps', '-axo', 'pid=,comm='], capture_output=True, encoding='utf-8', errors='replace', timeout=15)
    except Exception: return None
    pre = app.rstrip('/') + '/Contents/MacOS/'
    for l in (r.stdout or '').splitlines():
        pid, _, comm = l.strip().partition(' ')
        if pid.isdigit() and comm.strip().startswith(pre): return int(pid)
    return None


def fcp_windows(pid):
    """FCP 畫面上的一般視窗大小 [(寬, 高)]；讀不到回 None。只問視窗伺服器（CGWindowList），不送 Apple Event 給 FCP＝不會跳「想要控制 Final Cut Pro」的授權。"""
    try: r = subprocess.run(['osascript', '-l', 'JavaScript', '-e', _WIN_JS, str(pid)], capture_output=True, encoding='utf-8', errors='replace', timeout=15)
    except Exception: return None
    if r.returncode != 0: return None
    return [tuple(int(x) for x in w.split('x')) for w in (r.stdout or '').split() if re.fullmatch(r'\d+x\d+', w)]


def wait_fcp(app):
    """剛開的 FCP 等到準備好。回 (狀態, 等了幾秒)：ready＝主視窗出現且撐過 FCP_SETTLE_S；blind＝讀不到視窗、程序出現後固定等 FCP_BLIND_S；
    timeout＝等到 FCP_WAIT_S；quit＝程序出現後又不見（FCP 自己結束／當掉）。"""
    t0 = _now(); seen = big = None; gone = 0
    while True:
        now = _now() - t0; pid = fcp_pid(app)
        if pid is None:
            if seen is not None:
                gone += 1
                if gone >= 2: return 'quit', now                    # 連兩次都找不到才算（ps 偶爾失敗不誤判）
        else:
            gone = 0
            if seen is None: seen = now
            wins = fcp_windows(pid)
            if wins is None:
                if now - seen >= FCP_BLIND_S: return 'blind', now
            elif any(w >= FCP_MAIN_WH[0] and h >= FCP_MAIN_WH[1] for w, h in wins):
                if big is None: big = now
                if now - big >= FCP_SETTLE_S: return 'ready', now
            else: big = None
        if now >= FCP_WAIT_S: return 'timeout', now
        _sleep(0.5)


def open_in_fcp(app, f, say=None):
    """把 .fcpxml 送進 Final Cut Pro。回 (成功, 錯誤說明, 過程)；過程＝{cold, wait, wait_s}（＋失敗代碼 ek）。
    FCP 開著：`open -a <FCP> <檔>`。FCP 沒開：先 `open -a <FCP>`（不帶檔）→ wait_fcp → 再送檔。
      原本沒開也直接 `open -a <FCP> <檔>`＝開檔事件當成啟動事件送進去，FCP 還沒載完資料庫就要匯入（同事回報的「交棒後 FCP 一打開就閃退、重開就好」）。
      等不到主視窗（timeout／blind）照舊送檔；FCP 開了又結束（quit）＝不是這份檔的問題，不再送（再送只會重演）。"""
    def op(args):
        r = subprocess.run(['open', '-a', app] + args, capture_output=True, encoding='utf-8', errors='replace', timeout=30)
        return r.returncode == 0, (r.stderr or r.stdout or '').strip()[:200]
    info = {'cold': fcp_pid(app) is None}
    if info['cold']:
        if say: say('Final Cut Pro 沒開：先開啟，等它準備好再送檔（最多約 %d 秒）…' % FCP_WAIT_S)
        ok, err = op([])
        if not ok: return False, err, info
        st, sec = wait_fcp(app); info.update(wait=st, wait_s=round(sec, 1))
        if st == 'quit':
            info['ek'] = 'openQuit'
            return False, 'Final Cut Pro 開啟後自己結束了（還沒送檔）', info
    ok, err = op([f])
    return ok, err, info


# ---------- 主程式 ----------
def format_notes(spec, proj, ffprobe_='ffprobe'):
    """-77-5：機位素材尺寸／比例跟時間軸不同、可變幀率、帶旋轉資訊＝只提醒、不擋。回 [(k, 檔名清單, 白話)]"""
    pc = spec.get('podcast') or {}; o = spec.get('output') or {}; W, Hh = int(o.get('width') or 0), int(o.get('height') or 0)
    cams = [(pc.get('wide') or {}).get('camera')] + [s.get('camera') for s in pc.get('speakers') or []] + [c.get('file') for c in pc.get('cameras') or [] if isinstance(c, dict) and c.get('role') not in ('broll', 'unused')]
    size, vfr, rot = [], [], []
    for c in dict.fromkeys(c for c in cams if c):
        f = common.source_path(spec, {'source': c}); s = common.video_shape(f, ffprobe_) if os.path.isfile(f) else None
        if not s: continue
        w, h, sar, r = s; dw = round(w * sar)
        if r % 180: dw, h = h, dw
        name = os.path.basename(c)
        if W and Hh and (dw, h) != (W, Hh): size.append(name)
        v = common.video_vfr(f, ffprobe_)
        if v and v[0]: vfr.append(name)
        if r: rot.append(name)
    T = (('sizeDiff', size, '這些素材的尺寸或比例跟時間軸（%d×%d）不同：%%s。比例不同的匯入後上下或左右會是黑邊' % (W, Hh)),
         ('vfr', vfr, '這些素材是可變幀率：%s。交給剪輯軟體前，建議先轉成固定幀率'), ('rot', rot, '這些素材帶旋轉資訊：%s。匯入後請確認畫面方向'))
    return [(k, ns, t % '、'.join(ns)) for k, ns, t in T if ns]


def kind_of(f):
    return 'fcpxml' if f.lower().endswith(('.fcpxml', '.fcpxmld')) else 'premiere'


def run(files, open_fcp=False, say=None):
    reps = []
    for f in files:
        if f.lower().endswith('.fcpxmld') and os.path.isdir(f): f = os.path.join(f, 'Info.fcpxml')
        reps.append(check_fcpxml(f) if kind_of(f) == 'fcpxml' else check_premiere(f))
    R = [r.out() for r in reps]
    fc = [r for r in R if r['kind'] == 'fcpxml']; mc = [r for r in R if r['kind'] == 'fcpxml_mc']; pr = [r for r in R if r['kind'] == 'premiere']
    notes, notes_k, block = [], [], False
    if mc and not all(r['ok'] for r in mc):
        if fc and all(r['ok'] for r in fc):
            notes_k.append({'k': 'mcUseStack', 'a': {'bad': [r['name'] for r in mc if not r['ok']], 'use': fc[0]['name']}})
            notes.append('Final Cut 多機位版（%s）有問題，請改用疊軌版「%s」——內容一樣，只是換機位要在時間軸上啟用／停用片段。' % ('、'.join(r['name'] for r in mc if not r['ok']), fc[0]['name']))
        else: block = True
    if any(not r['ok'] for r in fc + pr): block = True
    fcp_pick = next((r for r in mc if r['ok']), None) or next((r for r in fc if r['ok']), None)
    op = None
    if open_fcp and fcp_pick:
        app = find_fcp()
        if app:
            ok, err, how = open_in_fcp(app, fcp_pick['file'], say)
            op = dict(how, app=app, file=fcp_pick['file'], done=ok, error='' if ok else err)
        else: op = {'app': None, 'file': fcp_pick['file'], 'done': False, 'error': ''}
    if block:
        bad = [r for r in R if not r['ok']]
        summ = '匯出前檢查沒過：%s 有 %d 個問題要先處理（每項都附「怎麼辦」）' % ('、'.join(r['name'] for r in bad), sum(len([i for i in r['issues'] if i['level'] == 'error']) for r in bad))
        sk, sa = 'block', {'files': [r['name'] for r in bad], 'n': sum(len([i for i in r['issues'] if i['level'] == 'error']) for r in bad)}
    elif notes: summ, sk, sa = '匯出前檢查：疊軌版可以用，多機位版有問題（改用疊軌版）', 'stacked', {}
    else: summ, sk, sa = '匯出前檢查通過：%d 份檔案、素材都找得到' % len(R), 'pass', {'n': len(R)}
    return {'ok': not block, 'checked_at': time.strftime('%Y-%m-%d %H:%M:%S'), 'files': R, 'notes': notes, 'notes_k': notes_k, 'open': op, 'summary': summ, 'sk': sk, 'sa': sa}


def show(res):
    for r in res['files']:
        errs = [i for i in r['issues'] if i['level'] == 'error']; warns = [i for i in r['issues'] if i['level'] == 'warn']
        print('%s %s（%d 個素材）%s' % ('✓' if r['ok'] else '✗', r['name'], len(set(r['media'])), '' if r['issues'] else '：都沒問題'), flush=True)
        for i in errs + warns:
            print('   %s %s%s' % ('✗' if i['level'] == 'error' else '⚠', i['msg'], '（共 %d 處）' % i['count'] if i['count'] > 1 else ''))
            print('     → 怎麼辦：' + i['fix'])
    for n in res['notes']: print('⚠ ' + n)
    op = res.get('open')
    if op:
        if op['done']: print('已送進 Final Cut Pro：%s（FCP 若問要匯入到哪個資料庫，選一個或新增一個）' % os.path.basename(op['file']))
        elif op.get('ek') == 'openQuit': print('Final Cut Pro 開啟後自己結束了，檔案還沒送進去。再開一次 Final Cut Pro，然後在「檔案 > 讀入 > XML…」選 %s；又自己結束的話，請回報並附上 ~/Library/Logs/DiagnosticReports 裡 Final Cut Pro 的當機報告。' % op['file'])
        elif op['app']: print('沒能送進 Final Cut Pro（%s）。自己開：在 Finder 對 %s 按兩下，或在 FCP「檔案 > 讀入 > XML…」選它。' % (op['error'] or '未知原因', op['file']))
        else: print('這台電腦沒有 Final Cut Pro，檔案在：%s（拿到有 FCP 的 Mac，用「檔案 > 讀入 > XML…」開）' % op['file'])
        if op['done'] or op['app']: print('   ' + FCP_HELP)
    print(res['summary'], flush=True)


def main():
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    PROJ, args = common.parse_project()
    files = []
    if '--files' in args:
        for a in args[args.index('--files') + 1:]:
            if a.startswith('--'): break
            files.append(os.path.abspath(a))
    else:
        ex = os.path.join(PROJ, 'exports')
        files = sorted(os.path.join(ex, n) for n in (os.listdir(ex) if os.path.isdir(ex) else []) if n.lower().endswith(('.fcpxml', '.xml', '.fcpxmld')) and not n.startswith(('.', '_')))
    if not files:
        res = {'ok': False, 'checked_at': time.strftime('%Y-%m-%d %H:%M:%S'), 'files': [], 'notes': [], 'open': None, 'summary': '匯出前檢查：exports 裡沒有剪輯專案檔（先按「輸出」）', 'sk': 'none', 'sa': {}}
    else: res = run(files, open_fcp='--open-fcp' in args, say=None if '--json' in args else (lambda m: print(m, flush=True)))
    try:                                                     # -77：未確認對齊的素材只提醒、不擋
        u = (common.load_spec(PROJ).get('podcast') or {}).get('sync_unsure') or {}
        n = sum(1 for x in u.values() if isinstance(x, dict) and not x.get('confirmed'))
    except Exception: n = 0
    if n and res['files']:
        res['notes'].append('含 %d 支未確認對齊的素材（時間軸上有標記）' % n); res.setdefault('notes_k', []).append({'k': 'syncUnsure', 'a': {'n': n}})
    try:                                                     # -77：時間軸上的黑畫面（那段沒有任何攝影機有畫面）只提醒、不擋
        bl = [c['frames'] for c in common.load_json(common.final_cutlist(PROJ)).get('clips') or [] if not c.get('source') and c.get('camera') == 'blank']
        bs = '%.1f' % max(0.1, sum(bl) / common.fps(common.load_spec(PROJ)))
    except Exception: bl = []
    if bl and res['files']:
        res['notes'].append('時間軸有 %s 秒黑畫面（%d 段）：那幾段沒有任何攝影機有畫面，聲音照常' % (bs, len(bl))); res.setdefault('notes_k', []).append({'k': 'blank', 'a': {'s': bs, 'n': len(bl)}})
    try:                                                     # 77-g2：總混音缺的段落用講者分軌補過（總混音＝相機的聲音，那台停錄或檔壞掉）：說在時間軸哪裡，只提醒、不擋
        sp = common.load_spec(PROJ); hd = 0.0; dp = common.get_path(sp, 'deliver.project', {}) or {}
        if dp.get('intro_file') and os.path.exists(dp['intro_file']): hd = common.intro_frames(dp['intro_file'], common.fps_q(sp), ffprobe()) / common.fps(sp)
        fl = common.fills_on(common.main_fills(sp, PROJ), common.load_json(common.final_cutlist(PROJ)), hd, common.fps(sp)) if res['files'] else []
        lf = common.fills_on(common.fills_left(sp, PROJ), common.load_json(common.final_cutlist(PROJ)), hd, common.fps(sp)) if fl else []
    except Exception as e: fl = lf = []; print('（總混音缺段沒檢查到：%s）' % e, file=sys.stderr)
    if fl:
        a = {'s': '%.1f' % sum(y - x for x, y in fl), 'n': len(fl), 'at': common.fills_text(fl)}
        res['notes'].append('總混音有 %s 秒沒有聲音（%d 段：時間軸 %s），已用講者分軌補上' % (a['s'], a['n'], a['at']) + ('；另外 %.1f 秒（%d 段：時間軸 %s）沒有分軌可以補，還是沒有聲音' % (sum(y - x for x, y in lf), len(lf), common.fills_text(lf)) if lf else ''))
        if lf: a.update(ls='%.1f' % sum(y - x for x, y in lf), ln=len(lf), lat=common.fills_text(lf))
        res.setdefault('notes_k', []).append({'k': 'mainFillPart' if lf else 'mainFill', 'a': a})
    try:
        sp = common.load_spec(PROJ); o = sp.get('output') or {}
        for k, ns, text in (format_notes(sp, PROJ, ffprobe()) if res['files'] else []):
            res['notes'].append(text); res.setdefault('notes_k', []).append({'k': k, 'a': {'files': ns, 'w': o.get('width'), 'h': o.get('height')}})
    except Exception as e: print('（素材規格沒檢查到：%s）' % e, file=sys.stderr)
    if '--json' not in args: show(res)
    try:
        os.makedirs(os.path.join(PROJ, 'run_logs'), exist_ok=True)
        with open(os.path.join(PROJ, 'run_logs', 'handoff_check.json'), 'w', encoding='utf-8') as fh: json.dump(res, fh, ensure_ascii=False, indent=1)
    except Exception as e: print('（檢查結果沒存進 run_logs：%s）' % e, file=sys.stderr)
    if '--json' in args: print(json.dumps(res, ensure_ascii=False))
    return 0 if res['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
