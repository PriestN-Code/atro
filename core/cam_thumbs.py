"""每台攝影機抓幾張縮圖，讓使用者用眼睛確認「哪台拍誰」（2026-11-03；音量相關法判錯之後的保險作法）。
python -I core\\cam_thumbs.py --project <專案資料夾> [--n 3] [--width 320]
挑時間：主混音音量包絡（talk/lv_main.json，20ms 一格）裡最大聲的區段，分散在全片 15%～85%，再換算成各攝影機時間（＋offset）。
輸出：<專案>/preview/thumbs/<攝影機檔名>_<k>.jpg；stdout 一行 JSON {cams:[{key,label,source,speakers,thumbs:[相對路徑…],at_s:[…]}]}。已有就不重抓。
      特寫機一個檔一筆（共用一台時 label＝「講話者2＋講話者3」，speakers＝這台拍的人；沒人用的那台 speakers＝[]）。
      role（who104）：wide＝主全景、wide2＝備用全景、close＝特寫、unused＝不使用、broll＝B-roll 素材、more＝某台的續錄檔（of＝主檔；縮圖取它自己長度的 20／50／80%）。"""
import hashlib, json, os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
PROJ, args = common.parse_project()
def opt(name, default=None): return args[args.index(name) + 1] if name in args else default
N = int(opt('--n', 3)); W = int(opt('--width', 320))
spec, tools = common.load_spec(PROJ), common.load_tools(); ff = tools.get('ffmpeg', 'ffmpeg')
md = common.get_path(spec, 'media.dir'); md = md.get(common.platform_key()) if isinstance(md, dict) else md
pc = spec.get('podcast', {})
cams = []
if (pc.get('wide') or {}).get('camera'): cams.append({'key': 'wide', 'label': '全景', 'source': pc['wide']['camera'], 'offset_s': float(pc['wide'].get('offset_s') or 0), 'role': 'wide'})
for g in common.cam_groups(pc):                                      # 同一台拍多人（講話者2＋講話者3）只列一次，speakers 是這台拍的人
    cams.append({'key': g['key'], 'label': g['label'], 'source': g['source'], 'offset_s': g['offset_s'], 'speakers': g['speakers'], 'role': 'close'})
for c in pc.get('cameras') or []:                                    # 「人物對應」記下、目前沒人用的特寫機也列出來，才能再勾回去；who104：role＝wide（備用全景）／unused（不使用）
    f = c.get('file') if isinstance(c, dict) else c
    r = ((c.get('role') if isinstance(c, dict) else '') or 'close'); r = {'wide': 'wide2'}.get(r, r)
    if f and f not in [x['source'] for x in cams]: cams.append(dict({'key': 'cam:' + os.path.basename(f), 'label': os.path.basename(f), 'source': f, 'offset_s': float((c.get('offset_s') if isinstance(c, dict) else 0) or 0), 'speakers': [], 'role': r}, **({'of': c.get('of')} if r == 'more' else {})))
OUT = os.path.join(PROJ, 'preview', 'thumbs'); os.makedirs(OUT, exist_ok=True)
# 挑錄音機時間：lv_main 最大聲的幾個點（分 N 段各取一個）
lvp = os.path.join(PROJ, 'talk', 'lv_main.json'); times = []
try:
    lv = json.load(open(lvp)) if os.path.exists(lvp) else common.main_levels(spec, PROJ); L = len(lv)   # 缺檔（retire）就現場算（#24）
    for k in range(N):
        a, b = int(L * (0.15 + 0.7 * k / N)), int(L * (0.15 + 0.7 * (k + 1) / N))
        win = 50                                                     # 1 秒平均，避免瞬間爆音
        best, bi = -999, a
        for i in range(a, max(a + 1, b - win), 25):
            v = sum(lv[i:i + win]) / win
            if v > best: best, bi = v, i
        times.append(round((bi + win / 2) * 0.02, 2))
except Exception:
    dur = 0
    try:
        for c in cams:
            d = float(subprocess.run([tools.get('ffprobe', 'ffprobe'), '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', os.path.join(md, c['source'])], capture_output=True, text=True).stdout.strip() or 0)
            dur = max(dur, d)
    except Exception: pass
    dur = dur or 600
    times = [round(dur * (0.2 + 0.6 * k / max(1, N - 1)), 2) for k in range(N)]
for c in cams:
    src = os.path.join(md, c['source']) if md else c['source']; c['thumbs'] = []; c['at_s'] = []
    base = os.path.splitext(os.path.basename(c['source']))[0]
    if sum(1 for x in cams if os.path.basename(x['source']).lower() == os.path.basename(c['source']).lower()) > 1:   # who104：兩台同名（不同資料夾的 C0001.MP4）縮圖不可互相覆蓋
        base += '_' + hashlib.sha1(c['source'].replace('\\', '/').encode('utf-8')).hexdigest()[:6]
    for k, t in enumerate(times):
        tc = max(0.0, t + common.off_at(c['offset_s'], common.cam_sync(pc, c['source'])[1], t)); out = os.path.join(OUT, '%s_%d.jpg' % (base, k))
        if c.get('role') == 'more':                                       # 續錄檔：錄音機時間對不到它（停錄那段）→ 取它自己的 20／50／80%
            try: d_ = float(subprocess.run([tools.get('ffprobe', 'ffprobe'), '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', src], capture_output=True, text=True).stdout.strip() or 0)
            except Exception: d_ = 0
            tc = d_ * (0.2 + 0.6 * k / max(1, N - 1))
        if not os.path.exists(out):
            subprocess.run([ff, '-v', 'error', '-y', '-ss', '%.2f' % tc, '-i', src, '-frames:v', '1', '-vf', 'scale=%d:-2' % W, '-q:v', '4', out], capture_output=True)
        if os.path.exists(out): c['thumbs'].append('preview/thumbs/%s_%d.jpg' % (base, k)); c['at_s'].append(t)
print(json.dumps({'cams': cams, 'times': times, 'speakers': [s['name'] for s in pc.get('speakers', [])],
                  'backups': {s['name']: os.path.basename(s['audio_backup']['file']) for s in pc.get('speakers', []) if (s.get('audio_backup') or {}).get('file')}}, ensure_ascii=False))   # who104 #4：第二支麥（備援）
