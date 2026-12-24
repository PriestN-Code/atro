# Atro 桌面版（Electron）

這個資料夾是 Atro 的桌面外殼：`main.js` 是主程序，各頁面與 `reel/` 是介面，`electron-builder*.yml` 與 `build/` 是打包設定與第三方授權文件。背景流程（對時、逐字稿、輸出）是上一層 `core/` 的 Python 腳本。

## 從原始碼執行

```bash
cd desktop
npm ci
npx electron .        # 第一次執行才會下載 Electron；工作區＝desktop 的上一層
```

完整步驟、系統需求與疑難排解見根目錄 `README.md` 的「從原始碼執行」。外部工具（ffmpeg、Python、語音模型）缺什麼，由 App 的「工具 → 環境檢查」列出。

## 環境變數（測試用）

- `EDITDESK_HOME`：設定與紀錄資料夾
- `EDITDESK_ZONE`：工作區（預設＝`desktop` 的上一層）
- `EDITDESK_PROJECT`：啟動時開啟的專案資料夾
- `EDITDESK_PORT`：內部服務埠
- `EDITDESK_SELFTEST=1|quit`：自測，結果寫到 `$EDITDESK_HOME/logs/selftest.json`，`quit` 跑完自動結束
- `EDITDESK_UITEST=1`、`EDITDESK_FLOWTEST=1`：介面與流程自測

## 測試

```bash
node tests/test_xxx.js                          # 在倉庫根目錄
python -I tests/test_xxx.py
```

打包前跑 `node desktop/check_template.js`。貢獻方式見 `.github/CONTRIBUTING.md`。
