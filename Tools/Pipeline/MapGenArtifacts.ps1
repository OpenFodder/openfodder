# Shared artifact publishing and replay-manifest helpers. No generation logic.
function Get-MapGenInputManifest {
    param([string]$ProjectRoot, [string]$Executable, [string[]]$Command)
    $inputs = @()
    $scriptRoot = Join-Path $ProjectRoot 'Run/Scripts'
    $dataRoot = Join-Path $ProjectRoot 'Run/Data'
    $files = @(Get-ChildItem -LiteralPath $scriptRoot -Recurse -File -Filter '*.js')
    foreach($directory in (Get-ChildItem -LiteralPath $dataRoot -Directory)) {
        $files += @(Get-ChildItem -LiteralPath $directory.FullName -File | Where-Object {
            $_.Extension.ToLowerInvariant() -in @('.blk', '.pal', '.hit', '.bht', '.swp')
        })
    }
    foreach($file in ($files | Sort-Object FullName)) {
        $inputs += [ordered]@{
            path = $file.FullName.Substring($ProjectRoot.Length + 1).Replace('\', '/')
            sha256 = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
        }
    }
    $flags = @()
    foreach($file in (Get-ChildItem -LiteralPath (Join-Path $ProjectRoot 'Run') -Filter 'mapgen_*.flag')) {
        $flags += [ordered]@{ name = $file.Name; sha256 = (Get-FileHash -LiteralPath $file.FullName).Hash }
    }
    return [ordered]@{
        schema = 'mapgen_replay_v1'
        executable = [ordered]@{ path = $Executable; sha256 = (Get-FileHash -LiteralPath $Executable).Hash.ToLowerInvariant() }
        inputs = $inputs
        flags = $flags
        command = $Command
    }
}

function Publish-MapGenArtifacts {
    param([System.Collections.IDictionary]$Artifacts)
    # Prepare every file first, replace the manifest last, and roll back on an
    # I/O failure. Readers can verify hashes in the manifest to detect a read
    # concurrent with the multi-file replacement (not a filesystem transaction).
    $prepared = @()
    $committed = $false
    try {
        foreach($destination in $Artifacts.Keys) {
            $parent = Split-Path -Parent $destination
            New-Item -ItemType Directory -Path $parent -Force | Out-Null
            $token = [Guid]::NewGuid().ToString('N')
            $pending = "$destination.$token.pending"
            $backup = "$destination.$token.backup"
            $existed = Test-Path -LiteralPath $destination
            $entry = @{ destination=$destination; pending=$pending; backup=$backup; existed=$existed; replaced=$false; restored=$false }
            $prepared += $entry
            if($existed) { Copy-Item -LiteralPath $destination -Destination $backup }
            if($Artifacts[$destination]) {
                Copy-Item -LiteralPath $Artifacts[$destination] -Destination $pending
            }
        }
        foreach($entry in $prepared) {
            $entry.replaced = $true
            if(Test-Path -LiteralPath $entry.pending) {
                Move-Item -LiteralPath $entry.pending -Destination $entry.destination -Force
            } elseif(Test-Path -LiteralPath $entry.destination) {
                Remove-Item -LiteralPath $entry.destination -Force
            }
        }
        $committed = $true
    } catch {
        $publishError = $_
        $rollbackFailures = @()
        foreach($entry in $prepared) {
            if(-not $entry.replaced) { continue }
            try {
                if($entry.existed) {
                    Copy-Item -LiteralPath $entry.backup -Destination $entry.destination -Force
                } elseif(Test-Path -LiteralPath $entry.destination) {
                    Remove-Item -LiteralPath $entry.destination -Force
                }
                $entry.restored = $true
            } catch {
                $rollbackFailures += $entry.backup
            }
        }
        if($rollbackFailures.Count) { throw "Publication failed: $publishError. Recovery copies retained: $($rollbackFailures -join ', ')" }
        throw $publishError
    } finally {
        foreach($entry in $prepared) {
            $cleanup = @($entry.pending)
            if($committed -or -not $entry.replaced -or $entry.restored) { $cleanup += $entry.backup }
            foreach($path in $cleanup) {
                if(Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path -Force }
            }
        }
    }
}
