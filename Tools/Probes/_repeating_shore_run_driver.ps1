<#
Drive RegenerateRandomMap.ps1 across the configured seed list, then run the
repeating-shore-run detector and emit a JSON aggregate.
#>

param(
    [int[]]$Seeds = @(2020, 832202380, 4242, 101, 202, 4040, 7777),
    [string]$Profile = 'grammar_ice',
    [string]$MapSize = 'medium'
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$regen       = Join-Path $projectRoot 'Tools/Pipeline/RegenerateRandomMap.ps1'
$detector    = Join-Path $projectRoot 'Tools/Probes/_repeating_shore_run_check.py'
$mapPath     = Join-Path $projectRoot 'Run/random.map'

$results = @()
foreach($seed in $Seeds) {
    Write-Host "=== seed=$seed ==="
    try {
        & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $regen -Seed $seed -MapSize $MapSize -Profile $Profile 2>&1 | Out-Null
        if($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $mapPath)) {
            $stub = [pscustomobject]@{ seed = $seed; regen_failed = $true; total_occurrences = 0; by_tile_id = @{} }
            $results += $stub
            Write-Host "seed=$seed REGEN_FAILED"
            continue
        }
    } catch {
        $stub = [pscustomobject]@{ seed = $seed; regen_failed = $true; total_occurrences = 0; by_tile_id = @{} }
        $results += $stub
        Write-Host "seed=$seed REGEN_FAILED ($($_.Exception.Message))"
        continue
    }
    $json = & python $detector $mapPath
    $obj  = $json | ConvertFrom-Json
    $obj | Add-Member -NotePropertyName 'seed' -NotePropertyValue $seed -Force
    $results += $obj
    Write-Host ("seed={0} dims={1}x{2} occ={3} byTid={4}" -f $seed, $obj.width, $obj.height, $obj.total_occurrences, ($obj.by_tile_id | ConvertTo-Json -Compress))
}

$out = [ordered]@{
    threshold = 6
    seeds = $Seeds
    profile = $Profile
    mapSize = $MapSize
    perSeed = $results
}
$outPath = Join-Path $projectRoot 'Run/_repeating_shore_run_results.json'
$out | ConvertTo-Json -Depth 12 | Set-Content -LiteralPath $outPath -Encoding UTF8
Write-Host "Wrote $outPath"
