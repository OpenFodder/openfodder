"""List tile IDs not covered by any existing classification source.

Reports per biome (Jungle, Ice) which tile IDs in 0..MAX have no class
in any of:
  - Run/Scripts/Common/Terrain.js (Tiles, Mainland, Borderland)
  - Run/Scripts/MapGen/Terrain/Smoothing/Data/{Ice,Jungle}TileEdges.js
  - Run/Scripts/MapGen/Terrain/Smoothing/Data/{Ice,Jungle}Data.js
  - Run/Scripts/Common/Structures/{Barracks,Bunker,Hut}.js

Usage:
    python Tools/ListUnclassifiedTiles.py
"""

import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent

TILE_DIRS = {
    "Jungle": REPO / "MapDumps" / "Terrain" / "Jungle" / "AmigaAction_sub0",
    "Ice": REPO / "MapDumps" / "Terrain" / "Ice" / "AmigaTheOne_sub0",
}

# Tile ID at which a biome's sub-tilesets diverge.
# Below this index sub0 and sub1 share artwork; from here up they differ
# (different building / decor artwork at the same tile IDs).
SUB_VARIANT_SPLIT = {
    "Jungle": 240,
}


def tile_count(d: Path, fallback: int = 399) -> int:
    if not d.is_dir():
        return fallback

    files = [f for f in d.iterdir() if re.match(r"^Tile\d+\.png$", f.name)]
    return len(files) if files else fallback


def read(rel: str) -> str:
    return (REPO / rel).read_text(encoding="utf-8")


def edge_ids(text: str) -> set[int]:
    return {int(m.group(1)) for m in re.finditer(r'"(\d+)"\s*:\s*\{', text)}


def data_tile_ids(text: str) -> set[int]:
    """All `tile: "NNN"` and bare integers used as tile refs."""
    ids = set()
    ids.update(int(m.group(1)) for m in re.finditer(r'tile:\s*"(\d+)"', text))
    ids.update(int(m.group(1)) for m in re.finditer(r'tiles:\s*\[(\d+)', text))

    for arr in re.finditer(r"\[\s*([\d,\s]+)\s*\]", text):
        for tok in arr.group(1).split(","):
            tok = tok.strip()
            if tok.isdigit():
                n = int(tok)
                if 0 <= n <= 999:
                    ids.add(n)

    return ids


def struct_tile_ids(texts: list[str], biome: str) -> set[int]:
    ids = set()
    block_re = re.compile(
        rf"Structures\.{biome}\.\w+\s*=\s*\{{(.*?)^\}};",
        re.DOTALL | re.MULTILINE,
    )
    triplet_re = re.compile(r"\[\s*-?\d+\s*,\s*-?\d+\s*,\s*(\d{1,4})\s*\]")

    for text in texts:
        for blk in block_re.finditer(text):
            for m in triplet_re.finditer(blk.group(1)):
                n = int(m.group(1))
                if 0 <= n <= 999:
                    ids.add(n)

    return ids


def classify(biome: str) -> dict[str, set[int]]:
    sources: dict[str, set[int]] = {}

    if biome == "Jungle":
        sources["TerrainJs_Tiles"] = {326, 167, 123, 82}
    elif biome == "Ice":
        sources["TerrainJs_Tiles"] = {100, 0, 170}

    sources["TerrainJs_Mainland"] = {0, 20, 40, 18, 19}
    sources["TerrainJs_Borderland"] = {123, 124, 68, 240, 365}

    terrain_text = read("Run/Scripts/Common/Terrain.js")
    biome_block = re.search(
        rf"\b{biome}:\s*\{{(.*?)^\t\}},",
        terrain_text,
        re.DOTALL | re.MULTILINE,
    )
    if biome_block:
        block_text = biome_block.group(1)
        # Sub-block must close at the matching `}` followed by an optional comma
        # at the same indentation as the per-biome block (one tab deeper).
        for sub in re.finditer(r"\b(Sub\d):\s*\{(.*?)^\t\t\}", block_text, re.DOTALL | re.MULTILINE):
            sub_name, sub_body = sub.group(1), sub.group(2)
            # Strip JS line comments so inline `// note` doesn't truncate arrays.
            sub_body = re.sub(r"//[^\n]*", "", sub_body)
            # Sub block contains only tile-related fields (palettes + nested
            # row-of-row stamps). Grab every integer literal — they're all tile
            # IDs. `null` placeholders for empty stamp cells are skipped.
            sub_ids = {int(m) for m in re.findall(r"\b(\d+)\b", sub_body)}
            if sub_ids:
                sources[f"TerrainJs_{sub_name}_Decor"] = sub_ids

    edges = read(f"Run/Scripts/MapGen/Terrain/Smoothing/Data/{biome}TileEdges.js")
    sources[f"{biome}TileEdges"] = edge_ids(edges)

    data = read(f"Run/Scripts/MapGen/Terrain/Smoothing/Data/{biome}Data.js")
    sources[f"{biome}Data"] = data_tile_ids(data)

    barracks = read("Run/Scripts/Common/Structures/Barracks.js")
    bunker = read("Run/Scripts/Common/Structures/Bunker.js")
    hut = read("Run/Scripts/Common/Structures/Hut.js")
    sources[f"Structures_{biome}"] = struct_tile_ids([barracks, bunker, hut], biome)

    return sources


def to_ranges(nums: list[int]) -> list[str]:
    if not nums:
        return []

    out, start, prev = [], nums[0], nums[0]

    for n in nums[1:]:
        if n == prev + 1:
            prev = n
            continue
        out.append(str(start) if start == prev else f"{start}-{prev}")
        start = prev = n

    out.append(str(start) if start == prev else f"{start}-{prev}")
    return out


def report(biome: str, sources: dict[str, set[int]], total: int,
           label: str | None = None, restrict_range: range | None = None) -> dict:
    known: set[int] = set()
    for ids in sources.values():
        known.update(ids)

    rng = restrict_range if restrict_range is not None else range(total)
    missing = sorted(i for i in rng if i not in known)
    name = label or biome

    print(f"\n=== {name} (tiles {rng.start}..{rng.stop - 1}) ===")
    print(f"Range size: {len(rng)}")
    print(f"Classified by at least one source (within range): "
          f"{sum(1 for i in rng if i in known)}")
    print(f"Unclassified: {len(missing)}")
    print(f"\nSource coverage (full classification set):")
    for key, ids in sources.items():
        print(f"  {key}: {len(ids)} tiles")
    print(f"\nUnclassified IDs ({len(missing)} tiles):")
    print(f"  Compact ranges: {', '.join(to_ranges(missing))}")
    print(f"  Full list: {', '.join(map(str, missing))}")

    return {
        "biome": name,
        "range_start": rng.start,
        "range_stop": rng.stop,
        "known_count": sum(1 for i in rng if i in known),
        "unclassified_count": len(missing),
        "unclassified_ids": missing,
        "unclassified_ranges": to_ranges(missing),
        "source_coverage": {k: sorted(v) for k, v in sources.items()},
    }


def main() -> None:
    results = {}

    for biome in ("Jungle", "Ice"):
        sources = classify(biome)
        total = tile_count(TILE_DIRS[biome])
        split = SUB_VARIANT_SPLIT.get(biome)

        if split is None or split >= total:
            results[biome.lower()] = report(biome, sources, total)
            continue

        # Sub0 owns the existing classification (sources targeted authored sub0
        # artwork). Sub1 reuses 0..split for shared art and is *entirely
        # unclassified* from split..total because those IDs hold different art
        # there.
        sub0_label = f"{biome} sub0"
        sub1_shared_label = f"{biome} sub1 (shared 0..{split - 1})"
        sub1_distinct_label = f"{biome} sub1 (distinct {split}..{total - 1})"

        results[f"{biome.lower()}_sub0"] = report(
            biome, sources, total, label=sub0_label)
        results[f"{biome.lower()}_sub1_shared"] = report(
            biome, sources, total, label=sub1_shared_label,
            restrict_range=range(0, split))
        results[f"{biome.lower()}_sub1_distinct"] = report(
            biome, {}, total, label=sub1_distinct_label,
            restrict_range=range(split, total))

    out = REPO / "Documentation" / "UnclassifiedTiles.json"
    out.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\nWrote {out.relative_to(REPO)}")


if __name__ == "__main__":
    main()
