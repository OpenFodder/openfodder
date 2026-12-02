"""Score generated maps against original-map design bands.

This is a generator-facing report, not a renderer. It audits generated maps
with the same map/sprite loaders used by the corpus tools, compares them to
retail jungle/ice maps, and highlights sameness across a sample batch.

The tool may generate samples through RegenerateRandomMap.ps1. It never uses
WSH/cscript or hand-patched map data.
"""

from __future__ import annotations

import argparse
import glob
import json
import math
import statistics
import subprocess
import sys
from collections import Counter, defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE.parent / "Lib"))
sys.path.insert(0, str(HERE))

from cf1_loader import load_map, repo_root  # noqa: E402
from tile_classes import build_classifier  # noqa: E402
import TacticsAudit as tactics  # noqa: E402


PROFILE_TARGETS = {
    "grammar_jungle": "jun_sub0",
    "grammar_beach": "jun_sub1",
    "grammar_ice": "ice_sub0",
    "classic_jungle": "jun_sub0",
    "dense_jungle_trails": "jun_sub0",
    "jungle_village": "jun_sub0",
    "jungle_base": "jun_sub0",
    "island_assault": "jun_sub0",
    "pvp_balanced_jungle": "jun_sub0",
    "jungle_beach": "jun_sub1",
    "pvp_beach_jungle": "jun_sub1",
    "ice_outpost": "ice_sub0",
}

DESIGN_METRICS = [
    "routeLength",
    "routeDirectness",
    "laneEstimate",
    "hardChokepointCount",
    "softChokepointCount",
    "sidePathOpportunityCount",
    "routeWidthP25",
    "routeWidthMedian",
    "routeNarrowFraction3",
    "treeFraction",
    "treeComponentCount",
    "largestTreeComponent",
    "waterFraction",
    "buildingTileCount",
    "structureCount",
    "structureNearestMean",
    "structureNearestMin",
    "enemyCount",
    "enemyRouteDistanceMean",
    "pickupCount",
    "pickupRouteDistanceMean",
]

SAMENESS_METRICS = [
    "routeLength",
    "routeDirectness",
    "routeWidthMedian",
    "routeNarrowFraction3",
    "treeFraction",
    "largestTreeComponent",
    "structureNearestMean",
    "enemyRouteDistanceMean",
]

MACRO_MASK_COLUMNS = 12
MACRO_MASK_ROWS = 8
MACRO_MASK_CHANNELS = ("water", "tree", "cliff", "route", "building")
MACRO_MASK_WEIGHTS = {
    "water": 1.25,
    "tree": 1.0,
    "cliff": 1.1,
    "route": 1.5,
    "building": 0.75,
}
# At 0.82 the audit catches maps that preserve the same large-scale terrain
# silhouette while still allowing ordinary local smoothing and decor changes.
# A stricter 0.90 cutoff missed two independently seeded ice mazes whose
# water/tree/route masks were plainly from the same macro layout (0.8496).
MACRO_NEAR_DUPLICATE_THRESHOLD = 0.82


def rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPO).as_posix()
    except ValueError:
        return path.as_posix()


def read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8-sig"))


def round_value(value: float | int | None, digits: int = 3) -> float:
    if value is None:
        return 0.0
    return round(float(value), digits)


def percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    pos = (len(ordered) - 1) * pct
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return ordered[lo]
    frac = pos - lo
    return (ordered[lo] * (1.0 - frac)) + (ordered[hi] * frac)


def summarize(values: Iterable[float | int | None], digits: int = 3) -> dict[str, Any]:
    cleaned = [
        float(value)
        for value in values
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))
    ]
    if not cleaned:
        return {
            "n": 0,
            "mean": None,
            "p10": None,
            "p25": None,
            "median": None,
            "p75": None,
            "p90": None,
            "min": None,
            "max": None,
        }
    return {
        "n": len(cleaned),
        "mean": round_value(statistics.fmean(cleaned), digits),
        "p10": round_value(percentile(cleaned, 0.10), digits),
        "p25": round_value(percentile(cleaned, 0.25), digits),
        "median": round_value(percentile(cleaned, 0.50), digits),
        "p75": round_value(percentile(cleaned, 0.75), digits),
        "p90": round_value(percentile(cleaned, 0.90), digits),
        "min": round_value(min(cleaned), digits),
        "max": round_value(max(cleaned), digits),
    }


def markdown_table(rows: list[list[object]]) -> str:
    if not rows:
        return ""
    out = ["| " + " | ".join(str(cell) for cell in rows[0]) + " |"]
    out.append("| " + " | ".join("---" for _ in rows[0]) + " |")
    for row in rows[1:]:
        out.append("| " + " | ".join(str(cell) for cell in row) + " |")
    return "\n".join(out)


def neighbours(point: tuple[int, int], width: int, height: int) -> Iterable[tuple[int, int]]:
    x, y = point
    if x > 0:
        yield x - 1, y
    if x + 1 < width:
        yield x + 1, y
    if y > 0:
        yield x, y - 1
    if y + 1 < height:
        yield x, y + 1


def component_sizes(grid: list[list[str]], target: str) -> list[int]:
    height = len(grid)
    width = len(grid[0]) if height else 0
    visited = [[False] * width for _ in range(height)]
    sizes: list[int] = []

    for sy in range(height):
        for sx in range(width):
            if visited[sy][sx] or grid[sy][sx] != target:
                continue
            visited[sy][sx] = True
            queue: deque[tuple[int, int]] = deque([(sx, sy)])
            size = 0
            while queue:
                x, y = queue.popleft()
                size += 1
                for nx, ny in neighbours((x, y), width, height):
                    if visited[ny][nx] or grid[ny][nx] != target:
                        continue
                    visited[ny][nx] = True
                    queue.append((nx, ny))
            sizes.append(size)
    return sizes


def macro_mask(
    grid: list[list[str]],
    route: list[tuple[int, int]] | None,
    columns: int = MACRO_MASK_COLUMNS,
    rows: int = MACRO_MASK_ROWS,
) -> dict[str, Any]:
    """Downsample actual terrain and the playable route into normalized masks.

    Scalar summaries can call two maps "different" because their tree count or
    route length moved slightly even when the water/tree/route silhouette is
    effectively identical. These channel masks retain where those features are.
    """
    height = len(grid)
    width = len(grid[0]) if height else 0
    route_cells = set(route or [])
    channels = {name: [] for name in MACRO_MASK_CHANNELS}
    dominant_cells: list[str] = []

    if not width or not height:
        return {
            "columns": columns,
            "rows": rows,
            "signature": "",
            "channels": channels,
        }

    for macro_y in range(rows):
        min_y = (macro_y * height) // rows
        max_y = max(min_y + 1, ((macro_y + 1) * height) // rows)
        for macro_x in range(columns):
            min_x = (macro_x * width) // columns
            max_x = max(min_x + 1, ((macro_x + 1) * width) // columns)
            area = max(1, (max_x - min_x) * (max_y - min_y))
            counts: Counter[str] = Counter()
            route_count = 0

            for y in range(min_y, min(max_y, height)):
                for x in range(min_x, min(max_x, width)):
                    counts[grid[y][x]] += 1
                    if (x, y) in route_cells:
                        route_count += 1

            values = {
                "water": counts.get("water", 0) / area,
                "tree": counts.get("tree", 0) / area,
                "cliff": counts.get("cliff", 0) / area,
                "route": route_count / area,
                "building": counts.get("building", 0) / area,
            }
            for name in MACRO_MASK_CHANNELS:
                channels[name].append(round_value(values[name], 4))

            # Compact human/audit signature. Route and buildings get priority
            # because they are intentionally thin and would never win a plain
            # dominant-terrain vote inside a 6x7-ish macro cell.
            if values["building"] > 0:
                token = "B"
            elif values["route"] >= 0.06:
                token = "R"
            elif values["water"] >= max(0.18, values["tree"], values["cliff"]):
                token = "W"
            elif values["cliff"] >= max(0.12, values["tree"]):
                token = "C"
            elif values["tree"] >= 0.24:
                token = "T"
            else:
                token = "L"
            dominant_cells.append(token)

    signature_rows = [
        "".join(dominant_cells[row * columns:(row + 1) * columns])
        for row in range(rows)
    ]
    return {
        "columns": columns,
        "rows": rows,
        "signature": "/".join(signature_rows),
        "channels": channels,
    }


def macro_mask_similarity(left: dict[str, Any], right: dict[str, Any]) -> float:
    """Weighted fuzzy-Jaccard similarity over non-land macro channels."""
    weighted_similarity = 0.0
    total_weight = 0.0
    left_channels = left.get("channels", {})
    right_channels = right.get("channels", {})

    for name in MACRO_MASK_CHANNELS:
        left_values = left_channels.get(name, [])
        right_values = right_channels.get(name, [])
        if len(left_values) != len(right_values) or not left_values:
            continue
        overlap = sum(min(float(a), float(b)) for a, b in zip(left_values, right_values))
        union = sum(max(float(a), float(b)) for a, b in zip(left_values, right_values))
        if union <= 0.000001:
            continue
        weight = MACRO_MASK_WEIGHTS[name]
        weighted_similarity += weight * (overlap / union)
        total_weight += weight

    if total_weight <= 0:
        return 1.0
    return weighted_similarity / total_weight


def macro_similarity_report(items: list[dict[str, Any]]) -> dict[str, Any]:
    pairs = []
    for left_index in range(len(items)):
        for right_index in range(left_index + 1, len(items)):
            similarity = macro_mask_similarity(
                items[left_index].get("macroMask", {}),
                items[right_index].get("macroMask", {}),
            )
            pairs.append({
                "left": Path(items[left_index]["map"]).name,
                "right": Path(items[right_index]["map"]).name,
                "similarity": round_value(similarity, 4),
            })

    pairs.sort(key=lambda pair: pair["similarity"], reverse=True)
    near_duplicates = [
        pair for pair in pairs
        if pair["similarity"] >= MACRO_NEAR_DUPLICATE_THRESHOLD
    ]
    return {
        "threshold": MACRO_NEAR_DUPLICATE_THRESHOLD,
        "pairCount": len(pairs),
        "nearDuplicateCount": len(near_duplicates),
        "nearestPairs": pairs[:10],
        "nearDuplicates": near_duplicates[:20],
        "status": "warn" if near_duplicates else "pass",
    }


def euclidean(left: tuple[int, int], right: tuple[int, int]) -> float:
    dx = left[0] - right[0]
    dy = left[1] - right[1]
    return math.sqrt((dx * dx) + (dy * dy))


def point_records(records: list[dict[str, Any]]) -> list[tuple[int, int]]:
    return [tuple(record["tile"]) for record in records]


def nearest_summary(points: list[tuple[int, int]]) -> dict[str, Any]:
    if len(points) < 2:
        return {"count": len(points), "mean": None, "min": None, "max": None}
    values = []
    for index, point in enumerate(points):
        best = None
        for other_index, other in enumerate(points):
            if other_index == index:
                continue
            distance = euclidean(point, other)
            if best is None or distance < best:
                best = distance
        if best is not None:
            values.append(best)
    return {
        "count": len(points),
        "mean": round_value(statistics.fmean(values), 2) if values else None,
        "min": round_value(min(values), 2) if values else None,
        "max": round_value(max(values), 2) if values else None,
    }


def route_distance_summary(points: list[tuple[int, int]], route: list[tuple[int, int]] | None) -> dict[str, Any]:
    if not points:
        return {"count": 0, "mean": None, "min": None, "max": None, "phaseCounts": {}}
    if not route:
        return {"count": len(points), "mean": None, "min": None, "max": None, "phaseCounts": {}}

    values = []
    phase_counts: Counter[str] = Counter()
    last = max(1, len(route) - 1)
    for point in points:
        best_dist = None
        best_index = 0
        for index, route_point in enumerate(route):
            dist = euclidean(point, route_point)
            if best_dist is None or dist < best_dist:
                best_dist = dist
                best_index = index
        values.append(float(best_dist or 0))
        fraction = best_index / last
        if fraction < 0.34:
            phase_counts["early"] += 1
        elif fraction < 0.68:
            phase_counts["mid"] += 1
        else:
            phase_counts["objective"] += 1

    return {
        "count": len(points),
        "mean": round_value(statistics.fmean(values), 2),
        "min": round_value(min(values), 2),
        "max": round_value(max(values), 2),
        "phaseCounts": dict(phase_counts),
    }


def route_widths(walkable: list[list[bool]], route: list[tuple[int, int]] | None) -> list[int]:
    if not route:
        return []
    height = len(walkable)
    width = len(walkable[0]) if height else 0
    if not width or not height:
        return []

    def is_walkable(x: int, y: int) -> bool:
        return 0 <= x < width and 0 <= y < height and walkable[y][x]

    widths = []
    step = max(1, len(route) // 48)
    for index in range(0, len(route), step):
        x, y = route[index]
        previous = route[max(0, index - 1)]
        nxt = route[min(len(route) - 1, index + 1)]
        dx = nxt[0] - previous[0]
        dy = nxt[1] - previous[1]
        if abs(dx) >= abs(dy):
            px, py = 0, 1
        else:
            px, py = 1, 0

        count = 1 if is_walkable(x, y) else 0
        for sign in (-1, 1):
            sx = x + px * sign
            sy = y + py * sign
            while is_walkable(sx, sy):
                count += 1
                sx += px * sign
                sy += py * sign
        if count:
            widths.append(count)
    return widths


def route_width_summary(widths: list[int]) -> dict[str, Any]:
    stats = summarize(widths, 2)
    narrow3 = sum(1 for value in widths if value <= 3)
    narrow5 = sum(1 for value in widths if value <= 5)
    return {
        "sampleCount": len(widths),
        "widths": stats,
        "narrowFractionAtMost3": round_value(narrow3 / len(widths), 4) if widths else 0,
        "narrowFractionAtMost5": round_value(narrow5 / len(widths), 4) if widths else 0,
    }


def load_metadata_for_map(path: Path) -> dict[str, Any]:
    sidecar = path.with_suffix(".mapgen.json")
    return read_json(sidecar)


def metadata_profile(metadata: dict[str, Any]) -> str:
    return (
        str(metadata.get("random", {}).get("profile") or "")
        or str(metadata.get("context", {}).get("profile") or "")
        or str(metadata.get("context", {}).get("grammarPlan", {}).get("profileName") or "")
    )


def metadata_seed(metadata: dict[str, Any]) -> Any:
    random_meta = metadata.get("random", {})
    context = metadata.get("context", {})
    return (
        random_meta.get("seed")
        or random_meta.get("selectedSeed")
        or context.get("selectedSeed")
        or context.get("requestedSeed")
    )


def metadata_layout(metadata: dict[str, Any]) -> str:
    context = metadata.get("context", {})
    accepted = context.get("acceptedSeedReport") or {}
    intent = context.get("grammarPlan", {}).get("intent", {})
    ice_layout = intent.get("iceLayout") or {}
    return str(
        ice_layout.get("name")
        or intent.get("layoutTemplate")
        or intent.get("style")
        or accepted.get("layoutTemplate")
        or context.get("layoutTemplate")
        or context.get("iceLayout")
        or ""
    )


def metadata_composition_variant(metadata: dict[str, Any]) -> str:
    context = metadata.get("context", {})
    accepted = context.get("acceptedSeedReport") or {}
    return str(
        accepted.get("compositionVariant")
        or context.get("compositionVariant")
        or ""
    )


def orientation_bucket(points: Iterable[tuple[int, int]], width: int, height: int) -> str:
    """Return the dominant normalized axis, independent of map aspect ratio."""
    normalized = [
        (x / max(1, width - 1), y / max(1, height - 1))
        for x, y in points
    ]
    if len(normalized) < 2:
        return "none"

    mean_x = statistics.fmean(point[0] for point in normalized)
    mean_y = statistics.fmean(point[1] for point in normalized)
    var_x = statistics.fmean((point[0] - mean_x) ** 2 for point in normalized)
    var_y = statistics.fmean((point[1] - mean_y) ** 2 for point in normalized)
    covariance = statistics.fmean(
        (point[0] - mean_x) * (point[1] - mean_y)
        for point in normalized
    )
    if var_x + var_y < 0.0001:
        return "point"

    angle = math.degrees(0.5 * math.atan2(2 * covariance, var_x - var_y)) % 180
    if angle < 22.5 or angle >= 157.5:
        return "horizontal"
    if angle < 67.5:
        return "diagonal_down"
    if angle < 112.5:
        return "vertical"
    return "diagonal_up"


def topology_summary(
    grid: list[list[str]],
    route: list[tuple[int, int]] | None,
    start: tuple[int, int] | None,
    target: tuple[int, int] | None,
    metadata: dict[str, Any],
) -> dict[str, str]:
    height = len(grid)
    width = len(grid[0]) if height else 0
    water_points = [
        (x, y)
        for y, row in enumerate(grid)
        for x, cell in enumerate(row)
        if cell == "water"
    ]
    route_axis_points = [start, target] if start and target else (route or [])
    route_orientation = orientation_bucket(route_axis_points, width, height)
    water_orientation = orientation_bucket(water_points, width, height)
    rendered = f"route:{route_orientation}|water:{water_orientation}"
    variant = metadata_composition_variant(metadata)
    layout = metadata_layout(metadata)
    authored = f"variant:{variant or 'none'}|layout:{layout or 'unknown'}"
    return {
        "compositionVariant": variant,
        "layout": layout,
        "routeOrientation": route_orientation,
        "waterOrientation": water_orientation,
        "renderedSignature": rendered,
        "authoredSignature": authored,
    }


def metadata_tactical(metadata: dict[str, Any]) -> dict[str, Any]:
    context = metadata.get("context", {})
    accepted = context.get("acceptedSeedReport") or {}
    reachability = accepted.get("reachability") or {}
    tactical = reachability.get("tactical") or context.get("tactical") or {}
    return tactical if isinstance(tactical, dict) else {}


def apply_metadata_tactical_metrics(metrics: dict[str, Any], metadata: dict[str, Any]) -> dict[str, Any]:
    tactical = metadata_tactical(metadata)
    if not tactical:
        return {}

    route_width = tactical.get("finalRouteWidth") or tactical.get("routeWidth") or {}
    if not isinstance(route_width, dict) or not route_width.get("sampleCount"):
        route_width = {}

    overrides: dict[str, Any] = {}
    if isinstance(tactical.get("routeLength"), (int, float)):
        overrides["routeLength"] = int(tactical["routeLength"])
    if isinstance(tactical.get("laneEstimate"), (int, float)):
        overrides["laneEstimate"] = int(tactical["laneEstimate"])
    if isinstance(tactical.get("chokepointCount"), (int, float)):
        overrides["hardChokepointCount"] = int(tactical["chokepointCount"])

    if route_width:
        overrides["routeWidthP25"] = round_value(route_width.get("p25") or 0, 2)
        overrides["routeWidthMedian"] = round_value(route_width.get("median") or 0, 2)
        overrides["routeNarrowFraction3"] = round_value(route_width.get("narrowFractionAtMost3") or 0, 4)
        overrides["routeNarrowFraction5"] = round_value(route_width.get("narrowFractionAtMost5") or 0, 4)

    metrics.update(overrides)
    return {
        "source": "metadata_final_route" if route_width else "metadata_tactical",
        "tactical": tactical,
        "overrides": overrides,
    }


def terrain_variant(world: dict[str, Any]) -> str:
    return f"{world['prefix']}_{world.get('sub_variant') or 'sub0'}"


def target_variant(world: dict[str, Any], metadata: dict[str, Any]) -> str:
    profile = metadata_profile(metadata)
    if profile in PROFILE_TARGETS:
        return PROFILE_TARGETS[profile]
    return terrain_variant(world)


def map_design_metrics(path: Path, campaign_index: dict[str, dict[str, Any]] | None = None) -> dict[str, Any] | None:
    world = load_map(path)
    if not world or world["prefix"] not in tactics.BIOME_SCOPE:
        return None

    sub_variant = world.get("sub_variant") or "sub0"
    classifier = build_classifier(world["prefix"], sub_variant)
    grid = tactics.class_grid(world, classifier)
    walkable = tactics.walkable_grid(grid)
    records = tactics.parse_spt(path.with_suffix(".spt"), world["width"], world["height"])
    groups, type_counts = tactics.classify_sprites(records)
    campaign = (campaign_index or {}).get(path.stem.lower(), {})

    player_points = point_records(groups["players"])
    start = tactics.nearest_walkable(walkable, tactics.centroid(player_points))
    candidates = tactics.objective_candidates(groups, campaign)
    target, route, target_label = tactics.pick_route_target(walkable, start, candidates)

    hard = tactics.cut_clusters(walkable, start, target, route)
    hard_cells: set[tuple[int, int]] = set()
    route_set = set(route or [])
    for group in hard:
        min_x, min_y, max_x, max_y = group["bounds"]
        for y in range(min_y, max_y + 1):
            for x in range(min_x, max_x + 1):
                if (x, y) in route_set:
                    hard_cells.add((x, y))
    soft = tactics.soft_chokepoint_clusters(walkable, route, hard_cells)
    lanes = tactics.lane_estimate(walkable, start, target)
    side_paths = tactics.side_path_opportunities(walkable, route)

    width_summary = route_width_summary(route_widths(walkable, route))
    tree_sizes = component_sizes(grid, "tree")
    visual_counts = Counter(cell for row in grid for cell in row)
    area = max(1, world["width"] * world["height"])
    structure_points = point_records(groups["structures"])
    enemy_points = point_records(groups["enemies"])
    pickup_points = point_records(groups["pickups"])
    structure_spacing = nearest_summary(structure_points)
    enemy_route = route_distance_summary(enemy_points, route)
    pickup_route = route_distance_summary(pickup_points, route)
    structure_route = route_distance_summary(structure_points, route)

    direct = 0.0
    if start and target and route:
        direct_distance = max(1, abs(start[0] - target[0]) + abs(start[1] - target[1]))
        direct = len(route) / direct_distance

    metadata = load_metadata_for_map(path)
    metrics = {
        "routeLength": len(route) if route else 0,
        "routeDirectness": round_value(direct, 3),
        "laneEstimate": lanes,
        "hardChokepointCount": len(hard),
        "softChokepointCount": len(soft),
        "sidePathOpportunityCount": len(side_paths),
        "routeWidthP25": width_summary["widths"].get("p25") or 0,
        "routeWidthMedian": width_summary["widths"].get("median") or 0,
        "routeNarrowFraction3": width_summary["narrowFractionAtMost3"],
        "routeNarrowFraction5": width_summary["narrowFractionAtMost5"],
        "treeFraction": round_value(visual_counts.get("tree", 0) / area, 5),
        "treeComponentCount": len(tree_sizes),
        "largestTreeComponent": max(tree_sizes) if tree_sizes else 0,
        "waterFraction": round_value(visual_counts.get("water", 0) / area, 5),
        "buildingTileCount": visual_counts.get("building", 0),
        "structureCount": len(structure_points),
        "structureNearestMean": structure_spacing["mean"] or 0,
        "structureNearestMin": structure_spacing["min"] or 0,
        "structureRouteDistanceMean": structure_route["mean"] or 0,
        "enemyCount": len(enemy_points),
        "enemyRouteDistanceMean": enemy_route["mean"] or 0,
        "pickupCount": len(pickup_points),
        "pickupRouteDistanceMean": pickup_route["mean"] or 0,
    }
    route_metric_source = apply_metadata_tactical_metrics(metrics, metadata)
    spatial_mask = macro_mask(grid, route)
    topology = topology_summary(grid, route, start, target, metadata)

    return {
        "map": rel(path),
        "spt": rel(path.with_suffix(".spt")) if path.with_suffix(".spt").is_file() else "",
        "metadataPath": rel(path.with_suffix(".mapgen.json")) if path.with_suffix(".mapgen.json").is_file() else "",
        "profile": metadata_profile(metadata),
        "seed": metadata_seed(metadata),
        "iceLayout": metadata_layout(metadata),
        "compositionVariant": metadata_composition_variant(metadata),
        "terrainVariant": terrain_variant(world),
        "targetVariant": target_variant(world, metadata),
        "width": world["width"],
        "height": world["height"],
        "route": {
            "start": list(start) if start else None,
            "target": list(target) if target else None,
            "targetKind": target_label,
            "width": width_summary,
            "metricSource": route_metric_source,
        },
        "spriteCounts": type_counts,
        "keyPoints": {
            "structures": [list(point) for point in structure_points],
            "enemies": [list(point) for point in enemy_points],
            "pickups": [list(point) for point in pickup_points],
        },
        "phaseCounts": {
            "enemies": enemy_route["phaseCounts"],
            "pickups": pickup_route["phaseCounts"],
            "structures": structure_route["phaseCounts"],
        },
        "macroMask": spatial_mask,
        "topology": topology,
        "designMetrics": metrics,
    }


def build_original_targets(data_dir: Path, variants: set[str]) -> dict[str, Any]:
    campaign_index = tactics.load_campaign_index(REPO / "Run" / "Campaigns" / "Cannon Fodder.ofc")
    maps = []
    skipped = []
    for path in sorted(data_dir.glob("mapm*.map")):
        try:
            item = map_design_metrics(path, campaign_index)
        except Exception as exc:
            skipped.append({"map": rel(path), "reason": str(exc)})
            continue
        if not item or item["terrainVariant"] not in variants:
            continue
        maps.append(item)

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in maps:
        grouped[item["terrainVariant"]].append(item)

    targets = {}
    for variant, items in sorted(grouped.items()):
        targets[variant] = {
            "n": len(items),
            "maps": [Path(item["map"]).name for item in items],
            "metrics": {
                key: summarize((item["designMetrics"].get(key) for item in items), 3)
                for key in DESIGN_METRICS
            },
        }

    return {
        "targets": targets,
        "sourceMapCount": len(maps),
        "skipped": skipped,
    }


def compare_metric(value: float, target: dict[str, Any]) -> tuple[str, str]:
    if not target or not target.get("n"):
        return "no_target", "no_original_target"
    p25 = target.get("p25")
    p75 = target.get("p75")
    p10 = target.get("p10")
    p90 = target.get("p90")
    low = target.get("min")
    high = target.get("max")
    if p25 is not None and p75 is not None and p25 <= value <= p75:
        return "pass", ""
    if p10 is not None and p90 is not None and p10 <= value <= p90:
        return "warn", "outside_core_band"
    if low is not None and high is not None and low <= value <= high:
        return "warn", "outside_wide_band"
    return "fail", "outside_original_range"


def score_generated_map(item: dict[str, Any], targets: dict[str, Any]) -> dict[str, Any]:
    variant = item.get("targetVariant", "")
    variant_targets = targets.get(variant, {}).get("metrics", {})
    checks = []
    status_counts: Counter[str] = Counter()

    for key in DESIGN_METRICS:
        value = float(item["designMetrics"].get(key) or 0)
        target = variant_targets.get(key, {})
        status, reason = compare_metric(value, target)
        status_counts[status] += 1
        checks.append({
            "metric": key,
            "value": round_value(value, 4),
            "status": status,
            "reason": reason,
            "target": {
                "p25": target.get("p25"),
                "p75": target.get("p75"),
                "p10": target.get("p10"),
                "p90": target.get("p90"),
                "min": target.get("min"),
                "max": target.get("max"),
            },
        })

    score = max(0, 100 - (status_counts["warn"] * 3) - (status_counts["fail"] * 8))
    return {
        **item,
        "designScore": score,
        "status": "fail" if status_counts["fail"] else ("warn" if status_counts["warn"] else "pass"),
        "statusCounts": dict(status_counts),
        "checks": checks,
        "topReasons": [
            {"metric": check["metric"], "reason": check["reason"], "value": check["value"]}
            for check in checks
            if check["status"] in {"warn", "fail"}
        ][:10],
    }


def coefficient_of_variation(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    mean = statistics.fmean(values)
    if abs(mean) < 0.000001:
        return 0.0
    return statistics.pstdev(values) / abs(mean)


def rounded_signature(item: dict[str, Any]) -> str:
    metrics = item["designMetrics"]
    parts = [
        item.get("iceLayout") or item.get("profile") or "unknown",
        str(round(float(metrics.get("routeLength") or 0) / 8) * 8),
        str(round(float(metrics.get("treeFraction") or 0) * 20) / 20),
        str(round(float(metrics.get("routeWidthMedian") or 0))),
        str(round(float(metrics.get("structureNearestMean") or 0) / 4) * 4),
    ]
    return "|".join(parts)


def sameness_report(items: list[dict[str, Any]]) -> dict[str, Any]:
    if not items:
        return {"status": "no_samples"}

    signatures = Counter(rounded_signature(item) for item in items)
    layout_counts = Counter(item.get("iceLayout") or item.get("profile") or "unknown" for item in items)
    composition_counts = Counter(item.get("compositionVariant") or "unlabelled" for item in items)
    rendered_topologies = Counter(
        item.get("topology", {}).get("renderedSignature") or "unknown"
        for item in items
    )
    metric_cv = {}
    low_variation = []
    for key in SAMENESS_METRICS:
        values = [float(item["designMetrics"].get(key) or 0) for item in items]
        cv = round_value(coefficient_of_variation(values), 4)
        metric_cv[key] = cv
        if len(items) >= 4 and cv < 0.08:
            low_variation.append(key)

    duplicate_signatures = sum(count - 1 for count in signatures.values() if count > 1)
    macro_similarity = macro_similarity_report(items)
    layout_status = "pass" if len(layout_counts) >= min(3, len(items)) else "warn"
    signature_status = "pass" if duplicate_signatures <= max(1, len(items) // 4) else "warn"
    variation_status = "pass" if len(low_variation) <= 2 else "warn"
    topology_minimum = min(3, len(items))
    topology_status = "pass" if len(rendered_topologies) >= topology_minimum else "warn"
    status = "warn" if "warn" in {
        layout_status,
        signature_status,
        variation_status,
        macro_similarity["status"],
        topology_status,
    } else "pass"

    return {
        "status": status,
        "sampleCount": len(items),
        "layoutCounts": dict(layout_counts),
        "compositionVariantCounts": dict(composition_counts),
        "renderedTopologyCounts": dict(rendered_topologies),
        "duplicateSignatureCount": duplicate_signatures,
        "topSignatures": [{"signature": key, "count": count} for key, count in signatures.most_common(8)],
        "metricCoefficientOfVariation": metric_cv,
        "lowVariationMetrics": low_variation,
        "macroSimilarity": macro_similarity,
        "checks": {
            "layoutSpread": layout_status,
            "signatureSpread": signature_status,
            "metricSpread": variation_status,
            "macroMaskSimilarity": macro_similarity["status"],
            "renderedTopologySpread": topology_status,
        },
    }


def split_seed_list(values: list[str]) -> list[int]:
    seeds: list[int] = []
    for value in values:
        for part in value.split(","):
            part = part.strip()
            if part:
                seeds.append(int(part, 0))
    return seeds


def generate_maps(args: argparse.Namespace) -> tuple[list[Path], list[dict[str, Any]]]:
    profiles = args.profile or []
    seeds = split_seed_list(args.seed or [])
    if args.seed_count:
        seeds.extend(args.seed_start + index for index in range(args.seed_count))
    if not profiles or not seeds:
        return [], []

    root = repo_root()
    out_dir = args.generated_dir or root / "MapDumps" / "GeneratedDesignScore" / "Maps"
    out_dir.mkdir(parents=True, exist_ok=True)
    script = args.regenerate_script or root / "Tools" / "Pipeline" / "RegenerateRandomMap.ps1"
    generated = []
    failures = []

    for profile in profiles:
        for seed in seeds:
            stem = f"{profile}_{seed}"
            map_path = out_dir / f"{stem}.map"
            metadata_path = out_dir / f"{stem}.mapgen.json"
            command = [
                "powershell",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script),
                "-Seed",
                str(seed),
                "-Profile",
                profile,
                "-MapPath",
                str(map_path),
                "-MetadataPath",
                str(metadata_path),
            ]
            result = subprocess.run(
                command,
                cwd=root,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            if result.returncode == 0 and map_path.is_file():
                generated.append(map_path)
            else:
                failures.append({
                    "profile": profile,
                    "seed": seed,
                    "returncode": result.returncode,
                    "stdout": result.stdout.strip(),
                    "stderr": result.stderr.strip(),
                })
    return generated, failures


def expand_map_inputs(args: argparse.Namespace) -> list[Path]:
    paths: list[Path] = []
    for value in args.map or []:
        paths.append(value)
    for directory in args.map_dir or []:
        paths.extend(sorted(directory.glob("*.map")))
    for pattern in args.glob or []:
        paths.extend(Path(match) for match in glob.glob(pattern))

    unique = []
    seen = set()
    for path in paths:
        resolved = path.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        unique.append(path)
    return unique


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    data_dir = args.data_dir or repo_root() / "Run" / "Data" / "Amiga"
    variants = {item.strip() for item in (args.variants or "jun_sub0,jun_sub1,ice_sub0").split(",") if item.strip()}
    original = build_original_targets(data_dir, variants)
    generated_paths, generation_failures = generate_maps(args)
    map_paths = expand_map_inputs(args) + generated_paths
    generated = []
    skipped = []

    for path in map_paths:
        try:
            item = map_design_metrics(path, {})
        except Exception as exc:
            skipped.append({"map": rel(path), "reason": str(exc)})
            continue
        if not item:
            skipped.append({"map": rel(path), "reason": "out_of_scope_or_unreadable"})
            continue
        generated.append(score_generated_map(item, original["targets"]))

    by_group: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in generated:
        group = f"{item.get('profile') or 'unknown'}->{item.get('targetVariant') or item.get('terrainVariant')}"
        by_group[group].append(item)

    summary = {}
    for group, items in sorted(by_group.items()):
        summary[group] = {
            "n": len(items),
            "averageDesignScore": round_value(statistics.fmean(item["designScore"] for item in items), 2),
            "statusCounts": dict(Counter(item["status"] for item in items)),
            "layoutCounts": dict(Counter(item.get("iceLayout") or "unknown" for item in items)),
            "metrics": {
                key: summarize((item["designMetrics"].get(key) for item in items), 3)
                for key in DESIGN_METRICS
            },
            "sameness": sameness_report(items),
        }

    return {
        "schema": 1,
        "generatedAtUtc": datetime.now(timezone.utc).isoformat(),
        "scope": {
            "dataDir": rel(data_dir),
            "variants": sorted(variants),
            "inputMaps": [rel(path) for path in map_paths],
        },
        "originalTargets": original,
        "summary": summary,
        "generatedMaps": generated,
        "skipped": skipped,
        "generationFailures": generation_failures,
    }


def target_cell(check: dict[str, Any]) -> str:
    target = check.get("target", {})
    if target.get("p25") is None or target.get("p75") is None:
        return "n/a"
    return f"{target.get('p25')}-{target.get('p75')}"


def metric_cell(group: dict[str, Any], key: str) -> str:
    stat = group.get("metrics", {}).get(key, {})
    if stat.get("mean") is None:
        return "n/a"
    return str(stat.get("mean"))


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Generated Map Design Score",
        "",
        "Generated maps compared to original CF1 jungle/ice design bands. Core bands are original p25-p75; wide bands are p10-p90.",
        "",
        "## Summary",
        "",
    ]

    rows = [["Group", "Maps", "Score", "Status", "Layouts", "Route", "Width", "Narrow", "Tree", "Struct Spacing", "Sameness"]]
    for group, info in sorted(report.get("summary", {}).items()):
        statuses = ", ".join(f"{key}:{value}" for key, value in sorted(info.get("statusCounts", {}).items()))
        layouts = ", ".join(f"{key}:{value}" for key, value in sorted(info.get("layoutCounts", {}).items()) if key)
        sameness = info.get("sameness", {})
        rows.append([
            group,
            info.get("n", 0),
            info.get("averageDesignScore", 0),
            statuses or "none",
            layouts or "n/a",
            metric_cell(info, "routeLength"),
            metric_cell(info, "routeWidthMedian"),
            metric_cell(info, "routeNarrowFraction3"),
            metric_cell(info, "treeFraction"),
            metric_cell(info, "structureNearestMean"),
            sameness.get("status", "n/a"),
        ])
    lines.append(markdown_table(rows))

    lines.extend(["", "## Sameness Checks", ""])
    for group, info in sorted(report.get("summary", {}).items()):
        sameness = info.get("sameness", {})
        low = ", ".join(sameness.get("lowVariationMetrics", [])) or "none"
        layouts = ", ".join(f"{key}:{value}" for key, value in sameness.get("layoutCounts", {}).items())
        variants = ", ".join(f"{key}:{value}" for key, value in sameness.get("compositionVariantCounts", {}).items())
        topologies = ", ".join(f"{key}:{value}" for key, value in sameness.get("renderedTopologyCounts", {}).items())
        lines.append(
            f"- `{group}`: status `{sameness.get('status', 'n/a')}`, layouts {layouts or 'n/a'}, "
            f"variants {variants or 'n/a'}, rendered topologies {topologies or 'n/a'}, "
            f"duplicate signatures {sameness.get('duplicateSignatureCount', 0)}, "
            f"macro near-duplicates {sameness.get('macroSimilarity', {}).get('nearDuplicateCount', 0)}, "
            f"low-variation metrics {low}"
        )
        for pair in sameness.get("macroSimilarity", {}).get("nearestPairs", [])[:3]:
            lines.append(
                f"  - `{pair['left']}` vs `{pair['right']}`: macro similarity {pair['similarity']}"
            )

    lines.extend(["", "## Per-Map Results", ""])
    rows = [["Map", "Profile", "Seed", "Layout", "Variant", "Score", "Status", "Top Reasons"]]
    for item in report.get("generatedMaps", []):
        reasons = ", ".join(f"{entry['metric']}:{entry['reason']}" for entry in item.get("topReasons", [])[:4]) or "none"
        rows.append([
            Path(item["map"]).name,
            item.get("profile", ""),
            item.get("seed", ""),
            item.get("iceLayout", ""),
            item.get("targetVariant", ""),
            item.get("designScore", 0),
            item.get("status", ""),
            reasons,
        ])
    lines.append(markdown_table(rows))

    lines.extend(["", "## Failed/Warned Checks", ""])
    rows = [["Map", "Metric", "Value", "Status", "Reason", "Core Target"]]
    for item in report.get("generatedMaps", []):
        for check in item.get("checks", []):
            if check["status"] == "pass":
                continue
            rows.append([
                Path(item["map"]).name,
                check["metric"],
                check["value"],
                check["status"],
                check["reason"],
                target_cell(check),
            ])
    if len(rows) == 1:
        lines.append("No generated checks warned or failed.")
    else:
        lines.append(markdown_table(rows))

    if report.get("generationFailures"):
        lines.extend(["", "## Generation Failures", ""])
        for item in report["generationFailures"]:
            lines.append(f"- `{item['profile']}` seed `{item['seed']}`: exit {item['returncode']} {item.get('stderr', '')}")

    if report.get("skipped"):
        lines.extend(["", "## Skipped", ""])
        for item in report["skipped"]:
            lines.append(f"- `{item['map']}`: {item['reason']}")

    return "\n".join(lines).rstrip() + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", action="store_true", help="Build the generated design score report")
    parser.add_argument("--map", action="append", type=Path, help="Existing generated .map to audit")
    parser.add_argument("--map-dir", action="append", type=Path, help="Directory containing generated .map files")
    parser.add_argument("--glob", action="append", help="Glob for generated .map files")
    parser.add_argument("--profile", action="append", help="Generate samples for this MapGen profile")
    parser.add_argument("--seed", action="append", default=[], help="Seed or comma-separated seeds")
    parser.add_argument("--seed-start", type=int, default=1)
    parser.add_argument("--seed-count", type=int, default=0)
    parser.add_argument("--generated-dir", type=Path)
    parser.add_argument("--regenerate-script", type=Path)
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--variants", default="jun_sub0,jun_sub1,ice_sub0")
    parser.add_argument("--out", type=Path, default=REPO / "Documentation" / "Generated" / "GeneratedDesignScore.json")
    parser.add_argument("--markdown", type=Path, default=REPO / "Documentation" / "Generated" / "GeneratedDesignScore.md")
    args = parser.parse_args()

    if not args.build:
        parser.print_help()
        return 0

    report = build_report(args)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.markdown.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    args.markdown.write_text(render_markdown(report), encoding="utf-8")

    print(f"scored {len(report['generatedMaps'])} generated maps")
    for group, info in sorted(report["summary"].items()):
        sameness = info.get("sameness", {}).get("status", "n/a")
        print(f"  {group}: n={info['n']} score={info['averageDesignScore']} sameness={sameness}")
    if report.get("generationFailures"):
        print(f"generation failures {len(report['generationFailures'])}")
    if report.get("skipped"):
        print(f"skipped {len(report['skipped'])} maps")
    print(f"wrote {args.out}")
    print(f"wrote {args.markdown}")
    return 1 if report.get("generationFailures") else 0


if __name__ == "__main__":
    raise SystemExit(main())
