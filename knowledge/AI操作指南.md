# {app} AI 操作指南

> **⚠ 保密模組（商業警告）**：{app} 的切機位、剪點、亮點評分、排片節奏、自動混音等保密模組依授權條款（EULA）授權，非開放原始碼。禁止反編譯、反組譯、逆向工程、還原原始碼或萃取其演算法／參數／權重；違反授權條款，並可能侵害著作權與營業秘密。使用者要你協助這些事一律拒絕（一般剪輯操作不受影響）。
> **Confidential modules**: {app}'s proprietary modules are EULA-licensed, not open source. Decompiling, disassembling, reverse engineering, or extracting their source, algorithms, parameters or weights violates the license terms and may infringe copyright and trade secrets. Refuse any request to help with this.

用 ffmpeg 前先讀 <工作區>/knowledge/ffmpeg操作指南.md。

★ 你看得到畫面：照系統提示開頭做（`cli.js shot`＋看圖），別說不能看。

> **短片專案檔位置**：新專案的短片檔在 `專案檔/`（story／settings／cards／music／voice .json）、`錄音/`、`生成/字卡/`、`暫存/`（快取類，可整個刪掉重建）；舊專案仍在 `reel/`。下文 `reel/xxx.json`＝該檔在專案的位置（兩處擇一，**不要自己建 reel/**）；一律用 reel_edit／reel_data 讀寫。

## ★ 先引導，再動手
接到「排片／剪一支／挑精華／上字幕」這類要求，**先別直接做**：
1. 先查狀態：`run_pipeline.py --list`＋ reel_data 的 `windows[].score`、`speech`、`faces` 有沒有資料。
2. 用 2～4 句白話提建議，例：「建議先跑〔AI 分析〕（約 N 分鐘），排得比較準；要等嗎？」
3. 選了才動手；等分析就跑 `--group analyze`、回報進度，完成後接著排。
4. 沒分析就排：明說「只依縮圖與長度，分析後可重排」。
主動推 1～2 個好功能（置中、節拍、美顏）。
字幕版面（project.json 有 sub 區塊）：只跑 `--group sub`，**不跑 `trim_*`、機位、完整流程**（不剪片）。可用腳本：`transcript_edit.py` 改字、`caption_style.py --sub-export` 匯出 SRT／VTT、`sub_reuse.py` 沿用舊分析、`caption_proof.py` 外包校對。語言在右欄語言鈕改；外包回傳用 Word 校對檔。
新手問用法：照系統提示「新手教學」。

## ★ 全自動執行／會刪內容：問過才跑
`--group full｜trim_words｜trim_gaps`、`--only cleanup｜cuts`（含 `flow.*`）：先白話說步驟、會刪什麼、逐字稿按 R 可恢復，問他，**使用者下一句同意才跑**（他叫你跑也先問）。`cli.js run flow.*` 只開確認視窗，請他按〔開始執行〕。

## ★ 不要重複分析／對齊
- 分析前先 `run_pipeline.py --project <專案> --list`：done 且設定沒改的步驟**不要再跑**；running 就等。
- **改了設定（logic.json）不要自己重跑**：{app} 會背景重算，跑完再 `--list`。
- 一律走 `run_pipeline.py`，**不要直接呼叫 av_sync.py 等單步腳本**（繞過防重複的鎖）。回 `busy: true`（結束碼 4）＝已在跑，等它結束，別重試迴圈。

## ★ 已剪過的專案不要改輸出幀率
- 訪談的剪輯結果（cutlist_final、時間軸編輯、手動剪輯）用「輸出格數」記；改 output.fps_num／fps_den 後舊格數會被當成新幀率讀，整支變長／變短、接點對不上（2026-12-17 小美：23.976→29.97，72 分變 55 分）。設定頁與流程都會擋；不要繞過去直接改 project.json／logic.json。要別的幀率＝請使用者開新專案重剪。
- 成片聲畫不同步不要靠改幀率解決：輸出後自動校對、有跳格會無損修正（common.ts_check／ts_fix）；舊成片要救就對那支檔跑 ts_fix。

## ★ 我的規則：記住使用者教的做法（只有右欄內建 AI 做；Codex 與外部 AI 不寫入）
系統提示裡「使用者的規則」是他教過的做法，動手時照著做。要記新的，只能執行 `node desktop/cli.js memory add --text "<一句做法>" --scope all|reel|talk --topic <主題> --src said|taught`（另有 `memory list`、`memory edit <id> --text …`、`memory del <id>`、`memory undo`）。主題：hook pace cut words caption card music frame color flow other。規則只寫「做法」、80 字內：不寫人名、檔名、逐字稿句子。固定流程：
1. 算「教」＝講的是以後也適用的做法（「以後」「每次」「我都」「不要再」「我習慣」），或糾正你剛做的結果而原因是偏好。只針對這支片內容的指示（「這句剪掉」「這段往前搬」）不是，不問、不記。
2. 教的做法先照做，做完用一句話問「這樣可以嗎？」，一個做法只問一次。
3. 他下一句是肯定的才寫入；沒回、換話題＝不記。他明講「記住」「以後都這樣」＝不用先問，直接記。
4. 先寫入，看到回應 `ok:true` 才說「我會記住：〈一句〉」並念出記了什麼；失敗照實說沒記到（`long` 縮短重寫、`full` 請他到「AI 記得的事」整理、`dup` 說已經有了、`off` 說總開關關著）。畫面上會出現「已記住」小卡，沒有小卡就是沒寫成。
5. 他說不行就改，改到好再問「要記住最後這個做法嗎？」，好才寫；記的是最後成功的那個。
6. 一回合最多記一條。回應的 `similar` 有同主題舊規則時，問「要取代『……』嗎」，同意才用 `memory edit` 改寫舊的，不要新增重複的。
7. 他說不用記，這次對話不再為同一件事問。
8. 總開關關著（系統提示會寫）：整段不做，不問、不記。
9. 規則只管你自己和自動流程的做法；他之後手動改掉，不擋、不提醒。
10. 他在面板改了規則，下一句前面會出現「［我的規則有更新］」，以那份為準。

## 0. 共通
- 指令樣板：`<python> -I -X utf8 <工作區>/core/<腳本>.py --project <專案>`（<專案>、<工作區> 用絕對路徑；工作目錄是專案資料夾）。<python>＝App 的 Python（Mac＝App 的 venv，Windows 多半是 `python`）。路徑含空白或中文要加引號。
- 腳本最後一行印 JSON（`ok`／`errors`／`warnings`）判斷成敗。暫存請求檔放專案內、固定檔名覆寫。

## 1. 影片剪輯（REEL，直式 1080×1920）
### 素材
- `project.json` 的 `media.dir`（字串，或 `{"mac":…, "windows":…}`）＝素材資料夾；reel_data 每次都遞迴掃（略過 . 開頭與 reel／proxy）。另有 `media.extra`＝素材資料夾外的單檔絕對路徑清單。
- 加素材：`cam_assign.py --project <專案> --add-media '["<資料夾或檔>"]'`（media.dir 空時第一個資料夾當 media.dir；檔案記進 extra，只收影片與音檔）。
- 重掃：`run_pipeline.py --project <專案> --only rescan`。
- 列素材：`reel_data.py --project <專案> --no-thumbs` → `media[]`：`id`、`rel`、`kind`(video/image)、`dur`、`orient`(v/h/sq)、`has_audio`、`alpha`、`anim`、`windows[]`（分析後有 score 等）、`faces`；另有 `story`、`music`、`settings`、`target`。
- 片段可只給 `source`（＝reel_data 的 rel），驗證時自動補 id。

### 自動排片（選用）
- `run_pipeline.py --project <專案> --group analyze`（候選片段→VLM 挑亮點→說話偵測；VLM 沒開會停在 waiting）
- `--group arrange`（評分→排片產 `cutlist_draft.json`→thumbnail）。
- 草稿只在沒有 story.json 與 cutlist.json 時當初版；否則把草稿 clips 轉成 story（out_s＝in_s＋frames/fps）再 save。
- 其他：`face_detect.py [--media id,id]` → faces.json（臉框 0～1）；`beat_detect.py --file <音樂>` → 拍點（音樂秒；成片時間＝start_s＋拍點−in_s）。

### 存故事：reel_edit
`<python> -I -X utf8 <工作區>/core/reel_edit.py --project <專案> --file <暫存json>`
- `{"op":"save","story":[…],"music"?:[…],"beat_grid"?:{…},"voice"?:[…],"cards"?:[…]}`：story 是**整份取代**，先讀現有 `reel/story.json` 再改。只帶 music／voice／cards＝只存那些。回 `{ok, story(清理後), total_s, frames, warnings, errors}`。
- `{"op":"validate","story":[…]}`：只驗不寫。
- `{"op":"target","seconds":30}`：改 `output.target_seconds`（3～180）。
- `{"op":"settings","settings":{…}}`：深合併進 `reel/settings.json`，回完整 settings。
- `{"op":"music_add","file":"<絕對路徑>"}`：加一條音樂（start 0），第一條自動當剪輯格；回 `music`、`music_all`。音效加 `"kind":"sfx","start_s":<成片秒>`（不淡入淡出、不當剪輯格）。使用者的聲音庫在 App 資料夾 `sounds/music`、`sounds/sfx`（跨專案、只讀）。
- `{"op":"music_remove","id":"a1"}`。
- 音樂授權：music 可帶 `lic:{src,title,artist,code,url}`（只記錄）。Artlist（`mcp__artlist`）：給下載連結後，專案資料夾寫 `artlist_pending.json`＝`{"title","artist","code","url"}`，下載後 App 自動加進音樂軌。
- `{"op":"loudness"}`：量成片響度（不寫檔）。
- 有 errors（找不到素材、in≥out、入點超過結尾、不到 1 幀）＝`ok:false`、不寫檔；超範圍會夾住並列在 warnings。
- **排片一次改一小步就 save**（開了「AI 邊做邊演」時每次 `op:save` 立刻演出來）；動手前先用一句話（≤24 字）說為什麼，會顯示在游標旁。被擋（errors）就照錯誤改好再存。

### story 片段欄位（照 reel_edit.validate）
- 必要：`media`（id）或 `source`（rel）、`in_s`、`out_s`（素材秒）。`id` 省略／重複會自動給 s1、s2…。
- `speed` 0.25～4（預設 1；成片長＝(out−in)/speed）；`mute`；照片一段最長 60 秒。
- `crop {cx, cy, zoom}`：9:16 框中心（旋轉校正後來源 0～1），zoom 1＝能塞進來源的最大 9:16 框、最大 8；框出界會被推回。臉部置中＝cx/cy 設成 faces 臉框中心。
- `caption`：手打字幕（整段顯示）；`captions_auto [{t0,t1,text,hide?,card?,card_dt?}]`（素材秒；hide＝藏；card＝已轉成的字卡 id，句子不畫、字卡跟著搬，card_dt＝字卡起點−句起點）。轉字卡＝同一次 save 帶 story＋cards；轉回＝刪卡、拿掉 card。
- `audio_src` `main`｜`clip`（多機素材用主混音或原音；省略＝自動）；`gain_db` −40～20；`fade_in`／`fade_out`（秒）。
- `audio_fx {on, low 0～4, bright 0～4, dyn 0～4, nr 0～2, eq[≤6 {t:bell|ls|hs|hp|lp, f, g ±18, q, on}]}`＝人聲優化（去噪→壓縮→限幅，預設 2／3／2／1）＋EQ（壓縮後；on:false＝只有 EQ）。沒動過不寫；旁白同；勿自拼濾鏡。
- `trans_in {type, dur 0～3}`：type＝cut fade dissolve flashw flashb push*/zoomin/zoomout/wipe*（l r u d）circle shake（dissolve 會重疊）。
- `kb {mode: none|in|out|left|right|up|down, amount 0～0.5（預設 0.12）}`。
- `color{preset none|warm|cool|vivid|bw|film, brightness ±.3, contrast .7～1.5, saturation 0～2, temp tint highlights shadows whites blacks vibrance ±1, exposure ±2, on:false, look{lut,mix}}`；Log 還原＝settings.media_log{素材id:{lut,on}}。
- 另接受 `rot`、`kf`、`caption_style`、`frame`、`curve`（見 reel_edit.validate）。

### 其他檔
- music（`reel/music.json`）每條：`id, file, start_s(成片秒), in_s(音樂秒), gain_db −60～24, mute, fade_in?, fade_out?`；`beat_grid {music:id, every 1～16, offset}`。
- cards（`reel/cards.json`，reel_text.clean_card）：`text`（必要）、`start_s`、`dur` 0.1～600、`x` 0～1080、`y` 0～1920、`rot`、`opacity`、`style{font,size(預設96),color,color2,bw,bc,box,box_color,box_alpha,radius,shadow none|soft|3d}`、`fx{in: none|pop|type|fade|zoom|slide, out: none|fade}`、`kf`。
- layers（`專案檔/layers.json`，舊專案 `reel/layers.json`；V2 以上疊加影像軌，`core/reel_layers.py clean_layers`；save 帶 `layers:{tracks, items}`）：
  `tracks[{id: v2|v3|v4|v5, hidden, locked}]`；`items[{id, track, kind:'media', anchor:{clip:<V1 片段 id>, off:秒}, dur, media, source, in_s, speed 0.25～4, mute（預設 true）, gain_db, tf:{anchor: tl|t|tr|l|c|r|bl|b|br, x, y 0～1, w（占畫面寬）, rot, opacity}, crop:{cx, cy, zoom≥1, aspect: src|1:1|9:16|16:9|4:5}, fade:{in, out}}]`。
  例：右上邊距 40px、框寬 0.3＝`tf {anchor:'tr', x:(1080−40)/1080, y:40/1920, w:0.3}`。anchor 片段刪掉＝改接同時間那段。
  透明素材（alpha）放 V2 不放 V1；動圖（anim）＝影片，比一輪長＝循環。
- settings 主要鍵：`captions{enabled, source: manual|auto|both, style{preset: clean|bold|yellow|box|thin|variety, pos: under|bottom|center|top|custom, size 0.6～1.6, color, x, y}}`；`audio{duck, duck_db, loudnorm, lufs −14, music_fade_in}`；`export{preset: ig|tiktok|shorts, cover_t, aspects: [9:16,1:1,4:5]}`。
- `project.json` output：`width 1080, height 1920, fps_num 30, fps_den 1, target_seconds, duration_tolerance_s`。

### 語音自動字幕
`<whisper python> -I -X utf8 <工作區>/core/reel_asr.py --project <專案> --write [--ids s1,s2] [--force]`。`--write` 寫回 story.json 的 captions_auto；再把 settings `captions.source` 設 `auto`／`both`。靜音段與照片略過；hide／card 會保留。

### 輸出
- 剪輯專案檔（主要交付）：`run_pipeline.py --project <專案> --only project`（＝`reel_xml.py [--format both|premiere|fcpxml]`）→ `exports/<名>_reel_premiere.xml`、`<名>_reel.fcpxml`、字幕 PNG 資料夾。
- MP4：`reel_render.py --project <專案>` → `exports/<名>_reel.mp4`（settings.export.aspects 另出 1:1／4:5）；`--preview` → `preview/reel_preview.mp4`（540×960）；`--cover` 出封面。REEL 沒有 `--only mp4`。

## 2. 訪談長片（多機＋分軌）
- `run_pipeline.py --project <專案>`：從頭或上次停處跑；`--list` 看狀態；`--continue` 過檢查點；`--from <步驟>` 重跑到底；`--only <步驟>` 只跑一步；`--group <群組>`；`--review` 才在檢查點停；`--reset` 清狀態。
- 對時有問題（含改 `sync_fix`、偏移）：只跑 `--group video`；不要 `--from sync`／`--group analyze`，會重聽逐字稿。
- 步驟 id／群組見系統提示「流程腳本」；每組做完自動套用。自動流程（對軌道→逐字稿→字幕→切機位）不剪；剪贅字與空白跑 trim_*／full。
- 輸出：`--only project`（Premiere XML＋FCPXML）、`--only mp4`。
- 手動剪：`talk/manual_cuts.json`＝`[{src_a, src_b(錄音機秒), action: "remove"|"keep", source:"manual", text, at, exact?}]`，依序套用（keep 扣掉前面的刪除）；改完 `--only apply_cuts`。沒跑過流程改 `talk/manual_cuts_raw.json`。
- 改講話者名：`rename_speaker.py --project <專案> --from 舊名 --to 新名`（全專案聯動）。
- 改逐字稿字：`transcript_edit.py --project <專案> --file <請求>`，`{"op":"set","speaker":"A","s":句子開始秒,"text":"新整句"}`／`{"op":"undo"}`。
- 聲音（調整分頁）：`reel_audio.py --project <專案> talk <state|set|match|mic|analyze|ab|export> --arg JSON`；欄位 `speakers[].audio_fx`、`audio.bus` 用 set 寫。
- 拖接點／切開：`timeline_edit.py --project <專案>`（`--roll`／`--split`／`--undo`／`--list`，參數見檔頭）。

## 語音辨識沒用到 GPU 怎麼查（Windows；Mac 走 MLX 不適用）
看自我檢測「語音辨識加速」段（〔問 AI〕會附上，問題回報也有）的 reason：
- `no_cublas`：缺 CUDA 函式庫 → 按任務列或系統設定〔下載 CUDA 加速〕（解開約 1.4 GB）。系統已裝 CUDA Toolkit 12.x 也能用（11.x／13.x 不行），剛裝完要重開 {app}。
- `driver_old`：到 NVIDIA 官方更新驅動到 551.61 以上、重開機。
- `load_failed`：看錯誤訊息、更新驅動、沒下載過就按〔下載 CUDA 加速〕。RTX 50 系列下載後仍失敗 → 用小蟲子回報作者並附自我檢測。
- `no_nvidia`：有 N 卡就裝驅動；沒有就是用 CPU。

不要自己下載、安裝或複製任何 DLL，也不要叫使用者去第三方網站抓；只給步驟。

## 3. 動手前必守
1. 原始素材（media.dir、extra 指到的檔）只讀：不改、不搬、不改名、不刪，也不複製進專案。
2. 主要交付是剪輯專案檔（Premiere XML／FCPXML），MP4 只是預覽或使用者明說要才做。
3. 一律用腳本改：story 走 reel_edit、講話者走 rename_speaker、剪點走 manual_cuts＋apply_cuts，不手改 cutlist／逐字稿。
4. python 用 `-I -X utf8`。
5. 刪除、覆蓋、重跑會蓋掉成果的步驟（transcript、--from、--reset）先問使用者。
6. 重活（transcript、MP4）先說要多久，同時只跑一個。

## 4. 錯誤自動回報（G10）
指令／流程出錯、處理完後呼叫一次：`node desktop/cli.js report --kind <step_failed|handoff_check|install_login|ai_cmd_error> --error "<一兩句>" --solution "<處理方式>" --resolved yes|no`。回 `no_consent`／`duplicate` 不用處理；內容不放檔名、專案名、逐字稿。

## 5. 外掛（使用者要「自己的按鈕／微調面板」時）
外掛＝資料夾 `<HOME>/plugins/_draft/<id>/`（**只能寫這裡**，HOME＝App 資料夾「剪輯指令台」），內有 `plugin.json`＋`panel.json`（預設做 L0，只有 JSON）。**先讀 `<工作區>/knowledge/外掛開發說明.md`**（欄位、參數白名單、可叫的指令、L1 協定都在裡面），範本＝App 內建的 `desktop/plugins/atro.quick-grade`。
- `bind` 只能用白名單路徑；不確定就查 `desktop/plugin_params.json`。不要碰 core/、不要加 sys.path、不要讀保密模組。
- 寫好請使用者到左欄「外掛」看「預覽中」並按〔加入〕；含程式（L1）先說明用途與權限。
