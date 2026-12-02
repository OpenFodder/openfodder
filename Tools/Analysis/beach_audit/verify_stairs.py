#!/usr/bin/env python3
"""Verify the diagonal_staircase_shore_tile_279 claim against the named coords."""
import struct
import os
import sys
from collections import defaultdict, Counter

W, H = 72, 56
HEADER = 0x60

# From scan.py
SAND_CENTER = {256, 257, 258, 259, 277, 279, 292, 293, 294, 295, 336, 339, 357}
WATER_CENTER_BEACH = {278, 297, 298, 316, 317, 338}
WATER_GROUND = {326, 346}
WATER_CLASS = WATER_CENTER_BEACH | {340, 344, 360, 362, 381, 384} | WATER_GROUND
SAND_CLASS = SAND_CENTER | {256, 257, 258, 259, 324}


def load_map(path):
    with open(path, "rb") as f:
        data = f.read()
    body = data[HEADER:HEADER + W*H*2]
    tiles = []
    for i in range(0, len(body), 2):
        tiles.append(struct.unpack(">H", body[i:i+2])[0])
    return tiles


def at(tiles, x, y):
    if x < 0 or x >= W or y < 0 or y >= H:
        return None
    return tiles[y*W + x]


def neigh3x3(tiles, x, y):
    out = []
    for dy in range(-1, 2):
        row = []
        for dx in range(-1, 2):
            t = at(tiles, x+dx, y+dy)
            row.append(t if t is not None else "--")
        out.append(row)
    return out


def find_stairs(tiles):
    """Diagonal-step shore: same transition tile at (x,y),(x+1,y+1),(x+2,y+2) or with -1 step."""
    sand_water_transition_ids = {258, 259, 277, 279, 293, 294, 295, 336, 339, 357, 278, 338}
    diagonals = []
    for y in range(H-2):
        for x in range(W-2):
            t = tiles[y*W+x]
            if t not in sand_water_transition_ids:
                continue
            if tiles[(y+1)*W+(x+1)] == t and tiles[(y+2)*W+(x+2)] == t:
                diagonals.append((x, y, t, "down-right"))
            if x >= 2 and tiles[(y+1)*W+(x-1)] == t and tiles[(y+2)*W+(x-2)] == t:
                diagonals.append((x, y, t, "down-left"))
    return diagonals


def verify_pair(tiles, x1, y1, x2, y2, label):
    t1 = at(tiles, x1, y1)
    t2 = at(tiles, x2, y2)
    print(f"  {label}: ({x1},{y1})={t1}  ({x2},{y2})={t2}  same={t1==t2}")
    return t1, t2


def report_seed(seed, path):
    print(f"\n=== seed {seed} ({path}) ===")
    if not os.path.exists(path):
        print(f"  MAP NOT FOUND")
        return
    tiles = load_map(path)
    print(f"  Counts: 279={tiles.count(279)} 258={tiles.count(258)} 259={tiles.count(259)} "
          f"293={tiles.count(293)} 294={tiles.count(294)} 295={tiles.count(295)} "
          f"277={tiles.count(277)} 278={tiles.count(278)} 338={tiles.count(338)} "
          f"336={tiles.count(336)} 339={tiles.count(339)} 357={tiles.count(357)}")

    stairs = find_stairs(tiles)
    if stairs:
        print(f"  staircase findings: {len(stairs)}")
        for s in stairs[:30]:
            print(f"    start=({s[0]},{s[1]}) tile={s[2]} dir={s[3]}")
    else:
        print(f"  no diagonal staircases of len>=3")

    # Tile 279 frequency context
    tile279 = [(x, y) for y in range(H) for x in range(W) if tiles[y*W+x] == 279]
    print(f"  279 appears at {len(tile279)} cells")
    if tile279[:8]:
        print(f"  first few 279 coords: {tile279[:8]}")


def report_coords(seed, path, coords):
    """Show 3x3 around each coord and check actual diagonal pattern."""
    print(f"\n--- claim coords for seed {seed} ---")
    if not os.path.exists(path):
        print(f"  MAP NOT FOUND: {path}")
        return
    tiles = load_map(path)
    for (x, y) in coords:
        t = at(tiles, x, y)
        print(f"  ({x},{y}) tile={t}")
        for row in neigh3x3(tiles, x, y):
            print(f"    {row}")


if __name__ == "__main__":
    AUDIT_DIR = os.path.dirname(os.path.abspath(__file__))
    # The claim names seed 300003 with coords (58,27),(57,28),(51,34).
    # And lists seeds 100001, 400004, 500005, 600006, 700007, 1000010.
    seeds = [100001, 300003, 400004, 500005, 600006, 700007, 1000010]
    for s in seeds:
        path = os.path.join(AUDIT_DIR, f"seed_{s}.map")
        report_seed(s, path)

    # Specific coords for 300003
    p = os.path.join(AUDIT_DIR, "seed_300003.map")
    report_coords(300003, p, [(58, 27), (57, 28), (51, 34)])
