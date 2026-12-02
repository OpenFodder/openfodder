"""Compare macro fingerprints: shipped ice maps vs generated ice_compound seeds.

Reads MapDumps/SweepIceTemplates/ — the most recent sweep — and runs the same
macro-region-topology extractor that fingerprinted shipped maps. Splits
generated maps by `layoutTemplate` so we can see whether ice_compound seeds
look more like shipped (`building` regions present, sized like shipped's p25..p75)
than other templates do.

This is the macro-composition analogue of FeatureDensity: per-cell density
isn't the right proxy for "does this map have a compound", but having one or
two `building` regions of size 2..3 macro cells IS.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO / "Tools" / "Corpus"))
sys.path.insert(0, str(REPO / "Tools" / "Lib"))

from IceMacroFingerprints import collect, collect_sweep, REGION_CLASSES  # noqa: E402

SWEEP_DIR = REPO / "MapDumps" / "SweepIceTemplates"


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


def stats_block(values: list[float]) -> dict:
    if not values:
        return {"n": 0}
    return {
        "n": len(values),
        "p25": round(percentile(values, 25), 3),
        "p50": round(percentile(values, 50), 3),
        "p75": round(percentile(values, 75), 3),
        "mean": round(sum(values) / len(values), 3),
    }


def per_class_summary(label: str, fingerprints: list[dict]) -> dict:
    out = {"label": label, "n": len(fingerprints)}
    region_counts = {cls: [] for cls in REGION_CLASSES}
    largest_macro = {cls: [] for cls in REGION_CLASSES}
    for fp in fingerprints:
        per_class_count = fp.get("regionCountByClass", {})
        per_class_largest: dict[str, int] = {}
        for region in fp.get("regions", []):
            cls = region["class"]
            per_class_largest[cls] = max(per_class_largest.get(cls, 0), region["macroCellCount"])
        for cls in REGION_CLASSES:
            region_counts[cls].append(per_class_count.get(cls, 0))
            largest_macro[cls].append(per_class_largest.get(cls, 0))
    out["region_count"] = {cls: stats_block(values) for cls, values in region_counts.items()}
    out["largest_region_macro_cells"] = {cls: stats_block(values) for cls, values in largest_macro.items()}
    return out


def main() -> None:
    shipped = collect()
    sweep = collect_sweep(SWEEP_DIR)
    sweep_compound = [fp for fp in sweep if fp.get("layoutTemplate") == "ice_compound"]
    sweep_other = [fp for fp in sweep if fp.get("layoutTemplate") != "ice_compound"]

    out = {
        "sweep_dir": str(SWEEP_DIR),
        "shipped": per_class_summary("shipped", shipped),
        "sweep_all": per_class_summary("sweep_all", sweep),
        "sweep_ice_compound": per_class_summary("sweep_ice_compound", sweep_compound),
        "sweep_other": per_class_summary("sweep_other", sweep_other),
    }
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
