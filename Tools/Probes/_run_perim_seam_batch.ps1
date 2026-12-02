param(
    [uint32[]]$Seeds = @(832202380, 3156408432, 101, 202, 4242, 12345, 50, 1, 999, 12000)
)
$ErrorActionPreference = 'Stop'
$root = 'd:/Projects/openfodder'
foreach($s in $Seeds) {
    $mp = Join-Path $root ("Run/audit_seed_{0}.map" -f $s)
    Write-Host ("=== Generating seed {0} -> {1} ===" -f $s, $mp)
    & powershell -ExecutionPolicy Bypass -File (Join-Path $root 'Tools/Pipeline/RegenerateRandomMap.ps1') `
        -Seed $s -MapSize medium -Profile grammar_ice -MapPath $mp | Out-Null
    if($LASTEXITCODE -ne 0) { Write-Host ("FAILED seed {0}" -f $s) }
}
