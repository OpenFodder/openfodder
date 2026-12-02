"""Analyze shipped ice map mapm10.map for diagonal-step shores.

Reads big-endian uint16 tiles from the .map body (after 0x60-byte header),
masks with 0x1FF to get tile id, classifies each cell using IceTileEdges.js
center class, then scans for diagonal stairs of (I, e, W).
"""
import os
import re
import struct
import json

ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), '..', '..'))
MAP_PATH = os.path.join(ROOT, 'Run', 'Data', 'Amiga', 'mapm10.map')
EDGES_JS = os.path.join(ROOT, 'Run', 'Scripts', 'MapGen', 'Terrain',
                        'Smoothing', 'Data', 'IceTileEdges.js')

GLYPH = {'snow': 'S', 'ice': 'I', 'shallow': 'e', 'deep': 'W',
         'other': '.'}


def parse_edges():
    centers = {}
    with open(EDGES_JS, 'r', encoding='utf-8') as f:
        text = f.read()
    # Match lines like: "100": { center: "deep",
    pattern = re.compile(r'"(\d+)"\s*:\s*\{[^}]*?\bcenter\s*:\s*"([^"]+)"')
    for m in pattern.finditer(text):
        centers[int(m.group(1))] = m.group(2)
    return centers


def main():
    with open(MAP_PATH, 'rb') as f:
        data = f.read()

    W = struct.unpack('>H', data[0x54:0x56])[0]
    H = struct.unpack('>H', data[0x56:0x58])[0]
    print(f'mapm10.map: W={W} H={H} size={len(data)}')
    body = data[0x60:]
    # tiles[y][x]
    tiles = [[0] * W for _ in range(H)]
    for y in range(H):
        for x in range(W):
            off = (y * W + x) * 2
            v = (body[off] << 8) | body[off + 1]
            tiles[y][x] = v & 0x1FF

    centers = parse_edges()
    print('Parsed centers for', len(centers), 'tile ids')

    def cls_at(x, y):
        if x < 0 or y < 0 or x >= W or y >= H:
            return None
        return centers.get(tiles[y][x], 'other')

    def gl_at(x, y):
        c = cls_at(x, y)
        if c is None:
            return ' '
        return GLYPH.get(c, '?')

    # Print whole map glyphs
    print('\n=== Glyph map (S=snow I=ice e=shallow W=deep .=other ?=unmapped tile id) ===')
    # Header
    print('     ' + ''.join(str((x // 10) % 10) if x % 10 == 0 else ' ' for x in range(W)))
    print('     ' + ''.join(str(x % 10) for x in range(W)))
    for y in range(H):
        line = ''.join(gl_at(x, y) for x in range(W))
        print(f'y={y:02d} {line}')

    # Find diagonal-step shores: scan all cells; for each direction, check
    # 5-cell walks where the sequence transitions I -> e -> W along the diagonal
    # Specifically: we want runs where consecutive diagonal cells contain a stair.
    # Approach: at each cell (x,y) with class I, check 4 diag directions; walk the
    # diagonal and collect class string. Look for a (I+, e+, W+) transition or
    # the literal I,e,W subsequence within 5 diagonal cells.
    DIRS = [('NE', +1, -1), ('NW', -1, -1), ('SE', +1, +1), ('SW', -1, +1)]
    found = []
    for y in range(H):
        for x in range(W):
            for name, dx, dy in DIRS:
                seq = []
                coords = []
                for k in range(5):
                    cx = x + dx * k
                    cy = y + dy * k
                    c = cls_at(cx, cy)
                    if c is None:
                        break
                    seq.append(c)
                    coords.append((cx, cy))
                if len(seq) < 5:
                    continue
                glyphs = ''.join(GLYPH.get(c, '?') for c in seq)
                # Need an I->e->W stair: at least one I, then e, then W in order
                has_I = 'I' in glyphs
                has_e = 'e' in glyphs
                has_W = 'W' in glyphs
                if not (has_I and has_e and has_W):
                    continue
                # Indices
                iI = glyphs.find('I')
                iE = glyphs.find('e', iI + 1) if iI >= 0 else -1
                iW = glyphs.find('W', iE + 1) if iE >= 0 else -1
                if iI < 0 or iE < 0 or iW < 0:
                    continue
                found.append({
                    'startX': x, 'startY': y, 'direction': name,
                    'glyphs5': glyphs, 'coords': coords,
                })

    print(f'\n=== Diagonal-step candidates (5-cell walk with I -> e -> W in order): {len(found)} ===')
    # Deduplicate: many overlapping windows; pick a few representative ones
    # Group by direction + bounding diagonal line, keep one per local cluster
    seen_keys = set()
    unique = []
    for f_ in found:
        key = (f_['direction'], f_['startX'] // 2, f_['startY'] // 2)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        unique.append(f_)
    print(f'Unique buckets: {len(unique)}')

    for f_ in unique[:20]:
        print(f"  start=({f_['startX']:2d},{f_['startY']:2d}) dir={f_['direction']} glyphs={f_['glyphs5']} coords={f_['coords']}")

    # Dump 5x5 windows centred on the middle cell of the first few candidates
    def dump5x5(cx, cy, label):
        print(f'\n--- 5x5 window centred ({cx},{cy})  [{label}] ---')
        rows = []
        for yy in range(cy - 2, cy + 3):
            row = ''
            for xx in range(cx - 2, cx + 3):
                row += gl_at(xx, yy)
            rows.append(row)
            print(f'  y={yy:2d}  {row}')
        return rows

    samples = []
    print('\n=== 5x5 windows for first 8 unique candidates ===')
    for f_ in unique[:8]:
        # middle cell of 5-cell walk
        coords = f_['coords']
        cx, cy = coords[2]
        rows = dump5x5(cx, cy, f"{f_['direction']} from ({f_['startX']},{f_['startY']}) glyphs={f_['glyphs5']}")
        samples.append({
            'startX': f_['startX'], 'startY': f_['startY'],
            'direction': f_['direction'], 'middle': (cx, cy),
            'rows': rows, 'glyphs5': f_['glyphs5'],
        })

    # Bank-width analysis: for each candidate, walk perpendicular to the
    # direction at the middle cell (the e cell, ideally) and measure thickness
    # of contiguous 'e' and how many 'W' tiles are interleaved into that band.
    print('\n=== Bank ribbon thickness analysis ===')
    bank_widths = []
    interleave_count = 0
    for f_ in unique[:30]:
        coords = f_['coords']
        glyphs5 = f_['glyphs5']
        # Find the index of first 'e' in the diagonal walk
        try:
            idxE = glyphs5.index('e')
        except ValueError:
            continue
        ex, ey = coords[idxE]
        # Perpendicular direction: rotate (dx,dy) 90 deg
        dirmap = {'NE': (+1, -1), 'NW': (-1, -1), 'SE': (+1, +1), 'SW': (-1, +1)}
        dx, dy = dirmap[f_['direction']]
        # perpendicular
        px, py = -dy, dx
        # Walk both ways from (ex,ey) collecting glyphs; count contiguous 'e'
        line = []
        for k in range(-4, 5):
            xx = ex + px * k
            yy = ey + py * k
            line.append(gl_at(xx, yy))
        # bank thickness: contiguous 'e' or 'W' band perpendicular to shore
        # Find contiguous water+shallow run that contains the centre (k=4 index)
        s = ''.join(line)
        # Centre index 4
        # Walk left from centre while glyph is e or W
        L = 4
        while L > 0 and s[L - 1] in 'eW':
            L -= 1
        R = 4
        while R < len(s) - 1 and s[R + 1] in 'eW':
            R += 1
        band = s[L:R + 1]
        e_count = band.count('e')
        w_count = band.count('W')
        # interleave = e and W alternate (W appears between two e segments)
        # detect 'eWe' or pattern with W not at the deep edge
        has_interleave = False
        # find runs
        if 'eWe' in band:
            has_interleave = True
        bank_widths.append({
            'startX': f_['startX'], 'startY': f_['startY'],
            'dir': f_['direction'], 'eCell': (ex, ey),
            'perp_line': s, 'band': band,
            'e_count': e_count, 'W_count': w_count, 'eWe': has_interleave,
        })
        if has_interleave:
            interleave_count += 1
        print(f"  start=({f_['startX']:2d},{f_['startY']:2d}) dir={f_['direction']} e@{(ex,ey)} perp='{s}' band='{band}' eCount={e_count} WCount={w_count} interleave={has_interleave}")

    # Summary stats: e-only-band widths (number of contiguous e cells perpendicular to shore)
    # measure e-only contiguous run containing the e cell
    e_only_widths = []
    for bw in bank_widths:
        s = bw['perp_line']
        L = 4
        while L > 0 and s[L - 1] == 'e':
            L -= 1
        R = 4
        while R < len(s) - 1 and s[R + 1] == 'e':
            R += 1
        # only count if centre is 'e'
        if s[4] == 'e':
            e_only_widths.append(R - L + 1)
    print(f'\nBank ribbon e-only contig widths (n={len(e_only_widths)}): '
          f'min={min(e_only_widths) if e_only_widths else None} '
          f'max={max(e_only_widths) if e_only_widths else None} '
          f'avg={sum(e_only_widths)/len(e_only_widths) if e_only_widths else None}')
    print(f'Interleave (eWe found in band): {interleave_count} of {len(bank_widths)}')

    # Output JSON with samples for downstream
    out = {
        'mapId': 'mapm10',
        'W': W, 'H': H,
        'unique_candidates': len(unique),
        'first_samples': samples,
        'bank_analysis': bank_widths[:30],
        'e_only_widths': e_only_widths,
        'interleave_count': interleave_count,
    }
    out_path = os.path.join(ROOT, 'Run', 'mapm10_diag_report.json')
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(out, f, indent=2)
    print(f'\nWrote {out_path}')


if __name__ == '__main__':
    main()
