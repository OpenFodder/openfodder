"""Visual tile classifier.

Launches a local HTTP server and opens the browser at a tile-tagging UI.
Pick a tileset (any directory of Tile{NNN}.png under MapDumps/Terrain_AmigaRetail),
the tiles render in a 20-per-line grid. Drag to box-select, click to toggle,
shift+click to range-select, ctrl/cmd+click to toggle individual. Selected tiles
can be added to a named group with a description; groups round-trip to
Run/Scripts/Tools/TileGroups.json.

On first run the tool bootstraps groups from Terrain.Jungle.Sub0 in
Run/Scripts/Common/Terrain.js so existing classifications are not re-entered.

Usage:
    python Tools/TileTagger.py [--port 8765] [--no-browser]
"""

from __future__ import annotations

import argparse
import http.server
import json
import re
import socketserver
import sys
import threading
import urllib.parse
import webbrowser
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
TILE_ROOT = REPO / "MapDumps" / "Terrain_AmigaRetail"
OUTPUT = REPO / "Run" / "Scripts" / "Tools" / "TileGroups.json"
TERRAIN_JS = REPO / "Run" / "Scripts" / "Common" / "Terrain.js"
DATA_DIR = REPO / "Run" / "Data" / "Amiga"

DEFAULT_PORT = 8765
TILESHEET_COLS = 20  # tiles per row in the source sheet — used for shape inference

# Biome short-name → BHT/HIT file prefix in Run/Data/Amiga/
BIOME_PREFIX = {
    "Jungle": "jun", "Ice": "ice", "Desert": "des",
    "Interior": "int", "Moor": "mor", "Moors": "mor",
}

# eTerrainFeature index -> label (mirror of Terrain.Features in Terrain.js)
TERRAIN_FEATURE_NAMES = {
    0: "Ground", 1: "RoughGround", 2: "RaisedRoughGround", 3: "SolidObstacle", 4: "SoftHazard",
    5: "ShallowWater", 6: "DeepWater", 7: "SlowGround", 8: "SlipperyGround",
    9: "LedgeDrop", 10: "PitDrop", 11: "SinkingGround", 12: "NoFlyObstacle",
    13: "DirectionalSlope", 14: "JumpRamp",
}


# ---------------------------------------------------------------------------
# Tileset enumeration
# ---------------------------------------------------------------------------

TILE_RE = re.compile(r"^Tile(\d+)\.png$")


def list_tilesets() -> list[dict]:
    sets: list[dict] = []
    if not TILE_ROOT.is_dir():
        return sets
    for biome in sorted(TILE_ROOT.iterdir()):
        if not biome.is_dir():
            continue
        for sub in sorted(biome.iterdir()):
            if not sub.is_dir():
                continue
            count = sum(1 for p in sub.iterdir() if TILE_RE.match(p.name))
            if count:
                sets.append({
                    "key": f"{biome.name}/{sub.name}",
                    "label": f"{biome.name} / {sub.name}",
                    "count": count,
                })
    return sets


def list_tiles(key: str) -> list[int]:
    d = TILE_ROOT / key
    if not d.is_dir():
        return []
    ids: list[int] = []
    for p in d.iterdir():
        m = TILE_RE.match(p.name)
        if m:
            ids.append(int(m.group(1)))
    return sorted(ids)


# ---------------------------------------------------------------------------
# Bootstrap groups from Terrain.js Sub0
# ---------------------------------------------------------------------------

def find_balanced(text: str, start: int, open_ch: str, close_ch: str) -> str | None:
    """Return text[start..end] where end is the matching close bracket."""
    if start >= len(text) or text[start] != open_ch:
        return None
    depth = 0
    for i in range(start, len(text)):
        if text[i] == open_ch:
            depth += 1
        elif text[i] == close_ch:
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
    return None


def parse_js_array(text: str):
    """Parse a JS literal array (with `null`, line comments, trailing commas)."""
    text = re.sub(r"//[^\n]*", "", text)
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    text = re.sub(r",(\s*[\]\}])", r"\1", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


def to_stamps(parsed) -> list[list[list]]:
    """Convert a parsed Terrain.js field into stamps[].

    A stamp is a 2D `rows-of-rows` array of tile IDs (or `null`).
    Palette fields like `[0, 7, 8]` become one 1x1 stamp per integer.
    Stamp arrays like `[[[30]], [[36, 37]], [[50,51],[70,71]]]` pass through.
    """
    if not isinstance(parsed, list) or not parsed:
        return []
    if all(isinstance(x, int) for x in parsed):
        return [[[x]] for x in parsed]
    out: list[list[list]] = []
    for item in parsed:
        if isinstance(item, list) and item and all(isinstance(r, list) for r in item):
            out.append(item)
        elif isinstance(item, list):
            out.append([item])
        elif isinstance(item, int):
            out.append([[item]])
    return out


def stamp_tiles(stamps: list[list[list]]) -> list[int]:
    """Flat sorted unique list of tile IDs across all stamps (skip nulls)."""
    ids: set[int] = set()
    for stamp in stamps:
        for row in stamp:
            for cell in row:
                if isinstance(cell, int):
                    ids.add(cell)
    return sorted(ids)


def bootstrap_from_terrain() -> dict[str, list[dict]]:
    """Returns {tilesetKey: [groups]} pre-populated from Terrain.js sub blocks."""
    if not TERRAIN_JS.exists():
        return {}
    text = TERRAIN_JS.read_text(encoding="utf-8")

    out: dict[str, list[dict]] = {}

    for biome_m in re.finditer(r"^\t(\w+):\s*\{", text, re.MULTILINE):
        biome = biome_m.group(1)
        biome_block = find_balanced(text, biome_m.end() - 1, "{", "}")
        if not biome_block:
            continue
        for sub_m in re.finditer(r"\b(Sub\d):\s*\{", biome_block):
            sub = sub_m.group(1)
            sub_block = find_balanced(biome_block, sub_m.end() - 1, "{", "}")
            if not sub_block:
                continue
            clean = re.sub(r"//[^\n]*", "", sub_block)
            groups: list[dict] = []
            i = 0
            field_re = re.compile(r"\b(\w+)\s*:\s*\[")
            while True:
                m = field_re.search(clean, i)
                if not m:
                    break
                arr_start = m.end() - 1
                arr_text = find_balanced(clean, arr_start, "[", "]")
                if arr_text is None:
                    i = m.end()
                    continue
                parsed = parse_js_array(arr_text)
                stamps = to_stamps(parsed)
                if stamps:
                    groups.append({
                        "name": m.group(1),
                        "description": f"Imported from Terrain.{biome}.{sub}",
                        "stamps": stamps,
                    })
                i = arr_start + len(arr_text)
            if groups:
                key_candidates = [
                    f"{biome}/Amiga_{sub.lower()}",
                    f"{biome}/AmigaAction_{sub.lower()}",
                    f"{biome}/AmigaTheOne_{sub.lower()}",
                ]
                for k in key_candidates:
                    if (TILE_ROOT / k).is_dir():
                        out[k] = groups
                        break
    return out


def migrate_group(g: dict) -> dict:
    """Convert legacy `tiles`/`shape` group → new `stamps[]` group."""
    base = {"name": g.get("name", ""), "description": g.get("description", "")}
    for k in ("stampNames", "stampRoles", "stampDestroyed", "kind", "source"):
        if k in g and g[k] not in (None, "", []):
            base[k] = g[k]
    if "stamps" in g and isinstance(g["stamps"], list):
        base["stamps"] = g["stamps"]
        return base
    shape = g.get("shape")
    tiles = g.get("tiles", [])
    if isinstance(shape, list) and shape:
        base["stamps"] = [shape]
    else:
        base["stamps"] = [[[t]] for t in tiles if isinstance(t, int)]
    return base


# ---------------------------------------------------------------------------
# Auto-imported directional groups (read-only) from <Biome>TileEdges.js
# ---------------------------------------------------------------------------

JUNGLE_EDGES_JS = REPO / "Run/Scripts/MapGen/Terrain/Smoothing/Data/JungleTileEdges.js"
ICE_EDGES_JS = REPO / "Run/Scripts/MapGen/Terrain/Smoothing/Data/IceTileEdges.js"

_TILE_RECORD_RE = re.compile(r'"(\d+)":\s*\{\s*center:\s*"(\w+)"')

# Ice records carry extra taxonomy fields written by Tools/BuildIceEdgeTable.py.
_ICE_TILE_RECORD_RE = re.compile(
    r'"(\d+)":\s*\{\s*center:\s*"(\w+)",\s*primary:\s*"(\w+)",\s*role:\s*"(\w+)"'
)


def parse_jungle_edges() -> dict[str, dict[str, list[tuple[int, str]]]]:
    """Returns {sub: {category: [(tile_id, center), ...]}}."""
    if not JUNGLE_EDGES_JS.exists():
        return {}
    text = JUNGLE_EDGES_JS.read_text(encoding="utf-8")
    out: dict[str, dict[str, list[tuple[int, str]]]] = {}

    for sub_m in re.finditer(r"^\s+(sub\d):\s*\{", text, re.MULTILINE):
        sub_name = sub_m.group(1)
        try:
            brace_idx = text.index("{", sub_m.start())
        except ValueError:
            continue
        sub_block = find_balanced(text, brace_idx, "{", "}")
        if not sub_block:
            continue
        cats: dict[str, list[tuple[int, str]]] = {}
        # Category headers: `<word>: { tiles:` — skip nested `tiles`/`byCenter` keys.
        for cat_m in re.finditer(r"\b(\w+):\s*\{\s*tiles:", sub_block):
            cat_name = cat_m.group(1)
            if cat_name in ("tiles", "byCenter"):
                continue
            try:
                cat_brace = sub_block.index("{", cat_m.start())
            except ValueError:
                continue
            cat_block = find_balanced(sub_block, cat_brace, "{", "}")
            if not cat_block:
                continue
            tiles = [(int(m.group(1)), m.group(2))
                     for m in _TILE_RECORD_RE.finditer(cat_block)]
            if tiles:
                cats[cat_name] = sorted(tiles)
        if cats:
            out[sub_name] = cats
    return out


def parse_ice_edges() -> dict[str, list[tuple[int, str]]]:
    """Returns {"Primary_Role": [(tile_id, center), ...]} from IceTileEdges.js.

    Tiles are grouped by `<Primary>_<Role>` (e.g. `Snow_Variant`, `Ice_Combo`)
    rather than by `center`. The center class is preserved per-tile for use as
    the stampName. Tiles missing the new taxonomy fields are skipped.
    """
    if not ICE_EDGES_JS.exists():
        return {}
    text = ICE_EDGES_JS.read_text(encoding="utf-8")
    out: dict[str, list[tuple[int, str]]] = {}
    for m in _ICE_TILE_RECORD_RE.finditer(text):
        tid = int(m.group(1))
        center = m.group(2)
        primary = m.group(3)
        role = m.group(4)
        key = f"{primary[:1].upper()}{primary[1:]}_{role[:1].upper()}{role[1:]}"
        out.setdefault(key, []).append((tid, center))
    for k in out:
        out[k].sort()
    return out


def pascal_case(name: str) -> str:
    """Canonical group-name form: PascalCase, no separators.

    `quicksand` -> `Quicksand`; `dark_grass` -> `DarkGrass`;
    `Trees` -> `Trees`. Empty/whitespace input returns ''.
    """
    if not name:
        return ""
    parts = re.split(r"[\s_\-/]+", name.strip())
    return "".join(p[:1].upper() + p[1:] for p in parts if p)


# Tile IDs <SUB_VARIANT_SPLIT[biome] are shared between sub-tilesets;
# >= split they diverge. Used so the tagger doesn't require duplicate
# tagging in sub1 for entries already authored in sub0.
SUB_VARIANT_SPLIT = {"Jungle": 240}


def _stamp_max_id(stamp) -> int:
    m = -1
    for row in stamp or []:
        for x in row or []:
            if isinstance(x, int) and x > m:
                m = x
    return m


def inherited_groups_for(set_key: str) -> list[dict]:
    """Sub0 groups whose stamps all fit in the shared-band tile range,
    surfaced read-only into the matching sub1 tileset view.

    Only meaningful for biomes that ship multiple sub-tilesets (currently
    Jungle). Returns [] for sub0 keys or biomes with no split.
    """
    parts = set_key.split("/", 1)
    if len(parts) != 2:
        return []
    biome, variant = parts
    if "sub1" not in variant.lower():
        return []
    split = SUB_VARIANT_SPLIT.get(biome)
    if split is None:
        return []

    if not OUTPUT.exists():
        return []
    try:
        payload = json.loads(OUTPUT.read_text(encoding="utf-8"))
    except Exception:
        return []

    sub0_key = next(
        (k for k in payload.get("sets", {})
         if k.startswith(f"{biome}/") and "sub0" in k.lower()),
        None,
    )
    if not sub0_key:
        return []

    out: list[dict] = []
    for g in payload["sets"].get(sub0_key, []):
        keep_idx = [i for i, s in enumerate(g.get("stamps", []))
                    if 0 <= _stamp_max_id(s) < split]
        if not keep_idx:
            continue
        copy: dict = {
            "name": g.get("name", ""),
            "description": g.get("description", ""),
            "stamps": [g["stamps"][i] for i in keep_idx],
            "kind": g.get("kind", ""),
            "source": f"{biome}/sub0 (shared band <{split})",
            "inherited": True,
        }
        for key in ("stampNames", "stampRoles", "stampDestroyed"):
            arr = g.get(key)
            if isinstance(arr, list):
                copy[key] = [arr[i] if i < len(arr) else None
                             for i in keep_idx]
        out.append(copy)
    return out


def directional_groups_for(set_key: str) -> list[dict]:
    """Read-only auto-imported groups for the given tileset key.

    Each tile becomes a 1x1 stamp; the tile's `center` field is exposed as the
    parallel `stampNames` entry. Groups are flagged `readonly: true` and `kind:
    "directional"` so the UI can render and persist them differently.
    """
    parts = set_key.split("/", 1)
    if len(parts) != 2:
        return []
    biome, sub_dir = parts
    sub_lower = sub_dir.lower()

    groups: list[dict] = []
    if biome == "Jungle":
        if "sub0" in sub_lower:
            which = "sub0"
        elif "sub1" in sub_lower:
            which = "sub1"
        else:
            return []
        sub_data = parse_jungle_edges().get(which, {})
        for category in sorted(sub_data):
            tiles = sub_data[category]
            groups.append({
                "name": pascal_case(category),
                "description": f"Auto-imported from JungleTileEdges.js ({which}). Read-only.",
                "stamps": [[[tid]] for (tid, _) in tiles],
                "stampNames": [center for (_, center) in tiles],
                "kind": "directional",
                "source": "JungleTileEdges.js",
                "readonly": True,
            })
    elif biome == "Ice":
        edges = parse_ice_edges()
        for group_key in sorted(edges):
            entries = edges[group_key]
            groups.append({
                "name": group_key,
                "description": f"Auto-imported from IceTileEdges.js ({group_key}). Read-only.",
                "stamps": [[[tid]] for (tid, _) in entries],
                "stampNames": [center for (_, center) in entries],
                "kind": "directional",
                "source": "IceTileEdges.js",
                "readonly": True,
            })
    return groups


# ---------------------------------------------------------------------------
# HIT / BHT lookup (per-tile collision + terrain-feature metadata)
# ---------------------------------------------------------------------------

# Cached file bytes — reloaded only if mtime changes.
_DATA_CACHE: dict[str, tuple[float, bytes]] = {}


def _load_data(path: Path) -> bytes | None:
    if not path.exists():
        return None
    mtime = path.stat().st_mtime
    cached = _DATA_CACHE.get(str(path))
    if cached and cached[0] == mtime:
        return cached[1]
    data = path.read_bytes()
    _DATA_CACHE[str(path)] = (mtime, data)
    return data


def _files_for(set_key: str) -> dict[str, Path] | None:
    parts = set_key.split("/", 1)
    if len(parts) != 2:
        return None
    biome, sub_dir = parts
    pfx = BIOME_PREFIX.get(biome)
    if not pfx:
        return None
    sub_lower = sub_dir.lower()
    if "sub0" in sub_lower:
        sub_short = "sub0"
    elif "sub1" in sub_lower:
        sub_short = "sub1"
    else:
        return None
    return {
        "base_hit": DATA_DIR / f"{pfx}base.hit",
        "sub_hit":  DATA_DIR / f"{pfx}{sub_short}.hit",
        "base_bht": DATA_DIR / f"{pfx}base.bht",
        "sub_bht":  DATA_DIR / f"{pfx}{sub_short}.bht",
    }


def tile_meta(set_key: str, tile_id: int) -> dict | None:
    """Return decoded HIT word + BHT 8x8 mask for the given tile."""
    files = _files_for(set_key)
    if not files:
        return None
    # Tiles 0..239 from base.*, 240+ from sub.* (matches MapRuntime.cpp split).
    use_sub = tile_id >= 240
    hit_path = files["sub_hit"] if use_sub else files["base_hit"]
    bht_path = files["sub_bht"] if use_sub else files["base_bht"]
    hit_bytes = _load_data(hit_path)
    bht_bytes = _load_data(bht_path)
    if hit_bytes is None and bht_bytes is None:
        return None

    local_id = tile_id - 240 if use_sub else tile_id

    out: dict = {
        "tile_id": tile_id,
        "source": "sub" if use_sub else "base",
        "hit_path": str(hit_path.relative_to(REPO)) if hit_path.exists() else None,
        "bht_path": str(bht_path.relative_to(REPO)) if bht_path.exists() else None,
    }

    if hit_bytes is not None:
        off = local_id * 2
        if off + 1 < len(hit_bytes):
            word = (hit_bytes[off] << 8) | hit_bytes[off + 1]
            primary = word & 0x0F
            secondary = (word >> 4) & 0x0F
            dual = (word & 0x8000) != 0
            out["hit"] = {
                "word": word,
                "hex": f"0x{word:04X}",
                "primary": primary,
                "primary_name": TERRAIN_FEATURE_NAMES.get(primary, f"?{primary}"),
                "secondary": secondary,
                "secondary_name": TERRAIN_FEATURE_NAMES.get(secondary, f"?{secondary}"),
                "dual": dual,
                "raw_high": (word >> 8) & 0xFF,
            }

    if bht_bytes is not None:
        off = local_id * 8
        if off + 8 <= len(bht_bytes):
            rows = []
            for r in range(8):
                byte = bht_bytes[off + r]
                # Engine: `TilePixel = 7 - pX; if (Row & (1 << TilePixel))` —
                # column 0 (leftmost) is bit 7 (MSB), column 7 is bit 0 (LSB).
                # Source: Source/Map/MapRuntime.cpp:710-723.
                rows.append([(byte >> (7 - i)) & 1 for i in range(8)])
            out["bht"] = {"grid": rows, "byte_offset": off}

    return out


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------

def load_groups() -> dict:
    if OUTPUT.exists():
        try:
            payload = json.loads(OUTPUT.read_text(encoding="utf-8"))
        except Exception:
            payload = {"sets": bootstrap_from_terrain()}
    else:
        payload = {"sets": bootstrap_from_terrain()}

    # Migrate legacy `tiles`/`shape` groups → `stamps[]` in-place.
    sets = payload.get("sets") or {}
    for key, groups in sets.items():
        if isinstance(groups, list):
            sets[key] = [migrate_group(g) for g in groups if isinstance(g, dict)]
    payload["sets"] = sets
    return payload


def save_groups(payload: dict) -> None:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")


# ---------------------------------------------------------------------------
# HTTP server
# ---------------------------------------------------------------------------

INDEX_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>TileTagger</title>
<style>
  :root {
    --bg: #1e1f22; --fg: #e6e6e6; --muted: #8a8e94;
    --panel: #2a2c30; --border: #3a3d42; --accent: #4ea3ff;
    --selected: #ffd24a; --selected-bg: rgba(255,210,74,0.18);
    --grouped: #6ce06c;
  }
  * { box-sizing: border-box; }
  html, body { margin: 0; height: 100%; background: var(--bg); color: var(--fg);
               font: 13px/1.4 -apple-system, Segoe UI, Helvetica, Arial, sans-serif; }
  #app { display: grid; grid-template-columns: minmax(0, 1fr) 320px; height: 100%; }
  header { grid-column: 1 / -1; padding: 8px 12px; background: var(--panel);
           border-bottom: 1px solid var(--border); display: flex; gap: 12px;
           align-items: center; }
  header label { color: var(--muted); }
  select, input, button, textarea { background: #1a1b1e; color: var(--fg);
                                    border: 1px solid var(--border); border-radius: 4px;
                                    padding: 4px 8px; font: inherit; }
  button { cursor: pointer; }
  button:hover { border-color: var(--accent); }
  button.primary { background: var(--accent); color: #fff; border-color: var(--accent); }
  #grid-wrap { padding: 12px; overflow: auto; min-width: 0; min-height: 0;
               display: flex; align-items: flex-start; justify-content: center; }
  /* Tile size = min(fits-width, fits-height) so 20 cols × 20 rows always fit
     the viewport. Numbers: 320 = aside width, 24 = grid-wrap padding,
     38 = 19 gaps × 2px, 50 = header height. */
  #grid { --tile-size: min(
              calc((100vw - 320px - 24px - 38px) / 20),
              calc((100vh - 50px - 24px - 38px) / 20));
          display: grid;
          grid-template-columns: repeat(20, var(--tile-size));
          grid-auto-rows: var(--tile-size);
          gap: 2px; user-select: none; }
  .tile { position: relative; background: #000; background-size: cover;
          image-rendering: pixelated; border: 2px solid transparent;
          cursor: pointer; box-sizing: border-box; }
  .tile.grouped { border-color: var(--grouped); }
  /* Per-stamp tint when its parent group is active. 8-colour cycle keyed by
     `data-stamp` (= stampIdx % 8). */
  .tile[data-stamp="0"] { border-color: #6ce06c; }
  .tile[data-stamp="1"] { border-color: #ff6b9d; }
  .tile[data-stamp="2"] { border-color: #4ea3ff; }
  .tile[data-stamp="3"] { border-color: #ffd24a; }
  .tile[data-stamp="4"] { border-color: #d6924a; }
  .tile[data-stamp="5"] { border-color: #b87aff; }
  .tile[data-stamp="6"] { border-color: #4ad6cf; }
  .tile[data-stamp="7"] { border-color: #ff7a7a; }
  /* When a specific stamp is open in the editor, glow its tiles and fade the
     rest of the group so the membership is unambiguous. */
  .tile.editing-stamp { border-color: var(--selected) !important;
                        box-shadow: 0 0 0 3px rgba(255,210,74,0.5); z-index: 1; }
  body.editing-mode .tile.grouped:not(.editing-stamp) { opacity: 0.4; }
  .tile.selected { box-shadow: 0 0 0 2px var(--selected) inset,
                               0 0 0 1px var(--selected-bg) inset; }
  .tile .id { position: absolute; bottom: 0; right: 0; font-size: 10px;
              padding: 0 3px; background: rgba(0,0,0,0.7); color: #fff;
              line-height: 1.2; pointer-events: none; border-top-left-radius: 3px; }
  .tile .gtag { position: absolute; top: 0; left: 0; font-size: 10px;
                padding: 1px 3px; background: rgba(108,224,108,0.9); color: #000;
                line-height: 1.2; pointer-events: none; max-width: 100%;
                overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
                border-bottom-right-radius: 3px; }
  #drag-rect { position: fixed; border: 1px dashed var(--accent);
               background: rgba(78,163,255,0.12); pointer-events: none; display: none; }
  /* Tile info popover (hover) */
  #tinfo { position: fixed; pointer-events: none; background: var(--panel);
           border: 1px solid var(--border); border-radius: 4px; padding: 8px;
           font-size: 12px; min-width: 180px; max-width: 280px; z-index: 100;
           display: none; box-shadow: 0 4px 12px rgba(0,0,0,0.4); }
  #tinfo .row { display: flex; justify-content: space-between; gap: 8px; }
  #tinfo .row .k { color: var(--muted); }
  #tinfo .bht { display: grid; grid-template-columns: repeat(8, 12px); gap: 1px;
                margin-top: 6px; }
  #tinfo .bht .c { width: 12px; height: 12px; background: #2c4a78; }
  #tinfo .bht .c.on { background: #d6924a; }
  #tinfo .bht-legend { font-size: 10px; color: var(--muted); margin-top: 2px; }
  /* Stamps panel — when inlined under the active group it indents and
     attaches visually to the group above it. */
  #stamps-panel { padding: 8px; background: rgba(255,210,74,0.06);
                  border: 1px solid var(--selected); border-top: none;
                  border-radius: 0 0 4px 4px; margin-top: -2px; }
  #stamps-panel > .meta:first-child { margin-bottom: 4px; }
  .stamps-list { display: flex; flex-direction: column; gap: 4px; margin-top: 6px; }
  .stamp-item { padding: 4px 6px; background: #1a1b1e; border: 1px solid var(--border);
                border-radius: 4px; display: flex; align-items: flex-start; gap: 6px;
                cursor: pointer; }
  .stamp-item:hover { border-color: var(--accent); }
  .stamp-item.editing { border-color: var(--selected); }
  .stamp-item .swatch { flex: 0 0 6px; align-self: stretch; border-radius: 3px; }
  .stamp-item .preview { display: grid; gap: 1px; background: #000; padding: 1px;
                         flex: 0 0 auto; }
  .stamp-item .preview .pcell { width: 16px; height: 16px; background-size: cover;
                                image-rendering: pixelated; background-color: #1a1b1e; }
  .stamp-item .meta { flex: 1; font-size: 11px; color: var(--muted); min-width: 0; }
  .stamp-item .ids { color: var(--fg); word-break: break-word; }
  .stamp-item .x { color: var(--muted); padding: 0 4px; cursor: pointer;
                   align-self: flex-start; font-size: 14px; line-height: 1; }
  .stamp-item .x:hover { color: #ff7a7a; }
  /* Shape editor (per-stamp) */
  #shape-editor { display: none; padding: 8px; background: #1a1b1e;
                  border: 1px solid var(--border); border-radius: 4px;
                  margin-top: 6px; }
  #shape-editor.open { display: block; }
  #shape-grid { display: grid; gap: 1px; background: #000; padding: 2px;
                margin: 6px 0; max-width: 100%; overflow: auto; }
  #shape-grid .scell { width: 28px; height: 28px; background: #222;
                       background-size: cover; image-rendering: pixelated;
                       position: relative; cursor: pointer; }
  #shape-grid .scell.empty { background: #1a1b1e; }
  #shape-grid .scell .id { position: absolute; bottom: 0; right: 0;
                           font-size: 9px; padding: 0 2px;
                           background: rgba(0,0,0,0.7); color: #fff;
                           line-height: 1; }
  #shape-json { width: 100%; min-height: 60px; font-family: monospace;
                font-size: 11px; }
  aside { background: var(--panel); border-left: 1px solid var(--border);
          padding: 12px; overflow: auto; display: flex; flex-direction: column; gap: 12px; }
  aside h3 { margin: 0 0 4px; font-size: 12px; text-transform: uppercase;
             letter-spacing: 0.06em; color: var(--muted); }
  .group-list { display: flex; flex-direction: column; gap: 4px; }
  .group-item { padding: 6px 8px; background: #1a1b1e; border: 1px solid var(--border);
                border-radius: 4px; cursor: pointer; }
  .group-item:hover { border-color: var(--accent); }
  .group-item.active { border-color: var(--selected); }
  .group-item { position: relative; }
  .group-item .name { font-weight: 600; padding-right: 22px; }
  .group-item .meta { color: var(--muted); font-size: 11px; }
  .group-item .desc { color: var(--muted); font-size: 11px; margin-top: 2px;
                      max-height: 32px; overflow: hidden; }
  .group-item .src { color: var(--accent); font-size: 10px; margin-top: 2px; }
  .group-item .gx { position: absolute; top: 4px; right: 6px; color: var(--muted);
                    font-size: 16px; line-height: 1; padding: 0 4px; cursor: pointer;
                    border-radius: 3px; }
  .group-item .gx:hover { color: #ff7a7a; background: rgba(255,122,122,0.1); }
  .stamp-item .stamp-name { color: var(--fg); font-weight: 600; font-size: 11px; }
  .stamp-item .role { font-size: 11px; padding: 2px 4px; margin-top: 2px;
                      max-width: 100%; }
  .stamp-item .destroyed { font-size: 11px; color: var(--muted); margin-top: 2px;
                           display: flex; align-items: center; gap: 4px; }
  .stamp-item .destroyed input { margin: 0; }
  .stamp-item.is-destroyed { border-color: #ff7a7a; }
  .stamp-item.is-destroyed .destroyed { color: #ff7a7a; }
  .kind-tag { display: inline-block; font-size: 10px; padding: 1px 5px;
              border-radius: 3px; background: var(--border); color: var(--fg);
              margin-left: 4px; vertical-align: middle; }
  .kind-tag.structure { background: #6e3b9a; }
  .kind-tag.decor { background: #2c4a78; }
  .kind-tag.terrain { background: #1f6b3a; }
  .kind-tag.directional { background: #8a4f00; }
  .kind-tag.inherited { background: #555; font-style: italic; }
  .group-item.inherited { opacity: 0.7; }
  .group-item.inherited.active { opacity: 1; }
  .row { display: flex; gap: 6px; align-items: center; }
  textarea { width: 100%; min-height: 60px; resize: vertical; }
  input[type=text] { width: 100%; }
  #status { color: var(--muted); margin-left: auto; }
</style>
</head>
<body>
<div id="app">
  <header>
    <label>Tileset</label>
    <select id="tileset"></select>
    <button id="reload">Reload</button>
    <span id="counts"></span>
    <span id="status"></span>
    <button id="save" class="primary">Save</button>
  </header>
  <div id="grid-wrap">
    <div id="grid"></div>
  </div>
  <aside>
    <div>
      <h3>Selected</h3>
      <div id="selected-info" class="meta">none</div>
      <div class="row" style="margin-top:6px;">
        <button id="select-clear">Clear</button>
        <button id="select-all-ungrouped">Select ungrouped</button>
      </div>
    </div>
    <div>
      <h3>New / Edit Group</h3>
      <input id="g-name" type="text" placeholder="Group name (e.g. Cliff, Trees)">
      <textarea id="g-desc" placeholder="Description"></textarea>
      <div class="row" style="margin-top:6px;">
        <label style="color: var(--muted);">Kind</label>
        <select id="g-kind">
          <option value="">(none)</option>
          <option value="structure">structure</option>
          <option value="decor">decor</option>
          <option value="terrain">terrain</option>
          <option value="directional">directional</option>
        </select>
      </div>
      <div class="row" style="margin-top:6px;">
        <button id="g-save">Save group meta</button>
        <button id="g-new">New empty group</button>
        <button id="g-delete">Delete</button>
      </div>
    </div>
    <div>
      <h3>Groups</h3>
      <div id="groups" class="group-list"></div>
    </div>
    <!-- Stamps panel — moved inline under the active group on activation. -->
    <div id="stamps-panel" style="display:none;">
      <div class="meta">A group can hold many stamps (single tiles or multi-tile shapes). Select tiles, then add as a stamp.</div>
      <div class="row" style="margin-top:6px; flex-wrap: wrap;">
        <button id="stamp-add">Add stamp from selection</button>
        <button id="stamp-add-each">Add each tile as stamp</button>
      </div>
      <div id="stamps" class="stamps-list"></div>
      <div id="shape-editor">
        <div class="meta">Editing stamp <span id="stamp-edit-idx">—</span>. Click a cell to clear it, or fill from current selection.</div>
        <div id="shape-grid"></div>
        <textarea id="shape-json" placeholder='[[89, 90], [109, 110]]'></textarea>
        <div class="row" style="margin-top:4px;">
          <button id="shape-apply-json">Apply JSON</button>
          <button id="shape-close">Close editor</button>
        </div>
      </div>
    </div>
  </aside>
</div>
<div id="drag-rect"></div>
<div id="tinfo"></div>
<script>
const $ = (q) => document.querySelector(q);
const state = {
  tileset: null,
  tiles: [],            // tile IDs available
  groups: [],           // [{name, description, stamps: [stamp...]}]  stamp = 2D rows-of-rows
  selection: new Set(), // selected tile IDs
  activeGroup: null,    // index into groups
  payload: { sets: {} },
  lastClicked: null,    // for shift-range
  metaCache: new Map(), // tile id -> meta
  editingStamp: null,   // index into groups[active].stamps being edited (or null)
};
const SHEET_COLS = 20;

// ---- stamp helpers ----
function stampTiles(stamp) {
  const out = [];
  for (const row of stamp) for (const c of row) if (typeof c === 'number') out.push(c);
  return out;
}
function groupTiles(g) {
  const ids = new Set();
  for (const s of (g.stamps || [])) for (const t of stampTiles(s)) ids.add(t);
  return [...ids].sort((a,b)=>a-b);
}
// Capture a 2D shape from a tile selection by inferring positions from sheet
// layout (SHEET_COLS-wide). Single-tile selections become a 1x1 stamp.
function captureStamp(ids) {
  if (!ids.length) return null;
  if (ids.length === 1) return [[ids[0]]];
  const rs = ids.map(id => Math.floor(id / SHEET_COLS));
  const cs = ids.map(id => id % SHEET_COLS);
  const r0 = Math.min(...rs), c0 = Math.min(...cs);
  const h = Math.max(...rs) - r0 + 1, w = Math.max(...cs) - c0 + 1;
  const grid = Array.from({length: h}, () => Array(w).fill(null));
  for (const id of ids) {
    grid[Math.floor(id / SHEET_COLS) - r0][id % SHEET_COLS - c0] = id;
  }
  return grid;
}

async function api(path, opts) {
  const r = await fetch(path, opts);
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

async function loadTilesets() {
  const sets = await api('/api/tilesets');
  const sel = $('#tileset');
  sel.innerHTML = '';
  for (const s of sets) {
    const opt = document.createElement('option');
    opt.value = s.key; opt.textContent = `${s.label} (${s.count})`;
    sel.appendChild(opt);
  }
  // Load existing groups payload
  state.payload = await api('/api/groups');
  if (sets.length) await openTileset(sets[0].key);
}

async function openTileset(key) {
  state.tileset = key;
  $('#tileset').value = key;
  state.tiles = await api(`/api/tiles?set=${encodeURIComponent(key)}`);
  const userGroups = (state.payload.sets[key] || []).map(g => ({
    name: g.name,
    description: g.description || '',
    stamps: (g.stamps || []).map(s => s.map(r => [...r])),
    stampNames: g.stampNames ? [...g.stampNames] : [],
    stampRoles: g.stampRoles ? [...g.stampRoles] : [],
    stampDestroyed: g.stampDestroyed ? [...g.stampDestroyed] : [],
    kind: g.kind || '',
    source: g.source || '',
  }));
  // Auto-seed directional groups from <Biome>TileEdges.js if they're not
  // already in TileGroups.json. They're writable from then on — the goal is
  // to get the river/quicksand/beach tile lists into TileGroups.json so a
  // later step can export per-tile pixel/BHT data per group.
  let imported = [];
  try { imported = await api(`/api/directional?set=${encodeURIComponent(key)}`); }
  catch (e) { imported = []; }
  const haveName = new Set(userGroups.map(g => g.name.toLowerCase()));
  const seeded = imported
    .filter(g => !haveName.has(g.name.toLowerCase()))
    .map(g => ({
      name: g.name,
      description: g.description || '',
      stamps: (g.stamps || []).map(s => s.map(r => [...r])),
      stampNames: g.stampNames ? [...g.stampNames] : [],
      kind: g.kind || 'directional',
      source: g.source || '',
    }));
  // Inherited groups: shared-band entries from the biome's sub0 surfaced
  // read-only into sub1 so the user doesn't need to re-tag them. Excluded
  // from save (sub1's TileGroups.json never persists these).
  let inheritedRaw = [];
  try { inheritedRaw = await api(`/api/inherited?set=${encodeURIComponent(key)}`); }
  catch (e) { inheritedRaw = []; }
  const taken = new Set([...userGroups, ...seeded].map(g => g.name.toLowerCase()));
  const inherited = inheritedRaw
    .filter(g => !taken.has(g.name.toLowerCase()))
    .map(g => ({
      name: g.name,
      description: g.description || '',
      stamps: (g.stamps || []).map(s => s.map(r => [...r])),
      stampNames: g.stampNames ? [...g.stampNames] : [],
      stampRoles: g.stampRoles ? [...g.stampRoles] : [],
      stampDestroyed: g.stampDestroyed ? [...g.stampDestroyed] : [],
      kind: g.kind || '',
      source: g.source || '',
      inherited: true,
    }));
  state.groups = [...userGroups, ...seeded, ...inherited];
  state.selection.clear();
  state.activeGroup = null;
  state.editingStamp = null;
  state.metaCache.clear();
  renderGrid();
  renderGroups();
  renderStamps();
  setStatus(`${state.tiles.length} tiles · ${userGroups.length} user · ${seeded.length} seeded · ${inherited.length} inherited from sub0`);
}

async function fetchMeta(id) {
  if (state.metaCache.has(id)) return state.metaCache.get(id);
  try {
    const m = await api(`/api/tile-meta?set=${encodeURIComponent(state.tileset)}&id=${id}`);
    state.metaCache.set(id, m);
    return m;
  } catch (e) {
    state.metaCache.set(id, null);
    return null;
  }
}

function tileGroupName(id) {
  for (const g of state.groups) {
    for (const stamp of (g.stamps || [])) {
      for (const row of stamp) if (row.includes(id)) return g.name;
    }
  }
  return null;
}

// Returns {groupIdx, stampIdx} for a tile if it belongs to the active group,
// else null. Only used to colour-tint per-stamp in the active group.
function tileStampInActiveGroup(id) {
  if (state.activeGroup == null) return null;
  const g = state.groups[state.activeGroup];
  const stamps = g.stamps || [];
  for (let si = 0; si < stamps.length; si++) {
    for (const row of stamps[si]) if (row.includes(id)) return { stampIdx: si };
  }
  return null;
}

const STAMP_PALETTE = ['#6ce06c','#ff6b9d','#4ea3ff','#ffd24a','#d6924a','#b87aff','#4ad6cf','#ff7a7a'];
// Roles for stamps in `kind: "structure"` groups. Describe a growable
// building's pieces (start/middle/end) or a non-growable single. The
// `destroyed` flag is a separate per-stamp boolean (orthogonal to role)
// so it can also apply to non-structure groups like Bridges.
const STAMP_ROLES = ['', 'single', 'start', 'middle', 'end'];

function renderGrid() {
  const grid = $('#grid');
  grid.innerHTML = '';
  document.body.classList.toggle('editing-mode', state.editingStamp != null);
  const editingTiles = (state.activeGroup != null && state.editingStamp != null)
    ? new Set(stampTiles(state.groups[state.activeGroup].stamps[state.editingStamp] || []))
    : null;
  for (const id of state.tiles) {
    const el = document.createElement('div');
    el.className = 'tile';
    el.dataset.id = id;
    el.style.backgroundImage = `url("/tile/${encodeURIComponent(state.tileset)}/${id}")`;
    const idLbl = document.createElement('span');
    idLbl.className = 'id'; idLbl.textContent = id;
    el.appendChild(idLbl);
    const g = tileGroupName(id);
    if (g) {
      el.classList.add('grouped');
      const tag = document.createElement('span');
      tag.className = 'gtag'; tag.textContent = g;
      el.appendChild(tag);
    }
    // Per-stamp tint inside the active group
    const info = tileStampInActiveGroup(id);
    if (info) el.dataset.stamp = String(info.stampIdx % STAMP_PALETTE.length);
    if (editingTiles && editingTiles.has(id)) el.classList.add('editing-stamp');
    if (state.selection.has(id)) el.classList.add('selected');
    grid.appendChild(el);
  }
  updateSelectedInfo();
}

function renderGroups() {
  const list = $('#groups');
  // Detach the stamps panel so we can re-parent it under the active group.
  // Without detach-first the moved node would be wiped by `innerHTML = ''`.
  const stampsPanel = $('#stamps-panel');
  if (stampsPanel && stampsPanel.parentNode === list) list.removeChild(stampsPanel);
  list.innerHTML = '';
  state.groups.forEach((g, i) => {
    const el = document.createElement('div');
    el.className = 'group-item'
      + (state.activeGroup === i ? ' active' : '')
      + (g.inherited ? ' inherited' : '');
    const tiles = groupTiles(g);
    const stampN = (g.stamps || []).length;
    const src = g.source
      ? `<div class="src">${escapeHtml(g.source)}</div>` : '';
    const kindTag = g.kind
      ? `<span class="kind-tag ${escapeHtml(g.kind)}">${escapeHtml(g.kind)}</span>` : '';
    const inheritedTag = g.inherited
      ? `<span class="kind-tag inherited">inherited</span>` : '';
    const deleteBtn = g.inherited
      ? '' : `<span class="gx" title="Delete group">×</span>`;
    el.innerHTML = `<div class="name">${escapeHtml(g.name)}${kindTag}${inheritedTag}</div>
                    <div class="meta">${stampN} stamp${stampN===1?'':'s'} · ${tiles.length} tiles</div>
                    <div class="desc">${escapeHtml(g.description || '')}</div>
                    ${src}
                    ${deleteBtn}`;
    if (!g.inherited) {
      el.querySelector('.gx').addEventListener('click', (e) => {
        e.stopPropagation();
        deleteGroup(i);
      });
    }
    el.addEventListener('click', () => activateGroup(i));
    el.addEventListener('contextmenu', (e) => { e.preventDefault(); deleteGroup(i); });
    list.appendChild(el);
    if (state.activeGroup === i && stampsPanel) {
      list.appendChild(stampsPanel);
      stampsPanel.style.display = '';
    }
  });
  if (state.activeGroup == null && stampsPanel) stampsPanel.style.display = 'none';
}

function activateGroup(i) {
  state.activeGroup = i;
  const g = state.groups[i];
  $('#g-name').value = g.name;
  $('#g-desc').value = g.description || '';
  $('#g-kind').value = g.kind || '';
  state.selection = new Set(groupTiles(g));
  state.editingStamp = null;
  renderGrid();
  renderGroups();
  renderStamps();
  // Bring the inlined stamps panel into view so the group + its stamps are
  // both visible without needing to hunt for them in the aside.
  const sp = $('#stamps-panel');
  if (sp && sp.style.display !== 'none') {
    sp.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }
}

function deleteGroup(i) {
  if (!confirm(`Delete group "${state.groups[i].name}"?`)) return;
  state.groups.splice(i, 1);
  if (state.activeGroup === i) { state.activeGroup = null; state.editingStamp = null; }
  renderGrid(); renderGroups(); renderStamps();
}

function updateSelectedInfo() {
  const ids = [...state.selection].sort((a,b)=>a-b);
  $('#selected-info').textContent = ids.length
    ? `${ids.length} tiles: ${ids.length > 30 ? ids.slice(0,30).join(', ') + ' ...' : ids.join(', ')}`
    : 'none';
}

function setStatus(msg) { $('#status').textContent = msg; }
function escapeHtml(s) { return String(s).replace(/[&<>"']/g, m => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m])); }
function pascalCase(s) {
  return String(s || '').trim().split(/[\s_\-/]+/)
    .filter(p => p)
    .map(p => p.charAt(0).toUpperCase() + p.slice(1))
    .join('');
}
function snakeCase(s) {
  return String(s || '').trim().split(/[\s_\-/]+/)
    .filter(p => p)
    .map(p => p.toLowerCase())
    .join('_');
}

// Returns array of warning strings for malformed variants in a group.
// A "variant" is the set of stamps sharing a non-empty stampName. Valid
// shapes: all `single` (any count) OR exactly one `start` + ≥1 `middle`
// + exactly one `end`. Destroyed stamps are skipped — destruction is
// orthogonal to role.
function validateGroupVariants(g) {
  const warnings = [];
  if (!g || !Array.isArray(g.stamps)) return warnings;
  const names = g.stampNames || [];
  const roles = g.stampRoles || [];
  const destroyed = g.stampDestroyed || [];
  const variants = new Map();
  for (let i = 0; i < g.stamps.length; i++) {
    if (destroyed[i]) continue;
    const name = (names[i] || '').trim();
    if (!name) continue;
    if (!variants.has(name)) variants.set(name, []);
    variants.get(name).push({ idx: i, role: (roles[i] || '').trim() });
  }
  for (const [name, items] of variants) {
    const counts = { single: 0, start: 0, middle: 0, end: 0, '': 0 };
    for (const it of items) counts[it.role in counts ? it.role : ''] += 1;
    const hasGrowable = counts.start || counts.middle || counts.end;
    const hasSingle = counts.single > 0;
    if (counts[''] > 0) {
      warnings.push(`${g.name}/${name}: ${counts['']} stamp(s) need a role`);
    }
    if (hasSingle && hasGrowable) {
      warnings.push(`${g.name}/${name}: mixes 'single' with start/middle/end — split into separate variants`);
      continue;
    }
    if (hasGrowable) {
      if (counts.start !== 1) warnings.push(`${g.name}/${name}: needs exactly 1 'start' (have ${counts.start})`);
      if (counts.middle < 1) warnings.push(`${g.name}/${name}: needs ≥1 'middle' (have ${counts.middle})`);
      if (counts.end !== 1) warnings.push(`${g.name}/${name}: needs exactly 1 'end' (have ${counts.end})`);
    }
  }
  return warnings;
}

// ---- selection ----
$('#grid').addEventListener('click', (e) => {
  const tile = e.target.closest('.tile');
  if (!tile) return;
  const id = parseInt(tile.dataset.id, 10);
  if (e.shiftKey && state.lastClicked != null) {
    // Rectangular grid selection: use array-index → (row, col) on the
    // SHEET_COLS-wide grid and select every cell in the bounding box.
    const a = state.tiles.indexOf(state.lastClicked);
    const b = state.tiles.indexOf(id);
    if (a >= 0 && b >= 0) {
      const ar = Math.floor(a / SHEET_COLS), ac = a % SHEET_COLS;
      const br = Math.floor(b / SHEET_COLS), bc = b % SHEET_COLS;
      const [r0, r1] = ar < br ? [ar, br] : [br, ar];
      const [c0, c1] = ac < bc ? [ac, bc] : [bc, ac];
      for (let r = r0; r <= r1; r++) {
        for (let c = c0; c <= c1; c++) {
          const idx = r * SHEET_COLS + c;
          if (idx < state.tiles.length) state.selection.add(state.tiles[idx]);
        }
      }
    }
  } else if (e.ctrlKey || e.metaKey) {
    if (state.selection.has(id)) state.selection.delete(id);
    else state.selection.add(id);
  } else {
    state.selection.clear();
    state.selection.add(id);
  }
  state.lastClicked = id;
  renderGrid();
});

// ---- hover info popover ----
const tinfo = $('#tinfo');
let hoverTimer = null;
function showInfo(meta, x, y) {
  if (!meta) { tinfo.style.display = 'none'; return; }
  const h = meta.hit, b = meta.bht;
  let html = `<div class="row"><span class="k">Tile</span><span>${meta.tile_id} <small>(${meta.source})</small></span></div>`;
  if (h) {
    html += `<div class="row"><span class="k">HIT</span><span>${h.hex}</span></div>`;
    html += `<div class="row"><span class="k">Primary</span><span>${h.primary_name} (${h.primary})</span></div>`;
    if (h.dual || h.secondary !== 0) {
      html += `<div class="row"><span class="k">Secondary</span><span>${h.secondary_name} (${h.secondary})${h.dual ? ' · dual' : ''}</span></div>`;
    }
  } else {
    html += `<div class="row"><span class="k">HIT</span><span>—</span></div>`;
  }
  if (b) {
    html += `<div class="bht">`;
    for (const row of b.grid) for (const cell of row) {
      html += `<div class="c${cell ? ' on' : ''}"></div>`;
    }
    html += `</div><div class="bht-legend">BHT mask · orange = secondary, blue = primary</div>`;
  }
  tinfo.innerHTML = html;
  tinfo.style.display = 'block';
  // Position: right of cursor, flip if clipping
  const r = tinfo.getBoundingClientRect();
  const px = (x + 16 + r.width > window.innerWidth) ? x - r.width - 8 : x + 16;
  const py = Math.min(y + 8, window.innerHeight - r.height - 8);
  tinfo.style.left = px + 'px';
  tinfo.style.top = py + 'px';
}
$('#grid').addEventListener('mouseover', (e) => {
  const tile = e.target.closest('.tile');
  if (!tile) return;
  const id = parseInt(tile.dataset.id, 10);
  clearTimeout(hoverTimer);
  hoverTimer = setTimeout(async () => {
    const meta = await fetchMeta(id);
    showInfo(meta, e.clientX, e.clientY);
  }, 80);
});
$('#grid').addEventListener('mousemove', (e) => {
  if (tinfo.style.display === 'block') {
    const r = tinfo.getBoundingClientRect();
    const px = (e.clientX + 16 + r.width > window.innerWidth) ? e.clientX - r.width - 8 : e.clientX + 16;
    const py = Math.min(e.clientY + 8, window.innerHeight - r.height - 8);
    tinfo.style.left = px + 'px';
    tinfo.style.top = py + 'px';
  }
});
$('#grid').addEventListener('mouseleave', () => {
  clearTimeout(hoverTimer);
  tinfo.style.display = 'none';
});

// ---- stamps panel ----
function renderStamps() {
  const list = $('#stamps');
  list.innerHTML = '';
  if (state.activeGroup == null) {
    renderShapeEditor();
    return;
  }
  const g = state.groups[state.activeGroup];
  (g.stamps || []).forEach((stamp, si) => {
    const el = document.createElement('div');
    el.className = 'stamp-item' + (state.editingStamp === si ? ' editing' : '');
    const cols = Math.max(1, ...stamp.map(r => r.length));
    const swatch = document.createElement('div');
    swatch.className = 'swatch';
    swatch.style.background = STAMP_PALETTE[si % STAMP_PALETTE.length];
    const preview = document.createElement('div');
    preview.className = 'preview';
    preview.style.gridTemplateColumns = `repeat(${cols}, 16px)`;
    for (let r = 0; r < stamp.length; r++) {
      for (let c = 0; c < cols; c++) {
        const id = stamp[r][c];
        const pc = document.createElement('div');
        pc.className = 'pcell';
        if (id != null) {
          pc.style.backgroundImage = `url("/tile/${encodeURIComponent(state.tileset)}/${id}")`;
        }
        preview.appendChild(pc);
      }
    }
    const meta = document.createElement('div');
    meta.className = 'meta';
    const idsList = stampTiles(stamp);
    meta.innerHTML = `<div class="ids">#${si} · ${idsList.join(', ') || '(empty)'}</div>
                      <div>${stamp.length}×${cols}</div>`;
    // Per-stamp variant picker — stampNames acts as the variant tag, so
    // multiple stamps with the same name form one bridge/wall/etc. with
    // start/middle/end pieces. Available for all kinds so directional/jump
    // groups can label per-stamp orientation (down/left/up/right).
    if (!g.inherited) {
      if (!Array.isArray(g.stampNames)) g.stampNames = [];
      const existingVariants = Array.from(new Set(
        (g.stampNames || []).map(n => (n || '').trim()).filter(n => n))).sort();
      const currentVariant = (g.stampNames[si] || '').trim();
      const vSel = document.createElement('select');
      vSel.className = 'role';
      const optBlank = document.createElement('option');
      optBlank.value = ''; optBlank.textContent = '(variant)';
      if (!currentVariant) optBlank.selected = true;
      vSel.appendChild(optBlank);
      for (const v of existingVariants) {
        const opt = document.createElement('option');
        opt.value = v; opt.textContent = v;
        if (v === currentVariant) opt.selected = true;
        vSel.appendChild(opt);
      }
      const optNew = document.createElement('option');
      optNew.value = '__new__'; optNew.textContent = '+ New variant…';
      vSel.appendChild(optNew);
      vSel.addEventListener('click', (e) => e.stopPropagation());
      vSel.addEventListener('change', () => {
        if (vSel.value === '__new__') {
          const raw = prompt('Variant name (snake_case)', '');
          if (!raw) { vSel.value = currentVariant; return; }
          g.stampNames[si] = snakeCase(raw);
        } else {
          g.stampNames[si] = vSel.value;
        }
        renderStamps();
      });
      meta.appendChild(vSel);
    }
    // Per-stamp role picker for structure groups (Barracks/Hut/Bunker etc.).
    if (g.kind === 'structure') {
      if (!Array.isArray(g.stampRoles)) g.stampRoles = [];
      const role = g.stampRoles[si] || '';
      const sel = document.createElement('select');
      sel.className = 'role';
      for (const r of STAMP_ROLES) {
        const opt = document.createElement('option');
        opt.value = r; opt.textContent = r || '(role)';
        if (r === role) opt.selected = true;
        sel.appendChild(opt);
      }
      sel.addEventListener('click', (e) => e.stopPropagation());
      sel.addEventListener('change', () => { g.stampRoles[si] = sel.value; });
      meta.appendChild(sel);
    }
    // Universal "destroyed" flag — orthogonal to role so it applies to
    // bridges (non-structures with destroyed variants) and to destroyed
    // structure pieces alike.
    if (!Array.isArray(g.stampDestroyed)) g.stampDestroyed = [];
    const isDestroyed = !!g.stampDestroyed[si];
    if (isDestroyed) el.classList.add('is-destroyed');
    const dWrap = document.createElement('label');
    dWrap.className = 'destroyed';
    const dBox = document.createElement('input');
    dBox.type = 'checkbox';
    dBox.checked = isDestroyed;
    dBox.addEventListener('click', (e) => e.stopPropagation());
    dBox.addEventListener('change', () => {
      g.stampDestroyed[si] = dBox.checked;
      renderStamps();
    });
    dWrap.append(dBox, document.createTextNode('destroyed'));
    meta.appendChild(dWrap);
    const x = document.createElement('div');
    x.className = 'x'; x.textContent = '×'; x.title = 'Delete stamp';
    x.addEventListener('click', (e) => {
      e.stopPropagation();
      g.stamps.splice(si, 1);
      if (Array.isArray(g.stampNames)) g.stampNames.splice(si, 1);
      if (Array.isArray(g.stampRoles)) g.stampRoles.splice(si, 1);
      if (Array.isArray(g.stampDestroyed)) g.stampDestroyed.splice(si, 1);
      if (state.editingStamp === si) state.editingStamp = null;
      else if (state.editingStamp != null && state.editingStamp > si) state.editingStamp--;
      renderGrid(); renderGroups(); renderStamps();
    });
    el.append(swatch, preview, meta, x);
    el.addEventListener('click', () => {
      state.editingStamp = state.editingStamp === si ? null : si;
      renderGrid(); renderStamps();
    });
    list.appendChild(el);
  });
  renderShapeEditor();
}

function renderShapeEditor() {
  const ed = $('#shape-editor');
  const grid = $('#shape-grid');
  const ta = $('#shape-json');
  const idxLabel = $('#stamp-edit-idx');
  if (state.activeGroup == null || state.editingStamp == null) {
    ed.classList.remove('open');
    grid.innerHTML = '';
    ta.value = '';
    if (idxLabel) idxLabel.textContent = '—';
    return;
  }
  const stamp = state.groups[state.activeGroup].stamps[state.editingStamp];
  if (!stamp) { ed.classList.remove('open'); return; }
  ed.classList.add('open');
  if (idxLabel) idxLabel.textContent = String(state.editingStamp);
  const cols = Math.max(1, ...stamp.map(r => r.length));
  grid.style.gridTemplateColumns = `repeat(${cols}, 28px)`;
  grid.innerHTML = '';
  for (let r = 0; r < stamp.length; r++) {
    for (let c = 0; c < cols; c++) {
      const id = stamp[r][c];
      const cell = document.createElement('div');
      cell.className = 'scell' + (id == null ? ' empty' : '');
      if (id != null) {
        cell.style.backgroundImage = `url("/tile/${encodeURIComponent(state.tileset)}/${id}")`;
        const lbl = document.createElement('span');
        lbl.className = 'id'; lbl.textContent = id;
        cell.appendChild(lbl);
      }
      cell.addEventListener('click', () => {
        if (stamp[r][c] != null) { stamp[r][c] = null; }
        else {
          const used = new Set();
          for (const row of stamp) for (const v of row) if (v != null) used.add(v);
          const next = [...state.selection].sort((a,b)=>a-b).find(t => !used.has(t));
          if (next != null) stamp[r][c] = next;
        }
        renderStamps(); renderGrid();
      });
      grid.appendChild(cell);
    }
  }
  ta.value = JSON.stringify(stamp);
}

$('#stamp-add').addEventListener('click', () => {
  if (state.activeGroup == null) { alert('Select or create a group first'); return; }
  if (state.selection.size === 0) { alert('Select tiles first'); return; }
  const ids = [...state.selection].sort((a,b)=>a-b);
  const stamp = captureStamp(ids);
  if (!stamp) return;
  const g = state.groups[state.activeGroup];
  g.stamps.push(stamp);
  if (Array.isArray(g.stampNames)) g.stampNames.push('');
  if (Array.isArray(g.stampRoles)) g.stampRoles.push('');
  if (Array.isArray(g.stampDestroyed)) g.stampDestroyed.push(false);
  state.editingStamp = g.stamps.length - 1;
  renderGrid(); renderGroups(); renderStamps();
});

$('#stamp-add-each').addEventListener('click', () => {
  if (state.activeGroup == null) { alert('Select or create a group first'); return; }
  if (state.selection.size === 0) { alert('Select tiles first'); return; }
  const ids = [...state.selection].sort((a,b)=>a-b);
  const g = state.groups[state.activeGroup];
  for (const id of ids) {
    g.stamps.push([[id]]);
    if (Array.isArray(g.stampNames)) g.stampNames.push('');
    if (Array.isArray(g.stampRoles)) g.stampRoles.push('');
    if (Array.isArray(g.stampDestroyed)) g.stampDestroyed.push(false);
  }
  state.editingStamp = null;
  renderGrid(); renderGroups(); renderStamps();
});

$('#shape-apply-json').addEventListener('click', () => {
  if (state.activeGroup == null || state.editingStamp == null) return;
  try {
    const parsed = JSON.parse($('#shape-json').value);
    if (!Array.isArray(parsed) || !parsed.every(r => Array.isArray(r))) {
      throw new Error('Expected 2D array');
    }
    state.groups[state.activeGroup].stamps[state.editingStamp] = parsed;
    renderStamps(); renderGrid();
  } catch (e) {
    alert('Invalid JSON: ' + e.message);
  }
});

$('#shape-close').addEventListener('click', () => {
  state.editingStamp = null;
  renderStamps();
});

// ---- box drag ----
const dragRect = $('#drag-rect');
let dragStart = null;
let dragAdditive = false;
$('#grid').addEventListener('mousedown', (e) => {
  if (e.target.closest('.tile')) return; // click handles tile mousedown
  if (e.button !== 0) return;
  dragStart = { x: e.clientX, y: e.clientY };
  dragAdditive = e.ctrlKey || e.metaKey || e.shiftKey;
  dragRect.style.left = e.clientX + 'px';
  dragRect.style.top = e.clientY + 'px';
  dragRect.style.width = '0px'; dragRect.style.height = '0px';
  dragRect.style.display = 'block';
  e.preventDefault();
});
window.addEventListener('mousemove', (e) => {
  if (!dragStart) return;
  const x = Math.min(e.clientX, dragStart.x);
  const y = Math.min(e.clientY, dragStart.y);
  const w = Math.abs(e.clientX - dragStart.x);
  const h = Math.abs(e.clientY - dragStart.y);
  dragRect.style.left = x + 'px'; dragRect.style.top = y + 'px';
  dragRect.style.width = w + 'px'; dragRect.style.height = h + 'px';
});
window.addEventListener('mouseup', (e) => {
  if (!dragStart) return;
  const r = dragRect.getBoundingClientRect();
  if (!dragAdditive) state.selection.clear();
  document.querySelectorAll('.tile').forEach(t => {
    const tr = t.getBoundingClientRect();
    if (tr.right > r.left && tr.left < r.right &&
        tr.bottom > r.top && tr.top < r.bottom) {
      state.selection.add(parseInt(t.dataset.id, 10));
    }
  });
  dragRect.style.display = 'none';
  dragStart = null;
  renderGrid();
});

// ---- buttons ----
$('#tileset').addEventListener('change', (e) => openTileset(e.target.value));
$('#reload').addEventListener('click', () => openTileset(state.tileset));
$('#select-clear').addEventListener('click', () => { state.selection.clear(); renderGrid(); });
$('#select-all-ungrouped').addEventListener('click', () => {
  state.selection.clear();
  for (const id of state.tiles) if (!tileGroupName(id)) state.selection.add(id);
  renderGrid();
});

$('#g-save').addEventListener('click', () => {
  const raw = $('#g-name').value.trim();
  const name = pascalCase(raw);
  if (!name) { alert('Group name required'); return; }
  if (name !== raw) $('#g-name').value = name;
  const desc = $('#g-desc').value.trim();
  const kind = $('#g-kind').value;
  if (state.activeGroup != null) {
    const g = state.groups[state.activeGroup];
    g.name = name; g.description = desc; g.kind = kind;
  } else {
    const existing = state.groups.findIndex(g => g.name.toLowerCase() === name.toLowerCase());
    if (existing >= 0) {
      state.groups[existing].name = name;
      state.groups[existing].description = desc;
      state.groups[existing].kind = kind;
      state.activeGroup = existing;
    } else {
      state.groups.push({ name, description: desc, kind, stamps: [] });
      state.activeGroup = state.groups.length - 1;
    }
  }
  renderGrid(); renderGroups(); renderStamps();
  setStatus(`Saved group meta "${name}" (not yet persisted to disk)`);
});

$('#g-kind').addEventListener('change', () => {
  if (state.activeGroup == null) return;
  const g = state.groups[state.activeGroup];
  if (g.inherited) { $('#g-kind').value = g.kind || ''; return; }
  g.kind = $('#g-kind').value;
  renderGroups();
  setStatus(`Updated kind for "${g.name}" (click Save to persist)`);
});

$('#g-name').addEventListener('change', () => {
  if (state.activeGroup == null) return;
  const g = state.groups[state.activeGroup];
  if (g.inherited) { $('#g-name').value = g.name; return; }
  const raw = $('#g-name').value.trim();
  const name = pascalCase(raw);
  if (!name) { $('#g-name').value = g.name; return; }
  if (name !== raw) $('#g-name').value = name;
  if (state.groups.some((og, i) => i !== state.activeGroup
        && !og.inherited && og.name.toLowerCase() === name.toLowerCase())) {
    alert('Group name already exists');
    $('#g-name').value = g.name;
    return;
  }
  g.name = name;
  renderGroups();
});

$('#g-desc').addEventListener('change', () => {
  if (state.activeGroup == null) return;
  const g = state.groups[state.activeGroup];
  if (g.inherited) { $('#g-desc').value = g.description || ''; return; }
  g.description = $('#g-desc').value.trim();
});

$('#g-new').addEventListener('click', () => {
  state.groups.push({ name: 'NewGroup', description: '', kind: '', stamps: [] });
  state.activeGroup = state.groups.length - 1;
  state.editingStamp = null;
  $('#g-name').value = 'NewGroup';
  $('#g-desc').value = '';
  $('#g-kind').value = '';
  renderGrid(); renderGroups(); renderStamps();
});

$('#g-delete').addEventListener('click', () => {
  if (state.activeGroup == null) { alert('No group selected'); return; }
  deleteGroup(state.activeGroup);
});

$('#save').addEventListener('click', async () => {
  const allWarnings = [];
  for (const g of state.groups) {
    if (g.inherited) continue;
    allWarnings.push(...validateGroupVariants(g));
  }
  if (allWarnings.length) {
    const ok = confirm('Variant warnings (save anyway?):\n\n' + allWarnings.join('\n'));
    if (!ok) { setStatus('Save cancelled — fix variant warnings or confirm to save anyway'); return; }
  }
  // Strip transient state-only fields before persisting. Inherited groups
  // are owned by the biome's sub0 and must never be saved into sub1.
  state.payload.sets[state.tileset] = state.groups.filter(g => !g.inherited).map(g => {
    const out = {
      name: g.name,
      description: g.description || '',
      stamps: g.stamps,
    };
    if (Array.isArray(g.stampNames) && g.stampNames.some(n => n)) out.stampNames = g.stampNames;
    if (Array.isArray(g.stampRoles) && g.stampRoles.some(r => r)) out.stampRoles = g.stampRoles;
    if (Array.isArray(g.stampDestroyed) && g.stampDestroyed.some(d => d)) out.stampDestroyed = g.stampDestroyed;
    if (g.kind) out.kind = g.kind;
    if (g.source) out.source = g.source;
    return out;
  });
  await api('/api/groups', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(state.payload),
  });
  setStatus(`Saved to Run/Scripts/Tools/TileGroups.json at ${new Date().toLocaleTimeString()}`);
});

window.addEventListener('keydown', (e) => {
  if (e.target.matches('input, textarea, select')) return;
  if (e.key === 'Escape') { state.selection.clear(); renderGrid(); }
  if ((e.ctrlKey || e.metaKey) && e.key === 's') { e.preventDefault(); $('#save').click(); }
});

loadTilesets();
</script>
</body>
</html>
"""


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        sys.stderr.write(f"[tile-tagger] {fmt % args}\n")

    def _send_json(self, status: int, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(self, status: int, content_type: str, body: bytes):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        # Disable browser caching so HTML/CSS/JS edits show on plain reload.
        self.send_header("Cache-Control", "no-store, must-revalidate")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "0")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        if u.path == "/" or u.path == "/index.html":
            self._send_bytes(200, "text/html; charset=utf-8", INDEX_HTML.encode("utf-8"))
            return
        if u.path == "/api/tilesets":
            self._send_json(200, list_tilesets()); return
        if u.path == "/api/tiles":
            qs = urllib.parse.parse_qs(u.query)
            key = (qs.get("set", [""])[0]).strip()
            self._send_json(200, list_tiles(key)); return
        if u.path == "/api/groups":
            self._send_json(200, load_groups()); return
        if u.path == "/api/directional":
            qs = urllib.parse.parse_qs(u.query)
            key = (qs.get("set", [""])[0]).strip()
            self._send_json(200, directional_groups_for(key)); return
        if u.path == "/api/inherited":
            qs = urllib.parse.parse_qs(u.query)
            key = (qs.get("set", [""])[0]).strip()
            self._send_json(200, inherited_groups_for(key)); return
        if u.path == "/api/tile-meta":
            qs = urllib.parse.parse_qs(u.query)
            key = (qs.get("set", [""])[0]).strip()
            try:
                tid = int(qs.get("id", ["-1"])[0])
            except ValueError:
                self._send_json(400, {"error": "id must be int"}); return
            meta = tile_meta(key, tid)
            if meta is None:
                self._send_json(404, {"error": "no data for tileset"}); return
            self._send_json(200, meta); return
        if u.path.startswith("/tile/"):
            # /tile/<biome>/<sub>/<id>
            rest = u.path[len("/tile/"):]
            parts = urllib.parse.unquote(rest).rsplit("/", 1)
            if len(parts) != 2 or not parts[1].isdigit():
                self.send_error(404); return
            key, tid = parts
            tile_path = TILE_ROOT / key / f"Tile{int(tid):03d}.png"
            if not tile_path.exists():
                # try non-zero-padded
                tile_path = TILE_ROOT / key / f"Tile{int(tid)}.png"
            if not tile_path.exists():
                self.send_error(404); return
            self._send_bytes(200, "image/png", tile_path.read_bytes())
            return
        self.send_error(404)

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        if u.path == "/api/groups":
            length = int(self.headers.get("Content-Length", "0"))
            data = self.rfile.read(length).decode("utf-8")
            try:
                payload = json.loads(data)
            except Exception as e:
                self._send_json(400, {"error": str(e)}); return
            save_groups(payload)
            self._send_json(200, {"ok": True, "path": str(OUTPUT.relative_to(REPO))})
            return
        self.send_error(404)


class ReuseAddrTCPServer(socketserver.TCPServer):
    allow_reuse_address = True


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()

    server = ReuseAddrTCPServer(("127.0.0.1", args.port), Handler)
    url = f"http://127.0.0.1:{args.port}/"
    print(f"TileTagger listening on {url}")
    print(f"  Tile root: {TILE_ROOT.relative_to(REPO)}")
    print(f"  Output:    {OUTPUT.relative_to(REPO)}")
    print("Ctrl-C to stop.")
    if not args.no_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
        server.shutdown()


if __name__ == "__main__":
    main()
