from __future__ import annotations

import importlib.util
import json
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "Tools" / "WorldBuild" / "prepare_saburtalo_world.py"
MANIFEST_PATH = ROOT / "Tools" / "WorldBuild" / "saburtalo_world_manifest.json"

spec = importlib.util.spec_from_file_location("ridge_worldbuild", SCRIPT)
worldbuild = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(worldbuild)


class IdentityTransformer:
    def transform(self, lon: float, lat: float) -> tuple[float, float]:
        return lon, lat


class SaburtaloWorldBuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))

    def test_dem_source_sidecar_preserves_glo90_resolution_and_license_notice(self) -> None:
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            dem = Path(directory) / "saburtalo.tif"
            dem.with_suffix(".json").write_text(json.dumps({
                "schema": "ridge.saburtalo.dem-source.v1",
                "surface_model_kind": "DSM",
                "selected_dataset": "GLO-90",
                "source_resolution_m": 90,
                "worlddem_product": "WorldDEM-90",
                "vertical_datum": "EGM2008 (EPSG:3855)",
                "sha256": "test-hash",
                "adapted_data_notice": "produced using Copernicus WorldDEM-90",
                "required_disclaimer": "Use of the Copernicus WorldDEM-90",
            }), encoding="utf-8")
            metadata = worldbuild.read_dem_source_metadata(dem)
        self.assertEqual(metadata["selected_dataset"], "GLO-90")
        self.assertEqual(metadata["source_resolution_m"], 90)
        self.assertIn("WorldDEM-90", metadata["adapted_data_notice"])
        self.assertNotIn("WorldDEM-30", metadata["adapted_data_notice"])

    def test_world_clip_bounds_use_projected_aoi_and_configured_buffer(self) -> None:
        manifest = {
            "area_of_interest": {"south": 2.0, "west": 1.0, "north": 8.0, "east": 5.0},
            "world_clip": {"buffer_m": 25.0},
        }
        bounds = worldbuild.calculate_world_clip_bounds_local_m(
            manifest, IdentityTransformer(), 10.0, 20.0
        )
        self.assertEqual(bounds, {
            "min_x_m": -34.0, "min_y_m": -43.0,
            "max_x_m": 20.0, "max_y_m": 13.0,
        })
        manifest["world_clip"]["buffer_m"] = -1.0
        with self.assertRaises(ValueError):
            worldbuild.calculate_world_clip_bounds_local_m(
                manifest, IdentityTransformer(), 10.0, 20.0
            )

    def test_manifest_has_consistent_projected_origin(self) -> None:
        self.assertEqual(self.manifest["coordinate_system"]["projected_crs"], "EPSG:32638")
        self.assertEqual(self.manifest["coordinate_system"]["engine_axes"], "X=east, Y=north, Z=up")
        bbox = self.manifest["area_of_interest"]
        self.assertLess(bbox["south"], bbox["north"])
        self.assertLess(bbox["west"], bbox["east"])

    def test_measure_units(self) -> None:
        self.assertAlmostEqual(worldbuild.parse_measure("12 ft") or 0, 3.6576, places=3)
        self.assertAlmostEqual(worldbuild.parse_measure("145 cm") or 0, 1.45, places=3)
        self.assertIsNone(worldbuild.parse_measure("unknown"))

    def test_building_height_prefers_explicit_height_then_levels(self) -> None:
        explicit, source, _ = worldbuild.building_height(
            {"building": "apartments", "height": "31 m", "building:levels": "9"},
            self.manifest,
        )
        self.assertEqual(source, "osm_height")
        self.assertEqual(explicit, 31.0)

        derived, source, levels = worldbuild.building_height(
            {"building": "apartments", "building:levels": "8"},
            self.manifest,
        )
        self.assertEqual(source, "levels_estimate")
        self.assertEqual(levels, 8)
        self.assertAlmostEqual(derived, 24.8)

    def test_road_width_source_hierarchy(self) -> None:
        explicit, source = worldbuild.road_width({"highway": "primary", "width": "16m"}, self.manifest)
        self.assertEqual(source, "osm_width")
        self.assertEqual(explicit, 16.0)

        lanes, source = worldbuild.road_width({"highway": "primary", "lanes": "4"}, self.manifest)
        self.assertEqual(source, "lanes_estimate")
        self.assertAlmostEqual(lanes, 13.75)

        fallback, source = worldbuild.road_width({"highway": "residential"}, self.manifest)
        self.assertEqual(source, "highway_class_estimate")
        self.assertEqual(fallback, 7.0)

    def test_tagged_osm_nodes_remain_points_not_road_rail_or_waterway_lines(self) -> None:
        for tags in (
            {"highway": "traffic_signals"},
            {"highway": "crossing"},
            {"highway": "street_lamp"},
            {"railway": "signal"},
            {"railway": "level_crossing"},
            {"waterway": "waterfall"},
            {"natural": "peak"},
        ):
            with self.subTest(tags=tags):
                self.assertEqual(worldbuild.classify(tags, True, False), "poi")
        self.assertEqual(worldbuild.classify({"natural": "tree"}, True, False), "tree")
        self.assertEqual(worldbuild.classify({"highway": "residential"}, False, False), "road")
        self.assertEqual(worldbuild.classify({"railway": "rail"}, False, False), "rail")

    def test_classifier_keeps_railway_stations_as_pois(self) -> None:
        self.assertEqual(
            worldbuild.classify({"railway": "station"}, True, False),
            "poi",
        )
        self.assertEqual(
            worldbuild.classify({"railway": "tram_stop"}, True, False),
            "poi",
        )

    def test_entrance_nodes_attach_to_nearby_building_footprints(self) -> None:
        features = [
            {
                "properties": {
                    "category": "building",
                    "osm_id": 100,
                    "center_local_m": [5.0, 5.0],
                    "local_geometry": [[[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]]],
                }
            },
            {
                "properties": {
                    "category": "poi",
                    "poi_kind": "entrance",
                    "osm_id": 200,
                    "local_geometry": [5.0, 0.0],
                }
            },
        ]
        summary = worldbuild.attach_entrance_nodes(features)
        self.assertEqual(summary["mapped_entrance_nodes"], 1)
        self.assertEqual(summary["entrance_nodes_attached_to_buildings"], 1)
        entrance = features[0]["properties"]["entrances_local_m"][0]
        self.assertEqual(entrance["osm_node_id"], 200)
        self.assertEqual(entrance["source"], "OpenStreetMap_entrance_node")

    def test_classifier_keeps_mapped_entrance_nodes_as_pois(self) -> None:
        self.assertEqual(worldbuild.classify({"entrance": "main"}, True, False), "poi")

    def test_closed_amenity_way_has_a_polygon_and_center_anchor(self) -> None:
        element = {
            "type": "way",
            "id": 202,
            "tags": {"amenity": "hospital", "name": "Test Hospital"},
            "geometry": [
                {"lon": 1.0, "lat": 1.0},
                {"lon": 1.1, "lat": 1.0},
                {"lon": 1.1, "lat": 1.1},
                {"lon": 1.0, "lat": 1.0},
            ],
        }
        feature = worldbuild.build_feature(
            element, IdentityTransformer(), 0.0, 0.0, self.manifest
        )
        self.assertIsNotNone(feature)
        self.assertEqual(feature["properties"]["category"], "poi")
        self.assertEqual(feature["geometry"]["type"], "Polygon")
        self.assertEqual(len(feature["properties"]["center_local_m"]), 2)

    def test_building_with_amenity_preserves_both_shell_and_poi_identity(self) -> None:
        element = {
            "type": "way",
            "id": 303,
            "tags": {"building": "yes", "amenity": "hospital", "name": "Clinic"},
            "geometry": [
                {"lon": 1.0, "lat": 1.0},
                {"lon": 1.1, "lat": 1.0},
                {"lon": 1.1, "lat": 1.1},
                {"lon": 1.0, "lat": 1.0},
            ],
        }
        feature = worldbuild.build_feature(
            element, IdentityTransformer(), 0.0, 0.0, self.manifest
        )
        self.assertEqual(feature["properties"]["category"], "building")
        self.assertEqual(feature["properties"]["poi_kind"], "hospital")
        self.assertEqual(feature["properties"]["poi_name"], "Clinic")

    def test_closed_poi_polygon_receives_per_vertex_dsm_samples(self) -> None:
        element = {
            "type": "way",
            "id": 404,
            "tags": {"amenity": "hospital"},
            "geometry": [
                {"lon": 1.0, "lat": 1.0},
                {"lon": 1.1, "lat": 1.0},
                {"lon": 1.1, "lat": 1.1},
                {"lon": 1.0, "lat": 1.0},
            ],
        }
        feature = worldbuild.build_feature(
            element, IdentityTransformer(), 0.0, 0.0, self.manifest,
            lambda east, north: 100.0 + east + north,
        )
        self.assertEqual(feature["properties"]["category"], "poi")
        self.assertEqual(len(feature["properties"]["surface_elevations_m"]), 4)
        self.assertEqual(feature["properties"]["surface_model_kind"], "DSM")

    def test_road_grade_estimates_dsm_building_base_without_using_roof_height(self) -> None:
        features = [
            {
                "properties": {
                    "category": "road",
                    "local_geometry": [[0.0, 0.0], [10.0, 0.0]],
                    "surface_elevations_m": [100.0, 102.0],
                }
            },
            {
                "properties": {
                    "category": "building",
                    "center_local_m": [5.0, 5.0],
                    "surface_model_kind": "DSM",
                    "surface_elevation_m": 125.0,
                    "height_m": 25.0,
                }
            },
        ]
        summary = worldbuild.assign_building_base_elevations(features)
        props = features[1]["properties"]
        self.assertEqual(props["base_elevation_source"], "nearby_road_surface_idw_estimate")
        self.assertGreaterEqual(props["base_elevation_m"], 100.0)
        self.assertLessEqual(props["base_elevation_m"], 102.0)
        self.assertEqual(summary["building_base_elevation_sources"]["dsm_nearby_road_estimate"], 1)

    def test_dtm_uses_building_footprint_surface_samples_directly(self) -> None:
        features = [{
            "properties": {
                "category": "building",
                "surface_model_kind": "DTM",
                "surface_elevations_m": [452.1, 452.3, 452.2],
            }
        }]
        worldbuild.assign_building_base_elevations(features)
        props = features[0]["properties"]
        self.assertEqual(props["base_elevation_source"], "declared_dtm_building_footprint_median")
        self.assertAlmostEqual(props["base_elevation_m"], 452.2)

    def test_classifier_includes_every_amenity_tourism_and_highway_bus_stop_as_poi(self) -> None:
        self.assertEqual(worldbuild.classify({"amenity": "restaurant"}, True, False), "poi")
        self.assertEqual(worldbuild.classify({"tourism": "museum"}, True, False), "poi")
        self.assertEqual(worldbuild.classify({"highway": "bus_stop"}, True, False), "poi")
        self.assertEqual(worldbuild.classify({"shop": "supermarket"}, True, False), "poi")

    def test_riverbank_polygon_is_classified_as_water(self) -> None:
        self.assertEqual(
            worldbuild.classify({"waterway": "riverbank"}, False, True),
            "water",
        )

    def test_waterway_lines_have_separate_width_metadata(self) -> None:
        element = {
            "type": "way",
            "id": 505,
            "tags": {"waterway": "stream", "width": "4 m"},
            "geometry": [
                {"lon": 1.0, "lat": 1.0},
                {"lon": 1.1, "lat": 1.1},
            ],
        }
        feature = worldbuild.build_feature(
            element, IdentityTransformer(), 0.0, 0.0, self.manifest
        )
        self.assertEqual(feature["properties"]["category"], "waterway")
        self.assertEqual(feature["properties"]["width_m"], 4.0)
        self.assertEqual(feature["properties"]["waterway_kind"], "stream")

    def test_classifier_distinguishes_buildings_roads_and_parks(self) -> None:
        self.assertEqual(worldbuild.classify({"building": "yes"}, False, True), "building")
        self.assertEqual(worldbuild.classify({"highway": "residential"}, False, False), "road")
        self.assertEqual(worldbuild.classify({"leisure": "park"}, False, True), "green")

    def test_overpass_query_uses_geometry_without_redundant_center_output(self) -> None:
        query = worldbuild.overpass_query(self.manifest["area_of_interest"])
        self.assertIn("out geom;", query)
        self.assertNotIn("out body center geom;", query)

    def test_official_osm_api_map_reconstructs_tagged_nodes_and_full_way_geometry(self) -> None:
        xml = b"""<?xml version="1.0" encoding="UTF-8"?>
        <osm version="0.6" generator="test" timestamp="2026-12-07T00:00:00Z">
          <node id="1" lat="41.0" lon="44.0"><tag k="natural" v="tree"/></node>
          <node id="2" lat="41.1" lon="44.1"/>
          <node id="3" lat="41.2" lon="44.2"/>
          <node id="4" lat="41.3" lon="44.3"/>
          <way id="10" version="2">
            <nd ref="2"/><nd ref="3"/><nd ref="4"/>
            <tag k="highway" v="residential"/>
          </way>
          <way id="11">
            <nd ref="3"/><nd ref="999"/>
            <tag k="highway" v="service"/>
          </way>
        </osm>"""

        class FakeResponse:
            def __enter__(self):
                return self
            def __exit__(self, *_args):
                return False
            def read(self):
                return xml

        with mock.patch.object(
            worldbuild.urllib.request, "urlopen", return_value=FakeResponse()
        ) as urlopen, mock.patch.object(worldbuild.time, "sleep"):
            raw = worldbuild.fetch_osm_api_map({
                "west": 44.0, "south": 41.0, "east": 44.4, "north": 41.4
            })

        self.assertEqual(urlopen.call_count, 16)
        self.assertEqual(raw["fetch_mode"], "osm_api_map_tiled")
        self.assertEqual(raw["osm3s"]["timestamp_osm_base"], "2026-12-07T00:00:00Z")
        self.assertEqual(raw["osm_api_tile_count"], 16)
        self.assertEqual(raw["osm_api_tile_grid"], [4, 4])
        self.assertEqual(raw["osm_api_incomplete_ways"], 1)
        nodes = [item for item in raw["elements"] if item["type"] == "node"]
        ways = [item for item in raw["elements"] if item["type"] == "way"]
        self.assertEqual(len(nodes), 1)
        self.assertEqual(nodes[0]["id"], 1)
        self.assertEqual(len(ways), 1)
        self.assertEqual(ways[0]["id"], 10)
        self.assertEqual(ways[0]["geometry"], [
            {"lat": 41.1, "lon": 44.1},
            {"lat": 41.2, "lon": 44.2},
            {"lat": 41.3, "lon": 44.3},
        ])
    def test_official_osm_api_fallback_rejects_oversized_bbox(self) -> None:
        with self.assertRaises(ValueError):
            worldbuild.fetch_osm_api_map({
                "west": 0, "south": 0, "east": 1, "north": 1
            })

    def test_overpass_endpoint_fallbacks_include_current_global_mirrors(self) -> None:
        self.assertIn("https://overpass.private.coffee/api/interpreter", worldbuild.OVERPASS_ENDPOINTS)
        self.assertIn("https://maps.vk.com/osm/tools/overpass/api/interpreter", worldbuild.OVERPASS_ENDPOINTS)
        self.assertIn("https://overpass-api.de/api/interpreter", worldbuild.OVERPASS_ENDPOINTS)
        self.assertNotIn("https://overpass.kumi.systems/api/interpreter", worldbuild.OVERPASS_ENDPOINTS)

    def test_overpass_query_contains_whitespace_and_bounded_bbox(self) -> None:
        query = worldbuild.overpass_query(self.manifest["area_of_interest"])
        self.assertIn("\n", query)
        self.assertIn('way["building"]', query)
        self.assertIn("(41.708,44.728,41.758,44.794)", query)
        self.assertIn("out geom;", query)

    def test_feature_geometry_keeps_dem_elevation_samples(self) -> None:
        element = {
            "type": "way",
            "id": 101,
            "tags": {"building": "apartments", "building:levels": "5"},
            "geometry": [
                {"lon": 1.0, "lat": 1.0},
                {"lon": 2.0, "lat": 1.0},
                {"lon": 2.0, "lat": 2.0},
                {"lon": 1.0, "lat": 1.0},
            ],
        }
        feature = worldbuild.build_feature(
            element, IdentityTransformer(), 0.0, 0.0, self.manifest,
            lambda east, north: 100.0 + east + north,
        )
        self.assertIsNotNone(feature)
        props = feature["properties"]
        self.assertEqual(props["surface_elevation_source"], "declared_dsm_sample")
        self.assertEqual(props["surface_model_kind"], "DSM")
        self.assertEqual(len(props["surface_elevations_m"]), 4)
        self.assertIsInstance(props["surface_elevation_m"], float)
        self.assertEqual(props["category"], "building")


    def test_dsm_report_warnings_do_not_claim_dem_is_missing(self) -> None:
        warnings = worldbuild.build_report_warnings(
            True, "DSM", {"selected_dataset": "Copernicus GLO-90"},
            "overpass", {},
        )
        self.assertTrue(any("GLO-90 is a Digital Surface Model" in item for item in warnings))
        self.assertFalse(any("No --dem means" in item for item in warnings))
        self.assertTrue(any("Building bases on DSM are approximated" in item for item in warnings))

    def test_missing_dem_report_warns_about_flat_zero_height_placeholder(self) -> None:
        warnings = worldbuild.build_report_warnings(
            False, "DSM", {}, "overpass", {},
        )
        self.assertTrue(any("No --dem means elevation samples are not attached" in item for item in warnings))
        self.assertFalse(any("Building bases on DSM are approximated" in item for item in warnings))

    def test_dtm_report_does_not_add_dsm_building_base_warning(self) -> None:
        warnings = worldbuild.build_report_warnings(
            True, "DTM", {"selected_dataset": "Survey DTM"},
            "osm_api_map_tiled", {"osm_api_incomplete_ways": 2},
        )
        self.assertTrue(any("declared DTM must be verified" in item for item in warnings))
        self.assertFalse(any("Building bases on DSM are approximated" in item for item in warnings))
        self.assertTrue(any("skipped 2 ways" in item for item in warnings))


if __name__ == "__main__":
    unittest.main(verbosity=2)
