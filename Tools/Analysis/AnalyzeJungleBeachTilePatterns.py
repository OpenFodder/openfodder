"""Compare jungle sub1 beach tile patterns against shipped Amiga maps.

This is a numeric feedback loop for grammar_beach shoreline work:

  original .map tiles -> coarse beach charmap -> tile/mask/neighbour patterns
  generated .map tiles -> same patterns -> generated-only differences

It deliberately does not compare rendered PNG pixels. PNGs are still useful for
human review, but this script keeps iteration grounded in tile usage patterns.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Iterable

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Lib"))
from cf1_loader import load_map, repo_root


DIR4 = (("N", 0, -1), ("E", 1, 0), ("S", 0, 1), ("W", -1, 0))
DIR8 = (
    ("NW", -1, -1), ("N", 0, -1), ("NE", 1, -1),
    ("W", -1, 0), ("E", 1, 0),
    ("SW", -1, 1), ("S", 0, 1), ("SE", 1, 1),
)
DIAGS = (("NWSE", 1, 1), ("NESW", -1, 1))
INTERESTING = {256, 257, 258, 259, 277, 278, 279, 293, 294, 295, 297, 298, 316, 317}
CONTOUR_DIRECTIONS = {
    "E": (1, 0),
    "W": (-1, 0),
    "S": (0, 1),
    "N": (0, -1),
}


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def extract_braced(text: str, start: int) -> str:
    depth = 0
    body_start = -1
    for index in range(start, len(text)):
        ch = text[index]
        if ch == "{":
            depth += 1
            if body_start < 0:
                body_start = index + 1
        elif ch == "}":
            depth -= 1
            if depth == 0 and body_start >= 0:
                return text[body_start:index]
    raise ValueError("unterminated JS object")


def load_sub1_beach_centers() -> dict[int, str]:
    path = repo_root() / "Run/Scripts/MapGen/Terrain/Smoothing/Data/JungleTileEdges.js"
    text = read_text(path)
    sub1_match = re.search(r"\bsub1\s*:", text)
    if not sub1_match:
        raise RuntimeError(f"sub1 block not found in {path}")
    sub1 = extract_braced(text, text.find("{", sub1_match.end()))
    beach_match = re.search(r"\bbeach\s*:", sub1)
    if not beach_match:
        raise RuntimeError(f"sub1 beach block not found in {path}")
    beach = extract_braced(sub1, sub1.find("{", beach_match.end()))
    tiles_match = re.search(r"\btiles\s*:", beach)
    if not tiles_match:
        raise RuntimeError(f"sub1 beach tiles block not found in {path}")
    tiles = extract_braced(beach, beach.find("{", tiles_match.end()))

    centers: dict[int, str] = {}
    for match in re.finditer(r'"(\d+)":\s*\{\s*center:\s*"(\w+)"', tiles):
        centers[int(match.group(1))] = match.group(2)
    if not centers:
        raise RuntimeError(f"failed to parse beach tile centers from {path}")
    return centers


def class_for_tile(tile_id: int, centers: dict[int, str]) -> str:
    center = centers.get(tile_id)
    if center == "sand":
        return "S"
    if center == "water":
        return "W"
    return "G"


def resolve_path(path: str) -> Path:
    p = Path(path)
    if not p.is_absolute():
        p = repo_root() / p
    return p


def default_original_maps() -> list[Path]:
    maps = []
    for path in sorted((repo_root() / "Run/Data/Amiga").glob("mapm*.map")):
        world = load_map(path)
        if not world:
            continue
        if world["base"] == "junbase.blk" and world["sub"] == "junsub1.blk":
            maps.append(path)
    return maps


def tile_at(tiles: list[list[int]], x: int, y: int) -> int | None:
    if y < 0 or y >= len(tiles) or x < 0 or x >= len(tiles[y]):
        return None
    return tiles[y][x] & 0x1FF


def class_at(classes: list[list[str]], x: int, y: int) -> str:
    if y < 0 or y >= len(classes) or x < 0 or x >= len(classes[y]):
        return "G"
    return classes[y][x]


def mask4(classes: list[list[str]], x: int, y: int) -> str:
    return "".join(class_at(classes, x + dx, y + dy) for _, dx, dy in DIR4)


def mask8(classes: list[list[str]], x: int, y: int) -> str:
    return "".join(class_at(classes, x + dx, y + dy) for _, dx, dy in DIR8)


def write_charmap(out_dir: Path, map_path: Path, classes: list[list[str]]) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{map_path.stem}.jungle_beach_charmap.txt"
    with out.open("w", encoding="utf-8") as f:
        f.write(f"# Char map reversed from {map_path}\n")
        f.write("# Chars: W water  S sand/beach  G ground/other\n")
        for row in classes:
            f.write("".join(row) + "\n")


def same_tile_diagonal_runs(tiles: list[list[int]], min_len: int = 3) -> list[dict]:
    height = len(tiles)
    width = len(tiles[0]) if height else 0
    runs = []

    for name, dx, dy in DIAGS:
        for y in range(height):
            for x in range(width):
                tid = tile_at(tiles, x, y)
                if tid is None:
                    continue
                prev = tile_at(tiles, x - dx, y - dy)
                if prev == tid:
                    continue
                length = 1
                cx, cy = x + dx, y + dy
                while tile_at(tiles, cx, cy) == tid:
                    length += 1
                    cx += dx
                    cy += dy
                if length >= min_len:
                    runs.append({
                        "tile": tid,
                        "dir": name,
                        "x": x,
                        "y": y,
                        "length": length,
                    })

    return runs


def run_lengths(values: list[int]) -> list[int]:
    if not values:
        return []

    lengths = []
    current = values[0]
    length = 1
    for value in values[1:]:
        if value == current:
            length += 1
            continue
        lengths.append(length)
        current = value
        length = 1
    lengths.append(length)
    return lengths


def contour_for_direction(classes: list[list[str]], direction: str) -> list[dict]:
    height = len(classes)
    width = len(classes[0]) if height else 0
    dx, dy = CONTOUR_DIRECTIONS[direction]
    is_vertical_scan = direction in ("E", "W")
    scan_limit = height if is_vertical_scan else width
    entries: list[tuple[int, int]] = []

    for scan in range(scan_limit):
        coords = []
        line_limit = width if is_vertical_scan else height
        for line in range(line_limit):
            x = line if is_vertical_scan else scan
            y = scan if is_vertical_scan else line
            if class_at(classes, x, y) == "S" and class_at(classes, x + dx, y + dy) == "W":
                coords.append(x if is_vertical_scan else y)

        if not coords:
            continue

        if direction in ("E", "S"):
            coord = max(coords)
        else:
            coord = min(coords)
        entries.append((scan, coord))

    segments = []
    current: list[tuple[int, int]] = []
    for entry in entries:
        if current and entry[0] != current[-1][0] + 1:
            segments.append(current)
            current = []
        current.append(entry)
    if current:
        segments.append(current)

    result = []
    for segment in segments:
        coords = [coord for _, coord in segment]
        deltas = [coords[index] - coords[index - 1] for index in range(1, len(coords))]
        result.append({
            "direction": direction,
            "start": segment[0][0],
            "end": segment[-1][0],
            "length": len(segment),
            "coords": coords,
            "deltas": deltas,
            "deltaCounts": dict(Counter(deltas)),
            "flatRunLengths": run_lengths(coords),
            "maxFlatRun": max(run_lengths(coords) or [0]),
            "maxAbsDelta": max([abs(delta) for delta in deltas] or [0]),
        })

    return result


def contour_segments(classes: list[list[str]], min_len: int = 4) -> list[dict]:
    segments = []
    for direction in CONTOUR_DIRECTIONS:
        segments.extend(
            segment for segment in contour_for_direction(classes, direction)
            if segment["length"] >= min_len
        )
    return segments


def summarize_contours(contours: Iterable[dict]) -> dict:
    by_direction: dict[str, list[dict]] = defaultdict(list)
    delta_counts: dict[str, Counter] = defaultdict(Counter)
    flat_runs: dict[str, Counter] = defaultdict(Counter)
    max_flat: Counter = Counter()
    max_step: Counter = Counter()

    for contour in contours:
        direction = contour["direction"]
        by_direction[direction].append(contour)
        delta_counts[direction].update(contour["deltas"])
        flat_runs[direction].update(contour["flatRunLengths"])
        max_flat[direction] = max(max_flat[direction], contour["maxFlatRun"])
        max_step[direction] = max(max_step[direction], contour["maxAbsDelta"])

    return {
        "byDirection": by_direction,
        "deltaCounts": delta_counts,
        "flatRuns": flat_runs,
        "maxFlat": max_flat,
        "maxStep": max_step,
    }


def map_records(path: Path, centers: dict[int, str], out_dir: Path | None) -> tuple[dict, list[dict], list[list[str]]]:
    world = load_map(path)
    if not world:
        raise RuntimeError(f"failed to load map: {path}")

    tiles = [[cell & 0x1FF for cell in row] for row in world["tiles"]]
    classes = [[class_for_tile(cell, centers) for cell in row] for row in tiles]
    if out_dir:
        write_charmap(out_dir, path, classes)

    records = []
    for y, row in enumerate(tiles):
        for x, tile_id in enumerate(row):
            cls = classes[y][x]
            if tile_id not in INTERESTING and cls == "G":
                continue
            near_beach = cls in ("S", "W") or any(
                class_at(classes, x + dx, y + dy) in ("S", "W")
                for _, dx, dy in DIR8
            )
            if not near_beach:
                continue

            ntiles = {}
            nclasses = {}
            for direction, dx, dy in DIR8:
                ntiles[direction] = tile_at(tiles, x + dx, y + dy)
                nclasses[direction] = class_at(classes, x + dx, y + dy)

            records.append({
                "map": path.name,
                "x": x,
                "y": y,
                "tile": tile_id,
                "class": cls,
                "mask4": mask4(classes, x, y),
                "mask8": mask8(classes, x, y),
                "ntiles": ntiles,
                "nclasses": nclasses,
            })

    return world, records, classes


def summarize(records: Iterable[dict]) -> dict:
    tile_counts = Counter()
    mask_tile_counts: dict[str, Counter] = defaultdict(Counter)
    tile_mask_counts: dict[int, Counter] = defaultdict(Counter)
    signatures = Counter()
    adjacency = Counter()

    for rec in records:
        tile = rec["tile"]
        tile_counts[tile] += 1
        mask_tile_counts[rec["mask4"]][tile] += 1
        tile_mask_counts[tile][rec["mask4"]] += 1
        signatures[(tile, rec["mask8"])] += 1
        for direction, ntile in rec["ntiles"].items():
            if ntile is not None:
                adjacency[(tile, direction, ntile)] += 1

    return {
        "tile_counts": tile_counts,
        "mask_tile_counts": mask_tile_counts,
        "tile_mask_counts": tile_mask_counts,
        "signatures": signatures,
        "adjacency": adjacency,
    }


def top_counter(counter: Counter, limit: int = 12) -> list[tuple]:
    return counter.most_common(limit)


def print_counter(title: str, counter: Counter, limit: int = 20) -> None:
    print(title)
    for key, count in counter.most_common(limit):
        print(f"  {key}: {count}")


def print_contours(title: str, contours: list[dict], limit: int = 12) -> None:
    print(title)
    for contour in sorted(contours, key=lambda item: item["length"], reverse=True)[:limit]:
        coords = contour["coords"]
        deltas = contour["deltas"]
        coord_text = coords if len(coords) <= 32 else coords[:32] + ["..."]
        delta_text = deltas if len(deltas) <= 32 else deltas[:32] + ["..."]
        print(
            "  "
            f"{contour.get('map', '?')} {contour['direction']} "
            f"{contour['start']}-{contour['end']} "
            f"len={contour['length']} maxFlat={contour['maxFlatRun']} "
            f"maxStep={contour['maxAbsDelta']} "
            f"coords={coord_text} deltas={delta_text}"
        )


def format_tile_counts(counter: Counter) -> str:
    return " ".join(f"{tile}:{counter[tile]}" for tile in sorted(counter))


def contour_summary_json(summary: dict) -> dict:
    return {
        "deltaCounts": {
            direction: dict(counter)
            for direction, counter in summary["deltaCounts"].items()
        },
        "flatRuns": {
            direction: dict(counter)
            for direction, counter in summary["flatRuns"].items()
        },
        "maxFlat": dict(summary["maxFlat"]),
        "maxStep": dict(summary["maxStep"]),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--generated", required=True, help="Generated .map to compare")
    parser.add_argument("--original", nargs="*", help="Reference Amiga .map files; default is all junsub1 maps")
    parser.add_argument("--out-dir", help="Optional directory for charmaps and JSON report")
    parser.add_argument("--top", type=int, default=16)
    args = parser.parse_args()

    centers = load_sub1_beach_centers()
    generated_path = resolve_path(args.generated)
    original_paths = [resolve_path(p) for p in args.original] if args.original else default_original_maps()
    out_dir = resolve_path(args.out_dir) if args.out_dir else None

    original_records = []
    original_runs = []
    original_contours = []
    print("reference_maps")
    for path in original_paths:
        world, records, classes = map_records(path, centers, out_dir)
        original_records.extend(records)
        original_runs.extend(same_tile_diagonal_runs([[cell & 0x1FF for cell in row] for row in world["tiles"]]))
        contours = contour_segments(classes)
        for contour in contours:
            contour["map"] = path.name
        original_contours.extend(contours)
        print(f"  {path.relative_to(repo_root())}: {world['width']}x{world['height']} records={len(records)}")

    generated_world, generated_records, generated_classes = map_records(generated_path, centers, out_dir)
    generated_runs = same_tile_diagonal_runs([[cell & 0x1FF for cell in row] for row in generated_world["tiles"]])
    generated_contours = contour_segments(generated_classes)
    for contour in generated_contours:
        contour["map"] = generated_path.name
    print(f"generated_map\n  {generated_path.relative_to(repo_root())}: {generated_world['width']}x{generated_world['height']} records={len(generated_records)}")

    original = summarize(original_records)
    generated = summarize(generated_records)
    original_contour_summary = summarize_contours(original_contours)
    generated_contour_summary = summarize_contours(generated_contours)

    print("\ntile_counts_original")
    print("  " + format_tile_counts(original["tile_counts"]))
    print("tile_counts_generated")
    print("  " + format_tile_counts(generated["tile_counts"]))

    print("\nmask_to_tiles_original")
    for mask in sorted(original["mask_tile_counts"]):
        print(f"  {mask}: {top_counter(original['mask_tile_counts'][mask], args.top)}")

    print("\nmask_to_tiles_generated")
    for mask in sorted(generated["mask_tile_counts"]):
        print(f"  {mask}: {top_counter(generated['mask_tile_counts'][mask], args.top)}")

    print("\ngenerated_tile_masks_not_seen_for_tile")
    for tile in sorted(generated["tile_mask_counts"]):
        original_masks = set(original["tile_mask_counts"].get(tile, {}))
        unseen = {
            mask: count
            for mask, count in generated["tile_mask_counts"][tile].items()
            if mask not in original_masks
        }
        if unseen:
            print(f"  {tile}: {sorted(unseen.items())}")

    original_signatures = set(original["signatures"])
    unseen_sigs = Counter({
        sig: count
        for sig, count in generated["signatures"].items()
        if sig not in original_signatures and sig[0] in INTERESTING
    })
    print_counter("\ngenerated_tile_mask8_signatures_not_seen", unseen_sigs, args.top)

    original_run_counts = Counter((r["tile"], r["dir"], r["length"]) for r in original_runs if r["tile"] in INTERESTING)
    generated_run_counts = Counter((r["tile"], r["dir"], r["length"]) for r in generated_runs if r["tile"] in INTERESTING)
    print_counter("\ndiagonal_runs_original", original_run_counts, args.top)
    print_counter("diagonal_runs_generated", generated_run_counts, args.top)

    generated_only_runs = Counter({
        key: count
        for key, count in generated_run_counts.items()
        if key not in original_run_counts
    })
    print_counter("diagonal_runs_generated_only", generated_only_runs, args.top)

    print_contours("\ncontours_original", original_contours, args.top)
    print_contours("contours_generated", generated_contours, args.top)

    print("\ncontour_delta_counts_original")
    for direction in sorted(original_contour_summary["deltaCounts"]):
        print(f"  {direction}: {original_contour_summary['deltaCounts'][direction].most_common(args.top)}")
    print("contour_delta_counts_generated")
    for direction in sorted(generated_contour_summary["deltaCounts"]):
        print(f"  {direction}: {generated_contour_summary['deltaCounts'][direction].most_common(args.top)}")

    print("\ncontour_flat_runs_original")
    for direction in sorted(original_contour_summary["flatRuns"]):
        print(f"  {direction}: {original_contour_summary['flatRuns'][direction].most_common(args.top)}")
    print("contour_flat_runs_generated")
    for direction in sorted(generated_contour_summary["flatRuns"]):
        print(f"  {direction}: {generated_contour_summary['flatRuns'][direction].most_common(args.top)}")

    if out_dir:
        report = {
            "generated": str(generated_path),
            "original": [str(p) for p in original_paths],
            "tileCountsOriginal": dict(original["tile_counts"]),
            "tileCountsGenerated": dict(generated["tile_counts"]),
            "generatedTileMasksNotSeenForTile": {
                str(tile): {
                    mask: count
                    for mask, count in generated["tile_mask_counts"][tile].items()
                    if mask not in set(original["tile_mask_counts"].get(tile, {}))
                }
                for tile in sorted(generated["tile_mask_counts"])
            },
            "generatedOnlyDiagonalRuns": [
                {"tile": key[0], "dir": key[1], "length": key[2], "count": count}
                for key, count in generated_only_runs.most_common()
            ],
            "contoursOriginal": original_contours,
            "contoursGenerated": generated_contours,
            "contourSummaryOriginal": contour_summary_json(original_contour_summary),
            "contourSummaryGenerated": contour_summary_json(generated_contour_summary),
        }
        out_dir.mkdir(parents=True, exist_ok=True)
        with (out_dir / "jungle_beach_pattern_report.json").open("w", encoding="utf-8") as f:
            json.dump(report, f, indent=2, sort_keys=True)
        print(f"\nwrote={out_dir / 'jungle_beach_pattern_report.json'}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
