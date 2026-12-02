"""For a given map + harness output, list every (orig, ours) pair for a pattern.

Usage:
  py Tools/Pipeline/PatternDiff.py Run/mapm16.tiles_replaced.txt \\
      Run/Data/Amiga/mapm16.map --pattern TT.T.TT. --limit 20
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
    rows = []
    in_block = False
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s: continue
        if s.startswith("begin generated"):
            in_block = True; continue
        if s.startswith("end generated"):
            in_block = False; continue
        if not in_block or "," not in s: continue
        rows.append([int(x) for x in s.split(",")])
    return rows


def is_tree(t): return t in TREE_TILES


def neighbor_pattern(tiles, x, y):
    h = len(tiles); w = len(tiles[0]) if h else 0
    offs = [(-1,-1),(0,-1),(1,-1),(-1,0),(1,0),(-1,1),(0,1),(1,1)]
    return "".join(
        "T" if 0 <= x+dx < w and 0 <= y+dy < h and is_tree(tiles[y+dy][x+dx]) else "."
        for dx, dy in offs
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("harness")
    ap.add_argument("original")
    ap.add_argument("--pattern", required=True)
    ap.add_argument("--limit", type=int, default=30)
    args = ap.parse_args()

    ours = parse_harness(Path(args.harness))
    orig_w = load_map(Path(args.original))
    width, height = orig_w["width"], orig_w["height"]
    orig = [[orig_w["tiles"][y][x] & 0x1FF for x in range(width)] for y in range(height)]

    pair_counts = {}
    cells_by_pair = {}
    for y in range(height):
        for x in range(width):
            o = orig[y][x]
            if not is_tree(o): continue
            pat = neighbor_pattern(orig, x, y)
            if pat != args.pattern: continue
            t = ours[y][x]
            key = (o, t)
            pair_counts[key] = pair_counts.get(key, 0) + 1
            cells_by_pair.setdefault(key, []).append((x, y))

    print(f"pattern={args.pattern}")
    pairs = sorted(pair_counts.items(), key=lambda kv: -kv[1])
    total = sum(pair_counts.values())
    matches = sum(c for (o,t), c in pair_counts.items() if o == t)
    print(f"total={total} matches={matches} ({100.0*matches/total:.1f}%)")
    print(f"  {'orig':>5} {'ours':>5} {'count':>5}  {'sample cells'}")
    for (o, t), c in pairs[:args.limit]:
        cells = cells_by_pair[(o, t)][:5]
        cs = " ".join(f"({x},{y})" for x, y in cells)
        marker = "OK" if o == t else "  "
        print(f"  {marker} {o:>5} {t:>5} {c:>5}  {cs}")


if __name__ == "__main__":
    main()
