"""Compare saved terrain with the original atlas and campaign neighborhoods."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from struct import iter_unpack, unpack_from

BUILD = Path(__file__).resolve().parent.parent / "Build"
sys.path.insert(0, str(BUILD))

from BuildOriginalTerrainAdjacency import read, source_maps
from BuildIcePixelTable import tile_pixels
from TacticsAudit import classify_sprites, destroy_building_records, parse_spt
from subtile_pathing import SubtileNavigator
from tile_semantics import decode_tile_hit, DRY_ROUTE_BLOCKING_FEATURES, DROP_FEATURES, TileSemantics, WATER_FEATURES

HORIZONTAL_BRIDGE = ((113, 116), (114, 117), (115, 118))
ATLAS_BRIDGES = {
    ("AmigaTheOne", "junbase", "junsub0"): {
        "horizontal": ((315, 318), (316, 299), (317, 335)),
    },
    ("cf1", "morbase", "morsub0"): {"horizontal": HORIZONTAL_BRIDGE},
    ("cf2", "junbase", "junsub0"): {
        "horizontal": HORIZONTAL_BRIDGE,
        "vertical": ((252, 253), (272, 273), (292, 293)),
    },
}
CF2_MOORS_STREETS = frozenset((0, 1, 2, 3, 20, 21, 22, 40, 41, 42, 60, 61, 80, 81, 82,
                              100, 101, 120, 121, 140, 141))


def pairs(width, height, grid):
    return (
        Counter((grid[i], grid[i + 1]) for i in range(width * height) if i % width < width - 1),
        Counter(zip(grid[:-width], grid[width:])),
    )


def tile_data(data):
    base = data[:7].decode("ascii").lower()
    sub = data[16:23].decode("ascii").lower()
    width, height = unpack_from(">HH", data, 0x54)
    offset = 0x60
    grid = [word & 0x1ff for (word,) in iter_unpack(">H", data[offset:offset + width * height * 2])]
    if not width or not height or len(grid) != width * height:
        raise ValueError("Invalid saved map dimensions")
    return base, sub, width, height, grid


@lru_cache(maxsize=None)
def atlas_hits(root, base, sub):
    files = {p.name.lower(): p for p in root.iterdir() if p.is_file()}
    hit, bht = (read(files[f"{base}.{kind}"]) + read(files[f"{sub}.{kind}"])
                for kind in ("hit", "bht"))
    return {tile: decode_tile_hit(tile, hit, bht) for tile in range(len(hit) // 2)}


@lru_cache(maxsize=None)
def reference_corpus(root, base, sub):
    files = {p.name.lower(): p for p in root.iterdir() if p.is_file()}
    original = list(source_maps(files, base, sub))
    if not original:
        raise ValueError(f"No original maps use {base}/{sub} in {root}")
    counts = [Counter(), Counter()]
    for map_data in original:
        for total, direction in zip(counts, pairs(*map_data)):
            total.update(direction)
    features = [entry.center_feature for entry in atlas_hits(root, base, sub).values()]
    tile_ids = {tile for _, _, grid in original for tile in grid}
    return len(original), counts, features, tile_ids


def tile_role(feature):
    if feature in WATER_FEATURES:
        return "water"
    if feature in DROP_FEATURES:
        return "drop"
    return "solid" if feature == 3 else "floor"


def bridge_spans(width, height, grid, features, recipes):
    spans = []
    for axis, (start, deck, end) in recipes.items():
        horizontal = axis == "horizontal"
        length, breadth = (width, height) if horizontal else (height, width)
        along_step, across_step = (1, width) if horizontal else (width, 1)
        for across in range(breadth - 1):
            for along in range(length - 2):
                i = along * along_step + across * across_step
                if (grid[i], grid[i + across_step]) != start:
                    continue
                stop = along + 1
                while stop < length:
                    j = stop * along_step + across * across_step
                    if (grid[j], grid[j + across_step]) != deck:
                        break
                    stop += 1
                if stop <= along + 1 or stop == length or (grid[j], grid[j + across_step]) != end:
                    continue
                wet_flanks = 0
                if 0 < across < breadth - 2:
                    for a in range(along + 1, stop):
                        k = a * along_step + across * across_step
                        wet_flanks += all(grid[index] < len(features) and features[grid[index]] in WATER_FEATURES
                                          for index in (k - across_step, k + 2 * across_step))
                spans.append({"axis": axis, "x": along if horizontal else across,
                              "y": across if horizontal else along, "deck_tiles_long": stop - along - 1,
                              "deck_slices_over_water": wet_flanks})
    return spans


def chasm_joins(width, height, grid, features, observed, bounds):
    min_x, min_y = max(0, bounds["x"] - 1), max(0, bounds["y"] - 1)
    max_x = min(width, bounds["x"] + bounds["width"] + 1)
    max_y = min(height, bounds["y"] + bounds["height"] + 1)
    seen = total = 0
    for y in range(min_y, max_y):
        for x in range(min_x, max_x):
            a = grid[y * width + x]
            for side, (dx, dy) in enumerate(((1, 0), (0, 1))):
                if x + dx >= max_x or y + dy >= max_y:
                    continue
                b = grid[(y + dy) * width + x + dx]
                if a >= len(features) or b >= len(features):
                    continue
                if (features[a] in DROP_FEATURES) == (features[b] in DROP_FEATURES):
                    continue
                total += 1
                seen += (a, b) in observed[side]
    return {"seen": seen, "total": total}


@lru_cache(maxsize=None)
def original_paved_strips(root, base, sub, horizontal):
    files = {p.name.lower(): p for p in root.iterdir() if p.is_file()}
    dx, dy = (0, 1) if horizontal else (1, 0)
    strips = set()
    for width, height, grid in source_maps(files, base, sub):
        for y in range(height - 3 * dy):
            for x in range(width - 3 * dx):
                start = y * width + x
                step = dy * width + dx
                if grid[start + step] == grid[start + 2 * step] == 226:
                    strips.add(tuple(grid[start + n * step] for n in range(4)))
    return strips


def paved_road_joins(root, base, sub, width, height, grid, bounds, bridge=None):
    horizontal = bounds["height"] == 4
    along_step, across_step = (1, width) if horizontal else (width, 1)
    length = bounds["width"] if horizontal else bounds["height"]
    original = original_paved_strips(root, base, sub, horizontal)
    origin = bounds["y"] * width + bounds["x"]
    seen = 0
    total = 0
    for offset in range(length):
        if bridge and bridge["x"] <= bounds["x"] + offset < bridge["x"] + bridge["width"]:
            continue
        start = origin + offset * along_step
        strip = tuple(grid[start + n * across_step] for n in range(4))
        seen += strip in original
        total += 1
    span = width if horizontal else height
    return {"seen": seen, "total": total,
            "edge_to_edge": length == span and bounds["x" if horizontal else "y"] == 0}


def connected_cells(entry, allowed):
    connected, pending = set(), [entry]
    while pending:
        x, y = pending.pop()
        if (x, y) not in allowed or (x, y) in connected:
            continue
        connected.add((x, y))
        pending.extend(((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)))
    return connected


def beach_meanders(width, height, grid, features, bodies):
    result = []
    for body in bodies:
        if body.get("shape") != "meander":
            continue
        box = body["bounds"]
        remaining = {(x, y) for y in range(max(0, box["minY"]), min(height, box["maxY"] + 1))
                     for x in range(max(0, box["minX"]), min(width, box["maxX"] + 1))
                     if features[grid[y * width + x]] in WATER_FEATURES}
        main = set()
        while remaining:
            component = connected_cells(next(iter(remaining)), remaining)
            remaining.difference_update(component)
            if len(component) > len(main):
                main = component
        axis = 1 if body["axis"] == "vertical" else 0
        rows = {}
        for cell in main:
            rows.setdefault(cell[axis], []).append(cell[1 - axis])
        centers = [sum(row) / len(row) for row in rows.values()]
        result.append({
            "axis": body["axis"], "planned_length": body["length"], "planned_cells": body["cells"],
            "connected_saved_water": len(main), "saved_axis_span": len(rows),
            "saved_lateral_swing": round(max(centers) - min(centers), 2) if centers else 0,
        })
    return result


def terrain_navigator(root, base, sub, width, height, grid):
    semantics = TileSemantics(prefix=base[:3], sub_variant=sub, visual={}, hits=atlas_hits(root, base, sub),
                              swaps={}, visual_sources={})
    world = {"width": width, "height": height, "tiles": [grid[i:i + width] for i in range(0, len(grid), width)]}
    return SubtileNavigator.from_mode(world, semantics, "dry")


def chasm_crossing(root, base, sub, path, width, height, grid, features, observed, bridge):
    x, y, length = (bridge[key] for key in ("x", "y", "length"))
    vertical = bridge["axis"] == "vertical"
    if vertical:
        deck = {(x + col, y + row) for col in range(4) for row in range(length)}
        before, after = (x + 1, y - 1), (x + 1, y + length)
        flanks = [[(column, y + row) for row in range(length)] for column in (x - 1, x + 4)]
    else:
        deck = {(x + col, y) for col in range(length)}
        before, after = (x - 1, y), (x + length, y)
        flanks = [[(x + col, row) for col in range(1, length - 1)] for row in (y - 1, y + 1)]
    crossing_tiles = deck if vertical else deck | {(xx, yy + 1) for xx, yy in deck}
    navigator = terrain_navigator(root, base, sub, width, height, grid)
    players = [tuple(sprite["tile"]) for sprite in parse_spt(path.with_suffix(".spt"), width, height)
               if sprite["type"] == 0]
    crossing = navigator.shortest_path(before, after)
    route = navigator.shortest_path(players[0], after) if players else None
    joins = []
    for xx, yy in deck:
        for side, neighbor in enumerate(((xx + 1, yy), (xx, yy + 1))):
            if neighbor in deck:
                nx, ny = neighbor
                joins.append((grid[yy * width + xx], grid[ny * width + nx]) in observed[side])
    return {
        "axis": bridge["axis"], "length": length,
        "crosses_deck": bool(crossing and any(tile in deck for tile in crossing)),
        "only_dry_crossing": not navigator.shortest_path(before, after, crossing_tiles),
        "reachable_from_saved_start": bool(route),
        "drop_tiles_on_flanks": [sum(features[grid[yy * width + xx]] in DROP_FEATURES
                                     for xx, yy in flank) for flank in flanks],
        "seen_deck_joins": sum(joins), "total_deck_joins": len(joins),
    }


def desert_escarpment(root, base, sub, path, width, height, grid, observed, landmark):
    crest = landmark["crestRows"]
    cells = {(x, y + dy) for x, y in enumerate(crest) for dy in range(6)}
    joins = [(direction, grid[y * width + x], grid[ny * width + nx])
             for x, y in cells for direction, (nx, ny) in enumerate(((x + 1, y), (x, y + 1)))
             if (nx, ny) in cells]
    x, y = landmark["staircase"]["x"], landmark["staircase"]["y"]
    navigator = terrain_navigator(root, base, sub, width, height, grid)
    before, after = (x, y - 1), (x, y + 5)
    stairs = {(x, y + row) for row in range(5)}
    path_across = navigator.shortest_path(before, after)
    players = [tuple(sprite["tile"]) for sprite in parse_spt(path.with_suffix(".spt"), width, height)
               if sprite["type"] == 0]
    return {
        "columns": len(crest), "crest_relief": max(crest) - min(crest),
        "original_stairs": [grid[(y + row) * width + x] for row in range(5)] == [89, 109, 129, 149, 169],
        "stair_route": bool(path_across and stairs <= set(path_across)),
        "reachable_from_saved_start": bool(players and navigator.shortest_path(players[0], after)),
        "seen_joins": sum((a, b) in observed[side] for side, a, b in joins),
        "total_joins": len(joins),
    }


def desert_road(width, grid, features, observed, landmark):
    top, turn, bounds = (landmark[key] for key in ("top", "turn", "bounds"))
    arms = landmark.get("arms")
    if arms:
        cells = {(x, y) for arm in arms for x in range(arm["x"], arm["x"] + arm["width"])
                 for y in range(arm["y"], arm["y"] + arm["height"])}
        entry = (arms[0]["x"] + 1, 0)
    elif landmark.get("axis") == "vertical":
        left = bounds["x"]
        cells = {(x, y) for x in range(left, left + bounds["width"])
                 for y in range(bounds["height"])}
        entry = (left + 1, 0)
    else:
        left, depth = (turn["x"], 3) if turn else (0, bounds["height"])
        cells = {(x, y) for x in range(left, width) for y in range(top, top + depth)}
        if turn:
            cells.update((x, y) for x in range(left, left + 3) for y in range(top))
        entry = (width - 1, top + 1)
    tiles = {244, 245, 341, 360, 366, 367, 369, 370, 371, 380, 381, 389, 390, 391}
    pavement = {cell for cell in cells if grid[cell[1] * width + cell[0]] in tiles}
    joins = [(direction, grid[y * width + x], grid[ny * width + nx])
             for x, y in pavement for direction, (nx, ny) in enumerate(((x + 1, y), (x, y + 1)))
             if (nx, ny) in pavement]
    return {
        "axis": landmark.get("axis", "horizontal"),
        "turn": bool(turn), "planned_tiles": len(cells), "paved_tiles": len(pavement),
        "walkable_tiles": sum(tile_role(features[grid[y * width + x]]) == "floor" for x, y in pavement),
        "connected_tiles": len(connected_cells(entry, pavement)),
        "seen_joins": sum((a, b) in observed[side] for side, a, b in joins),
        "total_joins": len(joins),
    }


def desert_compound(root, base, sub, path, width, height, grid, observed, landmark):
    pavement = {(x, y) for arm in landmark["arms"]
                for x in range(arm["x"], arm["x"] + arm["width"])
                for y in range(arm["y"], arm["y"] + arm["height"])}
    paved_ids = {244, 245, 341, 360, 361, 366, 367, 369, 370, 371, 380, 381, 389, 390, 391}
    saved = {p for p in pavement if grid[p[1] * width + p[0]] in paved_ids}
    joins = [(side, grid[y * width + x], grid[ny * width + nx])
             for x, y in saved
             for side, (nx, ny) in enumerate(((x + 1, y), (x, y + 1)))
             if (nx, ny) in saved]
    court = landmark["court"]
    actors = parse_spt(path.with_suffix(".spt"), width, height)
    groups, _ = classify_sprites(actors)
    start = next((tuple(a["tile"]) for a in actors if a["type"] == 0), None)
    doors = {tuple(a["tile"]) for a in destroy_building_records(groups["structures"])}
    inside = {(x, y) for x, y in doors
              if court["x"] <= x < court["x"] + court["width"]
              and court["y"] <= y < court["y"] + court["height"]}
    nav = terrain_navigator(root, base, sub, width, height, grid)
    pad = landmark.get("landingPad")
    pad_verified = None
    if pad:
        pad_verified = all(
            grid[(pad["y"] + dy) * width + pad["x"] + dx] == 91 + 20 * dy + dx
            for dy in range(pad["height"]) for dx in range(pad["width"])
        )
    entrance = landmark.get("entrance")
    entrance_route = None
    if entrance:
        x, y = entrance["x"] + entrance["width"] // 2, entrance["y"]
        route = nav.shortest_path((x, y + 3), (x, y - 1)) or []
        entrance_route = any(entrance["x"] <= px < entrance["x"] + entrance["width"] and py == y
                             for px, py in route)
    approach = landmark.get("approach")
    road_route = None
    if approach:
        x = approach["x"] + 1
        road_route = bool(nav.shortest_path((x, 0), (x, approach["height"] + 1)))
    bounds = landmark["bounds"]
    x0, y0 = bounds["x"], bounds["y"]
    x1, y1 = x0 + bounds["width"], y0 + bounds["height"]
    fence_ids = {240, 241, 242, 256, 259, 260, 261, 262, 276, 279, 280, 281, 282,
                 292, 299, 300, 301, 302, 320, 321, 322, 340, 342}
    fence = {(x, y): grid[y * width + x] for y in range(y0, y1) for x in range(x0, x1)
             if (x in (x0, x1 - 1) or y < y0 + 3 or entrance and y >= y1 - 3)
             and grid[y * width + x] in fence_ids}
    unseen_fence = sorted({(side, tile, fence[neighbor])
                           for (x, y), tile in fence.items()
                           for side, neighbor in enumerate(((x + 1, y), (x, y + 1)))
                           if neighbor in fence and (tile, fence[neighbor]) not in observed[side]})
    return {
        "paved_tiles": len(saved),
        "planned_pavement": len(pavement),
        "connected_pavement": len(connected_cells(next(iter(saved)), saved)) if saved else 0,
        "observed_joins": sum((a, b) in observed[side] for side, a, b in joins),
        "pavement_joins": len(joins),
        "targets_inside": len(inside),
        "reachable_targets_inside": sum(bool(nav.shortest_path(start, p)) for p in inside),
        "landing_pad_matches_atlas": pad_verified,
        "dry_route_through_gate": entrance_route,
        "dry_route_from_map_edge": road_route,
        "unseen_fence_joins": unseen_fence,
    }


def desert_rock_formations(width, grid, features, observed, formations):
    result = []
    for formation in formations:
        origin = formation["bounds"]
        expected = {(origin["x"] + x, origin["y"] + y): tile
                    for y, row in enumerate(formation["rows"]) for x, tile in enumerate(row) if tile >= 0}
        actual = {(x, y): grid[y * width + x] for x, y in expected}
        joins = [(actual[x, y], actual[neighbor]) in observed[side]
                 for x, y in actual
                 for side, neighbor in enumerate(((x + 1, y), (x, y + 1)))
                 if neighbor in actual]
        result.append({
            "kind": formation["kind"], "matches_plan": actual == expected,
            "seen_joins": sum(joins), "total_joins": len(joins),
            "drop_tiles": sum(features[tile] in DROP_FEATURES for tile in actual.values()),
        })
    return result


def channel_connections(width, height, grid, features, rivers, bridges):
    wet = {(i % width, i // width) for i, tile in enumerate(grid)
           if tile < len(features) and features[tile] in WATER_FEATURES}
    channel = wet | bridges

    def near(point):
        x, y = point["x"], point["y"]
        return {(x + dx, y + dy) for dx in range(-2, 3) for dy in range(-2, 3)
                if abs(dx) + abs(dy) <= 2} & wet

    result = []
    for river in rivers:
        starts, ends = near(river["start"]), near(river["end"])
        remaining, connected = starts.copy(), False
        while remaining:
            component = connected_cells(next(iter(remaining)), channel)
            if ends & component:
                connected = True
                break
            remaining.difference_update(component)
        result.append({"connected": connected, "wet_points": river["wet"], "points": river["points"]})
    return result


def paved_road_turn(width, grid, turn, arms):
    left, top = turn["x"], turn["y"]
    right, bottom = left + turn["width"], top + turn["height"]
    entry = (arms[0]["width"], arms[0]["y"] + 1)
    exit = (arms[1]["x"] + 1, arms[1]["height"])
    pavement = {(x, y) for y in range(top, bottom) for x in range(left, right)
                if grid[y * width + x] == 226}
    connected = connected_cells(entry, pavement)
    return {"connected_pavement": exit in connected, "center_cells": len(connected)}


def bent_masonry_route(width, grid, arms, turn, bridge):
    pavement = {(x, y) for rect in (*arms, turn)
                for y in range(rect["y"], rect["y"] + rect["height"])
                for x in range(rect["x"], rect["x"] + rect["width"])
                if grid[y * width + x] == 226}
    west = (arms[0]["x"], arms[0]["y"] + 1)
    north = (arms[1]["x"] + 1, arms[1]["y"])
    deck = {(bridge["x"] + col, bridge["y"] + 2) for col in range(bridge["width"])}
    connected = connected_cells(west, pavement)
    return {"connected_from_edge_to_edge": north in connected,
            "passes_across_bridge": deck <= connected,
            "bridge_required": north not in connected_cells(west, pavement - deck)}


@lru_cache(maxsize=None)
def original_town_junctions(root, base, sub):
    files = {p.name.lower(): p for p in root.iterdir() if p.is_file()}
    patterns = {}
    for width, height, grid in source_maps(files, base, sub):
        def vertical(x, y):
            tiles = grid[y * width + x:y * width + x + 4]
            return tiles[0] == 0 and tiles[3] == 3 and all(tile in CF2_MOORS_STREETS for tile in tiles)

        def horizontal(x, y):
            tiles = grid[y * width + x:(y + 4) * width + x:width]
            return tiles[0] == 20 and tiles[3] == 60 and all(tile in CF2_MOORS_STREETS for tile in tiles)

        for y in range(2, height - 5):
            for x in range(2, width - 5):
                tiles = tuple(grid[(y + dy) * width + x + dx] for dy in range(4) for dx in range(4))
                if any(tile not in CF2_MOORS_STREETS for tile in tiles):
                    continue
                approaches = (vertical(x, y - 1) and vertical(x, y - 2),
                              horizontal(x + 4, y) and horizontal(x + 5, y),
                              vertical(x, y + 4) and vertical(x, y + 5),
                              horizontal(x - 1, y) and horizontal(x - 2, y))
                arms = "".join(arm for arm, present in zip("NESW", approaches) if present)
                if len(arms) >= 2 and arms not in {"NS", "EW"}:
                    patterns.setdefault(arms, set()).add(tiles)
    return patterns


def town_streets(root, base, sub, path, width, height, grid, features, plan):
    rows, bands = plan["rows"], plan["bandColumns"]
    gaps = plan.get("gaps", [None] * len(rows))
    band, planned, pavement = 0, 0, set()
    for y in range(height):
        while band < len(rows) and y >= rows[band] + 4:
            band += 1
        if band < len(rows) and y >= rows[band]:
            gap = gaps[band]
            columns = (x for x in range(width) if not gap or x < gap["left"] + 4 or x >= gap["right"])
        else:
            columns = (x for start in bands[band] for x in range(start, start + 4))
        for x in columns:
            planned += 1
            if grid[y * width + x] in CF2_MOORS_STREETS:
                pavement.add((x, y))
    remaining, largest = pavement.copy(), 0
    while remaining:
        connected = connected_cells(next(iter(remaining)), remaining)
        largest = max(largest, len(connected))
        remaining.difference_update(connected)
    players = [tuple(sprite["tile"]) for sprite in parse_spt(path.with_suffix(".spt"), width, height)
               if sprite["type"] == 0]
    dry = {(i % width, i // width) for i, tile in enumerate(grid) if tile_role(features[tile]) == "floor"}
    accessible = connected_cells(players[0], dry) if players else set()
    originals = original_town_junctions(root, base, sub)
    joins, matched = Counter(), Counter()
    for junction in plan.get("intersections", []):
        arms = junction.get("arms")
        if not arms:
            continue
        x, y = junction["x"] - 1, junction["y"] - 1
        art = tuple(grid[(y + dy) * width + x + dx] for dy in range(4) for dx in range(4))
        joins[arms] += 1
        matched[arms] += art in originals.get(arms, ())
    return {"planned_cells": planned, "paved_cells": len(pavement),
            "largest_connected_pavement": largest, "blocks": plan["blocks"],
            "pavement_reachable_from_saved_start": len(pavement & accessible),
            "gaps": sum(gap is not None for gap in gaps),
            "merged_blocks": plan.get("mergedBlocks", 0),
            "tall_facades": plan.get("tallFacades", 0),
            "entrance_panels": sum(
                grid[i:i + 2] == [309, 310] and grid[i + width:i + width + 2] == [327, 328]
                and grid[i + 2 * width:i + 2 * width + 2] == [347, 348]
                if tile == 309 and i % width < width - 1
                else tile == 259 and grid[i + width] == 269 and grid[i + 2 * width] == 289
                for i, tile in enumerate(grid[:-2 * width])
            ),
            "crosswalks": sum([grid[(point["y"] + row) * width + point["x"]] for row in range(4)]
                              == [20, 101, 101, 60] for point in plan.get("crosswalks", [])),
            "junctions": {arms: {"placed": count, "matching_original": matched[arms]}
                          for arms, count in sorted(joins.items())}}


@lru_cache(maxsize=None)
def original_masonry_spans(root, base, sub):
    files = {p.name.lower(): p for p in root.iterdir() if p.is_file()}
    spans = set()
    for width, height, grid in source_maps(files, base, sub):
        for i, tile in enumerate(grid):
            x, y = i % width, i // width
            if tile != 249 or x + 6 > width or y < 3 or y + 2 >= height:
                continue
            for span_width in (6, 8):
                if x + span_width > width:
                    continue
                if grid[i + 1:i + span_width] != [250] * (span_width - 2) + [254]:
                    continue
                spans.add(tuple(grid[row * width + col]
                                for row in range(y - 3, y + 3) for col in range(x, x + span_width)))
    return spans


def masonry_span(root, base, sub, width, grid, bridge, arm, features):
    left, top = bridge["x"], bridge["y"]
    right, bottom = left + bridge["width"], top + bridge["height"]
    span = tuple(grid[y * width + x] for y in range(top, bottom) for x in range(left, right))
    wet = [sum(features[grid[y * width + x]] in WATER_FEATURES for x in range(left, right))
           for y in (top - 1, bottom)]
    road_start = (top + 2) * width + arm["x"]
    lane = grid[road_start:road_start + arm["width"]]
    return {"original_span": span in original_masonry_spans(root, base, sub),
            "wet_approaches": wet, "continuous_pavement": all(tile == 226 for tile in lane)}


def atlas_piece(width, grid, features, observed, piece):
    bounds = piece["bounds"]
    local_width, local_height = bounds["width"], bounds["height"]
    local_grid = []
    for y in range(bounds["y"], bounds["y"] + local_height):
        start = y * width + bounds["x"]
        local_grid.extend(grid[start:start + local_width])
    seen, total = 0, 0
    for local, original in zip(pairs(local_width, local_height, local_grid), observed):
        total += sum(local.values())
        seen += sum(count for edge, count in local.items() if edge in original)
    types = Counter(tile_role(features[tile]) if tile < len(features) else "out_of_atlas"
                    for tile in local_grid)
    return {"kind": piece["kind"], "seen_joins": seen, "total_joins": total, "coverage": dict(types)}


def interior_floor_wear(width, height, grid, observed, applied=()):
    wear_tiles = {13, 33, 34, 53}
    remaining = {(i % width, i // width) for i, tile in enumerate(grid) if tile in wear_tiles}
    sizes = []
    wear = len(remaining)
    while remaining:
        patch = connected_cells(next(iter(remaining)), remaining)
        sizes.append(len(patch))
        remaining.difference_update(patch)
    joins, seen = 0, 0
    for local, original in zip(pairs(width, height, grid), observed):
        for edge, count in local.items():
            if wear_tiles.intersection(edge):
                joins += count
                if edge in original:
                    seen += count
    result = {"plain_tiles": grid.count(4), "wear_tiles": wear, "patches": len(sizes),
              "largest_patch": max(sizes, default=0), "seen_joins": seen, "total_joins": joins}
    if applied:
        cells = set(applied)
        applied_joins, applied_seen = 0, 0
        for i, tile in enumerate(grid):
            for direction, j, in_bounds in ((0, i + 1, i % width < width - 1), (1, i + width, i + width < len(grid))):
                if in_bounds and (i in cells or j in cells):
                    applied_joins += 1
                    applied_seen += (tile, grid[j]) in observed[direction]
        result.update({"applied_tiles": len(cells), "saved_applied_tiles": sum(grid[i] in wear_tiles for i in cells),
                       "applied_joins": applied_joins, "applied_seen_joins": applied_seen})
    return result


def compound_entrance(width, grid, features, landmark):
    bounds, entrance = landmark["bounds"], landmark["entrance"]
    courtyard = (bounds["x"] + bounds["width"] // 2, bounds["y"] + 4)
    approach = (entrance["x"], entrance["y"] + entrance["height"])
    dry = {(x, y) for y in range(bounds["y"], bounds["y"] + bounds["height"])
           for x in range(bounds["x"], bounds["x"] + bounds["width"])
           if grid[y * width + x] < len(features)
           and features[grid[y * width + x]] not in DRY_ROUTE_BLOCKING_FEATURES}
    return {"approach_connects_courtyard": courtyard in connected_cells(approach, dry),
            "open_gate_cells": sum((x, y) in dry for y in range(entrance["y"], approach[1])
                                   for x in range(entrance["x"], entrance["x"] + entrance["width"]))}


def facility_halls(root, base, sub, path, width, height, grid, landmark):
    bounds, gates = landmark["bounds"], landmark["gates"]
    left, top = bounds["x"], bounds["y"]
    right, bottom = left + bounds["width"], top + bounds["height"]
    north = (gates[0]["x"], top - 1)
    south = (gates[-1]["x"], bottom)
    outside = {(x, y) for x in range(width) for y in range(height)
               if not (left + 1 <= x < right - 2 and top <= y < bottom)}
    outside.difference_update({north, south})
    navigator = terrain_navigator(root, base, sub, width, height, grid)
    hall_route = navigator.shortest_path(north, south, outside) or []
    actors = parse_spt(path.with_suffix(".spt"), width, height)
    players = [tuple(sprite["tile"]) for sprite in actors if sprite["type"] == 0]
    gate_hits = [any(abs(x - gate["x"]) <= 1 and y == gate["y"] + 1 for x, y in hall_route)
                 for gate in gates]
    machine_panels = sum(grid[y * width + x] == 273 and grid[(y + 1) * width + x] == 293
                         for y in range(top, bottom - 1) for x in range(left, right))
    return {
        "gates": len(gates), "gates_crossed": sum(gate_hits), "interior_route": bool(hall_route),
        "reachable_from_saved_start": bool(players and navigator.shortest_path(players[0], north)),
        "machine_panels": machine_panels,
    }


def facility_galleries(root, base, sub, path, width, height, grid, landmark):
    bounds = landmark["bounds"]
    left, top = bounds["x"], bounds["y"]
    right = left + bounds["width"]
    facade, hall = landmark["facadeY"], landmark["crossHallY"]
    navigator = terrain_navigator(root, base, sub, width, height, grid)
    actors = parse_spt(path.with_suffix(".spt"), width, height)
    spawn = next((tuple(actor["tile"]) for actor in actors if actor["type"] == 0), None)
    hub = ((left + right) // 2, hall)
    all_cells = {(x, y) for y in range(height) for x in range(width)}
    cross_hall = {(x, y) for y in range(facade + 3, hall + 1) for x in range(left, right)}
    joined = 0
    for lane in landmark["lanes"]:
        x0 = lane["x"]
        wing = {(x, y) for y in range(top, facade + 3) for x in range(x0, x0 + lane["width"])}
        end = (x0 + lane["width"] // 2, top + 1)
        if navigator.shortest_path(hub, end, all_cells - cross_hall - wing):
            joined += 1
    return {
        "lanes": len(landmark["lanes"]), "lanes_joined_to_cross_hall": joined,
        "reachable_from_saved_start": bool(navigator.shortest_path(spawn, hub)),
        "wing_length": facade - top,
    }


def facility_aisle(root, base, sub, path, width, height, grid, aisle):
    left, top = aisle["x"], aisle["y"]
    right, bottom = left + aisle["width"], top + aisle["height"]
    center = left + aisle["width"] // 2
    north, south = (center, top), (center, bottom - 1)
    outside = {(x, y) for y in range(height) for x in range(width)
               if not (left <= x < right and top <= y < bottom)}
    navigator = terrain_navigator(root, base, sub, width, height, grid)
    actors = parse_spt(path.with_suffix(".spt"), width, height)
    players = [tuple(sprite["tile"]) for sprite in actors if sprite["type"] == 0]
    return {
        "aisle_width": aisle["width"],
        "aisle_length": aisle["height"],
        "aisle_connects_entrances": bool(navigator.shortest_path(north, south, outside)),
        "reachable_from_saved_start": any(navigator.shortest_path(player, end)
                                          for player in players for end in (north, south)),
    }


def facility_service_bays(root, base, sub, path, width, height, grid, landmark):
    bays = []
    for bay in landmark["bays"]:
        recess = sum(grid[y * width + x] in (367, 368)
                     for y in range(bay["y"], bay["y"] + bay["height"])
                     for x in range(bay["x"], bay["x"] + bay["width"]))
        bays.append({**bay, "recess_tiles": recess})
    return {**facility_aisle(root, base, sub, path, width, height, grid, landmark["aisle"]), "bays": bays}


def moors_junction(root, base, sub, path, width, height, grid, observed, landmark):
    street, branch = landmark["street"], landmark["branch"]
    x, y = branch["x"], street["y"]
    pavement = {(xx, yy) for yy in range(y, y + 3) for xx in range(width)}
    pavement.update((xx, yy) for yy in range(y) for xx in range(x, x + 3))
    south = landmark.get("south")
    if south:
        pavement.update((xx, yy) for yy in range(south["y"], height) for xx in range(x, x + 3))
    joins = [
        (grid[yy * width + xx], grid[ny * width + nx]) in observed[direction]
        for xx, yy in pavement
        for direction, (nx, ny) in enumerate(((xx + 1, yy), (xx, yy + 1)))
        if (nx, ny) in pavement
    ]
    navigator = terrain_navigator(root, base, sub, width, height, grid)
    actors = parse_spt(path.with_suffix(".spt"), width, height)
    spawn = next((tuple(actor["tile"]) for actor in actors if actor["type"] == 0), None)
    hub = (x + 1, y + 1)
    outside = {(xx, yy) for yy in range(height) for xx in range(width)} - pavement
    approaches = [(0, y + 1), (width - 1, y + 1), (x + 1, 0)]
    if south:
        approaches.append((x + 1, height - 1))
    return {
        "original_kerb": grid[y * width + x:y * width + x + 3] == [265, 226, 266],
        "south_kerb": grid[(y + 2) * width + x:(y + 2) * width + x + 3] == [285, 226, 286]
        if south else None,
        "seen_joins": sum(joins), "total_joins": len(joins),
        "approaches_connected": sum(bool(navigator.shortest_path(hub, end, outside)) for end in approaches),
        "reachable_from_saved_start": bool(navigator.shortest_path(spawn, hub)),
    }


def verify_png(path, root, base, sub, width, height, grid):
    from PIL import Image, ImageChops

    files = {p.name.lower(): p for p in root.iterdir() if p.is_file()}
    base_atlas, sub_atlas = read(files[f"{base}.blk"]), read(files[f"{sub}.blk"])
    palette_file = files.get(f"{base}.pal")
    if palette_file:
        atlas = base_atlas + sub_atlas
        palette = [((word >> 8 & 15) * 17, (word >> 4 & 15) * 17, (word & 15) * 17)
                   for (word,) in iter_unpack(">H", read(palette_file)[:32])]
    else:
        if len(base_atlas) < 0xFA00 + 128 * 3:
            raise ValueError(f"{root}: missing palette for {base}")
        palette = list(iter_unpack("BBB", base_atlas[0xFA00:0xFA00 + 128 * 3]))
    tiles = {}
    expected = Image.new("RGB", (width * 16, height * 16))
    for i, tile in enumerate(grid):
        if tile not in tiles:
            image = Image.new("RGB", (16, 16))
            if palette_file:
                pixels = tile_pixels(atlas, tile)
            else:
                bank, local_tile = divmod(tile, 240)
                sheet = (base_atlas, sub_atlas)[bank]
                block_row, block_column = divmod(local_tile, 20)
                start = block_row * 16 * 320 + block_column * 16
                pixels = [sheet[offset:offset + 16] for offset in range(start, start + 16 * 320, 320)]
            image.putdata([palette[value] for row in pixels for value in row])
            tiles[tile] = image
        expected.paste(tiles[tile], (i % width * 16, i // width * 16))
    with Image.open(path) as image:
        match = image.size == expected.size and ImageChops.difference(image.convert("RGB"), expected).getbbox() is None
    if not match:
        raise ValueError(f"{path}: rendered pixels do not match {base}/{sub} at scale 1")
    return True


def audit(path, roots, override, check_png):
    sidecar = path.with_suffix(".mapgen.json")
    metadata = json.loads(sidecar.read_text(encoding="utf-8-sig")) if sidecar.exists() else {}
    base, sub, width, height, grid = tile_data(read(path))
    engine = override or metadata.get("random", {}).get("engine")
    if base.startswith("afx"):
        engine = "afx"
    if engine not in roots:
        raise ValueError(f"{path}: no tileset game recorded, use --engine")
    root = roots[engine]
    pack = metadata.get("random", {}).get("atlasPack")
    if pack and root.name != pack:
        if Path(pack).name != pack:
            raise ValueError(f"{path}: invalid atlas pack {pack!r}")
        root = root.parent / pack
    count, observed, features, known = reference_corpus(root, base, sub)
    coverage = Counter(tile_role(features[t]) if t < len(features) else "out_of_atlas" for t in grid)
    seams, missing = Counter(), Counter()
    for side, (generated, original) in enumerate(zip(pairs(width, height, grid), observed)):
        for (a, b), frequency in generated.items():
            if a >= len(features) or b >= len(features):
                continue
            role_a, role_b = tile_role(features[a]), tile_role(features[b])
            groups = ["all"]
            if a != b:
                groups.append("distinct")
            if role_a != role_b:
                groups.append("terrain_boundary")
            for group in groups:
                seams[group] += frequency
                if (a, b) in original:
                    seams[group + "_seen"] += frequency
            if (a, b) not in original and a != b:
                missing[("east" if side == 0 else "south", a, b)] += frequency
    context = metadata.get("context") or {}
    landmark = context.get("atlasLandmark") or {}
    png = path.with_suffix(".png")
    result = {
        "profile": context.get("profile", path.stem),
        "engine": engine, "atlas": f"{base}/{sub}", "original_maps": count,
        "atlas_pack": root.name,
        "width": width, "height": height, "coverage": dict(coverage),
        "unseen_tile_cells": sum(t not in known for t in grid),
        "reachable": (context.get("liveValidation") or {}).get("ok"),
        "png_matches_atlas": verify_png(png, root, base, sub, width, height, grid)
        if check_png and png.exists() else None,
        "landmark": landmark.get("kind"),
        "observed_pairs": {
            name: round(seams[name + "_seen"] / seams[name], 4) if seams[name] else None
            for name in ("all", "distinct", "terrain_boundary")
        },
        "largest_unseen_joins": [
            {"direction": direction, "first": a, "second": b, "cells": n}
            for (direction, a, b), n in missing.most_common(8)
        ],
    }
    if engine == "cf1" and base == "intbase" and sub == "intsub0":
        applied = (context.get("surfaceDetail") or {}).get("cells", ())
        result["interior_floor_wear"] = interior_floor_wear(width, height, grid, observed, applied)
    recipes = ATLAS_BRIDGES.get((root.name, base, sub)) or ATLAS_BRIDGES.get((engine, base, sub))
    bridge_cells = set()
    if base == "junbase" and sub == "junsub1":
        live = (context.get("grammarPlan") or {}).get("liveTerrain") or {}
        meanders = beach_meanders(width, height, grid, features, live.get("interiorWaterBodies", []))
        if meanders:
            result["beach_meanders"] = meanders
    if recipes:
        result["bridge_spans"] = bridge_spans(width, height, grid, features, recipes)
        for span in result["bridge_spans"]:
            if not span["deck_slices_over_water"]:
                continue
            horizontal = span["axis"] == "horizontal"
            length = span["deck_tiles_long"] + 2
            bridge_cells.update((span["x"] + (along if horizontal else side),
                                 span["y"] + (side if horizontal else along))
                                for along in range(length) for side in range(2))
    if landmark.get("kind") == "purple_chasm":
        result["chasm_boundary_joins"] = chasm_joins(width, height, grid, features, observed, landmark["bounds"])
        if landmark.get("bridge"):
            result["chasm_crossing"] = chasm_crossing(root, base, sub, path, width, height, grid, features, observed,
                                                     landmark["bridge"])
    if landmark.get("kind") == "desert_escarpment":
        result["desert_escarpment"] = desert_escarpment(root, base, sub, path, width, height, grid, observed, landmark)
    if landmark.get("kind") == "desert_road":
        result["desert_road"] = desert_road(width, grid, features, observed, landmark)
        junction = landmark.get("junction")
        if junction:
            x, y = junction["x"], junction["y"]
            road = {(xx, yy) for arm in landmark["arms"]
                    for yy in range(arm["y"], arm["y"] + arm["height"])
                    for xx in range(arm["x"], arm["x"] + arm["width"])}
            outside = {(xx, yy) for yy in range(height) for xx in range(width)} - road
            nav = terrain_navigator(root, base, sub, width, height, grid)
            start = next((tuple(a["tile"]) for a in parse_spt(path.with_suffix(".spt"), width, height)
                          if a["type"] == 0), None)
            hub = (x + 1, y + 1)
            result["desert_junction"] = {
                "approaches_connected": sum(bool(nav.shortest_path(hub, end, outside))
                                            for end in ((x + 1, 0), (x + 1, height - 1), (0, y + 1))),
                "reachable_from_saved_start": bool(nav.shortest_path(start, hub)),
            }
    if landmark.get("kind") == "desert_compound":
        result["desert_compound"] = desert_compound(root, base, sub, path, width, height, grid, observed, landmark)
    if landmark.get("rockFormations"):
        result["desert_rock_formations"] = desert_rock_formations(
            width, grid, features, observed, landmark["rockFormations"])
    if landmark.get("kind") == "alien_gallery":
        result["gallery_art"] = atlas_piece(width, grid, features, observed, landmark)
        result["gallery_chasms"] = [chasm_joins(width, height, grid, features, observed, rect)
                                    for rect in landmark.get("chasms", [])]
        if landmark.get("pool"):
            result["gallery_pool"] = atlas_piece(width, grid, features, observed,
                                                 {"kind": "pool", "bounds": landmark["pool"]})
    if landmark.get("kind") == "sandstone_front" and landmark.get("trench"):
        trench = landmark["trench"]
        spans = [(row["x"], row["x"] + row["width"], row["y"]) for row in trench["rows"]]
        tiles = [grid[y * width + x:y * width + end] for x, end, y in spans]
        across = [(a, b) for row in tiles for a, b in zip(row, row[1:])]
        downhill = [(grid[y * width + x], grid[ny * width + x])
                    for (left, right, y), (next_left, next_right, ny) in zip(spans, spans[1:])
                    for x in range(max(left, next_left), min(right, next_right))]
        result["desert_trench"] = {
            "rows": len(spans),
            "bend": trench["bend"],
            "tiles": sum(map(len, tiles)),
            "walkable_tiles": sum(tile_role(features[tile]) == "floor" for row in tiles for tile in row),
            "seen_joins": sum(pair in observed[0] for pair in across) +
            sum(pair in observed[1] for pair in downhill),
            "total_joins": len(across) + len(downhill),
        }
    if landmark.get("kind") == "industrial_platforms":
        result["industrial_pieces"] = [atlas_piece(width, grid, features, observed, piece)
                                       for piece in landmark["pieces"]]
        if landmark.get("stairs"):
            bounds = landmark["pieces"][0]["bounds"]
            cells = {(x, y): grid[y * width + x]
                     for y in range(bounds["y"], bounds["y"] + bounds["height"])
                     for x in range(bounds["x"], bounds["x"] + bounds["width"])}
            deck = {cell for cell, tile in cells.items() if tile in (262, 206, 207, 226, 227)}
            entry = landmark["stairs"][0]
            component = connected_cells((entry["x"], entry["y"] - 1), deck)
            dry = {(i % width, i // width) for i, tile in enumerate(grid) if tile_role(features[tile]) == "floor"}
            sprites = parse_spt(path.with_suffix(".spt"), width, height)
            players = [tuple(sprite["tile"]) for sprite in sprites if sprite["type"] == 0]
            accessible = connected_cells(players[0], dry) if players else set()
            stairs = []
            for stair in landmark["stairs"]:
                x, y = stair["x"], stair["y"]
                lane = [grid[row * width + x] for row in range(y, y + 5)]
                stairs.append({
                    "joins_deck": (x, y - 1) in component,
                    "matches_original_stairs": lane[:4] == [325, 345, 365, 386],
                    "clear_approach": all(tile_role(features[tile]) == "floor" for tile in lane),
                })
            result["industrial_deck"] = {
                "tiles": len(deck),
                "connected_tiles": len(component),
                "fixture_count": sum(tile == 206 for tile in cells.values()),
                "reachable_from_saved_start": bool(accessible & component),
                "stairs": stairs,
            }
            bay = landmark.get("serviceBay")
            if bay:
                middle = bay["x"] + bay["width"] // 2
                bottom = bay["y"] + bay["height"]
                lane = {(middle, row) for row in range(bay["y"] + 2, bottom)}
                result["industrial_deck"]["service_bay"] = {
                    "lane_tiles": len(lane),
                    "walkable_tiles": len(lane & dry),
                    "reachable_from_saved_start": lane <= accessible,
                    "open_approach": (middle, bottom) in dry,
                }
    if landmark.get("kind") == "snow_groves":
        result["pine_stamps"] = [atlas_piece(width, grid, features, observed, piece)
                                 for piece in landmark["pieces"]]
    if base == "icebase":
        building_doors = None
        for stamp in (context.get("settlementDetails") or {}).get("stamps", []):
            if not stamp["committed"]:
                continue
            cells = {(cell["x"], cell["y"]): cell["tile"] for cell in stamp["cells"]}
            joins = [(axis, (tile, cells[nxt])) for (x, y), tile in cells.items()
                     for axis, nxt in enumerate(((x + 1, y), (x, y + 1))) if nxt in cells]
            key = "ice_scenery_huts" if stamp["kind"] == "scenery_hut" else "ice_fences"
            record = {
                "kind": stamp["kind"],
                "cells": len(cells),
                "saved_tiles_match": all(grid[y * width + x] == tile for (x, y), tile in cells.items()),
                "observed_internal_joins": sum(edge in observed[axis] for axis, edge in joins),
                "internal_joins": len(joins),
            }
            if key == "ice_scenery_huts":
                record["setting"] = stamp.get("setting")
                if record["setting"] in ("shore", "cliff"):
                    role = "water" if record["setting"] == "shore" else "drop"
                    xs, ys = zip(*cells)
                    record["saved_frontage_within_six_tiles"] = any(
                        tile_role(features[grid[y * width + x]]) == role
                        for y in range(max(0, min(ys) - 6), min(height, max(ys) + 7))
                        for x in range(max(0, min(xs) - 6), min(width, max(xs) + 7))
                    )
                if building_doors is None:
                    actors = parse_spt(path.with_suffix(".spt"), width, height)
                    structures = classify_sprites(actors)[0]["structures"]
                    building_doors = {tuple(door["tile"]) for door in destroy_building_records(structures)}
                record["mission_doors_on_footprint"] = len(building_doors & cells.keys())
            result.setdefault(key, []).append(record)
        island = ((context.get("v3") or {}).get("intentStyleContract") or {}).get("offshoreIsland")
        if island:
            origin = (island["x"], island["y"])
            nav = terrain_navigator(root, base, sub, width, height, grid)
            dry = {(x, y) for y, row in enumerate(nav.tile_walkable_grid) for x, walkable in enumerate(row) if walkable}
            component = connected_cells(origin, dry)
            spawn = next((tuple(a["tile"]) for a in parse_spt(path.with_suffix(".spt"), width, height)
                          if a["type"] == 0), None)
            result["ice_offshore_island"] = {
                "intended_tiles": island["cells"],
                "saved_dry_tiles": len(component),
                "touches_map_edge": any(x in (0, width - 1) or y in (0, height - 1) for x, y in component),
                "dry_connection_to_spawn": origin in dry and bool(nav.shortest_path(origin, spawn)),
            }
    if base == "icebase" and context.get("visualComposition") in {"lake_terraces", "cliff_country"}:
        contract = (context.get("v3") or {}).get("intentStyleContract") or {}
        cliff = contract.get("cliff")
        terrace = {"present": bool(cliff)}
        if cliff:
            nav = terrain_navigator(root, base, sub, width, height, grid)
            spawn = next((tuple(a["tile"]) for a in parse_spt(path.with_suffix(".spt"), width, height)
                          if a["type"] == 0), None)
            def stairs_at(band):
                x, top = band["crossing"]["x"], band["top"]
                north, south = (x, top - 2), (x, top + 6)
                stairs = nav.shortest_path(north, south) or []
                return {
                    "crosses_stairs": any(abs(px - x) <= 1 and py == top + 2 for px, py in stairs),
                    "reachable_from_saved_start": bool(nav.shortest_path(spawn, north)
                                                       or nav.shortest_path(spawn, south)),
                }
            bands = contract.get("cliffBands") or [cliff]
            checks = [stairs_at(band) for band in bands]
            terrace.update({key: all(check[key] for check in checks) for key in checks[0]})
            if len(bands) > 1:
                terrace["bands"] = [{**band, **check} for band, check in zip(bands, checks)]
        result["ice_terrace"] = terrace
    if landmark.get("kind") == "facility_compound":
        result["compound_entrance"] = compound_entrance(width, grid, features, landmark)
        result["compound_art"] = atlas_piece(width, grid, features, observed, landmark)
        if landmark.get("annex"):
            result["annex_entrance"] = compound_entrance(width, grid, features, landmark["annex"])
            result["annex_art"] = atlas_piece(width, grid, features, observed, landmark["annex"])
    if landmark.get("kind") == "facility_halls":
        result["facility_halls"] = facility_halls(root, base, sub, path, width, height, grid, landmark)
        result["compound_art"] = atlas_piece(width, grid, features, observed, landmark)
    if landmark.get("kind") == "facility_galleries":
        result["facility_galleries"] = facility_galleries(root, base, sub, path, width, height, grid, landmark)
        result["compound_art"] = atlas_piece(width, grid, features, observed, landmark)
    if landmark.get("kind") == "facility_service_bays":
        result["facility_service_bays"] = facility_service_bays(root, base, sub, path, width, height, grid, landmark)
        result["compound_art"] = atlas_piece(width, grid, features, observed, landmark)
    if landmark.get("checkpoint"):
        checkpoint = landmark["checkpoint"]
        result["facility_checkpoint"] = {**atlas_piece(width, grid, features, observed, checkpoint),
                                         **facility_aisle(root, base, sub, path, width, height, grid, checkpoint["aisle"])}
    if landmark.get("pipeRacks"):
        piece = landmark["pipeRacks"]
        bounds = piece["bounds"]
        runs = []
        for y in range(bounds["y"] + 1, bounds["y"] + bounds["height"], 2):
            start = y * width + bounds["x"]
            row = grid[start:start + bounds["width"]]
            run = list(row[1:])
            while run and run[-1] == 4:
                run.pop()
            if row[0] == row[-1] == 4 and len(run) >= 5 and run[0] in (200, 222) and run[-1] in (203, 227):
                runs.append(len(run))
        result["facility_pipe_racks"] = {**atlas_piece(width, grid, features, observed, piece),
                                        "expected_runs": piece["racks"], "run_lengths": runs}
    if landmark.get("kind") == "moors_junction":
        result["moors_junction"] = moors_junction(root, base, sub, path, width, height, grid, observed, landmark)
    scenery = landmark.get("huts") or landmark.get("bunkers")
    if scenery:
        doors = {tuple(actor["tile"]) for actor in parse_spt(path.with_suffix(".spt"), width, height)
                 if "Door" in actor["name"]}
        result["roadside_buildings"] = []
        for piece in scenery:
            art = atlas_piece(width, grid, features, observed, piece)
            bounds = piece["bounds"]
            cells = {(x, y) for y in range(bounds["y"], bounds["y"] + bounds["height"])
                     for x in range(bounds["x"], bounds["x"] + bounds["width"])}
            base_id = 240 if piece["kind"] == "moors_hut" else 9
            art["matches_atlas_art"] = all(grid[y * width + x] ==
                                           base_id + 20 * (y - bounds["y"]) + x - bounds["x"]
                                           for x, y in cells)
            art["door_sprite_count"] = len(doors & cells)
            result["roadside_buildings"].append(art)
    if landmark.get("kind") == "moors_road":
        arms, turn = landmark.get("arms", [landmark["bounds"]]), landmark.get("turn")
        bridge = landmark.get("bridge")
        strips = [paved_road_joins(root, base, sub, width, height, grid, arm, bridge) for arm in arms]
        result["paved_road_strips"] = {"seen": sum(s["seen"] for s in strips),
                                       "total": sum(s["total"] for s in strips),
                                       "edge_to_edge": len(strips) == 1 and strips[0]["edge_to_edge"]}
        if turn:
            result["paved_road_turn"] = paved_road_turn(width, grid, turn, arms)
        if bridge:
            result["paved_road_bridge"] = masonry_span(root, base, sub, width, grid, bridge, arms[0], features)
            if turn:
                result["bent_masonry_route"] = bent_masonry_route(width, grid, arms, turn, bridge)
            masonry = result["paved_road_bridge"]
            if masonry["original_span"] and min(masonry["wet_approaches"]) > 0:
                bridge_cells.update((x, y) for x in range(bridge["x"], bridge["x"] + bridge["width"])
                                    for y in range(bridge["y"], bridge["y"] + bridge["height"]))
        causeway = landmark.get("causeway")
        if causeway:
            second, arm = causeway["bridge"], causeway["arm"]
            masonry = masonry_span(root, base, sub, width, grid, second, arm, features)
            sx, sy = second["x"], second["y"]
            deck = {(x, y) for x in range(sx, sx + second["width"])
                    for y in range(sy, sy + second["height"])}
            before, after = (arm["x"], sy + 2), (arm["x"] + arm["width"] - 1, sy + 2)
            nav = terrain_navigator(root, base, sub, width, height, grid)
            route = nav.shortest_path(before, after) or []
            players = [tuple(a["tile"]) for a in parse_spt(path.with_suffix(".spt"), width, height)
                       if a["type"] == 0]
            result["secondary_causeway"] = {
                **masonry,
                "dry_route_over_deck": any(cell in deck for cell in route),
                "reachable_from_saved_start": bool(players and nav.shortest_path(players[0], before)),
            }
            if masonry["original_span"] and min(masonry["wet_approaches"]) > 0:
                bridge_cells.update(deck)
    states = context.get("riverChannelStates") or {}
    if states.get("Validated"):
        result["main_rivers"] = channel_connections(width, height, grid, features,
                                                    states["Validated"], bridge_cells)
    if (engine, base, sub) == ("cf2", "morbase", "morsub0") and context.get("townPlan"):
        result["town_streets"] = town_streets(root, base, sub, path, width, height, grid, features, context["townPlan"])
    return result


def campaign_atlas_inventory(data):
    campaigns = []
    for root in sorted(data.iterdir()):
        if not root.is_dir() or root.name.lower() == "custom":
            continue
        files = {p.name.lower(): p for p in root.iterdir() if p.is_file()}
        atlases, rejected = Counter(), []
        for name, path in sorted(files.items()):
            if not (name.startswith("mapm") and name.endswith(".map")):
                continue
            try:
                base, sub, *_ = tile_data(read(path))
            except (ValueError, OSError, IndexError) as error:
                rejected.append({"map": path.name, "error": str(error)})
                continue
            atlases[base, sub] += 1
        records = []
        for (base, sub), maps in sorted(atlases.items()):
            asset_names = [f"{atlas}.{ext}" for atlas in (base, sub)
                           for ext in ("blk", "hit", "bht")]
            asset_names.append(f"{base}.pal")
            fingerprints = {name: sha256(read(files[name])).hexdigest()
                            for name in asset_names if name in files}
            records.append({"base": base, "sub": sub, "maps": maps,
                            "asset_sha256": fingerprints,
                            "missing_assets": [name for name in asset_names if name not in files]})
        if records or rejected:
            campaigns.append({"campaign": root.name, "atlases": records, "unread_maps": rejected})
    return campaigns


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("maps", nargs="*", type=Path)
    parser.add_argument("--cf1", type=Path, default=Path("Run/Data/Amiga"))
    parser.add_argument("--cf2", type=Path, default=Path("Run/Data/Amiga2"))
    parser.add_argument("--afx", type=Path, default=Path("Run/Data/AmigaFormat_XMAS"))
    parser.add_argument("--engine", choices=("cf1", "cf2"))
    parser.add_argument("--verify-png", action="store_true",
                        help="Verify any sibling PNG against the atlas at scale 1 with no overlays")
    parser.add_argument("--inventory-root", type=Path,
                        help="List campaign map families and fingerprint their atlas assets")
    args = parser.parse_args()
    if args.inventory_root:
        if args.maps:
            parser.error("Pass either saved maps or --inventory-root")
        print(json.dumps(campaign_atlas_inventory(args.inventory_root), indent=2))
        return
    if not args.maps:
        parser.error("Provide at least one map or --inventory-root")
    roots = {"cf1": args.cf1, "cf2": args.cf2, "afx": args.afx}
    result = [audit(path, roots, args.engine, args.verify_png) for path in args.maps]
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
