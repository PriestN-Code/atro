#!/bin/bash
# K1「打包檢查 7 項」可重跑腳本（計畫 §K1）。唯讀：dmg 以 -readonly 掛到暫存點，跑完一定卸載，不改 dmg、不動 /Applications。
# 用法：tools/release/k1_check.sh <dmg 路徑> [--version X.Y.Z] [--allinone|--regular] [--keep-log 檔案]
#   --version  期望版號（預設讀 desktop/package.json）；dmg 檔名含 allinone 自動視為全包版
# 結束碼：0＝全過（可有警告）、1＝有 FAIL、2＝用法／掛載錯誤
# 七項：1 版號三處一致　2 ad-hoc 簽章　3 dmg 可掛載　4 靜態掃描（不指向 /opt/homebrew 或工作區）
#       5 內附 ffmpeg／Python／atro-alg 單獨跑得動　6 不該出貨的檔　7 SHA-256（只印）
# 「空 HOME 開得到起始畫面」要開 App，不在本腳本（dmg 唯讀掛載不啟動 App；由 K1 的 UI 測試另跑）。
set -u
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
DMG=""; WANT=""; MODE=""
while [ $# -gt 0 ]; do case "$1" in
  --version) WANT="$2"; shift 2;; --allinone) MODE=all; shift;; --regular) MODE=reg; shift;;
  -h|--help) sed -n 2,9p "$0"; exit 0;; *) DMG="$1"; shift;; esac; done
[ -f "$DMG" ] || { echo "用法：$0 <dmg 路徑> [--version X.Y.Z] [--allinone|--regular]"; exit 2; }
DMG="$(cd "$(dirname "$DMG")" && pwd)/$(basename "$DMG")"
[ -n "$WANT" ] || WANT="$(sed -n 's/^ *"version": *"\(.*\)".*/\1/p' "$ROOT/desktop/package.json" | head -1)"
[ -n "$MODE" ] || { case "$(basename "$DMG")" in *allinone*) MODE=all;; *) MODE=reg;; esac; }
NF=0; NW=0; NP=0
pass() { NP=$((NP+1)); echo "  ✓ $*"; }
warn() { NW=$((NW+1)); echo "  △ 警告：$*"; }
fail() { NF=$((NF+1)); echo "  ✗ 失敗：$*"; }
info() { echo "    · $*"; }

TMP="$(mktemp -d "${TMPDIR:-/tmp}/k1.XXXXXX")"; MNT="$TMP/mnt"; mkdir -p "$MNT" "$TMP/home"
cleanup() {
  cd / || true
  if mount | grep -q " on .*$(basename "$TMP")/mnt "; then
    for i in 1 2 3; do hdiutil detach "$MNT" -quiet >/dev/null 2>&1 && break; sleep 1; done
    mount | grep -q " on .*$(basename "$TMP")/mnt " && hdiutil detach "$MNT" -force -quiet >/dev/null 2>&1
  fi
  # 還掛著就絕不 rm -rf（避免誤刪掛載內容）；只留暫存夾並提醒
  if mount | grep -q " on .*$(basename "$TMP")/mnt "; then echo "⚠ 卸載失敗，請手動：hdiutil detach -force ${MNT}（暫存夾 $TMP 保留）"; else rm -rf "$TMP"; fi
}
trap cleanup EXIT INT TERM
echo "K1 打包檢查：$(basename "$DMG")（$([ $MODE = all ] && echo 全包版 || echo 一般版)；期望版號 ${WANT}）"

echo "[3] dmg 可掛載（唯讀）"
if hdiutil attach -readonly -nobrowse -noverify -noautoopen -mountpoint "$MNT" "$DMG" >/dev/null 2>&1; then pass "hdiutil attach -readonly 成功"; else fail "dmg 掛不起來"; echo "結果：失敗 1"; exit 2; fi
APP="$(ls -d "$MNT"/*.app 2>/dev/null | head -1)"
[ -n "$APP" ] || { fail "dmg 裡找不到 .app"; exit 1; }
RES="$APP/Contents/Resources"
[ -L "$MNT/Applications" ] && pass "有 Applications 捷徑" || warn "dmg 沒有 Applications 捷徑"

echo "[1] 版號三處一致（檔名／Info.plist／app.asar 內 package.json，且＝期望版號）"
V_NAME="$(basename "$DMG" | sed -n 's/^Atro-\([0-9][0-9.]*\(-[0-9]*\)\{0,1\}\)\(-allinone\)\{0,1\}-mac.*/\1/p')"
V_PLIST="$(/usr/libexec/PlistBuddy -c 'Print CFBundleShortVersionString' "$APP/Contents/Info.plist" 2>/dev/null)"
V_ASAR="$(python3 -I - "$RES/app.asar" <<'PY' 2>/dev/null
import sys,struct,json
f=open(sys.argv[1],'rb'); d=f.read(16)
hs=struct.unpack('<I',d[12:16])[0]; base=8+struct.unpack('<I',d[4:8])[0]
h=json.loads(f.read(hs)); e=h['files']['package.json']; f.seek(base+int(e['offset'])); print(json.loads(f.read(e['size']))['version'])
PY
)"
info "檔名 ${V_NAME:-（讀不到）}／Info.plist ${V_PLIST:-（讀不到）}／asar ${V_ASAR:-（讀不到）}／期望 ${WANT}"
if [ -n "$V_PLIST" ] && [ "$V_NAME" = "$V_PLIST" ] && [ "$V_PLIST" = "$V_ASAR" ]; then pass "三處一致"; else fail "三處不一致或讀不到"; fi
[ "$V_PLIST" = "$WANT" ] && pass "＝期望版號 ${WANT}" || fail "版號 $V_PLIST ≠ 期望 ${WANT}"
WSV="$(sed -n 's/.*"version": *"\([^"]*\)".*/\1/p' "$RES/workspace/version.json" 2>/dev/null | head -1)"
[ -z "$WSV" ] || { [ "$WSV" = "$V_PLIST" ] && pass "workspace/version.json 也是 $WSV" || warn "workspace/version.json=${WSV}（首次啟動會由 main.js 重寫，僅參考）"; }

echo "[2] ad-hoc 簽章"
SIG="$(codesign -dv "$APP" 2>&1)"
echo "$SIG" | grep -q "Signature=adhoc" && pass "Signature=adhoc" || fail "不是 ad-hoc 簽章：$(echo "$SIG" | grep -i 'signature\|authority' | head -2 | tr '\n' ' ')"
if codesign --verify --deep --strict "$APP" 2>"$TMP/cs.err"; then pass "codesign --verify --deep --strict 通過"; else fail "簽章驗證失敗：$(head -2 "$TMP/cs.err" | tr '\n' ' ')"; fi
echo "$SIG" | grep -q "Identifier=tw.atro.app" && pass "Identifier=tw.atro.app" || warn "Identifier 不是 tw.atro.app"

echo "[4] 靜態掃描：不得指向 /opt/homebrew、/usr/local、工作區"
# 4a Mach-O 連結（otool -L）與 rpath：外部相依一律失敗（系統 /usr/lib、/System 以外）
BAD=0; NM=0
while IFS= read -r f; do
  file -b "$f" 2>/dev/null | grep -q "Mach-O" || continue
  NM=$((NM+1))
  L="$(otool -L "$f" 2>/dev/null | tail -n +2 | awk '{print $1}' | grep -E '^(/opt/homebrew|/usr/local|/Users/|/opt/local|/Volumes/)' )"
  R="$(otool -l "$f" 2>/dev/null | awk '/LC_RPATH/{r=1} r&&/ path /{print $2; r=0}' | grep -E '^(/opt/homebrew|/usr/local|/Users/|/opt/local|/Volumes/)')"
  [ -z "$L$R" ] || { BAD=$((BAD+1)); [ $BAD -le 8 ] && info "${f#$APP/}：$(echo "$L $R" | tr '\n' ' ' | cut -c1-120)"; }
done < <(find "$APP" -type f \( -perm -u+x -o -name "*.dylib" -o -name "*.so" -o -name "*.node" \) -not -path "*/Frameworks/Electron Framework.framework/*" 2>/dev/null)
[ $BAD -eq 0 ] && pass "$NM 個 Mach-O 的連結與 rpath 都沒有外部路徑" || fail "$BAD 個 Mach-O 連到外部路徑（見上）"
# 4b 腳本 shebang 與 Python 設定檔（venv／.pth／pyvenv.cfg）
SB="$(grep -rIl --include='*' -E '^#!(/opt/homebrew|/usr/local|/Users/)' "$RES" 2>/dev/null | head -5)"
[ -z "$SB" ] && pass "沒有指向外部的 shebang" || fail "shebang 指向外部：$(echo "$SB" | sed "s#$APP/##" | tr '\n' ' ')"
PC="$(find "$RES" \( -name pyvenv.cfg -o -name "*.pth" \) 2>/dev/null | head -5)"
[ -z "$PC" ] || { H="$(echo "$PC" | xargs grep -lE '/opt/homebrew|/Users/' 2>/dev/null | head -3)"; [ -z "$H" ] && pass "pyvenv.cfg／.pth 沒有外部路徑" || fail "pyvenv.cfg／.pth 指向外部：$(echo "$H" | sed "s#$APP/##" | tr '\n' ' ')"; }
# 4c 工作區／個人路徑（整個 .app，含 asar 與二進位字串）。程式碼類（core／modules／tools.json／.js／.py／asar）：
#    出現 /Users/<人>/（明顯的假名 you／me／a／zz／xxx／username／runner 不算：測試檔與上游 CI 路徑，2026-12-06 rc0pack）、wuling_select/、/wt_*、工作區（Claude工作區）資料夾路徑＝失敗；說明文件（.md／.txt）與二進位（編譯期字串）＝警告
python3 -I - "$APP" <<'PY' > "$TMP/scan4c.txt" 2>&1
import os,re,sys
app=sys.argv[1]
strict=re.compile(rb'/Users/(?!(?:you|me|a|zz|xxx|username|user|name|runner)/)[A-Za-z0-9_.-]+/|wuling_select[/\\]|/wt_[A-Za-z0-9]+|Claude\xe5\xb7\xa5\xe4\xbd\x9c\xe5\x8d\x80[/\\]')
code_ext=('.py','.js','.json','.html','.css','.lua','.sh','.asar','.plist')
for dp,dn,fn in os.walk(app):
    if 'Electron Framework.framework' in dp: continue
    for f in fn:
        fp=os.path.join(dp,f)
        if os.path.islink(fp) or not os.path.isfile(fp): continue
        try:
            sz=os.path.getsize(fp)
            if sz>400*1024*1024: continue
            d=open(fp,'rb').read()
        except Exception: continue
        m=strict.search(d)
        if not m: continue
        rel=os.path.relpath(fp,app); ctx=d[max(0,m.start()-12):m.end()+30].decode('utf8','replace').replace('\n',' ')[:70]
        lvl='FAIL' if f.lower().endswith(code_ext) or f=='tools.json' else 'WARN'
        print(lvl+'\t'+rel+'\t'+ctx)
PY
if [ -s "$TMP/scan4c.txt" ]; then
  while IFS=$'\t' read -r lvl rel ctx; do
    if [ "$lvl" = FAIL ]; then fail "程式碼含個人／工作區路徑：${rel}　「${ctx}」"; else warn "文件或二進位含個人／工作區路徑（多為說明文字或編譯期殘留）：${rel}　「${ctx}」"; fi
  done < "$TMP/scan4c.txt"
else pass "沒有任何檔含工作區或個人路徑"; fi
# 4d /opt/homebrew 字串：程式碼裡的「找不到內附時退回」候選路徑屬設計（K8 的洞），只計數不當失敗
HB="$(LC_ALL=C grep -rlaE '/opt/homebrew' "$APP" 2>/dev/null | sed "s#$APP/##")"
if [ -n "$HB" ]; then
  info "含 /opt/homebrew 字串的檔 $(echo "$HB" | wc -l | tr -d ' ') 個（多為 tools.json／core 的退回候選路徑；以下非 workspace／asar／mon_vsync 說明檔者列出）"
  echo "$HB" | grep -vE '^Contents/Resources/(workspace/|app\.asar)|BUNDLED_DEPS|VERSIONS\.json|\.dylib$' | head -8 | while IFS= read -r l; do info "  $l"; done
  [ "$MODE" = all ] && warn "全包版仍有 /opt/homebrew 字串（確認只是退回候選：沒裝 Homebrew 的機器不會走到）"
fi

echo "[5] 內附 ffmpeg／Python／atro-alg 單獨跑（env -i、空 HOME、PATH 只有系統）"
RUN() { env -i HOME="$TMP/home" PATH=/usr/bin:/bin PYTHONDONTWRITEBYTECODE=1 "$@"; }
ALG="$RES/alg/atro-alg"
if [ -x "$ALG" ]; then
  J="$(RUN "$ALG" version 2>"$TMP/alg.err")"
  if [ -n "$J" ]; then
    N="$(printf '%s' "$J" | python3 -I -c 'import json,sys; d=json.load(sys.stdin); print(d["version"], len(d["commands"]))' 2>/dev/null)"
    [ -n "$N" ] && pass "atro-alg version 回應（版本／指令數：${N}）；$(file -b "$ALG" | grep -o arm64 | head -1)" || fail "atro-alg 有輸出但不是預期 JSON"
  else fail "atro-alg 跑不起來：$(head -2 "$TMP/alg.err" | tr '\n' ' ')"; fi
else fail "沒有 Resources/alg/atro-alg（打包前沒跑 stage_alg？）"; fi
[ -s "$RES/alg/LICENSE-atro-alg" ] && pass "atro-alg 旁有 LICENSE-atro-alg" || fail "Resources/alg 沒有 LICENSE-atro-alg（atro-alg 專屬條款）"
BD="$RES/bundle"
if [ -d "$BD" ] && { [ "$MODE" = all ] || [ -e "$BD/python" ] || [ -e "$BD/bin" ]; }; then   # 一般版的 bundle/ 只有 llama（C4-2）：沒有 ffmpeg／python 屬正常
  FF="$(find "$BD" -type f -name ffmpeg -perm -u+x 2>/dev/null | head -1)"; FP="$(find "$BD" -type f -name ffprobe -perm -u+x 2>/dev/null | head -1)"
  if [ -n "$FF" ]; then RUN "$FF" -version 2>&1 | head -1 | grep -q "ffmpeg version" && pass "內附 ffmpeg 跑得動（$(RUN "$FF" -version 2>&1 | head -1 | cut -c1-40)）" || fail "內附 ffmpeg 跑不動"
    RUN "$FF" -hide_banner -f lavfi -i testsrc=d=0.2:s=64x64 -f null - >/dev/null 2>&1 && pass "ffmpeg 真的能轉一段測試畫面" || fail "ffmpeg 轉測試畫面失敗"
  else fail "bundle 裡沒有 ffmpeg"; fi
  [ -n "$FP" ] && { RUN "$FP" -version >/dev/null 2>&1 && pass "內附 ffprobe 跑得動" || fail "內附 ffprobe 跑不動"; } || fail "bundle 裡沒有 ffprobe"
  PY="$BD/python/bin/python3"
  if [ -x "$PY" ]; then
    RUN "$PY" -I -c 'import sys,ssl,sqlite3,json,ctypes; print(sys.version.split()[0])' >"$TMP/py.out" 2>"$TMP/py.err" && pass "內附 Python 跑得動（$(cat "$TMP/py.out")，ssl／sqlite3／ctypes 可載入）" || fail "內附 Python 跑不動：$(head -2 "$TMP/py.err" | tr '\n' ' ')"
    RUN "$PY" -I -c 'import sys; assert not any(p.startswith(("/opt/homebrew","/usr/local","/Users")) for p in sys.path), sys.path' 2>/dev/null && pass "Python sys.path 沒有外部路徑" || fail "Python sys.path 指到外部"
  else fail "bundle 裡沒有 python/bin/python3"; fi
elif [ "$MODE" = all ]; then fail "全包版但沒有 Resources/bundle"
else info "一般版：沒有內附 ffmpeg／Python（Resources/bundle 不存在，依系統／Homebrew；跳過）"; fi

echo "[6] 不該出貨的檔"
EX="$(find "$APP" \( -name .DS_Store -o -name '__pycache__' -o -name '*.pyc' -o -name '.git' -o -name '.gitignore' -o -name '.env' -o -name '.env.*' -o -name '*.pem' -o -name 'id_rsa*' -o -name '*.p12' -o -name '*.log' -o -name '*.jsonl' -o -name '.claude' -o -name 'CLAUDE.md' -o -name 'tools.local.json' -o -name 'settings.local.json' -o -name '*.psd' \) -not -name cacert.pem -not -path '*/Electron Framework.framework/*' 2>/dev/null | sed "s#$APP/##" | head -20)"
[ -z "$EX" ] && pass "沒有 .DS_Store／.pyc／.git／.env／金鑰／log／tools.local.json／CLAUDE.md" || fail "不該出貨的檔：$(echo "$EX" | tr '\n' ' ' | cut -c1-300)"
for d in projects _build _待刪 tests demo_podcast kacha_beta_tools rust/target; do [ -e "$RES/workspace/$d" ] && fail "workspace 裡有 ${d}（私人專案／測試夾具／編譯產物不該出貨）"; done
BIGM="$(find "$RES" -type f \( -iname '*.mp4' -o -iname '*.mov' -o -iname '*.mxf' -o -iname '*.wav' -o -iname '*.r3d' \) -size +5M 2>/dev/null | sed "s#$APP/##" | head -5)"
[ -z "$BIGM" ] && pass "沒有 >5 MB 的影音素材檔" || warn "有大影音檔（確認是授權內附）：$(echo "$BIGM" | tr '\n' ' ')"
[ -f "$RES/THIRD_PARTY_NOTICES.md" ] && [ -d "$RES/licenses" ] && pass "有 THIRD_PARTY_NOTICES.md 與 licenses/" || fail "缺第三方授權檔（THIRD_PARTY_NOTICES.md／licenses/）"
[ "$MODE" = all ] && { [ -f "$RES/licenses/ffmpeg.LICENSE.txt" ] || ls "$RES/licenses" 2>/dev/null | grep -qi ffmpeg || fail "全包版缺 ffmpeg（GPL）授權全文"; }
SZ="$(du -sm "$APP" | cut -f1)"; info ".app 大小 ${SZ} MB"

echo "[7] SHA-256"
shasum -a 256 "$DMG"; info "大小 $(stat -f%z "$DMG") bytes"

echo "結果：通過 ${NP}／警告 ${NW}／失敗 $NF"
[ $NF -eq 0 ]
