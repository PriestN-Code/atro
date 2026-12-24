# Atro 授權說明（LICENSING）

> 版本：2026-12-24。這是白話整理，各部分以授權原文（`LICENSE`、`LICENSE-atro-alg`、第三方授權全文）為準。
> English summary at the end. If the Chinese and English differ, the English text controls.

## 1. 一句話

**Atro 的介面與大部分功能以 GPLv3 開源；自動剪輯演算法 `atro-alg` 是另一支獨立程式，不開源，個人與非商業使用免費。**

「個人非商用免費、商用要買授權」**只適用於 `atro-alg`**，不適用於整個 Atro。

## 2. 哪個部分用哪份授權

| 部分 | 在哪裡 | 授權 | 授權文字在 |
|---|---|---|---|
| Atro 介面與大部分功能（桌面程式 `desktop/`、開源的 Python 腳本 `core/`、文件、範本） | 本倉庫 | **GPLv3**（含下方第 3 節的附加許可） | [`LICENSE`](LICENSE) |
| 外掛 SDK | `plugin_sdk/` | MIT | `plugin_sdk/LICENSE` |
| `atro-alg`（自動剪輯演算法，獨立執行檔） | 執行檔**不在本倉庫**；隨安裝檔附上 | 專屬條款：著作權保留；個人與非商業使用免費；商業使用請來信洽詢；可原樣隨 Atro 一起散布，不得單獨散布、修改後散布、反編譯 | [`LICENSE-atro-alg`](LICENSE-atro-alg)（本倉庫根目錄，也隨 `atro-alg` 附上） |
| 第三方元件（ffmpeg、mpv、x264、x265、Electron、Python 套件、模型、字型等） | 隨安裝檔或使用時下載 | 各自的授權，**不被上面任何一份取代** | [`THIRD_PARTY_NOTICES.md`](desktop/build/THIRD_PARTY_NOTICES.md) |

- 你可以不安裝 `atro-alg`：沒有它，Atro 照樣能開啟、手動剪輯、輸出（需要演算法的自動功能會提示「需要 Atro 演算法元件」）。
- `atro-alg` 與介面之間只用「啟動執行檔＋參數＋專案資料夾裡的檔案＋結束碼」溝通，協定寫在 [`knowledge/atro-alg協定.md`](knowledge/atro-alg協定.md)。
- 用 Atro 剪出來的影片、字幕、專案檔屬於使用者。內建字型做出的影片可以商用；字型檔本身不能單獨拿去賣。
- 部分字型（霞鶩新晰黑、新致宋、文楷 TC Light）**不在本倉庫也不在安裝檔裡**，使用時才從作者的 GitHub 下載，授權隨字型一起下載。
- H.264／HEVC／AAC 等編解碼技術可能涉及第三方專利。Atro **不提供、也不保證**任何專利授權；商業用途請自行評估。

## 3. GPLv3 第 7 條附加許可（Additional permission under GNU GPL version 3 section 7）

Atro 介面程式碼的著作權人（神父（PriestN））在 GPLv3 之外另外授予下列許可：

> As an additional permission under section 7 of the GNU General Public License version 3, the copyright holders of this program grant you permission to run this program together with the separate executable program `atro-alg`, to let the two communicate by command-line arguments, files and exit codes as described in `knowledge/atro-alg協定.md`, and to convey them together in the same installer, package or storage medium. `atro-alg` is a separate and independent work. Doing any of this does not make `atro-alg` a work based on this program, and does not require `atro-alg` to be licensed under the GNU General Public License.
> This permission applies only to the copyright holders' own code. It does not modify the license of any third-party component, and it does not allow you to remove or change the copyright notices of this program. If you modify this program, you may remove this additional permission from your version, as GPLv3 section 7 allows.

白話：

- 允許把這支程式與 `atro-alg` 放在同一個安裝檔裡一起散布，也允許它們用指令列與檔案互動；這不會讓 `atro-alg` 變成 GPL 程式。
- 這只管 Atro 作者自己的程式碼；mpv、ffmpeg 等第三方程式照它們原本的授權，不受這段影響。
- 你修改了本程式，可以依 GPLv3 第 7 條拿掉這段附加許可。

> 注意：這段許可只對「著作權人自己的程式碼」有效。所以**公開初期不收外部程式碼貢獻**（只收問題回報、翻譯與外掛，見 [`CONTRIBUTING.md`](.github/CONTRIBUTING.md)）；將來要收程式碼時，會先公告貢獻者要同意的條款，讓貢獻的程式碼也適用這段許可。

## 4. 取得原始碼

安裝檔內附的 GPL／LGPL 元件，**對應原始碼**放在同一個發佈頁（Release）。目前公開的只有 Mac 版。Windows 版的原始碼包跟 Windows 安裝檔一起提供。

| 原始碼包 | 對應安裝檔裡的 |
|---|---|
| `atro-<版本>-third-party-source`（Mac） | FFmpeg、mpv 和它們連結的函式庫；Atro 修改過的 mpv、libplacebo（含修改內容）；Python 套件 opencv 自帶的 FFmpeg；Python 套件 scipy 自帶的 GCC 執行庫；Electron 自帶的 FFmpeg |

Windows 版另外內含 Intel 和 NVIDIA 的專有元件，不屬於 GPLv3 授權範圍，也沒有原始碼，條款見 `THIRD_PARTY_NOTICES.md` 的「Windows 版內含的專有元件」。

包裡的 `SOURCE_PACK_README.md` 列出元件、版本、授權和檔名，`SHA256SUMS` 可以核對檔案。找不到完全相同版本的元件，會在包裡寫明，不拿別的版本代替。建置參數寫在 `THIRD_PARTY_NOTICES.md` 第 1 節。上游網址失效或要本版實際使用的那份，可在公開倉庫開 Issue 或寫信索取（自該版發佈起三年內有效），收到後 30 天內提供。

## 5. 聯絡

授權、商業用途、原始碼取得、通報問題：公開倉庫 <https://github.com/PriestN-Code/atro>（開 Issue）。隱私相關見 [`PRIVACY.md`](docs/PRIVACY.md)。

---

## English summary

- **Atro's interface and most features are open source under GPLv3** (see `LICENSE`, plus the additional permission in section 3 above). **The automatic-editing algorithm `atro-alg` is a separate, independent program that is not open source; it is free for personal and noncommercial use.** Commercial use of `atro-alg` requires a separate license (open an Issue at https://github.com/PriestN-Code/atro). These terms apply to `atro-alg` only, not to Atro as a whole; see `LICENSE-atro-alg`. Unmodified copies of `atro-alg` may be redistributed together with Atro.
- Atro works without `atro-alg` (open, edit manually, export). The two programs communicate only through command-line arguments, files in the project folder, and exit codes (`knowledge/atro-alg協定.md`).
- Third-party components (ffmpeg, mpv, x264, x265, Electron, Python packages, models, fonts) are under their own licenses; see `THIRD_PARTY_NOTICES.md`. Corresponding source code for the GPL/LGPL components in the installer is attached to the same release. Only the Mac version is public for now; the Windows source pack is provided together with the Windows installer. The Windows version also contains proprietary Intel and NVIDIA components, which are not covered by GPLv3 and have no source code; see "Proprietary components in the Windows version" in `THIRD_PARTY_NOTICES.md`. The Mac pack also covers the FFmpeg copies bundled inside Electron and the Python package opencv, and the GCC runtime libraries bundled inside scipy. Any component whose exact source could not be found is listed in the pack.
- Some fonts (LXGW Neo XiHei, Neo ZhiSong, WenKai TC Light) are downloaded on demand from their authors and are not distributed here.
- No patent license is provided or implied for H.264/HEVC/AAC or other codecs.
- Corresponding source for GPL/LGPL components can also be requested through the public repository or by email for three years from each release.
- The additional permission in section 3 covers the copyright holder's own code. Code contributions are not accepted for now (bug reports, translations and plugins are welcome; see [`CONTRIBUTING.md`](.github/CONTRIBUTING.md)).
