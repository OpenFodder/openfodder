"""Seed Documentation/TileGroups.json from live Structures/*.js files.

Inverse of ExportTileGroups.py: reads Run/Scripts/Common/Structures/{Hut,
Bunker,Barracks}.js, parses each `Structures.<Biome>.<Name> = { Struct: ... }`
block, and adds a `kind: "structure"` group under `<Biome>/Amiga_sub0` for
every (biome, name) pair not already present in the tagger data.

Existing groups are never touched — the importer only fills holes. Sprite
overlays (`Types`) are skipped; sprites stay hand-authored.

Usage:
    python Tools/ImportStructures.py [--dry-run]
"""

import argparse
import ast
import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
SRC_DIR = REPO / "Run" / "Scripts" / "Common" / "Structures"
DEST = REPO / "Run" / "Scripts" / "Tools" / "TileGroups.json"

STRUCTURE_FILES = ["Hut.js", "Bunker.js", "Barracks.js"]
DEFAULT_VARIANT = "Amiga_sub0"

BLOCK_RE = re.compile(
    r"Structures\.(?P<biome>\w+)\.(?P<name>\w+)\s*=\s*\{",
    re.MULTILINE,
)


def strip_comments(text):
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    text = re.sub(r"//[^\n]*", "", text)
    return text


def find_matching(text, start, open_ch, close_ch):
    """Given the index of an opening bracket, return index just past its match."""
    depth = 0
    i = start
    while i < len(text):
        c = text[i]
        if c == open_ch:
            depth += 1
        elif c == close_ch:
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    raise ValueError(f"unmatched {open_ch}")


def extract_struct_array(block_body):
    m = re.search(r"\bStruct\s*:\s*\[", block_body)
    if not m:
        return None
    start = m.end() - 1
    end = find_matching(block_body, start, '[', ']')
    return block_body[start:end]


def triplets_to_stamp(triplets):
    """[[c,r,t], ...] -> rows-of-rows grid with None for missing cells."""
    if not triplets:
        return []
    max_c = max(t[0] for t in triplets)
    max_r = max(t[1] for t in triplets)
    grid = [[None] * (max_c + 1) for _ in range(max_r + 1)]
    for c, r, tile in triplets:
        grid[r][c] = tile
    return grid


def parse_structures(text):
    """[(biome, name, [stamp, ...]), ...] from one Structures JS file."""
    text = strip_comments(text)
    out = []
    for match in BLOCK_RE.finditer(text):
        biome = match.group('biome')
        name = match.group('name')
        body_start = match.end() - 1  # position of opening {
        body_end = find_matching(text, body_start, '{', '}')
        body = text[body_start + 1:body_end - 1]
        struct_arr_text = extract_struct_array(body)
        if not struct_arr_text:
            continue
        try:
            struct = ast.literal_eval(struct_arr_text)
        except (ValueError, SyntaxError) as e:
            print(f"  WARN: could not parse Struct for {biome}.{name}: {e}")
            continue
        stamps = [triplets_to_stamp(variant) for variant in struct]
        out.append((biome, name, stamps))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true",
                    help="Print plan without writing")
    args = ap.parse_args()

    payload = json.loads(DEST.read_text(encoding="utf-8"))
    sets = payload.setdefault("sets", {})

    parsed = []
    for fname in STRUCTURE_FILES:
        path = SRC_DIR / fname
        if not path.exists():
            print(f"  skip {fname}: not found")
            continue
        text = path.read_text(encoding="utf-8")
        for biome, name, stamps in parse_structures(text):
            parsed.append((biome, name, stamps, fname))

    added = 0
    skipped = 0
    for biome, name, stamps, fname in parsed:
        set_key = f"{biome}/{DEFAULT_VARIANT}"
        groups = sets.setdefault(set_key, [])
        existing = next((g for g in groups
                         if g["name"].lower() == name.lower()), None)
        if existing is not None:
            print(f"  skip {set_key} / {name} "
                  f"(exists, {len(existing.get('stamps', []))} stamp(s))")
            skipped += 1
            continue
        groups.append({
            "name": name,
            "description":
                f"Imported from Run/Scripts/Common/Structures/{fname}",
            "kind": "structure",
            "stamps": stamps,
        })
        print(f"  add  {set_key} / {name} ({len(stamps)} stamp(s))")
        added += 1

    if args.dry_run:
        print(f"\nDry run: would add {added} group(s), skip {skipped}.")
        return
    if added == 0:
        print("\nNothing to add.")
        return
    DEST.write_text(json.dumps(payload, indent=2) + "\n",
                    encoding="utf-8")
    print(f"\nWrote {DEST.relative_to(REPO)}: "
          f"+{added} group(s), {skipped} unchanged.")


if __name__ == "__main__":
    main()
