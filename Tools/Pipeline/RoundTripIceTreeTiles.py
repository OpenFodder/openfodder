"""Round-trip original ice tree chars through the current tree tile mapper.

This is a read-only diagnostic for the ice tree renderer:

    original .map -> broad charmap -> current tree tile mapper -> tile diff

It reports two kinds of mismatch:

* exact mismatches: deterministic replay picked a different tile. These are
  useful, but expected to be noisy because shipped maps were hand-authored and
  the generator makes seeded variant choices.
* unsupported mismatches: the original tile is not in the set of tiles the
  current mapper can emit for that cell after the same stack/polish phase. These
  are the actionable defects.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Lib"))
from cf1_loader import load_map, repo_root  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from MapToCharMap import load_tile_primaries, tile_to_char  # noqa: E402


TREE_CHARS = {"T", "L", "M", "R"}
EDGE_OFFSETS = [(-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1)]
TRUNK_ARTIFACTS = {190, 191, 192, 210, 211, 212, 213, 214, 233, 234}
ICE_TREE_CANOPY_PROFILE_TILES = {
    152, 153, 154, 155,
    170, 171, 172, 173, 174, 175,
    193, 194, 195, 196, 197, 198, 199,
    215, 216, 217, 218, 219,
    230, 231, 232, 235, 236, 237, 238, 239,
    251, 360, 380,
}
ICE_TREE_MIDDLE_BASE_TILES = {190, 191, 192, 210, 211, 212, 213, 214, 233, 234}
TREE_STYLE_FAMILIES: dict[str, dict[str, Any]] = {
    "retail_run_phase_x": {
        "id": "retail_run_phase_x",
        "stackAxis": "x",
        "middleCycle": [0, 1, 2],
        "canopyCycle": [230, 231, 232, 170, 171, 172, 152, 153],
        "phaseSalt": 7101,
    },
    "retail_sparse_hash": {
        "id": "retail_sparse_hash",
        "stackAxis": "hash",
        "middleCycle": [0, 1, 2],
        "canopyCycle": [230, 231, 232, 170, 171, 172, 152, 153],
        "phaseSalt": 7109,
    },
}

LOWER_CURVE_EXACT = {
    ".TT.T..T|1100": [233],
    "TTT.T..T|1100": [233],
    ".TT.T...|1100": [233],
    "TT.T.T..|1001": [234],
    "TT.T....|1001": [234],
    "TTTT.T..|1001": [234],
}


def resolve_path(value: str | Path) -> Path:
    path = Path(value)
    if path.is_absolute():
        return path
    return repo_root() / path


def js_int32(value: int) -> int:
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value & 0x80000000 else value


def pick_hash(seed: int, x: int, y: int, salt: int) -> int:
    # Mirrors Ice.js PickListItem, including JS signed-32 overflow before >>> 0.
    value = js_int32(js_int32(seed ^ js_int32(x * 73856093)) ^ js_int32(y * 19349663))
    value = js_int32(value ^ js_int32(salt * 83492791))
    return value & 0xFFFFFFFF


def pick_list(seed: int, values: list[Any], x: int, y: int, salt: int) -> Any:
    if not values:
        return None
    return values[pick_hash(seed, x, y, salt) % len(values)]


def load_runtime(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    match = re.search(r"Terrain\.Ice\.Sub0\.TreeRuntime\s*=\s*(\{.*?\});", text, re.S)
    if not match:
        raise RuntimeError(f"could not find TreeRuntime assignment in {path}")
    return json.loads(match.group(1))


def charmap_from_world(world: dict[str, Any], primaries: dict[int, str]) -> list[list[str]]:
    chars: list[list[str]] = []
    for y in range(world["height"]):
        row: list[str] = []
        for x in range(world["width"]):
            row.append(tile_to_char(world["tiles"][y][x] & 0x1FF, primaries))
        chars.append(row)
    return chars


def char_at(chars: list[list[str]], x: int, y: int) -> str:
    if 0 <= y < len(chars) and 0 <= x < len(chars[y]):
        return chars[y][x]
    return "#"


def is_tree(chars: list[list[str]], x: int, y: int) -> bool:
    if not chars:
        return False
    height = len(chars)
    width = len(chars[0])
    if x < 0:
        x = 0
    elif x >= width:
        x = width - 1
    if y < 0:
        y = 0
    elif y >= height:
        y = height - 1
    return chars[y][x] in TREE_CHARS


def analyze_tree_style_topology(chars: list[list[str]]) -> dict[str, int]:
    height = len(chars)
    width = len(chars[0]) if height else 0
    metrics = {
        "treeCells": 0,
        "denseCells": 0,
        "explicitMiddle": 0,
        "explicitLeft": 0,
        "explicitRight": 0,
        "bottomRuns": 0,
        "longBottomRuns": 0,
        "longestRunX": 0,
        "longestRunY": 0,
    }

    def is_raw_tree(x: int, y: int) -> bool:
        return 0 <= x < width and 0 <= y < height and chars[y][x] in TREE_CHARS

    for y in range(height):
        x = 0
        while x < width:
            if not is_raw_tree(x, y):
                x += 1
                continue
            start = x
            while x < width and is_raw_tree(x, y):
                value = chars[y][x]
                metrics["treeCells"] += 1
                if value == "M":
                    metrics["explicitMiddle"] += 1
                elif value == "L":
                    metrics["explicitLeft"] += 1
                elif value == "R":
                    metrics["explicitRight"] += 1
                if (
                    is_raw_tree(x - 1, y)
                    and is_raw_tree(x + 1, y)
                    and is_raw_tree(x, y - 1)
                    and is_raw_tree(x, y + 1)
                ):
                    metrics["denseCells"] += 1
                x += 1
            length = x - start
            metrics["longestRunX"] = max(metrics["longestRunX"], length)
            if any(not is_raw_tree(xx, y + 1) for xx in range(start, x)):
                metrics["bottomRuns"] += 1
                if length >= 3:
                    metrics["longBottomRuns"] += 1

    for x in range(width):
        run = 0
        for y in range(height):
            if is_raw_tree(x, y):
                run += 1
                metrics["longestRunY"] = max(metrics["longestRunY"], run)
            else:
                run = 0

    return metrics


def select_tree_style(chars: list[list[str]], requested: str = "auto") -> dict[str, Any]:
    metrics = analyze_tree_style_topology(chars)
    scores = {
        "retail_run_phase_x": metrics["longBottomRuns"] * 12
        + metrics["longestRunX"] * 2
        + metrics["explicitMiddle"] * 3
        + metrics["denseCells"] // 20,
        "retail_sparse_hash": 10 + max(0, 8 - metrics["longestRunX"]),
    }
    selected = "retail_run_phase_x"
    if requested != "auto" and requested in TREE_STYLE_FAMILIES:
        selected = requested
    elif metrics["treeCells"]:
        selected = (
            "retail_run_phase_x"
            if scores["retail_run_phase_x"] >= scores["retail_sparse_hash"]
            else "retail_sparse_hash"
        )

    style = dict(TREE_STYLE_FAMILIES[selected])
    style["requested"] = requested
    style["scores"] = scores
    style["metrics"] = metrics
    return style


def run_start_x(chars: list[list[str]], x: int, y: int) -> int:
    start = x
    while start > 0 and is_tree(chars, start - 1, y):
        start -= 1
    return start


def run_phase_index(chars: list[list[str]], seed: int, style: dict[str, Any], x: int, y: int, modulo: int) -> int:
    if not modulo:
        return 0
    if not style or style.get("stackAxis") == "hash":
        return pick_hash(seed, x, y, 4101) % modulo
    start = run_start_x(chars, x, y)
    phase = pick_hash(seed, start, y, int(style.get("phaseSalt", 7101))) % modulo
    return (x - start + phase) % modulo


def stack_cycle_index(chars: list[list[str]], seed: int, style: dict[str, Any], x: int, y: int, modulo: int) -> int:
    if not modulo:
        return 0
    raw = run_phase_index(chars, seed, style, x, y, modulo)
    cycle = style.get("middleCycle") if style else None
    if cycle:
        return int(cycle[raw % len(cycle)]) % modulo
    return raw


def pick_tree_stack_styled(
    chars: list[list[str]],
    runtime: dict[str, Any],
    seed: int,
    style: dict[str, Any],
    kind: str,
    x: int,
    y: int,
) -> list[int]:
    stacks = runtime.get("stacks", {})
    values = stacks.get(kind) or stacks.get("middle", [])
    if not values:
        return []
    if kind == "middle":
        return flatten_stack(values[stack_cycle_index(chars, seed, style, x, y, len(values))])
    return flatten_stack(pick_list(seed, values, x, y, 4102))


def pick_tree_candidate_styled(
    chars: list[list[str]],
    seed: int,
    style: dict[str, Any],
    candidates: list[int],
    x: int,
    y: int,
    salt: int,
    sh: str,
    ck: str,
) -> int:
    if (
        style
        and style.get("stackAxis") != "hash"
        and sh == "TTTTTTTT"
        and ck == "1111"
        and style.get("canopyCycle")
    ):
        allowed = set(candidates)
        usable = [int(tile) for tile in style["canopyCycle"] if int(tile) in allowed]
        if len(usable) >= 3:
            return usable[run_phase_index(chars, seed, style, x, y, len(usable))]
    return pick_list(seed, candidates, x, y, salt)


def shape_key(chars: list[list[str]], x: int, y: int) -> str:
    return "".join("T" if is_tree(chars, x + dx, y + dy) else "." for dx, dy in EDGE_OFFSETS)


def connect_key(chars: list[list[str]], x: int, y: int) -> str:
    return (
        ("1" if is_tree(chars, x, y - 1) else "0")
        + ("1" if is_tree(chars, x + 1, y) else "0")
        + ("1" if is_tree(chars, x, y + 1) else "0")
        + ("1" if is_tree(chars, x - 1, y) else "0")
    )


def edge_suffix(width: int, height: int, x: int, y: int) -> str:
    x_part = "L" if x == 0 else ("R" if x == width - 1 else "I")
    y_part = "B" if y == height - 1 else "N"
    return f"|{x_part}|{y_part}"


def bottom_edge_key(chars: list[list[str]], width: int, height: int, x: int, y: int) -> str:
    return shape_key(chars, x, y) + edge_suffix(width, height, x, y)


def middle_pair_key(chars: list[list[str]], width: int, height: int, x: int, y: int) -> str:
    return shape_key(chars, x, y - 1) + "/" + shape_key(chars, x, y) + edge_suffix(width, height, x, y)


def explicit_kind(ch: str) -> str:
    return {"M": "middle", "L": "leftedge", "R": "rightedge"}.get(ch, "")


def kind_char(kind: str) -> str:
    return {"middle": "M", "leftedge": "L", "rightedge": "R"}.get(kind, "")


def flatten_stack(stack: Any) -> list[int]:
    out: list[int] = []
    for row in stack:
        if isinstance(row, list):
            out.append(int(row[0]))
        else:
            out.append(int(row))
    return out


def stack_height(runtime: dict[str, Any], kind: str) -> int:
    stacks = runtime.get("stacks", {}).get(kind) or []
    return max((len(flatten_stack(stack)) for stack in stacks), default=0)


def stack_fits(chars: list[list[str]], runtime: dict[str, Any], x: int, y: int, kind: str) -> bool:
    length = stack_height(runtime, kind)
    if length <= 0:
        return False
    top = y - length + 1
    if top < 0:
        return False
    return all(is_tree(chars, x, yy) for yy in range(top, y + 1))


def bottom_kind_for_key(runtime: dict[str, Any], key: str, table_name: str) -> str:
    table = runtime.get(table_name, {})
    for kind in ("leftedge", "rightedge", "middle"):
        if key in set(table.get(kind, [])):
            return kind
    return ""


def tree_bottom_kind(runtime: dict[str, Any], chars: list[list[str]], width: int, height: int, x: int, y: int) -> str:
    edge_kind = bottom_kind_for_key(runtime, bottom_edge_key(chars, width, height, x, y), "bottomEdgeKeys")
    if edge_kind:
        return edge_kind
    edge_keys = runtime.get("bottomEdgeKeys", {})
    if edge_keys.get("leftedge") or edge_keys.get("rightedge") or edge_keys.get("middle"):
        return ""
    return bottom_kind_for_key(runtime, shape_key(chars, x, y), "bottomKeys")


def mark_authored_bottom_roles(chars: list[list[str]], runtime: dict[str, Any]) -> int:
    height = len(chars)
    width = len(chars[0]) if height else 0
    pending: list[tuple[int, int, str]] = []

    for y in range(1, height - 1):
        for x in range(1, width - 1):
            if not is_tree(chars, x, y) or is_tree(chars, x, y + 1):
                continue
            current = char_at(chars, x, y)
            kind = explicit_kind(current) or tree_bottom_kind(runtime, chars, width, height, x, y)
            role = kind_char(kind)
            if not role or not stack_fits(chars, runtime, x, y, kind):
                continue
            pending.append((x, y, role))

    changed = 0
    for x, y, role in pending:
        if chars[y][x] != role:
            chars[y][x] = role
            changed += 1
    return changed


def normalize_bottom_role_runs(chars: list[list[str]], runtime: dict[str, Any]) -> int:
    height = len(chars)
    width = len(chars[0]) if height else 0
    pending: list[tuple[int, int, str]] = []

    def desired_role(x: int, y: int, index: int, length: int) -> str:
        if length <= 1:
            west = is_tree(chars, x - 1, y)
            east = is_tree(chars, x + 1, y)
            if east and not west:
                return "L"
            if west and not east:
                return "R"
            return "M"
        if index == 0:
            return "L"
        if index == length - 1:
            return "R"
        return "M"

    for y in range(1, height - 1):
        x = 1
        while x < width - 1:
            if not is_tree(chars, x, y) or is_tree(chars, x, y + 1):
                x += 1
                continue
            start = x
            while x < width - 1 and is_tree(chars, x, y) and not is_tree(chars, x, y + 1):
                x += 1
            end = x - 1
            length = end - start + 1
            for bx in range(start, end + 1):
                role = desired_role(bx, y, bx - start, length)
                kind = explicit_kind(role)
                if not stack_fits(chars, runtime, bx, y, kind):
                    role = "T"
                pending.append((bx, y, role))

    for y in range(1, height - 1):
        for x in range(1, width - 1):
            if explicit_kind(char_at(chars, x, y)) and is_tree(chars, x, y + 1):
                pending.append((x, y, "T"))

    changed = 0
    for x, y, role in pending:
        if chars[y][x] != role:
            chars[y][x] = role
            changed += 1
    return changed


def seed_authored_roles_from_tiles(chars: list[list[str]], world: dict[str, Any]) -> int:
    """Restore explicit stack-base roles lost by broad tile-to-char conversion."""
    changed = 0
    height = world["height"]
    width = world["width"]
    tiles = world["tiles"]
    role_by_base = {
        210: "M",
        211: "M",
        212: "M",
        233: "L",
        234: "R",
    }

    for y in range(height):
        for x in range(width):
            tile = tiles[y][x] & 0x1FF
            role = role_by_base.get(tile)
            if not role:
                continue
            if chars[y][x] != role:
                chars[y][x] = role
                changed += 1

    return changed


def candidates_for_key(runtime: dict[str, Any], key: str) -> list[int]:
    candidates = runtime.get("candidates", {})
    if candidates.get(key):
        return [int(v) for v in candidates[key]]
    if key == "0000" and runtime.get("fallback", {}).get("single"):
        return [int(v) for v in runtime["fallback"]["single"]]

    best: list[int] | None = None
    best_score = 999
    for candidate_key, values in candidates.items():
        if not values:
            continue
        score = 0
        for i in range(4):
            if candidate_key[i] != key[i]:
                score += 2 if candidate_key[i] == "1" else 1
        if score < best_score:
            best_score = score
            best = [int(v) for v in values]
    if best:
        return best
    return [int(v) for v in runtime.get("fallback", {}).get("fill", [230])]


def candidates_for_shape(runtime: dict[str, Any], sh: str, ck: str) -> list[int] | None:
    exact = LOWER_CURVE_EXACT.get(f"{sh}|{ck}")
    if exact:
        return exact

    if sh == ".TTTTTT.":
        return [231]
    if sh == "....TTTT":
        return [196, 195, 173, 197]
    if sh == "....T.TT":
        return [215, 173, 154, 235, 195, 196, 198]
    if sh == "...T.TTT":
        return [218, 219, 174]
    if sh == "...T.TT.":
        return [216, 174, 236, 218, 230, 199, 219]
    if sh == "..T.T.TT":
        return [215, 195]
    if sh == "..T.TTTT":
        return [195, 173, 215, 196]
    if sh == ".TT.T.TT":
        return [154, 235, 237, 380, 251, 231, 230, 232, 170, 172, 171, 215, 173]
    if sh == ".TT.TTTT":
        return [235, 154, 196, 237, 195]
    if sh == ".TTTTTTT":
        return [230, 170, 231, 171, 235, 152, 172, 232, 153, 197]
    if sh == "T..T.TT.":
        return [216, 219, 218, 196, 174, 236]
    if sh == "T..TTTTT":
        return [217, 219, 218, 196, 198]
    if sh == "TTTTT.TT":
        return [193, 155, 251, 231]
    if sh == "TTTTT...":
        return [230, 231, 232, 171, 152, 210, 211, 212, 233, 234]
    if sh == "TTTTTTT.":
        return [194, 175, 239, 214, 211, 199]
    if sh == "TT.T.TT.":
        return [236, 199, 360, 239, 216, 238, 194, 175, 174, 230]
    if sh == "TT.T.TTT":
        return [236, 199, 360, 218]
    if sh == "TT.TTTTT":
        return [230, 231, 170, 171, 232, 152, 236, 193, 199, 219]
    if sh == "TTT.T.TT":
        return [155, 193, 154, 380, 235, 251, 215]
    if sh == "TTT.TTTT":
        return [235, 230, 215]
    if sh == "TTTT.TTT":
        return [175, 239, 218]
    if sh == "T.TTTTT.":
        return [197, 198, 217, 216]
    if sh == "...TTTTT":
        return [230, 198, 217, 170, 197, 231, 171, 172, 196, 232, 218, 152, 174, 195, 215, 219]
    if sh == ".TTT.TTT":
        return [175, 194, 199, 236, 238, 239, 360, 218]

    shape_candidates = runtime.get("shapeCandidates", {})
    values = shape_candidates.get(sh)
    if not values:
        return None
    out = [int(v) for v in values]

    return out


def possible_stack_tiles(runtime: dict[str, Any], kind: str, offset: int) -> list[int]:
    out: list[int] = []
    for stack in runtime.get("stacks", {}).get(kind, []):
        flat = flatten_stack(stack)
        if 0 <= offset < len(flat):
            out.append(flat[offset])
    return sorted(set(out))


def is_middle_pair_base(tiles: list[list[int]], x: int, y: int) -> bool:
    top = tiles[y - 1][x] if y > 0 else 0
    base = tiles[y][x]
    return top in {190, 191, 192} and base in {210, 211, 212}


def set_prediction(
    predicted: list[list[int]],
    possible: list[list[set[int]]],
    phase: list[list[str]],
    x: int,
    y: int,
    tile: int,
    values: list[int] | set[int],
    name: str,
) -> None:
    if 0 <= y < len(predicted) and 0 <= x < len(predicted[y]):
        predicted[y][x] = int(tile)
        possible[y][x] = {int(v) for v in values}
        phase[y][x] = name


def run_top(chars: list[list[str]], x: int, y: int) -> int:
    top = y
    while top > 0 and is_tree(chars, x, top - 1):
        top -= 1
    return top


def filler_candidates(chars: list[list[str]], runtime: dict[str, Any], role: str, x: int, y: int) -> list[int]:
    sh = shape_key(chars, x, y)
    ck = connect_key(chars, x, y)
    if role == "leftedge":
        if sh in {".TT.T.TT", "TTT.T.TT"}:
            return [154]
        return [230, 231, 170, 172, 193]
    if role == "rightedge":
        if sh in {"TT.T.TT.", "TTTT.TT."}:
            return [199]
        return [230, 231, 171, 172, 194]
    if ck == "1111":
        return [230, 231, 170, 171, 172, 232]
    return [230, 231, 170, 172]


def polish_tree_tile_pairs(
    chars: list[list[str]],
    predicted: list[list[int]],
    possible: list[list[set[int]]],
    phase: list[list[str]],
    seed: int,
) -> None:
    height = len(chars)
    width = len(chars[0]) if height else 0
    left_above = {154, 155, 173, 193, 195, 235, 237, 251, 380}
    right_above = {174, 194, 196, 199, 236, 238, 239}
    upper_right_cap_above_214 = {199, 216, 238, 239}

    def exact_allows(x: int, y: int, tile: int) -> bool:
        return tile in LOWER_CURVE_EXACT.get(f"{shape_key(chars, x, y)}|{connect_key(chars, x, y)}", [])

    def right_pair_candidates(x: int, y: int, fallback: int) -> list[int]:
        sh = shape_key(chars, x, y)
        if sh == "TT.T.TT.":
            return [236, 194, 174, 175, 199, 238, 239, fallback]
        if sh == "TTTTTTT.":
            return [194, 175, fallback]
        if sh == "TTTT.TT.":
            return [236, 194, 174, 175, 199, 239, 360, fallback]
        return [fallback]

    def set_right_pair_tile(x: int, y: int, fallback: int, salt: int) -> None:
        candidates = right_pair_candidates(x, y, fallback)
        tile = pick_list(seed, candidates, x, y, salt)
        set_prediction(predicted, possible, phase, x, y, tile, candidates, "polish_pair_right")

    for y in range(height):
        for x in range(width):
            if not is_tree(chars, x, y):
                continue
            tile = predicted[y][x]
            below = predicted[y + 1][x] if y + 1 < height else 0

            if below == 213 and tile not in left_above and not exact_allows(x, y, tile):
                set_prediction(predicted, possible, phase, x, y, 193, [193], "polish_pair_left")
                continue
            if below == 214 and tile == 239:
                if y > 0 and predicted[y - 1][x] == 360:
                    set_prediction(predicted, possible, phase, x, y - 1, 199, [199], "polish_pair_right_cap")
                set_right_pair_tile(x, y, 236, 6151)
                continue
            if below == 214 and tile == 199 and y > 0 and predicted[y - 1][x] == 218:
                set_prediction(predicted, possible, phase, x, y - 1, 216, [216], "polish_pair_right_cap")
                set_right_pair_tile(x, y, 236, 6152)
                continue
            if below == 214 and y > 0 and predicted[y - 1][x] in upper_right_cap_above_214 and tile != 236 and not exact_allows(x, y, tile):
                set_right_pair_tile(x, y, 236, 6153)
                continue
            if below == 214 and tile not in right_above and not exact_allows(x, y, tile):
                if shape_key(chars, x, y) == "TT.T.TT.":
                    set_right_pair_tile(x, y, 236, 6154)
                    continue
                set_prediction(predicted, possible, phase, x, y, 194, [194], "polish_pair_right")
                continue
            if (
                tile == 153
                and y > 0
                and y + 1 < height
                and x > 0
                and x + 1 < width
                and predicted[y - 1][x] == 152
                and predicted[y + 1][x] == 232
                and predicted[y][x - 1] == 230
                and predicted[y][x + 1] == 170
            ):
                set_prediction(predicted, possible, phase, x, y, 231, [231], "polish_pair_interior")


def polish_explicit_columns(
    chars: list[list[str]],
    runtime: dict[str, Any],
    predicted: list[list[int]],
    possible: list[list[set[int]]],
    phase: list[list[str]],
    explicit_middle_stack: list[list[bool]],
    seed: int,
    style: dict[str, Any],
) -> None:
    height = len(chars)
    width = len(chars[0]) if height else 0

    def set_filler(x: int, y: int, role: str) -> None:
        candidates = filler_candidates(chars, runtime, role, x, y)
        tile = pick_list(seed, candidates, x, y, {"leftedge": 6121, "rightedge": 6122}.get(role, 6124))
        set_prediction(predicted, possible, phase, x, y, tile, candidates, "polish_explicit_filler")

    def can_preserve_canopy_tile(x: int, y: int) -> bool:
        if y < 0 or y >= height or x < 0 or x >= width:
            return False
        tile = predicted[y][x]
        if tile in TRUNK_ARTIFACTS:
            return False
        sh = shape_key(chars, x, y)
        ck = connect_key(chars, x, y)
        candidates = candidates_for_shape(runtime, sh, ck) or candidates_for_key(runtime, ck)
        return tile in candidates

    def explicit_upper_candidates(x: int, y: int, role: str, fallback: int) -> list[int]:
        sh = shape_key(chars, x, y)
        if role == "leftedge":
            if sh == "..T.T.TT":
                return [195, 173, fallback]
            if sh == "....T.TT":
                return [195, 173, fallback]
            if sh == ".TT.T.TT":
                return [173, 195, fallback]
        elif role == "rightedge":
            if sh == "TT.T.TT.":
                return [194, 174, 175, 199, fallback]
            if sh == "T..T.TT.":
                return [219, fallback]
            if sh in {"...T.TT.", "...T.TTT", "T.TTTTT."}:
                return [174, fallback]
        return [fallback]

    def should_polish_preserved_upper(x: int, y: int, role: str, fallback: int) -> bool:
        sh = shape_key(chars, x, y)
        return (role == "leftedge" and fallback == 213 and sh == ".TT.T.TT") or (
            role == "rightedge" and fallback == 214 and sh == "TT.T.TT."
        )

    def set_explicit_upper_tile(x: int, y: int, role: str, fallback: int, salt: int, name: str) -> None:
        candidates = explicit_upper_candidates(x, y, role, fallback)
        tile = pick_list(seed, candidates, x, y, salt)
        set_prediction(predicted, possible, phase, x, y, tile, candidates, name)

    for y in range(height):
        for x in range(width):
            role = explicit_kind(char_at(chars, x, y))
            if not role:
                continue
            top = run_top(chars, x, y)
            depth = y - top + 1
            if role == "leftedge":
                if explicit_middle_stack[y][x]:
                    continue
                set_prediction(predicted, possible, phase, x, y, 233, [233], "polish_explicit_left")
                if (
                    depth >= 2
                    and shape_key(chars, x, y - 1) != "TTTTTTTT"
                    and (
                        not can_preserve_canopy_tile(x, y - 1)
                        or should_polish_preserved_upper(x, y - 1, role, 213)
                    )
                ):
                    set_explicit_upper_tile(x, y - 1, role, 213, 6131, "polish_explicit_left")
                if depth >= 3 and shape_key(chars, x, y - 2) != "TTTTTTTT" and not can_preserve_canopy_tile(x, y - 2):
                    set_explicit_upper_tile(x, y - 2, role, 235, 6132, "polish_explicit_left")
                if depth >= 4:
                    if not can_preserve_canopy_tile(x, y - 3):
                        if shape_key(chars, x, y - 3) == "TTTTTTTT":
                            set_filler(x, y - 3, role)
                        else:
                            set_explicit_upper_tile(x, y - 3, role, 154, 6133, "polish_explicit_left")
            elif role == "rightedge":
                if explicit_middle_stack[y][x]:
                    continue
                set_prediction(predicted, possible, phase, x, y, 234, [234], "polish_explicit_right")
                if (
                    depth >= 2
                    and shape_key(chars, x, y - 1) != "TTTTTTTT"
                    and (
                        not can_preserve_canopy_tile(x, y - 1)
                        or should_polish_preserved_upper(x, y - 1, role, 214)
                    )
                ):
                    set_explicit_upper_tile(x, y - 1, role, 214, 6141, "polish_explicit_right")
                if depth >= 3:
                    if shape_key(chars, x, y - 2) != "TTTTTTTT" and not can_preserve_canopy_tile(x, y - 2):
                        set_explicit_upper_tile(x, y - 2, role, 236, 6142, "polish_explicit_right")
                if depth >= 4:
                    if not can_preserve_canopy_tile(x, y - 3):
                        if shape_key(chars, x, y - 3) == "TTTTTTTT":
                            set_filler(x, y - 3, role)
                        else:
                            set_explicit_upper_tile(x, y - 3, role, 199, 6143, "polish_explicit_right")
            elif role == "middle":
                base = predicted[y][x]
                top_tile = predicted[y - 1][x] if y > 0 else 0
                index = stack_cycle_index(chars, seed, style, x, y, 3)
                if (top_tile == 191 and base == 211) or base == 211:
                    index = 1
                elif (top_tile == 192 and base == 212) or base == 212:
                    index = 2
                tops = [190, 191, 192]
                bases = [210, 211, 212]
                set_prediction(predicted, possible, phase, x, y, bases[index], bases, "polish_explicit_middle")
                if depth >= 2:
                    set_prediction(predicted, possible, phase, x, y - 1, tops[index], tops, "polish_explicit_middle")

            reserved_top = y - (2 if role == "middle" else 4)
            for yy in range(top, reserved_top + 1):
                if not is_tree(chars, x, yy) or predicted[yy][x] not in TRUNK_ARTIFACTS:
                    continue
                set_filler(x, yy, role)


def replay_tree_mapper(
    chars: list[list[str]],
    runtime: dict[str, Any],
    seed: int,
    requested_style: str = "auto",
) -> tuple[list[list[int]], list[list[set[int]]], list[list[str]], dict[str, Any]]:
    height = len(chars)
    width = len(chars[0]) if height else 0
    predicted = [[0 for _ in range(width)] for _ in range(height)]
    possible = [[set() for _ in range(width)] for _ in range(height)]
    phase = [["" for _ in range(width)] for _ in range(height)]
    explicit_middle_stack = [[False for _ in range(width)] for _ in range(height)]
    style = select_tree_style(chars, requested_style)

    for y in range(height):
        for x in range(width):
            if not is_tree(chars, x, y):
                continue
            sh = shape_key(chars, x, y)
            ck = connect_key(chars, x, y)
            candidates = candidates_for_shape(runtime, sh, ck) or candidates_for_key(runtime, ck)
            tile = pick_tree_candidate_styled(chars, seed, style, candidates, x, y, 4001, sh, ck)
            set_prediction(predicted, possible, phase, x, y, tile, candidates, "base")

    middle_pairs = set(runtime.get("middlePairKeys", []))
    for y in range(1, height):
        for x in range(width):
            if not is_tree(chars, x, y) or not is_tree(chars, x, y - 1):
                continue
            if middle_pair_key(chars, width, height, x, y) not in middle_pairs:
                continue
            flat = pick_tree_stack_styled(chars, runtime, seed, style, "middle", x, y)
            if len(flat) < 2:
                continue
            set_prediction(predicted, possible, phase, x, y - 1, flat[0], possible_stack_tiles(runtime, "middle", 0), "middle_pair")
            set_prediction(predicted, possible, phase, x, y, flat[1], possible_stack_tiles(runtime, "middle", 1), "middle_pair")

    for y in range(height):
        for x in range(width):
            if not is_tree(chars, x, y) or is_tree(chars, x, y + 1):
                continue
            if is_middle_pair_base(predicted, x, y):
                continue
            explicit = explicit_kind(char_at(chars, x, y))
            kind = explicit or tree_bottom_kind(runtime, chars, width, height, x, y)
            if not kind or y >= height - 1:
                continue
            flat = pick_tree_stack_styled(chars, runtime, seed, style, kind, x, y)
            if not flat:
                continue
            explicit_middle = False
            if explicit and kind in {"leftedge", "rightedge"} and len(flat) == 2:
                explicit_top = y - len(flat) + 1
                if explicit_top >= 0 and shape_key(chars, x, explicit_top) == "TTTTTTTT":
                    middle_flat = pick_tree_stack_styled(chars, runtime, seed, style, "middle", x, y)
                    if len(middle_flat) == len(flat):
                        flat = middle_flat
                        kind = "middle"
                        explicit_middle = True
            top = y - len(flat) + 1 if (kind == "middle" or explicit) else y
            if top < 0:
                continue
            if kind == "middle" or explicit:
                if any(not is_tree(chars, x, top + i) for i in range(len(flat))):
                    continue
            for i, tile in enumerate(flat):
                ty = top + i
                if 0 <= ty < height:
                    set_prediction(
                        predicted,
                        possible,
                        phase,
                        x,
                        ty,
                        tile,
                        possible_stack_tiles(runtime, kind, i),
                        "bottom_stack",
                    )
            if explicit_middle:
                explicit_middle_stack[y][x] = True

    polish_tree_tile_pairs(chars, predicted, possible, phase, seed)
    polish_explicit_columns(chars, runtime, predicted, possible, phase, explicit_middle_stack, seed, style)
    return predicted, possible, phase, style


def local_chars(chars: list[list[str]], x: int, y: int, radius: int = 2) -> list[str]:
    out: list[str] = []
    for yy in range(y - radius, y + radius + 1):
        row: list[str] = []
        for xx in range(x - radius, x + radius + 1):
            row.append("@" if xx == x and yy == y else char_at(chars, xx, yy))
        out.append("".join(row))
    return out


def stack_sequence_metrics(
    world: dict[str, Any],
    chars: list[list[str]],
    predicted: list[list[int]],
) -> dict[str, Any]:
    base_to_index = {210: 0, 211: 1, 212: 2}
    top_to_index = {190: 0, 191: 1, 192: 2}
    width = world["width"]
    height = world["height"]
    tiles = world["tiles"]
    metrics: dict[str, Any] = {
        "middleBaseCells": 0,
        "middleBaseFamilyMatches": 0,
        "middleTopCells": 0,
        "middleTopFamilyMatches": 0,
        "middleBaseRunCount": 0,
        "middleBaseRunCells": 0,
        "forwardCycleTransitions": 0,
        "reverseCycleTransitions": 0,
        "repeatedTransitions": 0,
        "otherTransitions": 0,
        "unclassifiedTreeTiles": Counter(),
    }

    for y in range(height):
        for x in range(width):
            if not is_tree(chars, x, y):
                continue
            original = tiles[y][x] & 0x1FF
            if original not in ICE_TREE_CANOPY_PROFILE_TILES and original not in ICE_TREE_MIDDLE_BASE_TILES:
                metrics["unclassifiedTreeTiles"][original] += 1

            original_base = base_to_index.get(original)
            if original_base is not None:
                metrics["middleBaseCells"] += 1
                if base_to_index.get(predicted[y][x]) == original_base:
                    metrics["middleBaseFamilyMatches"] += 1

            original_top = top_to_index.get(original)
            if original_top is not None:
                metrics["middleTopCells"] += 1
                if top_to_index.get(predicted[y][x]) == original_top:
                    metrics["middleTopFamilyMatches"] += 1

    for y in range(height):
        x = 0
        while x < width:
            original = tiles[y][x] & 0x1FF
            if original not in base_to_index:
                x += 1
                continue
            sequence: list[int] = []
            while x < width:
                original = tiles[y][x] & 0x1FF
                if original not in base_to_index:
                    break
                sequence.append(base_to_index[original])
                x += 1
            if len(sequence) < 2:
                continue
            metrics["middleBaseRunCount"] += 1
            metrics["middleBaseRunCells"] += len(sequence)
            for left, right in zip(sequence, sequence[1:]):
                if right == (left + 1) % 3:
                    metrics["forwardCycleTransitions"] += 1
                elif right == (left - 1) % 3:
                    metrics["reverseCycleTransitions"] += 1
                elif right == left:
                    metrics["repeatedTransitions"] += 1
                else:
                    metrics["otherTransitions"] += 1

    metrics["unclassifiedTreeTiles"] = dict(metrics["unclassifiedTreeTiles"].most_common())
    metrics["middleBaseFamilyMatchPct"] = round(
        (metrics["middleBaseFamilyMatches"] / metrics["middleBaseCells"]) * 100, 2
    ) if metrics["middleBaseCells"] else 100.0
    metrics["middleTopFamilyMatchPct"] = round(
        (metrics["middleTopFamilyMatches"] / metrics["middleTopCells"]) * 100, 2
    ) if metrics["middleTopCells"] else 100.0
    return metrics


def analyze_map(map_path: Path, runtime: dict[str, Any], primaries: dict[int, str], seed: int, limit: int) -> dict[str, Any]:
    world = load_map(map_path)
    if not world:
        raise RuntimeError(f"could not load map: {map_path}")
    if world["prefix"] != "ice":
        raise RuntimeError(f"not an ice map: {map_path}")

    chars = charmap_from_world(world, primaries)
    marked = mark_authored_bottom_roles(chars, runtime)
    normalized = normalize_bottom_role_runs(chars, runtime)
    seeded = seed_authored_roles_from_tiles(chars, world)
    predicted, possible, phase, style = replay_tree_mapper(chars, runtime, seed)
    sequence = stack_sequence_metrics(world, chars, predicted)

    tree_cells = 0
    exact_matches = 0
    supported_matches = 0
    exact_mismatches: list[dict[str, Any]] = []
    unsupported: list[dict[str, Any]] = []
    unsupported_by_phase: Counter[str] = Counter()
    unsupported_by_shape: Counter[str] = Counter()
    exact_by_phase: Counter[str] = Counter()

    for y in range(world["height"]):
        for x in range(world["width"]):
            if not is_tree(chars, x, y):
                continue
            tree_cells += 1
            original = world["tiles"][y][x] & 0x1FF
            pred = predicted[y][x]
            allowed = possible[y][x]
            ph = phase[y][x] or "unpainted"
            if original == pred:
                exact_matches += 1
            else:
                exact_by_phase[ph] += 1
                if len(exact_mismatches) < limit:
                    exact_mismatches.append(
                        issue_record(map_path, chars, x, y, original, pred, allowed, ph)
                    )
            if original in allowed:
                supported_matches += 1
            else:
                unsupported_by_phase[ph] += 1
                unsupported_by_shape[shape_key(chars, x, y)] += 1
                if len(unsupported) < limit:
                    unsupported.append(issue_record(map_path, chars, x, y, original, pred, allowed, ph))

    return {
        "map": str(map_path),
        "width": world["width"],
        "height": world["height"],
        "seed": seed,
        "treeCells": tree_cells,
        "markedBottomRoles": marked,
        "normalizedBottomRoles": normalized,
        "seededTileRoles": seeded,
        "exactMatches": exact_matches,
        "exactMismatches": tree_cells - exact_matches,
        "exactMatchPct": round((exact_matches / tree_cells) * 100, 2) if tree_cells else 100.0,
        "supportedMatches": supported_matches,
        "unsupportedMismatches": tree_cells - supported_matches,
        "supportedMatchPct": round((supported_matches / tree_cells) * 100, 2) if tree_cells else 100.0,
        "style": {
            "selected": style["id"],
            "requested": style.get("requested", "auto"),
            "scores": style.get("scores", {}),
            "metrics": style.get("metrics", {}),
        },
        "sequence": sequence,
        "unsupportedByPhase": dict(unsupported_by_phase.most_common()),
        "unsupportedByShape": dict(unsupported_by_shape.most_common(20)),
        "exactMismatchByPhase": dict(exact_by_phase.most_common()),
        "unsupportedSamples": unsupported,
        "exactMismatchSamples": exact_mismatches,
    }


def issue_record(
    map_path: Path,
    chars: list[list[str]],
    x: int,
    y: int,
    original: int,
    predicted: int,
    allowed: set[int],
    phase: str,
) -> dict[str, Any]:
    return {
        "map": map_path.name,
        "x": x,
        "y": y,
        "char": char_at(chars, x, y),
        "shape": shape_key(chars, x, y),
        "connect": connect_key(chars, x, y),
        "phase": phase,
        "original": original,
        "predicted": predicted,
        "allowed": sorted(allowed),
        "local": local_chars(chars, x, y),
    }


def ice_corpus_maps() -> list[Path]:
    root = repo_root() / "Run" / "Data" / "Amiga"
    out: list[Path] = []
    for path in sorted(root.glob("mapm*.map"), key=lambda p: (len(p.stem), p.stem)):
        world = load_map(path)
        if world and world["prefix"] == "ice":
            out.append(path)
    return out


def write_markdown(report: dict[str, Any], path: Path) -> None:
    lines: list[str] = []
    lines.append("# Ice Tree Round-Trip Report")
    lines.append("")
    lines.append(f"- Seed for deterministic replay: `{report['seed']}`")
    lines.append(f"- Maps: `{len(report['maps'])}`")
    lines.append(f"- Tree cells: `{report['totals']['treeCells']}`")
    lines.append(f"- Exact mismatches: `{report['totals']['exactMismatches']}`")
    lines.append(f"- Unsupported mismatches: `{report['totals']['unsupportedMismatches']}`")
    lines.append(f"- Middle/base family match: `{report['totals']['middleBaseFamilyMatchPct']:.2f}%`")
    lines.append("")
    lines.append("## Map Summary")
    lines.append("")
    lines.append("| map | size | style | tree | seeded roles | exact % | unsupported | supported % | base family % | top unsupported phase |")
    lines.append("|---|---:|---|---:|---:|---:|---:|---:|---:|---|")
    for item in report["maps"]:
        phase = next(iter(item["unsupportedByPhase"].items()), ("", 0))
        phase_text = f"{phase[0]} ({phase[1]})" if phase[0] else ""
        lines.append(
            f"| `{Path(item['map']).name}` | {item['width']}x{item['height']} | {item['style']['selected']} | {item['treeCells']} | "
            f"{item.get('seededTileRoles', 0)} | {item['exactMatchPct']:.2f} | {item['unsupportedMismatches']} | "
            f"{item['supportedMatchPct']:.2f} | {item['sequence']['middleBaseFamilyMatchPct']:.2f} | {phase_text} |"
        )

    lines.append("")
    lines.append("## Stack Sequence Metrics")
    lines.append("")
    lines.append("| map | base cells | base family % | top family % | base runs | fwd | rev | repeat | other |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for item in report["maps"]:
        seq = item["sequence"]
        lines.append(
            f"| `{Path(item['map']).name}` | {seq['middleBaseCells']} | {seq['middleBaseFamilyMatchPct']:.2f} | "
            f"{seq['middleTopFamilyMatchPct']:.2f} | {seq['middleBaseRunCount']} | "
            f"{seq['forwardCycleTransitions']} | {seq['reverseCycleTransitions']} | "
            f"{seq['repeatedTransitions']} | {seq['otherTransitions']} |"
        )

    lines.append("")
    lines.append("## Unsupported Samples")
    for item in report["maps"]:
        if not item["unsupportedSamples"]:
            continue
        lines.append("")
        lines.append(f"### {Path(item['map']).name}")
        lines.append("")
        lines.append("| coord | phase | original | predicted | allowed | shape | connect |")
        lines.append("|---:|---|---:|---:|---|---|---:|")
        for sample in item["unsupportedSamples"][:20]:
            allowed = ",".join(str(v) for v in sample["allowed"])
            lines.append(
                f"| {sample['x']},{sample['y']} | {sample['phase']} | {sample['original']} | "
                f"{sample['predicted']} | `{allowed}` | `{sample['shape']}` | `{sample['connect']}` |"
            )

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--map", action="append", default=[], help="Ice .map path; can be repeated")
    parser.add_argument("--all-ice", action="store_true", help="Run every CF1 retail ice map")
    parser.add_argument("--runtime", default="Run/Scripts/Common/Generated/Terrain.Ice.TreeRuntime.Sub0.js")
    parser.add_argument("--seed", type=int, default=0, help="Deterministic replay seed for exact picked variants")
    parser.add_argument("--json-output")
    parser.add_argument("--md-output")
    parser.add_argument("--limit", type=int, default=80, help="Sample limit per map per mismatch category")
    args = parser.parse_args()

    runtime = load_runtime(resolve_path(args.runtime))
    primaries = load_tile_primaries(repo_root() / "Run/Scripts/MapGen/Terrain/Smoothing/Data/IceTileEdges.js")

    maps: list[Path] = []
    if args.all_ice:
        maps.extend(ice_corpus_maps())
    for value in args.map:
        maps.append(resolve_path(value))
    if not maps:
        maps = [repo_root() / "Run/Data/Amiga/mapm15.map"]

    results = [analyze_map(path, runtime, primaries, args.seed, args.limit) for path in maps]
    totals = {
        "treeCells": sum(item["treeCells"] for item in results),
        "exactMatches": sum(item["exactMatches"] for item in results),
        "exactMismatches": sum(item["exactMismatches"] for item in results),
        "supportedMatches": sum(item["supportedMatches"] for item in results),
        "unsupportedMismatches": sum(item["unsupportedMismatches"] for item in results),
        "middleBaseCells": sum(item["sequence"]["middleBaseCells"] for item in results),
        "middleBaseFamilyMatches": sum(item["sequence"]["middleBaseFamilyMatches"] for item in results),
        "middleTopCells": sum(item["sequence"]["middleTopCells"] for item in results),
        "middleTopFamilyMatches": sum(item["sequence"]["middleTopFamilyMatches"] for item in results),
    }
    totals["exactMatchPct"] = round((totals["exactMatches"] / totals["treeCells"]) * 100, 2) if totals["treeCells"] else 100.0
    totals["supportedMatchPct"] = round((totals["supportedMatches"] / totals["treeCells"]) * 100, 2) if totals["treeCells"] else 100.0
    totals["middleBaseFamilyMatchPct"] = round(
        (totals["middleBaseFamilyMatches"] / totals["middleBaseCells"]) * 100, 2
    ) if totals["middleBaseCells"] else 100.0
    totals["middleTopFamilyMatchPct"] = round(
        (totals["middleTopFamilyMatches"] / totals["middleTopCells"]) * 100, 2
    ) if totals["middleTopCells"] else 100.0

    report = {
        "schema": 1,
        "seed": args.seed,
        "runtime": str(resolve_path(args.runtime)),
        "totals": totals,
        "maps": results,
    }

    if args.json_output:
        out = resolve_path(args.json_output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    if args.md_output:
        write_markdown(report, resolve_path(args.md_output))

    print(
        f"maps={len(results)} treeCells={totals['treeCells']} "
        f"exactMismatch={totals['exactMismatches']} unsupported={totals['unsupportedMismatches']} "
        f"baseFamily={totals['middleBaseFamilyMatchPct']:.2f}%"
    )
    for item in results:
        print(
            f"{Path(item['map']).name}: tree={item['treeCells']} "
            f"exact={item['exactMatchPct']:.2f}% unsupported={item['unsupportedMismatches']} "
            f"supported={item['supportedMatchPct']:.2f}% "
            f"style={item['style']['selected']} baseFamily={item['sequence']['middleBaseFamilyMatchPct']:.2f}%"
        )
    if args.json_output:
        print(f"json={resolve_path(args.json_output)}")
    if args.md_output:
        print(f"markdown={resolve_path(args.md_output)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
