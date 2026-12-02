"""Six per-map statistics used by the T4.22 style-transfer validator.

All inputs assume a 2D grid of high-level classes (one of
'water'|'land'|'tree'|'decor'|'building'|'cliff'|'other'), produced by
[Tools/Lib/tile_classes.py]. Stats are biome-agnostic — the corpus loader
filters to a single biome before calling these.

Implementations are O(N) over map area unless noted (river curvature is
O(skeleton length) which is roughly O(sqrt(N)) for typical CF1 sizes).
"""

from __future__ import annotations

import math
from collections import deque
from typing import Iterable, Sequence

# Class buckets the stats reason about. Bridges count as land (walkable on
# top of water). Cliffs count as land (impassable but not water).
WATER_CLASSES = {"water"}
NON_WATER_CLASSES = {"land", "tree", "decor", "building", "cliff", "other"}
DECOR_CLASSES = {"tree", "decor"}


def _walk_neighbors(x: int, y: int, w: int, h: int) -> Iterable[tuple[int, int]]:
    if x > 0: yield (x - 1, y)
    if x + 1 < w: yield (x + 1, y)
    if y > 0: yield (x, y - 1)
    if y + 1 < h: yield (x, y + 1)


def water_fraction(grid: Sequence[Sequence[str]]) -> float:
    h = len(grid)
    if h == 0:
        return 0.0
    w = len(grid[0])
    if w == 0:
        return 0.0
    water = sum(1 for row in grid for c in row if c in WATER_CLASSES)
    return water / (w * h)


def land_blob_count(grid: Sequence[Sequence[str]], min_size: int = 1) -> int:
    """Number of 4-connected non-water components with >= min_size cells."""
    h = len(grid)
    if h == 0:
        return 0
    w = len(grid[0])
    visited = [[False] * w for _ in range(h)]
    count = 0
    for sy in range(h):
        for sx in range(w):
            if visited[sy][sx] or grid[sy][sx] in WATER_CLASSES:
                continue
            # BFS
            size = 0
            q = deque([(sx, sy)])
            visited[sy][sx] = True
            while q:
                x, y = q.popleft()
                size += 1
                for nx, ny in _walk_neighbors(x, y, w, h):
                    if visited[ny][nx]:
                        continue
                    if grid[ny][nx] in WATER_CLASSES:
                        continue
                    visited[ny][nx] = True
                    q.append((nx, ny))
            if size >= min_size:
                count += 1
    return count


def building_count(grid: Sequence[Sequence[str]]) -> int:
    """Number of building-class tiles (raw count, not structures)."""
    return sum(1 for row in grid for c in row if c == "building")


def decor_cluster_mean_size(grid: Sequence[Sequence[str]]) -> float:
    """Mean component size of decor (tree+rock+shrub) under 4-connectivity."""
    h = len(grid)
    if h == 0:
        return 0.0
    w = len(grid[0])
    visited = [[False] * w for _ in range(h)]
    sizes: list[int] = []
    for sy in range(h):
        for sx in range(w):
            if visited[sy][sx] or grid[sy][sx] not in DECOR_CLASSES:
                continue
            size = 0
            q = deque([(sx, sy)])
            visited[sy][sx] = True
            while q:
                x, y = q.popleft()
                size += 1
                for nx, ny in _walk_neighbors(x, y, w, h):
                    if visited[ny][nx]:
                        continue
                    if grid[ny][nx] not in DECOR_CLASSES:
                        continue
                    visited[ny][nx] = True
                    q.append((nx, ny))
            sizes.append(size)
    if not sizes:
        return 0.0
    return sum(sizes) / len(sizes)


def coastline_fractal(grid: Sequence[Sequence[str]],
                      epsilons: Sequence[int] = (1, 2, 4, 8, 16)) -> float:
    """Box-counting fractal dimension of the water boundary mask.

    Returns slope of log(N(eps)) vs log(1/eps) — D ≈ 1.0 for a smooth coast,
    D ≈ 1.3+ for a fractal one. Returns 0.0 if no boundary exists.
    """
    h = len(grid)
    if h == 0:
        return 0.0
    w = len(grid[0])

    # Boundary mask: a non-water cell that has a 4-neighbour water cell
    # (or vice versa). Counted once per cell.
    mask = [[False] * w for _ in range(h)]
    any_boundary = False
    for y in range(h):
        for x in range(w):
            cell_water = grid[y][x] in WATER_CLASSES
            for nx, ny in _walk_neighbors(x, y, w, h):
                if (grid[ny][nx] in WATER_CLASSES) != cell_water:
                    mask[y][x] = True
                    any_boundary = True
                    break
    if not any_boundary:
        return 0.0

    # Box-count: how many eps×eps boxes contain at least one boundary cell.
    log_inv_eps: list[float] = []
    log_n: list[float] = []
    for eps in epsilons:
        if eps <= 0:
            continue
        bw = (w + eps - 1) // eps
        bh = (h + eps - 1) // eps
        hits = [[False] * bw for _ in range(bh)]
        n = 0
        for y in range(h):
            for x in range(w):
                if not mask[y][x]:
                    continue
                bx = x // eps
                by = y // eps
                if not hits[by][bx]:
                    hits[by][bx] = True
                    n += 1
        if n == 0:
            continue
        log_inv_eps.append(math.log(1.0 / eps))
        log_n.append(math.log(n))

    if len(log_n) < 2:
        return 0.0

    # Linear least-squares slope.
    mx = sum(log_inv_eps) / len(log_inv_eps)
    my = sum(log_n) / len(log_n)
    num = sum((xi - mx) * (yi - my) for xi, yi in zip(log_inv_eps, log_n))
    den = sum((xi - mx) ** 2 for xi in log_inv_eps)
    return num / den if den > 0 else 0.0


# --- River curvature ---------------------------------------------------------

def _skeletonize(mask: list[list[bool]]) -> list[list[bool]]:
    """Zhang-Suen thinning. Operates on a boolean 2D mask, returns a thinned copy.

    Iterates until no pixel changes. O(area * iterations); CF1 maps are small
    enough (≤4096 cells) that this is well under 1ms per map.
    """
    h = len(mask)
    if h == 0:
        return mask
    w = len(mask[0])
    img = [row[:] for row in mask]

    def _neighbors(x: int, y: int) -> list[bool]:
        # P2..P9 in clockwise order starting from N.
        return [
            img[y - 1][x] if y > 0 else False,                 # P2 N
            img[y - 1][x + 1] if y > 0 and x + 1 < w else False,  # P3 NE
            img[y][x + 1] if x + 1 < w else False,             # P4 E
            img[y + 1][x + 1] if y + 1 < h and x + 1 < w else False,  # P5 SE
            img[y + 1][x] if y + 1 < h else False,             # P6 S
            img[y + 1][x - 1] if y + 1 < h and x > 0 else False,  # P7 SW
            img[y][x - 1] if x > 0 else False,                 # P8 W
            img[y - 1][x - 1] if y > 0 and x > 0 else False,   # P9 NW
        ]

    changed = True
    while changed:
        changed = False
        for step in (0, 1):
            to_clear: list[tuple[int, int]] = []
            for y in range(h):
                for x in range(w):
                    if not img[y][x]:
                        continue
                    nbrs = _neighbors(x, y)
                    b = sum(1 for n in nbrs if n)
                    if b < 2 or b > 6:
                        continue
                    # A: number of 0→1 transitions in P2..P9..P2.
                    a = 0
                    for i in range(8):
                        if (not nbrs[i]) and nbrs[(i + 1) % 8]:
                            a += 1
                    if a != 1:
                        continue
                    P2, P3, P4, P5, P6, P7, P8, P9 = nbrs
                    if step == 0:
                        if P2 and P4 and P6: continue
                        if P4 and P6 and P8: continue
                    else:
                        if P2 and P4 and P8: continue
                        if P2 and P6 and P8: continue
                    to_clear.append((x, y))
            if to_clear:
                changed = True
                for x, y in to_clear:
                    img[y][x] = False
    return img


def river_curvature(grid: Sequence[Sequence[str]]) -> float:
    """Integral of |delta-theta| along the medial axis of the water mask.

    Skeletonizes water → walks each skeleton component as a polyline →
    accumulates absolute discrete-curvature in radians. Returns 0.0 if no
    water is present.
    """
    h = len(grid)
    if h == 0:
        return 0.0
    w = len(grid[0])
    mask = [[grid[y][x] in WATER_CLASSES for x in range(w)] for y in range(h)]

    skel = _skeletonize(mask)

    # Walk: for each skeleton pixel, compute direction vectors to up to 8
    # neighbours and accumulate the angular change between consecutive
    # neighbour pairs. This is a robust approximation that does not need to
    # extract chains — it sums local turning at every skeleton point.
    total = 0.0
    for y in range(h):
        for x in range(w):
            if not skel[y][x]:
                continue
            nbrs: list[tuple[int, int]] = []
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    if dx == 0 and dy == 0:
                        continue
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < w and 0 <= ny < h and skel[ny][nx]:
                        nbrs.append((dx, dy))
            if len(nbrs) < 2:
                continue
            # Pair the two most opposed neighbours (the "through-line" at this
            # point). Curvature = angle between -v1 and v2.
            best = (None, 0.0)
            for i, (ax, ay) in enumerate(nbrs):
                for bx, by in nbrs[i + 1:]:
                    # Angle between (ax,ay) and (bx,by).
                    dot = ax * bx + ay * by
                    la = math.hypot(ax, ay)
                    lb = math.hypot(bx, by)
                    if la == 0 or lb == 0:
                        continue
                    cos_t = max(-1.0, min(1.0, dot / (la * lb)))
                    ang = math.acos(cos_t)
                    if ang > best[1]:
                        best = ((ax, ay, bx, by), ang)
            if best[0] is not None:
                # Curvature = pi - through-angle (0 for straight, pi for U-turn).
                total += math.pi - best[1]
    return total


def all_stats(grid: Sequence[Sequence[str]]) -> dict[str, float]:
    return {
        "water_fraction": water_fraction(grid),
        "land_blob_count": float(land_blob_count(grid)),
        "river_curvature": river_curvature(grid),
        "building_count": float(building_count(grid)),
        "decor_cluster_mean_size": decor_cluster_mean_size(grid),
        "coastline_fractal": coastline_fractal(grid),
    }
