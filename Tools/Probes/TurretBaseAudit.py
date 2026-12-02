"""Audit turret bases + player-start proximity + 381/382 sources on a generated ice map.

For each map:
  - player starts (sprite type 1)
  - turrets (84/85): tile, has 381->382 base pair at its tile row? nearest player-start dist
  - all 381/382/395/396 cells: classified under-turret / stray; water-adjacency (engine center feature)
Reports problems:
  - TURRET_NO_BASE: a turret with no 381/382 base pair at its tile
  - TURRET_NEAR_START: a turret within 4 tiles of a player start
  - BASE_IN_WATER: a 381/382 cell whose own or 8-neighbour center feature is water (5/6)
  - STRAY_BASE: 381/382 pair with no turret on it
"""
import struct, sys, os, glob, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "Lib"))
import tile_semantics as ts

sem = ts.build_semantics("ice", "sub0")
WATER_FEATURES = {5, 6}

def dims_for(mapf, raw):
    meta = os.path.splitext(mapf)[0] + ".mapgen.json"
    if os.path.exists(meta):
        try:
            m = json.load(open(meta, encoding="utf-8-sig"))
            def find(o, k):
                if isinstance(o, dict):
                    if k in o and isinstance(o[k], int): return o[k]
                    for v in o.values():
                        r = find(v, k)
                        if r: return r
                return None
            w = find(m, "width"); h = find(m, "height")
            if w and h: return w, h
        except Exception:
            pass
    return 96, 72

def load(mapf):
    raw = open(mapf, "rb").read()
    W, H = dims_for(mapf, raw)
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
    h = sem.hit(t)
    return h.center_feature if h else None

def s16(v):
    return v - 0x10000 if v >= 0x8000 else v

def load_sprites(sptf):
    raw = open(sptf, "rb").read()
    out = []
    for i in range(len(raw) // 10):
        w = struct.unpack(">5H", raw[i*10:i*10+10])
        # stored X is signed (posX - 0x10); a base at tile x=0 underflows negative.
        px = s16(w[2]) + 0x10
        out.append({"type": w[4], "px": px, "py": s16(w[3])})
    return out

def context_start(mapf):
    """Authoritative player start tile from the .mapgen.json context dump."""
    meta = os.path.splitext(mapf)[0] + ".mapgen.json"
    if not os.path.exists(meta):
        return None
    try:
        m = json.load(open(meta, encoding="utf-8-sig"))
    except Exception:
        return None
    ctx = m.get("context", m)
    anchors = ctx.get("anchors") if isinstance(ctx, dict) else None
    if isinstance(anchors, dict):
        s = anchors.get("start")
        if isinstance(s, dict) and "x" in s and "y" in s:
            return (s["x"], s["y"])
    return None

def audit(mapf):
    words, W, H = load(mapf)
    if words is None:
        return None
    sptf = os.path.splitext(mapf)[0] + ".spt"
    if not os.path.exists(sptf):
        return None
    sprites = load_sprites(sptf)
    cstart = context_start(mapf)
    starts = [cstart] if cstart else []
    turrets = [(s["px"]//16, s["py"]//16) for s in sprites if s["type"] in (84, 85)]

    # 381->382 / 395->396 horizontal pairs
    cells381 = [(x, y) for y in range(H) for x in range(W) if tileid(words, W, H, x, y) == 381]
    cells382 = set((x, y) for y in range(H) for x in range(W) if tileid(words, W, H, x, y) == 382)
    pairs = [(x, y) for (x, y) in cells381 if (x+1, y) in cells382]

    turret_set = set(turrets)
    problems = []

    def nearest_start(tx, ty):
        if not starts:
            return 999
        return min(max(abs(tx-sx), abs(ty-sy)) for (sx, sy) in starts)

    for (tx, ty) in turrets:
        has_base = tileid(words, W, H, tx, ty) == 381 and tileid(words, W, H, tx+1, ty) == 382
        nd = nearest_start(tx, ty)
        if not has_base:
            problems.append(("TURRET_NO_BASE", tx, ty, "nearestStart=%d underTile=%d feat=%s" % (nd, tileid(words, W, H, tx, ty), center_feat(words, W, H, tx, ty))))
        if nd <= 4:
            problems.append(("TURRET_NEAR_START", tx, ty, "dist=%d hasBase=%s" % (nd, has_base)))

    # water-adjacency for every 381/382 cell
    for (x, y) in [c for c in cells381] + [c for c in cells382]:
        own = center_feat(words, W, H, x, y)
        watery = []
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                f = center_feat(words, W, H, x+dx, y+dy)
                if f in WATER_FEATURES:
                    watery.append((x+dx, y+dy, f))
        if own in WATER_FEATURES or watery:
            kind = "ownWater=%s" % own if own in WATER_FEATURES else "adjWater=%d" % len(watery)
            problems.append(("BASE_IN_WATER", x, y, "%s nbrs=%s" % (kind, watery[:3])))

    for (x, y) in pairs:
        if (x, y) not in turret_set:
            problems.append(("STRAY_BASE", x, y, "pair (no turret on left cell)"))
        if x < 1 or y < 1 or x >= W - 1 or y >= H - 1:
            problems.append(("BASE_ON_EDGE", x, y, "base at map edge (sprite X may underflow)"))

    for (tx, ty) in turrets:
        if tx < 0 or ty < 0 or tx >= W or ty >= H:
            problems.append(("TURRET_OOB", tx, ty, "turret sprite tile out of bounds"))

    return {
        "map": os.path.basename(mapf),
        "dims": (W, H),
        "starts": starts,
        "turrets": turrets,
        "pairs": pairs,
        "problems": problems,
    }

if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) == 1 and os.path.isdir(args[0]):
        maps = sorted(glob.glob(os.path.join(args[0], "*.map")))
    else:
        maps = args
    total_problems = 0
    audited = 0
    counts = {}
    for mapf in maps:
        r = audit(mapf)
        if r is None:
            continue
        audited += 1
        if r["problems"]:
            print(f"\n=== {r['map']}  dims={r['dims']} starts={r['starts']} turrets={len(r['turrets'])} pairs={len(r['pairs'])} ===")
            for p in r["problems"]:
                print(f"  {p[0]:18} ({p[1]},{p[2]}) {p[3]}")
                counts[p[0]] = counts.get(p[0], 0) + 1
            total_problems += len(r["problems"])
    print(f"\nTOTAL problems across {audited} maps: {total_problems}")
    for k in sorted(counts):
        print(f"  {k}: {counts[k]}")
