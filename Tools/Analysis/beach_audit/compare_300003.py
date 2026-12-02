#!/usr/bin/env python3
"""Compare existing seed_300003.map with re-generated reverify_300003.map."""
import struct, os
W, H = 72, 56
HEADER = 0x60

def load_map(p):
    with open(p, "rb") as f:
        data = f.read()
    body = data[HEADER:HEADER + W*H*2]
    tiles = []
    for i in range(0, len(body), 2):
        tiles.append(struct.unpack(">H", body[i:i+2])[0])
    return tiles

a = load_map(r"D:\Projects\openfodder\Tools\Analysis\beach_audit\seed_300003.map")
b = load_map(r"D:\Projects\openfodder\Run\reverify_300003.map")

if a == b:
    print("IDENTICAL: byte-for-byte match")
else:
    diffs = sum(1 for x, y in zip(a, b) if x != y)
    print(f"DIFFER: {diffs} / {len(a)} cells differ")

# Either way, check the named coords on the new file
for (x, y) in [(58, 27), (57, 28), (51, 34)]:
    print(f"  reverify ({x},{y}) tile = {b[y*W+x]}")

# Stair check on new file
sand_water_transition_ids = {258, 259, 277, 279, 293, 294, 295, 336, 339, 357, 278, 338}
stairs = []
for y in range(H-2):
    for x in range(W-2):
        t = b[y*W+x]
        if t not in sand_water_transition_ids: continue
        if b[(y+1)*W+(x+1)] == t and b[(y+2)*W+(x+2)] == t:
            stairs.append((x, y, t, "DR"))
        if x >= 2 and b[(y+1)*W+(x-1)] == t and b[(y+2)*W+(x-2)] == t:
            stairs.append((x, y, t, "DL"))
print(f"Re-generated stair findings: {len(stairs)}")
for s in stairs[:20]:
    print(f"  {s}")
