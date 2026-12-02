"""Enumerate shallow-center tiles and check feasibility of cell (1,37).

Hint glyphs (terrain class abbreviations):
  S = snow, I = ice, e = shallow, W = deep
Cell (1,37): self ~ (shallow), N=W (ice), S=. (deep), W=~ (shallow), E=~ (shallow)
So required terrain edges:
  candidate N edge wants 'I' (ice neighbour to north)
  candidate E edge wants 'e' (shallow neighbour to east)
  candidate S edge wants 'W' (deep neighbour to south)
  candidate W edge wants 'e' (shallow neighbour to west)
"""

import re

ATLAS = 'd:/Projects/openfodder/Run/Scripts/MapGen/Terrain/Smoothing/Data/IceTileEdges.js'

# Manually parse: each tile line "        \"<id>\": { ... },"
TILE_RE = re.compile(r'^\s*"(\d+)":\s*\{\s*center:\s*"(\w+)",\s*primary:\s*"(\w+)",\s*role:\s*"(\w+)",\s*contents:\s*\[([^\]]+)\],\s*edges:\s*\{\s*N:\s*"([^"]+)",\s*E:\s*"([^"]+)",\s*S:\s*"([^"]+)",\s*W:\s*"([^"]+)"\s*\},\s*terrainEdges:\s*\{\s*N:\s*"([^"]+)",\s*E:\s*"([^"]+)",\s*S:\s*"([^"]+)",\s*W:\s*"([^"]+)"')

tiles = {}
with open(ATLAS, 'r', encoding='utf-8') as f:
    for line in f:
        m = TILE_RE.search(line)
        if m:
            tid = int(m.group(1))
            tiles[tid] = {
                'center': m.group(2),
                'primary': m.group(3),
                'role': m.group(4),
                'contents': [c.strip().strip('"') for c in m.group(5).split(',')],
                'edges': {'N': m.group(6), 'E': m.group(7), 'S': m.group(8), 'W': m.group(9)},
                'terrainEdges': {'N': m.group(10), 'E': m.group(11), 'S': m.group(12), 'W': m.group(13)},
            }

print('Total tiles parsed: ' + str(len(tiles)))

# Glyph mapping
def glyph(cls):
    return {'snow':'S','ice':'I','shallow':'e','deep':'W'}.get(cls, '?')

def score_edge_hint(edge_str, hint):
    if not hint:
        return 0
    disjoint = ''
    if hint == 'S': disjoint = 'We'
    elif hint == 'I': disjoint = 'W'
    elif hint == 'e': disjoint = 'S'
    elif hint == 'W': disjoint = 'SI'
    soft = ''
    if hint == 'e': soft = 'IW'
    elif hint == 'I': soft = 'e'
    n = bad = soft_count = 0
    for c in edge_str:
        if c == hint: n += 1
        elif c in disjoint: bad += 1
        elif c in soft: soft_count += 1
    return n*4 - bad*8 - soft_count*10

def score_edge_context(edge_str, hint):
    if not hint: return 0
    if hint == 'e':
        deep = sum(1 for c in edge_str if c == 'W')
        ice = sum(1 for c in edge_str if c == 'I')
        s = 0
        if deep > 3: s += (deep-3) * -80
        if ice > 4: s += (ice-4) * -80
        return s
    if hint == 'I':
        water = sum(1 for c in edge_str if c in 'We')
        return (water-1) * -90 if water > 1 else 0
    if hint == 'S':
        water = sum(1 for c in edge_str if c in 'We')
        return (water-1) * -90 if water > 1 else 0
    if hint == 'W':
        land = sum(1 for c in edge_str if c in 'SI')
        return (land-3) * -80 if land > 3 else 0
    return 0

def score_structural_bias(rec):
    cg = glyph(rec['center'])
    if not cg: return 0
    structural = 0
    for d in 'NESW':
        e = rec['terrainEdges'][d] or rec['edges'][d]
        for c in e:
            if c == cg:
                structural += 1
    return -150 if structural < 4 else 0

# Required hints at cell (1,37) (terrain neighbour classes)
# N neighbour char is W -> ice;  E ~ -> shallow;  S . -> deep;  W ~ -> shallow.
# Each candidate edge gets matched against the corresponding hint glyph (no
# placed neighbour assumption: we approximate the no-neighbour branch which is
# scoreEdgeHint + scoreEdgeContext + structural).
hints = {'N':'I', 'E':'e', 'S':'W', 'W':'e'}

shallow_center = [83, 90, 95, 98, 111, 112, 114, 115, 130, 133, 134, 136, 149, 151, 156, 157, 178, 179]

print()
print('=== Shallow-center candidates at (1,37) — needs N:I, E:e, S:W, W:e ===')
print('(score = sum of scoreEdgeHint+scoreEdgeContext over 4 dirs + structuralBias)')
print()
print(' ID | role  | primary | contents             | terrainEdges (N/E/S/W)              |  hint scores N/E/S/W  | bias  |  TOTAL')
print('-' * 150)

scored = []
for tid in shallow_center:
    rec = tiles.get(tid)
    if not rec: continue
    edges_terrain = rec['terrainEdges']
    parts = {}
    for d in 'NESW':
        e = edges_terrain[d] or rec['edges'][d]
        parts[d] = (score_edge_hint(e, hints[d]), score_edge_context(e, hints[d]))
    bias = score_structural_bias(rec)
    total = sum(p[0]+p[1] for p in parts.values()) + bias
    contents_str = '|'.join(rec['contents'])
    scored.append((total, tid, rec, parts, bias))
    edge_summary = ' '.join(rec['terrainEdges'][d][:8] + '..' for d in 'NESW')

scored.sort(key=lambda t: -t[0])
for total, tid, rec, parts, bias in scored:
    contents_str = '|'.join(rec['contents'])
    edge_disp = ' / '.join(rec['terrainEdges'][d][:6]+'..' for d in 'NESW')
    score_disp = ' '.join(str(parts[d][0]+parts[d][1]).rjust(4) for d in 'NESW')
    print(' ' + str(tid).rjust(3) + ' | ' + rec['role'].ljust(7) + '| ' + rec['primary'].ljust(7) + ' | ' + contents_str.ljust(20) + ' | ' + edge_disp.ljust(35) + ' | ' + score_disp + ' | ' + str(bias).rjust(5) + ' | ' + str(total))

print()
print('=== BEST per-direction match (the matcher picks one tile, but if it could pick PER-EDGE optimums, what would they be?) ===')
for d, hint in hints.items():
    best = None
    for tid in shallow_center:
        rec = tiles.get(tid)
        e = rec['terrainEdges'][d] or rec['edges'][d]
        s = score_edge_hint(e, hint) + score_edge_context(e, hint)
        if best is None or s > best[0]:
            best = (s, tid, e)
    print('  ' + d + ' (need ' + hint + '): best tile ' + str(best[1]) + ' edge=' + best[2] + ' score=' + str(best[0]))
print()

# Also check: does ANY tile (any center) pair waves (e/W) on BOTH N/S and W/E perpendiculars?
# i.e., a tile with hint-style N=ice, S=deep, W=shallow, E=shallow - the geometry of (1,37)
print('=== ALL tiles (any center) ranked for (1,37) constraint ===')
print('Top 10:')
all_scored = []
for tid, rec in tiles.items():
    parts = {}
    for d in 'NESW':
        e = rec['terrainEdges'][d] or rec['edges'][d]
        parts[d] = (score_edge_hint(e, hints[d]), score_edge_context(e, hints[d]))
    bias = score_structural_bias(rec)
    total = sum(p[0]+p[1] for p in parts.values()) + bias
    all_scored.append((total, tid, rec, parts, bias))
all_scored.sort(key=lambda t: -t[0])
for total, tid, rec, parts, bias in all_scored[:15]:
    contents_str = '|'.join(rec['contents'])
    edge_disp = ' / '.join(rec['terrainEdges'][d][:8]+'..' for d in 'NESW')
    print('  tile ' + str(tid).rjust(3) + ' center=' + rec['center'].ljust(7) + ' total=' + str(round(total,1)).rjust(7) + ' edges N/E/S/W=' + edge_disp + ' contents=' + contents_str)
