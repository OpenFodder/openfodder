"""For generated cliff clusters, check whether any cliff cell has a
water tile as its 4-neighbour. If yes, we'd see an exposed cliff face
hanging directly over water — visually broken.

The water-pass-through fix lets the drift skip water columns (no cliff
stamp in those columns). The cluster bbox extends across water but the
cells in water columns are NOT cliff cells — they remain water tiles.
So cliff cells should never directly border water if the fix is correct.

Usage: python Tools/Probes/CliffWaterAdjacencyCheck.py <dir>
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
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else (REPO / "MapDumps" / "CliffAuditAfter")
    if not target.is_dir():
        print(f"not a dir: {target}")
        sys.exit(2)

    cls = build_visual_classifier("ice", "sub0")
    cliff_set = CLIFF_TILES.get("ice", set())

    for path in sorted(target.glob("*.map")):
        world = load_map(path)
        if not world or world["prefix"] != "ice":
            continue
        W, H = world["width"], world["height"]
        clusters = find_cliff_clusters(world)
        keepers = [c for c in clusters if c["count"] >= 5]
        if not keepers:
            continue

        for c in keepers:
            cells = set((e[0], e[1]) for e in c["cells"])
            water_neighbours = 0
            water_neighbour_examples = []
            for (x, y) in cells:
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = x + dx, y + dy
                    if (nx, ny) in cells:
                        continue
                    if nx < 0 or ny < 0 or nx >= W or ny >= H:
                        continue
                    tid = world["tiles"][ny][nx] & 0x1FF
                    cat = cls(tid)
                    if cat in ("water", "shore", "river"):
                        water_neighbours += 1
                        if len(water_neighbour_examples) < 3:
                            water_neighbour_examples.append((x, y, nx, ny, tid))
            tag = "OK" if water_neighbours == 0 else "WATER-ADJ"
            ex = "" if not water_neighbour_examples else " " + ", ".join(f"cliff({x},{y})~water({nx},{ny}@{tid:03X})" for x, y, nx, ny, tid in water_neighbour_examples)
            print(f"  {path.stem:32}  cluster size={c['count']:>4}  water_neighbours={water_neighbours:>3}  [{tag}]{ex}")


if __name__ == "__main__":
    main()
