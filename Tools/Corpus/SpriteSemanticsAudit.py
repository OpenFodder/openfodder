"""Audit CF1 SPT raw fields and sprite role placement targets.

This report turns the existing broad sprite-role counts into generator-facing
placement data: raw SPT field meaning, role densities, clustering, and offsets
between tactical roles such as objective doors, enemies, turrets, pickups,
hostages, extraction, and vehicles.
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

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Lib"))

from cf1_loader import load_map, repo_root  # noqa: E402

import TacticsAudit as tactics  # noqa: E402


REPO = repo_root()
DEFAULT_VARIANTS = ("jun_sub0", "jun_sub1", "ice_sub0")
CLUSTER_DISTANCE_TILES = 6.0
IMPORTANT_ROLES = (
    "players",
    "mobile_enemies",
    "enemy_turrets",
    "enemy_vehicles",
    "enemy_helicopters",
    "human_vehicles",
    "human_tanks",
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
)
ANCHOR_ROLES = ("players", "objective_doors", "building_roofs", "civilian_doors", "structures", "extraction")
PAIR_OFFSET_GROUPS = (
    ("objective_doors", "mobile_enemies"),
    ("objective_doors", "enemy_turrets"),
    ("objective_doors", "pickups"),
    ("objective_doors", "building_roofs"),
    ("objective_doors", "human_vehicles"),
    ("objective_doors", "human_helicopters"),
    ("players", "pickups"),
    ("players", "mobile_enemies"),
    ("extraction", "hostages"),
    ("civilian_doors", "civilians"),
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
            "p25": None,
            "median": None,
            "p75": None,
            "max": None,
            "mean": None,
            "targetRange": [None, None],
        }
    p25 = percentile(cleaned, 25)
    median = percentile(cleaned, 50)
    p75 = percentile(cleaned, 75)
    return {
        "n": len(cleaned),
        "min": r(min(cleaned), digits),
        "p25": r(p25, digits),
        "median": r(median, digits),
        "p75": r(p75, digits),
        "max": r(max(cleaned), digits),
        "mean": r(statistics.fmean(cleaned), digits),
        "targetRange": [r(p25, digits), r(p75, digits)],
    }


def markdown_table(rows: list[list[object]]) -> str:
    if not rows:
        return ""
    lines = ["| " + " | ".join(str(item) for item in rows[0]) + " |"]
    lines.append("| " + " | ".join("---" for _ in rows[0]) + " |")
    for row in rows[1:]:
        lines.append("| " + " | ".join(str(item) for item in row) + " |")
    return "\n".join(lines)


def terrain_variant(world: dict) -> str:
    return f"{world['prefix']}_{world.get('sub_variant') or 'sub0'}"


def distance(left: tuple[float, float], right: tuple[float, float]) -> float:
    return math.sqrt((left[0] - right[0]) ** 2 + (left[1] - right[1]) ** 2)


def point(record: dict[str, Any]) -> tuple[int, int]:
    return int(record["tile"][0]), int(record["tile"][1])


def raw_spt_records(path: Path, width: int, height: int) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    data = path.read_bytes()
    records = []
    for index, off in enumerate(range(0, len(data) - 9, 10)):
        words_signed = [int.from_bytes(data[off + i:off + i + 2], "big", signed=True) for i in range(0, 10, 2)]
        words_unsigned = [int.from_bytes(data[off + i:off + i + 2], "big", signed=False) for i in range(0, 10, 2)]
        pixel_x = words_signed[2] + 0x10
        pixel_y = words_signed[3]
        tile_x = pixel_x // 16
        tile_y = pixel_y // 16
        sprite_type = words_signed[4]
        active = not (pixel_x == 0 and pixel_y == 0 and sprite_type == 0)
        in_bounds = 0 <= tile_x < width and 0 <= tile_y < height
        records.append({
            "index": index,
            "offset": off,
            "raw": words_signed,
            "rawUnsigned": words_unsigned,
            "word0": words_signed[0],
            "word1": words_signed[1],
            "storedX": words_signed[2],
            "runtimeX": pixel_x,
            "runtimeY": pixel_y,
            "spriteType": sprite_type,
            "spriteName": tactics.SPRITE_NAMES.get(sprite_type, f"type_{sprite_type}"),
            "tile": [tile_x, tile_y],
            "active": active,
            "inBounds": in_bounds,
        })
    return records


def top_counter(counter: Counter, limit: int = 12) -> list[dict[str, Any]]:
    return [{"value": key, "count": int(value)} for key, value in counter.most_common(limit)]


def classify_structure_group(records: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    groups, _ = tactics.classify_sprites(records)
    roles, _ = tactics.classify_sprite_roles(records)
    merged = {role: list(items) for role, items in roles.items()}
    merged["structures"] = groups.get("structures", [])
    return merged


def role_type_counts(records: list[dict[str, Any]]) -> dict[str, int]:
    counts = Counter()
    for record in records:
        sprite_type = int(record["type"])
        counts[f"{tactics.SPRITE_NAMES.get(sprite_type, f'type_{sprite_type}')}({sprite_type})"] += 1
    return dict(counts.most_common())


def cluster_records(records: list[dict[str, Any]], max_distance: float = CLUSTER_DISTANCE_TILES) -> list[list[dict[str, Any]]]:
    if not records:
        return []
    visited: set[int] = set()
    clusters = []
    for start_index, start in enumerate(records):
        if start_index in visited:
            continue
        cluster = []
        queue = deque([start_index])
        visited.add(start_index)
        while queue:
            index = queue.popleft()
            current = records[index]
            cluster.append(current)
            current_point = point(current)
            for other_index, other in enumerate(records):
                if other_index in visited:
                    continue
                if distance(current_point, point(other)) <= max_distance:
                    visited.add(other_index)
                    queue.append(other_index)
        clusters.append(cluster)
    return clusters


def cluster_metrics(records: list[dict[str, Any]]) -> dict[str, Any]:
    clusters = cluster_records(records)
    sizes = [len(cluster) for cluster in clusters]
    radii = []
    for cluster in clusters:
        xs = [point(record)[0] for record in cluster]
        ys = [point(record)[1] for record in cluster]
        center = (statistics.fmean(xs), statistics.fmean(ys))
        radii.append(max((distance(center, point(record)) for record in cluster), default=0))
    return {
        "clusterDistanceTiles": CLUSTER_DISTANCE_TILES,
        "clusterCount": len(clusters),
        "clusterSizes": range_summary(sizes, 2),
        "clusterRadii": range_summary(radii, 2),
        "examples": [
            {
                "size": len(cluster),
                "tiles": [record["tile"] for record in cluster[:8]],
                "types": role_type_counts(cluster),
            }
            for cluster in sorted(clusters, key=len, reverse=True)[:5]
        ],
    }


def nearest_record(source: dict[str, Any], candidates: list[dict[str, Any]]) -> tuple[dict[str, Any], float] | tuple[None, None]:
    if not candidates:
        return None, None
    source_point = point(source)
    best = min(candidates, key=lambda candidate: distance(source_point, point(candidate)))
    return best, distance(source_point, point(best))


def nearest_same_role_distances(records: list[dict[str, Any]]) -> list[float]:
    out = []
    for index, record in enumerate(records):
        candidates = [item for other_index, item in enumerate(records) if other_index != index]
        _, dist = nearest_record(record, candidates)
        if dist is not None:
            out.append(dist)
    return out


def offset_bin(dx: int, dy: int) -> str:
    if dx == 0 and dy == 0:
        return "same_tile"
    horizontal = "E" if dx > 0 else "W" if dx < 0 else ""
    vertical = "S" if dy > 0 else "N" if dy < 0 else ""
    direction = vertical + horizontal
    if abs(dx) <= 2 and abs(dy) <= 2:
        band = "near"
    elif abs(dx) <= 6 and abs(dy) <= 6:
        band = "mid"
    else:
        band = "far"
    return f"{direction or 'axis'}_{band}"


def nearest_anchor_offsets(subjects: list[dict[str, Any]], anchors: list[dict[str, Any]]) -> dict[str, Any]:
    distances = []
    offsets = Counter()
    bins = Counter()
    examples = []
    for subject in subjects:
        anchor, dist = nearest_record(subject, anchors)
        if anchor is None or dist is None:
            continue
        dx = point(subject)[0] - point(anchor)[0]
        dy = point(subject)[1] - point(anchor)[1]
        distances.append(dist)
        offsets[f"{dx},{dy}"] += 1
        bins[offset_bin(dx, dy)] += 1
        if len(examples) < 8:
            examples.append({
                "subjectTile": subject["tile"],
                "subjectType": subject["name"],
                "anchorTile": anchor["tile"],
                "anchorType": anchor["name"],
                "offset": [dx, dy],
                "distance": r(dist, 2),
            })
    return {
        "count": len(distances),
        "distance": range_summary(distances, 2),
        "topOffsets": [{"offset": [int(key.split(",")[0]), int(key.split(",")[1])], "count": int(value)} for key, value in offsets.most_common(12)],
        "directionBins": dict(bins.most_common()),
        "examples": examples,
    }


def map_role_metrics(world: dict, records: list[dict[str, Any]], campaign: dict) -> dict[str, Any]:
    groups, _ = tactics.classify_sprites(records)
    roles = classify_structure_group(records)
    objective_candidates = tactics.objective_candidates(groups, campaign)
    anchors = {
        "players": groups.get("players", []),
        "objective_doors": roles.get("objective_doors", []),
        "building_roofs": roles.get("building_roofs", []),
        "civilian_doors": roles.get("civilian_doors", []),
        "structures": groups.get("structures", []),
        "extraction": roles.get("extraction", []),
        "mission_objectives": objective_candidates,
    }

    role_metrics = {}
    for role in IMPORTANT_ROLES:
        role_records = roles.get(role, [])
        role_metrics[role] = {
            "count": len(role_records),
            "densityPer1000Cells": r((len(role_records) / max(1, world["width"] * world["height"])) * 1000, 4),
            "types": role_type_counts(role_records),
            "clusters": cluster_metrics(role_records),
            "nearestSameRole": range_summary(nearest_same_role_distances(role_records), 2),
            "nearestAnchors": {
                anchor_name: nearest_anchor_offsets(role_records, anchor_records)
                for anchor_name, anchor_records in anchors.items()
                if anchor_name != role
            },
        }

    pair_offsets = {}
    for anchor_role, subject_role in PAIR_OFFSET_GROUPS:
        pair_key = f"{anchor_role}_to_{subject_role}"
        pair_offsets[pair_key] = nearest_anchor_offsets(roles.get(subject_role, []), roles.get(anchor_role, []))

    return {
        "roleMetrics": role_metrics,
        "pairOffsets": pair_offsets,
        "roleCounts": {role: len(roles.get(role, [])) for role in IMPORTANT_ROLES if roles.get(role)},
    }


def merge_range(maps: list[dict[str, Any]], path: tuple[str, ...], digits: int = 3) -> dict[str, Any]:
    values = []
    for item in maps:
        current: Any = item
        for key in path:
            if not isinstance(current, dict) or key not in current:
                current = None
                break
            current = current[key]
        if isinstance(current, (int, float)) and not isinstance(current, bool):
            values.append(current)
    return range_summary(values, digits)


def merge_counter_from_maps(maps: list[dict[str, Any]], path: tuple[str, ...], limit: int = 12) -> dict[str, int]:
    counts = Counter()
    for item in maps:
        current: Any = item
        for key in path:
            if not isinstance(current, dict) or key not in current:
                current = None
                break
            current = current[key]
        if isinstance(current, dict):
            counts.update({str(key): int(value) for key, value in current.items()})
    return {key: int(value) for key, value in counts.most_common(limit)}


def role_target_profile(maps: list[dict[str, Any]]) -> dict[str, Any]:
    if not maps:
        return {"n": 0, "maps": []}
    roles = {}
    for role in IMPORTANT_ROLES:
        roles[role] = {
            "count": merge_range(maps, ("spriteSemantics", "roleMetrics", role, "count"), 2),
            "densityPer1000Cells": merge_range(maps, ("spriteSemantics", "roleMetrics", role, "densityPer1000Cells"), 4),
            "clusterCount": merge_range(maps, ("spriteSemantics", "roleMetrics", role, "clusters", "clusterCount"), 2),
            "clusterSizeMedian": merge_range(maps, ("spriteSemantics", "roleMetrics", role, "clusters", "clusterSizes", "median"), 2),
            "clusterRadiusMedian": merge_range(maps, ("spriteSemantics", "roleMetrics", role, "clusters", "clusterRadii", "median"), 2),
            "nearestSameRole": merge_range(maps, ("spriteSemantics", "roleMetrics", role, "nearestSameRole", "median"), 2),
            "types": merge_counter_from_maps(maps, ("spriteSemantics", "roleMetrics", role, "types")),
            "nearestMissionGoal": merge_range(maps, ("spriteSemantics", "roleMetrics", role, "nearestAnchors", "mission_objectives", "distance", "median"), 2),
            "nearestObjectiveDoor": merge_range(maps, ("spriteSemantics", "roleMetrics", role, "nearestAnchors", "objective_doors", "distance", "median"), 2),
            "nearestStructure": merge_range(maps, ("spriteSemantics", "roleMetrics", role, "nearestAnchors", "structures", "distance", "median"), 2),
            "nearestPlayer": merge_range(maps, ("spriteSemantics", "roleMetrics", role, "nearestAnchors", "players", "distance", "median"), 2),
        }
    pair_offsets = {}
    for anchor_role, subject_role in PAIR_OFFSET_GROUPS:
        pair_key = f"{anchor_role}_to_{subject_role}"
        pair_offsets[pair_key] = {
            "subjectCount": merge_range(maps, ("spriteSemantics", "pairOffsets", pair_key, "count"), 2),
            "distance": merge_range(maps, ("spriteSemantics", "pairOffsets", pair_key, "distance", "median"), 2),
            "directionBins": merge_counter_from_maps(maps, ("spriteSemantics", "pairOffsets", pair_key, "directionBins")),
        }
    return {
        "n": len(maps),
        "maps": [item["map"] for item in maps],
        "roles": roles,
        "pairOffsets": pair_offsets,
    }


def objective_labels(campaign: dict, groups: dict[str, list[dict]]) -> list[str]:
    return OriginalLabels.objective_grammar_labels(campaign, {name: len(items) for name, items in groups.items()})


class OriginalLabels:
    @staticmethod
    def objective_grammar_labels(campaign: dict, sprite_group_counts: dict[str, int]) -> list[str]:
        objectives = set(campaign.get("objectives", []))
        labels = []
        if "DESTROY ENEMY BUILDINGS" in objectives or "DESTROY FACTORY" in objectives or "DESTROY COMPUTER" in objectives:
            labels.append("destroy_buildings")
        if "RESCUE HOSTAGES" in objectives or "RESCUE HOSTAGE" in objectives:
            labels.append("rescue_hostages")
        if "GET CIVILIAN HOME" in objectives or "PROTECT ALL CIVILIANS" in objectives:
            labels.append("civilian_delivery")
        if "KILL ALL ENEMY" in objectives or sprite_group_counts.get("enemies", 0) >= 12:
            labels.append("enemy_heavy")
        if not labels:
            labels.append("objective_unknown")
        return labels


def build_audit(args) -> dict[str, Any]:
    variants = set(args.variants)
    campaign_index = tactics.load_campaign_index(REPO / "Run" / "Campaigns" / "Cannon Fodder.ofc")
    maps = []
    skipped = []
    raw_field_counts = {
        "word0": Counter(),
        "word1": Counter(),
        "storedX": Counter(),
        "runtimeY": Counter(),
        "spriteType": Counter(),
    }
    raw_field_counts_by_variant = defaultdict(lambda: defaultdict(Counter))
    raw_field_counts_by_type = defaultdict(lambda: defaultdict(Counter))
    record_size_observations = Counter()

    for path in sorted(args.data_dir.glob("mapm*.map")):
        try:
            world = load_map(path)
            if not world:
                skipped.append({"map": path.name, "reason": "unreadable"})
                continue
            variant = terrain_variant(world)
            if variant not in variants:
                skipped.append({"map": path.name, "reason": f"out_of_scope:{variant}"})
                continue
            raw_records = raw_spt_records(path.with_suffix(".spt"), world["width"], world["height"])
            active_records = [record for record in raw_records if record["active"] and record["inBounds"]]
            tactics_records = tactics.parse_spt(path.with_suffix(".spt"), world["width"], world["height"])
            groups, _ = tactics.classify_sprites(tactics_records)
            campaign = campaign_index.get(path.stem.lower(), {})
            semantics = map_role_metrics(world, tactics_records, campaign)
            labels = objective_labels(campaign, groups)

            spt_size = path.with_suffix(".spt").stat().st_size if path.with_suffix(".spt").is_file() else 0
            record_size_observations[spt_size % 10] += 1
            for record in active_records:
                for key in raw_field_counts:
                    value = record[key]
                    raw_field_counts[key][value] += 1
                    raw_field_counts_by_variant[variant][key][value] += 1
                    raw_field_counts_by_type[int(record["spriteType"])][key][value] += 1

            maps.append({
                "map": path.name,
                "terrainVariant": variant,
                "width": world["width"],
                "height": world["height"],
                "campaign": campaign,
                "objectiveLabels": labels,
                "spt": {
                    "path": rel(path.with_suffix(".spt")),
                    "sizeBytes": spt_size,
                    "recordSizeBytes": 10,
                    "rawRecordCount": len(raw_records),
                    "activeInBoundsRecordCount": len(active_records),
                    "outOfBoundsActiveRecordCount": sum(1 for record in raw_records if record["active"] and not record["inBounds"]),
                    "word0Values": top_counter(Counter(record["word0"] for record in active_records), 8),
                    "word1Values": top_counter(Counter(record["word1"] for record in active_records), 8),
                },
                "spriteSemantics": semantics,
            })
        except Exception as exc:
            skipped.append({"map": path.name, "reason": str(exc)})

    by_variant = {
        variant: role_target_profile([item for item in maps if item["terrainVariant"] == variant])
        for variant in sorted(variants)
    }
    by_objective = {
        label: role_target_profile([item for item in maps if label in item.get("objectiveLabels", [])])
        for label in sorted({label for item in maps for label in item.get("objectiveLabels", [])})
    }

    raw_observed_by_variant = {}
    for variant, fields in sorted(raw_field_counts_by_variant.items()):
        raw_observed_by_variant[variant] = {
            field: {
                "distinct": len(counter),
                "topValues": top_counter(counter, 10),
            }
            for field, counter in sorted(fields.items())
        }

    raw_observed_by_type = {}
    for sprite_type, fields in sorted(raw_field_counts_by_type.items()):
        raw_observed_by_type[f"{tactics.SPRITE_NAMES.get(sprite_type, f'type_{sprite_type}')}({sprite_type})"] = {
            field: {
                "distinct": len(counter),
                "topValues": top_counter(counter, 8),
            }
            for field, counter in sorted(fields.items())
            if field in {"word0", "word1"}
        }

    return {
        "schema": 1,
        "scope": {
            "maps": rel(args.data_dir),
            "variants": sorted(variants),
            "sources": [
                "Run/Data/Amiga/mapm*.spt",
                "Source/Map/Original.cpp::loadCF1Spt",
                "Source/Map/Original.cpp::saveCF1Sprites",
                "Tools/Corpus/TacticsAudit.py::parse_spt",
                "Tools/Corpus/TacticsAudit.py::SPRITE_ROLE_GROUPS",
            ],
            "notes": [
                "This is measurement-only and does not change generator behavior.",
                "Offsets are tile offsets from the nearest anchor role to the subject role.",
                f"Clusters connect sprites within {CLUSTER_DISTANCE_TILES:g} tiles.",
            ],
        },
        "summary": {
            "rawSptFormat": {
                "recordSizeBytes": 10,
                "wordOrder": ["word0", "word1", "storedX", "runtimeY", "spriteType"],
                "sourceTruth": [
                    "Source/Map/Original.cpp::loadCF1Spt endian-swaps the SPT buffer, skips word0, sets mSheetIndex to 0x7C, skips word1, reads stored X then adds 0x10, reads Y, and reads sprite type.",
                    "Source/Map/Original.cpp::saveCF1Sprites writes word0=0x7C, word1=0, storedX=runtimeX-0x10, runtimeY, and sprite type.",
                ],
                "fieldMeanings": [
                    {"word": 0, "name": "word0", "engineUse": "ignored_on_load", "saveValue": 124, "generatorUse": "do_not_use_for_behavior"},
                    {"word": 1, "name": "word1", "engineUse": "ignored_on_load", "saveValue": 0, "generatorUse": "do_not_use_for_behavior"},
                    {"word": 2, "name": "storedX", "engineUse": "runtime X = storedX + 16", "saveValue": "runtimeX - 16", "generatorUse": "position"},
                    {"word": 3, "name": "runtimeY", "engineUse": "runtime Y", "saveValue": "runtimeY", "generatorUse": "position"},
                    {"word": 4, "name": "spriteType", "engineUse": "sprite type", "saveValue": "sprite type", "generatorUse": "behavior_and_role"},
                ],
                "behaviorBearingFieldsForOpenFodder": ["storedX", "runtimeY", "spriteType"],
                "nonBehaviorFieldsForOpenFodder": ["word0", "word1"],
            },
            "rawSptObserved": {
                "mapCount": len(maps),
                "recordSizeRemainders": dict(record_size_observations),
                "fields": {
                    field: {
                        "distinct": len(counter),
                        "topValues": top_counter(counter, 16),
                    }
                    for field, counter in raw_field_counts.items()
                },
                "byTerrainVariant": raw_observed_by_variant,
                "word0Word1BySpriteType": raw_observed_by_type,
            },
            "rolePlacementTargets": {
                "rangeDefinition": "targetRange is p25-p75. Role clusters connect sprites within 6 tiles. Pair offsets are subject minus nearest anchor tile.",
                "byTerrainVariant": by_variant,
                "byObjective": by_objective,
            },
            "skipped": skipped,
        },
        "maps": maps,
    }


def stat_range(stat: dict[str, Any] | None, digits: int = 0) -> str:
    if not stat or not stat.get("n"):
        return "n/a"
    low, high = stat.get("targetRange", [None, None])
    median = stat.get("median")
    if low is None or high is None or median is None:
        return "n/a"
    if digits <= 0:
        return f"{low:.0f}-{high:.0f} ({median:.0f})"
    return f"{low:.{digits}f}-{high:.{digits}f} ({median:.{digits}f})"


def render_markdown(report: dict[str, Any]) -> str:
    summary = report["summary"]
    lines = [
        "# Sprite Semantics Audit",
        "",
        "Read-only audit of CF1 SPT raw fields and generator-facing sprite role placement targets.",
        "",
        "## Raw SPT Format",
        "",
    ]
    field_rows = [["Word", "Name", "Engine Use", "Generator Use"]]
    for item in summary["rawSptFormat"]["fieldMeanings"]:
        field_rows.append([item["word"], item["name"], item["engineUse"], item["generatorUse"]])
    lines.append(markdown_table(field_rows))
    lines.extend(["", "Source facts:", ""])
    for fact in summary["rawSptFormat"]["sourceTruth"]:
        lines.append(f"- {fact}")

    lines.extend(["", "## Raw Field Observations", ""])
    raw_rows = [["Field", "Distinct Values", "Top Values"]]
    for field, info in summary["rawSptObserved"]["fields"].items():
        top = ", ".join(f"{item['value']}={item['count']}" for item in info.get("topValues", [])[:8])
        raw_rows.append([field, info["distinct"], top])
    lines.append(markdown_table(raw_rows))

    lines.extend(["", "## Role Placement Targets", ""])
    role_rows = [["Variant", "Role", "Count", "Density/1000", "Clusters", "Cluster Size", "Nearest Door", "Nearest Structure", "Top Types"]]
    target_variants = summary["rolePlacementTargets"]["byTerrainVariant"]
    visible_roles = (
        "mobile_enemies",
        "enemy_turrets",
        "pickups",
        "objective_doors",
        "building_roofs",
        "civilian_doors",
        "hostages",
        "extraction",
        "human_vehicles",
        "human_helicopters",
    )
    for variant, info in sorted(target_variants.items()):
        for role in visible_roles:
            role_info = info.get("roles", {}).get(role, {})
            if not role_info or not role_info.get("count", {}).get("n"):
                continue
            top_types = ", ".join(f"{key}={value}" for key, value in list(role_info.get("types", {}).items())[:3])
            role_rows.append([
                variant,
                role,
                stat_range(role_info.get("count")),
                stat_range(role_info.get("densityPer1000Cells"), 2),
                stat_range(role_info.get("clusterCount")),
                stat_range(role_info.get("clusterSizeMedian")),
                stat_range(role_info.get("nearestObjectiveDoor"), 1),
                stat_range(role_info.get("nearestStructure"), 1),
                top_types or "n/a",
            ])
    lines.append(markdown_table(role_rows))

    lines.extend(["", "## Pair Offset Targets", ""])
    pair_rows = [["Variant", "Pair", "Subjects", "Distance", "Top Direction Bins"]]
    for variant, info in sorted(target_variants.items()):
        for pair, pair_info in sorted(info.get("pairOffsets", {}).items()):
            if not pair_info.get("subjectCount", {}).get("n"):
                continue
            bins = ", ".join(f"{key}={value}" for key, value in list(pair_info.get("directionBins", {}).items())[:5])
            pair_rows.append([
                variant,
                pair,
                stat_range(pair_info.get("subjectCount")),
                stat_range(pair_info.get("distance"), 1),
                bins or "n/a",
            ])
    lines.append(markdown_table(pair_rows))

    lines.extend(["", "## Generator Implications", ""])
    lines.append("- For OpenFodder CF1 loading, only stored X, Y, and sprite type are behavior-bearing SPT fields.")
    lines.append("- The first two SPT words should be preserved or written with engine save defaults, but should not drive generator behavior.")
    lines.append("- Sprite placement should use role-specific counts, clusters, and offsets, not broad enemy/pickup totals alone.")
    lines.append("- Numeric sprite IDs remain the stable behavior key; display names are secondary.")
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
    parser.add_argument("--variants", nargs="+", default=list(DEFAULT_VARIANTS))
    parser.add_argument("--out", type=Path, default=REPO / "Documentation" / "SpriteSemanticsAudit.json")
    parser.add_argument("--markdown", type=Path, default=REPO / "Documentation" / "SpriteSemanticsAudit.md")
    args = parser.parse_args()

    report = build_audit(args)
    write_outputs(report, args.out, args.markdown)
    print(f"wrote {args.out}")
    print(f"wrote {args.markdown}")
    print(
        f"maps={report['summary']['rawSptObserved']['mapCount']} "
        f"behaviorFields={','.join(report['summary']['rawSptFormat']['behaviorBearingFieldsForOpenFodder'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
