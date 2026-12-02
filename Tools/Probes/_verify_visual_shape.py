"""Skeptically verify the visual-shape-validity stage trace.

Patterns to check across all 16 shipped ice maps:
  A) Singleton tree in water: 1-cell tree component whose 8-neighbours include water.
  B) 1-wide vertical 3+ run "spike" attached to mass at one end only.
  C) 1-wide tree column at x=W-1 of length 3+.
  D) Forest blob touching y=0 (top edge).
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Tools" / "Lib"))

from cf1_loader import load_map  # type: ignore  # noqa: E402
from tile_semantics import build_visual_classifier  # type: ignore  # noqa: E402


SHIPPED_ICE = [
    ROOT / "Run" / "Data" / "Amiga" / f"mapm{n}.map"
    for n in (4, 9, 10, 11, 14, 15, 16, 21, 22, 31, 32, 33, 34, 35, 36)
] + [ROOT / "Run" / "Data" / "AmigaTheOne" / "mapm3.map"]


def is_water(tile_id: int, classifier) -> bool:
    return classifier(tile_id) == "water"


def is_tree(tile_id: int, classifier) -> bool:
    return classifier(tile_id) == "tree"


def build_grid(world: dict, predicate, classifier) -> list[list[bool]]:
    w, h = world["width"], world["height"]
    return [
        [predicate(world["tiles"][y][x] & 0x1FF, classifier) for x in range(w)]
        for y in range(h)
    ]


def find_components(mask: list[list[bool]]) -> list[list[tuple[int, int]]]:
    """4-connected components of True cells."""
    if not mask:
        return []
    h = len(mask)
    w = len(mask[0])
    seen = [[False] * w for _ in range(h)]
    comps: list[list[tuple[int, int]]] = []
    for sy in range(h):
        for sx in range(w):
            if not mask[sy][sx] or seen[sy][sx]:
                continue
            stack = [(sx, sy)]
            seen[sy][sx] = True
            cells: list[tuple[int, int]] = []
            while stack:
                x, y = stack.pop()
                cells.append((x, y))
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < w and 0 <= ny < h and not seen[ny][nx] and mask[ny][nx]:
                        seen[ny][nx] = True
                        stack.append((nx, ny))
            comps.append(cells)
    return comps


def neighbours8(x: int, y: int, w: int, h: int):
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            if dx == 0 and dy == 0:
                continue
            nx, ny = x + dx, y + dy
            if 0 <= nx < w and 0 <= ny < h:
                yield nx, ny


def pattern_a(world, classifier) -> list[tuple[int, int, list[int]]]:
    """Singleton tree (1-cell component) with any water in 8-neighbourhood."""
    w, h = world["width"], world["height"]
    tree_mask = build_grid(world, is_tree, classifier)
    water_mask = build_grid(world, is_water, classifier)
    comps = find_components(tree_mask)
    hits: list[tuple[int, int, list[int]]] = []
    for comp in comps:
        if len(comp) != 1:
            continue
        x, y = comp[0]
        nbrs = []
        has_water = False
        for nx, ny in neighbours8(x, y, w, h):
            tid = world["tiles"][ny][nx] & 0x1FF
            nbrs.append(tid)
            if water_mask[ny][nx]:
                has_water = True
        if has_water:
            hits.append((x, y, nbrs))
    return hits


def pattern_b(world, classifier) -> list[tuple[int, int, int]]:
    """1-wide vertical 3+ tree run, middle cells horizontally isolated,
       attached to a larger mass at exactly one end (top OR bottom)."""
    w, h = world["width"], world["height"]
    tree_mask = build_grid(world, is_tree, classifier)
    hits: list[tuple[int, int, int]] = []

    def horiz_isolated(x: int, y: int) -> bool:
        left = (x - 1 < 0) or not tree_mask[y][x - 1]
        right = (x + 1 >= w) or not tree_mask[y][x + 1]
        return left and right

    for x in range(w):
        y = 0
        while y < h:
            if not tree_mask[y][x]:
                y += 1
                continue
            run_start = y
            while y < h and tree_mask[y][x]:
                y += 1
            run_end = y - 1
            run_len = run_end - run_start + 1
            if run_len < 3:
                continue
            # check middle cells horizontally isolated
            mid_iso = all(horiz_isolated(x, yy) for yy in range(run_start + 1, run_end))
            if not mid_iso:
                continue
            # check that exactly one end attaches to a mass:
            # top end attaches if cell at (x-1,run_start) or (x+1,run_start) is tree, OR (x,run_start-1) which is by def not tree (since run starts there). Use 8-neighborhood at the endpoint excluding the run cells themselves.
            def end_attaches(yy: int) -> bool:
                for nx, ny in neighbours8(x, yy, w, h):
                    if nx == x and run_start <= ny <= run_end:
                        continue  # part of the spike itself
                    if tree_mask[ny][nx]:
                        return True
                return False
            top_attach = end_attaches(run_start)
            bot_attach = end_attaches(run_end)
            if top_attach != bot_attach:  # exactly one end
                hits.append((x, run_start, run_len))
    return hits


def pattern_c(world, classifier) -> list[tuple[int, int, int]]:
    """1-wide tree column at x=W-1 of length 3+ (no neighbour at x=W-2 along the run)."""
    w, h = world["width"], world["height"]
    tree_mask = build_grid(world, is_tree, classifier)
    x = w - 1
    hits: list[tuple[int, int, int]] = []
    y = 0
    while y < h:
        if not tree_mask[y][x]:
            y += 1
            continue
        run_start = y
        while y < h and tree_mask[y][x]:
            y += 1
        run_end = y - 1
        run_len = run_end - run_start + 1
        if run_len < 3:
            continue
        # 1-wide => for every yy in run, (x-1,yy) is NOT tree
        if all((x - 1 < 0) or not tree_mask[yy][x - 1] for yy in range(run_start, run_end + 1)):
            hits.append((x, run_start, run_len))
    return hits


def pattern_d(world, classifier) -> list[dict]:
    """Forest blobs touching y=0 with run length >=3."""
    w, h = world["width"], world["height"]
    tree_mask = build_grid(world, is_tree, classifier)
    comps = find_components(tree_mask)
    # Map each cell to its comp index for size lookup.
    cell_to_comp: dict[tuple[int, int], int] = {}
    for i, comp in enumerate(comps):
        for cell in comp:
            cell_to_comp[cell] = i
    hits: list[dict] = []
    x = 0
    while x < w:
        if not tree_mask[0][x]:
            x += 1
            continue
        run_start = x
        while x < w and tree_mask[0][x]:
            x += 1
        run_end = x - 1
        run_len = run_end - run_start + 1
        comp_id = cell_to_comp.get((run_start, 0))
        comp_size = len(comps[comp_id]) if comp_id is not None else 0
        hits.append({"x": run_start, "len": run_len, "comp_size": comp_size})
    return hits


def main():
    summary = {
        "A": [],
        "B": [],
        "C": [],
        "D": [],
    }
    for path in SHIPPED_ICE:
        if not path.is_file():
            print(f"MISSING: {path}")
            continue
        world = load_map(path)
        if world is None:
            print(f"NOT A MAP: {path}")
            continue
        classifier = build_visual_classifier(world["prefix"], world["sub_variant"])
        a = pattern_a(world, classifier)
        b = pattern_b(world, classifier)
        c = pattern_c(world, classifier)
        d = pattern_d(world, classifier)
        for hit in a:
            summary["A"].append((path.name, hit))
        for hit in b:
            summary["B"].append((path.name, hit))
        for hit in c:
            summary["C"].append((path.name, hit))
        for hit in d:
            summary["D"].append((path.name, hit))

    print("Pattern A: singleton tree with water in 8-neighbourhood")
    print(f"  total hits: {len(summary['A'])}")
    for name, hit in summary["A"]:
        print(f"    {name}: ({hit[0]},{hit[1]}) nbrs={hit[2]}")
    print()
    print("Pattern B: 1-wide vertical 3+ spike attached to mass at exactly one end")
    print(f"  total hits: {len(summary['B'])}")
    for name, (x, y0, length) in summary["B"]:
        print(f"    {name}: x={x} y={y0}..{y0+length-1} len={length}")
    print()
    print("Pattern C: 1-wide tree column at x=W-1 of length 3+")
    print(f"  total hits: {len(summary['C'])}")
    for name, (x, y0, length) in summary["C"]:
        print(f"    {name}: x={x} y={y0}..{y0+length-1} len={length}")
    print()
    print("Pattern D: top-edge tree run at y=0 (any length)")
    print(f"  total runs: {len(summary['D'])}")
    runs3 = [(n, h) for n, h in summary["D"] if h["len"] >= 3]
    print(f"  total runs len>=3: {len(runs3)}")
    runs5 = [(n, h) for n, h in summary["D"] if h["len"] >= 5]
    print(f"  total runs len>=5: {len(runs5)}")
    for name, hit in summary["D"]:
        print(f"    {name}: x={hit['x']} len={hit['len']} comp_size={hit['comp_size']}")


if __name__ == "__main__":
    main()
