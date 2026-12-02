"""Mine original jungle/ice maps for route archetype targets.

This reads retail CF1 Amiga `mapm*.map` files plus matching `.spt` sprite data
and emits metrics useful for procedural route profiles: route width samples,
tree cover near route, tree tile adjacency, chokepoints, and structure spacing.
It is a corpus scanner only; it does not generate or patch maps.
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

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
sys.path.insert(0, str(SCRIPT_DIR.parent / "Lib"))

from cf1_loader import load_map, repo_root  # noqa: E402
from subtile_pathing import SubtileNavigator  # noqa: E402
from tile_classes import build_classifier  # noqa: E402
from tile_semantics import build_semantics  # noqa: E402
from TacticsAudit import (  # noqa: E402
    BIOME_SCOPE,
    centroid,
    class_grid,
    classify_sprites,
    cut_clusters,
    load_campaign_index,
    objective_candidates,
    parse_spt,
    pick_route_target,
    soft_chokepoint_clusters,
    terrain_coverage,
)


TREE_CLASS = "tree"
BLOCKING_CLASSES = {"water", "tree", "building", "cliff"}
PHASE_COUNT = 4


def rounded(value: float | int | None, digits: int = 3) -> float | int | None:
    if value is None:
        return None
    if isinstance(value, int):
        return value
    return round(float(value), digits)


def percentile(values: list[float | int], fraction: float) -> float | None:
    if not values:
        return None
    if len(values) == 1:
        return float(values[0])
    ordered = sorted(float(value) for value in values)
    position = max(0.0, min(1.0, fraction)) * (len(ordered) - 1)
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    if lower == upper:
        return ordered[lower]
    blend = position - lower
    return ordered[lower] * (1.0 - blend) + ordered[upper] * blend


def sample_summary(values: list[float | int]) -> dict:
    if not values:
        return {"count": 0}
    floats = [float(value) for value in values]
    return {
        "count": len(values),
        "min": rounded(min(floats), 2),
        "p10": rounded(percentile(floats, 0.10), 2),
        "median": rounded(percentile(floats, 0.50), 2),
        "mean": rounded(statistics.fmean(floats), 2),
        "p90": rounded(percentile(floats, 0.90), 2),
        "max": rounded(max(floats), 2),
    }


def neighbours8(point: tuple[int, int], width: int, height: int) -> Iterable[tuple[int, int]]:
    x, y = point
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dx == 0 and dy == 0:
                continue
            nx, ny = x + dx, y + dy
            if 0 <= nx < width and 0 <= ny < height:
                yield nx, ny


def route_tangent(route: list[tuple[int, int]], index: int) -> tuple[int, int]:
    if not route:
        return 1, 0
    left = route[max(0, index - 2)]
    right = route[min(len(route) - 1, index + 2)]
    dx = right[0] - left[0]
    dy = right[1] - left[1]
    if abs(dx) >= abs(dy):
        return 1 if dx >= 0 else -1, 0
    return 0, 1 if dy >= 0 else -1


def cross_width(walkable: list[list[bool]], route: list[tuple[int, int]], index: int) -> int:
    if not route:
        return 0
    height = len(walkable)
    width = len(walkable[0]) if height else 0
    x, y = route[index]
    if not (0 <= x < width and 0 <= y < height) or not walkable[y][x]:
        return 0

    tx, ty = route_tangent(route, index)
    nx, ny = -ty, tx
    total = 1
    for sign in (-1, 1):
        cx, cy = x + nx * sign, y + ny * sign
        while 0 <= cx < width and 0 <= cy < height and walkable[cy][cx]:
            total += 1
            cx += nx * sign
            cy += ny * sign
    return total


def longest_true_run(values: list[bool]) -> int:
    best = 0
    current = 0
    for value in values:
        if value:
            current += 1
            best = max(best, current)
        else:
            current = 0
    return best


def route_width_profile(walkable: list[list[bool]], route: list[tuple[int, int]] | None) -> dict:
    if not route:
        return {"samples": sample_summary([]), "narrowAtMost3Fraction": 0, "longestNarrowAtMost3Run": 0}
    samples = [cross_width(walkable, route, index) for index in range(len(route))]
    narrow = [value <= 3 for value in samples]
    return {
        "samples": sample_summary(samples),
        "narrowAtMost3Fraction": rounded(sum(1 for value in narrow if value) / max(1, len(narrow)), 4),
        "longestNarrowAtMost3Run": longest_true_run(narrow),
    }


def cells_near_route(
    route: list[tuple[int, int]] | None,
    width: int,
    height: int,
    radius: int,
    skip_route: bool,
) -> set[tuple[int, int]]:
    if not route:
        return set()
    route_set = set(route)
    radius_sq = radius * radius
    out: set[tuple[int, int]] = set()
    for x, y in route:
        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                if dx * dx + dy * dy > radius_sq:
                    continue
                nx, ny = x + dx, y + dy
                if not (0 <= nx < width and 0 <= ny < height):
                    continue
                if skip_route and (nx, ny) in route_set:
                    continue
                out.add((nx, ny))
    return out


def coverage_for_cells(grid: list[list[str]], cells: set[tuple[int, int]]) -> dict:
    counts: Counter[str] = Counter()
    for x, y in cells:
        counts[grid[y][x]] += 1
    total = sum(counts.values())
    if total <= 0:
        return {"cells": 0}
    result = {"cells": total}
    for name in sorted(counts):
        result[name] = rounded(counts[name] / total, 4)
    return result


def connected_class_clusters(grid: list[list[str]], class_name: str) -> dict:
    height = len(grid)
    width = len(grid[0]) if height else 0
    seen = [[False] * width for _ in range(height)]
    sizes: list[int] = []

    for sy in range(height):
        for sx in range(width):
            if seen[sy][sx]:
                continue
            seen[sy][sx] = True
            if grid[sy][sx] != class_name:
                continue
            queue: deque[tuple[int, int]] = deque([(sx, sy)])
            size = 0
            while queue:
                x, y = queue.popleft()
                size += 1
                for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                    if not (0 <= nx < width and 0 <= ny < height):
                        continue
                    if seen[ny][nx] or grid[ny][nx] != class_name:
                        continue
                    seen[ny][nx] = True
                    queue.append((nx, ny))
            sizes.append(size)

    sizes.sort(reverse=True)
    return {
        "count": len(sizes),
        "topSizes": sizes[:12],
        "meanSize": rounded(statistics.fmean(sizes), 2) if sizes else 0,
        "medianSize": rounded(percentile(sizes, 0.50), 2) if sizes else 0,
        "smallAtMost8": sum(1 for size in sizes if size <= 8),
    }


def top_counter(counter: Counter, limit: int) -> list[dict]:
    rows = []
    for key, count in counter.most_common(limit):
        if isinstance(key, tuple):
            item = {f"k{index}": value for index, value in enumerate(key)}
        else:
            item = {"id": key}
        item["count"] = count
        rows.append(item)
    return rows


def tree_adjacency(world: dict, grid: list[list[str]], limit: int = 32) -> dict:
    width = world["width"]
    height = world["height"]
    tiles = world["tiles"]
    tree_tiles: Counter[int] = Counter()
    neighbour_classes: Counter[str] = Counter()
    neighbour_tiles: Counter[int] = Counter()
    tile_pairs: Counter[tuple[int, int]] = Counter()

    for y in range(height):
        for x in range(width):
            if grid[y][x] != TREE_CLASS:
                continue
            tree_id = tiles[y][x] & 0x1FF
            tree_tiles[tree_id] += 1
            for nx, ny in neighbours8((x, y), width, height):
                neighbour_id = tiles[ny][nx] & 0x1FF
                neighbour_classes[grid[ny][nx]] += 1
                neighbour_tiles[neighbour_id] += 1
                tile_pairs[(tree_id, neighbour_id)] += 1

    return {
        "treeTiles": top_counter(tree_tiles, limit),
        "neighbourClasses": top_counter(neighbour_classes, limit),
        "neighbourTiles": top_counter(neighbour_tiles, limit),
        "tilePairs": [
            {"tree": pair[0], "neighbour": pair[1], "count": count}
            for pair, count in tile_pairs.most_common(limit)
        ],
    }


def nearest_route_index(point: tuple[int, int], route: list[tuple[int, int]] | None) -> tuple[int | None, float | None]:
    if not route:
        return None, None
    best_index = None
    best_distance = None
    px, py = point
    for index, (x, y) in enumerate(route):
        dist = math.sqrt((px - x) * (px - x) + (py - y) * (py - y))
        if best_distance is None or dist < best_distance:
            best_distance = dist
            best_index = index
    return best_index, best_distance


def phase_for_index(index: int | None, route: list[tuple[int, int]] | None) -> int | None:
    if index is None or not route:
        return None
    return min(PHASE_COUNT - 1, int((index / max(1, len(route) - 1)) * PHASE_COUNT))


def structure_metrics(structures: list[dict], route: list[tuple[int, int]] | None) -> dict:
    points = [tuple(record["tile"]) for record in structures]
    pair_distances: list[float] = []
    for left_index in range(len(points)):
        best = None
        for right_index in range(len(points)):
            if left_index == right_index:
                continue
            lx, ly = points[left_index]
            rx, ry = points[right_index]
            dist = math.sqrt((lx - rx) * (lx - rx) + (ly - ry) * (ly - ry))
            best = dist if best is None else min(best, dist)
        if best is not None:
            pair_distances.append(best)

    route_distances: list[float] = []
    phases = [0] * PHASE_COUNT
    for point in points:
        index, dist = nearest_route_index(point, route)
        if dist is not None:
            route_distances.append(dist)
        phase = phase_for_index(index, route)
        if phase is not None:
            phases[phase] += 1

    return {
        "count": len(points),
        "points": [list(point) for point in points],
        "nearestStructureDistance": sample_summary(pair_distances),
        "distanceToRoute": sample_summary(route_distances),
        "phaseCounts": phases,
    }


def route_phase_metrics(
    grid: list[list[str]],
    walkable: list[list[bool]],
    route: list[tuple[int, int]] | None,
) -> list[dict]:
    if not route:
        return []

    width = len(grid[0]) if grid else 0
    height = len(grid)
    out = []
    for phase in range(PHASE_COUNT):
        start = int((len(route) * phase) / PHASE_COUNT)
        end = int((len(route) * (phase + 1)) / PHASE_COUNT)
        segment = route[start:max(start + 1, end)]
        widths = [cross_width(walkable, segment, index) for index in range(len(segment))]
        near = cells_near_route(segment, width, height, 3, True)
        out.append({
            "phase": phase,
            "routeCells": len(segment),
            "width": sample_summary(widths),
            "nearRouteRadius3": coverage_for_cells(grid, near),
        })
    return out


def classify_archetype(item: dict) -> str:
    coverage = item["terrainCoverage"]
    tactics = item["tactics"]
    width = item["routeWidth"]
    structures = item["structures"]
    tree_cover = coverage.get("tree", 0)
    route_length = tactics.get("routeLength", 0)
    chokepoints = tactics.get("hardChokepointCount", 0) + tactics.get("softChokepointCount", 0)
    narrow_fraction = width.get("narrowAtMost3Fraction", 0)

    if item["prefix"] == "ice" and item["spriteGroups"].get("vehicles", 0) > 0:
        return "vehicle_route"
    if narrow_fraction >= 0.18 and chokepoints >= 3:
        return "neck"
    if tree_cover >= 0.28 and route_length >= 125:
        return "maze"
    if structures.get("count", 0) >= 5:
        return "compound_route"
    return "outpost"


def audit_map(path: Path, campaign_index: dict[str, dict]) -> dict | None:
    world = load_map(path)
    if not world or world["prefix"] not in BIOME_SCOPE:
        return None

    sub_variant = world.get("sub_variant") or "sub0"
    classifier = build_classifier(world["prefix"], sub_variant)
    semantics = build_semantics(world["prefix"], sub_variant)
    navigator = SubtileNavigator.from_mode(world, semantics, "dry")
    walkable = navigator.tile_walkable_grid
    grid = class_grid(world, classifier)
    records = parse_spt(path.with_suffix(".spt"), world["width"], world["height"])
    groups, type_counts = classify_sprites(records)
    campaign = campaign_index.get(path.stem.lower(), {})

    player_points = [tuple(record["tile"]) for record in groups["players"]]
    start = navigator.nearest_walkable(centroid(player_points))
    candidates = objective_candidates(groups, campaign)
    target, route, target_label = pick_route_target(walkable, start, candidates, pathfinder=navigator)
    hard = cut_clusters(walkable, start, target, route)
    hard_cells: set[tuple[int, int]] = set()
    for group in hard:
        min_x, min_y, max_x, max_y = group["bounds"]
        for y in range(min_y, max_y + 1):
            for x in range(min_x, max_x + 1):
                if route and (x, y) in route:
                    hard_cells.add((x, y))
    soft = soft_chokepoint_clusters(walkable, route, hard_cells)

    width = world["width"]
    height = world["height"]
    route_edge = cells_near_route(route, width, height, 3, True)
    item = {
        "map": path.name,
        "prefix": world["prefix"],
        "biome": world["biome"],
        "subVariant": sub_variant,
        "terrainVariant": f"{world['prefix']}_{sub_variant}",
        "width": width,
        "height": height,
        "terrainCoverage": terrain_coverage(grid),
        "spriteCounts": type_counts,
        "spriteGroups": {name: len(items) for name, items in groups.items()},
        "routeWidth": route_width_profile(walkable, route),
        "routeNearCoverRadius3": coverage_for_cells(grid, route_edge),
        "routePhases": route_phase_metrics(grid, walkable, route),
        "treeClusters": connected_class_clusters(grid, TREE_CLASS),
        "treeAdjacency": tree_adjacency(world, grid),
        "structures": structure_metrics(groups["structures"], route),
        "tactics": {
            "routeTargetKind": target_label,
            "routeLength": len(route) if route else 0,
            "hardChokepointCount": len(hard),
            "softChokepointCount": len(soft),
        },
        "keyPoints": {
            "start": list(start) if start else None,
            "routeTarget": list(target) if target else None,
            "objectives": [record["tile"] for record in candidates],
        },
    }
    item["archetypeGuess"] = classify_archetype(item)
    return item


def mean(items: list[float | int]) -> float | None:
    return rounded(statistics.fmean(items), 3) if items else None


def summarize(items: list[dict]) -> dict:
    out: dict[str, object] = {"count": len(items)}
    if not items:
        return out

    out["byBiome"] = {}
    for prefix in sorted({item["prefix"] for item in items}):
        subset = [item for item in items if item["prefix"] == prefix]
        out["byBiome"][prefix] = {
            "count": len(subset),
            "meanRouteLength": mean([item["tactics"]["routeLength"] for item in subset]),
            "meanTreeCoverage": mean([item["terrainCoverage"].get("tree", 0) for item in subset]),
            "meanNarrowAtMost3Fraction": mean([item["routeWidth"]["narrowAtMost3Fraction"] for item in subset]),
            "meanStructureCount": mean([item["structures"]["count"] for item in subset]),
        }

    out["byArchetype"] = {}
    for archetype in sorted({item["archetypeGuess"] for item in items}):
        subset = [item for item in items if item["archetypeGuess"] == archetype]
        out["byArchetype"][archetype] = {
            "count": len(subset),
            "maps": [item["map"] for item in subset],
            "meanRouteLength": mean([item["tactics"]["routeLength"] for item in subset]),
            "meanTreeCoverage": mean([item["terrainCoverage"].get("tree", 0) for item in subset]),
            "meanNarrowAtMost3Fraction": mean([item["routeWidth"]["narrowAtMost3Fraction"] for item in subset]),
            "meanSoftChokepoints": mean([item["tactics"]["softChokepointCount"] for item in subset]),
            "meanStructures": mean([item["structures"]["count"] for item in subset]),
        }
    return out


def build_corpus(data_dir: Path, include_maps: set[str] | None, limit: int | None) -> dict:
    root = repo_root()
    campaign_index = load_campaign_index(root / "Run" / "Data" / "campaign.json")
    maps = sorted(data_dir.glob("mapm*.map"), key=lambda p: p.stem.lower())
    if include_maps:
        maps = [path for path in maps if path.stem.lower() in include_maps or path.name.lower() in include_maps]
    if limit:
        maps = maps[:limit]

    items = []
    for path in maps:
        item = audit_map(path, campaign_index)
        if item:
            items.append(item)

    return {
        "schema": "route_archetype_corpus_v1",
        "source": str(data_dir),
        "maps": items,
        "summary": summarize(items),
    }


def markdown_table(rows: list[list[object]]) -> str:
    if not rows:
        return ""
    widths = [max(len(str(row[index])) for row in rows) for index in range(len(rows[0]))]
    lines = []
    for row_index, row in enumerate(rows):
        lines.append("| " + " | ".join(str(value).ljust(widths[index]) for index, value in enumerate(row)) + " |")
        if row_index == 0:
            lines.append("| " + " | ".join("-" * widths[index] for index in range(len(row))) + " |")
    return "\n".join(lines)


def render_markdown(corpus: dict) -> str:
    lines = [
        "# Route Archetype Corpus",
        "",
        "Original CF1 Amiga jungle/ice map metrics for procedural route archetype tuning.",
        "",
        "## Summary",
        "",
    ]
    rows = [["Group", "Count", "Route", "Tree", "Narrow<=3", "Structures"]]
    for prefix, info in corpus["summary"].get("byBiome", {}).items():
        rows.append([
            prefix,
            info["count"],
            info["meanRouteLength"],
            info["meanTreeCoverage"],
            info["meanNarrowAtMost3Fraction"],
            info["meanStructureCount"],
        ])
    lines.append(markdown_table(rows))

    lines += ["", "## Archetypes", ""]
    rows = [["Archetype", "Count", "Route", "Tree", "Narrow<=3", "Soft Chokes", "Maps"]]
    for archetype, info in corpus["summary"].get("byArchetype", {}).items():
        rows.append([
            archetype,
            info["count"],
            info["meanRouteLength"],
            info["meanTreeCoverage"],
            info["meanNarrowAtMost3Fraction"],
            info["meanSoftChokepoints"],
            ", ".join(info["maps"][:8]),
        ])
    lines.append(markdown_table(rows))

    lines += ["", "## Per Map", ""]
    rows = [["Map", "Biome", "Guess", "Route", "Tree", "Narrow<=3", "Soft", "Structures"]]
    for item in corpus["maps"]:
        rows.append([
            item["map"],
            item["prefix"],
            item["archetypeGuess"],
            item["tactics"]["routeLength"],
            item["terrainCoverage"].get("tree", 0),
            item["routeWidth"]["narrowAtMost3Fraction"],
            item["tactics"]["softChokepointCount"],
            item["structures"]["count"],
        ])
    lines.append(markdown_table(rows))
    lines.append("")
    return "\n".join(lines)


def write_outputs(corpus: dict, out_path: Path, markdown_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(corpus, indent=2), encoding="utf-8")
    markdown_path.write_text(render_markdown(corpus), encoding="utf-8")


def parse_args() -> argparse.Namespace:
    root = repo_root()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=root / "Run" / "Data" / "Amiga")
    parser.add_argument("--out", type=Path, default=root / "Documentation" / "RouteArchetypeCorpus.json")
    parser.add_argument("--markdown", type=Path, default=root / "Documentation" / "RouteArchetypeCorpus.md")
    parser.add_argument("--maps", default="", help="Comma-separated map stems or filenames to include.")
    parser.add_argument("--limit", type=int, default=0, help="Limit map count for quick smoke runs.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    include_maps = {item.strip().lower() for item in args.maps.split(",") if item.strip()} or None
    corpus = build_corpus(args.data_dir, include_maps, args.limit or None)
    write_outputs(corpus, args.out, args.markdown)
    print(f"Wrote {len(corpus['maps'])} map metrics to {args.out}")
    print(f"Wrote markdown summary to {args.markdown}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
