#!/bin/bash
# flow92 夾具（flow90_report §3.6）：F1 標準／F2 關鍵字陷阱／F3 poly／F7 不支援／F8 深層卡片＋代理檔／F11 拖檔（50 個無關檔）／F12 版面不符（長片＋分軌 vs 手機直式短片）。
# 用法：flow92_fixture.sh <要產生的目錄>（Mac／Windows Git Bash 都能跑；需要 ffmpeg，FFMPEG 環境變數可指定）。每組一個子資料夾，檔案都很小。給 tests/test_flow92.py 用。
set -e
D="${1:?用法：flow92_fixture.sh <目錄>}"; FF="${FFMPEG:-ffmpeg}"
mkdir -p "$D"
q() { "$FF" -v error -y -nostdin "$@"; }
vid() { # 路徑 寬x高 秒 音頻率 顏色
  q -f lavfi -i "color=c=$5:s=$2:r=10:d=$3" -f lavfi -i "sine=f=$4:r=48000:d=$3" -c:v libx264 -preset ultrafast -pix_fmt yuv420p -c:a aac -b:a 32k -shortest "$1"; }
tone() { # 路徑 頻率 秒
  q -f lavfi -i "sine=f=$2:r=48000:d=$3" -af "volume=0.3" -c:a pcm_s16le "$1"; }
mixwav() { # 路徑 秒（兩個音頻疊起來＝總混音）
  q -f lavfi -i "sine=f=300:r=48000:d=$2" -f lavfi -i "sine=f=500:r=48000:d=$2" -filter_complex "amix=inputs=2:normalize=0,volume=0.4" -c:a pcm_s16le "$1"; }

# F1 標準：全景＋2 特寫＋A／B 分軌＋Mix（全部該是高信心）
mkdir -p "$D/F1"
vid "$D/F1/wide.mp4" 320x180 40 220 blue; vid "$D/F1/close_a.mp4" 320x180 40 330 green; vid "$D/F1/close_b.mp4" 320x180 40 440 orange
tone "$D/F1/A.wav" 300 40; tone "$D/F1/B.wav" 500 40; mixwav "$D/F1/Mix.wav" 40

# F2 關鍵字陷阱：cam_right／night_A／A001_4K／Microphone 1 都不能被誤判
mkdir -p "$D/F2"
vid "$D/F2/cam_right.mp4" 320x180 40 220 blue; vid "$D/F2/night_A.mp4" 320x180 39 330 green; vid "$D/F2/A001_4K.mov" 320x180 40 440 orange
tone "$D/F2/Microphone 1.wav" 300 40; tone "$D/F2/Microphone 2.wav" 500 40; mixwav "$D/F2/Mix.wav" 40

# F3 poly：8 聲道（ch0／ch1＝兩人混音 L／R、ch2／ch3 各一人、ch4–7 沒插麥）＋全景
mkdir -p "$D/F3"
vid "$D/F3/wide.mp4" 320x180 40 220 blue
q -f lavfi -i "sine=f=300:r=48000:d=40" -f lavfi -i "sine=f=500:r=48000:d=40" -f lavfi -i "anullsrc=r=48000:cl=mono" \
  -filter_complex "[0:a]volume=0.3,asplit=2[a][a2];[1:a]volume=0.3,asplit=2[b][b2];[a2][b2]amix=inputs=2:normalize=0[mx];[mx]asplit=2[mL][mR];[2:a]atrim=duration=40,asplit=4[s1][s2][s3][s4];[mL]aformat=channel_layouts=mono[m1];[mR]aformat=channel_layouts=mono[m2];[a]aformat=channel_layouts=mono[c1];[b]aformat=channel_layouts=mono[c2];[s1]aformat=channel_layouts=mono[d1];[s2]aformat=channel_layouts=mono[d2];[s3]aformat=channel_layouts=mono[d3];[s4]aformat=channel_layouts=mono[d4];[m1][m2][c1][c2][d1][d2][d3][d4]amerge=inputs=8[o]" \
  -map "[o]" -c:a pcm_s16le "$D/F3/261120_001.WAV"

# F7 不支援：.braw／.insv（內容隨便）＋一支正常影片
mkdir -p "$D/F7"
vid "$D/F7/ok.mp4" 320x180 20 220 blue
head -c 4096 /dev/urandom > "$D/F7/shot.braw"; head -c 4096 /dev/urandom > "$D/F7/360.insv"

# F8 深層卡片：AVCHD／XAVC 卡的結構（超過三層也要找到）＋代理檔（SUB／LRV／proxy）要略過＋超過層數的一般資料夾要略過
mkdir -p "$D/F8/CARD/PRIVATE/AVCHD/BDMV/STREAM" "$D/F8/CARD/PRIVATE/M4ROOT/CLIP" "$D/F8/CARD/PRIVATE/M4ROOT/SUB" "$D/F8/CARD/DCIM/100MSDCF" "$D/F8/CARD2/a/b/c/d/e" "$D/F8/proxy" "$D/F8/Proxy2"
q -f lavfi -i "color=c=blue:s=320x180:r=10:d=8" -f lavfi -i "sine=f=220:r=48000:d=8" -c:v libx264 -preset ultrafast -pix_fmt yuv420p -c:a aac -b:a 32k -shortest -f mpegts "$D/F8/CARD/PRIVATE/AVCHD/BDMV/STREAM/00000.MTS"
vid "$D/F8/CARD/PRIVATE/M4ROOT/CLIP/C0001.MP4" 320x180 8 220 green
vid "$D/F8/CARD/PRIVATE/M4ROOT/SUB/C0001S03.MP4" 160x90 8 220 green
vid "$D/F8/CARD/DCIM/100MSDCF/DSC00001.MP4" 320x180 8 330 orange
vid "$D/F8/CARD2/a/b/c/d/e/too_deep.mp4" 320x180 8 440 gray
vid "$D/F8/proxy/P0001.mp4" 160x90 8 220 green
cp "$D/F8/proxy/P0001.mp4" "$D/F8/GL010001.LRV"
vid "$D/F8/top.mp4" 320x180 8 550 purple

# F11 拖檔：50 個無關檔＋要拖的 2 個（pick_1.mp4、pick_2.mp4）
mkdir -p "$D/F11"
vid "$D/F11/pick_1.mp4" 320x180 6 220 blue; cp "$D/F11/pick_1.mp4" "$D/F11/pick_2.mp4"
for i in $(seq -w 1 50); do cp "$D/F11/pick_1.mp4" "$D/F11/other_$i.mp4"; done

# F12 版面不符：talk_like＝多機長片＋分軌（在短片版面打開要提示切訪談）；reel_like＝多支手機直式短片（在訪談版面打開要提示切短片）
mkdir -p "$D/F12/talk_like" "$D/F12/reel_like"
vid "$D/F12/talk_like/wide.mp4" 320x180 40 220 blue; vid "$D/F12/talk_like/close_a.mp4" 320x180 40 330 green; vid "$D/F12/talk_like/close_b.mp4" 320x180 40 440 orange
tone "$D/F12/talk_like/A.wav" 300 40; tone "$D/F12/talk_like/B.wav" 500 40; mixwav "$D/F12/talk_like/Mix.wav" 40
for i in 1 2 3 4; do vid "$D/F12/reel_like/clip_$i.mp4" 180x320 6 $((200 + i * 100)) red; done
echo "ok $D"
