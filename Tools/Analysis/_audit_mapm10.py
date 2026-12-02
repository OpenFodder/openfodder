import json
import re
import sys
from pathlib import Path
from collections import deque, Counter

sys.path.insert(0, r"d:/Projects/openfodder/Tools/Lib")
from cf1_loader import load_map

ATLAS_PATH = Path(r"d:/Projects/openfodder/Run/Scripts/MapGen/Terrain/Smoothing/Data/IceTileEdges.js")
MAP_PATH = Path(r"d:/Projects/openfodder/Run/Data/Amiga/mapm10.map")

text = ATLAS_PATH.read_text()
# Extract tile entries: "id": { center: "X", ... }
center_by_id = {}
pat = re.compile(r'"(\d+)"\s*:\s*\{\s*center:\s*"(\w+)"')
for m in pat.finditer(text):
    center_by_id[int(m.group(1))] = m.group(2)

print(f"Atlas tiles parsed: {len(center_by_id)}")
print(f"Distinct center classes: {set(center_by_id.values())}")

world = load_map(MAP_PATH)
W = world["width"]
H = world["height"]
tiles = world["tiles"]
print(f"Map: {world['biome']} {W}x{H}")

# Build class grid
def classify(tid):
    c = center_by_id.get(tid)
    if c == "snow":
        return "snow"
    if c == "ice":
        return "ice"
    if c == "shallow":
        return "shallow"
    if c == "deep":
        return "deep"
    return "other"

grid = [[None]*W for _ in range(H)]
counts = Counter()
for y in range(H):
    for x in range(W):
        tid = tiles[y][x] & 0x1FF
        cls = classify(tid)
        grid[y][x] = cls
        counts[cls] += 1

print("counts:", counts)

# Cardinal neighbours
DIRS = [("N", 0, -1), ("E", 1, 0), ("S", 0, 1), ("W", -1, 0)]

def neighbours(x, y):
    res = {}
    for name, dx, dy in DIRS:
        nx, ny = x+dx, y+dy
        if 0 <= nx < W and 0 <= ny < H:
            res[name] = grid[ny][nx]
        else:
            res[name] = None
    return res

shallow_with_snow = 0
shallow_with_ice_and_deep = 0
patterns = Counter()

for y in range(H):
    for x in range(W):
        if grid[y][x] != "shallow":
            continue
        nb = neighbours(x, y)
        nb_classes = [v for v in nb.values() if v is not None]
        if "snow" in nb_classes:
            shallow_with_snow += 1
            key = f"N={nb['N']},E={nb['E']},S={nb['S']},W={nb['W']}"
            patterns[key] += 1
        if "ice" in nb_classes and "deep" in nb_classes:
            shallow_with_ice_and_deep += 1

print("shallow_with_snow_cardinal:", shallow_with_snow)
print("shallow_with_ice_and_deep:", shallow_with_ice_and_deep)

def avg_thickness(target_class, cap=5):
    # For each target cell, BFS to nearest non-target cardinal-only neighbour,
    # capped at radius cap.
    distances = []
    for y in range(H):
        for x in range(W):
            if grid[y][x] != target_class:
                continue
            # BFS from (x,y); a "non-target" cell is one with class != target_class
            # (including out-of-bounds which we treat as non-target via cap)
            visited = {(x,y): 0}
            q = deque([(x,y,0)])
            found = None
            while q:
                cx, cy, d = q.popleft()
                if d >= cap:
                    continue
                for _, dx, dy in DIRS:
                    nx, ny = cx+dx, cy+dy
                    if (nx,ny) in visited:
                        continue
                    if not (0 <= nx < W and 0 <= ny < H):
                        # out-of-bounds = non-target boundary
                        found = d+1
                        break
                    if grid[ny][nx] != target_class:
                        found = d+1
                        # stop here (non-target found)
                        if found is not None:
                            break
                    else:
                        visited[(nx,ny)] = d+1
                        q.append((nx,ny,d+1))
                if found is not None:
                    break
            if found is None:
                found = cap  # cap reached
            distances.append(found)
    if not distances:
        return 0.0
    return sum(distances)/len(distances)

shallow_thick = avg_thickness("shallow")
ice_thick = avg_thickness("ice")
print("shallow_thickness_avg:", shallow_thick)
print("ice_thickness_avg:", ice_thick)

top5 = patterns.most_common(5)
print("top patterns:")
for p,c in top5:
    print(" ", p, c)

result = {
    "name": "mapm10",
    "counts": {
        "snow": counts.get("snow",0),
        "ice": counts.get("ice",0),
        "shallow": counts.get("shallow",0),
        "deep": counts.get("deep",0),
        "other": counts.get("other",0),
    },
    "shallow_with_snow_cardinal": shallow_with_snow,
    "shallow_with_ice_and_deep": shallow_with_ice_and_deep,
    "shallow_thickness_avg": shallow_thick,
    "ice_thickness_avg": ice_thick,
    "top_snow_shallow_patterns": [{"pattern": p, "count": c} for p,c in top5],
}
print("---RESULT---")
print(json.dumps(result, indent=2))
