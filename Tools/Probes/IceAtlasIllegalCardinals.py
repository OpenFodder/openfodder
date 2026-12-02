"""Find atlas-illegal cardinal pairs (snow|shallow / snow|deep) in rendered
ice maps. Scans the ROW 0 (top edge), ROW H-1 (bottom edge), COL 0 (left
edge), COL W-1 (right edge), AND the full grid for any cardinal pair where
one cell is snow-class and the cardinal-adjacent cell is shallow-class.

Per [[atlas_legality_invariant]] memo: ice atlas has no `snow|shallow`
tile, so these pairs render as a hard pixel-row seam. They occur because
the renderer's CellChar producers (tree-apron, perimeter-cover, etc.) can
emit `#` cells adjacent to `~` cells without a wet-bridge between them.

Usage: python Tools/Probes/IceAtlasIllegalCardinals.py <dir-of-maps>
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO / "Tools" / "Lib"))

from cf1_loader import load_map  # noqa: E402
from tile_semantics import build_visual_classifier  # noqa: E402


def main() -> None:
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else (REPO / "MapDumps" / "CliffAuditHoistIce")
    if not target.is_dir():
        print(f"not a dir: {target}")
        sys.exit(2)

    cls = build_visual_classifier("ice", "sub0")
    # Atlas-illegal cardinal pairs:
    #   snow ⟂ deep      ('S' ⟂ 'W')
    #   snow ⟂ shallow   ('S' ⟂ 'e')
    # The wang chain is snow → ice → shallow → deep, so any direct
    # snow|shallow or snow|deep cardinal seam has no atlas tile.

    n_maps = 0
    n_perimeter_violations = 0
    n_interior_violations = 0
    per_map = []

    for path in sorted(target.glob("*.map")):
        world = load_map(path)
        if not world or world["prefix"] != "ice":
            continue
        n_maps += 1
        W, H = world["width"], world["height"]
        tiles = world["tiles"]
        perim_violations = []
        interior_violations = []
        for y in range(H):
            for x in range(W):
                tid = tiles[y][x] & 0x1FF
                # Look at the right neighbour and the down neighbour
                a = cls(tid)
                if x + 1 < W:
                    b = cls(tiles[y][x + 1] & 0x1FF)
                    if _is_illegal(a, b):
                        is_perim = (y == 0 or y == H - 1)
                        site = (x, y, "→", a, b, tid, tiles[y][x + 1] & 0x1FF)
                        if is_perim:
                            perim_violations.append(site)
                        else:
                            interior_violations.append(site)
                if y + 1 < H:
                    b = cls(tiles[y + 1][x] & 0x1FF)
                    if _is_illegal(a, b):
                        is_perim = (x == 0 or x == W - 1)
                        site = (x, y, "↓", a, b, tid, tiles[y + 1][x] & 0x1FF)
                        if is_perim:
                            perim_violations.append(site)
                        else:
                            interior_violations.append(site)
        n_perimeter_violations += len(perim_violations)
        n_interior_violations += len(interior_violations)
        per_map.append((path.stem, perim_violations, interior_violations))

    print(f"audit dir: {target}")
    print(f"maps scanned: {n_maps}")
    print(f"total perimeter violations (top/bottom row, left/right col): {n_perimeter_violations}")
    print(f"total interior violations: {n_interior_violations}")
    print()
    print("Per-map breakdown (only those with violations):")
    for stem, perim, interior in per_map:
        if not perim and not interior:
            continue
        print(f"  {stem}  perim={len(perim)} interior={len(interior)}")
        for x, y, dir_arrow, a, b, ta, tb in perim[:3]:
            print(f"    PERIM ({x},{y}){dir_arrow}  {a}({ta})|{b}({tb})")
        for x, y, dir_arrow, a, b, ta, tb in interior[:3]:
            print(f"    INTER ({x},{y}){dir_arrow}  {a}({ta})|{b}({tb})")


def _is_illegal(a: str, b: str) -> bool:
    # snow ⟂ shallow / shallow ⟂ snow / snow ⟂ deep / deep ⟂ snow
    if a == "snow" and b in ("shallow", "river"):
        return True
    if a in ("shallow", "river") and b == "snow":
        return True
    if a == "snow" and b in ("water", "deep"):
        return True
    if a in ("water", "deep") and b == "snow":
        return True
    return False


if __name__ == "__main__":
    main()
