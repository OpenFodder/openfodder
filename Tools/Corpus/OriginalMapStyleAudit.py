"""Mine original CF1 jungle/ice map style metrics.

This report is deliberately measurement-only. It combines visual tile classes
from tile_semantics.py with HIT/BHT-derived terrain states, then records map
composition, mapping gaps, object proximity, route context, and broad archetype
labels for retail Amiga originals.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from collections import Counter, deque
from pathlib import Path
from typing import Iterable

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Lib"))

from cf1_loader import load_map, repo_root  # noqa: E402
from subtile_pathing import SubtileNavigator  # noqa: E402
from tile_semantics import FEATURE_NAMES, build_semantics, feature_category, tilegroup_references  # noqa: E402

import TacticsAudit as tactics  # noqa: E402


DEFAULT_VARIANTS = ("jun_sub0", "jun_sub1", "ice_sub0")
VISUAL_CLASSES = ("land", "water", "tree", "decor", "building", "cliff", "other")
PROXIMITY_VISUAL_CLASSES = ("plain", "tree", "water", "cliff", "building", "decor", "other")
PROXIMITY_PASS_CLASSES = (
    "blocked",
    "water",
    "soft_hazard",
    "drop",
    "sinking_ground",
    "mixed_block",
    "mixed_water",
    "mixed_hazard",
    "mixed_drop",
)
OBJECT_GROUPS = (
    "players",
    "enemies",
    "enemy_hazards",
    "pickups",
    "vehicles",
    "human_helicopters",
    "enemy_helicopters",
    "structures",
    "hostages",
    "extraction",
    "civilians",
    "decor",
    "callpads",
    "other",
)
PAIRWISE_GROUPS = (
    ("structures", "pickups"),
    ("structures", "enemies"),
    ("structures", "players"),
    ("pickups", "enemies"),
    ("hostages", "extraction"),
    ("vehicles", "enemies"),
)
ROLE_GROUPS = tuple(tactics.SPRITE_ROLE_GROUPS.keys()) + ("unclassified",)
ROLE_PAIRWISE_GROUPS = (
    ("objective_doors", "mobile_enemies"),
    ("objective_doors", "enemy_turrets"),
    ("objective_doors", "pickups"),
    ("hostages", "extraction"),
    ("human_vehicles", "objective_doors"),
    ("human_helicopters", "objective_doors"),
    ("pickups", "mobile_enemies"),
    ("players", "pickups"),
)

COMPOSITION_ARCHETYPES = {
    "long_jungle_route": {
        "description": "Jungle maps with long objective routes.",
        "sourceLabels": ("long_route",),
        "prefix": "jun",
    },
    "compact_jungle": {
        "description": "Small or short-route jungle maps.",
        "sourceLabels": ("compact",),
        "prefix": "jun",
    },
    "beach_quicksand": {
        "description": "Jungle sub1 or quicksand/beach maps.",
        "sourceLabels": ("beach_or_quicksand",),
    },
    "water_heavy_ice": {
        "description": "Ice maps with large water coverage.",
        "sourceLabels": ("water_heavy_ice",),
        "prefix": "ice",
    },
    "cliff_structure_ice": {
        "description": "Ice maps dominated by cliff and/or structure arenas.",
        "sourceLabels": ("cliff_structure_ice",),
        "prefix": "ice",
    },
    "chokepoint_heavy": {
        "description": "Maps with many hard or soft route chokepoints.",
        "sourceLabels": ("chokepoint_heavy",),
    },
}

TARGET_ROUTE_KEYS = (
    "routeLength",
    "hardChokepointCount",
    "softChokepointCount",
    "laneEstimate",
    "sidePathOpportunityCount",
)
TARGET_OBJECT_GROUPS = ("players", "enemies", "pickups", "vehicles", "structures", "hostages", "extraction", "civilians")
TARGET_PROXIMITY_GROUPS = ("players", "enemies", "pickups", "structures")
TARGET_PROXIMITY_VISUALS = ("plain", "tree", "water", "cliff", "building", "decor")
TARGET_PAIR_KEYS = tuple(f"{left}_to_{right}" for left, right in PAIRWISE_GROUPS)
SPATIAL_OBJECT_GROUPS = ("enemies", "enemy_hazards", "pickups", "vehicles", "human_helicopters", "enemy_helicopters", "structures", "hostages", "extraction", "civilians", "callpads")
ROUTE_PHASES = ("start_zone", "first_contact", "mid_route", "objective_arena", "extraction_exit")
OBJECT_CONTEXT_WINDOWS = (5, 7, 9)
TERRAIN_MOTIF_WINDOWS = (5, 7, 9)
MORPHOLOGY_CLASSES = ("tree", "water", "cliff")
VISUAL_SIGILS = {
    "land": "G",
    "water": "W",
    "tree": "T",
    "decor": "D",
    "building": "B",
    "cliff": "C",
    "other": "?",
}
FLOW_CLUSTER_DISTANCE = 10
FLOW_BRANCH_DISTANCE = 8
FLOW_CONCRETE_OBJECTIVES = {
    "DESTROY ENEMY BUILDINGS",
    "DESTROY FACTORY",
    "DESTROY COMPUTER",
    "RESCUE HOSTAGES",
    "RESCUE HOSTAGE",
    "GET CIVILIAN HOME",
    "PROTECT ALL CIVILIANS",
    "KIDNAP ENEMY LEADER",
}


def r(value: float | int | None, digits: int = 3):
    if value is None:
        return None
    return round(float(value), digits)


def percent(value: float | int | None) -> str:
    if value is None:
        return "n/a"
    return f"{float(value) * 100:.1f}%"


def terrain_variant(world: dict) -> str:
    return f"{world['prefix']}_{world.get('sub_variant') or 'sub0'}"


def tile_id_grid(world: dict) -> list[list[int]]:
    return [[tile & 0x1FF for tile in row] for row in world["tiles"]]


def count_fractions(counts: Counter, total: int) -> dict[str, float]:
    if total <= 0:
        return {}
    return {str(key): r(count / total, 5) for key, count in sorted(counts.items(), key=lambda item: str(item[0]))}


def top_counter(counts: Counter, limit: int = 20) -> list[dict]:
    return [{"id": int(key), "count": int(value)} for key, value in counts.most_common(limit)]


def percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    pos = (len(ordered) - 1) * (pct / 100.0)
    low = math.floor(pos)
    high = math.ceil(pos)
    if low == high:
        return ordered[int(pos)]
    weight = pos - low
    return ordered[low] * (1.0 - weight) + ordered[high] * weight


def range_summary(values: Iterable[float | int | None], digits: int = 3) -> dict:
    cleaned = [float(value) for value in values if isinstance(value, (int, float)) and not isinstance(value, bool)]
    if not cleaned:
        return {
            "n": 0,
            "min": None,
            "p10": None,
            "p25": None,
            "median": None,
            "p75": None,
            "p90": None,
            "max": None,
            "mean": None,
            "targetRange": [None, None],
            "wideRange": [None, None],
        }
    p10 = percentile(cleaned, 10)
    p25 = percentile(cleaned, 25)
    median = percentile(cleaned, 50)
    p75 = percentile(cleaned, 75)
    p90 = percentile(cleaned, 90)
    return {
        "n": len(cleaned),
        "min": r(min(cleaned), digits),
        "p10": r(p10, digits),
        "p25": r(p25, digits),
        "median": r(median, digits),
        "p75": r(p75, digits),
        "p90": r(p90, digits),
        "max": r(max(cleaned), digits),
        "mean": r(statistics.fmean(cleaned), digits),
        "targetRange": [r(p25, digits), r(p75, digits)],
        "wideRange": [r(p10, digits), r(p90, digits)],
    }


def nested_value(item: dict, path: Iterable[str]) -> object | None:
    current: object = item
    for key in path:
        if not isinstance(current, dict) or key not in current:
            return None
        current = current[key]
    return current


def path_range(maps: list[dict], path: Iterable[str], digits: int = 3) -> dict:
    return range_summary((nested_value(item, path) for item in maps), digits)


def hit_summary(semantics, tile_id: int, count: int | None = None) -> dict:
    hit = semantics.hit(tile_id)
    refs = [dict(ref) for ref in tilegroup_references(tile_id)]
    out = {
        "id": int(tile_id),
        "visualClass": semantics.visual_class(tile_id),
        "visualSource": semantics.visual_source(tile_id),
    }
    if count is not None:
        out["count"] = int(count)
    if refs:
        out["tileGroupReferences"] = refs
    target = semantics.swap_target(tile_id)
    if target is not None:
        target_hit = semantics.hit(target)
        out["swapTarget"] = {
            "id": int(target),
            "visualClass": semantics.visual_class(target),
            "visualSource": semantics.visual_source(target),
            "hit": target_hit.hex if target_hit else None,
            "center": target_hit.center_name if target_hit else None,
            "passabilityClass": target_hit.passability_class if target_hit else "unknown",
            "engineWalkable": target_hit.engine_walkable if target_hit else True,
            "dryPassable": target_hit.dry_passable if target_hit else True,
        }
    if not hit:
        out["hit"] = None
        return out
    out.update({
        "hit": hit.hex,
        "dual": hit.dual,
        "primary": hit.primary_name,
        "secondary": hit.secondary_name,
        "center": hit.center_name,
        "passabilityClass": hit.passability_class,
        "engineWalkable": hit.engine_walkable,
        "dryPassable": hit.dry_passable,
        "featureMix": {
            FEATURE_NAMES.get(int(feature), str(feature)): int(value)
            for feature, value in sorted(hit.feature_counts.items())
        },
    })
    return out


def build_grids(world: dict, semantics) -> dict:
    ids = tile_id_grid(world)
    visual = [[semantics.visual_class(tile_id) for tile_id in row] for row in ids]
    passability = [[semantics.passability_class(tile_id) for tile_id in row] for row in ids]
    dry = [[semantics.dry_passable(tile_id) for tile_id in row] for row in ids]
    engine = [[semantics.engine_walkable(tile_id) for tile_id in row] for row in ids]
    return {
        "tileIds": ids,
        "visual": visual,
        "passability": passability,
        "dryPassable": dry,
        "engineWalkable": engine,
    }


def grid_counts(grid: list[list[str]]) -> Counter:
    counts: Counter[str] = Counter()
    for row in grid:
        counts.update(row)
    return counts


def used_tile_counts(tile_ids: list[list[int]]) -> Counter:
    counts: Counter[int] = Counter()
    for row in tile_ids:
        counts.update(row)
    return counts


def terrain_composition(tile_ids: list[list[int]], visual: list[list[str]], passability: list[list[str]], dry: list[list[bool]], engine: list[list[bool]], semantics) -> dict:
    total = sum(len(row) for row in tile_ids)
    visual_counts = grid_counts(visual)
    pass_counts = grid_counts(passability)
    feature_counts: Counter[str] = Counter()
    center_counts: Counter[str] = Counter()
    for row in tile_ids:
        for tile_id in row:
            hit = semantics.hit(tile_id)
            if not hit:
                feature_counts["Unknown"] += 64
                center_counts["Unknown"] += 1
                continue
            for feature, count in hit.feature_counts.items():
                feature_counts[FEATURE_NAMES.get(int(feature), str(feature))] += count
            center_counts[hit.center_name or "Unknown"] += 1
    dry_count = sum(1 for row in dry for value in row if value)
    engine_count = sum(1 for row in engine for value in row if value)
    return {
        "totalCells": total,
        "visualCounts": {key: int(visual_counts.get(key, 0)) for key in VISUAL_CLASSES if visual_counts.get(key, 0)},
        "visualFractions": {key: r(visual_counts.get(key, 0) / total, 5) for key in VISUAL_CLASSES},
        "passabilityCounts": {key: int(value) for key, value in sorted(pass_counts.items())},
        "passabilityFractions": count_fractions(pass_counts, total),
        "hitFeatureFractions": count_fractions(feature_counts, total * 64),
        "centerFeatureFractions": count_fractions(center_counts, total),
        "dryPassableFraction": r(dry_count / total, 5) if total else 0,
        "engineWalkableFraction": r(engine_count / total, 5) if total else 0,
    }


def mapping_gaps(tile_counts: Counter, semantics, total_cells: int) -> dict:
    unknown = Counter({tile_id: count for tile_id, count in tile_counts.items() if semantics.visual_class(tile_id) == "other"})
    unknown_cells = sum(unknown.values())
    return {
        "unknownCellCount": int(unknown_cells),
        "unknownCellFraction": r(unknown_cells / total_cells, 5) if total_cells else 0,
        "unknownTileIdCount": len(unknown),
        "topUnknownTiles": [hit_summary(semantics, tile_id, count) for tile_id, count in unknown.most_common(30)],
    }


def neighbours(point: tuple[int, int], width: int, height: int) -> Iterable[tuple[int, int]]:
    x, y = point
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        nx, ny = x + dx, y + dy
        if 0 <= nx < width and 0 <= ny < height:
            yield nx, ny


def distance_matrix(width: int, height: int, targets: Iterable[tuple[int, int]]) -> list[list[int | None]]:
    matrix: list[list[int | None]] = [[None] * width for _ in range(height)]
    queue: deque[tuple[int, int]] = deque()
    for x, y in targets:
        if 0 <= x < width and 0 <= y < height and matrix[y][x] is None:
            matrix[y][x] = 0
            queue.append((x, y))
    while queue:
        current = queue.popleft()
        current_dist = matrix[current[1]][current[0]]
        for nx, ny in neighbours(current, width, height):
            if matrix[ny][nx] is not None:
                continue
            matrix[ny][nx] = int(current_dist or 0) + 1
            queue.append((nx, ny))
    return matrix


def distance_stats(points: list[tuple[int, int]], matrix: list[list[int | None]]) -> dict:
    if not points:
        return {"count": 0, "reachable": 0, "mean": None, "min": None, "max": None}
    values = []
    for x, y in points:
        if y < 0 or y >= len(matrix) or x < 0 or (matrix and x >= len(matrix[0])):
            continue
        value = matrix[y][x]
        if value is not None:
            values.append(int(value))
    if not values:
        return {"count": len(points), "reachable": 0, "mean": None, "min": None, "max": None}
    return {
        "count": len(points),
        "reachable": len(values),
        "mean": r(statistics.fmean(values), 2),
        "min": int(min(values)),
        "max": int(max(values)),
    }


def record_points(records: list[dict]) -> list[tuple[int, int]]:
    return [tuple(record["tile"]) for record in records]


def pairwise_distance(left: list[tuple[int, int]], right: list[tuple[int, int]]) -> dict:
    if not left or not right:
        return {"leftCount": len(left), "rightCount": len(right), "meanNearest": None, "minNearest": None, "maxNearest": None}
    values = []
    for lx, ly in left:
        best = min(abs(lx - rx) + abs(ly - ry) for rx, ry in right)
        values.append(best)
    return {
        "leftCount": len(left),
        "rightCount": len(right),
        "meanNearest": r(statistics.fmean(values), 2),
        "minNearest": int(min(values)),
        "maxNearest": int(max(values)),
    }


def target_points(visual: list[list[str]], passability: list[list[str]], dry: list[list[bool]]) -> dict[str, list[tuple[int, int]]]:
    targets: dict[str, list[tuple[int, int]]] = {key: [] for key in PROXIMITY_VISUAL_CLASSES}
    targets.update({f"pass_{key}": [] for key in PROXIMITY_PASS_CLASSES})
    for y, row in enumerate(visual):
        for x, cls in enumerate(row):
            if cls in targets:
                targets[cls].append((x, y))
            if cls == "land" and dry[y][x]:
                targets["plain"].append((x, y))
            pass_cls = passability[y][x]
            key = f"pass_{pass_cls}"
            if key in targets:
                targets[key].append((x, y))
    return targets


def proximity_for_groups(
    groups: dict[str, list[dict]],
    group_names: Iterable[str],
    visual: list[list[str]],
    passability: list[list[str]],
    dry: list[list[bool]],
    route: list[tuple[int, int]] | None,
    pairwise_groups: Iterable[tuple[str, str]] = (),
) -> dict:
    height = len(visual)
    width = len(visual[0]) if height else 0
    targets = target_points(visual, passability, dry)
    matrices = {name: distance_matrix(width, height, points) for name, points in targets.items()}
    if route:
        matrices["route"] = distance_matrix(width, height, route)

    out: dict[str, dict] = {}
    for group_name in group_names:
        points = record_points(groups.get(group_name, []))
        entry = {
            "count": len(points),
            "toVisual": {
                name: distance_stats(points, matrices[name])
                for name in PROXIMITY_VISUAL_CLASSES
            },
            "toPassability": {
                name: distance_stats(points, matrices[f"pass_{name}"])
                for name in PROXIMITY_PASS_CLASSES
            },
        }
        if route:
            entry["toRoute"] = distance_stats(points, matrices["route"])
        out[group_name] = entry

    pairs = {}
    for left, right in pairwise_groups:
        pairs[f"{left}_to_{right}"] = pairwise_distance(
            record_points(groups.get(left, [])),
            record_points(groups.get(right, [])),
        )
    out["pairwise"] = pairs
    return out


def object_proximity(groups: dict[str, list[dict]], visual: list[list[str]], passability: list[list[str]], dry: list[list[bool]], route: list[tuple[int, int]] | None) -> dict:
    return proximity_for_groups(groups, OBJECT_GROUPS, visual, passability, dry, route, PAIRWISE_GROUPS)


def sprite_role_proximity(roles: dict[str, list[dict]], visual: list[list[str]], passability: list[list[str]], dry: list[list[bool]], route: list[tuple[int, int]] | None) -> dict:
    return proximity_for_groups(roles, ROLE_GROUPS, visual, passability, dry, route, ROLE_PAIRWISE_GROUPS)


def cells_around_route(route: list[tuple[int, int]], width: int, height: int, radius: int) -> set[tuple[int, int]]:
    cells: set[tuple[int, int]] = set()
    for x, y in route:
        for yy in range(max(0, y - radius), min(height, y + radius + 1)):
            for xx in range(max(0, x - radius), min(width, x + radius + 1)):
                if max(abs(xx - x), abs(yy - y)) <= radius:
                    cells.add((xx, yy))
    return cells


def route_context(route: list[tuple[int, int]] | None, visual: list[list[str]], passability: list[list[str]], dry: list[list[bool]]) -> dict:
    if not route:
        return {
            "hasRoute": False,
            "length": 0,
            "longestPlainRun": 0,
            "bands": {},
        }
    height = len(visual)
    width = len(visual[0]) if height else 0
    longest = 0
    current = 0
    for x, y in route:
        if visual[y][x] == "land" and dry[y][x]:
            current += 1
            longest = max(longest, current)
        else:
            current = 0

    bands = {}
    for radius in (1, 3, 5, 8):
        cells = cells_around_route(route, width, height, radius)
        visual_counts: Counter[str] = Counter()
        pass_counts: Counter[str] = Counter()
        for x, y in cells:
            visual_counts[visual[y][x]] += 1
            pass_counts[passability[y][x]] += 1
        total = len(cells) or 1
        bands[str(radius)] = {
            "cellCount": len(cells),
            "visualFractions": {key: r(visual_counts.get(key, 0) / total, 5) for key in VISUAL_CLASSES},
            "passabilityFractions": count_fractions(pass_counts, total),
        }

    return {
        "hasRoute": True,
        "length": len(route),
        "longestPlainRun": longest,
        "bands": bands,
    }


def visual_passability_summary(cells: Iterable[tuple[int, int]], visual: list[list[str]], passability: list[list[str]], dry: list[list[bool]]) -> dict:
    visual_counts: Counter[str] = Counter()
    pass_counts: Counter[str] = Counter()
    dry_land = 0
    total = 0
    for x, y in cells:
        if y < 0 or y >= len(visual) or x < 0 or (visual and x >= len(visual[0])):
            continue
        total += 1
        visual_counts[visual[y][x]] += 1
        pass_counts[passability[y][x]] += 1
        if visual[y][x] == "land" and dry[y][x]:
            dry_land += 1
    denom = total or 1
    return {
        "cellCount": total,
        "visualCounts": {key: int(visual_counts.get(key, 0)) for key in VISUAL_CLASSES if visual_counts.get(key, 0)},
        "visualFractions": {key: r(visual_counts.get(key, 0) / denom, 5) for key in VISUAL_CLASSES},
        "passabilityFractions": count_fractions(pass_counts, denom),
        "dryLandFraction": r(dry_land / denom, 5),
    }


def window_cells(point: tuple[int, int], size: int, width: int, height: int) -> list[tuple[int, int]]:
    half = size // 2
    x, y = point
    cells = []
    for yy in range(max(0, y - half), min(height, y + half + 1)):
        for xx in range(max(0, x - half), min(width, x + half + 1)):
            cells.append((xx, yy))
    return cells


def visual_window_signature(point: tuple[int, int], size: int, visual: list[list[str]]) -> str:
    height = len(visual)
    width = len(visual[0]) if height else 0
    half = size // 2
    rows = []
    x, y = point
    for yy in range(y - half, y + half + 1):
        chars = []
        for xx in range(x - half, x + half + 1):
            if xx < 0 or yy < 0 or xx >= width or yy >= height:
                chars.append("x")
            else:
                chars.append(VISUAL_SIGILS.get(visual[yy][xx], "?"))
        rows.append("".join(chars))
    return "/".join(rows)


def quantized_motif_signature(point: tuple[int, int], size: int, visual: list[list[str]]) -> str:
    height = len(visual)
    width = len(visual[0]) if height else 0
    cells = window_cells(point, size, width, height)
    counts = Counter(visual[y][x] for x, y in cells)
    total = len(cells) or 1
    center = visual[point[1]][point[0]]
    parts = []
    for cls in VISUAL_CLASSES:
        bucket = round((counts.get(cls, 0) / total) * 10)
        if bucket:
            parts.append(f"{VISUAL_SIGILS.get(cls, '?')}{int(bucket)}")
    return f"{VISUAL_SIGILS.get(center, '?')}:" + ",".join(parts)


def object_context_windows(groups: dict[str, list[dict]], visual: list[list[str]], passability: list[list[str]], dry: list[list[bool]]) -> dict:
    height = len(visual)
    width = len(visual[0]) if height else 0
    out: dict[str, dict] = {}
    for group_name in SPATIAL_OBJECT_GROUPS:
        points = record_points(groups.get(group_name, []))
        group_out: dict[str, dict] = {}
        for size in OBJECT_CONTEXT_WINDOWS:
            all_cells = []
            motifs: Counter[str] = Counter()
            for point in points:
                all_cells.extend(window_cells(point, size, width, height))
                motifs[visual_window_signature(point, size, visual)] += 1
            summary = visual_passability_summary(all_cells, visual, passability, dry)
            summary["objectCount"] = len(points)
            summary["topMotifs"] = [{"signature": key, "count": int(value)} for key, value in motifs.most_common(10)]
            group_out[str(size)] = summary
        out[group_name] = group_out
    return out


def terrain_motif_summary(visual: list[list[str]]) -> dict:
    height = len(visual)
    width = len(visual[0]) if height else 0
    out = {}
    for size in TERRAIN_MOTIF_WINDOWS:
        motifs: Counter[str] = Counter()
        by_center: dict[str, Counter[str]] = {cls: Counter() for cls in VISUAL_CLASSES}
        for y in range(height):
            for x in range(width):
                sig = quantized_motif_signature((x, y), size, visual)
                motifs[sig] += 1
                by_center[visual[y][x]][sig] += 1
        out[str(size)] = {
            "topMotifs": [{"signature": key, "count": int(value)} for key, value in motifs.most_common(30)],
            "topByCenterClass": {
                cls: [{"signature": key, "count": int(value)} for key, value in counter.most_common(12)]
                for cls, counter in by_center.items()
                if counter
            },
        }
    return out


def group_cells(cells: set[tuple[int, int]], width: int, height: int) -> list[set[tuple[int, int]]]:
    components: list[set[tuple[int, int]]] = []
    remaining = set(cells)
    while remaining:
        start = remaining.pop()
        component = {start}
        queue: deque[tuple[int, int]] = deque([start])
        while queue:
            current = queue.popleft()
            for nxt in neighbours(current, width, height):
                if nxt not in remaining:
                    continue
                remaining.remove(nxt)
                component.add(nxt)
                queue.append(nxt)
        components.append(component)
    components.sort(key=len, reverse=True)
    return components


def component_holes(component: set[tuple[int, int]], bounds: tuple[int, int, int, int]) -> int:
    min_x, min_y, max_x, max_y = bounds
    width = max_x - min_x + 1
    height = max_y - min_y + 1
    if width <= 2 or height <= 2:
        return 0
    blocked = {(x - min_x, y - min_y) for x, y in component}
    outside: set[tuple[int, int]] = set()
    queue: deque[tuple[int, int]] = deque()
    for x in range(width):
        for y in (0, height - 1):
            if (x, y) not in blocked and (x, y) not in outside:
                outside.add((x, y))
                queue.append((x, y))
    for y in range(height):
        for x in (0, width - 1):
            if (x, y) not in blocked and (x, y) not in outside:
                outside.add((x, y))
                queue.append((x, y))
    while queue:
        x, y = queue.popleft()
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if nx < 0 or ny < 0 or nx >= width or ny >= height:
                continue
            if (nx, ny) in blocked or (nx, ny) in outside:
                continue
            outside.add((nx, ny))
            queue.append((nx, ny))

    holes = 0
    remaining = {
        (x, y)
        for y in range(height)
        for x in range(width)
        if (x, y) not in blocked and (x, y) not in outside
    }
    while remaining:
        start = remaining.pop()
        holes += 1
        queue = deque([start])
        while queue:
            x, y = queue.popleft()
            for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if (nx, ny) in remaining:
                    remaining.remove((nx, ny))
                    queue.append((nx, ny))
    return holes


def component_metric(component: set[tuple[int, int]], width: int, height: int, route_matrix=None, objective_matrix=None) -> dict:
    xs = [x for x, _ in component]
    ys = [y for _, y in component]
    bounds = (min(xs), min(ys), max(xs), max(ys))
    perimeter = 0
    necks = 0
    route_distances = []
    objective_distances = []
    for x, y in component:
        same_neighbours = 0
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if nx < 0 or ny < 0 or nx >= width or ny >= height or (nx, ny) not in component:
                perimeter += 1
            else:
                same_neighbours += 1
        if same_neighbours <= 2:
            necks += 1
        if route_matrix is not None and route_matrix[y][x] is not None:
            route_distances.append(route_matrix[y][x])
        if objective_matrix is not None and objective_matrix[y][x] is not None:
            objective_distances.append(objective_matrix[y][x])
    area = len(component)
    return {
        "area": area,
        "bounds": list(bounds),
        "center": [r(statistics.fmean(xs), 2), r(statistics.fmean(ys), 2)],
        "perimeter": perimeter,
        "perimeterToArea": r(perimeter / area, 4) if area else 0,
        "neckCells": necks,
        "neckFraction": r(necks / area, 5) if area else 0,
        "holes": component_holes(component, bounds),
        "nearestRoute": min(route_distances) if route_distances else None,
        "nearestObjective": min(objective_distances) if objective_distances else None,
    }


def terrain_morphology(visual: list[list[str]], route: list[tuple[int, int]] | None, objective_points: list[tuple[int, int]]) -> dict:
    height = len(visual)
    width = len(visual[0]) if height else 0
    route_matrix = distance_matrix(width, height, route) if route else None
    objective_matrix = distance_matrix(width, height, objective_points) if objective_points else None
    out = {}
    for cls in MORPHOLOGY_CLASSES:
        cells = {(x, y) for y, row in enumerate(visual) for x, value in enumerate(row) if value == cls}
        components = group_cells(cells, width, height) if cells else []
        metrics = [component_metric(component, width, height, route_matrix, objective_matrix) for component in components]
        out[cls] = {
            "componentCount": len(metrics),
            "totalCells": sum(item["area"] for item in metrics),
            "area": range_summary((item["area"] for item in metrics), 2),
            "perimeterToArea": range_summary((item["perimeterToArea"] for item in metrics), 4),
            "neckFraction": range_summary((item["neckFraction"] for item in metrics), 5),
            "holesPerBlob": range_summary((item["holes"] for item in metrics), 2),
            "nearestRoute": range_summary((item["nearestRoute"] for item in metrics), 2),
            "nearestObjective": range_summary((item["nearestObjective"] for item in metrics), 2),
            "largest": metrics[:8],
        }
    return out


def open_ground_grammar(visual: list[list[str]], dry: list[list[bool]], route: list[tuple[int, int]] | None) -> dict:
    height = len(visual)
    width = len(visual[0]) if height else 0
    plain = {(x, y) for y, row in enumerate(visual) for x, cls in enumerate(row) if cls == "land" and dry[y][x]}
    components = group_cells(plain, width, height) if plain else []
    metrics = [component_metric(component, width, height) for component in components]
    clearing_metrics = [item for item in metrics if item["area"] >= 9]
    non_plain = {(x, y) for y in range(height) for x in range(width) if (x, y) not in plain}
    non_plain_matrix = distance_matrix(width, height, non_plain) if non_plain else None
    widths = []
    if non_plain_matrix is not None:
        for x, y in plain:
            dist = non_plain_matrix[y][x]
            if dist is not None:
                widths.append((dist * 2) + 1)

    clearing_centers = [tuple(item["center"]) for item in clearing_metrics]
    clearing_gaps = []
    for index, left in enumerate(clearing_centers):
        for right in clearing_centers[index + 1:]:
            clearing_gaps.append(abs(left[0] - right[0]) + abs(left[1] - right[1]))

    route_plain_segments = []
    route_transitions = 0
    if route:
        current = 0
        last_plain = None
        for x, y in route:
            is_plain = (x, y) in plain
            if last_plain is not None and is_plain != last_plain:
                route_transitions += 1
            last_plain = is_plain
            if is_plain:
                current += 1
            elif current:
                route_plain_segments.append(current)
                current = 0
        if current:
            route_plain_segments.append(current)

    return {
        "plainComponentCount": len(metrics),
        "clearingCount": len(clearing_metrics),
        "plainArea": range_summary((item["area"] for item in metrics), 2),
        "clearingArea": range_summary((item["area"] for item in clearing_metrics), 2),
        "corridorWidth": range_summary(widths, 2),
        "clearingGap": range_summary(clearing_gaps, 2),
        "routePlainSegments": range_summary(route_plain_segments, 2),
        "routePlainInterruptionCount": route_transitions,
        "routePlainInterruptionRate": r(route_transitions / max(1, (len(route) - 1)), 5) if route else None,
        "largestClearings": clearing_metrics[:8],
    }


def cluster_points(points: list[tuple[int, int]], max_distance: int = 10) -> list[list[tuple[int, int]]]:
    remaining = set(points)
    clusters: list[list[tuple[int, int]]] = []
    while remaining:
        start = remaining.pop()
        cluster = [start]
        queue = deque([start])
        while queue:
            current = queue.popleft()
            linked = [p for p in remaining if abs(p[0] - current[0]) + abs(p[1] - current[1]) <= max_distance]
            for point in linked:
                remaining.remove(point)
                cluster.append(point)
                queue.append(point)
        clusters.append(cluster)
    clusters.sort(key=len, reverse=True)
    return clusters


def count_points_near(points: list[tuple[int, int]], cells: set[tuple[int, int]]) -> int:
    return sum(1 for point in points if point in cells)


def nearest_point_distance(point: tuple[int, int], candidates: list[tuple[int, int]]) -> int | None:
    if not candidates:
        return None
    return min(abs(point[0] - x) + abs(point[1] - y) for x, y in candidates)


def structure_arena_templates(groups: dict[str, list[dict]], visual: list[list[str]], passability: list[list[str]], dry: list[list[bool]], objective_points: list[tuple[int, int]]) -> dict:
    height = len(visual)
    width = len(visual[0]) if height else 0
    structures = record_points(groups.get("structures", []))
    clusters = cluster_points(structures, 10)
    terrain_targets = target_points(visual, passability, dry)
    enemy_points = record_points(groups.get("enemies", [])) + record_points(groups.get("enemy_hazards", []))
    pickup_points = record_points(groups.get("pickups", []))
    vehicle_points = record_points(groups.get("vehicles", []))
    arenas = []
    for cluster in clusters:
        cx = round(statistics.fmean(x for x, _ in cluster))
        cy = round(statistics.fmean(y for _, y in cluster))
        cells = set(window_cells((cx, cy), 17, width, height))
        summary = visual_passability_summary(cells, visual, passability, dry)
        summary.update({
            "structureCount": len(cluster),
            "center": [cx, cy],
            "bounds": [
                min(x for x, _ in cluster),
                min(y for _, y in cluster),
                max(x for x, _ in cluster),
                max(y for _, y in cluster),
            ],
            "clearingCells": sum(1 for x, y in cells if visual[y][x] == "land" and dry[y][x]),
            "enemyCount": count_points_near(enemy_points, cells),
            "pickupCount": count_points_near(pickup_points, cells),
            "vehicleCount": count_points_near(vehicle_points, cells),
            "objectiveCount": count_points_near(objective_points, cells),
            "nearestTree": nearest_point_distance((cx, cy), terrain_targets.get("tree", [])),
            "nearestWater": nearest_point_distance((cx, cy), terrain_targets.get("water", [])),
            "nearestCliff": nearest_point_distance((cx, cy), terrain_targets.get("cliff", [])),
            "nearestPlain": nearest_point_distance((cx, cy), terrain_targets.get("plain", [])),
        })
        arenas.append(summary)
    return {
        "arenaCount": len(arenas),
        "clusterSize": range_summary((arena["structureCount"] for arena in arenas), 2),
        "clearingCells": range_summary((arena["clearingCells"] for arena in arenas), 2),
        "enemyCount": range_summary((arena["enemyCount"] for arena in arenas), 2),
        "pickupCount": range_summary((arena["pickupCount"] for arena in arenas), 2),
        "nearestTree": range_summary((arena["nearestTree"] for arena in arenas), 2),
        "nearestWater": range_summary((arena["nearestWater"] for arena in arenas), 2),
        "nearestCliff": range_summary((arena["nearestCliff"] for arena in arenas), 2),
        "arenas": arenas[:12],
    }


def nearest_route_index(route: list[tuple[int, int]], points: list[tuple[int, int]]) -> int | None:
    if not route or not points:
        return None
    best_index = None
    best_distance = None
    for index, cell in enumerate(route):
        for point in points:
            dist = abs(cell[0] - point[0]) + abs(cell[1] - point[1])
            if best_distance is None or dist < best_distance:
                best_distance = dist
                best_index = index
    return best_index


def route_slice(route: list[tuple[int, int]], start_fraction: float, end_fraction: float) -> tuple[int, int, list[tuple[int, int]]]:
    if not route:
        return 0, 0, []
    last = len(route) - 1
    start = max(0, min(last, round(last * start_fraction)))
    end = max(start, min(last, round(last * end_fraction)))
    return start, end, route[start:end + 1]


def route_phase_metrics(route: list[tuple[int, int]] | None, groups: dict[str, list[dict]], objective_points: list[tuple[int, int]], visual: list[list[str]], passability: list[list[str]], dry: list[list[bool]]) -> dict:
    if not route:
        return {phase: {"hasPhase": False} for phase in ROUTE_PHASES}
    height = len(visual)
    width = len(visual[0]) if height else 0
    enemy_points = record_points(groups.get("enemies", [])) + record_points(groups.get("enemy_hazards", [])) + record_points(groups.get("vehicles", []))
    extraction_points = record_points(groups.get("extraction", []))
    first_contact = nearest_route_index(route, enemy_points)
    extraction = nearest_route_index(route, extraction_points)
    objective = nearest_route_index(route, objective_points)
    span = max(3, round(len(route) * 0.10))

    phase_ranges: dict[str, tuple[int, int]] = {}
    start, end, _ = route_slice(route, 0, 0.15)
    phase_ranges["start_zone"] = (start, end)
    if first_contact is None:
        start, end, _ = route_slice(route, 0.15, 0.35)
        phase_ranges["first_contact"] = (start, end)
    else:
        phase_ranges["first_contact"] = (max(0, first_contact - span), min(len(route) - 1, first_contact + span))
    start, end, _ = route_slice(route, 0.35, 0.65)
    phase_ranges["mid_route"] = (start, end)
    if objective is None:
        start, end, _ = route_slice(route, 0.75, 1.0)
        phase_ranges["objective_arena"] = (start, end)
    else:
        phase_ranges["objective_arena"] = (max(0, objective - span), min(len(route) - 1, objective + span))
    if extraction is None:
        start, end, _ = route_slice(route, 0.9, 1.0)
        phase_ranges["extraction_exit"] = (start, end)
    else:
        phase_ranges["extraction_exit"] = (max(0, extraction - span), min(len(route) - 1, extraction + span))

    out = {}
    for phase, (start, end) in phase_ranges.items():
        cells = route[start:end + 1]
        band = cells_around_route(cells, width, height, 6)
        summary = visual_passability_summary(band, visual, passability, dry)
        summary.update({
            "hasPhase": True,
            "routeIndexRange": [start, end],
            "routeFractionRange": [r(start / max(1, len(route) - 1), 3), r(end / max(1, len(route) - 1), 3)],
            "routeCellCount": len(cells),
            "bandRadius": 6,
            "objectCounts": {
                group_name: count_points_near(record_points(groups.get(group_name, [])), band)
                for group_name in SPATIAL_OBJECT_GROUPS
            },
        })
        out[phase] = summary
    return out


def objective_grammar_labels(campaign: dict, sprite_group_counts: dict[str, int]) -> list[str]:
    objectives = set(campaign.get("objectives", []))
    labels = []
    if "DESTROY ENEMY BUILDINGS" in objectives:
        labels.append("destroy_buildings")
    if "RESCUE HOSTAGES" in objectives or "RESCUE HOSTAGE" in objectives:
        labels.append("rescue_hostages")
    if "GET CIVILIAN HOME" in objectives:
        labels.append("civilian_delivery")
    if not labels and sprite_group_counts.get("enemies", 0) >= 6:
        labels.append("enemy_heavy")
    if not labels:
        labels.append("objective_unknown")
    return labels


def records_for_points(records: list[dict], points: list[tuple[int, int]]) -> list[dict]:
    point_counts = Counter(points)
    out = []
    for record in records:
        point = tuple(record["tile"])
        if point_counts.get(point, 0) <= 0:
            continue
        out.append(record)
        point_counts[point] -= 1
    return out


def goal_node(kind: str, objective: str, index: int, records: list[dict], points: list[tuple[int, int]], pathfinder) -> dict:
    center = (
        int(round(statistics.fmean(x for x, _ in points))),
        int(round(statistics.fmean(y for _, y in points))),
    )
    route_point = pathfinder.nearest_walkable(center)
    type_counts = Counter(int(record["type"]) for record in records)
    return {
        "kind": kind,
        "objective": objective,
        "index": index,
        "label": f"{kind}_{index + 1}",
        "center": [center[0], center[1]],
        "routePoint": list(route_point) if route_point else None,
        "count": len(points),
        "spriteTypes": {
            f"{tactics.SPRITE_NAMES.get(sprite_type, f'type_{sprite_type}')}({sprite_type})": int(count)
            for sprite_type, count in sorted(type_counts.items())
        },
        "tiles": [[x, y] for x, y in sorted(points)],
    }


def cluster_goal_nodes(kind: str, objective: str, records: list[dict], pathfinder, max_distance: int = FLOW_CLUSTER_DISTANCE) -> list[dict]:
    points = record_points(records)
    if not points:
        return []
    clusters = cluster_points(points, max_distance)
    nodes = []
    for index, cluster in enumerate(clusters):
        cluster_records = records_for_points(records, cluster)
        nodes.append(goal_node(kind, objective, index, cluster_records, cluster, pathfinder))
    return nodes


def goal_sort_distance(current: tuple[int, int] | None, goal: dict, pathfinder, fallback_pathfinder=None) -> tuple[int, int]:
    target = tuple(goal["routePoint"]) if goal.get("routePoint") else None
    if not current or not target:
        center = tuple(goal["center"])
        return (10_000, abs((current or (0, 0))[0] - center[0]) + abs((current or (0, 0))[1] - center[1]))
    path = pathfinder.shortest_path(current, target)
    if path:
        return (len(path), 0)
    coarse = pathfinder.coarse_shortest_path(current, target)
    if coarse:
        return (len(coarse), 1)
    if fallback_pathfinder:
        fallback = fallback_pathfinder.shortest_path(current, target)
        if fallback:
            return (len(fallback), 2)
        fallback_coarse = fallback_pathfinder.coarse_shortest_path(current, target)
        if fallback_coarse:
            return (len(fallback_coarse), 3)
    return (10_000, abs(current[0] - target[0]) + abs(current[1] - target[1]))


def order_goal_nodes(goals: list[dict], start: tuple[int, int] | None, pathfinder, fallback_pathfinder=None) -> list[dict]:
    remaining = list(goals)
    ordered = []
    current = start
    while remaining:
        remaining.sort(key=lambda goal: goal_sort_distance(current, goal, pathfinder, fallback_pathfinder))
        goal = remaining.pop(0)
        ordered.append(goal)
        if goal.get("routePoint"):
            current = tuple(goal["routePoint"])
    return ordered


def objective_goal_sets(groups: dict[str, list[dict]], campaign: dict, pathfinder) -> tuple[list[dict], list[dict], list[dict], list[str]]:
    objectives = list(campaign.get("objectives", []))
    issues = []
    kill_enemy_requested = False
    primary: list[dict] = []
    pressure: list[dict] = []
    support: list[dict] = []
    support.extend(cluster_goal_nodes("vehicle_cluster", "VEHICLES", groups.get("vehicles", []), pathfinder))
    support.extend(cluster_goal_nodes("helicopter_cluster", "HELICOPTERS", groups.get("human_helicopters", []), pathfinder))

    enemy_records = tactics.enemy_goal_records(groups.get("enemies", []))
    enemy_nodes = cluster_goal_nodes("enemy_cluster", "KILL ALL ENEMY", enemy_records, pathfinder)
    structure_records = tactics.destroy_building_records(groups.get("structures", []))
    structure_nodes_by_objective = {
        objective: cluster_goal_nodes("structure_cluster", objective, structure_records, pathfinder)
        for objective in ("DESTROY ENEMY BUILDINGS", "DESTROY FACTORY", "DESTROY COMPUTER")
    }

    for objective in objectives:
        if objective == "KILL ALL ENEMY":
            kill_enemy_requested = True
            continue
        if objective in structure_nodes_by_objective:
            nodes = structure_nodes_by_objective[objective]
            if nodes:
                primary.extend(nodes)
            else:
                issues.append(f"objective_already_clear:{objective}:no_runtime_targets")
            continue
        if objective in {"RESCUE HOSTAGES", "RESCUE HOSTAGE"}:
            hostages = cluster_goal_nodes("hostage_cluster", objective, groups.get("hostages", []), pathfinder)
            extraction = cluster_goal_nodes("extraction_zone", "EXTRACTION", groups.get("extraction", []), pathfinder)
            primary.extend(hostages)
            primary.extend(extraction)
            if not extraction:
                issues.append("rescue_objective_without_extraction_sprite")
            continue
        if objective == "GET CIVILIAN HOME":
            civilians = cluster_goal_nodes("civilian_cluster", objective, groups.get("civilians", []), pathfinder)
            homes = cluster_goal_nodes("civilian_home", objective, tactics.civilian_home_records(groups.get("structures", [])), pathfinder)
            primary.extend(civilians)
            primary.extend(homes)
            if not homes:
                issues.append("civilian_delivery_without_home")
            if not civilians:
                issues.append("civilian_delivery_without_civilian")
            continue
        if objective == "PROTECT ALL CIVILIANS":
            primary.extend(cluster_goal_nodes("civilian_protect", objective, groups.get("civilians", []), pathfinder))
            continue
        if objective == "KIDNAP ENEMY LEADER":
            leaders = [record for record in groups.get("enemies", []) if int(record["type"]) == 106]
            primary.extend(cluster_goal_nodes("enemy_leader", objective, leaders or groups.get("enemies", []), pathfinder))
            continue
        issues.append(f"unhandled_objective:{objective}")

    if kill_enemy_requested:
        if primary:
            pressure.extend(enemy_nodes)
        else:
            primary.extend(order_goal_nodes(enemy_nodes, None, pathfinder))

    if not objectives:
        issues.append("missing_campaign_objectives")
    if not primary:
        fallback = enemy_nodes or structure_nodes_by_objective.get("DESTROY ENEMY BUILDINGS", []) or support
        primary.extend(fallback)
        if fallback:
            issues.append("used_fallback_goals")
        else:
            issues.append("no_objective_goals_found")

    return primary, pressure, support, issues


def leg_route_context(path: list[tuple[int, int]] | None, visual: list[list[str]], passability: list[list[str]], dry: list[list[bool]], groups: dict[str, list[dict]]) -> dict:
    if not path:
        return {"hasRoute": False}
    height = len(visual)
    width = len(visual[0]) if height else 0
    band = cells_around_route(path, width, height, 6)
    summary = visual_passability_summary(band, visual, passability, dry)
    summary.update({
        "hasRoute": True,
        "routeCellCount": len(path),
        "bandRadius": 6,
        "objectCounts": {
            group_name: count_points_near(record_points(groups.get(group_name, [])), band)
            for group_name in SPATIAL_OBJECT_GROUPS
        },
    })
    return summary


def leg_phase_context(path: list[tuple[int, int]] | None, visual: list[list[str]], passability: list[list[str]], dry: list[list[bool]], groups: dict[str, list[dict]]) -> dict:
    if not path:
        return {phase: {"hasRoute": False} for phase in ("leg_start", "leg_mid", "leg_end")}
    phases = {
        "leg_start": (0.0, 0.33),
        "leg_mid": (0.33, 0.66),
        "leg_end": (0.66, 1.0),
    }
    out = {}
    for phase, (start_fraction, end_fraction) in phases.items():
        _, _, cells = route_slice(path, start_fraction, end_fraction)
        out[phase] = leg_route_context(cells, visual, passability, dry, groups)
    return out


def goal_public(goal: dict | None) -> dict | None:
    if goal is None:
        return None
    return {
        "kind": goal.get("kind"),
        "objective": goal.get("objective"),
        "label": goal.get("label"),
        "center": goal.get("center"),
        "routePoint": goal.get("routePoint"),
        "count": goal.get("count"),
        "spriteTypes": goal.get("spriteTypes", {}),
    }


def branch_candidates(goals: list[dict], route: list[tuple[int, int]] | None, width: int, height: int) -> list[dict]:
    if not route:
        return []
    matrix = distance_matrix(width, height, route)
    out = []
    for goal in goals:
        point = tuple(goal["routePoint"]) if goal.get("routePoint") else tuple(goal["center"])
        if point[1] < 0 or point[1] >= height or point[0] < 0 or point[0] >= width:
            continue
        dist = matrix[point[1]][point[0]]
        if dist is None or dist > FLOW_BRANCH_DISTANCE:
            continue
        item = goal_public(goal) or {}
        item["nearestRouteDistance"] = int(dist)
        out.append(item)
    out.sort(key=lambda item: (item.get("nearestRouteDistance", 999), item.get("kind", "")))
    return out


def straight_tile_path(start: tuple[int, int], end: tuple[int, int]) -> list[tuple[int, int]]:
    steps = max(abs(end[0] - start[0]), abs(end[1] - start[1]))
    if steps <= 0:
        return [start]
    path = []
    previous = None
    for step in range(steps + 1):
        x = int(round(start[0] + ((end[0] - start[0]) * step / steps)))
        y = int(round(start[1] + ((end[1] - start[1]) * step / steps)))
        point = (x, y)
        if point != previous:
            path.append(point)
            previous = point
    return path


def jump_ramp_points(tile_ids: list[list[int]], semantics) -> list[tuple[int, int]]:
    points = []
    for y, row in enumerate(tile_ids):
        for x, tile_id in enumerate(row):
            hit = semantics.hit(tile_id)
            if hit and (hit.center_feature == 14 or hit.feature_counts.get(14, 0)):
                points.append((x, y))
    return points


def breakable_terrain(world: dict, semantics) -> tuple[dict, dict]:
    rows: list[list[int]] = []
    records = []
    walkable_records = []
    for y, row in enumerate(world["tiles"]):
        out_row = []
        for x, raw_tile in enumerate(row):
            tile_id = raw_tile & 0x1FF
            target = semantics.swap_target(tile_id)
            source_hit = semantics.hit(tile_id)
            target_hit = semantics.hit(target) if target is not None else None
            if target is not None and target_hit:
                record = {
                    "tile": [x, y],
                    "sourceTileId": tile_id,
                    "targetTileId": target,
                    "sourceVisual": semantics.visual_class(tile_id),
                    "targetVisual": semantics.visual_class(target),
                    "sourcePassability": source_hit.passability_class if source_hit else "unknown",
                    "targetPassability": target_hit.passability_class,
                    "sourceEngineWalkable": source_hit.engine_walkable if source_hit else True,
                    "targetEngineWalkable": target_hit.engine_walkable,
                }
                records.append(record)
            if target is not None and target_hit and target_hit.engine_walkable:
                out_row.append(target)
                walkable_records.append(record)
            else:
                out_row.append(raw_tile)
        rows.append(out_row)

    swapped = dict(world)
    swapped["tiles"] = rows
    top_swaps = [
        {
            "sourceTileId": source,
            "targetTileId": target,
            "count": count,
        }
        for (source, target), count in Counter((item["sourceTileId"], item["targetTileId"]) for item in records).most_common(20)
    ]
    top_walkable_swaps = [
        {
            "sourceTileId": source,
            "targetTileId": target,
            "count": count,
        }
        for (source, target), count in Counter((item["sourceTileId"], item["targetTileId"]) for item in walkable_records).most_common(20)
    ]
    summary = {
        "swapTileCount": len(records),
        "breakableWalkableTileCount": len(walkable_records),
        "nonWalkableSwapTileCount": len(records) - len(walkable_records),
        "topSwaps": top_swaps,
        "topBreakableSwaps": top_walkable_swaps,
        "swapTiles": records[:256],
        "breakableTiles": walkable_records[:256],
    }
    return swapped, summary


def terrain_dynamic_context(
    dynamics: dict,
    width: int,
    height: int,
    route: list[tuple[int, int]] | None,
    objective_points: list[tuple[int, int]],
    context_points: dict[str, list[tuple[int, int]]] | None = None,
) -> dict:
    route_matrix = distance_matrix(width, height, route) if route else None
    objective_matrix = distance_matrix(width, height, objective_points) if objective_points else None
    context_matrices = {
        key: distance_matrix(width, height, points)
        for key, points in (context_points or {}).items()
        if points
    }

    def enrich(records: list[dict]) -> list[dict]:
        out = []
        for record in records:
            item = dict(record)
            x, y = item["tile"]
            if route_matrix:
                item["nearestRoute"] = route_matrix[y][x]
            else:
                item["nearestRoute"] = None
            if objective_matrix:
                item["nearestObjective"] = objective_matrix[y][x]
            else:
                item["nearestObjective"] = None
            for key, matrix in context_matrices.items():
                item[f"nearest{key[0].upper()}{key[1:]}"] = matrix[y][x]
            out.append(item)
        return out

    all_records = enrich(dynamics.get("swapTiles", []))
    walkable_records = enrich(dynamics.get("breakableTiles", []))

    def values(records: list[dict], key: str) -> list[int]:
        return [int(item[key]) for item in records if item.get(key) is not None]

    def near_counts(records: list[dict], key: str) -> dict:
        return {
            str(radius): sum(1 for item in records if item.get(key) is not None and int(item[key]) <= radius)
            for radius in (0, 1, 3, 6, 10)
        }

    def pair_rows(records: list[dict]) -> list[dict]:
        counter = Counter((int(item["sourceTileId"]), int(item["targetTileId"])) for item in records)
        rows = []
        for (source, target), count in counter.most_common(20):
            members = [item for item in records if int(item["sourceTileId"]) == source and int(item["targetTileId"]) == target]
            rows.append({
                "sourceTileId": source,
                "targetTileId": target,
                "count": int(count),
                "nearestRoute": range_summary(values(members, "nearestRoute"), 2),
                "nearestObjective": range_summary(values(members, "nearestObjective"), 2),
                "nearestStructure": range_summary(values(members, "nearestStructure"), 2),
                "nearestEnemy": range_summary(values(members, "nearestEnemy"), 2),
                "nearestPickup": range_summary(values(members, "nearestPickup"), 2),
                "sourceVisual": Counter(str(item.get("sourceVisual", "unknown")) for item in members).most_common(1)[0][0],
                "targetVisual": Counter(str(item.get("targetVisual", "unknown")) for item in members).most_common(1)[0][0],
            })
        return rows

    out = dict(dynamics)
    out.update({
        "swapTiles": all_records,
        "breakableTiles": walkable_records,
        "swapProximity": {
            "nearestRoute": range_summary(values(all_records, "nearestRoute"), 2),
            "nearestObjective": range_summary(values(all_records, "nearestObjective"), 2),
            "nearestStructure": range_summary(values(all_records, "nearestStructure"), 2),
            "nearestEnemy": range_summary(values(all_records, "nearestEnemy"), 2),
            "nearestPickup": range_summary(values(all_records, "nearestPickup"), 2),
            "nearRouteCounts": near_counts(all_records, "nearestRoute"),
            "nearObjectiveCounts": near_counts(all_records, "nearestObjective"),
        },
        "breakableProximity": {
            "nearestRoute": range_summary(values(walkable_records, "nearestRoute"), 2),
            "nearestObjective": range_summary(values(walkable_records, "nearestObjective"), 2),
            "nearestStructure": range_summary(values(walkable_records, "nearestStructure"), 2),
            "nearestEnemy": range_summary(values(walkable_records, "nearestEnemy"), 2),
            "nearestPickup": range_summary(values(walkable_records, "nearestPickup"), 2),
            "nearRouteCounts": near_counts(walkable_records, "nearestRoute"),
            "nearObjectiveCounts": near_counts(walkable_records, "nearestObjective"),
        },
        "swapPairs": pair_rows(all_records),
        "breakablePairs": pair_rows(walkable_records),
        "routeAdjacentBreakableTiles": [item for item in walkable_records if item.get("nearestRoute") is not None and int(item["nearestRoute"]) <= 3][:64],
        "objectiveAdjacentBreakableTiles": [item for item in walkable_records if item.get("nearestObjective") is not None and int(item["nearestObjective"]) <= 6][:64],
    })
    return out


def mobility_access(records: list[dict], start: tuple[int, int] | None, pathfinder) -> list[dict]:
    out = []
    if not start:
        return out
    for record in records:
        point = pathfinder.nearest_walkable(tuple(record["tile"]))
        path = pathfinder.shortest_path(start, point) if point else None
        coarse_path = pathfinder.coarse_shortest_path(start, point) if point else None
        out.append({
            "type": int(record["type"]),
            "name": record.get("name", tactics.SPRITE_NAMES.get(int(record["type"]), f"type_{record['type']}")),
            "tile": record["tile"],
            "routePoint": list(point) if point else None,
            "reachableFromStart": bool(path),
            "pathFromStartLength": len(path) if path else 0,
            "coarseReachableFromStart": bool(coarse_path),
            "coarsePathFromStartLength": len(coarse_path) if coarse_path else 0,
            "_routePointTuple": point,
            "_pathFromStart": path,
            "_coarsePathFromStart": coarse_path,
        })
    out.sort(key=lambda item: (
        not item["reachableFromStart"],
        not item["coarseReachableFromStart"],
        item["pathFromStartLength"] or item["coarsePathFromStartLength"],
        item["tile"],
    ))
    return out


def role_type_counts(roles: dict[str, list[dict]]) -> dict[str, dict[str, int]]:
    out = {}
    for role, records in roles.items():
        if not records:
            continue
        counts = Counter(int(record["type"]) for record in records)
        out[role] = {
            f"{tactics.SPRITE_NAMES.get(sprite_type, f'type_{sprite_type}')}({sprite_type})": int(count)
            for sprite_type, count in sorted(counts.items())
        }
    return out


def mobility_context(groups: dict[str, list[dict]], start: tuple[int, int] | None, pathfinder, tile_ids: list[list[int]], semantics) -> dict:
    vehicles = mobility_access(groups.get("vehicles", []), start, pathfinder)
    helicopters = mobility_access(groups.get("human_helicopters", []), start, pathfinder)
    ramps = jump_ramp_points(tile_ids, semantics)
    return {
        "jumpRampCount": len(ramps),
        "jumpRampTiles": [[x, y] for x, y in ramps[:32]],
        "reachableVehicleCount": sum(1 for item in vehicles if item["reachableFromStart"]),
        "coarseReachableVehicleCount": sum(1 for item in vehicles if item["coarseReachableFromStart"]),
        "reachableHumanHelicopterCount": sum(1 for item in helicopters if item["reachableFromStart"]),
        "coarseReachableHumanHelicopterCount": sum(1 for item in helicopters if item["coarseReachableFromStart"]),
        "vehicleJumpCapable": bool(ramps and any(item["reachableFromStart"] for item in vehicles)),
        "mixedTileVehicleCapable": any(item["coarseReachableFromStart"] for item in vehicles),
        "helicopterCapable": any(item["reachableFromStart"] for item in helicopters),
        "vehicles": [{k: v for k, v in item.items() if not k.startswith("_")} for item in vehicles],
        "humanHelicopters": [{k: v for k, v in item.items() if not k.startswith("_")} for item in helicopters],
        "_vehicles": vehicles,
        "_humanHelicopters": helicopters,
    }


def access_route_from(current: tuple[int, int] | None, access: dict, pathfinder) -> list[tuple[int, int]] | None:
    if not current or not access.get("_routePointTuple"):
        return None
    route = pathfinder.shortest_path(current, access["_routePointTuple"])
    if route:
        return route
    return access.get("_pathFromStart")


def public_access(access: dict | None) -> dict | None:
    if not access:
        return None
    return {k: v for k, v in access.items() if not k.startswith("_")}


def best_coarse_vehicle_access(mobility: dict) -> dict | None:
    vehicles = [item for item in mobility.get("_vehicles", []) if item.get("coarseReachableFromStart")]
    if not vehicles:
        return None
    vehicles.sort(key=lambda item: (
        not item.get("reachableFromStart"),
        item.get("pathFromStartLength") or item.get("coarsePathFromStartLength") or 0,
        item.get("tile", [999, 999]),
    ))
    return vehicles[0]


def mobility_fallback_path(
    current: tuple[int, int] | None,
    target: tuple[int, int] | None,
    goal: dict,
    mobility: dict,
    pathfinder,
    breakable_pathfinder=None,
) -> tuple[list[tuple[int, int]] | None, dict | None]:
    if not current or not target:
        return None, None

    if mobility.get("helicopterCapable"):
        for access in mobility.get("_humanHelicopters", []):
            if not access.get("reachableFromStart"):
                continue
            access_point = access.get("_routePointTuple")
            route_to_access = access_route_from(current, access, pathfinder)
            if not access_point or not route_to_access:
                continue
            transit = straight_tile_path(access_point, target)
            path = route_to_access + transit[1:] if route_to_access[-1] == transit[0] else route_to_access + transit
            return path, {
                "mode": "helicopter",
                "reason": f"reachable_human_helicopter_for_{goal.get('label')}",
                "access": public_access(access),
            }

    if mobility.get("vehicleJumpCapable"):
        for access in mobility.get("_vehicles", []):
            if not access.get("reachableFromStart"):
                continue
            access_point = access.get("_routePointTuple")
            route_to_access = access_route_from(current, access, pathfinder)
            if not access_point or not route_to_access:
                continue
            transit = straight_tile_path(access_point, target)
            path = route_to_access + transit[1:] if route_to_access[-1] == transit[0] else route_to_access + transit
            return path, {
                "mode": "vehicle_jump",
                "reason": f"reachable_vehicle_and_jump_ramps_for_{goal.get('label')}",
                "access": public_access(access),
            }

    coarse_path = pathfinder.coarse_shortest_path(current, target)
    if coarse_path:
        vehicle_access = best_coarse_vehicle_access(mobility)
        return coarse_path, {
            "mode": "swim_or_vehicle",
            "reason": f"coarse_engine_tile_connectivity_for_{goal.get('label')}",
            "access": public_access(vehicle_access),
        }

    if breakable_pathfinder:
        breakable_path = breakable_pathfinder.shortest_path(current, target)
        if not breakable_path:
            breakable_path = breakable_pathfinder.coarse_shortest_path(current, target)
        if breakable_path:
            return breakable_path, {
                "mode": "breakable_terrain",
                "reason": f"destructible_or_lowering_tiles_connect_{goal.get('label')}",
                "access": None,
            }

    return None, None


def route_reachability(pathfinder, start: tuple[int, int] | None, target: tuple[int, int] | None, breakable_pathfinder=None) -> dict:
    strict = pathfinder.shortest_path(start, target) if start and target else None
    coarse = pathfinder.coarse_shortest_path(start, target) if start and target else None
    breakable = breakable_pathfinder.shortest_path(start, target) if breakable_pathfinder and start and target else None
    breakable_coarse = breakable_pathfinder.coarse_shortest_path(start, target) if breakable_pathfinder and start and target else None
    best = strict or coarse or breakable or breakable_coarse
    if strict:
        mode = "foot"
    elif coarse:
        mode = "swim_or_vehicle"
    elif breakable:
        mode = "breakable_terrain"
    elif breakable_coarse:
        mode = "breakable_terrain_coarse"
    else:
        mode = "none"
    return {
        "strictReachable": bool(strict),
        "coarseReachable": bool(coarse),
        "breakableReachable": bool(breakable),
        "breakableCoarseReachable": bool(breakable_coarse),
        "bestMode": mode,
        "pathLength": len(best) if best else 0,
    }


def civilian_delivery_flow(groups: dict[str, list[dict]], campaign: dict, pathfinder, start: tuple[int, int] | None, mobility: dict, breakable_pathfinder=None) -> dict | None:
    if "GET CIVILIAN HOME" not in set(campaign.get("objectives", [])):
        return None

    civilians = cluster_goal_nodes("civilian_cluster", "GET CIVILIAN HOME", groups.get("civilians", []), pathfinder)
    homes = cluster_goal_nodes("civilian_home", "GET CIVILIAN HOME", tactics.civilian_home_records(groups.get("structures", [])), pathfinder)
    support_vehicles = [public_access(item) for item in mobility.get("_vehicles", []) if item.get("reachableFromStart") or item.get("coarseReachableFromStart")]
    pairs = []
    for civilian in civilians:
        civilian_point = tuple(civilian["routePoint"]) if civilian.get("routePoint") else None
        home = None
        if homes:
            home = min(
                homes,
                key=lambda node: abs((node.get("routePoint") or node["center"])[0] - (civilian.get("routePoint") or civilian["center"])[0])
                + abs((node.get("routePoint") or node["center"])[1] - (civilian.get("routePoint") or civilian["center"])[1]),
            )
        home_point = tuple(home["routePoint"]) if home and home.get("routePoint") else None
        player_to_civilian = route_reachability(pathfinder, start, civilian_point, breakable_pathfinder)
        player_to_home = route_reachability(pathfinder, start, home_point, breakable_pathfinder)
        civilian_to_home = route_reachability(pathfinder, civilian_point, home_point, breakable_pathfinder)
        if player_to_civilian["strictReachable"] or player_to_civilian["coarseReachable"]:
            classification = "player_can_reach_civilian"
        elif player_to_civilian["breakableReachable"] or player_to_civilian["breakableCoarseReachable"]:
            classification = "breakable_terrain_delivery"
        elif player_to_home["strictReachable"] or player_to_home["coarseReachable"]:
            classification = "separate_npc_delivery_area"
        else:
            classification = "unsupported_delivery_area"
        pairs.append({
            "civilian": goal_public(civilian),
            "home": goal_public(home),
            "playerToCivilian": player_to_civilian,
            "playerToHome": player_to_home,
            "civilianToHome": civilian_to_home,
            "classification": classification,
        })

    supported_pairs = [
        pair for pair in pairs
        if pair["playerToHome"]["strictReachable"] or pair["playerToHome"]["coarseReachable"] or support_vehicles
    ]
    if civilians and homes and supported_pairs:
        confidence = "high"
    elif civilians and homes:
        confidence = "medium"
    else:
        confidence = "low"

    return {
        "confidence": confidence,
        "civilianCount": len(civilians),
        "homeCount": len(homes),
        "supportVehicles": support_vehicles,
        "pairs": pairs,
    }


def mission_flow(
    groups: dict[str, list[dict]],
    campaign: dict,
    pathfinder,
    visual: list[list[str]],
    passability: list[list[str]],
    dry: list[list[bool]],
    start: tuple[int, int] | None,
    mobility: dict,
    breakable_pathfinder=None,
) -> tuple[dict, list[tuple[int, int]] | None, tuple[int, int] | None]:
    height = pathfinder.tile_height
    width = pathfinder.tile_width
    primary, pressure, support, issues = objective_goal_sets(groups, campaign, pathfinder)
    ordered_goals = order_goal_nodes(primary, start, pathfinder, breakable_pathfinder)
    delivery_flow = civilian_delivery_flow(groups, campaign, pathfinder, start, mobility, breakable_pathfinder)

    full_route: list[tuple[int, int]] = []
    legs = []
    current = start
    from_goal = None
    reachable_legs = 0
    return_extraction_count = 0
    mobility_notes = []

    for index, goal in enumerate(ordered_goals):
        target = tuple(goal["routePoint"]) if goal.get("routePoint") else None
        path = pathfinder.shortest_path(current, target) if current and target else None
        mobility_used = {"mode": "foot", "reason": "direct_path"}
        if not path:
            path, mobility_used = mobility_fallback_path(current, target, goal, mobility, pathfinder, breakable_pathfinder)
            if mobility_used:
                mobility_notes.append({
                    "goal": goal.get("label"),
                    "mode": mobility_used.get("mode"),
                    "reason": mobility_used.get("reason"),
                    "access": mobility_used.get("access"),
                })
        reachable = bool(path)
        if reachable and path:
            reachable_legs += 1
            if full_route and full_route[-1] == path[0]:
                full_route.extend(path[1:])
            else:
                full_route.extend(path)
        else:
            issues.append(f"unreachable_goal:{goal.get('label')}")

        role = "objective_leg"
        if goal.get("kind") == "extraction_zone":
            role = "return_to_extraction"
            return_extraction_count += 1
        elif goal.get("kind") == "civilian_home":
            role = "delivery_leg"

        legs.append({
            "index": index,
            "role": role,
            "from": goal_public(from_goal) if from_goal else {"kind": "start", "label": "start", "routePoint": list(current) if current else None},
            "to": goal_public(goal),
            "reachable": reachable,
            "mobility": mobility_used.get("mode") if mobility_used else "none",
            "mobilityReason": mobility_used.get("reason") if mobility_used else None,
            "mobilityAccess": mobility_used.get("access") if mobility_used else None,
            "pathLength": len(path) if path else 0,
            "context": leg_route_context(path, visual, passability, dry, groups),
            "phaseContext": leg_phase_context(path, visual, passability, dry, groups),
        })
        if target:
            current = target
        from_goal = goal

    route = full_route if full_route else None
    branch_points = branch_candidates(pressure + support, route, width, height)
    parallel_objectives = Counter(goal["kind"] for goal in ordered_goals)
    for kind, count in parallel_objectives.items():
        if count > 1:
            issues.append(f"parallel_goal_clusters:{kind}:{count}")

    if not ordered_goals:
        confidence = "low"
    elif reachable_legs == len(ordered_goals):
        confidence = "high"
    elif reachable_legs > 0:
        confidence = "medium"
    else:
        confidence = "low"

    report = {
        "objectives": list(campaign.get("objectives", [])),
        "objectiveLabels": objective_grammar_labels(campaign, {name: len(items) for name, items in groups.items()}),
        "confidence": confidence,
        "issues": issues,
        "primaryGoalCount": len(ordered_goals),
        "pressureGoalCount": len(pressure),
        "supportGoalCount": len(support),
        "mobility": {k: v for k, v in mobility.items() if not k.startswith("_")},
        "mobilityNotes": mobility_notes,
        "civilianDelivery": delivery_flow,
        "legCount": len(legs),
        "reachableLegCount": reachable_legs,
        "reachableLegFraction": r(reachable_legs / len(legs), 5) if legs else None,
        "returnExtractionLegCount": return_extraction_count,
        "branchPointCount": len(branch_points),
        "orderedGoals": [goal_public(goal) for goal in ordered_goals],
        "pressureGoals": [goal_public(goal) for goal in pressure],
        "supportGoals": [goal_public(goal) for goal in support],
        "branchPoints": branch_points,
        "legs": legs,
        "route": {
            "pathing": f"hit_bht_subcell_{pathfinder.mode}_4way_collapsed_to_tiles",
            "length": len(route) if route else 0,
            "axis": tactics.route_axis(start, tuple(route[-1]) if route else None),
            "start": list(start) if start else None,
            "end": list(route[-1]) if route else None,
        },
        "orderPattern": ">".join(goal["kind"] for goal in ordered_goals) or "none",
    }
    return report, route, tuple(route[-1]) if route else None


def spatial_grammar(groups: dict[str, list[dict]], campaign: dict, sprite_group_counts: dict[str, int], visual: list[list[str]], passability: list[list[str]], dry: list[list[bool]], route: list[tuple[int, int]] | None, objective_points: list[tuple[int, int]]) -> dict:
    return {
        "objectiveLabels": objective_grammar_labels(campaign, sprite_group_counts),
        "routePhases": route_phase_metrics(route, groups, objective_points, visual, passability, dry),
        "objectContextWindows": object_context_windows(groups, visual, passability, dry),
        "structureArenas": structure_arena_templates(groups, visual, passability, dry, objective_points),
        "terrainMotifs": terrain_motif_summary(visual),
        "openGround": open_ground_grammar(visual, dry, route),
        "terrainMorphology": terrain_morphology(visual, route, objective_points),
    }


def archetypes(world: dict, composition: dict, tactics_info: dict, sprite_groups: dict[str, int]) -> list[str]:
    labels = []

    def add(label: str) -> None:
        if label not in labels:
            labels.append(label)

    variant = terrain_variant(world)
    width = world["width"]
    height = world["height"]
    area = width * height
    route_len = tactics_info.get("routeLength", 0)
    visual = composition["visualFractions"]
    passability = composition["passabilityFractions"]
    choke_count = tactics_info.get("hardChokepointCount", 0) + tactics_info.get("softChokepointCount", 0)

    if route_len >= max(width, height) * 1.35:
        add("long_route")
    if area <= 900 or (route_len and route_len <= max(width, height) * 0.55):
        add("compact")
    if visual.get("water", 0) >= 0.22:
        add("water_heavy_ice" if world["prefix"] == "ice" else "water_heavy")
    if visual.get("tree", 0) >= 0.24:
        add("tree_heavy")
    if world["prefix"] == "jun" and (
        variant == "jun_sub1" or passability.get("soft_hazard", 0) + passability.get("mixed_hazard", 0) >= 0.025
    ):
        add("beach_or_quicksand")
    structure_heavy = sprite_groups.get("structures", 0) >= 6 or visual.get("building", 0) >= 0.035
    cliff_heavy = visual.get("cliff", 0) >= 0.06
    if structure_heavy:
        add("structure_heavy")
    if cliff_heavy:
        add("cliff_heavy")
    if choke_count >= 5:
        add("chokepoint_heavy")
    if world["prefix"] == "ice":
        if visual.get("water", 0) >= 0.16:
            add("water_heavy_ice")
        if cliff_heavy or structure_heavy:
            add("cliff_structure_ice")
    if not labels:
        add(f"{world['prefix']}_general")
    return labels


def audit_map(path: Path, campaign_index: dict) -> dict | None:
    world = load_map(path)
    if not world or world["prefix"] not in {"jun", "ice"}:
        return None

    variant = terrain_variant(world)
    semantics = build_semantics(world["prefix"], world.get("sub_variant") or "sub0")
    dry_navigator = SubtileNavigator.from_mode(world, semantics, "dry")
    engine_navigator = SubtileNavigator.from_mode(world, semantics, "engine")
    breakable_world, terrain_dynamics = breakable_terrain(world, semantics)
    breakable_navigator = SubtileNavigator.from_mode(breakable_world, semantics, "engine")
    grids = build_grids(world, semantics)
    grids["drySubcellWalkable"] = dry_navigator.tile_walkable_grid
    grids["engineSubcellWalkable"] = engine_navigator.tile_walkable_grid
    tile_counts = used_tile_counts(grids["tileIds"])
    composition = terrain_composition(
        grids["tileIds"],
        grids["visual"],
        grids["passability"],
        grids["dryPassable"],
        grids["engineWalkable"],
        semantics,
    )
    gaps = mapping_gaps(tile_counts, semantics, composition["totalCells"])

    records = tactics.parse_spt(path.with_suffix(".spt"), world["width"], world["height"])
    groups, type_counts = tactics.classify_sprites(records)
    roles, role_counts = tactics.classify_sprite_roles(records)
    campaign = campaign_index.get(path.stem.lower(), {})

    player_points = record_points(groups["players"])
    start = dry_navigator.nearest_walkable(tactics.centroid(player_points))
    mobility = mobility_context(groups, start, engine_navigator, grids["tileIds"], semantics)
    candidates = tactics.objective_candidates(groups, campaign)
    target, route, target_label = tactics.pick_route_target(
        grids["drySubcellWalkable"],
        start,
        candidates,
        pathfinder=dry_navigator,
    )
    flow, flow_route, flow_target = mission_flow(
        groups,
        campaign,
        engine_navigator,
        grids["visual"],
        grids["passability"],
        grids["dryPassable"],
        start,
        mobility,
        breakable_navigator,
    )
    analysis_route = flow_route or route
    analysis_target = flow_target or target
    analysis_target_label = "mission_flow" if flow_route else target_label
    analysis_navigator = engine_navigator if flow_route else dry_navigator
    analysis_walkable = grids["engineSubcellWalkable"] if flow_route else grids["drySubcellWalkable"]

    hard = tactics.cut_clusters(analysis_walkable, start, analysis_target, analysis_route)
    hard_cells: set[tuple[int, int]] = set()
    for group in hard:
        min_x, min_y, max_x, max_y = group["bounds"]
        for y in range(min_y, max_y + 1):
            for x in range(min_x, max_x + 1):
                if analysis_route and (x, y) in analysis_route:
                    hard_cells.add((x, y))
    soft = tactics.soft_chokepoint_clusters(analysis_walkable, analysis_route, hard_cells)
    lanes = tactics.lane_estimate(analysis_walkable, start, analysis_target)
    side_paths = tactics.side_path_opportunities(analysis_walkable, analysis_route)
    pickup_spacing = tactics.pickup_spacing(groups["pickups"], analysis_route)
    objective_points = record_points(candidates)
    terrain_dynamics = terrain_dynamic_context(
        terrain_dynamics,
        world["width"],
        world["height"],
        analysis_route,
        objective_points,
        {
            "structure": record_points(groups["structures"]),
            "enemy": record_points(groups["enemies"]),
            "pickup": record_points(groups["pickups"]),
        },
    )

    tactics_info = {
        "routePathing": f"hit_bht_subcell_{analysis_navigator.mode}_4way_collapsed_to_tiles",
        "routeAxis": tactics.route_axis(start, analysis_target),
        "routeLength": len(analysis_route) if analysis_route else 0,
        "routeConfidence": flow.get("confidence", "low") if flow_route else ("high" if route else "low"),
        "routeTargetKind": analysis_target_label,
        "legacyRouteLength": len(route) if route else 0,
        "legacyRouteTargetKind": target_label,
        "hardChokepointCount": len(hard),
        "hardChokepoints": hard[:16],
        "softChokepointCount": len(soft),
        "softChokepoints": soft[:16],
        "laneEstimate": lanes,
        "sidePathOpportunityCount": len(side_paths),
        "sidePathOpportunities": side_paths[:16],
    }
    sprite_group_counts = {name: len(items) for name, items in groups.items()}
    spatial = spatial_grammar(
        groups,
        campaign,
        sprite_group_counts,
        grids["visual"],
        grids["passability"],
        grids["dryPassable"],
        analysis_route,
        objective_points,
    )

    return {
        "map": path.name,
        "prefix": world["prefix"],
        "biome": world["biome"],
        "base": world.get("base", ""),
        "sub": world.get("sub", ""),
        "subVariant": world.get("sub_variant") or "sub0",
        "terrainVariant": variant,
        "width": world["width"],
        "height": world["height"],
        "campaign": campaign,
        "terrainComposition": composition,
        "mappingGaps": gaps,
        "spriteCounts": type_counts,
        "spriteGroups": sprite_group_counts,
        "spriteRoles": role_counts,
        "spriteRoleTypes": role_type_counts(roles),
        "objectProximity": object_proximity(groups, grids["visual"], grids["passability"], grids["dryPassable"], analysis_route),
        "spriteRoleProximity": sprite_role_proximity(roles, grids["visual"], grids["passability"], grids["dryPassable"], analysis_route),
        "routeContext": route_context(analysis_route, grids["visual"], grids["passability"], grids["dryPassable"]),
        "missionFlow": flow,
        "terrainDynamics": terrain_dynamics,
        "spatialGrammar": spatial,
        "tactics": tactics_info,
        "pickupSpacing": pickup_spacing,
        "archetypes": archetypes(world, composition, tactics_info, sprite_group_counts),
        "keyPoints": {
            "start": list(start) if start else None,
            "routeTarget": list(analysis_target) if analysis_target else None,
            "players": [record["tile"] for record in groups["players"]],
            "objectives": [record["tile"] for record in candidates],
            "structures": [record["tile"] for record in groups["structures"]],
            "enemies": [record["tile"] for record in groups["enemies"]],
            "pickups": [record["tile"] for record in groups["pickups"]],
            "hostages": [record["tile"] for record in groups["hostages"]],
            "extraction": [record["tile"] for record in groups["extraction"]],
            "vehicles": [record["tile"] for record in groups["vehicles"]],
        },
    }


def summarize_variant(maps: list[dict], threshold: float) -> dict:
    if not maps:
        return {"n": 0}
    total_cells = sum(item["terrainComposition"]["totalCells"] for item in maps)
    unknown_cells = sum(item["mappingGaps"]["unknownCellCount"] for item in maps)
    visual_counts: Counter[str] = Counter()
    pass_counts: Counter[str] = Counter()
    unknown_ids: Counter[int] = Counter()
    archetype_counts: Counter[str] = Counter()
    sprite_sums: Counter[str] = Counter()
    route_lengths = []
    plain_runs = []
    unknown_details: dict[int, dict] = {}
    for item in maps:
        visual_counts.update(item["terrainComposition"]["visualCounts"])
        pass_counts.update(item["terrainComposition"]["passabilityCounts"])
        route_lengths.append(item["tactics"]["routeLength"])
        plain_runs.append(item["routeContext"]["longestPlainRun"])
        archetype_counts.update(item["archetypes"])
        sprite_sums.update(item["spriteGroups"])
        for unknown in item["mappingGaps"]["topUnknownTiles"]:
            tile_id = int(unknown["id"])
            unknown_ids[tile_id] += int(unknown["count"])
            unknown_details.setdefault(tile_id, {key: value for key, value in unknown.items() if key != "count"})

    top_unknown_tiles = []
    for tile_id, count in unknown_ids.most_common(20):
        row = dict(unknown_details.get(int(tile_id), {"id": int(tile_id)}))
        row["id"] = int(tile_id)
        row["count"] = int(count)
        top_unknown_tiles.append(row)

    return {
        "n": len(maps),
        "totalCells": int(total_cells),
        "unknownCellCount": int(unknown_cells),
        "unknownCellFraction": r(unknown_cells / total_cells, 5) if total_cells else 0,
        "mappingConfidence": "low" if total_cells and (unknown_cells / total_cells) > threshold else "usable",
        "meanRouteLength": r(statistics.fmean(route_lengths), 2) if route_lengths else 0,
        "meanLongestPlainRun": r(statistics.fmean(plain_runs), 2) if plain_runs else 0,
        "visualFractions": {key: r(visual_counts.get(key, 0) / total_cells, 5) for key in VISUAL_CLASSES},
        "passabilityFractions": count_fractions(pass_counts, total_cells),
        "meanSpriteGroups": {key: r(sprite_sums.get(key, 0) / len(maps), 2) for key in OBJECT_GROUPS},
        "archetypes": {key: int(value) for key, value in archetype_counts.most_common()},
        "topUnknownTiles": top_unknown_tiles,
    }


def all_passability_keys(maps: list[dict]) -> list[str]:
    keys: set[str] = set()
    for item in maps:
        keys.update(item.get("terrainComposition", {}).get("passabilityFractions", {}).keys())
        for band in item.get("routeContext", {}).get("bands", {}).values():
            keys.update(band.get("passabilityFractions", {}).keys())
    return sorted(keys)


def target_profile(maps: list[dict]) -> dict:
    if not maps:
        return {"n": 0, "maps": []}

    passability_keys = all_passability_keys(maps)
    profile = {
        "n": len(maps),
        "maps": [item["map"] for item in maps],
        "terrainComposition": {
            "visualFractions": {
                key: path_range(maps, ("terrainComposition", "visualFractions", key), 5)
                for key in VISUAL_CLASSES
            },
            "passabilityFractions": {
                key: path_range(maps, ("terrainComposition", "passabilityFractions", key), 5)
                for key in passability_keys
            },
            "dryPassableFraction": path_range(maps, ("terrainComposition", "dryPassableFraction"), 5),
            "engineWalkableFraction": path_range(maps, ("terrainComposition", "engineWalkableFraction"), 5),
        },
        "route": {
            key: path_range(maps, ("tactics", key), 2)
            for key in TARGET_ROUTE_KEYS
        },
        "plainGroundRunLength": path_range(maps, ("routeContext", "longestPlainRun"), 2),
        "routeAdjacentCover": {},
        "spriteCounts": {
            key: path_range(maps, ("spriteGroups", key), 2)
            for key in TARGET_OBJECT_GROUPS
        },
        "objectSpacing": {
            key: {
                "meanNearest": path_range(maps, ("objectProximity", "pairwise", key, "meanNearest"), 2),
                "minNearest": path_range(maps, ("objectProximity", "pairwise", key, "minNearest"), 2),
                "maxNearest": path_range(maps, ("objectProximity", "pairwise", key, "maxNearest"), 2),
            }
            for key in TARGET_PAIR_KEYS
        },
        "structureProximity": {
            "toRouteMean": path_range(maps, ("objectProximity", "structures", "toRoute", "mean"), 2),
            "toVisualMean": {
                key: path_range(maps, ("objectProximity", "structures", "toVisual", key, "mean"), 2)
                for key in TARGET_PROXIMITY_VISUALS
            },
        },
        "pickupPlacement": {
            "count": path_range(maps, ("pickupSpacing", "count"), 2),
            "onRouteOrNearRoute": path_range(maps, ("pickupSpacing", "onRouteOrNearRoute"), 2),
            "offRoute": path_range(maps, ("pickupSpacing", "offRoute"), 2),
            "averageRouteGap": path_range(maps, ("pickupSpacing", "averageGap"), 2),
            "minRouteGap": path_range(maps, ("pickupSpacing", "minGap"), 2),
            "maxRouteGap": path_range(maps, ("pickupSpacing", "maxGap"), 2),
            "toRouteMean": path_range(maps, ("objectProximity", "pickups", "toRoute", "mean"), 2),
            "toVisualMean": {
                key: path_range(maps, ("objectProximity", "pickups", "toVisual", key, "mean"), 2)
                for key in TARGET_PROXIMITY_VISUALS
            },
        },
        "waterTreeCliffDistance": {
            group: {
                key: path_range(maps, ("objectProximity", group, "toVisual", key, "mean"), 2)
                for key in ("tree", "water", "cliff")
            }
            for group in TARGET_PROXIMITY_GROUPS
        },
    }

    for radius in ("1", "3", "5", "8"):
        profile["routeAdjacentCover"][radius] = {
            "visualFractions": {
                key: path_range(maps, ("routeContext", "bands", radius, "visualFractions", key), 5)
                for key in VISUAL_CLASSES
            },
            "passabilityFractions": {
                key: path_range(maps, ("routeContext", "bands", radius, "passabilityFractions", key), 5)
                for key in passability_keys
            },
        }

    return profile


def archetype_members(maps: list[dict], archetype: dict) -> list[dict]:
    prefix = archetype.get("prefix")
    source_labels = set(archetype.get("sourceLabels", ()))
    out = []
    for item in maps:
        if prefix and item.get("prefix") != prefix:
            continue
        if source_labels.intersection(item.get("archetypes", [])):
            out.append(item)
    return out


def composition_targets(maps: list[dict]) -> dict:
    by_variant = {
        variant: target_profile([item for item in maps if item["terrainVariant"] == variant])
        for variant in sorted({item["terrainVariant"] for item in maps})
    }

    by_archetype = {}
    for key, definition in COMPOSITION_ARCHETYPES.items():
        members = archetype_members(maps, definition)
        if not members:
            continue
        profile = target_profile(members)
        profile["description"] = definition["description"]
        profile["sourceLabels"] = list(definition.get("sourceLabels", ()))
        by_archetype[key] = profile

    return {
        "rangeDefinition": "targetRange is p25-p75; wideRange is p10-p90.",
        "byTerrainVariant": by_variant,
        "byArchetype": by_archetype,
    }


def merge_role_types(maps: list[dict], role: str, limit: int = 12) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for item in maps:
        counts.update(item.get("spriteRoleTypes", {}).get(role, {}))
    return {key: int(value) for key, value in counts.most_common(limit)}


def sprite_role_target_profile(maps: list[dict]) -> dict:
    if not maps:
        return {"n": 0, "maps": []}
    profile = {
        "n": len(maps),
        "maps": [item["map"] for item in maps],
        "roleCounts": {},
        "roleTypes": {},
        "roleProximity": {},
        "rolePairwise": {},
    }
    for role in ROLE_GROUPS:
        profile["roleCounts"][role] = path_range(maps, ("spriteRoles", role), 2)
        profile["roleTypes"][role] = merge_role_types(maps, role)
        profile["roleProximity"][role] = {
            "toRouteMean": path_range(maps, ("spriteRoleProximity", role, "toRoute", "mean"), 2),
            "toVisualMean": {
                key: path_range(maps, ("spriteRoleProximity", role, "toVisual", key, "mean"), 2)
                for key in TARGET_PROXIMITY_VISUALS
            },
            "toPassabilityMean": {
                key: path_range(maps, ("spriteRoleProximity", role, "toPassability", key, "mean"), 2)
                for key in PROXIMITY_PASS_CLASSES
            },
        }
    for left, right in ROLE_PAIRWISE_GROUPS:
        key = f"{left}_to_{right}"
        profile["rolePairwise"][key] = {
            "meanNearest": path_range(maps, ("spriteRoleProximity", "pairwise", key, "meanNearest"), 2),
            "minNearest": path_range(maps, ("spriteRoleProximity", "pairwise", key, "minNearest"), 2),
            "maxNearest": path_range(maps, ("spriteRoleProximity", "pairwise", key, "maxNearest"), 2),
        }
    return profile


def sprite_role_targets(maps: list[dict]) -> dict:
    by_variant = {
        variant: sprite_role_target_profile([item for item in maps if item["terrainVariant"] == variant])
        for variant in sorted({item["terrainVariant"] for item in maps})
    }
    by_objective = {
        label: sprite_role_target_profile(members)
        for label, members in sorted(objective_members(maps).items())
    }
    return {
        "rangeDefinition": "targetRange is p25-p75; wideRange is p10-p90.",
        "byTerrainVariant": by_variant,
        "byObjective": by_objective,
    }


def merge_top_motifs(maps: list[dict], path: tuple[str, ...], limit: int = 20) -> list[dict]:
    counts: Counter[str] = Counter()
    for item in maps:
        motifs = nested_value(item, path)
        if not isinstance(motifs, list):
            continue
        for motif in motifs:
            if isinstance(motif, dict) and motif.get("signature") is not None:
                counts[str(motif["signature"])] += int(motif.get("count", 0))
    return [{"signature": key, "count": int(value)} for key, value in counts.most_common(limit)]


def spatial_target_profile(maps: list[dict]) -> dict:
    if not maps:
        return {"n": 0, "maps": []}
    profile = {
        "n": len(maps),
        "maps": [item["map"] for item in maps],
        "objectiveLabels": dict(Counter(label for item in maps for label in item.get("spatialGrammar", {}).get("objectiveLabels", []))),
        "routePhases": {},
        "objectContextWindows": {},
        "structureArenas": {
            "arenaCount": path_range(maps, ("spatialGrammar", "structureArenas", "arenaCount"), 2),
            "clusterSize": path_range(maps, ("spatialGrammar", "structureArenas", "clusterSize", "median"), 2),
            "clearingCells": path_range(maps, ("spatialGrammar", "structureArenas", "clearingCells", "median"), 2),
            "enemyCount": path_range(maps, ("spatialGrammar", "structureArenas", "enemyCount", "median"), 2),
            "pickupCount": path_range(maps, ("spatialGrammar", "structureArenas", "pickupCount", "median"), 2),
            "nearestTree": path_range(maps, ("spatialGrammar", "structureArenas", "nearestTree", "median"), 2),
            "nearestWater": path_range(maps, ("spatialGrammar", "structureArenas", "nearestWater", "median"), 2),
            "nearestCliff": path_range(maps, ("spatialGrammar", "structureArenas", "nearestCliff", "median"), 2),
        },
        "openGround": {
            "plainComponentCount": path_range(maps, ("spatialGrammar", "openGround", "plainComponentCount"), 2),
            "clearingCount": path_range(maps, ("spatialGrammar", "openGround", "clearingCount"), 2),
            "clearingArea": path_range(maps, ("spatialGrammar", "openGround", "clearingArea", "median"), 2),
            "corridorWidth": path_range(maps, ("spatialGrammar", "openGround", "corridorWidth", "median"), 2),
            "clearingGap": path_range(maps, ("spatialGrammar", "openGround", "clearingGap", "median"), 2),
            "routePlainSegments": path_range(maps, ("spatialGrammar", "openGround", "routePlainSegments", "median"), 2),
            "routePlainInterruptionRate": path_range(maps, ("spatialGrammar", "openGround", "routePlainInterruptionRate"), 5),
        },
        "terrainMorphology": {},
        "terrainMotifs": {},
    }

    for phase in ROUTE_PHASES:
        profile["routePhases"][phase] = {
            "routeCellCount": path_range(maps, ("spatialGrammar", "routePhases", phase, "routeCellCount"), 2),
            "dryLandFraction": path_range(maps, ("spatialGrammar", "routePhases", phase, "dryLandFraction"), 5),
            "visualFractions": {
                key: path_range(maps, ("spatialGrammar", "routePhases", phase, "visualFractions", key), 5)
                for key in VISUAL_CLASSES
            },
            "objectCounts": {
                key: path_range(maps, ("spatialGrammar", "routePhases", phase, "objectCounts", key), 2)
                for key in SPATIAL_OBJECT_GROUPS
            },
        }

    for group_name in SPATIAL_OBJECT_GROUPS:
        profile["objectContextWindows"][group_name] = {}
        for size in OBJECT_CONTEXT_WINDOWS:
            size_key = str(size)
            profile["objectContextWindows"][group_name][size_key] = {
                "objectCount": path_range(maps, ("spatialGrammar", "objectContextWindows", group_name, size_key, "objectCount"), 2),
                "dryLandFraction": path_range(maps, ("spatialGrammar", "objectContextWindows", group_name, size_key, "dryLandFraction"), 5),
                "visualFractions": {
                    key: path_range(maps, ("spatialGrammar", "objectContextWindows", group_name, size_key, "visualFractions", key), 5)
                    for key in VISUAL_CLASSES
                },
                "topMotifs": merge_top_motifs(maps, ("spatialGrammar", "objectContextWindows", group_name, size_key, "topMotifs"), 10),
            }

    for cls in MORPHOLOGY_CLASSES:
        profile["terrainMorphology"][cls] = {
            "componentCount": path_range(maps, ("spatialGrammar", "terrainMorphology", cls, "componentCount"), 2),
            "area": path_range(maps, ("spatialGrammar", "terrainMorphology", cls, "area", "median"), 2),
            "perimeterToArea": path_range(maps, ("spatialGrammar", "terrainMorphology", cls, "perimeterToArea", "median"), 4),
            "neckFraction": path_range(maps, ("spatialGrammar", "terrainMorphology", cls, "neckFraction", "median"), 5),
            "holesPerBlob": path_range(maps, ("spatialGrammar", "terrainMorphology", cls, "holesPerBlob", "median"), 2),
            "nearestRoute": path_range(maps, ("spatialGrammar", "terrainMorphology", cls, "nearestRoute", "median"), 2),
            "nearestObjective": path_range(maps, ("spatialGrammar", "terrainMorphology", cls, "nearestObjective", "median"), 2),
        }

    for size in TERRAIN_MOTIF_WINDOWS:
        size_key = str(size)
        profile["terrainMotifs"][size_key] = {
            "topMotifs": merge_top_motifs(maps, ("spatialGrammar", "terrainMotifs", size_key, "topMotifs"), 25)
        }

    return profile


def objective_members(maps: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for item in maps:
        for label in item.get("spatialGrammar", {}).get("objectiveLabels", []):
            out.setdefault(label, []).append(item)
    return out


def spatial_grammar_targets(maps: list[dict]) -> dict:
    by_variant = {
        variant: spatial_target_profile([item for item in maps if item["terrainVariant"] == variant])
        for variant in sorted({item["terrainVariant"] for item in maps})
    }
    by_archetype = {}
    for key, definition in COMPOSITION_ARCHETYPES.items():
        members = archetype_members(maps, definition)
        if members:
            by_archetype[key] = spatial_target_profile(members)
            by_archetype[key]["description"] = definition["description"]
    by_objective = {
        label: spatial_target_profile(members)
        for label, members in sorted(objective_members(maps).items())
    }
    return {
        "rangeDefinition": "targetRange is p25-p75; wideRange is p10-p90. Nested median ranges summarize per-map medians.",
        "byTerrainVariant": by_variant,
        "byArchetype": by_archetype,
        "byObjective": by_objective,
    }


def leg_values(maps: list[dict], key: str, role: str | None = None) -> list[float]:
    values = []
    for item in maps:
        for leg in item.get("missionFlow", {}).get("legs", []):
            if role and leg.get("role") != role:
                continue
            value = leg.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                values.append(float(value))
    return values


def mission_flow_target_profile(maps: list[dict]) -> dict:
    if not maps:
        return {"n": 0, "maps": []}
    confidence = Counter(item.get("missionFlow", {}).get("confidence", "unknown") for item in maps)
    order_patterns = Counter(item.get("missionFlow", {}).get("orderPattern", "none") for item in maps)
    objective_labels = Counter(label for item in maps for label in item.get("missionFlow", {}).get("objectiveLabels", []))
    leg_roles = Counter(leg.get("role", "unknown") for item in maps for leg in item.get("missionFlow", {}).get("legs", []))
    mobility_modes = Counter(leg.get("mobility", "unknown") for item in maps for leg in item.get("missionFlow", {}).get("legs", []))
    issues = Counter(issue for item in maps for issue in item.get("missionFlow", {}).get("issues", []))
    return {
        "n": len(maps),
        "maps": [item["map"] for item in maps],
        "confidence": dict(confidence),
        "objectiveLabels": dict(objective_labels),
        "orderPatterns": dict(order_patterns.most_common(12)),
        "legRoles": dict(leg_roles),
        "mobilityModes": dict(mobility_modes),
        "issues": dict(issues.most_common(20)),
        "routeLength": path_range(maps, ("missionFlow", "route", "length"), 2),
        "primaryGoalCount": path_range(maps, ("missionFlow", "primaryGoalCount"), 2),
        "pressureGoalCount": path_range(maps, ("missionFlow", "pressureGoalCount"), 2),
        "supportGoalCount": path_range(maps, ("missionFlow", "supportGoalCount"), 2),
        "legCount": path_range(maps, ("missionFlow", "legCount"), 2),
        "reachableLegFraction": path_range(maps, ("missionFlow", "reachableLegFraction"), 5),
        "branchPointCount": path_range(maps, ("missionFlow", "branchPointCount"), 2),
        "returnExtractionLegCount": path_range(maps, ("missionFlow", "returnExtractionLegCount"), 2),
        "legPathLength": range_summary(leg_values(maps, "pathLength"), 2),
        "objectiveLegPathLength": range_summary(leg_values(maps, "pathLength", "objective_leg"), 2),
        "returnExtractionPathLength": range_summary(leg_values(maps, "pathLength", "return_to_extraction"), 2),
        "deliveryPathLength": range_summary(leg_values(maps, "pathLength", "delivery_leg"), 2),
    }


def mission_flow_targets(maps: list[dict]) -> dict:
    by_variant = {
        variant: mission_flow_target_profile([item for item in maps if item["terrainVariant"] == variant])
        for variant in sorted({item["terrainVariant"] for item in maps})
    }
    by_objective = {
        label: mission_flow_target_profile(members)
        for label, members in sorted(objective_members(maps).items())
    }
    return {
        "rangeDefinition": "targetRange is p25-p75; wideRange is p10-p90.",
        "byTerrainVariant": by_variant,
        "byObjective": by_objective,
    }


def swap_pair_summary(maps: list[dict], key: str, limit: int = 16) -> list[dict]:
    counts: Counter[tuple[int, int]] = Counter()
    for item in maps:
        for record in item.get("terrainDynamics", {}).get(key, []):
            counts[(int(record["sourceTileId"]), int(record["targetTileId"]))] += 1
    return [
        {
            "sourceTileId": source,
            "targetTileId": target,
            "count": int(count),
        }
        for (source, target), count in counts.most_common(limit)
    ]


def maps_with_mobility(maps: list[dict], mode: str) -> list[str]:
    out = []
    for item in maps:
        modes = {leg.get("mobility") for leg in item.get("missionFlow", {}).get("legs", [])}
        if mode in modes:
            out.append(item["map"])
    return out


def dynamic_pair_kind(members: list[dict]) -> str:
    if not members:
        return "unknown"
    source_visual = Counter(str(item.get("sourceVisual", "unknown")) for item in members).most_common(1)[0][0]
    target_visual = Counter(str(item.get("targetVisual", "unknown")) for item in members).most_common(1)[0][0]
    source_pass = Counter(str(item.get("sourcePassability", "unknown")) for item in members).most_common(1)[0][0]
    target_pass = Counter(str(item.get("targetPassability", "unknown")) for item in members).most_common(1)[0][0]
    target_walkable = sum(1 for item in members if item.get("targetEngineWalkable"))
    if not target_walkable:
        return "non_walkable_state_swap"
    if source_visual in ("water",) or target_visual in ("water",) or source_pass in ("water", "mixed_water") or target_pass in ("water", "mixed_water"):
        return "water_or_bridge_state"
    if source_visual in ("building",) or target_visual in ("building",):
        return "structure_state"
    if source_visual in ("decor", "tree") and target_visual == "land":
        return "destructible_cover_to_ground"
    if source_pass in ("blocked", "mixed_block") and target_pass in ("ground", "rough", "slow_ground", "mixed_hazard", "soft_hazard"):
        return "destructible_blocker"
    if source_pass != target_pass:
        return "terrain_state_change"
    return "cosmetic_or_detail_swap"


def dynamic_pair_usage(members: list[dict], breakable_route_maps: set[str]) -> str:
    route_adjacent = sum(1 for item in members if item.get("nearestRoute") is not None and int(item["nearestRoute"]) <= 3)
    objective_adjacent = sum(1 for item in members if item.get("nearestObjective") is not None and int(item["nearestObjective"]) <= 6)
    structure_adjacent = sum(1 for item in members if item.get("nearestStructure") is not None and int(item["nearestStructure"]) <= 6)
    enemy_adjacent = sum(1 for item in members if item.get("nearestEnemy") is not None and int(item["nearestEnemy"]) <= 6)
    pair_maps = {str(item.get("map")) for item in members}
    if pair_maps & breakable_route_maps and route_adjacent:
        return "route_unlock_candidate"
    if objective_adjacent and structure_adjacent:
        return "objective_structure_gate"
    if objective_adjacent:
        return "objective_adjacent_state"
    if route_adjacent:
        return "route_adjacent_state"
    if structure_adjacent:
        return "structure_adjacent_state"
    if enemy_adjacent:
        return "combat_area_state"
    return "off_route_state"


def dynamic_pair_grammar(maps: list[dict], limit: int = 32) -> list[dict]:
    pair_members: dict[tuple[int, int], list[dict]] = {}
    breakable_route_maps = set(maps_with_mobility(maps, "breakable_terrain"))
    for item in maps:
        map_name = item["map"]
        for record in item.get("terrainDynamics", {}).get("swapTiles", []):
            pair = (int(record["sourceTileId"]), int(record["targetTileId"]))
            member = dict(record)
            member["map"] = map_name
            pair_members.setdefault(pair, []).append(member)

    rows = []
    for (source, target), members in sorted(pair_members.items(), key=lambda item: (-len(item[1]), item[0])):
        pair_maps = Counter(str(item.get("map")) for item in members)
        walkable = [item for item in members if item.get("targetEngineWalkable")]

        def values(key: str) -> list[int]:
            return [int(item[key]) for item in members if item.get(key) is not None]

        def near_count(key: str, radius: int) -> int:
            return sum(1 for item in members if item.get(key) is not None and int(item[key]) <= radius)

        source_visual = Counter(str(item.get("sourceVisual", "unknown")) for item in members).most_common(1)[0][0]
        target_visual = Counter(str(item.get("targetVisual", "unknown")) for item in members).most_common(1)[0][0]
        source_pass = Counter(str(item.get("sourcePassability", "unknown")) for item in members).most_common(1)[0][0]
        target_pass = Counter(str(item.get("targetPassability", "unknown")) for item in members).most_common(1)[0][0]
        rows.append({
            "sourceTileId": source,
            "targetTileId": target,
            "count": int(len(members)),
            "mapCount": int(len(pair_maps)),
            "maps": [{"map": key, "count": int(value)} for key, value in pair_maps.most_common()],
            "walkableCount": int(len(walkable)),
            "nonWalkableCount": int(len(members) - len(walkable)),
            "sourceVisual": source_visual,
            "targetVisual": target_visual,
            "sourcePassability": source_pass,
            "targetPassability": target_pass,
            "kind": dynamic_pair_kind(members),
            "usage": dynamic_pair_usage(members, breakable_route_maps),
            "nearestRoute": range_summary(values("nearestRoute"), 2),
            "nearestObjective": range_summary(values("nearestObjective"), 2),
            "nearestStructure": range_summary(values("nearestStructure"), 2),
            "nearestEnemy": range_summary(values("nearestEnemy"), 2),
            "nearestPickup": range_summary(values("nearestPickup"), 2),
            "routeAdjacentCount3": near_count("nearestRoute", 3),
            "objectiveAdjacentCount6": near_count("nearestObjective", 6),
            "structureAdjacentCount6": near_count("nearestStructure", 6),
            "enemyAdjacentCount6": near_count("nearestEnemy", 6),
            "breakableRouteMapCount": int(len(set(pair_maps) & breakable_route_maps)),
        })
        if len(rows) >= limit:
            break
    return rows


def terrain_dynamic_target_profile(maps: list[dict]) -> dict:
    if not maps:
        return {"n": 0, "maps": []}
    breakable_route_maps = maps_with_mobility(maps, "breakable_terrain")
    return {
        "n": len(maps),
        "maps": [item["map"] for item in maps],
        "mapsWithAnySwap": [item["map"] for item in maps if item.get("terrainDynamics", {}).get("swapTileCount", 0) > 0],
        "mapsWithWalkableSwap": [item["map"] for item in maps if item.get("terrainDynamics", {}).get("breakableWalkableTileCount", 0) > 0],
        "mapsWithBreakableRoute": breakable_route_maps,
        "swapTileCount": path_range(maps, ("terrainDynamics", "swapTileCount"), 2),
        "breakableWalkableTileCount": path_range(maps, ("terrainDynamics", "breakableWalkableTileCount"), 2),
        "nonWalkableSwapTileCount": path_range(maps, ("terrainDynamics", "nonWalkableSwapTileCount"), 2),
        "breakableNearestRoute": path_range(maps, ("terrainDynamics", "breakableProximity", "nearestRoute", "median"), 2),
        "breakableNearestObjective": path_range(maps, ("terrainDynamics", "breakableProximity", "nearestObjective", "median"), 2),
        "breakableNearRouteCount3": path_range(maps, ("terrainDynamics", "breakableProximity", "nearRouteCounts", "3"), 2),
        "breakableNearObjectiveCount6": path_range(maps, ("terrainDynamics", "breakableProximity", "nearObjectiveCounts", "6"), 2),
        "topSwaps": swap_pair_summary(maps, "swapTiles"),
        "topBreakableSwaps": swap_pair_summary(maps, "breakableTiles"),
        "topRouteAdjacentBreakableSwaps": swap_pair_summary(maps, "routeAdjacentBreakableTiles"),
        "topObjectiveAdjacentBreakableSwaps": swap_pair_summary(maps, "objectiveAdjacentBreakableTiles"),
        "dynamicPairGrammar": dynamic_pair_grammar(maps),
    }


def terrain_dynamic_targets(maps: list[dict]) -> dict:
    by_variant = {
        variant: terrain_dynamic_target_profile([item for item in maps if item["terrainVariant"] == variant])
        for variant in sorted({item["terrainVariant"] for item in maps})
    }
    by_objective = {
        label: terrain_dynamic_target_profile(members)
        for label, members in sorted(objective_members(maps).items())
    }
    return {
        "rangeDefinition": "targetRange is p25-p75; wideRange is p10-p90. SWP-derived targets describe destructible/lowering terrain, with walkable swaps usable as breakable_terrain routes.",
        "byTerrainVariant": by_variant,
        "byObjective": by_objective,
    }


def build_audit(data_dir: Path, variants: set[str], threshold: float) -> dict:
    campaign_index = tactics.load_campaign_index(repo_root() / "Run" / "Campaigns" / "Cannon Fodder.ofc")
    maps = []
    skipped = []
    for path in sorted(data_dir.glob("mapm*.map")):
        try:
            world = load_map(path)
            if not world:
                skipped.append({"map": path.name, "reason": "unreadable"})
                continue
            variant = terrain_variant(world)
            if variant not in variants:
                skipped.append({"map": path.name, "reason": f"out_of_scope:{variant}"})
                continue
            result = audit_map(path, campaign_index)
        except Exception as exc:
            skipped.append({"map": path.name, "reason": str(exc)})
            continue
        if result is None:
            skipped.append({"map": path.name, "reason": "out_of_scope_or_unreadable"})
            continue
        maps.append(result)

    by_variant = {
        variant: summarize_variant([item for item in maps if item["terrainVariant"] == variant], threshold)
        for variant in sorted(variants)
    }
    targets = composition_targets(maps)
    spatial_targets = spatial_grammar_targets(maps)
    flow_targets = mission_flow_targets(maps)
    dynamic_targets = terrain_dynamic_targets(maps)
    role_targets = sprite_role_targets(maps)
    all_unknown = sum(item["mappingGaps"]["unknownCellCount"] for item in maps)
    all_cells = sum(item["terrainComposition"]["totalCells"] for item in maps)
    return {
        "schema": 1,
        "scope": {
            "maps": str(data_dir),
            "variants": sorted(variants),
            "unknownConfidenceThreshold": threshold,
            "sources": [
                "Documentation/TileGroups.json",
                "Run/Scripts/MapGen/Terrain/Smoothing/Data/JungleData.js::bm_cf1_jungle_tree",
                "Run/Scripts/Common/Generated/Terrain.Ice.TreeRuntime.Sub0.js",
                "Tools/Lib/tile_semantics.py::STYLE_VISUAL_OVERRIDES",
                "Run/Data/Amiga/*.hit",
                "Run/Data/Amiga/*.bht",
                "Run/Data/Amiga/*.swp",
            ],
            "notes": [
                "HIT/BHT is authoritative for engine-walkable and dry-route terrain state.",
                "Routes use 4-way HIT/BHT subcell pathing collapsed back to map tiles.",
                "SWP tables are used only for destructible/lowering terrain reachability checks, not for base visual classification.",
                "Visual classes are used for style/proximity only.",
                "Jungle tile IDs below 240 are shared between sub0 and sub1.",
            ],
        },
        "summary": {
            "totalMaps": len(maps),
            "unknownCellFraction": r(all_unknown / all_cells, 5) if all_cells else 0,
            "byTerrainVariant": by_variant,
            "compositionTargets": targets,
            "spatialGrammarTargets": spatial_targets,
            "missionFlowTargets": flow_targets,
            "terrainDynamicTargets": dynamic_targets,
            "spriteRoleTargets": role_targets,
            "skipped": skipped,
        },
        "maps": maps,
    }


def markdown_table(rows: list[list[object]]) -> str:
    if not rows:
        return ""
    lines = ["| " + " | ".join(str(value) for value in rows[0]) + " |"]
    lines.append("| " + " | ".join("---" for _ in rows[0]) + " |")
    for row in rows[1:]:
        lines.append("| " + " | ".join(str(value) for value in row) + " |")
    return "\n".join(lines)


def stat_range(stat: dict | None, digits: int = 0) -> str:
    if not stat or not stat.get("n"):
        return "n/a"
    low, high = stat.get("targetRange", [None, None])
    median = stat.get("median")
    if low is None or high is None or median is None:
        return "n/a"
    if digits <= 0:
        return f"{low:.0f}-{high:.0f} ({median:.0f})"
    return f"{low:.{digits}f}-{high:.{digits}f} ({median:.{digits}f})"


def stat_percent_range(stat: dict | None) -> str:
    if not stat or not stat.get("n"):
        return "n/a"
    low, high = stat.get("targetRange", [None, None])
    median = stat.get("median")
    if low is None or high is None or median is None:
        return "n/a"
    return f"{low * 100:.0f}-{high * 100:.0f}% ({median * 100:.0f}%)"


def motif_summary(motifs: list[dict], limit: int = 3) -> str:
    if not motifs:
        return "n/a"
    parts = []
    for item in motifs[:limit]:
        signature = str(item.get("signature", ""))
        if len(signature) > 28:
            signature = signature[:25] + "..."
        parts.append(f"{signature}:{item.get('count', 0)}")
    return ", ".join(parts)


def count_summary(counts: dict | None, limit: int = 3) -> str:
    if not counts:
        return "none"
    items = sorted(counts.items(), key=lambda item: (-int(item[1]), str(item[0])))
    return ", ".join(f"{key}({value})" for key, value in items[:limit])


def swap_summary(swaps: list[dict] | None, limit: int = 3) -> str:
    if not swaps:
        return "none"
    parts = []
    for item in swaps[:limit]:
        parts.append(f"{item.get('sourceTileId')}->{item.get('targetTileId')}({item.get('count', 0)})")
    return ", ".join(parts)


def mapping_gap_summary(item: dict) -> str:
    label = f"{item.get('id')}:{item.get('count', 0)}"
    notes = []
    target = item.get("swapTarget")
    if target:
        notes.append(f"swp->{target.get('id')}:{target.get('passabilityClass')}")
    refs = []
    for ref in item.get("tileGroupReferences", [])[:2]:
        set_name = str(ref.get("set", "")).replace("/Amiga_", "/")
        refs.append(f"{set_name}:{ref.get('group')}")
    if refs:
        notes.append("tg=" + ",".join(refs))
    return f"{label} ({'; '.join(notes)})" if notes else label


def render_markdown(audit: dict) -> str:
    lines = [
        "# Original Map Style Audit",
        "",
        "Scope: CF1 retail Amiga originals for `jun_sub0`, `jun_sub1`, and `ice_sub0`.",
        "",
        "This is the first Random Map Quality task: mine originals before tuning generation. HIT/BHT drives passability, terrain-state analysis, and sub-tile route discovery; visual labels are used for style, proximity, and mapping-gap reporting.",
        "",
        "## Variant Summary",
        "",
    ]
    rows = [["Variant", "Maps", "Unknown", "Confidence", "Route", "Plain Run", "Land", "Water", "Tree", "Cliff", "Top Archetypes"]]
    for variant, info in sorted(audit["summary"]["byTerrainVariant"].items()):
        archetypes = ", ".join(f"{name}({count})" for name, count in list(info.get("archetypes", {}).items())[:3])
        visual = info.get("visualFractions", {})
        rows.append([
            variant,
            info.get("n", 0),
            percent(info.get("unknownCellFraction")),
            info.get("mappingConfidence", "n/a"),
            info.get("meanRouteLength", 0),
            info.get("meanLongestPlainRun", 0),
            percent(visual.get("land", 0)),
            percent(visual.get("water", 0)),
            percent(visual.get("tree", 0)),
            percent(visual.get("cliff", 0)),
            archetypes or "none",
        ])
    lines.append(markdown_table(rows))

    targets = audit["summary"].get("compositionTargets", {})
    variant_targets = targets.get("byTerrainVariant", {})
    if variant_targets:
        lines.extend(["", "## Composition Targets", ""])
        lines.append("Ranges use p25-p75 with median in parentheses. Full p10/p90 ranges are in the JSON.")
        lines.extend(["", "### By Terrain Variant", ""])
        target_rows = [[
            "Variant", "Maps", "Route", "Plain Run", "Tree", "Water", "Cliff",
            "R3 Tree", "Structures", "Pickups", "Pickup->Route"
        ]]
        for variant, info in sorted(variant_targets.items()):
            target_rows.append([
                variant,
                info.get("n", 0),
                stat_range(info.get("route", {}).get("routeLength")),
                stat_range(info.get("plainGroundRunLength")),
                stat_percent_range(info.get("terrainComposition", {}).get("visualFractions", {}).get("tree")),
                stat_percent_range(info.get("terrainComposition", {}).get("visualFractions", {}).get("water")),
                stat_percent_range(info.get("terrainComposition", {}).get("visualFractions", {}).get("cliff")),
                stat_percent_range(info.get("routeAdjacentCover", {}).get("3", {}).get("visualFractions", {}).get("tree")),
                stat_range(info.get("spriteCounts", {}).get("structures")),
                stat_range(info.get("pickupPlacement", {}).get("count")),
                stat_range(info.get("pickupPlacement", {}).get("toRouteMean"), 1),
            ])
        lines.append(markdown_table(target_rows))

        archetype_targets = targets.get("byArchetype", {})
        if archetype_targets:
            lines.extend(["", "### By Practical Archetype", ""])
            archetype_rows = [[
                "Archetype", "Maps", "Route", "Plain Run", "Tree", "Water",
                "R3 Tree", "Struct->Route", "Pickup->Route", "Struct->Pickup"
            ]]
            for archetype, info in sorted(archetype_targets.items()):
                archetype_rows.append([
                    archetype,
                    info.get("n", 0),
                    stat_range(info.get("route", {}).get("routeLength")),
                    stat_range(info.get("plainGroundRunLength")),
                    stat_percent_range(info.get("terrainComposition", {}).get("visualFractions", {}).get("tree")),
                    stat_percent_range(info.get("terrainComposition", {}).get("visualFractions", {}).get("water")),
                    stat_percent_range(info.get("routeAdjacentCover", {}).get("3", {}).get("visualFractions", {}).get("tree")),
                    stat_range(info.get("structureProximity", {}).get("toRouteMean"), 1),
                    stat_range(info.get("pickupPlacement", {}).get("toRouteMean"), 1),
                    stat_range(info.get("objectSpacing", {}).get("structures_to_pickups", {}).get("meanNearest"), 1),
                ])
            lines.append(markdown_table(archetype_rows))

            lines.extend(["", "### Archetype Membership", ""])
            for archetype, info in sorted(archetype_targets.items()):
                maps = ", ".join(info.get("maps", []))
                lines.append(f"- `{archetype}`: {maps}")

    role_targets = audit["summary"].get("spriteRoleTargets", {})
    role_variants = role_targets.get("byTerrainVariant", {})
    if role_variants:
        lines.extend(["", "## Sprite Role Targets", ""])
        lines.append("Sprite role targets summarize tactical actors and objective/support sprites separately from broad object groups. These are generator-facing counts and proximity ranges; raw `.spt` behavior fields still need separate documentation.")
        role_rows = [[
            "Variant", "Maps", "Mobile", "Turrets", "Pickups", "Doors",
            "Hostages", "Civilians", "Pickup->Enemy", "Door->Turret", "Top Enemies"
        ]]
        for variant, info in sorted(role_variants.items()):
            role_rows.append([
                variant,
                info.get("n", 0),
                stat_range(info.get("roleCounts", {}).get("mobile_enemies")),
                stat_range(info.get("roleCounts", {}).get("enemy_turrets")),
                stat_range(info.get("roleCounts", {}).get("pickups")),
                stat_range(info.get("roleCounts", {}).get("objective_doors")),
                stat_range(info.get("roleCounts", {}).get("hostages")),
                stat_range(info.get("roleCounts", {}).get("civilians")),
                stat_range(info.get("rolePairwise", {}).get("pickups_to_mobile_enemies", {}).get("meanNearest"), 1),
                stat_range(info.get("rolePairwise", {}).get("objective_doors_to_enemy_turrets", {}).get("meanNearest"), 1),
                count_summary(info.get("roleTypes", {}).get("mobile_enemies"), 2),
            ])
        lines.append(markdown_table(role_rows))

    flow_targets = audit["summary"].get("missionFlowTargets", {})
    flow_variants = flow_targets.get("byTerrainVariant", {})
    if flow_variants:
        lines.extend(["", "## Mission Flow Targets", ""])
        lines.append("Mission flow sequences concrete objectives first, reports enemy pressure and vehicle/helicopter support clusters around that route, and records per-leg mobility modes. SWP destructible/lowering terrain can be used as a reachability fallback. Civilian delivery maps also report the player support route and civilian NPC flow. The legacy single-target route remains in each map's `tactics` block for comparison.")
        flow_rows = [[
            "Variant", "Maps", "Confidence", "Route", "Goals", "Legs", "Leg Len",
            "Pressure", "Support", "Mobility", "Branches", "Return", "Common Orders"
        ]]
        for variant, info in sorted(flow_variants.items()):
            flow_rows.append([
                variant,
                info.get("n", 0),
                count_summary(info.get("confidence")),
                stat_range(info.get("routeLength")),
                stat_range(info.get("primaryGoalCount")),
                stat_range(info.get("legCount")),
                stat_range(info.get("legPathLength")),
                stat_range(info.get("pressureGoalCount")),
                stat_range(info.get("supportGoalCount")),
                count_summary(info.get("mobilityModes"), 2),
                stat_range(info.get("branchPointCount")),
                stat_range(info.get("returnExtractionLegCount")),
                count_summary(info.get("orderPatterns"), 2),
            ])
        lines.append(markdown_table(flow_rows))

        objective_flow = flow_targets.get("byObjective", {})
        if objective_flow:
            lines.extend(["", "### Flow By Objective", ""])
            objective_rows = [["Objective", "Maps", "Confidence", "Route", "Goals", "Legs", "Pressure", "Return", "Orders"]]
            for label, info in sorted(objective_flow.items()):
                objective_rows.append([
                    label,
                    info.get("n", 0),
                    count_summary(info.get("confidence")),
                    stat_range(info.get("routeLength")),
                    stat_range(info.get("primaryGoalCount")),
                    stat_range(info.get("legCount")),
                    stat_range(info.get("pressureGoalCount")),
                    stat_range(info.get("returnExtractionLegCount")),
                    count_summary(info.get("orderPatterns"), 2),
                ])
            lines.append(markdown_table(objective_rows))

    dynamic_targets = audit["summary"].get("terrainDynamicTargets", {})
    dynamic_variants = dynamic_targets.get("byTerrainVariant", {})
    if dynamic_variants:
        lines.extend(["", "## Terrain Dynamics Targets", ""])
        lines.append("SWP tile swaps describe destructible or lowering terrain. The audit keeps these separate from base visual classification, but walkable swap targets can explain routes that are not initially foot-reachable.")
        dynamic_rows = [[
            "Variant", "Maps", "Any Swap", "Walkable Swap", "Breakable Route",
            "Swap Tiles", "Walkable", "Near Route <=3", "Near Obj <=6", "Top Walkable Swaps"
        ]]
        for variant, info in sorted(dynamic_variants.items()):
            dynamic_rows.append([
                variant,
                info.get("n", 0),
                len(info.get("mapsWithAnySwap", [])),
                len(info.get("mapsWithWalkableSwap", [])),
                len(info.get("mapsWithBreakableRoute", [])),
                stat_range(info.get("swapTileCount")),
                stat_range(info.get("breakableWalkableTileCount")),
                stat_range(info.get("breakableNearRouteCount3")),
                stat_range(info.get("breakableNearObjectiveCount6")),
                swap_summary(info.get("topBreakableSwaps"), 4),
            ])
        lines.append(markdown_table(dynamic_rows))

        lines.extend(["", "### Dynamic Pair Grammar", ""])
        grammar_rows = [[
            "Variant", "Pair", "Count", "Maps", "Walk", "Kind", "Usage",
            "Route<=3", "Obj<=6", "Struct<=6", "Enemy<=6"
        ]]
        for variant, info in sorted(dynamic_variants.items()):
            for pair in info.get("dynamicPairGrammar", [])[:10]:
                grammar_rows.append([
                    variant,
                    f"{pair.get('sourceTileId')}->{pair.get('targetTileId')}",
                    pair.get("count", 0),
                    pair.get("mapCount", 0),
                    pair.get("walkableCount", 0),
                    pair.get("kind", "unknown"),
                    pair.get("usage", "unknown"),
                    pair.get("routeAdjacentCount3", 0),
                    pair.get("objectiveAdjacentCount6", 0),
                    pair.get("structureAdjacentCount6", 0),
                    pair.get("enemyAdjacentCount6", 0),
                ])
        lines.append(markdown_table(grammar_rows))

        dynamic_objectives = dynamic_targets.get("byObjective", {})
        if dynamic_objectives:
            lines.extend(["", "### Dynamics By Objective", ""])
            objective_rows = [[
                "Objective", "Maps", "Breakable Route", "Walkable", "Near Route <=3",
                "Near Obj <=6", "Route-Adjacent Swaps"
            ]]
            for label, info in sorted(dynamic_objectives.items()):
                objective_rows.append([
                    label,
                    info.get("n", 0),
                    len(info.get("mapsWithBreakableRoute", [])),
                    stat_range(info.get("breakableWalkableTileCount")),
                    stat_range(info.get("breakableNearRouteCount3")),
                    stat_range(info.get("breakableNearObjectiveCount6")),
                    swap_summary(info.get("topRouteAdjacentBreakableSwaps"), 4),
                ])
            lines.append(markdown_table(objective_rows))

    spatial_targets = audit["summary"].get("spatialGrammarTargets", {})
    spatial_variants = spatial_targets.get("byTerrainVariant", {})
    if spatial_variants:
        lines.extend(["", "## Spatial Grammar Targets", ""])
        lines.append("These ranges describe how originals assemble terrain around routes and objects. Detailed window motifs, arena data, and blob morphology are in `summary.spatialGrammarTargets` and each map's `spatialGrammar` block.")

        lines.extend(["", "### Route Phases", ""])
        phase_rows = [["Variant", "Phase", "Route Cells", "Tree", "Water", "Building", "Enemies", "Structures", "Pickups"]]
        for variant, info in sorted(spatial_variants.items()):
            for phase in ROUTE_PHASES:
                phase_info = info.get("routePhases", {}).get(phase, {})
                visual = phase_info.get("visualFractions", {})
                objects = phase_info.get("objectCounts", {})
                phase_rows.append([
                    variant,
                    phase,
                    stat_range(phase_info.get("routeCellCount")),
                    stat_percent_range(visual.get("tree")),
                    stat_percent_range(visual.get("water")),
                    stat_percent_range(visual.get("building")),
                    stat_range(objects.get("enemies")),
                    stat_range(objects.get("structures")),
                    stat_range(objects.get("pickups")),
                ])
        lines.append(markdown_table(phase_rows))

        lines.extend(["", "### Object Context Windows", ""])
        context_rows = [["Variant", "Group", "9x9 Plain", "9x9 Tree", "9x9 Water", "9x9 Building", "Top 7x7 Motifs"]]
        for variant, info in sorted(spatial_variants.items()):
            contexts = info.get("objectContextWindows", {})
            for group_name in ("enemies", "pickups", "structures", "vehicles"):
                group_info = contexts.get(group_name, {})
                w9 = group_info.get("9", {})
                w7 = group_info.get("7", {})
                visual = w9.get("visualFractions", {})
                context_rows.append([
                    variant,
                    group_name,
                    stat_percent_range(visual.get("land")),
                    stat_percent_range(visual.get("tree")),
                    stat_percent_range(visual.get("water")),
                    stat_percent_range(visual.get("building")),
                    motif_summary(w7.get("topMotifs", []), 2),
                ])
        lines.append(markdown_table(context_rows))

        lines.extend(["", "### Arenas, Open Ground, And Blobs", ""])
        shape_rows = [[
            "Variant", "Arenas", "Arena Clear", "Arena Enemies", "Clearings",
            "Clearing Area", "Corridor Width", "Route Interrupt", "Tree Blobs", "Water Blobs", "Cliff Blobs"
        ]]
        for variant, info in sorted(spatial_variants.items()):
            arenas = info.get("structureArenas", {})
            open_ground = info.get("openGround", {})
            morph = info.get("terrainMorphology", {})
            shape_rows.append([
                variant,
                stat_range(arenas.get("arenaCount")),
                stat_range(arenas.get("clearingCells")),
                stat_range(arenas.get("enemyCount")),
                stat_range(open_ground.get("clearingCount")),
                stat_range(open_ground.get("clearingArea")),
                stat_range(open_ground.get("corridorWidth")),
                stat_percent_range(open_ground.get("routePlainInterruptionRate")),
                stat_range(morph.get("tree", {}).get("componentCount")),
                stat_range(morph.get("water", {}).get("componentCount")),
                stat_range(morph.get("cliff", {}).get("componentCount")),
            ])
        lines.append(markdown_table(shape_rows))

        objective_targets = spatial_targets.get("byObjective", {})
        if objective_targets:
            lines.extend(["", "### Objective Grammar", ""])
            objective_rows = [["Objective", "Maps", "Mid Cells", "Structures", "Enemies", "Arenas", "Clearings", "Mid Tree"]]
            for label, info in sorted(objective_targets.items()):
                structures = info.get("objectContextWindows", {}).get("structures", {}).get("9", {}).get("objectCount")
                enemies = info.get("objectContextWindows", {}).get("enemies", {}).get("9", {}).get("objectCount")
                # Route tree cover is more useful than whole-map tree cover for objective grammar.
                route_tree = info.get("routePhases", {}).get("mid_route", {}).get("visualFractions", {}).get("tree")
                objective_rows.append([
                    label,
                    info.get("n", 0),
                    stat_range(info.get("routePhases", {}).get("mid_route", {}).get("routeCellCount")),
                    stat_range(structures),
                    stat_range(enemies),
                    stat_range(info.get("structureArenas", {}).get("arenaCount")),
                    stat_range(info.get("openGround", {}).get("clearingCount")),
                    stat_percent_range(route_tree),
                ])
            lines.append(markdown_table(objective_rows))

    lines.extend(["", "## Mapping Gaps", ""])
    for variant, info in sorted(audit["summary"]["byTerrainVariant"].items()):
        top = ", ".join(mapping_gap_summary(item) for item in info.get("topUnknownTiles", [])[:8])
        lines.append(f"- `{variant}` unknown cells: {percent(info.get('unknownCellFraction'))}; top IDs: {top or 'none'}")

    lines.extend(["", "## Map Atlas", ""])
    atlas = [["Map", "Variant", "Size", "Unknown", "Route", "Plain", "Dyn", "Dyn Route", "Archetypes", "Top Unknown"]]
    for item in audit["maps"]:
        top = ", ".join(f"{entry['id']}:{entry['count']}" for entry in item["mappingGaps"]["topUnknownTiles"][:5])
        dynamic_modes = sum(1 for leg in item.get("missionFlow", {}).get("legs", []) if leg.get("mobility") == "breakable_terrain")
        atlas.append([
            item["map"],
            item["terrainVariant"],
            f"{item['width']}x{item['height']}",
            percent(item["mappingGaps"]["unknownCellFraction"]),
            item["tactics"]["routeLength"],
            item["routeContext"]["longestPlainRun"],
            item.get("terrainDynamics", {}).get("breakableWalkableTileCount", 0),
            dynamic_modes,
            ", ".join(item["archetypes"]),
            top or "none",
        ])
    lines.append(markdown_table(atlas))

    lines.extend(["", "## What The JSON Contains", ""])
    lines.extend([
        "- `terrainComposition`: visual coverage plus HIT/BHT center and subcell feature fractions.",
        "- `mappingGaps`: unknown visual tile IDs with HIT/BHT summaries, TileGroups references, and SWP target diagnostics.",
        "- `objectProximity`: sprite/object groups measured against visual terrain, HIT/BHT terrain states, route, and key object pairs.",
        "- `spriteRoleProximity`: tactical sprite roles measured against visual terrain, HIT/BHT terrain states, route, and key role pairs.",
        "- `routeContext`: terrain fractions within 1, 3, 5, and 8 tiles of the approximate dry route.",
        "- `missionFlow`: ordered objective goals, pressure/support clusters, per-leg routes, branch candidates, return/extraction legs, and route confidence.",
        "- `missionFlow.civilianDelivery`: civilian/home pairing, player-to-civilian reachability, player-to-home support reachability, civilian-to-home reachability, support vehicles, and delivery classification.",
        "- `terrainDynamics`: SWP-derived destructible/lowering tile swaps that can create additional walkable routes.",
        "- `spatialGrammar`: route phases, local object-context windows, structure arenas, terrain motifs, open-ground grammar, and water/tree/cliff morphology.",
        "- `archetypes`: practical labels for later generator profile comparisons.",
        "- `summary.compositionTargets`: p25-p75 and p10-p90 target ranges for terrain composition, object spacing, route-adjacent cover, pickup placement, structure proximity, water/tree/cliff distance, and plain-ground run length.",
        "- `summary.missionFlowTargets`: p25-p75 and p10-p90 target ranges for ordered goals, objective legs, branch pressure, extraction/return legs, and flow confidence.",
        "- `summary.spriteRoleTargets`: p25-p75 and p10-p90 target ranges for tactical sprite role counts, role proximity, role pair spacing, and role type composition.",
        "- `summary.terrainDynamicTargets`: p25-p75 and p10-p90 target ranges for SWP swaps, walkable swap counts, route/objective adjacency, breakable-route usage, and dynamic pair grammar.",
        "- `summary.spatialGrammarTargets`: p25-p75 and p10-p90 target ranges for route phases, object windows, structure arenas, open-ground/corridor shape, terrain motifs, blob morphology, and objective-specific grammar.",
    ])
    lines.append("")
    return "\n".join(lines)


def write_outputs(audit: dict, out_path: Path | None, markdown_path: Path | None) -> None:
    if out_path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")
    if markdown_path:
        markdown_path.parent.mkdir(parents=True, exist_ok=True)
        markdown_path.write_text(render_markdown(audit), encoding="utf-8")


def parse_variants(raw: str | None) -> set[str]:
    if not raw:
        return set(DEFAULT_VARIANTS)
    return {item.strip() for item in raw.split(",") if item.strip()}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--build", action="store_true", help="Build the original-map style audit")
    parser.add_argument("--data-dir", type=Path, help="Override data directory (default: Run/Data/Amiga)")
    parser.add_argument("--variants", help="Comma-separated variants, default: jun_sub0,jun_sub1,ice_sub0")
    parser.add_argument("--unknown-threshold", type=float, default=0.05)
    parser.add_argument("--out", type=Path, help="Write JSON audit output")
    parser.add_argument("--markdown", type=Path, help="Write Markdown audit output")
    args = parser.parse_args()

    if not args.build:
        parser.print_help()
        return 0

    data_dir = args.data_dir or repo_root() / "Run" / "Data" / "Amiga"
    variants = parse_variants(args.variants)
    audit = build_audit(data_dir, variants, args.unknown_threshold)
    write_outputs(audit, args.out, args.markdown)

    print(f"audited {audit['summary']['totalMaps']} original maps")
    for variant, info in sorted(audit["summary"]["byTerrainVariant"].items()):
        print(
            f"  {variant}: n={info.get('n', 0)} "
            f"unknown={percent(info.get('unknownCellFraction'))} "
            f"confidence={info.get('mappingConfidence', 'n/a')} "
            f"route={info.get('meanRouteLength', 0)}"
        )
    if args.out:
        print(f"wrote {args.out}")
    if args.markdown:
        print(f"wrote {args.markdown}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
