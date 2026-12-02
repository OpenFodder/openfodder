import json, sys, glob, os, collections

files = sys.argv[1:]
agg = collections.defaultdict(lambda: {"total": 0, "count": 0, "max": 0})
file_totals = {}

for f in files:
    try:
        m = json.load(open(f, encoding="utf-8-sig"))
    except Exception as e:
        print("SKIP", f, e); continue
    def find(o, k):
        if isinstance(o, dict):
            if k in o: return o[k]
            for v in o.values():
                r = find(v, k)
                if r is not None: return r
        return None
    t = find(m, "timings")
    if not t:
        print("NO TIMINGS in", f); continue
    file_totals[f] = sum(e["ms"] for e in t)
    for e in t:
        a = agg[e["label"]]
        a["total"] += e["ms"]
        a["count"] += 1
        if e["ms"] > a["max"]: a["max"] = e["ms"]

print("\nFile totals:")
for f, t in file_totals.items():
    print(f"  {os.path.basename(f):40s}  {t:6d} ms")

# Sort by total descending
ranked = sorted(agg.items(), key=lambda kv: -kv[1]["total"])
grand = sum(v["total"] for _, v in agg.items())
print(f"\nAggregated across {len(file_totals)} runs (grand total {grand} ms):")
print(f"  {'label':45s}  {'total':>8s}  {'avg':>6s}  {'cnt':>4s}  {'max':>6s}  {'%':>5s}")
for label, v in ranked[:80]:
    avg = v["total"] / max(1, v["count"])
    pct = 100 * v["total"] / max(1, grand)
    print(f"  {label[:45]:45s}  {v['total']:8d}  {avg:6.1f}  {v['count']:4d}  {v['max']:6d}  {pct:5.1f}")
