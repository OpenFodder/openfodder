param(
    [uint32[]]$Seeds = @(3156408432, 3156408433, 101, 202, 4242, 777, 12345, 99999),
    [string[]]$Profiles = @('grammar_ice', 'grammar_jungle')
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$regen = Join-Path $root 'Tools\Pipeline\RegenerateRandomMap.ps1'
$work = Join-Path $root 'MapDumps\SpriteVerify'
if (-not (Test-Path $work)) { New-Item -ItemType Directory -Path $work -Force | Out-Null }

$totalBad = 0
$generated = 0
foreach ($p in $Profiles) {
    foreach ($s in $Seeds) {
        $map = Join-Path $work ("{0}_{1}.map" -f $p, $s)
        & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $regen -Seed $s -Profile $p -MapPath $map *> $null
        if (-not (Test-Path $map)) {
            Write-Host ("{0,-16} {1,-12} NO-MAP (gen failed/timeout)" -f $p, $s)
            continue
        }
        $generated++
        $sub = if ($p -eq 'grammar_jungle') { 'sub0' } else { 'sub0' }
        $prefix = if ($p -eq 'grammar_jungle') { 'jun' } else { 'ice' }
        $out = python (Join-Path $PSScriptRoot 'VerifySpritesGeneric.py') $map $prefix $sub 2>&1 | Out-String
        $line = ($out -split "`n" | Select-String 'violations:').ToString().Trim()
        $n = if ($line -match 'violations:\s*(\d+)') { [int]$Matches[1] } else { -1 }
        $totalBad += [Math]::Max(0, $n)
        $mark = if ($n -eq 0) { 'OK' } else { "BAD=$n" }
        Write-Host ("{0,-16} {1,-12} {2}" -f $p, $s, $mark)
        if ($n -gt 0) { Write-Host $out }
    }
}
Write-Host ""
Write-Host ("=== generated=$generated  total ground-actor-on-impassable violations=$totalBad ===")
