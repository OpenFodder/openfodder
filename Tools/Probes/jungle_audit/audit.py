#!/usr/bin/env python3
"""Audit jungle random maps for visual artifacts."""
import os, sys, struct, json, glob
from collections import defaultdict, Counter

W, H = 72, 56
HDR = 0x60

# Tile classes derived from TileCatalog.js Jungle palette + bitmask outputs.
GRASS_DARK   = {123, 124}
PATH_LIGHT   = {0, 20, 40, 18}
TREE_BASE    = {1, 2}
WATER        = {326, 346}
RIVERBANK    = {107, 167}
BEACH        = {256, 257, 258, 259, 324}
DECOR        = {50, 51, 58, 70, 71, 74}

# Generated water-edge transitions from bm_cf1_jungle_water_darkgrass:
WATER_EDGE = {241,242,243,244,245,261,262,263,264,265,266,
              280,281,282,283,284,285,286,
              304,305,306,
              360,361,362,363,364,365,366,
              380,381,382,383,384,386}
# Generated lightgrass-darkgrass edges (path-grass):
PATH_EDGE  = {47,48,49,67,68,69,127,128,165,185,205,209,210,225,228,229}
# Swamp/quicksand transitions:
SWAMP_EDGE = {146,147,148,166,168,186,187,188,206,207,208,226,227}
# Tree canopy tiles emitted by bm_cf1_jungle_tree (BOTTOM, MIDDLE, TOP groups):
TREE_CANOPY = {
    1,2,3,4,21,22,23,24,25,
    35,41,42,43,44,45,46,
    61,62,63,65,66,67,68,69,
    83,85,86,
    100,101,102,104,
    120,121,122,141,142,144,145,
    163,183,184,185,
    202,203,204,205,222,223,224,
}
# Note: 1, 2 are also TREE_BASE seeds.

def classify(t):
    if t in WATER:           return 'water'
    if t in BEACH:           return 'beach'
    if t in WATER_EDGE:      return 'water_edge'
    if t in SWAMP_EDGE:      return 'swamp_edge'
    if t in PATH_EDGE:       return 'path_edge'
    if t in PATH_LIGHT:      return 'path'
    if t in GRASS_DARK:      return 'grass'
    if t in TREE_CANOPY:     return 'tree'
    if t in RIVERBANK:       return 'riverbank'
    if t in DECOR:           return 'decor'
    return 'other'

def load_map(path):
    with open(path,'rb') as f:
        data = f.read()
    if len(data) < HDR + W*H*2:
        return None
    grid = [[0]*W for _ in range(H)]
    off = HDR
    for y in range(H):
        for x in range(W):
            t = struct.unpack_from('>H', data, off)[0]
            grid[y][x] = t
            off += 2
    return grid

def neighbours4(g, x, y):
    res = {}
    for dx,dy,name in [(0,-1,'N'),(0,1,'S'),(-1,0,'W'),(1,0,'E')]:
        xx,yy = x+dx, y+dy
        if 0<=xx<W and 0<=yy<H:
            res[name] = g[yy][xx]
    return res

def find_artifacts(seed, grid):
    findings = defaultdict(list)
    if grid is None:
        return findings

    # 1) Class-mismatch seams: water cardinally adjacent to grass/tree
    #    with no water_edge/beach in between.
    for y in range(H):
        for x in range(W):
            t = grid[y][x]
            cls = classify(t)
            if cls == 'water':
                for dx,dy in [(0,-1),(0,1),(-1,0),(1,0)]:
                    xx,yy = x+dx,y+dy
                    if 0<=xx<W and 0<=yy<H:
                        n = grid[yy][xx]
                        nc = classify(n)
                        if nc in ('grass','tree','path'):
                            findings['water_to_dryland_no_edge'].append((x,y,t,xx,yy,n,nc))

    # 2) Tree directly cardinally adjacent to water (no shore at all)
    for y in range(H):
        for x in range(W):
            t = grid[y][x]
            if classify(t) == 'tree':
                for dx,dy in [(0,-1),(0,1),(-1,0),(1,0)]:
                    xx,yy = x+dx,y+dy
                    if 0<=xx<W and 0<=yy<H:
                        if classify(grid[yy][xx]) == 'water':
                            findings['tree_adjacent_water'].append((x,y,t,xx,yy,grid[yy][xx]))

    # 3) Boundary anomalies: rows y=0/H-1 and cols x=0/W-1 — flag any non-grass/tree/path
    #    border cells (i.e., transition or water-edge tiles flush with the map edge).
    for x in range(W):
        for y in (0, H-1):
            t = grid[y][x]
            cls = classify(t)
            if cls in ('water_edge','swamp_edge','path_edge','beach'):
                findings['border_transition_tile'].append((x,y,t,cls))
    for y in range(H):
        for x in (0, W-1):
            t = grid[y][x]
            cls = classify(t)
            if cls in ('water_edge','swamp_edge','path_edge','beach'):
                findings['border_transition_tile'].append((x,y,t,cls))

    # Deduplicate border list
    findings['border_transition_tile'] = sorted(set(findings['border_transition_tile']))

    # 4) Repeating cycles of the same tile-id along long horizontal or vertical edges:
    #    a run of length >=5 of the same water_edge / swamp_edge / beach tile id.
    for y in range(H):
        run_id = grid[y][0]
        run_len = 1
        for x in range(1, W):
            if grid[y][x] == run_id:
                run_len += 1
            else:
                if run_len >= 5 and classify(run_id) in ('water_edge','swamp_edge','beach','path_edge'):
                    findings['horiz_repeat_run'].append((0+x-run_len, y, run_id, run_len))
                run_id = grid[y][x]
                run_len = 1
        if run_len >= 5 and classify(run_id) in ('water_edge','swamp_edge','beach','path_edge'):
            findings['horiz_repeat_run'].append((W-run_len, y, run_id, run_len))
    for x in range(W):
        run_id = grid[0][x]
        run_len = 1
        for y in range(1, H):
            if grid[y][x] == run_id:
                run_len += 1
            else:
                if run_len >= 5 and classify(run_id) in ('water_edge','swamp_edge','beach','path_edge'):
                    findings['vert_repeat_run'].append((x, y-run_len, run_id, run_len))
                run_id = grid[y][x]
                run_len = 1
        if run_len >= 5 and classify(run_id) in ('water_edge','swamp_edge','beach','path_edge'):
            findings['vert_repeat_run'].append((x, H-run_len, run_id, run_len))

    # 5) Diagonal-step shore: same water_edge tile ID forming a diagonal staircase
    #    of length >=4. Detect by looking for runs (x,y),(x+1,y+1),(x+2,y+2)... or
    #    (x,y),(x+1,y-1),(x+2,y-2)...
    for y in range(H):
        for x in range(W):
            t = grid[y][x]
            if classify(t) not in ('water_edge','beach','swamp_edge'):
                continue
            for dx,dy in [(1,1),(1,-1)]:
                length = 1
                xx,yy = x+dx, y+dy
                while 0<=xx<W and 0<=yy<H and grid[yy][xx] == t:
                    length += 1
                    xx += dx; yy += dy
                if length >= 4:
                    # Avoid recording sub-runs already covered when starting earlier
                    px,py = x-dx, y-dy
                    if not (0<=px<W and 0<=py<H and grid[py][px] == t):
                        findings['diag_repeat_run'].append((x,y,t,dx,dy,length))

    # 6) Plain-grass tile cardinally adjacent to water (i.e. no transition emitted,
    #    just like the snow-without-transition near ice). Cardinal grass-to-water.
    for y in range(H):
        for x in range(W):
            if classify(grid[y][x]) == 'grass':
                for dx,dy in [(0,-1),(0,1),(-1,0),(1,0)]:
                    xx,yy = x+dx,y+dy
                    if 0<=xx<W and 0<=yy<H:
                        if classify(grid[yy][xx]) == 'water':
                            findings['grass_cardinally_water'].append((x,y,grid[y][x],xx,yy,grid[yy][xx]))

    # 7) Tree base seed (1 or 2) left unconverted — should have been replaced by canopy.
    #    A bare seed surrounded by grass means tree mask never matched.
    for y in range(H):
        for x in range(W):
            if grid[y][x] in TREE_BASE:
                # A "leftover" seed: 8 neighbours all not-tree.
                ts = 0
                for dx in (-1,0,1):
                    for dy in (-1,0,1):
                        if dx==0 and dy==0: continue
                        xx,yy = x+dx,y+dy
                        if 0<=xx<W and 0<=yy<H:
                            if classify(grid[yy][xx]) == 'tree':
                                ts += 1
                if ts == 0:
                    # NOTE: tile 1/2 also appear as TREE_CANOPY interior tiles; if
                    # zero tree neighbours then it's likely a stray seed, not a
                    # canopy row.
                    findings['stray_tree_seed'].append((x,y,grid[y][x]))

    # 8) Swamp-bank tile (146-227 swamp_edge family) cardinally adjacent to plain
    #    water with no water_edge in between. swampDarkgrass is grass-vs-bank, not
    #    water-vs-bank, so a bank flush against water is suspicious.
    for y in range(H):
        for x in range(W):
            if classify(grid[y][x]) == 'swamp_edge':
                for dx,dy in [(0,-1),(0,1),(-1,0),(1,0)]:
                    xx,yy = x+dx,y+dy
                    if 0<=xx<W and 0<=yy<H:
                        if classify(grid[yy][xx]) == 'water':
                            findings['swamp_bank_touches_water'].append((x,y,grid[y][x],xx,yy,grid[yy][xx]))

    return findings

def main():
    seeds = [1001,2002,3003,4004,5005,6006,7007,8008,9009,12345]
    out = {}
    summary = Counter()
    for s in seeds:
        path = f'D:/Projects/openfodder/Run/audit_j_{s}.map'
        if not os.path.exists(path):
            print(f'MISSING {path}')
            continue
        g = load_map(path)
        f = find_artifacts(s, g)
        out[s] = {k: len(v) for k,v in f.items()}
        for k,v in f.items():
            summary[k] += len(v)
        # Save per-seed sample
        with open(f'D:/Projects/openfodder/Tools/Probes/jungle_audit/seed_{s}.json','w') as fh:
            json.dump({k: v[:30] for k,v in f.items()}, fh, indent=2)

    print('=== Per-seed counts ===')
    for s,d in out.items():
        print(s, dict(d))
    print('=== Aggregate ===')
    for k,v in summary.most_common():
        print(f'{v:6d}  {k}')

if __name__ == '__main__':
    main()
