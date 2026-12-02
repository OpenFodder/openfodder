"""Compile directional tile rules from original Amiga campaign maps and atlases."""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path
from struct import iter_unpack, unpack_from

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "Lib"))

from BuildIcePixelTable import tile_pixels
from dernc import unpack
from tile_semantics import decode_tile_hit, DRY_ROUTE_BLOCKING_FEATURES, DROP_FEATURES, TileHit, WATER_FEATURES


ROLES = ("ground", "cover", "room", "water", "road", "wall", "secondary", "shore", "pit", "pitEdge",
         "canopyFoot", "solidEdge", "secondaryEdge", "pitApron", "pitFace", "secondaryShore")
# Atlas families verified against the original rendered maps. Only tiles with
# the requested HIT/BHT semantics and original-map observations are emitted.
FAMILIES = {
    "cf1_des": {
        "ground": [0, 1, 2, 3, 4, 19, 21, 22],
        "secondary": [95, 96],
        "secondaryEdge": [55, 115, 116, 135, 136, 137, 151, 152, 155, 171, 172],
        "road": [244, 245, 341, 361, 366, 367, 368, 369, 386, 387, 388, 389],
    },
    "cf2_des": {
        "ground": [0, 1, 2, 3, 4, 19, 21, 22, 24, 25, 40, 63, 64, 85, 86, 134,
                   135, 136, 140, 141, 151, 152, 168, 170, 171, 172, 205, 225],
        "secondary": [218, 219, 236, 237, 238, 280, 281, 282, 283, 284, 285, 292,
                      293, 298, 299, 318, 319, 338, 339],
        "water": [245],
        "shore": [360, 361, 366, 367, 368, 369, 370, 371, 378, 379, 380, 381, 388,
                  389, 390, 391, 398],
    },
    "cf1_mor": {
        "ground": [0, 1, 20, 21, 40, 41, 42, 43],
        "secondary": [60, 61, 80, 81, 100, 101, 153],
        "secondaryEdge": [63, 64, 82, 83, 84, 85, 86, 102, 103, 104, 105, 119,
                          120, 121, 122, 123, 124, 125, 139, 140, 141, 142, 143, 150],
        "cover": [2, 3, 4, 5, 6, 8, 13, 19, 24, 38, 39, 57, 58, 59, 70, 71, 72,
                  73, 74, 75, 77, 78, 79, 90, 91, 92, 93, 94, 95, 97, 98, 99, 110, 111, 112],
        "solidEdge": [9, 11, 14, 15, 16, 17, 22, 23, 25, 26, 27, 28, 30, 31, 32, 33,
                      35, 36, 37, 44, 47, 50, 51, 52, 53, 67, 69, 87, 88, 106, 107,
                      108, 109, 126, 127, 128, 129],
        "canopyFoot": [42, 43, 45, 46, 56],
        "water": [193, 194],
        "shore": [134, 135, 136, 137, 154, 155, 156, 157, 158, 159, 173, 174, 175,
                  177, 178, 179, 197, 198, 199, 213, 214, 215, 216, 217, 218, 219,
                  233, 234, 235, 236, 237, 238, 239],
        "road": [76, 96, 131, 132, 151, 163, 164, 165, 166, 172, 184, 185,
                 186, 187, 192, 204, 205, 207, 212, 226, 228, 229, 230, 231,
                 232, 244, 245, 264, 284, 304, 383],
    },
    "cf2_jun": {
        "ground": [21, 41, 60, 61, 80, 81, 100, 101, 140, 160, 163, 184, 185, 205, 225, 317],
        "secondary": [0, 1, 20, 40, 120, 164, 172, 187, 191, 211],
        "secondaryEdge": [62, 63, 64, 65, 66, 82, 83, 84, 85, 86, 102, 103, 104, 105,
                          119, 121, 122, 124, 130, 139, 141, 142, 143, 150, 153, 192,
                          195, 196, 212, 316, 338, 358],
        "cover": [2, 3, 4, 7, 10, 13, 16, 18, 22, 23, 24, 27, 30, 33, 35, 36, 38,
                  39, 50, 53, 57, 58, 59, 70, 72, 73, 74, 75, 92, 93, 98],
        "canopyFoot": [42, 43, 44],
        "solidEdge": [32, 49, 52, 54, 55, 56, 69, 88, 89, 94, 95, 96],
        "water": [193, 194],
        "shore": [134, 135, 136, 137, 154, 155, 156, 157, 158, 159, 173, 174, 175,
                  177, 178, 179, 197, 198, 199, 213, 214, 215, 216, 217, 218, 219,
                  233, 234, 235, 236, 237, 238, 239],
    },
    "afx_afx": {
        "ground": [0, 1, 3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19,
                   27, 28, 29, 30, 31, 32, 47, 48, 49, 200, 201, 202, 203, 204],
        "water": [100, 101, 102, 103, 104, 105, 108, 109, 110, 111, 130, 131, 138, 139],
        "shore": [81, 82, 83, 84, 85, 86, 87, 91, 92, 93, 94, 95, 96, 97, 98, 99,
                  106, 107, 114, 116, 117, 118, 119, 129, 132, 133, 134, 135, 136, 137],
    },
    "cf1_int": {
        "ground": [4, 13, 33, 34, 36, 53, 55, 104, 105, 119],
        "cover": [17, 18, 19, 37, 38, 39, 57, 58, 59, 77, 78, 79, 96, 97, 98, 116, 117, 118, 136, 137, 138, 156, 157, 158],
        "solidEdge": [16, 56, 76, 99, 139, 159],
        "wall": [5, 6, 7, 8, 9, 27, 28, 29, 31, 45, 46, 47, 65, 67, 164, 165, 166, 273],
    },
    "cf2_int": {
        "ground": [7, 14, 27, 60, 104, 124, 156, 169, 189],
        "pitApron": [56, 57, 116, 117, 158, 176, 179, 196, 211],
        "cover": [296, 297, 298, 299, 316, 317],
        "room": [236, 237, 246, 247, 248, 249, 250, 252, 257, 266, 267, 268, 270, 273, 275, 276, 277, 286, 287, 288, 290, 294],
        "pit": [327],
        # The rock curtain faces south into the black void. Green deck
        # pieces and lamps occur at original crossings, outside these sets.
        "pitFace": [75, 76, 78, 95, 96, 97, 98, 178],
        "pitEdge": [54, 55, 58, 65, 67, 68, 71, 72, 73, 74, 77, 79, 85, 86,
                    87, 88, 90, 91, 94, 105, 106, 114, 115, 130, 150, 151,
                    152, 153, 154, 155, 170, 171, 172, 173, 174, 175, 177,
                    190, 191, 192, 193, 194, 195, 197, 198, 199, 210, 212,
                    213, 214, 215, 217, 218],
    },
    "cf2_ice": {
        "ground": [8, 9, 28, 29, 48, 49, 69, 70, 88, 93, 240, 241, 242, 243, 244, 247, 248, 267, 268, 269, 287, 288, 289, 290, 302, 322, 382, 383, 388],
        "cover": [53, 54, 89, 90, 103, 104, 303, 304, 312, 313, 316, 317, 332, 333,
                  350, 351, 375, 395],
        "wall": [3, 20, 23, 30, 33, 34, 42, 50, 51, 62, 64, 65, 124, 307, 308, 343,
                 362, 363],
        "room": [36, 63, 76, 79, 84, 85, 122, 141, 262, 284, 301],
    },
    "cf2_mor": {
        "ground": [12, 32, 52, 72, 87, 125, 147, 205],
        "cover": [29, 43, 49, 89, 389, 390],
        "room": [8, 9, 25, 28, 48],
        "water": [243, 263, 283],
        "road": [0, 1, 2, 3, 20, 21, 22, 40, 41, 42, 60, 61, 80, 81, 82, 100, 101, 120, 121, 140, 141],
        "wall": [4, 5, 6, 10, 11, 24, 26, 44, 45, 46, 64, 65, 66, 67, 104, 105, 106, 108, 109, 112, 124, 126, 144, 145, 146, 164, 165, 166],
    },
}
DIRECTIONS = ((0, -1), (1, 0), (0, 1), (-1, 0))

# The jungle demos share some base art. Their replacement water and bank
# families must be sampled against the matching sub-atlas and collision.
DEMO_JUNGLE_GROUND = [0, 18, 19, 20, 38, 40, 42, 43, 44, 47, 48, 67, 68, 69,
                      85, 86, 123, 124, 127, 128, 203, 205, 209, 210, 223, 224,
                      225, 228, 229]
DEMO_JUNGLE_COVER = [1, 2, 3, 4, 21, 22, 23, 24, 45, 62, 63, 80, 81, 82, 83, 100,
                     101, 102, 103, 121, 122, 141, 142, 144, 163, 164, 183, 184, 204]
DEMO_ATLASES = {
    "action_jun": ("AmigaAction", 0, {
        "ground": DEMO_JUNGLE_GROUND, "cover": DEMO_JUNGLE_COVER,
        "water": [326, 346, 395],
        "shore": [241, 242, 244, 245, 261, 262, 263, 264, 265, 266, 281, 284, 285,
                  303, 304, 305, 322, 342, 360, 361, 362, 363, 365, 366, 380, 381,
                  382, 383, 385, 386],
    }),
    "plus_jun": ("Plus", 1, {
        "ground": DEMO_JUNGLE_GROUND, "cover": DEMO_JUNGLE_COVER,
        "secondary": [256, 257],
        "secondaryEdge": [252, 255, 266, 272, 275, 276, 277, 285, 292, 305, 306, 335],
        "secondaryShore": [258, 265, 278, 279, 293, 294, 295],
        "water": [267, 297, 298, 317],
        "shore": [241, 242, 243, 244, 260, 261, 262, 263, 280, 282,
                  283, 284, 300, 302, 320, 321, 322, 323, 341, 343, 344,
                  360, 361, 362, 364, 382, 384],
    }),
    "one_jun": ("AmigaTheOne", 0, {
        "ground": DEMO_JUNGLE_GROUND, "cover": DEMO_JUNGLE_COVER,
        "water": [269, 311, 327, 351, 361, 381, 384],
        "shore": [64, 240, 270, 272, 290, 291, 292, 312, 328, 347, 348,
                  360, 362, 363, 365, 367, 368, 380, 382, 383, 385, 387],
    }),
    "one_ice": ("AmigaTheOne", 0, {
        "ground": [0, 1, 5, 6, 7, 8, 9, 13, 14, 15, 16, 17, 18, 19, 20, 23, 24,
                   31, 43, 62, 210, 211, 220, 224],
        "cover": [168, 169, 188, 189, 190, 191, 208, 209, 228, 229],
        "water": [100, 101, 102, 103, 104, 105, 106, 107, 108, 109, 110, 111,
                  114, 115, 116, 117, 118, 119, 132, 133, 134, 135],
        "shore": [80, 81, 82, 83, 84, 85, 86, 87, 88, 89, 90, 91, 92, 93, 94, 95,
                  96, 97, 98, 99, 112, 128, 129, 130, 131, 148, 149, 150, 151],
    }),
    "alien_int": ("AmigaAlienLevels", 0, {
        **FAMILIES["cf2_int"],
        "water": [29],
        "shore": [10, 11, 12, 13, 30, 31, 32, 33, 50, 51],
    }),
}


def read(path: Path) -> bytes:
    data = path.read_bytes()
    return unpack(data) if data.startswith(b"RNC\x01") else data


def source_maps(files: dict[str, Path], base: str, sub: str):
    for name, path in sorted(files.items()):
        if not (name.startswith("mapm") and name.endswith(".map")):
            continue
        data = read(path)
        if data[:7].lower() != base.encode() or data[16:23].lower() != sub.encode():
            continue
        width, height = unpack_from(">HH", data, 0x54)
        if not width or not height or len(data) < 0x60 + width * height * 2:
            raise ValueError(f"Invalid dimensions in {path}")
        words = iter_unpack(">H", data[0x60:0x60 + width * height * 2])
        yield width, height, [word & 0x1ff for (word,) in words]


def allowed(role: str, hit: TileHit, shore_features=WATER_FEATURES) -> bool:
    features = set(hit.feature_counts)
    if role == "cover":
        return features == {3}
    if role == "wall":
        return hit.center_feature == 3 and features <= {0, 3}
    if role == "water":
        return bool(features) and features <= WATER_FEATURES
    if role in ("shore", "secondaryShore"):
        return (bool(features & shore_features) and bool(features - shore_features)
                and features <= ({0, 7, 8} | shore_features))
    if role in ("pit", "pitFace"):
        return bool(features) and features <= DROP_FEATURES
    if role == "pitEdge":
        return bool(features & (DROP_FEATURES | {3})) and features <= {0, 1, 2, 3, 7, 9, 10}
    if role == "pitApron":
        return bool(features) and features <= {0, 1, 2, 7}
    if role in ("canopyFoot", "solidEdge"):
        return 3 in features and features <= {0, 3}
    if role == "ground" and features <= {0, 7, 8} and 8 in features:
        # Snow backed transition tiles may have a little slippery ice.
        return hit.feature_counts.get(8, 0) <= 16
    return bool(features) and not features & DRY_ROUTE_BLOCKING_FEATURES


def edges(pixels: list[list[int]]) -> tuple:
    return (pixels[0], [row[-1] for row in pixels],
            pixels[-1], [row[0] for row in pixels])


def terrain_edge_coverage(hit: TileHit, role: str, shore_features=WATER_FEATURES) -> list[int]:
    if role not in ("shore", "secondaryShore", "water", "pitEdge", "pit", "solidEdge", "cover"):
        return [0, 0, 0, 0]
    target = (shore_features if role in ("shore", "secondaryShore", "water") else
              DROP_FEATURES | {3} if role in ("pitEdge", "pit") else {3})
    if not hit.dual:
        return [8 if hit.primary in target else 0] * 4
    grid = [[hit.secondary if bit else hit.primary for bit in row] for row in hit.bht_grid]
    return [sum(feature in target for feature in side) for side in edges(grid)]


def compile_rules(root: Path, key: str, families: dict, sub_index: int = 0) -> dict:
    files = {p.name.lower(): p for p in root.iterdir() if p.is_file()}
    prefix = key.split("_")[1]
    base, sub = prefix + "base", prefix + f"sub{sub_index}"
    maps = list(source_maps(files, base, sub))
    if not maps:
        raise ValueError(f"No original {base}/{sub} maps in {root}")
    assets = {kind: read(files[f"{base}.{kind}"]) + read(files[f"{sub}.{kind}"])
              for kind in ("hit", "bht", "blk")}
    palette = [((word >> 8) & 15, (word >> 4) & 15, word & 15)
               for (word,) in iter_unpack(">H", read(files[f"{base}.pal"])[:32])]
    usage = Counter(tile for _, _, grid in maps for tile in grid)
    moors_edges = {}
    if key == "cf1_mor":
        solid = {tile for tile in usage
                 if decode_tile_hit(tile, assets["hit"], assets["bht"]).center_feature == 3}
        edge_tiles = set(families["solidEdge"])
        moors_edges = {tile: [Counter() for _ in DIRECTIONS] for tile in edge_tiles}
        for width, height, grid in maps:
            for i, tile in enumerate(grid):
                if tile not in edge_tiles:
                    continue
                x, y = i % width, i // width
                for side, (dx, dy) in enumerate(DIRECTIONS):
                    if 0 <= x + dx < width and 0 <= y + dy < height:
                        neighbor = grid[(y + dy) * width + x + dx]
                        moors_edges[tile][side][neighbor in solid] += 1
    # The One's bank art uses SoftHazard on its blue apron. Consider it
    # bank coverage only in this atlas's shore role, never as inland floor.
    shore_features = WATER_FEATURES | {4} if key == "one_jun" else WATER_FEATURES
    tiles, groups, role_for_tile, terrain_edges = [], [], {}, []
    for index, role in enumerate(ROLES):
        group = []
        for tile in families.get(role, []):
            hit = decode_tile_hit(tile, assets["hit"], assets["bht"])
            if key == "cf1_mor" and role == "solidEdge" and hit.center_feature != 3:
                continue
            if key == "cf1_mor" and role == "canopyFoot" and hit.center_feature != 0:
                continue
            if usage[tile] and allowed(role, hit, shore_features):
                group.append(len(tiles))
                tiles.append(tile)
                role_for_tile[tile] = index
                if key == "cf1_des" and role in ("ground", "secondary", "secondaryEdge"):
                    # Dark sand carries a majority of palette 13/14 pixels.
                    # These counts separate directional shade from dry collision.
                    pixels = tile_pixels(assets["blk"], tile)
                    terrain_edges.extend(round(sum(pixel in (13, 14) for pixel in side) / 2)
                                         for side in edges(pixels))
                elif role == "solidEdge" and tile in moors_edges:
                    # Some perimeter graphics block the entire tile despite
                    # showing grass on one side. Use campaign joins to infer
                    # orientation while keeping the blocked centre requirement.
                    terrain_edges.extend(round(8 * side[True] / side.total()) if side.total() else 8
                                         for side in moors_edges[tile])
                elif key == "cf1_mor" and role in ("secondary", "secondaryEdge"):
                    # Original grass uses palette 3 on the open side and 4/5 in the darker meadow.
                    pixels = tile_pixels(assets["blk"], tile)
                    terrain_edges.extend(round(sum(pixel in (4, 5) for pixel in side) / 2)
                                         for side in edges(pixels))
                else:
                    terrain_edges.extend(terrain_edge_coverage(hit, role, shore_features))
        if role in families and not group:
            raise ValueError(f"{key}: no observed and collision-safe tiles for {role}")
        groups.append(group)

    pairs = [Counter() for _ in DIRECTIONS]
    adjacent_roles = {tile: [Counter() for _ in DIRECTIONS] for tile in tiles}
    for width, height, grid in maps:
        for i, tile in enumerate(grid):
            if tile not in adjacent_roles:
                continue
            x, y = i % width, i // width
            for side, (dx, dy) in enumerate(DIRECTIONS):
                if 0 <= x + dx < width and 0 <= y + dy < height:
                    neighbor = grid[(y + dy) * width + x + dx]
                    role = role_for_tile.get(neighbor)
                    if role is not None:
                        adjacent_roles[tile][side][role] += 1
                        pairs[side][tile, neighbor] += 1

    strips = {tile: edges(tile_pixels(assets["blk"], tile)) for tile in tiles}
    matrices = []
    for side in (1, 2):
        opposite = (side + 2) % 4
        matrix = []
        for first in tiles:
            for second in tiles:
                pixels = zip(strips[first][side], strips[second][opposite])
                distance = sum(sum(abs(a - b) for a, b in zip(palette[i], palette[j]))
                               for i, j in pixels) / 16
                count = pairs[side][first, second]
                # Observed joins outrank equally colored but unobserved joins.
                # Relative support keeps common backdrop tiles from dominating.
                support = count / math.sqrt(usage[first] * usage[second])
                canopy_match = 24 if key == "cf1_mor" and count and (first in solid or second in solid) else 0
                matrix.append(round(10 * math.log1p(count) + 36 * support - distance + canopy_match))
        matrices.append(matrix)

    context = []
    prior_roles = len(ROLES) - int(not groups[ROLES.index("secondaryShore")])
    for tile in tiles:
        for side in range(4):
            counts = adjacent_roles[tile][side]
            total = sum(counts.values())
            context.extend(round(11 * math.log((counts[i] + 1) / (total + prior_roles)))
                           for i in range(len(ROLES)))
    print(f"{key}: {len(maps)} maps, {sum(usage.values())} cells, "
          f"{len(tiles)} tiles, {sum(len(pairs[side]) for side in (1, 2))} directional joins")
    return {"maps": len(maps), "tiles": tiles, "groups": groups, "terrainEdges": terrain_edges, "context": context,
            "east": matrices[0], "south": matrices[1]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cf1", required=True, type=Path, help="Extracted original CF1 Amiga files")
    parser.add_argument("--cf2", required=True, type=Path, help="Extracted original CF2 Amiga files")
    parser.add_argument("--afx", type=Path, default=HERE.parents[1] / "Run/Data/AmigaFormat_XMAS",
                        help="Original Amiga Format Christmas campaign files")
    parser.add_argument("--demo-root", type=Path, default=HERE.parents[1] / "Run/Data",
                        help="Directory containing the original Amiga demo campaign packs")
    parser.add_argument("--output", type=Path, default=HERE.parents[1] /
                        "Run/Scripts/MapGen/Terrain/Smoothing/Data/OriginalTerrainAdjacency.js")
    args = parser.parse_args()
    sources = {"cf1": args.cf1, "cf2": args.cf2, "afx": args.afx}
    rules = {key: compile_rules(sources[key.split("_")[0]], key, families)
             for key, families in FAMILIES.items()}
    for key, (pack, sub, families) in DEMO_ATLASES.items():
        rules[key] = compile_rules(args.demo_root / pack, key, families, sub)
    with args.output.open("w", encoding="ascii", newline="\n") as out:
        out.write("// Generated by Tools/Build/BuildOriginalTerrainAdjacency.py.\n")
        out.write("var MapGen = MapGen || {};\n")
        roles = {role: index for index, role in enumerate(ROLES)}
        out.write(f"MapGen.OriginalTerrainRoles = {json.dumps(roles)};\n")
        out.write("MapGen.OriginalTerrainAdjacency = {\n")
        for index, (key, rule) in enumerate(rules.items()):
            if index:
                out.write(",\n")
            out.write(f"    {key}: {{\n")
            for field, values in rule.items():
                if field in ("terrainEdges", "context", "east", "south"):
                    out.write(f"        {field}: [\n")
                    rows = (values[i:i + 32] for i in range(0, len(values), 32))
                    out.write(",\n".join(f"            {', '.join(map(str, row))}" for row in rows))
                    out.write("\n        ]")
                else:
                    out.write(f"        {field}: {json.dumps(values)}")
                out.write(",\n" if field != "south" else "\n")
            out.write("    }")
        out.write("\n};\n")


if __name__ == "__main__":
    main()
