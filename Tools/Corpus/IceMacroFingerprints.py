"""Macro region-topology fingerprints for shipped ice maps.

Per [[mapgen_quality_ceiling]] / [[mapgen_template_system_inventory]]: per-cell
dial tuning has hit a ceiling because shipped maps were authored with macro
intent ("this region is a compound siege"; "this region is a forest mass";
"this corner is an open killing field") and the generator has no primitive
that represents region intent at that scale.

This script is the first half of that fix: it extracts macro topology from
the shipped ice .map files so we can author region-intent templates against
data rather than imagination, and so we can later compare generated output
against shipped composition.

Approach
--------
1. Tile-classify each shipped ice map via `tile_semantics.build_semantics`
   into one of {`building`, `tree`, `cliff`, `water`, `decor`, `land`}.
2. Downsample to a coarse macro grid (BLOCK x BLOCK tiles per macro cell);
   each macro cell takes the dominant non-`land` class above MIN_FEATURE_FRAC,
   else `land`.
3. Connected-component each non-`land` class on the macro grid, dropping
   single-cell specks. Each survivor is one region.
4. Emit one fingerprint per map: dimensions, region rects (macro coords),
   areas, and macro-grid coverage fractions per class.

The output is intentionally coarse — it's the macro-composition fingerprint,
not pixel-exact reconstruction. A "compound zone" looks the same to this
extractor whether it's a 6x6 or 7x6 cluster of buildings.

Output: Documentation/RandomMapGenerator_IceFingerprints.json (untracked).
Run:    python Tools/Corpus/IceMacroFingerprints.py
"""

from __future__ import annotations

import json
import sys
from collections import deque
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "Lib"))
sys.path.insert(0, str(HERE))

from cf1_loader import load_map, repo_root  # noqa: E402
from tile_semantics import build_semantics  # noqa: E402

REPO = repo_root()

# Macro block size (tiles per macro cell). 4 was chosen so a typical shipped
# building footprint (3-5 tiles) produces 1 macro cell, and a small tree mass
# (8-12 tiles wide) produces 2-3 macro cells - matching the resolution at
# which "this is a region" reads as authored composition.
BLOCK = 4

# A macro cell takes a non-`land` class only if at least this fraction of the
# tiles in the block carry that class. Below this we treat it as background.
MIN_FEATURE_FRAC = 0.30

# Drop connected components smaller than this many macro cells. Single-cell
# specks are usually noise (one cliff stamp, a stray tree); 2+ cells means
# the author placed a coherent region.
MIN_REGION_MACRO_CELLS = 2

# Classes the extractor emits regions for. `decor` is folded into `land` for
# topology purposes (decor is per-tile flavour, not macro intent).
REGION_CLASSES = ("building", "tree", "cliff", "water")


def tile_id_grid(world: dict[str, Any]) -> list[list[int]]:
    return [[tile & 0x1FF for tile in row] for row in world["tiles"]]


def visual_grid(world: dict[str, Any]) -> list[list[str]]:
    semantics = build_semantics(world["prefix"], world.get("sub_variant") or "sub0")
    grid = []
    for row in tile_id_grid(world):
        grid.append([semantics.visual_class(tile_id) for tile_id in row])
    return grid


def downsample(visual: list[list[str]], width: int, height: int) -> tuple[list[list[str]], int, int]:
    macro_w = width // BLOCK
    macro_h = height // BLOCK
    macro: list[list[str]] = [["land"] * macro_w for _ in range(macro_h)]

    for my in range(macro_h):
        for mx in range(macro_w):
            counts: dict[str, int] = {}
            total = BLOCK * BLOCK
            for dy in range(BLOCK):
                for dx in range(BLOCK):
                    cls = visual[my * BLOCK + dy][mx * BLOCK + dx]
                    counts[cls] = counts.get(cls, 0) + 1

            best_class = "land"
            best_count = 0
            for cls in REGION_CLASSES:
                count = counts.get(cls, 0)
                if count >= total * MIN_FEATURE_FRAC and count > best_count:
                    best_class = cls
                    best_count = count

            macro[my][mx] = best_class

    return macro, macro_w, macro_h


def connected_components(macro: list[list[str]], macro_w: int, macro_h: int, target: str) -> list[list[tuple[int, int]]]:
    visited = [[False] * macro_w for _ in range(macro_h)]
    components: list[list[tuple[int, int]]] = []

    for sy in range(macro_h):
        for sx in range(macro_w):
            if visited[sy][sx] or macro[sy][sx] != target:
                continue

            cells: list[tuple[int, int]] = []
            queue: deque[tuple[int, int]] = deque([(sx, sy)])
            visited[sy][sx] = True
            while queue:
                cx, cy = queue.popleft()
                cells.append((cx, cy))
                # 4-connected (orthogonal). 8-connected glues unrelated stamps
                # diagonally; 4-conn matches the "you'd describe this as one
                # region" reading.
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = cx + dx, cy + dy
                    if 0 <= nx < macro_w and 0 <= ny < macro_h and not visited[ny][nx] and macro[ny][nx] == target:
                        visited[ny][nx] = True
                        queue.append((nx, ny))

            if len(cells) >= MIN_REGION_MACRO_CELLS:
                components.append(cells)

    return components


def region_record(cells: list[tuple[int, int]], cls: str) -> dict[str, Any]:
    xs = [cx for cx, _ in cells]
    ys = [cy for _, cy in cells]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    width = max_x - min_x + 1
    height = max_y - min_y + 1
    bbox_area = width * height
    return {
        "class": cls,
        "macroBBox": {"x0": min_x, "y0": min_y, "x1": max_x, "y1": max_y, "w": width, "h": height},
        "tileBBox": {
            "x0": min_x * BLOCK,
            "y0": min_y * BLOCK,
            "x1": (max_x + 1) * BLOCK - 1,
            "y1": (max_y + 1) * BLOCK - 1,
        },
        "macroCellCount": len(cells),
        "tileApproxArea": len(cells) * BLOCK * BLOCK,
        "bboxFillFraction": round(len(cells) / bbox_area, 3) if bbox_area else 0.0,
    }


def class_coverage(macro: list[list[str]], macro_w: int, macro_h: int) -> dict[str, float]:
    total = macro_w * macro_h or 1
    counts: dict[str, int] = {}
    for row in macro:
        for cell in row:
            counts[cell] = counts.get(cell, 0) + 1
    return {cls: round(counts.get(cls, 0) / total, 4) for cls in (("land",) + REGION_CLASSES)}


def fingerprint(world: dict[str, Any], path: Path) -> dict[str, Any]:
    visual = visual_grid(world)
    width = world["width"]
    height = world["height"]

    macro, macro_w, macro_h = downsample(visual, width, height)

    regions: list[dict[str, Any]] = []
    for cls in REGION_CLASSES:
        for cells in connected_components(macro, macro_w, macro_h, cls):
            regions.append(region_record(cells, cls))

    # Sort regions: largest first, then by class, then by position.
    regions.sort(key=lambda r: (-r["macroCellCount"], r["class"], r["macroBBox"]["y0"], r["macroBBox"]["x0"]))

    counts_per_class: dict[str, int] = {}
    for region in regions:
        counts_per_class[region["class"]] = counts_per_class.get(region["class"], 0) + 1

    return {
        "map": path.stem,
        "prefix": world["prefix"],
        "subVariant": world.get("sub_variant") or "sub0",
        "tileWidth": width,
        "tileHeight": height,
        "macroWidth": macro_w,
        "macroHeight": macro_h,
        "blockSize": BLOCK,
        "minFeatureFraction": MIN_FEATURE_FRAC,
        "minRegionMacroCells": MIN_REGION_MACRO_CELLS,
        "macroClassCoverage": class_coverage(macro, macro_w, macro_h),
        "regionCountByClass": counts_per_class,
        "regions": regions,
    }


def collect() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for path in sorted((REPO / "Run" / "Data" / "Amiga").glob("mapm*.map")):
        world = load_map(path)
        if not world or world["prefix"] != "ice":
            continue
        out.append(fingerprint(world, path))
    return out


def collect_sweep(sweep_dir: Path) -> list[dict[str, Any]]:
    """Fingerprint every grammar_ice .map under a sweep dir. Tags each with
    the layoutTemplate it picked (read from the sibling .mapgen.json) so the
    caller can split by template.
    """
    out: list[dict[str, Any]] = []
    import re
    for path in sorted(sweep_dir.glob("ice_*.map")):
        if not re.fullmatch(r"ice_\d+", path.stem):
            continue
        world = load_map(path)
        if not world:
            continue
        fp = fingerprint(world, path)

        meta_path = path.with_suffix(".mapgen.json")
        layout_template = "?"
        if meta_path.exists():
            try:
                text = meta_path.read_text(encoding="utf-8-sig", errors="replace")
                match = re.search(r'"layoutTemplate"\s*:\s*"([^"]+)"', text)
                if match:
                    layout_template = match.group(1)
            except OSError:
                pass
        fp["layoutTemplate"] = layout_template
        out.append(fp)
    return out


def summarise(fingerprints: list[dict[str, Any]]) -> dict[str, Any]:
    if not fingerprints:
        return {}

    def percentile(values: list[float], p: float) -> float:
        if not values:
            return 0.0
        s = sorted(values)
        if len(s) == 1:
            return s[0]
        k = (len(s) - 1) * (p / 100.0)
        lo = int(k)
        hi = min(lo + 1, len(s) - 1)
        frac = k - lo
        return s[lo] * (1 - frac) + s[hi] * frac

    region_counts_by_class: dict[str, list[int]] = {cls: [] for cls in REGION_CLASSES}
    macro_areas_by_class: dict[str, list[int]] = {cls: [] for cls in REGION_CLASSES}
    coverage_by_class: dict[str, list[float]] = {cls: [] for cls in (("land",) + REGION_CLASSES)}
    largest_region_macro_cells_by_class: dict[str, list[int]] = {cls: [] for cls in REGION_CLASSES}

    for fp in fingerprints:
        per_class_count = fp["regionCountByClass"]
        for cls in REGION_CLASSES:
            region_counts_by_class[cls].append(per_class_count.get(cls, 0))

        per_class_largest: dict[str, int] = {}
        for region in fp["regions"]:
            cls = region["class"]
            macro_areas_by_class.setdefault(cls, []).append(region["macroCellCount"])
            per_class_largest[cls] = max(per_class_largest.get(cls, 0), region["macroCellCount"])
        for cls in REGION_CLASSES:
            largest_region_macro_cells_by_class[cls].append(per_class_largest.get(cls, 0))

        for cls, frac in fp["macroClassCoverage"].items():
            coverage_by_class.setdefault(cls, []).append(frac)

    def stat_block(values: list[float]) -> dict[str, float]:
        if not values:
            return {}
        return {
            "min": min(values),
            "p25": round(percentile(values, 25), 4),
            "p50": round(percentile(values, 50), 4),
            "p75": round(percentile(values, 75), 4),
            "max": max(values),
            "mean": round(sum(values) / len(values), 4),
        }

    return {
        "n": len(fingerprints),
        "regionCountsByClass": {cls: stat_block(values) for cls, values in region_counts_by_class.items()},
        "macroCellAreasByClass": {cls: stat_block(values) for cls, values in macro_areas_by_class.items()},
        "macroCoverageByClass": {cls: stat_block(values) for cls, values in coverage_by_class.items()},
        "largestRegionMacroCellsByClass": {cls: stat_block(values) for cls, values in largest_region_macro_cells_by_class.items()},
    }


def main() -> None:
    fingerprints = collect()
    out = {
        "schema": 1,
        "blockSize": BLOCK,
        "minFeatureFraction": MIN_FEATURE_FRAC,
        "minRegionMacroCells": MIN_REGION_MACRO_CELLS,
        "regionClasses": list(REGION_CLASSES),
        "summary": summarise(fingerprints),
        "fingerprints": fingerprints,
    }

    out_dir = REPO / "Documentation"
    out_dir.mkdir(exist_ok=True)
    out_path = out_dir / "RandomMapGenerator_IceFingerprints.json"
    out_path.write_text(json.dumps(out, indent=2))
    print(f"wrote {out_path} ({len(fingerprints)} ice maps)")
    print(json.dumps(out["summary"], indent=2))


if __name__ == "__main__":
    main()
