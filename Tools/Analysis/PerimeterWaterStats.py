#!/usr/bin/env python3
"""Calibration probe for the Continent perimeter-water gate.

Computes three metrics on each ice map's water topology:

  perimeter_water_fraction
    fraction of cells on the 1-cell map perimeter that are water tiles.
    High = water acts as a frame around a central land island.

  water_components
    count of 4-connected components of water cells. Shipped maps express
    one water spine; multiple disconnected pools is an artefact.

  longest_axis_aligned_shoreline_run
    longest contiguous run of water cells with land on exactly one
    perpendicular cardinal neighbour. High = long straight coastlines
    (a shipped silhouette never runs >~3 cells straight).

Reports per-map values for shipped ice maps (Run/Data/Amiga/mapm*.map),
the same metrics for a sample of generated grammar_ice seeds, and the
shipped p25/p50/p75/p95 distribution. The shipped p95 is the recommended
threshold for the gate.
"""
from __future__ import annotations

import csv
import statistics
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT / "Tools" / "Lib"))

from cf1_loader import load_map  # noqa: E402

# Ice water tile ranges per the workflow trace (ice atlas):
#   0..19  = deep water + ice-shallow wang families
#   80..99 = wet-shore transitions
ICE_WATER_TILES = set(range(0, 20)) | set(range(80, 100))

GEN_SAMPLE_SEEDS = [832202380, 3156408432, 101, 4242, 11111]


def is_water(world, x: int, y: int) -> bool:
    if x < 0 or y < 0 or x >= world["width"] or y >= world["height"]:
        return False
    tile = world["tiles"][y][x] & 0x1FF
    return tile in ICE_WATER_TILES


def perimeter_water_fraction(world) -> float:
    w, h = world["width"], world["height"]
    perim_cells = 2 * w + 2 * (h - 2)  # exclude double-counted corners
    if perim_cells <= 0:
        return 0.0
    count = 0
    for x in range(w):
        if is_water(world, x, 0):
            count += 1
        if is_water(world, x, h - 1):
            count += 1
    for y in range(1, h - 1):
        if is_water(world, 0, y):
            count += 1
        if is_water(world, w - 1, y):
            count += 1
    return count / perim_cells


def water_components(world):
    """Return (count, sizes-list-sorted-desc) of 4-connected water components."""
    w, h = world["width"], world["height"]
    seen = [[False] * w for _ in range(h)]
    sizes = []
    for sy in range(h):
        for sx in range(w):
            if seen[sy][sx] or not is_water(world, sx, sy):
                continue
            stack = [(sx, sy)]
            seen[sy][sx] = True
            cells = 0
            while stack:
                x, y = stack.pop()
                cells += 1
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < w and 0 <= ny < h and not seen[ny][nx] and is_water(world, nx, ny):
                        seen[ny][nx] = True
                        stack.append((nx, ny))
            sizes.append(cells)
    sizes.sort(reverse=True)
    return len(sizes), sizes


def longest_axis_aligned_shoreline_run(world) -> int:
    """Longest contiguous run of water cells with land on exactly one
    perpendicular neighbour, walked horizontally or vertically.

    A "shoreline run" along the +x axis at row y is a maximal run of
    water cells (x, y) where exactly one of (x, y-1) / (x, y+1) is land
    (a coast looking up or down). Likewise +y axis with land on left or
    right. The metric is the longest such run across all four directions.
    """
    w, h = world["width"], world["height"]
    longest = 0

    def land(x, y):
        return not is_water(world, x, y)

    # Horizontal runs: water row with land on top XOR bottom.
    for y in range(h):
        for top_or_bot in (-1, 1):
            run = 0
            for x in range(w):
                if not is_water(world, x, y):
                    run = 0
                    continue
                # Exactly one of top/bot must be land.
                top_land = land(x, y - 1)
                bot_land = land(x, y + 1)
                # Direction-specific: this loop iteration cares about land
                # on the chosen side AND not the other (so we count clean
                # straight coastlines, not zig-zag boundaries).
                if top_or_bot == -1 and top_land and not bot_land:
                    run += 1
                elif top_or_bot == 1 and bot_land and not top_land:
                    run += 1
                else:
                    run = 0
                if run > longest:
                    longest = run

    # Vertical runs: water column with land on left XOR right.
    for x in range(w):
        for left_or_right in (-1, 1):
            run = 0
            for y in range(h):
                if not is_water(world, x, y):
                    run = 0
                    continue
                left_land = land(x - 1, y)
                right_land = land(x + 1, y)
                if left_or_right == -1 and left_land and not right_land:
                    run += 1
                elif left_or_right == 1 and right_land and not left_land:
                    run += 1
                else:
                    run = 0
                if run > longest:
                    longest = run

    return longest


def collect(label: str, path: Path) -> dict:
    world = load_map(str(path))
    if not world or world.get("prefix") != "ice":
        return None
    cc, sizes = water_components(world)
    return {
        "label": label,
        "width": world["width"],
        "height": world["height"],
        "perim_water": perimeter_water_fraction(world),
        "water_comps": cc,
        "largest_water": sizes[0] if sizes else 0,
        "shoreline": longest_axis_aligned_shoreline_run(world),
    }


def regen_seed(seed: int) -> Path:
    """Generate a grammar_ice map for the given seed and return the path
    to Run/random.map. Uses Tools/Pipeline/RegenerateRandomMap.ps1 with
    the same flags the regression gate uses (so we measure the same
    output the user sees)."""
    script = REPO_ROOT / "Tools" / "Pipeline" / "RegenerateRandomMap.ps1"
    map_path = REPO_ROOT / "Run" / "random.map"
    if map_path.exists():
        map_path.unlink()
    subprocess.run(
        [
            "pwsh", "-NoProfile", "-File", str(script),
            "-Seed", str(seed),
            "-Profile", "grammar_ice",
            "-FastTileIteration",
        ],
        cwd=str(REPO_ROOT),
        check=True,
        capture_output=True,
    )
    return map_path


def percentiles(values, ps=(25, 50, 75, 95)):
    if not values:
        return {p: 0.0 for p in ps}
    sv = sorted(values)
    out = {}
    for p in ps:
        # Inclusive percentile (no interpolation): index = ceil(p/100 * (n-1))
        idx = min(len(sv) - 1, max(0, round((p / 100.0) * (len(sv) - 1))))
        out[p] = sv[idx]
    return out


def fmt_row(r):
    return (
        f"{r['label']:<26} "
        f"{r['width']:>3}x{r['height']:>3}  "
        f"perim={r['perim_water']:.3f}  "
        f"comps={r['water_comps']:>2}  "
        f"largest={r['largest_water']:>4}  "
        f"shoreline={r['shoreline']:>3}"
    )


def main():
    print("# Continent perimeter-water gate calibration probe")
    print()
    print("=== SHIPPED ICE MAPS ===")
    shipped_dirs = [
        REPO_ROOT / "Run" / "Data" / "Amiga",
        REPO_ROOT / "Run" / "Data" / "AmigaTheOne",
    ]
    shipped = []
    for d in shipped_dirs:
        if not d.is_dir():
            continue
        for path in sorted(d.glob("mapm*.map")):
            row = collect(f"{d.name}/{path.name}", path)
            if row:
                shipped.append(row)
    if not shipped:
        print("ERROR: no shipped ice maps found", file=sys.stderr)
        return 1
    for r in shipped:
        print(fmt_row(r))

    perim_p = percentiles([r["perim_water"] for r in shipped])
    comps_p = percentiles([r["water_comps"] for r in shipped])
    short_p = percentiles([r["shoreline"] for r in shipped])

    print()
    print("=== SHIPPED PERCENTILES ===")
    print(f"perim_water_fraction  p25={perim_p[25]:.3f}  p50={perim_p[50]:.3f}  p75={perim_p[75]:.3f}  p95={perim_p[95]:.3f}")
    print(f"water_components      p25={comps_p[25]:>3}    p50={comps_p[50]:>3}    p75={comps_p[75]:>3}    p95={comps_p[95]:>3}")
    print(f"longest_shoreline_run p25={short_p[25]:>3}    p50={short_p[50]:>3}    p75={short_p[75]:>3}    p95={short_p[95]:>3}")

    print()
    print("=== GENERATED ICE MAPS (current state) ===")
    gen = []
    for seed in GEN_SAMPLE_SEEDS:
        try:
            map_path = regen_seed(seed)
        except subprocess.CalledProcessError as e:
            print(f"seed={seed} regen FAILED: {e.stderr.decode(errors='replace')[:200]}", file=sys.stderr)
            continue
        if not map_path.exists():
            print(f"seed={seed} no map produced", file=sys.stderr)
            continue
        row = collect(f"gen/{seed}", map_path)
        if row:
            gen.append(row)
    for r in gen:
        print(fmt_row(r))

    if gen:
        gperim = percentiles([r["perim_water"] for r in gen])
        gcomps = percentiles([r["water_comps"] for r in gen])
        gshort = percentiles([r["shoreline"] for r in gen])
        print()
        print("=== GENERATED PERCENTILES (n={}) ===".format(len(gen)))
        print(f"perim_water_fraction  p25={gperim[25]:.3f}  p50={gperim[50]:.3f}  p75={gperim[75]:.3f}  p95={gperim[95]:.3f}")
        print(f"water_components      p25={gcomps[25]:>3}    p50={gcomps[50]:>3}    p75={gcomps[75]:>3}    p95={gcomps[95]:>3}")
        print(f"longest_shoreline_run p25={gshort[25]:>3}    p50={gshort[50]:>3}    p75={gshort[75]:>3}    p95={gshort[95]:>3}")

    print()
    print("=== RECOMMENDED THRESHOLDS (gate ≤ shipped p95) ===")
    print(f"ContinentMaxPerimeterWaterFraction = {perim_p[95]:.3f}")
    print(f"ContinentMaxWaterComponents        = {comps_p[95]}")
    print(f"ContinentMaxShorelineRun           = {short_p[95]}")
    print()
    print("If gen p50 already meets shipped p95 on a metric, that metric is")
    print("not a quality lever and should be dropped from the gate (or set")
    print("very loose).  If gen exceeds shipped p95 on a metric, that's the")
    print("dimension the gate will tighten.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
