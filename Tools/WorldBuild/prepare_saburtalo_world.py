#!/usr/bin/env python3
"""Prepare a georeferenced Saburtalo world package for RIDGE / Unreal Engine 5.8."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
MANIFEST_DEFAULT = ROOT / "Tools" / "WorldBuild" / "saburtalo_world_manifest.json"
OVERPASS_ENDPOINTS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)
USER_AGENT = "RIDGE-Saburtalo-WorldBuild/0.1 (https://github.com/maisuradzee/Ridge)"
ROAD_WIDTHS = {
    "motorway": 22.0,
    "trunk": 18.0,
    "primary": 14.0,
    "secondary": 11.0,
    "tertiary": 9.0,
    "residential": 7.0,
    "unclassified": 6.0,
    "service": 5.0,
    "living_street": 5.0,
    "pedestrian": 4.0,
    "footway": 2.0,
    "cycleway": 2.5,
    "path": 1.5,
}
GREEN_LANDUSE = {
    "forest", "grass", "meadow", "orchard", "vineyard", "allotments",
    "recreation_ground", "village_green", "cemetery", "conservation",
}
GREEN_LEISURE = {"park", "garden", "pitch", "playground", "nature_reserve"}
GREEN_NATURAL = {"wood", "scrub", "heath", "grassland", "wetland"}
POI_AMENITIES = {
    "university", "school", "college", "hospital", "clinic", "doctors",
    "pharmacy", "police", "fire_station", "bus_station", "place_of_worship",
    "marketplace", "sports_centre", "library", "kindergarten", "community_centre",
    "parking", "bank", "fuel",
}


def parse_measure(value: Any) -> float | None:
    if value is None:
        return None
    match = re.search(r"([-+]?\d+(?:[.,]\d+)?)\s*(m|cm|ft|feet|foot|')?", str(value).strip().lower())
    if not match:
        return None
    number = float(match.group(1).replace(",", "."))
    unit = match.group(2) or "m"
    if unit == "cm":
        number /= 100.0
    elif unit in {"ft", "feet", "foot", "'"}:
        number *= 0.3048
    return number if math.isfinite(number) and number > 0 else None


def classify(tags: dict[str, str], is_node: bool, is_closed: bool) -> str | None:
    # Preserve a building footprint first; public use is retained as an additional POI facet.
    if tags.get("building") and is_closed:
        return "building"
    if (
        tags.get("railway") in {"station", "halt", "tram_stop", "subway_entrance"}
        or tags.get("amenity") in POI_AMENITIES
        or tags.get("shop")
        or tags.get("public_transport")
    ):
        return "poi"
    if tags.get("highway"):
        return "road"
    if tags.get("waterway") or tags.get("natural") == "water":
        return "water"
    if tags.get("railway"):
        return "rail"
    if tags.get("leisure") in GREEN_LEISURE:
        return "green"
    if tags.get("landuse") in GREEN_LANDUSE:
        return "green"
    if tags.get("natural") in GREEN_NATURAL:
        return "green"
    if tags.get("natural") == "tree" and is_node:
        return "tree"
    return None


def building_height(tags: dict[str, str], manifest: dict[str, Any]) -> tuple[float, str, float | None]:
    policy = manifest["feature_policy"]["buildings"]
    explicit = parse_measure(tags.get("height"))
    if explicit is not None:
        height = explicit
        source = "osm_height"
    else:
        levels_text = tags.get("building:levels") or tags.get("levels")
        try:
            levels = float(str(levels_text).replace(",", ".")) if levels_text else None
        except ValueError:
            levels = None
        if levels is not None and 0 < levels <= 80:
            height = levels * float(policy["levels_to_meters_fallback"])
            source = "levels_estimate"
        else:
            kind = (tags.get("building") or "").lower()
            if kind in {"industrial", "warehouse", "garages"}:
                height = 7.0
            elif kind in {"commercial", "office", "retail", "hotel"}:
                height = 15.5
            elif kind in {"apartments", "residential", "dormitory"}:
                height = 12.4
            else:
                height = float(policy["default_height_m"])
            source = "estimated"
    height = min(max(height, 3.0), float(policy["max_proxy_height_m"]))
    levels_text = tags.get("building:levels") or tags.get("levels")
    try:
        levels_value = float(str(levels_text).replace(",", ".")) if levels_text else None
    except ValueError:
        levels_value = None
    return round(height, 2), source, levels_value


def road_width(tags: dict[str, str], manifest: dict[str, Any]) -> tuple[float, str]:
    explicit = parse_measure(tags.get("width"))
    if explicit is not None:
        return round(min(max(explicit, 1.0), 60.0), 2), "osm_width"
    try:
        lanes = float(str(tags.get("lanes", "")).replace(",", "."))
    except ValueError:
        lanes = 0.0
    if 0 < lanes <= 12:
        return round(lanes * 3.25 + 0.75, 2), "lanes_estimate"
    widths = manifest["feature_policy"]["roads"]["fallback_width_m"]
    highway = tags.get("highway", "unclassified")
    return float(widths.get(highway, ROAD_WIDTHS.get(highway, 6.0))), "highway_class_estimate"


def overpass_query(bbox: dict[str, float]) -> str:
    south, west, north, east = bbox["south"], bbox["west"], bbox["north"], bbox["east"]
    box = f"({south},{west},{north},{east})"
    selectors = [
        f'way["building"]{box};',
        f'way["highway"]{box};',
        f'way["railway"]{box};',
        f'way["waterway"]{box};',
        f'way["natural"~"water|wood|scrub|heath|grassland|wetland"]{box};',
        f'way["landuse"~"forest|grass|meadow|orchard|vineyard|allotments|recreation_ground|village_green|cemetery|conservation"]{box};',
        f'way["leisure"~"park|garden|pitch|playground|nature_reserve"]{box};',
        f'way["amenity"~"university|school|college|hospital|clinic|doctors|pharmacy|police|fire_station|bus_station|place_of_worship|marketplace|sports_centre|library|kindergarten|community_centre|parking|bank|fuel"]{box};',
        f'way["shop"]{box};',
        f'node["amenity"]{box};',
        f'node["shop"]{box};',
        f'node["public_transport"]{box};',
        f'node["railway"="station"]{box};',
        f'node["natural"="tree"]{box};',
    ]
    return "[out:json][timeout:180];\n(\n" + "\n".join(selectors) + "\n);\nout body center geom;"


def fetch_overpass(query: str) -> dict[str, Any]:
    body = urllib.parse.urlencode({"data": query}).encode("utf-8")
    errors: list[str] = []
    for endpoint in OVERPASS_ENDPOINTS:
        request = urllib.request.Request(
            endpoint,
            data=body,
            headers={
                "User-Agent": USER_AGENT,
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=240) as response:
                payload = response.read()
            result = json.loads(payload.decode("utf-8"))
            if not isinstance(result.get("elements"), list):
                raise ValueError("Overpass response does not contain an elements array")
            return result
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError, json.JSONDecodeError) as exc:
            errors.append(f"{endpoint}: {exc}")
            time.sleep(1.5)
    raise RuntimeError("All Overpass endpoints failed:\n" + "\n".join(errors))


def get_coordinates(element: dict[str, Any]) -> list[tuple[float, float]]:
    if element.get("type") == "node":
        if "lat" in element and "lon" in element:
            return [(float(element["lon"]), float(element["lat"]))]
        return []
    geometry = element.get("geometry")
    if isinstance(geometry, list):
        return [
            (float(point["lon"]), float(point["lat"]))
            for point in geometry
            if "lon" in point and "lat" in point
        ]
    return []


def close_ring(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    if len(points) >= 3 and points[0] != points[-1]:
        return points + [points[0]]
    return points


def localize(
    lon_lat: list[tuple[float, float]],
    transformer: Any,
    origin_easting: float,
    origin_northing: float,
) -> list[list[float]]:
    output: list[list[float]] = []
    for lon, lat in lon_lat:
        east, north = transformer.transform(lon, lat)
        output.append([round(east - origin_easting, 3), round(north - origin_northing, 3)])
    return output


def build_feature(
    element: dict[str, Any],
    transformer: Any,
    origin_easting: float,
    origin_northing: float,
    manifest: dict[str, Any],
    dem_sampler: Any = None,
    elevation_model_kind: str = "DSM",
) -> dict[str, Any] | None:
    tags = {str(k): str(v) for k, v in element.get("tags", {}).items()}
    coords = get_coordinates(element)
    if not coords:
        return None

    is_node = element.get("type") == "node"
    closed = len(coords) >= 4 and coords[0] == coords[-1]
    category = classify(tags, is_node, closed)
    if category is None:
        return None

    props: dict[str, Any] = {
        "category": category,
        "osm_type": str(element.get("type", "")),
        "osm_id": int(element.get("id", 0)),
        "source": "OpenStreetMap",
        "tags": tags,
        "local_geometry": None,
    }

    if is_node:
        lon, lat = coords[0]
        east, north = transformer.transform(lon, lat)
        x, y = round(east - origin_easting, 3), round(north - origin_northing, 3)
        geometry = {"type": "Point", "coordinates": [lon, lat]}
        props["local_geometry"] = [x, y]
        props["center_local_m"] = [x, y]
    elif closed and category in {"building", "green", "water", "poi"}:
        ring = close_ring(coords)
        local_ring = localize(ring, transformer, origin_easting, origin_northing)
        geometry = {"type": "Polygon", "coordinates": [ring]}
        props["local_geometry"] = [local_ring]
        non_closing = local_ring[:-1] if len(local_ring) > 1 else local_ring
        if non_closing:
            props["center_local_m"] = [
                round(sum(p[0] for p in non_closing) / len(non_closing), 3),
                round(sum(p[1] for p in non_closing) / len(non_closing), 3),
            ]
    else:
        local_line = localize(coords, transformer, origin_easting, origin_northing)
        geometry = {"type": "LineString", "coordinates": coords}
        props["local_geometry"] = local_line
        props["center_local_m"] = [
            round(sum(p[0] for p in local_line) / len(local_line), 3),
            round(sum(p[1] for p in local_line) / len(local_line), 3),
        ]

    if dem_sampler is not None:
        if is_node:
            sample_points = [props["local_geometry"]]
        elif closed and category in {"building", "green", "water", "poi"}:
            sample_points = props["local_geometry"][0]
        else:
            sample_points = props["local_geometry"]
        sampled = [
            dem_sampler(origin_easting + float(point[0]), origin_northing + float(point[1]))
            for point in sample_points
        ]
        valid_samples = [value for value in sampled if value is not None]
        props["surface_elevations_m"] = sampled
        props["surface_elevation_m"] = (
            round(sorted(valid_samples)[len(valid_samples) // 2], 3)
            if valid_samples else None
        )
        props["surface_elevation_source"] = (
            "declared_" + elevation_model_kind.lower() + "_sample" if valid_samples else "nodata"
        )
        props["surface_model_kind"] = elevation_model_kind

    if category == "building":
        height, source, levels = building_height(tags, manifest)
        props["height_m"] = height
        props["height_source"] = source
        props["levels"] = levels
        props["entrance_tags_present"] = any(k.startswith("entrance") for k in tags)
        if (
            tags.get("amenity") in POI_AMENITIES
            or tags.get("shop")
            or tags.get("public_transport")
        ):
            props["poi_kind"] = tags.get("amenity") or tags.get("shop") or tags.get("public_transport")
            props["poi_name"] = tags.get("name") or tags.get("name:ka") or tags.get("ref")
    elif category == "poi":
        props["poi_kind"] = tags.get("amenity") or tags.get("shop") or tags.get("railway") or tags.get("public_transport") or "point_of_interest"
        props["poi_name"] = tags.get("name") or tags.get("name:ka") or tags.get("ref")
    elif category == "road":
        width, source = road_width(tags, manifest)
        props["width_m"] = width
        props["width_source"] = source
        props["road_class"] = tags.get("highway", "unclassified")
        props["oneway"] = tags.get("oneway", "no")
        props["surface"] = tags.get("surface", "unknown")
        props["maxspeed"] = tags.get("maxspeed")
        props["bridge"] = tags.get("bridge", "no")
        props["tunnel"] = tags.get("tunnel", "no")

    return {
        "type": "Feature",
        "id": f"osm/{element.get('type', 'x')}/{element.get('id', 0)}",
        "geometry": geometry,
        "properties": props,
    }


def run_self_test(manifest: dict[str, Any]) -> None:
    height, source, levels = building_height({"building": "apartments", "building:levels": "8"}, manifest)
    assert source == "levels_estimate" and levels == 8 and height == 24.8
    height2, source2, _ = building_height({"building": "house", "height": "12 ft"}, manifest)
    assert source2 == "osm_height" and abs(height2 - 3.66) < 0.02
    width, source3 = road_width({"highway": "residential"}, manifest)
    assert source3 == "highway_class_estimate" and width == 7.0
    width2, source4 = road_width({"highway": "primary", "lanes": "4"}, manifest)
    assert source4 == "lanes_estimate" and width2 == 13.75
    print("WorldBuild helper self-test: PASS (4/4)")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=MANIFEST_DEFAULT)
    parser.add_argument("--refresh", action="store_true", help="Fetch a fresh Overpass snapshot instead of using cache")
    parser.add_argument("--self-test", action="store_true", help="Run offline classification and metadata tests")
    parser.add_argument("--raw", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--dem", type=Path, default=None, help="Optional local elevation GeoTIFF; samples surface elevations onto roads/buildings/POIs")
    parser.add_argument("--elevation-model", choices=("DSM", "DTM"), default="DSM",
                        help="Declare whether the supplied raster is a surface model (DSM) or bare-earth terrain model (DTM)")
    args = parser.parse_args()

    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    if args.self_test:
        run_self_test(manifest)
        return 0

    raw_path = args.raw or (ROOT / manifest["build"]["raw_cache"])
    output_path = args.output or (ROOT / manifest["build"]["world_package"])
    report_path = ROOT / manifest["build"]["report"]
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)

    bbox = manifest["area_of_interest"]
    coords = manifest["coordinate_system"]
    try:
        from pyproj import Transformer
    except ImportError as exc:
        raise SystemExit("Missing pyproj. Install Tools/WorldBuild/requirements.txt") from exc

    transformer = Transformer.from_crs(
        coords["source_crs"], coords["projected_crs"], always_xy=True
    )
    origin_e, origin_n = transformer.transform(
        float(coords["world_origin_longitude"]),
        float(coords["world_origin_latitude"]),
    )

    if raw_path.exists() and not args.refresh:
        raw = json.loads(raw_path.read_text(encoding="utf-8"))
        fetch_mode = "cache"
    else:
        query = overpass_query(bbox)
        raw = fetch_overpass(query)
        raw_path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        fetch_mode = "overpass"

    dem_dataset = None
    dem_sampler = None
    if args.dem:
        if not args.dem.is_file():
            raise SystemExit(f"DEM file not found: {args.dem}")
        try:
            import rasterio
        except ImportError as exc:
            raise SystemExit("Missing rasterio. Install Tools/WorldBuild/requirements.txt") from exc
        dem_dataset = rasterio.open(args.dem)
        if dem_dataset.crs is None:
            dem_dataset.close()
            raise SystemExit("DEM GeoTIFF has no CRS; cannot sample terrain elevations safely.")
        dem_transformer = Transformer.from_crs(
            coords["projected_crs"], dem_dataset.crs, always_xy=True
        )

        def dem_sampler(easting: float, northing: float) -> float | None:
            source_x, source_y = dem_transformer.transform(easting, northing)
            sample = next(dem_dataset.sample([(source_x, source_y)], indexes=1, masked=True))
            if getattr(sample[0], "mask", False):
                return None
            value = float(sample[0])
            if not math.isfinite(value):
                return None
            if dem_dataset.nodata is not None and abs(value - float(dem_dataset.nodata)) < 1e-7:
                return None
            return round(value, 3)

    features: list[dict[str, Any]] = []
    counts: Counter[str] = Counter()
    skipped = 0
    for element in raw.get("elements", []):
        feature = build_feature(
            element, transformer, origin_e, origin_n, manifest, dem_sampler, args.elevation_model
        )
        if feature is None:
            skipped += 1
            continue
        features.append(feature)
        counts[feature["properties"]["category"]] += 1
    if dem_dataset is not None:
        dem_dataset.close()

    if not features:
        raise SystemExit("No supported features were returned. Check the AOI or Overpass availability.")

    package = {
        "type": "FeatureCollection",
        "name": manifest["world_id"],
        "metadata": {
            "schema": "ridge.worldbuild.geojson.v1",
            "world_id": manifest["world_id"],
            "display_name": manifest["display_name"],
            "built_at_utc": datetime.now(timezone.utc).isoformat(),
            "fetch_mode": fetch_mode,
            "osm_snapshot_timestamp": raw.get("osm3s", {}).get("timestamp_osm_base"),
            "source_crs": coords["source_crs"],
            "projected_crs": coords["projected_crs"],
            "world_origin": {
                "latitude": coords["world_origin_latitude"],
                "longitude": coords["world_origin_longitude"],
                "easting_m": round(origin_e, 3),
                "northing_m": round(origin_n, 3),
            },
            "local_axes": "X=east, Y=north, Z=up; local_geometry values are metres from world_origin",
            "area_of_interest": bbox,
            "attribution": "© OpenStreetMap contributors",
            "license": "ODbL-1.0",
            "license_url": "https://www.openstreetmap.org/copyright",
            "height_estimates_are_not_survey_data": True,
            "surface_elevation_source": str(args.dem) if args.dem else "not_sampled",
            "surface_model_kind": args.elevation_model if args.dem else "not_available",
        },
        "features": features,
    }
    output_path.write_text(json.dumps(package, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    report = {
        "schema": "ridge.saburtalo.worldbuild-report.v1",
        "status": "DATA_PACKAGE_READY",
        "built_at_utc": package["metadata"]["built_at_utc"],
        "fetch_mode": fetch_mode,
        "osm_snapshot_timestamp": package["metadata"]["osm_snapshot_timestamp"],
        "feature_count": len(features),
        "skipped_element_count": skipped,
        "category_counts": dict(counts),
        "building_height_sources": dict(Counter(
            f["properties"].get("height_source", "not_applicable")
            for f in features if f["properties"]["category"] == "building"
        )),
        "road_width_sources": dict(Counter(
            f["properties"].get("width_source", "not_applicable")
            for f in features if f["properties"]["category"] == "road"
        )),
        "surface_elevation_sampled_features": sum(
            1 for f in features if str(f["properties"].get("surface_elevation_source", "")).startswith("declared_")
        ),
        "surface_model_kind": args.elevation_model if args.dem else "not_available",
        "source_crs": coords["source_crs"],
        "projected_crs": coords["projected_crs"],
        "world_origin": package["metadata"]["world_origin"],
        "output_path": str(output_path.relative_to(ROOT)) if output_path.is_relative_to(ROOT) else str(output_path),
        "warnings": [
            "OSM geometry completeness depends on local mapping coverage.",
            "Estimated building heights and road widths are visual proxies, not survey measurements.",
            "The AOI is a gameplay authoring rectangle, not an official administrative boundary.",
            "Terrain, materials, building interiors, navigation and runtime behavior are separate acceptance gates.",
            "Copernicus GLO-30 is a DSM and includes buildings/vegetation; do not treat it as bare-earth ground truth.",
            "For final road crowns, building pads, stairs and ramps, supply a survey-grade DTM and pass --elevation-model DTM.",
            "No --dem means elevation samples are not attached; the UE greybox uses a flat zero-height placeholder."
        ],
    }
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "status": report["status"],
        "feature_count": report["feature_count"],
        "category_counts": report["category_counts"],
        "output": report["output_path"],
        "report": str(report_path),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
