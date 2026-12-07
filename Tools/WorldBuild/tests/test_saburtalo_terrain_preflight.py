from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "Tools" / "WorldBuild" / "validate_saburtalo_terrain.py"
spec = importlib.util.spec_from_file_location("ridge_terrain_preflight", SCRIPT)
terrain = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(terrain)


class SaburtaloTerrainImportPreflightTests(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads(
            (ROOT / "Tools" / "WorldBuild" / "saburtalo_world_manifest.json")
            .read_text(encoding="utf-8")
        )
        self.source = {
            "schema": "ridge.saburtalo.dem-source.v1",
            "surface_model_kind": "DSM",
            "selected_dataset": "GLO-90",
            "worlddem_product": "WorldDEM-90",
            "source_resolution_m": 90,
            "vertical_datum": "EGM2008 (EPSG:3855)",
            "sha256": "dem-hash",
            "adapted_data_notice": "produced using Copernicus WorldDEM-90",
            "required_disclaimer": "Use of the Copernicus WorldDEM-90",
        }
        self.package = {
            "surface_model_kind": "DSM",
            "elevation_source": "GLO-90",
            "elevation_source_resolution_m": 90,
            "elevation_source_sha256": "dem-hash",
            "elevation_vertical_datum": "EGM2008 (EPSG:3855)",
        }
        self.report = self._heightmap_report(size=3)

    def _heightmap_report(self, size=3):
        from pyproj import Transformer
        from rasterio.warp import transform_bounds

        coordinates = self.manifest["coordinate_system"]
        bbox = self.manifest["area_of_interest"]
        crs = coordinates["projected_crs"]
        projected = transform_bounds(
            coordinates["source_crs"], crs,
            bbox["west"], bbox["south"], bbox["east"], bbox["north"],
            densify_pts=21,
        )
        buffer = self.manifest["world_clip"]["buffer_m"]
        left, bottom, right, top = (
            projected[0] - buffer, projected[1] - buffer,
            projected[2] + buffer, projected[3] + buffer,
        )
        easting, northing = Transformer.from_crs(
            coordinates["source_crs"], crs, always_xy=True
        ).transform(
            coordinates["world_origin_longitude"],
            coordinates["world_origin_latitude"],
        )
        min_z, max_z = 100.0, 600.0
        return {
            "status": "HEIGHTMAP_READY",
            "dimensions": [size, size],
            "coverage": 1.0,
            "valid_sample_count": size * size,
            "source_model_type": "DSM",
            "source_sha256": "dem-hash",
            "source_resolution_m": 90,
            "source_vertical_datum": "EGM2008 (EPSG:3855)",
            "elevation_min_m": min_z,
            "elevation_max_m": max_z,
            "projected_bounds_m": {
                "buffer_m": buffer,
                "left": left, "bottom": bottom, "right": right, "top": top,
            },
            "landscape_vertex_bounds_local_m": {
                "min_x": left - easting, "min_y": bottom - northing,
                "max_x": right - easting, "max_y": top - northing,
            },
            "landscape_transform": {
                "x_scale_cm": (right - left) / (size - 1) * 100.0,
                "y_scale_cm": (top - bottom) / (size - 1) * 100.0,
                "z_scale": (max_z - min_z) * 100.0 / 512.0,
                "actor_location_z_cm": (min_z + max_z) * 50.0,
                "height_samples_align_to_landscape_vertices": True,
                "heightmap_first_row_edge": "north",
                "heightmap_last_row_edge": "south",
                "raster_pixel_centres_match_landscape_vertices": True,
            },
        }

    def _validate(self, **changes):
        args = {
            "image_shape": (3, 3),
            "image_dtype": "uint16",
            "image_mode": "I;16",
            "image_min": 0,
            "image_max": 65535,
            "actual_dem_sha256": "dem-hash",
            "heightmap_report": self.report,
            "dem_source": self.source,
            "package_metadata": self.package,
            "manifest": self.manifest,
        }
        args.update(changes)
        return terrain.validate_terrain_contract(**args)

    def test_consistent_glo90_heightmap_and_package_pass_all_checks(self):
        result = self._validate()
        self.assertEqual(result["status"], "PASS", result["checks"])
        self.assertEqual(result["failed"], 0)

    def test_actual_geotiff_hash_must_match_downloader_sidecar(self):
        result = self._validate(actual_dem_sha256="tampered-raster-hash")
        self.assertEqual(result["status"], "FAIL")
        self.assertTrue(any(
            item["id"] == "elevation_raster_sha256_valid" and item["status"] == "FAIL"
            for item in result["checks"]
        ))

    def test_heightmap_source_resolution_mismatch_fails(self):
        report = dict(self.report)
        report["source_resolution_m"] = 30
        result = self._validate(heightmap_report=report)
        self.assertEqual(result["status"], "FAIL")
        self.assertTrue(any(
            item["id"] == "elevation_resolution_consistent" and item["status"] == "FAIL"
            for item in result["checks"]
        ))

    def test_dsm_sidecar_cannot_be_misrepresented_as_dtm(self):
        report = dict(self.report)
        report["source_model_type"] = "DTM"
        package = dict(self.package)
        package["surface_model_kind"] = "DTM"
        result = self._validate(heightmap_report=report, package_metadata=package)
        self.assertEqual(result["status"], "FAIL")
        self.assertTrue(any(
            item["id"] == "surface_model_kind_consistent" and item["status"] == "FAIL"
            for item in result["checks"]
        ))

    def test_landscape_z_scale_or_actor_origin_mismatch_fails(self):
        report = json.loads(json.dumps(self.report))
        report["landscape_transform"]["z_scale"] += 5.0
        result = self._validate(heightmap_report=report)
        self.assertEqual(result["status"], "FAIL")
        self.assertTrue(any(
            item["id"] == "heightmap_xy_z_transform" and item["status"] == "FAIL"
            for item in result["checks"]
        ))

    def test_heightmap_bit_depth_or_source_coverage_failure_is_detected(self):
        result = self._validate(image_dtype="uint8", image_mode="L")
        self.assertEqual(result["status"], "FAIL")
        self.assertTrue(any(
            item["id"] == "heightmap_16bit_grayscale" and item["status"] == "FAIL"
            for item in result["checks"]
        ))
        result = self._validate(image_max=64000)
        self.assertTrue(any(
            item["id"] == "heightmap_uses_full_unsigned_range" and item["status"] == "FAIL"
            for item in result["checks"]
        ))


if __name__ == "__main__":
    unittest.main(verbosity=2)
