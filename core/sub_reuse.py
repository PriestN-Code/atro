"""字幕版面：沿用「以前分析過」的訪談字幕（subui2，2026-12-03 作者）。
  python -I core/sub_reuse.py --project <字幕專案> --find <候選.json>        候選＝["<訪談專案資料夾>" 或 "<附檔 .atrosub>", …]
  python -I core/sub_reuse.py --project <字幕專案> --analyze <來源>          比對＋只聽寫對不上的段落 → captions/match/result.json（不改字幕）
  python -I core/sub_reuse.py --project <字幕專案> --apply <請求.json>       請求＝{who:{k: 說話人}}（比對畫面上手動指定的）
  python -I core/sub_reuse.py --project <字幕專案> --undo                    復原最近一次套用（套用後改過的東西另存快照，可再換回來）
  python -I core/sub_reuse.py --project <字幕專案> --swap <快照編號>           換回某份快照（App 的 ⌘Z／⇧⌘Z；套用與改說話人都回傳編號）
  python -I core/sub_reuse.py --project <字幕專案> --speaker <請求.json>     套用後改單條說話人＝{toks:[[a,b,字]], from, to}
  python -I core/sub_reuse.py --project <訪談專案> --pack [輸出.atrosub]     匯出「分析附檔」（不含影音）
  python -I core/sub_reuse.py --project <字幕專案> --relink-check <新檔>     來源搬家／改名：聲音指紋判斷是不是同一支（same、score）
  python -I core/sub_reuse.py --project <字幕專案> --relink <新檔> [--force]  改寫專案裡所有指向舊來源的地方（先備份 project.json.bak）；不是同一支要 --force
  python -I core/sub_reuse.py --project <字幕專案> --merge <請求.json>       B6：同一支片的附檔差異，只套勾選的＝{batch, picks:[{k, take?, text?}]}
最後一行印 JSON（{ok…} 或 {error: 代碼, msg}；畫面用 prev.sub.reuse.err.<代碼> 三語顯示）。

比對方法（聲音指紋，不看檔名、路徑、時間碼）：
  1 指紋＝主聲音每 20ms 的音量包絡（訪談專案本來就有 talk/lv_main.json；附檔帶同一份）。FCP 剪過、換檔名、重新編碼、整體音量改變都不影響形狀。
  2 錨點：新片每 4 秒取 8 秒視窗，跟舊聲音整條做正規化互相關（NCC≥0.80 且比第二名高 0.05 以上才算）；短段落再用 3 秒視窗補一次（門檻 0.90）。
     每個錨點＝一個「舊時間 − 新時間」的位移。可以搬順序（不要求單調）。
  3 切段：每 20ms 在「某個位移」或「新內容」之間用動態規劃挑（逐格差＝|新 − (舊＋該段音量差)|，新內容固定 5 dB，換狀態有代價）→ 剪接點精確到約 0.2 秒。
     整段互相關 <0.70 的降成「新內容」。
  3b 被剪接點切成半句的舊字幕、旁邊就是要重聽的段落 → 整句併進聽寫範圍重聽（不拼「新聽寫半句＋舊字幕半句」），差異畫面標「剪接點，請聽一下」
  4 說話人只跟著聲音位置走：新片這段＝舊錄音的哪一段 → 那段時間舊字幕是誰講的就是誰（含改過的字）。沒有任何猜測：
     對不到舊聲音的段落（廣告、補錄、整段蓋掉聲音）只聽寫那幾段，說話人一律標「待確認」；整段相似度偏低（<0.85）的也標「待確認」（附建議人選）。
"""
import base64, datetime as dt, gzip, json, os, re, shutil, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common, caption_style

FR = 0.02                      # 一格 20ms
FLOOR = -60.0
WIN, HOP, PEAK, MARGIN = 400, 200, 0.80, 0.05          # 8 秒視窗、每 4 秒
SWIN, SHOP, SPEAK, SMARGIN = 150, 50, 0.90, 0.08       # 短段補抓：3 秒視窗
NEWCOST, SWITCH, MISS = 5.0, 120.0, 20.0               # 動態規劃：新內容的固定代價（dB）、換狀態代價、舊聲音範圍外
SEG_OK, SEG_MIN = 0.85, 0.70                           # 整段相似度：≥SEG_OK 直接沿用；SEG_MIN～SEG_OK 標待確認；更低＝新內容
ATRO_EXT = '.atrosub'
MSG = {'nosrc': '找不到來源（專案或附檔）', 'badsrc': '這份來源讀不出舊字幕或聲音指紋', 'noaudio': '讀不到這支影片的聲音', 'nomatch': '這支影片跟這份舊分析對不起來',
       'nores': '找不到比對結果，請重新比對', 'noundo': '沒有可復原的套用', 'asr': '新段落聽寫失敗', 'build': '字幕重產失敗', 'nocap': '這個專案還沒有字幕，沒有東西可以匯出', 'notsub': '這不是字幕版面的專案', 'different': '這支跟原本的影片聲音對不起來'}


class Err(Exception):
    def __init__(self, code, detail=''): super().__init__(code); self.code = code; self.detail = detail


def J(p, d=None):
    try: return common.load_json(p)
    except Exception: return d


def S(p, o): common.save_json(p, o, ensure_ascii=False, indent=1)


def say(*a): print(*a, flush=True)


def pending_name(): return os.environ.get('EDITDESK_PENDING') or '待確認'


def safe(n): return re.sub(r'[\\/:*?"<>|]+', '_', str(n)).strip(' .') or 'speaker'


# ---------- 指紋 ----------
def envelope(proj, spec=None):
    """這個專案主聲音的 20ms 包絡（talk/lv_main.json，沒有就算並存起來）"""
    spec = spec or common.load_spec(proj)
    T = os.path.join(proj, 'talk'); os.makedirs(T, exist_ok=True)
    mix = common.main_audio(spec, proj)
    p = os.path.join(T, 'lv_main.json')
    if not mix or not os.path.exists(mix):
        v = J(p)
        if v: return v
        raise Err('noaudio')
    ch = common.main_channel(spec, mix)                              # 聲道要照「實際讀的那支檔」問：mix 是取好聲道的對齊檔時不能再取一次（主混音＝多聲道檔的第 3 軌以後會讀到不存在的聲道＝整段靜音，還蓋掉共用的 lv_main.json）
    ff = common.load_tools().get('ffmpeg', 'ffmpeg')
    v = common.cached_levels(p, mix, lambda: common.track_levels(mix, ch, None, ff, 0.0, None), common.lv_extra(ch, None))
    if not v: raise Err('noaudio')
    return v


def pack_env(v): return base64.b64encode(bytes(max(0, min(255, int(round((max(-90.0, min(0.0, x)) + 90) * 2.8)))) for x in v)).decode('ascii')


def unpack_env(s): return [b / 2.8 - 90 for b in base64.b64decode(s)]


# ---------- 舊分析（訪談專案或附檔）----------
def mark_kept(proj, cues):
    """使用者手動改過的詞（逐字稿的 kept，common.kept_words）→ 字幕條 wk 的第 4 欄放 1：沿用到新片、打包成附檔時一起帶走，重產不會又被轉換"""
    T = os.path.join(proj, 'talk'); K = set()
    for who in {c['who'] for c in cues}:
        for g in J(os.path.join(T, 'transcript_%s.json' % who), []) or []:
            if isinstance(g, dict) and g.get('kept'): K |= {(who, int(round(float(g['w'][k][0]) * 1000))) for k in common.kept_words(g)}
    for c in cues if K else []: c['wk'] = [list(w[:3]) + [1] if (c['who'], int(round(float(w[0]) * 1000))) in K else w for w in c['wk']]
    return cues


def old_cues(proj):
    """訪談專案的字幕母版（含剪掉的、改過的字、手動時間），SRT 直接改過的字以 SRT 為準。只讀，不寫任何東西。"""
    C = os.path.join(proj, 'captions')
    master = J(os.path.join(C, 'captions_master.json')); cues = J(os.path.join(C, 'captions_cues.json'))
    if master is None and cues is None: return []
    srt = caption_style.read_srt(os.path.join(C, 'captions.srt'))
    by = {}
    if cues and srt is not None and len(srt) == len(cues):
        for x, c in zip(srt, cues): by[c.get('i')] = x['lines']
    out = []
    for m in (master if master is not None else cues):
        if not m.get('wk'): continue
        lines = m.get('lines') or [''.join(w[2] for w in m['wk'])]
        o = m.get('out') or ([m.get('i')] if master is None else [])
        if len(o) == 1 and not m.get('cut') and by.get(o[0]): lines = by[o[0]]
        out.append({'who': str((m.get('who') or [''])[0]), 's': float(m.get('r0', m['wk'][0][0])), 'e': float(m.get('r1', m['wk'][-1][1])), 'text': ''.join(lines), 'wk': m['wk']})
        if m.get('tm'): out[-1]['tm'] = True              # 舊專案手動調過時間的條（沿用後不套最短顯示）
    out.sort(key=lambda c: (c['s'], c['e']))
    return mark_kept(proj, out)


PENDING_NAMES = ('待確認', 'Unconfirmed', '要確認')   # 三語「待確認」：它不是一位說話人，沿用時一律當成沒有說話人


def unpend(src, pend=''):
    """舊分析裡還沒確認的句子（待確認）→ who 空白；說話人名單拿掉它、不重複"""
    P = set(PENDING_NAMES) | {pend or '', pending_name()}
    for c in src['cues']:
        if c.get('who') in P: c['who'] = ''
    src['speakers'] = list(dict.fromkeys(n for n in src['speakers'] if n and n not in P))
    return src


def load_source(path, light=False):
    """→ {kind:'project'|'file', path, name, date, speakers, env, cues}。light＝只要指紋與摘要。"""
    path = os.path.abspath(path)
    if os.path.isfile(path) and path.lower().endswith(ATRO_EXT):
        try:
            with gzip.open(path, 'rt', encoding='utf-8') as f: d = json.load(f)
            assert d.get('format') == 'atro-sub-analysis'
            return unpend({'kind': 'file', 'path': path, 'name': d.get('name') or os.path.basename(path), 'date': d.get('date') or '', 'speakers': d.get('speakers') or [], 'env': unpack_env(d['env']), 'cues': d.get('cues') or []}, d.get('pending'))
        except Exception as e: raise Err('badsrc', str(e))
    if not os.path.isfile(os.path.join(path, 'project.json')): raise Err('nosrc', path)
    spec = J(os.path.join(path, 'project.json'), {})
    env = J(os.path.join(path, 'talk', 'lv_main.json')); cues = old_cues(path)
    if not env or not cues: raise Err('badsrc', path)
    sp = [str(x.get('name')) for x in (spec.get('podcast') or {}).get('speakers', [])]
    used = [n for n in sp if any(c['who'] == n for c in cues)] or sorted({c['who'] for c in cues})
    name = os.path.basename(os.path.normpath(path))
    d8 = name[:8] if name[:8].isdigit() else ''
    date = '%s-%s-%s' % (d8[:4], d8[4:6], d8[6:]) if d8 else dt.date.fromtimestamp(os.path.getmtime(os.path.join(path, 'project.json'))).isoformat()
    return unpend({'kind': 'project', 'path': path, 'name': name.split('_', 1)[1] if d8 and '_' in name else name, 'date': date, 'speakers': used, 'env': env, 'cues': cues}, ((spec.get('sub') or {}).get('match') or {}).get('pending'))


def delivered_cues(proj):
    """附檔只帶「交付版」字幕（目前時間軸上看得到的條與字）：訪談裡剪掉的話不會跟著交給外包。"""
    C = os.path.join(proj, 'captions'); cues = J(os.path.join(C, 'captions_cues.json')) or []
    srt = caption_style.read_srt(os.path.join(C, 'captions.srt'))
    if srt is not None and len(srt) == len(cues):
        for x, c in zip(srt, cues): c['lines'] = x['lines'] or c.get('lines')
    out = [{'who': str((c.get('who') or [''])[0]), 's': float(c.get('r0', c['wk'][0][0])), 'e': float(c.get('r1', c['wk'][-1][1])), 'text': ''.join(c.get('lines') or []), 'wk': c['wk']} for c in cues if c.get('wk')]
    return sorted(mark_kept(proj, out), key=lambda c: (c['s'], c['e']))


def pack(proj, out=None):
    src = load_source(proj); src['cues'] = delivered_cues(proj); unpend(src, (((J(os.path.join(proj, 'project.json'), {}).get('sub') or {}).get('match')) or {}).get('pending'))
    if not src['cues']: raise Err('nocap')
    if out is None:
        out = os.path.join(proj, 'exports', safe(src['name']) + ATRO_EXT)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    d = {'format': 'atro-sub-analysis', 'v': 1, 'name': src['name'], 'date': src['date'], 'speakers': src['speakers'], 'env': pack_env(src['env']),
         'cues': [{'who': c['who'], 's': round(c['s'], 3), 'e': round(c['e'], 3), 'text': c['text'], 'wk': c['wk']} for c in src['cues']]}
    tmp = out + '.tmp'
    with gzip.open(tmp, 'wt', encoding='utf-8') as f: json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, out)
    return {'ok': True, 'out': out.replace('\\', '/'), 'n': len(d['cues']), 'speakers': d['speakers'], 'kb': os.path.getsize(out) // 1024}


# ---------- 比對 ----------
class Finder:
    """舊包絡上的正規化互相關（FFT）"""
    def __init__(self, old):
        import numpy as np
        self.np = np; self.o = np.maximum(np.asarray(old, np.float64), FLOOR); self.n = len(self.o)
        self.c1 = np.concatenate([[0.0], np.cumsum(self.o)]); self.c2 = np.concatenate([[0.0], np.cumsum(self.o * self.o)])
        self.nfft = 1 << int(np.ceil(np.log2(self.n + 4096))); self.F = np.fft.rfft(self.o, self.nfft); self._sd = {}

    def ncc(self, w):
        np = self.np; m = len(w)
        if m > self.n: return None
        w = w - w.mean(); sw = w.std()
        if sw < 2.0: return None                       # 幾乎沒有起伏（靜音／平的聲音）：沒有指紋可比
        if m not in self._sd:
            mean = (self.c1[m:] - self.c1[:-m]) / m; var = (self.c2[m:] - self.c2[:-m]) / m - mean * mean
            self._sd[m] = np.sqrt(np.maximum(var, 1.0))
        num = np.fft.irfft(self.F * np.conj(np.fft.rfft(w, self.nfft)), self.nfft)[: self.n - m + 1]
        return num / (m * sw * self._sd[m])

    def best(self, w):
        r = self.ncc(w)
        if r is None: return None
        np = self.np; k = int(np.argmax(r)); p = float(r[k]); r2 = r.copy(); r2[max(0, k - 100): k + 101] = -1
        return k, p, p - float(r2.max()) if len(r2) else p


def feat(env):
    import numpy as np
    return np.maximum(np.asarray(env, np.float64), FLOOR)


def quick_score(new_f, finder, n=16):
    """取樣 n 個視窗，回 (對上的比例, 對上的個數, 取樣數)"""
    L = len(new_f); m = min(WIN, L)
    if m < SWIN: return 0.0, 0, 0
    pos = sorted({int(round(i * (L - m) / max(1, n - 1))) for i in range(n)})
    hit = tried = 0
    for p in pos:
        b = finder.best(new_f[p:p + m])
        if b is None: continue
        tried += 1
        if b[1] >= 0.85: hit += 1
    return (hit / tried if tried else 0.0), hit, tried


def find(proj, cands):
    new = feat(envelope(proj)); found = []; seen = set()
    me = os.path.normcase(os.path.abspath(proj))
    for p in cands:
        k = os.path.normcase(os.path.abspath(p))
        if k in seen or k == me: continue
        seen.add(k)
        try: src = load_source(p)
        except Err: continue
        sc, hit, tried = quick_score(new, Finder(src['env']))
        if hit >= 2 and sc >= 0.2 or (tried and tried <= 3 and hit == tried):
            found.append({'path': src['path'].replace('\\', '/'), 'kind': src['kind'], 'name': src['name'], 'date': src['date'], 'speakers': src['speakers'], 'score': round(sc, 3), 'n': len(src['cues'])})
    found.sort(key=lambda x: (-round(x['score'], 1), -len(x['speakers']), x['kind'] != 'project', x['date']), reverse=False)
    return {'ok': True, 'found': found[:3], 'tried': len(seen)}


def align_env(new_env, old_env):
    """→ [{a, b（新片秒）, off（舊 = 新 + off 秒；None＝新內容）, score}]，把整條新片切完"""
    import numpy as np
    new = feat(new_env); F = Finder(old_env); old = F.o; L = len(new)
    anchors = []                                        # (新起點格, 位移格, 分數, 視窗長)
    def scan(win, hop, peak, margin, mask=None):
        if L < win: return
        pos = list(range(0, L - win + 1, hop))
        if pos[-1] != L - win: pos.append(L - win)
        for p in pos:
            if mask is not None and mask[p:p + win].mean() < 0.4: continue
            b = F.best(new[p:p + win])
            if b and b[1] >= peak and b[2] >= margin: anchors.append((p, b[0] - p, b[1], win))
    scan(WIN if L >= WIN else max(SWIN, L), HOP, PEAK, MARGIN)

    def candidates():
        groups = []
        for p, d, s, w in sorted(anchors, key=lambda x: x[1]):
            if groups and d - groups[-1][-1][1] <= 3: groups[-1].append((p, d, s, w))
            else: groups.append([(p, d, s, w)])
        out = []
        for g in groups:
            if len(g) >= 2 or max(x[2] for x in g) >= 0.90:
                d = int(round(float(np.median([x[1] for x in g])))); out.append((d, g))
        return out

    def segment(C):
        K = len(C)
        if not K: return [{'a': 0.0, 'b': L * FR, 'off': None, 'score': 0.0}]
        cost = np.full((K + 1, L), NEWCOST, np.float32); gains = []
        ker = np.ones(25) / 25
        for i, (d, g) in enumerate(C):
            diffs = []
            for p, _d, _s, w in g:
                a, b = max(0, p, -d), min(L, p + w, F.n - d)
                if b > a: diffs.append(new[a:b] - old[a + d:b + d])
            gain = float(np.median(np.concatenate(diffs))) if diffs else 0.0; gains.append(gain)
            r = np.full(L, MISS); a, b = max(0, -d), min(L, F.n - d)
            if b > a: r[a:b] = np.minimum(np.abs(new[a:b] - np.maximum(old[a + d:b + d] + gain, FLOOR)), MISS)
            cost[i] = np.convolve(r, ker, 'same')
        S_ = cost[:, 0].astype(np.float64); back = np.zeros((K + 1, L), np.int32)
        idx = np.arange(K + 1)
        for t in range(1, L):
            j = int(np.argmin(S_)); sw = S_[j] + SWITCH
            stay = S_ <= sw
            back[:, t] = np.where(stay, idx, j)
            S_ = np.where(stay, S_, sw) + cost[:, t]
        path = np.zeros(L, np.int32); path[-1] = int(np.argmin(S_))
        for t in range(L - 1, 0, -1): path[t - 1] = back[path[t], t]
        segs = []; a = 0
        for t in range(1, L + 1):
            if t == L or path[t] != path[a]:
                i = int(path[a]); seg = {'a': a * FR, 'b': t * FR, 'off': None, 'score': 0.0}
                if i < K:
                    d = C[i][0]; x0, x1 = max(a, -d), min(t, F.n - d)
                    if x1 - x0 >= 25:
                        x, y = new[x0:x1], old[x0 + d:x1 + d]
                        sc = float(np.corrcoef(x, y)[0, 1]) if x.std() > 0.5 and y.std() > 0.5 else (1.0 if np.abs(x - y - gains[i]).mean() < 3 else 0.0)
                        if sc >= SEG_MIN: seg.update(off=d * FR, score=round(sc, 3))
                segs.append(seg); a = t
        return segs

    segs = segment(candidates())
    gaps = np.zeros(L)                                   # 第二輪：還沒對上的地方用短視窗再找一次
    for s in segs:
        if s['off'] is None and s['b'] - s['a'] >= 2.0: gaps[int(s['a'] / FR):int(s['b'] / FR)] = 1
    if gaps.any():
        n0 = len(anchors); scan(SWIN, SHOP, SPEAK, SMARGIN, gaps)
        if len(anchors) > n0: segs = segment(candidates())
    merged = []
    for s in segs:
        if merged and merged[-1]['off'] is None and s['off'] is None: merged[-1]['b'] = s['b']
        else: merged.append(dict(s))
    return merged


def uncovered(segs, env, items, min_gap=2.0, min_sound=1.2):
    """聲音對得上、有人聲、卻沒有任何舊字幕的空檔（FCP 把剪掉的話拉回來、附檔沒帶的內容、舊字幕漏掉的）→ 也要聽寫"""
    out = []
    for s in segs:
        if s['off'] is None: continue
        t = s['a']
        for c in sorted((c for c in items if c['e'] > s['a'] and c['s'] < s['b']), key=lambda c: c['s']) + [{'s': s['b'], 'e': s['b']}]:
            if c['s'] - t >= min_gap:
                i, j = int(t / FR), min(len(env), int(c['s'] / FR))
                if sum(1 for x in env[i:j] if x > -40) * FR >= min_sound: out.append([round(t, 2), round(c['s'], 2)])
            t = max(t, c['e'])
    return out


def new_ranges(segs, env, min_s=0.6):
    """要重新聽寫的範圍＝對不上、而且有聲音的段落（秒）"""
    out = []
    for s in segs:
        if s['off'] is not None or s['b'] - s['a'] < min_s: continue
        i, j = int(s['a'] / FR), min(len(env), int(s['b'] / FR))
        if sum(1 for x in env[i:j] if x > -45) * FR < 0.4: continue
        out.append([round(s['a'], 2), round(s['b'], 2)])
    return out


def reuse_items(segs, cues):
    """舊字幕照聲音位置搬到新片 → [{s, e, who, text, wk（新片時間）, st:'same'|'moved'|'part'|'weak', old:[舊起, 舊迄]}]，另回沒用到的舊字幕"""
    items = []; used = set()
    for sg in segs:
        if sg['off'] is None: continue
        off = sg['off']; lo, hi = sg['a'] + off, sg['b'] + off
        for k, c in enumerate(cues):
            if c['s'] > hi + 5: break
            if c['e'] < lo - 5: continue
            inside = [w for w in c['wk'] if lo - 0.08 <= (w[0] + w[1]) / 2 < hi + 0.08]
            if not inside: continue
            whole = len(inside) == len(c['wk'])
            text = c['text'] if whole else ''.join(w[2] for w in inside).strip()
            if not text: continue
            used.add(k)
            s = (c['s'] if inside[0] is c['wk'][0] else inside[0][0]) - off; e = (c['e'] if inside[-1] is c['wk'][-1] else inside[-1][1]) - off
            s, e = max(sg['a'], s), min(sg['b'], e)
            if e - s < 0.2: e = s + 0.2
            clip = lambda t: round(min(sg['b'], max(sg['a'], t - off)), 3)      # 詞時間夾在這一段裡（舊字幕起點可能被「不重疊」往後推過詞，不能拿它夾）
            wk = [[clip(w[0]), clip(w[1])] + list(w[2:]) for w in inside]
            if whole and ''.join(w[2] for w in wk) != text: wk = retext(wk, text)
            st = 'weak' if sg['score'] < SEG_OK else 'part' if not whole else 'same' if abs(off) < 0.1 else 'moved'
            it = {'s': round(s, 3), 'e': round(e, 3), 'who': c['who'], 'text': text, 'wk': wk, 'st': st, 'old': [round(c['s'], 3), round(c['e'], 3)], 'full': c['text']}
            if c.get('tm'): it['tm'] = True
            if not whole: it['cut'] = [n for n, x in (('head', inside[0] is not c['wk'][0]), ('tail', inside[-1] is not c['wk'][-1])) if x]   # 被剪接點切掉的是哪一頭
            items.append(it)
    removed = [{'who': c['who'], 's': round(c['s'], 3), 'text': c['text']} for k, c in enumerate(cues) if k not in used]
    return items, removed


def retext(wk, text):
    """SRT 上直接改過的字（跟詞對不上）→ 把新字依位置分回詞（時間不動）。改過的詞第 4 欄放 1（同 mark_kept）"""
    import difflib
    old = ''.join(w[2] for w in wk); owner = [i for i, w in enumerate(wk) for _ in w[2]]; res = [''] * len(wk)
    if not owner: return [[wk[0][0], wk[-1][1], text]]
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old, text, autojunk=False).get_opcodes():
        if tag == 'equal':
            for k in range(i2 - i1): res[owner[i1 + k]] += text[j1 + k]
        elif tag == 'replace':
            for k in range(j2 - j1): res[owner[i1 + min(i2 - i1 - 1, k * (i2 - i1) // (j2 - j1))]] += text[j1 + k]
        elif tag == 'insert': res[owner[max(0, i1 - 1)]] += text[j1:j2]
    return [[w[0], w[1], t] + ([1] if t != w[2] else list(w[3:])) for w, t in zip(wk, res) if t]


def asr_ranges(proj, ranges):
    """只聽寫指定段落 → [{s,e,t,w}]。專案裡已經有整片聽寫（套用前的備份優先）就直接取用，不重跑。"""
    sp = (J(os.path.join(proj, 'project.json'), {}).get('podcast') or {}).get('speakers', [])
    orig = os.path.join(proj, 'captions', 'match', 'orig')
    if os.path.isdir(orig): full = J(os.path.join(orig, 'transcript_mix.json'))
    else: full = J(os.path.join(proj, 'talk', 'transcript_mix.json'))
    if not ranges: return [], False
    if full:
        out = []
        for a, b in ranges:
            for g in full:
                w = [x for x in g.get('w') or [] if a <= (x[0] + x[1]) / 2 < b]
                if w: out.append({'s': w[0][0], 'e': w[-1][1], 't': ''.join(x[2] for x in w), 'w': w})
        return out, False
    T = os.path.join(proj, 'captions', 'match'); os.makedirs(T, exist_ok=True)
    rp, op = os.path.join(T, 'ranges.json'), os.path.join(T, 'ranges_asr.json')
    S(rp, ranges)
    if os.path.exists(op): os.remove(op)
    py = common.load_tools().get('whisper', {}).get('python') or sys.executable
    r = subprocess.run([py, '-X', 'utf8', os.path.join(HERE, 'talk_transcribe_mix.py'), '--project', proj, '--ranges', rp, '--out', op])
    out = J(op)
    if r.returncode != 0 or out is None: raise Err('asr')
    return out, True


def new_items(segs):
    """新聽寫的段落 → 斷成一行一條（說話人＝待確認）"""
    out = []
    for g in segs:
        w = [[float(x[0]), float(x[1]), str(x[2])] for x in g.get('w') or [] if str(x[2]).strip()]
        if not w: continue
        parts, cur = [], [w[0]]
        for x in w[1:]:
            if x[0] - cur[-1][1] >= 0.6 or x[1] - cur[0][0] > 5.0: parts.append(cur); cur = []
            cur.append(x)
        parts.append(cur)
        for p in parts:
            toks = [x[2] for x in p]; gaps = [None] + [p[i][0] - p[i - 1][1] for i in range(1, len(p))]
            for a, b in caption_style.split_idx(toks, 32, gaps):
                q = p[a:b]; shown = [caption_style.strip_punct(x[2]) for x in q]; text = ''.join(shown).strip()
                if not text: continue
                wk = [[round(x[0], 3), round(x[1], 3), t] for x, t in zip(q, shown) if t]
                s, e = wk[0][0], max(wk[-1][1], wk[0][0] + 0.2)
                out.append({'s': s, 'e': round(e + 0.15, 3), 'who': '', 'text': text, 'wk': wk, 'st': 'new'})
    return out


SEAM_PAD = 1.0                 # 剪接點前後幾秒內的半句要跟旁邊的新聽寫併在一起重聽


def seam_merge(items, ranges):
    """subfixb B9：被剪接點切成半句的舊字幕（缺的那一頭 SEAM_PAD 秒內有要重新聽寫的段落）→ 不拿舊字硬切，聽寫範圍擴到整條，一次聽完整句。回（保留的舊條, 聽寫範圍, 併掉的半句）"""
    R = [list(r) for r in ranges]; keep, seams = [], []
    for c in items:
        hit = False
        for side in c.get('cut') or []:
            for r in R:
                if (side == 'head' and r[0] < c['s'] + 0.2 and c['s'] - r[1] <= SEAM_PAD) or (side == 'tail' and r[1] > c['e'] - 0.2 and r[0] - c['e'] <= SEAM_PAD):
                    a0, b0 = (c['wk'][0][0], c['wk'][-1][1]) if c.get('wk') else (c['s'], c['e'])   # 擴到詞的起訖就好：舊字幕的顯示起訖會蓋到前後句（聽進去會重複）
                    r[0] = min(r[0], a0); r[1] = max(r[1], b0); hit = True; break
        (seams if hit else keep).append(c)
    out = []
    for r in sorted(R):
        if out and r[0] <= out[-1][1]: out[-1][1] = max(out[-1][1], r[1])
        else: out.append(r)
    return keep, out, seams


def seam_mark(new, seams):
    """重聽出來蓋到原半句位置的條＝剪接點：差異畫面提示「請聽一下」、原半句的說話人當建議。重聽沒聽到任何字的半句放回去（不能讓整句不見）"""
    back = []
    for c in seams:
        a0, b0 = (c['wk'][0][0], c['wk'][-1][1]) if c.get('wk') else (c['s'], c['e'])
        hit = [n for n in new if min(n['wk'][-1][1] if n.get('wk') else n['e'], b0) - max(n['s'], a0) > 0.05]
        if not hit: back.append(c)
        hit.sort(key=lambda n: n['s'])
        for n in hit[1:]:                                  # 同一個半句重聽出好幾小段、幾乎相連（<0.5 秒）→ 併成一條
            h = hit[0]
            if n['s'] - h['wk'][-1][1] < 0.5 and len(h['text']) + len(n['text']) <= 16:
                h['text'] += n['text']; h['wk'] = h['wk'] + n['wk']; h['e'] = max(h['e'], n['e']); new.remove(n)
            else: break
        hit = [n for n in hit if n in new]
        for n in hit:
            ov = min(n['e'], c['e']) - max(n['s'], c['s'])
            if ov > n.get('_ov', 0): n.update(seam=True, who=c['who'], full=c['full'], _ov=ov)
    for n in new: n.pop('_ov', None)
    return back


def timeline(items, dur):
    """排序＋不重疊（一次一行）＋編號"""
    word0 = lambda c: c['wk'][0][0] if c.get('wk') else c['s']
    items.sort(key=lambda c: (word0(c), c['s']))
    for a, b in zip(items, items[1:]):
        if a['e'] > b['s'] - 0.001 and a.get('wk') and b.get('wk'):   # 舊字幕的起點比第一個詞早（舊版提早量）而蓋到前一句 → 先把它的起點收回到前一句最後一個詞之後（不超過自己的第一個詞），不要硬擠短前一句
            b['s'] = round(max(b['s'], min(word0(b), a['wk'][-1][1] + 0.02)), 3)
        if a['e'] > b['s'] - 0.001:
            if b['s'] - a['s'] >= 0.25: a['e'] = round(b['s'] - 0.02, 3)
            else:
                b['s'] = round(a['s'] + 0.25, 3); a['e'] = round(b['s'] - 0.02, 3); b['e'] = max(b['e'], round(b['s'] + 0.2, 3))
    caption_style.hold_min(items, lambda c: c.get('tm'), round(dur, 3) if dur else None)   # 短句最短顯示 0.7 秒（新片上重新排的時間都算新產生；舊專案手動調過的不動）
    for k, c in enumerate(items): c['k'] = k; c['e'] = min(c['e'], round(dur, 3)) if dur else c['e']
    return items


def analyze(proj, source):
    spec = common.load_spec(proj)
    if not spec.get('sub'): raise Err('notsub')
    say('@read'); src = load_source(source)
    say('@env'); env = envelope(proj, spec)
    say('@align'); segs = align_env(env, src['env'])
    matched = sum(s['b'] - s['a'] for s in segs if s['off'] is not None); dur = len(env) * FR
    if matched < min(8.0, dur * 0.3): raise Err('nomatch')
    if src['kind'] == 'file' and has_cues(proj) and same_film(segs, dur): return roundtrip(proj, src)   # B6：外包用附檔傳回＝逐條比對，不整份取代
    old, removed = reuse_items(segs, src['cues'])
    old, ranges, seams = seam_merge(old, sorted(new_ranges(segs, env) + uncovered(segs, env, old)))
    say('@plan %d %d' % (len(ranges), round(sum(b - a for a, b in ranges))))
    asr, ran = asr_ranges(proj, ranges)
    new = new_items(asr); old += seam_mark(new, seams)
    items = timeline(old + new, dur)
    for c in items:
        c['suggest'] = c['who']
        if c['st'] in ('weak', 'new'): c['who'] = ''           # 待確認：不猜
    st = {k: sum(1 for c in items if c['st'] == k) for k in ('same', 'moved', 'part', 'weak', 'new')}
    res = {'v': 1, 'source': {k: src[k] for k in ('kind', 'path', 'name', 'date', 'speakers')}, 'dur': round(dur, 3), 'segs': segs, 'items': items,
           'removed': removed_near(removed, segs), 'removed_all': len(removed), 'matched_s': round(matched, 1), 'new_s': round(sum(b - a for a, b in ranges), 1), 'asr_ran': ran, 'stats': st, 'pending': pending_name()}
    os.makedirs(os.path.join(proj, 'captions', 'match'), exist_ok=True); S(os.path.join(proj, 'captions', 'match', 'result.json'), res)
    return {'ok': True, 'n': len(items), 'stats': st, 'matched_s': res['matched_s'], 'new_s': res['new_s'], 'asr_ran': ran, 'removed': len(res['removed'])}


def removed_near(removed, segs, pad=45.0):
    """「新片裡沒有」只列出用到的舊段落前後 45 秒內的（整集 98 分只用 3 分鐘時，其餘幾千條不用列）"""
    R = [(s['a'] + s['off'] - pad, s['b'] + s['off'] + pad) for s in segs if s['off'] is not None]
    return [x for x in removed if any(a <= x['s'] <= b for a, b in R)][:300]


# ---------- 套用／復原 ----------
AUX = ('captions/breaks.json', 'captions/timing.json', 'captions/captions_master.json', 'captions/captions_cues.json', 'captions/captions.srt', 'captions/captions.ass', 'captions/captions_src.ass', 'talk/transcript_edits.json')


def snapshot(proj, dest):
    """目前的字幕狀態（專案檔＋逐字稿＋字幕）整份抄到 dest"""
    tmp = dest + '.tmp'; shutil.rmtree(tmp, ignore_errors=True); os.makedirs(tmp)
    shutil.copyfile(os.path.join(proj, 'project.json'), os.path.join(tmp, 'project.json'))
    T = os.path.join(proj, 'talk')
    for f in os.listdir(T):
        if f.startswith('transcript_') and f.endswith('.json'): shutil.copyfile(os.path.join(T, f), os.path.join(tmp, f))
    for rel in AUX:
        p = os.path.join(proj, rel)
        if os.path.exists(p): shutil.copyfile(p, os.path.join(tmp, os.path.basename(rel)))
    shutil.rmtree(dest, ignore_errors=True); os.rename(tmp, dest)
    return dest


def backup(proj):
    """第一次沿用套用前的樣子（整片聽寫從這裡取用）；已經有就不換。復原用的是 hist/ 裡每一步各自的快照"""
    orig = os.path.join(proj, 'captions', 'match', 'orig')
    return orig if os.path.isdir(orig) else snapshot(proj, orig)


# 復原快照：captions/match/hist/<編號>/。tag：apply＝某次套用前、unapply＝被復原掉的套用後、spk＝改說話人前後。
HIST_MAX = 40


def hist_dir(proj, sid=None):
    d = os.path.join(proj, 'captions', 'match', 'hist')
    return os.path.join(d, '%06d' % sid) if sid is not None else d


def hist_list(proj):
    """→ [(編號, tag)]，舊到新"""
    d = hist_dir(proj)
    if not os.path.isdir(d): return []
    out = []
    for n in sorted(os.listdir(d)):
        if n.isdigit(): out.append((int(n), (J(os.path.join(d, n, 'meta.json'), {}) or {}).get('tag', '')))
    return out


def hist_push(proj, tag):
    L = hist_list(proj); sid = (L[-1][0] + 1) if L else 1
    os.makedirs(hist_dir(proj), exist_ok=True); snapshot(proj, hist_dir(proj, sid)); S(os.path.join(hist_dir(proj, sid), 'meta.json'), {'tag': tag})
    for old, _ in L[:max(0, len(L) + 1 - HIST_MAX)]: shutil.rmtree(hist_dir(proj, old), ignore_errors=True)
    return sid


def can_undo(proj):
    """有沒有可以復原的套用（舊版只留 orig 的專案也算）"""
    if any(t in ('apply', 'merge') for _, t in hist_list(proj)): return True
    return os.path.isdir(os.path.join(proj, 'captions', 'match', 'orig')) and matched(os.path.join(proj, 'project.json'))


def matched(spec_path):
    return bool(((J(spec_path, {}) or {}).get('sub') or {}).get('match'))


def restore(proj, orig):
    shutil.copyfile(os.path.join(orig, 'project.json'), os.path.join(proj, 'project.json'))
    T = os.path.join(proj, 'talk')
    for f in os.listdir(T):
        if f.startswith('transcript_') and f.endswith('.json'): os.remove(os.path.join(T, f))
    for f in os.listdir(orig):
        if f.startswith('transcript_') and f.endswith('.json'): shutil.copyfile(os.path.join(orig, f), os.path.join(T, f))
    for rel in AUX:
        p, b = os.path.join(proj, rel), os.path.join(orig, os.path.basename(rel))
        if os.path.exists(b): os.makedirs(os.path.dirname(p), exist_ok=True); shutil.copyfile(b, p)
        elif os.path.exists(p): os.remove(p)


def swap(proj, sid=None):
    """換回某一份快照，換之前的樣子也存成新快照（所以復原可以重做、什麼都不會丟）。sid＝None：復原最近一次套用"""
    orig = os.path.join(proj, 'captions', 'match', 'orig')
    L = dict(hist_list(proj))
    if sid is None:
        ap = [i for i, t in L.items() if t in ('apply', 'merge')]
        if ap: sid = max(ap)
        elif can_undo(proj):                                    # 舊版專案：只有 orig
            sid = hist_push(proj, 'apply'); shutil.rmtree(hist_dir(proj, sid)); shutil.copytree(orig, hist_dir(proj, sid)); S(os.path.join(hist_dir(proj, sid), 'meta.json'), {'tag': 'apply'}); L = dict(hist_list(proj))
        else: raise Err('noundo')
    src = hist_dir(proj, sid)
    if sid not in L or not os.path.exists(os.path.join(src, 'project.json')): raise Err('noundo')
    tag = L[sid]; now_matched = matched(os.path.join(proj, 'project.json')); to_matched = matched(os.path.join(src, 'project.json'))
    if to_matched and not now_matched: backup(proj)             # 重做套用：orig 先留下目前（沒套用）的樣子
    new = hist_push(proj, {'apply': 'unapply', 'unapply': 'apply', 'merge': 'unmerge', 'unmerge': 'merge'}.get(tag, tag))
    try: restore(proj, src)
    except BaseException:
        restore(proj, hist_dir(proj, new)); raise
    shutil.rmtree(src, ignore_errors=True)
    if not to_matched: shutil.rmtree(orig, ignore_errors=True)
    return {'ok': True, 'snap': new, 'from': sid, 'tag': tag, 'had_cues': os.path.exists(os.path.join(proj, 'captions', 'captions_cues.json'))}


def single_cutlist(proj, spec):
    """不需要切機位的剪輯清單：單一機位（全景優先，沒有就第一個有攝影機的講話者）、長度＝主混音長度。格式同 speaker_switch.fallback_single。"""
    tools = common.load_tools(); pod = spec['podcast']; o = spec.get('output') or {}
    fps = float(o.get('fps_num') or 30) / float(o.get('fps_den') or 1)
    cam = (pod.get('wide') or {}).get('camera'); off = float((pod.get('wide') or {}).get('offset_s') or 0)
    if not cam:
        sp = next((x for x in pod['speakers'] if x.get('camera')), None)
        cam, off = (sp['camera'], float(sp.get('camera_offset_s') or 0)) if sp else ('', 0.0)
    try:
        r = subprocess.run([tools.get('ffprobe', 'ffprobe'), '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', common.main_audio(spec, proj, tools.get('ffmpeg', 'ffmpeg'))],
                           capture_output=True, text=True, encoding='utf-8', errors='replace'); dur = float(r.stdout.strip())
    except Exception: dur = 0.0
    if not cam or dur <= 0 or off < 0: raise Err('build', '缺機位或主混音長度，無法產生單一機位的剪輯清單')
    S(os.path.join(proj, 'speaker_switch', 'cutlist.json'), {'version': 1, 'label': 'speaker_switch 略過（沒有分軌）：單一機位', 'start_s': 0.0, 'markers': [],
      'clips': [{'id': 1, 'source': cam, 'in_s': round(off, 4), 'frames': int(dur * fps), 'speaker': None, 'camera': 'wide', 'reason': 'no_tracks'}]})


def ensure_cutlist(proj):
    """還沒整片聽寫過就直接沿用：單支影片的「一整段」剪輯清單照字幕流程同一組步驟產生"""
    if os.path.exists(os.path.join(proj, 'speaker_switch', 'cutlist_final.json')): return
    spec = J(os.path.join(proj, 'project.json'), {})
    T = os.path.join(proj, 'talk'); os.makedirs(T, exist_ok=True)
    for n in [x['name'] for x in spec['podcast']['speakers']]:
        p = os.path.join(T, 'transcript_%s.json' % n)
        if not os.path.exists(p): S(p, [])
        lv = os.path.join(T, 'lv_%s.json' % n)
        if not os.path.exists(lv): shutil.copyfile(os.path.join(T, 'lv_main.json'), lv)
    steps = ('switch', 'apply_cuts')
    if not os.path.exists(os.path.join(HERE, 'speaker_switch.py')):   # 公開版沒有切機位演算法（speaker_switch 在 atro-alg）：字幕重產只要「單一機位一整段」，自己產，不靠它
        single_cutlist(proj, spec); steps = ('apply_cuts',)
    for step in steps:
        r = subprocess.run([sys.executable, '-X', 'utf8', os.path.join(HERE, 'run_pipeline.py'), '--project', proj, '--only', step], capture_output=True, text=True, encoding='utf-8', errors='replace')
    if not os.path.exists(os.path.join(proj, 'speaker_switch', 'cutlist_final.json')): raise Err('build', (r.stdout + r.stderr)[-600:])


def build(proj):
    py = common.load_tools().get('whisper', {}).get('python') or sys.executable
    r = subprocess.run([py, '-X', 'utf8', os.path.join(HERE, 'caption_build.py'), '--project', proj, '--timeline', '--srt'], capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode != 0: raise Err('build', (r.stdout + r.stderr)[-600:])


def apply(proj, req):
    res = J(os.path.join(proj, 'captions', 'match', 'result.json'))
    if not res: raise Err('nores')
    ensure_cutlist(proj)
    backup(proj)
    pend = res.get('pending') or pending_name()
    pick = {str(k): str(v) for k, v in (req.get('who') or {}).items()}
    items = res['items']
    for c in items: c['_who'] = (pick.get(str(c['k'])) or c['who'] or pend).strip() or pend
    names = [n for n in res['source']['speakers'] if any(c['_who'] == n for c in items)]
    names += sorted({c['_who'] for c in items if c['_who'] not in names and c['_who'] != pend})
    if any(c['_who'] == pend for c in items): names.append(pend)
    names = list(dict.fromkeys(safe(n) for n in names))   # 同名只能出現一次：重複的話同一份逐字稿會被讀兩次＝字幕重複
    pre = hist_push(proj, 'apply')                        # 這次套用前的樣子（含上次套用後改過的東西）
    try:
        spec = J(os.path.join(proj, 'project.json'))
        base = spec['podcast']['speakers'][0]
        spec['podcast']['speakers'] = [dict(base, name=n) for n in names]
        spec.setdefault('deliver', {}).setdefault('project', {})['track_order'] = ['wide'] + names
        spec['sub']['match'] = {'source': res['source'], 'applied': dt.datetime.now().isoformat(timespec='seconds'), 'pending': pend}
        S(os.path.join(proj, 'project.json'), spec)
        T = os.path.join(proj, 'talk'); C = os.path.join(proj, 'captions')
        for f in os.listdir(T):
            if f.startswith('transcript_') and f.endswith('.json'): os.remove(os.path.join(T, f))
        per = {n: [] for n in names}; breaks = []; timing = []
        last = {}                                              # 同一人兩個詞起點同一毫秒（ASR 常見）：往後挪 1 ms，不然下一條的斷點會把上一條的尾詞一起切出去
        for c in items:
            who = safe(c['_who'])
            wk = [list(w) for w in c['wk']]
            for w in wk:
                ms = max(int(round(w[0] * 1000)), last.get(who, -1) + 1); last[who] = ms
                if ms != int(round(w[0] * 1000)): w[0] = ms / 1000; w[1] = max(w[1], w[0])
            per[who].append({'s': wk[0][0], 'e': wk[-1][1], 't': ''.join(w[2] for w in wk), 'w': [w[:3] for w in wk]}); common.set_kept(per[who][-1], {i: True for i, w in enumerate(wk) if len(w) > 3 and w[3]})
            for i, w in enumerate(wk): breaks.append({'r': w[0], 'who': who, 'action': 'join' if i else 'split'})
            timing.append({'who': who, 'ws': wk[0][0], 'r0': c['s'], 'r1': c['e']})
        # 同一個起點毫秒的多個詞（ASR 常見）：split 優先，不能被後面的 join 蓋掉
        uniq = {}
        for b in breaks:
            key = (b['who'], int(round(b['r'] * 1000)))
            if key not in uniq or b['action'] == 'split': uniq[key] = b
        for n in names:
            S(os.path.join(T, 'transcript_%s.json' % n), per[n])
            shutil.copyfile(os.path.join(T, 'lv_main.json'), os.path.join(T, 'lv_%s.json' % n))
        S(os.path.join(T, 'transcript_mix.json'), sorted((g for n in names for g in per[n]), key=lambda g: g['s']))
        S(os.path.join(C, 'breaks.json'), list(uniq.values())); S(os.path.join(C, 'timing.json'), timing)
        for f in ('transcript_edits.json',):
            if os.path.exists(os.path.join(T, f)): os.remove(os.path.join(T, f))
        build(proj)
    except BaseException:
        restore(proj, hist_dir(proj, pre)); shutil.rmtree(hist_dir(proj, pre), ignore_errors=True)
        if not matched(os.path.join(proj, 'project.json')): shutil.rmtree(os.path.join(proj, 'captions', 'match', 'orig'), ignore_errors=True)
        raise
    cues = J(os.path.join(C, 'captions_cues.json'), [])
    return {'ok': True, 'n': len(cues), 'speakers': names, 'pending': sum(1 for c in cues if c['who'][0] == pend), 'snap': pre}


def relang(proj, req):
    """字幕版面改語言（2026-12-03 subdecb，檢查報告 B5）。req＝{lang: auto|zh|en|ja, redo: bool}。動手前整份存快照（⌘Z 換回）。
    redo＝False：只改語言、重新斷句（逐字稿文字不動）；True：清掉逐字稿與字幕，讓流程群組 sub 照新語言整片重新聽寫（手動斷點／時間跟著舊詞，一起清）。"""
    spec = J(os.path.join(proj, 'project.json'), {})
    if not spec.get('sub'): raise Err('notsub')
    lang = common.norm_lang(req.get('lang')); redo = bool(req.get('redo'))
    if lang not in ('auto', 'zh', 'en', 'ja'): raise Err('usage')
    T = os.path.join(proj, 'talk'); C = os.path.join(proj, 'captions'); os.makedirs(T, exist_ok=True); os.makedirs(C, exist_ok=True)
    if not redo and not os.path.exists(os.path.join(C, 'captions_cues.json')): raise Err('nocap')
    pre = hist_push(proj, 'lang')
    try:
        det = spec.get('language_detected')
        spec['language'] = lang; spec.pop('language_detected', None)
        if lang == 'auto' and not redo and det: spec['language_detected'] = det          # 只重新斷句：文字沒重聽，沿用上次偵測結果
        (spec.get('captions') or {}).pop('language', None); ((spec.get('talk') or {}).get('transcript') or {}).pop('language', None)
        lj = J(os.path.join(proj, 'logic.json'))
        if lj and lj.get('params'):
            for k in ('language',) + common.LANG_LEGACY: lj['params'].pop(k, None)
            S(os.path.join(proj, 'logic.json'), lj)
        if redo:
            if (spec.get('sub') or {}).pop('match', None):                              # 沿用舊分析分出來的講話者：整片重聽就回到單一講話者
                base = dict(spec['podcast']['speakers'][0], name='講話者1'); spec['podcast']['speakers'] = [base]
                spec.setdefault('deliver', {}).setdefault('project', {})['track_order'] = ['wide', base['name']]
                if os.path.exists(os.path.join(T, 'lv_main.json')): shutil.copyfile(os.path.join(T, 'lv_main.json'), os.path.join(T, 'lv_%s.json' % base['name']))
            for f in os.listdir(T):
                if (f.startswith('transcript_') and f.endswith('.json')) or f in ('asr_resume.json', 'asr_resume_whisper.json'): os.remove(os.path.join(T, f))
            for rel in AUX:
                p = os.path.join(proj, rel)
                if os.path.exists(p): os.remove(p)
            sp = os.path.join(proj, 'run_state.json'); st = J(sp)
            if st:
                for k in ('transcript', 'switch', 'apply_cuts', 'captions'): (st.get('steps') or {}).pop(k, None)
                st.pop('cancelled', None); S(sp, st)
        S(os.path.join(proj, 'project.json'), spec)
        if not redo: build(proj)
    except BaseException:
        restore(proj, hist_dir(proj, pre)); shutil.rmtree(hist_dir(proj, pre), ignore_errors=True); raise
    return {'ok': True, 'snap': pre, 'lang': lang, 'redo': redo, 'n': len(J(os.path.join(C, 'captions_cues.json'), []) or [])}


def set_speaker(proj, req, snap=True, rebuild=True):
    """套用後改一條的說話人：詞從 from 的逐字稿搬到 to，斷點／手動時間跟著改名，重產字幕。snap／rebuild＝False：merge 一次存快照、最後才重產"""
    spec = J(os.path.join(proj, 'project.json'), {})
    T = os.path.join(proj, 'talk'); C = os.path.join(proj, 'captions')
    a, b = str(req.get('from') or ''), safe(req.get('to')) if str(req.get('to') or '').strip() else ''
    names = [x['name'] for x in spec['podcast']['speakers']]
    if a not in names or not b: raise Err('nores')
    if a == b: return {'ok': True, 'same': True}
    keys = {int(round(float(t[0]) * 1000)) for t in req.get('toks') or []}
    A = J(os.path.join(T, 'transcript_%s.json' % a), []); B = J(os.path.join(T, 'transcript_%s.json' % b), [])
    moved = []; rest = []
    for g in A:
        w = [x for x in g['w'] if int(round(x[0] * 1000)) in keys]; k = [x for x in g['w'] if int(round(x[0] * 1000)) not in keys]
        m = common.kept_words(g); mk = lambda on: dict(enumerate(m.get(i) for i, x in enumerate(g['w']) if (int(round(x[0] * 1000)) in keys) == on))   # 手動改過的記號跟著詞走
        if w: moved.append({'s': w[0][0], 'e': w[-1][1], 't': ''.join(x[2] for x in w), 'w': w}); common.set_kept(moved[-1], {i: v for i, v in mk(True).items() if v})
        if k: rest.append(dict(g, s=k[0][0], e=k[-1][1], t=''.join(x[2] for x in k), w=k)); common.set_kept(rest[-1], {i: v for i, v in mk(False).items() if v})
    if not moved: raise Err('nores')
    pre = hist_push(proj, 'spk') if snap else None          # 改之前整份存起來：⌘Z 原樣換回
    try:
        if b not in names:
            spec['podcast']['speakers'].append(dict(spec['podcast']['speakers'][0], name=b)); spec['deliver']['project']['track_order'] = ['wide'] + names + [b]
            S(os.path.join(proj, 'project.json'), spec); shutil.copyfile(os.path.join(T, 'lv_main.json'), os.path.join(T, 'lv_%s.json' % b))
        S(os.path.join(T, 'transcript_%s.json' % a), rest); S(os.path.join(T, 'transcript_%s.json' % b), sorted(B + moved, key=lambda g: g['s']))
        for f, key in (('breaks.json', 'r'), ('timing.json', 'ws')):
            L = J(os.path.join(C, f), [])
            for x in L:
                if x.get('who') == a and int(round(float(x[key]) * 1000)) in keys: x['who'] = b
            S(os.path.join(C, f), L)
        if rebuild: build(proj)
    except BaseException:
        if pre is not None: restore(proj, hist_dir(proj, pre)); shutil.rmtree(hist_dir(proj, pre), ignore_errors=True)
        raise
    return {'ok': True, 'from': a, 'to': b, 'snap': pre, 'n': len(moved)}


# ---------- B6 中期：外包用附檔傳回（同一支片）→ 逐條比對「目前字幕 vs 附檔」，勾選的才套 ----------
SAME_OFF, SAME_COVER = 0.1, 0.9        # 同一支片＝對得上的段落位移都 <0.1 秒，加起來 ≥ 片長 90%（片頭片尾靜音不算）


def has_cues(proj):
    return bool(J(os.path.join(proj, 'captions', 'captions_cues.json'), []))


def same_film(segs, dur):
    m = [s for s in segs if s['off'] is not None]
    return bool(m) and all(abs(s['off']) < SAME_OFF for s in m) and sum(s['b'] - s['a'] for s in m) >= SAME_COVER * dur


def roundtrip(proj, src):
    """文字＝caption_proof 的兩層比對（附檔每條當成外包回傳的一條；條數與時間沒變就一條對一條）；
    說話人＝同一批詞（起點毫秒 ±20）在附檔裡是誰：附檔是待確認、本機已指定＝保留本機（不列）；本機是待確認＝預設勾；兩邊都指定但不同＝列出不預設勾。
    結果寫 captions/proof/atro-<時間>/review.json（沒有 base.json：不會混進校對檔的批次清單），套用走 --merge。"""
    import caption_proof as P, hashlib, time
    say('@diff')
    base = P.snapshot(proj, 'cut'); cur, vis = P.load_cur(proj)
    blocks = [{'s': c['s'], 'e': c['e'], 'text': c['text'], 'lines': [c['text']], 'flags': []} for c in src['cues']]
    res = P.analyze_data(base, blocks, cur, vis)
    spec = J(os.path.join(proj, 'project.json'), {}) or {}
    pend = set(PENDING_NAMES) | {pending_name(), (((spec.get('sub') or {}).get('match')) or {}).get('pending') or ''}
    at = {}
    for j, c in enumerate(src['cues']):
        for w in c.get('wk') or []: at.setdefault(int(round(float(w[0]) * 1000)), j)
    def theirs(c):
        votes = {}
        for w in c['wk']:
            m = int(round(float(w[0]) * 1000)); j = next((at[m + d] for d in range(-20, 21) if m + d in at), None)
            if j is not None: votes[j] = votes.get(j, 0) + 1
        if votes: return src['cues'][max(votes, key=votes.get)]
        ov = [(min(c['e'], x['e']) - max(c['s'], x['s']), x) for x in src['cues']]
        ov = [o for o in ov if o[0] > 0.2]
        return max(ov, key=lambda o: o[0])[1] if ov else None
    spk = []; kept = 0
    for c in base:
        x = theirs(c)
        if not x: continue
        mine, to = c['who'], x['who']; mine_p = mine in pend
        if not to or to in pend:
            if not mine_p: kept += 1                        # 附檔待確認、本機已指定：保留本機
            continue
        if to == mine: continue
        t = ''.join(c['lines']) if c.get('lines') else ''.join(w[2] for w in c['wk'])
        spk.append({'k': 's%d' % len(spk), 'kind': 'spk', 'st': 'ok', 'who': mine, 'to': to, 'i': c['i'], 'r': c['wk'][0][0], 'O': t, 'E': t, 'C': t, 'ctx': ['', ''], 'flags': [],
                    'toks': [list(w) for w in c['wk']], 'pend': mine_p, 'chk': mine_p, 'cut': False})
    items = sorted([x for x in res['items'] if x['kind'] != 'note'] + spk, key=lambda x: (x.get('r') if x.get('r') is not None else 1e9, x['kind'] == 'spk'))
    S_ = {}
    for x in items: S_[x['st']] = S_.get(x['st'], 0) + 1
    with open(src['path'], 'rb') as f: sha = hashlib.sha1(f.read()).hexdigest()[:16]
    bid = 'atro-' + time.strftime('%Y%m%d-%H%M%S'); os.makedirs(P.pdir(proj, bid), exist_ok=True)
    txt = [x for x in items if x['kind'] != 'spk']
    out = {'ok': True, 'atro': True, 'batch': bid, 'at': time.strftime('%Y-%m-%d %H:%M:%S'), 'mode': 'cut', 'sim': round(res['sim'], 3), 'file': src['path'], 'sha': sha, 'name': src['name'],
           'sum': {'n': len(items), 'text': len(txt), 'spk': len(spk), 'kept': kept, 'st': S_, 'cut': 0, 'tc': 0, 'enc': False, 'outside': 0,
                   'review': sum(1 for x in items if x['st'] in ('ok', 'conflict', 'lost') and not x['chk']), 'checked': sum(1 for x in items if x['chk'])},
           'items': items, 'batches': []}
    S(P.pdir(proj, bid, 'review.json'), out)
    return {'ok': True, 'diff': True, 'batch': bid, 'text': len(txt), 'spk': len(spk), 'kept': kept, 'sim': out['sim']}


def merge(proj, req):
    """套勾選的差異：先存一份快照（⌘Z／匯入選單的復原＝整批換回），字照 caption_proof 的規則寫回詞，說話人照 set_speaker 搬詞，最後重產一次"""
    import caption_proof as P
    bid = str(req.get('batch') or ''); rv = J(P.pdir(proj, bid, 'review.json')) if bid.startswith('atro-') else None
    if not rv or not rv.get('atro'): raise Err('nores')
    byk = {x['k']: x for x in rv['items']}; picks = [p for p in req.get('picks') or [] if p.get('k') in byk]
    tx = [p for p in picks if byk[p['k']]['kind'] != 'spk']; sp = [byk[p['k']] for p in picks if byk[p['k']]['kind'] == 'spk']
    if not tx and not sp: return {'ok': True, 'text': 0, 'spk': 0, 'none': True}
    pre = hist_push(proj, 'merge'); n_sp = 0; t = {}
    try:
        if tx:
            t = P.apply(proj, {'batch': bid, 'picks': tx})
            if not t.get('ok'): raise Err(t.get('error') or 'build', t.get('msg') or '')
        groups = {}
        for it in sp: groups.setdefault((it['who'], it['to']), []).extend(it['toks'])
        for (a, b), toks in groups.items():
            r = set_speaker(proj, {'toks': toks, 'from': a, 'to': b}, snap=False, rebuild=False); n_sp += sum(1 for it in sp if (it['who'], it['to']) == (a, b))
        if groups: build(proj)
    except BaseException:
        restore(proj, hist_dir(proj, pre)); shutil.rmtree(hist_dir(proj, pre), ignore_errors=True); raise
    return {'ok': True, 'snap': pre, 'text': t.get('applied', 0), 'spk': n_sp, 'skipped': len(t.get('skipped') or []), 'drift': len(t.get('drift') or [])}


# ---------- 重新連結來源（C6，2026-12-05）----------
# 來源影片搬家或改名後：--relink-check <新檔> 用聲音指紋（專案存的 20ms 包絡 vs 新檔）判斷是不是同一支；--relink <新檔> 改寫專案裡所有指向舊來源的地方。


def _norm(p): return os.path.normcase(os.path.normpath(str(p or ''))).replace('\\', '/')


def _dur(path):
    try:
        r = subprocess.run([common.load_tools().get('ffprobe', 'ffprobe'), '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0'] + common.wav_in(path), capture_output=True, text=True, timeout=60)
        return float((r.stdout or '0').strip() or 0)
    except Exception: return 0.0


def relink_check(proj, new):
    """→ {ok, same, fp: 'env'|'dur'|'none', score, dur_new, dur_old, old, name}。fp＝用什麼判斷：env＝聲音指紋、dur＝專案沒存指紋只比長度"""
    spec = J(os.path.join(proj, 'project.json'), {}) or {}; sub = spec.get('sub') or {}; old = sub.get('src') or ''
    if not old: raise Err('notsub')
    new = os.path.abspath(new)
    if not os.path.isfile(new): raise Err('nosrc')
    d_new = _dur(new); d_old = float(sub.get('dur') or 0)
    ff = common.load_tools().get('ffmpeg', 'ffmpeg'); ch = common.main_channel(spec, common.main_audio_src(spec))
    try: env = common.track_levels(new, ch, None, ff, 0.0, None)
    except Exception: env = None
    if not env: raise Err('noaudio')
    out = {'ok': True, 'same': False, 'fp': 'none', 'score': 0.0, 'dur_new': round(d_new, 2), 'dur_old': round(d_old, 2), 'old': old, 'name': os.path.basename(new)}
    ref = J(os.path.join(proj, 'talk', 'lv_main.json'))
    if ref:
        import numpy as np
        a, b = np.maximum(np.asarray(ref, np.float64), FLOOR), np.maximum(np.asarray(env, np.float64), FLOOR); m = min(len(a), len(b))
        r = float(np.corrcoef(a[:m], b[:m])[0, 1]) if m > 10 and a[:m].std() > 1e-6 and b[:m].std() > 1e-6 else 0.0
        if r < 0.9 and min(len(a), len(b)) >= SWIN:                    # 開頭有差（剪過片頭）：用滑動視窗再比一次
            sc, hit, tried = quick_score(b, Finder(a)); r = max(r, sc)
        out.update(fp='env', score=round(r, 3), same=r >= 0.9 and abs(d_new - d_old) <= 2.0 if d_old else r >= 0.9)
    elif d_old: out.update(fp='dur', same=abs(d_new - d_old) <= 0.5)
    return out


def relink_rewrite(proj, old, new, same=True):
    """專案裡所有 *.json（含復原快照裡的 project.json）把舊來源的絕對路徑與檔名換成新的；回改了哪些檔。改寫引擎跟訪談家族共用（common.relink_rewrite，N4）"""
    old, new = old.replace('\\', '/'), os.path.abspath(new).replace('\\', '/')
    orel, nrel = os.path.basename(old), os.path.basename(new); odir, ndir = os.path.dirname(old), os.path.dirname(new)
    m = {old: new, _norm(old): new, odir: ndir, _norm(odir): ndir, orel: nrel}
    oext, next = os.path.splitext(orel)[1], os.path.splitext(nrel)[1]
    if oext.lower() != next.lower(): m['*' + oext] = '*' + next
    return common.relink_rewrite(proj, m, [(old, new)], same)


def relink(proj, new, force=False):
    chk = relink_check(proj, new)
    if not chk['same'] and not force: return dict(chk, ok=False, error='different')
    pj = os.path.join(proj, 'project.json'); bak = pj + '.bak'; k = 1
    while os.path.exists(bak): bak = '%s.%d.bak' % (pj, k); k += 1
    shutil.copyfile(pj, bak)                                           # 改寫前備份
    old = chk['old']
    try: changed = relink_rewrite(proj, old, new, chk['same'])
    except BaseException:
        shutil.copyfile(bak, pj); raise
    spec = J(pj, {}) or {}; sb = spec.get('sub') or {}
    if not chk['same'] and chk['dur_new']: sb['dur'] = chk['dur_new']
    sb['relinked'] = {'from': old, 'at': dt.datetime.now().isoformat(timespec='seconds')}; spec['sub'] = sb; S(pj, spec)
    return dict(chk, ok=True, backup=bak.replace('\\', '/'), changed=changed, src=sb.get('src'))


def main():
    proj, args = common.parse_project(); opt = lambda n, d=None: args[args.index(n) + 1] if n in args and args.index(n) + 1 < len(args) else d
    sys.stdout.reconfigure(encoding='utf-8')
    try:
        if '--find' in args: r = find(proj, J(opt('--find'), []))
        elif '--analyze' in args: r = analyze(proj, opt('--analyze'))
        elif '--apply' in args: r = apply(proj, J(opt('--apply'), {}))
        elif '--undo' in args: r = swap(proj)
        elif '--swap' in args: r = swap(proj, int(opt('--swap')))
        elif '--can-undo' in args: r = {'ok': True, 'can': can_undo(proj)}
        elif '--speaker' in args: r = set_speaker(proj, J(opt('--speaker'), {}))
        elif '--lang' in args: r = relang(proj, J(opt('--lang'), {}))
        elif '--relink-check' in args: r = relink_check(proj, opt('--relink-check'))
        elif '--relink' in args: r = relink(proj, opt('--relink'), '--force' in args)
        elif '--merge' in args: r = merge(proj, J(opt('--merge'), {}))
        elif '--pack' in args:
            o = opt('--pack'); r = pack(proj, o if o and not o.startswith('--') else None)
        else: r = {'error': 'usage', 'msg': 'usage'}
    except Err as e:
        if e.detail: say(e.detail)
        r = {'error': e.code, 'msg': MSG.get(e.code, e.code)}
    print(json.dumps(r, ensure_ascii=False))


if __name__ == '__main__':
    main()
