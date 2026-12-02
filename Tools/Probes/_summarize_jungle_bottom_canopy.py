"""Summarize orphan jungle canopy at y=H-1 across a list of map paths."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Lib"))
from cf1_loader import load_map  # noqa: E402

CANOPY = {21, 22, 23, 24}


def main():
    paths = sys.argv[1:]
    rows = []
    counts = []
    for p in paths:
        w = load_map(Path(p))
        if w is None:
            print(f"skip(non-map)\t{p}")
            continue
        width, height = w["width"], w["height"]
        last_y = height - 1
        sample = []
        for x in range(width):
            tid = w["tiles"][last_y][x] & 0x1FF
            if tid in CANOPY:
                sample.append((x, tid))
        # First three coords
        sample_str = ",".join(f"({x},{last_y},t{t})" for x, t in sample[:3])
        rows.append({
            "map": Path(p).name,
            "dims": f"{width}x{height}",
            "lastY": last_y,
            "occ": len(sample),
            "sample": sample_str,
        })
        counts.append(len(sample))

    # Print table
    print(f"{'map':<42} {'dims':<8} {'lastY':>5} {'occ':>4}  sample")
    for r in rows:
        print(f"{r['map']:<42} {r['dims']:<8} {r['lastY']:>5} {r['occ']:>4}  {r['sample']}")

    if counts:
        sc = sorted(counts)
        median = sc[len(sc) // 2] if len(sc) % 2 == 1 else (sc[len(sc)//2 - 1] + sc[len(sc)//2]) / 2
        print()
        print(f"min={min(counts)} max={max(counts)} median={median} total_maps={len(counts)} maps_with_artifact={sum(1 for c in counts if c > 0)}")


if __name__ == "__main__":
    main()
