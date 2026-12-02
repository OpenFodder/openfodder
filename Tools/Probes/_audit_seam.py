"""Read placed tiles for seed 502015201 and check actual seam scoring at (1,37)."""

TILES_PATH = 'd:/Projects/openfodder/Run/icetiles_after_edgerule_502015201.txt'

with open(TILES_PATH, 'r', encoding='utf-8') as f:
    raw = f.read().splitlines()

# Skip header lines until "begin generated"
data_start = 0
for i, l in enumerate(raw):
    if l.strip() == 'begin generated':
        data_start = i + 1
        break

grid = []
for l in raw[data_start:]:
    s = l.strip()
    if not s:
        continue
    if s.startswith('end'):
        break
    parts = s.split(',')
    try:
        row = [int(p) for p in parts]
    except ValueError:
        continue
    grid.append(row)

print('Grid: ' + str(len(grid)) + ' rows x ' + str(len(grid[0])) + ' cols')
cells = [(1,37),(2,37),(3,37),(4,37),(5,37),(6,37),(14,47),(15,48),(16,48),(30,52),(31,51),(32,50),(33,49),(34,48)]
for (x,y) in cells:
    if y < len(grid) and x < len(grid[y]):
        n = grid[y-1][x] if y > 0 else None
        s = grid[y+1][x] if y+1 < len(grid) else None
        w = grid[y][x-1] if x > 0 else None
        e = grid[y][x+1] if x+1 < len(grid[y]) else None
        print('  (' + str(x).rjust(2) + ',' + str(y).rjust(2) + '): tile=' + str(grid[y][x]).rjust(4) + ' N=' + str(n).rjust(4) + ' S=' + str(s).rjust(4) + ' W=' + str(w).rjust(4) + ' E=' + str(e).rjust(4))
