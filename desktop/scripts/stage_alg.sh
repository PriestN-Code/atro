#!/bin/bash
# Rust 化（計畫 §2.4／第 5 項，Mac arm64）：打包前把 atro-alg 放進 runtime/alg/（electron-builder.yml／electron-builder.allinone.yml 的
# mac extraResources 從 ../runtime/alg 帶進 Resources/alg/；runtime/ 不進 git）。順便做三項檢查，任何一項不過就停（不要帶舊執行檔出貨）：
#   1. 重新 cargo build --release（執行檔一定是目前原始碼編的）
#   2. 執行檔版號 ＝ rust/Cargo.toml 的 workspace 版號
#   3. core/ 裡所有走 alg_dispatch 的薄殼模組，執行檔的指令清單都要有（少了＝薄殼在 rust 模式會一直退回 Python）
# 用法：desktop/scripts/stage_alg.sh        （只放進 runtime/alg，不打包）；打包時由 desktop/scripts/before_pack.js（electron-builder beforePack）自動呼叫，不必手動先跑
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
export PATH="$HOME/.cargo/bin:$PATH"
[ "$(uname -s)-$(uname -m)" = "Darwin-arm64" ] || { echo "只支援 Mac arm64（Windows 版出貨檔在 Windows 機用 MSVC 編，見計畫 §2.4）"; exit 1; }
# rc1：出貨執行檔不帶建置機路徑（panic 訊息會嵌原始碼路徑）。remap 多條相符時「最後一條優先」，所以從寬到窄排；
# 重編時 RUSTFLAGS 變了 cargo 會自動重編，不必先 clean。strip 已在 rust/Cargo.toml [profile.release]（strip=true），這裡再明確關 debuginfo。
CARGO_H="${CARGO_HOME:-$HOME/.cargo}"; RUSTUP_H="${RUSTUP_HOME:-$HOME/.rustup}"
export RUSTFLAGS="--remap-path-prefix=$HOME=/home --remap-path-prefix=$CARGO_H=/cargo --remap-path-prefix=$RUSTUP_H=/rustup --remap-path-prefix=$ROOT=/build -C debuginfo=0"
( cd "$ROOT/rust" && cargo build --release -p atro-alg )
BIN="$ROOT/rust/target/release/atro-alg"
WANT="$(sed -n 's/^version = "\(.*\)"$/\1/p' "$ROOT/rust/Cargo.toml" | head -1)"
VER_JSON="$("$BIN" version)"
GOT="$(printf '%s' "$VER_JSON" | python3 -c 'import json,sys; print(json.load(sys.stdin)["version"])')"
[ "$WANT" = "$GOT" ] || { echo "版號不符：Cargo.toml $WANT／執行檔 $GOT"; exit 1; }
for f in "$ROOT"/core/*.py; do
  grep -q "^    sys.exit(common.alg_dispatch(MODULE" "$f" || continue
  m="$(basename "$f" .py)"
  printf '%s' "$VER_JSON" | python3 -c 'import json,sys; sys.exit(0 if sys.argv[1] in json.load(sys.stdin)["commands"] else 1)' "$m" || { echo "執行檔沒有指令：$m"; exit 1; }
done
[ "$(strings "$BIN" | grep -c "/Users/" || true)" = "0" ] || { echo "執行檔還帶 /Users/ 建置路徑，不出貨"; exit 1; }
file "$BIN" | grep -q "arm64" || { echo "不是 arm64 執行檔"; exit 1; }
mkdir -p "$ROOT/runtime/alg"
cp "$BIN" "$ROOT/runtime/alg/atro-alg"
chmod 755 "$ROOT/runtime/alg/atro-alg"
# pubfix1：atro-alg 專屬條款放在執行檔旁（Resources/alg/LICENSE-atro-alg），來源＝公開 overlay
LIC="$ROOT/tools/public_export/overlay/root/LICENSE-atro-alg"
[ -s "$LIC" ] || { echo "缺 $LIC（atro-alg 條款），不出貨"; exit 1; }
cp "$LIC" "$ROOT/runtime/alg/LICENSE-atro-alg"
echo "已放進 runtime/alg/atro-alg（版本 ${GOT}，$(du -h "$ROOT/runtime/alg/atro-alg" | cut -f1)）"
