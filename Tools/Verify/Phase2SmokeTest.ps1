# Routing checks with normal validation, including the emergency rollback path.
[CmdletBinding()]
param(
    [string]$ExePath = 'Run/openfodder.exe',
    [string]$RunDir = 'Run',
    [uint32]$Seed = 4242,
    [int]$WatchdogSeconds = 300
)
$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..'))
if($RunDir -ne 'Run') { throw 'The canonical pipeline uses Run/' }
if(-not [IO.Path]::IsPathRooted($ExePath)) { $ExePath = Join-Path $root $ExePath }
$cases = @(
    @{profile='grammar_ice'; v3=$true; rollback=$false},
    @{profile='grammar_jungle'; v3=$false; rollback=$false},
    @{profile='grammar_beach'; v3=$false; rollback=$false},
    @{profile='grammar_ice'; v3=$false; rollback=$true}
)
foreach($case in $cases) {
    $map = Join-Path $root "MapDumps/RoutingSmoke/$($case.profile)_rollback_$($case.rollback).map"
    & (Join-Path $PSScriptRoot '../Pipeline/RegenerateRandomMap.ps1') -Seed $Seed -Profile $case.profile -MapPath $map -ExePath $ExePath -UseV1:$case.rollback -TimeoutSeconds $WatchdogSeconds
    $context = (Get-Content ([IO.Path]::ChangeExtension($map,'.mapgen.json')) -Raw | ConvertFrom-Json).context
    if([bool]$context.concept -ne $case.v3) { throw "Unexpected generator routing: $($case.profile)" }
    if($context.liveValidation.skipped -or -not $context.liveValidation.ok) { throw 'Routing smoke must pass normal live validation' }
}
Write-Host 'Routing and normal live-validation smoke passed.'
