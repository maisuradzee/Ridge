from __future__ import annotations

import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path

from Tools.WorldBuild.validate_world_package import validate_world_package

ROOT = Path(__file__).resolve().parents[3]
MANIFEST = json.loads(
    (ROOT / "Tools/WorldBuild/saburtalo_world_manifest.json").read_text(encoding="utf-8")
)


def valid_package():
    building_ring_geo = [
        [44.7600, 41.7330], [44.7601, 41.7330],
        [44.7601, 41.7331], [44.7600, 41.7331],
        [44.7600, 41.7330],
    ]
    building_ring_local = [
        [-10.0, -10.0], [10.0, -10.0], [10.0, 10.0],
        [-10.0, 10.0], [-10.0, -10.0],
    ]
    return {
        "type": "FeatureCollection",
        "name": MANIFEST["world_id"],
        "metadata": {
            "schema": "ridge.worldbuild.geojson.v1",
            "world_id": MANIFEST["world_id"],
            "projected_crs": "EPSG:32638",
            "area_of_interest": MANIFEST["area_of_interest"],
            "world_clip_bounds_local_m": {
                "min_x_m": -3265.149, "min_y_m": -3294.682,
                "max_x_m": 3263.023, "max_y_m": 3295.748,
            },
            "world_clip_buffer_m": 512.0,
            "attribution": "© OpenStreetMap contributors",
            "license": "ODbL-1.0",
            "height_estimates_are_not_survey_data": True,
            "osm_snapshot_timestamp": "2026-12-01T00:00:00Z",
            "surface_model_kind": "DTM",
        },
        "features": [
            {
                "type": "Feature",
                "id": "osm/way/100",
                "geometry": {"type": "Polygon", "coordinates": [building_ring_geo]},
                "properties": {
                    "category": "building",
                    "osm_type": "way",
                    "osm_id": 100,
                    "source": "OpenStreetMap",
                    "local_geometry": [building_ring_local],
                    "height_m": 12.0,
                    "height_source": "osm_height",
                    "base_elevation_m": 455.2,
                    "base_elevation_source": "declared_dtm_building_footprint_median",
                    "entrances_local_m": [{
                        "position_local_m": [-9.0, -10.0],
                        "osm_node_id": 101,
                        "source": "OpenStreetMap_entrance_node",
                    }],
                    "surface_model_kind": "DTM",
                    "surface_elevations_m": [455.2, 455.2, 455.2, 455.2, 455.2],
                },
            },
            {
                "type": "Feature",
                "id": "osm/way/200",
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[44.7590, 41.7330], [44.7610, 41.7330]],
                },
                "properties": {
                    "category": "road",
                    "osm_type": "way",
                    "osm_id": 200,
                    "source": "OpenStreetMap",
                    "local_geometry": [[-100.0, 0.0], [100.0, 0.0]],
                    "width_m": 7.0,
                    "width_source": "highway_class_estimate",
                    "surface_model_kind": "DTM",
                    "surface_elevations_m": [455.0, 455.1],
                },
            },
        ],
    }


class WorldPackageValidationTests(unittest.TestCase):
    def test_validator_cli_imports_mesh_helpers_when_run_as_script(self):
        script = ROOT / "Tools/WorldBuild/validate_world_package.py"
        completed = subprocess.run(
            [sys.executable, str(script), "--help"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("Validate a generated Saburtalo GeoJSON package", completed.stdout)

    def test_invalid_geojson_coordinate_nesting_and_open_ring_fail(self):
        malformed_line = valid_package()
        malformed_line["features"][1]["geometry"]["coordinates"] = [44.7590, 41.7330]
        line_report = validate_world_package(malformed_line, MANIFEST)
        self.assertEqual(line_report["status"], "FAIL")
        self.assertTrue(any("LineString structure" in error for error in line_report["errors"]))

        open_ring = valid_package()
        open_ring["features"][0]["geometry"]["coordinates"][0].pop()
        ring_report = validate_world_package(open_ring, MANIFEST)
        self.assertEqual(ring_report["status"], "FAIL")
        self.assertTrue(any("Polygon structure" in error for error in ring_report["errors"]))

    def test_malformed_json_field_types_fail_closed_without_crashing(self):
        mutations = [
            lambda p: p["features"][0]["properties"].update({"category": []}),
            lambda p: p["features"][0]["properties"].update({"osm_type": []}),
            lambda p: p["features"][0]["geometry"].update({"type": []}),
            lambda p: p["features"][0]["properties"].update({"height_source": []}),
            lambda p: p["features"][0]["properties"].update({"base_elevation_source": []}),
            lambda p: p["features"][0]["properties"].update({"surface_model_kind": []}),
        ]
        for mutate in mutations:
            with self.subTest(mutate=mutate):
                package = valid_package()
                mutate(package)
                report = validate_world_package(package, MANIFEST)
                self.assertEqual(report["status"], "FAIL")
                self.assertTrue(report["errors"])

    def test_malformed_manifest_bbox_fails_closed(self):
        manifest = copy.deepcopy(MANIFEST)
        manifest["area_of_interest"] = None
        report = validate_world_package(valid_package(), manifest)
        self.assertEqual(report["status"], "FAIL")
        self.assertTrue(any("Manifest area_of_interest" in error for error in report["errors"]))

    def test_valid_package_passes_contract_checks(self):
        report = validate_world_package(valid_package(), MANIFEST)
        self.assertEqual(report["status"], "PASS", report["errors"])
        self.assertEqual(report["feature_count"], 2)
        self.assertEqual(report["unique_osm_ids"], 2)
        self.assertEqual(report["category_counts"], {"building": 1, "road": 1})

    def test_missing_or_malformed_world_clip_bounds_fail(self):
        package = valid_package()
        package["metadata"].pop("world_clip_bounds_local_m")
        report = validate_world_package(package, MANIFEST)
        self.assertEqual(report["status"], "FAIL")
        self.assertTrue(any("world_clip_bounds_local_m" in error for error in report["errors"]))

        package = valid_package()
        package["metadata"]["world_clip_bounds_local_m"]["min_x_m"] = 5000.0
        report = validate_world_package(package, MANIFEST)
        self.assertEqual(report["status"], "FAIL")
        self.assertTrue(any("world clip bounds" in error for error in report["errors"]))

    def test_duplicate_osm_identity_fails(self):
        package = valid_package()
        package["features"][1]["properties"]["osm_id"] = 100
        package["features"][1]["id"] = "osm/way/100"
        report = validate_world_package(package, MANIFEST)
        self.assertEqual(report["status"], "FAIL")
        self.assertTrue(any("duplicates OSM identity" in error for error in report["errors"]))

    def test_self_intersecting_building_ring_fails(self):
        package = valid_package()
        package["features"][0]["properties"]["local_geometry"] = [[
            [0.0, 0.0], [10.0, 10.0], [0.0, 10.0], [10.0, 0.0], [0.0, 0.0]
        ]]
        report = validate_world_package(package, MANIFEST)
        self.assertEqual(report["status"], "FAIL")
        self.assertTrue(any("not triangulatable" in error for error in report["errors"]))

    def test_invalid_elevation_sample_alignment_fails(self):
        package = valid_package()
        package["features"][0]["properties"]["surface_elevations_m"] = [455.0, 455.0]
        report = validate_world_package(package, MANIFEST)
        self.assertEqual(report["status"], "FAIL")
        self.assertTrue(any("sample count" in error for error in report["errors"]))

    def test_dsm_package_is_accepted_but_warns_about_ground_truth(self):
        package = valid_package()
        package["metadata"]["surface_model_kind"] = "DSM"
        for feature in package["features"]:
            feature["properties"]["surface_model_kind"] = "DSM"
        report = validate_world_package(package, MANIFEST)
        self.assertEqual(report["status"], "PASS_WITH_WARNINGS")
        self.assertTrue(any("not bare-earth ground truth" in warning for warning in report["warnings"]))

    def test_missing_road_centerlines_fails(self):
        package = valid_package()
        package["features"] = package["features"][:1]
        report = validate_world_package(package, MANIFEST)
        self.assertEqual(report["status"], "FAIL")
        self.assertTrue(any("no road centerlines" in error for error in report["errors"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
