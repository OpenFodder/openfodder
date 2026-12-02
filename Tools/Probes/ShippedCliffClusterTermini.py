"""For each shipped ice cliff cluster, check what's adjacent to the
cluster's BOUNDARY cells (cells whose 4-neighbours include a non-cliff
cell). For each boundary cell, we tag the non-cliff neighbour's class.

This gives a true "cluster termini classes" inventory: are shipped
cliffs bordered by water, land, trees, or map-edge?

If shipped cliffs frequently border water, our current Plateau classifier
(only edge or fadeOff topologies) is over-restrictive.
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO / "Tools" / "Lib"))

from cf1_loader import load_map, find_cliff_clusters, CLIFF_TILES  # noqa: E402
from tile_semantics import build_visual_classifier  # noqa: E402


def main() -> None:
    cliff_set = CLIFF_TILES.get("ice", set())
    cls = build_visual_classifier("ice", "sub0")

    cluster_summaries = []
    for path in sorted((REPO / "Run" / "Data" / "Amiga").glob("mapm*.map")):
        world = load_map(path)
        if not world or world["prefix"] != "ice":
            continue
        clusters = find_cliff_clusters(world)
        if not clusters:
            continue

        for cluster in clusters:
            cells = set()
            # cluster["cells"] is list of (x, y, tid)
            for entry in cluster["cells"]:
                cells.add((entry[0], entry[1]))
            if len(cells) < 5:
                continue  # speck — not a real cliff terminus
            # Find boundary cells: cells in cluster with at least one
            # 4-neighbour not in cluster.
            classes_at_boundary: dict[str, int] = {}
            for (x, y) in cells:
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = x + dx, y + dy
                    if (nx, ny) in cells:
                        continue
                    if nx < 0 or ny < 0 or nx >= world["width"] or ny >= world["height"]:
                        cat = "edge"
                    else:
                        tid = world["tiles"][ny][nx] & 0x1FF
                        cat = cls(tid)
                    classes_at_boundary[cat] = classes_at_boundary.get(cat, 0) + 1
            cluster_summaries.append({
                "map": path.stem,
                "size": len(cells),
                "classes": classes_at_boundary,
            })

    print(f'  {"map":12}  {"size":>4}  classes adjacent to cluster boundary')
    for s in cluster_summaries:
        cls_str = ", ".join(f"{k}={v}" for k, v in sorted(s["classes"].items(), key=lambda x: -x[1]))
        print(f"  {s['map']:12}  {s['size']:>4}  {cls_str}")
    print()
    # Aggregate
    total: dict[str, int] = {}
    for s in cluster_summaries:
        for k, v in s["classes"].items():
            total[k] = total.get(k, 0) + v
    grand = sum(total.values()) or 1
    print("Aggregate boundary class share:")
    for k, v in sorted(total.items(), key=lambda x: -x[1]):
        print(f"  {v:>5}  {v/grand*100:>5.1f}%  {k}")


if __name__ == "__main__":
    main()
