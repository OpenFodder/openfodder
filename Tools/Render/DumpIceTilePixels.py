"""Dump 16x16 pixel content for specified ice tiles.

For each tile id given on the command line, prints:
  - Raw pixel-class grid (S=snow, I=ice, e=shallow, W=deep, .=other)
  - Class counts (raw and per connected-component)
  - HIT entry value
  - Whether `full_shallow_deep_class` would normalize edges
  - Whether the tile passes the COMPONENT_THRESHOLD=8 connected-region test
    for ice/shallow/snow features

Used to verify the IceTileEdges.js classification matches what's actually
in the atlas, in particular for tiles classified as deep/variant which are
expected to render as pure deep water.
"""
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, '..', 'Lib')))
import dernc

DATA_DIR = os.path.normpath(os.path.join(HERE, '..', '..', 'Run', 'Data', 'Amiga'))

CLASS_FOR_INDEX = {1: 'snow', 2: 'ice', 7: 'shallow', 8: 'deep'}
GLYPH_FOR_CLASS = {'snow': 'S', 'ice': 'I', 'shallow': 'e', 'deep': 'W', 'other': '.'}

TERRAIN_SHALLOW_WATER = 5
TERRAIN_DEEP_WATER = 6
FULL_WATER_CLASS_FOR_TERRAIN = {
    TERRAIN_SHALLOW_WATER: 'shallow',
    TERRAIN_DEEP_WATER: 'deep',
}


def load_blk(path):
    with open(path, 'rb') as f:
        return dernc.unpack(f.read())


def load_raw(path):
    with open(path, 'rb') as f:
        return f.read()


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


def classify_pixel(idx):
    return CLASS_FOR_INDEX.get(idx, 'other')


def full_shallow_deep_class(hit_value):
    dual = (hit_value & 0x8000) != 0
    primary = hit_value & 0x0F
    secondary = (hit_value >> 4) & 0x0F
    if primary not in FULL_WATER_CLASS_FOR_TERRAIN:
        return None
    if not dual:
        return FULL_WATER_CLASS_FOR_TERRAIN[primary]
    if primary == secondary:
        return FULL_WATER_CLASS_FOR_TERRAIN[primary]
    return None


def max_connected_component(grid, target):
    visited = [[False] * 16 for _ in range(16)]
    best = 0
    for r in range(16):
        for c in range(16):
            if visited[r][c] or grid[r][c] != target:
                continue
            stack = [(r, c)]
            size = 0
            while stack:
                rr, cc = stack.pop()
                if rr < 0 or rr >= 16 or cc < 0 or cc >= 16:
                    continue
                if visited[rr][cc] or grid[rr][cc] != target:
                    continue
                visited[rr][cc] = True
                size += 1
                stack.extend([(rr + 1, cc), (rr - 1, cc),
                              (rr, cc + 1), (rr, cc - 1)])
            if size > best:
                best = size
    return best


def main():
    base = load_blk(os.path.join(DATA_DIR, 'ICEBASE.BLK'))
    sub = load_blk(os.path.join(DATA_DIR, 'ICESUB0.BLK'))
    hit_base = load_raw(os.path.join(DATA_DIR, 'icebase.hit'))
    hit_sub = load_raw(os.path.join(DATA_DIR, 'icesub0.hit'))
    base_n = len(base) // 128

    def pixels_for(tid):
        if tid < base_n:
            return tile_pixels(base, tid)
        return tile_pixels(sub, tid - base_n)

    def hit_for(tid):
        if tid < base_n:
            off = tid * 2
            return (hit_base[off] << 8) | hit_base[off + 1]
        off = (tid - base_n) * 2
        return (hit_sub[off] << 8) | hit_sub[off + 1]

    targets = [int(a) for a in sys.argv[1:]] or [100, 101, 102, 111, 119]

    for tid in targets:
        pixels = pixels_for(tid)
        grid = [[classify_pixel(pixels[r][c]) for c in range(16)] for r in range(16)]
        hit = hit_for(tid)
        full = full_shallow_deep_class(hit)

        print(f"=== tile {tid} ===")
        print(f"  HIT=0x{hit:04X}  primary_nibble=0x{hit & 0x0F:X}  "
              f"sec_nibble=0x{(hit >> 4) & 0x0F:X}  "
              f"DUAL={'yes' if (hit & 0x8000) else 'no'}  "
              f"full_water_class={full}")
        print(f"  raw palette indices (top-left first):")
        for r in range(16):
            line = "    "
            for c in range(16):
                idx = pixels[r][c]
                line += f"{idx:2d} "
            print(line)
        print(f"  classified grid (S=snow I=ice e=shallow W=deep .=other):")
        for r in range(16):
            print("    " + "".join(GLYPH_FOR_CLASS[grid[r][c]] for c in range(16)))

        counts = Counter()
        for r in range(16):
            for c in range(16):
                counts[grid[r][c]] += 1
        print(f"  pixel counts: {dict(counts)}")

        for cls in ('snow', 'ice', 'shallow'):
            mcc = max_connected_component(grid, cls)
            n = counts.get(cls, 0)
            flag = "FEATURE" if mcc >= 8 else ("trace" if n > 0 else "absent")
            print(f"  {cls:8s}: total={n:3d}  max_component={mcc:3d}  -> {flag}")
        print()


if __name__ == '__main__':
    main()
