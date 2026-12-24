#!/bin/bash
# st105 #5 重現：已有專案、刪掉 talk/transcript_*.json 後跑字幕步驟，應印「請先跑逐字稿」並 failed（修前＝Python traceback）
# 用法：repro_captions_no_transcript.sh <專案複本>（會刪該複本的逐字稿，別對真專案跑）
P="${1:?專案複本}"; rm -f "$P"/talk/transcript_*.json
python3 -I "$(dirname "$0")/../../core/run_pipeline.py" --project "$P" --only captions | tail -2
python3 -I "$(dirname "$0")/../../core/run_pipeline.py" --project "$P" --list | grep 字幕 | head -1
