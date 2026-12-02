#!/usr/bin/env python3
"""Inspect Run/random.map. 96-byte header, then big-endian uint16 tile IDs."""
import struct
import sys

PATH = sys.argv[1] if len(sys.argv) > 1 else "Run/random.map"
W, H = 96, 96

with open(PATH, "rb") as f:
    data = f.read()
body = data[96:]

tiles = [[struct.unpack(">H", body[(y*W+x)*2:(y*W+x)*2+2])[0] for x in range(W)] for y in range(H)]

print(f"size={W}x{H} body_bytes={len(body)}")
print("col 0 tile ids:")
for y in range(H):
    print(f"  y={y:2d} tile={tiles[y][0]:4d}")
print()
print("col 1 tile ids:")
for y in range(H):
    print(f"  y={y:2d} tile={tiles[y][1]:4d}")
