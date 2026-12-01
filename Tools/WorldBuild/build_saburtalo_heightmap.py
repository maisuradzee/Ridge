#!/usr/bin/env python3
"""Reproject a local Copernicus DEM tile and create an Unreal Landscape heightmap."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "Tools" / "WorldBuild" / "saburtalo_world_manifest.json"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dem", type=Path, required=True, help="Local source GeoTIFF, e.g. Copernicus GLO-30")
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--size", type=int, default=2017, help="Landscape heightmap dimension; default 2017")
    parser.add_argument("--surface-model-kind", choices=("DSM", "DTM"), default="DSM",
                        help="Declare source raster type; Copernicus GLO-30 is a DSM, not a bare-earth DTM")
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()

    if args.size < 2:
        parser.error("--size must be at least 2")
    if not args.dem.is_file():
        parser.error(f"DEM file not found: {args.dem}")

    try:
        import numpy as np
        import rasterio
        from PIL import Image
        from rasterio.enums import Resampling
        from rasterio.transform import from_bounds
        from rasterio.warp import reproject, transform_bounds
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
    left, bottom, right, top = projected_bounds
    x_span_m = right - left
    y_span_m = top - bottom
    if x_span_m <= 0 or y_span_m <= 0:
        raise SystemExit("Invalid projected area of interest")

    destination = np.full((args.size, args.size), np.nan, dtype=np.float32)
    destination_transform = from_bounds(left, bottom, right, top, args.size, args.size)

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
        "source_notice": "produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved.",
        "subsequent_user_disclaimer": "The organisations in charge of the Copernicus programme by law or by delegation do not incur any liability for any use of the Copernicus WorldDEM-30.",
        "source_model_warning": (
            "Copernicus GLO-30 is a Digital Surface Model (DSM) and includes buildings, infrastructure and vegetation; it is not bare-earth terrain."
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
            "left": round(left, 3),
            "bottom": round(bottom, 3),
            "right": round(right, 3),
            "top": round(top, 3)
        },
        "landscape_transform": {
            "x_scale_cm": round(x_span_m * 100.0 / (args.size - 1), 4),
            "y_scale_cm": round(y_span_m * 100.0 / (args.size - 1), 4),
            "z_scale": round(landscape_z_scale_cm, 4),
            "actor_location_z_cm": round((min_elevation + max_elevation) * 50.0, 3),
        },
        "source_resolution_warning": "Resampling does not add detail. GLO-30 has approximately 30 m source spacing; curb, stair, retaining-wall and building-pad corrections need finer survey data.",
        "height_encoding": "16-bit unsigned PNG, 0=min elevation, 65535=max elevation; import using the transform above.",
    }
    report_path = output.with_suffix(".json")
    report_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(metadata, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
