from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
WORKFLOW = ROOT / ".github" / "workflows" / "ridge-saburtalo-gis-build.yml"


class SaburtaloGISWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.source = WORKFLOW.read_text(encoding="utf-8")

    def test_workflow_runs_for_worldbuild_pull_request_updates(self) -> None:
        self.assertIn("pull_request:", self.source)
        self.assertIn("codex/ridge-stage-5-multiplayer", self.source)
        self.assertIn("workflow_dispatch:", self.source)

    def test_workflow_fetches_a_fresh_overpass_snapshot(self) -> None:
        self.assertIn("prepare_saburtalo_world.py --refresh", self.source)
        self.assertIn("ridge-saburtalo-worldbuild", self.source)

    def test_package_is_independently_validated(self) -> None:
        self.assertIn("validate_world_package.py", self.source)
        self.assertIn("ridge_saburtalo_package_validation.json", self.source)

    def test_artifact_contains_raw_source_derived_package_and_qa(self) -> None:
        for path in (
            "RIDGE_GIS/Data/WorldBuild/raw/saburtalo_overpass.json",
            "RIDGE_GIS/Data/WorldBuild/generated/saburtalo_world.geojson",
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


if __name__ == "__main__":
    unittest.main()
