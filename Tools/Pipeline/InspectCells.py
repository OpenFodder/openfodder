"""Inspect a small box of generated tiles around a target column.

Usage:
  py Tools/Pipeline/InspectCells.py Run/seed_3156408432_tiles.txt \\
      --charmap Run/icecharmap_3156408432.txt --col 35 --row-start 65 --row-end 75
"""
from __future__ import annotations
import argparse
from pathlib import Path

TREE_TILES = {
    152, 153, 154, 155,
    170, 171, 172, 173, 174, 175,
    190, 191, 192, 193, 194, 195, 196, 197, 198, 199,
    210, 211, 212, 213, 214, 215, 216, 217, 218, 219,
    230, 231, 232, 233, 234, 235, 236, 237, 238, 239,
    251, 360, 380,
}


def parse_csv(path: Path) -> list[list[int]]:
    rows: list[list[int]] = []
    in_block = False
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith("begin generated") or s.startswith("begin generated_"):
            in_block = True
            continue
        if s.startswith("end generated"):
            in_block = False
            continue
        if not in_block:
            continue
        if "," not in s:
            continue
        rows.append([int(x) for x in s.split(",")])
    return rows


def parse_charmap(path: Path) -> list[str]:
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line:
            continue
        if line.startswith("# "):
            continue
        out.append(line)
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("tiles")
    p.add_argument("--charmap")
    p.add_argument("--col", type=int, required=True)
    p.add_argument("--row-start", type=int, required=True)
    p.add_argument("--row-end", type=int, required=True)
    p.add_argument("--xpad", type=int, default=3)
    args = p.parse_args()

    tiles = parse_csv(Path(args.tiles))
    chars = parse_charmap(Path(args.charmap)) if args.charmap else None

    cx = args.col
    x0, x1 = max(0, cx - args.xpad), cx + args.xpad

    print(f"box col {x0}..{x1}, rows {args.row_start}..{args.row_end}")
    if chars:
        print("\nchar map:")
        header = "       " + " ".join(f"{x:>2}" for x in range(x0, x1+1))
        print(header)
        for y in range(args.row_start, args.row_end+1):
            if y >= len(chars):
                break
            row = chars[y]
            cells = [row[x] if x < len(row) else "?" for x in range(x0, x1+1)]
            print(f"  y={y:>2}: " + "  ".join(cells))

    print("\ntiles:")
    header = "       " + " ".join(f"{x:>4}" for x in range(x0, x1+1))
    print(header)
    for y in range(args.row_start, args.row_end+1):
        if y >= len(tiles):
            break
        row = tiles[y]
        cells = []
        for x in range(x0, x1+1):
            t = row[x] if x < len(row) else -1
            mark = "*" if t in TREE_TILES else " "
            cells.append(f"{t:>3}{mark}")
        print(f"  y={y:>2}: " + " ".join(cells))


if __name__ == "__main__":
    main()
