"""Mine advanced original-map flow constraints for the replacement generator.

This closes the remaining section-3 mining gaps:

* 3f: HIT/BHT sub-tile tactical terrain targets.
* 3j: mobility-aware mission flow.
* 3m: objective interaction reachability.
* 3n: civilian/NPC delivery flow.
* 3h: campaign progression bands.

The report is measurement-only. It reads original CF1 maps and emits compact
generator-facing ranges; it does not tune or compare the current generator.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from collections import Counter, defaultdict, deque
from pathlib import Path
from typing import Any, Iterable

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "Lib"))
sys.path.insert(0, str(HERE))

from cf1_loader import load_map, repo_root  # noqa: E402
from subtile_pathing import SubtileNavigator  # noqa: E402
from tile_semantics import DRY_ROUTE_BLOCKING_FEATURES, ENGINE_BLOCKING_FEATURES, build_semantics, feature_category  # noqa: E402

import ExactTileGrammarAudit as exact_audit  # noqa: E402
import OriginalMapStyleAudit as style_audit  # noqa: E402
import TacticsAudit as tactics  # noqa: E402
import ViewportPacingAudit as viewport_audit  # noqa: E402


REPO = repo_root()
DEFAULT_VARIANTS = ("jun_sub0", "jun_sub1", "ice_sub0")
CONTEXT_RADIUS = 6
FIRING_RADII = (3, 6, 9, 12)
SUPPORT_RADIUS = 20
COMBAT_SCREEN_TYPES = {"objective_combat_screen", "combat_screen", "light_contact_screen"}
SUPPORT_PICKUP_TYPES = tactics.PICKUP_TYPES
ARMED_VEHICLE_TYPES = {64, 65}
ARMED_HELICOPTER_TYPES = {49, 51, 52, 101, 103, 104}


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


def record_points(records: list[dict[str, Any]]) -> list[tuple[int, int]]:
    return [tuple(record["tile"]) for record in records]


def manhattan(left: tuple[int, int], right: tuple[int, int]) -> int:
    return abs(left[0] - right[0]) + abs(left[1] - right[1])


def euclidean(left: tuple[int, int], right: tuple[int, int]) -> float:
    dx = left[0] - right[0]
    dy = left[1] - right[1]
    return math.sqrt((dx * dx) + (dy * dy))


def cells_around(points: Iterable[tuple[int, int]], width: int, height: int, radius: int) -> set[tuple[int, int]]:
    out: set[tuple[int, int]] = set()
    for cx, cy in points:
        for y in range(max(0, cy - radius), min(height - 1, cy + radius) + 1):
            for x in range(max(0, cx - radius), min(width - 1, cx + radius) + 1):
                if abs(x - cx) + abs(y - cy) <= radius:
                    out.add((x, y))
    return out


def cells_for_rect(bbox: dict[str, int], width: int, height: int, radius: int = 0) -> set[tuple[int, int]]:
    out = set()
    min_x = max(0, int(bbox["minX"]) - radius)
    min_y = max(0, int(bbox["minY"]) - radius)
    max_x = min(width - 1, int(bbox["maxX"]) + radius)
    max_y = min(height - 1, int(bbox["maxY"]) + radius)
    for y in range(min_y, max_y + 1):
        for x in range(min_x, max_x + 1):
            out.add((x, y))
    return out


def nearest_distance(point: tuple[int, int], points: list[tuple[int, int]]) -> float | None:
    if not points:
        return None
    return min(euclidean(point, other) for other in points)


def load_compound_maps(path: Path) -> dict[str, list[dict[str, Any]]]:
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    out: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in data.get("maps", []):
        out[item["map"]].extend(item.get("compounds", []))
    return out


def tile_feature_counts(tile_id: int, semantics) -> Counter[str]:
    hit = semantics.hit(tile_id)
    if not hit:
        return Counter({"unknown": 64})
    counts: Counter[str] = Counter()
    for feature, count in hit.feature_counts.items():
        counts[feature_category(int(feature))] += int(count)
    if not counts and hit.primary is not None:
        counts[feature_category(hit.primary)] = 64
    return counts or Counter({"unknown": 64})


def walkable_subcell_count(tile_id: int, semantics, mode: str) -> int:
    hit = semantics.hit(tile_id)
    if not hit:
        return 64
    blockers = DRY_ROUTE_BLOCKING_FEATURES if mode == "dry" else ENGINE_BLOCKING_FEATURES
    total = 0
    for feature, count in hit.feature_counts.items():
        if int(feature) not in blockers:
            total += int(count)
    if not hit.feature_counts and hit.primary is not None:
        return 0 if hit.primary in blockers else 64
    return total


def subtile_metrics_for_cells(cells: set[tuple[int, int]], tile_ids: list[list[int]], semantics) -> dict[str, Any]:
    valid = [(x, y) for x, y in cells if 0 <= y < len(tile_ids) and 0 <= x < len(tile_ids[0])]
    category_counts: Counter[str] = Counter()
    dry_counts = []
    engine_counts = []
    partial = 0
    for x, y in valid:
        tile_id = tile_ids[y][x]
        counts = tile_feature_counts(tile_id, semantics)
        category_counts.update(counts)
        dry = walkable_subcell_count(tile_id, semantics, "dry")
        engine = walkable_subcell_count(tile_id, semantics, "engine")
        dry_counts.append(dry)
        engine_counts.append(engine)
        if 0 < dry < 64:
            partial += 1
    total_subcells = sum(category_counts.values()) or 1
    return {
        "tileCount": len(valid),
        "subcellCount": int(total_subcells),
        "categoryFractions": {
            key: r(value / total_subcells, 5)
            for key, value in sorted(category_counts.items())
        },
        "dryWalkableSubcellFraction": r(sum(dry_counts) / max(1, len(dry_counts) * 64), 5),
        "engineWalkableSubcellFraction": r(sum(engine_counts) / max(1, len(engine_counts) * 64), 5),
        "partialDryTileFraction": r(partial / max(1, len(valid)), 5),
        "drySubcellsPerTile": range_summary(dry_counts, 2),
        "engineSubcellsPerTile": range_summary(engine_counts, 2),
        "narrowDryTileCount": sum(1 for count in dry_counts if 0 < count <= 16),
        "fullDryTileFraction": r(sum(1 for count in dry_counts if count == 64) / max(1, len(dry_counts)), 5),
    }


def count_line_width(navigator: SubtileNavigator, sx: int, sy: int, axis: str) -> int:
    if axis == "x":
        directions = ((-1, 0), (1, 0))
    else:
        directions = ((0, -1), (0, 1))
    total = 1 if navigator._is_walkable(sx, sy, None) else 0
    for dx, dy in directions:
        x, y = sx + dx, sy + dy
        while navigator._is_walkable(x, y, None):
            total += 1
            x += dx
            y += dy
    return total


def shortest_subcell_path(
    navigator: SubtileNavigator,
    start: tuple[int, int] | None,
    end: tuple[int, int] | None,
) -> list[tuple[int, int]] | None:
    starts = navigator._candidate_subcells(start, set())
    ends = navigator._candidate_subcells(end, set())
    if not starts or not ends:
        return None
    return navigator._shortest_subcell_path(starts, ends, set())


def corridor_width_metrics(navigator: SubtileNavigator, sub_path: list[tuple[int, int]] | None) -> dict[str, Any]:
    if not sub_path:
        return {
            "hasPath": False,
            "sampleCount": 0,
            "widthSubcells": range_summary([]),
            "widthTiles": range_summary([]),
        }
    widths = []
    for index in range(0, len(sub_path), 4):
        sx, sy = sub_path[index]
        prev = sub_path[index - 1] if index > 0 else None
        nxt = sub_path[index + 1] if index + 1 < len(sub_path) else None
        dx = (nxt[0] - sx if nxt else sx - prev[0] if prev else 1)
        dy = (nxt[1] - sy if nxt else sy - prev[1] if prev else 0)
        perpendicular = "y" if abs(dx) >= abs(dy) else "x"
        widths.append(count_line_width(navigator, sx, sy, perpendicular))
    return {
        "hasPath": True,
        "sampleCount": len(widths),
        "widthSubcells": range_summary(widths, 2),
        "widthTiles": range_summary([value / 8.0 for value in widths], 3),
        "narrowFractionAtMost8Subcells": r(sum(1 for value in widths if value <= 8) / max(1, len(widths)), 5),
        "narrowFractionAtMost16Subcells": r(sum(1 for value in widths if value <= 16) / max(1, len(widths)), 5),
    }


def edge_cells(visual: list[list[str]], target: str) -> set[tuple[int, int]]:
    height = len(visual)
    width = len(visual[0]) if height else 0
    out = set()
    for y in range(height):
        for x in range(width):
            current = visual[y][x]
            for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if 0 <= nx < width and 0 <= ny < height and target in (current, visual[ny][nx]) and current != visual[ny][nx]:
                    out.add((x, y))
                    out.add((nx, ny))
    return out


def classify_context_cells(
    world: dict[str, Any],
    tile_ids: list[list[int]],
    visual: list[list[str]],
    semantics,
    groups: dict[str, list[dict[str, Any]]],
    route: list[tuple[int, int]] | None,
    objective_points: list[tuple[int, int]],
    compounds: list[dict[str, Any]],
    dry_navigator: SubtileNavigator,
) -> dict[str, set[tuple[int, int]]]:
    width, height = world["width"], world["height"]
    contexts: dict[str, set[tuple[int, int]]] = defaultdict(set)
    route = route or []
    phases = exact_audit.route_phase_cells(route, groups, objective_points)
    for phase, cells in phases.items():
        contexts[f"route_phase:{phase}"].update(cells)
    contexts["start_zone"].update(cells_around(record_points(groups.get("players", [])), width, height, CONTEXT_RADIUS))
    contexts["objective_arenas"].update(cells_around(objective_points, width, height, CONTEXT_RADIUS))
    for compound in compounds:
        if compound.get("bbox"):
            contexts["structure_compounds"].update(cells_for_rect(compound["bbox"], width, height, 3))
    route_set = set(route)
    water_edges = edge_cells(visual, "water")
    cliff_edges = edge_cells(visual, "cliff")
    contexts["water_crossings"].update(route_set & cells_around(water_edges, width, height, 1))
    contexts["cliff_edges"].update(route_set & cells_around(cliff_edges, width, height, 1))
    jump_ramps = style_audit.jump_ramp_points(tile_ids, semantics)
    contexts["jump_ramp_approaches"].update(cells_around(jump_ramps, width, height, 5))

    start = dry_navigator.nearest_walkable(tactics.centroid(record_points(groups.get("players", []))))
    target = route[-1] if route else None
    hard = tactics.cut_clusters(dry_navigator.tile_walkable_grid, start, target, route)
    hard_cells: set[tuple[int, int]] = set()
    for item in hard:
        min_x, min_y, max_x, max_y = item["bounds"]
        for y in range(min_y, max_y + 1):
            for x in range(min_x, max_x + 1):
                if (x, y) in route_set:
                    hard_cells.add((x, y))
    contexts["hard_chokepoints"].update(cells_around(hard_cells, width, height, 2))
    soft = tactics.soft_chokepoint_clusters(dry_navigator.tile_walkable_grid, route, hard_cells)
    soft_points = []
    for item in soft:
        min_x, min_y, max_x, max_y = item["bounds"]
        soft_points.append(((min_x + max_x) // 2, (min_y + max_y) // 2))
    contexts["soft_chokepoints"].update(cells_around(soft_points, width, height, 3))

    records = [record for records in groups.values() for record in records]
    samples = viewport_audit.collect_screen_samples(world, route, groups, objective_points, compounds)
    phases_for_view = {
        phase: set(cells)
        for phase, cells in viewport_audit.route_phase_cells(route, groups, objective_points).items()
    }
    passability = passability_grid(tile_ids, semantics)
    screens = [
        viewport_audit.screen_metrics(
            sample,
            world,
            tile_ids,
            visual,
            passability,
            semantics,
            records,
            groups,
            route,
            phases_for_view,
            objective_points,
            compounds,
        )
        for sample in samples
    ]
    for screen in screens:
        if screen["screenType"] in COMBAT_SCREEN_TYPES:
            contexts["combat_viewports"].update(viewport_audit.screen_cells(tuple(screen["topLeft"]), viewport_audit.VIEWPORT_WIDTH_TILES, viewport_audit.VIEWPORT_HEIGHT_TILES, width, height))
    return contexts


def best_mode_for_leg(
    start: tuple[int, int] | None,
    target: tuple[int, int] | None,
    dry_nav: SubtileNavigator,
    engine_nav: SubtileNavigator,
    breakable_nav: SubtileNavigator,
    mobility: dict[str, Any],
) -> tuple[str, dict[str, Any]]:
    if not start or not target:
        return "none", {"reason": "missing_endpoint"}
    dry = dry_nav.shortest_path(start, target)
    engine = engine_nav.shortest_path(start, target)
    engine_coarse = engine_nav.coarse_shortest_path(start, target)
    breakable = breakable_nav.shortest_path(start, target) or breakable_nav.coarse_shortest_path(start, target)
    if dry:
        return "foot", {"pathLength": len(dry), "reason": "dry_subcell_path"}

    helicopters = [item for item in mobility.get("_humanHelicopters", []) if item.get("reachableFromStart")]
    if helicopters:
        access = helicopters[0]
        return "helicopter", {
            "reason": "reachable_human_helicopter_can_fly_to_target",
            "access": style_audit.public_access(access),
            "straightLineTiles": manhattan(tuple(access.get("_routePointTuple") or start), target),
        }

    vehicles = [item for item in mobility.get("_vehicles", []) if item.get("reachableFromStart") or item.get("coarseReachableFromStart")]
    has_jump = bool(mobility.get("jumpRampCount"))
    if vehicles and has_jump:
        vehicle_type = int(vehicles[0].get("type", 0))
        return ("skidoo_jump" if vehicle_type == 63 else "vehicle_jump"), {
            "reason": "reachable_vehicle_and_jump_ramps",
            "access": style_audit.public_access(vehicles[0]),
            "jumpRampCount": mobility.get("jumpRampCount", 0),
        }

    if engine or engine_coarse:
        if vehicles:
            vehicle_type = int(vehicles[0].get("type", 0))
            mode = "skidoo_or_vehicle" if vehicle_type == 63 else "vehicle_or_swim"
            access = style_audit.public_access(vehicles[0])
        else:
            mode = "swim_or_wade"
            access = None
        return mode, {
            "pathLength": len(engine or engine_coarse),
            "reason": "engine_walkable_but_not_dry",
            "access": access,
        }

    if breakable:
        return "breakable_or_lowering_terrain", {
            "pathLength": len(breakable),
            "reason": "swp_target_state_connects_leg",
        }
    return "unreachable", {"reason": "no_mode_found"}


def mobility_flow(
    flow: dict[str, Any],
    dry_nav: SubtileNavigator,
    engine_nav: SubtileNavigator,
    breakable_nav: SubtileNavigator,
    mobility: dict[str, Any],
) -> dict[str, Any]:
    modes = Counter()
    legs = []
    for leg in flow.get("legs", []):
        src = leg.get("from", {}).get("routePoint")
        dst = leg.get("to", {}).get("routePoint")
        start = tuple(src) if src else None
        target = tuple(dst) if dst else None
        mode, detail = best_mode_for_leg(start, target, dry_nav, engine_nav, breakable_nav, mobility)
        modes[mode] += 1
        legs.append({
            "index": leg.get("index"),
            "role": leg.get("role"),
            "from": src,
            "to": dst,
            "bestMode": mode,
            "legacyMode": leg.get("mobility"),
            "details": detail,
        })
    assets = {
        "reachableVehicleCount": mobility.get("reachableVehicleCount", 0),
        "coarseReachableVehicleCount": mobility.get("coarseReachableVehicleCount", 0),
        "reachableHumanHelicopterCount": mobility.get("reachableHumanHelicopterCount", 0),
        "coarseReachableHumanHelicopterCount": mobility.get("coarseReachableHumanHelicopterCount", 0),
        "jumpRampCount": mobility.get("jumpRampCount", 0),
        "vehicleTypes": dict(Counter(item.get("type") for item in mobility.get("vehicles", []))),
        "helicopterTypes": dict(Counter(item.get("type") for item in mobility.get("humanHelicopters", []))),
    }
    return {
        "requiredModes": dict(modes.most_common()),
        "routeModePattern": ">".join(mode for mode, _ in modes.items()) if modes else "none",
        "assetAccess": assets,
        "legs": legs,
    }


def bresenham(left: tuple[int, int], right: tuple[int, int]) -> list[tuple[int, int]]:
    x0, y0 = left
    x1, y1 = right
    dx = abs(x1 - x0)
    dy = -abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx + dy
    out = []
    while True:
        out.append((x0, y0))
        if x0 == x1 and y0 == y1:
            return out
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x0 += sx
        if e2 <= dx:
            err += dx
            y0 += sy


def line_clear(left: tuple[int, int], right: tuple[int, int], visual: list[list[str]]) -> bool:
    blockers = {"tree", "building", "cliff"}
    for x, y in bresenham(left, right)[1:-1]:
        if not (0 <= y < len(visual) and 0 <= x < len(visual[0])):
            return False
        if visual[y][x] in blockers:
            return False
    return True


def firing_positions(
    target: tuple[int, int],
    visual: list[list[str]],
    dry_grid: list[list[bool]],
    enemy_points: list[tuple[int, int]],
) -> dict[str, Any]:
    width = len(visual[0]) if visual else 0
    height = len(visual)
    by_radius = {}
    all_positions = []
    for radius in FIRING_RADII:
        positions = []
        for y in range(max(0, target[1] - radius), min(height - 1, target[1] + radius) + 1):
            for x in range(max(0, target[0] - radius), min(width - 1, target[0] + radius) + 1):
                if manhattan((x, y), target) > radius or not dry_grid[y][x]:
                    continue
                if not line_clear((x, y), target, visual):
                    continue
                positions.append((x, y))
        safe = [point for point in positions if (nearest_distance(point, enemy_points) or 99) > 4]
        by_radius[str(radius)] = {
            "count": len(positions),
            "safeCount": len(safe),
            "nearestDistance": r(min((euclidean(point, target) for point in positions), default=0), 2) if positions else None,
        }
        all_positions.extend(positions)
    return {
        "byRadius": by_radius,
        "totalUniquePositions": len(set(all_positions)),
        "nearestPositionDistance": r(min((euclidean(point, target) for point in set(all_positions)), default=0), 2) if all_positions else None,
    }


def nearest_role(records: list[dict[str, Any]], target: tuple[int, int], allowed: set[int] | None = None) -> dict[str, Any] | None:
    candidates = [
        record for record in records
        if allowed is None or int(record["type"]) in allowed
    ]
    if not candidates:
        return None
    best = min(candidates, key=lambda record: euclidean(tuple(record["tile"]), target))
    return {
        "type": int(best["type"]),
        "name": best.get("name", tactics.SPRITE_NAMES.get(int(best["type"]), f"type_{best['type']}")),
        "tile": best["tile"],
        "distanceTiles": r(euclidean(tuple(best["tile"]), target), 2),
    }


def support_distance(support: dict[str, Any], key: str) -> float:
    record = support.get(key)
    if not isinstance(record, dict):
        return float("inf")
    value = record.get("distanceTiles")
    if isinstance(value, (int, float)):
        return float(value)
    return float("inf")


def interaction_class(record: dict[str, Any], firing: dict[str, Any], support: dict[str, Any]) -> str:
    sprite_type = int(record.get("type", -1))
    if sprite_type in tactics.DESTROY_BUILDING_OBJECTIVE_TYPES:
        if support_distance(support, "nearestExplosivePickup") <= SUPPORT_RADIUS:
            return "explosive_supported_structure"
        if support_distance(support, "nearestArmedVehicle") <= SUPPORT_RADIUS:
            return "vehicle_weapon_supported_structure"
        if support_distance(support, "nearestArmedHelicopter") <= SUPPORT_RADIUS:
            return "helicopter_supported_structure"
        if firing.get("byRadius", {}).get("6", {}).get("safeCount", 0):
            return "ranged_fire_structure"
        return "low_support_structure"
    if sprite_type in tactics.ENEMY_GOAL_TYPES:
        if firing.get("byRadius", {}).get("9", {}).get("safeCount", 0):
            return "ranged_enemy_engagement"
        return "close_enemy_engagement"
    if sprite_type in tactics.CIVILIAN_HOME_TYPES:
        return "civilian_home_interaction"
    return "generic_reachable_interaction"


def objective_interactions(
    groups: dict[str, list[dict[str, Any]]],
    visual: list[list[str]],
    dry_grid: list[list[bool]],
    flow: dict[str, Any],
) -> dict[str, Any]:
    all_records = [record for records in groups.values() for record in records]
    enemy_points = record_points(groups.get("enemies", [])) + record_points(groups.get("enemy_hazards", []))
    objective_records = []
    objective_records.extend(tactics.destroy_building_records(groups.get("structures", [])))
    objective_records.extend(tactics.enemy_goal_records(groups.get("enemies", [])))
    objective_records.extend(groups.get("hostages", []))
    objective_records.extend(tactics.civilian_home_records(groups.get("structures", [])))
    interactions = []
    class_counts = Counter()
    for record in objective_records:
        target = tuple(record["tile"])
        firing = firing_positions(target, visual, dry_grid, enemy_points)
        support = {
            "nearestPickup": nearest_role(groups.get("pickups", []), target),
            "nearestExplosivePickup": nearest_role(groups.get("pickups", []), target, SUPPORT_PICKUP_TYPES),
            "nearestArmedVehicle": nearest_role(groups.get("vehicles", []), target, ARMED_VEHICLE_TYPES),
            "nearestArmedHelicopter": nearest_role(groups.get("human_helicopters", []), target, ARMED_HELICOPTER_TYPES),
            "nearestCallpad": nearest_role(groups.get("callpads", []), target),
        }
        cls = interaction_class(record, firing, support)
        class_counts[cls] += 1
        interactions.append({
            "type": int(record["type"]),
            "name": record["name"],
            "tile": record["tile"],
            "interactionClass": cls,
            "firingPositions": firing,
            "support": {key: value for key, value in support.items() if value},
            "nearestEnemyDistance": r(nearest_distance(target, enemy_points), 2),
        })
    return {
        "objectiveCount": len(interactions),
        "interactionClassCounts": dict(class_counts.most_common()),
        "lowSupportObjectiveCount": sum(1 for item in interactions if item["interactionClass"].startswith("low_support")),
        "meanSafeFiringPositionsRadius6": r(statistics.fmean([item["firingPositions"]["byRadius"]["6"]["safeCount"] for item in interactions]), 2) if interactions else 0,
        "objectives": interactions,
        "flowObjectiveLabels": flow.get("objectiveLabels", []),
    }


def route_enemy_pressure(route: list[tuple[int, int]] | None, enemy_points: list[tuple[int, int]], radius: int = 6) -> int:
    if not route:
        return 0
    route_set = set(route)
    count = 0
    for enemy in enemy_points:
        if any(manhattan(enemy, point) <= radius for point in route_set):
            count += 1
    return count


def classify_path(path: list[tuple[int, int]] | None, dry_nav, engine_nav, breakable_nav, start, end) -> dict[str, Any]:
    dry = dry_nav.shortest_path(start, end) if start and end else None
    engine = engine_nav.shortest_path(start, end) if start and end else None
    breakable = breakable_nav.shortest_path(start, end) if start and end else None
    chosen = dry or engine or breakable or path
    if dry:
        mode = "foot"
    elif engine:
        mode = "swim_or_vehicle"
    elif breakable:
        mode = "breakable_or_lowering"
    elif chosen:
        mode = "coarse_or_unknown"
    else:
        mode = "none"
    return {
        "mode": mode,
        "pathLength": len(chosen) if chosen else 0,
        "_path": chosen,
    }


def civilian_flow_details(
    flow: dict[str, Any],
    groups: dict[str, list[dict[str, Any]]],
    dry_nav: SubtileNavigator,
    engine_nav: SubtileNavigator,
    breakable_nav: SubtileNavigator,
    terrain_dynamics: dict[str, Any],
) -> dict[str, Any] | None:
    if not flow.get("civilianDelivery"):
        return None
    players = record_points(groups.get("players", []))
    start = dry_nav.nearest_walkable(tactics.centroid(players))
    civilians = groups.get("civilians", [])
    homes = tactics.civilian_home_records(groups.get("structures", []))
    enemies = record_points(groups.get("enemies", [])) + record_points(groups.get("enemy_hazards", []))
    pairs = []
    dynamic_points = [tuple(item["tile"]) for item in terrain_dynamics.get("breakableTiles", [])]
    for civilian in civilians:
        c_point = dry_nav.nearest_walkable(tuple(civilian["tile"])) or tuple(civilian["tile"])
        home = min(homes, key=lambda item: euclidean(tuple(item["tile"]), tuple(civilian["tile"]))) if homes else None
        h_point = dry_nav.nearest_walkable(tuple(home["tile"])) if home else None
        player_to_civilian = classify_path(None, dry_nav, engine_nav, breakable_nav, start, c_point)
        player_to_home = classify_path(None, dry_nav, engine_nav, breakable_nav, start, h_point)
        civilian_to_home = classify_path(None, dry_nav, engine_nav, breakable_nav, c_point, h_point)
        route_points = set((player_to_civilian.get("_path") or []) + (player_to_home.get("_path") or []) + (civilian_to_home.get("_path") or []))
        near_dynamic = sum(1 for point in dynamic_points if any(manhattan(point, route) <= 3 for route in route_points))
        pressure = route_enemy_pressure(list(route_points), enemies)
        if civilian_to_home["mode"] in {"foot", "swim_or_vehicle", "breakable_or_lowering"} and player_to_home["mode"] != "none":
            classification = "supported_delivery_corridor"
        elif player_to_civilian["mode"] != "none":
            classification = "player_reaches_civilian_first"
        elif player_to_home["mode"] != "none":
            classification = "separate_npc_delivery_area"
        else:
            classification = "unsupported_delivery_area"
        pairs.append({
            "civilian": {"type": int(civilian["type"]), "tile": civilian["tile"]},
            "home": {"type": int(home["type"]), "tile": home["tile"]} if home else None,
            "classification": classification,
            "playerToCivilian": {k: v for k, v in player_to_civilian.items() if not k.startswith("_")},
            "playerToHome": {k: v for k, v in player_to_home.items() if not k.startswith("_")},
            "civilianToHome": {k: v for k, v in civilian_to_home.items() if not k.startswith("_")},
            "enemyPressureNearDeliveryRoutes": pressure,
            "breakableOrLoweringTilesNearRoutes": near_dynamic,
        })
    return {
        "civilianCount": len(civilians),
        "homeDoorCount": len(homes),
        "pairCount": len(pairs),
        "classificationCounts": dict(Counter(item["classification"] for item in pairs).most_common()),
        "pairs": pairs,
    }


def summarize_subtile(maps: list[dict[str, Any]]) -> dict[str, Any]:
    by_variant = {}
    for variant in sorted({item["terrainVariant"] for item in maps}):
        members = [item for item in maps if item["terrainVariant"] == variant]
        contexts = sorted({ctx for item in members for ctx in item["subtileTacticalTerrain"]["contexts"]})
        by_context = {}
        for ctx in contexts:
            rows = [item["subtileTacticalTerrain"]["contexts"].get(ctx, {}) for item in members if item["subtileTacticalTerrain"]["contexts"].get(ctx)]
            by_context[ctx] = {
                "mapsWithContext": len(rows),
                "tileCount": range_summary([row.get("tileCount") for row in rows], 2),
                "dryWalkableSubcellFraction": range_summary([row.get("dryWalkableSubcellFraction") for row in rows], 5),
                "engineWalkableSubcellFraction": range_summary([row.get("engineWalkableSubcellFraction") for row in rows], 5),
                "partialDryTileFraction": range_summary([row.get("partialDryTileFraction") for row in rows], 5),
                "narrowDryTileCount": range_summary([row.get("narrowDryTileCount") for row in rows], 2),
            }
        by_variant[variant] = {
            "mapCount": len(members),
            "routeCorridorWidthTiles": range_summary([
                item["subtileTacticalTerrain"]["dryRouteCorridorWidth"].get("widthTiles", {}).get("median")
                for item in members
            ], 3),
            "engineOnlyCorridorWidthTiles": range_summary([
                item["subtileTacticalTerrain"]["engineRouteCorridorWidth"].get("widthTiles", {}).get("median")
                for item in members
            ], 3),
            "contexts": by_context,
        }
    return by_variant


def summarize_mobility(maps: list[dict[str, Any]]) -> dict[str, Any]:
    by_variant = {}
    for variant in sorted({item["terrainVariant"] for item in maps}):
        members = [item for item in maps if item["terrainVariant"] == variant]
        mode_counts = Counter()
        asset_counts: dict[str, list[float]] = defaultdict(list)
        for item in members:
            mode_counts.update(item["mobilityMissionFlow"].get("requiredModes", {}))
            assets = item["mobilityMissionFlow"].get("assetAccess", {})
            for key in ("reachableVehicleCount", "coarseReachableVehicleCount", "reachableHumanHelicopterCount", "coarseReachableHumanHelicopterCount", "jumpRampCount"):
                asset_counts[key].append(assets.get(key, 0))
        by_variant[variant] = {
            "mapCount": len(members),
            "requiredModeCounts": dict(mode_counts.most_common()),
            "assetAccess": {key: range_summary(values, 2) for key, values in sorted(asset_counts.items())},
            "mapsByMode": {
                mode: [item["map"] for item in members if item["mobilityMissionFlow"].get("requiredModes", {}).get(mode)]
                for mode in sorted(mode_counts)
            },
        }
    return by_variant


def summarize_interactions(maps: list[dict[str, Any]]) -> dict[str, Any]:
    by_variant = {}
    for variant in sorted({item["terrainVariant"] for item in maps}):
        members = [item for item in maps if item["terrainVariant"] == variant]
        class_counts = Counter()
        for item in members:
            class_counts.update(item["objectiveInteractionReachability"].get("interactionClassCounts", {}))
        by_variant[variant] = {
            "mapCount": len(members),
            "objectiveCount": range_summary([item["objectiveInteractionReachability"].get("objectiveCount") for item in members], 2),
            "lowSupportObjectiveCount": range_summary([item["objectiveInteractionReachability"].get("lowSupportObjectiveCount") for item in members], 2),
            "meanSafeFiringPositionsRadius6": range_summary([item["objectiveInteractionReachability"].get("meanSafeFiringPositionsRadius6") for item in members], 2),
            "interactionClassCounts": dict(class_counts.most_common()),
        }
    return by_variant


def summarize_civilians(maps: list[dict[str, Any]]) -> dict[str, Any]:
    delivery_maps = [item for item in maps if item.get("civilianNpcDeliveryFlow")]
    classes = Counter()
    for item in delivery_maps:
        classes.update(item["civilianNpcDeliveryFlow"].get("classificationCounts", {}))
    return {
        "mapCount": len(delivery_maps),
        "maps": [item["map"] for item in delivery_maps],
        "civilianCount": range_summary([item["civilianNpcDeliveryFlow"].get("civilianCount") for item in delivery_maps], 2),
        "homeDoorCount": range_summary([item["civilianNpcDeliveryFlow"].get("homeDoorCount") for item in delivery_maps], 2),
        "classificationCounts": dict(classes.most_common()),
    }


def campaign_band(campaign: dict[str, Any], max_mission: int) -> str:
    mission = int(campaign.get("missionIndex") or 0)
    if not mission:
        return "unknown"
    if mission <= max(1, math.ceil(max_mission / 3)):
        return "early"
    if mission <= max(1, math.ceil((max_mission * 2) / 3)):
        return "mid"
    return "late"


def summarize_campaign_progression(maps: list[dict[str, Any]]) -> dict[str, Any]:
    max_mission = max((int(item.get("campaign", {}).get("missionIndex") or 0) for item in maps), default=0)
    bands: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in maps:
        bands[campaign_band(item.get("campaign", {}), max_mission)].append(item)
    out = {}
    for band, members in sorted(bands.items()):
        mode_counts = Counter()
        objective_labels = Counter()
        for item in members:
            mode_counts.update(item["mobilityMissionFlow"].get("requiredModes", {}))
            objective_labels.update(item.get("objectiveInteractionReachability", {}).get("flowObjectiveLabels", []))
        out[band] = {
            "mapCount": len(members),
            "maps": [item["map"] for item in members],
            "routeLength": range_summary([item.get("route", {}).get("length") for item in members], 2),
            "enemyCount": range_summary([item.get("spriteGroupCounts", {}).get("enemies", 0) for item in members], 2),
            "pickupCount": range_summary([item.get("spriteGroupCounts", {}).get("pickups", 0) for item in members], 2),
            "supportCount": range_summary([
                item.get("spriteGroupCounts", {}).get("pickups", 0)
                + item.get("spriteGroupCounts", {}).get("vehicles", 0)
                + item.get("spriteGroupCounts", {}).get("human_helicopters", 0)
                for item in members
            ], 2),
            "compoundCount": range_summary([item.get("structureCompoundCount", 0) for item in members], 2),
            "objectiveCount": range_summary([item["objectiveInteractionReachability"].get("objectiveCount", 0) for item in members], 2),
            "dynamicSwapTileCount": range_summary([item.get("terrainDynamics", {}).get("swapTileCount", 0) for item in members], 2),
            "requiredModeCounts": dict(mode_counts.most_common()),
            "objectiveLabelCounts": dict(objective_labels.most_common()),
        }
    return {
        "bandDefinition": "early/mid/late are thirds of the scoped CF1 mission index; unknown means no campaign metadata.",
        "maxMissionIndex": max_mission,
        "bands": out,
    }


def audit_map(path: Path, campaign_index: dict[str, dict[str, Any]], compound_maps: dict[str, list[dict[str, Any]]]) -> dict[str, Any] | None:
    world = load_map(path)
    if not world or world["prefix"] not in {"jun", "ice"}:
        return None
    variant = terrain_variant(world)
    if variant not in DEFAULT_VARIANTS:
        return None

    semantics = build_semantics(world["prefix"], world.get("sub_variant") or "sub0")
    tile_ids = tile_id_grid(world)
    visual = visual_grid(tile_ids, semantics)
    passability = passability_grid(tile_ids, semantics)
    dry_grid = [[semantics.dry_passable(tile_id) for tile_id in row] for row in tile_ids]
    dry_nav = SubtileNavigator.from_mode(world, semantics, "dry")
    engine_nav = SubtileNavigator.from_mode(world, semantics, "engine")
    breakable_world, terrain_dynamics = style_audit.breakable_terrain(world, semantics)
    breakable_nav = SubtileNavigator.from_mode(breakable_world, semantics, "engine")
    records = tactics.parse_spt(path.with_suffix(".spt"), world["width"], world["height"])
    groups, _ = tactics.classify_sprites(records)
    campaign = campaign_index.get(path.stem.lower(), {})
    players = record_points(groups.get("players", []))
    start = dry_nav.nearest_walkable(tactics.centroid(players))
    mobility = style_audit.mobility_context(groups, start, engine_nav, tile_ids, semantics)
    flow, route, target = style_audit.mission_flow(
        groups,
        campaign,
        engine_nav,
        visual,
        passability,
        dry_grid,
        start,
        mobility,
        breakable_nav,
    )
    candidates = tactics.objective_candidates(groups, campaign)
    objective_points = record_points(candidates)
    terrain_dynamics = style_audit.terrain_dynamic_context(
        terrain_dynamics,
        world["width"],
        world["height"],
        route,
        objective_points,
        {
            "structure": record_points(groups.get("structures", [])),
            "enemy": record_points(groups.get("enemies", [])),
            "pickup": record_points(groups.get("pickups", [])),
        },
    )
    compounds = compound_maps.get(path.stem, [])

    contexts = classify_context_cells(world, tile_ids, visual, semantics, groups, route, objective_points, compounds, dry_nav)
    subtile_contexts = {
        name: subtile_metrics_for_cells(cells, tile_ids, semantics)
        for name, cells in sorted(contexts.items())
        if cells
    }
    dry_sub_path = shortest_subcell_path(dry_nav, route[0], route[-1]) if route else None
    engine_sub_path = shortest_subcell_path(engine_nav, route[0], route[-1]) if route else None

    return {
        "map": path.stem,
        "path": rel(path),
        "terrainVariant": variant,
        "campaign": campaign,
        "width": world["width"],
        "height": world["height"],
        "route": {
            "length": len(route) if route else 0,
            "start": list(route[0]) if route else None,
            "end": list(route[-1]) if route else None,
            "flowConfidence": flow.get("confidence"),
            "target": list(target) if target else None,
        },
        "spriteGroupCounts": {name: len(items) for name, items in groups.items()},
        "structureCompoundCount": len(compounds),
        "terrainDynamics": {
            "swapTileCount": terrain_dynamics.get("swapTileCount", 0),
            "breakableWalkableTileCount": terrain_dynamics.get("breakableWalkableTileCount", 0),
        },
        "subtileTacticalTerrain": {
            "contexts": subtile_contexts,
            "dryRouteCorridorWidth": corridor_width_metrics(dry_nav, dry_sub_path),
            "engineRouteCorridorWidth": corridor_width_metrics(engine_nav, engine_sub_path),
        },
        "mobilityMissionFlow": mobility_flow(flow, dry_nav, engine_nav, breakable_nav, mobility),
        "objectiveInteractionReachability": objective_interactions(groups, visual, dry_nav.tile_walkable_grid, flow),
        "civilianNpcDeliveryFlow": civilian_flow_details(flow, groups, dry_nav, engine_nav, breakable_nav, terrain_dynamics),
    }


def build_report(args) -> dict[str, Any]:
    campaign_index = tactics.load_campaign_index(REPO / "Run" / "Campaigns" / "Cannon Fodder.ofc")
    compound_maps = load_compound_maps(args.structure_compounds)
    maps = []
    skipped = []
    for path in sorted(args.data_dir.glob("mapm*.map")):
        try:
            item = audit_map(path, campaign_index, compound_maps)
        except Exception as exc:
            skipped.append({"map": path.name, "reason": str(exc)})
            continue
        if item:
            maps.append(item)
    return {
        "schema": 1,
        "scope": {
            "maps": rel(args.data_dir),
            "variants": list(DEFAULT_VARIANTS),
            "sources": [
                "Run/Data/Amiga/mapm*.map",
                "Run/Data/Amiga/mapm*.spt",
                "Run/Data/Amiga/*.hit",
                "Run/Data/Amiga/*.bht",
                "Run/Data/Amiga/*.swp",
                "Documentation/StructureCompoundAudit.json",
            ],
            "notes": [
                "Measurement-only advanced flow audit for replacement generator targets.",
                "Sub-tile measurements use HIT/BHT 8x8 subcells.",
                "Objective interaction reachability is a mined proxy: firing-position, support-pickup, vehicle, helicopter, and line-of-sight context, not a full combat simulator.",
            ],
        },
        "summary": {
            "section3CompletionTargets": {
                "3f": "subtileTacticalTerrainTargets",
                "3j": "mobilityMissionFlowTargets",
                "3m": "objectiveInteractionTargets",
                "3n": "civilianDeliveryTargets",
                "3h": "campaignProgressionTargets",
            },
            "subtileTacticalTerrainTargets": {
                "rangeDefinition": "targetRange is p25-p75; wideRange is p10-p90. Subcell fractions are over 8x8 HIT/BHT cells.",
                "byTerrainVariant": summarize_subtile(maps),
            },
            "mobilityMissionFlowTargets": {
                "rangeDefinition": "Mode counts are mined from mission-flow legs with separate dry, engine, breakable/lowering, vehicle/jump, and helicopter checks.",
                "byTerrainVariant": summarize_mobility(maps),
            },
            "objectiveInteractionTargets": {
                "rangeDefinition": "Interaction classes are inferred from reachable firing positions, support pickups, armed vehicles, armed helicopters, and objective sprite roles.",
                "byTerrainVariant": summarize_interactions(maps),
            },
            "civilianDeliveryTargets": {
                "rangeDefinition": "Civilian delivery targets separate player, civilian, home-door, enemy pressure, and breakable/lowering route context.",
                "overall": summarize_civilians(maps),
            },
            "campaignProgressionTargets": summarize_campaign_progression(maps),
        },
        "maps": maps,
        "skipped": skipped,
    }


def stat_range(stat: dict[str, Any] | None, digits: int = 0) -> str:
    if not stat or stat.get("n", 0) == 0:
        return "n/a"
    p25, p75 = stat.get("targetRange", [None, None])
    if p25 is None or p75 is None:
        return "n/a"
    return f"{p25:.{digits}f}-{p75:.{digits}f}"


def stat_range_with_wide(stat: dict[str, Any] | None, digits: int = 0) -> str:
    if not stat or stat.get("n", 0) == 0:
        return "n/a"
    target = stat_range(stat, digits)
    p10, p90 = stat.get("wideRange", [None, None])
    max_value = stat.get("max")
    if p10 is None or p90 is None or max_value is None:
        return target
    return f"{target}; wide {p10:.{digits}f}-{p90:.{digits}f}; max {max_value:.{digits}f}"


def render_markdown(report: dict[str, Any]) -> str:
    summary = report["summary"]
    lines = [
        "# Advanced Original Map Flow Audit",
        "",
        "Measurement-only report closing the section 3 original-map mining tasks.",
        "",
        "## Section 3 Outputs",
        "",
        markdown_table([
            ["Task", "Report Section"],
            *[[task, section] for task, section in summary["section3CompletionTargets"].items()],
        ]),
        "",
        "## Sub-Tile Tactical Terrain",
        "",
    ]
    rows = [["Variant", "Maps", "Dry Route Width", "Engine Route Width", "Contexts"]]
    for variant, info in summary["subtileTacticalTerrainTargets"]["byTerrainVariant"].items():
        rows.append([
            variant,
            info["mapCount"],
            stat_range(info.get("routeCorridorWidthTiles"), 2),
            stat_range(info.get("engineOnlyCorridorWidthTiles"), 2),
            len(info.get("contexts", {})),
        ])
    lines.append(markdown_table(rows))

    lines.extend(["", "## Mobility Mission Flow", ""])
    rows = [["Variant", "Maps", "Required Modes", "Vehicle Access", "Heli Access", "Jump Ramps"]]
    for variant, info in summary["mobilityMissionFlowTargets"]["byTerrainVariant"].items():
        rows.append([
            variant,
            info["mapCount"],
            ", ".join(f"{k}:{v}" for k, v in info.get("requiredModeCounts", {}).items()) or "none",
            stat_range_with_wide(info.get("assetAccess", {}).get("reachableVehicleCount"), 1),
            stat_range_with_wide(info.get("assetAccess", {}).get("reachableHumanHelicopterCount"), 1),
            stat_range_with_wide(info.get("assetAccess", {}).get("jumpRampCount"), 1),
        ])
    lines.append(markdown_table(rows))

    lines.extend(["", "## Objective Interaction", ""])
    rows = [["Variant", "Maps", "Objectives", "Low Support", "Safe Fire Pos r6", "Classes"]]
    for variant, info in summary["objectiveInteractionTargets"]["byTerrainVariant"].items():
        rows.append([
            variant,
            info["mapCount"],
            stat_range(info.get("objectiveCount"), 1),
            stat_range(info.get("lowSupportObjectiveCount"), 1),
            stat_range(info.get("meanSafeFiringPositionsRadius6"), 1),
            ", ".join(f"{k}:{v}" for k, v in info.get("interactionClassCounts", {}).items()) or "none",
        ])
    lines.append(markdown_table(rows))

    civ = summary["civilianDeliveryTargets"]["overall"]
    lines.extend(["", "## Civilian/NPC Delivery", ""])
    lines.append(markdown_table([
        ["Maps", "Civilian Count", "Home Door Count", "Classes", "Map Names"],
        [
            civ.get("mapCount", 0),
            stat_range(civ.get("civilianCount"), 1),
            stat_range(civ.get("homeDoorCount"), 1),
            ", ".join(f"{k}:{v}" for k, v in civ.get("classificationCounts", {}).items()) or "none",
            ", ".join(civ.get("maps", [])) or "none",
        ],
    ]))

    lines.extend(["", "## Campaign Progression", ""])
    rows = [["Band", "Maps", "Route", "Enemies", "Support", "Compounds", "Objectives", "Modes"]]
    for band, info in summary["campaignProgressionTargets"]["bands"].items():
        rows.append([
            band,
            info["mapCount"],
            stat_range(info.get("routeLength"), 1),
            stat_range(info.get("enemyCount"), 1),
            stat_range(info.get("supportCount"), 1),
            stat_range(info.get("compoundCount"), 1),
            stat_range(info.get("objectiveCount"), 1),
            ", ".join(f"{k}:{v}" for k, v in info.get("requiredModeCounts", {}).items()) or "none",
        ])
    lines.append(markdown_table(rows))

    if report.get("skipped"):
        lines.extend(["", "## Skipped", ""])
        for item in report["skipped"]:
            lines.append(f"- {item['map']}: {item['reason']}")
    lines.append("")
    return "\n".join(lines)


def write_outputs(report: dict[str, Any], out_path: Path, markdown_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    markdown_path.write_text(render_markdown(report), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, default=REPO / "Run" / "Data" / "Amiga")
    parser.add_argument("--structure-compounds", type=Path, default=REPO / "Documentation" / "StructureCompoundAudit.json")
    parser.add_argument("--out", type=Path, default=REPO / "Documentation" / "AdvancedOriginalMapFlowAudit.json")
    parser.add_argument("--markdown", type=Path, default=REPO / "Documentation" / "AdvancedOriginalMapFlowAudit.md")
    args = parser.parse_args()
    report = build_report(args)
    write_outputs(report, args.out, args.markdown)
    print(f"audited {len(report['maps'])} maps")
    if report.get("skipped"):
        print(f"skipped {len(report['skipped'])} maps")
    print(f"wrote {args.out}")
    print(f"wrote {args.markdown}")
    return 0 if not report.get("skipped") else 1


if __name__ == "__main__":
    raise SystemExit(main())
