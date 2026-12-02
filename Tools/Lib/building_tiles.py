"""Per-biome building tile-ID sets.

Sourced from Documentation/TileGroups.json, populated by
[Tools/Build/ImportStructures.py] from Run/Scripts/Common/Structures/*. We pull
the Hut, Bunker, Barracks groups for each biome and flatten their stamps into a
plain ID set.
"""

from __future__ import annotations

import json
from functools import lru_cache

from cf1_loader import repo_root, tilegroups_path

# CF1 biome prefix → TileGroups.json set name (sub0 only — sub1 is a redress).
_BIOME_TO_SET = {
    "ice": "Ice/Amiga_sub0",
    "jun": "Jungle/Amiga_sub0",
    "des": "Desert/Amiga_sub0",
    "int": "Interior/Amiga_sub0",
    "mar": "Moors/Amiga_sub0",
}

_BUILDING_GROUPS = {"Hut", "Bunker", "Barracks"}


@lru_cache(maxsize=None)
def _load_tilegroups() -> dict:
    return json.loads(tilegroups_path().read_text(encoding="utf-8"))


def building_tiles(prefix: str) -> set[int]:
    """Flat set of tile IDs that are part of a Hut/Bunker/Barracks structure."""
    set_name = _BIOME_TO_SET.get(prefix)
    if not set_name:
        return set()
    data = _load_tilegroups()
    groups = data.get("sets", {}).get(set_name, [])
    out: set[int] = set()
    for grp in groups:
        if grp.get("name") not in _BUILDING_GROUPS:
            continue
        for stamp in grp.get("stamps", []):
            for row in stamp:
                for tile in row:
                    if tile is None:
                        continue
                    out.add(int(tile))
    return out
