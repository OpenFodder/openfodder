"""Audit mapm16 ice map for shallow/snow adjacency artifacts."""
from __future__ import annotations

import sys
from collections import Counter, deque
from pathlib import Path

sys.path.insert(0, str(Path(r"d:/Projects/openfodder/Tools/Lib")))
from cf1_loader import load_map  # noqa: E402

# byCenter from IceTileEdges.js
BY_CENTER = {
    "deep": {86, 88, 97, 100, 101, 102, 103, 104, 105, 106, 107, 108, 109, 110,
             116, 117, 118, 119, 128, 132, 135, 137, 138, 139, 158, 159, 176, 177},
    "ice":  {2, 8, 10, 16, 18, 20, 21, 23, 25, 33, 34, 42, 44, 80, 81, 82, 84,
             85, 87, 89, 91, 92, 93, 94, 96, 99, 113, 129, 131, 148, 150},
    "shallow": {83, 90, 95, 98, 111, 112, 114, 115, 130, 133, 134, 136, 149,
                151, 156, 157, 178, 179},
    "snow": {0, 1, 3, 4, 5, 6, 7, 9, 11, 12, 13, 14, 15, 17, 19, 22, 24, 43,
             45, 62, 63},
}

TILE_TO_CLASS: dict[int, str] = {}
for cls, ids in BY_CENTER.items():
    for tid in ids:
        TILE_TO_CLASS[tid] = cls


def classify(tile_word: int) -> str:
    tid = tile_word & 0x1FF
    return TILE_TO_CLASS.get(tid, "other")


def main() -> None:
    map_path = Path(r"d:/Projects/openfodder/Run/Data/Amiga/mapm16.map")
    world = load_map(map_path)
    if world is None:
        print("FAIL: not a CF1 .map")
        sys.exit(2)

    width = world["width"]
    height = world["height"]
    tiles = world["tiles"]

    # Build class grid
    cls_grid: list[list[str]] = [
        [classify(tiles[y][x]) for x in range(width)] for y in range(height)
    ]

    # 1. counts
    counts = {"snow": 0, "ice": 0, "shallow": 0, "deep": 0, "other": 0}
    for y in range(height):
        for x in range(width):
            counts[cls_grid[y][x]] += 1

    # 2 & 3. shallow with snow cardinal / shallow with ice AND deep cardinals
    shallow_with_snow = 0
    shallow_with_ice_and_deep = 0
    pattern_counter: Counter[str] = Counter()

    for y in range(height):
        for x in range(width):
            if cls_grid[y][x] != "shallow":
                continue
            n = cls_grid[y - 1][x] if y > 0 else "edge"
            s = cls_grid[y + 1][x] if y + 1 < height else "edge"
            w = cls_grid[y][x - 1] if x > 0 else "edge"
            e = cls_grid[y][x + 1] if x + 1 < width else "edge"
            neigh = (n, e, s, w)
            has_snow = "snow" in neigh
            has_ice = "ice" in neigh
            has_deep = "deep" in neigh
            if has_snow:
                shallow_with_snow += 1
                pattern = f"N={n} E={e} S={s} W={w}"
                pattern_counter[pattern] += 1
            if has_ice and has_deep:
                shallow_with_ice_and_deep += 1

    # 4 & 5. BFS thickness for shallow and ice bands
    def avg_thickness(target: str) -> float:
        total = 0.0
        cnt = 0
        for y0 in range(height):
            for x0 in range(width):
                if cls_grid[y0][x0] != target:
                    continue
                cnt += 1
                # BFS for nearest non-target cardinal neighbour, cap radius 5
                dq = deque([(x0, y0, 0)])
                seen = {(x0, y0)}
                found = None
                while dq:
                    x, y, d = dq.popleft()
                    if cls_grid[y][x] != target:
                        found = d
                        break
                    if d >= 5:
                        continue
                    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        nx, ny = x + dx, y + dy
                        if (nx, ny) in seen:
                            continue
                        if nx < 0 or ny < 0 or nx >= width or ny >= height:
                            # Out-of-bounds counts as a non-target neighbour at d+1
                            if found is None:
                                found = d + 1
                            continue
                        seen.add((nx, ny))
                        dq.append((nx, ny, d + 1))
                    if found is not None:
                        break
                if found is None:
                    found = 5
                total += found
                # If we exited inner break above, found might already be set
        return total / cnt if cnt else 0.0

    # Slightly cleaner BFS: find nearest non-target via standard multi-source-style
    def avg_thickness_clean(target: str) -> float:
        total = 0.0
        cnt = 0
        CAP = 5
        for y0 in range(height):
            for x0 in range(width):
                if cls_grid[y0][x0] != target:
                    continue
                cnt += 1
                seen = {(x0, y0)}
                dq = deque([(x0, y0, 0)])
                dist = CAP
                while dq:
                    x, y, d = dq.popleft()
                    if d > 0 and cls_grid[y][x] != target:
                        dist = d
                        break
                    if d >= CAP:
                        continue
                    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        nx, ny = x + dx, y + dy
                        if (nx, ny) in seen:
                            continue
                        if nx < 0 or ny < 0 or nx >= width or ny >= height:
                            # treat OOB as non-target at d+1
                            if d + 1 < dist:
                                dist = d + 1
                            continue
                        seen.add((nx, ny))
                        dq.append((nx, ny, d + 1))
                total += dist
        return total / cnt if cnt else 0.0

    shallow_thickness_avg = avg_thickness_clean("shallow")
    ice_thickness_avg = avg_thickness_clean("ice")

    top5 = pattern_counter.most_common(5)

    import json
    out = {
        "name": "mapm16",
        "counts": counts,
        "shallow_with_snow_cardinal": shallow_with_snow,
        "shallow_with_ice_and_deep": shallow_with_ice_and_deep,
        "shallow_thickness_avg": round(shallow_thickness_avg, 4),
        "ice_thickness_avg": round(ice_thickness_avg, 4),
        "top_snow_shallow_patterns": [{"pattern": p, "count": c} for p, c in top5],
    }
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
