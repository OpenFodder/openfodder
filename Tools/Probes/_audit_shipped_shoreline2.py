"""Deeper drill on shipped shoreline audits.

Adds:
  - mapm10 region around the diagonal-step shore so we can see the geometry.
  - For each Rule-5 trigger cell, check whether it is a CLIFF tile in shipped
    data (which the renderer skips). Cliff tiles are listed in cf1_loader.
  - For each (~,#,#,~,~) hit, dump the 5x5 surround to make sense of it.
  - The diagonal-step pattern at (col, row..row+4) shape lookups across all
    five named maps: scan for any column that has 5 consecutive cells where
    the first is # and the last is . with a (~ or W) shoreline between, and
    where adjacent columns step left-or-right by one — i.e., diagonal-step
    runs. Count and dump examples.
"""

from __future__ import annotations

import glob
import re
import sys
from pathlib import Path

sys.path.insert(0, 'd:/Projects/openfodder/Tools/Lib')

from cf1_loader import load_map, CLIFF_TILES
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
    return '#'


def build_chars(world: dict, centers: dict[int, str]) -> list[list[str]]:
    grid = world['tiles']
    return [[tile_to_char(grid[y][x] & 0x1FF, centers) for x in range(world['width'])]
            for y in range(world['height'])]


def is_cliff(world: dict, x: int, y: int) -> bool:
    cliffs = CLIFF_TILES.get('ice', set())
    return (world['tiles'][y][x] & 0x1FF) in cliffs


def audit_rule5_with_cliff(world, chars):
    w, h = world['width'], world['height']
    fires = []
    cliff_blocked = 0
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            if chars[y][x] != '#':
                continue
            wet_like = 0
            bank_or_wet = False
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    if dx == 0 and dy == 0:
                        continue
                    nx, ny = x + dx, y + dy
                    if not (0 <= nx < w and 0 <= ny < h):
                        continue
                    nch = chars[ny][nx]
                    if nch == 'W' or nch == '~':
                        wet_like += 1
                        bank_or_wet = True
                    elif nch == '.':
                        wet_like += 1
            if bank_or_wet and wet_like >= 4:
                if is_cliff(world, x, y):
                    cliff_blocked += 1
                else:
                    fires.append((x, y, wet_like))
    return fires, cliff_blocked


def audit_tuple(chars, w, h):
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


def dump_region(chars, x0, y0, x1, y1, mark=None):
    rows = []
    for y in range(y0, y1 + 1):
        row = ''.join(chars[y][x0:x1 + 1])
        rows.append(f'  y={y:3}: {row}')
    return '\n'.join(rows)


def has_diagonal_step(chars, w, h, x, y):
    """Detect if cell (x,y) is on a diagonal-step shore.

    Definition: the cell is '~' (BANK/shallow), and within the 3x3 around
    (x,y) the bank/water boundary takes a diagonal step:
      - ground in NW, water/bank in SE quadrant, OR mirror across either axis.
    """
    if chars[y][x] != '~':
        return False
    # Look for a run of bank cells stepping by (1,1) or (-1,1)
    # Sample: if (x-1,y-1) is # and (x+1,y+1) is . it's a diag step shore
    nw = chars[y - 1][x - 1]
    se = chars[y + 1][x + 1]
    ne = chars[y - 1][x + 1]
    sw = chars[y + 1][x - 1]
    return (nw == '#' and se in '.~') or (ne == '#' and sw in '.~') or \
           (nw in '.~' and se == '#') or (ne in '.~' and sw == '#')


def find_diag_step_runs(chars, w, h, min_len=3):
    """Find vertical-ish runs of '~' that step horizontally by 1 per row.

    A run starts at any '~' cell and walks down: at each step the next bank
    must be at column +1, 0, or -1, and consecutive +1/-1 deltas constitute
    a 'diagonal step'. We look for runs of length >= min_len with at least
    one diagonal step.
    """
    runs = []
    visited = [[False] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            if visited[y][x] or chars[y][x] != '~':
                continue
            cells = [(x, y)]
            visited[y][x] = True
            cy, cx = y, x
            while cy + 1 < h:
                # find a '~' in row cy+1 within +-1 cols
                cand = None
                for dx in (0, 1, -1):
                    nx = cx + dx
                    if 0 <= nx < w and not visited[cy + 1][nx] and chars[cy + 1][nx] == '~':
                        cand = (nx, cy + 1)
                        break
                if cand is None:
                    break
                visited[cand[1]][cand[0]] = True
                cells.append(cand)
                cx, cy = cand
            if len(cells) >= min_len:
                steps = [cells[i][0] - cells[i - 1][0] for i in range(1, len(cells))]
                diag_steps = sum(1 for s in steps if s != 0)
                if diag_steps >= 1:
                    runs.append({'cells': cells, 'diag_steps': diag_steps,
                                 'len': len(cells)})
    return runs


def main():
    centers = load_atlas_centers()

    targets = ['mapm10', 'mapm9', 'mapm15', 'mapm21', 'mapm31']

    for name in targets:
        path = REPO / 'Run/Data/Amiga' / f'{name}.map'
        world = load_map(path)
        if not world or world['prefix'] != 'ice':
            print(f'{name}: not ice')
            continue
        chars = build_chars(world, centers)
        ww, hh = world['width'], world['height']
        print(f'=== {name} ({ww}x{hh}) ===')

        fires, cliff_skipped = audit_rule5_with_cliff(world, chars)
        tup = audit_tuple(chars, ww, hh)
        print(f'  Rule5 fires (non-cliff): {len(fires)}; cliff-skipped: {cliff_skipped}')
        if fires:
            print('  First 5 Rule5 cells (with surround):')
            for x, y, wl in fires[:5]:
                surround = []
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        nx, ny = x + dx, y + dy
                        if 0 <= nx < ww and 0 <= ny < hh:
                            surround.append(chars[ny][nx])
                        else:
                            surround.append('?')
                print(f'    ({x},{y}) wetLike={wl}  3x3=[{"".join(surround[:3])}|{"".join(surround[3:6])}|{"".join(surround[6:])}]')
        print(f'  (~,#,#,~,~) tuple cells: {len(tup)}')
        for x, y in tup:
            print(f'    ({x},{y}) surround:')
            print(dump_region(chars, max(0, x - 2), max(0, y - 2),
                              min(ww - 1, x + 2), min(hh - 1, y + 2)))

        runs = find_diag_step_runs(chars, ww, hh, min_len=3)
        print(f'  Diagonal-step shoreline runs (len>=3, >=1 diag step): {len(runs)}')
        runs.sort(key=lambda r: -r['diag_steps'])
        for r in runs[:3]:
            cells = r['cells']
            x0 = min(c[0] for c in cells); x1 = max(c[0] for c in cells)
            y0 = min(c[1] for c in cells); y1 = max(c[1] for c in cells)
            print(f'    run len={r["len"]} diag_steps={r["diag_steps"]} bbox=({x0},{y0})..({x1},{y1})')
            print(dump_region(chars, max(0, x0 - 2), max(0, y0 - 1),
                              min(ww - 1, x1 + 2), min(hh - 1, y1 + 1)))
        print()


if __name__ == '__main__':
    main()
