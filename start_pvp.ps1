#requires -Version 5.1
<#
  一键启动 Title PvP 隔离双端本地测试。
  依次启动主机窗口、客机窗口，然后在前台运行文件桥（Ctrl+C 结束）。
  用法:
    pwsh -File .\start_pvp.ps1
    pwsh -File .\start_pvp.ps1 -Pak build\title_pvp_xxx\TitlePvP_P.pak
    pwsh -File .\start_pvp.ps1 -Pak build\title_pvp_xxx\TitlePvP_P.pak -Match docs\test-fixtures\demo-status.json -StatusBridge
    pwsh -File .\start_pvp.ps1 -AllSkills
    pwsh -File .\start_pvp.ps1 -NoBridge
#>
[CmdletBinding()]
param(
    [string]$Pak,
    [string]$Match,
    [switch]$StatusBridge,
    [switch]$BuffRead,
    [switch]$SkillBridge,
    [switch]$IceWalls,
    [switch]$NoIceWalls,
    [switch]$FieldBridges,
    [switch]$AllSkills,
    [switch]$TurnPreview,
    [switch]$NativeTurnBar,
    [switch]$NoNativeTurnBar,
    [switch]$StockAiTargeting,
    [switch]$NoBridge
)

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if ($AllSkills) {
    $FieldBridges = $true
    $StatusBridge = $true
    $BuffRead = $true
}
if (($IceWalls -or $FieldBridges) -and $NoIceWalls) { throw '场地对象启用与禁用参数互斥' }
if ($NativeTurnBar -and $NoNativeTurnBar) { throw '行动条启用与禁用参数互斥' }

if (-not $Pak) {
    $handoff = 'build/title_pvp_ready_handoff/TitlePvP_P.pak'
    $latest = Get-ChildItem -Path build -Directory -Filter 'title_pvp_*' |
        Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'TitlePvP_P.pak') } |
        Sort-Object LastWriteTime -Descending
    if ($AllSkills) {
        $latest = $latest | Where-Object {
            $module = Join-Path $_.FullName 'field_bridge_section.py'
            (Test-Path -LiteralPath $module) -and
                (Select-String -LiteralPath $module -Pattern '^ALL_SKILLS_SUPPORTED = True$' -Quiet)
        }
        if (-not $latest) { throw '未找到支持组合技能的构建，请先重新构建' }
    }
    $default = $latest | Where-Object {
        $module = Join-Path $_.FullName 'turn_preview_lab.py'
        (Test-Path -LiteralPath $module) -and
            (Select-String -LiteralPath $module -Pattern '^TURN_BAR_DEFAULT = True$' -Quiet)
    } | Select-Object -First 1
    if ($default) {
        $Pak = Join-Path $default.FullName 'TitlePvP_P.pak'
    } elseif (-not $AllSkills -and (Test-Path -LiteralPath $handoff)) {
        $Pak = $handoff
    } else {
        $latest = $latest | Select-Object -First 1
        if (-not $latest) {
            throw '未找到包含 TitlePvP_P.pak 的构建目录，请先构建或用 -Pak 指定'
        }
        $Pak = Join-Path $latest.FullName 'TitlePvP_P.pak'
    }
}

if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
    throw '未找到 py 启动器，需要 Python 3.11+'
}

$pakPath = (Resolve-Path -LiteralPath $Pak).Path
Write-Host "使用构建：$pakPath" -ForegroundColor DarkGray
$buildDir = Split-Path $pakPath -Parent
$fieldModule = Join-Path $buildDir 'field_bridge_section.py'
$supportsCombinedSkills = (Test-Path -LiteralPath $fieldModule) -and
    (Select-String -LiteralPath $fieldModule -Pattern '^ALL_SKILLS_SUPPORTED = True$' -Quiet)
if (($AllSkills -or (($IceWalls -or $FieldBridges -or $SkillBridge) -and $StatusBridge) -or
        (($IceWalls -or $FieldBridges) -and ($BuffRead -or $SkillBridge))) -and -not $supportsCombinedSkills) {
    throw '当前构建缺少组合技能桥，请重新构建或选择支持组合技能的 PAK'
}
$wallModule = Join-Path $buildDir 'wall_hp_lab.py'
$defaultWalls = (Test-Path -LiteralPath $wallModule) -and
    (Select-String -LiteralPath $wallModule -Pattern '^ICE_WALLS_DEFAULT = True$' -Quiet)
$enableIceWalls = $IceWalls -or $FieldBridges -or ($defaultWalls -and -not ($NoIceWalls -or $StatusBridge -or $BuffRead -or $SkillBridge))
$turnModule = Join-Path $buildDir 'turn_preview_lab.py'
$defaultBar = (Test-Path -LiteralPath $turnModule) -and
    (Select-String -LiteralPath $turnModule -Pattern '^TURN_BAR_DEFAULT = True$' -Quiet)
if ($defaultBar -and -not $TurnPreview -and -not $NoNativeTurnBar) { $NativeTurnBar = $true }
if ($NativeTurnBar) { $TurnPreview = $true }
if ($TurnPreview -and -not $defaultBar -and ($enableIceWalls -or $StatusBridge -or $BuffRead -or $SkillBridge)) {
    throw '旧版行动预览需要独立的验证对局'
}
$hostRoot = Join-Path $PSScriptRoot 'build/pvp_lab/title-pvp/runtime'
$guestRoot = Join-Path $PSScriptRoot 'build/pvp_lab/title-pvp-peer/runtime'
$hostBin = Join-Path $hostRoot 'TRIANGLE_STRATEGY/Binaries/Win64'
$guestBin = Join-Path $guestRoot 'TRIANGLE_STRATEGY/Binaries/Win64'

$bridgePath = Join-Path $buildDir 'steam_game.py'
if (-not (Test-Path -LiteralPath $bridgePath)) {
    throw "构建目录缺少 steam_game.py：$buildDir"
}
if (-not $Match) { $Match = Join-Path $buildDir 'demo-teleport.json' }
$matchPath = (Resolve-Path -LiteralPath $Match).Path

$running = Get-Process 'TRIANGLE_STRATEGY-Win64-Shipping' -ErrorAction SilentlyContinue
if ($running) {
    throw '检测到游戏已在运行。请先关闭所有 Triangle Strategy 窗口再启动。'
}

# 上一个启动脚本的残留桥会和新桥抢同一组 IPC 文件，必须先清理。
$staleBridges = Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
    Where-Object {
        $_.CommandLine -like '*steam_game.py*' -and
        $_.CommandLine -like "*$hostBin*" -and $_.CommandLine -like "*$guestBin*"
    }
foreach ($bridge in $staleBridges) {
    Write-Host "清理遗留文件桥进程 $($bridge.ProcessId)..." -ForegroundColor DarkYellow
    Stop-Process -Id $bridge.ProcessId -Force -ErrorAction SilentlyContinue
}
$keeperScript = Join-Path $PSScriptRoot 'mods/tavern_pvp/lab/focus_keepalive.ps1'

# 原版 PAK 与实验目录可能跨磁盘，无法硬链接；为两个隔离运行时预先建立符号链接。
$gamePak = (py -c "import sys; sys.path.insert(0, 'tools'); import paths; print(paths.game_pak())" | Select-Object -Last 1)
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($gamePak)) {
    throw '无法定位原版游戏 PAK，请检查 tools/local_paths.json 或设置 TS_PAKS_DIR'
}
$gamePak = $gamePak.Trim()
foreach ($runtime in @($hostRoot, $guestRoot)) {
    $paks = Join-Path $runtime 'TRIANGLE_STRATEGY/Content/Paks'
    New-Item -ItemType Directory -Force -Path $paks | Out-Null
    $link = Join-Path $paks (Split-Path $gamePak -Leaf)
    if (-not (Test-Path -LiteralPath $link)) {
        try {
            New-Item -ItemType SymbolicLink -Path $link -Target $gamePak | Out-Null
        } catch {
            throw "无法创建原版 PAK 符号链接：$link`n请开启 Windows 开发者模式或以管理员身份运行。"
        }
    }
}

Write-Host '[1/3] 启动主机隔离运行时（首次会复制游戏资源，需要等待）...' -ForegroundColor Cyan
$hostOptions = @()
$guestOptions = @('--peer')
$bridgeOptions = @('--native-attack', '--host-actions', '--lab-timers')
if (-not $StockAiTargeting) {
    $hostOptions += '--optional-host'
    $bridgeOptions += '--optional-targets'
}
if ($StatusBridge) {
    $hostOptions += '--status-duration'
    $guestOptions += '--status-duration', '--status-write'
    $bridgeOptions += '--status-bridge'
}
if ($BuffRead -or $SkillBridge) {
    $hostOptions += '--buff-read'
    $guestOptions += '--buff-read'
    $bridgeOptions += '--effects-test', '--buff-read'
}
if ($SkillBridge -and -not $enableIceWalls) {
    $hostOptions += '--terrain-bridge'
    $guestOptions += '--terrain-bridge'
    $bridgeOptions += '--terrain-bridge'
}
if ($enableIceWalls) {
    $hostOptions += '--terrain-bridge'
    $guestOptions += '--terrain-bridge', '--wall-hp-probe'
    $bridgeOptions += '--effects-test', '--terrain-bridge', '--field-objects'
}
if ($FieldBridges) {
    if (-not (Test-Path -LiteralPath $fieldModule)) { throw '当前构建缺少场地登记桥' }
    $hostOptions += '--field-bridges'
    $guestOptions += '--field-bridges'
    $bridgeOptions += '--field-bridges'
}
if ($AllSkills) {
    $hostOptions += '--inventory-probe'
    $guestOptions += '--inventory-probe', '--overheal-bridge'
    $bridgeOptions += '--inventory-bridge', '--overheal-bridge'
    if (Select-String -LiteralPath $bridgePath -SimpleMatch '"--wind-sync"' -Quiet) {
        $bridgeOptions += '--wind-sync'
    }
    if (Select-String -LiteralPath $bridgePath -SimpleMatch '"--rain-sync"' -Quiet) {
        $bridgeOptions += '--rain-sync'
    }
}
if ($TurnPreview) {
    $hostOptions += '--turn-preview'
    $bridgeOptions += '--turn-preview'
    if (-not $defaultBar) { $bridgeOptions += '--effects-test' }
} elseif ($defaultBar) {
    $hostOptions += '--no-turn-preview'
}
if ($NativeTurnBar) {
    $guestOptions += '--turn-preview'
    $bridgeOptions += '--native-turn-bar'
} elseif ($defaultBar) {
    $guestOptions += '--no-turn-preview'
}
py mods/tavern_pvp/lab/lab.py launch title-pvp --test-pak $pakPath @hostOptions
if ($LASTEXITCODE -ne 0) { throw '主机启动失败' }

Write-Host '[2/3] 启动客机隔离运行时...' -ForegroundColor Cyan
py mods/tavern_pvp/lab/lab.py launch title-pvp --test-pak $pakPath @guestOptions
if ($LASTEXITCODE -ne 0) { throw '客机启动失败' }

Write-Host '[3/3] 启动文件桥。两个窗口进入：自定义对战 -> Load Steam match -> 各点 Ready' -ForegroundColor Cyan
Write-Host '文件桥保持本窗口运行，Ctrl+C 结束。' -ForegroundColor Yellow
if ($NoBridge) { return }

$pwshExe = (Get-Process -Id $PID).Path
$gameName = 'TRIANGLE_STRATEGY-Win64-Shipping.exe'
$hostExe = Join-Path $hostBin $gameName
$guestExe = Join-Path $guestBin $gameName
$keeper = Start-Process $pwshExe -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$keeperScript`" -HostExe `"$hostExe`" -GuestExe `"$guestExe`"" `
    -WindowStyle Hidden -PassThru
try {
    py $bridgePath $matchPath $hostBin $guestBin @bridgeOptions
    if ($LASTEXITCODE -ne 0) { throw "文件桥退出，代码 $LASTEXITCODE" }
} finally {
    Stop-Process -Id $keeper.Id -Force -ErrorAction SilentlyContinue
}
