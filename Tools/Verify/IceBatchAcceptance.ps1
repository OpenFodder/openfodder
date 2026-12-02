# Normal-mode ice acceptance. Render-only fast checks are a separate suite.
[CmdletBinding()]
param(
    [int]$SeedCount = 200,
    [uint32]$SeedBase = 1000,
    [string]$ExePath = 'Run/openfodder.exe',
    [string]$RunDir = 'Run',
    [int]$WatchdogSeconds = 300,
    [ValidateRange(1,1)][int]$MaxParallel = 1,
    [switch]$Quick
)
$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..'))
if($RunDir -ne 'Run') { throw 'The canonical executable pipeline uses Run/' }
if($Quick) { $SeedCount = 20 }
if(-not [IO.Path]::IsPathRooted($ExePath)) { $ExePath = Join-Path $root $ExePath }
& (Join-Path $PSScriptRoot 'MapGenAcceptance.ps1') -ExePath $ExePath -IceOnly -SeedCount $SeedCount -SeedBase $SeedBase -SkipRepeat -TimeoutSeconds $WatchdogSeconds
