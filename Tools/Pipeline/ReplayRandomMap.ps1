param(
    [Parameter(Mandatory=$true)][string]$MetadataPath,
    [Parameter(Mandatory=$true)][string]$MapPath,
    [string]$ExePath
)
$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..'))
. (Join-Path $PSScriptRoot 'MapGenArtifacts.ps1')
$metadata = Get-Content -LiteralPath $MetadataPath -Raw | ConvertFrom-Json
$manifest = $metadata.replay
if(-not $manifest -or $manifest.schema -ne 'mapgen_replay_v1') { throw 'A replay manifest is required' }
if(-not $ExePath) { $ExePath = $manifest.executable.path }
if((Get-FileHash -LiteralPath $ExePath).Hash.ToLowerInvariant() -ne $manifest.executable.sha256) {
    throw 'Executable differs from the recorded generation'
}
$current = Get-MapGenInputManifest -ProjectRoot $root -Executable $ExePath -Command @()
$recordedPaths = @($manifest.inputs | ForEach-Object { $_.path })
$currentPaths = @($current.inputs | ForEach-Object { $_.path })
if(@(Compare-Object $recordedPaths $currentPaths).Count) {
    throw 'Replay input inventory changed (runtime files added or removed)'
}
foreach($input in $manifest.inputs) {
    $path = [IO.Path]::GetFullPath((Join-Path $root $input.path))
    if(-not $path.StartsWith($root + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Manifest input escapes the repository'
    }
    if((Get-FileHash -LiteralPath $path).Hash.ToLowerInvariant() -ne $input.sha256) { throw "Replay input changed: $($input.path)" }
}
function CommandValue([string]$Name, [string]$Fallback='') {
    $index = [Array]::IndexOf([object[]]$manifest.command, $Name)
    if($index -ge 0 -and $index+1 -lt $manifest.command.Count) { return [string]$manifest.command[$index+1] }
    return $Fallback
}
$useV1 = @($manifest.flags | Where-Object name -eq 'mapgen_use_v1.flag').Count -gt 0
$managed = @('mapgen_fast_tile_iteration.flag','mapgen_profile_timings.flag','mapgen_ice_debug_dumps.flag')
$managed += @('mapgen_jit.flag','mapgen_interpreter.flag')
if($useV1) { $managed += 'mapgen_use_v1.flag' }
$recordedFlags = @($manifest.flags | Where-Object { $_.name -notin $managed } | ForEach-Object { $_.name } | Sort-Object)
$currentFlags = @($current.flags | Where-Object { $_.name -notin $managed } | ForEach-Object { $_.name } | Sort-Object)
if(($recordedFlags -join '|') -ne ($currentFlags -join '|')) {
    throw 'Replay flag inventory changed'
}
foreach($flag in $manifest.flags) {
    if($flag.name -in $managed) { continue }
    if([IO.Path]::GetFileName($flag.name) -ne $flag.name) { throw 'Invalid flag name' }
    if((Get-FileHash -LiteralPath (Join-Path $root ('Run/' + $flag.name))).Hash -ne $flag.sha256) {
        throw "Replay flag differs: $($flag.name)"
    }
}
$options = @{
    Seed=[uint32]$metadata.random.seed; Profile=$metadata.random.profile;
    MapSize=$metadata.random.mapSize; MapPath=$MapPath; ExePath=$ExePath;
    Width=[int]$metadata.random.requestedWidth; Height=[int]$metadata.random.requestedHeight;
    ProfileTimings=[bool]$metadata.random.profileTimings;
    FastTileIteration=[bool]$metadata.random.fastTileIteration;
    IceDebugDumps=[bool]$metadata.random.iceDebugDumps;
    UseV1=$useV1
}
if($manifest.scriptRuntime.name -eq 'chakra-jit') {
    $library = $manifest.scriptRuntime.library
    if(-not $library -or (Get-FileHash -LiteralPath $library.path).Hash.ToLowerInvariant() -ne $library.sha256) {
        throw 'JIT runtime library differs from the recorded generation'
    }
    $options.ScriptRuntime = 'Jit'
} else {
    # Manifests predating the JIT backend were generated with Duktape.
    $options.ScriptRuntime = 'Interpreter'
}
if($metadata.random.multiplayerMode) {
    $options.MultiplayerMode = $metadata.random.multiplayerMode
    $options.Vehicles = CommandValue '--net-vehicles' 'none'
    $options.Pickups = CommandValue '--net-pickups' 'normal'
    $options.Cover = CommandValue '--net-cover' 'normal'
} else { $options.Script = CommandValue '--script' }
& (Join-Path $PSScriptRoot 'RegenerateRandomMap.ps1') @options
$actual = Get-Content -LiteralPath ([IO.Path]::ChangeExtension([IO.Path]::GetFullPath($MapPath),'.mapgen.json')) -Raw | ConvertFrom-Json
if($manifest.scriptRuntime -and ($actual.replay.scriptRuntime.name -ne $manifest.scriptRuntime.name -or
    $actual.replay.scriptRuntime.library.sha256 -ne $manifest.scriptRuntime.library.sha256)) {
    throw 'Replay used a different script runtime'
}
if($actual.replay.outputs.map -ne $manifest.outputs.map -or $actual.replay.outputs.sprites -ne $manifest.outputs.sprites) {
    throw 'Replay output differs despite matching recorded inputs'
}
Write-Host 'Replay map and sprite hashes match.'
