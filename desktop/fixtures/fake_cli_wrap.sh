#!/bin/sh
# N2 親友版測試：假安裝器／登入包裝（EDITDESK_TEST_CLI_WRAP，配暫存 HOME，不連網、不真的安裝或登入）
#   參數含官方安裝器網址 → 把假 CLI（fake_claude.js／fake_codex.js）的啟動小腳本寫到 $HOME/.local/bin/<cli>（FAKE_NODE＝Electron 執行檔，用 ELECTRON_RUN_AS_NODE 跑）
#   其他（登入指令）→ 照原樣執行
case "$*" in
  *claude.ai/install*) cli=claude ;;
  *chatgpt.com/codex/install*) cli=codex ;;
  *) exec "$@" ;;
esac
# aiboard：$HOME/.fake_install_fail 存在＝模擬安裝失敗（印出檔案內容當錯誤訊息、結束碼 1），測失敗白話原因
if [ -f "$HOME/.fake_install_fail" ]; then cat "$HOME/.fake_install_fail"; printf '\n'; sleep 1; exit 1; fi
d="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$HOME/.local/bin"
printf '#!/bin/sh\nELECTRON_RUN_AS_NODE=1 exec "%s" "%s" "$@"\n' "${FAKE_NODE:-node}" "$d/fake_$cli.js" > "$HOME/.local/bin/$cli"
chmod +x "$HOME/.local/bin/$cli"
echo "fake installer: $cli -> $HOME/.local/bin/$cli"
sleep 1
exit 0
