# pubpack_win：從「公開匯出樹」打 Windows 全包版安裝檔（不再從私有樹打包）。只在私有倉庫跑；不 push、不上傳、不安裝。
# 用法：pwsh -NoProfile -File tools\release\pubpack_win.ps1 -Work <資料夾> [-RuntimeSrc <runtime 資料夾>[,<資料夾>…]] [-SkipAlg] [-NoInstall] [-SevenZip 7za.exe] [-DeepFilter <已去建置路徑的 deep-filter.exe>]
#   -Work         匯出樹與打包暫存位置（必填；不能在私有倉庫裡面；每次用新子資料夾 tree_<時間>，不刪舊的）
#   -RuntimeSrc   執行時材料所在的 runtime 資料夾（可多個，前面優先；也讀環境變數 PUBPACK_RUNTIME_SRC，分號分隔；最後才找本私有樹的 runtime\）
#   -SkipAlg      不重編 atro-alg，直接用私有樹 runtime\alg\atro-alg.exe（預設跑 desktop\scripts\stage_alg.ps1 重編，含 --remap-path-prefix 去建置路徑）
#   -Ffmpeg       官方 ffmpeg 壓縮檔解開後的資料夾（含 bin\ffmpeg.exe、LICENSE、README.txt）：換掉公開樹副本裡的 bundle\bin 與 licenses\ffmpeg，不動材料來源
#   -NoInstall    不跑 npm ci（公開樹的 desktop\node_modules 已備好時）
# 步驟：
#   1 在私有樹編 atro-alg.exe（公開樹沒有 rust\）
#   2 export.py --overlay 匯出公開樹（有漏網就停）
#   3 把「不在 git」的執行時材料 bundle、llama-win、mon_vsync、voice_follow、bin_win、alg 複製進公開樹 runtime\；
#     下載制大檔（OFL 大字型、SFace、MediaPipe）從材料來源補；IPA 字型不補。缺任何一項就停，列出缺什麼、找過哪些地方
#   4 在公開樹 desktop\ 跑 npm ci＋apply-brand＋electron-builder --win（extraResources 的 ..\core、..\knowledge… 解析到公開樹，碰不到私有樹）
#   5 exe 複製到 <私有樹>\dist\pubpack\，跑 k2_check_win.py（manifest 排除項 0、內容掃描 0、授權檔必須存在、atro-alg 無建置路徑）
# 結束碼：0＝打包成功且閘門全過；非 0＝哪一步失敗就停在哪一步。
param([Parameter(Mandatory = $true)][string]$Work, [string[]]$RuntimeSrc = @(), [switch]$SkipAlg, [switch]$NoInstall, [string]$SevenZip = '', [string]$DeepFilter = '', [string]$Ffmpeg = '')
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
function Say($m) { Write-Host ''; Write-Host "== $m ==" }
function Die($m) { Write-Host $m -ForegroundColor Red; exit 1 }
function Run($exe, $argv) { & $exe @argv; if ($LASTEXITCODE) { Die "失敗（$exe，結束碼 $LASTEXITCODE）" } }
$env:PYTHONUTF8 = '1'; [Console]::OutputEncoding = [Text.Encoding]::UTF8
New-Item -ItemType Directory -Force $Work | Out-Null
$Work = (Resolve-Path $Work).Path
if ($Work -eq $root -or $Work.StartsWith($root + '\')) { Die '-Work 不能在私有倉庫裡面' }
$stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
$tree = Join-Path $Work "tree_$stamp"
$out = Join-Path $root 'dist\pubpack'; New-Item -ItemType Directory -Force $out | Out-Null
$free = [int]((Get-PSDrive ($Work.Substring(0, 1))).Free / 1GB)
if ($free -lt 25) { Die "磁碟只剩 $free GB（要 ≥25）" }
$t0 = Get-Date

Say '1/5 atro-alg（私有樹編譯，去建置路徑）'
if ($SkipAlg) { Write-Host '略過編譯（-SkipAlg），用現成 runtime\alg' } else { Run 'powershell' @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', (Join-Path $root 'desktop\scripts\stage_alg.ps1')) }
if (-not (Test-Path (Join-Path $root 'runtime\alg\atro-alg.exe'))) { Die "缺 $root\runtime\alg\atro-alg.exe" }

Say "2/5 匯出公開樹 → $tree"
python -I (Join-Path $root 'tools\public_export\export.py') --overlay --no-commit --dest $tree --report (Join-Path $out 'export_report.md')
if ($LASTEXITCODE) { Die "匯出失敗或有漏網，看 $out\export_report.md" }
foreach ($bad in 'rust', 'core\automix.py', 'knowledge\gotchas.md') { if (Test-Path (Join-Path $tree $bad)) { Die "公開樹裡還有保密檔：$bad，中止" } }

Say '3/5 放入執行時材料（複製，不動私有樹）'
$srcs = @(); foreach ($s in ($RuntimeSrc | ForEach-Object { $_ -split ',' })) { if ($s) { if (-not (Test-Path $s -PathType Container)) { Die "-RuntimeSrc 不是資料夾：$s" }; $srcs += (Resolve-Path $s).Path } }
if ($env:PUBPACK_RUNTIME_SRC) { foreach ($s in $env:PUBPACK_RUNTIME_SRC -split ';') { if ($s -and (Test-Path $s -PathType Container)) { $srcs += (Resolve-Path $s).Path } } }
$srcs += (Join-Path $root 'runtime')
$hint = @{
  'bundle'     = 'ffmpeg／ffprobe／可攜 Python 3.12＋套件（desktop\scripts\build_bundle_win.ps1）'
  'llama-win'  = 'llama.cpp Windows vulkan／cpu（清單 desktop\build\llama_bundle.json；build_bundle_win.ps1）'
  'mon_vsync'  = 'mpvhost.exe＋自編 libmpv、mpv.exe（desktop\native\mpvhost\build.bat）'
  'voice_follow' = 'sherpa-onnx-node＋小模型（build_bundle_win.ps1）'
  'bin_win'    = 'deep-filter.exe（DeepFilterNet，Windows 版）'
}
function HasContent($p) { (Test-Path $p -PathType Container) -and (@(Get-ChildItem $p -Force -ErrorAction SilentlyContinue).Count -gt 0) }
function CopyDir($from, $to) { New-Item -ItemType Directory -Force $to | Out-Null; robocopy $from $to /E /COPY:DAT /R:1 /W:1 /NFL /NDL /NJH /NJS /NP | Out-Null; if ($LASTEXITCODE -ge 8) { Die "複製失敗 $from → $to（robocopy $LASTEXITCODE）" } }
$rt = Join-Path $tree 'runtime'; New-Item -ItemType Directory -Force $rt | Out-Null
$miss = @()
foreach ($d in 'bundle', 'llama-win', 'mon_vsync', 'voice_follow', 'bin_win') {
  $found = $null; foreach ($s in $srcs) { if (HasContent (Join-Path $s $d)) { $found = Join-Path $s $d; break } }
  if (-not $found) { $miss += "  · runtime\${d}：產生方式 $($hint[$d])"; continue }
  $dst = Join-Path $rt $d; if (Test-Path $dst) { Remove-Item $dst -Recurse -Force }
  CopyDir $found $dst; Write-Host "  runtime\$d ← $found"
}
if ($Ffmpeg) {
  foreach ($f in 'bin\ffmpeg.exe', 'bin\ffprobe.exe', 'LICENSE', 'README.txt') { if (-not (Test-Path (Join-Path $Ffmpeg $f) -PathType Leaf)) { Die "-Ffmpeg 缺 $f" } }
  Copy-Item (Join-Path $Ffmpeg 'bin\ffmpeg.exe'), (Join-Path $Ffmpeg 'bin\ffprobe.exe') (Join-Path $rt 'bundle\bin') -Force
  Copy-Item (Join-Path $Ffmpeg 'LICENSE'), (Join-Path $Ffmpeg 'README.txt') (Join-Path $rt 'bundle\licenses\ffmpeg') -Force; Write-Host "  ffmpeg ← $Ffmpeg"
}
if (-not (Test-Path (Join-Path $rt 'mon_vsync\mpv.exe'))) { $miss += '  · runtime\mon_vsync\mpv.exe（備援播放器，跟 libmpv 同一次自編）' }
# winasr79：語音辨識套件不出貨（第一次做逐字稿才下載）；材料是以前組好的 bundle，這裡只從公開樹的副本拿掉，不動來源
$sp = Join-Path $rt 'bundle\python\Lib\site-packages'
foreach ($n in 'faster_whisper', 'ctranslate2', 'av', 'av.libs', 'faster_whisper-*.dist-info', 'ctranslate2-*.dist-info', 'av-*.dist-info') { Get-ChildItem $sp -Directory -Filter $n -ErrorAction SilentlyContinue | ForEach-Object { Write-Host "  不出貨：$($_.Name)"; Remove-Item $_.FullName -Recurse -Force } }
foreach ($n in 'onnxruntime', 'tokenizers', 'yaml', 'tqdm', 'huggingface_hub') { if (-not (Test-Path (Join-Path $sp $n))) { $miss += "  · bundle\python 缺 $n（語音辨識的開源相依）" } }
# 下載制大檔（全包版照內附；manifest 只是不放進公開「倉庫」）：OFL 大字型從材料來源補（IPA 字型 lxgw-neo-*、lxgw-wenkai-tc-light 不補）；SFace、MediaPipe 同
foreach ($s in $srcs) {
  $fd = Join-Path $s 'fonts'; if (-not (Test-Path $fd)) { continue }
  foreach ($f in Get-ChildItem $fd -Directory) {
    if ($f.Name -like 'lxgw-neo-*' -or $f.Name -eq 'lxgw-wenkai-tc-light') { continue }
    $dst = Join-Path $rt "fonts\$($f.Name)"; if (-not (Test-Path $dst)) { CopyDir $f.FullName $dst }
  }
}
foreach ($m in 'face_recognition_sface.onnx', 'mediapipe\face_landmarker.task', 'mediapipe\blaze_face_short_range.tflite', 'mediapipe\pose_landmarker_lite.task') {
  $dst = Join-Path $rt "models\$m"
  foreach ($s in $srcs) { if (Test-Path $dst) { break }; $f = Join-Path $s "models\$m"; if (Test-Path $f) { New-Item -ItemType Directory -Force (Split-Path $dst) | Out-Null; Copy-Item $f $dst } }
  if (-not (Test-Path $dst)) { $miss += "  · runtime\models\${m}（全包版內附）" }
}
if ($miss.Count) { Write-Host "缺執行時材料（不進 git，要先備好）：`n$($miss -join "`n")`n找過：$($srcs -join '；')`n用 -RuntimeSrc <有這些材料的 runtime 資料夾> 指定來源" -ForegroundColor Red; exit 1 }
# 建置紀錄文字檔去掉家目錄路徑（內容閘門會擋）
foreach ($f in Get-ChildItem (Join-Path $rt 'mon_vsync') -File -Recurse -Include *.txt, *.json -ErrorAction SilentlyContinue) {
  $c = [IO.File]::ReadAllText($f.FullName); $n = $c.Replace($env:USERPROFILE, '~').Replace($env:USERPROFILE.Replace('\', '/'), '~')
  if ($n -ne $c) { [IO.File]::WriteAllText($f.FullName, $n, (New-Object Text.UTF8Encoding $false)) }
}
# deep-filter.exe（Rust 編譯）的 panic 訊息帶著編譯機的原始碼路徑（/Users/<人>/.cargo/…）。只改公開樹裡的副本：同長度換掉家目錄那段
# （字串長度記在別處、路徑只用於 panic 訊息，不影響執行）。根治＝重編時加 --remap-path-prefix，之後來源乾淨就不會有命中。
$df = Join-Path $rt 'bin_win\deep-filter.exe'
if ($DeepFilter) {
  if (-not (Test-Path $DeepFilter -PathType Leaf)) { Die "-DeepFilter 不是檔案：$DeepFilter" }
  Copy-Item $DeepFilter $df -Force; Write-Host "  deep-filter.exe ← $DeepFilter（已含 remap，不做路徑清除）"
} elseif (Test-Path $df) {
  python -I -c "import re,sys; p=sys.argv[1]; b=open(p,'rb').read(); n=b; c=0
for m in set(re.findall(rb'/Users/[A-Za-z0-9._-]+/', b)): r=(b'/home/' + b'x'*(len(m)-7) + b'/'); n=n.replace(m, r); c+=1
open(p,'wb').write(n); print('  deep-filter.exe：換掉 %d 種家目錄路徑' % c)" $df
}
$alg = Join-Path $rt 'alg'; if (Test-Path $alg) { Remove-Item $alg -Recurse -Force }
New-Item -ItemType Directory -Force $alg | Out-Null
Copy-Item (Join-Path $root 'runtime\alg\atro-alg.exe') $alg
Get-ChildItem $rt -Recurse -Directory -Filter __pycache__ -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force

Say '4/5 打包（公開樹的 desktop\）'
Push-Location (Join-Path $tree 'desktop')
try {
  if (-not $NoInstall) { Run 'npm.cmd' @('ci', '--no-audit', '--no-fund') }
  Run 'node' @('scripts/apply_brand.js')
  Get-ChildItem (Join-Path $tree 'dist') -ErrorAction SilentlyContinue | Out-Null
  $env:ATRO_SKIP_STAGE_ALG = '1'; $env:CSC_IDENTITY_AUTO_DISCOVERY = 'false'
  Run 'node' @('node_modules/electron-builder/cli.js', '--win', '--config', 'electron-builder.allinone.win.yml')
} finally { Pop-Location }
$exe = Get-ChildItem (Join-Path $tree 'dist') -Recurse -Filter 'Atro-*-allinone-win-x64.exe' | Select-Object -First 1
if (-not $exe) { Die '沒有產出安裝檔' }

Say '5/5 閘門'
Copy-Item $exe.FullName $out -Force
$exe2 = Join-Path $out $exe.Name
$sha = (Get-FileHash $exe2 -Algorithm SHA256).Hash
"$sha  $($exe.Name)" | Set-Content -Encoding ascii "$exe2.sha256"; Write-Host "$sha  $($exe.Name)"
$kargs = @('-I', (Join-Path $root 'tools\release\k2_check_win.py'), $exe2); if ($SevenZip) { $kargs += @('--seven-zip', $SevenZip) }
python @kargs *> (Join-Path $out 'k2_win.txt'); $rc = $LASTEXITCODE
Get-Content (Join-Path $out 'k2_win.txt') -Tail 4
Write-Host ("耗時 {0:N0} 分；輸出 {1}" -f ((Get-Date) - $t0).TotalMinutes, $out)
if ($rc -eq 0) { Write-Host '閘門：全過' } else { Die "閘門：有失敗，看 $out\k2_win.txt" }
