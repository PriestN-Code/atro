#!/bin/bash
# imp90 夾具：混雜素材資料夾（給 EDITDESK_TEST_MIXED；main.js imp90Test／mm91 測試用）。用法：imp90_fixture.sh <要產生的目錄>
# 訪談模式 19 列：影片 7（A7S_wide／C0001／C0002／IMG_9001 直式手機／intro／test_clip／片尾_final_1080p）＋Rec 6（Track1／Track2／Track3 靜音／MIX／beep 太短／Track9-USB 1 Chat）＋multi/X32_6ch.wav（6 聲道＝6 列，2～5 靜音）
set -e
D="${1:?用法：imp90_fixture.sh <目錄>}"; FF="${FFMPEG:-ffmpeg}"
mkdir -p "$D/Rec" "$D/multi"
q() { "$FF" -v error -y -nostdin "$@"; }
vid() { # 檔名 寬x高 秒 音頻率（有現場音）
  q -f lavfi -i "color=c=$5:s=$2:r=24:d=$3" -f lavfi -i "sine=f=$4:r=48000:d=$3" -c:v libx264 -preset ultrafast -pix_fmt yuv420p -c:a aac -b:a 48k -shortest "$D/$1"; }
vid A7S_wide.mp4 640x360 40 220 blue
vid C0001.mp4 640x360 40 330 green
vid C0002.mp4 640x360 38 440 orange
vid IMG_9001.mp4 360x640 12 550 red
vid intro.mp4 640x360 4 660 gray
vid test_clip.mp4 640x360 3 770 purple
vid 片尾_final_1080p.mp4 640x360 40 880 teal
tone() { q -f lavfi -i "sine=f=$2:r=48000:d=$3" -af "volume=0.3" -c:a pcm_s16le "$D/$1"; }
tone Rec/Track1.wav 300 40
tone Rec/Track2.wav 500 40
q -f lavfi -i "anullsrc=r=48000:cl=mono" -t 40 -c:a pcm_s16le "$D/Rec/Track3.wav"
q -f lavfi -i "sine=f=300:r=48000:d=40" -f lavfi -i "sine=f=500:r=48000:d=40" -filter_complex "[0:a][1:a]amix=inputs=2:normalize=0,volume=0.3[a]" -map "[a]" -c:a pcm_s16le "$D/Rec/MIX.wav"
tone Rec/beep.wav 1000 1
tone "Rec/Track9-USB 1 Chat.wav" 700 40
q -f lavfi -i "sine=f=300:r=48000:d=40" -f lavfi -i "sine=f=500:r=48000:d=40" -f lavfi -i "anullsrc=r=48000:cl=mono" -f lavfi -i "anullsrc=r=48000:cl=mono" -f lavfi -i "anullsrc=r=48000:cl=mono" -f lavfi -i "anullsrc=r=48000:cl=mono" \
  -filter_complex "[0:a]volume=0.3[a0];[1:a]volume=0.3[a1];[a0][a1][2:a][3:a][4:a][5:a]amerge=inputs=6[a]" -map "[a]" -t 40 -c:a pcm_s16le "$D/multi/X32_6ch.wav"
echo "ok $D"
