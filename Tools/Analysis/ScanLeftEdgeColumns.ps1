param([string[]]$Maps = @('mapm11','mapm15','mapm16'))

$TreeIds = @(152,153,154,155,170,171,172,173,174,175,
             190,191,192,193,194,195,196,197,198,199,
             210,211,212,213,214,215,216,217,218,219,
             230,231,232,233,234,235,236,237,238,239,
             251,360,380)
$Tree = @{}
foreach($t in $TreeIds) { $Tree[$t] = $true }

foreach($name in $Maps) {
    $path = "Run/Data/Amiga/$name.map"
    if(-not (Test-Path -LiteralPath $path)) { Write-Output "skip: $path"; continue }
    $b = [IO.File]::ReadAllBytes($path)
    $w = ($b[0x54] -shl 8) -bor $b[0x55]
    $h = ($b[0x56] -shl 8) -bor $b[0x57]
    function tile([int]$x,[int]$y) {
        if($x -lt 0 -or $y -lt 0 -or $x -ge $w -or $y -ge $h) { return -1 }
        $o = 0x60 + (($y * $w + $x) * 2)
        return ($b[$o] -shl 8) -bor $b[$o+1]
    }
    Write-Output "=== $name ($w x $h) sustained left-edge runs (>=4 rows) ==="
    for($x = 0; $x -lt $w; $x++) {
        $y = 0
        while($y -lt $h) {
            while($y -lt $h) {
                $t = tile $x $y
                $tl = tile ($x-1) $y
                if($Tree[$t] -and -not $Tree[$tl]) { break }
                $y++
            }
            if($y -ge $h) { break }
            $start = $y
            $seq = New-Object System.Collections.ArrayList
            while($y -lt $h) {
                $t = tile $x $y
                $tl = tile ($x-1) $y
                if(-not ($Tree[$t] -and -not $Tree[$tl])) { break }
                [void]$seq.Add($t)
                $y++
            }
            if($seq.Count -ge 4) {
                Write-Output ("  x={0} y={1}..{2} ({3} rows): [{4}]" -f $x, $start, ($start + $seq.Count - 1), $seq.Count, ($seq -join ', '))
            }
        }
    }
}
