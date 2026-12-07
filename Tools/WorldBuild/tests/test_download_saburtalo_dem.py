from __future__ import annotations

import importlib.util
import unittest

import numpy as np
from rasterio.io import MemoryFile
from rasterio.transform import from_origin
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

    def test_dem_tile_must_cover_aoi_and_have_valid_corner_probes(self):
        bbox = {
            "west": 44.728, "south": 41.708,
            "east": 44.794, "north": 41.758,
        }
        with MemoryFile() as memory:
            with memory.open(
                driver="GTiff", height=100, width=100, count=1,
                dtype="float32", crs="EPSG:4326",
                transform=from_origin(44.0, 42.0, 0.01, 0.01),
                nodata=-9999.0,
            ) as dataset:
                dataset.write(np.full((100, 100), 455.0, dtype=np.float32), 1)
                report = dem.validate_raster_coverage(dataset, bbox)
                self.assertEqual(report["coverage"], "AOI_BOUNDS_AND_5_PROBES_PASS")
                self.assertEqual(report["valid_probe_count"], 5)

    def test_dem_tile_with_nodata_samples_is_rejected(self):
        bbox = {
            "west": 44.728, "south": 41.708,
            "east": 44.794, "north": 41.758,
        }
        with MemoryFile() as memory:
            with memory.open(
                driver="GTiff", height=100, width=100, count=1,
                dtype="float32", crs="EPSG:4326",
                transform=from_origin(44.0, 42.0, 0.01, 0.01),
                nodata=-9999.0,
            ) as dataset:
                dataset.write(np.full((100, 100), -9999.0, dtype=np.float32), 1)
                with self.assertRaises(ValueError):
                    dem.validate_raster_coverage(dataset, bbox)

    def test_dem_tile_that_does_not_cover_aoi_is_rejected(self):
        bbox = {
            "west": 44.728, "south": 41.708,
            "east": 44.794, "north": 41.758,
        }
        with MemoryFile() as memory:
            with memory.open(
                driver="GTiff", height=50, width=50, count=1,
                dtype="float32", crs="EPSG:4326",
                transform=from_origin(44.0, 42.0, 0.01, 0.01),
                nodata=-9999.0,
            ) as dataset:
                dataset.write(np.full((50, 50), 455.0, dtype=np.float32), 1)
                with self.assertRaises(ValueError):
                    dem.validate_raster_coverage(dataset, bbox)

    def test_product_specific_attribution_matches_download_resolution(self):
        glo30 = dem.copernicus_licensing_metadata(30)
        glo90 = dem.copernicus_licensing_metadata(90)
        self.assertEqual(glo30["worlddem_product"], "WorldDEM-30")
        self.assertIn("WorldDEM-30", glo30["adapted_data_notice"])
        self.assertIn("WorldDEM-30", glo30["required_disclaimer"])
        self.assertEqual(glo90["worlddem_product"], "WorldDEM-90")
        self.assertIn("WorldDEM-90", glo90["adapted_data_notice"])
        self.assertIn("WorldDEM-90", glo90["required_disclaimer"])
        self.assertNotIn("WorldDEM-30", glo90["adapted_data_notice"])

    def test_invalid_resolution_is_rejected(self):
        with self.assertRaises(ValueError):
            dem.copernicus_tile_name(41.7, 44.7, 15)


if __name__ == "__main__":
    unittest.main(verbosity=2)
