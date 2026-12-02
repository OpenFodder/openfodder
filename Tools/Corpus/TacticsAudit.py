"""CF1 retail jungle/ice tactics audit.

Reads Amiga `mapm*.map` plus matching `.spt` files and emits approximate
tactical metrics for original maps: route axis/length, objective and sprite
groups, chokepoint/cut clusters, lane estimate, side-path opportunities, and
pickup spacing. The map header's sub-tileset is used so jungle `junsub0` and
`junsub1` are classified and summarized separately. The tool is read-only
unless output paths are provided.

Scope is intentionally narrow: CF1 retail Amiga jungle/ice maps only.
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

# Make Tools/Lib importable regardless of CWD.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Lib"))

from cf1_loader import load_map, repo_root  # noqa: E402
from subtile_pathing import SubtileNavigator  # noqa: E402
from tile_classes import build_classifier  # noqa: E402
from tile_semantics import build_semantics  # noqa: E402


BIOME_SCOPE = {"jun", "ice"}
BLOCKING_CLASSES = {"water", "tree", "building", "cliff"}

SPRITE_GROUPS = {
    "players": {0},
    "enemies": {5, 36, 40, 42, 43, 44, 69, 80, 81, 82, 84, 85, 105, 106, 107, 108, 109, 110},
    "enemy_hazards": {54, 55, 56, 60, 91, 92},
    "pickups": {37, 38, 93, 94, 95, 96, 98},
    "vehicles": {63, 64, 65},
    "human_helicopters": {49, 50, 51, 52, 101, 102, 103, 104},
    "enemy_helicopters": {40, 42, 43, 44, 107},
    "structures": {15, 20, 25, 74, 75, 76, 88, 90, 100, 108, 109, 110},
    "hostages": {72},
    "extraction": {73},
    "civilians": {61, 62, 70, 71, 83},
    "decor": {13, 14, 16, 17, 24, 27, 60, 66, 67, 68},
    "callpads": {99},
    "helpers": {4, 21, 22, 23, 35, 39, 41, 53, 57},
}

DESTROY_BUILDING_OBJECTIVE_TYPES = {20, 25, 88, 100, 108, 109, 110}
CIVILIAN_HOME_TYPES = {74, 75, 76, 90}
ENEMY_GOAL_TYPES = {5, 36, 40, 42, 43, 44, 69, 80, 81, 82, 84, 85, 105, 106, 107, 108, 109, 110}
HUMAN_HELICOPTER_TYPES = {49, 50, 51, 52, 101, 102, 103, 104}
HUMAN_VEHICLE_TYPES = {63, 64, 65}
HUMAN_TANK_TYPES = {65}
ENEMY_VEHICLE_TYPES = {69, 80, 81, 82}
ENEMY_TURRET_TYPES = {84, 85, 105}
ENEMY_HELICOPTER_TYPES = {40, 42, 43, 44, 107}
PICKUP_TYPES = {37, 38, 93, 94, 95, 96, 98}
HAZARD_TYPES = {54, 55, 56, 60, 91, 92}

SPRITE_ROLE_GROUPS = {
    "players": {0},
    "mobile_enemies": {5, 36, 106},
    "enemy_turrets": ENEMY_TURRET_TYPES,
    "enemy_vehicles": ENEMY_VEHICLE_TYPES,
    "enemy_helicopters": ENEMY_HELICOPTER_TYPES,
    "human_vehicles": HUMAN_VEHICLE_TYPES,
    "human_tanks": HUMAN_TANK_TYPES,
    "human_helicopters": HUMAN_HELICOPTER_TYPES,
    "objective_doors": DESTROY_BUILDING_OBJECTIVE_TYPES,
    "building_roofs": {15},
    "civilian_doors": CIVILIAN_HOME_TYPES,
    "hostages": {72},
    "extraction": {73},
    "civilians": {61, 62, 70, 71, 83},
    "pickups": PICKUP_TYPES,
    "hazards": HAZARD_TYPES,
    "callpads": {99},
    "decor": {13, 14, 16, 17, 24, 27, 66, 67, 68},
    "helpers": {4, 21, 22, 23, 35, 39, 41, 53, 57},
}

SPRITE_NAMES = {
    0: "Player",
    5: "Enemy",
    13: "Shrub",
    14: "Tree",
    15: "BuildingRoof",
    20: "BuildingDoor",
    24: "GroundHole",
    25: "BuildingDoor_Hut",
    36: "Enemy_Rocket",
    37: "GrenadeBox",
    38: "RocketBox",
    39: "Building_Explosion",
    40: "Helicopter_Grenade_Enemy",
    41: "Flashing_Light",
    42: "Helicopter_Unarmed_Enemy",
    43: "Helicopter_Missile_Enemy",
    44: "Helicopter_Homing_Enemy",
    45: "Missile",
    46: "MissileHoming",
    47: "Sparks",
    48: "FireTrail",
    49: "Helicopter_Grenade_Human",
    50: "Helicopter_Unarmed_Human",
    51: "Helicopter_Missile_Human",
    52: "Helicopter_Homing_Human",
    53: "Helicopter_PropCrash",
    54: "Mine",
    55: "Mine_SlideTrigger",
    56: "Spike",
    57: "Smoke",
    60: "BoilingPot",
    61: "Civilian",
    62: "Civilian_Fast",
    63: "Skidu_Human",
    64: "VehicleGun_Human",
    65: "Tank_Human",
    66: "Bird_Left_CameraRespawn",
    67: "Bird_Right_CameraRespawn",
    68: "Seal",
    69: "Tank_Enemy",
    70: "Civilian_Spear",
    71: "Civilian_Spear_Projectile",
    72: "Hostage",
    73: "Hostage_Rescue_Tent",
    74: "Door_Civilian",
    75: "Door_Civilian_Fast",
    76: "Door_Civilian_Spear",
    77: "Cannon",
    78: "Turret_TerrainImpactMissile_Human",
    79: "Turret_StandardMissile_Human",
    80: "VehicleNoGun_Enemy",
    81: "VehicleGun_Enemy",
    82: "Vehicle_Unk_Enemy",
    83: "Civilian_Invisible",
    84: "Turret_TerrainImpactMissile_Enemy",
    85: "Turret_StandardMissile_Enemy",
    91: "Seal_Mine",
    92: "Spider_Mine",
    88: "BunkerDoor_HeavyExplosionOnly",
    90: "Door_Civilian_Rescue",
    93: "Bonus_RankToGeneral",
    94: "Bonus_Rockets",
    95: "Bonus_Armour",
    96: "Bonus_RankHomingInvin_SquadLeader",
    98: "Bonus_RankHomingInvin_Squad",
    99: "Helicopter_CallPad",
    100: "BunkerDoor_ReinforcedHeavyExplosionOnly",
    101: "Helicopter_Grenade_Human_Called",
    102: "Helicopter_Unarmed_Human_Called",
    103: "Helicopter_Missile_Human_Called",
    104: "Helicopter_Homing_Human_Called",
    105: "Turret_HomingMissile_Enemy",
    106: "Enemy_Leader",
    107: "Helicopter_Homing_Enemy_Called",
    108: "Computer_1",
    109: "Computer_2",
    110: "Computer_3",
}


def point_key(point: tuple[int, int]) -> str:
    return f"{point[0]},{point[1]}"


def distance(left: tuple[int, int], right: tuple[int, int]) -> float:
    dx = left[0] - right[0]
    dy = left[1] - right[1]
    return math.sqrt((dx * dx) + (dy * dy))


def neighbours(point: tuple[int, int], width: int, height: int) -> Iterable[tuple[int, int]]:
    x, y = point
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        nx, ny = x + dx, y + dy
        if 0 <= nx < width and 0 <= ny < height:
            yield nx, ny


def load_campaign_index(path: Path) -> dict[str, dict]:
    if not path.is_file():
        return {}

    data = json.loads(path.read_text(encoding="utf-8"))
    out: dict[str, dict] = {}
    for mission_index, mission in enumerate(data.get("Missions", []), start=1):
        for phase_index, phase in enumerate(mission.get("Phases", []), start=1):
            name = str(phase.get("MapName", "")).lower()
            if not name:
                continue
            out[name] = {
                "missionIndex": mission_index,
                "phaseIndex": phase_index,
                "missionName": mission.get("Name", ""),
                "phaseName": phase.get("Name", ""),
                "objectives": phase.get("Objectives", []),
                "aggression": phase.get("Aggression", []),
            }
    return out


def parse_spt(path: Path, width: int, height: int) -> list[dict]:
    if not path.is_file():
        return []

    data = path.read_bytes()
    records: list[dict] = []
    for off in range(0, len(data) - 9, 10):
        raw = [int.from_bytes(data[off + i:off + i + 2], "big", signed=True) for i in range(0, 10, 2)]
        # CF1 stores sprite X 16 pixels left of the runtime position; the
        # engine loader restores it with +0x10 in cOriginalMap::loadCF1Spt.
        pixel_x = raw[2] + 0x10
        pixel_y = raw[3]
        sprite_type = raw[4]
        if pixel_x == 0 and pixel_y == 0 and sprite_type == 0:
            continue
        tile_x = pixel_x // 16
        tile_y = pixel_y // 16
        if tile_x < 0 or tile_y < 0 or tile_x >= width or tile_y >= height:
            continue
        records.append({
            "type": sprite_type,
            "name": SPRITE_NAMES.get(sprite_type, f"type_{sprite_type}"),
            "pixel": [pixel_x, pixel_y],
            "tile": [tile_x, tile_y],
            "raw": raw,
        })
    return records


def classify_sprites(records: list[dict]) -> tuple[dict[str, list[dict]], dict[str, int]]:
    groups = {name: [] for name in SPRITE_GROUPS}
    groups["other"] = []
    type_counts: Counter[int] = Counter()

    for record in records:
        sprite_type = int(record["type"])
        type_counts[sprite_type] += 1
        matched = False
        for group_name, sprite_types in SPRITE_GROUPS.items():
            if sprite_type in sprite_types:
                groups[group_name].append(record)
                matched = True
        if not matched:
            groups["other"].append(record)

    readable_counts = {
        f"{SPRITE_NAMES.get(sprite_type, f'type_{sprite_type}')}({sprite_type})": count
        for sprite_type, count in sorted(type_counts.items())
    }
    return groups, readable_counts


def classify_sprite_roles(records: list[dict]) -> tuple[dict[str, list[dict]], dict[str, int]]:
    roles = {name: [] for name in SPRITE_ROLE_GROUPS}
    roles["unclassified"] = []
    for record in records:
        sprite_type = int(record["type"])
        matched = False
        for role_name, sprite_types in SPRITE_ROLE_GROUPS.items():
            if sprite_type in sprite_types:
                roles[role_name].append(record)
                matched = True
        if not matched:
            roles["unclassified"].append(record)
    return roles, {name: len(items) for name, items in roles.items() if items}


def records_with_types(records: list[dict], sprite_types: set[int]) -> list[dict]:
    return [record for record in records if int(record["type"]) in sprite_types]


def destroy_building_records(records: list[dict]) -> list[dict]:
    return records_with_types(records, DESTROY_BUILDING_OBJECTIVE_TYPES)


def civilian_home_records(records: list[dict]) -> list[dict]:
    return records_with_types(records, CIVILIAN_HOME_TYPES)


def enemy_goal_records(records: list[dict]) -> list[dict]:
    return records_with_types(records, ENEMY_GOAL_TYPES)


def class_grid(world: dict, classifier) -> list[list[str]]:
    return [[classifier(tile & 0x1FF) for tile in row] for row in world["tiles"]]


def walkable_grid(grid: list[list[str]]) -> list[list[bool]]:
    return [[cell not in BLOCKING_CLASSES for cell in row] for row in grid]


def terrain_coverage(grid: list[list[str]]) -> dict[str, float]:
    counts: Counter[str] = Counter()
    for row in grid:
        counts.update(row)
    total = sum(counts.values()) or 1
    return {key: counts[key] / total for key in sorted(counts)}


def centroid(points: list[tuple[int, int]]) -> tuple[int, int] | None:
    if not points:
        return None
    x = round(sum(p[0] for p in points) / len(points))
    y = round(sum(p[1] for p in points) / len(points))
    return int(x), int(y)


def nearest_walkable(walkable: list[list[bool]], point: tuple[int, int] | None) -> tuple[int, int] | None:
    height = len(walkable)
    width = len(walkable[0]) if height else 0
    if not point or not width or not height:
        return None

    px = max(0, min(width - 1, int(point[0])))
    py = max(0, min(height - 1, int(point[1])))
    if walkable[py][px]:
        return px, py

    best = None
    best_dist = None
    for y in range(height):
        for x in range(width):
            if not walkable[y][x]:
                continue
            d = ((x - px) * (x - px)) + ((y - py) * (y - py))
            if best_dist is None or d < best_dist:
                best_dist = d
                best = (x, y)
    return best


def shortest_path(
    walkable: list[list[bool]],
    start: tuple[int, int] | None,
    end: tuple[int, int] | None,
    blocked: set[tuple[int, int]] | None = None,
) -> list[tuple[int, int]] | None:
    if not start or not end:
        return None
    height = len(walkable)
    width = len(walkable[0]) if height else 0
    if not width or not height:
        return None
    if not (0 <= start[0] < width and 0 <= start[1] < height):
        return None
    if not (0 <= end[0] < width and 0 <= end[1] < height):
        return None
    if not walkable[start[1]][start[0]] or not walkable[end[1]][end[0]]:
        return None

    blocked = blocked or set()
    queue: deque[tuple[int, int]] = deque([start])
    came_from: dict[tuple[int, int], tuple[int, int] | None] = {start: None}

    while queue:
        current = queue.popleft()
        if current == end:
            path = []
            while current is not None:
                path.append(current)
                current = came_from[current]
            path.reverse()
            return path

        for nx, ny in neighbours(current, width, height):
            nxt = (nx, ny)
            if nxt in came_from or nxt in blocked:
                continue
            if not walkable[ny][nx]:
                continue
            came_from[nxt] = current
            queue.append(nxt)

    return None


def route_axis(start: tuple[int, int] | None, end: tuple[int, int] | None) -> str:
    if not start or not end:
        return "unknown"
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    adx = abs(dx)
    ady = abs(dy)
    if adx > ady * 1.25:
        return "west_to_east" if dx >= 0 else "east_to_west"
    if ady > adx * 1.25:
        return "north_to_south" if dy >= 0 else "south_to_north"
    vertical = "south" if dy >= 0 else "north"
    horizontal = "east" if dx >= 0 else "west"
    return f"{vertical}_{horizontal}_diagonal"


def group_adjacent(cells: set[tuple[int, int]], width: int, height: int) -> list[dict]:
    groups = []
    remaining = set(cells)
    while remaining:
        start = remaining.pop()
        stack = [start]
        component = [start]
        while stack:
            current = stack.pop()
            for nxt in neighbours(current, width, height):
                if nxt not in remaining:
                    continue
                remaining.remove(nxt)
                stack.append(nxt)
                component.append(nxt)
        xs = [p[0] for p in component]
        ys = [p[1] for p in component]
        groups.append({
            "size": len(component),
            "center": [round(sum(xs) / len(xs), 2), round(sum(ys) / len(ys), 2)],
            "bounds": [min(xs), min(ys), max(xs), max(ys)],
        })
    groups.sort(key=lambda item: (-item["size"], item["bounds"]))
    return groups


def cut_clusters(
    walkable: list[list[bool]],
    start: tuple[int, int] | None,
    end: tuple[int, int] | None,
    path: list[tuple[int, int]] | None,
    pathfinder=None,
) -> list[dict]:
    if not start or not end or not path:
        return []
    height = len(walkable)
    width = len(walkable[0]) if height else 0
    cut_cells: set[tuple[int, int]] = set()
    route = pathfinder.shortest_path if pathfinder else lambda a, b, blocked=None: shortest_path(walkable, a, b, blocked)
    for cell in path[1:-1]:
        if route(start, end, {cell}) is None:
            cut_cells.add(cell)
    return group_adjacent(cut_cells, width, height)


def soft_chokepoint_clusters(
    walkable: list[list[bool]],
    path: list[tuple[int, int]] | None,
    hard_cells: set[tuple[int, int]],
) -> list[dict]:
    if not path:
        return []
    height = len(walkable)
    width = len(walkable[0]) if height else 0
    soft: set[tuple[int, int]] = set()
    for cell in path[1:-1]:
        if cell in hard_cells:
            continue
        open_neighbours = sum(1 for nx, ny in neighbours(cell, width, height) if walkable[ny][nx])
        blocked_neighbours = 4 - open_neighbours
        if open_neighbours <= 2 or blocked_neighbours >= 2:
            soft.add(cell)
    return group_adjacent(soft, width, height)


def lane_estimate(
    walkable: list[list[bool]],
    start: tuple[int, int] | None,
    end: tuple[int, int] | None,
    max_lanes: int = 4,
    pathfinder=None,
) -> int:
    blocked: set[tuple[int, int]] = set()
    lanes = 0
    route = pathfinder.shortest_path if pathfinder else lambda a, b, blocked=None: shortest_path(walkable, a, b, blocked)
    while lanes < max_lanes:
        path = route(start, end, blocked)
        if not path:
            break
        lanes += 1
        for cell in path[1:-1]:
            blocked.add(cell)
    return lanes


def side_path_opportunities(
    walkable: list[list[bool]],
    path: list[tuple[int, int]] | None,
    min_size: int = 8,
) -> list[dict]:
    if not path:
        return []
    height = len(walkable)
    width = len(walkable[0]) if height else 0
    route = set(path)
    visited = set(route)
    opportunities = []

    for route_index, cell in enumerate(path):
        for seed in neighbours(cell, width, height):
            if seed in visited:
                continue
            if not walkable[seed[1]][seed[0]]:
                visited.add(seed)
                continue

            queue: deque[tuple[int, int]] = deque([seed])
            visited.add(seed)
            component = []
            entries: set[tuple[int, int]] = set()
            max_depth = 0
            depth = {seed: 1}

            while queue:
                current = queue.popleft()
                component.append(current)
                max_depth = max(max_depth, depth[current])
                for nxt in neighbours(current, width, height):
                    if nxt in route:
                        entries.add(nxt)
                        continue
                    if nxt in visited:
                        continue
                    visited.add(nxt)
                    if not walkable[nxt[1]][nxt[0]]:
                        continue
                    depth[nxt] = depth[current] + 1
                    queue.append(nxt)

            if len(component) >= min_size and 1 <= len(entries) <= 3:
                opportunities.append({
                    "entry": [cell[0], cell[1]],
                    "routeIndex": route_index,
                    "size": len(component),
                    "entryCount": len(entries),
                    "depth": max_depth,
                })

    opportunities.sort(key=lambda item: (-item["depth"], -item["size"]))
    return opportunities


def pickup_spacing(
    pickups: list[dict],
    path: list[tuple[int, int]] | None,
) -> dict:
    if not path:
        return {
            "count": len(pickups),
            "onRouteOrNearRoute": 0,
            "offRoute": len(pickups),
            "averageGap": 0,
            "minGap": 0,
            "maxGap": 0,
            "positions": [],
        }

    positions = []
    for pickup in pickups:
        px, py = pickup["tile"]
        best_index = 0
        best_distance = None
        for index, cell in enumerate(path):
            d = distance((px, py), cell)
            if best_distance is None or d < best_distance:
                best_distance = d
                best_index = index
        positions.append({
            "type": pickup["name"],
            "tile": pickup["tile"],
            "nearestRouteIndex": best_index,
            "nearestRouteDistance": round(best_distance or 0, 2),
        })

    positions.sort(key=lambda item: item["nearestRouteIndex"])
    gaps = [
        positions[index]["nearestRouteIndex"] - positions[index - 1]["nearestRouteIndex"]
        for index in range(1, len(positions))
    ]
    on_route = sum(1 for item in positions if item["nearestRouteDistance"] <= 5)

    return {
        "count": len(pickups),
        "onRouteOrNearRoute": on_route,
        "offRoute": len(pickups) - on_route,
        "averageGap": round(statistics.fmean(gaps), 2) if gaps else 0,
        "minGap": min(gaps) if gaps else 0,
        "maxGap": max(gaps) if gaps else 0,
        "positions": positions,
    }


def objective_candidates(groups: dict[str, list[dict]], campaign: dict) -> list[dict]:
    objectives = set(campaign.get("objectives", []))
    candidates: list[dict] = []

    if "DESTROY ENEMY BUILDINGS" in objectives:
        candidates.extend(destroy_building_records(groups["structures"]))
    if "RESCUE HOSTAGES" in objectives or "RESCUE HOSTAGE" in objectives:
        candidates.extend(groups["hostages"])
        candidates.extend(groups["extraction"])
    if "GET CIVILIAN HOME" in objectives:
        candidates.extend(groups["civilians"])
        candidates.extend(civilian_home_records(groups["structures"]))

    candidates.extend(enemy_goal_records(groups["enemies"]))
    if not candidates:
        candidates.extend(destroy_building_records(groups["structures"]))
        candidates.extend(groups["hostages"])
        candidates.extend(groups["civilians"])
    return candidates


def pick_route_target(
    walkable: list[list[bool]],
    start: tuple[int, int] | None,
    candidates: list[dict],
    pathfinder=None,
) -> tuple[tuple[int, int] | None, list[tuple[int, int]] | None, str]:
    if not start:
        return None, None, "none"
    if pathfinder:
        nearest = pathfinder.nearest_walkable
        route = pathfinder.shortest_path
    else:
        nearest = lambda point: nearest_walkable(walkable, point)
        route = lambda a, b, blocked=None: shortest_path(walkable, a, b, blocked)

    best_target = None
    best_path = None
    best_label = "none"
    for candidate in candidates:
        point = nearest(tuple(candidate["tile"]))
        path = route(start, point)
        if not point or not path:
            continue
        if best_path is None or len(path) > len(best_path):
            best_target = point
            best_path = path
            best_label = candidate["name"]

    if best_target:
        return best_target, best_path, best_label

    fallback = nearest(centroid([tuple(item["tile"]) for item in candidates]))
    return fallback, route(start, fallback), "centroid_fallback"


def summarize_biome(maps: list[dict]) -> dict:
    if not maps:
        return {"n": 0}

    def mean(key: str) -> float:
        values = [m["tactics"].get(key, 0) for m in maps]
        return round(statistics.fmean(values), 3) if values else 0

    coverage_keys = sorted({key for m in maps for key in m["terrainCoverage"].keys()})
    coverage = {}
    for key in coverage_keys:
        coverage[key] = round(statistics.fmean(m["terrainCoverage"].get(key, 0) for m in maps), 4)

    return {
        "n": len(maps),
        "meanRouteLength": mean("routeLength"),
        "meanHardChokepoints": mean("hardChokepointCount"),
        "meanSoftChokepoints": mean("softChokepointCount"),
        "meanLaneEstimate": mean("laneEstimate"),
        "meanSidePaths": mean("sidePathOpportunityCount"),
        "meanPickupCount": round(statistics.fmean(m["pickupSpacing"]["count"] for m in maps), 3),
        "terrainCoverageMean": coverage,
    }


def summarize_variant(maps: list[dict]) -> dict:
    out: dict[str, dict] = {}
    variants = sorted({item["terrainVariant"] for item in maps})
    for variant in variants:
        out[variant] = summarize_biome([item for item in maps if item["terrainVariant"] == variant])
    return out


def audit_map(path: Path, campaign_index: dict[str, dict]) -> dict | None:
    world = load_map(path)
    if not world or world["prefix"] not in BIOME_SCOPE:
        return None

    sub_variant = world.get("sub_variant") or "sub0"
    terrain_variant = f"{world['prefix']}_{sub_variant}"
    classifier = build_classifier(world["prefix"], sub_variant)
    grid = class_grid(world, classifier)
    semantics = build_semantics(world["prefix"], sub_variant)
    navigator = SubtileNavigator.from_mode(world, semantics, "dry")
    walkable = navigator.tile_walkable_grid
    records = parse_spt(path.with_suffix(".spt"), world["width"], world["height"])
    groups, type_counts = classify_sprites(records)
    roles, role_counts = classify_sprite_roles(records)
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
    lanes = lane_estimate(walkable, start, target)
    side_paths = side_path_opportunities(walkable, route)
    spacing = pickup_spacing(groups["pickups"], route)

    return {
        "map": path.name,
        "prefix": world["prefix"],
        "biome": world["biome"],
        "base": world.get("base", ""),
        "sub": world.get("sub", ""),
        "subVariant": sub_variant,
        "terrainVariant": terrain_variant,
        "width": world["width"],
        "height": world["height"],
        "campaign": campaign,
        "terrainCoverage": terrain_coverage(grid),
        "spriteCounts": type_counts,
        "spriteGroups": {name: len(items) for name, items in groups.items()},
        "spriteRoles": role_counts,
        "keyPoints": {
            "start": list(start) if start else None,
            "routeTarget": list(target) if target else None,
            "routeTargetKind": target_label,
            "players": [record["tile"] for record in groups["players"]],
            "objectives": [record["tile"] for record in candidates],
            "structures": [record["tile"] for record in groups["structures"]],
            "enemies": [record["tile"] for record in groups["enemies"]],
            "pickups": [record["tile"] for record in groups["pickups"]],
            "hostages": [record["tile"] for record in groups["hostages"]],
            "extraction": [record["tile"] for record in groups["extraction"]],
            "vehicles": [record["tile"] for record in groups["vehicles"]],
        },
        "tactics": {
            "routePathing": "hit_bht_subcell_dry_4way_collapsed_to_tiles",
            "routeAxis": route_axis(start, target),
            "routeLength": len(route) if route else 0,
            "hardChokepointCount": len(hard),
            "hardChokepoints": hard[:16],
            "softChokepointCount": len(soft),
            "softChokepoints": soft[:16],
            "laneEstimate": lanes,
            "sidePathOpportunityCount": len(side_paths),
            "sidePathOpportunities": side_paths[:16],
        },
        "pickupSpacing": spacing,
        "notes": [
            "Route pathing uses HIT/BHT sub-tile dry-route terrain and collapses successful paths to map tiles.",
            "Chokepoints are tile-graph approximations; engine sprite collision is not simulated.",
        ],
    }


def build_audit(data_dir: Path) -> dict:
    campaign_index = load_campaign_index(repo_root() / "Run" / "Campaigns" / "Cannon Fodder.ofc")
    maps = []
    skipped = []
    for path in sorted(data_dir.glob("mapm*.map")):
        try:
            result = audit_map(path, campaign_index)
        except Exception as exc:  # keep corpus scan moving and report the bad file
            skipped.append({"map": path.name, "reason": str(exc)})
            continue
        if result is None:
            skipped.append({"map": path.name, "reason": "out_of_scope_or_unreadable"})
            continue
        maps.append(result)

    by_biome = {
        prefix: summarize_biome([m for m in maps if m["prefix"] == prefix])
        for prefix in sorted(BIOME_SCOPE)
    }
    by_variant = summarize_variant(maps)

    return {
        "schema": 1,
        "scope": {
            "maps": "Run/Data/Amiga/mapm*.map",
            "biomes": sorted(BIOME_SCOPE),
            "ignoredBiomes": ["des", "int", "mar"],
            "tileSource": [
                "Documentation/TileGroups.json",
                "Run/Scripts/MapGen/Terrain/Smoothing/Data/JungleTileEdges.js",
                "Run/Scripts/MapGen/Terrain/Smoothing/Data/IceTileEdges.js",
            ],
        },
        "summary": {
            "totalMaps": len(maps),
            "byBiome": by_biome,
            "byTerrainVariant": by_variant,
            "skipped": skipped,
        },
        "maps": maps,
    }


def markdown_table(rows: list[list[object]]) -> str:
    if not rows:
        return ""
    header = rows[0]
    out = ["| " + " | ".join(str(cell) for cell in header) + " |"]
    out.append("| " + " | ".join("---" for _ in header) + " |")
    for row in rows[1:]:
        out.append("| " + " | ".join(str(cell) for cell in row) + " |")
    return "\n".join(out)


def render_markdown(audit: dict) -> str:
    lines = [
        "# Random Map Generator Tactics Audit",
        "",
        "Scope: CF1 retail Amiga `mapm*.map`, jungle and ice only. Desert, moors, and interior maps are skipped.",
        "",
        "Route pathing uses HIT/BHT sub-tile dry-route terrain collapsed back to map tiles. Chokepoints remain tile-graph approximations and runtime sprite collision is not simulated.",
        "",
        "## Summary",
        "",
    ]

    summary_rows = [["Biome", "Maps", "Route Len", "Hard Chokes", "Soft Chokes", "Lanes", "Side Paths", "Pickups"]]
    for biome, info in sorted(audit["summary"]["byBiome"].items()):
        summary_rows.append([
            biome,
            info.get("n", 0),
            info.get("meanRouteLength", 0),
            info.get("meanHardChokepoints", 0),
            info.get("meanSoftChokepoints", 0),
            info.get("meanLaneEstimate", 0),
            info.get("meanSidePaths", 0),
            info.get("meanPickupCount", 0),
        ])
    lines.append(markdown_table(summary_rows))

    lines.extend(["", "## Terrain Variants", ""])
    variant_rows = [["Variant", "Maps", "Route Len", "Hard Chokes", "Soft Chokes", "Lanes", "Side Paths", "Pickups"]]
    for variant, info in sorted(audit["summary"].get("byTerrainVariant", {}).items()):
        variant_rows.append([
            variant,
            info.get("n", 0),
            info.get("meanRouteLength", 0),
            info.get("meanHardChokepoints", 0),
            info.get("meanSoftChokepoints", 0),
            info.get("meanLaneEstimate", 0),
            info.get("meanSidePaths", 0),
            info.get("meanPickupCount", 0),
        ])
    lines.append(markdown_table(variant_rows))

    lines.extend(["", "## Map Atlas", ""])
    atlas_rows = [["Map", "Variant", "Size", "Objective", "Axis", "Route", "Hard", "Soft", "Lanes", "Side", "Pickup Spacing"]]
    for item in audit["maps"]:
        campaign = item.get("campaign", {})
        objectives = ", ".join(campaign.get("objectives", [])) or "unknown"
        spacing = item["pickupSpacing"]
        atlas_rows.append([
            item["map"],
            item["terrainVariant"],
            f"{item['width']}x{item['height']}",
            objectives,
            item["tactics"]["routeAxis"],
            item["tactics"]["routeLength"],
            item["tactics"]["hardChokepointCount"],
            item["tactics"]["softChokepointCount"],
            item["tactics"]["laneEstimate"],
            item["tactics"]["sidePathOpportunityCount"],
            f"{spacing['count']} pickups, gap avg {spacing['averageGap']}",
        ])
    lines.append(markdown_table(atlas_rows))

    lines.extend(["", "## Per-Map Key Points", ""])
    for item in audit["maps"]:
        campaign = item.get("campaign", {})
        points = item["keyPoints"]
        lines.extend([
            f"### {item['map']} ({item['terrainVariant']}, {item['width']}x{item['height']})",
            "",
            f"- Mission: {campaign.get('missionName', 'unknown')} / {campaign.get('phaseName', 'unknown')}",
            f"- Tilesets: {item.get('base', '')} / {item.get('sub', '')}",
            f"- Objectives: {', '.join(campaign.get('objectives', [])) or 'unknown'}",
            f"- Start: {points['start']}; route target: {points['routeTarget']} ({points['routeTargetKind']})",
            f"- Counts: players {len(points['players'])}, objectives {len(points['objectives'])}, enemies {len(points['enemies'])}, structures {len(points['structures'])}, pickups {len(points['pickups'])}, vehicles {len(points['vehicles'])}",
            f"- Flow: axis {item['tactics']['routeAxis']}, route length {item['tactics']['routeLength']}, hard chokepoints {item['tactics']['hardChokepointCount']}, soft chokepoints {item['tactics']['softChokepointCount']}, lane estimate {item['tactics']['laneEstimate']}, side paths {item['tactics']['sidePathOpportunityCount']}",
            "",
        ])

    skipped = audit["summary"].get("skipped", [])
    if skipped:
        lines.extend(["## Skipped", ""])
        for item in skipped:
            lines.append(f"- {item['map']}: {item['reason']}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def write_outputs(audit: dict, out_path: Path | None, markdown_path: Path | None) -> None:
    if out_path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")
    if markdown_path:
        markdown_path.parent.mkdir(parents=True, exist_ok=True)
        markdown_path.write_text(render_markdown(audit), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--build", action="store_true",
                        help="Build the in-scope jungle/ice tactics audit")
    parser.add_argument("--data-dir", type=Path,
                        help="Override data directory (default: Run/Data/Amiga)")
    parser.add_argument("--out", type=Path,
                        help="Write JSON audit output")
    parser.add_argument("--markdown", type=Path,
                        help="Write Markdown audit output")
    args = parser.parse_args()

    if not args.build:
        parser.print_help()
        return 0

    data_dir = args.data_dir or repo_root() / "Run" / "Data" / "Amiga"
    audit = build_audit(data_dir)
    write_outputs(audit, args.out, args.markdown)

    print(f"audited {audit['summary']['totalMaps']} jungle/ice maps")
    for biome, info in sorted(audit["summary"]["byBiome"].items()):
        print(
            f"  {biome}: n={info.get('n', 0)} "
            f"route={info.get('meanRouteLength', 0)} "
            f"lanes={info.get('meanLaneEstimate', 0)} "
            f"hard={info.get('meanHardChokepoints', 0)} "
            f"soft={info.get('meanSoftChokepoints', 0)}"
        )
    for variant, info in sorted(audit["summary"].get("byTerrainVariant", {}).items()):
        print(
            f"  {variant}: n={info.get('n', 0)} "
            f"route={info.get('meanRouteLength', 0)} "
            f"lanes={info.get('meanLaneEstimate', 0)} "
            f"hard={info.get('meanHardChokepoints', 0)} "
            f"soft={info.get('meanSoftChokepoints', 0)}"
        )
    if args.out:
        print(f"wrote {args.out}")
    if args.markdown:
        print(f"wrote {args.markdown}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
