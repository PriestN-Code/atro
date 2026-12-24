"""通用候選窗口產生器：掃描 media.dir 的影片，每隔 selection.stride_s 秒取一個 selection.window_s 秒的窗口。
需要依訊號（GPS、功率、場景偵測…）挑窗口時，另寫模組產生同格式的 windows.json（例如 modules\\gopro_garmin）。
O3（D3）：沒指定 --stride／--out 時先跑速度漏斗（core/funnel.py --layer full：L0 去重、L1 畫質聲音、L2 臉、排序取前 4×目標長度），
  windows.json 帶 tag（l3＝進千問名單、low＝之後補做）；漏斗失敗或 EDITDESK_FUNNEL=0 → 退回下面的固定間隔切法。
python -I core\\gen_windows.py --project <專案資料夾> [--stride 秒] [--out windows.json]"""
import glob, json, os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common

sys.stdout.reconfigure(encoding='utf-8')
PROJ, args = common.parse_project()
spec, tools = common.load_spec(PROJ), common.load_tools()
sel = spec['selection']
stride = float(args[args.index('--stride') + 1]) if '--stride' in args else sel.get('stride_s', 30)
out = args[args.index('--out') + 1] if '--out' in args else 'windows.json'
dur = sel.get('window_s', 2.0)
if '--stride' not in args and '--out' not in args and os.environ.get('EDITDESK_FUNNEL') != '0':
    _here = os.path.dirname(os.path.abspath(__file__)); _fp = os.path.join(_here, 'funnel.py')
    _cmd = [_fp] if os.path.exists(_fp) else [os.path.join(_here, 'alg_prepare.py'), 'run', 'funnel']     # 公開版沒有 funnel.py：開源前處理 → atro-alg（沒有 atro-alg＝失敗，照下面改用固定間隔）
    r = subprocess.run([sys.executable, '-I', '-X', 'utf8'] + _cmd + ['--project', PROJ, '--layer', 'full'])
    try: ok = r.returncode == 0 and any(w.get('tag') in ('l3', 'low') for w in json.load(open(os.path.join(PROJ, 'windows.json'), encoding='utf-8')))
    except Exception: ok = False
    if ok: sys.exit(0)
    print('FUNNEL_FALLBACK 漏斗沒跑成功（rc=%s），改用固定間隔切窗' % r.returncode, flush=True)
EDGE = 2.0  # 跳過每支檔頭尾各 2 秒
pat = spec['media'].get('glob', '*.mp4')
MD = common.media_dir(spec)                                         # media.dir 可寫成 {"windows":…,"mac":…}
ci = ''.join('[%s%s]' % (c.lower(), c.upper()) if c.isalpha() else c for c in pat)   # Mac／Linux 的 glob 分大小寫，照 Windows 不分（*.MP4 也抓 .mp4）
files = [os.path.join(MD, f) for f in spec['media'].get('files') or []] or sorted(f for f in glob.glob(os.path.join(MD, ci)))   # new_project 列的全部影片（子資料夾、混合副檔名）
import xmp_sidecar
files = [f for f in files if not xmp_sidecar.is_sidecar(f)]   # 0.5.87：素材旁邊的分析紀錄 .xmp（glob 寫成 * 時會被抓到）不是素材
wins = []
for f in files:
    r = subprocess.run([tools['ffprobe'], '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', f],
                       capture_output=True, text=True)
    try:
        total = float(r.stdout.strip())
    except ValueError:
        continue
    t = EDGE
    if dur <= total < dur + 2 * EDGE: t = (total - dur) / 2; wins.append({'id': len(wins), 'source': os.path.relpath(f, MD), 't_s': round(t, 2), 'dur_s': dur, 'tag': 'short'}); continue   # 短片：取中間一個窗口
    while t + dur + EDGE <= total:
        wins.append({'id': len(wins), 'source': os.path.relpath(f, MD), 't_s': round(t, 2),
                     'dur_s': dur, 'tag': 'stride'})
        t += stride
json.dump(wins, open(os.path.join(PROJ, out), 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
print(len(files), '支影片，', len(wins), '個窗口 →', out)
