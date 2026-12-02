"""Analyse the tile DIRECTLY ABOVE the cliff body top row (slots 120..127)
in shipped Amiga ice maps. Sister tool to AnalyzeIceFootShadow.py — same
approach, opposite end of the cliff.

Goal: figure out what tile the row above the cliff top should be, so the
PlateauCliffs tiler stops leaving plain snow there (or whatever the smoother
painted) and matches shipped fidelity.

Hypotheses:
  H1: the row above is decided by the cliff top tile slot (slot = id - 120).
  H2: the row above varies per column (Wang strip horizontally).
  H3: the row above is constant — a single shared "top edge" tile.
"""
from __future__ import annotations
import sys
from pathlib import Path
from collections import Counter, defaultdict

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Lib"))
from cf1_loader import load_map, repo_root

# Cliff body TOP row: slots 120..127 + caps 168, 169.
TOP_SET = set(range(120, 128)) | {168, 169}

def top_slot(tile: int) -> int | None:
    if 120 <= tile <= 127: return tile - 120
    if tile == 168: return 0  # leftCap aligned to slot 0
    if tile == 169: return 4  # rightCap aligned to slot 4 (matches foot-shadow analysis)
    return None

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
                if t not in TOP_SET:
                    continue
                # Only consider cells that are actually the cliff TOP row —
                # the row immediately below must be cliff body row 1
                # (140..147 or 188/189). Otherwise this 12x is a body
                # interior tile we don't care about.
                below = tiles[y+1][x] & 0x1FF if y+1 < H else None
                is_cliff_top = below is not None and (
                    140 <= below <= 147 or below in (188, 189)
                )
                if not is_cliff_top:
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
                    "left":   at(-1, 0),
                    "right":  at(1, 0),
                    "below":  below,
                })

    print(f"Found {len(rows)} cliff-top occurrences in shipped Amiga ice maps.\n")
    if not rows:
        return

    # --- H1: above tile vs top tile ---
    print("H1: tile DIRECTLY ABOVE vs cliff-top tile id")
    h1 = defaultdict(Counter)
    for r in rows:
        h1[r["tile"]][r["above"]] += 1
    for top in sorted(h1):
        n = sum(h1[top].values())
        common = h1[top].most_common(8)
        print(f"  top={top} (n={n}):  ", ", ".join(f"{a}x{c}" for a, c in common))
    print()

    # --- H1b: above tile vs top SLOT (slot = id - 120, caps mapped) ---
    print("H1b: tile directly above vs top SLOT")
    h1b = defaultdict(Counter)
    for r in rows:
        s = top_slot(r["tile"])
        if s is None: continue
        h1b[s][r["above"]] += 1
    for s in sorted(h1b):
        n = sum(h1b[s].values())
        common = h1b[s].most_common(8)
        print(f"  slot {s} (n={n}):  ", ", ".join(f"{a}x{c}" for a, c in common))
    print()

    # --- Global frequency of "above" tile (sanity) ---
    print("H3: global 'above' tile distribution (top-15)")
    g = Counter()
    for r in rows:
        g[r["above"]] += 1
    for a, c in g.most_common(15):
        print(f"  above={a}: {c}")
    print()

    # --- ABOVE2 / ABOVE3: confirm whether a multi-row top edge exists ---
    print("Above2 (2 rows above) top-10:")
    g2 = Counter()
    for r in rows:
        g2[r["above2"]] += 1
    for a, c in g2.most_common(10):
        print(f"  above2={a}: {c}")
    print()
    print("Above3 (3 rows above) top-10:")
    g3 = Counter()
    for r in rows:
        g3[r["above3"]] += 1
    for a, c in g3.most_common(10):
        print(f"  above3={a}: {c}")
    print()

    # --- Vertical profile per slot ---
    print("Vertical profile (above, above2, above3) per top slot, top-6 each:")
    profile = defaultdict(Counter)
    for r in rows:
        s = top_slot(r["tile"])
        if s is None: continue
        profile[s][(r["above"], r["above2"], r["above3"])] += 1
    for s in sorted(profile):
        print(f"  slot {s} (n={sum(profile[s].values())}):")
        for prof, c in profile[s].most_common(6):
            print(f"    {c}x  above={prof[0]} above2={prof[1]} above3={prof[2]}")
    print()

    # --- Sample listing ---
    print("Sample first 25 occurrences:")
    for r in rows[:25]:
        print(f"  {r['map']} ({r['x']:2d},{r['y']:2d}) top={r['tile']}  "
              f"above={r['above']} above2={r['above2']} above3={r['above3']} "
              f"L={r['left']} R={r['right']} below={r['below']}")

if __name__ == "__main__":
    main()
