import struct, sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "Lib"))
import tile_semantics as ts

mapf = sys.argv[1]
prefix = sys.argv[2] if len(sys.argv) > 2 else "ice"
sub = sys.argv[3] if len(sys.argv) > 3 else "sub0"
sptf = os.path.splitext(mapf)[0] + ".spt"

raw = open(mapf, "rb").read()
W, H = 96, 72
meta = os.path.splitext(mapf)[0] + ".mapgen.json"
if os.path.exists(meta):
    import json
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
        if w and h: W, H = w, h
    except Exception:
        pass

hdr = len(raw) - W * H * 2
if hdr < 0:
    print(f"violations: -1  (bad dims {W}x{H} for {len(raw)} bytes)")
    sys.exit(2)
words = struct.unpack(">%dH" % (W * H), raw[hdr:hdr + W * H * 2])
def tile(x, y): return words[y * W + x] & 0x1FF

sem = ts.build_semantics(prefix, sub)

# Mirror the ENGINE's per-tile collision sampled at the TILE CENTRE — the same
# point Map.TileTerrainFeature / the snap uses. center_feature is the HIT/BHT
# decode at the tile's middle, so a dual tile whose centre is walkable (e.g. a
# tree whose trunk-base centre is Ground/SlowGround) is NOT a violation.
NON_STANDABLE = {3, 5, 6, 9, 10, 11}  # SolidObstacle, Shallow/DeepWater, Ledge/Pit drop, Sinking

TYPE = {1:"Player",5:"Enemy",36:"Enemy_Rocket",37:"GrenadeBox",38:"RocketBox",84:"Turret84",85:"Turret85",80:"Vehicle"}
GROUND = {"Enemy","Enemy_Rocket","Turret84","Turret85","Vehicle"}

def center_feature(tid):
    h = sem.hit(tid)
    if h is None:
        return None
    return h.center_feature

sraw = open(sptf, "rb").read()
n = len(sraw) // 10
bad = 0
details = []
for i in range(n):
    w = struct.unpack(">5H", sraw[i*10:i*10+10])
    px = w[2] + 0x10; sy = w[3]; ty = w[4]
    tx, tyy = px//16, sy//16
    name = TYPE.get(ty, "t"+str(ty))
    if name not in GROUND:
        continue
    t = tile(tx, tyy) if 0 <= tx < W and 0 <= tyy < H else -1
    cf = center_feature(t)
    if cf in NON_STANDABLE:
        bad += 1
        details.append(f"    {name} tile=({tx},{tyy}) id={t} centerFeature={cf}({ts.FEATURE_NAMES.get(cf)})")

for d in details:
    print(d)
print(f"violations: {bad}")
sys.exit(1 if bad else 0)
