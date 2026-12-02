param(
    [uint32]$SeedStart = 101,
    [int]$SeedCount = 24,
    [string]$ProfileName = 'grammar_ice',
    [string]$OutDir = 'MapDumps/TurretAudit',
    [switch]$Fast
)
$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$regen = Join-Path $root 'Tools\Pipeline\RegenerateRandomMap.ps1'
$work = Join-Path $root $OutDir
if (-not (Test-Path $work)) { New-Item -ItemType Directory -Path $work -Force | Out-Null }

$gen = 0
for ($i = 0; $i -lt $SeedCount; $i++) {
    $seed = $SeedStart + $i
    $map = Join-Path $work ("{0}_{1}.map" -f $ProfileName, $seed)
    if (Test-Path $map) { Remove-Item $map -Force }
    $regenArgs = @('-NoProfile','-ExecutionPolicy','Bypass','-File',$regen,'-Seed',[string]$seed,'-Profile',$ProfileName,'-MapPath',$map)
    if ($Fast) { $regenArgs += '-FastTileIteration' }
    try { & powershell.exe @regenArgs *>$null } catch {}
    if (Test-Path $map) { $gen++; Write-Host ("gen $ProfileName seed=$seed") }
    else { Write-Host ("FAIL $ProfileName seed=$seed") }
}
Write-Host ("generated=$gen / $SeedCount into $work")
