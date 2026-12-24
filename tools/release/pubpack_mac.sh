#!/bin/bash
# pubpack：從「公開匯出樹」打 Mac 全包版（不再從私有樹打包）。只在私有倉庫跑；不 push、不上傳、不動 /Applications。
# 用法：tools/release/pubpack_mac.sh [--runtime-src 資料夾]… [--work 資料夾] [--skip-alg] [--no-install]
#   --runtime-src  執行時材料所在的 runtime 資料夾（可給多次，前面的優先；也可用環境變數 PUBPACK_RUNTIME_SRC，冒號分隔，排在 --runtime-src 後面）
#   --work      匯出樹與打包暫存的位置（預設 ~/Developer/_pubpack_work；不能在私有倉庫裡面）
#   --skip-alg  不重編 atro-alg，直接用私有樹 runtime/alg 現成的（預設會跑 desktop/scripts/stage_alg.sh 重編＋查版號）
# 步驟：
#   1 在私有樹編 atro-alg（公開樹沒有 rust/，編不了；二進位照現行方式放 Resources/alg）
#   2 export.py --overlay 匯出公開樹到 <work>/tree（有漏網就停）
#   3 把「不在 git」的執行時材料（bundle、llama、mon_vsync、bin、voice_follow、alg）clone 進公開樹的 runtime/
#     （pylib 與多數字型、人臉模型來自公開樹；manifest 標「下載制大檔」的 OFL 大字型＋SFace＋MediaPipe 全包版照內附，從材料來源補進來；IPA 字型不補）
#   4 在公開樹的 desktop/ 跑 npm ci＋electron-builder（extraResources 的 ../core、../knowledge… 解析到公開樹，碰不到私有樹）
#   5 dmg 複製到 <私有樹>/dist/pubpack/，跑 k2_check（dmg 與 .app 都掃；有任何 manifest 排除清單的檔就失敗）
# 執行時材料來源（每一項找到第一個有內容的就用）：--runtime-src → PUBPACK_RUNTIME_SRC → 本私有樹的 runtime/（不寫死任何其他 worktree）
#   必要：bundle（ffmpeg／libmpv／可攜 Python；bottle_bundle.py）、llama（llama_bundle.json）、mon_vsync（desktop/native/monvsync/build.sh）、
#         bin/face_vision＋bin/deep-filter、voice_follow（desktop/scripts/fetch_voice_follow.sh）；fonts／models 的下載制大檔也從這些來源補
#   缺任何一項就停，列出缺什麼、找過哪些地方、怎麼產生。mon_vsync 要用 macOS 15 地板版（afterPack 地板閘門會擋 26.0 舊檔）
# 結束碼：0＝打包成功且閘門全過；非 0＝哪一步失敗就停在哪一步。
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
WORK="$HOME/Developer/_pubpack_work"; SKIP_ALG=0; INSTALL=1; SRCS_ARG=()
while [ $# -gt 0 ]; do case "$1" in
  --work) WORK="$2"; shift 2;; --runtime-src) [ -d "${2:-}" ] || { echo "--runtime-src 不是資料夾：${2:-}"; exit 2; }; SRCS_ARG+=("$(cd "$2" && pwd)"); shift 2;; --skip-alg) SKIP_ALG=1; shift;; --no-install) INSTALL=0; shift;;
  -h|--help) sed -n 2,23p "$0"; exit 0;; *) echo "不認得的參數：$1"; exit 2;; esac; done
case "$WORK" in "$ROOT"|"$ROOT"/*) echo "--work 不能在私有倉庫裡面"; exit 2;; esac
[ "$(uname -s)-$(uname -m)" = "Darwin-arm64" ] || { echo "只支援 Mac arm64"; exit 2; }
TREE="$WORK/tree"; OUT="$ROOT/dist/pubpack"; mkdir -p "$WORK" "$OUT"
say() { echo; echo "== $* =="; }
FREE_G=$(df -g "$WORK" | awk 'NR==2{print $4}'); [ "$FREE_G" -ge 25 ] || { echo "磁碟只剩 ${FREE_G} GB（要 ≥25）"; exit 2; }
T0=$(date +%s)

say "1/5 atro-alg（私有樹編譯）"
if [ $SKIP_ALG = 1 ]; then echo "略過編譯（--skip-alg），用現成 runtime/alg"; else bash "$ROOT/desktop/scripts/stage_alg.sh"; fi
[ -x "$ROOT/runtime/alg/atro-alg" ] || { echo "缺 $ROOT/runtime/alg/atro-alg"; exit 1; }

say "2/5 匯出公開樹 → $TREE"
python3 -I "$ROOT/tools/public_export/export.py" --overlay --no-commit --dest "$TREE" --report "$OUT/export_report.md" \
  || { echo "匯出失敗或有漏網，看 $OUT/export_report.md"; exit 1; }
[ ! -e "$TREE/rust" ] && [ ! -e "$TREE/core/automix.py" ] && [ ! -e "$TREE/knowledge"/gotchas.md ] || { echo "公開樹裡還有保密檔，中止"; exit 1; }

say "3/5 放入執行時材料（clone，不動私有樹）"
SRCS=("${SRCS_ARG[@]+"${SRCS_ARG[@]}"}"); ENVS=(); [ -n "${PUBPACK_RUNTIME_SRC:-}" ] && IFS=: read -r -a ENVS <<< "$PUBPACK_RUNTIME_SRC"
SRCS+=("${ENVS[@]+"${ENVS[@]}"}" "$ROOT/runtime")
hint() { case "$1" in bundle) echo "ffmpeg／libmpv／可攜 Python（kacha_beta_tools README「全包版」＋desktop/scripts/bottle_bundle.py；見 tools/release/RC0_步驟.md 第 3 步）";; llama) echo "llama.cpp macos-arm64（清單 desktop/build/llama_bundle.json）";;
  mon_vsync) echo "desktop/native/monvsync/build.sh（macOS 15 地板版）";; bin) echo "face_vision（runtime/bin）";; voice_follow) echo "desktop/scripts/fetch_voice_follow.sh";; esac; }
mkdir -p "$TREE/runtime"; MISS=""
for d in bundle llama mon_vsync bin voice_follow; do
  found=""; for s in "${SRCS[@]}"; do [ -d "$s/$d" ] && [ -n "$(ls -A "$s/$d/" 2>/dev/null)" ] && { found="$s/$d"; break; }; done
  [ -n "$found" ] || { MISS="$MISS\n  · runtime/${d}：產生方式 $(hint "$d")"; continue; }
  rm -rf "$TREE/runtime/$d"; cp -cR "$(cd "$found" && pwd -P)" "$TREE/runtime/$d"; echo "  runtime/$d ← $found"
done
# runtime/bin 必要執行檔：face_vision、deep-filter（降噪；-71 以前漏帶過）。bin 資料夾沒有的，逐檔從其他材料來源補；仍缺就停
for b in face_vision deep-filter; do
  [ -x "$TREE/runtime/bin/$b" ] && continue
  for s in "${SRCS[@]}"; do [ -x "$s/bin/$b" ] && { mkdir -p "$TREE/runtime/bin"; cp -c "$s/bin/$b" "$TREE/runtime/bin/$b"; echo "  runtime/bin/$b ← $s/bin"; break; }; done
  [ -x "$TREE/runtime/bin/$b" ] || MISS="$MISS\n  · runtime/bin/${b}：Mac 版 deep-filter 用 tools/release/build_deepfilter.sh 編（去路徑、固定 Cargo.lock），放進任一材料來源的 bin/"
done
if [ -n "$MISS" ]; then printf "缺執行時材料（不進 git，要先備好）：$MISS\n找過：%s\n用 --runtime-src <有這些材料的 runtime 資料夾> 指定來源\n" "${SRCS[*]}"; exit 1; fi
# 建置紀錄的文字檔（BUNDLED_DEPS.txt 等）去掉家目錄路徑（內容閘門會擋）；二進位檔裡編譯器留下的路徑只會是警告
find "$TREE/runtime/mon_vsync" -maxdepth 1 -type f \( -name '*.txt' -o -name '*.json' \) -exec sed -i '' "s#$HOME/#~/#g" {} +
# 全包版照內附的「下載制大檔」（OFL 大字型、SFace、MediaPipe；manifest 只是不放進公開「倉庫」，decisions 1079）：從材料來源補進來，不覆蓋公開樹已有的；IPA 字型（lxgw-neo-*、wenkai-light）不補
for s in "${SRCS[@]}"; do for f in "$s"/fonts/*/; do [ -d "$f" ] || continue; n="$(basename "$f")"; case "$n" in lxgw-neo-*|lxgw-wenkai-tc-light) continue;; esac
  [ -e "$TREE/runtime/fonts/$n" ] || { mkdir -p "$TREE/runtime/fonts"; cp -cR "$f" "$TREE/runtime/fonts/$n"; }; done; done
for m in face_recognition_sface.onnx mediapipe/blaze_face_short_range.tflite mediapipe/face_landmarker.task mediapipe/pose_landmarker_lite.task; do
  for s in "${SRCS[@]}"; do [ -e "$TREE/runtime/models/$m" ] && break
    [ -f "$s/models/$m" ] && { mkdir -p "$(dirname "$TREE/runtime/models/$m")"; cp -c "$s/models/$m" "$TREE/runtime/models/$m"; }; done
  [ -e "$TREE/runtime/models/$m" ] || { echo "缺 runtime/models/${m}（全包版內附；找過：${SRCS[*]}）"; exit 1; }
done
rm -rf "$TREE/runtime/alg"; mkdir -p "$TREE/runtime/alg"; cp -c "$ROOT/runtime/alg/atro-alg" "$TREE/runtime/alg/atro-alg"
# 二進位檔的個人建置路徑（libmpv 的 meson 前綴等 /Users/<人>…）：同長度改成中性字串，再 adhoc 重簽（k2 把這類路徑當失敗）。-72 曾手動做過，這裡固定成步驟
python3 -I - "$TREE/runtime" <<'PY'
import os, re, subprocess, sys
rx = re.compile(rb'(?<![\w$])/Users/(?!(?:a|b|you|me|xxx|zz|user|USER|USERNAME|name|Shared|runner|test|x)(?:/|\b))[A-Za-z][A-Za-z0-9._-]*|/private/tmp/claude[-]')
MAGIC = {b'\xcf\xfa\xed\xfe', b'\xca\xfe\xba\xbe', b'\xce\xfa\xed\xfe'}
def sub(m):
    n = len(m.group(0)); return b'/build' + b'/' * (n - 6) if n >= 6 else b'/' * n
fixed = []
for d, _, fs in os.walk(sys.argv[1]):
    for f in fs:
        p = os.path.join(d, f)
        if os.path.islink(p) or not os.path.isfile(p): continue
        with open(p, 'rb') as fh: b = fh.read()
        if b[:4] not in MAGIC or not rx.search(b): continue
        mode = os.stat(p).st_mode
        os.chmod(p, mode | 0o200)
        with open(p, 'wb') as fh: fh.write(rx.sub(sub, b))
        os.chmod(p, mode)
        subprocess.run(['codesign', '--force', '-s', '-', p], check=True, capture_output=True)
        fixed.append(os.path.relpath(p, sys.argv[1]))
print('  清除建置路徑並重簽 %d 檔：%s' % (len(fixed), ' '.join(fixed) or '（無）'))
PY
find "$TREE/runtime" -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true

say "4/5 打包（公開樹的 desktop/）"
cd "$TREE/desktop"
if [ $INSTALL = 1 ]; then npm ci --no-audit --no-fund && node node_modules/electron/install.js; fi
rm -rf "$TREE/dist"
ATRO_SKIP_STAGE_ALG=1 CSC_IDENTITY_AUTO_DISCOVERY=false npx electron-builder --mac --config electron-builder.allinone.yml
DMG="$(ls "$TREE"/dist/desktop-*/Atro-*-allinone-mac-arm64.dmg | head -1)"; [ -f "$DMG" ] || { echo "沒有產出 dmg"; exit 1; }
APP="$(ls -d "$TREE"/dist/desktop-*/mac-arm64/*.app | head -1)"

say "5/5 閘門"
cp -c "$DMG" "$OUT/"; DMG2="$OUT/$(basename "$DMG")"
( cd "$OUT" && shasum -a 256 "$(basename "$DMG")" | tee "$(basename "$DMG").sha256" )
RC=0
"$ROOT/tools/release/k2_check.sh" "$DMG2" > "$OUT/k2_dmg.txt" 2>&1 || RC=1
"$ROOT/tools/release/k2_check.sh" "$APP"  > "$OUT/k2_app.txt" 2>&1 || RC=1
tail -n 4 "$OUT/k2_dmg.txt" "$OUT/k2_app.txt"
echo "耗時 $(( ($(date +%s)-T0)/60 )) 分；輸出 ${OUT}；.app 在 ${APP}"
[ $RC = 0 ] && echo "閘門：全過" || { echo "閘門：有失敗，看 $OUT/k2_*.txt"; exit 1; }
