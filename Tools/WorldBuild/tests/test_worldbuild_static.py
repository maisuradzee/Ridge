from pathlib import Path
import unittest

from Tools.WorldBuild.validate_worldbuild import validate_worldbuild

ROOT = Path(__file__).resolve().parents[3]


class WorldBuildStaticValidationTests(unittest.TestCase):
    def test_procedural_world_build_contracts_are_wired(self):
        report = validate_worldbuild(ROOT)
        self.assertEqual(report["status"], "STATIC_PASS", report["checks_detail"])
        self.assertGreaterEqual(report["checks"], 20)
        self.assertEqual(report["ue_build_status"], "NOT_RUN_STATIC_ONLY")
        self.assertEqual(report["ue_editor_import_status"], "NOT_RUN_STATIC_ONLY")

    def test_static_validator_keeps_real_editor_gates_explicit(self):
        report = validate_worldbuild(ROOT)
        self.assertEqual(report["runtime_status"], "NOT_RUN_STATIC_ONLY")
        self.assertTrue(any(
            item["id"] == "mesh_navigation_collision" and item["status"] == "PASS"
            for item in report["checks_detail"]
        ))
        self.assertTrue(any(
            item["id"] == "transactional_world_reimport" and item["status"] == "PASS"
            for item in report["checks_detail"]
        ))
        self.assertTrue(any(
            item["id"] == "strict_tile_geometry_partition" and item["status"] == "PASS"
            for item in report["checks_detail"]
        ))
        self.assertTrue(any(
            item["id"] == "world_clip_bounds_pipeline" and item["status"] == "PASS"
            for item in report["checks_detail"]
        ))
        self.assertTrue(any(
            item["id"] == "terrain_import_preflight_tool" and item["status"] == "PASS"
            for item in report["checks_detail"]
        ))
        self.assertTrue(any(
            item["id"] == "osm_api_bbox_fallback" and item["status"] == "PASS"
            for item in report["checks_detail"]
        ))
        self.assertTrue(any(
            item["id"] == "copernicus_dem_downloader" and item["status"] == "PASS"
            for item in report["checks_detail"]
        ))
        self.assertTrue(any(
            item["id"] == "mesh_actor_batch_budgets" and item["status"] == "PASS"
            for item in report["checks_detail"]
        ))
        self.assertTrue(any(
            item["id"] == "collision_navigation_policy" and item["status"] == "PASS"
            for item in report["checks_detail"]
        ))
        self.assertTrue(any(
            item["id"] == "world_partition_hlod_plugin" and item["status"] == "PASS"
            for item in report["checks_detail"]
        ))
        self.assertTrue(any(
            item["id"] == "world_partition_hlod_sources" and item["status"] == "PASS"
            for item in report["checks_detail"]
        ))
        self.assertTrue(any(
            item["id"] == "world_partition_hlod_commandlet" and item["status"] == "PASS"
            for item in report["checks_detail"]
        ))
        self.assertTrue(any(
            item["id"] == "world_partition_hlod_editor_plugin" and item["status"] == "PASS"
            for item in report["checks_detail"]
        ))
        self.assertTrue(any(
            item["id"] == "editor_scripting_utilities_editor_plugin" and item["status"] == "PASS"
            for item in report["checks_detail"]
        ))
        self.assertTrue(any(
            item["id"] == "world_partition_hlod_runner_preflight" and item["status"] == "PASS"
            for item in report["checks_detail"]
        ))
        self.assertTrue(any(
            item["id"] == "player_start_fallback_preserved" and item["status"] == "PASS"
            for item in report["checks_detail"]
        ))

    def test_static_validation_exposes_native_review_items(self):
        report = validate_worldbuild(ROOT)
        self.assertGreaterEqual(report["review_required"], 3)
        review_items = {item["id"]: item for item in report["review_items"]}
        self.assertEqual(
            review_items["hlod_procedural_mesh_compatibility"]["status"],
            "REVIEW_REQUIRED",
        )
        self.assertEqual(
            review_items["landscape_editor_import"]["status"],
            "NOT_RUN",
        )
        self.assertEqual(
            review_items["landscape_component_layout_performance"]["status"],
            "REVIEW_REQUIRED",
        )
        self.assertIn("UProceduralMeshComponent",
                      review_items["hlod_procedural_mesh_compatibility"]["detail"])

    def test_importer_validates_geojson_before_map_mutation(self):
        report = validate_worldbuild(ROOT)
        self.assertTrue(any(
            item["id"] == "importer_package_validation_gate" and item["status"] == "PASS"
            for item in report["checks_detail"]
        ))

    def test_missing_project_root_fails_closed(self):
        report = validate_worldbuild(ROOT / "missing-root")
        self.assertEqual(report["status"], "FAIL")
        self.assertGreater(report["failed"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
