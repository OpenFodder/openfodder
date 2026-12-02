"""Analyse cliff foot-shadow tiles (200..204) in shipped Amiga ice maps.

For every cell in {200,201,202,203,204} we record the surrounding 3x3 tile
context. Goal: figure out the rule that picks which foot-shadow tile to use,
so MapGen.Features.PlateauCliffs.OverlayFootShadow stops uniform-random
sampling and starts placing the right tile per column.

Hypotheses to check:
  H1: foot tile X is always under the bottom cliff body row (180..187 or
      caps 188/189) directly above. Mapping X -> tileAbove(X).
  H2: foot tile X is influenced by left/right neighbours along the foot row
      (i.e. the row of foot-shadow tiles forms a Wang-style strip).
  H3: foot tile is influenced by the column's cliff "angle" — i.e. the bottom
      tile column slot 0..4 in body family decides foot tile slot 0..4.
"""
from __future__ import annotations
import sys
from pathlib import Path
from collections import Counter, defaultdict

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Lib"))
from cf1_loader import load_map, repo_root

FOOT_SET = {200, 201, 202, 203, 204}
ICE_CLIFF_BODY_ROWS = {
    # row idx in the cliff body (0..3) -> set of tile ids that legitimately appear
    # there, taken from Cliff.js Strips + caps 168/188/208/228, 169/189/209/229.
    0: {120, 121, 122, 123, 124, 125, 126, 127, 168, 169},
    1: {140, 141, 142, 143, 144, 145, 146, 147, 188, 189},
    2: {160, 161, 162, 163, 164, 165, 166, 167, 208, 209},
    3: {180, 181, 182, 183, 184, 185, 186, 187, 228, 229},
}
# slot within a 4-row cliff body: tile_id - row_base. Used to attempt the
# "bottom slot decides foot slot" hypothesis.
def body_slot(tile: int) -> int | None:
    if 120 <= tile <= 127: return tile - 120
    if 140 <= tile <= 147: return tile - 140
    if 160 <= tile <= 167: return tile - 160
    if 180 <= tile <= 187: return tile - 180
    return None

def main():
    root = repo_root()
    rows = []  # list of dicts per foot occurrence
    for p in sorted((root / "Run/Data/Amiga").glob("mapm*.map")):
        w = load_map(p)
        if not w or w["prefix"] != "ice":
            continue
        tiles = w["tiles"]
        W = w["width"]; H = w["height"]
        for y in range(H):
            for x in range(W):
                t = tiles[y][x] & 0x1FF
                if t not in FOOT_SET:
                    continue
                def at(dx, dy):
                    nx, ny = x+dx, y+dy
                    if 0 <= nx < W and 0 <= ny < H:
                        return tiles[ny][nx] & 0x1FF
                    return None
                rows.append({
                    "map": p.name, "x": x, "y": y, "tile": t,
                    "above": at(0,-1),
                    "above2": at(0,-2),
                    "above3": at(0,-3),
                    "above4": at(0,-4),
                    "left": at(-1, 0),
                    "right": at(1, 0),
                    "below": at(0, 1),
                    "above_left": at(-1, -1),
                    "above_right": at(1, -1),
                })

    print(f"Found {len(rows)} foot-shadow occurrences across shipped ice maps.\n")
    if not rows:
        return

    # --- H1: tile vs tile directly above ------------------------------------
    print("H1: Foot tile vs tile directly above")
    h1 = defaultdict(Counter)
    for r in rows:
        h1[r["tile"]][r["above"]] += 1
    for foot in sorted(h1):
        total = sum(h1[foot].values())
        top = h1[foot].most_common(8)
        print(f"  {foot} (n={total}):  ", ", ".join(f"{a}x{c}" for a,c in top))
    print()

    # --- H1b: above slot mapping --------------------------------------------
    print("H1b: foot tile -> body slot of tile directly above (slot = id - rowBase)")
    h1b = defaultdict(Counter)
    for r in rows:
        s = body_slot(r["above"]) if r["above"] is not None else None
        h1b[r["tile"]][s] += 1
    for foot in sorted(h1b):
        total = sum(h1b[foot].values())
        top = h1b[foot].most_common(8)
        print(f"  {foot} (n={total}):  ", ", ".join(f"slot{a}x{c}" for a,c in top))
    print()

    # --- H1c: foot tile slot vs body bottom slot directly above -------------
    print("H1c: foot SLOT (id-200) vs body bottom SLOT directly above")
    h1c = Counter()
    diag = 0
    for r in rows:
        fs = r["tile"] - 200
        s = body_slot(r["above"]) if r["above"] is not None else None
        if s is None: continue
        h1c[(fs, s)] += 1
        if fs == s:
            diag += 1
    grid = [[0]*5 for _ in range(5)]
    for (fs, bs), c in h1c.items():
        if 0 <= fs < 5 and 0 <= bs < 5:
            grid[fs][bs] = c
    print("       body-slot-above:")
    print("                 0    1    2    3    4")
    for fs in range(5):
        cells = "  ".join(f"{grid[fs][bs]:>4d}" for bs in range(5))
        print(f"  foot slot {fs}:  {cells}")
    matched = sum(grid[i][i] for i in range(5))
    total = sum(sum(r) for r in grid)
    print(f"  diagonal (fs==bs): {matched}/{total} = {matched/total:.1%}\n" if total else "")

    # --- H2: foot tile vs left/right neighbours along the row ---------------
    print("H2: foot tile vs left/right neighbour along foot row")
    h2L = defaultdict(Counter)
    h2R = defaultdict(Counter)
    for r in rows:
        h2L[r["tile"]][r["left"]] += 1
        h2R[r["tile"]][r["right"]] += 1
    for foot in sorted(h2L):
        total = sum(h2L[foot].values())
        top = h2L[foot].most_common(5)
        print(f"  {foot} left (n={total}):  ", ", ".join(f"{a}x{c}" for a,c in top))
    for foot in sorted(h2R):
        total = sum(h2R[foot].values())
        top = h2R[foot].most_common(5)
        print(f"  {foot} right (n={total}):  ", ", ".join(f"{a}x{c}" for a,c in top))
    print()

    # --- H4: tile below ------------------------------------------------------
    print("H4: tile directly BELOW foot tile (sanity — should be plain snow)")
    h4 = Counter()
    for r in rows:
        h4[r["below"]] += 1
    for t,c in h4.most_common(10):
        print(f"  below={t}: {c}")
    print()

    # --- raw sample for verification ----------------------------------------
    print("Sample occurrences (first 25):")
    for r in rows[:25]:
        print(f"  {r['map']} ({r['x']},{r['y']}) tile={r['tile']}  "
              f"above={r['above']} above2={r['above2']} L={r['left']} R={r['right']} "
              f"below={r['below']}")

if __name__ == "__main__":
    main()
