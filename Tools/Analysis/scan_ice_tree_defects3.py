"""Visualize specific tree components to verify patterns B/C/D are real."""
from __future__ import annotations
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Lib"))
from cf1_loader import load_map

TREE_TILES = {152, 153, 154, 155,
              170, 171, 172, 173, 174, 175,
              190, 191, 192, 193, 194, 195, 196, 197, 198, 199,
              210, 211, 212, 213, 214, 215, 216, 217, 218, 219,
              230, 231, 232, 233, 234, 235, 236, 237, 238, 239,
              251, 360, 380}


def find_comps(tiles, w, h):
    visited = [[False]*w for _ in range(h)]
    comps = []
    for sy in range(h):
        for sx in range(w):
            if visited[sy][sx]:
                continue
            t = tiles[sy][sx] & 0x1FF
            if t not in TREE_TILES:
                visited[sy][sx] = True
                continue
            cells = set()
            stack = [(sx, sy)]
            visited[sy][sx] = True
            while stack:
                x, y = stack.pop()
                cells.add((x, y))
                for dx, dy in ((1,0),(-1,0),(0,1),(0,-1)):
                    nx, ny = x+dx, y+dy
                    if 0 <= nx < w and 0 <= ny < h and not visited[ny][nx]:
                        if (tiles[ny][nx] & 0x1FF) in TREE_TILES:
                            visited[ny][nx] = True
                            stack.append((nx, ny))
            comps.append(cells)
    return comps


def render_comp(comp, label):
    xs = [x for (x, y) in comp]
    ys = [y for (x, y) in comp]
    if not xs:
        return
    minx, maxx = min(xs), max(xs)
    miny, maxy = min(ys), max(ys)
    print(f"  comp {label}: x={minx}..{maxx}, y={miny}..{maxy}, size={len(comp)}")
    for y in range(miny, maxy + 1):
        row = ""
        for x in range(minx, maxx + 1):
            row += "T" if (x, y) in comp else "."
        print(f"    {y:3d}: {row}")


def main():
    repo = Path(__file__).resolve().parents[2]

    # Pick a few maps from B detections to inspect
    maps_to_check = [
        ("Amiga", "mapm10.map"),
        ("Amiga", "mapm11.map"),
        ("Amiga", "mapm14.map"),
        ("Amiga", "mapm21.map"),
        ("AmigaTheOne", "mapm3.map"),
    ]
    for sub, name in maps_to_check:
        p = repo / "Run" / "Data" / sub / name
        world = load_map(p)
        if world is None or world["prefix"] != "ice":
            continue
        tiles = world["tiles"]
        w, h = world["width"], world["height"]
        comps = find_comps(tiles, w, h)
        # Sort by size desc, show top 3 biggest plus all <= size 3 (for D and singletons)
        comps_sorted = sorted(comps, key=lambda c: -len(c))
        print(f"\n=== {sub}/{name}  ({w}x{h})  components: {len(comps)} ===")
        # Show first 4 biggest comps
        for i, c in enumerate(comps_sorted[:4]):
            render_comp(c, f"{name}#{i}")

        # Show all singletons (size 1) and tiny comps (size 2-3)
        tiny = [c for c in comps if len(c) <= 3]
        for c in tiny[:5]:
            render_comp(c, f"{name} TINY")

        # Show right-edge comps if any
        for c in comps:
            edge = w - 1
            if any(x == edge for (x, y) in c):
                render_comp(c, f"{name} RIGHT-EDGE")
                break

        # Show top-edge (y=0) comps
        top_comps = [c for c in comps if any(y == 0 for (x, y) in c)]
        for c in top_comps[:2]:
            render_comp(c, f"{name} TOP-EDGE")


if __name__ == "__main__":
    main()
