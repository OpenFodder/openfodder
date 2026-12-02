"""Probe shipped maps: for each turret sprite, report the .map tiles at and
around the sprite's tile cell, to learn the turret-base (381/382) convention.

.spt: 10 bytes/sprite, BE words [dir=0x7C][0x00][X = posX-0x10][Y][type].
.map: BE uint16 body at 0x60; width @0x54, height @0x56 (big-endian).
Sprite world (X,Y) are pixel coords; tile = 16px. (Loader adds 0x10 back to X.)
"""
import struct
import sys
from pathlib import Path

TURRET_TYPES = {78, 79, 84, 85, 105, 112, 113}  # all turret sprite ids
BASE_TILES = {381, 382, 395, 396}


def load_map(path):
    data = path.read_bytes()
    w = struct.unpack(">H", data[0x54:0x56])[0]
    h = struct.unpack(">H", data[0x56:0x58])[0]
    body = data[0x60:0x60 + w * h * 2]
    tiles = list(struct.unpack(">%dH" % (w * h), body))
    return w, h, tiles


def load_spt(path):
    data = path.read_bytes()
    out = []
    for off in range(0, len(data) - 9, 10):
        rec = struct.unpack(">5H", data[off:off + 10])
        x = rec[2] + 0x10  # loader re-adds 0x10
        y = rec[3]
        typ = rec[4]
        out.append((x, y, typ))
    return out


def main():
    maps = sys.argv[1:] or sorted(str(p) for p in Path("Run/Data/Amiga").glob("mapm*.map"))
    for mp in maps:
        mp = Path(mp)
        sp = mp.with_suffix(".spt")
        if not sp.exists():
            continue
        try:
            w, h, tiles = load_map(mp)
            sprites = load_spt(sp)
        except Exception as e:
            continue

        def at(tx, ty):
            if 0 <= tx < w and 0 <= ty < h:
                return tiles[ty * w + tx]
            return -1

        turrets = [(x, y, t) for (x, y, t) in sprites if t in TURRET_TYPES]
        if not turrets:
            continue
        # Does this map even use base tiles anywhere?
        base_present = any(t in BASE_TILES for t in tiles)
        print(f"\n=== {mp.name}  ({w}x{h})  turrets={len(turrets)}  base-tiles-on-map={base_present} ===")
        for (x, y, t) in turrets:
            tx, ty = x // 16, y // 16
            # Show a 3x3 column around the sprite cell, plus 1-2 below
            print(f"  turret type={t} at px=({x},{y}) tile=({tx},{ty}):")
            for dy in (-1, 0, 1, 2):
                row = []
                for dx in (-1, 0, 1):
                    tv = at(tx + dx, ty + dy)
                    mark = "*" if tv in BASE_TILES else " "
                    row.append("%3d%s" % (tv, mark))
                print(f"     dy={dy:+d}: " + " ".join(row))


if __name__ == "__main__":
    main()
