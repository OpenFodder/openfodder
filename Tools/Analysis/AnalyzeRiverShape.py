"""Dump the water/river footprint of a CF1 .map for cliff routing design."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Lib"))
from cf1_loader import load_map, repo_root  # noqa: E402
ROOT = repo_root()

# Heuristic ice water tile range.
WATER = set(range(32, 50)) | {30, 31}

target = sys.argv[1] if len(sys.argv) > 1 else "Run/random.map"
path = ROOT / target if not Path(target).is_absolute() else Path(target)
world = load_map(path)
W, H = world["width"], world["height"]
tiles = world["tiles"]
print(f"map: {path.name}  {W}x{H}  prefix={world['prefix']}")

# Per-row water span: for each y, the min and max x where water exists
water_per_row = {}
for y in range(H):
    xs = [x for x in range(W) if (tiles[y][x] & 0x1FF) in WATER]
    if xs:
        water_per_row[y] = (min(xs), max(xs))

# Per-column water span
water_per_col = {}
for x in range(W):
    ys = [y for y in range(H) if (tiles[y][x] & 0x1FF) in WATER]
    if ys:
        water_per_col[x] = (min(ys), max(ys))

# For each Y, the longest contiguous water-free X-run (across the whole map).
print("\nY=row  | water-x-span | longest water-free run start..end (len)")
for y in range(H):
    span = water_per_row.get(y)
    runs = []
    run_start = None
    for x in range(W + 1):
        is_water = x < W and (tiles[y][x] & 0x1FF) in WATER
        if not is_water and run_start is None:
            run_start = x
        elif is_water and run_start is not None:
            runs.append((run_start, x - 1))
            run_start = None
    if run_start is not None and run_start < W:
        runs.append((run_start, W - 1))
    longest = max(runs, key=lambda r: r[1] - r[0]) if runs else None
    span_str = f"{span[0]:>3}-{span[1]:<3}" if span else "  none "
    long_str = f"{longest[0]:>3}-{longest[1]:<3} ({longest[1]-longest[0]+1:>3})" if longest else "n/a"
    print(f"  y={y:>3}  | {span_str}    | {long_str}")

# Visual ASCII map of water vs not.
print("\nWater layout (W = water, . = land):")
print("     " + "".join(str((x // 10) % 10) for x in range(W)))
print("     " + "".join(str(x % 10) for x in range(W)))
for y in range(H):
    row = f"y{y:>2} "
    for x in range(W):
        t = tiles[y][x] & 0x1FF
        if t in WATER:
            row += "W"
        else:
            row += "."
    print(row)
