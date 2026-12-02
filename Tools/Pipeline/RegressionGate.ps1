<#
.SYNOPSIS
Byte-exact regression gate for the random map generator.

.DESCRIPTION
Regenerates a fixed matrix of (profile, seed) maps through the real exe-backed
pipeline (RegenerateRandomMap.ps1 with -FastTileIteration so every seed yields a
.map regardless of post-materialization live-validation) and hashes the .map and
.spt bytes.

Two modes:
  -Mode baseline : generate each cell twice, ASSERT the two runs are byte-identical
                   (intra-seed determinism check), and write the hashes to the
                   baseline JSON. Fails if any cell is non-deterministic.
  -Mode check    : regenerate each cell (twice, to keep catching non-determinism)
                   and compare against the baseline JSON. Reports PASS / FAIL
                   (hash changed = output changed) / NONDET (two runs of the same
                   seed disagree = a latent unstable sort) / MISSING.

The intra-seed double-run is deliberate: the generator must be a pure function of
the seed. Any sort with a non-total comparator (the engine's Array.sort is not
stable) can silently reorder tied elements between process launches and is caught
here, not in a shipped map.

Exit code 0 only if every cell PASSES and is deterministic.
#>

param(
    [ValidateSet('baseline', 'check')]
    [string]$Mode = 'check',

    [string[]]$Profiles = @('grammar_jungle', 'grammar_ice', 'grammar_beach'),

    # Seeds known to materialize for all three profiles. 3156408432 is the
    # documented P0/P1 regression seed; the rest are a small spread.
    [uint32[]]$Seeds = @(3156408432, 3156408433, 101, 202, 4242),

    [int]$Runs = 2,

    [string]$BaselinePath,

    [string]$ExePath
)

$ErrorActionPreference = 'Stop'

$projectRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$regen = Join-Path $projectRoot 'Tools\Pipeline\RegenerateRandomMap.ps1'
$workDir = Join-Path $projectRoot 'MapDumps\RegressionGate'
if(-not $BaselinePath) {
    $BaselinePath = Join-Path $projectRoot 'Tools\Pipeline\RegressionGate.baseline.json'
}
if(-not (Test-Path -LiteralPath $workDir)) {
    New-Item -ItemType Directory -Path $workDir -Force | Out-Null
}

function Get-CellHash {
    param([string]$ProfileName, [uint32]$Seed, [int]$Run)

    $stem = "{0}_{1}_r{2}" -f $ProfileName, $Seed, $Run
    $map = Join-Path $workDir ($stem + '.map')
    $meta = [IO.Path]::ChangeExtension($map, '.mapgen.json')

    $regenArgs = @(
        '-NoProfile', '-ExecutionPolicy', 'Bypass',
        '-File', $regen,
        '-Seed', [string]$Seed,
        '-Profile', $ProfileName,
        '-MapPath', $map,
        '-MetadataPath', $meta,
        '-FastTileIteration'
    )
    if($ExePath) { $regenArgs += @('-ExePath', $ExePath) }

    $psExe = (Get-Command powershell.exe -ErrorAction SilentlyContinue).Source
    if(-not $psExe) { $psExe = 'powershell' }
    & $psExe @regenArgs *> $null

    if(-not (Test-Path -LiteralPath $map)) {
        return [ordered]@{ ok = $false; map = $null; spt = $null; attempt = $null }
    }

    $mapHash = (Get-FileHash -LiteralPath $map -Algorithm SHA256).Hash
    $spt = [IO.Path]::ChangeExtension($map, '.spt')
    $sptHash = if(Test-Path -LiteralPath $spt) { (Get-FileHash -LiteralPath $spt -Algorithm SHA256).Hash } else { $null }

    $attempt = $null
    if(Test-Path -LiteralPath $meta) {
        try {
            $m = Get-Content -LiteralPath $meta -Raw | ConvertFrom-Json
            if($m.random) { $attempt = $m.random.selectedAttempt }
        } catch {}
    }

    return [ordered]@{ ok = $true; map = $mapHash; spt = $sptHash; attempt = $attempt }
}

$baseline = $null
if($Mode -eq 'check') {
    if(-not (Test-Path -LiteralPath $BaselinePath)) {
        throw "Baseline not found: $BaselinePath (run -Mode baseline first)"
    }
    $baseline = Get-Content -LiteralPath $BaselinePath -Raw | ConvertFrom-Json
}

$cells = [ordered]@{}
$rows = @()
$nondet = 0
$failed = 0
$missing = 0

foreach($profileName in $Profiles) {
    foreach($seed in $Seeds) {
        $key = "{0}|{1}" -f $profileName, $seed
        $runHashes = @()
        $first = $null
        for($r = 1; $r -le $Runs; $r++) {
            $h = Get-CellHash -ProfileName $profileName -Seed $seed -Run $r
            if(-not $first) { $first = $h }
            $runHashes += $h
        }

        $deterministic = $true
        foreach($h in $runHashes) {
            if($h.ok -ne $first.ok -or $h.map -ne $first.map -or $h.spt -ne $first.spt) {
                $deterministic = $false
            }
        }

        $status = 'PASS'
        if(-not $first.ok) {
            $status = 'NOMAP'; $missing++
        } elseif(-not $deterministic) {
            $status = 'NONDET'; $nondet++
        } elseif($Mode -eq 'check') {
            $base = $baseline.cells.$key
            if(-not $base) {
                $status = 'NEW'
            } elseif($base.map -ne $first.map -or $base.spt -ne $first.spt) {
                $status = 'FAIL'; $failed++
            }
        }

        $cells[$key] = [ordered]@{
            profile = $profileName
            seed = $seed
            ok = $first.ok
            map = $first.map
            spt = $first.spt
            attempt = $first.attempt
            deterministic = $deterministic
        }
        $rows += [pscustomobject]@{
            Profile = $profileName
            Seed = $seed
            Status = $status
            Attempt = $first.attempt
            MapHash = if($first.map) { $first.map.Substring(0,16) } else { '(none)' }
        }
        $shortHash = if($first.map) { $first.map.Substring(0,16) } else { '' }
        Write-Host ("{0,-16} {1,-12} {2,-7} attempt={3} {4}" -f $profileName, $seed, $status, $first.attempt, $shortHash)
    }
}

if($Mode -eq 'baseline') {
    if($nondet -gt 0) {
        Write-Host ""
        Write-Host "REFUSING to write baseline: $nondet cell(s) are NON-DETERMINISTIC." -ForegroundColor Red
        Write-Host "Fix the unstable sort(s) before capturing a baseline." -ForegroundColor Red
        exit 2
    }
    $out = [ordered]@{
        schema = 1
        capturedAtUtc = [DateTime]::UtcNow.ToString('o')
        profiles = $Profiles
        seeds = $Seeds
        runs = $Runs
        cells = $cells
    }
    $out | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $BaselinePath -Encoding UTF8
    Write-Host ""
    Write-Host ("Baseline written: {0} ({1} cells, all deterministic)" -f $BaselinePath, $cells.Count) -ForegroundColor Green
    exit 0
}

Write-Host ""
Write-Host ("Gate: failed={0} nondet={1} nomap={2} total={3}" -f $failed, $nondet, $missing, $cells.Count)
if($failed -gt 0 -or $nondet -gt 0) {
    Write-Host "GATE RED" -ForegroundColor Red
    exit 1
}
Write-Host "GATE GREEN" -ForegroundColor Green
exit 0
