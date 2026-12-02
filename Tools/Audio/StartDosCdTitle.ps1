param(
    [Parameter(Mandatory)] [string] $GameDirectory,
    [Parameter(Mandatory)] [string] $DosBoxX
)

$ErrorActionPreference = 'Stop'
$source = (Resolve-Path -LiteralPath $GameDirectory).Path
$emulator = (Resolve-Path -LiteralPath $DosBoxX).Path
$workspace = Join-Path ([IO.Path]::GetTempPath()) "openfodder-dos-title-$([guid]::NewGuid())"
$files = 'CF_ENG.EXE', 'CF_ENG.DAT', 'SETUP.DAT', 'AVME.INF', 'C1.BIN', 'C2.BIN'
foreach ($file in $files) {
    if (!(Test-Path -LiteralPath (Join-Path $source $file) -PathType Leaf)) {
        throw "Missing $file in $source"
    }
}

$setup = [IO.File]::ReadAllBytes((Join-Path $source 'SETUP.DAT'))
if ($setup.Length -ne 105 -or $setup[5] -ne 0 -or $setup[4] -notin (1..6)) {
    throw 'Unexpected English DOS CD SETUP.DAT format.'
}
$setup[4] = 5 # PLAYER.BIN with AdLib music and Sound Blaster samples.

New-Item -ItemType Directory -Path $workspace | Out-Null
foreach ($file in $files | Where-Object { $_ -ne 'SETUP.DAT' }) {
    Copy-Item -LiteralPath (Join-Path $source $file) -Destination $workspace
}
[IO.File]::WriteAllBytes((Join-Path $workspace 'SETUP.DAT'), $setup)
$config = Join-Path $workspace 'warvox.conf'
@"
[cpu]
cycles=fixed 25000
[sblaster]
sbtype=sb16
sbbase=220
irq=7
dma=1
hdma=5
[midi]
mididevice=none
[autoexec]
mount c .
c:
cf_eng.exe
exit
"@ | Set-Content -LiteralPath $config -Encoding Ascii

Write-Host "Launching the DOS copy in $workspace"
$arguments = '-defaultdir "{0}" -conf "{1}" -nopromptfolder' -f $workspace, $config
Start-Process -FilePath $emulator -WorkingDirectory $workspace -ArgumentList $arguments -Wait
