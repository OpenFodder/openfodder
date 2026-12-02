#!/usr/bin/env python3
"""Compare generated grammar-map metadata against mined official target packs."""

from __future__ import annotations

import argparse
import glob
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "Tools" / "Lib"))
sys.path.insert(0, str(REPO / "Tools" / "Corpus"))

from cf1_loader import load_map  # noqa: E402
from tile_semantics import build_semantics  # noqa: E402
import TacticsAudit as tactics_audit  # noqa: E402

DEFAULT_TARGET_PACK = REPO / "Documentation" / "RandomMapGenerator_TargetPack.json"
DEFAULT_OUT = REPO / "Documentation" / "Generated" / "RandomMapGenerator_GrammarValidation.json"
DEFAULT_MD = REPO / "Documentation" / "Generated" / "RandomMapGenerator_GrammarValidation.md"
DEFAULT_GLOB = str(REPO / "MapDumps" / "GrammarSmoke" / "*_4m.mapgen.json")


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPO).as_posix()
    except ValueError:
        return path.as_posix()


def get_path(value: Any, *keys: str, default: Any = None) -> Any:
    current = value
    for key in keys:
        if not isinstance(current, dict) or key not in current:
            return default
        current = current[key]
    return current


def number(value: Any) -> float | None:
    if value is None:
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if result != result:
        return None
    return result


def stat_range(stats: dict[str, Any] | None, key: str) -> list[float] | None:
    if not isinstance(stats, dict):
        return None
    values = stats.get(key)
    if not isinstance(values, list) or len(values) < 2:
        return None
    low = number(values[0])
    high = number(values[1])
    if low is None or high is None:
        return None
    if high < low:
        low, high = high, low
    return [low, high]


def range_contains(bounds: list[float] | None, value: float, tolerance: float = 0.0) -> bool:
    if not bounds:
        return False
    return (bounds[0] - tolerance) <= value <= (bounds[1] + tolerance)


def classify_range(value: float | None, stats: dict[str, Any] | None, tolerance: float = 0.0) -> tuple[str, str]:
    if value is None:
        return "missing_value", "generated_value_missing"
    target = stat_range(stats, "targetRange")
    wide = stat_range(stats, "wideRange")
    observed = stat_range(stats, "observedRange")
    if observed is None and isinstance(stats, dict):
        low = number(stats.get("min"))
        high = number(stats.get("max"))
        if low is not None and high is not None:
            if high < low:
                low, high = high, low
            observed = [low, high]
    if range_contains(target, value, 0.0):
        return "pass", ""
    if tolerance > 0.0 and range_contains(target, value, tolerance):
        return "pass", "within_generated_cell_tolerance"
    if range_contains(wide, value, 0.0):
        return "warn", "outside_target_inside_wide"
    if tolerance > 0.0 and range_contains(wide, value, tolerance):
        return "warn", "outside_target_inside_wide_cell_tolerance"
    if range_contains(observed, value, 0.0):
        return "warn", "outside_wide_inside_observed"
    if tolerance > 0.0 and range_contains(observed, value, tolerance):
        return "warn", "outside_wide_inside_observed_cell_tolerance"
    if target or wide:
        return "fail", "outside_official_range"
    return "no_target", "target_range_missing"


def add_range_check(
    checks: list[dict[str, Any]],
    category: str,
    metric: str,
    value: Any,
    stats: dict[str, Any] | None,
    source: str,
    tolerance: float = 0.0,
) -> None:
    numeric = number(value)
    status, reason = classify_range(numeric, stats, tolerance)
    checks.append(
        {
            "category": category,
            "metric": metric,
            "status": status,
            "reason": reason,
            "value": numeric,
            "targetRange": stat_range(stats, "targetRange"),
            "wideRange": stat_range(stats, "wideRange"),
            "observedRange": stat_range(stats, "observedRange")
            or ([number(stats.get("min")), number(stats.get("max"))] if isinstance(stats, dict) else None),
            "source": source,
            "tolerance": round(tolerance, 8) if tolerance > 0 else 0,
        }
    )


def add_boolean_check(
    checks: list[dict[str, Any]],
    category: str,
    metric: str,
    passed: bool,
    reason: str,
    source: str,
    details: dict[str, Any] | None = None,
) -> None:
    checks.append(
        {
            "category": category,
            "metric": metric,
            "status": "pass" if passed else "fail",
            "reason": "" if passed else reason,
            "value": bool(passed),
            "source": source,
            "details": details or {},
        }
    )


def add_status_check(
    checks: list[dict[str, Any]],
    category: str,
    metric: str,
    status: str,
    reason: str,
    value: Any,
    source: str,
    details: dict[str, Any] | None = None,
) -> None:
    checks.append(
        {
            "category": category,
            "metric": metric,
            "status": status,
            "reason": reason,
            "value": value,
            "source": source,
            "details": details or {},
        }
    )


def selected_metric(plan: dict[str, Any], *keys: str) -> float | None:
    metric = get_path(plan, *keys, default=None)
    if isinstance(metric, dict):
        return number(metric.get("selected"))
    return number(metric)


def route_screen_counts(sequence: list[dict[str, Any]]) -> Counter:
    counts: Counter = Counter()
    for screen in sequence:
        screen_type = str(screen.get("screenType") or "")
        if screen_type:
            counts[screen_type] += 1
    return counts


def resolve_artifact_path(metadata_path: Path, raw_path: Any, suffix: str) -> Path | None:
    candidates: list[Path] = []

    name = metadata_path.name
    if name.endswith(".mapgen.json"):
        candidates.append(metadata_path.with_name(name[: -len(".mapgen.json")] + suffix))
    else:
        candidates.append(metadata_path.with_suffix(suffix))

    if raw_path:
        candidates.append(Path(str(raw_path)))

    for candidate in candidates:
        if candidate.is_file():
            return candidate
        if not candidate.is_absolute():
            rooted = (REPO / candidate).resolve()
            if rooted.is_file():
                return rooted
    return None


def live_map_metrics(map_path: Path | None) -> dict[str, Any]:
    if not map_path:
        return {
            "ok": False,
            "reason": "map_artifact_missing",
        }

    world = load_map(map_path)
    if not world:
        return {
            "ok": False,
            "reason": "map_load_failed",
            "mapPath": rel(map_path),
        }

    semantics = build_semantics(world["prefix"], world.get("sub_variant") or "sub0")
    visual_counts: Counter = Counter()
    passability_counts: Counter = Counter()
    swap_tile_count = 0
    breakable_walkable_tile_count = 0

    for row in world["tiles"]:
        for tile in row:
            tile_id = int(tile) & 0x1FF
            visual_counts[semantics.visual_class(tile_id)] += 1
            passability = semantics.passability_class(tile_id)
            passability_counts[passability] += 1
            if semantics.swap_target(tile_id) is not None:
                swap_tile_count += 1
                if semantics.dry_passable(tile_id):
                    breakable_walkable_tile_count += 1

    total = max(1, int(world["width"]) * int(world["height"]))
    return {
        "ok": True,
        "mapPath": rel(map_path),
        "prefix": world["prefix"],
        "subVariant": world.get("sub_variant") or "sub0",
        "width": int(world["width"]),
        "height": int(world["height"]),
        "cellCount": total,
        "visualFractions": {key: round(visual_counts.get(key, 0) / total, 6) for key in sorted(visual_counts)},
        "passabilityFractions": {
            key: round(passability_counts.get(key, 0) / total, 6) for key in sorted(passability_counts)
        },
        "dynamicTerrain": {
            "swapTileCount": swap_tile_count,
            "breakableWalkableTileCount": breakable_walkable_tile_count,
            "nonWalkableSwapTileCount": swap_tile_count - breakable_walkable_tile_count,
        },
    }


def live_sprite_metrics(spt_path: Path | None, map_metrics: dict[str, Any]) -> dict[str, Any]:
    if not spt_path:
        return {
            "ok": False,
            "reason": "spt_artifact_missing",
        }
    if not map_metrics.get("ok"):
        return {
            "ok": False,
            "reason": "map_artifact_required_for_spt_parse",
            "sptPath": rel(spt_path),
        }

    records = tactics_audit.parse_spt(
        spt_path,
        int(map_metrics.get("width") or 0),
        int(map_metrics.get("height") or 0),
    )
    groups, type_counts = tactics_audit.classify_sprites(records)
    roles, role_counts = tactics_audit.classify_sprite_roles(records)
    mission_goal_roles = [
        "mobile_enemies",
        "enemy_turrets",
        "enemy_vehicles",
        "enemy_helicopters",
        "objective_doors",
        "civilian_doors",
        "hostages",
        "extraction",
        "civilians",
    ]
    return {
        "ok": True,
        "sptPath": rel(spt_path),
        "recordCount": len(records),
        "spriteGroups": {key: len(value) for key, value in groups.items() if value},
        "spriteRoles": role_counts,
        "spriteTypes": type_counts,
        "missionGoalCount": sum(int(role_counts.get(role, 0)) for role in mission_goal_roles),
    }


def live_route_metrics(context: dict[str, Any], sprite_metrics: dict[str, Any]) -> dict[str, Any]:
    path_roles = context.get("pathRoles") or {}
    plan = context.get("grammarPlan") or {}
    flow = context.get("campaignFlowPlan") or {}
    validation_counts = get_path(context, "liveValidation", "counts", default={}) or {}
    objective_support = get_path(context, "liveValidation", "objectiveSupport", default={}) or {}
    route_length = number(flow.get("routeLength"))
    if route_length is None:
        route_length = number(get_path(context, "metrics", "paths", "totalLength", default=None))

    objective_count = number(sprite_metrics.get("missionGoalCount"))
    if objective_count is None:
        objective_count = number(objective_support.get("enemyBuildings"))
    if objective_count is None:
        objective_count = number(validation_counts.get("totalStructures"))

    return {
        "routeLength": route_length,
        "legCount": number(get_path(plan, "intent", "routeShape", "legCountTarget", default=None))
        or number(flow.get("routeSiteCount")),
        "branchPointCount": number(get_path(path_roles, "spur", "count", default=0))
        + number(get_path(path_roles, "dead_end", "count", default=0)),
        "objectiveTargetCount": objective_count,
        "pathRoleCounts": {
            key: int((value or {}).get("count") or 0)
            for key, value in path_roles.items()
            if isinstance(value, dict)
        },
        "campaignFlowPlan": flow,
    }


def add_live_checks(
    checks: list[dict[str, Any]],
    metadata_path: Path,
    metadata: dict[str, Any],
    context: dict[str, Any],
    plan: dict[str, Any],
    profile_targets: dict[str, Any],
) -> dict[str, Any]:
    map_path = resolve_artifact_path(metadata_path, metadata.get("mapPath"), ".map")
    spt_path = resolve_artifact_path(metadata_path, get_path(metadata, "output", "sptPath", default=None), ".spt")
    map_metrics = live_map_metrics(map_path)
    sprite_metrics = live_sprite_metrics(spt_path, map_metrics)
    route_metrics = live_route_metrics(context, sprite_metrics)

    top_materialization_mode = plan.get("materializationMode")
    stage_materialization_mode = get_path(plan, "materialization", "materializationMode", default=None)
    live_construction_owner = get_path(plan, "liveMaterialization", "liveConstructionOwner", default=None)
    live_terrain_mode = get_path(plan, "liveMaterialization", "terrainMode", default=None)
    add_boolean_check(
        checks,
        "live_materialization",
        "grammar_owned_live_output",
        top_materialization_mode != "legacy_fallback_scaffold",
        "live_output_still_uses_legacy_fallback_scaffold",
        "grammarPlan.materializationMode",
        {
            "topLevelMode": top_materialization_mode,
            "stageMode": stage_materialization_mode,
            "mapPath": map_metrics.get("mapPath"),
            "sptPath": sprite_metrics.get("sptPath"),
        },
    )
    add_boolean_check(
        checks,
        "live_materialization",
        "grammar_live_construction_owner",
        live_construction_owner == "official_grammar",
        "live_construction_owner_not_official_grammar",
        "grammarPlan.liveMaterialization.liveConstructionOwner",
        {
            "liveConstructionOwner": live_construction_owner,
            "topLevelMode": top_materialization_mode,
            "stageMode": stage_materialization_mode,
        },
    )
    add_boolean_check(
        checks,
        "live_materialization",
        "not_legacy_terrain_mode",
        live_terrain_mode != "legacy_context_tile_layer"
        and top_materialization_mode != "grammar_live_sprite_plan_over_legacy_terrain",
        "live_terrain_mode_still_legacy",
        "grammarPlan.liveMaterialization.terrainMode",
        {
            "terrainMode": live_terrain_mode,
            "topLevelMode": top_materialization_mode,
        },
    )
    add_boolean_check(
        checks,
        "live_artifacts",
        "map_readable",
        bool(map_metrics.get("ok")),
        map_metrics.get("reason") or "map_artifact_unreadable",
        "metadata.mapPath",
        {"mapPath": rel(map_path) if map_path else None},
    )
    add_boolean_check(
        checks,
        "live_artifacts",
        "spt_readable",
        bool(sprite_metrics.get("ok")),
        sprite_metrics.get("reason") or "spt_artifact_unreadable",
        "metadata.output.sptPath",
        {"sptPath": rel(spt_path) if spt_path else None},
    )

    if map_metrics.get("ok"):
        composition_targets = get_path(profile_targets, "composition", "terrainComposition", default={}) or {}
        visual_targets = composition_targets.get("visualFractions") or {}
        visual_fractions = map_metrics.get("visualFractions") or {}
        cell_tolerance = (1.0 / max(1, int(map_metrics.get("cellCount") or 1))) + 0.000001
        for visual in ["land", "water", "tree", "building", "cliff", "decor", "other"]:
            if visual in visual_targets:
                add_range_check(
                    checks,
                    "live_composition",
                    "visual_fraction:" + visual,
                    visual_fractions.get(visual, 0),
                    visual_targets.get(visual),
                    "map.tiles.visualFractions." + visual,
                    cell_tolerance,
                )

        passability_targets = composition_targets.get("passabilityFractions") or {}
        passability_fractions = map_metrics.get("passabilityFractions") or {}
        for passability in sorted(passability_targets):
            add_range_check(
                checks,
                "live_passability",
                "passability_fraction:" + passability,
                passability_fractions.get(passability, 0),
                passability_targets.get(passability),
                "map.tiles.passabilityFractions." + passability,
                cell_tolerance,
            )

        dynamic_metrics = map_metrics.get("dynamicTerrain") or {}
        dynamic_targets = get_path(profile_targets, "dynamicTerrain", default={}) or {}
        for metric, target_key in [
            ("swapTileCount", "swapTileCount"),
            ("breakableWalkableTileCount", "breakableWalkableTileCount"),
            ("nonWalkableSwapTileCount", "nonWalkableSwapTileCount"),
        ]:
            add_range_check(
                checks,
                "live_dynamic_terrain",
                metric,
                dynamic_metrics.get(metric),
                dynamic_targets.get(target_key),
                "map.tiles.dynamicTerrain." + metric,
            )

    if sprite_metrics.get("ok"):
        role_targets = get_path(profile_targets, "styleSpriteRoles", "roleCounts", default={}) or {}
        placement_role_targets = get_path(profile_targets, "spriteRolePlacement", "roles", default={}) or {}
        role_counts = sprite_metrics.get("spriteRoles") or {}
        role_map_count = number(get_path(profile_targets, "styleSpriteRoles", "n", default=0)) or 0
        for role in [
            "players",
            "mobile_enemies",
            "enemy_turrets",
            "enemy_vehicles",
            "enemy_helicopters",
            "human_vehicles",
            "human_helicopters",
            "objective_doors",
            "civilian_doors",
            "hostages",
            "extraction",
            "civilians",
            "pickups",
            "hazards",
            "callpads",
            "decor",
        ]:
            if role not in role_targets:
                continue
            generated_count = int(role_counts.get(role, 0))
            target_seen_count = number(role_targets.get(role, {}).get("n")) or 0
            if generated_count == 0 and role_map_count > 0 and target_seen_count < role_map_count * 0.5:
                add_boolean_check(
                    checks,
                    "live_sprite_roles",
                    role + "_optional_absent",
                    True,
                    "",
                    "spt.spriteRoles." + role,
                    {
                        "sourceMapsWithRole": target_seen_count,
                        "profileSourceMaps": role_map_count,
                    },
                )
                continue
            role_stats = get_path(placement_role_targets, role, "count", default=None) or role_targets.get(role)
            add_range_check(
                checks,
                "live_sprite_roles",
                role,
                generated_count,
                role_stats,
                "spt.spriteRoles." + role,
            )

    add_range_check(
        checks,
        "live_mission_flow",
        "route_length",
        route_metrics.get("routeLength"),
        get_path(profile_targets, "missionFlow", "routeLength", default=None),
        "campaignFlowPlan.routeLength",
    )
    add_range_check(
        checks,
        "live_mission_flow",
        "leg_count",
        route_metrics.get("legCount"),
        get_path(profile_targets, "missionFlow", "legCount", default=None),
        "campaignFlowPlan.routeSiteCount",
    )
    add_range_check(
        checks,
        "live_mission_flow",
        "branch_count",
        route_metrics.get("branchPointCount"),
        get_path(profile_targets, "missionFlow", "branchPointCount", default=None),
        "pathRoles.spur.count + pathRoles.dead_end.count",
    )
    add_range_check(
        checks,
        "live_mission_flow",
        "objective_target_count",
        route_metrics.get("objectiveTargetCount"),
        get_path(profile_targets, "objectiveInteraction", "objectiveCount", default=None),
        "spt.missionGoalCount",
    )

    return {
        "map": map_metrics,
        "sprites": sprite_metrics,
        "route": route_metrics,
        "materializationMode": top_materialization_mode,
        "stageMaterializationMode": stage_materialization_mode,
        "liveConstructionOwner": live_construction_owner,
        "terrainMode": live_terrain_mode,
    }


def compare_metadata(path: Path, target_pack: dict[str, Any]) -> dict[str, Any]:
    metadata = load_json(path)
    context = metadata.get("context") or {}
    plan = context.get("grammarPlan") or {}
    profile_name = plan.get("targetPackProfileName") or context.get("profile") or plan.get("profileName")
    profile_targets = get_path(target_pack, "profiles", profile_name, "targets", default={}) or {}
    checks: list[dict[str, Any]] = []

    route_plan = plan.get("routePlan") or {}
    route_metrics = route_plan.get("routeMetrics") or {}
    screen_plan = plan.get("screenPlan") or {}
    screen_sequence = screen_plan.get("sequence") or []
    sprite_plan = plan.get("spritePlan") or {}
    role_counts = sprite_plan.get("roleCounts") or {}
    objective_plan = plan.get("objectivePlan") or {}
    dynamic_plan = plan.get("dynamicTerrainPlan") or {}
    semantic = plan.get("semanticTerrain") or {}
    materialization = plan.get("materialization") or {}
    grammar_validation = plan.get("validation") or {}

    add_boolean_check(
        checks,
        "grammar_validation",
        "hard_gates",
        get_path(grammar_validation, "counts", "hardFailureCount", default=1) == 0,
        "grammar_hard_gate_failed",
        "grammarPlan.validation.hardGates",
        {"hardGateCount": get_path(grammar_validation, "counts", "hardGateCount", default=0)},
    )
    style_outlier_count = get_path(grammar_validation, "counts", "styleOutlierCount", default=0)
    stage_outlier_count = get_path(grammar_validation, "counts", "stageOutlierCount", default=0)
    add_status_check(
        checks,
        "grammar_validation",
        "style_outliers",
        "pass" if style_outlier_count == 0 and stage_outlier_count == 0 else "warn",
        "" if style_outlier_count == 0 and stage_outlier_count == 0 else "grammar_style_or_stage_outlier",
        style_outlier_count == 0 and stage_outlier_count == 0,
        "grammarPlan.validation.styleScores",
        {
            "styleOutlierCount": style_outlier_count,
            "stageOutlierCount": stage_outlier_count,
        },
    )

    add_range_check(
        checks,
        "mission_flow",
        "route_length",
        route_metrics.get("plannedRouteLength"),
        get_path(profile_targets, "missionFlow", "routeLength", default=None),
        "routePlan.routeMetrics.plannedRouteLength",
    )
    add_range_check(
        checks,
        "mission_flow",
        "leg_count",
        get_path(plan, "intent", "routeShape", "legCountTarget", default=route_metrics.get("legCount")),
        get_path(profile_targets, "missionFlow", "legCount", default=None),
        "intent.routeShape.legCountTarget",
    )
    add_range_check(
        checks,
        "mission_flow",
        "branch_count",
        len(route_plan.get("branches") or []),
        get_path(profile_targets, "missionFlow", "branchPointCount", default=None),
        "routePlan.branches",
    )
    add_range_check(
        checks,
        "mission_flow",
        "objective_target_count",
        len(objective_plan.get("objectives") or []),
        get_path(profile_targets, "objectiveInteraction", "objectiveCount", default=None),
        "objectivePlan.objectives",
    )

    add_range_check(
        checks,
        "viewport_pacing",
        "screens_per_map",
        get_path(screen_plan, "screenBudget", "plannedTotalScreens", default=len(screen_sequence)),
        get_path(profile_targets, "viewportPacing", "screensPerMap", default=None),
        "screenPlan.screenBudget.plannedTotalScreens",
    )
    generated_screen_counts = route_screen_counts(screen_sequence)
    target_screen_counts = get_path(profile_targets, "viewportPacing", "screenTypeCounts", default={}) or {}
    for screen_type, count in generated_screen_counts.most_common():
        if screen_type in target_screen_counts:
            add_range_check(
                checks,
                "viewport_pacing",
                "screen_type:" + screen_type,
                count,
                target_screen_counts.get(screen_type),
                "screenPlan.sequence[].screenType",
            )

    role_target_names = {
        "enemies": "mobile_enemies",
        "pickups": "pickups",
        "vehicles": "human_vehicles",
        "helicopters": "human_helicopters",
        "hostages": "hostages",
        "civilians": "civilians",
        "extraction": "extraction",
        "hazards": "hazards",
        "callpads": "callpads",
        "decor": "decor",
    }
    role_targets = get_path(profile_targets, "styleSpriteRoles", "roleCounts", default={}) or {}
    placement_role_targets = get_path(profile_targets, "spriteRolePlacement", "roles", default={}) or {}
    role_map_count = number(get_path(profile_targets, "styleSpriteRoles", "n", default=0)) or 0
    for generated_role, target_role in role_target_names.items():
        if target_role in role_targets:
            generated_count = role_counts.get(generated_role, 0)
            target_seen_count = number(role_targets.get(target_role, {}).get("n")) or 0
            if generated_count == 0 and role_map_count > 0 and target_seen_count < role_map_count * 0.5:
                add_boolean_check(
                    checks,
                    "sprite_roles",
                    generated_role + "_optional_absent",
                    True,
                    "",
                    "spritePlan.roleCounts." + generated_role,
                    {
                        "targetRole": target_role,
                        "sourceMapsWithRole": target_seen_count,
                        "profileSourceMaps": role_map_count,
                    },
                )
                continue
            role_stats = get_path(placement_role_targets, generated_role, "count", default=None) or role_targets.get(target_role)
            add_range_check(
                checks,
                "sprite_roles",
                generated_role,
                generated_count,
                role_stats,
                "spritePlan.roleCounts." + generated_role,
            )

    add_range_check(
        checks,
        "dynamic_terrain",
        "swap_tile_count",
        dynamic_plan.get("plannedSwapTileCount"),
        get_path(profile_targets, "dynamicTerrain", "swapTileCount", default=None),
        "dynamicTerrainPlan.plannedSwapTileCount",
    )

    composition_targets = get_path(profile_targets, "composition", "terrainComposition", default={}) or {}
    visual_targets = composition_targets.get("visualFractions") or {}
    visual_plan = get_path(semantic, "layers", "ground", "compositionTargets", "visualFractions", default={}) or {}
    for visual in ["land", "water", "tree", "building", "cliff", "decor", "other"]:
        if visual in visual_targets:
            add_range_check(
                checks,
                "composition",
                "visual_fraction:" + visual,
                selected_metric(visual_plan, visual),
                visual_targets.get(visual),
                "semanticTerrain.layers.ground.compositionTargets.visualFractions." + visual,
            )

    open_targets = get_path(profile_targets, "spatialGrammar", "openGround", default={}) or {}
    open_plan = get_path(semantic, "layers", "ground", "openGroundTargets", default={}) or {}
    for metric in ["clearingCount", "corridorWidth", "routePlainSegments", "routePlainInterruptionRate"]:
        if metric in open_targets:
            add_range_check(
                checks,
                "spatial_grammar",
                metric,
                selected_metric(open_plan, metric),
                open_targets.get(metric),
                "semanticTerrain.layers.ground.openGroundTargets." + metric,
            )

    exact_targets = get_path(profile_targets, "exactTileGrammar", default={}) or {}
    add_boolean_check(
        checks,
        "exact_tile_grammar",
        "feature_recipes",
        len(materialization.get("featureRecipes") or []) > 0,
        "exact_feature_recipes_missing",
        "materialization.featureRecipes",
        {"targetFeatureCount": len((exact_targets.get("features") or {}).keys())},
    )
    add_boolean_check(
        checks,
        "exact_tile_grammar",
        "transition_recipes",
        len(materialization.get("transitionRecipes") or []) > 0,
        "exact_transition_recipes_missing",
        "materialization.transitionRecipes",
        {"targetTransitionCount": len((exact_targets.get("transitionSequences") or {}).keys())},
    )
    add_boolean_check(
        checks,
        "exact_tile_grammar",
        "route_phase_recipes",
        len(materialization.get("routePhaseRecipes") or []) >= 5,
        "exact_route_phase_recipes_missing",
        "materialization.routePhaseRecipes",
        {"targetRoutePhaseCount": len((exact_targets.get("routePhases") or {}).keys())},
    )

    live_metrics = add_live_checks(checks, path, metadata, context, plan, profile_targets)

    failures = [item for item in checks if item["status"] == "fail"]
    warnings = [item for item in checks if item["status"] in ("warn", "missing_value")]
    reason_counts = Counter(item["reason"] for item in failures + warnings if item.get("reason"))

    return {
        "metadataPath": rel(path),
        "profile": profile_name,
        "terrainVariant": plan.get("terrainVariant"),
        "requestedSeed": context.get("requestedSeed") or metadata.get("random", {}).get("requestedSeed"),
        "selectedSeed": context.get("selectedSeed") or metadata.get("random", {}).get("selectedSeed"),
        "selectedAttempt": context.get("selectedAttempt") or metadata.get("random", {}).get("selectedAttempt"),
        "status": "fail" if failures else ("warn" if warnings else "pass"),
        "checkCount": len(checks),
        "failureCount": len(failures),
        "warningCount": len(warnings),
        "topReasons": [{"reason": reason, "count": count} for reason, count in reason_counts.most_common()],
        "liveMetrics": live_metrics,
        "checks": checks,
    }


def build_report(paths: list[Path], target_pack: dict[str, Any]) -> dict[str, Any]:
    generated = [compare_metadata(path, target_pack) for path in paths]
    status_counts = Counter(item["status"] for item in generated)
    profile_counts = Counter(item["profile"] for item in generated)
    reason_counts: Counter = Counter()
    category_counts: dict[str, Counter] = defaultdict(Counter)
    materialization_counts: Counter = Counter()

    for item in generated:
        materialization_counts[item.get("liveMetrics", {}).get("materializationMode") or "unknown"] += 1
        for reason in item["topReasons"]:
            reason_counts[reason["reason"]] += reason["count"]
        for check in item["checks"]:
            category_counts[check["category"]][check["status"]] += 1

    return {
        "schema": 1,
        "summary": {
            "inputCount": len(paths),
            "statusCounts": dict(status_counts),
            "profileCounts": dict(profile_counts),
            "overallStatus": "fail"
            if status_counts.get("fail")
            else ("warn" if status_counts.get("warn") else "pass"),
            "topReasons": [{"reason": reason, "count": count} for reason, count in reason_counts.most_common(12)],
            "categoryStatusCounts": {
                category: dict(counts) for category, counts in sorted(category_counts.items())
            },
            "materializationModeCounts": dict(materialization_counts),
            "targetPack": rel(DEFAULT_TARGET_PACK),
        },
        "generatedMaps": generated,
    }


def write_markdown(report: dict[str, Any], path: Path) -> None:
    lines = [
        "# Random Map Generator Grammar Validation",
        "",
        "Generated grammar-map metadata and final live `.map`/`.spt` artifacts compared against the mined official target pack.",
        "",
        f"Overall status: `{report['summary']['overallStatus']}`",
        "",
        "## Inputs",
        "",
        f"- Metadata files: `{report['summary']['inputCount']}`",
        f"- Target pack: `{report['summary']['targetPack']}`",
        "",
        "## Materialization Modes",
        "",
    ]
    for mode, count in sorted(report["summary"].get("materializationModeCounts", {}).items()):
        lines.append(f"- `{mode}`: {count}")

    lines.extend(
        [
            "",
        "## Per-Seed Results",
        "",
        "| Metadata | Profile | Seed | Status | Failures | Warnings | Top Reasons |",
        "| --- | --- | --- | --- | ---: | ---: | --- |",
        ]
    )

    for item in report["generatedMaps"]:
        reasons = ", ".join(reason["reason"] for reason in item["topReasons"][:3]) or "none"
        lines.append(
            "| {metadata} | {profile} | {seed} | {status} | {failures} | {warnings} | {reasons} |".format(
                metadata=item["metadataPath"],
                profile=item["profile"],
                seed=item.get("selectedSeed") or item.get("requestedSeed") or "",
                status=item["status"],
                failures=item["failureCount"],
                warnings=item["warningCount"],
                reasons=reasons,
            )
        )

    lines.extend(["", "## Category Status Counts", ""])
    lines.extend(["| Category | Pass | Warn | Fail | Missing/No Target |", "| --- | ---: | ---: | ---: | ---: |"])
    for category, counts in sorted(report["summary"]["categoryStatusCounts"].items()):
        lines.append(
            "| {category} | {pass_count} | {warn_count} | {fail_count} | {missing_count} |".format(
                category=category,
                pass_count=counts.get("pass", 0) + counts.get("in_range", 0),
                warn_count=counts.get("warn", 0),
                fail_count=counts.get("fail", 0) + counts.get("outlier", 0),
                missing_count=counts.get("missing_value", 0) + counts.get("no_target", 0),
            )
        )

    lines.extend(["", "## Top Reasons", ""])
    if report["summary"]["topReasons"]:
        for reason in report["summary"]["topReasons"]:
            lines.append(f"- `{reason['reason']}`: {reason['count']}")
    else:
        lines.append("- none")

    lines.extend(
        [
            "",
            "## Use",
            "",
            "Use failures and warnings as tuning input for `grammar_jungle`, `grammar_beach`, and `grammar_ice`. This report compares against official-map targets, not legacy generated maps.",
            "",
        ]
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def expand_inputs(patterns: list[str]) -> list[Path]:
    paths: list[Path] = []
    seen: set[Path] = set()
    for pattern in patterns:
        matches = glob.glob(pattern)
        if not matches:
            candidate = Path(pattern)
            if candidate.exists():
                matches = [str(candidate)]
        for match in matches:
            path = Path(match)
            resolved = path.resolve()
            if resolved not in seen:
                seen.add(resolved)
                paths.append(path)
    return sorted(paths)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="*", default=[DEFAULT_GLOB], help="Metadata files or glob patterns.")
    parser.add_argument("--target-pack", type=Path, default=DEFAULT_TARGET_PACK)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--markdown", type=Path, default=DEFAULT_MD)
    args = parser.parse_args()

    paths = expand_inputs(args.inputs)
    if not paths:
        raise SystemExit("No metadata files matched the supplied inputs.")

    target_pack = load_json(args.target_pack)
    report = build_report(paths, target_pack)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    write_markdown(report, args.markdown)

    print(
        "overall={overall} inputs={inputs} failures={failures} warnings={warnings}".format(
            overall=report["summary"]["overallStatus"],
            inputs=report["summary"]["inputCount"],
            failures=report["summary"]["statusCounts"].get("fail", 0),
            warnings=report["summary"]["statusCounts"].get("warn", 0),
        )
    )
    print(f"wrote {args.out}")
    print(f"wrote {args.markdown}")


if __name__ == "__main__":
    main()
