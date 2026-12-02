"""Generated-map tactics and corpus comparison report.

Runs the same approximate graph metrics as TacticsAudit.py on generated maps,
then compares each output to the matching retail CF1 terrain variant:

  grammar_jungle / pvp_balanced_jungle -> jun_sub0
  grammar_beach / pvp_beach_jungle     -> jun_sub1
  grammar_ice                          -> ice_sub0

The tool can audit existing .map files, or generate campaign samples through
Tools/Pipeline/RegenerateRandomMap.ps1 before auditing them. It does not use
WSH/cscript.
"""

from __future__ import annotations

import argparse
import glob
import json
import math
import statistics
import subprocess
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Lib"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from cf1_loader import load_map, repo_root  # noqa: E402
from stats import all_stats  # noqa: E402
from TacticsAudit import (  # noqa: E402
    BIOME_SCOPE,
    class_grid,
    classify_sprites,
    cut_clusters,
    lane_estimate,
    nearest_walkable,
    objective_candidates,
    parse_spt,
    pickup_spacing,
    pick_route_target,
    route_axis,
    side_path_opportunities,
    soft_chokepoint_clusters,
    shortest_path,
    terrain_coverage,
    walkable_grid,
    centroid,
    markdown_table,
)
from tile_classes import build_classifier  # noqa: E402


PROFILE_TARGETS = {
    "grammar_jungle": "jun_sub0",
    "grammar_beach": "jun_sub1",
    "grammar_ice": "ice_sub0",
    # Historical metadata names from before the campaign alias removal.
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

TACTIC_METRICS = [
    "routeLength",
    "hardChokepointCount",
    "softChokepointCount",
    "laneEstimate",
    "sidePathOpportunityCount",
    "pickupCount",
]

STYLE_METRICS = [
    "water_fraction",
    "land_blob_count",
    "river_curvature",
    "building_count",
    "decor_cluster_mean_size",
    "coastline_fractal",
]

COMPARE_METRICS = TACTIC_METRICS + STYLE_METRICS

MULTIPLAYER_PICKUP_TARGETS = {
    "low": {"mean": 3.0, "p5": 2.0, "p95": 5.0},
    "normal": {"mean": 5.0, "p5": 4.0, "p95": 8.0},
    "high": {"mean": 7.0, "p5": 5.0, "p95": 12.0},
}

MULTIPLAYER_MODE_TARGETS = {
    "deathmatch": {
        "laneEstimate": {"mean": 3.0, "p5": 2.0, "p95": 5.0},
        "building_count": {"mean": 0.0, "p5": 0.0, "p95": 24.0},
    },
    "squad-deathmatch": {
        "laneEstimate": {"mean": 3.0, "p5": 2.0, "p95": 5.0},
        "building_count": {"mean": 0.0, "p5": 0.0, "p95": 24.0},
    },
    "rescue-prisoner": {
        "laneEstimate": {"mean": 3.0, "p5": 2.0, "p95": 5.0},
        "building_count": {"mean": 0.0, "p5": 0.0, "p95": 24.0},
    },
}


def read_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8-sig"))


def round_value(value: float | int | None, places: int = 3) -> float:
    if value is None:
        return 0.0
    return round(float(value), places)


def percentile(sorted_values: list[float], p: float) -> float:
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return sorted_values[0]
    idx = (len(sorted_values) - 1) * p
    lo = int(math.floor(idx))
    hi = int(math.ceil(idx))
    if lo == hi:
        return sorted_values[lo]
    frac = idx - lo
    return (sorted_values[lo] * (1 - frac)) + (sorted_values[hi] * frac)


def summarize_values(values: list[float]) -> dict[str, float | int]:
    if not values:
        return {
            "n": 0,
            "mean": 0.0,
            "p5": 0.0,
            "p50": 0.0,
            "p95": 0.0,
            "min": 0.0,
            "max": 0.0,
        }

    vals = sorted(float(v) for v in values)
    return {
        "n": len(vals),
        "mean": round_value(statistics.fmean(vals)),
        "p5": round_value(percentile(vals, 0.05)),
        "p50": round_value(percentile(vals, 0.50)),
        "p95": round_value(percentile(vals, 0.95)),
        "min": round_value(vals[0]),
        "max": round_value(vals[-1]),
    }


def map_style_stats(path: Path) -> dict[str, float]:
    world = load_map(path)
    if not world or world["prefix"] not in BIOME_SCOPE:
        return {}
    classifier = build_classifier(world["prefix"], world.get("sub_variant") or "sub0")
    return {key: round_value(value) for key, value in all_stats(class_grid(world, classifier)).items()}


def metric_from_retail_map(item: dict[str, Any], data_dir: Path) -> dict[str, float]:
    metrics = {
        "routeLength": round_value(item.get("tactics", {}).get("routeLength", 0)),
        "hardChokepointCount": round_value(item.get("tactics", {}).get("hardChokepointCount", 0)),
        "softChokepointCount": round_value(item.get("tactics", {}).get("softChokepointCount", 0)),
        "laneEstimate": round_value(item.get("tactics", {}).get("laneEstimate", 0)),
        "sidePathOpportunityCount": round_value(item.get("tactics", {}).get("sidePathOpportunityCount", 0)),
        "pickupCount": round_value(item.get("pickupSpacing", {}).get("count", 0)),
    }
    metrics.update(map_style_stats(data_dir / item["map"]))
    return metrics


def build_corpus_targets(tactics_audit_path: Path, data_dir: Path) -> dict[str, Any]:
    audit = read_json(tactics_audit_path)
    if not audit:
        return {}

    by_variant: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    maps_by_variant: dict[str, list[str]] = defaultdict(list)

    for item in audit.get("maps", []):
        variant = item.get("terrainVariant", "")
        if not variant:
            continue
        maps_by_variant[variant].append(item.get("map", ""))
        metrics = metric_from_retail_map(item, data_dir)
        for key, value in metrics.items():
            by_variant[variant][key].append(value)

    targets: dict[str, Any] = {}
    for variant, metric_map in sorted(by_variant.items()):
        targets[variant] = {
            "n": len(maps_by_variant[variant]),
            "maps": maps_by_variant[variant],
            "metrics": {
                key: summarize_values(values)
                for key, values in sorted(metric_map.items())
            },
        }
    return targets


def metadata_for_map(path: Path) -> dict[str, Any]:
    sidecar = path.with_suffix(".mapgen.json")
    metadata = read_json(sidecar) or {}
    metadata.setdefault("metadataPath", str(sidecar) if sidecar.is_file() else "")
    return metadata


def target_variant_for_map(world: dict[str, Any], metadata: dict[str, Any]) -> str:
    profile = str(metadata.get("random", {}).get("profile", ""))
    if profile in PROFILE_TARGETS:
        return PROFILE_TARGETS[profile]

    terrain = str(metadata.get("random", {}).get("terrain", ""))
    if terrain == "jungle-beach":
        return "jun_sub1"
    if terrain == "jungle":
        return "jun_sub0"
    if terrain == "ice":
        return "ice_sub0"

    sub_variant = world.get("sub_variant") or "sub0"
    return f"{world['prefix']}_{sub_variant}"


def normalized_metric_target(values: dict[str, float], source: str, note: str) -> dict[str, float | int | str]:
    return {
        "n": 0,
        "mean": round_value(values.get("mean", 0)),
        "p5": round_value(values.get("p5", values.get("mean", 0))),
        "p50": round_value(values.get("mean", 0)),
        "p95": round_value(values.get("p95", values.get("mean", 0))),
        "min": round_value(values.get("p5", values.get("mean", 0))),
        "max": round_value(values.get("p95", values.get("mean", 0))),
        "source": source,
        "note": note,
    }


def policy_metric_target(key: str, items: list[dict[str, Any]]) -> dict[str, float | int | str] | None:
    if not items or any(item.get("mode") != "multiplayer" for item in items):
        return None

    first = items[0]
    match_mode = str(first.get("multiplayerMode") or "deathmatch")
    pickup_setting = str(first.get("pickupSetting") or "normal")

    if key == "pickupCount":
        values = MULTIPLAYER_PICKUP_TARGETS.get(pickup_setting)
        if values:
            return normalized_metric_target(
                values,
                "multiplayer_policy",
                f"PvP pickup policy for '{pickup_setting}' pickup density",
            )

    mode_targets = MULTIPLAYER_MODE_TARGETS.get(match_mode, {})
    values = mode_targets.get(key)
    if values:
        return normalized_metric_target(
            values,
            "multiplayer_policy",
            f"PvP policy for '{match_mode}' maps",
        )

    return None


def comparison_metric_target(
    key: str,
    items: list[dict[str, Any]],
    corpus_target: dict[str, Any],
) -> dict[str, Any] | None:
    policy_target = policy_metric_target(key, items)
    if policy_target:
        return policy_target

    target_metric = corpus_target.get("metrics", {}).get(key)
    if not target_metric:
        return None

    out = dict(target_metric)
    out.setdefault("source", "retail_corpus")
    out.setdefault("note", "")
    return out


def distance_sq(left: tuple[int, int], right: tuple[int, int]) -> int:
    dx = left[0] - right[0]
    dy = left[1] - right[1]
    return (dx * dx) + (dy * dy)


def split_multiplayer_teams(points: list[tuple[int, int]]) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
    """Split generated multiplayer player sprites into two spawn clusters."""
    if len(points) < 2:
        return points, []

    anchor_a = points[0]
    anchor_b = points[1]
    best = -1
    for left in points:
        for right in points:
            dist = distance_sq(left, right)
            if dist > best:
                best = dist
                anchor_a = left
                anchor_b = right

    team_a: list[tuple[int, int]] = []
    team_b: list[tuple[int, int]] = []
    for point in points:
        if distance_sq(point, anchor_a) <= distance_sq(point, anchor_b):
            team_a.append(point)
        else:
            team_b.append(point)

    if not team_b:
        midpoint = max(1, len(points) // 2)
        return points[:midpoint], points[midpoint:]

    return team_a, team_b


def multiplayer_route(
    walkable: list[list[bool]],
    groups: dict[str, list[dict[str, Any]]],
    metadata: dict[str, Any],
) -> tuple[tuple[int, int] | None, tuple[int, int] | None, list[tuple[int, int]] | None, str, dict[str, Any]]:
    player_points = [tuple(record["tile"]) for record in groups["players"]]
    team_a_points, team_b_points = split_multiplayer_teams(player_points)
    team_a = nearest_walkable(walkable, centroid(team_a_points))
    team_b = nearest_walkable(walkable, centroid(team_b_points))
    key_points = {
        "teamA": [list(point) for point in team_a_points],
        "teamB": [list(point) for point in team_b_points],
        "teamACenter": list(team_a) if team_a else None,
        "teamBCenter": list(team_b) if team_b else None,
    }

    mode = str(metadata.get("random", {}).get("multiplayerMode", ""))
    if mode == "rescue-prisoner":
        prisoner_candidates = groups["hostages"]
        if prisoner_candidates:
            target, route, label = pick_route_target(walkable, team_a, prisoner_candidates)
            if route:
                return team_a, target, route, "rescue_prisoner", key_points

    if team_a and team_b:
        route = shortest_path(walkable, team_a, team_b)
        return team_a, team_b, route, "opposing_team_spawn", key_points

    return team_a, None, None, "multiplayer_no_route_target", key_points


def audit_generated_map(path: Path) -> dict[str, Any] | None:
    world = load_map(path)
    if not world or world["prefix"] not in BIOME_SCOPE:
        return None

    sub_variant = world.get("sub_variant") or "sub0"
    terrain_variant = f"{world['prefix']}_{sub_variant}"
    classifier = build_classifier(world["prefix"], sub_variant)
    grid = class_grid(world, classifier)
    walkable = walkable_grid(grid)
    records = parse_spt(path.with_suffix(".spt"), world["width"], world["height"])
    groups, type_counts = classify_sprites(records)
    metadata = metadata_for_map(path)
    random_meta = metadata.get("random", {})

    player_points = [tuple(record["tile"]) for record in groups["players"]]
    multiplayer_key_points: dict[str, Any] = {}
    if random_meta.get("mode") == "multiplayer":
        start, target, route, target_label, multiplayer_key_points = multiplayer_route(walkable, groups, metadata)
        candidates = groups["hostages"] + groups["extraction"]
    else:
        start = nearest_walkable(walkable, centroid(player_points))
        candidates = objective_candidates(groups, {})
        target, route, target_label = pick_route_target(walkable, start, candidates)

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
    style_stats = {key: round_value(value) for key, value in all_stats(grid).items()}

    metrics = {
        "routeLength": round_value(len(route) if route else 0),
        "hardChokepointCount": round_value(len(hard)),
        "softChokepointCount": round_value(len(soft)),
        "laneEstimate": round_value(lanes),
        "sidePathOpportunityCount": round_value(len(side_paths)),
        "pickupCount": round_value(spacing["count"]),
    }
    metrics.update(style_stats)

    return {
        "map": str(path),
        "spt": str(path.with_suffix(".spt")) if path.with_suffix(".spt").is_file() else "",
        "metadataPath": metadata.get("metadataPath", ""),
        "renderPath": metadata.get("renderPath", ""),
        "seed": random_meta.get("seed"),
        "profile": random_meta.get("profile", ""),
        "mode": random_meta.get("mode", "campaign"),
        "multiplayerMode": random_meta.get("multiplayerMode", ""),
        "pickupSetting": random_meta.get("pickups", ""),
        "prefix": world["prefix"],
        "biome": world["biome"],
        "base": world.get("base", ""),
        "sub": world.get("sub", ""),
        "subVariant": sub_variant,
        "terrainVariant": terrain_variant,
        "targetVariant": target_variant_for_map(world, metadata),
        "width": world["width"],
        "height": world["height"],
        "terrainCoverage": terrain_coverage(grid),
        "styleStats": style_stats,
        "spriteCounts": type_counts,
        "spriteGroups": {name: len(items) for name, items in groups.items()},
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
            "multiplayer": multiplayer_key_points,
        },
        "tactics": {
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
        "metrics": metrics,
        "notes": [
            "Walkability is inferred from TileGroups plus generated jungle/ice terrain data.",
            "Chokepoints are tile-graph approximations; engine sprite collision is not simulated.",
            "Route target is inferred from generated sprites, not from scenario objective state.",
        ],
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
    out_dir = args.generated_dir or root / "MapDumps" / "GeneratedTactics" / "Maps"
    out_dir.mkdir(parents=True, exist_ok=True)

    script = args.regenerate_script or root / "Tools" / "Pipeline" / "RegenerateRandomMap.ps1"
    generated: list[Path] = []
    failures: list[dict[str, Any]] = []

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
                    "command": command,
                    "returncode": result.returncode,
                    "stdout": result.stdout.strip(),
                    "stderr": result.stderr.strip(),
                })

    return generated, failures


def expand_map_inputs(args: argparse.Namespace) -> list[Path]:
    paths: list[Path] = []
    for value in args.map or []:
        paths.append(Path(value))
    for directory in args.map_dir or []:
        paths.extend(sorted(Path(directory).glob("*.map")))
    for pattern in args.glob or []:
        paths.extend(Path(p) for p in glob.glob(pattern))

    unique: list[Path] = []
    seen: set[str] = set()
    for path in paths:
        resolved = str(path.resolve())
        if resolved in seen:
            continue
        seen.add(resolved)
        unique.append(path)
    return unique


def generated_summary(maps: list[dict[str, Any]], targets: dict[str, Any]) -> dict[str, Any]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in maps:
        profile = item.get("profile") or "unknown_profile"
        groups[f"{profile}->{item.get('targetVariant', '')}"].append(item)

    out: dict[str, Any] = {}
    for group_name, items in sorted(groups.items()):
        target_variant = items[0].get("targetVariant", "")
        target = targets.get(target_variant, {})
        metric_summary = {}
        comparisons = {}

        for key in COMPARE_METRICS:
            values = [item["metrics"].get(key, 0) for item in items]
            summary = summarize_values(values)
            metric_summary[key] = summary

            target_metric = comparison_metric_target(key, items, target)
            if target_metric:
                p5 = float(target_metric.get("p5", 0))
                p95 = float(target_metric.get("p95", 0))
                outlier_items = []
                for item in items:
                    value = item["metrics"].get(key, 0)
                    if value < p5 or value > p95:
                        outlier_items.append({
                            "seed": item.get("seed"),
                            "profile": item.get("profile", ""),
                            "map": item.get("map", ""),
                            "renderPath": item.get("renderPath", ""),
                            "value": round_value(value),
                        })
                comparisons[key] = {
                    "generatedMean": summary["mean"],
                    "targetMean": target_metric.get("mean", 0),
                    "delta": round_value(float(summary["mean"]) - float(target_metric.get("mean", 0))),
                    "targetP5": target_metric.get("p5", 0),
                    "targetP95": target_metric.get("p95", 0),
                    "targetSource": target_metric.get("source", "retail_corpus"),
                    "targetNote": target_metric.get("note", ""),
                    "outliers": len(outlier_items),
                    "outlierSeeds": outlier_items,
                }

        out[group_name] = {
            "n": len(items),
            "targetVariant": target_variant,
            "metrics": metric_summary,
            "comparison": comparisons,
        }
    return out


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    root = repo_root()
    data_dir = args.data_dir or root / "Run" / "Data" / "Amiga"
    tactics_audit = args.tactics_audit or root / "Documentation" / "RandomMapGenerator_TacticsAudit.json"

    generated_paths, generation_failures = generate_maps(args)
    map_paths = expand_map_inputs(args) + generated_paths

    maps = []
    skipped = []
    for path in map_paths:
        try:
            result = audit_generated_map(path)
        except Exception as exc:
            skipped.append({"map": str(path), "reason": str(exc)})
            continue
        if result is None:
            skipped.append({"map": str(path), "reason": "out_of_scope_or_unreadable"})
            continue
        maps.append(result)

    targets = build_corpus_targets(tactics_audit, data_dir)
    summary = generated_summary(maps, targets)

    return {
        "schema": 1,
        "generatedAtUtc": datetime.now(timezone.utc).isoformat(),
        "scope": {
            "maps": [str(path) for path in map_paths],
            "biomes": sorted(BIOME_SCOPE),
            "corpusAudit": str(tactics_audit),
            "dataDir": str(data_dir),
            "profileTargets": PROFILE_TARGETS,
        },
        "corpusTargets": targets,
        "summary": summary,
        "maps": maps,
        "skipped": skipped,
        "generationFailures": generation_failures,
    }


def metric_cell(group: dict[str, Any], key: str) -> str:
    comp = group.get("comparison", {}).get(key)
    if not comp:
        mean = group.get("metrics", {}).get(key, {}).get("mean", 0)
        return str(mean)
    return f"{comp['generatedMean']} / {comp['targetMean']} ({comp['delta']:+.3f})"


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Generated Random Map Tactics Audit",
        "",
        "Generated-map metrics use the same approximate tile graph as the retail tactics audit. Values in comparison tables are `generated mean / retail target mean (delta)`.",
        "Campaign maps compare against the matching retail terrain corpus. Multiplayer pickup, building, and lane counts use mode-specific policy targets because campaign objective density is not a fair PvP baseline.",
        "",
        "## Corpus Targets",
        "",
    ]

    target_rows = [["Variant", "Maps", "Route", "Lanes", "Hard", "Soft", "Pickups", "Land Blobs", "Water"]]
    for variant, target in sorted(report.get("corpusTargets", {}).items()):
        metrics = target.get("metrics", {})
        target_rows.append([
            variant,
            target.get("n", 0),
            metrics.get("routeLength", {}).get("mean", 0),
            metrics.get("laneEstimate", {}).get("mean", 0),
            metrics.get("hardChokepointCount", {}).get("mean", 0),
            metrics.get("softChokepointCount", {}).get("mean", 0),
            metrics.get("pickupCount", {}).get("mean", 0),
            metrics.get("land_blob_count", {}).get("mean", 0),
            metrics.get("water_fraction", {}).get("mean", 0),
        ])
    lines.append(markdown_table(target_rows))

    lines.extend(["", "## Generated Summary", ""])
    summary_rows = [["Group", "Maps", "Route", "Lanes", "Hard", "Soft", "Pickups", "Land Blobs", "Water"]]
    for group_name, group in sorted(report.get("summary", {}).items()):
        summary_rows.append([
            group_name,
            group.get("n", 0),
            metric_cell(group, "routeLength"),
            metric_cell(group, "laneEstimate"),
            metric_cell(group, "hardChokepointCount"),
            metric_cell(group, "softChokepointCount"),
            metric_cell(group, "pickupCount"),
            metric_cell(group, "land_blob_count"),
            metric_cell(group, "water_fraction"),
        ])
    lines.append(markdown_table(summary_rows))

    lines.extend(["", "## Generated Map Atlas", ""])
    atlas_rows = [["Map", "Profile", "Seed", "Variant", "Size", "Axis", "Route", "Lanes", "Hard", "Soft", "Pickups", "Land Blobs", "Sidecar", "Render"]]
    for item in report.get("maps", []):
        atlas_rows.append([
            Path(item["map"]).name,
            item.get("profile", ""),
            item.get("seed", ""),
            item.get("terrainVariant", ""),
            f"{item['width']}x{item['height']}",
            item["tactics"]["routeAxis"],
            item["tactics"]["routeLength"],
            item["tactics"]["laneEstimate"],
            item["tactics"]["hardChokepointCount"],
            item["tactics"]["softChokepointCount"],
            item["pickupSpacing"]["count"],
            item["styleStats"].get("land_blob_count", 0),
            Path(item.get("metadataPath", "")).name if item.get("metadataPath") else "",
            Path(item.get("renderPath", "")).name if item.get("renderPath") else "",
        ])
    lines.append(markdown_table(atlas_rows))

    lines.extend(["", "## Metric Outliers", ""])
    outlier_rows = [["Group", "Metric", "Seed", "Value", "Target", "Target P5", "Target P95", "Map", "Render"]]
    for group_name, group in sorted(report.get("summary", {}).items()):
        for metric, comparison in sorted(group.get("comparison", {}).items()):
            for item in comparison.get("outlierSeeds", [])[:25]:
                outlier_rows.append([
                    group_name,
                    metric,
                    item.get("seed", ""),
                    item.get("value", ""),
                    comparison.get("targetSource", "retail_corpus"),
                    comparison.get("targetP5", ""),
                    comparison.get("targetP95", ""),
                    Path(item.get("map", "")).name if item.get("map") else "",
                    Path(item.get("renderPath", "")).name if item.get("renderPath") else "",
                ])
    if len(outlier_rows) == 1:
        lines.append("No generated maps fell outside the current target p5/p95 ranges.")
    else:
        lines.append(markdown_table(outlier_rows))

    if report.get("skipped"):
        lines.extend(["", "## Skipped", ""])
        for item in report["skipped"]:
            lines.append(f"- {item['map']}: {item['reason']}")

    if report.get("generationFailures"):
        lines.extend(["", "## Generation Failures", ""])
        for item in report["generationFailures"]:
            lines.append(f"- {item['profile']} seed {item['seed']}: exit {item['returncode']} {item.get('stderr', '')}")

    return "\n".join(lines).rstrip() + "\n"


def write_report(report: dict[str, Any], out_path: Path | None, markdown_path: Path | None) -> None:
    if out_path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if markdown_path:
        markdown_path.parent.mkdir(parents=True, exist_ok=True)
        markdown_path.write_text(render_markdown(report), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--build", action="store_true", help="Build generated-map tactics report")
    parser.add_argument("--map", action="append", type=Path, help="Existing generated .map file to audit")
    parser.add_argument("--map-dir", action="append", type=Path, help="Directory containing generated .map files")
    parser.add_argument("--glob", action="append", help="Glob for generated .map files")
    parser.add_argument("--profile", action="append", help="Generate campaign samples for this MapGen profile before auditing")
    parser.add_argument("--seed", action="append", default=[], help="Seed or comma-separated seeds for --profile generation")
    parser.add_argument("--seed-start", type=int, default=1, help="First seed for --seed-count")
    parser.add_argument("--seed-count", type=int, default=0, help="Generate this many sequential seeds for each --profile")
    parser.add_argument("--generated-dir", type=Path, help="Where generated sample maps are written")
    parser.add_argument("--regenerate-script", type=Path, help="Override RegenerateRandomMap.ps1 path")
    parser.add_argument("--data-dir", type=Path, help="Retail Amiga data dir for corpus targets")
    parser.add_argument("--tactics-audit", type=Path, help="Retail tactics audit JSON path")
    parser.add_argument("--out", type=Path, help="Write JSON report")
    parser.add_argument("--markdown", type=Path, help="Write Markdown report")
    args = parser.parse_args()

    if not args.build:
        parser.print_help()
        return 0

    root = repo_root()
    if args.out is None:
        args.out = root / "Documentation" / "RandomMapGenerator_GeneratedTacticsAudit.json"
    if args.markdown is None:
        args.markdown = root / "Documentation" / "RandomMapGenerator_GeneratedTacticsAudit.md"

    report = build_report(args)
    write_report(report, args.out, args.markdown)

    print(f"audited {len(report['maps'])} generated maps")
    for group_name, group in sorted(report["summary"].items()):
        route = group["metrics"].get("routeLength", {}).get("mean", 0)
        lanes = group["metrics"].get("laneEstimate", {}).get("mean", 0)
        land = group["metrics"].get("land_blob_count", {}).get("mean", 0)
        print(f"  {group_name}: n={group['n']} route={route} lanes={lanes} land_blobs={land}")
    if report.get("skipped"):
        print(f"skipped {len(report['skipped'])} maps")
    if report.get("generationFailures"):
        print(f"generation failures {len(report['generationFailures'])}")
    print(f"wrote {args.out}")
    print(f"wrote {args.markdown}")
    return 1 if report.get("generationFailures") else 0


if __name__ == "__main__":
    raise SystemExit(main())
