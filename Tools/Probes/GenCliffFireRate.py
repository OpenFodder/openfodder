"""Cliff fire-rate audit for generated ice maps.

Scans a directory of generated mapm*.map files and reports:
- per-map cliff cluster count and total cliff cells
- across-batch fire rate (% of maps with at least one >=5-cell cluster)
- bbox-edge contact distribution (mirroring ShippedCliffBboxEdges.py)

Usage: python Tools/Probes/GenCliffFireRate.py <dir>
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO / "Tools" / "Lib"))

from cf1_loader import load_map, find_cliff_clusters  # noqa: E402


def main() -> None:
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else (REPO / "MapDumps" / "CliffAudit")
    if not target.is_dir():
        print(f"not a dir: {target}")
        sys.exit(2)

    maps = sorted(target.glob("*.map"))
    if not maps:
        print(f"no .map files in {target}")
        sys.exit(2)

    n_maps = 0
    n_with_cliff = 0
    total_clusters = 0
    total_cliff_cells = 0
    edge_count_dist: dict[int, int] = {}
    per_map = []

    for path in maps:
        world = load_map(path)
        if not world or world["prefix"] != "ice":
            continue
        n_maps += 1
        clusters = find_cliff_clusters(world)
        keepers = [c for c in clusters if c["count"] >= 5]
        cliff_cells = sum(c["count"] for c in keepers)
        if keepers:
            n_with_cliff += 1
        total_clusters += len(keepers)
        total_cliff_cells += cliff_cells
        for c in keepers:
            W, H = world["width"], world["height"]
            edges = 0
            if c["minX"] == 0: edges += 1
            if c["minY"] == 0: edges += 1
            if c["maxX"] == W - 1: edges += 1
            if c["maxY"] == H - 1: edges += 1
            edge_count_dist[edges] = edge_count_dist.get(edges, 0) + 1
        per_map.append((path.stem, len(keepers), cliff_cells))

    print(f"audit dir: {target}")
    print(f"maps: {n_maps}")
    print(f"with at least one cliff cluster (>=5 cells): {n_with_cliff} ({n_with_cliff/n_maps*100:.1f}%)")
    print(f"total clusters: {total_clusters}")
    print(f"total cliff cells: {total_cliff_cells}")
    print()
    if edge_count_dist:
        total_clusters_with_edges = sum(edge_count_dist.values())
        print("Cluster bbox-edge contact (matches shipped: 87.5% touch 2, 12.5% touch 3, 0.0% interior):")
        for k in sorted(edge_count_dist):
            v = edge_count_dist[k]
            print(f"  {v:>3}  touch {k} edges  ({v/total_clusters_with_edges*100:.1f}%)")
    print()
    print("Per-map breakdown (only those with >=1 cluster):")
    for stem, n, cells in per_map:
        if n > 0:
            print(f"  {stem:32}  clusters={n}  cells={cells}")


if __name__ == "__main__":
    main()
