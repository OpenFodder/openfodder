<# Exercise both native script backends through the executable, then verify replay. #>
param(
    [string]$ExePath = (Join-Path $PSScriptRoot '../../Run/openfodder.exe'),
    [string]$OutputDir = (Join-Path $PSScriptRoot '../../MapDumps/MapGenRuntime'),
    [uint32]$Seed = 982341001
)
$ErrorActionPreference = 'Stop'
$OutputDir = [IO.Path]::GetFullPath($OutputDir)
$root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..'))
$pipeline = Join-Path $PSScriptRoot '../Pipeline/RegenerateRandomMap.ps1'
foreach($backend in @('Interpreter', 'Jit')) {
    $directory = Join-Path $OutputDir $backend
    New-Item -ItemType Directory -Path $directory -Force | Out-Null
    & $pipeline -Seed $Seed -Profile grammar_ice -MapSize normal -ExePath $ExePath -ScriptRuntime $backend -Script Tests/MapGenRuntime.js -ProfileTimings -MapPath (Join-Path $directory 'runtime.map') *> (Join-Path $directory 'runtime.log')
    $contracts = Get-Content -LiteralPath (Join-Path $root 'Run/mapgen_runtime_results.json') -Raw | ConvertFrom-Json
    $expected = if($backend -eq 'Jit') { 'chakra-jit' } else { 'duktape' }
    if(-not $contracts.ok -or $contracts.runtime -ne $expected -or $contracts.passed.Count -lt 23) {
        throw "$backend runtime contracts did not pass"
    }
    $contracts | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $directory 'contracts.json') -Encoding UTF8
    Write-Host "$backend : $($contracts.passed.Count) native contracts passed"
}
foreach($extension in @('.map', '.spt')) {
    $before = Get-FileHash -LiteralPath (Join-Path $OutputDir ("Interpreter/runtime" + $extension))
    $after = Get-FileHash -LiteralPath (Join-Path $OutputDir ("Jit/runtime" + $extension))
    if($before.Hash -ne $after.Hash) { throw "Script backend output parity failed: $extension" }
}
$before = Get-Content -Raw (Join-Path $OutputDir 'Interpreter/runtime.mapgen.json') | ConvertFrom-Json
$after = Get-Content -Raw (Join-Path $OutputDir 'Jit/runtime.mapgen.json') | ConvertFrom-Json
if($before.context.selectedSeed -ne $after.context.selectedSeed -or
    (($before.context.retry.attempts | ForEach-Object seed) -join ',') -ne
    (($after.context.retry.attempts | ForEach-Object seed) -join ',')) {
    throw 'Script backend retry selection differs'
}
Write-Host 'Both backends produced identical maps, sprites, and retry seeds'
foreach($backend in @('Interpreter', 'Jit')) {
    $directory = Join-Path $OutputDir $backend
    & (Join-Path $PSScriptRoot '../Pipeline/ReplayRandomMap.ps1') -MetadataPath (Join-Path $directory 'runtime.mapgen.json') -MapPath (Join-Path $directory 'replay.map') -ExePath $ExePath *> (Join-Path $directory 'replay.log')
    Write-Host "$backend : recorded replay passed"
}
