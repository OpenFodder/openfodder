"""For each shipped ice cliff cluster, examine the cluster's body row(s)
and the rows immediately above (minY-1) and below (maxY+1) to answer:

  1. Does the cliff have GAPS in its x-span (no cliff cell at some x within
     [minX..maxX])? What's filling those gaps?
  2. Does the row BELOW the cliff (the "floor" the player lands on) ever
     contain water cells? In other words, does the cliff cluster span a
     bay of water at its foot?
  3. Does the row ABOVE the cliff (the "top" the player approaches from)
     ever contain water cells?

If shipped cliffs cluster their gaps over land only, then the user
requirement "cliffs must extend from edge to edge" can be satisfied with
"only generate cliffs where contiguous land allows full horizontal span".
If shipped cliffs DO span water bays, the generator must support a
"drift over water" topology — the cliff body sits at row Y while water
fills the floor row.

Run: python Tools/Probes/ShippedCliffWaterCrossing.py [--json]
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO / "Tools" / "Lib"))

from cf1_loader import load_map, find_cliff_clusters, CLIFF_TILES  # noqa: E402
from tile_semantics import build_visual_classifier  # noqa: E402


def classify_or_edge(world: dict, x: int, y: int, classifier) -> str:
    """Return classifier label, or 'edge' if (x,y) is off-map."""
    if x < 0 or y < 0 or x >= world["width"] or y >= world["height"]:
        return "edge"
    tid = world["tiles"][y][x] & 0x1FF
    return classifier(tid)


def main() -> None:
    emit_json = "--json" in sys.argv
    cls = build_visual_classifier("ice", "sub0")
    cliff_set = CLIFF_TILES.get("ice", set())

    cluster_rows: list[dict] = []
    for path in sorted((REPO / "Run" / "Data" / "Amiga").glob("mapm*.map")):
        world = load_map(path)
        if not world or world["prefix"] != "ice":
            continue
        clusters = find_cliff_clusters(world)
        if not clusters:
            continue

        for idx, cluster in enumerate(clusters):
            cell_set: set[tuple[int, int]] = {
                (entry[0], entry[1]) for entry in cluster["cells"]
            }
            if len(cell_set) < 5:
                continue  # skip specks (single cliff-like decor pieces)

            min_x = cluster["minX"]
            max_x = cluster["maxX"]
            min_y = cluster["minY"]
            max_y = cluster["maxY"]
            x_span = max_x - min_x + 1
            y_span = max_y - min_y + 1

            # 1. GAP analysis: for each x in [minX..maxX], does the cluster
            # have at least one cliff cell at that column? If not, what's
            # filling that column INSIDE the cluster's bbox (any y in
            # [minY..maxY])?
            cluster_xs: set[int] = {x for (x, _y) in cell_set}
            gap_xs = [x for x in range(min_x, max_x + 1) if x not in cluster_xs]
            gap_classes: Counter[str] = Counter()
            gap_examples: list[dict] = []
            for gx in gap_xs:
                col_classes: Counter[str] = Counter()
                for gy in range(min_y, max_y + 1):
                    cat = classify_or_edge(world, gx, gy, cls)
                    col_classes[cat] += 1
                gap_classes.update(col_classes)
                gap_examples.append({"x": gx, "col_classes": dict(col_classes)})

            # 2. FLOOR row: y = max_y + 1, x in [minX..maxX]
            floor_classes: Counter[str] = Counter()
            floor_per_x: list[dict] = []
            floor_y = max_y + 1
            for fx in range(min_x, max_x + 1):
                cat = classify_or_edge(world, fx, floor_y, cls)
                floor_classes[cat] += 1
                floor_per_x.append({"x": fx, "class": cat})

            # 3. TOP row (above cliff body): y = min_y - 1, x in [minX..maxX]
            top_classes: Counter[str] = Counter()
            top_y = min_y - 1
            for fx in range(min_x, max_x + 1):
                cat = classify_or_edge(world, fx, top_y, cls)
                top_classes[cat] += 1

            # 4. Direct cliff-body adjacency to water: for every cluster
            # cliff cell, does any 4-neighbour land on a water tile?
            cliff_water_adjacency = 0
            for (cx, cy) in cell_set:
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = cx + dx, cy + dy
                    if (nx, ny) in cell_set:
                        continue
                    if classify_or_edge(world, nx, ny, cls) == "water":
                        cliff_water_adjacency += 1

            cluster_rows.append({
                "map": path.stem,
                "cluster_idx": idx,
                "size": len(cell_set),
                "x_span": x_span,
                "y_span": y_span,
                "bbox": {"minX": min_x, "maxX": max_x, "minY": min_y, "maxY": max_y},
                "gap_count": len(gap_xs),
                "gap_xs": gap_xs,
                "gap_classes": dict(gap_classes),
                "gap_examples": gap_examples,
                "floor_classes": dict(floor_classes),
                "floor_per_x": floor_per_x,
                "top_classes": dict(top_classes),
                "cliff_cell_water_adjacency": cliff_water_adjacency,
            })

    # ---- Aggregate ----
    n = len(cluster_rows)
    floor_total: Counter[str] = Counter()
    top_total: Counter[str] = Counter()
    gap_total: Counter[str] = Counter()
    n_with_floor_water = 0
    n_with_top_water = 0
    n_with_any_gap = 0
    n_with_water_filled_gap = 0
    n_with_land_filled_gap = 0
    n_with_cliff_water_adj = 0
    for row in cluster_rows:
        floor_total.update(row["floor_classes"])
        top_total.update(row["top_classes"])
        gap_total.update(row["gap_classes"])
        if row["floor_classes"].get("water", 0):
            n_with_floor_water += 1
        if row["top_classes"].get("water", 0):
            n_with_top_water += 1
        if row["gap_count"]:
            n_with_any_gap += 1
            if row["gap_classes"].get("water", 0):
                n_with_water_filled_gap += 1
            land_like = sum(
                v for k, v in row["gap_classes"].items()
                if k in ("land", "tree", "decor", "cliff", "building")
            )
            if land_like:
                n_with_land_filled_gap += 1
        if row["cliff_cell_water_adjacency"]:
            n_with_cliff_water_adj += 1

    summary = {
        "n_clusters": n,
        "clusters_with_water_in_floor_row": n_with_floor_water,
        "clusters_with_water_in_top_row": n_with_top_water,
        "clusters_with_any_gap_in_xspan": n_with_any_gap,
        "clusters_with_water_in_gap_columns": n_with_water_filled_gap,
        "clusters_with_landlike_in_gap_columns": n_with_land_filled_gap,
        "clusters_with_cliff_cell_water_adjacency": n_with_cliff_water_adj,
        "floor_class_totals": dict(floor_total),
        "top_class_totals": dict(top_total),
        "gap_class_totals": dict(gap_total),
    }

    if emit_json:
        out = {"summary": summary, "clusters": cluster_rows}
        print(json.dumps(out, indent=2))
        return

    # Pretty print
    print(f"{n} ice cliff clusters (size>=5) across shipped maps")
    print()
    print(f"  {'map':10} {'idx':>3}  {'size':>4}  {'span':>5}  {'gaps':>4}  "
          f"floor_classes                          top_classes                            "
          f"cliffWaterAdj")
    for row in cluster_rows:
        floor_s = ",".join(f"{k}={v}" for k, v in sorted(row["floor_classes"].items(), key=lambda i: -i[1]))
        top_s = ",".join(f"{k}={v}" for k, v in sorted(row["top_classes"].items(), key=lambda i: -i[1]))
        print(f"  {row['map']:10} {row['cluster_idx']:>3}  {row['size']:>4}  "
              f"{row['x_span']:>5}  {row['gap_count']:>4}  "
              f"{floor_s:38}  {top_s:38}  {row['cliff_cell_water_adjacency']:>3}")
    print()
    print("AGGREGATE")
    for k, v in summary.items():
        if isinstance(v, dict):
            v_s = ", ".join(f"{kk}={vv}" for kk, vv in sorted(v.items(), key=lambda i: -i[1]))
            print(f"  {k}: {v_s}")
        else:
            print(f"  {k}: {v}")


if __name__ == "__main__":
    main()
