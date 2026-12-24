#!/usr/bin/env bash
# 固定建置 deep-filter（DeepFilterNet 7b14b895），去掉建置機路徑。
# 產出：runtime/bin/deep-filter（Mac arm64）、runtime/bin_win/deep-filter.exe（x86_64-pc-windows-gnu 交叉編）
# 用法：tools/release/build_deepfilter.sh [mac|win|all]   （預設 all）
set -euo pipefail
export PATH="$HOME/.cargo/bin:$PATH"
COMMIT=7b14b895
REPO_URL=https://github.com/Rikorose/DeepFilterNet.git
FEATURES="bin,tract,wav-utils,transforms"
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
LOCK="$HERE/deepfilter.Cargo.lock"
WHAT="${1:-all}"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/dfbuild.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT
SRC="$WORK/dfn"
CH="${CARGO_HOME:-$HOME/.cargo}"
RH="${RUSTUP_HOME:-$HOME/.rustup}"
# 注意：不在上游 workspace 預設 profile 之外改東西，只用環境變數控制
git clone -q "$REPO_URL" "$SRC"
git -C "$SRC" checkout -q "$COMMIT"
if [ -f "$LOCK" ]; then cp "$LOCK" "$SRC/Cargo.lock"; LOCKED=--locked; else LOCKED=; fi
# 路徑重映射：越具體的越先寫（cargo registry／git checkout／rustup／原始碼根／家目錄）
REMAP="--remap-path-prefix=$CH/registry/src=/cargo-registry --remap-path-prefix=$CH/git/checkouts=/cargo-git --remap-path-prefix=$RH=/rustup --remap-path-prefix=$SRC=/dfn-src --remap-path-prefix=$HOME=/home-build --remap-path-prefix=$WORK=/build-tmp"
build_one() { # target outfile
  local tgt="$1" out="$2" ext="${3:-}"
  ( cd "$SRC"
    export RUSTFLAGS="$REMAP -C debuginfo=0 -C strip=symbols"
    export CARGO_PROFILE_RELEASE_DEBUG=0 CARGO_PROFILE_RELEASE_STRIP=symbols
    export CARGO_TARGET_X86_64_PC_WINDOWS_GNU_LINKER=x86_64-w64-mingw32-gcc
    cargo build --release $LOCKED -p deep_filter --features "$FEATURES" --bin deep-filter --target "$tgt" )
  mkdir -p "$(dirname "$out")"
  cp "$SRC/target/$tgt/release/deep-filter$ext" "$out"
  chmod +x "$out"
  local n; n=$(strings -a "$out" | grep -c '/Users/' || true)
  if [ "$n" != "0" ]; then echo "✗ $out 內含 /Users/ 路徑 $n 處" >&2; strings -a "$out" | grep '/Users/' | head >&2; exit 1; fi
  echo "✓ $out  $(shasum -a 256 "$out" | cut -d' ' -f1)  /Users/ 命中 0"
}
[ "$WHAT" = all ] || [ "$WHAT" = mac ] && build_one aarch64-apple-darwin "$ROOT/runtime/bin/deep-filter"
[ "$WHAT" = all ] || [ "$WHAT" = win ] && build_one x86_64-pc-windows-gnu "$ROOT/runtime/bin_win/deep-filter.exe" .exe
# 保存實際使用的 Cargo.lock（第一次建置才寫；之後用 --locked 固定）
[ -f "$LOCK" ] || { cp "$SRC/Cargo.lock" "$LOCK"; echo "已保存 $LOCK"; }
