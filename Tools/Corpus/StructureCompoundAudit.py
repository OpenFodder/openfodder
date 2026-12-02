"""Mine original-map structure compounds and reusable placement templates.

This is measurement-only. It builds on StructureSourceAudit's source stamps,
deduplicates overlapping structure matches, clusters authored occurrences into
compounds, and records nearby tactical sprite/terrain context for a future
grammar generator.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import statistics
import sys
from collections import Counter, defaultdict, deque
from pathlib import Path
from typing import Any, Iterable

# Make Tools/Lib and sibling corpus modules importable regardless of CWD.
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "Lib"))
sys.path.insert(0, str(HERE))

from cf1_loader import load_map, repo_root  # noqa: E402
from tile_semantics import build_semantics  # noqa: E402

import StructureSourceAudit as source_audit  # noqa: E402
import TacticsAudit as tactics  # noqa: E402


REPO = repo_root()
DEFAULT_VARIANTS = ("jun_sub0", "jun_sub1", "ice_sub0")
STRUCTURE_CLUSTER_DISTANCE_TILES = 18.0
COMPOUND_CONTEXT_RADIUS = 8
SPRITE_CONTEXT_RADIUS = 12.0

SOURCE_PRIORITY = {
    "js": 0,
    "tilegroups": 1,
    "cpp": 2,
}

ROLE_ORDER = (
    "objective_doors",
    "building_roofs",
    "civilian_doors",
    "mobile_enemies",
    "enemy_turrets",
    "enemy_vehicles",
    "enemy_helicopters",
    "human_vehicles",
    "human_helicopters",
    "pickups",
    "hazards",
    "hostages",
    "extraction",
    "civilians",
    "callpads",
    "decor",
    "helpers",
    "players",
)

VISUAL_CLASSES = ("land", "water", "tree", "cliff", "building", "decor", "other")


def rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPO).as_posix()
    except ValueError:
        return path.as_posix()


def r(value: float | int | None, digits: int = 3):
    if value is None:
        return None
    return round(float(value), digits)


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


def range_summary(values: Iterable[float | int | None], digits: int = 3) -> dict[str, Any]:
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


def markdown_table(rows: list[list[object]]) -> str:
    if not rows:
        return ""
    header = rows[0]
    widths = [len(str(cell)) for cell in header]
    for row in rows[1:]:
        for idx, cell in enumerate(row):
            widths[idx] = max(widths[idx], len(str(cell)))

    def fmt(row: list[object]) -> str:
        return "| " + " | ".join(str(cell).ljust(widths[idx]) for idx, cell in enumerate(row)) + " |"

    sep = "| " + " | ".join("---".ljust(width) for width in widths) + " |"
    return "\n".join([fmt(header), sep] + [fmt(row) for row in rows[1:]])


def terrain_variant(world: dict[str, Any]) -> str:
    return f"{world['prefix']}_{world.get('sub_variant') or 'sub0'}"


def tile_id_grid(world: dict[str, Any]) -> list[list[int]]:
    return [[tile & 0x1FF for tile in row] for row in world["tiles"]]


def build_visual_grid(tile_ids: list[list[int]], semantics) -> list[list[str]]:
    return [[semantics.visual_class(tile_id) for tile_id in row] for row in tile_ids]


def point_distance(left: tuple[float, float], right: tuple[float, float]) -> float:
    return math.sqrt(((left[0] - right[0]) ** 2) + ((left[1] - right[1]) ** 2))


def rect_distance(a: dict[str, int], b: dict[str, int]) -> float:
    dx = max(a["minX"] - b["maxX"], b["minX"] - a["maxX"], 0)
    dy = max(a["minY"] - b["maxY"], b["minY"] - a["maxY"], 0)
    return math.sqrt((dx * dx) + (dy * dy))


def template_cells(template: dict[str, Any], x: int, y: int) -> set[tuple[int, int]]:
    cells: set[tuple[int, int]] = set()
    for sy, row in enumerate(template.get("stamp", [])):
        for sx, tile_id in enumerate(row):
            if tile_id is not None:
                cells.add((x + sx, y + sy))
    return cells


def bbox_for_cells(cells: set[tuple[int, int]]) -> dict[str, int]:
    xs = [x for x, _ in cells]
    ys = [y for _, y in cells]
    return {
        "minX": min(xs),
        "minY": min(ys),
        "maxX": max(xs),
        "maxY": max(ys),
        "width": (max(xs) - min(xs)) + 1,
        "height": (max(ys) - min(ys)) + 1,
    }


def occurrence_sort_key(candidate: dict[str, Any]) -> tuple[int, int, int, int, str]:
    template = candidate["template"]
    canonical_rank = 0 if template.get("canonicalForGenerator") else 1
    source_rank = SOURCE_PRIORITY.get(str(template.get("source")), 9)
    non_null = int(template.get("stampStats", {}).get("nonNullCells", 0))
    area = int(template.get("stampStats", {}).get("area", 0))
    return (canonical_rank, -non_null, -area, source_rank, str(template.get("id")))


def compact_template(template: dict[str, Any]) -> dict[str, Any]:
    keys = (
        "id",
        "source",
        "variant",
        "biome",
        "name",
        "stampIndex",
        "stampRole",
        "stampDestroyed",
        "stampStats",
        "spriteSlots",
        "canonicalForGenerator",
        "canonicalReason",
    )
    return {key: template[key] for key in keys if key in template}


def scan_structure_occurrences(
    world: dict[str, Any],
    templates: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    variant = terrain_variant(world)
    grid = tile_id_grid(world)
    candidates: list[dict[str, Any]] = []
    raw_match_count = 0
    for template in templates:
        if template.get("variant") != variant or not template.get("scanEligible"):
            continue
        stats = template.get("stampStats", {})
        height = int(stats.get("height", 0))
        width = int(stats.get("width", 0))
        if height <= 0 or width <= 0:
            continue
        for y in range(0, world["height"] - height + 1):
            for x in range(0, world["width"] - width + 1):
                if not source_audit.stamp_matches(grid, x, y, template["stamp"]):
                    continue
                raw_match_count += 1
                cells = template_cells(template, x, y)
                if not cells:
                    continue
                bbox = bbox_for_cells(cells)
                center = [
                    r((bbox["minX"] + bbox["maxX"]) / 2.0, 3),
                    r((bbox["minY"] + bbox["maxY"]) / 2.0, 3),
                ]
                candidates.append({
                    "template": template,
                    "topLeft": [x, y],
                    "cells": cells,
                    "bbox": bbox,
                    "center": center,
                })

    selected: list[dict[str, Any]] = []
    used_cells: set[tuple[int, int]] = set()
    duplicate_count = 0
    for candidate in sorted(candidates, key=occurrence_sort_key):
        overlap = candidate["cells"] & used_cells
        if overlap:
            duplicate_count += 1
            continue
        used_cells.update(candidate["cells"])
        template = candidate["template"]
        selected.append({
            "occurrenceId": f"{template['id']}@{candidate['topLeft'][0]},{candidate['topLeft'][1]}",
            "template": compact_template(template),
            "templateId": template["id"],
            "source": template["source"],
            "name": template["name"],
            "variant": template["variant"],
            "topLeft": candidate["topLeft"],
            "bbox": candidate["bbox"],
            "center": candidate["center"],
            "cellCount": len(candidate["cells"]),
            "_cells": candidate["cells"],
        })

    return selected, {
        "rawTemplateMatches": raw_match_count,
        "deduplicatedOccurrences": len(selected),
        "discardedOverlappingMatches": duplicate_count,
    }


def cluster_occurrences(occurrences: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    if not occurrences:
        return []
    remaining = set(range(len(occurrences)))
    clusters: list[list[dict[str, Any]]] = []
    while remaining:
        start = remaining.pop()
        queue = deque([start])
        indices = [start]
        while queue:
            current = queue.popleft()
            left = occurrences[current]
            linked = []
            for other in remaining:
                right = occurrences[other]
                center_distance = point_distance(tuple(left["center"]), tuple(right["center"]))
                box_distance = rect_distance(left["bbox"], right["bbox"])
                if center_distance <= STRUCTURE_CLUSTER_DISTANCE_TILES or box_distance <= 10:
                    linked.append(other)
            for other in linked:
                remaining.remove(other)
                queue.append(other)
                indices.append(other)
        clusters.append([occurrences[index] for index in indices])
    return clusters


def role_names_for_type(sprite_type: int) -> list[str]:
    roles = [
        role for role, types in tactics.SPRITE_ROLE_GROUPS.items()
        if int(sprite_type) in types
    ]
    return roles or ["unclassified"]


def compound_bbox(members: list[dict[str, Any]]) -> dict[str, int]:
    min_x = min(member["bbox"]["minX"] for member in members)
    min_y = min(member["bbox"]["minY"] for member in members)
    max_x = max(member["bbox"]["maxX"] for member in members)
    max_y = max(member["bbox"]["maxY"] for member in members)
    return {
        "minX": min_x,
        "minY": min_y,
        "maxX": max_x,
        "maxY": max_y,
        "width": (max_x - min_x) + 1,
        "height": (max_y - min_y) + 1,
    }


def context_cells(bbox: dict[str, int], width: int, height: int, radius: int) -> list[tuple[int, int]]:
    cells: list[tuple[int, int]] = []
    min_x = max(0, bbox["minX"] - radius)
    min_y = max(0, bbox["minY"] - radius)
    max_x = min(width - 1, bbox["maxX"] + radius)
    max_y = min(height - 1, bbox["maxY"] + radius)
    for y in range(min_y, max_y + 1):
        for x in range(min_x, max_x + 1):
            cells.append((x, y))
    return cells


def terrain_context(
    bbox: dict[str, int],
    visual: list[list[str]],
    tile_ids: list[list[int]],
    semantics,
) -> dict[str, Any]:
    height = len(visual)
    width = len(visual[0]) if height else 0
    cells = context_cells(bbox, width, height, COMPOUND_CONTEXT_RADIUS)
    counts: Counter[str] = Counter()
    dry_count = 0
    engine_count = 0
    nearest: dict[str, float | None] = {key: None for key in VISUAL_CLASSES}
    center = ((bbox["minX"] + bbox["maxX"]) / 2.0, (bbox["minY"] + bbox["maxY"]) / 2.0)
    for x, y in cells:
        cls = visual[y][x]
        counts[cls] += 1
        tile_id = tile_ids[y][x]
        if semantics.dry_passable(tile_id):
            dry_count += 1
        if semantics.engine_walkable(tile_id):
            engine_count += 1
        dist = point_distance(center, (x, y))
        current = nearest.get(cls)
        if current is None or dist < current:
            nearest[cls] = dist
    denom = len(cells) or 1
    return {
        "radius": COMPOUND_CONTEXT_RADIUS,
        "cellCount": len(cells),
        "visualCounts": {key: int(counts.get(key, 0)) for key in VISUAL_CLASSES if counts.get(key, 0)},
        "visualFractions": {key: r(counts.get(key, 0) / denom, 5) for key in VISUAL_CLASSES},
        "dryPassableFraction": r(dry_count / denom, 5),
        "engineWalkableFraction": r(engine_count / denom, 5),
        "nearestVisualDistance": {key: r(value, 2) for key, value in nearest.items() if value is not None},
    }


def sprite_context(
    bbox: dict[str, int],
    records: list[dict[str, Any]],
) -> dict[str, Any]:
    center = ((bbox["minX"] + bbox["maxX"]) / 2.0, (bbox["minY"] + bbox["maxY"]) / 2.0)
    anchor = (bbox["minX"], bbox["minY"])
    role_counts: Counter[str] = Counter()
    type_counts: Counter[str] = Counter()
    offsets: dict[str, list[dict[str, Any]]] = defaultdict(list)
    distances: dict[str, list[float]] = defaultdict(list)
    nearest: dict[str, tuple[float, dict[str, Any]]] = {}

    for record in records:
        tile = tuple(record["tile"])
        distance = point_distance(center, (tile[0], tile[1]))
        if distance > SPRITE_CONTEXT_RADIUS:
            continue
        sprite_type = int(record["type"])
        type_counts[f"{tactics.SPRITE_NAMES.get(sprite_type, f'type_{sprite_type}')}({sprite_type})"] += 1
        for role in role_names_for_type(sprite_type):
            role_counts[role] += 1
            distances[role].append(distance)
            offsets[role].append({
                "type": sprite_type,
                "name": tactics.SPRITE_NAMES.get(sprite_type, f"type_{sprite_type}"),
                "offset": [int(tile[0] - anchor[0]), int(tile[1] - anchor[1])],
                "tile": [int(tile[0]), int(tile[1])],
                "distanceTiles": r(distance, 2),
            })
            current = nearest.get(role)
            if current is None or distance < current[0]:
                nearest[role] = (distance, record)

    nearest_out = {}
    for role, (distance, record) in sorted(nearest.items()):
        tile = tuple(record["tile"])
        nearest_out[role] = {
            "distanceTiles": r(distance, 2),
            "type": int(record["type"]),
            "name": record["name"],
            "offset": [int(tile[0] - anchor[0]), int(tile[1] - anchor[1])],
            "tile": record["tile"],
        }

    return {
        "radius": SPRITE_CONTEXT_RADIUS,
        "roleCounts": {role: int(role_counts.get(role, 0)) for role in ROLE_ORDER if role_counts.get(role, 0)},
        "typeCounts": dict(type_counts.most_common(20)),
        "roleOffsets": {role: values[:32] for role, values in sorted(offsets.items())},
        "nearestRoles": nearest_out,
        "roleDistanceRanges": {role: range_summary(values, 2) for role, values in sorted(distances.items())},
    }


def primary_category(members: list[dict[str, Any]], terrain: dict[str, Any], variant: str) -> tuple[str, list[str]]:
    names = Counter(member["name"] for member in members)
    tags: list[str] = []
    if any(member["template"].get("stampDestroyed") for member in members):
        tags.append("destroyed_partial_state")
    if names.get("Bridge", 0):
        tags.append("bridge_side_fight")
    if terrain.get("nearestVisualDistance", {}).get("water", 999) <= 4 or terrain.get("visualFractions", {}).get("water", 0) >= 0.08:
        tags.append("water_side_structure")
    if terrain.get("nearestVisualDistance", {}).get("cliff", 999) <= 4 or terrain.get("visualFractions", {}).get("cliff", 0) >= 0.06:
        tags.append("cliff_side_structure")
    if variant.startswith("jun") and terrain.get("visualFractions", {}).get("land", 0) >= 0.55 and terrain.get("visualFractions", {}).get("tree", 0) <= 0.28:
        tags.append("jungle_clearing_structure")

    if names.get("Bridge", 0):
        primary = "bridge_side_fight"
    elif any(member["template"].get("stampDestroyed") for member in members):
        primary = "destroyed_partial_state"
    elif names.get("Barracks", 0):
        primary = "barracks_compound"
    elif names.get("Bunker", 0):
        primary = "bunker_arena"
    elif len(members) == 1 and names.get("Hut", 0):
        primary = "isolated_hut"
    elif len(members) == 2 and names.get("Hut", 0) == 2:
        primary = "paired_huts"
    elif tags:
        primary = tags[0]
    else:
        primary = "mixed_structure_compound"

    if primary not in tags:
        tags.insert(0, primary)
    return primary, sorted(set(tags), key=tags.index)


def layout_signature(variant: str, primary: str, bbox: dict[str, int], members: list[dict[str, Any]]) -> tuple[str, str]:
    layout = []
    for member in sorted(members, key=lambda item: (item["bbox"]["minY"], item["bbox"]["minX"], item["name"], item["templateId"])):
        layout.append({
            "name": member["name"],
            "templateId": member["templateId"],
            "source": member["source"],
            "offset": [member["bbox"]["minX"] - bbox["minX"], member["bbox"]["minY"] - bbox["minY"]],
            "size": [member["bbox"]["width"], member["bbox"]["height"]],
            "stampDestroyed": bool(member["template"].get("stampDestroyed")),
            "stampRole": member["template"].get("stampRole"),
        })
    raw = json.dumps([variant, primary, layout], sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:10]
    return raw, f"{variant}:{primary}:{digest}"


def build_compound(
    map_name: str,
    variant: str,
    members: list[dict[str, Any]],
    records: list[dict[str, Any]],
    visual: list[list[str]],
    tile_ids: list[list[int]],
    semantics,
) -> dict[str, Any]:
    bbox = compound_bbox(members)
    terrain = terrain_context(bbox, visual, tile_ids, semantics)
    sprites = sprite_context(bbox, records)
    primary, tags = primary_category(members, terrain, variant)
    _, signature_id = layout_signature(variant, primary, bbox, members)
    structures = []
    for member in sorted(members, key=lambda item: (item["bbox"]["minY"], item["bbox"]["minX"], item["name"])):
        structures.append({
            "name": member["name"],
            "templateId": member["templateId"],
            "source": member["source"],
            "topLeft": member["topLeft"],
            "offset": [member["bbox"]["minX"] - bbox["minX"], member["bbox"]["minY"] - bbox["minY"]],
            "bbox": member["bbox"],
            "stampDestroyed": member["template"].get("stampDestroyed"),
            "stampRole": member["template"].get("stampRole"),
        })
    return {
        "map": map_name,
        "terrainVariant": variant,
        "compoundId": f"{map_name}:{bbox['minX']},{bbox['minY']}:{signature_id.rsplit(':', 1)[-1]}",
        "layoutTemplateId": signature_id,
        "primaryCategory": primary,
        "categoryTags": tags,
        "bbox": bbox,
        "center": [r((bbox["minX"] + bbox["maxX"]) / 2.0, 3), r((bbox["minY"] + bbox["maxY"]) / 2.0, 3)],
        "structureCount": len(members),
        "structureNames": dict(Counter(member["name"] for member in members).most_common()),
        "structures": structures,
        "terrainContext": terrain,
        "spriteContext": sprites,
    }


def top_offset_summary(compounds: list[dict[str, Any]], role: str, limit: int = 10) -> list[dict[str, Any]]:
    offsets: Counter[tuple[int, int, int]] = Counter()
    names: dict[tuple[int, int, int], str] = {}
    for compound in compounds:
        for item in compound.get("spriteContext", {}).get("roleOffsets", {}).get(role, []):
            sprite_type = int(item["type"])
            offset = tuple(item["offset"])
            key = (sprite_type, int(offset[0]), int(offset[1]))
            offsets[key] += 1
            names[key] = item["name"]
    return [
        {
            "type": sprite_type,
            "name": names[(sprite_type, dx, dy)],
            "offset": [dx, dy],
            "count": count,
        }
        for (sprite_type, dx, dy), count in offsets.most_common(limit)
    ]


def merge_visual_fractions(compounds: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        cls: range_summary(
            [compound["terrainContext"]["visualFractions"].get(cls, 0) for compound in compounds],
            5,
        )
        for cls in VISUAL_CLASSES
    }


def role_target_summary(compounds: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for role in ROLE_ORDER:
        counts = [compound["spriteContext"]["roleCounts"].get(role, 0) for compound in compounds]
        distances = []
        for compound in compounds:
            nearest = compound["spriteContext"].get("nearestRoles", {}).get(role)
            if nearest:
                distances.append(nearest["distanceTiles"])
        if any(counts) or distances:
            out[role] = {
                "count": range_summary(counts, 2),
                "nearestDistanceTiles": range_summary(distances, 2),
                "topOffsets": top_offset_summary(compounds, role),
            }
    return out


def summarize_layout_templates(compounds: list[dict[str, Any]], limit_per_variant: int = 18) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    for compound in compounds:
        grouped[compound["terrainVariant"]][compound["layoutTemplateId"]].append(compound)

    out: dict[str, list[dict[str, Any]]] = {}
    for variant, by_layout in sorted(grouped.items()):
        rows = []
        for layout_id, members in by_layout.items():
            example = sorted(members, key=lambda item: item["map"])[0]
            rows.append({
                "layoutTemplateId": layout_id,
                "primaryCategory": example["primaryCategory"],
                "categoryTags": sorted({tag for compound in members for tag in compound["categoryTags"]}),
                "occurrenceCount": len(members),
                "mapCount": len({compound["map"] for compound in members}),
                "maps": dict(Counter(compound["map"] for compound in members).most_common()),
                "structureCount": range_summary([compound["structureCount"] for compound in members], 2),
                "width": range_summary([compound["bbox"]["width"] for compound in members], 2),
                "height": range_summary([compound["bbox"]["height"] for compound in members], 2),
                "structureLayout": [
                    {
                        "name": structure["name"],
                        "templateId": structure["templateId"],
                        "source": structure["source"],
                        "offset": structure["offset"],
                        "size": [structure["bbox"]["width"], structure["bbox"]["height"]],
                        "stampDestroyed": structure.get("stampDestroyed"),
                        "stampRole": structure.get("stampRole"),
                    }
                    for structure in example["structures"]
                ],
                "terrainContext": {
                    "visualFractions": merge_visual_fractions(members),
                    "nearestWater": range_summary([
                        compound["terrainContext"].get("nearestVisualDistance", {}).get("water")
                        for compound in members
                    ], 2),
                    "nearestCliff": range_summary([
                        compound["terrainContext"].get("nearestVisualDistance", {}).get("cliff")
                        for compound in members
                    ], 2),
                    "nearestTree": range_summary([
                        compound["terrainContext"].get("nearestVisualDistance", {}).get("tree")
                        for compound in members
                    ], 2),
                    "dryPassableFraction": range_summary([
                        compound["terrainContext"].get("dryPassableFraction")
                        for compound in members
                    ], 5),
                },
                "roleOffsetTargets": role_target_summary(members),
                "examples": [
                    {
                        "map": compound["map"],
                        "anchor": [compound["bbox"]["minX"], compound["bbox"]["minY"]],
                        "primaryCategory": compound["primaryCategory"],
                        "categoryTags": compound["categoryTags"],
                    }
                    for compound in members[:8]
                ],
            })
        rows.sort(key=lambda item: (-item["occurrenceCount"], item["primaryCategory"], item["layoutTemplateId"]))
        out[variant] = rows[:limit_per_variant]
    return out


def summarize_variant_compounds(compounds: list[dict[str, Any]]) -> dict[str, Any]:
    category_counts = Counter()
    tag_counts = Counter()
    name_counts = Counter()
    map_counts = Counter()
    for compound in compounds:
        category_counts[compound["primaryCategory"]] += 1
        for tag in compound["categoryTags"]:
            tag_counts[tag] += 1
        name_counts.update(compound["structureNames"])
        map_counts[compound["map"]] += 1

    return {
        "compoundCount": len(compounds),
        "mapCount": len(map_counts),
        "compoundsPerMap": range_summary(map_counts.values(), 2),
        "structureCountPerCompound": range_summary([compound["structureCount"] for compound in compounds], 2),
        "compoundWidth": range_summary([compound["bbox"]["width"] for compound in compounds], 2),
        "compoundHeight": range_summary([compound["bbox"]["height"] for compound in compounds], 2),
        "primaryCategoryCounts": dict(category_counts.most_common()),
        "categoryTagCounts": dict(tag_counts.most_common()),
        "structureNameCounts": dict(name_counts.most_common()),
        "terrainContext": {
            "visualFractions": merge_visual_fractions(compounds),
            "nearestWater": range_summary([
                compound["terrainContext"].get("nearestVisualDistance", {}).get("water")
                for compound in compounds
            ], 2),
            "nearestCliff": range_summary([
                compound["terrainContext"].get("nearestVisualDistance", {}).get("cliff")
                for compound in compounds
            ], 2),
            "nearestTree": range_summary([
                compound["terrainContext"].get("nearestVisualDistance", {}).get("tree")
                for compound in compounds
            ], 2),
        },
        "roleOffsetTargets": role_target_summary(compounds),
    }


def build_source_templates(variants: set[str]) -> list[dict[str, Any]]:
    js_sprite_types = source_audit.parse_js_sprite_types(REPO / "Run" / "Scripts" / "Common" / "Sprites.js")
    cpp_sprite_types = source_audit.parse_cpp_sprite_enum(REPO / "Source" / "Sprites.hpp")
    js_defs = source_audit.parse_js_structures(REPO / "Run" / "Scripts" / "Common" / "Structures", js_sprite_types)
    tilegroup_defs = source_audit.parse_tilegroups(REPO / "Run" / "Scripts" / "Tools" / "TileGroups.json", variants)
    cpp_defs = source_audit.parse_cpp_barracks(REPO / "Source" / "Structures" / "Barracks.cpp", cpp_sprite_types)
    return source_audit.make_templates(js_defs, tilegroup_defs, cpp_defs, variants)


def build_audit(args) -> dict[str, Any]:
    variants = set(args.variants)
    templates = build_source_templates(variants)
    scan_templates = [template for template in templates if template.get("scanEligible")]
    compounds: list[dict[str, Any]] = []
    maps: list[dict[str, Any]] = []
    dedupe_totals = Counter()

    for path in sorted(args.data_dir.glob("mapm*.map")):
        world = load_map(path)
        if not world:
            continue
        variant = terrain_variant(world)
        if variant not in variants:
            continue
        tile_ids = tile_id_grid(world)
        semantics = build_semantics(world["prefix"], world.get("sub_variant") or "sub0")
        visual = build_visual_grid(tile_ids, semantics)
        records = tactics.parse_spt(path.with_suffix(".spt"), world["width"], world["height"])
        occurrences, dedupe = scan_structure_occurrences(world, scan_templates)
        dedupe_totals.update(dedupe)
        map_compounds = [
            build_compound(path.stem, variant, cluster, records, visual, tile_ids, semantics)
            for cluster in cluster_occurrences(occurrences)
        ]
        compounds.extend(map_compounds)
        maps.append({
            "map": path.stem,
            "terrainVariant": variant,
            "dedupe": dedupe,
            "structureOccurrenceCount": len(occurrences),
            "compoundCount": len(map_compounds),
            "primaryCategoryCounts": dict(Counter(compound["primaryCategory"] for compound in map_compounds).most_common()),
            "categoryTagCounts": dict(Counter(tag for compound in map_compounds for tag in compound["categoryTags"]).most_common()),
            "compounds": map_compounds,
        })

    by_variant: dict[str, Any] = {}
    for variant in sorted(variants):
        variant_compounds = [compound for compound in compounds if compound["terrainVariant"] == variant]
        by_variant[variant] = summarize_variant_compounds(variant_compounds)

    by_category: dict[str, Any] = {}
    for category in sorted({compound["primaryCategory"] for compound in compounds}):
        category_compounds = [compound for compound in compounds if compound["primaryCategory"] == category]
        by_category[category] = {
            "compoundCount": len(category_compounds),
            "variants": dict(Counter(compound["terrainVariant"] for compound in category_compounds).most_common()),
            "structureCountPerCompound": range_summary([compound["structureCount"] for compound in category_compounds], 2),
            "roleOffsetTargets": role_target_summary(category_compounds),
        }

    return {
        "schema": 1,
        "scope": {
            "variants": sorted(variants),
            "maps": rel(args.data_dir),
            "sources": [
                "Documentation/StructureSourceAudit.json",
                "Run/Scripts/Common/Structures/*.js",
                "Documentation/TileGroups.json",
                "Run/Data/Amiga/mapm*.map",
                "Run/Data/Amiga/mapm*.spt",
                "Run/Data/Amiga/*.hit",
                "Run/Data/Amiga/*.bht",
            ],
            "notes": [
                "This report is read-only and does not tune the random generator.",
                "Structure matches are deduplicated by source priority and overlapping footprint cells.",
                f"Compounds join structures within {STRUCTURE_CLUSTER_DISTANCE_TILES:g} tiles by center or 10 tiles by bounding box gap.",
                f"Nearby sprite offsets use a {SPRITE_CONTEXT_RADIUS:g}-tile radius from the compound center.",
            ],
        },
        "summary": {
            "dedupe": {key: int(value) for key, value in dedupe_totals.items()},
            "structureCompoundTargets": {
                "rangeDefinition": "targetRange is p25-p75; wideRange is p10-p90. Layout templates are anchored at compound minX/minY.",
                "byTerrainVariant": by_variant,
                "byPrimaryCategory": by_category,
                "layoutTemplates": summarize_layout_templates(compounds),
            },
        },
        "maps": maps,
    }


def stat_range(stat: dict[str, Any] | None, digits: int = 0) -> str:
    if not stat or stat.get("n", 0) == 0:
        return "n/a"
    p25, p75 = stat.get("targetRange", [None, None])
    if p25 is None or p75 is None:
        return "n/a"
    if digits == 0:
        return f"{p25:.0f}-{p75:.0f}"
    return f"{p25:.{digits}f}-{p75:.{digits}f}"


def percent_range(stat: dict[str, Any] | None) -> str:
    if not stat or stat.get("n", 0) == 0:
        return "n/a"
    p25, p75 = stat.get("targetRange", [None, None])
    if p25 is None or p75 is None:
        return "n/a"
    return f"{p25 * 100:.1f}%-{p75 * 100:.1f}%"


def role_summary(roles: dict[str, Any], limit: int = 4) -> str:
    parts = []
    for role in ROLE_ORDER:
        info = roles.get(role)
        if not info:
            continue
        count = info.get("count", {})
        if count.get("n", 0) == 0 or not count.get("max"):
            continue
        parts.append(f"{role} {stat_range(count, 1)}")
        if len(parts) >= limit:
            break
    return ", ".join(parts) if parts else "none"


def render_markdown(report: dict[str, Any]) -> str:
    summary = report["summary"]["structureCompoundTargets"]
    lines = [
        "# Structure Compound Audit",
        "",
        "Read-only audit of original-map structure compounds, terrain context, and nearby tactical sprite offsets.",
        "",
        "## Dedupe",
        "",
    ]
    dedupe = report["summary"].get("dedupe", {})
    rows = [
        ["Metric", "Value"],
        ["Raw template matches", dedupe.get("rawTemplateMatches", 0)],
        ["Deduplicated occurrences", dedupe.get("deduplicatedOccurrences", 0)],
        ["Discarded overlapping matches", dedupe.get("discardedOverlappingMatches", 0)],
    ]
    lines.append(markdown_table(rows))
    lines.extend(["", "## Variant Targets", ""])
    rows = [["Variant", "Compounds", "Per Map", "Structures", "Categories", "Terrain", "Key Roles"]]
    for variant, info in summary["byTerrainVariant"].items():
        categories = ", ".join(f"{key}={value}" for key, value in list(info.get("primaryCategoryCounts", {}).items())[:5])
        terrain = info.get("terrainContext", {}).get("visualFractions", {})
        terrain_text = (
            f"land {percent_range(terrain.get('land'))}, "
            f"water {percent_range(terrain.get('water'))}, "
            f"tree {percent_range(terrain.get('tree'))}, "
            f"cliff {percent_range(terrain.get('cliff'))}"
        )
        rows.append([
            variant,
            info.get("compoundCount", 0),
            stat_range(info.get("compoundsPerMap"), 1),
            stat_range(info.get("structureCountPerCompound"), 1),
            categories or "none",
            terrain_text,
            role_summary(info.get("roleOffsetTargets", {})),
        ])
    lines.append(markdown_table(rows))

    lines.extend(["", "## Primary Categories", ""])
    rows = [["Category", "Compounds", "Variants", "Structures", "Key Roles"]]
    for category, info in sorted(summary.get("byPrimaryCategory", {}).items(), key=lambda item: (-item[1].get("compoundCount", 0), item[0])):
        rows.append([
            category,
            info.get("compoundCount", 0),
            ", ".join(f"{key}={value}" for key, value in info.get("variants", {}).items()),
            stat_range(info.get("structureCountPerCompound"), 1),
            role_summary(info.get("roleOffsetTargets", {})),
        ])
    lines.append(markdown_table(rows))

    lines.extend(["", "## Top Layout Templates", ""])
    for variant, templates in summary.get("layoutTemplates", {}).items():
        lines.extend([f"### {variant}", ""])
        rows = [["Template", "Category", "Count", "Maps", "Structures", "Tags", "Key Roles"]]
        for item in templates[:12]:
            layout = "; ".join(
                f"{structure['name']}@{structure['offset']}"
                for structure in item.get("structureLayout", [])[:4]
            )
            rows.append([
                item["layoutTemplateId"],
                item["primaryCategory"],
                item["occurrenceCount"],
                item["mapCount"],
                layout,
                ", ".join(item.get("categoryTags", [])[:4]),
                role_summary(item.get("roleOffsetTargets", {}), 3),
            ])
        lines.append(markdown_table(rows))
        lines.append("")

    lines.extend([
        "## Generator Implications",
        "",
        "- Structure placement can now choose reusable layout templates anchored at compound minX/minY instead of placing isolated stamps blindly.",
        "- Door, roof, enemy, pickup, vehicle, civilian, hostage, callpad, and decor offsets are recorded per layout/category for object-first generation.",
        "- Terrain context is attached to each compound, so structure arenas can request water-side, cliff-side, jungle-clearing, bridge, or destroyed/partial surroundings before bulk terrain fill.",
        "- Source-priority dedupe keeps JS structures as canonical when they provide sprite slots, while TileGroups stays canonical for bridge and partial/destroyed stamps.",
    ])
    return "\n".join(lines).rstrip() + "\n"


def write_outputs(report: dict[str, Any], out_path: Path, markdown_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    markdown_path.write_text(render_markdown(report), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=REPO / "Run" / "Data" / "Amiga")
    parser.add_argument("--variants", nargs="+", default=list(DEFAULT_VARIANTS))
    parser.add_argument("--out", type=Path, default=REPO / "Documentation" / "StructureCompoundAudit.json")
    parser.add_argument("--markdown", type=Path, default=REPO / "Documentation" / "StructureCompoundAudit.md")
    args = parser.parse_args()

    report = build_audit(args)
    write_outputs(report, args.out, args.markdown)
    dedupe = report["summary"]["dedupe"]
    print(
        "Structure compound audit: "
        f"raw={dedupe.get('rawTemplateMatches', 0)} "
        f"deduped={dedupe.get('deduplicatedOccurrences', 0)} "
        f"discarded={dedupe.get('discardedOverlappingMatches', 0)} "
        f"compounds={sum(info.get('compoundCount', 0) for info in report['summary']['structureCompoundTargets']['byTerrainVariant'].values())}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
