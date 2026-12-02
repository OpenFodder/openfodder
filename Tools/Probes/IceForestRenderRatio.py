"""Per-style ice forest render-ratio audit.

For each generated ice .map + its .mapgen.json sidecar, reads:
  - authored trees: metrics.counts.treeBlocked (forest patches + carved fill
    + breakup islands, i.e. cells the AUTHORING layer calls trees)
  - rendered trees: iceTreeStyle.metrics.treeCells (cells the ice render
    pipeline actually draws as tree tiles, after the 25+ prune passes)
  - layout style: grammarPlan.intent.iceLayout.name

render-ratio = rendered / authored. A LOW ratio (<20%) means the forest is
being authored as scattered/thin shapes the ice render pipeline prunes away
(the atlas needs contiguous blobs). The fix is patch SHAPE (ForestPatchMinSize
/ MaxSize / Alpha), not forest amount. See memory ice_forest_render_ratio.

Also reports rendered tree% (rendered / map area) so the "plain map" floor is
visible directly.

Usage: python Tools/Probes/IceForestRenderRatio.py <dir-of-maps>
"""

from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]


def load_meta(p: Path) -> dict | None:
    try:
        return json.load(open(p, encoding="utf-8-sig"))
    except Exception:
        return None


def main() -> None:
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else (REPO / "MapDumps" / "PatchShape")
    if not target.is_dir():
        print(f"not a dir: {target}")
        sys.exit(2)

    by_style: dict[str, list] = defaultdict(list)
    n = 0
    for mp in sorted(target.glob("grammar_ice_*.map")):
        md = mp.with_suffix(".mapgen.json")
        # the sidecar is <stem>.mapgen.json, not <stem>.json
        md = mp.parent / (mp.stem + ".mapgen.json")
        meta = load_meta(md)
        if not meta:
            continue
        ctx = meta.get("context", {})
        try:
            style = ctx["grammarPlan"]["intent"]["iceLayout"].get("name", "?")
        except Exception:
            style = "?"
        counts = ctx.get("metrics", {}).get("counts", {})
        area = ctx.get("metrics", {}).get("counts", {})
        tb = counts.get("treeBlocked", 0)
        tc = ctx.get("iceTreeStyle", {}).get("metrics", {}).get("treeCells", 0)
        w = ctx.get("width", 0) or meta.get("output", {}).get("width", 0)
        h = ctx.get("height", 0) or meta.get("output", {}).get("height", 0)
        map_area = (w * h) or 1
        seed = re.search(r"_(\d+)\.map", mp.name)
        seed = seed.group(1) if seed else mp.stem
        ratio = (tc / tb * 100.0) if tb else 0.0
        rendered_pct = tc / map_area * 100.0
        by_style[style].append({
            "seed": seed, "treeBlocked": tb, "treeCells": tc,
            "ratio": ratio, "rendered_pct": rendered_pct,
        })
        n += 1

    print(f"audit dir: {target}")
    print(f"ice maps with sidecar: {n}")
    print()
    print(f"  {'style':>20}  {'n':>2}  {'ratio% min/med/max':>20}  {'rendered% min/med/max':>22}")
    flagged = []
    for style in sorted(by_style):
        rows = by_style[style]
        ratios = sorted(r["ratio"] for r in rows)
        rpcts = sorted(r["rendered_pct"] for r in rows)

        def mmm(v):
            return f"{min(v):.0f}/{v[len(v)//2]:.0f}/{max(v):.0f}"

        print(f"  {style:>20}  {len(rows):>2}  {mmm(ratios):>20}  {mmm(rpcts):>22}")
        # flag styles whose median render-ratio < 20% OR median rendered% < 5%
        med_ratio = ratios[len(ratios)//2]
        med_rpct = rpcts[len(rpcts)//2]
        if med_ratio < 20 or med_rpct < 5:
            flagged.append((style, med_ratio, med_rpct, len(rows)))

    print()
    if flagged:
        print("FLAGGED (median render-ratio <20% OR median rendered% <5% — patch-shape candidates):")
        for style, mr, mp, cnt in flagged:
            print(f"  {style:>20}  n={cnt}  median ratio={mr:.0f}%  median rendered={mp:.1f}%")
    else:
        print("No styles flagged — all render-ratios healthy.")


if __name__ == "__main__":
    main()
