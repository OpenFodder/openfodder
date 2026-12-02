"""Aggregate per-stage timings and retry costs across multiple seed dumps."""
import json, sys, os, re
from collections import defaultdict

def find(o, k):
    if isinstance(o, dict):
        if k in o: return o[k]
        for v in o.values():
            r = find(v, k)
            if r is not None: return r
    return None

def attempts(o):
    return find(o, "retry") or find(o, "attempts")

paths = sys.argv[1:]
if not paths:
    paths = []
    for f in os.listdir("Run"):
        if f.startswith("mapgen_context_") and f.endswith(".json"):
            paths.append(os.path.join("Run", f))

# Collapse identical labels into per-attempt sum + count
total_per_label = defaultdict(lambda: {"ms": 0, "count": 0})
seed_summary = []
all_attempts_summary = defaultdict(int)
all_reasons = defaultdict(int)
all_warnings = defaultdict(int)
total_attempts = 0
total_seeds = 0
total_first_pass = 0
total_validation_ms = 0
total_render_ms = 0
total_total_ms = 0

# Key timing stages we group
RENDER_KEYS = ("Render", "Render.Smoothing", "Live.FlushStructureTerrain",
                "Live.PlaceCampaignBuildings", "PostPlacementCover",
                "IceRender.CC", "IceRender.EdgeRule", "IceRender.Polish",
                "IceRender.Cache", "Decor", "Encounters", "Features",
                "Layout", "Connectivity", "Terrain", "TerrainIntent",
                "Grammar", "PreRenderRepair", "PreRenderTacticalRoute",
                "PostPlacementCover", "Render.GrassVariant",
                "Render.SoftHazardPolicy", "Live.")

VALIDATION_KEYS = ("Validate",)

for p in paths:
    try:
        m = json.load(open(p, encoding="utf-8-sig"))
    except Exception as e:
        print(f"SKIP {p}: {e}")
        continue
    t = find(m, "timings")
    retry = find(m, "retry")
    if not t:
        continue
    total_seeds += 1
    seed = find(m, "selectedSeed") or find(m, "seed") or "?"
    selected_attempt = find(m, "selectedAttempt")
    n_attempts = retry["totalAttempts"] if retry else 1
    total_attempts += n_attempts
    if n_attempts == 1:
        total_first_pass += 1

    seed_validate_ms = 0
    seed_render_ms = 0
    seed_total = 0
    for e in t:
        label = e["label"]
        ms = e["ms"]
        seed_total += ms
        total_per_label[label]["ms"] += ms
        total_per_label[label]["count"] += 1
        if label.startswith("Validate"):
            seed_validate_ms += ms

    total_validation_ms += seed_validate_ms
    total_total_ms += seed_total

    # Per-attempt
    if retry:
        for a in retry.get("attempts", []):
            ok = a.get("ok")
            fatal = a.get("fatal")
            elapsed = a.get("elapsedMs", 0)
            for r in (a.get("reasons") or []):
                all_reasons[r] += 1
            for w in (a.get("warnings") or []):
                all_warnings[w] += 1
            key = "ok" if ok else ("fatal" if fatal else "soft_fail")
            all_attempts_summary[key] += 1

    seed_summary.append({
        "seed": seed,
        "n_attempts": n_attempts,
        "selected_attempt": selected_attempt,
        "total_ms": seed_total,
        "validate_ms": seed_validate_ms,
        "score": retry["selectedScore"] if retry else None,
    })

print("="*70)
print(f"SEEDS PROCESSED: {total_seeds}")
print(f"TOTAL ATTEMPTS: {total_attempts}, mean attempts/seed: {total_attempts/max(1,total_seeds):.2f}")
print(f"FIRST-ATTEMPT WINS: {total_first_pass}/{total_seeds}")
print(f"AGGREGATE WORK: total_ms={total_total_ms} validate_ms={total_validation_ms} ({100*total_validation_ms/max(1,total_total_ms):.1f}%)")
print()
print(f"ATTEMPT OUTCOMES: {dict(all_attempts_summary)}")
print()
print("PER-SEED:")
for s in sorted(seed_summary, key=lambda x: -x["total_ms"]):
    print(f"  seed={s['seed']:>12} attempts={s['n_attempts']:>2} sel={s['selected_attempt']} total={s['total_ms']:>6}ms validate={s['validate_ms']:>5}ms score={s['score']}")

print()
print("TOP REASONS (failure causes across all attempts):")
for r, c in sorted(all_reasons.items(), key=lambda x: -x[1])[:30]:
    # truncate long reason strings
    short = r[:65]
    print(f"  {c:>3}x  {short}")

print()
print("TOP WARNINGS:")
for r, c in sorted(all_warnings.items(), key=lambda x: -x[1])[:15]:
    short = r[:65]
    print(f"  {c:>3}x  {short}")

print()
print("AGGREGATE TIMINGS (descending, total ms across all seeds):")
sorted_labels = sorted(total_per_label.items(), key=lambda kv: -kv[1]["ms"])
for label, info in sorted_labels[:50]:
    avg = info["ms"] / info["count"]
    pct = 100 * info["ms"] / max(1, total_total_ms)
    print(f"  {label:<48} total={info['ms']:>6}ms count={info['count']:>3} avg={avg:>6.0f}ms ({pct:>4.1f}%)")

# Validation only
print()
print("VALIDATION-ONLY BREAKDOWN:")
val_total = sum(v["ms"] for k, v in total_per_label.items() if k.startswith("Validate"))
for label, info in sorted_labels:
    if label.startswith("Validate"):
        avg = info["ms"] / info["count"]
        pct = 100 * info["ms"] / max(1, val_total)
        print(f"  {label:<48} total={info['ms']:>6}ms count={info['count']:>3} avg={avg:>6.0f}ms ({pct:>4.1f}%)")
print(f"  TOTAL VALIDATION: {val_total}ms")
