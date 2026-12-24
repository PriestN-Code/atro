"""通用 harness：規格檔＋剪輯清單＋驗證腳本＋進度表。
用法（--project 指向專案資料夾，內含 project.json、cutlist.json、progress.json）：
  python -I core\\harness.py --project projects\\xxx status
  python -I core\\harness.py --project projects\\xxx verify [S1_cutlist_pacing|S2_media_in_range|S3_export_spec|S4_no_black|all]
        [--mp4 成片路徑] [--cutlist 草稿清單路徑（只驗證，不寫進度）]
只有驗證通過才會把進度表標成 pass。"""
import datetime as dt, json, os, re, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import parse_project, load_json, load_spec, load_tools, fps, source_path

sys.stdout.reconfigure(encoding='utf-8')
PROJ, ARGS = parse_project()
spec, tools = load_spec(PROJ), load_tools()
FPS = fps(spec)
P = lambda n: os.path.join(PROJ, n)


def pop_flag(name):
    if name in ARGS:
        i = ARGS.index(name)
        v = ARGS[i + 1]
        del ARGS[i:i + 2]
        return v
    return None


DRY_CUT = pop_flag('--cutlist')
MP4 = pop_flag('--mp4') or P(spec['output'].get('file', 'output.mp4'))
CUT_P = DRY_CUT or P('cutlist.json')
if not DRY_CUT and not os.path.exists(CUT_P) and os.path.exists(P('cutlist_draft.json')): CUT_P = P('cutlist_draft.json')   # REEL 一鍵流程沒「採用草稿」：驗草稿（同 export_timeline）
if not os.path.exists(CUT_P): sys.exit('找不到剪輯清單 %s（先跑「機位切換」「套用剪輯」）' % CUT_P)
cut = load_json(CUT_P)


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace')


def s1_cutlist_pacing():
    if '訪談' in str(spec.get('mode', '')) or 'pacing' not in spec:   # 長片不驗節奏：S1 的門檻是短片用的（2026-11-01）
        return True, '長片不驗節奏（S1 只用於短片）'
    pc, o = spec['pacing'], spec['output']
    secs = [c['frames'] / FPS for c in cut['clips']]
    total, n = sum(secs), len(secs)
    errs = []
    if o.get('target_enabled', True) and abs(total - o['target_seconds']) > o['duration_tolerance_s']:
        errs.append('總長 %.2fs，目標 %.1fs±%.1f' % (total, o['target_seconds'], o['duration_tolerance_s']))
    avg = total / n
    if abs(avg - pc['avg_clip_s_target']) > pc['avg_clip_s_tolerance']:
        errs.append('平均 %.2fs，目標 %.1fs±%.1f' % (avg, pc['avg_clip_s_target'], pc['avg_clip_s_tolerance']))
    hard = [c['id'] for c, s in zip(cut['clips'], secs) if s > pc['max_clip_s_hard']]
    if hard:
        errs.append('超過硬上限 %.1fs：id %s' % (pc['max_clip_s_hard'], hard))
    over = sum(1 for s in secs if s > pc['max_clip_s_soft'])
    if over / n > pc['soft_over_ratio_max']:
        errs.append('超過 %.1fs 的有 %d/%d 段（上限比例 %.0f%%）' % (pc['max_clip_s_soft'], over, n, pc['soft_over_ratio_max'] * 100))
    return (not errs), '%d 段，總長 %.2fs，平均 %.2fs；' % (n, total, avg) + ('；'.join(errs) if errs else '符合節奏規格')


def durations():
    cache = P('cache_durations.json')
    d = load_json(cache) if os.path.exists(cache) else {}
    for c in cut['clips']:
        if not c.get('source') and c.get('camera') == 'blank': continue          # 黑畫面（2026-11-07）：沒有來源檔
        p = source_path(spec, c)
        if p not in d and os.path.exists(p):
            r = run([tools['ffprobe'], '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', p])
            d[p] = float(r.stdout.strip()) if r.stdout.strip() else None
    json.dump(d, open(cache, 'w', encoding='utf-8'), indent=1)
    return d


def s2_media_in_range():
    d, errs = durations(), []
    for c in cut['clips']:
        if not c.get('source') and c.get('camera') == 'blank': continue          # 黑畫面（2026-11-07）：沒有來源檔，不檢查
        p = source_path(spec, c)
        if not os.path.exists(p):
            errs.append('id %s 找不到 %s' % (c['id'], os.path.basename(p)))
        elif d.get(p) is None or c['in_s'] + c['frames'] / FPS > d[p]:
            errs.append('id %s 超出 %s 長度' % (c['id'], os.path.basename(p)))
    return (not errs), ('；'.join(errs) if errs else '%d 段素材皆存在且範圍內' % len(cut['clips']))


def s3_export_spec():
    if not os.path.exists(MP4):
        return False, '找不到整支 ' + MP4
    o, errs = spec['output'], []
    r = run([tools['ffprobe'], '-v', 'error', '-show_entries', 'stream=codec_type,width,height,r_frame_rate,duration', '-of', 'json', MP4])
    st = json.loads(r.stdout)['streams']
    v = next((s for s in st if s['codec_type'] == 'video'), None)
    if not v:
        return False, '沒有影像軌'
    if (v['width'], v['height']) != (o['width'], o['height']):
        errs.append('尺寸 %sx%s' % (v['width'], v['height']))
    n, dn = map(int, v['r_frame_rate'].split('/'))
    if abs(n / dn - FPS) > 0.01:
        errs.append('幀率 %.3f' % (n / dn))
    if o.get('target_enabled', True) and abs(float(v['duration']) - o['target_seconds']) > o['duration_tolerance_s']:
        errs.append('長度 %.2fs' % float(v['duration']))
    if not any(s['codec_type'] == 'audio' for s in st):
        errs.append('沒有音軌')
    return (not errs), ('；'.join(errs) if errs else '尺寸／幀率／長度／音軌符合規格')


def s4_no_black():
    if not os.path.exists(MP4):
        return False, '找不到整支 ' + MP4
    t, bad = 0.0, []
    for c in cut['clips']:
        dur = c['frames'] / FPS
        r = run([tools['ffmpeg'], '-hide_banner', '-ss', '%.3f' % (t + dur / 2), '-i', MP4, '-frames:v', '1',
                 '-vf', 'signalstats,metadata=print:key=lavfi.signalstats.YAVG', '-f', 'null', '-'])
        m = re.search(r'YAVG=([0-9.]+)', r.stderr)
        y = float(m.group(1)) if m else -1
        if y < spec['black_frame_min_yavg']:
            bad.append('id %s(%.0f)' % (c['id'], y))
        t += dur
    return (not bad), ('偏黑：' + ', '.join(bad) if bad else '%d 段中點亮度皆正常' % len(cut['clips']))


def main():
    prog = load_json(P('progress.json')) if os.path.exists(P('progress.json')) else {'steps': [{'id': 'S1_cutlist_pacing', 'status': 'todo'}, {'id': 'S2_media_in_range', 'status': 'todo'}]}   # 新專案沒有 progress.json：預設只驗 S1 節奏、S2 素材範圍（S3/S4 要有成片 mp4）
    if not ARGS or ARGS[0] == 'status':
        for s in prog['steps']:
            print('%-4s %-30s %s  %s' % ({'pass': 'PASS', 'fail': 'FAIL', 'todo': 'todo'}[s['status']], s['id'], s.get('checked', ''), s.get('detail', '')))
        return
    want = ARGS[1] if len(ARGS) > 1 else 'all'
    fns = {'S1_cutlist_pacing': s1_cutlist_pacing, 'S2_media_in_range': s2_media_in_range,
           'S3_export_spec': s3_export_spec, 'S4_no_black': s4_no_black}
    for s in prog['steps']:
        if s['id'] in fns and want in ('all', s['id']):
            ok, detail = fns[s['id']]()
            s['status'], s['detail'], s['checked'] = 'pass' if ok else 'fail', detail, dt.datetime.now().strftime('%Y-%m-%d %H:%M')
            print(('PASS ' if ok else 'FAIL ') + s['id'] + ' - ' + detail)
    if not DRY_CUT:
        json.dump(prog, open(P('progress.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


main()
