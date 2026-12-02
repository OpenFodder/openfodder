"""Audit structure source data, sprite slots, and original-map usage.

This is a measurement-only companion to OriginalMapStyleAudit.py.  It keeps
the structure tile stamps and door/roof sprite offsets in durable JSON so the
future grammar generator can place structures from evidence instead of broad
terrain fill.
"""

from __future__ import annotations

import argparse
import ast
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Lib"))

from cf1_loader import load_map, repo_root  # noqa: E402
from tile_semantics import build_semantics  # noqa: E402

import TacticsAudit as tactics  # noqa: E402


REPO = repo_root()
DEFAULT_VARIANTS = ("jun_sub0", "jun_sub1", "ice_sub0")
BIOME_TO_PREFIX = {
    "Jungle": "jun",
    "Ice": "ice",
    "Desert": "des",
    "Interior": "int",
    "Moors": "mar",
    "Moon": "mar",
}
PREFIX_TO_BIOME = {value: key for key, value in BIOME_TO_PREFIX.items()}
PREFIX_TO_BIOME["jun"] = "Jungle"
SET_TO_VARIANT = {
    "Jungle/Amiga_sub0": "jun_sub0",
    "Jungle/Amiga_sub1": "jun_sub1",
    "Ice/Amiga_sub0": "ice_sub0",
}
COMPOUND_SCAN_NAMES = {"Hut", "Bunker", "Barracks", "Bridge"}
NEARBY_RADIUS_TILES = 8.0
SLOT_MATCH_RADIUS_PX = 28.0
STRUCTURE_RELEVANT_TYPES = (
    tactics.SPRITE_ROLE_GROUPS["objective_doors"]
    | tactics.SPRITE_ROLE_GROUPS["building_roofs"]
    | tactics.SPRITE_ROLE_GROUPS["civilian_doors"]
    | tactics.SPRITE_ROLE_GROUPS["callpads"]
)

BLOCK_RE = re.compile(r"Structures\.(?P<biome>\w+)\.(?P<name>\w+)\s*=\s*\{", re.MULTILINE)


def rel(path: Path) -> str:
    try:
        return path.resolve().relative_to(REPO).as_posix()
    except ValueError:
        return path.as_posix()


def r(value: float | int | None, digits: int = 3):
    if value is None:
        return None
    return round(float(value), digits)


def percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    pos = (len(ordered) - 1) * (pct / 100.0)
    low = math.floor(pos)
    high = math.ceil(pos)
    if low == high:
        return ordered[int(pos)]
    weight = pos - low
    return ordered[low] * (1.0 - weight) + ordered[high] * weight


def range_summary(values: Iterable[float | int | None], digits: int = 3) -> dict[str, Any]:
    cleaned = [float(value) for value in values if isinstance(value, (int, float)) and not isinstance(value, bool)]
    if not cleaned:
        return {
            "n": 0,
            "min": None,
            "p25": None,
            "median": None,
            "p75": None,
            "max": None,
            "mean": None,
            "targetRange": [None, None],
        }
    p25 = percentile(cleaned, 25)
    median = percentile(cleaned, 50)
    p75 = percentile(cleaned, 75)
    return {
        "n": len(cleaned),
        "min": r(min(cleaned), digits),
        "p25": r(p25, digits),
        "median": r(median, digits),
        "p75": r(p75, digits),
        "max": r(max(cleaned), digits),
        "mean": r(sum(cleaned) / len(cleaned), digits),
        "targetRange": [r(p25, digits), r(p75, digits)],
    }


def markdown_table(rows: list[list[object]]) -> str:
    if not rows:
        return ""
    out = ["| " + " | ".join(str(item) for item in rows[0]) + " |"]
    out.append("| " + " | ".join("---" for _ in rows[0]) + " |")
    for row in rows[1:]:
        out.append("| " + " | ".join(str(item) for item in row) + " |")
    return "\n".join(out)


def strip_comments(text: str, keep_line_comments: bool = False) -> str:
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    if not keep_line_comments:
        text = re.sub(r"//[^\n]*", "", text)
    return text


def find_matching(text: str, start: int, open_ch: str, close_ch: str) -> int:
    depth = 0
    for i in range(start, len(text)):
        c = text[i]
        if c == open_ch:
            depth += 1
        elif c == close_ch:
            depth -= 1
            if depth == 0:
                return i + 1
    raise ValueError(f"unmatched {open_ch}")


def extract_property_array(body: str, prop: str) -> str | None:
    match = re.search(rf"\b{re.escape(prop)}\s*:\s*\[", body)
    if not match:
        return None
    start = match.end() - 1
    end = find_matching(body, start, "[", "]")
    return body[start:end]


def extract_property_object(body: str, prop: str) -> str | None:
    match = re.search(rf"\b{re.escape(prop)}\s*:\s*\{{", body)
    if not match:
        return None
    start = match.end() - 1
    end = find_matching(body, start, "{", "}")
    return body[start:end]


def triplets_to_stamp(triplets: list[list[int]]) -> list[list[int | None]]:
    if not triplets:
        return []
    max_c = max(int(item[0]) for item in triplets)
    max_r = max(int(item[1]) for item in triplets)
    grid: list[list[int | None]] = [[None] * (max_c + 1) for _ in range(max_r + 1)]
    for col, row, tile_id in triplets:
        grid[int(row)][int(col)] = int(tile_id)
    return grid


def stamp_coords(stamp: list[list[int | None]]) -> dict[tuple[int, int], int]:
    coords: dict[tuple[int, int], int] = {}
    for y, row in enumerate(stamp):
        for x, tile_id in enumerate(row):
            if tile_id is not None:
                coords[(x, y)] = int(tile_id)
    return coords


def stamp_stats(stamp: list[list[int | None]]) -> dict[str, Any]:
    coords = stamp_coords(stamp)
    width = max((len(row) for row in stamp), default=0)
    height = len(stamp)
    return {
        "width": width,
        "height": height,
        "nonNullCells": len(coords),
        "tileIds": sorted(set(coords.values())),
    }


def stamp_signature(stamp: list[list[int | None]]) -> tuple[tuple[int, int, int], ...]:
    return tuple(sorted((x, y, tile_id) for (x, y), tile_id in stamp_coords(stamp).items()))


def flatten_stamps(stamps: list[list[list[int | None]]]) -> list[int]:
    out: set[int] = set()
    for stamp in stamps:
        out.update(stamp_coords(stamp).values())
    return sorted(out)


def parse_js_sprite_types(path: Path) -> dict[str, int]:
    text = strip_comments(path.read_text(encoding="utf-8"))
    match = re.search(r"var\s+SpriteTypes\s*=\s*\{", text)
    if not match:
        return {}
    end = find_matching(text, match.end() - 1, "{", "}")
    body = text[match.end():end - 1]
    out: dict[str, int] = {}
    for key, value in re.findall(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(-?\d+)", body):
        out[key] = int(value)
    return out


def parse_cpp_sprite_enum(path: Path) -> dict[str, int]:
    text = strip_comments(path.read_text(encoding="utf-8"))
    match = re.search(r"enum\s+eSprites\s*\{", text)
    if not match:
        return {}
    end = find_matching(text, match.end() - 1, "{", "}")
    body = text[match.end():end - 1]
    out: dict[str, int] = {}
    next_value = 0
    for raw_item in body.split(","):
        item = raw_item.strip()
        if not item or not item.startswith("eSprite_"):
            continue
        if "=" in item:
            name, value = item.split("=", 1)
            name = name.strip().removeprefix("eSprite_")
            next_value = int(value.strip(), 0)
        else:
            name = item.strip().removeprefix("eSprite_")
        out[name] = next_value
        next_value += 1
    return out


def sprite_enum_report(js_types: dict[str, int], cpp_types: dict[str, int]) -> dict[str, Any]:
    ids: dict[int, dict[str, list[str]]] = defaultdict(lambda: {"js": [], "cpp": []})
    for name, sprite_id in js_types.items():
        ids[int(sprite_id)]["js"].append(name)
    for name, sprite_id in cpp_types.items():
        ids[int(sprite_id)]["cpp"].append(name)

    mismatches = []
    for sprite_id, names in sorted(ids.items()):
        js_names = sorted(names["js"])
        cpp_names = sorted(names["cpp"])
        shared = set(js_names) & set(cpp_names)
        if js_names and cpp_names and not shared:
            mismatches.append({"id": sprite_id, "jsNames": js_names, "cppNames": cpp_names})

    relevant_ids = sorted(STRUCTURE_RELEVANT_TYPES | {13})
    relevant = []
    for sprite_id in relevant_ids:
        names = ids.get(sprite_id, {"js": [], "cpp": []})
        relevant.append({
            "id": sprite_id,
            "jsNames": sorted(names["js"]),
            "cppNames": sorted(names["cpp"]),
            "tacticsName": tactics.SPRITE_NAMES.get(sprite_id, f"type_{sprite_id}"),
        })
    return {
        "totalJsTypes": len(js_types),
        "totalCppTypes": len(cpp_types),
        "relevantStructureSprites": relevant,
        "nameMismatchesById": mismatches,
    }


def parse_js_types(body: str, js_sprite_types: dict[str, int]) -> dict[str, list[dict[str, Any]]]:
    types_text = extract_property_object(body, "Types")
    if not types_text:
        return {}
    types_body = types_text[1:-1]
    out: dict[str, list[dict[str, Any]]] = {}
    key_re = re.compile(r'(?:"(?P<dq>[^"]+)"|\'(?P<sq>[^\']+)\'|(?P<bare>[A-Za-z_][A-Za-z0-9_]*))\s*:\s*\[')
    for match in key_re.finditer(types_body):
        role = match.group("dq") or match.group("sq") or match.group("bare")
        start = match.end() - 1
        end = find_matching(types_body, start, "[", "]")
        arr_text = types_body[start:end]
        slots = []
        for x, y, sprite_name in re.findall(
            r"\[\s*(-?\d+)\s*,\s*(-?\d+)\s*,\s*SpriteTypes\.([A-Za-z_][A-Za-z0-9_]*)\s*\]",
            arr_text,
        ):
            sprite_id = js_sprite_types.get(sprite_name)
            slots.append({
                "x": int(x),
                "y": int(y),
                "spriteName": sprite_name,
                "spriteId": sprite_id,
                "tileOffset": [math.floor(int(x) / 16), math.floor(int(y) / 16)],
            })
        out[role] = slots
    return out


def parse_subvariants_allowed(body: str) -> list[str] | None:
    arr_text = extract_property_array(body, "SubVariantsAllowed")
    if not arr_text:
        return None
    return re.findall(r"['\"]([^'\"]+)['\"]", arr_text)


def parse_js_structures(src_dir: Path, js_sprite_types: dict[str, int]) -> list[dict[str, Any]]:
    structures = []
    for path in sorted(src_dir.glob("*.js")):
        text = strip_comments(path.read_text(encoding="utf-8"))
        for match in BLOCK_RE.finditer(text):
            biome = match.group("biome")
            name = match.group("name")
            body_start = match.end() - 1
            body_end = find_matching(text, body_start, "{", "}")
            body = text[body_start + 1:body_end - 1]

            stamps: list[list[list[int | None]]] = []
            struct_text = extract_property_array(body, "Struct")
            parse_warning = None
            if struct_text:
                try:
                    struct = ast.literal_eval(struct_text)
                    stamps = [triplets_to_stamp(variant) for variant in struct]
                except (ValueError, SyntaxError) as exc:
                    parse_warning = str(exc)

            recipe_keys = [
                key for key in ("SubVariants", "Variants", "Strips", "TopEdge", "Stairs", "Width", "Height")
                if re.search(rf"\b{key}\s*:", body)
            ]
            structures.append({
                "source": "js",
                "sourcePath": rel(path),
                "biome": biome,
                "prefix": BIOME_TO_PREFIX.get(biome),
                "name": name,
                "schema": "simple_struct" if stamps else "recipe_or_metadata",
                "subVariantsAllowed": parse_subvariants_allowed(body),
                "recipeKeys": recipe_keys,
                "stamps": stamps,
                "stampStats": [stamp_stats(stamp) for stamp in stamps],
                "tileIds": flatten_stamps(stamps),
                "types": parse_js_types(body, js_sprite_types),
                "parseWarning": parse_warning,
            })
    return structures


def parse_tilegroups(path: Path, variants: set[str]) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    out = []
    for set_key, groups in data.get("sets", {}).items():
        variant = SET_TO_VARIANT.get(set_key)
        if variant not in variants:
            continue
        biome = set_key.split("/", 1)[0]
        for group in groups:
            if group.get("kind") != "structure":
                continue
            stamps = group.get("stamps", [])
            normalized = [
                [[None if tile is None else int(tile) for tile in row] for row in stamp]
                for stamp in stamps
            ]
            out.append({
                "source": "tilegroups",
                "sourcePath": rel(path),
                "set": set_key,
                "variant": variant,
                "biome": biome,
                "prefix": variant.split("_", 1)[0],
                "subVariant": variant.split("_", 1)[1],
                "name": group.get("name", ""),
                "description": group.get("description", ""),
                "stampNames": group.get("stampNames", []),
                "stampRoles": group.get("stampRoles", []),
                "stampDestroyed": group.get("stampDestroyed", []),
                "stamps": normalized,
                "stampStats": [stamp_stats(stamp) for stamp in normalized],
                "tileIds": flatten_stamps(normalized),
            })
    return out


def parse_cpp_barracks(path: Path, cpp_sprite_types: dict[str, int]) -> list[dict[str, Any]]:
    text = strip_comments(path.read_text(encoding="utf-8"), keep_line_comments=True)
    marker = "mStructuresBarracksWithSoldier"
    if marker not in text:
        return []
    text = text[text.index(marker):]
    entries = []
    label_to_biome = {
        "Jungle": "Jungle",
        "Ice": "Ice",
        "Desert": "Desert",
        "Moors": "Moors",
        "Int": "Interior",
        "HID": "Interior",
        "AFX": "AFX",
    }
    entry_re = re.compile(r"//\s*(?P<label>[^\r\n]+)\s*\r?\n(?P<body>.*?)(?=\r?\n\s*//|\r?\n};)", re.DOTALL)
    triplet_re = re.compile(r"\{\s*(-?\d+)\s*,\s*(-?\d+)\s*,\s*([A-Za-z_][A-Za-z0-9_]*|-?\d+)\s*\}")
    for match in entry_re.finditer(text):
        label = match.group("label").strip()
        biome = label_to_biome.get(label, label)
        tile_triplets: list[list[int]] = []
        slots: list[dict[str, Any]] = []
        for x, y, value in triplet_re.findall(match.group("body")):
            if value.startswith("eSprite_"):
                sprite_name = value.removeprefix("eSprite_")
                slots.append({
                    "x": int(x),
                    "y": int(y),
                    "spriteName": sprite_name,
                    "spriteId": cpp_sprite_types.get(sprite_name),
                    "tileOffset": [math.floor(int(x) / 16), math.floor(int(y) / 16)],
                })
            else:
                tile_triplets.append([int(x), int(y), int(value)])
        stamp = triplets_to_stamp(tile_triplets)
        entries.append({
            "source": "cpp",
            "sourcePath": rel(path),
            "label": label,
            "biome": biome,
            "prefix": BIOME_TO_PREFIX.get(biome),
            "name": "Barracks",
            "stamps": [stamp],
            "stampStats": [stamp_stats(stamp)],
            "tileIds": flatten_stamps([stamp]),
            "types": {"soldier": slots},
        })
    return entries


def compare_stamps(left: list[list[int | None]], right: list[list[int | None]]) -> dict[str, Any]:
    left_coords = stamp_coords(left)
    right_coords = stamp_coords(right)
    if not left_coords or not right_coords:
        return {"relation": "empty", "matchingCells": 0, "offset": [0, 0], "leftCells": len(left_coords), "rightCells": len(right_coords)}

    offsets: Counter[tuple[int, int]] = Counter()
    for (lx, ly), left_tile in left_coords.items():
        for (rx, ry), right_tile in right_coords.items():
            if left_tile == right_tile:
                offsets[(rx - lx, ry - ly)] += 1

    if not offsets:
        return {"relation": "none", "matchingCells": 0, "offset": None, "leftCells": len(left_coords), "rightCells": len(right_coords)}

    best_offset, _ = offsets.most_common(1)[0]
    matched = 0
    for (lx, ly), left_tile in left_coords.items():
        if right_coords.get((lx + best_offset[0], ly + best_offset[1])) == left_tile:
            matched += 1

    if matched == len(left_coords) and matched == len(right_coords):
        relation = "exact" if best_offset == (0, 0) else "same_stamp_shifted"
    elif matched == len(left_coords):
        relation = "left_subset_of_right"
    elif matched == len(right_coords):
        relation = "right_subset_of_left"
    else:
        relation = "overlap"

    return {
        "relation": relation,
        "matchingCells": matched,
        "offset": [best_offset[0], best_offset[1]],
        "leftCells": len(left_coords),
        "rightCells": len(right_coords),
        "coverageOfLeft": r(matched / len(left_coords), 3),
        "coverageOfRight": r(matched / len(right_coords), 3),
    }


def best_stamp_comparison(left_stamps: list, right_stamps: list) -> dict[str, Any] | None:
    best = None
    for li, left in enumerate(left_stamps):
        for ri, right in enumerate(right_stamps):
            cmp = compare_stamps(left, right)
            score = (cmp.get("matchingCells") or 0, cmp.get("coverageOfLeft") or 0, cmp.get("coverageOfRight") or 0)
            if best is None or score > best["_score"]:
                best = {"leftStampIndex": li, "rightStampIndex": ri, **cmp, "_score": score}
    if best:
        best.pop("_score", None)
    return best


def definition_comparisons(
    left_defs: list[dict[str, Any]],
    right_defs: list[dict[str, Any]],
    right_name: str,
    variants: set[str],
) -> list[dict[str, Any]]:
    rows = []
    for left in left_defs:
        if not left.get("stamps") or left.get("prefix") not in {"jun", "ice"}:
            continue
        allowed = left.get("subVariantsAllowed")
        left_variants = [f"{left['prefix']}_{sub}" for sub in (allowed or ["sub0"])]
        left_variants = [variant for variant in left_variants if variant in variants]
        for variant in left_variants:
            candidates = [
                item for item in right_defs
                if item.get("variant") == variant and item.get("name") == left.get("name")
            ]
            if not candidates:
                rows.append({
                    "left": f"{left['source']}:{left['biome']}.{left['name']}",
                    "rightSource": right_name,
                    "variant": variant,
                    "relation": "missing_right_definition",
                })
                continue
            for candidate in candidates:
                cmp = best_stamp_comparison(left["stamps"], candidate["stamps"])
                rows.append({
                    "left": f"{left['source']}:{left['biome']}.{left['name']}",
                    "right": f"{candidate['source']}:{candidate.get('set', variant)}.{candidate['name']}",
                    "variant": variant,
                    **(cmp or {"relation": "no_stamps"}),
                })
    return rows


def compare_cpp_to_js(cpp_defs: list[dict[str, Any]], js_defs: list[dict[str, Any]], variants: set[str]) -> list[dict[str, Any]]:
    rows = []
    for cpp_def in cpp_defs:
        prefix = cpp_def.get("prefix")
        if not prefix:
            continue
        variant = f"{prefix}_sub0"
        if variant not in variants:
            continue
        js_def = next(
            (
                item for item in js_defs
                if item.get("biome") == cpp_def.get("biome") and item.get("name") == cpp_def.get("name") and item.get("stamps")
            ),
            None,
        )
        if not js_def:
            rows.append({
                "cpp": f"{cpp_def['biome']}.{cpp_def['name']}",
                "variant": variant,
                "relation": "missing_js_definition",
            })
            continue
        cmp = best_stamp_comparison(cpp_def["stamps"], js_def["stamps"]) or {"relation": "no_stamps"}
        tile_offset = cmp.get("offset") or [0, 0]
        slot_rows = []
        js_slots = [slot for slots in js_def.get("types", {}).values() for slot in slots]
        for slot in [slot for slots in cpp_def.get("types", {}).values() for slot in slots]:
            adjusted = [slot["x"] + tile_offset[0] * 16, slot["y"] + tile_offset[1] * 16]
            same_type = [candidate for candidate in js_slots if candidate.get("spriteId") == slot.get("spriteId")]
            if same_type:
                best = min(same_type, key=lambda candidate: abs(candidate["x"] - adjusted[0]) + abs(candidate["y"] - adjusted[1]))
                delta = [best["x"] - adjusted[0], best["y"] - adjusted[1]]
                slot_rows.append({
                    "spriteName": slot["spriteName"],
                    "cpp": [slot["x"], slot["y"]],
                    "cppAdjustedToJsOrigin": adjusted,
                    "js": [best["x"], best["y"]],
                    "deltaPixels": delta,
                })
            else:
                slot_rows.append({
                    "spriteName": slot["spriteName"],
                    "cpp": [slot["x"], slot["y"]],
                    "cppAdjustedToJsOrigin": adjusted,
                    "js": None,
                    "deltaPixels": None,
                })
        rows.append({
            "cpp": f"{cpp_def['biome']}.{cpp_def['name']}",
            "js": f"{js_def['biome']}.{js_def['name']}",
            "variant": variant,
            **cmp,
            "spriteSlotComparison": slot_rows,
        })
    return rows


def role_names_for_type(sprite_type: int) -> list[str]:
    roles = [
        role for role, types in tactics.SPRITE_ROLE_GROUPS.items()
        if int(sprite_type) in types
    ]
    return roles or ["unclassified"]


def structure_variant_for_world(world: dict) -> str:
    return f"{world['prefix']}_{world.get('sub_variant') or 'sub0'}"


def make_templates(js_defs: list[dict[str, Any]], tilegroup_defs: list[dict[str, Any]], cpp_defs: list[dict[str, Any]], variants: set[str]) -> list[dict[str, Any]]:
    templates: list[dict[str, Any]] = []
    js_signatures: dict[tuple[str, str], set[tuple[tuple[int, int, int], ...]]] = defaultdict(set)
    for item in js_defs:
        if item.get("prefix") not in {"jun", "ice"} or item.get("name") not in COMPOUND_SCAN_NAMES:
            continue
        allowed = item.get("subVariantsAllowed") or ["sub0"]
        for sub in allowed:
            variant = f"{item['prefix']}_{sub}"
            if variant not in variants:
                continue
            for stamp in item.get("stamps", []):
                js_signatures[(variant, item["name"])].add(stamp_signature(stamp))

    for item in js_defs:
        if item.get("prefix") not in {"jun", "ice"} or item.get("name") not in COMPOUND_SCAN_NAMES:
            continue
        allowed = item.get("subVariantsAllowed") or ["sub0"]
        for sub in allowed:
            variant = f"{item['prefix']}_{sub}"
            if variant not in variants:
                continue
            for index, stamp in enumerate(item.get("stamps", [])):
                stats = stamp_stats(stamp)
                templates.append({
                    "id": f"js:{variant}:{item['name']}:{index}",
                    "source": "js",
                    "variant": variant,
                    "biome": item["biome"],
                    "name": item["name"],
                    "stampIndex": index,
                    "stamp": stamp,
                    "stampStats": stats,
                    "spriteSlots": item.get("types", {}),
                    "canonicalForGenerator": True,
                    "canonicalReason": "JS simple structure carries sprite overlay slots.",
                    "scanEligible": stats["nonNullCells"] >= 3,
                })

    for item in tilegroup_defs:
        if item.get("name") not in COMPOUND_SCAN_NAMES:
            continue
        for index, stamp in enumerate(item.get("stamps", [])):
            stats = stamp_stats(stamp)
            destroyed = None
            if index < len(item.get("stampDestroyed", [])):
                destroyed = item["stampDestroyed"][index]
            role = None
            if index < len(item.get("stampRoles", [])):
                role = item["stampRoles"][index]
            signature = stamp_signature(stamp)
            exact_js_duplicate = signature in js_signatures.get((item["variant"], item["name"]), set())
            canonical = (not exact_js_duplicate) or bool(destroyed) or item["name"] == "Bridge"
            if exact_js_duplicate and not destroyed and item["name"] != "Bridge":
                canonical_reason = "Exact JS duplicate; JS is canonical because it carries sprite slots."
            elif item["name"] == "Bridge":
                canonical_reason = "TileGroups is canonical for bridge recipe/partial stamps."
            elif destroyed:
                canonical_reason = "TileGroups carries destroyed/alternate structure stamp."
            else:
                canonical_reason = "TileGroups carries non-JS structure stamp or partial."
            templates.append({
                "id": f"tilegroups:{item['variant']}:{item['name']}:{index}",
                "source": "tilegroups",
                "variant": item["variant"],
                "biome": item["biome"],
                "name": item["name"],
                "stampIndex": index,
                "stampRole": role,
                "stampDestroyed": destroyed,
                "stamp": stamp,
                "stampStats": stats,
                "spriteSlots": {},
                "canonicalForGenerator": canonical,
                "canonicalReason": canonical_reason,
                "scanEligible": stats["nonNullCells"] >= 3,
            })

    for item in cpp_defs:
        prefix = item.get("prefix")
        if prefix not in {"jun", "ice"} or item.get("name") not in COMPOUND_SCAN_NAMES:
            continue
        variant = f"{prefix}_sub0"
        if variant not in variants:
            continue
        for index, stamp in enumerate(item.get("stamps", [])):
            stats = stamp_stats(stamp)
            templates.append({
                "id": f"cpp:{variant}:{item['name']}:{index}",
                "source": "cpp",
                "variant": variant,
                "biome": item["biome"],
                "name": item["name"],
                "stampIndex": index,
                "stamp": stamp,
                "stampStats": stats,
                "spriteSlots": item.get("types", {}),
                "canonicalForGenerator": False,
                "canonicalReason": "C++ structure is a runtime cross-check; JS/TileGroups/original usage remain generator-facing.",
                "scanEligible": stats["nonNullCells"] >= 3,
            })
    return templates


def stamp_matches(grid: list[list[int]], x: int, y: int, stamp: list[list[int | None]]) -> bool:
    height = len(stamp)
    width = max((len(row) for row in stamp), default=0)
    if y + height > len(grid) or x + width > len(grid[0]):
        return False
    for sy, row in enumerate(stamp):
        for sx, tile_id in enumerate(row):
            if tile_id is None:
                continue
            if (grid[y + sy][x + sx] & 0x1FF) != int(tile_id):
                return False
    return True


def point_distance(left: tuple[float, float], right: tuple[float, float]) -> float:
    return math.sqrt(((left[0] - right[0]) ** 2) + ((left[1] - right[1]) ** 2))


def occurrence_nearby_roles(template: dict[str, Any], x: int, y: int, records: list[dict[str, Any]]) -> tuple[dict[str, int], dict[str, dict[str, Any]]]:
    stats = template["stampStats"]
    center = (x + (stats["width"] / 2.0), y + (stats["height"] / 2.0))
    counts: Counter[str] = Counter()
    nearest: dict[str, tuple[float, dict[str, Any]]] = {}
    for record in records:
        tile = tuple(record["tile"])
        dist = point_distance(center, (tile[0], tile[1]))
        if dist > NEARBY_RADIUS_TILES:
            continue
        for role in role_names_for_type(int(record["type"])):
            counts[role] += 1
            current = nearest.get(role)
            if current is None or dist < current[0]:
                nearest[role] = (dist, record)
    nearest_out = {
        role: {
            "distanceTiles": r(dist, 2),
            "sprite": {
                "type": int(record["type"]),
                "name": record["name"],
                "tile": record["tile"],
                "pixel": record["pixel"],
                "offsetTiles": [record["tile"][0] - x, record["tile"][1] - y],
            },
        }
        for role, (dist, record) in sorted(nearest.items())
    }
    return dict(sorted(counts.items())), nearest_out


def occurrence_slot_alignment(template: dict[str, Any], x: int, y: int, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    slots = [
        (role, slot)
        for role, role_slots in template.get("spriteSlots", {}).items()
        for slot in role_slots
        if slot.get("spriteId") is not None
    ]
    if not slots:
        return []
    out = []
    for role, slot in slots:
        expected = [x * 16 + int(slot["x"]), y * 16 + int(slot["y"])]
        candidates = [record for record in records if int(record["type"]) == int(slot["spriteId"])]
        if not candidates:
            out.append({
                "role": role,
                "spriteName": slot["spriteName"],
                "spriteId": slot["spriteId"],
                "expectedPixel": expected,
                "matched": False,
                "nearestDistancePixels": None,
            })
            continue
        best = min(candidates, key=lambda record: point_distance(tuple(expected), tuple(record["pixel"])))
        dist = point_distance(tuple(expected), tuple(best["pixel"]))
        out.append({
            "role": role,
            "spriteName": slot["spriteName"],
            "spriteId": slot["spriteId"],
            "expectedPixel": expected,
            "matched": dist <= SLOT_MATCH_RADIUS_PX,
            "nearestDistancePixels": r(dist, 2),
            "deltaPixels": [int(best["pixel"][0] - expected[0]), int(best["pixel"][1] - expected[1])],
            "nearestSprite": {
                "type": int(best["type"]),
                "name": best["name"],
                "tile": best["tile"],
                "pixel": best["pixel"],
            },
        })
    return out


def scan_original_usage(data_dir: Path, templates: list[dict[str, Any]], variants: set[str]) -> dict[str, Any]:
    by_variant: dict[str, dict[str, Any]] = {}
    by_template: dict[str, dict[str, Any]] = {}
    maps = []
    tile_counts_by_variant: dict[str, Counter[int]] = defaultdict(Counter)

    templates_by_variant: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for template in templates:
        if template.get("variant") in variants and template.get("scanEligible"):
            templates_by_variant[template["variant"]].append(template)

    for path in sorted(data_dir.glob("mapm*.map")):
        world = load_map(path)
        if not world:
            continue
        variant = structure_variant_for_world(world)
        if variant not in variants:
            continue
        grid = [[tile & 0x1FF for tile in row] for row in world["tiles"]]
        for row in grid:
            tile_counts_by_variant[variant].update(row)
        records = tactics.parse_spt(path.with_suffix(".spt"), world["width"], world["height"])
        map_counts: Counter[str] = Counter()
        examples = []
        for template in templates_by_variant.get(variant, []):
            stamp = template["stamp"]
            stats = template["stampStats"]
            if not stamp:
                continue
            occurrence_count = 0
            for y in range(0, world["height"] - stats["height"] + 1):
                for x in range(0, world["width"] - stats["width"] + 1):
                    if not stamp_matches(grid, x, y, stamp):
                        continue
                    occurrence_count += 1
                    map_counts[template["id"]] += 1
                    nearby_counts, nearest = occurrence_nearby_roles(template, x, y, records)
                    alignment = occurrence_slot_alignment(template, x, y, records)
                    entry = by_template.setdefault(template["id"], {
                        "template": {
                            key: template[key]
                            for key in ("id", "source", "variant", "biome", "name", "stampIndex", "stampRole", "stampDestroyed", "stampStats", "canonicalForGenerator", "canonicalReason")
                            if key in template
                        },
                        "occurrenceCount": 0,
                        "mapCount": 0,
                        "maps": Counter(),
                        "nearbyRoleCounts": Counter(),
                        "nearestRoleDistances": defaultdict(list),
                        "slotMatches": 0,
                        "slotTotal": 0,
                        "slotDistancePixels": [],
                        "examples": [],
                    })
                    entry["occurrenceCount"] += 1
                    entry["maps"][path.stem] += 1
                    entry["nearbyRoleCounts"].update(nearby_counts)
                    for role, info in nearest.items():
                        entry["nearestRoleDistances"][role].append(info["distanceTiles"])
                    for slot in alignment:
                        entry["slotTotal"] += 1
                        if slot.get("matched"):
                            entry["slotMatches"] += 1
                        if slot.get("nearestDistancePixels") is not None:
                            entry["slotDistancePixels"].append(slot["nearestDistancePixels"])
                    if len(entry["examples"]) < 8:
                        entry["examples"].append({
                            "map": path.stem,
                            "topLeft": [x, y],
                            "nearbyRoleCounts": nearby_counts,
                            "nearestRoles": nearest,
                            "slotAlignment": alignment[:6],
                        })
                    if len(examples) < 8:
                        examples.append({"templateId": template["id"], "topLeft": [x, y]})
            if occurrence_count:
                variant_entry = by_variant.setdefault(variant, {"templateCounts": Counter(), "canonicalTemplateCounts": Counter(), "mapCounts": Counter(), "canonicalMapCounts": Counter()})
                variant_entry["templateCounts"][template["id"]] += occurrence_count
                variant_entry["mapCounts"][path.stem] += occurrence_count
                if template.get("canonicalForGenerator"):
                    variant_entry["canonicalTemplateCounts"][template["id"]] += occurrence_count
                    variant_entry["canonicalMapCounts"][path.stem] += occurrence_count
        maps.append({
            "map": path.stem,
            "terrainVariant": variant,
            "templateCounts": dict(sorted(map_counts.items())),
            "examples": examples,
        })

    template_out = []
    for template_id, entry in sorted(by_template.items()):
        entry["mapCount"] = len(entry["maps"])
        nearest = {
            role: range_summary(values, 2)
            for role, values in sorted(entry["nearestRoleDistances"].items())
        }
        template_out.append({
            "template": entry["template"],
            "occurrenceCount": entry["occurrenceCount"],
            "mapCount": entry["mapCount"],
            "maps": dict(sorted(entry["maps"].items())),
            "nearbyRoleCounts": dict(entry["nearbyRoleCounts"].most_common()),
            "nearestRoleDistances": nearest,
            "slotAlignment": {
                "matched": entry["slotMatches"],
                "total": entry["slotTotal"],
                "matchFraction": r(entry["slotMatches"] / entry["slotTotal"], 3) if entry["slotTotal"] else None,
                "distancePixels": range_summary(entry["slotDistancePixels"], 2),
            },
            "examples": entry["examples"],
        })

    variant_out = {}
    for variant, entry in sorted(by_variant.items()):
        variant_out[variant] = {
            "rawTemplateOccurrences": int(sum(entry["templateCounts"].values())),
            "canonicalOccurrences": int(sum(entry["canonicalTemplateCounts"].values())),
            "templateCounts": dict(entry["templateCounts"].most_common(30)),
            "canonicalTemplateCounts": dict(entry["canonicalTemplateCounts"].most_common(30)),
            "mapCounts": dict(entry["mapCounts"].most_common()),
            "canonicalMapCounts": dict(entry["canonicalMapCounts"].most_common()),
        }

    return {
        "byVariant": variant_out,
        "byTemplate": template_out,
        "maps": maps,
        "tileCountsByVariant": {variant: dict(counter) for variant, counter in tile_counts_by_variant.items()},
    }


def tile_inventory(
    variants: set[str],
    templates: list[dict[str, Any]],
    tile_counts_by_variant: dict[str, dict[int, int]],
) -> dict[str, Any]:
    tile_sources: dict[str, dict[int, set[str]]] = defaultdict(lambda: defaultdict(set))
    for template in templates:
        variant = template.get("variant")
        if variant not in variants:
            continue
        for tile_id in template.get("stampStats", {}).get("tileIds", []):
            tile_sources[variant][int(tile_id)].add(f"{template['source']}:{template['name']}:{template['stampIndex']}")

    by_variant = {}
    for variant in sorted(variants):
        prefix, sub = variant.split("_", 1)
        semantics = build_semantics(prefix, sub)
        counts = {int(k): int(v) for k, v in tile_counts_by_variant.get(variant, {}).items()}
        rows = []
        for tile_id, sources in sorted(tile_sources.get(variant, {}).items()):
            hit = semantics.hit(tile_id)
            rows.append({
                "tileId": tile_id,
                "sources": sorted(sources),
                "originalCellCount": counts.get(tile_id, 0),
                "visualClass": semantics.visual_class(tile_id),
                "visualSource": semantics.visual_source(tile_id),
                "passabilityClass": semantics.passability_class(tile_id),
                "engineWalkable": hit.engine_walkable if hit else None,
            })
        by_variant[variant] = {
            "tileCount": len(rows),
            "unknownVisualTiles": [
                row for row in rows
                if row["visualClass"] == "other" or row["visualSource"] == "unknown"
            ],
            "tiles": rows,
        }
    return {"byVariant": by_variant}


def source_definition_summary(js_defs: list[dict[str, Any]], tilegroup_defs: list[dict[str, Any]], cpp_defs: list[dict[str, Any]], variants: set[str]) -> dict[str, Any]:
    js_scoped = [
        item for item in js_defs
        if item.get("prefix") in {"jun", "ice"}
    ]
    return {
        "jsDefinitions": len(js_scoped),
        "jsSimpleStructureDefinitions": sum(1 for item in js_scoped if item.get("schema") == "simple_struct"),
        "jsRecipeDefinitions": sum(1 for item in js_scoped if item.get("schema") != "simple_struct"),
        "tilegroupStructureDefinitions": len(tilegroup_defs),
        "cppStructureDefinitions": sum(1 for item in cpp_defs if item.get("prefix") in {"jun", "ice"}),
        "scopedVariants": sorted(variants),
        "notes": [
            "JS Hut/Bunker/Barracks carry sprite overlay slots that TileGroups intentionally does not store.",
            "Source/Structures currently exposes compiled barracks stamps/slots, so Hut and Bunker runtime placement is inferred from JS plus original map usage.",
            "TileGroups contains additional bridge/destroyed/partial structure stamps that are not represented as simple JS Struct blocks.",
        ],
    }


def build_audit(args) -> dict[str, Any]:
    variants = set(args.variants)
    js_sprite_types = parse_js_sprite_types(REPO / "Run" / "Scripts" / "Common" / "Sprites.js")
    cpp_sprite_types = parse_cpp_sprite_enum(REPO / "Source" / "Sprites.hpp")
    js_defs = parse_js_structures(REPO / "Run" / "Scripts" / "Common" / "Structures", js_sprite_types)
    tilegroup_defs = parse_tilegroups(REPO / "Run" / "Scripts" / "Tools" / "TileGroups.json", variants)
    cpp_defs = parse_cpp_barracks(REPO / "Source" / "Structures" / "Barracks.cpp", cpp_sprite_types)
    templates = make_templates(js_defs, tilegroup_defs, cpp_defs, variants)
    original_usage = scan_original_usage(args.data_dir, templates, variants)
    inventory = tile_inventory(variants, templates, original_usage["tileCountsByVariant"])

    js_tilegroup_cmp = definition_comparisons(js_defs, tilegroup_defs, "tilegroups", variants)
    cpp_js_cmp = compare_cpp_to_js(cpp_defs, js_defs, variants)

    return {
        "schema": 1,
        "scope": {
            "variants": sorted(variants),
            "maps": rel(args.data_dir),
            "sources": [
                "Run/Scripts/Common/Structures/*.js",
                "Run/Scripts/Common/Sprites.js",
                "Source/Sprites.hpp",
                "Source/Structures/Barracks.cpp",
                "Documentation/TileGroups.json",
                "Run/Data/Amiga/mapm*.map",
                "Run/Data/Amiga/mapm*.spt",
            ],
            "notes": [
                "This report is read-only and does not tune the random generator.",
                "Stamp matching treats null cells in TileGroups/JS stamps as wildcards because they are unstamped terrain holes inside the footprint.",
                f"Nearby sprite context uses a {NEARBY_RADIUS_TILES:g}-tile radius around matched structure stamps.",
            ],
        },
        "summary": {
            "sourceDefinitions": source_definition_summary(js_defs, tilegroup_defs, cpp_defs, variants),
            "spriteEnums": sprite_enum_report(js_sprite_types, cpp_sprite_types),
            "jsToTileGroups": {
                "comparisons": js_tilegroup_cmp,
                "relations": dict(Counter(row.get("relation", "unknown") for row in js_tilegroup_cmp)),
            },
            "cppToJs": {
                "comparisons": cpp_js_cmp,
                "relations": dict(Counter(row.get("relation", "unknown") for row in cpp_js_cmp)),
            },
            "originalUsage": {
                "byVariant": original_usage["byVariant"],
                "templateCount": len(original_usage["byTemplate"]),
                "mapsWithMatches": sum(1 for item in original_usage["maps"] if item["templateCounts"]),
            },
            "structureTileInventory": {
                "unknownVisualTileCount": sum(
                    len(info["unknownVisualTiles"])
                    for info in inventory["byVariant"].values()
                ),
                "byVariant": {
                    variant: {
                        "tileCount": info["tileCount"],
                        "unknownVisualTiles": info["unknownVisualTiles"],
                    }
                    for variant, info in inventory["byVariant"].items()
                },
            },
        },
        "definitions": {
            "jsStructures": js_defs,
            "tilegroupStructures": tilegroup_defs,
            "cppStructures": cpp_defs,
            "scanTemplates": [
                {
                    key: template[key]
                    for key in ("id", "source", "variant", "biome", "name", "stampIndex", "stampRole", "stampDestroyed", "stampStats", "spriteSlots", "canonicalForGenerator", "canonicalReason", "scanEligible")
                    if key in template
                }
                for template in templates
            ],
        },
        "originalUsage": {
            "byVariant": original_usage["byVariant"],
            "byTemplate": original_usage["byTemplate"],
            "maps": original_usage["maps"],
        },
        "structureTileInventory": inventory,
    }


def render_markdown(report: dict[str, Any]) -> str:
    summary = report["summary"]
    source = summary["sourceDefinitions"]
    lines = [
        "# Structure Source Audit",
        "",
        "Read-only audit of structure tile stamps, door/roof sprite slots, source definitions, and original-map usage.",
        "",
        "## Source Coverage",
        "",
    ]
    rows = [
        ["Metric", "Value"],
        ["Scoped variants", ", ".join(source["scopedVariants"])],
        ["JS definitions", source["jsDefinitions"]],
        ["JS simple structures", source["jsSimpleStructureDefinitions"]],
        ["JS recipe/metadata structures", source["jsRecipeDefinitions"]],
        ["TileGroups structure groups", source["tilegroupStructureDefinitions"]],
        ["C++ structure definitions", source["cppStructureDefinitions"]],
    ]
    lines.append(markdown_table(rows))
    lines.extend(["", "Notes:", ""])
    for note in source["notes"]:
        lines.append(f"- {note}")

    lines.extend(["", "## Structure Sprites", ""])
    sprite_rows = [["ID", "Tactics Name", "JS Name(s)", "C++ Name(s)"]]
    for item in summary["spriteEnums"]["relevantStructureSprites"]:
        sprite_rows.append([
            item["id"],
            item["tacticsName"],
            ", ".join(item["jsNames"]) or "missing",
            ", ".join(item["cppNames"]) or "missing",
        ])
    lines.append(markdown_table(sprite_rows))

    mismatches = summary["spriteEnums"].get("nameMismatchesById", [])
    if mismatches:
        lines.extend(["", "Sprite enum aliases/name mismatches to keep in mind:", ""])
        for item in mismatches[:12]:
            lines.append(f"- `{item['id']}`: JS `{', '.join(item['jsNames'])}` vs C++ `{', '.join(item['cppNames'])}`")

    lines.extend(["", "## Definition Comparisons", ""])
    rel_rows = [["Comparison", "Relation", "Count"]]
    for relation, count in sorted(summary["jsToTileGroups"]["relations"].items()):
        rel_rows.append(["JS to TileGroups", relation, count])
    for relation, count in sorted(summary["cppToJs"]["relations"].items()):
        rel_rows.append(["C++ to JS", relation, count])
    lines.append(markdown_table(rel_rows))

    cpp_rows = [["Variant", "Definition", "Relation", "Offset", "Sprite Delta"]]
    for item in summary["cppToJs"]["comparisons"]:
        deltas = []
        for slot in item.get("spriteSlotComparison", []):
            deltas.append(f"{slot['spriteName']} {slot.get('deltaPixels')}")
        cpp_rows.append([
            item.get("variant"),
            item.get("cpp"),
            item.get("relation"),
            item.get("offset"),
            "; ".join(deltas) or "n/a",
        ])
    if len(cpp_rows) > 1:
        lines.extend(["", "C++ barracks alignment:", "", markdown_table(cpp_rows)])

    lines.extend(["", "## Original Usage", ""])
    usage_rows = [["Variant", "Canonical Matches", "Raw Source Matches", "Top Canonical Template Counts"]]
    for variant, info in summary["originalUsage"]["byVariant"].items():
        top = ", ".join(f"{key}={value}" for key, value in list(info.get("canonicalTemplateCounts", {}).items())[:5])
        usage_rows.append([variant, info.get("canonicalOccurrences", 0), info.get("rawTemplateOccurrences", 0), top or "none"])
    lines.append(markdown_table(usage_rows))

    template_rows = [["Template", "Canonical", "Matches", "Maps", "Nearby Roles", "Slot Match"]]
    for item in report["originalUsage"]["byTemplate"][:30]:
        template = item["template"]
        nearby = ", ".join(f"{key}={value}" for key, value in list(item.get("nearbyRoleCounts", {}).items())[:5])
        slot = item.get("slotAlignment", {})
        slot_text = "n/a" if slot.get("total", 0) == 0 else f"{slot.get('matched')}/{slot.get('total')} ({slot.get('matchFraction')})"
        template_rows.append([
            template["id"],
            template.get("canonicalForGenerator", False),
            item["occurrenceCount"],
            item["mapCount"],
            nearby or "none",
            slot_text,
        ])
    if len(template_rows) > 1:
        lines.extend(["", "Top matched templates:", "", markdown_table(template_rows)])

    lines.extend(["", "## Structure Tile Inventory", ""])
    inv_rows = [["Variant", "Structure Tiles", "Unknown Visual Tiles"]]
    for variant, info in summary["structureTileInventory"]["byVariant"].items():
        unknown = ", ".join(str(row["tileId"]) for row in info.get("unknownVisualTiles", [])[:20])
        inv_rows.append([variant, info["tileCount"], unknown or "none"])
    lines.append(markdown_table(inv_rows))

    lines.extend(["", "## Generator Implications", ""])
    lines.append("- Structure placement needs both tile footprints and sprite slots; TileGroups alone is not enough because it does not carry door/roof overlays.")
    lines.append("- C++ barracks data is a useful runtime cross-check, but original-map usage remains the source for compound frequency and nearby tactical offsets.")
    lines.append("- Hut, bunker, bridge, destroyed/partial stamps, and any sub1 jungle structure behavior must be learned from JS/TileGroups plus original map usage.")
    lines.append("")
    return "\n".join(lines)


def write_outputs(report: dict[str, Any], out_path: Path, markdown_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    markdown_path.write_text(render_markdown(report), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", type=Path, default=REPO / "Run" / "Data" / "Amiga")
    parser.add_argument("--variants", nargs="+", default=list(DEFAULT_VARIANTS))
    parser.add_argument("--out", type=Path, default=REPO / "Documentation" / "StructureSourceAudit.json")
    parser.add_argument("--markdown", type=Path, default=REPO / "Documentation" / "StructureSourceAudit.md")
    args = parser.parse_args()

    report = build_audit(args)
    write_outputs(report, args.out, args.markdown)
    print(f"wrote {args.out}")
    print(f"wrote {args.markdown}")
    print(
        "matches="
        f"{sum(info.get('canonicalOccurrences', 0) for info in report['summary']['originalUsage']['byVariant'].values())} "
        "canonical "
        f"raw={sum(info.get('rawTemplateOccurrences', 0) for info in report['summary']['originalUsage']['byVariant'].values())} "
        f"templates={report['summary']['originalUsage']['templateCount']} "
        f"unknownStructureTiles={report['summary']['structureTileInventory']['unknownVisualTileCount']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
