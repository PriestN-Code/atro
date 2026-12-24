#!/bin/bash
# hb1124 真人行為驗證啟動器（Mac 版，對應 hb1124.ps1／hb1124_b.ps1）。只測不修；每次新時間戳資料夾。
# 用法：hb1124.sh <P05|P07|P11> [talk|reel-std|reel-vert] [階段 1|2|3…] [既有產物夾]
#  P05／P07 走 hb1124_b.js（P05 開 EDITDESK_FAKE_MIC），P11 走 hb1124.js（分階段，同 HOME 同專案多次啟動）。
# 夾具：小安測試夾具（KACHA_FIXTURE，預設讀 tests/fixtures/kacha_fixture.txt）的 cp -c 複本，複本內排除 run_state.json／run_logs／proxies.json。
# 只記並只關自己的 PID（寫 <產物夾>/electron.pid）。
set -u
ID="${1:?P05|P07|P11}"; LAYOUT="${2:-reel-std}"; PHASE="${3:-1}"; DIR="${4:-}"
R="$(cd "$(dirname "$0")/../.." && pwd)"; FIX="${HB_FIXTURE:-${KACHA_FIXTURE:-$(sed "s#^~#$HOME#" "$R/tests/fixtures/kacha_fixture.txt")}}"
if [ -n "$DIR" ]; then W="$DIR"; else W="$R/_build/hb1124/${ID}_$(date +%Y%m%d_%H%M%S)"; fi
mkdir -p "$W/home" "$W/projects" "$W/shots"
if [ ! -d "$W/proj" ]; then cp -c -R "$FIX" "$W/proj" || exit 1; rm -rf "$W/proj/run_state.json" "$W/proj/run_logs" "$W/proj/proxies.json"; fi
# 開 Electron 前等空位（總數 <3）
for i in $(seq 1 360); do n=$(pgrep -x Electron | wc -l | tr -d ' '); [ "$n" -lt 5 ] && break; sleep 10; done
export EDITDESK_HOME="$W/home" EDITDESK_ZONE="$R" EDITDESK_PROJECTS="$W/projects" EDITDESK_HB1124TEST="$ID" HB_OUT="$W" HB_PROJ="$W/proj" HB_SEED="${HB_SEED:-1124}" HB_PHASE="$PHASE" HB_POS=left
export EDITDESK_BOOT=show EDITDESK_BOOT_SECS="${BOOT_SECS:-5}" EDITDESK_WIN=1470x900 EDITDESK_AIFULL=allow EDITDESK_PORT="${EDITDESK_PORT:-8811}"
export EDITDESK_TEST_CHAT_CLI="$R/desktop/fixtures/fake_claude.js" FAKE_CLAUDE_LOG="$W/fake_claude.log" EDITDESK_PROJECT="$W/proj"
case "$LAYOUT" in talk) export EDITDESK_LAYOUT=talk EDITDESK_VLAY=std;; reel-std) export EDITDESK_LAYOUT=reel EDITDESK_VLAY=std;; reel-vert) export EDITDESK_LAYOUT=reel EDITDESK_VLAY=vert;; esac
case "$ID" in P05|P07) export HB1124_MOD=./hb1124_b.js;; *) unset HB1124_MOD;; esac
[ "$ID" = P05 ] && export EDITDESK_FAKE_MIC=1 || unset EDITDESK_FAKE_MIC
"$R/desktop/node_modules/.bin/electron" "$R/desktop" > "$W/electron_p$PHASE.log" 2>&1 &
PID=$!; echo $PID > "$W/electron.pid"; echo "START pid=$PID dir=$W"
for i in $(seq 1 $(( ${TIMEOUT_MIN:-25} * 12 ))); do sleep 5; kill -0 $PID 2>/dev/null || break; done
if kill -0 $PID 2>/dev/null; then echo "TIMEOUT -> 只殺本次 PID $PID"; pkill -P $PID 2>/dev/null; kill $PID 2>/dev/null; fi
sleep 2; echo "DONE result=$W/result.json"
