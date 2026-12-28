# Windows 全包版：把「內附工具」組進 runtime/（不進 git），再由 electron-builder.allinone.win.yml 帶進 Resources。
# 用法（在 desktop/ 或任何位置都行）：  pwsh -NoProfile -File desktop\scripts\build_bundle_win.ps1 [-MpvFrom <含 mpv.exe 的資料夾>] [-Force]
# 產出（都在 runtime/，可重跑；已就緒的段落會跳過，-Force 全部重做）：
#   runtime/bundle/bin/{ffmpeg,ffprobe}.exe + licenses     ← Gyan.dev FFmpeg 9.1 essentials_build（GPL v3；full 版含 libdvdcss，不用）
#   runtime/bundle/python/                                  ← python.org 3.12.8 embeddable + site-packages（pip --target，wheel only）
#   runtime/llama-win/{vulkan,cpu}/                         ← llama.cpp b12726 官方預編譯（版本與 sha256 見 desktop/build/llama_bundle.json）
#   runtime/voice_follow/                                   ← sherpa-onnx-node（win-x64）＋小模型（版本與 sha256 見 desktop/build/voice_follow.json）
#   runtime/mon_vsync/（mpvhost.exe、libmpv-2.dll、mpv.exe） ← 不在這裡產，見 desktop/native/mpvhost/build.bat；-MpvFrom 只給開發環境放舊的 runtime/mpv
# 所有下載檔的 sha256 釘在 desktop/build/bundle_win.json；對不上就停。
param([string]$MpvFrom = '', [switch]$Force)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$rt = Join-Path $root 'runtime'; $dl = Join-Path $rt '_dl'
New-Item -ItemType Directory -Force $dl | Out-Null
$man = Get-Content (Join-Path $root 'desktop\build\bundle_win.json') -Raw -Encoding UTF8 | ConvertFrom-Json

function Get-Pinned($name, $url, $sha) {
  $f = Join-Path $dl $name
  if (-not (Test-Path $f)) { Write-Host "下載 $name"; curl.exe -fL --retry 3 -o $f $url; if ($LASTEXITCODE) { throw "下載失敗 $url" } }
  $h = (Get-FileHash $f -Algorithm SHA256).Hash.ToLower()
  if ($sha -and $h -ne $sha.ToLower()) { throw "sha256 不符 $name`n  實際 $h`n  釘的 $sha" }
  if (-not $sha) { Write-Host "  （$name 尚未釘 sha256，實際 $h）" }
  return $f
}
$script:Tar = Join-Path $env:SystemRoot 'System32\tar.exe'      # 不用 PATH 上的 tar（Git 的 tar 解不了 bz2／zip）
function Unzip($zip, $dest) { if (Test-Path $dest) { Remove-Item $dest -Recurse -Force }; New-Item -ItemType Directory -Force $dest | Out-Null; & $script:Tar -xf $zip -C $dest; if ($LASTEXITCODE) { throw "解壓失敗 $zip" } }

# ---- 1. ffmpeg／ffprobe ----
$b = Join-Path $rt 'bundle'; $bin = Join-Path $b 'bin'
if ($Force -or -not (Test-Path (Join-Path $bin 'ffmpeg.exe'))) {
  $z = Get-Pinned $man.ffmpeg.asset $man.ffmpeg.url $man.ffmpeg.sha256
  $t = Join-Path $dl 'ffmpeg_x'; Unzip $z $t
  $d = Get-ChildItem $t -Directory | Select-Object -First 1
  New-Item -ItemType Directory -Force $bin | Out-Null
  Copy-Item "$($d.FullName)\bin\ffmpeg.exe", "$($d.FullName)\bin\ffprobe.exe" $bin -Force
  $lic = Join-Path $b 'licenses\ffmpeg'; New-Item -ItemType Directory -Force $lic | Out-Null
  Get-ChildItem $d.FullName -File | ForEach-Object { Copy-Item $_.FullName $lic -Force }      # LICENSE、README.txt（含建置參數）
  if (Test-Path "$($d.FullName)\doc") { }
  Remove-Item $t -Recurse -Force
}
# ---- 2. Python 3.12 embeddable＋套件 ----
$py = Join-Path $b 'python'
if ($Force -or -not (Test-Path (Join-Path $py 'python.exe'))) {
  $z = Get-Pinned $man.python.asset $man.python.url $man.python.sha256
  Unzip $z $py
  $pth = Get-ChildItem $py -Filter 'python3*._pth' | Select-Object -First 1
  Set-Content $pth.FullName -Encoding ASCII -Value ($pth.BaseName + '.zip'), '.', 'Lib\site-packages', 'import site'   # 沒有 import site＝不載 site-packages
  $sp = Join-Path $py 'Lib\site-packages'; New-Item -ItemType Directory -Force $sp | Out-Null
  $hostpy = if ($env:EDITDESK_HOST_PY) { $env:EDITDESK_HOST_PY } else { 'python' }
  & $hostpy -m pip install --disable-pip-version-check --target $sp --only-binary=:all: --python-version 3.12 --platform win_amd64 --implementation cp @($man.python.packages)
  if ($LASTEXITCODE) { throw 'pip install 失敗' }
  # 專案自己的純 Python 套件（opencc）沿用 runtime/pylib，不重複放
  Get-ChildItem $py -Recurse -Directory -Filter '__pycache__' | Remove-Item -Recurse -Force
}
# winnv：embeddable Python 沒有 pip／venv → 附 pip（安裝精靈裝語音辨識用），atro_extra.pth 讓它讀使用者資料夾裡另外裝的套件
$sp = Join-Path $py 'Lib\site-packages'
if (-not (Test-Path (Join-Path $sp 'pip'))) {
  $hostpy = if ($env:EDITDESK_HOST_PY) { $env:EDITDESK_HOST_PY } else { 'python' }
  & $hostpy -m pip install --disable-pip-version-check --target $sp --only-binary=:all: --python-version 3.12 --platform win_amd64 --implementation cp $man.python.pip
  if ($LASTEXITCODE) { throw 'pip install pip 失敗' }
}
Set-Content (Join-Path $sp 'atro_extra.pth') -Encoding ASCII -Value "import os, site; d = os.environ.get('EDITDESK_PYEXTRA'); p = os.path.join(d, 'Lib', 'site-packages') if d else ''; p and os.path.isdir(p) and site.addsitedir(p)"
# winlic（2026-12-24）：ctranslate2 套件附的 cudnn64_9.dll 是上游殘留（ctranslate2.dll 沒有引用），專有元件不出貨；已經組好的 bundle 重跑也會拿掉
Get-ChildItem $py -Recurse -File | Where-Object { $_.Name -like 'cudnn*.dll' -or $_.Name -like 'cublas*.dll' } | ForEach-Object { Write-Host "  拿掉 $($_.Name)"; Remove-Item $_.FullName -Force }
# winasr79（2026-12-25）：語音辨識套件不附（第一次做逐字稿時由使用者同意條款後下載）；沿用以前組好的 bundle 時一併拿掉
foreach ($n in 'faster_whisper', 'ctranslate2', 'av', 'av.libs', 'faster_whisper-*.dist-info', 'ctranslate2-*.dist-info', 'av-*.dist-info') { Get-ChildItem $sp -Directory -Filter $n | ForEach-Object { Write-Host "  拿掉 $($_.Name)"; Remove-Item $_.FullName -Recurse -Force } }
# ---- 3. llama.cpp（Vulkan＋CPU）----
$lj = Get-Content (Join-Path $root 'desktop\build\llama_bundle.json') -Raw -Encoding UTF8 | ConvertFrom-Json
foreach ($k in 'vulkan', 'cpu') {
  $p = $lj.platforms."win-$k-x64"; $dest = Join-Path $rt "llama-win\$k"
  if ($Force -or -not (Test-Path (Join-Path $dest 'llama-server.exe'))) { $z = Get-Pinned $p.asset $p.url $p.sha256; Unzip $z $dest }
}
# ---- 3b. VC++ 執行階段（win71，2026-12-10）：llama-server 閉包要 msvcp140／vcruntime140／vcruntime140_1，ctranslate2（逐字稿）要 msvcp140；
#      乾淨 Windows 沒裝 VC++ 可轉散發套件就起不來 → app-local 放一份（Visual C++ 可轉散發檔案，授權見 THIRD_PARTY_NOTICES 3W）。
#      來源＝打包機 System32（需 14.40 以上，llama b12726／ctranslate2 用 VS 2022 17.10+ 建置）；已有且版本不舊就跳過
$vc = 'msvcp140.dll', 'vcruntime140.dll', 'vcruntime140_1.dll'
foreach ($d in (Join-Path $rt 'llama-win\vulkan'), (Join-Path $rt 'llama-win\cpu'), $py) {
  foreach ($f in ($(if ($d -eq $py) { $vc + 'msvcp140_1.dll' } else { $vc }))) {      # onnxruntime（python）另要 msvcp140_1（wincompat 12/10）
    $src = Join-Path $env:SystemRoot "System32\$f"; $dst = Join-Path $d $f
    $sv = [version](Get-Item $src).VersionInfo.FileVersion.Split(' ')[0]
    if ($sv -lt [version]'14.40') { throw "打包機的 $f 太舊（$sv），請先裝最新 VC++ 2015-2022 x64 可轉散發套件" }
    if ($Force -or -not (Test-Path $dst) -or [version](Get-Item $dst).VersionInfo.FileVersion.Split(' ')[0] -lt $sv) { Copy-Item $src $dst -Force }
  }
}
# ---- 4. 語音元件 ----
$vj = Get-Content (Join-Path $root 'desktop\build\voice_follow.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$vf = Join-Path $rt 'voice_follow'; $mdl = $vj.model.name
if ($Force -or -not (Test-Path (Join-Path $vf "$mdl\model.int8.onnx"))) {
  New-Item -ItemType Directory -Force $vf | Out-Null; Push-Location $vf
  try {
    Set-Content package.json '{"name":"voice_follow","private":true}' -Encoding ASCII
    $v = $vj.package.version
    npm install --no-save --no-audit --no-fund --force --ignore-scripts "sherpa-onnx-node@$v" "sherpa-onnx-win-x64@$v"; if ($LASTEXITCODE) { throw 'npm 失敗' }
    $z = Get-Pinned "$mdl.tar.bz2" $vj.model.url $vj.model.sha256
    & $script:Tar -xjf $z -C $vf; if ($LASTEXITCODE) { throw '模型解壓失敗' }
    Remove-Item package.json, package-lock.json -ErrorAction SilentlyContinue
  } finally { Pop-Location }
}
# ---- 5. mpv ----
if ($MpvFrom -and ($Force -or -not (Test-Path (Join-Path $rt 'mpv\mpv.exe')))) { New-Item -ItemType Directory -Force (Join-Path $rt 'mpv') | Out-Null; Copy-Item "$MpvFrom\*" (Join-Path $rt 'mpv') -Recurse -Force }
# ---- 檢查 ----
$need = 'bundle\python\Lib\site-packages\onnxruntime', 'bundle\python\Lib\site-packages\tokenizers', 'bundle\python\Lib\site-packages\yaml', 'bundle\python\Lib\site-packages\pip', 'bundle\bin\ffmpeg.exe', 'bundle\bin\ffprobe.exe', 'bundle\python\python.exe', 'llama-win\vulkan\llama-server.exe', 'llama-win\cpu\llama-server.exe', 'llama-win\vulkan\msvcp140.dll', 'llama-win\cpu\vcruntime140_1.dll', 'bundle\python\msvcp140.dll', 'bundle\python\msvcp140_1.dll', "voice_follow\$mdl\model.int8.onnx", 'models\face_detection_yunet.onnx', 'models\mediapipe\blaze_face_short_range.tflite', 'models\mediapipe\face_landmarker.task', 'models\mediapipe\pose_landmarker_lite.task', 'fonts'
$miss = $need | Where-Object { -not (Test-Path (Join-Path $rt $_)) }
if ($miss) { Write-Host "缺：$($miss -join ', ')"; exit 2 }
Write-Host 'bundle OK'; Get-ChildItem $rt -Directory | Where-Object Name -ne '_dl' | ForEach-Object { '{0,-14} {1,8:N0} MB' -f $_.Name, ((Get-ChildItem $_.FullName -Recurse -File | Measure-Object Length -Sum).Sum / 1MB) }
