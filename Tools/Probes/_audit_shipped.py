"""Scan shipped ice maps for cells with the same chars pattern as the cluster's
worst cell (1,37): self=shallow, N=ice, S=deep, W=shallow, E=shallow.

Use atlas tile-id -> center class mapping to classify each shipped tile.
"""

import re, sys
sys.path.insert(0, 'd:/Projects/openfodder/Tools/Lib')
from pathlib import Path
from cf1_loader import load_map

ATLAS = 'd:/Projects/openfodder/Run/Scripts/MapGen/Terrain/Smoothing/Data/IceTileEdges.js'
TILE_RE = re.compile(r'^\s*"(\d+)":\s*\{\s*center:\s*"(\w+)"')

tile_class = {}  # tile id -> 'snow','ice','shallow','deep'
with open(ATLAS, 'r', encoding='utf-8') as f:
    for line in f:
        m = TILE_RE.search(line)
        if m:
            tile_class[int(m.group(1))] = m.group(2)

print('Atlas tile classes loaded: ' + str(len(tile_class)))

# Ice maps: scan mapm*.map and select those whose prefix == 'ice'
import glob
maps = glob.glob('d:/Projects/openfodder/Run/Data/Amiga/mapm*.map')
ice_maps = []
for p in maps:
    w = load_map(Path(p))
    if w and w['prefix'] == 'ice':
        ice_maps.append((p, w))

print('Found ' + str(len(ice_maps)) + ' shipped ice maps')

# Pattern: (self=shallow, N=ice, S=deep, W=shallow, E=shallow)
# Search for any cell matching this pattern; report (map, x, y, tile, neighbours)
matches = 0
detail_count = 0
class_count = {'snow':0,'ice':0,'shallow':0,'deep':0,None:0}
shipped_tiles_at_pattern = {}  # tile_id -> list of (map, x, y)
for path, w in ice_maps:
    h = w['height']; ww = w['width']
    grid = w['tiles']
    for y in range(1, h-1):
        for x in range(1, ww-1):
            t = grid[y][x] & 0x1FF
            cls = tile_class.get(t)
            class_count[cls] = class_count.get(cls,0)+1
            if cls != 'shallow':
                continue
            tn = grid[y-1][x] & 0x1FF
            ts = grid[y+1][x] & 0x1FF
            tw = grid[y][x-1] & 0x1FF
            te = grid[y][x+1] & 0x1FF
            cn = tile_class.get(tn); cs = tile_class.get(ts)
            cwl = tile_class.get(tw); ce = tile_class.get(te)
            if cn == 'ice' and cs == 'deep' and cwl == 'shallow' and ce == 'shallow':
                matches += 1
                shipped_tiles_at_pattern.setdefault(t, []).append((Path(path).name, x, y, tn, ts, tw, te))
                if detail_count < 20:
                    print('  MATCH ' + Path(path).name + ' (' + str(x) + ',' + str(y) + '): tile=' + str(t) + ' N=' + str(tn) + '(ice) S=' + str(ts) + '(deep) W=' + str(tw) + '(shallow) E=' + str(te) + '(shallow)')
                    detail_count += 1

print()
print('Total shipped cells matching pattern (shallow center, N=ice, S=deep, W=shallow, E=shallow): ' + str(matches))
print('Total cells classified by atlas across all shipped ice maps:')
for k,v in class_count.items():
    print('  ' + str(k) + ': ' + str(v))
if shipped_tiles_at_pattern:
    print()
    print('Shipped tile IDs found at this pattern:')
    for tid, occ in sorted(shipped_tiles_at_pattern.items()):
        print('  tile ' + str(tid) + ' (atlas class=' + str(tile_class.get(tid)) + '): ' + str(len(occ)) + ' occurrences')

# Bonus: how often does a shallow-center sit between an N=ice and an S=deep at all?
print()
matches_relaxed = 0
for path, w in ice_maps:
    h = w['height']; ww = w['width']
    grid = w['tiles']
    for y in range(1, h-1):
        for x in range(1, ww-1):
            t = grid[y][x] & 0x1FF
            if tile_class.get(t) != 'shallow': continue
            tn = grid[y-1][x] & 0x1FF
            ts = grid[y+1][x] & 0x1FF
            cn = tile_class.get(tn); cs = tile_class.get(ts)
            if cn == 'ice' and cs == 'deep':
                matches_relaxed += 1
print('RELAXED pattern (shallow-center with N=ice and S=deep, any W/E): ' + str(matches_relaxed))

# What does shipped use for the N=ice S=deep stack? Does shipped ever have a
# shallow tile sandwiched between ice and deep?
print()
counts = {}  # (tile, n_class, s_class) -> count
for path, w in ice_maps:
    h = w['height']; ww = w['width']
    grid = w['tiles']
    for y in range(1, h-1):
        for x in range(1, ww-1):
            t = grid[y][x] & 0x1FF
            if tile_class.get(t) != 'shallow': continue
            tn = grid[y-1][x] & 0x1FF; ts = grid[y+1][x] & 0x1FF
            cn = tile_class.get(tn); cs = tile_class.get(ts)
            key = (cn, cs)
            counts[key] = counts.get(key, 0) + 1
print('Shallow-center N/S class distribution across shipped ice maps:')
for k, v in sorted(counts.items(), key=lambda kv: -kv[1])[:15]:
    print('  N=' + str(k[0]) + ', S=' + str(k[1]) + ': ' + str(v))
