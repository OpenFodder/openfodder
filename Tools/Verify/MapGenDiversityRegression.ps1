<# Exercise jungle compositions and seed replay through both native runtimes. #>
param([string]$OutputDir = (Join-Path $PSScriptRoot '../../MapDumps/MapGenDiversityRegression'))
$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..'))
$OutputDir = [IO.Path]::GetFullPath($OutputDir)
New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null
if(Get-ChildItem -LiteralPath $OutputDir | Select-Object -First 1) {
    throw 'Choose an empty output directory to avoid stale regression results.'
}
$cases = @(
    # Seed 10 retains a bounded route-exposure retry in the biome suite.
    @{seed=[uint32]2346069788; variant='inland_trails'},
    # Seed 3 now rejects a compound with only one usable target footprint.
    # Its bounded retry is covered separately in the biome suite.
    @{seed=[uint32]2136336644; variant='lake_basin'},
    @{seed=[uint32]963766813; variant='river_valley'},
    @{seed=[uint32]1; variant='river_fork_cliffs'},
    @{seed=[uint32]5; variant='river_island_chain'},
    @{seed=[uint32]1970008043; variant='coastal_woods'},
    # Seed 9 now needs a retry after reserving structure approaches; it stays
    # in the biome retry suite. This fixture covers accepted island geometry.
    @{seed=[uint32]2867219987; variant='island_chain'},
    @{seed=[uint32]6; variant='forest_labyrinth'}
)
$summary = @()
$buildingCounts = @{}
foreach($case in $cases) {
    $records = @{}
    foreach($runtime in @('Jit','Interpreter')) {
        $stem = Join-Path $OutputDir ($case.variant+'-'+$runtime)
        $argsForRun = @{
            Seed=$case.seed; Profile='grammar_jungle'; MapSize='normal'; MapPath=($stem+'.map')
            ScriptRuntime=$runtime; ProfileTimings=$true
        }
        $argsForRun.Script = 'Tests/MapGenLegacyCompositions.js'
        if($case.variant -eq 'inland_trails') { $argsForRun.Script = 'Tests/MapGenDiversityContracts.js' }
        & (Join-Path $root 'Tools/Pipeline/RegenerateRandomMap.ps1') @argsForRun *> ($stem+'.log')
        $record = Get-Content -LiteralPath ($stem+'.mapgen.json') -Raw | ConvertFrom-Json
        if(-not $record.context.materialized -or -not $record.context.liveValidation.ok -or
            $record.context.compositionVariant -ne $case.variant) {
            throw "$($case.variant) $runtime failed generation or selected a different composition"
        }
        $waterFraction = [double]$record.context.metrics.coverage.water
        if(($case.variant -eq 'lake_basin' -or $case.variant -eq 'island_chain') -and
            $waterFraction -lt 0.12) {
            throw "$($case.variant) $runtime final water fraction too low: $waterFraction"
        }
        if($case.variant -eq 'forest_labyrinth') {
            $regionalPlan = $record.context.regionalPlan
            if(-not $regionalPlan -or $null -eq $regionalPlan.maze) {
                throw "$($case.variant) $runtime has no regional maze plan"
            }
            $mazeIndex = [int]$regionalPlan.maze
            if($mazeIndex -lt 0 -or $mazeIndex -ge @($regionalPlan.regions).Count) {
                throw "$($case.variant) $runtime regional maze index is invalid"
            }
            $maze = $regionalPlan.regions[$mazeIndex]
            $totalArea = [double]$record.context.width * [double]$record.context.height
            $mazeArea = [double]$maze.w * [double]$maze.h
            if($mazeArea / $totalArea -lt 0.08 -or $mazeArea -ge $totalArea * 0.92) {
                throw "$($case.variant) $runtime maze footprint is not meaningful"
            }
            if([int]$regionalPlan.mazeNodes -lt 4) {
                throw "$($case.variant) $runtime maze has too few passage nodes"
            }
            $treeFraction = [double]$record.context.metrics.coverage.treeBlocked
            if($treeFraction -le 0) {
                throw "$($case.variant) $runtime has no blocked forest in terrain statistics"
            }
        }
        if($case.variant -eq 'inland_trails') {
            $resultPath = Join-Path $root 'Run/mapgen_diversity_contracts.json'
            $result = Get-Content -LiteralPath $resultPath -Raw | ConvertFrom-Json
            if(-not $result.ok) { throw "Diversity contracts failed: $runtime" }
            Copy-Item -LiteralPath $resultPath -Destination ($stem+'.contracts.json')
        }
        $records[$runtime] = $record
        Write-Output "$($case.variant) $runtime passed"
    }
    foreach($extension in @('.map','.spt')) {
        $jit = Join-Path $OutputDir ($case.variant+'-Jit'+$extension)
        $interpreter = Join-Path $OutputDir ($case.variant+'-Interpreter'+$extension)
        if((Get-FileHash -LiteralPath $jit).Hash -ne (Get-FileHash -LiteralPath $interpreter).Hash) {
            throw "$($case.variant) output differs between runtimes: $extension"
        }
    }
    if(($records.Jit.retry.attempts.seed -join ',') -ne ($records.Interpreter.retry.attempts.seed -join ',')) {
        throw "$($case.variant) retry sequence differs between runtimes"
    }
    $summary += [pscustomobject]@{variant=$case.variant; seed=$case.seed; backendParity=$true}
    $buildingCounts[[string]$records.Jit.context.liveValidation.counts.enemyBuildings] = $true
    $summary | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $OutputDir 'summary.json') -Encoding UTF8
}
if($buildingCounts.Count -lt 3) { throw 'Landscape sample lost its variation in live building counts' }
