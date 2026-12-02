"""Read shipped CF1 .map files, locate cliff tiles, and report their layout.

Goal: see how the original campaign maps actually shape cliffs — width of the
plateau face, vertical extent, neighbouring terrain — so the random-map cliff
placement constraints can be tuned to match real content rather than derived
from theory.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Lib"))
from cf1_loader import (  # noqa: E402
    CLIFF_TILES,
    PREFIX_TO_BIOME,
    find_cliff_clusters,
    load_map,
    repo_root,
)

REPO = repo_root()
DATA_DIR = REPO / "Run" / "Data" / "Amiga"


def render_cluster(cluster: dict, tiles: list[list[int]], cliff_set: set[int],
                   pad: int = 2) -> list[str]:
    minX = max(0, cluster["minX"] - pad)
    minY = max(0, cluster["minY"] - pad)
    maxX = min(len(tiles[0]) - 1, cluster["maxX"] + pad)
    maxY = min(len(tiles) - 1, cluster["maxY"] + pad)

    # Header showing column tens-digit / units-digit.
    header_tens = "      " + "".join(f"{(x // 10) % 10}" for x in range(minX, maxX + 1))
    header_unit = "      " + "".join(f"{x % 10}" for x in range(minX, maxX + 1))
    out = [header_tens, header_unit]
    for y in range(minY, maxY + 1):
        row = f"  y={y:3d} "
        for x in range(minX, maxX + 1):
            tid = tiles[y][x] & 0x1FF
            if tid in cliff_set:
                row += "C"
            elif tid == 0:
                row += "."
            else:
                row += "·"
        out.append(row)
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--maps", nargs="+",
                        default=["mapm2", "mapm4", "mapm10", "mapm14", "mapm20"],
                        help="Map basenames (no extension)")
    parser.add_argument("--render", action="store_true",
                        help="Print ASCII cluster maps")
    args = parser.parse_args()

    for basename in args.maps:
        path = DATA_DIR / f"{basename}.map"
        if not path.exists():
            print(f"{basename}: MISSING {path}")
            continue

        world = load_map(path)
        if world is None:
            print(f"{basename}: not a CF1 map / unsupported tileset")
            continue

        clusters = find_cliff_clusters(world)
        print(f"{basename}: biome={world['biome']} "
              f"size={world['width']}x{world['height']} "
              f"cliff_clusters={len(clusters)}")

        for index, cluster in enumerate(clusters):
            w = cluster["maxX"] - cluster["minX"] + 1
            h = cluster["maxY"] - cluster["minY"] + 1
            print(f"  #{index}: cells={cluster['count']} "
                  f"bbox=({cluster['minX']},{cluster['minY']})-"
                  f"({cluster['maxX']},{cluster['maxY']}) {w}x{h}")
            if args.render:
                cliff_set = CLIFF_TILES[world["prefix"]]
                for line in render_cluster(cluster, world["tiles"], cliff_set):
                    print(line)
                print()

    return 0


if __name__ == "__main__":
    sys.exit(main())
