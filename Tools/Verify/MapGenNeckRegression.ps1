<# Exercise neck repair and normal-game failure records through both native runtimes. #>
param(
    [string]$OutputDir = (Join-Path $PSScriptRoot '../../MapDumps/MapGenNeckRegression')
)
$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..'))
$OutputDir = [IO.Path]::GetFullPath($OutputDir)
New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null
if(Get-ChildItem -LiteralPath $OutputDir | Select-Object -First 1) {
    throw 'Choose an empty output directory to avoid stale regression results.'
}
$cases = @(
    @{name='neck'; seed=[uint32]145913; profile='grammar_jungle_neck'; script='Tests/MapGenNeckRepairContracts.js'; result='mapgen_neck_contracts.json'},
    @{name='neck_260908106'; seed=[uint32]260908106; profile='grammar_jungle_neck'},
    @{name='neck_732015812'; seed=[uint32]732015812; profile='grammar_jungle_neck'},
    @{name='neck_732045731'; seed=[uint32]732045731; profile='grammar_jungle_neck'},
    @{name='neck_732065677'; seed=[uint32]732065677; profile='grammar_jungle_neck'},
    @{name='neck_732205299'; seed=[uint32]732205299; profile='grammar_jungle_neck'},
    @{name='failure_record'; seed=[uint32]0; profile='grammar_jungle'; script='Tests/MapGenFailureDiagnosticsContracts.js'; result='mapgen_failure_contract_result.json'}
)
$summary = @()
foreach($case in $cases) {
    $metadata = @{}
    foreach($runtime in @('Jit','Interpreter')) {
        $stem = Join-Path $OutputDir ($case.name + '-' + $runtime)
        & (Join-Path $root 'Tools/Pipeline/RegenerateRandomMap.ps1') -Seed $case.seed -Profile $case.profile -MapSize normal `
            -MapPath ($stem+'.map') -ScriptRuntime $runtime -Script $case.script -ProfileTimings *> ($stem+'.log')
        if($case.result) {
            $result = Get-Content -LiteralPath (Join-Path $root ('Run/'+$case.result)) -Raw | ConvertFrom-Json
            if(-not $result.ok) { throw "$($case.name) $runtime contracts failed" }
            Copy-Item -LiteralPath (Join-Path $root ('Run/'+$case.result)) -Destination ($stem+'.contracts.json')
        }
        $metadata[$runtime] = Get-Content -LiteralPath ($stem+'.mapgen.json') -Raw | ConvertFrom-Json
        if(-not $metadata[$runtime].context.materialized -or -not $metadata[$runtime].context.liveValidation.ok) {
            throw "$($case.name) $runtime did not pass live validation"
        }
        Write-Output "$($case.name) $runtime passed"
    }
    $jit = Join-Path $OutputDir ($case.name+'-Jit')
    $interpreter = Join-Path $OutputDir ($case.name+'-Interpreter')
    foreach($extension in @('.map','.spt')) {
        if((Get-FileHash -LiteralPath ($jit+$extension)).Hash -ne (Get-FileHash -LiteralPath ($interpreter+$extension)).Hash) {
            throw "$($case.name) backend output differs: $extension"
        }
    }
    if(($metadata.Jit.retry.attempts.seed -join ',') -ne ($metadata.Interpreter.retry.attempts.seed -join ',')) {
        throw "$($case.name) backend retry seeds differ"
    }
    $summary += [pscustomobject]@{name=$case.name; passed=$true; backendParity=$true}
    $summary | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $OutputDir 'summary.json') -Encoding UTF8
}
