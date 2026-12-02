"""Profile retail CF1 ice tree tile styles.

This is a read-only corpus tool. It mines original Amiga ice maps for tree
tile run patterns so the generator can choose retail-like tree style families
instead of relying on per-cell random/hash picks.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Lib"))
from cf1_loader import load_map, repo_root  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Pipeline"))
from MapToCharMap import load_tile_primaries  # noqa: E402
from RoundTripIceTreeTiles import (  # noqa: E402
    ICE_TREE_CANOPY_PROFILE_TILES,
    ICE_TREE_MIDDLE_BASE_TILES,
    charmap_from_world,
    connect_key,
    ice_corpus_maps,
    load_runtime,
    mark_authored_bottom_roles,
    normalize_bottom_role_runs,
    seed_authored_roles_from_tiles,
    select_tree_style,
    shape_key,
)


MIDDLE_TOP_TO_INDEX = {190: 0, 191: 1, 192: 2, 213: "L", 214: "R"}
MIDDLE_BASE_TO_INDEX = {210: 0, 211: 1, 212: 2, 233: "L", 234: "R"}
MIDDLE_BASE_FAMILY = {210: "M0", 211: "M1", 212: "M2", 233: "L", 234: "R"}
MIDDLE_TOP_FAMILY = {190: "M0", 191: "M1", 192: "M2", 213: "L", 214: "R"}
CANONICAL_TREE_TILES = ICE_TREE_CANOPY_PROFILE_TILES | ICE_TREE_MIDDLE_BASE_TILES


def resolve_path(value: str | Path) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path
    return repo_root() / path


def compact_sequence(values: list[int], limit: int = 10) -> str:
    shown = values[:limit]
    suffix = "" if len(values) <= limit else ",..."
    return ",".join(str(value) for value in shown) + suffix


def classify_stack_family(transitions: Counter[str], base_runs: int) -> str:
    if base_runs == 0:
        return "sparse_no_stack_runs"
    forward = transitions["forward"]
    reverse = transitions["reverse"]
    repeated = transitions["repeat"]
    total = forward + reverse + repeated + transitions["other"]
    if total == 0:
        return "single_stack_cells"
    if forward >= reverse and forward >= repeated and forward / total >= 0.40:
        return "retail_forward_cycle"
    if reverse >= forward and reverse >= repeated and reverse / total >= 0.40:
        return "retail_reverse_cycle"
    if repeated >= forward and repeated >= reverse and repeated / total >= 0.40:
        return "repeated_stack_family"
    return "mixed_stack_family"


def profile_base_runs(world: dict[str, Any]) -> dict[str, Any]:
    width = world["width"]
    height = world["height"]
    tiles = world["tiles"]
    sequence_counter: Counter[str] = Counter()
    length_counter: Counter[int] = Counter()
    transition_counter: Counter[str] = Counter()
    runs: list[dict[str, Any]] = []

    for y in range(height):
        x = 0
        while x < width:
            tile = tiles[y][x] & 0x1FF
            if tile not in MIDDLE_BASE_TO_INDEX:
                x += 1
                continue
            start = x
            bases: list[int] = []
            tops: list[int] = []
            while x < width:
                tile = tiles[y][x] & 0x1FF
                if tile not in MIDDLE_BASE_TO_INDEX:
                    break
                bases.append(tile)
                tops.append((tiles[y - 1][x] & 0x1FF) if y > 0 else 0)
                x += 1
            if not bases:
                continue
            families = [MIDDLE_BASE_TO_INDEX[value] for value in bases]
            sequence_key = "-".join(str(value) for value in bases)
            sequence_counter[sequence_key] += 1
            length_counter[len(bases)] += 1

            for left, right in zip(families, families[1:]):
                if isinstance(left, int) and isinstance(right, int):
                    if right == (left + 1) % 3:
                        transition_counter["forward"] += 1
                    elif right == (left - 1) % 3:
                        transition_counter["reverse"] += 1
                    elif right == left:
                        transition_counter["repeat"] += 1
                    else:
                        transition_counter["other"] += 1
                elif left == right:
                    transition_counter["repeat"] += 1
                else:
                    transition_counter["other"] += 1

            if len(runs) < 40:
                runs.append(
                    {
                        "x": start,
                        "y": y,
                        "length": len(bases),
                        "bases": bases,
                        "tops": tops,
                        "families": [str(value) for value in families],
                    }
                )

    family = classify_stack_family(transition_counter, sum(length_counter.values()))
    return {
        "family": family,
        "runCount": sum(length_counter.values()),
        "lengths": dict(sorted(length_counter.items())),
        "topSequences": dict(sequence_counter.most_common(20)),
        "transitions": dict(transition_counter),
        "samples": runs,
    }


def profile_canopy_runs(world: dict[str, Any]) -> dict[str, Any]:
    width = world["width"]
    height = world["height"]
    tiles = world["tiles"]
    sequence_counter: Counter[str] = Counter()
    length_counter: Counter[int] = Counter()
    use_context: dict[int, Counter[str]] = defaultdict(Counter)
    samples: list[dict[str, Any]] = []

    for y in range(height):
        x = 0
        while x < width:
            tile = tiles[y][x] & 0x1FF
            if tile not in ICE_TREE_CANOPY_PROFILE_TILES:
                x += 1
                continue
            start = x
            values: list[int] = []
            while x < width:
                tile = tiles[y][x] & 0x1FF
                if tile not in ICE_TREE_CANOPY_PROFILE_TILES:
                    break
                values.append(tile)
                x += 1
            if len(values) >= 3:
                length_counter[len(values)] += 1
                sequence_counter[compact_sequence(values)] += 1
                if len(samples) < 30:
                    samples.append({"x": start, "y": y, "length": len(values), "tiles": values[:16]})

    return {
        "runCount": sum(length_counter.values()),
        "lengths": dict(sorted(length_counter.items())),
        "topSequences": dict(sequence_counter.most_common(25)),
        "samples": samples,
        "contextByTile": {str(tile): dict(counter.most_common(12)) for tile, counter in use_context.items()},
    }


def profile_local_contexts(world: dict[str, Any], chars: list[list[str]]) -> dict[str, Any]:
    width = world["width"]
    height = world["height"]
    by_tile: dict[int, Counter[str]] = defaultdict(Counter)
    for y in range(height):
        for x in range(width):
            tile = world["tiles"][y][x] & 0x1FF
            if tile not in CANONICAL_TREE_TILES:
                continue
            by_tile[tile][f"{shape_key(chars, x, y)}|{connect_key(chars, x, y)}"] += 1
    return {str(tile): dict(counter.most_common(12)) for tile, counter in sorted(by_tile.items())}


def analyze_map(path: Path, runtime: dict[str, Any], primaries: dict[int, str]) -> dict[str, Any]:
    world = load_map(path)
    if not world:
        raise RuntimeError(f"could not load map: {path}")
    if world["prefix"] != "ice":
        raise RuntimeError(f"not an ice map: {path}")

    chars = charmap_from_world(world, primaries)
    marked = mark_authored_bottom_roles(chars, runtime)
    normalized = normalize_bottom_role_runs(chars, runtime)
    seeded = seed_authored_roles_from_tiles(chars, world)
    tile_counts = Counter((tile & 0x1FF) for row in world["tiles"] for tile in row)
    tree_counts = {
        str(tile): tile_counts[tile]
        for tile in sorted(CANONICAL_TREE_TILES)
        if tile_counts[tile]
    }
    unclassified = {
        str(tile): count
        for tile, count in sorted(tile_counts.items())
        if count and tile in CANONICAL_TREE_TILES and tile not in ICE_TREE_CANOPY_PROFILE_TILES and tile not in ICE_TREE_MIDDLE_BASE_TILES
    }
    style = select_tree_style(chars)
    base_runs = profile_base_runs(world)
    canopy_runs = profile_canopy_runs(world)

    return {
        "map": str(path),
        "width": world["width"],
        "height": world["height"],
        "base": world["base"],
        "sub": world["sub"],
        "treeCells": sum(tree_counts.values()),
        "markedBottomRoles": marked,
        "normalizedBottomRoles": normalized,
        "seededTileRoles": seeded,
        "treeTileCounts": tree_counts,
        "specialCounts": {
            "360": tile_counts[360],
            "380": tile_counts[380],
        },
        "unclassifiedTreeTileCounts": unclassified,
        "style": {
            "selected": style["id"],
            "scores": style.get("scores", {}),
            "metrics": style.get("metrics", {}),
        },
        "baseRuns": base_runs,
        "canopyRuns": canopy_runs,
        "localContexts": profile_local_contexts(world, chars),
    }


def write_markdown(report: dict[str, Any], path: Path) -> None:
    lines: list[str] = []
    lines.append("# Ice Tree Style Profile")
    lines.append("")
    lines.append("- Scope: CF1 retail Amiga ice maps, sub0.")
    lines.append("- Tree profile tiles: `" + ",".join(str(v) for v in sorted(ICE_TREE_CANOPY_PROFILE_TILES)) + "`")
    lines.append("- Middle/base tiles: `" + ",".join(str(v) for v in sorted(ICE_TREE_MIDDLE_BASE_TILES)) + "`")
    lines.append("- Tile `280` is excluded.")
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    lines.append("| map | size | style | stack family | tree cells | base runs | canopy runs | 360 | 380 |")
    lines.append("|---|---:|---|---|---:|---:|---:|---:|---:|")
    for item in report["maps"]:
        lines.append(
            f"| `{Path(item['map']).name}` | {item['width']}x{item['height']} | {item['style']['selected']} | "
            f"{item['baseRuns']['family']} | {item['treeCells']} | {item['baseRuns']['runCount']} | "
            f"{item['canopyRuns']['runCount']} | {item['specialCounts']['360']} | {item['specialCounts']['380']} |"
        )

    lines.append("")
    lines.append("## Style Families")
    lines.append("")
    lines.append("| family | maps | tree cells |")
    lines.append("|---|---:|---:|")
    for family, summary in sorted(report["families"].items()):
        lines.append(f"| {family} | {summary['maps']} | {summary['treeCells']} |")

    lines.append("")
    lines.append("## Per-Map Stack Runs")
    for item in report["maps"]:
        transitions = item["baseRuns"]["transitions"]
        lines.append("")
        lines.append(f"### {Path(item['map']).name}")
        lines.append("")
        lines.append(
            f"- Stack family: `{item['baseRuns']['family']}`; transitions "
            f"forward `{transitions.get('forward', 0)}`, reverse `{transitions.get('reverse', 0)}`, "
            f"repeat `{transitions.get('repeat', 0)}`, other `{transitions.get('other', 0)}`."
        )
        lines.append(f"- Top stack sequences: `{item['baseRuns']['topSequences']}`")
        lines.append(f"- Canopy sequences: `{item['canopyRuns']['topSequences']}`")

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--map", action="append", default=[], help="Ice .map path; can be repeated")
    parser.add_argument("--all-ice", action="store_true", help="Profile every CF1 retail ice map")
    parser.add_argument("--runtime", default="Run/Scripts/Common/Generated/Terrain.Ice.TreeRuntime.Sub0.js")
    parser.add_argument("--json-output")
    parser.add_argument("--md-output")
    args = parser.parse_args()

    runtime = load_runtime(resolve_path(args.runtime))
    primaries = load_tile_primaries(repo_root() / "Run/Scripts/MapGen/Terrain/Smoothing/Data/IceTileEdges.js")

    maps: list[Path] = []
    if args.all_ice:
        maps.extend(ice_corpus_maps())
    for value in args.map:
        maps.append(resolve_path(value))
    if not maps:
        maps = [repo_root() / "Run/Data/Amiga/mapm15.map"]

    results = [analyze_map(path, runtime, primaries) for path in maps]
    family_summary: dict[str, dict[str, int]] = defaultdict(lambda: {"maps": 0, "treeCells": 0})
    for item in results:
        family = item["baseRuns"]["family"]
        family_summary[family]["maps"] += 1
        family_summary[family]["treeCells"] += item["treeCells"]

    report = {
        "schema": 1,
        "runtime": str(resolve_path(args.runtime)),
        "tileSets": {
            "canopyProfile": sorted(ICE_TREE_CANOPY_PROFILE_TILES),
            "middleBase": sorted(ICE_TREE_MIDDLE_BASE_TILES),
            "excluded": [280],
        },
        "totals": {
            "maps": len(results),
            "treeCells": sum(item["treeCells"] for item in results),
            "baseRuns": sum(item["baseRuns"]["runCount"] for item in results),
            "canopyRuns": sum(item["canopyRuns"]["runCount"] for item in results),
            "tile360": sum(item["specialCounts"]["360"] for item in results),
            "tile380": sum(item["specialCounts"]["380"] for item in results),
        },
        "families": dict(family_summary),
        "maps": results,
    }

    if args.json_output:
        out = resolve_path(args.json_output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    if args.md_output:
        write_markdown(report, resolve_path(args.md_output))

    print(
        f"maps={report['totals']['maps']} treeCells={report['totals']['treeCells']} "
        f"baseRuns={report['totals']['baseRuns']} canopyRuns={report['totals']['canopyRuns']} "
        f"360={report['totals']['tile360']} 380={report['totals']['tile380']}"
    )
    for item in results:
        print(
            f"{Path(item['map']).name}: style={item['style']['selected']} "
            f"family={item['baseRuns']['family']} tree={item['treeCells']} "
            f"baseRuns={item['baseRuns']['runCount']}"
        )
    if args.json_output:
        print(f"json={resolve_path(args.json_output)}")
    if args.md_output:
        print(f"markdown={resolve_path(args.md_output)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
