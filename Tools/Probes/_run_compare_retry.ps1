<#
Comprehensive retry-OFF / retry-ON comparison probe.
Runs each seed once per mode, captures metrics + iceLayoutStyle.
#>

param(
    [uint32[]]$Seeds = @(832202380, 3156408432, 3156408433, 101, 202, 4242, 11111, 12345, 67890, 555, 777, 333, 9090, 8080, 22222, 33333),
    [string]$Mode = 'off',  # off | on
    [string]$OutDir
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$regen = Join-Path $projectRoot 'Tools/Pipeline/RegenerateRandomMap.ps1'
$probe = Join-Path $projectRoot 'Tools/Probes/_compare_retry_probe.py'
if(-not $OutDir) { $OutDir = Join-Path $projectRoot ("MapDumps/RetryProbe_" + $Mode) }
if(-not (Test-Path -LiteralPath $OutDir)) {
    New-Item -ItemType Directory -Path $OutDir -Force | Out-Null
}

$results = @()
foreach($seed in $Seeds) {
    $stem = "ice_$seed"
    $map  = Join-Path $OutDir ($stem + '.map')
    $meta = Join-Path $OutDir ($stem + '.mapgen.json')

    $regenArgs = @(
        '-NoProfile','-ExecutionPolicy','Bypass','-File',$regen,
        '-Seed',[string]$seed,
        '-Profile','grammar_ice',
        '-MapPath',$map,
        '-MetadataPath',$meta
    )
    # Always pass -FastTileIteration to keep the rest of the fast path active
    # (MaxRepairPasses=0). Whether retries kick in depends on whether the
    # Options.js Attempts=1/ValidationRetries=1 lines are live (off-mode) or
    # commented out (on-mode).
    $regenArgs += '-FastTileIteration'

    & powershell.exe @regenArgs *> $null
    if($LASTEXITCODE -ne 0) {
        Write-Host ("seed={0} mode={1}: regen failed exit={2}" -f $seed, $Mode, $LASTEXITCODE)
        $results += [pscustomobject]@{ seed = $seed; mode = $Mode; ok = $false; error = "regen exit $LASTEXITCODE" }
        continue
    }
    if(-not (Test-Path -LiteralPath $map)) {
        Write-Host ("seed={0} mode={1}: no map produced" -f $seed, $Mode)
        $results += [pscustomobject]@{ seed = $seed; mode = $Mode; ok = $false; error = 'no map' }
        continue
    }

    # Pull metrics via python probe
    $metricsRaw = & python $probe $map 2>&1 | Out-String
    try {
        $metrics = $metricsRaw | ConvertFrom-Json
    } catch {
        $results += [pscustomobject]@{ seed = $seed; mode = $Mode; ok = $false; error = 'metrics parse failed' }
        continue
    }

    # Pull iceLayoutStyle from metadata
    $layout = $null
    $attempt = $null
    $totalAttempts = $null
    if(Test-Path -LiteralPath $meta) {
        try {
            $metaJson = (Get-Content -LiteralPath $meta -Raw -Encoding UTF8) -replace '^\xEF\xBB\xBF',''
            $m = $metaJson | ConvertFrom-Json
            if($m.context -and $m.context.grammarPlan -and $m.context.grammarPlan.intent -and $m.context.grammarPlan.intent.guardrails) {
                $layout = $m.context.grammarPlan.intent.guardrails.iceLayoutStyle
            }
            $attempt = $m.random.selectedAttempt
            if($m.retry) { $totalAttempts = $m.retry.totalAttempts }
        } catch {}
    }

    $results += [pscustomobject]@{
        seed = $seed
        mode = $Mode
        ok = $true
        archetype = $layout
        selectedAttempt = $attempt
        totalAttempts = $totalAttempts
        feature_cell_fraction = $metrics.feature_cell_fraction
        longest_empty_run = $metrics.longest_empty_run
        distinct_tile_ids = $metrics.distinct_tile_ids
        perimeter_water_fraction = $metrics.perimeter_water_fraction
        longest_land_run_frac = $metrics.longest_land_run_frac
        tree_component_count = $metrics.tree_component_count
        width = $metrics.width
        height = $metrics.height
    }
    Write-Host ("seed={0,-10} mode={1,-3} arch={2,-18} attempt={3,-3} feat={4:N3} run={5,-3} tiles={6,-3} perim_w={7:N3} land={8:N3} trees={9}" -f `
        $seed, $Mode, $layout, $attempt, $metrics.feature_cell_fraction, $metrics.longest_empty_run, $metrics.distinct_tile_ids, `
        $metrics.perimeter_water_fraction, $metrics.longest_land_run_frac, $metrics.tree_component_count)
}

$jsonOut = Join-Path $OutDir ("results_" + $Mode + ".json")
$results | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $jsonOut -Encoding UTF8
Write-Host ("Wrote: " + $jsonOut)
