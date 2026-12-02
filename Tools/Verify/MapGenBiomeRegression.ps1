<# Replay regional ice and beach fixtures through both native script runtimes. #>
param(
    [string]$OutputDir = (Join-Path $PSScriptRoot '../../MapDumps/MapGenBiomeRegression'),
    [string[]]$CaseName
)
$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..'))
$OutputDir = [IO.Path]::GetFullPath($OutputDir)
New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null
if(Get-ChildItem -LiteralPath $OutputDir | Select-Object -First 1) {
    throw 'Choose an empty output directory to avoid stale regression results.'
}
$cases = @(
    @{name='ice-loop'; seed=[uint32]3729158364; profile='grammar_ice'; size='small'; landscape='river_loop'},
    @{name='ice-woodland'; seed=[uint32]661786820; profile='grammar_ice'; size='small'; landscape='woodland'},
    @{name='ice-lakes'; seed=[uint32]2698765644; profile='grammar_ice'; size='large'; landscape='lakes'},
    @{name='ice-inlets'; seed=[uint32]1538070937; profile='grammar_ice'; size='xl'; landscape='inlets'; cliff=$true},
    @{name='ice-crossing-shore'; seed=[uint32]673183141; profile='grammar_ice'; size='xl'; landscape='lakes'; maxAttempts=1; visual=$true},
    @{name='ice-small-fit'; seed=[uint32]3781979309; profile='grammar_ice'; size='small'; maxAttempts=1},
    @{name='ice-terrace'; seed=[uint32]1852032700; profile='grammar_ice'; size='normal'; concept='ice_bisecting_cliff_terrace'; regionalCover=$true},
    @{name='ice-neck-cover'; seed=[uint32]4286839034; profile='grammar_ice'; size='normal'; concept='ice_forest_corridor'; regionalCover=$true},
    # The full-edge shore and its reserved inland districts leave this compact
    # seed without a legal lagoon apron. It remains a beach identity fixture.
    @{name='beach-small'; seed=[uint32]2357226459; profile='grammar_beach'; size='small'},
    @{name='beach-normal'; seed=[uint32]817487634; profile='grammar_beach'; size='normal'; lagoon=$true},
    @{name='beach-xl'; seed=[uint32]1010684679; profile='grammar_beach'; size='xl'; lagoon=$true},
    @{name='beach-corner-large-a'; seed=[uint32]1444516810; profile='grammar_beach'; size='large'; lagoon=$true},
    @{name='beach-corner-large-b'; seed=[uint32]3667617587; profile='grammar_beach'; size='large'; lagoon=$true},
    @{name='beach-corner-xl'; seed=[uint32]1243261107; profile='grammar_beach'; size='xl'; lagoon=$true; lagoonShapes=@('channel','pond'); minBodies=2},
    @{name='jungle-tributary'; seed=[uint32]1; profile='grammar_jungle'; size='normal'; minBranches=1},
    @{name='jungle-xl-route-rescue'; seed=[uint32]554436973; profile='grammar_jungle'; size='xl'; maxAttempts=3},
    @{name='jungle-circuit-exposure'; seed=[uint32]2346069788; profile='grammar_jungle'; size='normal'; maxAttempts=1},
    @{name='jungle-structure-approach'; seed=[uint32]2388137588; profile='grammar_jungle'; size='normal'; maxAttempts=1},
    @{name='jungle-crossing-cover'; seed=[uint32]963766813; profile='grammar_jungle'; size='normal'; maxAttempts=1},
    @{name='jungle-island-retry'; seed=[uint32]9; profile='grammar_jungle'; size='normal'; maxAttempts=2},
    @{name='jungle-lake-compound-retry'; seed=[uint32]3; profile='grammar_jungle'; size='normal'; maxAttempts=2; firstRejection='mission_structure_targets_too_low:1/2'},
    @{name='jungle-inland-cover-retry'; seed=[uint32]10; profile='grammar_jungle'; size='normal'; maxAttempts=2; firstRejection='route_exposure_too_high:91/48'},
    @{name='named-ice-maze'; seed=[uint32]521999100; profile='grammar_ice_maze'; size='small'; named=$true},
    @{name='named-ice-skidoo'; seed=[uint32]2422605034; profile='grammar_ice_skidoo_jump'; size='large'; named=$true}
)
if($CaseName) {
    foreach($name in $CaseName) {
        if($name -notin $cases.name) { throw "Unknown biome regression case: $name" }
    }
    $cases = @($cases | Where-Object { $_.name -in $CaseName })
}
$summary = @()
foreach($case in $cases) {
    $records = @{}
    foreach($runtime in @('Jit','Interpreter')) {
        $stem = Join-Path $OutputDir ($case.name+'-'+$runtime)
        & (Join-Path $root 'Tools/Pipeline/RegenerateRandomMap.ps1') -Seed $case.seed `
            -Profile $case.profile -MapSize $case.size -MapPath ($stem+'.map') `
            -ScriptRuntime $runtime -ProfileTimings -Script Tests/MapGenBiomeContracts.js *> ($stem+'.log')
        $record = Get-Content -LiteralPath ($stem+'.mapgen.json') -Raw | ConvertFrom-Json
        $context = $record.context
        if(-not $context.materialized -or -not $context.liveValidation.ok) {
            throw "$($case.name) $runtime failed materialization or live validation"
        }
        if($case.landscape -and ($context.concept -ne 'ice_regional' -or
            $context.regionalPlan.landscape -ne $case.landscape)) {
            throw "$($case.name) $runtime selected a different landscape"
        }
        if($case.concept -and $context.concept -ne $case.concept) {
            throw "$($case.name) $runtime selected a different concept"
        }
        if($case.regionalCover -and -not $context.v3.intentStyleContract.regionalCover) {
            throw "$($case.name) $runtime lost its regional forest shaping"
        }
        if($case.cliff -and -not $context.v3.intentStyleContract.cliff) {
            throw "$($case.name) $runtime lost its combined cliff and water terrain"
        }
        if($case.maxAttempts -and @($record.retry.attempts).Count -gt $case.maxAttempts) {
            throw "$($case.name) $runtime exceeded its retry limit"
        }
        if($case.firstRejection -and $case.firstRejection -notin @($record.retry.attempts[0].reasons)) {
            throw "$($case.name) $runtime lost its expected rejection reason"
        }
        if($case.visual) {
            & python (Join-Path $root 'Tools/Analysis/MapVisualAudit.py') ($stem+'.map') `
                --strict --output-dir ($stem+'-visual') *>> ($stem+'.log')
            if($LASTEXITCODE -ne 0) { throw "$($case.name) $runtime failed its saved-tile visual audit" }
        }
        if($case.lagoon -and [int]$context.grammarPlan.liveTerrain.interiorWaterCells -lt 10) {
            throw "$($case.name) $runtime lost its inland lagoon"
        }
        $bodies = @($context.grammarPlan.liveTerrain.interiorWaterBodies)
        if($case.minBodies -and $bodies.Count -lt $case.minBodies) {
            throw "$($case.name) $runtime lost separate inland water bodies"
        }
        foreach($shape in $case.lagoonShapes) {
            if($shape -notin $bodies.shape) { throw "$($case.name) $runtime lost its $shape" }
        }
        if($case.named -and $context.regionalPlan) {
            throw "$($case.name) $runtime incorrectly entered regional generation"
        }
        $resultPath = Join-Path $root 'Run/mapgen_biome_contracts.json'
        $result = Get-Content -LiteralPath $resultPath -Raw | ConvertFrom-Json
        if(-not $result.ok) { throw "Biome contracts failed: $($case.name) $runtime" }
        if($case.minBranches -and [int]$result.riverBranches -lt $case.minBranches) {
            throw "$($case.name) $runtime lost its river tributary"
        }
        Copy-Item -LiteralPath $resultPath -Destination ($stem+'.contracts.json')
        $records[$runtime] = $record
        Write-Output "$($case.name) $runtime passed"
    }
    foreach($extension in @('.map','.spt')) {
        $jit = Join-Path $OutputDir ($case.name+'-Jit'+$extension)
        $interpreter = Join-Path $OutputDir ($case.name+'-Interpreter'+$extension)
        if((Get-FileHash -LiteralPath $jit).Hash -ne (Get-FileHash -LiteralPath $interpreter).Hash) {
            throw "$($case.name) output differs between runtimes: $extension"
        }
    }
    if(($records.Jit.retry.attempts.seed -join ',') -ne ($records.Interpreter.retry.attempts.seed -join ',')) {
        throw "$($case.name) retry sequence differs between runtimes"
    }
    $summary += [pscustomobject]@{name=$case.name; seed=$case.seed; profile=$case.profile;
        size=$case.size; backendParity=$true; attempts=@($records.Jit.retry.attempts).Count}
    $summary | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $OutputDir 'summary.json') -Encoding UTF8
}
