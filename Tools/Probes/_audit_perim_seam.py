#!/usr/bin/env python3
"""Audit edge_disjoint_seam: perimeter rows where tile center class disagrees
with charmap class. Specifically the audit-era "shallow painted onto snow/water
charmap cells" pattern.

Detection (per the user's hint):
  Scan y=0, y=H-1, x=0, x=W-1 perimeter cells. For each cell, compare:
    - charmap glyph (. water, # ground/snow, ~ bank, T tree, + path, W wet)
    - tile id's IceTileEdges atlas "center" class (snow/ice/shallow/deep)
  Report cell as a seam if:
    - charmap is # (snow) but tile center is shallow OR deep
    - charmap is . (water) but tile center is shallow (i.e., the
      "shallow painted on water cell" inverse symptom)
  Trees, banks, paths, wet are excluded from the snow/water test.
"""
import os, re, json, struct, sys, collections

ROOT = 'd:/Projects/openfodder'
ATLAS_PATH = os.path.join(ROOT, 'Run', 'Scripts', 'MapGen', 'Terrain', 'Smoothing', 'Data', 'IceTileEdges.js')


def load_atlas():
    with open(ATLAS_PATH, 'r', encoding='utf-8') as f:
        txt = f.read()
    m = re.search(r'MapGen\.Terrain\.Smoothing\.IceTileEdges\s*=\s*(\{.*\});', txt, re.DOTALL)
    body = m.group(1)
    body = re.sub(r'(\{|,)\s*([A-Za-z_][A-Za-z0-9_]*)\s*:', r'\1 "\2":', body)
    return json.loads(body)


def load_map(path):
    with open(path, 'rb') as f:
        data = f.read()
    W = (data[0x54] << 8) | data[0x55]
    H = (data[0x56] << 8) | data[0x57]
    tiles = []
    off = 0x60
    for y in range(H):
        row = []
        for x in range(W):
            v = (data[off] << 8) | data[off+1]
            row.append(v)
            off += 2
        tiles.append(row)
    return tiles, W, H


def load_charmap(path):
    with open(path, 'r', encoding='utf-8') as f:
        lines = [ln.rstrip('\n') for ln in f.read().splitlines()]
    rows = [ln for ln in lines if not ln.startswith('#')]
    return rows


def perim_iter(W, H):
    seen = set()
    for x in range(W):
        for y in (0, H-1):
            if (x, y) not in seen:
                seen.add((x, y)); yield (x, y)
    for y in range(H):
        for x in (0, W-1):
            if (x, y) not in seen:
                seen.add((x, y)); yield (x, y)


def center_of(tid, atlas):
    rec = atlas['tiles'].get(str(tid))
    if not rec:
        return None
    return rec.get('center')


def scan(map_path, charmap_path, atlas):
    tiles, W, H = load_map(map_path)
    charmap = load_charmap(charmap_path)
    cmH = len(charmap)
    cmW = max(len(r) for r in charmap) if charmap else 0
    # Map dims should align with charmap dims
    findings = []  # (x, y, tid, center, charglyph, kind)
    for (x, y) in perim_iter(W, H):
        tid = tiles[y][x]
        center = center_of(tid, atlas)
        # Get the charmap glyph; if charmap shorter, pad as ' '
        if y < cmH and x < len(charmap[y]):
            ch = charmap[y][x]
        else:
            ch = ' '
        # The detection: snow charmap painted with shallow/deep tile,
        # or water charmap painted with shallow tile.
        kind = None
        if ch == '#' and center == 'shallow':
            kind = 'snow_char_with_shallow_tile'
        elif ch == '#' and center == 'deep':
            kind = 'snow_char_with_deep_tile'
        elif ch == '.' and center == 'shallow':
            kind = 'water_char_with_shallow_tile'
        if kind is not None:
            findings.append((x, y, tid, center, ch, kind))
    return tiles, W, H, findings


def window7(tiles, W, H, cx, cy):
    rows = []
    for dy in range(-3, 4):
        y = cy + dy
        cells = []
        for dx in range(-3, 4):
            x = cx + dx
            if 0 <= x < W and 0 <= y < H:
                cells.append(f"{tiles[y][x]:4d}")
            else:
                cells.append("  --")
        rows.append(" ".join(cells))
    return "\n".join(rows)


def main():
    seeds = [int(a) for a in sys.argv[1:]] or [832202380, 3156408432, 101, 202, 4242, 12345, 50, 1, 999, 12000]
    atlas = load_atlas()
    summary = {}
    for s in seeds:
        mp = os.path.join(ROOT, 'Run', f'audit_seed_{s}.map')
        cm = os.path.join(ROOT, 'Run', f'audit_seed_{s}.icecharmap.txt')
        if not os.path.exists(cm):
            # Fall back: look up selectedSeed in mapgen metadata, then fetch
            # the matching icecharmap_<selectedSeed>.txt from Run/.
            meta_path = os.path.join(ROOT, 'Run', f'audit_seed_{s}.mapgen.json')
            if os.path.exists(meta_path):
                try:
                    with open(meta_path, 'r', encoding='utf-8-sig') as f:
                        meta = json.load(f)
                    sel = meta.get('random', {}).get('selectedSeed')
                    if sel is not None:
                        cand = os.path.join(ROOT, 'Run', f'icecharmap_{sel}.txt')
                        if os.path.exists(cand):
                            cm = cand
                except Exception:
                    pass
        if not (os.path.exists(mp) and os.path.exists(cm)):
            print(f"seed={s}: MISSING (map={os.path.exists(mp)}, charmap={os.path.exists(cm)})")
            continue
        tiles, W, H, findings = scan(mp, cm, atlas)
        cnt = len(findings)
        kinds = collections.Counter(f[5] for f in findings)
        sample_coord = ""
        sample_window = ""
        if findings:
            x, y, tid, center, ch, kind = findings[0]
            sample_coord = f"x={x},y={y},tid={tid},center={center},char='{ch}',kind={kind}"
            sample_window = window7(tiles, W, H, x, y)
        print(f"seed={s} W={W} H={H} occurrences={cnt} kinds={dict(kinds)}")
        if findings:
            print(f"  sample: {sample_coord}")
            print(f"  7x7 window centered on sample (tile ids):")
            for ln in sample_window.split("\n"):
                print(f"    {ln}")
        summary[s] = {'W': W, 'H': H, 'occurrences': cnt, 'kinds': dict(kinds),
                      'sample_coord': sample_coord, 'first_findings': findings[:5]}
    out = os.path.join(ROOT, 'Run', '_perim_seam_audit.json')
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(summary, f, indent=2)
    print(f"\nWrote summary: {out}")


if __name__ == '__main__':
    main()
