"""Does any mapm15 cliff cell sit on water? Compare with our random.map."""
import sys, struct
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent.parent
from AnalyzeShippedCliffs import load_map, find_cliff_clusters, CLIFF_TILES

# Water tile classification — heuristic: ice biome water tiles are 30-49 in the sub0
# tileset. RiverBank cliff-foot tiles 64-68 are technically the cliff but with
# water under them. Let's also consider tile ids 32-49 as water/river.
WATER_RANGE_ICE = set(range(32, 50))  # rough ice water/river range

ICE = CLIFF_TILES["ice"]

def analyze(name):
    path = ROOT / "Run" / "Data" / "Amiga" / (name + ".map")
    if not path.exists():
        for cand in ROOT.rglob(name + ".map"):
            path = cand; break
    if not path.exists():
        print(f"{name}: not found"); return
    world = load_map(path)
    if world is None:
        print(f"{name}: failed to load"); return
    if world["prefix"] != "ice":
        print(f"{name}: not ice"); return
    tiles = world["tiles"]; W = world["width"]; H = world["height"]
    clusters = find_cliff_clusters(world)
    cliff_cells = set()
    for cl in clusters:
        for x, y, t in cl["cells"]:
            cliff_cells.add((x, y))
    water_cells = 0
    cliff_water_overlap = 0
    cliff_adjacent_to_water = 0
    for y in range(H):
        for x in range(W):
            t = tiles[y][x] & 0x1FF
            if t in WATER_RANGE_ICE:
                water_cells += 1
                if (x, y) in cliff_cells:
                    cliff_water_overlap += 1
                else:
                    for dx, dy in ((-1,0),(1,0),(0,-1),(0,1)):
                        if (x+dx, y+dy) in cliff_cells:
                            cliff_adjacent_to_water += 1
                            break
    print(f"{name} {W}x{H}: cliff_cells={len(cliff_cells)} water_cells={water_cells}")
    print(f"  cliff_water_overlap={cliff_water_overlap} cliff_adjacent_to_water_cells={cliff_adjacent_to_water}")

# All ice maps shipped
for n in ["mapm10","mapm11","mapm14","mapm15","mapm16","mapm21","mapm22",
         "mapm31","mapm32","mapm33","mapm34","mapm35","mapm36","mapm4","mapm9"]:
    analyze(n)
