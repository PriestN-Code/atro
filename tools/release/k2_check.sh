#!/bin/bash
# K2「公開版內容檢查」可重跑腳本（計畫 §2.3 K2、打包前合規檢查表 D）。唯讀：dmg 以 -readonly 掛到暫存點，跑完一定卸載。
# 用法：tools/release/k2_check.sh <dmg ｜ .app ｜ 公開匯出樹資料夾> [--venv ~/venvs/editdesk]
# 結束碼：0＝全過（可有警告）、1＝有 FAIL、2＝用法／掛載錯誤
# 項目：1 沒有 manifest.json 列為保密的檔（保密模組清單不寫死）；打包版另掃內容（作者／私人信箱／個人路徑，含 asar）；圖片／影音中繼資料沒有作者、版權、序號、GPS（含 asar 與第三方）　2 沒有兩套 IPA 字型與下載制字型　3 授權／隱私／第三方聲明
#       4（只有匯出樹）git 歷史乾淨、匯出掃描 0 漏網、tools/compliance/precheck.py 0 FAIL
set -u
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
MANIFEST="$ROOT/tools/public_export/manifest.json"
IN=""; VENV="$HOME/venvs/editdesk"
while [ $# -gt 0 ]; do case "$1" in
  --venv) VENV="$2"; shift 2;; -h|--help) sed -n 2,7p "$0"; exit 0;; *) IN="$1"; shift;; esac; done
[ -e "$IN" ] || { echo "用法：$0 <dmg ｜ .app ｜ 公開匯出樹資料夾> [--venv 路徑]"; exit 2; }
[ -f "$MANIFEST" ] || { echo "找不到 ${MANIFEST}（本腳本要在私有倉庫跑）"; exit 2; }
IN="$(cd "$(dirname "$IN")" && pwd)/$(basename "$IN")"
NF=0; NW=0; NP=0
pass() { NP=$((NP+1)); echo "  ✓ $*"; }
warn() { NW=$((NW+1)); echo "  △ 警告：$*"; }
fail() { NF=$((NF+1)); echo "  ✗ 失敗：$*"; }
info() { echo "    · $*"; }

TMP="$(mktemp -d "${TMPDIR:-/tmp}/k2.XXXXXX")"; MNT="$TMP/mnt"; mkdir -p "$MNT"
mounted() { mount | grep -q " on .*$(basename "$TMP")/mnt "; }
cleanup() {
  cd / || true
  if mounted; then
    for i in 1 2 3; do hdiutil detach "$MNT" -quiet >/dev/null 2>&1 && break; sleep 1; done
    mounted && hdiutil detach "$MNT" -force -quiet >/dev/null 2>&1
  fi
  if mounted; then echo "⚠ 卸載失敗，請手動：hdiutil detach -force ${MNT}（暫存夾 $TMP 保留）"; else rm -rf "$TMP"; fi
}
trap cleanup EXIT INT TERM

# 判斷輸入種類：TOP＝整包（找字型、保密檔用）；WS＝對應 repo 根目錄的位置（套 manifest 的路徑規則用）
KIND=""; TOP=""; WS=""; RES=""
case "$IN" in
  *.dmg) hdiutil attach -readonly -nobrowse -noverify -noautoopen -mountpoint "$MNT" "$IN" >/dev/null 2>&1 || { echo "dmg 掛不起來：$IN"; exit 2; }
         TOP="$(ls -d "$MNT"/*.app 2>/dev/null | head -1)"; [ -n "$TOP" ] || { echo "dmg 裡找不到 .app"; exit 2; }; KIND=app;;
  *.app|*.app/) TOP="${IN%/}"; KIND=app;;
  *) [ -f "$IN/core/common.py" ] && [ -d "$IN/desktop" ] || { echo "不是匯出樹（缺 core/common.py 或 desktop/）：$IN"; exit 2; }
     [ -f "$IN/tools/public_export/manifest.json" ] && { echo "這是私有倉庫（有 manifest.json），不是匯出樹：$IN"; exit 2; }
     TOP="$IN"; WS="$IN"; KIND=tree;;
esac
if [ $KIND = app ]; then RES="$TOP/Contents/Resources"; WS="$RES/workspace"; [ -d "$WS" ] || { echo "找不到 ${WS}"; exit 2; }; fi
echo "K2 公開版內容檢查：$(basename "$IN")（$([ $KIND = app ] && echo 打包版 || echo 公開匯出樹)）"

echo "[1] 沒有保密檔（清單＝manifest.json 的 confidential_modules 與「保密…」排除規則）"
python3 -I - "$ROOT/tools/public_export" "$TOP" "$WS" > "$TMP/conf.txt" <<'PY'
import json, os, re, struct, sys
tool, top, ws = sys.argv[1:]
sys.path.insert(0, tool)
import export
man = json.load(open(os.path.join(tool, 'manifest.json'), encoding='utf-8'))
conf = man['confidential_modules']
rules = [(export.glob_re(export.expand(e['glob'], man)), e['cat']) for e in man['exclude'] if e['cat'].startswith('保密')]
# pubpack：打包版再套「整份」排除清單（內部 knowledge、modules、v1_news 預設檔、下載制字型…）與 include_only 白名單
allrules = [(export.glob_re(export.expand(e['glob'], man)), e['cat'] + '／' + e['glob']) for e in man['exclude']]
only = [(o['prefix'], [export.glob_re(a) for a in o['allow']]) for o in man.get('include_only', [])]
def repo_path(rel):
    """打包內相對 Resources 的路徑 → 對應的 repo 路徑（對不上回 None）。"""
    if rel.startswith('workspace/'): return rel[len('workspace/'):]
    if rel.startswith('fonts/') or rel.startswith('models/'): return 'runtime/' + rel
    return None
def full_check(repo_rel, show):
    for rx, cat in allrules:
        if rx.match(repo_rel):
            if cat.startswith('下載制大檔'): return        # 全包版照內附（decisions 1079：OFL 大字型、SFace）；只有公開「倉庫」不帶。IPA 字型走 [2] 另擋
            add(cat, show); return
    for pre, allow in only:
        if repo_rel.startswith(pre) and not any(a.match(repo_rel) for a in allow): add('不在公開白名單（include_only ' + pre + '）', show); return
# pubreview：打包版再掃「內容」（不只檔名）：manifest scan.deny 的作者／私人信箱與個人家目錄規則，含 app.asar 內每個檔
is_app = os.path.isdir(os.path.join(top, 'Contents', 'Resources'))
# 12/15 補洞：自家檔（workspace/ 與 app.asar 內非 node_modules）再套 manifest 全部 deny 規則＋names.json 真人名單（含「作者」）；第三方與授權檔排除（export.THIRD_PARTY_RX）
allow_g, deny_all = export.compile_deny(man)
def own_check(repo_rel, data, show):
    for name, f, ln, mt in export.packaged_hits(repo_rel, data, allow_g, deny_all):
        add('內容含 ' + name, '%s:%d「%s」' % (show, ln, export.shown(name, mt)[:30]))
deny = [(re.compile(e['regex'].encode()), e['name']) for e in man.get('scan', {}).get('deny', []) if '私人信箱' in e['name'] or '家目錄' in e['name']]
warns = {}
# 二進位檔（Mach-O／.so）帶 /Users/<人>：失敗。上游 CI 路徑（/Users/runner 等）與文件範例（只掃二進位檔）不算
mac_users = re.compile(rb'(?<![\w$])/Users/(?!(?:a|b|you|me|xxx|zz|user|USER|USERNAME|name|Shared|runner|test|x)(?:/|\b))[A-Za-z][A-Za-z0-9._-]*')
media = {}
def media_check(b, rel):
    h = export.media_ok(rel.replace('!', '/'), b, man)
    if h: media[rel] = h
def content_check(b, rel):
    media_check(b, rel)
    if b'\0' in b[:8192] and mac_users.search(b): add('二進位檔帶個人建置路徑 /Users/…', rel)
    for rx, name in deny:
        if rx.search(b):
            add('內容含 ' + name, rel)   # 二進位檔也一樣算失敗（libmpv 建置路徑 -73 前只警告，重打又回來）；上游 CI 路徑（/Users/runner 等）在 manifest 規則的白名單內
print('INFO\t保密模組 %d 支：%s' % (len(conf), ' '.join(conf)))
mod_re = re.compile(r'(?:^|/)core/(?:__pycache__/)?(%s)(?:\.[\w-]+)?\.(?:py|pyc|pyo)$' % '|'.join(map(re.escape, conf)))
hits = {}
def add(cat, p): hits.setdefault(cat, set()).add(p)
for d, ds, fs in os.walk(top):
    if '.git' in ds: add('打包內有 .git 資料夾', os.path.relpath(os.path.join(d, '.git'), top))   # pubreview：不再默默略過
    ds[:] = [x for x in ds if x != '.git']
    for f in fs:
        p = os.path.join(d, f)
        if is_app and not os.path.islink(p):
            _b = open(p, 'rb').read(); content_check(_b, os.path.relpath(p, top))
            if p.startswith(ws + os.sep): own_check(os.path.relpath(p, ws).replace(os.sep, '/'), _b, os.path.relpath(p, top))
        elif not os.path.islink(p): media_check(open(p, 'rb').read(), os.path.relpath(p, top))
        rel = os.path.relpath(p, top).replace(os.sep, '/')
        if mod_re.search(rel): add('保密模組', rel)
        if p.startswith(ws + os.sep):
            w = os.path.relpath(p, ws).replace(os.sep, '/')
            for rx, cat in rules:
                if rx.match(w): add(cat, rel); break
        rr = repo_path(os.path.relpath(p, os.path.join(top, 'Contents', 'Resources')).replace(os.sep, '/')) if '/Contents/Resources/' in p else None
        if rr: full_check(rr, rel)
        if f.endswith('.asar'):                                   # asar 只讀檔頭的檔名清單
            with open(p, 'rb') as fh:
                h = fh.read(16); hs = struct.unpack('<I', h[12:16])[0]; tree = json.loads(fh.read(hs)); base = 8 + struct.unpack('<I', h[4:8])[0]
            def walk(node, pre):
                for n, v in node.get('files', {}).items():
                    q = pre + n
                    if 'files' in v: walk(v, q + '/')
                    elif 'offset' in v and not v.get('unpacked'):
                        with open(p, 'rb') as fh: fh.seek(base + int(v['offset'])); _d = fh.read(int(v['size']))
                        content_check(_d, rel + '!' + q)
                        if not q.startswith('node_modules/'): own_check('desktop/' + q, _d, rel + '!' + q)
                    elif mod_re.search(q) or re.match(r'(?:.*/)?(%s)\.py$' % '|'.join(map(re.escape, conf)), q) or q.endswith('.rs') and not q.startswith('node_modules/'):
                        add('保密模組', rel + '!' + q)
                    if not q.startswith('node_modules/'): full_check('desktop/' + q, rel + '!' + q)
            walk(tree, '')
for cat, ps in hits.items():
    ps = sorted(ps)
    print('FAIL\t%s %d 檔：%s%s' % (cat, len(ps), ' '.join(ps[:20]), ' …' if len(ps) > 20 else ''))
for p, h in sorted(media.items()): print('FAIL\t中繼資料：%s（%s）' % (p, '、'.join(export.mask_meta(k, v) for k, v in h)))
if not media: print('PASS\t圖片／影音的中繼資料沒有作者、版權、序號、GPS')
for cat, ps in warns.items():
    print('WARN\t%s %d 檔：%s' % (cat, len(ps), ' '.join(sorted(ps)[:10])))
if not hits: print('PASS\t沒有任何保密檔（含 app.asar 檔名清單）' + ('；內容掃描（manifest 全部 deny 規則＋真人名單，含 asar 內自家檔）0 筆' if is_app else ''))
PY
[ $? -eq 0 ] || fail "保密檔掃描程式出錯"
while IFS=$'\t' read -r lvl msg; do case "$lvl" in PASS) pass "$msg";; FAIL) fail "$msg";; WARN) warn "$msg";; *) info "$msg";; esac; done < "$TMP/conf.txt"

echo "[2] 字型：兩套 IPA（新晰黑、新致宋）與下載制（文楷細）不得內附（授權文字檔不算）"
FONTS="$(find "$TOP" -type f \( -iname '*.ttf' -o -iname '*.otf' -o -iname '*.ttc' -o -iname '*.woff' -o -iname '*.woff2' \) 2>/dev/null)"
NFONT="$(printf '%s\n' "$FONTS" | grep -c .)"
IPA="$(printf '%s\n' "$FONTS" | grep -iE 'neo[-_ ]?(xi[-_ ]?hei|zhi[-_ ]?song)' | sed "s#$TOP/##")"
LIGHT="$(printf '%s\n' "$FONTS" | grep -iE 'wenkai[-_ ]?tc[-_ ]?light' | sed "s#$TOP/##")"
[ -z "$IPA" ] && pass "沒有 IPA 字型（掃了 ${NFONT} 個字型檔）" || fail "內附 IPA 字型：$(echo "$IPA" | tr '\n' ' ')"
[ -z "$LIGHT" ] && pass "沒有下載制的文楷細" || fail "內附下載制字型：$(echo "$LIGHT" | tr '\n' ' ')"
[ $KIND = app ] && [ "$NFONT" -eq 0 ] && warn "打包版一個字型都沒有（Resources/fonts 打包前沒放？）"

echo "[3] 授權／隱私／第三方聲明"
need() { [ -s "$1" ] && pass "有 $2" || fail "缺 ${2}$3"; }
if [ $KIND = tree ]; then
  HINT="（匯出要加 --overlay 才會帶）"
  need "$TOP/LICENSE" LICENSE "$HINT"
  need "$TOP/docs/PRIVACY.md" docs/PRIVACY.md "$HINT"
  [ -s "$TOP/LICENSING.md" ] && pass "有 LICENSING.md" || warn "沒有 LICENSING.md${HINT}"
  need "$TOP/desktop/build/THIRD_PARTY_NOTICES.md" desktop/build/THIRD_PARTY_NOTICES.md ""
  LIC="$TOP/desktop/build/licenses"
else
  need "$RES/THIRD_PARTY_NOTICES.md" Resources/THIRD_PARTY_NOTICES.md ""
  if [ -s "$RES/PRIVACY.md" ] || [ -s "$WS/PRIVACY.md" ]; then pass "有 PRIVACY.md"
  elif [ -s "$WS/knowledge/privacy.md" ]; then pass "有隱私說明（workspace/knowledge/privacy.md）"
  else fail "缺隱私說明"; fi
  # pubreview：Atro 本身的 GPLv3 全文與授權總說明「必須存在」（electron-builder.yml 從公開樹根目錄帶進 Resources/）
  if [ -s "$RES/LICENSE" ] && grep -q 'GNU GENERAL PUBLIC LICENSE' "$RES/LICENSE" && grep -q 'Version 3' "$RES/LICENSE"; then pass "有 Atro 本身的 GPLv3 全文（Resources/LICENSE）"
  else fail "缺 Resources/LICENSE（Atro 的 GPLv3 全文）：要從公開匯出樹打包（tools/release/pubpack_mac.sh）"; fi
  need "$RES/LICENSING.md" Resources/LICENSING.md "（授權總說明；要從公開匯出樹打包）"
  if [ -e "$RES/alg/atro-alg" ]; then need "$RES/alg/LICENSE-atro-alg" Resources/alg/LICENSE-atro-alg "（atro-alg 條款要在執行檔旁）"; fi
  # rc1b：執行檔「必須存在」且可執行（-71／-72 曾漏帶 deep-filter，降噪整個壞掉卻沒被閘門擋）
  for b in "$WS/runtime/bin/deep-filter" "$WS/runtime/bin/face_vision" "$RES/alg/atro-alg"; do
    [ -f "$b" ] && [ -x "$b" ] && [ "$(wc -c < "$b")" -gt 100000 ] && pass "有執行檔 ${b#$RES/}" || fail "缺執行檔 ${b#$RES/}（deep-filter／face_vision／atro-alg 必須內附；pubpack_mac.sh 材料清單）"
  done
  LIC="$RES/licenses"
fi
NL="$(find "$LIC" -type f 2>/dev/null | wc -l | tr -d ' ')"
[ "$NL" -gt 0 ] && pass "第三方授權全文 ${NL} 檔" || fail "沒有第三方授權全文資料夾（${LIC#$TOP/}）"

if [ $KIND = tree ]; then
  echo "[4] 匯出樹：git 歷史與 precheck"
  if [ -d "$TOP/.git" ] && git -C "$TOP" rev-parse -q --verify HEAD >/dev/null 2>&1; then
    CONF="$(python3 -I -c 'import json,sys; print("|".join(json.load(open(sys.argv[1],encoding="utf-8"))["confidential_modules"]))' "$MANIFEST")"
    H="$(git -C "$TOP" log --all --name-only --pretty=format: | grep -E "^(core/($CONF)\.py|rust/)" | sort -u | head -10)"
    [ -z "$H" ] && pass "git 歷史（$(git -C "$TOP" rev-list --all --count) 個 commit）沒出現過保密檔" || fail "git 歷史有保密檔：$(echo "$H" | tr '\n' ' ')"
  else warn "匯出樹沒有 commit（匯出時有掃描漏網就不會 commit；看匯出報告）"; fi
  python3 -I "$ROOT/tools/public_export/export.py" --scan-only --dest "$TOP" --report "$TMP/scan.md" >"$TMP/scan.txt" 2>&1; SRC=$?
  if [ $SRC -eq 0 ]; then pass "匯出掃描（個人路徑／信箱等 deny 規則）0 筆漏網"
  else fail "匯出掃描有漏網：$(grep -o '漏網 [0-9]*' "$TMP/scan.txt")（檔：$(sed -n '/^## 漏網/,/^## 只計數/p' "$TMP/scan.md" 2>/dev/null | sed -n 's/^| [^|]* | `\([^:`]*\):.*/\1/p' | sort -u | tr '\n' ' ')）"; fi
  PC="$ROOT/tools/compliance/precheck.py"
  ARGS=(--repo "$TOP"); [ -x "$VENV/bin/python" ] && ARGS+=(--venv "$VENV")
  python3 -I "$PC" "${ARGS[@]}" > "$TMP/precheck.txt" 2>&1; PRC=$?
  sed 's/^/    | /' "$TMP/precheck.txt" | cut -c1-200
  [ $PRC -eq 0 ] && pass "precheck.py 0 FAIL（$(grep '^合計' "$TMP/precheck.txt")）" || fail "precheck.py 結束碼 ${PRC}（$(grep '^合計' "$TMP/precheck.txt")）"
fi

echo "結果：通過 ${NP}／警告 ${NW}／失敗 $NF"
[ $NF -eq 0 ]
