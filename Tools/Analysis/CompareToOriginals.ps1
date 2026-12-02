<#
.SYNOPSIS
T4.23 — Side-by-side debug renderer. Generates 6 random maps and pairs them
with 6 randomly-chosen originals from MapDumps/Amiga so a viewer can eyeball
generator output against retail. Outputs to MapDumps/Compare/<timestamp>/.

.DESCRIPTION
Per side:
  - Originals: random sample of MapDumps/Amiga/mapm*.tiles.png (mapm1 excluded
    because it's the debug index, not a playable map).
  - Generated: 6 fixed seeds (overridable via -Seeds) regenerated through the
    JS pipeline using Tools/RegenerateRandomMap.ps1 + rendered via
    Tools/RenderMapWithTileIds.ps1.

If ImageMagick (`magick`) is on PATH the script also stitches a 2-row x 6-col
contact sheet at MapDumps/Compare/<timestamp>/grid.png. Otherwise the
individual PNGs are left in place and the call-out lists them.

Defaults pick a different seed batch on each invocation by hashing the current
clock — pass -Seeds explicitly to lock in a reproducible compare.

.PARAMETER Profile
Generator profile name passed through to RegenerateRandomMap.ps1.
Default: grammar_jungle.

.PARAMETER Seeds
Six uint32 seeds. If omitted, six pseudo-random ones are picked.

.PARAMETER Width
Width passed to the generator (must match what RegenerateRandomMap.ps1 expects
for the chosen profile/template). Default 64.

.PARAMETER Height
Height passed to the generator. Default 48.

.PARAMETER OriginalsDir
Where to look for original tile PNGs. Default MapDumps/Amiga.
#>

param(
    [string]$Profile = 'grammar_jungle',
    [uint32[]]$Seeds,
    [int]$Width = 64,
    [int]$Height = 48,
    [string]$OriginalsDir
)

$ErrorActionPreference = 'Stop'

$projectRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
if(-not $OriginalsDir) {
    $OriginalsDir = Join-Path $projectRoot 'MapDumps/Amiga'
}

$timestamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$outDir = Join-Path $projectRoot ("MapDumps/Compare/" + $timestamp)
New-Item -ItemType Directory -Path $outDir -Force | Out-Null

# 1. Pick 6 originals.
$originals = Get-ChildItem -LiteralPath $OriginalsDir -Filter '*.tiles.png' -File |
    Where-Object { $_.Name -notmatch '^mapm1\.tiles\.png$' }
if($originals.Count -lt 6) {
    throw "Need at least 6 originals in $OriginalsDir (found $($originals.Count))"
}
$pickedOriginals = $originals | Get-Random -Count 6
$pickedOriginals | ForEach-Object {
    Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $outDir ("orig_" + $_.Name))
}
Write-Output ("originals=" + ($pickedOriginals.Name -join ','))

# 2. Pick 6 seeds if not provided.
if(-not $Seeds -or $Seeds.Count -eq 0) {
    $base = [uint32]([Math]::Abs([int]((Get-Date).Ticks % 0x7FFFFFFF)))
    $Seeds = 0..5 | ForEach-Object { [uint32]((([uint64]$base + [uint64]$_ * 982451653UL) -band 0xFFFFFFFFUL)) }
}
elseif($Seeds.Count -lt 6) {
    throw "Need 6 seeds; got $($Seeds.Count)"
}

# 3. Generate + render each seed.
$mapPath  = Join-Path $projectRoot 'Run/random.map'
$regenPS1 = Join-Path $projectRoot 'Tools/Pipeline/RegenerateRandomMap.ps1'
$renderPS1 = Join-Path $projectRoot 'Tools/Pipeline/RenderMapWithTileIds.ps1'

if(-not (Test-Path -LiteralPath $regenPS1))  { throw "Missing $regenPS1" }
if(-not (Test-Path -LiteralPath $renderPS1)) { throw "Missing $renderPS1" }

for($i = 0; $i -lt 6; ++$i) {
    $seed = $Seeds[$i]
    Write-Output ("regenerating seed=$seed profile=$Profile " + ($Width) + "x" + $Height)
    & $regenPS1 -Seed $seed -Width $Width -Height $Height -Profile $Profile -MapPath $mapPath | Out-Null

    $genOut = Join-Path $outDir ("gen_seed_${seed}.tiles.png")
    & $renderPS1 -MapPath $mapPath -OutputPath $genOut -Scale 2 -NoOverlay | Out-Null

    if(-not (Test-Path -LiteralPath $genOut)) {
        Write-Warning "Render did not produce $genOut"
    }
}

# 4. Optional ImageMagick montage.
$magick = Get-Command 'magick' -ErrorAction SilentlyContinue
if($magick) {
    $origPaths = (Get-ChildItem -LiteralPath $outDir -Filter 'orig_*.tiles.png' -File | Sort-Object Name).FullName
    $genPaths  = (Get-ChildItem -LiteralPath $outDir -Filter 'gen_*.tiles.png'  -File | Sort-Object Name).FullName
    $gridPath = Join-Path $outDir 'grid.png'
    & magick montage @origPaths @genPaths -tile 6x2 -geometry +6+6 -background black $gridPath
    Write-Output ("grid=$gridPath")
}
else {
    Write-Output "ImageMagick not on PATH; individual PNGs left in $outDir."
}

Write-Output ("outDir=$outDir originalCount=6 generatedCount=6 profile=$Profile")
