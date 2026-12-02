"""Build pixel/HIT/BHT metadata for tagged ice tree tiles.

This is the tree-cover equivalent of the ice HIT/BHT dump: it reads the
TileTagger `Ice/Amiga_sub0 :: Tree` group for manual trunk/stamp semantics,
adds the known green canopy tile IDs, decodes ICEBASE/ICESUB0 tile pixels, and
emits data the tree renderer can use without mining shipped-map adjacency.

Outputs:
  - Documentation/IceTreeTileData.json
  - Documentation/IceTreeTileData.txt
  - Run/Scripts/Common/Generated/Terrain.Ice.TreeRuntime.Sub0.js
"""
from __future__ import annotations

import json
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(HERE.parent / "Lib"))
import dernc  # noqa: E402
from cf1_loader import load_map  # noqa: E402

DATA_DIR = REPO / "Run" / "Data" / "Amiga"
TILEGROUPS = REPO / "Run" / "Scripts" / "Tools" / "TileGroups.json"
JSON_OUT = REPO / "Documentation" / "IceTreeTileData.json"
TXT_OUT = REPO / "Documentation" / "IceTreeTileData.txt"
RUNTIME_OUT = REPO / "Run" / "Scripts" / "Common" / "Generated" / "Terrain.Ice.TreeRuntime.Sub0.js"

TREE_GROUP_SET = "Ice/Amiga_sub0"
TREE_GROUP_NAME = "Tree"

# Green canopy/top/fill tile IDs. These are visual tree material, independent
# of HIT type 3, which is gameplay "bounce off" rather than tree semantics.
GREEN_TREE_TILES = {
    152, 153, 154, 155,
    170, 171, 172, 173, 174, 175,
    193, 194, 195, 196, 197, 198, 199,
    215, 216, 217, 218, 219,
    230, 231, 232, 235, 236, 237, 238, 239,
    251, 360, 380,
}
TRUNK_BODY_TILES = {190, 191, 192, 210, 211, 212, 213, 214}
TREE_BODY_TILES = GREEN_TREE_TILES | TRUNK_BODY_TILES
TREE_ROLE_SHAPE_TILES = TREE_BODY_TILES | {233, 234}

# Ice palette classes used by the tree artwork. Only 13/14 are green canopy
# pixels; trunk, bark, shadow and dark outline pixels must not count as canopy
# edge connections.
CANOPY_PIXEL_INDICES = {13, 14}
TRUNK_PIXEL_INDICES = {10, 11, 12}
OUTLINE_PIXEL_INDICES = {4, 5, 6}
GROUND_PIXEL_INDICES = {1, 2, 3, 7, 8}
EDGE_CONNECT_THRESHOLD = 4

HIT_NAMES = {
    0: "Ground",
    3: "SolidObstacle",
    5: "ShallowWater",
    6: "DeepWater",
    7: "SlowGround",
    8: "SlipperyGround",
}

DIRS8 = [
    ("NW", -1, -1), ("N", 0, -1), ("NE", 1, -1),
    ("W", -1, 0),                 ("E", 1, 0),
    ("SW", -1, 1),  ("S", 0, 1),  ("SE", 1, 1),
]
SHAPE_OFFSETS = [
    (-1, -1), (0, -1), (1, -1),
    (-1, 0),           (1, 0),
    (-1, 1),  (0, 1),  (1, 1),
]


def load_blk(path: Path) -> bytes:
    return dernc.unpack(path.read_bytes())


def tile_pixels(blk: bytes, tid: int) -> list[list[int]]:
    base = tid * 128
    rows = [[0] * 16 for _ in range(16)]
    for plane in range(4):
        for row in range(16):
            off = base + plane * 32 + row * 2
            word = (blk[off] << 8) | blk[off + 1]
            for x in range(16):
                if (word >> (15 - x)) & 1:
                    rows[row][x] |= 1 << plane
    return rows


def flatten_stamp(stamp: list[list[int | None]]) -> list[int]:
    out = []
    for row in stamp or []:
        for tid in row or []:
            if isinstance(tid, int):
                out.append(tid)
    return out


def load_tree_groups() -> tuple[dict[str, list[list[int]]], dict[int, list[str]], dict[int, list[dict]]]:
    payload = json.loads(TILEGROUPS.read_text(encoding="utf-8"))
    groups = payload.get("sets", {}).get(TREE_GROUP_SET, [])
    group = next((g for g in groups if g.get("name") == TREE_GROUP_NAME), None)
    if not group:
        raise RuntimeError(f"missing TileGroups group {TREE_GROUP_SET} :: {TREE_GROUP_NAME}")

    names = group.get("stampNames") or []
    by_group: dict[str, list[list[int]]] = defaultdict(list)
    tile_groups: dict[int, list[str]] = defaultdict(list)
    tile_placements: dict[int, list[dict]] = defaultdict(list)

    for i, stamp in enumerate(group.get("stamps") or []):
        name = names[i] if i < len(names) and names[i] else "default"
        ids = flatten_stamp(stamp)
        if not ids:
            continue
        by_group[name].append(ids)
        height = len(stamp or [])
        width = max((len(row or []) for row in stamp or []), default=0)
        for tid in ids:
            if name not in tile_groups[tid]:
                tile_groups[tid].append(name)
        for row_index, row in enumerate(stamp or []):
            for col_index, tid in enumerate(row or []):
                if not isinstance(tid, int):
                    continue
                tile_placements[tid].append({
                    "group": name,
                    "stampIndex": len(by_group[name]) - 1,
                    "row": row_index,
                    "col": col_index,
                    "height": height,
                    "width": width,
                })

    return dict(by_group), dict(tile_groups), dict(tile_placements)


def hit_for(hit: bytes, tid: int) -> int:
    off = tid * 2
    return (hit[off] << 8) | hit[off + 1]


def bht_for(bht: bytes, tid: int) -> list[int]:
    off = tid * 8
    return list(bht[off:off + 8])


def hit_parts(value: int) -> dict:
    primary = value & 0x0F
    secondary = (value >> 4) & 0x0F
    return {
        "value": value,
        "dual": (value & 0x8000) != 0,
        "primary": primary,
        "secondary": secondary,
        "primaryName": HIT_NAMES.get(primary, f"?{primary}"),
        "secondaryName": HIT_NAMES.get(secondary, f"?{secondary}"),
    }


def bht_bounce_mask(hit: dict, bht: list[int]) -> list[str]:
    primary_bounce = hit["primary"] == 3
    secondary_bounce = hit["secondary"] == 3
    rows = []
    for r in range(8):
        row = ""
        byte = bht[r]
        for c in range(8):
            bit = (byte >> (7 - c)) & 1
            is_bounce = secondary_bounce if bit else primary_bounce
            row += "B" if is_bounce else "."
        rows.append(row)
    return rows


def classify_pixel(idx: int) -> str:
    if idx in CANOPY_PIXEL_INDICES:
        return "tree"
    if idx in TRUNK_PIXEL_INDICES:
        return "trunk"
    if idx in OUTLINE_PIXEL_INDICES:
        return "outline"
    if idx in GROUND_PIXEL_INDICES:
        return "ground"
    return "empty"


def pixel_mask_16(pixels: list[list[int]]) -> list[str]:
    glyph = {"tree": "T", "trunk": "B", "outline": "o", "ground": "S", "empty": "."}
    return [
        "".join(glyph[classify_pixel(pixels[r][c])] for c in range(16))
        for r in range(16)
    ]


def pixel_mask_8(pixels: list[list[int]]) -> list[str]:
    rows = []
    for r in range(8):
        row = ""
        for c in range(8):
            counts = Counter()
            for dy in range(2):
                for dx in range(2):
                    counts[classify_pixel(pixels[r * 2 + dy][c * 2 + dx])] += 1
            row += "T" if counts["tree"] >= 2 else "."
        rows.append(row)
    return rows


def edge_strip(mask16: list[str], edge: str) -> str:
    if edge == "N":
        return mask16[0]
    if edge == "S":
        return mask16[15]
    if edge == "W":
        return "".join(row[0] for row in mask16)
    if edge == "E":
        return "".join(row[15] for row in mask16)
    raise ValueError(edge)


def edge_profile(mask16: list[str]) -> dict:
    out = {}
    for edge in ("N", "E", "S", "W"):
        strip = edge_strip(mask16, edge)
        tree = strip.count("T")
        trunk = strip.count("B")
        outline = strip.count("o")
        ground = strip.count("S")
        empty = strip.count(".")
        out[edge] = {
            "strip": strip,
            "tree": tree,
            "trunk": trunk,
            "outline": outline,
            "ground": ground,
            "empty": empty,
            "connects": tree >= EDGE_CONNECT_THRESHOLD,
        }
    return out


def classify_family_tile(tid: int, manual_groups: dict[int, list[str]], family: set[int]) -> str:
    if tid in manual_groups:
        return "manual:" + "|".join(manual_groups[tid])
    if tid in GREEN_TREE_TILES:
        return "green"
    if tid in family:
        return "tree"
    return "other"


def collect_authored_adjacency(family: set[int], manual_groups: dict[int, list[str]]) -> dict:
    by_tile = {
        tid: {
            edge: {"classCounts": Counter(), "tileCounts": Counter()}
            for edge, _, _ in DIRS8
        }
        for tid in sorted(family)
    }
    occurrences = Counter()
    map_count = 0

    for path in sorted((REPO / "Run" / "Data" / "Amiga").glob("mapm*.map")):
        world = load_map(path)
        if not world or world.get("prefix") != "ice":
            continue
        map_count += 1
        tiles = world["tiles"]
        width, height = world["width"], world["height"]
        for y in range(height):
            for x in range(width):
                tid = tiles[y][x] & 0x1FF
                if tid not in family:
                    continue
                occurrences[tid] += 1
                for edge, dx, dy in DIRS8:
                    nx, ny = x + dx, y + dy
                    if nx < 0 or ny < 0 or nx >= width or ny >= height:
                        ntid = -1
                        nclass = "oob"
                    else:
                        ntid = tiles[ny][nx] & 0x1FF
                        nclass = classify_family_tile(ntid, manual_groups, family)
                    by_tile[tid][edge]["classCounts"][nclass] += 1
                    by_tile[tid][edge]["tileCounts"][ntid] += 1

    out = {
        "mapCount": map_count,
        "occurrences": {str(k): occurrences[k] for k in sorted(occurrences)},
        "byTile": {},
    }
    for tid in sorted(by_tile):
        rec = {}
        for edge, _, _ in DIRS8:
            edge_rec = by_tile[tid][edge]
            rec[edge] = {
                "classCounts": dict(sorted(edge_rec["classCounts"].items())),
                "topTiles": [[tile, count] for tile, count in edge_rec["tileCounts"].most_common(12)],
            }
        out["byTile"][str(tid)] = rec
    return out


def collect_authored_bottom_keys() -> dict:
    counts: dict[str, Counter] = defaultdict(Counter)
    samples: dict[str, list[dict]] = defaultdict(list)
    edge_counts: dict[str, Counter] = defaultdict(Counter)
    edge_samples: dict[str, list[dict]] = defaultdict(list)

    def is_tree_body(tiles: list[list[int]], x: int, y: int) -> bool:
        if y < 0 or x < 0 or y >= len(tiles) or x >= len(tiles[y]):
            return False
        return (tiles[y][x] & 0x1FF) in TREE_BODY_TILES

    def shape_key(tiles: list[list[int]], x: int, y: int) -> str:
        return "".join(
            "T" if is_tree_body(tiles, x + dx, y + dy) else "."
            for dx, dy in SHAPE_OFFSETS
        )

    def edge_suffix(x: int, y: int, width: int, height: int) -> str:
        side = "L" if x == 0 else "R" if x == width - 1 else "I"
        bottom = "B" if y == height - 1 else "N"
        return f"|{side}|{bottom}"

    for path in sorted((REPO / "Run" / "Data" / "Amiga").glob("mapm*.map")):
        world = load_map(path)
        if not world or world.get("prefix") != "ice":
            continue
        tiles = world["tiles"]
        width, height = world["width"], world["height"]
        for y in range(height):
            for x in range(width):
                if not is_tree_body(tiles, x, y) or is_tree_body(tiles, x, y + 1):
                    continue
                tid = tiles[y][x] & 0x1FF
                if tid == 213:
                    kind = "leftedge"
                elif tid == 214:
                    kind = "rightedge"
                elif tid in (210, 211, 212):
                    kind = "middle"
                elif tid in GREEN_TREE_TILES:
                    kind = "canopy"
                else:
                    kind = "other"
                key = shape_key(tiles, x, y)
                counts[key][kind] += 1
                if len(samples[key]) < 6:
                    samples[key].append({
                        "map": path.name,
                        "x": x,
                        "y": y,
                        "tile": tid,
                        "kind": kind,
                    })

                edge_key = key + edge_suffix(x, y, width, height)
                edge_counts[edge_key][kind] += 1
                if len(edge_samples[edge_key]) < 6:
                    edge_samples[edge_key].append({
                        "map": path.name,
                        "x": x,
                        "y": y,
                        "tile": tid,
                        "kind": kind,
                    })

    def selected_kind_for(counter: Counter, min_support: int) -> str:
        left = counter["leftedge"]
        right = counter["rightedge"]
        middle = counter["middle"]
        canopy = counter["canopy"] + counter["other"]
        if left >= min_support and left > middle and left > right and left > canopy:
            return "leftedge"
        if right >= min_support and right > middle and right > left and right > canopy:
            return "rightedge"
        if middle >= min_support and middle > left and middle > right and middle > canopy:
            return "middle"
        return ""

    def build_selection(source: dict[str, Counter], source_samples: dict[str, list[dict]], min_support: int) -> tuple[dict, dict]:
        by_key = {}
        selected = {"leftedge": [], "rightedge": [], "middle": []}
        for key in sorted(source):
            selected_kind = selected_kind_for(source[key], min_support)
            if selected_kind:
                selected[selected_kind].append(key)
            by_key[key] = {
                "counts": dict(sorted(source[key].items())),
                "selected": selected_kind,
                "samples": source_samples[key],
            }
        return by_key, selected

    by_key, selected = build_selection(counts, samples, 3)
    by_edge_key, selected_with_edge = build_selection(edge_counts, edge_samples, 2)

    return {
        "keyOrder": "NW,N,NE,W,E,SW,S,SE",
        "edgeSuffix": "|L/R/I|B/N where L/R/I is map side and B/N is bottom row",
        "byKey": by_key,
        "byEdgeKey": by_edge_key,
        "selected": selected,
        "selectedWithEdge": selected_with_edge,
    }


def collect_authored_canopy_keys() -> dict:
    counts: dict[str, Counter] = defaultdict(Counter)
    samples: dict[str, list[dict]] = defaultdict(list)

    def is_tree_body(tiles: list[list[int]], x: int, y: int) -> bool:
        if y < 0 or x < 0 or y >= len(tiles) or x >= len(tiles[y]):
            return False
        return (tiles[y][x] & 0x1FF) in TREE_BODY_TILES

    def shape_key(tiles: list[list[int]], x: int, y: int) -> str:
        return "".join(
            "T" if is_tree_body(tiles, x + dx, y + dy) else "."
            for dx, dy in SHAPE_OFFSETS
        )

    for path in sorted((REPO / "Run" / "Data" / "Amiga").glob("mapm*.map")):
        world = load_map(path)
        if not world or world.get("prefix") != "ice":
            continue
        tiles = world["tiles"]
        width, height = world["width"], world["height"]
        for y in range(height):
            for x in range(width):
                tid = tiles[y][x] & 0x1FF
                if tid not in GREEN_TREE_TILES:
                    continue
                key = shape_key(tiles, x, y)
                counts[key][tid] += 1
                if len(samples[key]) < 6:
                    samples[key].append({
                        "map": path.name,
                        "x": x,
                        "y": y,
                        "tile": tid,
                    })

    by_key = {}
    candidates = {}
    for key in sorted(counts):
        total = sum(counts[key].values())
        if total < 3:
            continue
        ranked = counts[key].most_common()
        dom_tile, dom_count = ranked[0]
        dom_share = dom_count / total
        if dom_share >= 0.65:
            selected = [dom_tile]
        else:
            selected = [
                tid for tid, count in ranked
                if count >= 2 or (count / total) >= 0.03
            ]
        candidates[key] = selected
        by_key[key] = {
            "total": total,
            "dominant": dom_tile,
            "dominantShare": round(dom_share, 4),
            "counts": {str(tid): count for tid, count in ranked},
            "candidates": selected,
            "samples": samples[key],
        }

    return {
        "keyOrder": "NW,N,NE,W,E,SW,S,SE",
        "byKey": by_key,
        "candidates": candidates,
    }


def collect_authored_middle_pair_keys() -> dict:
    counts: dict[str, Counter] = defaultdict(Counter)
    samples: dict[str, list[dict]] = defaultdict(list)

    def is_tree_role_shape(tiles: list[list[int]], x: int, y: int) -> bool:
        if y < 0 or x < 0 or y >= len(tiles) or x >= len(tiles[y]):
            return False
        return (tiles[y][x] & 0x1FF) in TREE_ROLE_SHAPE_TILES

    def is_tree_body(tiles: list[list[int]], x: int, y: int) -> bool:
        if y < 0 or x < 0 or y >= len(tiles) or x >= len(tiles[y]):
            return False
        return (tiles[y][x] & 0x1FF) in TREE_BODY_TILES

    def shape_key(tiles: list[list[int]], x: int, y: int, predicate) -> str:
        return "".join(
            "T" if predicate(tiles, x + dx, y + dy) else "."
            for dx, dy in SHAPE_OFFSETS
        )

    def edge_suffix(x: int, y: int, width: int, height: int) -> str:
        side = "L" if x == 0 else "R" if x == width - 1 else "I"
        bottom = "B" if y == height - 1 else "N"
        return f"|{side}|{bottom}"

    for path in sorted((REPO / "Run" / "Data" / "Amiga").glob("mapm*.map")):
        world = load_map(path)
        if not world or world.get("prefix") != "ice":
            continue
        tiles = world["tiles"]
        width, height = world["width"], world["height"]
        for y in range(1, height):
            for x in range(width):
                if not is_tree_role_shape(tiles, x, y) or not is_tree_role_shape(tiles, x, y - 1):
                    continue
                top = tiles[y - 1][x] & 0x1FF
                base = tiles[y][x] & 0x1FF
                is_middle_pair = top in (190, 191, 192) and base in (210, 211, 212)
                kind = "middle" if is_middle_pair else "other"
                seen_keys: set[str] = set()
                for predicate in (is_tree_body, is_tree_role_shape):
                    if not predicate(tiles, x, y) or not predicate(tiles, x, y - 1):
                        continue
                    key = shape_key(tiles, x, y - 1, predicate) + "/" + shape_key(tiles, x, y, predicate) + edge_suffix(x, y, width, height)
                    if key in seen_keys:
                        continue
                    seen_keys.add(key)
                    counts[key][kind] += 1
                    if len(samples[key]) < 6:
                        samples[key].append({
                            "map": path.name,
                            "x": x,
                            "y": y,
                            "top": top,
                            "base": base,
                            "kind": kind,
                        })

    by_key = {}
    selected = []
    for key in sorted(counts):
        middle = counts[key]["middle"]
        other = counts[key]["other"]
        selected_key = middle >= 1 and middle > other
        if selected_key:
            selected.append(key)
        by_key[key] = {
            "counts": dict(sorted(counts[key].items())),
            "selected": selected_key,
            "samples": samples[key],
        }

    return {
        "keyOrder": "topShape/baseShape|L/R/I|B/N",
        "byKey": by_key,
        "selected": selected,
    }


def build() -> tuple[dict, dict]:
    by_group, tile_groups, tile_placements = load_tree_groups()
    family = set(tile_groups) | GREEN_TREE_TILES
    tile_ids = sorted(family)

    base_blk = load_blk(DATA_DIR / "icebase.blk")
    sub_blk = load_blk(DATA_DIR / "icesub0.blk")
    blk = base_blk + sub_blk
    hit = (DATA_DIR / "icebase.hit").read_bytes() + (DATA_DIR / "icesub0.hit").read_bytes()
    bht = (DATA_DIR / "icebase.bht").read_bytes() + (DATA_DIR / "icesub0.bht").read_bytes()

    tiles = {}
    for tid in tile_ids:
        pixels = tile_pixels(blk, tid)
        counts = Counter(v for row in pixels for v in row)
        class_counts = Counter(classify_pixel(v) for row in pixels for v in row)
        mask16 = pixel_mask_16(pixels)
        mask8 = pixel_mask_8(pixels)
        h = hit_parts(hit_for(hit, tid))
        b = bht_for(bht, tid)
        edges = edge_profile(mask16)
        tiles[str(tid)] = {
            "semantic": classify_family_tile(tid, tile_groups, family),
            "groups": tile_groups.get(tid, []),
            "isGreenTreeTile": tid in GREEN_TREE_TILES,
            "placements": tile_placements.get(tid, []),
            "hit": h,
            "bhtHex": "".join(f"{x:02x}" for x in b),
            "bhtBounceMask": bht_bounce_mask(h, b),
            "pixelCounts": {str(k): counts[k] for k in sorted(counts)},
            "classCounts": {k: class_counts[k] for k in ("tree", "trunk", "outline", "ground", "empty")},
            "pixelTreeMask8": mask8,
            "edges": edges,
            "connects": {k: edges[k]["connects"] for k in ("N", "E", "S", "W")},
        }

    return {
        "groups": by_group,
        "greenTiles": sorted(GREEN_TREE_TILES),
        "tiles": tiles,
        "authoredAdjacency": collect_authored_adjacency(family, tile_groups),
        "authoredBottomKeys": collect_authored_bottom_keys(),
        "authoredCanopyKeys": collect_authored_canopy_keys(),
        "authoredMiddlePairKeys": collect_authored_middle_pair_keys(),
    }, by_group


def emit_txt(data: dict) -> str:
    lines = [
        "# Ice tree tile data",
        "# Generated by Tools/Build/BuildIceTreeTileData.py",
        "# Glyphs: T=green canopy, B=trunk/bark, o=outline/shadow, S=ground/snow/ice, .=empty/other",
        "# HIT type 3 is SolidObstacle, not tree identity.",
        "",
        "Groups:",
    ]
    for name in sorted(data["groups"]):
        lines.append(f"  {name}: {data['groups'][name]}")
    lines.append(f"Green tiles: {data['greenTiles']}")
    lines.append(
        "Authored adjacency maps: "
        f"{data['authoredAdjacency']['mapCount']} ice maps scanned"
    )
    bottom_keys = data.get("authoredBottomKeys", {}).get("selected", {})
    bottom_edge_keys = data.get("authoredBottomKeys", {}).get("selectedWithEdge", {})
    lines.append(
        "Authored bottom keys: "
        f"leftedge={bottom_keys.get('leftedge', [])} "
        f"rightedge={bottom_keys.get('rightedge', [])} "
        f"middle={bottom_keys.get('middle', [])}"
    )
    lines.append(
        "Authored bottom edge keys: "
        f"leftedge={bottom_edge_keys.get('leftedge', [])} "
        f"rightedge={bottom_edge_keys.get('rightedge', [])} "
        f"middle={bottom_edge_keys.get('middle', [])}"
    )
    canopy_keys = data.get("authoredCanopyKeys", {}).get("candidates", {})
    lines.append(f"Authored canopy keys: {len(canopy_keys)} shape candidates")
    middle_pair_keys = data.get("authoredMiddlePairKeys", {}).get("selected", [])
    lines.append(f"Authored middle pair keys: {len(middle_pair_keys)} pair candidates")
    lines.append("")

    for tid in sorted(data["tiles"], key=lambda x: int(x)):
        rec = data["tiles"][tid]
        h = rec["hit"]
        placement_str = " ".join(
            f"{p['group']}[{p['stampIndex']}]:r{p['row']}c{p['col']}/{p['height']}x{p['width']}"
            for p in rec.get("placements", [])
        )
        lines.append(
            f"tile {int(tid):3d}  semantic={rec['semantic']}  groups={','.join(rec['groups'])}  "
            f"hit=0x{h['value']:04x} primary={h['primaryName']}({h['primary']}) "
            f"secondary={h['secondaryName']}({h['secondary']})"
            f"{' DUAL' if h['dual'] else ''}"
        )
        lines.append(f"         placements {placement_str}")
        lines.append(f"         bht={rec['bhtHex']}")
        lines.append("         bht-bounce:")
        for row in rec["bhtBounceMask"]:
            lines.append(f"         {row}")
        lines.append("         pixel-tree-8:")
        for row in rec["pixelTreeMask8"]:
            lines.append(f"         {row}")
        lines.append("         edges:")
        for edge in ("N", "E", "S", "W"):
            e = rec["edges"][edge]
            lines.append(
                f"           {edge} connects={str(e['connects']).lower():5s} "
                f"green={e['tree']:2d} trunk={e['trunk']:2d} outline={e['outline']:2d} "
                f"ground={e['ground']:2d} empty={e['empty']:2d} "
                f"{e['strip']}"
            )
        counts = " ".join(f"{k}:{v}" for k, v in rec["classCounts"].items())
        pixels = " ".join(f"{k}:{v}" for k, v in rec["pixelCounts"].items())
        lines.append(f"         classes {counts}")
        lines.append(f"         pixels  {pixels}")
        adj = data["authoredAdjacency"]["byTile"].get(tid)
        if adj:
            lines.append("         authored-neighbours:")
            for edge, _, _ in DIRS8:
                edge_rec = adj[edge]
                cls = " ".join(f"{k}:{v}" for k, v in edge_rec["classCounts"].items() if v)
                tops = " ".join(f"{tile}x{count}" for tile, count in edge_rec["topTiles"][:6])
                lines.append(f"           {edge:<2} {cls} :: {tops}")
        lines.append("")
    return "\n".join(lines)


def compact_runtime_data(data: dict) -> dict:
    candidates: dict[str, list[int]] = defaultdict(list)
    connect_threshold = EDGE_CONNECT_THRESHOLD
    for tid, rec in data["tiles"].items():
        if rec.get("semantic") != "green":
            continue
        key = "".join(
            "1" if rec["edges"][edge]["tree"] >= connect_threshold else "0"
            for edge in ("N", "E", "S", "W")
        )
        candidates[key].append(int(tid))

    return {
        "connectOrder": "NESW",
        "connectThreshold": connect_threshold,
        "stacks": data["groups"],
        "bottomKeys": data.get("authoredBottomKeys", {}).get("selected", {}),
        "bottomEdgeKeys": data.get("authoredBottomKeys", {}).get("selectedWithEdge", {}),
        "shapeCandidates": data.get("authoredCanopyKeys", {}).get("candidates", {}),
        "middlePairKeys": data.get("authoredMiddlePairKeys", {}).get("selected", []),
        "candidates": {
            key: sorted(value)
            for key, value in sorted(candidates.items())
        },
        "fallback": {
            "single": [195, 197, 218, 219],
            "fill": [230, 231, 170, 171, 172, 232],
        },
    }


def emit_runtime_js(data: dict) -> str:
    runtime = compact_runtime_data(data)
    return "\n".join([
        "// Generated by Tools/Build/BuildIceTreeTileData.py",
        "// Compact runtime table derived from Documentation/IceTreeTileData.json.",
        "// Candidate keys use connectOrder NESW; 1 means tree pixels connect on that side.",
        "",
        "var Terrain = Terrain || {};",
        "Terrain.Ice = Terrain.Ice || {};",
        "Terrain.Ice.Sub0 = Terrain.Ice.Sub0 || {};",
        "Terrain.Ice.Sub0.TreeRuntime = " + json.dumps(runtime, indent=4) + ";",
        "",
    ])


def main() -> None:
    data, _ = build()
    JSON_OUT.parent.mkdir(parents=True, exist_ok=True)
    TXT_OUT.parent.mkdir(parents=True, exist_ok=True)
    RUNTIME_OUT.parent.mkdir(parents=True, exist_ok=True)
    JSON_OUT.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    TXT_OUT.write_text(emit_txt(data), encoding="utf-8")
    RUNTIME_OUT.write_text(emit_runtime_js(data), encoding="utf-8")
    print(f"wrote {JSON_OUT.relative_to(REPO)} tiles={len(data['tiles'])}")
    print(f"wrote {TXT_OUT.relative_to(REPO)}")
    print(f"wrote {RUNTIME_OUT.relative_to(REPO)}")


if __name__ == "__main__":
    main()
