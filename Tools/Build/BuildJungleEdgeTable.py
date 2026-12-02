"""Build a Wang-Tile edge table for jungle river and beach tiles.

Jungle has two SUB atlases (JUNSUB0, JUNSUB1). Each forms a separate global
tile-id space when loaded with JUNBASE: tiles 0..base_n-1 come from JUNBASE,
tiles base_n..base_n+sub_n-1 come from the SUB. The two SUB atlases never
load together, so SUB0-tile-242 and SUB1-tile-242 are different pixel data.

For every tile in the directional river/beach/quicksand groups from
Documentation/TileGroups.json:
  1. Decode 16x16 pixels from JUNBASE.BLK + JUN{SUB}.BLK.
  2. Classify each pixel via the jungle palette mapping (see CLASS_FOR_INDEX).
     For full-water and full-quicksand HIT tiles, normalize edge pixels back
     to the dominant class so edge-noise dither does not look like a seam.
  3. Extract 4 edge strips of 16 chars each (N=row 0, E=col 15, S=row 15,
     W=col 0).
  4. Compute centre class via majority of inner 8x8 (rows 4-11, cols 4-11),
     ignoring 'other'.
  5. Compute an edge profile triple (leftClass, rightClass, transitionIndex).
  6. Bucket tiles by `byCenter[centerClass]` per (atlas, feature) group.

Output:
  - Run/Scripts/MapGen/Terrain/Smoothing/Data/JungleTileEdges.js  (JS data)
  - Documentation/JungleTileEdgeTable.txt                          (human-readable)

Edge alphabet:
    L = lightgrass, G = darkgrass, S = sand, W = water, Q = quicksand, . = other
"""
from __future__ import annotations

import json
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, '..', 'Lib')))
import dernc  # noqa: E402
from cf1_loader import load_map  # noqa: E402

DATA_DIR = os.path.normpath(os.path.join(HERE, '..', '..', 'Run', 'Data', 'Amiga'))
DOC_DIR = os.path.normpath(os.path.join(HERE, '..', '..', 'Documentation'))
JS_OUT = os.path.normpath(os.path.join(
    HERE, '..', '..', 'Run', 'Scripts', 'MapGen', 'Terrain', 'Smoothing', 'Data',
    'JungleTileEdges.js'))
TXT_OUT = os.path.join(DOC_DIR, 'JungleTileEdgeTable.txt')
TILEGROUPS_PATH = os.path.normpath(os.path.join(
    HERE, '..', '..', 'Run', 'Scripts', 'Tools', 'TileGroups.json'))
SUB1_CORPUS_MAPS = [
    os.path.join(DATA_DIR, 'mapm5.map'),
    os.path.join(DATA_DIR, 'mapm6.map'),
    os.path.join(DATA_DIR, 'mapm8.map'),
]

# Jungle palette index -> class. Inferred from junbase.pal (see comments
# alongside each colour). Indices not listed map to 'other'.
#   1: #AB2 light yellow-green   -- lightgrass
#   2: #781 mid yellow-green     -- lightgrass
#   3: #560 dark yellow-green    -- darkgrass
#   4: #340 darker green         -- darkgrass
#   5: #120 deepest green        -- darkgrass
#   6: #DDC very light cream     -- sand
#   7: #AA9 mid grey-cream       -- sand
#   8: #565 dark grey-green      -- sand (shadow)
#   9: #025 dark blue            -- water
#  10: #FB0 bright orange        -- quicksand
#  11: #D60 orange-red           -- quicksand
#  12: #B40 red-orange           -- quicksand
#  13: #820 dark red             -- quicksand (deep)
# River groups: orange/red ramp 10-13 is genuine quicksand (HIT primary 4).
CLASS_FOR_INDEX_RIVER = {
    1: 'lightgrass', 2: 'lightgrass',
    3: 'darkgrass', 4: 'darkgrass', 5: 'darkgrass',
    6: 'sand', 7: 'sand', 8: 'sand',
    9: 'water',
    10: 'quicksand', 11: 'quicksand', 12: 'quicksand', 13: 'quicksand',
}
# Beach group: same ramp 10-13 is the beach/sand visual material. The engine
# tags these tiles with hit code 7 (eTerrainFeature_SlowGround, repurposed as
# "slow-down" terrain), but visually they are sand. Bucket them as sand so
# beach tiles don't end up in byCenter[quicksand].
CLASS_FOR_INDEX_BEACH = {
    1: 'lightgrass', 2: 'lightgrass',
    3: 'darkgrass', 4: 'darkgrass', 5: 'darkgrass',
    6: 'sand', 7: 'sand', 8: 'sand',
    9: 'water',
    10: 'sand', 11: 'sand', 12: 'sand', 13: 'sand',
}
CLASS_FOR_INDEX = CLASS_FOR_INDEX_RIVER  # default; overridden per-group
GLYPH_FOR_CLASS = {
    'lightgrass': 'L', 'darkgrass': 'G',
    'sand': 'S', 'water': 'W', 'quicksand': 'Q',
    'other': '.',
}
CLASS_ORDER = ['lightgrass', 'darkgrass', 'sand', 'water', 'quicksand', 'other']

# eTerrainFeature values (Source/Tiles.hpp).
TERRAIN_SOFT_HAZARD = 4
TERRAIN_SHALLOW_WATER = 5
TERRAIN_DEEP_WATER = 6
TERRAIN_SLIPPERY_GROUND = 8

FULL_NORMALIZE_FOR_TERRAIN = {
    TERRAIN_SHALLOW_WATER: 'water',
    TERRAIN_DEEP_WATER: 'water',
    TERRAIN_SOFT_HAZARD: 'quicksand',
    TERRAIN_SLIPPERY_GROUND: 'quicksand',
}

def load_tilegroups():
    with open(TILEGROUPS_PATH, 'r', encoding='utf-8-sig') as handle:
        return json.load(handle)


def stamp_tiles(group):
    tiles = set()
    for stamp in group.get('stamps') or []:
        for row in stamp or []:
            for tile in row or []:
                if isinstance(tile, int):
                    tiles.add(tile)
    return sorted(tiles)


def directional_group_tiles(payload, set_key, group_name):
    groups = payload.get('sets', {}).get(set_key, [])
    wanted = group_name.lower()
    for group in groups:
        if str(group.get('name') or '').lower() == wanted:
            return stamp_tiles(group)
    return []


TILEGROUPS = load_tilegroups()
# Directional tile lists come from TileGroups so the tagger remains the source
# of truth for which atlas tiles participate in edge analysis.
RIVER_SUB0 = directional_group_tiles(TILEGROUPS, 'Jungle/Amiga_sub0', 'river')
RIVER_SUB1 = directional_group_tiles(TILEGROUPS, 'Jungle/Amiga_sub1', 'river')
BEACH_SUB1 = directional_group_tiles(TILEGROUPS, 'Jungle/Amiga_sub1', 'beach')
QUICKSAND_BASE = directional_group_tiles(TILEGROUPS, 'Jungle/Amiga_sub1', 'quicksand') or \
    directional_group_tiles(TILEGROUPS, 'Jungle/Amiga_sub0', 'quicksand')

if not RIVER_SUB0 or not RIVER_SUB1 or not BEACH_SUB1 or not QUICKSAND_BASE:
    raise SystemExit('Missing required directional groups in Documentation/TileGroups.json')

GROUPS = [
    # (atlas_key, feature_key, sub_blk, sub_hit, tile_ids, class_map)
    ('sub0', 'river',     'JUNSUB0.BLK', 'junsub0.hit', RIVER_SUB0,     CLASS_FOR_INDEX_RIVER),
    ('sub1', 'river',     'JUNSUB1.BLK', 'junsub1.hit', RIVER_SUB1,     CLASS_FOR_INDEX_RIVER),
    ('sub1', 'beach',     'JUNSUB1.BLK', 'junsub1.hit', BEACH_SUB1,     CLASS_FOR_INDEX_BEACH),
    ('sub0', 'quicksand', 'JUNSUB0.BLK', 'junsub0.hit', QUICKSAND_BASE, CLASS_FOR_INDEX_RIVER),
    ('sub1', 'quicksand', 'JUNSUB1.BLK', 'junsub1.hit', QUICKSAND_BASE, CLASS_FOR_INDEX_RIVER),
]

# Manual centre-class overrides (empty until we observe ambiguous cases).
CENTER_OVERRIDE = {
    # ('sub0', 'river', 326): 'water',
}

# Palette classes are mostly enough for material compatibility, but a few
# beach tiles contain visual corner material that the beach sand ramp alone
# cannot distinguish. Keep these as builder-side shape corrections so the
# runtime smoother consumes corrected data instead of hard-coded tile
# exceptions.
SHAPE_EDGE_OVERRIDE = {
    ('sub1', 'beach', 257): {
        'N': 'GGGGSSSSSSSSSSSS',
    },
}

# These are authored hazard/ledge pieces in the shipped beach corpus, not
# generic beach contour tiles. Keep them inspectable in the generated table but
# don't feed them into byCenter candidate buckets used by Wang smoothing.
SPECIAL_TILE_ROLE = {
    ('sub1', 'beach', 313): 'slow_ground_slope',
    ('sub1', 'beach', 314): 'drop_slope',
}

SMOOTHING_EXCLUDED_ROLES = {
    'slow_ground_slope',
    'drop_slope',
}


def load_blk(path):
    with open(path, 'rb') as f:
        return dernc.unpack(f.read())


def load_raw(path):
    with open(path, 'rb') as f:
        return f.read()


def tile_pixels(blk, tid):
    base = tid * 128
    rows = [[0] * 16 for _ in range(16)]
    for plane in range(4):
        for row in range(16):
            off = base + plane * 32 + row * 2
            word = (blk[off] << 8) | blk[off + 1]
            for x in range(16):
                bit = (word >> (15 - x)) & 1
                if bit:
                    rows[row][x] |= (1 << plane)
    return rows


def classify_pixel(idx, class_map=None):
    return (class_map or CLASS_FOR_INDEX).get(idx, 'other')


def classify_grid(pixels, class_map=None):
    return [[classify_pixel(pixels[r][c], class_map) for c in range(16)] for r in range(16)]


def full_normalize_class(hit_value):
    """Return a class name when HIT says the whole tile is one class."""
    dual = (hit_value & 0x8000) != 0
    primary = hit_value & 0x0F
    secondary = (hit_value >> 4) & 0x0F
    if primary not in FULL_NORMALIZE_FOR_TERRAIN:
        return None
    if not dual:
        return FULL_NORMALIZE_FOR_TERRAIN[primary]
    if primary == secondary:
        return FULL_NORMALIZE_FOR_TERRAIN[primary]
    return None


def normalize_full_class(cls, full_class):
    if full_class in ('water', 'quicksand'):
        return full_class
    return cls


def normalize_full_edges(grid, full_class):
    return [
        [normalize_full_class(grid[r][c], full_class) for c in range(16)]
        for r in range(16)
    ]


def normalize_edge_speckles(strip):
    """Collapse tiny edge-pixel spots into the surrounding edge material."""
    out = list(strip)

    for _ in range(2):
        changed = False
        runs = []
        start = 0
        for index in range(1, len(out) + 1):
            if index < len(out) and out[index] == out[start]:
                continue
            runs.append((start, index, out[start]))
            start = index

        dominant = majority_class(out, ignore_other=True)
        for start, end, cls in runs:
            length = end - start
            if length > 2:
                continue

            before = out[start - 1] if start > 0 else None
            after = out[end] if end < len(out) else None
            replacement = None

            if before and after and before == after and before != cls:
                replacement = before
            elif dominant in ('sand', 'water', 'quicksand') and cls in ('darkgrass', 'other'):
                if (start == 0 and after == dominant) or (end == len(out) and before == dominant):
                    replacement = dominant

            if not replacement:
                continue

            for index in range(start, end):
                out[index] = replacement
            changed = True

        if not changed:
            break

    return out


def edge_strip(grid, edge):
    if edge == 'N':
        return [grid[0][c] for c in range(16)]
    if edge == 'S':
        return [grid[15][c] for c in range(16)]
    if edge == 'W':
        return [grid[r][0] for r in range(16)]
    if edge == 'E':
        return [grid[r][15] for r in range(16)]
    raise ValueError(edge)


def palette_edge_strip(pixels, edge):
    if edge == 'N':
        return [pixels[0][c] for c in range(16)]
    if edge == 'S':
        return [pixels[15][c] for c in range(16)]
    if edge == 'W':
        return [pixels[r][0] for r in range(16)]
    if edge == 'E':
        return [pixels[r][15] for r in range(16)]
    raise ValueError(edge)


def strip_to_string(strip):
    return ''.join(GLYPH_FOR_CLASS[c] for c in strip)


def palette_strip_to_string(strip):
    return ''.join(format(c, 'X') for c in strip)


def majority_class(items, ignore_other=True):
    c = Counter(items)
    if ignore_other:
        c.pop('other', None)
    if not c:
        return 'other'
    best = None
    best_n = -1
    for cls in CLASS_ORDER:
        n = c.get(cls, 0)
        if n > best_n:
            best = cls
            best_n = n
    return best


def edge_profile(strip):
    left = majority_class(strip[0:4], ignore_other=True)
    right = majority_class(strip[12:16], ignore_other=True)
    ti = 16
    for i, c in enumerate(strip):
        if c == left or c == 'other':
            continue
        ti = i
        break
    return [left, right, ti]


def center_class(grid, atlas_key, feature_key, tid):
    key = (atlas_key, feature_key, tid)
    if key in CENTER_OVERRIDE:
        return CENTER_OVERRIDE[key]
    inner = []
    for r in range(4, 12):
        for c in range(4, 12):
            inner.append(grid[r][c])
    return majority_class(inner, ignore_other=True)


def build_group(atlas_key, feature_key, sub_blk_name, sub_hit_name, tile_ids, class_map):
    base = load_blk(os.path.join(DATA_DIR, 'JUNBASE.BLK'))
    sub = load_blk(os.path.join(DATA_DIR, sub_blk_name))
    hit_base = load_raw(os.path.join(DATA_DIR, 'junbase.hit'))
    hit_sub = load_raw(os.path.join(DATA_DIR, sub_hit_name))
    base_n = len(base) // 128

    def pixels_for(tid):
        if tid < base_n:
            return tile_pixels(base, tid)
        return tile_pixels(sub, tid - base_n)

    def hit_for(tid):
        if tid < base_n:
            off = tid * 2
            return (hit_base[off] << 8) | hit_base[off + 1]
        off = (tid - base_n) * 2
        return (hit_sub[off] << 8) | hit_sub[off + 1]

    tiles = {}
    by_center = {cls: [] for cls in CLASS_ORDER}

    for tid in tile_ids:
        pixels = pixels_for(tid)
        grid = classify_grid(pixels, class_map)
        edge_grid = grid
        full_class = full_normalize_class(hit_for(tid))
        if full_class:
            edge_grid = normalize_full_edges(grid, full_class)
        edges = {}
        profiles = {}
        visual_edges = {}
        shape_edges = {}
        for edge in ('N', 'E', 'S', 'W'):
            strip = edge_strip(edge_grid, edge)
            if feature_key == 'beach':
                strip = normalize_edge_speckles(strip)
            edges[edge] = strip_to_string(strip)
            profiles[edge] = edge_profile(strip)
            visual_edges[edge] = palette_strip_to_string(palette_edge_strip(pixels, edge))
            shape_edges[edge] = SHAPE_EDGE_OVERRIDE.get((atlas_key, feature_key, tid), {}).get(edge) or edges[edge]
        cc = center_class(grid, atlas_key, feature_key, tid)
        role = SPECIAL_TILE_ROLE.get((atlas_key, feature_key, tid))
        rec = {
            'center': cc,
            'edges': edges,
            'shapeEdges': shape_edges,
            'visualEdges': visual_edges,
            'edgeProfile': profiles,
        }
        if role:
            rec['role'] = role
            rec['smoothing'] = 'excluded' if role in SMOOTHING_EXCLUDED_ROLES else 'candidate'
        tiles[tid] = rec
        if role not in SMOOTHING_EXCLUDED_ROLES:
            by_center.setdefault(cc, []).append(tid)

    return tiles, by_center


def build_corpus_joins(map_paths, tile_ids):
    """Mine directional joins the shipped sub1 maps actually use.

    Pixel-edge compatibility is necessary but not sufficient: several river
    tiles expose compatible outer pixels while their interior art forms an
    isolated triangular spike.  Keeping N/W predecessor counts lets the live
    solver prefer complete joins observed in mapm5/mapm6/mapm8.
    """
    atlas_ids = set(tile_ids)
    joins = {'N': Counter(), 'W': Counter()}

    for map_path in map_paths:
        world = load_map(map_path)
        if not world or world.get('sub_variant') != 'sub1':
            raise SystemExit(f'Invalid sub1 corpus map: {map_path}')

        tiles = [
            [tile & 0x1FF for tile in row]
            for row in world['tiles']
        ]
        for y, row in enumerate(tiles):
            for x, tile_id in enumerate(row):
                if tile_id not in atlas_ids:
                    continue
                if y > 0 and tiles[y - 1][x] in atlas_ids:
                    joins['N'][(tiles[y - 1][x], tile_id)] += 1
                if x > 0 and tiles[y][x - 1] in atlas_ids:
                    joins['W'][(tiles[y][x - 1], tile_id)] += 1

    return joins


def emit_js(groups, corpus_joins):
    lines = []
    lines.append('var MapGen = MapGen || {};')
    lines.append('MapGen.Terrain = MapGen.Terrain || {};')
    lines.append('MapGen.Terrain.Smoothing = MapGen.Terrain.Smoothing || {};')
    lines.append('')
    lines.append('// Auto-generated by Tools/BuildJungleEdgeTable.py - DO NOT EDIT.')
    lines.append('// Wang-tile edge data for jungle river and beach tiles.')
    lines.append('// Edge alphabet: L=lightgrass G=darkgrass S=sand W=water Q=quicksand .=other')
    lines.append('// Indexed left-to-right (W=col0 -> E=col15 along N/S; N=row0 -> S=row15 along E/W).')
    lines.append('// SUB0 and SUB1 are alternative atlases that never both load, so the same')
    lines.append('// global tile id can mean different pixels depending on which sub is active.')
    lines.append('')
    lines.append('MapGen.Terrain.Smoothing.JungleTileEdges = {')

    atlas_keys = sorted({a for a, _, _ in groups})
    for ai, atlas_key in enumerate(atlas_keys):
        lines.append(f'    {atlas_key}: {{')
        feats = sorted({f for a, f, _ in groups if a == atlas_key})
        for fi, feature_key in enumerate(feats):
            tiles_dict, by_center = next(
                (t, b) for a, f, (t, b) in groups if a == atlas_key and f == feature_key
            )
            lines.append(f'        {feature_key}: {{')

            # tiles
            lines.append('            tiles: {')
            tids = sorted(tiles_dict.keys())
            for ti, tid in enumerate(tids):
                rec = tiles_dict[tid]
                e = rec['edges']
                p = rec['edgeProfile']
                sep = ',' if ti + 1 < len(tids) else ''
                line = (
                    f'                "{tid}": {{ '
                    f'center: "{rec["center"]}", '
                    f'{f"role: {json.dumps(rec["role"])}, " if rec.get("role") else ""}'
                    f'{f"smoothing: {json.dumps(rec["smoothing"])}, " if rec.get("smoothing") else ""}'
                    f'edges: {{ '
                    f'N: "{e["N"]}", E: "{e["E"]}", S: "{e["S"]}", W: "{e["W"]}" '
                    f'}}, '
                    f'shapeEdges: {{ '
                    f'N: "{rec["shapeEdges"]["N"]}", E: "{rec["shapeEdges"]["E"]}", '
                    f'S: "{rec["shapeEdges"]["S"]}", W: "{rec["shapeEdges"]["W"]}" '
                    f'}}, '
                    f'visualEdges: {{ '
                    f'N: "{rec["visualEdges"]["N"]}", E: "{rec["visualEdges"]["E"]}", '
                    f'S: "{rec["visualEdges"]["S"]}", W: "{rec["visualEdges"]["W"]}" '
                    f'}}, '
                    f'edgeProfile: {{ '
                    f'N: {json.dumps(p["N"])}, E: {json.dumps(p["E"])}, '
                    f'S: {json.dumps(p["S"])}, W: {json.dumps(p["W"])} '
                    f'}} }}{sep}'
                )
                lines.append(line)
            lines.append('            },')

            feature_joins = corpus_joins.get(feature_key) if atlas_key == 'sub1' else None

            # byCenter
            lines.append('            byCenter: {')
            keys = [k for k in CLASS_ORDER if by_center.get(k)]
            for ki, k in enumerate(keys):
                ids = ', '.join(str(t) for t in by_center[k])
                ksep = ',' if ki + 1 < len(keys) else ''
                lines.append(f'                {k}: [{ids}]{ksep}')
            lines.append('            },' if feature_joins else '            }')

            if feature_joins:
                lines.append('            corpusJoins: {')
                for direction_index, direction in enumerate(('N', 'W')):
                    lines.append(f'                {direction}: {{')
                    entries = sorted(feature_joins[direction].items())
                    for join_index, ((previous, current), count) in enumerate(entries):
                        join_sep = ',' if join_index + 1 < len(entries) else ''
                        lines.append(
                            f'                    "{previous}>{current}": {count}{join_sep}'
                        )
                    direction_sep = ',' if direction_index == 0 else ''
                    lines.append(f'                }}{direction_sep}')
                lines.append('            }')

            sep = ',' if fi + 1 < len(feats) else ''
            lines.append(f'        }}{sep}')

        sep = ',' if ai + 1 < len(atlas_keys) else ''
        lines.append(f'    }}{sep}')

    lines.append('};')
    lines.append('')
    return '\n'.join(lines)


def emit_txt(groups):
    out = []
    out.append('# Jungle tile edge table (generated)')
    out.append('# Edge alphabet: L=lightgrass G=darkgrass S=sand W=water Q=quicksand .=other')
    out.append('# SUB0 and SUB1 are alternative atlases - they never both load.')
    out.append('')

    for atlas_key, feature_key, (tiles_dict, by_center) in groups:
        out.append(f'## {atlas_key} / {feature_key}  (count={len(tiles_dict)})')
        for tid in sorted(tiles_dict.keys()):
            rec = tiles_dict[tid]
            e = rec['edges']
            s = rec['shapeEdges']
            v = rec['visualEdges']
            p = rec['edgeProfile']
            out.append(
                f'tile {tid:3d}  center={rec["center"]:<10}  '
                f'{("role=" + rec["role"] + "  ") if rec.get("role") else ""}'
                f'{("smoothing=" + rec["smoothing"] + "  ") if rec.get("smoothing") else ""}'
                f'N="{e["N"]}"  E="{e["E"]}"  S="{e["S"]}"  W="{e["W"]}"'
            )
            out.append(
                f'           shape    '
                f'N="{s["N"]}"  E="{s["E"]}"  S="{s["S"]}"  W="{s["W"]}"'
            )
            out.append(
                f'           visual   '
                f'N="{v["N"]}"  E="{v["E"]}"  S="{v["S"]}"  W="{v["W"]}"'
            )
            out.append(
                f'           profile  '
                f'N={p["N"]}  E={p["E"]}  S={p["S"]}  W={p["W"]}'
            )
        out.append('')
        out.append(f'### byCenter  ({atlas_key} / {feature_key})')
        for cls in CLASS_ORDER:
            ids = by_center.get(cls, [])
            if not ids:
                continue
            out.append(f'  {cls:<10}  ({len(ids)})  {ids}')
        out.append('')
    return '\n'.join(out) + '\n'


def main():
    built = []
    for atlas_key, feature_key, sub_blk, sub_hit, tile_ids, class_map in GROUPS:
        tiles_dict, by_center = build_group(atlas_key, feature_key, sub_blk, sub_hit, tile_ids, class_map)
        built.append((atlas_key, feature_key, (tiles_dict, by_center)))

    os.makedirs(DOC_DIR, exist_ok=True)
    os.makedirs(os.path.dirname(JS_OUT), exist_ok=True)

    corpus_joins = {feature: build_corpus_joins(SUB1_CORPUS_MAPS, ids)
                    for feature, ids in (('river', RIVER_SUB1), ('beach', BEACH_SUB1))}

    with open(JS_OUT, 'w') as f:
        f.write(emit_js(built, corpus_joins))
    print(f'wrote {JS_OUT}')

    with open(TXT_OUT, 'w') as f:
        f.write(emit_txt(built))
    print(f'wrote {TXT_OUT}')

    for atlas_key, feature_key, (tiles_dict, by_center) in built:
        print(f'  {atlas_key}/{feature_key}: tiles={len(tiles_dict)}')
        for cls in CLASS_ORDER:
            n = len(by_center.get(cls, []))
            if n:
                print(f'    byCenter[{cls}]={n}')


if __name__ == '__main__':
    main()
