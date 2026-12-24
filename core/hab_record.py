"""剪輯習慣「記錄」的公開入口（拆法 D，2026-12-05）：手動剪／加回／換機位／拖接點 → 追加一筆到 <專案>/habits/events.jsonl。
python -I core/hab_record.py --project <專案> --record '<事件 JSON>'（或事件 JSON 檔路徑）
輸出一行 JSON {ok, event}（失敗 {ok:false, error}）。只用開源的 common.hab_record（記錄與存取）；學習／套用／略過／還原（habits_learn）才需要 Atro 演算法元件。
公開版沒有保密的 habits_learn.py，所以 desktop/main.js 的記錄一律叫這支（私有版行為與舊的 habits_learn.py --record 相同）。"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common


def main(argv):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    PROJ, args = common.parse_project(argv)
    try:
        v = args[args.index('--record') + 1]; ev = json.loads(open(v, encoding='utf-8').read() if os.path.exists(v) else v)
        r = common.hab_record(PROJ, ev); out = {'ok': bool(r), 'event': r}
    except Exception as e:
        out = {'ok': False, 'error': '%s: %s' % (type(e).__name__, e)}
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
