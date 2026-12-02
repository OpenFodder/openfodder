"""Quantify the tradeoff of requiring a water-free margin around turret base spots.

For each turret (sprite type 84/85) on each generated ice map, simulate the
FindTurretBaseSpot ring search (Chebyshev radius 1..8 around the turret's tile)
under three margin policies and count how many turrets would FIND a valid base
spot within radius 8 vs FAIL (would be skipped / left baseless).

Base footprint: the 381->382 horizontal pair, i.e. two cells (cx,cy) and (cx+1,cy)
placed at a candidate cell discovered in the ring search.

Policies:
  P0  footprint cells standable only                       [current behaviour]
  P1  footprint + 4-orthogonal-neighbours of footprint water-free
  P2  footprint + all-8-neighbours of footprint water-free

Semantics (per task spec):
  standable  = center_feature NOT in {3,5,6,9,10,11}
  water      = center_feature in {5,6}

Map format:
  dims from .mapgen.json width/height (fallback 96x72)
  header offset = len(bytes) - W*H*2, big-endian words, tile = word & 0x1FF
  sprites: 10-byte records, type=word[4], X=word[2]+0x10, Y=word[3]; turret tile=(X//16,Y//16)
"""
import struct, sys, os, glob, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "Lib"))
import tile_semantics as ts

sem = ts.build_semantics("ice", "sub0")

WATER_FEATURES = {5, 6}
NON_STANDABLE_FEATURES = {3, 5, 6, 9, 10, 11}

MAX_RADIUS = 8
ORTHO = [(-1, 0), (1, 0), (0, -1), (0, 1)]
ALL8 = [(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if (dx, dy) != (0, 0)]


def dims_for(mapf):
    meta = os.path.splitext(mapf)[0] + ".mapgen.json"
    if os.path.exists(meta):
        try:
            m = json.load(open(meta, encoding="utf-8-sig"))

            def find(o, k):
                if isinstance(o, dict):
                    if k in o and isinstance(o[k], int):
                        return o[k]
                    for v in o.values():
                        r = find(v, k)
                        if r:
                            return r
                return None
            w = find(m, "width")
            h = find(m, "height")
            if w and h:
                return w, h
        except Exception:
            pass
    return 96, 72


def load(mapf):
    raw = open(mapf, "rb").read()
    W, H = dims_for(mapf)
    need = W * H * 2
    hdr = len(raw) - need
    if hdr < 0:
        return None, W, H
    words = struct.unpack(">%dH" % (W * H), raw[hdr:hdr + need])
    return words, W, H


def tileid(words, W, H, x, y):
    if 0 <= x < W and 0 <= y < H:
        return words[y * W + x] & 0x1FF
    return -1


def center_feat(words, W, H, x, y):
    t = tileid(words, W, H, x, y)
    if t < 0:
        return None
    h = sem.hit(t)
    return h.center_feature if h else None


def is_standable(words, W, H, x, y):
    if not (0 <= x < W and 0 <= y < H):
        return False
    f = center_feat(words, W, H, x, y)
    # Tiles with no HIT entry default to walkable in the engine helpers; treat
    # an unknown feature as standable (it is not in the non-standable set).
    return f not in NON_STANDABLE_FEATURES


def is_water(words, W, H, x, y):
    f = center_feat(words, W, H, x, y)
    return f in WATER_FEATURES


def load_sprites(sptf):
    raw = open(sptf, "rb").read()
    out = []
    for i in range(len(raw) // 10):
        w = struct.unpack(">5H", raw[i * 10:i * 10 + 10])
        out.append({"type": w[4], "px": w[2] + 0x10, "py": w[3]})
    return out


def footprint_cells(cx, cy):
    """Base pair: left cell (381) and right cell (382)."""
    return [(cx, cy), (cx + 1, cy)]


def margin_cells(cx, cy, policy):
    """Margin cells that must be water-free, by policy. Excludes footprint cells."""
    fp = set(footprint_cells(cx, cy))
    if policy == "P0":
        return []
    deltas = ORTHO if policy == "P1" else ALL8
    margin = set()
    for (fx, fy) in fp:
        for (dx, dy) in deltas:
            c = (fx + dx, fy + dy)
            if c not in fp:
                margin.add(c)
    return list(margin)


def spot_valid(words, W, H, cx, cy, policy):
    # Footprint must be standable for all policies.
    for (fx, fy) in footprint_cells(cx, cy):
        if not is_standable(words, W, H, fx, fy):
            return False
    # Margin must be water-free.
    for (mx, my) in margin_cells(cx, cy, policy):
        if is_water(words, W, H, mx, my):
            return False
    return True


def ring_cells(tx, ty, r):
    """Chebyshev ring at exact radius r around (tx,ty)."""
    cells = []
    for dx in range(-r, r + 1):
        for dy in range(-r, r + 1):
            if max(abs(dx), abs(dy)) == r:
                cells.append((tx + dx, ty + dy))
    return cells


def find_spot(words, W, H, tx, ty, policy):
    """Simulate FindTurretBaseSpot: search rings r=1..8 around turret tile.

    Returns the radius at which a valid base spot is found, or None on failure.
    """
    for r in range(1, MAX_RADIUS + 1):
        for (cx, cy) in ring_cells(tx, ty, r):
            if spot_valid(words, W, H, cx, cy, policy):
                return r
    return None


def analyse(mapf):
    words, W, H = load(mapf)
    if words is None:
        return None
    sptf = os.path.splitext(mapf)[0] + ".spt"
    if not os.path.exists(sptf):
        return None
    sprites = load_sprites(sptf)
    turrets = [(s["px"] // 16, s["py"] // 16) for s in sprites if s["type"] in (84, 85)]
    res = {"map": os.path.basename(mapf), "dims": (W, H), "turrets": len(turrets),
           "find": {"P0": 0, "P1": 0, "P2": 0}, "fail": {"P0": 0, "P1": 0, "P2": 0},
           "fail_cells": {"P0": [], "P1": [], "P2": []}}
    for (tx, ty) in turrets:
        for policy in ("P0", "P1", "P2"):
            r = find_spot(words, W, H, tx, ty, policy)
            if r is None:
                res["fail"][policy] += 1
                res["fail_cells"][policy].append((tx, ty))
            else:
                res["find"][policy] += 1
    return res


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) == 1 and os.path.isdir(args[0]):
        maps = sorted(glob.glob(os.path.join(args[0], "*.map")))
    else:
        maps = args

    tot_turrets = 0
    audited = 0
    find = {"P0": 0, "P1": 0, "P2": 0}
    fail = {"P0": 0, "P1": 0, "P2": 0}
    maps_with_fail = {"P0": set(), "P1": set(), "P2": set()}
    per_map = []

    for mapf in maps:
        r = analyse(mapf)
        if r is None:
            continue
        audited += 1
        tot_turrets += r["turrets"]
        per_map.append(r)
        for p in ("P0", "P1", "P2"):
            find[p] += r["find"][p]
            fail[p] += r["fail"][p]
            if r["fail"][p]:
                maps_with_fail[p].add(r["map"])

    print("Per-map turret base-spot search (ring r=1..8), failures per policy:")
    print("%-26s %3s | %7s %7s %7s" % ("map", "T", "P0fail", "P1fail", "P2fail"))
    for r in per_map:
        marker = ""
        if r["fail"]["P1"] > r["fail"]["P0"] or r["fail"]["P2"] > r["fail"]["P0"]:
            marker = "  <-- margin drops turrets"
        print("%-26s %3d | %7d %7d %7d%s" % (
            r["map"], r["turrets"], r["fail"]["P0"], r["fail"]["P1"], r["fail"]["P2"], marker))

    print("\n=== TOTALS across %d maps, %d turrets ===" % (audited, tot_turrets))
    print("%-4s %8s %8s %12s %14s" % ("pol", "FIND", "FAIL", "fail-rate", "maps-w/-fail"))
    for p in ("P0", "P1", "P2"):
        rate = (fail[p] / tot_turrets * 100.0) if tot_turrets else 0.0
        print("%-4s %8d %8d %11.1f%% %14d" % (p, find[p], fail[p], rate, len(maps_with_fail[p])))

    print("\nMarginal turrets lost vs current (P0):")
    print("  P1 (footprint + 4-ortho water-free): +%d failures  (%d -> %d)" % (
        fail["P1"] - fail["P0"], fail["P0"], fail["P1"]))
    print("  P2 (footprint + all-8 water-free):   +%d failures  (%d -> %d)" % (
        fail["P2"] - fail["P0"], fail["P0"], fail["P2"]))
