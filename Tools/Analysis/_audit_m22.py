"""One-off audit for mapm22.map snow|shallow / W~. patterns."""
import sys
from collections import Counter, deque
from pathlib import Path

sys.path.insert(0, 'd:/Projects/openfodder/Tools/Lib')
from cf1_loader import load_map

# byCenter from IceTileEdges.js
BY_CENTER = {
    'deep':    {86, 88, 97, 100, 101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 116, 117, 118, 119, 128, 132, 135, 137, 138, 139, 158, 159, 176, 177},
    'ice':     {2, 8, 10, 16, 18, 20, 21, 23, 25, 33, 34, 42, 44, 80, 81, 82, 84, 85, 87, 89, 91, 92, 93, 94, 96, 99, 113, 129, 131, 148, 150},
    'shallow': {83, 90, 95, 98, 111, 112, 114, 115, 130, 133, 134, 136, 149, 151, 156, 157, 178, 179},
    'snow':    {0, 1, 3, 4, 5, 6, 7, 9, 11, 12, 13, 14, 15, 17, 19, 22, 24, 43, 45, 62, 63},
}
TILE_TO_CLASS = {}
for cls, ids in BY_CENTER.items():
    for tid in ids:
        TILE_TO_CLASS[tid] = cls

def classify(tid):
    return TILE_TO_CLASS.get(tid & 0x1FF, 'other')

m = load_map(Path('d:/Projects/openfodder/Run/Data/Amiga/mapm22.map'))
W, H = m['width'], m['height']
tiles = m['tiles']

cls_grid = [[classify(tiles[y][x]) for x in range(W)] for y in range(H)]

counts = Counter()
for y in range(H):
    for x in range(W):
        counts[cls_grid[y][x]] += 1

# helper: 4-cardinal neighbours
def neighbours4(x, y):
    out = []
    for dx, dy, name in ((0, -1, 'N'), (1, 0, 'E'), (0, 1, 'S'), (-1, 0, 'W')):
        nx, ny = x + dx, y + dy
        if 0 <= nx < W and 0 <= ny < H:
            out.append((name, nx, ny, cls_grid[ny][nx]))
        else:
            out.append((name, nx, ny, None))
    return out

# 2. shallow with snow cardinal
shallow_with_snow = 0
# 3. shallow with both ice AND deep cardinals
shallow_ice_and_deep = 0
# 6. neighbourhood patterns for shallow-with-snow
patterns = Counter()

for y in range(H):
    for x in range(W):
        if cls_grid[y][x] != 'shallow':
            continue
        nbrs = neighbours4(x, y)
        nbr_classes = {n[3] for n in nbrs if n[3] is not None}
        if 'snow' in nbr_classes:
            shallow_with_snow += 1
            # Pattern: N/E/S/W
            pat = '/'.join(n[3] if n[3] is not None else 'edge' for n in nbrs)
            patterns[pat] += 1
        if 'ice' in nbr_classes and 'deep' in nbr_classes:
            shallow_ice_and_deep += 1

# 4 & 5. BFS thickness for shallow & ice bands. For each cell of class C,
# find BFS distance (cardinal-only) to nearest cell whose class != C. Cap at 5.
def avg_thickness(target_class, cap=5):
    distances = []
    for y in range(H):
        for x in range(W):
            if cls_grid[y][x] != target_class:
                continue
            # BFS
            seen = {(x, y)}
            q = deque([(x, y, 0)])
            found = None
            while q:
                cx, cy, d = q.popleft()
                if cls_grid[cy][cx] != target_class:
                    found = d
                    break
                if d >= cap:
                    found = cap
                    break
                for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0)):
                    nx, ny = cx + dx, cy + dy
                    if (nx, ny) in seen:
                        continue
                    if not (0 <= nx < W and 0 <= ny < H):
                        # treat OOB as non-target boundary (distance d+1)
                        if found is None:
                            found = d + 1
                        continue
                    seen.add((nx, ny))
                    q.append((nx, ny, d + 1))
                if found is not None:
                    break
            if found is None:
                found = cap
            distances.append(min(found, cap))
    if not distances:
        return 0.0
    return sum(distances) / len(distances)

shallow_thickness = avg_thickness('shallow', cap=5)
ice_thickness = avg_thickness('ice', cap=5)

top_patterns = patterns.most_common(5)

import json
result = {
    'name': 'mapm22',
    'counts': {k: counts.get(k, 0) for k in ('snow', 'ice', 'shallow', 'deep', 'other')},
    'shallow_with_snow_cardinal': shallow_with_snow,
    'shallow_with_ice_and_deep': shallow_ice_and_deep,
    'shallow_thickness_avg': round(shallow_thickness, 4),
    'ice_thickness_avg': round(ice_thickness, 4),
    'top_snow_shallow_patterns': [{'pattern': p, 'count': c} for p, c in top_patterns],
}
print(json.dumps(result, indent=2))
