# 發 Release 的規則（必讀）

## 1. 一定要發「正式 Release」，不能勾 pre-release
README／DOWNLOAD 的下載鈕指向 `https://github.com/PriestN-Code/atro/releases/latest/download/<固定檔名>`。GitHub 的 `latest` **不會指到 pre-release**：勾了 pre-release，這兩顆下載鈕與 App 的更新檢查都會 404。草稿（draft）也一樣看不到。

**例外：只有 Windows 的 Release（0.7.0-83 起）。** 一樣是正式 Release、不勾 pre-release，但**不設 latest**（`--latest=false`），`latest` 要留在有 Mac 安裝檔的那一版：
- 設成 latest 的話，README 的 Mac 下載鈕會 404，Mac 版 App 也會跳出沒有 Mac 檔的「有新版」。
- Windows 的下載連結改用固定網址 `https://github.com/PriestN-Code/atro/releases/download/v<版本>/Atro-allinone-win-x64.exe`，換版時 README、DOWNLOAD、INSTALL（中英）要一起改。
- 代價：Windows 版 App 查新版看的也是 `latest`，看不到這種 Release。之後 Mac 和 Windows 一起出同一版時，再設回 latest。
- `main` 是最新那個 Windows 版的原始碼；Mac 安裝檔的原始碼在它自己的標籤，README 和 LICENSING 要寫明。

## 2. 要放進同一個 Release 的檔案
| 檔 | 說明 |
|---|---|
| `Atro-<版本>-allinone-mac-arm64.dmg` ＋固定檔名副本 `Atro-allinone-mac-arm64.dmg` | 副本由 `tools/public_export/make_checksums.py` 產生；打包後先跑 `tools/release/k2_check.sh` 必須 0 失敗 |
| `Atro-<版本>-allinone-win-x64.exe` ＋ `Atro-allinone-win-x64.exe` | 必須是公開樹打包、`k2_check_win.py` 通過。**拿不到就不要放 Windows 檔，同時從 README／DOWNLOAD 拿掉 Windows 下載鈕**，否則連結 404。語音元件的離線包（whl）絕不上傳 |
| `SHA256SUMS.txt` | `make_checksums.py` 對所有要上傳的檔計算；同一次會把 SHA-256 表寫進 docs/DOWNLOAD.md |
| `atro-alg`（Mac）、`atro-alg.exe`（Windows）、`LICENSE-atro-alg` | README「取得 atro-alg」說 Release 會附；從安裝檔的 `Resources/alg/` 取出 |
| 第三方原始碼包（Release 有哪個系統的安裝檔，就附哪個系統的） | GPL／LGPL 元件的對應原始碼；用 `source_pack.py --bottles` 對**這一版**重產，不能沿用舊版的包 |

## 3. 發之前
- 倉庫設定打開 Private vulnerability reporting（.github/SECURITY.md 與 Issue 範本都指向它）。
- `git tag` 與 Release 標題的版號要和安裝檔、`brand.json` 一致。
- 先用 `export.py --overlay --no-commit` 與 `--scan-only` 確認漏網 0，再 `push_fresh.sh --dry-run`。
