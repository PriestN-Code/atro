# audit124 回歸（Windows 版）：彈出層／拉動邊緣／視窗大小。
# 用法：pwsh -NoProfile -File desktop\scripts\audit124.ps1 <talk|reel-std|reel-vert> [輸出資料夾]
# 夾具：預設 projects\20261103_小安預錄，可用 $env:A124_FIXTURE 覆寫；每次新 HOME＋乾淨夾具複本（放 <輸出>\_w_<模式>）。
# 逾時：$env:A124_TIMEOUT_MIN（預設 120 分）。只殺本次 Electron 行程樹。結果 <輸出>\audit124_<模式>.json
param(
  [Parameter(Mandatory = $true, Position = 0)][ValidateSet('talk', 'reel-std', 'reel-vert')][string]$Mode,
  [Parameter(Position = 1)][string]$Out
)
$ErrorActionPreference = 'Stop'
$R = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
if (-not $Out) { $Out = Join-Path $R '_build\audit124' }
New-Item -ItemType Directory -Force $Out | Out-Null
$Out = (Resolve-Path $Out).Path
$Fix = if ($env:A124_FIXTURE) { $env:A124_FIXTURE } else { Join-Path $R '..\..\projects\20261103_小安預錄' }
$Fix = (Resolve-Path $Fix).Path
$W = Join-Path $Out "_w_$Mode"
if (Test-Path $W) { Remove-Item -Recurse -Force $W }
New-Item -ItemType Directory -Force (Join-Path $W 'home') | Out-Null
Copy-Item -Recurse -Force $Fix (Join-Path $W 'proj')
$lay, $vl = switch ($Mode) { 'talk' { 'talk', 'std' } 'reel-std' { 'reel', 'std' } 'reel-vert' { 'reel', 'vert' } }
$env:EDITDESK_HOME = Join-Path $W 'home'; $env:EDITDESK_ZONE = $R; $env:EDITDESK_PROJECT = Join-Path $W 'proj'
$env:EDITDESK_LAYOUT = $lay; $env:EDITDESK_VLAY = $vl; $env:EDITDESK_AUDIT124TEST = '1'
$env:EDITDESK_BOOT = 'skip'; $env:EDITDESK_WIN = '1470x900'; $env:EDITDESK_AIFULL = 'allow'
$env:EDITDESK_PORT = if ($env:EDITDESK_PORT) { $env:EDITDESK_PORT } else { '8801' }
$env:EDITDESK_TEST_CHAT_CLI = Join-Path $R 'desktop\fixtures\fake_claude.js'
$env:NODE_PATH = Join-Path $R 'desktop\node_modules'
$el = Join-Path $R 'desktop\node_modules\electron\dist\electron.exe'
$log = Join-Path $W 'electron.log'
$p = Start-Process -FilePath $el -ArgumentList "`"$(Join-Path $R 'desktop')`"" -PassThru -WindowStyle Minimized -RedirectStandardOutput $log -RedirectStandardError "$log.err"
$deadline = (Get-Date).AddMinutes([int]($(if ($env:A124_TIMEOUT_MIN) { $env:A124_TIMEOUT_MIN } else { 120 })))
while (-not $p.HasExited -and (Get-Date) -lt $deadline) { Start-Sleep -Seconds 5 }
if (-not $p.HasExited) { Write-Host 'TIMEOUT'; & taskkill.exe /F /T /PID $p.Id *> $null }
Start-Sleep -Seconds 2
$lg = Join-Path $W 'home\logs'
Copy-Item (Join-Path $lg 'audit124.json') (Join-Path $Out "audit124_$Mode.json") -ErrorAction SilentlyContinue
Copy-Item (Join-Path $lg 'a124_progress.txt') (Join-Path $Out "a124_progress_$Mode.txt") -ErrorAction SilentlyContinue
$sh = Join-Path $Out "shots_$Mode"
if (Test-Path $sh) { Remove-Item -Recurse -Force $sh }
New-Item -ItemType Directory -Force $sh | Out-Null
Copy-Item (Join-Path $lg 'a124_*.png') $sh -ErrorAction SilentlyContinue
(Get-Content $log -Tail 20 -ErrorAction SilentlyContinue) + (Get-Content "$log.err" -Tail 20 -ErrorAction SilentlyContinue) | Set-Content (Join-Path $Out "electron_tail_$Mode.txt") -Encoding utf8
Remove-Item -Recurse -Force $W
Write-Host "done $Mode -> $Out"
