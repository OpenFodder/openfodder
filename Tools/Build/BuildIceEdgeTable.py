"""Build a Wang-Tile edge table for every ice tile.

For each tile in the ICE atlas:
  1. Decode 16x16 pixels from ICEBASE.BLK + ICESUB0.BLK.
  2. Classify each pixel into {snow, ice, shallow, deep, other}.
     For full HIT ShallowWater/DeepWater tiles only, normalize edge pixels back to
     shallow/deep so blue-water dithering does not look like a seam.
     For mixed DUAL HIT/BHT tiles, use the BHT terrain mask to repair impossible
     snow-class noise on non-snow edges while preserving the raw water/ice edge
     shape. Transition artwork uses dark water shades on shallow/ice boundaries;
     replacing those with the BHT class erases the visual shoreline.
  3. Extract 4 edge strips of 16 chars each:
        N = row 0, E = col 15 (top-down), S = row 15, W = col 0 (top-down)
  4. Compute the tile's centre class = inner 8x8 (rows 4-11, cols 4-11)
     majority of {snow, ice, shallow, deep}, ignoring 'other'.
     `contents` comes from visual connected components, then adds shallow/deep
     classes found only on semantic BHT/HIT edge-owner strips so aquatic shore
     candidates are not filtered out before scoring.
  5. Compute an edge profile triple per edge:
        (leftClass, rightClass, transitionIndex)
     where left = majority of pixels 0..3, right = majority of pixels 12..15,
     and transitionIndex = first index (0..16) where the strip stops being
     leftClass; 16 if uniform.
  6. Bucket tiles by `byCenter[centerClass]` for the runtime placer.
     `bySeam[a|b][edge]` is also computed for the human-readable .txt dump
     but is no longer emitted into the JS (runtime doesn't consume it).

Output:
  - Run/Scripts/MapGen/Terrain/Smoothing/Data/IceTileEdges.js  (JS data file)
  - Documentation/IceTileEdgeTable.txt                          (human-readable)

Edge alphabet:
    S = snow, I = ice, e = shallow, W = deep, . = other

The runtime matcher (Core.ApplyEdgeRule) consumes IceTileEdges.js to pick a
tile per cell. `edges` are cleaned visual strips used for exact pixel-seam
matching. `terrainEdges` are HIT/BHT owner-class strips used for semantic
compatibility with neighbour char-map classes.
"""
from __future__ import annotations

import json
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, '..', 'Lib')))
import dernc  # noqa: E402

DATA_DIR = os.path.normpath(os.path.join(HERE, '..', '..', 'Run', 'Data', 'Amiga'))
DOC_DIR = os.path.normpath(os.path.join(HERE, '..', '..', 'Documentation'))
JS_OUT = os.path.normpath(os.path.join(
    HERE, '..', '..', 'Run', 'Scripts', 'MapGen', 'Terrain', 'Smoothing', 'Data',
    'IceTileEdges.js'))
TXT_OUT = os.path.join(DOC_DIR, 'IceTileEdgeTable.txt')

CLASS_FOR_INDEX = {1: 'snow', 2: 'ice', 7: 'shallow', 8: 'deep'}
GLYPH_FOR_CLASS = {'snow': 'S', 'ice': 'I', 'shallow': 'e', 'deep': 'W', 'other': '.'}
CLASS_ORDER = ['snow', 'ice', 'shallow', 'deep', 'other']
CLASS_FOR_TERRAIN = {7: 'snow', 8: 'ice', 5: 'shallow', 6: 'deep'}

# A class counts as "present" in a tile only when it forms a connected
# region of at least this many pixels. Plain pixel-count thresholds fail
# because the ice palette index doubles as a dithering shade inside snow
# tiles (so tile 1, "pure snow", has ~30 scattered ice-shaded pixels).
# Connected-component size separates real features (a 3x3+ ice patch, an
# ice strip along an edge) from per-pixel dithering noise.
COMPONENT_THRESHOLD = 8

TERRAIN_SHALLOW_WATER = 5
TERRAIN_DEEP_WATER = 6
FULL_WATER_CLASS_FOR_TERRAIN = {
    TERRAIN_SHALLOW_WATER: 'shallow',
    TERRAIN_DEEP_WATER: 'deep',
}

# Canonical Cannon Fodder ICE atlas regions used by the runtime placer.
# Tiles outside these ranges are decorations (trees, paths, cliffs, outcrops)
# placed by separate passes; the edge matcher must not pick them.
CANONICAL_RANGES = [
    (0, 25), (33, 34), (42, 45), (62, 63),
    (80, 119), (128, 139), (148, 151), (156, 159), (176, 179),
]


def is_canonical(tid):
    return any(lo <= tid <= hi for lo, hi in CANONICAL_RANGES)


# Tiles whose centre-class auto-detection picks the wrong class. Manually
# pinned here so that the runtime matcher routes them correctly. Empty until
# we observe ambiguous cases during validation.
CENTER_OVERRIDE = {
    # tile_id : 'snow' | 'ice' | 'shallow' | 'deep'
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


def classify_pixel(idx):
    return CLASS_FOR_INDEX.get(idx, 'other')


def classify_grid(pixels):
    return [[classify_pixel(pixels[r][c]) for c in range(16)] for r in range(16)]


def full_shallow_deep_class(hit_value):
    """Return shallow/deep when HIT says the whole tile is one water class."""
    dual = (hit_value & 0x8000) != 0
    primary = hit_value & 0x0F
    secondary = (hit_value >> 4) & 0x0F
    if primary not in FULL_WATER_CLASS_FOR_TERRAIN:
        return None

    # In non-DUAL tiles BHT is ignored by the game and the primary code owns
    # the whole tile, even if the secondary nibble is populated.
    if not dual:
        return FULL_WATER_CLASS_FOR_TERRAIN[primary]

    # Self-dual water tiles are effectively full-class too.
    if primary == secondary:
        return FULL_WATER_CLASS_FOR_TERRAIN[primary]

    return None


def dual_bht_class_grid(hit_value, bht_bytes):
    """Return a 16x16 class grid for mixed DUAL terrain tiles, or None.

    HIT primary owns BHT bit 0 cells; HIT secondary owns bit 1 cells. The BHT
    mask is 8x8, so each terrain cell expands to a 2x2 pixel block for edge
    matching. This is used only for edge strips: center/taxonomy still come
    from decoded pixels because they describe the tile artwork/candidate role.
    """
    dual = (hit_value & 0x8000) != 0
    if not dual:
        return None

    primary = hit_value & 0x0F
    secondary = (hit_value >> 4) & 0x0F
    primary_class = CLASS_FOR_TERRAIN.get(primary)
    secondary_class = CLASS_FOR_TERRAIN.get(secondary)
    if not primary_class or not secondary_class or primary_class == secondary_class:
        return None

    grid = [[primary_class] * 16 for _ in range(16)]
    for br in range(8):
        row = bht_bytes[br]
        for bc in range(8):
            bit = (row >> (7 - bc)) & 1
            cls = secondary_class if bit else primary_class
            for dy in range(2):
                for dx in range(2):
                    grid[br * 2 + dy][bc * 2 + dx] = cls
    return grid


def normalize_dual_edge_grid(grid, bht_grid):
    """Repair impossible DUAL edge noise without flattening visual water edges."""
    if bht_grid is None:
        return None

    if bht_has_snow_owner(bht_grid):
        return None

    out = [row[:] for row in grid]
    for r in range(16):
        for c in range(16):
            # Snow pixels on non-snow DUAL tiles are palette/highlight noise,
            # not terrain. Replace them with the BHT owner class. Keep
            # deep/shallow water shades and "other" transition pixels because
            # they carry the visible shoreline shape.
            if out[r][c] == 'snow' and bht_grid[r][c] != 'snow':
                out[r][c] = bht_grid[r][c]
    return out


def bht_has_snow_owner(bht_grid):
    return any(
        bht_grid[r][c] == 'snow'
        for r in range(16)
        for c in range(16)
    )


def uniform_class_grid(cls):
    return [[cls] * 16 for _ in range(16)]


def terrain_edge_grid(grid, hit_value, bht_grid, full_water_class):
    """Return class-owner edges for matching against char-map semantics.

    The visible ice atlas uses dark water and occasional highlight pixels as
    shoreline art. Those pixels are important for exact visual seams but are
    the wrong data for deciding whether a side faces ice, shallow, or deep
    terrain. For mixed non-snow DUAL tiles, the BHT owner mask is authoritative.
    For snow-involved DUAL tiles we keep the visual grid because the Amiga HIT
    data sometimes encodes snow/ice art using water feature nibbles.
    """
    if full_water_class:
        return uniform_class_grid(full_water_class)
    if bht_grid is not None and not bht_has_snow_owner(bht_grid):
        return bht_grid
    return grid


def normalize_full_water_class(cls, full_class):
    if full_class == 'shallow' and cls in ('deep', 'other'):
        return 'shallow'
    if full_class == 'deep' and cls in ('shallow', 'other'):
        return 'deep'
    return cls


def normalize_full_water_edges(grid, full_class):
    return [
        [normalize_full_water_class(grid[r][c], full_class) for c in range(16)]
        for r in range(16)
    ]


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


def denoise_strip(strip):
    """Remove single-pixel dithering from an edge strip.

    A real class contact at an edge always spans >= 2 adjacent pixels in CF1
    artwork; isolated lone pixels are palette-shading noise (the ice palette
    index doubles as a darker-snow shade, etc.). One synchronous pass:
      - interior: if strip[i-1] == strip[i+1] != strip[i], demote strip[i].
      - boundary: demote strip[0] when strip[1] == strip[2] != strip[0]
        (so a real 2-pixel run starting at pos 0 survives). Same at pos 15.
    """
    n = len(strip)
    out = list(strip)
    for i in range(1, n - 1):
        if strip[i] != strip[i - 1] and strip[i - 1] == strip[i + 1]:
            out[i] = strip[i - 1]
    if n >= 3 and strip[0] != strip[1] and strip[1] == strip[2]:
        out[0] = strip[1]
    if n >= 3 and strip[n - 1] != strip[n - 2] and strip[n - 2] == strip[n - 3]:
        out[n - 1] = strip[n - 2]
    return out


def strip_to_string(strip):
    return ''.join(GLYPH_FOR_CLASS[c] for c in strip)


def majority_class(items, ignore_other=True):
    c = Counter(items)
    if ignore_other:
        c.pop('other', None)
    if not c:
        return 'other'
    # Tie-break by CLASS_ORDER for determinism.
    best = None
    best_n = -1
    for cls in CLASS_ORDER:
        n = c.get(cls, 0)
        if n > best_n:
            best = cls
            best_n = n
    return best


def edge_profile(strip):
    """Return (leftClass, rightClass, transitionIndex)."""
    left = majority_class(strip[0:4], ignore_other=True)
    right = majority_class(strip[12:16], ignore_other=True)
    # transition: first index where the strip ceases to be left
    # Treat 'other' as matching left to suppress noise.
    ti = 16
    for i, c in enumerate(strip):
        if c == left or c == 'other':
            continue
        ti = i
        break
    return [left, right, ti]


def center_class(grid, tid):
    if tid in CENTER_OVERRIDE:
        return CENTER_OVERRIDE[tid]
    inner = []
    for r in range(4, 12):
        for c in range(4, 12):
            inner.append(grid[r][c])
    return majority_class(inner, ignore_other=True)


def max_connected_component(grid, target):
    """Largest 4-connected region of `target` class in the 16x16 grid."""
    visited = [[False] * 16 for _ in range(16)]
    best = 0
    for r in range(16):
        for c in range(16):
            if visited[r][c] or grid[r][c] != target:
                continue
            stack = [(r, c)]
            size = 0
            while stack:
                rr, cc = stack.pop()
                if rr < 0 or rr >= 16 or cc < 0 or cc >= 16:
                    continue
                if visited[rr][cc] or grid[rr][cc] != target:
                    continue
                visited[rr][cc] = True
                size += 1
                stack.extend([(rr + 1, cc), (rr - 1, cc),
                              (rr, cc + 1), (rr, cc - 1)])
            if size > best:
                best = size
    return best


def tile_taxonomy(grid):
    """Return (primary, role, contents) computed from the full 16x16 grid.

    primary  - area-majority class across all 256 pixels (vs. center_class
               which only looks at the inner 8x8). Tile 2 is `center=ice`
               but `primary=snow` because the edges dominate by area.
    role     - 'plain'   : exactly one class occupies the tile and no other
                           class has even a single pixel.
               'variant' : one class dominates; other classes appear only
                           as dithering (no connected region clears the
                           component threshold). Mixable with plain.
               'combo'   : two or more classes each form a connected region
                           large enough to be a real feature.
    contents - sorted list (CLASS_ORDER) of every class with a connected
               region >= COMPONENT_THRESHOLD pixels. For variant tiles this
               is just [primary]; trace dithered pixels are intentionally
               excluded so byContents["snow|ice"] only returns real combos.
    """
    counts = Counter()
    for r in range(16):
        for c in range(16):
            counts[grid[r][c]] += 1
    counts.pop('other', None)

    if not counts:
        return 'other', 'plain', []

    primary = None
    primary_n = -1
    for cls in CLASS_ORDER:
        n = counts.get(cls, 0)
        if n > primary_n:
            primary = cls
            primary_n = n

    present = [cls for cls in CLASS_ORDER
               if cls != 'other'
               and max_connected_component(grid, cls) >= COMPONENT_THRESHOLD]

    if len(present) >= 2:
        role = 'combo'
        contents = present
    else:
        nonzero = [cls for cls in CLASS_ORDER
                   if cls != 'other' and counts.get(cls, 0) > 0]
        role = 'plain' if len(nonzero) <= 1 else 'variant'
        contents = [primary] if primary != 'other' else []

    return primary, role, contents


def augment_contents_from_terrain_edges(contents, terrain_edges):
    """Add aquatic owner classes that only appear on BHT/HIT edge strips.

    The connected-component taxonomy is intentionally conservative for visual
    pixels, but some real shore pieces only expose shallow/deep as a thin edge
    owner in BHT/HIT. Runtime candidate filters use `contents` to decide whether
    a tile is valid on an aquatic shore, so omitting those semantic edge classes
    incorrectly removes valid transition tiles before scoring.

    Snow is not merged here: snow-involved DUAL HIT records are less reliable
    and are already handled by visual edge strips.
    """
    present = set(contents)
    terrain = ''.join(terrain_edges.values())
    if 'e' in terrain:
        present.add('shallow')
    if 'W' in terrain:
        present.add('deep')
    return [cls for cls in CLASS_ORDER
            if cls != 'other' and cls in present]


def contents_key(contents):
    return '|'.join(contents)


def seam_key(a, b):
    return '|'.join(sorted((a, b)))


def build():
    base = load_blk(os.path.join(DATA_DIR, 'ICEBASE.BLK'))
    sub = load_blk(os.path.join(DATA_DIR, 'ICESUB0.BLK'))
    hit_base = load_raw(os.path.join(DATA_DIR, 'icebase.hit'))
    hit_sub = load_raw(os.path.join(DATA_DIR, 'icesub0.hit'))
    bht_base = load_raw(os.path.join(DATA_DIR, 'icebase.bht'))
    bht_sub = load_raw(os.path.join(DATA_DIR, 'icesub0.bht'))
    base_n = len(base) // 128
    sub_n = len(sub) // 128
    total_n = base_n + sub_n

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

    def bht_for(tid):
        if tid < base_n:
            off = tid * 8
            return bht_base[off:off + 8]
        off = (tid - base_n) * 8
        return bht_sub[off:off + 8]

    tiles = {}
    by_center = {cls: [] for cls in CLASS_ORDER if cls != 'other'}
    by_center['other'] = []
    by_primary = {cls: {'plain': [], 'variant': [], 'combo': []}
                  for cls in CLASS_ORDER if cls != 'other'}
    by_contents = {}
    by_seam = {}

    # Only canonical CF1 transition tiles are processed. The remaining tile
    # IDs in the atlas are trees, fences, buildings, cliffs, and other
    # decorations placed by separate passes - they must never be picked by
    # the edge matcher and there is no point storing their edge strips.
    for tid in range(total_n):
        if not is_canonical(tid):
            continue
        grid = classify_grid(pixels_for(tid))
        hit_value = hit_for(tid)
        bht_grid = dual_bht_class_grid(hit_value, bht_for(tid))
        edge_grid = normalize_dual_edge_grid(grid, bht_grid)
        full_water_class = full_shallow_deep_class(hit_value)
        if edge_grid is None:
            edge_grid = grid
        if full_water_class:
            edge_grid = normalize_full_water_edges(grid, full_water_class)
        edges = {}
        profiles = {}
        semantic_grid = terrain_edge_grid(grid, hit_value, bht_grid, full_water_class)
        terrain_edges = {}
        terrain_profiles = {}
        for edge in ('N', 'E', 'S', 'W'):
            strip = denoise_strip(edge_strip(edge_grid, edge))
            edges[edge] = strip_to_string(strip)
            profiles[edge] = edge_profile(strip)
            semantic_strip = denoise_strip(edge_strip(semantic_grid, edge))
            terrain_edges[edge] = strip_to_string(semantic_strip)
            terrain_profiles[edge] = edge_profile(semantic_strip)

        cc = center_class(grid, tid)
        primary, role, contents = tile_taxonomy(grid)
        contents = augment_contents_from_terrain_edges(contents, terrain_edges)
        if len(contents) >= 2:
            role = 'combo'
        rec = {
            'center': cc,
            'primary': primary,
            'role': role,
            'contents': contents,
            'edges': edges,
            'edgeProfile': profiles,
            'terrainEdges': terrain_edges,
            'terrainEdgeProfile': terrain_profiles,
        }
        tiles[tid] = rec
        by_center.setdefault(cc, []).append(tid)
        if primary in by_primary:
            by_primary[primary][role].append(tid)
        ckey = contents_key(contents)
        if ckey:
            by_contents.setdefault(ckey, []).append(tid)
        for edge, prof in profiles.items():
            a, b = prof[0], prof[1]
            if a == b:
                continue
            key = seam_key(a, b)
            by_seam.setdefault(key, {'N': [], 'E': [], 'S': [], 'W': []})
            by_seam[key][edge].append(tid)

    return tiles, by_center, by_primary, by_contents, by_seam


def emit_js(tiles, by_center, by_primary, by_contents, by_seam):
    """Emit IceTileEdges.js. Compact list-of-pairs for tiles, plain JSON for indexes."""
    lines = []
    lines.append('var MapGen = MapGen || {};')
    lines.append('MapGen.Terrain = MapGen.Terrain || {};')
    lines.append('MapGen.Terrain.Smoothing = MapGen.Terrain.Smoothing || {};')
    lines.append('')
    lines.append('// Auto-generated by Tools/BuildIceEdgeTable.py - DO NOT EDIT.')
    lines.append('// See plan: replace bm-rule matcher with Wang-Tile edge matcher.')
    lines.append('// Edge alphabet: S=snow I=ice e=shallow W=deep .=other')
    lines.append('// Bit order independent: tile.edges.N is a 16-char string,')
    lines.append('// indexed left-to-right (W=col0 -> E=col15 along N/S rows;')
    lines.append('// N=row0 -> S=row15 along E/W cols).')
    lines.append('//')
    lines.append('// Per-tile taxonomy:')
    lines.append('//   center   = inner-8x8 majority class.')
    lines.append('//   primary  = full-tile area-majority class.')
    lines.append('//   role     = "plain" | "variant" | "combo".')
    lines.append('//   contents = visual classes present at >= 8 px plus aquatic terrain-edge classes.')
    lines.append('//   edges        = cleaned visual edge strips.')
    lines.append('//   terrainEdges = HIT/BHT semantic edge-owner strips.')
    lines.append('// Indexes:')
    lines.append('//   byCenter   - center-class lookup used by the native edge matcher.')
    lines.append('//   byPrimary  - byPrimary[class][role] -> [tile ids].')
    lines.append('//   byContents - exact-match key joined by "|", e.g. "snow|ice".')
    lines.append('')
    lines.append('MapGen.Terrain.Smoothing.IceTileEdges = {')

    # tiles
    lines.append('    tiles: {')
    tids = sorted(tiles.keys())
    for tid in tids:
        rec = tiles[tid]
        e = rec['edges']
        p = rec['edgeProfile']
        te = rec['terrainEdges']
        tp = rec['terrainEdgeProfile']
        contents_js = '[' + ', '.join(f'"{c}"' for c in rec['contents']) + ']'
        line = (
            f'        "{tid}": {{ '
            f'center: "{rec["center"]}", '
            f'primary: "{rec["primary"]}", '
            f'role: "{rec["role"]}", '
            f'contents: {contents_js}, '
            f'edges: {{ '
            f'N: "{e["N"]}", E: "{e["E"]}", S: "{e["S"]}", W: "{e["W"]}" '
            f'}}, '
            f'terrainEdges: {{ '
            f'N: "{te["N"]}", E: "{te["E"]}", S: "{te["S"]}", W: "{te["W"]}" '
            f'}}, '
            f'edgeProfile: {{ '
            f'N: {json.dumps(p["N"])}, E: {json.dumps(p["E"])}, '
            f'S: {json.dumps(p["S"])}, W: {json.dumps(p["W"])} '
            f'}}, '
            f'terrainEdgeProfile: {{ '
            f'N: {json.dumps(tp["N"])}, E: {json.dumps(tp["E"])}, '
            f'S: {json.dumps(tp["S"])}, W: {json.dumps(tp["W"])} '
            f'}} }},'
        )
        lines.append(line)
    if lines[-1].endswith(','):
        lines[-1] = lines[-1][:-1]
    lines.append('    },')
    lines.append('')

    # byCenter: compact center-class index consumed by the native edge matcher.
    lines.append('    byCenter: {')
    keys = sorted(k for k in by_center if by_center[k])
    for i, k in enumerate(keys):
        ids = ', '.join(str(t) for t in by_center[k])
        sep = ',' if i + 1 < len(keys) else ''
        lines.append(f'        {k}: [{ids}]{sep}')
    lines.append('    },')
    lines.append('')

    # byPrimary (new): area-weighted classification split by role.
    lines.append('    byPrimary: {')
    primary_keys = [c for c in CLASS_ORDER
                    if c != 'other' and any(by_primary.get(c, {}).values())]
    for i, k in enumerate(primary_keys):
        roles = by_primary[k]
        parts = []
        for role in ('plain', 'variant', 'combo'):
            ids = ', '.join(str(t) for t in roles.get(role, []))
            parts.append(f'{role}: [{ids}]')
        sep = ',' if i + 1 < len(primary_keys) else ''
        lines.append(f'        {k}: {{ {", ".join(parts)} }}{sep}')
    lines.append('    },')
    lines.append('')

    # byContents (new): exact-match lookup by content composition.
    lines.append('    byContents: {')
    contents_keys = sorted(by_contents.keys(),
                           key=lambda k: (k.count('|'), k))
    for i, k in enumerate(contents_keys):
        ids = ', '.join(str(t) for t in by_contents[k])
        sep = ',' if i + 1 < len(contents_keys) else ''
        lines.append(f'        "{k}": [{ids}]{sep}')
    lines.append('    }')

    lines.append('};')
    lines.append('')
    return '\n'.join(lines)


def emit_txt(tiles, by_center, by_primary, by_contents, by_seam):
    out = []
    out.append('# Ice tile edge table (generated)')
    out.append('# Edge alphabet: S=snow I=ice e=shallow W=deep .=other')
    out.append(f'# tiles={len(tiles)}')
    out.append('')
    for tid in sorted(tiles.keys()):
        rec = tiles[tid]
        e = rec['edges']
        p = rec['edgeProfile']
        te = rec['terrainEdges']
        tp = rec['terrainEdgeProfile']
        out.append(
            f'tile {tid:3d}  center={rec["center"]:<8}  '
            f'primary={rec["primary"]:<8}  role={rec["role"]:<8}  '
            f'contents={rec["contents"]}'
        )
        out.append(
            f'           edges    '
            f'N="{e["N"]}"  E="{e["E"]}"  S="{e["S"]}"  W="{e["W"]}"'
        )
        out.append(
            f'           terrain  '
            f'N="{te["N"]}"  E="{te["E"]}"  S="{te["S"]}"  W="{te["W"]}"'
        )
        out.append(
            f'           profile  '
            f'N={p["N"]}  E={p["E"]}  S={p["S"]}  W={p["W"]}'
        )
        out.append(
            f'           terrainp '
            f'N={tp["N"]}  E={tp["E"]}  S={tp["S"]}  W={tp["W"]}'
        )
    out.append('')
    out.append('## byCenter summary')
    for cls in sorted(by_center.keys()):
        ids = by_center[cls]
        if not ids:
            continue
        out.append(f'  {cls:<8}  ({len(ids)})  {ids}')
    out.append('')
    out.append('## byPrimary summary (area-weighted, split by role)')
    for cls in CLASS_ORDER:
        if cls == 'other':
            continue
        roles = by_primary.get(cls, {})
        for role in ('plain', 'variant', 'combo'):
            ids = roles.get(role, [])
            if ids:
                out.append(f'  {cls:<8} {role:<8}  ({len(ids)})  {ids}')
    out.append('')
    out.append('## byContents summary (exact-match)')
    for k in sorted(by_contents.keys(), key=lambda k: (k.count('|'), k)):
        ids = by_contents[k]
        out.append(f'  "{k}"  ({len(ids)})  {ids}')
    out.append('')
    out.append('## bySeam summary (unordered class pair -> {edge: [tile ids]})')
    for k in sorted(by_seam.keys()):
        rec = by_seam[k]
        total = sum(len(v) for v in rec.values())
        out.append(f'  {k}  total={total}')
        for edge in ('N', 'E', 'S', 'W'):
            if rec[edge]:
                out.append(f'    {edge}: {rec[edge]}')
    return '\n'.join(out) + '\n'


def main():
    tiles, by_center, by_primary, by_contents, by_seam = build()
    os.makedirs(DOC_DIR, exist_ok=True)
    os.makedirs(os.path.dirname(JS_OUT), exist_ok=True)

    with open(JS_OUT, 'w') as f:
        f.write(emit_js(tiles, by_center, by_primary, by_contents, by_seam))
    print(f'wrote {JS_OUT}')

    with open(TXT_OUT, 'w') as f:
        f.write(emit_txt(tiles, by_center, by_primary, by_contents, by_seam))
    print(f'wrote {TXT_OUT}')

    print(f'  tiles={len(tiles)}')
    for cls in CLASS_ORDER:
        n = len(by_center.get(cls, []))
        if n:
            print(f'  byCenter[{cls}]={n}')
    for cls in CLASS_ORDER:
        if cls == 'other':
            continue
        roles = by_primary.get(cls, {})
        parts = [f'{r}={len(roles.get(r, []))}'
                 for r in ('plain', 'variant', 'combo')
                 if roles.get(r)]
        if parts:
            print(f'  byPrimary[{cls}]: {", ".join(parts)}')
    print(f'  byContents keys={len(by_contents)}')
    print(f'  bySeam keys={len(by_seam)}')


if __name__ == '__main__':
    main()
