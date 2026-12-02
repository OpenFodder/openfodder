"""Analyse the second-row cliff foot-shadow tiles (224..227) in shipped
Amiga ice maps. Sister tool to AnalyzeIceFootShadow.py — same approach,
different tile set.
"""
from __future__ import annotations
import sys
from pathlib import Path
from collections import Counter, defaultdict

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Lib"))
from cf1_loader import load_map, repo_root

TARGET_SET = {224, 225, 226, 227}

def main():
    root = repo_root()
    rows = []
    for p in sorted((root / "Run/Data/Amiga").glob("mapm*.map")):
        w = load_map(p)
        if not w or w["prefix"] != "ice":
            continue
        tiles = w["tiles"]
        W = w["width"]; H = w["height"]
        for y in range(H):
            for x in range(W):
                t = tiles[y][x] & 0x1FF
                if t not in TARGET_SET:
                    continue
                def at(dx, dy):
                    nx, ny = x+dx, y+dy
                    if 0 <= nx < W and 0 <= ny < H:
                        return tiles[ny][nx] & 0x1FF
                    return None
                rows.append({
                    "map": p.name, "x": x, "y": y, "tile": t,
                    "above":  at(0, -1),
                    "above2": at(0, -2),
                    "above3": at(0, -3),
                    "above4": at(0, -4),
                    "above5": at(0, -5),
                    "left":   at(-1, 0),
                    "right":  at(1, 0),
                    "below":  at(0, 1),
                    "above_left":  at(-1, -1),
                    "above_right": at(1, -1),
                })

    print(f"Found {len(rows)} occurrences of {sorted(TARGET_SET)}.\n")
    if not rows:
        return

    # --- H1: tile directly above ---
    print("H1: tile directly above (1 row up)")
    h1 = defaultdict(Counter)
    for r in rows:
        h1[r["tile"]][r["above"]] += 1
    for t in sorted(h1):
        n = sum(h1[t].values())
        top = h1[t].most_common(8)
        print(f"  {t} (n={n}):  ", ", ".join(f"{a}x{c}" for a,c in top))
    print()

    # --- H1b: tile two rows above (often the foot-shadow 200..204 row) ---
    print("H1b: tile TWO rows above")
    h1b = defaultdict(Counter)
    for r in rows:
        h1b[r["tile"]][r["above2"]] += 1
    for t in sorted(h1b):
        n = sum(h1b[t].values())
        top = h1b[t].most_common(8)
        print(f"  {t} (n={n}):  ", ", ".join(f"{a}x{c}" for a,c in top))
    print()

    # --- H1c: 5 above (cliff body top row?) ---
    print("H1c: tile FIVE rows above (= cliff body top, if 224 is 2 below cliff bottom)")
    h1c = defaultdict(Counter)
    for r in rows:
        h1c[r["tile"]][r["above5"]] += 1
    for t in sorted(h1c):
        n = sum(h1c[t].values())
        top = h1c[t].most_common(6)
        print(f"  {t} (n={n}):  ", ", ".join(f"{a}x{c}" for a,c in top))
    print()

    # --- H2: left/right neighbours ---
    print("H2: left/right neighbours")
    hL = defaultdict(Counter)
    hR = defaultdict(Counter)
    for r in rows:
        hL[r["tile"]][r["left"]] += 1
        hR[r["tile"]][r["right"]] += 1
    for t in sorted(hL):
        n = sum(hL[t].values())
        top = hL[t].most_common(6)
        print(f"  {t} left  (n={n}):  ", ", ".join(f"{a}x{c}" for a,c in top))
    for t in sorted(hR):
        n = sum(hR[t].values())
        top = hR[t].most_common(6)
        print(f"  {t} right (n={n}):  ", ", ".join(f"{a}x{c}" for a,c in top))
    print()

    # --- H3: tile below ---
    print("H3: tile BELOW")
    h3 = defaultdict(Counter)
    for r in rows:
        h3[r["tile"]][r["below"]] += 1
    for t in sorted(h3):
        n = sum(h3[t].values())
        top = h3[t].most_common(6)
        print(f"  {t} below (n={n}):  ", ", ".join(f"{a}x{c}" for a,c in top))
    print()

    # --- vertical column profile: what's the full column above each 224-227? ---
    print("Vertical profiles (tile, above, above2, above3, above4, above5):")
    profile_counts = defaultdict(Counter)
    for r in rows:
        prof = (r["above"], r["above2"], r["above3"], r["above4"], r["above5"])
        profile_counts[r["tile"]][prof] += 1
    for t in sorted(profile_counts):
        print(f"  tile {t} (top-{sum(profile_counts[t].values())}):")
        for prof, c in profile_counts[t].most_common(8):
            print(f"    {c}x  above={prof[0]} above2={prof[1]} above3={prof[2]} above4={prof[3]} above5={prof[4]}")
    print()

    # --- Sample listing ---
    print("Sample first 30 occurrences:")
    for r in rows[:30]:
        print(f"  {r['map']} ({r['x']:2d},{r['y']:2d}) tile={r['tile']}  "
              f"above={r['above']} above2={r['above2']} above3={r['above3']} above4={r['above4']} above5={r['above5']} "
              f"L={r['left']} R={r['right']} below={r['below']}")

if __name__ == "__main__":
    main()
