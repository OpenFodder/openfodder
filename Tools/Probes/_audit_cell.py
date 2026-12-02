import os, sys

def parse(path):
    with open(path, 'r', encoding='utf-8') as f:
        lines = [l.rstrip() for l in f.readlines()]
    # Skip only the first 3 header lines (which start with "# Ice", "# Chars", "# Size")
    grid = []
    for l in lines:
        if l.startswith('# '):  # human header lines have a space after #
            continue
        if not l:
            continue
        grid.append(l)
    return grid

stages = ['pre_502015201', 'after_fix1_502015201', 'after_smooth_502015201', 'after_wobble_502015201', '502015201']
cluster_cells = [(1,37),(2,37),(3,37),(4,37),(5,37),(6,37),(14,47),(15,48),(16,48),(30,52),(31,51),(32,50),(33,49),(34,48)]

for stage in stages:
    path = 'd:/Projects/openfodder/Run/icecharmap_' + stage + '.txt'
    if not os.path.exists(path):
        print(stage + ': MISSING')
        continue
    grid = parse(path)
    h = len(grid)
    w = len(grid[0]) if grid else 0
    print('=== ' + stage + ' (' + str(w) + 'x' + str(h) + ') ===')
    print('  Cluster cells (self / N / S / W / E):')
    for (x,y) in cluster_cells:
        if y < h and x < w:
            cell = grid[y][x]
            n = grid[y-1][x] if y > 0 and x < len(grid[y-1]) else '?'
            s = grid[y+1][x] if y+1 < h and x < len(grid[y+1]) else '?'
            wch = grid[y][x-1] if x > 0 else '?'
            e = grid[y][x+1] if x+1 < len(grid[y]) else '?'
            print('    ('+str(x).rjust(2)+','+str(y).rjust(2)+') ' + repr(cell) + ' N=' + repr(n) + ' S=' + repr(s) + ' W=' + repr(wch) + ' E=' + repr(e))
    print()
