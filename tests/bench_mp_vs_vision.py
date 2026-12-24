"""D1 比對：小安夾具三機同取樣點，MediaPipe（detect／landmark）vs Mac Vision（face_vision）。不是單元測試（檔名不以 test_ 開頭）。
~/venvs/editdesk/bin/python -I -X utf8 tests/bench_mp_vs_vision.py --fx <含 3 支 mp4 的資料夾（夾具 cp -c 複本）> --work <暫存資料夾> --vision <face_vision 執行檔> [--out _build/d1mp_bench.json]
稀疏點：每機 60 點（30 s 起每 15 s）→ 偵測率／漏偵測／兩引擎一致性／速度；密集段：每機 40 點（300 s 起每 0.5 s）→ 同一人臉框中心抖動。
量速度用同一批 JPEG（640 寬，同 face_detect 抽樣法）。Vision 計時含行程啟動（face_detect 也是每批叫一次）；MediaPipe 另報模型載入、純推論。"""
import json, math, os, re, statistics as st, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'core'))
CAMS = ['20260821_FX3_A7734', '20260821_FX3_B7733', '20260821_A7S7590']
LABEL = {'20260821_FX3_A7734': '小安(FX3_A)', '20260821_FX3_B7733': 'AMING(FX3_B)', '20260821_A7S7590': '全景(A7S)'}
SPARSE = [30 + 15 * i for i in range(60)]
DENSE = [300 + 0.5 * i for i in range(40)]
WIDTH = int(sys.argv[sys.argv.index('--width') + 1]) if '--width' in sys.argv else 640


def opt(n, d=None):
    a = sys.argv; return a[a.index(n) + 1] if n in a else d


def extract(fx, work):
    import shutil
    ff = shutil.which('ffmpeg') or '/opt/homebrew/bin/ffmpeg'; items = []
    for c in CAMS:
        for kind, ts in (('s', SPARSE), ('d', DENSE)):
            for t in ts:
                p = os.path.join(work, 'img', '%s_%s_%07.2f.jpg' % (c, kind, t)); os.makedirs(os.path.dirname(p), exist_ok=True)
                if not os.path.exists(p):
                    subprocess.run([ff, '-v', 'error', '-y', '-ss', '%.3f' % t, '-i', os.path.join(fx, c + '.mp4'), '-map', '0:v:0', '-an', '-sn', '-frames:v', '1', '-vf', 'scale=%d:-2' % WIDTH, '-q:v', '5', p], capture_output=True, timeout=60)
                items.append({'cam': c, 'kind': kind, 't': t, 'path': p})
    return [i for i in items if os.path.exists(i['path'])]


def timed(cmd, inp=None):
    """/usr/bin/time -l 包起來，回 (stdout, wall_s, peak_rss_mb)。"""
    t = time.time(); r = subprocess.run(['/usr/bin/time', '-l'] + cmd, input=inp, capture_output=True, timeout=1800); w = time.time() - t
    m = re.search(r'(\d+)\s+maximum resident set size', r.stderr.decode('utf-8', 'replace'))
    return r.stdout.decode('utf-8', 'replace'), w, round(int(m.group(1)) / 1048576, 1) if m else None


def run_vision(binp, items):
    out, w, rss = timed([binp, '-'], '\n'.join(i['path'] for i in items).encode())
    d = json.loads(out.strip().splitlines()[-1]); by = {x['path']: x for x in d['images']}
    _, w1, rss1 = timed([binp, '-'], items[0]['path'].encode())      # 單張＝行程啟動＋模型熱身
    return {i['path']: by.get(i['path'], {}).get('faces', []) for i in items}, {'total_s': round(w, 2), 'n': len(items), 'ms_per_img': round(w * 1000 / len(items), 1), 'startup_1img_s': round(w1, 2), 'rss_mb': rss}


def worker(mode, lst):
    import cv2, resource
    import mp_face
    tile = not mode.endswith('_full'); mode = mode.replace('_full', ''); paths = json.load(open(lst)); t0 = time.time(); eng = mp_face.load_engine(mode); load_s = time.time() - t0; res, ms = {}, []
    for p in paths:
        img = cv2.cvtColor(cv2.imread(p), cv2.COLOR_BGR2RGB); a = time.perf_counter(); res[p] = mp_face.analyze_rgb(eng, img, tile); ms.append((time.perf_counter() - a) * 1000)
    print(json.dumps({'res': res, 'load_s': round(load_s, 2), 'ms_per_img': round(sum(ms) / len(ms), 1), 'p90_ms': round(sorted(ms)[int(len(ms) * .9)], 1)}))


def run_mp(py, mode, items, work):
    lst = os.path.join(work, 'list.json'); json.dump([i['path'] for i in items], open(lst, 'w'))
    out, w, rss = timed([py, '-I', '-X', 'utf8', os.path.abspath(__file__), '--worker', mode, lst])
    d = json.loads(out.strip().splitlines()[-1]); d['total_s'] = round(w, 2); d['rss_mb'] = rss; d['n'] = len(items); return d.pop('res'), d


# ---------- 分析 ----------
def area(b): return (b[2] - b[0]) * (b[3] - b[1])
def center(b): return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
def iou(a, b):
    x1, y1, x2, y2 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3]); i = max(0, x2 - x1) * max(0, y2 - y1)
    return i / (area(a) + area(b) - i) if i > 0 else 0.0


def main_face(faces, min_score=0.0):
    fs = [f for f in faces if f.get('score', 1.0) >= min_score]
    return max(fs, key=lambda f: area(f['box'])) if fs else None


def jitter(res, items, cam):
    """密集段：追同一個人（第一格取最大臉，之後取離上一格框中心最近的臉）的框中心逐格位移（以框寬為單位 %）、框寬變動（%）；漏格會斷開、不計入該對。"""
    seq = sorted([(i['t'], res[i['path']]) for i in items if i['cam'] == cam and i['kind'] == 'd'], key=lambda x: x[0]); d, wd, got = [], [], 0; prev = None
    for t, fs in seq:
        if not fs: prev = None; continue
        f = min(fs, key=lambda f: math.hypot(center(f['box'])[0] - center(prev)[0], center(f['box'])[1] - center(prev)[1])) if prev else max(fs, key=lambda f: area(f['box']))
        got += 1; b = f['box']
        if prev is not None:
            (cx, cy), (px, py) = center(b), center(prev); w = (b[2] - b[0] + prev[2] - prev[0]) / 2
            d.append(math.hypot(cx - px, cy - py) / w * 100); wd.append(abs((b[2] - b[0]) - (prev[2] - prev[0])) / w * 100)
        prev = b
    q = lambda v, p: sorted(v)[min(len(v) - 1, int(len(v) * p))] if v else None
    return {'n_seq': len(seq), 'got': got, 'pairs': len(d), 'step_med': round(st.median(d), 2) if d else None, 'step_p90': round(q(d, .9), 2) if d else None, 'wchg_med': round(st.median(wd), 2) if wd else None}


def analyze(items, R):
    out = {}
    for c in CAMS:
        row = {}
        S = [i for i in items if i['cam'] == c and i['kind'] == 's']
        for e, res in R.items():
            n1 = sum(1 for i in S if res[i['path']]); row[e] = {'det_rate': round(n1 / len(S) * 100, 1), 'faces_total': sum(len(res[i['path']]) for i in S), 'jitter': jitter(res, items, c)}
        for a, b in (('vision', 'mp_landmark'), ('vision', 'mp_detect'), ('mp_detect', 'mp_landmark'), ('vision', 'mp_detect_full')):
            only_a = [i for i in S if R[a][i['path']] and not R[b][i['path']]]; only_b = [i for i in S if R[b][i['path']] and not R[a][i['path']]]
            pr = [(main_face(R[a][i['path']])['box'], main_face(R[b][i['path']])['box']) for i in S if R[a][i['path']] and R[b][i['path']]]
            ious = [iou(x, y) for x, y in pr]; cd = [math.hypot(center(x)[0] - center(y)[0], center(x)[1] - center(y)[1]) / (x[2] - x[0]) * 100 for x, y in pr]
            row['%s_vs_%s' % (a, b)] = {'only_a': [round(i['t']) for i in only_a], 'only_b': [round(i['t']) for i in only_b], 'both': len(ious), 'iou_med': round(st.median(ious), 3) if ious else None, 'iou_lt_0.5': sum(1 for x in ious if x < .5), 'cdist_med_pct_w': round(st.median(cd), 1) if cd else None}
        out[c] = row
    return out


def main():
    if '--worker' in sys.argv: return worker(opt('--worker'), sys.argv[-1])
    fx, work, vb = opt('--fx'), opt('--work'), opt('--vision'); os.makedirs(work, exist_ok=True)
    items = extract(fx, work); R, T = {}, {}
    R['vision'], T['vision'] = run_vision(vb, items)
    for m in ('landmark', 'detect', 'landmark_full', 'detect_full'): R['mp_' + m], T['mp_' + m] = run_mp(sys.executable, m, items, work)
    out = {'n_images': len(items), 'timing': T, 'cams': analyze(items, R), 'results': {e: {os.path.basename(p): v for p, v in r.items()} for e, r in R.items()}}
    json.dump(out, open(opt('--out', os.path.join(work, 'bench.json')), 'w'), ensure_ascii=False)
    print(json.dumps({k: out[k] for k in ('n_images', 'timing', 'cams')}, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
