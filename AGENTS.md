# OpenFodder Agent Notes

Quick reference for AI agents and humans working in this repo. `Run/` contains
the game/runtime data; `Tools/` contains renderers, binary map readers, build
scripts, and analysis scripts.

## Repository Layout

- `Source/` - C++ engine, compiled to `openfodder.exe`.
  - `Source/Platform/` - Amiga, PC, 3DO, and SNES resource, graphics, and sound implementations.
- `Run/` - runtime data and JS map-generation scripts.
  - `Run/Scripts/MapGen/` - generator implementation loaded by the executable.
  - `Run/Data/Amiga/` - base/sub `.blk` tilesets and palettes used by renderers.
  - `Run/random.map` - default generated random map output.
- `MapDumps/` - rendered PNG output, gitignored.
- `Tools/` - helper scripts that inspect files or invoke the executable.

## Standard Pipeline

1. Edit JS in `Run/Scripts/MapGen/...` or C++ in `Source/...`.
2. Generate through the real executable path:
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File Tools/Pipeline/RegenerateRandomMap.ps1 -Seed 3156408432 -Profile grammar_ice
   ```
   `RegenerateRandomMap.ps1` runs `Run/openfodder.exe --random-save random`
   with `--headless` by default. It does not call WSH/JScript or patch tile
   data by hand.
3. Render the generated map:
   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File Tools/Pipeline/RenderMapWithTileIds.ps1 -MapPath Run/random.map
   ```
   Output: `MapDumps/<campaign-from-parent-dir>/<map>.tiles.png`.

## Tool Policy

- Do not add WSH/JScript tools under `Tools/`.
- Do not invoke `cscript` for MapGen debugging or generation.
- If a generated random map is needed, use `openfodder.exe` via
  `Tools/Pipeline/RegenerateRandomMap.ps1`.
- Keep `Tools/` scripts as file readers, renderers, exporters, corpus scanners,
  or wrappers around the executable.

## Useful Tools

### Pipeline

| Tool | Purpose |
|---|---|
| `Tools/Pipeline/RegenerateRandomMap.ps1` | Run `openfodder.exe` headlessly and save `Run/random.map`. |
| `Tools/Pipeline/RenderMapWithTileIds.ps1` | Render any `.map` to PNG with tile IDs or coordinates overlaid. |
| `Tools/Pipeline/MapToCharMap.py` | Convert an existing map to a charmap for analysis. |
| `Tools/Pipeline/InspectCells.py` | Inspect tile/charmap cells in a rectangular region. |

### Build / Regen

| Tool | Purpose |
|---|---|
| `Tools/Build/BuildIcePixelTable.py` | Decode ice tiles to per-tile pixel data. |
| `Tools/Build/BuildIceTreeTileData.py` | Build ice tree runtime data from tile tags and pixel data. |
| `Tools/Build/BuildIceEdgeTable.py` | Build ice edge-table data from tile pixels. |
| `Tools/Build/EmitIceBmRules.py` | Emit ice bm-mask rule data. |
| `Tools/Build/TileTagger.py` | Manual tile-group tagging UI. |

### Render / Inspect

| Tool | Purpose |
|---|---|
| `Tools/Render/ExportTerrainTiles.ps1` | Export individual terrain tiles as PNGs. |
| `Tools/Render/DumpTilePixels.ps1` | Dump per-tile palette-index pixels. |
| `Tools/Render/CropMapCells.ps1` | Crop a rendered map region. |
| `Tools/Render/InspectIceMapTiles.ps1` | Inspect ice map tile inventory. |

### Corpus / Lib

| Tool | Purpose |
|---|---|
| `Tools/Corpus/CorpusStats.py` | Compute corpus statistics from shipped maps. |
| `Tools/Lib/cf1_loader.py` | Shared CF1 `.map` loader. |
| `Tools/Lib/tile_classes.py` | Tile class lookups from generated runtime data. |
| `Tools/Lib/RncUnpack.ps1` | RNC decompression helper for renderers. |

## Conventions

- Ice seed currently used for debugging: `3156408432`.
- Charmap symbols: `.` water, `~` bank, `W` wet, `#` ground, `+` path, `T` tree.
- Ice tree/canopy debugging should inspect the executable-saved `.map`, not a
  separately evaluated JS harness.
- `Run/` is a git submodule; JS edits show up as a submodule diff in the parent
  repo.
