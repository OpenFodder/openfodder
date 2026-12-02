#!/usr/bin/env python3
"""Round-trip official jungle sub1 beach/river tiles through the current smoother.

This diagnostic focuses on the sub1 pixel-edge path used by
Run/Scripts/MapGen/Terrain/Smoothing/Jungle.js:

    original .map -> jungle sub1 charmap -> current beach/river/quicksand
    edge chooser -> tile-ID comparison

It intentionally scores beach/river/quicksand cells and their immediate
transition context, not the whole map. Exact mismatches are not automatically
bugs because official maps were hand-authored and the smoother makes seeded
variant choices. The actionable cases are unsupported original tiles, feature
mismatches, and beach water-edge tiles that are valid in the edge table but the
runtime currently skips.
"""

from __future__ import annotations

import argparse
import json
import re
import struct
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Lib"))
from cf1_loader import load_map, repo_root  # noqa: E402
from tile_semantics import build_semantics, load_jungle_tree_smoother_ids  # noqa: E402


FEATURES = ("beach", "river", "quicksand")
SUB1_BASE_WATER_TILES = {297, 298, 316, 317}
DIRECTIONS = ("N", "E", "S", "W")
OFFSETS = {
    "N": (0, -1),
    "E": (1, 0),
    "S": (0, 1),
    "W": (-1, 0),
}
CHARS = {
    "water": ".",
    "ground": "#",
    "path": "+",
    "beach": "B",
    "tree": "T",
    "bank": "~",
}


def resolve_path(value: str | Path) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path
    return repo_root() / path


def find_balanced(text: str, start: int, open_char: str = "{", close_char: str = "}") -> tuple[int, int] | None:
    depth = 0
    in_string = False
    quote = ""
    escaped = False
    for index in range(start, len(text)):
        ch = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == quote:
                in_string = False
            continue
        if ch in ("'", '"'):
            in_string = True
            quote = ch
            continue
        if ch == open_char:
            if depth == 0:
                start = index
            depth += 1
        elif ch == close_char:
            depth -= 1
            if depth == 0:
                return start, index + 1
    return None


def extract_named_block(text: str, name: str) -> str:
    match = re.search(rf"\b{re.escape(name)}\s*:", text)
    if not match:
        raise RuntimeError(f"missing block {name}")
    brace = text.find("{", match.end())
    bounds = find_balanced(text, brace)
    if not bounds:
        raise RuntimeError(f"unterminated block {name}")
    return text[bounds[0]:bounds[1]]


def parse_edge_profile(record_text: str) -> dict[str, list[Any]]:
    profiles: dict[str, list[Any]] = {}
    for direction in DIRECTIONS:
        match = re.search(
            rf"\b{direction}\s*:\s*\[\s*\"([^\"]+)\"\s*,\s*\"([^\"]+)\"\s*,\s*(-?\d+)\s*\]",
            record_text,
        )
        if match:
            profiles[direction] = [match.group(1), match.group(2), int(match.group(3))]
    return profiles


def parse_tile_records(feature_block: str) -> dict[str, dict[str, Any]]:
    tiles_block = extract_named_block(feature_block, "tiles")
    records: dict[str, dict[str, Any]] = {}
    cursor = 0
    while True:
        match = re.search(r'"(\d+)"\s*:', tiles_block[cursor:])
        if not match:
            break
        tile_id = match.group(1)
        entry_start = cursor + match.end()
        brace = tiles_block.find("{", entry_start)
        bounds = find_balanced(tiles_block, brace)
        if not bounds:
            raise RuntimeError(f"unterminated tile record {tile_id}")
        record_text = tiles_block[bounds[0]:bounds[1]]
        center = re.search(r'center\s*:\s*"([^"]+)"', record_text)
        edges = {}
        for direction in DIRECTIONS:
            edge_match = re.search(rf"\b{direction}\s*:\s*\"([^\"]*)\"", record_text)
            if edge_match:
                edges[direction] = edge_match.group(1)
        if not center or len(edges) != 4:
            raise RuntimeError(f"incomplete tile record {tile_id}")
        records[tile_id] = {
            "center": center.group(1),
            "edges": edges,
            "edgeProfile": parse_edge_profile(record_text),
        }
        cursor = bounds[1]
    return records


def load_sub1_edge_data(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    sub1 = extract_named_block(text, "sub1")
    data: dict[str, Any] = {}
    for feature in FEATURES:
        block = extract_named_block(sub1, feature)
        records = parse_tile_records(block)
        by_center: dict[str, list[int]] = defaultdict(list)
        for tile_id, record in records.items():
            by_center[record["center"]].append(int(tile_id))
        data[feature] = {
            "tiles": records,
            "byCenter": {key: sorted(values) for key, values in by_center.items()},
        }
    return data


def js_int32(value: int) -> int:
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value & 0x80000000 else value


def js_urshift(value: int, bits: int) -> int:
    return (value & 0xFFFFFFFF) >> bits


def hash_tile(seed: int, x: int, y: int, salt: int = 0) -> int:
    value = js_int32(
        js_int32(seed)
        + js_int32(x * 374761393)
        + js_int32(y * 668265263)
        + js_int32((salt or 0) * 1013904223)
    )
    value = js_int32(value ^ js_urshift(value, 13))
    value = js_int32(value * 1274126177)
    return (value ^ js_urshift(value, 16)) & 0xFFFFFFFF


def pick(seed: int, values: list[int], x: int, y: int, salt: int) -> int:
    if not values:
        return 0
    return values[hash_tile(seed, x, y, salt) % len(values)]


def normalize_class(value: str | None) -> str | None:
    return "darkgrass" if value == "lightgrass" else value


def class_set(a: str, b: str) -> set[str]:
    return {normalize_class(a) or "", normalize_class(b) or ""}


def class_for_glyph(glyph: str) -> str | None:
    if glyph == "S":
        return "sand"
    if glyph == "W":
        return "water"
    if glyph == "Q":
        return "quicksand"
    if glyph in ("G", "L"):
        return "darkgrass"
    return None


def glyph_for_class(cls: str) -> str:
    if cls == "sand":
        return "S"
    if cls == "water":
        return "W"
    if cls == "quicksand":
        return "Q"
    if cls == "lightgrass":
        return "L"
    return "G"


def edge_profile_fits(record: dict[str, Any], direction: str, current_class: str, neighbour_class: str, require_neighbour: bool = False) -> bool:
    profile = (record.get("edgeProfile") or {}).get(direction)
    if not profile:
        return True
    allowed = class_set(current_class, neighbour_class)
    first = normalize_class(profile[0])
    second = normalize_class(profile[1])
    neighbour = normalize_class(neighbour_class)
    if first not in allowed or second not in allowed:
        return False
    return not require_neighbour or first == neighbour or second == neighbour


def edge_glyphs_fit(edge: str, current_class: str, neighbour_class: str) -> bool:
    allowed = class_set(current_class, neighbour_class)
    darkgrass_tolerance = 4 if ("water" in allowed and "darkgrass" not in allowed) else 0
    darkgrass_count = 0
    for glyph in edge:
        cls = class_for_glyph(glyph)
        if not cls:
            continue
        cls = normalize_class(cls) or cls
        if cls in allowed:
            continue
        if cls == "darkgrass" and darkgrass_count < darkgrass_tolerance:
            darkgrass_count += 1
            continue
        return False
    return True


def candidate_fits_direction(record: dict[str, Any], direction: str, current_class: str, neighbour_class: str, strict_same_class: bool) -> bool:
    edge = (record.get("edges") or {}).get(direction)
    if not edge:
        return False
    if normalize_class(current_class) == normalize_class(neighbour_class):
        if strict_same_class:
            return edge_profile_fits(record, direction, current_class, neighbour_class)
        return True
    return edge_profile_fits(record, direction, current_class, neighbour_class, True) and edge_glyphs_fit(edge, current_class, neighbour_class)


def candidate_penalty_direction(record: dict[str, Any], direction: str, current_class: str, neighbour_class: str) -> int:
    edge = (record.get("edges") or {}).get(direction)
    if not edge:
        return 4000
    if normalize_class(current_class) == normalize_class(neighbour_class):
        return 0 if edge_profile_fits(record, direction, current_class, neighbour_class) else 180
    if not edge_profile_fits(record, direction, current_class, neighbour_class, True):
        return 1800
    if not edge_glyphs_fit(edge, current_class, neighbour_class):
        return 450
    return 0


def score_edge(candidate_edge: str, neighbour_edge: str | None, hint_glyph: str | None) -> int:
    score = 0
    if neighbour_edge is not None:
        if candidate_edge == neighbour_edge:
            return 100
        for left, right in zip(candidate_edge, neighbour_edge):
            if left == right:
                score += 8
            elif (left == "G" and right == "L") or (left == "L" and right == "G"):
                score += 5
            elif left == "." or right == ".":
                score -= 1
            else:
                score -= 5
        return score
    if not hint_glyph:
        return 0
    for glyph in candidate_edge:
        if glyph == hint_glyph:
            score += 4
        elif (hint_glyph == "G" and glyph == "L") or (hint_glyph == "L" and glyph == "G"):
            score += 3
        elif glyph == ".":
            score -= 1
        elif hint_glyph == "W" or glyph == "W":
            score -= 8
        elif hint_glyph == "Q" or glyph == "Q":
            score -= 6
        else:
            score -= 4
    return score


def candidate_style_bias(feature: str, tile_id: int) -> int:
    if feature == "beach":
        if tile_id in {336, 337, 339, 357}:
            return -260
        if tile_id == 314:
            return -120
        if tile_id in {258, 259, 293, 294, 295}:
            return 35
        if tile_id in {277, 279, 292}:
            return 20
    return 0


def candidate_repeat_penalty(feature: str, current_class: str, tile_id: int, north_tile: int, west_tile: int) -> int:
    if feature != "beach" or current_class != "sand":
        return 0
    penalty = 0
    if tile_id == west_tile:
        penalty += 65
    if tile_id == north_tile:
        penalty += 35
    return penalty


def char_at(chars: list[list[str]], x: int, y: int, fallback: str = "#") -> str:
    if 0 <= y < len(chars) and 0 <= x < len(chars[y]):
        return chars[y][x]
    return fallback


def has_nearby(chars: list[list[str]], x: int, y: int, target: str, radius: int = 1) -> bool:
    for dx in range(-radius, radius + 1):
        for dy in range(-radius, radius + 1):
            if dx == 0 and dy == 0:
                continue
            if max(abs(dx), abs(dy)) > radius:
                continue
            if char_at(chars, x + dx, y + dy, "") == target:
                return True
    return False


def feature_for_cell(chars: list[list[str]], x: int, y: int) -> str | None:
    ch = char_at(chars, x, y)
    if ch == CHARS["bank"]:
        return "quicksand"
    if ch == CHARS["beach"]:
        return "beach"
    if ch == CHARS["water"]:
        return "beach" if has_nearby(chars, x, y, CHARS["beach"], 1) else "river"
    if ch == CHARS["ground"]:
        if has_nearby(chars, x, y, CHARS["bank"], 1):
            return "quicksand"
        if has_nearby(chars, x, y, CHARS["beach"], 1):
            return "beach"
        if has_nearby(chars, x, y, CHARS["water"], 1):
            return "river"
    return None


def class_for_char(feature: str, ch: str) -> str:
    if feature == "quicksand":
        return "quicksand" if ch == CHARS["bank"] else "darkgrass"
    if feature == "beach":
        if ch == CHARS["water"]:
            return "water"
        if ch == CHARS["beach"]:
            return "sand"
        return "darkgrass"
    if feature == "river":
        return "water" if ch == CHARS["water"] else "darkgrass"
    return "darkgrass"


def class_at_or_self(chars: list[list[str]], x: int, y: int, fallback_feature: str, fallback_class: str) -> str:
    if not (0 <= y < len(chars) and 0 <= x < len(chars[y])):
        return fallback_class
    feature = feature_for_cell(chars, x, y) or fallback_feature
    return class_for_char(feature, char_at(chars, x, y))


def cardinal_class_counts(chars: list[list[str]], x: int, y: int, feature: str, cls: str) -> Counter[str]:
    counts: Counter[str] = Counter()
    for dx, dy in OFFSETS.values():
        counts[class_at_or_self(chars, x + dx, y + dy, feature, cls)] += 1
    return counts


def should_keep_plain_beach_sand(seed: int, chars: list[list[str]], x: int, y: int, feature: str, ch: str) -> bool:
    if feature != "beach" or ch != CHARS["beach"]:
        return False
    counts = cardinal_class_counts(chars, x, y, feature, "sand")
    if counts["water"] != 1 or counts["sand"] < 1 or counts["darkgrass"] > 2:
        return False
    return hash_tile(seed, x, y, 6371) % 100 < 18


def should_apply_pixel_edge(seed: int, chars: list[list[str]], x: int, y: int, feature: str, ch: str) -> bool:
    # Mirror Jungle.js: official sub1 maps usually keep water cells as plain
    # water variants and carry beach/river detail on neighbouring land/sand.
    if ch == CHARS["water"]:
        return False

    if should_keep_plain_beach_sand(seed, chars, x, y, feature, ch):
        return False

    if feature == "beach" and ch == CHARS["ground"]:
        beach_contact = 0
        for dx, dy in OFFSETS.values():
            neighbour = char_at(chars, x + dx, y + dy, CHARS["ground"])
            if neighbour in (CHARS["beach"], CHARS["water"]):
                beach_contact += 1
        if beach_contact < 3:
            return False

    current_class = class_for_char(feature, ch)
    for dx, dy in OFFSETS.values():
        nx = x + dx
        ny = y + dy
        if not (0 <= ny < len(chars) and 0 <= nx < len(chars[ny])):
            continue
        neighbour_feature = feature_for_cell(chars, nx, ny) or feature
        neighbour_class = class_for_char(neighbour_feature, char_at(chars, nx, ny))
        if neighbour_class != current_class:
            return True
    return False


def record_lookup(edge_data: dict[str, Any]) -> dict[int, dict[str, Any]]:
    lookup: dict[int, dict[str, Any]] = {}
    for feature in FEATURES:
        for tile_id, record in edge_data[feature]["tiles"].items():
            lookup[int(tile_id)] = record
    return lookup


def tile_feature_records(edge_data: dict[str, Any]) -> dict[int, dict[str, dict[str, Any]]]:
    lookup: dict[int, dict[str, dict[str, Any]]] = defaultdict(dict)
    for feature in FEATURES:
        for tile_id, record in edge_data[feature]["tiles"].items():
            lookup[int(tile_id)][feature] = record
    return lookup


def valid_for_context(record: dict[str, Any], chars: list[list[str]], x: int, y: int, feature: str, cls: str) -> bool:
    for direction, (dx, dy) in OFFSETS.items():
        neighbour_class = class_at_or_self(chars, x + dx, y + dy, feature, cls)
        if not candidate_fits_direction(record, direction, cls, neighbour_class, False):
            return False
    return True


def choose_edge_tile(
    seed: int,
    edge_data: dict[str, Any],
    chars: list[list[str]],
    placed: list[list[int]],
    lookup: dict[int, dict[str, Any]],
    x: int,
    y: int,
    feature: str,
    ch: str,
) -> int | None:
    group = edge_data.get(feature)
    if not group:
        return None
    cls = class_for_char(feature, ch)
    candidates = group["byCenter"].get(cls, [])
    if not candidates:
        return None
    if not should_apply_pixel_edge(seed, chars, x, y, feature, ch):
        return None

    north_tile = placed[y - 1][x] if y > 0 else -1
    west_tile = placed[y][x - 1] if x > 0 else -1
    north_rec = lookup.get(north_tile)
    west_rec = lookup.get(west_tile)
    neighbour_classes = {
        "N": class_at_or_self(chars, x, y - 1, feature, cls),
        "E": class_at_or_self(chars, x + 1, y, feature, cls),
        "S": class_at_or_self(chars, x, y + 1, feature, cls),
        "W": class_at_or_self(chars, x - 1, y, feature, cls),
    }
    hints = {direction: glyph_for_class(value) for direction, value in neighbour_classes.items()}

    best_tile = candidates[0]
    best_score = -1_000_000_000.0
    found = False

    for pass_index in range(2):
        if found:
            break
        strict_same_class = pass_index == 0
        for tile_id in candidates:
            record = group["tiles"].get(str(tile_id))
            if not record:
                continue
            if not all(candidate_fits_direction(record, direction, cls, neighbour_classes[direction], strict_same_class) for direction in DIRECTIONS):
                continue
            score = 0.0
            score += score_edge(record["edges"]["N"], north_rec["edges"]["S"] if north_rec else None, None if north_rec else hints["N"])
            score += score_edge(record["edges"]["W"], west_rec["edges"]["E"] if west_rec else None, None if west_rec else hints["W"])
            score += score_edge(record["edges"]["E"], None, hints["E"])
            score += score_edge(record["edges"]["S"], None, hints["S"])
            score += candidate_style_bias(feature, tile_id)
            score -= candidate_repeat_penalty(feature, cls, tile_id, north_tile, west_tile)
            score -= pass_index * 1000
            score += (hash_tile(seed, x, y, 5101 + tile_id) & 7) * 0.001
            if score > best_score:
                best_score = score
                best_tile = tile_id
                found = True

    if not found:
        for tile_id in candidates:
            record = group["tiles"].get(str(tile_id))
            if not record:
                continue
            penalty = sum(candidate_penalty_direction(record, direction, cls, neighbour_classes[direction]) for direction in DIRECTIONS)
            score = 0.0
            score += score_edge(record["edges"]["N"], north_rec["edges"]["S"] if north_rec else None, None if north_rec else hints["N"])
            score += score_edge(record["edges"]["W"], west_rec["edges"]["E"] if west_rec else None, None if west_rec else hints["W"])
            score += score_edge(record["edges"]["E"], None, hints["E"])
            score += score_edge(record["edges"]["S"], None, hints["S"])
            score += candidate_style_bias(feature, tile_id)
            score -= candidate_repeat_penalty(feature, cls, tile_id, north_tile, west_tile)
            score -= penalty
            score += (hash_tile(seed, x, y, 6101 + tile_id) & 7) * 0.001
            if score > best_score:
                best_score = score
                best_tile = tile_id
                found = True

    return best_tile if found else None


def base_tile_for_char(seed: int, ch: str, x: int, y: int) -> int:
    if ch == CHARS["water"]:
        return pick(seed, [297, 298, 316, 317], x, y, ord(ch))
    if ch == CHARS["beach"]:
        return pick(seed, [256, 257], x, y, ord(ch))
    if ch == CHARS["bank"]:
        return pick(seed, [107, 167], x, y, ord(ch))
    return -1


def tile_to_char(tile_id: int, edge_records: dict[int, dict[str, dict[str, Any]]], semantics, tree_ids: set[int]) -> str:
    records = edge_records.get(tile_id) or {}
    centers = [records[feature]["center"] for feature in FEATURES if feature in records]
    if "quicksand" in centers:
        return CHARS["bank"]
    if "sand" in centers:
        return CHARS["beach"]
    if "water" in centers:
        return CHARS["water"]
    if tile_id in tree_ids or semantics.visual_class(tile_id) == "tree":
        return CHARS["tree"]
    if semantics.visual_class(tile_id) == "water":
        return CHARS["water"]
    return CHARS["ground"]


def build_charmap(world: dict[str, Any], edge_records: dict[int, dict[str, dict[str, Any]]]) -> list[list[str]]:
    semantics = build_semantics("jun", "sub1")
    tree_ids = set(load_jungle_tree_smoother_ids())
    chars: list[list[str]] = []
    for y in range(world["height"]):
        row: list[str] = []
        for x in range(world["width"]):
            row.append(tile_to_char(world["tiles"][y][x] & 0x1FF, edge_records, semantics, tree_ids))
        chars.append(row)
    return chars


def smooth_tiles(seed: int, chars: list[list[str]], edge_data: dict[str, Any]) -> list[list[int]]:
    height = len(chars)
    width = len(chars[0]) if height else 0
    lookup = record_lookup(edge_data)
    tiles = [[base_tile_for_char(seed, chars[y][x], x, y) for x in range(width)] for y in range(height)]
    placed = [[-1 for _ in range(width)] for _ in range(height)]

    for y in range(height):
        for x in range(width):
            feature = feature_for_cell(chars, x, y)
            if not feature:
                continue
            tile = choose_edge_tile(seed, edge_data, chars, placed, lookup, x, y, feature, chars[y][x])
            if tile is None:
                continue
            tiles[y][x] = tile
            placed[y][x] = tile

    return tiles


def focus_cell(tile_id: int, predicted: int, ch: str, feature: str | None, edge_records: dict[int, dict[str, dict[str, Any]]]) -> bool:
    if tile_id in edge_records:
        return True
    if predicted >= 0:
        return True
    if feature is not None:
        return True
    return ch in (CHARS["water"], CHARS["beach"], CHARS["bank"])


def classify_cell(
    original: int,
    predicted: int,
    chars: list[list[str]],
    edge_data: dict[str, Any],
    edge_records: dict[int, dict[str, dict[str, Any]]],
    x: int,
    y: int,
) -> tuple[str, dict[str, Any]]:
    ch = chars[y][x]
    feature = feature_for_cell(chars, x, y)
    cls = class_for_char(feature, ch) if feature else None
    records = edge_records.get(original) or {}
    original_features = sorted(records)

    detail = {
        "x": x,
        "y": y,
        "char": ch,
        "feature": feature,
        "class": cls,
        "original": original,
        "predicted": predicted,
        "originalFeatures": original_features,
    }

    if predicted == original:
        return "exact", detail
    if ch == CHARS["water"] and original in SUB1_BASE_WATER_TILES:
        if predicted in SUB1_BASE_WATER_TILES:
            return "valid_original_base_water_variant_not_chosen", detail
        if feature in ("beach", "river"):
            return "base_water_replaced_by_edge", detail
    if feature and feature in records and cls:
        record = records[feature]
        if record["center"] == cls and valid_for_context(record, chars, x, y, feature, cls):
            if feature == "beach" and ch == CHARS["water"] and predicted in SUB1_BASE_WATER_TILES:
                return "valid_original_beach_water_edge_not_chosen", detail
            return "valid_original_variant_not_chosen", detail
        if record["center"] != cls:
            detail["originalCenter"] = record["center"]
            return "original_center_mismatch", detail
        return "original_known_but_context_rejected", detail
    if records:
        return "original_feature_mismatch", detail
    if original in (296, 315):
        return "known_bad_water_candidate_present", detail
    return "original_not_in_sub1_edge_table", detail


def compare_map(path: Path, seed: int, edge_data: dict[str, Any], charmap_dir: Path | None, overlay_dir: Path | None) -> dict[str, Any]:
    world = load_map(path)
    if not world:
        raise RuntimeError(f"could not load map: {path}")
    if world.get("prefix") != "jun" or world.get("sub_variant") != "sub1":
        raise RuntimeError(f"not a jungle sub1 map: {path}")

    edge_records = tile_feature_records(edge_data)
    chars = build_charmap(world, edge_records)
    predicted = smooth_tiles(seed, chars, edge_data)

    if charmap_dir:
        charmap_dir.mkdir(parents=True, exist_ok=True)
        charmap_path = charmap_dir / f"{path.stem}.junsub1.charmap.txt"
        with charmap_path.open("w", encoding="utf-8") as handle:
            handle.write(f"# Char map reversed from {path.as_posix()}\n")
            handle.write(f"# Size: {world['width']}x{world['height']}\n")
            handle.write("# Chars: . water  B beach/sand  ~ quicksand  T tree  # ground\n")
            for row in chars:
                handle.write("".join(row) + "\n")
    else:
        charmap_path = None

    overlay_path = None
    if overlay_dir:
        overlay_dir.mkdir(parents=True, exist_ok=True)
        raw = bytearray(path.read_bytes())
        offset = 0x60
        for y in range(world["height"]):
            for x in range(world["width"]):
                tile = predicted[y][x]
                if tile < 0:
                    tile = world["tiles"][y][x] & 0x1FF
                struct.pack_into(">H", raw, offset, tile)
                offset += 2
        overlay_path = overlay_dir / f"{path.stem}.junsub1.roundtrip.map"
        overlay_path.write_bytes(raw)

    status_counts: Counter[str] = Counter()
    char_counts: Counter[str] = Counter()
    feature_counts: Counter[str] = Counter()
    mismatch_pairs: Counter[tuple[int, int, str]] = Counter()
    original_tile_counts: Counter[int] = Counter()
    predicted_tile_counts: Counter[int] = Counter()
    examples: dict[str, list[dict[str, Any]]] = defaultdict(list)
    focus = 0

    for y in range(world["height"]):
        for x in range(world["width"]):
            original = world["tiles"][y][x] & 0x1FF
            tile = predicted[y][x]
            ch = chars[y][x]
            feature = feature_for_cell(chars, x, y)
            if not focus_cell(original, tile, ch, feature, edge_records):
                continue
            focus += 1
            char_counts[ch] += 1
            feature_counts[feature or "none"] += 1
            original_tile_counts[original] += 1
            if tile >= 0:
                predicted_tile_counts[tile] += 1
            status, detail = classify_cell(original, tile, chars, edge_data, edge_records, x, y)
            status_counts[status] += 1
            if status != "exact":
                mismatch_pairs[(original, tile, status)] += 1
                if len(examples[status]) < 20:
                    examples[status].append(detail)

    return {
        "map": path.name,
        "path": path.relative_to(repo_root()).as_posix(),
        "width": world["width"],
        "height": world["height"],
        "seed": seed,
        "charmapPath": charmap_path.relative_to(repo_root()).as_posix() if charmap_path else None,
        "overlayMapPath": overlay_path.relative_to(repo_root()).as_posix() if overlay_path else None,
        "focusCells": focus,
        "statusCounts": dict(status_counts),
        "charCounts": dict(char_counts),
        "featureCounts": dict(feature_counts),
        "topOriginalTiles": [{"tile": tile, "count": count} for tile, count in original_tile_counts.most_common(20)],
        "topPredictedTiles": [{"tile": tile, "count": count} for tile, count in predicted_tile_counts.most_common(20)],
        "topMismatchPairs": [
            {"original": original, "predicted": predicted_tile, "status": status, "count": count}
            for (original, predicted_tile, status), count in mismatch_pairs.most_common(30)
        ],
        "examples": examples,
    }


def default_maps() -> list[Path]:
    maps: list[Path] = []
    for path in sorted((repo_root() / "Run" / "Data" / "Amiga").glob("mapm*.map")):
        world = load_map(path)
        if world and world.get("prefix") == "jun" and world.get("sub_variant") == "sub1":
            maps.append(path)
    return maps


def write_markdown(report: dict[str, Any], path: Path) -> None:
    lines = [
        "# Jungle Sub1 Beach/River Round Trip",
        "",
        "Official jungle sub1 maps reversed to a charmap and replayed through the current sub1 beach/river/quicksand edge chooser.",
        "",
        f"- Maps: `{report['summary']['mapCount']}`",
        f"- Focus cells: `{report['summary']['focusCells']}`",
        f"- Exact matches: `{report['summary']['statusCounts'].get('exact', 0)}`",
        f"- Valid original variants not chosen: `{report['summary']['statusCounts'].get('valid_original_variant_not_chosen', 0)}`",
        f"- Valid base-water variants not chosen: `{report['summary']['statusCounts'].get('valid_original_base_water_variant_not_chosen', 0)}`",
        f"- Valid original beach water edges not chosen: `{report['summary']['statusCounts'].get('valid_original_beach_water_edge_not_chosen', 0)}`",
        f"- Original feature mismatches: `{report['summary']['statusCounts'].get('original_feature_mismatch', 0)}`",
        f"- Original not in sub1 edge table: `{report['summary']['statusCounts'].get('original_not_in_sub1_edge_table', 0)}`",
        "",
        "## Per Map",
        "",
        "| Map | Size | Focus | Exact | Valid variant | Beach water variant | Feature mismatch | Unknown edge tile | Charmap | Overlay map |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |",
    ]
    for item in report["maps"]:
        counts = item["statusCounts"]
        lines.append(
            "| {map} | {width}x{height} | {focus} | {exact} | {variant} | {skip} | {feature} | {unknown} | {charmap} | {overlay} |".format(
                map=item["map"],
                width=item["width"],
                height=item["height"],
                focus=item["focusCells"],
                exact=counts.get("exact", 0),
                variant=counts.get("valid_original_variant_not_chosen", 0),
                skip=counts.get("valid_original_beach_water_edge_not_chosen", 0),
                feature=counts.get("original_feature_mismatch", 0),
                unknown=counts.get("original_not_in_sub1_edge_table", 0),
                charmap=item.get("charmapPath") or "",
                overlay=item.get("overlayMapPath") or "",
            )
        )

    lines += [
        "",
        "## Top Issues",
        "",
    ]
    for status, count in sorted(report["summary"]["statusCounts"].items(), key=lambda kv: (-kv[1], kv[0])):
        if status == "exact":
            continue
        lines.append(f"- `{status}`: `{count}`")

    lines += [
        "",
        "## Notes",
        "",
        "- `valid_original_variant_not_chosen` usually means the smoother can emit the original shape, but deterministic selection picked another legal tile.",
        "- `valid_original_base_water_variant_not_chosen` means the original map used another legal plain-water variant from `297`/`298`/`316`/`317`.",
        "- `valid_original_beach_water_edge_not_chosen` means the original beach water-edge tile is valid for the char context, but deterministic selection picked another legal water tile.",
        "- `original_not_in_sub1_edge_table` is a TileGroups/edge-table coverage gap or a non-edge decorative/structure tile inside the focus area.",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("maps", nargs="*", help="Official jungle sub1 .map paths. Defaults to all Run/Data/Amiga mapm* sub1 jungle maps.")
    parser.add_argument("--seed", type=int, default=0, help="Seed used for deterministic smoother variant choices.")
    parser.add_argument("--out", default="Documentation/JungleSub1BeachRiverRoundTrip.json")
    parser.add_argument("--markdown", default="Documentation/JungleSub1BeachRiverRoundTrip.md")
    parser.add_argument("--charmap-dir", default="MapDumps/JungleSub1RoundTrip/charmaps")
    parser.add_argument("--overlay-dir", default="MapDumps/JungleSub1RoundTrip/maps")
    args = parser.parse_args()

    maps = [resolve_path(value) for value in args.maps] if args.maps else default_maps()
    if not maps:
        raise SystemExit("no jungle sub1 maps found")

    edge_path = repo_root() / "Run" / "Scripts" / "MapGen" / "Terrain" / "Smoothing" / "Data" / "JungleTileEdges.js"
    edge_data = load_sub1_edge_data(edge_path)
    charmap_dir = resolve_path(args.charmap_dir) if args.charmap_dir else None
    overlay_dir = resolve_path(args.overlay_dir) if args.overlay_dir else None

    map_reports = [compare_map(path, args.seed, edge_data, charmap_dir, overlay_dir) for path in maps]
    aggregate: Counter[str] = Counter()
    focus = 0
    for item in map_reports:
        focus += item["focusCells"]
        aggregate.update(item["statusCounts"])

    report = {
        "schema": 1,
        "edgeData": edge_path.relative_to(repo_root()).as_posix(),
        "summary": {
            "mapCount": len(map_reports),
            "focusCells": focus,
            "statusCounts": dict(aggregate),
        },
        "maps": map_reports,
    }

    out_path = resolve_path(args.out)
    md_path = resolve_path(args.markdown)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    write_markdown(report, md_path)

    print(f"wrote={out_path} markdown={md_path} maps={len(map_reports)} focus={focus} status={dict(aggregate)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
