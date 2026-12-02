"""Shared terrain visual and HIT/BHT semantics.

Visual classes come from authored TileGroups plus generated smoother data.
Passability and terrain-state classes come from the original HIT/BHT files.
"""

from __future__ import annotations

import json
import re
import struct
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Iterable

from cf1_loader import CLIFF_TILES, repo_root, tilegroups_path


BIOME_TO_SET = {
    ("ice", "sub0"): "Ice/Amiga_sub0",
    ("jun", "sub0"): "Jungle/Amiga_sub0",
    ("jun", "sub1"): "Jungle/Amiga_sub1",
    ("des", "sub0"): "Desert/Amiga_sub0",
    ("int", "sub0"): "Interior/Amiga_sub0",
    ("mar", "sub0"): "Moors/Amiga_sub0",
    ("mor", "sub0"): "Moors/Amiga_sub0",
}

BIOME_NAME = {
    "ice": "Ice",
    "jun": "Jungle",
    "des": "Desert",
    "int": "Interior",
    "mar": "Moors",
    "mor": "Moors",
}

SUB_VARIANT_SPLIT = {"Jungle": 240}

GROUP_TO_CLASS = {
    # Buildings and authored hard structures.
    "Hut": "building",
    "Bunker": "building",
    "Barracks": "building",
    "Building": "building",
    "WoodFence": "building",
    "WireFence": "building",
    # Cliffs.
    "CliffBody": "cliff",
    "CliffTopEdge": "cliff",
    "CliffStairs": "cliff",
    "Cliff": "cliff",
    "Jump": "cliff",
    # Trees.
    "Trees": "tree",
    "TreeEdges": "tree",
    "Tree": "tree",
    # Decor.
    "Rocks": "decor",
    "Shrubs": "decor",
    "Vegetation": "decor",
    "Skeletons": "decor",
    "DestroyedHuts": "decor",
    "DestroyedBridges": "decor",
    "Hole": "decor",
    "WaterPatches": "decor",
    "Brush": "decor",
    "TreeStumps": "decor",
    "Barrels": "decor",
    # Land variants.
    "Grass": "land",
    "snow": "land",
    "Snow_Variant": "land",
    "Snow_Combo": "land",
    "ice": "land",
    "Ice_Variant": "land",
    "Ice_Combo": "land",
    "beach": "land",
    "sand": "land",
    "darkgrass": "land",
    # Water and hazardous wet terrain. Visual class remains water because
    # style mining needs coverage/proximity, not soldier-state details here.
    "deep": "water",
    "shallow": "water",
    "Deep_Variant": "water",
    "Deep_Combo": "water",
    "Shallow_Variant": "water",
    "Shallow_Combo": "water",
    "water": "water",
    "river": "water",
    "RiverPieces": "water",
    "quicksand": "water",
    # Bridges sit on rivers but are routeable terrain at tile scale.
    "Bridge": "land",
}

VISUAL_PRIORITY = {
    "other": -1,
    "building": 1,
    "decor": 2,
    "cliff": 3,
    "tree": 4,
    "land": 5,
    "water": 5,
    # Smoother-derived tree art is explicit and should override broad
    # grass/terrain groups for those shared jungle IDs.
    "tree_art": 6,
}

RE_TILE = re.compile(r'"(\d+)":\s*\{\s*center:\s*"([^"]+)"')
EDGE_FILES = {
    ("ice", "sub0"): "Run/Scripts/MapGen/Terrain/Smoothing/Data/IceTileEdges.js",
    ("jun", "sub0"): "Run/Scripts/MapGen/Terrain/Smoothing/Data/JungleTileEdges.js",
    ("jun", "sub1"): "Run/Scripts/MapGen/Terrain/Smoothing/Data/JungleTileEdges.js",
}
EDGE_CENTER_TO_CLASS = {
    "snow": "land",
    "ice": "land",
    "shallow": "water",
    "deep": "water",
    "darkgrass": "land",
    "sand": "land",
    "quicksand": "water",
    "water": "water",
}

FEATURE_NAMES = {
    0: "Ground",
    1: "RoughGround",
    2: "RaisedRoughGround",
    3: "SolidObstacle",
    4: "SoftHazard",
    5: "ShallowWater",
    6: "DeepWater",
    7: "SlowGround",
    8: "SlipperyGround",
    9: "LedgeDrop",
    10: "PitDrop",
    11: "SinkingGround",
    12: "NoFlyObstacle",
    13: "DirectionalSlope",
    14: "JumpRamp",
}

# Mirror Source/Tiles.cpp::mTiles_NotWalkable.
ENGINE_BLOCKING_FEATURES = {3}
DRY_ROUTE_BLOCKING_FEATURES = {3, 4, 5, 6, 8, 9, 10, 11}
WATER_FEATURES = {5, 6}
SOFT_HAZARD_FEATURES = {4, 8}
DROP_FEATURES = {9, 10}
SINK_FEATURES = {11}
ROUGH_FEATURES = {1, 2}

ICE_GREEN_TREE_TILES = {
    152, 153, 154, 155,
    170, 171, 172, 173, 174, 175,
    193, 194, 195, 196, 197, 198, 199,
    215, 216, 217, 218, 219,
    230, 231, 232, 235, 236, 237, 238, 239,
    251, 360, 380,
}
ICE_TRUNK_BODY_TILES = {190, 191, 192, 210, 211, 212, 213, 214}
ICE_TREE_BODY_TILES = ICE_GREEN_TREE_TILES | ICE_TRUNK_BODY_TILES

# Manual style-mining overrides from Documentation/UnknownTileContextAudit.*.
# These fill visual-class gaps for original-map analysis only. They do not
# imply generator-facing TileGroups ownership or change HIT/BHT passability.
STYLE_VISUAL_OVERRIDES = {
    ("ice", "sub0"): {
        31: "land",
        40: "land",
        65: "water",
        66: "water",
        68: "cliff",
        70: "water",
        220: "land",
        224: "land",
        225: "land",
        248: "decor",
        381: "decor",
        382: "decor",
    },
    ("jun", "sub0"): {
        55: "land",
        136: "building",
        156: "building",
        175: "building",
        195: "building",
        231: "cliff",
        232: "land",
        247: "land",
        248: "land",
        249: "decor",
        310: "decor",
        311: "decor",
    },
    ("jun", "sub1"): {
        55: "land",
        75: "land",
        94: "land",
        247: "water",
        267: "water",
        324: "land",
        345: "water",
        346: "water",
        347: "water",
        349: "land",
        365: "land",
        366: "land",
    },
}


@dataclass(frozen=True)
class TileHit:
    tile_id: int
    word: int | None
    hex: str | None
    dual: bool
    primary: int | None
    secondary: int | None
    primary_name: str | None
    secondary_name: str | None
    bht_rows: tuple[int, ...]
    bht_grid: tuple[tuple[int, ...], ...]
    feature_counts: dict[int, int]
    center_feature: int | None
    center_name: str | None
    engine_walkable: bool
    dry_passable: bool
    passability_class: str

    def feature_fraction(self, feature: int) -> float:
        total = sum(self.feature_counts.values()) or 1
        return self.feature_counts.get(feature, 0) / total


@dataclass(frozen=True)
class TileSemantics:
    prefix: str
    sub_variant: str
    visual: dict[int, str]
    hits: dict[int, TileHit]
    swaps: dict[int, int]
    visual_sources: dict[int, str]

    def visual_class(self, tile_id: int) -> str:
        return self.visual.get(tile_id, "other")

    def visual_source(self, tile_id: int) -> str:
        return self.visual_sources.get(tile_id, "unknown")

    def hit(self, tile_id: int) -> TileHit | None:
        return self.hits.get(tile_id)

    def swap_target(self, tile_id: int) -> int | None:
        target = self.swaps.get(tile_id)
        return target if target is not None and target >= 0 else None

    def passability_class(self, tile_id: int) -> str:
        hit = self.hit(tile_id)
        return hit.passability_class if hit else "unknown"

    def engine_walkable(self, tile_id: int) -> bool:
        hit = self.hit(tile_id)
        return True if hit is None else hit.engine_walkable

    def dry_passable(self, tile_id: int) -> bool:
        hit = self.hit(tile_id)
        return True if hit is None else hit.dry_passable


def normalise_sub_variant(sub_variant: str | None) -> str:
    return sub_variant or "sub0"


@lru_cache(maxsize=None)
def load_tilegroups() -> dict:
    path = tilegroups_path()
    return json.loads(path.read_text(encoding="utf-8"))


def group_visual_class(name: str | None) -> str:
    return GROUP_TO_CLASS.get(name, "other")


def iter_ints(value) -> Iterable[int]:
    if isinstance(value, bool):
        return
    if isinstance(value, int):
        yield value
        return
    if isinstance(value, list):
        for item in value:
            yield from iter_ints(item)


def stamp_max_id(stamp) -> int:
    ids = list(iter_ints(stamp))
    return max(ids) if ids else -1


@lru_cache(maxsize=None)
def tilegroup_references(tile_id: int) -> tuple[dict, ...]:
    """Return every authored TileGroups reference for a tile ID.

    This is diagnostic only. It deliberately does not imply a tile has the same
    visual class in every terrain variant.
    """
    data = load_tilegroups()
    refs = []
    for set_name, groups in sorted(data.get("sets", {}).items()):
        for group in groups:
            occurrences = 0
            for stamp in group.get("stamps", []) or []:
                occurrences += sum(1 for tid in iter_ints(stamp) if int(tid) == int(tile_id))
            for tid in group.get("tiles", []) or []:
                if isinstance(tid, int) and int(tid) == int(tile_id):
                    occurrences += 1
            if not occurrences:
                continue
            name = group.get("name", "unknown")
            refs.append({
                "set": set_name,
                "group": name,
                "kind": group.get("kind"),
                "visualClass": group_visual_class(name),
                "occurrences": int(occurrences),
            })
    return tuple(refs)


def shared_band_copy(group: dict, split: int) -> dict | None:
    keep_idx = [
        i for i, stamp in enumerate(group.get("stamps", []))
        if 0 <= stamp_max_id(stamp) < split
    ]
    if not keep_idx:
        return None
    out = dict(group)
    out["stamps"] = [group["stamps"][i] for i in keep_idx]
    for key in ("stampNames", "stampRoles", "stampDestroyed"):
        if isinstance(group.get(key), list):
            out[key] = [group[key][i] if i < len(group[key]) else None for i in keep_idx]
    out["_semanticSource"] = f"{group.get('name', '')}:shared-sub0"
    return out


@lru_cache(maxsize=None)
def groups_for(prefix: str, sub_variant: str | None = None) -> tuple[dict, ...]:
    sub_variant = normalise_sub_variant(sub_variant)
    set_name = BIOME_TO_SET.get((prefix, sub_variant)) or BIOME_TO_SET.get((prefix, "sub0"))
    if not set_name:
        return tuple()

    data = load_tilegroups()
    groups = list(data.get("sets", {}).get(set_name, []))

    biome = BIOME_NAME.get(prefix)
    split = SUB_VARIANT_SPLIT.get(biome or "")
    if prefix == "jun" and sub_variant == "sub1" and split is not None:
        sub0_name = BIOME_TO_SET.get((prefix, "sub0"))
        for group in data.get("sets", {}).get(sub0_name, []):
            shared = shared_band_copy(group, split)
            if shared is not None:
                groups.append(shared)

    return tuple(groups)


def set_visual(out: dict[int, str], sources: dict[int, str], tid: int, cls: str, source: str) -> None:
    priority_cls = "tree_art" if source == "jungle_tree_smoother" else cls
    prev = out.get(tid)
    if prev is None or VISUAL_PRIORITY.get(priority_cls, -1) > VISUAL_PRIORITY.get(prev, -1):
        out[tid] = cls
        sources[tid] = source


@lru_cache(maxsize=None)
def load_edge_centers(prefix: str, sub_variant: str | None = None) -> dict[int, str]:
    sub_variant = normalise_sub_variant(sub_variant)
    rel = EDGE_FILES.get((prefix, sub_variant))
    if not rel:
        return {}
    path = repo_root() / rel
    if not path.is_file():
        return {}
    text = path.read_text(encoding="utf-8")
    if prefix == "jun":
        marker = text.find(f"{sub_variant}:")
        if marker >= 0:
            brace = text.find("{", marker)
            bounds = find_balanced(text, brace, "{", "}") if brace >= 0 else None
            if bounds:
                text = text[bounds[0]:bounds[1]]
    return {int(tid): center for tid, center in RE_TILE.findall(text)}


def find_balanced(text: str, start: int, open_char: str, close_char: str) -> tuple[int, int] | None:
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


@lru_cache(maxsize=None)
def load_jungle_tree_smoother_ids() -> frozenset[int]:
    path = repo_root() / "Run" / "Scripts" / "MapGen" / "Terrain" / "Smoothing" / "Data" / "JungleData.js"
    if not path.is_file():
        return frozenset()
    text = path.read_text(encoding="utf-8")
    start = text.find("bm_cf1_jungle_tree")
    if start < 0:
        return frozenset()
    brace = text.find("{", start)
    bounds = find_balanced(text, brace, "{", "}")
    if not bounds:
        return frozenset()
    body = text[bounds[0]:bounds[1]]
    ids: set[int] = set()
    cursor = 0
    while True:
        marker = body.find("matrix", cursor)
        if marker < 0:
            break
        bracket = body.find("[", marker)
        if bracket < 0:
            break
        arr_bounds = find_balanced(body, bracket, "[", "]")
        if not arr_bounds:
            break
        arr = body[arr_bounds[0]:arr_bounds[1]]
        ids.update(int(value) for value in re.findall(r"\b\d+\b", arr))
        cursor = arr_bounds[1]
    return frozenset(ids)


@lru_cache(maxsize=None)
def build_visual_class_map(prefix: str, sub_variant: str | None = None) -> tuple[dict[int, str], dict[int, str]]:
    sub_variant = normalise_sub_variant(sub_variant)
    out: dict[int, str] = {}
    sources: dict[int, str] = {}

    for group in groups_for(prefix, sub_variant):
        cls = group_visual_class(group.get("name"))
        source = f"TileGroups:{group.get('name', 'unknown')}"
        if group.get("_semanticSource"):
            source += ":shared-sub0"
        for stamp in group.get("stamps", []):
            for tid in iter_ints(stamp):
                set_visual(out, sources, int(tid), cls, source)
        for tid in group.get("tiles", []) or []:
            if isinstance(tid, int):
                set_visual(out, sources, tid, cls, source)

    for tid in CLIFF_TILES.get(prefix, set()):
        if tid not in out or out[tid] == "other":
            out[tid] = "cliff"
            sources[tid] = "cf1_loader.CLIFF_TILES"

    for tid, center in load_edge_centers(prefix, sub_variant).items():
        cls = EDGE_CENTER_TO_CLASS.get(center)
        if not cls:
            continue
        # Directional jungle groups contain mixed-material tiles. The group
        # name says "beach"/"river"/"quicksand", but the pixel-derived center
        # tells us whether this specific tile is land or water.
        if tid not in out or (
            prefix == "jun"
            and str(sources.get(tid, "")).startswith(("TileGroups:beach", "TileGroups:river", "TileGroups:quicksand"))
        ):
            out[tid] = cls
            sources[tid] = f"edge_center:{center}"

    if prefix == "jun":
        for tid in load_jungle_tree_smoother_ids():
            set_visual(out, sources, tid, "tree", "jungle_tree_smoother")

    if prefix == "ice" and sub_variant == "sub0":
        for tid in ICE_TREE_BODY_TILES:
            set_visual(out, sources, tid, "tree", "ice_tree_runtime")

    for tid, cls in STYLE_VISUAL_OVERRIDES.get((prefix, sub_variant), {}).items():
        if tid not in out or out[tid] == "other":
            set_visual(out, sources, tid, cls, "style_context_audit")

    return out, sources


def hit_bht_files(prefix: str, sub_variant: str) -> tuple[Path, Path, Path, Path] | None:
    sub_variant = normalise_sub_variant(sub_variant)
    data = repo_root() / "Run" / "Data" / "Amiga"
    pfx = "mor" if prefix == "mar" else prefix
    base_hit = data / f"{pfx}base.hit"
    sub_hit = data / f"{pfx}{sub_variant}.hit"
    base_bht = data / f"{pfx}base.bht"
    sub_bht = data / f"{pfx}{sub_variant}.bht"
    if not base_hit.is_file() or not sub_hit.is_file() or not base_bht.is_file() or not sub_bht.is_file():
        return None
    return base_hit, sub_hit, base_bht, sub_bht


def swp_files(prefix: str, sub_variant: str) -> tuple[Path, Path] | None:
    sub_variant = normalise_sub_variant(sub_variant)
    data = repo_root() / "Run" / "Data" / "Amiga"
    pfx = "mor" if prefix == "mar" else prefix
    base_swp = data / f"{pfx}base.swp"
    sub_swp = data / f"{pfx}{sub_variant}.swp"
    if not base_swp.is_file() or not sub_swp.is_file():
        return None
    return base_swp, sub_swp


def feature_category(feature: int | None) -> str:
    if feature is None:
        return "unknown"
    if feature in ENGINE_BLOCKING_FEATURES:
        return "blocked"
    if feature in WATER_FEATURES:
        return "water"
    if feature in SOFT_HAZARD_FEATURES:
        return "soft_hazard"
    if feature in DROP_FEATURES:
        return "drop"
    if feature in SINK_FEATURES:
        return "sinking_ground"
    if feature in ROUGH_FEATURES:
        return "rough"
    if feature == 7:
        return "slow_ground"
    if feature == 14:
        return "jump_ramp"
    return "ground"


def classify_passability(center_feature: int | None, counts: Counter[int]) -> str:
    center = feature_category(center_feature)
    if center != "ground":
        return center
    if counts.get(3, 0):
        return "mixed_block"
    if counts.get(6, 0) or counts.get(5, 0):
        return "mixed_water"
    if counts.get(4, 0) or counts.get(8, 0) or counts.get(11, 0):
        return "mixed_hazard"
    if counts.get(9, 0) or counts.get(10, 0):
        return "mixed_drop"
    return center


def decode_tile_hit(tile_id: int, hit: bytes, bht: bytes) -> TileHit:
    off = tile_id * 2
    word = None
    primary = None
    secondary = None
    dual = False
    bht_rows: tuple[int, ...] = tuple()
    grid: tuple[tuple[int, ...], ...] = tuple()
    counts: Counter[int] = Counter()
    center_feature = None

    if off + 1 < len(hit):
        word = (hit[off] << 8) | hit[off + 1]
        primary = word & 0x0F
        secondary = (word >> 4) & 0x0F
        dual = (word & 0x8000) != 0

    bht_off = tile_id * 8
    if bht_off + 8 <= len(bht):
        rows = tuple(int(value) for value in bht[bht_off:bht_off + 8])
        bht_rows = rows
        grid = tuple(tuple((row >> (7 - col)) & 1 for col in range(8)) for row in rows)

    if primary is not None:
        if dual and secondary is not None and grid:
            for row in grid:
                for bit in row:
                    counts[secondary if bit else primary] += 1
            center_feature = secondary if grid[4][4] else primary
        else:
            counts[primary] = 64
            center_feature = primary

    engine_walkable = center_feature not in ENGINE_BLOCKING_FEATURES
    dry_passable = center_feature not in DRY_ROUTE_BLOCKING_FEATURES
    passability_class = classify_passability(center_feature, counts)

    return TileHit(
        tile_id=tile_id,
        word=word,
        hex=f"0x{word:04X}" if word is not None else None,
        dual=dual,
        primary=primary,
        secondary=secondary,
        primary_name=FEATURE_NAMES.get(primary) if primary is not None else None,
        secondary_name=FEATURE_NAMES.get(secondary) if secondary is not None else None,
        bht_rows=bht_rows,
        bht_grid=grid,
        feature_counts=dict(counts),
        center_feature=center_feature,
        center_name=FEATURE_NAMES.get(center_feature) if center_feature is not None else None,
        engine_walkable=engine_walkable,
        dry_passable=dry_passable,
        passability_class=passability_class,
    )


@lru_cache(maxsize=None)
def load_hit_table(prefix: str, sub_variant: str | None = None) -> dict[int, TileHit]:
    sub_variant = normalise_sub_variant(sub_variant)
    files = hit_bht_files(prefix, sub_variant)
    if not files:
        return {}
    base_hit, sub_hit, base_bht, sub_bht = files
    hit = base_hit.read_bytes() + sub_hit.read_bytes()
    bht = base_bht.read_bytes() + sub_bht.read_bytes()
    tile_count = len(hit) // 2
    return {tile_id: decode_tile_hit(tile_id, hit, bht) for tile_id in range(tile_count)}


@lru_cache(maxsize=None)
def load_swap_table(prefix: str, sub_variant: str | None = None) -> dict[int, int]:
    sub_variant = normalise_sub_variant(sub_variant)
    files = swp_files(prefix, sub_variant)
    if not files:
        return {}
    base_swp, sub_swp = files
    swaps: dict[int, int] = {}
    base = base_swp.read_bytes()
    sub = sub_swp.read_bytes()
    for index in range(min(240, len(base) // 2)):
        swaps[index] = struct.unpack(">h", base[index * 2:index * 2 + 2])[0]
    for index in range(min(160, len(sub) // 2)):
        swaps[240 + index] = struct.unpack(">h", sub[index * 2:index * 2 + 2])[0]
    return swaps


@lru_cache(maxsize=None)
def build_semantics(prefix: str, sub_variant: str | None = None) -> TileSemantics:
    sub_variant = normalise_sub_variant(sub_variant)
    visual, sources = build_visual_class_map(prefix, sub_variant)
    hits = load_hit_table(prefix, sub_variant)
    swaps = load_swap_table(prefix, sub_variant)
    return TileSemantics(prefix=prefix, sub_variant=sub_variant, visual=visual, hits=hits, swaps=swaps, visual_sources=sources)


def build_visual_classifier(prefix: str, sub_variant: str | None = None):
    semantics = build_semantics(prefix, sub_variant)

    def classify(tile_id: int) -> str:
        return semantics.visual_class(tile_id)

    return classify
