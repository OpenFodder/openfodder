param([int]$SeedCount = 5)
$ErrorActionPreference = 'Stop'
$projectRoot = 'D:\Projects\openfodder'
$runDir = Join-Path $projectRoot 'Run'
$exe = Join-Path $runDir 'openfodder.exe'
$flagPath = Join-Path $runDir 'mapgen_profile_timings.flag'
$outDir = Join-Path $projectRoot 'Tools/Analysis/baseline/runs'
if(-not (Test-Path $outDir)) { New-Item -ItemType Directory -Path $outDir -Force | Out-Null }

$cases = @(
    @{ profile='grammar_ice';    terrain='ice';    sub=$null; seeds=@(1968570037, 11111, 22222, 33333, 44444) },
    @{ profile='grammar_jungle'; terrain='jungle'; sub=$null; seeds=@(1968570037, 11111, 22222, 33333, 44444) },
    @{ profile='grammar_beach';  terrain='beach';  sub=1;     seeds=@(1968570037, 11111, 22222, 33333, 44444) }
)

$results = @()
Push-Location $runDir
try {
    foreach($case in $cases) {
        foreach($seed in $case.seeds) {
            # Re-set the flag every iteration in case anything removed it
            Set-Content -LiteralPath $flagPath -Value '1' -Encoding ASCII

            $stem = ("prof_{0}_{1}" -f $case.terrain, $seed)
            $genMap = Join-Path $runDir ($stem + '.map')
            $genSpt = Join-Path $runDir ($stem + '.spt')
            $ctxJson = Join-Path $runDir ("mapgen_context_{0}.json" -f $seed)
            foreach($p in @($genMap, $genSpt, $ctxJson)) {
                if(Test-Path $p) { Remove-Item -LiteralPath $p -Force }
            }

            $args = @(
                '--random-save', $stem,
                '--random-seed', [string]$seed,
                '--random-tileset', $case.terrain,
                '--random-profile', $case.profile,
                '--amiga','--engine','cf1',
                '--skipintro','--skipbriefing','--skipservice','--skiphill',
                '--disable-intro-video','--nosound','--headless'
            )
            if($case.sub) { $args += @('--random-subtileset',[string]$case.sub) }

            $sw = [Diagnostics.Stopwatch]::StartNew()
            & $exe @args | Out-Null
            $sw.Stop()
            $exit = $LASTEXITCODE
            $wallMs = [int]$sw.Elapsed.TotalMilliseconds

            # Copy the per-seed context dump to a per-terrain destination immediately
            $destCtx = Join-Path $outDir ("{0}_{1}.json" -f $case.terrain, $seed)
            if(Test-Path $ctxJson) { Copy-Item -LiteralPath $ctxJson -Destination $destCtx -Force }

            $results += [pscustomobject][ordered]@{
                profile = $case.profile; terrain = $case.terrain; seed = $seed
                wallMs = $wallMs; exit = $exit
                contextJson = (Test-Path $destCtx) ? $destCtx : $null
            }
            Write-Host ("{0,-16} seed={1,-12} wall={2,5}ms exit={3} ctx={4}" -f $case.terrain, $seed, $wallMs, $exit, ((Test-Path $destCtx) ? 'yes':'NO'))
        }
    }
} finally {
    Pop-Location
    if(Test-Path $flagPath) { Remove-Item -LiteralPath $flagPath -Force }
}

$results | ConvertTo-Json -Depth 5 | Set-Content (Join-Path $outDir 'index.json') -Encoding UTF8
Write-Host "Done. $($results.Count) runs."
