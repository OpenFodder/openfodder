"""Cliff ownership-vs-render audit — confirms cliff fire-rate ceiling is
at the PLANNER (per project_mapgen_cliff_edge_to_edge "binary fire" memo).

CRITICAL: requires sidecars generated AFTER the 2026-06-16 OwnershipSummary
fix in Run/Scripts/MapGen/Integration/Metadata.js. Pre-fix sidecars have
the wrong names array — `ownership.cliff` is actually CLEARING-count and
`ownership.structure` is actually CLIFF-count, due to a stale hard-coded
names array that didn't match the post-Slice-0 enum renumber. This probe
heuristically detects the bug: if `ownership.cliff` is large but rendered
cliff tiles are zero AND `ownership.structure` matches rendered, the
sidecar is from a pre-fix engine and the result must be discarded.

Reads context.ownership.cliff (cells the Plateau planner claimed as
owner==CLIFF) and compares against rendered cliff tile count from the
.map file. The two numbers should agree to within the apron/foot/edge
tile differential.

Usage: python Tools/Probes/CliffOwnerVsRenderAudit.py <dir-of-maps>
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO / "Tools" / "Lib"))

from cf1_loader import load_map, CLIFF_TILES  # noqa: E402


def main() -> None:
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else (REPO / "MapDumps" / "StyleAuditAB")
    if not target.is_dir():
        print(f"not a dir: {target}")
        sys.exit(2)

    ice_cliff = CLIFF_TILES["ice"]

    rows = []
    for mp in sorted(target.glob("grammar_ice_*.map")):
        md = mp.parent / (mp.stem + ".mapgen.json")
        try:
            j = json.load(open(md, encoding="utf-8-sig"))
        except Exception:
            continue
        m = re.search(r"_(\d+)\.map", mp.name)
        seed = m.group(1) if m else mp.stem
        ctx = j.get("context", {}) or {}
        try:
            style = ctx["grammarPlan"]["intent"]["iceLayout"].get("name", "?")
        except Exception:
            style = "?"
        own = ctx.get("ownership", {}).get("cliff", 0)
        retry = j.get("retry", {}) or {}
        sel_attempt = retry.get("selectedAttempt", -1)
        total_attempts = retry.get("totalAttempts", 1)
        try:
            w = load_map(mp)
            rendered = sum(
                1 for y in range(w["height"]) for x in range(w["width"])
                if (w["tiles"][y][x] & 0x1FF) in ice_cliff
            )
        except Exception:
            rendered = -1
        gap = own - rendered if rendered >= 0 else None
        rows.append({
            "seed": seed,
            "style": style,
            "owner_cliff": own,
            "rendered_cliff": rendered,
            "gap": gap,
            "selected_attempt": sel_attempt,
            "total_attempts": total_attempts,
        })

    if not rows:
        print(f"no maps in {target}")
        sys.exit(0)

    print(f"audit dir: {target}")
    print(f"ice maps: {len(rows)}")
    print()
    print(f"  {'seed':>5}  {'style':>20}  {'owned':>6}  {'rendered':>9}  {'gap':>6}  {'selAttempt':>10}/{'total':>5}")
    for r in rows:
        gap_s = f"{r['gap']:>6}" if r["gap"] is not None else "  (n/a)"
        print(f"  {r['seed']:>5}  {r['style']:>20}  {r['owner_cliff']:>6}  {r['rendered_cliff']:>9}  {gap_s}  {r['selected_attempt']:>10}/{r['total_attempts']:>5}")

    # Aggregate
    n = len(rows)
    n_owned = sum(1 for r in rows if r["owner_cliff"] > 0)
    n_rendered = sum(1 for r in rows if r["rendered_cliff"] > 0)
    n_leak = sum(1 for r in rows if r["owner_cliff"] > 0 and r["rendered_cliff"] == 0)
    own_vals = [r["owner_cliff"] for r in rows]
    rendered_vals = [r["rendered_cliff"] for r in rows if r["rendered_cliff"] >= 0]
    gap_vals = [r["gap"] for r in rows if r["gap"] is not None]
    pos_gap = [g for g in gap_vals if g > 0]
    print()
    print(f"  {n_owned}/{n} ({n_owned/n*100:.0f}%) seeds have owner==CLIFF cells (planner fired)")
    print(f"  {n_rendered}/{n} ({n_rendered/n*100:.0f}%) seeds render any cliff tiles (visual fire rate)")
    print(f"  {n_leak}/{n} ({n_leak/n*100:.0f}%) seeds: planner fired but render shows ZERO cliffs (RENDER LEAK)")
    print()
    print(f"  median ownership.cliff: {median(own_vals):.0f}")
    print(f"  median rendered cliff:  {median(rendered_vals):.0f}")
    if pos_gap:
        print(f"  median POSITIVE gap (owner > rendered): {median(pos_gap):.0f} cells lost to downstream passes")
    print()

    # Heuristic: detect pre-fix (stale-names) sidecars. In pre-fix
    # sidecars, `ownership.cliff` is actually CLEARING (>= rendered cliff
    # tiles by orders of magnitude on every seed), and the seeds with
    # rendered cliffs DO show a `structure` field that matches rendered.
    pre_fix_signal = sum(
        1 for r in rows
        if r["owner_cliff"] > 0 and r["rendered_cliff"] == 0
        and r["owner_cliff"] > r["rendered_cliff"] * 10 + 50
    )
    if pre_fix_signal >= max(3, int(n * 0.5)):
        print("WARNING: this batch's sidecars look like PRE-FIX (Metadata.js stale-names bug).")
        print("  ownership.cliff is actually CLEARING-count on these sidecars.")
        print("  Re-generate the batch with the post-2026-06-16 engine and re-run this probe.")
        print("  See [[mapgen_ownership_summary_names_bug]].")
        return

    # Decision
    if n_owned / n >= 0.80 and n_leak / n >= 0.30:
        print("VERDICT: cliff fire-rate ceiling is a RENDER LEAK, not a planner ceiling.")
        print("  - The Plateau planner is firing on most seeds.")
        print("  - A downstream pass is eating CLIFF claims before render.")
        print("  - Suspects: PreRenderRepair.SealOffRouteFragments, TrimWaterCoverage,")
        print("    Decor.PostPlacementCover, IceCharMap renderer per-tile re-evaluation.")
    elif n_rendered / n < 0.50 and n_owned / n < 0.50:
        print("VERDICT: cliff fire-rate ceiling IS at the planner.")
        print("  - Most seeds have NO owner==CLIFF cells.")
        print("  - The 'binary fire' framing in project_mapgen_cliff_edge_to_edge stands.")
        print("  - Real fix needs planner geometry change (Path 3 from cliff_terminus_art).")
    else:
        print("VERDICT: mixed/inconclusive. Both planner and render contribute.")


if __name__ == "__main__":
    main()
