"""Extract shipped tree-column compositions grouped by column-kind
(isolated/leftEdge/rightEdge/interior) and column-height. Mirrors the
classification in MapGen/Terrain/Smoothing/Ice.js#ApplyTreeColumns:

    A vertical run of tree-tiles in column x (yTop..yBot). Look at yBot:
        leftPaired  = isTreeChar(x-1, yBot)
        rightPaired = isTreeChar(x+1, yBot)
        interior    = leftPaired && rightPaired
        leftEdge    =                rightPaired
        rightEdge   = leftPaired
        isolated    = neither

For each (kind, height) bucket print the most common tile-sequence,
weighted by occurrence count. This is now an analysis/audit tool only; runtime
ice tree placement is driven by TileTagger trunk stacks plus pixel-derived
green-tile edge connectivity.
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
}


def collect():
    by_bucket = defaultdict(Counter)  # (kind, h) -> Counter of tuple(seq)
    n_total = 0
    for path in sorted((repo_root() / "Run/Data/Amiga").glob("mapm*.map")):
        w = load_map(path)
        if not w or w["prefix"] != "ice":
            continue
        tiles = w["tiles"]; W, H = w["width"], w["height"]

        def is_tree(x, y):
            if not (0 <= x < W and 0 <= y < H):
                return False
            return (tiles[y][x] & 0x1FF) in TREE_TILES

        visited = [[False]*W for _ in range(H)]
        for x in range(W):
            for y in range(H):
                if visited[y][x]:
                    continue
                if not is_tree(x, y):
                    continue
                yt = y; yb = y
                while yb + 1 < H and is_tree(x, yb + 1):
                    yb += 1
                for k in range(yt, yb + 1):
                    visited[k][x] = True

                left_p = is_tree(x - 1, yb)
                right_p = is_tree(x + 1, yb)
                if left_p and right_p:
                    kind = "interior"
                elif right_p:
                    kind = "leftEdge"
                elif left_p:
                    kind = "rightEdge"
                else:
                    kind = "isolated"

                seq = tuple(tiles[k][x] & 0x1FF for k in range(yt, yb + 1))
                by_bucket[(kind, len(seq))][seq] += 1
                n_total += 1
    return by_bucket, n_total


def main():
    by_bucket, n_total = collect()
    print(f"Total shipped tree-columns: {n_total}\n")

    kinds = ["isolated", "leftEdge", "interior", "rightEdge"]
    for kind in kinds:
        # Heights actually seen for this kind, sorted.
        hs = sorted({h for (k, h) in by_bucket if k == kind})
        if not hs:
            continue
        print("=" * 96)
        kind_total = sum(sum(c.values()) for (k, _), c in by_bucket.items() if k == kind)
        print(f"  {kind} ({kind_total} columns total)")
        print("=" * 96)
        for h in hs:
            counter = by_bucket[(kind, h)]
            total = sum(counter.values())
            print(f"\n  -- h{h} (n={total}) --")
            for seq, c in counter.most_common(10):
                pct = 100.0 * c / total
                print(f"    {c:>3d}  {pct:5.1f}%   {list(seq)}")


if __name__ == "__main__":
    main()
