#!/bin/zsh
# 監視器 vsync 送格（實驗開關 exp_mon_vsync）用的 libmpv＋libplacebo＋MonVsync dylib，可重現建置（swift2，2026-11-27 作者決定）。
#   用法：desktop/native/monvsync/build.sh [工作資料夾]      產物 → <倉庫>/runtime/mon_vsync/（不進 git）
#   需要：Xcode Command Line Tools（swiftc／clang）、Homebrew 的 mpv 相依（brew install mpv 會一起裝：ffmpeg、libass、luajit、shaderc、vulkan…）、python3、git、網路。
#   這些 Homebrew 庫只在「建置機」需要：產物會自帶一份（下面「自帶相依」段，mvfix），使用者的 Mac 不用裝 Homebrew。
#   版本固定在下面三行；要升級改這裡、重跑、照 內部開發報告 的驗收重量。
#   五個 patch（都在本資料夾）：mpv-render-present-feedback.patch（swift3：render API 加 mpv_render_context_report_presented＋MPV_RENDER_FRAME_INFO_VSYNC_DUE，vo_libmpv 拿到真實上屏時間後用 vo.c 的 vsync 格線挑 vsync；平台無關，Windows 路 A 的 D3D11 也用同一份）、libplacebo-rect-texturesize.patch（GL 矩形貼圖：textureSize 不帶 lod、縮放相位用 1/pt，修磨皮／縮放器失效與色度相位）、mpv-render-frame-pts.patch（xf2s2：render 呼叫回報這次畫的那格 pts＝MPV_RENDER_PARAM_FRAME_PTS，溶接第二路用上屏格 pts 查 α／對齊兩路）、mpv-gl-osd-reupload.patch（GL 上 OSD 貼圖長大後內容遺失＝.ass 字幕不顯示，GL 恢復每格上傳＝0.41 行為）、mpv-edl-seek.patch（mpv-a：EDL 上精準 seek 保留跳非參考格、格式相同的檔跨檔不重開解碼器；原檔 EDL 精準 seek 約 227→129 ms）。
#   授權：mpv（GPL-2.0+，跟 Homebrew 同樣的 gpl 建置）、libplacebo（LGPL-2.1+），改過的原始碼＝上游 commit＋這些 patch，見 desktop/build/THIRD_PARTY_NOTICES.md。
set -e
MPV_COMMIT=1eab28e7b5adab874dbe3dc5bb3883ec34be3d94        # mpv master 2026-11-26（含 11/22 的 render API gpu-next 後端 ad9d8503e／eb565a237／3e8aa53ec）
PLACEBO_TAG=v7.387.0                                        # ＝Homebrew 目前的 libplacebo（API 387）
PLACEBO_COMMIT=275f7dea27924cdd34ab2e6c20e448b6bc4fab65
export MACOSX_DEPLOYMENT_TARGET=${MACOSX_DEPLOYMENT_TARGET:-13.0}   # 作者：設低一點（13），量全包版能不能支援較舊 macOS
HERE=${0:A:h}; REPO=${HERE:h:h:h}; W=${1:-$REPO/runtime/mon_vsync_build}; OUT=$REPO/runtime/mon_vsync
mkdir -p $W; cd $W
[[ -x $W/venv/bin/meson ]] || { python3 -m venv $W/venv && $W/venv/bin/pip -q install --disable-pip-version-check meson==1.12.1 ninja jinja2 glad2; }
export PATH=$W/venv/bin:$PATH

# ---- libplacebo（tag＋patch）----
if [[ ! -d libplacebo ]]; then git clone -q --recurse-submodules https://github.com/haasn/libplacebo.git libplacebo; fi
cd libplacebo; git fetch -q --tags; git checkout -q -f $PLACEBO_COMMIT; git submodule -q update --init --recursive; git apply $HERE/libplacebo-rect-texturesize.patch
rm -rf build; meson setup build --buildtype=release -Dprefix=$W/inst -Ddemos=false -Dtests=false >/dev/null; ninja -C build >/dev/null; ninja -C build install >/dev/null
git checkout -q -f $PLACEBO_COMMIT   # 還原工作樹（下次重跑 git apply 才不會衝突）
cd $W

# ---- mpv（固定 commit；只要 libmpv）----
if [[ ! -d mpv ]]; then git clone -q https://github.com/mpv-player/mpv.git mpv; fi
cd mpv; git fetch -q origin; git checkout -q -f $MPV_COMMIT; git apply $HERE/mpv-gl-osd-reupload.patch; git apply $HERE/mpv-render-present-feedback.patch; git apply $HERE/mpv-render-frame-pts.patch; git apply $HERE/mpv-edl-seek.patch
export PKG_CONFIG_PATH=$W/inst/lib/pkgconfig:$PKG_CONFIG_PATH   # 先找我們的 libplacebo
rm -rf build; meson setup build --buildtype=release -Dlibmpv=true -Dcplayer=false -Dprefix=$W/inst >/dev/null; ninja -C build >/dev/null; ninja -C build install >/dev/null
git checkout -q -f $MPV_COMMIT   # 還原工作樹
cd $W

# ---- MonVsync dylib（dlsym 用同一份 libmpv，不連結）----
swiftc -O -emit-library -target arm64-apple-macos${MACOSX_DEPLOYMENT_TARGET} -module-name MonVsync -import-objc-header $HERE/mpv.h -I$W/inst/include \
  $HERE/MonVsync.swift -o $W/libmonvsync.dylib 2>&1 | grep -v -i deprecat | grep -B2 -A6 "error:" || true
[[ -f $W/libmonvsync.dylib ]] || { echo "MonVsync 編譯失敗"; exit 1; }

# ---- 放到 runtime/mon_vsync：互相用 @loader_path 找，ad-hoc 簽章 ----
rm -rf $OUT; mkdir -p $OUT
PL=$(cd $W/inst/lib && ls libplacebo.*.dylib | grep -E '^libplacebo\.[0-9]+\.dylib$' | head -1)
cp $W/inst/lib/libmpv.2.dylib $W/inst/lib/$PL $W/libmonvsync.dylib $OUT/
cd $OUT
install_name_tool -id @loader_path/libmpv.2.dylib libmpv.2.dylib 2>/dev/null
install_name_tool -id @loader_path/$PL $PL 2>/dev/null
install_name_tool -change $(otool -L libmpv.2.dylib | awk '/libplacebo/{print $1; exit}') @loader_path/$PL libmpv.2.dylib 2>/dev/null
install_name_tool -id @loader_path/libmonvsync.dylib libmonvsync.dylib 2>/dev/null
# ---- 自帶相依（mvfix，2026-12-01）：libmpv／libplacebo 連到的 Homebrew 庫（ffmpeg、libass、luajit…，連同它們的相依，共約 44 個、約 55 MB）
#   全部複製進 mon_vsync/，install name 與互相引用都改成 @loader_path/<檔名>＝沒裝 Homebrew 的 Mac 也載得起來（一般版 dmg 與全包版都一樣）。
#   不連全包版 Resources/bundle/lib：一般版 dmg 沒有 bundle、全包版的 bundle 版本跟建置當下的 Homebrew 不一定同版，自帶一份最單純。授權＝THIRD_PARTY_NOTICES 第 3 節同一批庫（§1a）。
#   做完用 otool 驗：任何 dylib 還引用 /opt/homebrew 或 /usr/local（含 LC_RPATH）就讓建置失敗。
python3 -I - $OUT <<'PYEOF'
import os, re, shutil, subprocess, sys
out = sys.argv[1]; EXT = ('/opt/homebrew/', '/usr/local/')
def deps(f): return [l.strip().split(' (')[0] for l in subprocess.run(['otool', '-L', f], capture_output=True, text=True, check=True).stdout.splitlines()[1:] if l.strip()]
def rpaths(f):
  t = subprocess.run(['otool', '-l', f], capture_output=True, text=True, check=True).stdout
  return re.findall(r'cmd LC_RPATH\n\s+cmdsize \d+\n\s+path (.+?) \(offset', t)
def resolve(d, src):   # src＝這個引用者原本在 Homebrew 的位置（@loader_path／@rpath 要照原位置解）
  if d.startswith('@rpath/'):
    for rp in rpaths(src):
      c = os.path.join(rp.replace('@loader_path', os.path.dirname(src)), d[7:])
      if os.path.exists(c): return os.path.realpath(c)
    sys.exit('mon_vsync 自帶相依：解不開 %s（%s）' % (d, src))
  if d.startswith('@loader_path/'): return os.path.realpath(os.path.join(os.path.dirname(src), d[13:]))
  return os.path.realpath(d)
src = {f: os.path.join(out, f) for f in os.listdir(out) if f.endswith('.dylib')}   # 已在 mon_vsync 的（libmpv、libplacebo、libmonvsync）：本來就在這裡
todo = [f for f in src]; n = 0
while todo:
  f = todo.pop(); p = os.path.join(out, f)
  for d in deps(p):
    if not (d.startswith(EXT) or d.startswith('@rpath/')): continue
    name = os.path.basename(d)
    if name not in src:
      real = resolve(d, src[f]); shutil.copyfile(real, os.path.join(out, name)); os.chmod(os.path.join(out, name), 0o755)
      subprocess.run(['install_name_tool', '-id', '@loader_path/' + name, os.path.join(out, name)], check=True, capture_output=True)
      src[name] = real; todo.append(name); n += 1
    subprocess.run(['install_name_tool', '-change', d, '@loader_path/' + name, p], check=True, capture_output=True)
for f in src:   # Homebrew 的 rpath（例：@loader_path/../lib、/opt/homebrew/lib）拿掉；@loader_path 互找不需要 rpath
  for rp in rpaths(os.path.join(out, f)):
    if rp.startswith(EXT) or rp.startswith('@loader_path/..'): subprocess.run(['install_name_tool', '-delete_rpath', rp, os.path.join(out, f)], check=True, capture_output=True)
bad = [(f, d) for f in src for d in deps(os.path.join(out, f)) + rpaths(os.path.join(out, f)) if d.startswith(EXT) or d.startswith('@rpath/')]
if bad: sys.exit('mon_vsync 自帶相依：還有外部引用 ' + repr(bad[:5]))
with open(os.path.join(out, 'BUNDLED_DEPS.txt'), 'w') as w:   # 帶了哪些、從哪個 Homebrew 版本來（授權核對用）
  for f in sorted(src): w.write('%s\t%s\n' % (f, src[f]))
print('mon_vsync 自帶相依：複製 %d 個庫，otool 驗證沒有 /opt/homebrew、/usr/local' % n)
PYEOF
cp $HERE/libplacebo-rect-texturesize.patch $HERE/mpv-gl-osd-reupload.patch $HERE/mpv-render-present-feedback.patch $HERE/mpv-render-frame-pts.patch $HERE/mpv-edl-seek.patch $OUT/   # 修改過的 GPL／LGPL 元件：patch 全文隨 App 散佈（THIRD_PARTY_NOTICES §1a）
# ---- macfloor（2026-12-08）：自帶相依換成 Homebrew 的 macOS 15 版瓶子（同 formula 同版本，只換編譯目標；本機 Homebrew 是 26 版瓶子＝minos 26）----
#   ATRO_BOTTLE_TAG=none 可跳過（只在建置機自己用）；瓶子快取在 runtime/_dl/bottles。做完用閘門驗：任何 dylib 的 minos 高於 desktop/package.json 的 macosFloor 就失敗。
if [[ "${ATRO_BOTTLE_TAG:-arm64_sequoia}" != none ]]; then python3 -I $REPO/desktop/scripts/bottle_bundle.py monvsync $OUT --tag ${ATRO_BOTTLE_TAG:-arm64_sequoia}; fi
for f in *.dylib; do codesign -f -s - $f 2>/dev/null; done
node $REPO/desktop/scripts/macos_floor.js $OUT || { [[ "${ATRO_BOTTLE_TAG:-arm64_sequoia}" == none ]] || exit 1; }
# ---- 版本紀錄 ----
minos() { otool -l $1 | awk '/LC_BUILD_VERSION/{f=1} f&&/minos/{print $2; exit}'; }
{
  echo "{"
  echo "  \"built\": \"$(date '+%Y-%m-%d %H:%M')\", \"deployment_target\": \"$MACOSX_DEPLOYMENT_TARGET\","
  echo "  \"mpv_commit\": \"$MPV_COMMIT\", \"libplacebo\": \"$PLACEBO_TAG $PLACEBO_COMMIT\", \"libplacebo_patch_sha256\": \"$(shasum -a 256 $HERE/libplacebo-rect-texturesize.patch | cut -c1-64)\", \"mpv_patch_sha256\": \"$(shasum -a 256 $HERE/mpv-gl-osd-reupload.patch | cut -c1-64)\", \"mpv_feedback_patch_sha256\": \"$(shasum -a 256 $HERE/mpv-render-present-feedback.patch | cut -c1-64)\", \"mpv_pts_patch_sha256\": \"$(shasum -a 256 $HERE/mpv-render-frame-pts.patch | cut -c1-64)\", \"mpv_edl_seek_patch_sha256\": \"$(shasum -a 256 $HERE/mpv-edl-seek.patch | cut -c1-64)\","
  echo "  \"minos\": {\"libmpv\": \"$(minos libmpv.2.dylib)\", \"libplacebo\": \"$(minos $PL)\", \"libmonvsync\": \"$(minos libmonvsync.dylib)\"},"
  echo "  \"deps\": ["
  awk -F'\t' '$2 ~ /^\/(opt\/homebrew|usr\/local)\//' BUNDLED_DEPS.txt | while IFS=$'\t' read f src; do echo "    {\"lib\": \"$f\", \"from\": \"$src\", \"minos\": \"$(minos $f)\"},"; done | sed '$ s/,$//'   # mvfix：自帶的相依（從哪個 Homebrew Cellar 複製來）
  echo "  ]"
  echo "}"
} > VERSIONS.json
ls -la $OUT; cat VERSIONS.json
