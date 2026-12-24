"""flow125：匯入→可以剪 的後端階段計時＋記憶體峰值驅動。
用法：EDITDESK_PROJECTS=<暫存> python3 tests/flow125/timeline.py <素材資料夾> <talk|reel> <輸出jsonl> [群組...]
素材只讀（呼叫者先 cp -c 複本）；每秒取樣 run_state.json 的步驟狀態轉換與整棵子行程樹 RSS，輸出摘要到 jsonl。"""
import json, os, subprocess, sys, time, glob
Z = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PY = os.path.expanduser('~/venvs/editdesk/bin/python')
media, mode, out = sys.argv[1:4]; groups = sys.argv[4:] or ['analyze']
def log(**k):
    k['t'] = round(time.time(), 1); open(out, 'a').write(json.dumps(k, ensure_ascii=False) + '\n'); print(json.dumps(k, ensure_ascii=False)[:300], flush=True)
def tree_rss(pid):
    try:
        ps = subprocess.run(['ps', '-axo', 'pid=,ppid=,rss='], capture_output=True, text=True).stdout.split()
    except Exception: return 0
    rows = [(int(ps[i]), int(ps[i+1]), int(ps[i+2])) for i in range(0, len(ps) - 2, 3)]
    kids = {pid}; ch = True
    while ch:
        ch = False
        for p, pp, r in rows:
            if pp in kids and p not in kids: kids.add(p); ch = True
    return sum(r for p, pp, r in rows if p in kids) / 1024
def run(cmd, label, poll=None):
    t0 = time.time(); p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=os.environ)
    peak = 0; last = {}; stamps = []
    while p.poll() is None:
        peak = max(peak, tree_rss(p.pid))
        if poll:
            try:
                st = json.load(open(poll)); cur = {k: (v.get('status'), v.get('phase')) for k, v in (st.get('steps') or {}).items()} if isinstance(st.get('steps'), dict) else {}
                for k, v in cur.items():
                    if last.get(k) != v: stamps.append((k, v, round(time.time() - t0, 1)))
                last = cur
            except Exception: pass
        time.sleep(1)
    o = p.stdout.read()
    log(stage=label, secs=round(time.time() - t0, 1), peak_mb=round(peak), rc=p.returncode, transitions=stamps, tail=o[-400:])
    return o
env_ok = os.environ.get('EDITDESK_PROJECTS')
assert env_ok, '先設 EDITDESK_PROJECTS（暫存專案根）'
run([PY, '-X', 'utf8', f'{Z}/core/new_project.py', '--suggest', '--media', media, '--mode', mode], 'suggest（選資料夾→掃描→確認視窗內容）')
o = run([PY, '-X', 'utf8', f'{Z}/core/new_project.py', '--media', media, '--mode', mode], 'create（建專案，含自動判斷角色）')
proj = json.loads(o.strip().splitlines()[-1])['project']; log(project=proj)
for g in groups:
    run([PY, '-I', f'{Z}/core/run_pipeline.py', '--project', proj, '--group', g], f'group:{g}', poll=os.path.join(proj, 'run_state.json'))
run([PY, '-I', f'{Z}/core/run_pipeline.py', '--project', proj, '--list'], 'list')
