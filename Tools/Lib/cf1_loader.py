"""Shared CF1 .map binary loader.

Used by Tools/Analysis/* and Tools/Corpus/*. The .map file format:
  0x00..0x02  3-byte ASCII biome prefix (jun / ice / des / int / mar)
  0x00..0x0A  base tileset filename
  0x10..0x1A  sub tileset filename
  0x54..0x55  big-endian uint16 width
  0x56..0x57  big-endian uint16 height
  0x60..      big-endian uint16 tile body (width*height words)

The runtime engine endian-swaps the body in-place at load time, but reading the
file directly we keep big-endian.
"""

from __future__ import annotations

import struct
from pathlib import Path

PREFIX_TO_BIOME = {
    "jun": "Jungle",
    "ice": "Ice",
    "des": "Desert",
    "int": "Interior",
    "mar": "Moon",
    "mor": "Moors",
}

CLIFF_TILES: dict[str, set[int]] = {
    "jun": {89, 90, 91, 92,
            109, 110, 111, 112, 113, 114,
            129, 130, 131, 132, 133, 134,
            149, 150, 151, 152, 153, 154,
            169, 170, 171, 172, 173, 174,
            189, 190, 191, 192, 193, 194,
            213, 214},
    "ice": {120, 121, 122, 123, 124, 125, 126, 127,
            140, 141, 142, 143, 144, 145, 146, 147,
            160, 161, 162, 163, 164, 165, 166, 167,
            180, 181, 182, 183, 184, 185, 186, 187,
            200, 201, 202, 203, 204, 205, 206, 207,
            168, 188, 208, 228,
            169, 189, 209, 229},
    "des": {80, 81, 82, 83, 84, 85,
            100, 101, 102, 103, 104, 105,
            120, 121, 122, 123, 124, 125,
            140, 141, 142, 143, 144, 145,
            160, 161, 162, 163, 164, 165,
            180, 181, 182, 183, 184, 185,
            200, 201, 202, 203, 204, 205},
}


def _read_c_string(data: bytes, offset: int, length: int) -> str:
    chunk = data[offset:offset + length]
    return chunk.split(b"\0", 1)[0].decode("ascii", errors="replace").lower()


def load_map(path: Path) -> dict | None:
    """Read a CF1 .map. Returns None if the file isn't a recognised map.

    Result keys: prefix, biome, base, sub, sub_variant, width, height, tiles
    (list[list[int]] of raw big-endian tile words; mask with 0x1FF to get the
    tile ID).
    """
    data = Path(path).read_bytes()
    if len(data) < 0x60:
        return None

    tag = data[:3].decode("ascii", errors="replace").lower()
    if tag not in PREFIX_TO_BIOME:
        return None

    base = _read_c_string(data, 0x00, 11)
    sub = _read_c_string(data, 0x10, 11)
    sub_variant = ""
    if "sub0" in sub:
        sub_variant = "sub0"
    elif "sub1" in sub:
        sub_variant = "sub1"

    width = struct.unpack(">H", data[0x54:0x56])[0]
    height = struct.unpack(">H", data[0x56:0x58])[0]

    expected = width * height * 2
    if 0x60 + expected > len(data):
        return None

    tiles: list[list[int]] = []
    off = 0x60
    for _ in range(height):
        row: list[int] = []
        for _ in range(width):
            tile = struct.unpack(">H", data[off:off + 2])[0]
            row.append(tile)
            off += 2
        tiles.append(row)

    return {"prefix": tag, "biome": PREFIX_TO_BIOME[tag],
            "base": base, "sub": sub, "sub_variant": sub_variant,
            "width": width, "height": height, "tiles": tiles}


def find_cliff_clusters(world: dict) -> list[dict]:
    """Group adjacent cliff tiles into 4-connected clusters."""
    cliff_set = CLIFF_TILES.get(world["prefix"], set())
    tiles = world["tiles"]
    width = world["width"]
    height = world["height"]
    visited = [[False] * width for _ in range(height)]
    clusters: list[dict] = []

    for sy in range(height):
        for sx in range(width):
            if visited[sy][sx]:
                continue
            tile = tiles[sy][sx]
            if (tile & 0x1FF) not in cliff_set:
                visited[sy][sx] = True
                continue

            cells: list[tuple[int, int, int]] = []
            stack = [(sx, sy)]
            visited[sy][sx] = True
            while stack:
                x, y = stack.pop()
                cells.append((x, y, tiles[y][x] & 0x1FF))
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = x + dx, y + dy
                    if nx < 0 or ny < 0 or nx >= width or ny >= height:
                        continue
                    if visited[ny][nx]:
                        continue
                    if (tiles[ny][nx] & 0x1FF) not in cliff_set:
                        continue
                    visited[ny][nx] = True
                    stack.append((nx, ny))

            xs = [c[0] for c in cells]
            ys = [c[1] for c in cells]
            clusters.append({
                "cells": cells,
                "minX": min(xs), "maxX": max(xs),
                "minY": min(ys), "maxY": max(ys),
                "count": len(cells),
            })

    return clusters


def repo_root() -> Path:
    """Resolve the repo root from anywhere under Tools/."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "Run").is_dir() and (parent / "Tools").is_dir():
            return parent
    raise RuntimeError(f"Could not find repo root from {here}")


def tilegroups_path() -> Path:
    """Canonical location of the tile-group source of truth.

    Moved 2026-05-30 from the untracked Documentation/ into the tracked
    Run/Scripts submodule so the committed Common/Generated/*.js files are
    reproducible from a fresh clone. All tools that read or write TileGroups.json
    resolve it through this helper.
    """
    return repo_root() / "Run" / "Scripts" / "Tools" / "TileGroups.json"
