# 內建字卡樣板 v2（cardc，2026-11-18）

給之後的 `desktop/reel/card_render.js` 直接載入。設計：`knowledge/字卡系統_設計評估_2026-11-18.md` §2、§8。
畫法對照：`內部原型檔`（Canvas 原型，讀這裡的檔案畫出 `內部原型截圖`）。
內容由 `內部原型檔` 產生（改樣板＝改產生器再跑一次，或直接改 JSON）。驗證：`python -I tests/test_card_content.py`。

## 檔案
| 檔案 | 內容 |
|---|---|
| `<cat>.json` ×7 | badge 徽章／glass 玻璃框／bubble 氣泡／plain 純文字／caption 字幕條與貼紙／neon 霓虹／effect 特效。`{v:2, cat, name_key, templates:[…]}` |
| `text_styles.json` | 10 種文字樣式 `ts:*`（主標＋副標各一串 fx） |
| `strings.zh-TW.json` | 所有名稱、欄位標籤、範例文字（規則 19；之後併入 `locales/zh-TW.json`） |
| `../card_assets/shapes.json` | 形狀參數表（23 種，其中 12 種 tier=a12） |
| `../card_assets/stickers/` | 41 個貼圖 SVG＋`index.json` |
| `../card_assets/textures/` | 3 張灰階 PNG（筆刷、紙紋、撕邊）＋`index.json`（含三段切切點） |
| `../card_assets/LICENSES.md` | 逐檔來源與授權 |

## 樣板 schema
```jsonc
{ "key": "badge_challenge",            // 舊 16 組 preset 的 key 不變（title、variety…，legacy:true，另附原 v1 style）
  "name_key": "tpl.badge_challenge.name", "cat": "badge", "v": 2,
  "fields": [{ "key": "title", "label_key": "card.f.title", "max": 8, "sample_key": "tpl.badge_challenge.title" },
             { "key": "sub",   "label_key": "card.f.sub",   "max": 16, "sample_key": "tpl.badge_challenge.sub" }],
  "palettes": [["#FFB21A", "#C81E1E", "#1A1208"], …],   // 第一組＝預設；任何 paint 寫 "$pN" 指向目前這組
  "stack": { "items": ["title", "sub"], "gap": 16, "align": "center", "y": 0 },   // 文字由上往下疊、整塊垂直置中
  "layers": [ … ],                       // 由下往上畫
  "fx": { "in": "pop", "loop": "none", "out": "fade" },  // 進出場（沿用現有 fx.in/out）
  "refs": ["r1:1,1", "r2:17", "r1:6,3~"],  // 覆蓋參考圖哪幾格（r1＝ref100 列,欄；r2＝ref2 序號；~＝近似）。渲染器不用
  "_note": "…" }                         // _ 開頭＝開發註解，渲染器忽略、可以有中文
```
座標：字卡中心為原點、1080 寬基準 px（跟現有 cards.json x／y 同一套）。

### 圖層
| type | 欄位 |
|---|---|
| `text` | `id, field, font`（core/fonts.json id）`, size, track`（px）`, upper?, x?, y?`（在 stack 裡是額外位移）`, skew?`（度，負＝往右斜）`, rot?`（度）`, alpha?, fx[] 或 style:"ts:*"`（兩者都有＝fx 優先） |
| `shape` | `id, shape`（shapes.json key）`, p{}`（形狀參數，夾值見 shapes.json）`, fx[]`（只用 fill／stroke／shadow／glow／inner）；尺寸三選一：`fit{to:[文字圖層id], pad:[x,y], min?:[w,h], fixed?:[w,h|null]}`（以文字撐開；`x/y` 為額外位移）、`box{to, rect:[x,y,w,h]（0–1 比例）, px?:[dx,dy,dw,dh]}`（相對另一圖層）、`w,h,x,y`；另有 `roles{back,shade,panel,line,pN}`（非本體部件的顏色）、`inline{inset,lw,paint}`（內縮框線）、`mask{src:"b:tex/brush"}`（遮罩×填色，三段切）、`tex{src:"b:tex/paper"|"gen:grid"|"gen:noise", blend, alpha}`（裁在本體內）、`gloss`（上半光澤）、`rot?, alpha?` |
| `sticker` | `id, src:"b:<貼圖id>", size`（寬＝高，1080 基準 px）`, anchor{to:圖層id, at:[0–1,0–1], d?:[dx,dy]}, rot?, colors?{c, c2}, alpha?` |

所有圖層可加 `on:false`（暫時隱藏）。

### fx（由下往上）
`fill{paint, alpha?}`、`stroke{w, paint, pos:outside|inside|center, alpha?}`（多個 outside 由內往外疊）、`shadow{kind:soft|hard|long, dx, dy, blur, len, angle, paint, alpha}`、`glow{mode:outer|inner, r, paint, strength}`、`inner{dx,dy,blur,paint,alpha}`、`bevel{d,blur,hi,lo}`、`chroma{dx,dy,a,b}`、`plate{pad,r,skew,paint,alpha}`（後三種只給文字）。
paint：`#hex`、`rgba()`、`$pN`、`{linear:[角度,[[位置,色]…]]}`、`{pattern:dots|stripes, fg, bg, size}`。
陰影／外發光的外形＝本體（或字）＋所有外描邊。

### 舊 v1 → v2（migrate_v1，plain.json 的 16 組）
`color/color2 → fill`（color2＝硬切線性漸層近似 Pillow 的斜切雙色）、`bw/bc → stroke outside`、`shadow soft → shadow hard (fs×0.06, 黑 50%)`、`shadow 3d → shadow long (63°, fs×0.07×1.118, bc)`、`box → rect 圖層 (pad fs×0.35+bw / fs×0.12+bw, r=radius, alpha=box_alpha)`。原 v1 style 原樣放在 `v1` 欄位備查。
