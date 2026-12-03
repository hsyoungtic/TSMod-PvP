#requires -Version 5.1
<#
  一键启动 Title PvP 隔离双端本地测试。
  依次启动主机窗口、客机窗口，然后在前台运行文件桥（Ctrl+C 结束）。
  用法:
    pwsh -File .\start_pvp.ps1
    pwsh -File .\start_pvp.ps1 -Pak build\title_pvp_xxx\TitlePvP_P.pak
    pwsh -File .\start_pvp.ps1 -Pak build\title_pvp_xxx\TitlePvP_P.pak -Match docs\test-fixtures\demo-status.json -StatusBridge
    pwsh -File .\start_pvp.ps1 -AllSkills
    pwsh -File .\start_pvp.ps1 -SteamHost
    pwsh -File .\start_pvp.ps1 -SteamHost -NoDraft
    pwsh -File .\start_pvp.ps1 -SteamGuest
    pwsh -File .\start_pvp.ps1 -NoBridge
#>
[CmdletBinding()]
param(
    [string]$Pak,
    [string]$Match,
    [switch]$ChooseMatch,
    [string]$MatchDirectory,
    [switch]$NoDraft,
    [string]$DraftUrl = 'https://37njhcia072r01wwk6l.traesite.cn',
    [int]$DraftTimeoutMinutes = 180,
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
    [switch]$SteamHost,
    [switch]$SteamGuest,
    [UInt64]$SteamLobby,
    [UInt64]$SteamInviteFriend,
    [switch]$NoBridge
)

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if ($PSBoundParameters.ContainsKey('SteamLobby') -and -not $SteamLobby) { throw 'Steam 房间 ID 必须大于零' }
$steamPeer = $SteamGuest -or $SteamLobby -ne 0
$steamMode = $SteamHost -or $steamPeer
if (($SteamHost -and $steamPeer) -or ($SteamGuest -and $SteamLobby)) {
    throw '请选择 -SteamHost、-SteamGuest 或 -SteamLobby 中的一种'
}
if ($SteamInviteFriend -and -not $SteamHost) { throw '-SteamInviteFriend 仅用于 Steam 主机' }
if (($ChooseMatch -or $MatchDirectory) -and ($steamPeer -or $NoBridge)) {
    throw '-ChooseMatch 和 -MatchDirectory 仅用于主机房间桥'
}
$showMatchMenu = -not ($steamPeer -or $NoBridge) -and ($ChooseMatch -or $MatchDirectory -or -not $Match)
if ($NoDraft -and -not $SteamHost) { throw '-NoDraft 仅用于 Steam 主机' }
$useDraft = $SteamHost -and -not $NoDraft -and -not ($Match -or $ChooseMatch -or $MatchDirectory)
if ($steamMode) {
    if ($NoBridge -or $StockAiTargeting -or $NoNativeTurnBar) {
        throw 'Steam 跨机入口要求全技能桥、AI 选格和原版行动条'
    }
    if ($steamPeer -and $Match) { throw 'Steam 对局阵容由主机指定' }
    $AllSkills = $true
    $NativeTurnBar = $true
}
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
        if ($steamMode) {
            $latest = $latest | Where-Object {
                $module = Join-Path $_.FullName 'steam_pvp.py'
                (Test-Path -LiteralPath $module) -and
                    (Select-String -LiteralPath $module -SimpleMatch '"--all-skills"' -Quiet)
            }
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

$keystoneReady = $false
try {
    py -c "import keystone" 2>$null | Out-Null
    $keystoneReady = $LASTEXITCODE -eq 0
} catch { }
if (-not $keystoneReady) {
    Write-Host '缺少 keystone-engine，正在自动安装 0.9.2...' -ForegroundColor DarkYellow
    try { py -m pip install --disable-pip-version-check keystone-engine==0.9.2 } catch { }
    try {
        py -c "import keystone" 2>$null | Out-Null
        $keystoneReady = $LASTEXITCODE -eq 0
    } catch { }
    if (-not $keystoneReady) {
        Write-Host '当前 pip 源不可用，改用官方 PyPI 重试...' -ForegroundColor DarkYellow
        try { py -m pip install --disable-pip-version-check --index-url https://pypi.org/simple keystone-engine==0.9.2 } catch { }
        try {
            py -c "import keystone" 2>$null | Out-Null
            $keystoneReady = $LASTEXITCODE -eq 0
        } catch { }
    }
    if (-not $keystoneReady) {
        throw 'keystone-engine 自动安装失败，请手动运行 py -m pip install keystone-engine==0.9.2'
    }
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
if ($steamMode) {
    $steamPath = Join-Path $buildDir 'steam_pvp.py'
    if (-not (Test-Path -LiteralPath $steamPath) -or
            -not (Select-String -LiteralPath $steamPath -SimpleMatch '"--all-skills"' -Quiet)) {
        throw '构建缺少跨机全技能入口，请重新构建'
    }
}
if ($showMatchMenu) {
    $matchBridgePath = if ($SteamHost) { $steamPath } else { $bridgePath }
    if (-not (Select-String -LiteralPath $matchBridgePath -SimpleMatch '"--choose-match"' -Quiet)) {
        if ($ChooseMatch -or $MatchDirectory) { throw '构建缺少对局存档选择，请重新构建' }
        $showMatchMenu = $false
    }
}
$matchMenuOptions = @()
if ($showMatchMenu) { $matchMenuOptions += '--choose-match' }
if ($MatchDirectory) {
    $matchDirectoryPath = (Resolve-Path -LiteralPath $MatchDirectory).Path
    if (-not (Test-Path -LiteralPath $matchDirectoryPath -PathType Container)) {
        throw '-MatchDirectory 必须是目录'
    }
    $matchMenuOptions += '--match-directory', $matchDirectoryPath
}
$running = Get-Process 'TRIANGLE_STRATEGY-Win64-Shipping' -ErrorAction SilentlyContinue
if ($running) {
    throw '检测到游戏已在运行。请先关闭所有 Triangle Strategy 窗口再启动。'
}

if ($useDraft) {
    $downloads = (New-Object -ComObject Shell.Application).NameSpace('shell:Downloads').Self.Path
    if (-not $downloads -or -not (Test-Path -LiteralPath $downloads)) {
        $downloads = Join-Path $env:USERPROFILE 'Downloads'
    }
    $started = Get-Date
    Start-Process $DraftUrl
    Write-Host "已打开竞价页面：$DraftUrl" -ForegroundColor Cyan
    Write-Host '完成竞价或随机开局后点「下载 ZIP」，脚本会自动提取对局并启动游戏；加 -NoDraft 可恢复本地选择页。' -ForegroundColor DarkGray
    $deadline = $started.AddMinutes($DraftTimeoutMinutes)
    $archive = $null
    while ((Get-Date) -lt $deadline) {
        $candidate = Get-ChildItem -LiteralPath $downloads -Filter 'TSMod_TitlePvP*.zip' -File -ErrorAction SilentlyContinue |
            Where-Object { $_.LastWriteTime -ge $started.AddSeconds(-10) } |
            Sort-Object LastWriteTime -Descending | Select-Object -First 1
        if ($candidate -and $candidate.Length -gt 0) {
            $size = $candidate.Length
            Start-Sleep -Seconds 2
            $stable = Get-Item -LiteralPath $candidate.FullName -ErrorAction SilentlyContinue
            if ($stable -and $stable.Length -eq $size) { $archive = $stable; break }
        }
        Start-Sleep -Seconds 2
    }
    if (-not $archive) { throw "等待竞价导出超时（$DraftTimeoutMinutes 分钟）" }
    $handoff = Join-Path $PSScriptRoot 'build\draft_handoff'
    Remove-Item -Recurse -Force $handoff -ErrorAction SilentlyContinue
    Expand-Archive -LiteralPath $archive.FullName -DestinationPath $handoff -Force
    $matchFile = Get-ChildItem -LiteralPath $handoff -Filter 'TSMod_TitlePvP.match.json' -Recurse |
        Select-Object -First 1
    if (-not $matchFile) { throw '竞价压缩包里没有 TSMod_TitlePvP.match.json' }
    $Match = $matchFile.FullName
    $showMatchMenu = $false
    $matchMenuOptions = @()
    Write-Host "已读取竞价对局：$($archive.Name)" -ForegroundColor Green
}

if (-not $steamPeer) {
    if (-not $Match) { $Match = Join-Path $buildDir 'demo-teleport.json' }
    $matchPath = (Resolve-Path -LiteralPath $Match).Path
}

# 上一个启动脚本的残留桥会和新桥抢同一组 IPC 文件，必须先清理。
$staleBridges = Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
    Where-Object {
        ($_.CommandLine -like '*steam_game.py*' -and
            $_.CommandLine -like "*$hostBin*" -and $_.CommandLine -like "*$guestBin*") -or
        ($_.CommandLine -like '*steam_pvp.py*' -and
            ($_.CommandLine -like "*$hostBin*" -or $_.CommandLine -like "*$guestBin*"))
    }
foreach ($bridge in $staleBridges) {
    Write-Host "清理遗留文件桥进程 $($bridge.ProcessId)..." -ForegroundColor DarkYellow
    Stop-Process -Id $bridge.ProcessId -Force -ErrorAction SilentlyContinue
}
$keeperScript = Join-Path $PSScriptRoot 'mods/tavern_pvp/lab/focus_keepalive.ps1'

function Invoke-PvPBridge($BridgeFile, [string[]]$BridgeArguments) {
    $pwshExe = (Get-Process -Id $PID).Path
    $gameName = 'TRIANGLE_STRATEGY-Win64-Shipping.exe'
    $keeperArguments = "-NoProfile -ExecutionPolicy Bypass -File `"$keeperScript`""
    if (-not $steamPeer) {
        $hostExe = Join-Path $hostBin $gameName
        $keeperArguments += " -HostExe `"$hostExe`""
    }
    if (-not $SteamHost) {
        $guestExe = Join-Path $guestBin $gameName
        $keeperArguments += " -GuestExe `"$guestExe`""
    }
    $keeper = Start-Process $pwshExe -ArgumentList $keeperArguments -WindowStyle Hidden -PassThru
    try {
        py $BridgeFile @BridgeArguments
        if ($LASTEXITCODE -ne 0) { throw "PvP 房间桥退出，代码 $LASTEXITCODE" }
    } finally {
        Stop-Process -Id $keeper.Id -Force -ErrorAction SilentlyContinue
    }
}

# 原版 PAK 与实验目录可能跨磁盘，无法硬链接；为两个隔离运行时预先建立符号链接。
$gamePak = (py -c "import sys; sys.path.insert(0, 'tools'); import paths; print(paths.game_pak())" | Select-Object -Last 1)
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($gamePak)) {
    throw '无法定位原版游戏 PAK，请检查 tools/local_paths.json 或设置 TS_PAKS_DIR'
}
$gamePak = $gamePak.Trim()
$runtimes = if ($SteamHost) { @($hostRoot) } elseif ($steamPeer) { @($guestRoot) } else { @($hostRoot, $guestRoot) }
foreach ($runtime in $runtimes) {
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

$hostOptions = @()
$guestOptions = @('--peer')
$bridgeOptions = @('--native-attack', '--host-actions', '--lab-timers')
$bridgeOptions += $matchMenuOptions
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
if ($steamMode) {
    if ($SteamHost) {
        $runtimeOptions = $hostOptions
        $steamOptions = @('host', $matchPath, '--game-dir', $hostBin, '--all-skills')
        $steamOptions += $matchMenuOptions
        if ($SteamInviteFriend) { $steamOptions += '--invite-friend', "$SteamInviteFriend" }
    } else {
        $runtimeOptions = $guestOptions
        $steamOptions = @('join', '--game-dir', $guestBin, '--all-skills')
        if ($SteamGuest) { $steamOptions += '--invite' } else { $steamOptions += "$SteamLobby" }
    }
    Write-Host '启动 Steam 全技能隔离运行时，请保持本窗口运行。' -ForegroundColor Cyan
    py mods/tavern_pvp/lab/lab.py launch title-pvp --test-pak $pakPath @runtimeOptions
    if ($LASTEXITCODE -ne 0) { throw 'Steam 隔离运行时启动失败' }
    Invoke-PvPBridge $steamPath $steamOptions
    return
}

Write-Host '[1/3] 启动主机隔离运行时（首次会复制游戏资源，需要等待）...' -ForegroundColor Cyan
py mods/tavern_pvp/lab/lab.py launch title-pvp --test-pak $pakPath @hostOptions
if ($LASTEXITCODE -ne 0) { throw '主机启动失败' }

Write-Host '[2/3] 启动客机隔离运行时...' -ForegroundColor Cyan
py mods/tavern_pvp/lab/lab.py launch title-pvp --test-pak $pakPath @guestOptions
if ($LASTEXITCODE -ne 0) { throw '客机启动失败' }

if ($showMatchMenu -and (Test-Path -LiteralPath (Join-Path $buildDir 'match_picker.html'))) {
    Write-Host '[3/3] 在浏览器的 PvP 页面选择对局存档，再从两端进入「自定义对战」。' -ForegroundColor Cyan
} elseif ($showMatchMenu) {
    Write-Host '[3/3] 主机从「自定义对战」选择存档，客机随后加载同一份配置。' -ForegroundColor Cyan
} else {
    Write-Host '[3/3] 启动文件桥。两个窗口进入：自定义对战 -> Load Steam match -> 各点 Ready' -ForegroundColor Cyan
}
Write-Host '文件桥保持本窗口运行，Ctrl+C 结束。' -ForegroundColor Yellow
if ($NoBridge) { return }

Invoke-PvPBridge $bridgePath (@($matchPath, $hostBin, $guestBin) + $bridgeOptions)
