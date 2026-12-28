# 第三方授權聲明（THIRD_PARTY_NOTICES）

Atro 本身的授權見公開倉庫的 `LICENSING.md`（介面與大部分功能 GPLv3；`atro-alg` 另依 `LICENSE-atro-alg`）。**本文件列出隨 App 一起散佈、或 App 執行時會用到的第三方軟體**，各自依其授權條款提供；這些元件的授權**不會**被 Atro 的條款取代。

- 授權全文：App 內 `Resources/licenses/<元件>/`（開發倉庫在 `desktop/build/licenses/`），下表「授權檔」欄指出位置，每個檔案旁邊的來源網址記在本文件第 8 節。
- 本文件是工程面的整理，**不是法律意見**。標「待確認」的項目是目前沒有查到官方來源、或版本與授權無法在本機驗證的部分。
- 版本欄的 `Homebrew x.y.z` ＝ 全包版 bundle 由 Homebrew 同版本複製而來（`bundle_dylibs.py`），實際 dylib 檔名列在「bundle 內檔案」欄。

---

## 1. 取得原始碼（GPL／LGPL 元件）

全包版（Mac 與 Windows）內附的 **FFmpeg、mpv 以及它們連結的 x264、x265、rubberband 等函式庫**，依 **GNU GPL v2／v3**（部分為 LGPL v2.1+）散佈。依授權條款，你有權取得這些元件的**完整對應原始碼**，並可自行修改、重新建置。

**取得方式（以第 1 點為主，第 3 點是備案）：**

1. **Release 附的原始碼包（主要方式）**：每個版本的 GitHub Release（<https://github.com/PriestN-Code/atro/releases>）都附一包「第三方對應原始碼包」（`atro-<版本>-third-party-source`；Windows 的是 `atro-<版本>-third-party-source-win`，分成幾個檔；含這些 GPL／LGPL 元件實際出貨版本的原始碼、Homebrew formula、本專案的 patch 與建置參數，以及 `SHA256SUMS` 可核對）。直接從該版 Release 下載即可，不必向任何人申請。
2. **上游原始碼網址與建置方式（參考）**：下表「原始碼」欄是上游網址；這些元件**未經本專案修改**，直接使用 Homebrew 官方 formula 建置的同版本成品（formula 原始檔：<https://github.com/Homebrew/homebrew-core/tree/HEAD/Formula>）。ffmpeg 的 configure 參數（`ffmpeg -buildconf`）：
   `--enable-shared --enable-pthreads --enable-version3 --enable-ffplay --enable-gpl --enable-libsvtav1 --enable-libopus --enable-libx264 --enable-libmp3lame --enable-libdav1d --enable-libvmaf --enable-libvpx --enable-libx265 --enable-openssl --enable-videotoolbox --enable-audiotoolbox --enable-neon`
   mpv 的建置選項由 Homebrew formula 決定（`mpv -v --version` 的 `Configuration:` 一行）。
3. **書面索取（備案）**：若 Release 上找不到你要的那一版原始碼包、或包已失效，可向發佈者書面索取，發佈者會提供上列 GPL／LGPL 元件的對應原始碼（連同上面的建置參數），**自本版本發佈起至少三年內有效**。請寄信至 atro.aicut@gmail.com（主旨寫「索取原始碼＋版本號」）；或到公開倉庫 <https://github.com/PriestN-Code/atro> 開 Issue（標題同上）。收到後 30 天內提供，只收實際的媒體與寄送成本，或直接給下載連結。

**Windows 全包版的原始碼取得（H1）**：Windows 全包版內附的 FFmpeg（ffmpeg.exe、ffprobe.exe）是第三方預編譯檔，**未經本專案修改**；`mpv.exe` 是本專案自行建置，見第 1b 節。對應原始碼如下（也可用上面第 3 點（備案）向發佈者書面索取，同樣三年內有效）：

| 元件 | 版本 | 授權 | 原始碼（上游） | 建置參數／建置者 |
|---|---|---|---|---|
| FFmpeg（`bin/ffmpeg.exe`、`ffprobe.exe`，靜態連結 x264、x265、rubberband 等） | 9.1 essentials_build（commit `74e4393595`） | **GPL v3** | <https://github.com/FFmpeg/FFmpeg/commit/74e4393595>、<https://ffmpeg.org/download.html>；各函式庫的版本見第 3W-1 節 | 建置參數全文在 `bundle/licenses/ffmpeg/README.txt`（`ffmpeg -buildconf` 同內容）；建置者 Gyan.dev <https://www.gyan.dev/ffmpeg/builds/>；下載檔 <https://github.com/GyanD/codexffmpeg/releases/tag/9.1> 的 `ffmpeg-9.1-essentials_build.zip`（sha256 見 `desktop/build/bundle_win.json`） |
| mpv（`Resources/mon_vsync/` 的 `libmpv-2.dll`、`mpv.exe`） | commit `1eab28e7b5` ＋ 本專案的兩個 patch | **GPL v3**（mpv 本身 GPL v2+，連結的 FFmpeg 是 GPL v3） | 見第 1b 節 | 本專案自行建置，見第 1b 節 |
| Python 套件 `av` 自帶的 FFmpeg。**不隨安裝檔附**，第一次做逐字稿時由使用者同意後從 PyPI 下載 | av 16.1.0／FFmpeg 8.0.1（上游建置 pyav-ffmpeg `8.0.1-3`） | PyAV：BSD-3-Clause；這份 FFmpeg 連結 x264、x265，**依 GPL 處理** | <https://ffmpeg.org/releases/ffmpeg-8.0.1.tar.xz>、<https://github.com/PyAV-Org/PyAV/tree/v16.1.0>；其餘函式庫的版本與網址見右欄腳本 | <https://github.com/PyAV-Org/pyav-ffmpeg/tree/8.0.1-3>（`scripts/build-ffmpeg.py`、`patches/`） |
| Python 套件 `opencv-contrib-python` 自帶的 FFmpeg（`opencv_videoio_ffmpeg*_64.dll`） | 5.1.0.95／FFmpeg 9.0.2（以實際內附的 `*.dist-info` 為準） | LGPL v2.1+ | <https://github.com/FFmpeg/FFmpeg/tree/n9.0.2> | <https://github.com/opencv/opencv_3rdparty/tree/11bef4e1575a7f3c1577e726c1d7845ea02bce45/ffmpeg> |
| llama.cpp `llama-server.exe`＋DLL | b12726 | MIT（LLVM OpenMP：Apache-2.0 with LLVM Exception） | <https://github.com/ggml-org/llama.cpp/releases/tag/b12726> | 官方預編譯，未修改 |

**Electron 與 Python 套件自帶的 GPL／LGPL 元件（2026-12-24 補列）**：這些不在 `Resources/bundle/lib`，是上游套件裡附的函式庫，未經本專案修改。原始碼在下表的上游網址；該版 Release 的原始碼包附了哪些，以包內的元件清單（`SOURCE_PACK_README.md`）為準，缺的可照上面第 3 點索取。

| 元件 | 在哪裡 | 授權 | 原始碼（上游） |
|---|---|---|---|
| Electron 45.5.0（Chromium 156.0.8078.109）自帶的 FFmpeg | Mac：`Electron Framework.framework/…/Libraries/libffmpeg.dylib`；Windows：`ffmpeg.dll` | LGPL v2.1+ | Chromium 的 FFmpeg commit `9db86ce5b5b454dfc96c435f9f0723012980c37f`：<https://chromium.googlesource.com/chromium/third_party/ffmpeg/+/9db86ce5b5b454dfc96c435f9f0723012980c37f>；Electron 另套的 patch：<https://github.com/electron/electron/tree/v45.5.0/patches/ffmpeg>；建置設定：<https://github.com/electron/electron/tree/v45.5.0/build/args> |
| scipy 1.18.1（Mac）自帶的 `libgfortran`、`libgcc_s` | `site-packages/scipy/.dylibs/` | GPL v3+，附 GCC Runtime Library Exception 3.1 | GCC 13.4.0：<https://ftp.gnu.org/gnu/gcc/gcc-13.4.0/gcc-13.4.0.tar.xz>；Homebrew 的 patch：<https://github.com/Homebrew/homebrew-core/blob/1cf441a09f572566b1b7c4695a4d169d1177248a/Patches/gcc/gcc-13.4.0.diff> |
| scipy 1.18.1（Mac）自帶的 `libquadmath` | 同上 | LGPL v2.1+（不適用上面的例外條款） | 同上（GCC 13.4.0 的 `libquadmath/`） |
| numpy 2.4.6、scipy 1.17.1（Windows）自帶的 GCC 執行庫 | 沒有獨立的 DLL，靜態連結在 `numpy.libs`、`scipy.libs` 的 `libscipy_openblas*.dll` 裡 | 同上兩列 | GCC 10.3.0：<https://ftp.gnu.org/gnu/gcc/gcc-10.3.0/gcc-10.3.0.tar.xz>（上游建置環境可能另有 patch，未取得） |
| av 16.1.0（Windows）自帶的 MinGW 執行庫（`libgcc_s_seh-1.dll` 等） | **不隨安裝檔附**，由使用者同意後從 PyPI 下載，在使用者資料夾的 `av.libs` | GPL v3+，附 GCC Runtime Library Exception 3.1 | MSYS2 GCC 15.2.0-8：<https://repo.msys2.org/mingw/sources/mingw-w64-gcc-15.2.0-8.src.tar.zst> |
| opencv-contrib-python 5.1.0.95（Mac）自帶的 FFmpeg 9.0.2 | `site-packages/cv2/.dylibs/` | LGPL v2.1+ | <https://ffmpeg.org/releases/ffmpeg-9.0.2.tar.xz>；建置方式見第 5 節補充。Windows 版見上表 |

### 1a. 監視器 vsync 送格（實驗功能）用的 mpv／libplacebo——**經本專案修改**

Mac 版「實驗功能 → 監視器：照螢幕更新送格」開啟時，App 改載 `Resources/mon_vsync/` 裡的 `libmpv.2.dylib`、`libplacebo.387.dylib`（開關關閉時不載入，仍用第 2 節所列的 Homebrew 版本）。這兩個函式庫是本專案**自行建置並修改過**的版本：

| 元件 | 上游版本 | 本專案的修改 | 授權 |
|---|---|---|---|
| mpv（libmpv） | git master commit `1eab28e7b5adab874dbe3dc5bb3883ec34be3d94`（2026-11-26）<https://github.com/mpv-player/mpv/commit/1eab28e7b5adab874dbe3dc5bb3883ec34be3d94> | `mpv-gl-osd-reupload.patch`：OpenGL 後端每次都重新上傳 OSD／字幕貼圖（修正 .ass 字幕不顯示）；`mpv-render-present-feedback.patch`：render API 新增 `mpv_render_context_report_presented()` 與 `MPV_RENDER_FRAME_INFO_VSYNC_DUE`（回報實際上屏時間，讓 VO 照 vsync 格線排每一格）；`mpv-render-frame-pts.patch`：render API 新增 `MPV_RENDER_PARAM_FRAME_PTS`（回報這次畫的那一格的播放時間，溶接第二路用）；`mpv-edl-seek.patch`：EDL／時間軸上的精準 seek 保留「跳過非參考格」加速（段切換的 EOF 不再被當成壞時間戳、不清掉 seek 目標），以及編碼格式、尺寸、色彩標記、聲道、extradata 全部相同的另一支檔跨檔時不重開解碼器 | GPL v2+（與 Homebrew 同為 gpl 建置） |
| libplacebo | v7.387.0（commit `275f7dea27924cdd34ab2e6c20e448b6bc4fab65`）<https://code.videolan.org/videolan/libplacebo> | `libplacebo-rect-texturesize.patch`：OpenGL 矩形貼圖（VideoToolbox 硬解）的 `textureSize()` 不帶 lod 參數、縮放 shader 改用取樣間距換算貼圖大小（修正縮放器與自訂 shader 編譯失敗、色度放大相位錯誤） | LGPL v2.1+ |

兩個 patch 的全文隨 App 附在 `Resources/mon_vsync/`（同資料夾的 `VERSIONS.json` 記錄 commit、patch 的 sha256、建置日期），建置腳本在開發倉庫 `desktop/native/monvsync/build.sh`；對應原始碼＝上表的上游 commit 套用這兩個 patch。其餘相依函式庫（ffmpeg、libass 等）是 Homebrew 版本，**未修改**；自 2026-12-01（mvfix）起**隨附在同一個資料夾**（`Resources/mon_vsync/` 內約 44 個 `.dylib`，install name 改成 `@loader_path`，不再引用使用者機器上的 `/opt/homebrew`），清單與來源 Homebrew 版本記在同資料夾的 `BUNDLED_DEPS.txt` 與 `VERSIONS.json` 的 `deps`。這批庫與第 3 節（Mac 全包版）是同一組元件（FFmpeg、x264、x265、Rubber Band、libass、LuaJIT、MuJS、shaderc、Vulkan-Loader、OpenSSL、HarfBuzz、FreeType…），授權與授權檔同第 3 節表格（`licenses/` 下各目錄）；版本以 `BUNDLED_DEPS.txt` 為準；2026-12-09 核對 0.7.0-70 的 `BUNDLED_DEPS.txt`（12/07 建置）：44 個 Homebrew 庫的版本與第 3 節表格（同日更新後）全部相同（例：FFmpeg 9.0.2_1、x264 r3222、x265 4.3、LAME 4.0、Rubber Band 4.0.0），mpv 修改版的上游 commit 與 VERSIONS.json 一致。同資料夾的 `libmonvsync.dylib` 是本專案自己的程式。第 1 節的「向發佈者索取」同樣適用於這兩個修改版。

> 想改用 LGPL 版的 ffmpeg／mpv（拿掉 x264／x265／rubberband）正在評估中，見開發倉庫 `knowledge/評估_LGPL換版_C5.md`；換版完成後本節會更新。

### 1b. Windows 監視器路 A（mpvhost）用的 libmpv／libplacebo——**經本專案修改**

Windows 全包版另附 `Resources/mon_vsync/`。內容：本專案自己寫的 `mpvhost.exe`（原始碼 `desktop/native/mpvhost/mpvhost.cpp`，Atro 自有程式碼，用 MSVC 建置；Windows 監視器預設走這條）、自行重新編譯並套 patch 的 `libmpv-2.dll`、同一次建置的 `mpv.exe`（`mpvhost.exe` 起不來時的備援），以及它們連結的函式庫 DLL。

| 元件 | 上游版本 | 本專案的修改 | 授權 |
|---|---|---|---|
| mpv（`libmpv-2.dll`、`mpv.exe`） | git master commit `1eab28e7b5adab874dbe3dc5bb3883ec34be3d94`（2026-11-26，與 Mac 同一個 commit） | `mpv-render-present-feedback.patch`（render API 新增 `mpv_render_context_report_presented()`、`MPV_RENDER_FRAME_INFO_VSYNC_DUE`）、`mpv-render-frame-pts.patch`（render API 新增 `MPV_RENDER_PARAM_FRAME_PTS`）；`mpv-gl-osd-reupload.patch`、`libplacebo-rect-texturesize.patch` 是 OpenGL／VideoToolbox 專用，Windows（D3D11）**沒有套** | GPL v3（mpv 本身 GPL v2+，連結的 FFmpeg 是 GPL v3） |
| libplacebo（`libplacebo-387.dll`） | MSYS2 套件 `mingw-w64-ucrt-x86_64-libplacebo 7.387.0-1`（上游 tag `v7.387.0`，commit `275f7dea27924cdd34ab2e6c20e448b6bc4fab65`）；檔案的 SHA-256 跟套件裡的相同 | 無 | LGPL v2.1+ |
| 相依 DLL（連同上一列共 128 個） | MSYS2 ucrt64 套件，未修改；每個檔的 SHA-256 都跟 MSYS2 官方套件裡的相同 | 無 | 逐檔列在第 3W-2 節；FFmpeg 系列在此組合下為 GPL v3 |

patch 全文在 `desktop/native/monvsync/`；`mpvhost.exe` 的建置腳本是 `desktop/native/mpvhost/build.bat`（需要 VS 2022 Build Tools）。`libmpv-2.dll`、`mpv.exe` 用 MSYS2 UCRT64 的 GCC 16.2.0-7 建置，meson 參數：`--buildtype=release -Dlibmpv=true -Dcplayer=true -Dgpl=true -Dd3d11=enabled -Dlua=luajit -Dtests=false -Dmanpage-build=disabled -Dhtml-build=disabled -Dcaca=disabled -Dsixel=disabled -Dvapoursynth=disabled -Dcdda=disabled -Ddvda=disabled -Ddvdnav=disabled -Dlibbluray=disabled -Djavascript=disabled -Dlibarchive=disabled -Dcplugins=disabled`；另加編譯選項 `-ffile-prefix-map`，把建置資料夾換成固定字串，成品不帶編譯機的路徑（不影響功能）。不含 DVD 讀取與解密（libdvdread、libdvdcss）。建置腳本 `desktop/native/mpvhost/libmpv/build_libmpv_81.sh`，套件版本清單 `msys2_packages.sha256` 在同一個資料夾；兩者也在 Release 的原始碼包裡。0.7.0-83 內附的 SHA-256：`libmpv-2.dll` `1b8ee204d8fb527bd9a331809f00a291185bfab594ceb05ff46fe4d38503a679`、`mpv.exe` `bae4841d846c20e2df24eb1f3f9547a1e3985fb3b17271d5d573316da63942b8`。

---

## 2. 哪些版本會附哪些元件

| 發佈物 | ffmpeg／mpv | 說明 |
|---|---|---|
| Mac 全包版（`allinone`） | **內附**（`Resources/bundle/bin/ffmpeg`、`ffprobe`、`Resources/bundle/lib/*.dylib`） | 本文件第 3 節全部適用 |
| Mac 一般版 dmg／zip | 不內附（使用者機器上的 Homebrew `ffmpeg`、`mpv`） | Atro 只在執行時呼叫它們；Electron、Python 套件、模型等其他各節仍適用 |
| Mac 一般版／全包版：監視器 vsync 實驗功能 | **內附修改過的 `libmpv.2.dylib`、`libplacebo.387.dylib`，以及它們的相依庫（FFmpeg、x264、x265 等，同第 3 節那批）**（`Resources/mon_vsync/`，只在開關開啟時載入） | 見第 1a 節（上游 commit＋五個 patch，patch 全文同資料夾；相依庫清單 `BUNDLED_DEPS.txt`）；一般版 dmg 因此也**內附 GPL 的 FFmpeg／x264／x265 函式庫**，第 1 節原始碼取得與第 3 節授權同樣適用 |
| Windows 全包版（`allinone`） | **內附** `Resources/bundle/bin/ffmpeg.exe`、`ffprobe.exe`（Gyan.dev FFmpeg 9.1 essentials_build，GPL v3）、`Resources/mon_vsync/` 的 `mpv.exe`、`libmpv-2.dll` 與相依 DLL（本專案自建，GPL v3） | 第 1 節（Windows 原始碼取得）、第 1b 節與第 3W 節全部適用；`Resources/licenses/` 與 `Resources/bundle/licenses/ffmpeg/` 附授權全文與建置說明 |
| Windows 一般安裝檔 | 內附 `Resources/mon_vsync/`（同上）；ffmpeg 由使用者自行安裝（`winget install Gyan.FFmpeg`，GPLv3），**不隨附** | mpv 的授權與原始碼同第 1b 節 |

---

## 3. 全包版（Mac）內附的原生程式庫（Resources/bundle）

| 元件 | 版本 | 授權 | 授權檔 | 原始碼 | bundle 內檔案 |
|---|---|---|---|---|---|
| **FFmpeg**（ffmpeg、ffprobe、libav*／libsw*） | 9.0.2（Homebrew 9.0.2_1） | **GPL v3**（因 `--enable-gpl --enable-version3`；FFmpeg 本身為 LGPL v2.1+，含 GPL 的 x264／x265 等後整體以 GPL 散佈） | `licenses/ffmpeg/`（COPYING.GPLv3、GPLv2、LGPLv3、LGPLv2.1、LICENSE.md） | <https://ffmpeg.org/download.html>（`ffmpeg-9.0.2.tar.xz`）、<https://github.com/FFmpeg/FFmpeg/tree/n9.0.2> | `bin/ffmpeg`、`bin/ffprobe`、`libavcodec.63`、`libavdevice.63`、`libavfilter.12`、`libavformat.63`、`libavutil.61`、`libswresample.7`、`libswscale.10` |
| **mpv**（libmpv） | 0.41.0（Homebrew 0.41.0_12） | **GPL v2+**（`-Dgpl` 開啟；LGPL v2.1+ 部分見 mpv Copyright 檔） | `licenses/mpv/`（LICENSE.GPL、LICENSE.LGPL、Copyright） | <https://github.com/mpv-player/mpv/releases/tag/v0.41.0> | `libmpv.2.dylib` |
| **x264** | r3222 | **GPL v2+** | `licenses/x264/COPYING` | <https://code.videolan.org/videolan/x264>（Homebrew formula 釘的 commit，r3222） | `libx264.165.dylib` |
| **x265** | 4.3 | **GPL v2** | `licenses/x265/COPYING`（2026-12-09 與 Homebrew x265 4.3 的 COPYING 逐字相同） | <https://bitbucket.org/multicoreware/x265_git/downloads/>（`x265_4.3.tar.gz`）、<https://github.com/videolan/x265> | `libx265.217.dylib` |
| **Rubber Band** | 4.0.0 | **GPL v2+**（商用另有付費授權；本專案未取得，故以 GPL 散佈） | `licenses/rubberband/COPYING` | <https://breakfastquay.com/rubberband/>（`rubberband-4.0.0.tar.bz2`）、<https://github.com/breakfastquay/rubberband> | `librubberband.3.dylib` |
| libplacebo | 7.387.0 | LGPL v2.1+ | `licenses/libplacebo/LICENSE`、`licenses/ffmpeg/COPYING.LGPLv2.1` | <https://code.videolan.org/videolan/libplacebo> | `libplacebo.387.dylib` |
| libass | 0.17.5 | ISC | `licenses/libass/COPYING` | <https://github.com/libass/libass> | `libass.9.dylib` |
| MoltenVK | 1.4.2 | Apache-2.0 | `licenses/MoltenVK/LICENSE` | <https://github.com/KhronosGroup/MoltenVK> | `libMoltenVK.dylib`、`vulkan/icd.d/MoltenVK_icd.json` |
| Vulkan-Loader | 1.4.363.0 | Apache-2.0 | `licenses/Vulkan-Loader/LICENSE.txt` | <https://github.com/KhronosGroup/Vulkan-Loader> | `libvulkan.1.dylib` |
| shaderc | 2026.4 | Apache-2.0 | `licenses/shaderc/LICENSE` | <https://github.com/google/shaderc> | `libshaderc_shared.1.dylib` |
| LuaJIT | 2.1（Homebrew 2.1.1793383622） | MIT | `licenses/luajit/COPYRIGHT` | <https://github.com/LuaJIT/LuaJIT> | `libluajit-5.1.2.dylib` |
| MuJS | 1.3.11 | ISC | `licenses/mujs/COPYING` | <https://github.com/ArtifexSoftware/mujs> | `libmujs.dylib` |
| zimg | 3.0.6 | WTFPL v2 | `licenses/zimg/COPYING` | <https://github.com/sekrit-twc/zimg> | `libzimg.2.dylib` |
| dav1d | 1.5.4 | BSD-2-Clause | `licenses/dav1d/COPYING` | <https://code.videolan.org/videolan/dav1d> | `libdav1d.7.dylib` |
| Opus | 1.6.1 | BSD-3-Clause | `licenses/opus/COPYING` | <https://github.com/xiph/opus> | `libopus.0.dylib` |
| LAME | 4.0 | LGPL v2+ | `licenses/lame/COPYING`（2026-12-09 與 Homebrew lame 4.0 的 COPYING 逐字相同） | <https://lame.sourceforge.io/> | `libmp3lame.0.dylib` |
| mpg123 | 1.33.7 | LGPL v2.1 | `licenses/mpg123/COPYING`（2026-11-30 與本機 Homebrew mpg123 1.33.7 安裝的 COPYING 逐字比對相同） | <https://www.mpg123.de/>（官方；Homebrew formula 下載網址本機未找到，未驗） | `libmpg123.0.dylib` |
| libvmaf | 3.2.1 | BSD-2-Clause-Patent | `licenses/libvmaf/LICENSE` | <https://github.com/Netflix/vmaf> | `libvmaf.3.dylib` |
| libvpx | 1.17.0 | BSD-3-Clause | `licenses/libvpx/LICENSE` | <https://github.com/webmproject/libvpx> | `libvpx.12.dylib` |
| SVT-AV1 | 4.2.0 | BSD-3-Clause-Clear（含專利聲明） | `licenses/SVT-AV1/LICENSE.md` | <https://gitlab.com/AOMediaCodec/SVT-AV1> | `libSvtAv1Enc.4.dylib` |
| OpenSSL | 4.1.0 | Apache-2.0 | `licenses/openssl/LICENSE.txt` | <https://github.com/openssl/openssl> | `libssl.4.dylib`、`libcrypto.4.dylib` |
| libarchive | 3.8.11 | BSD-2-Clause（部分檔案為其他寬鬆授權，見 COPYING） | `licenses/libarchive/COPYING` | <https://github.com/libarchive/libarchive> | `libarchive.13.dylib` |
| libbluray | 1.5.0 | LGPL v2.1+ | `licenses/libbluray/COPYING` | <https://code.videolan.org/videolan/libbluray> | `libbluray.4.dylib` |
| libudfread | 1.2.0 | LGPL v2.1+ | `licenses/libudfread/COPYING` | <https://code.videolan.org/videolan/libudfread> | `libudfread.3.dylib` |
| FreeType | 2.15.0 | FTL（或 GPL v2，二選一，此處依 FTL；使用 FreeType 須致謝：「Portions of this software are copyright © The FreeType Project (www.freetype.org). All rights reserved.」） | `licenses/freetype/FTL.TXT` | <https://freetype.org/> | `libfreetype.6.dylib` |
| HarfBuzz | 15.0.0 | MIT（Old MIT） | `licenses/harfbuzz/COPYING` | <https://github.com/harfbuzz/harfbuzz> | `libharfbuzz.0.dylib` |
| FriBidi | 1.0.18 | LGPL v2.1+ | `licenses/fribidi/COPYING` | <https://github.com/fribidi/fribidi> | `libfribidi.0.dylib` |
| Fontconfig | 2.18.3 | MIT-like（HPND 變體） | `licenses/fontconfig/COPYING` | <https://gitlab.freedesktop.org/fontconfig/fontconfig> | `libfontconfig.1.dylib` |
| Little CMS 2 | 2.19.1 | MIT | `licenses/lcms2/LICENSE` | <https://github.com/mm2/Little-CMS> | `liblcms2.2.dylib` |
| uchardet | 0.0.8 | MPL 1.1／GPL 2+／LGPL 2.1+ 三選一（此處依 MPL 1.1） | `licenses/uchardet/COPYING` | <https://gitlab.freedesktop.org/uchardet/uchardet> | `libuchardet.0.dylib` |
| libunibreak | 8.0 | zlib 類寬鬆授權 | `licenses/libunibreak/LICENCE` | <https://github.com/adah1972/libunibreak> | `libunibreak.8.dylib` |
| libsamplerate | 0.2.2 | BSD-2-Clause | `licenses/libsamplerate/COPYING` | <https://github.com/libsndfile/libsamplerate> | `libsamplerate.0.dylib` |
| libb2（BLAKE2） | 0.98.1 | CC0-1.0／OpenSSL／Apache-2.0 三選一 | `licenses/libb2/COPYING` | <https://github.com/BLAKE2/libb2> | `libb2.1.dylib` |
| Brotli | 1.2.1 | MIT | `licenses/brotli/LICENSE` | <https://github.com/google/brotli> | `libbrotlicommon.1.dylib`、`libbrotlidec.1.dylib` |
| GLib | 2.90.1 | LGPL v2.1+ | `licenses/glib/LGPL-2.1-or-later.txt` | <https://gitlab.gnome.org/GNOME/glib> | `libglib-2.0.0.dylib` |
| Graphite2 | 1.3.15 | 四選一（上游原始碼每個檔案的 SPDX 標頭＝`MIT OR MPL-2.0 OR LGPL-2.1-or-later OR GPL-2.0-or-later`；依 1.3.15 原始碼包查證，標頭全檔一致）；Atro 以動態連結的 LGPL-2.1+ 方式使用，原始碼義務同第 1 節 | `licenses/graphite2/LICENSE`（2026-11-30 自 Homebrew graphite2 1.3.15 安裝的 LICENSE 複製） | 下載：<https://github.com/silnrsi/graphite/releases/download/1.3.15/graphite2-1.3.15.tgz>（SBOM 記載）；官方首頁 <https://graphite.sil.org/> | `libgraphite2.3.dylib` |
| gettext libintl | 1.0 | LGPL v2.1+ | `licenses/gettext-libintl/COPYING.LIB` | <https://www.gnu.org/software/gettext/> | `libintl.8.dylib` |
| libjpeg-turbo | 3.2.1 | IJG／BSD-3-Clause／zlib | `licenses/libjpeg-turbo/LICENSE.md` | <https://github.com/libjpeg-turbo/libjpeg-turbo> | `libjpeg.8.dylib` |
| libpng | 1.6.59 | libpng License | `licenses/libpng/LICENSE` | <https://github.com/pnggroup/libpng> | `libpng16.16.dylib` |
| PCRE2 | 10.49 | BSD-3-Clause（含 PCRE2 例外條款） | `licenses/pcre2/LICENCE.md` | <https://github.com/PCRE2Project/pcre2> | `libpcre2-8.0.dylib` |
| LZ4 | 1.10.0 | BSD-2-Clause（函式庫部分） | `licenses/lz4/LICENSE` | <https://github.com/lz4/lz4> | `liblz4.1.dylib` |
| Zstandard | 1.5.7 | BSD-3-Clause（可選 GPL v2，此處依 BSD） | `licenses/zstd/LICENSE` | <https://github.com/facebook/zstd> | `libzstd.1.dylib` |
| XZ Utils（liblzma） | 5.8.4 | 0BSD／公共領域（liblzma 部分） | （無需另附條文；<https://github.com/tukaani-project/xz> 的 COPYING） | <https://github.com/tukaani-project/xz> | `liblzma.5.dylib` |

> 以上版本取自建置機 Homebrew 的 Cellar（2026-11-26 實查）；2026-12-09 以 0.7.0-70 打包用的 `runtime/bundle/BOTTLES.json`（Homebrew 瓶子清單，含 sha256）重新核對並更新 x265、LAME、libvmaf、libvpx、Little CMS、LuaJIT 的版本欄，其餘版本相同。bundle 若重新組裝，請重新核對這張表（`ffmpeg -buildconf`、`otool -L`、`ls Resources/bundle/lib`）。

---

## 3W. 全包版（Windows）內附的程式（Resources/bundle、Resources/mon_vsync、Resources/voice_follow）

| 位置 | 內容 | 版本 | 授權 | 授權檔／原始碼 |
|---|---|---|---|---|
| `bundle/bin/ffmpeg.exe`、`ffprobe.exe` | FFmpeg（內含 x264、x265、libvpx、libass、rubberband 等靜態連結函式庫） | 9.1 essentials_build（Gyan.dev） | **GPL v3**（各內嵌函式庫另依其授權，清單見第 3W-1 節） | `bundle/licenses/ffmpeg/`（LICENSE＋README）、`licenses/ffmpeg/`（GPLv2／v3、LGPL 全文）、`licenses/windows/ffmpeg/`；原始碼見第 1 節 |
| `mon_vsync/` | `libmpv-2.dll`、`mpv.exe`（mpv）、`mpvhost.exe`（Atro）與 128 個相依 DLL | 見第 1b 節 | mpv 組合 **GPL v3**；相依 DLL 逐檔見第 3W-2 節 | `licenses/mpv/`、`licenses/windows/mon_vsync/`、原始碼見第 1b 節 |
| `d3dcompiler_47.dll`（安裝資料夾最上層） | Microsoft Direct3D HLSL Compiler，由 Electron 45.5.0 官方發行檔附上 | 10.0.28000.2270 | **微軟專有**，不屬於 Atro 的 GPLv3 授權範圍；只有二進位、沒有原始碼。未修改（跟官方 `electron-v45.5.0-win32-x64.zip` 裡的檔逐位元組相同） | 微軟把這個檔名列在 Windows SDK 的可散發檔案清單（REDIST）：<https://learn.microsoft.com/legal/windows-sdk/redist>，條款是同一份 SDK 授權的「Distributable Code」一節：<https://learn.microsoft.com/legal/windows-sdk/license>。Electron 的發行檔沒有另附這個檔的條款；我們沒有查到 Electron 說明它取自哪一版 SDK |
| `elevate.exe` | elevate（electron-builder 的安裝程式附的小工具） | 1.0，(c) 2007 Johannes Passing | MIT | `licenses/windows/elevate/`；<https://github.com/jpassing/elevate> |
| `app.asar.unpacked/node_modules/@lydell/node-pty-win32-x64/…/conpty/` | `conpty.dll`、`OpenConsole.exe`（Microsoft Windows Terminal，node-pty 附的） | 1.25.2603.03002 | MIT | `licenses/windows/microsoft-terminal/`；<https://github.com/microsoft/terminal> |
| `bundle/python/Lib/site-packages/_sounddevice_data/portaudio-binaries/` | PortAudio（`libportaudio*.dll`、`libportaudio.dylib`，Python 套件 sounddevice 0.5.6 附的） | 19.7.0 | MIT | `licenses/windows/portaudio/LICENSE.txt`；<https://github.com/PortAudio/portaudio/tree/v19.7.0>；建置：<https://github.com/spatialaudio/portaudio-binaries> |
| 同上，`libportaudio*-asio.dll` | PortAudio ＋ Steinberg ASIO SDK | PortAudio 19.7.0；2025-11-14 建置，ASIO SDK 確切版次上游沒有記載 | ASIO SDK 可選 Steinberg ASIO 專有授權或 GPL v3，**Atro 依 GPL v3 散布** | `licenses/windows/portaudio/ASIO_SDK_LICENSE.txt`、`licenses/GNU/gpl-3.0.txt`；<https://www.steinberg.net/asiosdk>。ASIO 是 Steinberg Media Technologies GmbH 的商標 |
| `bundle/llama/{vulkan,cpu}/`、`bundle/python/` 內的 `msvcp140.dll`、`vcruntime140.dll`、`vcruntime140_1.dll`；`bundle/python/` 另有 `msvcp140_1.dll`；`bundle/python/Lib/site-packages/numpy.libs/` 的 `msvcp140-*.dll`（numpy 官方套件附的） | Microsoft Visual C++ 2015–2022 執行階段（x64） | 14.40 以上（打包機 System32）；numpy 那份由套件帶來，版本以實際內附的檔為準 | Microsoft Visual Studio 授權條款的「可散發程式碼」（Visual C++ Redistributable 檔案，允許隨應用程式 app-local 散布） | 微軟專有、無原始碼；條款見 <https://learn.microsoft.com/cpp/windows/redistributing-visual-cpp-files>。0.7.0-71 起附上，乾淨 Windows 不必另裝 VC++ |
| `bundle/python/` | CPython 3.12.8 embeddable＋site-packages（numpy、pillow、scipy、huggingface_hub、opencv-contrib-python、mediapipe 及其相依） | 3.12.8 | PSF License；套件授權見第 5 節（Windows wheel 的實際版本與授權檔在 `bundle/python/Lib/site-packages/*.dist-info`） | <https://www.python.org/downloads/release/python-3128/>；套件原始碼＝各套件的 PyPI／GitHub |
| `bundle/python/Lib/site-packages/cv2/cv2.pyd` 裡面 | Intel IPP ICV（Intel Integrated Performance Primitives 的電腦視覺子集），由 OpenCV 官方 Windows 套件靜態連結 | 2026.1.0（`cv2.pyd` 內的建置資訊） | **Intel 專有**，不屬於 Atro 的 GPLv3 授權範圍；只提供二進位、沒有原始碼，可以原樣散布，禁止反向工程、反編譯、反組譯和修改 | 見下方「OpenCV 內含的 Intel IPP」 |
| `bundle/llama/vulkan`、`cpu` | llama.cpp 官方預編譯 | b12726 | MIT；libomp＝Apache-2.0 with LLVM Exception | `bundle/llama/LICENSE-llama.cpp.txt`、各資料夾 `LICENSE-LLVM-OpenMP` |
| `voice_follow/` | sherpa-onnx-node（win-x64）＋小模型 small-ctc-zh-int8 | 2.0.3 | Apache-2.0 | <https://github.com/k2-fsa/sherpa-onnx> |
| `models/` | YuNet／SFace（OpenCV Zoo）、MediaPipe 模型 | 見第 6 節 | MIT／Apache-2.0 | 見第 6 節 |

**OpenCV 內含的 Intel IPP**：Windows 版的 OpenCV（opencv-contrib-python 5.1.0.95 官方套件，未經本專案修改）靜態連結了 Intel IPP ICV 2026.1.0。著作權聲明與條款（Intel Simplified Software License，2022 年 10 月版）在 `bundle/python/Lib/site-packages/cv2/LICENSE-3RD-PARTY.txt` 和 `opencv_contrib_python-5.1.0.95.dist-info/LICENSE-3RD-PARTY.txt`。OpenCV 附的那份條款，標題寫的是「Intel IPP 2021 Update 10」；我們沒有查到 2026.1.0 專屬的條款，所以不能確認兩者相同。Copyright (C) 1997 Intel Corporation。

*Intel IPP inside OpenCV*: the OpenCV build for Windows (the official opencv-contrib-python 5.1.0.95 package, not modified by this project) statically links Intel IPP ICV 2026.1.0 into `cv2.pyd`. It is proprietary Intel software, is not covered by Atro's GPLv3 license, and comes in binary form only. It may be redistributed unmodified. Reverse engineering, decompilation, disassembly and modification are not permitted. The copyright notice and terms are in the two `LICENSE-3RD-PARTY.txt` files named above. The terms that OpenCV ships are headed "Intel IPP 2021 Update 10". We found no terms specific to 2026.1.0, so we cannot confirm that they are the same.

Windows 全包版的 Python site-packages 另附下列套件：PyYAML（MIT）、tqdm（MPL-2.0／MIT）、protobuf 7.36.2（BSD-3-Clause）與 pip（MIT），授權檔在各套件的 `*.dist-info`；onnxruntime（MIT），授權檔在套件資料夾 `onnxruntime/LICENSE` 與 `onnxruntime/ThirdPartyNotices.txt`；tokenizers（Apache-2.0），套件沒有附授權檔，全文在 `licenses/python/tokenizers-0.23.3/`。**不附語音辨識本體** faster-whisper 1.2.1、ctranslate2 4.9.1、av 16.1.0（含 FFmpeg 函式庫，GPL）：第一次做逐字稿時由使用者同意條款後，從 PyPI 下載到使用者資料夾（版本與 SHA-256 固定在 `core/models.json` 的 `asr-runtime-win`）。

**Windows 全包版 Python 套件的實際版本（winmon，2026-12-04 逐一對過 `bundle/python/Lib/site-packages/*.dist-info`）**：第 5 節表格的版本是 Mac 全包版的；Windows wheel 有下列幾個版本不同（授權不變，授權檔在各 `*.dist-info`；表上沒列的套件版本與第 5 節相同）。

| 套件 | Windows 內附版本 | 第 5 節（Mac）版本 |
|---|---|---|
| numpy | 2.4.6 | 2.5.4 |
| scipy | 1.17.1 | 1.18.1 |
| huggingface_hub | 2.5.0 | 2.4.0 |
| httpx2／httpcore2 | 2.16.2 | 2.16.0 |
| certifi | 2026.11.20 | 2026.10.23 |
| fonttools | 4.69.1 | 4.68.0 |
| PyYAML | 6.0.4 | 6.0.3 |
| click | 8.5.1 | 8.5.0 |
| filelock | 4.3.2 | 4.2.9 |
| packaging | 26.4 | 26.3 |
| contourpy | 1.3.3 | 1.4.0 |
| colorama（Windows 專用，BSD-3-Clause） | 0.4.6 | （Mac 沒有） |

固定版本的項目（`desktop/build/bundle_win.json`）：pip 26.3、onnxruntime 1.32.0、tokenizers 0.23.3、PyYAML 6.0.4；numpy、pillow、scipy、huggingface_hub、opencv-contrib-python、mediapipe 在組裝時抓當時最新的 wheel，所以**以每一包安裝檔實際內附的 `*.dist-info` 為準**。

Windows 全包版**不內附**：語音辨識本體（見上）、Whisper 的 CUDA 執行庫（有 NVIDIA 顯示卡、使用者同意才從 PyPI 下載 `nvidia-cublas-cu12` 12.9.2.10；cuDNN 不下載）、CUDA 版 llama.cpp（系統設定另下載）、看圖模型（第一次用到時下載）。ctranslate2 4.9.1 官方套件附的 `cudnn64_9.dll` 在解開時拿掉：該套件的官方建置沒有啟用 cuDNN（`WITH_CUDNN=OFF`），`ctranslate2.dll` 也沒有引用它。

### 3W-1. `ffmpeg.exe`、`ffprobe.exe` 靜態連結的函式庫

版本取自建置者附的 README（`bundle/licenses/ffmpeg/README.txt`）；標「字串」的取自執行檔內的版本字串。授權全文在 `licenses/windows/ffmpeg/<元件>/`。不含 libdvdcss、libdvdread、libdvdnav。

| 元件 | 版本 | 授權 |
|---|---|---|
| amf-headers | 1.5.3-1 | MIT |
| aom | v3.15.3-196-ge0425ecc02 | BSD-2-Clause（另附專利授權） |
| avisynth+ | v3.7.6-82-gb5ec8855 | GPL-2.0-or-later（只用標頭檔，另有連結例外） |
| cairo | 1.18.6-9-g07adef44b | LGPL-2.1 或 MPL-1.1 |
| curl | curl-8_23_0-379-g9637d6b844 | curl（MIT 類） |
| ffnvcodec | n13.1.15.0-4-gf205307 | MIT（只用標頭檔） |
| freetype | VER-2-15-0-30-gdbb00e52 | FTL 或 GPL-2.0 |
| fribidi | v1.0.18 | LGPL-2.1-or-later |
| game-music-emu | 0.6.3-250-g8238afd | LGPL-2.1-or-later |
| gsm | 1.0.24-1 | TU Berlin（寬鬆） |
| harfbuzz | 15.1.0-143-g7621b1cf | MIT（Old MIT） |
| lame | 4.0-1 | LGPL-2.0-or-later |
| libass | 0.17.5-25-g21b5a54 | ISC |
| libssh | 0.12.2-1 | LGPL-2.1-or-later |
| libvo-amrwbenc | v0.1.3-7-g884dd24 | Apache-2.0 |
| libvpl | v2.17.0-2-g412c5cf | MIT |
| libwebp | v1.6.0-398-g7c382bd | BSD-3-Clause |
| openal-soft | 255a0e2785 | LGPL-2.0-or-later（部分 BSD-3-Clause） |
| opencore-amr | 0.1.6-1 | Apache-2.0 |
| openjpeg2 | 2.5.4-2 | BSD-2-Clause |
| openmpt | libopenmpt-0.2.6774-beta20-11233-g8ec17a9c | BSD-3-Clause |
| opus | v1.6.1-101-g0145a624 | BSD-3-Clause |
| rubberband | v4.0.0-2-ge4296ac | GPL-2.0-or-later |
| SDL | release-3.4.0-1837-gfda4ece27 | Zlib |
| speex | Speex-1.2.1-58-g09b569d | BSD-3-Clause |
| srt | v1.5.7-25-g80e0bc4 | MPL-2.0 |
| theora | v1.2.0alpha1-224-g28fd5ec | BSD-3-Clause |
| vaapi | 2.11.0.pre1-281-gf052e984 | MIT |
| vapoursynth | R82-2-gdfe97e09 | LGPL-2.1-or-later |
| vidstab | v1.1.0-291-ge2445c4 | GPL-2.0-or-later |
| vmaf | v3.2.1-71-ga6ed0f1 | BSD-2-Clause-Patent |
| vorbis | v1.3.7-37-g1b75110b | BSD-3-Clause |
| vpx | v1.17.0-100-ge019cffb8 | BSD-3-Clause |
| x264 | 0.165.3223 | GPL-2.0-or-later |
| x265 | 4.3-107-g0aa41217 | GPL-2.0-or-later |
| xvidcore | 1.3.7-5 | GPL-2.0-or-later |
| zeromq | 4.3.5-5 | MPL-2.0 |
| zimg | release-3.0.6-253-g67e0603 | WTFPL |
| gmp | 6.3.0（字串） | LGPL-3.0-or-later 或 GPL-2.0-or-later |
| gnutls | 3.8.13（字串） | LGPL-2.1-or-later（部分 GPL-3.0-or-later） |
| libsodium | 1.0.22（字串） | ISC |
| libunibreak | 5.1（字串） | Zlib |
| nettle | 4.0（字串） | LGPL-3.0-or-later 或 GPL-2.0-or-later |
| openssl | 3.6.3（字串）、3.6.5（字串） | Apache-2.0 |
| pixman | 0.44.2（字串） | MIT |
| zlib | 1.3.2（字串） | Zlib |

另含 brotli、bzip2、expat 2.10.0、fontconfig、libiconv、libidn2、libogg、libpng、libpsl、libtasn1、libunistring、libxml2、mpg123 1.33.7、nghttp2、xz、zstd 等間接相依，授權同第 3W-2 節同名元件，全文在 `licenses/windows/mon_vsync/<元件>/`。README 沒有列它們的版本；libiconv、libidn2、libpng、libtasn1 的版本是依建置日期推定，見原始碼包的 `SOURCE_PACK_README.md`。

### 3W-2. `mon_vsync/` 的相依 DLL

全部來自 MSYS2 ucrt64 官方套件，未修改，每個檔的 SHA-256 都跟套件裡的相同。授權欄是套件標示的 SPDX 或名稱；全文在 `licenses/windows/mon_vsync/<元件>/`。原始碼：`https://repo.msys2.org/mingw/sources/` 加上最後一欄的檔名，Release 的原始碼包也附同一份。

| 元件 | 版本 | DLL | 授權 | 原始碼檔名 |
|---|---|---|---|---|
| aom | 3.15.3-1 | `libaom.dll` | BSD-2-Clause | `mingw-w64-aom-3.15.3-1.src.tar.zst` |
| brotli | 1.2.1-1 | `libbrotlicommon.dll`、`libbrotlidec.dll`、`libbrotlienc.dll` | MIT | `mingw-w64-brotli-1.2.1-1.src.tar.zst` |
| bzip2 | 1.0.8-4 | `libbz2-1.dll` | bzip2（BSD 類） | `mingw-w64-bzip2-1.0.8-4.src.tar.zst` |
| cairo | 1.18.6-2 | `libcairo-2.dll`、`libcairo-gobject-2.dll` | LGPL-2.1-or-later OR MPL-1.1 | `mingw-w64-cairo-1.18.6-2.src.tar.zst` |
| curl | 8.23.0-3 | `libcurl-4.dll` | MIT | `mingw-w64-curl-8.23.0-3.src.tar.zst` |
| dav1d | 1.5.5-1 | `libdav1d-7.dll` | BSD-2-Clause | `mingw-w64-dav1d-1.5.5-1.src.tar.zst` |
| expat | 2.11.0-1 | `libexpat-1.dll` | MIT | `mingw-w64-expat-2.11.0-1.src.tar.zst` |
| ffmpeg | 9.1-1 | `avcodec-63.dll`、`avdevice-63.dll`、`avfilter-12.dll`、`avformat-63.dll`、`avutil-61.dll`、`swresample-7.dll`、`swscale-10.dll` | GPL-3.0-or-later | `mingw-w64-ffmpeg-9.1-1.src.tar.zst` |
| fftw | 3.3.11-2 | `libfftw3-3.dll` | GPL-2.0-or-later | `mingw-w64-fftw-3.3.11-2.src.tar.zst` |
| fontconfig | 2.18.4-1 | `libfontconfig-1.dll` | MIT 類（HPND 變體） | `mingw-w64-fontconfig-2.18.4-1.src.tar.zst` |
| freetype | 2.15.0-1 | `libfreetype-6.dll` | GPL-2.0-or-later OR FTL | `mingw-w64-freetype-2.15.0-1.src.tar.zst` |
| fribidi | 1.0.18-1 | `libfribidi-0.dll` | LGPL-2.1-or-later | `mingw-w64-fribidi-1.0.18-1.src.tar.zst` |
| gdk-pixbuf2 | 2.44.8-1 | `libgdk_pixbuf-2.0-0.dll` | LGPL-2.1-or-later | `mingw-w64-gdk-pixbuf2-2.44.8-1.src.tar.zst` |
| gettext-runtime | 1.0-1 | `libintl-8.dll` | GPL-3.0-or-later AND LGPL-2.1-or-later | `mingw-w64-gettext-1.0-1.src.tar.zst` |
| ggml | 1.0.0-1 | `ggml-1.dll`、`ggml-base-1.dll` | MIT | `mingw-w64-ggml-1.0.0-1.src.tar.zst` |
| glib2 | 2.90.2-1 | `libgio-2.0-0.dll`、`libglib-2.0-0.dll`、`libgmodule-2.0-0.dll`、`libgobject-2.0-0.dll` | LGPL-2.1-or-later | `mingw-w64-glib2-2.90.2-1.src.tar.zst` |
| gmp | 6.3.0-2 | `libgmp-10.dll` | LGPL-3.0-or-later 或 GPL-2.0-or-later | `mingw-w64-gmp-6.3.0-2.src.tar.zst` |
| gnutls | 3.8.14-1 | `libgnutls-30.dll` | GPL-3.0-or-later；LGPL-2.1-or-later | `mingw-w64-gnutls-3.8.14-1.src.tar.zst` |
| graphite2 | 1.3.15-1 | `libgraphite2.dll` | LGPL-2.1-or-later | `mingw-w64-graphite2-1.3.15-1.src.tar.zst` |
| gsm | 1.0.24-1 | `libgsm.dll` | TU Berlin（寬鬆） | `mingw-w64-gsm-1.0.24-1.src.tar.zst` |
| harfbuzz | 15.2.0-1 | `libharfbuzz-0.dll` | MIT | `mingw-w64-harfbuzz-15.2.0-1.src.tar.zst` |
| highway | 1.4.0-3 | `libhwy.dll` | Apache-2.0 | `mingw-w64-highway-1.4.0-3.src.tar.zst` |
| jbigkit | 2.1-6 | `libjbig-0.dll` | GPL-2.0-or-later | `mingw-w64-jbigkit-2.1-6.src.tar.zst` |
| lame | 4.0-1 | `libmp3lame-0.dll` | LGPL-2.1-or-later | `mingw-w64-lame-4.0-1.src.tar.zst` |
| lcms2 | 2.20-1 | `liblcms2-2.dll` | MIT AND GPL-3.0-or-later | `mingw-w64-lcms2-2.20-1.src.tar.zst` |
| lerc | 4.1.1-1 | `libLerc.dll` | Apache-2.0 | `mingw-w64-lerc-4.1.1-1.src.tar.zst` |
| libass | 0.17.5-1 | `libass-9.dll` | ISC | `mingw-w64-libass-0.17.5-1.src.tar.zst` |
| libbluray | 1.5.0-1 | `libbluray-4.dll` | LGPL-2.1-or-later | `mingw-w64-libbluray-1.5.0-1.src.tar.zst` |
| libcaca | 0.99.beta20-8 | `libcaca-0.dll` | LGPL-2.1-or-later | `mingw-w64-libcaca-0.99.beta20-8.src.tar.zst` |
| libdatrie | 0.2.14-1 | `libdatrie-1.dll` | LGPL-2.1-or-later | `mingw-w64-libdatrie-0.2.14-1.src.tar.zst` |
| libdeflate | 1.26-1 | `libdeflate.dll` | MIT | `mingw-w64-libdeflate-1.26-1.src.tar.zst` |
| libdovi | 3.4.0-1 | `libdovi.dll` | MIT | `mingw-w64-libdovi-3.4.0-1.src.tar.zst` |
| libffi | 3.8.2-1 | `libffi-8.dll` | MIT | `mingw-w64-libffi-3.8.2-1.src.tar.zst` |
| libgcc | 16.2.0-7 | `libgcc_s_seh-1.dll` | GPL-3.0-or-later WITH GCC-exception-3.1 AND GFDL-1.3-or-later | `mingw-w64-gcc-16.2.0-7.src.tar.zst` |
| libgme | 0.6.5-3 | `libgme.dll` | LGPL-2.1-or-later | `mingw-w64-libgme-0.6.5-3.src.tar.zst` |
| libgomp | 16.2.0-7 | `libgomp-1.dll` | GPL-3.0-or-later WITH GCC-exception-3.1 AND GFDL-1.3-or-later | `mingw-w64-gcc-16.2.0-7.src.tar.zst` |
| libiconv | 1.19.1-1 | `libiconv-2.dll` | LGPL-2.1-or-later；documentation:GPL-3.0-or-later | `mingw-w64-libiconv-1.19.1-1.src.tar.zst` |
| libidn2 | 2.3.8-5 | `libidn2-0.dll` | GPL-2.0-or-later；LGPL-3.0-or-later | `mingw-w64-libidn2-2.3.8-5.src.tar.zst` |
| libjpeg-turbo | 3.2.1-1 | `libjpeg-8.dll` | IJG／BSD-3-Clause／Zlib | `mingw-w64-libjpeg-turbo-3.2.1-1.src.tar.zst` |
| libjxl | 0.13.0-1 | `libjxl.dll`、`libjxl_cms.dll`、`libjxl_threads.dll` | BSD-3-Clause | `mingw-w64-libjxl-0.13.0-1.src.tar.zst` |
| liblc3 | 1.1.3-1 | `liblc3-1.dll` | Apache-2.0 | `mingw-w64-liblc3-1.1.3-1.src.tar.zst` |
| libmodplug | 0.8.9.2-1 | `libmodplug-1.dll` | 公共領域 | `mingw-w64-libmodplug-0.8.9.2-1.src.tar.zst` |
| libogg | 1.3.6-1 | `libogg-0.dll` | BSD-3-Clause | `mingw-w64-libogg-1.3.6-1.src.tar.zst` |
| libplacebo | 7.387.0-1 | `libplacebo-387.dll` | LGPL-2.1-or-later | `mingw-w64-libplacebo-7.387.0-1.src.tar.zst` |
| libpng | 1.6.59-2 | `libpng16-16.dll` | libpng | `mingw-w64-libpng-1.6.59-2.src.tar.zst` |
| libpsl | 0.21.5-3 | `libpsl-5.dll` | MIT | `mingw-w64-libpsl-0.21.5-3.src.tar.zst` |
| librsvg | 2.63.4-1 | `librsvg-2-2.dll` | LGPL-2.1-or-later | `mingw-w64-librsvg-2.63.4-1.src.tar.zst` |
| libsamplerate | 0.2.2-1 | `libsamplerate-0.dll` | BSD-2-Clause | `mingw-w64-libsamplerate-0.2.2-1.src.tar.zst` |
| libsoxr | 0.1.3-6 | `libsoxr.dll` | LGPL-2.1-or-later | `mingw-w64-libsoxr-0.1.3-6.src.tar.zst` |
| libssh | 0.12.2-2 | `libssh.dll` | LGPL-2.1-or-later | `mingw-w64-libssh-0.12.2-2.src.tar.zst` |
| libssh2 | 1.11.1-4 | `libssh2-1.dll` | BSD-3-Clause | `mingw-w64-libssh2-1.11.1-4.src.tar.zst` |
| libstdc++ | 16.2.0-7 | `libstdc++-6.dll` | GPL-3.0-or-later WITH GCC-exception-3.1 AND GFDL-1.3-or-later | `mingw-w64-gcc-16.2.0-7.src.tar.zst` |
| libtasn1 | 4.21.0-2 | `libtasn1-6.dll` | GPL-3.0-or-later AND LGPL-2.1-or-later | `mingw-w64-libtasn1-4.21.0-2.src.tar.zst` |
| libthai | 0.1.30-1 | `libthai-0.dll` | LGPL-2.1-or-later | `mingw-w64-libthai-0.1.30-1.src.tar.zst` |
| libtheora | 1.2.0-2 | `libtheoradec-2.dll`、`libtheoraenc-2.dll` | BSD-3-Clause | `mingw-w64-libtheora-1.2.0-2.src.tar.zst` |
| libtiff | 4.7.2-2 | `libtiff-6.dll` | MIT | `mingw-w64-libtiff-4.7.2-2.src.tar.zst` |
| libunibreak | 7.0-1 | `libunibreak-7.dll` | Zlib | `mingw-w64-libunibreak-7.0-1.src.tar.zst` |
| libunistring | 1.5-1 | `libunistring-5.dll` | LGPL-3.0-or-later OR GPL-3.0-or-later | `mingw-w64-libunistring-1.5-1.src.tar.zst` |
| libva | 2.24.1-1 | `libva.dll`、`libva_win32.dll` | MIT | `mingw-w64-libva-2.24.1-1.src.tar.zst` |
| libvorbis | 1.3.7-3 | `libvorbis-0.dll`、`libvorbisenc-2.dll` | BSD-3-Clause | `mingw-w64-libvorbis-1.3.7-3.src.tar.zst` |
| libvpl | 2.17.0-1 | `libvpl-2.dll` | MIT | `mingw-w64-libvpl-2.17.0-1.src.tar.zst` |
| libvpx | 1.17.0-1 | `libvpx-1.dll` | BSD-3-Clause | `mingw-w64-libvpx-1.17.0-1.src.tar.zst` |
| libwebp | 1.6.0-1 | `libsharpyuv-0.dll`、`libwebp-7.dll`、`libwebpmux-3.dll` | BSD-3-Clause | `mingw-w64-libwebp-1.6.0-1.src.tar.zst` |
| libwinpthread | 14.0.0.r598.ge3d18511f-1 | `libwinpthread-1.dll` | MIT AND BSD-3-Clause | `mingw-w64-winpthreads-14.0.0.r598.ge3d18511f-1.src.tar.zst` |
| libx264 | 0.165.r3222.b35605a-3 | `libx264-165.dll` | GPL-2.0-or-later | `mingw-w64-x264-0.165.r3222.b35605a-3.src.tar.zst` |
| libxml2 | 2.15.4-3 | `libxml2-16.dll` | MIT | `mingw-w64-libxml2-2.15.4-3.src.tar.zst` |
| luajit | 2.1.1793275035-1 | `lua51.dll` | MIT | `mingw-w64-luajit-2.1.1793275035-1.src.tar.zst` |
| mpg123 | 1.33.7-2 | `libmpg123-0.dll` | LGPL-2.1-or-later | `mingw-w64-mpg123-1.33.7-2.src.tar.zst` |
| nettle | 4.0-1 | `libhogweed-7.dll`、`libnettle-9.dll` | GPL-2.0-or-later；LGPL-3.0-or-later | `mingw-w64-nettle-4.0-1.src.tar.zst` |
| nghttp2 | 1.71.0-1 | `libnghttp2-14.dll` | MIT | `mingw-w64-nghttp2-1.71.0-1.src.tar.zst` |
| nghttp3 | 1.19.0-1 | `libnghttp3-9.dll` | MIT | `mingw-w64-nghttp3-1.19.0-1.src.tar.zst` |
| ngtcp2 | 1.26.0-3 | `libngtcp2-16.dll`、`libngtcp2_crypto_ossl-0.dll` | MIT | `mingw-w64-ngtcp2-1.26.0-3.src.tar.zst` |
| openal | 1.25.2-1 | `libopenal-1.dll` | GPL-2.0-or-later | `mingw-w64-openal-1.25.2-1.src.tar.zst` |
| opencore-amr | 0.1.6-1 | `libopencore-amrnb-0.dll`、`libopencore-amrwb-0.dll` | Apache-2.0 | `mingw-w64-opencore-amr-0.1.6-1.src.tar.zst` |
| openjpeg2 | 2.5.4-2 | `libopenjp2-7.dll` | BSD-2-Clause | `mingw-w64-openjpeg2-2.5.4-2.src.tar.zst` |
| openssl | 4.1.0-1 | `libcrypto-4-x64.dll`、`libssl-4-x64.dll` | Apache-2.0 | `mingw-w64-openssl-4.1.0-1.src.tar.zst` |
| opus | 1.6.1-2 | `libopus-0.dll` | BSD-3-Clause | `mingw-w64-opus-1.6.1-2.src.tar.zst` |
| p11-kit | 0.26.6-1 | `libp11-kit-0.dll` | BSD-3-Clause | `mingw-w64-p11-kit-0.26.6-1.src.tar.zst` |
| pango | 1.58.2-1 | `libpango-1.0-0.dll`、`libpangocairo-1.0-0.dll`、`libpangoft2-1.0-0.dll`、`libpangowin32-1.0-0.dll` | LGPL-2.1 | `mingw-w64-pango-1.58.2-1.src.tar.zst` |
| pcre2 | 10.49-2 | `libpcre2-8-0.dll` | BSD-3-Clause | `mingw-w64-pcre2-10.49-2.src.tar.zst` |
| pixman | 0.46.4-3 | `libpixman-1-0.dll` | MIT | `mingw-w64-pixman-0.46.4-3.src.tar.zst` |
| rav1e | 0.8.1-1 | `librav1e.dll` | BSD-2-Clause | `mingw-w64-rav1e-0.8.1-1.src.tar.zst` |
| rtmpdump | 2.6-2 | `librtmp-1.dll` | GPL-2.0-or-later；LGPL-2.1-or-later | `mingw-w64-rtmpdump-2.6-2.src.tar.zst` |
| rubberband | 4.0.0-1 | `librubberband-3.dll` | GPL-2.0-or-later | `mingw-w64-rubberband-4.0.0-1.src.tar.zst` |
| shaderc | 2026.4-1 | `libshaderc_shared.dll` | Apache-2.0 | `mingw-w64-shaderc-2026.4-1.src.tar.zst` |
| speex | 1.2.1-1 | `libspeex-1.dll` | BSD-3-Clause | `mingw-w64-speex-1.2.1-1.src.tar.zst` |
| spirv-cross | 1~1.4.363.0-1 | `libspirv-cross-c-shared.dll` | Apache-2.0 | `mingw-w64-spirv-cross-1~1.4.363.0-1.src.tar.zst` |
| srt | 1.5.7-2 | `libsrt.dll` | MPL-2.0 | `mingw-w64-srt-1.5.7-2.src.tar.zst` |
| svt-av1 | 4.3.0-1 | `libSvtAv1Enc-4.dll` | BSD-3-Clause-Clear | `mingw-w64-svt-av1-4.3.0-1.src.tar.zst` |
| uchardet | 0.0.8-2 | `libuchardet.dll` | MPL-1.1 | `mingw-w64-uchardet-0.0.8-2.src.tar.zst` |
| vid.stab | 1.1.2-1 | `libvidstab.dll` | GPL-2.0-or-later | `mingw-w64-vid.stab-1.1.2-1.src.tar.zst` |
| vulkan-loader | 1~1.4.363.0-1 | `vulkan-1.dll` | Apache-2.0 | `mingw-w64-vulkan-loader-1~1.4.363.0-1.src.tar.zst` |
| whisper.cpp | 1~1.9.5.r334.g5922450fb-1 | `libwhisper-1.dll` | MIT | `mingw-w64-whisper.cpp-1~1.9.5.r334.g5922450fb-1.src.tar.zst` |
| x265 | 4.3-1 | `libx265-217.dll` | GPL-2.0-or-later | `mingw-w64-x265-4.3-1.src.tar.zst` |
| xvidcore | 1.3.7-5 | `xvidcore.dll` | GPL-2.0-or-later | `mingw-w64-xvidcore-1.3.7-5.src.tar.zst` |
| xz | 5.8.4-1 | `liblzma-5.dll` | 0BSD AND LGPL-2.1-or-later AND GPL-2.0-or-later | `mingw-w64-xz-5.8.4-1.src.tar.zst` |
| zimg | 3.0.6-3 | `libzimg-2.dll` | WTFPL | `mingw-w64-zimg-3.0.6-3.src.tar.zst` |
| zlib | 1.4-2 | `libz-1.dll`、`zlib1.dll` | Zlib | `mingw-w64-zlib-1.4-2.src.tar.zst` |
| zstd | 1.6.0-1 | `libzstd.dll` | BSD-3-Clause OR GPL-2.0-or-later | `mingw-w64-zstd-1.6.0-1.src.tar.zst` |
| zvbi | 0.2.46-1 | `libzvbi-0.dll` | GPL-2.0-or-later AND BSD-2-Clause AND LGPL-2.1-or-later AND MIT | `mingw-w64-zvbi-0.2.46-1.src.tar.zst` |

`mon_vsync/` 的 `librsvg`、`rav1e`、`libdovi` 是 Rust 程式，連結的 crate 依各自授權（多為 MIT、Apache-2.0，librsvg 另有 MPL-2.0），清單在原始碼的 `Cargo.lock`。

### 3W-3. 安裝程式與解除安裝程式（NSIS）

下面這些檔包在安裝程式裡，安裝時才暫時解開，不在 Atro 的程式資料夾。除了 `nsis7z.dll`，其餘外掛也包在解除安裝程式 `Uninstall Atro.exe` 裡。檔案都由打包工具 electron-builder 附上，Atro 沒有修改。

| 檔案 | 內容與版本 | 授權 | 原始碼 |
|---|---|---|---|
| 安裝程式與解除安裝程式的外殼 | NSIS，electron-builder 的 nsis-3.0.4.1 | zlib/libpng | 原始碼包附最接近的官方版本 NSIS 3.04（推定）；<https://nsis.sourceforge.io> |
| `System.dll`、`nsDialogs.dll`、`nsExec.dll` | NSIS 3.04 的外掛 | zlib/libpng | 同上 |
| `StdUtils.dll` | StdUtils 1.14（檔案版本 1.1.4.0） | **LGPL v2.1 或以上** | 原始碼包；<https://github.com/lordmulder/stdutils> |
| `nsis7z.dll` | Nsis7z 19.00（以 7-Zip 19.00 為基礎） | **LGPL v2.1 或以上**；7-Zip 的 Rar 相關檔另有 unRAR 限制 | 原始碼包（外掛和 7-Zip 19.00 兩份）；<https://nsis.sourceforge.io/Nsis7z_plug-in> |
| `UAC.dll` | UAC 0.2.4c | zlib/libpng | 原始碼包 |
| `WinShell.dll` | 官網標 20121005，作者 Anders | 官網只標「Freeware」，**查不到授權全文** | **查不到原始碼**；<https://nsis.sourceforge.io/WinShell_plug-in> |

LGPL v2.1 全文在 `licenses/ffmpeg/COPYING.LGPLv2.1`。原始碼在 Release 的 Windows 第三方原始碼包 `1-main` 的 `sources/nsis/`、`sources/nsis-plugins/`。

*Installer and uninstaller (NSIS)*: these files are part of the installer and are not in Atro's program folder; all of the plug-ins except `nsis7z.dll` are also inside `Uninstall Atro.exe`. StdUtils and Nsis7z are under the LGPL v2.1 or later, and their source is in the Windows third-party source pack. `WinShell.dll` is labeled only "Freeware" on its official page; we could not find its full license text or source.

### Windows 版語音辨識用到的專有元件（不在安裝檔裡）

下列元件是各公司的專有軟體，第一次做逐字稿時由使用者同意條款後才下載。它們**不屬於 Atro 的 GPLv3 授權範圍，也沒有原始碼**，各依自己的授權條款（`licenses/` 安裝後在 `resources/licenses/`，在原始碼倉庫是 `desktop/build/licenses/`）：

| 元件 | 在哪裡 | 授權全文 |
|---|---|---|
| Intel OpenMP Runtime 2025.3.0 | `libiomp5md.dll`（ctranslate2 套件附的） | `licenses/intel-openmp/LICENSE.txt`、`third-party-programs.txt` |
| Intel oneMKL 2025.3.0 | 靜態連結在 `ctranslate2.dll` 裡 | `licenses/intel-onemkl/LICENSE.txt` |
| NVIDIA CUDA Runtime 12.8 | 靜態連結在 `ctranslate2.dll` 裡 | `licenses/nvidia-cuda-runtime/License.txt` |
| NVIDIA cuBLAS 12.9（選用） | `cublas64_12.dll`、`cublasLt64_12.dll`、`nvblas64_12.dll`（`nvidia-cublas-cu12` 套件） | 套件內 `*.dist-info/licenses/License.txt` |

使用或散布這些元件時：

- 不得對這些元件做反向工程、反編譯或反組譯，也不得修改它們，或移除其中的著作權與專有聲明。
- 這些元件照現狀提供。Intel、NVIDIA 和它們的供應商，依各自授權條款裡的免責與責任限制，不對你負擔賠償責任；這些限制對你同樣適用。
- NVIDIA 的授權只涵蓋在有 NVIDIA 顯示卡的系統上使用。
- 以上只適用於表列的元件，不限制你對 Atro 本身和其他開源元件依 GPL、LGPL 等授權享有的權利。

`ctranslate2.dll` 本身是 MIT，裡面另外靜態連結 oneDNN 3.1.1（Apache-2.0，開源），授權在 `licenses/ctranslate2/`、`licenses/onednn/`。

核對方式（2026-12-24）：`libiomp5md.dll` 的 SHA-256 跟 Intel 官方套件 `intel-openmp 2025.3.0` 裡的檔相同；`ctranslate2.dll` 跟官方套件 `ctranslate2 4.9.1` 裡的檔相同（SHA-256 `00d677b8eec690ee20fb9415c148f97f13398ca80d29a73ee3f18fa7b7bf04e0`）。靜態連結的元件與版本，依該檔內的字串、匯入表和 CTranslate2 v4.9.1 的官方建置腳本判讀。微軟的專有執行庫和 OpenCV 內含的 Intel IPP（在安裝檔裡）另見第 3W 節的表；Electron 附的微軟 `d3dcompiler_47.dll` 也在安裝檔裡，同樣見第 3W 節。

### Proprietary components used for speech recognition on Windows (not in the installer)

The following components are proprietary software of their respective owners and are downloaded only after the user agrees to the terms, the first time they transcribe. They are **not covered by Atro's GPLv3 license, and no source code is available for them**. Each is under its own license (`licenses/` is `resources/licenses/` after installation and `desktop/build/licenses/` in the source repository):

| Component | Where it is | Full license |
|---|---|---|
| Intel OpenMP Runtime 2025.3.0 | `libiomp5md.dll` (shipped with the ctranslate2 package) | `licenses/intel-openmp/LICENSE.txt`, `third-party-programs.txt` |
| Intel oneMKL 2025.3.0 | Statically linked into `ctranslate2.dll` | `licenses/intel-onemkl/LICENSE.txt` |
| NVIDIA CUDA Runtime 12.8 | Statically linked into `ctranslate2.dll` | `licenses/nvidia-cuda-runtime/License.txt` |
| NVIDIA cuBLAS 12.9 (optional) | `cublas64_12.dll`, `cublasLt64_12.dll`, `nvblas64_12.dll` (`nvidia-cublas-cu12` package) | `*.dist-info/licenses/License.txt` in the package |

When you use or redistribute these components:

- You may not reverse engineer, decompile or disassemble them, modify them, or remove copyright or other proprietary notices from them.
- They are provided "as is". The disclaimers and limitations of liability in the Intel and NVIDIA licenses, which protect Intel, NVIDIA and their suppliers, also apply to you.
- NVIDIA's license covers use only in systems with NVIDIA GPUs.
- These terms apply only to the components listed above. They do not limit your rights to Atro itself or to other open-source components under the GPL, LGPL or other licenses.

`ctranslate2.dll` itself is under the MIT license. It also statically links oneDNN 3.1.1 (Apache-2.0, open source). See `licenses/ctranslate2/` and `licenses/onednn/`.

---

## 4. App 本體

| 元件 | 版本 | 授權 | 授權檔 |
|---|---|---|---|
| Electron | 45.5.0 | MIT | App 內 `Contents/Resources/LICENSE.electron.txt`（electron-builder 自動附上）；另見 `licenses/electron/LICENSE` |
| Chromium（隨 Electron） | 156.0.8078.109（隨 Electron 45.5.0） | BSD-3-Clause 及各內含元件授權 | App 內 `Contents/Resources/LICENSES.chromium.html`（electron-builder 自動附上，含 Chromium 內建 ffmpeg〔LGPL v2.1+〕等全部子元件） |
| Node.js（隨 Electron） | 隨 Electron | MIT 等 | 同 LICENSES.chromium.html／LICENSE.electron.txt |
| koffi | 2.16.3 | MIT | `licenses/koffi/LICENSE.txt` |
| @xterm/xterm | 6.0.0 | MIT | `licenses/xterm.js/LICENSE` |
| @lydell/node-pty | 1.2.0-beta.18 | MIT | `licenses/node-pty/LICENSE` |
| electron-builder | 26.18.0 | MIT | 建置工具（devDependency），不隨 App 出貨，不附授權檔 |
| 內建字體（53 個字型檔） | 見各字體資料夾 | 多為 SIL OFL 1.1，其餘依各自授權檔 | App 內 `Contents/Resources/fonts/licenses/<字體>/`（各字體授權原文與來源，本來就隨字體附上） |
| 字卡英文字型（Instrument Serif 正／斜、Caveat、Mrs Saint Delafield、DM Mono 兩字重、Barlow Condensed 三字重） | google/fonts 固定版本（`desktop/scripts/fetch_card_fonts.py` 有 commit 與 sha256） | SIL OFL 1.1 | `Contents/Resources/fonts/licenses/英文_*/OFL.txt` |
| 日文字體（Zen Kaku Gothic New Bold、M PLUS Rounded 1c Bold、Kaisei Decol Bold、Klee One SemiBold、Dela Gothic One、DotGothic16） | google/fonts 固定版本（`desktop/scripts/fetch_card_fonts.py` 有 commit 與 sha256） | SIL OFL 1.1 | `Contents/Resources/fonts/licenses/日文_*/OFL.txt`；M PLUS Rounded 1c 官方目錄沒附授權檔，以字型檔內的版權行（Copyright 2016 The Rounded M+ Project Authors.）加 SIL OFL 1.1 標準全文補成 |
| 下載制字型（不隨 App 出貨，使用到才從官方 GitHub release 下載）：霞鶩文楷 TC Light | github.com/lxgw/LxgwWenKaiTC v1.530 | SIL OFL 1.1 | 授權檔跟字型一起下載到模型資料夾 |
| 下載制字型：霞鶩新晰黑、霞鶩新致宋 | github.com/lxgw/LxgwNeoXiHei v1.309、LxgwNeoZhiSong v1.071 | IPA Font License v1.0 | 授權檔跟字型一起下載到模型資料夾 |
| 指令台內嵌 | Noto Sans TC／IBM Plex Mono（SIL OFL 1.1）、awesome-design-md-jp（MIT） | 同上 | 見「關於」頁 |

**付款方式標誌（商標）**：「支持 Atro」入口的 PayPal、歐付寶（O'Pay）標誌是各自所有人的商標，依其品牌規範僅用於表示「可用此付款方式」，不暗示贊助或背書；檔案未改色、未變形、四周留白（深色主題放在白底膠囊上）。檔案隨 App 打包（`desktop/assets/pay/`），不從網路載入。

| 檔案 | 所有人 | 官方來源 | 下載日期 |
|---|---|---|---|
| `paypal-logo.svg` | PayPal, Inc. | <https://www.paypalobjects.com/images/shared/paypal-logo-129x32.svg>（PayPal 官方資源網域） | 2026-11-30 |
| `opay-logo.png` | 歐付寶電子支付股份有限公司（O'Pay） | <https://www.opay.tw/Content/themes/Landing/images/frame/logo_blue.png>（歐付寶官網） | 2026-11-30 |

---

## 5. Python 執行環境與套件（全包版 `Resources/bundle/python`；開發模式用 `~/venvs/editdesk`）

Python 本體：python-build-standalone（cpython 3.12，PSF License；建置腳本 BSD/MPL 混合，見 `licenses/python-build-standalone-cpython-3.12/`）。<https://github.com/astral-sh/python-build-standalone>、<https://www.python.org/>。

各套件的授權檔取自套件發行檔內附的 `*.dist-info`（`licenses/python/<套件>-<版本>/`）；`sentencepiece`、`tokenizers`、`flatbuffers`、`mlx-whisper` 的發行檔沒有附授權檔，改取上游倉庫的 LICENSE。

| 套件 | 版本 | 授權（套件 metadata） | 授權檔位置 |
|---|---|---|---|
| absl-py | 2.5.1 | Apache-2.0 | `licenses/python/absl-py-2.5.1/` |
| annotated-doc | 0.0.5 | MIT | `licenses/python/annotated-doc-0.0.5/` |
| anyio | 4.16.0 | MIT | `licenses/python/anyio-4.16.0/` |
| certifi | 2026.10.23 | MPL-2.0 | `licenses/python/certifi-2026.10.23/` |
| cffi | 2.1.1 | MIT-0 | `licenses/python/cffi-2.1.1/` |
| charset-normalizer | 3.5.2 | MIT | `licenses/python/charset-normalizer-3.5.2/` |
| click | 8.5.0 | BSD-3-Clause | `licenses/python/click-8.5.0/` |
| contourpy | 1.4.0 | BSD-3-Clause | `licenses/python/contourpy-1.4.0/` |
| cycler | 0.12.1 | Copyright (c) 2015, matplotlib project | `licenses/python/cycler-0.12.1/` |
| filelock | 4.2.9 | MIT | `licenses/python/filelock-4.2.9/` |
| flatbuffers | 25.12.19 | Apache 2.0 | `licenses/python/flatbuffers-25.12.19/` |
| fonttools | 4.68.0 | MIT | `licenses/python/fonttools-4.68.0/` |
| fsspec | 2026.9.0 | BSD-3-Clause | `licenses/python/fsspec-2026.9.0/` |
| h11 | 0.16.0 | MIT | `licenses/python/h11-0.16.0/` |
| hf-xet | 1.8.0 | Apache-2.0 | `licenses/python/hf-xet-1.8.0/` |
| httpcore2 | 2.16.0 | BSD-3-Clause | `licenses/python/httpcore2-2.16.0/` |
| httpx2 | 2.16.0 | BSD-3-Clause | `licenses/python/httpx2-2.16.0/` |
| huggingface_hub | 2.4.0 | Apache-2.0 | `licenses/python/huggingface-hub-2.4.0/` |
| idna | 3.20 | BSD-3-Clause | `licenses/python/idna-3.20/` |
| Jinja2 | 3.1.6 | BSD License | `licenses/python/jinja2-3.1.6/` |
| kiwisolver | 1.5.1 | ========================= | `licenses/python/kiwisolver-1.5.1/` |
| llvmlite | 0.50.0 | BSD-2-Clause AND Apache-2.0 WITH LLVM-exception | `licenses/python/llvmlite-0.50.0/` |
| markdown-it-py | 4.2.0 | MIT License | `licenses/python/markdown-it-py-4.2.0/` |
| MarkupSafe | 3.0.4 | BSD-3-Clause | `licenses/python/markupsafe-3.0.4/` |
| matplotlib | 3.11.2 | License agreement for matplotlib versions 1.3.0 and later | `licenses/python/matplotlib-3.11.2/` |
| mdurl | 0.1.2 | MIT License | `licenses/python/mdurl-0.1.2/` |
| mediapipe | 1.2.3 | Apache 2.0 | `licenses/python/mediapipe-1.2.3/` |
| miniaudio | 1.71 | MIT | `licenses/python/miniaudio-1.71/` |
| mlx | 0.32.4 | MIT | `licenses/python/mlx-0.32.4/` |
| mlx-audio | 0.6.4 | MIT | `licenses/python/mlx-audio-0.6.4/` |
| mlx-metal | 0.32.4 | MIT | `licenses/python/mlx-metal-0.32.4/` |
| mlx-whisper | 0.4.3 | MIT | `licenses/python/mlx-whisper-0.4.3/` |
| more-itertools | 11.2.1 | MIT | `licenses/python/more-itertools-11.2.1/` |
| numba | 0.68.1 | BSD | `licenses/python/numba-0.68.1/` |
| numpy | 2.5.4 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | `licenses/python/numpy-2.5.4/` |
| opencv-contrib-python | 5.1.0.95 | Apache 2.0 | `licenses/python/opencv-contrib-python-5.1.0.95/` |
| opencc-python-reimplemented | 0.1.7 | Apache-2.0 | `workspace/runtime/pylib/opencc_python_reimplemented-0.1.7.dist-info/LICENSE.txt`（Mac、Windows 都附，逐字稿簡轉繁用；<https://github.com/yichen0831/opencc-python>） |
| packaging | 26.3 | Apache-2.0 OR BSD-2-Clause | `licenses/python/packaging-26.3/` |
| pillow | 13.0.0 | MIT-CMU | `licenses/python/pillow-13.0.0/` |
| pycparser | 3.12 | BSD-3-Clause | `licenses/python/pycparser-3.12/` |
| Pygments | 2.21.0 | BSD-2-Clause | `licenses/python/pygments-2.21.0/` |
| pyparsing | 3.3.3 | MIT | `licenses/python/pyparsing-3.3.3/` |
| python-dateutil | 4.0.0 | BSD-3-Clause | `licenses/python/python-dateutil-4.0.0/` |
| PyYAML | 6.0.3 | MIT | `licenses/python/pyyaml-6.0.3/` |
| regex | 2026.9.29 | Apache-2.0 AND CNRI-Python | `licenses/python/regex-2026.9.29/` |
| requests | 2.34.2 | Apache-2.0 | `licenses/python/requests-2.34.2/` |
| rich | 15.0.0 | MIT | `licenses/python/rich-15.0.0/` |
| safetensors | 0.8.0 | Apache Software License | `licenses/python/safetensors-0.8.0/` |
| scipy | 1.18.1 | Copyright (c) 2001-2002 Enthought, Inc. 2003, SciPy Developers. | `licenses/python/scipy-1.18.1/` |
| sentencepiece | 0.2.3 | Apache-2.0 | `licenses/python/sentencepiece-0.2.3/` |
| shellingham | 1.5.4 | ISC License | `licenses/python/shellingham-1.5.4/` |
| sounddevice | 0.5.6 | MIT | `licenses/python/sounddevice-0.5.6/` |
| tiktoken | 0.14.0 | MIT License | `licenses/python/tiktoken-0.14.0/` |
| tokenizers | 0.23.3 | Apache Software License | `licenses/python/tokenizers-0.23.3/` |
| tqdm | 4.70.1 | MPL-2.0 AND MIT | `licenses/python/tqdm-4.70.1/` |
| transformers | 5.22.1 | Apache 2.0 License | `licenses/python/transformers-5.22.1/` |
| truststore | 0.10.5 | MIT | `licenses/python/truststore-0.10.5/` |
| typer | 0.28.0 | MIT | `licenses/python/typer-0.28.0/` |
| typing_extensions | 4.16.0 | PSF-2.0 | `licenses/python/typing-extensions-4.16.0/` |
| tzdata | 2026.6 | Apache-2.0 | `licenses/python/tzdata-2026.6/` |
| urllib3 | 2.8.0 | MIT | `licenses/python/urllib3-2.8.0/` |

補充：

- **opencv-contrib-python 的 wheel 自帶 FFmpeg（LGPL v2.1+）與其他內嵌函式庫**：Mac 版是 FFmpeg 9.0.2，跟 `Resources/bundle` 的 FFmpeg 是不同的一套，原始碼 <https://ffmpeg.org/releases/ffmpeg-9.0.2.tar.xz>，建置方式見 <https://github.com/opencv/opencv-python/tree/95> 的 `travis_config.sh`；其授權清單在 `licenses/python/opencv-contrib-python-*/LICENSE-3RD-PARTY.txt`。
- **mediapipe**（Apache-2.0）的 wheel 另含 TensorFlow Lite 等內嵌元件，各自授權見該套件的授權檔。
- **numpy／scipy／matplotlib 等**的 wheel 內含的 OpenBLAS、gfortran 執行庫（含 GCC Runtime Library Exception）、libquadmath（LGPL v2.1+）等，授權清單在各自的授權檔內；GCC 執行庫的原始碼取得見第 1 節。
- **mlx／mlx-metal**：MIT；Apple MLX。<https://github.com/ml-explore/mlx>

---

## 6. 模型檔

| 模型 | 用途 | 授權 | 授權檔／來源 |
|---|---|---|---|
| Qwen3-VL-8B-Instruct（GGUF：`Qwen3VL-8B-Instruct-Q4_K_M.gguf`、`mmproj-Qwen3VL-8B-Instruct-F16.gguf`） | 看圖（短片亮點挑選、縮圖挑選） | **Apache-2.0**（Hugging Face 卡片 `license: apache-2.0`，2026-11-26 查） | `licenses/Qwen3-VL/LICENSE`；<https://huggingface.co/Qwen/Qwen3-VL-8B-Instruct-GGUF>。**不隨 App 附帶**，由使用者在安裝精靈下載 |
| Qwen3-ASR-1.7B、Qwen3-ASR-0.6B、Qwen3-ForcedAligner-0.6B（mlx-community bf16 轉檔） | 語音辨識／對齊（選用） | Apache-2.0（卡片 `license: apache-2.0`） | `licenses/Qwen3-VL/LICENSE`（同為 Apache-2.0 全文）；<https://huggingface.co/mlx-community/Qwen3-ASR-1.7B-bf16>。不隨 App 附帶，執行時下載 |
| Whisper（mlx-community `whisper-*-mlx`） | 逐字稿 | **MIT**（OpenAI Whisper；`whisper-large-v3-mlx` 卡片標 MIT，其餘 `whisper-small/medium/base/large-v3-turbo` 卡片未標授權，**待確認**，依原模型 openai/whisper 為 MIT） | `licenses/whisper/LICENSE`；<https://github.com/openai/whisper>。不隨 App 附帶，執行時下載 |
| Whisper CTranslate2 轉檔（`Systran/faster-whisper-large-v3`、`mobiuslabsgmbh/faster-whisper-large-v3-turbo`） | 逐字稿（Windows；預設 large-v3-turbo） | MIT（`Systran/faster-whisper-large-v3` 卡片 `license: mit`，2026-12-24 查；turbo 那份的倉庫已改名為 `dropbox-dash/faster-whisper-large-v3-turbo`，舊網址會自動轉過去，卡片也是 `license: mit`，同日查） | `licenses/whisper/LICENSE`；<https://huggingface.co/Systran/faster-whisper-large-v3>、<https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo>。不隨 App 附帶，執行時下載 |
| Breeze-ASR-26（`doggy8088/Breeze-ASR-26-MLX`） | 逐字稿（Mac，選用） | Apache-2.0（卡片 `license: apache-2.0`，2026-12-24 查） | <https://huggingface.co/doggy8088/Breeze-ASR-26-MLX>。不隨 App 附帶，執行時下載 |
| Qwen3-VL-4B-Instruct（GGUF） | 看圖（較小的選項） | Apache-2.0（卡片 `license: apache-2.0`，2026-12-24 查） | `licenses/Qwen3-VL/LICENSE`；<https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct-GGUF>。不隨 App 附帶，執行時下載 |
| CUDA 加速元件（llama.cpp b12726 的 `cudart-llama-bin-win-cuda-12.4-x64.zip`，含 cudart／cublas） | Windows 的顯示卡加速（選用） | NVIDIA CUDA Toolkit EULA（附件 A 列的可再散布執行庫），專有軟體、無原始碼 | 使用者按〔下載 CUDA 加速〕才從 llama.cpp 的 GitHub Release 下載，不隨 App 附帶 |
| YuNet（`face_detection_yunet.onnx`）／SFace（`face_recognition_sface.onnx`） | 人臉偵測／特徵 | YuNet **MIT**；SFace **Apache-2.0** | `licenses/opencv_zoo-YuNet/LICENSE`、`licenses/opencv_zoo-SFace/LICENSE`；<https://github.com/opencv/opencv_zoo>。**隨 App 附帶**（`Resources/models/`） |
| MediaPipe 模型（`blaze_face_short_range.tflite`、`face_landmarker.task`、`pose_landmarker_lite.task`） | 人臉／姿勢標記 | **Apache-2.0**（Google 官方託管；各模型的 Model Card 另有使用說明） | `licenses/mediapipe/LICENSE`；<https://ai.google.dev/edge/mediapipe/solutions/guide>。第一次使用時下載，或由打包補進 `Resources/models/mediapipe/` |
| sherpa-onnx 串流語音模型（`sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01`；選用 `…x-asr-160ms…-2026-06-05`） | 提詞跟著講 | small-ctc：**Apache-2.0**（Hugging Face `csukuangfj/sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01` 卡片 `license: apache-2.0`，2026-11-28 查）；x-asr-160ms 雙語模型：**待確認**（卡片查不到；App 不附，使用者自放時自行確認） | `licenses/sherpa-onnx/LICENSE`（Apache-2.0 全文）；<https://github.com/k2-fsa/sherpa-onnx>。**small-ctc 模型隨 App 附帶**（`Resources/voice_follow/`，sha256 與下載網址見 `desktop/build/voice_follow.json`） |
| sherpa-onnx-node 2.0.3 ＋平台套件 `sherpa-onnx-darwin-arm64`／`sherpa-onnx-win-x64`（內含 `sherpa-onnx.node`、`libsherpa-onnx-c-api`、ONNX Runtime 動態庫） | 提詞跟著講：本機串流語音辨識 | sherpa-onnx：**Apache-2.0**（npm 套件 `license` 欄位）；ONNX Runtime：**MIT**（Microsoft） | `licenses/sherpa-onnx/LICENSE`、`licenses/onnxruntime/LICENSE`；<https://github.com/k2-fsa/sherpa-onnx>、<https://github.com/microsoft/onnxruntime>。**隨 App 附帶**（Mac 版只含 darwin-arm64、Windows 版只含 win-x64；`Resources/voice_follow/node_modules/`，辨識在獨立子程序跑） |

**MiniCPM-V（看圖，選配）**：Atro 不內附，也不自動下載，需使用者自己取得並設定；MiniCPM 系列的權重商用需向模型作者登記，授權條件請依模型卡片自行確認。

---

## 6a. AI 降噪（DeepFilterNet `deep-filter`，dfn2，2026-12-05）

| 元件 | 版本 | 授權 | 授權檔／來源 | 隨 App 附帶 |
|---|---|---|---|---|
| DeepFilterNet（`deep-filter` 命令列程式＋DeepFilterNet3 模型權重，模型內嵌在執行檔裡，沒有外部模型檔） | 上游 commit `7b14b895`（2026-11-06，套件 `deep_filter 0.5.7-pre`），**官方原始碼未修改** | **MIT 或 Apache-2.0（使用者擇一）**；版權人 Hendrik Schröter。README 明寫程式與模型權重皆雙授權 | `licenses/deepfilternet/LICENSE-MIT`、`licenses/deepfilternet/LICENSE-APACHE`；<https://github.com/Rikorose/DeepFilterNet> | Mac：`Resources/workspace/runtime/bin/deep-filter`（arm64，22.6 MB）；Windows：`Resources/workspace/runtime/bin/deep-filter.exe`（x64，26.7 MB，**未在 Windows 驗證**） |
| 上面那個執行檔連結的 Rust 相依（128 個 crate；2026-12-05 用 `cargo tree -e normal` 在 aarch64-apple-darwin／x86_64-pc-windows-gnu 兩目標取聯集，扣掉 DeepFilterNet 本體） | 見 `licenses/deepfilternet/THIRD-PARTY.txt`（名稱、版本、授權、網址逐條）；實際建置用的 `Cargo.lock` 附在同資料夾（2026-12-09 核對：與清單 128 個版本逐一相同，與出貨 Mac 執行檔內嵌的 crate 版本相同） | 94 個 MIT OR Apache-2.0、12 個 MIT、6 個 Unlicense OR MIT、4 個 Apache-2.0，其餘為上述組合再加 Zlib／0BSD 選項。**非 MIT／Apache 的項目：`ogg 0.8.0` BSD-3-Clause（無 MIT／Apache 可選）、`tiny-keccak 2.0.2` CC0-1.0（無可選）、`unicode-ident` 的 Unicode-DFS-2016 部分（(MIT OR Apache-2.0) AND Unicode-DFS-2016）、`zerocopy` BSD-2-Clause OR Apache-2.0 OR MIT（可選 MIT）**；沒有 GPL／LGPL／AGPL。（先前寫的 `roots` BSD-2-Clause 在這組 features 沒連結進去，已移除。） | `licenses/deepfilternet/THIRD-PARTY.txt`（完整清單）、`licenses/deepfilternet/LICENSE-TEXTS.txt`（ogg／tiny-keccak／unicode-ident／zerocopy 的授權全文，以及全部相依的版權行）；BSD 條款的版權聲明已重現於後者 | 同上（靜態連結在執行檔內） |

建置方式（可重現）：clone 上游、checkout `7b14b895`，`cargo build --release -p deep_filter --bin deep-filter --features "bin,tract,wav-utils,transforms"`，再 `strip`；Windows 版在 Mac 上用 `x86_64-pc-windows-gnu` 交叉編（`mingw-w64`）。Mac 執行檔 sha256 `c0dd7e08…a6fa`，Windows 版 `2dbb3def…8942`。細節在 `knowledge/試做_降噪單檔版_2026-12-05.md`。用法：聲音校正每軌的〔降噪〕選單，Atro 在背景呼叫 `deep-filter -D [-a 12]`，只讀寫專案裡的暫存檔，不連網。作者請使用者引用論文（Schröter 等，*DeepFilterNet: Perceptually Motivated Real-Time Speech Enhancement*，Interspeech 2023），不是授權義務。

---

## 7. 使用者自行安裝、不隨 App 散佈的外部工具

這些是 Atro 在執行時**呼叫**的外部程式，由使用者自己安裝；列在這裡是為了說明授權性質（Atro 不連結、不修改它們）。

| 工具 | 授權 | 授權檔／來源 |
|---|---|---|
| llama.cpp（`llama-server`，看圖模型伺服器；Mac 為 Homebrew 版、Windows 隨附官方 Vulkan 版與 CPU 版，NVIDIA 顯卡可選配下載官方 CUDA 版（c4win）） | MIT | `licenses/llama.cpp/LICENSE`；<https://github.com/ggml-org/llama.cpp> |
| Windows 的 ffmpeg（Gyan.FFmpeg） | GPL v3（full／essentials 建置皆含 x264、x265） | <https://www.gyan.dev/ffmpeg/builds/>（原始碼連結在該頁） |
| Mac 一般版使用的 Homebrew `ffmpeg`／`mpv` | 同第 3 節 | 同第 3 節 |
| Claude Code／Codex CLI | 各自的使用條款 | 非本 App 內附，依各自官方條款 |

---

## 8. 授權全文的取得來源（官方網址）

下列檔案於 2026-11-26 從各官方倉庫的預設分支（master／main／default）直接下載，原文未改動。下載到的是**當天最新版授權文字**；各元件的授權條文在歷史版本間幾乎沒有變動，若要對照特定版本，請到上游對應 tag。

| 目錄 | 檔案 → 來源網址 |
|---|---|
| ffmpeg | COPYING.LGPLv2.1、COPYING.LGPLv3、COPYING.GPLv2、COPYING.GPLv3、LICENSE.md → `https://raw.githubusercontent.com/FFmpeg/FFmpeg/master/<檔名>` |
| mpv | LICENSE.GPL、LICENSE.LGPL、Copyright → `https://raw.githubusercontent.com/mpv-player/mpv/master/<檔名>` |
| libplacebo | LICENSE → `https://raw.githubusercontent.com/haasn/libplacebo/master/LICENSE` |
| libass | COPYING → `https://raw.githubusercontent.com/libass/libass/master/COPYING` |
| x264 | COPYING → `https://code.videolan.org/videolan/x264/-/raw/master/COPYING` |
| x265 | COPYING → `https://raw.githubusercontent.com/videolan/x265/master/COPYING`（GitHub 上的官方鏡像；官方倉庫在 bitbucket.org/multicoreware/x265_git） |
| rubberband | COPYING → `https://raw.githubusercontent.com/breakfastquay/rubberband/default/COPYING` |
| MoltenVK | LICENSE → `https://raw.githubusercontent.com/KhronosGroup/MoltenVK/main/LICENSE` |
| Vulkan-Loader | LICENSE.txt → `https://raw.githubusercontent.com/KhronosGroup/Vulkan-Loader/main/LICENSE.txt` |
| shaderc | LICENSE → `https://raw.githubusercontent.com/google/shaderc/main/LICENSE` |
| luajit | COPYRIGHT → `https://raw.githubusercontent.com/LuaJIT/LuaJIT/v2.1/COPYRIGHT` |
| mujs | COPYING → `https://raw.githubusercontent.com/ArtifexSoftware/mujs/master/COPYING` |
| zimg | COPYING → `https://raw.githubusercontent.com/sekrit-twc/zimg/master/COPYING` |
| dav1d | COPYING → `https://code.videolan.org/videolan/dav1d/-/raw/master/COPYING` |
| opus | COPYING → `https://raw.githubusercontent.com/xiph/opus/main/COPYING` |
| lame | COPYING → `https://svn.code.sf.net/p/lame/svn/trunk/lame/COPYING` |
| mpg123 | COPYING → `https://raw.githubusercontent.com/madebr/mpg123/master/COPYING`（**待確認**：鏡像，非 mpg123.de 官方） |
| libvmaf | LICENSE → `https://raw.githubusercontent.com/Netflix/vmaf/master/LICENSE` |
| libvpx | LICENSE → `https://raw.githubusercontent.com/webmproject/libvpx/main/LICENSE` |
| SVT-AV1 | LICENSE.md → `https://gitlab.com/AOMediaCodec/SVT-AV1/-/raw/master/LICENSE.md` |
| openssl | LICENSE.txt → `https://raw.githubusercontent.com/openssl/openssl/master/LICENSE.txt` |
| libarchive | COPYING → `https://raw.githubusercontent.com/libarchive/libarchive/master/COPYING` |
| libbluray | COPYING → `https://code.videolan.org/videolan/libbluray/-/raw/master/COPYING` |
| libudfread | COPYING → `https://code.videolan.org/videolan/libudfread/-/raw/master/COPYING` |
| freetype | FTL.TXT → `https://gitlab.freedesktop.org/freetype/freetype/-/raw/master/docs/FTL.TXT` |
| harfbuzz | COPYING → `https://raw.githubusercontent.com/harfbuzz/harfbuzz/main/COPYING` |
| fribidi | COPYING → `https://raw.githubusercontent.com/fribidi/fribidi/master/COPYING` |
| fontconfig | COPYING → `https://gitlab.freedesktop.org/fontconfig/fontconfig/-/raw/main/COPYING` |
| lcms2 | LICENSE → `https://raw.githubusercontent.com/mm2/Little-CMS/master/LICENSE` |
| uchardet | COPYING → `https://gitlab.freedesktop.org/uchardet/uchardet/-/raw/master/COPYING` |
| libunibreak | LICENCE → `https://raw.githubusercontent.com/adah1972/libunibreak/master/LICENCE` |
| libsamplerate | COPYING → `https://raw.githubusercontent.com/libsndfile/libsamplerate/master/COPYING` |
| libb2 | COPYING → `https://raw.githubusercontent.com/BLAKE2/libb2/master/COPYING` |
| brotli | LICENSE → `https://raw.githubusercontent.com/google/brotli/master/LICENSE` |
| glib | LGPL-2.1-or-later.txt → `https://raw.githubusercontent.com/GNOME/glib/main/LICENSES/LGPL-2.1-or-later.txt` |
| libjpeg-turbo | LICENSE.md → `https://raw.githubusercontent.com/libjpeg-turbo/libjpeg-turbo/main/LICENSE.md` |
| libpng | LICENSE → `https://raw.githubusercontent.com/pnggroup/libpng/master/LICENSE` |
| pcre2 | LICENCE.md → `https://raw.githubusercontent.com/PCRE2Project/pcre2/master/LICENCE.md` |
| lz4 | LICENSE → `https://raw.githubusercontent.com/lz4/lz4/dev/lib/LICENSE` |
| zstd | LICENSE → `https://raw.githubusercontent.com/facebook/zstd/dev/LICENSE` |
| gettext-libintl | COPYING.LIB → `https://raw.githubusercontent.com/autotools-mirror/gettext/master/gettext-runtime/intl/COPYING.LIB` |
| llama.cpp | LICENSE → `https://raw.githubusercontent.com/ggml-org/llama.cpp/master/LICENSE` |
| Qwen3-VL | LICENSE → `https://raw.githubusercontent.com/QwenLM/Qwen3-VL/main/LICENSE` |
| mediapipe | LICENSE → `https://raw.githubusercontent.com/google-ai-edge/mediapipe/master/LICENSE` |
| opencv_zoo-YuNet／SFace | LICENSE → `https://raw.githubusercontent.com/opencv/opencv_zoo/main/models/face_detection_yunet/LICENSE`、`…/face_recognition_sface/LICENSE` |
| sherpa-onnx | LICENSE → `https://raw.githubusercontent.com/k2-fsa/sherpa-onnx/master/LICENSE` |
| onnxruntime | LICENSE（MIT，Copyright (c) Microsoft Corporation）→ `https://github.com/microsoft/onnxruntime/blob/main/LICENSE`（2026-12-09 已對照官方檔，逐字相同） |
| whisper | LICENSE → `https://raw.githubusercontent.com/openai/whisper/main/LICENSE` |
| electron | LICENSE → `https://raw.githubusercontent.com/electron/electron/main/LICENSE` |
| koffi | LICENSE.txt → `https://raw.githubusercontent.com/Koromix/koffi/master/LICENSE.txt` |
| xterm.js | LICENSE → `https://raw.githubusercontent.com/xtermjs/xterm.js/master/LICENSE` |
| windows/mon_vsync | 取自第 3W-2 節各 MSYS2 套件的 `share/licenses/`；套件沒附的取自同版原始碼（librtmp、LuaJIT、x264 用同授權的標準全文） |
| windows/ffmpeg | 取自第 3W-1 節各函式庫同版原始碼 |
| windows/portaudio | PortAudio v19.7.0 的 `LICENSE.txt`；ASIO SDK 2.3.5 的 `LICENSE.txt`（Steinberg 官方下載） |
| windows/elevate、windows/microsoft-terminal | 各自 GitHub 倉庫的 `LICENSE` |
| node-pty | LICENSE → 取自套件 `@lydell/node-pty` 發行檔（`node_modules/@lydell/node-pty/LICENSE`） |
| GNU | gpl-2.0.txt → `https://www.gnu.org/licenses/old-licenses/gpl-2.0.txt`；gpl-3.0.txt → `https://www.gnu.org/licenses/gpl-3.0.txt`（FSF 官方；LGPL 全文用上面 ffmpeg 目錄的 COPYING.LGPLv2.1／LGPLv3） |
| intel-onemkl | LICENSE.txt → 官方套件 `mkl_static-2025.3.0-py2.py3-none-win_amd64.whl` 的 `dist-info/LICENSE.txt`（2026-12-24，原文未改） |
| nvidia-cuda-runtime | License.txt → 官方套件 `nvidia_cuda_runtime_cu12-12.8.90-py3-none-win_amd64.whl` 的 `dist-info/License.txt`（2026-12-24，原文未改） |
| onednn | LICENSE、THIRD-PARTY-PROGRAMS → `https://raw.githubusercontent.com/oneapi-src/oneDNN/v3.1.1/<檔名>` |
| intel-openmp | LICENSE.txt、third-party-programs.txt → 官方套件 `intel_openmp-2025.3.0-py2.py3-none-win_amd64.whl`（2026-12-24，原文未改） |
| ctranslate2 | LICENSE → `https://raw.githubusercontent.com/OpenNMT/CTranslate2/v4.9.1/LICENSE`（官方套件沒有附） |
| python | 取自各套件發行檔的 `*.dist-info`（見第 5 節）；sentencepiece／tokenizers／flatbuffers／mlx-whisper 取自上游倉庫 LICENSE（`google/sentencepiece`、`huggingface/tokenizers`、`google/flatbuffers`、`ml-explore/mlx-examples`） |
| python-build-standalone-cpython-3.12 | PSF-LICENSE.txt 取自內附 Python 的 `lib/python3.12/LICENSE.txt`；python-build-standalone-LICENSE → `https://raw.githubusercontent.com/astral-sh/python-build-standalone/main/LICENSE` |

---

## 9. 待確認清單

1. ~~**Windows `mpv.exe`** 的建置 commit~~：**已收（2026-12-25）**。先前的 Windows 測試版附的是 shinchiro 2026-11-02 的發行檔（SHA-256 `badef744b026f374fd1ec625ef6cfc2c2fa6b8331d2fd7634ea5ef6680fa165a`，跟官方 `mpv-x86_64-20261102-git-2137d21b2e.7z` 裡的相同），建置腳本 commit `bda10a2816ce9908d419b3f4b564227330457e76`，建置紀錄 <https://github.com/shinchiro/mpv-winbuild-cmake/actions/runs/41364798085>；它靜態連結的 FFmpeg 開了 `--enable-version3`，整體是 GPL v3，libplacebo 是 commit `c4de47cd94af6ce15573debe84306e01bca33996`。現在用自建的 `mpv.exe`（第 1b 節），不再附這個檔。
2. ~~**Graphite2** 授權列法~~：**已收（2026-12-15）**：查出貨版 1.3.15 上游原始碼，`src/`、`include/` 全部檔案的 SPDX 標頭一致為 `MIT OR MPL-2.0 OR LGPL-2.1-or-later OR GPL-2.0-or-later`（`COPYING` 舊式標頭＝LGPL-2.1+／MPL／GPL-2+），`LICENSE` 寫四選一；Homebrew SBOM 的「MPL-1.1+」是 SBOM 筆誤，不採用。第 3 節表格已照上游標頭定稿。
3. **mpg123**：授權檔已與 Homebrew 1.33.7 安裝檔逐字相同（LGPL 2.1）；原始碼來源仍是官方 mpg123.de，但本機找不到 Homebrew formula，下載網址未驗。
4. **Whisper 轉檔模型**（`whisper-small/medium/base/large-v3-turbo`）：Hugging Face 卡片未標授權，依原模型 MIT。
5. **sherpa-onnx x-asr-160ms 雙語模型**的授權（App 不附，只影響使用者自放）。
5a. ~~`licenses/onnxruntime/LICENSE` 對照官方檔~~：**已收（2026-12-09）**，與 <https://github.com/microsoft/onnxruntime/blob/main/LICENSE> 逐字相同。
6. **bundle 內 `libx264`／`libx265`／`librubberband` 的原始碼版本對應**：Mac 以 Homebrew 同版本 formula 為準，Windows 見第 3W-1、3W-2 節；若將來改自行建置，需把實際使用的原始碼包放上發佈頁。
6a. ~~mon_vsync 自帶相依的版本~~：**已收（2026-12-09）**，以 0.7.0-70 的 `BUNDLED_DEPS.txt` 與 `BOTTLES.json` 核對，第 3 節表格已更新（x265 4.3、LAME 4.0 等），44 個庫兩邊版本相同。之後每次重新組裝 bundle 要再對一次。
7. ~~三年書面提供原始碼的聯絡方式~~：**已收（2026-12-09）**，第 1 節改為公開倉庫 Issue 或聯絡信箱；承諾由發佈者承接；2026-12-15 起以 Release 附原始碼包為主、書面索取為備案。
8. **專利**（H.264／HEVC／AAC 等編碼器）不在本文件範圍，見 `knowledge/評估_LGPL換版_C5.md` 與 `發佈路線評估_2026-11-17.md`。
9. ~~`d3dcompiler_43.dll`~~：**已收（2026-12-10）**：拿掉後 mpv 改用系統內建 D3DCompiler 47（Win10 10.0.19041 實測 d3d11／gpu-next 著色器編譯正常），0.7.0-71 起**不再散布**這個檔。
10. **DeepFilterNet（第 6a 節）**：① ~~完整授權清單、Cargo.lock、各相依版權行~~ **已收（2026-12-09）**：實際建置的 `Cargo.lock` 附在 `licenses/deepfilternet/`，與清單 128 個版本逐一相同；各相依的版權行補在 `LICENSE-TEXTS.txt` 末節；② 模型權重的訓練資料（官方列 DNS Challenge 等資料集）各自授權，上游倉庫沒有逐一聲明（不找律師；維持上游 MIT／Apache 的聲明照列）；③ Windows 執行檔 2026-12-10 在 Win10 實跑（`--version`＝0.5.7-pre，合成 48 kHz 音檔 `-D -a 12` 正常輸出）；未簽章 exe 仍可能被 SmartScreen／防毒攔。

**要在 Windows 機器上收的（第 1、9 點；2026-12-10 已照下面做完，結果見上面第 1、9 點）**：① `mpv.exe -v --version` 看 Configuration 行有沒有 `gpl`、連結的 FFmpeg 是不是 GPL 建置，並記下對應的 shinchiro 建置 commit／release；② `d3dcompiler_43.dll` 先拿掉，試跑預覽與輸出（含 GPU 縮放）；能跑就不附，不能跑才查來源與再散布條件。
