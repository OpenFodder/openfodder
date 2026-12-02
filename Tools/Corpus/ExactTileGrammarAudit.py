"""Mine exact tile-ID grammar from original CF1 jungle and ice maps.

The existing style audit records visual-class motifs. This report is the next
layer down: exact tile-ID windows and transition sequences around authored
features, route phases, structure compounds, and objective arenas.
"""

from __future__ import annotations

import argparse
import hashlib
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
from subtile_pathing import SubtileNavigator  # noqa: E402
from tile_semantics import build_semantics  # noqa: E402

import OriginalMapStyleAudit as style_audit  # noqa: E402
import TacticsAudit as tactics  # noqa: E402


REPO = repo_root()
DEFAULT_VARIANTS = ("jun_sub0", "jun_sub1", "ice_sub0")
WINDOW_SIZES = (5, 7, 9)
TRANSITION_SEQUENCE_LENGTH = 8
ROUTE_SEQUENCE_LENGTH = 7
MAX_MOTIFS = 24
MAX_ARCHETYPE_MOTIFS = 16
MAX_SEQUENCES = 24
MAX_EXAMPLES = 8
ROUTE_PHASES = ("start_zone", "first_contact", "mid_route", "objective_arena", "extraction_exit")
VISUAL_CLASSES = ("land", "water", "tree", "cliff", "building", "decor", "other")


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


def signature_id(rows: tuple[tuple[int, ...], ...] | tuple[int, ...], prefix: str) -> str:
    raw = json.dumps(rows, separators=(",", ":"))
    return f"{prefix}:{hashlib.sha1(raw.encode('utf-8')).hexdigest()[:12]}"


def terrain_variant(world: dict[str, Any]) -> str:
    return f"{world['prefix']}_{world.get('sub_variant') or 'sub0'}"


def tile_id_grid(world: dict[str, Any]) -> list[list[int]]:
    return [[tile & 0x1FF for tile in row] for row in world["tiles"]]


def in_bounds(grid: list[list[Any]], x: int, y: int) -> bool:
    return 0 <= y < len(grid) and 0 <= x < (len(grid[0]) if grid else 0)


def neighbours4(x: int, y: int, width: int, height: int):
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        nx, ny = x + dx, y + dy
        if 0 <= nx < width and 0 <= ny < height:
            yield nx, ny


def exact_window(tile_ids: list[list[int]], x: int, y: int, size: int) -> tuple[tuple[int, ...], ...]:
    half = size // 2
    rows = []
    height = len(tile_ids)
    width = len(tile_ids[0]) if height else 0
    for yy in range(y - half, y + half + 1):
        row = []
        for xx in range(x - half, x + half + 1):
            row.append(tile_ids[yy][xx] if 0 <= yy < height and 0 <= xx < width else -1)
        rows.append(tuple(row))
    return tuple(rows)


def visual_window_signature(visual: list[list[str]], x: int, y: int, size: int) -> str:
    chars = {
        "land": "L",
        "water": "W",
        "tree": "T",
        "cliff": "C",
        "building": "B",
        "decor": "D",
        "other": "?",
    }
    half = size // 2
    height = len(visual)
    width = len(visual[0]) if height else 0
    lines = []
    for yy in range(y - half, y + half + 1):
        line = []
        for xx in range(x - half, x + half + 1):
            line.append(chars.get(visual[yy][xx], "?") if 0 <= yy < height and 0 <= xx < width else " ")
        lines.append("".join(line))
    return "/".join(lines)


def add_motif(
    bucket: dict[str, dict[str, Any]],
    tile_ids: list[list[int]],
    visual: list[list[str]],
    x: int,
    y: int,
    size: int,
    example: dict[str, Any],
) -> None:
    rows = exact_window(tile_ids, x, y, size)
    sig = signature_id(rows, f"w{size}")
    center_tile = tile_ids[y][x]
    center_visual = visual[y][x]
    entry = bucket.setdefault(sig, {
        "signatureId": sig,
        "windowSize": size,
        "rows": rows,
        "count": 0,
        "centerTileCounts": Counter(),
        "centerVisualCounts": Counter(),
        "visualWindowCounts": Counter(),
        "examples": [],
    })
    entry["count"] += 1
    entry["centerTileCounts"][center_tile] += 1
    entry["centerVisualCounts"][center_visual] += 1
    entry["visualWindowCounts"][visual_window_signature(visual, x, y, size)] += 1
    if len(entry["examples"]) < MAX_EXAMPLES:
        entry["examples"].append(example)


def add_sequence(bucket: dict[str, dict[str, Any]], sequence: list[int], example: dict[str, Any]) -> None:
    rows = tuple(int(item) for item in sequence)
    sig = signature_id(rows, "seq")
    entry = bucket.setdefault(sig, {
        "signatureId": sig,
        "sequence": rows,
        "count": 0,
        "examples": [],
    })
    entry["count"] += 1
    if len(entry["examples"]) < MAX_EXAMPLES:
        entry["examples"].append(example)


def finalize_counter(counter: Counter, limit: int = 16) -> dict[str, int]:
    return {str(key): int(value) for key, value in counter.most_common(limit)}


def finalize_motif_bucket(bucket: dict[str, dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    total = sum(int(entry["count"]) for entry in bucket.values()) or 1
    out = []
    for entry in sorted(bucket.values(), key=lambda item: (-int(item["count"]), item["signatureId"]))[:limit]:
        out.append({
            "signatureId": entry["signatureId"],
            "count": int(entry["count"]),
            "fraction": r(int(entry["count"]) / total, 5),
            "windowSize": entry["windowSize"],
            "rows": [list(row) for row in entry["rows"]],
            "centerTileCounts": finalize_counter(entry["centerTileCounts"]),
            "centerVisualCounts": finalize_counter(entry["centerVisualCounts"]),
            "topVisualWindows": finalize_counter(entry["visualWindowCounts"], 5),
            "examples": entry["examples"],
        })
    return out


def finalize_sequence_bucket(bucket: dict[str, dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    total = sum(int(entry["count"]) for entry in bucket.values()) or 1
    out = []
    for entry in sorted(bucket.values(), key=lambda item: (-int(item["count"]), item["signatureId"]))[:limit]:
        out.append({
            "signatureId": entry["signatureId"],
            "count": int(entry["count"]),
            "fraction": r(int(entry["count"]) / total, 5),
            "sequence": list(entry["sequence"]),
            "examples": entry["examples"],
        })
    return out


def visual_grid(tile_ids: list[list[int]], semantics) -> list[list[str]]:
    return [[semantics.visual_class(tile_id) for tile_id in row] for row in tile_ids]


def source_grid(tile_ids: list[list[int]], semantics) -> list[list[str]]:
    return [[semantics.visual_source(tile_id) for tile_id in row] for row in tile_ids]


def feature_source_label(source: str) -> str:
    text = source.lower()
    if "quicksand" in text:
        return "quicksand"
    if "beach" in text or "sand" in text:
        return "beach_sand"
    return ""


def detect_feature_cells(
    tile_ids: list[list[int]],
    visual: list[list[str]],
    sources: list[list[str]],
    semantics,
) -> dict[str, set[tuple[int, int]]]:
    height = len(tile_ids)
    width = len(tile_ids[0]) if height else 0
    features: dict[str, set[tuple[int, int]]] = defaultdict(set)
    for y in range(height):
        for x in range(width):
            cls = visual[y][x]
            source_label = feature_source_label(sources[y][x])
            if source_label:
                features["beach_quicksand_tiles"].add((x, y))
            if cls == "building":
                features["structure_tiles"].add((x, y))
            if cls == "cliff":
                features["cliff_tiles"].add((x, y))
            if cls == "tree":
                features["tree_tiles"].add((x, y))
            if cls == "water":
                features["water_tiles"].add((x, y))

            neighbour_classes = [visual[ny][nx] for nx, ny in neighbours4(x, y, width, height)]
            neighbour_sources = [feature_source_label(sources[ny][nx]) for nx, ny in neighbours4(x, y, width, height)]
            if cls == "tree" and any(other != "tree" for other in neighbour_classes):
                features["tree_edges"].add((x, y))
            if cls != "tree" and any(other == "tree" for other in neighbour_classes):
                features["tree_edges"].add((x, y))
            if cls == "water" and any(other != "water" for other in neighbour_classes):
                features["water_banks"].add((x, y))
            if cls != "water" and any(other == "water" for other in neighbour_classes):
                features["water_banks"].add((x, y))
            if cls == "cliff" and any(other != "cliff" for other in neighbour_classes):
                features["cliff_transitions"].add((x, y))
            if cls != "cliff" and any(other == "cliff" for other in neighbour_classes):
                features["cliff_transitions"].add((x, y))
            if cls == "building" and any(other != "building" for other in neighbour_classes):
                features["structure_edges"].add((x, y))
            if cls != "building" and any(other == "building" for other in neighbour_classes):
                features["structure_edges"].add((x, y))
            if source_label or any(label for label in neighbour_sources):
                features["beach_quicksand_borders"].add((x, y))
            if semantics.dry_passable(tile_ids[y][x]) and cls == "land":
                features["plain_dry_land"].add((x, y))
    return features


def structure_compound_cells(compound_maps: dict[str, list[dict[str, Any]]], map_stem: str, width: int, height: int) -> dict[str, set[tuple[int, int]]]:
    features: dict[str, set[tuple[int, int]]] = defaultdict(set)
    for compound in compound_maps.get(map_stem, []):
        bbox = compound.get("bbox", {})
        if not bbox:
            continue
        min_x = max(0, int(bbox["minX"]))
        min_y = max(0, int(bbox["minY"]))
        max_x = min(width - 1, int(bbox["maxX"]))
        max_y = min(height - 1, int(bbox["maxY"]))
        for y in range(min_y, max_y + 1):
            for x in range(min_x, max_x + 1):
                features["structure_compound_footprints"].add((x, y))
        for y in range(max(0, min_y - 1), min(height - 1, max_y + 1) + 1):
            for x in range(max(0, min_x - 1), min(width - 1, max_x + 1) + 1):
                if min_x <= x <= max_x and min_y <= y <= max_y:
                    continue
                features["structure_compound_edges"].add((x, y))
        category = compound.get("primaryCategory", "unknown")
        for y in range(max(0, min_y - 3), min(height - 1, max_y + 3) + 1):
            for x in range(max(0, min_x - 3), min(width - 1, max_x + 3) + 1):
                features[f"compound_category:{category}"].add((x, y))
    return features


def objective_arena_cells(points: list[tuple[int, int]], width: int, height: int, radius: int = 6) -> set[tuple[int, int]]:
    out: set[tuple[int, int]] = set()
    for cx, cy in points:
        for y in range(max(0, cy - radius), min(height - 1, cy + radius) + 1):
            for x in range(max(0, cx - radius), min(width - 1, cx + radius) + 1):
                if abs(x - cx) + abs(y - cy) <= radius:
                    out.add((x, y))
    return out


def route_phase_cells(
    route: list[tuple[int, int]] | None,
    groups: dict[str, list[dict[str, Any]]],
    objective_points: list[tuple[int, int]],
) -> dict[str, list[tuple[int, int]]]:
    if not route:
        return {phase: [] for phase in ROUTE_PHASES}
    enemy_points = style_audit.record_points(groups.get("enemies", [])) + style_audit.record_points(groups.get("enemy_hazards", [])) + style_audit.record_points(groups.get("vehicles", []))
    extraction_points = style_audit.record_points(groups.get("extraction", []))
    first_contact = style_audit.nearest_route_index(route, enemy_points)
    extraction = style_audit.nearest_route_index(route, extraction_points)
    objective = style_audit.nearest_route_index(route, objective_points)
    span = max(3, round(len(route) * 0.10))
    ranges: dict[str, tuple[int, int]] = {}
    start, end, _ = style_audit.route_slice(route, 0, 0.15)
    ranges["start_zone"] = (start, end)
    if first_contact is None:
        start, end, _ = style_audit.route_slice(route, 0.15, 0.35)
        ranges["first_contact"] = (start, end)
    else:
        ranges["first_contact"] = (max(0, first_contact - span), min(len(route) - 1, first_contact + span))
    start, end, _ = style_audit.route_slice(route, 0.35, 0.65)
    ranges["mid_route"] = (start, end)
    if objective is None:
        start, end, _ = style_audit.route_slice(route, 0.75, 1.0)
        ranges["objective_arena"] = (start, end)
    else:
        ranges["objective_arena"] = (max(0, objective - span), min(len(route) - 1, objective + span))
    if extraction is None:
        start, end, _ = style_audit.route_slice(route, 0.9, 1.0)
        ranges["extraction_exit"] = (start, end)
    else:
        ranges["extraction_exit"] = (max(0, extraction - span), min(len(route) - 1, extraction + span))
    return {phase: route[start:end + 1] for phase, (start, end) in ranges.items()}


def compute_analysis_route(world: dict[str, Any], path: Path, tile_ids: list[list[int]], visual: list[list[str]], semantics, campaign: dict[str, Any]) -> tuple[list[tuple[int, int]] | None, dict[str, list[dict[str, Any]]], list[tuple[int, int]], dict[str, Any]]:
    records = tactics.parse_spt(path.with_suffix(".spt"), world["width"], world["height"])
    groups, _ = tactics.classify_sprites(records)
    dry_navigator = SubtileNavigator.from_mode(world, semantics, "dry")
    engine_navigator = SubtileNavigator.from_mode(world, semantics, "engine")
    breakable_world, _ = style_audit.breakable_terrain(world, semantics)
    breakable_navigator = SubtileNavigator.from_mode(breakable_world, semantics, "engine")
    passability = [[semantics.passability_class(tile_id) for tile_id in row] for row in tile_ids]
    dry = [[semantics.dry_passable(tile_id) for tile_id in row] for row in tile_ids]
    start = dry_navigator.nearest_walkable(tactics.centroid(style_audit.record_points(groups["players"])))
    mobility = style_audit.mobility_context(groups, start, engine_navigator, tile_ids, semantics)
    candidates = tactics.objective_candidates(groups, campaign)
    target, route, target_label = tactics.pick_route_target(
        dry_navigator.tile_walkable_grid,
        start,
        candidates,
        pathfinder=dry_navigator,
    )
    flow, flow_route, flow_target = style_audit.mission_flow(
        groups,
        campaign,
        engine_navigator,
        visual,
        passability,
        dry,
        start,
        mobility,
        breakable_navigator,
    )
    analysis_route = flow_route or route
    objective_points = style_audit.record_points(candidates)
    route_info = {
        "pathing": f"hit_bht_subcell_{'engine' if flow_route else 'dry'}_4way_collapsed_to_tiles",
        "length": len(analysis_route) if analysis_route else 0,
        "start": list(start) if start else None,
        "target": list(flow_target or target) if (flow_target or target) else None,
        "targetKind": "mission_flow" if flow_route else target_label,
        "flowConfidence": flow.get("confidence", "low"),
    }
    return analysis_route, groups, objective_points, route_info


def transition_kind(
    left: tuple[int, int],
    right: tuple[int, int],
    visual: list[list[str]],
    sources: list[list[str]],
) -> tuple[str, bool] | tuple[None, bool]:
    lx, ly = left
    rx, ry = right
    lcls = visual[ly][lx]
    rcls = visual[ry][rx]
    lsource = feature_source_label(sources[ly][lx])
    rsource = feature_source_label(sources[ry][rx])
    if lcls == rcls and lsource == rsource:
        return None, False
    if (lsource or rsource) and lsource != rsource:
        return "beach_quicksand_border", not bool(lsource)
    if "tree" in (lcls, rcls) and lcls != rcls:
        return "tree_edge", lcls != "tree"
    if "water" in (lcls, rcls) and lcls != rcls:
        return "water_bank", lcls != "water"
    if "cliff" in (lcls, rcls) and lcls != rcls:
        return "cliff_transition", lcls != "cliff"
    if "building" in (lcls, rcls) and lcls != rcls:
        return "building_transition", lcls != "building"
    return None, False


def transition_sequence(tile_ids: list[list[int]], x: int, y: int, dx: int, dy: int, reverse: bool) -> list[int] | None:
    before = 3
    after = TRANSITION_SEQUENCE_LENGTH - before - 1
    values = []
    height = len(tile_ids)
    width = len(tile_ids[0]) if height else 0
    for offset in range(-before, after + 1):
        xx = x + dx * offset
        yy = y + dy * offset
        values.append(tile_ids[yy][xx] if 0 <= xx < width and 0 <= yy < height else -1)
    if reverse:
        values.reverse()
    return values


def route_direction(route: list[tuple[int, int]], index: int) -> tuple[int, int, str]:
    current = route[index]
    prev = route[index - 1] if index > 0 else None
    nxt = route[index + 1] if index + 1 < len(route) else None
    candidates = []
    for other in (prev, nxt):
        if other:
            dx = other[0] - current[0]
            dy = other[1] - current[1]
            if abs(dx) + abs(dy) == 1:
                candidates.append((dx, dy))
    if not candidates:
        return 1, 0, "unknown"
    if len(candidates) == 2 and candidates[0] != candidates[1] and candidates[0] != (-candidates[1][0], -candidates[1][1]):
        return candidates[1][0], candidates[1][1], "turn"
    dx, dy = candidates[-1]
    if abs(dx) >= abs(dy):
        return 1 if dx >= 0 else -1, 0, "horizontal"
    return 0, 1 if dy >= 0 else -1, "vertical"


def route_sequence(tile_ids: list[list[int]], route: list[tuple[int, int]], index: int) -> tuple[list[int], str]:
    x, y = route[index]
    dx, dy, direction = route_direction(route, index)
    half = ROUTE_SEQUENCE_LENGTH // 2
    height = len(tile_ids)
    width = len(tile_ids[0]) if height else 0
    values = []
    for offset in range(-half, half + 1):
        xx = x + dx * offset
        yy = y + dy * offset
        values.append(tile_ids[yy][xx] if 0 <= xx < width and 0 <= yy < height else -1)
    return values, direction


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


def merge_counts(left: dict[str, int], right: Counter | dict[str, int]) -> None:
    for key, value in right.items():
        left[str(key)] = int(left.get(str(key), 0)) + int(value)


def build_audit(args) -> dict[str, Any]:
    variants = set(args.variants)
    style_metadata = load_style_metadata(args.style)
    compound_maps = load_compound_maps(args.structure_compounds)
    campaign_index = tactics.load_campaign_index(REPO / "Run" / "Campaigns" / "Cannon Fodder.ofc")

    variant_feature_motifs: dict[str, dict[str, dict[int, dict[str, dict[str, Any]]]]] = defaultdict(lambda: defaultdict(lambda: defaultdict(dict)))
    variant_route_motifs: dict[str, dict[str, dict[int, dict[str, dict[str, Any]]]]] = defaultdict(lambda: defaultdict(lambda: defaultdict(dict)))
    archetype_feature_motifs: dict[str, dict[str, dict[int, dict[str, dict[str, Any]]]]] = defaultdict(lambda: defaultdict(lambda: defaultdict(dict)))
    variant_transitions: dict[str, dict[str, dict[str, dict[str, Any]]]] = defaultdict(lambda: defaultdict(dict))
    variant_route_sequences: dict[str, dict[str, dict[str, dict[str, Any]]]] = defaultdict(lambda: defaultdict(dict))
    variant_feature_counts: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    variant_route_phase_counts: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    variant_transition_counts: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    maps = []

    for path in sorted(args.data_dir.glob("mapm*.map")):
        world = load_map(path)
        if not world:
            continue
        variant = terrain_variant(world)
        if variant not in variants:
            continue
        tile_ids = tile_id_grid(world)
        semantics = build_semantics(world["prefix"], world.get("sub_variant") or "sub0")
        visual = visual_grid(tile_ids, semantics)
        sources = source_grid(tile_ids, semantics)
        width = world["width"]
        height = world["height"]
        metadata = style_metadata.get(path.stem, {})
        archetypes = list(metadata.get("archetypes", []))
        campaign = campaign_index.get(path.stem.lower(), {})
        route, groups, objective_points, route_info = compute_analysis_route(world, path, tile_ids, visual, semantics, campaign)

        feature_cells = detect_feature_cells(tile_ids, visual, sources, semantics)
        for feature, cells in structure_compound_cells(compound_maps, path.stem, width, height).items():
            feature_cells[feature].update(cells)
        feature_cells["objective_arenas"].update(objective_arena_cells(objective_points, width, height))
        if route:
            route_set = set(route)
            feature_cells["route_corridors"].update(route_set)
            feature_cells["plain_route_corridors"].update(
                (x, y)
                for x, y in route_set
                if in_bounds(visual, x, y) and visual[y][x] == "land" and semantics.dry_passable(tile_ids[y][x])
            )

        map_feature_counts = {}
        for feature, cells in sorted(feature_cells.items()):
            valid_cells = [(x, y) for x, y in sorted(cells) if in_bounds(tile_ids, x, y)]
            map_feature_counts[feature] = len(valid_cells)
            variant_feature_counts[variant][feature].append(len(valid_cells))
            for x, y in valid_cells:
                example = {"map": path.stem, "tile": [x, y], "centerTile": tile_ids[y][x]}
                for size in WINDOW_SIZES:
                    add_motif(variant_feature_motifs[variant][feature][size], tile_ids, visual, x, y, size, example)
                    for archetype in archetypes:
                        add_motif(archetype_feature_motifs[archetype][feature][size], tile_ids, visual, x, y, size, example | {"terrainVariant": variant})

        phase_cells = route_phase_cells(route, groups, objective_points)
        map_phase_counts = {}
        for phase, cells in phase_cells.items():
            map_phase_counts[phase] = len(cells)
            variant_route_phase_counts[variant][phase].append(len(cells))
            for index, (x, y) in enumerate(cells):
                if not in_bounds(tile_ids, x, y):
                    continue
                example = {"map": path.stem, "tile": [x, y], "centerTile": tile_ids[y][x], "phase": phase}
                for size in WINDOW_SIZES:
                    add_motif(variant_route_motifs[variant][phase][size], tile_ids, visual, x, y, size, example)
                if route:
                    route_index = route.index((x, y)) if (x, y) in route else index
                    sequence, direction = route_sequence(tile_ids, route, route_index)
                    add_sequence(
                        variant_route_sequences[variant][phase],
                        sequence,
                        example | {"direction": direction, "routeIndex": route_index},
                    )

        transition_counts: Counter[str] = Counter()
        for y in range(height):
            for x in range(width):
                for dx, dy, axis in ((1, 0, "horizontal"), (0, 1, "vertical")):
                    nx, ny = x + dx, y + dy
                    if nx >= width or ny >= height:
                        continue
                    kind, reverse = transition_kind((x, y), (nx, ny), visual, sources)
                    if not kind:
                        continue
                    sequence = transition_sequence(tile_ids, x, y, dx, dy, reverse)
                    if not sequence:
                        continue
                    transition_counts[kind] += 1
                    add_sequence(
                        variant_transitions[variant][kind],
                        sequence,
                        {
                            "map": path.stem,
                            "tile": [x, y],
                            "axis": axis,
                            "fromVisual": visual[y][x],
                            "toVisual": visual[ny][nx],
                        },
                    )
        for kind, count in transition_counts.items():
            variant_transition_counts[variant][kind].append(count)

        maps.append({
            "map": path.stem,
            "terrainVariant": variant,
            "archetypes": archetypes,
            "route": route_info,
            "exactTileGrammar": {
                "featureCellCounts": map_feature_counts,
                "routePhaseCellCounts": map_phase_counts,
                "transitionCounts": dict(transition_counts.most_common()),
            },
        })

    by_variant: dict[str, Any] = {}
    for variant in sorted(variants):
        feature_out = {}
        for feature, sizes in sorted(variant_feature_motifs[variant].items()):
            feature_out[feature] = {
                "cellsPerMap": range_summary(variant_feature_counts[variant][feature], 2),
                "motifWindows": {
                    str(size): finalize_motif_bucket(bucket, MAX_MOTIFS)
                    for size, bucket in sorted(sizes.items())
                },
            }
        route_out = {}
        for phase, sizes in sorted(variant_route_motifs[variant].items()):
            route_out[phase] = {
                "cellsPerMap": range_summary(variant_route_phase_counts[variant][phase], 2),
                "motifWindows": {
                    str(size): finalize_motif_bucket(bucket, MAX_MOTIFS)
                    for size, bucket in sorted(sizes.items())
                },
                "routeSequences": finalize_sequence_bucket(variant_route_sequences[variant][phase], MAX_SEQUENCES),
            }
        transition_out = {}
        for kind, bucket in sorted(variant_transitions[variant].items()):
            transition_out[kind] = {
                "countPerMap": range_summary(variant_transition_counts[variant][kind], 2),
                "sequences": finalize_sequence_bucket(bucket, MAX_SEQUENCES),
            }
        by_variant[variant] = {
            "mapCount": sum(1 for item in maps if item["terrainVariant"] == variant),
            "features": feature_out,
            "routePhases": route_out,
            "transitionSequences": transition_out,
        }

    by_archetype = {}
    for archetype, features in sorted(archetype_feature_motifs.items()):
        by_archetype[archetype] = {
            feature: {
                "motifWindows": {
                    str(size): finalize_motif_bucket(bucket, MAX_ARCHETYPE_MOTIFS)
                    for size, bucket in sorted(sizes.items())
                }
            }
            for feature, sizes in sorted(features.items())
        }

    return {
        "schema": 1,
        "scope": {
            "variants": sorted(variants),
            "maps": rel(args.data_dir),
            "sources": [
                "Documentation/OriginalMapStyleAudit.json",
                "Documentation/StructureCompoundAudit.json",
                "Documentation/TileGroups.json",
                "Run/Data/Amiga/mapm*.map",
                "Run/Data/Amiga/mapm*.spt",
                "Run/Data/Amiga/*.hit",
                "Run/Data/Amiga/*.bht",
            ],
            "notes": [
                "This report is read-only and does not tune the random generator.",
                "Exact motif rows use raw tile IDs masked to 0x1FF; -1 marks out-of-map padding.",
                "Route phases recompute the same mission-flow route shape using HIT/BHT subcell pathing.",
                "Jungle sub1 shares tile IDs below 240 with jungle sub0, but motifs are still grouped by terrain variant.",
            ],
        },
        "summary": {
            "exactTileGrammarTargets": {
                "rangeDefinition": "targetRange is p25-p75; wideRange is p10-p90. Motif fractions are within each feature/phase/size bucket.",
                "windowSizes": list(WINDOW_SIZES),
                "transitionSequenceLength": TRANSITION_SEQUENCE_LENGTH,
                "routeSequenceLength": ROUTE_SEQUENCE_LENGTH,
                "byTerrainVariant": by_variant,
                "byArchetype": by_archetype,
            },
        },
        "maps": maps,
    }


def motif_summary(motifs: list[dict[str, Any]], limit: int = 3) -> str:
    parts = []
    for item in motifs[:limit]:
        center = ", ".join(f"{tile}:{count}" for tile, count in list(item.get("centerTileCounts", {}).items())[:2])
        parts.append(f"{item['signatureId']} x{item['count']} [{center}]")
    return "; ".join(parts) if parts else "none"


def sequence_summary(sequences: list[dict[str, Any]], limit: int = 3) -> str:
    parts = []
    for item in sequences[:limit]:
        parts.append(f"{item['signatureId']} x{item['count']} {item['sequence']}")
    return "; ".join(parts) if parts else "none"


def stat_range(stat: dict[str, Any] | None, digits: int = 0) -> str:
    if not stat or stat.get("n", 0) == 0:
        return "n/a"
    p25, p75 = stat.get("targetRange", [None, None])
    if p25 is None or p75 is None:
        return "n/a"
    if digits == 0:
        return f"{p25:.0f}-{p75:.0f}"
    return f"{p25:.{digits}f}-{p75:.{digits}f}"


def render_markdown(report: dict[str, Any]) -> str:
    targets = report["summary"]["exactTileGrammarTargets"]
    lines = [
        "# Exact Tile Grammar Audit",
        "",
        "Read-only audit of exact tile-ID windows and transition sequences in original CF1 jungle/ice maps.",
        "",
        "## Variant Feature Motifs",
        "",
    ]
    for variant, info in targets["byTerrainVariant"].items():
        lines.extend([f"### {variant}", ""])
        rows = [["Feature", "Cells/Map", "Top 5x5 Motifs"]]
        for feature, feature_info in sorted(info.get("features", {}).items()):
            motifs = feature_info.get("motifWindows", {}).get("5", [])
            rows.append([
                feature,
                stat_range(feature_info.get("cellsPerMap"), 1),
                motif_summary(motifs, 2),
            ])
        lines.append(markdown_table(rows))
        lines.append("")

    lines.extend(["## Route Phase Motifs", ""])
    for variant, info in targets["byTerrainVariant"].items():
        lines.extend([f"### {variant}", ""])
        rows = [["Phase", "Cells/Map", "Top 5x5 Motifs", "Top Route Sequences"]]
        for phase, phase_info in sorted(info.get("routePhases", {}).items()):
            rows.append([
                phase,
                stat_range(phase_info.get("cellsPerMap"), 1),
                motif_summary(phase_info.get("motifWindows", {}).get("5", []), 2),
                sequence_summary(phase_info.get("routeSequences", []), 2),
            ])
        lines.append(markdown_table(rows))
        lines.append("")

    lines.extend(["## Transition Sequences", ""])
    for variant, info in targets["byTerrainVariant"].items():
        lines.extend([f"### {variant}", ""])
        rows = [["Transition", "Count/Map", "Top Sequences"]]
        for kind, kind_info in sorted(info.get("transitionSequences", {}).items()):
            rows.append([
                kind,
                stat_range(kind_info.get("countPerMap"), 1),
                sequence_summary(kind_info.get("sequences", []), 2),
            ])
        lines.append(markdown_table(rows))
        lines.append("")

    lines.extend([
        "## Generator Implications",
        "",
        "- The generator now has exact tile-ID motifs for tree edges, water banks, cliff transitions, beach/quicksand borders, structure footprints, objective arenas, and route corridors.",
        "- Exact transition sequences are grouped separately from visual coverage, so semantic layout can be rendered later with original-looking local tile runs.",
        "- Route phase motifs connect tile grammar to authored pacing instead of applying one global terrain smoother everywhere.",
        "- Structure compound footprints from `StructureCompoundAudit` are now usable as exact tile-ID context around doors, roofs, and nearby tactical objects.",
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
    parser.add_argument("--out", type=Path, default=REPO / "Documentation" / "ExactTileGrammarAudit.json")
    parser.add_argument("--markdown", type=Path, default=REPO / "Documentation" / "ExactTileGrammarAudit.md")
    args = parser.parse_args()

    report = build_audit(args)
    write_outputs(report, args.out, args.markdown)
    variants = report["summary"]["exactTileGrammarTargets"]["byTerrainVariant"]
    feature_count = sum(len(info.get("features", {})) for info in variants.values())
    transition_count = sum(len(info.get("transitionSequences", {})) for info in variants.values())
    print(
        "Exact tile grammar audit: "
        f"maps={len(report['maps'])} variants={len(variants)} "
        f"featureBuckets={feature_count} transitionBuckets={transition_count}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
