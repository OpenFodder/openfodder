"""Investigate where shipped ice maps' cliffs sit relative to map edges, and what
the *elevated* region above the cliff actually looks like. The goal is to
answer: in mapm14 / mapm15, is the plateau bounded by map edges + the cliff,
or does the cliff form a closed shape inside the map?
"""
import sys, struct
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent.parent
from AnalyzeShippedCliffs import load_map, find_cliff_clusters, CLIFF_TILES

ICE = CLIFF_TILES["ice"]

def analyze(name):
    path = ROOT / "Run" / "Data" / "Amiga" / (name + ".map")
    if not path.exists():
        for cand in ROOT.rglob(name + ".map"):
            path = cand; break
    if not path.exists():
        print(f"{name}: not found"); return
    world = load_map(path)
    if world is None or world["prefix"] != "ice":
        return
    W, H = world["width"], world["height"]
    tiles = world["tiles"]
    clusters = find_cliff_clusters(world)
    print(f"\n=== {name}  {W}x{H}  clusters={len(clusters)} ===")
    for ci, cl in enumerate(clusters):
        if cl["count"] < 5: continue
        bx0, bx1 = cl["minX"], cl["maxX"]
        by0, by1 = cl["minY"], cl["maxY"]
        xspan = bx1 - bx0 + 1
        yspan = by1 - by0 + 1
        touches_left  = (bx0 == 0)
        touches_right = (bx1 == W - 1)
        touches_top   = (by0 == 0)
        touches_bot   = (by1 == H - 1)
        print(f"  c{ci}: x={bx0:>3}-{bx1:<3} ({xspan:>3} wide)  y={by0:>3}-{by1:<3} ({yspan:>2} tall)  cells={cl['count']:>3}")
        edges = []
        if touches_left: edges.append("L")
        if touches_right: edges.append("R")
        if touches_top: edges.append("T")
        if touches_bot: edges.append("B")
        print(f"       touches map edges: {','.join(edges) or 'none'}")
        # Per-column height profile.
        col_count = {}
        col_top = {}
        col_bot = {}
        for x, y, t in cl["cells"]:
            col_count[x] = col_count.get(x, 0) + 1
            if x not in col_top or y < col_top[x]: col_top[x] = y
            if x not in col_bot or y > col_bot[x]: col_bot[x] = y
        heights = [col_count.get(x, 0) for x in range(bx0, bx1 + 1)]
        tops    = [col_top.get(x, -1) for x in range(bx0, bx1 + 1)]
        bots    = [col_bot.get(x, -1) for x in range(bx0, bx1 + 1)]
        print(f"       per-col heights: {heights}")
        print(f"       per-col topY:    {tops}")
        print(f"       per-col botY:    {bots}")
        # What lives above the cliff (in the plateau region)?
        # Sample a few rows above the topmost cliff row across the cluster x-span.
        print(f"       above-cliff sample (rows {max(0, by0-3)}..{by0-1}, cols {bx0}..{bx1}):")
        for y in range(max(0, by0 - 3), by0):
            row_tiles = [tiles[y][x] & 0x1FF for x in range(bx0, bx1 + 1)]
            uniq = sorted(set(row_tiles))
            print(f"         y={y}: unique tiles in span = {uniq[:20]}{' ...' if len(uniq) > 20 else ''}")
        # And below.
        print(f"       below-cliff sample (rows {by1+1}..{min(H-1, by1+3)}, cols {bx0}..{bx1}):")
        for y in range(by1 + 1, min(H, by1 + 4)):
            row_tiles = [tiles[y][x] & 0x1FF for x in range(bx0, bx1 + 1)]
            uniq = sorted(set(row_tiles))
            print(f"         y={y}: unique tiles in span = {uniq[:20]}{' ...' if len(uniq) > 20 else ''}")

for n in ["mapm14", "mapm15", "mapm32", "mapm34"]:
    analyze(n)
