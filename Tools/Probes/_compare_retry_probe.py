"""Probe metrics for retry-OFF / retry-ON / shipped-corpus comparison.

Given a CF1 .map (loaded via cf1_loader), compute 6 metrics:
  1. feature_cell_fraction - non-{0,1,20,21,22,33} cells / total
  2. longest_empty_run - longest contiguous H or V run of "boring" cells
  3. distinct_tile_ids - unique tile IDs (& 0x1FF) used
  4. perimeter_water_fraction - water tile fraction along perimeter
  5. longest_land_run_frac - longest contiguous land run / max(W,H)
  6. tree_component_count - 4-connected components of ice tree-art tiles
"""
from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Lib"))
from cf1_loader import load_map  # type: ignore

# Boring cells per spec
BORING = {0, 1, 20, 21, 22, 33}

# Ice tree art tiles (matches Tools/Analysis/scan_ice_tree_defects.py)
ICE_TREE_TILES = {
    152, 153, 154, 155,
    170, 171, 172, 173, 174, 175,
    190, 191, 192, 193, 194, 195, 196, 197, 198, 199,
    210, 211, 212, 213, 214, 215, 216, 217, 218, 219,
    230, 231, 232, 233, 234, 235, 236, 237, 238, 239,
    251, 360, 380,
}

# Ice water tile ids (snow water + cliff face / sea). Use a permissive set:
# tile ids 240-269 are sea/water, 320-339 are deep water, 0/1 are river/water-base.
# For simpler metric we treat: any tile id < 20 as snow ground; we use the BORING
# set as "snow ground", and define water via known water groups. To keep it
# self-contained, define ICE_WATER from inspection of TileGroups.json.
ICE_WATER_TILES = {
    # Open water (sea/river surface) and shore — broad capture
    240, 241, 242, 243, 244, 245, 246, 247, 248, 249,
    260, 261, 262, 263, 264, 265, 266, 267, 268, 269,
    280, 281, 282, 283, 284, 285, 286, 287, 288, 289,
    300, 301, 302, 303, 304, 305, 306, 307, 308, 309,
    320, 321, 322, 323, 324, 325, 326, 327, 328, 329,
    330, 331, 332, 333, 334, 335, 336, 337, 338, 339,
    340, 341, 342, 343, 344, 345, 346, 347, 348, 349,
    350, 351, 352, 353, 354, 355, 356, 357, 358, 359,
}


def metric_feature_fraction(tiles, w, h):
    total = w * h
    feat = 0
    for row in tiles:
        for raw in row:
            t = raw & 0x1FF
            if t not in BORING:
                feat += 1
    return feat / total if total else 0.0


def metric_longest_empty_run(tiles, w, h):
    longest = 0
    # Horizontal
    for y in range(h):
        run = 0
        for x in range(w):
            t = tiles[y][x] & 0x1FF
            if t in BORING:
                run += 1
                if run > longest:
                    longest = run
            else:
                run = 0
    # Vertical
    for x in range(w):
        run = 0
        for y in range(h):
            t = tiles[y][x] & 0x1FF
            if t in BORING:
                run += 1
                if run > longest:
                    longest = run
            else:
                run = 0
    return longest


def metric_distinct_tile_ids(tiles, w, h):
    seen = set()
    for row in tiles:
        for raw in row:
            seen.add(raw & 0x1FF)
    return len(seen)


def metric_perimeter_water_fraction(tiles, w, h):
    perim = []
    for x in range(w):
        perim.append(tiles[0][x] & 0x1FF)
        perim.append(tiles[h - 1][x] & 0x1FF)
    for y in range(1, h - 1):
        perim.append(tiles[y][0] & 0x1FF)
        perim.append(tiles[y][w - 1] & 0x1FF)
    if not perim:
        return 0.0
    water = sum(1 for t in perim if t in ICE_WATER_TILES)
    return water / len(perim)


def metric_longest_land_run_frac(tiles, w, h):
    """Longest contiguous land (non-water) run / max(W, H)."""
    longest = 0
    for y in range(h):
        run = 0
        for x in range(w):
            t = tiles[y][x] & 0x1FF
            if t not in ICE_WATER_TILES:
                run += 1
                if run > longest:
                    longest = run
            else:
                run = 0
    for x in range(w):
        run = 0
        for y in range(h):
            t = tiles[y][x] & 0x1FF
            if t not in ICE_WATER_TILES:
                run += 1
                if run > longest:
                    longest = run
            else:
                run = 0
    return longest / max(w, h) if max(w, h) else 0.0


def metric_tree_component_count(tiles, w, h):
    visited = [[False] * w for _ in range(h)]
    comps = 0
    for sy in range(h):
        for sx in range(w):
            if visited[sy][sx]:
                continue
            t = tiles[sy][sx] & 0x1FF
            if t not in ICE_TREE_TILES:
                visited[sy][sx] = True
                continue
            stack = [(sx, sy)]
            visited[sy][sx] = True
            while stack:
                x, y = stack.pop()
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < w and 0 <= ny < h and not visited[ny][nx]:
                        if (tiles[ny][nx] & 0x1FF) in ICE_TREE_TILES:
                            visited[ny][nx] = True
                            stack.append((nx, ny))
            comps += 1
    return comps


def all_metrics(map_path: Path):
    world = load_map(map_path)
    if world is None:
        return None
    tiles = world["tiles"]
    w = world["width"]
    h = world["height"]
    return {
        "feature_cell_fraction": metric_feature_fraction(tiles, w, h),
        "longest_empty_run": metric_longest_empty_run(tiles, w, h),
        "distinct_tile_ids": metric_distinct_tile_ids(tiles, w, h),
        "perimeter_water_fraction": metric_perimeter_water_fraction(tiles, w, h),
        "longest_land_run_frac": metric_longest_land_run_frac(tiles, w, h),
        "tree_component_count": metric_tree_component_count(tiles, w, h),
        "width": w,
        "height": h,
    }


def median(xs):
    if not xs:
        return None
    return statistics.median(xs)


def shipped_ice_baseline(repo: Path):
    data_dir = repo / "Run" / "Data" / "Amiga"
    excluded = {"mapm21"}
    rows = []
    for path in sorted(data_dir.glob("mapm*.map")):
        stem = path.stem
        if stem in excluded:
            continue
        world = load_map(path)
        if world is None or world["prefix"] != "ice":
            continue
        rows.append({"map": stem, **all_metrics(path)})
    return rows


def aggregate(rows):
    keys = ["feature_cell_fraction", "longest_empty_run", "distinct_tile_ids",
            "perimeter_water_fraction", "longest_land_run_frac", "tree_component_count"]
    return {k: median([r[k] for r in rows]) for k in keys}


if __name__ == "__main__":
    repo = Path(__file__).resolve().parents[2]
    if len(sys.argv) >= 2 and sys.argv[1] == "--shipped":
        rows = shipped_ice_baseline(repo)
        print(json.dumps({"shipped": rows, "medians": aggregate(rows)}, indent=2))
    elif len(sys.argv) >= 2:
        print(json.dumps(all_metrics(Path(sys.argv[1])), indent=2))
    else:
        print("Usage: probe.py [--shipped | <map.map>]")
