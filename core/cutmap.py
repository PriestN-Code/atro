"""剪輯清單 ↔ 時間軸的共用對應（自動變焦、章節、B-roll、搜尋、縮圖共用）。
時間軸＝cutlist 的 clips 依序接起來（每段 frames），錄音機時間由每段 src_s 定位（apply_cuts 之後時間軸不連續）。
  tl_of(rec_s)      錄音機秒 → 時間軸秒（被刪掉的範圍回 None）
  rec_of(tl_s)      時間軸秒 → 錄音機秒
  clips_tl()        每段加上 tl_a／tl_b（時間軸秒）
  load_words()      所有講話者的詞級逐字稿合併，[(a, b, 詞, 講話者)] 依時間排序（錄音機秒）
  load_segments()   句級 [(s, e, 文字, 講話者)]
  camera_time()     錄音機秒 → 某機位檔案內的秒（加該機位偏移；與 export_pr_stack 同一套）"""
import json, os
import common


class CutMap:
    def __init__(self, proj, spec, cutlist=None):
        self.proj, self.spec = proj, spec
        self.fps = common.fps(spec)
        self.path = cutlist or os.path.join(proj, 'speaker_switch', 'cutlist_final.json')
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
