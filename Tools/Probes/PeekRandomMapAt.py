#!/usr/bin/env python3
"""Inspect Run/random.map tile IDs at specific (x,y) coordinates.
Usage: PeekRandomMapAt.py x1,y1 x2,y2 ..."""
import struct
import sys

PATH = "Run/random.map"
W, H = 96, 96

with open(PATH, "rb") as f:
    data = f.read()
body = data[96:]

def tile(x, y):
    return struct.unpack(">H", body[(y * W + x) * 2:(y * W + x) * 2 + 2])[0]

coords = []
for arg in sys.argv[1:]:
    x, y = arg.split(",")
    coords.append((int(x), int(y)))

if not coords:
    coords = [(32, 11), (37, 10), (38, 10), (41, 9)]

for (x, y) in coords:
    t = tile(x, y)
    print(f"({x:2d},{y:2d}) tile={t:4d}")

# Also dump a 7x5 region around each requested point so we can see context
print()
for (x, y) in coords:
    print(f"context around ({x},{y}):")
    for dy in range(-2, 3):
        row = "  "
        for dx in range(-3, 4):
            cx, cy = x + dx, y + dy
            if 0 <= cx < W and 0 <= cy < H:
                row += f"{tile(cx, cy):4d} "
            else:
                row += "   . "
        print(row)
    print()
