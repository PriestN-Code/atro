<p align="center">
  <img src="docs/images/logo_source_1024.png" width="104" alt="Atro 標誌：橘色圓底上的白色剪刀">
</p>

<h1 align="center">Atro</h1>

<p align="center">
  多機位訪談和 Podcast 的剪輯輔助軟體。把整場的影片和錄音交給它，<br>
  它會對時、轉出逐字稿、依誰在講話切好機位，你再用文字和時間軸修改。
</p>

<p align="center">
  <a href="https://github.com/PriestN-Code/atro/releases/latest/download/Atro-allinone-mac-arm64.dmg"><img height="40" alt="下載 Mac 版" src="https://img.shields.io/badge/-%E4%B8%8B%E8%BC%89%20Mac%20%E7%89%88-C24A1A?style=for-the-badge&logo=apple&logoColor=white&labelColor=C24A1A"></a>
  &nbsp;
  <a href="https://github.com/PriestN-Code/atro/releases/download/v0.7.0-83/Atro-allinone-win-x64.exe"><img height="40" alt="下載 Windows 版" src="https://img.shields.io/badge/-%E4%B8%8B%E8%BC%89%20Windows%20%E7%89%88-333333?style=for-the-badge&logo=windows&logoColor=white&labelColor=333333"></a>
</p>

<p align="center">
  <sub>Mac 0.7.0-78：macOS 15 以上、Apple 晶片　·　Windows 0.7.0-83：Windows 10 64 位元（Windows 11 還沒測過）　·　<a href="https://github.com/PriestN-Code/atro/releases">所有版本</a>　·　<a href="docs/README.en.md">English</a></sub><br>
  <sub>免費，不用登入，沒有浮水印，不限次數。素材都在你的電腦上處理。</sub><br>
  <sub>自動剪輯元件個人與非商業使用免費；商業使用（公司內部製作、接案等）請見<a href="LICENSING.md">授權說明</a>。</sub>
</p>

<p align="center">
  <img src="docs/images/shot_edit.zh.png" width="880" alt="Atro 的訪談編輯畫面：左上是多機位監視器，右邊是逐字稿，下方是多機位時間軸">
  <br>
  <sub>畫面裡是用軟體內建的測試夾具合成的素材，不是真實節目。</sub>
</p>

產出的是可以再編輯的剪輯專案，不是攤平的影片檔：可以直接輸出 MP4，也可以交給 Final Cut Pro、Premiere Pro（實驗性）、DaVinci Resolve 繼續剪。

Atro 目前是 OPEN BETA：功能可以用，但還在持續修。Windows 版是第一次公開，測得比 Mac 少。重要的工作請另外留一份原始素材，輸出後自己看過一遍。

## 安裝

1. 用上面的按鈕下載安裝檔。Mac 打開 dmg，把 Atro 拖進「應用程式」；Windows 直接執行安裝檔，照畫面按下一步。
2. 第一次打開會被系統擋一下，因為 Atro 沒有付費簽章，做一次就好。Mac 到「系統設定 → 隱私權與安全性」按「強制打開」；Windows 按「其他資訊」，再按「仍要執行」。
3. 第一次做逐字稿要下載語音辨識用的檔案，只下載一次。
   - Mac：做訪談逐字稿約 6 GB，只用短片字幕約 3 GB。
   - Windows：先問你同不同意授權條款，同意後才下載語音元件（約 53 MB；有 NVIDIA 顯示卡可以多裝加速，再加約 528 MB），接著下載語音模型，約 1.5 GB。

安裝檔已經內附 ffmpeg、mpv 和 Python，不用另外安裝。

**[完整安裝教學](docs/INSTALL.md)**：一步一步的說明、建第一個專案、常見問題、怎麼確認 SHA-256。

## 怎麼運作

![六個步驟：素材、對時、逐字稿、自動剪輯、手動調整、交付](docs/images/atro_flow.zh.png)

1. **素材**：把整場的影片和錄音放在同一個資料夾。在起始畫面選「訪談」，把那個資料夾拖進空白的專案，或按選單「專案 → 開啟素材或專案資料夾…」（⌘O，Windows 是 Ctrl+O）選它。Atro 會分辨哪些是特寫、全景、各講話者的收音、錄音機的主混音，黃色標記的項目請你確認。
2. **對時**：用聲音比對各機位和錄音機，自動算出時間差，不用拍板。
3. **逐字稿**：語音辨識在你的電腦上執行，再依各軌音量把每個字分給講話者。
4. **自動剪輯**：依誰在講話切換機位、移除贅字和重講、修剪停頓。每一步都可以單獨按，也可以一次排隊執行。
5. **手動調整**：在逐字稿上選字刪除、改字，或在時間軸上換機位、拖接點。所有操作都能復原。
6. **交付**：輸出 MP4，或匯出 Final Cut Pro（FCPXML）、Premiere Pro（XML，實驗性、未實機驗證）、OpenTimelineIO、EDL。

## 三種模式

每次開啟會先出現起始畫面，讓你選要進哪一個介面（第一次沒有預設選項），之後可以隨時切換。

![起始畫面：訪談、影片剪輯、字幕三張卡](docs/images/shot_modes.zh.png)

| 模式 | 用在哪裡 | 做的事 |
| --- | --- | --- |
| 訪談 | 多機位、有分軌錄音的長片 | 對時、逐字稿、自動切機位、移除贅字、修剪停頓、文字剪輯、字幕、匯出 |
| 影片剪輯 | 短片、直式 Reel、橫式影片 | 素材庫、時間軸、字卡、字幕、音樂與旁白、構圖與調色、輸出 |
| 字幕 | 已經剪好的影片或聲音檔 | 拖進來就轉字幕，改字和時間、翻譯、匯出 SRT，或把校對檔交給別人改再匯回來 |

<details>
<summary>訪談剪完，接著到影片剪輯加片頭、字卡、音樂（子專案）</summary>

<br>

在輸出視窗選「輸出到影片剪輯」，Atro 會把剪好的內容帶到訪談專案底下的「正片」子專案：

- 畫面照訪談的格式開（通常是 16:9）。每台攝影機各占一條軌道，目前使用的那台啟用，其他機位放成停用的備用片段，之後想換機位隨時可以換。
- 訪談的字幕會跟著帶過去，樣式和位置換算成影片剪輯的設定。
- 在影片剪輯裡加片頭、字卡、音樂，不會動到原本的訪談專案。

同一個訪談專案底下可以再開別的子專案，例如從逐字稿挑出金句，做成直式 Reel。子專案是完整的影片剪輯專案：素材、對時結果、逐字稿共用母專案的，時間軸、輸出規格、字幕和聲音調整各自獨立。

</details>

## 主要功能

**文字剪輯**　在逐字稿上拖選就能刪、加回、改字；被刪的字在時間軸上同步剪掉。

**自動切機位**　依各講話者的收音判斷誰在說話，切到對應的特寫；搶話或冷場時切全景。規則和參數可以調整，切完之後每一段仍可手動換機位。

**聲音接點**　切點只看音量，不信語音辨識的字時間，避免切在字尾；接點可以拖。

**字幕**　從逐字稿產生字幕，可以選樣式、翻譯成其他語言、匯出 SRT，或匯出給外部校對。

**輸出與交棒**　同一份剪輯可以輸出 MP4，也可以交給 Final Cut Pro、Premiere Pro、DaVinci Resolve。其中「交棒到 Premiere」是實驗性功能，**還沒有在真正的 Premiere Pro 上驗證過**，開不開得起來、軌道對不對，請先自己檢查，遇到問題歡迎回報。輸出時 Atro 會自動檢查，有問題會告訴你怎麼處理。

![輸出視窗](docs/images/shot_export.zh.png)

**右欄 AI 助手（選用）**　可以接上 Claude Code 或 Codex，用中文下指令，例如「把講話者 A 改名成王小明」、「列出逐字稿裡『然後』太多的地方」。需要自備帳號；不接也能完整使用。AI 在專案裡的改動可以一鍵復原。

接 Claude Code 時，Atro 會檢查 AI 要做的每個動作：看得出會修改、刪除或覆蓋原始素材的會擋下；要寫到專案資料夾以外、或看不懂的指令，會先問你。**這只能降低風險，不能保證素材一定不會被動到，請另外備份原始素材。**Codex 用它自己的沙箱，沒有這一層檢查。細節見 [SECURITY.md](.github/SECURITY.md)。

**介面語言**　繁體中文、English、日本語。

## 系統需求

| | Mac | Windows |
| --- | --- | --- |
| 目前版本 | 0.7.0-78 | 0.7.0-83 |
| 系統 | macOS 15 以上 | Windows 10，64 位元（在 22H2 測過）。Windows 11 還沒測過 |
| 處理器 | Apple 晶片（M1 以後），Intel Mac 不支援 | Intel 或 AMD，64 位元（x64） |
| 記憶體 | 16 GB 以上較順 | 16 GB 以上較順 |
| 硬碟 | 至少 15 GB 可用空間（含語音模型），素材和暫存另算，建議 30 GB 以上 | 同左 |
| 顯示卡 | 不需要獨立顯卡 | 有 NVIDIA 顯示卡時，逐字稿會比較快。沒有的話改用 CPU，比較慢。還沒測過：沒有 NVIDIA 顯示卡的電腦、RTX 50 系列、用顯示卡輸出影片 |

記憶體和硬碟是建議值。多機位的 4K 素材很吃記憶體和硬碟速度；Atro 會自動產生較小的預覽代理檔，剪輯時用代理檔，輸出時用原檔。

## 隱私

影片、錄音和逐字稿都在你的電腦上處理，Atro 不會上傳素材。只有在你自己接上 Claude Code 或 Codex 時，你下的文字指令和它讀到的專案內容才會送到那個服務，並受該服務的條款規範。查新版、下載模型、你同意送出的問題回報也會連網，完整清單在 [PRIVACY.md](docs/PRIVACY.md)。

## 回報問題

- 在 Atro 裡按視窗頂列的小蟲子圖示，寫下發生什麼事，按〔送出回報〕。視窗會列出哪些資料會送給開發者、哪些只留在你的電腦；送出前會把你的使用者資料夾路徑遮掉。
- 或在 [Issues](https://github.com/PriestN-Code/atro/issues) 描述：用的系統、做了什麼、看到什麼。請不要附上不想公開的影片或客戶畫面。

## 支持 Atro

Atro 由一個人在做，免費使用，不用登入，沒有浮水印，也不限次數。自動剪輯元件個人與非商業使用免費；商業使用（公司內部製作、接案等）請見[授權說明](LICENSING.md)。

如果它幫上了忙，歡迎做這些事，都是自願的：

- 到這個頁面按一顆星星，讓更多人看到它。
- 把使用上的問題或想要的功能開在 [Issues](https://github.com/PriestN-Code/atro/issues)。
- 想用金錢支持的話，台灣可以用[歐付寶](https://p.opay.tw/m32FD)，其他地區可以用 [PayPal](https://www.paypal.com/ncp/payment/PFDDVQN32ZD4Q)。不付費也能用到全部功能，付不付都不影響功能與更新。

## 授權

Atro 以 GNU GPL v3 授權釋出，全文見 [LICENSE](LICENSE)；自動剪輯演算法 `atro-alg` 是另外的獨立執行檔，授權見 [LICENSING.md](LICENSING.md)。

<details>
<summary>全包版內附的第三方元件</summary>

<br>

各自依其授權提供：

- FFmpeg、mpv：GPL。對應原始碼的取得方式寫在 [THIRD_PARTY_NOTICES.md](desktop/build/THIRD_PARTY_NOTICES.md)。
- llama.cpp：MIT。
- 語音辨識與影像辨識模型：第一次使用時才下載，授權各自不同，清單同上。
- 字型：內建五十多個字型檔，多為 SIL OFL 1.1，其餘依各自的授權檔。

完整清單、版本和授權檔位置請看 [THIRD_PARTY_NOTICES.md](desktop/build/THIRD_PARTY_NOTICES.md)。

</details>

## 給開發者

<details>
<summary>從原始碼執行</summary>

<br>

不想用安裝檔、想自己跑或看程式的人，可以從這個倉庫直接執行。**這條路比安裝檔麻煩**：工具要自己裝，而且公開原始碼不含自動混音與剪輯判斷的演算法（見 [LICENSING.md](LICENSING.md)），那一部分由獨立執行檔 `atro-alg` 負責，要另外取得。

### 需求

| | Mac |
| --- | --- |
| 系統 | macOS 15 以上，Apple 晶片 |
| Node.js | 20 以上（Electron 自帶執行環境，Node 只用來 `npm ci` 和跑 `tests/*.js`） |
| Python | 3.10～3.13（建議 3.12；**3.14 以後的 numpy 等套件常常還沒有對應版本，不要用**）。Homebrew 預設裝的是 3.14／3.15，不行：先 `brew install python@3.12`，或讓安裝精靈代裝（精靈會執行這行 brew 指令，需要已裝 Homebrew） |
| ffmpeg／ffprobe | `brew install ffmpeg` |
| mpv（預覽監視器） | `brew install mpv`（沒有的話預覽視窗打不開，其他功能還能用） |
| atro-alg | 見下面「取得 atro-alg」 |

這個倉庫的 `main` 是 Windows 0.7.0-83 的原始碼。Mac 安裝檔 0.7.0-78 的原始碼在標籤 [`v0.7.0-78`](https://github.com/PriestN-Code/atro/tree/v0.7.0-78)。

在 Windows 從原始碼執行還沒整理成步驟，也沒有完整測過，這裡先只寫 Mac 的做法。

### 步驟

```bash
git clone https://github.com/PriestN-Code/atro.git
cd atro/desktop
npm ci                      # 安裝相依套件（約 287 個）
npx electron .              # 第一次執行時才會下載 Electron（約 130 MB）
# 之後再執行同一行就是直接啟動 Atro；工作區＝desktop 的上一層
```

要確認能正常啟動，可以跑 `EDITDESK_SELFTEST=quit npx electron .`；看到 `selftest done` 就是正常。

下載量：Electron 約 130 MB；Python 環境約 1.5 GB（下載約 350 MB）；語音模型約 3～6 GB（訪談逐字稿約 6 GB）。第一次啟動會在倉庫的 `projects/` 底下建一個空白專案。

1. 第一次啟動後，選單「工具 → 環境檢查…」會列出缺什麼。Python 套件（numpy、pillow、scipy 等）和語音辨識套件可以在「工具 → 安裝精靈」一鍵裝進專用的虛擬環境（Mac：`~/Library/Application Support/Atro/venv`，**不會動到你系統的 Python**）；精靈會用你電腦上 3.10～3.13 的 Python 來建；偵測不到時，精靈會要求執行 `brew install python@3.12`。沒有 Homebrew 請先到 brew.sh 安裝，或自行裝 python.org 的 3.12。
2. 放好 `atro-alg`（下一節），再回到環境檢查看一次。
3. 在起始畫面選「訪談」，把素材資料夾拖進空白的專案，或按選單「專案 → 開啟素材或專案資料夾…」選它，確認素材對應後就會建立專案，用法同安裝檔版。第一次做逐字稿會下載語音模型（訪談逐字稿約 6 GB）。

不開視窗、純指令列也可以跑訪談流程（專案資料夾由 App 建立，或自己照 `knowledge/AI操作指南.md` 準備）：

```bash
python3 -I core/run_pipeline.py --project <專案資料夾>          # 用 --list 看各步驟狀態
```

這裡的 `python3` 要換成安裝精靈建好的那個虛擬環境的 Python（Mac：`~/Library/Application Support/Atro/venv/bin/python`），不然會缺套件。

### 取得 atro-alg

`atro-alg` 是閉源的獨立執行檔，授權見 [LICENSE-atro-alg](LICENSE-atro-alg)（個人與非商用免費，不可反編譯）。取得方式二選一：

- **從 Release 下載**：Mac 用 [0.7.0-78](https://github.com/PriestN-Code/atro/releases/tag/v0.7.0-78) 附的 `atro-alg`，Windows 用 [0.7.0-83](https://github.com/PriestN-Code/atro/releases/tag/v0.7.0-83) 附的 `atro-alg.exe`。Mac 下載後可能要解除隔離：`xattr -d com.apple.quarantine atro-alg`，再 `chmod +x atro-alg`。
- **從自己的發行版取**：已經裝了 Atro 的話，Mac 在 `Atro.app/Contents/Resources/alg/atro-alg`，Windows 在安裝資料夾的 `resources\alg\atro-alg.exe`，複製出來就行。

放在哪裡，Atro 依序找（找到第一個存在的檔案）：

1. 環境變數 `EDITDESK_ALG_BIN=/完整路徑/atro-alg`
2. `tools.json` 的 `"alg"` 欄位（頂層，和 `"profiles"` 同一層）：`"alg": "/完整路徑/atro-alg"`
3. `rust/target/release/atro-alg`（給有 Rust 原始碼的開發者，公開倉庫沒有這個資料夾）

協定版本要相符：執行 `atro-alg version` 會印出 JSON，其中 `"proto"` 要和原始碼用的一樣（目前是 1，見 `knowledge/atro-alg協定.md`）；不合時，需要 atro-alg 的自動功能不能用，沒有備援；手動剪輯和輸出不受影響。請改下載同一版的 atro-alg。

### 常見錯誤

| 看到 | 原因與做法 |
| --- | --- |
| 步驟旁寫「這一步需要 Atro 演算法元件（atro-alg），目前找不到」（機位切換、贅字、修剪停頓、混音） | 沒放 atro-alg，或路徑不對。手動剪輯與輸出不受影響。照上一節放好，開環境檢查確認，再按重新計算 |
| `ModuleNotFoundError: numpy`／`No module named 'PIL'` | 用了系統的 Python。改用安裝精靈建的虛擬環境，或自己 `python3.12 -m venv` 後 `pip install numpy pillow scipy huggingface_hub` 再在 `tools.json` 的 `profiles.mac.python` 指過去 |
| 環境檢查說 Python 版本不合 | 你只有 3.14 以後的版本。裝 3.12（`brew install python@3.12`） |
| 預覽視窗是黑的，或「找不到 mpv」 | `brew install mpv` |
| 第一次 `npx electron .` 卡在下載 Electron | 網路擋了 GitHub Releases；換網路，或設 `ELECTRON_MIRROR` |
| `npm ci` 警告 koffi、electron-winstaller 的 install script 沒有執行 | npm 11 起預設不執行相依套件的 install script（allowScripts）。koffi 自帶預編譯檔，App 照常能開，可忽略；要執行可用 `npm ci --foreground-scripts`，或在 `desktop/.npmrc` 允許那兩個套件 |
| Mac 說 atro-alg「已損毀」或「無法打開」 | 隔離屬性：`xattr -dr com.apple.quarantine /路徑/atro-alg` |
| 逐字稿一直下載、很慢 | 第一次要下載語音模型（約 3～6 GB），需要能連 Hugging Face；下載過的會被重複使用 |

</details>

- 規則：`knowledge/rules.md`；AI 助手操作指南：`knowledge/AI操作指南.md`；atro-alg 介面：`knowledge/atro-alg協定.md`
- 桌面版的跑法、自測與打包：`desktop/README.md`
- 貢獻前請先看 [`CONTRIBUTING.md`](.github/CONTRIBUTING.md)（程式碼 PR 目前暫不接受）

---

### 用歐付寶或 PayPal 支持

用手機掃 QR 碼，或直接點連結。

<table>
  <tr>
    <td align="center"><a href="https://p.opay.tw/m32FD"><img src="docs/images/support_opay_qr.png" width="180" alt="歐付寶贊助 QR 碼"></a><br><a href="https://p.opay.tw/m32FD">歐付寶（台灣）</a></td>
    <td align="center"><a href="https://www.paypal.com/ncp/payment/PFDDVQN32ZD4Q"><img src="docs/images/support_paypal_qr.png" width="180" alt="PayPal 贊助 QR 碼"></a><br><a href="https://www.paypal.com/ncp/payment/PFDDVQN32ZD4Q">PayPal（其他地區）</a></td>
  </tr>
</table>
