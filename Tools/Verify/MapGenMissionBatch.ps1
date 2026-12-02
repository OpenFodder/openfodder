<# Native campaign sample: 60 established requests and 60 fixed fresh requests. #>
param(
    [Parameter(Mandatory=$true)][string]$OutputDir,
    [string[]]$Names = @(),
    [ValidateSet('Jit','Interpreter')][string]$ScriptRuntime = 'Jit'
)
$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..'))
$OutputDir = [IO.Path]::GetFullPath($OutputDir)
New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null
if(Get-ChildItem -LiteralPath $OutputDir | Select-Object -First 1) { throw 'Choose an empty output directory.' }
$baseline = Get-Content (Join-Path $PSScriptRoot 'Baselines/GeographyVariety-2026-09-17.json') -Raw | ConvertFrom-Json
$cases = @($baseline.cases | ForEach-Object {
    [pscustomobject]@{name=[IO.Path]::GetFileNameWithoutExtension($_.name); profile=$_.profile; size=$_.size; seed=[uint32]$_.seed; cohort='established'}
})
# Fixed before testing; independent seeds, balanced by biome and size.
foreach($biome in @('jungle','ice','beach')) {
    foreach($size in @('small','normal','large','xl')) {
        for($i=1; $i -le 5; $i++) {
            $textSeed = "mission-heldout-2026-09-20/$biome/$size/$i"
            $sha = [Security.Cryptography.SHA256]::Create()
            try { $seed = [BitConverter]::ToUInt32($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($textSeed)),0) }
            finally { $sha.Dispose() }
            $cases += [pscustomobject]@{name="fresh-$biome-$size-0$i"; profile="grammar_$biome"; size=$size; seed=$seed; cohort='heldout'}
        }
    }
}
if($Names.Count) { $cases = @($cases | Where-Object { $Names -contains $_.name }) }
if(-not $cases.Count) { throw 'No matching cases.' }
$sources = @(Get-ChildItem (Join-Path $root 'Run/Scripts/MapGen') -Recurse -Filter '*.js' | ForEach-Object {
    [pscustomobject]@{path=$_.FullName.Substring($root.Length+1); sha256=(Get-FileHash -LiteralPath $_.FullName).Hash}
})
$sources | ConvertTo-Json | Set-Content (Join-Path $OutputDir 'sources.json') -Encoding UTF8
$results = @()
foreach($case in $cases) {
    $stem = Join-Path $OutputDir $case.name
    $failure = $null
    try {
        & (Join-Path $root 'Tools/Pipeline/RegenerateRandomMap.ps1') -Seed $case.seed -Profile $case.profile -MapSize $case.size -MapPath ($stem+'.map') -ScriptRuntime $ScriptRuntime -ProfileTimings *> ($stem+'.log')
        $m = Get-Content -LiteralPath ($stem+'.mapgen.json') -Raw | ConvertFrom-Json
        if(-not $m.context.materialized -or -not $m.context.liveValidation.ok -or $m.context.liveValidation.skipped) { throw 'Live validation did not pass.' }
    } catch { $failure = [string]$_ }
    $results += [pscustomobject]@{name=$case.name; profile=$case.profile; size=$case.size; seed=$case.seed; cohort=$case.cohort; error=$failure}
    $results | ConvertTo-Json -Depth 5 | Set-Content (Join-Path $OutputDir 'cases.json') -Encoding UTF8
    Write-Output "$($results.Count)/$($cases.Count) $($case.name) $(if($failure){$failure}else{'passed'})"
}
if(@($results | Where-Object error).Count) { throw 'Batch contains failures; see cases.json and logs.' }
