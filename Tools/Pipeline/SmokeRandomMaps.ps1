<#
.SYNOPSIS
Run random-map smoke batches through openfodder.exe and write JSON/Markdown reports.

.DESCRIPTION
This is the executable-backed smoke loop for generated campaign and multiplayer
maps. Both campaign and multiplayer use RegenerateRandomMap.ps1, including
strict final validation, staging, replay manifests, and timeout handling.

By default the script generates one seed and does not render, so it is safe for
quick checks. Use -SeedCount 100 for the full matrix and -RenderAll or
-RenderFailures when visual output is required.
#>

param(
    [ValidateSet('campaign', 'multiplayer', 'both')]
    [string]$Mode = 'campaign',

    [Alias('Profiles')]
    [string[]]$Profile = @('grammar_jungle', 'grammar_ice'),

    [Alias('MultiplayerModes')]
    [string[]]$MultiplayerMode = @('deathmatch', 'rescue-prisoner'),

    [Alias('MultiplayerTerrains')]
    [string[]]$MultiplayerTerrain = @('jungle', 'ice'),

    [ValidateSet('small', 'medium', 'large', 'extra-large')]
    [string]$MapSize = 'medium',

    [ValidateSet('none', 'light', 'armed', 'tanks', 'mixed')]
    [string]$Vehicles = 'none',

    [ValidateSet('low', 'normal', 'high')]
    [string]$Pickups = 'normal',

    [ValidateSet('sparse', 'normal', 'dense', 'heavy')]
    [string]$Cover = 'normal',

    [string[]]$Seeds = @(),
    [uint32]$SeedStart = 101,
    [int]$SeedCount = 0,

    [string]$OutputDir,

    [switch]$RenderAll,
    [switch]$RenderFailures,

    [ValidateSet('engine', 'powershell')]
    [string]$Renderer = 'engine',

    [switch]$RenderCoords,
    [switch]$RenderTileIds,
    [switch]$NoGameplayOverlay,
    [ValidateRange(1, 8)]
    [int]$RenderScale = 2,

    [int]$TimeoutSeconds = 180,
    [int]$RenderTimeoutSeconds = 180,

    [string]$ExePath,
    [switch]$NoAudit
)

$ErrorActionPreference = 'Stop'

$projectRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$runDir = Join-Path $projectRoot 'Run'
$mapsDirName = 'maps'
$rendersDirName = 'renders'
$reportName = 'SmokeRandomMaps'

if(-not $OutputDir) {
    $stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
    $OutputDir = Join-Path (Join-Path $projectRoot 'MapDumps/SmokeRandomMaps') $stamp
}

$OutputDir = [IO.Path]::GetFullPath($OutputDir)
$mapsDir = Join-Path $OutputDir $mapsDirName
$rendersDir = Join-Path $OutputDir $rendersDirName
$logsDir = Join-Path $OutputDir 'logs'
$jsonPath = Join-Path $OutputDir ($reportName + '.json')
$markdownPath = Join-Path $OutputDir ($reportName + '.md')
$auditJsonPath = Join-Path $OutputDir 'GeneratedTacticsAudit.json'
$auditMarkdownPath = Join-Path $OutputDir 'GeneratedTacticsAudit.md'

if(-not $ExePath) {
    $ExePath = Join-Path $runDir 'openfodder.exe'
}
$ExePath = [IO.Path]::GetFullPath($ExePath)

foreach($dir in @($OutputDir, $mapsDir, $rendersDir, $logsDir)) {
    if(-not (Test-Path -LiteralPath $dir)) {
        New-Item -ItemType Directory -Path $dir -Force | Out-Null
    }
}

if(-not (Test-Path -LiteralPath $ExePath)) {
    throw "openfodder.exe not found: $ExePath"
}
if(-not (Test-Path -LiteralPath $runDir)) {
    throw "Run directory not found: $runDir"
}

function Expand-ValueList {
    param([string[]]$Values)
    $out = @()
    foreach($value in $Values) {
        foreach($part in ([string]$value).Split(',')) {
            $trimmed = $part.Trim()
            if($trimmed) { $out += $trimmed }
        }
    }
    return $out
}

function Assert-ValueSet {
    param([string]$Name, [string[]]$Values, [string[]]$Allowed)
    foreach($value in $Values) {
        if($Allowed -notcontains $value) {
            throw "$Name '$value' is not valid. Allowed values: $($Allowed -join ', ')"
        }
    }
}

$Profile = Expand-ValueList $Profile
$MultiplayerMode = Expand-ValueList $MultiplayerMode
$MultiplayerTerrain = Expand-ValueList $MultiplayerTerrain
Assert-ValueSet 'MultiplayerMode' $MultiplayerMode @('deathmatch', 'squad-deathmatch', 'rescue-prisoner')
Assert-ValueSet 'MultiplayerTerrain' $MultiplayerTerrain @('jungle', 'beach', 'ice')

function Get-SafeName {
    param([string]$Value)
    return (($Value -replace '[^A-Za-z0-9_.-]+', '_') -replace '_+', '_').Trim('_')
}

function Get-TerrainSubFromTerrain {
    param([string]$Terrain)
    if($Terrain -eq 'beach') { return 1 }
    return 0
}

function Read-AsciiAt {
    param([byte[]]$Bytes, [int]$Offset, [int]$Length)
    $end = $Offset
    $stop = $Offset + $Length
    while($end -lt $stop -and $Bytes[$end] -ne 0) { ++$end }
    return [Text.Encoding]::ASCII.GetString($Bytes, $Offset, $end - $Offset)
}

function Read-MapInfo {
    param([string]$Path)
    if(-not (Test-Path -LiteralPath $Path)) {
        return $null
    }

    $bytes = [System.IO.File]::ReadAllBytes($Path)
    if($bytes.Length -lt 0x60) {
        return [ordered]@{
            sizeBytes = $bytes.Length
            width = 0
            height = 0
            baseTileset = ''
            subTileset = ''
            sptPath = $null
        }
    }

    $width = ([int]$bytes[0x54] -shl 8) -bor [int]$bytes[0x55]
    $height = ([int]$bytes[0x56] -shl 8) -bor [int]$bytes[0x57]
    $sptPath = [IO.Path]::ChangeExtension($Path, '.spt')

    return [ordered]@{
        sizeBytes = $bytes.Length
        width = $width
        height = $height
        baseTileset = Read-AsciiAt $bytes 0x00 11
        subTileset = Read-AsciiAt $bytes 0x10 11
        sptPath = if(Test-Path -LiteralPath $sptPath) { [IO.Path]::GetFullPath($sptPath) } else { $null }
    }
}

function Get-SeedList {
    $list = @()
    if($Seeds) {
        foreach($seedValue in $Seeds) {
            foreach($part in ([string]$seedValue).Split(',')) {
                $trimmed = $part.Trim()
                if($trimmed) {
                    $list += [uint32]$trimmed
                }
            }
        }
    }
    if($SeedCount -gt 0) {
        for($i = 0; $i -lt $SeedCount; ++$i) {
            $list += [uint32]($SeedStart + $i)
        }
    }
    if($list.Count -eq 0) {
        $list += $SeedStart
    }

    $seen = @{}
    $out = @()
    foreach($seed in $list) {
        $key = [string]$seed
        if($seen.ContainsKey($key)) { continue }
        $seen[$key] = $true
        $out += [uint32]$seed
    }
    return $out
}

function Quote-Arg {
    param([string]$Arg)
    if($null -eq $Arg) { return '""' }
    if($Arg -notmatch '[\s"]') { return $Arg }
    return '"' + ($Arg -replace '"', '\"') + '"'
}

function Format-CommandLine {
    param([string]$FilePath, [string[]]$Arguments)
    return ((@($FilePath) + $Arguments) | ForEach-Object { Quote-Arg ([string]$_) }) -join ' '
}

function Limit-Text {
    param([string]$Text, [int]$Max = 12000)
    if([string]::IsNullOrEmpty($Text) -or $Text.Length -le $Max) { return $Text }
    return $Text.Substring(0, $Max) + "`n...[truncated]"
}

function Invoke-SmokeCommand {
    param(
        [string]$FilePath,
        [string[]]$Arguments,
        [string]$WorkingDirectory,
        [int]$Timeout
    )

    $argumentString = ($Arguments | ForEach-Object { Quote-Arg ([string]$_) }) -join ' '
    $commandLine = Format-CommandLine $FilePath $Arguments
    $started = Get-Date
    $timedOut = $false
    $exitCode = $null
    $stdout = ''
    $stderr = ''

    try {
        $startInfo = New-Object System.Diagnostics.ProcessStartInfo
        $startInfo.FileName = $FilePath
        $startInfo.Arguments = $argumentString
        $startInfo.WorkingDirectory = $WorkingDirectory
        $startInfo.UseShellExecute = $false
        $startInfo.RedirectStandardOutput = $true
        $startInfo.RedirectStandardError = $true
        $startInfo.CreateNoWindow = $true

        $process = New-Object System.Diagnostics.Process
        $process.StartInfo = $startInfo

        [void]$process.Start()
        $stdoutTask = $process.StandardOutput.ReadToEndAsync()
        $stderrTask = $process.StandardError.ReadToEndAsync()

        if(-not $process.WaitForExit([Math]::Max(1, $Timeout) * 1000)) {
            $timedOut = $true
            try { $process.Kill() } catch {}
            $process.WaitForExit(5000) | Out-Null
        } else {
            $exitCode = $process.ExitCode
        }

        $stdout = $stdoutTask.Result
        $stderr = $stderrTask.Result
    } finally {
        $ended = Get-Date
        if($process) {
            $process.Dispose()
        }
    }

    return [ordered]@{
        commandLine = $commandLine
        workingDirectory = $WorkingDirectory
        exitCode = $exitCode
        timedOut = $timedOut
        durationMs = [int][Math]::Round(($ended - $started).TotalMilliseconds)
        stdout = Limit-Text $stdout
        stderr = Limit-Text $stderr
    }
}

function Write-JsonFile {
    param([object]$Value, [string]$Path)
    $parent = Split-Path -Parent $Path
    if($parent -and -not (Test-Path -LiteralPath $parent)) {
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }
    $Value | ConvertTo-Json -Depth 64 | Set-Content -LiteralPath $Path -Encoding UTF8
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
    foreach($line in [IO.File]::ReadLines($Path)) {
        if($line.StartsWith('# Size:')) {
            $parts = ($line.Substring(7).Trim()).Split('x')
            if($parts.Count -eq 2) {
                return [ordered]@{ width = [int]$parts[0]; height = [int]$parts[1] }
            }
        }
        if($line.StartsWith('#') -or [string]::IsNullOrWhiteSpace($line)) {
            continue
        }
        if($width -eq 0) { $width = $line.Length }
        ++$height
    }

    if($width -gt 0 -and $height -gt 0) {
        return [ordered]@{ width = $width; height = $height }
    }
    return $null
}

function Copy-IceCharmapForMap {
    param(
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
        $selectedPath = Join-Path $runDir ("icecharmap_{0}.txt" -f $selectedSeedValue)
        if(Test-Path -LiteralPath $selectedPath) {
            $candidates += Get-Item -LiteralPath $selectedPath
        }
    }

    $requestedPath = Join-Path $runDir ("icecharmap_{0}.txt" -f $RequestedSeed)
    if(Test-Path -LiteralPath $requestedPath) {
        $candidates += Get-Item -LiteralPath $requestedPath
    }

    $candidates += Get-ChildItem -LiteralPath $runDir -Filter 'icecharmap_*.txt' |
        Where-Object { $_.LastWriteTime -ge $StartedAt.AddSeconds(-2) } |
        Sort-Object LastWriteTime -Descending

    $seen = @{}
    foreach($candidate in $candidates) {
        if($seen.ContainsKey($candidate.FullName)) { continue }
        $seen[$candidate.FullName] = $true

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

function Update-MapgenMetadataWithContext {
    param(
        [string]$MetadataPath,
        [string]$ContextPath,
        [object]$CharmapInfo
    )

    if(-not (Test-Path -LiteralPath $MetadataPath)) { return }

    $metadata = Read-JsonFile -Path $MetadataPath
    if(-not $metadata) { return }
    $context = Read-JsonFile -Path $ContextPath

    if($context) {
        $metadata.random | Add-Member -NotePropertyName selectedSeed -NotePropertyValue $context.selectedSeed -Force
        $metadata.random | Add-Member -NotePropertyName selectedAttempt -NotePropertyValue $context.selectedAttempt -Force
        $metadata | Add-Member -NotePropertyName retry -NotePropertyValue $context.retry -Force
        $metadata | Add-Member -NotePropertyName context -NotePropertyValue $context -Force
    }

    if($CharmapInfo) {
        if(-not $metadata.output) {
            $metadata | Add-Member -NotePropertyName output -NotePropertyValue ([ordered]@{}) -Force
        }
        $metadata.output | Add-Member -NotePropertyName charmapPath -NotePropertyValue $CharmapInfo.path -Force
        $metadata.output | Add-Member -NotePropertyName charmapSourcePath -NotePropertyValue $CharmapInfo.sourcePath -Force
    }

    Write-JsonFile $metadata $MetadataPath
}

function Get-PropertyValue {
    param([object]$Object, [string]$Name)
    if($null -eq $Object) { return $null }
    if($Object -is [System.Collections.IDictionary]) { return $Object[$Name] }

    $property = $Object.PSObject.Properties[$Name]
    if($property) { return $property.Value }
    return $null
}

function Add-Count {
    param([object]$Table, [string]$Key)
    if([string]::IsNullOrWhiteSpace($Key)) { $Key = 'unknown' }
    if($Table.Contains($Key)) {
        $Table[$Key] = [int]$Table[$Key] + 1
    } else {
        $Table[$Key] = 1
    }
}

function Get-SmokeContextSummary {
    param([string]$MetadataPath)

    $metadata = Read-JsonFile -Path $MetadataPath
    if(-not $metadata) { return $null }

    $context = Get-PropertyValue $metadata 'context'
    if(-not $context) { return $null }

    $liveValidation = Get-PropertyValue $context 'liveValidation'
    $objectiveSupport = Get-PropertyValue $context 'objectiveSupport'
    $routeSitePlan = Get-PropertyValue $context 'routeSitePlan'
    $campaignFlowPlan = Get-PropertyValue $context 'campaignFlowPlan'
    $metrics = Get-PropertyValue $context 'metrics'
    $retry = Get-PropertyValue $context 'retry'
    $liveStructures = @(Get-PropertyValue $context 'liveStructurePlacements')

    $structureSources = [ordered]@{}
    $structurePurposes = [ordered]@{}
    $maxAccessRouteLength = 0
    $missingAccessPoints = 0

    foreach($placement in $liveStructures) {
        if(-not $placement) { continue }
        Add-Count $structureSources ([string](Get-PropertyValue $placement 'placementSource'))
        Add-Count $structurePurposes ([string](Get-PropertyValue $placement 'purpose'))

        $accessPoint = Get-PropertyValue $placement 'accessPoint'
        if(-not $accessPoint) { ++$missingAccessPoints }

        $routeLength = [int](Get-PropertyValue $placement 'accessRouteLength')
        if($routeLength -gt $maxAccessRouteLength) {
            $maxAccessRouteLength = $routeLength
        }
    }

    $retryAttempts = @(Get-PropertyValue $retry 'attempts')
    $selectedAttempt = Get-PropertyValue $retry 'selectedAttempt'
    $selectedWarnings = @()
    $selectedReasons = @()
    foreach($attempt in $retryAttempts) {
        if($attempt -and [string](Get-PropertyValue $attempt 'attempt') -eq [string]$selectedAttempt) {
            $selectedWarnings = @(Get-PropertyValue $attempt 'warnings')
            $selectedReasons = @(Get-PropertyValue $attempt 'reasons')
            break
        }
    }

    return [ordered]@{
        selectedSeed = Get-PropertyValue $context 'selectedSeed'
        selectedAttempt = Get-PropertyValue $context 'selectedAttempt'
        profile = Get-PropertyValue $context 'profile'
        terrainType = Get-PropertyValue $context 'terrainType'
        terrainTypeSub = Get-PropertyValue $context 'terrainTypeSub'
        liveValidation = if($liveValidation) { [ordered]@{
            ok = [bool](Get-PropertyValue $liveValidation 'ok')
            mode = Get-PropertyValue $liveValidation 'mode'
            reasons = @(Get-PropertyValue $liveValidation 'reasons')
            counts = Get-PropertyValue $liveValidation 'counts'
        }} else { $null }
        objectiveSupport = $objectiveSupport
        routeSitePlan = if($routeSitePlan) { [ordered]@{
            moved = Get-PropertyValue $routeSitePlan 'moved'
            failed = Get-PropertyValue $routeSitePlan 'failed'
            routeRole = Get-PropertyValue $routeSitePlan 'routeRole'
            routeLength = Get-PropertyValue $routeSitePlan 'routeLength'
            protectedTiles = Get-PropertyValue $routeSitePlan 'protectedTiles'
            minQuality = Get-PropertyValue $routeSitePlan 'minQuality'
            averageQuality = Get-PropertyValue $routeSitePlan 'averageQuality'
        }} else { $null }
        campaignFlowPlan = if($campaignFlowPlan) { [ordered]@{
            routeRole = Get-PropertyValue $campaignFlowPlan 'routeRole'
            routeLength = Get-PropertyValue $campaignFlowPlan 'routeLength'
            routeSiteCount = Get-PropertyValue $campaignFlowPlan 'routeSiteCount'
            phaseCounts = Get-PropertyValue $campaignFlowPlan 'phaseCounts'
            minStructureSpacing = Get-PropertyValue $campaignFlowPlan 'minStructureSpacing'
            minPickupSpacing = Get-PropertyValue $campaignFlowPlan 'minPickupSpacing'
            minAnySiteSpacing = Get-PropertyValue $campaignFlowPlan 'minAnySiteSpacing'
        }} else { $null }
        landMasses = if($metrics) { Get-PropertyValue $metrics 'landMasses' } else { $null }
        liveStructures = [ordered]@{
            count = $liveStructures.Count
            purposes = $structurePurposes
            sources = $structureSources
            maxAccessRouteLength = $maxAccessRouteLength
            missingAccessPoints = $missingAccessPoints
        }
        retry = if($retry) { [ordered]@{
            totalAttempts = Get-PropertyValue $retry 'totalAttempts'
            selectedAttempt = Get-PropertyValue $retry 'selectedAttempt'
            selectedSeed = Get-PropertyValue $retry 'selectedSeed'
            selectedScore = Get-PropertyValue $retry 'selectedScore'
            selectedWarnings = $selectedWarnings
            selectedReasons = $selectedReasons
        }} else { $null }
    }
}

function Format-MarkdownCell {
    param([object]$Value)
    if($null -eq $Value) { return '' }

    $text = [string]$Value
    $text = $text -replace '\|', '/'
    $text = $text -replace "`r?`n", ' '
    return $text
}

function Get-SmokeResultNote {
    param([object]$Item)

    $context = Get-PropertyValue $Item 'context'
    if($context) {
        $live = Get-PropertyValue $context 'liveValidation'
        $liveReasons = if($live) { @(Get-PropertyValue $live 'reasons') } else { @() }
        if($liveReasons.Count -gt 0) {
            return ($liveReasons | Select-Object -First 3) -join '; '
        }

        $routeSitePlan = Get-PropertyValue $context 'routeSitePlan'
        if($routeSitePlan -and [int](Get-PropertyValue $routeSitePlan 'failed') -gt 0) {
            return 'route-site failures: ' + [string](Get-PropertyValue $routeSitePlan 'failed')
        }

        $retry = Get-PropertyValue $context 'retry'
        $warnings = if($retry) { @(Get-PropertyValue $retry 'selectedWarnings') } else { @() }
        if($warnings.Count -gt 0) {
            return 'warnings: ' + (($warnings | Select-Object -First 3) -join '; ')
        }
    }

    return ''
}

function Update-MapMetadata {
    param(
        [string]$MetadataPath,
        [string]$RenderPath,
        [object]$RenderResult
    )
    if(-not (Test-Path -LiteralPath $MetadataPath)) { return }

    $metadata = Get-Content -LiteralPath $MetadataPath -Raw | ConvertFrom-Json
    if($RenderPath) {
        $metadata | Add-Member -NotePropertyName renderPath -NotePropertyValue ([IO.Path]::GetFullPath($RenderPath)) -Force
    }
    if($RenderResult) {
        $metadata | Add-Member -NotePropertyName render -NotePropertyValue ([ordered]@{
            renderer = $RenderResult.renderer
            outputPath = $RenderResult.outputPath
            ok = $RenderResult.ok
            timedOut = $RenderResult.timedOut
            exitCode = $RenderResult.exitCode
            commandLine = $RenderResult.commandLine
        }) -Force
    }
    Write-JsonFile $metadata $MetadataPath
}

function New-MultiplayerMetadata {
    param(
        [string]$MetadataPath,
        [string]$MapPath,
        [uint32]$Seed,
        [string]$MatchMode,
        [string]$Terrain,
        [string]$Stem,
        [string[]]$CommandArgs
    )

    $info = Read-MapInfo $MapPath
    $metadata = [ordered]@{
        generatedAtUtc = [DateTime]::UtcNow.ToString('o')
        mapPath = [IO.Path]::GetFullPath($MapPath)
        metadataPath = [IO.Path]::GetFullPath($MetadataPath)
        executable = $ExePath
        command = $CommandArgs
        random = [ordered]@{
            seed = $Seed
            profile = "multiplayer_$($MatchMode)_$($Terrain)"
            mode = 'multiplayer'
            multiplayerMode = $MatchMode
            terrain = $Terrain
            terrainSub = Get-TerrainSubFromTerrain $Terrain
            requestedMapSize = $MapSize
            vehicles = $Vehicles
            pickups = $Pickups
            cover = $Cover
            script = 'multiplayer.js'
            headless = $true
        }
        output = $info
    }
    Write-JsonFile $metadata $MetadataPath
}

function Invoke-MapRender {
    param(
        [string]$MapPath,
        [string]$OutputPath
    )

    $parent = Split-Path -Parent $OutputPath
    if($parent -and -not (Test-Path -LiteralPath $parent)) {
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }

    if($Renderer -eq 'powershell') {
        $renderScript = Join-Path $projectRoot 'Tools/Pipeline/RenderMapWithTileIds.ps1'
        $psExe = (Get-Command powershell.exe -ErrorAction SilentlyContinue).Source
        if(-not $psExe) { $psExe = 'powershell' }

        $args = @(
            '-NoProfile',
            '-ExecutionPolicy', 'Bypass',
            '-File', $renderScript,
            '-MapPath', $MapPath,
            '-OutputPath', $OutputPath,
            '-Scale', [string]$RenderScale
        )
        if($RenderCoords) {
            $args += '-Coords'
        } elseif(-not $RenderTileIds) {
            $args += '-NoOverlay'
        }

        $result = Invoke-SmokeCommand -FilePath $psExe -Arguments $args -WorkingDirectory $projectRoot -Timeout $RenderTimeoutSeconds
        return [ordered]@{
            renderer = 'powershell'
            outputPath = if(Test-Path -LiteralPath $OutputPath) { [IO.Path]::GetFullPath($OutputPath) } else { $null }
            ok = ((-not $result.timedOut) -and $result.exitCode -eq 0 -and (Test-Path -LiteralPath $OutputPath))
            timedOut = $result.timedOut
            exitCode = $result.exitCode
            durationMs = $result.durationMs
            commandLine = $result.commandLine
            stdout = $result.stdout
            stderr = $result.stderr
        }
    }

    $args = @(
        '--map-generate-png', $MapPath,
        '--map-png-output', $OutputPath,
        '--map-png-scale', [string]([Math]::Min(4, $RenderScale)),
        '--amiga',
        '--engine', 'cf1',
        '--nosound',
        '--headless'
    )
    if($RenderCoords) { $args += '--map-png-add-coords=true' }
    if($RenderTileIds) { $args += '--map-png-add-tileids=true' }

    $result = Invoke-SmokeCommand -FilePath $ExePath -Arguments $args -WorkingDirectory $projectRoot -Timeout $RenderTimeoutSeconds
    return [ordered]@{
        renderer = 'engine'
        outputPath = if(Test-Path -LiteralPath $OutputPath) { [IO.Path]::GetFullPath($OutputPath) } else { $null }
        ok = ((-not $result.timedOut) -and $result.exitCode -eq 0 -and (Test-Path -LiteralPath $OutputPath))
        timedOut = $result.timedOut
        exitCode = $result.exitCode
        durationMs = $result.durationMs
        commandLine = $result.commandLine
        stdout = $result.stdout
        stderr = $result.stderr
    }
}

function Add-GameplayOverlay {
    param(
        [string]$ImagePath,
        [string]$MetadataPath,
        [string]$OutputPath
    )

    if(-not (Test-Path -LiteralPath $ImagePath) -or
        -not (Test-Path -LiteralPath $MetadataPath)) {
        return $null
    }

    $metadata = Read-JsonFile -Path $MetadataPath
    $context = if($metadata) { Get-PropertyValue $metadata 'context' } else { $null }
    if(-not $context) { return $null }

    $mapWidth = [int](Get-PropertyValue $context 'width')
    $mapHeight = [int](Get-PropertyValue $context 'height')
    if($mapWidth -le 0 -or $mapHeight -le 0) { return $null }

    Add-Type -AssemblyName System.Drawing
    $source = $null
    $bitmap = $null
    $graphics = $null
    $pen = $null
    $brush = $null
    $labelBrush = $null
    $font = $null
    try {
        $source = [Drawing.Image]::FromFile($ImagePath)
        $bitmap = New-Object Drawing.Bitmap $source.Width, $source.Height
        $graphics = [Drawing.Graphics]::FromImage($bitmap)
        $graphics.DrawImageUnscaled($source, 0, 0)

        $cellWidth = $source.Width / [double]$mapWidth
        $cellHeight = $source.Height / [double]$mapHeight
        $lineWidth = [Math]::Max(2.0, [Math]::Min($cellWidth, $cellHeight) / 5.0)
        $pen = New-Object Drawing.Pen ([Drawing.Color]::FromArgb(255, 255, 64, 32)), $lineWidth
        $brush = New-Object Drawing.SolidBrush ([Drawing.Color]::FromArgb(210, 255, 255, 255))
        $labelBrush = New-Object Drawing.SolidBrush ([Drawing.Color]::FromArgb(170, 0, 0, 0))
        $fontSize = [Math]::Max(9.0, [Math]::Min(18.0, $cellHeight * 0.65))
        $font = New-Object Drawing.Font 'Arial', $fontSize, ([Drawing.FontStyle]::Bold), ([Drawing.GraphicsUnit]::Pixel)

        $structures = @(Get-PropertyValue $context 'liveStructurePlacements')
        $index = 0
        foreach($placement in $structures) {
            $rect = if($placement) { Get-PropertyValue $placement 'rect' } else { $null }
            if(-not $rect) { continue }
            ++$index
            $minX = [double](Get-PropertyValue $rect 'minX')
            $minY = [double](Get-PropertyValue $rect 'minY')
            $maxX = [double](Get-PropertyValue $rect 'maxX')
            $maxY = [double](Get-PropertyValue $rect 'maxY')
            $x = [float]($minX * $cellWidth)
            $y = [float]($minY * $cellHeight)
            $width = [float](($maxX - $minX + 1) * $cellWidth)
            $height = [float](($maxY - $minY + 1) * $cellHeight)
            $graphics.DrawRectangle($pen, $x, $y, $width, $height)
            $graphics.FillRectangle($labelBrush, $x, $y, [float]($cellWidth * 1.8), [float]($fontSize * 1.3))
            $graphics.DrawString(('B{0}' -f $index), $font, $brush, $x + 2, $y)
        }

        $policy = Get-PropertyValue $context 'structurePolicy'
        $status = if($policy) { [string](Get-PropertyValue $policy 'status') } else { '' }
        $caption = if($index -gt 0) {
            'LIVE STRUCTURES: {0} (orange boxes)' -f $index
        } elseif($status -eq 'intentional_structureless') {
            'NO STRUCTURES: intentional mission pattern'
        } else {
            'NO LIVE STRUCTURES'
        }
        $captionWidth = [float][Math]::Min($source.Width, 430)
        $captionHeight = [float]($fontSize * 1.7)
        $graphics.FillRectangle($labelBrush, 0, 0, $captionWidth, $captionHeight)
        $graphics.DrawString($caption, $font, $brush, 5, 2)

        $bitmap.Save($OutputPath, [Drawing.Imaging.ImageFormat]::Png)
        return [IO.Path]::GetFullPath($OutputPath)
    } finally {
        if($font) { $font.Dispose() }
        if($labelBrush) { $labelBrush.Dispose() }
        if($brush) { $brush.Dispose() }
        if($pen) { $pen.Dispose() }
        if($graphics) { $graphics.Dispose() }
        if($bitmap) { $bitmap.Dispose() }
        if($source) { $source.Dispose() }
    }
}

function New-SmokeResult {
    param(
        [string]$Kind,
        [string]$ProfileName,
        [string]$MatchMode,
        [string]$Terrain,
        [uint32]$Seed,
        [string]$Stem,
        [string]$MapPath,
        [string]$MetadataPath,
        [object]$ProcessResult
    )

    $mapExists = Test-Path -LiteralPath $MapPath
    $ok = ((-not $ProcessResult.timedOut) -and $ProcessResult.exitCode -eq 0 -and $mapExists)
    $info = if($mapExists) { Read-MapInfo $MapPath } else { $null }
    $contextSummary = Get-SmokeContextSummary -MetadataPath $MetadataPath
    $liveValidation = if($contextSummary) { Get-PropertyValue $contextSummary 'liveValidation' } else { $null }
    $liveOk = if($liveValidation) { Get-PropertyValue $liveValidation 'ok' } else { $null }
    $rawMetadata = Read-JsonFile -Path $MetadataPath
    $rawContext = if($rawMetadata) { $rawMetadata.context } else { $null }
    if($liveOk -ne $true -or -not $rawContext.materialized -or $rawContext.liveValidation.skipped) {
        $ok = $false
    }

    return [ordered]@{
        kind = $Kind
        profile = $ProfileName
        multiplayerMode = $MatchMode
        terrain = $Terrain
        seed = $Seed
        stem = $Stem
        ok = $ok
        mapPath = if($mapExists) { [IO.Path]::GetFullPath($MapPath) } else { [IO.Path]::GetFullPath($MapPath) }
        metadataPath = if(Test-Path -LiteralPath $MetadataPath) { [IO.Path]::GetFullPath($MetadataPath) } else { [IO.Path]::GetFullPath($MetadataPath) }
        output = $info
        context = $contextSummary
        process = $ProcessResult
        render = $null
    }
}

function Render-IfRequested {
    param([object]$Result)

    $shouldRender = $false
    if($RenderAll -and $Result.ok) { $shouldRender = $true }
    if($RenderFailures -and (-not $Result.ok) -and (Test-Path -LiteralPath $Result.mapPath)) { $shouldRender = $true }
    if(-not $shouldRender) { return $Result }

    $renderPath = Join-Path $rendersDir ($Result.stem + '.png')
    $render = Invoke-MapRender -MapPath $Result.mapPath -OutputPath $renderPath
    $Result.render = $render
    if($render.outputPath) {
        Update-MapMetadata -MetadataPath $Result.metadataPath -RenderPath $render.outputPath -RenderResult $render
    } else {
        Update-MapMetadata -MetadataPath $Result.metadataPath -RenderPath $renderPath -RenderResult $render
    }
    if($Result.kind -eq 'campaign' -and -not $NoGameplayOverlay -and
        $render.ok -and $render.outputPath) {
        $overlayPath = Join-Path $rendersDir ($Result.stem + '.gameplay.png')
        $overlay = Add-GameplayOverlay -ImagePath $render.outputPath -MetadataPath $Result.metadataPath -OutputPath $overlayPath
        if($overlay) {
            $render['gameplayOverlayPath'] = $overlay
            $metadata = Read-JsonFile -Path $Result.metadataPath
            if($metadata) {
                $metadata | Add-Member -NotePropertyName gameplayOverlayPath -NotePropertyValue $overlay -Force
                Write-JsonFile $metadata $Result.metadataPath
            }
        }
    }
    return $Result
}

function Write-MarkdownReport {
    param([object]$Report, [string]$Path)

    $lines = @()
    $lines += '# Random Map Smoke Report'
    $lines += ''
    $lines += ('- Generated: `{0}`' -f $Report.generatedAtUtc)
    $lines += ('- Output: `{0}`' -f $Report.outputDir)
    $lines += ('- Total: `{0}`; passed: `{1}`; failed: `{2}`' -f $Report.summary.total, $Report.summary.passed, $Report.summary.failed)
    $lines += ''
    $lines += '## Commands'
    $lines += ''
    $lines += ('- JSON: `{0}`' -f $Report.reportPaths.json)
    $lines += ('- Markdown: `{0}`' -f $Report.reportPaths.markdown)
    if($Report.reportPaths.auditJson) {
        $lines += ('- Generated tactics JSON: `{0}`' -f $Report.reportPaths.auditJson)
        $lines += ('- Generated tactics Markdown: `{0}`' -f $Report.reportPaths.auditMarkdown)
    }
    $lines += ''
    $lines += '## Results'
    $lines += ''
    $lines += '| Kind | Profile / Mode | Terrain | Seed | OK | Live | Exit | Timeout | Map | Render | Notes |'
    $lines += '| --- | --- | --- | ---: | --- | --- | ---: | --- | --- | --- | --- |'
    foreach($item in $Report.results) {
        $label = if($item.kind -eq 'campaign') { $item.profile } else { $item.multiplayerMode }
        $mapName = if($item.mapPath) { Split-Path -Leaf $item.mapPath } else { '' }
        $renderName = if($item.render -and $item.render.outputPath) { Split-Path -Leaf $item.render.outputPath } else { '' }
        $live = ''
        if($item.context -and $item.context.liveValidation) {
            $live = [string]$item.context.liveValidation.ok
        }
        $note = Format-MarkdownCell (Get-SmokeResultNote $item)
        $lines += "| $($item.kind) | $label | $($item.terrain) | $($item.seed) | $($item.ok) | $live | $($item.process.exitCode) | $($item.process.timedOut) | $mapName | $renderName | $note |"
    }

    $failed = @($Report.results | Where-Object { -not $_.ok })
    if($failed.Count -gt 0) {
        $lines += ''
        $lines += '## Failures'
        $lines += ''
        foreach($item in $failed) {
            $label = if($item.kind -eq 'campaign') { $item.profile } else { "$($item.multiplayerMode)/$($item.terrain)" }
            $reason = ''
            if($item.process.timedOut) {
                $reason = 'timed out'
            } elseif((Get-SmokeResultNote $item)) {
                $reason = Get-SmokeResultNote $item
            } elseif($item.process.stderr) {
                $reason = (($item.process.stderr -split "`r?`n") | Where-Object { $_ } | Select-Object -First 1)
            } elseif($item.process.stdout) {
                $reason = (($item.process.stdout -split "`r?`n") | Where-Object { $_ } | Select-Object -Last 1)
            }
            $lines += ('- {0} seed `{1}`: {2}' -f $label, $item.seed, $reason)
        }
    }

    $lines -join "`n" | Set-Content -LiteralPath $Path -Encoding UTF8
}

$seedList = Get-SeedList
$modes = if($Mode -eq 'both') { @('campaign', 'multiplayer') } else { @($Mode) }
$results = @()
$psExe = (Get-Command powershell.exe -ErrorAction SilentlyContinue).Source
if(-not $psExe) { $psExe = 'powershell' }

foreach($activeMode in $modes) {
    if($activeMode -eq 'campaign') {
        $regenScript = Join-Path $projectRoot 'Tools/Pipeline/RegenerateRandomMap.ps1'
        foreach($profileName in $Profile) {
            foreach($seed in $seedList) {
                $stem = Get-SafeName "campaign_${profileName}_${seed}"
                $mapPath = Join-Path $mapsDir ($stem + '.map')
                $metadataPath = Join-Path $mapsDir ($stem + '.mapgen.json')
                $args = @(
                    '-NoProfile',
                    '-ExecutionPolicy', 'Bypass',
                    '-File', $regenScript,
                    '-Seed', [string]$seed,
                    '-Profile', $profileName,
                    '-MapSize', $MapSize,
                    '-MapPath', $mapPath,
                    '-MetadataPath', $metadataPath,
                    '-ExePath', $ExePath,
                    '-TimeoutSeconds', [string]$TimeoutSeconds
                )

                Write-Host "campaign profile=$profileName seed=$seed"
                $processResult = Invoke-SmokeCommand -FilePath $psExe -Arguments $args -WorkingDirectory $projectRoot -Timeout ($TimeoutSeconds + 15)
                $result = New-SmokeResult -Kind 'campaign' -ProfileName $profileName -MatchMode '' -Terrain '' -Seed $seed -Stem $stem -MapPath $mapPath -MetadataPath $metadataPath -ProcessResult $processResult
                $results += (Render-IfRequested $result)
            }
        }
    }

    if($activeMode -eq 'multiplayer') {
        foreach($matchMode in $MultiplayerMode) {
            foreach($terrain in $MultiplayerTerrain) {
                foreach($seed in $seedList) {
                    $stem = Get-SafeName "multiplayer_${matchMode}_${terrain}_${seed}"
                    $mapPath = Join-Path $mapsDir ($stem + '.map')
                    $metadataPath = Join-Path $mapsDir ($stem + '.mapgen.json')
                    $profileName = if($terrain -eq 'ice') { 'grammar_ice' } elseif($terrain -eq 'beach') { 'grammar_beach' } else { 'grammar_jungle' }
                    $pipeline = Join-Path $PSScriptRoot 'RegenerateRandomMap.ps1'
                    $args = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $pipeline,
                        '-Seed', [string]$seed, '-Profile', $profileName,
                        '-MultiplayerMode', $matchMode, '-MapSize', $MapSize,
                        '-Vehicles', $Vehicles, '-Pickups', $Pickups, '-Cover', $Cover,
                        '-MapPath', $mapPath, '-ExePath', $ExePath,
                        '-TimeoutSeconds', [string]$TimeoutSeconds)
                    Write-Host "multiplayer mode=$matchMode terrain=$terrain seed=$seed"
                    $processResult = Invoke-SmokeCommand -FilePath $psExe -Arguments $args -WorkingDirectory $projectRoot -Timeout ($TimeoutSeconds + 15)

                    $result = New-SmokeResult -Kind 'multiplayer' -ProfileName '' -MatchMode $matchMode -Terrain $terrain -Seed $seed -Stem $stem -MapPath $mapPath -MetadataPath $metadataPath -ProcessResult $processResult
                    $results += (Render-IfRequested $result)
                }
            }
        }
    }
}

$audit = $null
if(-not $NoAudit -and (@($results | Where-Object { $_.ok }).Count -gt 0)) {
    $auditScript = Join-Path $projectRoot 'Tools/Corpus/GeneratedTacticsAudit.py'
    $auditArgs = @(
        $auditScript,
        '--build',
        '--map-dir', $mapsDir,
        '--out', $auditJsonPath,
        '--markdown', $auditMarkdownPath
    )
    Write-Host "audit maps=$mapsDir"
    $audit = Invoke-SmokeCommand -FilePath 'python' -Arguments $auditArgs -WorkingDirectory $projectRoot -Timeout ([Math]::Max($TimeoutSeconds, 300))
}

$passed = @($results | Where-Object { $_.ok }).Count
$failed = @($results | Where-Object { -not $_.ok }).Count
$report = [ordered]@{
    schema = 1
    generatedAtUtc = [DateTime]::UtcNow.ToString('o')
    outputDir = $OutputDir
    reportPaths = [ordered]@{
        json = $jsonPath
        markdown = $markdownPath
        auditJson = if(Test-Path -LiteralPath $auditJsonPath) { $auditJsonPath } else { $null }
        auditMarkdown = if(Test-Path -LiteralPath $auditMarkdownPath) { $auditMarkdownPath } else { $null }
    }
    options = [ordered]@{
        mode = $Mode
        profiles = $Profile
        multiplayerModes = $MultiplayerMode
        multiplayerTerrains = $MultiplayerTerrain
        mapSize = $MapSize
        vehicles = $Vehicles
        pickups = $Pickups
        cover = $Cover
        seeds = $seedList
        renderAll = [bool]$RenderAll
        renderFailures = [bool]$RenderFailures
        renderer = $Renderer
        renderCoords = [bool]$RenderCoords
        renderTileIds = [bool]$RenderTileIds
        gameplayOverlay = -not [bool]$NoGameplayOverlay
        renderScale = $RenderScale
        timeoutSeconds = $TimeoutSeconds
        renderTimeoutSeconds = $RenderTimeoutSeconds
    }
    summary = [ordered]@{
        total = $results.Count
        passed = $passed
        failed = $failed
        passRate = if($results.Count) { [Math]::Round($passed / $results.Count, 4) } else { 0 }
    }
    audit = $audit
    results = $results
}

Write-JsonFile $report $jsonPath
Write-MarkdownReport -Report $report -Path $markdownPath

Write-Output "smoke total=$($results.Count) passed=$passed failed=$failed json=$jsonPath markdown=$markdownPath"
if($audit -and $audit.exitCode -ne 0) {
    Write-Output "audit exit=$($audit.exitCode) timedOut=$($audit.timedOut)"
}

if($failed -gt 0) {
    exit 1
}
exit 0
