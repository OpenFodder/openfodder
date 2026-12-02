"""Feature-density probe for ice maps.

Compares shipped ice maps (Run/Data/Amiga/mapm*.map filtered to ice prefix) to
generated ones (Run/grammar_ice_<seed>_r1.map for the canonical seed set).

A "boring" tile is plain snow ground (0 / 1) plus the small basic-ground
variants (20, 21, 22, 33). Anything else - water, cliff, tree, decor, structure,
route, etc. - is a "feature".

For each map we compute:
  - feature_cell_fraction = non-boring cells / total
  - largest_empty_run     = longest contiguous H or V run of boring cells
  - mean_dist_to_feature  = mean Chebyshev distance from each boring cell to
                            the nearest feature (multi-source BFS)

Outputs JSON to stdout: per-map values, percentile summary for shipped vs gen,
and proposed thresholds.

Run: python Tools/Analysis/FeatureDensity.py
"""

from __future__ import annotations

import json
import sys
from collections import deque
from pathlib import Path

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO / "Tools" / "Lib"))

from cf1_loader import load_map  # noqa: E402

BORING_TILES: set[int] = {0, 1, 20, 21, 22, 33}

GEN_SEEDS = [832202380, 3156408432, 101, 4242, 11111]


def boring_grid(world: dict) -> list[list[bool]]:
    tiles = world["tiles"]
    return [[(t & 0x1FF) in BORING_TILES for t in row] for row in tiles]


def feature_cell_fraction(boring: list[list[bool]]) -> float:
    total = sum(len(row) for row in boring)
    feat = sum(1 for row in boring for b in row if not b)
    return feat / total if total else 0.0


def longest_run_horiz(boring: list[list[bool]]) -> int:
    best = 0
    for row in boring:
        run = 0
        for b in row:
            if b:
                run += 1
                if run > best:
                    best = run
            else:
                run = 0
    return best


def longest_run_vert(boring: list[list[bool]]) -> int:
    if not boring:
        return 0
    h = len(boring)
    w = len(boring[0])
    best = 0
    for x in range(w):
        run = 0
        for y in range(h):
            if boring[y][x]:
                run += 1
                if run > best:
                    best = run
            else:
                run = 0
    return best


def largest_empty_run(boring: list[list[bool]]) -> int:
    return max(longest_run_horiz(boring), longest_run_vert(boring))


def mean_dist_to_feature(boring: list[list[bool]]) -> float:
    """Multi-source BFS from every feature cell, measuring Chebyshev (8-conn)
    distance for boring cells. Returns the mean over boring cells.
    """
    if not boring:
        return 0.0
    h = len(boring)
    w = len(boring[0])
    INF = 10**9
    dist = [[INF] * w for _ in range(h)]
    q: deque[tuple[int, int]] = deque()
    for y in range(h):
        for x in range(w):
            if not boring[y][x]:
                dist[y][x] = 0
                q.append((x, y))
    if not q:
        return float(max(w, h))  # no feature anywhere
    while q:
        x, y = q.popleft()
        d = dist[y][x]
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if dx == 0 and dy == 0:
                    continue
                nx, ny = x + dx, y + dy
                if 0 <= nx < w and 0 <= ny < h and dist[ny][nx] > d + 1:
                    dist[ny][nx] = d + 1
                    q.append((nx, ny))
    s = 0
    n = 0
    for y in range(h):
        for x in range(w):
            if boring[y][x]:
                s += dist[y][x]
                n += 1
    return s / n if n else 0.0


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


def summarize(label: str, items: list[dict]) -> dict:
    keys = ["feature_cell_fraction", "largest_empty_run", "mean_dist_to_feature"]
    out: dict = {"label": label, "n": len(items)}
    for k in keys:
        vals = [it[k] for it in items]
        if not vals:
            continue
        out[k] = {
            "min": min(vals),
            "p10": percentile(vals, 10),
            "p25": percentile(vals, 25),
            "p50": percentile(vals, 50),
            "p75": percentile(vals, 75),
            "p90": percentile(vals, 90),
            "max": max(vals),
            "mean": sum(vals) / len(vals),
        }
    return out


def collect_shipped() -> list[dict]:
    out: list[dict] = []
    for p in sorted((REPO / "Run" / "Data" / "Amiga").glob("mapm*.map")):
        w = load_map(p)
        if not w or w["prefix"] != "ice":
            continue
        b = boring_grid(w)
        out.append({
            "name": p.name,
            "width": w["width"],
            "height": w["height"],
            "feature_cell_fraction": feature_cell_fraction(b),
            "largest_empty_run": largest_empty_run(b),
            "mean_dist_to_feature": mean_dist_to_feature(b),
        })
    return out


def collect_gen() -> list[dict]:
    out: list[dict] = []
    for seed in GEN_SEEDS:
        p = REPO / "Run" / f"grammar_ice_{seed}_r1.map"
        if not p.exists():
            out.append({"name": p.name, "missing": True})
            continue
        w = load_map(p)
        if not w:
            out.append({"name": p.name, "missing": True})
            continue
        b = boring_grid(w)
        out.append({
            "name": p.name,
            "seed": seed,
            "width": w["width"],
            "height": w["height"],
            "feature_cell_fraction": feature_cell_fraction(b),
            "largest_empty_run": largest_empty_run(b),
            "mean_dist_to_feature": mean_dist_to_feature(b),
        })
    return out


def propose_thresholds(shipped: list[dict], gen: list[dict]) -> dict:
    """Recommend a feature_cell_fraction floor and largest_empty_run ceiling.

    Floor = shipped p10 of feature_cell_fraction (allow the leanest shipped map
    to pass; reject anything thinner). Ceiling = shipped p90 of
    largest_empty_run, rounded up to the nearest 2 cells.
    """
    s_frac = [it["feature_cell_fraction"] for it in shipped if "feature_cell_fraction" in it]
    s_run = [it["largest_empty_run"] for it in shipped if "largest_empty_run" in it]
    s_dist = [it["mean_dist_to_feature"] for it in shipped if "mean_dist_to_feature" in it]
    if not s_frac or not s_run:
        return {}
    floor = percentile(s_frac, 10)
    ceil_run = percentile(s_run, 90)
    ceil_dist = percentile(s_dist, 90)

    g_frac = [it["feature_cell_fraction"] for it in gen if "feature_cell_fraction" in it]
    g_run = [it["largest_empty_run"] for it in gen if "largest_empty_run" in it]
    g_dist = [it["mean_dist_to_feature"] for it in gen if "mean_dist_to_feature" in it]
    gen_below_floor = sum(1 for v in g_frac if v < floor)
    gen_over_run = sum(1 for v in g_run if v > ceil_run)
    gen_over_dist = sum(1 for v in g_dist if v > ceil_dist)

    return {
        "min_feature_cell_fraction": round(floor, 4),
        "max_largest_empty_run": int(round(ceil_run + 0.4999)),
        "max_mean_dist_to_feature": round(ceil_dist, 3),
        "rationale": (
            "Floor = shipped p10 feature fraction; ceiling = shipped p90 "
            "largest empty run (rounded up). dist ceiling = shipped p90."
        ),
        "gen_seeds_below_feature_floor": gen_below_floor,
        "gen_seeds_over_run_ceiling": gen_over_run,
        "gen_seeds_over_dist_ceiling": gen_over_dist,
        "n_gen": len(g_frac),
    }


def main() -> None:
    shipped = collect_shipped()
    gen = collect_gen()

    report = {
        "boring_tiles": sorted(BORING_TILES),
        "gen_seeds": GEN_SEEDS,
        "shipped": shipped,
        "gen": gen,
        "shipped_summary": summarize("shipped", shipped),
        "gen_summary": summarize("gen", [g for g in gen if "feature_cell_fraction" in g]),
        "proposed_thresholds": propose_thresholds(
            shipped, [g for g in gen if "feature_cell_fraction" in g]
        ),
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
