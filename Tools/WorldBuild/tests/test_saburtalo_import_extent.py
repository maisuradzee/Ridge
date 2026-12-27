from __future__ import annotations

import unittest

from Tools.WorldBuild.analyze_saburtalo_import_extent import analyze_import_extent


def manifest() -> dict:
    return {
        "coordinate_system": {
            "source_crs": "EPSG:4326",
            "projected_crs": "EPSG:32638",
            "world_origin_latitude": 41.733,
            "world_origin_longitude": 44.761,
        },
        "area_of_interest": {
            "south": 41.708,
            "west": 44.728,
            "north": 41.758,
            "east": 44.794,
        },
    }


def feature(category: str, osm_id: int, local_geometry: list, center: list, **extra) -> dict:
    props = {
        "category": category,
        "osm_type": "way",
        "osm_id": osm_id,
        "local_geometry": local_geometry,
        "center_local_m": center,
    }
    props.update(extra)
    return {"type": "Feature", "geometry": {"type": "LineString", "coordinates": []}, "properties": props}


class SaburtaloImportExtentTests(unittest.TestCase):
    def test_reports_package_extent_and_aoi_tile_spillover(self) -> None:
        package = {"features": [
            feature("road", 1, [[0, 0], [100, 100]], [50, 50], width_source="osm_width"),
            feature("rail", 2, [[9000, 0], [9100, 100]], [9050, 50]),
        ]}
        report = analyze_import_extent(package, manifest())
        self.assertEqual(report["feature_count"], 2)
        self.assertEqual(report["unique_osm_identities"], 2)
        self.assertGreater(report["occupied_feature_centroid_tiles_outside_aoi_grid"], 0)
        self.assertGreater(report["feature_centers_outside_aoi"], 0)
        self.assertEqual(report["status"], "REVIEW_REQUIRED")

    def test_detects_duplicate_osm_identity(self) -> None:
        item = feature("road", 10, [[0, 0], [20, 20]], [10, 10])
        report = analyze_import_extent({"features": [item, item]}, manifest())
        self.assertEqual(report["duplicate_osm_identities"], 1)
        self.assertEqual(report["status"], "FAIL")

    def test_reports_source_geometry_outside_buffered_world_clip(self) -> None:
        package = {
            "metadata": {
                "world_clip_bounds_local_m": {
                    "min_x_m": -500.0, "min_y_m": -500.0,
                    "max_x_m": 500.0, "max_y_m": 500.0,
                }
            },
            "features": [
                feature("road", 21, [[-600, 0], [100, 0], [600, 0]], [0, 0])
            ],
        }
        report = analyze_import_extent(package, manifest())
        self.assertEqual(report["source_vertices_outside_world_clip_bounds"], 2)
        self.assertTrue(any("buffered world clip rectangle" in warning for warning in report["warnings"]))

    def test_reports_transport_ways_intersecting_each_buffer_edge(self) -> None:
        package = {
            "metadata": {
                "world_clip_bounds_local_m": {
                    "min_x_m": -500.0, "min_y_m": -500.0,
                    "max_x_m": 500.0, "max_y_m": 500.0,
                }
            },
            "features": [
                feature("road", 41, [[-600, 0], [600, 0]], [0, 0]),
                feature("rail", 42, [[0, -600], [0, 600]], [0, 0]),
                feature("waterway", 43, [[-600, -600], [-550, -550]], [-575, -575]),
                feature("road", 44, [[600, 600], [700, 700]], [650, 650]),
            ],
        }
        report = analyze_import_extent(package, manifest())
        self.assertEqual(report["transport_boundary_crossing_count"], 2)
        self.assertEqual(report["transport_boundary_category_counts"], {"road": 1, "rail": 1})
        self.assertEqual(report["transport_boundary_edge_counts"], {
            "west": 1, "east": 1, "south": 1, "north": 1
        })
        roads = [item for item in report["transport_boundary_crossings"] if item["category"] == "road"]
        self.assertEqual(roads[0]["osm_id"], 41)
        self.assertEqual(roads[0]["boundary_edges"], ["east", "west"])
        self.assertEqual(roads[0]["outside_buffer_vertices"], 2)
        self.assertTrue(any("route continuity" in warning for warning in report["warnings"]))

    def test_reports_missing_elevation_as_non_terrain_ready_warning(self) -> None:
        report = analyze_import_extent({
            "features": [feature("building", 20, [[0, 0], [10, 10]], [5, 5], height_source="estimated")]
        }, manifest())
        self.assertEqual(report["elevation_sampled_features"], 0)
        self.assertTrue(any("flat Z fallback" in value for value in report["warnings"]))

    def test_reports_long_crossing_feature_candidates(self) -> None:
        report = analyze_import_extent({
            "features": [feature("waterway", 30, [[-100, 0], [2500, 0]], [1200, 0])]
        }, manifest())
        self.assertEqual(report["long_feature_count_over_2km"], 1)
        self.assertEqual(report["long_features_over_2km"][0]["osm_id"], 30)

    def test_rejects_invalid_tile_size_and_empty_feature_list(self) -> None:
        with self.assertRaises(ValueError):
            analyze_import_extent({"features": []}, manifest())
        with self.assertRaises(ValueError):
            analyze_import_extent({"features": [feature("road", 1, [[0, 0], [1, 1]], [0, 0])]}, manifest(), 0)


if __name__ == "__main__":
    unittest.main()
