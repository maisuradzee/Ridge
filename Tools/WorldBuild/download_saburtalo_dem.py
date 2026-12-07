#!/usr/bin/env python3
"""Download a public Copernicus DEM tile covering RIDGE Saburtalo.

The preferred source is GLO-30 Public. If that exact public tile is unavailable,
the downloader falls back to GLO-90 and records the coarser source resolution.
Copernicus DEM is a DSM, never a bare-earth DTM.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
MANIFEST_DEFAULT = ROOT / "Tools" / "WorldBuild" / "saburtalo_world_manifest.json"
USER_AGENT = "RIDGE-Saburtalo-DEM/1.0 (https://github.com/maisuradzee/Ridge)"
ATTRIBUTION = (
    "© DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 "
    "provided under COPERNICUS by the European Union and ESA; all rights reserved."
)


def _degree_token(value: float, axis: str) -> str:
    degree = math.floor(float(value))
    if axis == "lat":
        prefix = "N" if degree >= 0 else "S"
        return f"{prefix}{abs(degree):02d}_00"
    if axis == "lon":
        prefix = "E" if degree >= 0 else "W"
        return f"{prefix}{abs(degree):03d}_00"
    raise ValueError("axis must be 'lat' or 'lon'")


def copernicus_tile_name(latitude: float, longitude: float, resolution_arcseconds: int) -> str:
    if resolution_arcseconds not in {10, 30}:
        raise ValueError("Copernicus GLO-30 uses 10 arc-seconds; GLO-90 uses 30")
    return (
        f"Copernicus_DSM_COG_{resolution_arcseconds}_"
        f"{_degree_token(latitude, 'lat')}_{_degree_token(longitude, 'lon')}_DEM"
    )


def build_candidates(latitude: float, longitude: float) -> list[dict[str, Any]]:
    return [
        {
            "dataset": "GLO-30 Public",
            "resolution_arcseconds": 10,
            "resolution_m": 30,
            "bucket": "copernicus-dem-30m",
            "tile_name": copernicus_tile_name(latitude, longitude, 10),
        },
        {
            "dataset": "GLO-90",
            "resolution_arcseconds": 30,
            "resolution_m": 90,
            "bucket": "copernicus-dem-90m",
            "tile_name": copernicus_tile_name(latitude, longitude, 30),
        },
    ]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_candidate(candidate: dict[str, Any], destination: Path) -> dict[str, Any]:
    tile_name = str(candidate["tile_name"])
    url = (
        f"https://{candidate['bucket']}.s3.amazonaws.com/"
        f"{tile_name}/{tile_name}.tif"
    )
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "image/tiff,application/octet-stream"},
        method="GET",
    )
    temporary = destination.with_suffix(destination.suffix + ".part")
    temporary.unlink(missing_ok=True)
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            content_length = response.headers.get("Content-Length")
            expected_bytes = int(content_length) if content_length else None
            with temporary.open("wb") as output:
                total = 0
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    output.write(chunk)
                    total += len(chunk)
        if total == 0 or (expected_bytes is not None and total != expected_bytes):
            raise RuntimeError(
                f"Incomplete Copernicus tile download: received {total} bytes; "
                f"expected {expected_bytes}"
            )
        os.replace(temporary, destination)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise

    try:
        import rasterio
        from rasterio.warp import transform_bounds
    except ImportError as exc:
        destination.unlink(missing_ok=True)
        raise RuntimeError(
            "Missing rasterio. Install Tools/WorldBuild/requirements.txt before validating the DEM."
        ) from exc

    with rasterio.open(destination) as raster:
        if raster.crs is None or raster.width < 100 or raster.height < 100:
            destination.unlink(missing_ok=True)
            raise RuntimeError("Downloaded Copernicus tile has missing CRS or implausible dimensions")
        source_bounds = raster.bounds
        details = {
            "crs": raster.crs.to_string(),
            "width": raster.width,
            "height": raster.height,
            "band_count": raster.count,
            "dtype": raster.dtypes[0] if raster.count else None,
            "nodata": raster.nodata,
            "bounds": {
                "left": float(source_bounds.left),
                "bottom": float(source_bounds.bottom),
                "right": float(source_bounds.right),
                "top": float(source_bounds.top),
            },
            "transform": [float(value) for value in raster.transform[:6]],
        }

    return {
        **candidate,
        "url": url,
        "file_size_bytes": destination.stat().st_size,
        "sha256": sha256_file(destination),
        "raster": details,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=MANIFEST_DEFAULT)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument(
        "--allow-glo90-fallback",
        action="store_true",
        default=True,
        help="Use GLO-90 if the exact GLO-30 Public tile is unavailable (default: enabled).",
    )
    args = parser.parse_args()

    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    bbox = manifest["area_of_interest"]
    output = args.output or (
        ROOT / "RIDGE_GIS" / "Data" / "WorldBuild" / "raw" / "saburtalo_copernicus_dem.tif"
    )
    output.parent.mkdir(parents=True, exist_ok=True)

    candidates = build_candidates(
        (float(bbox["south"]) + float(bbox["north"])) * 0.5,
        (float(bbox["west"]) + float(bbox["east"])) * 0.5,
    )
    failures: list[str] = []
    selected: dict[str, Any] | None = None
    for index, candidate in enumerate(candidates):
        if index > 0 and not args.allow_glo90_fallback:
            break
        try:
            selected = download_candidate(candidate, output)
            break
        except urllib.error.HTTPError as exc:
            failures.append(
                f"{candidate['dataset']} {candidate['tile_name']}: HTTP {exc.code} {exc.reason}"
            )
            if exc.code not in {403, 404, 410}:
                break
        except (urllib.error.URLError, TimeoutError, OSError, RuntimeError, ValueError) as exc:
            failures.append(f"{candidate['dataset']} {candidate['tile_name']}: {exc}")
            # A second product resolution is an acceptable fallback for broad relief,
            # but it must remain explicitly labelled and must not be represented as GLO-30.
            continue

    if selected is None:
        raise SystemExit("Could not obtain a public Copernicus elevation tile:\n" + "\n".join(failures))

    sidecar = {
        "schema": "ridge.saburtalo.dem-source.v1",
        "downloaded_at_utc": datetime.now(timezone.utc).isoformat(),
        "surface_model_kind": "DSM",
        "vertical_datum": "EGM2008 (EPSG:3855)",
        "source": "Copernicus DEM",
        "selected_dataset": selected["dataset"],
        "source_resolution_m": selected["resolution_m"],
        "tile_name": selected["tile_name"],
        "download_url": selected["url"],
        "file": str(output),
        "file_size_bytes": selected["file_size_bytes"],
        "sha256": selected["sha256"],
        "raster": selected["raster"],
        "area_of_interest": bbox,
        "license": "Copernicus WorldDEM licence; free use subject to attribution and disclaimer terms",
        "required_attribution": ATTRIBUTION,
        "required_disclaimer": (
            "The organisations in charge of the Copernicus programme by law or by delegation "
            "do not incur any liability for any use of the Copernicus WorldDEM-30."
        ),
        "limitations": [
            "This is a Digital Surface Model (DSM), not a bare-earth DTM.",
            "Buildings, infrastructure and vegetation can influence elevations.",
            "Resampling to a finer Landscape grid does not create new terrain detail.",
            "Final roadbeds, curbs, building pads, stairs and ramps still require survey-grade DTM or authored corrections.",
        ],
        "fallback_history": failures,
    }
    sidecar_path = output.with_suffix(".json")
    sidecar_path.write_text(json.dumps(sidecar, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(sidecar, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
