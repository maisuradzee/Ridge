#!/usr/bin/env python3
"""Validate the Saburtalo heightmap, Landscape transform and shared DSM provenance.

This is a source/data preflight only. It does not create or import an Unreal
Landscape actor, validate row orientation in the Editor, or bake collision/NavMesh.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST = ROOT / "Tools" / "WorldBuild" / "saburtalo_world_manifest.json"


def _near(actual: float, expected: float, tolerance: float = 0.02) -> bool:
    return math.isfinite(float(actual)) and abs(float(actual) - float(expected)) <= tolerance


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_terrain_contract(
    *,
    image_shape: tuple[int, ...],
    image_dtype: str,
    image_mode: str,
    image_min: int,
    image_max: int,
    actual_dem_sha256: str,
    heightmap_report: dict[str, Any],
    dem_source: dict[str, Any],
    package_metadata: dict[str, Any],
    manifest: dict[str, Any],
) -> dict[str, Any]:
    """Return a detailed PASS/FAIL contract report without mutating any asset."""
    checks: list[dict[str, Any]] = []

    def add(check_id: str, passed: bool, detail: str) -> None:
        checks.append({
            "id": check_id,
            "status": "PASS" if passed else "FAIL",
            "detail": detail,
        })

    size = int(heightmap_report.get("dimensions", [0, 0])[0])
    dimensions = heightmap_report.get("dimensions")
    add(
        "heightmap_dimensions",
        isinstance(dimensions, list) and dimensions == [size, size]
        and len(image_shape) == 2 and image_shape == (size, size)
        and size >= 2,
        f"report={dimensions}; image_shape={image_shape}",
    )
    add(
        "heightmap_16bit_grayscale",
        image_dtype == "uint16" and image_mode in {"I;16", "I;16L", "I;16B", "I"},
        f"mode={image_mode}; dtype={image_dtype}",
    )
    add(
        "heightmap_uses_full_unsigned_range",
        int(image_min) <= 1 and int(image_max) >= 65534,
        f"observed pixel range=[{image_min}, {image_max}]",
    )

    source_kind = dem_source.get("surface_model_kind")
    report_kind = heightmap_report.get("source_model_type")
    package_kind = package_metadata.get("surface_model_kind")
    add(
        "surface_model_kind_consistent",
        source_kind in {"DSM", "DTM"} and source_kind == report_kind == package_kind,
        f"sidecar={source_kind}; heightmap={report_kind}; package={package_kind}",
    )

    selected = dem_source.get("selected_dataset")
    source_resolution = dem_source.get("source_resolution_m")
    expected_product = "WorldDEM-30" if source_resolution == 30 else (
        "WorldDEM-90" if source_resolution == 90 else None
    )
    add(
        "copernicus_product_resolution",
        selected in {"GLO-30 Public", "GLO-90"}
        and expected_product == dem_source.get("worlddem_product")
        and ((selected == "GLO-30 Public" and source_resolution == 30)
             or (selected == "GLO-90" and source_resolution == 90)),
        f"dataset={selected}; resolution_m={source_resolution}; product={dem_source.get('worlddem_product')}",
    )
    add(
        "worlddem_notice_and_disclaimer",
        expected_product is not None
        and expected_product in str(dem_source.get("adapted_data_notice", ""))
        and expected_product in str(dem_source.get("required_disclaimer", "")),
        f"expected product notice/disclaimer={expected_product}",
    )

    source_sha = dem_source.get("sha256")
    add(
        "elevation_raster_sha256_valid",
        bool(source_sha) and actual_dem_sha256 == source_sha,
        f"actual GeoTIFF SHA-256={actual_dem_sha256}; sidecar SHA-256={source_sha}",
    )
    add(
        "elevation_source_sha256_consistent",
        bool(source_sha)
        and source_sha == heightmap_report.get("source_sha256")
        and source_sha == package_metadata.get("elevation_source_sha256"),
        "DEM sidecar, heightmap report and GeoJSON package must identify the same raster SHA-256",
    )
    add(
        "elevation_resolution_consistent",
        source_resolution == heightmap_report.get("source_resolution_m")
        == package_metadata.get("elevation_source_resolution_m"),
        f"sidecar={source_resolution}; heightmap={heightmap_report.get('source_resolution_m')}; package={package_metadata.get('elevation_source_resolution_m')}",
    )
    add(
        "elevation_vertical_datum_consistent",
        dem_source.get("vertical_datum") == heightmap_report.get("source_vertical_datum")
        == package_metadata.get("elevation_vertical_datum"),
        f"sidecar={dem_source.get('vertical_datum')}; heightmap={heightmap_report.get('source_vertical_datum')}; package={package_metadata.get('elevation_vertical_datum')}",
    )

    coverage = float(heightmap_report.get("coverage", 0.0) or 0.0)
    sample_count = int(heightmap_report.get("valid_sample_count", 0) or 0)
    add(
        "landscape_sample_coverage",
        coverage >= 0.999 and sample_count == size * size,
        f"coverage={coverage}; valid_samples={sample_count}; expected={size * size}",
    )

    try:
        from pyproj import Transformer
        from rasterio.warp import transform_bounds

        coordinates = manifest["coordinate_system"]
        bbox = manifest["area_of_interest"]
        crs = coordinates["projected_crs"]
        projected = transform_bounds(
            coordinates["source_crs"], crs,
            float(bbox["west"]), float(bbox["south"]),
            float(bbox["east"]), float(bbox["north"]),
            densify_pts=21,
        )
        buffer_m = float(manifest["world_clip"]["buffer_m"])
        left, bottom, right, top = (
            float(projected[0]) - buffer_m,
            float(projected[1]) - buffer_m,
            float(projected[2]) + buffer_m,
            float(projected[3]) + buffer_m,
        )
        origin_e, origin_n = Transformer.from_crs(
            coordinates["source_crs"], crs, always_xy=True
        ).transform(
            float(coordinates["world_origin_longitude"]),
            float(coordinates["world_origin_latitude"]),
        )
        expected_local = {
            "min_x": left - origin_e,
            "min_y": bottom - origin_n,
            "max_x": right - origin_e,
            "max_y": top - origin_n,
        }
        actual_projected = heightmap_report.get("projected_bounds_m", {})
        projected_ok = all(_near(actual_projected.get(key, float("nan")), value, 0.05)
                           for key, value in {
                               "left": left, "bottom": bottom, "right": right, "top": top
                           }.items())
        add(
            "heightmap_projected_bounds_match_manifest",
            projected_ok and _near(actual_projected.get("buffer_m", float("nan")), buffer_m),
            f"expected_buffer_m={buffer_m}; actual={actual_projected}",
        )

        local = heightmap_report.get("landscape_vertex_bounds_local_m", {})
        local_ok = all(_near(local.get(key, float("nan")), value, 0.05)
                       for key, value in expected_local.items())
        add(
            "heightmap_local_bounds_match_world_origin",
            local_ok,
            f"expected={expected_local}; actual={local}",
        )

        transform = heightmap_report.get("landscape_transform", {})
        expected_x_scale = (right - left) / float(size - 1) * 100.0
        expected_y_scale = (top - bottom) / float(size - 1) * 100.0
        min_z = float(heightmap_report.get("elevation_min_m", float("nan")))
        max_z = float(heightmap_report.get("elevation_max_m", float("nan")))
        vertical_range = max_z - min_z
        expected_z_scale = vertical_range * 100.0 / 512.0
        expected_actor_z = (min_z + max_z) * 50.0
        scale_ok = (
            _near(transform.get("x_scale_cm", float("nan")), expected_x_scale, 0.05)
            and _near(transform.get("y_scale_cm", float("nan")), expected_y_scale, 0.05)
            and _near(transform.get("z_scale", float("nan")), expected_z_scale, 0.05)
            and _near(transform.get("actor_location_z_cm", float("nan")), expected_actor_z, 0.1)
        )
        add(
            "heightmap_xy_z_transform",
            scale_ok,
            f"expected=({expected_x_scale:.4f},{expected_y_scale:.4f},{expected_z_scale:.4f},{expected_actor_z:.3f}); actual={transform}",
        )
    except (ImportError, KeyError, TypeError, ValueError) as exc:
        add("heightmap_transform_math", False, f"Could not validate projected transform: {exc}")

    transform = heightmap_report.get("landscape_transform", {})
    add(
        "heightmap_pixel_centres_align_to_landscape_vertices",
        transform.get("height_samples_align_to_landscape_vertices") is True
        and transform.get("raster_pixel_centres_match_landscape_vertices") is True
        and transform.get("heightmap_first_row_edge") == "north"
        and transform.get("heightmap_last_row_edge") == "south",
        "N height samples are aligned to N Landscape vertices; pixel centre alignment and row orientation are explicitly recorded",
    )

    failures = [item for item in checks if item["status"] == "FAIL"]
    return {
        "schema": "ridge.saburtalo.terrain-import-preflight.v1",
        "status": "PASS" if not failures else "FAIL",
        "heightmap_dimensions": dimensions,
        "heightmap_pixel_dtype": image_dtype,
        "heightmap_pixel_mode": image_mode,
        "heightmap_pixel_min": int(image_min),
        "heightmap_pixel_max": int(image_max),
        "elevation_source": selected,
        "elevation_source_resolution_m": source_resolution,
        "elevation_source_sha256": source_sha,
        "actual_dem_sha256": actual_dem_sha256,
        "coverage": coverage,
        "checks": checks,
        "passed": len(checks) - len(failures),
        "failed": len(failures),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--heightmap", type=Path, required=True)
    parser.add_argument("--dem", type=Path, required=True, help="The exact source GeoTIFF used to create the heightmap")
    parser.add_argument("--heightmap-report", type=Path, required=True)
    parser.add_argument("--dem-source", type=Path, required=True)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--report", type=Path, default=None)
    args = parser.parse_args()

    for path in (args.heightmap, args.dem, args.heightmap_report, args.dem_source, args.package, args.manifest):
        if not path.is_file():
            raise SystemExit(f"Required terrain preflight input not found: {path}")

    try:
        import numpy as np
        from PIL import Image

        with Image.open(args.heightmap) as image:
            image.load()
            pixels = np.asarray(image)
            image_info = {
                "shape": tuple(int(value) for value in pixels.shape),
                "dtype": str(pixels.dtype),
                "mode": image.mode,
                "minimum": int(pixels.min()),
                "maximum": int(pixels.max()),
            }
        actual_dem_sha256 = sha256_file(args.dem)
        height_report = json.loads(args.heightmap_report.read_text(encoding="utf-8"))
        dem_source = json.loads(args.dem_source.read_text(encoding="utf-8"))
        package = json.loads(args.package.read_text(encoding="utf-8"))
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    except (ImportError, OSError, json.JSONDecodeError, ValueError) as exc:
        raise SystemExit(f"Could not load terrain preflight inputs: {exc}") from exc

    result = validate_terrain_contract(
        image_shape=image_info["shape"],
        image_dtype=image_info["dtype"],
        image_mode=image_info["mode"],
        image_min=image_info["minimum"],
        image_max=image_info["maximum"],
        actual_dem_sha256=actual_dem_sha256,
        heightmap_report=height_report,
        dem_source=dem_source,
        package_metadata=package.get("metadata", {}),
        manifest=manifest,
    )
    rendered = json.dumps(result, ensure_ascii=False, indent=2)
    print(rendered)
    report_path = args.report or (
        ROOT / "RIDGE_GIS" / "Data" / "QA" / "ridge_saburtalo_terrain_import_preflight.json"
    )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(rendered, encoding="utf-8")
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
