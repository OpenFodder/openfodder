"""Reverse a shipped .map file into the Ice.js char-map alphabet.

Input:  Run/Data/Amiga/<map>.map  (16-bit BE tile IDs at 0x60)
Output: text file with one line per row, chars from {. # T ~ W +}.

Char classes mirror Ice.js Chars:
  T = tree (mined tree-tile family)
  . = water (deep)
  ~ = bank (shallow)
  W = wet/ice
  # = ground (snow / unknown)
  + = path (rare; not classified — left as ground)

For non-tree tiles we use the `primary` field from IceTileEdges.js,
which is the area-majority terrain class for each tile.
"""
from __future__ import annotations
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Lib"))
from cf1_loader import load_map, repo_root

TREE_TILES = {
    152, 153, 154, 155,
    170, 171, 172, 173, 174, 175,
    190, 191, 192, 193, 194, 195, 196, 197, 198, 199,
    210, 211, 212, 213, 214, 215, 216, 217, 218, 219,
    230, 231, 232, 233, 234, 235, 236, 237, 238, 239,
    251, 360, 380,
}

PRIMARY_TO_CHAR = {
    "snow":    "#",
    "deep":    ".",
    "shallow": "~",
    "ice":     "W",
}


def load_tile_primaries(edges_path: Path) -> dict[int, str]:
    """Parse IceTileEdges.js for `primary` field per tile id."""
    text = edges_path.read_text(encoding="utf-8")
    primaries: dict[int, str] = {}
    for m in re.finditer(r'"(\d+)":\s*\{[^{}]*?primary:\s*"(\w+)"', text):
        primaries[int(m.group(1))] = m.group(2)
    return primaries


def tile_to_char(tile_id: int, primaries: dict[int, str]) -> str:
    if tile_id in TREE_TILES:
        return "T"
    primary = primaries.get(tile_id)
    if primary is None:
        return "#"
    return PRIMARY_TO_CHAR.get(primary, "#")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("map_path", help="Path to a shipped .map file")
    parser.add_argument("--out", help="Output char-map path (default Run/<stem>.charmap.txt)")
    args = parser.parse_args()

    map_path = Path(args.map_path)
    if not map_path.is_absolute():
        map_path = repo_root() / map_path
    if not map_path.exists():
        sys.exit(f"map not found: {map_path}")

    edges_path = repo_root() / "Run/Scripts/MapGen/Terrain/Smoothing/Data/IceTileEdges.js"
    primaries = load_tile_primaries(edges_path)
    if not primaries:
        sys.exit(f"failed to parse primaries from {edges_path}")

    w = load_map(map_path)
    if not w:
        sys.exit(f"failed to load {map_path}")

    width, height = w["width"], w["height"]
    rows = []
    for y in range(height):
        row_chars = []
        for x in range(width):
            tid = w["tiles"][y][x] & 0x1FF
            row_chars.append(tile_to_char(tid, primaries))
        rows.append("".join(row_chars))

    out_path = Path(args.out) if args.out else (repo_root() / f"Run/{map_path.stem}.charmap.txt")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(f"# Char map reversed from {map_path.name}\n")
        f.write(f"# Size: {width}x{height}\n")
        f.write(f"# Chars: . water  # ground  + path  T tree  ~ bank  W wet\n")
        for r in rows:
            f.write(r + "\n")

    counts: dict[str, int] = {}
    for r in rows:
        for c in r:
            counts[c] = counts.get(c, 0) + 1
    print(f"wrote={out_path} {width}x{height} counts={counts}")


if __name__ == "__main__":
    main()
