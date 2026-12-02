<#
.SYNOPSIS
Regenerate Documentation/JungleTileHitBhtDump.txt from Amiga retail data.

.DESCRIPTION
Mirrors RegenerateIceTileHitBhtDump.ps1 but for jungle. Jungle has two SUB
atlases (JUNSUB0, JUNSUB1) that never load together, so the script emits
three sections matching the curated edge-table groups:

  sub0/river  -> JUNBASE + JUNSUB0
  sub1/river  -> JUNBASE + JUNSUB1
  sub1/beach  -> JUNBASE + JUNSUB1

Only the curated tile ids (matching Tools/BuildJungleEdgeTable.py) are dumped
so the file stays useful for hand inspection.

Hit byte format (big-endian):
  bit  15      = DUAL flag
  byte lo high nibble = secondary type code
  byte lo low  nibble = primary type code

Type codes (Source/Tiles.hpp eTerrainFeature):
  0 = Ground
  4 = SoftHazard
  5 = ShallowWater
  6 = DeepWater
  7 = Beach (engine code is eTerrainFeature_SlowGround, repurposed in jungle)
  8 = SlipperyGround

Pixel classification per 2x2 block (jungle palette):
  indices 1-2   = lightgrass     -> L
  indices 3-5   = darkgrass      -> G
  indices 6-8   = sand           -> s
  index   9     = water          -> W
  indices 10-13 = orange/red     -> Q
  others (0,14,15) treat as ?, mixed = *
#>
param(
    [string]$DataDir = (Join-Path $PSScriptRoot '..\..\Run\Data\Amiga'),
    [string]$OutFile = (Join-Path $PSScriptRoot '..\..\Documentation\JungleTileHitBhtDump.txt')
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '../Lib/RncUnpack.ps1')

function Concat-Bytes([byte[]]$a, [byte[]]$b) {
    $out = New-Object byte[] ($a.Length + $b.Length)
    [Array]::Copy($a, 0, $out, 0, $a.Length)
    [Array]::Copy($b, 0, $out, $a.Length, $b.Length)
    return $out
}

function Decode-Tile([byte[]]$Blk, [int]$TileId) {
    $px = New-Object byte[] 256
    $offset = $TileId -shl 7
    if(($offset + 128) -gt $Blk.Length) { return $null }
    for($plane = 0; $plane -lt 4; ++$plane) {
        $pb = $offset + ($plane * 32)
        for($row = 0; $row -lt 16; ++$row) {
            $hi = $Blk[$pb + $row * 2]
            $lo = $Blk[$pb + $row * 2 + 1]
            $word = ([int]$hi -shl 8) -bor [int]$lo
            $rb = $row * 16
            for($x = 0; $x -lt 16; ++$x) {
                if(($word -band (0x8000 -shr $x)) -ne 0) {
                    $px[$rb + $x] = [byte]($px[$rb + $x] -bor (1 -shl $plane))
                }
            }
        }
    }
    return $px
}

function Type-Char([int]$code) {
    switch($code) {
        0 { return @('Ground', '.') }
        4 { return @('SoftHazard', 'Q') }
        5 { return @('ShallowWater', 'e') }
        6 { return @('DeepWater', 'W') }
        7 { return @('Beach', 'B') }   # eTerrainFeature_SlowGround reused for jungle beach
        8 { return @('SlipperyGround', 'q') }
        default { return @("?$code", '?') }
    }
}

function Classify-Pixel([int]$idx) {
    if($idx -ge 1 -and $idx -le 2)  { return 'L' }
    if($idx -ge 3 -and $idx -le 5)  { return 'G' }
    if($idx -ge 6 -and $idx -le 8)  { return 's' }
    if($idx -eq 9)                  { return 'W' }
    if($idx -ge 10 -and $idx -le 13){ return 'Q' }
    return '?'
}

function Dump-Group {
    param(
        [string]$AtlasKey,
        [string]$FeatureKey,
        [string]$SubBlk,
        [string]$SubHit,
        [string]$SubBht,
        [int[]]$TileIds,
        [System.Collections.Generic.List[string]]$Lines
    )

    $baseHit = [IO.File]::ReadAllBytes((Join-Path $DataDir 'junbase.hit'))
    $sHit    = [IO.File]::ReadAllBytes((Join-Path $DataDir $SubHit))
    $hit = Concat-Bytes $baseHit $sHit

    $baseBht = [IO.File]::ReadAllBytes((Join-Path $DataDir 'junbase.bht'))
    $sBht    = [IO.File]::ReadAllBytes((Join-Path $DataDir $SubBht))
    $bht = Concat-Bytes $baseBht $sBht

    $baseBlk = Read-MaybeRnc -Path (Join-Path $DataDir 'JUNBASE.BLK')
    $sBlk    = Read-MaybeRnc -Path (Join-Path $DataDir $SubBlk)
    $blk = Concat-Bytes $baseBlk $sBlk

    $tileCount = [int]($hit.Length / 2)
    if($bht.Length -ne ($tileCount * 8)) {
        throw "bht size mismatch for ${AtlasKey}: have $($bht.Length) bytes, expected $($tileCount*8)"
    }

    $Lines.Add('')
    $Lines.Add(("=== $AtlasKey / $FeatureKey  (tiles={0})  base+{1} ===" -f $TileIds.Count, $SubBlk))
    $Lines.Add('')

    foreach($tileId in $TileIds) {
        if($tileId -ge $tileCount) {
            $Lines.Add("tile $tileId  OUT OF RANGE (atlas has $tileCount tiles)")
            continue
        }
        $hi = $hit[$tileId * 2]
        $lo = $hit[$tileId * 2 + 1]
        $val = ([int]$hi -shl 8) -bor [int]$lo
        $dual = (($hi -band 0x80) -ne 0)
        $primaryCode   = $lo -band 0x0F
        $secondaryCode = ($lo -shr 4) -band 0x0F
        $p = Type-Char $primaryCode
        $s = Type-Char $secondaryCode
        $primaryName = $p[0]; $primaryGlyph = $p[1]
        $secondaryName = $s[0]; $secondaryGlyph = $s[1]

        $head = "tile {0,3}  hit=0x{1:x4}  primary={2}({3})  secondary={4}({5})" -f `
            $tileId, $val, $primaryName, $primaryGlyph, $secondaryName, $secondaryGlyph
        if($dual) { $head += ' DUAL' }
        $Lines.Add($head)

        $bhtBytes = New-Object byte[] 8
        [Array]::Copy($bht, $tileId * 8, $bhtBytes, 0, 8)
        $bhtHex = ''
        $ones = 0
        foreach($byte in $bhtBytes) {
            $bhtHex += '{0:x2}' -f $byte
            $v = [int]$byte
            for($k = 0; $k -lt 8; ++$k) { if(($v -band (1 -shl $k)) -ne 0) { $ones++ } }
        }
        $Lines.Add(("         bht=$bhtHex  ones=$ones/64"))

        for($r = 0; $r -lt 8; ++$r) {
            $row = ''
            $byte = [int]$bhtBytes[$r]
            for($c = 0; $c -lt 8; ++$c) {
                $bit = ($byte -shr (7 - $c)) -band 1
                if($bit -ne 0) { $row += $secondaryGlyph } else { $row += $primaryGlyph }
            }
            $Lines.Add('         ' + $row)
        }

        $px = Decode-Tile $blk $tileId
        if($null -ne $px) {
            $Lines.Add('         pixels (2x2 majority, * = mixed):')
            for($r = 0; $r -lt 8; ++$r) {
                $row = ''
                for($c = 0; $c -lt 8; ++$c) {
                    $counts = @{}
                    for($dy = 0; $dy -lt 2; ++$dy) {
                        for($dx = 0; $dx -lt 2; ++$dx) {
                            $py = ($r * 2) + $dy
                            $pxv = ($c * 2) + $dx
                            $idx = [int]$px[$py * 16 + $pxv]
                            $cls = Classify-Pixel $idx
                            if($counts.ContainsKey($cls)) { $counts[$cls]++ } else { $counts[$cls] = 1 }
                        }
                    }
                    $glyph = '*'
                    foreach($k in $counts.Keys) {
                        if($counts[$k] -eq 4) { $glyph = $k; break }
                    }
                    $row += $glyph
                }
                $Lines.Add('         ' + $row)
            }
        }
    }
}

# Curated tile lists — must match Tools/BuildJungleEdgeTable.py
$riverSub0 = @((240..245) + (260..266) + (280..286) + (304..306) + @(326, 346) +
    (360..366) + (380..386)) | Sort-Object -Unique
$riverSub1 = @((240..244) + (260..264) + (280..284) + (300..304) + (320..323) +
    (340..344) + (360..363) + (380..383) + @(364, 384)) | Sort-Object -Unique
$beachSub1 = @(@(252) + (255..259) + @(272) + (275..279) + (292..298) +
    (313..317) + (335..339) + (355..357)) | Sort-Object -Unique
# Quicksand tiles live in JUNBASE so they appear in both sub atlases.
$quicksandBase = @(@(107) + (146..148) + (166..168) + (186..188) +
    (206..208) + (226..227)) | Sort-Object -Unique

$lines = New-Object System.Collections.Generic.List[string]
$lines.Add('# Jungle tile hit/bht dump (generated)')
$lines.Add('# Hit type codes: 0=Ground 4=SoftHazard 5=ShallowWater 6=DeepWater 7=Beach 8=SlipperyGround')
$lines.Add('# Pixel classes:  L=lightgrass G=darkgrass s=sand W=water Q=orange/red ?=other *=mixed')
$lines.Add('# SUB0 and SUB1 are alternative atlases - they never both load.')

Dump-Group -AtlasKey 'sub0' -FeatureKey 'river'     -SubBlk 'JUNSUB0.BLK' -SubHit 'junsub0.hit' -SubBht 'junsub0.bht' -TileIds $riverSub0     -Lines $lines
Dump-Group -AtlasKey 'sub1' -FeatureKey 'river'     -SubBlk 'JUNSUB1.BLK' -SubHit 'junsub1.hit' -SubBht 'junsub1.bht' -TileIds $riverSub1     -Lines $lines
Dump-Group -AtlasKey 'sub1' -FeatureKey 'beach'     -SubBlk 'JUNSUB1.BLK' -SubHit 'junsub1.hit' -SubBht 'junsub1.bht' -TileIds $beachSub1     -Lines $lines
Dump-Group -AtlasKey 'sub0' -FeatureKey 'quicksand' -SubBlk 'JUNSUB0.BLK' -SubHit 'junsub0.hit' -SubBht 'junsub0.bht' -TileIds $quicksandBase -Lines $lines
Dump-Group -AtlasKey 'sub1' -FeatureKey 'quicksand' -SubBlk 'JUNSUB1.BLK' -SubHit 'junsub1.hit' -SubBht 'junsub1.bht' -TileIds $quicksandBase -Lines $lines

[System.IO.File]::WriteAllLines($OutFile, $lines)
$total = $riverSub0.Count + $riverSub1.Count + $beachSub1.Count + ($quicksandBase.Count * 2)
Write-Output "wrote=$OutFile groups=5 tiles=$total"
