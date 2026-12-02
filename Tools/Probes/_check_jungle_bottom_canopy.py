"""Detect orphan jungle canopy tiles (21..24) at y=H-1.

Used to recheck the audit-era artifact 'jungle_bottom_row_tree_canopy_clip'
under the post-wave-1 / wave-2 build.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Lib"))
from cf1_loader import load_map  # noqa: E402

CANOPY = {21, 22, 23, 24}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("map")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--window", type=int, default=7,
                    help="Edge size of the diagnostic tile window dumped per occurrence")
    ap.add_argument("--max-windows", type=int, default=1)
    args = ap.parse_args()

    p = Path(args.map)
    w = load_map(p)
    if w is None:
        print(f"ERROR: not a recognized .map file: {p}", file=sys.stderr)
        sys.exit(2)

    width, height = w["width"], w["height"]
    biome = w["biome"]
    prefix = w["prefix"]
    last_y = height - 1
    occurrences = []
    for x in range(width):
        tid = w["tiles"][last_y][x] & 0x1FF
        if tid in CANOPY:
            occurrences.append({"x": x, "y": last_y, "tile": tid})

    out = {
        "map": str(p),
        "biome": biome,
        "prefix": prefix,
        "width": width,
        "height": height,
        "lastRowY": last_y,
        "occurrences": occurrences,
        "occurrenceCount": len(occurrences),
        "windows": [],
    }

    half = args.window // 2
    for occ in occurrences[: args.max_windows]:
        cx, cy = occ["x"], occ["y"]
        rows = []
        for dy in range(-half, half + 1):
            ny = cy + dy
            row = []
            if 0 <= ny < height:
                for dx in range(-half, half + 1):
                    nx = cx + dx
                    if 0 <= nx < width:
                        row.append(w["tiles"][ny][nx] & 0x1FF)
                    else:
                        row.append(None)
            else:
                row = [None] * args.window
            rows.append(row)
        out["windows"].append({"centerX": cx, "centerY": cy, "rows": rows})

    if args.json:
        print(json.dumps(out, indent=2))
        return

    print(f"map={p.name} biome={biome} dims={width}x{height} lastRow={last_y}")
    print(f"orphan-canopy occurrences (last row): {len(occurrences)}")
    for occ in occurrences:
        print(f"  x={occ['x']:>3} y={occ['y']:>3} tile={occ['tile']}")
    if out["windows"]:
        print()
        print(f"first-occurrence {args.window}x{args.window} window:")
        for win in out["windows"]:
            print(f"  center=({win['centerX']},{win['centerY']})")
            for row in win["rows"]:
                cells = []
                for v in row:
                    if v is None:
                        cells.append("  ..")
                    else:
                        cells.append(f"{v:>4}")
                print("    " + " ".join(cells))


if __name__ == "__main__":
    main()
