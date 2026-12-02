"""Summarize whether mined original-map data is ready to drive a new generator."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any


REPO = Path(__file__).resolve().parents[2]
TASK_RE = re.compile(r"^- \[(?P<mark>[ xX])\] \*\*(?P<id>\d+[a-z]?)\. (?P<title>.+?)\*\*")


def load_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8-sig"))


def rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPO).as_posix()
    except ValueError:
        return path.as_posix()


def pct(value: float | int | None) -> str:
    if value is None:
        return "n/a"
    return f"{float(value) * 100:.3f}%"


def markdown_table(rows: list[list[object]]) -> str:
    if not rows:
        return ""
    out = ["| " + " | ".join(str(item) for item in rows[0]) + " |"]
    out.append("| " + " | ".join("---" for _ in rows[0]) + " |")
    for row in rows[1:]:
        out.append("| " + " | ".join(str(item) for item in row) + " |")
    return "\n".join(out)


def task_statuses(path: Path) -> dict[str, dict[str, str]]:
    if not path.is_file():
        return {}
    tasks = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        match = TASK_RE.match(line)
        if not match:
            continue
        task_id = match.group("id")
        tasks[task_id] = {
            "title": match.group("title"),
            "status": "done" if match.group("mark").lower() == "x" else "open",
        }
    return tasks


def has_path(obj: dict[str, Any] | None, *keys: str) -> bool:
    current: Any = obj
    for key in keys:
        if not isinstance(current, dict) or key not in current:
            return False
        current = current[key]
    return bool(current)


def max_unknown_fraction(style: dict[str, Any] | None) -> float | None:
    if not style:
        return None
    variants = style.get("summary", {}).get("byTerrainVariant", {})
    values = [
        float(info.get("unknownCellFraction", 1.0))
        for info in variants.values()
        if isinstance(info, dict)
    ]
    return max(values) if values else None


def variant_unknowns(style: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    if not style:
        return {}
    out = {}
    for variant, info in sorted(style.get("summary", {}).get("byTerrainVariant", {}).items()):
        out[variant] = {
            "unknownCellFraction": info.get("unknownCellFraction"),
            "unknownCellCount": info.get("unknownCellCount"),
            "mappingConfidence": info.get("mappingConfidence"),
        }
    return out


def count_dynamic_pairs(style: dict[str, Any] | None) -> dict[str, int]:
    if not style:
        return {}
    out = {}
    variants = style.get("summary", {}).get("terrainDynamicTargets", {}).get("byTerrainVariant", {})
    for variant, info in variants.items():
        out[variant] = len(info.get("dynamicPairGrammar", []))
    return out


def resolve_repo_path(value: str | None) -> Path | None:
    if not value:
        return None
    path = Path(value)
    if not path.is_absolute():
        path = REPO / path
    return path


def grammar_materialization_summary(batch_evidence: dict[str, Any] | None) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "metadataDir": None,
        "metadataCount": 0,
        "modeCounts": {},
        "legacyFallbackCount": 0,
        "unknownCount": 0,
    }
    if not batch_evidence:
        return summary

    metadata_dir = resolve_repo_path(batch_evidence.get("mergedMetadataDir"))
    if metadata_dir is None:
        output_dir = resolve_repo_path(batch_evidence.get("outputDir"))
        if output_dir is not None:
            metadata_dir = output_dir / "maps"
    if metadata_dir is None or not metadata_dir.is_dir():
        return summary

    summary["metadataDir"] = rel(metadata_dir)
    for metadata_path in sorted(metadata_dir.glob("*.mapgen.json")):
        summary["metadataCount"] += 1
        text = metadata_path.read_text(encoding="utf-8-sig")
        match = re.search(r'"materializationMode"\s*:\s*"([^"]+)"', text)
        if not match:
            match = re.search(r'"runtimeTileLayerStatus"\s*:\s*"([^"]+)"', text)
        mode = match.group(1) if match else "unknown"
        mode_counts = summary["modeCounts"]
        mode_counts[mode] = mode_counts.get(mode, 0) + 1
        if mode == "legacy_fallback_scaffold":
            summary["legacyFallbackCount"] += 1
        if mode == "unknown":
            summary["unknownCount"] += 1
    return summary


def report_manifest(
    paths: dict[str, Path],
    style: dict[str, Any] | None,
    unknown: dict[str, Any] | None,
    structure: dict[str, Any] | None,
    compound: dict[str, Any] | None,
    exact: dict[str, Any] | None,
    viewport: dict[str, Any] | None,
    sprite: dict[str, Any] | None,
    advanced: dict[str, Any] | None,
    layer_inventory: dict[str, Any] | None,
    grammar_design: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    manifest = []
    if style:
        manifest.extend([
            {
                "name": "Original map style audit",
                "path": rel(paths["style"]),
                "usableForGenerator": True,
                "jsonPaths": [
                    "summary.byTerrainVariant",
                    "summary.compositionTargets",
                    "summary.spatialGrammarTargets",
                    "summary.spriteRoleTargets",
                    "summary.missionFlowTargets",
                    "summary.terrainDynamicTargets",
                    "summary.terrainDynamicTargets.*.dynamicPairGrammar",
                    "maps[].terrainComposition",
                    "maps[].missionFlow",
                    "maps[].terrainDynamics",
                    "maps[].spatialGrammar",
                    "maps[].spriteRoles",
                    "maps[].spriteRoleTypes",
                    "maps[].spriteRoleProximity",
                ],
            },
        ])
    if unknown:
        manifest.append({
            "name": "Unknown tile context audit",
            "path": rel(paths["unknown"]),
            "usableForGenerator": False,
            "jsonPaths": [
                "summary.byTerrainVariant.*.tiles[].recommendation",
                "summary.byTerrainVariant.*.tiles[].examples[].exactWindow5",
                "summary.byTerrainVariant.*.tiles[].contactSheet",
            ],
            "note": "Evidence for tile semantics and manual review. Not a generator target set by itself.",
        })
    if structure:
        manifest.append({
            "name": "Structure source audit",
            "path": rel(paths["structureSource"]),
            "usableForGenerator": True,
            "jsonPaths": [
                "summary.sourceDefinitions",
                "summary.spriteEnums.relevantStructureSprites",
                "summary.jsToTileGroups",
                "summary.cppToJs",
                "summary.originalUsage",
                "definitions.scanTemplates",
                "originalUsage.byTemplate",
                "structureTileInventory.byVariant",
            ],
            "note": "Source/TileGroups/runtime cross-check plus original-map stamp usage.",
        })
    if compound:
        manifest.append({
            "name": "Structure compound audit",
            "path": rel(paths["structureCompound"]),
            "usableForGenerator": True,
            "jsonPaths": [
                "summary.dedupe",
                "summary.structureCompoundTargets.byTerrainVariant",
                "summary.structureCompoundTargets.byPrimaryCategory",
                "summary.structureCompoundTargets.layoutTemplates",
                "maps[].compounds",
            ],
            "note": "Deduplicated source-priority structure occurrences, compound clusters, terrain context, and nearby tactical sprite offsets.",
        })
    if exact:
        manifest.append({
            "name": "Exact tile grammar audit",
            "path": rel(paths["exactTileGrammar"]),
            "usableForGenerator": True,
            "jsonPaths": [
                "summary.exactTileGrammarTargets.byTerrainVariant.*.features.*.motifWindows",
                "summary.exactTileGrammarTargets.byTerrainVariant.*.routePhases.*.motifWindows",
                "summary.exactTileGrammarTargets.byTerrainVariant.*.transitionSequences",
                "summary.exactTileGrammarTargets.byArchetype",
                "maps[].exactTileGrammar",
            ],
            "note": "Exact 5x5/7x7/9x9 tile-ID motifs plus transition sequences for terrain edges, route phases, structures, and objective arenas.",
        })
    if viewport:
        manifest.append({
            "name": "Viewport pacing audit",
            "path": rel(paths["viewportPacing"]),
            "usableForGenerator": True,
            "jsonPaths": [
                "summary.viewportPacingTargets.byTerrainVariant",
                "summary.viewportPacingTargets.byTerrainVariant.*.screenTypeTargets",
                "summary.viewportPacingTargets.byTerrainVariant.*.routeScreenTypeCounts",
                "summary.viewportPacingTargets.byArchetype",
                "maps[].viewportPacing.screens",
                "maps[].viewportPacing.routeScreenSequence",
            ],
            "note": "Viewport-sized screen mix, per-screen terrain/object targets, route screen sequences, and empty/uniform screen candidates.",
        })
    if sprite:
        manifest.append({
            "name": "Sprite semantics audit",
            "path": rel(paths["spriteSemantics"]),
            "usableForGenerator": True,
            "jsonPaths": [
                "summary.rawSptFormat",
                "summary.rawSptObserved",
                "summary.rolePlacementTargets",
                "summary.rolePlacementTargets.byTerrainVariant.*.roles",
                "summary.rolePlacementTargets.byTerrainVariant.*.pairOffsets",
                "maps[].spriteSemantics",
            ],
            "note": "Raw SPT field meaning plus role density, clustering, and offset targets for tactical sprite placement.",
        })
    if advanced:
        manifest.append({
            "name": "Advanced original map flow audit",
            "path": rel(paths["advancedFlow"]),
            "usableForGenerator": True,
            "jsonPaths": [
                "summary.subtileTacticalTerrainTargets",
                "summary.mobilityMissionFlowTargets",
                "summary.objectiveInteractionTargets",
                "summary.civilianDeliveryTargets",
                "summary.campaignProgressionTargets",
                "maps[].subtileTacticalTerrain",
                "maps[].mobilityMissionFlow",
                "maps[].objectiveInteractionReachability",
                "maps[].civilianNpcDeliveryFlow",
            ],
            "note": "Closes section 3 mining with HIT/BHT subcell ranges, mobility requirements, objective completion support, civilian delivery flow, and campaign bands.",
        })
    ice_profile = paths["iceTree"]
    if ice_profile.is_file():
        manifest.append({
            "name": "Ice tree style profile",
            "path": rel(ice_profile),
            "usableForGenerator": True,
            "jsonPaths": [
                "summary",
                "styleProfiles",
                "tileFrequency",
            ],
        })
    target_pack = paths["targetPack"]
    manifest.append({
        "name": "Compact generator target pack",
        "path": rel(target_pack),
        "usableForGenerator": target_pack.is_file(),
        "jsonPaths": ["pending" if not target_pack.is_file() else "profiles"],
        "note": "Required input for the replacement grammar generator. It should curate the mined reports into runtime-sized targets.",
    })
    if layer_inventory:
        manifest.append({
            "name": "Reusable layer inventory",
            "path": rel(paths["layerInventory"]),
            "usableForGenerator": True,
            "jsonPaths": [
                "summary.decision",
                "summary.branchPoint",
                "summary.tileSmoothingPolicy",
                "layers[].decision",
                "layers[].files",
                "layers[].nextAction",
            ],
            "note": "Task 4a: keep/improve/discard decisions for the replacement generator boundary.",
        })
    if grammar_design:
        manifest.append({
            "name": "Replacement grammar design",
            "path": rel(paths["grammarDesign"]),
            "usableForGenerator": True,
            "jsonPaths": [
                "summary.designDecision",
                "profiles",
                "coreDataModel",
                "pipelineStages",
                "validationModel",
            ],
            "note": "Task 4b: route/object/screen-first grammar design for grammar_jungle, grammar_beach, and grammar_ice.",
        })
    return manifest


def gate(
    key: str,
    status: str,
    generator_use: str,
    evidence: list[str],
    missing: list[str],
    next_tasks: list[str],
) -> dict[str, Any]:
    return {
        "key": key,
        "status": status,
        "generatorUse": generator_use,
        "evidence": evidence,
        "missing": missing,
        "nextTasks": next_tasks,
    }


def build_gates(
    style: dict[str, Any] | None,
    unknown: dict[str, Any] | None,
    structure: dict[str, Any] | None,
    compound: dict[str, Any] | None,
    exact: dict[str, Any] | None,
    viewport: dict[str, Any] | None,
    sprite: dict[str, Any] | None,
    advanced: dict[str, Any] | None,
    layer_inventory: dict[str, Any] | None,
    grammar_design: dict[str, Any] | None,
    tasks: dict[str, dict[str, str]],
    paths: dict[str, Path],
) -> list[dict[str, Any]]:
    unknown_max = max_unknown_fraction(style)
    visual_status = "pass" if unknown_max is not None and unknown_max <= 0.005 else "partial"
    dynamic_pairs = count_dynamic_pairs(style)
    dynamic_status = "pass" if dynamic_pairs and all(value > 0 for value in dynamic_pairs.values()) else "partial"
    target_pack_exists = paths["targetPack"].is_file()
    has_mobility = has_path(advanced, "summary", "mobilityMissionFlowTargets")
    has_objective_interaction = has_path(advanced, "summary", "objectiveInteractionTargets")
    has_civilian_flow = has_path(advanced, "summary", "civilianDeliveryTargets")
    has_subtile = has_path(advanced, "summary", "subtileTacticalTerrainTargets")
    has_campaign_progression = has_path(advanced, "summary", "campaignProgressionTargets")
    has_layer_inventory = bool(
        layer_inventory
        and layer_inventory.get("summary", {}).get("decision")
        and layer_inventory.get("layers")
    )
    has_grammar_design = bool(
        grammar_design
        and grammar_design.get("profiles")
        and grammar_design.get("pipelineStages")
    )
    batch_evidence = load_json(paths["batchEvidence"])
    grammar_validation = load_json(paths["grammarValidation"])
    smoke_summary = batch_evidence.get("smokeSummary", {}) if batch_evidence else {}
    comparison_summary = (
        batch_evidence.get("comparisonSummary", {})
        if batch_evidence
        else (grammar_validation.get("summary", {}) if grammar_validation else {})
    )
    batch_total = int(smoke_summary.get("total") or 0)
    batch_failed = int(smoke_summary.get("failed") or 0)
    comparison_inputs = int(comparison_summary.get("inputCount") or 0)
    comparison_failures = 0
    category_counts = comparison_summary.get("categoryStatusCounts", {}) if comparison_summary else {}
    if isinstance(category_counts, dict):
        for counts in category_counts.values():
            if isinstance(counts, dict):
                comparison_failures += int(counts.get("fail") or 0)
    has_validation_evidence = batch_total > 0 and comparison_inputs > 0
    full_batch_done = batch_total >= 300 and batch_failed == 0 and comparison_failures == 0
    materialization_summary = grammar_materialization_summary(batch_evidence)
    live_materialization_done = (
        materialization_summary["metadataCount"] >= 300
        and materialization_summary["legacyFallbackCount"] == 0
        and materialization_summary["unknownCount"] == 0
    )
    implementation_task_ids = ["4c", "4d", "4e", "4f", "4g", "4h", "4i", "4j", "4k", "4l"]
    validation_task_ids = ["4m", "4n", "4o", "4p"]
    implementation_done = all(tasks.get(task_id, {}).get("status") == "done" for task_id in implementation_task_ids)
    validation_done = all(tasks.get(task_id, {}).get("status") == "done" for task_id in validation_task_ids)
    implementation_open = [
        task_id
        for task_id in implementation_task_ids
        if tasks.get(task_id, {}).get("status") != "done"
    ]
    validation_open = [
        task_id
        for task_id in validation_task_ids
        if tasks.get(task_id, {}).get("status") != "done"
    ]

    gates = [
        gate(
            "visual_tile_semantics",
            visual_status,
            "Choose semantic terrain classes and keep style metrics trustworthy.",
            [
                f"{rel(paths['style'])}: summary.byTerrainVariant",
                f"max unknown fraction: {pct(unknown_max)}",
                f"{rel(paths['unknown'])}: rendered contact sheets and recommendations" if unknown else "unknown tile context audit missing",
            ],
            [] if visual_status == "pass" else ["Bring every scoped variant below 0.5% unknown visual cells."],
            ["3q"],
        ),
        gate(
            "composition_targets",
            "pass" if has_path(style, "summary", "compositionTargets") else "blocking",
            "Set per-variant ranges for terrain coverage, route length, object spacing, pickups, and plain-ground runs.",
            [f"{rel(paths['style'])}: summary.compositionTargets"],
            [] if has_path(style, "summary", "compositionTargets") else ["Build composition targets."],
            ["3a"],
        ),
        gate(
            "spatial_grammar_targets",
            "pass" if has_path(style, "summary", "spatialGrammarTargets") else "blocking",
            "Drive route phases, object context windows, clearings/corridors, terrain motifs, and blob morphology.",
            [f"{rel(paths['style'])}: summary.spatialGrammarTargets"],
            [] if has_path(style, "summary", "spatialGrammarTargets") else ["Build spatial grammar targets."],
            ["3b"],
        ),
        gate(
            "mission_flow_and_mobility",
            "pass" if has_mobility else "partial",
            "Choose ordered objectives, branch/return legs, and mobility requirements for map intent.",
            [
                f"{rel(paths['style'])}: summary.missionFlowTargets",
                f"{rel(paths['style'])}: maps[].missionFlow",
                f"{rel(paths['advancedFlow'])}: summary.mobilityMissionFlowTargets",
                f"{rel(paths['advancedFlow'])}: maps[].mobilityMissionFlow",
            ] if has_mobility else [f"{rel(paths['style'])}: summary.missionFlowTargets", f"{rel(paths['style'])}: maps[].missionFlow"],
            [] if has_mobility else ["Finish vehicle/skidoo/jump/helicopter mode modeling."],
            ["3j"],
        ),
        gate(
            "objective_interaction_reachability",
            "pass" if has_objective_interaction else "partial",
            "Make objective arenas completable, not merely reachable.",
            [
                f"{rel(paths['style'])}: maps[].missionFlow",
                f"{rel(paths['style'])}: objective truth uses runtime-completable targets",
                f"{rel(paths['advancedFlow'])}: summary.objectiveInteractionTargets",
                f"{rel(paths['advancedFlow'])}: maps[].objectiveInteractionReachability",
            ] if has_objective_interaction else [f"{rel(paths['style'])}: maps[].missionFlow", f"{rel(paths['style'])}: objective truth uses runtime-completable targets"],
            [] if has_objective_interaction else ["Weapon range, line-of-fire, rocket/grenade support, armed vehicle support, helicopter weapon support, and safe firing positions are not emitted as generator-facing targets."],
            ["3m"],
        ),
        gate(
            "civilian_npc_delivery_flow",
            "pass" if has_civilian_flow else "partial",
            "Generate civilian/NPC delivery missions as their own flow templates.",
            [
                f"{rel(paths['style'])}: maps[].missionFlow",
                f"{rel(paths['style'])}: mapm29 civilian delivery/breakable terrain classification",
                f"{rel(paths['advancedFlow'])}: summary.civilianDeliveryTargets",
                f"{rel(paths['advancedFlow'])}: maps[].civilianNpcDeliveryFlow",
            ] if has_civilian_flow else [f"{rel(paths['style'])}: maps[].missionFlow", f"{rel(paths['style'])}: mapm29 civilian delivery/breakable terrain classification"],
            [] if has_civilian_flow else ["Separate player route, civilian route, home-door route, support fire route, hostile pressure, and lowering/breakable-terrain delivery details are not emitted as generator-facing targets."],
            ["3n"],
        ),
        gate(
            "legacy_current_generator_audit",
            "optional",
            "Keep old current-generator reports only as optional diagnostics while replacing the high-level generator.",
            [rel(paths["generatedTactics"]) if paths["generatedTactics"].is_file() else "no current-generator diagnostic report"],
            [],
            [],
        ),
        gate(
            "objective_truth",
            "pass" if tasks.get("3k", {}).get("status") == "done" else "blocking",
            "Pick actual runtime-completable objective targets instead of campaign-text approximations.",
            [f"{rel(paths['style'])}: maps[].missionFlow.objectives", "RandomMapQualityTasks 3k"],
            [] if tasks.get("3k", {}).get("status") == "done" else ["Complete engine objective truth matching."],
            ["3k"],
        ),
        gate(
            "dynamic_terrain_grammar",
            dynamic_status,
            "Place SWP state pairs as authored objective/structure gates, destructible cover, and route unlocks.",
            [f"{rel(paths['style'])}: summary.terrainDynamicTargets.*.dynamicPairGrammar", f"pairs by variant: {dynamic_pairs}"],
            [] if dynamic_status == "pass" else ["Classify dynamic pairs for every active variant."],
            ["3o", "3r"],
        ),
        gate(
            "sprite_role_semantics",
            "pass" if has_path(style, "summary", "spriteRoleTargets") and has_path(sprite, "summary", "rawSptFormat") and has_path(sprite, "summary", "rolePlacementTargets") else ("partial" if has_path(style, "summary", "spriteRoleTargets") else "blocking"),
            "Place enemies, turrets, rockets, pickups, vehicles, doors, roofs, hostages, civilians, and extraction with role-specific offsets.",
            [
                f"{rel(paths['style'])}: summary.spriteRoleTargets",
                f"{rel(paths['style'])}: maps[].spriteRoles",
                f"{rel(paths['style'])}: maps[].spriteRoleProximity",
                f"{rel(paths['spriteSemantics'])}: summary.rawSptFormat",
                f"{rel(paths['spriteSemantics'])}: summary.rolePlacementTargets",
            ] if sprite else [f"{rel(paths['style'])}: summary.spriteRoleTargets", f"{rel(paths['style'])}: maps[].spriteRoles", f"{rel(paths['style'])}: maps[].spriteRoleProximity"],
            [] if has_path(sprite, "summary", "rawSptFormat") and has_path(sprite, "summary", "rolePlacementTargets") else ["Raw .spt behavior-bearing fields are not documented."],
            ["3d"],
        ),
        gate(
            "structure_compounds",
            "pass"
            if (
                has_path(structure, "summary", "originalUsage")
                and has_path(compound, "summary", "structureCompoundTargets", "byTerrainVariant")
                and has_path(compound, "summary", "structureCompoundTargets", "layoutTemplates")
            )
            else ("partial" if has_path(structure, "summary", "originalUsage") else "blocking"),
            "Generate structure footprints, doors/roofs, compounds, and nearby tactical objects before bulk terrain fill.",
            [
                f"{rel(paths['style'])}: summary.spatialGrammarTargets.*.structureArenas",
                f"{rel(paths['structureSource'])}: summary.cppToJs",
                f"{rel(paths['structureSource'])}: originalUsage.byTemplate",
                f"{rel(paths['structureCompound'])}: summary.structureCompoundTargets.layoutTemplates",
                f"{rel(paths['structureCompound'])}: maps[].compounds",
            ] if structure and compound else (
                [
                    f"{rel(paths['style'])}: summary.spatialGrammarTargets.*.structureArenas",
                    f"{rel(paths['structureSource'])}: summary.cppToJs",
                    f"{rel(paths['structureSource'])}: originalUsage.byTemplate",
                ]
                if structure
                else [f"{rel(paths['style'])}: summary.spatialGrammarTargets.*.structureArenas"]
            ),
            []
            if (
                has_path(structure, "summary", "originalUsage")
                and has_path(compound, "summary", "structureCompoundTargets", "byTerrainVariant")
                and has_path(compound, "summary", "structureCompoundTargets", "layoutTemplates")
            )
            else (
                ["Compound templates are not yet emitted as reusable generator templates.", "Need deduplicated source-priority structure occurrence targets and multi-structure compound clustering."]
                if structure
                else ["Exact structure footprints and door/roof sprite alignment are not mined.", "Compound templates are not yet emitted as reusable generator templates."]
            ),
            ["3i"],
        ),
        gate(
            "exact_tile_id_grammar",
            "pass"
            if (
                has_path(exact, "summary", "exactTileGrammarTargets", "byTerrainVariant")
                and has_path(exact, "summary", "exactTileGrammarTargets", "byArchetype")
            )
            else "blocking",
            "Render-authentic terrain transitions after semantic layout: tree edges, water banks, cliffs, beach/quicksand, grass corridors, and structures.",
            [
                f"{rel(paths['style'])}: summary.spatialGrammarTargets.*.terrainMotifs",
                f"{rel(paths['unknown'])}: exactWindow5 evidence" if unknown else "unknown tile exact-window evidence missing",
                f"{rel(paths['exactTileGrammar'])}: summary.exactTileGrammarTargets.byTerrainVariant",
                f"{rel(paths['exactTileGrammar'])}: summary.exactTileGrammarTargets.byArchetype",
            ] if exact else [
                f"{rel(paths['style'])}: summary.spatialGrammarTargets.*.terrainMotifs",
                f"{rel(paths['unknown'])}: exactWindow5 evidence" if unknown else "unknown tile exact-window evidence missing",
            ],
            []
            if (
                has_path(exact, "summary", "exactTileGrammarTargets", "byTerrainVariant")
                and has_path(exact, "summary", "exactTileGrammarTargets", "byArchetype")
            )
            else ["Corpus-wide exact tile-ID motif targets are still missing.", "Current motifs are visual-class based, not exact tile-ID sequences."],
            ["3e"],
        ),
        gate(
            "subtile_tactical_terrain",
            "pass" if has_subtile else "partial",
            "Keep routes and combat spaces valid at HIT/BHT subcell resolution, including water, drop, hazard, rough, and jump terrain.",
            [
                f"{rel(paths['style'])}: maps[].terrainComposition.hitFeatureFractions",
                f"{rel(paths['style'])}: route pathing uses HIT/BHT subcell paths",
                f"{rel(paths['advancedFlow'])}: summary.subtileTacticalTerrainTargets",
                f"{rel(paths['advancedFlow'])}: maps[].subtileTacticalTerrain",
            ] if has_subtile else [f"{rel(paths['style'])}: maps[].terrainComposition.hitFeatureFractions", f"{rel(paths['style'])}: route pathing uses HIT/BHT subcell paths"],
            [] if has_subtile else ["Subcell corridor width and hazard-edge target ranges are not emitted as first-class generator targets."],
            ["3f"],
        ),
        gate(
            "screen_scale_pacing",
            "pass"
            if has_path(viewport, "summary", "viewportPacingTargets", "byTerrainVariant")
            else "blocking",
            "Avoid maps that are statistically correct overall but boring per viewport.",
            [
                f"{rel(paths['viewportPacing'])}: summary.viewportPacingTargets.byTerrainVariant",
                f"{rel(paths['viewportPacing'])}: maps[].viewportPacing.screens",
                f"{rel(paths['viewportPacing'])}: maps[].viewportPacing.routeScreenSequence",
            ] if viewport else [],
            [] if has_path(viewport, "summary", "viewportPacingTargets", "byTerrainVariant") else ["Viewport-sized screen samples and screen-type targets are not mined."],
            ["3g"],
        ),
        gate(
            "campaign_progression",
            "pass" if has_campaign_progression else "partial",
            "Select difficulty bands and objective complexity when generating campaign-like sequences.",
            [
                f"{rel(paths['advancedFlow'])}: summary.campaignProgressionTargets",
            ] if has_campaign_progression else [],
            [] if has_campaign_progression else ["Early/mid/late progression targets are not mined. This only blocks campaign progression, not one-off map generation."],
            ["3h"],
        ),
        gate(
            "target_pack",
            "pass" if target_pack_exists else "blocking",
            "Provide a compact runtime-sized profile pack for the replacement grammar generator.",
            [rel(paths["targetPack"]) if target_pack_exists else "no compact generator target pack yet"],
            [] if target_pack_exists else ["Curate mined reports into grammar_jungle, grammar_beach, and grammar_ice targets."],
            ["4"],
        ),
        gate(
            "reusable_layers_plan",
            "pass" if has_layer_inventory else "blocking",
            "Keep reusable plumbing, especially tile smoothing/painters, while discarding the current high-level random layout core.",
            (
                [
                    f"{rel(paths['layerInventory'])}: summary.decision",
                    f"{rel(paths['layerInventory'])}: summary.branchPoint",
                    f"{rel(paths['layerInventory'])}: summary.tileSmoothingPolicy",
                    f"{rel(paths['layerInventory'])}: layers",
                ]
                if has_layer_inventory
                else [
                    "Reusable candidates: executable pipeline, save/load, rendering, validation shells, TileGroups exports, tile catalogs, structure stamps, smoothing/painters, path helpers, and batch/report tooling.",
                ]
            ),
            []
            if has_layer_inventory
            else [
                "Reusable/disposable layer inventory is not complete.",
                "Tile smoothing needs an explicit keep/improve plan tied to exact tile grammar and transition-sequence evidence.",
            ],
            ["4a"],
        ),
        gate(
            "replacement_grammar_design",
            "pass" if has_grammar_design else "blocking",
            "Design the new object/route-first authored-map grammar before implementation.",
            (
                [
                    f"{rel(paths['grammarDesign'])}: profiles",
                    f"{rel(paths['grammarDesign'])}: coreDataModel",
                    f"{rel(paths['grammarDesign'])}: pipelineStages",
                    f"{rel(paths['grammarDesign'])}: validationModel",
                ]
                if has_grammar_design
                else []
            ),
            []
            if has_grammar_design
            else [
                "Replacement grammar design is not written.",
                "The new path is not yet branched through grammar_jungle, grammar_beach, and grammar_ice profiles.",
            ],
            ["4b"],
        ),
        gate(
            "replacement_generator_implementation",
            "pass" if implementation_done else "blocking",
            "Implement grammar_jungle, grammar_beach, and grammar_ice through the replacement path.",
            (
                [
                    f"{rel(paths['grammarDesign'])}: summary.runtimeProfiles",
                    f"{rel(paths['layerInventory'])}: summary.branchPoint",
                ]
                if has_grammar_design and has_layer_inventory
                else []
            ),
            [] if implementation_done else ["Remaining grammar stages are not fully implemented in Run/Scripts/MapGen."],
            implementation_open,
        ),
        gate(
            "replacement_generator_validation",
            "pass" if (validation_done or full_batch_done) else "blocking",
            "Validate the new grammar generator against mined original-map targets, not against the legacy generator.",
            (
                [
                    f"{rel(paths['batchEvidence'])}: smokeSummary, comparisonSummary",
                    f"{rel(paths['grammarValidation'])}: summary.categoryStatusCounts",
                ]
                if has_validation_evidence
                else []
            ),
            (
                []
                if validation_done or full_batch_done
                else [
                    (
                        "Partial batch evidence exists, but the full 100-seed per-profile run "
                        f"is not complete yet ({batch_total}/300 maps recorded)."
                    )
                    if has_validation_evidence
                    else "Grammar-generated maps have not been run through the mined target comparison path."
                ]
            ),
            validation_open,
        ),
        gate(
            "live_grammar_materialization",
            "pass" if live_materialization_done else "partial",
            "Ensure accepted .map tiles, sprites, SWP states, and objective support are stamped from the grammar plan rather than only validated beside the legacy generator.",
            [
                f"metadata dir: {materialization_summary['metadataDir'] or 'missing'}",
                f"metadata files scanned: {materialization_summary['metadataCount']}",
                f"materialization modes: {materialization_summary['modeCounts']}",
            ],
            (
                []
                if live_materialization_done
                else [
                    "Final batch metadata still reports legacy_fallback_scaffold for live map construction.",
                    "Generated-vs-original comparison currently scores the grammar plan; add live-map metric comparison after grammar-owned stamping.",
                ]
            ),
            [] if live_materialization_done else ["5a", "5b", "5d"],
        ),
    ]
    return gates


def overall_status(gates: list[dict[str, Any]]) -> str:
    if any(gate["status"] == "blocking" for gate in gates):
        return "blocked_for_generator_replacement"
    if any(gate["status"] == "partial" for gate in gates):
        return "ready_for_prototype_not_replacement"
    return "ready_for_generator_replacement"


def next_sequence(gates: list[dict[str, Any]], tasks: dict[str, dict[str, str]]) -> list[dict[str, str]]:
    order = []
    open_tasks = {
        task
        for item in gates
        if item.get("status") != "pass"
        for task in item.get("nextTasks", [])
    }
    wanted = [
        ("3f", "Mine HIT/BHT sub-tile tactical terrain so narrow routes, hazards, drops, water crossings, and jump approaches can be generated safely."),
        ("3j", "Finish mobility-aware mission flow for vehicle, skidoo, jump, swim, helicopter, and breakable/lowering terrain requirements."),
        ("3m", "Mine objective interaction reachability so objectives are completable by weapons, vehicles, helicopters, and firing positions."),
        ("3n", "Mine civilian/NPC delivery flow as a separate map grammar."),
        ("4", "Build a compact generator-facing target pack from mined original-map reports."),
        ("4a", "Inventory reusable plumbing, explicitly keeping or improving tile smoothing/painters while discarding the old high-level layout core."),
        ("4b", "Design the replacement object/route-first authored-map grammar."),
        ("4c", "Add runtime target-pack data and grammar profiles for grammar_jungle, grammar_beach, and grammar_ice."),
        ("4d", "Scaffold the grammar core and serializable plan model."),
        ("4e", "Implement map intent, archetype, campaign-band, mobility, and rare-template selection."),
        ("4f", "Implement viewport and route-beat sequence planning from official 17x13 screen targets."),
        ("4g", "Implement route, branch, mobility, and HIT/BHT subcell-valid path planning."),
        ("4h", "Implement objective arenas, structures, compounds, and usable firing/support spaces."),
        ("4i", "Implement sprite, support, vehicle, hostage, civilian, and extraction placement."),
        ("4j", "Implement SWP dynamic-terrain grammar for destructible, lowering, bridge, and objective/route gate states."),
        ("4k", "Implement semantic terrain fill around gameplay objects using composition, spatial, and viewport targets."),
        ("4l", "Materialize exact tile IDs through reusable smoothing and exact tile grammar."),
        ("4m", "Implement grammar validation, retry, and per-seed outlier reporting."),
        ("4n", "Add generated-vs-original target comparison reports using the mined target pack."),
        ("4o", "Tune grammar_jungle, grammar_beach, and grammar_ice separately from validation evidence."),
        ("4p", "Validate with 100-seed batches and rendered review sets."),
        ("5a", "Replace the legacy campaign-builder handoff with grammar-owned live map stamping."),
        ("5b", "Extend generated-vs-original comparison so it scores live .map/.spt/SWP output, not only the grammar plan."),
        ("5d", "Run full 100-seed batches again after live grammar stamping is active."),
        ("3h", "Mine campaign progression bands after one-off grammar profiles are viable."),
    ]
    for task_id, reason in wanted:
        if tasks.get(task_id, {}).get("status") == "done":
            continue
        if task_id in open_tasks:
            order.append({"task": task_id, "reason": reason})
    return order


def build_report(args) -> dict[str, Any]:
    paths = {
        "style": args.style,
        "unknown": args.unknown,
        "structureSource": REPO / "Documentation" / "StructureSourceAudit.json",
        "structureCompound": REPO / "Documentation" / "StructureCompoundAudit.json",
        "exactTileGrammar": REPO / "Documentation" / "ExactTileGrammarAudit.json",
        "viewportPacing": REPO / "Documentation" / "ViewportPacingAudit.json",
        "spriteSemantics": REPO / "Documentation" / "SpriteSemanticsAudit.json",
        "advancedFlow": REPO / "Documentation" / "AdvancedOriginalMapFlowAudit.json",
        "tasks": args.tasks,
        "iceTree": REPO / "Documentation" / "IceTreeStyleProfile.json",
        "generatedTactics": REPO / "Documentation" / "RandomMapGenerator_GeneratedTacticsAudit.json",
        "targetPack": REPO / "Documentation" / "RandomMapGenerator_TargetPack.json",
        "layerInventory": REPO / "Documentation" / "RandomMapGenerator_LayerInventory.json",
        "grammarDesign": REPO / "Documentation" / "RandomMapGenerator_GrammarDesign.json",
        "batchEvidence": REPO / "Documentation" / "Generated" / "RandomMapGenerator_BatchEvidence.json",
        "grammarValidation": REPO / "Documentation" / "Generated" / "RandomMapGenerator_GrammarValidation.json",
    }
    style = load_json(paths["style"])
    unknown = load_json(paths["unknown"])
    structure = load_json(paths["structureSource"])
    compound = load_json(paths["structureCompound"])
    exact = load_json(paths["exactTileGrammar"])
    viewport = load_json(paths["viewportPacing"])
    sprite = load_json(paths["spriteSemantics"])
    advanced = load_json(paths["advancedFlow"])
    layer_inventory = load_json(paths["layerInventory"])
    grammar_design = load_json(paths["grammarDesign"])
    tasks = task_statuses(paths["tasks"])
    gates = build_gates(
        style,
        unknown,
        structure,
        compound,
        exact,
        viewport,
        sprite,
        advanced,
        layer_inventory,
        grammar_design,
        tasks,
        paths,
    )
    status = overall_status(gates)
    partial_keys = [item["key"] for item in gates if item["status"] == "partial"]
    if status == "ready_for_generator_replacement":
        answer = (
            "Official-map data, target pack, reusable-layer plan, grammar design, "
            "replacement grammar implementation, validation, generated-vs-original "
            "comparison, first tuning pass, and full 100-seed batch evidence are "
            "complete for grammar_jungle, grammar_beach, and grammar_ice."
        )
    elif status == "ready_for_prototype_not_replacement":
        if "live_grammar_materialization" in partial_keys:
            answer = (
                "Official-map data, target pack, reusable-layer plan, grammar design, "
                "grammar implementation, validation, comparison, tuning, and full batch "
                "evidence are complete, but live .map construction still reports "
                "legacy_fallback_scaffold. The work is heading in the right direction, "
                "but it is ready for prototype promotion only, not final generator replacement."
            )
        else:
            answer = (
                "Official-map data, target pack, reusable-layer plan, grammar design, "
                "and replacement grammar implementation are usable for prototype work, "
                "but at least one validation or evidence gate is still partial."
            )
    else:
        answer = (
            "Generator replacement is still blocked by one or more missing "
            "official-map data, implementation, validation, or batch-evidence gates."
        )
    return {
        "schema": 1,
        "summary": {
            "overallStatus": status,
            "answer": answer,
            "variantUnknowns": variant_unknowns(style),
            "dynamicPairCounts": count_dynamic_pairs(style),
            "blockingGateCount": sum(1 for item in gates if item["status"] == "blocking"),
            "partialGateCount": sum(1 for item in gates if item["status"] == "partial"),
            "passGateCount": sum(1 for item in gates if item["status"] == "pass"),
        },
        "generatorInputManifest": report_manifest(
            paths,
            style,
            unknown,
            structure,
            compound,
            exact,
            viewport,
            sprite,
            advanced,
            layer_inventory,
            grammar_design,
        ),
        "readinessGates": gates,
        "recommendedNextSequence": next_sequence(gates, tasks),
    }


def render_markdown(report: dict[str, Any]) -> str:
    summary = report["summary"]
    lines = [
        "# Generator Readiness Report",
        "",
        summary["answer"],
        "",
        f"Overall status: `{summary['overallStatus']}`",
        "",
        "## Gate Summary",
        "",
    ]
    rows = [["Gate", "Status", "Generator Use", "Missing", "Next"]]
    for item in report["readinessGates"]:
        missing = "; ".join(item.get("missing", [])) or "none"
        next_tasks = ", ".join(item.get("nextTasks", [])) or "none"
        rows.append([item["key"], item["status"], item["generatorUse"], missing, next_tasks])
    lines.append(markdown_table(rows))

    lines.extend(["", "## Generator Input Manifest", ""])
    manifest_rows = [["Dataset", "Usable", "Path", "JSON Paths"]]
    for item in report["generatorInputManifest"]:
        manifest_rows.append([
            item["name"],
            item["usableForGenerator"],
            item["path"],
            ", ".join(item.get("jsonPaths", [])),
        ])
    lines.append(markdown_table(manifest_rows))

    lines.extend(["", "## Current Coverage", ""])
    cov_rows = [["Variant", "Unknown Cells", "Unknown Fraction", "Confidence"]]
    for variant, info in report["summary"].get("variantUnknowns", {}).items():
        cov_rows.append([
            variant,
            info.get("unknownCellCount"),
            pct(info.get("unknownCellFraction")),
            info.get("mappingConfidence"),
        ])
    lines.append(markdown_table(cov_rows))

    lines.extend(["", "## Recommended Next Sequence", ""])
    for item in report["recommendedNextSequence"]:
        lines.append(f"- `{item['task']}`: {item['reason']}")
    lines.append("")
    return "\n".join(lines)


def write_outputs(report: dict[str, Any], out_path: Path, markdown_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    markdown_path.write_text(render_markdown(report), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--style", type=Path, default=REPO / "Documentation" / "OriginalMapStyleAudit.json")
    parser.add_argument("--unknown", type=Path, default=REPO / "Documentation" / "UnknownTileContextAudit.json")
    parser.add_argument("--tasks", type=Path, default=REPO / "Documentation" / "Current" / "RandomMapQualityTasks.md")
    parser.add_argument("--out", type=Path, default=REPO / "Documentation" / "Generated" / "GeneratorReadiness.json")
    parser.add_argument("--markdown", type=Path, default=REPO / "Documentation" / "Generated" / "GeneratorReadiness.md")
    args = parser.parse_args()

    report = build_report(args)
    write_outputs(report, args.out, args.markdown)
    print(f"overall={report['summary']['overallStatus']}")
    print(
        f"gates pass={report['summary']['passGateCount']} "
        f"partial={report['summary']['partialGateCount']} "
        f"blocking={report['summary']['blockingGateCount']}"
    )
    print(f"wrote {args.out}")
    print(f"wrote {args.markdown}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
