# 指令台 ⇄ 終端機／打包 App 通道（預留）

三種接法，頁面自動選：
1. **原生橋**：App 外殼（Electron／Tauri／pywebview…）注入 `window.WULING_BRIDGE.call(cmd, args) → Promise<json>`。
2. **本機服務**：頁面由 App 或 127.0.0.1 載入時，直接打 `http://127.0.0.1:8791`（`core/pick_server.py`，埠在 `bridge_config.json`）。
3. **網頁版（claude.ai Artifact）**：瀏覽器擋 fetch。選檔＝`window.open` 彈出 `/popup` 再 `postMessage` 交回；開始剪輯＝寫資料庫 `run/current`＋在對話說「開始剪輯」。

## 指令（cmd）
| cmd | 輸入 | 輸出 |
|---|---|---|
| ping | — | {ok, version, runner} |
| pick | {kind: folder 或 file, title, start} | {path}（取消＝空字串） |
| run | {requested_at, edited_modules, project?, settings?} | {ok, job, runner}；請求存成 `_bridge/<job>.json` |
| status | {job} | {state: saved/running/done/failed, returncode, log_tail} |
| run_state | {project} | 專案 run_state.json（steps、waiting）＋ logic.json 的 stale_from |
| save_edit | {project, module, doc} | {ok, stale_from}；改的值寫進專案 logic.json（本機服務與原生橋都走這條） |

## 打包時要做的
- `bridge_config.json` 的 `runner` 填開始剪輯的命令（例見檔內 `runner_例`），`{project}`、`{request}` 會被取代；目前未填，`run` 只存請求檔。
- 路徑一律正斜線、UTF-8。桌面版（Electron，Windows／Mac）的 pick 走原生橋 `dialog.showOpenDialog`，不經 pick_server。pick_server 的 /pick、/popup 用 tkinter 子程序：Python 沒有 tkinter（例如 Mac 的 venv）時回 `{path: '', error}`（HTTP 500），頁面在頂列顯示錯誤，不會當成取消；Windows EXE 要含 tkinter。
- 原生橋要實作同一組 cmd；頁面端不用改。
