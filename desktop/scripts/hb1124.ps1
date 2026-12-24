# hb1124 真人行為驗證啟動器（Windows）。只測不修；每次跑用新的時間戳資料夾、不刪舊的。
# 用法：pwsh -NoProfile -File desktop\scripts\hb1124.ps1 <P01|P02|…> [-Role novice|expert] [-Layout talk|reel-std|reel-vert] [-Phase 1|2|3 -Dir <既有產物夾>] [-Seed 1124]
# 產物：_build\hb1124\<路徑>_<時間戳>\{home, proj, projects, shots, result.json, electron.log}
# P01 不帶專案（全新 HOME、不跳過啟動框）；其他路徑預設帶夾具複本 proj。P11：同一 HOME／proj 分階段多次啟動（-Phase 2 -Dir 上次的資料夾）。
param(
  [Parameter(Mandatory = $true, Position = 0)][string]$Id,
  [string]$Role = '', [string]$Layout = 'talk', [int]$Phase = 1, [string]$Dir = '', [int]$Seed = 1124,
  [int]$TimeoutMin = 25, [string]$Port = '8811', [string]$BootSecs = '5', [string]$Win = '1470x900', [switch]$NoProject, [string]$Hold = '', [switch]$Clean, [string]$Mat = '', [string]$Pos = 'left', [string]$Boot = 'show', [string]$Src = ''
)
$ErrorActionPreference = 'Stop'
$R = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$Fix = (Resolve-Path (Join-Path $R '..\..\projects\20261103_小安預錄')).Path
if ($Src) { $Fix = (Resolve-Path $Src).Path }   # -Src：改用別的專案複本（例如已完整分析過的）當來源，只讀
$base = Join-Path $R '_build\hb1124'
New-Item -ItemType Directory -Force $base | Out-Null
if ($Dir) { $W = (Resolve-Path $Dir).Path } else { $W = Join-Path $base ("{0}_{1}" -f $Id, (Get-Date -Format 'yyyyMMdd_HHmmss')); New-Item -ItemType Directory -Force $W | Out-Null }
New-Item -ItemType Directory -Force (Join-Path $W 'home'), (Join-Path $W 'projects'), (Join-Path $W 'shots') | Out-Null
$proj = Join-Path $W 'proj'
if (-not (Test-Path $proj)) {   # 夾具只讀；每次跑一份新複本。-Clean＝排除 run_state.json 與 run_logs（排除式複製，不刪任何檔）
  if ($Clean) { robocopy $Fix $proj /E /XF run_state.json /XD run_logs /NFL /NDL /NJH /NJS /NP | Out-Null; $global:LASTEXITCODE = 0 } else { Copy-Item -Recurse -Force $Fix $proj }
}
$env:EDITDESK_HOME = Join-Path $W 'home'; $env:EDITDESK_ZONE = $R; $env:EDITDESK_PROJECTS = Join-Path $W 'projects'
$env:EDITDESK_HB1124TEST = $Id; $env:HB_OUT = $W; $env:HB_PROJ = $proj; $env:HB_SEED = "$Seed"; $env:HB_PHASE = "$Phase"; $env:HB_POS = $Pos; $env:HB_MAT = $Mat
if ($Role) { $env:HB_ROLE = $Role } else { $env:HB_ROLE = $null }
if ($Hold) { $env:HB_HOLD = $Hold }
$env:EDITDESK_BOOT = $Boot; $env:FAKE_CLAUDE_LOG = (Join-Path $W 'fake_claude.log'); $env:EDITDESK_BOOT_SECS = $BootSecs; $env:EDITDESK_WIN = $Win; $env:EDITDESK_AIFULL = 'allow'; $env:EDITDESK_PORT = $Port
$env:EDITDESK_TEST_CHAT_CLI = Join-Path $R 'desktop\fixtures\fake_claude.js'
$env:NODE_PATH = '<工作區>'
if ($Id -notin @('P01', 'P01B') -and -not $NoProject) {
  $env:EDITDESK_PROJECT = $proj
  $lay, $vl = switch ($Layout) { 'talk' { 'talk', 'std' } 'reel-std' { 'reel', 'std' } 'reel-vert' { 'reel', 'vert' } default { 'talk', 'std' } }
  $env:EDITDESK_LAYOUT = $lay; $env:EDITDESK_VLAY = $vl
} else { $env:EDITDESK_PROJECT = $null; $env:EDITDESK_LAYOUT = $null; $env:EDITDESK_VLAY = $null }
$el = Join-Path $env:NODE_PATH 'electron\dist\electron.exe'
$log = Join-Path $W ("electron_p{0}.log" -f $Phase)
$p = Start-Process -FilePath $el -ArgumentList "`"$(Join-Path $R 'desktop')`"" -PassThru -WindowStyle Normal -RedirectStandardOutput $log -RedirectStandardError "$log.err"
"START pid=$($p.Id) dir=$W"
$deadline = (Get-Date).AddMinutes($TimeoutMin)
while (-not $p.HasExited -and (Get-Date) -lt $deadline) { Start-Sleep -Seconds 3 }
if (-not $p.HasExited) { 'TIMEOUT -> 只殺本次行程樹'; & taskkill.exe /F /T /PID $p.Id *> $null }
Start-Sleep -Seconds 2
"DONE exit=$($p.ExitCode) result=$(Join-Path $W 'result.json')"
