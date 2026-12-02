"""For each shipped ice cliff cluster, check whether its bounding box
touches the map edge (any of x=0, y=0, x=W-1, y=H-1).

If most shipped cliff clusters touch the map edge on at least one side,
then "drift to map edge" is the dominant shipped pattern and our current
classifier (edge / topFade / bottomFade) IS the right model — the gen
problem is just that gen seeds rarely PRODUCE such a geometry.

If most shipped cliff clusters are fully INTERIOR (don't touch any edge),
then the classifier is wrong and we need inland-terminus support.
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO / "Tools" / "Lib"))

from cf1_loader import load_map, find_cliff_clusters  # noqa: E402


def main() -> None:
    rows = []
    for path in sorted((REPO / "Run" / "Data" / "Amiga").glob("mapm*.map")):
        world = load_map(path)
        if not world or world["prefix"] != "ice":
            continue
        clusters = find_cliff_clusters(world)
        for c in clusters:
            if c["count"] < 5:
                continue
            W, H = world["width"], world["height"]
            touches = []
            if c["minX"] == 0: touches.append("L")
            if c["minY"] == 0: touches.append("T")
            if c["maxX"] == W - 1: touches.append("R")
            if c["maxY"] == H - 1: touches.append("B")
            rows.append({
                "map": path.stem,
                "size": c["count"],
                "bbox": f"({c['minX']},{c['minY']})..({c['maxX']},{c['maxY']})",
                "edges": "".join(touches) if touches else "(none)",
                "n_edges": len(touches),
            })

    print(f"  {'map':12}  {'size':>4}  {'bbox':>22}  edges_touched")
    for r in rows:
        print(f"  {r['map']:12}  {r['size']:>4}  {r['bbox']:>22}  {r['edges']}")
    print()
    n = len(rows)
    by_count: dict[int, int] = {}
    for r in rows:
        by_count[r["n_edges"]] = by_count.get(r["n_edges"], 0) + 1
    print(f"Of {n} shipped ice cliff clusters:")
    for k in sorted(by_count):
        print(f"  {by_count[k]:>4}  touch {k} map edges  ({by_count[k]/n*100:.1f}%)")
    interior = by_count.get(0, 0)
    print()
    print(f"Fully INTERIOR clusters (no map-edge contact): {interior}/{n} = {interior/n*100:.1f}%")


if __name__ == "__main__":
    main()
