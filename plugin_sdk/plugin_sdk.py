"""plugin_sdk —— L1 外掛的小工具（MIT）。只做一件事：讀 stdin 的請求 JSON、寫 stdout 的結果 JSON。
外掛 ↔ App 之間只有「指令＋JSON」一條路；這裡沒有（也不會有）任何讓外掛 import App 內部模組的東西。

最小外掛：
    import plugin_sdk as sdk
    @sdk.verb("hello")
    def hello(req):
        return sdk.result(message="你好", ops=[{"cmd": "reel.seek", "args": {"t": 1.0}}])
    sdk.main()

請求格式（stdin）：protocol／verb／args／app{version,lang,platform}／project{kind,dir,snapshot}（要 project.read）／selection{clips,t}／work_dir
結果格式（stdout）：ok／message／ops／items／errors／warnings。進度：stderr 一行 JSON {"progress":0.4,"text":"…"}。
"""
import json
import os
import sys

__all__ = ["verb", "main", "result", "fail", "progress", "text", "read_request", "work_path"]

_VERBS = {}


def verb(name):
    def deco(fn):
        _VERBS[name] = fn
        return fn
    return deco


def read_request():
    raw = sys.stdin.buffer.read().decode("utf-8")
    req = json.loads(raw) if raw.strip() else {}
    return req if isinstance(req, dict) else {}


def text(value, lang="zh-TW"):
    """三語文字取值：字串原樣；物件依語言、退回 zh-TW／en／第一個。"""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        for k in (lang, "zh-TW", "en"):
            if isinstance(value.get(k), str):
                return value[k]
        for v in value.values():
            if isinstance(v, str):
                return v
    return ""


def result(message=None, ops=None, items=None, warnings=None, errors=None, ok=True):
    out = {"ok": bool(ok)}
    if message is not None:
        out["message"] = message
    out["ops"] = ops or []
    out["items"] = items or []
    out["warnings"] = warnings or []
    out["errors"] = errors or []
    return out


def fail(error, **kw):
    r = result(ok=False, errors=[str(error)], **kw)
    r["error"] = str(error)
    return r


def progress(p, msg=""):
    sys.stderr.write(json.dumps({"progress": max(0.0, min(1.0, float(p))), "text": str(msg)}, ensure_ascii=False) + "\n")
    sys.stderr.flush()


def work_path(req, *parts):
    """work_dir 底下的路徑（外掛只能寫這裡）。"""
    base = os.path.abspath(req.get("work_dir") or ".")
    p = os.path.abspath(os.path.join(base, *parts))
    if p != base and not p.startswith(base + os.sep):
        raise ValueError("路徑要在 work_dir 裡")
    return p


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    name = argv[0] if argv else ""
    try:
        req = read_request()
        fn = _VERBS.get(name)
        out = fail("沒有這個動詞：%s" % name) if fn is None else fn(req)
        if out is None:
            out = result()
    except Exception as e:  # 外掛自己的錯誤也回成 JSON，不吐 traceback 給使用者
        out = fail("%s: %s" % (type(e).__name__, e))
    sys.stdout.write(json.dumps(out, ensure_ascii=False))
    sys.stdout.flush()
