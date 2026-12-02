"""Profile tree-mass SHAPE patterns in shipped ice maps and the
generated random.map. Counts local 3x3 neighborhood patterns around
every tree-tile cell so we can identify which patterns appear in
generated but never in shipped — those are the shape artifacts that
the tile palette can't render cleanly.

Encoding: each cell in the 3x3 box is 'T' if tree-tile, '.' if not.
The center cell is always 'T'. We bin by the 8 neighbors.
"""
from __future__ import annotations
import sys
from pathlib import Path
from collections import Counter

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Lib"))
from cf1_loader import load_map, repo_root

# Set of tree-canopy and trunk tiles. Excludes shadow 233/234 because
# those mark "extending past the tree mass" which we want to count as
# non-tree for shape analysis.
TREE_TILES = {
    152, 153, 154, 155,
    170, 171, 172, 173, 174, 175,
    190, 191, 192, 193, 194, 195, 196, 197, 198, 199,
    210, 211, 212, 213, 214, 215, 216, 217, 218, 219,
    230, 231, 232, 235, 236, 237, 238, 239,
    251, 360, 380,
}


def profile_map(tiles, W, H):
    """Return Counter of 8-neighbor strings ('TTTT.TTT' etc) for every
    tree cell in the map.
    """
    cnt = Counter()

    def isT(x, y):
        if not (0 <= x < W and 0 <= y < H):
            return False
        return (tiles[y][x] & 0x1FF) in TREE_TILES

    for y in range(H):
        for x in range(W):
            if not isT(x, y):
                continue
            # 8 neighbors NW N NE W E SW S SE
            ns = "".join(
                "T" if isT(x + dx, y + dy) else "."
                for (dx, dy) in [(-1,-1),(0,-1),(1,-1),(-1,0),(1,0),(-1,1),(0,1),(1,1)]
            )
            cnt[ns] += 1
    return cnt


def main():
    shipped = Counter()
    for path in sorted((repo_root() / "Run/Data/Amiga").glob("mapm*.map")):
        w = load_map(path)
        if not w or w["prefix"] != "ice":
            continue
        tiles = w["tiles"]
        c = profile_map(tiles, w["width"], w["height"])
        shipped.update(c)

    gen_path = repo_root() / "Run/random.map"
    gen = Counter()
    if gen_path.exists():
        w = load_map(gen_path)
        if w and w["prefix"] == "ice":
            gen = profile_map(w["tiles"], w["width"], w["height"])

    shipped_total = sum(shipped.values())
    gen_total = sum(gen.values())
    print(f"Shipped tree cells: {shipped_total}    Generated: {gen_total}\n")

    # Patterns in generated that DON'T appear in shipped (or barely)
    print("=" * 70)
    print("GENERATED-ONLY patterns (>=3 occurrences in gen, 0 in shipped):")
    print("=" * 70)
    print(f"{'pattern':<10} {'NW N NE':<8} {'W _ E':<6} {'SW S SE':<8} {'gen':>5} {'ship':>5}")
    novel = []
    for pat, n in gen.most_common():
        if n < 3: continue
        s = shipped.get(pat, 0)
        if s > 0: continue
        novel.append((pat, n, s))
    for pat, n, s in novel[:30]:
        nw, nn, ne = pat[0], pat[1], pat[2]
        ww, ee = pat[3], pat[4]
        sw, ss, se = pat[5], pat[6], pat[7]
        print(f"  {pat}    {nw}{nn}{ne}    {ww}T{ee}    {sw}{ss}{se}    {n:>5} {s:>5}")

    # Disproportionate: appears far more often in gen relative to its share
    print("\n" + "=" * 70)
    print("OVER-REPRESENTED in gen (gen-share > 2x shipped-share, gen >= 8):")
    print("=" * 70)
    print(f"{'pattern':<10} {'NW N NE':<8} {'W _ E':<6} {'SW S SE':<8} {'gen':>5} {'ship':>5} {'ratio':>7}")
    over = []
    for pat, n in gen.most_common():
        if n < 8: continue
        s = shipped.get(pat, 0)
        gen_share = n / max(1, gen_total)
        ship_share = s / max(1, shipped_total)
        ratio = gen_share / max(1e-9, ship_share)
        if ratio < 2.0: continue
        over.append((pat, n, s, ratio))
    over.sort(key=lambda r: -r[3])
    for pat, n, s, ratio in over[:30]:
        nw, nn, ne = pat[0], pat[1], pat[2]
        ww, ee = pat[3], pat[4]
        sw, ss, se = pat[5], pat[6], pat[7]
        print(f"  {pat}    {nw}{nn}{ne}    {ww}T{ee}    {sw}{ss}{se}    {n:>5} {s:>5}  {ratio:>6.1f}x")

    print("\n" + "=" * 70)
    print("Top 15 SHIPPED patterns (for reference):")
    print("=" * 70)
    for pat, n in shipped.most_common(15):
        nw, nn, ne = pat[0], pat[1], pat[2]
        ww, ee = pat[3], pat[4]
        sw, ss, se = pat[5], pat[6], pat[7]
        gn = gen.get(pat, 0)
        ship_pct = 100.0 * n / shipped_total
        print(f"  {pat}    {nw}{nn}{ne}    {ww}T{ee}    {sw}{ss}{se}    ship={n} ({ship_pct:4.1f}%) gen={gn}")


if __name__ == "__main__":
    main()
