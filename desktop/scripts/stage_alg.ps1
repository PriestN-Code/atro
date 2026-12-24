# winpack：Windows（x64、MSVC）打包前把 atro-alg.exe 放進 runtime/alg/（Mac 版是 stage_alg.sh）。檢查任何一項不過就停（不要帶舊執行檔出貨）：
#   1. 重新 cargo build --release  2. 執行檔版號＝rust/Cargo.toml  3. core/ 裡所有走 alg_dispatch 的薄殼模組，執行檔指令清單都要有
# 用法：pwsh -NoProfile -File desktop\scripts\stage_alg.ps1；打包時由 desktop/scripts/before_pack.js（beforePack）在 Windows 機自動呼叫，不必手動先跑
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$env:PATH = "$env:USERPROFILE\.cargo\bin;$env:PATH"
# pubpack：執行檔不帶建置機路徑（panic 訊息／debug 資訊會把原始碼絕對路徑、使用者家目錄編進去）。
#   RUSTFLAGS 一設就會蓋掉 rust/.cargo/config.toml 的 target rustflags，所以 crt-static 要在這裡重列；
#   /PDBALTPATH 讓 PE 檔頭的 PDB 路徑只剩檔名。cargo／rustup 家目錄與 rustc sysroot 也一併 remap。
$rootR = (Join-Path $root 'rust')
$cargoHome = if ($env:CARGO_HOME) { $env:CARGO_HOME } else { Join-Path $env:USERPROFILE '.cargo' }
$rustupHome = if ($env:RUSTUP_HOME) { $env:RUSTUP_HOME } else { Join-Path $env:USERPROFILE '.rustup' }
$flags = @('-C', 'target-feature=+crt-static', '-C', 'link-arg=/PDBALTPATH:%_PDB%',
  "--remap-path-prefix=$($env:USERPROFILE)=/home",   # 先列較寬的，較具體的排後面（rustc 取最後一個符合的）
  "--remap-path-prefix=$rootR=/atro-src", "--remap-path-prefix=$cargoHome=/cargo", "--remap-path-prefix=$rustupHome=/rustup")
$oldRf = $env:RUSTFLAGS; $env:RUSTFLAGS = ($flags -join ' ')
if ($rootR -match '\s' -or $cargoHome -match '\s' -or $rustupHome -match '\s' -or $env:USERPROFILE -match '\s') {
  # RUSTFLAGS 以空白分隔，路徑含空白要改用 CARGO_ENCODED_RUSTFLAGS（0x1f 分隔）
  Remove-Item Env:RUSTFLAGS; $env:CARGO_ENCODED_RUSTFLAGS = ($flags -join [char]0x1f)
}
Push-Location $rootR; try { cargo build --release -p atro-alg; if ($LASTEXITCODE) { throw 'cargo build 失敗' } } finally { Pop-Location; $env:RUSTFLAGS = $oldRf; Remove-Item Env:CARGO_ENCODED_RUSTFLAGS -ErrorAction SilentlyContinue }
$bin = Join-Path $root 'rust\target\release\atro-alg.exe'
$want = [regex]::Match((Get-Content (Join-Path $root 'rust\Cargo.toml') -Raw -Encoding UTF8), '(?m)^version = "(.*?)"').Groups[1].Value
$ver = (& $bin version | Out-String) | ConvertFrom-Json
if ($ver.version -ne $want) { throw "版號不符：Cargo.toml $want／執行檔 $($ver.version)" }
foreach ($f in Get-ChildItem (Join-Path $root 'core\*.py')) {
  if (-not (Select-String -Path $f -Pattern '^    sys\.exit\(common\.alg_dispatch\(MODULE' -Quiet)) { continue }
  if ($ver.commands -notcontains $f.BaseName) { throw "執行檔沒有指令：$($f.BaseName)" }
}
$dst = Join-Path $root 'runtime\alg'; New-Item -ItemType Directory -Force $dst | Out-Null
Copy-Item $bin (Join-Path $dst 'atro-alg.exe') -Force
# pubfix1：atro-alg 專屬條款放在執行檔旁（Resources\alg\LICENSE-atro-alg），來源＝公開 overlay
$lic = Join-Path $root 'tools\public_export\overlay\root\LICENSE-atro-alg'
if (-not (Test-Path $lic) -or (Get-Item $lic).Length -eq 0) { throw "缺 $lic（atro-alg 條款），不出貨" }
Copy-Item $lic (Join-Path $dst 'LICENSE-atro-alg') -Force
Write-Host ("已放進 runtime\alg\atro-alg.exe（版本 {0}，{1:N2} MB）" -f $ver.version, ((Get-Item $bin).Length / 1MB))
