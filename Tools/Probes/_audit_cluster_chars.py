"""For each cluster cell, dump the chars + the placed tile."""

import os, sys

def parse(path):
    with open(path, 'r', encoding='utf-8') as f:
        lines = [l.rstrip() for l in f.readlines()]
    grid = [l for l in lines if l and not l.startswith('# ')]
    return grid

charmap = parse('d:/Projects/openfodder/Run/icecharmap_502015201.txt')

# Read tile grid
TILES_PATH = 'd:/Projects/openfodder/Run/icetiles_after_edgerule_502015201.txt'
with open(TILES_PATH, 'r', encoding='utf-8') as f:
    raw = f.read().splitlines()
data_start = 0
for i, l in enumerate(raw):
    if l.strip() == 'begin generated':
        data_start = i+1
        break
tile_grid = []
for l in raw[data_start:]:
    s = l.strip()
    if not s or s.startswith('end'): break
    parts = s.split(',')
    try:
        tile_grid.append([int(p) for p in parts])
    except: continue

cells = [(1,37),(2,37),(3,37),(4,37),(5,37),(6,37),(14,47),(15,48),(16,48),(30,52),(31,51),(32,50),(33,49),(34,48)]

c2cls = {'~':'shallow','W':'ice','.':'deep','#':'snow','+':'snow','T':'snow'}

print('Cluster cell summary:')
for (x, y) in cells:
    self_c = charmap[y][x]
    n_c = charmap[y-1][x]
    s_c = charmap[y+1][x]
    w_c = charmap[y][x-1]
    e_c = charmap[y][x+1]
    tile = tile_grid[y][x]
    n_t = tile_grid[y-1][x]; s_t = tile_grid[y+1][x]; w_t = tile_grid[y][x-1]; e_t = tile_grid[y][x+1]
    print('  (' + str(x).rjust(2) + ',' + str(y).rjust(2) + ') chars=' + self_c + ' [N=' + n_c + ',S=' + s_c + ',W=' + w_c + ',E=' + e_c + '] tile=' + str(tile).rjust(3) + ' [N=' + str(n_t) + ',S=' + str(s_t) + ',W=' + str(w_t) + ',E=' + str(e_t) + ']')
    cls_self = c2cls.get(self_c, '?')
    cls_n = c2cls.get(n_c, '?'); cls_s = c2cls.get(s_c, '?'); cls_w = c2cls.get(w_c, '?'); cls_e = c2cls.get(e_c, '?')
    print('       classes: self=' + cls_self + ' N=' + cls_n + ' S=' + cls_s + ' W=' + cls_w + ' E=' + cls_e)
