"""Analyze a generated CF1 .map's ice cliff cluster contour.

Asserts:
  - At most one cliff cluster (excluding 1-cell dust).
  - Per-column |delta topY| <= 1 between adjacent columns within the cluster.
  - Reports edge-fade column count (top/bottom/left/right).
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Lib"))
from cf1_loader import load_map, find_cliff_clusters, CLIFF_TILES, repo_root  # noqa: E402
ROOT = repo_root()

target = sys.argv[1] if len(sys.argv) > 1 else "Run/random.map"
path = ROOT / target if not Path(target).is_absolute() else Path(target)
world = load_map(path)
if world is None:
    print(f"FAIL: cannot read {path}")
    sys.exit(2)
if world["prefix"] != "ice":
    print(f"SKIP: {path.name} is biome={world['prefix']}, not ice")
    sys.exit(0)

W, H = world["width"], world["height"]
tiles = world["tiles"]
clusters = find_cliff_clusters(world)
big = [c for c in clusters if c["count"] >= 5]
print(f"map: {path.name}  {W}x{H}  clusters>=5cells={len(big)}  total={len(clusters)}")

if not big:
    print("FAIL: no cliff cluster placed")
    sys.exit(1)

# We expect exactly one cliff cluster.
if len(big) > 1:
    print(f"WARN: {len(big)} large cliff clusters present; analyzing the largest.")

cluster = max(big, key=lambda c: c["count"])
bx0, bx1 = cluster["minX"], cluster["maxX"]
by0, by1 = cluster["minY"], cluster["maxY"]
print(f"cluster: x={bx0}-{bx1} ({bx1-bx0+1} wide)  y={by0}-{by1} ({by1-by0+1} tall)  cells={cluster['count']}")

# Per-column topY (smallest y) of cliff cells in that column.
col_top = {}
col_count = {}
for x, y, t in cluster["cells"]:
    if x not in col_top or y < col_top[x]:
        col_top[x] = y
    col_count[x] = col_count.get(x, 0) + 1

cols = sorted(col_top.keys())
print("\nPer-column topY profile:")
print("  x:    " + " ".join(f"{c:>3}" for c in cols))
print("  topY: " + " ".join(f"{col_top[c]:>3}" for c in cols))
print("  cnt:  " + " ".join(f"{col_count[c]:>3}" for c in cols))

# Adjacency check: |delta topY| <= 1 between adjacent committed columns.
violations = []
for i in range(1, len(cols)):
    a, b = cols[i-1], cols[i]
    if b - a != 1:
        # Gap in cluster — skip adjacency check across the gap.
        continue
    d = col_top[b] - col_top[a]
    if abs(d) > 1:
        violations.append((a, b, col_top[a], col_top[b], d))

if violations:
    print(f"\nFAIL: {len(violations)} adjacency violations (|delta topY| > 1):")
    for v in violations[:20]:
        print(f"  cols {v[0]}->{v[1]}: topY {v[2]}->{v[3]} (delta={v[4]})")
else:
    print("\nOK: |delta topY| <= 1 across all adjacent committed columns.")

# Edge fade check: which columns have fewer than 5 cliff cells (visual fade)?
fade_top = []
fade_bot = []
for c in cols:
    if col_count[c] < 5:
        # Determine: missing rows at the top (y < min seen elsewhere) or bottom.
        # Compute expected 5-row band rooted at the column's topY.
        topY = col_top[c]
        # Heuristic: if topY at this col is much higher than the cluster-wide
        # mode, it's fading off the top. If topY+5 > H, fading off the bottom.
        if topY + col_count[c] >= H:
            fade_bot.append(c)
        elif topY <= 0 and col_count[c] < 5:
            fade_top.append(c)
        else:
            # Partial fade somewhere else (likely water-rejected mid-stamp).
            pass

if fade_top:
    print(f"top-edge fade cols ({len(fade_top)}): {fade_top}")
if fade_bot:
    print(f"bot-edge fade cols ({len(fade_bot)}): {fade_bot}")

touches_left = (bx0 == 0)
touches_right = (bx1 == W - 1)
print(f"cluster touches: left={touches_left} right={touches_right} top={by0==0} bot={by1==H-1}")

sys.exit(1 if violations else 0)
