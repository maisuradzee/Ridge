from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
WORKFLOW = ROOT / ".github" / "workflows" / "ridge-saburtalo-gis-build.yml"


class SaburtaloGISWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.source = WORKFLOW.read_text(encoding="utf-8")

    def test_large_overpass_fetch_runs_only_on_worldbuild_branch_or_manual_dispatch(self) -> None:
        self.assertIn("workflow_dispatch:", self.source)
        self.assertIn("\n  push:", self.source)
        self.assertIn("codex/ridge-saburtalo-worldbuild", self.source)
        self.assertIn("Tools/WorldBuild/**", self.source)
        self.assertNotIn("\n  pull_request:", self.source)

    def test_live_osm_failure_uses_the_last_verified_snapshot(self) -> None:
        self.assertIn("id: live_osm", self.source)
        self.assertIn("ridge_saburtalo_live_package_validation.json", self.source)
        self.assertIn("validate_world_package.py --package RIDGE_GIS/Data/WorldBuild/generated/saburtalo_world.geojson", self.source)
        self.assertIn("steps.live_osm.outcome == 'failure'", self.source)
        self.assertIn("run-id: 47880977741", self.source)
        self.assertIn("_osm_fallback/WorldBuild/raw/saburtalo_overpass.json", self.source)
        self.assertIn("retained_verified_snapshot", self.source)
        self.assertIn("fallback_snapshot_source_run_id", self.source)

    def test_workflow_fetches_a_fresh_overpass_snapshot_when_manually_dispatched(self) -> None:
        self.assertIn("prepare_saburtalo_world.py --refresh", self.source)
        self.assertIn("workflow_dispatch:", self.source)
        self.assertNotIn("\n  pull_request:", self.source)
        self.assertIn("\n  push:", self.source)

    def test_package_is_independently_validated(self) -> None:
        self.assertIn("validate_world_package.py", self.source)
        self.assertIn("ridge_saburtalo_package_validation.json", self.source)

    def test_import_extent_preflight_is_run_and_artifacted(self) -> None:
        self.assertIn("analyze_saburtalo_import_extent.py", self.source)
        self.assertIn("ridge_saburtalo_import_extent_preflight.json", self.source)
        self.assertIn("package_local_bounds_m", self.source)
        self.assertIn("occupied_feature_centroid_tiles_outside_aoi_grid", self.source)

    def test_artifact_contains_raw_source_derived_package_and_qa(self) -> None:
        for path in (
            "RIDGE_GIS/Data/WorldBuild/raw/saburtalo_overpass.json",
            "RIDGE_GIS/Data/WorldBuild/raw/saburtalo_copernicus_dem.tif",
            "RIDGE_GIS/Data/WorldBuild/raw/saburtalo_copernicus_dem.json",
            "RIDGE_GIS/Data/WorldBuild/generated/saburtalo_world.geojson",
            "RIDGE_GIS/Data/WorldBuild/generated/saburtalo_height_2017.png",
            "RIDGE_GIS/Data/WorldBuild/generated/saburtalo_height_2017.json",
            "RIDGE_GIS/Data/QA/ridge_saburtalo_worldbuild_report.json",
            "ridge_saburtalo_gis_artifact_manifest.json",
        ):
            self.assertIn(path, self.source)
        self.assertIn("ridge-saburtalo-gis-package", self.source)
        self.assertIn("retention-days: 30", self.source)

    def test_artifact_files_receive_sha256_hashes(self) -> None:
        self.assertIn("hashlib.sha256", self.source)
        self.assertIn('"sha256"', self.source)

    def test_pr_receives_build_evidence_and_explicit_ue_limitations(self) -> None:
        self.assertIn("issues: write", self.source)
        self.assertIn("pull-requests: write", self.source)
        self.assertIn("listPullRequestsAssociatedWithCommit", self.source)
        self.assertIn("ridge-saburtalo-gis-package", self.source)
        self.assertIn("does not perform UE 5.8 UBT/UHT", self.source)



class SaburtaloUE58AcceptanceWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        path = ROOT / ".github" / "workflows" / "ridge-saburtalo-ue58-acceptance.yml"
        cls.source = path.read_text(encoding="utf-8")

    def test_native_acceptance_is_manual_and_restricted_to_isolated_windows_runner(self) -> None:
        self.assertIn("workflow_dispatch:", self.source)
        self.assertNotIn("\\n  push:", self.source)
        self.assertIn("codex/ridge-saburtalo-worldbuild", self.source)
        self.assertNotIn("gis_workflow_run_id", self.source)
        self.assertIn("self-hosted, Windows, X64, ridge-ue58", self.source)
        self.assertIn("refs/heads/codex/ridge-saburtalo-worldbuild", self.source)
        self.assertNotIn("\\\\${{ ", self.source)


    def test_builds_game_editor_and_dedicated_server_with_ue58(self) -> None:
        self.assertIn("Run-UE58BotLabBuild.ps1", self.source)
        self.assertIn("-BuildDedicatedServer", self.source)
        self.assertIn("Engine\\Build\\Build.version", self.source)
        self.assertIn("MinorVersion -ne 8", self.source)

    def test_uses_epic_editor_python_route_and_checks_import_report(self) -> None:
        self.assertIn("UnrealEditor-Cmd.exe", self.source)
        self.assertIn("-ExecutePythonScript=", self.source)
        self.assertIn("ridge_import_saburtalo.py", self.source)
        self.assertIn("PROCEDURAL_MESH_GREYBOX_IMPORTED", self.source)
        self.assertIn("download_saburtalo_dem.py", self.source)
        self.assertIn("prepare_saburtalo_world.py --refresh --dem", self.source)
        self.assertIn("build_saburtalo_heightmap.py --dem", self.source)
        self.assertIn("validate_saburtalo_terrain.py", self.source)
        self.assertIn("--dem RIDGE_GIS\\Data\\WorldBuild\\raw\\saburtalo_copernicus_dem.tif", self.source)
        self.assertIn("ridge_saburtalo_terrain_import_preflight.json", self.source)
        self.assertIn("Terrain preflight checks the 16-bit heightmap", self.source)

    def test_landscape_and_runtime_gates_are_never_silently_marked_pass(self) -> None:
        self.assertIn("HEIGHTMAP_READY_LANDSCAPE_IMPORT_NOT_RUN", self.source)
        self.assertIn("Landscape actor import remains a separate Editor acceptance gate", self.source)
        self.assertIn("elevation_resolution_m", self.source)
        self.assertIn("collision_physics_runtime = 'NOT_RUN'", self.source)
        self.assertIn("navmesh_bake_runtime = 'NOT_RUN'", self.source)
        self.assertIn("world_partition_streaming_runtime = 'NOT_RUN'", self.source)
        self.assertIn("two_client_dedicated_server_runtime = 'NOT_RUN'", self.source)
        self.assertIn("players_500_ccu_runtime = 'NOT_RUN'", self.source)

    def test_native_evidence_is_uploaded(self) -> None:
        self.assertIn("ridge-saburtalo-ue58-acceptance", self.source)
        self.assertIn("ridge_saburtalo_ue58_acceptance.json", self.source)
        self.assertIn("ridge_ue58_build_report.json", self.source)
        self.assertIn("ridge_saburtalo_import_extent_preflight.json", self.source)
        self.assertIn("ridge_saburtalo_native_source_manifest.json", self.source)
        self.assertIn("ridge_saburtalo_terrain_import_preflight.json", self.source)
        self.assertIn("saburtalo_copernicus_dem.tif", self.source)
        self.assertIn("saburtalo_copernicus_dem.json", self.source)
        self.assertIn("import_extent_preflight_status", self.source)


if __name__ == "__main__":
    unittest.main()
