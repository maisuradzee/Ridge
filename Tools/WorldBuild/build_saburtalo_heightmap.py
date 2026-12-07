#!/usr/bin/env python3
"""Reproject a local Copernicus DEM tile and create an Unreal Landscape heightmap."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "Tools" / "WorldBuild" / "saburtalo_world_manifest.json"


def landscape_grid_parameters(
    left: float, bottom: float, right: float, top: float, size: int
) -> dict[str, float]:
    """Return a raster transform envelope whose pixel centres equal Landscape vertices.

    A Landscape with N vertices has N-1 intervals. Rasterio's affine transform
    locates pixel centres half a pixel inside the outer bounds, so the sampling
    envelope must extend half an interval beyond each Landscape edge.
    """
    import math

    values = (left, bottom, right, top)
    if size < 2 or not all(math.isfinite(float(value)) for value in values):
        raise ValueError("Landscape bounds must be finite and size must be at least 2")
    if right <= left or top <= bottom:
        raise ValueError("Landscape bounds must have positive width and height")

    pixel_width = (right - left) / float(size - 1)
    pixel_height = (top - bottom) / float(size - 1)
    return {
        "pixel_width_m": pixel_width,
        "pixel_height_m": pixel_height,
        "raster_left_m": left - pixel_width * 0.5,
        "raster_bottom_m": bottom - pixel_height * 0.5,
        "raster_right_m": right + pixel_width * 0.5,
        "raster_top_m": top + pixel_height * 0.5,
    }


def expand_projected_bounds(
    bounds: tuple[float, float, float, float],
    buffer_m: float,
) -> tuple[float, float, float, float]:
    """Expand projected (left, bottom, right, top) bounds by a finite metre buffer."""
    import math

    if len(bounds) != 4 or not all(math.isfinite(float(value)) for value in bounds):
        raise ValueError("Projected bounds must contain four finite values")
    if not math.isfinite(float(buffer_m)) or float(buffer_m) < 0 or float(buffer_m) > 5000:
        raise ValueError("Landscape buffer must be finite and between 0 and 5000 metres")
    left, bottom, right, top = (float(value) for value in bounds)
    if right <= left or top <= bottom:
        raise ValueError("Projected bounds must have positive width and height")
    return (
        left - float(buffer_m),
        bottom - float(buffer_m),
        right + float(buffer_m),
        top + float(buffer_m),
    )


def load_elevation_source_metadata(
    dem_path: Path,
    surface_model_kind: str,
) -> dict[str, object]:
    """Load downloader provenance and reject DSM/DTM label mismatches."""
    sidecar = dem_path.with_suffix(".json")
    if not sidecar.is_file():
        return {
            "source": "operator_supplied_raster",
            "selected_dataset": None,
            "worlddem_product": None,
            "source_resolution_m": None,
            "adapted_data_notice": (
                "The elevation raster was supplied by the build operator. "
                "Retain its original source attribution and licence."
            ),
            "required_disclaimer": None,
            "vertical_datum": None,
            "sha256": None,
            "download_url": None,
        }

    payload = json.loads(sidecar.read_text(encoding="utf-8"))
    if payload.get("schema") != "ridge.saburtalo.dem-source.v1":
        return {
            "source": "operator_supplied_raster",
            "selected_dataset": None,
            "worlddem_product": None,
            "source_resolution_m": None,
            "adapted_data_notice": (
                "The elevation raster was supplied by the build operator. "
                "Retain its original source attribution and licence."
            ),
            "required_disclaimer": None,
            "vertical_datum": None,
            "sha256": None,
            "download_url": None,
        }
    declared_kind = payload.get("surface_model_kind")
    if declared_kind != surface_model_kind:
        raise ValueError(
            f"DEM sidecar declares {declared_kind!r}, but the build requested "
            f"{surface_model_kind!r}. Do not relabel a DSM as a DTM or vice versa."
        )
    return {
        "source": payload.get("source", "Copernicus DEM"),
        "selected_dataset": payload.get("selected_dataset"),
        "worlddem_product": payload.get("worlddem_product"),
        "source_resolution_m": payload.get("source_resolution_m"),
        "adapted_data_notice": payload.get("adapted_data_notice"),
        "required_disclaimer": payload.get("required_disclaimer"),
        "vertical_datum": payload.get("vertical_datum"),
        "sha256": payload.get("sha256"),
        "download_url": payload.get("download_url"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dem", type=Path, required=True, help="Local source GeoTIFF, e.g. Copernicus GLO-30 or GLO-90")
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--size", type=int, default=2017, help="Landscape heightmap dimension; default 2017")
    parser.add_argument("--surface-model-kind", choices=("DSM", "DTM"), default="DSM",
                        help="Declare source raster type; Copernicus GLO-30 and GLO-90 are DSMs, not bare-earth DTMs")
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()

    if args.size < 2:
        parser.error("--size must be at least 2")
    if not args.dem.is_file():
        parser.error(f"DEM file not found: {args.dem}")
    try:
        source_metadata = load_elevation_source_metadata(args.dem, args.surface_model_kind)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        parser.error(f"Invalid elevation source metadata: {exc}")

    try:
        import numpy as np
        import rasterio
        from PIL import Image
        from rasterio.enums import Resampling
        from rasterio.transform import from_origin
        from rasterio.warp import reproject, transform_bounds
        from pyproj import Transformer
    except ImportError as exc:
        raise SystemExit(
            "Missing terrain dependencies. Install Tools/WorldBuild/requirements.txt"
        ) from exc

    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    bbox = manifest["area_of_interest"]
    crs = manifest["coordinate_system"]["projected_crs"]
    out_dir = ROOT / "RIDGE_GIS" / "Data" / "WorldBuild" / "generated"
    out_dir.mkdir(parents=True, exist_ok=True)
    output = args.output or (out_dir / f"saburtalo_height_{args.size}.png")
    output.parent.mkdir(parents=True, exist_ok=True)

    projected_bounds = transform_bounds(
        "EPSG:4326",
        crs,
        bbox["west"],
        bbox["south"],
        bbox["east"],
        bbox["north"],
        densify_pts=21,
    )
    clip_buffer_m = float(manifest.get("world_clip", {}).get("buffer_m", 0.0))
    left, bottom, right, top = expand_projected_bounds(projected_bounds, clip_buffer_m)
    x_span_m = right - left
    y_span_m = top - bottom
    if x_span_m <= 0 or y_span_m <= 0:
        raise SystemExit("Invalid projected area of interest")

    grid = landscape_grid_parameters(left, bottom, right, top, args.size)
    destination = np.full((args.size, args.size), np.nan, dtype=np.float32)
    destination_transform = from_origin(
        grid["raster_left_m"],
        grid["raster_top_m"],
        grid["pixel_width_m"],
        grid["pixel_height_m"],
    )

    coordinates = manifest["coordinate_system"]
    origin_easting, origin_northing = Transformer.from_crs(
        coordinates["source_crs"], crs, always_xy=True
    ).transform(
        float(coordinates["world_origin_longitude"]),
        float(coordinates["world_origin_latitude"]),
    )
    local_left = left - origin_easting
    local_bottom = bottom - origin_northing
    local_right = right - origin_easting
    local_top = top - origin_northing

    with rasterio.open(args.dem) as source:
        if source.crs is None:
            raise SystemExit("Source DEM has no CRS. Assign its real CRS before processing.")
        source_crs = str(source.crs)
        reproject(
            source=rasterio.band(source, 1),
            destination=destination,
            src_transform=source.transform,
            src_crs=source.crs,
            src_nodata=source.nodata,
            dst_transform=destination_transform,
            dst_crs=crs,
            dst_nodata=np.nan,
            resampling=Resampling.bilinear,
        )

    valid = np.isfinite(destination)
    valid_count = int(valid.sum())
    if valid_count < int(args.size * args.size * 0.90):
        coverage = valid_count / float(args.size * args.size)
        raise SystemExit(
            f"DEM coverage is only {coverage:.1%}; provide a GeoTIFF covering the full Saburtalo AOI."
        )

    min_elevation = float(np.nanmin(destination))
    max_elevation = float(np.nanmax(destination))
    vertical_range = max_elevation - min_elevation
    if vertical_range <= 0.01:
        raise SystemExit("DEM elevation range is too small to create a useful Landscape heightmap.")

    filled = np.where(valid, destination, min_elevation)
    normalized = np.clip((filled - min_elevation) / vertical_range, 0.0, 1.0)
    height_u16 = np.rint(normalized * 65535.0).astype(np.uint16)
    Image.fromarray(height_u16, mode="I;16").save(output)

    # UE Landscape height encoding is centered on 32768, with ZScale/128 cm per sample.
    # Place the actor at the elevation midpoint so the decoded values retain the source datum.
    landscape_z_scale_cm = vertical_range * 100.0 / 512.0
    metadata = {
        "schema": "ridge.saburtalo.heightmap-report.v1",
        "status": "HEIGHTMAP_READY",
        "built_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_dem": str(args.dem),
        "source_dem_crs": source_crs,
        "source_model_type": args.surface_model_kind,
        "source": source_metadata.get("source"),
        "selected_dataset": source_metadata.get("selected_dataset"),
        "worlddem_product": source_metadata.get("worlddem_product"),
        "source_resolution_m": source_metadata.get("source_resolution_m"),
        "source_vertical_datum": source_metadata.get("vertical_datum"),
        "source_sha256": source_metadata.get("sha256"),
        "source_download_url": source_metadata.get("download_url"),
        "source_notice": source_metadata.get("adapted_data_notice"),
        "subsequent_user_disclaimer": source_metadata.get("required_disclaimer"),
        "source_model_warning": (
            f"{source_metadata.get('selected_dataset') or 'The declared DSM'} is a Digital Surface Model "
            "and includes buildings, infrastructure and vegetation; it is not bare-earth terrain."
            if args.surface_model_kind == "DSM" else
            "The supplied raster is declared by the operator to be a bare-earth DTM; verify survey date, vertical datum, resolution and coverage."
        ),
        "target_crs": crs,
        "heightmap": str(output),
        "dimensions": [args.size, args.size],
        "valid_sample_count": valid_count,
        "coverage": round(valid_count / float(args.size * args.size), 6),
        "elevation_min_m": round(min_elevation, 3),
        "elevation_max_m": round(max_elevation, 3),
        "elevation_range_m": round(vertical_range, 3),
        "elevation_mean_m": round(float(np.nanmean(destination)), 3),
        "projected_bounds_m": {
            "buffer_m": clip_buffer_m,
            "bounds_policy": "projected AOI expanded by manifest world_clip.buffer_m",
            "left": round(left, 3),
            "bottom": round(bottom, 3),
            "right": round(right, 3),
            "top": round(top, 3)
        },
        "landscape_vertex_bounds_local_m": {
            "min_x": round(local_left, 3),
            "min_y": round(local_bottom, 3),
            "max_x": round(local_right, 3),
            "max_y": round(local_top, 3),
        },
        "landscape_corner_coordinates_local_cm": {
            "southwest": [round(local_left * 100.0, 3), round(local_bottom * 100.0, 3)],
            "southeast": [round(local_right * 100.0, 3), round(local_bottom * 100.0, 3)],
            "northwest": [round(local_left * 100.0, 3), round(local_top * 100.0, 3)],
            "northeast": [round(local_right * 100.0, 3), round(local_top * 100.0, 3)],
        },
        "landscape_transform": {
            "x_scale_cm": round(grid["pixel_width_m"] * 100.0, 4),
            "y_scale_cm": round(grid["pixel_height_m"] * 100.0, 4),
            "z_scale": round(landscape_z_scale_cm, 4),
            "actor_location_z_cm": round((min_elevation + max_elevation) * 50.0, 3),
            "height_samples_align_to_landscape_vertices": True,
            "heightmap_first_row_edge": "north",
            "heightmap_last_row_edge": "south",
            "raster_pixel_bounds_m": {
                "left": round(grid["raster_left_m"], 3),
                "bottom": round(grid["raster_bottom_m"], 3),
                "right": round(grid["raster_right_m"], 3),
                "top": round(grid["raster_top_m"], 3),
            },
            "raster_pixel_centres_match_landscape_vertices": True,
            "placement_note": (
                "Use landscape_vertex_bounds_local_m for XY placement relative to the manifest world origin. "
                "Verify Landscape import row orientation in UE 5.8; the PNG first row represents north."
            ),
        },
        "source_resolution_warning": (
            f"Resampling does not add detail. The selected source has nominal "
            f"{source_metadata.get('source_resolution_m')} m spacing "
            f"({source_metadata.get('selected_dataset')}); curb, stair, retaining-wall "
            "and building-pad corrections need finer survey data."
            if source_metadata.get("source_resolution_m") else
            "Resampling does not add detail. Source resolution must be taken from the operator-supplied GeoTIFF metadata; curb, stair, retaining-wall and building-pad corrections need finer survey data."
        ),
        "height_encoding": "16-bit unsigned PNG, 0=min elevation, 65535=max elevation; import using the transform above.",
    }
    report_path = output.with_suffix(".json")
    report_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(metadata, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
