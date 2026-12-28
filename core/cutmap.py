"""剪輯清單 ↔ 時間軸的共用對應（自動變焦、章節、B-roll、搜尋、縮圖共用）。
時間軸＝cutlist 的 clips 依序接起來（每段 frames），錄音機時間由每段 src_s 定位（apply_cuts 之後時間軸不連續）。
  tl_of(rec_s)      錄音機秒 → 時間軸秒（被刪掉的範圍回 None）
  rec_of(tl_s)      時間軸秒 → 錄音機秒
  clips_tl()        每段加上 tl_a／tl_b（時間軸秒）
  load_words()      所有講話者的詞級逐字稿合併，[(a, b, 詞, 講話者)] 依時間排序（錄音機秒）
  load_segments()   句級 [(s, e, 文字, 講話者)]
  camera_time()     錄音機秒 → 某機位檔案內的秒（加該機位偏移；與 export_pr_stack 同一套）"""
import bisect, json, os
import common


class CutMap:
    def __init__(self, proj, spec, cutlist=None):
        self.proj, self.spec = proj, spec
        self.fps = common.fps(spec)
        self.path = common.cutlist_arg(proj, cutlist) if cutlist else common.final_cutlist(proj)      # 還沒按「自動切換機位」就手動剪的專案：剪輯在 talk/cutlist_manual.json（跟輸出影片、交棒同一個函式）
        if not os.path.exists(self.path):
            alt = os.path.join(proj, 'speaker_switch', 'cutlist.json')
            if os.path.exists(alt): self.path = alt
        self.cut = common.load_json(self.path) if os.path.exists(self.path) else None
        self.start = float((self.cut or {}).get('start_s', common.get_path(spec, 'podcast.start_s', 0.0)) or 0.0)
        self.cams = {}
        for sp in common.get_path(spec, 'podcast.speakers', []) or []:
            self.cams[sp['name']] = (sp.get('camera'), float(sp.get('camera_offset_s') or 0.0))   # 空值（還沒量到）＝0
        for g in common.cam_groups(common.get_path(spec, 'podcast', {})):
            if not g['speakers']: self.cams[g['key']] = (g['source'], g['offset_s'])                 # 沒有指定講話者的相機
        w = common.get_path(spec, 'podcast.wide')
        if w and w.get('camera'): self.cams['wide'] = (w.get('camera'), float(w.get('offset_s') or 0.0))
        self._tl = None

    def clips_tl(self):
        if self._tl is not None: return self._tl
        out, pos = [], 0
        for c in (self.cut or {}).get('clips', []):
            fr = int(c['frames'])
            src = float(c['src_s']) if c.get('src_s') is not None else self.start + pos / self.fps
            d = dict(c); d.update(tl_a=pos / self.fps, tl_b=(pos + fr) / self.fps, src_a=src, src_b=src + fr / self.fps, tl_fr=pos)
            out.append(d); pos += fr
        self._tl = out
        return out

    def total_s(self):
        cl = self.clips_tl(); return cl[-1]['tl_b'] if cl else 0.0

    def tl_of(self, rec_s):
        for d in self.clips_tl():
            if d['src_a'] <= rec_s < d['src_b']: return d['tl_a'] + (rec_s - d['src_a'])
        return None

    def rec_of(self, tl_s):
        for d in self.clips_tl():
            if d['tl_a'] <= tl_s < d['tl_b']: return d['src_a'] + (tl_s - d['tl_a'])
        return None

    def clip_at_tl(self, tl_s):
        for i, d in enumerate(self.clips_tl()):
            if d['tl_a'] <= tl_s < d['tl_b']: return i, d
        return None, None

    def camera_time(self, cam_key, rec_s):
        cam, off = self.cams.get(cam_key, (None, 0.0))
        return rec_s + common.off_at(off, common.cam_sync(common.get_path(self.spec, 'podcast', {}), cam)[1] if cam else 0.0, rec_s)     # 時鐘漂移（2026-11-11）

    def camera_file(self, cam_key):
        cam, _ = self.cams.get(cam_key, (None, 0.0)); return cam

    def save(self):
        common.save_json(self.path, self.cut, ensure_ascii=False, indent=1)
        self._tl = None

    def add_markers(self, kind, items, replace=True):
        """items：[(時間軸秒, 說明)]；replace＝先清掉同 kind 的舊標記（重跑不累積）。"""
        if self.cut is None: return 0
        mk = [m for m in self.cut.get('markers', []) if not (replace and m.get('kind') == kind)]
        for t, note in items: mk.append({'t_s': round(float(t), 3), 'kind': kind, 'note': note})
        mk.sort(key=lambda m: m['t_s']); self.cut['markers'] = mk
        return len(items)


def captions_old(proj, spec):
    """現有的字幕是不是照別份剪輯排的（舊版在還沒切機位時手動剪，字幕沒跟著剪；或剪完還沒重產）。只比對、不改檔：
    逐字看，該留的字不在字幕裡、該剪的還在，或字幕的時間差超過 0.05 秒＝True。沒有剪輯清單／沒有字幕檔＝False（無從判斷）。字幕檔讀不懂＝丟例外，由呼叫端決定（開專案＝不提示；流程＝直接重產）。"""
    P = os.path.join(proj, 'captions')
    try: cues, master = (common.load_json(os.path.join(P, 'captions_%s.json' % k)) or [] for k in ('cues', 'master'))
    except OSError: return False
    cm = CutMap(proj, spec)
    if not cm.cut: return False
    segs = []                                          # 接續的片段（換機位切開的）併成一段：[來源起, 來源迄, 時間軸起]，同 caption_build 的 SEGS
    for d in cm.clips_tl():
        if segs and abs(d['src_a'] - segs[-1][1]) < 1e-3 and abs(d['tl_a'] - (segs[-1][2] + segs[-1][1] - segs[-1][0])) < 1e-3: segs[-1][1] = d['src_b']
        else: segs.append([d['src_a'], d['src_b'], d['tl_a']])
    st = [x[0] for x in segs]; inc = all(a[1] <= b[0] for a, b in zip(segs, segs[1:]))   # 片段照來源順序、不重疊（平常都是）＝二分找，長片才不會慢
    def at(w):                                         # 詞中點在哪一段；剪掉＝None（同 caption_build.mask）
        t = (w[0] + w[1]) / 2; i = bisect.bisect_right(st, t) - 1
        return next((x for x in (segs[max(i, 0):i + 1] if inc else segs) if x[0] <= t < x[1]), None)
    shown = {(c['who'][0], w[0], w[1]) for c in cues for w in c.get('wk') or []}
    for m in master:
        if any((at(w) is not None) != ((m['who'][0], w[0], w[1]) in shown) for w in m.get('wk') or [] if str(w[2]).strip()): return True
    intro = float(common.get_path(spec, 'deliver.project.intro_s', 0.0) or 0.0)
    for c in cues:
        if not c.get('wk') or c.get('r0') is None: continue
        x = at(c['wk'][0])
        if x is None or abs(x[2] + float(c['r0']) - x[0] + intro - float(c['s'])) > 0.05: return True
    return False


def speakers(spec):
    return [sp['name'] for sp in common.get_path(spec, 'podcast.speakers', []) or []]


def load_segments(proj, spec):
    T = os.path.join(proj, 'talk'); out = []
    for n in speakers(spec):
        p = os.path.join(T, 'transcript_%s.json' % n)
        if not os.path.exists(p): continue
        for s in json.load(open(p, encoding='utf-8')):
            out.append((float(s['s']), float(s['e']), s.get('t', ''), n, s.get('w', [])))
    out.sort(key=lambda x: x[0])
    return out


def load_words(proj, spec):
    out = []
    for s, e, t, n, w in load_segments(proj, spec):
        for a, b, word in w: out.append((float(a), float(b), word, n))
    out.sort(key=lambda x: x[0])
    return out


def media_dirs(proj, spec):
    """素材資料夾候選：先專案設定覆蓋過的 media.dir，再 project.json 原值（切機位專案常指到舊拍攝日）。"""
    ds = []
    d = common.get_path(spec, 'media.dir')
    if isinstance(d, dict): d = d.get(common.platform_key())
    if d: ds.append(d)
    try:
        raw = common.load_json(os.path.join(proj, 'project.json')).get('media', {}).get('dir')
        if isinstance(raw, dict): raw = raw.get(common.platform_key())
        if raw and raw not in ds: ds.append(raw)
    except Exception:
        pass
    return ds


def find_media(proj, spec, name):
    for d in media_dirs(proj, spec):
        p = os.path.join(d, name)
        if os.path.exists(p): return p
    return None
