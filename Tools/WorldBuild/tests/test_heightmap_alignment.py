from __future__ import annotations

import importlib.util
import json
import math
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "Tools" / "WorldBuild" / "build_saburtalo_heightmap.py"
spec = importlib.util.spec_from_file_location("ridge_heightmap", SCRIPT)
heightmap = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(heightmap)


class LandscapeGridAlignmentTests(unittest.TestCase):
    def test_glo90_sidecar_keeps_90m_resolution_and_worlddem90_notice(self):
        with tempfile.TemporaryDirectory() as directory:
            dem = Path(directory) / "saburtalo.tif"
            sidecar = dem.with_suffix(".json")
            sidecar.write_text(json.dumps({
                "schema": "ridge.saburtalo.dem-source.v1",
                "surface_model_kind": "DSM",
                "source": "Copernicus DEM",
                "selected_dataset": "GLO-90",
                "worlddem_product": "WorldDEM-90",
                "source_resolution_m": 90,
                "adapted_data_notice": "produced using Copernicus WorldDEM-90",
                "required_disclaimer": "Use of the Copernicus WorldDEM-90",
                "vertical_datum": "EGM2008 (EPSG:3855)",
                "sha256": "test-hash",
            }), encoding="utf-8")
            metadata = heightmap.load_elevation_source_metadata(dem, "DSM")
            self.assertEqual(metadata["source_resolution_m"], 90)
            self.assertEqual(metadata["worlddem_product"], "WorldDEM-90")
            self.assertIn("WorldDEM-90", metadata["adapted_data_notice"])
            self.assertNotIn("WorldDEM-30", metadata["adapted_data_notice"])

    def test_dem_sidecar_cannot_relabel_a_dsm_as_dtm(self):
        with tempfile.TemporaryDirectory() as directory:
            dem = Path(directory) / "saburtalo.tif"
            dem.with_suffix(".json").write_text(json.dumps({
                "schema": "ridge.saburtalo.dem-source.v1",
                "surface_model_kind": "DSM",
                "selected_dataset": "GLO-90",
                "source_resolution_m": 90,
            }), encoding="utf-8")
            with self.assertRaises(ValueError):
                heightmap.load_elevation_source_metadata(dem, "DTM")

    def test_operator_supplied_raster_without_sidecar_is_explicit(self):
        with tempfile.TemporaryDirectory() as directory:
            dem = Path(directory) / "custom.tif"
            metadata = heightmap.load_elevation_source_metadata(dem, "DTM")
            self.assertEqual(metadata["source"], "operator_supplied_raster")
            self.assertIsNone(metadata["source_resolution_m"])
            self.assertIn("licence", metadata["adapted_data_notice"].lower())

    def test_first_pixel_centre_matches_north_west_landscape_vertex(self):
        grid = heightmap.landscape_grid_parameters(100.0, 200.0, 500.0, 800.0, 5)
        first_x = grid["raster_left_m"] + grid["pixel_width_m"] * 0.5
        first_y = grid["raster_top_m"] - grid["pixel_height_m"] * 0.5
        self.assertAlmostEqual(first_x, 100.0)
        self.assertAlmostEqual(first_y, 800.0)

    def test_last_pixel_centre_matches_south_east_landscape_vertex(self):
        size = 17
        grid = heightmap.landscape_grid_parameters(-300.0, -100.0, 500.0, 700.0, size)
        last_x = grid["raster_left_m"] + (size - 0.5) * grid["pixel_width_m"]
        last_y = grid["raster_top_m"] - (size - 0.5) * grid["pixel_height_m"]
        self.assertAlmostEqual(last_x, 500.0)
        self.assertAlmostEqual(last_y, -100.0)

    def test_pixel_spacing_uses_landscape_vertex_intervals_not_pixel_count(self):
        grid = heightmap.landscape_grid_parameters(0.0, 0.0, 2016.0, 1008.0, 2017)
        self.assertAlmostEqual(grid["pixel_width_m"], 1.0)
        self.assertAlmostEqual(grid["pixel_height_m"], 0.5)
        self.assertAlmostEqual(
            grid["raster_right_m"] - grid["raster_left_m"],
            2017.0,
        )

    def test_projected_landscape_bounds_expand_by_world_clip_buffer(self):
        bounds = heightmap.expand_projected_bounds(
            (100.0, 200.0, 500.0, 800.0), 512.0
        )
        self.assertEqual(bounds, (-412.0, -312.0, 1012.0, 1312.0))

    def test_projected_landscape_bounds_reject_invalid_buffer(self):
        with self.assertRaises(ValueError):
            heightmap.expand_projected_bounds((0.0, 0.0, 1.0, 1.0), -1.0)
        with self.assertRaises(ValueError):
            heightmap.expand_projected_bounds((0.0, 0.0, 1.0, 1.0), math.inf)

    def test_invalid_bounds_or_dimension_fail_closed(self):
        for args in [
            (0.0, 0.0, 0.0, 1.0, 17),
            (0.0, 2.0, 1.0, 1.0, 17),
            (0.0, 0.0, math.inf, 1.0, 17),
            (0.0, 0.0, 1.0, 1.0, 1),
        ]:
            with self.subTest(args=args):
                with self.assertRaises(ValueError):
                    heightmap.landscape_grid_parameters(*args)


if __name__ == "__main__":
    unittest.main(verbosity=2)
