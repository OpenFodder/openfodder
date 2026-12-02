<#
.SYNOPSIS
Generate and audit every ice terrace corner at Small/Medium/Large/XL.

.DESCRIPTION
Every map goes through openfodder.exe via RegenerateRandomMap.ps1, is retained,
rendered without an overlay, and checked by ValidateIceTerraceMap.py.  A single
contact sheet and JSON manifest are written beside the maps.
#>

param(
    [uint32]$SeedBase = 827000,
    [string]$OutputDir,
    [int]$MaximumAttemptsPerCell = 32
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
if(-not $OutputDir) {
    $stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
    $OutputDir = Join-Path $projectRoot "MapDumps/IceTerraceMatrix_$stamp"
}
$OutputDir = [IO.Path]::GetFullPath($OutputDir)
New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null

$generate = Join-Path $projectRoot 'Tools/Pipeline/RegenerateRandomMap.ps1'
$render = Join-Path $projectRoot 'Tools/Pipeline/RenderMapWithTileIds.ps1'
$validate = Join-Path $projectRoot 'Tools/Verify/ValidateIceTerraceMap.py'
$candidateMap = Join-Path $OutputDir '_candidate.map'
$candidateMetadata = Join-Path $OutputDir '_candidate.mapgen.json'
$candidateAudit = Join-Path $OutputDir '_candidate.audit.json'
$sizes = @('small', 'medium', 'large', 'xl')
$orientations = @('nw', 'ne', 'sw', 'se')
$entries = @()
$failures = @()
$ordinal = 0

foreach($sizeIndex in 0..($sizes.Count - 1)) {
    $size = $sizes[$sizeIndex]
    foreach($orientationIndex in 0..($orientations.Count - 1)) {
        $orientation = $orientations[$orientationIndex]
        ++$ordinal
        $existing = Get-ChildItem -LiteralPath $OutputDir -Filter `
            ("{0:D2}_{1}_{2}_*.map" -f $ordinal, $size, $orientation) |
            Sort-Object Name | Select-Object -First 1
        if($existing) {
            $stem = [IO.Path]::GetFileNameWithoutExtension($existing.Name)
            $metadataPath = Join-Path $OutputDir ($stem + '.mapgen.json')
            $pngPath = Join-Path $OutputDir ($stem + '.png')
            $auditPath = Join-Path $OutputDir ($stem + '.audit.json')
            $metadata = Get-Content -LiteralPath $metadataPath -Raw | ConvertFrom-Json
            $selectedSeed = [uint32]$metadata.random.selectedSeed
            if(-not (Test-Path -LiteralPath $pngPath)) {
                & $render -MapPath $existing.FullName -OutputPath $pngPath -Scale 1 -NoOverlay | Out-Host
            }
            & python $validate $existing.FullName --orientation $orientation --json-output $auditPath
            $auditExit = $LASTEXITCODE
            $audit = Get-Content -LiteralPath $auditPath -Raw | ConvertFrom-Json
            $entry = [ordered]@{
                ordinal = $ordinal
                size = $size
                orientation = $orientation
                requestedSeed = [uint32]$metadata.random.seed
                selectedSeed = $selectedSeed
                map = $existing.Name
                png = [IO.Path]::GetFileName($pngPath)
                audit = [IO.Path]::GetFileName($auditPath)
                ok = ($auditExit -eq 0)
                errors = @($audit.errors)
            }
            if($auditExit -eq 0) {
                $entries += [pscustomobject]$entry
                Write-Host ("[{0:D2}/16] resumed {1}/{2} selected={3}" -f `
                    $ordinal, $size, $orientation.ToUpperInvariant(), $selectedSeed)
                continue
            }

            $rejectedDir = Join-Path $OutputDir 'Rejected_PreFix'
            New-Item -ItemType Directory -Path $rejectedDir -Force | Out-Null
            Write-Warning ("stale retained map failed its current audit; quarantining {0}" -f $stem)
            Get-ChildItem -LiteralPath $OutputDir -Filter ($stem + '.*') |
                ForEach-Object {
                    Move-Item -LiteralPath $_.FullName `
                        -Destination (Join-Path $rejectedDir $_.Name) -Force
                }
        }
        $accepted = $false
        for($attempt = 0; $attempt -lt $MaximumAttemptsPerCell; ++$attempt) {
            $seed64 = [uint64]$SeedBase + [uint64]($sizeIndex * 4096) +
                [uint64]$orientationIndex + [uint64]($attempt * 4)
            $seed = [uint32]($seed64 % 4294967296)
            Write-Host ("[{0:D2}/16] {1}/{2} requested={3} attempt={4}" -f `
                $ordinal, $size, $orientation.ToUpperInvariant(), $seed, ($attempt + 1))

            try {
                & $generate -Seed $seed -MapSize $size `
                    -Profile 'grammar_ice_cliff_terrace' `
                    -MapPath $candidateMap -MetadataPath $candidateMetadata | Out-Host
            } catch {
                Write-Warning ("candidate rejected by MapGen: {0}" -f $_.Exception.Message)
                continue
            }
            $metadata = Get-Content -LiteralPath $candidateMetadata -Raw | ConvertFrom-Json
            $selectedSeed = [uint32]$metadata.random.selectedSeed
            & python $validate $candidateMap --orientation auto `
                --json-output $candidateAudit *> $null
            $candidateAuditResult = Get-Content -LiteralPath $candidateAudit `
                -Raw | ConvertFrom-Json
            if($candidateAuditResult.orientation -ne $orientation) {
                continue
            }

            $stem = "{0:D2}_{1}_{2}_{3}" -f $ordinal, $size, $orientation, $selectedSeed
            $mapPath = Join-Path $OutputDir ($stem + '.map')
            $metadataPath = Join-Path $OutputDir ($stem + '.mapgen.json')
            $pngPath = Join-Path $OutputDir ($stem + '.png')
            $auditPath = Join-Path $OutputDir ($stem + '.audit.json')
            Copy-Item -LiteralPath $candidateMap -Destination $mapPath -Force
            Copy-Item -LiteralPath $candidateMetadata -Destination $metadataPath -Force

            $candidateSpt = [IO.Path]::ChangeExtension($candidateMap, '.spt')
            if(Test-Path -LiteralPath $candidateSpt) {
                Copy-Item -LiteralPath $candidateSpt `
                    -Destination ([IO.Path]::ChangeExtension($mapPath, '.spt')) -Force
            }

            & $render -MapPath $mapPath -OutputPath $pngPath -Scale 1 -NoOverlay | Out-Host
            & python $validate $mapPath --orientation $orientation --json-output $auditPath
            $auditExit = $LASTEXITCODE
            $audit = Get-Content -LiteralPath $auditPath -Raw | ConvertFrom-Json
            $entry = [ordered]@{
                ordinal = $ordinal
                size = $size
                orientation = $orientation
                requestedSeed = $seed
                selectedSeed = $selectedSeed
                map = [IO.Path]::GetFileName($mapPath)
                png = [IO.Path]::GetFileName($pngPath)
                audit = [IO.Path]::GetFileName($auditPath)
                ok = ($auditExit -eq 0)
                errors = @($audit.errors)
            }
            $entries += [pscustomobject]$entry
            if($auditExit -ne 0) { $failures += [pscustomobject]$entry }
            $accepted = $true
            break
        }
        if(-not $accepted) {
            throw "Could not select $orientation for $size after $MaximumAttemptsPerCell attempts"
        }
    }
}

$manifest = [ordered]@{
    generatedAt = (Get-Date).ToString('o')
    profile = 'grammar_ice_cliff_terrace'
    seedBase = $SeedBase
    outputDir = $OutputDir
    passed = $entries.Count - $failures.Count
    failed = $failures.Count
    entries = $entries
}
$manifestPath = Join-Path $OutputDir 'manifest.json'
$manifest | ConvertTo-Json -Depth 20 | Set-Content -LiteralPath $manifestPath -Encoding UTF8

Add-Type -AssemblyName System.Drawing
$cellWidth = 400
$cellHeight = 320
$labelHeight = 28
$sheet = New-Object Drawing.Bitmap ($cellWidth * 4), ($cellHeight * 4)
$graphics = [Drawing.Graphics]::FromImage($sheet)
$graphics.Clear([Drawing.Color]::FromArgb(28, 30, 34))
$graphics.InterpolationMode = [Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
$font = New-Object Drawing.Font 'Segoe UI', 11, ([Drawing.FontStyle]::Bold)
$textBrush = New-Object Drawing.SolidBrush ([Drawing.Color]::White)
$borderPen = New-Object Drawing.Pen ([Drawing.Color]::FromArgb(85, 90, 98)), 1

try {
    foreach($entry in $entries) {
        $column = [Array]::IndexOf($orientations, $entry.orientation)
        $row = [Array]::IndexOf($sizes, $entry.size)
        $x = $column * $cellWidth
        $y = $row * $cellHeight
        $image = [Drawing.Image]::FromFile((Join-Path $OutputDir $entry.png))
        try {
            $availableHeight = $cellHeight - $labelHeight - 8
            $scale = [Math]::Min(($cellWidth - 8) / $image.Width, $availableHeight / $image.Height)
            $drawWidth = [int]($image.Width * $scale)
            $drawHeight = [int]($image.Height * $scale)
            $drawX = $x + [int](($cellWidth - $drawWidth) / 2)
            $drawY = $y + $labelHeight + [int](($availableHeight - $drawHeight) / 2)
            $graphics.DrawImage($image, $drawX, $drawY, $drawWidth, $drawHeight)
        } finally {
            $image.Dispose()
        }
        $label = "{0} / {1} / {2}" -f $entry.size.ToUpperInvariant(), `
            $entry.orientation.ToUpperInvariant(), $entry.selectedSeed
        $graphics.DrawString($label, $font, $textBrush, $x + 8, $y + 5)
        $graphics.DrawRectangle($borderPen, $x, $y, $cellWidth - 1, $cellHeight - 1)
    }
    $contactSheetPath = Join-Path $OutputDir 'contact_sheet.png'
    $sheet.Save($contactSheetPath, [Drawing.Imaging.ImageFormat]::Png)
} finally {
    $borderPen.Dispose()
    $textBrush.Dispose()
    $font.Dispose()
    $graphics.Dispose()
    $sheet.Dispose()
}

Remove-Item -LiteralPath $candidateMap, $candidateMetadata, $candidateAudit `
    -Force -ErrorAction SilentlyContinue
Write-Host "matrix=$OutputDir passed=$($entries.Count - $failures.Count)/$($entries.Count)"
if($failures.Count) {
    foreach($failure in $failures) {
        Write-Error ("FAILED {0}/{1}: {2}" -f $failure.size, $failure.orientation,
            ($failure.errors -join '; '))
    }
    exit 1
}
