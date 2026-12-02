"""Run the same per-tile-neighbour adjacency analysis on a generated map
(Run/random.map by default) so we can compare against shipped tree
distribution from AnalyzeIceTrees.py and pinpoint where the generator
diverges.

Outputs side-by-side counts for the most frequent tree tiles.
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


def analyse(maps):
    occ = []
    for path in maps:
        w = load_map(path)
        if not w or w["prefix"] != "ice":
            continue
        tiles = w["tiles"]; W, H = w["width"], w["height"]
        for y in range(H):
            for x in range(W):
                t = tiles[y][x] & 0x1FF
                if t not in TREE_TILES:
                    continue
                rec = {"x": x, "y": y, "tile": t}
                for name, dx, dy in DIRS:
                    nx, ny = x+dx, y+dy
                    rec[name] = (tiles[ny][nx] & 0x1FF) if 0 <= nx < W and 0 <= ny < H else None
                occ.append(rec)
    return occ


def collect_dirs(occ):
    """Return {tile: {direction: Counter(neighbour)}}"""
    by_tile = defaultdict(lambda: {n: Counter() for n, _, _ in DIRS})
    freq = Counter()
    for r in occ:
        freq[r["tile"]] += 1
        for name, _, _ in DIRS:
            by_tile[r["tile"]][name][r[name]] += 1
    return freq, by_tile


def fmt_top(counter: Counter, k=5) -> str:
    parts = []
    for v, c in counter.most_common(k):
        v_disp = "X" if (v is None or v not in TREE_TILES) else str(v)
        parts.append(f"{v_disp}x{c}")
    return ", ".join(parts)


def main():
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else (repo_root() / "Run/random.map")
    print(f"Generated map: {target}\n")
    gen_occ = analyse([target])
    gen_freq, gen_by_tile = collect_dirs(gen_occ)
    print(f"Generated tree-tile occurrences: {len(gen_occ)}")

    shipped_paths = sorted((repo_root() / "Run/Data/Amiga").glob("mapm*.map"))
    ship_occ = analyse(shipped_paths)
    ship_freq, ship_by_tile = collect_dirs(ship_occ)
    print(f"Shipped tree-tile occurrences:   {len(ship_occ)} (across {sum(1 for p in shipped_paths if load_map(p) and load_map(p)['prefix']=='ice')} ice maps)\n")

    print("=" * 100)
    print(f"{'tile':>6} | {'gen %':>6} | {'ship %':>6} | dir notes  (gen vs ship — top-3 each, X=non-tree)")
    print("=" * 100)

    all_tiles = sorted(set(gen_freq) | set(ship_freq))
    for tile in all_tiles:
        gp = 100.0 * gen_freq[tile] / max(1, len(gen_occ))
        sp = 100.0 * ship_freq[tile] / max(1, len(ship_occ))
        # only print rows where the generator/shipped disagree by >0.5pp or large absolute difference
        if abs(gp - sp) < 0.5 and gen_freq[tile] >= 5:
            continue
        if gen_freq[tile] == 0 and ship_freq[tile] == 0:
            continue
        print(f"  {tile:4d} | {gp:5.2f}% | {sp:5.2f}% | gen n={gen_freq[tile]:>3d}, ship n={ship_freq[tile]:>3d}")

    # Show full per-direction comparison for the heavy tiles where the
    # frequency difference is biggest.
    print("\n" + "=" * 100)
    print("Per-direction comparison for tiles whose generated frequency differs > 1pp from shipped")
    print("=" * 100)
    diffs = []
    for tile in all_tiles:
        gp = 100.0 * gen_freq[tile] / max(1, len(gen_occ))
        sp = 100.0 * ship_freq[tile] / max(1, len(ship_occ))
        if abs(gp - sp) >= 1.0:
            diffs.append((tile, gp - sp))
    diffs.sort(key=lambda x: -abs(x[1]))
    for tile, d in diffs[:12]:
        print(f"\n--- tile {tile}  gen-shipped pp diff: {d:+.2f}  (gen n={gen_freq[tile]}, ship n={ship_freq[tile]}) ---")
        for name, _, _ in DIRS:
            print(f"  {name:5s}  GEN:    {fmt_top(gen_by_tile[tile][name])}")
            print(f"         SHIP:   {fmt_top(ship_by_tile[tile][name])}")


if __name__ == "__main__":
    main()
