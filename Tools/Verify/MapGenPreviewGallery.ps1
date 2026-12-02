param(
    [string]$OutputDir = (Join-Path $PSScriptRoot '../../MapDumps/MapGenGallery'),
    [string]$ExePath = (Join-Path $PSScriptRoot '../../Run/openfodder.exe'),
    [uint32]$Seed = 260908106,
    [uint32]$SecondSeed = 260908103,
    [ValidateSet('Auto', 'Jit', 'Interpreter')][string]$ScriptRuntime = 'Jit',
    [ValidateRange(1, 3600)][int]$TimeoutSeconds = 120,
    [switch]$FullMatrix
)

$ErrorActionPreference = 'Stop'
$projectRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..'))
$OutputDir = [IO.Path]::GetFullPath($OutputDir)
$ExePath = [IO.Path]::GetFullPath($ExePath)
$pipeline = Join-Path $projectRoot 'Tools/Pipeline/RegenerateRandomMap.ps1'
$renderer = Join-Path $projectRoot 'Tools/Pipeline/RenderMapWithTileIds.ps1'
foreach($path in @($ExePath, $pipeline, $renderer)) {
    if(-not (Test-Path -LiteralPath $path)) { throw "Required path not found: $path" }
}
if(Test-Path -LiteralPath $OutputDir) {
    if(Get-ChildItem -LiteralPath $OutputDir -Force | Select-Object -First 1) {
        throw "Output directory is not empty: $OutputDir. Choose a fresh directory."
    }
}
New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null

# Six benchmark profiles plus the separate beach river-crossing profile.
$profiles = @('grammar_ice', 'grammar_jungle', 'grammar_beach', 'grammar_river_crossing', 'grammar_jungle_maze', 'grammar_jungle_river_crossing', 'grammar_jungle_forest_corridor')
$sizes = @('small', 'large', 'xl')
$seeds = @($Seed)
if($FullMatrix) {
    $sizes = @('small', 'normal', 'large', 'xl')
    $seeds = @($Seed, $SecondSeed) | Select-Object -Unique
}

$rows = [Collections.Generic.List[object]]::new()
$successfulMaps = [Collections.Generic.List[string]]::new()
foreach($profile in $profiles) {
    foreach($size in $sizes) {
        foreach($caseSeed in $seeds) {
            $slug = $profile + '_' + $size + '_' + $caseSeed
            $mapPath = Join-Path $OutputDir ($slug + '.map')
            $pngPath = Join-Path $OutputDir ($slug + '.png')
            $logPath = Join-Path $OutputDir ($slug + '.log')
            $metadataPath = [IO.Path]::ChangeExtension($mapPath, '.mapgen.json')
            $started = [DateTime]::UtcNow
            $status = 'failed'
            $errorText = $null
            $attempts = $null
            $generationMs = $null
            try {
                & $pipeline -Seed ([uint32]$caseSeed) -Profile $profile -MapSize $size -MapPath $mapPath -MetadataPath $metadataPath -ExePath $ExePath -ScriptRuntime $ScriptRuntime -ProfileTimings -TimeoutSeconds $TimeoutSeconds *>&1 | Tee-Object -FilePath $logPath | Out-Host
                if(-not (Test-Path -LiteralPath $mapPath)) { throw 'Generated map is missing' }
                if(-not (Test-Path -LiteralPath $metadataPath)) { throw 'Generation metadata is missing' }
                $metadata = Get-Content -LiteralPath $metadataPath -Raw | ConvertFrom-Json
                if(-not $metadata.context.materialized -or $metadata.context.liveValidation.ok -ne $true -or $metadata.context.liveValidation.skipped) { throw 'Generated map did not pass live validation' }
                if($metadata.retry -and $metadata.retry.attempts) {
                    $attempts = @($metadata.retry.attempts).Count
                    if(-not @($metadata.retry.attempts | Where-Object { $null -eq $_.elapsedMs }).Count) {
                        $generationMs = [Math]::Round((@($metadata.retry.attempts) | ForEach-Object { [double]$_.elapsedMs } | Measure-Object -Sum).Sum, 1)
                    }
                }
                & $renderer -MapPath $mapPath -OutputPath $pngPath -NoOverlay -Scale 1 *>&1 | Tee-Object -FilePath $logPath -Append | Out-Host
                if(-not (Test-Path -LiteralPath $pngPath)) { throw 'Rendered PNG is missing' }
                $successfulMaps.Add([IO.Path]::GetFullPath($mapPath))
                $status = 'ok'
            } catch {
                $errorText = [string]$_
                Add-Content -LiteralPath $logPath -Value ([Environment]::NewLine + 'ERROR: ' + $errorText)
            }
            $rows.Add([pscustomobject][ordered]@{
                profile = $profile; size = $size; seed = [uint32]$caseSeed; status = $status
                png = if($status -eq 'ok') { [IO.Path]::GetFileName($pngPath) } else { $null }
                metadata = if(Test-Path -LiteralPath $metadataPath) { [IO.Path]::GetFileName($metadataPath) } else { $null }
                log = [IO.Path]::GetFileName($logPath)
                attempts = $attempts; generationMs = $generationMs; error = $errorText
                elapsedMs = ([DateTime]::UtcNow - $started).TotalMilliseconds
            })
            $rows | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $OutputDir 'gallery.json') -Encoding UTF8
        }
    }
}

$auditScript = Join-Path $PSScriptRoot 'MapGenVisualCheck.ps1'
$auditError = $null
if(-not (Test-Path -LiteralPath $auditScript)) {
    $auditError = "Visual audit script not found: $auditScript"
} elseif($successfulMaps.Count) {
    try {
        & $auditScript -MapPaths @($successfulMaps.ToArray()) -OutputDir (Join-Path $OutputDir 'audit') *>&1 | Tee-Object -FilePath (Join-Path $OutputDir 'audit.log') | Out-Host
    } catch { $auditError = [string]$_ }
}

function Html([object]$value) { return [Net.WebUtility]::HtmlEncode([string]$value) }
$auditByCase = @{}
$auditJson = Join-Path $OutputDir 'audit/audit.json'
if(Test-Path -LiteralPath $auditJson) {
    $audits = @(Get-Content -LiteralPath $auditJson -Raw | ConvertFrom-Json)
    for($i = 0; $i -lt $audits.Count; ++$i) {
        $auditByCase[[IO.Path]::GetFileNameWithoutExtension($audits[$i].map)] = @{ index=$i; count=@($audits[$i].findings).Count }
    }
}
$htmlRows = foreach($row in $rows) {
    $preview = if($row.png) { '<a href="{0}"><img loading="lazy" src="{0}" alt="{1}" /></a>' -f (Html $row.png), (Html ($row.profile + ' ' + $row.size)) } else { '-' }
    $meta = if($row.metadata) { '<a href="{0}">metadata</a>' -f (Html $row.metadata) } else { '-' }
    $audit = $auditByCase[$row.profile + '_' + $row.size + '_' + $row.seed]
    $review = if($audit) { '<a href="audit/audit.html#map-{0}">{1}</a>' -f $audit.index, $audit.count } else { '-' }
    '<tr><td>{0}</td><td>{1}</td><td>{2}</td><td class="{3}">{3}</td><td>{4}</td><td>{5}</td><td>{6}</td><td>{7}</td><td>{9}</td><td><a href="{8}">log</a></td></tr>' -f (Html $row.profile), (Html $row.size), $row.seed, $row.status, $preview, $meta, $row.attempts, $row.generationMs, (Html $row.log), $review
}
$html = @"
<!doctype html>
<meta charset="utf-8">
<title>Open Fodder random map preview gallery</title>
<style>body{font:14px system-ui;background:#20242a;color:#eee}table{border-collapse:collapse}td,th{padding:8px;border:1px solid #555;vertical-align:top}.ok{color:#8f8}.failed{color:#f88}img{display:block;width:256px;height:auto;image-rendering:pixelated}a{color:#9cf}</style>
<h1>Random map preview gallery</h1>
<p>Generated $(Get-Date -Format o). Seed set: $($seeds -join ', '). Cases: $($rows.Count).</p>
<p><a href="audit/audit.html">Visual audit</a>. Status describes generation and live gameplay validation; visual findings still need review.</p>
<table><thead><tr><th>Profile</th><th>Size</th><th>Seed</th><th>Status</th><th>Preview</th><th>Metadata</th><th>Attempts</th><th>Generation ms</th><th>Review findings</th><th>Log</th></tr></thead><tbody>
$($htmlRows -join [Environment]::NewLine)
</tbody></table>
"@
Set-Content -LiteralPath (Join-Path $OutputDir 'index.html') -Value $html -Encoding UTF8
$rows | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $OutputDir 'gallery.json') -Encoding UTF8
$failedRows = @($rows | Where-Object status -ne 'ok')
if($auditError -or $failedRows.Count) {
    $problems = @($auditError) + @($failedRows | ForEach-Object { $_.profile + '/' + $_.size + '/' + $_.seed + ': ' + $_.error })
    throw ('Gallery written with failures: ' + ($problems -join '; '))
}
Write-Output "Gallery written to $(Join-Path $OutputDir 'index.html') ($($rows.Count) cases; $($rows.Count) rendered)"
