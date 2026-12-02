"""Refined scan: also look at singleton trees independently, dump tile id histogram
near those singletons, dump component shapes for B/C/D patterns to verify."""
from __future__ import annotations
import sys
from pathlib import Path
from collections import Counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Lib"))
from cf1_loader import load_map

TREE_TILES = {152, 153, 154, 155,
              170, 171, 172, 173, 174, 175,
              190, 191, 192, 193, 194, 195, 196, 197, 198, 199,
              210, 211, 212, 213, 214, 215, 216, 217, 218, 219,
              230, 231, 232, 233, 234, 235, 236, 237, 238, 239,
              251, 360, 380}

ICE_CLIFF = {120, 121, 122, 123, 124, 125, 126, 127,
             140, 141, 142, 143, 144, 145, 146, 147,
             160, 161, 162, 163, 164, 165, 166, 167,
             180, 181, 182, 183, 184, 185, 186, 187,
             200, 201, 202, 203, 204, 205, 206, 207,
             168, 188, 208, 228, 169, 189, 209, 229}


def find_tree_components(tiles, w, h):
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


def main():
    repo = Path(__file__).resolve().parents[2]
    dirs = [repo / "Run" / "Data" / "Amiga", repo / "Run" / "Data" / "AmigaTheOne"]

    singleton_neighbor_hist = Counter()
    singletons = []   # (map, x, y, neighbors)
    pattern_b_examples = []  # (map, comp)
    pattern_c_examples = []  # (map, comp)
    pattern_d_examples = []  # (map, comp)
    all_tile_ids = Counter()  # for the universe-of-water diagnosis

    for d in dirs:
        if not d.is_dir():
            continue
        for p in sorted(d.glob("mapm*.map")):
            world = load_map(p)
            if world is None or world["prefix"] != "ice":
                continue
            tiles = world["tiles"]
            w, h = world["width"], world["height"]
            for row in tiles:
                for t in row:
                    all_tile_ids[t & 0x1FF] += 1

            comps = find_tree_components(tiles, w, h)

            for comp in comps:
                if len(comp) == 1:
                    (x, y) = next(iter(comp))
                    nbrs = []
                    for dy in (-1, 0, 1):
                        for dx in (-1, 0, 1):
                            if dx == 0 and dy == 0:
                                continue
                            nx, ny = x+dx, y+dy
                            if 0 <= nx < w and 0 <= ny < h:
                                tt = tiles[ny][nx] & 0x1FF
                                nbrs.append(tt)
                                singleton_neighbor_hist[tt] += 1
                    singletons.append((p.name, x, y, nbrs))

                # Pattern B detection (debug prints later)
                # 1-wide vertical column of 3+ trees with a wider mass on ONE side only
                if len(comp) >= 8:
                    by_x = {}
                    for (cx, cy) in comp:
                        by_x.setdefault(cx, []).append(cy)
                    for cx, cys in by_x.items():
                        if len(cys) < 3:
                            continue
                        cys_sorted = sorted(cys)
                        run = 1; max_run = 1
                        for i in range(1, len(cys_sorted)):
                            if cys_sorted[i] == cys_sorted[i-1] + 1:
                                run += 1; max_run = max(max_run, run)
                            else:
                                run = 1
                        if max_run < 3:
                            continue
                        col_size = len(cys); mass = len(comp)
                        if col_size >= mass: continue
                        if col_size > mass * 0.4: continue
                        ow = 0
                        for y in cys:
                            l = (cx-1, y) in comp
                            r = (cx+1, y) in comp
                            if l ^ r:
                                ow += 1
                        if ow >= 3:
                            pattern_b_examples.append((p.name, cx, cys_sorted[0], cys_sorted[-1], col_size, mass))
                            break

                # Pattern C: trees at x=w-1
                edge = w - 1
                edge_cells = sorted([y for (x, y) in comp if x == edge])
                if len(edge_cells) >= 3:
                    run = 1; max_run = 1
                    for i in range(1, len(edge_cells)):
                        if edge_cells[i] == edge_cells[i-1] + 1:
                            run += 1; max_run = max(max_run, run)
                        else:
                            run = 1
                    if max_run >= 3:
                        ow = sum(1 for y in edge_cells if (edge-1, y) not in comp)
                        if ow >= 3:
                            pattern_c_examples.append((p.name, max_run, len(edge_cells)))

                # Pattern D: top row at y=0 or y=1
                top0 = sorted([x for (x, y) in comp if y == 0])
                top1 = sorted([x for (x, y) in comp if y == 1])
                for ys, top in ((0, top0), (1, top1)):
                    if len(top) < 3: continue
                    run = 1; max_run = 1
                    for i in range(1, len(top)):
                        if top[i] == top[i-1] + 1:
                            run += 1; max_run = max(max_run, run)
                        else:
                            run = 1
                    if max_run >= 3:
                        pattern_d_examples.append((p.name, ys, max_run, len(comp)))
                        break

    print(f"Singleton tree count (size==1 components): {len(singletons)}")
    if singletons:
        print("Sample singletons (map, x, y, neighbor tile ids):")
        for s in singletons[:20]:
            print(f"  {s}")
    print()
    print("Top neighbor tile ids around singletons:")
    for tid, ct in singleton_neighbor_hist.most_common(30):
        print(f"  tile {tid}: {ct}")
    print()
    print(f"Pattern B detections: {len(pattern_b_examples)}")
    for e in pattern_b_examples[:10]:
        print(f"  {e}")
    print()
    print(f"Pattern C detections: {len(pattern_c_examples)}")
    for e in pattern_c_examples[:10]:
        print(f"  {e}")
    print()
    print(f"Pattern D detections: {len(pattern_d_examples)}")
    for e in pattern_d_examples[:10]:
        print(f"  {e}")
    print()
    print("Most-common ice tile IDs across all maps (to identify water IDs):")
    for tid, ct in all_tile_ids.most_common(40):
        print(f"  tile {tid}: {ct}")

if __name__ == "__main__":
    main()
