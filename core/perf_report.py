"""印 logs/perf.jsonl 的摘要（D2）。
python -I -X utf8 core/perf_report.py --project <專案> [--run <代號>|--tag <標籤>|--all] [--top N] [--json]
預設只看最近一次 run（perf.RUN＝時間＋pid）；--tag 取該標籤的所有 run；--all 全部。
每一層：筆數、總耗時、平均／中位／p95／最大、記憶體峰值（本程序 rss_mb、子程序 child_mb）、沿用（cached）幾筆；再列最慢的 N 筆素材。"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common, perf

LAYER_NAME = {'scan': '既有掃描（ffprobe）', 'l0': 'L0 指紋／中繼資料', 'l0_total': 'L0 合計', 'l1v': 'L1 畫面', 'l1a': 'L1 聲音', 'l1_total': 'L1 合計'}


def pct(xs, p):
    if not xs: return 0.0
    xs = sorted(xs); k = (len(xs) - 1) * p; f = int(k); c = min(f + 1, len(xs) - 1)
    return xs[f] + (xs[c] - xs[f]) * (k - f)


def summarize(recs):
    """recs → {layer: {n, cached, total_s, mean_s, p50_s, p95_s, max_s, rss_mb, child_mb, slowest:[(item, s)]}}（保持第一次出現的層順序）。"""
    by = {}
    for r in recs: by.setdefault(r.get('layer', '?'), []).append(r)
    out = {}
    for layer, rs in by.items():
        real = [r for r in rs if not r.get('cached')]; ss = [r['s'] for r in real]
        out[layer] = {'n': len(rs), 'cached': len(rs) - len(real), 'total_s': round(sum(ss), 2), 'mean_s': round(sum(ss) / len(ss), 3) if ss else 0.0,
                      'p50_s': round(pct(ss, 0.5), 3), 'p95_s': round(pct(ss, 0.95), 3), 'max_s': round(max(ss), 3) if ss else 0.0,
                      'rss_mb': max([r['rss_mb'] for r in rs if r.get('rss_mb')] or [0]), 'child_mb': max([r['child_mb'] for r in rs if r.get('child_mb')] or [0]),
                      'slowest': [(r.get('item') or '—', r['s']) for r in sorted(real, key=lambda r: -r['s'])[:5]]}
    return out


def pick(recs, run=None, tag=None, all_=False):
    if all_: return recs
    if run: return [r for r in recs if r.get('run') == run]
    if tag: return [r for r in recs if r.get('tag') == tag]
    runs = []
    for r in recs:
        if r.get('run') not in runs: runs.append(r.get('run'))
    return [r for r in recs if r.get('run') == runs[-1]] if runs else []


def fmt_s(s):
    return '%.1f 秒' % s if s < 120 else '%d 分 %02d 秒' % (s // 60, s % 60)


def main(argv):
    proj, rest = common.parse_project(argv)
    def opt(n, d=None): return rest[rest.index(n) + 1] if n in rest else d
    recs = pick(perf.read(proj), opt('--run'), opt('--tag'), '--all' in rest)
    top = int(opt('--top', 5)); S = summarize(recs)
    if '--json' in rest: print(json.dumps(S, ensure_ascii=False)); return 0
    if not recs: print('沒有量測紀錄：%s' % perf.log_path(proj)); return 0
    runs = sorted({r.get('run') for r in recs}); tags = sorted({r.get('tag') for r in recs if r.get('tag')})
    print('量測紀錄：%s　（%d 筆；run：%s%s）' % (perf.log_path(proj), len(recs), '、'.join(runs[:3]) + ('…' if len(runs) > 3 else ''), '；標籤：' + '、'.join(tags) if tags else ''))
    print('%-22s %5s %5s %10s %8s %8s %8s %8s %8s %8s' % ('層', '筆數', '沿用', '總耗時', '平均', '中位', 'p95', '最大', '本程序MB', '子程序MB'))
    for layer, s in S.items():
        name = LAYER_NAME.get(layer) or ('步驟 ' + layer[5:] if layer.startswith('step:') else layer)
        print('%-22s %5d %5d %10s %7.2fs %7.2fs %7.2fs %7.2fs %8s %8s' % (name[:22], s['n'], s['cached'], fmt_s(s['total_s']), s['mean_s'], s['p50_s'], s['p95_s'], s['max_s'], s['rss_mb'] or '—', s['child_mb'] or '—'))
    steps = {k: v for k, v in S.items() if k.startswith('step:')}
    if steps: print('\n流程步驟合計：%s' % fmt_s(sum(v['total_s'] for v in steps.values())))
    for layer in ('l1v', 'l1a', 'l0', 'scan'):
        if layer in S and S[layer]['slowest'] and top:
            print('\n最慢（%s）：' % (LAYER_NAME.get(layer, layer)) + '；'.join('%s %.1fs' % (i, s) for i, s in S[layer]['slowest'][:top]))
    return 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main(sys.argv[1:]))
