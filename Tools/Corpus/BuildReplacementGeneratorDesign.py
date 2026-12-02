"""Emit replacement random-map generator layer inventory and grammar design.

This is documentation generation, not generator implementation. It records the
engineering decisions needed after the official-map mining and compact target
pack work.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


REPO = Path(__file__).resolve().parents[2]


def rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPO).as_posix()
    except ValueError:
        return path.as_posix()


def exists(path: str) -> bool:
    return (REPO / path).is_file()


def markdown_table(rows: list[list[object]]) -> str:
    if not rows:
        return ""
    out = ["| " + " | ".join(str(item) for item in rows[0]) + " |"]
    out.append("| " + " | ".join("---" for _ in rows[0]) + " |")
    for row in rows[1:]:
        out.append("| " + " | ".join(str(item) for item in row) + " |")
    return "\n".join(out)


def layer(decision: str, area: str, files: list[str], reason: str, next_action: str, notes: list[str] | None = None) -> dict[str, Any]:
    return {
        "decision": decision,
        "area": area,
        "files": [{"path": path, "exists": exists(path)} for path in files],
        "reason": reason,
        "nextAction": next_action,
        "notes": notes or [],
    }


def build_inventory() -> dict[str, Any]:
    layers = [
        layer(
            "keep",
            "Executable generation pipeline",
            [
                "Source/ScriptingEngine.cpp",
                "Run/Scripts/MapGen/Generator.js",
                "Run/Scripts/MapGen/Integration.js",
                "Tools/Pipeline/RegenerateRandomMap.ps1",
                "Tools/Pipeline/RenderMapWithTileIds.ps1",
                "Tools/Pipeline/SmokeRandomMaps.ps1",
            ],
            "The real game path loads MapGen scripts, saves .map/.spt through openfodder.exe, and provides the only trustworthy runtime materialization path.",
            "Keep the executable-backed pipeline. Add grammar profiles to this path instead of creating a parallel JS harness.",
        ),
        layer(
            "keep",
            "Context, deterministic RNG, and layer storage",
            [
                "Run/Scripts/MapGen/Context.js",
                "Run/Scripts/MapGen/Random.js",
                "Run/Scripts/MapGen/Layers.js",
            ],
            "These are small, deterministic primitives used by every generation stage and are not tied to the old terrain-first layout policy.",
            "Reuse as the base context, adding semantic layers for screen type, route phase, mobility mode, dynamic state, support fire, and exact-tile intent.",
        ),
        layer(
            "keep_improve",
            "Profiles and runtime target data",
            [
                "Run/Scripts/MapGen/Profiles.js",
                "Documentation/RandomMapGenerator_TargetPack.json",
                "Tools/Corpus/BuildRandomMapTargetPack.py",
            ],
            "Profile resolution is reusable, but the old profile knobs describe generic terrain fill. The target pack now supplies official-map targets.",
            "Add grammar_jungle, grammar_beach, and grammar_ice profiles that point at compact target-pack data rather than tuning the legacy knobs.",
            [
                "Runtime scripts load .js, not Documentation JSON, so implementation should generate or hand-maintain a small Run/Scripts/MapGen/TargetPack.js literal.",
            ],
        ),
        layer(
            "keep",
            "Tile catalogs, render path, and map materialization",
            [
                "Run/Scripts/MapGen/Render.js",
                "Run/Scripts/MapGen/Terrain/TileCatalog.js",
                "Run/Scripts/MapGen/Terrain/TilePolish.js",
                "Run/Scripts/MapGen/Terrain/Smoothing/Render.js",
            ],
            "These layers convert semantic terrain to real CF1 tile IDs and apply the rendered tile layer to the map object.",
            "Keep as the final materialization stage after grammar planning produces semantic layers.",
        ),
        layer(
            "keep_improve",
            "Jungle and ice smoothing/painters",
            [
                "Run/Scripts/MapGen/Terrain/Smoothing/Core.js",
                "Run/Scripts/MapGen/Terrain/Smoothing/Jungle.js",
                "Run/Scripts/MapGen/Terrain/Smoothing/Ice.js",
                "Run/Scripts/MapGen/Terrain/Smoothing/Data/JungleData.js",
                "Run/Scripts/MapGen/Terrain/Smoothing/Data/IceData.js",
                "Run/Scripts/MapGen/Terrain/Smoothing/Data/JungleTileEdges.js",
                "Run/Scripts/MapGen/Terrain/Smoothing/Data/IceTileEdges.js",
                "Run/Scripts/MapGen/Terrain/Smoothing/GrassVariantSmoother.js",
            ],
            "Tile smoothing is a strong reusable renderer layer. It already knows jungle tree bitmasks, beach/water transitions, ice char maps, and tile edge data.",
            "Keep smoothing, then improve it only where exact tile grammar shows unsupported transitions, repeated tile families, or missing local shapes.",
            [
                "The new generator should feed better semantic layouts into smoothing rather than bypassing smoothing.",
                "Exact motif data should guide painter improvements, not replace route/object planning.",
            ],
        ),
        layer(
            "keep_improve",
            "Structures, sprite materialization, and objective support helpers",
            [
                "Run/Scripts/MapGen/Features/Index.js",
                "Run/Scripts/MapGen/Integration.js",
                "Run/Scripts/Common/Structures",
                "Documentation/StructureCompoundAudit.json",
                "Documentation/SpriteSemanticsAudit.json",
            ],
            "The code has useful materializers for structures, doors, roofs, sprites, vehicles, pickups, and saved SPT behavior.",
            "Keep low-level materialization and stamping helpers, but replace generic placement heuristics with target-pack compound and role-offset templates.",
        ),
        layer(
            "keep_improve",
            "Connectivity, route carving, metrics, validation, repair, and retry",
            [
                "Run/Scripts/MapGen/Connectivity.js",
                "Run/Scripts/MapGen/Metrics.js",
                "Run/Scripts/MapGen/Validate.js",
                "Run/Scripts/MapGen/Repair.js",
                "Run/Scripts/MapGen/Retry.js",
                "Run/Scripts/MapGen/Batch.js",
            ],
            "A*, corridor stamping, metrics, validation reports, repair hooks, retries, and batch summaries are useful infrastructure.",
            "Keep the utilities, but make route plans originate from authored screen/object beats. Extend validation with target-pack scoring, mobility/action reachability, viewport pacing, and exact-tile checks.",
            [
                "Repair must be a last-resort fixer, not the primary way maps become playable.",
            ],
        ),
        layer(
            "keep_improve",
            "Feature overlay painters",
            [
                "Run/Scripts/MapGen/Features/Bridges.js",
                "Run/Scripts/MapGen/Features/Plateau.js",
                "Run/Scripts/MapGen/Features/PlateauCliffs.js",
                "Run/Scripts/MapGen/Features/CliffHelicopter.js",
            ],
            "Bridge, cliff, plateau, and helicopter overlays are useful tile/materialization mechanisms when driven by authored grammar.",
            "Reuse overlay/materialization code, but select these features from target-pack mobility and dynamic-terrain intent instead of random terrain profile chances.",
        ),
        layer(
            "discard_replace",
            "Current high-level terrain-first campaign layout",
            [
                "Run/Scripts/MapGen/Layout/Index.js",
                "Run/Scripts/MapGen/Layout/Archipelago.js",
                "Run/Scripts/MapGen/Layout/Continent.js",
                "Run/Scripts/MapGen/Layout/Coast.js",
                "Run/Scripts/MapGen/Layout/Rivers.js",
                "Run/Scripts/MapGen/Layout/EdgeBiomes.js",
                "Run/Scripts/MapGen/Layout/Templates/Compositions.js",
                "Run/Scripts/MapGen/Terrain/Jungle.js",
                "Run/Scripts/MapGen/Terrain/Water.js",
            ],
            "These are the main source of the old problem: broad terrain/water/tree fields are planned before official-style screen, route, objective, and sprite intent.",
            "Do not tune these as the new core. Build grammar route/object/screen planning first, then use terrain fill only as a response to that plan.",
        ),
        layer(
            "discard_replace",
            "Generic feature and encounter placement policy",
            [
                "Run/Scripts/MapGen/Layout/CriticalSites.js",
                "Run/Scripts/MapGen/Features/Index.js",
                "Run/Scripts/MapGen/Encounters/Index.js",
                "Run/Scripts/MapGen/Decor.js",
            ],
            "The existing policy scatters structures, objectives, guards, enemies, pickups, decor, and route pressure from generic profile density and clearing rules.",
            "Replace placement policy with target-pack screen beats, compound templates, sprite role offsets, objective interaction support, and civilian/mobility templates. Keep reusable low-level add/reserve helpers.",
        ),
        layer(
            "legacy_only",
            "Existing non-grammar profiles",
            [
                "Run/Scripts/MapGen/Profiles.js",
                "Run/Scripts/MapGen/StyleStats.js",
                "Documentation/RandomMapGenerator_TacticsAudit.json",
            ],
            "Old campaign profiles are removed from the live generator; historical output may remain useful only as diagnostic provenance.",
            "Reject classic_jungle, jungle_beach, and ice_outpost instead of keeping fallback/debug routes. Validate new output against official-map targets, not old generated samples.",
        ),
    ]
    return {
        "schema": 1,
        "task": "4a",
        "title": "Reusable vs disposable generator layers",
        "summary": {
            "decision": "Keep executable/render/smoothing/validation plumbing; discard the current high-level terrain-first random layout core.",
            "branchPoint": "Add grammar_jungle, grammar_beach, and grammar_ice as profiles that route through a new grammar core before terrain materialization.",
            "tileSmoothingPolicy": "Keep smoothing/painters as the exact tile-ID materialization layer and improve them with exact tile grammar evidence.",
        },
        "layers": layers,
        "implementationBranch": {
            "profileFlag": "GeneratorCore: official_grammar",
            "profiles": ["grammar_jungle", "grammar_beach", "grammar_ice"],
            "recommendedEntry": "MapGen.BuildGrammarCampaignPlan or MapGen.Grammar.BuildCampaignPlan called from Generator.js when the profile selects official_grammar.",
            "runtimeTargetData": "Run/Scripts/MapGen/TargetPack.js should contain the compact target data needed at runtime; Documentation JSON remains the source evidence.",
        },
    }


def build_design(target_pack: dict[str, Any]) -> dict[str, Any]:
    profiles = {}
    for name, profile in target_pack.get("profiles", {}).items():
        profiles[name] = {
            "terrainVariant": profile.get("terrainVariant"),
            "sourceMapCount": profile.get("sourceMapCount"),
            "confidence": profile.get("officialDataConfidence"),
            "archetypeWeights": profile.get("archetypeWeights", {}),
            "caveats": profile.get("caveats", []),
            "policy": profile_policy(name),
        }

    stages = [
        {
            "id": "resolve_profile",
            "purpose": "Load grammar profile, target-pack profile, terrain variant, campaign band, and confidence caveats.",
            "inputs": ["Seed", "ProfileName", "Overrides", "RandomMapGenerator_TargetPack"],
            "outputs": ["GrammarProfile", "TargetProfile", "GeneratorCore"],
            "reuse": ["Context.js", "Random.js", "Profiles.js"],
        },
        {
            "id": "select_intent",
            "purpose": "Select objective type, archetype, map scale, difficulty band, mobility/action requirements, and rare template flags.",
            "inputs": ["archetypeWeights", "missionFlow", "campaignProgression", "mobilityMissionFlow", "civilianDelivery"],
            "outputs": ["MapIntent"],
            "validation": ["selected intent must be supported by profile confidence and caveats"],
        },
        {
            "id": "plan_viewport_sequence",
            "purpose": "Plan a visible route-screen sequence using 17x13 viewport targets instead of only whole-map coverage.",
            "inputs": ["viewportPacing", "spatialGrammar.routePhases", "missionFlow"],
            "outputs": ["ScreenPlan", "RouteBeat list"],
            "validation": ["screen type mix within target pack ranges", "no long empty/uniform runs unless target profile allows them"],
        },
        {
            "id": "plan_route_and_mobility",
            "purpose": "Build objective legs, side paths, crossings, jumps, helicopter legs, swimming/vehicle legs, and return/extraction legs from intent.",
            "inputs": ["missionFlow", "subtileTacticalTerrain", "mobilityMissionFlow"],
            "outputs": ["RoutePlan", "MobilityPlan", "RequiredAccessAssets"],
            "reuse": ["Connectivity.js A*/carve helpers"],
            "validation": ["HIT/BHT-style subcell width targets", "required mobility access appears before required leg"],
        },
        {
            "id": "place_objective_arenas_and_compounds",
            "purpose": "Place structures, doors, roofs, objective targets, arenas, clearings, and compound context before terrain blobs.",
            "inputs": ["structureCompounds", "objectiveInteraction", "spatialGrammar.objectContext"],
            "outputs": ["CompoundPlan", "ObjectivePlan", "Arenas", "StructureFootprints"],
            "reuse": ["Integration structure materializers", "Common/Structures"],
            "validation": ["beach profile defaults to no structure compounds", "objective arenas have safe completion support"],
        },
        {
            "id": "place_sprites_support_and_civilians",
            "purpose": "Place players, enemies, pickups, vehicles, helicopters, hostages, civilians, callpads, and support objects around route and objective beats.",
            "inputs": ["spriteRolePlacement", "styleSpriteRoles", "objectiveInteraction", "civilianDelivery"],
            "outputs": ["SpritePlan", "SupportPlan", "CivilianPlan"],
            "reuse": ["Integration SPT materialization rules"],
            "validation": ["raw SPT format obeys source truth", "objective support is reachable before completion"],
        },
        {
            "id": "place_dynamic_terrain",
            "purpose": "Place SWP state pairs as authored grammar: destructible cover, lowering terrain, bridge/water states, and route/objective gates.",
            "inputs": ["dynamicTerrain", "mobilityMissionFlow", "objectiveInteraction"],
            "outputs": ["DynamicTerrainPlan", "SwapPairs"],
            "validation": ["dynamic state is tied to a route/objective/civilian purpose, not random decoration"],
        },
        {
            "id": "carve_semantic_terrain",
            "purpose": "Carve semantic walkability, crossings, clearings, chokepoints, cover bands, firing positions, and support routes.",
            "inputs": ["RoutePlan", "ScreenPlan", "subtileTacticalTerrain", "spatialGrammar"],
            "outputs": ["SemanticTerrainLayers"],
            "reuse": ["Layers.js", "selected Connectivity.js helpers"],
            "validation": ["route widths and mixed-edge exposure match target ranges", "objective/civilian/support routes are valid"],
        },
        {
            "id": "fill_context_terrain",
            "purpose": "Fill trees, water, cliffs, beach/quicksand, hazards, decor, and quiet screens around gameplay objects.",
            "inputs": ["composition", "viewportPacing", "spatialGrammar", "exactTileGrammar feature counts"],
            "outputs": ["MaterializationIntentLayers"],
            "validation": ["whole-map and per-screen targets both pass", "terrain fill does not erase gameplay support"],
        },
        {
            "id": "materialize_exact_tiles",
            "purpose": "Convert semantic layers into CF1 tile IDs through smoothing, painters, overlays, tile polish, and exact grammar-guided improvements.",
            "inputs": ["MaterializationIntentLayers", "exactTileGrammar", "TileCatalog", "smoothing data"],
            "outputs": ["RenderedMap.Tiles"],
            "reuse": ["Render.js", "TileCatalog.js", "Smoothing/Core.js", "Smoothing/Jungle.js", "Smoothing/Ice.js", "TilePolish.js"],
            "validation": ["exact tile motifs and transition sequences are plausible", "unknown tile rate remains below threshold"],
        },
        {
            "id": "validate_against_targets",
            "purpose": "Run hard reachability/action checks and target-pack scoring before accepting a seed.",
            "inputs": ["RenderedMap", "SpritePlan", "TargetPack"],
            "outputs": ["GrammarValidationReport", "outlier reasons"],
            "reuse": ["Validate.js", "Metrics.js", "Batch.js", "Corpus audit tools"],
            "validation": ["no generated map is accepted solely because it passes old connectivity checks"],
        },
    ]

    return {
        "schema": 1,
        "task": "4b",
        "title": "Data-driven authored-map grammar generator design",
        "summary": {
            "designDecision": "Build a new route/object/screen-first grammar core and use smoothing/painters only after semantic layout is complete.",
            "notARefactorOf": "The current terrain-first layout core.",
            "runtimeProfiles": ["grammar_jungle", "grammar_beach", "grammar_ice"],
            "sourceTargetPack": "Documentation/RandomMapGenerator_TargetPack.json",
        },
        "profiles": profiles,
        "coreDataModel": [
            "MapIntent",
            "ScreenPlan",
            "RouteBeat",
            "RoutePlan",
            "MobilityPlan",
            "CompoundPlan",
            "ObjectivePlan",
            "SpritePlan",
            "SupportPlan",
            "CivilianPlan",
            "DynamicTerrainPlan",
            "SemanticTerrainLayers",
            "MaterializationIntentLayers",
            "GrammarValidationReport",
        ],
        "pipelineStages": stages,
        "validationModel": {
            "hardGates": [
                "map dimensions and tileset are valid",
                "player start exists and materializes",
                "required objectives are completable, not merely reachable",
                "required mobility assets appear before required mobility legs",
                "civilian delivery templates have player, civilian, home, and support routes",
                "HIT/BHT-derived route and objective spaces are valid at subcell granularity",
                "SWP dynamic terrain does not create impossible states",
            ],
            "styleScores": [
                "composition target deviation",
                "viewport pacing target deviation",
                "route phase and route screen sequence deviation",
                "sprite role and offset deviation",
                "compound template deviation",
                "dynamic terrain grammar deviation",
                "exact tile motif/transition deviation",
            ],
            "outlierOutput": "Every rejected seed should record concrete reasons such as viewport_mix_low, objective_support_missing, compound_template_mismatch, beach_compound_forbidden, mobility_asset_missing, or exact_transition_gap.",
        },
        "implementationNotes": [
            "Start as campaign-only. Multiplayer can reuse the grammar validator after campaign profiles are credible.",
            "Keep old profiles available as legacy fallback until grammar profiles pass batch validation.",
            "Do not compare new grammar output to old generated maps as a success criterion.",
            "The target pack is the official-map contract. Generated maps should be audited against it before visual review.",
        ],
    }


def profile_policy(name: str) -> list[str]:
    if name == "grammar_beach":
        return [
            "Use jun_sub1 beach/quicksand/water targets.",
            "Default to no structure compounds because scoped originals have intentional absence.",
            "Prefer enemy, pickup, route, water/beach, and objective arena grammar over hut/barracks logic.",
            "Treat confidence as limited because only three source maps exist.",
        ]
    if name == "grammar_ice":
        return [
            "Use ice_sub0 compounds, water/cliff/snow/ice, and slow/slippery terrain targets.",
            "Allow vehicle/skidoo/jump and helicopter intents only when selected by mobility templates.",
            "Use ice tree style profile and exact ice tile grammar during materialization.",
        ]
    return [
        "Use jun_sub0 classic jungle compounds, trees, rivers/water, clearings, and route pressure.",
        "Allow structures, dynamic terrain, vehicle/helicopter moments, and civilian delivery as explicit templates.",
        "Keep jungle sub1 beach assumptions out of this profile unless the selected target pack says so.",
    ]


def render_inventory_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Replacement Generator Layer Inventory",
        "",
        report["summary"]["decision"],
        "",
        f"Branch point: `{report['summary']['branchPoint']}`",
        "",
        f"Tile smoothing policy: {report['summary']['tileSmoothingPolicy']}",
        "",
        "## Decisions",
        "",
    ]
    rows = [["Decision", "Area", "Files", "Reason", "Next Action"]]
    for item in report["layers"]:
        rows.append([
            item["decision"],
            item["area"],
            ", ".join(f["path"] for f in item["files"]),
            item["reason"],
            item["nextAction"],
        ])
    lines.append(markdown_table(rows))
    lines.extend(["", "## Implementation Branch", ""])
    for key, value in report["implementationBranch"].items():
        if isinstance(value, list):
            value = ", ".join(value)
        lines.append(f"- `{key}`: {value}")
    lines.append("")
    return "\n".join(lines)


def render_design_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Replacement Grammar Generator Design",
        "",
        report["summary"]["designDecision"],
        "",
        f"Source target pack: `{report['summary']['sourceTargetPack']}`",
        "",
        "## Profiles",
        "",
    ]
    rows = [["Profile", "Variant", "Maps", "Confidence", "Policy", "Caveats"]]
    for name, profile in report["profiles"].items():
        rows.append([
            name,
            profile["terrainVariant"],
            profile["sourceMapCount"],
            profile["confidence"],
            "; ".join(profile["policy"]),
            "; ".join(profile["caveats"]) or "none",
        ])
    lines.append(markdown_table(rows))

    lines.extend(["", "## Pipeline Stages", ""])
    stage_rows = [["Stage", "Purpose", "Outputs", "Reuse"]]
    for stage in report["pipelineStages"]:
        stage_rows.append([
            stage["id"],
            stage["purpose"],
            ", ".join(stage.get("outputs", [])),
            ", ".join(stage.get("reuse", [])),
        ])
    lines.append(markdown_table(stage_rows))

    lines.extend(["", "## Core Data Model", ""])
    for item in report["coreDataModel"]:
        lines.append(f"- `{item}`")

    lines.extend(["", "## Validation Model", "", "Hard gates:"])
    for item in report["validationModel"]["hardGates"]:
        lines.append(f"- {item}")
    lines.append("")
    lines.append("Style scores:")
    for item in report["validationModel"]["styleScores"]:
        lines.append(f"- {item}")
    lines.extend(["", f"Outlier output: {report['validationModel']['outlierOutput']}", ""])
    return "\n".join(lines)


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--target-pack", type=Path, default=REPO / "Documentation" / "RandomMapGenerator_TargetPack.json")
    parser.add_argument("--inventory-json", type=Path, default=REPO / "Documentation" / "RandomMapGenerator_LayerInventory.json")
    parser.add_argument("--inventory-md", type=Path, default=REPO / "Documentation" / "RandomMapGenerator_LayerInventory.md")
    parser.add_argument("--design-json", type=Path, default=REPO / "Documentation" / "RandomMapGenerator_GrammarDesign.json")
    parser.add_argument("--design-md", type=Path, default=REPO / "Documentation" / "RandomMapGenerator_GrammarDesign.md")
    args = parser.parse_args()

    target_pack = json.loads(args.target_pack.read_text(encoding="utf-8"))
    inventory = build_inventory()
    design = build_design(target_pack)

    write_json(args.inventory_json, inventory)
    write_text(args.inventory_md, render_inventory_markdown(inventory))
    write_json(args.design_json, design)
    write_text(args.design_md, render_design_markdown(design))

    print(f"wrote {args.inventory_json}")
    print(f"wrote {args.inventory_md}")
    print(f"wrote {args.design_json}")
    print(f"wrote {args.design_md}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
