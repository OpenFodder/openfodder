"""Print compact summary of the tile variety comparison."""
import json
import os
import sys
from pathlib import Path

ROOT = Path(r"d:/Projects/openfodder")
sys.path.insert(0, str(ROOT / "Tools" / "Analysis"))

import _tile_variety_compare as mod  # noqa: E402

shipped = [mod.analyze(p) for p in mod.SHIPPED]
gen = [mod.analyze(p) for p in mod.GEN]
ss = mod.summarize_group("shipped", shipped)
gs = mod.summarize_group("gen", gen)

print("=" * 60)
print("SHIPPED summary")
print(json.dumps(ss, indent=2, default=str))
print()
print("=" * 60)
print("GEN summary")
print(json.dumps(gs, indent=2, default=str))
print()
print("=" * 60)
print("Per-map distinct tile IDs:")
for r in shipped:
    name = os.path.basename(r["path"])
    print(" shipped %-22s distinct=%3d entropy=%.2f rare<=3=%3d w=%d h=%d total=%d sub=%s"
          % (name, r["distinct_tile_ids"], r["entropy_bits"], r["rare_tile_count_le3"],
             r["width"], r["height"], r["total_cells"], r["sub"]))
for r in gen:
    name = os.path.basename(r["path"])
    print(" gen     %-30s distinct=%3d entropy=%.2f rare<=3=%3d w=%d h=%d total=%d sub=%s"
          % (name, r["distinct_tile_ids"], r["entropy_bits"], r["rare_tile_count_le3"],
             r["width"], r["height"], r["total_cells"], r["sub"]))

# Tile ID set diffs
shipped_ids = set()
for r in shipped:
    for tid, n, _ in r["top20"]:
        shipped_ids.add(tid)
gen_ids = set()
for r in gen:
    for tid, n, _ in r["top20"]:
        gen_ids.add(tid)

# Get full tile-id sets (re-load)
shipped_full = set()
for r in shipped:
    from cf1_loader import load_map  # noqa: E402
    pass

# Use full counts
def all_ids(results):
    s = set()
    for r in results:
        # We need to re-load since results don't include full id list. Reload.
        pass
    return s

# Re-derive full id set from buckets count proxy by loading maps
sys.path.insert(0, str(ROOT / "Tools" / "Lib"))
from cf1_loader import load_map  # noqa: E402

def full_ids(paths):
    s = set()
    per = []
    for p in paths:
        w = load_map(Path(p))
        ids = set()
        for row in w["tiles"]:
            for t in row:
                ids.add(t & 0x1FF)
        s |= ids
        per.append((os.path.basename(str(p)), ids))
    return s, per

shipped_all, ship_per = full_ids(mod.SHIPPED)
gen_all, gen_per = full_ids(mod.GEN)

print()
print("Shipped union distinct tile IDs:", len(shipped_all))
print("Gen union distinct tile IDs    :", len(gen_all))
print("In SHIPPED only (not in any gen):", len(shipped_all - gen_all))
print("In GEN only     (not in shipped):", len(gen_all - shipped_all))
print()
ship_only = sorted(shipped_all - gen_all)
gen_only = sorted(gen_all - shipped_all)
print("Tiles ONLY in shipped:", ship_only)
print()
print("Tiles ONLY in gen:", gen_only)
