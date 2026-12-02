"""Build compact generator-facing targets from mined official CF1 maps.

The audit reports under Documentation are intentionally rich and often large.
This script distills them into a smaller target pack that a replacement random
map generator can consume or mirror during design.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path
from typing import Any


REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "Tools" / "Lib"))

from cf1_loader import load_map  # noqa: E402
from tile_semantics import build_semantics  # noqa: E402

PROFILE_VARIANTS = {
    "grammar_jungle": {
        "terrainVariant": "jun_sub0",
        "description": "Classic jungle maps with trees, rivers/water, structures, compounds, dynamic terrain, and mixed foot/vehicle/helicopter moments.",
    },
    "grammar_beach": {
        "terrainVariant": "jun_sub1",
        "description": "Beach/quicksand jungle maps with strong water/sand pressure and few/no structure compounds in the scoped originals.",
    },
    "grammar_ice": {
        "terrainVariant": "ice_sub0",
        "description": "Ice maps with water, cliffs, compounds, slippery/slow terrain, skidoo/vehicle jumps, and occasional helicopter flow.",
    },
}

REPORTS = {
    "style": "Documentation/OriginalMapStyleAudit.json",
    "structureCompound": "Documentation/StructureCompoundAudit.json",
    "exactTileGrammar": "Documentation/ExactTileGrammarAudit.json",
    "viewportPacing": "Documentation/ViewportPacingAudit.json",
    "spriteSemantics": "Documentation/SpriteSemanticsAudit.json",
    "advancedFlow": "Documentation/AdvancedOriginalMapFlowAudit.json",
    "iceTreeStyle": "Documentation/IceTreeStyleProfile.json",
}

# These are the shipped maps whose terrain is genuinely organised as a maze:
# near-continuous cover with narrow, branching routes and meaningful dead
# ends.  A high tree percentage alone is not enough (mapm7 is the clearest
# counterexample: dense in aggregate, but made from open blobs rather than a
# maze).  Keep this tiny classification beside the extracted corpus so the
# runtime does not have to guess from one scalar coverage number.
ORIGINAL_MAZE_MAPS = {
    "jun_sub0": {"mapm19.map", "mapm28.map", "mapm30.map"},
    "ice_sub0": {"mapm15.map", "mapm16.map", "mapm33.map"},
}


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPO).as_posix()
    except ValueError:
        return path.as_posix()


def markdown_table(rows: list[list[object]]) -> str:
    if not rows:
        return ""
    out = ["| " + " | ".join(str(item) for item in rows[0]) + " |"]
    out.append("| " + " | ".join("---" for _ in rows[0]) + " |")
    for row in rows[1:]:
        out.append("| " + " | ".join(str(item) for item in row) + " |")
    return "\n".join(out)


def variant_section(report: dict[str, Any], section: str, variant: str) -> dict[str, Any]:
    return copy.deepcopy(report.get("summary", {}).get(section, {}).get("byTerrainVariant", {}).get(variant, {}))


def normalized_counts(counts: dict[str, int | float]) -> dict[str, float]:
    total = sum(float(value) for value in counts.values())
    if total <= 0:
        return {}
    return {key: round(float(value) / total, 4) for key, value in sorted(counts.items())}


def confidence_for_map_count(map_count: int, absent_is_signal: bool = False) -> str:
    if map_count >= 10:
        return "strong"
    if map_count >= 3:
        return "limited"
    if map_count >= 1:
        return "template_only"
    return "intentional_absence" if absent_is_signal else "absent"


def strip_examples(obj: Any) -> Any:
    if isinstance(obj, list):
        return [strip_examples(item) for item in obj]
    if isinstance(obj, dict):
        return {
            key: strip_examples(value)
            for key, value in obj.items()
            if key not in {"examples", "contactSheet"}
        }
    return obj


def compact_motif_windows(motif_windows: dict[str, Any], limit: int) -> dict[str, Any]:
    compact = {}
    for size, motifs in motif_windows.items():
        compact[size] = [strip_examples(item) for item in motifs[:limit]]
    return compact


def compact_exact_variant(exact_variant: dict[str, Any], motif_limit: int, sequence_limit: int) -> dict[str, Any]:
    compact: dict[str, Any] = {"mapCount": exact_variant.get("mapCount", 0)}
    features = {}
    for feature_name, feature in exact_variant.get("features", {}).items():
        features[feature_name] = {
            "cellsPerMap": feature.get("cellsPerMap"),
            "motifWindows": compact_motif_windows(feature.get("motifWindows", {}), motif_limit),
        }
    compact["features"] = features

    route_phases = {}
    for phase_name, phase in exact_variant.get("routePhases", {}).items():
        route_phases[phase_name] = {
            "cellsPerMap": phase.get("cellsPerMap"),
            "motifWindows": compact_motif_windows(phase.get("motifWindows", {}), motif_limit),
        }
    compact["routePhases"] = route_phases

    transitions = {}
    for name, transition in exact_variant.get("transitionSequences", {}).items():
        transitions[name] = {
            "countPerMap": transition.get("countPerMap"),
            "sequences": [strip_examples(item) for item in transition.get("sequences", [])[:sequence_limit]],
        }
    compact["transitionSequences"] = transitions
    return compact


def compact_layout_templates(templates: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    ordered = sorted(
        templates,
        key=lambda item: (int(item.get("occurrenceCount", 0)), int(item.get("mapCount", 0))),
        reverse=True,
    )
    return [strip_examples(item) for item in ordered[:limit]]


def source_maps(style: dict[str, Any], variant: str) -> list[str]:
    return variant_section(style, "compositionTargets", variant).get("maps", [])


def as_points(value: Any) -> list[list[float]]:
    """Normalize audit point fields which may contain one point or many."""
    if not isinstance(value, list) or not value:
        return []
    if len(value) >= 2 and all(isinstance(item, (int, float)) for item in value[:2]):
        return [[float(value[0]), float(value[1])]]
    return [
        [float(item[0]), float(item[1])]
        for item in value
        if isinstance(item, list) and len(item) >= 2
    ]


def normalized_point(point: list[float], width: int, height: int) -> list[float]:
    return [
        round(point[0] / max(1, width - 1), 4),
        round(point[1] / max(1, height - 1), 4),
    ]


def compact_goal_records(records: Any, width: int, height: int) -> list[dict[str, Any]]:
    if isinstance(records, dict):
        records = [records]
    if not isinstance(records, list):
        return []

    result = []
    for record in records:
        if not isinstance(record, dict):
            continue
        points = as_points(record.get("center"))
        if not points:
            continue
        result.append({
            "kind": record.get("kind", "goal"),
            "point": normalized_point(points[0], width, height),
            "count": int(record.get("count", 1)),
        })
    return result


def mission_layout_templates(style: dict[str, Any], variant: str) -> list[dict[str, Any]]:
    """Preserve each original mission's spatial shape instead of averaging it away.

    Coordinates are normalized so runtime generation can scale and mirror the
    relationship between the squad start, ordered goals, pressure encounters,
    and support locations onto any requested map size.
    """
    templates = []
    for record in style.get("maps", []):
        if record.get("terrainVariant") != variant:
            continue

        width = int(record.get("width", 0))
        height = int(record.get("height", 0))
        if width < 2 or height < 2:
            continue

        players = as_points(record.get("keyPoints", {}).get("players", []))
        if not players:
            continue
        start = [
            sum(point[0] for point in players) / len(players),
            sum(point[1] for point in players) / len(players),
        ]
        flow = record.get("missionFlow", {})
        primary = compact_goal_records(flow.get("orderedGoals", []), width, height)
        if not primary:
            continue

        templates.append({
            "sourceMap": record.get("map"),
            "originalSize": [width, height],
            "objectiveLabels": list(flow.get("objectiveLabels", [])),
            "start": normalized_point(start, width, height),
            "primaryGoals": primary,
            "pressureGoals": compact_goal_records(flow.get("pressureGoals", []), width, height),
            "supportGoals": compact_goal_records(flow.get("supportGoals", []), width, height),
            "routeLength": record.get("tactics", {}).get("routeLength"),
            "routeTargetKind": record.get("tactics", {}).get("routeTargetKind"),
        })

    return templates


def terrain_shape_templates(style: dict[str, Any], variant: str) -> list[dict[str, Any]]:
    """Extract the playable macro shape of each original map.

    These are semantic cells rather than tile IDs.  Runtime generation may
    transform and resample them safely, then the normal biome smoother chooses
    legal directional tiles.  Decorative/building/unknown cells deliberately
    collapse to open ground; live objectives and decor own those details.
    """
    char_for_visual = {
        "tree": "T",
        "water": "W",
        "cliff": "C",
    }
    templates = []
    for record in style.get("maps", []):
        if record.get("terrainVariant") != variant:
            continue

        map_name = str(record.get("map") or "")
        map_path = REPO / "Run" / "Data" / "Amiga" / map_name
        if not map_name or not map_path.is_file():
            continue
        world = load_map(map_path)
        if not world:
            continue

        semantics = build_semantics(world["prefix"], world.get("sub_variant") or "sub0")
        rows = []
        counts = {"G": 0, "T": 0, "W": 0, "C": 0}
        for source_row in world["tiles"]:
            row = []
            for raw_tile in source_row:
                visual = semantics.visual_class(raw_tile & 0x1FF)
                cell = char_for_visual.get(visual, "G")
                row.append(cell)
                counts[cell] += 1
            rows.append("".join(row))

        archetypes = list(record.get("archetypes", []))
        if map_name.lower() in ORIGINAL_MAZE_MAPS.get(variant, set()):
            archetypes.append("original_maze")

        templates.append({
            "sourceMap": map_name,
            "width": int(world["width"]),
            "height": int(world["height"]),
            "archetypes": archetypes,
            "rows": rows,
            "counts": counts,
        })
    return templates


def profile_caveats(
    profile: str,
    variant: str,
    source_map_count: int,
    structure_variant: dict[str, Any],
    civilian_delivery: dict[str, Any],
) -> list[str]:
    caveats = []
    if source_map_count < 5:
        caveats.append(f"Only {source_map_count} scoped official maps use {variant}; use target ranges as profile-specific style, not broad universal rules.")
    if not structure_variant or int(structure_variant.get("compoundCount", 0)) == 0:
        caveats.append("No structure compound targets were detected for this variant; default to no compounds unless a specific authored template is added.")
    if profile == "grammar_beach":
        caveats.append("Beach/quicksand maps should not inherit classic jungle hut/barracks compound logic by default.")
    if civilian_delivery.get("overall", {}).get("mapCount", 0) == 1:
        caveats.append("Civilian delivery is represented by one scoped map; treat it as a rare explicit template.")
    return caveats


def build_profile(
    profile: str,
    meta: dict[str, str],
    reports: dict[str, dict[str, Any]],
    motif_limit: int,
    sequence_limit: int,
    template_limit: int,
) -> dict[str, Any]:
    variant = meta["terrainVariant"]
    style = reports["style"]
    advanced = reports["advancedFlow"]
    structure_targets = reports["structureCompound"]["summary"]["structureCompoundTargets"]
    structure_variant = copy.deepcopy(structure_targets.get("byTerrainVariant", {}).get(variant, {}))
    maps = source_maps(style, variant)
    source_map_count = len(maps)
    style_variant = copy.deepcopy(style["summary"]["byTerrainVariant"].get(variant, {}))
    exact_variant = variant_section(reports["exactTileGrammar"], "exactTileGrammarTargets", variant)
    layout_templates = structure_targets.get("layoutTemplates", {}).get(variant, [])
    archetypes = style_variant.get("archetypes", {})

    targets = {
        "composition": variant_section(style, "compositionTargets", variant),
        "spatialGrammar": variant_section(style, "spatialGrammarTargets", variant),
        "missionFlow": variant_section(style, "missionFlowTargets", variant),
        "missionLayouts": mission_layout_templates(style, variant),
        "terrainShapeTemplates": terrain_shape_templates(style, variant),
        "viewportPacing": variant_section(reports["viewportPacing"], "viewportPacingTargets", variant),
        "styleSpriteRoles": variant_section(style, "spriteRoleTargets", variant),
        "spriteRolePlacement": variant_section(reports["spriteSemantics"], "rolePlacementTargets", variant),
        "structureCompounds": {
            "ranges": structure_variant,
            "layoutTemplates": compact_layout_templates(layout_templates, template_limit),
        },
        "dynamicTerrain": variant_section(style, "terrainDynamicTargets", variant),
        "subtileTacticalTerrain": variant_section(advanced, "subtileTacticalTerrainTargets", variant),
        "mobilityMissionFlow": variant_section(advanced, "mobilityMissionFlowTargets", variant),
        "objectiveInteraction": variant_section(advanced, "objectiveInteractionTargets", variant),
        "exactTileGrammar": compact_exact_variant(exact_variant, motif_limit, sequence_limit),
    }
    if profile == "grammar_ice" and "iceTreeStyle" in reports:
        targets["iceTreeStyle"] = {
            "summary": reports["iceTreeStyle"].get("summary", {}),
            "styleProfiles": reports["iceTreeStyle"].get("styleProfiles", {}),
        }

    return {
        "description": meta["description"],
        "terrainVariant": variant,
        "sourceMaps": maps,
        "sourceMapCount": source_map_count,
        "officialDataConfidence": confidence_for_map_count(source_map_count),
        "mappingConfidence": style_variant.get("mappingConfidence"),
        "unknownCellFraction": style_variant.get("unknownCellFraction"),
        "archetypeWeights": normalized_counts(archetypes),
        "archetypeCounts": archetypes,
        "dataCoverage": profile_coverage(profile, variant, source_map_count, targets),
        "caveats": profile_caveats(profile, variant, source_map_count, structure_variant, advanced["summary"]["civilianDeliveryTargets"]),
        "targets": targets,
    }


def has_targets(obj: Any) -> bool:
    if not obj:
        return False
    if isinstance(obj, dict):
        return bool(obj)
    if isinstance(obj, list):
        return bool(obj)
    return True


def profile_coverage(profile: str, variant: str, source_map_count: int, targets: dict[str, Any]) -> dict[str, Any]:
    sections = {
        "composition": targets.get("composition"),
        "spatialGrammar": targets.get("spatialGrammar"),
        "missionFlow": targets.get("missionFlow"),
        "missionLayouts": targets.get("missionLayouts"),
        "viewportPacing": targets.get("viewportPacing"),
        "spriteRoles": targets.get("styleSpriteRoles"),
        "spritePlacement": targets.get("spriteRolePlacement"),
        "structureCompounds": targets.get("structureCompounds", {}).get("ranges"),
        "dynamicTerrain": targets.get("dynamicTerrain"),
        "subtileTacticalTerrain": targets.get("subtileTacticalTerrain"),
        "mobilityMissionFlow": targets.get("mobilityMissionFlow"),
        "objectiveInteraction": targets.get("objectiveInteraction"),
        "exactTileGrammar": targets.get("exactTileGrammar"),
    }
    coverage = {}
    for section, target in sections.items():
        absent_is_signal = profile == "grammar_beach" and section == "structureCompounds"
        if section == "structureCompounds" and isinstance(target, dict) and int(target.get("compoundCount", 0)) == 0:
            status = "intentional_absence" if absent_is_signal else "missing"
        else:
            status = "present" if has_targets(target) else ("intentional_absence" if absent_is_signal else "missing")
        coverage[section] = {
            "status": status,
            "confidence": confidence_for_map_count(source_map_count, absent_is_signal=absent_is_signal) if status != "missing" else "missing",
        }
    return coverage


def aggregate_coverage(profiles: dict[str, Any], global_targets: dict[str, Any]) -> list[dict[str, Any]]:
    areas = [
        ("composition", "Whole-map terrain composition and route length"),
        ("spatialGrammar", "Route phases, local object context, clearings, corridors, blob morphology"),
        ("missionFlow", "Objective ordering, branches, route legs"),
        ("missionLayouts", "Start-to-goal spatial layouts and encounter distribution"),
        ("viewportPacing", "17x13 screen mix and visible pacing"),
        ("spriteRoles", "Sprite role counts and proximity"),
        ("spritePlacement", "Raw SPT format, role clusters, offsets"),
        ("structureCompounds", "Structure compounds and reusable layout templates"),
        ("dynamicTerrain", "SWP destructible/lowering/bridge state grammar"),
        ("subtileTacticalTerrain", "HIT/BHT 8x8 walkability and corridor/hazard exposure"),
        ("mobilityMissionFlow", "Foot, swim, vehicle, skidoo/jump, helicopter, lowering terrain modes"),
        ("objectiveInteraction", "Completable objectives via firing positions and support assets"),
        ("exactTileGrammar", "Exact tile-ID motifs and transition sequences"),
    ]
    rows = []
    for key, purpose in areas:
        statuses = {
            profile: info["dataCoverage"].get(key, {}).get("status", "missing")
            for profile, info in profiles.items()
        }
        if all(value in {"present", "intentional_absence"} for value in statuses.values()):
            overall = "usable"
        elif any(value == "present" for value in statuses.values()):
            overall = "profile_gap"
        else:
            overall = "missing"
        rows.append({
            "area": key,
            "purpose": purpose,
            "overallStatus": overall,
            "byProfile": statuses,
        })

    rows.append({
        "area": "civilianDelivery",
        "purpose": "Rare civilian delivery template",
        "overallStatus": "template_only" if global_targets.get("civilianDelivery", {}).get("overall", {}).get("mapCount") == 1 else "missing",
        "byProfile": {"global": "template_only"},
    })
    rows.append({
        "area": "campaignProgression",
        "purpose": "Early/mid/late difficulty bands",
        "overallStatus": "usable" if global_targets.get("campaignProgression", {}).get("bands") else "missing",
        "byProfile": {"global": "present"},
    })
    return rows


def build_pack(args) -> dict[str, Any]:
    reports = {
        name: load_json(REPO / path)
        for name, path in REPORTS.items()
        if (REPO / path).is_file()
    }
    profiles = {
        profile: build_profile(profile, meta, reports, args.motif_limit, args.sequence_limit, args.template_limit)
        for profile, meta in PROFILE_VARIANTS.items()
    }
    global_targets = {
        "sptFormat": reports["spriteSemantics"]["summary"]["rawSptFormat"],
        "campaignProgression": reports["advancedFlow"]["summary"]["campaignProgressionTargets"],
        "civilianDelivery": reports["advancedFlow"]["summary"]["civilianDeliveryTargets"],
        "viewport": {
            "viewportSizeTiles": reports["viewportPacing"]["summary"]["viewportPacingTargets"].get("viewportSizeTiles"),
            "gridStrideTiles": reports["viewportPacing"]["summary"]["viewportPacingTargets"].get("gridStrideTiles"),
            "screenTypes": reports["viewportPacing"]["summary"]["viewportPacingTargets"].get("screenTypes"),
        },
        "exactTileGrammar": {
            "windowSizes": reports["exactTileGrammar"]["summary"]["exactTileGrammarTargets"].get("windowSizes"),
            "transitionSequenceLength": reports["exactTileGrammar"]["summary"]["exactTileGrammarTargets"].get("transitionSequenceLength"),
            "routeSequenceLength": reports["exactTileGrammar"]["summary"]["exactTileGrammarTargets"].get("routeSequenceLength"),
        },
    }
    coverage = aggregate_coverage(profiles, global_targets)
    known_limits = [
        "grammar_beach is based on three scoped jungle sub1 maps; keep it profile-specific and avoid importing jungle sub0 compound assumptions.",
        "Civilian delivery is based on mapm29 only; use it as a rare explicit template until generated outputs prove it works.",
        "Rare helicopter, hostage, extraction, and jump flows are present as templates/outliers but should be selected intentionally, not by broad random weighting.",
        "This pack is sufficient for generator design and first prototype targets, but final quality still requires generated-map validation against these targets.",
    ]
    return {
        "schema": 1,
        "name": "RandomMapGenerator_TargetPack",
        "purpose": "Compact official-map targets for designing grammar_jungle, grammar_beach, and grammar_ice replacement random-map profiles.",
        "sourceReports": {name: rel(REPO / path) for name, path in REPORTS.items() if (REPO / path).is_file()},
        "profileMapping": PROFILE_VARIANTS,
        "sufficiencyVerdict": {
            "officialDataEnoughForTargetPack": True,
            "officialDataEnoughForReplacementGeneratorDesign": True,
            "officialDataEnoughForFirstPrototype": True,
            "officialDataEnoughForFinalQualityClaim": False,
            "reason": "The official maps now provide generator-facing targets for composition, spatial grammar, mission flow, viewport pacing, sprites, structures, dynamic terrain, subcell movement, mobility modes, objective completion, campaign bands, and exact tile rendering. Final quality still depends on validating generated maps against the same targets.",
        },
        "knownLimits": known_limits,
        "confidenceRules": {
            "strong": "10 or more scoped source maps.",
            "limited": "3 to 9 scoped source maps.",
            "template_only": "1 to 2 scoped source maps; use only as explicit authored templates.",
            "intentional_absence": "Absent in scoped originals and treated as a design constraint for that profile.",
        },
        "profiles": profiles,
        "globalTargets": global_targets,
        "coverageMatrix": coverage,
        "generatorOrderRecommendation": [
            "Select profile, archetype, objective type, campaign band, and mobility/action intent.",
            "Build route-screen sequence and objective legs before terrain fill.",
            "Place structures/compounds, objective sprites, doors/roofs, enemies, pickups, vehicles, civilians/hostages, callpads, and SWP dynamic states.",
            "Carve HIT/BHT-valid corridors, clearings, crossings, chokepoints, support firing positions, and civilian routes.",
            "Fill trees, water, cliffs, beach/quicksand, hazards, quiet screens, and cover around gameplay objects using viewport and spatial targets.",
            "Materialize exact tile IDs through reusable smoothing/painter layers, guided by exact motifs and transition sequences.",
            "Validate generated maps against this target pack before visual review.",
        ],
    }


def render_markdown(pack: dict[str, Any]) -> str:
    verdict = pack["sufficiencyVerdict"]
    lines = [
        "# Random Map Generator Target Pack",
        "",
        pack["purpose"],
        "",
        "## Sufficiency Verdict",
        "",
        verdict["reason"],
        "",
        markdown_table([
            ["Question", "Answer"],
            ["Enough official data for target pack?", verdict["officialDataEnoughForTargetPack"]],
            ["Enough official data for replacement design?", verdict["officialDataEnoughForReplacementGeneratorDesign"]],
            ["Enough official data for first prototype?", verdict["officialDataEnoughForFirstPrototype"]],
            ["Enough to claim final generated-map quality?", verdict["officialDataEnoughForFinalQualityClaim"]],
        ]),
        "",
        "## Profiles",
        "",
    ]
    rows = [["Profile", "Variant", "Maps", "Confidence", "Mapping", "Main Caveats"]]
    for name, profile in pack["profiles"].items():
        rows.append([
            name,
            profile["terrainVariant"],
            profile["sourceMapCount"],
            profile["officialDataConfidence"],
            profile["mappingConfidence"],
            "; ".join(profile["caveats"]) or "none",
        ])
    lines.append(markdown_table(rows))

    lines.extend(["", "## Coverage Matrix", ""])
    rows = [["Area", "Overall", "grammar_jungle", "grammar_beach", "grammar_ice", "Purpose"]]
    for item in pack["coverageMatrix"]:
        by_profile = item.get("byProfile", {})
        rows.append([
            item["area"],
            item["overallStatus"],
            by_profile.get("grammar_jungle", by_profile.get("global", "")),
            by_profile.get("grammar_beach", ""),
            by_profile.get("grammar_ice", ""),
            item["purpose"],
        ])
    lines.append(markdown_table(rows))

    lines.extend(["", "## Known Limits", ""])
    for item in pack["knownLimits"]:
        lines.append(f"- {item}")

    lines.extend(["", "## Generator Order Recommendation", ""])
    for index, item in enumerate(pack["generatorOrderRecommendation"], start=1):
        lines.append(f"{index}. {item}")

    lines.extend(["", "## Source Reports", ""])
    for name, path in pack["sourceReports"].items():
        lines.append(f"- `{name}`: `{path}`")
    lines.append("")
    return "\n".join(lines)


def write_outputs(pack: dict[str, Any], out_path: Path, markdown_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(pack, indent=2) + "\n", encoding="utf-8")
    markdown_path.write_text(render_markdown(pack), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=REPO / "Documentation" / "RandomMapGenerator_TargetPack.json")
    parser.add_argument("--markdown", type=Path, default=REPO / "Documentation" / "RandomMapGenerator_TargetPack.md")
    parser.add_argument("--motif-limit", type=int, default=8)
    parser.add_argument("--sequence-limit", type=int, default=12)
    parser.add_argument("--template-limit", type=int, default=16)
    args = parser.parse_args()
    pack = build_pack(args)
    write_outputs(pack, args.out, args.markdown)
    print(f"profiles={len(pack['profiles'])}")
    print(f"coverage_areas={len(pack['coverageMatrix'])}")
    print(f"wrote {args.out}")
    print(f"wrote {args.markdown}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
