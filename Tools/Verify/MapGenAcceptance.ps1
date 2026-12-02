<# Normal-mode acceptance through the real executable. Optional full matrix
   adds biome/size coverage; failures always produce a nonzero exit status. #>
param(
    [string]$ExePath = (Join-Path $PSScriptRoot '../../Run/openfodder.exe'),
    [string]$OutputDir = (Join-Path $PSScriptRoot '../../MapDumps/MapGenAcceptance'),
    [switch]$Full,
    [switch]$Extended,
    [switch]$IceOnly,
    [int]$SeedCount = 0,
    [uint32]$SeedBase = 1000,
    [ValidateRange(1,3600)][int]$TimeoutSeconds = 300,
    [switch]$SkipRepeat
)
$ErrorActionPreference = 'Stop'
$OutputDir = [IO.Path]::GetFullPath($OutputDir)
$ExePath = [IO.Path]::GetFullPath($ExePath)
New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null
if(Get-ChildItem -LiteralPath $OutputDir | Select-Object -First 1) {
    throw 'Acceptance output directory must be empty. Choose a new OutputDir.'
}
$pipeline = Join-Path $PSScriptRoot '../Pipeline/RegenerateRandomMap.ps1'
$cases = @()
if($SeedCount -gt 0) {
    for($i=0; $i -lt $SeedCount; ++$i) {
        $cases += @{ seed=[uint32](([uint64]$SeedBase + $i) % 4294967296); profile='grammar_ice'; size='normal' }
    }
} else {
    $cases = @(
        @{seed=[uint32]982341001; profile='grammar_ice'; size='normal'; script='Tests/MapGenContracts.js'},
        @{seed=[uint32]982341002; profile='grammar_ice'; size='xl'}
    )
    if(-not $IceOnly) {
        $cases += @(
            @{seed=[uint32]0; profile='grammar_jungle'; size='normal'},
            @{seed=[uint32]982341003; profile='grammar_jungle'; size='normal'},
            @{seed=[uint32]982341004; profile='grammar_beach'; size='normal'},
            @{seed=[uint32]4294967295; profile='grammar_ice'; size='normal'}
        )
    }
}
if($Full) {
    foreach($profile in @('grammar_ice', 'grammar_jungle', 'grammar_beach')) {
        foreach($size in @('small', 'large', 'xl')) {
            $cases += @{seed=[uint32]3156408432; profile=$profile; size=$size}
        }
    }
}
if($Extended -or $Full) {
    $cases += @(
        @{name='mission_layout_contracts'; seed=[uint32]44117; profile='grammar_jungle'; size='normal'; script='Tests/MapGenMissionContracts.js'},
        @{name='settlement_layout_contracts'; seed=[uint32]44117; profile='grammar_jungle'; size='normal'; script='Tests/MapGenSettlementContracts.js'},
        @{name='settlement_detail_contracts'; seed=[uint32]44117; profile='grammar_ice'; size='normal'; script='Tests/MapGenSettlementDetailContracts.js'},
        @{name='settlement_scene_contracts'; seed=[uint32]1543450075; profile='grammar_ice'; size='large'; script='Tests/MapGenSettlementSceneContracts.js'},
        @{name='regional_layout_contracts'; seed=[uint32]44117; profile='grammar_jungle'; size='normal'; script='Tests/MapGenRegionalContracts.js'},
        @{name='scene_forest_contracts'; seed=[uint32]44117; profile='grammar_ice'; size='normal'; script='Tests/MapGenSceneForestContracts.js'},
        @{name='grass_region_contracts'; seed=[uint32]87111; profile='grammar_jungle'; size='normal'; script='Tests/MapGenGrassRegionContracts.js'},
        @{name='ground_scene_contracts'; seed=[uint32]87111; profile='grammar_ice'; size='normal'; script='Tests/MapGenGroundSceneContracts.js'},
        @{name='ground_search_contracts'; seed=[uint32]87111; profile='grammar_ice'; size='normal'; script='Tests/MapGenGroundSearchContracts.js'},
        @{name='terrain_scene_contracts'; seed=[uint32]44117; profile='grammar_jungle'; size='normal'; script='Tests/MapGenTerrainSceneContracts.js'},
        @{name='visual_composition_contracts'; seed=[uint32]44117; profile='grammar_jungle'; size='normal'; script='Tests/MapGenVisualCompositionContracts.js'},
        @{name='anchor_spacing_contracts'; seed=[uint32]510211; profile='grammar_jungle'; size='large'; script='Tests/MapGenAnchorSpacingContracts.js'},
        @{name='distribution_cliff_contracts'; seed=[uint32]804109; profile='grammar_jungle'; size='xl'; script='Tests/MapGenDistributionContracts.js'},
        @{name='distribution_water_contracts'; seed=[uint32]145913; profile='grammar_jungle'; size='xl'; script='Tests/MapGenDistributionContracts.js'},
        @{name='distribution_span_contracts'; seed=[uint32]804109; profile='grammar_river_crossing'; size='xl'; script='Tests/MapGenDistributionContracts.js'},
        @{name='activity_plan_contracts'; seed=[uint32]510211; profile='grammar_ice'; size='xl'; script='Tests/MapGenActivityContracts.js'},
        @{name='activity_river_contracts'; seed=[uint32]223019; profile='grammar_river_crossing'; size='xl'; script='Tests/MapGenActivityContracts.js'},
        @{name='recovery_contracts'; seed=[uint32]223019; profile='grammar_jungle'; size='xl'; script='Tests/MapGenRecoveryContracts.js'},
        @{name='bridge_shore_contracts'; seed=[uint32]223019; profile='grammar_jungle'; size='xl'; script='Tests/MapGenBridgeShoreContracts.js'},
        @{name='river_continuity_contracts'; seed=[uint32]223019; profile='grammar_jungle'; size='xl'; script='Tests/MapGenContinuityContracts.js'},
        @{name='river_bridge_access'; seed=[uint32]478193; profile='grammar_jungle'; size='xl'; script='Tests/MapGenContinuityContracts.js'},
        @{name='beach_spawn_continuity'; seed=[uint32]390731; profile='grammar_beach'; size='xl'; script='Tests/MapGenContinuityContracts.js'},
        @{name='cover_skip_contracts'; seed=[uint32]992233; profile='grammar_jungle_maze'; size='xl'; script='Tests/MapGenCoverSkipContracts.js'},
        @{name='maze_branch_contracts'; seed=[uint32]992233; profile='grammar_jungle_maze'; size='xl'; script='Tests/MapGenMazeBranchContracts.js'},
        @{name='ice_cliff_landing'; seed=[uint32]992233; profile='grammar_ice'; size='xl'},
        @{name='ice_terrace_screen'; seed=[uint32]390731; profile='grammar_ice'; size='xl'},
        @{name='optimization_contracts'; seed=[uint32]3156408432; profile='grammar_beach'; size='xl'; script='Tests/MapGenOptimizationContracts.js'},
        @{name='connectivity_contracts'; seed=[uint32]145913; profile='grammar_jungle_forest_corridor'; size='xl'; script='Tests/MapGenConnectivityContracts.js'},
        @{name='latency_contracts'; seed=[uint32]145913; profile='grammar_beach'; size='xl'; script='Tests/MapGenLatencyContracts.js'},
        @{name='plan_preflight_contracts'; seed=[uint32]390731; profile='grammar_beach'; size='xl'; script='Tests/MapGenPlanPreflightContracts.js'},
        @{name='river_budget_small'; seed=[uint32]478193; profile='grammar_river_crossing'; size='small'},
        @{name='short_branch_spawn'; seed=[uint32]1003; profile='grammar_river_crossing'; size='small'},
        @{name='pickup_selection_contracts'; seed=[uint32]4294967295; profile='grammar_ice'; size='xl'; script='Tests/MapGenPickupContracts.js'},
        @{name='visual_ice_shore_canopy'; seed=[uint32]4294967295; profile='grammar_ice'; size='xl'; script='Tests/MapGenRetryContracts.js'},
        @{name='visual_ice_tree_shore'; seed=[uint32]390731; profile='grammar_ice'; size='normal'},
        @{name='beach_identity_contracts'; seed=[uint32]260908106; profile='grammar_beach'; size='large'; script='Tests/MapGenBeachIdentityContracts.js'},
        @{name='shore_beach_large'; seed=[uint32]260908106; profile='grammar_beach'; size='large'; script='Tests/MapGenShoreContracts.js'},
        @{name='shore_beach_xl'; seed=[uint32]260908106; profile='grammar_beach'; size='xl'; script='Tests/MapGenShoreContracts.js'},
        @{name='shore_river'; seed=[uint32]260908106; profile='grammar_river_crossing'; size='large'; script='Tests/MapGenShoreContracts.js'},
        @{name='sub1_river_channel'; seed=[uint32]260908106; profile='grammar_river_crossing'; size='large'},
        @{name='polish_contracts'; seed=[uint32]260908103; profile='grammar_jungle'; size='small'; script='Tests/MapGenPolishContracts.js'},
        @{name='outlier_contracts'; seed=[uint32]260908106; profile='grammar_beach'; size='xl'; script='Tests/MapGenOutlierContracts.js'},
        @{name='planning_search_contracts'; seed=[uint32]260908103; profile='grammar_jungle'; size='large'; script='Tests/MapGenPlanningSearchContracts.js'},
        @{name='reliability_contracts'; seed=[uint32]260908106; profile='grammar_jungle_maze'; size='small'; script='Tests/MapGenReliabilityContracts.js'},
        @{name='reliability_maze_103'; seed=[uint32]260908103; profile='grammar_jungle_maze'; size='small'},
        @{name='reliability_maze_106'; seed=[uint32]260908106; profile='grammar_jungle_maze'; size='small'},
        @{name='reliability_river_normal'; seed=[uint32]260908106; profile='grammar_jungle_river_crossing'; size='normal'},
        @{name='reliability_river_xl'; seed=[uint32]260908103; profile='grammar_jungle_river_crossing'; size='xl'},
        @{name='reliability_corridor_large'; seed=[uint32]260908106; profile='grammar_jungle_forest_corridor'; size='large'},
        @{name='reliability_corridor_xl'; seed=[uint32]260908103; profile='grammar_jungle_forest_corridor'; size='xl'},
        @{name='repair_contracts'; seed=[uint32]260908103; profile='grammar_jungle'; size='normal'; script='Tests/MapGenRepairContracts.js'},
        @{name='layout_contracts'; seed=[uint32]982341001; profile='grammar_ice'; size='normal'; script='Tests/MapGenLayoutContracts.js'},
        @{name='jungle_maze'; seed=[uint32]982341003; profile='grammar_jungle_maze'; size='normal'},
        @{name='jungle_river'; seed=[uint32]982341003; profile='grammar_jungle_river_crossing'; size='normal'},
        @{name='jungle_corridor'; seed=[uint32]982341003; profile='grammar_jungle_forest_corridor'; size='normal'},
        @{name='escort_rescue'; seed=[uint32]982341003; profile='grammar_jungle'; size='normal'; script='Tests/MapGenRescue.js'},
        @{name='escort_civilian'; seed=[uint32]982341001; profile='grammar_ice'; size='normal'; script='Tests/MapGenCivilian.js'},
        @{name='mp_ice_deathmatch'; seed=[uint32]101; profile='grammar_ice'; size='normal'; mode='deathmatch'},
        @{name='mp_jungle_rescue'; seed=[uint32]101; profile='grammar_jungle'; size='normal'; mode='rescue-prisoner'},
        @{name='mp_beach_squad'; seed=[uint32]101; profile='grammar_beach'; size='normal'; mode='squad-deathmatch'}
    )
}
$results = @()
foreach($case in $cases) {
    $name = "$($case.profile)_$($case.size)_$($case.seed)"
    if($case.name) { $name = $case.name }
    $mapPath = Join-Path $OutputDir ($name + '.map')
    $result = [ordered]@{name=$name; seed=$case.seed; profile=$case.profile; size=$case.size; ok=$false}
    $timer = [Diagnostics.Stopwatch]::StartNew()
    try {
        & $pipeline -Seed $case.seed -Profile $case.profile -MapSize $case.size -MapPath $mapPath -ExePath $ExePath -Script $case.script -MultiplayerMode $case.mode -ProfileTimings -TimeoutSeconds $TimeoutSeconds *> (Join-Path $OutputDir ($name + '.log'))
        $metadata = Get-Content -LiteralPath ([IO.Path]::ChangeExtension($mapPath,'.mapgen.json')) -Raw | ConvertFrom-Json
        $context = $metadata.context
        if(-not $context.materialized -or $context.liveValidation.ok -ne $true -or $context.liveValidation.skipped) {
            throw 'Final live validation did not run successfully'
        }
        if($metadata.random.seed -ne $case.seed -or $context.requestedSeed -ne $case.seed) { throw 'Seed changed' }
        if(-not $case.mode -and $context.profile -ne $case.profile) { throw 'Profile changed' }
        if($case.mode -and $context.liveValidation.mode -ne 'multiplayer') { throw 'Multiplayer validation did not run' }
        if(-not $case.mode -and $case.profile -eq 'grammar_ice' -and -not $context.concept) { throw 'Ice did not route through a concept' }
        if($case.profile -ne 'grammar_ice' -and $context.concept) { throw 'Unexpected concept routing' }
        if($case.name -eq 'escort_rescue' -and $context.liveValidation.counts.hostageRoutesChecked -lt 1) { throw 'Rescue actor routes were not checked' }
        if($case.name -eq 'escort_civilian' -and $context.liveValidation.counts.civilian_homeRoutesChecked -lt 1) { throw 'Civilian escort routes were not checked' }
        if($context.concept -and $context.driftValidation.ok -ne $true) { throw 'Final drift did not pass' }
        if(-not $case.mode) {
            if($context.gameplayPlan.ok -ne $true) { throw 'Gameplay layout was not planned' }
            foreach($entry in $context.gameplayPlan.entries) {
                if(-not $entry.committed) { throw 'A planned building was not committed' }
                $matching = @($context.liveStructurePlacements | Where-Object {
                    $_.tileX -eq $entry.candidate.tileX -and $_.tileY -eq $entry.candidate.tileY -and
                    $_.spec.building -eq $entry.spec.building -and $_.spec.sprite -eq $entry.spec.sprite
                })
                if($matching.Count -ne 1) { throw 'Planned and committed building positions differ' }
            }
        }
        if($metadata.replay.outputs.map -ne (Get-FileHash -LiteralPath $mapPath).Hash.ToLowerInvariant()) { throw 'Map hash mismatch' }
        if($metadata.replay.outputs.sprites -ne (Get-FileHash -LiteralPath ([IO.Path]::ChangeExtension($mapPath,'.spt'))).Hash.ToLowerInvariant()) { throw 'Sprite hash mismatch' }
        $selected = @($context.retry.attempts | Where-Object attempt -eq $context.selectedAttempt)
        if($selected.Count -ne 1 -or $selected[0].stage -ne 'accepted' -or $selected[0].liveValidation.ok -ne $true) { throw 'Retry accepted an incomplete attempt' }
        $result.ok = $true
        $result.attempts = $context.retry.totalAttempts
        $result.generationMs = ($context.retry.attempts | Measure-Object elapsedMs -Sum).Sum
        $result.concept = $context.concept
    } catch { $result.error = [string]$_ }
    $result.wallMs = $timer.ElapsedMilliseconds
    $results += [pscustomobject]$result
    Write-Host "$name : $($result.ok) ($($result.wallMs) ms)"
}

if(-not $SkipRepeat -and @($results | Where-Object ok).Count) {
    $first = @($results | Where-Object ok)[0]
    $original = Join-Path $OutputDir ($first.name + '.map')
    $repeat = Join-Path $OutputDir ($first.name + '_repeat.map')
    $result = [ordered]@{name='determinism_and_failed_publication'; ok=$false}
    try {
        & $pipeline -Seed $first.seed -Profile $first.profile -MapSize $first.size -MapPath $repeat -ExePath $ExePath -TimeoutSeconds $TimeoutSeconds *> (Join-Path $OutputDir 'repeat.log')
        foreach($extension in @('.map','.spt')) {
            if((Get-FileHash -LiteralPath ([IO.Path]::ChangeExtension($original,$extension))).Hash -ne
               (Get-FileHash -LiteralPath ([IO.Path]::ChangeExtension($repeat,$extension))).Hash) { throw "Nondeterministic $extension" }
        }
        $before = @{}
        foreach($extension in @('.map','.spt','.mapgen.json')) {
            $before[$extension] = (Get-FileHash -LiteralPath ([IO.Path]::ChangeExtension($repeat,$extension))).Hash
        }
        $rejected = $false
        try {
            # Deliberately wrong dimensions exercise failure without editing runtime data.
            & $pipeline -Seed $first.seed -Profile $first.profile -MapSize $first.size -Width 1 -Height 1 -MapPath $repeat -ExePath $ExePath -TimeoutSeconds $TimeoutSeconds *> (Join-Path $OutputDir 'expected_failure.log')
        } catch { $rejected = $true }
        if(-not $rejected) { throw 'Invalid dimensions were accepted' }
        foreach($extension in $before.Keys) {
            if($before[$extension] -ne (Get-FileHash -LiteralPath ([IO.Path]::ChangeExtension($repeat,$extension))).Hash) { throw "Failed run replaced $extension" }
        }
        $rejected = $false
        try {
            & $pipeline -Seed $first.seed -Profile '__invalid_review_profile' -MapSize $first.size -MapPath $repeat -ExePath $ExePath -TimeoutSeconds $TimeoutSeconds *> (Join-Path $OutputDir 'expected_native_failure.log')
        } catch { $rejected = $true }
        if(-not $rejected) { throw 'Invalid profile was accepted by the executable' }
        $failure = Get-Content -LiteralPath ([IO.Path]::ChangeExtension($repeat,'.failure.json')) -Raw | ConvertFrom-Json
        if($failure.context.retry.totalAttempts -ne 1) { throw 'Invalid profile consumed multiple attempts' }
        foreach($extension in $before.Keys) {
            if($before[$extension] -ne (Get-FileHash -LiteralPath ([IO.Path]::ChangeExtension($repeat,$extension))).Hash) { throw "Native failure replaced $extension" }
        }
        $result.ok = $true
    } catch { $result.error = [string]$_ }
    $results += [pscustomobject]$result
}
$savedMaps = @($results | Where-Object { $_.ok -and $_.profile } | ForEach-Object {
    Join-Path $OutputDir ($_.name + '.map')
})
if($savedMaps.Count) {
    $visual = [ordered]@{name='saved_map_visuals'; ok=$false}
    try {
        & (Join-Path $PSScriptRoot 'MapGenVisualCheck.ps1') -MapPaths $savedMaps -OutputDir (Join-Path $OutputDir 'visual')
        $visual.ok = $true
    } catch { $visual.error = [string]$_ }
    $results += [pscustomobject]$visual
}
$results | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $OutputDir 'acceptance.json') -Encoding UTF8
& python (Join-Path $PSScriptRoot '../Analysis/AcceptedMapQuality.py') $OutputDir
if($LASTEXITCODE -ne 0) { throw 'Accepted map quality analysis failed' }
if(@($results | Where-Object { -not $_.ok }).Count) { throw 'MapGen acceptance failed; see acceptance.json' }
Write-Host 'MapGen acceptance passed.'
