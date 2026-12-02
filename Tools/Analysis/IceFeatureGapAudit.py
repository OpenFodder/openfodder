"""Drill-down on the ice feature-density gap.

The headline gap is gen p50 0.41 vs shipped 0.71 on `feature_cell_fraction`.
This script drills into WHICH visual class accounts for the gap by computing
per-class coverage on shipped vs generated ice maps. If shipped maps have
40% tree-cover and gen maps have 15%, that's the gap; if shipped have 30%
water and gen have 30%, water isn't the issue. Etc.

Run: python Tools/Analysis/IceFeatureGapAudit.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO / "Tools" / "Lib"))
sys.path.insert(0, str(REPO / "Tools" / "Corpus"))

from cf1_loader import load_map  # noqa: E402
from tile_semantics import build_visual_classifier  # noqa: E402

CLASSES = ("land", "water", "tree", "building", "cliff", "decor", "other")


def class_coverage(world: dict) -> dict:
    classifier = build_visual_classifier(world["prefix"], world.get("sub_variant") or "sub0")
    counts = {c: 0 for c in CLASSES}
    total = 0
    for row in world["tiles"]:
        for t in row:
            tid = t & 0x1FF
            cls = classifier(tid)
            if cls not in counts:
                cls = "other"
            counts[cls] += 1
            total += 1
    if total == 0:
        return counts
    return {c: counts[c] / total for c in counts}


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


def stats(values: list[float]) -> dict:
    if not values:
        return {"n": 0}
    return {
        "n": len(values),
        "p25": round(percentile(values, 25), 3),
        "p50": round(percentile(values, 50), 3),
        "p75": round(percentile(values, 75), 3),
        "mean": round(sum(values) / len(values), 3),
    }


def collect_shipped() -> list[dict]:
    out = []
    for p in sorted((REPO / "Run" / "Data" / "Amiga").glob("mapm*.map")):
        w = load_map(p)
        if not w or w["prefix"] != "ice":
            continue
        cov = class_coverage(w)
        cov["__name"] = p.name
        cov["__width"] = w["width"]
        cov["__height"] = w["height"]
        out.append(cov)
    return out


def collect_gen(sweep_dir: Path) -> list[dict]:
    out = []
    import re
    for p in sorted(sweep_dir.glob("ice_*.map")):
        if not re.fullmatch(r"ice_\d+", p.stem):
            continue
        w = load_map(p)
        if not w:
            continue
        cov = class_coverage(w)
        cov["__name"] = p.name
        cov["__width"] = w["width"]
        cov["__height"] = w["height"]
        out.append(cov)
    return out


def main() -> None:
    shipped = collect_shipped()
    gen = collect_gen(REPO / "MapDumps" / "SweepIceTemplates")

    summary = {"classes": list(CLASSES)}
    for cls in CLASSES:
        summary[cls] = {
            "shipped": stats([m[cls] for m in shipped]),
            "gen": stats([m[cls] for m in gen]),
        }

    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
