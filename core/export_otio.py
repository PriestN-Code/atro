"""OpenTimelineIO（.otio）交換檔：與 export_pr_stack.py／export_fcpxml.py 讀同一份 cutlist_final，產『疊軌可換機位』結構（DaVinci Resolve 與其他支援 OTIO 的軟體可讀）。
python -I core/export_otio.py --project <專案資料夾> [--cutlist 清單.json] [--out 檔名.otio]
輸出 <專案>/exports/<序列名>.otio（純 JSON，不依賴 opentimelineio 套件；schema：Timeline.1／Stack.1／Track.1／Clip.2／Gap.1／ExternalReference.1／Marker.2）。
結構：
  - 每台攝影機一條 Video track（track_order 第一個在最下面）；每段都放，只有被選中的 enabled=true，其餘 enabled=false（同 Premiere XML 的停用做法）；片頭放在第一條 video track 最前面
  - Audio track：「主混音」依 audio_pieces 分段；片頭聲音另一軌；camera_audio 開啟時各機位內嵌聲音各一軌（全部停用）
  - markers 掛在 Stack（整個時間軸）：color 對應 OTIO 色名、name＝白話種類、comment＝說明、metadata.kacha＝原始 kind／note／done
  - timeline.metadata.kacha：版本、專案名、fps、cams 偏移、cutlist 路徑、匯出時間；clip.metadata.kacha：id／camera／speaker／reason／scale／cut_source
時間：RationalTime＝{value:整數幀, rate:幀率}，rate 用精確分數值（24000/1001＝23.976023976023978，不是 23.976；讀回後要乘除請用同一個 rate）。
  Video clip 的 source_range.start_time 用該素材自己的幀率（含素材原生時間碼起點），duration 用序列幀率。"""
import datetime, json, os, subprocess, sys
from urllib.parse import quote
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common

sys.stdout.reconfigure(encoding='utf-8')
PROJ, args = common.parse_project()
spec = common.load_spec(PROJ)
FP = common.load_tools().get('ffprobe', 'ffprobe')


def opt(n, d=None): return args[args.index(n) + 1] if n in args else d


CUT_PATH = os.path.abspath(common.cutlist_arg(PROJ, opt('--cutlist', common.final_cutlist(PROJ))))
cut = common.load_json(CUT_PATH)
o = spec['output']; NUM, DEN = int(o['fps_num']), int(o['fps_den']); FPS = NUM / DEN; FQ = common.FPS_FRAC(NUM, DEN)
dp = {'track_order': ['wide'], 'disable_unchosen': True, 'intro_file': None, 'intro_with_audio': True, 'markers': True, 'sequence_name': 'multicam_stack', 'camera_audio': False}
dp.update(common.get_path(spec, 'deliver.project', {}) or {})
if not dp.get('intro_enabled', True): dp['intro_file'] = None
md = common.get_path(spec, 'media.dir')
media_dir = md.get(common.platform_key()) if isinstance(md, dict) else md
url_dir = (md.get('mac') or media_dir) if isinstance(md, dict) else md


def first_line(out):
    """ffprobe 有時重複輸出（'24000/1001\\n\\n24000/1001'）：只取第一個非空行。"""
    return next((l.strip() for l in (out or '').splitlines() if l.strip()), '')


def probe(p, what):
    if not os.path.exists(p): sys.exit(common.msg('ex.111') % p)
    out = subprocess.run([FP, '-v', 'error'] + what + ['-of', 'csv=p=0', p], capture_output=True, encoding='utf-8', errors='replace').stdout
    return first_line(out)


def info(p):
    """(幀率分子, 分母, 秒數, 有音訊, 時間碼起點幀)"""
    v = probe(p, ['-select_streams', 'v:0', '-show_entries', 'stream=r_frame_rate']).split(',')[0]      # 帶旋轉資訊的檔（手機直拍）ffprobe 會多印一個逗號「30/1,」（-77）
    fn, fd = ([int(x) for x in v.split('/')] if '/' in v else [NUM, DEN])
    a = probe(p, ['-select_streams', 'a:0', '-show_entries', 'stream=channels'])
    dur = probe(p, ['-show_entries', 'format=duration']) or '0'
    tc = probe(p, ['-show_entries', 'stream_tags=timecode:format_tags=timecode']).split()
    tc0 = (common.tc_parse(tc[0], round(fn / fd)) or 0) if tc and v else 0      # ';'＝丟幀，照 SMPTE 扣幀（同 export_fcpxml）
    return fn, fd, dur, bool(a), tc0


def url(p):
    p = common.canon_media_path(p).replace('\\', '/')
    return 'file://' + quote(p, safe='/:') if p.startswith('/') else 'file:///' + quote(p, safe='/:')


def RT(frames, num=NUM, den=DEN): return {'OTIO_SCHEMA': 'RationalTime.1', 'rate': num / den, 'value': float(int(frames))}
def TR(start, dur, snum=NUM, sden=DEN, dnum=NUM, dden=DEN): return {'OTIO_SCHEMA': 'TimeRange.1', 'duration': RT(dur, dnum, dden), 'start_time': RT(start, snum, sden)}
def kacha(**kw): return {'kacha': kw}


media = {}                                           # key → (檔案路徑, 寫進 URL 的路徑, 幀率分子, 分母, 秒數, 有音訊, 時間碼起點幀)


def reg(key, path, url_path=None):
    if key not in media:
        fn, fd, dur, ha, tc0 = info(path); media[key] = (path, url_path or path, fn, fd, dur, ha, tc0)
    return media[key]


def ref(key):
    path, up, fn, fd, dur, ha, tc0 = media[key]
    return {'OTIO_SCHEMA': 'ExternalReference.1', 'metadata': {}, 'name': os.path.basename(path), 'available_range': TR(tc0, common.sec_to_frames(dur, (fn, fd)), fn, fd, fn, fd),
            'available_image_bounds': None, 'target_url': url(up)}


def clip(name, src_start, src_fr, key, enabled, meta, snum, sden):
    return {'OTIO_SCHEMA': 'Clip.2', 'metadata': meta, 'name': name, 'source_range': TR(src_start, src_fr, snum, sden), 'effects': [], 'markers': [], 'enabled': bool(enabled), 'color': None,
            'media_references': {'DEFAULT_MEDIA': ref(key)}, 'active_media_reference_key': 'DEFAULT_MEDIA'}


def gap(fr): return {'OTIO_SCHEMA': 'Gap.1', 'metadata': {}, 'name': '', 'source_range': TR(0, fr), 'effects': [], 'markers': [], 'enabled': True, 'color': None}


def track(name, kind, items):
    return {'OTIO_SCHEMA': 'Track.1', 'metadata': {}, 'name': name, 'source_range': None, 'effects': [], 'markers': [], 'enabled': True, 'color': None, 'children': items, 'kind': kind}


def fill(segs, total):
    """segs＝[(起點, 長度, 片段 dict)] → 依起點排序、補 Gap 成連續 children，補到 total"""
    out, pos = [], 0
    for s0, L, it in sorted(segs, key=lambda x: x[0]):
        assert s0 >= pos, '同一軌片段重疊：%d<%d' % (s0, pos)
        if s0 > pos: out.append(gap(s0 - pos))
        out.append(it); pos = s0 + L
    if total > pos: out.append(gap(total - pos))
    return out


# ---- 機位與素材 ----
cams = {}
for g in common.cam_groups(common.get_path(spec, 'podcast', {})): cams[g['key']] = (g['source'], g['offset_s'])
w = common.get_path(spec, 'podcast.wide')
if w and w.get('camera'): cams['wide'] = (w['camera'], float(w.get('offset_s', 0.0)))   # who104：wide.camera 空＝沒有全景
DR = {k: common.cam_sync(common.get_path(spec, 'podcast', {}), v[0])[1] for k, v in cams.items()}      # 時鐘漂移率 ppm（2026-11-11；0＝跟以前一樣）
order = [k for k in dp['track_order'] if k in cams]
order += [k for k in cams if k not in order]
if not order: sys.exit(common.msg('ex.089'))
labels = {g['key']: g['label'] for g in common.cam_groups(common.get_path(spec, 'podcast', {}))}; labels['wide'] = '全景'
for k in order: reg(k, os.path.join(media_dir, cams[k][0]), os.path.join(url_dir, cams[k][0]))
PC = common.get_path(spec, 'podcast', {}); MORE = common.cam_more(PC)        # who104 #8：續錄檔放同一條軌，停錄空檔＝Gap
for k in order:
    for c_ in MORE.get(cams[k][0], []): reg('more:' + c_['file'], os.path.join(media_dir, c_['file']), os.path.join(url_dir, c_['file']))
def akey(k, f): return k if f == cams[k][0] else 'more:' + f
_vid = {}
def vid(ak):                                         # (影像軌自己的格數, 素材幀率)：只有碰到相機自動分檔的接點才會問（77-g2）
    if ak not in _vid: q_ = common.FPS_FRAC(*media[ak][2:4]); _vid[ak] = (common.video_frames(media[ak][0], q_, FP), q_)
    return _vid[ak]
start_s = float(cut.get('start_s', 0.0))
intro_fr, ip, intro_a = 0, dp.get('intro_file'), False
if ip:
    reg('intro', ip); intro_fr = common.sec_to_frames(media['intro'][4], FQ); intro_a = media['intro'][5] and dp.get('intro_with_audio', True)
mix = common.main_audio(spec, PROJ)
if mix: reg('mix', mix)

# ---- 影像軌：每機位每段都放，被選中的 enabled ----
segs = {k: [] for k in order}; expect = []; heads = set(); tails = set(); skipped = 0; blanks = {}      # blanks：黑畫面段（source None，2026-11-07）起→止，各軌都是 Gap
rec = intro_fr
for c in cut['clips']:
    rel = rec - intro_fr
    if not c.get('source'): blanks[rec] = rec + int(c['frames'])
    src_s0 = common.sec_q(c['src_s']) if c.get('src_s') is not None else common.sec_q(start_s) + common.frames_to_sec(rel, FQ)
    for li, k in enumerate(order, 1):
      for po, pn, cam, fix in common.lane_media(PC, cams[k][0], src_s0, int(c['frames']), FQ, lambda f: float(media[akey(k, f)][4] or 0), lambda f: vid(akey(k, f)), c.get('source')):   # who104 #8；fix＝分檔接點那段的入點格（77-g2）
        ak = akey(k, cam); off, ppm = (cams[k][1], DR[k]) if ak == k else common.cam_sync(PC, cam); fn, fd = media[ak][2], media[ak][3]
        src_s = src_s0 + common.frames_to_sec(po, FQ); r0 = rec + po
        off = common.clip_off(off, ppm, src_s, pn, FQ)                             # 片段中點的偏移（時鐘漂移）
        a = common.sec_to_frames(src_s + common.sec_q(off), (fn, fd)) if fix is None else fix; sk = 0
        if a < 0:                                         # 素材開頭之前的部分留空（in 點不可為負）
            sk = -(-(-a) * NUM * fd // (DEN * fn)); a = common.sec_to_frames(src_s + common.frames_to_sec(sk, FQ) + common.sec_q(off), (fn, fd))
            print(common.msg('ex.098') % (k, c['id'], min(sk, pn)))
            if sk >= pn: skipped += 1; continue
        en = (not dp['disable_unchosen']) or (cam == c['source'])
        L = pn - sk; av = (common.sec_to_frames(media[ak][4], (fn, fd)) - a) * fd * NUM // (fn * DEN)
        if av < L:                                        # 結尾不可超過素材
            if av <= 0: skipped += 1; continue
            print(common.msg('ex.099') % (k, c['id'], L - av)); L = av
            if en: tails.add(r0 + sk + L)
        meta = kacha(id=c['id'], camera=k, camera_file=cam, speaker=c.get('speaker'), reason=c.get('reason'), scale=c.get('scale') if cam == c['source'] else None, cut_source=c.get('source'), chosen=(cam == c['source']))
        segs[k].append((r0 + sk, L, clip(os.path.splitext(cam)[0], media[ak][6] + a, L, ak, en, meta, fn, fd)))
        if en: expect.append((r0 + sk, L, li))
        if en and sk: heads.add(r0 + sk)
    rec += int(c['frames'])
total = rec
if intro_fr:
    segs[order[0]].append((0, intro_fr, clip(os.path.splitext(os.path.basename(ip))[0], media['intro'][6], intro_fr, 'intro', True, kacha(role='intro'), media['intro'][2], media['intro'][3])))
vtracks = [track(labels.get(k, k), 'Video', fill(segs[k], total)) for k in order]

# ---- 聲音軌 ----
atracks, pieces = [], []
if mix:
    pieces = cut.get('audio_pieces') or [{'src_s': start_s, 'frames': total - intro_fr}]
    items, pos = [], intro_fr
    for pc in pieces:
        L = int(pc['frames']); hs, sq = common.audio_head(pc['src_s'], L, FQ)      # src_s<0（錄音機還沒開，2026-11-07）：前面留 Gap
        if L - hs > 0: items.append((pos + hs, L - hs, clip(os.path.splitext(os.path.basename(mix))[0], media['mix'][6] + common.sec_to_frames(sq, FQ), L - hs, 'mix', True, kacha(role='main_audio', src_s=pc['src_s']), NUM, DEN)))
        pos += L
    atracks.append(track('主混音', 'Audio', fill(items, total)))
if intro_a:
    atracks.append(track('片頭聲音', 'Audio', fill([(0, intro_fr, clip(os.path.splitext(os.path.basename(ip))[0], media['intro'][6], intro_fr, 'intro', True, kacha(role='intro_audio'), media['intro'][2], media['intro'][3]))], total)))
if dp.get('camera_audio'):
    for k in order:
        if not media[k][5]: continue
        its = []
        for s0, L, it in segs[k]:
            if it['metadata']['kacha'].get('role') == 'intro': continue
            its.append((s0, L, dict(it, name=it['name'] + '（機位收音）', enabled=False, metadata=kacha(role='camera_audio', **it['metadata']['kacha']))))
        atracks.append(track(labels.get(k, k) + ' 收音', 'Audio', fill(its, total)))

# ---- 標記：掛在 Stack ----
OTIO_COLOR = {'red': 'RED', 'blue': 'BLUE', 'green': 'GREEN', 'orange': 'ORANGE'}
mks = []
if dp.get('markers', True):
    for m in common.apply_marker_state(PROJ, cut.get('markers', [])):
        p_ = intro_fr + common.sec_to_frames(m['t_s'], FQ)
        if p_ >= total: continue
        mks.append({'OTIO_SCHEMA': 'Marker.2', 'metadata': kacha(kind=m.get('kind'), note=m.get('note', ''), t_s=m['t_s'], done=bool(m.get('done')), color=m['color']), 'name': common.MARKER_KIND_NAME.get(m.get('kind', ''), m.get('kind', '')),
                    'color': OTIO_COLOR.get(m['color'], 'BLUE'), 'marked_range': TR(p_, 0), 'comment': m.get('note', '')})
try: ver = common.load_json(os.path.join(common.ZONE, 'desktop', 'package.json')).get('version', '')
except Exception: ver = ''
name = dp.get('sequence_name') or os.path.basename(PROJ)
tl_meta = kacha(version=ver, project=os.path.basename(PROJ), fps={'num': NUM, 'den': DEN, 'value': FPS}, width=int(o['width']), height=int(o['height']), cams={k: dict({'file': cams[k][0], 'offset_s': cams[k][1]}, **({'drift_ppm': DR[k]} if DR[k] else {})) for k in order},
                cutlist=CUT_PATH, exported_at=datetime.datetime.now().astimezone().isoformat(timespec='seconds'), intro_frames=intro_fr, total_frames=total, track_order=order)
stack = {'OTIO_SCHEMA': 'Stack.1', 'metadata': {}, 'name': 'tracks', 'source_range': None, 'effects': [], 'markers': mks, 'enabled': True, 'color': None, 'children': vtracks + atracks}
tl = {'OTIO_SCHEMA': 'Timeline.1', 'metadata': tl_meta, 'name': name, 'global_start_time': None, 'tracks': stack}
out = opt('--out', os.path.join(PROJ, 'exports', name + '.otio')); os.makedirs(os.path.dirname(out), exist_ok=True)
json.dump(tl, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

# ---- 自檢（純 JSON）：每軌連續且長度＝cutlist 總長、啟用影像片段與 cutlist 一致、主混音與 audio_pieces 一致 ----
d = json.load(open(out, encoding='utf-8')); trs = d['tracks']['children']


def dur_fr(it):
    v = it['source_range']['duration']; assert abs(v['rate'] - FPS) < 1e-6 and v['value'] == int(v['value']), '時間不是序列影格'; return int(v['value'])


for t in trs: assert sum(dur_fr(it) for it in t['children']) == total, '%s 軌長度≠總長' % t['name']
assert total == intro_fr + sum(int(c['frames']) for c in cut['clips']), '總長≠cutlist 總長'
got = []
for li, t in enumerate([t for t in trs if t['kind'] == 'Video'], 1):
    pos = 0
    for it in t['children']:
        L = dur_fr(it)
        if it['OTIO_SCHEMA'] == 'Clip.2' and it['enabled'] and pos >= intro_fr: got.append((pos, L, li))
        pos += L
assert sorted(got) == sorted(expect), '啟用片段與 cutlist 不一致'
pos = intro_fr
for off_, L, _ in sorted(got):
    while pos in blanks: pos = blanks[pos]                              # 黑畫面段沒有啟用片段（片段之間仍不可有空隙）
    if (off_ in heads or pos in tails) and off_ > pos: pos = off_
    assert off_ == pos, '啟用片段有空隙或重疊：%d≠%d' % (off_, pos); pos += L
while pos in blanks: pos = blanks[pos]
assert pos == total or pos in tails, '啟用片段總長不符'
if mix:
    at = [t for t in trs if t['name'] == '主混音'][0]; p0 = 0; w_ = []
    for it in at['children']:
        L = dur_fr(it)
        if it['OTIO_SCHEMA'] == 'Clip.2': w_.append((p0, L))
        p0 += L
    want = [(sum(int(q['frames']) for q in pieces[:i]) + intro_fr, int(pc['frames'])) for i, pc in enumerate(pieces)]
    want = [(p0 + h, L - h) for (p0, L), h in ((w0, common.audio_head(pc['src_s'], w0[1], FQ)[0]) for w0, pc in zip(want, pieces)) if L - h > 0]
    assert w_ == want, '主混音與 audio_pieces 不一致'
print(common.msg('ex.092'), out, '| OTIO |', len(vtracks), 'video ×', len(cut['clips']), common.msg('ex.095'), '+', len(atracks), common.msg('ex.112') % (total / FPS, len(mks), len(pieces)))
