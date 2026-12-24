#!/bin/bash
# ses93 夾具（flow90_report §3.6 F5 兩場、F9 多音軌；L13／L15）。
# F5   兩場錄影：A 場（11/10 10:00，40 秒）＋B 場（11/11 14:00，60 秒，最完整＝最長）各有 全景＋特寫＋A／B 分軌＋Mix；wav 用 bext 時間（origination_date／time）、影片用 creation_time。
# F5b  同一場停錄重開：兩支全景（間隔 10 分鐘）＋收音，不算兩場。
# F9   影片多音軌：wide.mp4＝2 條音軌（第 1 條機頂麥 220 Hz 小聲、第 2 條 XLR 440 Hz）＋close.mp4（單音軌）＋Mix.wav。
# F9b  MXF（Sony XAVC／Canon 的每聲道一條 stream）：cam.mxf＝4 條單聲道（機頂麥、XLR1、XLR2、沒插）＋wide.mp4。
# 用法：ses93_fixture.sh <目錄>（需要 ffmpeg，FFMPEG 環境變數可指定）。
set -e
D="${1:?用法：ses93_fixture.sh <目錄>}"; FF="${FFMPEG:-ffmpeg}"
mkdir -p "$D"
q() { "$FF" -v error -y -nostdin "$@"; }
vid() { # 路徑 寬x高 秒 音頻率 顏色 creation_time
  q -f lavfi -i "color=c=$5:s=$2:r=10:d=$3" -f lavfi -i "sine=f=$4:r=48000:d=$3" -c:v libx264 -preset ultrafast -pix_fmt yuv420p -c:a aac -b:a 32k -shortest -metadata "creation_time=$6" "$1"; }
tone() { # 路徑 頻率 秒 日期 時間（bext）
  q -f lavfi -i "sine=f=$2:r=48000:d=$3" -af "volume=0.3" -c:a pcm_s16le -write_bext 1 -metadata "origination_date=$4" -metadata "origination_time=$5" "$1"; }
mixwav() { # 路徑 秒 日期 時間
  q -f lavfi -i "sine=f=300:r=48000:d=$2" -f lavfi -i "sine=f=500:r=48000:d=$2" -filter_complex "amix=inputs=2:normalize=0,volume=0.4" -c:a pcm_s16le -write_bext 1 -metadata "origination_date=$3" -metadata "origination_time=$4" "$1"; }

# F5 兩場（本機時間，不帶時區：ffmpeg 寫的 creation_time 當本機）
mkdir -p "$D/F5/ep1" "$D/F5/ep2"
vid "$D/F5/ep1/wide.mp4" 320x180 40 220 blue "2026-11-10 10:00:00"; vid "$D/F5/ep1/close_a.mp4" 320x180 40 330 green "2026-11-10 10:00:05"
tone "$D/F5/ep1/A.wav" 300 40 2026-11-10 10:00:02; tone "$D/F5/ep1/B.wav" 500 40 2026-11-10 10:00:02; mixwav "$D/F5/ep1/Mix.wav" 40 2026-11-10 10:00:02
vid "$D/F5/ep2/wide.mp4" 320x180 60 220 blue "2026-11-11 14:00:00"; vid "$D/F5/ep2/close_a.mp4" 320x180 60 330 green "2026-11-11 14:00:05"
tone "$D/F5/ep2/A.wav" 300 60 2026-11-11 14:00:02; tone "$D/F5/ep2/B.wav" 500 60 2026-11-11 14:00:02; mixwav "$D/F5/ep2/Mix.wav" 60 2026-11-11 14:00:02

# F5b 同一場停錄重開（全景 10:00 起 40 秒、10:10 又開 40 秒；中間不到 30 分鐘）
mkdir -p "$D/F5b"
vid "$D/F5b/wide_1.mp4" 320x180 40 220 blue "2026-11-10 10:00:00"; vid "$D/F5b/wide_2.mp4" 320x180 40 220 blue "2026-11-10 10:10:00"
tone "$D/F5b/A.wav" 300 40 2026-11-10 10:00:02; mixwav "$D/F5b/Mix.wav" 40 2026-11-10 10:00:02

# F9 影片多音軌
mkdir -p "$D/F9"
q -f lavfi -i "color=c=blue:s=320x180:r=10:d=40" -f lavfi -i "sine=f=220:r=48000:d=40" -f lavfi -i "sine=f=440:r=48000:d=40" -filter_complex "[1:a]volume=0.5[m1];[2:a]volume=3[m2]" \
  -map 0:v -map "[m1]" -map "[m2]" -c:v libx264 -preset ultrafast -pix_fmt yuv420p -c:a aac -b:a 32k "$D/F9/wide.mp4"
vid "$D/F9/close.mp4" 320x180 40 330 green "2026-11-10 10:00:00"; mixwav "$D/F9/Mix.wav" 40 2026-11-10 10:00:00

# F9b MXF：每聲道一條 stream（mpeg2＋pcm_s24le）
mkdir -p "$D/F9b"
q -f lavfi -i "color=c=blue:s=320x180:r=25:d=20" -f lavfi -i "sine=f=220:r=48000:d=20" -f lavfi -i "sine=f=440:r=48000:d=20" -f lavfi -i "sine=f=660:r=48000:d=20" -f lavfi -i "anullsrc=r=48000:cl=mono" \
  -filter_complex "[1:a]volume=0.5[a1];[2:a]volume=3[a2];[3:a]volume=3[a3];[4:a]atrim=duration=20[a4]" -map 0:v -map "[a1]" -map "[a2]" -map "[a3]" -map "[a4]" -c:v mpeg2video -c:a pcm_s24le -f mxf "$D/F9b/cam.mxf"
vid "$D/F9b/wide.mp4" 320x180 20 220 gray "2026-11-10 10:00:00"
echo "ok $D"
