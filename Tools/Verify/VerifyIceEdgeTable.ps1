# Sanity-check the generated IceTileEdges.js used by the Wang-Tile edge matcher.
#
#   - byCenter[c] is non-empty for c in {snow, ice, shallow, deep}
#   - canonical tile ids appear in exactly one byCenter bucket
#   - the legal snow -> ice -> shallow -> deep content pairs are populated
#   - byCenter agrees with every tile record's declared center class
#
# Exits non-zero on any coverage gap so it can be wired into CI.

$ErrorActionPreference = "Stop"

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$root = Split-Path -Parent (Split-Path -Parent $here)
$jsPath = Join-Path $root "Run\Scripts\MapGen\Terrain\Smoothing\Data\IceTileEdges.js"

if (-not (Test-Path $jsPath)) {
    Write-Error "IceTileEdges.js not found at $jsPath. Run 'py Tools\BuildIceEdgeTable.py' first."
    exit 1
}

$text = Get-Content $jsPath -Raw

function Parse-ArrayBucket([string]$key, [string]$body) {
    $escaped = [regex]::Escape($key)
    $pattern = "(?ms)^\s*(?:`"$escaped`"|$escaped)\s*:\s*\[(.*?)\]"
    $m = [regex]::Match($body, $pattern)
    if (-not $m.Success) { return @() }
    $inside = $m.Groups[1].Value
    return ($inside -split ",") |
        ForEach-Object { $_.Trim() } |
        Where-Object { $_ -ne "" } |
        ForEach-Object { [int]$_ }
}

$byCenter = @{
    snow = Parse-ArrayBucket "snow" $text
    ice = Parse-ArrayBucket "ice" $text
    shallow = Parse-ArrayBucket "shallow" $text
    deep = Parse-ArrayBucket "deep" $text
}

$problems = @()

foreach ($cls in @("snow", "ice", "shallow", "deep")) {
    $count = $byCenter[$cls].Count
    if ($count -eq 0) {
        $problems += "byCenter[$cls] is empty"
    } else {
        Write-Host ("byCenter[{0,-7}] = {1} tiles" -f $cls, $count)
    }
}

# Verify canonical tile ids appear in exactly one bucket.
$seen = @{}
foreach ($cls in @("snow", "ice", "shallow", "deep")) {
    foreach ($id in $byCenter[$cls]) {
        if ($seen.ContainsKey($id)) {
            $problems += "tile $id is in multiple byCenter buckets ($($seen[$id]) and $cls)"
        } else {
            $seen[$id] = $cls
        }
    }
}

# Verify the actual atlas material ladder. `bySeam` was removed when the
# native matcher switched to exact content sets, so checking it made this
# verifier permanently stale even after its path bug was fixed.
$expectedContents = @("snow|ice", "ice|shallow", "shallow|deep")
foreach ($key in $expectedContents) {
    $ids = @(Parse-ArrayBucket $key $text)
    if ($ids.Count -eq 0) {
        $problems += "byContents[$key] is empty or missing"
    } else {
        Write-Host ("byContents[{0,-15}] = {1} tiles" -f $key, $ids.Count)
    }
}

# Cross-check every tile record against the byCenter index.
$tileMatches = [regex]::Matches(
    $text,
    '(?m)^\s*"(?<id>\d+)"\s*:\s*\{\s*center\s*:\s*"(?<center>snow|ice|shallow|deep)"'
)
if ($tileMatches.Count -eq 0) {
    $problems += "no tile records parsed"
} else {
    foreach ($match in $tileMatches) {
        $id = [int]$match.Groups['id'].Value
        $declared = $match.Groups['center'].Value
        if (-not $seen.ContainsKey($id)) {
            $problems += "tile $id declares center=$declared but is absent from byCenter"
        } elseif ($seen[$id] -ne $declared) {
            $problems += "tile $id declares center=$declared but byCenter says $($seen[$id])"
        }
    }
}

# Tile 98 is the motivating example: its W edge is mostly water, so it must
# live in the shallow bucket (centre = shallow).
if ($seen[98] -ne "shallow") {
    $problems += "tile 98 expected center=shallow, got center=$($seen[98])"
}

if ($problems.Count -gt 0) {
    Write-Host ""
    Write-Host "FAIL ($($problems.Count) issues):" -ForegroundColor Red
    foreach ($p in $problems) { Write-Host "  - $p" -ForegroundColor Red }
    exit 1
}

Write-Host ""
Write-Host "OK" -ForegroundColor Green
exit 0
