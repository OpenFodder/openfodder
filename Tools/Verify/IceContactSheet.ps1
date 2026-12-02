# Tools/Verify/IceContactSheet.ps1
# Phase 2 visual review per v3.4 §11 line 1054 ("visual review uses
# concept-specific contact sheets").
#
# Generates N ice maps (default 24) and renders each to a PNG via the
# engine's --map-generate-png flag. Groups the PNGs by Concept and writes
# them into a contact-sheet directory the user can open in Explorer or
# Lightroom for side-by-side comparison.
#
# Output:
#   MapDumps/IceContactSheet_<timestamp>/
#     ice_open_arena/seed_NNNN.png
#     ice_bisecting_cliff_strict/seed_NNNN.png
#     ice_bisecting_cliff_terrace/seed_NNNN.png
#     ice_forest_corridor/seed_NNNN.png
#     ice_compound_siege/seed_NNNN.png
#     summary.txt    -- per-Concept hit counts + retry/fingerprint info

[CmdletBinding()]
param(
    [int]$SeedCount = 24,
    [int]$SeedBase  = 5000,
    [string]$ExePath = 'Run/openfodder.exe',
    [string]$RunDir  = 'Run',
    [int]$WatchdogSeconds = 60,
    [string]$OutputRoot = 'MapDumps',
    [int]$PngScale = 2
)

$ErrorActionPreference = 'Stop'
$repoRoot = (Resolve-Path "$PSScriptRoot/../..").Path
$exeAbs   = Join-Path $repoRoot $ExePath
$runAbs   = Join-Path $repoRoot $RunDir

$timestamp = (Get-Date).ToString('yyyyMMdd_HHmmss')
$sheetDir  = Join-Path $repoRoot "$OutputRoot/IceContactSheet_$timestamp"
New-Item -ItemType Directory -Force -Path $sheetDir | Out-Null

Write-Host "=== Ice contact sheet: $SeedCount seeds (base=$SeedBase, scale=${PngScale}x) ===" -ForegroundColor Cyan
Write-Host "Output: $sheetDir"

$fastFlag = Join-Path $runAbs 'mapgen_fast_tile_iteration.flag'
Set-Content -Path $fastFlag -Value '1' -Encoding ASCII

$results = @()

try {
    for ($i = 0; $i -lt $SeedCount; $i++) {
        $seed = $SeedBase + $i
        $stem = "ice_sheet_$seed"
        $mapPath = Join-Path $runAbs "$stem.map"
        $sptPath = Join-Path $runAbs "$stem.spt"
        $contextPath = Join-Path $runAbs "mapgen_context_$seed.json"
        @($mapPath, $sptPath, $contextPath) | ForEach-Object {
            if (Test-Path $_) { Remove-Item $_ -Force }
        }

        # Step 1: generate the map
        $proc = Start-Process -FilePath $exeAbs -PassThru `
            -WorkingDirectory $runAbs `
            -ArgumentList @('--random-save', $stem,
                            '--random-seed', "$seed",
                            '--random-tileset', 'ice',
                            '--random-profile', 'grammar_ice',
                            '--amiga', '--engine', 'cf1',
                            '--headless', '--nosound') `
            -WindowStyle Hidden

        $deadline = (Get-Date).AddSeconds($WatchdogSeconds)
        while ((Get-Date) -lt $deadline -and -not $proc.HasExited) {
            Start-Sleep -Milliseconds 250
        }
        if (-not $proc.HasExited) {
            try { Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue } catch {}
        }

        if (-not (Test-Path $mapPath)) {
            Write-Host ("[{0,3}] seed={1} NO MAP" -f $i, $seed) -ForegroundColor Yellow
            continue
        }

        # Step 2: read concept from sidecar
        $conceptId = $null
        if (Test-Path $contextPath) {
            try {
                $meta = Get-Content $contextPath -Raw | ConvertFrom-Json
                if ($meta.concept) { $conceptId = $meta.concept }
            } catch {}
        }
        $conceptName = if ($conceptId) { $conceptId } else { 'unknown' }

        # Step 3: render the .map to PNG
        $conceptDir = Join-Path $sheetDir $conceptName
        if (-not (Test-Path $conceptDir)) {
            New-Item -ItemType Directory -Force -Path $conceptDir | Out-Null
        }
        $pngPath = Join-Path $conceptDir ("seed_{0}.png" -f $seed)

        # --map-generate-png is given a path relative to the working dir
        # (Run/), --map-png-output is absolute so PNGs land in the contact-
        # sheet directory regardless of working directory.
        $mapRelative = "$stem.map"

        $renderProc = Start-Process -FilePath $exeAbs -PassThru `
            -WorkingDirectory $runAbs `
            -ArgumentList @('--map-generate-png', $mapRelative,
                            '--map-png-output', $pngPath,
                            '--map-png-scale', "$PngScale") `
            -WindowStyle Hidden

        $renderDeadline = (Get-Date).AddSeconds(15)
        while ((Get-Date) -lt $renderDeadline -and -not $renderProc.HasExited) {
            Start-Sleep -Milliseconds 250
        }
        if (-not $renderProc.HasExited) {
            try { Stop-Process -Id $renderProc.Id -Force -ErrorAction SilentlyContinue } catch {}
        }

        $pngBuilt = Test-Path $pngPath
        $results += [pscustomobject]@{
            Seed      = $seed
            Concept   = $conceptName
            MapBuilt  = $true
            PngBuilt  = $pngBuilt
            PngPath   = if ($pngBuilt) { $pngPath } else { $null }
        }

        Write-Host ("[{0,3}] seed={1} {2,-32} png={3}" -f $i, $seed, $conceptName, $pngBuilt) -ForegroundColor DarkGray

        @($mapPath, $sptPath, $contextPath) | ForEach-Object {
            if (Test-Path $_) { Remove-Item $_ -Force -ErrorAction SilentlyContinue }
        }
    }
} finally {
    if (Test-Path $fastFlag) { Remove-Item $fastFlag -Force }
}

# Summary
$summaryPath = Join-Path $sheetDir 'summary.txt'
$summary = @()
$summary += "Ice contact sheet - generated $timestamp"
$summary += ""
$summary += "$($results.Count) seeds, base seed $SeedBase"
$summary += ""
$summary += "Concept distribution:"
$results | Group-Object Concept | Sort-Object Count -Descending | ForEach-Object {
    $summary += ("  {0,-32} : {1}" -f $_.Name, $_.Count)
}
$summary += ""
$summary += "Per-seed manifest:"
$results | ForEach-Object {
    $summary += ("  seed={0,-5} concept={1,-32} png={2}" -f $_.Seed, $_.Concept, $_.PngBuilt)
}
$summary | Set-Content -Path $summaryPath -Encoding utf8

Write-Host ""
Write-Host "Summary written: $summaryPath" -ForegroundColor Green
Write-Host "Open the contact-sheet directory in Explorer to compare visually:" -ForegroundColor Green
Write-Host "  $sheetDir" -ForegroundColor Green
