import json, sys
f = sys.argv[1] if len(sys.argv) > 1 else "Run/mapgen_context_3156408432.json"
m = json.load(open(f, encoding="utf-8-sig"))

def find(o, k):
    if isinstance(o, dict):
        if k in o: return o[k]
        for v in o.values():
            r = find(v, k)
            if r is not None: return r
    return None

t = find(m, "timings")
if not t:
    print("NO TIMINGS in dump (flag not set, or single attempt failed before dump)")
    sys.exit(1)
t2 = sorted(t, key=lambda e: -e["ms"])
tot = sum(e["ms"] for e in t)
print("per-stage timings (ms), descending:")
for e in t2:
    pct = 100 * e["ms"] / max(1, tot)
    print("  %-26s %6d ms  (%2.0f%%)" % (e["label"], e["ms"], pct))
print("  %-26s %6d ms" % ("TOTAL", tot))
