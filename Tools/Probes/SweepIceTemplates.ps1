<#
.SYNOPSIS
Quick distribution sweep of LayoutTemplate / IceLayoutStyle picks for grammar_ice.

.DESCRIPTION
Regenerates N seeds (no FastTileIteration so the metadata file is written), parses the
resulting grammar_ice_<seed>_r1.mapgen.json, and tallies how often each layout template
and ice style appears. Cheap; useful for verifying that a Grammar.js layout-template
weight change actually fires across enough seeds to move FeatureDensity needle.
#>

param(
    [int]$Count = 30,
    [uint32]$BaseSeed = 1000,
    # NOTE: not "$Profile" - that's a PowerShell automatic variable.
    [string]$ProfileName = 'grammar_ice'
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$regen = Join-Path $root 'Tools/Pipeline/RegenerateRandomMap.ps1'
$workDir = Join-Path $root 'MapDumps/SweepIceTemplates'
if(-not (Test-Path -LiteralPath $workDir)) { New-Item -ItemType Directory -Path $workDir -Force | Out-Null }

$layoutTally = @{}
$styleTally = @{}
$compoundCount = 0

for($i = 0; $i -lt $Count; $i++) {
    $seed = [uint32]($BaseSeed + $i)
    $stem = "ice_$seed"
    $mapPath = Join-Path $workDir ($stem + '.map')
    $metaPath = [IO.Path]::ChangeExtension($mapPath, '.mapgen.json')

    try {
        & powershell -NoProfile -ExecutionPolicy Bypass -File $regen -Seed $seed -Profile $ProfileName -MapPath $mapPath -MetadataPath $metaPath -FastTileIteration *> $null
    } catch {
        Write-Host "skip seed=$seed (regen failed: $($_.Exception.Message))"
    }

    if(-not (Test-Path -LiteralPath $metaPath)) { continue }
    $size = (Get-Item -LiteralPath $metaPath).Length
    if($size -lt 200) { continue }

    $raw = Get-Content -LiteralPath $metaPath -Raw -Encoding UTF8
    if($raw -match '"layoutTemplate"\s*:\s*"([^"]+)"') {
        $layout = $Matches[1]
        if(-not $layoutTally.ContainsKey($layout)) { $layoutTally[$layout] = 0 }
        $layoutTally[$layout] += 1
    }
    if($raw -match '"iceLayoutStyle"\s*:\s*"([^"]+)"') {
        $style = $Matches[1]
        if(-not $styleTally.ContainsKey($style)) { $styleTally[$style] = 0 }
        $styleTally[$style] += 1
    }
    if($raw -match 'ice_compound region intent reserved') {
        $compoundCount++
    }
}

Write-Host "Seeds=$Count starting at $BaseSeed for $ProfileName"
Write-Host ""
Write-Host "LayoutTemplate distribution:"
$layoutTally.GetEnumerator() | Sort-Object -Property Value -Descending | ForEach-Object { '  {0,-22}  {1}' -f $_.Key, $_.Value }
Write-Host ""
Write-Host "IceLayoutStyle distribution:"
$styleTally.GetEnumerator() | Sort-Object -Property Value -Descending | ForEach-Object { '  {0,-22}  {1}' -f $_.Key, $_.Value }
Write-Host ""
Write-Host ("ice_compound region intent fired: {0} / {1} seeds" -f $compoundCount, $Count)
