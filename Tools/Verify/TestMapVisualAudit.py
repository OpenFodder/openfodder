"""Synthetic contract tests for :mod:`Tools.Analysis.MapVisualAudit`.

These tests deliberately use tiny in-memory worlds.  They exercise the audit
rules without requiring the game executable, map files, or the terrain assets.
"""

from __future__ import annotations

import sys
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path


ANALYSIS_DIR = Path(__file__).resolve().parents[1] / "Analysis"
if str(ANALYSIS_DIR) not in sys.path:
    sys.path.insert(0, str(ANALYSIS_DIR))

from MapVisualAudit import (Edge, audit_world, group_findings, load_catalog,
                            load_authored_evidence, _AUTHORED_EVIDENCE,
                            _group_overview_html)  # noqa: E402
from IceVisualAudit import audit_ice


def tile(center: str, edges: dict[str, str] | None = None) -> Edge:
    """Make a tile with all four sides carrying the semantic centre by default."""
    glyph = {"darkgrass": "G", "lightgrass": "G", "water": "W", "sand": "S"}.get(center, center)
    sides = {side: glyph * 16 for side in ("N", "E", "S", "W")}
    if edges:
        sides.update({side: value * 16 if len(value) == 1 else value for side, value in edges.items()})
    return Edge(center=center, edges=sides)


def world(width: int, height: int, values: list[int], prefix: str = "jun") -> dict:
    assert len(values) == width * height
    return {
        "prefix": prefix,
        "sub_variant": "sub1",
        "width": width,
        "height": height,
        "tiles": [values[y * width:(y + 1) * width] for y in range(height)],
    }


def rules(result: dict) -> set[str]:
    return {finding["rule"] for finding in result["findings"]}


class MapVisualAuditTests(unittest.TestCase):
    def test_group_findings_merges_masked_directed_joins_and_limits_samples(self):
        def finding(x, y, tile_ids=(1, 2)):
            return {"rule": "shoreline_edge_mismatch", "severity": "review",
                    "classification": "unexpected", "direction": "E",
                    "tiles": list(tile_ids), "x": x, "y": y,
                    "neighbour": [x + 1, y]}

        results = [
            {"map": "/maps/b.map", "tileset": "jun/sub1",
             "findings": [dict(finding(8, 2), evidence=[{"map": "corpus.map", "x": 1}]),
                          dict(finding(3, 1), evidence=[{"map": "corpus.map", "x": 1}])]},
            {"map": "/maps/a.map", "tileset": "jun/sub1",
             "findings": [dict(finding(4, 0, (1 | 0x200, 2)), evidence=[{"map": "other.map", "x": 2}])]},
        ]
        report = group_findings(results)
        self.assertEqual(report["groupCount"], 1)
        group = report["groups"][0]
        self.assertEqual(group["count"], 3)
        self.assertEqual([m["name"] for m in group["maps"]], ["a.map", "b.map"])
        self.assertEqual(group["tiles"], [1, 2])
        self.assertEqual(group["corpusEvidence"], [{"map": "corpus.map", "x": 1},
                                                    {"map": "other.map", "x": 2}])
        self.assertEqual(len(group["samples"]), 3)
        self.assertEqual([(s["map"], s["x"], s["y"]) for s in group["samples"]],
                         [("a.map", 4, 0), ("b.map", 3, 1), ("b.map", 8, 2)])

    def test_group_findings_keeps_direction_atlas_and_severity_separate(self):
        def finding(direction, severity="review", classification="unexpected"):
            return {"rule": "shoreline_edge_mismatch", "severity": severity,
                    "classification": classification, "direction": direction,
                    "tiles": [1, 2], "x": 1, "y": 1}

        result = {"map": "/maps/a.map", "tileset": "jun/sub1", "findings": [
            finding("E"), finding("S"), finding("E", "error"),
        ]}
        result2 = {"map": "/maps/b.map", "tileset": "jun/sub0",
                   "findings": [finding("E")]}
        report = group_findings([result, result2])
        self.assertEqual(report["groupCount"], 4)
        self.assertEqual([g["count"] for g in report["groups"]], [1, 1, 1, 1])
        self.assertEqual([(g["atlas"], g["direction"], g["severity"])
                          for g in report["groups"]], [
                              ("jun/sub1", "E", "error"),
                              ("jun/sub0", "E", "review"),
                              ("jun/sub1", "E", "review"),
                              ("jun/sub1", "S", "review"),
                          ])

    def test_group_findings_preserves_absolute_paths_and_bounds_evidence(self):
        def item(path, x, evidence):
            return {"map": path, "tileset": "ice/sub0", "findings": [{
                "rule": "ice_missing_shore_apron", "severity": "error",
                "classification": "review", "direction": "E", "tiles": [1, 2],
                "x": x, "y": 2, "evidence": evidence}]}

        evidence = [{"map": f"m{i}.map", "x": i} for i in range(5)]
        report = group_findings([item("/one/same.map", 4, evidence),
                                 item("/two/same.map", 5, evidence)])
        group = report["groups"][0]
        self.assertEqual([m["path"] for m in group["maps"]],
                         [str(Path("/one/same.map").resolve()),
                          str(Path("/two/same.map").resolve())])
        self.assertEqual([s["mapPath"] for s in group["samples"]],
                         [str(Path("/one/same.map").resolve()),
                          str(Path("/two/same.map").resolve())])
        self.assertEqual(len(group["corpusEvidence"]), 3)

    def test_group_overview_links_finding_anchor_and_existing_crop(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            (output / "crops").mkdir()
            map_path = str((output / "saved.map").resolve())
            crop = output / "crops" / "saved_4_2.png"
            crop.write_bytes(b"crop")
            report = group_findings([{"map": map_path, "tileset": "ice/sub0",
                "findings": [{"rule": "ice_missing_shore_apron", "severity": "error",
                    "classification": "review", "direction": "E", "tiles": [1, 2],
                    "x": 4, "y": 2}]}])
            html = _group_overview_html(report, output)
            self.assertIn('href="#finding-0-0"', html)
            self.assertIn('href="crops/saved_4_2.png"', html)

    def test_ice_shore_apron_is_required_on_both_axes(self):
        catalog = {0: tile("snow", {s: "S" for s in "NESW"}),
                   1: tile("shallow", {s: "e" for s in "NESW"}),
                   2: tile("ice", {s: "I" for s in "NESW"})}
        for width, height in ((2, 1), (1, 2)):
            for values in ([0, 1], [1, 0]):
                w = world(width, height, values, "ice")
                w["sub_variant"] = "sub0"
                findings = audit_ice(w, catalog)
                self.assertEqual(len(findings), 1)
                self.assertEqual(findings[0]["severity"], "error")
        w = world(3, 1, [0, 2, 1], "ice")
        w["sub_variant"] = "sub0"
        self.assertEqual(audit_ice(w, catalog), [])

    def test_ice_unknown_and_small_corner_contacts_are_not_errors(self):
        catalog = {0: tile("snow", {s: "S" for s in "NESW"}),
                   1: tile("shallow", {s: "eeeeSSSSSSSSSSSS" for s in "NESW"})}
        w = world(3, 1, [0, 1, 999], "ice")
        w["sub_variant"] = "sub0"
        self.assertEqual(audit_ice(w, catalog), [])

    def test_long_ice_canopy_strip_requires_vertical_support(self):
        catalog = {0: tile("snow", {s: "S" for s in "NESW"})}
        w = world(7, 3, [0]*7 + [0, 195, 197 | 0x200, 198, 197, 0, 0] + [0]*7, "ice")
        w["sub_variant"] = "sub0"
        findings = audit_ice(w, catalog)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["bounds"], [1, 1, 4, 1])
        self.assertEqual(findings[0]["rule"], "ice_unsupported_canopy_strip")
        # Real trunk/body tiles below provide support, even without edge data.
        w["tiles"][2][2] = 190
        self.assertEqual(audit_ice(w, catalog), [])

    def test_ice_canopy_unknown_neighbours_and_map_edges_are_not_certified(self):
        catalog = {0: tile("snow", {s: "S" for s in "NESW"})}
        w = world(5, 3, [197]*5 + [0, 197, 197, 197, 0] + [999]*5, "ice")
        w["sub_variant"] = "sub0"
        self.assertEqual(audit_ice(w, catalog), [])

    def test_corpus_evidence_keeps_findings_and_errors(self):
        catalog = {1: tile("darkgrass"), 2: tile("water")}
        w = world(2, 1, [1, 2])
        samples = [{"map":"mapm6.map", "x":4, "y":7, "direction":"E"}]
        evidence = {("jun", "sub1", "E", 1, 2):samples}
        result = audit_world(w, catalog, "grammar_beach", evidence)
        self.assertEqual(result["joinClassifications"], {"observed_in_corpus":1})
        self.assertEqual(result["findings"][0]["evidence"], samples)
        self.assertEqual(result["counts"], audit_world(w, catalog, "grammar_beach")["counts"])
        self.assertTrue(any(f["severity"] == "error" for f in result["findings"]))

    def test_corpus_evidence_does_not_cross_atlas_or_direction(self):
        catalog = {1: tile("darkgrass"), 2: tile("water")}
        for key in [("jun","sub0","E",1,2), ("ice","sub1","E",1,2),
                    ("jun","sub1","S",1,2), ("jun","sub1","E",2,1)]:
            with self.subTest(key=key):
                result = audit_world(world(2,1,[1,2]), catalog, evidence={key:[{"map":"example"}]})
                self.assertEqual(result["joinClassifications"], {"unexpected":1})

    def test_missing_corpus_fails_safe(self):
        _AUTHORED_EVIDENCE.clear()
        with patch("MapVisualAudit._canonical_corpus_paths", return_value=[Path("absent.map")]), \
             patch("MapVisualAudit.load_map", side_effect=OSError("missing")):
            self.assertEqual(load_authored_evidence("jun", "sub1"), {})
        _AUTHORED_EVIDENCE.clear()

    def test_matching_edges_have_no_shoreline_mismatch_and_pairs_are_scanned_once(self):
        # E/W and S/N agree.  Four cells yield four horizontal and four
        # vertical candidate pairs; boundary edges are not pairs.
        catalog = {1: tile("darkgrass")}
        result = audit_world(world(2, 2, [1, 1, 1, 1]), catalog)

        self.assertNotIn("shoreline_edge_mismatch", rules(result))
        self.assertEqual(result["checkedPairs"], 4)

    def test_semantic_edge_mismatches_are_reported(self):
        catalog = {
            1: tile("darkgrass"),
            2: tile("water"),
        }
        # Alternating land and water provides eight mismatching horizontal
        # joins while keeping the test independent of finding cardinality.
        result = audit_world(world(4, 4, [1, 2] * 8), catalog)

        self.assertIn("shoreline_edge_mismatch", rules(result))
        self.assertGreaterEqual(result["counts"]["shoreline_edge_mismatch"], 8)

    def test_jungle_land_and_grass_edges_are_equivalent(self):
        catalog = {
            1: tile("darkgrass", {"E": "L", "S": "L", "W": "L", "N": "L"}),
            2: tile("lightgrass"),
        }
        result = audit_world(world(4, 4, [1, 2] * 8), catalog)

        self.assertNotIn("shoreline_edge_mismatch", rules(result))

    def test_unknown_tiles_are_skipped_and_do_not_become_grass(self):
        catalog = {1: tile("darkgrass")}
        result = audit_world(world(2, 1, [999, 1]), catalog)

        self.assertGreater(result["skippedPairs"], 0)
        self.assertNotIn("shoreline_edge_mismatch", rules(result))
        self.assertNotIn("dry_patch_in_water", rules(result))

    def test_tile_flags_are_masked_before_catalog_lookup(self):
        catalog = {1: tile("darkgrass")}
        result = audit_world(world(1, 1, [1 | 0x200]), catalog)

        self.assertEqual(result["skippedPairs"], 0)
        self.assertEqual(result["findings"], [])

    def test_small_unblended_grass_is_reported_as_dry_patch_in_water(self):
        # A 2x2 grass island has all eight cardinal boundary contacts in water.
        catalog = {1: tile("darkgrass"), 2: tile("water")}
        values = [2] * 16
        for y in (1, 2):
            for x in (1, 2):
                values[y * 4 + x] = 1
        result = audit_world(world(4, 4, values), catalog)

        self.assertIn("dry_patch_in_water", rules(result))

    def test_bridge_plain_water_corner_two_cells_away_is_reviewed(self):
        # The missing shoreline may lie two cells outside the wooden deck.
        catalog = {1: tile("darkgrass"), 2: tile("water"), 300: tile("bridge")}
        values = [1] * 25
        values[1 * 5 + 1] = 300
        values[3 * 5 + 3] = 2
        synthetic = world(5, 5, values)
        synthetic["sub_variant"] = "sub0"
        result = audit_world(synthetic, catalog)

        self.assertIn("bridge_water_edge_gap", rules(result))
        finding = next(f for f in result["findings"]
                       if f["rule"] == "bridge_water_edge_gap")
        self.assertEqual((finding["x"], finding["y"]), (3, 3))
        self.assertEqual(finding["severity"], "review")

    def test_bridge_water_contact_and_shore_transition_are_not_bridge_gaps(self):
        full_water = tile("water")
        shore_water = tile("water", {"E": "W" * 15 + "G"})
        # The terrain catalog can classify deck tiles as grass. They must not
        # become the two grass witnesses for a missing water corner.
        bridge_catalog = {1: tile("darkgrass"), 2: full_water, 3: shore_water,
                          300: tile("darkgrass"), 301: tile("darkgrass")}

        contact = world(5, 5, [2] * 25)
        contact["sub_variant"] = "sub0"
        contact["tiles"][2][3] = 300
        contact["tiles"][3][2] = 301
        self.assertNotIn("bridge_water_edge_gap", rules(audit_world(contact, bridge_catalog)))

        transition = world(5, 5, [1] * 25)
        transition["sub_variant"] = "sub0"
        transition["tiles"][2][2] = 300
        transition["tiles"][3][3] = 3
        self.assertNotIn("bridge_water_edge_gap", rules(audit_world(transition, bridge_catalog)))

    def test_bounded_blended_grass_transition_is_not_a_dry_patch(self):
        # The grass/water join is explicitly blended on every side, so this is
        # a legitimate bounded transition rather than a hard grass-water join.
        catalog = {
            1: tile("darkgrass", {"N": "B", "E": "B", "S": "B", "W": "B"}),
            2: tile("water", {"N": "B", "E": "B", "S": "B", "W": "B"}),
        }
        values = [2] * 16
        for y in (1, 2):
            for x in (1, 2):
                values[y * 4 + x] = 1
        result = audit_world(world(4, 4, values), catalog)

        self.assertNotIn("dry_patch_in_water", rules(result))

    def test_beach_profile_requires_sand_but_river_profile_does_not(self):
        catalog = {1: tile("darkgrass")}
        no_sand = world(2, 2, [1, 1, 1, 1])
        beach = audit_world(no_sand, catalog, profile="grammar_beach")
        river = audit_world(no_sand, catalog, profile="grammar_river")

        self.assertIn("missing_beach_sand", rules(beach))
        self.assertNotIn("missing_beach_sand", rules(river))

        with_sand = audit_world(
            world(2, 2, [1, 2, 1, 1]), {1: tile("darkgrass"), 2: tile("sand")}, profile="grammar_beach"
        )
        self.assertNotIn("missing_beach_sand", rules(with_sand))

    def test_grass_center_breaking_sand_band_next_to_water_is_reported(self):
        # Horizontal sand on both sides of grass, with water immediately to
        # the north, is the characteristic missing-band shape.
        catalog = {1: tile("darkgrass"), 2: tile("sand"), 3: tile("water")}
        result = audit_world(world(3, 3, [3, 3, 3, 2, 1, 2, 3, 3, 3]), catalog)

        self.assertIn("sand_band_gap", rules(result))

    def test_complete_sand_band_around_grass_is_not_a_gap(self):
        catalog = {1: tile("darkgrass"), 2: tile("sand")}
        result = audit_world(world(3, 3, [2, 2, 2, 2, 1, 2, 2, 2, 2]), catalog)

        self.assertNotIn("sand_band_gap", rules(result))

    def test_jungle_subvariant_catalogs_are_not_accidentally_mixed(self):
        sub0 = load_catalog("jun", "sub0")
        sub1 = load_catalog("jun", "sub1")

        self.assertNotEqual(sub0[241], sub1[241])

    def test_cli_rejects_malformed_map_with_nonzero_status(self):
        # Keep malformed-input handling testable without loading terrain data
        # or starting the native game executable.
        script = ANALYSIS_DIR / "MapVisualAudit.py"
        with tempfile.TemporaryDirectory() as directory:
            bad_map = Path(directory) / "bad.map"
            report_dir = Path(directory) / "report"
            bad_map.write_bytes(b"not a CF1 map")
            completed = subprocess.run(
                [sys.executable, str(script), str(bad_map), "--output-dir", str(report_dir)],
                capture_output=True,
                text=True,
                check=False,
            )

        self.assertEqual(completed.returncode, 2)
        self.assertIn("Visual audit failed:", completed.stderr)


if __name__ == "__main__":
    unittest.main()
