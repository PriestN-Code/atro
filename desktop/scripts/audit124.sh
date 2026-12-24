#!/bin/bash
# audit124 回歸：彈出層／拉動邊緣／視窗大小。用法：scripts/audit124.sh <talk|reel-std|reel-vert> [輸出資料夾]
# 夾具：小安測試夾具（KACHA_FIXTURE，預設讀 tests/fixtures/kacha_fixture.txt）的 cp -c 複本；每次新 HOME；跑完殺行程、刪複本。結果 <輸出>/audit124_<模式>.json
set -u
MODE="${1:?talk|reel-std|reel-vert}"; OUT="${2:-$(cd "$(dirname "$0")/../.." && pwd)/_build/audit124}"; mkdir -p "$OUT"
R="$(cd "$(dirname "$0")/../.." && pwd)"; W="$(mktemp -d /tmp/a124.XXXXXX)"; FIX="${A124_FIXTURE:-${KACHA_FIXTURE:-$(sed "s#^~#$HOME#" "$R/tests/fixtures/kacha_fixture.txt")}}"
cp -c -R "$FIX" "$W/proj" || exit 1; mkdir -p "$W/home"
case "$MODE" in talk) LAY=talk; VL=std;; reel-std) LAY=reel; VL=std;; reel-vert) LAY=reel; VL=vert;; *) echo bad mode; exit 2;; esac
EDITDESK_HOME="$W/home" EDITDESK_ZONE="$R" EDITDESK_PROJECT="$W/proj" EDITDESK_LAYOUT=$LAY EDITDESK_VLAY=$VL EDITDESK_AUDIT124TEST=1 \
EDITDESK_BOOT=skip EDITDESK_PORT=${EDITDESK_PORT:-8801} EDITDESK_TEST_CHAT_CLI="$R/desktop/fixtures/fake_claude.js" EDITDESK_WIN=1470x900 \
  "$R/desktop/node_modules/.bin/electron" "$R/desktop" > "$W/electron.log" 2>&1 &
PID=$!; for i in $(seq 1 $(( ${A124_TIMEOUT_MIN:-120} * 12 ))); do sleep 5; kill -0 $PID 2>/dev/null || break; done
pkill -P $PID 2>/dev/null; kill $PID 2>/dev/null; sleep 2; pkill -f "$W" 2>/dev/null
cp "$W/home/logs/audit124.json" "$OUT/audit124_$MODE.json" 2>/dev/null; cp "$W/home/logs/a124_progress.txt" "$OUT/a124_progress_$MODE.txt" 2>/dev/null
rm -rf "$OUT/shots_$MODE"; mkdir -p "$OUT/shots_$MODE"; cp "$W/home/logs"/a124_*.png "$OUT/shots_$MODE/" 2>/dev/null; tail -20 "$W/electron.log" > "$OUT/electron_tail_$MODE.txt"
rm -rf "$W"; echo "done $MODE → $OUT"
