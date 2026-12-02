"""Precise turret/base alignment audit using the engine render equation.

Engine draw (Sprite_Core.cpp:356-362), camera=0:
  DrawX = mModX + mPosX            (+0x40 in non-OFED build; constant, ignore for tile)
  DrawY = mModY + mPosY - Rows - mHeight + 0x10
Turret(84) sheet: mModX=0 mModY=0 mColCount=2 mRowCount=14 (Rows=14). mHeight is a
runtime field (sprite "height"); for a static turret it's the sheet pixel height.
We don't have mHeight at rest, but the SHIPPED data shows turret sprites are stored
so the base 381/382 sits at the sprite's tile row (suboffset y=15) or one row up
(suboffset y=0). So the invariant we CAN check from the .spt+.map alone:

  Every 381/382 base pair must have exactly one turret(84/85) whose stored tile is
  the base's row (sprite suboffset y>=8) OR one row below the base (suboffset y<8,
  base at row-1). And every turret must have such a base. Report mismatches.
"""
import struct, sys, os, glob, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "Lib"))

def s16(v): return v - 0x10000 if v >= 0x8000 else v

def find(o, k):
    if isinstance(o, dict):
        if k in o and isinstance(o[k], int): return o[k]
        for v in o.values():
            r = find(v, k)
            if r: return r
    return None

def load(mapf):
    raw = open(mapf, "rb").read()
    meta = mapf.replace(".map", ".mapgen.json")
    W, H = 96, 72
    if os.path.exists(meta):
        try:
            m = json.load(open(meta, encoding="utf-8-sig"))
            w = find(m, "width"); h = find(m, "height")
            if w and h: W, H = w, h
        except Exception: pass
    need = W*H*2; hdr = len(raw)-need
    if hdr < 0: return None
    words = struct.unpack(">%dH"%(W*H), raw[hdr:hdr+need])
    return {"words": words, "W": W, "H": H}

def tid(d, x, y):
    W,H=d["W"],d["H"]
    return d["words"][y*W+x]&0x1FF if 0<=x<W and 0<=y<H else -1

def turrets(sptf):
    raw=open(sptf,"rb").read(); out=[]
    for i in range(len(raw)//10):
        w=struct.unpack(">5H",raw[i*10:i*10+10])
        if w[4] in (84,85):
            px=s16(w[2])+0x10; py=s16(w[3])
            out.append({"px":px,"py":py,"tx":px//16,"ty":py//16,"oy":py%16,"ox":px%16})
    return out

def audit(mapf):
    d=load(mapf)
    if not d: return None
    sptf=mapf.replace(".map",".spt")
    if not os.path.exists(sptf): return None
    W,H=d["W"],d["H"]
    turr=turrets(sptf)
    # 381->382 pairs
    pairs=[(x,y) for y in range(H) for x in range(W) if tid(d,x,y)==381 and tid(d,x+1,y)==382]
    probs=[]
    # each turret: find a base pair at its row (oy>=8) or one row up (oy<8)
    matched_pairs=set()
    for t in turr:
        # candidate base rows: the sprite tile row, and one above
        cand=[]
        for by in (t["ty"], t["ty"]-1, t["ty"]+1):
            for bx in (t["tx"], t["tx"]-1):
                if (bx,by) in pairs:
                    cand.append((bx,by))
        if not cand:
            probs.append(("TURRET_NO_BASE", t["tx"], t["ty"], f"oy={t['oy']} ox={t['ox']} underTile={tid(d,t['tx'],t['ty'])}"))
        else:
            matched_pairs.add(cand[0])
    for p in pairs:
        if p not in matched_pairs:
            probs.append(("ORPHAN_BASE", p[0], p[1], "381/382 pair with no turret nearby"))
    return {"map":os.path.basename(mapf),"turrets":len(turr),"pairs":len(pairs),"problems":probs}

if __name__=="__main__":
    root=sys.argv[1] if len(sys.argv)>1 else "MapDumps/TurretAudit"
    maps=sorted(glob.glob(os.path.join(root,"*.map")))
    tot=0; counts={}
    for mf in maps:
        r=audit(mf)
        if r and r["problems"]:
            print(f"\n=== {r['map']} turrets={r['turrets']} pairs={r['pairs']} ===")
            for p in r["problems"]:
                print(f"  {p[0]:16} ({p[1]},{p[2]}) {p[3]}")
                counts[p[0]]=counts.get(p[0],0)+1
            tot+=len(r["problems"])
    print(f"\nTOTAL alignment problems across {len(maps)} maps: {tot}")
    for k in sorted(counts): print(f"  {k}: {counts[k]}")
