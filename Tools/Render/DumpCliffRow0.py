"""Dump row-0 tile sequence of the cliff cluster with family labels."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Analysis"))
import AnalyzeShippedCliffs as A

target = sys.argv[1] if len(sys.argv) > 1 else "Run/random.map"
p = Path(target)
if not p.is_absolute():
    p = Path(__file__).resolve().parent.parent.parent / target
w = A.load_map(p)
clusters = A.find_cliff_clusters(w)
cluster = max(clusters, key=lambda c: c['count'])
col_top = {}
col_cells = {}
for x, y, t in cluster['cells']:
    col_cells.setdefault(x, {})[y] = t
    if x not in col_top or y < col_top[x]:
        col_top[x] = y
cols = sorted(col_top.keys())
fam = {120: 'v1', 121: 'v3', 122: 'v0', 123: 'v2', 124: 'sd',
       145: 'sa', 146: 'sb', 147: 'sc', 168: 'h0', 169: 'h1'}

print('x:    ' + ' '.join(f'{x:>3}' for x in cols))
print('topY: ' + ' '.join(f'{col_top[x]:>3}' for x in cols))
print('row0: ' + ' '.join(f'{col_cells[x].get(col_top[x], 0):>3}' for x in cols))
labels = []
for x in cols:
    t = col_cells[x].get(col_top[x], 0)
    labels.append(fam.get(t, '?'))
print('fam:  ' + ' '.join(f'{lbl:>3}' for lbl in labels))
