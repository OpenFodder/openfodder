"""Scan SHIPPED ice maps for the 4 tree-shape defect patterns.

Patterns:
  A: lone tree on a tiny land patch surrounded by water (singleton in water)
  B: 1-wide vertical tree column appendage attached to a wider forest mass
  C: 1-wide tree column at right map edge x=W-1
  D: top row of forest blob at y=0 or near top
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Lib"))
from cf1_loader import load_map  # type: ignore

TREE_TILES = {152, 153, 154, 155,
              170, 171, 172, 173, 174, 175,
              190, 191, 192, 193, 194, 195, 196, 197, 198, 199,
              210, 211, 212, 213, 214, 215, 216, 217, 218, 219,
              230, 231, 232, 233, 234, 235, 236, 237, 238, 239,
              251, 360, 380}

# Ice water tiles are typically the "river / sea" range. The ice biome uses
# 240-249 area for ice/water. Use a heuristic: any tile that's not a tree, not
# a structure, and not snow ground. Better: classify "water" using known
# ice-water tile ids. From CampaignSprites.js / engine, ice water tiles are
# in the 240-249 / 260-269 / similar range. Let's use a permissive set.
# From ice biome tilegroups, water tiles include 320-339 (sea/water deep) etc.
# Conservative approach: anything that's NOT walkable land — use cliff_tiles
# as land hint, or just check non-tree, non-snow neighbors.
#
# Best path: load TileGroups.json from Run/Scripts/Tools/ to get authoritative
# water tile set for ice biome.

import json

def load_water_tiles_ice() -> set[int]:
    repo = Path(__file__).resolve().parents[2]
    tg_path = repo / "Run" / "Scripts" / "Tools" / "TileGroups.json"
    if not tg_path.exists():
        return set()
    data = json.loads(tg_path.read_text(encoding="utf-8"))
    water: set[int] = set()
    # Walk all groups; collect those that look like water/sea/river/ice-water.
    def walk(node, biome_hint=""):
        if isinstance(node, dict):
            for k, v in node.items():
                kl = k.lower()
                new_hint = biome_hint
                if "ice" in kl:
                    new_hint = "ice"
                walk(v, new_hint)
        elif isinstance(node, list):
            # Could be a tile id list
            for it in node:
                if isinstance(it, int):
                    pass
                else:
                    walk(it, biome_hint)
    # Simpler: dump structure
    return data

def find_tree_components(tiles, width, height):
    """4-connected components of tree tiles. Returns list of cell-set dicts."""
    visited = [[False]*width for _ in range(height)]
    comps = []
    for sy in range(height):
        for sx in range(width):
            if visited[sy][sx]:
                continue
            t = tiles[sy][sx] & 0x1FF
            if t not in TREE_TILES:
                visited[sy][sx] = True
                continue
            cells = set()
            stack = [(sx, sy)]
            visited[sy][sx] = True
            while stack:
                x, y = stack.pop()
                cells.add((x, y))
                for dx, dy in ((1,0),(-1,0),(0,1),(0,-1)):
                    nx, ny = x+dx, y+dy
                    if 0 <= nx < width and 0 <= ny < height and not visited[ny][nx]:
                        if (tiles[ny][nx] & 0x1FF) in TREE_TILES:
                            visited[ny][nx] = True
                            stack.append((nx, ny))
            comps.append(cells)
    return comps


def cell_is_tree(tiles, x, y, w, h):
    if not (0 <= x < w and 0 <= y < h):
        return False
    return (tiles[y][x] & 0x1FF) in TREE_TILES


# Ice water tile IDs — derived from observation of ice maps + tilegroups.
# In the ice biome, water/sea tiles include 240-249, 260-269 ranges and
# 280-289 etc. Best approach: classify any tile that's "wet" by observing
# the typical engine sets.
# From mapm tile inspection I'll just collect all non-tree tiles in a window
# and see what's "water-like" via adjacency, but the simpler approach is:
# Use the known ICE biome wet tile set. Looking at engine sources or
# tilegroups: the deep-water/sea/river/snow-shore tiles for ice biome are
# typically 240..249 for shore variants and surrounding ranges.
# Let's go practical: WATER_LIKE = anything outside the tree set, the cliff
# set, and a reasonable "snow ground" set.

ICE_CLIFF_TILES = {120, 121, 122, 123, 124, 125, 126, 127,
                   140, 141, 142, 143, 144, 145, 146, 147,
                   160, 161, 162, 163, 164, 165, 166, 167,
                   180, 181, 182, 183, 184, 185, 186, 187,
                   200, 201, 202, 203, 204, 205, 206, 207,
                   168, 188, 208, 228, 169, 189, 209, 229}

# Snow ground tiles for ice biome: typically 0-19 (base snow) and 20-39, etc.
# We want WATER. From inspecting the mapping conventions, Ice water is
# clustered around tile id 60-89 range typically.
# Let me just compute it dynamically: any tile that appears as a large
# connected region in the map that ISN'T tree/cliff and looks "watery"
# via tile-id heuristics doesn't work. Instead, let's actually parse
# TileGroups.json properly.


def get_ice_water_set():
    """Derive ice water tiles from TileGroups.json if available."""
    repo = Path(__file__).resolve().parents[2]
    tg_path = repo / "Run" / "Scripts" / "Tools" / "TileGroups.json"
    if not tg_path.exists():
        return None
    try:
        data = json.loads(tg_path.read_text(encoding="utf-8"))
    except Exception:
        return None

    water_ids = set()

    def collect(node, path):
        if isinstance(node, dict):
            for k, v in node.items():
                collect(v, path + [k])
        elif isinstance(node, list):
            path_lower = "/".join(path).lower()
            is_water = any(w in path_lower for w in ("water", "sea", "river", "shore", "wet", "lake", "pond", "ocean"))
            if is_water:
                for it in node:
                    if isinstance(it, int):
                        water_ids.add(it)
                    elif isinstance(it, dict) and "id" in it:
                        water_ids.add(it["id"])
                    elif isinstance(it, list):
                        for x in it:
                            if isinstance(x, int):
                                water_ids.add(x)
        # recurse if node is a list of dicts
        if isinstance(node, list):
            for it in node:
                if isinstance(it, dict):
                    collect(it, path)

    collect(data, [])
    return water_ids


def is_pattern_a(tiles, comp, w, h, water_ids):
    """A: lone tree (singleton component) surrounded by water on a tiny land patch."""
    if len(comp) != 1:
        return False
    (x, y) = next(iter(comp))
    # Check 8-neighborhood for water
    water_neighbors = 0
    total = 0
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dx == 0 and dy == 0:
                continue
            nx, ny = x+dx, y+dy
            if 0 <= nx < w and 0 <= ny < h:
                total += 1
                t = tiles[ny][nx] & 0x1FF
                if t in water_ids:
                    water_neighbors += 1
    # "Surrounded by water on a tiny land patch" — most neighbors water
    return water_neighbors >= max(4, int(total * 0.6))


def is_pattern_b(comp, w, h):
    """B: 1-wide vertical tree column appendage attached to wider forest mass."""
    if len(comp) < 8:
        return False
    # Find columns where the comp has cells
    by_x = {}
    for (x, y) in comp:
        by_x.setdefault(x, []).append(y)

    # Look for an "appendage": a column with >=3 cells where neighbor columns
    # (x-1 or x+1) have far more cells (the "wider mass"). The appendage
    # column should also be a continuous run of trees with the column to one
    # side empty (1-wide).
    for x, ys in by_x.items():
        if len(ys) < 3:
            continue
        ys_sorted = sorted(ys)
        # Check if it's continuous
        run_len = 1
        max_run = 1
        for i in range(1, len(ys_sorted)):
            if ys_sorted[i] == ys_sorted[i-1] + 1:
                run_len += 1
                max_run = max(max_run, run_len)
            else:
                run_len = 1
        if max_run < 3:
            continue
        # Need exactly one neighbor column to be the "mass" and the OTHER side empty
        left_count = len(by_x.get(x-1, []))
        right_count = len(by_x.get(x+1, []))
        # 1-wide appendage: trees only on ONE side over the run extent
        # AND the comp has substantially more cells (mass)
        mass_size = len(comp)
        col_size = len(ys)
        if col_size >= mass_size:
            continue  # this column IS the mass
        # The column should be much smaller than the rest of comp
        if col_size > mass_size * 0.4:
            continue
        # Check 1-wide: for each tree cell in this column, exactly ONE
        # of (x-1, y) or (x+1, y) is also tree (in same comp); the other empty
        one_wide_count = 0
        for y in ys:
            l_in = (x-1, y) in comp
            r_in = (x+1, y) in comp
            if l_in ^ r_in:
                one_wide_count += 1
        if one_wide_count >= 3:
            return True
    return False


def is_pattern_c(comp, w, h):
    """C: 1-wide tree column at right map edge x = w-1."""
    edge = w - 1
    edge_cells = [(x, y) for (x, y) in comp if x == edge]
    if len(edge_cells) < 3:
        return False
    # Check it's continuous
    ys = sorted(y for (x, y) in edge_cells)
    run_len = 1
    max_run = 1
    for i in range(1, len(ys)):
        if ys[i] == ys[i-1] + 1:
            run_len += 1
            max_run = max(max_run, run_len)
        else:
            run_len = 1
    if max_run < 3:
        return False
    # 1-wide: no trees at x = w-2 in the same rows
    one_wide = 0
    for (x, y) in edge_cells:
        if (x-1, y) not in comp:
            one_wide += 1
    return one_wide >= 3


def is_pattern_d(comp, w, h):
    """D: top row of forest blob at y=0 or near top (y<=1)."""
    top_cells = [(x, y) for (x, y) in comp if y <= 1]
    if len(top_cells) < 3:
        return False
    # Need the top edge to be a row-like span at y=0 or y=1
    by_y = {}
    for (x, y) in top_cells:
        by_y.setdefault(y, []).append(x)
    for y in (0, 1):
        xs = sorted(by_y.get(y, []))
        if len(xs) < 3:
            continue
        # Continuous run check
        run = 1
        max_run = 1
        for i in range(1, len(xs)):
            if xs[i] == xs[i-1] + 1:
                run += 1
                max_run = max(max_run, run)
            else:
                run = 1
        if max_run >= 3:
            return True
    return False


def main():
    repo = Path(__file__).resolve().parents[2]
    dirs = [repo / "Run" / "Data" / "Amiga", repo / "Run" / "Data" / "AmigaTheOne"]

    water_ids = get_ice_water_set() or set()
    # Add commonly-seen ice water IDs as fallback (animated water tiles 240-269)
    water_ids |= set(range(240, 250))
    water_ids |= set(range(260, 270))
    water_ids |= set(range(60, 90))   # typical ice river
    water_ids |= set(range(280, 290))
    water_ids |= set(range(300, 320))

    counts = {"A": 0, "B": 0, "C": 0, "D": 0}
    examples = {"A": [], "B": [], "C": [], "D": []}
    ice_maps_found = []

    for d in dirs:
        if not d.is_dir():
            continue
        for p in sorted(d.glob("mapm*.map")):
            world = load_map(p)
            if world is None:
                continue
            if world["prefix"] != "ice":
                continue
            ice_maps_found.append(str(p))
            tiles = world["tiles"]
            w = world["width"]
            h = world["height"]
            comps = find_tree_components(tiles, w, h)

            for comp in comps:
                if is_pattern_a(tiles, comp, w, h, water_ids):
                    counts["A"] += 1
                    if len(examples["A"]) < 5:
                        cell = next(iter(comp))
                        examples["A"].append(f"{p.name} @ ({cell[0]},{cell[1]})")
                if is_pattern_b(comp, w, h):
                    counts["B"] += 1
                    if len(examples["B"]) < 5:
                        examples["B"].append(f"{p.name} (size={len(comp)})")
                if is_pattern_c(comp, w, h):
                    counts["C"] += 1
                    if len(examples["C"]) < 5:
                        examples["C"].append(f"{p.name} (size={len(comp)})")
                if is_pattern_d(comp, w, h):
                    counts["D"] += 1
                    if len(examples["D"]) < 5:
                        examples["D"].append(f"{p.name} (size={len(comp)})")

    print(f"Ice maps scanned: {len(ice_maps_found)}")
    for m in ice_maps_found:
        print(f"  {m}")
    print()
    print(f"Water tile IDs used: {sorted(water_ids)[:30]}... (total {len(water_ids)})")
    print()
    for k in "ABCD":
        print(f"Pattern {k}: count={counts[k]}")
        for e in examples[k]:
            print(f"   ex: {e}")


if __name__ == "__main__":
    main()
