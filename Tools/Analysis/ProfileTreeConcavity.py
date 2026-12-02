"""Profile concave intrusions into tree banks.

For each shipped ice map and the generated random.map, count how often
a non-tree cell has N or more orthogonal tree neighbours. These
'potholes' inside or on the edge of a tree mass are what makes the
generated map look ragged when shipped's morphology never exhibits
them.

Output is a histogram per source so we can pick safe thresholds for a
chars-layer cleanup pass.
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


def profile(label, tiles, W, H):
    def isT(x, y):
        if not (0 <= x < W and 0 <= y < H):
            return False
        return (tiles[y][x] & 0x1FF) in TREE_TILES

    # For non-tree cells: count how many orthogonal neighbours are trees.
    # 4 = fully enclosed pothole, 3 = strong indent, 2 = corner, etc.
    ortho = Counter()
    diag = Counter()  # diagonals as well
    pothole_examples = []
    indent3_examples = []
    for y in range(H):
        for x in range(W):
            if isT(x, y):
                continue
            n = 0
            for dx, dy in [(0,-1),(-1,0),(1,0),(0,1)]:
                if isT(x+dx, y+dy):
                    n += 1
            ortho[n] += 1
            if n == 4 and len(pothole_examples) < 5:
                pothole_examples.append((x, y))
            if n == 3 and len(indent3_examples) < 5:
                indent3_examples.append((x, y))
            d = 0
            for dx, dy in [(-1,-1),(1,-1),(-1,1),(1,1)]:
                if isT(x+dx, y+dy):
                    d += 1
            diag[(n, d)] += 1

    total = sum(ortho.values())
    print(f"\n=== {label}  (non-tree cells: {total}) ===")
    print("  orthogonal-tree-neighbour-count histogram:")
    for k in sorted(ortho):
        print(f"    {k}: {ortho[k]:>6}")
    print("  potholes (n=4):", pothole_examples)
    print("  3-sided indents (n=3) sample:", indent3_examples)


def main():
    print("Shipped CF1 ice maps:")
    ship_ortho = Counter()
    map_count = 0
    for path in sorted((repo_root() / "Run/Data/Amiga").glob("mapm*.map")):
        w = load_map(path)
        if not w or w["prefix"] != "ice":
            continue
        map_count += 1
        tiles = w["tiles"]; W, H = w["width"], w["height"]

        def isT(x, y):
            if not (0 <= x < W and 0 <= y < H):
                return False
            return (tiles[y][x] & 0x1FF) in TREE_TILES

        for y in range(H):
            for x in range(W):
                if isT(x, y):
                    continue
                n = 0
                for dx, dy in [(0,-1),(-1,0),(1,0),(0,1)]:
                    if isT(x+dx, y+dy):
                        n += 1
                ship_ortho[n] += 1

    print(f"\n=== shipped ({map_count} ice maps combined) ===")
    print("  orthogonal-tree-neighbour-count histogram:")
    total = sum(ship_ortho.values())
    for k in sorted(ship_ortho):
        print(f"    {k}: {ship_ortho[k]:>6} ({100.0*ship_ortho[k]/max(1,total):4.2f}%)")

    gen_path = repo_root() / "Run/random.map"
    if gen_path.exists():
        w = load_map(gen_path)
        if w and w["prefix"] == "ice":
            profile("generated random.map", w["tiles"], w["width"], w["height"])


if __name__ == "__main__":
    main()
