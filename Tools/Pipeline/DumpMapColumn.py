"""Dump a single column from a shipped .map binary."""
from __future__ import annotations
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Lib"))
from cf1_loader import load_map


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("map")
    ap.add_argument("--col", type=int, required=True)
    ap.add_argument("--row-start", type=int, default=0)
    ap.add_argument("--row-end", type=int, default=-1)
    args = ap.parse_args()

    w = load_map(Path(args.map))
    width, height = w["width"], w["height"]
    end = args.row_end if args.row_end >= 0 else height - 1
    print(f"map={Path(args.map).name} col={args.col} rows={args.row_start}..{end}")
    for y in range(args.row_start, end + 1):
        if y >= height: break
        t = w["tiles"][y][args.col] & 0x1FF
        print(f"  y={y:>3}: {t:>4}")


if __name__ == "__main__":
    main()
