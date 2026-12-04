from __future__ import annotations

import importlib.util
import math
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def geometry_triangle_area(a, b, c):
    import math
    ux, uy, uz = b[0] - a[0], b[1] - a[1], (b[2] - a[2]) / 100.0
    vx, vy, vz = c[0] - a[0], c[1] - a[1], (c[2] - a[2]) / 100.0
    cx, cy, cz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
    return 0.5 * math.sqrt(cx * cx + cy * cy + cz * cz)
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

    def test_oriented_stair_rectangle_must_fit_inside_concave_footprint(self) -> None:
        ring = [(0, 0), (4, 0), (4, 1), (1, 1), (1, 4), (0, 4)]
        self.assertTrue(
            geometry.oriented_rectangle_fits(ring, (2.0, 0.5), 1.0, 0.6, 0.0)
        )
        self.assertFalse(
            geometry.oriented_rectangle_fits(ring, (2.5, 2.5), 1.0, 0.6, 0.0)
        )

    def test_oriented_rectangle_rejects_a_corner_outside_footprint(self) -> None:
        ring = [(0, 0), (4, 0), (4, 4), (0, 4)]
        self.assertTrue(
            geometry.oriented_rectangle_fits(ring, (2.0, 2.0), 2.0, 1.0, 45.0)
        )
        self.assertFalse(
            geometry.oriented_rectangle_fits(ring, (0.4, 0.4), 1.5, 1.5, 45.0)
        )

    def test_polygon_anchor_is_area_centroid_for_convex_footprint(self) -> None:
        anchor = geometry.polygon_anchor([(0, 0), (10, 0), (10, 8), (0, 8)])
        self.assertAlmostEqual(anchor[0], 5.0)
        self.assertAlmostEqual(anchor[1], 4.0)

    def test_polygon_anchor_stays_inside_concave_l_footprint(self) -> None:
        ring = [(0, 0), (4, 0), (4, 1), (1, 1), (1, 4), (0, 4)]
        anchor = geometry.polygon_anchor(ring)
        # The arithmetic/area centroid of this L shape can lie in its missing notch.
        x, y = anchor
        self.assertTrue(
            (0 <= x <= 4 and 0 <= y <= 1)
            or (0 <= x <= 1 and 0 <= y <= 4)
        )

    def test_building_extrusion_cuts_a_doorway_but_keeps_jambs_and_header(self) -> None:
        vertices, triangles = geometry.extruded_building_mesh(
            [(0, 0), (10, 0), (10, 10), (0, 10)],
            None,
            10.0,
            (0, 0),
            doorway_edges=[(0, 0.5, 1.0, 2.1)],
        )
        self.assertEqual(len(vertices), 20)
        self.assertEqual(len(triangles), 48)
        # Door header is retained above the 2.1 m opening.
        self.assertTrue(any(abs(vertex[2] - 210.0) < 1e-6 for vertex in vertices))

    def test_staircase_mesh_connects_floor_heights_with_treads_and_risers(self) -> None:
        vertices, triangles = geometry.staircase_mesh(
            center_xy_m=(10, 20),
            base_elevation_m=100.0,
            floor_height_m=3.0,
            run_m=4.2,
            width_m=1.1,
            steps=12,
            yaw_degrees=0.0,
            tile_origin_m=(0, 0),
        )
        self.assertEqual(len(vertices), 12 * 8)
        self.assertEqual(len(triangles), 12 * 12)
        z_values = [vertex[2] for vertex in vertices]
        self.assertAlmostEqual(min(z_values), 10000.0)
        self.assertAlmostEqual(max(z_values), 10300.0)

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

    def test_collinear_vertices_are_removed_before_ear_clipping(self) -> None:
        ring, triangles = geometry.triangulate_ring([
            (0, 0), (5, 0), (10, 0), (10, 10), (0, 10), (0, 0)
        ])
        self.assertEqual(len(ring), 4)
        self.assertEqual(len(triangles), 6)
        self.assertAlmostEqual(abs(geometry.signed_area(ring)), 100.0)

    def test_collinear_vertex_removal_keeps_elevation_samples_aligned(self) -> None:
        points = [
            (0, 0), (5, 0), (10, 0), (10, 10), (0, 10), (0, 0)
        ]
        vertices, triangles = geometry.polygon_surface_mesh(
            points,
            [100.0, 999.0, 101.0, 102.0, 103.0, 100.0],
            (0, 0),
        )
        self.assertEqual(len(vertices), 4)
        self.assertEqual(len(triangles), 6)
        self.assertEqual(
            [round(vertex[2], 5) for vertex in vertices],
            [10000.0, 10100.0, 10200.0, 10300.0],
        )

    def test_clockwise_collinear_ring_keeps_correct_height_vertex_mapping(self) -> None:
        points = [
            (0, 0), (0, 10), (10, 10), (10, 0), (5, 0), (0, 0)
        ]
        vertices, _ = geometry.polygon_surface_mesh(
            points,
            [100.0, 103.0, 102.0, 101.0, 999.0, 100.0],
            (0, 0),
        )
        by_xy = {(round(v[0] / 100.0, 3), round(v[1] / 100.0, 3)): v[2] for v in vertices}
        self.assertEqual(by_xy[(0.0, 0.0)], 10000.0)
        self.assertEqual(by_xy[(10.0, 0.0)], 10100.0)
        self.assertEqual(by_xy[(10.0, 10.0)], 10200.0)
        self.assertEqual(by_xy[(0.0, 10.0)], 10300.0)

    def test_invalid_self_intersecting_ring_fails_closed(self) -> None:
        with self.assertRaises(ValueError):
            geometry.triangulate_ring([(0, 0), (2, 2), (0, 2), (2, 0)])


    def test_world_clip_trims_crossing_triangles_and_interpolates_height(self):
        vertices = [
            (-100.0, 500.0, 0.0),
            (1100.0, 500.0, 2000.0),
            (1100.0, 1500.0, 2000.0),
        ]
        clipped_vertices, clipped_triangles, stats = geometry.clip_triangle_mesh_to_bounds(
            vertices, [0, 1, 2], (0.0, 0.0),
            {"min_x_m": 0.0, "min_y_m": 0.0, "max_x_m": 10.0, "max_y_m": 10.0},
        )
        self.assertGreaterEqual(len(clipped_triangles), 3)
        self.assertEqual(stats["clipped_input_triangles"], 1)
        self.assertEqual(stats["dropped_outside_triangles"], 0)
        self.assertTrue(all(-1e-6 <= v[0] <= 1000.0 + 1e-6 for v in clipped_vertices))
        self.assertTrue(all(-1e-6 <= v[1] <= 1000.0 + 1e-6 for v in clipped_vertices))
        self.assertTrue(any(abs(v[2] - (2000.0 / 12.0)) < 1e-4 for v in clipped_vertices))

    def test_world_clip_drops_triangles_outside_and_keeps_vertical_boundary_walls(self):
        vertices = [
            (-1000.0, 100.0, 0.0), (-1000.0, 500.0, 0.0), (-1000.0, 500.0, 500.0),
            (0.0, 100.0, 0.0), (0.0, 500.0, 0.0), (0.0, 500.0, 500.0),
        ]
        clipped_vertices, clipped_triangles, stats = geometry.clip_triangle_mesh_to_bounds(
            vertices, [0, 1, 2, 3, 4, 5], (0.0, 0.0),
            {"min_x_m": 0.0, "min_y_m": 0.0, "max_x_m": 10.0, "max_y_m": 10.0},
        )
        self.assertEqual(stats["dropped_outside_triangles"], 1)
        self.assertEqual(stats["output_triangles"], 1)
        self.assertEqual(len(clipped_triangles), 3)
        self.assertTrue(all(abs(v[0]) < 1e-6 for v in clipped_vertices))
        with self.assertRaises(ValueError):
            geometry.clip_triangle_mesh_to_bounds(
                vertices, [0, 1, 2, 0, 1, 9], (0.0, 0.0),
                {"min_x_m": 0.0, "min_y_m": 0.0, "max_x_m": 10.0, "max_y_m": 10.0},
            )

    def test_world_clip_rejects_invalid_bounds(self):
        with self.assertRaises(ValueError):
            geometry.clip_triangle_mesh_to_bounds(
                [(0.0, 0.0, 0.0)] * 3, [0, 1, 2], (0.0, 0.0),
                {"min_x_m": 5.0, "min_y_m": 0.0, "max_x_m": 1.0, "max_y_m": 10.0},
            )

    def test_mesh_triangles_are_clipped_into_individual_world_partition_tiles(self):
        vertices = [
            (25000.0, 1000.0, 0.0),
            (27000.0, 1000.0, 0.0),
            (27000.0, 3000.0, 200.0),
        ]
        tiles, stats = geometry.split_triangle_mesh_by_tiles(
            vertices, [0, 1, 2], 256.0, (0.0, 0.0)
        )
        self.assertEqual(set(tiles), {(0, 0), (1, 0)})
        self.assertEqual(stats["input_triangles"], 1)
        self.assertEqual(stats["split_input_triangles"], 1)
        self.assertGreaterEqual(stats["output_triangles"], 2)
        for (tx, ty), mesh in tiles.items():
            for x_cm, y_cm, _ in mesh["vertices"]:
                self.assertGreaterEqual(x_cm, -1e-6)
                self.assertLessEqual(x_cm, 25600.0 + 1e-6)
                self.assertGreaterEqual(y_cm, -1e-6)
                self.assertLessEqual(y_cm, 25600.0 + 1e-6)

    def test_tile_clipping_preserves_vertical_wall_surface(self):
        # This triangle is vertical in 3D but has zero area in the XY projection.
        vertices = [
            (25600.0, 1000.0, 0.0),
            (25600.0, 3000.0, 0.0),
            (25600.0, 3000.0, 500.0),
        ]
        tiles, stats = geometry.split_triangle_mesh_by_tiles(
            vertices, [0, 1, 2], 256.0, (0.0, 0.0)
        )
        self.assertEqual(set(tiles), {(1, 0)})
        self.assertEqual(stats["output_triangles"], 1)
        self.assertEqual(stats["dropped_degenerate_triangles"], 0)
        self.assertAlmostEqual(
            geometry_triangle_area(vertices[0], vertices[1], vertices[2]),
            sum(
                geometry_triangle_area(
                    mesh["vertices"][mesh["triangles"][i]],
                    mesh["vertices"][mesh["triangles"][i + 1]],
                    mesh["vertices"][mesh["triangles"][i + 2]],
                )
                for mesh in tiles.values()
                for i in range(0, len(mesh["triangles"]), 3)
            ),
        )

    def test_tile_clipping_keeps_height_interpolation_and_rejects_bad_indices(self):
        vertices = [
            (25000.0, 0.0, 0.0),
            (27000.0, 0.0, 2000.0),
            (27000.0, 1000.0, 2000.0),
        ]
        tiles, _ = geometry.split_triangle_mesh_by_tiles(
            vertices, [0, 1, 2], 256.0, (0.0, 0.0)
        )
        east = tiles[(1, 0)]
        self.assertTrue(any(abs(v[2] - 600.0) < 1e-5 for v in east["vertices"]))
        with self.assertRaises(ValueError):
            geometry.split_triangle_mesh_by_tiles(
                vertices, [0, 1, 5], 256.0, (0.0, 0.0)
            )

    def test_tile_clipping_rejects_triangles_that_span_an_excessive_grid(self):
        vertices = [
            (0.0, 0.0, 0.0),
            (3000000.0, 0.0, 0.0),
            (0.0, 3000000.0, 0.0),
        ]
        with self.assertRaises(ValueError):
            geometry.split_triangle_mesh_by_tiles(
                vertices, [0, 1, 2], 256.0, (0.0, 0.0),
                max_tiles_per_triangle=4,
            )



    def test_mesh_batches_respect_triangle_and_vertex_budgets(self):
        vertices = [
            (0.0, 0.0, 0.0),
            (1.0, 0.0, 0.0),
            (1.0, 1.0, 0.0),
            (0.0, 1.0, 0.0),
        ]
        batches = geometry.split_mesh_into_batches(
            vertices, [0, 1, 2, 0, 2, 3],
            max_vertices=3, max_triangles=1,
        )
        self.assertEqual(len(batches), 2)
        self.assertEqual([len(indices) // 3 for _, indices in batches], [1, 1])
        for batch_vertices, batch_triangles in batches:
            self.assertLessEqual(len(batch_vertices), 3)
            self.assertLessEqual(len(batch_triangles) // 3, 1)
            self.assertTrue(all(0 <= i < len(batch_vertices) for i in batch_triangles))

    def test_mesh_batching_preserves_triangle_order_and_positions(self):
        vertices = [
            (0.0, 0.0, 0.0), (2.0, 0.0, 0.0),
            (2.0, 2.0, 1.0), (0.0, 2.0, 1.0),
        ]
        source_triangles = [0, 1, 2, 0, 2, 3]
        batches = geometry.split_mesh_into_batches(
            vertices, source_triangles, max_vertices=4, max_triangles=10
        )
        self.assertEqual(len(batches), 1)
        batch_vertices, batch_triangles = batches[0]
        rebuilt = [batch_vertices[index] for index in batch_triangles]
        expected = [vertices[index] for index in source_triangles]
        self.assertEqual(rebuilt, expected)

    def test_mesh_batching_rejects_invalid_limits_and_indices(self):
        with self.assertRaises(ValueError):
            geometry.split_mesh_into_batches([], [], max_vertices=2)
        with self.assertRaises(ValueError):
            geometry.split_mesh_into_batches([(0, 0, 0)] * 3, [0, 1, 8])


if __name__ == "__main__":
    unittest.main(verbosity=2)
