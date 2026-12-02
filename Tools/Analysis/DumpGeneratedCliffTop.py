"""Dump the cliff-top row + 2 rows above for the cliff in Run/random.map,
so we can see what the generator currently puts above the cliff lip and
compare against shipped distribution from AnalyzeIceCliffTop.py.
"""
from __future__ import annotations
import sys
from pathlib import Path
from collections import Counter

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Lib"))
from cf1_loader import load_map, repo_root

CLIFF_TOP = set(range(120, 128)) | {168, 169}
CLIFF_BODY_R1 = set(range(140, 148)) | {188, 189}

def main():
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else (repo_root() / "Run/random.map")
    w = load_map(target)
    if not w:
        print("could not load", target); return
    print(f"map={target.name} prefix={w['prefix']} {w['width']}x{w['height']}\n")
    tiles = w["tiles"]; W, H = w["width"], w["height"]

    # find cliff top cells
    tops = []
    for y in range(H-1):
        for x in range(W):
            t = tiles[y][x] & 0x1FF
            if t not in CLIFF_TOP: continue
            below = tiles[y+1][x] & 0x1FF
            if below in CLIFF_BODY_R1:
                tops.append((x, y, t))

    print(f"found {len(tops)} cliff-top cells\n")
    if not tops: return

    # group by y, consecutive x
    tops.sort()
    by_y = {}
    for x, y, t in tops:
        by_y.setdefault(y, []).append((x, t))

    # global above-tile distribution
    above_counter = Counter()
    above2_counter = Counter()
    for x, y, t in tops:
        a1 = tiles[y-1][x] & 0x1FF if y-1 >= 0 else None
        a2 = tiles[y-2][x] & 0x1FF if y-2 >= 0 else None
        above_counter[a1] += 1
        above2_counter[a2] += 1

    print("Generated 'above' distribution (top-15):")
    for a, c in above_counter.most_common(15):
        print(f"  above={a}: {c}")
    print()
    print("Generated 'above2' distribution (top-10):")
    for a, c in above2_counter.most_common(10):
        print(f"  above2={a}: {c}")
    print()

    # band visualisation: pick the y with most cliff cells and dump the strip
    main_y = max(by_y, key=lambda y: len(by_y[y]))
    cells = sorted(by_y[main_y])
    xs = [x for x,_ in cells]
    print(f"main band y={main_y}, {len(xs)} cells, x={xs[0]}..{xs[-1]}\n")

    def row_at(y, xs):
        return ' '.join(f'{(tiles[y][x] & 0x1FF):>3d}' if 0 <= y < H else '  -' for x in xs)

    print(f"x:        {' '.join(f'{x:>3d}' for x in xs)}")
    for dy in (-3, -2, -1, 0, 1, 2):
        label = f"y{main_y+dy:+0d}".rjust(7) if dy else f"  top  "
        print(f"{label}:  {row_at(main_y+dy, xs)}")

if __name__ == "__main__":
    main()
