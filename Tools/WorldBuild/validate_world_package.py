#!/usr/bin/env python3
"""Validate a generated Saburtalo GeoJSON package before Unreal import.

This is a data-package contract check, not a terrain-survey or Unreal runtime test.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from Tools.WorldBuild.mesh_geometry import triangulate_ring
MANIFEST_DEFAULT = ROOT / "Tools/WorldBuild/saburtalo_world_manifest.json"
PACKAGE_DEFAULT = ROOT / "RIDGE_GIS/Data/WorldBuild/generated/saburtalo_world.geojson"
REPORT_DEFAULT = ROOT / "RIDGE_GIS/Data/QA/ridge_saburtalo_package_validation.json"

CATEGORIES = {"building", "road", "rail", "green", "water", "waterway", "tree", "poi"}
GEOMETRIES = {"Point", "LineString", "Polygon"}
HEIGHT_SOURCES = {"osm_height", "levels_estimate", "estimated"}
BASE_ELEVATION_SOURCES = {
    "declared_dtm_building_footprint_median",
    "nearby_road_surface_idw_estimate",
    "dsm_surface_minus_building_height_low_confidence",
    "unavailable",
}


def _finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _coordinate_pairs(value: Any) -> Iterable[tuple[float, float]]:
    """Yield numeric XY pairs from nested GeoJSON coordinates."""
    if not isinstance(value, (list, tuple)):
        return
    if len(value) >= 2 and _finite_number(value[0]) and _finite_number(value[1]):
        yield float(value[0]), float(value[1])
        return
    for child in value:
        yield from _coordinate_pairs(child)


def _valid_position(value: Any) -> bool:
    return (
        isinstance(value, (list, tuple))
        and len(value) in {2, 3}
        and all(_finite_number(component) for component in value)
    )


def _valid_geometry_coordinates(geometry_type: str, coordinates: Any) -> bool:
    """Check GeoJSON position nesting and closed polygon rings."""
    if geometry_type == "Point":
        return _valid_position(coordinates)
    if geometry_type == "LineString":
        return (
            isinstance(coordinates, list)
            and len(coordinates) >= 2
            and all(_valid_position(point) for point in coordinates)
        )
    if geometry_type == "Polygon":
        if not isinstance(coordinates, list) or not coordinates:
            return False
        for ring in coordinates:
            if not isinstance(ring, list) or len(ring) < 4:
                return False
            if not all(_valid_position(point) for point in ring):
                return False
            if list(ring[0][:2]) != list(ring[-1][:2]):
                return False
        return True
    return False


def _local_points(geometry_type: str, local_geometry: Any) -> list[Any]:
    if geometry_type == "Point":
        return [local_geometry]
    if geometry_type == "Polygon":
        if isinstance(local_geometry, list) and local_geometry:
            return local_geometry[0] if isinstance(local_geometry[0], list) else []
        return []
    return local_geometry if isinstance(local_geometry, list) else []


def _inside_aoi(lon: float, lat: float, bbox: dict[str, Any], padding: float = 0.01) -> bool:
    # Ways crossing the rectangle may include source vertices beyond the query
    # bbox. A 0.01-degree allowance avoids rejecting legitimate full OSM ways.
    return (
        float(bbox["west"]) - padding <= lon <= float(bbox["east"]) + padding
        and float(bbox["south"]) - padding <= lat <= float(bbox["north"]) + padding
    )


def validate_world_package(package: dict[str, Any], manifest: dict[str, Any]) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    categories: Counter[str] = Counter()
    seen_ids: set[str] = set()
    seen_osm: set[tuple[str, int]] = set()
    source_points_outside_aoi = 0
    source_point_count = 0

    def fail(message: str) -> None:
        errors.append(message)

    def warn(message: str) -> None:
        warnings.append(message)

    if not isinstance(package, dict) or package.get("type") != "FeatureCollection":
        return {
            "schema": "ridge.saburtalo.package-validation.v1",
            "status": "FAIL",
            "feature_count": 0,
            "category_counts": {},
            "errors": ["Package must be a GeoJSON FeatureCollection object."],
            "warnings": [],
        }

    metadata = package.get("metadata")
    if not isinstance(metadata, dict):
        metadata = {}
        fail("Package metadata object is missing.")
    if not isinstance(manifest, dict):
        fail("Manifest must be a JSON object.")
        manifest = {}
    coordinate_config = manifest.get("coordinate_system")
    if not isinstance(coordinate_config, dict):
        fail("Manifest coordinate_system object is missing.")
        coordinate_config = {}
    expected_world_id = manifest.get("world_id")
    if metadata.get("schema") != "ridge.worldbuild.geojson.v1":
        fail("Package metadata schema must be ridge.worldbuild.geojson.v1.")
    if metadata.get("world_id") != expected_world_id:
        fail("Package world_id does not match the Saburtalo manifest.")
    expected_crs = coordinate_config.get("projected_crs")
    if metadata.get("projected_crs") != expected_crs:
        fail(f"Package projected_crs must be {expected_crs}.")
    if metadata.get("attribution") != "© OpenStreetMap contributors":
        fail("OpenStreetMap attribution is missing or incorrect.")
    if metadata.get("license") != "ODbL-1.0":
        fail("OpenStreetMap ODbL-1.0 license metadata is missing.")
    if metadata.get("height_estimates_are_not_survey_data") is not True:
        fail("Package must explicitly mark estimated heights as non-survey data.")

    clip_config = manifest.get("world_clip")
    if not isinstance(clip_config, dict):
        fail("Manifest world_clip configuration is missing.")
        clip_config = {}
    expected_buffer = clip_config.get("buffer_m")
    if not _finite_number(expected_buffer) or float(expected_buffer) < 0 or float(expected_buffer) > 5000:
        fail("Manifest world_clip.buffer_m must be finite and between 0 and 5000 metres.")
    if (
        not _finite_number(metadata.get("world_clip_buffer_m"))
        or not _finite_number(expected_buffer)
        or abs(float(metadata.get("world_clip_buffer_m", -1)) - float(expected_buffer)) > 1e-6
    ):
        fail("Package world_clip_buffer_m differs from the manifest.")

    clip_bounds = metadata.get("world_clip_bounds_local_m")
    clip_keys = ("min_x_m", "min_y_m", "max_x_m", "max_y_m")
    if not isinstance(clip_bounds, dict) or not all(
        _finite_number(clip_bounds.get(key)) for key in clip_keys
    ):
        fail("Package world_clip_bounds_local_m must contain four finite projected local bounds.")
    elif (
        float(clip_bounds["min_x_m"]) >= float(clip_bounds["max_x_m"])
        or float(clip_bounds["min_y_m"]) >= float(clip_bounds["max_y_m"])
        or not (float(clip_bounds["min_x_m"]) <= 0 <= float(clip_bounds["max_x_m"]))
        or not (float(clip_bounds["min_y_m"]) <= 0 <= float(clip_bounds["max_y_m"]))
    ):
        fail("Package world clip bounds must have positive area and contain the GIS world origin.")

    package_bbox = metadata.get("area_of_interest")
    manifest_bbox = manifest.get("area_of_interest")
    bbox_keys = ("south", "west", "north", "east")
    bbox_valid = (
        isinstance(manifest_bbox, dict)
        and all(_finite_number(manifest_bbox.get(key)) for key in bbox_keys)
    )
    if not bbox_valid:
        fail("Manifest area_of_interest must contain finite south/west/north/east values.")
        manifest_bbox = {}
    if not isinstance(package_bbox, dict):
        fail("Package metadata area_of_interest is missing.")
    elif bbox_valid:
        for key in bbox_keys:
            if package_bbox.get(key) != manifest_bbox.get(key):
                fail(f"Package area_of_interest.{key} differs from the manifest.")

    features = package.get("features")
    if not isinstance(features, list) or not features:
        fail("FeatureCollection must contain at least one feature.")
        features = []

    for index, feature in enumerate(features):
        prefix = f"features[{index}]"
        if not isinstance(feature, dict) or feature.get("type") != "Feature":
            fail(f"{prefix} is not a GeoJSON Feature.")
            continue

        feature_id = feature.get("id")
        if not isinstance(feature_id, str) or not feature_id:
            fail(f"{prefix} has no stable OSM feature id.")
        elif feature_id in seen_ids:
            fail(f"{prefix} repeats GeoJSON feature id {feature_id}.")
        else:
            seen_ids.add(feature_id)

        props = feature.get("properties")
        if not isinstance(props, dict):
            fail(f"{prefix} has no properties object.")
            continue
        category = props.get("category")
        if not isinstance(category, str) or category not in CATEGORIES:
            fail(f"{prefix} has unsupported category {category!r}.")
        else:
            categories[category] += 1

        osm_type = props.get("osm_type")
        osm_id = props.get("osm_id")
        if not isinstance(osm_type, str) or osm_type not in {"node", "way"} or not isinstance(osm_id, int) or isinstance(osm_id, bool) or osm_id <= 0:
            fail(f"{prefix} must preserve a positive OSM node/way identifier.")
        else:
            identity = (osm_type, osm_id)
            if identity in seen_osm:
                fail(f"{prefix} duplicates OSM identity {osm_type}/{osm_id}.")
            seen_osm.add(identity)
            if feature_id != f"osm/{osm_type}/{osm_id}":
                fail(f"{prefix} GeoJSON id does not match its preserved OSM identity.")
        if props.get("source") != "OpenStreetMap":
            fail(f"{prefix} does not identify OpenStreetMap as its source.")

        geometry = feature.get("geometry")
        if not isinstance(geometry, dict) or not isinstance(geometry.get("type"), str) or geometry.get("type") not in GEOMETRIES:
            fail(f"{prefix} has an unsupported or missing GeoJSON geometry.")
            continue
        geometry_type = geometry["type"]
        coordinates = geometry.get("coordinates")
        if not _valid_geometry_coordinates(geometry_type, coordinates):
            fail(f"{prefix} WGS84 coordinates do not match the {geometry_type} structure.")
        source_coords = list(_coordinate_pairs(coordinates))
        if not source_coords:
            fail(f"{prefix} has no finite WGS84 coordinates.")
        else:
            for lon, lat in source_coords:
                source_point_count += 1
                if not (-180.0 <= lon <= 180.0 and -90.0 <= lat <= 90.0):
                    fail(f"{prefix} contains coordinates outside valid WGS84 ranges.")
                    break
                if bbox_valid and not _inside_aoi(lon, lat, manifest_bbox):
                    source_points_outside_aoi += 1

        local_geometry = props.get("local_geometry")
        if not _valid_geometry_coordinates(geometry_type, local_geometry):
            fail(f"{prefix} local_geometry does not match the {geometry_type} coordinate structure.")
        points = _local_points(geometry_type, local_geometry)
        minimum_points = 1 if geometry_type == "Point" else 2 if geometry_type == "LineString" else 3
        if len(points) < minimum_points:
            fail(f"{prefix} local_geometry shape does not match {geometry_type}.")
        for point in points:
            if not isinstance(point, (list, tuple)) or len(point) < 2 or not all(_finite_number(v) for v in point[:2]):
                fail(f"{prefix} contains malformed or non-finite local coordinates.")
                break
            if max(abs(float(point[0])), abs(float(point[1]))) > 15000.0:
                fail(f"{prefix} local coordinates exceed the 15 km authoring safety envelope.")
                break

        if category == "building":
            if geometry_type != "Polygon":
                fail(f"{prefix} building footprint must be a Polygon.")
            else:
                try:
                    triangulate_ring(points)
                except (TypeError, ValueError, IndexError) as exc:
                    fail(f"{prefix} building footprint is not triangulatable: {exc}")
            height = props.get("height_m")
            if not _finite_number(height) or float(height) <= 0 or float(height) > 250:
                fail(f"{prefix} building height_m must be finite and within (0, 250].")
            if not isinstance(props.get("height_source"), str) or props.get("height_source") not in HEIGHT_SOURCES:
                fail(f"{prefix} building height_source is missing or unsupported.")
            base = props.get("base_elevation_m")
            base_source = props.get("base_elevation_source")
            if base is not None and (not _finite_number(base) or not isinstance(base_source, str) or base_source not in BASE_ELEVATION_SOURCES):
                fail(f"{prefix} building base elevation is invalid or lacks its source label.")
            if base is None and base_source is not None and base_source != "unavailable":
                fail(f"{prefix} building base_elevation_source claims a value that is absent.")
            entrances = props.get("entrances_local_m", [])
            if not isinstance(entrances, list):
                fail(f"{prefix} entrances_local_m must be a list.")
            else:
                for entrance_index, entrance in enumerate(entrances):
                    if not isinstance(entrance, dict):
                        fail(f"{prefix} entrance[{entrance_index}] is malformed.")
                        continue
                    position = entrance.get("position_local_m")
                    if not isinstance(position, list) or len(position) < 2 or not all(_finite_number(v) for v in position[:2]):
                        fail(f"{prefix} entrance[{entrance_index}] has an invalid local position.")
                    if entrance.get("source") != "OpenStreetMap_entrance_node":
                        fail(f"{prefix} entrance[{entrance_index}] source must remain explicit.")
                    if not isinstance(entrance.get("osm_node_id"), int) or entrance.get("osm_node_id", 0) <= 0:
                        fail(f"{prefix} entrance[{entrance_index}] lacks its source OSM node id.")

        if isinstance(category, str) and category in {"road", "waterway"}:
            if geometry_type != "LineString":
                fail(f"{prefix} {category} geometry must be a LineString.")
            width = props.get("width_m")
            if not _finite_number(width) or float(width) <= 0 or float(width) > 100:
                fail(f"{prefix} {category} width_m must be finite and within (0, 100].")
        if isinstance(category, str) and category in {"rail", "road", "waterway"} and geometry_type != "LineString":
            fail(f"{prefix} {category} must preserve a LineString geometry.")

        surface_samples = props.get("surface_elevations_m")
        surface_kind = props.get("surface_model_kind")
        if surface_samples is not None:
            if not isinstance(surface_samples, list):
                fail(f"{prefix} surface_elevations_m must be a list.")
            else:
                expected_sample_count = len(points)
                allowed_counts = {expected_sample_count}
                if geometry_type == "Polygon" and expected_sample_count > 3:
                    allowed_counts.add(expected_sample_count - 1)
                if len(surface_samples) not in allowed_counts:
                    fail(f"{prefix} elevation sample count does not align with its geometry vertices.")
                for value in surface_samples:
                    if value is not None and not _finite_number(value):
                        fail(f"{prefix} contains a non-finite elevation sample.")
                        break
            if not isinstance(surface_kind, str) or surface_kind not in {"DSM", "DTM"}:
                fail(f"{prefix} elevation samples are not labelled DSM or DTM.")
        elif isinstance(surface_kind, str) and surface_kind in {"DSM", "DTM"}:
            fail(f"{prefix} declares an elevation model but contains no vertex samples.")

    if categories["building"] == 0:
        fail("Package contains no building footprints.")
    if categories["road"] == 0:
        fail("Package contains no road centerlines.")

    if source_point_count and source_points_outside_aoi:
        ratio = source_points_outside_aoi / source_point_count
        if ratio > 0.05:
            warn(
                f"{source_points_outside_aoi}/{source_point_count} source vertices lie beyond "
                "the AOI plus 0.01-degree allowance; review long crossing ways."
            )
    if metadata.get("osm_snapshot_timestamp") is None:
        warn("OSM snapshot timestamp is absent; source recency cannot be audited.")
    surface_model = metadata.get("surface_model_kind")
    if surface_model == "DSM":
        warn("DSM elevations are surface samples, not bare-earth ground truth.")
    elif surface_model == "not_available":
        warn("No DEM was sampled; the Unreal importer will use a flat zero-height placeholder.")
    elif not isinstance(surface_model, str) or surface_model not in {"DTM", "DSM"}:
        warn("No declared DTM/DSM model is available in package metadata.")
    if categories["building"] and not any(
        (feature.get("properties") or {}).get("entrances_local_m")
        for feature in features if isinstance(feature, dict)
    ):
        warn("No mapped OSM entrance nodes are attached to building footprints.")

    failed = len(errors)
    return {
        "schema": "ridge.saburtalo.package-validation.v1",
        "status": "FAIL" if failed else ("PASS_WITH_WARNINGS" if warnings else "PASS"),
        "feature_count": len(features),
        "category_counts": dict(categories),
        "unique_osm_ids": len(seen_osm),
        "source_vertices_outside_aoi_allowance": source_points_outside_aoi,
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, default=PACKAGE_DEFAULT)
    parser.add_argument("--manifest", type=Path, default=MANIFEST_DEFAULT)
    parser.add_argument("--report", type=Path, default=REPORT_DEFAULT)
    args = parser.parse_args()

    try:
        package = json.loads(args.package.read_text(encoding="utf-8"))
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        report = {
            "schema": "ridge.saburtalo.package-validation.v1",
            "status": "FAIL",
            "feature_count": 0,
            "category_counts": {},
            "errors": [f"Could not read package or manifest: {exc}"],
            "warnings": [],
        }
    else:
        report = validate_world_package(package, manifest)

    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "status": report["status"],
        "feature_count": report["feature_count"],
        "category_counts": report["category_counts"],
        "errors": report["errors"],
        "warnings": report["warnings"],
        "report": str(args.report),
    }, ensure_ascii=False, indent=2))
    return 0 if report["status"] != "FAIL" else 2


if __name__ == "__main__":
    raise SystemExit(main())
