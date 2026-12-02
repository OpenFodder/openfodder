"""Side-by-side cliff render: a shipped CF1 map and a generated random.map.

Loads two maps, locates each cliff cluster, prints the bbox + 2-row pad as a
tile-ID grid with cliff cells starred, river-foot cells (50-51, 64-73) colour-
marked. Lets us eyeball whether our placer reproduces the shipped pattern.

Usage:
    python Tools/CompareCliffToShipped.py
    python Tools/CompareCliffToShipped.py --shipped mapm14 --candidate random
    python Tools/CompareCliffToShipped.py --shipped mapm14 --candidate random \
        --shipped-cluster 1 --candidate-cluster 0
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import AnalyzeShippedCliffs as ascf

REPO = Path(__file__).resolve().parent.parent.parent
DATA_DIR = REPO / "Run" / "Data" / "Amiga"
RUN_DIR = REPO / "Run"

RIVER_FOOT_TILES = set(range(50, 52)) | set(range(64, 74))


def render_cluster_tiles(world: dict, cluster: dict, pad: int = 2) -> list[str]:
    tiles = world["tiles"]
    cliff_set = ascf.CLIFF_TILES[world["prefix"]]
    minX = max(0, cluster["minX"] - pad)
    minY = max(0, cluster["minY"] - pad)
    maxX = min(world["width"] - 1, cluster["maxX"] + pad)
    maxY = min(world["height"] - 1, cluster["maxY"] + pad)

    out: list[str] = []
    head_tens = "       " + "".join(f"{(x // 10) % 10:>5d}" for x in range(minX, maxX + 1))
    head_unit = "       " + "".join(f"{x % 10:>5d}" for x in range(minX, maxX + 1))
    out.append(head_tens)
    out.append(head_unit)
    for y in range(minY, maxY + 1):
        line = f" y={y:3d} "
        for x in range(minX, maxX + 1):
            tid = tiles[y][x] & 0x1FF
            if tid in cliff_set:
                marker = "*"
            elif tid in RIVER_FOOT_TILES:
                marker = "R"
            else:
                marker = " "
            line += f"{tid:>4d}{marker}"
        out.append(line)
    return out


def find_path(stem: str) -> Path | None:
    for parent in (DATA_DIR, RUN_DIR):
        candidate = parent / f"{stem}.map"
        if candidate.exists():
            return candidate
    return None


def render_map(stem: str, only_cluster: int | None = None) -> int:
    path = find_path(stem)
    if path is None:
        print(f"{stem}: not found in Run/Data/Amiga or Run/")
        return 1

    world = ascf.load_map(path)
    if world is None:
        print(f"{stem}: load_map returned None (unsupported tileset?)")
        return 1

    clusters = ascf.find_cliff_clusters(world)
    print(f"=== {stem}.map ({path.relative_to(REPO)}) "
          f"biome={world['biome']} {world['width']}x{world['height']} "
          f"clusters={len(clusters)} ===")

    for index, cluster in enumerate(clusters):
        if only_cluster is not None and index != only_cluster:
            continue
        if cluster["count"] < 5:
            continue
        w = cluster["maxX"] - cluster["minX"] + 1
        h = cluster["maxY"] - cluster["minY"] + 1
        print(f"\n  cluster #{index} cells={cluster['count']} "
              f"bbox=({cluster['minX']},{cluster['minY']})-"
              f"({cluster['maxX']},{cluster['maxY']}) {w}x{h}")
        for line in render_cluster_tiles(world, cluster):
            print(line)

        # River-foot inventory inside the bbox.
        rf_inside: dict[int, int] = {}
        for x, y, _ in cluster["cells"]:
            tid = world["tiles"][y][x] & 0x1FF
            if tid in RIVER_FOOT_TILES:
                rf_inside[tid] = rf_inside.get(tid, 0) + 1
        # Also pick up rf tiles within the bbox even if they didn't 4-connect
        # into the cluster (because rf tiles aren't in CLIFF_TILES).
        rf_bbox: dict[int, int] = {}
        for y in range(cluster["minY"], cluster["maxY"] + 1):
            for x in range(cluster["minX"], cluster["maxX"] + 1):
                tid = world["tiles"][y][x] & 0x1FF
                if tid in RIVER_FOOT_TILES:
                    rf_bbox[tid] = rf_bbox.get(tid, 0) + 1
        if rf_bbox:
            inv = ", ".join(f"{t}×{c}" for t, c in sorted(rf_bbox.items()))
            print(f"    river-foot tiles inside bbox: {inv}")
        else:
            print("    river-foot tiles inside bbox: (none)")

    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--shipped", default="mapm14",
                        help="Shipped-map basename (default: mapm14)")
    parser.add_argument("--candidate", default="random",
                        help="Candidate-map basename (default: random)")
    parser.add_argument("--shipped-cluster", type=int, default=None,
                        help="Limit shipped output to this cluster index")
    parser.add_argument("--candidate-cluster", type=int, default=None,
                        help="Limit candidate output to this cluster index")
    args = parser.parse_args()

    rc1 = render_map(args.shipped, args.shipped_cluster)
    print()
    rc2 = render_map(args.candidate, args.candidate_cluster)
    return rc1 or rc2


if __name__ == "__main__":
    sys.exit(main())
