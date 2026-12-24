"""輸出前檢查清單（官方示範外掛，L1、唯讀）。只用 Python 標準庫＋plugin_sdk，只讀請求裡的公開 snapshot，只回 reel.seek 跳轉。
snapshot 公開格式 v1：{format:1, kind:'reel', total_s, output:{width,height}, clips:[{id,start_s,dur_s,...}],
                     music:[{id,start_s,in_s,dur_s?,kind?}], settings:{captions:{style:{pos,x,y}}, audio:{loudnorm,lufs}, export:{preset, platforms?}},
                     targets?:{平台鍵:{name, safe:{top,bot,l,r}, limits}}（exp12 起 App 帶勾選平台的規格；舊版 App 沒有＝不檢查字幕位置）}"""
import plugin_sdk as sdk

MIN_CLIP = 0.5
LOUD_TARGET, LOUD_TOL = -14.0, 2.0

STR = {
    "zh-TW": {"short": "第 {n} 段只有 {d} 秒（太短）", "cap": "字幕位置超出 {p} 安全框", "gap": "第 {a}、{b} 段之間空了 {d} 秒（黑畫面）",
              "music": "音樂比影片短 {d} 秒", "lnoff": "響度標準化是關的", "lnoff2": "響度目標 {v} LUFS，離 {t} 差 {d}",
              "none": "沒有發現問題", "found": "找到 {n} 個問題", "empty": "沒有片段可以檢查", "nosnap": "沒有收到專案資料"},
    "en": {"short": "Clip {n} is only {d}s (too short)", "cap": "Captions outside the {p} safe frame", "gap": "{d}s gap between clips {a} and {b} (black frames)",
           "music": "Music is {d}s shorter than the video", "lnoff": "Loudness normalization is off", "lnoff2": "Loudness target {v} LUFS is {d} off {t}",
           "none": "No problems found", "found": "{n} problem(s) found", "empty": "No clips to check", "nosnap": "No project data received"},
    "ja": {"short": "クリップ{n}は{d}秒しかありません", "cap": "字幕が{p}セーフフレーム外です", "gap": "クリップ{a}と{b}の間に{d}秒の空き",
           "music": "音楽が動画より{d}秒短い", "lnoff": "ラウドネス正規化がオフです", "lnoff2": "ラウドネス目標{v}LUFSが{t}から{d}ずれています",
           "none": "問題は見つかりませんでした", "found": "{n}件の問題", "empty": "チェックするクリップがありません", "nosnap": "プロジェクトデータがありません"},
}


def r1(x):
    return ("%.2f" % x).rstrip("0").rstrip(".")


@sdk.verb("check")
def check(req):
    S = STR.get((req.get("app") or {}).get("lang"), STR["zh-TW"])
    snap = (req.get("project") or {}).get("snapshot")
    if not isinstance(snap, dict):
        return sdk.fail(S["nosnap"])
    clips = [c for c in snap.get("clips") or [] if isinstance(c, dict)]
    if not clips:
        return sdk.result(message=S["empty"])
    st = snap.get("settings") or {}
    items = []

    def add(t, kind, text):
        items.append({"t": round(float(t), 3), "kind": kind, "text": text})

    sdk.progress(0.2, "clips")
    for i, c in enumerate(clips, 1):
        d, t0 = float(c.get("dur_s") or 0), float(c.get("start_s") or 0)
        if d < MIN_CLIP:
            add(t0, "warn", S["short"].format(n=i, d=r1(d)))
    for i in range(len(clips) - 1):
        a, b = clips[i], clips[i + 1]
        gap = float(b.get("start_s") or 0) - (float(a.get("start_s") or 0) + float(a.get("dur_s") or 0))
        if gap > 0.04:
            add(float(a.get("start_s") or 0) + float(a.get("dur_s") or 0), "warn", S["gap"].format(a=i + 1, b=i + 2, d=r1(gap)))
    sdk.progress(0.5, "captions")
    cap = (st.get("captions") or {})
    style = cap.get("style") or {}
    tg = snap.get("targets") if isinstance(snap.get("targets"), dict) else {}   # 安全框由 App 帶（平台規格表），外掛不抄數字
    x, y = style.get("x"), style.get("y")
    if cap.get("enabled", True) and style.get("pos") == "custom" and isinstance(x, (int, float)) and isinstance(y, (int, float)):
        for k, t in tg.items():
            z = (t or {}).get("safe") or {}
            if all(isinstance(z.get(n), (int, float)) for n in ("l", "r", "top", "bot")) and not (z["l"] <= x * 1080 <= z["r"] and z["top"] <= y * 1920 <= z["bot"]):
                add(0, "warn", S["cap"].format(p=(t or {}).get("name") or k))
    sdk.progress(0.7, "music")
    total = float(snap.get("total_s") or 0)
    for m in snap.get("music") or []:
        if not isinstance(m, dict) or m.get("kind") == "sfx" or m.get("mute"):
            continue
        if isinstance(m.get("dur_s"), (int, float)):
            end = float(m.get("start_s") or 0) + float(m["dur_s"]) - float(m.get("in_s") or 0)
            if total - end > 0.5:
                add(end, "warn", S["music"].format(d=r1(total - end)))
    au = st.get("audio") or {}
    if au.get("loudnorm") is False:
        add(0, "info", S["lnoff"])
    elif isinstance(au.get("lufs"), (int, float)) and abs(au["lufs"] - LOUD_TARGET) > LOUD_TOL:
        add(0, "info", S["lnoff2"].format(v=r1(au["lufs"]), t=int(LOUD_TARGET), d=r1(abs(au["lufs"] - LOUD_TARGET))))
    items.sort(key=lambda x: x["t"])
    msg = S["found"].format(n=len(items)) if items else S["none"]
    return sdk.result(message=msg, items=items)


sdk.main()
