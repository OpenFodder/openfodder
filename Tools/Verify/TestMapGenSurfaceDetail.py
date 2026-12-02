"""Reader-only contract for the runtime SurfaceDetail stamp whitelist.

This test reads the runtime whitelists and checks every subtile against the
Jungle sub0/sub1 and Ice HIT/BHT tables. Ice rock borders are also checked
against the original tile pixels. It does not generate or render maps.
"""

from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Tools" / "Lib"))
sys.path.insert(0, str(ROOT / "Tools" / "Build"))

from tile_semantics import build_semantics, load_tilegroups  # noqa: E402
import BuildIcePixelTable as ice_pixels  # noqa: E402


def runtime_stamps() -> list[list[int]]:
    source = (ROOT / "Run" / "Scripts" / "MapGen" / "Terrain" /
              "SurfaceDetail.js").read_text(encoding="utf-8")
    match = re.search(r"Stamps:\s*(\[[\s\S]*?\]),\s*Ground:", source)
    if not match:
        raise AssertionError("SurfaceDetail.Stamps was not found")
    value = json.loads(match.group(1))
    if not isinstance(value, list) or not value:
        raise AssertionError("SurfaceDetail.Stamps is empty")
    return value


def runtime_ice_stamps() -> list[list[int]]:
    source = (ROOT / "Run" / "Scripts" / "MapGen" / "Terrain" /
              "SurfaceDetail.js").read_text(encoding="utf-8")
    match = re.search(r"IceStamps:\s*(\[[\s\S]*?\]),\s*IceGround:", source)
    if not match:
        raise AssertionError("SurfaceDetail.IceStamps was not found")
    value = json.loads(match.group(1))
    if not isinstance(value, list) or not value:
        raise AssertionError("SurfaceDetail.IceStamps is empty")
    return value


def runtime_ice_ground() -> list[int]:
    source = (ROOT / "Run" / "Scripts" / "MapGen" / "Terrain" /
              "SurfaceDetail.js").read_text(encoding="utf-8")
    match = re.search(r"IceGround:\s*(\[[^\]]*\])", source)
    if not match:
        raise AssertionError("SurfaceDetail.IceGround was not found")
    return json.loads(match.group(1))


class SurfaceDetailSemanticsTests(unittest.TestCase):
    def test_stamps_are_complete_authored_art(self) -> None:
        groups = load_tilegroups()["sets"]["Jungle/Amiga_sub0"]
        authored = [stamp for group in groups if group["name"] in ("Brush", "Shrubs")
                    for stamp in group["stamps"]]
        for stamp in runtime_stamps():
            self.assertIn([stamp], authored)

    def test_runtime_stamps_are_complete_integer_matrices(self) -> None:
        for stamp in runtime_stamps():
            # Runtime represents each complete horizontal stamp as one flat
            # row: [84] or [28, 29].
            self.assertIsInstance(stamp, list)
            self.assertTrue(stamp)
            self.assertTrue(all(isinstance(tile, int) for tile in stamp))

    def test_every_runtime_subtile_is_dry_and_engine_walkable(self) -> None:
        stamps = runtime_stamps()
        for variant in ("sub0", "sub1"):
            semantics = build_semantics("jun", variant)
            for stamp in stamps:
                for tile_id in stamp:
                    hit = semantics.hit(tile_id)
                    self.assertIsNotNone(
                        hit, f"{variant} tile {tile_id} has no HIT/BHT record"
                    )
                    self.assertTrue(hit.engine_walkable,
                                    f"{variant} tile {tile_id} is not engine-walkable")
                    self.assertTrue(hit.dry_passable,
                                    f"{variant} tile {tile_id} is not dry-passable")

    def test_ice_stamps_are_complete_authored_rock_art(self) -> None:
        groups = load_tilegroups()["sets"]["Ice/Amiga_sub0"]
        authored = [stamp for group in groups if group["name"] == "Rocks"
                    for stamp in group["stamps"]]
        for stamp in runtime_ice_stamps():
            self.assertIn([stamp], authored)

    def test_ice_stamps_are_dry_and_engine_walkable(self) -> None:
        semantics = build_semantics("ice", "sub0")
        for stamp in runtime_ice_stamps():
            for tile_id in stamp:
                hit = semantics.hit(tile_id)
                self.assertIsNotNone(hit, f"ice tile {tile_id} has no HIT/BHT record")
                self.assertTrue(hit.engine_walkable,
                                f"ice tile {tile_id} is not engine-walkable")
                self.assertTrue(hit.dry_passable,
                                f"ice tile {tile_id} is not dry-passable")

    def test_ice_rock_outer_edges_match_snow_background(self) -> None:
        blk = ice_pixels.load_blk(str(ROOT / "Run" / "Data" / "Amiga" / "ICEBASE.BLK"))
        self.assertEqual(runtime_ice_ground(), [0, 1])
        semantics = build_semantics("ice", "sub0")
        for tile_id in runtime_ice_ground():
            hit = semantics.hit(tile_id)
            self.assertIsNotNone(hit)
            self.assertTrue(hit.engine_walkable and hit.dry_passable,
                            f"snow background tile {tile_id} is not dry and walkable")
            pixels = ice_pixels.tile_pixels(blk, tile_id)
            edges = (pixels[0], [row[-1] for row in pixels], pixels[-1],
                     [row[0] for row in pixels])
            non_snow = sum(ice_pixels.classify_pixel(pixel) != "snow"
                           for edge in edges for pixel in edge)
            self.assertLessEqual(non_snow, 6,
                                 f"snow background tile {tile_id} has {non_snow}/64 non-snow border pixels")
        for stamp in runtime_ice_stamps():
            self.assertEqual(len(stamp), 1, "snow-detail rocks must remain single-tile stamps")
            pixels = ice_pixels.tile_pixels(blk, stamp[0])
            edges = (pixels[0], [row[-1] for row in pixels], pixels[-1],
                     [row[0] for row in pixels])
            non_snow = sum(ice_pixels.classify_pixel(pixel) != "snow"
                           for edge in edges for pixel in edge)
            self.assertLessEqual(non_snow, 6,
                                 f"ice rock {stamp[0]} has {non_snow}/64 non-snow border pixels")


if __name__ == "__main__":
    unittest.main()
