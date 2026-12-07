from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "Tools" / "WorldBuild" / "download_saburtalo_dem.py"
spec = importlib.util.spec_from_file_location("ridge_dem_downloader", SCRIPT)
dem = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(dem)


class CopernicusSaburtaloTileTests(unittest.TestCase):
    def test_saburtalo_prefers_correct_glo30_public_tile(self):
        candidates = dem.build_candidates(41.733, 44.761)
        self.assertEqual(candidates[0]["dataset"], "GLO-30 Public")
        self.assertEqual(candidates[0]["resolution_m"], 30)
        self.assertEqual(
            candidates[0]["tile_name"],
            "Copernicus_DSM_COG_10_N41_00_E044_00_DEM",
        )

    def test_glo90_fallback_is_explicitly_coarser(self):
        candidates = dem.build_candidates(41.733, 44.761)
        fallback = candidates[1]
        self.assertEqual(fallback["dataset"], "GLO-90")
        self.assertEqual(fallback["resolution_arcseconds"], 30)
        self.assertEqual(fallback["resolution_m"], 90)
        self.assertNotEqual(candidates[0]["tile_name"], fallback["tile_name"])

    def test_tile_index_uses_floor_for_southern_and_western_hemispheres(self):
        self.assertEqual(
            dem.copernicus_tile_name(-1.2, -0.2, 10),
            "Copernicus_DSM_COG_10_S02_00_W001_00_DEM",
        )

    def test_invalid_resolution_is_rejected(self):
        with self.assertRaises(ValueError):
            dem.copernicus_tile_name(41.7, 44.7, 15)


if __name__ == "__main__":
    unittest.main(verbosity=2)
