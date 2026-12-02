import sys, re, json
from pathlib import Path
from collections import Counter, deque

sys.path.insert(0, 'd:/Projects/openfodder/Tools/Lib')
from cf1_loader import load_map

atlas_text = Path('d:/Projects/openfodder/Run/Scripts/MapGen/Terrain/Smoothing/Data/IceTileEdges.js').read_text()

center_map = {}
pattern = re.compile(r'"(\d+)":\s*\{\s*center:\s*"(\w+)"')
for m in pattern.finditer(atlas_text):
    tid = int(m.group(1))
    cls = m.group(2)
    center_map[tid] = cls

print(f"Atlas tiles parsed: {len(center_map)}")
print(f"Sample classes: {set(center_map.values())}")

world = load_map(Path('d:/Projects/openfodder/Run/Data/Amiga/mapm36.map'))
print(f"Map: prefix={world['prefix']} biome={world['biome']} {world['width']}x{world['height']}")

W = world['width']
H = world['height']
tiles = world['tiles']

VALID = {'snow','ice','shallow','deep'}
grid = [[None]*W for _ in range(H)]
counts = {'snow':0, 'ice':0, 'shallow':0, 'deep':0, 'other':0}
for y in range(H):
    for x in range(W):
        tid = tiles[y][x] & 0x1FF
        cls = center_map.get(tid, 'other')
        if cls not in VALID:
            cls = 'other'
        grid[y][x] = cls
        counts[cls] += 1

print(f"Counts: {counts}")

def card_neighbors(x, y):
    out = []
    for dx, dy, dname in [(0,-1,'N'),(1,0,'E'),(0,1,'S'),(-1,0,'W')]:
        nx, ny = x+dx, y+dy
        if 0 <= nx < W and 0 <= ny < H:
            out.append((dname, grid[ny][nx]))
        else:
            out.append((dname, None))
    return out

shallow_with_snow_cardinal = 0
shallow_with_ice_and_deep = 0
patterns_counter = Counter()

for y in range(H):
    for x in range(W):
        if grid[y][x] != 'shallow':
            continue
        nbrs = card_neighbors(x, y)
        cls_set = {c for _,c in nbrs if c is not None}
        if 'snow' in cls_set:
            shallow_with_snow_cardinal += 1
            pat_parts = []
            for dname, c in nbrs:
                pat_parts.append(f"{dname}={c if c is not None else 'edge'}")
            patterns_counter[",".join(pat_parts)] += 1
        if 'ice' in cls_set and 'deep' in cls_set:
            shallow_with_ice_and_deep += 1

print(f"Shallow with snow cardinal: {shallow_with_snow_cardinal}")
print(f"Shallow with ice & deep cardinal: {shallow_with_ice_and_deep}")

def avg_thickness(target_cls, cap=5):
    total = 0
    n = 0
    for sy in range(H):
        for sx in range(W):
            if grid[sy][sx] != target_cls:
                continue
            n += 1
            visited = {(sx,sy):0}
            q = deque([(sx,sy,0)])
            found = None
            while q:
                x,y,d = q.popleft()
                if grid[y][x] != target_cls:
                    found = d
                    break
                if d >= cap:
                    continue
                for dx,dy in [(0,-1),(1,0),(0,1),(-1,0)]:
                    nx,ny = x+dx, y+dy
                    if 0 <= nx < W and 0 <= ny < H and (nx,ny) not in visited:
                        visited[(nx,ny)] = d+1
                        q.append((nx,ny,d+1))
            if found is None:
                found = cap
            total += found
    return total / n if n else 0.0

shallow_thickness_avg = avg_thickness('shallow', cap=5)
ice_thickness_avg = avg_thickness('ice', cap=5)
print(f"Shallow thickness avg: {shallow_thickness_avg}")
print(f"Ice thickness avg: {ice_thickness_avg}")

top5 = patterns_counter.most_common(5)
print("Top 5 snow-shallow patterns:")
for p,c in top5:
    print(f"  {c}: {p}")

result = {
    "name": "mapm36",
    "counts": counts,
    "shallow_with_snow_cardinal": shallow_with_snow_cardinal,
    "shallow_with_ice_and_deep": shallow_with_ice_and_deep,
    "shallow_thickness_avg": shallow_thickness_avg,
    "ice_thickness_avg": ice_thickness_avg,
    "top_snow_shallow_patterns": [{"pattern": p, "count": c} for p,c in top5],
}
print("FINAL:")
print(json.dumps(result, indent=2))
