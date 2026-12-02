"""Check whether shipped jungle maps ever place tree-bottom tiles (21-24)
on the very last row, which would refute the "edge clipping" claim by
showing this is normal/expected.
"""
from __future__ import annotations
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Lib"))
from cf1_loader import load_map

TREE_BOTTOM_TILES = {21, 22, 23, 24}
TREE_TILES_BROAD = {1, 2, 3, 4, 5, 6, 21, 22, 23, 24, 25, 26, 41, 42, 43, 44, 61, 62, 63}

def scan(path: Path):
    try:
        w = load_map(path)
    except Exception as e:
        print(f"FAIL {path.name}: {e}")
        return
    width, height = w["width"], w["height"]
    biome = w.get("biome") or "?"
    tiles = w["tiles"]
    last_row = height - 1
    bottom_row_tree_bottom_count = sum(1 for x in range(width) if (tiles[last_row][x] & 0x1FF) in TREE_BOTTOM_TILES)
    bottom_row_any_tree = sum(1 for x in range(width) if (tiles[last_row][x] & 0x1FF) in TREE_TILES_BROAD)
    print(f"{path.name} {biome} {width}x{height} bottom_row_tree_bottom_tiles={bottom_row_tree_bottom_count} bottom_row_any_tree_tile={bottom_row_any_tree}")

def main():
    target = Path(sys.argv[1])
    if target.is_dir():
        for p in sorted(target.glob("*.map")):
            scan(p)
    else:
        scan(target)

if __name__ == "__main__":
    main()
