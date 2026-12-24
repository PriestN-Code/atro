# atro-alg 協定（2026-12-05 起）

> 狀態：正式說明（2026-12-05 起；指令一覽含 12＋1 個模組與 §3.3 公開版薄殼）。
> 目的：把 Atro 介面（GPLv3，開源）與 `atro-alg`（獨立執行檔，不開源）之間「怎麼溝通」寫成固定、公開的規格。
> 有公開、穩定的介面，才說得出兩邊是「兩支各自獨立的程式，只用指令列與檔案交換資料」（評估_不找律師的授權風險 §2.1、§3.2 第 1 項）。
> 這份文件只描述**介面**，不描述演算法內容、參數值或判斷邏輯。

## 1. 一句話

`atro-alg` 是一支獨立的命令列程式。Atro 介面（或任何人）用**啟動它、給它參數、讓它讀寫專案資料夾裡的檔案**的方式使用它，拿到**結束碼**和**標準輸出**。除此之外沒有別的溝通管道。

## 2. 不做的事（界線，每版打包前會檢查）

- 不是函式庫：不被介面連結、不被載入到介面的行程裡。
- 不共用記憶體、不開常駐連線、不開網路埠。唯一的網路功能是 `select_pipeline` 看圖時，用 HTTP 連到輸入清單 `extra.vlm.url` 指定的看圖模型服務；Atro 預設填的是你自己電腦上的 llama-server（`http://127.0.0.1:8089`）。它和 Atro 介面之間不走網路。
- 不連結、不載入 libmpv、FFmpeg、x264、x265、Rubber Band 等第三方 GPL／LGPL 程式庫；需要 ffmpeg 時一律「用指令列啟動」，路徑由輸入清單的 `extra.ffmpeg` 給。
- 不回頭呼叫 Python 或介面；缺資料就回結束碼 3，由呼叫端補齊後重跑。
- 沒有 `atro-alg` 時，Atro 介面仍能開啟、手動剪輯、輸出（見「打包前合規檢查表」§E）；只有「需要演算法」的自動功能會顯示「這個功能需要 Atro 演算法元件」。

## 3. 呼叫方式

```text
atro-alg [--level basic|pro] <指令> --project <專案資料夾> [指令專屬參數…]
atro-alg version
atro-alg rules <指令>
atro-alg diff …              （開發用：比對兩個輸出，不在一般使用流程裡）
```

- 指令名稱裡的 `-` 與 `_` 視為相同。
- `--project`：專案資料夾（相對或絕對路徑皆可；程式會轉成絕對路徑）。大部分指令需要。
- `--level`：預留給日後的功能分級；目前只記錄、不影響結果。
- 專案資料夾以外，只讀寫「個人習慣資料夾」（環境變數 `EDITDESK_HABITS_DIR` 指定，預設在使用者家目錄下；只有 `habits_learn` 用）。

### 3.1 `atro-alg version`

標準輸出一行 JSON：

```json
{"name": "atro-alg", "version": "0.1.0", "proto": 1, "commands": ["version", "rules", "diff", "decide", "…"], "target": "aarch64-macos"}
```

呼叫端應檢查：`proto` 等於自己要的協定版本、`commands` 含有自己要用的指令。

### 3.2 指令一覽（12＋1 個模組，2026-12-05 定稿）

Atro 的 12 支保密演算法模組加上自動混音（＝12＋1）全部在 `atro-alg` 裡。其中兩支沒有自己的指令：`switch_content`（看畫面切機位）是 `speaker_switch --engine content` 的一部分；`vlmlib`（看圖模型的提示詞、回覆解析）是 `select_pipeline` 的一部分，另外開一個 `vlm_signature` 給介面查快取版本。

| 模組 | 指令 | 做什麼（一句話，不含演算法） | 專屬參數 | 主要輸出（相對專案資料夾） | 開源前處理／後處理 |
|---|---|---|---|---|---|
| speaker_switch＋switch_content | `speaker_switch` | 判斷誰在講、產生切機位剪輯清單（content 引擎另看畫面） | `--start <秒>`、`--end <秒>`、`--engine rules\|content`、`--no-cache`、`--no-round2` | `speaker_switch/cutlist.json`、`timeline.json`、`report.json`、`switch_content.json` | 各軌音量包絡（`.npy`）、機位檔長、畫面分析快取（開源 `mp_face`） |
| cam_assign | `cam_assign` | 判斷哪台特寫攝影機拍誰 | `--write`（要寫回時） | `talk/cam_assign.json`、`.alg/cam_assign.post.json`（要寫回的配法） | 各機位／各軌音量包絡；後處理照 post.json 寫回 `project.json` |
| talk_cleanup | `talk_cleanup` | 找出開頭確認、講錯重講、重來標記，產生刪除計畫 | — | `talk/cleanup_plan.json`、`.md`、`cleanup_candidates.json`、`cleanup_layers.json`、`review_table.html`、`markers_shifted.json` | 各軌音量包絡、逐字稿字串的繁轉簡對照表（`extra.t2s`、`extra.t2s_ok`） |
| cut_refine | `cut_refine` | 依音量包絡微調聲音切點 | — | `talk/cut_plan.json`、`talk/cut_skipped.json` | 音量包絡、刪除計畫與逐字稿路徑 |
| join_smooth | `join_smooth` | 量剪接點前後聲音、建議微調與交叉淡化 | `--no-demo`（不產試聽檔） | `talk/join_plan.json`、`talk/join_demos/*.wav` | 主混音路徑、ffmpeg 路徑 |
| habits_learn | `habits_learn` | 個人剪輯習慣：學習、套用、略過、還原 | `--learn`、`--apply --ids <逗號分隔>`、`--skip`、`--revert` | `habits/report.json`、`report.md`、`state.json`、個人習慣資料夾內 `habits_talk.json`／`habits_reel.json` | 不用輸入清單；`--record`（記一筆手動修正）在開源 `hab_record.py`，不經 atro-alg |
| funnel | `funnel` | 短片素材的速度漏斗（粗篩→評分→排序） | `--layer`、`--limit`、`--workers`、`--weights`、`--out`、`--force`、`--no-write-xmp`、`--no-emit` | `funnel/l0.json`、`scores.json`、`l2.json`、`windows.json`；`.alg/funnel.l2job.json`、`.alg/funnel.xmp.json`（給開源側） | 素材掃描、指紋、拍攝時間；兩段之間依 `l2job` 抽臉部原始特徵（`l2raw`）；寫回素材旁 `.xmp` |
| select_pipeline＋vlmlib | `select_pipeline` | 短片兩段式確認選片（看圖模型＋臉部） | `--stage a\|b`（開源側分段叫）、`--simple`、`--p1 grid`、`--only <素材>`、`--story` | `pipeline_out/state.json`、`keep_meta.json`；`.alg/select_pipeline.{res,l2job,xmp}.json` | 看圖模型網址、素材路徑與指紋、`.xmp` 既有結果；兩段之間抽臉部原始特徵；寫回 `.xmp`、重算 table |
| vlmlib | `vlm_signature` | 看圖結果快取的版本簽章（換模型／提示詞就不同） | `--project <專案>`｜`--spec-json <JSON>`、`--model`、`--extra` | 標準輸出一行 | — |
| decide | `decide` | 合併兩段式選片結果 | — | `pipeline_out/table.csv` | state／windows／speech 路徑 |
| draft_cutlist | `draft_cutlist` | 短片初剪：挑段、排順序、分配長度 | — | `cutlist_draft.json` | 音樂與拍點（開源 `beat_detect`）、片段備註標籤；後處理把草稿換上時間軸（`reel_edit`） |
| automix | `automix` | 自動混音（分析／混音） | 由輸入清單 `extra.mode`＝`analyze｜render｜mix` 決定 | `.alg/automix_*.npy`、`.alg/automix.out.json`、混音檔（`main_aligned.wav`） | 開源 `core/common.py` 的 `am_*`：收音來源、簽章、粗對齊、存檔 |
| （示範） | `demo_spec` | 讀專案設定、統計主音軌音量 | — | `.alg/demo_spec.out.json` | — |

指令清單以 `atro-alg version` 的 `commands` 為準。沒列在 `commands` 的指令回結束碼 5。

### 3.3 公開版的開源薄殼（`core/alg_prepare.py`）

公開版**沒有**任何保密模組的 Python 原始碼。介面要跑上表任一功能時，一律經開源的 `core/alg_prepare.py`：

```text
python core/alg_prepare.py run <模組> --project <專案> [原參數…]    # 前處理 → atro-alg → 後處理；結束碼＝atro-alg 的
python core/alg_prepare.py <模組> --project <專案>                   # 只寫輸入清單（App 直接叫 atro-alg 收到結束碼 3 時用）
```

- 呼叫端：流程步驟（`core/run_pipeline.py`：`core/<模組>.py` 不存在就改跑上面那行）、漏斗（`core/gen_windows.py`）、App（`desktop/alg_direct.js`，`force`）。
- 公開版只有 atro-alg 一種做法：不看 `ATRO_ALG`／`alg.engine.*`，也沒有 Python 版可退。找不到 atro-alg＝白話提示「需要 Atro 演算法元件（atro-alg）」、結束碼 1；手動剪輯與輸出不受影響。
- `alg_prepare.py` 只做三件事：①決定哪些檔案交給 atro-alg（路徑）②量原始特徵（音量包絡、臉部特徵點、畫面分析快取）③搬檔（寫回 `.xmp`、`project.json`、時間軸）。不含判斷、權重、門檻、提示詞、預設字詞。
- 自動混音沒有 `run` 入口：由 `core/common.py` 的 `am_*` 薄殼叫 `atro-alg automix`（公開版沒有 Python 版＝一律 atro-alg；沒有＝不做自動混音，其他功能照常）。

## 4. 讀什麼

1. **專案設定**：`<專案>/project.json`、`<專案>/logic.json`（專案裡原本就有的檔，格式由 Atro 介面定義）。
2. **輸入清單** `<專案>/.alg/<指令>.in.json`：由 Atro 介面的開源程式在呼叫前寫好。把「這次要看哪些檔」交給 `atro-alg`，它不必知道介面內部的路徑規則。格式見 §5。
3. **清單列出的檔案**：音量包絡（`.json`、`.npy`）、素材清單、逐字稿衍生的時間區段等，全部是**存在硬碟上的檔案格式**，不是記憶體裡的物件。
4. 少數指令直接讀專案資料夾裡既有的 JSON（如 `funnel/*.json`、`habits/*.jsonl`）。

## 5. 輸入清單格式（`proto` = 1）

```json
{
  "proto": 1,
  "module": "decide",
  "args": ["…原本的指令列參數…"],
  "paths":  {"名稱": "/絕對路徑/檔案"},
  "levels": {"軌名": "/絕對路徑/lv_xxx.json"},
  "extra":  {"…": "…預先算好的值，例如 ffmpeg 路徑…"},
  "deps":   {"/絕對路徑/檔案": [大小位元組, 修改時間奈秒]}
}
```

- `proto`：必須等於 `atro-alg version` 回報的 `proto`，否則結束碼 4。
- `paths`／`levels` 裡列的檔案必須存在，否則結束碼 3。
- `deps`（選填）：清單依據的檔案戳記（`[大小, 修改時間 ns]`；`null`＝當時不存在）。任何一個和現況不同＝清單過期，結束碼 3。
- `extra` 的內容依指令而定，不屬於協定保證的範圍；呼叫端用開源的 `core/alg_prepare.py`、`core/common.py` 寫入，不需要自己組。
- 分段呼叫（`funnel`、`select_pipeline`）：atro-alg 第一段寫 `.alg/<指令>.l2job.json`（要抽哪些畫面的臉部特徵），開源側抽完寫 `.alg/<指令>.l2raw.json`，再叫第二段。工作單與原始特徵都是檔案，不跨行程傳物件。

## 6. 寫什麼

- 輸出一律寫進專案資料夾（路徑見 §3.2 表），格式為 UTF-8 JSON／CSV／WAV。
- 環境變數 `ATRO_ALG_OUT_SUFFIX`（例如 `.rust`）：設了之後所有輸出檔名加上這個後綴（`cutlist.json` → `cutlist.rust.json`），不蓋掉原檔。這是開發時並排比對用的，一般使用不會設。
- 不寫專案資料夾與個人習慣資料夾以外的地方；不改原始素材。

## 7. 標準輸出與標準錯誤

- 標準輸出：依指令是一行 JSON 或幾行文字（統計、進度）。呼叫端取**最後一行**當結果。
- 標準錯誤：人看的錯誤訊息（繁體中文），格式 `atro-alg：<訊息>`。不要用它判斷成功與否，用結束碼。

## 8. 結束碼

| 碼 | 名稱 | 意思 | 呼叫端怎麼辦 |
|---|---|---|---|
| 0 | OK | 成功 | 讀輸出檔 |
| 1 | ERROR | 一般錯誤（訊息在 stderr） | 回報錯誤；不要自動換別的做法重跑 |
| 2 | USAGE | 指令列用法錯誤 | 修呼叫端 |
| 3 | MISSING_INPUT | 缺輸入：輸入清單不存在、列的檔案不在、或清單過期 | 補寫輸入清單後**重跑一次** |
| 4 | PROTO_MISMATCH | 清單的 `proto` 與執行檔不合（介面與 `atro-alg` 版本不一致） | 退回備援，提示更新 |
| 5 | UNKNOWN_COMMAND | 這個執行檔沒有這個指令（太舊） | 退回備援，提示更新 |

其他非 0 的碼（行程被系統終止、找不到執行檔等）一律當成「`atro-alg` 用不了」。

## 9. 呼叫端的備援（沒有 `atro-alg` 或用不了時）

介面端的規則（實作在開源的 `desktop/alg_direct.js`、`core/common.py`）：

1. 找執行檔的順序：環境變數 `EDITDESK_ALG_BIN` → `tools.json` 的 `alg` → 開發樹 `rust/target/release/atro-alg`。找不到＝當作沒有。
2. 沒有、跑不起來、被殺、逾時、結束碼 3（補寫後仍缺）／4／5：**不報錯給使用者**，改走備援；備援不存在時顯示「這個功能需要 Atro 演算法元件」。
3. 手動剪輯、時間軸編輯、輸出（Premiere XML／FCPXML／影片）**不經過** `atro-alg`，有沒有它都能做。
4. 環境變數 `ATRO_ALG` 或專案設定 `alg.engine.<指令>` 可選 `py`／`rust`／`both`（開發比對用；公開版只有 `rust` 一種做法，見 §3.3）。

## 10. 版本與相容

- `proto`：協定版本，整數。**不相容的改動才加 1**；相容的擴充（新指令、新輸出欄位、新選填參數）不加。
- `atro-alg version` 的 `version`：執行檔版本，只有顯示用途。
- 一個 `atro-alg` 版本至少與前一個 `proto` 的清單相容一個 Atro 大版本（目前尚未承諾；有變動會在 Release 說明公告）。

## 11. 授權

本文件隨 Atro 介面公開（GPLv3）。**依本協定自己實作相容的程式，不受任何限制**；`atro-alg` 執行檔本身另有其授權條款（見倉庫的 `LICENSING.md`）。
