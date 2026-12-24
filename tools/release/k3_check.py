#!/usr/bin/env python3
"""K3「預設引擎走 Rust」事後檢查（計畫 §2.3 K3）。只讀專案資料夾，不跑任何東西。打包版跑完 S1 後對那個專案跑。

用法：python3 -I tools/release/k3_check.py <專案資料夾> [--app-home <隔離的 App 資料夾>] [--app-log <app.log>] [--require 模組,模組…]
  該走 atro-alg 的模組＝run_state.json 裡「完成」步驟對應的模組（switch→speaker_switch…）＋ --require 指定的。
  --app-home：打包版測試用的 EDITDESK_HOME（讀裡面的 logs/app.log）；不給就不查 app.log。
結束碼：0＝全部 PASS（可有 WARN）、1＝有 FAIL、2＝用法錯誤。

證據：①<專案>/.alg/<模組>.in.json 存在（atro-alg 的輸入清單＝真的走 Rust 那條路）②logs/alg_fallback.jsonl 不存在或空
      ③run_logs／app.log 沒有「[alg]…改用 Python」「alg fallback to python」④專案設定沒有把引擎改成 py。
限制：清單只證明「前處理有跑」，要配合 ②③（沒退回）才等於結果是 Rust 算的。結束碼 3 → 重做前處理再跑（log 的「輸入清單沒有 …」）是設計內，不算退回。
"""
import argparse, datetime, json, os, re, sys

STEP_MOD = {'cam_check': 'cam_assign', 'switch': 'speaker_switch', 'cleanup': 'talk_cleanup', 'cuts': 'cut_refine',   # 訪談
            'windows': 'funnel', 'select': 'select_pipeline', 'decide': 'decide', 'pacing': 'draft_cutlist'}           # 短片
FALLBACK = re.compile(r'\[alg\].*改用 Python|alg fallback to python|改用 Python 版')
ROWS = []


def add(st, item, msg):
    ROWS.append((st, item, msg))


def jload(p):
    try:
        with open(p, encoding='utf-8') as f: return json.load(f)
    except (OSError, ValueError): return None


def grep(path):
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            return [l.strip()[:160] for l in f if FALLBACK.search(l)]
    except OSError: return []


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('project'); ap.add_argument('--app-home'); ap.add_argument('--app-log'); ap.add_argument('--require', default='')
    a = ap.parse_args()
    proj = os.path.abspath(a.project)
    spec = jload(os.path.join(proj, 'project.json'))
    if spec is None: print('找不到或讀不了 %s/project.json' % proj); sys.exit(2)
    state = jload(os.path.join(proj, 'run_state.json')) or {}
    steps = state.get('steps') or {}

    # 該走 atro-alg 的模組
    need = {}                                                      # 模組 → 步驟紀錄（--require 的沒有步驟＝None）
    for sid, mod in STEP_MOD.items():
        r = steps.get(sid) or {}
        if r.get('state') == 'done':
            if sid == 'select' and r.get('simple'): add('WARN', mod, '這步是「簡化挑選」（%s），仍應有輸入清單' % r.get('simple'))
            need[mod] = r
        elif r.get('state') == 'failed':
            add('FAIL', mod, '步驟 %s 失敗：%s' % (sid, str(r.get('note'))[:100]))
    for mod in filter(None, (x.strip() for x in a.require.split(','))):
        need.setdefault(mod, None)
    if not need: add('FAIL', '涵蓋', '沒有任何該走 atro-alg 的步驟完成（也沒給 --require），這個專案證明不了什麼')

    # ① 輸入清單
    algd = os.path.join(proj, '.alg')
    for mod, rec in need.items():
        p = os.path.join(algd, mod + '.in.json')
        d = jload(p)
        if not d: add('FAIL', mod, '.alg/%s.in.json 不存在或壞掉＝atro-alg 沒被叫到' % mod); continue
        if d.get('module') != mod: add('FAIL', mod, '清單內 module=%r 不符' % d.get('module')); continue
        t0 = None
        if rec:
            t0 = rec.get('started_at')
            if t0 is None and rec.get('started'):
                try: t0 = datetime.datetime.fromisoformat(str(rec['started'])).timestamp()
                except ValueError: pass
        if t0 and os.path.getmtime(p) < t0 - 2:
            add('WARN', mod, '清單比這次步驟開始時間舊（可能是上一次留下的；用乾淨副本重跑才算數）')
        else:
            add('PASS', mod, '有輸入清單（proto %s）' % d.get('proto'))
    extra = sorted(f[:-len('.in.json')] for f in (os.listdir(algd) if os.path.isdir(algd) else []) if f.endswith('.in.json'))
    add('INFO', '清單', '.alg/ 內：%s' % (' '.join(extra) or '（沒有）'))

    # ② 退回紀錄
    fp = os.path.join(proj, 'logs', 'alg_fallback.jsonl')
    lines = []
    if os.path.exists(fp):
        with open(fp, encoding='utf-8', errors='replace') as f: lines = [l for l in f if l.strip()]
    if lines:
        agg = {}
        for l in lines:
            try: x = json.loads(l); k = '%s/%s(%s)' % (x.get('module'), x.get('reason'), x.get('via'))
            except ValueError: k = '壞行'
            agg[k] = agg.get(k, 0) + 1
        add('FAIL', '退回紀錄', 'alg_fallback.jsonl 有 %d 行：%s' % (len(lines), '、'.join('%s×%d' % kv for kv in agg.items())))
    else:
        add('PASS', '退回紀錄', 'alg_fallback.jsonl %s' % ('是空的' if os.path.exists(fp) else '不存在'))

    # ③ log 字樣
    rl = os.path.join(proj, 'run_logs')
    logs = [os.path.join(rl, f) for f in sorted(os.listdir(rl))] if os.path.isdir(rl) else []
    logs = [p for p in logs if p.endswith(('.log', '.txt'))]
    hits = ['%s: %s' % (os.path.basename(p), l) for p in logs for l in grep(p)]
    if hits: add('FAIL', 'run_logs', '%d 行退回字樣，例：%s' % (len(hits), hits[0]))
    elif logs: add('PASS', 'run_logs', '%d 個紀錄檔沒有「改用 Python」' % len(logs))
    else: add('WARN', 'run_logs', '沒有任何紀錄檔')
    al = a.app_log or (os.path.join(a.app_home, 'logs', 'app.log') if a.app_home else None)
    if not al: add('SKIP', 'app.log', '沒給 --app-home／--app-log（打包版測試一定要給：App 直接叫 atro-alg 的退回只寫在這裡與 jsonl）')
    elif not os.path.isfile(al): add('FAIL', 'app.log', '找不到 %s' % al)
    else:
        h = grep(al)
        add('FAIL' if h else 'PASS', 'app.log', ('%d 行退回字樣，例：%s' % (len(h), h[0])) if h else '沒有退回字樣')

    # ④ 引擎設定
    eng = ((spec.get('alg') or {}).get('engine') or {})
    py = sorted(k for k, v in eng.items() if str(v).lower() != 'rust') if isinstance(eng, dict) else []
    add('FAIL' if py else 'PASS', '引擎設定', ('project.json alg.engine 把這些改掉了（不是預設引擎）：%s' % ' '.join(py)) if py else '沒有覆寫（預設 rust）')

    print('K3 預設引擎走 Rust：%s' % os.path.basename(proj))
    for st, item, msg in ROWS: print('%-4s %-16s %s' % (st, item, msg))
    n = {k: sum(1 for r in ROWS if r[0] == k) for k in ('PASS', 'WARN', 'FAIL', 'SKIP')}
    print('結果：PASS %(PASS)d／WARN %(WARN)d／FAIL %(FAIL)d／SKIP %(SKIP)d' % n)
    sys.exit(1 if n['FAIL'] else 0)


if __name__ == '__main__':
    main()
