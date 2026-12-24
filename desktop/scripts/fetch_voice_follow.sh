#!/bin/bash
# 取得「跟著我講」語音元件 → runtime/voice_follow（不進 git；打包前跑一次）。版本與 sha256 記在 desktop/build/voice_follow.json。
# 內容：node_modules/sherpa-onnx-node＋darwin-arm64／win-x64 兩個平台套件（electron-builder 打包時依平台濾掉另一個），模型資料夾 small-ctc-zh-int8。
set -euo pipefail
cd "$(dirname "$0")/../.."
DEST="runtime/voice_follow"; VER="2.0.3"
MODEL="sherpa-onnx-streaming-zipformer-small-ctc-zh-int8-2025-04-01"
SHA="$(python3 -c "import json;print(json.load(open('desktop/build/voice_follow.json'))['model']['sha256'])")"
mkdir -p "$DEST"; cd "$DEST"
[ -f package.json ] || echo '{"name":"voice_follow","private":true}' > package.json
npm install --no-save --no-audit --no-fund --force --ignore-scripts \
  "sherpa-onnx-node@$VER" "sherpa-onnx-darwin-arm64@$VER" "sherpa-onnx-win-x64@$VER"
if [ ! -f "$MODEL/model.int8.onnx" ]; then
  curl -fL -o "$MODEL.tar.bz2" "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/$MODEL.tar.bz2"
  [ "$(shasum -a 256 "$MODEL.tar.bz2" | cut -d' ' -f1)" = "$SHA" ] || { echo "模型 sha256 不符"; rm -f "$MODEL.tar.bz2"; exit 1; }
  tar xjf "$MODEL.tar.bz2" && rm -f "$MODEL.tar.bz2"
fi
rm -f package.json package-lock.json
echo "voice_follow OK：$(du -sh . | cut -f1)"
