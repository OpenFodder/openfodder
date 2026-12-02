<#
.SYNOPSIS
Run replacement grammar profile batches and compare them to official targets.

.DESCRIPTION
Wraps the executable-backed SmokeRandomMaps pipeline for grammar_jungle,
grammar_beach, and grammar_ice, then runs the generated-vs-original target
comparison over the emitted mapgen metadata. This does not use WSH/cscript.
#>

param(
    [string[]]$Profile = @('grammar_jungle', 'grammar_beach', 'grammar_ice'),
    [uint32]$SeedStart = 2000,
    [int]$SeedCount = 100,
    [string]$OutputDir,
    [switch]$RenderReviewSet,
    [int]$ReviewPerProfile = 2,
    [int]$TimeoutSeconds = 180,
    [int]$RenderTimeoutSeconds = 180,
    [int]$RenderScale = 2,
    [switch]$PublishDocumentation
)

$ErrorActionPreference = 'Stop'

$projectRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
if(-not $OutputDir) {
    $stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
    $OutputDir = Join-Path (Join-Path $projectRoot 'MapDumps/GrammarReplacementBatch') $stamp
}
$OutputDir = [IO.Path]::GetFullPath($OutputDir)

$smokeScript = Join-Path $projectRoot 'Tools/Pipeline/SmokeRandomMaps.ps1'
$comparisonScript = Join-Path $projectRoot 'Tools/Corpus/GrammarGeneratedTargetComparison.py'
$renderScript = Join-Path $projectRoot 'Tools/Pipeline/RenderMapWithTileIds.ps1'
$smokeJson = Join-Path $OutputDir 'SmokeRandomMaps.json'
$comparisonJson = Join-Path $OutputDir 'GrammarValidation.json'
$comparisonMarkdown = Join-Path $OutputDir 'GrammarValidation.md'
$reviewDir = Join-Path $OutputDir 'review-renders'

if(-not (Test-Path -LiteralPath $OutputDir)) {
    New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null
}

$smokeExitCode = 0
& powershell -NoProfile -ExecutionPolicy Bypass -File $smokeScript `
    -Mode campaign `
    -Profile ($Profile -join ',') `
    -SeedStart $SeedStart `
    -SeedCount $SeedCount `
    -OutputDir $OutputDir `
    -TimeoutSeconds $TimeoutSeconds `
    -RenderTimeoutSeconds $RenderTimeoutSeconds `
    -NoAudit
$smokeExitCode = $LASTEXITCODE

if(-not (Test-Path -LiteralPath $smokeJson)) {
    throw "Smoke report was not produced: $smokeJson"
}

$metadataGlob = Join-Path (Join-Path $OutputDir 'maps') '*.mapgen.json'
& python $comparisonScript $metadataGlob --out $comparisonJson --markdown $comparisonMarkdown
$comparisonExitCode = $LASTEXITCODE

if($comparisonExitCode -ne 0) {
    throw "Generated-vs-original comparison failed with exit code $comparisonExitCode"
}

$rendered = @()
if($RenderReviewSet) {
    if(-not (Test-Path -LiteralPath $reviewDir)) {
        New-Item -ItemType Directory -Path $reviewDir -Force | Out-Null
    }

    $smoke = Get-Content -LiteralPath $smokeJson -Raw | ConvertFrom-Json
    foreach($profileName in $Profile) {
        $profileResults = @($smoke.results | Where-Object { $_.kind -eq 'campaign' -and $_.profile -eq $profileName })
        $selected = @()
        $selected += @($profileResults | Where-Object { $_.ok } | Select-Object -First $ReviewPerProfile)
        $selected += @($profileResults | Where-Object { -not $_.ok } | Select-Object -First $ReviewPerProfile)

        foreach($item in $selected) {
            if(-not (Test-Path -LiteralPath $item.mapPath)) {
                continue
            }
            $renderPath = Join-Path $reviewDir (([IO.Path]::GetFileNameWithoutExtension($item.mapPath)) + '.tiles.png')
            & powershell -NoProfile -ExecutionPolicy Bypass -File $renderScript `
                -MapPath $item.mapPath `
                -OutputPath $renderPath `
                -Scale $RenderScale
            $rendered += [ordered]@{
                profile = $profileName
                seed = $item.seed
                ok = [bool]$item.ok
                mapPath = $item.mapPath
                renderPath = $renderPath
            }
        }
    }
}

$smokeReport = Get-Content -LiteralPath $smokeJson -Raw | ConvertFrom-Json
$comparisonReport = Get-Content -LiteralPath $comparisonJson -Raw | ConvertFrom-Json

$summary = [ordered]@{
    schema = 1
    generatedAtUtc = [DateTime]::UtcNow.ToString('o')
    outputDir = $OutputDir
    profiles = $Profile
    seedStart = $SeedStart
    seedCount = $SeedCount
    expectedMapCount = $SeedCount * $Profile.Count
    smokeExitCode = $smokeExitCode
    comparisonExitCode = $comparisonExitCode
    smokeSummary = $smokeReport.summary
    comparisonSummary = $comparisonReport.summary
    smokeJson = $smokeJson
    smokeMarkdown = Join-Path $OutputDir 'SmokeRandomMaps.md'
    comparisonJson = $comparisonJson
    comparisonMarkdown = $comparisonMarkdown
    reviewDir = if($RenderReviewSet) { $reviewDir } else { $null }
    renderedReviewSet = $rendered
}

$summaryJson = Join-Path $OutputDir 'GrammarReplacementBatchEvidence.json'
$summaryMarkdown = Join-Path $OutputDir 'GrammarReplacementBatchEvidence.md'
$summary | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $summaryJson -Encoding UTF8

$lines = @(
    '# Grammar Replacement Batch Evidence',
    '',
    ('- Output: `{0}`' -f $OutputDir),
    ('- Profiles: `{0}`' -f ($Profile -join ', ')),
    ('- Seed start: `{0}`' -f $SeedStart),
    ('- Seed count per profile: `{0}`' -f $SeedCount),
    ('- Expected maps: `{0}`' -f $summary.expectedMapCount),
    ('- Smoke exit code: `{0}`' -f $smokeExitCode),
    ('- Smoke total: `{0}`; passed: `{1}`; failed: `{2}`; pass rate: `{3}`' -f $smokeReport.summary.total, $smokeReport.summary.passed, $smokeReport.summary.failed, $smokeReport.summary.passRate),
    ('- Comparison status: `{0}`; inputs: `{1}`' -f $comparisonReport.summary.overallStatus, $comparisonReport.summary.inputCount),
    ('- Smoke JSON: `{0}`' -f $smokeJson),
    ('- Comparison JSON: `{0}`' -f $comparisonJson),
    ('- Comparison Markdown: `{0}`' -f $comparisonMarkdown)
)
if($RenderReviewSet) {
    $lines += ('- Review renders: `{0}`' -f $reviewDir)
    $lines += ''
    $lines += '## Rendered Review Set'
    $lines += ''
    $lines += '| Profile | Seed | OK | Render |'
    $lines += '| --- | ---: | --- | --- |'
    foreach($item in $rendered) {
        $lines += ('| {0} | {1} | {2} | {3} |' -f $item.profile, $item.seed, $item.ok, $item.renderPath)
    }
}
$lines -join "`n" | Set-Content -LiteralPath $summaryMarkdown -Encoding UTF8

if($PublishDocumentation) {
    $documentationGenerated = Join-Path $projectRoot 'Documentation/Generated'
    New-Item -ItemType Directory -Path $documentationGenerated -Force | Out-Null
    Copy-Item -LiteralPath $summaryJson -Destination (Join-Path $documentationGenerated 'RandomMapGenerator_BatchEvidence.json') -Force
    Copy-Item -LiteralPath $summaryMarkdown -Destination (Join-Path $documentationGenerated 'RandomMapGenerator_BatchEvidence.md') -Force
    Copy-Item -LiteralPath $comparisonJson -Destination (Join-Path $documentationGenerated 'RandomMapGenerator_GrammarValidation.json') -Force
    Copy-Item -LiteralPath $comparisonMarkdown -Destination (Join-Path $documentationGenerated 'RandomMapGenerator_GrammarValidation.md') -Force
}

Write-Output "batch output=$OutputDir summary=$summaryJson comparison=$comparisonJson"
