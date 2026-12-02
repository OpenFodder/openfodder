#!/usr/bin/env python3
"""Scan beach .map files for visual artifacts."""
import struct
import os
import json
import sys
from collections import defaultdict

W, H = 72, 56
HEADER = 0x60
AUDIT_DIR = os.path.dirname(os.path.abspath(__file__))

# ---- Tile classes for jun_sub1 / grammar_beach ----

# Sand-center tiles (sub1.beach.byCenter.sand)
SAND_CENTER = {256, 257, 258, 259, 277, 279, 292, 293, 294, 295, 336, 339, 357}
# Darkgrass-center beach edge tiles (sub1.beach.byCenter.darkgrass)
DARKGRASS_CENTER_BEACH = {252, 255, 272, 275, 276, 335, 337, 355, 356}
# Water-center beach (sub1.beach.byCenter.water)
WATER_CENTER_BEACH = {278, 297, 298, 316, 317, 338}

# Quicksand
QUICKSAND_TILES = {107, 146, 147, 148, 166, 167, 187, 208, 227}
QUICKSAND_DARKGRASS_TILES = {168, 186, 188, 206, 207, 226}

# River-feature tiles (river.byCenter)
RIVER_DARKGRASS = {240,241,242,243,244,260,261,262,263,264,280,281,282,283,284,
                   300,301,302,303,304,320,321,322,323,341,342,343,361,364,380,382}
RIVER_WATER = {340, 344, 360, 362, 381, 384}

# CF1 jungle palette (per TileCatalog.Jungle.palette)
GRASS_TILES = {123, 124}
PATH_TILES = {0, 20, 40}
WATER_GROUND = {326, 346}      # river/pond ground water
TREE_BASE = {1, 2}
RIVERBANK_TILES = {107, 167}
BEACH_PALETTE_INTERIORS = {256, 257, 258, 259, 324}
DECOR_TILES = {50, 51, 58, 70, 71, 74}

# Tree-canopy tile IDs emitted by bm_cf1_jungle_tree (extracted from JungleData.js):
TREE_CANOPY = {1, 2, 3, 4, 21, 22, 23, 24, 25, 35, 41, 42, 43, 44, 45, 46,
               61, 62, 63, 65, 66, 83, 85, 86, 100, 102, 104, 120, 121, 122,
               141, 142, 144, 145, 163, 183, 184, 202, 203, 204, 222, 223, 224}

# Tree shadows / edge tiles emitted next to trees (from light/grass bitmasks 47, 48, 49, 67-69, 127-128, 165, 185, 205, 209, 210, 225, 228-229, ...)
LIGHT_TO_DARK_GRASS_TILES = {47, 48, 49, 67, 68, 69, 127, 128, 165, 185,
                             205, 209, 210, 225, 228, 229}

# Plain solid grass / path
GRASS_PLAIN = GRASS_TILES | PATH_TILES

# Class sets
WATER_CLASS = WATER_CENTER_BEACH | RIVER_WATER | WATER_GROUND
SAND_CLASS = SAND_CENTER | BEACH_PALETTE_INTERIORS
DARKGRASS_CLASS = (GRASS_TILES | PATH_TILES | DARKGRASS_CENTER_BEACH |
                   QUICKSAND_DARKGRASS_TILES | RIVER_DARKGRASS |
                   LIGHT_TO_DARK_GRASS_TILES)
TREE_CLASS = TREE_CANOPY | TREE_BASE


def cls(t):
    if t in WATER_CLASS:
        return "water"
    if t in SAND_CLASS:
        return "sand"
    if t in QUICKSAND_TILES:
        return "quicksand"
    if t in TREE_CLASS:
        return "tree"
    if t in DARKGRASS_CLASS:
        return "darkgrass"
    if t in DECOR_TILES:
        return "decor"
    return f"other({t})"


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


def scan_seed(path):
    tiles = load_map(path)
    findings = {}

    # 1) Plain-water vs plain-grass directly cardinal (no shore tile between)
    plain_water_grass_seams = []
    sand_to_water_no_transition = []
    grass_to_sand_no_transition = []
    tree_to_water = []
    tree_to_sand = []
    grass_water_no_shore = []  # general: any darkgrass-class adjacent to any plain water-ground (326/346)

    for y in range(H):
        for x in range(W):
            t = tiles[y*W+x]
            for dx, dy in ((1,0),(0,1)):
                nx, ny = x+dx, y+dy
                if nx >= W or ny >= H: continue
                n = tiles[ny*W+nx]

                # Plain interior water adjacent to plain interior grass: missing transition
                if (t in WATER_GROUND and n in GRASS_PLAIN) or (n in WATER_GROUND and t in GRASS_PLAIN):
                    plain_water_grass_seams.append((x, y, nx, ny, t, n))
                # Plain interior sand-center adjacent to plain interior water
                if (t in {256,257,324} and n in WATER_GROUND) or (n in {256,257,324} and t in WATER_GROUND):
                    sand_to_water_no_transition.append((x,y,nx,ny,t,n))
                # Plain grass tile adjacent to plain interior sand (should have a darkgrass<->sand transition tile in between)
                if (t in GRASS_PLAIN and n in {256,257,324}) or (n in GRASS_PLAIN and t in {256,257,324}):
                    grass_to_sand_no_transition.append((x,y,nx,ny,t,n))
                # Tree canopy directly adjacent to water (any water class)
                if (t in TREE_CLASS and cls(n) == "water") or (n in TREE_CLASS and cls(t) == "water"):
                    tree_to_water.append((x,y,nx,ny,t,n))
                # Tree canopy directly adjacent to sand interior — no transition
                if (t in TREE_CLASS and n in {256,257,324}) or (n in TREE_CLASS and t in {256,257,324}):
                    tree_to_sand.append((x,y,nx,ny,t,n))

    findings["plain_water_grass_seams"] = plain_water_grass_seams
    findings["sand_to_water_no_transition"] = sand_to_water_no_transition
    findings["grass_to_sand_no_transition"] = grass_to_sand_no_transition
    findings["tree_to_water"] = tree_to_water
    findings["tree_to_sand"] = tree_to_sand

    # 2) Repeating cycles of same transition tile-id along an edge, length >= 6
    transition_ids = (DARKGRASS_CENTER_BEACH | SAND_CENTER | WATER_CENTER_BEACH |
                      RIVER_DARKGRASS | RIVER_WATER) - {256, 257, 324, 297, 298, 316, 317}
    long_repeat_runs = []
    for y in range(H):
        run_id, run_start, run_len = None, 0, 0
        for x in range(W+1):
            t = tiles[y*W+x] if x < W else None
            if t == run_id:
                run_len += 1
            else:
                if run_id in transition_ids and run_len >= 6:
                    long_repeat_runs.append(("horiz", run_start, y, run_len, run_id))
                run_id = t; run_start = x; run_len = 1
    for x in range(W):
        run_id, run_start, run_len = None, 0, 0
        for y in range(H+1):
            t = tiles[y*W+x] if y < H else None
            if t == run_id:
                run_len += 1
            else:
                if run_id in transition_ids and run_len >= 6:
                    long_repeat_runs.append(("vert", x, run_start, run_len, run_id))
                run_id = t; run_start = x; run_len = 1
    findings["long_repeat_runs"] = long_repeat_runs

    # 3) Diagonal-step shore: same sand-water transition tile id at (x,y), (x+1,y+1), (x+2,y+2), or down-and-left.
    sand_water_transition_ids = {258, 259, 277, 279, 293, 294, 295, 336, 339, 357, 278, 338}
    diagonal_staircases = []
    for y in range(H-2):
        for x in range(W-2):
            t = tiles[y*W+x]
            if t not in sand_water_transition_ids: continue
            if tiles[(y+1)*W+(x+1)] == t and tiles[(y+2)*W+(x+2)] == t:
                diagonal_staircases.append((x, y, t, "+1+1"))
            if x >= 2 and tiles[(y+1)*W+(x-1)] == t and tiles[(y+2)*W+(x-2)] == t:
                diagonal_staircases.append((x, y, t, "+1-1"))
    findings["diagonal_staircases"] = diagonal_staircases

    # 4) Map-boundary anomalies. Scan rows y=0 and y=H-1, cols x=0 and x=W-1.
    boundary_oddities = []
    # An "edge tile" should be self-consistent: a tile centered "darkgrass" implies
    # neighbours on the out-of-bounds side aren't important; but a sand-water edge tile
    # that requires water on the off-map side may render fine (it's a literal beach edge).
    # We're looking for: solitary sand at the edge isolated by grass cells, or repeated
    # transition runs along the literal boundary.
    for x in range(W):
        for yb in (0, H-1):
            t = tiles[yb*W+x]
            tc = cls(t)
            if t in SAND_CENTER and 0 < x < W-1:
                left = cls(tiles[yb*W+(x-1)])
                right = cls(tiles[yb*W+(x+1)])
                if left == "darkgrass" and right == "darkgrass":
                    boundary_oddities.append(("sand_island_edge", x, yb, t))
            # also flag tree-base on the map edge (rare: trees should not stamp at edges)
            if t in TREE_CLASS:
                boundary_oddities.append(("tree_on_edge", x, yb, t))
    findings["boundary_oddities"] = boundary_oddities

    # 5) Class-mismatch general scan: any cardinal pair (water,*) where * is darkgrass-class
    # (NOT a sub1 transition tile) — i.e. dirty water/grass seams missing a beach edge.
    dirty_water_grass = []
    for y in range(H):
        for x in range(W):
            t = tiles[y*W+x]
            tc = cls(t)
            if tc != "water": continue
            for dx, dy in ((1,0),(-1,0),(0,1),(0,-1)):
                nx, ny = x+dx, y+dy
                if nx<0 or ny<0 or nx>=W or ny>=H: continue
                n = tiles[ny*W+nx]
                # darkgrass that isn't a known shore/river/swamp transition tile
                if cls(n) == "darkgrass" and n in GRASS_PLAIN and t in WATER_GROUND:
                    # both are interior fills — this is the same as plain_water_grass_seam already; skip duplicate
                    continue
                # tree directly cardinal to a water-center beach tile (other than the tile that explicitly anchors it)
                # Already counted above.
            # (Nothing more here — the seam types we care about are above)

    # 6) Long horizontal/vertical edges (sand strips) repeating same tile id - cycle detection >=8
    cycle_runs = []
    for y in range(H):
        i = 0
        while i + 8 <= W:
            window = tiles[y*W+i : y*W+i+8]
            if len(set(window)) == 1 and window[0] in transition_ids:
                cycle_runs.append(("h", i, y, 8, window[0]))
                i += 4
            else:
                i += 1
    findings["cycle_runs_8plus"] = cycle_runs

    # 7) Quicksand count — grammar_beach has AllowQuicksandBeachAnchors=false
    findings["quicksand_count"] = sum(1 for t in tiles if t in QUICKSAND_TILES)

    # 8) Class summary
    summary = defaultdict(int)
    for t in tiles:
        summary[cls(t)] += 1
    findings["class_summary"] = dict(summary)

    # 9) Surface anomalies: tiles in the "other(...)" bucket (not in any class)
    unknown = defaultdict(int)
    for t in tiles:
        c = cls(t)
        if c.startswith("other("):
            unknown[t] += 1
    findings["unknown_tile_ids"] = dict(unknown)

    return findings


if __name__ == "__main__":
    seeds = [100001, 200002, 300003, 400004, 500005, 600006, 700007, 800008, 900009, 1000010]
    summary = {}
    for s in seeds:
        path = os.path.join(AUDIT_DIR, f"seed_{s}.map")
        if not os.path.exists(path):
            continue
        f = scan_seed(path)
        # squash list samples
        out = {}
        for k, v in f.items():
            if isinstance(v, list):
                out[k + "_count"] = len(v)
                if v:
                    out[k + "_samples"] = v[:6]
            else:
                out[k] = v
        summary[s] = out
    print(json.dumps(summary, indent=2, default=str))
