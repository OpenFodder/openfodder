#!/usr/bin/env python3
"""One-off probe: count tree-canopy tiles in outer perimeter of random.map."""
import struct
import sys
from pathlib import Path

PATH = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("D:/Projects/openfodder/Run/random.map")
data = PATH.read_bytes()
W = (data[0x54] << 8) | data[0x55]
H = (data[0x56] << 8) | data[0x57]
body = data[96:]
print(f"Map dims: {W}x{H}")

def tile(x, y):
    return struct.unpack(">H", body[(y * W + x) * 2:(y * W + x) * 2 + 2])[0]

# Tree-canopy tiles claimed: 1/2/21/22/23/24/41/42/43/...
# In jungle palette, base tree=82; in jun_sub1 we need a real classifier.
# Use a wide tree-canopy tile id range that matches jungle tree blocks.
# For more accuracy we'll just dump the bottom row and the outer 2-cell border.

bottom = [tile(x, H - 1) for x in range(W)]
top = [tile(x, 0) for x in range(W)]
print("\nBottom row (y=H-1):")
print(" ".join(f"{t:4d}" for t in bottom))
print("\nTop row (y=0):")
print(" ".join(f"{t:4d}" for t in top))

# Compute distinct tile-ids in bottom & top
print(f"\nDistinct bottom-row tile ids: {sorted(set(bottom))}")
print(f"Distinct top-row tile ids:    {sorted(set(top))}")

# Outer 2-cell border
border = []
for y in range(H):
    for x in range(W):
        d = min(x, y, W - 1 - x, H - 1 - y)
        if d < 2:
            border.append(tile(x, y))
print(f"\nOuter 2-cell border distinct tiles: {sorted(set(border))}")

# Get tree tile id (jungle base = 82). The claim refers to canopy tile IDs 1..2, 21..24, 41..43 etc.
# These are probably canopy variants in the jungle tile-set (relative to tree=82)?
# Without classifier let's just print and let human decide.
print(f"\nTotal border cells: {len(border)}")
