#!/usr/bin/env python3
"""Measure saved-map terrain variety from the actual CF1 tile bodies.

Each map gets an 8x8 grid of terrain-class fraction vectors.  The report also
contains within-biome nearest-neighbour distances, making it possible to spot
repeated silhouettes even when seeds and generator metadata differ.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any
from functools import lru_cache

LIB = Path(__file__).resolve().parents[1] / "Lib"
sys.path.insert(0, str(LIB))
from cf1_loader import load_map  # noqa: E402
from tile_classes import build_classifier  # noqa: E402

CLASSES = ("land", "tree", "water", "cliff", "building", "decor", "other", "unknown")


@lru_cache(maxsize=None)
def classifier_for(prefix: str, sub_variant: str) :
    """Tile semantics are immutable per tileset; reuse the classifier per batch."""
    return build_classifier(prefix, sub_variant)


def map_paths(inputs: list[str]) -> list[Path]:
    found: set[Path] = set()
    for value in inputs:
        path = Path(value)
        if path.is_dir():
            found.update(path.rglob("*.map"))
        elif path.suffix.lower() == ".map":
            found.add(path)
    return sorted(found)


def sidecar_for(path: Path) -> Path | None:
    candidates = [path.with_suffix(".mapgen.json"), path.parent / (path.stem + ".mapgen.json")]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def metadata(path: Path) -> dict[str, Any]:
    sidecar = sidecar_for(path)
    if not sidecar:
        return {}
    try:
        value = json.loads(sidecar.read_text(encoding="utf-8-sig"))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def vector_for(world: dict[str, Any], classifier, min_x: int, max_x: int,
               min_y: int, max_y: int) -> list[float]:
    counts = [0] * len(CLASSES)
    total = max(1, (max_x - min_x) * (max_y - min_y))
    indexes = {name: index for index, name in enumerate(CLASSES)}
    for y in range(min_y, max_y):
        for x in range(min_x, max_x):
            cls = classifier(world["tiles"][y][x] & 0x1FF)
            counts[indexes.get(cls, indexes["unknown"])] += 1
    return [round(count / total, 6) for count in counts]


def record(path: Path) -> dict[str, Any] | None:
    world = load_map(path)
    if not world:
        return None
    classifier = classifier_for(world["prefix"], world.get("sub_variant") or "")
    unknown_cells = 0
    counts = dict.fromkeys(CLASSES, 0)
    for row in world["tiles"]:
        for tile in row:
            cls = classifier(tile & 0x1FF)
            counts[cls if cls in counts else "unknown"] += 1
    unknown_cells = counts["unknown"]
    vectors: list[list[float]] = []
    for gy in range(8):
        y0, y1 = gy * world["height"] // 8, max(gy * world["height"] // 8 + 1, (gy + 1) * world["height"] // 8)
        for gx in range(8):
            x0, x1 = gx * world["width"] // 8, max(gx * world["width"] // 8 + 1, (gx + 1) * world["width"] // 8)
            vectors.append(vector_for(world, classifier, x0, x1, y0, y1))
    data = metadata(path)
    context = data.get("context") if isinstance(data.get("context"), dict) else {}
    random = data.get("random") if isinstance(data.get("random"), dict) else {}
    profile = str(context.get("profile") or random.get("profile") or data.get("profile") or "")
    # jun/sub1 is the beach tileset; metadata profile is authoritative when
    # available because both beach and jungle share the jun binary prefix.
    biome = "Beach" if profile == "grammar_beach" or (world["prefix"] == "jun" and world.get("sub_variant") == "sub1") else world["biome"]
    total_cells = world["width"] * world["height"]
    fractions = {name: round(counts[name] / total_cells, 6) for name in CLASSES}
    return {"path": str(path.resolve()), "name": path.name, "biome": biome, "prefix": world["prefix"],
            "width": world["width"], "height": world["height"],
            "grid8x8": vectors, "unknownCells": unknown_cells,
            "fractions": fractions,
            "seed": context.get("requestedSeed") or random.get("seed") or data.get("seed") or data.get("requestedSeed")}


def distance(a: list[Any], b: list[Any]) -> float:
    """Euclidean distance for either a vector or a grid of vectors."""
    left = [value for row in a for value in row] if a and isinstance(a[0], list) else a
    right = [value for row in b for value in row] if b and isinstance(b[0], list) else b
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(left, right)))


def analyse(records: list[dict[str, Any]]) -> dict[str, Any]:
    by_biome: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in records:
        by_biome[item["biome"]].append(item)
    for biome, items in by_biome.items():
        for index, item in enumerate(items):
            peers = [(distance(item["grid8x8"], other["grid8x8"]), other)
                     for peer_index, other in enumerate(items) if peer_index != index]
            nearest = min(peers, key=lambda pair: pair[0]) if peers else None
            item["nearestDistance"] = round(nearest[0], 6) if nearest else None
            item["nearestMap"] = nearest[1]["name"] if nearest else None
    return {"schema": 1, "method": "actual CF1 tile IDs classified in 8x8 equal-area cells; nearest distance is Euclidean over all 64 fraction vectors",
            "classes": CLASSES, "maps": len(records),
            "unknownCells": sum(item["unknownCells"] for item in records),
            "mapsWithUnknown": sum(item["unknownCells"] > 0 for item in records),
            "biomes": {biome: {"maps": len(items),
                "meanNearestDistance": round(sum(i["nearestDistance"] for i in items if i["nearestDistance"] is not None) /
                    max(1, sum(i["nearestDistance"] is not None for i in items)), 6) if len(items) > 1 else None}
                for biome, items in sorted(by_biome.items())}, "records": records}


def compare(before: list[dict[str, Any]], after: list[dict[str, Any]]) -> dict[str, Any]:
    left = {Path(item["path"]).name: item for item in before}
    pairs = []
    for item in after:
        old = left.get(Path(item["path"]).name)
        if old and old["biome"] == item["biome"]:
            old_world, new_world = load_map(Path(old["path"])), load_map(Path(item["path"]))
            changed = 0
            total = 0
            if old_world and new_world and old_world["width"] == new_world["width"] and old_world["height"] == new_world["height"]:
                total = old_world["width"] * old_world["height"]
                changed = sum((a & 0x1FF) != (b & 0x1FF) for old_row, new_row in zip(old_world["tiles"], new_world["tiles"]) for a, b in zip(old_row, new_row))
            pairs.append({"name": Path(item["path"]).name, "biome": item["biome"],
                          "gridDistance": round(distance(old["grid8x8"], item["grid8x8"]), 6),
                          "fractionDistance": round(distance(list(old["fractions"].values()), list(item["fractions"].values())), 6),
                          "changedCells": changed, "changedFraction": round(changed / total, 6) if total else None})
    def means(items: list[dict[str, Any]]) -> dict[str, float]:
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for item in items:
            grouped[item["biome"]].append(item)
        return {biome: round(sum(item["nearestDistance"] or 0 for item in group) / max(1, len(group)), 6)
                for biome, group in sorted(grouped.items())}
    before_means, after_means = means(before), means(after)
    return {"matched": len(pairs), "pairs": pairs,
            "beforeMeanNearestDistance": before_means,
            "afterMeanNearestDistance": after_means,
            "meanNearestDistancePercentChange": {
                biome: round((after_means[biome] - before_means[biome]) / before_means[biome] * 100, 4)
                if biome in before_means and biome in after_means and before_means[biome] else None
                for biome in sorted(set(before_means) | set(after_means))}}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("inputs", nargs="+", help="directories or saved .map files")
    parser.add_argument("--before", help="optional before directory/file set; inputs are the after set")
    parser.add_argument("--json", dest="json_path")
    args = parser.parse_args()
    records = [item for path in map_paths(args.inputs) if (item := record(path))]
    report = analyse(records)
    if args.before:
        before = [item for path in map_paths([args.before]) if (item := record(path))]
        before = analyse(before)["records"]
        after = records
        report["comparison"] = compare(before, after)
    if args.json_path:
        output = Path(args.json_path)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"maps={report['maps']}")
    for biome, stats in report["biomes"].items():
        print(f"{biome}: maps={stats['maps']} mean_nearest_distance={stats['meanNearestDistance']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
