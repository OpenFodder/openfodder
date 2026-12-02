"""Mine screen-scale composition and pacing from original CF1 maps.

Whole-map averages can hide boring generated screens. This audit samples
viewport-sized windows from original maps, classifies the screen type, and emits
generator-facing targets for terrain/object balance per visible play area.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable

# Make Tools/Lib and sibling corpus modules importable regardless of CWD.
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "Lib"))
sys.path.insert(0, str(HERE))

from cf1_loader import load_map, repo_root  # noqa: E402
from tile_semantics import build_semantics  # noqa: E402

import ExactTileGrammarAudit as exact_audit  # noqa: E402
import OriginalMapStyleAudit as style_audit  # noqa: E402
import TacticsAudit as tactics  # noqa: E402


REPO = repo_root()
DEFAULT_VARIANTS = ("jun_sub0", "jun_sub1", "ice_sub0")
VIEWPORT_WIDTH_TILES = 17
VIEWPORT_HEIGHT_TILES = 13
GRID_STRIDE_X = 8
GRID_STRIDE_Y = 6
ROUTE_SAMPLE_STEP = 6
VISUAL_CLASSES = ("land", "water", "tree", "decor", "building", "cliff", "other")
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
    "callpads",
)
ROLE_GROUPS = (
    "players",
    "mobile_enemies",
    "enemy_turrets",
    "enemy_vehicles",
    "enemy_helicopters",
    "human_vehicles",
    "human_helicopters",
    "objective_doors",
    "building_roofs",
    "civilian_doors",
    "hostages",
    "extraction",
    "civilians",
    "pickups",
    "hazards",
    "callpads",
    "decor",
)
SCREEN_TYPES = (
    "start_screen",
    "extraction_screen",
    "objective_combat_screen",
    "objective_arena",
    "combat_screen",
    "light_contact_screen",
    "support_screen",
    "route_transition",
    "quiet_screen",
    "quiet_context_screen",
    "empty_failure_candidate",
)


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
    out = ["| " + " | ".join(str(item) for item in rows[0]) + " |"]
    out.append("| " + " | ".join("---" for _ in rows[0]) + " |")
    for row in rows[1:]:
        out.append("| " + " | ".join(str(item) for item in row) + " |")
    return "\n".join(out)


def terrain_variant(world: dict[str, Any]) -> str:
    return f"{world['prefix']}_{world.get('sub_variant') or 'sub0'}"


def tile_id_grid(world: dict[str, Any]) -> list[list[int]]:
    return [[tile & 0x1FF for tile in row] for row in world["tiles"]]


def visual_grid(tile_ids: list[list[int]], semantics) -> list[list[str]]:
    return [[semantics.visual_class(tile_id) for tile_id in row] for row in tile_ids]


def passability_grid(tile_ids: list[list[int]], semantics) -> list[list[str]]:
    return [[semantics.passability_class(tile_id) for tile_id in row] for row in tile_ids]


def in_rect(point: tuple[int, int], top_left: tuple[int, int], width: int, height: int) -> bool:
    x, y = point
    sx, sy = top_left
    return sx <= x < sx + width and sy <= y < sy + height


def rect_intersects(a: dict[str, int], top_left: tuple[int, int], width: int, height: int) -> bool:
    sx, sy = top_left
    return not (
        a["maxX"] < sx
        or a["minX"] >= sx + width
        or a["maxY"] < sy
        or a["minY"] >= sy + height
    )


def clamp_top_left(world: dict[str, Any], center: tuple[int, int] | list[int] | None) -> tuple[int, int]:
    if not center:
        center = (0, 0)
    cx, cy = int(center[0]), int(center[1])
    visible_min_x = 1 if world["prefix"] in {"jun", "ice"} else 0
    visible_min_y = 0
    visible_width = max(1, int(world["width"]) - (2 if visible_min_x else 0))
    visible_height = max(1, int(world["height"]))
    max_x = max(visible_min_x, visible_min_x + visible_width - VIEWPORT_WIDTH_TILES)
    max_y = max(visible_min_y, visible_min_y + visible_height - VIEWPORT_HEIGHT_TILES)
    x = max(visible_min_x, min(max_x, int(round(cx - (VIEWPORT_WIDTH_TILES / 2)))))
    y = max(visible_min_y, min(max_y, int(round(cy - (VIEWPORT_HEIGHT_TILES / 2)))))
    return x, y


def visible_grid_positions(world: dict[str, Any]) -> list[tuple[int, int]]:
    visible_min_x = 1 if world["prefix"] in {"jun", "ice"} else 0
    visible_min_y = 0
    visible_width = max(1, int(world["width"]) - (2 if visible_min_x else 0))
    visible_height = max(1, int(world["height"]))
    max_x = max(visible_min_x, visible_min_x + visible_width - VIEWPORT_WIDTH_TILES)
    max_y = max(visible_min_y, visible_min_y + visible_height - VIEWPORT_HEIGHT_TILES)
    xs = list(range(visible_min_x, max_x + 1, GRID_STRIDE_X))
    ys = list(range(visible_min_y, max_y + 1, GRID_STRIDE_Y))
    if not xs or xs[-1] != max_x:
        xs.append(max_x)
    if not ys or ys[-1] != max_y:
        ys.append(max_y)
    return [(x, y) for y in ys for x in xs]


def add_sample(samples: dict[tuple[int, int], dict[str, Any]], top_left: tuple[int, int], source: str, tag: str | None = None) -> None:
    entry = samples.setdefault(top_left, {"topLeft": [top_left[0], top_left[1]], "sampleSources": Counter(), "anchorTags": Counter()})
    entry["sampleSources"][source] += 1
    if tag:
        entry["anchorTags"][tag] += 1


def route_phase_cells(route: list[tuple[int, int]] | None, groups: dict[str, list[dict[str, Any]]], objective_points: list[tuple[int, int]]) -> dict[str, set[tuple[int, int]]]:
    return {
        phase: set(cells)
        for phase, cells in exact_audit.route_phase_cells(route, groups, objective_points).items()
    }


def load_style_metadata(path: Path) -> dict[str, dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {"maps": []}
    return {item["map"].replace(".map", ""): item for item in data.get("maps", [])}


def load_compound_maps(path: Path) -> dict[str, list[dict[str, Any]]]:
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    out: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in data.get("maps", []):
        out[item["map"]].extend(item.get("compounds", []))
    return out


def role_names_for_type(sprite_type: int) -> list[str]:
    return [
        role for role, types in tactics.SPRITE_ROLE_GROUPS.items()
        if int(sprite_type) in types
    ] or ["unclassified"]


def collect_screen_samples(
    world: dict[str, Any],
    route: list[tuple[int, int]] | None,
    groups: dict[str, list[dict[str, Any]]],
    objective_points: list[tuple[int, int]],
    compounds: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    samples: dict[tuple[int, int], dict[str, Any]] = {}
    for pos in visible_grid_positions(world):
        add_sample(samples, pos, "grid")

    if route:
        for index in range(0, len(route), ROUTE_SAMPLE_STEP):
            add_sample(samples, clamp_top_left(world, route[index]), "route", "route")
        if route[-1] != route[0]:
            add_sample(samples, clamp_top_left(world, route[-1]), "route", "route_end")

    for role, records in groups.items():
        if role not in OBJECT_GROUPS:
            continue
        for record in records:
            add_sample(samples, clamp_top_left(world, record["tile"]), "sprite", role)

    for point in objective_points:
        add_sample(samples, clamp_top_left(world, point), "objective", "objective")

    for compound in compounds:
        bbox = compound.get("bbox")
        if not bbox:
            continue
        center = ((int(bbox["minX"]) + int(bbox["maxX"])) // 2, (int(bbox["minY"]) + int(bbox["maxY"])) // 2)
        add_sample(samples, clamp_top_left(world, center), "compound", compound.get("primaryCategory", "compound"))

    out = []
    for entry in samples.values():
        entry["sampleSources"] = dict(entry["sampleSources"].most_common())
        entry["anchorTags"] = dict(entry["anchorTags"].most_common())
        out.append(entry)
    out.sort(key=lambda item: (item["topLeft"][1], item["topLeft"][0]))
    return out


def screen_cells(top_left: tuple[int, int], width: int, height: int, map_width: int, map_height: int):
    sx, sy = top_left
    for y in range(sy, min(map_height, sy + height)):
        for x in range(sx, min(map_width, sx + width)):
            yield x, y


def classify_screen(metrics: dict[str, Any]) -> tuple[str, list[str]]:
    object_counts = metrics["objectCounts"]
    role_counts = metrics["roleCounts"]
    visual = metrics["visualFractions"]
    enemy_pressure = metrics["enemyPressure"]
    support_count = metrics["supportCount"]
    objective_points = metrics["objectivePointCount"]
    route_cells = metrics["routeCellCount"]
    tactical_objects = metrics["tacticalObjectCount"]
    dominant_visual = max(visual.values()) if visual else 0
    cover = metrics["coverFraction"]
    tags = []
    if route_cells:
        tags.append("route_visible")
    if enemy_pressure:
        tags.append("combat_pressure")
    if objective_points or role_counts.get("objective_doors", 0) or role_counts.get("hostages", 0):
        tags.append("objective_visible")
    if support_count:
        tags.append("support_visible")
    if object_counts.get("structures", 0):
        tags.append("structure_visible")
    if visual.get("water", 0) >= 0.25:
        tags.append("water_heavy")
    if visual.get("tree", 0) >= 0.30:
        tags.append("tree_heavy")
    if visual.get("cliff", 0) >= 0.15:
        tags.append("cliff_heavy")
    if visual.get("building", 0) >= 0.08:
        tags.append("building_heavy")
    if cover <= 0.10 and visual.get("land", 0) >= 0.70:
        tags.append("open_plain")
    if dominant_visual >= 0.86:
        tags.append("uniform_terrain")

    if object_counts.get("players", 0):
        primary = "start_screen"
    elif object_counts.get("extraction", 0):
        primary = "extraction_screen"
    elif objective_points and enemy_pressure >= 2:
        primary = "objective_combat_screen"
    elif objective_points or role_counts.get("objective_doors", 0) or role_counts.get("hostages", 0) or role_counts.get("civilians", 0):
        primary = "objective_arena"
    elif enemy_pressure >= 2:
        primary = "combat_screen"
    elif enemy_pressure == 1:
        primary = "light_contact_screen"
    elif support_count:
        primary = "support_screen"
    elif route_cells:
        primary = "route_transition"
    elif tactical_objects == 0 and route_cells == 0 and dominant_visual >= 0.86:
        primary = "empty_failure_candidate"
    elif tactical_objects == 0:
        primary = "quiet_screen"
    else:
        primary = "quiet_context_screen"

    if primary not in tags:
        tags.insert(0, primary)
    return primary, tags


def screen_metrics(
    sample: dict[str, Any],
    world: dict[str, Any],
    tile_ids: list[list[int]],
    visual: list[list[str]],
    passability: list[list[str]],
    semantics,
    records: list[dict[str, Any]],
    groups: dict[str, list[dict[str, Any]]],
    route: list[tuple[int, int]] | None,
    phase_cells: dict[str, set[tuple[int, int]]],
    objective_points: list[tuple[int, int]],
    compounds: list[dict[str, Any]],
) -> dict[str, Any]:
    top_left = tuple(sample["topLeft"])
    cells = list(screen_cells(top_left, VIEWPORT_WIDTH_TILES, VIEWPORT_HEIGHT_TILES, world["width"], world["height"]))
    denom = len(cells) or 1
    visual_counts: Counter[str] = Counter()
    pass_counts: Counter[str] = Counter()
    dry_count = 0
    engine_count = 0
    for x, y in cells:
        visual_counts[visual[y][x]] += 1
        pass_counts[passability[y][x]] += 1
        if semantics.dry_passable(tile_ids[y][x]):
            dry_count += 1
        if semantics.engine_walkable(tile_ids[y][x]):
            engine_count += 1

    object_counts = {
        group: sum(1 for record in groups.get(group, []) if in_rect(tuple(record["tile"]), top_left, VIEWPORT_WIDTH_TILES, VIEWPORT_HEIGHT_TILES))
        for group in OBJECT_GROUPS
    }
    role_counts: Counter[str] = Counter()
    type_counts: Counter[str] = Counter()
    for record in records:
        if not in_rect(tuple(record["tile"]), top_left, VIEWPORT_WIDTH_TILES, VIEWPORT_HEIGHT_TILES):
            continue
        sprite_type = int(record["type"])
        type_counts[f"{tactics.SPRITE_NAMES.get(sprite_type, f'type_{sprite_type}')}({sprite_type})"] += 1
        for role in role_names_for_type(sprite_type):
            role_counts[role] += 1

    route_set = set(route or [])
    screen_set = set(cells)
    route_cell_count = len(route_set & screen_set)
    phase_counts = {
        phase: len(points & screen_set)
        for phase, points in phase_cells.items()
        if points & screen_set
    }
    objective_count = sum(1 for point in objective_points if in_rect(point, top_left, VIEWPORT_WIDTH_TILES, VIEWPORT_HEIGHT_TILES))
    compound_hits = [
        {
            "compoundId": compound.get("compoundId"),
            "primaryCategory": compound.get("primaryCategory"),
        }
        for compound in compounds
        if compound.get("bbox") and rect_intersects(compound["bbox"], top_left, VIEWPORT_WIDTH_TILES, VIEWPORT_HEIGHT_TILES)
    ]

    visual_fractions = {cls: r(visual_counts.get(cls, 0) / denom, 5) for cls in VISUAL_CLASSES}
    cover_fraction = r(
        visual_fractions.get("tree", 0)
        + visual_fractions.get("cliff", 0)
        + visual_fractions.get("building", 0)
        + visual_fractions.get("decor", 0),
        5,
    )
    enemy_pressure = (
        role_counts.get("mobile_enemies", 0)
        + role_counts.get("enemy_turrets", 0)
        + role_counts.get("enemy_vehicles", 0)
        + role_counts.get("enemy_helicopters", 0)
        + role_counts.get("hazards", 0)
    )
    support_count = (
        role_counts.get("pickups", 0)
        + role_counts.get("human_vehicles", 0)
        + role_counts.get("human_helicopters", 0)
        + role_counts.get("callpads", 0)
    )
    tactical_object_count = sum(object_counts.values()) - object_counts.get("players", 0)

    metrics = {
        "topLeft": sample["topLeft"],
        "size": [VIEWPORT_WIDTH_TILES, VIEWPORT_HEIGHT_TILES],
        "sampleSources": sample.get("sampleSources", {}),
        "anchorTags": sample.get("anchorTags", {}),
        "cellCount": denom,
        "visualCounts": {cls: int(visual_counts.get(cls, 0)) for cls in VISUAL_CLASSES if visual_counts.get(cls, 0)},
        "visualFractions": visual_fractions,
        "passabilityFractions": {key: r(value / denom, 5) for key, value in sorted(pass_counts.items())},
        "dryPassableFraction": r(dry_count / denom, 5),
        "engineWalkableFraction": r(engine_count / denom, 5),
        "coverFraction": cover_fraction,
        "objectCounts": {key: int(value) for key, value in object_counts.items() if value},
        "roleCounts": {key: int(role_counts.get(key, 0)) for key in ROLE_GROUPS if role_counts.get(key, 0)},
        "spriteTypeCounts": dict(type_counts.most_common(12)),
        "routeCellCount": route_cell_count,
        "routeCoverageFraction": r(route_cell_count / denom, 5),
        "routePhaseCounts": phase_counts,
        "objectivePointCount": objective_count,
        "compoundCount": len(compound_hits),
        "compoundHits": compound_hits[:8],
        "enemyPressure": int(enemy_pressure),
        "supportCount": int(support_count),
        "tacticalObjectCount": int(tactical_object_count),
    }
    primary, tags = classify_screen(metrics)
    metrics["screenType"] = primary
    metrics["screenTags"] = tags
    return metrics


def route_screen_sequence(route: list[tuple[int, int]] | None, screen_lookup: dict[tuple[int, int], dict[str, Any]], world: dict[str, Any]) -> list[dict[str, Any]]:
    if not route:
        return []
    sequence = []
    previous = None
    for index in range(0, len(route), ROUTE_SAMPLE_STEP):
        top_left = clamp_top_left(world, route[index])
        screen = screen_lookup.get(top_left)
        if not screen:
            continue
        key = (tuple(screen["topLeft"]), screen["screenType"])
        if key == previous:
            continue
        previous = key
        sequence.append({
            "routeIndex": index,
            "routeFraction": r(index / max(1, len(route) - 1), 3),
            "topLeft": screen["topLeft"],
            "screenType": screen["screenType"],
            "screenTags": screen["screenTags"],
            "enemyPressure": screen["enemyPressure"],
            "tacticalObjectCount": screen["tacticalObjectCount"],
            "coverFraction": screen["coverFraction"],
            "visualFractions": {
                key: screen["visualFractions"].get(key, 0)
                for key in ("land", "water", "tree", "cliff", "building")
            },
        })
    return sequence


def count_fractions(counter: Counter[str]) -> dict[str, float]:
    total = sum(counter.values()) or 1
    return {key: r(counter.get(key, 0) / total, 5) for key in SCREEN_TYPES if counter.get(key, 0)}


def screen_type_metrics(screens: list[dict[str, Any]]) -> dict[str, Any]:
    out = {}
    for screen_type in SCREEN_TYPES:
        members = [screen for screen in screens if screen["screenType"] == screen_type]
        if not members:
            continue
        visual = {
            cls: range_summary([screen["visualFractions"].get(cls, 0) for screen in members], 5)
            for cls in VISUAL_CLASSES
        }
        object_counts = {
            group: range_summary([screen["objectCounts"].get(group, 0) for screen in members], 2)
            for group in OBJECT_GROUPS
            if any(screen["objectCounts"].get(group, 0) for screen in members)
        }
        role_counts = {
            role: range_summary([screen["roleCounts"].get(role, 0) for screen in members], 2)
            for role in ROLE_GROUPS
            if any(screen["roleCounts"].get(role, 0) for screen in members)
        }
        out[screen_type] = {
            "screenCount": len(members),
            "visualFractions": visual,
            "coverFraction": range_summary([screen["coverFraction"] for screen in members], 5),
            "dryPassableFraction": range_summary([screen["dryPassableFraction"] for screen in members], 5),
            "routeCellCount": range_summary([screen["routeCellCount"] for screen in members], 2),
            "routeCoverageFraction": range_summary([screen["routeCoverageFraction"] for screen in members], 5),
            "enemyPressure": range_summary([screen["enemyPressure"] for screen in members], 2),
            "supportCount": range_summary([screen["supportCount"] for screen in members], 2),
            "tacticalObjectCount": range_summary([screen["tacticalObjectCount"] for screen in members], 2),
            "objectivePointCount": range_summary([screen["objectivePointCount"] for screen in members], 2),
            "objectCounts": object_counts,
            "roleCounts": role_counts,
        }
    return out


def summarize_screen_set(maps: list[dict[str, Any]]) -> dict[str, Any]:
    screens = [screen for item in maps for screen in item["viewportPacing"]["screens"]]
    type_counter = Counter(screen["screenType"] for screen in screens)
    per_map_type_fractions: dict[str, list[float]] = defaultdict(list)
    per_map_counts = []
    quiet_to_combat = []
    empty_fractions = []
    for item in maps:
        item_screens = item["viewportPacing"]["screens"]
        per_map_counts.append(len(item_screens))
        counts = Counter(screen["screenType"] for screen in item_screens)
        denom = len(item_screens) or 1
        for screen_type in SCREEN_TYPES:
            per_map_type_fractions[screen_type].append(counts.get(screen_type, 0) / denom)
        combat = counts.get("combat_screen", 0) + counts.get("objective_combat_screen", 0) + counts.get("light_contact_screen", 0)
        quiet = counts.get("quiet_screen", 0) + counts.get("quiet_context_screen", 0) + counts.get("route_transition", 0)
        quiet_to_combat.append(quiet / max(1, combat))
        empty_fractions.append(counts.get("empty_failure_candidate", 0) / denom)

    route_sequences = [item["viewportPacing"]["routeScreenSequence"] for item in maps if item["viewportPacing"].get("routeScreenSequence")]
    route_screen_types = Counter(
        step["screenType"]
        for sequence in route_sequences
        for step in sequence
    )

    return {
        "mapCount": len(maps),
        "screenCount": len(screens),
        "screensPerMap": range_summary(per_map_counts, 2),
        "screenTypeCounts": {key: int(type_counter.get(key, 0)) for key in SCREEN_TYPES if type_counter.get(key, 0)},
        "screenTypeFractions": count_fractions(type_counter),
        "screenTypeFractionPerMap": {
            screen_type: range_summary(values, 5)
            for screen_type, values in per_map_type_fractions.items()
            if any(values)
        },
        "quietToCombatRatio": range_summary(quiet_to_combat, 3),
        "emptyFailureCandidateFraction": range_summary(empty_fractions, 5),
        "routeScreenTypeCounts": dict(route_screen_types.most_common()),
        "screenTypeTargets": screen_type_metrics(screens),
        "overallScreenTargets": {
            "coverFraction": range_summary([screen["coverFraction"] for screen in screens], 5),
            "enemyPressure": range_summary([screen["enemyPressure"] for screen in screens], 2),
            "supportCount": range_summary([screen["supportCount"] for screen in screens], 2),
            "tacticalObjectCount": range_summary([screen["tacticalObjectCount"] for screen in screens], 2),
            "routeCoverageFraction": range_summary([screen["routeCoverageFraction"] for screen in screens], 5),
            "dryPassableFraction": range_summary([screen["dryPassableFraction"] for screen in screens], 5),
            "visualFractions": {
                cls: range_summary([screen["visualFractions"].get(cls, 0) for screen in screens], 5)
                for cls in VISUAL_CLASSES
            },
        },
    }


def representative_screens(screens: list[dict[str, Any]], limit: int = 24) -> list[dict[str, Any]]:
    picked = []
    seen_types = set()
    for screen in sorted(screens, key=lambda item: (item["screenType"], -item["tacticalObjectCount"], -item["routeCellCount"])):
        if screen["screenType"] in seen_types:
            continue
        seen_types.add(screen["screenType"])
        picked.append(screen_summary(screen))
        if len(picked) >= limit:
            return picked
    for screen in sorted(screens, key=lambda item: (-item["tacticalObjectCount"], -item["routeCellCount"])):
        key = tuple(screen["topLeft"])
        if any(tuple(existing["topLeft"]) == key for existing in picked):
            continue
        picked.append(screen_summary(screen))
        if len(picked) >= limit:
            break
    return picked


def screen_summary(screen: dict[str, Any]) -> dict[str, Any]:
    return {
        "topLeft": screen["topLeft"],
        "screenType": screen["screenType"],
        "screenTags": screen["screenTags"],
        "sampleSources": screen.get("sampleSources", {}),
        "visualFractions": {
            key: screen["visualFractions"].get(key, 0)
            for key in ("land", "water", "tree", "cliff", "building")
        },
        "objectCounts": screen.get("objectCounts", {}),
        "roleCounts": screen.get("roleCounts", {}),
        "routeCellCount": screen.get("routeCellCount", 0),
        "enemyPressure": screen.get("enemyPressure", 0),
        "tacticalObjectCount": screen.get("tacticalObjectCount", 0),
    }


def build_map_record(
    path: Path,
    world: dict[str, Any],
    style_metadata: dict[str, Any],
    compound_maps: dict[str, list[dict[str, Any]]],
    campaign_index: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    variant = terrain_variant(world)
    tile_ids = tile_id_grid(world)
    semantics = build_semantics(world["prefix"], world.get("sub_variant") or "sub0")
    visual = visual_grid(tile_ids, semantics)
    passability = passability_grid(tile_ids, semantics)
    records = tactics.parse_spt(path.with_suffix(".spt"), world["width"], world["height"])
    campaign = campaign_index.get(path.stem.lower(), {})
    route, groups, objective_points, route_info = exact_audit.compute_analysis_route(world, path, tile_ids, visual, semantics, campaign)
    phases = route_phase_cells(route, groups, objective_points)
    compounds = compound_maps.get(path.stem, [])
    samples = collect_screen_samples(world, route, groups, objective_points, compounds)
    screens = [
        screen_metrics(
            sample,
            world,
            tile_ids,
            visual,
            passability,
            semantics,
            records,
            groups,
            route,
            phases,
            objective_points,
            compounds,
        )
        for sample in samples
    ]
    lookup = {tuple(screen["topLeft"]): screen for screen in screens}
    type_counts = Counter(screen["screenType"] for screen in screens)
    return {
        "map": path.stem,
        "terrainVariant": variant,
        "archetypes": list(style_metadata.get(path.stem, {}).get("archetypes", [])),
        "route": route_info,
        "viewportPacing": {
            "viewportSizeTiles": [VIEWPORT_WIDTH_TILES, VIEWPORT_HEIGHT_TILES],
            "gridStrideTiles": [GRID_STRIDE_X, GRID_STRIDE_Y],
            "screenCount": len(screens),
            "screenTypeCounts": {key: int(type_counts.get(key, 0)) for key in SCREEN_TYPES if type_counts.get(key, 0)},
            "screenTypeFractions": count_fractions(type_counts),
            "routeScreenSequence": route_screen_sequence(route, lookup, world),
            "representativeScreens": representative_screens(screens),
            "screens": screens,
        },
    }


def build_audit(args) -> dict[str, Any]:
    variants = set(args.variants)
    style_metadata = load_style_metadata(args.style)
    compound_maps = load_compound_maps(args.structure_compounds)
    campaign_index = tactics.load_campaign_index(REPO / "Run" / "Campaigns" / "Cannon Fodder.ofc")
    maps = []
    for path in sorted(args.data_dir.glob("mapm*.map")):
        world = load_map(path)
        if not world:
            continue
        variant = terrain_variant(world)
        if variant not in variants:
            continue
        maps.append(build_map_record(path, world, style_metadata, compound_maps, campaign_index))

    by_variant = {
        variant: summarize_screen_set([item for item in maps if item["terrainVariant"] == variant])
        for variant in sorted(variants)
    }

    archetypes = sorted({archetype for item in maps for archetype in item.get("archetypes", [])})
    by_archetype = {
        archetype: summarize_screen_set([item for item in maps if archetype in item.get("archetypes", [])])
        for archetype in archetypes
    }

    return {
        "schema": 1,
        "scope": {
            "variants": sorted(variants),
            "maps": rel(args.data_dir),
            "sources": [
                "Source/Camera.cpp::getCameraWidth",
                "Source/Fodder.cpp::SIDEBAR_WIDTH",
                "Source/Fodder.cpp::getWindowWidth",
                "Documentation/OriginalMapStyleAudit.json",
                "Documentation/StructureCompoundAudit.json",
                "Run/Data/Amiga/mapm*.map",
                "Run/Data/Amiga/mapm*.spt",
                "Run/Data/Amiga/*.hit",
                "Run/Data/Amiga/*.bht",
            ],
            "viewportAssumption": {
                "cameraWidthPixels": 272,
                "tileSizePixels": 16,
                "widthTiles": VIEWPORT_WIDTH_TILES,
                "heightTiles": VIEWPORT_HEIGHT_TILES,
                "notes": [
                    "OpenFodder playfield width is getWindowWidth() 320 minus SIDEBAR_WIDTH 48, yielding 17 tiles.",
                    "Vertical Amiga camera height is 200px, or 12.5 tiles; this audit rounds up to 13 tile rows so edge content is not undercounted.",
                    "Grid samples use half-screen stride plus route, objective, sprite, and compound anchors.",
                ],
            },
            "notes": [
                "This report is read-only and does not tune the random generator.",
                "Screen samples are clamped to Amiga visible map bounds, including the one-tile left/right border rule.",
                "Screen classification is multi-tagged, with one primary screenType for target ranges.",
            ],
        },
        "summary": {
            "viewportPacingTargets": {
                "rangeDefinition": "targetRange is p25-p75; wideRange is p10-p90. Screen fractions are measured per sampled viewport-sized window.",
                "viewportSizeTiles": [VIEWPORT_WIDTH_TILES, VIEWPORT_HEIGHT_TILES],
                "gridStrideTiles": [GRID_STRIDE_X, GRID_STRIDE_Y],
                "screenTypes": list(SCREEN_TYPES),
                "byTerrainVariant": by_variant,
                "byArchetype": by_archetype,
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


def count_summary(counts: dict[str, int], limit: int = 5) -> str:
    return ", ".join(f"{key}={value}" for key, value in list(counts.items())[:limit]) or "none"


def render_markdown(report: dict[str, Any]) -> str:
    targets = report["summary"]["viewportPacingTargets"]
    lines = [
        "# Viewport Pacing Audit",
        "",
        "Read-only audit of original-map composition at player viewport scale.",
        "",
        "## Viewport Assumption",
        "",
    ]
    assumption = report["scope"]["viewportAssumption"]
    rows = [
        ["Metric", "Value"],
        ["Camera width pixels", assumption["cameraWidthPixels"]],
        ["Tile size pixels", assumption["tileSizePixels"]],
        ["Viewport tiles", f"{assumption['widthTiles']}x{assumption['heightTiles']}"],
        ["Grid stride tiles", f"{targets['gridStrideTiles'][0]}x{targets['gridStrideTiles'][1]}"],
    ]
    lines.append(markdown_table(rows))
    lines.extend(["", "Notes:", ""])
    for note in assumption["notes"]:
        lines.append(f"- {note}")

    lines.extend(["", "## Variant Screen Mix", ""])
    rows = [["Variant", "Screens", "Per Map", "Screen Types", "Quiet:Combat", "Empty Candidate", "Cover", "Objects"]]
    for variant, info in targets["byTerrainVariant"].items():
        overall = info.get("overallScreenTargets", {})
        rows.append([
            variant,
            info.get("screenCount", 0),
            stat_range(info.get("screensPerMap"), 1),
            count_summary(info.get("screenTypeCounts", {}), 6),
            stat_range(info.get("quietToCombatRatio"), 2),
            percent_range(info.get("emptyFailureCandidateFraction")),
            percent_range(overall.get("coverFraction")),
            stat_range(overall.get("tacticalObjectCount"), 1),
        ])
    lines.append(markdown_table(rows))

    lines.extend(["", "## Screen Type Targets", ""])
    for variant, info in targets["byTerrainVariant"].items():
        lines.extend([f"### {variant}", ""])
        rows = [["Type", "Count", "Cover", "Enemies", "Support", "Objects", "Route", "Terrain"]]
        for screen_type, target in info.get("screenTypeTargets", {}).items():
            visual = target.get("visualFractions", {})
            terrain = (
                f"L {percent_range(visual.get('land'))}, "
                f"W {percent_range(visual.get('water'))}, "
                f"T {percent_range(visual.get('tree'))}, "
                f"C {percent_range(visual.get('cliff'))}, "
                f"B {percent_range(visual.get('building'))}"
            )
            rows.append([
                screen_type,
                target.get("screenCount", 0),
                percent_range(target.get("coverFraction")),
                stat_range(target.get("enemyPressure"), 1),
                stat_range(target.get("supportCount"), 1),
                stat_range(target.get("tacticalObjectCount"), 1),
                stat_range(target.get("routeCellCount"), 1),
                terrain,
            ])
        lines.append(markdown_table(rows))
        lines.append("")

    lines.extend(["## Route Screen Types", ""])
    rows = [["Variant", "Route Screen Types"]]
    for variant, info in targets["byTerrainVariant"].items():
        rows.append([variant, count_summary(info.get("routeScreenTypeCounts", {}), 8)])
    lines.append(markdown_table(rows))

    lines.extend([
        "",
        "## Generator Implications",
        "",
        "- The generator can now target authored screen mixes instead of only whole-map terrain ratios.",
        "- Route generation should specify expected screen types along the route, such as quiet transition, light contact, combat, objective, and extraction screens.",
        "- Empty/uniform screens are measured explicitly so generated maps can report concrete viewport-level failures.",
        "- Per-screen terrain fractions and object counts give the comparison audit actionable reasons for boring seeds.",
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
    parser.add_argument("--style", type=Path, default=REPO / "Documentation" / "OriginalMapStyleAudit.json")
    parser.add_argument("--structure-compounds", type=Path, default=REPO / "Documentation" / "StructureCompoundAudit.json")
    parser.add_argument("--out", type=Path, default=REPO / "Documentation" / "ViewportPacingAudit.json")
    parser.add_argument("--markdown", type=Path, default=REPO / "Documentation" / "ViewportPacingAudit.md")
    args = parser.parse_args()

    report = build_audit(args)
    write_outputs(report, args.out, args.markdown)
    summary = report["summary"]["viewportPacingTargets"]["byTerrainVariant"]
    print(
        "Viewport pacing audit: "
        f"maps={len(report['maps'])} "
        f"screens={sum(info.get('screenCount', 0) for info in summary.values())} "
        f"variants={len(summary)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
