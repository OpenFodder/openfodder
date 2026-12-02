"""Test a proposed fix to scoreEdgeHint/scoreEdgeContext: shallow content
facing an ice hint should NOT be penalized (shipped art has shallow|ice
boundaries with plain shallow tiles).

Proposed: drop 'e' from soft for hint='I'; drop 'e' from water-count for hint='I'.
"""

import re

ATLAS = 'd:/Projects/openfodder/Run/Scripts/MapGen/Terrain/Smoothing/Data/IceTileEdges.js'
TILE_RE = re.compile(r'^\s*"(\d+)":\s*\{\s*center:\s*"(\w+)",\s*primary:\s*"(\w+)",\s*role:\s*"(\w+)",\s*contents:\s*\[([^\]]+)\],\s*edges:\s*\{\s*N:\s*"([^"]+)",\s*E:\s*"([^"]+)",\s*S:\s*"([^"]+)",\s*W:\s*"([^"]+)"\s*\},\s*terrainEdges:\s*\{\s*N:\s*"([^"]+)",\s*E:\s*"([^"]+)",\s*S:\s*"([^"]+)",\s*W:\s*"([^"]+)"')

tiles = {}
with open(ATLAS, 'r', encoding='utf-8') as f:
    for line in f:
        m = TILE_RE.search(line)
        if m:
            tid = int(m.group(1))
            tiles[tid] = {'center': m.group(2),
                          'terrainEdges': {'N': m.group(10), 'E': m.group(11), 'S': m.group(12), 'W': m.group(13)},
                          'edges': {'N': m.group(6), 'E': m.group(7), 'S': m.group(8), 'W': m.group(9)}}

def score_hint(edge, hint, fixed):
    if not hint: return 0
    disjoint = {'S':'We','I':'W','e':'S','W':'SI'}.get(hint, '')
    soft = ''
    if hint == 'e': soft = 'IW'
    elif hint == 'I' and not fixed: soft = 'e'  # FIX: drop 'e' from soft
    n = bad = sc = 0
    for c in edge:
        if c == hint: n += 1
        elif c in disjoint: bad += 1
        elif c in soft: sc += 1
    return n*4 - bad*8 - sc*10

def score_ctx(edge, hint, fixed):
    if not hint: return 0
    if hint == 'e':
        deep = sum(1 for c in edge if c=='W')
        ice = sum(1 for c in edge if c=='I')
        s = 0
        if deep > 3: s += (deep-3)*-80
        if ice > 4: s += (ice-4)*-80
        return s
    if hint == 'I':
        # FIX: don't count 'e' as water for ice hint
        if fixed:
            water = sum(1 for c in edge if c == 'W')
        else:
            water = sum(1 for c in edge if c in 'We')
        return (water-1)*-90 if water > 1 else 0
    if hint == 'S':
        water = sum(1 for c in edge if c in 'We')
        return (water-1)*-90 if water > 1 else 0
    if hint == 'W':
        land = sum(1 for c in edge if c in 'SI')
        return (land-3)*-80 if land > 3 else 0
    return 0

def score_struct(rec):
    cg = {'snow':'S','ice':'I','shallow':'e','deep':'W'}.get(rec['center'])
    if not cg: return 0
    s = 0
    for d in 'NESW':
        e = rec['terrainEdges'][d] or rec['edges'][d]
        for c in e:
            if c == cg: s += 1
    return -150 if s < 4 else 0

shallow_center = [83, 90, 95, 98, 111, 112, 114, 115, 130, 133, 134, 136, 149, 151, 156, 157, 178, 179]
hints = {'N':'I', 'E':'e', 'S':'W', 'W':'e'}

print('=== BEFORE FIX (current) ===')
print('  ID    score  | per-dir N E S W')
for tid in shallow_center:
    rec = tiles[tid]
    parts = {}
    for d in 'NESW':
        e = rec['terrainEdges'][d]
        parts[d] = score_hint(e, hints[d], False) + score_ctx(e, hints[d], False)
    total = sum(parts.values()) + score_struct(rec)
    print('  ' + str(tid).rjust(3) + ' ' + str(total).rjust(8) + '   ' + ' '.join(str(parts[d]).rjust(5) for d in 'NESW'))
print()
print('=== AFTER FIX (e is not soft/water for hint=I) ===')
print('  ID    score  | per-dir N E S W')
for tid in shallow_center:
    rec = tiles[tid]
    parts = {}
    for d in 'NESW':
        e = rec['terrainEdges'][d]
        parts[d] = score_hint(e, hints[d], True) + score_ctx(e, hints[d], True)
    total = sum(parts.values()) + score_struct(rec)
    print('  ' + str(tid).rjust(3) + ' ' + str(total).rjust(8) + '   ' + ' '.join(str(parts[d]).rjust(5) for d in 'NESW'))
