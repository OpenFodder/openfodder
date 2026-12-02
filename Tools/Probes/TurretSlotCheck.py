"""Verify every turret sprite is followed by its reserved companion slot (Null=4),
i.e. no adjacent sprite is being clobbered by Sprite_Handle_Turret's pSprite+1 write."""
import struct, sys, os, glob

TURRETS = {78, 79, 84, 85, 105, 112, 113}
NULL = 4

def check(sptf):
    raw = open(sptf, "rb").read()
    sprites = [struct.unpack(">5H", raw[i*10:i*10+10]) for i in range(len(raw)//10)]
    bad = []
    for i, w in enumerate(sprites):
        if w[4] in TURRETS:
            nxt = sprites[i+1][4] if i+1 < len(sprites) else None
            if nxt != NULL:
                bad.append((i, w[4], nxt))
    return len(sprites), bad

if __name__ == "__main__":
    root = sys.argv[1] if len(sys.argv) > 1 else "MapDumps/TurretFixCheck"
    maps = sorted(glob.glob(os.path.join(root, "*.spt")))
    total_turrets = 0; total_bad = 0; nmaps = 0
    for spt in maps:
        n, bad = check(spt)
        nmaps += 1
        # count turrets
        raw = open(spt, "rb").read()
        t = sum(1 for i in range(len(raw)//10) if struct.unpack(">5H", raw[i*10:i*10+10])[4] in TURRETS)
        total_turrets += t
        if bad:
            total_bad += len(bad)
            print(f"{os.path.basename(spt)}: {len(bad)} turret(s) NOT followed by Null: {bad}")
    print(f"\n{nmaps} maps, {total_turrets} turrets, {total_bad} turrets missing companion slot")
    sys.exit(1 if total_bad else 0)
