#!/bin/bash
# 重編 Windows 用的 libmpv-2.dll、mpv.exe（0.7.0-81 起；不含 libdvdread／libdvdcss）。在獨立的 MSYS2 UCRT64 殼層跑，路徑要純 ASCII，也不要放在帶使用者名的資料夾（例：C:\b\m81）。
# 套件釘死在 msys2_packages.sha256 的版本：從 https://repo.msys2.org/mingw/ucrt64/ 逐一下載、核對後用 pacman -U 裝。
# 不要跑 pacman -Syu：那會連 FFmpeg 等 DLL 一起換版，解碼器就變了。MSYS2 本體用 msys2-base-x86_64-20261120.sfx.exe
# （sha256 4f6dadfdb2c9be5fc1938e30b635cb72bb4344c35e8b6fd225bc3250fcab5897），先 pacman-key --init、--populate msys2。
# 用法：bash build_libmpv_81.sh <已 checkout 1eab28e7b5… 並套好兩個 patch 的 mpv 原始碼資料夾> <輸出資料夾>
#   patch：desktop/native/monvsync/mpv-render-present-feedback.patch、mpv-render-frame-pts.patch（Windows 只套這兩個）
# PATH 要找得到 git.exe（mpv 用它產生版本字串）。產出只換 mon_vsync 的 libmpv-2.dll、mpv.exe；其餘 DLL 沿用，libdvdread-8.dll、libdvdcss-2.dll 移除。
# 標頭的 assert 會把 __FILE__（MSYS2 標頭的完整路徑）寫進成品：用 -ffile-prefix-map 換成固定字串，成品不帶編譯機的路徑；最後再掃一次。
set -euo pipefail
SRC="$1"; OUT="$2"; mkdir -p "$OUT"; cd "$SRC"
ROOT="$(cygpath -m /)"; ROOT="${ROOT%/}"; MAP="-ffile-prefix-map=$ROOT=/msys64 -ffile-prefix-map=$(cygpath -m "$PWD")=mpv"
export CFLAGS="${CFLAGS:-} $MAP" CXXFLAGS="${CXXFLAGS:-} $MAP"
meson setup ../bld --buildtype=release -Dlibmpv=true -Dcplayer=true -Dgpl=true -Dd3d11=enabled -Dlua=luajit -Dtests=false \
  -Dmanpage-build=disabled -Dhtml-build=disabled -Dcaca=disabled -Dsixel=disabled -Dvapoursynth=disabled -Dcdda=disabled \
  -Ddvda=disabled -Ddvdnav=disabled -Dlibbluray=disabled -Djavascript=disabled -Dlibarchive=disabled -Dcplugins=disabled
ninja -C ../bld
cp ../bld/libmpv-2.dll ../bld/mpv.exe "$OUT/"
if objdump -p "$OUT/libmpv-2.dll" "$OUT/mpv.exe" | grep -iE 'DLL Name: libdvd'; then echo '還連著 libdvd*'; exit 3; fi
for f in "$OUT/libmpv-2.dll" "$OUT/mpv.exe"; do   # 單位元組與 UTF-16（去掉 0 位元組再找）都不能有使用者資料夾或 MSYS2 的安裝路徑
  if { cat "$f"; tr -d '\000' < "$f"; } | grep -aiE "[a-z]:[\\/]+users[\\/]|$ROOT/" > /dev/null; then echo "$f 帶著編譯機的路徑"; exit 4; fi
done
