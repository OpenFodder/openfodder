"""Profile vertical and horizontal 'bays' in tree masses.

A bay is a run of non-tree cells in a column (or row) that has tree
cells on BOTH sides AND has a tree neighbour orthogonally adjacent at
some other axis (so it's part of a tree edge, not free space).

Reports run-length distribution. Shipped maps will show very short
bays; gen has long bays that look like seams.
"""
from __future__ import annotations
import sys
from pathlib import Path
from collections import Counter

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Lib"))
from cf1_loader import load_map, repo_root

TREE_TILES = {
    152, 153, 154, 155,
    170, 171, 172, 173, 174, 175,
    190, 191, 192, 193, 194, 195, 196, 197, 198, 199,
    210, 211, 212, 213, 214, 215, 216, 217, 218, 219,
    230, 231, 232, 235, 236, 237, 238, 239,
    251, 360, 380,
}


def isT_factory(tiles, W, H):
    def isT(x, y):
        if not (0 <= x < W and 0 <= y < H):
            return False
        return (tiles[y][x] & 0x1FF) in TREE_TILES
    return isT


def find_bays(tiles, W, H):
    """Return run-length histograms for vertical and horizontal bays.

    Vertical bay: in column x, a run of consecutive non-tree rows
    [y0..y1] such that (x, y0-1) is T and (x, y1+1) is T AND at least
    one cell in the run has a horizontal tree neighbour (so it's a bay
    in the tree edge, not free water).
    """
    isT = isT_factory(tiles, W, H)
    vbays = Counter()
    hbays = Counter()
    bay_locs = []  # (x, y0, y1, len) for vertical bays

    for x in range(W):
        y = 0
        while y < H:
            if isT(x, y):
                y += 1
                continue
            # found non-tree, look for run end
            y0 = y
            while y < H and not isT(x, y):
                y += 1
            y1 = y - 1
            # bay if T above and below
            if y0 > 0 and y1 < H - 1 and isT(x, y0 - 1) and isT(x, y1 + 1):
                # AND at least one cell in run has horizontal tree neighbour
                has_hT = False
                for yy in range(y0, y1 + 1):
                    if isT(x - 1, yy) or isT(x + 1, yy):
                        has_hT = True
                        break
                if has_hT:
                    L = y1 - y0 + 1
                    vbays[L] += 1
                    if L >= 2 and len(bay_locs) < 10:
                        bay_locs.append((x, y0, y1, L))

    for y in range(H):
        x = 0
        while x < W:
            if isT(x, y):
                x += 1
                continue
            x0 = x
            while x < W and not isT(x, y):
                x += 1
            x1 = x - 1
            if x0 > 0 and x1 < W - 1 and isT(x0 - 1, y) and isT(x1 + 1, y):
                has_vT = False
                for xx in range(x0, x1 + 1):
                    if isT(xx, y - 1) or isT(xx, y + 1):
                        has_vT = True
                        break
                if has_vT:
                    L = x1 - x0 + 1
                    hbays[L] += 1

    return vbays, hbays, bay_locs


def main():
    print("Shipped CF1 ice maps:")
    ship_v = Counter()
    ship_h = Counter()
    map_count = 0
    for path in sorted((repo_root() / "Run/Data/Amiga").glob("mapm*.map")):
        w = load_map(path)
        if not w or w["prefix"] != "ice":
            continue
        map_count += 1
        v, h, _ = find_bays(w["tiles"], w["width"], w["height"])
        ship_v += v
        ship_h += h

    print(f"\nshipped vertical bays ({map_count} maps):")
    for k in sorted(ship_v):
        print(f"  len {k}: {ship_v[k]:>4}  ({ship_v[k]/map_count:.2f}/map)")
    print(f"\nshipped horizontal bays:")
    for k in sorted(ship_h):
        print(f"  len {k}: {ship_h[k]:>4}  ({ship_h[k]/map_count:.2f}/map)")

    gen_path = repo_root() / "Run/random.map"
    if gen_path.exists():
        w = load_map(gen_path)
        if w and w["prefix"] == "ice":
            v, h, locs = find_bays(w["tiles"], w["width"], w["height"])
            print("\nGenerated random.map vertical bays:")
            for k in sorted(v):
                print(f"  len {k}: {v[k]}")
            print("Generated random.map horizontal bays:")
            for k in sorted(h):
                print(f"  len {k}: {h[k]}")
            print("Sample locations of long vertical bays (col, y0, y1, len):")
            for loc in locs:
                print(" ", loc)


if __name__ == "__main__":
    main()
