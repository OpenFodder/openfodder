import json, sys, os, glob, collections

paths = sorted(glob.glob("D:/Projects/openfodder/Run/mapgen_context_*.json"))
# only the freshly-written ones (ProfileTimings run)
paths = [p for p in paths if os.path.getmtime(p) > 1718200000 - 1000000]
import time
now = time.time()
paths = [p for p in paths if (now - os.path.getmtime(p)) < 600]
print(f"Aggregating {len(paths)} seeds:")
for p in paths: print(" ", os.path.basename(p))

agg = collections.Counter()
counts = collections.Counter()
totals = []

def find(o, k):
    if isinstance(o, dict):
        if k in o: return o[k]
        for v in o.values():
            r = find(v, k)
            if r is not None: return r
    return None

for p in paths:
    m = json.load(open(p, encoding="utf-8-sig"))
    t = find(m, "timings")
    if not t:
        print(f"  NO TIMINGS in {p}")
        continue
    seed_total = sum(e["ms"] for e in t)
    totals.append(seed_total)
    for e in t:
        agg[e["label"]] += e["ms"]
        counts[e["label"]] += 1

print(f"\nPer-seed totals (ms): {totals}")
print(f"Mean: {sum(totals)/max(1,len(totals)):.0f} ms")

print("\nAggregate top 40 labels (sum across seeds):")
print(f"  {'label':<48} {'sum_ms':>8} {'count':>5} {'avg':>6}")
for label, ms in agg.most_common(40):
    c = counts[label]
    avg = ms / max(1, c)
    print(f"  {label:<48} {ms:>8} {c:>5} {avg:>6.0f}")

# focus on edgerule subcategories
print("\nEdgeRule-related sums:")
edge_keys = [k for k in agg if "EdgeRule" in k or "EdgeMatch" in k or "Polish" in k]
for k in sorted(edge_keys, key=lambda x: -agg[x]):
    print(f"  {k:<48} {agg[k]:>8} ms  ({counts[k]} samples)")
