"""Diff `pContext.Layers.owner` (TREE count) against the rendered .map's
tree-tile count for a seed. The bigger the gap, the more layer-claim is
being demoted at render time — the architectural concern raised
2026-06-15 ([[mapgen_layer_architecture_gap]]).

For each seed in the SeedSweep dir, prints:
  seed, owner_TREE_cells, rendered_tree_tiles, gap, gap_fraction

Reads the metadata mapgen.json for owner counts, the .map for rendered tiles.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO / "Tools" / "Lib"))

from cf1_loader import load_map  # noqa: E402
from tile_semantics import build_visual_classifier  # noqa: E402


def count_rendered_trees(map_path: Path) -> int:
    world = load_map(map_path)
    if not world:
        return 0
    cls = build_visual_classifier(world["prefix"], world.get("sub_variant") or "sub0")
    return sum(
        1
        for row in world["tiles"]
        for t in row
        if cls(t & 0x1FF) == "tree"
    )


def owner_tree_count(meta_path: Path) -> int | None:
    if not meta_path.exists():
        return None
    try:
        text = meta_path.read_text(encoding="utf-8-sig", errors="replace")
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    ownership = (data.get("context") or {}).get("ownership") or {}
    return ownership.get("tree")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--dir",
        default=str(REPO / "MapDumps" / "CliffCheck"),
        help="directory of regenerated maps (with .map + .mapgen.json siblings)",
    )
    parser.add_argument(
        "--prefix",
        default="ice_",
        help="filename prefix to match (default 'ice_')",
    )
    args = parser.parse_args()

    sweep_dir = Path(args.dir)
    if not sweep_dir.is_dir():
        print(f"sweep dir not found: {sweep_dir}", file=sys.stderr)
        sys.exit(2)

    rows: list[dict] = []
    for map_path in sorted(sweep_dir.glob(f"{args.prefix}*.map")):
        if not re.fullmatch(rf"{re.escape(args.prefix)}\d+", map_path.stem):
            continue
        meta_path = map_path.with_suffix(".mapgen.json")
        owner_trees = owner_tree_count(meta_path)
        rendered_trees = count_rendered_trees(map_path)
        if owner_trees is None:
            gap = None
            gap_frac = None
        else:
            gap = owner_trees - rendered_trees
            gap_frac = (gap / owner_trees) if owner_trees else 0.0
        rows.append({
            "seed": map_path.stem.replace(args.prefix, ""),
            "owner_TREE": owner_trees,
            "rendered_tree": rendered_trees,
            "gap": gap,
            "gap_fraction": round(gap_frac, 3) if gap_frac is not None else None,
        })

    if not rows:
        print("(no maps found)", file=sys.stderr)
        sys.exit(1)

    width_seed = max(4, max(len(r["seed"]) for r in rows))
    print(f'  {"seed":>{width_seed}}  {"owner":>6}  {"rendered":>8}  {"gap":>6}  {"gap_pct":>7}')
    for r in rows:
        owner = r["owner_TREE"]
        owner_str = "?" if owner is None else f"{owner}"
        rendered_str = f"{r['rendered_tree']}"
        gap_str = "?" if r["gap"] is None else f"{r['gap']}"
        pct = "?" if r["gap_fraction"] is None else f"{r['gap_fraction'] * 100:.0f}%"
        print(f'  {r["seed"]:>{width_seed}}  {owner_str:>6}  {rendered_str:>8}  {gap_str:>6}  {pct:>7}')

    # Summary
    n_with_data = sum(1 for r in rows if r["owner_TREE"] is not None)
    if n_with_data:
        avg_owner = sum(r["owner_TREE"] for r in rows if r["owner_TREE"] is not None) / n_with_data
        avg_rendered = sum(r["rendered_tree"] for r in rows) / len(rows)
        avg_gap_frac = sum(
            (r["gap_fraction"] or 0) for r in rows if r["gap_fraction"] is not None
        ) / max(1, sum(1 for r in rows if r["gap_fraction"] is not None))
        print()
        print(f"  n={len(rows)} avg_owner={avg_owner:.0f} avg_rendered={avg_rendered:.0f} avg_gap_pct={avg_gap_frac * 100:.1f}%")


if __name__ == "__main__":
    main()
