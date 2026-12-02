import sys, os, json, struct

def parse_meta(meta_path):
    with open(meta_path, 'r', encoding='utf-8-sig') as f:
        m = json.load(f)
    return m

def get_tile(data, w, x, y):
    off = 96 + (y * w + x) * 2
    return struct.unpack('>H', data[off:off+2])[0]

ICE_TILES = {20, 21, 33, 34, 84}
DEEP_TILES = {100, 101, 102}

def scan(data, w, h):
    occurrences = []
    for y in range(h):
        for x in range(w):
            t = get_tile(data, w, x, y)
            if t not in ICE_TILES:
                continue
            for dx, dy in [(1,0),(-1,0),(0,1),(0,-1)]:
                nx, ny = x+dx, y+dy
                if 0 <= nx < w and 0 <= ny < h:
                    nt = get_tile(data, w, nx, ny)
                    if nt in DEEP_TILES:
                        occurrences.append((x, y, nx, ny, t, nt))
    return occurrences

def dump_window(data, w, h, cx, cy, r=3):
    lines = []
    for y in range(cy-r, cy+r+1):
        row = []
        for x in range(cx-r, cx+r+1):
            if 0 <= x < w and 0 <= y < h:
                t = get_tile(data, w, x, y)
                row.append(f"{t:3d}")
            else:
                row.append(" . ")
        lines.append(" ".join(row))
    return "\n".join(lines)

if __name__ == '__main__':
    map_path = sys.argv[1]
    meta_path = sys.argv[2]
    seed = sys.argv[3]
    meta = parse_meta(meta_path)
    w = meta['output']['width']
    h = meta['output']['height']
    with open(map_path, 'rb') as f:
        data = f.read()
    occ = scan(data, w, h)
    print(f"SEED={seed} dims={w}x{h} pair_occurrences={len(occ)}")
    if occ:
        unique_cells = {}
        for x,y,nx,ny,t,nt in occ:
            key = (x,y)
            if key not in unique_cells:
                unique_cells[key] = (nx,ny,t,nt)
        print(f"  unique_ice_cells={len(unique_cells)}")
        # Show all unique sample cells (up to 5)
        for i, ((x,y), (nx,ny,t,nt)) in enumerate(list(unique_cells.items())[:5]):
            print(f"  sample[{i}]: ice({x},{y})={t} adj deep({nx},{ny})={nt}")
        # Dump 7x7 around first
        (x,y), (nx,ny,t,nt) = next(iter(unique_cells.items()))
        print(f"  7x7 window around ({x},{y}):")
        print(dump_window(data, w, h, x, y, 3))
