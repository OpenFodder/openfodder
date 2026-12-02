#!/usr/bin/env python3
"""Count actual tree tiles (jungle sub1: 5, 6, 26) in border."""
import struct
import sys
from pathlib import Path

PATH = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("D:/Projects/openfodder/Run/random_seed700007.map")
data = PATH.read_bytes()
W = (data[0x54] << 8) | data[0x55]
H = (data[0x56] << 8) | data[0x57]
body = data[96:]

def tile(x, y):
    return struct.unpack(">H", body[(y * W + x) * 2:(y * W + x) * 2 + 2])[0]

TREES = {5, 6, 26}        # jun_sub1 actual trees
TREE_EDGES = {46, 66, 86} # jun_sub1 tree edges
TREE_RELATED = TREES | TREE_EDGES | {58, 74}  # + stumps

print(f"Map dims: {W}x{H}")

# Bottom row
bottom = [tile(x, H - 1) for x in range(W)]
n_trees = sum(1 for t in bottom if t in TREES)
n_tree_related = sum(1 for t in bottom if t in TREE_RELATED)
print(f"Bottom row (y={H-1}): {n_trees}/{W} actual trees (5/6/26), {n_tree_related}/{W} including edges/stumps")

# Top row
top = [tile(x, 0) for x in range(W)]
n_trees_top = sum(1 for t in top if t in TREES)
print(f"Top row (y=0):       {n_trees_top}/{W} actual trees")

# Outer 2-cell border
border_trees = 0
border_total = 0
for y in range(H):
    for x in range(W):
        d = min(x, y, W - 1 - x, H - 1 - y)
        if d < 2:
            border_total += 1
            if tile(x, y) in TREES:
                border_trees += 1
print(f"Outer 2-cell border: {border_trees}/{border_total} actual trees ({100*border_trees/border_total:.1f}%)")

# Tile that the claim cited: "1, 2, 21-24, 41-43"
CLAIMED = {1, 2, 21, 22, 23, 24, 41, 42, 43}
n_claimed = sum(1 for t in bottom if t in CLAIMED)
print(f"\nClaim: 60/72 'tree-canopy' tiles (ids 1/2/21-24/41-43) on bottom row")
print(f"Actual count of those ids on bottom row: {n_claimed}/{W}")

# Print a histogram of bottom row ids
from collections import Counter
ctr = Counter(bottom)
print(f"Bottom row tile id histogram (count): {dict(sorted(ctr.items()))}")
