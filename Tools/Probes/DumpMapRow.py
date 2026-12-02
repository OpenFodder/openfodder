"""Dump a single row from a .map binary."""
from __future__ import annotations
import argparse, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Lib"))
from cf1_loader import load_map


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("map")
    ap.add_argument("--row", type=int, required=True)
    ap.add_argument("--col-start", type=int, default=0)
    ap.add_argument("--col-end", type=int, default=-1)
    args = ap.parse_args()

    w = load_map(Path(args.map))
    width, height = w["width"], w["height"]
    end = args.col_end if args.col_end >= 0 else width - 1
    print(f"map={Path(args.map).name} row={args.row} cols={args.col_start}..{end} dims={width}x{height}")
    tiles = []
    for x in range(args.col_start, end + 1):
        if x >= width: break
        t = w["tiles"][args.row][x] & 0x1FF
        tiles.append(t)
    print(" ".join(str(t) for t in tiles))


if __name__ == "__main__":
    main()
