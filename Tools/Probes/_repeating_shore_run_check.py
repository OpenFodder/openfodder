"""Detect repeating_shore_run artifacts: runs of >=6 consecutive identical
shore-family tile IDs in the same row or column.

Uses the same SHALLOW_FAMILY set as DiagShoreRepeatScan, threshold 6.

Usage: python _repeating_shore_run_check.py <map_path>
"""
import json
import sys

SHALLOW_FAMILY = {83, 90, 95, 98, 111, 112, 114, 115, 130, 133, 134, 136,
                  149, 151, 156, 157, 178, 179}
RUN_THRESHOLD = 6
HEADER_SIZE = 0x60


def load_map(path):
    with open(path, 'rb') as f:
        data = f.read()
    width = (data[0x54] << 8) | data[0x55]
    height = (data[0x56] << 8) | data[0x57]
    tiles = []
    for y in range(height):
        row = []
        for x in range(width):
            off = HEADER_SIZE + (y * width + x) * 2
            row.append((data[off] << 8) | data[off + 1])
        tiles.append(row)
    return width, height, tiles


def find_runs(width, height, tiles):
    runs = []
    # horizontal
    for y in range(height):
        x = 0
        while x < width:
            tid = tiles[y][x]
            if tid in SHALLOW_FAMILY:
                rx = x
                while rx < width and tiles[y][rx] == tid:
                    rx += 1
                length = rx - x
                if length >= RUN_THRESHOLD:
                    runs.append({'orient': 'H', 'tile_id': tid,
                                 'y': y, 'x': x, 'length': length})
                x = rx
            else:
                x += 1
    # vertical
    for x in range(width):
        y = 0
        while y < height:
            tid = tiles[y][x]
            if tid in SHALLOW_FAMILY:
                ry = y
                while ry < height and tiles[ry][x] == tid:
                    ry += 1
                length = ry - y
                if length >= RUN_THRESHOLD:
                    runs.append({'orient': 'V', 'tile_id': tid,
                                 'y': y, 'x': x, 'length': length})
                y = ry
            else:
                y += 1
    return runs


def dump_window(tiles, cy, cx, width, height, radius=3):
    lines = []
    y0 = max(0, cy - radius)
    y1 = min(height, cy + radius + 1)
    x0 = max(0, cx - radius)
    x1 = min(width, cx + radius + 1)
    header = "      " + " ".join(f"{x:4d}" for x in range(x0, x1))
    lines.append(header)
    for y in range(y0, y1):
        row = " ".join(f"{tiles[y][x]:4d}" for x in range(x0, x1))
        lines.append(f"y={y:3d} {row}")
    return "\n".join(lines)


def main():
    path = sys.argv[1]
    width, height, tiles = load_map(path)
    runs = find_runs(width, height, tiles)
    by_tid = {}
    for r in runs:
        by_tid[r['tile_id']] = by_tid.get(r['tile_id'], 0) + 1

    out = {
        'path': path,
        'width': width,
        'height': height,
        'threshold': RUN_THRESHOLD,
        'total_occurrences': len(runs),
        'by_tile_id': by_tid,
        'longest': max((r['length'] for r in runs), default=0),
        'first_three': []
    }
    for r in runs[:3]:
        out['first_three'].append({
            'orient': r['orient'],
            'tile_id': r['tile_id'],
            'y': r['y'],
            'x': r['x'],
            'length': r['length'],
        })

    if runs:
        # Pick the first occurrence and dump a 7x7 window centered at its anchor
        r = runs[0]
        # center-of-run anchor
        if r['orient'] == 'H':
            cx = r['x'] + r['length'] // 2
            cy = r['y']
        else:
            cy = r['y'] + r['length'] // 2
            cx = r['x']
        out['sample_window'] = {
            'center_y': cy, 'center_x': cx,
            'orient': r['orient'],
            'tile_id': r['tile_id'],
            'length': r['length'],
            'window': dump_window(tiles, cy, cx, width, height, radius=3)
        }

    print(json.dumps(out, indent=2))


if __name__ == '__main__':
    main()
