"""For shipped ice maps, count which non-tree tiles appear immediately
south of each tree-bottom tile id. Used to extend southDecorMap in
Ice.js so that 213/214/etc. trunk-bottoms also get ground decoration.
"""
from __future__ import annotations
import sys
from pathlib import Path
from collections import Counter, defaultdict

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
    by_above = defaultdict(Counter)
    for path in sorted((repo_root() / "Run/Data/Amiga").glob("mapm*.map")):
        w = load_map(path)
        if not w or w["prefix"] != "ice":
            continue
        tiles = w["tiles"]; W, H = w["width"], w["height"]
        for y in range(H - 1):
            for x in range(W):
                t = tiles[y][x] & 0x1FF
                if t not in TREE_TILES:
                    continue
                # require this is the bottom of a tree run
                if y + 1 < H and (tiles[y + 1][x] & 0x1FF) in TREE_TILES:
                    continue
                below = tiles[y + 1][x] & 0x1FF
                by_above[t][below] += 1

    # Focus on the trunk-bottom tile family
    interesting = [210, 211, 212, 213, 214, 233, 234]
    for t in interesting:
        if t not in by_above:
            continue
        c = by_above[t]
        total = sum(c.values())
        print(f"\nBelow tile {t} (n={total}):")
        for v, n in c.most_common(8):
            print(f"  {v:4d}  {100.0*n/total:5.1f}%  ({n})")


if __name__ == "__main__":
    main()
