# Atro 隱私說明

> 版本：2026-12-25。依程式實際行為逐項列出（2026-12-05 掃過 `desktop/`、`core/`、設定檔裡所有連網位置，12/09 補上「AI 幫我修」與 AI 設定登記）。程式改了會同步改這份，改版寫在 Release 說明。
> English summary below.

## 1. 先講結論

- **你的影片、錄音、逐字稿、臉部偵測結果、專案檔，全部只在你的電腦上處理，Atro 不會上傳，作者也拿不到。**
- Atro **沒有**使用統計、行為追蹤、廣告；Electron 的當機回報只在本機留存，**不上傳**。
- 作者**只會**在你按下送出問題回報、你同意傳回診斷資料或自動回報、或你贊助時，才拿到資料（第 3 節）。這些回報送到作者的 **Google 表單**（存在作者的 Google 帳號），**沒有同意就不送**。
- 其餘連網都是「你的電腦直接連到第三方服務」（例如查新版、下載模型），作者看不到，但對方的伺服器看得到你的 IP 位址與一般的連線資訊（第 2 節）。
- 片中人物的肖像與談話，對外發布前請自行取得同意。

## 2. 會連網的項目（全部列出）

| # | 項目 | 什麼時候 | 連到哪裡 | 送出什麼 | 作者拿到嗎 | 怎麼關 |
|---|---|---|---|---|---|---|
| 1 | **查新版** | 啟動後，一天最多一次；選單「檢查更新」是手動 | GitHub（`api.github.com`，讀這個專案最新 Release 的資料） | 一般 HTTP 請求（User-Agent 為 `Atro-update-check`），不帶你的資料、不帶版本號 | 否（GitHub 看得到你的 IP） | 設定裡關「自動查新版」 |
| 2 | **下載模型與工具** | 你使用需要它的功能時（語音辨識、臉部偵測、本機視覺模型、語音跟隨、卡片字型…） | Hugging Face（`huggingface.co`）、魔搭（`modelscope.cn`，備援）、Google 模型儲存庫（`storage.googleapis.com`，MediaPipe 模型）、GitHub（`github.com`、`raw.githubusercontent.com`：sherpa-onnx、llama.cpp 執行檔、字型）；Windows 版的語音辨識元件另從 Python 官方套件庫 PyPI（`files.pythonhosted.org`）下載 | 只有下載請求（網址、IP） | 否 | 不用那些功能就不會下載；已下載的在本機 |
| 3 | **下載制字型** | 你選用霞鶩新晰黑、新致宋、文楷時 | GitHub（作者 `lxgw` 的 Release） | 只有下載請求 | 否 | 不選用就不下載 |
| 4 | **問題回報（小蟲子）** | **你寫好、按〔送出〕才會送**；截圖不上傳 | 作者的 **Google 表單**（`docs.google.com`，存進作者的 Google 帳號） | 你寫的描述與步驟；版本、作業系統、目前頁面；自我檢測結果；最近的錯誤與 `app.log` 尾段（最多 3 萬字）；回報編號。已自動遮蔽使用者資料夾路徑、使用者名稱、專案資料夾名稱與影音／字幕／專案檔的檔名；**你自己寫在描述與步驟裡的文字不會被改，請避免寫入個資** | **是** | 不按送出就不會送 |
| 4a | 在 GitHub 回報 | 你按完成頁的〔在 GitHub 回報〕 | 在你的瀏覽器開公開倉庫的「新增 Issue」頁，只預填描述、步驟、版本與系統（同一組遮罩） | 你在 GitHub 網頁上看過、改過、按送出才會公開；診斷資料夾不會自動上傳 | 是（**公開可見**） | 不按就不會開 |
| 5 | **AI 幫我修：傳回診斷資料** | 元件或本機 AI 出錯、你按〔請 AI 看看〕時，先跳出一張「診斷資料」卡，**全文給你看**，問「可以傳回給開發者嗎？」——**你按〔可以〕才送**，按〔不要〕就只在你電腦上交給你自己的 AI 帳號看 | 同 #4 的 Google 表單（回報編號以 `FIX-` 開頭） | 卡片上那份文字（看到什麼送什麼）：Atro 版本、系統版本、晶片、記憶體、剩餘空間、出錯的元件與步驟、錯誤訊息與該元件記錄最後幾十行、元件版本表、設定覆寫了哪些鍵（路徑遮成 `<App>`、`~`）；那次修完後再補送 AI 的一兩句結論與「修好了沒」（同樣先顯示在卡片上）。**不送**：素材檔名與路徑、專案名稱、逐字稿／字幕／字卡內容、對話紀錄、使用者名稱、電腦名稱、信箱、截圖 | 是（你按〔可以〕後） | 按〔不要〕；或在設定關掉「AI 錯誤自動回報」 |
| 5a | **AI 錯誤自動回報** | **預設不送**。第一次啟動問你一次，你同意（`on`）才送；設定可隨時改回關。開著時「AI 幫我修」的卡片〔可以〕會預先選好，但一樣先給你看 | 同 #4 的 Google 表單（回報編號以 `AI-` 開頭） | 錯誤文字、處理方式、步驟摘要（已遮蔽使用者資料夾、素材檔名、專案名；**不含逐字稿**） | 是（你同意後） | 設定裡關閉；沒同意不送、也不留底 |
| 5b | 連線測試 | 第一次打開右欄 AI 前、離線時每 30 秒；「AI 幫我修」查下載站連不連得到時 | `claude.ai` 或 `chatgpt.com`（看你用哪個 AI）；元件下載網站 | 只有一個 `HEAD` 請求（看連不連得到），**不帶任何資料** | 否 | 不開右欄 AI 就不會 |
| 6 | **贊助（抖內）** | 你按「支持 Atro」按鈕 | 在你的瀏覽器開 PayPal 或歐付寶的付款頁（只開 `brand.json` 白名單網址） | Atro 不經手付款資料；付款資料由付款平台處理，依其隱私政策 | 由付款平台給作者：付款人名稱、email、金額 | 不按就不會開 |
| 7 | **用 AI 助手** | 你開啟右欄 AI 對話時 | Atro 啟動**你自己安裝、登入的** Claude Code／Codex 命令列程式；內容直接送到那個服務，依你和它的條款 | 你對 AI 說的話，以及你同意 AI 讀的專案內檔案 | **否**（作者不是中間人） | 不開 AI 對話就不會 |
| 8 | **AI 找素材** | 你請 AI 找免費素材時 | 白名單網站：Unsplash、Pexels、Pixabay、Wikimedia Commons、Openverse、Freesound、NASA；其他網域要你針對該專案允許一次 | 下載請求 | 否 | 不請 AI 找素材就不會；抓下來的檔案與出處記在專案 `網路素材/` |
| 9 | **安裝輔助** | 你在「環境設定」按安裝時 | 官方安裝腳本與套件來源：`claude.ai`、`chatgpt.com`（Codex）、Homebrew（`raw.githubusercontent.com`）、`pip` 的套件來源 | 下載請求；執行的指令會先列給你看 | 否 | 不按就不會 |
| 10 | 開啟外部連結 | 你點程式內的連結 | 用你的**預設瀏覽器**開（只允許 `https://`） | — | 否 | — |

> 另有 `Artlist` 音樂搜尋（連 `mcp.artlist.io`）：**目前未開放，預設不連**。開放時會更新本頁。

### 只在你電腦內部的連線（不離開電腦）

指令台伺服器、AI 助手的狀態回報、本機視覺模型（llama.cpp）都用 `127.0.0.1`（本機迴路），不會經過網路。

## 3. 作者實際會拿到什麼、保存多久

| 來源 | 內容 | 保存 | 要求刪除 |
|---|---|---|---|
| 問題回報、診斷資料、AI 自動回報（Google 表單） | 第 2 節 #4、#5、#5a 的內容 | **最長 2 年**，問題修好或不再需要就提早刪；只用來找錯與修錯，只有作者看 | 寄信到 atro.aicut@gmail.com（也可在公開倉庫開 Issue 只寫回報編號、不要貼內容），附回報編號（你電腦裡 `<工作區>/bug_reports/` 有每一筆的留底與編號；診斷資料編號 `FIX-` 開頭、自動回報 `AI-` 開頭）；收到後 30 天內刪除並回信 |
| 贊助 | 付款平台提供的付款人名稱、email、金額 | 依稅法需要保存的期間；其餘不再需要就刪 | 同上（法定必須保存的資料除外） |
| GitHub Issue（你自己貼的） | 你貼的內容 | **公開可見**，請勿貼素材路徑、逐字稿或個人資料 | 你自己可刪；作者也可刪 |

作者不出售、不分享上述資料給第三方；不設廣告、不做行為追蹤。表單資料存放在 Google 的伺服器（可能在台灣以外），Google 依其條款代為保存。

## 4. 留在你電腦上的資料

- **專案資料夾**：素材連結、設定、剪輯決定、逐字稿、波形與影像快取、輸出檔。
- **App 資料夾**（你的使用者資料夾底下的 Atro 資料夾）：設定、記錄檔（`app.log`）、模型、下載的字型、當機 dump（Crashpad，**不上傳**）、問題回報與診斷資料的本機留底（`bug_reports/`）。
- **你自己的 AI 工具設定**：安裝精靈與環境檢查有一個開關「讓 Claude Code／Codex 也能操作 Atro」（預設開，畫面上寫明）。開著時 Atro 會在 `~/.claude.json` 與 Codex 的 `config.toml` 登記一個本機工具（`atro`），改之前先備份；關掉開關會移除。這只是本機設定，不連網。
- **個人剪輯習慣**：只寫在你電腦上的個人習慣檔，不上傳。
- 刪除專案資料夾與 App 資料夾即可清除；Atro 沒有雲端帳號、沒有伺服器端的你的資料。

## 5. 小孩與敏感資料

若素材含他人肖像、聲音、健康或位置資訊，處理與發布的責任在你。用 Claude Code 操作專案時，Atro 會擋下看得出要改動原始素材的動作，但這只能降低風險，不是保證（見 [SECURITY.md](../.github/SECURITY.md)），請另外備份素材。

## 6. 變更與聯絡

隱私說明改版會寫在 Release 說明。問題與刪除要求：公開倉庫 <https://github.com/PriestN-Code/atro>（開 Issue，請不要貼個人資料）；私下聯絡信箱：atro.aicut@gmail.com。

---

## English summary

- Your videos, audio, transcripts, face-detection results and project files are processed only on your computer. Atro does not upload them and the author never receives them. No analytics, tracking or ads; crash dumps stay local.
- The author receives data only when you choose to send it: a bug report you write and submit, a diagnostic report you approve on the "Ask AI to fix" card (you see the full text first; nothing is sent unless you press "Yes"), or automatic AI-error reports if you opted in. These go to the author's Google Form (stored in the author's Google account) with user-folder paths, user names, project names and media file names masked; transcripts are never included.
- Reports are kept for up to 2 years and used only to fix bugs. To have a report deleted, email atro.aicut@gmail.com (or open an Issue with only the report ID, no content) with its report ID (a local copy with the ID is kept in `bug_reports/` on your computer); we delete it within 30 days.
- Other network use goes directly from your computer to third parties (GitHub for update checks, Hugging Face/GitHub/Google for model and font downloads, PyPI for the Windows speech components after you agree, payment pages you open, the AI service you sign in to yourself). The author does not see this traffic.

---

### 附：這份清單怎麼來的（重跑方式）

以下 grep 在私有倉庫根目錄跑（排除 `package-lock.json`、測試與 `locales/`）：

```bash
git ls-files | grep -vE '^(_build|knowledge|projects|tests|rust)/|node_modules|test|\.(png|jpg|ttf|otf|woff2?|wav|mp4|npy|csv)$' | grep -E '\.(js|py|html|sh|ps1|yml|mjs|json)$' > files.txt
xargs grep -noE 'https?://[A-Za-z0-9._~:/?#@!$&()*+,;=%-]+' < files.txt          # 所有寫死的網址
xargs grep -nE 'https?\.(get|request)|[^a-zA-Z.]fetch\(|net\.(request|fetch)|urllib\.request|hf_hub_download|snapshot_download|pip3? install|brew install|curl |openExternal|XMLHttpRequest' < files.txt
```

沒有出現過的字眼（0 筆）：`gtag`、`mixpanel`、`sentry`、`autoUpdater`；`crashReporter` 僅一處且 `uploadToServer: false`。

**程式裡寫死的網域**（2026-12-05，2026-12-25 補 PyPI 與歐付寶）：`api.github.com`、`github.com`、`raw.githubusercontent.com`、`huggingface.co`、`www.modelscope.cn`、`storage.googleapis.com`、`files.pythonhosted.org`（只有 Windows 版的語音辨識元件）、`docs.google.com`（回報表單；表單網址是公開的，若遭濫用會更換）、`claude.ai`、`chatgpt.com`、`www.paypal.com`、`p.opay.tw`、`mcp.artlist.io`（未開放）、`www.gyan.dev`（只在打包 Windows 版時用）。
