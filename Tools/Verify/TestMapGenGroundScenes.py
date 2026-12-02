"""Read native GroundSceneContracts output and check original atlas semantics.

Generate the report with Tests/MapGenGroundSceneContracts.js through
RegenerateRandomMap.ps1 first. This tool never evaluates generator JavaScript.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Tools" / "Lib"))
sys.path.insert(0, str(ROOT / "Tools" / "Build"))
from tile_semantics import build_semantics
import BuildIcePixelTable as pixels


def verify(report: Path, grass_report: Path | None = None) -> dict:
    data = json.loads(report.read_text(encoding="utf-8-sig"))
    assert data["ok"] and len(data["samples"]) >= 26
    if grass_report:
        grass = json.loads(grass_report.read_text(encoding="utf-8-sig"))
        assert grass["ok"] and len(grass["samples"]) >= 12
        assert all(not sample["ice"] for sample in grass["samples"])
        data["samples"].extend(grass["samples"])
    semantics = {key: build_semantics(*key) for key in
                 (("jun", "sub0"), ("jun", "sub1"), ("ice", "sub0"))}
    atlas = pixels.load_blk(str(ROOT / "Run/Data/Amiga/ICEBASE.BLK"))
    checked = 0
    for patch in data["samples"]:
        tiles, width, height = patch["tiles"], patch["width"], patch["height"]
        assert len(tiles) == width and all(len(col) == height for col in tiles)
        variants = [("ice", "sub0")] if patch["ice"] else [("jun", "sub0"), ("jun", "sub1")]
        for key in variants:
            for column in tiles:
                for tile in column:
                    hit = semantics[key].hit(tile)
                    assert hit and hit.engine_walkable, (key, tile, "blocked")
                    allowed = {0, 2, 7, 8} if patch["ice"] else {0, 2, 7}
                    assert set(hit.feature_counts) <= allowed, (key, tile, hit.feature_counts)
                    checked += 1
        if patch["ice"]:
            # Paint excludes the outer frame. Every facing edge of the actual
            # painted footprint must therefore join ordinary untouched snow.
            edges = []
            for x in range(1, width-1):
                edges.append(pixels.tile_pixels(atlas, tiles[x][1])[0])
                edges.append(pixels.tile_pixels(atlas, tiles[x][height-2])[-1])
            for y in range(1, height-1):
                edges.append([row[0] for row in pixels.tile_pixels(atlas, tiles[1][y])])
                edges.append([row[-1] for row in pixels.tile_pixels(atlas, tiles[width-2][y])])
            for edge in edges:
                assert sum(pixels.classify_pixel(value) != "snow" for value in edge) <= 2, edge
    return {"ok": True, "patches": len(data["samples"]), "tileChecks": checked,
            "iceOuterBorders": "snow", "waterOrHazardSubtiles": 0}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path,
                        default=ROOT / "Run/mapgen_ground_scene_contracts.json")
    parser.add_argument("--grass-report", type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.report, args.grass_report)))
