# Fault injection for the multi-file publisher; never invokes generation.
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '../Pipeline/MapGenArtifacts.ps1')
$testRoot = Join-Path ([IO.Path]::GetTempPath()) ('mapgen-publish-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $testRoot | Out-Null
try {
    $artifacts = [ordered]@{}
    foreach($name in @('map','sprites','metadata')) {
        $destination = Join-Path $testRoot $name
        $source = Join-Path $testRoot ($name + '.new')
        [IO.File]::WriteAllText($destination, 'old-' + $name)
        [IO.File]::WriteAllText($source, 'new-' + $name)
        $artifacts[$destination] = $source
    }
    $script:moveCount = 0
    function Move-Item {
        param($LiteralPath, $Destination, [switch]$Force)
        $script:moveCount++
        if($script:moveCount -eq 2) { throw 'Injected replacement failure' }
        Microsoft.PowerShell.Management\Move-Item -LiteralPath $LiteralPath -Destination $Destination -Force:$Force
    }
    $rejected = $false
    try { Publish-MapGenArtifacts $artifacts } catch {
        if([string]$_ -notmatch 'Injected replacement failure') { throw }
        $rejected = $true
    }
    if(-not $rejected) { throw 'Injected publication failure was swallowed' }
    foreach($destination in $artifacts.Keys) {
        if([IO.File]::ReadAllText($destination) -ne ('old-' + [IO.Path]::GetFileName($destination))) {
            throw 'Publication failed to restore previous artifacts'
        }
    }
    if(@(Get-ChildItem -LiteralPath $testRoot -Filter '*.pending').Count -or
       @(Get-ChildItem -LiteralPath $testRoot -Filter '*.backup').Count) { throw 'Rollback left temporary files' }
    Remove-Item Function:\Move-Item
    Publish-MapGenArtifacts $artifacts
    foreach($destination in $artifacts.Keys) {
        if([IO.File]::ReadAllText($destination) -ne ('new-' + [IO.Path]::GetFileName($destination))) {
            throw 'Successful publication omitted an artifact'
        }
    }
    Write-Host 'Publication success and mid-replacement rollback passed.'
} finally {
    if(Test-Path Function:\Move-Item) { Remove-Item Function:\Move-Item }
    $resolved = [IO.Path]::GetFullPath($testRoot)
    $tempRoot = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\') + '\'
    if(-not $resolved.StartsWith($tempRoot, [StringComparison]::OrdinalIgnoreCase) -or
        [IO.Path]::GetFileName($resolved) -notlike 'mapgen-publish-*') { throw 'Unexpected test cleanup path' }
    Remove-Item -LiteralPath $resolved -Recurse -Force
}
