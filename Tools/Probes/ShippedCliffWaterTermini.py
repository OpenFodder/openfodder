"""For each shipped ice map with cliffs, check whether the cliff's leftmost
and rightmost cliff cells are adjacent to water/coast (i.e. the cliff
terminates at the shoreline) or at the literal map edge.

This tells us whether our current Plateau classifier — which only accepts
"edge" (drift reaches x=0 / x=W-1) or "fadeOff" (drift descends/ascends
off the top/bottom of the map) — is over-restrictive for shipped corpus.

If shipped maps frequently terminate cliffs at coast water, we should
re-introduce a "stop at water" topology (different from the previously-
reverted "stop in flat snow" topology).

Run: python Tools/Probes/ShippedCliffWaterTermini.py
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO / "Tools" / "Lib"))

from cf1_loader import load_map, find_cliff_clusters, CLIFF_TILES  # noqa: E402
from tile_semantics import build_visual_classifier  # noqa: E402


def neighbour_classes(world: dict, x: int, y: int, classifier) -> set[str]:
    classes: set[str] = set()
    width = world["width"]
    height = world["height"]
    tiles = world["tiles"]
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            if dx == 0 and dy == 0:
                continue
            nx, ny = x + dx, y + dy
            if nx < 0 or ny < 0 or nx >= width or ny >= height:
                classes.add("__edge__")
                continue
            tid = tiles[ny][nx] & 0x1FF
            classes.add(classifier(tid))
    return classes


def main() -> None:
    out_rows: list[dict] = []
    for path in sorted((REPO / "Run" / "Data" / "Amiga").glob("mapm*.map")):
        world = load_map(path)
        if not world or world["prefix"] != "ice":
            continue
        cliff_set = CLIFF_TILES.get("ice", set())
        cls = build_visual_classifier("ice", "sub0")
        # Find all cliff cells, get the leftmost & rightmost in each Y row
        # (so we have the cliff's "side termini" rather than just one
        # terminus per cluster).
        per_row_left: dict[int, int] = {}
        per_row_right: dict[int, int] = {}
        for y in range(world["height"]):
            for x in range(world["width"]):
                tid = world["tiles"][y][x] & 0x1FF
                if tid in cliff_set:
                    if y not in per_row_left or x < per_row_left[y]:
                        per_row_left[y] = x
                    if y not in per_row_right or x > per_row_right[y]:
                        per_row_right[y] = x
        if not per_row_left:
            continue
        # Pick the topmost and bottommost rows (cliff is a band)
        ys_with_cliff = sorted(per_row_left.keys())
        # Look at termini across all rows: are the leftmost/rightmost cells
        # at edge / water / cliff (joining another cliff) / land?
        terminus_classes_left: dict[str, int] = {}
        terminus_classes_right: dict[str, int] = {}
        for y in ys_with_cliff:
            lx = per_row_left[y]
            rx = per_row_right[y]
            # Left terminus
            if lx == 0:
                cat = "edge"
            else:
                left_cls = cls((world["tiles"][y][lx - 1] & 0x1FF))
                cat = left_cls
            terminus_classes_left[cat] = terminus_classes_left.get(cat, 0) + 1
            # Right terminus
            if rx == world["width"] - 1:
                cat = "edge"
            else:
                right_cls = cls((world["tiles"][y][rx + 1] & 0x1FF))
                cat = right_cls
            terminus_classes_right[cat] = terminus_classes_right.get(cat, 0) + 1
        out_rows.append({
            "name": path.stem,
            "rows_with_cliff": len(ys_with_cliff),
            "left_termini": terminus_classes_left,
            "right_termini": terminus_classes_right,
        })

    print(f'  {"map":12}  {"rows":>4}  left termini                                right termini')
    for row in out_rows:
        l = row["left_termini"]; r = row["right_termini"]
        l_str = ", ".join(f"{k}={v}" for k, v in sorted(l.items()))
        r_str = ", ".join(f"{k}={v}" for k, v in sorted(r.items()))
        print(f"  {row['name']:12}  {row['rows_with_cliff']:>4}  {l_str:42}  {r_str}")
    print()
    # Aggregate
    total_l: dict[str, int] = {}
    total_r: dict[str, int] = {}
    for row in out_rows:
        for k, v in row["left_termini"].items():
            total_l[k] = total_l.get(k, 0) + v
        for k, v in row["right_termini"].items():
            total_r[k] = total_r.get(k, 0) + v
    print("Aggregate (across all shipped ice maps):")
    print(f"  left termini:  {sorted(total_l.items(), key=lambda x: -x[1])}")
    print(f"  right termini: {sorted(total_r.items(), key=lambda x: -x[1])}")


if __name__ == "__main__":
    main()
