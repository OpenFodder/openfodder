<#
.SYNOPSIS
Compose display-only terrain lettering from an engine-rendered OpenFodder PNG.

.DESCRIPTION
This is deliberately a PNG renderer, not a playable-map writer. It preserves
the source map as the backdrop and uses sampled in-game terrain textures to
form large 5x7 block letters, decorative water, and hut cut-outs.
#>

param(
    [Parameter(Mandatory = $true)][string]$SourcePng,
    [Parameter(Mandatory = $true)][string]$OutputPng,
    [ValidateSet('jungle', 'ice')][string]$Theme,
    [int]$GroundX,
    [int]$GroundY,
    [int]$TreeX,
    [int]$TreeY,
    [int]$WaterX,
    [int]$WaterY
)

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing

if(-not (Test-Path -LiteralPath $SourcePng)) {
    throw "Source PNG not found: $SourcePng"
}

$glyphs = @{
    'A' = @('01110','10001','10001','11111','10001','10001','10001')
    'D' = @('11110','10001','10001','10001','10001','10001','11110')
    'E' = @('11111','10000','10000','11110','10000','10000','11111')
    'G' = @('01110','10001','10000','10111','10001','10001','01110')
    'I' = @('11111','00100','00100','00100','00100','00100','11111')
    'K' = @('10001','10010','10100','11000','10100','10010','10001')
    'M' = @('10001','11011','10101','10101','10001','10001','10001')
    'N' = @('10001','11001','10101','10011','10001','10001','10001')
}

function New-TextureBrush {
    param([Drawing.Bitmap]$Source, [int]$X, [int]$Y, [int]$Size)
    $sample = New-Object Drawing.Bitmap $Size, $Size
    $sampleGraphics = [Drawing.Graphics]::FromImage($sample)
    $sampleGraphics.DrawImage(
        $Source,
        (New-Object Drawing.Rectangle 0, 0, $Size, $Size),
        (New-Object Drawing.Rectangle $X, $Y, $Size, $Size),
        [Drawing.GraphicsUnit]::Pixel
    )
    $sampleGraphics.Dispose()
    return @{
        Bitmap = $sample
        Brush = New-Object Drawing.TextureBrush $sample, ([Drawing.Drawing2D.WrapMode]::Tile)
    }
}

function Add-TerrainText {
    param(
        [Drawing.Graphics]$Graphics,
        [Drawing.Brush]$Texture,
        [string]$Text,
        [int]$Top,
        [int]$Cell,
        [int]$CanvasWidth,
        [Drawing.Color]$Outline,
        [Drawing.Color]$Shadow
    )

    $logicalWidth = 0
    foreach($ch in $Text.ToCharArray()) {
        if($ch -eq ' ') { $logicalWidth += 3; continue }
        $logicalWidth += 6
    }
    if($logicalWidth -gt 0) { $logicalWidth -= 1 }
    $left = [int](($CanvasWidth - ($logicalWidth * $Cell)) / 2)
    $cursor = $left
    $shadowBrush = New-Object Drawing.SolidBrush $Shadow
    $outlineBrush = New-Object Drawing.SolidBrush $Outline
    $blocks = @()

    foreach($ch in $Text.ToCharArray()) {
        if($ch -eq ' ') {
            $cursor += 3 * $Cell
            continue
        }
        $rows = $glyphs[[string]$ch]
        for($row = 0; $row -lt 7; ++$row) {
            for($col = 0; $col -lt 5; ++$col) {
                if($rows[$row][$col] -ne '1') { continue }
                $x = $cursor + ($col * $Cell)
                $y = $Top + ($row * $Cell)
                $blocks += New-Object Drawing.Rectangle $x, $y, ($Cell + 1), ($Cell + 1)
            }
        }
        $cursor += 6 * $Cell
    }

    # Paint the edge for every cell first, then all texture cells. Adjacent
    # blocks merge into one continuous letter instead of looking like a grid.
    foreach($block in $blocks) {
        $Graphics.FillRectangle($shadowBrush,
            $block.X + 7, $block.Y + 9, $block.Width + 4, $block.Height + 4)
        $Graphics.FillRectangle($outlineBrush,
            $block.X - 2, $block.Y - 2, $block.Width + 4, $block.Height + 4)
    }
    foreach($block in $blocks) {
        $Graphics.FillRectangle($Texture, $block)
    }

    $outlineBrush.Dispose()
    $shadowBrush.Dispose()
}

function Add-OrganicPond {
    param(
        [Drawing.Graphics]$Graphics,
        [Drawing.Brush]$Texture,
        [Drawing.Pen]$Edge,
        [int]$X, [int]$Y, [int]$Width, [int]$Height
    )

    $path = New-Object Drawing.Drawing2D.GraphicsPath
    $top = New-Object Drawing.Point ($X + [int]($Width * 0.48)), $Y
    $left = New-Object Drawing.Point $X, ($Y + [int]($Height * 0.45))
    $bottom = New-Object Drawing.Point ($X + [int]($Width * 0.54)), ($Y + $Height)
    $right = New-Object Drawing.Point ($X + $Width), ($Y + [int]($Height * 0.51))
    $path.AddBezier($top,
        (New-Object Drawing.Point ($X + [int]($Width * 0.23)), ($Y - [int]($Height * 0.03))),
        (New-Object Drawing.Point ($X + [int]($Width * 0.05)), ($Y + [int]($Height * 0.15))), $left)
    $path.AddBezier($left,
        (New-Object Drawing.Point ($X + [int]($Width * 0.02)), ($Y + [int]($Height * 0.77))),
        (New-Object Drawing.Point ($X + [int]($Width * 0.28)), ($Y + [int]($Height * 0.92))), $bottom)
    $path.AddBezier($bottom,
        (New-Object Drawing.Point ($X + [int]($Width * 0.78)), ($Y + [int]($Height * 1.04))),
        (New-Object Drawing.Point ($X + [int]($Width * 0.97)), ($Y + [int]($Height * 0.81))), $right)
    $path.AddBezier($right,
        (New-Object Drawing.Point ($X + [int]($Width * 0.98)), ($Y + [int]($Height * 0.20))),
        (New-Object Drawing.Point ($X + [int]($Width * 0.76)), ($Y + [int]($Height * 0.05))), $top)
    $path.CloseFigure()
    $Graphics.FillPath($Texture, $path)
    $Graphics.DrawPath($Edge, $path)
    $path.Dispose()
}

function Add-Hut {
    param([Drawing.Graphics]$Graphics, [int]$X, [int]$Y, [string]$Theme)
    $shadow = New-Object Drawing.SolidBrush ([Drawing.Color]::FromArgb(120, 0, 0, 0))
    $wall = New-Object Drawing.SolidBrush ([Drawing.Color]::FromArgb(255, 77, 58, 24))
    $roof = if($Theme -eq 'ice') {
        New-Object Drawing.SolidBrush ([Drawing.Color]::FromArgb(255, 62, 88, 70))
    } else {
        New-Object Drawing.SolidBrush ([Drawing.Color]::FromArgb(255, 46, 65, 18))
    }
    $edge = New-Object Drawing.Pen ([Drawing.Color]::FromArgb(255, 23, 20, 11)), 3
    $roofLine = New-Object Drawing.Pen ([Drawing.Color]::FromArgb(190, 16, 22, 11)), 2
    $Graphics.FillRectangle($shadow, $X + 8, $Y + 10, 58, 42)
    $Graphics.FillRectangle($wall, $X + 8, $Y + 20, 48, 31)
    [Drawing.Point[]]$roofPoints = @(
        (New-Object Drawing.Point $X, ($Y + 20)),
        (New-Object Drawing.Point ($X + 15), $Y),
        (New-Object Drawing.Point ($X + 64), ($Y + 9)),
        (New-Object Drawing.Point ($X + 55), ($Y + 31))
    )
    $Graphics.FillPolygon($roof, $roofPoints)
    $Graphics.DrawPolygon($edge, $roofPoints)
    for($line = 1; $line -le 4; ++$line) {
        $offset = $line * 10
        $Graphics.DrawLine($roofLine, $X + 9 + $offset, $Y + 5,
            $X + 1 + $offset, $Y + 24)
    }
    $Graphics.FillRectangle($edge.Brush, $X + 27, $Y + 34, 11, 17)
    $roofLine.Dispose(); $edge.Dispose(); $roof.Dispose(); $wall.Dispose(); $shadow.Dispose()
}

$source = [Drawing.Bitmap]::FromFile((Resolve-Path -LiteralPath $SourcePng).Path)
$width = $source.Width
$height = $source.Height
$canvas = New-Object Drawing.Bitmap $width, $height
$graphics = [Drawing.Graphics]::FromImage($canvas)
$graphics.CompositingQuality = [Drawing.Drawing2D.CompositingQuality]::HighQuality
$graphics.InterpolationMode = [Drawing.Drawing2D.InterpolationMode]::NearestNeighbor
$graphics.PixelOffsetMode = [Drawing.Drawing2D.PixelOffsetMode]::Half

# Preserve the authentic rendered map around the outside, then establish a
# quieter central field so the tree lettering reads immediately.
$graphics.DrawImage($source, 0, 0, $width, $height)
$sampleSize = 64
$ground = New-TextureBrush $source $GroundX $GroundY $sampleSize
$tree = New-TextureBrush $source $TreeX $TreeY $sampleSize
# Waterways in the generated source maps can be only one tile wide. A small
# sample keeps their banks out of the repeated fill used for the ponds.
$water = New-TextureBrush $source $WaterX $WaterY 16

$fieldX = [int]($width * 0.035)
$fieldY = [int]($height * 0.08)
$fieldW = $width - (2 * $fieldX)
$fieldH = [int]($height * 0.84)
$graphics.FillRectangle($ground.Brush, $fieldX, $fieldY, $fieldW, $fieldH)

$waterOutline = if($Theme -eq 'ice') {
    [Drawing.Color]::FromArgb(255, 176, 213, 225)
} else {
    [Drawing.Color]::FromArgb(255, 78, 52, 25)
}
$waterPen = New-Object Drawing.Pen $waterOutline, 5
Add-OrganicPond $graphics $water.Brush $waterPen ([int]($width * 0.035)) ([int]($height * 0.035)) ([int]($width * 0.30)) ([int]($height * 0.105))
Add-OrganicPond $graphics $water.Brush $waterPen ([int]($width * 0.69)) ([int]($height * 0.875)) ([int]($width * 0.275)) ([int]($height * 0.10))

$cell = [Math]::Max(24, [int]($width / 39))
$lineHeight = 7 * $cell
$gap = [int]($cell * 1.1)
$totalTextHeight = (2 * $lineHeight) + $gap
$textTop = [int](($height - $totalTextHeight) / 2)
$outline = if($Theme -eq 'ice') {
    [Drawing.Color]::FromArgb(255, 24, 91, 47)
} else {
    [Drawing.Color]::FromArgb(255, 62, 46, 17)
}
$shadow = [Drawing.Color]::FromArgb(135, 0, 0, 0)
Add-TerrainText $graphics $tree.Brush 'DEAKIN' $textTop $cell $width $outline $shadow
Add-TerrainText $graphics $tree.Brush 'GEM' ($textTop + $lineHeight + $gap) $cell $width $outline $shadow

# Small palette-matched huts frame the lettering without requiring sprite
# rendering (the engine's map PNG path intentionally renders terrain only).
Add-Hut $graphics ([int]($width * 0.10)) ([int]($height * 0.77)) $Theme
Add-Hut $graphics ([int]($width * 0.85)) ([int]($height * 0.15)) $Theme
Add-Hut $graphics ([int]($width * 0.84)) ([int]($height * 0.78)) $Theme

$outParent = Split-Path -Parent $OutputPng
if($outParent -and -not (Test-Path -LiteralPath $outParent)) {
    New-Item -ItemType Directory -Path $outParent -Force | Out-Null
}
$canvas.Save([IO.Path]::GetFullPath($OutputPng), [Drawing.Imaging.ImageFormat]::Png)

$waterPen.Dispose()
$ground.Brush.Dispose(); $ground.Bitmap.Dispose()
$tree.Brush.Dispose(); $tree.Bitmap.Dispose()
$water.Brush.Dispose(); $water.Bitmap.Dispose()
$graphics.Dispose(); $canvas.Dispose(); $source.Dispose()

Write-Output "wrote=$([IO.Path]::GetFullPath($OutputPng)) theme=$Theme size=${width}x${height}"
