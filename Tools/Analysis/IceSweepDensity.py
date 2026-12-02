"""FeatureDensity probe over a sweep directory of generated ice maps.

Like Tools/Analysis/FeatureDensity.py, but reads every grammar_ice_*.map under
MapDumps/SweepIceTemplates/ rather than the small canonical 5-seed list. Used
to measure the impact of the ice_compound region-intent template across a
larger sample — 5 seeds gives noisy p50, 30 seeds is the smallest size where
"the template fired" actually shows up reliably.

Run: python Tools/Analysis/IceSweepDensity.py
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO / "Tools" / "Lib"))
sys.path.insert(0, str(REPO / "Tools" / "Analysis"))

from cf1_loader import load_map  # noqa: E402
from FeatureDensity import (  # noqa: E402
    boring_grid,
    feature_cell_fraction,
    largest_empty_run,
    mean_dist_to_feature,
    summarize,
    collect_shipped,
)

SWEEP_DIR = REPO / "MapDumps" / "SweepIceTemplates"


def collect_sweep() -> list[dict]:
    out: list[dict] = []
    for path in sorted(SWEEP_DIR.glob("ice_*.map")):
        # Skip _test/_reroll/...non-canonical stems.
        if not re.fullmatch(r"ice_\d+", path.stem):
            continue
        world = load_map(path)
        if not world:
            continue

        meta_path = path.with_suffix(".mapgen.json")
        layout_template = "?"
        ice_layout_style = "?"
        if meta_path.exists():
            text = meta_path.read_text(encoding="utf-8-sig", errors="replace")
            match = re.search(r'"layoutTemplate"\s*:\s*"([^"]+)"', text)
            if match:
                layout_template = match.group(1)
            match = re.search(r'"iceLayoutStyle"\s*:\s*"([^"]+)"', text)
            if match:
                ice_layout_style = match.group(1)

        b = boring_grid(world)
        out.append({
            "name": path.stem,
            "width": world["width"],
            "height": world["height"],
            "layoutTemplate": layout_template,
            "iceLayoutStyle": ice_layout_style,
            "feature_cell_fraction": feature_cell_fraction(b),
            "largest_empty_run": largest_empty_run(b),
            "mean_dist_to_feature": mean_dist_to_feature(b),
        })
    return out


def main() -> None:
    shipped = collect_shipped()
    sweep = collect_sweep()
    sweep_compound = [s for s in sweep if s["layoutTemplate"] == "ice_compound"]
    sweep_other = [s for s in sweep if s["layoutTemplate"] != "ice_compound"]

    out = {
        "sweep_dir": str(SWEEP_DIR),
        "n_sweep": len(sweep),
        "n_sweep_ice_compound": len(sweep_compound),
        "shipped_summary": summarize("shipped", shipped),
        "sweep_summary": summarize("sweep_all", sweep),
        "sweep_ice_compound_summary": summarize("sweep_ice_compound", sweep_compound),
        "sweep_other_summary": summarize("sweep_other", sweep_other),
        "templates_picked": {},
    }
    for s in sweep:
        out["templates_picked"][s["layoutTemplate"]] = out["templates_picked"].get(s["layoutTemplate"], 0) + 1

    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
