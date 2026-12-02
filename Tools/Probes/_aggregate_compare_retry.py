"""Aggregate retry-OFF / retry-ON / shipped corpus into the final report."""
from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Lib"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cf1_loader import load_map  # type: ignore
from _compare_retry_probe import all_metrics, shipped_ice_baseline, aggregate  # type: ignore

repo = Path(__file__).resolve().parents[2]
SEEDS = [832202380, 3156408432, 3156408433, 101, 202, 4242, 11111, 12345, 67890, 555, 777, 333, 9090, 8080, 22222, 33333]
TOUCHED_ARCHETYPES = {"ice_outpost"}  # Slice 1+2 target


def load_results(path: Path):
    txt = path.read_text(encoding="utf-8-sig")
    return json.loads(txt)


def median(xs):
    if not xs:
        return None
    return statistics.median(xs)


def mean(xs):
    if not xs:
        return None
    return statistics.fmean(xs)


def per_metric_medians(rows):
    keys = ["feature_cell_fraction", "longest_empty_run", "distinct_tile_ids",
            "perimeter_water_fraction", "longest_land_run_frac", "tree_component_count"]
    return {k: median([r[k] for r in rows if r.get("ok", True)]) for k in keys}


def archetype_means(rows, key="feature_cell_fraction"):
    buckets = {}
    for r in rows:
        if not r.get("ok", True):
            continue
        a = r.get("archetype") or "(unknown)"
        buckets.setdefault(a, []).append(r[key])
    return {a: {"count": len(v), "mean_feature_cell_fraction": mean(v)} for a, v in buckets.items()}


# Load shipped baseline
shipped_rows = shipped_ice_baseline(repo)
shipped_meds = per_metric_medians(shipped_rows)

off = load_results(repo / "MapDumps" / "RetryProbe_off" / "results_off.json")
on = load_results(repo / "MapDumps" / "RetryProbe_on" / "results_on.json")

off_meds = per_metric_medians(off)
on_meds = per_metric_medians(on)


def direction_closer(shipped, off, on):
    """Return 'on' / 'off' / 'tie' depending on which is closer to shipped."""
    if shipped is None or off is None or on is None:
        return "n/a"
    da = abs(off - shipped)
    db = abs(on - shipped)
    if da == db:
        return "tie"
    return "on" if db < da else "off"


metrics_keys = ["feature_cell_fraction", "longest_empty_run", "distinct_tile_ids",
                "perimeter_water_fraction", "longest_land_run_frac", "tree_component_count"]

per_metric = {}
for k in metrics_keys:
    s = shipped_meds[k]
    a = off_meds[k]
    b = on_meds[k]
    per_metric[k] = {
        "shipped_p50": s,
        "retry_off_p50": a,
        "retry_on_p50": b,
        "off_distance": (abs(a - s) if (a is not None and s is not None) else None),
        "on_distance": (abs(b - s) if (b is not None and s is not None) else None),
        "closer_to_shipped": direction_closer(s, a, b),
    }


# Archetype means by mode
arch_off = archetype_means(off)
arch_on = archetype_means(on)
all_archs = sorted(set(list(arch_off.keys()) + list(arch_on.keys())))

# Per-archetype merged view (off + on)
archetype_summary = {}
for a in all_archs:
    archetype_summary[a] = {
        "touched_by_slice1_2": a in TOUCHED_ARCHETYPES,
        "retry_off": arch_off.get(a),
        "retry_on": arch_on.get(a),
    }


# Also build a per-seed mapping for transparency
def per_seed_map(rows):
    return {r["seed"]: {
        "archetype": r.get("archetype"),
        "selectedAttempt": r.get("selectedAttempt"),
        "totalAttempts": r.get("totalAttempts"),
        "feature_cell_fraction": r["feature_cell_fraction"],
        "longest_empty_run": r["longest_empty_run"],
        "distinct_tile_ids": r["distinct_tile_ids"],
        "perimeter_water_fraction": r["perimeter_water_fraction"],
        "longest_land_run_frac": r["longest_land_run_frac"],
        "tree_component_count": r["tree_component_count"],
        "width": r["width"],
        "height": r["height"],
    } for r in rows if r.get("ok", True)}


report = {
    "seeds": SEEDS,
    "shipped_ice_corpus": {
        "maps": [r["map"] for r in shipped_rows],
        "n": len(shipped_rows),
        "medians": shipped_meds,
    },
    "per_metric_comparison": per_metric,
    "archetype_summary": archetype_summary,
    "per_seed": {
        "retry_off": per_seed_map(off),
        "retry_on": per_seed_map(on),
    },
}

print(json.dumps(report, indent=2, default=lambda x: round(float(x), 6) if isinstance(x, float) else x))
