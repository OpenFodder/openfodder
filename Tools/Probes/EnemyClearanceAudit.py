"""Audit: ground actors on tree-art tiles, and turrets boxed in by solids.

Flags:
  ON_TREE_ART   : enemy/turret on an ice tree-art tile (visual tree)
  TURRET_BOXED  : turret with > MAX_TURRET_SOLID (3) solid 8-neighbours (self-fire)
"""
import struct, sys, os, glob, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "Lib"))
import tile_semantics as ts

sem = ts.build_semantics("ice", "sub0")
MAX_TURRET_SOLID = 3
GROUND = {5, 36, 84, 85}
TURRETS = {84, 85}

def s16(v): return v - 0x10000 if v >= 0x8000 else v
def find(o, k):
    if isinstance(o, dict):
        if k in o and isinstance(o[k], int): return o[k]
        for v in o.values():
            r = find(v, k)
            if r: return r
    return None
def isTreeArt(t):
    t &= 0x1FF
    return (152 <= t <= 155) or (170 <= t <= 175) or (190 <= t <= 199) or \
           (210 <= t <= 219) or (230 <= t <= 239) or t in (251, 360, 380)

def load(mapf):
    raw = open(mapf, "rb").read(); meta = mapf.replace(".map", ".mapgen.json")
    W, H = 96, 72
    if os.path.exists(meta):
        try:
            m = json.load(open(meta, encoding="utf-8-sig"))
            w = find(m, "width"); h = find(m, "height")
            if w and h: W, H = w, h
        except Exception: pass
    need = W*H*2; hdr = len(raw)-need
    if hdr < 0: return None
    return {"words": struct.unpack(">%dH"%(W*H), raw[hdr:hdr+need]), "W": W, "H": H}

def tid(d, x, y):
    W,H=d["W"],d["H"]
    return d["words"][y*W+x]&0x1FF if 0<=x<W and 0<=y<H else -1
def feat(d, x, y):
    h = sem.hit(tid(d, x, y)); return h.center_feature if h else None

def audit(mapf):
    d = load(mapf)
    if not d: return None
    spt = mapf.replace(".map", ".spt")
    if not os.path.exists(spt): return None
    raw = open(spt, "rb").read()
    probs = []
    for i in range(len(raw)//10):
        w = struct.unpack(">5H", raw[i*10:i*10+10]); ty = w[4]
        if ty not in GROUND: continue
        px = s16(w[2])+0x10; py = s16(w[3]); tx, tyy = px//16, py//16
        if isTreeArt(tid(d, tx, tyy)):
            probs.append(("ON_TREE_ART", ty, tx, tyy, tid(d, tx, tyy)))
        if ty in TURRETS:
            solid = sum(1 for dx in(-1,0,1) for dy in(-1,0,1) if (dx,dy)!=(0,0) and feat(d,tx+dx,tyy+dy)==3)
            if solid > MAX_TURRET_SOLID:
                probs.append(("TURRET_BOXED", ty, tx, tyy, "solid8="+str(solid)))
    return probs

if __name__ == "__main__":
    root = sys.argv[1] if len(sys.argv) > 1 else "MapDumps/TurretAudit"
    maps = sorted(glob.glob(os.path.join(root, "*.map")))
    tot = 0; counts = {}
    for mf in maps:
        p = audit(mf)
        if p:
            print(f"\n{os.path.basename(mf)}:")
            for x in p:
                print(f"  {x[0]:14} type={x[1]} tile=({x[2]},{x[3]}) {x[4]}")
                counts[x[0]] = counts.get(x[0], 0)+1
            tot += len(p)
    print(f"\nTOTAL clearance problems across {len(maps)} maps: {tot}  {counts}")
    sys.exit(1 if tot else 0)
