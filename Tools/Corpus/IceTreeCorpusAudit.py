"""Mine authored ice tree char layouts and exact tile pairings.

This read-only corpus audit answers two questions for the ice tree renderer:

* Which local tree char layouts occur in shipped Amiga ice maps?
* Which exact tile IDs are used by those trees, and which exact neighbor tiles
  do they pair with in each direction?

The report keeps three tree masks separate:

* body: regular canopy/trunk body tiles only.
* visual: body plus lower edge/base tiles 233 and 234.
* roles: visual tree cells, but base tiles 210/211/212 are M and 233/234 are
  L/R so stack-role evidence is visible.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict, deque
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "Lib"))

from cf1_loader import load_map, repo_root  # noqa: E402
from tile_semantics import (  # noqa: E402
    ICE_GREEN_TREE_TILES,
    ICE_TREE_BODY_TILES,
    ICE_TRUNK_BODY_TILES,
    build_semantics,
)


REPO = repo_root()
DEFAULT_RUNTIME = REPO / "Run/Scripts/Common/Generated/Terrain.Ice.TreeRuntime.Sub0.js"
DEFAULT_JSON = REPO / "Documentation/IceTreeCorpusAudit.json"
DEFAULT_MD = REPO / "Documentation/IceTreeCorpusAudit.md"

TREE_EDGE_BASE_TILES = {233, 234}
TREE_VISUAL_TILES = ICE_TREE_BODY_TILES | TREE_EDGE_BASE_TILES
TREE_MIDDLE_BASE_TILES = {210, 211, 212}
TREE_LEFT_BASE_TILES = {233}
TREE_RIGHT_BASE_TILES = {234}
TREE_GROUND_BOUNDARY_TILES = {13, 24, 25, 44, 45, 63}
TREE_ROLE_CHARS = {"T", "L", "M", "R"}

DIRS8 = [
    ("NW", -1, -1),
    ("N", 0, -1),
    ("NE", 1, -1),
    ("W", -1, 0),
    ("E", 1, 0),
    ("SW", -1, 1),
    ("S", 0, 1),
    ("SE", 1, 1),
]
SHAPE_OFFSETS = [(dx, dy) for _, dx, dy in DIRS8]
CONNECT_OFFSETS = [("N", 0, -1), ("E", 1, 0), ("S", 0, 1), ("W", -1, 0)]


def resolve_path(value: str | Path) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path
    return REPO / path


def rel(path: str | Path) -> str:
    path = Path(path)
    try:
        return path.resolve().relative_to(REPO).as_posix()
    except ValueError:
        return path.as_posix()


def load_runtime(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-8")
    match = re.search(r"Terrain\.Ice\.Sub0\.TreeRuntime\s*=\s*(\{.*?\});", text, re.S)
    if not match:
        raise RuntimeError(f"could not find TreeRuntime assignment in {path}")
    return json.loads(match.group(1))


def ice_corpus_maps(paths: list[str]) -> list[Path]:
    if paths:
        return [resolve_path(path) for path in paths]

    root = REPO / "Run/Data/Amiga"
    out: list[Path] = []
    for path in sorted(root.glob("mapm*.map"), key=lambda p: (len(p.stem), p.stem)):
        world = load_map(path)
        if world and world.get("prefix") == "ice":
            out.append(path)
    return out


def tid_at(tiles: list[list[int]], width: int, height: int, x: int, y: int) -> int | None:
    if x < 0 or y < 0 or x >= width or y >= height:
        return None
    return tiles[y][x] & 0x1FF


def tree_tile_class(tile_id: int | None, semantics: Any | None = None) -> str:
    if tile_id is None:
        return "oob"
    if tile_id == 233:
        return "tree_left_base"
    if tile_id == 234:
        return "tree_right_base"
    if tile_id in TREE_MIDDLE_BASE_TILES:
        return "tree_middle_base"
    if tile_id in {190, 191, 192}:
        return "tree_middle_top"
    if tile_id == 213:
        return "tree_left_top"
    if tile_id == 214:
        return "tree_right_top"
    if tile_id in ICE_GREEN_TREE_TILES:
        return "tree_canopy"
    if tile_id in ICE_TRUNK_BODY_TILES:
        return "tree_trunk_body"
    if tile_id in TREE_GROUND_BOUNDARY_TILES:
        return "tree_ground_boundary"
    if semantics is not None:
        return semantics.visual_class(tile_id)
    return "other"


def is_tree_char(ch: str) -> bool:
    return ch in TREE_ROLE_CHARS


def tree_mask_char(tile_id: int, mode: str) -> str:
    if mode == "body":
        return "T" if tile_id in ICE_TREE_BODY_TILES else "."
    if mode == "visual":
        return "T" if tile_id in TREE_VISUAL_TILES else "."
    if mode == "roles":
        if tile_id in TREE_MIDDLE_BASE_TILES:
            return "M"
        if tile_id in TREE_LEFT_BASE_TILES:
            return "L"
        if tile_id in TREE_RIGHT_BASE_TILES:
            return "R"
        return "T" if tile_id in TREE_VISUAL_TILES else "."
    raise ValueError(f"unknown tree mask mode: {mode}")


def build_mask(world: dict[str, Any], mode: str) -> list[list[str]]:
    rows: list[list[str]] = []
    for row in world["tiles"]:
        rows.append([tree_mask_char(tile & 0x1FF, mode) for tile in row])
    return rows


def mask_tree_at(mask: list[list[str]], x: int, y: int) -> bool:
    if y < 0 or x < 0 or y >= len(mask) or x >= len(mask[y]):
        return False
    return is_tree_char(mask[y][x])


def shape_key(mask: list[list[str]], x: int, y: int) -> str:
    return "".join("T" if mask_tree_at(mask, x + dx, y + dy) else "." for dx, dy in SHAPE_OFFSETS)


def connect_key(mask: list[list[str]], x: int, y: int) -> str:
    return "".join("1" if mask_tree_at(mask, x + dx, y + dy) else "0" for _, dx, dy in CONNECT_OFFSETS)


def edge_suffix(width: int, height: int, x: int, y: int) -> str:
    x_part = "L" if x == 0 else "R" if x == width - 1 else "I"
    y_part = "B" if y == height - 1 else "N"
    return f"|{x_part}|{y_part}"


def middle_pair_key(mask: list[list[str]], width: int, height: int, x: int, y: int) -> str:
    return shape_key(mask, x, y - 1) + "/" + shape_key(mask, x, y) + edge_suffix(width, height, x, y)


def depth_to_bottom(mask: list[list[str]], x: int, y: int) -> int:
    depth = 0
    yy = y + 1
    while mask_tree_at(mask, x, yy):
        depth += 1
        yy += 1
    return depth


def run_top(mask: list[list[str]], x: int, y: int) -> int:
    yy = y
    while mask_tree_at(mask, x, yy - 1):
        yy -= 1
    return yy


def run_bottom(mask: list[list[str]], x: int, y: int) -> int:
    yy = y
    while mask_tree_at(mask, x, yy + 1):
        yy += 1
    return yy


def local_window(mask: list[list[str]], x: int, y: int, size: int) -> str:
    radius = size // 2
    rows: list[str] = []
    for yy in range(y - radius, y + radius + 1):
        row: list[str] = []
        for xx in range(x - radius, x + radius + 1):
            row.append(mask[yy][xx] if 0 <= yy < len(mask) and 0 <= xx < len(mask[yy]) else ".")
        rows.append("".join(row))
    return "/".join(rows)


def compact_counter(counter: Counter, limit: int | None = None) -> dict[str, int]:
    items = counter.most_common(limit) if limit else sorted(counter.items(), key=lambda item: str(item[0]))
    return {str(key): int(count) for key, count in items}


def top_items(counter: Counter, limit: int = 20) -> list[dict[str, Any]]:
    return [{"key": str(key), "count": int(count)} for key, count in counter.most_common(limit)]


def top_pairs(counter: Counter, limit: int | None = 40) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for key, count in counter.most_common(limit):
        source, direction, dest, dest_class = key
        out.append(
            {
                "sourceTile": int(source),
                "direction": direction,
                "neighborTile": None if dest is None else int(dest),
                "neighborClass": dest_class,
                "count": int(count),
            }
        )
    return out


def counter_samples(samples: dict[str, list[dict[str, Any]]], key: str, value: dict[str, Any], limit: int = 8) -> None:
    bucket = samples[key]
    if len(bucket) < limit:
        bucket.append(value)


def collect_components(mask: list[list[str]], map_name: str, mode: str) -> tuple[Counter, dict[str, list[dict[str, Any]]]]:
    height = len(mask)
    width = len(mask[0]) if height else 0
    visited = [[False] * width for _ in range(height)]
    counts: Counter[str] = Counter()
    samples: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for y in range(height):
        for x in range(width):
            if visited[y][x] or not is_tree_char(mask[y][x]):
                continue
            queue: deque[tuple[int, int]] = deque([(x, y)])
            visited[y][x] = True
            cells: list[tuple[int, int]] = []
            while queue:
                cx, cy = queue.popleft()
                cells.append((cx, cy))
                for _, dx, dy in DIRS8:
                    nx, ny = cx + dx, cy + dy
                    if nx < 0 or ny < 0 or nx >= width or ny >= height:
                        continue
                    if visited[ny][nx] or not is_tree_char(mask[ny][nx]):
                        continue
                    visited[ny][nx] = True
                    queue.append((nx, ny))

            min_x = min(cx for cx, _ in cells)
            max_x = max(cx for cx, _ in cells)
            min_y = min(cy for _, cy in cells)
            max_y = max(cy for _, cy in cells)
            cell_set = set(cells)
            rows = []
            for yy in range(min_y, max_y + 1):
                row = []
                for xx in range(min_x, max_x + 1):
                    row.append(mask[yy][xx] if (xx, yy) in cell_set else ".")
                rows.append("".join(row))
            key = f"{max_x - min_x + 1}x{max_y - min_y + 1}:" + "/".join(rows)
            counts[key] += 1
            counter_samples(
                samples,
                key,
                {
                    "map": map_name,
                    "mode": mode,
                    "x": min_x,
                    "y": min_y,
                    "width": max_x - min_x + 1,
                    "height": max_y - min_y + 1,
                    "cells": len(cells),
                },
            )

    return counts, samples


def collect_vertical_columns(
    world: dict[str, Any],
    mask: list[list[str]],
    mode: str,
    samples: dict[str, list[dict[str, Any]]],
    map_name: str,
) -> Counter:
    counts: Counter[str] = Counter()
    tiles = world["tiles"]
    width, height = world["width"], world["height"]
    for x in range(width):
        y = 0
        while y < height:
            if not is_tree_char(mask[y][x]):
                y += 1
                continue
            start = y
            seq: list[int] = []
            roles: list[str] = []
            while y < height and is_tree_char(mask[y][x]):
                seq.append(tiles[y][x] & 0x1FF)
                roles.append(mask[y][x])
                y += 1
            key = "-".join(str(tile) for tile in seq)
            counts[key] += 1
            counter_samples(
                samples,
                f"{mode}:{key}",
                {"map": map_name, "x": x, "y": start, "tiles": seq, "roles": "".join(roles)},
            )
    return counts


def collect_horizontal_role_runs(
    world: dict[str, Any],
    role_mask: list[list[str]],
    samples: dict[str, list[dict[str, Any]]],
    map_name: str,
) -> Counter:
    counts: Counter[str] = Counter()
    tiles = world["tiles"]
    width, height = world["width"], world["height"]
    for y in range(height):
        x = 0
        while x < width:
            if role_mask[y][x] not in {"L", "M", "R"}:
                x += 1
                continue
            start = x
            role_seq: list[str] = []
            tile_seq: list[int] = []
            while x < width and role_mask[y][x] in {"L", "M", "R"}:
                role_seq.append(role_mask[y][x])
                tile_seq.append(tiles[y][x] & 0x1FF)
                x += 1
            key = "".join(role_seq) + ":" + "-".join(str(tile) for tile in tile_seq)
            counts[key] += 1
            counter_samples(
                samples,
                key,
                {"map": map_name, "x": start, "y": y, "roles": "".join(role_seq), "tiles": tile_seq},
            )
    return counts


def sorted_runtime_keys(runtime: dict[str, Any], table: str) -> set[str]:
    value = runtime.get(table)
    if not value:
        return set()
    if isinstance(value, list):
        return {str(item) for item in value}
    if isinstance(value, dict):
        out: set[str] = set()
        for items in value.values():
            if isinstance(items, list):
                out.update(str(item) for item in items)
        return out
    return set()


def analyze_map(path: Path, semantics: Any) -> dict[str, Any]:
    world = load_map(path)
    if not world:
        raise RuntimeError(f"could not load map: {path}")
    if world.get("prefix") != "ice":
        raise RuntimeError(f"not an ice map: {path}")

    map_name = path.name
    tiles = world["tiles"]
    width, height = world["width"], world["height"]
    masks = {mode: build_mask(world, mode) for mode in ("body", "visual", "roles")}

    tile_counts = Counter((tile & 0x1FF) for row in tiles for tile in row)
    class_counts = Counter()
    for tile in TREE_VISUAL_TILES:
        if tile_counts[tile]:
            class_counts[tree_tile_class(tile, semantics)] += tile_counts[tile]
    local_counts: dict[str, dict[int, Counter[str]]] = {
        mode: {size: Counter() for size in (3, 5, 7)} for mode in masks
    }
    shape_counts: dict[str, Counter[str]] = {mode: Counter() for mode in ("body", "visual", "roles")}
    connect_counts: dict[str, Counter[str]] = {mode: Counter() for mode in ("body", "visual", "roles")}
    shape_connect_counts: dict[str, Counter[str]] = {mode: Counter() for mode in ("body", "visual", "roles")}
    shape_connect_depth_counts: dict[str, Counter[str]] = {mode: Counter() for mode in ("body", "visual", "roles")}
    bottom_shape_counts: dict[str, Counter[str]] = {mode: Counter() for mode in ("body", "visual", "roles")}
    tile_context_counts: dict[int, Counter[str]] = defaultdict(Counter)
    role_base_middle_pair_counts: Counter[str] = Counter()

    direction_pair_counts: Counter[tuple[int, str, int | None, str]] = Counter()
    class_pair_counts: Counter[str] = Counter()
    source_direction_tiles: dict[int, dict[str, Counter[int | None]]] = defaultdict(lambda: defaultdict(Counter))
    source_direction_classes: dict[int, dict[str, Counter[str]]] = defaultdict(lambda: defaultdict(Counter))
    samples: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for y in range(height):
        for x in range(width):
            tile = tiles[y][x] & 0x1FF

            if tile in TREE_VISUAL_TILES:
                source_class = tree_tile_class(tile, semantics)
                for direction, dx, dy in DIRS8:
                    neighbor = tid_at(tiles, width, height, x + dx, y + dy)
                    neighbor_class = tree_tile_class(neighbor, semantics)
                    direction_pair_counts[(tile, direction, neighbor, neighbor_class)] += 1
                    class_pair_counts[f"{source_class}:{direction}:{neighbor_class}"] += 1
                    source_direction_tiles[tile][direction][neighbor] += 1
                    source_direction_classes[tile][direction][neighbor_class] += 1

            for mode, mask in masks.items():
                if not is_tree_char(mask[y][x]):
                    continue
                for size in (3, 5, 7):
                    key = local_window(mask, x, y, size)
                    local_counts[mode][size][key] += 1
                    counter_samples(
                        samples,
                        f"{mode}:local{size}:{key}",
                        {"map": map_name, "x": x, "y": y, "tile": tile, "char": mask[y][x]},
                    )

                sh = shape_key(mask, x, y)
                ck = connect_key(mask, x, y)
                depth = depth_to_bottom(mask, x, y)
                top = run_top(mask, x, y)
                bottom = run_bottom(mask, x, y)
                shape_counts[mode][sh] += 1
                connect_counts[mode][ck] += 1
                shape_connect_counts[mode][f"{sh}|{ck}"] += 1
                shape_connect_depth_counts[mode][f"{sh}|{ck}|d{depth}|h{bottom - top + 1}"] += 1
                if depth == 0:
                    bottom_shape_counts[mode][sh + edge_suffix(width, height, x, y)] += 1
                if mode == "roles" and mask[y][x] in {"L", "M", "R"}:
                    role_base_middle_pair_counts[middle_pair_key(mask, width, height, x, y)] += 1
                if mode == "body" and tile in TREE_VISUAL_TILES:
                    tile_context_counts[tile][f"{sh}|{ck}|d{depth}|h{bottom - top + 1}"] += 1

    component_counts: dict[str, Counter[str]] = {}
    component_samples: dict[str, list[dict[str, Any]]] = {}
    for mode, mask in masks.items():
        counts, comp_samples = collect_components(mask, map_name, mode)
        component_counts[mode] = counts
        for key, values in comp_samples.items():
            component_samples[f"{mode}:{key}"] = values

    column_samples: dict[str, list[dict[str, Any]]] = defaultdict(list)
    column_counts = {
        mode: collect_vertical_columns(world, masks[mode], mode, column_samples, map_name)
        for mode in ("body", "visual", "roles")
    }
    horizontal_role_runs = collect_horizontal_role_runs(world, masks["roles"], column_samples, map_name)

    by_source: dict[str, Any] = {}
    for source in sorted(source_direction_tiles):
        by_source[str(source)] = {}
        for direction, _, _ in DIRS8:
            by_source[str(source)][direction] = {
                "topTiles": [
                    {"tile": None if tile is None else int(tile), "count": int(count)}
                    for tile, count in source_direction_tiles[source][direction].most_common(12)
                ],
                "classes": compact_counter(source_direction_classes[source][direction], 12),
            }

    return {
        "map": rel(path),
        "width": width,
        "height": height,
        "tileInventory": {
            "visualTreeCells": int(sum(tile_counts[tile] for tile in TREE_VISUAL_TILES)),
            "bodyTreeCells": int(sum(tile_counts[tile] for tile in ICE_TREE_BODY_TILES)),
            "edgeBaseCells": int(sum(tile_counts[tile] for tile in TREE_EDGE_BASE_TILES)),
            "byTile": {str(tile): int(tile_counts[tile]) for tile in sorted(TREE_VISUAL_TILES) if tile_counts[tile]},
            "byClass": compact_counter(class_counts),
        },
        "layoutCounts": {
            mode: {
                f"local{size}": compact_counter(local_counts[mode][size])
                for size in (3, 5, 7)
            }
            for mode in masks
        },
        "shapeCounts": {mode: compact_counter(shape_counts[mode]) for mode in masks},
        "connectCounts": {mode: compact_counter(connect_counts[mode]) for mode in masks},
        "shapeConnectCounts": {mode: compact_counter(shape_connect_counts[mode]) for mode in masks},
        "shapeConnectDepthCounts": {mode: compact_counter(shape_connect_depth_counts[mode]) for mode in masks},
        "bottomShapeCounts": {mode: compact_counter(bottom_shape_counts[mode]) for mode in masks},
        "roleBaseMiddlePairCounts": compact_counter(role_base_middle_pair_counts),
        "componentLayouts": {
            mode: compact_counter(component_counts[mode]) for mode in masks
        },
        "verticalColumns": {
            mode: compact_counter(column_counts[mode]) for mode in masks
        },
        "horizontalRoleRuns": compact_counter(horizontal_role_runs),
        "tileContexts": {
            str(tile): compact_counter(counter) for tile, counter in sorted(tile_context_counts.items())
        },
        "tilePairs": {
            "directionalCounts": top_pairs(direction_pair_counts, None),
            "topDirectional": top_pairs(direction_pair_counts, 80),
            "classDirectional": compact_counter(class_pair_counts),
            "bySourceTile": by_source,
        },
        "samples": {
            "layouts": {
                key: value
                for key, value in samples.items()
                if ":local5:" in key or ":local7:" in key
            },
            "components": component_samples,
            "columns": dict(column_samples),
        },
    }


def merge_map_reports(maps: list[dict[str, Any]], runtime: dict[str, Any]) -> dict[str, Any]:
    totals = {
        "maps": len(maps),
        "visualTreeCells": sum(item["tileInventory"]["visualTreeCells"] for item in maps),
        "bodyTreeCells": sum(item["tileInventory"]["bodyTreeCells"] for item in maps),
        "edgeBaseCells": sum(item["tileInventory"]["edgeBaseCells"] for item in maps),
    }

    counters: dict[str, Counter[str]] = defaultdict(Counter)
    tile_inventory = Counter()
    tile_class_inventory = Counter()
    directional_pairs: Counter[tuple[int, str, int | None, str]] = Counter()
    class_pairs: Counter[str] = Counter()
    by_source_tiles: dict[int, dict[str, Counter[int | None]]] = defaultdict(lambda: defaultdict(Counter))
    by_source_classes: dict[int, dict[str, Counter[str]]] = defaultdict(lambda: defaultdict(Counter))
    samples: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for item in maps:
        for tile, count in item["tileInventory"]["byTile"].items():
            tile_inventory[int(tile)] += count
        for cls, count in item["tileInventory"]["byClass"].items():
            tile_class_inventory[cls] += count

        for mode, by_size in item["layoutCounts"].items():
            for size_name, counts in by_size.items():
                counters[f"{mode}:{size_name}"].update(counts)
        for group_name in (
            "shapeCounts",
            "connectCounts",
            "shapeConnectCounts",
            "shapeConnectDepthCounts",
            "bottomShapeCounts",
            "componentLayouts",
            "verticalColumns",
        ):
            for mode, counts in item[group_name].items():
                counters[f"{group_name}:{mode}"].update(counts)
        counters["roleBaseMiddlePairCounts"].update(item["roleBaseMiddlePairCounts"])
        counters["horizontalRoleRuns"].update(item["horizontalRoleRuns"])

        for pair in item["tilePairs"].get("directionalCounts", item["tilePairs"]["topDirectional"]):
            source = pair["sourceTile"]
            direction = pair["direction"]
            neighbor = pair["neighborTile"]
            neighbor_class = pair["neighborClass"]
            count = pair["count"]
            directional_pairs[
                (
                    source,
                    direction,
                    neighbor,
                    neighbor_class,
                )
            ] += count
            by_source_tiles[source][direction][neighbor] += count
            by_source_classes[source][direction][neighbor_class] += count
        class_pairs.update(item["tilePairs"]["classDirectional"])

        for sample_group in item["samples"].values():
            for key, values in sample_group.items():
                bucket = samples[key]
                for value in values:
                    if len(bucket) < 8:
                        bucket.append(value)

    by_source: dict[str, Any] = {}
    for source in sorted(by_source_tiles):
        by_source[str(source)] = {}
        for direction, _, _ in DIRS8:
            by_source[str(source)][direction] = {
                "topTiles": [
                    {"tile": None if tile is None else int(tile), "count": int(count)}
                    for tile, count in by_source_tiles[source][direction].most_common(12)
                ],
                "classes": compact_counter(by_source_classes[source][direction], 12),
            }

    runtime_shape_keys = set((runtime.get("shapeCandidates") or {}).keys())
    runtime_bottom_keys = sorted_runtime_keys(runtime, "bottomKeys")
    runtime_bottom_edge_keys = sorted_runtime_keys(runtime, "bottomEdgeKeys")
    runtime_middle_pair_keys = sorted_runtime_keys(runtime, "middlePairKeys")

    body_shape_counts = counters["shapeCounts:body"]
    visual_shape_counts = counters["shapeCounts:visual"]
    role_bottom_counts = counters["bottomShapeCounts:roles"]
    role_middle_pair_counts = counters["roleBaseMiddlePairCounts"]
    body_shapes_missing = Counter(
        {key: count for key, count in body_shape_counts.items() if key not in runtime_shape_keys}
    )
    visual_shapes_missing = Counter(
        {key: count for key, count in visual_shape_counts.items() if key not in runtime_shape_keys}
    )
    bottom_shapes_missing = Counter(
        {
            key: count
            for key, count in role_bottom_counts.items()
            if key not in runtime_bottom_edge_keys and key.split("|", 1)[0] not in runtime_bottom_keys
        }
    )
    middle_pairs_missing = Counter(
        {key: count for key, count in role_middle_pair_counts.items() if key not in runtime_middle_pair_keys}
    )

    return {
        "totals": totals,
        "tileInventory": {
            "byTile": {str(tile): int(tile_inventory[tile]) for tile in sorted(tile_inventory)},
            "byClass": compact_counter(tile_class_inventory),
        },
        "layouts": {key: compact_counter(counter) for key, counter in sorted(counters.items())},
        "topLayouts": {
            key: top_items(counter, 24) for key, counter in sorted(counters.items())
        },
        "tilePairs": {
            "topDirectional": top_pairs(directional_pairs, 120),
            "classDirectional": compact_counter(class_pairs, 120),
            "bySourceTile": by_source,
        },
        "runtimeComparison": {
            "runtime": rel(DEFAULT_RUNTIME),
            "shapeCandidateKeys": len(runtime_shape_keys),
            "bottomKeys": len(runtime_bottom_keys),
            "bottomEdgeKeys": len(runtime_bottom_edge_keys),
            "middlePairKeys": len(runtime_middle_pair_keys),
            "bodyShapeKeysMissingFromRuntimeShapeCandidates": compact_counter(body_shapes_missing, 80),
            "visualShapeKeysMissingFromRuntimeShapeCandidates": compact_counter(visual_shapes_missing, 80),
            "roleBottomKeysMissingFromRuntimeBottomKeys": compact_counter(bottom_shapes_missing, 80),
            "roleMiddlePairKeysMissingFromRuntime": compact_counter(middle_pairs_missing, 80),
        },
        "samples": dict(samples),
    }


def format_layout_key(key: str) -> str:
    if ":" in key and key.split(":", 1)[0].endswith("x"):
        _, key = key.split(":", 1)
    elif ":" in key and re.match(r"^\d+x\d+$", key.split(":", 1)[0]):
        _, key = key.split(":", 1)
    return key.replace("/", "\n")


def write_layout_examples(lines: list[str], title: str, items: list[dict[str, Any]], limit: int = 6) -> None:
    lines.append("")
    lines.append(f"## {title}")
    for item in items[:limit]:
        lines.append("")
        lines.append(f"count `{item['count']}`")
        lines.append("")
        lines.append("```text")
        lines.append(format_layout_key(item["key"]))
        lines.append("```")


def write_markdown(report: dict[str, Any], path: Path) -> None:
    merged = report["merged"]
    lines: list[str] = []
    lines.append("# Ice Tree Corpus Audit")
    lines.append("")
    lines.append("- Scope: CF1 retail Amiga ice maps, sub0.")
    lines.append("- Body mask: canopy plus trunk body tiles, excluding lower edge/base 233 and 234.")
    lines.append("- Visual mask: body mask plus 233 and 234.")
    lines.append("- Role mask: visual mask with 210/211/212 as M and 233/234 as L/R.")
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    lines.append("| maps | body tree cells | visual tree cells | edge/base cells |")
    lines.append("|---:|---:|---:|---:|")
    totals = merged["totals"]
    lines.append(
        f"| {totals['maps']} | {totals['bodyTreeCells']} | "
        f"{totals['visualTreeCells']} | {totals['edgeBaseCells']} |"
    )

    lines.append("")
    lines.append("## Tree Tile Inventory")
    lines.append("")
    lines.append("| tile | class | count |")
    lines.append("|---:|---|---:|")
    for tile, count in sorted(
        ((int(tile), count) for tile, count in merged["tileInventory"]["byTile"].items()),
        key=lambda item: (-item[1], item[0]),
    ):
        lines.append(f"| {tile} | {tree_tile_class(tile)} | {count} |")

    lines.append("")
    lines.append("## Top Directional Tile Pairs")
    lines.append("")
    lines.append("| source | direction | neighbor | neighbor class | count |")
    lines.append("|---:|---|---:|---|---:|")
    for pair in merged["tilePairs"]["topDirectional"][:40]:
        neighbor = "" if pair["neighborTile"] is None else pair["neighborTile"]
        lines.append(
            f"| {pair['sourceTile']} | {pair['direction']} | {neighbor} | "
            f"{pair['neighborClass']} | {pair['count']} |"
        )

    lines.append("")
    lines.append("## Stack Base Pair Evidence")
    for tile in (210, 211, 212, 233, 234):
        source = merged["tilePairs"]["bySourceTile"].get(str(tile))
        if not source:
            continue
        lines.append("")
        lines.append(f"### Tile {tile} ({tree_tile_class(tile)})")
        lines.append("")
        lines.append("| direction | top neighbor tiles | neighbor classes |")
        lines.append("|---|---|---|")
        for direction, _, _ in DIRS8:
            top_tiles = ", ".join(
                f"{rec['tile']}x{rec['count']}" for rec in source[direction]["topTiles"][:8]
            )
            classes = ", ".join(f"{cls}x{count}" for cls, count in source[direction]["classes"].items())
            lines.append(f"| {direction} | {top_tiles} | {classes} |")

    lines.append("")
    lines.append("## Top Vertical Tree Columns")
    lines.append("")
    lines.append("| visual tile sequence | count |")
    lines.append("|---|---:|")
    for item in merged["topLayouts"].get("verticalColumns:visual", [])[:24]:
        lines.append(f"| `{item['key']}` | {item['count']} |")

    lines.append("")
    lines.append("## Top Horizontal Role Runs")
    lines.append("")
    lines.append("| roles and tiles | count |")
    lines.append("|---|---:|")
    for item in merged["topLayouts"].get("horizontalRoleRuns", [])[:24]:
        lines.append(f"| `{item['key']}` | {item['count']} |")

    rc = merged["runtimeComparison"]
    lines.append("")
    lines.append("## Runtime Coverage")
    lines.append("")
    lines.append("| table | runtime keys | corpus misses shown |")
    lines.append("|---|---:|---:|")
    lines.append(
        "| shapeCandidates/body | "
        f"{rc['shapeCandidateKeys']} | {len(rc['bodyShapeKeysMissingFromRuntimeShapeCandidates'])} |"
    )
    lines.append(
        "| shapeCandidates/visual | "
        f"{rc['shapeCandidateKeys']} | {len(rc['visualShapeKeysMissingFromRuntimeShapeCandidates'])} |"
    )
    lines.append(
        f"| bottomKeys | {rc['bottomKeys']} + {rc['bottomEdgeKeys']} edge | "
        f"{len(rc['roleBottomKeysMissingFromRuntimeBottomKeys'])} |"
    )
    lines.append(
        f"| middlePairKeys | {rc['middlePairKeys']} | {len(rc['roleMiddlePairKeysMissingFromRuntime'])} |"
    )

    for title, key in (
        ("Top Body Local 5x5 Layouts", "body:local5"),
        ("Top Visual Local 5x5 Layouts", "visual:local5"),
        ("Top Role Local 5x5 Layouts", "roles:local5"),
        ("Top Role Component Layouts", "componentLayouts:roles"),
    ):
        write_layout_examples(lines, title, merged["topLayouts"].get(key, []), 6)

    for title, data_key in (
        ("Body shape keys missing from runtime shape candidates", "bodyShapeKeysMissingFromRuntimeShapeCandidates"),
        ("Role bottom keys missing from runtime bottom keys", "roleBottomKeysMissingFromRuntimeBottomKeys"),
        ("Role middle-pair keys missing from runtime", "roleMiddlePairKeysMissingFromRuntime"),
    ):
        data = rc.get(data_key) or {}
        if not data:
            continue
        lines.append("")
        lines.append(f"## {title}")
        lines.append("")
        lines.append("| key | count |")
        lines.append("|---|---:|")
        for key, count in list(data.items())[:30]:
            lines.append(f"| `{key}` | {count} |")

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_report(args: argparse.Namespace) -> dict[str, Any]:
    semantics = build_semantics("ice", "sub0")
    runtime = load_runtime(resolve_path(args.runtime))
    maps = [analyze_map(path, semantics) for path in ice_corpus_maps(args.map)]
    merged = merge_map_reports(maps, runtime)
    return {
        "schema": 1,
        "description": "Authored ice tree char layouts and exact tile-pair evidence.",
        "tileSets": {
            "body": sorted(ICE_TREE_BODY_TILES),
            "visualExtraEdgeBase": sorted(TREE_EDGE_BASE_TILES),
            "visual": sorted(TREE_VISUAL_TILES),
            "roleMiddleBase": sorted(TREE_MIDDLE_BASE_TILES),
            "roleLeftBase": sorted(TREE_LEFT_BASE_TILES),
            "roleRightBase": sorted(TREE_RIGHT_BASE_TILES),
            "treeGroundBoundary": sorted(TREE_GROUND_BOUNDARY_TILES),
        },
        "runtime": rel(resolve_path(args.runtime)),
        "merged": merged,
        "maps": maps,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--map", action="append", default=[], help="Ice .map path; can be repeated")
    parser.add_argument("--runtime", default=str(DEFAULT_RUNTIME))
    parser.add_argument("--json-output", default=str(DEFAULT_JSON))
    parser.add_argument("--md-output", default=str(DEFAULT_MD))
    args = parser.parse_args()

    report = build_report(args)
    json_path = resolve_path(args.json_output)
    md_path = resolve_path(args.md_output)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    write_markdown(report, md_path)

    totals = report["merged"]["totals"]
    print(
        f"maps={totals['maps']} bodyTreeCells={totals['bodyTreeCells']} "
        f"visualTreeCells={totals['visualTreeCells']} edgeBaseCells={totals['edgeBaseCells']}"
    )
    print(f"json={rel(json_path)}")
    print(f"markdown={rel(md_path)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
