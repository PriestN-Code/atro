"""素材旁邊的分析紀錄（.xmp，0.5.87；decisions 2026-11-18「同名 .xmp」＋作者修正＋臉部向量只存本機）。
目的：搬檔或重開專案不必再花用量／時間重分析。每支素材（影片、照片；音樂檔也可）旁邊一個 <檔名含副檔名>.xmp：
  a.mp4 → a.mp4.xmp、a.mov → a.mov.xmp（保留副檔名：同資料夾 a.mp4／a.mov 不會撞名，也不會蓋到 Lightroom／相機自己的 a.xmp）。
格式＝標準 XMP 封包（Adobe 讀得懂）：
  dc:description（一句描述）、dc:subject（人物、地點、場景標籤）、xmp:CreateDate（拍攝時間）、exif:GPSLatitude／GPSLongitude；
  kacha: 命名空間（KNS）放完整結構化資料：schema 版本、來源檔指紋（大小＋修改時間＋前後各 1MB SHA-1；比對只看大小＋雜湊，搬檔改名、複製改了修改時間仍認得）、
  每一項分析一個 section（名稱、分析器版本 ver、時間 at、資料 data＝JSON 字串）。版本不同＝那一項視為沒做過（只補那一項）。
寫：先寫同資料夾隱藏暫存檔 → fsync → 讀回驗證 → os.replace；同一個 .xmp 同時只一個寫（隱藏 .lock）。
  素材資料夾不能寫（NAS 唯讀、權限）＝改寫在 <專案>/reel/xmp/<指紋 id>.xmp，並記在 <專案>/reel/xmp_state.json（reel_data 提示一次）。
讀：先讀旁邊 .xmp，指紋不符＝過期（當沒有）；再找專案快取（以指紋 id 為檔名，所以搬檔也對得到）。
臉部特徵向量（生物特徵）不進 .xmp：face_store／face_load 存 App 本機 <app_dir>/analysis_cache/faces/<指紋 id>.json（＋代表臉縮圖）。
略過：is_sidecar(name)＝.xmp 與本模組的暫存／鎖檔；素材掃描、交棒都不能把它們當素材。
寫入檔案內部（專案設定 media.xmp_embed，預設關）：embed() 只寫簡短標籤（dc:subject／dc:description），完整分析仍在 .xmp；見 embed 說明。"""
import errno, hashlib, json, os, re, shutil, subprocess, sys, time
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape, quoteattr
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common   # proj89 #7：rpath（短片專案檔新舊位置）

SCHEMA = 1
EXT = '.xmp'
FP_BYTES = 1 << 20            # 指紋：前後各讀 1MB（decisions：大小＋前後各 1MB 雜湊）
LOCK_WAIT_S = 10.0
LOCK_STALE_S = 60.0
XMP_UUID = bytes.fromhex('BE7ACFCB97A942E89C71999491E3AFAC')   # MP4／MOV 頂層 uuid 盒：Adobe XMP

NS = {
    'x': 'adobe:ns:meta/',
    'rdf': 'http://www.w3.org/1999/02/22-rdf-syntax-ns#',
    'dc': 'http://purl.org/dc/elements/1.1/',
    'xmp': 'http://ns.adobe.com/xap/1.0/',
    'exif': 'http://ns.adobe.com/exif/1.0/',
    'kacha': 'https://kacha.app/ns/analysis/1.0/',
}
KNS = NS['kacha']
for _p, _u in NS.items(): ET.register_namespace(_p, _u)

# 字串表（rules 19）：這裡的字只進紀錄／log（不是介面）；介面提示在 desktop/reel/bin.js TX.xmpRo。
LOG_TX = {
    'embedOff': '沒開「寫入檔案內部」',
    'embedNoTool': '沒有 exiftool，照片不寫入檔案內部',
    'embedKind': '這種格式不寫入檔案內部',
    'embedBoxes': '影片結構不能原地附加（{why}）',
    'embedClone': '這個磁碟不能快速複製（APFS clone），為免整支複製，略過',
    'embedVerify': '寫完驗證失敗，已還原',
    'embedSame': '標籤沒變，不用再寫',
}


def is_sidecar(name):
    """檔名是不是本模組的產物（.xmp、隱藏暫存、鎖）：掃素材、交棒、輸出都要略過。"""
    n = os.path.basename(str(name or '')).lower()
    return n.endswith(EXT) or n.endswith('.xmp.tmp') or n.endswith('.xmp.lock') or (n.startswith('.') and '.kacha' in n)


def sidecar_path(media):
    return str(media) + EXT


def _now():
    z = time.strftime('%z')
    return time.strftime('%Y-%m-%dT%H:%M:%S') + (z[:3] + ':' + z[3:] if len(z) == 5 else z)


# ---------- 指紋 ----------
def fingerprint(path):
    """{size, mtime, head, tail, id}：head／tail＝前後各 1MB 的 SHA-1。id＝大小＋兩個雜湊的雜湊（檔名用）。讀不到回 None。"""
    try:
        st = os.stat(path)
        with open(path, 'rb') as fh:
            h = hashlib.sha1(fh.read(FP_BYTES)).hexdigest()
            if st.st_size > FP_BYTES:
                fh.seek(max(0, st.st_size - FP_BYTES)); t = hashlib.sha1(fh.read(FP_BYTES)).hexdigest()
            else:
                t = h
    except OSError:
        return None
    fid = hashlib.sha1(('%d:%s:%s' % (st.st_size, h, t)).encode()).hexdigest()[:20]
    return {'size': st.st_size, 'mtime': int(st.st_mtime), 'head': h, 'tail': t, 'id': fid}


def fp_match(a, b):
    """同一個檔＝大小與前後雜湊都一樣（修改時間不比：搬檔／複製常會改）。"""
    return bool(a and b and a.get('size') == b.get('size') and a.get('head') == b.get('head') and a.get('tail') == b.get('tail'))


_FP_MEMO = {}


def fp_cached(path, proj=None):
    """同一支檔（路徑＋大小＋修改時間沒變）不重算雜湊：程序內記憶＋<專案>/reel/xmp_index.json。"""
    ab = os.path.normcase(os.path.abspath(path))
    try: st = os.stat(path)
    except OSError: return None
    k = '%d:%d' % (st.st_size, st.st_mtime_ns)
    m = _FP_MEMO.get(ab)
    if m and m[0] == k: return m[1]
    idx_p = common.rpath(proj, 'xmp_index.json') if proj else ''
    idx = {}
    if idx_p:
        try:
            with open(idx_p, encoding='utf-8') as fh: idx = json.load(fh)
        except Exception: idx = {}
        e = idx.get(ab) if isinstance(idx, dict) else None
        if isinstance(e, dict) and e.get('k') == k and isinstance(e.get('fp'), dict):
            _FP_MEMO[ab] = (k, e['fp']); return e['fp']
    fp = fingerprint(path)
    if not fp: return None
    _FP_MEMO[ab] = (k, fp)
    if idx_p:
        try:
            try:
                with open(idx_p, encoding='utf-8') as fh: idx = json.load(fh)        # 重讀：別的程序可能剛寫過
            except Exception: idx = {}
            if not isinstance(idx, dict): idx = {}
            idx[ab] = {'k': k, 'fp': fp}
            _atomic_text(idx_p, json.dumps(idx, ensure_ascii=False))
        except OSError: pass
    return fp


# ---------- XMP 序列化 ----------
def _gps_xmp(v, pos, neg):
    """十進位度 → XMP GPSCoordinate 'DDD,MM.mmmmmmN'。"""
    a = abs(float(v)); d = int(a); m = (a - d) * 60
    return '%d,%.6f%s' % (d, m, pos if v >= 0 else neg)


def _gps_parse(s):
    m = re.match(r'^\s*(\d+),(\d+(?:\.\d+)?)(?:,(\d+(?:\.\d+)?))?([NSEW])\s*$', str(s or ''))
    if not m: return None
    v = int(m.group(1)) + float(m.group(2)) / 60 + (float(m.group(3)) / 3600 if m.group(3) else 0)
    return -v if m.group(4) in 'SW' else v


def summary_of(sections):
    """各 section → Adobe 看得懂的簡短欄位：description、subject（關鍵字）、created、gps。"""
    tags = ((sections.get('tags') or {}).get('data')) or {}
    probe = ((sections.get('probe') or {}).get('data')) or {}
    gps = ((sections.get('gps') or {}).get('data'))
    if isinstance(gps, dict): gps = gps.get('ll')                         # bin_tags 存 {ll:[lat, lon]|None}（None＝讀過、沒有座標）
    subj = []
    for p in tags.get('people') or []:
        if p.get('name'): subj.append(p['name'])
    pl = tags.get('place') or {}
    if pl.get('name'): subj.append(pl['name'])
    for s in tags.get('scene') or []:
        if s.get('label'): subj.append(s['label'])
    seen, kw = set(), []
    for s in subj:
        s = str(s).strip()
        if s and s not in seen: seen.add(s); kw.append(s)
    return {'description': str(tags.get('desc') or '').strip(), 'subject': kw, 'created': str(probe.get('created') or ''),
            'gps': gps if isinstance(gps, list) and len(gps) == 2 else None}


def _xmp_date(s):
    """'2026-08-21T08:21:00.000000Z'／'…+0800' → XMP 日期（ISO 8601，時區 +08:00）。讀不懂回 ''。"""
    s = str(s or '').strip()
    m = re.match(r'^(\d{4}-\d\d-\d\d)[T ](\d\d:\d\d:\d\d)(?:\.\d+)?(Z|[+-]\d\d:?\d\d)?$', s)
    if not m: return ''
    tz = m.group(3) or ''
    if tz and tz != 'Z' and ':' not in tz: tz = tz[:3] + ':' + tz[3:]
    return m.group(1) + 'T' + m.group(2) + tz


def build_packet(rec, short=False):
    """rec＝{fp, file, sections:{name:{ver,at,data}}} → XMP 文字。short＝只放簡短標籤（寫進檔案內部用；沒有 kacha 資料）。"""
    sec = rec.get('sections') or {}
    sm = summary_of(sec)
    attrs = ['xmp:CreatorTool=%s' % quoteattr(common.app_name()), 'xmp:MetadataDate=%s' % quoteattr(_now())]
    cd = _xmp_date(sm['created'])
    if cd: attrs.append('xmp:CreateDate=%s' % quoteattr(cd))
    if sm['gps'] and not short:
        attrs.append('exif:GPSLatitude=%s' % quoteattr(_gps_xmp(sm['gps'][0], 'N', 'S')))
        attrs.append('exif:GPSLongitude=%s' % quoteattr(_gps_xmp(sm['gps'][1], 'E', 'W')))
    fp = rec.get('fp') or {}
    if not short:
        attrs += ['kacha:schema="%d"' % SCHEMA, 'kacha:file=%s' % quoteattr(str(rec.get('file') or '')),
                  'kacha:fpSize="%d"' % int(fp.get('size') or 0), 'kacha:fpMtime="%d"' % int(fp.get('mtime') or 0),
                  'kacha:fpHead=%s' % quoteattr(str(fp.get('head') or '')), 'kacha:fpTail=%s' % quoteattr(str(fp.get('tail') or '')),
                  'kacha:fpId=%s' % quoteattr(str(fp.get('id') or '')), 'kacha:fpBytes="%d"' % FP_BYTES]
    body = []
    if sm['description']:
        body.append('   <dc:description><rdf:Alt><rdf:li xml:lang="x-default">%s</rdf:li></rdf:Alt></dc:description>' % escape(sm['description']))
    if sm['subject']:
        body.append('   <dc:subject><rdf:Bag>%s</rdf:Bag></dc:subject>' % ''.join('<rdf:li>%s</rdf:li>' % escape(s) for s in sm['subject']))
    if not short and sec:
        lis = []
        for name in sorted(sec):
            s = sec[name] or {}
            lis.append('     <rdf:li rdf:parseType="Resource"><kacha:name>%s</kacha:name><kacha:ver>%s</kacha:ver><kacha:at>%s</kacha:at>'
                       '<kacha:data>%s</kacha:data></rdf:li>' % (escape(name), escape(str(s.get('ver') or '')), escape(str(s.get('at') or '')),
                                                                  escape(json.dumps(s.get('data'), ensure_ascii=False, separators=(',', ':')))))
        body.append('   <kacha:sections>\n    <rdf:Seq>\n%s\n    </rdf:Seq>\n   </kacha:sections>' % '\n'.join(lis))
    xmlns = ' '.join('xmlns:%s="%s"' % (p, NS[p]) for p in ('dc', 'xmp', 'exif') + (() if short else ('kacha',)))
    return ('<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>\n'
            '<x:xmpmeta xmlns:x="adobe:ns:meta/" x:xmptk="%s XMP %d">\n'
            ' <rdf:RDF xmlns:rdf="%s">\n'
            '  <rdf:Description rdf:about="" %s\n    %s>\n%s\n  </rdf:Description>\n'
            ' </rdf:RDF>\n</x:xmpmeta>\n<?xpacket end="w"?>' % (common.app_name(), SCHEMA, NS['rdf'], xmlns, '\n    '.join(attrs), '\n'.join(body)))


def _q(p, n): return '{%s}%s' % (NS[p], n)


def parse_packet(text):
    """XMP 文字 → rec（只認 kacha 的部分；Adobe 重寫過把屬性改成子元素也認得）。不是有效 XMP 回 None。"""
    try:
        t = text.decode('utf-8', 'replace') if isinstance(text, bytes) else str(text)
        t = re.sub(r'<\?xpacket[^>]*\?>', '', t).strip().lstrip('\ufeff')
        root = ET.fromstring(t)
    except Exception:
        return None
    vals, sections, subj, desc = {}, {}, [], ''
    for d in root.iter(_q('rdf', 'Description')):
        for k, v in d.attrib.items():
            if k.startswith('{%s}' % KNS): vals[k[len(KNS) + 2:]] = v
        for ch in d:
            if ch.tag.startswith('{%s}' % KNS) and ch.tag != '{%s}sections' % KNS and len(ch) == 0:
                vals[ch.tag[len(KNS) + 2:]] = ch.text or ''
        sc = d.find(_q('kacha', 'sections'))
        if sc is not None:
            for li in sc.iter(_q('rdf', 'li')):
                nm = li.findtext(_q('kacha', 'name'))
                if not nm: continue
                try: data = json.loads(li.findtext(_q('kacha', 'data')) or 'null')
                except ValueError: continue
                sections[nm] = {'ver': li.findtext(_q('kacha', 'ver')) or '', 'at': li.findtext(_q('kacha', 'at')) or '', 'data': data}
        s = d.find(_q('dc', 'subject'))
        if s is not None: subj += [li.text or '' for li in s.iter(_q('rdf', 'li'))]
        de = d.find(_q('dc', 'description'))
        if de is not None:
            li = de.find('.//' + _q('rdf', 'li'))
            if li is not None: desc = li.text or ''
    if 'schema' not in vals: return {'schema': 0, 'fp': None, 'sections': {}, 'subject': subj, 'description': desc}
    try:
        fp = {'size': int(vals.get('fpSize') or 0), 'mtime': int(vals.get('fpMtime') or 0), 'head': vals.get('fpHead') or '',
              'tail': vals.get('fpTail') or '', 'id': vals.get('fpId') or ''}
        schema = int(vals.get('schema') or 0)
    except ValueError:
        return None
    return {'schema': schema, 'fp': fp, 'file': vals.get('file') or '', 'sections': sections, 'subject': subj, 'description': desc}


# ---------- 讀寫 ----------
def cache_dir(proj):
    return common.rpath(proj, 'xmp')


def _read_file(p):
    try:
        with open(p, 'rb') as fh: return parse_packet(fh.read())
    except OSError:
        return None


def load(media, proj=None, fp=None):
    """回 rec（加 where＝檔案路徑、loc＝'side'|'cache'）或 None。指紋不符的旁邊 .xmp＝過期，不回。"""
    fp = fp or fp_cached(media, proj)
    if not fp: return None
    cands = [(sidecar_path(media), 'side')]
    if proj: cands.append((os.path.join(cache_dir(proj), fp['id'] + EXT), 'cache'))
    for p, loc in cands:
        if not os.path.exists(p): continue
        r = _read_file(p)
        if r and r.get('schema') == SCHEMA and fp_match(r.get('fp'), fp):
            r['where'], r['loc'] = p, loc; r['fp'] = dict(fp)
            return r
    return None


def get(media, proj, name, ver, rec=None):
    """某一項分析的資料：有、版本一樣才回（版本不同＝沒做過）。rec 可先 load 好傳進來（一支素材多項時省重讀）。"""
    r = rec if rec is not None else load(media, proj)
    s = ((r or {}).get('sections') or {}).get(name)
    return s.get('data') if isinstance(s, dict) and s.get('ver') == str(ver) else None


def _atomic_text(path, text):
    d = os.path.dirname(os.path.abspath(path)) or '.'
    tmp = os.path.join(d, '.%s.%d.kacha.tmp' % (os.path.basename(path), os.getpid()))
    with open(tmp, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(text); fh.flush(); os.fsync(fh.fileno())
    for i in range(3):
        try: os.replace(tmp, path); return
        except PermissionError:
            if i == 2:
                try: os.remove(tmp)
                except OSError: pass
                raise
            time.sleep(0.15 * (i + 1))


class _Lock:
    """同資料夾隱藏鎖檔（O_EXCL）；拿不到就等，超過 LOCK_STALE_S 的舊鎖視為殘留。拿鎖本身失敗（唯讀）會丟 OSError。"""
    def __init__(self, target):
        d, b = os.path.split(os.path.abspath(target)); self.p = os.path.join(d, '.' + b + '.kacha.lock'); self.fd = None

    def __enter__(self):
        t0 = time.time()
        while True:
            try:
                self.fd = os.open(self.p, os.O_CREAT | os.O_EXCL | os.O_WRONLY); return self
            except FileExistsError:
                try:
                    if time.time() - os.path.getmtime(self.p) > LOCK_STALE_S: os.remove(self.p); continue
                except OSError: pass
                if time.time() - t0 > LOCK_WAIT_S: return self          # 等太久：不鎖照寫（寫本身仍是原子取代）
                time.sleep(0.05)

    def __exit__(self, *a):
        if self.fd is not None:
            os.close(self.fd)
            try: os.remove(self.p)
            except OSError: pass


RO_ERRNO = {errno.EACCES, errno.EPERM, errno.EROFS}


def _merge(base, updates, drop):
    sec = dict(base or {}); changed = False
    for name, (ver, data) in updates.items():
        old = sec.get(name)
        if not (isinstance(old, dict) and old.get('ver') == str(ver) and old.get('data') == data):
            sec[name] = {'ver': str(ver), 'at': _now(), 'data': data}; changed = True
    for name in drop:
        if name in sec: sec.pop(name); changed = True
    return sec, changed


def _write_locked(path, media, proj, fp, updates, drop, fallback):
    """鎖住目標 → 重讀磁碟上現在的那份（別的分析程序可能剛寫過，不能用鎖外讀到的舊版）→ 合併 → 原子寫 → 讀回驗證。
    回 (寫了沒, 寫之前的 rec)。拿鎖失敗（唯讀）丟 OSError。"""
    with _Lock(path):
        cur = load(media, proj, fp)
        sec, changed = _merge((cur or {}).get('sections') if cur else fallback, updates, drop)
        if not changed and cur and cur.get('where') == path: return False, cur
        new = {'fp': fp, 'file': os.path.basename(str(media)), 'sections': sec}
        _atomic_text(path, build_packet(new))
    back = _read_file(path)                                           # 讀回驗證：指紋與每一項都在
    if not back or not fp_match(back.get('fp'), fp) or set(back.get('sections') or {}) != set(sec):
        raise OSError(errno.EIO, '寫回驗證失敗：%s' % path)
    return True, cur


def _note_ro(proj, d):
    p = common.rpath(proj, 'xmp_state.json')
    try:
        with open(p, encoding='utf-8') as fh: st = json.load(fh)
    except Exception: st = {}
    if not isinstance(st, dict): st = {}
    dirs = st.get('ro_dirs') if isinstance(st.get('ro_dirs'), list) else []
    if d not in dirs:
        dirs.append(d); st['ro_dirs'] = dirs[-50:]; st['notified'] = False
        try: os.makedirs(os.path.dirname(p), exist_ok=True); _atomic_text(p, json.dumps(st, ensure_ascii=False))
        except OSError: pass


def notice(proj, mark=True):
    """唯讀資料夾提示（一次）：有新的唯讀資料夾、還沒提示過＝回 {dirs}，並記成已提示。"""
    p = common.rpath(proj, 'xmp_state.json')
    try:
        with open(p, encoding='utf-8') as fh: st = json.load(fh)
    except Exception: return None
    if not isinstance(st, dict) or st.get('notified') or not st.get('ro_dirs'): return None
    if mark:
        st['notified'] = True
        try: _atomic_text(p, json.dumps(st, ensure_ascii=False))
        except OSError: pass
    return {'dirs': list(st['ro_dirs'])}


STATS = {'read_hit': 0, 'write': 0, 'write_cache': 0, 'fail': 0}


PROTECTED_DIRS = ('kacha_fixtures', 'test_media')     # 路徑任一層叫這個名字＝凍結夾具／測試素材，永不寫 .xmp 或檔案內部


def test_mode():
    """測試環境（任何 EDITDESK_*TEST 旗標、或隔離 HOME＝EDITDESK_HOME）＝不在素材旁寫 .xmp（改寫專案快取）。正式使用者沒有這些環境變數，行為不變。"""
    for k, v in os.environ.items():
        if v and k.startswith('EDITDESK_') and (k.endswith('TEST') or k == 'EDITDESK_HOME'): return True
    return False


def protected(media):
    """素材在 kacha_fixtures／test_media 底下（比對實際路徑與 realpath 的每一層資料夾名）。"""
    for pth in {os.path.abspath(str(media)), os.path.realpath(str(media))}:
        if any(part.lower() in PROTECTED_DIRS for part in pth.replace('\\', '/').split('/')[:-1]): return True
    return False


def _guard_log(media, why):
    msg = '[xmp_sidecar] 拒絕在素材旁寫入（%s）：%s' % (why, media)
    print(msg, file=sys.stderr)
    lp = os.environ.get('EDITDESK_XMP_GUARD_LOG')
    if lp:
        try:
            with open(lp, 'a', encoding='utf-8') as fh: fh.write(msg + '\n')
        except OSError: pass
    STATS['guard'] = STATS.get('guard', 0) + 1


def _no_side(media):
    """回 '' 可以寫素材旁；否則回原因（並記 log）。"""
    if protected(media): why = '受保護路徑 kacha_fixtures／test_media'
    elif test_mode(): why = '測試模式'
    else: return ''
    _guard_log(media, why); return why


def put(media, proj, updates, rec=None, drop=()):
    """把幾項分析寫進這支素材的 .xmp：updates＝{name: (ver, data)}；drop＝要刪掉的項目。回寫到的路徑（失敗回 ''）。
    先寫素材旁邊；資料夾不能寫＝寫專案快取並記下（提示一次）。資料沒變就不寫。合併在鎖裡做（同時有幾個分析程序寫同一支也不會互蓋）。
    rec：檔案內容剛被我們改過（embed）時傳舊的 rec，磁碟上那份指紋對不上，就用它的各項當底。"""
    fp = fp_cached(media, proj)
    if not fp: return ''
    cur = load(media, proj, fp)
    fallback = (rec or {}).get('sections') if (not cur and rec) else None
    _sec, changed = _merge((cur or {}).get('sections') if cur else fallback, updates, drop)
    side = sidecar_path(media)
    sdir = os.path.dirname(os.path.abspath(side))
    if not changed and cur and (cur.get('loc') == 'side' or not os.access(sdir, os.W_OK)):
        return cur.get('where', '')
    blocked = _no_side(media)
    try:
        if blocked: raise PermissionError(errno.EACCES, blocked)       # 走既有退路：寫專案快取（不提示唯讀）
        wrote, before = _write_locked(side, media, proj, fp, updates, drop, fallback)
        if wrote: STATS['write'] += 1
        if before and before.get('loc') == 'cache':                    # 資料夾變可寫了：專案快取那份收掉
            try: os.remove(before['where'])
            except OSError: pass
        return side
    except OSError as e:
        ro = isinstance(e, PermissionError) or e.errno in RO_ERRNO
        if not proj: STATS['fail'] += 1; return ''
        cp = os.path.join(cache_dir(proj), fp['id'] + EXT)
        try:
            os.makedirs(os.path.dirname(cp), exist_ok=True)
            wrote, _b = _write_locked(cp, media, proj, fp, updates, drop, fallback)
            if wrote: STATS['write_cache'] += 1
            if ro and not blocked: _note_ro(proj, sdir)
            return cp
        except OSError:
            STATS['fail'] += 1; return ''


def count_log(script, **counts):
    """測試用：環境變數 EDITDESK_ANALYSIS_LOG＝檔案路徑時，每個分析腳本跑完附加一行 {script, 真的分析幾支, 從 .xmp 沿用幾支}（reeltest xmp 段量「重開不重跑」）。"""
    f = os.environ.get('EDITDESK_ANALYSIS_LOG')
    if not f: return
    try:
        with open(f, 'a', encoding='utf-8') as fh: fh.write(json.dumps(dict(counts, script=script, at=time.time()), ensure_ascii=False) + '\n')
    except OSError: pass


# ---------- 窗口型分析（VLM／說話偵測／語音）：同一支素材同一段時間的結果可重用 ----------
def _wkey(t, dur):
    return '%.3f/%.3f' % (round(float(t), 3), round(float(dur), 3))


def win_lookup(data):
    """section data {windows:[{t,dur,…}]} → {key: 那一筆}。"""
    out = {}
    for w in (data or {}).get('windows') or []:
        try: out[_wkey(w['t'], w['dur'])] = w
        except (KeyError, TypeError, ValueError): pass
    return out


def win_merge(data, items):
    """舊的 windows 加上（或取代）新的；依時間排序。"""
    m = win_lookup(data)
    for w in items: m[_wkey(w['t'], w['dur'])] = w
    return {'windows': sorted(m.values(), key=lambda w: (float(w['t']), float(w['dur'])))}


# ---------- 臉部特徵向量：只存 App 本機（以指紋為鍵），不進 .xmp ----------
def _app_dir():
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import common
        return common.app_dir()
    except Exception:
        return os.path.join(os.path.expanduser('~'), '.kacha')


def face_dir():
    return os.path.join(_app_dir(), 'analysis_cache', 'faces')


def face_store(fp, ekey, lcs, crops=None):
    """lcs＝[{emb:[128 維]}…]；crops＝[本機縮圖路徑或 ''…]（複製一份到 App 快取）。"""
    if not fp: return
    d = face_dir(); os.makedirs(d, exist_ok=True)
    cp = []
    for k, c in enumerate(crops or []):
        dst = ''
        if c and os.path.exists(c):
            dst = os.path.join(d, '%s_%d.jpg' % (fp['id'], k))
            try: shutil.copyfile(c, dst)
            except OSError: dst = ''
        cp.append(os.path.basename(dst) if dst else '')
    _atomic_text(os.path.join(d, fp['id'] + '.json'), json.dumps({'ekey': ekey, 'size': fp.get('size'), 'emb': [l.get('emb') for l in lcs], 'crops': cp}))


def face_load(fp, ekey):
    """回 {'emb':[…], 'crops':[完整路徑或 '']} 或 None（沒有／引擎不同）。"""
    if not fp: return None
    d = face_dir()
    try:
        with open(os.path.join(d, fp['id'] + '.json'), encoding='utf-8') as fh: j = json.load(fh)
    except Exception: return None
    if j.get('ekey') != ekey or j.get('size') != fp.get('size'): return None
    return {'emb': j.get('emb') or [], 'crops': [os.path.join(d, c) if c else '' for c in (j.get('crops') or [])]}


def face_forget(fp=None):
    """刪本機臉部特徵（給隱私說明「如何刪除」用）：fp＝None 全刪。回刪掉幾個檔。"""
    d = face_dir(); n = 0
    if not os.path.isdir(d): return 0
    for f in os.listdir(d):
        if fp is None or f.startswith(fp['id']):
            try: os.remove(os.path.join(d, f)); n += 1
            except OSError: pass
    return n


# ---------- 寫入檔案內部（專案設定 media.xmp_embed，預設關） ----------
PHOTO_EXT = {'.jpg', '.jpeg', '.png', '.tif', '.tiff', '.heic', '.heif', '.webp'}
MP4_EXT = {'.mp4', '.mov', '.m4v', '.3gp'}


def _boxes(path, size):
    """MP4／MOV 頂層盒子 [(offset, size, type)]；結構壞掉丟 ValueError。"""
    out, off = [], 0
    with open(path, 'rb') as fh:
        while off < size:
            fh.seek(off); h = fh.read(16)
            if len(h) < 8: raise ValueError('檔尾不完整')
            n = int.from_bytes(h[:4], 'big'); typ = h[4:8]
            if n == 1:
                if len(h) < 16: raise ValueError('大盒子表頭不完整')
                n = int.from_bytes(h[8:16], 'big')
            elif n == 0:
                n = size - off
                out.append((off, n, typ, True)); break
            if n < 8 or off + n > size: raise ValueError('盒子長度不合理')
            uid = b''
            if typ == b'uuid':
                fh.seek(off + (16 if int.from_bytes(h[:4], 'big') == 1 else 8)); uid = fh.read(16)
            out.append((off, n, typ + (b':' + uid if uid else b''), False))
            off += n
    return out


def _mp4_plan(path):
    """能不能不重寫整支就把 XMP 放進去：回 (mode, off, room) 或丟 ValueError(原因)。
    mode 'append'＝檔尾加一個頂層 uuid 盒（不動任何既有位移，moov 在頭或在尾都安全）；'replace'＝原本最後一個盒子就是 XMP，截掉重寫；
    'inplace'＝中間已有 XMP 盒（＋緊接的 free）夠大，原地覆寫（不足的用空白補）。"""
    size = os.path.getsize(path)
    bx = _boxes(path, size)
    if not any(b[2][:4] == b'moov' for b in bx): raise ValueError('沒有 moov')
    if bx[-1][3]: raise ValueError('最後一個盒子長度＝0（寫到檔尾），不能附加')
    xi = [i for i, b in enumerate(bx) if b[2] == b'uuid:' + XMP_UUID]
    if not xi: return ('append', size, 0)
    if len(xi) > 1: raise ValueError('已有多個 XMP 盒')
    i = xi[0]
    if i == len(bx) - 1: return ('replace', bx[i][0], 0)
    room = bx[i][1] + (bx[i + 1][1] if bx[i + 1][2][:4] == b'free' else 0)
    return ('inplace', bx[i][0], room)


def _uuid_box(payload, room=0):
    n = 8 + 16 + len(payload)
    if room and room > n:
        pad = room - n
        if pad >= 8: return n.to_bytes(4, 'big') + b'uuid' + XMP_UUID + payload + pad.to_bytes(4, 'big') + b'free' + b' ' * (pad - 8)
        payload = payload + b' ' * pad; n = room
    return n.to_bytes(4, 'big') + b'uuid' + XMP_UUID + payload


def _clone(src, dst):
    """APFS clone（不多佔空間、瞬間完成）；不能 clone 就回 False（不做整支複製）。"""
    if sys.platform != 'darwin': return False
    try:
        r = subprocess.run(['/bin/cp', '-c', src, dst], capture_output=True, timeout=60)
        return r.returncode == 0 and os.path.getsize(dst) == os.path.getsize(src)
    except Exception:
        return False


def _exiftool():
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import common
        t = common.load_tools().get('exiftool')
        if t and os.path.exists(os.path.expanduser(t)): return os.path.expanduser(t)
    except Exception: pass
    return shutil.which('exiftool') or ('/opt/homebrew/bin/exiftool' if os.path.exists('/opt/homebrew/bin/exiftool') else '')


def _verify_video(path, FP):
    try:
        r = subprocess.run([FP or 'ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', path], capture_output=True, timeout=60)
        return r.returncode == 0 and float(r.stdout.strip() or 0) > 0
    except Exception:
        return False


def embed(media, proj, rec=None, ffprobe=None):
    """把簡短標籤寫進檔案本身（先寫暫存、驗證完整再取代；保留原修改時間）。回 {ok, skip?, why?}，結果記在 .xmp 的 embed 項。
    影片（mp4／mov）：頂層加／換 XMP uuid 盒，不搬 mdat、不改 moov，只在能「附加或原地覆寫」時做；暫存＝APFS clone（不能 clone＝跳過，不整支複製）。
    照片：exiftool 寫 XMP-dc（沒有 exiftool＝跳過）。寫完檔案內容變了 → 重算指紋、把 .xmp 的指紋更新（分析結果沿用）。"""
    if _no_side(media): return {'ok': False, 'skip': True, 'why': 'guard'}
    rec = rec or load(media, proj)
    if not rec: return {'ok': False, 'skip': True, 'why': 'no-xmp'}
    sm = summary_of(rec.get('sections') or {})
    sig = hashlib.sha1(json.dumps([sm['subject'], sm['description']], ensure_ascii=False).encode()).hexdigest()[:12]
    old = ((rec.get('sections') or {}).get('embed') or {}).get('data') or {}
    if old.get('sig') == sig and old.get('ok'): return {'ok': True, 'skip': True, 'why': LOG_TX['embedSame']}
    if not sm['subject'] and not sm['description']: return {'ok': False, 'skip': True, 'why': 'empty'}
    ext = os.path.splitext(media)[1].lower()
    st0 = os.stat(media)
    d, b = os.path.split(os.path.abspath(media)); tmp = os.path.join(d, '.%s.kacha.tmp' % b)
    res = {'ok': False}
    try:
        if ext in MP4_EXT:
            try: mode, off, room = _mp4_plan(media)
            except ValueError as e: raise _Skip(LOG_TX['embedBoxes'].replace('{why}', str(e)))
            pkt = build_packet(rec, short=True).encode('utf-8')
            box = _uuid_box(pkt, room if mode == 'inplace' else 0)
            if mode == 'inplace' and len(box) > room: raise _Skip(LOG_TX['embedBoxes'].replace('{why}', '原有 XMP 空間不夠'))
            if os.path.exists(tmp): os.remove(tmp)
            if not _clone(media, tmp): raise _Skip(LOG_TX['embedClone'])
            with open(tmp, 'r+b') as fh:
                fh.seek(off)
                fh.write(box)
                if mode in ('append', 'replace'): fh.truncate(off + len(box))
                fh.flush(); os.fsync(fh.fileno())
            if not _verify_video(tmp, ffprobe) or _mp4_plan(tmp)[0] == 'append':   # 驗證：ffprobe 讀得到長度、XMP 盒真的在
                raise _Skip(LOG_TX['embedVerify'])
            res = {'ok': True, 'mode': mode}
        elif ext in PHOTO_EXT:
            et = _exiftool()
            if not et: raise _Skip(LOG_TX['embedNoTool'])
            if os.path.exists(tmp): os.remove(tmp)
            if not _clone(media, tmp): shutil.copyfile(media, tmp)          # 照片小：不能 clone 就整張複製
            args = [et, '-q', '-overwrite_original', '-m', '-charset', 'filename=utf8']   # 清單型欄位：多個 -Subject=值＝整個換成這幾個
            args += ['-XMP-dc:Subject=%s' % s for s in sm['subject']] or ['-XMP-dc:Subject=']
            if sm['description']: args.append('-XMP-dc:Description=%s' % sm['description'])
            r = subprocess.run(args + [tmp], capture_output=True, timeout=60)
            if r.returncode != 0: raise _Skip('exiftool：%s' % r.stderr.decode('utf-8', 'replace')[:200])
            chk = subprocess.run([et, '-j', '-XMP-dc:Subject', tmp], capture_output=True, timeout=60)
            try: got = json.loads(chk.stdout.decode('utf-8'))[0].get('Subject')
            except Exception: got = None
            got = got if isinstance(got, list) else ([got] if got else [])
            if [str(x) for x in got] != [str(x) for x in sm['subject']]: raise _Skip(LOG_TX['embedVerify'])
            res = {'ok': True, 'mode': 'exiftool'}
        else:
            raise _Skip(LOG_TX['embedKind'])
        os.utime(tmp, ns=(st0.st_atime_ns, st0.st_mtime_ns))             # 保留原修改時間（其他快取、剪輯軟體少看到「檔案變了」）
        os.replace(tmp, media)
    except _Skip as e:
        res = {'ok': False, 'skip': True, 'why': str(e)}
    except OSError as e:
        res = {'ok': False, 'skip': True, 'why': str(e)[:200]}
    finally:
        if os.path.exists(tmp):
            try: os.remove(tmp)
            except OSError: pass
    _FP_MEMO.pop(os.path.normcase(os.path.abspath(media)), None)
    new_fp = fingerprint(media)
    rec2 = dict(rec); rec2['fp'] = new_fp
    put(media, proj, {'embed': ('1', {'ok': res['ok'], 'sig': sig if res['ok'] else '', 'why': res.get('why', ''), 'mode': res.get('mode', ''), 'at': _now()})},
        rec=None if not res['ok'] else _rekey(rec, new_fp))
    return res


def _rekey(rec, fp):
    r = dict(rec); r['fp'] = fp; r['loc'] = rec.get('loc'); return r


class _Skip(Exception):
    pass
