# 字卡內建素材來源與授權（2026-11-18，cardc）

**全部是 Kacha 自繪／程式產生，沒有使用任何外部圖庫或 icon 集，也沒有描參考圖**（參考圖 `內部開發報告`、`ref2.jpg` 是 AI 生成的風格參考，只看構圖與屬性，不取用像素或路徑）。
著作權屬 Atro（神父），隨軟體散布，不需另附第三方授權。產生器：`內部原型檔/`。

| 檔案 | 來源 | 授權 | 備註 |
|---|---|---|---|
| `stickers/*.svg`（41 個） | Kacha 自繪（手寫 SVG path／程式計算的幾何形） | Kacha 自有 | 起點是 `內部原型檔` 的原型 path（同樣自繪）；不含文字（規則 19） |
| `stickers/thumb.svg` 讚手勢 | 自繪 | Kacha 自有 | 通用手勢；刻意不做成 Facebook 藍框讚、不放平台配色 |
| `stickers/camera.svg` 相機 | 自繪 | Kacha 自有 | 單眼相機剪影（頂部凸起＋鏡頭＋閃光窗），刻意不做 Instagram 的圓角方框＋圓＋點、不用漸層 |
| `stickers/play.svg` 播放鍵 | 自繪 | Kacha 自有 | 圓環＋三角，不做 YouTube 紅色圓角矩形 |
| `stickers/monster_horn.svg`、`monster_blob.svg` | 自繪原創角色 | Kacha 自有 | 避開既有 IP 輪廓（單眼綠怪物、小精靈遊戲的裙擺幽靈等）；正式版建議請插畫師買斷一組 |
| `textures/brush.png` | 程式產生（`gen_textures.py`，亂數種子 4） | Kacha 自有 | 之後可換成自己掃描的毛筆刷痕（設計 §8.6） |
| `textures/paper.png` | 程式產生（週期值雜訊＋纖維） | Kacha 自有 | |
| `textures/torn.png` | 程式產生（週期值雜訊） | Kacha 自有 | |
| `shapes.json`、`../card_templates/*.json` | Kacha 自寫參數 | Kacha 自有 | 樣板引用的字型授權見 `runtime/fonts/licenses/`（OFL 1.1／Apache 2.0） |

## 若之後要補外部 icon
只用 MIT／ISC／CC0／Apache 2.0：Tabler Icons（MIT）、Lucide（ISC）、Phosphor（MIT）、Microsoft Fluent Emoji（MIT）、Noto Emoji 圖檔（Apache 2.0）。
每加一個檔就在上表加一列（來源網址、版本、授權），並把授權全文放 `core/card_assets/licenses/`。
不要用：Twemoji（CC BY，要掛名）、OpenMoji（CC BY-SA，會傳染）、Simple Icons／Font Awesome Brands（圖檔授權≠商標授權）、Freepik／Vecteezy／Brusheezy 類「免費素材」。
