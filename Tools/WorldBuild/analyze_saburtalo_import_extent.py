#!/usr/bin/env python3
"""Analyze Saburtalo GIS geometry extent before the Unreal Editor import.

This is a data preflight, not a map clipping operation and not an Unreal runtime test.
It reports when full OSM way geometry extends beyond the gameplay authoring AOI.
"""

from __future__ import annotations

import argparse
import json
import math
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PACKAGE = ROOT / "RIDGE_GIS/Data/WorldBuild/generated/saburtalo_world.geojson"
DEFAULT_MANIFEST = ROOT / "Tools/WorldBuild/saburtalo_world_manifest.json"
DEFAULT_REPORT = ROOT / "RIDGE_GIS/Data/QA/ridge_saburtalo_import_extent_preflight.json"
TILE_SIZE_M = 256.0


def finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def positions(value: Any) -> Iterable[tuple[float, float]]:
    """Yield XY pairs from Point, LineString, Polygon or Multi* local geometry."""
    if not isinstance(value, (list, tuple)):
        return
    if len(value) >= 2 and finite_number(value[0]) and finite_number(value[1]):
        yield float(value[0]), float(value[1])
        return
    for child in value:
        yield from positions(child)


def clip_segment_to_bounds(
    start: tuple[float, float],
    end: tuple[float, float],
    bounds: dict[str, float],
) -> tuple[tuple[float, float], tuple[float, float]] | None:
    """Liang–Barsky clip of a line segment to the buffered world rectangle."""
    x0, y0 = (float(start[0]), float(start[1]))
    x1, y1 = (float(end[0]), float(end[1]))
    xmin = float(bounds["min_x_m"])
    ymin = float(bounds["min_y_m"])
    xmax = float(bounds["max_x_m"])
    ymax = float(bounds["max_y_m"])
    dx, dy = x1 - x0, y1 - y0
    t0, t1 = 0.0, 1.0
    for p, q in (
        (-dx, x0 - xmin),
        (dx, xmax - x0),
        (-dy, y0 - ymin),
        (dy, ymax - y0),
    ):
        if abs(p) < 1e-12:
            if q < -1e-9:
                return None
            continue
        ratio = q / p
        if p < 0:
            t0 = max(t0, ratio)
        else:
            t1 = min(t1, ratio)
        if t0 - t1 > 1e-12:
            return None
    return (
        (x0 + t0 * dx, y0 + t0 * dy),
        (x0 + t1 * dx, y0 + t1 * dy),
    )


def transport_boundary_edges(
    points: list[tuple[float, float]],
    bounds: dict[str, float],
    tolerance_m: float = 0.05,
) -> list[str]:
    """Find the buffered rectangle edges touched by the clipped transport line."""
    touched: set[str] = set()
    edges = {
        "west": float(bounds["min_x_m"]),
        "east": float(bounds["max_x_m"]),
        "south": float(bounds["min_y_m"]),
        "north": float(bounds["max_y_m"]),
    }
    for start, end in zip(points, points[1:]):
        clipped = clip_segment_to_bounds(start, end, bounds)
        if clipped is None:
            continue
        for x, y in clipped:
            if abs(x - edges["west"]) <= tolerance_m:
                touched.add("west")
            if abs(x - edges["east"]) <= tolerance_m:
                touched.add("east")
            if abs(y - edges["south"]) <= tolerance_m:
                touched.add("south")
            if abs(y - edges["north"]) <= tolerance_m:
                touched.add("north")
    return sorted(touched)


def project_aoi_local_bounds(manifest: dict[str, Any]) -> dict[str, float]:
    try:
        from pyproj import Transformer
    except ImportError as exc:
        raise RuntimeError("Missing pyproj; install Tools/WorldBuild/requirements.txt") from exc

    coordinate = manifest["coordinate_system"]
    bbox = manifest["area_of_interest"]
    transformer = Transformer.from_crs(
        coordinate["source_crs"], coordinate["projected_crs"], always_xy=True
    )
    origin_e, origin_n = transformer.transform(
        float(coordinate["world_origin_longitude"]),
        float(coordinate["world_origin_latitude"]),
    )
    corners = [
        transformer.transform(float(bbox["west"]), float(bbox["south"])),
        transformer.transform(float(bbox["west"]), float(bbox["north"])),
        transformer.transform(float(bbox["east"]), float(bbox["south"])),
        transformer.transform(float(bbox["east"]), float(bbox["north"])),
    ]
    return {
        "min_x_m": min(x for x, _ in corners) - origin_e,
        "min_y_m": min(y for _, y in corners) - origin_n,
        "max_x_m": max(x for x, _ in corners) - origin_e,
        "max_y_m": max(y for _, y in corners) - origin_n,
    }


def analyze_import_extent(
    package: dict[str, Any],
    manifest: dict[str, Any],
    tile_size_m: float = TILE_SIZE_M,
) -> dict[str, Any]:
    if not finite_number(tile_size_m) or float(tile_size_m) <= 0:
        raise ValueError("tile_size_m must be a positive finite number")

    features = package.get("features")
    if not isinstance(features, list) or not features:
        raise ValueError("GeoJSON package must contain a non-empty features array")

    aoi = project_aoi_local_bounds(manifest)
    min_x, min_y, max_x, max_y = (
        aoi["min_x_m"], aoi["min_y_m"], aoi["max_x_m"], aoi["max_y_m"]
    )
    metadata = package.get("metadata") if isinstance(package.get("metadata"), dict) else {}
    clip_bounds_raw = metadata.get("world_clip_bounds_local_m")
    clip_keys = ("min_x_m", "min_y_m", "max_x_m", "max_y_m")
    clip_bounds_valid = isinstance(clip_bounds_raw, dict) and all(
        finite_number(clip_bounds_raw.get(key)) for key in clip_keys
    )
    clip_bounds = (
        {key: float(clip_bounds_raw[key]) for key in clip_keys}
        if clip_bounds_valid else None
    )
    if clip_bounds and (
        clip_bounds["min_x_m"] >= clip_bounds["max_x_m"]
        or clip_bounds["min_y_m"] >= clip_bounds["max_y_m"]
    ):
        clip_bounds = None
        clip_bounds_valid = False

    category_counts: Counter[str] = Counter()
    height_sources: Counter[str] = Counter()
    road_width_sources: Counter[str] = Counter()
    occupied_centroid_tiles: set[tuple[int, int]] = set()
    outside_centroid_tiles: set[tuple[int, int]] = set()
    unique_identity: set[tuple[str, Any]] = set()
    duplicate_identities = 0
    total_vertices = 0
    outside_vertices = 0
    outside_world_clip_vertices = 0
    features_with_outside_vertices = 0
    centers_outside_aoi = 0
    features_missing_local_geometry = 0
    elevation_sampled_features = 0
    building_count = 0
    attached_entrances = 0
    long_features: list[dict[str, Any]] = []
    transport_boundary_crossings: list[dict[str, Any]] = []
    transport_boundary_edge_counts: Counter[str] = Counter()
    transport_boundary_category_counts: Counter[str] = Counter()
    global_min_x = float("inf")
    global_min_y = float("inf")
    global_max_x = float("-inf")
    global_max_y = float("-inf")

    tile_min_x = math.floor(min_x / tile_size_m)
    tile_max_x = math.floor(max_x / tile_size_m)
    tile_min_y = math.floor(min_y / tile_size_m)
    tile_max_y = math.floor(max_y / tile_size_m)
    expected_aoi_tiles = {
        (tx, ty)
        for tx in range(tile_min_x, tile_max_x + 1)
        for ty in range(tile_min_y, tile_max_y + 1)
    }

    for index, feature in enumerate(features):
        if not isinstance(feature, dict):
            raise ValueError(f"Feature {index} is not an object")
        props = feature.get("properties")
        if not isinstance(props, dict):
            raise ValueError(f"Feature {index} has no properties object")
        category = str(props.get("category", "unknown"))
        category_counts[category] += 1
        identity = (str(props.get("osm_type", "")), props.get("osm_id"))
        if identity in unique_identity:
            duplicate_identities += 1
        unique_identity.add(identity)

        if category == "building":
            building_count += 1
            height_sources[str(props.get("height_source", "missing"))] += 1
            entrances = props.get("entrances_local_m") or []
            if isinstance(entrances, list):
                attached_entrances += len(entrances)
        elif category == "road":
            road_width_sources[str(props.get("width_source", "missing"))] += 1

        if props.get("surface_elevations_m") is not None:
            elevation_sampled_features += 1

        local = props.get("local_geometry")
        points = list(positions(local))
        if not points:
            features_missing_local_geometry += 1
            continue

        total_vertices += len(points)
        xs = [point[0] for point in points]
        ys = [point[1] for point in points]
        feature_min_x, feature_max_x = min(xs), max(xs)
        feature_min_y, feature_max_y = min(ys), max(ys)
        global_min_x = min(global_min_x, feature_min_x)
        global_min_y = min(global_min_y, feature_min_y)
        global_max_x = max(global_max_x, feature_max_x)
        global_max_y = max(global_max_y, feature_max_y)

        outside = sum(
            not (min_x <= x <= max_x and min_y <= y <= max_y)
            for x, y in points
        )
        outside_vertices += outside
        if outside:
            features_with_outside_vertices += 1
        feature_outside_world_clip = 0
        if clip_bounds is not None:
            feature_outside_world_clip = sum(
                not (
                    clip_bounds["min_x_m"] <= x <= clip_bounds["max_x_m"]
                    and clip_bounds["min_y_m"] <= y <= clip_bounds["max_y_m"]
                )
                for x, y in points
            )
            outside_world_clip_vertices += feature_outside_world_clip

        center = props.get("center_local_m")
        if (
            isinstance(center, (list, tuple)) and len(center) >= 2
            and finite_number(center[0]) and finite_number(center[1])
        ):
            center_x, center_y = float(center[0]), float(center[1])
        else:
            center_x = sum(xs) / len(xs)
            center_y = sum(ys) / len(ys)

        center_inside = min_x <= center_x <= max_x and min_y <= center_y <= max_y
        if not center_inside:
            centers_outside_aoi += 1

        tile = (
            math.floor(center_x / tile_size_m),
            math.floor(center_y / tile_size_m),
        )
        occupied_centroid_tiles.add(tile)
        if tile not in expected_aoi_tiles:
            outside_centroid_tiles.add(tile)

        if category in {"road", "rail", "waterway"} and clip_bounds is not None and len(points) >= 2:
            boundary_edges = transport_boundary_edges(points, clip_bounds)
            if boundary_edges:
                for edge in boundary_edges:
                    transport_boundary_edge_counts[edge] += 1
                transport_boundary_category_counts[category] += 1
                transport_boundary_crossings.append({
                    "category": category,
                    "osm_type": identity[0],
                    "osm_id": identity[1],
                    "boundary_edges": boundary_edges,
                    "bbox_local_m": [
                        round(feature_min_x, 3), round(feature_min_y, 3),
                        round(feature_max_x, 3), round(feature_max_y, 3),
                    ],
                    "span_m": round(max(feature_max_x - feature_min_x, feature_max_y - feature_min_y), 3),
                    "outside_buffer_vertices": feature_outside_world_clip,
                })

        width = feature_max_x - feature_min_x
        height = feature_max_y - feature_min_y
        span = max(width, height)
        if span >= 2000.0:
            long_features.append({
                "category": category,
                "osm_type": identity[0],
                "osm_id": identity[1],
                "bbox_local_m": [
                    round(feature_min_x, 3), round(feature_min_y, 3),
                    round(feature_max_x, 3), round(feature_max_y, 3),
                ],
                "span_m": round(span, 3),
                "outside_aoi_vertices": outside,
                "center_inside_aoi": center_inside,
            })

    if not math.isfinite(global_min_x):
        raise ValueError("No valid local geometry positions were found")

    extent_width = global_max_x - global_min_x
    extent_height = global_max_y - global_min_y
    warnings: list[str] = []
    if outside_vertices:
        warnings.append(
            "Some full OSM feature geometry lies outside the authoring AOI; "
            "the current importer does not clip source features to the AOI boundary."
        )
    if outside_centroid_tiles:
        warnings.append(
            "Feature-centroid tile assignment extends beyond the AOI tile grid; "
            "inspect long crossing roads, railway and waterways before final streaming QA."
        )
    if clip_bounds is None:
        warnings.append("Package has no valid world clip bounds; a bounded Unreal import cannot be guaranteed.")
    elif outside_world_clip_vertices:
        warnings.append(
            "Source OSM geometry extends beyond the buffered world clip rectangle. "
            "The Unreal importer must clip generated mesh triangles to the declared bounds; "
            "review road, rail and water continuity at the buffered edge."
        )
    if elevation_sampled_features == 0:
        warnings.append(
            "No elevation samples are attached. The procedural map will use a flat Z fallback; "
            "Landscape is not terrain-ready."
        )
    if transport_boundary_crossings:
        warnings.append(
            f"{len(transport_boundary_crossings)} road/rail/waterway features touch or cross "
            "the buffered world boundary; review their generated clip endpoints for route continuity."
        )
    if duplicate_identities:
        warnings.append("Duplicate OSM identities were detected in the feature list.")
    if features_missing_local_geometry:
        warnings.append("Some features have no usable local_geometry and will be skipped by geometry import.")

    return {
        "schema": "ridge.saburtalo.import-extent-preflight.v1",
        "status": "FAIL" if duplicate_identities or features_missing_local_geometry else (
            "REVIEW_REQUIRED" if warnings else "PASS"
        ),
        "tile_size_m": float(tile_size_m),
        "feature_count": len(features),
        "unique_osm_identities": len(unique_identity),
        "duplicate_osm_identities": duplicate_identities,
        "category_counts": dict(category_counts),
        "building_height_sources": dict(height_sources),
        "road_width_sources": dict(road_width_sources),
        "building_count": building_count,
        "attached_entrance_count": attached_entrances,
        "elevation_sampled_features": elevation_sampled_features,
        "missing_local_geometry_features": features_missing_local_geometry,
        "aoi_local_bounds_m": {key: round(value, 3) for key, value in aoi.items()},
        "world_clip_bounds_local_m": (
            {key: round(value, 3) for key, value in clip_bounds.items()}
            if clip_bounds is not None else None
        ),
        "source_vertices_outside_world_clip_bounds": outside_world_clip_vertices,
        "package_local_bounds_m": {
            "min_x": round(global_min_x, 3),
            "min_y": round(global_min_y, 3),
            "max_x": round(global_max_x, 3),
            "max_y": round(global_max_y, 3),
            "width": round(extent_width, 3),
            "height": round(extent_height, 3),
        },
        "vertex_count": total_vertices,
        "vertices_outside_aoi": outside_vertices,
        "vertices_outside_aoi_ratio": round(outside_vertices / total_vertices, 6) if total_vertices else 0.0,
        "features_with_vertices_outside_aoi": features_with_outside_vertices,
        "feature_centers_outside_aoi": centers_outside_aoi,
        "expected_aoi_tile_grid_count": len(expected_aoi_tiles),
        "occupied_feature_centroid_tile_count": len(occupied_centroid_tiles),
        "occupied_feature_centroid_tiles_outside_aoi_grid": len(outside_centroid_tiles),
        "outside_centroid_tile_keys": [list(item) for item in sorted(outside_centroid_tiles)],
        "transport_boundary_crossing_count": len(transport_boundary_crossings),
        "transport_boundary_edge_counts": dict(transport_boundary_edge_counts),
        "transport_boundary_category_counts": dict(transport_boundary_category_counts),
        "transport_boundary_crossings": sorted(
            transport_boundary_crossings,
            key=lambda item: (item["category"], item["osm_type"], item["osm_id"]),
        )[:250],
        "long_feature_count_over_2km": len(long_features),
        "long_features_over_2km": sorted(long_features, key=lambda item: item["span_m"], reverse=True)[:25],
        "warnings": warnings,
        "interpretation": (
            "This report measures source-feature geometry and centroid tiles. It is not the exact "
            "number of procedural mesh World Partition tiles after triangle clipping."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, default=DEFAULT_PACKAGE)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--tile-size-m", type=float, default=TILE_SIZE_M)
    args = parser.parse_args()
    try:
        package = json.loads(args.package.read_text(encoding="utf-8"))
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
        report = analyze_import_extent(package, manifest, args.tile_size_m)
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError, RuntimeError) as exc:
        report = {
            "schema": "ridge.saburtalo.import-extent-preflight.v1",
            "status": "FAIL",
            "errors": [str(exc)],
            "warnings": [],
        }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "status": report["status"],
        "feature_count": report.get("feature_count", 0),
        "package_local_bounds_m": report.get("package_local_bounds_m"),
        "occupied_feature_centroid_tile_count": report.get("occupied_feature_centroid_tile_count"),
        "occupied_feature_centroid_tiles_outside_aoi_grid": report.get("occupied_feature_centroid_tiles_outside_aoi_grid"),
        "vertices_outside_aoi": report.get("vertices_outside_aoi"),
        "source_vertices_outside_world_clip_bounds": report.get("source_vertices_outside_world_clip_bounds"),
        "world_clip_bounds_local_m": report.get("world_clip_bounds_local_m"),
        "transport_boundary_crossing_count": report.get("transport_boundary_crossing_count"),
        "transport_boundary_edge_counts": report.get("transport_boundary_edge_counts"),
        "transport_boundary_category_counts": report.get("transport_boundary_category_counts"),
        "long_feature_count_over_2km": report.get("long_feature_count_over_2km"),
        "warnings": report.get("warnings", []),
        "report": str(args.report),
    }, ensure_ascii=False, indent=2))
    return 0 if report["status"] != "FAIL" else 2


if __name__ == "__main__":
    raise SystemExit(main())
