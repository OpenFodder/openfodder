#!/usr/bin/env python3
"""Audit saved MapGen layouts for repeated terrain silhouettes."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

TOOLS_LIB = Path(__file__).resolve().parents[1] / "Lib"
sys.path.insert(0, str(TOOLS_LIB))

from cf1_loader import load_map  # noqa: E402
from tile_semantics import build_semantics  # noqa: E402


DESERT_PAVEMENT = {244, 245, 341, 360, 361, 366, 367, 369, 370, 371, 380, 381, 389, 390, 391}
GEOMETRY_SIZE = 8


def nested(data: dict[str, Any], *path: str) -> Any:
    current: Any = data
    for key in path:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def sidecars(inputs: list[str]) -> list[Path]:
    found: set[Path] = set()
    for value in inputs:
        path = Path(value)
        if path.is_dir():
            found.update(path.rglob("*.mapgen.json"))
        elif path.is_file():
            found.add(path)
    return sorted(found)


def fingerprint(data: dict[str, Any]) -> dict[str, Any]:
    direct = (
        nested(data, "retry", "selectedFingerprint")
        or nested(data, "context", "retry", "selectedFingerprint")
        or {}
    )
    if direct:
        return direct

    retry = data.get("retry") or nested(data, "context", "retry") or {}
    selected_attempt = retry.get("selectedAttempt")
    attempts = retry.get("attempts") or []
    for attempt in attempts:
        if attempt.get("attempt") == selected_attempt:
            return attempt.get("fingerprint") or {}
    if attempts:
        return attempts[-1].get("fingerprint") or {}
    return {}


def fingerprint_key(data: dict[str, Any]) -> str:
    return str(
        nested(data, "retry", "selectedFingerprintKey")
        or nested(data, "context", "retry", "selectedFingerprintKey")
        or ""
    )


def map_macro_signature(map_path: Path) -> tuple[str, str, list[dict[str, float]]]:
    world = load_map(map_path)
    if not world:
        return "", "", []
    prefix = world["prefix"]
    semantics = build_semantics(prefix, world.get("sub_variant"))
    parts: list[str] = []
    class_codes = {"tree": "F", "water": "W", "cliff": "C"}
    width = world["width"]
    height = world["height"]
    geometry: list[Counter[str]] = [Counter() for _ in range(GEOMETRY_SIZE ** 2)]
    for y, row in enumerate(world["tiles"]):
        for x, word in enumerate(row):
            tile = word & 0x1FF
            visual = semantics.visual_class(tile)
            hit = semantics.hit(tile)
            code = class_codes.get(visual)
            if prefix == "des" and tile in DESERT_PAVEMENT:
                code = "P"
            elif hit and hit.passability_class == "drop":
                code = "C"
            elif hit and hit.passability_class in ("water", "sinking_ground"):
                code = "W"
            elif code is None and hit and hit.center_feature == 3:
                code = "B"
            grid_x = x * GEOMETRY_SIZE // width
            grid_y = y * GEOMETRY_SIZE // height
            geometry[grid_y * GEOMETRY_SIZE + grid_x][code or "L"] += 1
    for grid_y in range(4):
        min_y = grid_y * height // 4
        max_y = max(min_y + 1, (grid_y + 1) * height // 4)
        for grid_x in range(4):
            min_x = grid_x * width // 4
            max_x = max(min_x + 1, (grid_x + 1) * width // 4)
            counts: Counter[str] = Counter()
            cells = 0
            for y in range(min_y, max_y):
                for x in range(min_x, max_x):
                    tile_id = world["tiles"][y][x] & 0x1FF
                    visual = semantics.visual_class(tile_id)
                    counts[class_codes.get(visual, "L")] += 1
                    cells += 1
            dominant, dominant_count = max(counts.items(), key=lambda item: item[1])
            if dominant != "L" and dominant_count < cells * 0.15:
                dominant = "L"
                dominant_count = counts["L"]
            intensity = min(3, int(4 * dominant_count / max(1, cells)))
            parts.append(f"{dominant}{intensity}-")
    coverage = []
    for area in geometry:
        total = sum(area.values())
        coverage.append({code: count / total for code, count in area.items() if code != "L"})
    return "".join(parts), prefix, coverage


def record(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    context = data.get("context") if isinstance(data.get("context"), dict) else data
    fp = fingerprint(data)
    grammar_intent = nested(context, "grammarPlan", "intent") or {}
    ice_layout = grammar_intent.get("iceLayout") or {}
    map_path_value = data.get("mapPath") or ""
    map_path = Path(map_path_value) if map_path_value else path.with_suffix("").with_suffix(".map")
    if not map_path.is_absolute():
        map_path = (path.parent / map_path).resolve()
    map_macro, map_prefix, geometry = map_macro_signature(map_path) if map_path.exists() else ("", "", [])
    return {
        "path": str(path.resolve()),
        "seed": nested(data, "random", "seed") or context.get("requestedSeed"),
        "selectedSeed": nested(data, "random", "selectedSeed") or context.get("selectedSeed"),
        "terrain": nested(data, "random", "terrain") or map_prefix or fp.get("terrain"),
        "concept": context.get("concept") or fp.get("concept") or "legacy_profile",
        "family": ice_layout.get("family") or fp.get("iceFamily") or "",
        "style": ice_layout.get("name") or fp.get("iceStyle") or "",
        "routeFrame": fp.get("routeFrame") or "",
        "routeShape": fp.get("routeShape") or "",
        # Prefer the saved map's actual tile classes so v1 jungle maps and v3
        # ice maps are measured on the same post-smoothing representation.
        "macroTerrain": map_macro or fp.get("macroTerrain") or "",
        "terrainGeometry": geometry,
        "fingerprintKey": fingerprint_key(data),
    }


def macro_tokens(signature: str) -> list[str]:
    if not signature or len(signature) % 3:
        return []
    return [signature[index : index + 3] for index in range(0, len(signature), 3)]


def macro_similarity(left: str, right: str) -> float | None:
    a = macro_tokens(left)
    b = macro_tokens(right)
    if not a or len(a) != len(b):
        return None

    score = 0.0
    for left_token, right_token in zip(a, b):
        if left_token[0] == right_token[0]:
            score += 0.55
        try:
            intensity_delta = abs(int(left_token[1]) - int(right_token[1]))
        except ValueError:
            intensity_delta = 3
        score += 0.25 * max(0.0, 1.0 - intensity_delta / 3.0)
        if left_token[2] == right_token[2]:
            score += 0.20
    return score / len(a)


def geometry_similarity(left: list[dict[str, float]], right: list[dict[str, float]]) -> float | None:
    if not left or len(left) != len(right):
        return None
    # Compare non-background coverage so broad empty areas do not dominate.
    overlap, total = 0.0, 0.0
    for a, b in zip(left, right):
        for code in a.keys() | b.keys():
            overlap += min(a.get(code, 0.0), b.get(code, 0.0))
            total += max(a.get(code, 0.0), b.get(code, 0.0))
    return overlap / total if total else 1.0


def audit(records: list[dict[str, Any]], threshold: float) -> dict[str, Any]:
    exact_groups: dict[str, list[int]] = {}
    for index, item in enumerate(records):
        key = item["fingerprintKey"]
        if key:
            exact_groups.setdefault(key, []).append(index)

    exact_duplicates = [
        {"indices": indices, "seeds": [records[i]["seed"] for i in indices]}
        for indices in exact_groups.values()
        if len(indices) > 1
    ]
    near_duplicates: list[dict[str, Any]] = []
    compared_pairs: list[dict[str, Any]] = []
    comparisons = 0
    for left_index in range(len(records)):
        for right_index in range(left_index + 1, len(records)):
            left = records[left_index]
            right = records[right_index]
            if left["terrain"] != right["terrain"]:
                continue
            similarity = geometry_similarity(left.get("terrainGeometry", []), right.get("terrainGeometry", []))
            if similarity is None:
                similarity = macro_similarity(left["macroTerrain"], right["macroTerrain"])
            if similarity is None:
                continue
            comparisons += 1
            pair = {
                "left": left_index,
                "right": right_index,
                "leftSeed": left["seed"],
                "rightSeed": right["seed"],
                "similarity": round(similarity, 4),
                "leftStyle": left["style"],
                "rightStyle": right["style"],
            }
            compared_pairs.append(pair)
            if similarity >= threshold:
                near_duplicates.append(pair)

    compared_pairs.sort(key=lambda pair: pair["similarity"], reverse=True)

    return {
        "schema": 1,
        "maps": len(records),
        "comparisons": comparisons,
        "threshold": threshold,
        "maxSimilarity": compared_pairs[0]["similarity"] if compared_pairs else None,
        "closestPairs": compared_pairs[:10],
        "concepts": dict(Counter(item["concept"] for item in records)),
        "families": dict(Counter(item["family"] for item in records if item["family"])),
        "styles": dict(Counter(item["style"] for item in records if item["style"])),
        "routeFrames": dict(Counter(item["routeFrame"] for item in records if item["routeFrame"])),
        "exactDuplicates": exact_duplicates,
        "nearDuplicates": near_duplicates,
        "ok": not exact_duplicates and not near_duplicates,
        "records": records,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("inputs", nargs="+", help="Sidecar file(s) or directories")
    parser.add_argument("--threshold", type=float, default=0.94)
    parser.add_argument("--json", dest="json_path")
    parser.add_argument("--fail", action="store_true", help="Exit non-zero on duplicates")
    args = parser.parse_args()

    paths = sidecars(args.inputs)
    records = [record(path) for path in paths]
    report = audit(records, args.threshold)
    if args.json_path:
        output = Path(args.json_path)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(f"maps={report['maps']} comparisons={report['comparisons']} ok={report['ok']}")
    print("concepts=" + json.dumps(report["concepts"], sort_keys=True))
    print("families=" + json.dumps(report["families"], sort_keys=True))
    print("styles=" + json.dumps(report["styles"], sort_keys=True))
    print(
        f"exact_duplicates={len(report['exactDuplicates'])} "
        f"near_duplicates={len(report['nearDuplicates'])} "
        f"threshold={report['threshold']:.2f} "
        f"max_similarity={report['maxSimilarity']}"
    )
    for pair in report["nearDuplicates"]:
        print(
            "near "
            f"seed={pair['leftSeed']}:{pair['leftStyle']} "
            f"seed={pair['rightSeed']}:{pair['rightStyle']} "
            f"similarity={pair['similarity']:.4f}"
        )
    return 1 if args.fail and not report["ok"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
