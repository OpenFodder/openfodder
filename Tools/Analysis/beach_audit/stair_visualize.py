#!/usr/bin/env python3
"""Print a 12x12 region centered on each stair start in seed 300003."""
import struct, os
W, H = 72, 56
HEADER = 0x60

def load_map(p):
    with open(p, "rb") as f:
        data = f.read()
    body = data[HEADER:HEADER + W*H*2]
    return [struct.unpack(">H", body[i:i+2])[0] for i in range(0, len(body), 2)]

t = load_map(r"D:\Projects\openfodder\Tools\Analysis\beach_audit\seed_300003.map")

def show_region(cx, cy, r=5):
    print(f"\n--- region around ({cx},{cy}) ---")
    print("    " + " ".join(f"{x:4}" for x in range(max(0,cx-r), min(W,cx+r+1))))
    for y in range(max(0,cy-r), min(H,cy+r+1)):
        row = "    ".join(f"{t[y*W+x]:4}" for x in range(max(0,cx-r), min(W,cx+r+1)))
        marker = " *" if y == cy else "  "
        print(f"{y:3}{marker}" + row)

for c in [(58, 27), (57, 28), (51, 34)]:
    show_region(*c, r=4)

# Also produce a full SE-shore visualisation in the diagonal band where 279s repeat
print("\n--- 279 cells map (only show where t==279) ---")
for y in range(20, 40):
    row = "  ".join("279" if t[y*W+x] == 279 else "   " for x in range(40, 70))
    print(f"y={y:3}  " + row)
