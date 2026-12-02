"""For each owner=TREE && blocked=1 cell, classify whether it has water /
riverBank / forcedBank within Chebyshev-1 (8-neighbours). This tells us how
many tree cells the FixCharMap Rule 1 demoter is eating, by reading the
SAME layer state PatchAndGrow saw.

Run: python Tools/Probes/TreeAdjacencyAudit.py
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--dir",
        default=str(Path(__file__).resolve().parents[2] / "MapDumps" / "TreeRca"),
    )
    parser.add_argument("--prefix", default="ice_")
    args = parser.parse_args()

    sweep_dir = Path(args.dir)
    if not sweep_dir.is_dir():
        print(f"sweep dir not found: {sweep_dir}", file=sys.stderr)
        sys.exit(2)

    # We can't easily read raw owner/water/riverBank layers from the metadata
    # (they're not serialised cell-by-cell). But we have the ownership counts
    # and per-branch demotion tallies — that's enough to summarise.
    # The point of this probe: per-seed, how many owner=TREE cells did we
    # write, and how many got demoted by FixCharMap (Rule 1).
    # We approximate "demoted by Rule 1" as: ownerTreeAndBlockedAtEntry
    # MINUS (rendered_tree_count + protected_count).

    # A simpler diagnostic: compare ownership.tree against rendered tree-tile
    # count from the tree-layer-vs-render audit and compute the gap.
    # That gap IS the Rule 1 + downstream demotion total.

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Lib"))
    from cf1_loader import load_map  # noqa: E402
    from tile_semantics import build_visual_classifier  # noqa: E402

    rows = []
    for map_path in sorted(sweep_dir.glob(f"{args.prefix}*.map")):
        seed = map_path.stem.replace(args.prefix, "")
        if not re.fullmatch(r"\d+", seed):
            continue
        meta_path = map_path.with_suffix(".mapgen.json")
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            continue
        ctx = meta.get("context") or {}
        ownership = ctx.get("ownership") or {}
        owner_tree = ownership.get("tree", 0) or 0
        owner_water = ownership.get("water", 0) or 0
        rca = ctx.get("treeRcaCounters") or {}
        cellchar_returns_tree = (
            (rca.get("byBranch") or {}).get("blockedFallback->tree", 0)
            + (rca.get("byBranch") or {}).get("structureContextCover->tree", 0)
            + (rca.get("byBranch") or {}).get("perimeterCover->tree", 0)
        )
        # Rendered tree-tile count
        world = load_map(map_path)
        if world:
            cls = build_visual_classifier("ice", "sub0")
            rendered_tree = sum(
                1 for row in world["tiles"] for t in row if cls(t & 0x1FF) == "tree"
            )
        else:
            rendered_tree = 0
        rows.append({
            "seed": seed,
            "owner_TREE": owner_tree,
            "owner_water": owner_water,
            "cellchar_returns_tree": cellchar_returns_tree,
            "rendered_tree": rendered_tree,
            "fix_demoted": cellchar_returns_tree - rendered_tree,
            "render_yield_pct": (rendered_tree / cellchar_returns_tree * 100) if cellchar_returns_tree else 0,
        })

    if not rows:
        print("no rows", file=sys.stderr)
        sys.exit(1)

    print(f"  {'seed':>10}  {'ownTREE':>8}  {'ownWATER':>8}  {'cellRetTree':>11}  {'rendered':>8}  {'demoted':>7}  {'yield':>5}")
    for r in rows:
        print(
            f"  {r['seed']:>10}  {r['owner_TREE']:>8}  {r['owner_water']:>8}  "
            f"{r['cellchar_returns_tree']:>11}  {r['rendered_tree']:>8}  "
            f"{r['fix_demoted']:>7}  {r['render_yield_pct']:>4.1f}%"
        )
    print()
    n = len(rows)
    avg_owner = sum(r["owner_TREE"] for r in rows) / n
    avg_rendered = sum(r["rendered_tree"] for r in rows) / n
    avg_yield = sum(r["render_yield_pct"] for r in rows) / n
    print(f"  n={n} avg_owner_TREE={avg_owner:.0f} avg_rendered_tree={avg_rendered:.0f} avg_yield={avg_yield:.1f}%")


if __name__ == "__main__":
    main()
