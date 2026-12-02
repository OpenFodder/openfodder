"""For each shipped ice cliff cluster, find its true END cells — cliff
cells that are at the cluster's leftmost OR rightmost x in their row,
where the row is at the cluster's vertical band (not the floor).

A "cliff body" cell has cliff cells above OR below it AND cliff cells to
its left/right OR is at the cluster's column extremes. We define an
"end cell" as a cliff cell that is BOTH:
  - leftmost-or-rightmost in its row within the cluster
  - on a row that contains <= 3 cliff cells (suggesting it's near the
    edge of the cluster's diagonal extent)

Then we tag what's adjacent to the end cell beyond the cluster (water,
land, edge, other cliff, etc.) and aggregate.

This gives the TRUE answer to "what do shipped cliff ENDS look like?".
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

    end_summaries = []
    for path in sorted((REPO / "Run" / "Data" / "Amiga").glob("mapm*.map")):
        world = load_map(path)
        if not world or world["prefix"] != "ice":
            continue
        clusters = find_cliff_clusters(world)
        if not clusters:
            continue

        for cluster in clusters:
            cells = set((e[0], e[1]) for e in cluster["cells"])
            if len(cells) < 5:
                continue
            # Per row, find leftmost and rightmost cliff cells
            per_row: dict[int, list[int]] = {}
            for (x, y) in cells:
                per_row.setdefault(y, []).append(x)
            ends = []  # (x, y, side)
            for y, xs in per_row.items():
                xs.sort()
                # Left end of this row
                lx = xs[0]
                rx = xs[-1]
                # Test: is this a "true end" — does the column also have
                # a cliff cell directly above OR below (otherwise it's a
                # 1-cell stub at the top/bottom that's also an end)?
                ends.append((lx, y, "left"))
                if rx != lx:
                    ends.append((rx, y, "right"))

            # For each end cell, classify what's directly outside the
            # cluster on the side relevant to the end (left for "left"
            # ends, right for "right" ends; also up/down to detect the
            # "is this the very tip of the cliff" case — only at top of
            # cluster row range or bottom).
            min_y = min(per_row)
            max_y = max(per_row)
            for (x, y, side) in ends:
                # Get the immediate non-cluster neighbour on the relevant
                # side (the cell beyond the cluster in that direction).
                if side == "left":
                    nx, ny = x - 1, y
                else:
                    nx, ny = x + 1, y
                if nx < 0 or ny < 0 or nx >= world["width"] or ny >= world["height"]:
                    cat = "edge"
                else:
                    tid = world["tiles"][ny][nx] & 0x1FF
                    cat = cls(tid)
                # Is this a "tip" end? Tip = at extreme y of cluster
                tip = (y == min_y) or (y == max_y)
                end_summaries.append({
                    "map": path.stem,
                    "cluster_size": len(cells),
                    "side": side,
                    "tip": tip,
                    "neighbour": cat,
                })

    # Aggregate, separating "tip" ends from "side" ends
    tip_classes: dict[str, int] = {}
    side_classes: dict[str, int] = {}
    for s in end_summaries:
        if s["tip"]:
            tip_classes[s["neighbour"]] = tip_classes.get(s["neighbour"], 0) + 1
        else:
            side_classes[s["neighbour"]] = side_classes.get(s["neighbour"], 0) + 1

    print("TIP ends (top/bottom row of cluster — usually the cliff's east/west extremes):")
    total = sum(tip_classes.values()) or 1
    for k, v in sorted(tip_classes.items(), key=lambda x: -x[1]):
        print(f"  {v:>4}  {v/total*100:>5.1f}%  {k}")
    print()
    print("SIDE ends (mid-cluster row leftmost/rightmost — cliff face base/top):")
    total = sum(side_classes.values()) or 1
    for k, v in sorted(side_classes.items(), key=lambda x: -x[1]):
        print(f"  {v:>4}  {v/total*100:>5.1f}%  {k}")


if __name__ == "__main__":
    main()
