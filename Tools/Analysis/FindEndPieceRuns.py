"""Find horizontal/vertical runs of tree-edge end-piece tiles in the
generated map: 199/215/235/236/239/360/216 etc. These tiles should occur at
canopy edges with non-tree neighbours; runs of 3+ in a row likely indicate
a placement bug.
"""
from __future__ import annotations
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Lib"))
from cf1_loader import load_map, repo_root

END_PIECES = {199, 215, 216, 235, 236, 239, 360, 154, 237, 251, 380}


def main():
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else (repo_root() / "Run/random.map")
    w = load_map(path)
    if not w:
        print("load failed"); return
    tiles = w["tiles"]; W = w["width"]; H = w["height"]

    print(f"map={path.name} {W}x{H} ({w['prefix']})")
    print("\nVertical runs (tile id, x, y_start..y_end, length):")
    for x in range(W):
        runs = []
        cur_tile = None; cur_start = -1
        for y in range(H):
            t = tiles[y][x] & 0x1FF
            if t in END_PIECES:
                if t == cur_tile:
                    continue
                if cur_tile is not None:
                    if y - cur_start >= 2:
                        runs.append((cur_tile, cur_start, y-1, y-cur_start))
                cur_tile = t; cur_start = y
            else:
                if cur_tile is not None:
                    if y - cur_start >= 2:
                        runs.append((cur_tile, cur_start, y-1, y-cur_start))
                    cur_tile = None
        if cur_tile is not None and H - cur_start >= 2:
            runs.append((cur_tile, cur_start, H-1, H-cur_start))
        for tile, ys, ye, ln in runs:
            if ln >= 3:
                print(f"  x={x:2d} y{ys}..{ye} tile={tile} len={ln}")

    print("\nHorizontal runs of end pieces in same row (any tile):")
    for y in range(H):
        run_xs = []
        for x in range(W):
            t = tiles[y][x] & 0x1FF
            if t in END_PIECES:
                run_xs.append(x)
            else:
                if len(run_xs) >= 3:
                    print(f"  y={y:2d} x{run_xs[0]}..{run_xs[-1]} len={len(run_xs)} tiles={[tiles[y][xx] & 0x1FF for xx in run_xs]}")
                run_xs = []
        if len(run_xs) >= 3:
            print(f"  y={y:2d} x{run_xs[0]}..{run_xs[-1]} len={len(run_xs)} tiles={[tiles[y][xx] & 0x1FF for xx in run_xs]}")


if __name__ == "__main__":
    main()
