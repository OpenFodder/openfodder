[CmdletBinding()]
param(
    [ValidateSet("coop", "deathmatch", "squad-deathmatch", "rescue-prisoner", "avatar-deathmatch", "team-avatar")]
    [string]$Mode = "deathmatch",

    [string]$RemoteHost = "127.0.0.1",
    [int]$Player1Port = 7000,
    [int]$Player2Port = 7001,
    [int]$Seed = 4919,
    [int]$KillLimit = 10,
    [int]$TimeLimit = 0,
    [int]$TeamSize = 1,
    [ValidateSet("small", "medium", "large")]
    [string]$MapSize = "medium",
    [ValidateSet("random", "jungle", "desert", "ice", "moors")]
    [string]$Terrain = "jungle",
    [ValidateSet("none", "light", "armed", "tanks", "mixed")]
    [string]$Vehicles = "none",
    [ValidateSet("low", "normal", "high")]
    [string]$Pickups = "normal",
    [ValidateSet("sparse", "normal", "dense", "heavy")]
    [string]$Cover = "normal",
    [string]$Campaign = "Cannon Fodder",
    [int]$Mission = 1,
    [int]$WindowScale = 0,
    [string]$ExePath = "",
    [switch]$DirectStart,
    [switch]$Fullscreen,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$RunDir = Join-Path $RepoRoot "Run"

if (-not (Test-Path -LiteralPath $RunDir)) {
    throw "Run directory not found: $RunDir"
}

if ([string]::IsNullOrWhiteSpace($ExePath)) {
    $ExePath = Join-Path $RunDir "Debug\openfodder.exe"
}

if ([string]::IsNullOrWhiteSpace($ExePath) -or -not (Test-Path -LiteralPath $ExePath)) {
    throw "OpenFodder executable not found: $ExePath"
}

function Format-ArgumentList {
    param([object[]]$Arguments)

    ($Arguments | ForEach-Object {
        $Value = [string]$_

        if ($Value -match '[\s"]') {
            '"' + $Value.Replace('\', '\\').Replace('"', '\"') + '"'
        }
        else {
            $Value
        }
    }) -join ' '
}

function Start-OpenFodderPlayer {
    param(
        [int]$Player,
        [int]$LocalPort,
        [int]$RemotePort,
        [string]$MenuStart,
        [object[]]$CommonArgs
    )

    $Args = @(
        "--net-player", $Player,
        "--net-host", $RemoteHost,
        "--net-local-port", $LocalPort,
        "--net-port", $RemotePort
    ) + $CommonArgs

    if (-not [string]::IsNullOrWhiteSpace($MenuStart)) {
        $Args += @("--net-menu", $MenuStart)
    }

    $CommandLine = Format-ArgumentList $Args

    Write-Host "Player ${Player}: $ExePath $CommandLine"

    if ($DryRun) {
        return $null
    }

    Start-Process `
        -FilePath $ExePath `
        -ArgumentList $CommandLine `
        -WorkingDirectory $RunDir `
        -PassThru
}

$CommonArgs = @(
    "--net-mode", $Mode,
    "--net-seed", $Seed,
    "--net-kill-limit", $KillLimit,
    "--net-time-limit", $TimeLimit,
    "--net-team-size", $TeamSize,
    "--net-map-size", $MapSize,
    "--net-terrain", $Terrain,
    "--net-vehicles", $Vehicles,
    "--net-pickups", $Pickups,
    "--net-cover", $Cover,
    "--skipintro=true",
    "--skipservice=true",
    "--skiphill=true"
)

if ($DirectStart) {
    $CommonArgs += @("--campaign", $Campaign, "--mission", $Mission)
}

if (-not $Fullscreen) {
    $CommonArgs += "--window=true"
}

if ($WindowScale -gt 0) {
    $CommonArgs += @("--window-scale", $WindowScale)
}

if ($DirectStart) {
    $Player1MenuStart = ""
    $Player2MenuStart = ""
    $LaunchMode = "direct match"
}
else {
    $Player1MenuStart = "host-map-options"
    $Player2MenuStart = "join"
    $LaunchMode = "setup menu"
}

Write-Host "Launching local OpenFodder multiplayer ($LaunchMode)."
Write-Host "Mode: $Mode, seed: $Seed, map: $MapSize/$Terrain, cover: $Cover, vehicles: $Vehicles, pickups: $Pickups"
Write-Host "Ports: $Player1Port <-> $Player2Port"
if (-not $DirectStart) {
    Write-Host "Player 1 opens MAP OPTIONS; player 2 opens DIRECT CONNECT."
}

$Player1 = Start-OpenFodderPlayer -Player 1 -LocalPort $Player1Port -RemotePort $Player2Port -MenuStart $Player1MenuStart -CommonArgs $CommonArgs

if (-not $DryRun) {
    Start-Sleep -Milliseconds 750
}

$Player2 = Start-OpenFodderPlayer -Player 2 -LocalPort $Player2Port -RemotePort $Player1Port -MenuStart $Player2MenuStart -CommonArgs $CommonArgs

if (-not $DryRun) {
    Write-Host "Player 1 PID: $($Player1.Id)"
    Write-Host "Player 2 PID: $($Player2.Id)"
}
