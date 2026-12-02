#!/usr/bin/env python3
"""How long are 279 stair runs? How prevalent across seeds?"""
import struct, os, glob
W, H = 72, 56
HEADER = 0x60

def load_map(p):
    with open(p, "rb") as f:
        data = f.read()
    body = data[HEADER:HEADER + W*H*2]
    return [struct.unpack(">H", body[i:i+2])[0] for i in range(0, len(body), 2)]

def find_runs(t, tile, dx, dy, min_len=2):
    """Find longest diagonal run-length of `tile` along direction (dx,dy)."""
    runs = []
    seen = set()
    for sy in range(H):
        for sx in range(W):
            if t[sy*W+sx] != tile: continue
            if (sx, sy) in seen: continue
            length = 1
            x, y = sx, sy
            while True:
                nx, ny = x+dx, y+dy
                if not (0 <= nx < W and 0 <= ny < H): break
                if t[ny*W+nx] != tile: break
                length += 1
                seen.add((nx, ny))
                x, y = nx, ny
            if length >= min_len:
                runs.append((sx, sy, length))
    return runs

import os
audit = r"D:\Projects\openfodder\Tools\Analysis\beach_audit"
for fn in sorted(glob.glob(os.path.join(audit, "seed_*.map"))):
    t = load_map(fn)
    seed = os.path.basename(fn).replace("seed_","").replace(".map","")
    n279 = sum(1 for x in t if x == 279)
    dr = find_runs(t, 279, 1, 1, 2)
    dl = find_runs(t, 279, -1, 1, 2)
    longest = max([r[2] for r in dr+dl] or [0])
    pct_in_diag = sum(r[2] for r in dr+dl) / max(n279,1) * 100
    print(f"seed {seed:>8}  279 cells={n279:3}  longest diagonal run={longest}  "
          f"({pct_in_diag:.0f}% of 279s in runs of >=2)")
    if longest >= 3:
        for r in sorted(dr+dl, key=lambda r:-r[2])[:5]:
            d = "DR" if r in dr else "DL"
            print(f"   run start=({r[0]},{r[1]}) len={r[2]}")
