"""For shipped ice maps and the generated random.map, build a map of
3x3-tree-shape-pattern -> tile-id histogram. Then for each pattern,
report tiles that gen uses but shipped never uses (or barely) at that
pattern. Those are the per-context mismatches that cause the visual
seams the user is reporting.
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


def profile(tiles, W, H, sink):
    def isT(x, y):
        if not (0 <= x < W and 0 <= y < H):
            return False
        return (tiles[y][x] & 0x1FF) in TREE_TILES

    for y in range(H):
        for x in range(W):
            if not isT(x, y):
                continue
            ns = "".join(
                "T" if isT(x + dx, y + dy) else "."
                for (dx, dy) in [(-1,-1),(0,-1),(1,-1),(-1,0),(1,0),(-1,1),(0,1),(1,1)]
            )
            tile = tiles[y][x] & 0x1FF
            sink[ns][tile] += 1


def main():
    shipped = defaultdict(Counter)
    for path in sorted((repo_root() / "Run/Data/Amiga").glob("mapm*.map")):
        w = load_map(path)
        if not w or w["prefix"] != "ice":
            continue
        profile(w["tiles"], w["width"], w["height"], shipped)

    gen = defaultdict(Counter)
    gen_path = repo_root() / "Run/random.map"
    gen_locs = defaultdict(list)  # pattern -> [(x,y,tile)] for generated
    if gen_path.exists():
        w = load_map(gen_path)
        if w and w["prefix"] == "ice":
            tiles = w["tiles"]; W, H = w["width"], w["height"]
            def isT(x, y):
                if not (0 <= x < W and 0 <= y < H):
                    return False
                return (tiles[y][x] & 0x1FF) in TREE_TILES
            for y in range(H):
                for x in range(W):
                    if not isT(x, y):
                        continue
                    ns = "".join(
                        "T" if isT(x + dx, y + dy) else "."
                        for (dx, dy) in [(-1,-1),(0,-1),(1,-1),(-1,0),(1,0),(-1,1),(0,1),(1,1)]
                    )
                    tile = tiles[y][x] & 0x1FF
                    gen[ns][tile] += 1
                    gen_locs[ns].append((x, y, tile))

    # For each pattern that shows up >=10 times in shipped, list:
    #   shipped tile distribution
    #   gen tile distribution
    #   gen tiles that shipped uses 0 times for this pattern
    print("=" * 80)
    print("Per-pattern tile distribution (patterns with shipped >=10):")
    print("=" * 80)
    for pat in sorted(shipped, key=lambda p: -sum(shipped[p].values())):
        s_total = sum(shipped[pat].values())
        if s_total < 10:
            continue
        g_total = sum(gen[pat].values())
        ship_set = set(shipped[pat].keys())
        anomalies = []
        for tile, n in gen[pat].items():
            if tile not in ship_set and n >= 1:
                anomalies.append((tile, n))
        if not anomalies:
            continue

        nw, nn, ne = pat[0], pat[1], pat[2]
        ww, ee = pat[3], pat[4]
        sw, ss, se = pat[5], pat[6], pat[7]
        print(f"\nPattern {pat}    {nw}{nn}{ne}    {ww}T{ee}    {sw}{ss}{se}    ship={s_total}  gen={g_total}")
        print("  shipped tile use:")
        for tile, n in shipped[pat].most_common(8):
            print(f"    {tile:4d}: {n:>4} ({100.0*n/s_total:4.1f}%)")
        print("  gen tile use:")
        for tile, n in gen[pat].most_common(8):
            mark = " *NOVEL*" if tile not in ship_set else ""
            print(f"    {tile:4d}: {n:>4} ({100.0*n/max(1,g_total):4.1f}%){mark}")
        # show first few generated locations for novel tiles in this pattern
        for tile, n in anomalies[:3]:
            locs = [(x, y, t) for (x, y, t) in gen_locs[pat] if t == tile][:5]
            print(f"  NOVEL {tile} sample locations: {locs}")


if __name__ == "__main__":
    main()
