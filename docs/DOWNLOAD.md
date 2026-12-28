# 下載 Atro

免費，素材不離開你的電腦。目前是 OPEN BETA（公開測試）：功能可以用，但還在持續修，遇到問題歡迎回報。

自動剪輯元件個人與非商業使用免費；商業使用（公司內部製作、接案等）請見[授權說明](../LICENSING.md)。

| 系統 | 版本 | 下載 | 狀態 |
|---|---|---|---|
| macOS（Apple 晶片） | 0.7.0-78 | [`Atro-allinone-mac-arm64.dmg`](https://github.com/PriestN-Code/atro/releases/latest/download/Atro-allinone-mac-arm64.dmg) | **OPEN BETA** |
| Windows 10（64 位元） | 0.7.0-83 | [`Atro-allinone-win-x64.exe`](https://github.com/PriestN-Code/atro/releases/download/v0.7.0-83/Atro-allinone-win-x64.exe) | **OPEN BETA**，第一次公開 |

兩個系統的版號不同，照你的系統下載就好。所有版本在 [Releases](https://github.com/PriestN-Code/atro/releases)。

## 先確認你的電腦能用

**Mac**

- macOS 15 以上。舊版 macOS 打不開，也不會出現任何提示，請先到「蘋果選單 › 關於這台 Mac」確認。
- Apple 晶片（M1 以後）。Intel 的 Mac 不能用。
- 磁碟空間：至少 15 GB 可用空間（含語音模型），素材和暫存檔另算，建議留 30 GB 以上。第一次做逐字稿會下載語音模型，約 6 GB；要用影像辨識的話，選配的模型再加約 6 GB。
- 記憶體 16 GB 以上比較順。
- 第一次需要網路（下載模型）。之後剪輯、輸出都可以離線。

**Windows**

- Windows 10，64 位元。我們在 Windows 10 22H2 上測過，**Windows 11 還沒測過**。
- 安裝檔約 568 MB。
- 磁碟空間、記憶體和 Mac 一樣：至少 15 GB 可用空間，建議 30 GB 以上；記憶體 16 GB 以上比較順。
- 第一次做逐字稿需要網路。Atro 會先請你同意語音元件的授權條款，再下載元件（約 53 MB）和語音模型（約 1.5 GB）。
- 有 NVIDIA 顯示卡時，可以一起下載加速元件（再加約 528 MB）。沒有也能用 CPU 做，只是比較慢；**加速元件的下載、沒有 NVIDIA 顯示卡的電腦、RTX 50 系列、用顯示卡輸出影片還沒測過**。
- 說明見 [安裝教學](INSTALL.md#4-安裝windows)。

## 安裝（macOS）

1. 下載 `.dmg`，雙擊打開。
2. 把 Atro 拖進「應用程式」。如果要你輸入密碼，改拖到「桌面」或「文件」也一樣能用。
3. 第一次打開會被系統擋下來（下一節）。

## 第一次打開被擋：怎麼辦（macOS）

Atro 還沒有 Apple 的開發者簽章（簽章要付年費給 Apple，我們暫時沒有買）。所以 macOS 第一次會說它「無法驗證」。這不代表檔案有問題，你可以先用下一節的 SHA-256 確認檔案沒被改過。

**步驟**（macOS 15 以上）：

1. 在「應用程式」裡雙擊 Atro。跳出「未打開「Atro」」時，按「完成」，不要按「丟到垃圾桶」。
2. 打開「系統設定 › 隱私權與安全性」，往下捲到「安全性」。
3. 找到「已阻擋「Atro」以保護你的 Mac。」那一行，按「強制打開」。
4. 輸入你的密碼或用指紋確認，再按一次「打開」。
5. 之後直接打開就好，不會再問。

（舊版 macOS 的用字可能是「無法打開」「仍要打開」，位置一樣。有圖的版本見 [安裝教學](INSTALL.md#第一次打開被擋mac)。）

**沒看到「強制打開」？** 這個按鈕只在你剛被擋住之後的一小段時間內出現。回到步驟 1 再雙擊一次 Atro，馬上去看系統設定。

**還是不行？**（進階）打開「終端機」，貼上這一行，按 Enter：

```
xattr -dr com.apple.quarantine /Applications/Atro.app
```

路徑要換成你放 Atro 的位置。這一行只是拿掉系統貼在下載檔上的「來自網路」標記，不會改動 Atro 本身。

## 安裝（Windows）

1. 下載 `Atro-allinone-win-x64.exe`，雙擊執行。
2. Atro 沒有數位簽章，可能出現藍色的「Windows 已保護您的電腦」。按「其他資訊」，再按「仍要執行」。
3. 照安裝程式的畫面做完，從「開始」功能表打開 Atro。

有圖的步驟，以及出現「智慧型應用程式控制」時怎麼辦，見 [安裝教學第 4 節](INSTALL.md#4-安裝windows)。

## 確認檔案沒被改過（SHA-256）

每個檔案都附一組 SHA-256。下載完算一次，和下面的值一樣，就代表你拿到的和我們發佈的是同一個檔案。

**Mac 0.7.0-78**

| 檔案 | SHA-256 |
|---|---|
| `Atro-0.7.0-78-allinone-mac-arm64.dmg` | `0fe2801e922ed1855ead9ca5a2988556f99d4eeff3f2680f0cda92b5d98d57b5` |
| `Atro-allinone-mac-arm64.dmg` | `0fe2801e922ed1855ead9ca5a2988556f99d4eeff3f2680f0cda92b5d98d57b5` |
| `atro-alg` | `39e1a6f2c704f9d4d32e97390d29af01a37b6df6086000ee80be3a333a4fb936` |
| `LICENSE-atro-alg` | `0fd09f7d17a8d59236e75f3de18836a1fa9e605c956d4c643c03a59e3c76158d` |
| `atro-0.7.0-78-third-party-source.tar.gz` | `d06b90d58025a092af47cce630b26fab0618f352daaf3fa8894a3952333e06d6` |

**Windows 0.7.0-83**

<!-- SHA256:BEGIN -->
| 檔案 | SHA-256 |
|---|---|
| `Atro-0.7.0-83-allinone-win-x64.exe` | `a37cb877c9ec826b39edfcac11163529e891b1c05b935a22d777250bffe565e7` |
| `Atro-allinone-win-x64.exe` | `a37cb877c9ec826b39edfcac11163529e891b1c05b935a22d777250bffe565e7` |
| `atro-alg.exe` | `c52f87ae369324bd9b2f966ae12d1235a8103c43281839915a68b58a09c1d5d7` |
| `LICENSE-atro-alg` | `0fd09f7d17a8d59236e75f3de18836a1fa9e605c956d4c643c03a59e3c76158d` |
| `atro-0.7.0-83-third-party-source-win-1-main.tar` | `887b1e5469503159f5e4528ab49fe7022309deedf11e17109e156f647c990893` |
| `atro-0.7.0-83-third-party-source-win-2-ffmpeg-libs.tar` | `da6779a116a2f9a8225d4b5d21e483800866d792352ebe1e053ca81d374bcfe8` |
| `atro-0.7.0-83-third-party-source-win-3-msys2.tar` | `65d6177bf0685d932ba3b38f9110933982b25732f27360812795d3363803f4ce` |
<!-- SHA256:END -->

**macOS**（終端機）：

```
shasum -a 256 ~/Downloads/Atro-allinone-mac-arm64.dmg
```

**Windows**（PowerShell）：

```
Get-FileHash $HOME\Downloads\Atro-allinone-win-x64.exe -Algorithm SHA256
```

印出的那一長串十六進位字元，要和上表一樣（大小寫不同沒關係）。差一個字都不要打開，請重新下載；重下還是不一樣，請到 Issues 告訴我們。

Mac 也可以一次檢查：把下載的檔案和同一個 Release 的 `SHA256SUMS.txt` 放在同一個資料夾，在終端機執行 `shasum -a 256 --ignore-missing -c SHA256SUMS.txt`。你下載的檔案顯示 OK 就對了，沒下載的檔案會跳過。

## 常見問題

- **下載完打不開，什麼都沒發生。** Mac 先確認系統版本是 macOS 15 以上、晶片是 Apple 晶片；Windows 先確認是 64 位元的 Windows 10。
- **要先裝 Homebrew、Python 或 ffmpeg 嗎？** 不用，App 裡都有。
- **一定要接 Claude 或 Codex 嗎？** 不用。不接 AI，語音辨識這類本機模型照樣能用；從開專案到輸出 XML 都走得完。要不要接，隨時可以在 App 右欄決定。
- **從舊版（叫「剪輯指令台」）升級。** 第一次打開時 Atro 會自己把資料搬過來，設定和專案清單都會跟著，不用手動做。

授權與隱私說明見 [`LICENSING.md`](../LICENSING.md)、[`PRIVACY.md`](PRIVACY.md)。
