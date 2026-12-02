"""Audit shipped ice maps for FixCharMap Rule 5 / (~,#,#,~,~) tuple /
WidenUnsupportedIceWaterSnowBands trigger conditions.

Maps shipped tile IDs to chars using IceTileEdges atlas:
  - center 'snow' / 'ice' -> '#' (GROUND)
  - center 'shallow'      -> '~' (BANK)
  - center 'deep'         -> '.' (WATER)
  - ICE_TREE_BODY_TILES   -> 'T' (TREE)
  - everything else (other / unknown) -> '#' as a safe default (these are
    almost entirely tree/cliff/structure art that the renderer treats as
    GROUND for Rule 5's neighbour scan; the wet category 'W' does not exist
    in shipped data — wet is a generator-only derived char).

Then runs three audits:
  A) Rule 5 (FixCharMap "Promote enclosed dry pockets to wet"):
        current=='#' (and not boundary, not cliff)
        AND any neighbour in {bank, wet} (so >= 1 bankOrWet)
        AND wetLike (water+bank+wet) >= 4 across 8 neighbours
     Shipped maps have no 'W' so wet=0 in the count. We report cells that
     would fire on shipped data.
  B) Cell tuple (center='~', N='#', S='#', W='~', E='~').
  C) WidenUnsupportedIceWaterSnowBands: scans wet ('W') cells with an
     opposite-direction aquatic neighbour. Since shipped maps have no 'W'
     cells, this pass cannot fire. We confirm this and report 'W'-cell
     counts.
"""

from __future__ import annotations

import glob
import re
import sys
from pathlib import Path

sys.path.insert(0, 'd:/Projects/openfodder/Tools/Lib')

from cf1_loader import load_map
from tile_semantics import ICE_TREE_BODY_TILES

REPO = Path('d:/Projects/openfodder')
ATLAS = REPO / 'Run/Scripts/MapGen/Terrain/Smoothing/Data/IceTileEdges.js'
TILE_RE = re.compile(r'"(\d+)":\s*\{\s*center:\s*"([^"]+)"')

CENTER_TO_CHAR = {
    'snow': '#',
    'ice': '#',
    'shallow': '~',
    'deep': '.',
}


def load_atlas_centers() -> dict[int, str]:
    text = ATLAS.read_text(encoding='utf-8')
    return {int(m.group(1)): m.group(2) for m in TILE_RE.finditer(text)}


def tile_to_char(tile_id: int, centers: dict[int, str]) -> str:
    if tile_id in ICE_TREE_BODY_TILES:
        return 'T'
    center = centers.get(tile_id)
    if center in CENTER_TO_CHAR:
        return CENTER_TO_CHAR[center]
    # Unknown / 'other' centers (cliff/structure art etc.) — render as '#'.
    # This matches what the renderer would produce for solid non-water cells.
    return '#'


def build_chars(world: dict, centers: dict[int, str]) -> list[list[str]]:
    grid = world['tiles']
    return [[tile_to_char(grid[y][x] & 0x1FF, centers) for x in range(world['width'])]
            for y in range(world['height'])]


def cells_around(chars, x, y, w, h):
    out = {}
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if dx == 0 and dy == 0:
                continue
            nx, ny = x + dx, y + dy
            if 0 <= nx < w and 0 <= ny < h:
                out[(dx, dy)] = chars[ny][nx]
            else:
                out[(dx, dy)] = '#'  # OOB defaults to GROUND in Rule 5
    return out


def audit_rule5(chars, w, h):
    """FixCharMap promotion-to-wet condition on shipped chars.

    Skips the boundary ring (the rule does too — '!=W-1, !=H-1' guard).
    'wetLike' counts neighbours that are wet, bank, or water. Shipped data
    has no wet ('W') chars, so it's bank+water in practice.
    'bankOrWet' is at least one neighbour that is wet OR bank.
    """
    fires = []
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            if chars[y][x] != '#':
                continue
            # NOTE: we DON'T have IsCliffCell info here; the renderer skips
            # cliff cells. The shipped data already has cliffs as solid '#'
            # via the unknown-tile fallback. We approximate by counting the
            # condition; the audit is a strict upper bound on shipped trigger
            # cells.
            wet_like = 0
            bank_or_wet = False
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    if dx == 0 and dy == 0:
                        continue
                    nx, ny = x + dx, y + dy
                    if not (0 <= nx < w and 0 <= ny < h):
                        continue  # rule explicitly skips OOB neighbours
                    nch = chars[ny][nx]
                    if nch == 'W' or nch == '~':
                        wet_like += 1
                        bank_or_wet = True
                    elif nch == '.':
                        wet_like += 1
            if bank_or_wet and wet_like >= 4:
                fires.append((x, y, wet_like))
    return fires


def audit_tuple(chars, w, h):
    """Cells where center='~' AND N='#' AND S='#' AND W='~' AND E='~'."""
    hits = []
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            if chars[y][x] != '~':
                continue
            cn = chars[y - 1][x]
            cs = chars[y + 1][x]
            cw = chars[y][x - 1]
            ce = chars[y][x + 1]
            if cn == '#' and cs == '#' and cw == '~' and ce == '~':
                hits.append((x, y))
    return hits


def audit_widen(chars, w, h):
    """WidenUnsupportedIceWaterSnowBands fires only on 'W' cells. Count them."""
    wet_count = 0
    for y in range(h):
        for x in range(w):
            if chars[y][x] == 'W':
                wet_count += 1
    return wet_count


def char_freq(chars):
    out = {}
    for row in chars:
        for ch in row:
            out[ch] = out.get(ch, 0) + 1
    return out


def dump_region(chars, x0, y0, x1, y1):
    rows = []
    for y in range(y0, y1 + 1):
        row = ''.join(chars[y][x0:x1 + 1])
        rows.append(f'  y={y}: {row}')
    return '\n'.join(rows)


def main():
    centers = load_atlas_centers()
    print(f'Atlas centers loaded: {len(centers)}')

    targets = ['mapm10', 'mapm9', 'mapm15', 'mapm21', 'mapm31']
    all_ice = sorted(glob.glob(str(REPO / 'Run/Data/Amiga/mapm*.map')))

    worlds = []
    for p in all_ice:
        w = load_map(Path(p))
        if not w or w['prefix'] != 'ice':
            continue
        worlds.append((Path(p).stem, w))

    print(f'Total shipped ice maps: {len(worlds)}')
    print()

    # Per-target deep dive
    for name in targets:
        match = next((wd for nm, wd in worlds if nm == name), None)
        if not match:
            print(f'{name}: NOT FOUND')
            continue
        chars = build_chars(match, centers)
        ww, hh = match['width'], match['height']
        print(f'=== {name} ({ww}x{hh}) ===')

        freq = char_freq(chars)
        print(f'  char freq: {freq}')

        if name == 'mapm10':
            # The reference diagonal-step shore at (33,42)..(33,46)
            print(f'  region (29..38, 38..48):')
            print(dump_region(chars, max(0, 29), max(0, 38),
                              min(ww - 1, 38), min(hh - 1, 48)))
            for cy in range(42, 47):
                if 0 <= cy < hh and 0 <= 33 < ww:
                    ch = chars[cy][33]
                    n = chars[cy - 1][33] if cy > 0 else '?'
                    s = chars[cy + 1][33] if cy < hh - 1 else '?'
                    w_ = chars[cy][32] if 33 > 0 else '?'
                    e = chars[cy][34] if 33 < ww - 1 else '?'
                    tile_id = match['tiles'][cy][33] & 0x1FF
                    cls = centers.get(tile_id, '?')
                    print(f'  (33,{cy}) tile={tile_id} ({cls}) -> char={ch}  N={n} S={s} W={w_} E={e}')

        # Audit A: Rule 5 fires
        fires = audit_rule5(chars, ww, hh)
        print(f'  Rule 5 fires (center #, bankOrWet, wetLike>=4): {len(fires)}')
        for x, y, wl in fires[:5]:
            print(f'    ({x},{y}) wetLike={wl}')

        # Audit B: tuple (~,#,#,~,~)
        tup = audit_tuple(chars, ww, hh)
        print(f'  (~,#,#,~,~) tuple cells: {len(tup)}')
        for x, y in tup[:5]:
            print(f'    ({x},{y})')

        # Audit C: wet-cell count (Widen requires wet to fire)
        wet_count = audit_widen(chars, ww, hh)
        print(f"  'W' (wet) cells (input to WidenUnsupportedIceWaterSnowBands): {wet_count}")

        print()

    # Aggregate across all 15 shipped ice maps
    print('=== AGGREGATE across all 15 shipped ice maps ===')
    total_fires = 0
    total_tup = 0
    total_wet = 0
    per_map_rows = []
    for name, w in worlds:
        chars = build_chars(w, centers)
        ww, hh = w['width'], w['height']
        f = audit_rule5(chars, ww, hh)
        t = audit_tuple(chars, ww, hh)
        wc = audit_widen(chars, ww, hh)
        per_map_rows.append((name, len(f), len(t), wc))
        total_fires += len(f)
        total_tup += len(t)
        total_wet += wc

    print(f"  {'map':<8}  {'rule5':>6}  {'tuple':>6}  {'wetW':>5}")
    for name, f, t, wc in per_map_rows:
        print(f'  {name:<8}  {f:>6}  {t:>6}  {wc:>5}')
    print(f'  TOTAL    {total_fires:>6}  {total_tup:>6}  {total_wet:>5}')

    # The point of audit C: shipped data has no 'W' cells, so
    # WidenUnsupportedIceWaterSnowBands cannot fire on shipped chars at all.
    print()
    print(f"Total 'W' (wet) cells across all 15 shipped ice maps: {total_wet}")
    print(f"  Widen pass scans only 'W' cells: it cannot fire on shipped-style geometry.")


if __name__ == '__main__':
    main()
