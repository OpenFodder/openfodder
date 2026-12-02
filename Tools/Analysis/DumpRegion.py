"""Dump tile IDs from a rectangular region of Run/random.map.

Usage: python DumpRegion.py x0 y0 x1 y1
"""
from __future__ import annotations
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Lib"))
from cf1_loader import load_map, repo_root


def main():
    if len(sys.argv) < 5:
        print("usage: DumpRegion.py x0 y0 x1 y1 [map]")
        return
    x0 = int(sys.argv[1]); y0 = int(sys.argv[2])
    x1 = int(sys.argv[3]); y1 = int(sys.argv[4])
    path = Path(sys.argv[5]) if len(sys.argv) > 5 else (repo_root() / "Run/random.map")
    w = load_map(path)
    if not w:
        print(f"failed to load {path}"); return
    tiles = w["tiles"]; W = w["width"]; H = w["height"]
    print(f"map={path.name} {w['prefix']} {W}x{H}")
    print(f"region x{x0}..{x1} y{y0}..{y1}")
    # header columns
    cols = list(range(x0, x1 + 1))
    print("       " + " ".join(f"{c:4d}" for c in cols))
    for y in range(y0, y1 + 1):
        if not (0 <= y < H):
            continue
        row = [f"{tiles[y][x] & 0x1FF:4d}" if 0 <= x < W else "  ##" for x in cols]
        print(f"y{y:4d}: " + " ".join(row))


if __name__ == "__main__":
    main()
