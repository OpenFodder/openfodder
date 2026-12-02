<# Replay each visual composition through both real native script runtimes. #>
param([Parameter(Mandatory=$true)][string]$OutputDir)
$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..'))
$OutputDir = [IO.Path]::GetFullPath($OutputDir)
New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null
if(Get-ChildItem -LiteralPath $OutputDir | Select-Object -First 1) { throw 'Choose an empty output directory.' }
$fixturePath = Join-Path $root 'Run/mapgen_visual_fixture.json'
$previous = if(Test-Path -LiteralPath $fixturePath) { [IO.File]::ReadAllBytes($fixturePath) } else { $null }
$summary = @()
try {
    foreach($biome in @('jungle','beach','ice')) {
        $kinds = @('forest_clearings','open_woods','forest_bank','broken_woods','branching_woods','forest_heartland')
        if($biome -ne 'jungle') { $kinds += 'coastal_shelf' }
        if($biome -ne 'beach') { $kinds += 'cliff_country' }
        if($biome -eq 'ice') { $kinds += 'forest_maze' }
        $seed = @{jungle=[uint32]2174924186; beach=[uint32]3614141510; ice=[uint32]1512171373}[$biome]
        foreach($kind in $kinds) {
            $shapes = if($biome -eq 'ice' -and $kind -eq 'cliff_country') { @('flat','rising','falling','ridge','valley') } else { @('') }
            foreach($shape in $shapes) {
                $settings = @{VisualComposition=$kind}
                $case = "$biome-$kind"
                if($shape) { $settings.RegionalIceCliffShape = $shape; $case += "-$shape" }
                $settings | ConvertTo-Json -Compress | Set-Content -LiteralPath $fixturePath -Encoding ASCII
                foreach($runtime in @('Jit','Interpreter')) {
                    $stem = Join-Path $OutputDir "$case-$runtime"
                    & (Join-Path $root 'Tools/Pipeline/RegenerateRandomMap.ps1') -Seed $seed -Profile "grammar_$biome" -MapSize large -ScriptRuntime $runtime -ProfileTimings -Script Tests/MapGenVisualFixture.js -MapPath ($stem+'.map') *> ($stem+'.log')
                    $record = Get-Content -LiteralPath ($stem+'.mapgen.json') -Raw | ConvertFrom-Json
                    if(-not $record.context.materialized -or -not $record.context.liveValidation.ok -or $record.context.visualComposition -ne $kind) {
                        throw "$biome/$kind/$runtime failed its final composition or live validation"
                    }
                    if($biome -ne 'ice' -and $record.context.surfaceDetail.tiles -le 0) { throw 'Surface detail did not survive.' }
                    if($shape) {
                        $fixture = Get-Content (Join-Path $root 'Run/mapgen_visual_fixture_result.json') -Raw | ConvertFrom-Json
                        $cliff = @($fixture.cliffs)[0]
                        if(-not $cliff -or -not $cliff.stairs -or @($cliff.columns).Count -ne $record.context.width) { throw 'Cliff or stairs did not survive.' }
                        $heights = @($cliff.columns | Select-Object -ExpandProperty topRowY -Unique)
                        if($shape -eq 'flat' -and $heights.Count -ne 1 -or $shape -ne 'flat' -and $heights.Count -lt 2) { throw 'Cliff shape was flattened.' }
                    }
                    Write-Output "$case $runtime passed"
                }
                foreach($extension in @('.map','.spt')) {
                    $a = Get-FileHash -LiteralPath (Join-Path $OutputDir "$case-Jit$extension")
                    $b = Get-FileHash -LiteralPath (Join-Path $OutputDir "$case-Interpreter$extension")
                    if($a.Hash -ne $b.Hash) { throw "$biome/$kind differs between runtimes: $extension" }
                }
                $summary += [pscustomobject]@{biome=$biome; composition=$kind; cliffShape=$shape; seed=$seed; backendParity=$true}
                $summary | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $OutputDir 'summary.json') -Encoding UTF8
            }
        }
    }
} finally {
    if($null -ne $previous) { [IO.File]::WriteAllBytes($fixturePath,$previous) }
    else { Remove-Item -LiteralPath $fixturePath -ErrorAction SilentlyContinue }
}
