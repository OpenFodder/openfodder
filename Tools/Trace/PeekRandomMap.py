"""Read Run/random.map and print tile ids around user-reported coordinates,
plus a small ASCII rendering of the surrounding region using the IceTileEdges
classification (S/I/e/W/.) at the centre of each tile.

The .map format is a small header followed by little-endian uint16 tile ids
in row-major order (y outer, x inner) by convention. We auto-detect the
header size from total file size assuming a square map at known dimensions.
"""
import json
import os
import sys
import struct

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, '..', '..'))
MAP_PATH = os.path.join(ROOT, 'Run', 'random.map')
EDGES_JS = os.path.join(ROOT, 'Run', 'Scripts', 'MapGen', 'Terrain',
                        'Smoothing', 'Data', 'IceTileEdges.js')


def parse_edges():
    """Crude parser: pull center class for each tile from IceTileEdges.js."""
    centers = {}
    primary = {}
    role = {}
    with open(EDGES_JS, 'r', encoding='utf-8') as f:
        for line in f:
            s = line.strip()
            if not s.startswith('"'):
                continue
            # "100": { center: "deep", primary: "deep", role: "variant", ...
            try:
                tid = int(s.split('"')[1])
            except Exception:
                continue
            for key, store in (('center', centers), ('primary', primary), ('role', role)):
                tok = ' ' + key + ': "'
                idx = s.find(tok)
                if idx < 0:
                    continue
                idx += len(tok)
                end = s.find('"', idx)
                store[tid] = s[idx:end]
    return centers, primary, role


GLYPH = {'snow': 'S', 'ice': 'I', 'shallow': 'e', 'deep': 'W',
         'other': '.'}


def main():
    with open(MAP_PATH, 'rb') as f:
        data = f.read()

    # Header layout: try W=H=96 with 96-byte header (file is 18528 bytes; 96*96*2 = 18432; so header = 96).
    W = H = 96
    header = len(data) - W * H * 2
    if header < 0:
        print(f"Unexpected file size {len(data)}")
        return
    print(f"file={MAP_PATH} size={len(data)} header={header} W={W} H={H}")

    print("First 16 header bytes (hex):")
    print("  " + ' '.join(f"{b:02X}" for b in data[:min(16, header)]))

    tiles = [[0] * H for _ in range(W)]
    body = data[header:]
    # Random.map stores tile ids as big-endian uint16 (matches
    # Tools/RegenerateRandomMap.ps1 which writes byte0=hi, byte1=lo).
    for y in range(H):
        for x in range(W):
            off = (y * W + x) * 2
            tiles[x][y] = (body[off] << 8) | body[off + 1]

    centers, primary, role = parse_edges()

    def cls(tid):
        c = centers.get(tid, '?')
        p = primary.get(tid, '?')
        r = role.get(tid, '?')
        return f"{c}/{r}"

    def glyph(tid):
        c = centers.get(tid, 'other')
        return GLYPH.get(c, '?')

    reported = [(24, 12), (24, 13), (25, 12), (26, 12),
                (23, 19), (24, 19), (24, 18),
                (21, 4), (21, 5), (21, 6), (21, 7), (21, 8)]

    print()
    print("=== User-reported cells (random.map tile ids) ===")
    for x, y in reported:
        tid = tiles[x][y]
        print(f"  ({x:2d},{y:2d}) tile={tid:4d}  class={cls(tid)}  glyph={glyph(tid)}")

    def dump_window(x0, x1, y0, y1, label):
        print()
        print(f"=== {label}: tile-class glyphs (S=snow I=ice e=shallow W=deep) ===")
        hdr = "       "
        for x in range(x0, x1 + 1):
            hdr += str(x // 10) if x % 10 == 0 else " "
        print(hdr)
        hdr = "       "
        for x in range(x0, x1 + 1):
            hdr += str(x % 10)
        print(hdr)
        for y in range(y0, y1 + 1):
            line = f"  y={y:2d} "
            for x in range(x0, x1 + 1):
                line += glyph(tiles[x][y])
            print(line)

    dump_window(10, 35, 0, 25, "Window x=10..35 y=0..25 (covers (24,12) etc.)")
    dump_window(15, 35, 12, 30, "Window x=15..35 y=12..30 (covers (24,18-19) etc.)")
    dump_window(0, 30, 10, 35, "SWAP test: x=0..30 y=10..35 (in case coords are (row,col))")


if __name__ == '__main__':
    main()
