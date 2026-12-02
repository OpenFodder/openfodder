"""Scan an ice generated charmap for tree shapes that do not map cleanly.

The ice tree renderer accepts a final charmap (`T`, `L`, `M`, `R`) and then
maps local 3x3 tree-neighbour patterns to authored tree tiles. This probe
finds charmap shapes that are likely to fall back to generic candidates or
produce loose caps/tails, and cross-checks final `.map` tile IDs.

Example:
  python Tools/Pipeline/ScanIceTreeCharmap.py --map Run/random.map
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Lib"))
from cf1_loader import load_map, repo_root  # noqa: E402


TREE_CHARS = {"T", "L", "M", "R"}
EDGE_OFFSETS = [(-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1)]
RUNTIME_EXTRA_SHAPES = {
    ".TTTTTT.": {231},
}


def load_charmap(path: Path) -> list[str]:
    rows: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw or raw.startswith("# "):
            continue
        rows.append(raw.rstrip("\n"))
    return rows


def load_json_sidecar(path: Path) -> dict[str, Any]:
    raw = path.read_bytes()
    for encoding in ("utf-8", "utf-8-sig", "utf-16"):
        try:
            value = json.loads(raw.decode(encoding))
            return value if isinstance(value, dict) else {}
        except Exception:
            continue
    return {}


def find_default_charmap(map_path: Path) -> Path:
    sidecar = map_path.with_suffix(".mapgen.json")
    if sidecar.is_file():
        try:
            meta = load_json_sidecar(sidecar)
            output = meta.get("output")
            if isinstance(output, dict):
                sidecar_charmap = output.get("charmapPath")
                if sidecar_charmap:
                    candidate = Path(sidecar_charmap)
                    if not candidate.is_absolute():
                        candidate = sidecar.parent / candidate
                    if candidate.is_file():
                        return candidate

            seed = meta.get("seed")
            if seed is None and isinstance(meta.get("random"), dict):
                random_meta = meta["random"]
                seed = random_meta.get("selectedSeed")
                if seed is None:
                    seed = random_meta.get("seed")
            if seed is not None:
                candidate = repo_root() / "Run" / f"icecharmap_{seed}.txt"
                if candidate.is_file():
                    return candidate
        except Exception:
            pass

    sibling = map_path.with_suffix(".icecharmap.txt")
    if sibling.is_file():
        return sibling

    candidates = sorted((repo_root() / "Run").glob("icecharmap_*.txt"), key=lambda p: p.stat().st_mtime, reverse=True)
    if candidates:
        return candidates[0]
    raise FileNotFoundError("no charmap provided and no Run/icecharmap_*.txt file found")


def load_tree_data(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    tile_ids = {int(t) for t in data.get("tiles", {}).keys()}
    green_ids = {int(t) for t in data.get("greenTiles", [])}
    for group in data.get("groups", {}).values():
        for stack in group:
            for tile in stack:
                tile_ids.add(int(tile))
    tile_ids.update(green_ids)

    bottom_with_edge: dict[str, set[str]] = {}
    for kind, keys in data.get("authoredBottomKeys", {}).get("selectedWithEdge", {}).items():
        bottom_with_edge[kind] = set(keys)
    valid_bottom_shapes = {key.split("|", 1)[0] for keys in bottom_with_edge.values() for key in keys}

    return {
        "treeTileIds": tile_ids,
        "greenTileIds": green_ids,
        "knownShapes": set(data.get("authoredCanopyKeys", {}).get("byKey", {}).keys()),
        "runtimeExtraShapes": RUNTIME_EXTRA_SHAPES,
        "validBottomShapes": valid_bottom_shapes,
        "shapeCandidates": data.get("authoredCanopyKeys", {}).get("candidates", {}),
        "bottomWithEdge": bottom_with_edge,
        "middlePairs": set(data.get("authoredMiddlePairKeys", {}).get("selected", [])),
    }


def is_tree_char(chars: list[str], x: int, y: int) -> bool:
    if not chars:
        return False
    height = len(chars)
    width = len(chars[0]) if height else 0
    if width <= 0:
        return False
    if x < 0:
        x = 0
    elif x >= width:
        x = width - 1
    if y < 0:
        y = 0
    elif y >= height:
        y = height - 1
    return 0 <= y < len(chars) and 0 <= x < len(chars[y]) and chars[y][x] in TREE_CHARS


def char_at(chars: list[str], x: int, y: int) -> str:
    if 0 <= y < len(chars) and 0 <= x < len(chars[y]):
        return chars[y][x]
    return "#"


def tile_at(tiles: list[list[int]], x: int, y: int) -> int | None:
    if 0 <= y < len(tiles) and 0 <= x < len(tiles[y]):
        return tiles[y][x] & 0x1FF
    return None


def shape_key(chars: list[str], x: int, y: int) -> str:
    return "".join("T" if is_tree_char(chars, x + dx, y + dy) else "." for dx, dy in EDGE_OFFSETS)


def connect_key(chars: list[str], x: int, y: int) -> str:
    return (
        ("1" if is_tree_char(chars, x, y - 1) else "0")
        + ("1" if is_tree_char(chars, x + 1, y) else "0")
        + ("1" if is_tree_char(chars, x, y + 1) else "0")
        + ("1" if is_tree_char(chars, x - 1, y) else "0")
    )


def edge_suffix(width: int, height: int, x: int, y: int) -> str:
    x_part = "L" if x == 0 else ("R" if x == width - 1 else "I")
    y_part = "B" if y == height - 1 else "N"
    return f"|{x_part}|{y_part}"


def explicit_bottom_kind(ch: str) -> str:
    return {"L": "leftedge", "M": "middle", "R": "rightedge"}.get(ch, "")


def tree_bottom_kind(tree_data: dict[str, Any], key: str) -> str:
    for kind in ("leftedge", "rightedge", "middle"):
        if key in tree_data["bottomWithEdge"].get(kind, set()):
            return kind
    return ""


def inward_width(chars: list[str], x: int, y: int, dx: int) -> int:
    count = 0
    cx = x + dx
    width = len(chars[0]) if chars else 0
    while 0 < cx < width - 1 and is_tree_char(chars, cx, y):
        count += 1
        cx += dx
    return count


def column_run_length(chars: list[str], x: int, y: int) -> int:
    top = y
    while top > 0 and is_tree_char(chars, x, top - 1):
        top -= 1
    bottom = y
    while bottom < len(chars) - 1 and is_tree_char(chars, x, bottom + 1):
        bottom += 1
    return bottom - top + 1


def distance_to_column_bottom(chars: list[str], x: int, y: int) -> int:
    bottom = y
    while bottom < len(chars) - 1 and is_tree_char(chars, x, bottom + 1):
        bottom += 1
    return bottom - y


def is_thin_lower_side_column(chars: list[str], x: int, y: int) -> bool:
    if y <= 2 or y >= len(chars) - 2:
        return False
    if not is_tree_char(chars, x, y) or not is_tree_char(chars, x, y - 1):
        return False
    if distance_to_column_bottom(chars, x, y) > 1:
        return False

    e = is_tree_char(chars, x + 1, y)
    w = is_tree_char(chars, x - 1, y)
    if e == w:
        return False

    inward_dx = -1 if w else 1
    outward_dx = -inward_dx
    if (
        is_tree_char(chars, x + outward_dx, y)
        or is_tree_char(chars, x + outward_dx, y - 1)
        or is_tree_char(chars, x + outward_dx, y + 1)
    ):
        return False

    lower_width = inward_width(chars, x, y, inward_dx)
    upper_width = inward_width(chars, x, y - 1, inward_dx)
    return lower_width >= 1 and upper_width >= 1


def local_chars(chars: list[str], x: int, y: int, radius: int = 2) -> list[str]:
    out: list[str] = []
    for yy in range(y - radius, y + radius + 1):
        row = []
        for xx in range(x - radius, x + radius + 1):
            c = char_at(chars, xx, yy)
            row.append("@" if xx == x and yy == y else c)
        out.append("".join(row))
    return out


def expected_tree_context_tiles(chars: list[str], tiles: list[list[int]], x: int, y: int) -> list[tuple[int, str]]:
    expected: list[tuple[int, str]] = []
    sh = shape_key(chars, x, y)
    west_tile = tile_at(tiles, x - 1, y)

    if sh == "...T.TT." and west_tile == 217:
        expected.append((218, "shape ...T.TT. immediately east of tile 217 should use right-cap tile 218"))

    return expected


def add_issue(issues: list[dict[str, Any]], code: str, severity: str, x: int, y: int, tile: int, chars: list[str], note: str = "") -> None:
    issues.append(
        {
            "code": code,
            "severity": severity,
            "x": x,
            "y": y,
            "tile": tile,
            "char": char_at(chars, x, y),
            "shape": shape_key(chars, x, y),
            "connect": connect_key(chars, x, y),
            "note": note,
            "local": local_chars(chars, x, y),
        }
    )


def issue_sort_key(issue: dict[str, Any]) -> tuple[int, str, int, int]:
    severity_rank = {"error": 0, "warn": 1, "info": 2}
    return (severity_rank.get(issue["severity"], 9), issue["code"], issue["y"], issue["x"])


def is_border_context(width: int, height: int, x: int, y: int) -> bool:
    return x <= 3 or y <= 3 or x >= width - 4 or y >= height - 4


def tree_count_in_radius(chars: list[str], width: int, height: int, x: int, y: int, radius: int) -> tuple[int, int]:
    count = 0
    total = 0
    for yy in range(max(0, y - radius), min(height - 1, y + radius) + 1):
        for xx in range(max(0, x - radius), min(width - 1, x + radius) + 1):
            total += 1
            if yy < len(chars) and xx < len(chars[yy]) and chars[yy][xx] in TREE_CHARS:
                count += 1
    return count, total


def is_dense_tree_clump(chars: list[str], width: int, height: int, x: int, y: int) -> bool:
    if char_at(chars, x, y) != "T":
        return False

    near_count, near_total = tree_count_in_radius(chars, width, height, x, y, 1)
    if near_count < near_total - 1:
        return False

    wide_count, wide_total = tree_count_in_radius(chars, width, height, x, y, 2)
    if wide_total >= 25:
        return wide_count >= 21
    return wide_count == wide_total


def scan(map_path: Path, charmap_path: Path, tree_data_path: Path) -> dict[str, Any]:
    loaded = load_map(map_path)
    if not loaded:
        raise RuntimeError(f"could not load map: {map_path}")
    chars = load_charmap(charmap_path)
    height = loaded["height"]
    width = loaded["width"]
    if len(chars) != height or any(len(row) < width for row in chars):
        raise RuntimeError(f"charmap dimensions do not match map: charmap={len(chars)} rows map={width}x{height}")

    data = load_tree_data(tree_data_path)
    tiles = loaded["tiles"]
    issues: list[dict[str, Any]] = []
    shape_counts: Counter[str] = Counter()
    tree_char_count = 0

    for y in range(height):
        for x in range(width):
            if not is_tree_char(chars, x, y):
                continue

            tree_char_count += 1
            tile = tile_at(tiles, x, y)
            if tile is None:
                raise RuntimeError(f"map tile missing at {x},{y}")
            sh = shape_key(chars, x, y)
            shape_counts[sh] += 1

            if tile not in data["treeTileIds"]:
                add_issue(issues, "tree_char_non_tree_tile", "error", x, y, tile, chars)
            for expected_tile, note in expected_tree_context_tiles(chars, tiles, x, y):
                if tile != expected_tile:
                    add_issue(issues, "tree_context_wrong_tile", "warn", x, y, tile, chars, f"{note}; expected {expected_tile}")
            if tile in {193, 194} and is_dense_tree_clump(chars, width, height, x, y):
                add_issue(
                    issues,
                    "dense_tree_clump_edge_tile",
                    "warn",
                    x,
                    y,
                    tile,
                    chars,
                    "edge-art tree tile inside a dense generated tree clump",
                )

            n = is_tree_char(chars, x, y - 1)
            e = is_tree_char(chars, x + 1, y)
            s = is_tree_char(chars, x, y + 1)
            w = is_tree_char(chars, x - 1, y)

            is_bottom = not s
            if sh not in data["knownShapes"] and not (is_bottom and sh in data["validBottomShapes"]) and sh not in data["runtimeExtraShapes"]:
                severity = "info" if is_border_context(width, height, x, y) else "warn"
                add_issue(issues, "unknown_tree_shape", severity, x, y, tile, chars, "no authored 3x3 tree shape candidate")
            if sh in data["runtimeExtraShapes"] and tile not in data["runtimeExtraShapes"][sh]:
                add_issue(issues, "runtime_extra_shape_wrong_tile", "warn", x, y, tile, chars, f"expected one of {sorted(data['runtimeExtraShapes'][sh])}")

            ck = connect_key(chars, x, y)
            cardinal_count = ck.count("1")
            if cardinal_count <= 1 and sh not in data["knownShapes"]:
                add_issue(issues, "weak_cardinal_support", "warn", x, y, tile, chars, "tree char has one or zero cardinal tree neighbours")

            if not n and not s and e != w:
                inward_dx = 1 if e else -1
                same_width = inward_width(chars, x, y, inward_dx)
                below_width = inward_width(chars, x, y + 1, inward_dx)
                if same_width >= 2 and below_width >= 2 and is_tree_char(chars, x + inward_dx, y + 1):
                    add_issue(issues, "staggered_top_side_flap", "warn", x, y, tile, chars)
                elif same_width >= 3:
                    add_issue(issues, "single_row_side_flap", "warn", x, y, tile, chars)

            if not n and not e and not w and s and (is_tree_char(chars, x - 1, y + 1) or is_tree_char(chars, x + 1, y + 1)):
                add_issue(issues, "pointed_one_cell_tip", "warn", x, y, tile, chars)

            if is_thin_lower_side_column(chars, x, y):
                add_issue(
                    issues,
                    "thin_lower_side_column",
                    "info",
                    x,
                    y,
                    tile,
                    chars,
                    "authored CF1 ice maps contain this edge-stack shape; inspect only if visually isolated",
                )

            if is_bottom:
                bkey = sh + edge_suffix(width, height, x, y)
                explicit = explicit_bottom_kind(char_at(chars, x, y))
                kind = explicit or tree_bottom_kind(data, bkey)
                if not kind:
                    severity = "info" if is_border_context(width, height, x, y) else "warn"
                    add_issue(issues, "bottom_without_authored_stack", severity, x, y, tile, chars, bkey)

            if n:
                pair_key = shape_key(chars, x, y - 1) + "/" + sh + edge_suffix(width, height, x, y)
                if pair_key not in data["middlePairs"] and tile in {190, 191, 192, 210, 211, 212}:
                    add_issue(issues, "middle_stack_without_authored_pair", "info", x, y, tile, chars, pair_key)

    for y in range(height):
        for x in range(width):
            if is_tree_char(chars, x, y):
                continue
            tile = tiles[y][x] & 0x1FF
            if tile in data["greenTileIds"]:
                add_issue(issues, "tree_tile_on_non_tree_char", "info", x, y, tile, chars, "usually overhang or post-polish; inspect if visually odd")

    return {
        "map": str(map_path),
        "charmap": str(charmap_path),
        "width": width,
        "height": height,
        "treeChars": tree_char_count,
        "uniqueTreeShapes": len(shape_counts),
        "issues": sorted(issues, key=issue_sort_key),
        "counts": dict(Counter(issue["code"] for issue in issues)),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--map", default="Run/random.map", help="saved .map to cross-check tile IDs")
    parser.add_argument("--charmap", help="icecharmap_<seed>.txt; defaults from .mapgen sidecar")
    parser.add_argument("--tree-data", default="Documentation/IceTreeTileData.json")
    parser.add_argument("--json-output", help="optional JSON report path")
    parser.add_argument("--limit", type=int, default=80)
    parser.add_argument("--include-info", action="store_true", help="include informational checks in console issue list")
    args = parser.parse_args()

    root = repo_root()
    map_path = (root / args.map).resolve() if not Path(args.map).is_absolute() else Path(args.map)
    charmap_path = Path(args.charmap) if args.charmap else find_default_charmap(map_path)
    if not charmap_path.is_absolute():
        charmap_path = (root / charmap_path).resolve()
    tree_data_path = (root / args.tree_data).resolve() if not Path(args.tree_data).is_absolute() else Path(args.tree_data)

    report = scan(map_path, charmap_path, tree_data_path)
    if args.json_output:
        out = Path(args.json_output)
        if not out.is_absolute():
            out = (root / out).resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2), encoding="utf-8")

    issues = report["issues"] if args.include_info else [issue for issue in report["issues"] if issue["severity"] != "info"]
    print(f"map={report['map']}")
    print(f"charmap={report['charmap']}")
    print(f"size={report['width']}x{report['height']} treeChars={report['treeChars']} uniqueShapes={report['uniqueTreeShapes']}")
    print("issue counts:")
    for code, count in sorted(report["counts"].items(), key=lambda item: (-item[1], item[0])):
        severity = next((issue["severity"] for issue in report["issues"] if issue["code"] == code), "")
        suffix = "" if args.include_info or severity != "info" else " (info hidden)"
        print(f"  {code}: {count}{suffix}")

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for issue in issues:
        grouped[issue["code"]].append(issue)

    print("\nwarn/error groups:")
    for code in sorted(grouped):
        by_shape = Counter(issue["shape"] for issue in grouped[code])
        samples = grouped[code][:6]
        sample_text = ", ".join(f"{i['x']:02d},{i['y']:02d}" for i in samples)
        shape_text = ", ".join(f"{shape}x{count}" for shape, count in by_shape.most_common(5))
        print(f"  {code}: {len(grouped[code])} samples=[{sample_text}] shapes=[{shape_text}]")

    print(f"\nfirst {min(args.limit, len(issues))} issues:")
    for issue in issues[: args.limit]:
        print(
            f"  {issue['severity']:>5} {issue['code']:<34} "
            f"{issue['x']:02d},{issue['y']:02d} tile={issue['tile']:03d} "
            f"shape={issue['shape']} connect={issue['connect']} {issue['note']}"
        )
    if args.json_output:
        print(f"\njson={args.json_output}")
    return 0 if not any(issue["severity"] == "error" for issue in issues) else 2


if __name__ == "__main__":
    raise SystemExit(main())
