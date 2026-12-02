"""Compare tile variety/diversity between shipped CF1 ice maps and generated ice maps.

For each map: count distinct tile IDs (masked 0x1FF), Shannon entropy, top-20
tiles by frequency. Then aggregate per group.
"""
from __future__ import annotations

import json
import math
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(r"d:/Projects/openfodder")
sys.path.insert(0, str(ROOT / "Tools" / "Lib"))

from cf1_loader import load_map  # noqa: E402

# Decoration / micro-stamp tile ranges for ice biome (from sub1 atlas review).
# These are heuristic groups; we'll bin every tile and report which buckets each
# map populates.
ICE_DECOR_BUCKETS = {
    "snow_plain":            set(range(40, 60)),    # base snow ground variants
    "snow_micro_stamps":     set(range(60, 80)),    # tiny rocks / footprints / cracks
    "shore_water_edge":      set(range(80, 120)),   # snow/water transitions
    "cliff_face":            set(range(120, 230)),  # cliff art block from cf1_loader
    "river_decor":           set(range(230, 260)),  # river edge / pebble / ice flow
    "trees":                 set(range(260, 320)),  # ice tree blobs
    "buildings_outpost":     set(range(320, 380)),
    "turret_base_riverart":  {381, 382},            # ice turret base sits on these
    "skidoo_jumps":          set(range(385, 410)),
    "extra_decor":           set(range(410, 480)),
    "extra_high":            set(range(480, 512)),
}


def analyze(path: Path) -> dict:
    world = load_map(path)
    if world is None:
        return {"path": str(path), "error": "not a map"}
    tiles = world["tiles"]
    flat = [t & 0x1FF for row in tiles for t in row]
    counts = Counter(flat)
    total = sum(counts.values())
    distinct = len(counts)
    # Shannon entropy in bits
    H = 0.0
    for c in counts.values():
        p = c / total
        H -= p * math.log2(p)
    # Top 20
    top20 = counts.most_common(20)
    # Bucket coverage
    bucket_used = {}
    for name, ids in ICE_DECOR_BUCKETS.items():
        used = sum(1 for tid in counts if tid in ids)
        cells = sum(c for tid, c in counts.items() if tid in ids)
        bucket_used[name] = {"distinct": used, "cells": cells, "frac": cells / total}
    # Singletons / rare tiles (used <=3 cells) — proxy for micro-stamps
    rare = sum(1 for c in counts.values() if c <= 3)
    rare_cells = sum(c for c in counts.values() if c <= 3)
    return {
        "path": str(path),
        "biome": world["biome"],
        "sub": world["sub"],
        "width": world["width"],
        "height": world["height"],
        "total_cells": total,
        "distinct_tile_ids": distinct,
        "entropy_bits": round(H, 3),
        "rare_tile_count_le3": rare,
        "rare_tile_cells_le3": rare_cells,
        "top20": [(tid, n, round(n / total, 4)) for tid, n in top20],
        "buckets": bucket_used,
    }


SHIPPED = [
    ROOT / "Run/Data/Amiga/mapm10.map",
    ROOT / "Run/Data/Amiga/mapm11.map",
    ROOT / "Run/Data/Amiga/mapm15.map",
    ROOT / "Run/Data/Amiga/mapm21.map",
    ROOT / "Run/Data/Amiga/mapm33.map",
]
GEN = [
    ROOT / "MapDumps/RegressionGate/grammar_ice_101_r1.map",
    ROOT / "MapDumps/RegressionGate/grammar_ice_4242_r1.map",
    ROOT / "Run/prof_ice_11111.map",
    ROOT / "MapDumps/PerfProfile/ice_832202380.map",
    ROOT / "MapDumps/PerfProfile/ice_3156408432.map",
]


def summarize_group(label: str, results: list[dict]) -> dict:
    distincts = [r["distinct_tile_ids"] for r in results]
    entropies = [r["entropy_bits"] for r in results]
    rare = [r["rare_tile_count_le3"] for r in results]
    # Unioned bucket usage
    union_buckets = {}
    for name in ICE_DECOR_BUCKETS:
        avg_distinct = sum(r["buckets"][name]["distinct"] for r in results) / len(results)
        avg_frac = sum(r["buckets"][name]["frac"] for r in results) / len(results)
        union_buckets[name] = {"avg_distinct": round(avg_distinct, 1), "avg_cell_frac": round(avg_frac, 4)}
    # Tile freq merged
    merged = Counter()
    for r in results:
        for tid, n, _ in r["top20"]:
            merged[tid] += n
    return {
        "label": label,
        "n": len(results),
        "distinct_min": min(distincts),
        "distinct_max": max(distincts),
        "distinct_avg": round(sum(distincts) / len(distincts), 1),
        "entropy_avg": round(sum(entropies) / len(entropies), 3),
        "rare_avg": round(sum(rare) / len(rare), 1),
        "merged_top10": merged.most_common(10),
        "buckets_avg": union_buckets,
    }


def main():
    shipped = [analyze(p) for p in SHIPPED]
    gen = [analyze(p) for p in GEN]
    out = {
        "shipped": shipped,
        "gen": gen,
        "shipped_summary": summarize_group("shipped", shipped),
        "gen_summary": summarize_group("gen", gen),
    }
    print(json.dumps(out, indent=2, default=str))


if __name__ == "__main__":
    main()
