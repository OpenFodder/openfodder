<# Reproducible seed matrix through the real executable, including failed runs.
   Failures are measurements; use -RequireSuccess to make them fail the command. #>
param(
    [string]$OutputDir = (Join-Path $PSScriptRoot '../../MapDumps/MapGenBenchmark'),
    [string]$CompareDir = '',
    [string]$BaselineScript = '',
    [string]$ExePath = (Join-Path $PSScriptRoot '../../Run/openfodder.exe'),
    [string[]]$Profiles = @('grammar_ice', 'grammar_jungle', 'grammar_beach', 'grammar_jungle_maze', 'grammar_jungle_river_crossing', 'grammar_jungle_forest_corridor'),
    [ValidateSet('small','normal','large','xl')][string[]]$Sizes = @('small','normal','large','xl'),
    [uint32[]]$Seeds = @(260908103, 260908106),
    [ValidateSet('Auto','Jit','Interpreter')][string]$ScriptRuntime = 'Jit',
    [ValidateRange(1,3600)][int]$TimeoutSeconds = 120,
    [ValidateRange(1,100)][int]$Repetitions = 1,
    [switch]$ExtendedSeeds,
    [ValidateRange(0,3600000)][int]$MaxP95Ms = 0,
    [ValidateRange(0,1000)][double]$MaxSlowdownPercent = 25,
    [switch]$FailOnRegression,
    [switch]$RequireSuccess,
    [string]$SummaryPath = ''
)
$ErrorActionPreference = 'Stop'
if($ExtendedSeeds) { $Seeds = @($Seeds + @(1, 42, 3156408432, 4294967295) | Select-Object -Unique) }
if($FailOnRegression -and -not ($CompareDir -or $BaselineScript -or $MaxP95Ms)) {
    throw 'FailOnRegression requires CompareDir, BaselineScript or MaxP95Ms'
}
$OutputDir = [IO.Path]::GetFullPath($OutputDir)
New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null
# A fresh directory prevents a failed run from being mistaken for older output.
if(Get-ChildItem -LiteralPath $OutputDir | Select-Object -First 1) {
    throw 'Benchmark output directory must be empty. Choose a new OutputDir.'
}
$pipeline = Join-Path $PSScriptRoot '../Pipeline/RegenerateRandomMap.ps1'
$results = [Collections.Generic.List[object]]::new()
$baselineResults = [Collections.Generic.List[object]]::new()
$currentDir = $OutputDir
if($BaselineScript) {
    if($CompareDir) { throw 'Use BaselineScript or CompareDir, not both' }
    $currentDir = Join-Path $OutputDir 'current'
    $CompareDir = Join-Path $OutputDir 'baseline'
    New-Item -ItemType Directory -Path $currentDir, $CompareDir -Force | Out-Null
}
function Invoke-BenchmarkCase($name, $profile, $size, $seed, $directory, $rows, $scriptPath) {
    $mapPath = Join-Path $directory ($name + '.map')
    $row = [ordered]@{name=$name; profile=$profile; size=$size; seed=$seed; runtime=$ScriptRuntime; script=$scriptPath; ok=$false; error=$null; wallMs=0}
    $timer = [Diagnostics.Stopwatch]::StartNew()
    try {
        & $pipeline -Seed $seed -Profile $profile -MapSize $size -MapPath $mapPath -ExePath $ExePath -Script $scriptPath -ScriptRuntime $ScriptRuntime -ProfileTimings -TimeoutSeconds $TimeoutSeconds *> (Join-Path $directory ($name + '.log'))
        $metadata = Get-Content -LiteralPath ([IO.Path]::ChangeExtension($mapPath, '.mapgen.json')) -Raw | ConvertFrom-Json
        $row.ok = $metadata.context.materialized -and $metadata.context.liveValidation.ok -eq $true -and -not $metadata.context.liveValidation.skipped
        if(-not $row.ok) { throw 'Final live validation did not pass' }
    } catch { $row.error = [string]$_ }
    $row.wallMs = $timer.ElapsedMilliseconds
    $rows.Add([pscustomobject]$row)
    # Checkpoint each case so an interrupted batch remains inspectable.
    ConvertTo-Json -InputObject @($rows.ToArray()) -Depth 5 | Set-Content -LiteralPath (Join-Path $directory 'runs.json') -Encoding UTF8
    Write-Host "$name [$scriptPath] : $($row.ok) ($($row.wallMs) ms)"
}
for($repetition = 1; $repetition -le $Repetitions; ++$repetition) {
foreach($profile in $Profiles) {
    foreach($size in $Sizes) {
        foreach($seed in $Seeds) {
            $name = "${profile}_${size}_${seed}"
            if($Repetitions -gt 1) { $name += "_repeat$repetition" }
            # Interleave controls and current runs to reduce machine-load bias;
            # alternate their order so one variant does not always warm the cache.
            $baselineFirst = $BaselineScript -and ($results.Count % 2 -eq 0)
            if($baselineFirst) { Invoke-BenchmarkCase $name $profile $size $seed $CompareDir $baselineResults $BaselineScript }
            Invoke-BenchmarkCase $name $profile $size $seed $currentDir $results ''
            if($BaselineScript -and -not $baselineFirst) { Invoke-BenchmarkCase $name $profile $size $seed $CompareDir $baselineResults $BaselineScript }
        }
    }
}
}
$reporter = Join-Path $PSScriptRoot '../Analysis/MapGenBenchmark.py'
if($BaselineScript) {
    & python $reporter $CompareDir
    if($LASTEXITCODE -ne 0) { throw 'Baseline report failed' }
}
$reportArgs = @($reporter, $currentDir)
if($CompareDir) { $reportArgs += @('--compare', $CompareDir) }
$reportArgs += @('--max-slowdown-percent', $MaxSlowdownPercent, '--max-p95-ms', $MaxP95Ms)
if($FailOnRegression) { $reportArgs += '--fail-on-regression' }
if($SummaryPath) { $reportArgs += @('--summary-path', $SummaryPath) }
& python @reportArgs
if($LASTEXITCODE -ne 0) { throw 'Benchmark report failed' }
if($RequireSuccess -and @($results | Where-Object { -not $_.ok }).Count) {
    throw 'Some benchmark seeds failed; see benchmark.md'
}
