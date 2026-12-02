"""Analyse tree-tile (green) placement in shipped Amiga ice maps.

Tree tile set (user-supplied, derived from TileTagger):
    152,153,154,155,
    170,171,172,173,174,175,
    190,191,192,193,194,195,196,197,198,199,
    210,211,212,213,214,215,216,217,218,219,
    230,231,232,235,236,237,238,239,
    251, 360, 380

Goal: characterise how trees are composed in shipped maps so the procedural
generator can match.

We extract:
  - Per-tile NEIGHBOUR distributions in 4 dirs (up/down/left/right), split
    into "tree neighbour" vs "non-tree neighbour" (edge tile).
  - Vertical-column profiles (top→bottom sequences of tree-tiles), which
    gives us ready-made "stamp" candidates.
  - Edge-tile palette: which non-tree tiles appear on each side of a tree
    block (so the generator knows which snow tiles to leave around tree
    edges instead of letting the smoother paint generic transitions).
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

DIRS = [("up", 0, -1), ("down", 0, 1), ("left", -1, 0), ("right", 1, 0)]


def main():
    root = repo_root()
    occ = []  # per-tree-cell records
    for p in sorted((root / "Run/Data/Amiga").glob("mapm*.map")):
        w = load_map(p)
        if not w or w["prefix"] != "ice":
            continue
        tiles = w["tiles"]
        W, H = w["width"], w["height"]
        for y in range(H):
            for x in range(W):
                t = tiles[y][x] & 0x1FF
                if t not in TREE_TILES:
                    continue
                rec = {"map": p.name, "x": x, "y": y, "tile": t}
                for name, dx, dy in DIRS:
                    nx, ny = x + dx, y + dy
                    rec[name] = (tiles[ny][nx] & 0x1FF) if 0 <= nx < W and 0 <= ny < H else None
                occ.append(rec)

    print(f"Found {len(occ)} tree-tile occurrences in shipped ice maps.\n")
    if not occ:
        return

    # --- per-tile global frequency
    print("Tree-tile global frequency (top-25):")
    freq = Counter(r["tile"] for r in occ)
    for t, c in freq.most_common(25):
        print(f"  {t}: {c}")
    print()

    # --- per-tile neighbour breakdown
    print("=" * 72)
    print("Per-tile neighbour distribution (T=tree-tile id, X=non-tree edge):")
    print("=" * 72)
    for tile in sorted(freq):
        recs = [r for r in occ if r["tile"] == tile]
        n = len(recs)
        print(f"\n--- tile {tile} (n={n}) ---")
        for name, _, _ in DIRS:
            tree_n = Counter()
            edge_n = Counter()
            for r in recs:
                v = r[name]
                if v is None:
                    edge_n["<oob>"] += 1
                elif v in TREE_TILES:
                    tree_n[v] += 1
                else:
                    edge_n[v] += 1
            tn = sum(tree_n.values()); en = sum(edge_n.values())
            top_tree = tree_n.most_common(6)
            top_edge = edge_n.most_common(6)
            print(f"  {name:5s} tree({tn:>3d}): " +
                  ", ".join(f"{a}x{c}" for a, c in top_tree))
            print(f"        edge({en:>3d}): " +
                  ", ".join(f"{a}x{c}" for a, c in top_edge))

    # --- vertical column profiles: from each top-tree-tile (no tree above),
    #     walk down while tree-tile, record sequence
    print("\n" + "=" * 72)
    print("Vertical tree-column profiles (top-tile -> sequence)")
    print("=" * 72)
    seqs_by_top = defaultdict(Counter)
    seen = set()
    occ_index = {(r["map"], r["x"], r["y"]): r for r in occ}
    for r in occ:
        # Top of a tree column = tile up is not tree.
        u = r["up"]
        if u in TREE_TILES:
            continue
        seq = [r["tile"]]
        x, y, m = r["x"], r["y"], r["map"]
        while True:
            below = occ_index.get((m, x, y + 1))
            if not below:
                break
            seq.append(below["tile"])
            seen.add((m, x, y))
            y += 1
        seqs_by_top[seq[0]][tuple(seq)] += 1
    for top in sorted(seqs_by_top):
        total = sum(seqs_by_top[top].values())
        print(f"\n  top={top} (n={total}, distinct sequences={len(seqs_by_top[top])}):")
        for seq, c in seqs_by_top[top].most_common(10):
            print(f"    {c:>3d}x  {list(seq)}")

    # --- horizontal blocks at the tree TOP row: row of top-tiles next to each other
    print("\n" + "=" * 72)
    print("Top-row horizontal pairs (tile, right-neighbour tree tile)")
    print("=" * 72)
    pair = Counter()
    for r in occ:
        if r["up"] in TREE_TILES:
            continue
        if r["right"] in TREE_TILES:
            pair[(r["tile"], r["right"])] += 1
    for (a, b), c in pair.most_common(40):
        print(f"  {a}->{b}: {c}")

    # --- edge palette: non-tree neighbours, all 4 sides combined
    print("\n" + "=" * 72)
    print("Edge tile palette (non-tree neighbours by direction)")
    print("=" * 72)
    for name, _, _ in DIRS:
        edges = Counter()
        for r in occ:
            v = r[name]
            if v is not None and v not in TREE_TILES:
                edges[v] += 1
        print(f"\n  {name} edges (top-20):")
        for t, c in edges.most_common(20):
            print(f"    {t}: {c}")


if __name__ == "__main__":
    main()
