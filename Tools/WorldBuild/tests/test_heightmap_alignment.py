from __future__ import annotations

import importlib.util
import math
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "Tools" / "WorldBuild" / "build_saburtalo_heightmap.py"
spec = importlib.util.spec_from_file_location("ridge_heightmap", SCRIPT)
heightmap = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(heightmap)


class LandscapeGridAlignmentTests(unittest.TestCase):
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
