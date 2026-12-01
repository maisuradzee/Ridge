from __future__ import annotations

import importlib.util
import math
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "Tools" / "WorldBuild" / "mesh_geometry.py"
spec = importlib.util.spec_from_file_location("ridge_mesh_geometry", SCRIPT)
geometry = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(geometry)


class MeshGeometryTests(unittest.TestCase):
    def test_square_triangulates_into_two_triangles(self) -> None:
        ring, triangles = geometry.triangulate_ring([
            (0, 0), (10, 0), (10, 10), (0, 10), (0, 0)
        ])
        self.assertEqual(len(ring), 4)
        self.assertEqual(len(triangles), 6)
        self.assertAlmostEqual(abs(geometry.signed_area(ring)), 100.0)

    def test_concave_l_shape_triangulates_without_filling_notch(self) -> None:
        ring, triangles = geometry.triangulate_ring([
            (0, 0), (4, 0), (4, 1), (1, 1), (1, 4), (0, 4)
        ])
        self.assertEqual(len(ring), 6)
        self.assertEqual(len(triangles), 12)
        self.assertAlmostEqual(abs(geometry.signed_area(ring)), 7.0)

    def test_clockwise_input_is_normalized_to_ccw(self) -> None:
        ring, triangles = geometry.triangulate_ring([
            (0, 4), (1, 1), (4, 1), (4, 0), (0, 0)
        ])
        self.assertGreater(geometry.signed_area(ring), 0)
        self.assertEqual(len(triangles), 9)

    def test_building_extrusion_preserves_each_base_elevation(self) -> None:
        vertices, triangles = geometry.extruded_building_mesh(
            [(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)],
            [100, 101, 102, 101, 100],
            12.0,
            (0, 0),
        )
        self.assertEqual(len(vertices), 8)
        self.assertEqual(len(triangles), 36)
        self.assertAlmostEqual(vertices[0][2], 10000.0)
        self.assertAlmostEqual(vertices[4][2], 11200.0)
        self.assertAlmostEqual(vertices[6][2], 11400.0)

    def test_clockwise_polygon_reverses_terrain_samples_with_vertices(self) -> None:
        vertices, triangles = geometry.extruded_building_mesh(
            [(0, 0), (0, 10), (10, 10), (10, 0), (0, 0)],
            [100, 101, 102, 103, 100],
            10.0,
            (0, 0),
        )
        # The ring is normalized to CCW and its sampled elevations must follow the same vertex order.
        self.assertAlmostEqual(vertices[0][0], 1000.0)
        self.assertAlmostEqual(vertices[0][2], 10300.0)
        self.assertAlmostEqual(vertices[3][2], 10000.0)

    def test_park_surface_uses_terrain_samples_and_tile_local_coordinates(self) -> None:
        vertices, triangles = geometry.polygon_surface_mesh(
            [(260, 10), (270, 10), (270, 20), (260, 20)],
            [55, 56, 57, 56],
            (256, 0),
        )
        self.assertEqual(len(vertices), 4)
        self.assertEqual(len(triangles), 6)
        self.assertAlmostEqual(vertices[0][0], 400.0)
        self.assertAlmostEqual(vertices[0][2], 5500.0)

    def test_road_strip_follows_slope_and_respects_width(self) -> None:
        vertices, triangles = geometry.road_strip_mesh(
            [(0, 0), (10, 0)],
            [100, 102],
            8.0,
            (0, 0),
        )
        self.assertEqual(len(vertices), 4)
        self.assertEqual(len(triangles), 6)
        self.assertAlmostEqual(vertices[0][1], 400.0)
        self.assertAlmostEqual(vertices[1][1], -400.0)
        self.assertAlmostEqual(vertices[0][2], 10004.0)
        self.assertAlmostEqual(vertices[2][2], 10204.0)

    def test_tile_keys_are_stable_at_negative_and_positive_boundaries(self) -> None:
        self.assertEqual(geometry.tile_key(0, 0, 256), (0, 0))
        self.assertEqual(geometry.tile_key(255.9, -0.1, 256), (0, -1))
        self.assertEqual(geometry.tile_key(-256, 256, 256), (-1, 1))

    def test_merge_mesh_offsets_triangle_indices(self) -> None:
        vertices = [(0, 0, 0)]
        triangles = [0, 0, 0]
        geometry.merge_mesh(vertices, triangles, [(1, 0, 0), (0, 1, 0), (1, 1, 0)], [0, 1, 2])
        self.assertEqual(len(vertices), 4)
        self.assertEqual(triangles, [0, 0, 0, 1, 2, 3])

    def test_invalid_self_intersecting_ring_fails_closed(self) -> None:
        with self.assertRaises(ValueError):
            geometry.triangulate_ring([(0, 0), (2, 2), (0, 2), (2, 0)])


if __name__ == "__main__":
    unittest.main(verbosity=2)
