"""Validate an executable-generated ice terrace map against shipped-map grammar.

The audit is deliberately independent of MapGen's intent map.  It reads the
saved CF1 map and checks the pixels' tile vocabulary: the corner cliff must
finish as a clipped phrase, small/malformed tree remnants are rejected, and
tree-adjacent snow tiles must use neighbour patterns observed in retail maps.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import deque
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "Lib"))

from cf1_loader import find_cliff_clusters, load_map, repo_root  # noqa: E402
from tile_semantics import ICE_TREE_BODY_TILES  # noqa: E402


TREE_EDGE_BASE_TILES = {233, 234}
TREE_VISUAL_TILES = ICE_TREE_BODY_TILES | TREE_EDGE_BASE_TILES
TREE_STACK_TILES = {210, 211, 212, 213, 214, 233, 234}
TREE_GROUND_BOUNDARY_TILES = {13, 24, 25, 44, 45, 63}
ORIENTATION_EDGES = {
    "nw": ("north", "west"),
    "ne": ("north", "east"),
    "sw": ("south", "west"),
    "se": ("south", "east"),
}


def tile_id(value: int) -> int:
    return value & 0x1FF


def ice_corpus_maps() -> list[Path]:
    root = repo_root() / "Run/Data/Amiga"
    maps: list[Path] = []
    for path in sorted(root.glob("mapm*.map"), key=lambda p: (len(p.stem), p.stem)):
        world = load_map(path)
        if world and world.get("prefix") == "ice":
            maps.append(path)
    return maps


def tree_mask(tiles: list[list[int]], x: int, y: int) -> int:
    height = len(tiles)
    width = len(tiles[0])
    mask = 0
    for bit, (dx, dy) in enumerate(((0, -1), (1, 0), (0, 1), (-1, 0))):
        nx, ny = x + dx, y + dy
        if 0 <= nx < width and 0 <= ny < height:
            if tile_id(tiles[ny][nx]) in TREE_VISUAL_TILES:
                mask |= 1 << bit
    return mask


def mine_corpus_grammar() -> tuple[set[tuple[int, int]], set[tuple[int, int]]]:
    boundary_masks: set[tuple[int, int]] = set()
    stack_pairs: set[tuple[int, int]] = set()
    for path in ice_corpus_maps():
        world = load_map(path)
        if not world:
            continue
        tiles = world["tiles"]
        for y, row in enumerate(tiles):
            for x, raw in enumerate(row):
                current = tile_id(raw)
                mask = tree_mask(tiles, x, y)
                if current in TREE_GROUND_BOUNDARY_TILES and mask:
                    boundary_masks.add((current, mask))
                if y + 1 < world["height"]:
                    below = tile_id(tiles[y + 1][x])
                    if current in TREE_STACK_TILES or below in TREE_STACK_TILES:
                        stack_pairs.add((current, below))
    return boundary_masks, stack_pairs


def runs(values: set[int]) -> list[tuple[int, int]]:
    if not values:
        return []
    ordered = sorted(values)
    out: list[tuple[int, int]] = []
    start = previous = ordered[0]
    for value in ordered[1:]:
        if value != previous + 1:
            out.append((start, previous))
            start = value
        previous = value
    out.append((start, previous))
    return out


def longest_run(values: set[int]) -> tuple[int, int] | None:
    available = runs(values)
    return max(available, key=lambda r: r[1] - r[0], default=None)


def select_corner_cliff(world: dict, orientation: str) -> dict | None:
    vertical, horizontal = ORIENTATION_EDGES[orientation]
    width, height = world["width"], world["height"]
    candidates = []
    for cluster in find_cliff_clusters(world):
        cells = cluster["cells"]
        touches_vertical = any(
            y == (0 if vertical == "north" else height - 1) for _, y, _ in cells
        )
        touches_horizontal = any(
            x == (0 if horizontal == "west" else width - 1) for x, _, _ in cells
        )
        if touches_vertical and touches_horizontal:
            candidates.append(cluster)
    return max(candidates, key=lambda c: c["count"], default=None)


def detect_corner_orientation(world: dict) -> str | None:
    """Return the corner owned by the largest two-edge cliff cluster."""
    candidates = [
        (select_corner_cliff(world, orientation), orientation)
        for orientation in ORIENTATION_EDGES
    ]
    candidates = [item for item in candidates if item[0] is not None]
    if not candidates:
        return None
    return max(candidates, key=lambda item: item[0]["count"])[1]


def validate_cliff(world: dict, orientation: str) -> tuple[list[str], dict]:
    errors: list[str] = []
    cluster = select_corner_cliff(world, orientation)
    if not cluster:
        return [f"no cliff cluster touches both {ORIENTATION_EDGES[orientation]} edges"], {}

    vertical, horizontal = ORIENTATION_EDGES[orientation]
    width, height = world["width"], world["height"]
    cells = {(x, y) for x, y, _ in cluster["cells"]}
    boundary_y = 0 if vertical == "north" else height - 1
    inward_y = 1 if vertical == "north" else -1
    boundary = longest_run({x for x, y in cells if y == boundary_y})
    adjacent = longest_run({x for x, y in cells if y == boundary_y + inward_y})

    if boundary is None:
        errors.append("cliff has no perpendicular-edge phrase")
    else:
        boundary_len = boundary[1] - boundary[0] + 1
        if not 3 <= boundary_len <= 5:
            errors.append(f"cliff boundary phrase is {boundary_len} cells, expected 3-5")
    if boundary and adjacent:
        overlap = min(boundary[1], adjacent[1]) - max(boundary[0], adjacent[0]) + 1
        adjacent_len = adjacent[1] - adjacent[0] + 1
        minimum_overlap = min(
            boundary[1] - boundary[0] + 1,
            adjacent[1] - adjacent[0] + 1,
        ) - 1
        if overlap < minimum_overlap:
            errors.append("cliff's first two edge rows do not form one overlapping phrase")
        if adjacent_len < boundary[1] - boundary[0] + 1 or adjacent_len > 6:
            errors.append("cliff's interior edge row has an invalid width")
        extends_toward_side = (
            adjacent[0] < boundary[0] if horizontal == "west" else adjacent[1] > boundary[1]
        )
        if not extends_toward_side:
            errors.append("cliff ends as a flat wall instead of a clipped diagonal phrase")
    elif boundary:
        errors.append("cliff boundary phrase has no connected interior row")

    side_x = 0 if horizontal == "west" else width - 1
    side_run = longest_run({y for x, y in cells if x == side_x})
    if side_run is None or not 3 <= side_run[1] - side_run[0] + 1 <= 6:
        errors.append("cliff's side-edge phrase is incomplete")

    details = {
        "clusterTiles": cluster["count"],
        "boundaryRun": boundary,
        "adjacentRun": adjacent,
        "sideRun": side_run,
    }
    return errors, details


def tree_components(world: dict) -> list[list[tuple[int, int]]]:
    tiles = world["tiles"]
    width, height = world["width"], world["height"]
    remaining = {
        (x, y)
        for y in range(height)
        for x in range(width)
        if tile_id(tiles[y][x]) in TREE_VISUAL_TILES
    }
    components = []
    while remaining:
        start = remaining.pop()
        component = [start]
        queue = deque([start])
        while queue:
            x, y = queue.popleft()
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                cell = (x + dx, y + dy)
                if cell in remaining:
                    remaining.remove(cell)
                    component.append(cell)
                    queue.append(cell)
        components.append(component)
    return components


def validate_trees(
    world: dict,
    allowed_boundary_masks: set[tuple[int, int]],
    allowed_stack_pairs: set[tuple[int, int]],
) -> tuple[list[str], list[str], dict]:
    errors: list[str] = []
    warnings: list[str] = []
    tiles = world["tiles"]
    width, height = world["width"], world["height"]
    components = tree_components(world)

    malformed = []
    for component in components:
        xs = [p[0] for p in component]
        ys = [p[1] for p in component]
        min_x, max_x, min_y, max_y = min(xs), max(xs), min(ys), max(ys)
        box_width, box_height = max_x - min_x + 1, max_y - min_y + 1
        density = len(component) / (box_width * box_height)
        touches_boundary = min_x == 0 or min_y == 0 or max_x == width - 1 or max_y == height - 1
        shallow_boundary = touches_boundary and len(component) <= 16 and (
            box_height <= 3 or box_width <= 3
        )
        if (len(component) <= 4 and not touches_boundary) or (
            len(component) <= 24 and density < 0.625
        ) or shallow_boundary:
            malformed.append({
                "at": [min_x, min_y], "tiles": len(component),
                "box": [box_width, box_height], "density": round(density, 3),
            })
    if malformed:
        errors.append(f"{len(malformed)} malformed/truncated tree component(s): {malformed[:6]}")

    invalid_stacks = []
    novel_stacks = []
    novel_boundaries = []
    for y, row in enumerate(tiles):
        for x, raw in enumerate(row):
            current = tile_id(raw)
            if current in TREE_GROUND_BOUNDARY_TILES:
                mask = tree_mask(tiles, x, y)
                if mask and (current, mask) not in allowed_boundary_masks:
                    novel_boundaries.append([x, y, current, mask])
                # These are the three vertical snow strips applied directly
                # east of a tree.  A tree-neighbour occurrence without its
                # western owner is a detached/truncated shadow.
                if current in {24, 45, 63} and mask and not (mask & 8):
                    errors.append(
                        f"detached tree snow-edge tile {current} at ({x},{y}) mask={mask}"
                    )
            if current in {233, 234}:
                above = tile_id(tiles[y - 1][x]) if y else -1
                if above not in TREE_VISUAL_TILES:
                    invalid_stacks.append([x, y, above, current])
                elif (above, current) not in allowed_stack_pairs:
                    novel_stacks.append([x, y, above, current])
            if current in {213, 214} and y + 1 < height:
                below = tile_id(tiles[y + 1][x])
                if below not in TREE_VISUAL_TILES:
                    invalid_stacks.append([x, y, current, below])
                elif (current, below) not in allowed_stack_pairs:
                    novel_stacks.append([x, y, current, below])

    if invalid_stacks:
        errors.append(f"{len(invalid_stacks)} structurally invalid tree stack(s): {invalid_stacks[:8]}")
    if novel_stacks:
        warnings.append(
            f"{len(novel_stacks)} valid tree stack pair(s) not sampled in retail maps: "
            f"{novel_stacks[:8]}"
        )
    if novel_boundaries:
        warnings.append(
            f"{len(novel_boundaries)} valid tree/snow neighbour pattern(s) not sampled in retail maps: "
            f"{novel_boundaries[:8]}"
        )

    details = {
        "treeComponents": len(components),
        "malformedComponents": len(malformed),
        "invalidStackPairs": len(invalid_stacks),
        "novelStackPairs": len(novel_stacks),
        "novelSnowBoundaryNeighbours": len(novel_boundaries),
    }
    return errors, warnings, details


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("map_path", type=Path)
    parser.add_argument(
        "--orientation",
        choices=["auto", *sorted(ORIENTATION_EDGES)],
        default="auto",
    )
    parser.add_argument("--json-output", type=Path)
    args = parser.parse_args()

    world = load_map(args.map_path)
    if not world:
        print(f"ERROR: could not load {args.map_path}", file=sys.stderr)
        return 2
    if world.get("prefix") != "ice":
        print(f"ERROR: expected ice map, got {world.get('prefix')}", file=sys.stderr)
        return 2

    orientation = (
        detect_corner_orientation(world)
        if args.orientation == "auto"
        else args.orientation
    )
    boundary_masks, stack_pairs = mine_corpus_grammar()
    if orientation is None:
        cliff_errors, cliff_details = ["no corner-anchored cliff found"], {}
    else:
        cliff_errors, cliff_details = validate_cliff(world, orientation)
    tree_errors, warnings, tree_details = validate_trees(world, boundary_masks, stack_pairs)
    errors = cliff_errors + tree_errors
    report = {
        "map": str(args.map_path),
        "orientation": orientation,
        "size": [world["width"], world["height"]],
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "cliff": cliff_details,
        "trees": tree_details,
        "corpusGrammar": {
            "boundaryPatterns": len(boundary_masks),
            "verticalStackPairs": len(stack_pairs),
        },
    }
    if args.json_output:
        args.json_output.parent.mkdir(parents=True, exist_ok=True)
        args.json_output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
