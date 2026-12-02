<# Audit saved maps and render bounded close-ups for definite visual failures. #>
param(
    [Parameter(Mandatory=$true)][string[]]$MapPaths,
    [Parameter(Mandatory=$true)][string]$OutputDir,
    [ValidateRange(0,200)][int]$ReviewGroups = 0
)
$ErrorActionPreference = 'Stop'
$audit = Join-Path $PSScriptRoot '../Analysis/MapVisualAudit.py'
$renderer = Join-Path $PSScriptRoot '../Pipeline/RenderMapWithTileIds.ps1'
$cropper = Join-Path $PSScriptRoot '../Render/CropMapCells.ps1'
$OutputDir = [IO.Path]::GetFullPath($OutputDir)
if((Test-Path -LiteralPath $OutputDir) -and
    (Get-ChildItem -LiteralPath $OutputDir -Force | Select-Object -First 1)) {
    throw 'Visual output directory must be empty. Choose a new OutputDir to avoid stale close-ups.'
}
& python $audit @MapPaths --strict --output-dir $OutputDir
$auditExit = $LASTEXITCODE
if($auditExit -notin @(0, 1)) { throw "Visual audit could not complete (exit $auditExit)" }
$reports = @(Get-Content -LiteralPath (Join-Path $OutputDir 'audit.json') -Raw | ConvertFrom-Json)
$reviewByMap = @{}
if($ReviewGroups -gt 0) {
    $groupsPath = Join-Path $OutputDir 'audit-groups.json'
    if(-not (Test-Path -LiteralPath $groupsPath)) { throw 'Grouped visual audit missing' }
    $groupReport = Get-Content -LiteralPath $groupsPath -Raw | ConvertFrom-Json
    $groups = @($groupReport.groups | Where-Object {
        $_.severity -eq 'review' -and $_.classification -eq 'unexpected'
    } | Select-Object -First $ReviewGroups)
    foreach($group in $groups) {
        $sample = @($group.samples) | Select-Object -First 1
        if(-not $sample -or [string]::IsNullOrWhiteSpace([string]$sample.mapPath)) { continue }
        $mapKey = [IO.Path]::GetFullPath([string]$sample.mapPath)
        if(-not $reviewByMap.ContainsKey($mapKey)) { $reviewByMap[$mapKey] = @() }
        $reviewByMap[$mapKey] += ,$sample
    }
}
$cropped = $false
foreach($report in $reports) {
    $errors = @($report.findings | Where-Object severity -eq 'error')
    $reportMap = [IO.Path]::GetFullPath([string]$report.map)
    $reviewSamples = if($reviewByMap.ContainsKey($reportMap)) { @($reviewByMap[$reportMap]) } else { @() }
    if(-not $errors.Count -and -not $reviewSamples.Count) { continue }
    $png = [IO.Path]::ChangeExtension($report.map, '.png')
    # Render the saved map again so a stale preview cannot disguise a failure.
    & $renderer -MapPath $report.map -OutputPath $png -Scale 1 -NoOverlay `
        *> (Join-Path $OutputDir ([IO.Path]::GetFileNameWithoutExtension($report.map) + '.render.log'))
    # Show each defect kind before spending the remaining budget on neighbours.
    $representatives = @($errors | Group-Object rule | ForEach-Object { $_.Group[0] })
    $errorCells = @(($representatives + $errors) | ForEach-Object { "$($_.x),$($_.y)" } | Select-Object -Unique -First 12)
    $reviewCells = @($reviewSamples | ForEach-Object { "$($_.x),$($_.y)" })
    $cells = @(($errorCells + $reviewCells) | Select-Object -Unique)
    & $cropper -Source $png -OutputDir (Join-Path $OutputDir 'crops') `
        -Prefix ([IO.Path]::GetFileNameWithoutExtension($report.map)) -Cells $cells -CellPx 16 -Pad 5
    $cropped = $true
}
if($cropped) {
    # Rebuild HTML links now that previews and close-ups exist.
    & python $audit @MapPaths --strict --output-dir $OutputDir
    if($LASTEXITCODE -notin @(0, 1)) { throw 'Visual report refresh failed' }
}
if($auditExit -eq 1) { throw "Saved-map visual checks failed; see $OutputDir/audit.html" }
