#!/usr/bin/env python3
"""Better calibration probe — distinguishes "spine" vs "frame" composition.

The first probe (PerimeterWaterStats.py) showed shipped has MORE perimeter
water than gen (shipped p50=0.476, gen p50=0.377). So total perimeter water
isn't the discriminator. The real question is: HOW IS THE WATER DISTRIBUTED
ALONG THE PERIMETER?

Hypothesis: shipped water is "concentrated" — heavy on one or two sides
(L-bay, vertical river) leaving long unbroken land runs along the other
sides. Gen water is "spread" — distributed across all four sides as a
frame. This distinguishes the two without false-positives on shipped
spine compositions.

Metrics tested:
  - longest_perimeter_land_run / total_perimeter (fraction of perim that
    is one continuous unbroken land segment — high = spine, low = frame)
  - per_side_water (N/E/S/W water fractions and their max/min/std)
  - num_edges_water_touches (water-touching-edge count, 0..4)
  - perimeter_water_runs (count of distinct water segments on perimeter)
"""
from __future__ import annotations

import statistics
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT / "Tools" / "Lib"))

from cf1_loader import load_map  # noqa: E402

ICE_WATER_TILES = set(range(0, 20)) | set(range(80, 100))
GEN_SAMPLE_SEEDS = [832202380, 3156408432, 101, 4242, 11111]


def is_water(world, x, y):
    if x < 0 or y < 0 or x >= world["width"] or y >= world["height"]:
        return False
    return (world["tiles"][y][x] & 0x1FF) in ICE_WATER_TILES


def perimeter_walk(world):
    """Return the perimeter cells walked clockwise from (0,0).
    Each entry is (x, y, side) where side in {'N','E','S','W'}."""
    w, h = world["width"], world["height"]
    cells = []
    # Top edge: left to right
    for x in range(w):
        cells.append((x, 0, "N"))
    # Right edge: top+1 to bottom
    for y in range(1, h):
        cells.append((w - 1, y, "E"))
    # Bottom edge: right-1 to left
    for x in range(w - 2, -1, -1):
        cells.append((x, h - 1, "S"))
    # Left edge: bottom-1 to top+1
    for y in range(h - 2, 0, -1):
        cells.append((0, y, "W"))
    return cells


def longest_continuous_land_run_fraction(world):
    """Walk the perimeter as a closed loop. Return the longest contiguous
    run of LAND cells, divided by total perimeter cells. Wraps around
    the start/end if the perimeter starts and ends on land.

    High value = spine (one big unbroken land side).
    Low value = frame (water everywhere along the perimeter).
    """
    perim = perimeter_walk(world)
    n = len(perim)
    if n == 0:
        return 0.0

    # Mark each cell land/water.
    land = [not is_water(world, x, y) for (x, y, _s) in perim]

    # If everything is land, longest run is n.
    if all(land):
        return 1.0
    if not any(land):
        return 0.0

    # Find the longest contiguous run of True in the circular array.
    longest = 0
    run = 0
    # Scan twice to handle wrap-around correctly.
    for i in range(2 * n):
        if land[i % n]:
            run += 1
            if run > longest:
                longest = run
        else:
            run = 0
    longest = min(longest, n)
    return longest / n


def per_side_water(world):
    """Return dict with water fraction per side (N/E/S/W)."""
    perim = perimeter_walk(world)
    counts = {"N": [0, 0], "E": [0, 0], "S": [0, 0], "W": [0, 0]}
    for x, y, side in perim:
        counts[side][1] += 1
        if is_water(world, x, y):
            counts[side][0] += 1
    return {side: (c[0] / c[1] if c[1] else 0.0) for side, c in counts.items()}


def num_edges_water_touches(world):
    """Count how many of the 4 edges have AT LEAST ONE water cell."""
    sides = per_side_water(world)
    return sum(1 for v in sides.values() if v > 0)


def perimeter_water_segments(world):
    """Count distinct contiguous water runs along the (closed-loop) perimeter."""
    perim = perimeter_walk(world)
    n = len(perim)
    water = [is_water(world, x, y) for (x, y, _s) in perim]
    if not any(water):
        return 0
    if all(water):
        return 1
    # Count transitions from land to water in the circular array.
    segments = 0
    for i in range(n):
        if water[i] and not water[(i - 1) % n]:
            segments += 1
    return segments


def collect(label: str, path: Path):
    world = load_map(str(path))
    if not world or world.get("prefix") != "ice":
        return None
    side = per_side_water(world)
    side_vals = list(side.values())
    return {
        "label": label,
        "width": world["width"],
        "height": world["height"],
        "longest_land_run_frac": longest_continuous_land_run_fraction(world),
        "side_N": side["N"],
        "side_E": side["E"],
        "side_S": side["S"],
        "side_W": side["W"],
        "side_max": max(side_vals),
        "side_min": min(side_vals),
        "side_std": statistics.pstdev(side_vals),
        "num_edges": num_edges_water_touches(world),
        "perim_segments": perimeter_water_segments(world),
    }


def regen_seed(seed: int) -> Path:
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


def percentiles(vals, ps=(5, 25, 50, 75, 95)):
    if not vals:
        return {p: 0 for p in ps}
    sv = sorted(vals)
    return {p: sv[min(len(sv) - 1, max(0, round((p / 100.0) * (len(sv) - 1))))] for p in ps}


def fmt(r):
    return (
        f"{r['label']:<26} {r['width']:>3}x{r['height']:>3}  "
        f"land_run={r['longest_land_run_frac']:.3f}  "
        f"sides_N={r['side_N']:.2f}/E={r['side_E']:.2f}/S={r['side_S']:.2f}/W={r['side_W']:.2f}  "
        f"max={r['side_max']:.2f}/min={r['side_min']:.2f}/std={r['side_std']:.3f}  "
        f"edges={r['num_edges']}  segs={r['perim_segments']}"
    )


def main():
    print("# perimeter distribution probe")
    print()
    print("=== SHIPPED ICE MAPS ===")
    shipped = []
    for d in (REPO_ROOT / "Run" / "Data" / "Amiga", REPO_ROOT / "Run" / "Data" / "AmigaTheOne"):
        if not d.is_dir():
            continue
        for path in sorted(d.glob("mapm*.map")):
            row = collect(f"{d.name}/{path.name}", path)
            if row:
                shipped.append(row)
    for r in shipped:
        print(fmt(r))

    print()
    print("=== GENERATED ICE ===")
    gen = []
    for seed in GEN_SAMPLE_SEEDS:
        try:
            p = regen_seed(seed)
            row = collect(f"gen/{seed}", p)
            if row:
                gen.append(row)
        except subprocess.CalledProcessError:
            pass
    for r in gen:
        print(fmt(r))

    def stat_block(rows, label):
        if not rows:
            return
        print(f"\n=== {label} (n={len(rows)}) ===")
        for key, fmt_str in [
            ("longest_land_run_frac", ".3f"),
            ("side_max", ".3f"),
            ("side_min", ".3f"),
            ("side_std", ".3f"),
            ("num_edges", "d"),
            ("perim_segments", "d"),
        ]:
            vals = [r[key] for r in rows]
            p = percentiles(vals)
            line = f"  {key:<24}"
            for pct in (5, 25, 50, 75, 95):
                line += f"  p{pct}={p[pct]:{fmt_str}}"
            print(line)

    stat_block(shipped, "SHIPPED PERCENTILES")
    stat_block(gen, "GEN PERCENTILES")

    # Threshold proposal: gate on longest_land_run_frac (high = spine).
    # Spine maps have at least ONE long unbroken land side. Frame maps
    # don't. Calibrate to shipped p25 (the "weakest" shipped spine).
    if shipped and gen:
        shipped_lrun = sorted(r["longest_land_run_frac"] for r in shipped)
        shipped_p10 = shipped_lrun[max(0, len(shipped_lrun)//10)]
        shipped_p25 = shipped_lrun[max(0, len(shipped_lrun)//4)]
        print()
        print("=== GATE PROPOSAL ===")
        print(f"longest_land_run_frac shipped p10={shipped_p10:.3f}, p25={shipped_p25:.3f}")
        gen_below_p25 = sum(1 for r in gen if r["longest_land_run_frac"] < shipped_p25)
        gen_below_p10 = sum(1 for r in gen if r["longest_land_run_frac"] < shipped_p10)
        print(f"gen seeds BELOW shipped p25: {gen_below_p25}/{len(gen)}")
        print(f"gen seeds BELOW shipped p10: {gen_below_p10}/{len(gen)}")
        print()
        print("If gen seeds with land_run < shipped_p25 visually look 'frame-like',")
        print("the gate threshold is land_run >= shipped_p25 (or similar).")

    return 0


if __name__ == "__main__":
    sys.exit(main())
