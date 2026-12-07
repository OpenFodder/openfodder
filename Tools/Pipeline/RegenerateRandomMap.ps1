<#
.SYNOPSIS
Regenerate Run/random.map by running openfodder.exe's real random-map path.

.DESCRIPTION
This intentionally uses the executable instead of the old WSH/JScript harness,
so generated maps include the same scenario settings, retry path, materialized
tile layer, decor, sprites, and final Engine.mapSave() behavior as the game.
Temporarily enables mapgen_diagnostics.flag for context reports and final ice
charmaps, restoring the previous flag state when finished. Normal gameplay
does not write these diagnostics unless explicitly enabled.
#>

param(
    [uint32]$Seed = 1968570037,
    [int]$Width = 0,
    [int]$Height = 0,
    [string]$MapSize = '',
    [ValidatePattern('^[a-zA-Z0-9_]+$')]
    [string]$Profile = 'grammar_ice',
    [string]$AtlasPack,
    [string]$MapPath = (Join-Path (Split-Path -Parent (Split-Path -Parent $PSScriptRoot)) 'Run/random.map'),
    [string]$MetadataPath,
    [string]$ExePath = (Join-Path (Split-Path -Parent (Split-Path -Parent $PSScriptRoot)) 'Run/openfodder.exe'),
    [switch]$FastTileIteration,
    [switch]$IceDebugDumps,
    [switch]$ProfileTimings,
    [ValidateSet('Auto', 'Jit', 'Interpreter')][string]$ScriptRuntime = 'Auto',
    [string]$Script = '',
    [switch]$UseV1,
    [ValidateSet('', 'deathmatch', 'squad-deathmatch', 'rescue-prisoner')]
    [string]$MultiplayerMode = '',
    [ValidateSet('none', 'light', 'armed', 'tanks', 'mixed')][string]$Vehicles = 'none',
    [ValidateSet('low', 'normal', 'high')][string]$Pickups = 'normal',
    [ValidateSet('sparse', 'normal', 'dense', 'heavy')][string]$Cover = 'normal',
    [ValidateRange(1, 3600)][int]$TimeoutSeconds = 300,
    [switch]$NoHeadless,
    [ValidateSet('Amiga', 'PC', '3DO', 'SNES')][string]$Platform = 'Amiga'
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'MapGenArtifacts.ps1')

function Get-TerrainFromProfile {
    param([string]$Name)

    switch -Regex ($Name) {
        'beach|coast|^grammar_river_crossing$' { return 'beach' }
        'ice'      { return 'ice' }
        'desert'   { return 'desert' }
        'moor'     { return 'moors' }
        'interior' { return 'interior' }
        'afx'      { return 'amigaformat' }
        default    { return 'jungle' }
    }
}

function Get-TerrainSubFromTerrain {
    param([string]$Terrain)

    if($Terrain -eq 'beach') { return 1 }
    return 0
}

function Read-AsciiAt([byte[]]$Bytes, [int]$Offset, [int]$Length) {
    $end = $Offset
    $stop = $Offset + $Length
    while($end -lt $stop -and $Bytes[$end] -ne 0) { ++$end }
    return [Text.Encoding]::ASCII.GetString($Bytes, $Offset, $end - $Offset)
}

function Read-JsonFile {
    param([string]$Path)
    if(-not (Test-Path -LiteralPath $Path)) { return $null }
    try {
        return Get-Content -LiteralPath $Path -Raw | ConvertFrom-Json
    } catch {
        return $null
    }
}

function Get-CharmapSize {
    param([string]$Path)
    if(-not (Test-Path -LiteralPath $Path)) { return $null }

    $width = 0
    $height = 0
    $headerWidth = 0
    $headerHeight = 0
    $validRows = $true
    foreach($line in [IO.File]::ReadLines($Path)) {
        if($line.StartsWith('# Size:')) {
            $parts = ($line.Substring(7).Trim()).Split('x')
            if($parts.Count -eq 2) {
                $headerWidth = [int]$parts[0]
                $headerHeight = [int]$parts[1]
            }
            continue
        }
        # '#' is the snow/ground terrain symbol, so data rows commonly begin
        # with it. Only skip the two descriptive header records; treating all
        # leading-# rows as comments makes valid ice charmaps appear shorter
        # than their declared height and prevents the sidecar from copying.
        if($line.StartsWith('# Ice char map ') -or
            $line.StartsWith('# Chars:') -or
            [string]::IsNullOrWhiteSpace($line)) {
            continue
        }
        if($width -eq 0) {
            $width = $line.Length
        } elseif($line.Length -ne $width) {
            $validRows = $false
        }
        ++$height
    }

    if(-not $validRows -or $width -le 0 -or $height -le 0) {
        return $null
    }

    if($headerWidth -gt 0 -and $headerHeight -gt 0 -and
        ($width -ne $headerWidth -or $height -ne $headerHeight)) {
        return $null
    }

    if($width -gt 0 -and $height -gt 0) {
        return [ordered]@{ width = $width; height = $height }
    }
    return $null
}

function Copy-IceCharmapForMap {
    param(
        [string]$RunDir,
        [string]$DestinationMapPath,
        [uint32]$RequestedSeed,
        [Nullable[uint32]]$SelectedSeed,
        [int]$Width,
        [int]$Height,
        [DateTime]$StartedAt
    )

    $candidates = @()
    if($SelectedSeed -ne $null) {
        $selectedSeedValue = [uint32]$SelectedSeed
        $selectedPath = Join-Path $RunDir ("icecharmap_{0}.txt" -f $selectedSeedValue)
        if(Test-Path -LiteralPath $selectedPath) {
            $candidates += Get-Item -LiteralPath $selectedPath
        }
    } else {
        $requestedPath = Join-Path $RunDir ("icecharmap_{0}.txt" -f $RequestedSeed)
        if(Test-Path -LiteralPath $requestedPath) {
            $candidates += Get-Item -LiteralPath $requestedPath
        }

        $recent = Get-ChildItem -LiteralPath $RunDir -Filter 'icecharmap_*.txt' |
            Where-Object { $_.LastWriteTime -ge $StartedAt.AddSeconds(-2) } |
            Sort-Object LastWriteTime -Descending
        $candidates += $recent
    }

    $seen = @{}
    foreach($candidate in $candidates) {
        if($seen.ContainsKey($candidate.FullName)) { continue }
        $seen[$candidate.FullName] = $true

        if($candidate.LastWriteTime -lt $StartedAt.AddSeconds(-2)) { continue }
        $size = Get-CharmapSize -Path $candidate.FullName
        if(-not $size -or $size.width -ne $Width -or $size.height -ne $Height) {
            continue
        }

        $dest = [IO.Path]::ChangeExtension($DestinationMapPath, '.icecharmap.txt')
        Copy-Item -LiteralPath $candidate.FullName -Destination $dest -Force
        return [ordered]@{
            sourcePath = $candidate.FullName
            path = $dest
            width = $size.width
            height = $size.height
        }
    }

    return $null
}

$projectRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$runDir = Join-Path $projectRoot 'Run'
$MapPath = [IO.Path]::GetFullPath($MapPath)
$ExePath = [IO.Path]::GetFullPath($ExePath)
if(-not $MetadataPath) {
    $MetadataPath = [IO.Path]::ChangeExtension($MapPath, '.mapgen.json')
} else {
    $MetadataPath = [IO.Path]::GetFullPath($MetadataPath)
}

if(-not (Test-Path -LiteralPath $ExePath)) {
    throw "openfodder.exe not found: $ExePath"
}

if(-not (Test-Path -LiteralPath $runDir)) {
    throw "Run directory not found: $runDir"
}

$terrain = Get-TerrainFromProfile $Profile
$terrainSub = Get-TerrainSubFromTerrain $terrain
$engine = if($Profile -like 'cf2_*') { 'cf2' } else { 'cf1' }
$engineTerrain = if($terrain -in @('interior', 'amigaformat')) { 'jungle' } else { $terrain }
$saveStem = 'mapgen_stage_' + [Guid]::NewGuid().ToString('N')
$lockPath = Join-Path $runDir 'mapgen_generation.lock'
$generationLock = [IO.File]::Open($lockPath, 'OpenOrCreate', 'ReadWrite', 'None')
$previousFlags = @{}
$process = $null
try {

$args = @(
    '--appveyor',
    '--random-save', $saveStem,
    '--random-seed', [string]$Seed,
    '--random-tileset', $engineTerrain,
    '--random-profile', $Profile,
    ('--' + $Platform.ToLowerInvariant()),
    '--engine', $engine,
    '--skipintro',
    '--skipbriefing',
    '--skipservice',
    '--skiphill',
    '--disable-intro-video',
    '--nosound'
)

if(-not [string]::IsNullOrWhiteSpace($MapSize)) {
    $args += @('--random-map-size', $MapSize)
}
if($Script) { $args += @('--script', $Script) }
if($AtlasPack) { $args += @('--atlas-pack', $AtlasPack) }
if($MultiplayerMode) {
    if($Script) { throw 'Use MultiplayerMode without a custom Script' }
    $args += @('--script', 'multiplayer.js', '--net-mode', $MultiplayerMode,
        '--net-seed', [string]$Seed, '--net-terrain', $terrain,
        '--net-vehicles', $Vehicles, '--net-pickups', $Pickups, '--net-cover', $Cover)
    if($MapSize) { $args += @('--net-map-size', $MapSize) }
}

if($terrainSub -ne 0) {
    $args += @('--random-subtileset', [string]$terrainSub)
}

if(-not $NoHeadless) {
    $args += '--headless'
}

$generatedPath = Join-Path $runDir ($saveStem + '.map')
$generatedSptPath = Join-Path $runDir ($saveStem + '.spt')
$contextMetadataPath = Join-Path $runDir ("mapgen_context_{0}.json" -f $Seed)
$failurePath = Join-Path $runDir ("mapgen_failure_{0}.json" -f $Seed)
$fastTileIterationFlagPath = Join-Path $runDir 'mapgen_fast_tile_iteration.flag'
$iceDebugDumpsFlagPath = Join-Path $runDir 'mapgen_ice_debug_dumps.flag'
$profileTimingsFlagPath = Join-Path $runDir 'mapgen_profile_timings.flag'
$diagnosticsFlagPath = Join-Path $runDir 'mapgen_diagnostics.flag'
$managedFlagPaths = @($fastTileIterationFlagPath, $iceDebugDumpsFlagPath, $profileTimingsFlagPath, $diagnosticsFlagPath)
$managedFlagPaths += @((Join-Path $runDir 'mapgen_jit.flag'), (Join-Path $runDir 'mapgen_interpreter.flag'))
if($UseV1) { $managedFlagPaths += (Join-Path $runDir 'mapgen_use_v1.flag') }
foreach($stalePath in @($generatedPath, $generatedSptPath, $contextMetadataPath, $failurePath)) {
    if(Test-Path -LiteralPath $stalePath) {
        Remove-Item -LiteralPath $stalePath -Force
    }
}
foreach($flagPath in $managedFlagPaths) {
    $previousFlags[$flagPath] = if(Test-Path -LiteralPath $flagPath) { ,[IO.File]::ReadAllBytes($flagPath) } else { $null }
    if(Test-Path -LiteralPath $flagPath) {
        Remove-Item -LiteralPath $flagPath -Force
    }
}

Set-Content -LiteralPath $diagnosticsFlagPath -Value '1' -Encoding ASCII
if($FastTileIteration) {
    Set-Content -LiteralPath $fastTileIterationFlagPath -Value '1' -Encoding ASCII
}
if($IceDebugDumps) {
    Set-Content -LiteralPath $iceDebugDumpsFlagPath -Value '1' -Encoding ASCII
}
if($ProfileTimings) {
    Set-Content -LiteralPath $profileTimingsFlagPath -Value '1' -Encoding ASCII
}
if($UseV1) { Set-Content -LiteralPath (Join-Path $runDir 'mapgen_use_v1.flag') -Value '1' -Encoding ASCII }
if($ScriptRuntime -eq 'Jit') { Set-Content -LiteralPath (Join-Path $runDir 'mapgen_jit.flag') -Value '1' -Encoding ASCII }
if($ScriptRuntime -eq 'Interpreter') { Set-Content -LiteralPath (Join-Path $runDir 'mapgen_interpreter.flag') -Value '1' -Encoding ASCII }
$replay = Get-MapGenInputManifest -ProjectRoot $projectRoot -Executable $ExePath -Command $args
Push-Location $runDir
try {
    $runStartedAt = Get-Date
    $process = New-Object Diagnostics.Process
    $process.StartInfo.FileName = $ExePath
    $process.StartInfo.WorkingDirectory = $runDir
    $process.StartInfo.UseShellExecute = $false
    $process.StartInfo.CreateNoWindow = $true
    $process.StartInfo.RedirectStandardOutput = $true
    $process.StartInfo.RedirectStandardError = $true
    # Quote Windows argv directly; there is no intervening shell.
    $process.StartInfo.Arguments = (($args | ForEach-Object {
        '"' + (([string]$_ -replace '(\\*)"', '$1$1\"') -replace '(\\+)$', '$1$1') + '"'
    }) -join ' ')
    $null = $process.Start()
    $stdout = $process.StandardOutput.ReadToEndAsync()
    $stderr = $process.StandardError.ReadToEndAsync()
    if(-not $process.WaitForExit($TimeoutSeconds * 1000)) {
        $process.Kill()
        $process.WaitForExit()
        throw "openfodder.exe exceeded $TimeoutSeconds seconds"
    }
    $process.WaitForExit()
    Write-Output $stdout.Result
    Write-Output $stderr.Result
    if($process.ExitCode -ne 0) {
        throw "openfodder.exe failed with exit code $($process.ExitCode)"
    }
} finally {
    if($process) {
        if(-not $process.HasExited) { $process.Kill(); $process.WaitForExit() }
        $process.Dispose()
    }
    Pop-Location
}

if(-not (Test-Path -LiteralPath $generatedPath)) {
    throw "Expected generated map missing: $generatedPath"
}

$SptPath = [IO.Path]::ChangeExtension($MapPath, '.spt')
if(-not (Test-Path -LiteralPath $generatedSptPath)) {
    throw "Expected generated sprite file missing: $generatedSptPath"
}

$bytes = [System.IO.File]::ReadAllBytes($generatedPath)
if($bytes.Length -lt 0x60) {
    throw "Generated map header too small: $MapPath"
}

$actualWidth = ($bytes[0x54] -shl 8) -bor $bytes[0x55]
$actualHeight = ($bytes[0x56] -shl 8) -bor $bytes[0x57]
$baseTileset = Read-AsciiAt $bytes 0x00 11
$subTileset = Read-AsciiAt $bytes 0x10 11
if(($Width -gt 0 -and $actualWidth -ne $Width) -or ($Height -gt 0 -and $actualHeight -ne $Height)) {
    throw "Generated dimensions ${actualWidth}x${actualHeight}, expected ${Width}x${Height}. Use the exe's random-map options or update the requested size."
}

$contextMetadata = Read-JsonFile -Path $contextMetadataPath
$expectedProfile = $Profile
if($MultiplayerMode) {
    $expectedProfile = if($terrain -eq 'ice') { 'pvp_balanced_ice' } elseif($terrain -eq 'beach') { 'pvp_beach_jungle' } else { 'pvp_balanced_jungle' }
}
if(-not $contextMetadata -or $contextMetadata.requestedSeed -ne $Seed -or
    $contextMetadata.width -ne $actualWidth -or $contextMetadata.height -ne $actualHeight -or
    $contextMetadata.profile -ne $expectedProfile) {
    throw 'Missing or mismatched current generation metadata'
}
if(-not $contextMetadata.materialized -or -not $contextMetadata.liveValidation -or
    $contextMetadata.liveValidation.ok -ne $true -or
    (-not $FastTileIteration -and $contextMetadata.liveValidation.skipped) -or
    $contextMetadata.acceptedSeedReport.planValidation.ok -ne $true) {
    throw ('MapGen final validation failed: ' + (@($contextMetadata.liveValidation.reasons) -join ', '))
}

$selectedSeed = $null
if($contextMetadata -and $contextMetadata.selectedSeed -ne $null) {
    $selectedSeed = [uint32]$contextMetadata.selectedSeed
}

$charmapInfo = $null
if($terrain -eq 'ice') {
    $charmapInfo = Copy-IceCharmapForMap -RunDir $runDir -DestinationMapPath $generatedPath -RequestedSeed $Seed -SelectedSeed $selectedSeed -Width $actualWidth -Height $actualHeight -StartedAt $runStartedAt
}

$metadataParent = Split-Path -Parent $MetadataPath
if($metadataParent -and -not (Test-Path -LiteralPath $metadataParent)) {
    New-Item -ItemType Directory -Path $metadataParent -Force | Out-Null
}

$metadata = [ordered]@{
    replay = $replay
    generatedAtUtc = [DateTime]::UtcNow.ToString('o')
    mapPath = $MapPath
    metadataPath = $MetadataPath
    executable = $ExePath
    command = $args
    random = [ordered]@{
        seed = $Seed
        selectedSeed = $selectedSeed
        selectedAttempt = if($contextMetadata) { $contextMetadata.selectedAttempt } else { $null }
        profile = $Profile
        engine = $engine
        atlasPack = $AtlasPack
        terrain = $terrain
        terrainSub = $terrainSub
        mapSize = $MapSize
        mapgenProfile = $Profile
        mode = if($MultiplayerMode) { 'multiplayer' } else { 'campaign' }
        multiplayerMode = $MultiplayerMode
        requestedWidth = $Width
        requestedHeight = $Height
        headless = -not [bool]$NoHeadless
        fastTileIteration = [bool]$FastTileIteration
        iceDebugDumps = [bool]$IceDebugDumps
        profileTimings = [bool]$ProfileTimings
    }
    output = [ordered]@{
        sizeBytes = $bytes.Length
        width = $actualWidth
        height = $actualHeight
        baseTileset = $baseTileset
        subTileset = $subTileset
        sptPath = $SptPath
        charmapPath = if($charmapInfo) { [IO.Path]::ChangeExtension($MapPath, '.icecharmap.txt') } else { $null }
        charmapSourcePath = if($charmapInfo) { $charmapInfo.sourcePath } else { $null }
    }
    retry = if($contextMetadata) { $contextMetadata.retry } else { $null }
    context = if($contextMetadata) { $contextMetadata } else { $null }
}

$replay.requestedSeed = $Seed
$replay.scriptRuntime = [ordered]@{ name = $contextMetadata.scriptRuntime }
if($contextMetadata.scriptRuntimeLibrary) {
    $replay.scriptRuntime.library = [ordered]@{
        path = $contextMetadata.scriptRuntimeLibrary
        sha256 = (Get-FileHash -LiteralPath $contextMetadata.scriptRuntimeLibrary).Hash.ToLowerInvariant()
    }
}
$replay.selectedSeed = $selectedSeed
$replay.effectiveSettings = $contextMetadata.runtimeSettings
$replay.outputs = [ordered]@{
    map = (Get-FileHash -LiteralPath $generatedPath).Hash.ToLowerInvariant()
    sprites = (Get-FileHash -LiteralPath $generatedSptPath).Hash.ToLowerInvariant()
}
$stagedMetadata = Join-Path $runDir ($saveStem + '.mapgen.json')
$metadata | ConvertTo-Json -Depth 64 | Set-Content -LiteralPath $stagedMetadata -Encoding UTF8
$artifacts = [ordered]@{}
$artifacts[$MapPath] = $generatedPath
$artifacts[$SptPath] = $generatedSptPath
$artifacts[[IO.Path]::ChangeExtension($MapPath, '.icecharmap.txt')] = if($charmapInfo) { $charmapInfo.path } else { $null }
$artifacts[$MetadataPath] = $stagedMetadata
Publish-MapGenArtifacts -Artifacts $artifacts

Write-Output ("generated=$MapPath metadata=$MetadataPath size=$($bytes.Length) seed=$Seed profile=$Profile terrain=$terrain terrainSub=$terrainSub tiles=${baseTileset}/${subTileset} dims=${actualWidth}x${actualHeight} exe=$ExePath")

} catch {
    $diagnosticPath = [IO.Path]::ChangeExtension($MapPath, '.failure.json')
    New-Item -ItemType Directory -Path (Split-Path -Parent $diagnosticPath) -Force | Out-Null
    [ordered]@{ seed=$Seed; profile=$Profile; error=[string]$_;
        context=(Read-JsonFile -Path (Join-Path $runDir ("mapgen_context_{0}.json" -f $Seed)))
    } | ConvertTo-Json -Depth 64 | Set-Content -LiteralPath $diagnosticPath -Encoding UTF8
    throw
} finally {
    foreach($flagPath in $previousFlags.Keys) {
        if($null -ne $previousFlags[$flagPath]) {
            [IO.File]::WriteAllBytes($flagPath, $previousFlags[$flagPath])
        } elseif(Test-Path -LiteralPath $flagPath) {
            Remove-Item -LiteralPath $flagPath -Force
        }
    }
    foreach($extension in @('.map', '.spt', '.mapgen.json', '.icecharmap.txt', '.stdout.log', '.stderr.log')) {
        $stagedPath = Join-Path $runDir ($saveStem + $extension)
        if(Test-Path -LiteralPath $stagedPath) { Remove-Item -LiteralPath $stagedPath -Force }
    }
    $generationLock.Dispose()
}
