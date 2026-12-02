"""Build a per-pixel edge table for jungle grass tiles.

Companion to Tools/BuildJungleEdgeTable.py but for the SUB-0 grass set
(Terrain.Jungle.Sub0.Grass — see Run/Scripts/Common/Terrain.js). Grass tiles
all live in JUNBASE.BLK so we don't need SUB atlases here.

For every tile in GRASS_SUB0:
  1. Decode 16x16 pixels from JUNBASE.BLK + junbase.pal.
  2. Classify each pixel via the grass-aware glyph map (CLASS_FOR_INDEX).
     The grass green ramp 1..5 is split into five separate classes so the
     smoother can distinguish a light-grass edge from a dark-grass edge.
  3. Extract 4 edge strips of 16 chars each (N=row 0, E=col 15, S=row 15,
     W=col 0).
  4. Compute centre class via majority of inner 8x8 (rows 4-11, cols 4-11).
  5. Compute edge profile triples (leftClass, rightClass, transitionIndex).
  6. Compute Rec. 709 luminance (whole-tile and per-edge) for the future
     bias-picker — keeps the data we already had alongside the edge info.

Output:
  - Documentation/JungleGrassEdgeTable.txt
  - Run/Scripts/MapGen/Terrain/Smoothing/Data/JungleGrassEdges.js

Edge alphabet:
    L = grass shade 1 (#AB2 lightest)
    l = grass shade 2 (#781)
    m = grass shade 3 (#560)
    g = grass shade 4 (#340)
    G = grass shade 5 (#120 darkest)
    S = sand (idx 6/7/8)
    W = water (idx 9)
    Q = quicksand (idx 10..13)
    . = other / black
"""
from __future__ import annotations

import json
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, '..', 'Lib')))
import dernc  # noqa: E402

DATA_DIR = os.path.normpath(os.path.join(HERE, '..', '..', 'Run', 'Data', 'Amiga'))
DOC_DIR = os.path.normpath(os.path.join(HERE, '..', '..', 'Documentation'))
JS_OUT = os.path.normpath(os.path.join(
    HERE, '..', '..', 'Run', 'Scripts', 'MapGen', 'Terrain', 'Smoothing', 'Data',
    'JungleGrassEdges.js'))
TXT_OUT = os.path.join(DOC_DIR, 'JungleGrassEdgeTable.txt')

# Source of truth: Run/Scripts/Common/Terrain.js Jungle.Sub0.Grass.
GRASS_SUB0 = [
    0, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 18, 19, 20, 28, 29, 38, 40,
    47, 48, 49, 59, 67, 68, 69, 78, 87, 108, 123, 124, 127, 128, 165, 185,
    205, 209, 210, 225, 228, 229,
]

# Per-pixel classification. Five-tier grass ramp keeps shade granularity so
# the smoother can pick variants whose seam shade matches the neighbour.
CLASS_FOR_INDEX = {
    1: 'g1', 2: 'g2', 3: 'g3', 4: 'g4', 5: 'g5',
    6: 'sand', 7: 'sand', 8: 'sand',
    9: 'water',
    10: 'quicksand', 11: 'quicksand', 12: 'quicksand', 13: 'quicksand',
}
GLYPH_FOR_CLASS = {
    'g1': 'L', 'g2': 'l', 'g3': 'm', 'g4': 'g', 'g5': 'G',
    'sand': 'S', 'water': 'W', 'quicksand': 'Q',
    'other': '.',
}
CLASS_ORDER = [
    'g1', 'g2', 'g3', 'g4', 'g5',
    'sand', 'water', 'quicksand', 'other',
]


def load_blk(path):
    with open(path, 'rb') as f:
        return dernc.unpack(f.read())


def tile_pixels(blk, tid):
    base = tid * 128
    rows = [[0] * 16 for _ in range(16)]
    for plane in range(4):
        for row in range(16):
            off = base + plane * 32 + row * 2
            word = (blk[off] << 8) | blk[off + 1]
            for x in range(16):
                bit = (word >> (15 - x)) & 1
                if bit:
                    rows[row][x] |= (1 << plane)
    return rows


def load_palette(path):
    with open(path, 'rb') as f:
        data = f.read()
    rgb = []
    for i in range(16):
        word = (data[i * 2] << 8) | data[i * 2 + 1]
        r4 = (word >> 8) & 0xF
        g4 = (word >> 4) & 0xF
        b4 = word & 0xF
        rgb.append((r4 * 0x11, g4 * 0x11, b4 * 0x11))
    return rgb


def luminance(rgb):
    r, g, b = rgb
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def classify_grid(pixels):
    return [[CLASS_FOR_INDEX.get(pixels[r][c], 'other') for c in range(16)] for r in range(16)]


def luminance_grid(pixels, palette):
    return [[luminance(palette[pixels[r][c]]) for c in range(16)] for r in range(16)]


def edge_strip(grid, edge):
    if edge == 'N':
        return [grid[0][c] for c in range(16)]
    if edge == 'S':
        return [grid[15][c] for c in range(16)]
    if edge == 'W':
        return [grid[r][0] for r in range(16)]
    if edge == 'E':
        return [grid[r][15] for r in range(16)]
    raise ValueError(edge)


def strip_to_string(strip):
    return ''.join(GLYPH_FOR_CLASS[c] for c in strip)


def majority_class(items, ignore_other=True):
    c = Counter(items)
    if ignore_other:
        c.pop('other', None)
    if not c:
        return 'other'
    best = None
    best_n = -1
    for cls in CLASS_ORDER:
        n = c.get(cls, 0)
        if n > best_n:
            best = cls
            best_n = n
    return best


def edge_profile(strip):
    left = majority_class(strip[0:4], ignore_other=True)
    right = majority_class(strip[12:16], ignore_other=True)
    ti = 16
    for i, c in enumerate(strip):
        if c == left or c == 'other':
            continue
        ti = i
        break
    return [left, right, ti]


def center_class(grid):
    inner = []
    for r in range(4, 12):
        for c in range(4, 12):
            inner.append(grid[r][c])
    return majority_class(inner, ignore_other=True)


def mean(values):
    if not values:
        return 0.0
    return sum(values) / len(values)


def round1(value):
    return round(value, 1)


def luminance_metrics(lgrid):
    full = [lgrid[r][c] for r in range(16) for c in range(16)]
    top = lgrid[0][:]
    bottom = lgrid[15][:]
    left = [lgrid[r][0] for r in range(16)]
    right = [lgrid[r][15] for r in range(16)]
    return {
        'mean': round1(mean(full)),
        'N': round1(mean(top)),
        'E': round1(mean(right)),
        'S': round1(mean(bottom)),
        'W': round1(mean(left)),
    }


def build():
    blk = load_blk(os.path.join(DATA_DIR, 'JUNBASE.BLK'))
    palette = load_palette(os.path.join(DATA_DIR, 'junbase.pal'))
    base_n = len(blk) // 128

    tiles = {}
    by_center = {cls: [] for cls in CLASS_ORDER}

    for tid in GRASS_SUB0:
        if tid >= base_n:
            print(f'  skip tile {tid}: out of range (BLK has {base_n} tiles)')
            continue
        pixels = tile_pixels(blk, tid)
        cgrid = classify_grid(pixels)
        lgrid = luminance_grid(pixels, palette)
        edges = {}
        profiles = {}
        for edge in ('N', 'E', 'S', 'W'):
            strip = edge_strip(cgrid, edge)
            edges[edge] = strip_to_string(strip)
            profiles[edge] = edge_profile(strip)
        cc = center_class(cgrid)
        tiles[tid] = {
            'center': cc,
            'edges': edges,
            'edgeProfile': profiles,
            'luminance': luminance_metrics(lgrid),
        }
        by_center.setdefault(cc, []).append(tid)

    return tiles, by_center


def emit_js(tiles, by_center):
    lines = []
    lines.append('var MapGen = MapGen || {};')
    lines.append('MapGen.Terrain = MapGen.Terrain || {};')
    lines.append('MapGen.Terrain.Smoothing = MapGen.Terrain.Smoothing || {};')
    lines.append('')
    lines.append('// Auto-generated by Tools/BuildJungleGrassEdgeTable.py - DO NOT EDIT.')
    lines.append('// Per-pixel edge data for jungle grass tiles (Sub0 atlas, JUNBASE).')
    lines.append('// Edge alphabet:')
    lines.append('//   L=g1 lightest  l=g2  m=g3  g=g4  G=g5 darkest')
    lines.append('//   S=sand  W=water  Q=quicksand  .=other')
    lines.append('// Indexed left-to-right (W=col0 -> E=col15 along N/S; N=row0 -> S=row15 along E/W).')
    lines.append('// Luminance: Rec. 709 Y = 0.2126R + 0.7152G + 0.0722B (0..255).')
    lines.append('')
    lines.append('MapGen.Terrain.Smoothing.JungleGrassEdges = {')
    lines.append('    tiles: {')
    tids = sorted(tiles.keys())
    for ti, tid in enumerate(tids):
        rec = tiles[tid]
        e = rec['edges']
        p = rec['edgeProfile']
        l = rec['luminance']
        sep = ',' if ti + 1 < len(tids) else ''
        line = (
            f'        "{tid}": {{ '
            f'center: "{rec["center"]}", '
            f'edges: {{ '
            f'N: "{e["N"]}", E: "{e["E"]}", S: "{e["S"]}", W: "{e["W"]}" '
            f'}}, '
            f'edgeProfile: {{ '
            f'N: {json.dumps(p["N"])}, E: {json.dumps(p["E"])}, '
            f'S: {json.dumps(p["S"])}, W: {json.dumps(p["W"])} '
            f'}}, '
            f'luminance: {{ mean: {l["mean"]}, N: {l["N"]}, E: {l["E"]}, '
            f'S: {l["S"]}, W: {l["W"]} }} '
            f'}}{sep}'
        )
        lines.append(line)
    lines.append('    },')
    lines.append('    byCenter: {')
    keys = [k for k in CLASS_ORDER if by_center.get(k)]
    for ki, k in enumerate(keys):
        ids = ', '.join(str(t) for t in by_center[k])
        ksep = ',' if ki + 1 < len(keys) else ''
        lines.append(f'        {k}: [{ids}]{ksep}')
    lines.append('    }')
    lines.append('};')
    lines.append('')
    return '\n'.join(lines)


def emit_txt(tiles, by_center):
    out = []
    out.append('# Jungle grass tile edge table (generated)')
    out.append('# Edge alphabet:')
    out.append('#   L=g1 lightest  l=g2  m=g3  g=g4  G=g5 darkest')
    out.append('#   S=sand  W=water  Q=quicksand  .=other')
    out.append('# Tiles from Sub0/JUNBASE; luminance is Rec. 709 (0..255).')
    out.append('')
    out.append(f'## tiles  (count={len(tiles)})')
    for tid in sorted(tiles.keys()):
        rec = tiles[tid]
        e = rec['edges']
        p = rec['edgeProfile']
        l = rec['luminance']
        out.append(
            f'tile {tid:4d}  center={rec["center"]:<6}  '
            f'N="{e["N"]}"  E="{e["E"]}"  S="{e["S"]}"  W="{e["W"]}"'
        )
        out.append(
            f'            profile  '
            f'N={p["N"]}  E={p["E"]}  S={p["S"]}  W={p["W"]}'
        )
        out.append(
            f'            lum      '
            f'mean={l["mean"]}  N={l["N"]}  E={l["E"]}  S={l["S"]}  W={l["W"]}'
        )
    out.append('')
    out.append('## byCenter')
    for cls in CLASS_ORDER:
        ids = by_center.get(cls, [])
        if not ids:
            continue
        out.append(f'  {cls:<10} ({len(ids)})  {ids}')
    out.append('')
    return '\n'.join(out) + '\n'


def main():
    print('Building jungle grass edge table...')
    tiles, by_center = build()

    os.makedirs(DOC_DIR, exist_ok=True)
    os.makedirs(os.path.dirname(JS_OUT), exist_ok=True)

    with open(JS_OUT, 'w', encoding='utf-8') as f:
        f.write(emit_js(tiles, by_center))
    print(f'  wrote {JS_OUT} ({len(tiles)} tiles)')

    with open(TXT_OUT, 'w', encoding='utf-8') as f:
        f.write(emit_txt(tiles, by_center))
    print(f'  wrote {TXT_OUT}')

    print('  byCenter:')
    for cls in CLASS_ORDER:
        n = len(by_center.get(cls, []))
        if n:
            print(f'    {cls}={n}')


if __name__ == '__main__':
    main()
