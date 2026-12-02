"""Compare a generated tile CSV dump against a shipped map.

Reads a `begin generated_*` CSV tile block and diffs it against the original
.map binary. Reports match rate overall and broken down by tree-vs-non-tree,
plus the worst offending 8-neighbor patterns by mismatch count.
"""
from __future__ import annotations
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Lib"))
from cf1_loader import load_map, repo_root

TREE_TILES = {
    152, 153, 154, 155,
    170, 171, 172, 173, 174, 175,
    190, 191, 192, 193, 194, 195, 196, 197, 198, 199,
    210, 211, 212, 213, 214, 215, 216, 217, 218, 219,
    230, 231, 232, 233, 234, 235, 236, 237, 238, 239,
    251, 360, 380,
}


def parse_harness(path: Path) -> list[list[int]]:
    rows: list[list[int]] = []
    in_block = False
    width = height = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("begin generated"):
            parts = line.split()
            width, height = int(parts[2]), int(parts[3])
            in_block = True
            continue
        if line.startswith("end generated"):
            in_block = False
            continue
        if not in_block:
            continue
        rows.append([int(x) for x in line.split(",")])
    if width and rows and len(rows[0]) != width:
        sys.exit(f"width mismatch: header={width} row0={len(rows[0])}")
    if height and len(rows) != height:
        sys.exit(f"height mismatch: header={height} got={len(rows)}")
    return rows


def is_tree(tile_id: int) -> bool:
    return tile_id in TREE_TILES


def neighbor_pattern(tiles: list[list[int]], x: int, y: int) -> str:
    h = len(tiles)
    w = len(tiles[0]) if h else 0
    offs = [(-1,-1),(0,-1),(1,-1),(-1,0),(1,0),(-1,1),(0,1),(1,1)]
    out = ""
    for dx, dy in offs:
        nx, ny = x+dx, y+dy
        if 0 <= nx < w and 0 <= ny < h and is_tree(tiles[ny][nx]):
            out += "T"
        else:
            out += "."
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("harness", help="Path to generated tile CSV output")
    p.add_argument("original", help="Path to shipped .map")
    p.add_argument("--top", type=int, default=15)
    args = p.parse_args()

    harness_path = Path(args.harness)
    if not harness_path.is_absolute():
        harness_path = repo_root() / harness_path
    orig_path = Path(args.original)
    if not orig_path.is_absolute():
        orig_path = repo_root() / orig_path

    ours = parse_harness(harness_path)
    w_orig = load_map(orig_path)
    if not w_orig:
        sys.exit(f"failed to load {orig_path}")
    width, height = w_orig["width"], w_orig["height"]
    if len(ours) != height or len(ours[0]) != width:
        sys.exit(f"size mismatch: harness {len(ours[0])}x{len(ours)} vs orig {width}x{height}")

    orig = [[w_orig["tiles"][y][x] & 0x1FF for x in range(width)] for y in range(height)]

    # Trees on each side, by exact id and by class.
    total = width * height
    matches = 0
    tree_total = 0
    tree_matches = 0
    nontree_total = 0
    nontree_matches = 0

    # Mismatch counters.
    pattern_mismatches: dict[str, int] = {}
    pattern_totals: dict[str, int] = {}
    pair_counts: dict[tuple[int, int], int] = {}

    for y in range(height):
        for x in range(width):
            o = orig[y][x]
            t = ours[y][x]
            if is_tree(o):
                tree_total += 1
                pat = neighbor_pattern(orig, x, y)
                pattern_totals[pat] = pattern_totals.get(pat, 0) + 1
                if t == o:
                    tree_matches += 1
                else:
                    pattern_mismatches[pat] = pattern_mismatches.get(pat, 0) + 1
                    pair_counts[(o, t)] = pair_counts.get((o, t), 0) + 1
            else:
                nontree_total += 1
                if t == o:
                    nontree_matches += 1
            if t == o:
                matches += 1

    def pct(a, b):
        return (100.0 * a / b) if b else 0.0

    print(f"map={orig_path.name} size={width}x{height}")
    print(f"overall: {matches}/{total} ({pct(matches,total):.2f}%)")
    print(f"trees:   {tree_matches}/{tree_total} ({pct(tree_matches,tree_total):.2f}%)")
    print(f"non-tree:{nontree_matches}/{nontree_total} ({pct(nontree_matches,nontree_total):.2f}%)")

    # Per-pattern breakdown for tree cells, sorted by mismatch count.
    print("")
    print("worst patterns (tree cells):")
    print(f"  {'pattern':>9}  {'mism':>5}  {'total':>5}  {'rate':>6}")
    items = sorted(pattern_mismatches.items(), key=lambda kv: -kv[1])
    for pat, mis in items[:args.top]:
        tot = pattern_totals[pat]
        print(f"  {pat:>9}  {mis:>5}  {tot:>5}  {pct(mis,tot):>5.1f}%")

    # Top mismatched (orig, ours) pairs.
    print("")
    print("top mismatched tile pairs (orig -> ours):")
    pairs = sorted(pair_counts.items(), key=lambda kv: -kv[1])
    for (o, t), c in pairs[:args.top]:
        print(f"  {o:>4} -> {t:>4}  ({c})")


if __name__ == "__main__":
    main()
