"""For shipped ice maps, identify cells that are 'concave left-edge' of a
tree-mass — i.e. a tree cell with NO tree above and NO tree to the left,
but tree to the right and tree at top-right (the canopy juts in to the
right above this cell). Report the tile-id distribution at such cells.
This is the stair-step pattern Ice.js currently fills with 215 (a hard
top-left corner) but shipped data may use a curve.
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
    233, 234,
}


def main():
    cnt = Counter()
    samples = []
    for path in sorted((repo_root() / "Run/Data/Amiga").glob("mapm*.map")):
        w = load_map(path)
        if not w or w["prefix"] != "ice":
            continue
        tiles = w["tiles"]; W, H = w["width"], w["height"]

        def is_t(x, y):
            if not (0 <= x < W and 0 <= y < H):
                return False
            return (tiles[y][x] & 0x1FF) in TREE_TILES

        for y in range(H):
            for x in range(W):
                t = tiles[y][x] & 0x1FF
                if t not in TREE_TILES:
                    continue
                # concave-left: !L, !top, R, topR
                if is_t(x - 1, y): continue
                if is_t(x, y - 1): continue
                if not is_t(x + 1, y): continue
                if not is_t(x + 1, y - 1): continue
                cnt[t] += 1
                if len(samples) < 10:
                    samples.append((path.name, x, y, t))

    print(f"Concave-left tiles (n={sum(cnt.values())}):")
    for tile, n in cnt.most_common(20):
        print(f"  {tile:4d}  {100.0*n/sum(cnt.values()):5.1f}%  ({n})")
    print("\nSamples:")
    for s in samples:
        print(f"  {s}")


if __name__ == "__main__":
    main()
