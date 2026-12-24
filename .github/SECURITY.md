# 資安政策 Security Policy

## 回報漏洞 Reporting a vulnerability

**請不要用公開 Issue 回報資安漏洞。** 請改用 GitHub 的私下回報：

1. 打開本倉庫的 **Security** 分頁 → **Report a vulnerability**（Private vulnerability reporting）。
2. 寫清楚：影響的版本與作業系統、重現步驟、可能的影響範圍。
3. **不要附上你的素材、個資或金鑰**；需要樣本時，請先說明，我們再討論安全的交付方式。

維護者只有一人，會盡力在 7 天內回覆；修好並發布新版後，會在 Release 說明致謝（你不想具名也可以說）。

若你無法使用 GitHub 的私下回報，可寄信到 atro.aicut@gmail.com，標題請寫「Atro Security」，同樣請勿附素材。

## 範圍 Scope

- 在範圍內：Atro 桌面 App、指令台、隨附腳本、安裝與更新流程的漏洞（例如任意檔案讀寫、遠端執行、洩漏本機路徑或憑證）。
- 不在範圍內：第三方元件本身的漏洞（請回報給該專案）、需要先取得你電腦完整控制權才能做到的事。

## AI 助手與原始素材 The AI assistant and your footage

右欄的 AI 助手是選用的。接 Claude Code 時，Atro 會在 AI 每個動作執行前檢查一次：

- 看得出會修改、刪除、搬移或覆蓋原始素材的，擋下。
- 要寫到專案資料夾以外、用指令連網，或 Atro 看不懂的指令，先問你。
- 每次開啟 Atro 會自己測一次這個檢查有沒有在運作。沒有的話，會停用「允許 AI 自動完成專案內操作」，並在 AI 面板告訴你。這時 AI 執行指令前會問你，但修改專案資料夾裡的檔案不一定會問；素材放在專案資料夾裡的話，請先不要用 AI。

**這是降低風險的措施，不是保證。**已知的限制：

- 你按了〔允許〕的動作就會執行，請先看清楚內容。
- 舊版 Claude Code 在檢查本身出錯或逾時的時候，可能會直接放行。請更新到最新版。
- Codex 用它自己的沙箱，不經過這層檢查。素材放在專案資料夾裡時，Codex 有可能改到它。

**請另外備份原始素材**，放在 AI 碰不到的地方，例如另一顆硬碟。找到繞過檢查的方法，歡迎照上面的方式私下回報。

## 支援的版本 Supported versions

只維護最新的公開版本。

---

**Please do not report security vulnerabilities in public issues.** Use GitHub's **Private vulnerability reporting**: open the **Security** tab of this repository → **Report a vulnerability**. Include affected version/OS, reproduction steps and impact. Do not attach your media, personal data or secrets. The maintainer is one person and aims to reply within 7 days. If you cannot use GitHub's private reporting, email atro.aicut@gmail.com with the subject "Atro Security". Only the latest public release is supported.

**The AI assistant and your footage.** The assistant is optional. With Claude Code, Atro checks each action before it runs. It blocks actions it can tell would change, delete, move or overwrite your original footage, and it asks you first about commands that write outside the project folder, use the network, or that it cannot read. Atro tests this check every time it opens. If the check is not running, Atro turns off automatic approval and tells you in the AI panel; the AI then asks before running commands, but may still edit files inside the project folder without asking, so do not use it on projects that keep footage in that folder.

This lowers the risk. **It is not a guarantee.** Anything you approve will run. Older versions of Claude Code may let an action through if the check fails or times out, so keep Claude Code up to date. Codex relies on its own sandbox and does not go through this check, so it may be able to change footage stored inside the project folder. **Keep a separate backup of your original footage**, for example on another drive. If you find a way around the check, please report it privately as described above.
