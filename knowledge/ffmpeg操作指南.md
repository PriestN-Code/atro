# ffmpeg 操作指南（給 Kacha 右欄 AI）

**先用 ffprobe 看清楚再動手；輸出寫到專案資料夾、不覆蓋原始素材。** 原始素材只讀；產物放 `暫存/` 或使用者指定處，檔名加後綴，別用 `-y` 蓋既有檔。

## 1. 找對執行檔
- 不要直接寫 `ffmpeg`：Python 內用 `common.load_tools()` 取 `ffmpeg`／`ffprobe`（讀 `tools.json` 的 mac／windows profile，再被 `tools.local.json` 蓋過）。Mac 是 `/opt/homebrew/bin/ffmpeg`，Windows 是 PATH 或內建。
- 一律加 `-hide_banner -v error`（要看進度加 `-stats`）。先 `ffprobe -v error -show_streams -show_format -of json 檔`。

## 2. 這台 ffmpeg 沒有什麼（先查 `-filters`／`-encoders`）
- **Mac Homebrew 版沒有 libass／drawtext／zscale**：字幕、字卡走 Pillow 畫透明 PNG 再 `overlay`；不要用 `subtitles=`、`drawtext`。HDR→SDR 走 `core/hdr_lut.py`（`lut_filter()` 產 lut3d 濾鏡），不要用 `zscale`／`tonemap`。
- **Windows 舊版不支援 8 聲道 `amerge`**：多軌合併分批（每次 ≤2～4 軌）或逐軌 `amix`；不確定就先實測 2 秒。
- 新版 ffmpeg 用 `-fps_mode cfr|passthrough`，不要 `-vsync`。
- 缺濾鏡先換做法，別叫使用者安裝東西。

## 3. 編碼器
- 優先硬編：Mac `h264_videotoolbox`／`hevc_videotoolbox`（用 `-b:v` 控制碼率，沒有 CRF；HEVC 加 `-tag:v hvc1`）；Windows 有 N 卡用 `h264_nvenc`／`hevc_nvenc`（`-cq 23 -preset p5`）。皆無才 `libx264 -crf 18~23 -preset medium`。ProRes 只能 CPU（`prores_ks`）。
- 通用：`-pix_fmt yuv420p -movflags +faststart`；色彩標籤明寫 `-colorspace bt709 -color_primaries bt709 -color_trc bt709`（沒標的片被當 601 會偏色；混合串接只保留第一段標籤）。參考 `core/export_mp4.py`。

## 4. 輸入陷阱
- **iPhone 檔常有 aac＋apple_apac（空間音訊）雙音軌**：明確 `-map 0:v:0 -map 0:a:0`（aac）；apac 解不了會報錯或無聲。不要用預設選軌。
- **手機片多半是 VFR**：進剪輯前先轉 CFR：`-fps_mode cfr -r 30`（或用專案 FPS），否則音畫漂移、剪點錯位。
- 多軌輸入一律用 `-map` 明指，附加音軌用 `0:a:0?`（`?` 讓沒音軌的檔不報錯）。
- 旋轉資訊（`displaymatrix`）ffmpeg 自動套用；寬高要看 ffprobe 之後的實際方向。

## 5. 快速剪接
- **`-ss` 放 `-i` 前**＝快速定位（關鍵影格附近）；要影格精準＋重新編碼就放前面再加短 `-ss`，或放後面（慢）。
- **stream copy（`-c copy`）**：快、無損，但只能切在關鍵影格，頭尾會多／少一點；音畫可能差。要精準剪點＝重新編碼。取捨：預覽／粗剪 copy，交付重編。
- 長度用 `-t`（時間）或 `-to`（結束點），別混用。切片：`-ss 10 -i in.mp4 -t 5 -map 0:v:0 -map 0:a:0? out.mp4`。

## 6. 直式 9:16
- 裁切填滿：`scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920`（人臉置中就先算 crop 的 x）。
- 補邊：`scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2:black`；要模糊背景用 `split`＋`boxblur`＋`overlay`。
- 偶數寬高；`setsar=1`。

## 7. 響度與聲音
- 目標：YouTube／Reels 常用 -14 LUFS、對話類 -16 LUFS，true peak ≤ -1 dBTP（短影音 -1.5）。
- **loudnorm 兩段式**：第一段 `-af loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json -f null -` 取 measured_I／TP／LRA／thresh／offset，第二段帶 `measured_*`＋`linear=true` 再輸出。單段是動態壓縮，會變形。
- 輸出前**超取樣**：loudnorm 內部已 4× 測 true peak，但之後若再重取樣會破表；順序＝先 loudnorm，最後才 `aresample=48000`，或在最後加 `alimiter=limit=0.89:level=false`。
- 多聲道拆軌：`-map_channel` 已棄用 → `-filter_complex "[0:a]pan=mono|c0=c2[a]" -map "[a]"` 或 `channelsplit`。合併：`amerge=inputs=N`＋`pan` 重排；先確認每軌取樣率一致（`aresample=48000`）。
- 對齊偏移：整體延後 `-itsoffset 0.35 -i b.wav`；延後單軌 `adelay=350|350`；提前／裁頭 `atrim=start=0.35,asetpts=PTS-STARTPTS`。影像同理 `trim`＋`setpts=PTS-STARTPTS`。

## 8. 代理檔（預覽用，參考 `core/make_proxies.py`）
- 960×540（直式 540×960）：`scale='if(gte(iw,ih),trunc(min(960,iw)/2)*2,-2)':...`，`-map 0:v:0 -map 0:a:0? -fps_mode passthrough`，音訊 `-c:a aac -b:a 160k`。
- 軟解加 `-skip_loop_filter all`（放 `-i` 前，快約 15%，縮小後看不出差）；Mac 可 `-hwaccel videotoolbox`，N 卡 `-hwaccel cuda`。

## 9. 常見錯誤對照
| 訊息 | 多半原因／處理 |
|---|---|
| `Decoder (codec apac) not found` / `Unknown decoder` | 選到 apple_apac 軌 → `-map 0:a:0` 指 aac |
| `Unable to find a suitable output format` | 輸出副檔名寫錯／缺 |
| `No such filter: 'drawtext'/'subtitles'/'zscale'` | 沒編 libass／freetype／zimg → 見第 2 節 |
| `Impossible to convert between the formats` / `Error reinitializing filters` | 像素格式或聲道配置協商失敗：濾鏡間補 `format=yuv420p`／`aformat=channel_layouts=stereo`；`pad`/`crop` 尺寸需偶數 |
| `Invalid channel layout` / `Cannot establish channel layout` | 多聲道未標 layout → `-af "aformat=channel_layouts=7.1"` 或先 `pan` |
| `Too many packets buffered for output stream` | 缺 `-map` 或輸入長度不同 → 加 `-max_muxing_queue_size 1024`，並查選軌 |
| `Non-monotonic DTS` | VFR／concat 時間戳亂 → 轉 CFR、`-fflags +genpts` |
| `Error while opening encoder` | 硬編不支援該 profile／尺寸／10bit → 改 `-pix_fmt yuv420p` 或 libx264 |
| 輸出 0 秒／無畫面 | `-ss`／`-t` 超過長度；用 ffprobe 查 duration |

## 10. 工作習慣
- 先 `-t 3` 做短樣本驗證，再跑全長；重活先告知時間，同時只跑一個。
- 做完用 ffprobe 驗：長度、串流數、fps、聲道、`color_*`、響度（`ebur128`）。
- 不改原檔；刪／覆蓋既有產物先問。

## 授權與參考來源
自行撰寫，概念參考以下公開 repo（皆未逐字抄錄）：
- kajisho5/ffmpeg-skill（MIT，© 2026 kajisho5）：選軌／CFR／響度／HDR→SDR 的流程概念。
- ychoi-kr/claude-ffmpeg-skill（MIT，© 2025 Yong Choi）：常見配方分類。
- wyattowalsh/agents 的 ffmpeg skill（MIT，© 2026 Wyatt）：probe→驗證的工作流。
- rendi-api/ffmpeg-cheatsheet（repo 未見 LICENSE 檔，視為未授權）：僅參考主題結構（排錯、串流 map），文字未使用。
Kacha 專屬內容來自本工作區 `core/export_mp4.py`、`core/make_proxies.py`、`core/hdr_lut.py`、`內部開發筆記`。
