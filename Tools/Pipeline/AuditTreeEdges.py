"""Audit canopy edges in a generated tile array.

Scans tree cells whose 8-neighbour pattern indicates a canopy edge (any non-T
neighbour). Flags cells whose tile is in:
  - interior fills {170,171,172,230,231,232} — flat-green, no edges
  - trunk columns  {190,191,192,193,194}     — only valid in vertical chains

These are diagnostic families, not unconditional failures: shipped maps use a
small number of both at exposed positions as part of valid stacks and edge
phrases. Reports each occurrence with its 8-neighbour pattern so generated-map
rates and shapes can be compared with the retail corpus without treating raw
counts as a correctness verdict.
"""
from __future__ import annotations
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Lib"))
from cf1_loader import load_map  # noqa: E402

TREE_TILES = {
    152, 153, 154, 155,
    170, 171, 172, 173, 174, 175,
    190, 191, 192, 193, 194, 195, 196, 197, 198, 199,
    210, 211, 212, 213, 214, 215, 216, 217, 218, 219,
    230, 231, 232, 233, 234, 235, 236, 237, 238, 239,
    251, 360, 380,
}
INTERIOR_FILLS = {170, 171, 172, 230, 231, 232}
TRUNK_COLS    = {190, 191, 192, 193, 194}


def parse_csv(path: Path) -> list[list[int]]:
    rows: list[list[int]] = []
    in_block = False
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith("begin generated"):
            in_block = True
            continue
        if s.startswith("end generated"):
            in_block = False
            continue
        if not in_block or "," not in s:
            continue
        rows.append([int(x) for x in s.split(",")])
    return rows


def load_tiles(path: Path) -> list[list[int]]:
    if path.suffix.lower() == ".map":
        world = load_map(path)
        return [[tile & 0x1FF for tile in row] for row in world["tiles"]]
    return parse_csv(path)


def is_tree(t: int) -> bool:
    return t in TREE_TILES


def load_charmap(path: Path) -> list[str]:
    rows: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if (
            line.startswith("# Ice char map ")
            or line.startswith("# Chars:")
            or line.startswith("# Size:")
            or not line
        ):
            continue
        rows.append(line)
    if rows and any(len(row) != len(rows[0]) for row in rows):
        raise ValueError(f"inconsistent charmap row widths: {path}")
    return rows


def attached_thin_runs(chars: list[str]):
    """Return one-cell-thick tree runs attached to a wider tree body."""
    if not chars:
        return []
    height = len(chars)
    width = len(chars[0])

    def tree(x: int, y: int) -> bool:
        return 0 <= x < width and 0 <= y < height and chars[y][x] in "TLMR"

    runs = []
    for y in range(1, height - 1):
        x = 1
        while x < width - 1:
            if not tree(x, y) or tree(x, y - 1) or tree(x, y + 1):
                x += 1
                continue
            start = x
            while (
                x < width - 1
                and tree(x, y)
                and not tree(x, y - 1)
                and not tree(x, y + 1)
            ):
                x += 1
            if tree(start - 1, y) or tree(x, y):
                runs.append(("horizontal", start, y, x - start))

    for x in range(1, width - 1):
        y = 1
        while y < height - 1:
            if not tree(x, y) or tree(x - 1, y) or tree(x + 1, y):
                y += 1
                continue
            start = y
            while (
                y < height - 1
                and tree(x, y)
                and not tree(x - 1, y)
                and not tree(x + 1, y)
            ):
                y += 1
            if tree(x, start - 1) or tree(x, y):
                runs.append(("vertical", x, start, y - start))
    return runs


def neighbor_pattern(tiles, x, y):
    h = len(tiles)
    w = len(tiles[0])
    offs = [(-1,-1),(0,-1),(1,-1),(-1,0),(1,0),(-1,1),(0,1),(1,1)]
    return "".join(
        "T" if 0 <= x+dx < w and 0 <= y+dy < h and is_tree(tiles[y+dy][x+dx]) else "."
        for dx, dy in offs
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("tiles")
    p.add_argument("--charmap")
    p.add_argument("--limit", type=int, default=30)
    args = p.parse_args()

    tiles = load_tiles(Path(args.tiles))
    h = len(tiles)
    w = len(tiles[0]) if h else 0

    fills = []
    cols = []
    for y in range(h):
        for x in range(w):
            t = tiles[y][x]
            if not is_tree(t):
                continue
            pat = neighbor_pattern(tiles, x, y)
            has_edge = "." in pat
            if not has_edge:
                continue
            if t in INTERIOR_FILLS:
                fills.append((x, y, t, pat))
            elif t in TRUNK_COLS:
                cols.append((x, y, t, pat))

    print(f"interior-fill at edge: {len(fills)}")
    for x, y, t, pat in fills[:args.limit]:
        print(f"  ({x:>3},{y:>3}) tile={t} pat={pat}")

    print(f"\ntrunk-column at edge: {len(cols)}")
    for x, y, t, pat in cols[:args.limit]:
        print(f"  ({x:>3},{y:>3}) tile={t} pat={pat}")

    charmap_path = Path(args.charmap) if args.charmap else None
    if charmap_path is None and Path(args.tiles).suffix.lower() == ".map":
        candidate = Path(args.tiles).with_suffix(".icecharmap.txt")
        if candidate.exists():
            charmap_path = candidate
    if charmap_path and charmap_path.exists():
        runs = attached_thin_runs(load_charmap(charmap_path))
        print(f"\nattached one-cell-thick semantic runs: {len(runs)}")
        for axis, x, y, length in runs[:args.limit]:
            print(f"  ({x:>3},{y:>3}) axis={axis} length={length}")


if __name__ == "__main__":
    main()
