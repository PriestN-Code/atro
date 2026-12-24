#!/bin/bash
# stop91 夾具：檔名誤判陷阱＋不支援／壞檔（給 tests/test_stop91.py、main.js stop91Test／imp90 段用）。用法：stop91_fixture.sh <要產生的目錄>
# 訪談模式預期：
#   影片：cam_right.mp4／night.mp4／A001_4K.mov／finalist_interview.mp4（四支同場 40 秒；A001_4K＝攝影機原始檔命名，都不能被當輸出檔、也不能被當「全景」→ 全景是長度最長那支且信心低）、
#         output_final.mp4（20 秒、檔名像輸出檔 → 不使用、標黃）、intro.mp4（片頭）
#   音檔：Microphone 1.wav／SoundDevices_001.wav／iPad.wav（三個講話者，都不能被當非麥克風）、USB 1 Chat.wav（像 USB 軌、但錄到聲音 → 不使用、信心 0.5 標黃）
#   不支援（不進列表，視窗底部紅字）：shot.braw／clip.r3d／360.insv／old.avi（內容隨便）＋broken.mp4（壞檔）
set -e
D="${1:?用法：stop91_fixture.sh <目錄>}"; FF="${FFMPEG:-ffmpeg}"
mkdir -p "$D"
q() { "$FF" -v error -y -nostdin "$@"; }
vid() { # 檔名 寬x高 秒 音頻率 顏色
  q -f lavfi -i "color=c=$5:s=$2:r=24:d=$3" -f lavfi -i "sine=f=$4:r=48000:d=$3" -c:v libx264 -preset ultrafast -pix_fmt yuv420p -c:a aac -b:a 48k -shortest "$D/$1"; }
vid cam_right.mp4 640x360 40 220 blue
vid night.mp4 640x360 39 330 green
vid A001_4K.mov 640x360 40 440 orange
vid finalist_interview.mp4 640x360 38 550 teal
vid output_final.mp4 640x360 20 660 gray
vid intro.mp4 640x360 4 770 purple
tone() { q -f lavfi -i "sine=f=$2:r=48000:d=$3" -af "volume=0.3" -c:a pcm_s16le "$D/$1"; }
tone "Microphone 1.wav" 300 40
tone SoundDevices_001.wav 500 40
tone iPad.wav 700 40
tone "USB 1 Chat.wav" 900 40
for f in shot.braw clip.r3d 360.insv old.avi; do head -c 4096 /dev/urandom > "$D/$f"; done
head -c 8192 /dev/urandom > "$D/broken.mp4"
echo "ok $D"
