<# Integration check for the strict saved-map visual audit and its fault fixture. #>
param(
    [string]$OutputDir = (Join-Path (Split-Path -Parent (Split-Path -Parent $PSScriptRoot)) 'MapDumps/MapGenVisualCheckTest')
)
$ErrorActionPreference = 'Stop'

$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$regen = Join-Path $PSScriptRoot '../Pipeline/RegenerateRandomMap.ps1'
$visual = Join-Path $PSScriptRoot 'MapGenVisualCheck.ps1'
$fixture = Join-Path $root 'Run/Scripts/Tests/MapGenVisualFaultFixture.js'
$seed = [uint32]4294967295
$mapSize = 'XL'
$OutputDir = [IO.Path]::GetFullPath($OutputDir)

if(Test-Path -LiteralPath $OutputDir) {
    $items = @(Get-ChildItem -LiteralPath $OutputDir -Force)
    if($items.Count) { throw "OutputDir must be fresh: $OutputDir" }
} else {
    New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null
}
if(-not (Test-Path -LiteralPath $fixture)) { throw "Fault fixture missing: $fixture" }

$positiveMap = Join-Path $OutputDir 'positive.map'
$negativeMap = Join-Path $OutputDir 'negative.map'
$positiveMeta = Join-Path $OutputDir 'positive.mapgen.json'
$negativeMeta = Join-Path $OutputDir 'negative.mapgen.json'

& $regen -Seed $seed -MapSize $mapSize -Profile grammar_ice `
    -MapPath $positiveMap -MetadataPath $positiveMeta *> (Join-Path $OutputDir 'positive-generation.log')
foreach($path in @($positiveMap, $positiveMeta)) {
    if(-not (Test-Path -LiteralPath $path)) { throw "Positive artifact missing: $path" }
}

$positiveAuditDir = Join-Path $OutputDir 'positive-audit'
& $visual -MapPaths $positiveMap -OutputDir $positiveAuditDir *> (Join-Path $OutputDir 'positive-visual.log')
$positiveAuditPath = Join-Path $positiveAuditDir 'audit.json'
if(-not (Test-Path -LiteralPath $positiveAuditPath)) { throw 'Positive audit.json missing' }
$positiveReports = @(Get-Content -LiteralPath $positiveAuditPath -Raw | ConvertFrom-Json)
$positiveErrors = @($positiveReports | ForEach-Object { @($_.findings | Where-Object severity -eq 'error') })
if($positiveErrors.Count) { throw "Positive control has $($positiveErrors.Count) visual errors" }

& $regen -Seed $seed -MapSize $mapSize -Profile grammar_ice `
    -MapPath $negativeMap -MetadataPath $negativeMeta -Script 'Tests/MapGenVisualFaultFixture.js' *> (Join-Path $OutputDir 'negative-generation.log')
foreach($path in @($negativeMap, $negativeMeta)) {
    if(-not (Test-Path -LiteralPath $path)) { throw "Negative artifact missing: $path" }
}

$negativeAuditDir = Join-Path $OutputDir 'negative-audit'
$negativeCheckError = $null
try {
    & $visual -MapPaths $negativeMap -OutputDir $negativeAuditDir *> (Join-Path $OutputDir 'negative-visual.log')
    throw 'Negative visual check unexpectedly passed'
} catch {
    $negativeCheckError = [string]$_
}
if(-not $negativeCheckError) { throw 'Negative visual check did not fail as expected' }
if($negativeCheckError -notmatch 'Saved-map visual checks failed') {
    throw "Negative visual check failed for an unexpected reason: $negativeCheckError"
}

$negativeAuditPath = Join-Path $negativeAuditDir 'audit.json'
$negativeHtmlPath = Join-Path $negativeAuditDir 'audit.html'
foreach($path in @($negativeAuditPath, $negativeHtmlPath)) {
    if(-not (Test-Path -LiteralPath $path)) { throw "Negative visual artifact missing: $path" }
}
$negativeReports = @(Get-Content -LiteralPath $negativeAuditPath -Raw | ConvertFrom-Json)
$negativeFindings = @($negativeReports | ForEach-Object { @($_.findings | Where-Object severity -eq 'error') })
$requiredRules = @('ice_missing_shore_apron', 'ice_unsupported_canopy_strip')
$html = Get-Content -LiteralPath $negativeHtmlPath -Raw
foreach($rule in $requiredRules) {
    $finding = $negativeFindings | Where-Object rule -eq $rule | Select-Object -First 1
    if(-not $finding) { throw "Negative audit missing required rule: $rule" }
    $stem = [IO.Path]::GetFileNameWithoutExtension([string]$negativeReports[0].map)
    $cropName = "${stem}_$($finding.x)_$($finding.y).png"
    $cropPath = Join-Path $negativeAuditDir (Join-Path 'crops' $cropName)
    if(-not (Test-Path -LiteralPath $cropPath)) { throw "Representative crop missing for ${rule}: $cropPath" }
    if($html.IndexOf(('crops/' + $cropName), [StringComparison]::OrdinalIgnoreCase) -lt 0) {
        throw "Representative crop is not linked in audit.html for $rule"
    }
}

$summary = [ordered]@{
    seed = $seed
    mapSize = $mapSize
    positive = [ordered]@{ map = $positiveMap; errors = $positiveErrors.Count; audit = $positiveAuditPath }
    negative = [ordered]@{ map = $negativeMap; errors = $negativeFindings.Count; audit = $negativeAuditPath; expectedFailure = $true; rules = $requiredRules }
}
$summary | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $OutputDir 'summary.json') -Encoding UTF8
Write-Output "Visual check integration passed; summary=$(Join-Path $OutputDir 'summary.json')"
