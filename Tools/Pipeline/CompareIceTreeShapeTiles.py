"""Compare generated ice tree tile choices against original-map patterns.

This is a read-only oracle for the ice tree renderer. It reverses one or more
original ice maps into the same broad charmap alphabet used by MapToCharMap,
then records which tile IDs the original maps used for each local tree shape.

Typical use while debugging seed 3156408432:

  python Tools/Pipeline/CompareIceTreeShapeTiles.py ^
    --oracle-map Run/Data/Amiga/mapm15.map ^
    --target-map Run/random.map ^
    --target-charmap Run/random.icecharmap.txt ^
    --coords 57,13 57,12 56,12 56,11 55,10 55,9 55,8 55,7 54,6

Coordinates are zero-based map cells.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Lib"))
from cf1_loader import load_map, repo_root  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from MapToCharMap import load_tile_primaries, tile_to_char  # noqa: E402


TREE_CHARS = {"T", "L", "M", "R"}
EDGE_OFFSETS = [(-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1)]


def resolve_path(value: str | Path) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path
    return repo_root() / path


def load_charmap(path: Path) -> list[str]:
    rows: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw or raw.startswith("# "):
            continue
        rows.append(raw.rstrip("\n"))
    return rows


def charmap_from_world(world: dict[str, Any], primaries: dict[int, str]) -> list[str]:
    rows: list[str] = []
    for y in range(world["height"]):
        chars: list[str] = []
        for x in range(world["width"]):
            chars.append(tile_to_char(world["tiles"][y][x] & 0x1FF, primaries))
        rows.append("".join(chars))
    return rows


def is_tree(chars: list[str], x: int, y: int) -> bool:
    if not chars:
        return False
    height = len(chars)
    width = len(chars[0])
    if x < 0:
        x = 0
    elif x >= width:
        x = width - 1
    if y < 0:
        y = 0
    elif y >= height:
        y = height - 1
    return chars[y][x] in TREE_CHARS


def char_at(chars: list[str], x: int, y: int) -> str:
    if 0 <= y < len(chars) and 0 <= x < len(chars[y]):
        return chars[y][x]
    return "#"


def tile_at(tiles: list[list[int]], x: int, y: int) -> int | None:
    if 0 <= y < len(tiles) and 0 <= x < len(tiles[y]):
        return tiles[y][x] & 0x1FF
    return None


def shape_key(chars: list[str], x: int, y: int) -> str:
    return "".join("T" if is_tree(chars, x + dx, y + dy) else "." for dx, dy in EDGE_OFFSETS)


def connect_key(chars: list[str], x: int, y: int) -> str:
    return (
        ("1" if is_tree(chars, x, y - 1) else "0")
        + ("1" if is_tree(chars, x + 1, y) else "0")
        + ("1" if is_tree(chars, x, y + 1) else "0")
        + ("1" if is_tree(chars, x - 1, y) else "0")
    )


def local_chars(chars: list[str], x: int, y: int, radius: int = 2) -> list[str]:
    out: list[str] = []
    for yy in range(y - radius, y + radius + 1):
        row: list[str] = []
        for xx in range(x - radius, x + radius + 1):
            row.append("@" if xx == x and yy == y else char_at(chars, xx, yy))
        out.append("".join(row))
    return out


def distance_to_column_bottom(chars: list[str], x: int, y: int) -> int:
    bottom = y
    while bottom + 1 < len(chars) and is_tree(chars, x, bottom + 1):
        bottom += 1
    return bottom - y


def depth_bucket(distance: int) -> str:
    return str(distance) if distance < 4 else "4+"


def parse_coords(values: list[str]) -> list[tuple[int, int]]:
    coords: list[tuple[int, int]] = []
    for value in values:
        for part in re.split(r"[;\s]+", value.strip()):
            if not part:
                continue
            match = re.fullmatch(r"(\d+),(\d+)", part)
            if not match:
                raise ValueError(f"invalid coord {part!r}; expected x,y")
            coords.append((int(match.group(1)), int(match.group(2))))
    return coords


class Oracle:
    def __init__(self) -> None:
        self.by_shape_connect: defaultdict[tuple[str, str], Counter[int]] = defaultdict(Counter)
        self.by_shape_connect_depth: defaultdict[tuple[str, str, str], Counter[int]] = defaultdict(Counter)
        self.by_shape: defaultdict[str, Counter[int]] = defaultdict(Counter)
        self.samples: defaultdict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
        self.depth_samples: defaultdict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
        self.maps: list[dict[str, Any]] = []

    def add_map(self, path: Path, world: dict[str, Any], chars: list[str]) -> None:
        tree_cells = 0
        for y in range(world["height"]):
            for x in range(world["width"]):
                if not is_tree(chars, x, y):
                    continue
                tile = world["tiles"][y][x] & 0x1FF
                shape = shape_key(chars, x, y)
                connect = connect_key(chars, x, y)
                depth = depth_bucket(distance_to_column_bottom(chars, x, y))
                key = (shape, connect)
                depth_key = (shape, connect, depth)
                self.by_shape_connect[key][tile] += 1
                self.by_shape_connect_depth[depth_key][tile] += 1
                self.by_shape[shape][tile] += 1
                tree_cells += 1
                if len(self.samples[key]) < 8:
                    self.samples[key].append(
                        {
                            "map": path.name,
                            "x": x,
                            "y": y,
                            "tile": tile,
                            "local": local_chars(chars, x, y),
                        }
                    )
                if len(self.depth_samples[depth_key]) < 8:
                    self.depth_samples[depth_key].append(
                        {
                            "map": path.name,
                            "x": x,
                            "y": y,
                            "tile": tile,
                            "depthToBottom": depth,
                            "local": local_chars(chars, x, y),
                        }
                    )
        self.maps.append(
            {
                "path": str(path),
                "width": world["width"],
                "height": world["height"],
                "treeCells": tree_cells,
            }
        )

    def counts_for(self, shape: str, connect: str) -> tuple[Counter[int], Counter[int]]:
        return self.by_shape_connect.get((shape, connect), Counter()), self.by_shape.get(shape, Counter())

    def depth_counts_for(self, shape: str, connect: str, depth: str) -> Counter[int]:
        return self.by_shape_connect_depth.get((shape, connect, depth), Counter())


def counter_dict(counter: Counter[int]) -> dict[str, int]:
    return {str(tile): count for tile, count in counter.most_common()}


def summarize_target(
    oracle: Oracle,
    world: dict[str, Any],
    chars: list[str],
    coords: list[tuple[int, int]],
    mismatch_limit: int,
) -> dict[str, Any]:
    coord_reports: list[dict[str, Any]] = []
    for x, y in coords:
        tile = tile_at(world["tiles"], x, y)
        shape = shape_key(chars, x, y)
        connect = connect_key(chars, x, y)
        depth = depth_bucket(distance_to_column_bottom(chars, x, y))
        exact, shape_only = oracle.counts_for(shape, connect)
        depth_exact = oracle.depth_counts_for(shape, connect, depth)
        status = "non-tree-char"
        if char_at(chars, x, y) in TREE_CHARS and tile is not None:
            if depth_exact and tile in depth_exact:
                status = "depth-oracle-match"
            elif depth_exact:
                status = "missing-from-depth-oracle"
            elif exact and tile in exact:
                status = "exact-oracle-match"
            elif shape_only and tile in shape_only:
                status = "shape-oracle-match"
            elif exact:
                status = "missing-from-exact-oracle"
            elif shape_only:
                status = "missing-from-shape-oracle"
            else:
                status = "no-oracle-shape"
        coord_reports.append(
            {
                "x": x,
                "y": y,
                "char": char_at(chars, x, y),
                "tile": tile,
                "shape": shape,
                "connect": connect,
                "depthToBottom": depth,
                "status": status,
                "oracleDepth": counter_dict(depth_exact),
                "oracleExact": counter_dict(exact),
                "oracleShape": counter_dict(shape_only),
                "depthSamples": oracle.depth_samples.get((shape, connect, depth), []),
                "samples": oracle.samples.get((shape, connect), []),
                "local": local_chars(chars, x, y),
            }
        )

    mismatches: list[dict[str, Any]] = []
    width, height = world["width"], world["height"]
    for y in range(height):
        for x in range(width):
            if not is_tree(chars, x, y):
                continue
            tile = tile_at(world["tiles"], x, y)
            if tile is None:
                continue
            shape = shape_key(chars, x, y)
            connect = connect_key(chars, x, y)
            depth = depth_bucket(distance_to_column_bottom(chars, x, y))
            exact, shape_only = oracle.counts_for(shape, connect)
            depth_exact = oracle.depth_counts_for(shape, connect, depth)
            expected = depth_exact if depth_exact else exact
            if not expected:
                continue
            if tile in expected:
                continue
            mismatches.append(
                {
                    "x": x,
                    "y": y,
                    "tile": tile,
                    "shape": shape,
                    "connect": connect,
                    "depthToBottom": depth,
                    "oracleDepth": counter_dict(depth_exact),
                    "oracleExact": counter_dict(exact),
                    "oracleShape": counter_dict(shape_only),
                    "local": local_chars(chars, x, y),
                }
            )

    return {
        "target": {
            "width": width,
            "height": height,
            "treeCells": sum(1 for y in range(height) for x in range(width) if is_tree(chars, x, y)),
        },
        "coords": coord_reports,
        "mismatches": mismatches[:mismatch_limit],
        "mismatchCount": len(mismatches),
    }


def write_markdown(report: dict[str, Any], path: Path) -> None:
    lines: list[str] = []
    lines.append("# Ice Tree Shape Tile Oracle")
    lines.append("")
    lines.append("## Oracle Maps")
    lines.append("")
    for entry in report["oracleMaps"]:
        lines.append(f"- `{entry['path']}`: {entry['width']}x{entry['height']}, tree cells {entry['treeCells']}")
    lines.append("")
    lines.append("## Target Coordinates")
    lines.append("")
    lines.append("| coord | tile | char | shape | connect | depth | status | oracle depth |")
    lines.append("|---:|---:|:---:|:---|:---:|:---:|:---|:---|")
    for item in report["target"]["coords"]:
        exact = ", ".join(f"{tile}x{count}" for tile, count in item["oracleDepth"].items()) or "-"
        lines.append(
            f"| {item['x']},{item['y']} | {item['tile']} | {item['char']} | `{item['shape']}` | "
            f"`{item['connect']}` | `{item['depthToBottom']}` | {item['status']} | {exact} |"
        )
    lines.append("")
    lines.append("## Target Exact-Oracle Mismatches")
    lines.append("")
    lines.append(f"Total target tree cells whose tile was absent from a non-empty exact oracle bucket: {report['target']['mismatchCount']}")
    lines.append("")
    for item in report["target"]["mismatches"][:30]:
        exact = ", ".join(f"{tile}x{count}" for tile, count in (item["oracleDepth"] or item["oracleExact"]).items()) or "-"
        lines.append(
            f"- `{item['x']},{item['y']}` tile {item['tile']} shape `{item['shape']}` "
            f"connect `{item['connect']}` depth `{item['depthToBottom']}`; oracle: {exact}"
        )
    lines.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--oracle-map", action="append", default=[], help="original ice .map path; can be repeated")
    parser.add_argument("--all-ice-oracles", action="store_true", help="use all Run/Data/Amiga/mapm*.map files with ice prefix")
    parser.add_argument("--target-map", default="Run/random.map")
    parser.add_argument("--target-charmap", default="Run/random.icecharmap.txt")
    parser.add_argument("--coords", nargs="*", default=[])
    parser.add_argument("--json-output")
    parser.add_argument("--md-output")
    parser.add_argument("--mismatch-limit", type=int, default=120)
    args = parser.parse_args()

    root = repo_root()
    edges_path = root / "Run/Scripts/MapGen/Terrain/Smoothing/Data/IceTileEdges.js"
    primaries = load_tile_primaries(edges_path)

    oracle_paths = [resolve_path(path) for path in args.oracle_map]
    if args.all_ice_oracles:
        for path in sorted((root / "Run/Data/Amiga").glob("mapm*.map")):
            world = load_map(path)
            if world and world["prefix"] == "ice":
                oracle_paths.append(path)
    if not oracle_paths:
        oracle_paths = [root / "Run/Data/Amiga/mapm15.map"]

    oracle = Oracle()
    seen_paths: set[Path] = set()
    for path in oracle_paths:
        path = path.resolve()
        if path in seen_paths:
            continue
        seen_paths.add(path)
        world = load_map(path)
        if not world:
            raise RuntimeError(f"could not load oracle map: {path}")
        if world["prefix"] != "ice":
            raise RuntimeError(f"oracle map is not ice: {path}")
        oracle.add_map(path, world, charmap_from_world(world, primaries))

    target_path = resolve_path(args.target_map)
    target = load_map(target_path)
    if not target:
        raise RuntimeError(f"could not load target map: {target_path}")
    chars = load_charmap(resolve_path(args.target_charmap))
    if len(chars) != target["height"] or any(len(row) < target["width"] for row in chars):
        raise RuntimeError("target charmap dimensions do not match target map")

    coords = parse_coords(args.coords) if args.coords else []
    report = {
        "oracleMaps": oracle.maps,
        "targetMap": str(target_path),
        "targetCharmap": str(resolve_path(args.target_charmap)),
        "target": summarize_target(oracle, target, chars, coords, args.mismatch_limit),
    }

    if args.json_output:
        out = resolve_path(args.json_output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    if args.md_output:
        write_markdown(report, resolve_path(args.md_output))

    print(f"oracle maps: {len(report['oracleMaps'])}")
    for entry in report["oracleMaps"]:
        print(f"  {entry['path']} {entry['width']}x{entry['height']} treeCells={entry['treeCells']}")
    print(f"target: {report['targetMap']} treeCells={report['target']['target']['treeCells']}")
    if coords:
        print("\ncoords:")
        for item in report["target"]["coords"]:
            exact = ", ".join(f"{tile}x{count}" for tile, count in item["oracleExact"].items()) or "-"
            depth = ", ".join(f"{tile}x{count}" for tile, count in item["oracleDepth"].items()) or "-"
            shape_only = ", ".join(f"{tile}x{count}" for tile, count in list(item["oracleShape"].items())[:8]) or "-"
            print(
                f"  {item['x']:02d},{item['y']:02d} tile={item['tile']:03d} char={item['char']} "
                f"shape={item['shape']} connect={item['connect']} depth={item['depthToBottom']} {item['status']} "
                f"depth=[{depth}] exact=[{exact}] shape=[{shape_only}]"
            )
    print(f"\nexact-oracle mismatch count: {report['target']['mismatchCount']}")
    for item in report["target"]["mismatches"][:10]:
        exact = ", ".join(f"{tile}x{count}" for tile, count in (item["oracleDepth"] or item["oracleExact"]).items()) or "-"
        print(
            f"  {item['x']:02d},{item['y']:02d} tile={item['tile']:03d} "
            f"shape={item['shape']} connect={item['connect']} depth={item['depthToBottom']} oracle=[{exact}]"
        )

    if args.json_output:
        print(f"json={args.json_output}")
    if args.md_output:
        print(f"markdown={args.md_output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
